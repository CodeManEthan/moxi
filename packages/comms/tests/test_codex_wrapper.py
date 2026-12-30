"""`moxi comms codex` (and `moxi-comms-codex`): the Codex wrapper's own steps.

The host line the wrapper builds is read back with turns' own parser, so each test
holds what turns' host would send. The launch itself runs for real in a child process
with a stand-in host that records what it found when it started: the adapter bound and
listening before the host starts, the host keeping the wrapper's pid, the claim rooted
at it, layer one in its file, and the adapter's end when the host ends.
`test_codex_turns_host.py` runs the wrapper over turns' real host.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path
from types import SimpleNamespace

import pytest
from conftest import LAUNCHES, StartFails, WrapperHandle, startup_failure_logged, wait_until

import bind_kit
from moxi import exit as moxi_exit
from moxi_comms import api, claimfile, cli, reserved, secrets
from moxi_comms.adapters import codex_wrapper, hosted_wrapper
from moxi_comms.adapters.codex_roster import record_write_root
from moxi_comms.adapters.codex_wrapper import Refused, build_parser, plan
from moxi_comms.claimhold import CLAIM_SOCKET_ENV
from moxi_comms.context import CONTEXT_BLOCK
from moxi_dev.testing import PROC_WAIT_S, toml_string

NAME = "coder"
#: A reason turns' `codex_host_refusal` might give: the wrapper and the doctor repeat it
#: and decide nothing about the system themselves.
STAND_IN_REFUSAL = "the app-server's socket path is too long here"
SEAT = "Seat instructions here.\n"
#: A seat text longer than any start share, with a line only its end holds.
LONG_SEAT = "".join(f"seat line {n}: keep this.\n" for n in range(900)) + "THE LAST LINE\n"


def args(*argv):
    return build_parser().parse_args(list(argv))


def read_host(launch) -> dict:
    """What turns' host reads from the launch's line."""
    return codex_wrapper.launch_args(["--cwd", launch.cwd, *launch.flags])


# --------------------------------------------------------------------------- the line

def test_a_named_launch_adds_comms_settings_to_the_hosts_flags(tmp_path):
    launch = plan(args("--name", NAME, "--scope", "proj-a", "--model", "gpt-sample",
                       "--sandbox", "workspace-write"), cwd=str(tmp_path))
    root, _ = record_write_root(launch.agent.env(), str(tmp_path))
    read = read_host(launch)
    assert read["cwd"] == str(tmp_path) and read["window"] is True
    assert read["options"] == {
        "sandbox": "workspace-write", "model": "gpt-sample",
        "config": {"agents": {"enabled": False},
                   "sandbox_workspace_write": {"network_access": True,
                                               "writable_roots": [str(root)]}}}
    assert launch.agent.qualified == "coder@proj-a"
    assert launch.flags[-2:] == ["--option", codex_wrapper.MULTI_AGENT_OFF]


def test_the_launchers_line_reads_whole(tmp_path):
    """The launcher's line: no --cwd, its own options and an options file with the
    directory's trust entry and its added roots."""
    cwd = tmp_path / "my.dir"
    cwd.mkdir()
    extra = tmp_path / "extra"
    options = tmp_path / "options.json"
    options.write_text(json.dumps({"config": {
        "projects": {str(cwd): {"trust_level": "trusted"}},
        "sandbox_workspace_write": {"writable_roots": [str(extra)]}}}))
    launch = plan(args("--name", NAME, "--scope", "proj-a", "--director", "lead",
                       "--model", "m", "--sandbox", "workspace-write",
                       "--option", "check_for_update_on_startup=false",
                       "--options-file", str(options)), cwd=str(cwd))
    root, _ = record_write_root(launch.agent.env(), str(cwd))
    config = read_host(launch)["options"]["config"]
    assert config["projects"] == {str(cwd): {"trust_level": "trusted"}}
    assert config["check_for_update_on_startup"] is False
    assert config["sandbox_workspace_write"] == {
        "writable_roots": [str(extra), str(root)], "network_access": True}
    assert launch.agent.directors == ["lead", "fleet-lead"]
    assert launch.agent.policy_directors == ["fleet-lead"]


def test_a_launch_that_sets_network_access_keeps_its_own(tmp_path):
    launch = plan(args("--name", NAME, "--sandbox", "workspace-write", "--option",
                       "sandbox_workspace_write.network_access=false"), cwd=str(tmp_path))
    settings = read_host(launch)["options"]["config"]["sandbox_workspace_write"]
    assert settings["network_access"] is False


def test_a_launch_naming_no_sandbox_gets_a_rows_default(tmp_path):
    read = read_host(plan(args("--name", NAME), cwd=str(tmp_path)))
    assert read["options"]["sandbox"] == "workspace-write"


def test_a_permission_profile_gets_no_sandbox_settings(tmp_path):
    read = read_host(plan(args("--name", NAME, "--permissions", "locked"),
                          cwd=str(tmp_path)))
    assert read["options"] == {"permissions": "locked",
                               "config": {"agents": {"enabled": False}}}


def test_no_window_reaches_the_host(tmp_path):
    launch = plan(args("--name", NAME, "--no-window"), cwd=str(tmp_path))
    assert read_host(launch)["window"] is False and not launch.window


def test_a_named_launch_told_to_resume_passes_the_thread_to_the_host(tmp_path):
    launch = plan(args("--name", NAME, "--model", "m", "--resume", "thread-old"),
                  cwd=str(tmp_path))
    assert read_host(launch)["resume"] == "thread-old" == launch.resume
    i = launch.flags.index("--resume")
    assert launch.flags[i + 1] == "thread-old"
    assert "--resume" in launch.host_argv("host")
    fresh = plan(args("--name", NAME), cwd=str(tmp_path))
    assert fresh.resume is None and read_host(fresh)["resume"] is None
    assert "--resume" not in fresh.flags


def test_the_plan_says_whether_the_launch_resumes_a_thread(tmp_path):
    import io

    def said(*argv):
        launch = plan(args("--name", NAME, *argv), cwd=str(tmp_path))
        out = io.StringIO()
        codex_wrapper.print_plan(launch, launch.host_argv("host"), out=out)
        (line,) = [ln for ln in out.getvalue().splitlines()
                   if ln.startswith("  thread     ")]
        return line

    assert said("--resume", "thread-old").endswith("(resumes thread thread-old)")
    assert said().endswith("(a new thread at this launch)")


def test_a_roster_launch_is_the_rows_flags_with_no_window(tmp_path, monkeypatch):
    from moxi_comms.adapters import codex_roster

    work = tmp_path / "work"
    work.mkdir()
    config = tmp_path / "roster.toml"
    config.write_text(f'[codex.agents."planner@proj-a"]\ncwd = {toml_string(work)}\n'
                      'network_access = false\nmodel = "gpt-sample"\n'
                      'directors = ["lead"]\n')
    launch = plan(args("planner@proj-a", "--config", str(config)))
    row = codex_roster.load(path=str(config)).require("planner@proj-a")
    read = read_host(launch)
    assert read["cwd"] == str(work) and read["window"] is False
    assert read["options"] == row.launch_options(launch.write_root)
    assert launch.source == str(config)
    assert plan(args("planner@proj-a", "--config", str(config), "--window")).window


@pytest.mark.parametrize(("argv", "says"), [
    (["--name", "a b"], "is not a name"),
    (["--name", NAME, "--scope", "proj-a", "--global"], "one choice"),
    ([], "pass --name"),
    (["planner@proj-a", "--name", NAME], "not both"),
    (["planner@proj-a", "--sandbox", "read-only"], "--sandbox: a roster launch"),
    (["--name", NAME, "--config", "x.toml"], "goes with a roster IDENTITY"),
    (["--name", NAME, "--option", "sandbox_mode=read-only"], "name the sandbox with"),
    (["--name", NAME, "--sandbox", "open"], "invalid choice"),
    (["--name", NAME, "--option", "no-equals"], "expected KEY=VALUE"),
    (["--name", NAME, "--director", "bad name"], "bad name"),
    (["planner@proj-a", "--resume", "thread-old"], "--resume goes with --name"),
    (["planner@proj-a", "--instructions-file", "seat.md"],
     "--instructions-file: a roster launch"),
    (["--name", NAME, "--instructions-file", "no-such-seat.md"],
     "--instructions-file no-such-seat.md"),
    (["--name", NAME, "--resume", " "], "--resume names a thread id"),
])
def test_a_launch_the_host_or_comms_refuses_is_refused_before_anything(
        tmp_path, capsys, argv, says):
    with pytest.raises(Refused) as refused:
        plan(args(*argv), cwd=str(tmp_path))
    assert says in str(refused.value)
    assert refused.value.code == moxi_exit.USAGE
    assert codex_wrapper.main([*argv, "--dry-run"]) == moxi_exit.USAGE
    assert not codex_wrapper.sessions_dir().exists() or not any(
        codex_wrapper.sessions_dir().iterdir()), "nothing is written"


def test_the_callers_instructions_are_read_and_joined_after_layer_one(tmp_path):
    """The caller's file is read at the plan and never goes among the host's flags: the
    host's line names the wrapper's own file, which holds layer one first."""
    seat = tmp_path / "seat.md"
    seat.write_text(SEAT, encoding="utf-8")
    launch = plan(args("--name", NAME, "--instructions-file", str(seat)), cwd=str(tmp_path))
    assert "--instructions-file" not in launch.flags
    assert launch.caller_instructions == SEAT
    assert launch.caller_instructions_path == str(seat)
    line = launch.host_argv("host")
    assert line.count("--instructions-file") == 1
    assert line[line.index("--instructions-file") + 1] == str(launch.instructions)
    assert read_host(launch) == read_host(plan(args("--name", NAME), cwd=str(tmp_path)))
    joined = codex_wrapper.instructions_text("LAYER ONE\n", launch.caller_instructions)
    assert joined == f"LAYER ONE\n\n{SEAT}"
    assert codex_wrapper.instructions_text("LAYER ONE", None) == "LAYER ONE"
    assert plan(args("--name", NAME), cwd=str(tmp_path)).caller_instructions is None


def test_the_file_the_host_reads_holds_layer_one_then_the_callers_text(tmp_path):
    """What the wrapper writes after the bind, on every system (Windows' spawn and wait
    calls the same step): one 0600 file, comms' own text first, a blank line, the
    caller's text whole and last."""
    from moxi_comms.adapters import codex

    seat = tmp_path / "seat.md"
    seat.write_text(LONG_SEAT, encoding="utf-8")
    launch = plan(args("--name", NAME, "--instructions-file", str(seat)), cwd=str(tmp_path))
    launch.write()
    codex_wrapper._write_layer_one(launch, launch.env(), roster={})
    alone = plan(args("--name", NAME), cwd=str(tmp_path))
    alone.write()
    codex_wrapper._write_layer_one(alone, alone.env(), roster={})
    layer_one = alone.instructions.read_text(encoding="utf-8")
    assert layer_one == codex.wrapper_layer_one(
        {}, alone.comms_path, self_q=alone.agent.qualified, directors=[],
        policy_directors=alone.agent.policy_directors,
        path_class=alone.comms_path_class)
    text = launch.instructions.read_text(encoding="utf-8")
    assert text == f"{layer_one.rstrip()}\n\n{LONG_SEAT}"
    assert text.startswith(CONTEXT_BLOCK) and text.endswith(LONG_SEAT.splitlines()[-1] + "\n")
    if os.name != "nt":
        assert launch.instructions.stat().st_mode & 0o777 == 0o600
    read = codex_wrapper.launch_args(launch.host_argv("host")[1:])
    assert read["instructions"] == text, "turns' host reads the whole joined text"


def test_the_dry_run_says_whose_instructions_the_file_holds(tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)
    seat = tmp_path / "seat.md"
    seat.write_text(SEAT, encoding="utf-8")
    code = cli.main(["codex", "--name", NAME, "--instructions-file", str(seat), "--dry-run"],
                    prog="moxi comms")
    out = capsys.readouterr().out
    assert code == 0, out
    (told,) = [ln for ln in out.splitlines() if ln.startswith("  instructions ")]
    assert told == f"  instructions  layer one, then the caller's ({len(SEAT)} chars)"
    (line,) = [ln for ln in out.splitlines() if ln.startswith("  launch     ")]
    words = line.split()[1:]
    assert words.count("--instructions-file") == 1
    assert Path(words[-1]).name == "instructions.md", "the wrapper's file, not the caller's"


def test_a_roster_identity_the_roster_lacks_is_refused(tmp_path, capsys):
    config = tmp_path / "roster.toml"
    config.write_text("")
    assert codex_wrapper.main(["stranger@nowhere", "--config", str(config),
                               "--dry-run"]) == moxi_exit.USAGE
    assert "never register-triggered" in capsys.readouterr().err


def test_the_dry_run_prints_the_host_line_and_starts_nothing(tmp_path, capsys,
                                                             monkeypatch):
    monkeypatch.chdir(tmp_path)
    code = cli.main(["codex", "--name", NAME, "--model", "m", "--dry-run"],
                    prog="moxi comms")
    out = capsys.readouterr().out
    assert code == 0, out
    (line,) = [ln for ln in out.splitlines() if ln.startswith("  launch     ")]
    words = line.split()[1:]
    assert Path(words[0]).stem == "moxi-turns-codex-host"
    assert words[1:3] == ["--cwd", str(tmp_path)]
    assert words[-2] == "--instructions-file"
    assert Path(words[-1]).name == "instructions.md"
    assert "identity   coder" in out and "approvals never by turns" in out
    assert not codex_wrapper.sessions_dir().exists() or not any(
        codex_wrapper.sessions_dir().iterdir())


def test_a_dry_run_with_no_own_moxi_uses_bare_comms_and_says_why(
        tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(codex_wrapper, "own_script", lambda _find=None: None)
    assert codex_wrapper.main(["--name", NAME, "--dry-run"]) == moxi_exit.OK
    captured = capsys.readouterr()
    assert "  comms      moxi comms (this environment has no moxi script)" in captured.out
    assert ("this environment has no `moxi` script; layer one names a bare "
            "`moxi comms`, which the agent's PATH decides") in captured.err


def test_the_verb_is_listed_in_help(capsys):
    with pytest.raises(SystemExit):
        cli.main(["--help"])
    assert "codex" in capsys.readouterr().out


def test_a_turns_host_refusal_stops_before_the_extra_question(
        tmp_path, monkeypatch):
    import moxi_turns

    seen = {}

    def host_refusal(env=None):
        seen["env"] = env
        return STAND_IN_REFUSAL

    monkeypatch.setattr(moxi_turns, "codex_host_refusal", host_refusal, raising=False)
    monkeypatch.setattr(
        moxi_turns, "codex_host_available",
        lambda: pytest.fail("the extra is a separate question after the host refusal"))
    launch = plan(args("--name", NAME, "--no-window"), cwd=str(tmp_path))
    refused = codex_wrapper._cannot_start("host", launch)
    assert refused is not None
    assert str(refused) == f"turns' Codex host can't start here: {STAND_IN_REFUSAL}"
    assert refused.code == moxi_exit.ERROR
    assert seen["env"]["MOXI_COMMS_NAME"] == NAME


def test_the_wrapper_prints_turns_host_refusal_and_exits_error(
        tmp_path, monkeypatch, capsys):
    import moxi_turns

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(codex_wrapper, "tools_endpoint", lambda: (None, "not asked"))
    monkeypatch.setattr(
        moxi_turns, "codex_host_refusal",
        lambda env=None: STAND_IN_REFUSAL, raising=False)
    code = codex_wrapper.main(["--name", NAME, "--no-window"], prog="moxi comms codex")
    assert code == moxi_exit.ERROR
    assert (f"moxi comms codex: turns' Codex host can't start here: {STAND_IN_REFUSAL}"
            in capsys.readouterr().err)


@pytest.mark.parametrize("has_answer", [False, True])
def test_an_older_turns_or_one_with_no_refusal_keeps_the_extra_question(
        tmp_path, monkeypatch, has_answer):
    import moxi_turns

    if has_answer:
        monkeypatch.setattr(moxi_turns, "codex_host_refusal", lambda env=None: None,
                            raising=False)
    else:
        monkeypatch.delitem(moxi_turns._WHERE, "codex_host_refusal", raising=False)  # noqa: SLF001 -- turns loads its names from this table
        monkeypatch.delattr(moxi_turns, "codex_host_refusal", raising=False)
        assert not hasattr(moxi_turns, "codex_host_refusal")
    monkeypatch.setattr(moxi_turns, "codex_host_available", lambda: False)
    launch = plan(args("--name", NAME, "--no-window"), cwd=str(tmp_path))
    refused = codex_wrapper._cannot_start("host", launch)
    assert refused is not None
    assert str(refused) == "turns' Codex host can't start: moxi-turns needs its codex extra"
    assert refused.code == moxi_exit.ERROR


# --------------------------------------------------------------------------- the env

def test_the_hosts_env_carries_this_identity_alone_and_no_lifeline(
        tmp_path, monkeypatch):
    launch = plan(args("--name", NAME, "--scope", "proj-a"), cwd=str(tmp_path))
    base = {"PATH": "/bin", "MOXI_LIFELINE_FD": "7", "STAMPED_BY_CALLER": "kept",
            "MOXI_COMMS_DIRECTORS": "someone-else",
            "MOXI_COMMS_POLICY_DIRECTORS": "someone-else", CLAIM_SOCKET_ENV: "/parent.sock"}
    env = launch.env(base)
    assert env["PATH"] == "/bin" and env["STAMPED_BY_CALLER"] == "kept"
    assert (env["MOXI_COMMS_NAME"], env["MOXI_COMMS_SCOPE"]) == (NAME, "proj-a")
    assert env[CLAIM_SOCKET_ENV] == str(launch.claim_socket)
    # No director is handed by proximity: only the box's own policy director is stamped.
    assert env["MOXI_COMMS_DIRECTORS"] == env["MOXI_COMMS_POLICY_DIRECTORS"] == "fleet-lead"
    assert "MOXI_LIFELINE_FD" not in env, "an exec'd host gets no lifeline"


# --------------------------------------------------------------------------- the TOML

@pytest.mark.parametrize("value", [
    True, 3, 0.5, "plain", 'quo"te \\ back', "line\nbreak", "tab\tdel\x7f", "ünï",
    ["a", "b c"], [], {"a": 1, "b c": {"d.e": [True]}}, {},
])
def test_a_value_reads_back_as_itself(value):
    import tomllib

    assert tomllib.loads(f"x = {codex_wrapper.toml_value(value)}")["x"] == value


def test_a_key_part_with_dots_or_quotes_reads_back_as_one_part():
    import tomllib

    key = ".".join(codex_wrapper.toml_key(p) for p in ["projects", "/x/my.dir", 'q"d'])
    assert tomllib.loads(f"{key} = 1") == {"projects": {"/x/my.dir": {'q"d': 1}}}


# --------------------------------------------------------------------------- the launch

@pytest.fixture
def fake_host(tmp_path):
    """A stand-in for turns' Codex host: it records what it found when it started and
    waits for the test's word."""
    out = tmp_path / "host.out"
    script = tmp_path / "moxi-turns-codex-host"
    script.write_text(textwrap.dedent(f"""\
        #!/bin/sh
        if [ -S "$MOXI_COMMS_CLAIM_SOCKET" ]; then echo socket-ready >> {out}; fi
        echo "pid $$" >> {out}
        echo "name $MOXI_COMMS_NAME@$MOXI_COMMS_SCOPE" >> {out}
        echo "lifeline ${{MOXI_LIFELINE_FD:-none}}" >> {out}
        echo "args $*" >> {out}
        while [ "$1" != "--instructions-file" ]; do shift; done
        if head -c 400 "$2" | grep -q "comms"; then echo layer-one >> {out}; fi
        while [ ! -e {tmp_path}/release ]; do sleep 0.05; done
        """))
    script.chmod(0o755)
    return SimpleNamespace(script=script, out=out, release=tmp_path / "release")


def run_wrapper(fake_host, *argv, env=None):
    """The wrapper in a child process, finding the stand-in host as its host."""
    code = ("import moxi.paths, moxi_turns\n"
            f"moxi.paths.script = lambda name: __import__('pathlib').Path("
            f"{str(fake_host.script)!r})\n"
            "moxi_turns.codex_host_available = lambda: True\n"
            "moxi_turns.codex_host_refusal = lambda env=None: None\n"
            "from moxi_comms.adapters import codex_wrapper\n"
            f"raise SystemExit(codex_wrapper.main({list(argv)!r}))\n")
    wrapper_env = dict(os.environ if env is None else env)
    wrapper_env["MOXI_LIFELINE_FD"] = "99"
    return subprocess.Popen([sys.executable, "-c", code], env=wrapper_env,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


@LAUNCHES
def test_the_launch_binds_then_execs_the_host_which_keeps_the_pid(
        rig, fake_host, tmp_path):
    proc = run_wrapper(fake_host, "--name", NAME, "--scope", "proj-a", "--no-window")
    try:
        assert wait_until(lambda: fake_host.out.exists()
                          and "layer-one" in fake_host.out.read_text(), timeout=20), \
            proc.stderr.read() if proc.poll() is not None else "the host did not start"
        lines = fake_host.out.read_text().splitlines()
        assert lines[0] == "socket-ready", "the claim socket listened before the host"
        pid = int(lines[1].split()[1])
        assert pid == proc.pid, "the host keeps the wrapper's pid"
        assert lines[2] == "name coder@proj-a"
        assert lines[3] == "lifeline none"
        assert lines[4].startswith(f"args --cwd {os.getcwd()} --sandbox workspace-write")
        assert "--no-window" in lines[4]
        with rig.daemon._lock:
            binding = rig.daemon.bindings.get("coder@proj-a")
        assert binding is not None and binding.adapter == "codex"
        (key, record), = [(k, r) for k, r in claimfile.live_records()
                          if (r.get("claim") or {}).get("qualified") == "coder@proj-a"]
        assert [r["pid"] for r in record["roots"]] == [pid], "the host is the claim's root"
        session_dir = next(codex_wrapper.sessions_dir().glob("codex-*"))
        instructions = session_dir / "instructions.md"
        assert instructions.read_text().startswith(CONTEXT_BLOCK)
        assert instructions.stat().st_mode & 0o777 == 0o600
        assert session_dir.stat().st_mode & 0o777 == 0o700
    finally:
        fake_host.release.touch()
        proc.communicate(timeout=20)
    assert proc.returncode == 0
    assert wait_until(lambda: "coder@proj-a" not in rig.daemon.bindings, PROC_WAIT_S), \
        "the adapter ends with the host"
    assert wait_until(lambda: not any(codex_wrapper.sessions_dir().glob("codex-*")),
                      PROC_WAIT_S)


@LAUNCHES
def test_the_launch_hands_the_host_one_file_with_the_callers_text_after_layer_one(
        rig, fake_host, tmp_path):
    seat = tmp_path / "seat.md"
    seat.write_text(LONG_SEAT, encoding="utf-8")
    proc = run_wrapper(fake_host, "--name", NAME, "--scope", "proj-a", "--no-window",
                       "--instructions-file", str(seat))
    try:
        assert wait_until(lambda: fake_host.out.exists()
                          and "layer-one" in fake_host.out.read_text(), timeout=20), \
            proc.stderr.read() if proc.poll() is not None else "the host did not start"
        (line,) = [ln for ln in fake_host.out.read_text().splitlines()
                   if ln.startswith("args ")]
        words = line.split()
        assert words.count("--instructions-file") == 1 and str(seat) not in words
        session_dir = next(codex_wrapper.sessions_dir().glob("codex-*"))
        instructions = session_dir / "instructions.md"
        assert words[words.index("--instructions-file") + 1] == str(instructions)
        text = instructions.read_text(encoding="utf-8")
        assert text.startswith(CONTEXT_BLOCK)
        assert text.endswith(f"\n\n{LONG_SEAT}"), "the caller's text, whole, after a blank line"
        assert instructions.stat().st_mode & 0o777 == 0o600
    finally:
        fake_host.release.touch()
        proc.communicate(timeout=20)
    assert proc.returncode == 0
    assert wait_until(lambda: "coder@proj-a" not in rig.daemon.bindings, PROC_WAIT_S)


@LAUNCHES
def test_a_launch_told_to_resume_binds_the_name_to_that_thread(rig, fake_host):
    """The host gets `--resume`, and the adapter bound the name to the thread before the
    host started, as a resume and not a new session. A host that ends before its
    session is ready takes the binding with it."""
    proc = run_wrapper(fake_host, "--name", NAME, "--scope", "proj-a", "--no-window",
                       "--resume", "thread-old")
    try:
        assert wait_until(lambda: fake_host.out.exists()
                          and "layer-one" in fake_host.out.read_text(), timeout=20), \
            proc.stderr.read() if proc.poll() is not None else "the host did not start"
        (line,) = [ln for ln in fake_host.out.read_text().splitlines()
                   if ln.startswith("args ")]
        words = line.split()
        assert words[words.index("--resume") + 1] == "thread-old"
        with rig.daemon._lock:
            binding = rig.daemon.bindings.get("coder@proj-a")
        assert binding is not None
        assert (binding.session_id, binding.new_session) == ("thread-old", False)
    finally:
        fake_host.release.touch()
        proc.communicate(timeout=20)
    assert proc.returncode == 0
    assert wait_until(lambda: "coder@proj-a" not in rig.daemon.bindings, PROC_WAIT_S)


@LAUNCHES
def test_a_held_name_is_refused_before_the_host_starts(rig, fake_host):
    rig.shim(name="taken")
    proc = run_wrapper(fake_host, "--name", "taken", "--no-window")
    _, err = proc.communicate(timeout=30)
    assert proc.returncode == moxi_exit.REFUSED, err
    assert "taken was not launched" in err
    assert not fake_host.out.exists(), "the host never started"


@LAUNCHES
def test_a_reserved_name_reads_reserved_and_is_refused_before_the_host_starts(
        rig, fake_host):
    reserved.reconcile(declared={"launcher": ["console"]}, chain=secrets.from_config())
    state = api.identity_state("console")
    assert (state.state, state.module) == ("reserved", "launcher")
    proc = run_wrapper(fake_host, "--name", "console", "--no-window")
    _, err = proc.communicate(timeout=30)
    assert proc.returncode == moxi_exit.REFUSED, err
    assert "console was not launched" in err and "reserved for launcher" in err
    assert not fake_host.out.exists(), "the host never started"
    assert "console" not in rig.daemon.bindings


@LAUNCHES
def test_a_daemon_that_is_not_running_is_tempfail_before_the_host_starts(fake_host):
    proc = run_wrapper(fake_host, "--name", NAME, "--no-window")
    _, err = proc.communicate(timeout=30)
    assert proc.returncode == moxi_exit.TEMPFAIL, err
    assert not fake_host.out.exists()
    assert not any(codex_wrapper.sessions_dir().glob("codex-*"))


# ------------------------------------------------------------- nobody waits for the word

def codex_adapter(rig, tmp_path):
    from moxi_comms import codex_threads
    from moxi_comms.adapters.codex import CodexAdapter
    from moxi_comms.adapters.codex_roster import CodexAgent

    agent = CodexAgent(qualified="planner@proj-a", name="planner", scope="proj-a",
                       cwd=str(tmp_path), thread_file=codex_threads.path("planner@proj-a"))
    return CodexAdapter(agent, harness_pid=4242, autoreconnect=False, clock=rig.clock,
                        status_sink=lambda text: None, exit_hook=lambda: None)


def test_an_adapter_startup_failure_names_its_cause_and_codex(caplog):
    from moxi_comms.adapters import word

    cause = RuntimeError("stops.handle refused: another connection handles this session")
    said = []
    adapter = StartFails(cause, harness="codex")
    code = codex_wrapper.serve(adapter, WrapperHandle(),
                               say=lambda kind, why="": said.append((kind, why)))
    assert code == moxi_exit.ERROR
    assert said == [(word.FAILED, str(cause))]
    assert startup_failure_logged(caplog, adapter) == [
        f"the Codex adapter for planner@proj-a failed during startup: {cause}"]


@LAUNCHES
def test_an_adapter_whose_bound_cant_be_delivered_lets_the_name_go(rig, tmp_path):
    """The wrapper gave up waiting and ended: `BOUND` reaches nobody, so the adapter
    unbinds, removes its claim file and ends with `TEMPFAIL`, before it looks for a
    session."""
    from moxi_comms.adapters import word

    adapter = codex_adapter(rig, tmp_path)
    looked = []
    adapter.find_session = lambda: looked.append(1)
    handle = WrapperHandle()              # the wrapper runs
    gone, w = os.pipe()
    os.close(gone)                        # the wrapper's end of the word pipe is closed
    tell = word.teller(w)
    bound_when_told = []

    def say(code, reason=""):
        if code == word.BOUND:
            with rig.daemon._lock:
                bound_when_told.append("planner@proj-a" in rig.daemon.bindings)
        return tell(code, reason)

    try:
        assert codex_wrapper.serve(adapter, handle, say=say) == moxi_exit.TEMPFAIL
    finally:
        handle.gone.set()
    assert bound_when_told == [True]
    assert looked == [], "no session is looked for, and nothing delivered"
    assert wait_until(lambda: "planner@proj-a" not in rig.daemon.bindings, PROC_WAIT_S), \
        "the daemon sees the unbind"
    assert claimfile.read(adapter.claims.key) is None


@LAUNCHES
def test_an_adapter_whose_wrapper_is_gone_before_it_starts_never_binds(rig, tmp_path):
    adapter = codex_adapter(rig, tmp_path)
    started = []
    adapter.start = lambda: started.append(1)
    handle = WrapperHandle(ended=True)    # the wrapper has ended
    assert codex_wrapper.serve(adapter, handle,
                               say=lambda code, reason="": True) == moxi_exit.TEMPFAIL
    assert started == []
    assert "planner@proj-a" not in rig.daemon.bindings


@LAUNCHES
def test_a_bind_the_daemon_never_answers_ends_the_codex_launch(tmp_path):
    """The Codex wrapper's wait runs out: 75, no host, the waiting line once."""
    ran = bind_kit.silent_launch("codex", tmp_path, ready_wait=0.5, notice_after=0.1)
    assert (ran.code, ran.execs) == (moxi_exit.TEMPFAIL, []), ran.err
    err = ran.err
    assert [ln for ln in err if "waiting for" in ln] == [
        "moxi-comms-codex: waiting for the comms daemon to bind silent (up to 0.5s)"]
    assert err[-1].startswith("moxi-comms-codex: silent was not launched: the "
                              "comms daemon did not answer in 0.5s; try again, or run "
                              "moxi comms doctor (its log: ")
    assert codex_wrapper.READY_WAIT == 15.0


# --------------------------------------------------------------------------- headless

HEADLESS = ["--name", NAME, "--scope", "proj-a", "--headless", "--brief", "go"]


@pytest.mark.parametrize(("argv", "says"), [
    (["--name", NAME, "--exit", "done"], "--exit goes with --headless"),
    (["--name", NAME, "--brief", "go"], "--brief goes with --headless"),
    (["--name", NAME, "--brief-file", "b.md"], "--brief-file goes with --headless"),
    (["--name", NAME, "--headless"], "give one of --brief TEXT or --brief-file F"),
    (["--name", NAME, "--headless", "--brief", "go", "--brief-file", "b.md"],
     "give one of --brief TEXT or --brief-file F"),
    (["--name", NAME, "--headless", "--brief", "  "], "the brief is empty"),
    (["--name", NAME, "--headless", "--brief-file", "missing.md"], "can't read it"),
    ([*HEADLESS, "--exit", "soon"], "give done, cold, idle=<D> or after=<D>"),
    ([*HEADLESS, "--exit", "idle=90"], "s, m or h"),
    ([*HEADLESS, "--exit", "after=0m"], "s, m or h"),
    ([*HEADLESS, "--exit", "done", "--exit", "done"], "given twice"),
    ([*HEADLESS, "--exit", "idle=5m", "--exit", "idle=9m"], "--exit idle= is given twice"),
    ([*HEADLESS, "--window"], "drop --window"),
    ([*HEADLESS, "--no-window"], "drop --no-window"),
    ([*HEADLESS, "--resume", "thread-old"], "drop --resume"),
    (["planner@proj-a", "--headless", "--brief", "go"], "goes with --name"),
])
def test_a_headless_launch_the_wrapper_refuses_exits_2_before_any_fork(
        tmp_path, monkeypatch, capsys, argv, says):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(Refused) as refused:
        plan(args(*argv), cwd=str(tmp_path))
    assert says in str(refused.value)
    monkeypatch.setattr(hosted_wrapper.os, "fork",                # none on Windows
                        lambda: pytest.fail("nothing is forked for a refused launch"),
                        raising=False)
    assert codex_wrapper.main(argv) == moxi_exit.USAGE
    assert says in capsys.readouterr().err
    assert not codex_wrapper.sessions_dir().exists() or not any(
        codex_wrapper.sessions_dir().iterdir()), "nothing is written"


def test_cold_without_the_cache_module_is_refused(tmp_path, monkeypatch, capsys):
    from conftest import cache_absent

    cache_absent(monkeypatch)
    monkeypatch.setattr(hosted_wrapper.os, "fork",                # none on Windows
                        lambda: pytest.fail("nothing is forked for a refused launch"),
                        raising=False)
    assert codex_wrapper.main([*HEADLESS, "--exit", "cold"]) == moxi_exit.USAGE
    assert "cold needs the cache module" in capsys.readouterr().err


def test_a_headless_launch_runs_the_no_window_host_with_its_rule_and_brief(tmp_path):
    brief = tmp_path / "brief.md"
    brief.write_text("from a file\n")
    launch = plan(args("--name", NAME, "--scope", "proj-a", "--headless", "--brief-file",
                       str(brief), "--exit", "idle=90m", "--exit", "cold"),
                  cwd=str(tmp_path))
    assert launch.headless and not launch.window
    assert read_host(launch)["window"] is False
    assert launch.exit_rule.values == ("idle=90m", "cold")
    assert launch.brief == "from a file\n"
    assert plan(args(*HEADLESS), cwd=str(tmp_path)).exit_rule.values == ("done",)
    assert not plan(args("--name", NAME), cwd=str(tmp_path)).headless


@pytest.mark.parametrize(("rule", "warns"), [
    ([], False), (["--exit", "idle=90m"], True), (["--exit", "after=2h"], True),
    (["--exit", "after=2h", "--exit", "cold"], False)])
def test_the_dry_run_prints_the_rule_and_the_brief_and_warns_of_the_cold_gap(
        tmp_path, monkeypatch, capsys, rule, warns):
    monkeypatch.chdir(tmp_path)
    assert codex_wrapper.main([*HEADLESS, *rule, "--dry-run"]) == moxi_exit.OK
    out, err = capsys.readouterr()
    values = ", ".join(rule[1::2]) or "done"
    assert (f"  headless   no window; ends on {values}, exit-session, or its host or "
            "adapter ending") in out
    assert "  brief      " in out and "brief.md (2 chars, the first turn)" in out
    (line,) = [ln for ln in out.splitlines() if ln.startswith("  launch     ")]
    assert "--no-window" in line.split()
    gap = "mail sent once its cache is cold waits for the name's next holder"
    assert (gap in err) is warns
    assert not codex_wrapper.sessions_dir().exists() or not any(
        codex_wrapper.sessions_dir().iterdir()), "a dry run writes no brief"


@pytest.fixture
def headless_host(tmp_path):
    """A stand-in for turns' Codex host that holds a lifeline as the real one does: it
    reads the fd `MOXI_LIFELINE_FD` names until it closes, and stops on SIGTERM."""
    out = tmp_path / "host.out"
    script = tmp_path / "moxi-turns-codex-host"
    script.write_text(textwrap.dedent(f"""\
        #!{sys.executable}
        import os, signal, sys
        def say(line):
            with open({str(out)!r}, "a") as f:
                f.write(line + "\\n")
        signal.signal(signal.SIGTERM, lambda *_: (say("sigterm"), os._exit(0)))
        fd = os.environ.get("MOXI_LIFELINE_FD")
        say(f"pid {{os.getpid()}}")
        say(f"args {{' '.join(sys.argv[1:])}}")
        say(f"lifeline {{fd or 'none'}}")
        while fd and os.read(int(fd), 1):
            pass
        say("lifeline-closed")
        """))
    script.chmod(0o755)
    return SimpleNamespace(script=script, out=out)


def host_said(host, word):
    return host.out.exists() and any(ln == word or ln.startswith(word + " ")
                                     for ln in host.out.read_text().splitlines())


def _pipe_of(pid, fd) -> str:
    return os.readlink(f"/proc/{pid}/fd/{fd}")


#: Whether a process's descriptors can be read as links to what they name (`/proc/<pid>/fd`,
#: Linux's). macOS and Windows have no such table, so there the test proves who holds the
#: lifeline's other end only by the host's read ending when the adapter is killed.
READS_PROC_FDS = os.path.isdir("/proc/self/fd")


@LAUNCHES
def test_the_host_holds_the_lifeline_and_ends_when_the_adapter_dies(
        rig, headless_host):
    import signal

    proc = run_wrapper(headless_host, *HEADLESS)
    try:
        assert wait_until(lambda: host_said(headless_host, "lifeline"), timeout=20), \
            proc.stderr.read() if proc.poll() is not None else "the host did not start"
        lines = headless_host.out.read_text().splitlines()
        assert "--no-window" in lines[1].split()
        fd = lines[2].split()[1]
        assert fd not in ("none", "99"), "the host's lifeline is the adapter's, not the " \
                                         "caller's"
        (key, record), = [(k, r) for k, r in claimfile.live_records()
                          if (r.get("claim") or {}).get("qualified") == "coder@proj-a"]
        assert (record["claim"]["headless"], record["claim"]["exit"]) == (True, ["done"])
        adapter_pid = int(key.split("-")[0])
        assert adapter_pid != proc.pid
        if READS_PROC_FDS:
            pipe = _pipe_of(proc.pid, fd)
            assert pipe.startswith("pipe:")
            held = [_pipe_of(adapter_pid, n) for n in os.listdir(f"/proc/{adapter_pid}/fd")
                    if os.path.exists(f"/proc/{adapter_pid}/fd/{n}")]
            assert pipe in held, "the adapter holds the other end"
        session_dir = next(codex_wrapper.sessions_dir().glob("codex-*"))
        brief = session_dir / codex_wrapper.BRIEF_NAME
        assert brief.read_text() == "go" and brief.stat().st_mode & 0o777 == 0o600
        os.kill(adapter_pid, signal.SIGKILL)
        assert wait_until(lambda: host_said(headless_host, "lifeline-closed"), PROC_WAIT_S)
        # The wrapper exits a moment after its host wrote that line: its exit is what the
        # test asserts, so wait for it here, before the `finally` may kill it.
        proc.wait(PROC_WAIT_S)
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.communicate(timeout=20)
    assert proc.returncode == 0
    assert wait_until(lambda: "coder@proj-a" not in rig.daemon.bindings, PROC_WAIT_S)


@LAUNCHES
def test_exit_session_ends_the_host_through_its_handle_and_releases_the_name(
        rig, headless_host, capsys):
    proc = run_wrapper(headless_host, *HEADLESS, "--exit", "after=2h")
    try:
        assert wait_until(lambda: host_said(headless_host, "lifeline"), timeout=20), \
            proc.stderr.read() if proc.poll() is not None else "the host did not start"
        assert cli.main(["exit-session", NAME, "--scope", "proj-a"]) == moxi_exit.OK
        assert "coder@proj-a has ended" in capsys.readouterr().out
        assert host_said(headless_host, "sigterm")
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.communicate(timeout=20)
    assert proc.returncode == 0
    assert wait_until(lambda: "coder@proj-a" not in rig.daemon.bindings, PROC_WAIT_S)
    log = next(iter(codex_wrapper.log_dir().glob("codex-*.log"))).read_text()
    assert "headless session ended: exit-session" in log


# --------------------------------------------------------------------------- Windows

def test_the_windows_adapter_reads_back_the_launch_it_was_given(tmp_path):
    launch = plan(args("--name", NAME, "--scope", "proj-a", "--headless", "--brief", "go",
                       "--exit", "idle=5m"), cwd=str(tmp_path))
    launch.write()
    launch.write_brief()
    spec = json.loads(json.dumps(codex_wrapper.launch_spec(launch)))
    back = codex_wrapper.launch_of(spec)
    assert back.agent == launch.agent
    assert (back.key, back.dir, back.claim_socket, back.log_path()) == \
        (launch.key, launch.dir, launch.claim_socket, launch.log_path())
    assert (back.comms_path, back.comms_path_class, back.resume) == \
        (launch.comms_path, launch.comms_path_class, launch.resume)
    assert back.exit_rule.values == launch.exit_rule.values and back.brief == "go"


def test_the_windows_spec_keeps_the_callers_instructions_file(tmp_path):
    seat = tmp_path / "seat.md"
    seat.write_text(SEAT, encoding="utf-8")
    launch = plan(args("--name", NAME, "--instructions-file", str(seat)), cwd=str(tmp_path))
    spec = json.loads(json.dumps(codex_wrapper.launch_spec(launch)))
    assert spec["caller_instructions_path"] == str(seat)
    assert codex_wrapper.launch_of(spec).caller_instructions_path == str(seat)
    plain = json.loads(json.dumps(codex_wrapper.launch_spec(
        plan(args("--name", NAME), cwd=str(tmp_path)))))
    assert plain["caller_instructions_path"] is None


class _Endpoint(SimpleNamespace):
    closed = False

    def close(self):
        self.closed = True


CHAIN = {11: [11, 10, 1], 12: [12, 11, 10, 1], 13: [13, 12, 11, 10, 1], 21: [21, 20, 1]}


@pytest.mark.parametrize(("pid", "harness", "taken"), [
    (11, "codex", True),     # the launcher's child
    (12, "codex", True),     # through the venv's redirector
    (13, "codex", False),    # deeper: a host the session itself started
    (11, "claude", False),
    (21, "codex", False),    # under another launcher
], ids=["child", "grandchild", "deeper", "claude", "elsewhere"])
def test_proof_3_takes_the_codex_endpoint_just_under_the_launched_process(
        pid, harness, taken):
    from moxi_comms.adapters.codex import by_launcher

    other = _Endpoint(pid=21, harness="claude")
    mine = _Endpoint(pid=pid, harness=harness)
    found = by_launcher([other, mine], 10, ancestry=CHAIN.get)
    assert (found is mine) is taken
    assert other.closed and mine.closed is not taken


def test_the_windows_adapter_looks_only_once_the_launched_process_is_named(
        tmp_path, monkeypatch):
    import moxi_comms.membership as membership
    from moxi_comms.adapters.codex import CodexAdapter
    from moxi_comms.adapters.codex_roster import CodexAgent

    asked, looked, found = [], [], []
    agent = CodexAgent(qualified="coder@proj-a", name=NAME, scope="proj-a",
                       cwd=str(tmp_path), thread_file=tmp_path / "t.json")

    def launched():
        asked.append(1)
        return 10 if len(asked) > 2 else None

    def sessions():
        looked.append(len(asked))
        return [_Endpoint(pid=12, harness="codex")]

    session = _Endpoint(pid=12, harness="codex")

    def find(pid, timeout):
        found.append(pid)
        return session

    adapter = CodexAdapter(agent, harness_pid=5, find=find, find_step=0.01,
                           launched=launched, sessions=sessions)
    monkeypatch.setattr(membership, "DEFAULT_PROC", SimpleNamespace(
        ancestry=lambda pid: [(p, None) for p in CHAIN[pid]]))
    assert adapter.find_session() is session
    assert looked == [3], "no look before the launched process is named"
    assert found == [12] and adapter.host_pid == 12 and adapter.harness_pid == 5


#: A stand-in for turns' Codex host on Windows: run through its console-script launcher,
#: it serves a turns endpoint recording its own pid as the real host does, writes what
#: it found and waits for the test's word.
WINDOWS_HOST = """\
import ctypes, os, sys
sys.path.insert(0, {tests!r})
from turns_endpoint import FakeEndpoint
pid = ctypes.WinDLL("kernel32").GetCurrentProcessId()
ep = FakeEndpoint(pid=pid, session_id="thread-1", harness="codex").open()
with open({out!r}, "a") as f:
    f.write("pid %d\\n" % pid)
    f.write("args " + " ".join(sys.argv[1:]) + "\\n")
while not os.path.exists({release!r}):
    __import__("time").sleep(0.05)
ep.close()
raise SystemExit(3)
"""


@pytest.mark.skipif(sys.platform != "win32",
                    reason="Windows' spawn and wait; Linux and macOS exec, above")
def test_on_windows_the_wrapper_starts_the_host_through_its_launcher_and_finds_it(
        rig, tmp_path):
    """The wrapper stays as the session's root: the adapter binds before the host
    starts, the host runs through its real console-script launcher under the wrapper,
    the adapter names the host's endpoint by its place under that launcher, and the
    wrapper exits with the host's code once it ends."""
    from moxi_comms.membership import DEFAULT_PROC
    from moxi_dev.testing import console_script

    out, release = tmp_path / "host.out", tmp_path / "release"
    (tmp_path / "bin").mkdir()
    script = console_script(tmp_path / "bin", "moxi-turns-codex-host", WINDOWS_HOST.format(
        tests=str(Path(__file__).parent), out=str(out), release=str(release)))
    proc = run_wrapper(SimpleNamespace(script=script), "--name", NAME, "--scope",
                       "proj-a", "--no-window")
    try:
        assert wait_until(lambda: out.exists() and "args" in out.read_text(), timeout=30), \
            proc.stderr.read() if proc.poll() is not None else "the host did not start"
        lines = out.read_text().splitlines()
        host_pid = int(lines[0].split()[1])
        assert lines[1].startswith(f"args --cwd {os.getcwd()} --sandbox workspace-write")
        with rig.daemon._lock:
            binding = rig.daemon.bindings.get("coder@proj-a")
        assert binding is not None and binding.adapter == "codex"
        (key, record), = [(k, r) for k, r in claimfile.live_records()
                          if (r.get("claim") or {}).get("qualified") == "coder@proj-a"]
        [root] = [r["pid"] for r in record["roots"]]
        assert proc.pid in [p for p, _ in DEFAULT_PROC.ancestry(root)][:2], \
            "the wrapper is the claim's root"
        chain = [p for p, _ in DEFAULT_PROC.ancestry(host_pid)]
        assert root in chain[2:4], "the host runs under its launcher, under the wrapper"
        log = next(iter(codex_wrapper.log_dir().glob("codex-*.log")))
        found = f"the hosted session of coder@proj-a is pid {host_pid}, under its launcher "
        assert wait_until(lambda: found in log.read_text(), timeout=PROC_WAIT_S), \
            log.read_text()
    finally:
        release.touch()
        proc.communicate(timeout=PROC_WAIT_S)
    assert proc.returncode == 3
    assert wait_until(lambda: "coder@proj-a" not in rig.daemon.bindings, PROC_WAIT_S), \
        "the adapter ends with the host"
    assert wait_until(lambda: not any(codex_wrapper.sessions_dir().glob("codex-*")),
                      PROC_WAIT_S)
