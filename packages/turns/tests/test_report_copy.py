"""The parent places a held copy: an end that may place it (`child-gone`, `unchecked` and
`capped` for an open invocation, `undeliverable` for one in flight) is decided in one step
under the endpoint's lock, and the copy reaches the main agent where the registration
sends a report (a hold, `next-prompt`, `wake`, logged only under `log`, or handed in as a
delivery of its own), headed by the unchecked line unless its check and its Stop passed
it, or by the cut line of a Stop that accepted it as it is. Nothing is placed twice, a
copy-end step that raises still ends the invocation, and one that raises after taking the
end still tells it."""

from __future__ import annotations

import logging
import os
import sys
import threading
import time

import pytest

from conftest import end_endpoint, write_config
from fake_harness import FakeHarness
from moxi_turns import held_copy
from moxi_turns import report as rp
from moxi_turns.client import Session
from moxi_turns.invocations import ENDED, OPEN, Invocations
from moxi_turns.listeners import Listener, Registry
from moxi_turns.results import Fired

from test_report import Route, duty
from test_report_kept import SHORT, Slow, until

pytestmark = pytest.mark.skipif(sys.platform == "win32",
                                reason="moxi.ipc's named pipe client comes later")

#: What the prompt row fires, set by each test.
FIRED: list[Fired] = []
TEXT = "Found: it is in the notes"


def fire(event):
    return ["row text", *FIRED]


@pytest.fixture
def parent(make_endpoint):
    """A parent endpoint whose prompt row fires `FIRED`; its harness hands nothing in on
    its own, so a test reads every delivery and steer it was given."""
    FIRED.clear()
    registry = Registry(listeners=(
        Listener("t", frozenset({"prompt"}), "test_report_copy:fire"),))
    harness = FakeHarness(auto=False, auto_steer=False)
    ep, _ = make_endpoint(harness, registry=registry, session_id="p-copy")
    ep.prompt_wait_s = 30.0
    return ep


def write_copy(invocation, *, text=TEXT, verdict=None, reason=None, child="sub",
               deliver_nothing_found=False, cut_line=None):
    """The held copy a child wrote when its report was handed in."""
    held_copy.write({"invocation": invocation, "child": child, "parent": "p-copy",
                     "session": "c-1", "count": 1, "text": text, "held_at": time.time(),
                     "deliver_nothing_found": deliver_nothing_found, "verdict": verdict,
                     "reason": reason, "check_ms": None if verdict is None else 5,
                     "cut_line": cut_line})


def gone_line(reason="its check had not finished; its session ended"):
    return f"[turns: unchecked: sub's report was placed without its check settled: {reason}]"


PLACED = f"Report from sub:\n{gone_line()}\n{TEXT}"


def child_gone(ep, invocation):
    """The parent's watch sees the child's endpoint go."""
    return ep.invocations.ended(invocation, "child-gone", "the child's endpoint went away",
                                by="endpoint")


def texts(items):
    return [d.text for d in items]


def recorded(ep):
    """The text of every delivery and steer the endpoint has recorded, in order: those
    handed to the harness and those still waiting behind them. A steer refused at once,
    whose text went on as a delivery of its own, is left out."""
    with ep._lock:
        return [d.spec.text for d in ep._deliveries.values()
                if not (d.spec.kind == "steer" and d.early is not None)]


# -- a killed endpoint ----------------------------------------------------------------------


def test_a_killed_endpoint_with_a_held_report_has_its_copy_placed_unchecked(
        make_endpoint, turns_env, monkeypatch):
    write_config(turns_env, SHORT)
    slow = Slow()
    monkeypatch.setattr(rp, "kinds", slow.kinds)
    monkeypatch.setattr(rp, "route", lambda name="session", entries=None: Route())
    harness = FakeHarness(auto=False, auto_steer=False)
    parent, _ = make_endpoint(harness, session_id="p-copy")
    parent.invocations.register("i1", "sub", launch_s=30)
    env = {**os.environ, rp.REPORT_ENV: duty(parent="p-copy",
                                             references=("slow",)).stamp()}
    child, child_harness = make_endpoint(session_id="c-copy", env=env)
    child_harness.start_turn()
    try:
        child.reporter.hold("Found: it [ref one]")
        assert slow.called.wait(2.0)
        assert held_copy.read("i1")["text"] == "Found: it [ref one]"
        parent.invocations.launched("i1", "launch-1", session_id="c-copy")
        until(lambda: "i1" in parent.invocations._watches)
        monkeypatch.setattr(child.reporter, "gone", lambda reason: None)   # killed
        end_endpoint(child)
        until(lambda: parent.invocations.state("i1")["state"] == ENDED)
    finally:
        slow.release.set()
    inv = parent.invocations.get("i1")
    assert inv.end == "unchecked"
    assert inv.reason == "its check had not finished; its session ended"
    (handed,) = harness.handed(1)
    assert handed.text == f"Report from sub:\n{gone_line()}\nFound: it [ref one]"
    until(lambda: held_copy.read("i1") is None)


# -- where the copy goes, by registration ---------------------------------------------------


def test_a_hold_open_on_the_invocation_takes_the_copy_into_its_prompt(parent):
    FIRED.append(Fired("h1", "sub", "until-report", wait_s=20, launch_s=30,
                       delivery="with-prompt"))
    box: list = []
    thread = threading.Thread(target=lambda: box.append(parent.prompt("hi", "composer")),
                              daemon=True)
    thread.start()
    until(lambda: "h1" in parent._holds)
    write_copy("h1")
    started = time.monotonic()
    child_gone(parent, "h1")
    thread.join(5)
    assert time.monotonic() - started < 2.0
    assert box == [f"row text\n\n{PLACED}"]
    assert parent.invocations.get("h1").end == "unchecked"
    assert parent.harness.submitted == [] and parent.harness.appended == []


def test_an_until_report_hold_s_cap_places_the_copy_into_its_prompt(parent):
    FIRED.append(Fired("h2", "sub", "until-report", wait_s=0.3, launch_s=30,
                       delivery="with-prompt"))
    box: list = []
    thread = threading.Thread(target=lambda: box.append(parent.prompt("hi", "composer")),
                              daemon=True)
    thread.start()
    until(lambda: "h2" in parent._holds)
    write_copy("h2")
    thread.join(5)
    reason = "its check had not finished; its hold's cap passed"
    assert box == [f"row text\n\nReport from sub:\n{gone_line(reason)}\n{TEXT}"]
    inv = parent.invocations.get("h2")
    assert (inv.end, inv.by, inv.reason) == ("unchecked", "hold", reason)
    assert parent.harness.submitted == [] and parent.harness.appended == []
    until(lambda: held_copy.read("h2") is None)


def test_a_copy_placed_into_a_later_hold_let_go_unasked_is_handed_in_marked(parent):
    """A copy placed unchecked into a `hold_later` hold no `hold_wait` asked for reaches
    the main agent, with its unchecked line, once the hold is let go: a turn of its own,
    since none runs."""
    FIRED.append(Fired("h7", "sub", "until-report", wait_s=20, launch_s=30,
                       delivery="with-prompt"))
    _, later = parent.prompt("hi", "composer", hold_later=True)
    write_copy("h7")
    child_gone(parent, "h7")
    assert parent.invocations.get("h7").end == "unchecked"
    assert recorded(parent) == []
    assert parent.hold_release(later.id, "never-asked")
    assert recorded(parent) == [PLACED]
    assert parent.hold_wait(later.id) == []
    assert recorded(parent) == [PLACED]


def test_with_prompt_next_prompt_carries_the_copy_on_the_next_prompt(parent):
    parent.register_child("n1", "sub", delivery="with-prompt", late_report="next-prompt")
    write_copy("n1")
    child_gone(parent, "n1")
    assert parent.harness.submitted == [] and parent.harness.appended == []
    assert parent.prompt("again", "composer") == f"row text\n\n{PLACED}"


def test_with_prompt_wake_keeps_the_copy_hidden_for_its_wake(parent):
    parent.register_child("w1", "sub", delivery="with-prompt", late_report="wake")
    write_copy("w1")
    child_gone(parent, "w1")
    (wake,) = parent.harness.handed(1)
    assert wake.text == "Message from sub"
    assert parent.prompt(wake.text, None, delivery_id=wake.id) == f"row text\n\n{PLACED}"


def test_with_prompt_log_logs_the_copy_and_hands_nothing_in(parent, caplog):
    parent.register_child("g1", "sub", delivery="with-prompt", late_report="log")
    write_copy("g1")
    with caplog.at_level(logging.INFO, logger="moxi.turns.endpoint"):
        child_gone(parent, "g1")
    inv = parent.invocations.get("g1")
    assert inv.end == "unchecked"
    assert inv.reason.endswith("logged only (late_report log)")
    assert any("report.late-logged" in m.getMessage() for m in caplog.records)
    time.sleep(0.2)
    assert parent.harness.submitted == [] and parent.harness.appended == []
    assert parent.prompt("again", "composer") == "row text"


def _register(ep, invocation, kind):
    if kind == "while-running":
        ep.register_child(invocation, "sub", delivery="while-running")
    elif kind == "at-once":
        ep.register_child(invocation, "sub", delivery="with-prompt", late_report="at-once")
    else:                                   # no registration kept for the id
        ep.invocations.register(invocation, "sub", launch_s=30)


@pytest.mark.parametrize("kind", ["while-running", "at-once", "no-registration"])
def test_a_report_s_own_delivery_is_steered_into_a_running_turn(parent, kind):
    _register(parent, "o1", kind)
    parent.turn_started("turn-1")
    write_copy("o1")
    child_gone(parent, "o1")
    until(lambda: parent.harness.appended)
    assert texts(parent.harness.appended) == [PLACED]
    assert parent.harness.submitted == []
    assert parent.invocations.get("o1").end == "unchecked"
    until(lambda: held_copy.read("o1") is None)


@pytest.mark.parametrize("kind", ["while-running", "at-once", "no-registration"])
def test_a_report_s_own_delivery_is_a_turn_of_its_own_when_none_runs(parent, kind):
    _register(parent, "o2", kind)
    write_copy("o2")
    child_gone(parent, "o2")
    assert texts(parent.harness.handed(1)) == [PLACED]
    assert parent.harness.appended == []
    until(lambda: held_copy.read("o2") is None)


def test_capped_by_the_life_bound_places_the_copy_naming_the_bound(parent):
    parent.register_child("c1", "sub", delivery="while-running", life_s=0.05)
    write_copy("c1", verdict="refused", reason="no [path] resolves")
    parent.invocations.launched("c1", "launch-1")
    until(lambda: parent.invocations.state("c1")["state"] == ENDED)
    reason = "its check refused it: no [path] resolves; its life bound passed"
    assert parent.invocations.get("c1").reason == reason
    assert texts(parent.harness.handed(1)) == [
        f"Report from sub:\n{gone_line(reason)}\n{TEXT}"]


def test_a_child_s_unchecked_takes_its_own_reason(parent):
    parent.register_child("u1", "sub", delivery="while-running")
    write_copy("u1", verdict="refused", reason="unmarked: assumptions")
    reason = ("its check refused it: unmarked: assumptions; "
              "its turn ended before its Stop answered")
    answer = parent.invocations.ended("u1", "unchecked", reason, by="child")
    assert answer == {"taken": True, "state": ENDED, "end": "unchecked"}
    assert texts(parent.harness.handed(1)) == [
        f"Report from sub:\n{gone_line(reason)}\n{TEXT}"]


def test_ends_with_no_copy_are_taken_as_today_and_a_child_s_unchecked_fails(parent):
    parent.register_child("x1", "sub", delivery="while-running")
    child_gone(parent, "x1")
    assert parent.invocations.get("x1").end == "child-gone"
    parent.register_child("x2", "sub", delivery="while-running")
    answer = parent.invocations.ended("x2", "unchecked", "its session ended", by="child")
    assert answer["end"] == "failed"
    assert parent.invocations.get("x2").reason == rp.COPY_MISSING
    gone = "[child sub's report did not arrive (child-gone): the child's endpoint went away]"
    failed = f"[child sub failed to report: {rp.COPY_MISSING}]"
    assert texts(parent.harness.handed(1)) == [gone]
    # This harness opens no turn on its own, so the second line waits behind the first,
    # in flight, as any delivery made while one is in flight does.
    until(lambda: recorded(parent) == [gone, failed])


def test_a_nothing_found_copy_the_duty_does_not_deliver_places_nothing(parent):
    parent.register_child("f1", "sub", delivery="while-running")
    write_copy("f1", verdict="nothing-found")
    child_gone(parent, "f1")
    assert parent.invocations.get("f1").end == "nothing-found"
    time.sleep(0.2)
    assert parent.harness.submitted == [] and parent.harness.appended == []


def test_an_in_flight_undeliverable_places_the_copy_as_passed_with_no_line(parent):
    parent.register_child("v1", "sub", delivery="while-running")
    write_copy("v1", verdict="passed")
    parent.invocations.accepted("v1")
    answer = parent.invocations.ended("v1", "undeliverable", "the post failed: refused",
                                      by="child")
    assert answer == {"taken": True, "state": ENDED, "end": "passed"}
    inv = parent.invocations.get("v1")
    assert inv.reason == "placed from the held copy: the post failed: refused"
    assert texts(parent.harness.handed(1)) == [f"Report from sub:\n{TEXT}"]


CUT = "[turns: cut at the time limit and accepted as it is; its check had not finished]"


@pytest.mark.parametrize("verdict, cut, head", [
    (None, CUT, CUT),
    ("refused", CUT, CUT),
    (None, None, gone_line("its check had not finished; it was not delivered: refused")),
    ("refused", None, gone_line("its check refused it: no [path] resolves; it was not "
                                "delivered: refused")),
])
def test_an_in_flight_undeliverable_copy_its_check_did_not_pass_is_placed_marked(
        parent, verdict, cut, head):
    parent.register_child("v2", "sub", delivery="while-running")
    write_copy("v2", verdict=verdict, cut_line=cut,
               reason=None if verdict is None else "no [path] resolves")
    parent.invocations.accepted("v2")
    answer = parent.invocations.ended("v2", "undeliverable", "refused", by="child")
    assert answer == {"taken": True, "state": ENDED, "end": "passed"}
    assert texts(parent.harness.handed(1)) == [f"Report from sub:\n{head}\n{TEXT}"]


# -- stop() with a revoked grant -------------------------------------------------------------


def test_a_stop_whose_post_is_refused_has_the_parent_hand_the_copy_in(
        make_endpoint, turns_env, monkeypatch):
    write_config(turns_env, SHORT)
    kind = Slow(blocking=set())
    monkeypatch.setattr(rp, "kinds", kind.kinds)
    route = Route(refuse="the grant was revoked")
    monkeypatch.setattr(rp, "route", lambda name="session", entries=None: route)
    harness = FakeHarness(auto=False, auto_steer=False)
    parent, _ = make_endpoint(harness, session_id="p-copy")
    parent.register_child("i1", "sub", delivery="while-running")
    env = {**os.environ, rp.REPORT_ENV: duty(parent="p-copy",
                                             references=("slow",)).stamp()}
    child, child_harness = make_endpoint(session_id="c-copy", env=env)
    child_harness.start_turn()
    child.reporter.hold("Found: it [ref one]")
    until(lambda: child.reporter.judge()[1].verdict == "passed")
    end_endpoint(child)
    assert route.posts == [("cred-g1", "i1", "Found: it [ref one]")]
    inv = parent.invocations.get("i1")
    assert (inv.state, inv.end) == (ENDED, "passed")
    assert inv.reason == "placed from the held copy: the grant was revoked"
    assert texts(harness.handed(1)) == ["Report from sub:\nFound: it [ref one]"]
    assert held_copy.read("i1") is None


# -- one locked step: nothing placed twice -------------------------------------------------


def _placed(ep, marker):
    return [t for t in texts(ep.harness.submitted) + texts(ep.harness.appended)
            if marker in t]


def _settled(ep, marker):
    """Once `marker`'s report is placed, a moment for a second placement to show; then
    the turn it opened ends, so the next round's delivery is handed over at once."""
    until(lambda: _placed(ep, marker))
    time.sleep(0.02)
    if ep.harness.open_turn is not None:
        ep.harness.end_turn()


def _post(ep, invocation, text):
    """The child's post, as its route hands it in: accepted, then the report."""
    ep.invocations.accepted(invocation)
    s = Session(ep.address, ep.session(), endpoint_dir=ep.dir)
    try:
        s.deliver(text, report=invocation)
    finally:
        s.close()


#: Each round's head start, in seconds, for one side of a race: the first and last rounds
#: of every five order it plainly, the middle ones meet at about the same moment.
LEADS_S = (0.02, 0.005, 0.0, 0.005, 0.02)


def _after(delay_s, act):
    def run():
        time.sleep(delay_s)
        act()
    return run


def test_the_watch_s_child_gone_and_a_late_post_place_the_report_once(parent):
    parent.harness.auto = True
    for n in range(25):
        invocation, text = f"r{n}", f"Found: race {n}"
        parent.register_child(invocation, "sub", delivery="while-running")
        write_copy(invocation, text=text, verdict="passed")
        lead_s = LEADS_S[n % 5]
        gone_wait, post_wait = (0.0, lead_s) if n % 5 < 2 else (lead_s, 0.0)
        go = threading.Barrier(2)
        sides = [_after(gone_wait, lambda: child_gone(parent, invocation)),
                 _after(post_wait, lambda: _post(parent, invocation, text))]
        threads = [threading.Thread(target=lambda side=side: (go.wait(), side()))
                   for side in sides]
        for t in threads:
            t.start()
        for t in threads:
            t.join(5)
        _settled(parent, text)
        assert len(_placed(parent, text)) == 1, n
        assert parent.invocations.get(invocation).end in ("passed", "unchecked")


def test_the_flight_bound_and_a_late_post_place_the_report_once(parent):
    parent.harness.auto = True
    parent.invocations.flight_s = 0.05
    for n in range(25):
        invocation, text = f"f{n}", f"Found: flight {n}"
        parent.register_child(invocation, "sub", delivery="while-running")
        write_copy(invocation, text=text, verdict="passed")
        parent.invocations.accepted(invocation)
        lead_s = LEADS_S[n % 5]
        time.sleep(0.05 - lead_s if n % 5 < 2 else 0.05 + lead_s)
        _post(parent, invocation, text)
        until(lambda: parent.invocations.state(invocation)["state"] == ENDED)
        _settled(parent, text)
        assert len(_placed(parent, text)) == 1, n
        assert parent.invocations.get(invocation).end == "passed"


# -- a copy-end step that raises ------------------------------------------------------------


def test_a_copy_end_step_that_raises_still_ends_the_invocation_failed():
    ends = []

    def broken(invocation, end, reason, by):
        raise RuntimeError("the copy would not read")

    table = Invocations(flight_s=0.05, on_end=ends.append, on_copy_end=broken)
    try:
        table.register("b1", "sub", launch_s=30, life_s=0.05)
        table.launched("b1", "launch-1")
        until(lambda: table.state("b1")["state"] == ENDED)
        inv = table.get("b1")
        assert (inv.end, inv.by) == ("failed", "endpoint")
        assert inv.reason == "placing its held copy failed: the copy would not read"
        assert not inv.ending
        assert [i.id for i in ends] == ["b1"]

        table.register("b2", "sub", launch_s=30)
        table.accepted("b2")
        until(lambda: table.state("b2")["state"] == ENDED)
        assert table.get("b2").end == "failed"

        table.register("b3", "sub", launch_s=30)
        answer = table.ended("b3", "child-gone", "gone", by="endpoint")
        assert answer == {"taken": True, "state": ENDED, "end": "failed"}
        assert table.state("b3") == {"state": ENDED, "end": "failed"}
    finally:
        table.close()


def test_a_copy_end_step_that_raises_after_taking_the_end_still_tells_it(parent,
                                                                         monkeypatch):
    parent.register_child("e1", "sub", delivery="while-running")
    write_copy("e1")
    events = []
    monkeypatch.setattr(parent, "_ask", lambda event, **kw: events.append(event))

    def broken(invocation, child, text):
        raise RuntimeError("the placement broke")

    monkeypatch.setattr(parent, "_place_where_registered", broken)
    woke = threading.Event()

    def waiter():
        with parent._cond:
            started.set()
            parent._cond.wait(5)
        woke.set()

    started = threading.Event()
    threading.Thread(target=waiter, daemon=True).start()
    assert started.wait(2)
    answer = child_gone(parent, "e1")
    assert answer == {"taken": True, "state": ENDED, "end": "unchecked"}
    assert woke.wait(2), "the waiters were not woken"
    assert [(e.event, e.invocation, e.end) for e in events] == [
        ("invocation", "e1", "unchecked")]
    assert held_copy.read("e1") is None


def test_the_timer_hands_a_bound_s_end_on_once_and_skips_it_meanwhile():
    calls = []
    release = threading.Event()
    table: Invocations

    def slow_step(invocation, end, reason, by):
        calls.append((invocation, end, by))
        release.wait(5)
        return table.ended(invocation, end, reason, by=by, settling=True)

    table = Invocations(flight_s=30, on_end=lambda inv: None, on_copy_end=slow_step)
    try:
        table.register("t1", "sub", launch_s=30, life_s=0.02)
        table.launched("t1", "launch-1")
        until(lambda: calls)
        assert table.get("t1").ending and table.state("t1")["state"] == OPEN
        time.sleep(0.1)
        assert calls == [("t1", "capped", "endpoint")]
        release.set()
        until(lambda: table.state("t1")["state"] == ENDED)
        assert table.get("t1").end == "capped" and not table.get("t1").ending
    finally:
        release.set()
        table.close()
