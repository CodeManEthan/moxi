"""comms' wrapper's bind: a launch with an identity waits until the wrapper has bound the
name or ended, and an end before the bind ends the row `failed` with its cause, from the
exit status where the target can read it (a slot's pane) and from comms' state of the
name where it can't (this terminal, through the detached deliverer). The wait lasts
comms' own `BIND_WAIT` and a margin; a wrapper still alive when it runs out ends the row
only when comms lists its harness as one whose wrapper ends the launch on an unanswered
bind (`ENDS_ON_BIND_TIMEOUT`) and comms says the name isn't this launch's. Each case that
depends on that list runs with both lists comms could give: Claude's and Codex's
wrappers both in it, and Claude's alone."""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import exit as exits
from moxi import modules, proc
from moxi_dev.testing import PROC_WAIT_S

import launcher_fake_slots as fake
import launcher_fake_turns as fake_turns
from moxi_launcher import api, catalog, first, presets, slots, store, targets
from moxi_launcher.api import LaunchRequest

TESTS = Path(__file__).resolve().parent
SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"


@pytest.fixture(autouse=True)
def no_turns(monkeypatch):
    fake_turns.hide(monkeypatch)


class DaemonError(Exception):
    """Stands in for comms' DaemonError."""


#: The harnesses comms could list in `ENDS_ON_BIND_TIMEOUT`: both its wrappers, or
#: Claude's alone.
BOTH = frozenset({"claude", "codex"})
CLAUDE_ONLY = frozenset({"claude"})
LISTS = pytest.mark.parametrize("ends", [BOTH, CLAUDE_ONLY], ids=["both", "claude-only"])


def comms(*answers, ends=None, bind_wait=None):
    """A comms whose `identity_state` gives `answers` in turn, the last repeated (a state
    name, a state, or an error it raises), and the asks it was given. `ends` and
    `bind_wait` are its `ENDS_ON_BIND_TIMEOUT` and `BIND_WAIT`; left None, it is a comms
    older than both."""
    asked = []

    def identity_state(name, scope=None):
        asked.append((name, scope))
        answer = answers[min(len(asked), len(answers)) - 1]
        if isinstance(answer, BaseException):
            raise answer
        return state(answer) if isinstance(answer, str) else answer

    api = SimpleNamespace(identity_state=identity_state, DaemonError=DaemonError,
                          asked=asked)
    if ends is not None:
        api.ENDS_ON_BIND_TIMEOUT = ends
    if bind_wait is not None:
        api.BIND_WAIT = bind_wait
    return api


def ticking():
    """A clock that reads 0, 1, 2 and on, one tick a read."""
    ticks = iter(range(1000))
    return lambda: next(ticks)


def state(name, **fields):
    return SimpleNamespace(**{"qualified": "coder@moxi", "state": name, "holder": None,
                              "module": None, "reason": None, **fields})


class Holder:
    def __init__(self, session_id):
        self.adapter, self.session_id = "claude", session_id

    def __str__(self):
        return f"claude session {self.session_id}"


def ended_pid() -> int:
    """The pid of a process that has ended."""
    child = subprocess.Popen([sys.executable, "-c", "pass"])
    child.wait()
    return child.pid


def launch_row(conn, *, rid="r1", identity="coder", scope="moxi", pid=None,
               harness="claude", session_id=SID, brief=None, target="terminal"):
    store.insert(conn, request_id=rid, by="ann", harness=harness, target=target,
                 cwd="/work", values={}, argv=["moxi", "comms", harness], env={},
                 posture="", identity=identity, scope=scope, brief=brief,
                 session_id=session_id if harness == "claude" else None)
    pid = os.getpid() if pid is None else pid
    me = proc.identity(pid)
    store.set_state(conn, rid, "started", pid=pid,
                    pid_started=me.started if me is not None else 1.0)


def row(conn, rid="r1"):
    return store.get(conn, rid)


@pytest.fixture
def conn():
    conn = store.connect()
    yield conn
    conn.close()


def settle(conn, fake_comms, monkeypatch, **kw):
    monkeypatch.setattr(targets, "_comms", lambda: fake_comms)
    kw.setdefault("sleep", lambda s: None)
    return targets.settle_bind(conn, "r1", **kw)


# -- the wait ------------------------------------------------------------------------------


def test_a_name_comms_says_is_held_by_this_session_is_bound(conn, monkeypatch):
    launch_row(conn)
    got = settle(conn, comms("free", state("held", holder=Holder(SID))), monkeypatch)
    assert got is None and row(conn).state == "started"


def test_a_name_held_before_its_holder_reports_an_id_is_bound(conn, monkeypatch):
    launch_row(conn)
    assert settle(conn, comms(state("held", holder=Holder(None))), monkeypatch) is None


@LISTS
def test_a_name_held_by_another_session_is_not_this_launch_bind(conn, monkeypatch, ends):
    launch_row(conn)
    slept = []
    fake_comms = comms(state("held", holder=Holder("someone-else")), ends=ends,
                       bind_wait=15.0)
    got = settle(conn, fake_comms, monkeypatch, wait_s=3, clock=ticking(),
                 sleep=slept.append)
    # Another session's hold is no bind, so the wait runs to its bound, asking at each
    # tick: the deadline is tick 3 and the clock is read at ticks 1, 2 and 3.
    assert len(fake_comms.asked) == 3 and slept == [targets.BIND_POLL_S] * 2
    # It runs out with Claude's wrapper alive, which never starts Claude without the name.
    assert (got.state, got.reason, got.exit_code) == ("failed", targets.COMMS_FAILED,
                                                      exits.ERROR)
    assert row(conn).reason == targets.COMMS_FAILED
    assert "held by claude session someone-else" in got.line


def acp_row(conn, *, session_id=None):
    """A launch on the `acp` target, alive as this process; `session_id` is the session a
    resume of it resumes (a new launch's row has none until its session is ready)."""
    store.insert(conn, request_id="r1", by="ann", harness="antigravity", target="acp",
                 cwd="/work", values={}, argv=["moxi", "comms", "acp"], env={},
                 posture="", identity="coder", scope="moxi", session_id=session_id)
    me = proc.identity(os.getpid())
    store.set_state(conn, "r1", "started", pid=me.pid, pid_started=me.started)


class HostTurns:
    """turns as the bind wait reads it: `find` names a session once it has been asked
    `after` times, never when `after` is None."""

    def __init__(self, after=None):
        self.after, self.looked = after, []

    def find(self, **where):
        self.looked.append(where)
        if self.after is None or len(self.looked) <= self.after:
            return None
        return SimpleNamespace(session_id="ses-1")


def test_an_acp_hold_with_no_ids_is_this_launchs_once_turns_finds_its_host(
        conn, monkeypatch):
    acp_row(conn)
    turns = HostTurns(after=2)
    monkeypatch.setattr(first, "turns_api", lambda **_kw: turns)
    fake_comms = comms(state("held", holder=Holder(None)), ends=CLAUDE_ONLY,
                       bind_wait=15.0)
    got = settle(conn, fake_comms, monkeypatch, wait_s=10, clock=ticking())
    assert got is None and row(conn).state == "started"
    # Held at every ask; the third look finds the host, by the launch's own process.
    assert len(fake_comms.asked) == 3
    assert turns.looked == [first.host_where(os.getpid())] * 3


def test_an_acp_hold_no_host_of_this_launch_shows_is_another_sessions(conn, monkeypatch):
    acp_row(conn)
    monkeypatch.setattr(first, "turns_api", lambda **_kw: HostTurns())
    fake_comms = comms(state("held", holder=Holder(None)), ends=CLAUDE_ONLY,
                       bind_wait=15.0)
    got = settle(conn, fake_comms, monkeypatch, wait_s=3, clock=ticking())
    # comms' ACP wrapper never runs its host without the name: alive past the wait, with
    # the name another session's, it is no bind.
    assert (got.state, got.reason, got.exit_code) == ("failed", targets.COMMS_FAILED,
                                                      exits.ERROR)


def test_a_resumed_acp_launch_is_bound_by_its_own_sessions_hold(conn, monkeypatch):
    """A resume's row and its holder both name the session it resumes, from the bind on:
    the hold is told by id, with no look for the host."""
    acp_row(conn, session_id=SID)
    turns = HostTurns(after=0)
    monkeypatch.setattr(first, "turns_api", lambda **_kw: turns)
    got = settle(conn, comms(state("held", holder=Holder(SID))), monkeypatch)
    assert got is None and turns.looked == []


def test_a_resumed_acp_launch_is_not_bound_by_another_sessions_hold(conn, monkeypatch):
    acp_row(conn, session_id=SID)
    monkeypatch.setattr(first, "turns_api", lambda **_kw: HostTurns(after=0))
    got = settle(conn, comms(state("held", holder=Holder("someone-else")),
                             ends=CLAUDE_ONLY, bind_wait=15.0),
                 monkeypatch, wait_s=3, clock=ticking())
    assert (got.state, got.reason) == ("failed", targets.COMMS_FAILED)


def test_a_ready_session_ends_the_wait(conn, monkeypatch):
    launch_row(conn)
    store.set_state(conn, "r1", "ready")
    fake_comms = comms("free")
    assert settle(conn, fake_comms, monkeypatch) is None


def test_a_launch_without_an_identity_does_not_wait(conn, monkeypatch):
    launch_row(conn, identity=None, scope=None)
    fake_comms = comms("free")
    assert settle(conn, fake_comms, monkeypatch) is None and fake_comms.asked == []


# -- how long, and what a wait that runs out means ------------------------------------------


def test_the_bind_wait_is_comms_wait_and_a_margin():
    assert targets.bind_wait(comms(bind_wait=15.0)) == 15.0 + targets.BIND_MARGIN_S == 20.0
    assert targets.bind_wait(comms(bind_wait=12)) == 17.0


@pytest.mark.parametrize("api", [comms(), None, comms(bind_wait="soon", ends="claude")],
                         ids=["older-comms", "no-comms", "unreadable"])
def test_a_comms_that_does_not_say_gives_the_old_wait_and_no_list(api):
    assert targets.bind_wait(api) == targets.BIND_WAIT_S == 15.0
    assert targets.ends_on_bind_timeout(api) == frozenset()


def test_the_list_is_read_from_comms():
    assert targets.ends_on_bind_timeout(comms(ends=BOTH)) == BOTH
    assert targets.ends_on_bind_timeout(comms(ends=["claude"])) == CLAUDE_ONLY


@LISTS
def test_a_claude_wrapper_alive_past_the_wait_ends_the_launch(conn, monkeypatch, ends):
    launch_row(conn)
    fake_comms = comms("free", ends=ends, bind_wait=15.0)
    got = settle(conn, fake_comms, monkeypatch, clock=ticking())
    # The wait is comms' 15 s and the margin: the deadline is tick 20, the last ask there.
    assert len(fake_comms.asked) == 20
    assert (got.state, got.reason, got.exit_code) == ("failed", targets.COMMS_FAILED,
                                                      exits.ERROR)
    assert "comms' wrapper neither bound coder@moxi nor ended in 20 s" in got.line
    assert "identity coder@moxi is free" in got.line
    assert row(conn).state == "failed"
    [event] = [e for e in store.events(conn, "r1") if e.kind == "start-failed"]
    assert event.detail["reason"] == targets.COMMS_FAILED


@LISTS
def test_a_bind_at_the_last_ask_is_a_late_bind(conn, monkeypatch, ends):
    launch_row(conn)
    fake_comms = comms("free", "free", state("held", holder=Holder(SID)), ends=ends,
                       bind_wait=15.0)
    got = settle(conn, fake_comms, monkeypatch, wait_s=3, clock=ticking())
    assert len(fake_comms.asked) == 3
    assert got is None and row(conn).state == "started"


@LISTS
def test_a_last_ask_comms_does_not_answer_leaves_the_row_started(conn, monkeypatch, ends):
    # Without comms' answer a wrapper that bound and started Claude can't be told from a
    # stuck one.
    launch_row(conn)
    fake_comms = comms("free", "free", DaemonError("no answer"), ends=ends,
                       bind_wait=15.0)
    got = settle(conn, fake_comms, monkeypatch, wait_s=3, clock=ticking())
    assert len(fake_comms.asked) == 3
    assert got is None and row(conn).state == "started"


@LISTS
def test_a_codex_wrapper_alive_past_the_wait_ends_only_if_listed(conn, monkeypatch, ends):
    launch_row(conn, harness="codex")
    got = settle(conn, comms("free", ends=ends, bind_wait=15.0), monkeypatch,
                 clock=ticking())
    if "codex" in ends:
        assert (got.reason, got.exit_code) == (targets.COMMS_FAILED, exits.ERROR)
        assert "neither bound coder@moxi nor ended in 20 s" in got.line
    else:
        # Not listed: the wrapper started Codex after its own wait, the name unbound.
        assert got is None and row(conn).state == "started"


def test_an_older_comms_leaves_a_live_wrapper_started(conn, monkeypatch):
    launch_row(conn)
    fake_comms = comms("free")
    got = settle(conn, fake_comms, monkeypatch, clock=ticking())
    # The wait is the launcher's own 15 s, and nothing is listed.
    assert len(fake_comms.asked) == 15
    assert got is None and row(conn).state == "started"


# -- an end before the bind ----------------------------------------------------------------


@pytest.mark.parametrize("answer, reason, code, said", [
    (state("offline", reason="no daemon socket"), targets.COMMS_OFFLINE, exits.TEMPFAIL,
     "the comms daemon can't be asked: no daemon socket"),
    (state("held", holder=Holder("other")), targets.IDENTITY_TAKEN, exits.REFUSED,
     "identity coder@moxi is held by claude session other"),
    (state("reserved", module="launcher"), targets.IDENTITY_TAKEN, exits.REFUSED,
     "identity coder@moxi is reserved for launcher"),
    (state("reserved", registered=True), targets.IDENTITY_TAKEN, exits.REFUSED,
     "identity coder@moxi is a send-only name a program registered"),
    (state("free"), targets.COMMS_FAILED, exits.ERROR, None),
    (DaemonError("garbled"), targets.COMMS_FAILED, exits.ERROR,
     "comms could not say why: garbled")])
def test_an_end_in_the_terminal_takes_its_cause_from_comms(conn, monkeypatch, answer,
                                                           reason, code, said):
    launch_row(conn, pid=ended_pid())
    got = settle(conn, comms(answer), monkeypatch)
    assert got.state == "failed" and got.reason == reason and got.exit_code == code
    now = row(conn)
    assert now.state == "failed" and now.reason == reason
    assert "claude did not start" in got.line
    assert "comms' own words are in the terminal it ran in" in got.line
    if said:
        assert said in got.line
    [event] = [e for e in store.events(conn, "r1") if e.kind == "start-failed"]
    assert event.detail["reason"] == reason


@pytest.mark.parametrize("status, reason, code", [
    (75, targets.COMMS_OFFLINE, exits.TEMPFAIL), (3, targets.IDENTITY_TAKEN, exits.REFUSED),
    (1, targets.COMMS_FAILED, exits.ERROR), (2, targets.COMMS_FAILED, exits.ERROR)])
def test_an_end_with_an_exit_status_takes_its_cause_from_the_status(conn, monkeypatch,
                                                                    status, reason, code):
    launch_row(conn, pid=ended_pid())
    got = settle(conn, comms("free"), monkeypatch, status=lambda: status,
                 where="on slot 4's pane")
    assert (got.reason, got.exit_code) == (reason, code)
    assert f"(exit {status})" in got.line and "on slot 4's pane" in got.line
    assert targets.failed_exit(reason) == code


@LISTS
@pytest.mark.parametrize("harness", ["claude", "codex"])
def test_a_75_while_comms_answers_is_no_answer_from_a_listed_wrapper(conn, monkeypatch,
                                                                     ends, harness):
    launch_row(conn, pid=ended_pid(), harness=harness)
    got = settle(conn, comms("free", ends=ends, bind_wait=15.0), monkeypatch,
                 status=lambda: 75, where="on slot 4's pane")
    assert got.exit_code == exits.TEMPFAIL
    if harness in ends:
        assert got.reason == targets.COMMS_NO_ANSWER
        assert (f"the comms daemon did not answer the bind for coder@moxi in time, and "
                f"{harness} did not start (exit 75); try again") in got.line
    else:
        # A wrapper that isn't listed exits 75 only when its adapter found no daemon.
        assert got.reason == targets.COMMS_OFFLINE
    assert "on slot 4's pane" in got.line and row(conn).reason == got.reason


@LISTS
@pytest.mark.parametrize("harness", ["claude", "codex"])
def test_a_75_while_comms_says_offline_is_offline(conn, monkeypatch, ends, harness):
    launch_row(conn, pid=ended_pid(), harness=harness)
    got = settle(conn, comms(state("offline"), ends=ends, bind_wait=15.0), monkeypatch,
                 status=lambda: 75)
    assert (got.reason, got.exit_code) == (targets.COMMS_OFFLINE, exits.TEMPFAIL)
    assert "the comms daemon is not running" in got.line


def test_no_answer_is_a_try_again():
    assert targets.COMMS_NO_ANSWER == "comms-no-answer"
    assert targets.COMMS_NO_ANSWER in targets.TRY_AGAIN_REASONS
    assert targets.failed_exit(targets.COMMS_NO_ANSWER) == exits.TEMPFAIL
    assert exits.TEMPFAIL not in targets.WRAPPER_EXITS


def test_a_codex_launch_names_codex(conn, monkeypatch):
    launch_row(conn, pid=ended_pid(), harness="codex")
    got = settle(conn, comms(state("offline")), monkeypatch)
    assert "codex did not start" in got.line and got.reason == targets.COMMS_OFFLINE


# -- the deliverer, for a launch in this terminal --------------------------------------------


def test_the_deliverer_records_the_wrapper_end_and_sends_nothing(conn, monkeypatch):
    launch_row(conn, pid=ended_pid(), brief="go")
    monkeypatch.setattr(targets, "_comms", lambda: comms(state("offline")))
    monkeypatch.setattr(first, "send", lambda *a, **k: pytest.fail("sent"))
    out = []
    code = first.deliver("r1", pid=row(conn).pid,
                         out=SimpleNamespace(write=out.append, flush=lambda: None))
    assert code == exits.TEMPFAIL and row(conn).reason == targets.COMMS_OFFLINE
    assert "the comms daemon is not running" in "".join(out)


def test_the_deliverer_goes_on_to_the_first_turn_once_bound(conn, monkeypatch):
    launch_row(conn, brief="go")
    monkeypatch.setattr(targets, "_comms",
                        lambda: comms(state("held", holder=Holder(SID))))
    sent = []
    monkeypatch.setattr(first, "send", lambda conn, rid, **k: sent.append(rid) or
                        first.Outcome(rid, "sent", "first-sent"))
    out = SimpleNamespace(write=lambda text: None, flush=lambda: None)
    assert first.deliver("r1", pid=os.getpid(), out=out) == exits.OK and sent == ["r1"]


@LISTS
def test_the_deliverer_records_a_wrapper_end_comms_cannot_explain(conn, monkeypatch, ends):
    # No exit status here: a wrapper that ended while comms answers `free` is a failure
    # the launcher can't name, and comms' words are in the terminal.
    launch_row(conn, pid=ended_pid(), brief="go")
    monkeypatch.setattr(targets, "_comms", lambda: comms("free", ends=ends,
                                                         bind_wait=15.0))
    monkeypatch.setattr(first, "send", lambda *a, **k: pytest.fail("sent"))
    out = []
    code = first.deliver("r1", pid=row(conn).pid,
                         out=SimpleNamespace(write=out.append, flush=lambda: None))
    assert code == exits.ERROR and row(conn).reason == targets.COMMS_FAILED
    assert "comms' own words are in the terminal it ran in" in "".join(out)


@pytest.mark.parametrize("ready_s", [60, 8])
def test_the_deliverer_waits_the_whole_bind_then_the_whole_ready_wait(conn, monkeypatch,
                                                                      ready_s):
    """A short `ready.wait_s` doesn't cut the bind wait, and the ready wait counts from
    the bind."""
    launch_row(conn, brief="go")
    seen = {}

    def settle_bind(conn, rid, **kw):
        seen["bind"] = kw
        return None

    monkeypatch.setattr(first, "_waits", lambda r, f: (float(ready_s), 120.0))
    monkeypatch.setattr(targets, "settle_bind", settle_bind)
    monkeypatch.setattr(first, "send", lambda conn, rid, **k: seen.update(k) or
                        first.Outcome(rid, "sent", "first-sent"))
    out = SimpleNamespace(write=lambda text: None, flush=lambda: None)
    assert first.deliver("r1", pid=os.getpid(), out=out) == exits.OK
    # No wait given: `settle_bind` waits comms' bind wait and its margin.
    assert "wait_s" not in seen["bind"]
    assert (seen["ready_wait_s"], seen["first_wait_s"]) == (float(ready_s), 120.0)


@pytest.mark.skipif(sys.platform == "win32",
                    reason="Windows: comms' wrapper forks its adapter, so no wrapped launch "
                           "runs there and the terminal starts no deliverer for one")
def test_a_terminal_launch_with_an_identity_starts_the_deliverer(tmp_path, monkeypatch):
    # No first turn owed, but the deliverer watches the bind.
    if not modules.available("comms"):
        pytest.skip("comms is not installed")
    started = []
    monkeypatch.setattr(api, "_comms_api", lambda: comms("free"))
    monkeypatch.setattr(first, "start_deliverer",
                        lambda rid, pid=None, env=None: started.append((rid, pid)) or 1)
    monkeypatch.setattr(targets, "_execve", lambda *a: None)
    composition = api.preview(LaunchRequest(typed={"identity": "coder"},
                                            cwd=str(tmp_path), request_id="r1",
                                            session_id=SID, actor="ann"))
    assert composition.argv[1:3] == ("comms", "claude") and composition.first is None
    monkeypatch.setattr(targets, "find", lambda command, env: command)
    api.launch(LaunchRequest(typed={"identity": "coder"}, cwd=str(tmp_path),
                             request_id="r1", session_id=SID, actor="ann"))
    assert started == [("r1", os.getpid())]


def headless_launch(tmp_path, monkeypatch, *, identity="coder", started=None,
                    exit_rule=()):
    """Launch Codex headless through `api.launch`, with comms' wrapper taking its headless
    flags, turns' host stood in for, and the spawn and the deliverer's start caught."""
    if not modules.available("comms"):
        pytest.skip("comms is not installed")
    spawned = []
    monkeypatch.setattr(api, "_comms_api", lambda: comms("free"))
    monkeypatch.setattr(presets, "comms_api", lambda: SimpleNamespace(
        HEADLESS=frozenset({"codex"}),
        parse_exit=lambda values, *, harness: SimpleNamespace(cold_gap=False)))
    links = slots.links
    monkeypatch.setattr(slots, "links", lambda name: name == "turns" or links(name))
    monkeypatch.setattr(presets, "codex_host", lambda: "/env/bin/moxi-turns-codex-host")
    monkeypatch.setattr(targets, "find", lambda command, env: command)
    monkeypatch.setattr(targets, "_spawn", lambda argv, **kw: spawned.append(argv) or 4242)
    monkeypatch.setattr(first, "start_deliverer", started or (
        lambda rid, pid=None, env=None: pytest.fail("no deliverer is owed")))
    got = api.launch(LaunchRequest(
        typed={"harness": "codex", "target": "headless", "identity": identity,
               "scope": "moxi" if identity else "", "brief": "go",
               "headless_exit": list(exit_rule)},
        cwd=str(tmp_path), request_id="r1", actor="ann"))
    return got, spawned


def test_a_headless_launch_with_an_identity_starts_the_deliverer_on_the_wrapper(
        tmp_path, monkeypatch, conn):
    started = []
    got, spawned = headless_launch(
        tmp_path, monkeypatch, exit_rule=["idle=90m"],
        started=lambda rid, pid=None, env=None: started.append((rid, pid)) or 1)
    # Detached and returned at once; the deliverer watches the wrapper's bind.
    assert (got.state, got.exit_code) == ("started", exits.OK)
    assert started == [("r1", 4242)]
    (argv,) = spawned
    assert argv[1:5] == ["comms", "codex", "--name", "coder"]
    assert argv[argv.index("--headless"):argv.index("--brief")] == [
        "--headless", "--exit", "idle=90m"]
    # The brief rides --brief, so the deliverer, once the bind settles, sends nothing.
    assert row(conn).state == "started"
    outcome = first.send(conn, "r1", turns=SimpleNamespace())
    assert outcome.outcome == "not-owed" and row(conn).state == "started"


def test_a_headless_launch_without_an_identity_runs_the_host_and_its_deliverer(
        tmp_path, monkeypatch):
    # The host takes no brief on its argv: the deliverer sends the first turn, and ends
    # the host once that turn ends. The host needs Unix sockets, which Windows' Python
    # lacks; this row reads the launch where it has them.
    monkeypatch.setattr(presets, "unix_sockets", lambda: True)
    started = []
    got, spawned = headless_launch(
        tmp_path, monkeypatch, identity="",
        started=lambda rid, pid=None, env=None: started.append((rid, pid)) or 1)
    assert got.state == "started" and started == [("r1", 4242)]
    assert spawned[0][0].endswith("moxi-turns-codex-host")
    assert spawned[0][-1] == "--no-window"



def test_a_headless_launch_whose_deliverer_cannot_start_ends_the_wrapper(
        tmp_path, monkeypatch, conn):
    """Nothing would watch the bind: the wrapper gets SIGTERM, which ends its session,
    so nothing runs under the name while the row says failed."""
    def broken(rid, pid=None, env=None):
        raise OSError("no room")

    ended = []
    monkeypatch.setattr(targets, "_end_process", ended.append)
    got, spawned = headless_launch(tmp_path, monkeypatch, started=broken)
    assert (got.state, got.reason) == ("failed", targets.NO_DELIVERER)
    assert got.pid == 4242 and row(conn).reason == targets.NO_DELIVERER
    assert ended == [4242]
    assert got.line == ("launch r1 failed: the deliverer that watches its comms bind "
                        "could not be started (no room), so the headless session was "
                        "ended (SIGTERM to pid 4242)")


def test_ending_the_wrapper_sends_sigterm_and_leaves_a_process_already_gone(
        monkeypatch):
    import signal
    import subprocess
    import sys

    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        targets._end_process(child.pid)
        # Windows ends it outright, with SIGTERM's number as its exit code.
        assert child.wait(PROC_WAIT_S) == (signal.SIGTERM if sys.platform == "win32"
                                           else -signal.SIGTERM)
    finally:
        if child.poll() is None:
            child.kill()
            child.wait()

    def gone(pid, signum):
        raise ProcessLookupError(pid)

    monkeypatch.setattr(targets.os, "kill", gone)
    targets._end_process(4242)


@LISTS
def test_a_headless_wrapper_that_lost_the_name_ends_the_row_identity_taken(
        conn, monkeypatch, ends):
    # The deliverer's bind settle for a headless launch is the terminal's: the wrapper
    # ended (refused, exit 3) and comms says another session holds the name.
    launch_row(conn, harness="codex", pid=ended_pid(), target="headless")
    got = settle(conn, comms(state("held", holder=Holder("other")), ends=ends),
                 monkeypatch)
    assert (got.state, got.reason) == ("failed", targets.IDENTITY_TAKEN)
    assert "comms' own words are in its run log" in got.line


# -- the slot target -----------------------------------------------------------------------


@pytest.fixture
def rig(tmp_path, monkeypatch):
    slots_dir = tmp_path / "fake-slots"
    slots_dir.mkdir()
    monkeypatch.setenv(slots.SLOTS_ENV, "launcher_fake_slots")
    monkeypatch.setenv(fake.DIR, str(slots_dir))
    monkeypatch.syspath_prepend(str(TESTS))
    fake.reset()
    script = slots_dir / "script.json"
    return SimpleNamespace(plan=lambda **keys: script.write_text(json.dumps(keys)))


def slot_launch(tmp_path, monkeypatch, ask, harness="claude"):
    if not modules.available("comms"):
        pytest.skip("comms is not installed")
    monkeypatch.setattr(api, "_comms_api", lambda: comms("free"))
    monkeypatch.setattr(targets, "_comms", lambda: ask)
    monkeypatch.setattr(targets, "find", lambda command, env: command)
    if harness == "codex":
        # turns is hidden from this file; the Codex host is stood in for, as it would be
        # found with turns installed.
        links = slots.links
        monkeypatch.setattr(slots, "links", lambda name: name == "turns" or links(name))
        monkeypatch.setattr(presets, "codex_host", lambda: "/env/bin/moxi-turns-codex-host")
    return api.launch(LaunchRequest(typed={"identity": "coder", "scope": "moxi",
                                           "target": "slot", "harness": harness},
                                    cwd=str(tmp_path), request_id="r1", session_id=SID,
                                    actor="ann"))


@pytest.mark.slot_target
def test_a_slot_whose_wrapper_refused_the_name_fails_identity_taken(tmp_path, monkeypatch,
                                                                    rig):
    rig.plan(placed=4, pane_pid=ended_pid(), exec="started", dead_status=3)
    got = slot_launch(tmp_path, monkeypatch,
                      comms(state("held", holder=Holder("other"))))
    assert (got.state, got.reason, got.exit_code) == ("failed", targets.IDENTITY_TAKEN,
                                                      exits.REFUSED)
    assert "comms refused coder@moxi" in got.line and "(exit 3)" in got.line
    assert "held by claude session other" in got.line
    assert "on slot 4's pane" in got.line and got.slot == "4"


@pytest.mark.slot_target
def test_a_slot_whose_wrapper_found_no_daemon_fails_comms_offline(tmp_path, monkeypatch,
                                                                  rig):
    rig.plan(placed=4, pane_pid=ended_pid(), exec="started", dead_status=75)
    got = slot_launch(tmp_path, monkeypatch, comms(state("offline")))
    assert (got.reason, got.exit_code) == (targets.COMMS_OFFLINE, exits.TEMPFAIL)


@pytest.mark.slot_target
@LISTS
def test_a_slot_whose_codex_wrapper_had_no_answer_fails_with_its_cause(tmp_path,
                                                                       monkeypatch, rig,
                                                                       ends):
    rig.plan(placed=4, pane_pid=ended_pid(), exec="started", dead_status=75)
    got = slot_launch(tmp_path, monkeypatch, comms("free", ends=ends, bind_wait=15.0),
                      harness="codex")
    want = targets.COMMS_NO_ANSWER if "codex" in ends else targets.COMMS_OFFLINE
    assert (got.reason, got.exit_code) == (want, exits.TEMPFAIL)
    assert "codex did not start (exit 75)" in got.line and got.slot == "4"


@pytest.mark.slot_target
def test_a_slot_whose_wrapper_bound_the_name_is_started(tmp_path, monkeypatch, rig):
    rig.plan(placed=4, pane_pid=os.getpid(), exec="started")
    got = slot_launch(tmp_path, monkeypatch, comms(state("held", holder=Holder(SID))))
    assert got.state == "started" and got.reason == targets.READY_UNKNOWN


# -- a named Grok or Muse launch behind comms' terminal wrapper ----------------------------


def terminal_wrapper_comms(*answers, **kw):
    """`comms(*answers, **kw)` that offers its terminal wrapper (`TERMINAL_WRAPPER`)."""
    api_ = comms(*answers, **kw)
    api_.TERMINAL_WRAPPER = True
    return api_


def named_terminal_launch(tmp_path, monkeypatch, harness, target, ask):
    """Launch a named `harness` (Grok or Muse) on `target` through `api.launch`, behind
    comms' terminal wrapper, with `ask` as the comms the bind is judged by, and the tool's
    version, turns' terminal host and the system stood in for."""
    from moxi_launcher import named_terminal

    if not modules.available("comms"):
        pytest.skip("comms is not installed")
    monkeypatch.setattr(api, "_comms_api", lambda: comms("free"))
    monkeypatch.setattr(presets, "comms_api", lambda: ask)
    monkeypatch.setattr(targets, "_comms", lambda: ask)
    monkeypatch.setattr(targets, "find", lambda command, env: command)
    monkeypatch.setattr(named_terminal, "run_version", lambda argv, env: (0, "9.9.9"))
    monkeypatch.setattr(named_terminal, "turns_reason", lambda: None)
    monkeypatch.setattr(named_terminal.sys, "platform", "linux")
    return api.launch(LaunchRequest(typed={"identity": "coder", "scope": "moxi",
                                           "target": target, "harness": harness},
                                    cwd=str(tmp_path), request_id="r1", actor="ann"))


@pytest.mark.skipif(sys.platform == "win32",
                    reason="Windows: comms' wrapper forks its adapter, so no wrapped launch "
                           "runs there and the terminal starts no deliverer for one")
@pytest.mark.parametrize("harness", ["grok", "muse"])
def test_a_named_grok_or_muse_terminal_launch_watches_the_wrappers_bind(
        tmp_path, monkeypatch, conn, harness):
    # The terminal execs into the wrapper and starts the deliverer on its pid, which
    # settles the bind: here the wrapper ended while comms' daemon is down.
    execs, settled = [], []
    monkeypatch.setattr(targets, "_execve", lambda command, argv, env: execs.append(argv))
    gone = ended_pid()
    out = SimpleNamespace(write=lambda text: None, flush=lambda: None)
    monkeypatch.setattr(first, "send", lambda *a, **k: pytest.fail("sent"))
    monkeypatch.setattr(first, "start_deliverer", lambda rid, pid=None, env=None: (
        settled.append((rid, pid, first.deliver(rid, pid=gone, out=out))) or 1))
    got = named_terminal_launch(tmp_path, monkeypatch, harness, "terminal",
                                terminal_wrapper_comms(state("offline")))
    assert got.state == "started" and execs and tuple(execs[0][1:3]) == (
        "comms", "terminal")
    assert settled == [("r1", os.getpid(), exits.TEMPFAIL)]
    assert row(conn).reason == targets.COMMS_OFFLINE


@pytest.mark.slot_target
@pytest.mark.parametrize("harness", ["grok", "muse"])
def test_a_named_grok_or_muse_slot_whose_wrapper_had_no_answer_fails_no_answer(
        tmp_path, monkeypatch, rig, harness):
    # comms doesn't list the tool, but its terminal wrapper always ends on an unanswered
    # bind, so a 75 while comms answers is no answer, not an offline daemon.
    rig.plan(placed=4, pane_pid=ended_pid(), exec="started", dead_status=75)
    got = named_terminal_launch(
        tmp_path, monkeypatch, harness, "slot",
        terminal_wrapper_comms("free", ends=frozenset({"codex"}), bind_wait=15.0))
    assert (got.reason, got.exit_code) == (targets.COMMS_NO_ANSWER, exits.TEMPFAIL)
    assert f"{harness} did not start (exit 75)" in got.line and got.slot == "4"


@pytest.mark.slot_target
@pytest.mark.parametrize("harness", ["grok", "muse"])
def test_a_named_grok_or_muse_slot_whose_wrapper_refused_the_name_fails_identity_taken(
        tmp_path, monkeypatch, rig, harness):
    rig.plan(placed=4, pane_pid=ended_pid(), exec="started", dead_status=3)
    got = named_terminal_launch(
        tmp_path, monkeypatch, harness, "slot",
        terminal_wrapper_comms(state("held", holder=Holder("other"))))
    assert (got.state, got.reason) == ("failed", targets.IDENTITY_TAKEN)
    assert "on slot 4's pane" in got.line


# -- the composed line against comms' wrapper as built --------------------------------------


def test_comms_codex_wrapper_takes_the_composed_line(tmp_path):
    # Every row a Codex launch with an identity can set, composed and handed to the real
    # `moxi comms codex --dry-run`, which checks the line with its own parser and turns'
    # and starts nothing. turns is hidden from the launcher here, not from the wrapper.
    if not all(importlib.util.find_spec(name) for name in ("moxi_comms", "moxi_turns")):
        pytest.skip("comms and turns are not both installed")
    from moxi import paths

    from moxi_launcher.compose import Context, codex

    try:
        moxi = str(paths.script("moxi"))
    except FileNotFoundError:
        pytest.skip("this environment has no moxi script")
    work = tmp_path / "my.work"
    work.mkdir()
    values = {"harness": "codex", "cwd": str(work), "identity": "coder", "scope": "moxi",
              "director": ["lead"], "model": "gpt-5", "sandbox": "workspace-write",
              "add_dir": [str(tmp_path)], "trust_cwd": True,
              "config": ['model_reasoning_effort="low"']}
    got = codex.compose(values, Context(request_id="r1", actor="ann", moxi=moxi,
                                        modules=frozenset({"turns", "comms"}),
                                        host="/env/bin/moxi-turns-codex-host",
                                        comms_codex=True, brief="b"))
    assert got.argv[1:3] == ("comms", "codex") and "--cwd" not in got.argv
    run = subprocess.run([*got.argv, "--dry-run"], cwd=work, capture_output=True,
                         text=True, timeout=60)
    assert run.returncode == 0, run.stderr
    assert f"--cwd {work}" in run.stdout and "--model gpt-5" in run.stdout
    assert f'projects.{catalog.toml_literal(str(work))}.trust_level="trusted"' in run.stdout


def test_comms_codex_wrapper_takes_the_composed_resume_line(tmp_path):
    # A resume of a Codex launch with an identity, handed to the real wrapper's
    # `--dry-run`: it takes `--resume` after its own flags and says it resumes the thread.
    if not all(importlib.util.find_spec(name) for name in ("moxi_comms", "moxi_turns")):
        pytest.skip("comms and turns are not both installed")
    from moxi import paths

    from moxi_launcher.compose import Context, codex

    try:
        moxi = str(paths.script("moxi"))
    except FileNotFoundError:
        pytest.skip("this environment has no moxi script")
    thread = "7c6d5e4f-3a2b-4c1d-9e8f-0a1b2c3d4e5f"
    values = {"harness": "codex", "cwd": str(tmp_path), "identity": "coder",
              "scope": "moxi", "model": "gpt-5"}
    got = codex.compose(values, Context(request_id="r1", session_id=thread, actor="ann",
                                        moxi=moxi, modules=frozenset({"turns", "comms"}),
                                        host="/env/bin/moxi-turns-codex-host",
                                        comms_codex=True, comms_codex_resume=True,
                                        resume=True))
    assert got.argv[-2:] == ("--resume", thread)
    run = subprocess.run([*got.argv, "--dry-run"], cwd=tmp_path, capture_output=True,
                         text=True, timeout=60)
    assert run.returncode == 0, run.stderr
    assert f"resumes thread {thread}" in run.stdout and "--model gpt-5" in run.stdout
