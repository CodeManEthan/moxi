"""What turns places or tells into a session as a delivery of its own (a report a hold
let go of hands in, a lost line, a held copy, a subagent child's report) is delivered
once: steered into the running turn, or, when the steer is refused `idle` or `loading`
because no turn runs, handed in as a turn of its own. A turn that ends between the
caller's look and its steer loses nothing, nothing is delivered twice, and the hand-in
runs with the endpoint's lock free."""

from __future__ import annotations

import logging
import sys
import threading

import pytest

from conftest import end_endpoint
from fake_harness import FakeHarness
from moxi_dev.testing import PROC_WAIT_S
from moxi_turns import held_copy
from moxi_turns.listeners import Listener, Registry
from moxi_turns.results import Fired

from test_report_kept import until

pytestmark = pytest.mark.skipif(sys.platform == "win32",
                                reason="moxi.ipc's named pipe client comes later")

#: What the prompt row fires, set by a test.
FIRED: list[Fired] = []

LOST = "[child sub's report did not arrive (child-gone): its endpoint went away]"
REPORT = "Report from sub:\nFound: it"
COPY = ("Report from sub:\n[turns: unchecked: sub's report was placed without its check "
        "settled: its check had not finished; its session ended]\nFound: it is in the notes")


def fire(event):
    return ["row text", *FIRED]


@pytest.fixture
def parent(make_endpoint):
    """A parent endpoint whose harness hands nothing in and confirms no steer on its
    own: the test reads every delivery and steer it was given, and says what became of
    each steer."""
    FIRED.clear()
    registry = Registry(listeners=(
        Listener("t", frozenset({"prompt"}), "test_delivered_once:fire"),))
    harness = FakeHarness(auto=False, auto_steer=False)
    ep, _ = make_endpoint(harness, registry=registry, session_id="p-once")
    ep.prompt_wait_s = 30.0
    return ep


def gone(ep, invocation):
    ep.invocations.ended(invocation, "child-gone", "its endpoint went away", by="endpoint")


# -- the callers: each sets up, then answers the act that hands its text in, and the text

def placed_released(ep, monkeypatch):
    """A report placed into a hold no wait asked for, handed in when the hold is let go."""
    FIRED.append(Fired("r1", "sub", "until-report", wait_s=10))
    _, later = ep.prompt("hi", "composer", hold_later=True)
    ep.invocations.accepted("r1")
    ep.place_report("r1", "Found: it", kind="steer")
    return lambda: ep.hold_release(later.id, "never-asked"), REPORT


def lost_released(ep, monkeypatch):
    """A lost end under a hold no wait asked for, told when the hold is let go."""
    FIRED.append(Fired("l1", "sub", "until-report", wait_s=10))
    _, later = ep.prompt("hi", "composer", hold_later=True)
    gone(ep, "l1")
    return lambda: ep.hold_release(later.id, "never-asked"), LOST


def lost_quiet_close(ep, monkeypatch):
    """A lost end under a waited hold let go mid-wait, told as the hold closes quietly."""
    FIRED.append(Fired("l2", "sub", "until-report", wait_s=10))
    _, later = ep.prompt("hi", "composer", hold_later=True)
    gone(ep, "l2")
    monkeypatch.setattr(ep, "_wait_hold",
                        lambda f, fired_at, bound, released:
                        ep.hold_release(later.id, "released"))
    return lambda: ep.hold_wait(later.id), LOST


def lost_ended(ep, monkeypatch):
    """A lost end with no hold, told as the invocation ends."""
    ep.register_child("l3", "sub")
    return lambda: gone(ep, "l3"), LOST


def copy_placed(ep, monkeypatch):
    """A held copy placed as a delivery of its own when its child goes."""
    ep.register_child("c1", "sub")
    held_copy.write({"invocation": "c1", "child": "sub", "parent": "p-once",
                     "session": "c-1", "count": 1, "text": "Found: it is in the notes",
                     "held_at": 0.0, "deliver_nothing_found": False, "verdict": None,
                     "reason": None, "check_ms": None, "cut_line": None})
    return lambda: gone(ep, "c1"), COPY


def child_report(ep, monkeypatch):
    """A subagent child's report its fork's check accepts as the fork ends, handed in as
    a delivery of its own."""
    ep.harness.can = ep.harness.can | {"fork"}
    ep.register_child("s1", "sub")
    d = ep.fork("do it", by="launcher", name="sub",
                report={"invocation": "s1", "child": "sub", "fields": [], "tries": 1})
    ep.invocations.launched("s1", d.id)
    until(lambda: ep.harness.forked)
    ep.fork_started(d.id, "a1")
    return lambda: ep.fork_ended(d.id, "Found: it"), REPORT


CALLERS = [placed_released, lost_released, lost_quiet_close, lost_ended, copy_placed,
           child_report]


def delivered(ep, text):
    """The deliveries (not steers) the endpoint recorded with `text`."""
    with ep._lock:
        return [d for d in ep._deliveries.values()
                if d.spec.kind == "deliver" and d.spec.text == text]


def handed_once(ep, text):
    """`text` was handed to the harness as a turn of its own, once, and never steered."""
    harness = ep.harness
    until(lambda: harness.submitted)
    assert [d.text for d in harness.submitted] == [text]
    assert len(delivered(ep, text)) == 1
    return True


def ending_before_steer(ep, monkeypatch):
    """The open turn starts ending just before the caller's steer runs."""
    steer = ep.steer

    def ending_first(*args, **kwargs):
        if ep.harness.open_turn is not None:
            ep.turn_ending(ep.harness.open_turn)
        return steer(*args, **kwargs)

    monkeypatch.setattr(ep, "steer", ending_first)


# -- a turn that ends between the look and the steer --------------------------------------

@pytest.mark.parametrize("caller", CALLERS)
def test_a_turn_ending_before_the_steer_gets_the_text_as_a_turn_of_its_own(
        parent, monkeypatch, caller):
    act, text = caller(parent, monkeypatch)
    parent.harness.start_turn()
    ending_before_steer(parent, monkeypatch)
    act()
    parent.harness.end_turn()
    assert handed_once(parent, text)
    assert parent.harness.appended == []


@pytest.mark.parametrize("reason", ["idle", "loading"])
@pytest.mark.parametrize("caller", CALLERS)
def test_a_steer_the_adapter_refuses_for_no_turn_is_handed_in_once(
        parent, monkeypatch, caller, reason):
    act, text = caller(parent, monkeypatch)
    harness = parent.harness
    harness.start_turn()
    act()
    until(lambda: harness.appended)
    (steered,) = harness.appended
    assert steered.text == text
    harness.end_turn()
    parent.on_refused(steered.id, reason)
    assert handed_once(parent, text)


def test_a_harness_that_cannot_steer_hands_the_text_in(make_endpoint, monkeypatch):
    harness = FakeHarness(("deliver", "only-if-idle", "stop-handler"), auto=False,
                          auto_steer=False)
    ep, _ = make_endpoint(harness, session_id="p-once")
    act, text = lost_ended(ep, monkeypatch)
    harness.start_turn()
    act()
    harness.end_turn()
    assert handed_once(ep, text)
    with ep._lock:
        assert [d for d in ep._deliveries.values() if d.spec.kind == "steer"] == []


# -- once ---------------------------------------------------------------------------------

def test_a_steer_refused_twice_is_handed_in_once(parent, monkeypatch):
    act, text = lost_ended(parent, monkeypatch)
    harness = parent.harness
    harness.start_turn()
    act()
    until(lambda: harness.appended)
    harness.end_turn()
    parent.on_refused(harness.appended[0].id, "idle")
    parent.on_refused(harness.appended[0].id, "loading")
    assert handed_once(parent, text)


def test_a_steer_the_harness_took_then_held_opens_one_turn_and_falls_back_to_nothing(
        parent, monkeypatch):
    act, text = lost_ended(parent, monkeypatch)
    harness = parent.harness
    harness.start_turn()
    act()
    until(lambda: harness.appended)
    (steered,) = harness.appended
    parent.on_steered(steered.id)
    parent.on_steer_held(steered.id)
    harness.end_turn()
    until(lambda: harness.submitted)
    assert [d.id for d in harness.submitted] == [steered.id]
    assert delivered(parent, text) == []


def test_a_steer_refused_gone_hands_nothing_in(parent):
    parent.harness.start_turn()
    end_endpoint(parent)
    how, d = parent._steer_else_deliver(LOST, by="turns")
    assert how == "steer" and d.early is not None and d.early.reason == "gone"
    assert delivered(parent, LOST) == []
    assert parent.harness.submitted == [] and parent.harness.appended == []


def test_a_steer_refused_for_another_reason_is_logged_and_not_handed_in(
        parent, monkeypatch, caplog):
    act, text = lost_ended(parent, monkeypatch)
    harness = parent.harness
    harness.start_turn()
    act()
    until(lambda: harness.appended)
    harness.end_turn()
    with caplog.at_level(logging.INFO, logger="moxi.turns.endpoint"):
        parent.on_refused(harness.appended[0].id, "draft")
    assert delivered(parent, text) == []
    lost = [r for r in caplog.records if "steer.hand-in-lost" in r.getMessage()]
    assert len(lost) == 1 and lost[0].levelno == logging.ERROR
    assert f"({len(text)} characters)" in lost[0].getMessage()


def test_a_fallback_is_logged_with_both_deliveries(parent, monkeypatch, caplog):
    act, text = lost_ended(parent, monkeypatch)
    harness = parent.harness
    harness.start_turn()
    act()
    until(lambda: harness.appended)
    (steered,) = harness.appended
    harness.end_turn()
    with caplog.at_level(logging.INFO, logger="moxi.turns.endpoint"):
        parent.on_refused(steered.id, "idle")
    (handed,) = delivered(parent, text)
    lines = [r.getMessage() for r in caplog.records if "steer.fell-back" in r.getMessage()]
    assert len(lines) == 1
    assert f"steer={steered.id}" in lines[0] and f"delivery={handed.id}" in lines[0]
    assert "reason=idle" in lines[0]


# -- no lock -------------------------------------------------------------------------------

def lock_free_at(ep, monkeypatch, *names):
    """Each call of the endpoint's methods `names` notes, under its name, whether another
    thread could take the endpoint's lock as it ran."""
    free: list[tuple[str, bool]] = []

    def probing(name, method):
        def probe_then_call(*args, **kwargs):
            box: list[bool] = []

            def probe():
                got = ep._lock.acquire(blocking=False)
                box.append(got)
                if got:
                    ep._lock.release()

            thread = threading.Thread(target=probe)
            thread.start()
            thread.join(PROC_WAIT_S)
            free.extend((name, got) for got in box)
            return method(*args, **kwargs)

        return probe_then_call

    for name in names:
        monkeypatch.setattr(ep, name, probing(name, getattr(ep, name)))
    return free


@pytest.mark.parametrize("caller", CALLERS)
def test_the_steer_and_its_fallback_for_a_refusal_at_once_run_with_the_lock_free(
        parent, monkeypatch, caller):
    act, text = caller(parent, monkeypatch)
    parent.harness.start_turn()
    ending_before_steer(parent, monkeypatch)
    free = lock_free_at(parent, monkeypatch, "steer", "deliver")
    act()
    parent.harness.end_turn()
    assert free == [("steer", True), ("deliver", True)]
    assert handed_once(parent, text)


@pytest.mark.parametrize("caller", CALLERS)
def test_the_steer_and_its_fallback_for_an_adapter_refusal_run_with_the_lock_free(
        parent, monkeypatch, caller):
    act, text = caller(parent, monkeypatch)
    harness = parent.harness
    free = lock_free_at(parent, monkeypatch, "steer", "deliver")
    harness.start_turn()
    act()
    until(lambda: harness.appended)
    harness.end_turn()
    parent.on_refused(harness.appended[0].id, "idle")
    assert free == [("steer", True), ("deliver", True)]
    assert handed_once(parent, text)
