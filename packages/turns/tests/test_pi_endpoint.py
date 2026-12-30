"""Pi's half of the endpoint, in process: `PiHarness` on the leg (lines out, HTTP in on
`mod.sock`) driven by a stand-in for Pi's extension, and the endpoint's socket driven
through the public API. The first line, the record path, the submit window tied at the
run's start, held steers, the prompt's hold kept open by id and asked or let go later,
the commands and the live facts; and Claude's prompt hold, which runs in one call. Those
skip where turns serves no Pi leg (Windows, where Node can't open the socket); the
endpoint's refusal, in process and as `moxi-turns-endpoint --harness pi`, runs on every
system."""

from __future__ import annotations

import io
import json
import os
import queue
import subprocess
import sys
import threading
import time

import pytest

from moxi_dev.testing import PROC_WAIT_S
import moxi_turns as turns
from claude_runner import FakeRunner, pipe_pair, post
from conftest import bare, end_endpoint
from moxi_turns import claude_leg as leg
from moxi_turns import client, pi_endpoint, protocol
from moxi_turns.claude_endpoint import ClaudeHarness
from moxi_turns.client import Session
from moxi_turns.endpoint import Endpoint
from moxi_turns.listeners import Listener, Registry
from moxi_turns.pi_endpoint import NAME, RELEASE_REASONS, PiHarness
from moxi_turns.results import Fired

#: Why a case that serves the leg skips where turns serves no Pi leg.
NO_LEG = "Windows: Pi's extension runs in Node, which can't open the leg's Unix socket there"
needs_leg = pytest.mark.skipif(not pi_endpoint.pi_leg_available(), reason=NO_LEG)

#: What the prompt row fires, per test; `fire` answers it with no text of its own.
FIRED: list = []
#: Every event the recording rows were asked, in order.
EVENTS: list = []


def fire(event):
    EVENTS.append(event)
    return list(FIRED)


def record(event):
    EVENTS.append(event)
    return None


@pytest.fixture(autouse=True)
def _rows():
    FIRED.clear()
    EVENTS.clear()


def recording(*events: str) -> Registry:
    return Registry((Listener("rec", frozenset(events), f"{__name__}:record"),))


def recorded(count: int = 1, timeout_s: float = 3.0) -> list:
    """The recorded events once `count` have come: a `ready` row is told, not waited on."""
    deadline = time.monotonic() + timeout_s
    while len(EVENTS) < count and time.monotonic() < deadline:
        time.sleep(0.02)
    return list(EVENTS)


def firing() -> Registry:
    return Registry((Listener("rec", frozenset({"prompt"}), f"{__name__}:fire"),))


@pytest.fixture
def pi(turns_env):
    if not pi_endpoint.pi_leg_available():
        pytest.skip(NO_LEG)
    made = []

    def make(*, registry=None, session="s-1", session_file=None, pid=None):
        r, w = pipe_pair()
        harness = PiHarness(w, pid=os.getpid() if pid is None else pid)
        ep = Endpoint(harness, registry=registry or Registry())
        ep.prepare()
        harness.serve(str(ep.dir / protocol.MOD_SOCK))
        runner = FakeRunner(r)
        runner.live_answer = {"draft": False, "box": "empty"}
        harness.first_line()
        runner.wait_first()
        if session:
            session_report(runner, session, session_file)
            ep.open()
        made.append((ep, w))
        return ep, runner

    yield make
    for ep, w in made:
        end_endpoint(ep)
        w.close()


def session_report(runner, session_id, session_file=None) -> dict:
    """The extension's `session` report, with the file Pi writes the session to."""
    kept = {} if session_file is None else {"session_file": session_file}
    return runner.report(leg.R_SESSION, session_id=session_id, mod_version="0.1.0", **kept)


def turn_start(runner, turn_id, delivery=None, prompted=None) -> dict:
    """`turn.start` at Pi's agent_start, with the open window's delivery when the run is
    the one its submit started, and whether a `prompt` ask came before it."""
    kept = {} if delivery is None else {"delivery": delivery}
    if prompted is not None:
        kept["prompted"] = prompted
    return runner.report(leg.R_TURN_START, turn_id=turn_id, **kept)


def ask_prompt(runner, text="hi", **fields) -> dict:
    return runner.post(leg.PATH_CONTEXT, {"event": "prompt", "session_id": "s-1",
                                          "text": text, "origin": "composer",
                                          "opens": True, **fields})


def _settles(out, timeout=0.3):
    try:
        out.put(out.get(timeout=timeout))
        return True
    except queue.Empty:
        return False


# -- the first line and the record path ---------------------------------------------------

def test_the_first_line_names_pi_the_leg_and_the_table(pi):
    ep, runner = pi(session=None)
    first = runner.first
    assert first["op"] == leg.LINE_HELLO and first["leg"] == leg.LEG
    assert first["harness"] == NAME == "pi"
    assert isinstance(first["guards"], list)
    assert first["mod_sock"] == str(ep.dir / protocol.MOD_SOCK)
    assert first["prompt_wait_ms"] == int(round(ep.prompt_wait_s * 1000))
    assert "stop_after_clear" not in first
    assert turns.sessions() == []                # no socket until the id comes
    session_report(runner, "s-9", "/home/you/.pi/agent/sessions/s-9.jsonl")
    ep.open()
    s = turns.find(session_id="s-9")
    assert s is not None and s.harness == "pi"
    assert s.capabilities == PiHarness.can
    assert s.info["mod_version"] == "0.1.0"


@pytest.mark.skipif(sys.platform == "win32",
                    reason="Windows: Pi is refused there first, in words of its own")
def test_where_this_python_serves_no_leg_pi_is_refused_in_its_own_words(monkeypatch,
                                                                        tmp_path):
    monkeypatch.setattr(leg, "_Server", None)
    assert not leg.serves()
    harness = PiHarness(io.BytesIO(), pid=os.getpid())
    with pytest.raises(OSError) as caught:
        harness.serve(str(tmp_path / "mod.sock"))
    assert str(caught.value) == pi_endpoint.NO_LEG_SERVER
    assert "Pi" in str(caught.value) and "Claude" not in str(caught.value)
    # Claude's own refusal keeps its words.
    with pytest.raises(OSError, match="the Claude leg's mod.sock"):
        ClaudeHarness(io.BytesIO(), pid=os.getpid()).serve(str(tmp_path / "mod.sock"))


@pytest.mark.skipif(sys.platform != "win32", reason="Windows: Node there can't open the socket")
def test_on_windows_pi_is_refused_though_the_leg_is_served(tmp_path):
    assert leg.serves()
    assert not turns.pi_leg_available()
    harness = PiHarness(io.BytesIO(), pid=os.getpid())
    with pytest.raises(OSError) as caught:
        harness.serve(str(tmp_path / "mod.sock"))
    assert str(caught.value) == pi_endpoint.NO_LEG_WINDOWS
    assert "Node" in str(caught.value) and harness.server is None
    assert not (tmp_path / "mod.sock").exists()


@pytest.mark.parametrize("server", [None, object()])
def test_the_pi_leg_is_available_where_this_python_serves_the_leg(monkeypatch, server):
    monkeypatch.setattr(leg, "_Server", server)
    assert turns.pi_leg_available is pi_endpoint.pi_leg_available
    assert leg.serves() is (server is not None)
    assert turns.pi_leg_available() is (server is not None and sys.platform != "win32")
    assert "pi_leg_available" in turns.__all__


#: `moxi-turns-endpoint --harness pi` on a Python with no Unix socket server, as Windows'.
NO_LEG_ENDPOINT = ("import socketserver, sys\n"
                   "vars(socketserver).pop('UnixStreamServer', None)\n"
                   "from moxi_turns.claude_endpoint import main\n"
                   "raise SystemExit(main(['--harness', 'pi']))\n")


def test_where_this_python_serves_no_leg_the_endpoint_starts_failed_naming_mod_sock(
        turns_env):
    done = subprocess.run([sys.executable, "-c", NO_LEG_ENDPOINT], stdin=subprocess.DEVNULL,
                          capture_output=True, encoding="utf-8", timeout=PROC_WAIT_S)
    assert done.returncode == 2, done.stderr
    first = json.loads(done.stdout.splitlines()[0])
    assert (first["op"], first["leg"]) == (leg.LINE_FAILED, leg.LEG)
    where, why = first["error"].removeprefix("cannot listen on ").rsplit(": ", 1)
    assert why == (pi_endpoint.NO_LEG_WINDOWS if sys.platform == "win32"
                   else pi_endpoint.NO_LEG_SERVER)
    assert os.path.basename(where) == protocol.MOD_SOCK
    assert where.startswith(os.environ["MOXI_TURNS_RUNTIME_DIR"])
    assert not os.path.exists(where)


def test_the_session_answer_says_neither_window_nor_guards_though_pi_has_a_table(pi):
    ep, runner = pi()
    assert isinstance(runner.first["guards"], list)
    runner.post(leg.PATH_CONTEXT, {"event": "ready", "source": "startup", "session_id": "s-1",
                                   "is_interactive": True})
    assert isinstance(runner.tables.get(timeout=2), list)
    answer = ep.session()
    assert "window" not in answer and "guards" not in answer
    s = turns.find(session_id="s-1")
    assert (s.window, s.guards) == (None, None)


def test_a_ready_with_its_session_file_carries_the_record_path(pi):
    ep, runner = pi(registry=recording("ready"))
    runner.post(leg.PATH_CONTEXT, {"event": "ready", "source": "startup", "session_id": "s-1",
                                   "session_file": "/home/you/s-1.jsonl"})
    # The guard table goes again before the ready's answer.
    assert isinstance(runner.tables.get(timeout=2), list)
    assert [(e.event, e.source, e.record_path) for e in recorded()] == [
        ("ready", "startup", "/home/you/s-1.jsonl")]


def test_the_session_reports_file_is_the_record_path_of_a_ready_naming_none(pi):
    ep, runner = pi(registry=recording("ready"), session_file="/home/you/s-1.jsonl")
    runner.post(leg.PATH_CONTEXT, {"event": "ready", "source": "resume",
                                   "session_id": "s-1"})
    assert [(e.source, e.record_path) for e in recorded()] == [
        ("resume", "/home/you/s-1.jsonl")]
    assert ep.harness.record_path == "/home/you/s-1.jsonl"


# -- the submit window ------------------------------------------------------------------

def test_a_submit_is_tied_by_the_runs_start_naming_its_delivery(pi):
    ep, runner = pi()
    s = turns.find(session_id="s-1")
    d = s.deliver("hello", only_if_idle=True, refuse_draft=True)
    assert runner.next_line() == {"op": leg.LINE_SUBMIT, "delivery": d.id, "kind": "start",
                                  "text": "hello", "refuse_draft": True}
    turn_start(runner, "T1", d.id)
    assert bare(d.wait_started(2)) == turns.Started("T1")
    runner.report(leg.R_TURN_COMPLETE, turn_id="T1", reason="answer", is_aborted=False,
                  answer="hi back")
    assert bare(d.wait_ended(2)) == turns.Ended("T1", "answer", answer="hi back")


def refuse(event):
    EVENTS.append(event)
    return "check your work" if event.event == "stop" else None


def test_a_refused_stop_keeps_the_delivery_tied_turn_and_ends_it_once(pi):
    # The extension's order on a refused stop: one turn.start, Stop asked twice for the
    # same turn (the second with stop_hook_active), one turn.complete.
    ep, runner = pi(registry=Registry((Listener("rec", frozenset({"stop", "turn"}),
                                                f"{__name__}:refuse"),)))
    s = turns.find(session_id="s-1")
    d = s.deliver("hello", only_if_idle=True, refuse_draft=True)
    runner.next_line()
    turn_start(runner, "T1", d.id)
    assert bare(d.wait_started(2)) == turns.Started("T1")
    stop = {"turn_id": "T1", "session_id": "s-1", "task_types": [], "crons": 0}
    first = runner.post(leg.PATH_STOP, {**stop, "stop_hook_active": False})
    second = runner.post(leg.PATH_STOP, {**stop, "stop_hook_active": True})
    assert (first["reason"], second["reason"]) == ("check your work", None)
    runner.report(leg.R_TURN_COMPLETE, turn_id="T1", reason="answer", is_aborted=False,
                  answer="checked")
    assert bare(d.wait_ended(2)) == turns.Ended("T1", "answer", answer="checked")
    heard = recorded(3)
    assert [(e.event, e.turn_id, e.outcome) for e in heard] == [
        ("stop", "T1", None), ("stop", "T1", None), ("turn", "T1", "answer")]


def test_the_next_submit_is_handed_only_once_the_window_closes(pi):
    ep, runner = pi()
    s = turns.find(session_id="s-1")
    first = s.deliver("one", only_if_idle=True, refuse_draft=True)
    second = s.deliver("two")
    assert runner.next_line()["delivery"] == first.id
    assert runner.no_line()                      # one window at a time
    runner.report(leg.R_SUBMIT_CLOSE, delivery=first.id, end=leg.END_DROP, reason="draft")
    assert bare(first.wait_started(2)) == turns.Refused("draft")
    line = runner.next_line()
    assert line == {"op": leg.LINE_SUBMIT, "delivery": second.id, "kind": "deliver",
                    "text": "two"}


def test_a_run_with_no_delivery_is_the_persons_and_a_busy_drop_reads_refused(pi):
    ep, runner = pi()
    s = turns.find(session_id="s-1")
    d = s.deliver("mail")
    line = runner.next_line()
    assert line["kind"] == "deliver" and "refuse_draft" not in line
    turn_start(runner, "T1")                     # the person's run, not the submit's
    with pytest.raises(TimeoutError):
        d.wait_started(0.2)
    assert s.facts().turn_open
    # Pi rejected the user message: it was streaming.
    runner.report(leg.R_SUBMIT_CLOSE, delivery=d.id, end=leg.END_DROP, reason="busy-turn")
    assert bare(d.wait_started(2)) == turns.Refused("busy-turn")


def test_a_run_naming_another_delivery_is_the_persons(pi):
    ep, runner = pi()
    s = turns.find(session_id="s-1")
    d = s.deliver("mail", only_if_idle=True)
    runner.next_line()
    turn_start(runner, "T1", "some-other-delivery")
    with pytest.raises(TimeoutError):
        d.wait_started(0.2)
    runner.report(leg.R_SUBMIT_CLOSE, delivery=d.id, end=leg.END_FAIL, reason="rejected")
    got = bare(d.wait_ended(2))
    assert isinstance(got, turns.Lost) and got.reason.startswith("untied")


def test_a_prompt_names_the_open_windows_delivery(pi):
    ep, runner = pi(registry=recording("prompt"))
    s = turns.find(session_id="s-1")
    d = s.deliver("digest", by="comms", senders=["ann"], only_if_idle=True)
    runner.next_line()
    ask_prompt(runner, "digest", origin="extension", delivery=d.id)
    ask_prompt(runner, "typed", delivery="not-the-window")
    assert [(e.text, e.delivery_by, e.delivery_senders) for e in EVENTS] == [
        ("digest", "comms", ("ann",)), ("typed", None, None)]


# -- steers and held steers -------------------------------------------------------------

def test_a_steer_is_an_append_line_done_at_its_message_end(pi):
    ep, runner = pi()
    s = turns.find(session_id="s-1")
    turn_start(runner, "T1")
    d = s.steer("the word is FIG")
    assert runner.next_line() == {"op": leg.LINE_APPEND, "delivery": d.id,
                                  "text": "the word is FIG"}
    runner.report(leg.R_APPEND_DONE, delivery=d.id)
    assert bare(d.wait_started(2)) == turns.Started("T1")
    runner.report(leg.R_TURN_COMPLETE, turn_id="T1", reason="answer", is_aborted=False,
                  answer="FIG")
    assert bare(d.wait_ended(2)) == turns.Ended("T1", "answer", answer="FIG")
    assert runner.no_line()


def test_a_held_steer_comes_back_as_a_steer_submit_with_its_text_and_settles_carried(pi):
    ep, runner = pi()
    s = turns.find(session_id="s-1")
    turn_start(runner, "T1")
    d = s.steer("late note")
    runner.next_line()
    # The run was aborted before a request carried the steer.
    runner.report(leg.R_APPEND_HELD, delivery=d.id)
    runner.report(leg.R_TURN_COMPLETE, turn_id="T1", reason="aborted", is_aborted=True,
                  answer=None)
    line = runner.next_line()
    assert line == {"op": leg.LINE_SUBMIT, "delivery": d.id, "kind": "deliver",
                    "text": "late note", "steer": True}
    # A request already carried it: the extension submits nothing.
    runner.report(leg.R_SUBMIT_CLOSE, delivery=d.id, end=leg.END_CARRIED)
    got = bare(d.wait_ended(2))
    assert isinstance(got, turns.Ended) and got.turn_id == "T1"
    assert runner.no_line()


def test_a_held_steers_submit_ties_to_the_run_it_starts(pi):
    ep, runner = pi()
    s = turns.find(session_id="s-1")
    turn_start(runner, "T1")
    d = s.steer("late note")
    runner.next_line()
    runner.report(leg.R_APPEND_HELD, delivery=d.id)
    runner.report(leg.R_TURN_COMPLETE, turn_id="T1", reason="aborted", is_aborted=True)
    line = runner.next_line()
    assert line["steer"] is True
    turn_start(runner, "T2", d.id)
    assert bare(d.wait_started(2)) == turns.Started("T2")


def test_an_append_failed_reads_refused_idle(pi):
    ep, runner = pi()
    s = turns.find(session_id="s-1")
    turn_start(runner, "T1")
    d = s.steer("x")
    runner.next_line()
    runner.report(leg.R_APPEND_FAILED, delivery=d.id, reason="no session")
    assert bare(d.wait_started(2)) == turns.Refused("idle")


# -- the prompt and its hold ------------------------------------------------------------

def test_a_prompt_event_carries_the_models_api(pi):
    ep, runner = pi(registry=recording("prompt"))
    answer = ask_prompt(runner, "hi", api="anthropic-messages")
    assert answer == {"ok": True, "context": None}
    ask_prompt(runner, "again")
    assert [e.api for e in EVENTS] == ["anthropic-messages", None]


@pytest.mark.parametrize(("source", "origin", "own"), [
    ("interactive", "composer", True),
    ("rpc", "rpc", False),
    ("extension", "extension", False),
])
def test_a_prompt_the_person_typed_is_their_own_and_a_programs_is_not(pi, source, origin, own):
    # Pi gives a prompt typed in its TUI, or passed to `pi -p`, the source `interactive`.
    ep, runner = pi(registry=recording("prompt"))
    ask_prompt(runner, "hi", origin=source)
    assert [(e.origin, e.own) for e in EVENTS] == [(origin, own)]


def test_a_run_no_prompt_asked_for_is_never_own_after_a_blocked_own_prompt(pi):
    ep, runner = pi(registry=recording("turn"))
    # The person's prompt is asked, then blocked: no run starts. A background task's
    # notice then starts a run with no prompt ask before it.
    ask_prompt(runner, "blocked", origin="interactive")
    turn_start(runner, "T1", prompted=False)
    runner.turn_complete("T1", answer="notice handled")
    # The person's next prompt opens its own run.
    ask_prompt(runner, "typed", origin="interactive")
    turn_start(runner, "T2", prompted=True)
    runner.turn_complete("T2", answer="answered")
    assert [(e.turn_id, e.own) for e in recorded(2)] == [("T1", False), ("T2", True)]


def test_a_held_prompt_answers_at_once_with_the_hold_and_a_context(pi):
    ep, runner = pi(registry=firing())
    ep.prompt_wait_s = 30.0
    FIRED.append(Fired("i1", "sub", "until-report", wait_s=10))
    started = time.monotonic()
    answer = ask_prompt(runner)
    assert time.monotonic() - started < 2
    hold = answer["hold"]
    assert hold["children"] == ["sub"] and hold["cap_s"] == 10
    assert isinstance(hold["id"], str) and hold["id"]
    assert answer["context"] == "[turns: waiting for a report from sub, up to 10 s]"
    assert ep.invocations.state("i1")["state"] == "open"


def test_a_report_between_the_answer_and_the_ask_comes_back_on_the_hold(pi):
    ep, runner = pi(registry=firing())
    ep.prompt_wait_s = 30.0
    FIRED.append(Fired("i1", "sub", "until-report", wait_s=10))
    hold = ask_prompt(runner)["hold"]
    ep.invocations.accepted("i1")
    s = Session(ep.address, ep.session(), endpoint_dir=ep.dir)
    s.steer("Found: it", report="i1")
    s.close()
    started = time.monotonic()
    assert runner.post(leg.PATH_HOLD, {"hold": hold["id"]}, timeout=10) == {
        "ok": True, "lines": ["Report from sub:\nFound: it"]}
    assert time.monotonic() - started < 2
    assert ep.invocations.state("i1") == {"state": "ended", "end": "passed"}
    # A hold already asked answers no lines.
    assert runner.post(leg.PATH_HOLD, {"hold": hold["id"]})["lines"] == []


def test_a_report_during_the_ask_ends_the_wait(pi):
    ep, runner = pi(registry=firing())
    ep.prompt_wait_s = 30.0
    FIRED.append(Fired("i1", "sub", "until-report", wait_s=10))
    hold = ask_prompt(runner)["hold"]

    def child():
        time.sleep(0.3)
        ep.invocations.accepted("i1")
        s = Session(ep.address, ep.session(), endpoint_dir=ep.dir)
        s.steer("Found: late", report="i1")
        s.close()

    threading.Thread(target=child, daemon=True).start()
    assert runner.post(leg.PATH_HOLD, {"hold": hold["id"]}, timeout=10)["lines"] == [
        "Report from sub:\nFound: late"]


def test_a_failed_launch_ends_the_wait_at_once(pi):
    ep, runner = pi(registry=firing())
    ep.prompt_wait_s = 30.0
    FIRED.append(Fired("i1", "sub", "until-report", wait_s=10))
    hold = ask_prompt(runner)["hold"]
    ep.invocations.ended("i1", "launch-failed", "no such child", by="launcher")
    started = time.monotonic()
    assert runner.post(leg.PATH_HOLD, {"hold": hold["id"]}, timeout=10)["lines"] == [
        "[child sub launch-failed: no such child]"]
    assert time.monotonic() - started < 2


def test_the_hold_s_cap_counts_from_the_answer(pi):
    ep, runner = pi(registry=firing())
    ep.prompt_wait_s = 30.0
    FIRED.append(Fired("i1", "sub", "until-report", wait_s=0.6, launch_s=30))
    hold = ask_prompt(runner)["hold"]
    time.sleep(0.4)
    started = time.monotonic()
    lines = runner.post(leg.PATH_HOLD, {"hold": hold["id"]}, timeout=10)["lines"]
    assert lines == ["[child sub did not report within 0.6 s]"]
    assert time.monotonic() - started < 0.55
    assert ep.invocations.state("i1")["end"] == "capped"


@pytest.mark.parametrize("reason", RELEASE_REASONS)
def test_a_released_hold_closes_and_a_later_report_goes_by_its_late_report(pi, reason):
    ep, runner = pi(registry=firing())
    ep.prompt_wait_s = 30.0
    FIRED.append(Fired("i1", "sub", "until-report", wait_s=10, delivery="with-prompt",
                       late_report="next-prompt"))
    hold = ask_prompt(runner)["hold"]
    assert runner.post(leg.PATH_HOLD_RELEASE, {"hold": hold["id"], "reason": reason}) == {
        "ok": True, "released": True}
    assert runner.post(leg.PATH_HOLD_RELEASE, {"hold": hold["id"], "reason": reason}) == {
        "ok": True, "released": False}
    assert runner.post(leg.PATH_HOLD, {"hold": hold["id"]})["lines"] == []
    assert ep.invocations.state("i1")["state"] == "open"   # its invocation goes on
    ep.invocations.accepted("i1")
    s = Session(ep.address, ep.session(), endpoint_dir=ep.dir)
    s.deliver("Found: after", report="i1")
    s.close()
    assert ep.invocations.state("i1") == {"state": "ended", "end": "passed"}
    # `next-prompt`: the report is kept for the next prompt's context.
    FIRED.clear()
    assert ask_prompt(runner, "next")["context"] == "Report from sub:\nFound: after"


def test_a_release_during_the_ask_ends_the_wait_with_no_line(pi):
    ep, runner = pi(registry=firing())
    ep.prompt_wait_s = 30.0
    FIRED.append(Fired("i1", "sub", "until-report", wait_s=10))
    hold = ask_prompt(runner)["hold"]
    got: queue.Queue = queue.Queue()
    threading.Thread(target=lambda: got.put(runner.post(
        leg.PATH_HOLD, {"hold": hold["id"]}, timeout=10)), daemon=True).start()
    time.sleep(0.3)
    started = time.monotonic()
    assert runner.post(leg.PATH_HOLD_RELEASE, {"hold": hold["id"],
                                               "reason": "aborted"})["released"] is True
    assert got.get(timeout=3)["lines"] == []
    assert time.monotonic() - started < 2
    assert ep.invocations.state("i1")["state"] == "open"


def test_a_bad_hold_request_is_a_400(pi):
    ep, runner = pi(registry=firing())
    ep.prompt_wait_s = 30.0
    FIRED.append(Fired("i1", "sub", "until-report", wait_s=10))
    hold = ask_prompt(runner)["hold"]
    status, answer = post(runner.mod_sock, leg.PATH_HOLD_RELEASE,
                          {"hold": hold["id"], "reason": "bored"})
    assert status == 400 and "reason" in answer["error"]
    status, _ = post(runner.mod_sock, leg.PATH_HOLD, {})
    assert status == 400
    # The hold is still open.
    assert runner.post(leg.PATH_HOLD_RELEASE, {"hold": hold["id"],
                                               "reason": "no-file"})["released"] is True


def test_a_hold_never_asked_for_is_let_go_at_the_prompt_bound(pi):
    ep, runner = pi(registry=firing())
    ep.prompt_wait_s = 0.5
    FIRED.append(Fired("i1", "sub", "until-report", wait_s=10))
    hold = ask_prompt(runner)["hold"]
    time.sleep(0.25)
    assert ep._later.get(hold["id"]) is not None          # still open within the bound
    deadline = time.monotonic() + 3
    while ep._later.get(hold["id"]) is not None and time.monotonic() < deadline:
        time.sleep(0.05)
    assert ep._later.get(hold["id"]) is None
    assert runner.post(leg.PATH_HOLD, {"hold": hold["id"]})["lines"] == []
    assert runner.post(leg.PATH_HOLD_RELEASE, {"hold": hold["id"],
                                               "reason": "aborted"})["released"] is False
    assert ep.invocations.state("i1")["state"] == "open"


def test_a_prompt_that_fires_no_hold_names_none(pi):
    ep, runner = pi(registry=firing())
    FIRED.append(Fired("i1", "sub", "none", wait_s=0, launch_s=30))
    assert ask_prompt(runner) == {"ok": True, "context": None}


# -- Claude's hold, in one call ---------------------------------------------------------

@needs_leg
def test_claudes_prompt_still_holds_in_its_one_answer(turns_env):
    r, w = pipe_pair()
    harness = ClaudeHarness(w, pid=os.getpid())
    ep = Endpoint(harness, registry=firing())
    ep.prepare()
    harness.serve(str(ep.dir / protocol.MOD_SOCK))
    runner = FakeRunner(r)
    harness.first_line()
    runner.wait_first()
    runner.session("s-1")
    ep.open()
    try:
        ep.prompt_wait_s = 30.0
        FIRED.append(Fired("i1", "sub", "until-report", wait_s=10))

        def child():
            while ep.invocations.get("i1") is None:
                time.sleep(0.01)
            ep.invocations.accepted("i1")
            s = Session(ep.address, ep.session(), endpoint_dir=ep.dir)
            s.steer("Found: it", report="i1")
            s.close()

        threading.Thread(target=child, daemon=True).start()
        answer = runner.post(leg.PATH_CONTEXT, {"event": "prompt", "session_id": "s-1",
                                                "text": "hi", "origin": "composer",
                                                "wait_ms": 10000}, timeout=15)
        while answer.get("pending"):
            answer = runner.post(leg.PATH_CONTEXT, {"ask": answer["ask"], "wait_ms": 10000},
                                 timeout=15)
        assert "hold" not in answer
        assert answer["context"] == "Report from sub:\nFound: it"
        # Claude's runner never asks the hold's path, and Claude's half serves none.
        status, _ = post(runner.mod_sock, leg.PATH_HOLD, {"hold": "any"})
        assert status == 400
    finally:
        end_endpoint(ep)
        w.close()


# -- commands and live facts ------------------------------------------------------------

def _command(s, name, out, **kw):
    out.put(s.command(name, timeout_s=5, **kw))


def _done(runner, line, **fields):
    runner.report(leg.R_COMMAND_DONE, **{"request": line["request"], "state": "ran",
                                         "reason": None, "new_session_id": None, **fields})


NO_SHELLS = {"stopped": [], "left": [], "complete": True}


@pytest.mark.parametrize("stop_shells", [False, True])
def test_clear_settles_ran_at_the_new_sessions_ready(pi, monkeypatch, stop_shells):
    monkeypatch.setenv("MOXI_TURNS_COMMANDS", "clear")
    ep, runner = pi()
    s = turns.find(session_id="s-1")
    out: queue.Queue = queue.Queue()
    threading.Thread(target=_command, args=(s, "clear", out),
                     kwargs={"stop_shells": stop_shells}, daemon=True).start()
    line = runner.next_line()
    assert line == {"op": leg.LINE_COMMAND, "request": line["request"], "name": "clear",
                    "stop_shells": stop_shells}
    runner.post(leg.PATH_CONTEXT, {"event": "ready", "source": "clear", "session_id": "s-2",
                                   "session_file": "/home/you/s-2.jsonl"})
    if not stop_shells:
        assert out.get(timeout=3) == turns.Ran("s-2")
        return
    assert not _settles(out)                     # it settles at its command.done
    _done(runner, line, new_session_id="s-2", shells=NO_SHELLS)
    assert out.get(timeout=3) == turns.Ran("s-2", turns.Shells((), (), complete=True))
    assert turns.find(session_id="s-2").dir == ep.dir


@pytest.mark.parametrize("stop_shells", [False, True])
def test_compact_settles_at_the_later_of_its_done_and_its_ready(pi, monkeypatch,
                                                                stop_shells):
    monkeypatch.setenv("MOXI_TURNS_COMMANDS", "compact")
    ep, runner = pi()
    s = turns.find(session_id="s-1")
    out: queue.Queue = queue.Queue()
    threading.Thread(target=_command, args=(s, "compact", out),
                     kwargs={"stop_shells": stop_shells}, daemon=True).start()
    line = runner.next_line()
    assert line["name"] == "compact"
    _done(runner, line, **({"shells": NO_SHELLS} if stop_shells else {}))
    assert not _settles(out)                     # the call's return alone settles nothing
    runner.post(leg.PATH_CONTEXT, {"event": "ready", "source": "compact",
                                   "session_id": "s-1"})
    shells = turns.Shells((), (), complete=True) if stop_shells else None
    assert out.get(timeout=3) == turns.Ran(None, shells)


def test_exit_passes_at_its_done_and_reads_ran_once_pi_is_gone(pi, monkeypatch):
    monkeypatch.setenv("MOXI_TURNS_COMMANDS", "exit")
    monkeypatch.setattr(client, "EXIT_BOUND_S", 2.0)
    pi_proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        ep, runner = pi(pid=pi_proc.pid)
        s = turns.find(session_id="s-1")
        out: queue.Queue = queue.Queue()
        threading.Thread(target=_command, args=(s, "exit", out), daemon=True).start()
        line = runner.next_line()
        assert line["name"] == "exit" and line["stop_shells"] is False
        _done(runner, line)
        pi_proc.kill()
        pi_proc.wait()
        assert out.get(timeout=5) == turns.Ran(None)
    finally:
        pi_proc.kill()
        pi_proc.wait()


def test_a_refused_command_reads_its_reason(pi, monkeypatch):
    monkeypatch.setenv("MOXI_TURNS_COMMANDS", "compact")
    ep, runner = pi()
    s = turns.find(session_id="s-1")
    out: queue.Queue = queue.Queue()
    threading.Thread(target=_command, args=(s, "compact", out), daemon=True).start()
    line = runner.next_line()
    runner.report(leg.R_COMMAND_DONE, request=line["request"], state="refused",
                  reason="busy-turn", new_session_id=None)
    assert out.get(timeout=3) == turns.Refused("busy-turn")


def test_live_reads_the_editor_and_no_agents(pi):
    ep, runner = pi()
    s = turns.find(session_id="s-1")
    runner.live_answer = {"draft": True, "box": "draft"}
    f = s.facts()
    assert (f.agents, f.draft) == (0, True)
    runner.live_answer = {"draft": False, "box": "empty"}
    f = s.facts()
    assert (f.agents, f.draft) == (0, False)
    agents = ep.harness.agents()
    assert agents.entries == () and agents.complete is True
