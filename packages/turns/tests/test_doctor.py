"""turns' checks for `moxi doctor`, and the hook times behind its rows."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import textwrap
import threading
import time
import types
from pathlib import Path

import pytest

from conftest import write_config
from moxi import doctor as moxi_doctor
from moxi import modules
from moxi import proc as moxi_proc
from moxi.cli import main as moxi_main
from moxi.terminal import pasted_line
from moxi_dev.testing import PROC_WAIT_S, console_script, short_root, toml_string, wait_for
from moxi_turns import (claude_leg, client, codex, codex_hooks, codex_user, doctor, held_copy,
                        grok_user, hooktimes, listeners, module, opencode, opencode_plugin,
                        pi_setup)
from moxi_turns.acp import profiles


class Entry:
    def __init__(self, name, rows):
        self.name = name
        self._rows = rows

    def load(self):
        if isinstance(self._rows, Exception):
            raise self._rows
        return types.SimpleNamespace(LISTENERS=self._rows)


def rows_by_name():
    out = {}
    for row in doctor.check():
        assert isinstance(row, moxi_doctor.Row) and row.module == "turns"
        out[row.name] = row
    return out


@pytest.fixture
def harnesses_here(monkeypatch):
    """Codex, OpenCode and Pi all found here; nothing runs any of them."""
    monkeypatch.setattr(codex_user, "find_program", lambda env=None: "/x/codex")
    monkeypatch.setattr(opencode, "resolve_binary", lambda path=None: "/x/opencode")
    monkeypatch.setattr(pi_setup, "installed", lambda env=None: True)


@pytest.fixture
def no_harnesses(monkeypatch):
    """Neither Codex, OpenCode nor Pi found here (Codex is already absent by the
    conftest)."""
    monkeypatch.setattr(opencode, "resolve_binary", lambda path=None: None)
    monkeypatch.setattr(pi_setup, "installed", lambda env=None: False)


@pytest.fixture
def registry(monkeypatch):
    """The listener group the doctor reads, set by the test."""
    holder = {"entries": []}
    real = listeners.load

    def load(entries=None, **kw):
        kw.setdefault("lines", holder.get("lines"))
        return real(holder["entries"] if entries is None else entries, **kw)

    monkeypatch.setattr(listeners, "load", load)
    return holder


@pytest.fixture
def doctor_commands(monkeypatch, no_harnesses):
    from moxi_turns import claude_setup

    commands = ("claude", "opencode")
    monkeypatch.setattr(claude_setup, "_claude", lambda: commands[0])
    monkeypatch.setattr(opencode, "resolve_binary", lambda path=None: commands[1])
    monkeypatch.setattr(doctor, "_found_command",
                        lambda word: word if word in commands else None)
    monkeypatch.setattr(doctor.os, "cpu_count", lambda: 8)
    return claude_setup


def test_version_commands_start_side_by_side_once_per_doctor(
    doctor_commands, monkeypatch, turns_env,
):
    write_config(turns_env, "[guards]\nremoval = true\n")
    opencode_plugin.place()
    target = opencode_plugin.plugin_dir() / opencode_plugin.PLUGIN_FILE
    both = threading.Barrier(2)
    calls = []

    def answer(argv, **kwargs):
        cmd = tuple(argv)
        calls.append(cmd)
        if cmd in (("claude", "--version"), ("opencode", "--version")):
            both.wait(timeout=3)
        output = {"claude": b"2.1.296 (Claude Code)", "opencode": b"1.19.5"}
        if cmd == ("opencode", "debug", "config"):
            stdout = json.dumps({"plugin_origins": [{"spec": target.as_uri()}]}).encode()
        else:
            stdout = b"[]" if "plugin" in argv else output[argv[0]]
        return types.SimpleNamespace(returncode=0, stdout=stdout, stderr=b"")

    monkeypatch.setattr(moxi_proc, "run", answer)
    monkeypatch.setattr(doctor_commands, "_run", lambda argv: types.SimpleNamespace(
        returncode=0, stdout=answer(argv).stdout.decode(), stderr=""))
    rows = rows_by_name()
    assert rows["claude code"].state == "ok"
    assert rows["OpenCode binary (experimental host)"].state == "ok"
    assert rows["ACP opencode"].state == "ok"
    assert rows[opencode_plugin.ROW].state == "ok"
    assert sorted(calls) == [
        ("claude", "--version"), ("claude", "plugin", "list", "--json"),
        ("opencode", "--version"), ("opencode", "debug", "config")]


@pytest.fixture
def expire_probes_after(monkeypatch):
    """Advance the doctor's clock after the test sees the stalled probe start."""
    def arrange(ready):
        expired = threading.Event()
        start = doctor._start_reads
        began = time.monotonic()
        deadline_s = 1.0
        clock = types.SimpleNamespace(
            monotonic=lambda: began + (deadline_s if expired.is_set() else 0),
            time=time.time, perf_counter=time.perf_counter)
        # Codex's hook row reads the doctor's deadline too, so both share one clock.
        monkeypatch.setattr(doctor, "time", clock)
        monkeypatch.setattr(codex_user, "time", clock)
        monkeypatch.setattr(doctor, "PROBES_DEADLINE_S", deadline_s)

        def start_and_expire(settings, reads):
            ahead = start(settings, reads)
            ready()
            expired.set()
            return ahead

        monkeypatch.setattr(doctor, "_start_reads", start_and_expire)

    return arrange


@pytest.mark.parametrize(("probe", "late_names"), [
    ("claude version", ("claude code",)),
    ("opencode version", ("ACP opencode", "OpenCode binary (experimental host)",
                          opencode_plugin.ROW)),
    ("opencode plugin", (opencode_plugin.ROW,)),
    ("grok", (grok_user.ROW, grok_user.RUN_ROW)),
    ("codex run", (codex_user.RUN_ROW,)),
])
def test_the_core_doctor_keeps_turns_rows_with_an_unanswered_command(
    doctor_commands, monkeypatch, capsys, probe, late_names, tmp_path, expire_probes_after,
):
    release = threading.Event()
    blocked = ("ACP opencode",) if probe == "opencode version" else late_names
    entered = {name: threading.Event() for name in blocked}
    finished = {name: threading.Event() for name in blocked}
    opencode_plugin.place()
    plugin = opencode_plugin.plugin_dir() / opencode_plugin.PLUGIN_FILE

    def stall(name):
        if not release.is_set():
            entered[name].set()
            try:
                release.wait(PROC_WAIT_S)
            finally:
                finished[name].set()

    def open_version(argv, **kwargs):
        if "--version" in argv:
            if probe == "opencode version":
                stall("ACP opencode")
            stdout = b"1.19.5"
        else:
            if probe == "opencode plugin":
                stall(opencode_plugin.ROW)
            stdout = json.dumps({"plugin_origins": [{"spec": plugin.as_uri()}]}).encode()
        return types.SimpleNamespace(returncode=0, stdout=stdout, stderr=b"")

    def claude(argv):
        if probe == "claude version" and "--version" in argv:
            stall("claude code")
        return types.SimpleNamespace(
            returncode=0, stdout="[]" if "plugin" in argv else "2.1.296 (Claude Code)", stderr="")

    def grok(name):
        stall(name)
        return moxi_doctor.Row("turns", name, "ok", "Grok answered")

    def codex_run(env):
        stall(codex_user.RUN_ROW)
        return "ok", "Codex hook ran"

    monkeypatch.setattr(moxi_proc, "run", open_version)
    monkeypatch.setattr(doctor_commands, "_run", claude)
    if probe == "grok":
        monkeypatch.setattr(grok_user, "row", lambda: grok(grok_user.ROW))
        monkeypatch.setattr(grok_user, "run_row", lambda: grok(grok_user.RUN_ROW))
    if probe == "codex run":
        monkeypatch.setenv(codex_user.CODEX_HOME_ENV, str(tmp_path / "codex"))
        monkeypatch.setattr(codex_user, "find_program", lambda env=None: "stand-in")
        monkeypatch.setattr(codex_user, "ask", lambda *args, **kwargs: {})
        monkeypatch.setattr(codex_user, "_run_check", codex_run)
        codex_user.place()
    release.set()
    expected = [name for name in rows_by_name() if name not in late_names]
    release.clear()

    def ready():
        for name, event in entered.items():
            assert event.wait(PROC_WAIT_S), name

    expire_probes_after(ready)
    try:
        capsys.readouterr()
        moxi_main(["doctor", "turns", "--json"])
        rows = json.loads(capsys.readouterr().out)
        by_name = {row["name"]: row for row in rows if row["module"] == "turns"}
        assert "DOCTOR" not in by_name, by_name.get("DOCTOR")
        for name in late_names:
            late = by_name.pop(name)
            assert late["state"] == "warn", late
            assert late.get("problem") and late.get("fix_words"), late
            assert late["fix_command"] == "moxi doctor turns"
        assert [name for name in by_name if name in expected] == expected
    finally:
        release.set()
        for name, event in entered.items():
            if event.is_set():
                assert finished[name].wait(PROC_WAIT_S)


@pytest.mark.parametrize("probe", [
    "claude code",
    codex_user.ROW,
    pytest.param(codex_user.RUN_ROW, marks=pytest.mark.skipif(
        os.name != "nt", reason="a prequoted command uses a Windows job")),
])
def test_a_probe_the_doctor_gives_up_on_ends_its_child(
        doctor_commands, monkeypatch, tmp_path, probe, capsys, expire_probes_after):
    from moxi_turns import codex_appserver

    ready, release = (tmp_path / name for name in ("ready", "release"))
    hold = textwrap.dedent(f"""\
        import time
        from pathlib import Path
        release = Path({str(release)!r})
        until = time.monotonic() + 50
        while not release.exists() and time.monotonic() < until:
            time.sleep(0.01)
        """)
    script = textwrap.dedent(f"""\
        import os, subprocess, sys
        from pathlib import Path
        if sys.argv[1:2] == ["plugin"]:
            print("[]")
            raise SystemExit
        child = subprocess.Popen([sys.executable, "-I", "-c", {hold!r}])
        ready = Path({str(ready)!r})
        staging = ready.with_suffix(".tmp")
        staging.write_text(f"{{os.getpid()}} {{child.pid}}", encoding="utf-8")
        staging.replace(ready)
        """) + hold + "\nchild.wait()\n"
    program = console_script(tmp_path, "stand-in", script)
    let_read_finish = threading.Event()
    monkeypatch.setattr(opencode, "resolve_binary", lambda path=None: None)
    monkeypatch.setattr(doctor, "_found_command", lambda word: None)
    if probe == "claude code":
        monkeypatch.setattr(doctor_commands, "_claude", lambda: str(program))
    else:
        monkeypatch.setenv(codex_user.CODEX_HOME_ENV, str(tmp_path / "codex"))
        monkeypatch.setattr(codex_user, "find_program", lambda env=None: str(program))
        monkeypatch.setattr(codex_appserver, "program", lambda env=None: str(program))
        codex_user.place()

        def run_check(env):
            if probe == codex_user.RUN_ROW:
                doctor._probe_process(subprocess.list2cmdline([str(program)]),
                                      timeout_s=60, env=dict(os.environ))
            return "ok", "Codex hook ran"

        monkeypatch.setattr(codex_user, "_run_check", run_check)
        if probe == codex_user.ROW:
            # No socket is needed. Keep the app-server read pending until the test
            # lets the reader proceed, even if the doctor has already ended it.
            def no_socket(self, timeout):
                let_read_finish.wait(PROC_WAIT_S * 2)
                return False

            monkeypatch.setattr(codex_appserver.AppServer, "wait_for_socket", no_socket)
        else:
            monkeypatch.setattr(codex_user, "ask", lambda *args, **kwargs: {})

    processes = []

    def started_children():
        wait_for(ready.exists, timeout=PROC_WAIT_S)
        for pid in ready.read_text(encoding="utf-8").split():
            ident = moxi_proc.identity(int(pid))
            assert ident is not None and moxi_proc.alive(ident)
            processes.append(ident)

    expire_probes_after(started_children)
    try:
        capsys.readouterr()
        moxi_main(["doctor", "turns", "--json"])
        rows = {row["name"]: row for row in json.loads(capsys.readouterr().out)
                if row["module"] == "turns"}
        assert "DOCTOR" not in rows, rows.get("DOCTOR")
        assert rows[probe]["state"] == "warn"
        assert rows[probe]["fix_command"] == "moxi doctor turns"
        assert len(processes) == 2
        for ident in processes:
            wait_for(lambda: not moxi_proc.alive(ident), timeout=PROC_WAIT_S)
    finally:
        release.touch()
        let_read_finish.set()
        for ident in processes:
            wait_for(lambda: not moxi_proc.alive(ident), timeout=PROC_WAIT_S)


def test_the_transcript_mark_row_reads_the_last_record(monkeypatch):
    from moxi_turns import claude_host

    monkeypatch.setattr(claude_host, "read_field_record", lambda env=None: None)
    row = doctor._field_row()
    assert (row.state, row.detail) == ("ok", "not seen yet")
    monkeypatch.setattr(claude_host, "read_field_record",
                        lambda env=None: {"version": "2.1.999", "marked": True})
    row = doctor._field_row()
    assert row.state == "ok" and "2.1.999" in row.detail
    monkeypatch.setattr(claude_host, "read_field_record",
                        lambda env=None: {"version": "2.1.999", "marked": False})
    row = doctor._field_row()
    assert row.state == "warn" and "2.1.999" in row.detail
    assert row.problem == "Claude Code did not mark a message from turns as one that nobody typed"
    assert row.fix_words is None and row.fix_command is None


def test_the_announcement_declares_the_doctor_budget_and_store():
    modules.reset()
    found = modules.load("turns", interface=2)
    assert found.state == modules.PRESENT, found.reason
    assert module.INTERFACES == frozenset({2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16,
                                         17, 18, 19, 20, 21})
    fork_found = modules.load("turns", interface=3)
    assert fork_found.state == modules.PRESENT, fork_found.reason
    shell_found = modules.load("turns", interface=4)
    assert shell_found.state == modules.PRESENT, shell_found.reason
    assert module.DOCTOR == "moxi_turns.doctor:check"
    assert module.BUDGETS == {"hook_ms": 2.0}
    assert module.STORES["hook-times"]["path"] == hooktimes.FILE
    # The commands grant is stamped per launch and read by turns: declared in both.
    from moxi_turns.config import COMMANDS_ENV
    from moxi_turns.fork_context import FORK_OF_ENV

    assert COMMANDS_ENV in found.session_env and COMMANDS_ENV in module.INTERNAL_ENV
    assert FORK_OF_ENV in fork_found.session_env and FORK_OF_ENV in module.INTERNAL_ENV
    # A Pi launch's servers: stamped per launch and read by turns' Pi extension.
    from moxi_turns.additions import PI_MCP_ENV

    assert PI_MCP_ENV in found.session_env and PI_MCP_ENV in module.INTERNAL_ENV
    import moxi_turns

    assert callable(shell_found.api.codex_command_lookup)
    assert callable(shell_found.api.opencode_command_lookup)
    assert not hasattr(moxi_turns, "check") and "check" not in moxi_turns.__all__
    assert "Row" not in moxi_turns.__all__


def test_the_config_row(make_endpoint, turns_env, registry):
    make_endpoint()
    rows = rows_by_name()
    assert rows["config"].state == "ok" and "stop_handler.wait_ms 2000" in rows["config"].detail
    assert rows["endpoints"].detail.startswith("1 live")
    assert any(name.startswith("endpoint fake pid") for name in rows)
    write_config(turns_env, "[stop_handler]\nwait_ms = 'soon'\n")
    assert rows_by_name()["config"].state == "fail"
    write_config(turns_env, "[hold]\nwait_ms = 3000\n")
    row = rows_by_name()["config"]
    assert row.state == "fail" and "stop_handler.wait_ms" in row.detail
    write_config(turns_env, "[commands]\nallow = ['clear', 'clera']\n")
    row = rows_by_name()["config"]
    assert row.state == "warn" and "clera" in row.detail and row.fix
    assert row.problem == "Some commands allowed in the turns settings are not session commands"
    assert row.fix_words == "Set commands.allow to only clear, exit and compact"
    assert row.fix_command is None


def test_an_endpoint_that_dropped_a_tools_input_and_result_gets_a_warn_row(
        make_endpoint, turns_env, registry, monkeypatch):
    ep, _ = make_endpoint()
    rows = rows_by_name()
    assert not any(name.endswith(": after-tool drops") for name in rows)
    monkeypatch.setattr(ep._after_tool, "dropped",
                        lambda: {"cloud.rows:after": 2, "a.rows:after": 1})
    row = next(r for name, r in rows_by_name().items() if name.endswith(": after-tool drops"))
    assert row.name.startswith("endpoint fake pid")
    assert row.state == "warn" and row.fix
    assert row.problem == "Some tool calls were too large to hand to a module's listener"
    assert row.fix_words == ("In that module, read those results another way, or leave the tool "
                             "out of the listener's tools option")
    assert row.fix_command is None
    assert "a.rows:after 1, cloud.rows:after 2" in row.detail and "4 MiB" in row.detail


def test_the_short_codex_wait_row_explains_the_minimum():
    from moxi_turns.codex_window import READY_WAIT_KEY, READY_WAIT_LEAST_S

    [row] = doctor._ready_wait_rows({READY_WAIT_KEY: READY_WAIT_LEAST_S - 1})
    assert row.state == "warn" and row.name == READY_WAIT_KEY
    assert row.problem == "The Codex wait setting is too short, so turns uses the shortest it allows"
    assert row.fix_words == "Set the Codex wait to the shortest turns allows"
    assert row.fix_command == f"moxi config set turns {READY_WAIT_KEY} {READY_WAIT_LEAST_S}"


def test_a_check_that_raises_has_its_own_sentence(turns_env, monkeypatch, registry):
    target = "moxi_turns.pi_setup:rows"

    def broken():
        raise RuntimeError("probe failed")

    monkeypatch.setattr(pi_setup, "rows", broken)
    monkeypatch.setattr(doctor, "ADAPTER_ROWS", (target,))
    row = rows_by_name()[target]
    assert row.state == "fail" and "RuntimeError: probe failed" in row.detail
    assert row.problem == "One of turns' checks could not run"
    assert row.fix_words is None and row.fix_command is None


def only_profile(monkeypatch, profile):
    """Make `profile` the one ACP profile, without the ones turns ships."""
    monkeypatch.setattr(profiles, "_load", lambda: None)
    monkeypatch.setattr(profiles, "_PROFILES", {profile.name: profile})


def test_the_base_acp_row_checks_command_pin_and_selected_protocol(monkeypatch):
    profile = profiles.Profile(
        name="sample",
        title="Sample",
        command=lambda _settings, _env: ("sample-acp",),
        tested="1.2.3",
        version_cmd=("sample-acp", "--version"),
        guard_list_tested="1.2.3",
    )
    only_profile(monkeypatch, profile)
    monkeypatch.setattr(doctor, "_found_command", lambda _word: "/bin/sample-acp")
    monkeypatch.setattr(
        moxi_proc, "run",
        lambda *_args, **_kwargs: types.SimpleNamespace(
            returncode=0, stdout=b"sample-acp 1.2.3\n", stderr=b""),
    )
    records = [(object(), {}, {"harness": "sample", "started": 20.0,
                               "protocol_version": 1, "agent_version": "1.2.3"})]
    rows = list(doctor._acp_rows({}, records))  # noqa: SLF001 -- doctor seam test
    assert [row.name for row in rows] == ["ACP sample", "ACP sample MCP"]
    assert rows[0].state == "ok"
    assert "command /bin/sample-acp" in rows[0].detail
    assert "version 1.2.3" in rows[0].detail
    assert "tested 1.2.3; ACP v1" in rows[0].detail
    assert "guard tool list read from 1.2.3" in rows[0].detail


@pytest.mark.parametrize(("returncode", "stdout", "detail", "sentence"), [
    (1, b"sample 1.0", "version command exited 1", "This agent's version command failed"),
    (0, b"sample", "version not found", "This agent's version command gave no version"),
    (0, b"sample 2.0", "version 2.0", "This agent's version is not the one turns was tested with"),
])
def test_acp_version_warnings_say_what_went_wrong(monkeypatch, returncode, stdout, detail,
                                                 sentence):
    profile = profiles.test_profile(("sample",))
    only_profile(monkeypatch, profile)
    monkeypatch.setattr(doctor, "_found_command", lambda word: word)
    monkeypatch.setattr(moxi_proc, "run", lambda *_args, **_kwargs: types.SimpleNamespace(
        returncode=returncode, stdout=stdout, stderr=b""))
    row = next(doctor._acp_rows({}, []))
    assert row.state == "warn" and detail in row.detail
    assert row.problem == sentence
    assert row.fix_words is None and row.fix_command is None


def test_acp_reach_row_explains_why_a_launch_would_be_refused(guard_group):
    from dataclasses import replace

    profile = replace(profiles.test_profile(("sample",)), guard_reach=lambda *_args:
                      profiles.GuardReach("some calls are out of reach", refuse="a gap"))
    row = doctor._acp_reach_row(profile)
    assert row.state == "fail" and "a launch here is refused: a gap" in row.detail
    assert row.problem == "A launch here would be refused, because the guards cannot check every call"
    assert row.fix_words is None and row.fix_command is None


@pytest.mark.parametrize("hooks", [False, True], ids=["guard row", "hook guard row"])
@pytest.mark.parametrize(("outcome", "detail", "sentence"), [
    ("refuse", "the guard cannot cover a tool",
     "A launch here would be refused, because the guards cannot check every call"),
    ("error", "the pre-launch guard check failed: RuntimeError: broken check",
     "The guard check before a launch failed"),
])
def test_acp_guard_rows_distinguish_a_refusal_from_a_failed_check(
        monkeypatch, hooks, outcome, detail, sentence):
    from dataclasses import replace

    def guard_check(_launch):
        if outcome == "error":
            raise RuntimeError("broken check")
        return "the guard cannot cover a tool"

    profile = replace(profiles.test_profile(("sample",)), guard_check=guard_check)
    monkeypatch.setattr(doctor, "_guard_launch", lambda *_args: types.SimpleNamespace(argv=("sample",)))
    monkeypatch.setattr(doctor, "_found_command", lambda word: word)
    row = doctor._acp_hook_guard_row(profile) if hooks else doctor._acp_guard_row(profile, {})
    assert row.state == "fail" and row.detail == detail
    assert row.problem == sentence
    assert row.fix_words is None and row.fix_command is None


@pytest.mark.parametrize(
    ("override", "found", "expected"),
    [
        (("npx", "-y", "@example/acp@2.0.0"), "/tools/npx",
         ("/tools/npx", "-y", "@example/acp@2.0.0", "--version")),
        (("/tools/sample-acp",), "/tools/sample-acp",
         ("/tools/sample-acp", "--version")),
    ],
)
def test_the_base_acp_row_versions_the_command_in_use(
        monkeypatch, override, found, expected):
    profile = profiles.Profile(
        name="sample",
        title="Sample",
        command=lambda _settings, _env: ("npx", "-y", "@example/acp@1.0.0"),
        tested="9.9",
        version_cmd=("npx", "-y", "@example/acp@1.0.0", "--version"),
    )
    only_profile(monkeypatch, profile)
    monkeypatch.setattr(doctor, "_found_command", lambda _word: found)
    seen = []

    def run(cmd, **_kwargs):
        seen.append(cmd)
        return types.SimpleNamespace(returncode=0, stdout=b"sample-acp 9.9\n", stderr=b"")

    monkeypatch.setattr(moxi_proc, "run", run)
    settings = {"acp.commands": {"sample": list(override)}}
    rows = list(doctor._acp_rows(settings, []))  # noqa: SLF001 -- doctor seam test
    assert seen == [expected]
    assert rows[0].state == "ok"


def test_a_profile_can_version_the_platforms_resolved_launch_command(monkeypatch):
    profile = profiles.Profile(
        name="sample",
        title="Sample",
        command=lambda _settings, _env: ("/tools/sample-bin.exe", "acp"),
        tested="9.9",
        version_cmd=("sample", "--version"),
        version_from_command=True,
    )
    only_profile(monkeypatch, profile)
    monkeypatch.setattr(doctor, "_found_command", lambda word: word)
    seen = []

    def run(cmd, **_kwargs):
        seen.append(cmd)
        return types.SimpleNamespace(returncode=0, stdout=b"sample 9.9\n", stderr=b"")

    monkeypatch.setattr(moxi_proc, "run", run)
    rows = list(doctor._acp_rows({}, []))  # noqa: SLF001 -- doctor seam test
    assert seen == [("/tools/sample-bin.exe", "--version")]
    assert rows[0].state == "ok"


@pytest.mark.parametrize(
    ("override", "expected"),
    [
        (("/tools/other-acp",), ("/tools/other-acp", "--version")),
        (("node", "/tools/other-acp.js"),
         ("/tools/node", "/tools/other-acp.js", "--version")),
    ],
)
def test_an_override_replaces_a_separate_default_version_command(
        monkeypatch, override, expected):
    profile = profiles.Profile(
        name="sample",
        title="Sample",
        command=lambda _settings, _env: ("python", "/tools/sample-acp.py"),
        tested="9.9",
        version_cmd=("python", "--version"),
    )
    only_profile(monkeypatch, profile)
    monkeypatch.setattr(
        doctor, "_found_command",
        lambda word: word if os.path.dirname(word) else f"/tools/{word}",
    )
    monkeypatch.setattr(profiles.shutil, "which", lambda word, path=None: word
                        if os.path.dirname(word) else f"/tools/{word}")
    seen = []

    def run(cmd, **_kwargs):
        seen.append(cmd)
        return types.SimpleNamespace(returncode=0, stdout=b"sample-acp 9.9\n", stderr=b"")

    monkeypatch.setattr(moxi_proc, "run", run)
    settings = {"acp.commands": {"sample": list(override)}}
    rows = list(doctor._acp_rows(settings, []))  # noqa: SLF001 -- doctor seam test
    assert seen == [expected]
    assert rows[0].state == "ok"


@pytest.mark.parametrize(("found", "state", "said"), [
    ("/tools/sample", "warn", "a saved switch is on"),
    (None, "off", "Sample isn't installed here; a saved switch is on"),
])
def test_a_harness_not_installed_here_warns_of_nothing(monkeypatch, found, state, said):
    profile = profiles.Profile(
        name="sample",
        title="Sample",
        command=lambda _settings, _env: ("sample", "acp"),
        tested="9.9",
        version_cmd=("sample", "--version"),
        doctor_rows=lambda _env: [("ACP sample switch", "warn", "a saved switch is on"),
                                  ("ACP sample sign-in", "ok", "signs in in a terminal")],
    )
    only_profile(monkeypatch, profile)
    monkeypatch.setattr(doctor, "_found_command", lambda _word: found)
    monkeypatch.setattr(moxi_proc, "run", lambda _cmd, **_kwargs: types.SimpleNamespace(
        returncode=0, stdout=b"sample 9.9\n", stderr=b""))
    rows = {row.name: row for row in doctor._acp_rows({}, [])}  # noqa: SLF001 -- doctor seam test
    assert (rows["ACP sample switch"].state, rows["ACP sample switch"].detail) == (state, said)
    assert rows["ACP sample sign-in"].state == "ok"


def test_a_sweep_keeps_a_live_orphans_agent_record(tmp_path, monkeypatch):
    from moxi_turns import protocol

    endpoint_dir = tmp_path / "ep"
    endpoint_dir.mkdir()
    (endpoint_dir / protocol.HELLO).write_text("{}")
    (endpoint_dir / protocol.ACP_AGENT).write_text(
        json.dumps({"harness": "sample", "pid": 42, "started": 10.0}))
    monkeypatch.setattr(moxi_proc, "alive", lambda _identity: True)
    protocol.remove_endpoint_dir(endpoint_dir)
    assert (endpoint_dir / protocol.ACP_AGENT).exists()
    assert not (endpoint_dir / protocol.HELLO).exists()
    monkeypatch.setattr(moxi_proc, "alive", lambda _identity: False)
    protocol.remove_endpoint_dir(endpoint_dir)
    assert not endpoint_dir.exists()


def test_the_doctor_reports_but_does_not_stop_an_orphaned_acp_agent(monkeypatch):
    record = {"harness": "sample", "pid": 42, "started": 10.0}
    seen = []
    monkeypatch.setattr(moxi_proc, "alive", lambda identity: seen.append(identity) or True)
    rows = list(doctor._orphaned_acp_rows(  # noqa: SLF001 -- doctor seam test
        [(object(), {}, record)], set()))
    assert [(identity.pid, identity.started) for identity in seen] == [(42, 10.0)]
    assert len(rows) == 1 and rows[0].state == "warn"
    assert rows[0].name == "orphaned sample agent pid 42"
    assert "sends no signal" in rows[0].detail


def test_the_start_list_rows(turns_env, registry, tmp_path, monkeypatch):
    # notes stands for a listed module that is not installed, whatever this environment
    # holds.
    real_present = modules.present
    monkeypatch.setattr(modules, "present", lambda name: name != "notes" and real_present(name))
    registry["entries"] = [Entry("comms", [("start", "listener_targets:comms")]),
                           Entry("fleet", [("start", "listener_targets:cache",
                                            {"listed_only": True})]),
                           Entry("other", [("start", "listener_targets:cache")])]
    registry["lines"] = {"tunnel": "an address others can reach."}
    missing = tmp_path / "gone.md"
    unrunnable = tmp_path / "plain"
    unrunnable.write_text("#!/bin/sh\n")
    write_config(turns_env, f"[start]\norder = ['comms', 'notes', '{missing}', "
                            f"'run:{unrunnable}']\n")
    rows = rows_by_name()
    assert rows["start list"].state == "ok"
    # Windows has no execute bit: there the plain file is a run entry it asks.
    asks = "asks comms" if os.name == "posix" else f"asks comms, run:{unrunnable}"
    # What a start asks besides the list is named too: a module off the list, and a
    # package that only announces a line.
    assert rows["start list"].detail.startswith(
        f"{asks}; besides the list, other, tunnel; skipped ")
    assert "notes: not installed" in rows["start list"].detail
    assert f"fleet: {listeners.SKIPPED_LISTED_ONLY}" in rows["start list"].detail
    # A module off the list is asked all the same, so nothing warns for it.
    assert "start list: other" not in rows and "start list: tunnel" not in rows
    # A row asked only while its module is listed adds nothing while it is not.
    off = rows["start list: fleet"]
    assert off.state == "warn"
    assert off.detail == ("the start row of fleet is asked only while fleet is on "
                          "start.order, and it is not, so it adds no start context")
    assert off.problem == ("A module's start context reaches no session because its "
                           "start row is asked only while the module is on the start list")
    assert off.fix_words == "Add fleet to start.order" and off.fix_command is None
    assert off.fix == "Add fleet to start.order"
    assert rows[f"start list: {missing}"].state == "warn"
    assert "does not exist" in rows[f"start list: {missing}"].detail
    if os.name == "posix":
        run_row = rows[f"start list: run:{unrunnable}"]
        assert run_row.state == "warn"
        assert run_row.detail == "this run entry adds nothing: is not executable"
        assert run_row.problem == "A program on the start list adds nothing"
        assert run_row.fix_words == "Correct the path in start.order, or remove it"
        assert run_row.fix_command is None
    else:
        assert f"start list: run:{unrunnable}" not in rows


def test_the_doctor_warns_for_fleet_and_turns_own_line_only_while_off_the_list(
        turns_env, registry):
    from importlib import metadata

    from moxi_turns import guards

    # turns' own row, as its distribution registers it, and a row like fleet's.
    (own,) = [ep for ep in metadata.entry_points(group=listeners.GROUP) if ep.name == "turns"]
    assert own.value == "moxi_turns.guards"
    assert [options for events, _, *rest in guards.LISTENERS if "start" in events
            for options in rest] == [{"listed_only": True}]
    registry["entries"] = [Entry("turns", list(guards.LISTENERS)),
                           Entry("fleet", [("start", "listener_targets:cache",
                                            {"listed_only": True})]),
                           Entry("machines", [("start", "listener_targets:cache")])]
    for order in ([], ["comms"], ["launcher", "comms", "notes", "directories", "memory"]):
        write_config(turns_env, f"[start]\norder = {order!r}\n")
        rows = rows_by_name()
        assert rows["start list: fleet"].state == rows["start list: turns"].state == "warn"
        assert "asked only while turns is on start.order" in rows["start list: turns"].detail
        assert "start list: machines" not in rows
        assert "besides the list, machines" in rows["start list"].detail
        assert not any("adds no start context" in row.detail and "machines" in row.detail
                       for row in rows.values())
    # The shipped list names fleet, and a list may name turns: then neither warns.
    write_config(turns_env, "[start]\norder = ['machines', 'turns', 'fleet']\n")
    rows = rows_by_name()
    assert rows["start list"].detail == "asks machines, turns, fleet"
    assert not [name for name in rows if name.startswith("start list: ")]


def test_the_start_list_row_names_what_start_left_out_silences(turns_env, registry):
    registry["entries"] = [Entry("comms", [("start", "listener_targets:comms")]),
                           Entry("machines", [("start", "listener_targets:cache")])]
    write_config(turns_env, "[start]\norder = ['comms']\nleft_out = ['machines', 'gone']\n")
    rows = rows_by_name()
    assert rows["start list"].state == "ok"
    assert rows["start list"].detail == (
        f"asks comms; besides the list, machines; skipped machines: "
        f"{listeners.SKIPPED_LEFT_OUT}")
    assert "start list: machines" not in rows


def test_the_listener_rows(turns_env, registry):
    registry["entries"] = [Entry("early", [("tool", "x.y:z")]),
                           Entry("later", [("start", "x.y:z", {"floor": "x.y:f",
                                                                 "later": 1})]),
                           Entry("fine", [(("ready", "prompt"), "x.y:z")])]
    rows = rows_by_name()
    assert rows["listener early"].state == "fail"
    assert "kept for a later turns" in rows["listener early"].detail
    assert rows["listener early"].problem == "Turns could not use a module's listeners"
    assert rows["listener early"].fix_words is None and rows["listener early"].fix_command is None
    assert rows["listener fine"].state == "ok"
    assert rows["listener fine"].detail == "registered for prompt, ready"
    later = [r for r in doctor.check() if r.name == "listener later"]
    assert {r.state for r in later} == {"ok", "warn"}
    warn = next(r for r in later if r.state == "warn")
    assert warn.problem == "Turns ignores part of a module's listener registration"
    assert warn.fix_words is None and warn.fix_command is None


def test_a_v1_dir_is_named_and_left(turns_env, registry):
    old = client.runtime_dir() / "claude-old"
    old.mkdir(parents=True)
    (old / "hello.json").write_text(json.dumps({"v": 1}))
    rows = rows_by_name()
    row = rows[f"endpoints: v1 {old}"]
    assert row.state == "warn" and "Reload that session's plugins" in row.fix
    assert row.problem == "An old endpoint directory from turns 0.1 is left behind"
    assert old.exists()


def test_with_no_samples_each_harness_reads_none_recorded(turns_env, registry):
    rows = rows_by_name()
    for harness in ("claude", "codex"):
        assert rows[f"hook time: {harness}"].state == "ok"
        assert "no hook times recorded" in rows[f"hook time: {harness}"].detail
    assert not any("opencode" in name and "hook time" in name for name in rows)


# -- hook times ------------------------------------------------------------------------------

def samples(harness, event, values, at=None):
    at = time.time() if at is None else at
    return [hooktimes.Sample(harness, event, float(v), at) for v in values]


def test_rows_against_a_fake_floor():
    floors = []

    def floor():
        floors.append(1)
        return 10.0

    data = (samples("claude", "classic.Stop", range(1, 31))          # p90 27 > 20
            + samples("claude", "turn.start", [5] * 25)               # p90 5 <= 20
            + samples("claude", "classic.SessionStart", [100] * 3)    # too few
            + samples("codex", "Stop", [5] * 20))                     # +10 floor each: 15
    rows = {r.name: r for r in hooktimes.rows(data, budget=2.0, floor=floor)}
    stop = rows["hook time: claude classic.Stop"]
    assert stop.state == "warn" and "p50 15.0 ms, p90 27.0 ms over 30 samples" in stop.detail
    assert stop.problem == "Turns' hooks make the agent wait longer than they should"
    assert stop.fix_words is None and stop.fix_command is None
    assert "floor 10.0 ms, budget 2 x floor = 20.0 ms" in stop.detail
    assert rows["hook time: claude turn.start"].state == "ok"
    few = rows["hook time: claude classic.SessionStart"]
    assert few.state == "ok" and few.detail == "too few samples (3) to judge"
    codex = rows["hook time: codex Stop"]
    assert codex.state == "ok" and "p90 15.0 ms" in codex.detail and "adds the floor" in codex.detail
    assert floors == [1]                                    # measured once, in the run


def test_the_floor_is_not_measured_without_enough_samples():
    def floor():
        raise AssertionError("measured")

    rows = hooktimes.rows(samples("claude", "turn.start", [1] * 5), budget=2.0, floor=floor)
    assert [r.state for r in rows] == ["ok", "ok"]


def test_the_floor_is_the_cores(monkeypatch):
    monkeypatch.setattr(moxi_doctor, "floor_ms", lambda: 12.5)
    assert hooktimes.floor_ms() == 12.5
    rows = hooktimes.rows(samples("claude", "turn.start", [30] * 20), budget=2.0)
    assert rows[0].state == "warn" and "floor 12.5 ms" in rows[0].detail


def test_a_recorder_writes_once_a_flush_and_the_reader_keeps_the_window(tmp_path):
    path = tmp_path / "hook-times.jsonl"
    rec = hooktimes.Recorder("claude", path=path)
    rec.add("turn.start", 3.5)
    rec.add("turn.start", -1)                  # dropped
    rec.add("turn.start", float("nan"))        # dropped
    rec.add("classic.Stop", 9, at=time.time() - 2 * 86400)
    assert not path.exists()
    assert rec.flush() == 2
    lines = [json.loads(line) for line in path.read_text().splitlines()]
    assert lines[0]["harness"] == "claude" and lines[0]["event"] == "turn.start"
    got = hooktimes.read(path)
    assert [(s.event, s.ms) for s in got] == [("turn.start", 3.5)]
    rec.add("turn.start", 4)
    rec.close()
    assert len(hooktimes.read(path)) == 2


def test_the_store_lives_in_turns_state(state_home):
    path = hooktimes.store_path()
    assert path.name == hooktimes.FILE and path.is_relative_to(state_home)


def test_the_codex_host_times_a_ping_from_its_stamp(monkeypatch, tmp_path):
    from moxi_turns.results import StopFacts

    class Harness:
        session_id = "thread-1"

        def __init__(self):
            self.endpoint = types.SimpleNamespace(ready=lambda *a, **k: None,
                                                  prompt=lambda *a, **k: None,
                                                  on_stop=lambda facts: None)

        def foreign_hook(self, event, session_id):
            pass

        def stop_facts(self, frame):
            return StopFacts(turn_id=None, session_id="thread-1")

        def stop_answered(self, turn_id):
            pass

    rec = hooktimes.Recorder("codex", path=tmp_path / "h.jsonl")
    if codex_hooks.answers_over_ipc():
        server = codex_hooks.IpcHookServer(
            Harness(), codex_hooks.hooks_name("codex-0123456789ab"), times=rec).start()
    else:
        server = codex_hooks.HookServer(Harness(), Path(short_root()) / "h.sock", times=rec).start()
    try:
        monkeypatch.setattr(codex_hooks, "_STARTED", time.time() - 0.25)
        for event, data in (("UserPromptSubmit", {"session_id": "thread-1"}),
                            ("UserPromptSubmit", {"session_id": "another"})):
            monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(data)))
            monkeypatch.setattr(sys, "stdout", io.StringIO())
            assert codex_hooks.main(["--socket", server.address, event]) == 0
    finally:
        server.stop()
    got = hooktimes.read(tmp_path / "h.jsonl")
    assert [(s.harness, s.event) for s in got] == [("codex", "UserPromptSubmit")]
    assert 250 <= got[0].ms < 5000


def test_the_claude_leg_takes_hook_times_beside_its_handler(tmp_path):
    from claude_runner import post
    from moxi_dev.testing import short_root

    rec = hooktimes.Recorder("claude", path=tmp_path / "h.jsonl")
    seen = []
    # The test's short directory: a socket path under pytest's temp may pass 107 bytes.
    server = claude_leg.LegServer(os.path.join(short_root(), "mod.sock"),
                                  lambda path, body: seen.append(path) or {},
                                  times=rec).start()
    try:
        status, answer = post(server.path, claude_leg.PATH_HOOK_TIMES, {"samples": [
            {"event": "classic.Stop", "ms": 12.5}, {"event": "gate prompt.submit", "ms": 1},
            {"event": "bad", "ms": "x"}]})
        assert status == 200 and answer == {"ok": True}
        assert post(server.path, claude_leg.PATH_HOOK_TIMES, {})[0] == 400
    finally:
        server.close()
    assert seen == []
    got = hooktimes.read(tmp_path / "h.jsonl")
    assert [(s.harness, s.event, s.ms) for s in got] == [
        ("claude", "classic.Stop", 12.5), ("claude", "gate prompt.submit", 1.0)]


# -- guards, floors and the removal guard's Claude Code version ---------------------------

class GuardEntry:
    """A `moxi.turns.guards` entry point: its module's `GUARDS`, or an exception."""

    def __init__(self, name, guards_, delay=0.0):
        self.name = name
        self._guards = guards_
        self._delay = delay

    def load(self):
        if self._delay:
            time.sleep(self._delay)
        if isinstance(self._guards, Exception):
            raise self._guards
        return types.SimpleNamespace(GUARDS=self._guards)


@pytest.fixture
def guard_group(monkeypatch):
    """The guard group the doctor reads, set by the test; switches and `sessions`
    functions read off unless the test names them in `switches` and `sessions`."""
    from moxi_turns import guards

    holder = {"entries": [], "switches": {}, "sessions": {}}
    real = guards.load

    def load(on=None, *, entries=None, switches=None, sessions=None, env=None):
        def read(module, key):
            return holder["switches"].get((module, key), (False, None))

        def answer(target):
            return holder["sessions"].get(target, (False, None))
        return real(on, entries=holder["entries"] if entries is None else entries,
                    switches=switches or read, sessions=sessions or answer, env=env)

    monkeypatch.setattr(guards, "load", load)
    return holder


def a_guard(name, **kw):
    from moxi_turns.guards import Guard

    kw.setdefault("calls", {"claude": ("Bash",), "codex": ("shell",)})
    kw.setdefault("deny", "no")
    return Guard(name, **kw)


def judge_ok(call):
    return None


def guard_rows():
    return {name: row for name, row in rows_by_name().items()
            if name == "guards" or name.startswith("guard ")}


def test_with_no_guard_on_the_shipped_guards_read_off_with_their_switch(
        turns_env, registry):
    rows = guard_rows()
    assert rows["guards"].state == "ok" and rows["guards"].detail == "no guard is on"
    for gid, key in [("turns.removal", "guards.removal"),
                     ("turns.kill", "kill_guard.enabled"),
                     ("turns.no-nested-agents", "guards.no_nested_agents"),
                     ("turns.question-mode", "guards.question_mode")]:
        row = rows[f"guard {gid}"]
        assert row.state == "off" and row.detail
        assert row.fix == f"moxi config set turns {key} true"


def test_the_guards_a_launch_turns_on_read_off_with_no_command_to_turn_them_on(
        turns_env, registry):
    from moxi_turns import guards

    rows = guard_rows()
    for gid in ("turns.run-limit", "turns.tool-list"):
        row = rows[f"guard {gid}"]
        shipped = {f"turns.{g.name}": g for g in guards.GUARDS}[gid]
        assert row.state == "off" and row.fix is None
        assert row.detail == (f"{shipped.doc.rstrip('.')}; a launch turns it on, in each "
                              "session it stamps")
    for name, row in rows.items():
        if name.startswith("guard turns."):
            assert "--add" not in (row.fix or ""), row
    # A guard with a switch keeps its command.
    assert rows["guard turns.removal"].fix == "moxi config set turns guards.removal true"


def test_another_modules_guard_by_its_sessions_function_keeps_its_line_and_fix(
        turns_env, registry, guard_group):
    guard_group["entries"] = [GuardEntry("mod", [
        a_guard("seat", sessions="pkg.mod:seat", doc="Seat guard.")])]
    row = guard_rows()["guard mod.seat"]
    assert (row.state, row.detail) == ("off", "Seat guard; it also runs in each session "
                                              "pkg.mod:seat picks")
    assert row.fix == "moxi config set turns guards.run --add mod.seat"


def test_a_guard_on_names_its_source_and_where_it_runs(turns_env, registry, guard_group,
                                                       harnesses_here):
    guard_group["entries"] = [GuardEntry("mod", [
        a_guard("both"), a_guard("claude-only", calls={"claude": ("Bash",)}),
        a_guard("by-switch", switch="mod.switch"), a_guard("idle", doc="Idle guard.")])]
    guard_group["switches"][("mod", "mod.switch")] = (True, None)
    write_config(turns_env, "[guards]\nrun = ['mod.both', 'mod.claude-only']\n")
    rows = guard_rows()
    detail = rows["guards"].detail
    assert ("mod.both (call step, on by guards.run): runs claude in the runner, codex "
            "behind the hook") in detail
    assert "mod.claude-only (call step, on by guards.run): runs claude in the runner" in detail
    assert "mod.by-switch (call step, on by its switch)" in detail
    assert rows["guard mod.claude-only: codex"].state == "ok"
    assert "covers no call on codex" in rows["guard mod.claude-only: codex"].detail
    assert "guard mod.both: codex" not in rows and "guard mod.both: claude" not in rows
    for gid in ("mod.both", "mod.claude-only", "mod.by-switch"):
        row = rows[f"guard {gid}: opencode"]
        assert row.state == "ok" and "plugin isn't in place for opencode" in row.detail
    idle = rows["guard mod.idle"]
    assert (idle.state, idle.detail) == ("off", "Idle guard.")
    assert idle.fix == "moxi config set turns guards.run --add mod.idle"
    assert not any(r.state in ("fail", "warn") for r in rows.values())


@pytest.mark.parametrize("left", [False, True], ids=["nothing placed", "left from before"])
def test_a_guard_on_runs_nowhere_on_a_harness_not_installed_here(
        turns_env, registry, guard_group, no_harnesses, left):
    if left:
        codex_user.place(ping=["/opt/moxi/bin/moxi-turns-ping", "--guards-only", "--harness",
                               "codex"])
        opencode_plugin.place(ping=["/opt/moxi/bin/moxi-turns-ping", "--guards-only",
                                    "--harness", "opencode"])
    guard_group["entries"] = [GuardEntry("mod", [
        a_guard("all", calls={"claude": ("Bash",), "codex": ("shell",),
                              "opencode": ("bash",)})])]
    write_config(turns_env, "[guards]\nrun = ['mod.all']\n")
    rows = rows_by_name()
    assert rows["guards"].detail == ("mod.all (call step, on by guards.run): runs claude in "
                                     "the runner")
    for harness, said in [("codex", codex_user.NOT_INSTALLED),
                          ("opencode", opencode_plugin.NOT_INSTALLED)]:
        row = rows[f"guard mod.all: {harness}"]
        assert (row.state, row.detail) == ("ok", f"on, but {said}, so it runs nowhere there")
    # The hook and plugin rows say the same of each harness.
    assert rows[codex_user.ROW].state == "off"
    assert rows[codex_user.ROW].detail.startswith(codex_user.NOT_INSTALLED)
    assert rows[opencode_plugin.ROW].state == "off"
    assert rows[opencode_plugin.ROW].detail.startswith(opencode_plugin.NOT_INSTALLED)
    command = rows["Codex hook command"]
    assert (command.state, command.fix) == ("off", None)
    assert command.detail == f"{codex_user.NOT_INSTALLED}, so turns places no hook for it"
    assert not any(r.state in ("fail", "warn") for name, r in rows.items()
                   if name.startswith(("guard", "Codex hook", "OpenCode plugin")))
    pi_row = rows[pi_setup.ROW]
    assert (pi_row.state, pi_row.fix) == ("off", None)
    assert pi_row.detail.startswith(pi_setup.NOT_INSTALLED)
    assert not any(r.state == "fail" for name, r in rows.items() if name.startswith("Pi"))


@pytest.mark.parametrize("left", [False, True], ids=["nothing placed", "left from before"])
def test_a_guard_on_runs_nowhere_on_claude_not_installed_here(
        turns_env, registry, guard_group, harnesses_here, monkeypatch, left):
    from moxi_turns import claude_setup

    if left:
        claude_setup.place_copy()
        claude_setup.write_endpoint_file()
    monkeypatch.setattr(claude_setup, "_claude", lambda: None)
    guard_group["entries"] = [GuardEntry("mod", [
        a_guard("all", calls={"claude": ("Bash",), "codex": ("shell",),
                              "opencode": ("bash",)})])]
    write_config(turns_env, "[guards]\nrun = ['mod.all']\n")
    opencode_plugin.place(ping=["/opt/moxi/bin/moxi-turns-ping", "--guards-only",
                                "--harness", "opencode"])
    rows = rows_by_name()
    assert rows["guards"].detail == ("mod.all (call step, on by guards.run): runs codex "
                                     "behind the hook, opencode in the plugin")
    said = claude_setup.NOT_INSTALLED
    row = rows["guard mod.all: claude"]
    assert (row.state, row.detail) == ("ok", f"on, but {said}, so it runs nowhere there")
    # The plugin, placed copy and endpoint.json rows say the same, with no fix.
    for name in ("claude plugin moxi-turns", "claude plugin moxi-turns-gate",
                 claude_setup.PLACED_ROW, claude_setup.ENDPOINT_ROW):
        assert (rows[name].state, rows[name].fix) == ("off", None), rows[name]
        assert rows[name].detail.startswith(said)
        assert ("from before" in rows[name].detail) is left
    assert "claude installed runner" not in rows
    assert not any(r.state in ("fail", "warn") for name, r in rows.items()
                   if name.startswith(("guard", "claude")))


def test_the_codex_hook_command_row_names_the_ping_where_codex_is(harnesses_here):
    row = next(r for r in codex.rows() if r.name == "Codex hook command")
    assert row.state == "ok" and "moxi-turns-ping" in row.detail, row
    assert row.problem is None and row.fix is None


def test_the_codex_hook_command_row_fails_when_the_ping_script_is_missing(monkeypatch):
    from moxi.doctor import Row

    monkeypatch.setattr(codex_user, "installed", lambda env=None: True)

    def missing(name):
        raise FileNotFoundError(f"{name} is not installed in this environment")

    monkeypatch.setattr(codex, "script", missing)
    monkeypatch.setattr(codex_user, "row", lambda *args, **kwargs: Row(
        "turns", "Codex hook", "off", "not this test"))
    monkeypatch.setattr(codex_user, "run_row", lambda *args, **kwargs: Row(
        "turns", "Codex hook runs", "off", "not this test"))
    monkeypatch.setattr(codex_user, "switch_row", lambda *args, **kwargs: None)
    row = next(item for item in codex.rows() if item.name == "Codex hook command")
    assert row.state == "fail" and "moxi-turns-ping" in row.detail
    assert row.problem == ("The program that checks Codex calls for turns is missing "
                           "from this install")
    assert row.fix_words == ("Reinstall the moxi-turns package with the tool that installed "
                             "Moxi; moxi install turns only runs its setup again")
    assert row.fix_command is None and row.fix == row.fix_words


def test_guards_on_the_list_that_do_not_load_fail(turns_env, registry, guard_group):
    guard_group["entries"] = [
        GuardEntry("mod", [a_guard("alias", calls={"codex": ("Agent",)}),
                           a_guard("nojudge", judge="nowhere_at_all.mod:judge"),
                           a_guard("judged", judge="test_doctor:judge_ok"),
                           a_guard("unlisted-alias", calls={"codex": ("Write",)})]),
        GuardEntry("broken", ImportError("no such module"))]
    write_config(turns_env, "[guards]\nrun = ['mod.alias', 'mod.nojudge', 'mod.judged', "
                            "'broken.g', 'mod.typo']\n")
    rows = guard_rows()
    alias = rows["guard mod.alias"]
    assert alias.state == "fail" and "spawn_agent" in alias.detail
    assert alias.problem == "This guard is set to run, but it does not work"
    assert alias.fix_words == "Turn the guard off"
    assert alias.fix_command == "moxi config set turns guards.run --remove mod.alias"
    assert alias.fix == "Turn the guard off. Run: moxi config set turns guards.run --remove mod.alias"
    nojudge = rows["guard mod.nojudge"]
    assert nojudge.state == "fail" and "does not import" in nojudge.detail
    assert nojudge.problem == "This guard is set to run, but it does not work"
    assert nojudge.fix_command == "moxi config set turns guards.run --remove mod.nojudge"
    assert "guard mod.judged" not in rows
    broken, undeclared = rows["guard broken.g"], rows["guard mod.typo"]
    assert broken.state == undeclared.state == "fail"
    assert "no such module" in broken.detail and "declares no such guard" in undeclared.detail
    for row in (broken, undeclared):
        assert row.problem == "This guard is set to run, but it does not work"
        assert row.fix_words == "Turn the guard off"
        assert row.fix_command == f"moxi config set turns guards.run --remove {row.name[6:]}"
    # A shape problem of a guard nobody turned on is no row; neither is the module's own
    # load problem, which only its listed ids carry.
    assert "guard mod.unlisted-alias" not in rows and "guard broken" not in rows


def test_a_switch_that_fails_the_core_check_fails_listed_or_not(turns_env, registry,
                                                               guard_group):
    guard_group["entries"] = [GuardEntry("mod", [a_guard("sw", switch="mod.sw")])]
    guard_group["switches"][("mod", "mod.sw")] = (False, "its default is true")
    row = guard_rows()["guard mod.sw"]
    assert row.state == "fail" and "its default is true" in row.detail
    assert row.problem == "One of the settings that can turn this guard on could not be read"
    assert row.fix_words is None and row.fix_command is None
    assert [r.state for r in doctor.check() if r.name == "guard mod.sw"] == ["fail"]


def test_a_guard_by_its_sessions_function_reads_in_the_doctors_env(
        turns_env, registry, guard_group):
    guard_group["entries"] = [GuardEntry("mod", [
        a_guard("yes", sessions="pkg.mod:yes", switch="mod.sw",
                judge="nowhere_at_all.mod:judge"),
        a_guard("no", sessions="pkg.mod:no", doc="Idle guard."),
        a_guard("faulty", sessions="pkg.mod:faulty")])]
    guard_group["sessions"].update({"pkg.mod:yes": (True, None),
                                    "pkg.mod:faulty": (False, "RuntimeError: gone")})
    rows = guard_rows()
    assert "mod.yes (call step, on by its sessions function)" in rows["guards"].detail
    # On by its function alone, its switch off: no config command turns it off.
    yes = rows["guard mod.yes"]
    assert yes.state == "fail" and "does not import" in yes.detail and yes.fix is None
    assert yes.problem == "This guard is set to run, but it does not work"
    assert yes.fix_words is None and yes.fix_command is None
    no = rows["guard mod.no"]
    assert (no.state, no.detail) == ("off", "Idle guard; it also runs in each session "
                                            "pkg.mod:no picks")
    faulty = rows["guard mod.faulty"]
    assert faulty.state == "fail"
    assert "sessions pkg.mod:faulty reads off: RuntimeError: gone" in faulty.detail
    assert faulty.problem == "One of the settings that can turn this guard on could not be read"
    assert faulty.fix_words is None and faulty.fix_command is None


@pytest.mark.parametrize("file_name", [r"with\backslashes.py", "with a space.py"],
                         ids=["backslashes", "space"])
def test_the_guard_row_keeps_a_file_path_in_one_argument(
        turns_env, registry, guard_group, tmp_path, file_name):
    path = tmp_path / file_name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("from moxi_turns.guards import Guard\n"
                    "GUARDS = (Guard('sample', {'claude': ('Bash',)}, judge=':missing'),)\n",
                    encoding="utf-8")
    write_config(turns_env, f"[guards]\nrun = [{toml_string(str(path))}]\n")
    row = guard_rows()[f"guard file:{path.stem}.sample"]
    assert row.state == "fail" and "does not import" in row.detail
    assert row.problem == "This guard is set to run, but it does not work"
    assert row.fix_words == "Turn the guard off"
    command = ["moxi", "config", "set", "turns", "guards.run", "--remove", str(path)]
    assert row.fix_command == pasted_line(command)


def test_a_listed_module_not_installed_and_a_slow_import_warn(turns_env, registry,
                                                             guard_group):
    guard_group["entries"] = [GuardEntry("slow", [a_guard("g")], delay=0.03)]
    write_config(turns_env, "[guards]\nrun = ['usage.ceiling', 'slow.g']\n")
    rows = guard_rows()
    missing = rows["guard usage.ceiling"]
    assert missing.state == "warn" and "not installed" in missing.detail
    assert missing.problem == "This guard is set to run, but its module does not offer it"
    assert missing.fix_words == "Turn the guard off"
    assert missing.fix_command == "moxi config set turns guards.run --remove usage.ceiling"
    assert missing.fix == "Turn the guard off. Run: moxi config set turns guards.run --remove usage.ceiling"
    slow = rows["guard slow.g"]
    assert slow.state == "warn" and "over 10 ms" in slow.detail
    assert slow.problem == "This guard takes too long to load"
    assert slow.fix_words == "Turn the guard off"
    assert slow.fix_command == "moxi config set turns guards.run --remove slow.g"


@pytest.mark.parametrize("installed, warned", [("2.1.330 (Claude Code)", True),
                                               ("2.1.325 (Claude Code)", False),
                                               ("2.0.99 (Claude Code)", False)])
def test_the_removal_guard_warns_on_a_newer_claude_code(turns_env, registry, monkeypatch,
                                                        installed, warned):
    import subprocess

    from moxi_turns import claude_setup
    from moxi_turns.guards import removal

    assert removal.CHECKED_CLAUDE == "2.1.325"
    monkeypatch.setattr(claude_setup, "_claude", lambda: "/x/claude")
    monkeypatch.setattr(claude_setup, "_run", lambda argv: subprocess.CompletedProcess(
        argv, 0, installed + "\n", ""))
    if warned:
        monkeypatch.setattr(doctor, "IMPORT_WARN_MS", -1.0)
    write_config(turns_env, "[guards]\nremoval = true\n")
    rows = guard_rows()
    assert "turns.removal (call step, on by its switch): runs claude in the runner" \
        in rows["guards"].detail
    row = rows.get("guard turns.removal")
    if warned:
        assert row.state == "warn" and "2.1.330" in row.detail and "2.1.325" in row.detail
        assert "its import took" in row.detail
        assert row.problem == "This guard has not been checked with the installed Claude Code version"
        assert row.fix_words == "Turn the guard off"
        assert row.fix_command == "moxi config set turns guards.removal false"
        assert row.fix == "Turn the guard off. Run: moxi config set turns guards.removal false"
    else:
        assert row is None


def test_an_after_tool_floor_that_does_not_import_fails_its_listener_row(turns_env,
                                                                        registry):
    registry["entries"] = [
        Entry("usage", [("after-tool", "listener_targets:silent",
                         {"floor": "nowhere_at_all.mod:floor"})]),
        Entry("fine", [("after-tool", "listener_targets:silent",
                        {"floor": "listener_targets:silent"})])]
    usage = [r for r in doctor.check() if r.name == "listener usage"]
    assert {r.state for r in usage} == {"ok", "fail"}
    fail = [r for r in usage if r.state == "fail"][0]
    assert "nowhere_at_all.mod:floor" in fail.detail and "does not import" in fail.detail
    assert fail.problem == "A listener's smallest result size could not be read, so it has no minimum"
    assert fail.fix_words is None and fail.fix_command is None
    assert [r.state for r in doctor.check() if r.name == "listener fine"] == ["ok"]


def test_hook_time_rows_name_the_guard_and_after_tool_events():
    rows = hooktimes.rows(samples("claude", "guard", [1.0] * 25)
                          + samples("claude", "after-tool", [1.0] * 25)
                          + samples("codex", "after-tool", [1.0] * 25),
                          budget=2.0, floor=10.0)
    names = {r.name: r.state for r in rows}
    assert names == {"hook time: claude after-tool": "ok", "hook time: claude guard": "ok",
                     "hook time: codex after-tool": "ok"}


def test_the_pi_placement_row_is_among_turns_rows_after_pi_endpoints(harnesses_here):
    names = [row.name for row in doctor.check()]
    assert names.index(pi_setup.ROW) > names.index("Pi")
    assert doctor.GUARD_SETUPS["pi"] == "moxi_turns.pi_setup"
    assert doctor._absent().get("pi") is None


def test_with_pi_not_installed_its_rows_say_so_and_none_fails(no_harnesses):
    rows = rows_by_name()
    row = rows[pi_setup.ROW]
    assert (row.state, row.fix) == ("off", None)
    assert row.detail == (f"{pi_setup.NOT_INSTALLED}, so turns places no extension for it; "
                          "moxi install turns places it once Pi is installed")
    assert doctor._absent()["pi"] == pi_setup.NOT_INSTALLED
    assert not any(r.state == "fail" for name, r in rows.items() if name.startswith("Pi"))


def test_opencodes_pre_point_is_the_placed_plugin_and_its_after_the_classs_read(
        monkeypatch):
    from moxi_turns import doctor, opencode_plugin

    # No plugin in place: neither point.
    assert doctor._tool_points()["opencode"] == {"pre": False, "after": False}
    # A placed copy of any age judges calls guards-only: `pre` from `is_placed`, while
    # `after` stays the class's read of this turns' own copy.
    monkeypatch.setattr(opencode_plugin, "is_placed", lambda env=None: True)
    assert doctor._tool_points()["opencode"] == {"pre": True, "after": False}
    monkeypatch.setattr(opencode_plugin, "points",
                        lambda env=None: {"pre": True, "after": True, "reason": ""})
    assert doctor._tool_points()["opencode"] == {"pre": True, "after": True}


@pytest.mark.parametrize(("by", "asker"), [("review-helper", "review-helper"),
                                          (None, "the one who asked")])
def test_the_kept_end_uses_the_askers_name_as_written(monkeypatch, by, asker):
    from moxi_turns import kept

    record = {"ref": "ref-1", "settled_at": 10.0, "by": by, "session_ids": ["s-1"]}
    monkeypatch.setattr(kept, "records", lambda: [(None, record)])
    _, row = doctor._kept_rows(now=10.0 + kept.OLD_S + 3600)
    detail_by = by or "an asker that gave no name"
    assert row.state == "warn" and row.detail == f"asked by {detail_by}, settled 25 h ago in session s-1; not acked"
    assert row.problem == "A finished result has waited more than a day for the one who asked for it"
    assert row.fix_words == f"It goes away once {asker} has taken the result and acked it (turns.ack)"
    assert row.fix_command is None


def test_the_terminal_leader_row_explains_the_process_left_running(monkeypatch):
    from moxi_turns import terminal
    from moxi_turns.terminal import host

    record = types.SimpleNamespace(harness="grok", pid=3)
    monkeypatch.setattr(host, "left_behind", lambda: [host.Left(record, "/socket", 4)])
    [row] = terminal.rows()
    assert row.state == "warn" and row.name == "terminal-leader"
    assert row.problem == "An agent's process is still running after its terminal host ended"
    assert row.fix_words == f"The next start of a terminal host ({host.PROG}), in any folder, ends it"
    assert row.fix_command is None


def test_the_doctor_lists_old_held_copies_whose_parent_has_no_live_endpoint(make_endpoint):
    make_endpoint(session_id="p-live")
    now = time.time()
    for invocation, parent, age_h in (("i-new", "p-gone", 0.1), ("i-live", "p-live", 2),
                                      ("i-old", "p-gone", 3)):
        held_copy.write(held_copy.entry(
            invocation=invocation, child="sub", parent=parent, session="c-1", count=1,
            text="Found: it", held_at=now - age_h * 3600))
    rows = {row.name: row for row in doctor._held_rows()}
    assert rows["held copies"].state == "ok"
    assert rows["held copies"].detail.startswith("3 held under")
    assert "1 older than an hour with no live parent" in rows["held copies"].detail
    old = rows["held copy i-old"]
    assert old.state == "warn"
    assert "sub" in old.detail and "p-gone" in old.detail and "3 h" in old.detail
    assert old.problem == "A child session's report is held and its parent has no live turns endpoint"
    assert old.fix_words == (f"To read the report, open {held_copy.path('i-old')}; "
                             "turns may remove it once it is a day old")
    assert old.fix_command is None
    assert "held copy i-new" not in rows and "held copy i-live" not in rows
    assert "held copies" in rows_by_name()
