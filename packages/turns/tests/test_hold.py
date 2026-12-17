"""The hold: a prompt row's `Fired` answer, the wait until its invocation ends, the cap,
and a report placed into the held prompt by its invocation id."""

from __future__ import annotations

import sys
import threading
import time

import pytest

from moxi_dev.testing import PROC_WAIT_S
from moxi_turns.client import Session
from moxi_turns.invocations import ENDED
from moxi_turns.listeners import Listener, Registry
from moxi_turns.results import Fired

pytestmark = pytest.mark.skipif(sys.platform == "win32",
                                reason="moxi.ipc's named pipe client comes later")

FIRED = []


def fire(event):
    return ["row text", *FIRED]


@pytest.fixture
def parent(make_endpoint):
    FIRED.clear()
    registry = Registry(listeners=(Listener("t", frozenset({"prompt"}), "test_hold:fire"),))
    ep, _ = make_endpoint(registry=registry)
    ep.prompt_wait_s = 30.0
    return ep


def test_a_report_placed_by_its_invocation_is_attached_under_its_heading(parent):
    FIRED.append(Fired("i1", "sub", "until-report", wait_s=10))

    def child():
        while parent.invocations.get("i1") is None:
            time.sleep(0.01)
        parent.invocations.accepted("i1")
        s = Session(parent.address, parent.session(), endpoint_dir=parent.dir)
        s.steer("Found: it", report="i1")
        s.close()

    threading.Thread(target=child, daemon=True).start()
    context = parent.prompt("hi", "composer")
    assert context == "row text\n\nReport from sub:\nFound: it"
    assert parent.invocations.state("i1") == {"state": ENDED, "end": "passed"}


def test_the_cap_ends_an_open_invocation_capped(parent, monkeypatch):
    register = parent.invocations.register

    def register_after_word(invocation, child, *, launch_s, lifetime, life_s=None):
        registered = register(invocation, child, launch_s=launch_s, lifetime=lifetime,
                              life_s=life_s)
        if registered:
            assert parent.invocations.launched(invocation, "launch-2")["taken"] is True
        return registered

    monkeypatch.setattr(parent.invocations, "register", register_after_word)
    FIRED.append(Fired("i2", "sub", "until-report", wait_s=0.3))
    context = parent.prompt("hi", "composer")
    assert context.endswith("[child sub did not report within 0.3 s]")
    assert parent.invocations.state("i2")["end"] == "capped"


def test_an_end_before_the_cap_ends_the_hold_with_its_line(parent):
    FIRED.append(Fired("i3", "sub", "until-report", wait_s=10))
    threading.Timer(0.2, lambda: parent.invocations.ended("i3", "failed", "no field",
                                                          by="child")).start()
    started = time.monotonic()
    context = parent.prompt("hi", "composer")
    assert time.monotonic() - started < 5
    assert context.endswith("[child sub failed to report: no field]")


def test_hold_none_registers_and_goes_on(parent):
    FIRED.append(Fired("i4", "sub", "none", wait_s=0, launch_s=30))
    assert parent.prompt("hi", "composer") == "row text"
    assert parent.invocations.state("i4")["state"] == "open"


def test_a_report_for_an_ended_invocation_goes_nowhere(parent):
    parent.invocations.register("i5", "sub", launch_s=30)
    parent.invocations.ended("i5", "capped")
    s = Session(parent.address, parent.session(), endpoint_dir=parent.dir)
    d = s.deliver("late text", report="i5")
    assert d.wait_ended(5).outcome == "answer"
    s.close()


def test_a_failed_report_with_no_hold_open_is_handed_in(parent, monkeypatch):
    told = []
    monkeypatch.setattr(parent, "deliver",
                        lambda text, by=None: told.append(("deliver", text, by))
                        or type("D", (), {"id": "d1"})())
    monkeypatch.setattr(parent, "steer", lambda text, by=None: pytest.fail("steered"))
    parent.invocations.register("i6", "sub", launch_s=30)
    parent.invocations.ended("i6", "failed", "no field", by="child")
    assert told == [("deliver", "[child sub failed to report: no field]", "turns")]
    parent.invocations.register("i7", "sub", launch_s=30, lifetime="with-parent")
    parent.invocations.ended("i7", "capped", by="hold")
    assert told[1:] == [("deliver", "[child sub's report did not arrive (capped)]", "turns")]


def test_a_failed_report_under_an_open_hold_is_not_handed_in_again(parent, monkeypatch):
    told = []
    monkeypatch.setattr(parent, "deliver", lambda text, by=None: told.append(text))
    FIRED.append(Fired("i8", "sub", "until-report", wait_s=10))
    threading.Timer(0.2, lambda: parent.invocations.ended("i8", "failed", "no field",
                                                          by="child")).start()
    assert parent.prompt("hi", "composer").endswith("[child sub failed to report: no field]")
    assert told == []


@pytest.mark.parametrize("end, line", [
    ("child-gone", "[child sub child-gone: its endpoint went away]"),
    ("no-word", "[child sub no-word: no word]"),
    ("failed", "[child sub failed to report: no field]"),
])
def test_a_lost_end_a_hold_tells_before_the_end_is_handed_on_is_told_once(
        parent, monkeypatch, end, line):
    """The end wakes the hold, which closes and tells it, before the endpoint is handed
    the end: the session gets the hold's line only."""
    told = []

    def tell(text, by=None):
        told.append(text)
        return type("D", (), {"id": "d1"})()

    monkeypatch.setattr(parent, "deliver", tell)
    monkeypatch.setattr(parent, "steer", tell)
    on_end = parent.invocations._on_end

    def after_the_hold_closed(inv):
        assert _until(lambda: "i10" not in parent._holds)
        on_end(inv)

    monkeypatch.setattr(parent.invocations, "_on_end", after_the_hold_closed)
    FIRED.append(Fired("i10", "sub", "until-report", wait_s=10))
    reason = {"child-gone": "its endpoint went away", "no-word": "no word"}.get(end, "no field")
    ender = threading.Timer(0.2, lambda: parent.invocations.ended("i10", end, reason,
                                                                  by="endpoint"))
    ender.start()
    assert parent.prompt("hi", "composer").endswith(line)
    ender.join(PROC_WAIT_S)
    assert parent.invocations.state("i10")["end"] == end
    assert told == []


LOST = [
    ("child-gone", "its endpoint went away",
     "[child sub's report did not arrive (child-gone): its endpoint went away]"),
    ("failed", "no field", "[child sub failed to report: no field]"),
]


def _telling(parent, monkeypatch):
    told = []

    def tell(text, by=None):
        told.append(text)
        return type("D", (), {"id": "d1"})()

    monkeypatch.setattr(parent, "deliver", tell)
    monkeypatch.setattr(parent, "steer", tell)
    return told


@pytest.mark.parametrize("end, reason, line", LOST)
@pytest.mark.parametrize("first", ["end", "release"])
def test_a_lost_end_under_a_later_hold_let_go_unasked_is_told_once(
        parent, monkeypatch, end, reason, line, first):
    """A `hold_later` hold no `hold_wait` asked for is let go: its invocation's lost end
    is told in one line, whether the end came while the hold was open or after."""
    told = _telling(parent, monkeypatch)
    FIRED.append(Fired("i11", "sub", "until-report", wait_s=10))
    _, later = parent.prompt("hi", "composer", hold_later=True)
    steps = [lambda: parent.invocations.ended("i11", end, reason, by="endpoint"),
             lambda: parent.hold_release(later.id, "never-asked")]
    for step in steps if first == "end" else steps[::-1]:
        step()
    assert parent.invocations.state("i11")["end"] == end
    assert told == [line]
    assert parent._hold_told == set()


@pytest.mark.parametrize("end, reason, line", LOST)
@pytest.mark.parametrize("first", ["end", "release"])
def test_a_lost_end_under_a_waited_hold_let_go_mid_wait_is_told_once(
        parent, monkeypatch, end, reason, line, first):
    """A `hold_wait` is running when its hold is let go, so the hold closes with no line:
    the lost end is told in one line, whether it came while the hold was open or after
    the hold closed."""
    told = _telling(parent, monkeypatch)
    FIRED.append(Fired("i12", "sub", "until-report", wait_s=10))
    _, later = parent.prompt("hi", "composer", hold_later=True)

    def end_it():
        parent.invocations.ended("i12", end, reason, by="endpoint")

    def wait_hold(f, fired_at, bound, released):
        # Inside the wait, before the hold closes: the end (when first) and the release.
        if first == "end":
            end_it()
        assert parent.hold_release(later.id, "released")

    monkeypatch.setattr(parent, "_wait_hold", wait_hold)
    assert parent.hold_wait(later.id) == []
    if first == "release":
        end_it()
    assert parent.invocations.state("i12")["end"] == end
    assert told == [line]
    assert parent._hold_told == set()


@pytest.mark.parametrize("running", [False, True])
def test_a_report_placed_into_a_later_hold_let_go_unasked_is_handed_in_once(
        parent, monkeypatch, running):
    """A report placed into a `hold_later` hold that no `hold_wait` asked for, when the
    hold is let go, is handed in on its own once: steered into the running turn, or a
    turn of its own when none runs."""
    told = []

    def by(how):
        def hand(text, by=None):
            told.append((how, text))
            return type("D", (), {"id": "d1"})()
        return hand

    monkeypatch.setattr(parent, "deliver", by("deliver"))
    monkeypatch.setattr(parent, "steer", by("steer"))
    FIRED.append(Fired("i14", "sub", "until-report", wait_s=10))
    _, later = parent.prompt("hi", "composer", hold_later=True)
    parent.invocations.accepted("i14")
    parent.place_report("i14", "Found: it", kind="steer")
    assert parent._holds["i14"].text == "Found: it"
    assert parent.invocations.state("i14") == {"state": ENDED, "end": "passed"}
    if running:
        monkeypatch.setattr(parent.ledger, "open", type("T", (), {"ending": False})())
    assert parent.hold_release(later.id, "never-asked")
    assert told == [("steer" if running else "deliver", "Report from sub:\nFound: it")]
    assert parent.hold_wait(later.id) == []
    assert not parent.hold_release(later.id, "never-asked")
    assert len(told) == 1
    assert parent._late_reports == [] and "i14" not in parent._holds


def test_an_end_as_the_invocation_registers_under_a_hold_is_told_once(parent, monkeypatch):
    """An end that comes as the prompt's invocation registers finds its hold already
    open: the hold's line tells it, no other line does, and nothing is left kept."""
    told = _telling(parent, monkeypatch)
    register = parent.invocations.register

    def register_and_end(invocation, child, **kw):
        registered = register(invocation, child, **kw)
        parent.invocations.ended(invocation, "child-gone", "its endpoint went away",
                                 by="endpoint")
        return registered

    monkeypatch.setattr(parent.invocations, "register", register_and_end)
    FIRED.append(Fired("i13", "sub", "until-report", wait_s=10))
    context = parent.prompt("hi", "composer")
    assert context.endswith("[child sub child-gone: its endpoint went away]")
    assert told == []
    assert parent._hold_told == set()


@pytest.mark.parametrize("hold, wait_s, prompt_wait_s", [
    ("timed", 0.3, 30.0),            # the hold's own wait runs out
    ("until-report", 10, 0.5),       # the session's prompt bound runs out, in flight
])
def test_a_report_placed_as_the_holds_wait_runs_out_still_reaches_the_prompt(
        parent, monkeypatch, hold, wait_s, prompt_wait_s):
    parent.prompt_wait_s = prompt_wait_s
    parent.flight_s = 0.1
    FIRED.append(Fired("i9", "sub", hold, wait_s=wait_s))
    ended = parent.invocations.ended
    wait = parent.invocations.wait
    placing = threading.Event()
    ran_out = threading.Event()
    gap = []

    def wait_past_placing(invocation, timeout):
        # The hold's wait ends only once the report is being placed, however late the
        # child's report comes: the row orders the two, not a timer.
        until = None if timeout is None else time.monotonic() + timeout
        placing.wait(PROC_WAIT_S)
        try:
            return wait(invocation, None if until is None
                        else max(0.0, until - time.monotonic()))
        finally:
            ran_out.set()

    def slow_ended(invocation, end, reason=None, **kw):
        if end == "passed":
            # The report is being placed: the hold's wait runs out in this gap.
            placing.set()
            gap.append(ran_out.wait(PROC_WAIT_S))
        return ended(invocation, end, reason, **kw)

    monkeypatch.setattr(parent.invocations, "wait", wait_past_placing)
    monkeypatch.setattr(parent.invocations, "ended", slow_ended)

    def child():
        while parent.invocations.get("i9") is None:
            time.sleep(0.01)
        parent.invocations.accepted("i9")
        time.sleep(0.1)
        s = Session(parent.address, parent.session(), endpoint_dir=parent.dir)
        s.steer("Found: it", report="i9")
        s.close()

    threading.Thread(target=child, daemon=True).start()
    context = parent.prompt("hi", "composer")
    assert placing.is_set()
    assert gap == [True], "the hold's wait ran out while the report was being placed"
    assert context == "row text\n\nReport from sub:\nFound: it"
    assert _until(lambda: parent.invocations.state("i9") == {"state": ENDED,
                                                            "end": "passed"})


def _until(predicate, timeout_s=5.0):
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return predicate()
