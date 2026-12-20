"""What the main agent is told of a lost report, and the `turn` event's `report_held`.

Every end that leaves no report placed (`failed`, `undeliverable`, `child-gone`,
`capped`, `no-word`, `launch-failed`) is told to the session in one line, unless a hold
open on the invocation attaches its own: the registration's `lost_notice` and the end
when one is set, otherwise turns' neutral line. `passed`, `unchecked` (the marked copy
itself arrives, or is logged as its registration chose), `nothing-found`, `declined` and
`superseded` get none. A child's `turn` event says whether its report is still on its
way to the parent: held with its invocation open, or accepted and posting."""

from __future__ import annotations

import os
import sys
import threading
import time

import pytest

from conftest import write_config
from fake_harness import FakeHarness
from moxi_turns import report as rp
from moxi_turns.client import Session, TurnsError
from moxi_turns.invocations import ENDED
from moxi_turns.listeners import Listener, Registry
from moxi_turns.results import Fired, StopFacts

from test_report import Route, duty
from test_report_copy import PLACED, texts, write_copy
from test_report_kept import SHORT, in_thread, slow, until  # noqa: F401 - slow: a fixture

pytestmark = pytest.mark.skipif(sys.platform == "win32",
                                reason="moxi.ipc's named pipe client comes later")

#: What the prompt row fires, set by a test.
FIRED: list[Fired] = []

NOTICE = "Something I was recalling slipped away."


def fire(event):
    return ["row text", *FIRED]


@pytest.fixture
def parent(make_endpoint):
    FIRED.clear()
    registry = Registry(listeners=(
        Listener("t", frozenset({"prompt"}), "test_report_lost:fire"),))
    harness = FakeHarness(auto=False, auto_steer=False)
    ep, _ = make_endpoint(harness, registry=registry, session_id="p-lost")
    return ep


def told(ep, count=1):
    """The lines handed in as turns of their own."""
    return texts(ep.harness.handed(count))


def nothing_told(ep):
    """Nothing was handed in or steered, a moment after the end."""
    time.sleep(0.2)
    return ep.harness.submitted == [] and ep.harness.appended == []


# -- one line per lost end ---------------------------------------------------------------------


def test_a_gone_child_with_no_candidate_is_told_in_one_line(parent):
    parent.register_child("g1", "sub")
    parent.invocations.ended("g1", "child-gone", "the child's endpoint went away",
                             by="endpoint")
    assert told(parent) == [
        "[child sub's report did not arrive (child-gone): the child's endpoint went away]"]


def test_a_capped_invocation_with_no_copy_is_told_in_one_line(parent):
    parent.register_child("c1", "sub", life_s=0.05)
    parent.invocations.launched("c1", "launch-1")
    until(lambda: parent.invocations.state("c1")["state"] == ENDED)
    assert told(parent) == [
        "[child sub's report did not arrive (capped): the life bound of 0.05 s from "
        "launch passed]"]


def test_the_flight_bound_s_undeliverable_with_no_copy_is_told_in_one_line(parent):
    parent.invocations.flight_s = 0.05
    parent.register_child("f1", "sub")
    parent.invocations.accepted("f1")
    assert told(parent) == [
        "[child sub's report did not arrive (undeliverable): no hand-in within the "
        "flight bound of 0.05 s]"]


def test_no_word_and_launch_failed_are_told_and_steered_into_a_running_turn(parent):
    parent.turn_started("turn-1")
    parent.register_child("n1", "sub", launch_s=0.05)
    until(lambda: parent.harness.appended)
    parent.register_child("l1", "other")
    parent.invocations.ended("l1", "launch-failed", "no such preset", by="launcher")
    until(lambda: len(parent.harness.appended) == 2)
    assert texts(parent.harness.appended) == [
        "[child sub's report did not arrive (no-word): no word within the launch bound "
        "of 0.05 s]",
        "[child other's report did not arrive (launch-failed): no such preset]"]
    assert parent.harness.submitted == []


def test_superseded_gets_no_line(parent):
    parent.register_child("s1", "sub")
    parent.register_child("s2", "sub")
    assert parent.invocations.get("s1").end == "superseded"
    assert nothing_told(parent)


def test_an_unchecked_copy_gets_its_report_and_no_line(parent):
    parent.register_child("u1", "sub")
    write_copy("u1")
    parent.invocations.ended("u1", "child-gone", "the child's endpoint went away",
                             by="endpoint")
    assert told(parent) == [PLACED]
    assert nothing_told_more(parent, 1)


def test_a_log_placement_gets_no_line(parent):
    parent.register_child("o1", "sub", delivery="with-prompt", late_report="log")
    write_copy("o1")
    parent.invocations.ended("o1", "child-gone", "gone", by="endpoint")
    assert parent.invocations.get("o1").end == "unchecked"
    assert nothing_told(parent)


def nothing_told_more(ep, count):
    """No more than `count` items were handed in or steered, a moment later."""
    time.sleep(0.2)
    return len(ep.harness.submitted) + len(ep.harness.appended) == count


# -- lost_notice ---------------------------------------------------------------------------------


def test_a_registrations_lost_notice_is_the_line_with_the_end(parent):
    parent.register_child("g2", "sub", lost_notice=NOTICE)
    parent.invocations.ended("g2", "child-gone", "the child's endpoint went away",
                             by="endpoint")
    assert told(parent) == [f"{NOTICE} (child-gone: the child's endpoint went away)"]


def test_a_failed_end_takes_the_lost_notice_too(parent):
    parent.register_child("x1", "sub", lost_notice=NOTICE)
    parent.invocations.ended("x1", "failed", "missing field: Found", by="child")
    assert told(parent) == [f"{NOTICE} (failed: missing field: Found)"]


def test_invocation_register_carries_the_lost_notice(parent):
    s = Session(parent.address, parent.session(), endpoint_dir=parent.dir)
    try:
        s.register_invocation("r1", "sub", lost_notice=NOTICE)
    finally:
        s.close()
    parent.invocations.ended("r1", "no-word", "no word", by="endpoint")
    assert told(parent) == [f"{NOTICE} (no-word: no word)"]


def test_a_fired_answer_carries_the_lost_notice(parent):
    FIRED.append(Fired("p1", "sub", "none", launch_s=30, lost_notice=NOTICE))
    assert parent.prompt("hi", "composer") == "row text"
    parent.invocations.ended("p1", "capped", "its life bound passed", by="endpoint")
    assert told(parent) == [f"{NOTICE} (capped: its life bound passed)"]


def test_invocation_register_refuses_a_lost_notice_that_is_not_a_string(parent):
    s = Session(parent.address, parent.session(), endpoint_dir=parent.dir)
    try:
        with pytest.raises(TurnsError, match="lost_notice is a string"):
            s.register_invocation("r2", "sub", lost_notice=5)
    finally:
        s.close()
    assert parent.invocations.get("r2") is None


# -- the turn event's report_held ---------------------------------------------------------------

#: Each `turn` event seen: (session id, report_held).
TURNS: list[tuple[str, bool | None]] = []


def on_turn(event):
    TURNS.append((event.session_id, event.report_held))


class HeldRoute(Route):
    """A route whose post waits until `release` is set."""

    def __init__(self):
        super().__init__()
        self.entered = threading.Event()
        self.release = threading.Event()

    def deliver(self, claim, invocation, text):
        self.entered.set()
        self.release.wait(10)
        return super().deliver(claim, invocation, text)


@pytest.fixture
def held_pair(make_endpoint, turns_env, monkeypatch, slow):
    """A parent endpoint holding invocation i1 and its child's endpoint, stamped to report
    for it with a `slow` reference through a route that holds its post until released.
    Both sessions' `turn` events land in `TURNS`. The child's first turn is open."""
    TURNS.clear()
    write_config(turns_env, SHORT)
    route = HeldRoute()
    monkeypatch.setattr(rp, "route", lambda name="session", entries=None: route)
    registry = Registry(listeners=(
        Listener("t", frozenset({"turn"}), "test_report_lost:on_turn"),))
    parent, parent_harness = make_endpoint(registry=registry, session_id="p-held")
    parent.invocations.register("i1", "sub", launch_s=30)
    stamp = duty(parent="p-held", references=("slow",)).stamp()
    child, harness = make_endpoint(registry=registry, session_id="c-held",
                                   env={**os.environ, rp.REPORT_ENV: stamp})
    assert harness.start_turn() == "t1"
    yield parent, parent_harness, child, harness, route
    route.release.set()


def held_at_turn_end(session_id, count):
    """The `report_held` of the `count`th `turn` event of `session_id`."""
    until(lambda: len([t for t in TURNS if t[0] == session_id]) >= count)
    return [held for sid, held in TURNS if sid == session_id][count - 1]


def next_turn(harness):
    harness.start_turn()
    harness.end_turn()


def test_report_held_is_true_with_a_candidate_held_and_false_once_ended(held_pair, slow):
    parent, parent_harness, child, harness, route = held_pair
    child.reporter.hold("Found: it [ref one]")
    assert slow.called.wait(2.0)
    harness.end_turn()                  # the turn ends with its check still running
    assert held_at_turn_end("c-held", 1) is True
    slow.release.set()
    route.release.set()
    until(lambda: route.posts)
    until(lambda: child.reporter._s.state == "ended")
    next_turn(harness)
    assert held_at_turn_end("c-held", 2) is False
    next_turn(parent_harness)           # a session that owes no report
    assert held_at_turn_end("p-held", 1) is None


def test_report_held_is_true_while_an_accepted_report_is_still_posting(held_pair, slow):
    _, _, child, harness, route = held_pair
    slow.release.set()
    child.reporter.hold("Found: it [ref one]")
    until(lambda: child.reporter.judge()[1].verdict == "passed")
    box, thread = in_thread(lambda: child.on_stop(StopFacts(turn_id="t1")))
    assert route.entered.wait(2.0)      # accepted, and its post is held by the route
    harness.end_turn()
    assert held_at_turn_end("c-held", 1) is True
    route.release.set()
    thread.join(5.0)
    assert box == [None]
    until(lambda: child.reporter._s.state == "ended")
    next_turn(harness)
    assert held_at_turn_end("c-held", 2) is False
