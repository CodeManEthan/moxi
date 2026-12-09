"""`moxi comms claude` forks the session's adapter before it execs `claude`,
and the daemon's no-endpoint state as a sender and the doctor read it.

The launch runs for real in a child process, with a stand-in `claude` that records what
it found when it started and then exits: the adapter is up, bound and listening on the
claim socket before `claude` starts (the wrapper waits for its word), its claim's
root is the `claude` process (the wrapper's pid, kept across the exec), it reports no
endpoint while the session has none, and it deregisters and cleans up when `claude`
exits. A name the daemon refuses ends the launch before `claude` starts.
"""

from __future__ import annotations

import errno
import json
import os
import subprocess
import sys
import textwrap
import time

import pytest
from conftest import LAUNCHES, UNIX_SOCKETS, wait_until

import bind_kit
from moxi import exit as moxi_exit
from moxi_comms import claimfile, paths, reserved, secrets
from moxi_comms.adapters import session, word
from moxi_dev.testing import PROC_WAIT_S, console_script, toml_string

NAME = "launched"
#: The id the launch names to `claude`, and its session dir's name.
SID = "5e55a1d0-0000-4000-8000-0000000000f1"


def binding(rig, qualified=NAME):
    with rig.daemon._lock:
        return rig.daemon.bindings.get(qualified)


@pytest.fixture
def fake_claude(tmp_path):
    out = tmp_path / "claude.out"
    script = tmp_path / "claude"
    script.write_text(textwrap.dedent(f"""\
        #!/bin/sh
        if [ -S "$MOXI_COMMS_CLAIM_SOCKET" ]; then echo socket-ready >> {out}; fi
        echo "pid $$" >> {out}
        echo "args $*" >> {out}
        while [ ! -e {tmp_path}/release ]; do sleep 0.05; done
        """))
    script.chmod(0o755)
    return script, out, tmp_path / "release"


@LAUNCHES
def test_the_launch_forks_a_bound_adapter_before_claude_and_it_ends_with_claude(
        rig, fake_claude, turns_plugins):
    from conftest import ADDITIONS_COMMS_ONLY_PATCH, files_under

    script, out, release = fake_claude
    before = files_under(turns_plugins)
    code = (ADDITIONS_COMMS_ONLY_PATCH +
            "from moxi_comms.adapters import session; raise SystemExit(session.main("
            f"['--name', {NAME!r}, '--session-id', {SID!r}, '--claude', {str(script)!r}, "
            "'--', '--model', 'haiku']))")
    proc = subprocess.Popen([sys.executable, "-c", code], env=dict(os.environ),
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        assert wait_until(lambda: out.exists() and "args" in out.read_text(),
                          timeout=PROC_WAIT_S)
        lines = out.read_text().splitlines()
        assert lines[0] == "socket-ready", "the claim socket listened before claude started"
        pid = int(lines[1].split()[1])
        assert pid == proc.pid, "claude keeps the wrapper's pid"
        plugins = (f"--plugin-dir {turns_plugins / 'moxi-turns'} "
                   f"--plugin-dir {turns_plugins / 'moxi-turns-gate'}")
        assert lines[2] == f"args --session-id {SID} {plugins} --model haiku -n {NAME}", \
            "the launch names its id to claude, then turns' plugins, then the passthrough"
        assert files_under(turns_plugins) == before, "the launch wrote nothing there"
        b = binding(rig)
        assert b is not None, "bound before claude started"
        assert b.endpoint is False, "the session has no turns endpoint"
        assert b.session_id == SID, "the adapter states the named id from its bind"
        record = claimfile.read(SID)
        assert [r["pid"] for r in record["roots"]] == [pid], "claude is the claim's root"
        sock = paths.claim_socket(SID)
        assert sock.is_socket() and record["socket"] == str(sock)
    finally:
        release.touch()
    proc.wait(timeout=PROC_WAIT_S)
    assert proc.returncode == 0, proc.stderr.read()
    assert wait_until(lambda: binding(rig) is None,
                      timeout=PROC_WAIT_S), "the name deregisters"
    assert wait_until(lambda: not (session.sessions_dir() / SID).exists(),
                      timeout=PROC_WAIT_S)
    assert claimfile.read(SID) is None
    log = session.log_dir() / f"claude-{SID}.log"
    assert "claude pid" in log.read_text()


@LAUNCHES
def test_a_word_that_never_comes_ends_the_launch_and_starts_no_claude(tmp_path):
    """An adapter that never gives its word holds the launch up by `ready_wait`, then
    the wrapper ends it with `TEMPFAIL` and never execs `claude`. It says once that it
    is waiting, and its last line says the daemon didn't answer, both with the wait's
    own seconds."""
    started = time.monotonic()
    ran = bind_kit.silent_launch("claude", tmp_path, ready_wait=0.6, notice_after=0.2)
    took = time.monotonic() - started
    assert ran.code == moxi_exit.TEMPFAIL, ran.err
    assert ran.execs == [], "claude never starts under a name the daemon hasn't bound"
    assert 0.6 <= took < 10.0
    err = ran.err
    waiting = [ln for ln in err if "waiting for the comms daemon" in ln]
    assert waiting == ["moxi-comms-claude: waiting for the comms daemon to bind silent "
                       "(up to 0.6s)"]
    assert err[-1].startswith("moxi-comms-claude: silent was not launched: the comms "
                              "daemon did not answer in 0.6s; try again, or run moxi "
                              "comms doctor (its log: ")
    assert session.READY_WAIT == 15.0


@LAUNCHES
def test_the_wrapper_reads_the_adapters_word_in_a_bounded_time():
    """A refusal comes with its reason, an adapter that ended without a word reads as
    failed, and only the first word is said. A word the wrapper's end can't take any
    more (it gave up waiting) is reported undelivered."""
    r, w = os.pipe()
    try:
        assert word.await_word(r, 0.05) is None
        assert word.teller(w)(word.REFUSED, "console is reserved for launcher") is True
        assert word.await_word(r, 0.05) == (word.REFUSED,
                                            "console is reserved for launcher")
    finally:
        os.close(r)
    r, w = os.pipe()
    say = word.teller(w)
    assert say(word.BOUND) is True
    assert say(word.FAILED, "the adapter ended") is False
    assert word.await_word(r, 0.05) == (word.BOUND, "")
    os.close(r)
    r, w = os.pipe()
    os.close(w)
    assert word.await_word(r, 0.05) == (word.FAILED, "")
    os.close(r)
    r, w = os.pipe()
    os.close(r)                                 # the wrapper stopped waiting and ended
    assert word.teller(w)(word.BOUND) is False


@LAUNCHES
def test_the_waiting_notice_comes_once_and_only_when_the_word_is_late():
    notices = []
    r, w = os.pipe()
    try:
        assert word.await_word(r, 0.3, notice=lambda: notices.append(1),
                               notice_after=0.1) is None
        assert notices == [1]
        word.teller(w)(word.BOUND)
        assert word.await_word(r, 0.3, notice=lambda: notices.append(2),
                               notice_after=0.1) == (word.BOUND, "")
        assert notices == [1], "a word already there says nothing of waiting"
    finally:
        os.close(r)


def run_wrapper(script, name, sid, *extra):
    """The wrapper's `main` in a child process, to its end."""
    code = ("from moxi_comms.adapters import session; raise SystemExit(session.main("
            f"['--name', {name!r}, *{list(extra)!r}, '--session-id', {sid!r}, "
            f"'--claude', {str(script)!r}]))")
    return subprocess.run([sys.executable, "-c", code], env=dict(os.environ),
                          capture_output=True, text=True, timeout=60)


@LAUNCHES
def test_a_reserved_name_is_refused_before_claude_starts(rig, fake_claude):
    script, out, release = fake_claude
    release.touch()                     # a claude that did start would end at once
    reserved.reconcile(declared={"launcher": ["console"]}, chain=secrets.from_config())
    sid = "5e55a1d0-0000-4000-8000-0000000000a1"
    proc = run_wrapper(script, "console", sid, "--global")
    assert proc.returncode == moxi_exit.REFUSED, proc.stderr
    assert "console was not launched: console is reserved for launcher" in proc.stderr
    assert not out.exists(), "claude never started"
    assert binding(rig, "console") is None
    assert wait_until(lambda: not (session.sessions_dir() / sid).exists(),
                      timeout=PROC_WAIT_S)


@LAUNCHES
def test_a_held_name_is_refused_before_claude_starts(rig, fake_claude):
    script, out, release = fake_claude
    release.touch()
    rig.shim(name="heldname", global_=True)
    holder = binding(rig, "heldname")
    assert holder is not None
    proc = run_wrapper(script, "heldname",
                       "5e55a1d0-0000-4000-8000-0000000000a2", "--global")
    assert proc.returncode == moxi_exit.REFUSED, proc.stderr
    assert "heldname was not launched: heldname is already bound" in proc.stderr
    assert not out.exists(), "claude never started"
    assert binding(rig, "heldname") is holder, "the holder keeps its name"


@LAUNCHES
def test_a_launch_with_no_daemon_is_tempfail_before_claude_starts(rig, fake_claude):
    """A launch that finds no daemon is "try again" and starts nothing: no `claude`
    without comms."""
    script, out, release = fake_claude
    release.touch()
    rig.daemon.stop()
    sid = "5e55a1d0-0000-4000-8000-0000000000a3"
    proc = run_wrapper(script, "nodaemon", sid, "--global")
    assert proc.returncode == moxi_exit.TEMPFAIL, proc.stderr
    assert "nodaemon was not launched: comms offline" in proc.stderr
    assert not out.exists(), "claude never started"
    assert wait_until(lambda: not (session.sessions_dir() / sid).exists(),
                      timeout=PROC_WAIT_S)


# ------------------------------------------------------------- the wrapper's pidfd

@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="pidfds are Linux's")
def test_the_pidfd_comes_from_the_system_call_when_python_lacks_the_wrapper(monkeypatch):
    """A Python built without `os.pidfd_open` still gets a working pidfd: it polls
    unready while the process runs and ready once it has ended. A pid that names no
    process raises OSError with the call's own errno, ESRCH, as the wrapper does."""
    import select

    from moxi_comms.adapters import terminal
    monkeypatch.delattr(os, "pidfd_open", raising=False)
    proc = subprocess.Popen([sys.executable, "-c", "import sys; sys.stdin.read()"],
                            stdin=subprocess.PIPE)
    fd = terminal.pidfd_open(proc.pid)
    try:
        assert os.get_inheritable(fd) is False
        poller = select.poll()
        poller.register(fd, select.POLLIN)
        assert poller.poll(0) == [], "the process still runs"
        proc.stdin.close()
        proc.wait(timeout=30)
        assert poller.poll(5000) != [], "the pidfd is ready once the process has ended"
    finally:
        os.close(fd)
        if proc.poll() is None:
            proc.kill()
            proc.wait()
    with pytest.raises(OSError) as raised:
        terminal.pidfd_open(2 ** 22 + 1)     # past the kernel's largest pid
    assert raised.value.errno == errno.ESRCH


def test_where_no_pidfd_exists_the_helper_fails_as_the_wrapper_would(monkeypatch):
    from moxi_comms.adapters import terminal
    monkeypatch.delattr(os, "pidfd_open", raising=False)
    monkeypatch.setattr(sys, "platform", "darwin")
    with pytest.raises(AttributeError):
        terminal.pidfd_open(os.getpid())


# ------------------------------------------------------------- the id the launch names

OTHER = "5e55a1d0-0000-4000-8000-0000000000f2"


def dry_run(capsys, *passthrough, own=None) -> tuple[int, str, list[str], str]:
    """(exit, the session line's id, the argv after `claude` minus `-n`, stderr) of a
    dry-run launch with this passthrough."""
    argv = ["--name", NAME, "--dry-run"]
    if own is not None:
        argv += ["--session-id", own]
    code = session.main([*argv, "--", *passthrough])
    cap = capsys.readouterr()
    if code != 0:
        return code, "", [], cap.err
    lines = cap.out.splitlines()
    sid = lines[0].split()[1]
    launch = next(ln for ln in lines if ln.startswith("  launch")).split()[1:]
    assert launch[0] == "claude" and launch[-2:] == ["-n", NAME]
    return code, sid, without_plugins(launch[1:-2]), cap.err


def without_plugins(argv: list[str]) -> list[str]:
    """`argv` less turns' `--plugin-dir DIR` pairs, which every launch carries."""
    out, i = [], 0
    while i < len(argv):
        if argv[i] == "--plugin-dir":
            i += 2
            continue
        out.append(argv[i])
        i += 1
    return out


def is_uuid(value: str) -> bool:
    import uuid
    try:
        return str(uuid.UUID(value)) == value
    except ValueError:
        return False


def test_a_launch_that_names_no_id_gets_one(capsys):
    code, sid, argv, _ = dry_run(capsys, "--model", "haiku")
    assert code == 0 and is_uuid(sid)
    assert argv == ["--session-id", sid, "--model", "haiku"], "a fresh UUID, named"
    code, sid, argv, _ = dry_run(capsys, own=SID)
    assert (sid, argv) == (SID, ["--session-id", SID]), "the wrapper's own id, named"


@pytest.mark.parametrize("passthrough", [
    ["--session-id", SID], [f"--session-id={SID}"],
    ["--resume", SID], ["-r", SID], [f"--resume={SID}"],
], ids=["session-id", "session-id=", "resume", "-r", "resume="])
def test_an_id_the_passthrough_names_is_the_id(capsys, passthrough):
    code, sid, argv, _ = dry_run(capsys, *passthrough)
    assert (code, sid, argv) == (0, SID, passthrough), "passed through, nothing added"
    code, sid, argv, _ = dry_run(capsys, *passthrough, own=SID)
    assert (code, sid, argv) == (0, SID, passthrough), "the wrapper's own id agrees"


@pytest.mark.parametrize("passthrough", [
    ["--resume", SID, "--fork-session"], ["--continue", "--fork-session"],
], ids=["resume-fork", "continue-fork"])
def test_a_fork_is_named_a_new_id(capsys, passthrough):
    code, sid, argv, _ = dry_run(capsys, *passthrough)
    assert code == 0 and is_uuid(sid) and sid != SID
    assert argv == ["--session-id", sid, *passthrough]
    code, sid, argv, _ = dry_run(capsys, *passthrough, own=OTHER)
    assert (sid, argv) == (OTHER, ["--session-id", OTHER, *passthrough])


@pytest.mark.parametrize("passthrough", [
    ["--continue"], ["-c"], ["--resume"], ["-r"], ["--resume", "cache-bug"],
    ["--resume", "--model", "haiku"], ["--from-pr", "12"], ["--from-pr=12"],
    ["--teleport"], ["--teleport=abc"],
], ids=["continue", "-c", "resume", "-r", "resume-search", "resume-then-flag",
        "from-pr", "from-pr=", "teleport", "teleport="])
def test_an_unnamed_resume_passes_through_and_names_no_id(capsys, passthrough):
    code, sid, argv, _ = dry_run(capsys, *passthrough)
    assert code == 0 and argv == passthrough, "unchanged, no --session-id added"
    stated, added = session.launch_session_id(passthrough)
    assert (stated, added) == (None, []), "the binding states no id until the look"
    code, sid, argv, _ = dry_run(capsys, *passthrough, own=SID)
    assert (code, sid, argv) == (0, SID, passthrough), \
        "the wrapper's own id names the session dir and nothing else"
    assert session.launch_session_id(passthrough, SID) == (None, [])


@pytest.mark.parametrize("passthrough", [
    ["--resume", SID.upper()], ["-r", SID.upper()], ["--session-id", SID.upper()],
], ids=["resume", "-r", "session-id"])
def test_an_uppercase_id_is_stated_in_lowercase(capsys, passthrough):
    """`claude` and turns report the id in lowercase and the transcript is named by it,
    so the binding states that spelling. The passthrough is not rewritten."""
    code, sid, argv, _ = dry_run(capsys, *passthrough)
    assert (code, sid, argv) == (0, SID, passthrough)
    code, sid, argv, _ = dry_run(capsys, *passthrough, own=SID.upper())
    assert (code, sid, argv) == (0, SID, passthrough)


def test_an_uppercase_own_id_is_named_and_stated_in_lowercase(capsys):
    code, sid, argv, _ = dry_run(capsys, own=SID.upper())
    assert (code, sid, argv) == (0, SID, ["--session-id", SID])
    code, sid, argv, _ = dry_run(capsys, "--continue", own=SID.upper())
    assert (code, sid, argv) == (0, SID, ["--continue"]), "the session dir, in lowercase"


@UNIX_SOCKETS
def test_a_second_launch_of_a_running_session_id_is_refused(capsys):
    """Two launches of one id would share one session dir and one claim socket. A
    claim socket that answers refuses the second; a stale socket file does not."""
    import socket
    path = session.Session(SID, name=NAME).claim_socket
    path.parent.mkdir(parents=True, exist_ok=True)
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        srv.bind(str(path))
        srv.listen(1)
        code, _, _, err = dry_run(capsys, "--resume", SID)
        assert code == 2 and "already running under comms" in err, err
    finally:
        srv.close()
    assert path.exists(), "the socket file stays behind, stale"
    code, sid, _, _ = dry_run(capsys, "--resume", SID)
    assert (code, sid) == (0, SID)


def test_flags_after_claudes_own_double_dash_are_not_read():
    stated, added = session.launch_session_id(["-p", "--", "--continue"])
    assert stated is not None and added == ["--session-id", stated]


@pytest.mark.parametrize("own,passthrough,says", [
    ("fk1", [], "is not a UUID"),
    ("fk1", ["--continue"], "is not a UUID"),
    (OTHER, ["--session-id", SID], "differs from the id the passthrough names"),
    (OTHER, ["--resume", SID], "differs from the id the passthrough names"),
    (None, ["--session-id", "fk1"], "after -- is not a UUID"),
], ids=["own-not-uuid", "own-not-uuid-continue", "differs-session-id", "differs-resume",
        "passthrough-not-uuid"])
def test_the_wrapper_refuses_an_id_it_cannot_name(capsys, own, passthrough, says):
    code, _, _, err = dry_run(capsys, *passthrough, own=own)
    assert code == 2 and says in err, err


def test_the_adapter_states_the_named_id_from_its_bind():
    """The adapter's shim carries the launch's id before any look; an unnamed
    resume's carries none."""
    for stated in (SID, None):
        s = session.Session(stated or "fk3", name=NAME, project="proj-a")
        s.stated_id = stated
        shim = session.adapter_shim(s, os.getpid())
        try:
            assert shim.session_id == stated and shim.turned is False
        finally:
            shim.stop(remove_claim_file=True)


# ------------------------------------------------------------ turns' launch additions

def fake_additions(monkeypatch, *, argv=(), env=None, notes=(), raises=None) -> list:
    """`moxi_turns.launch_additions` answering these additions (or raising), and the
    calls it was given."""
    import moxi_turns
    calls = []

    def additions(harness, *, cwd, env: dict, session_id=None, commands=()):
        calls.append({"harness": harness, "cwd": cwd, "env": dict(env),
                      "session_id": session_id, "commands": tuple(commands)})
        if raises is not None:
            raise raises
        return moxi_turns.LaunchAdditions(harness, tuple(argv), dict(env_out),
                                          {}, tuple(notes))

    env_out = env or {}
    monkeypatch.setattr(moxi_turns, "launch_additions", additions)
    return calls


@pytest.fixture
def launched(monkeypatch, tmp_path):
    """Run the wrapper to its exec and keep what it would exec: (main, the captures)."""
    binary = console_script(tmp_path, "claude")
    seen = {}

    def launch(s, found, cmd, env, *, prog="moxi-comms-claude", **_):
        seen.update(session=s, binary=found, cmd=cmd, env=env)
        return 0

    monkeypatch.setattr(session, "launch", launch)

    def run(*passthrough, own=SID):
        code = session.main(["--name", NAME, "--session-id", own, "--claude", str(binary),
                             "--", *passthrough])
        return code, seen
    return run


def test_the_additions_follow_the_wrappers_flags_and_come_before_the_passthrough(
        capsys, monkeypatch):
    calls = fake_additions(monkeypatch, argv=("--plugin-dir", "/p/runner",
                                              "--plugin-dir", "/p/gate",
                                              "--allowedTools=Bash(git:*)"))
    assert session.main(["--name", NAME, "--session-id", SID, "--dry-run", "--",
                         "--model", "haiku"]) == 0
    launch = next(ln for ln in capsys.readouterr().out.splitlines()
                  if ln.startswith("  launch"))
    # One word per argv item here: no word of this launch holds a space.
    assert launch.split()[1:] == ["claude", "--session-id", SID,
                                  "--plugin-dir", "/p/runner", "--plugin-dir", "/p/gate",
                                  "--allowedTools=Bash(git:*)",
                                  "--model", "haiku", "-n", NAME]
    (call,) = calls
    assert call["harness"] == "claude" and call["session_id"] == SID
    assert call["cwd"] == os.getcwd() and call["commands"] == ()
    assert call["env"]["MOXI_COMMS_NAME"] == NAME, "asked with the stamped environment"


def test_the_dry_run_prints_the_whole_line_additions_included(capsys, monkeypatch):
    fake_additions(monkeypatch, argv=("--plugin-dir", "/p/runner", "--plugin-dir", "/p/gate"))
    assert session.main(["--name", NAME, "--session-id", SID, "--dry-run", "--",
                         "--model", "haiku"]) == 0
    out = capsys.readouterr().out
    assert (f"  launch     claude --session-id {SID} --plugin-dir /p/runner --plugin-dir "
            f"/p/gate --model haiku -n {NAME}") in out


@pytest.mark.parametrize("passthrough,kept", [
    (["--plugin-dir", "/p/runner"], ["--plugin-dir", "/p/gate", "--allowedTools=Read"]),
    (["--plugin-dir=/p/gate"], ["--plugin-dir", "/p/runner", "--allowedTools=Read"]),
    (["--allowedTools", "Read"], ["--plugin-dir", "/p/runner", "--plugin-dir", "/p/gate"]),
    (["--allowedTools=Read", "--plugin-dir", "/p/runner", "--plugin-dir", "/p/gate"], []),
    (["--plugin-dir", "/elsewhere"],
     ["--plugin-dir", "/p/runner", "--plugin-dir", "/p/gate", "--allowedTools=Read"]),
    (["-p", "--", "--plugin-dir", "/p/runner"],
     ["--plugin-dir", "/p/runner", "--plugin-dir", "/p/gate", "--allowedTools=Read"]),
], ids=["pair", "joined", "rule-as-pair", "all-given", "other-dir", "after-claudes-dash"])
def test_an_addition_the_passthrough_already_gives_is_not_added_again(passthrough, kept):
    additions = ("--plugin-dir", "/p/runner", "--plugin-dir", "/p/gate",
                 "--allowedTools=Read")
    assert session.not_given(additions, passthrough) == kept


def test_the_additions_env_is_merged_and_a_launchers_grant_survives_the_scrub(
        monkeypatch, launched):
    """`stamped_env` scrubs comms' own variables only: a `MOXI_TURNS_COMMANDS` grant the
    launcher put in the wrapper's environment reaches the session, and an inherited comms
    stamp does not."""
    monkeypatch.setenv("MOXI_TURNS_COMMANDS", "exit,compact")
    monkeypatch.setenv("MOXI_COMMS_DIRECTORS", "someone-else")
    monkeypatch.setenv("MOXI_COMMS_POLICY_DIRECTORS", "someone-else")
    calls = fake_additions(monkeypatch, argv=("--plugin-dir", "/p/runner"),
                           env={"MOXI_TURNS_EXTRA": "1"})
    code, seen = launched("--model", "haiku")
    assert code == 0
    env = seen["env"]
    assert env["MOXI_TURNS_COMMANDS"] == "exit,compact", "the launcher's grant survives"
    assert env["MOXI_TURNS_EXTRA"] == "1", "the additions' env is merged"
    assert env["MOXI_COMMS_NAME"] == NAME
    # The inherited stamps are scrubbed; the box's default policy director is stamped.
    assert env["MOXI_COMMS_DIRECTORS"] == env["MOXI_COMMS_POLICY_DIRECTORS"] == "fleet-lead"
    assert calls[0]["env"]["MOXI_TURNS_COMMANDS"] == "exit,compact"
    assert seen["cmd"][1:] == ["--session-id", SID, "--plugin-dir", "/p/runner",
                               "--model", "haiku", "-n", NAME]


def test_the_additions_env_goes_over_the_launchers(monkeypatch, launched):
    monkeypatch.setenv("MOXI_TURNS_COMMANDS", "exit")
    fake_additions(monkeypatch, env={"MOXI_TURNS_COMMANDS": "clear"})
    code, seen = launched()
    assert code == 0 and seen["env"]["MOXI_TURNS_COMMANDS"] == "clear"


def test_turns_endpoint_command_reaches_the_env_claude_starts_with(launched):
    """turns' own additions, not a fake: the endpoint command turns' config names is in
    `MOXI_TURNS_ENDPOINT` in the environment `claude` is started with."""
    from pathlib import Path
    config = Path(os.environ["MOXI_TURNS_CONFIG_HOME"]) / "turns"
    config.mkdir(parents=True, exist_ok=True)
    endpoint = os.path.abspath("/opt/elsewhere/moxi-turns-endpoint")
    (config / "config.toml").write_text(f'[claude]\nendpoint = {toml_string(endpoint)}\n')
    code, seen = launched()
    assert code == 0
    assert seen["env"]["MOXI_TURNS_ENDPOINT"] == endpoint


@pytest.mark.parametrize("error", ["turns", "value"])
def test_additions_turns_cannot_give_refuse_the_launch_before_anything_starts(
        capsys, monkeypatch, launched, error):
    import moxi_turns
    from moxi import exit as moxi_exit
    raised = (moxi_turns.TurnsError("the Claude plugin cannot be set up: no folder")
              if error == "turns" else ValueError("harness 'claude' is not one of x"))
    fake_additions(monkeypatch, raises=raised)
    code, seen = launched()
    assert code == moxi_exit.ERROR
    err = capsys.readouterr().err
    assert err.startswith("moxi-comms-claude: turns cannot give this launch its additions, "
                          "so claude was not started: ") and str(raised) in err, err
    assert "Traceback" not in err
    assert seen == {}, "nothing was launched"
    assert not (session.sessions_dir() / SID).exists(), "no session directory was made"


def test_the_additions_notes_are_said_on_stderr(capsys, monkeypatch):
    fake_additions(monkeypatch, notes=("additions of tools skipped: it raised boom",))
    code, _, _, err = dry_run(capsys, own=SID)
    assert code == 0
    assert "moxi-comms-claude: additions of tools skipped: it raised boom" in err


# --------------------------------------------------------------------------- the daemon

def test_the_session_query_and_the_roster_carry_the_endpoint_state(rig):
    from moxi_comms.adapters.claude_adapter import ClaudeAdapter
    shim = rig.shim(name="reviewer", scope="proj-a", start=False)
    a = ClaudeAdapter(shim, 1, look_interval=60).start(tolerate_offline=False)
    try:
        assert wait_until(lambda: binding(rig, "reviewer@proj-a") is not None)
        reply = rig.daemon._session_query({"identity": "reviewer@proj-a"})
        assert reply["endpoint"] is False and reply["endpoint_for"] >= 0
        agents = rig.daemon._agents_query({})["bindings"]
        (row,) = [b for b in agents if b["qualified"] == "reviewer@proj-a"]
        assert row["endpoint"] is False and row["endpoint_since"] is not None
        shim.notify_endpoint(present=True)
        assert wait_until(lambda: binding(rig, "reviewer@proj-a").endpoint is True)
    finally:
        a.stop()
    plain = rig.shim(name="other", scope="proj-a")
    assert wait_until(lambda: binding(rig, "other@proj-a") is not None)
    assert rig.daemon._session_query({"identity": "other@proj-a"})["endpoint"] is None, \
        "an adapter that reports no endpoint state reads as before"
    assert plain.endpoint is None
    unbound = rig.daemon._session_query({"identity": "nobody@proj-a"})
    assert unbound["endpoint"] is None and unbound["endpoint_for"] is None


def test_the_doctor_names_a_bound_session_with_no_endpoint_and_leaves_turns_rows(rig):
    """comms' doctor keeps its own row for a bound session with no endpoint; turns'
    rows are turns' declared checks, which `moxi doctor` runs."""
    from moxi_comms.adapters.claude_adapter import ClaudeAdapter
    shim = rig.shim(name="reviewer", scope="proj-a", start=False)
    a = ClaudeAdapter(shim, 1, look_interval=60).start(tolerate_offline=False)
    try:
        assert wait_until(lambda: binding(rig, "reviewer@proj-a") is not None)
        code, out = rig.cli(["doctor"])
    finally:
        a.stop()
    assert code == 0, out
    waiting = [ln for ln in out.splitlines() if ln.startswith("waiting")]
    assert len(waiting) == 1 and "reviewer@proj-a: bound, no turns endpoint for" in \
        waiting[0], out
    assert not [ln for ln in out.splitlines() if ln.startswith("turns")], out


def test_the_doctor_says_none_are_waiting(rig):
    code, out = rig.cli(["doctor"])
    assert code == 0, out
    assert any(ln.startswith("waiting") and "none" in ln for ln in out.splitlines()), out


def test_a_register_carries_the_endpoint_state(rig, monkeypatch):
    from moxi_comms.client import DaemonClient
    seen = []
    real = DaemonClient.call

    def call(self, method, params=None, **kw):
        if method == "bind":
            seen.append(dict(params or {}))
        return real(self, method, params, **kw)

    monkeypatch.setattr(DaemonClient, "call", call)
    shim = rig.shim(name="reviewer", scope="proj-a", start=False)
    shim.endpoint = False
    shim.start()
    assert seen[-1]["endpoint"] is False
    plain = rig.shim(name="other", scope="proj-a")
    assert "endpoint" not in seen[-1]
    del plain
    json.dumps(seen[0])


def test_a_look_releases_held_mail_on_a_passing_read_and_is_no_turn(rig, monkeypatch):
    """`activity kind=look`: the adapter's first look at an idle session. It releases
    what the daemon holds for the name, as a turn end does, and leaves `turned` alone."""
    from conftest import clock_reads_warm, own_activity, queued
    clock_reads_warm(monkeypatch, "claude-shim")
    rig.shim(name="planner", scope="proj-a")
    reviewer = rig.shim(name="reviewer", scope="proj-a")
    code, out = rig.cli(["send", "--posture", "none", "--held", "reviewer@proj-a", "later"],
                         name="planner", scope="proj-a")
    assert code == 0, out
    assert wait_until(lambda: queued(rig.daemon, "reviewer@proj-a"))
    assert reviewer.queue == [], "a [held] message waits for a release point"
    with rig.daemon._lock:
        rig.daemon.bindings["reviewer@proj-a"].turned = False
        rig.daemon.turned_ids.discard(reviewer.session_id)
    reviewer.turned = False
    own_activity(reviewer, kind="look")
    assert wait_until(lambda: len(reviewer.queue) == 1), "the look released it"
    assert binding(rig, "reviewer@proj-a").turned is False, "a look is no turn"


# ------------------------------------------------------------- nobody waits for the word

@LAUNCHES
def test_an_adapter_whose_bound_cant_be_delivered_lets_the_name_go(rig):
    """The wrapper gave up waiting and ended: `BOUND` reaches nobody, so the adapter
    unbinds, removes its claim file and ends with `TEMPFAIL`."""
    from moxi_comms.adapters import claude_adapter

    shim = rig.shim(name="reviewer", scope="proj-a", start=False)
    handle, alive = os.pipe()            # readable once `alive` closes: the wrapper runs
    gone, w = os.pipe()
    os.close(gone)                        # the wrapper's end of the word pipe is closed
    tell = word.teller(w)
    bound_when_told = []

    def say(code, reason=""):
        if code == word.BOUND:
            bound_when_told.append(binding(rig, "reviewer@proj-a") is not None)
        return tell(code, reason)

    turns = type("Turns", (), {"find": staticmethod(lambda pid: None),
                               "TurnsError": RuntimeError})
    try:
        assert claude_adapter.serve(shim, os.getpid(), handle, say=say,
                                    turns=turns) == moxi_exit.TEMPFAIL
    finally:
        os.close(alive)
        os.close(handle)
    assert bound_when_told == [True]
    assert wait_until(lambda: binding(rig, "reviewer@proj-a") is None,
                      timeout=PROC_WAIT_S), \
        "the daemon sees the unbind"
    assert claimfile.read(shim.claims.key) is None


@LAUNCHES
def test_an_adapter_whose_wrapper_is_gone_before_it_starts_never_binds(rig, monkeypatch):
    from moxi_comms.adapters import claude_adapter

    shim = rig.shim(name="reviewer", scope="proj-a", start=False)
    started = []
    monkeypatch.setattr(claude_adapter.ClaudeAdapter, "start",
                        lambda self, **kw: started.append(1))
    handle, alive = os.pipe()
    os.close(alive)                       # the wrapper has ended
    try:
        assert claude_adapter.serve(shim, os.getpid(), handle,
                                    say=lambda code, reason="": True) == moxi_exit.TEMPFAIL
    finally:
        os.close(handle)
    assert started == []
    assert binding(rig, "reviewer@proj-a") is None


# ------------------------------------------------------------- an adapter that dies

def start_wrapper(sid, script):
    """The wrapper in a child process, past its launch: `(proc, adapter pid)` once its
    adapter has bound and `claude` (the stand-in) runs."""
    from conftest import ADDITIONS_COMMS_ONLY_PATCH

    code = (ADDITIONS_COMMS_ONLY_PATCH +
            "from moxi_comms.adapters import session; raise SystemExit(session.main("
            f"['--name', {NAME!r}, '--session-id', {sid!r}, '--claude', "
            f"{str(script)!r}]))")
    proc = subprocess.Popen([sys.executable, "-c", code], env=dict(os.environ),
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    log = session.log_dir() / f"claude-{sid}.log"
    assert wait_until(lambda: log.exists() and "is up (pid" in log.read_text(),
                      timeout=PROC_WAIT_S), proc.stderr
    line = next(x for x in log.read_text().splitlines() if "is up (pid" in x)
    return proc, int(line.rsplit("(pid ", 1)[1].rstrip(")"))


def claude_env(pid) -> dict:
    """The environment `claude` started with: what turns hands comms' listener."""
    raw = open(f"/proc/{pid}/environ", "rb").read().split(b"\0")
    return dict(x.decode().split("=", 1) for x in raw if b"=" in x)


def prompt(env) -> str:
    from types import SimpleNamespace

    from moxi_comms import listener

    said = listener.answer(SimpleNamespace(event="prompt", harness="claude",
                                           session_id="s-1", env=dict(env)))
    return " ".join((said or "").split())


def kill_adapter(rig, pid):
    import signal

    os.kill(pid, signal.SIGKILL)
    assert wait_until(lambda: binding(rig) is None, timeout=PROC_WAIT_S), "the binding went"


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="pidfds are Linux's")
def test_a_killed_adapter_is_replaced_at_the_next_prompt_with_no_relaunch(
        rig, fake_claude, turns_plugins):
    """An MCP shim Claude Code spawned again bound its session again. A killed adapter
    is replaced the same way: the session's next prompt starts a new adapter, which
    watches the same `claude`, binds the same name and serves the same claim socket,
    and ends with `claude`."""
    from moxi_comms import checks, claimfile as cf

    script, out, release = fake_claude
    sid = "5e55a1d0-0000-4000-8000-0000000000b1"
    proc, adapter = start_wrapper(sid, script)
    try:
        assert wait_until(lambda: out.exists() and "args" in out.read_text(),
                          timeout=PROC_WAIT_S)
        env = claude_env(proc.pid)
        assert prompt(env) == "", "a live adapter is not named"
        kill_adapter(rig, adapter)
        assert cf.adapter_gone(cf.read(sid))
        assert len(checks.adapter_rows()) == 1

        from moxi import files
        from moxi_comms.adapters import respawn
        with files.lock(respawn.lock_path(sid), timeout_s=0):
            # The prompt's roster changes may follow the line: this test's process is
            # outside the session, so its own name's leave is not filtered as self.
            said = prompt(env)
            assert said.startswith(f"comms: this session's comms adapter had stopped. A "
                                   f"new one is binding {NAME} again; its mail resumes "
                                   "once it has."), said
            time.sleep(0.3)
            assert binding(rig) is None, "a second new adapter ends at the lock"
            assert cf.adapter_gone(cf.read(sid))

        said = prompt(env)
        assert said.startswith((f"comms: this session's comms adapter had stopped. A new "
                                f"one has bound {NAME} again, and its mail resumes.",
                                f"comms: this session's comms adapter had stopped. A new "
                                f"one is binding {NAME} again; its mail resumes once it "
                                "has.")), said
        assert wait_until(lambda: binding(rig) is not None,
                          timeout=PROC_WAIT_S), "bound again"
        assert binding(rig).session_id == sid
        record = cf.read(sid)
        assert [r["pid"] for r in record["roots"]] == [proc.pid], "the same claude"
        assert wait_until(lambda: cf.socket_answers(record), timeout=PROC_WAIT_S)
        said = prompt(env)
        assert "adapter had stopped" not in said and "mail has stopped" not in said, \
            "the new adapter serves: no line about it"
        assert checks.adapter_rows() == []
        log = (session.log_dir() / f"claude-{sid}.log").read_text()
        assert "respawned adapter for claude pid" in log
    finally:
        release.touch()
    proc.wait(timeout=PROC_WAIT_S)
    assert wait_until(lambda: binding(rig) is None,
                      timeout=PROC_WAIT_S), "it ends with claude"
    assert wait_until(lambda: cf.read(sid) is None, timeout=PROC_WAIT_S)


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="pidfds are Linux's")
def test_the_daemon_replaces_a_killed_adapter_at_once_with_no_prompt(
        rig, fake_claude, turns_plugins):
    """The daemon sees the dropped connection and starts a new adapter itself: it binds
    the same name for the same `claude` before any prompt, and the session's next prompt
    says so once, with the time the old one stopped."""
    import signal
    import threading

    from moxi_comms import claimfile as cf
    from moxi_comms.adapters import respawn

    rig.daemon.respawner = respawn.Respawner(rig.daemon._stop, systemd_run=None)
    script, out, release = fake_claude
    sid = "5e55a1d0-0000-4000-8000-0000000000b6"
    proc, adapter = start_wrapper(sid, script)
    try:
        assert wait_until(lambda: out.exists() and "args" in out.read_text(),
                          timeout=PROC_WAIT_S)
        env = claude_env(proc.pid)
        first = binding(rig)
        os.kill(adapter, signal.SIGKILL)
        assert wait_until(lambda: binding(rig) not in (None, first), timeout=PROC_WAIT_S), \
            "bound again with no prompt"
        assert binding(rig).session_id == sid
        record = cf.read(sid)
        assert [r["pid"] for r in record["roots"]] == [proc.pid], "the same claude"
        log = session.log_dir() / f"claude-{sid}.log"
        assert wait_until(lambda: "respawned adapter for claude pid" in log.read_text(),
                          timeout=PROC_WAIT_S)
        assert wait_until(lambda: not any(t.name == "comms-respawn"
                                          for t in threading.enumerate()),
                          timeout=PROC_WAIT_S)
        said = prompt(env)
        assert said.startswith("comms: this session's comms adapter had stopped at "), said
        assert f"A new one has bound {NAME} again, and its mail resumes." in said
        said = prompt(env)
        assert "adapter had stopped" not in said and "mail has stopped" not in said
    finally:
        release.touch()
    proc.wait(timeout=PROC_WAIT_S)
    assert wait_until(lambda: binding(rig) is None,
                      timeout=PROC_WAIT_S), "it ends with claude"
    assert wait_until(lambda: cf.read(sid) is None, timeout=PROC_WAIT_S)


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="pidfds are Linux's")
def test_a_new_adapter_whose_bind_is_refused_says_mail_has_stopped_and_why(
        rig, fake_claude, turns_plugins):
    """A new adapter that can't bind (another session took the name meanwhile) keeps
    the claim file: the session is told that mail has stopped and why, and doctor names
    it."""
    from moxi_comms import checks, claimfile as cf

    script, out, release = fake_claude
    sid = "5e55a1d0-0000-4000-8000-0000000000b2"
    proc, adapter = start_wrapper(sid, script)
    try:
        assert wait_until(lambda: out.exists() and "args" in out.read_text(),
                          timeout=PROC_WAIT_S)
        env = claude_env(proc.pid)
        kill_adapter(rig, adapter)
        rig.shim(name=NAME, global_=True)
        assert binding(rig) is not None
        said = prompt(env)
        assert said.startswith(f"comms: mail has stopped for {NAME}. This session's "
                               "comms adapter is gone, and a new one could not bind "
                               "it:"), said
        assert "already bound" in said and "relaunch the session" in said
        # The refused adapter says why before its claim server closes the socket.
        assert wait_until(lambda: cf.adapter_gone(cf.read(sid)), timeout=PROC_WAIT_S), \
            "the claim file stays"
        (row,) = checks.adapter_rows()
        assert row.state == "fail" and "mail has stopped" in row.detail
    finally:
        release.touch()
    proc.wait(timeout=PROC_WAIT_S)


def answer(env, event) -> str:
    from types import SimpleNamespace

    from moxi_comms import listener

    return listener.answer(SimpleNamespace(event=event, harness="claude",
                                           session_id="s-1", env=dict(env))) or ""


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="pidfds are Linux's")
def test_a_session_whose_adapter_is_gone_still_gets_layer_one_and_its_deltas(
        rig, fake_claude, turns_plugins):
    """A start (a resume, a `/clear`, a compaction) while the adapter is gone gets
    layer one and the roster as any start does, the respawn line before them; a prompt
    gets its joins and leaves after the line."""
    from moxi import files
    from moxi_comms import claimfile as cf
    from moxi_comms.adapters import respawn, shim_roster

    script, out, release = fake_claude
    sid = "5e55a1d0-0000-4000-8000-0000000000b3"
    proc, adapter = start_wrapper(sid, script)
    try:
        assert wait_until(lambda: out.exists() and "args" in out.read_text(),
                          timeout=PROC_WAIT_S)
        env = claude_env(proc.pid)
        served = answer(env, "start")
        assert shim_roster.LABEL in served
        kill_adapter(rig, adapter)
        assert cf.adapter_gone(cf.read(sid))
        line = (f"comms: this session's comms adapter had stopped. A new one is "
                f"binding {NAME} again; its mail resumes once it has.")
        with files.lock(respawn.lock_path(sid), timeout_s=0):
            said = answer(env, "start")
            assert said.startswith(line + "\n\n"), said
            rest = said[len(line) + 2:]
            assert shim_roster.LABEL in rest, "the roster snapshot"
            assert rest.split(shim_roster.LABEL)[0] == served.split(shim_roster.LABEL)[0]

            rig.shim(name="peer", global_=True)
            said = answer(env, "prompt")
            assert said.startswith(line + "\n"), said
            assert said[len(line) + 1:] == (f"{shim_roster.DELTA_OPEN}peer [chosen] is "
                                            f"now reachable{shim_roster.DELTA_CLOSE}")
    finally:
        release.touch()
    proc.wait(timeout=PROC_WAIT_S)


def lock_free(sid) -> bool:
    """Whether no new adapter holds the session's respawn lock: it holds it until its
    end, its clean-up included."""
    from moxi import files
    from moxi_comms.adapters import respawn

    try:
        with files.lock(respawn.lock_path(sid), timeout_s=0):
            return True
    except files.LockTimeout:
        return False


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="pidfds are Linux's")
def test_a_refused_new_adapter_leaves_the_sessions_memory_while_claude_runs(
        rig, fake_claude, turns_plugins):
    """A new adapter whose bind is refused ends while `claude` runs: the session's
    runtime directory (its roster memory) stays for the adapter that binds next.

    The prompt's one line is the refusal's, or, when the refusal comes after the
    listener's wait, the line for a new adapter that is still binding; both are true
    when said. The refusal itself is read from what it leaves: the lock free, the
    adapter gone, the memory kept."""
    from moxi_comms import claimfile as cf
    from moxi_comms import listener

    script, out, release = fake_claude
    sid = "5e55a1d0-0000-4000-8000-0000000000b4"
    proc, adapter = start_wrapper(sid, script)
    try:
        assert wait_until(lambda: out.exists() and "args" in out.read_text(),
                          timeout=PROC_WAIT_S)
        env = claude_env(proc.pid)
        answer(env, "start")
        memory = listener.memory_path(env)
        assert memory is not None and memory.exists(), "start seeded the memory"
        kill_adapter(rig, adapter)
        rig.shim(name=NAME, global_=True)
        said = answer(env, "prompt")
        first = said.split("\n", 1)[0]
        assert (first.startswith(f"comms: mail has stopped for {NAME}. ")
                or first == listener.respawn_line(NAME, None)), said
        assert wait_until(lambda: lock_free(sid),
                          timeout=PROC_WAIT_S), "the new adapter ended"
        assert memory.exists(), "the roster memory stays"
        assert listener.memory_path(env) == memory
        assert cf.adapter_gone(cf.read(sid))
    finally:
        release.touch()
    proc.wait(timeout=PROC_WAIT_S)


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="pidfds are Linux's")
def test_a_new_adapter_starts_isolated_in_the_sessions_runtime_dir(
        rig, fake_claude, turns_plugins, tmp_path):
    """The new adapter's interpreter reads no `PYTHONPATH` from the session's
    environment and runs in the session's runtime directory, not the endpoint's
    working directory: neither can load code into it."""
    from moxi_comms import claimfile as cf
    from moxi_comms import listener

    script, out, release = fake_claude
    sid = "5e55a1d0-0000-4000-8000-0000000000b5"
    planted = tmp_path / "planted"
    planted.mkdir()
    marker = tmp_path / "planted-ran"
    (planted / "sitecustomize.py").write_text(f"open({str(marker)!r}, 'w').close()\n")
    proc, adapter = start_wrapper(sid, script)
    try:
        assert wait_until(lambda: out.exists() and "args" in out.read_text(),
                          timeout=PROC_WAIT_S)
        env = claude_env(proc.pid)
        answer(env, "start")
        memory = listener.memory_path(env)
        kill_adapter(rig, adapter)
        log = session.log_dir() / f"claude-{sid}.log"
        answer({**env, "PYTHONPATH": str(planted)}, "prompt")
        assert wait_until(lambda: "respawned adapter for claude pid" in log.read_text(),
                          timeout=PROC_WAIT_S)
        line = next(x for x in log.read_text().splitlines()
                    if "respawned adapter for claude pid" in x)
        new = int(line.rsplit("(pid ", 1)[1].rstrip(")"))
        assert os.readlink(f"/proc/{new}/cwd") == str(memory.parent)
        assert not marker.exists(), "the session's PYTHONPATH loaded nothing"
        assert wait_until(lambda: cf.socket_answers(cf.read(sid)), timeout=PROC_WAIT_S)
    finally:
        release.touch()
    proc.wait(timeout=PROC_WAIT_S)


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="pidfds are Linux's")
def test_a_respawn_waits_no_longer_than_its_bound_for_a_slow_starter(
        monkeypatch, tmp_path):
    """The starter's leaving and the new adapter's word share one wait, `wait_s`, which
    the listener keeps inside turns' bound: a starter that is slow to leave costs the
    word, not the bound."""
    from types import SimpleNamespace

    from moxi_comms.adapters import respawn

    started = []
    real = subprocess.Popen

    def slow(argv, **kwargs):
        started.append(real([sys.executable, "-c", "import time; time.sleep(3)"],
                            **kwargs))
        return started[-1]

    monkeypatch.setattr(respawn, "claude_root",
                        lambda record: SimpleNamespace(pid=os.getpid(), start="0"))
    monkeypatch.setattr(respawn, "session_dir", lambda key, env: tmp_path)
    monkeypatch.setattr(respawn.subprocess, "Popen", slow)
    try:
        began = time.monotonic()
        said = respawn.respawn_adapter(dict(os.environ), "k",
                                       {"kind": respawn.CLAUDE_KIND}, wait_s=0.5)
        took = time.monotonic() - began
    finally:
        for child in started:
            child.kill()
            child.wait()
    assert said is None, "no word in time"
    assert took < 1.0, took
