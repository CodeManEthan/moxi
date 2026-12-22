"""The Codex host entry, `moxi-turns-codex-host`: its flags, the settings check it keeps,
and the host as a process of its own over the stub `codex` binary."""

from __future__ import annotations

import contextlib
import json
import logging
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from moxi import proc as moxi_proc
from moxi_dev.testing import PROC_WAIT_S
from moxi_turns import client as turns_client
from moxi_turns import codex as codex_module
from moxi_turns import codex_host
from moxi_turns import codex_tty
from moxi_turns.additions import LaunchAdditions
from moxi_turns.codex import CodexHarness, launch_args, verify_options
from moxi_turns.codex_host import UsageError, main
from moxi_turns.codex_window import RESTORE_SCREEN
from moxi_turns.endpoint import Endpoint
from moxi_turns.guards import seen

from conftest import SHELL_GUARD, end_endpoint, write_config
from fake_codex import calls, events, install
from test_codex_host import FakeAppServer, FakeClient

LINUX = pytest.mark.skipif(not sys.platform.startswith("linux"),
                           reason="the host's process tests read /proc and use a pty")
HOST = Path(sys.executable).parent / "moxi-turns-codex-host"
#: The host below its Windows refusal, which the process tests run there.
RUN_HOST = Path(__file__).resolve().with_name("run_codex_host.py")
WINDOWS = sys.platform == "win32"
#: How long a host gets to come up, or to end once asked.
WAIT = 30.0


# -- the flags ---------------------------------------------------------------------------

def _args(tmp_path, *flags) -> dict:
    return launch_args(["--cwd", str(tmp_path), *flags])


def _roster_flags(roots, *, allow_network=True):
    return ["--option", "agents.enabled=false",
            "--option", f"sandbox_workspace_write.writable_roots={json.dumps(roots)}",
            "--option", f"sandbox_workspace_write.network_access={str(allow_network).lower()}"]


# Today's roster shapes: the flags comms' wrapper passes for each row, and the options
# its `launch_options()` builds for that row, which the flags must give unchanged.
ROSTER_ROWS = {
    "default row with the record's root added": (
        ["--sandbox", "workspace-write", *_roster_flags(["/srv/record"])],
        {"sandbox": "workspace-write", "config": {
            "agents": {"enabled": False},
            "sandbox_workspace_write": {"writable_roots": ["/srv/record"],
                                        "network_access": True}}}),
    "roots, a model and the network off": (
        ["--sandbox", "workspace-write", "--model", "gpt-sample",
         *_roster_flags(["/srv/row", "/srv/record"], allow_network=False)],
        {"sandbox": "workspace-write", "model": "gpt-sample", "config": {
            "agents": {"enabled": False},
            "sandbox_workspace_write": {"writable_roots": ["/srv/row", "/srv/record"],
                                        "network_access": False}}}),
    "read-only": (
        ["--sandbox", "read-only", *_roster_flags([])],
        {"sandbox": "read-only", "config": {
            "agents": {"enabled": False},
            "sandbox_workspace_write": {"writable_roots": [], "network_access": True}}}),
    "danger-full-access": (
        ["--sandbox", "danger-full-access", *_roster_flags(["/srv/record"])],
        {"sandbox": "danger-full-access", "config": {
            "agents": {"enabled": False},
            "sandbox_workspace_write": {"writable_roots": ["/srv/record"],
                                        "network_access": True}}}),
    "a permission profile with its table": (
        ["--permissions", "locked", "--model", "gpt-sample",
         "--option", "agents.enabled=false",
         "--option", "permissions.locked={network = {enabled = true}}"],
        {"permissions": "locked", "model": "gpt-sample", "config": {
            "agents": {"enabled": False},
            "permissions": {"locked": {"network": {"enabled": True}}}}}),
    "a permission profile alone": (
        ["--permissions", "locked", "--option", "agents.enabled=false"],
        {"permissions": "locked", "config": {"agents": {"enabled": False}}}),
}


@pytest.mark.parametrize("row", sorted(ROSTER_ROWS))
def test_the_flags_for_each_roster_row_give_the_options_comms_builds(tmp_path, row):
    flags, options = ROSTER_ROWS[row]
    got = _args(tmp_path, *flags)
    assert got["options"] == options
    assert got == {"cwd": str(tmp_path), "options": options, "instructions": None,
                   "resume": None, "fork": None, "window": True}


@pytest.mark.parametrize("row", sorted(ROSTER_ROWS))
def test_an_options_file_carries_the_same_options_whole(tmp_path, row):
    options = ROSTER_ROWS[row][1]
    path = tmp_path / "options.json"
    path.write_text(json.dumps(options))
    assert _args(tmp_path, "--options-file", str(path))["options"] == options


def test_flags_beside_an_options_file_replace_its_keys(tmp_path):
    path = tmp_path / "options.json"
    path.write_text(json.dumps({"permissions": "locked", "model": "old", "config": {
        "agents": {"enabled": True}, "keep": {"me": 1}}}))
    got = _args(tmp_path, "--options-file", str(path), "--sandbox", "workspace-write",
                "--model", "new", "--option", "agents.enabled=false")
    # --sandbox replaces the file's choice: a profile and a sandbox are one choice.
    assert got["options"] == {"sandbox": "workspace-write", "model": "new", "config": {
        "agents": {"enabled": False}, "keep": {"me": 1}}}


@pytest.mark.parametrize(("text", "value"), [
    ("true", True), ("3", 3), ("1.5", 1.5), ('"quoted"', "quoted"),
    ('["/a", "/b"]', ["/a", "/b"]), ("{ x = 1 }", {"x": 1}),
    ("gpt-5", "gpt-5"), ("'single'", "single"), ("plain words", "plain words"),
])
def test_an_option_value_is_read_as_codex_reads_a_config_override(tmp_path, text, value):
    got = _args(tmp_path, "--option", f"a.b={text}")["options"]
    assert got == {"config": {"a": {"b": value}}}


@pytest.mark.parametrize(("key", "path"), [
    ('projects."/home/x/my dir.d".trust_level',
     ["projects", "/home/x/my dir.d", "trust_level"]),
    ("sandbox_workspace_write.network_access", ["sandbox_workspace_write", "network_access"]),
    ("projects.'/srv/a.b'.trust_level", ["projects", "/srv/a.b", "trust_level"]),
    ('a . "b.c" . d', ["a", "b.c", "d"]),
    ('"x=y".z', ["x=y", "z"]),
    ("model", ["model"]),
])
def test_an_option_key_is_read_as_a_toml_dotted_key(tmp_path, key, path):
    config = _args(tmp_path, "--option", f'{key}="trusted"')["options"]["config"]
    for part in path:
        assert list(config) == [part]
        config = config[part]
    assert config == "trusted"


def test_options_under_one_quoted_key_share_its_table(tmp_path):
    cwd = "/home/x/my.dir"
    got = _args(tmp_path, "--option", f'projects."{cwd}".trust_level="trusted"',
                "--option", f'projects."{cwd}".note=1')["options"]
    assert got == {"config": {"projects": {cwd: {"trust_level": "trusted", "note": 1}}}}


def test_the_rest_of_the_flags(tmp_path):
    text = "You are the planner.\n"
    path = tmp_path / "instructions.md"
    path.write_text(text)
    got = _args(tmp_path, "--instructions-file", str(path), "--resume", "thread-9",
                "--no-window")
    assert got == {"cwd": str(tmp_path), "options": {}, "instructions": text,
                   "resume": "thread-9", "fork": None, "window": False}


def test_fork_names_the_thread_a_launch_forks(tmp_path):
    got = _args(tmp_path, "--fork", "thread-9")
    assert (got["fork"], got["resume"]) == ("thread-9", None)


@pytest.mark.parametrize(("flags", "words"), [
    (["--option", "sandbox_mode=workspace-write"], "--sandbox"),
    (["--sandbox", "read-only", "--permissions", "locked"], "not allowed with"),
    (["--sandbox", "open"], "invalid choice"),
    (["--option", "no-equals"], "KEY=VALUE"),
    (["--option", "a..b=1"], "KEY=VALUE"),
    (["--option", "=1"], "KEY=VALUE"),
    (["--option", 'projects."/open.trust_level=1'], "KEY=VALUE"),
    (["--option", "projects./home/x.trust_level=1"], "KEY=VALUE"),
    (["--option", "a.=1"], "KEY=VALUE"),
    (["--option", "[t]\nb=1"], "KEY=VALUE"),
    (["--option", '"a\nb"=1'], "KEY=VALUE"),
    (["--option", "when=1979-05-27"], "date"),
    (["--resume", " "], "thread id"),
    (["--fork", " "], "thread id"),
    (["--fork", "thread-9", "--resume", "thread-8"], "not allowed with"),
    (["--surprise"], "unrecognized"),
])
def test_a_refused_flag_exits_2_before_anything_starts(tmp_path, capsys, flags, words):
    assert main(["--cwd", str(tmp_path), *flags]) == 2
    err = capsys.readouterr().err
    assert err.startswith("moxi-turns-codex-host: ") and words in err


@pytest.mark.parametrize(("options", "words"), [
    ({"approvalPolicy": "on-request"}, "keys turns owns: approvalPolicy"),
    ({"cwd": "/elsewhere", "threadId": "t"}, "keys turns owns: cwd, threadId"),
    ({"sandbox": "read-only", "permissions": "locked"}, "one choice"),
    ({"sandbox": "open"}, "is not one of"),
    ({"config": {"sandbox_mode": "read-only"}}, "--sandbox"),
    ({"config": []}, "config is a JSON object"),
    ([], "not a JSON object"),
])
def test_an_options_file_the_host_refuses_exits_2(tmp_path, capsys, options, words):
    path = tmp_path / "options.json"
    path.write_text(json.dumps(options))
    assert main(["--cwd", str(tmp_path), "--options-file", str(path)]) == 2
    assert words in capsys.readouterr().err


def test_missing_files_and_dirs_are_usage_errors(tmp_path):
    with pytest.raises(UsageError, match="not a directory"):
        launch_args(["--cwd", str(tmp_path / "nowhere")])
    with pytest.raises(UsageError, match="--options-file"):
        _args(tmp_path, "--options-file", str(tmp_path / "none.json"))
    with pytest.raises(UsageError, match="--instructions-file"):
        _args(tmp_path, "--instructions-file", str(tmp_path / "none.md"))
    with pytest.raises(UsageError, match="--cwd"):
        launch_args([])


# -- the settings check ------------------------------------------------------------------

def _options(tmp_path, roots=(), *, allow_network=True):
    return _args(tmp_path, "--sandbox", "workspace-write",
                 *_roster_flags([str(r) for r in roots], allow_network=allow_network))["options"]


@pytest.mark.parametrize(("reported", "reason"), [
    ({"type": "readOnly", "networkAccess": True, "writableRoots": []},
     "sandbox is 'readOnly', not 'workspaceWrite'"),
    ({"type": "workspaceWrite", "networkAccess": False, "writableRoots": []},
     "network access is off, not on"),
    ({"type": "workspaceWrite", "networkAccess": True, "writableRoots": []},
     "writable roots lack"),
])
def test_the_check_names_each_mismatch(tmp_path, reported, reason):
    options = _options(tmp_path, [tmp_path / "row"])
    answer = {"cwd": str(tmp_path), "sandbox": reported}
    assert reason in verify_options(options, answer, tmp_path)


def test_the_check_counts_the_working_dir_as_writable(tmp_path):
    options = _options(tmp_path, [tmp_path])
    answer = {"sandbox": {"type": "workspaceWrite", "networkAccess": True,
                          "writableRoots": []}}
    assert verify_options(options, answer, tmp_path) is None
    assert verify_options(options, {**answer, "cwd": str(tmp_path)}, "/elsewhere") is None


def test_a_permission_profile_or_an_unreported_sandbox_is_not_checked(tmp_path):
    profile = _args(tmp_path, "--permissions", "locked")["options"]
    assert verify_options(profile, {"sandbox": {"type": "readOnly"}}, tmp_path) is None
    assert verify_options(_options(tmp_path, [tmp_path / "x"]), {}, tmp_path) is None


class _Reporting(FakeClient):
    """The fake client, whose load answers report `report` as the loaded sandbox."""

    report: dict = {}

    def call(self, method, params=None, timeout=None):
        result = super().call(method, params, timeout)
        if method in ("thread/start", "thread/resume"):
            result = {**result, "sandbox": self.report, "cwd": self.harness.cwd}
        return result


def _checked_host(turns_env, report, *, ran=(), **kwargs):
    """A host on a reporting client; `ran` are the turns the thread has had."""
    made = []
    harness = None

    def clients(**kw):
        client = type("Client", (_Reporting,), {"report": report})(harness, **kw)
        made.append(client)
        return client

    harness = CodexHarness(turns_env, window=False, ping=["/env/bin/moxi-turns-ping"],
                           client_factory=clients, app_server_factory=FakeAppServer,
                           backoff_factory=lambda: iter(lambda: 60.0, None), **kwargs)
    harness._fake_ran = list(ran)
    endpoint = Endpoint(harness, session_id=None).open()
    harness.start()
    return endpoint, harness, made


OFF = {"type": "workspaceWrite", "networkAccess": False, "writableRoots": []}


def test_a_resume_whose_answer_reports_other_settings_fails_its_load(turns_env):
    options = _options(turns_env)              # asks for the network on
    endpoint, harness, made = _checked_host(turns_env, OFF, options=options,
                                            resume="thread-1")
    try:
        assert made[0].calls[1] == ("thread/resume", {
            **options, "threadId": "thread-1", "excludeTurns": True,
            "approvalPolicy": "never"})
        assert harness.trouble == "network access is off, not on"
        assert not harness.app_server.alive        # the load failed; the server stopped
        assert endpoint.facts().ready is None
    finally:
        endpoint.stop("the test ended")


def test_a_new_threads_other_settings_are_logged_and_the_load_stands(turns_env, caplog):
    options = _options(turns_env)
    with caplog.at_level(logging.WARNING, logger="moxi.turns.codex"):
        endpoint, harness, made = _checked_host(turns_env, OFF, options=options)
    try:
        assert "thread/start reports different settings: network access is off" \
            in caplog.text
        assert harness.session_id == "thread-1" and harness.app_server.alive
        assert endpoint.facts().ready is not None
    finally:
        endpoint.stop("the test ended")


def test_a_resume_that_matches_loads_the_named_thread(turns_env):
    options = _options(turns_env)
    report = {"type": "workspaceWrite", "networkAccess": True, "writableRoots": []}
    endpoint, harness, made = _checked_host(turns_env, report, options=options,
                                            resume="thread-1", ran=["turn-0"])
    try:
        assert harness.trouble is None and harness.session_id == "thread-1"
        assert endpoint.facts().ready.source == "resume"
        assert [m for m, _ in made[0].calls].count("thread/start") == 0
    finally:
        endpoint.stop("the test ended")


def test_a_given_verify_replaces_the_default_check(turns_env):
    seen = []

    def verify(answer):
        seen.append(answer)
        return None

    endpoint, harness, _ = _checked_host(turns_env, OFF, options=_options(turns_env),
                                         resume="thread-1", verify=verify)
    try:
        assert harness.trouble is None and seen
    finally:
        endpoint.stop("the test ended")
    profile = CodexHarness(turns_env, window=False, options={"permissions": "locked"})
    assert profile.verify is None


def test_resume_must_name_a_thread(turns_env):
    with pytest.raises(ValueError, match="thread id"):
        CodexHarness(turns_env, window=False, resume="")


def test_the_entry_is_declared_and_gated_by_the_codex_extra():
    from importlib.metadata import entry_points

    from moxi_turns import module

    found = {e.name: e.value for e in entry_points(group="console_scripts")}
    assert found["moxi-turns-codex-host"] == "moxi_turns.codex_host:main"
    assert module.GATED["moxi-turns-codex-host"] == "codex"
    # The host asks the core which lifeline it holds; only the core reads the variable.
    assert moxi_proc.LIFELINE_ENV not in module.INTERNAL_ENV
    assert codex_module.launch_args is launch_args



@pytest.mark.parametrize("found", [True, False])
def test_the_host_is_available_when_the_extra_can_be_found(monkeypatch, found):
    """Whether the Codex host can start, read from a look for the extra's import that
    never imports it; the doctor's extra row gives the same answer."""
    import importlib.util

    import moxi_turns

    looked = []

    def find_spec(name, package=None):
        looked.append(name)
        return object() if found else None

    monkeypatch.setattr(importlib.util, "find_spec", find_spec)
    monkeypatch.setattr(codex_host, "codex_host_refusal", lambda env=None: None)
    assert moxi_turns.codex_host_available is codex_host.codex_host_available
    assert moxi_turns.codex_extra_installed is codex_host.codex_extra_installed
    assert moxi_turns.codex_host_available() is found
    assert moxi_turns.codex_extra_installed() is found
    assert set(looked) == {codex_host.EXTRA_IMPORT} == {"websockets"}
    extra = next(row for row in codex_module.rows() if row.name == "Codex extra")
    assert extra.state == ("ok" if found else "off")
    assert extra.needs == (None if found else "turns[codex]")
    assert not any(row.name == "Codex host" for row in codex_module.rows())
    for name in ("codex_extra_installed", "codex_host_available", "codex_host_refusal"):
        assert name in moxi_turns.__all__


def test_the_host_is_refused_on_windows_even_where_python_has_unix_sockets(monkeypatch):
    """The refusal rests on Windows itself: a Python there that has Unix sockets lifts
    nothing, and Linux or macOS without them gives no reason."""
    import socket

    import moxi_turns

    assert moxi_turns.codex_host_refusal is codex_host.codex_host_refusal
    monkeypatch.setattr(socket, "AF_UNIX", 1, raising=False)
    monkeypatch.setattr(sys, "platform", "win32")
    assert codex_host.codex_host_refusal() == "it doesn't run on Windows yet"
    assert codex_host.codex_host_refusal({"PATH": ""}) == codex_host.WINDOWS_REFUSAL
    monkeypatch.delattr(socket, "AF_UNIX")
    for system in ("linux", "darwin"):
        monkeypatch.setattr(sys, "platform", system)
        assert codex_host.codex_host_refusal() is None


def test_a_refusal_makes_the_host_unavailable_with_the_extra_installed(monkeypatch):
    """With the extra there, a reason still says the host can't start; the doctor keeps
    the extra row `ok`, so it never asks for an extra that is installed, and adds the
    host's row, `off`, with turns' own sentence."""
    import importlib.util

    monkeypatch.setattr(importlib.util, "find_spec", lambda name, package=None: object())
    monkeypatch.setattr(codex_host, "codex_host_refusal",
                        lambda env=None: codex_host.WINDOWS_REFUSAL)
    assert codex_host.codex_extra_installed() is True
    assert codex_host.codex_host_available() is False
    rows = {row.name: row for row in codex_module.rows()}
    assert rows["Codex extra"].state == "ok" and rows["Codex extra"].needs is None
    assert rows["Codex host"].state == "off"
    assert rows["Codex host"].detail == \
        "the Codex host can't start here: it doesn't run on Windows yet"


def test_the_entry_exits_1_with_the_reason_before_any_endpoint_opens(tmp_path, capsys,
                                                                    monkeypatch):
    """`moxi-turns-codex-host` asks for the refusal once its flags are read: a bad flag
    still exits 2, and good ones exit 1 with the reason and launch nothing."""
    launched = []
    monkeypatch.setattr(codex_module, "_launch", lambda **kw: launched.append(kw))
    monkeypatch.setattr(codex_host, "codex_host_refusal",
                        lambda env=None: codex_host.WINDOWS_REFUSAL)
    assert main(["--cwd", str(tmp_path), "--surprise"]) == 2
    capsys.readouterr()
    assert main(["--cwd", str(tmp_path), "--no-window"]) == 1
    assert capsys.readouterr().err == ("moxi-turns-codex-host: turns' Codex host can't "
                                       "start here: it doesn't run on Windows yet\n")
    assert launched == []


NO_CONSOLE = ("a Codex window needs a console, and standard input is not one: run the "
              "host in a console window, or give --no-window")


def _no_console(monkeypatch):
    """The host as on Windows with no console on its standard input, and nothing past
    its refusals allowed to run."""
    from moxi_turns import codex_window

    asked = []

    def console_mode(fd):
        asked.append(fd)
        return None if fd == 0 else 503

    monkeypatch.setattr(codex_host, "codex_host_refusal", lambda env=None: None)
    monkeypatch.setattr(codex_window, "_windows", lambda: True)
    monkeypatch.setattr(codex_window, "_console_mode", console_mode)
    launched = []
    monkeypatch.setattr(codex_module, "_launch", lambda **kw: launched.append(kw))
    monkeypatch.setattr(codex_host, "_log_to",
                        lambda **kw: launched.append(("log", kw)))
    return asked, launched


def test_a_host_with_no_console_for_its_window_exits_1_before_anything_starts(
        tmp_path, capsys, monkeypatch):
    asked, launched = _no_console(monkeypatch)
    assert main(["--cwd", str(tmp_path)]) == 1
    assert capsys.readouterr().err == f"moxi-turns-codex-host: {NO_CONSOLE}\n"
    assert asked == [0] and launched == []
    state_home = Path(os.environ["MOXI_TURNS_STATE_HOME"])
    assert not list(state_home.rglob(codex_host.LOG_FILE))


def test_a_host_with_no_window_is_not_asked_for_a_console(tmp_path, capsys, monkeypatch):
    asked, launched = _no_console(monkeypatch)

    class Life:
        reason = None
        install = disarm = on_lifeline = staticmethod(lambda *args: None)

    def launch(**kwargs):
        launched.append(kwargs)
        raise RuntimeError("stopped here")

    monkeypatch.setattr(codex_host, "_Life", Life)
    monkeypatch.setattr(moxi_proc, "lifeline_kind", lambda: None)
    monkeypatch.setattr(codex_module, "_launch", launch)
    assert main(["--cwd", str(tmp_path), "--no-window"]) == 1
    assert "the Codex launch failed: stopped here" in capsys.readouterr().err
    assert asked == []
    assert launched[0] == ("log", {"window": False})
    assert launched[1]["window"] is False


def test_a_bad_flag_still_exits_2_before_the_console_is_asked(tmp_path, capsys,
                                                             monkeypatch):
    asked, launched = _no_console(monkeypatch)
    assert main(["--cwd", str(tmp_path), "--surprise"]) == 2
    assert asked == [] and launched == []


def test_the_systems_refusal_is_said_first_and_the_console_is_not_asked(
        tmp_path, capsys, monkeypatch):
    asked, launched = _no_console(monkeypatch)
    monkeypatch.setattr(codex_host, "codex_host_refusal",
                        lambda env=None: codex_host.WINDOWS_REFUSAL)
    assert main(["--cwd", str(tmp_path)]) == 1
    assert capsys.readouterr().err == ("moxi-turns-codex-host: turns' Codex host can't "
                                       "start here: it doesn't run on Windows yet\n")
    assert asked == [] and launched == []
    monkeypatch.undo()
    monkeypatch.setattr(sys, "platform", "win32")
    assert codex_host.codex_host_refusal() == codex_host.WINDOWS_REFUSAL

# -- the host as a process ---------------------------------------------------------------

class Rig:
    def __init__(self, tmp_path: Path):
        self.records = tmp_path / "records"
        self.records.mkdir()
        self.work = tmp_path / "work"
        self.work.mkdir()
        self.logs = tmp_path / "logs"
        self.logs.mkdir()
        binary = install(tmp_path / "bin")
        self.env = dict(os.environ)
        # A lifeline is the test's to give: none inherited from whatever runs the tests.
        self.env.pop(moxi_proc.LIFELINE_ENV, None)
        self.env.update({"PATH": f"{binary.parent}{os.pathsep}{self.env.get('PATH', '')}",
                         "FAKE_CODEX_DIR": str(self.records)})
        self.procs: list[subprocess.Popen] = []
        self.started = 0

    def argv(self, *flags) -> list[str]:
        if WINDOWS:
            # The host is refused on Windows: the script runs it below its refusal.
            return [sys.executable, str(RUN_HOST), "--cwd", str(self.work), *flags]
        return [str(HOST), "--cwd", str(self.work), *flags]

    def host_pid(self, proc) -> int:
        """The host's own pid. On Windows a virtual environment's `python.exe` runs the
        host as its child, so the host's own `host` event names it."""
        if not WINDOWS:
            return proc.pid
        found = _until(lambda: [e for e in events(self.records, "host")
                                if proc.pid in (e["pid"], e["ppid"])])
        assert found, proc.out.read_text(encoding="utf-8", errors="replace")
        return found[0]["pid"]

    def kill(self, proc) -> None:
        """The host's own process killed outright (TerminateProcess on Windows)."""
        if WINDOWS:
            os.kill(self.host_pid(proc), signal.SIGTERM)
        else:
            proc.kill()

    def log(self) -> Path:
        self.started += 1
        return self.logs / f"host-{self.started}.log"

    def spawn(self, *flags, lifeline=None, env=None, **kwargs) -> subprocess.Popen:
        out = self.log().open("wb")
        if lifeline is not None:
            proc = moxi_proc.spawn(self.argv(*flags), lifeline=lifeline,
                                   env=env or self.env, stdout=out, stderr=out)
        else:
            proc = subprocess.Popen(self.argv(*flags), env=env or self.env, stdout=out,
                                    stderr=out, **kwargs)
        out.close()
        proc.out = self.logs / f"host-{self.started}.log"
        self.procs.append(proc)
        return proc

    def app_server(self, n: int = -1) -> dict:
        found = _until(lambda: events(self.records, "app-server"))
        return found[n]

    def close(self) -> None:
        for proc in self.procs:
            if proc.poll() is None:
                # Windows has no SIGTERM to send: terminating is all there is.
                proc.send_signal(signal.SIGTERM)
                try:
                    proc.wait(timeout=WAIT)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
        # SIGTERM is TerminateProcess on Windows, which has no SIGKILL.
        kill = getattr(signal, "SIGKILL", signal.SIGTERM)
        for found in events(self.records):
            if found["event"] in ("app-server", "window") and not _gone(found["pid"]):
                with contextlib.suppress(OSError):
                    os.kill(found["pid"], kill)


@pytest.fixture
def rig(turns_env, tmp_path):
    made = Rig(tmp_path)
    yield made
    made.close()


def _until(read, timeout: float = WAIT):
    deadline = time.monotonic() + timeout
    while True:
        value = read()
        if value or time.monotonic() > deadline:
            return value
        time.sleep(0.05)


def _gone(pid: int) -> bool:
    """Whether `pid` has ended (an ended child not yet reaped counts)."""
    found = moxi_proc.identity(pid)
    return found is None or not moxi_proc.alive(found)


def _exit(proc, timeout: float = WAIT) -> int:
    try:
        return proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        pytest.fail(f"the host did not end: {proc.out.read_text()}")


def test_a_host_spawned_with_a_lifeline_is_found_by_pid_and_ends_with_the_pipe(rig):
    instructions = rig.work.parent / "instructions.md"
    instructions.write_text("Answer in one line.", encoding="utf-8")
    env = {**rig.env, "FAKE_CODEX_ECHO": "MOXI_TEST_STAMP", "MOXI_TEST_STAMP": "agent-7"}
    host = rig.spawn("--no-window", "--sandbox", "workspace-write",
                     *_roster_flags([str(rig.work)]), "--model", "gpt-sample",
                     "--instructions-file", str(instructions), lifeline="fd", env=env)
    host_pid = rig.host_pid(host)
    session = turns_client.wait_ready(pid=host_pid, timeout_s=WAIT)
    try:
        assert session.pid == session.endpoint_pid == host_pid
        assert session.harness == "codex" and session.session_id
        server = rig.app_server()
        # A watched child: the host's own, in its process group and session, with
        # /dev/null for stdin, and the host's environment passed through.
        if not WINDOWS:     # no process groups there, and NUL reads as a terminal
            assert (server["ppid"], server["pgid"], server["sid"]) == (
                host.pid, os.getpgid(host.pid), os.getsid(host.pid))
            assert server["stdin_tty"] is False
        assert server["echo"] == "agent-7"
        start = next(c for c in calls(rig.records) if c["method"] == "thread/start")
        assert start["params"]["developerInstructions"] == "Answer in one line."
        assert start["params"]["sandbox"] == "workspace-write"
        assert start["params"]["model"] == "gpt-sample"
        assert start["params"]["config"]["agents"] == {"enabled": False}
    finally:
        session.close()
    host.lifeline.close()
    assert _exit(host) == 0
    assert "the Codex host was stopped (its lifeline closed)" in host.out.read_text(
        encoding="utf-8", errors="replace")
    assert _gone(server["pid"])
    if not WINDOWS:     # terminated there, the app-server writes nothing as it goes
        assert events(rig.records, "app-server-exit")
    assert turns_client.find(pid=host_pid) is None


def test_a_host_spawned_with_a_stdin_lifeline_ends_when_its_stdin_closes(rig):
    host = rig.spawn("--no-window", lifeline="stdin")
    session = turns_client.wait_ready(pid=rig.host_pid(host), timeout_s=WAIT)
    server = rig.app_server()
    session.close()
    time.sleep(0.5)
    assert host.poll() is None              # held open, the stdin lifeline keeps it
    host.lifeline.close()
    assert _exit(host) == 0
    assert "the Codex host was stopped (its lifeline closed)" in host.out.read_text(
        encoding="utf-8", errors="replace")
    assert _until(lambda: _gone(server["pid"]))


@LINUX
def test_a_host_forks_a_live_thread_into_a_new_one_a_later_host_resumes(rig):
    parent = rig.spawn("--no-window", stdin=subprocess.DEVNULL)
    session = turns_client.wait_ready(pid=parent.pid, timeout_s=WAIT)
    thread = session.session_id
    session.deliver("work", only_if_idle=True).wait_ended(WAIT)
    session.close()

    fork = rig.spawn("--no-window", "--fork", thread, stdin=subprocess.DEVNULL)
    forked = turns_client.wait_ready(pid=fork.pid, timeout_s=WAIT)
    new = forked.session_id
    try:
        assert new not in (None, thread)
        assert forked.facts().ready.source == "resume"
        forks = [c for c in calls(rig.records) if c["method"] == "thread/fork"]
        assert [c["params"]["threadId"] for c in forks] == [thread]
    finally:
        forked.close()
    fork.send_signal(signal.SIGTERM)
    assert _exit(fork) == 0
    assert parent.poll() is None            # the thread forked runs on

    again = rig.spawn("--no-window", "--resume", new, stdin=subprocess.DEVNULL)
    resumed = turns_client.wait_ready(pid=again.pid, timeout_s=WAIT)
    try:
        assert resumed.session_id == new
    finally:
        resumed.close()
    for host in (again, parent):
        host.send_signal(signal.SIGTERM)
        assert _exit(host) == 0


@LINUX
def test_a_host_without_a_lifeline_ignores_its_stdin_and_resumes_its_thread(rig):
    host = rig.spawn("--no-window", stdin=subprocess.PIPE)
    session = turns_client.wait_ready(pid=host.pid, timeout_s=WAIT)
    thread = session.session_id
    assert session.facts().ready.source == "startup"
    # A turn runs (the stub ends it), so the later load is a resume, not a start.
    session.deliver("work", only_if_idle=True).wait_ended(WAIT)
    session.close()
    host.stdin.close()                      # the end of stdin is not a lifeline
    time.sleep(1.0)
    assert host.poll() is None
    host.send_signal(signal.SIGTERM)
    assert _exit(host) == 0
    assert "the Codex host was stopped (SIGTERM)" in host.out.read_text()

    again = rig.spawn("--no-window", "--resume", thread, stdin=subprocess.DEVNULL)
    session = turns_client.wait_ready(pid=again.pid, timeout_s=WAIT)
    try:
        assert session.session_id == thread
        assert session.facts().ready.source == "resume"
        resumes = [c for c in calls(rig.records) if c["method"] == "thread/resume"]
        assert resumes and resumes[0]["pid"] == rig.app_server()["pid"]
        assert resumes[0]["params"]["threadId"] == thread
        assert not [c for c in calls(rig.records)
                    if c["method"] == "thread/start" and c["pid"] == resumes[0]["pid"]]
    finally:
        session.close()
    again.send_signal(signal.SIGTERM)
    assert _exit(again) == 0


def test_the_app_server_ends_when_its_host_is_killed(rig):
    host = rig.spawn("--no-window")
    turns_client.wait_ready(pid=rig.host_pid(host), timeout_s=WAIT).close()
    server = rig.app_server()
    rig.kill(host)
    host.wait()
    # No SIGTERM from the host, no parent-death signal: the watchdog ends it (on
    # Windows, the job the host held).
    assert _until(lambda: _gone(server["pid"]), PROC_WAIT_S)


def test_a_launch_that_fails_exits_1_with_the_reason_on_stderr(rig):
    host = rig.spawn("--no-window", env={**rig.env, "FAKE_CODEX_UNTRUSTED": "1"})
    assert _exit(host) == 1
    err = host.out.read_text(encoding="utf-8", errors="replace")
    assert "moxi-turns-codex-host: the Codex launch failed: " in err
    assert "not trusted" in err
    server = rig.app_server()
    assert _until(lambda: _gone(server["pid"]), PROC_WAIT_S)


def test_a_codex_without_inject_exits_1_with_the_line_and_sends_no_turn(rig):
    from moxi_turns.codex import INJECT_MISSING

    host = rig.spawn("--no-window", env={**rig.env, "FAKE_CODEX_NO_INJECT": "1"})
    assert _exit(host) == 1
    err = host.out.read_text(encoding="utf-8", errors="replace")
    assert f"moxi-turns-codex-host: the Codex launch failed: {INJECT_MISSING}" in err
    made = calls(rig.records)
    assert [c["method"] for c in made].count("thread/start") == 1   # no retry
    assert not [c for c in made if c["method"] == "turn/start"]
    server = rig.app_server()
    assert _until(lambda: _gone(server["pid"]), PROC_WAIT_S)


@LINUX
def test_a_stop_once_the_first_load_is_accepted_ends_the_session_with_0(
        rig, monkeypatch, capsys, caplog):
    """The first load raises Ready before the launch returns, and a caller may hold the
    session from then on. A SIGTERM in that gap, here while the launch looks its own
    session up, is an ordinary stop: exit 0, and the endpoint ends as stopped, not as a
    failed launch."""
    for key in ("PATH", "FAKE_CODEX_DIR"):
        monkeypatch.setenv(key, rig.env[key])
    monkeypatch.delenv(moxi_proc.LIFELINE_ENV, raising=False)
    real_find = turns_client.find
    ready = []

    def find(**kwargs):
        session = real_find(**kwargs)
        ready.append(session.facts().ready)
        session.close()
        os.kill(os.getpid(), signal.SIGTERM)
        time.sleep(WAIT)                    # the handler raises out of this
        return session

    monkeypatch.setattr(turns_client, "find", find)
    names = ("SIGTERM", "SIGINT", "SIGHUP")
    handlers = {name: signal.getsignal(getattr(signal, name)) for name in names}
    try:
        with caplog.at_level(logging.INFO, logger="moxi.turns"):
            status = main(["--cwd", str(rig.work), "--no-window"])
    finally:
        for name, handler in handlers.items():
            signal.signal(getattr(signal, name), handler)
    err = capsys.readouterr().err
    assert ready and ready[0] is not None and ready[0].source == "startup"
    assert status == 0, err
    assert "before the session was ready" not in err
    assert "the session ended: the Codex host was stopped (SIGTERM)" in caplog.text
    assert "the Codex launch failed" not in caplog.text
    server = rig.app_server()
    assert _until(lambda: _gone(server["pid"]), PROC_WAIT_S)


@LINUX
def test_the_window_shares_the_hosts_terminal_and_its_close_ends_the_host(rig):
    import fcntl
    import termios

    master, slave = os.openpty()
    out = bytearray()

    def drain():
        while True:
            try:
                chunk = os.read(master, 4096)
            except OSError:
                return
            if not chunk:
                return
            out.extend(chunk)

    host = subprocess.Popen(rig.argv(), env=rig.env, stdin=slave, stdout=slave,
                            stderr=slave, start_new_session=True,
                            preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0))
    host.out = rig.logs / "unused"
    rig.procs.append(host)
    os.close(slave)
    threading.Thread(target=drain, daemon=True).start()
    try:
        window = _until(lambda: events(rig.records, "window"))
        assert window, bytes(out).decode(errors="replace")
        window = window[0]
        server = rig.app_server()
        # The window and the app-server stay in the host's group and session; the
        # window has the terminal as the host has it, and the foreground is not moved.
        assert (window["ppid"], window["pgid"], window["sid"]) == (
            host.pid, host.pid, host.pid)
        assert window["foreground"] is True and window["stdin_tty"] is True
        assert (server["pgid"], server["sid"], server["stdin_tty"]) == (
            host.pid, host.pid, False)
        session = turns_client.find(pid=host.pid)
        assert session is not None and window["thread"] == session.session_id
        session.close()
        (rig.records / "quit").touch()
        assert _exit(host) == 0
        assert _until(lambda: _gone(server["pid"]), PROC_WAIT_S)
        assert turns_client.find(pid=host.pid) is None
    finally:
        os.close(master)


# -- terminal shells ---------------------------------------------------------------------

NO_UNIX = pytest.mark.skipif(sys.platform == "win32", reason="Windows: Python has no "
                             "AF_UNIX there, and the Codex host's sockets are Unix sockets")
REMOVAL_ON = "[guards]\nremoval = true\n"
SWITCH = list(codex_tty.OFF_FLAGS)
UNJUDGED = "text an agent types into a running shell isn't judged by the removal guard"


def _started(turns_env, *, config_at_attach=None, **kwargs):
    """A host in this process: `(endpoint, harness, the app-server's argv)`.
    `config_at_attach` replaces turns' config once the endpoint has read it."""
    argv = []

    def app_server(socket_path, **given):
        argv.extend(given["argv"])
        return FakeAppServer(socket_path, **given)

    harness = CodexHarness(turns_env, window=False, ping=["/env/bin/moxi-turns-ping"],
                           client_factory=lambda **kw: FakeClient(harness, **kw),
                           app_server_factory=app_server,
                           backoff_factory=lambda: iter(lambda: 0.01, None), **kwargs)
    harness._fake_ran = ["turn-0"] if kwargs else []
    endpoint = Endpoint(harness, session_id=None)
    if config_at_attach is not None:
        write_config(turns_env, config_at_attach)
    endpoint.open()
    harness.start()
    return endpoint, harness, argv


@NO_UNIX
@pytest.mark.parametrize("how", [{}, {"resume": "thread-1"}, {"fork": "thread-9"}])
def test_the_removal_guard_puts_the_switch_on_the_app_servers_command_line(turns_env, how):
    write_config(turns_env, REMOVAL_ON)
    endpoint, harness, argv = _started(turns_env, **how)
    try:
        assert argv[1] == "app-server" and argv[-2:] == SWITCH
        assert harness.unjudged is None
        # A restart starts the one app-server it made, so the same command line.
        server = harness.app_server
        server.alive = False
        assert _until(lambda: server.starts == 2)
        assert harness.app_server is server
    finally:
        end_endpoint(endpoint)


@NO_UNIX
@pytest.mark.parametrize(("config", "record", "is_set"), [
    ("", None, False),
    ("[guards]\nno_nested_agents = true\nquestion_mode = true\n", None, False),
    ('[guards]\nrun = ["turns.removal"]\n', None, True),
    ('[guards]\nremoval = true\nrun = ["turns.removal"]\n', None, True),
    ("[guards\n", None, True),
    ("[guards\n", True, True),
    ("[guards\n", False, False),
])
def test_the_guard_runners_own_answer_says_whether_the_guard_is_on(turns_env, config,
                                                                  record, is_set):
    if record is not None:
        seen.write_record(dict.fromkeys(seen.FACTS, False) | {"removal": record})
    endpoint, _, argv = _started(turns_env, config_at_attach=config, binary="/x/codex")
    try:
        assert (argv[-2:] == SWITCH) is is_set
        assert (SWITCH[1] in argv) is is_set
    finally:
        end_endpoint(endpoint)


@NO_UNIX
def test_another_guard_on_the_shell_tool_sets_and_asks_nothing(turns_env, monkeypatch,
                                                               tmp_path):
    monkeypatch.setattr(codex_module, "terminal_shells",
                        lambda *args, **given: pytest.fail("asked"))
    guard = tmp_path / "shell.toml"
    guard.write_text(SHELL_GUARD)
    write_config(turns_env, f"[guards]\nrun = [{json.dumps(str(guard))}]\n")
    endpoint, harness, argv = _started(
        turns_env, options={"config": {"features": {"unified_exec_tty": True}}})
    try:
        assert "Bash" in {p for on in harness.guards.loaded.on
                          for p in on.guard.patterns("codex")}
        assert SWITCH[1] not in argv and harness.unjudged is None
    finally:
        end_endpoint(endpoint)


@NO_UNIX
def test_codex_is_asked_with_what_the_app_server_starts_with(turns_env, monkeypatch):
    write_config(turns_env, REMOVAL_ON)
    asked = []

    def ask(program, **given):
        asked.append((program, given))
        return codex_tty.Answer(codex_tty.OFF)

    monkeypatch.setattr(codex_module, "terminal_shells", ask)
    endpoint, harness, argv = _started(turns_env, env={"CODEX_HOME": "/srv/codex"})
    try:
        (program, given), = asked
        assert program == argv[0] and given["cwd"] == harness.cwd
        assert given["env"]["CODEX_HOME"] == "/srv/codex"
        assert argv[-len(given["flags"]):] == given["flags"]
    finally:
        end_endpoint(endpoint)


KEY_FORMS = [{"features": {"unified_exec_tty": True}}, {"features.unified_exec_tty": True}]


@NO_UNIX
@pytest.mark.parametrize("config", KEY_FORMS)
@pytest.mark.parametrize("by", ["options", "additions"])
def test_a_launch_that_sets_the_key_is_refused_only_with_the_guard_on(
        turns_env, monkeypatch, config, by):
    given = ({"options": {"config": config}} if by == "options" else
             {"additions": LaunchAdditions("codex", options={"config": config})})
    started = []

    def refuse_start(self):
        started.append(self.argv)
        raise RuntimeError("stopped here")

    monkeypatch.setattr("moxi_turns.codex_appserver.AppServer.start", refuse_start)
    monkeypatch.setattr(CodexHarness, "start", lambda self: self.app_server.start())
    write_config(turns_env, REMOVAL_ON)
    with pytest.raises(ValueError, match="turn the guard off"):
        codex_module.launch(turns_env, window=False, **given)
    assert started == []
    write_config(turns_env, "")
    with pytest.raises(RuntimeError, match="stopped here"):
        codex_module.launch(turns_env, window=False, **given)
    assert started and SWITCH[1] not in started[0]


@LINUX
@pytest.mark.parametrize("flags", [
    ["--option", "features.unified_exec_tty=true"],
    ["--option", '"features.unified_exec_tty"=true'],
    *KEY_FORMS,
])
def test_the_hosts_flags_and_options_file_meet_the_same_refusal(rig, turns_env, flags):
    write_config(turns_env, REMOVAL_ON)
    if isinstance(flags, dict):
        path = rig.work / "options.json"
        path.write_text(json.dumps({"config": flags}))
        flags = ["--options-file", str(path)]
    host = rig.spawn("--no-window", *flags)
    assert _exit(host) == 1
    said = host.out.read_text()
    assert "features.unified_exec_tty" in said and "turn the guard off" in said
    assert events(rig.records) == []


@LINUX
@pytest.mark.parametrize(("answer", "words"), [
    ("absent", "this Codex can't turn terminal shells off"),
    ("on", "something stronger than turns' setting"),
    ("broken", "failed to load configuration"),
    ("", None),
])
def test_a_host_with_no_window_says_its_line_once(rig, turns_env, answer, words):
    write_config(turns_env, REMOVAL_ON)
    home = rig.work / "codex-home"
    home.mkdir()
    env = {**rig.env, "FAKE_CODEX_TTY": answer, "CODEX_HOME": str(home)}
    if answer == "broken":
        (home / "config.toml").write_text("model = [\n")
    host = rig.spawn("--no-window", env=env)
    server = rig.app_server()
    assert server["argv"][-2:] == SWITCH
    if answer != "broken":    # the stand-in's app-server doesn't list hooks then
        assert turns_client.wait_ready(harness_pid=host.pid, timeout_s=WAIT)
    host.send_signal(signal.SIGTERM)
    _exit(host)
    said = host.out.read_text()
    assert said.count(UNJUDGED) == (0 if words is None else 1)
    assert words is None or words in said


@LINUX
@pytest.mark.parametrize("end", ["it quits", "it is killed", "the host is stopped"])
def test_a_host_with_a_window_says_it_before_the_window_and_after_it(rig, turns_env, end):
    import fcntl
    import termios

    write_config(turns_env, REMOVAL_ON)
    master, slave = os.openpty()
    out = bytearray()

    def drain():
        while True:
            try:
                chunk = os.read(master, 4096)
            except OSError:
                return
            if not chunk:
                return
            out.extend(chunk)

    line = UNJUDGED.encode()
    host = subprocess.Popen(rig.argv(), env={**rig.env, "FAKE_CODEX_TTY": "absent"},
                            stdin=slave, stdout=slave, stderr=slave, start_new_session=True,
                            preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0))
    host.out = rig.logs / "unused"
    rig.procs.append(host)
    reader = threading.Thread(target=drain, daemon=True)
    reader.start()
    try:
        assert _until(lambda: events(rig.records, "window"))
        assert turns_client.wait_ready(harness_pid=host.pid, timeout_s=WAIT)
        assert out.count(line) == 1 and RESTORE_SCREEN not in out
        if end == "it quits":
            (rig.records / "quit").touch()
        elif end == "it is killed":
            os.kill(events(rig.records, "window")[0]["pid"], signal.SIGKILL)
        else:
            host.send_signal(signal.SIGTERM)
        assert _exit(host) == 0
        assert _until(lambda: out.count(line) == 2), bytes(out).decode(errors="replace")
        assert out.rindex(RESTORE_SCREEN) < out.rindex(line)
    finally:
        os.close(slave)
        os.close(master)
    logs = list(Path(os.environ["MOXI_TURNS_STATE_HOME"]).rglob(codex_host.LOG_FILE))
    assert [p.read_text().count(UNJUDGED) for p in logs] == [1]
