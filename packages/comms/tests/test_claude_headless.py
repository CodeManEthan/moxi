"""`moxi comms claude --headless`: a Claude session nobody sits in, run by turns' Claude
host, that holds its comms name until its exit rule ends it.

The wrapper's own steps run in this process with `session.launch` replaced, so nothing
forks: the host's line, the session id it names, and each refusal before anything
starts. One launch runs for real in a child process, with a stand-in host that records
what it was exec'd with and ends when its lifeline closes. The adapter runs on the rig's
daemon against a stand-in turns endpoint (`turns_endpoint.FakeEndpoint`) reached through
the real `moxi_turns` library, with its exit watch stepped by hand on a hand-moved clock.
A dead adapter of a headless session is not replaced, by the daemon or the listener.
"""

from __future__ import annotations

import json
import logging
import os
import signal
import stat
import subprocess
import sys
import threading
import time

import pytest
from claim_kit import wait_for_claim
from conftest import clock_reads_warm, wait_until
from turns_endpoint import CLAUDE, FakeEndpoint, lose, refuse

from moxi import exit as moxi_exit
from moxi import modules
from moxi_comms import claimfile, listener, paths
from moxi_comms.adapters import claude_adapter, headless, respawn, session
from moxi_comms.adapters.claude_adapter import ClaudeAdapter
from moxi_comms.claimhold import CLAIM_SOCKET_ENV
from moxi_comms.membership import DEFAULT_PROC, TREE
from moxi_dev.testing import PROC_WAIT_S

pytestmark = pytest.mark.skipif(sys.platform == "win32",
                                reason="Windows: the wrapper forks its adapter (os.fork), "
                                       "which Windows lacks")

NAME = "nobody"
SID = "5e55a1d0-0000-4000-8000-0000000000d1"
OTHER = "5e55a1d0-0000-4000-8000-0000000000d2"
BRIEF = "summarise the open branches"


# --------------------------------------------------------------------------- the wrapper

@pytest.fixture
def host(monkeypatch, tmp_path):
    """turns' Claude host as `moxi.paths.script` finds it: a stand-in executable."""
    from moxi import paths as moxi_paths

    path = tmp_path / session.HOST
    path.write_text("#!/bin/sh\n")
    path.chmod(0o755)
    real = moxi_paths.script
    monkeypatch.setattr(moxi_paths, "script",
                        lambda name: path if name == session.HOST else real(name))
    return path


@pytest.fixture
def launched(monkeypatch, host):
    """Run the wrapper to its exec and keep what it would exec, or None when it stopped
    before: `run(*own, passthrough=())` answers (exit, the capture, stderr)."""
    def run(*own, passthrough=(), capsys=None):
        seen = {}

        def launch(s, found, cmd, env, *, prog="moxi-comms-claude", **_):
            seen.update(session=s, binary=found, cmd=cmd, env=env)
            return 0

        monkeypatch.setattr(session, "launch", launch)
        code = session.main(["--name", NAME, *own, "--", *passthrough])
        return code, seen or None
    return run


def host_line(cmd: list[str]) -> tuple[list[str], list[str]]:
    """The host's own flags and its passthrough less turns' `--plugin-dir` pairs and the
    native label."""
    own, rest = cmd[1:cmd.index("--")], cmd[cmd.index("--") + 1:]
    out, i = [], 0
    while i < len(rest):
        if rest[i] == "--plugin-dir":
            i += 2
            continue
        out.append(rest[i])
        i += 1
    assert out[-2:] == ["-n", NAME], "every run carries the session's label"
    return own, out[:-2]


def test_a_dry_run_prints_the_hosts_line_the_rule_and_the_brief(capsys, host):
    assert session.main(["--name", NAME, "--session-id", SID, "--dry-run", "--headless",
                         "--brief", BRIEF, "--exit", "idle=5m", "--exit", "cold", "--",
                         "--model", "haiku"]) == 0
    out = capsys.readouterr().out.splitlines()
    launch = next(ln for ln in out if ln.startswith("  launch")).split()[1:]
    assert launch[0] == str(host)
    own, passthrough = host_line(launch)
    assert own == ["--cwd", os.getcwd(), "--session-id", SID]
    assert passthrough == ["--model", "haiku"], \
        "the wrapper's --session-id is the host's flag, never a passthrough word"
    assert any(ln.startswith("  headless   no window; ends on idle=5m, cold") for ln in out)
    brief = session.sessions_dir() / SID / session.BRIEF_NAME
    assert f"  brief      {brief} ({len(BRIEF)} chars, the first turn)" in out
    assert not brief.exists(), "a dry run writes no brief"


@pytest.fixture
def no_host(monkeypatch):
    """`moxi.paths.script` finds every console script but turns' Claude host."""
    from moxi import paths as moxi_paths

    real = moxi_paths.script

    def script(name):
        if name == session.HOST:
            raise FileNotFoundError(name)
        return real(name)

    monkeypatch.setattr(moxi_paths, "script", script)


def test_a_dry_run_without_the_host_installed_still_prints_its_line(capsys, no_host):
    assert session.main(["--name", NAME, "--dry-run", "--headless", "--brief", BRIEF]) == 0
    launch = next(ln for ln in capsys.readouterr().out.splitlines()
                  if ln.startswith("  launch")).split()[1:]
    assert launch[0] == session.HOST


def test_a_launch_execs_the_host_with_the_new_sessions_id(launched):
    code, seen = launched("--session-id", SID, "--headless", "--brief", BRIEF,
                          passthrough=("--model", "haiku"))
    assert code == 0
    s = seen["session"]
    assert s.headless and s.brief == BRIEF and s.exit_rule.values == ("done",)
    assert seen["binary"] == str(seen["cmd"][0])
    own, passthrough = host_line(seen["cmd"])
    assert own == ["--cwd", os.getcwd(), "--session-id", SID]
    assert passthrough == ["--model", "haiku"]


def test_a_continued_session_is_named_by_its_resume_which_goes_whole(launched):
    code, seen = launched("--headless", "--brief", BRIEF, passthrough=("--resume", OTHER))
    assert code == 0
    own, passthrough = host_line(seen["cmd"])
    assert own[-2:] == ["--session-id", OTHER]
    assert passthrough == ["--resume", OTHER]
    assert seen["session"].id == OTHER


def test_a_fork_gets_the_wrappers_id_and_its_resume_goes_whole(launched):
    code, seen = launched("--session-id", SID, "--headless", "--brief", BRIEF,
                          passthrough=("--resume", OTHER, "--fork-session"))
    assert code == 0
    own, passthrough = host_line(seen["cmd"])
    assert own[-2:] == ["--session-id", SID]
    assert passthrough == ["--resume", OTHER, "--fork-session"]


def test_a_fork_with_no_id_of_the_wrappers_gets_a_new_one(launched):
    import uuid

    code, seen = launched("--headless", "--brief", BRIEF,
                          passthrough=("--resume", OTHER, "--fork-session"))
    assert code == 0
    own, _ = host_line(seen["cmd"])
    assert own[-1] != OTHER and str(uuid.UUID(own[-1])) == own[-1]


@pytest.mark.parametrize("resume, host_id", [
    ((), SID), (("--resume", SID), SID), (("--resume", OTHER, "--fork-session"), SID)],
    ids=["new", "continued", "forked"])
def test_the_launchers_headless_line_is_taken(launched, resume, host_id):
    """The line Moxi's launcher composes for a headless Claude launch with an identity:
    the wrapper's `--session-id`, then claude's flags with a resume or fork first."""
    code, seen = launched("--session-id", SID, "--native-name", "Planner", "--headless",
                          "--exit", "after=2h", "--brief", "Brief from launcher\n\nb",
                          passthrough=(*resume, "--append-system-prompt-file",
                                       "/state/runs/r1.prompt.md",
                                       "--permission-mode", "default"))
    assert code == 0, "every word of the launcher's line is one the host takes"
    own = seen["cmd"][1:seen["cmd"].index("--")]
    assert own[-2:] == ["--session-id", host_id]


def test_the_brief_can_come_from_a_file(launched, tmp_path):
    brief = tmp_path / "brief.txt"
    brief.write_text("from a file\n")
    code, seen = launched("--headless", "--brief-file", str(brief))
    assert code == 0 and seen["session"].brief == "from a file\n"


def test_a_rule_that_idles_without_cold_warns_once(launched, capsys):
    code, _ = launched("--headless", "--brief", BRIEF, "--exit", "idle=30m")
    assert code == 0
    assert capsys.readouterr().err.count(headless.COLD_GAP) == 1


@pytest.mark.parametrize("own, passthrough, says", [
    (("--exit", "done"), (), "--exit goes with --headless"),
    (("--brief", BRIEF), (), "--brief goes with --headless"),
    (("--brief-file", "f"), (), "--brief-file goes with --headless"),
    (("--headless",), (), "--headless needs its brief"),
    (("--headless", "--brief", BRIEF, "--brief-file", "f"), (), "--headless needs its brief"),
    (("--headless", "--brief", "  "), (), "the brief is empty"),
    (("--headless", "--brief", BRIEF, "--exit", "soon"), (), "soon"),
    (("--headless", "--brief", BRIEF), ("-c",), "continues a session only by its id"),
    (("--headless", "--brief", BRIEF), ("--continue",), "continues a session only by its id"),
    (("--headless", "--brief", BRIEF), ("--resume",), "continues a session only by its id"),
    (("--headless", "--brief", BRIEF), ("-p",), "turns' Claude host would refuse"),
    (("--headless", "--brief", BRIEF), ("--print",), "turns' Claude host would refuse"),
    (("--headless", "--brief", BRIEF), ("--bare",), "turns' Claude host would refuse"),
    (("--headless", "--brief", BRIEF), ("--worktree",), "turns' Claude host would refuse"),
    (("--headless", "--brief", BRIEF), ("--session-id", SID),
     "turns' Claude host would refuse"),
    (("--headless", "--brief", BRIEF), ("--settings", '{"disableAllHooks": true}'),
     "turns' Claude host would refuse"),
])
def test_each_refusal_exits_2_before_anything_starts(launched, capsys, own, passthrough,
                                                     says):
    code, seen = launched(*own, passthrough=passthrough)
    assert code == 2 and seen is None
    err = capsys.readouterr().err
    assert says in err, err


def test_a_fork_with_nothing_to_fork_is_refused_before_anything_starts(launched, capsys):
    code, seen = launched("--headless", "--brief", BRIEF, passthrough=("--fork-session",))
    assert code == 2 and seen is None
    assert "turns' Claude host would refuse" in capsys.readouterr().err


def test_a_host_that_is_not_installed_ends_the_launch_with_an_error(capsys, monkeypatch,
                                                                    no_host):
    launches = []
    monkeypatch.setattr(session, "launch", lambda *a, **k: launches.append(a) or 0)
    assert session.main(["--name", NAME, "--headless", "--brief", BRIEF]) == moxi_exit.ERROR
    assert launches == []
    assert f"turns' Claude host ({session.HOST}) is not installed" in \
        capsys.readouterr().err


# --------------------------------------------------------------- the launch, for real

@pytest.fixture
def stand_in_host(tmp_path):
    """A host that records its argv, its lifeline and its pid, then reads its lifeline
    until it closes and says so."""
    out = tmp_path / "host.out"
    script = tmp_path / session.HOST
    script.write_text(
        f"#!{sys.executable}\n"
        "import json, os, stat, sys\n"
        f"out = {str(out)!r}\n"
        "fd = int(os.environ['MOXI_LIFELINE_FD'])\n"
        "with open(out, 'a') as fh:\n"
        "    fh.write(json.dumps({'argv': sys.argv[1:], 'pid': os.getpid(),\n"
        "                         'pipe': stat.S_ISFIFO(os.fstat(fd).st_mode)}) + '\\n')\n"
        "while os.read(fd, 64):\n"
        "    pass\n"
        "with open(out, 'a') as fh:\n"
        "    fh.write('lifeline-closed\\n')\n")
    script.chmod(0o755)
    return script, out


def test_the_host_holds_a_lifeline_only_the_adapter_closes(rig, stand_in_host):
    from conftest import ADDITIONS_COMMS_ONLY_PATCH

    script, out = stand_in_host
    code = (ADDITIONS_COMMS_ONLY_PATCH +
            "import moxi.paths as _mp, pathlib as _pl; "
            f"_mp.script = lambda name: _pl.Path({str(script)!r}); "
            "from moxi_comms.adapters import session; raise SystemExit(session.main("
            f"['--name', {NAME!r}, '--global', '--session-id', {SID!r}, '--headless', "
            f"'--brief', {BRIEF!r}, '--exit', 'after=2h']))")
    proc = subprocess.Popen([sys.executable, "-c", code], env=dict(os.environ),
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        assert wait_until(lambda: out.exists() and out.read_text().strip(),
                          timeout=PROC_WAIT_S), proc.stderr.read1().decode()
        started = json.loads(out.read_text().splitlines()[0])
        assert started["pid"] == proc.pid, "the host keeps the wrapper's pid"
        assert started["pipe"] is True, "the host holds the lifeline's read end"
        assert started["argv"][:4] == ["--cwd", os.getcwd(), "--session-id", SID]
        brief = session.sessions_dir() / SID / session.BRIEF_NAME
        assert brief.read_text() == BRIEF
        assert stat.S_IMODE(brief.stat().st_mode) == 0o600
        record = wait_for_claim(SID)
        assert (record["claim"]["headless"], record["claim"]["exit"]) == (True,
                                                                         ["after=2h"])
        time.sleep(0.3)
        assert "lifeline-closed" not in out.read_text(), "the adapter holds it open"
        log = session.log_dir() / f"claude-{SID}.log"
        assert wait_until(lambda: "is up (pid" in log.read_text(), timeout=PROC_WAIT_S)
        line = next(x for x in log.read_text().splitlines() if "is up (pid" in x)
        os.kill(int(line.rsplit("(pid ", 1)[1].rstrip(")")), signal.SIGKILL)
        proc.wait(timeout=PROC_WAIT_S)
        assert "lifeline-closed" in out.read_text(), "the host ended on its lifeline"
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
    assert wait_until(lambda: NAME not in rig.daemon.bindings, timeout=PROC_WAIT_S)


# --------------------------------------------------------------------------- the adapter

class WatchClock:
    """The exit watch's monotonic clock, moved by hand."""

    def __init__(self):
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


@pytest.fixture
def warm(monkeypatch):
    clock_reads_warm(monkeypatch, "claude-shim")


@pytest.fixture
def endpoints():
    made: list[FakeEndpoint] = []

    def make(**kw) -> FakeEndpoint:
        kw.setdefault("session_id", SID)
        ep = FakeEndpoint(**kw)
        made.append(ep)
        return ep

    yield make
    for ep in made:
        ep.go_away("the test ended")


IDENTITY = "reviewer@proj-a"
PLANNER = dict(name="planner", scope="proj-a")


@pytest.fixture
def headless_adapter(rig, warm, endpoints, monkeypatch):
    """A headless adapter of `reviewer@proj-a` with its brief, over a stand-in endpoint
    that is open once `open=True`; its watch is stepped by hand (`headless_step()`) on a
    hand-moved clock (`.watch_time`), and what would end the host is kept in `.ended`."""
    made: list[ClaudeAdapter] = []

    def make(*rule, open_endpoint=True, loop=False, **ep_kw) -> ClaudeAdapter:
        if not loop:
            monkeypatch.setattr(ClaudeAdapter, "_headless_loop", lambda self: None)
        rule_obj = headless.parse_exit(rule, harness="claude")
        shim = rig.shim(name="reviewer", scope="proj-a", session_id=None, start=False,
                        headless_exit=rule_obj.values)
        shim.session_id = SID
        clock = WatchClock()
        a = ClaudeAdapter(shim, os.getpid(), look_interval=0.05, idle_poll=0.02,
                          idle_settle=0.05, brief=BRIEF, exit_rule=rule_obj,
                          watch_clock=clock, headless_tick_s=3600.0)
        a.watch_time = clock
        a.ended = []
        a.on_headless_end = lambda cause, waiting, why: a.ended.append(
            (cause, waiting, why))
        a.ep = endpoints(**ep_kw)
        if open_endpoint:
            a.ep.open()
        a.start(tolerate_offline=False)
        made.append(a)
        return a

    yield make
    for a in made:
        a.stop()


def send(rig, text, *flags):
    return rig.send(IDENTITY, text, *flags, sender=PLANNER)


def brief_handed(a) -> str:
    """The delivery id the brief went in as."""
    assert wait_until(lambda: a.ep.by_ref(headless.BRIEF_REF))
    return a.ep.by_ref(headless.BRIEF_REF)[0]


def brief_turn_ends(a, outcome="answer"):
    brief_handed(a)
    assert wait_until(lambda: a.exit_watch.turn_running)
    a.ep.end_turn(outcome)
    assert wait_until(lambda: a.exit_watch.brief_outcome == outcome)


def past_the_settle_window(a):
    a.watch_time.t += headless.DONE_READ_AFTER_S


def test_the_watch_starts_at_the_bind_before_any_look(headless_adapter):
    a = headless_adapter(open_endpoint=False)
    assert a.exit_watch is not None and a.exit_watch.found is False
    a.ep.open()
    brief_handed(a)
    assert a.exit_watch.found


def test_the_brief_goes_first_and_mail_after_its_turn(rig, headless_adapter):
    a = headless_adapter(open_endpoint=False)
    assert send(rig, "waited for the endpoint")[0] == 0
    a.ep.open()
    did = brief_handed(a)
    method, _, ref, text = a.ep.calls[0]
    assert (method, ref, text) == ("deliver", "brief", BRIEF)
    assert a.ep.deliveries[did]["by"] is None, "the brief is not mail"
    assert send(rig, "while the brief runs")[0] == 0
    assert send(rig, "an interrupt while the brief runs", "--interrupt")[0] == 0
    time.sleep(0.3)
    assert len(a.ep.calls) == 1, "no mail goes in, steered or not, while the brief runs"
    brief_turn_ends(a)
    assert wait_until(lambda: len(a.ep.calls) >= 2)
    method, _, _, text = a.ep.calls[1]
    assert method == "deliver" and "waited for the endpoint" in text
    assert "while the brief runs" in text


def test_interrupt_mail_steers_into_a_mail_turn_once_the_brief_has_answered(
        rig, headless_adapter):
    a = headless_adapter()
    brief_turn_ends(a)
    assert send(rig, "start a turn")[0] == 0
    assert wait_until(lambda: len(a.ep.calls) == 2 and a.ep.turn is not None)
    assert send(rig, "and this, now", "--interrupt")[0] == 0
    assert wait_until(lambda: len(a.ep.calls) == 3)
    method, _, _, text = a.ep.calls[2]
    assert method == "steer" and "and this, now" in text


def test_the_brief_is_handed_once_across_looks(headless_adapter):
    a = headless_adapter()
    brief_turn_ends(a)
    a.ep.go_away("a reload")
    a.ep = FakeEndpoint(session_id=SID).open()
    try:
        assert wait_until(lambda: a.session is not None and a.ep.watchers)
        time.sleep(0.2)
        assert a.ep.by_ref(headless.BRIEF_REF) == []
    finally:
        a.ep.go_away("the test ended")


def test_the_claim_records_headless_and_the_rule(headless_adapter):
    a = headless_adapter("idle=5m", "cold")
    record = wait_for_claim(a.shim.claims.key)
    assert (record["claim"]["headless"], record["claim"]["exit"]) == (True,
                                                                     ["idle=5m", "cold"])


@pytest.mark.parametrize("answer, says", [(refuse("busy"), "refused: busy"),
                                          (lose("the endpoint went away"), "lost")])
def test_a_refused_or_lost_brief_ends_the_session(headless_adapter, answer, says):
    a = headless_adapter(open_endpoint=False)
    a.ep.script = [answer]
    a.ep.open()
    assert wait_until(lambda: a.exit_watch.brief_refused is not None)
    assert says in a.exit_watch.brief_refused
    assert a.headless_step() == "brief-failed"
    (cause, _waiting, why), = a.ended
    assert cause == "brief-failed" and "the brief was not taken" in why
    assert a.ep.agents_calls == 0, "no turn ran, so nothing of its runs"


def test_an_endpoint_that_goes_with_the_brief_open_fails_it(headless_adapter):
    a = headless_adapter(auto=False)
    brief_handed(a)
    a.ep.go_away("the host crashed")
    assert wait_until(lambda: a.exit_watch.brief_refused is not None)
    assert a.headless_step() == "brief-failed"


@pytest.mark.parametrize("outcome", ["error", "aborted"])
def test_a_brief_turn_that_ends_otherwise_than_answer_fails_the_brief(headless_adapter,
                                                                      outcome):
    a = headless_adapter()
    brief_turn_ends(a, outcome)
    assert a.headless_step() is None, "it waits for the session's busy work first"
    assert a.headless_step() == "brief-failed"
    assert a.ep.agents_calls == 1
    assert a.ended[0][2] == f"the brief's turn ended {outcome}"


@pytest.fixture
def turn_record(monkeypatch):
    """The launcher's turn record for a launch this test's adapters belong to: a
    function that reads it, or None before one is written."""
    found = modules.load("launcher", interface=4)
    assert found.ok, found.reason
    request_id = "claude-headless-turns"
    monkeypatch.setenv(found.api.REQUEST_ENV, request_id)
    path = found.api.turn_result_path(request_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    return lambda: json.loads(path.read_text()) if path.exists() else None


def test_a_brief_turn_that_answers_is_recorded_completed(headless_adapter, turn_record):
    """A turn the host read as `answer` from the run's result is the launcher's
    completed brief, however its tool calls went."""
    a = headless_adapter()
    brief_turn_ends(a)
    assert wait_until(lambda: turn_record() is not None)
    assert turn_record() == {"outcome": "answer", "error": None, "turn": "brief",
                             "brief_completed": True}


def test_a_brief_turn_error_is_recorded_with_the_harness_error(headless_adapter,
                                                                turn_record):
    a = headless_adapter()
    brief_handed(a)
    assert wait_until(lambda: a.exit_watch.turn_running)
    a.ep.end_turn("error", error="API Error: 529 overloaded")
    assert wait_until(lambda: turn_record() is not None)
    assert turn_record() == {"outcome": "error", "error": "API Error: 529 overloaded",
                             "turn": "brief", "brief_completed": False}


def test_a_later_turn_error_follows_the_completed_brief(rig, headless_adapter,
                                                        turn_record):
    a = headless_adapter()
    brief_turn_ends(a)
    assert wait_until(lambda: turn_record() is not None)
    assert send(rig, "one more")[0] == 0
    assert wait_until(lambda: a.ep.turn is not None)
    a.ep.end_turn("error", error="server_overloaded")
    assert wait_until(lambda: turn_record()["outcome"] == "error")
    assert turn_record() == {"outcome": "error", "error": "server_overloaded",
                             "turn": "later", "brief_completed": True}


def test_a_refused_brief_is_recorded_failed(headless_adapter, turn_record):
    a = headless_adapter(open_endpoint=False)
    a.ep.script = [refuse("busy")]
    a.ep.open()
    assert wait_until(lambda: a.exit_watch.brief_refused is not None)
    assert a.headless_step() == "brief-failed"
    record = turn_record()
    assert (record["outcome"], record["turn"], record["brief_completed"]) == (
        "error", "brief", False)
    assert "the brief was not taken" in record["error"]


def test_the_ready_bound_fails_a_brief_whose_session_is_never_found(headless_adapter):
    a = headless_adapter(open_endpoint=False)
    assert a.headless_step() is None
    a.watch_time.t += headless.HEADLESS_READY_WAIT_S
    assert a.headless_step() == "brief-failed"
    assert a.ended[0][2] == f"not ready within {headless.HEADLESS_READY_WAIT_S}s"


def test_done_reads_after_the_settle_window_with_a_look_then_the_agents_answer(
        rig, headless_adapter, monkeypatch):
    looks = []
    real = rig.daemon._on_look
    monkeypatch.setattr(rig.daemon, "_on_look", lambda b: looks.append(b.qualified)
                        or real(b))
    a = headless_adapter()
    brief_turn_ends(a)
    looks.clear()                         # the first look's own release
    a.watch_time.t += 5
    assert a.headless_step() is None and looks == [], "no read inside the window"
    past_the_settle_window(a)
    assert a.headless_step() is None, "the busy work is read first"
    assert looks == [IDENTITY], "the look went on the binding's own connection"
    assert a.headless_step() == "done"
    assert a.ended == [("done", 0, "")]
    assert a.ep.agents_calls == 1


def test_a_turn_claude_code_starts_itself_feeds_the_watch(headless_adapter):
    """A background subagent's report is a turn the session starts with no delivery:
    `done` waits for its end."""
    a = headless_adapter()
    brief_turn_ends(a)
    a.ep.start_turn(None)
    assert wait_until(lambda: a.exit_watch.turn_running)
    past_the_settle_window(a)
    assert a.headless_step() is None and a.headless_step() is None
    a.ep.end_turn("answer")
    assert wait_until(lambda: not a.exit_watch.turn_running)
    past_the_settle_window(a)
    a.headless_step()
    assert a.headless_step() == "done"


def agent(state="running", kind="subagent", *, final=False) -> dict:
    return {"id": f"a-{state}-{kind}", "kind": kind, "state": state, "final": final}


def test_an_automatic_cause_waits_while_the_host_lists_busy_work(headless_adapter):
    a = headless_adapter()
    a.ep.agent_entries = [agent(), agent(kind="monitor")]
    brief_turn_ends(a)
    past_the_settle_window(a)
    assert a.headless_step() is None
    a.watch_time.t += 5
    assert a.headless_step() is None
    a.ep.agents_complete = False
    a.ep.agent_entries = []
    a.watch_time.t += 5
    assert a.headless_step() is None, "a list turns can't vouch for is busy"
    a.ep.agents_complete = True
    a.ep.agent_entries = [agent("done", final=True)]
    a.watch_time.t += 5
    assert a.headless_step() == "done"
    assert a.ep.agents_calls == 3


def test_with_no_agents_list_nothing_is_asked_and_nothing_waits(headless_adapter):
    a = headless_adapter(capabilities=CLAUDE - {"agents"})
    brief_turn_ends(a)
    past_the_settle_window(a)
    assert a.headless_step() == "done"
    assert a.ep.agents_calls == 0


@pytest.mark.parametrize("kind, cause", [("cold", "cold"), ("unknown", "cache-unreadable")])
def test_cold_fires_on_the_daemons_read_of_the_name(headless_adapter, kind, cause):
    a = headless_adapter("cold")
    a._read_cache_kind = lambda: kind
    brief_turn_ends(a)
    first = a.headless_step()
    if kind == "unknown":
        assert first is None
        a.watch_time.t += headless.HEADLESS_READY_WAIT_S
        a.headless_step()
    assert a.headless_step() == cause


def test_cold_reads_the_daemons_session_answer(headless_adapter):
    a = headless_adapter("cold")
    brief_turn_ends(a)
    assert a._read_cache_kind() == "warm"
    assert a.headless_step() is None
    assert a.exit_watch.cache_kind == "warm"


def test_exit_session_through_the_claim_socket_ends_it_once(headless_adapter):
    a = headless_adapter("after=10m")
    assert a.shim.claims.end_answer() == {"ok": True, "ending": True}
    assert wait_until(lambda: a.ended)
    a.watch_time.t += 600
    assert a.headless_step() is None, "the first cause wins"
    assert [cause for cause, _, _ in a.ended] == ["exit-session"]


def test_the_watch_thread_steps_on_the_adapters_events(headless_adapter):
    a = headless_adapter(open_endpoint=False, loop=True)
    a.ep.script = [refuse("busy")]
    a.ep.open()
    assert wait_until(lambda: a.ended)
    assert a.ended[0][0] == "brief-failed"


# ------------------------------------------------------------ serve's end of the host

@pytest.fixture
def served(rig, warm, endpoints, caplog):
    """`claude_adapter.serve` of a headless session on a thread, over a stand-in host (a
    child process, `serve`'s handle a `moxi.proc.Handle` on it) whose endpoint the test opens.
    `.ends()` reads the end lines logged so far."""
    from moxi import proc as moxi_proc

    caplog.set_level(logging.INFO)
    hosts: list = []
    handles: list = []

    def build(*rule):
        host = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
        hosts.append(host)
        handle = moxi_proc.Handle.open(host.pid, moxi_proc.identity(host.pid))
        handles.append(handle)
        rule_obj = headless.parse_exit(rule, harness="claude")
        shim = rig.shim(name="reviewer", scope="proj-a", session_id=None, start=False,
                        headless_exit=rule_obj.values)
        shim.session_id = SID
        ep = endpoints(pid=host.pid).open()
        got: dict = {}
        runner = threading.Thread(target=lambda: got.setdefault(
            "code", claude_adapter.serve(shim, host.pid, handle,
                                         say=lambda code, reason="": True,
                                         brief=BRIEF, exit_rule=rule_obj)), daemon=True)
        runner.start()
        out = type("Served", (), {})()
        out.host, out.runner, out.served, out.shim, out.ep = host, runner, got, shim, ep
        out.ends = lambda: [r.getMessage() for r in caplog.records
                            if r.getMessage().startswith("headless session ended")]
        return out

    yield build
    for host in hosts:
        if host.poll() is None:
            host.kill()
        host.wait()
    for handle in handles:
        handle.close()


def test_a_cause_ends_the_host_by_its_handle(served):
    s = served("after=2h")
    assert wait_until(lambda: s.ep.by_ref(headless.BRIEF_REF)), "the brief went in"
    s.shim.claims.on_end()
    s.runner.join(PROC_WAIT_S)
    assert s.served == {"code": 0}
    assert s.host.wait(PROC_WAIT_S) == -signal.SIGTERM
    assert s.ends() == ["headless session ended: exit-session; 0 row(s) left waiting "
                        "for the name"]


def test_a_host_that_ends_on_its_own_logs_host_ended(served):
    s = served()
    assert wait_until(lambda: s.ep.by_ref(headless.BRIEF_REF))
    s.host.kill()
    s.runner.join(PROC_WAIT_S)
    assert s.served == {"code": 0}
    assert s.ends() == ["headless session ended: host-ended; 0 row(s) left waiting for "
                        "the name"]


# --------------------------------------------------------------------------- respawn

KEY = "5e55a1d0-0000-4000-8000-0000000000d9"


def headless_record(sock) -> dict:
    pid = os.getpid()
    return {"kind": respawn.CLAUDE_KIND, "socket": str(sock),
            "claim": {"qualified": "planner", "name": "planner", "headless": True,
                      "exit": ["done"]},
            "state": "bound",
            "roots": [{"pid": pid, "start": DEFAULT_PROC.start_time(pid), "reach": TREE}]}


def test_the_daemons_starter_leaves_a_headless_claim(monkeypatch, caplog):
    started = []
    monkeypatch.setattr(respawn, "session_env", lambda record: {"stand-in": "1"})
    monkeypatch.setattr(respawn, "_start", lambda *a, **k: started.append(a))
    claimfile.write(KEY, headless_record(paths.claim_socket(KEY)))
    r = respawn.Respawner(threading.Event(), systemd_run=None, gone_wait_s=1.0,
                          poll_s=0.05)
    with caplog.at_level(logging.WARNING):
        assert r.after_drop(KEY, "-") is None
    assert started == []
    assert respawn.HEADLESS_ENDS in caplog.text
    assert claimfile.read(KEY)["claim"]["headless"] is True, "the claim is left"


def test_the_listeners_starter_says_the_session_ends_with_its_adapter(monkeypatch):
    started = []
    monkeypatch.setattr(respawn, "_start", lambda *a, **k: started.append(a))
    sock = paths.claim_socket(KEY)
    claimfile.write(KEY, headless_record(sock))
    said = listener.respawn_gone_adapter(dict(os.environ, **{CLAIM_SOCKET_ENV: str(sock)}))
    assert said == listener.headless_ended_line("planner")
    assert started == []
    assert claimfile.read(KEY) is not None, "the claim is left"
