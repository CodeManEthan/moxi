"""A session's invocations: registration, the one end, flight, the bounds, a newer firing,
the watch on the child, the endpoint's end, and the three calls on the wire."""

from __future__ import annotations

import sys
import threading
import time

import pytest

import listener_targets
from moxi_turns import invocations as inv_mod
from moxi_turns.client import Session, TurnsError
from moxi_turns.invocations import ENDED, IN_FLIGHT, OPEN, UNKNOWN, Invocations
from moxi_turns.listeners import Listener, Registry
from moxi_turns.results import Gone

#: How long a test waits for something the endpoint does on a thread.
WAIT_S = 5.0


def _until(check, timeout=WAIT_S):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if check():
            return True
        time.sleep(0.01)
    return check()


@pytest.fixture
def made():
    """Invocations with a recorded `on_end`; closed at the test's end."""
    made = []

    def make(flight_s=10.0, **kw):
        told = []
        invs = Invocations(flight_s=flight_s, on_end=told.append, session=lambda: "s-1",
                           **kw)
        made.append(invs)
        return invs, told

    yield make
    for invs in made:
        invs.close("the test ended")


def test_the_first_end_of_an_open_invocation_is_its_end(made):
    invs, told = made()
    assert invs.register("i1", "sub", launch_s=30)
    assert invs.state("i1") == {"state": OPEN, "end": None}
    first = invs.ended("i1", "declined", "the builder declined", by="launcher")
    assert first == {"taken": True, "state": ENDED, "end": "declined"}
    again = invs.ended("i1", "launch-failed", "late", by="launcher")
    assert again == {"taken": False, "state": ENDED, "end": "declined"}
    assert [(i.id, i.end, i.reason, i.by) for i in told] == [
        ("i1", "declined", "the builder declined", "launcher")]


def test_an_end_or_an_acceptance_for_an_id_not_held_changes_nothing(made):
    invs, told = made()
    assert invs.ended("nope", "passed") == {"taken": False, "state": UNKNOWN, "end": None}
    assert invs.accepted("nope") == {"state": UNKNOWN, "end": None}
    assert invs.launched("nope", "launch-1")["taken"] is False
    assert told == []


def test_an_end_not_in_the_list_is_refused(made):
    invs, _ = made()
    invs.register("i1", "sub", launch_s=30)
    with pytest.raises(ValueError, match="not an end"):
        invs.ended("i1", "parent-gone")


@pytest.mark.parametrize("bad", ["", "a b", "x" * 129, 7, None])
def test_an_invocation_id_is_short_text_with_no_white_space(bad):
    with pytest.raises(ValueError):
        inv_mod.check_id(bad)


def test_in_flight_only_passed_or_undeliverable_ends_it(made):
    invs, told = made()
    invs.register("i1", "sub", launch_s=30)
    assert invs.accepted("i1") == {"state": IN_FLIGHT, "end": None}
    assert invs.accepted("i1") == {"state": IN_FLIGHT, "end": None}   # asked again
    for end in ("capped", "child-gone", "superseded", "failed", "nothing-found"):
        assert invs.ended("i1", end, by="x") == {"taken": False, "state": IN_FLIGHT,
                                                 "end": None}
    assert invs.ended("i1", "passed", by="endpoint")["taken"] is True
    assert told[0].end == "passed" and told[0].flew is True
    assert len(told) == 1


def test_an_acceptance_after_the_end_answers_that_end(made):
    invs, _ = made()
    invs.register("i1", "sub", launch_s=30)
    invs.ended("i1", "capped", by="endpoint")
    assert invs.accepted("i1") == {"state": ENDED, "end": "capped"}


def test_the_flight_bound_ends_it_undeliverable(made):
    invs, told = made(flight_s=0.2)
    invs.register("i1", "sub", launch_s=30)
    invs.accepted("i1")
    assert _until(lambda: told)
    assert (told[0].end, told[0].by, told[0].flew) == ("undeliverable", "endpoint", True)
    assert "flight bound" in told[0].reason


def test_no_word_within_the_launch_bound_ends_it_no_word(made):
    invs, told = made()
    invs.register("i1", "sub", launch_s=0.2)
    assert _until(lambda: told)
    assert (told[0].end, told[0].by) == ("no-word", "endpoint")


@pytest.mark.parametrize("word", ["launched", "accepted"])
def test_word_before_the_launch_bound_keeps_it_open(made, word):
    invs, told = made(flight_s=10)
    invs.register("i1", "sub", launch_s=0.2)
    if word == "launched":
        assert invs.launched("i1", "launch-1")["taken"] is True
    else:
        invs.accepted("i1")
    time.sleep(0.4)
    assert told == []
    assert invs.state("i1")["state"] in (OPEN, IN_FLIGHT)


def test_the_life_bound_starts_at_launched_and_caps_only_an_open_invocation(made):
    now = [100.0]
    invs, told = made(clock=lambda: now[0])

    def at(when):
        now[0] = when
        with invs._lock:
            invs._cond.notify_all()

    invs.register("i1", "sub", launch_s=1, life_s=0.2)
    at(100.15)
    invs.launched("i1", "launch-1")
    assert invs.get("i1").life_by == pytest.approx(100.35)
    # A marker whose launch bound runs out in the same pass of the timer: once it is
    # told, the timer has looked at i1 past 0.2 s from its register, and left it open.
    invs.register("m1", "other", launch_s=0.1)
    at(100.3)
    assert _until(lambda: told)
    assert [i.id for i in told] == ["m1"] and invs.state("i1")["state"] == OPEN
    at(100.4)
    assert _until(lambda: len(told) == 2)
    assert told[1].id == "i1"
    assert told[1].end == "capped" and "from launch" in told[1].reason

    invs.register("i2", "sub", launch_s=1, life_s=0.1)
    invs.launched("i2", "launch-2")
    invs.accepted("i2")
    invs.register("m2", "more", launch_s=0.5)
    at(101.4)
    assert _until(lambda: len(told) == 3)
    assert told[2].id == "m2" and invs.state("i2")["state"] == IN_FLIGHT


def test_a_renewed_life_bound_counts_its_whole_length_from_then(made):
    now = [100.0]
    invs, told = made(clock=lambda: now[0])
    invs.register("i1", "sub", launch_s=30, life_s=240)
    assert invs.renew_life("i1") == {"taken": False, "state": OPEN, "end": None}
    assert invs.get("i1").life_by is None           # not launched yet
    invs.launched("i1", "launch-1")
    now[0] = 270.0
    assert invs.renew_life("i1", check_only=True)["taken"] is False
    assert invs.get("i1").life_by == 340.0
    assert invs.renew_life("i1") == {"taken": True, "state": OPEN, "end": None}
    assert invs.get("i1").life_by == 510.0
    now[0] = 510.0
    with invs._lock:
        invs._cond.notify_all()
    assert _until(lambda: told)
    assert told[0].end == "capped" and "counted again" in told[0].reason


def test_renewing_changes_nothing_for_an_invocation_with_no_bound_to_move(made):
    invs, _ = made()
    assert invs.renew_life("i0") == {"taken": False, "state": UNKNOWN, "end": None}
    invs.register("i1", "sub", launch_s=30)
    invs.launched("i1", "launch-1")
    assert invs.renew_life("i1")["taken"] is False and invs.get("i1").life_by is None
    invs.register("i2", "other", launch_s=30, life_s=240)
    invs.launched("i2", "launch-2")
    bound = invs.get("i2").life_by
    invs.accepted("i2")
    assert invs.renew_life("i2") == {"taken": False, "state": IN_FLIGHT, "end": None}
    invs.ended("i2", "passed")
    assert invs.renew_life("i2") == {"taken": False, "state": ENDED, "end": "passed"}
    assert invs.get("i2").life_by == bound


def test_renewing_takes_nothing_while_the_passed_bound_is_ending_the_invocation(made):
    now = [100.0]
    ending, go = threading.Event(), threading.Event()

    def copy_step(invocation, end, reason, by):
        ending.set()
        go.wait(WAIT_S)
        return invs.ended(invocation, end, reason, by=by, settling=True)

    invs, told = made(clock=lambda: now[0], on_copy_end=copy_step)
    invs.register("i1", "sub", launch_s=30, life_s=240)
    invs.launched("i1", "launch-1")
    now[0] = 340.0
    with invs._lock:
        invs._cond.notify_all()
    assert ending.wait(WAIT_S)
    try:
        assert invs.renew_life("i1") == {"taken": False, "state": OPEN, "end": None}
        assert invs.get("i1").life_by == 340.0
    finally:
        go.set()
    assert _until(lambda: told)
    assert told[0].end == "capped" and "from launch" in told[0].reason


def test_a_newer_firing_supersedes_an_open_one_of_the_same_child(made):
    invs, told = made()
    invs.register("i1", "sub", launch_s=30)
    invs.register("other", "checker", launch_s=30)
    invs.register("i2", "sub", launch_s=30)
    assert [(i.id, i.end) for i in told] == [("i1", "superseded")]
    assert "i2" in told[0].reason
    assert invs.state("other")["state"] == OPEN
    assert invs.state("i2")["state"] == OPEN


def test_a_newer_firing_leaves_an_earlier_report_in_flight_to_its_flight(made):
    invs, told = made()
    invs.register("i1", "sub", launch_s=30)
    invs.accepted("i1")
    invs.register("i2", "sub", launch_s=30)
    assert told == []
    assert invs.ended("i1", "passed")["taken"] is True
    assert invs.state("i2")["state"] == OPEN


def test_a_child_living_with_its_parent_is_not_superseded(made):
    invs, told = made()
    invs.register("i1", "sub", launch_s=30, lifetime="with-parent")
    invs.register("i2", "sub", launch_s=30, lifetime="with-parent")
    assert told == []


@pytest.mark.parametrize("accepted", [False, True], ids=["open", "in-flight"])
def test_keep_open_registers_nothing_while_the_child_owes_its_report(made, accepted):
    invs, told = made()
    invs.register("i1", "sub", launch_s=30)
    if accepted:
        invs.accepted("i1")
    assert invs.register("i2", "sub", launch_s=30, keep_open=True) == "i1"
    assert told == [] and invs.get("i2") is None
    assert invs.state("i1")["state"] == (IN_FLIGHT if accepted else OPEN)
    assert invs.state("i2") == {"state": UNKNOWN, "end": None}


def test_keep_open_answers_the_newest_owed_invocation_and_registers_once_none_is(made):
    invs, told = made()
    invs.register("i1", "sub", launch_s=30)
    invs.accepted("i1")
    invs.register("i2", "sub", launch_s=30)
    invs.register("other", "checker", launch_s=30)
    assert invs.register("i3", "sub", launch_s=30, keep_open=True) == "i2"
    invs.ended("i1", "passed")
    invs.ended("i2", "declined")
    told.clear()
    assert invs.register("i3", "sub", launch_s=30, keep_open=True) is True
    assert told == [] and invs.state("i3")["state"] == OPEN
    assert invs.state("other")["state"] == OPEN


def test_keep_open_is_ignored_for_a_child_living_with_its_parent(made):
    invs, told = made()
    invs.register("i1", "sub", launch_s=30, lifetime="with-parent")
    assert invs.register("i2", "sub", launch_s=30, lifetime="with-parent",
                         keep_open=True) is True
    assert told == []


def test_an_id_registered_twice_changes_nothing(made):
    invs, told = made()
    assert invs.register("i1", "sub", launch_s=30)
    assert not invs.register("i1", "sub", launch_s=30)
    assert told == []


def test_launched_after_the_end_is_not_taken_and_names_the_end(made):
    invs, _ = made()
    invs.register("i1", "sub", launch_s=30)
    invs.ended("i1", "superseded", by="endpoint")
    assert invs.launched("i1", "launch-1") == {"taken": False, "state": ENDED,
                                         "end": "superseded"}
    invs.register("i2", "sub", launch_s=30)
    assert invs.launched("i2", "launch-2")["taken"] is True
    assert invs.launched("i2", "launch-2")["taken"] is False


def test_the_endpoints_end_logs_parent_gone_and_tells_no_end(made, caplog):
    invs, told = made()
    invs.register("i1", "sub", launch_s=30)
    invs.register("i2", "checker", launch_s=30)
    invs.accepted("i2")
    with caplog.at_level("INFO", logger="moxi.turns.invocations"):
        invs.close("the session ended")
    assert told == []
    assert invs.state("i1") == {"state": ENDED, "end": "parent-gone"}
    assert invs.state("i2") == {"state": ENDED, "end": "parent-gone"}
    logged = [r.getMessage() for r in caplog.records]
    assert sum("invocation.ended" in m and "end=parent-gone" in m for m in logged) == 2
    assert any("in_flight=True" in m for m in logged)
    assert not invs.register("i3", "sub", launch_s=30)


def test_each_end_is_logged_with_who_sent_it(made, caplog):
    invs, _ = made()
    invs.register("i1", "sub", launch_s=30)
    with caplog.at_level("INFO", logger="moxi.turns.invocations"):
        invs.ended("i1", "failed", "the last try", by="child")
        invs.ended("i1", "passed", by="child")
    messages = [r.getMessage() for r in caplog.records]
    assert any("invocation.ended" in m and "end=failed" in m and "by=child" in m
               and "the last try" in m for m in messages)
    assert any("invocation.duplicate" in m and "end=passed" in m for m in messages)


def test_wait_returns_at_the_end(made):
    invs, _ = made()
    invs.register("i1", "sub", launch_s=30)
    threading.Timer(0.1, invs.ended, ("i1", "declined")).start()
    assert invs.wait("i1", WAIT_S) == {"state": ENDED, "end": "declined"}
    assert invs.wait("nope", 0) == {"state": UNKNOWN, "end": None}


# -- the watch on the child -----------------------------------------------------------


class FakeWatch:
    def __init__(self):
        self.events = []
        self.shut = threading.Event()
        self._gone = threading.Event()

    def go(self, reason="the session ended"):
        self.events.append(Gone(reason))
        self._gone.set()

    def __iter__(self):
        while not (self._gone.is_set() or self.shut.is_set()):
            time.sleep(0.01)
        yield from list(self.events)

    def close(self):
        self.shut.set()


class FakeChild:
    def __init__(self, watch):
        self._watch = watch

    def watch(self):
        return self._watch

    def close(self):
        pass


def test_the_childs_gone_ends_it_child_gone(made):
    watch = FakeWatch()
    asked = []

    def find(session_id):
        asked.append(session_id)
        return FakeChild(watch) if len(asked) >= 2 else None

    invs, told = made(find=find)
    invs.register("i1", "sub", launch_s=30)
    invs.launched("i1", "launch-1", session_id="child-s")
    assert _until(lambda: len(asked) >= 2)
    watch.go("the child ended")
    assert _until(lambda: told)
    assert (told[0].end, told[0].reason, told[0].by) == ("child-gone", "the child ended",
                                                         "endpoint")
    assert set(asked) == {"child-s"}


def test_the_watch_closes_when_the_invocation_ends_first(made):
    watch = FakeWatch()
    invs, told = made(find=lambda sid: FakeChild(watch))
    invs.register("i1", "sub", launch_s=30)
    invs.launched("i1", "launch-1", session_id="child-s")
    assert _until(lambda: "i1" in invs._watches)
    invs.accepted("i1")
    invs.ended("i1", "passed", by="endpoint")
    assert watch.shut.wait(WAIT_S)
    time.sleep(0.1)
    assert [i.end for i in told] == ["passed"]


def test_a_child_endpoint_that_never_comes_up_ends_it_child_gone(made):
    invs, told = made(find=lambda sid: None)
    invs.register("i1", "sub", launch_s=0.3)
    invs.launched("i1", "launch-1", session_id="child-s")
    assert _until(lambda: told)
    assert told[0].end == "child-gone" and "never came up" in told[0].reason


def test_a_life_bound_does_not_extend_the_search_for_the_childs_endpoint(made):
    """A missing endpoint ends at the launch bound, even when a life bound is set."""
    invs, told = made(find=lambda sid: None)
    invs.register("i1", "sub", launch_s=0.3, life_s=30)
    begun = time.monotonic()
    invs.launched("i1", "launch-1", session_id="child-s")
    assert _until(lambda: told)
    assert told[0].end == "child-gone" and "never came up" in told[0].reason
    assert time.monotonic() - begun < 2


# -- through the endpoint ---------------------------------------------------------------

_POSIX = pytest.mark.skipif(sys.platform == "win32",
                            reason="moxi.ipc's named pipe client comes later")


@pytest.fixture
def parent(make_endpoint):
    listener_targets.INVOCATIONS.clear()
    registry = Registry(listeners=(Listener("t", frozenset({"invocation"}),
                                            "listener_targets:invocation"),))
    ep, _ = make_endpoint(registry=registry)
    session = Session(ep.address, ep.session(), endpoint_dir=ep.dir)
    yield ep, session
    session.close()


@_POSIX
def test_the_calls_on_the_wire_and_the_invocation_event(parent):
    ep, session = parent
    assert ep.flight_s == 10.0
    ep.invocations.register("i1", "sub", launch_s=30)
    assert session.invocation("i1") == {"state": OPEN, "end": None}
    assert session.launched("i1", "launch-1") == {"taken": True, "state": OPEN, "end": None}
    assert session.report_accepted("i1") == {"state": IN_FLIGHT, "end": None}
    assert session.invocation("i1") == {"state": IN_FLIGHT, "end": None}
    assert session.report_ended("i1", "capped", by="hold")["taken"] is False
    answer = session.report_ended("i1", "passed", "placed", by="child")
    assert answer == {"taken": True, "state": ENDED, "end": "passed"}
    assert session.report_accepted("i1") == {"state": ENDED, "end": "passed"}
    assert session.report_accepted("unknown-id")["state"] == UNKNOWN
    assert session.invocation("i1") == {"state": ENDED, "end": "passed"}
    assert session.invocation("unknown-id") == {"state": UNKNOWN, "end": None}
    assert _until(lambda: listener_targets.INVOCATIONS)
    assert listener_targets.INVOCATIONS == [("i1", "sub", "passed", "placed")]


@_POSIX
def test_a_registration_on_the_wire_keeps_an_owed_invocation_open(parent):
    ep, session = parent
    assert session.register_invocation("i1", "sub", launch_s=30)["state"] == OPEN
    answer = session.register_invocation("i2", "sub", launch_s=30, keep_open=True)
    assert answer == {"state": inv_mod.OWED, "invocation": "i1"}
    assert session.invocation("i1") == {"state": OPEN, "end": None}
    assert session.invocation("i2") == {"state": UNKNOWN, "end": None}
    assert session.register_invocation("i3", "sub", launch_s=30)["state"] == OPEN
    assert session.invocation("i1") == {"state": ENDED, "end": "superseded"}


@_POSIX
def test_the_wire_refuses_a_keep_open_that_is_not_true_or_false(parent):
    _ep, session = parent
    with pytest.raises(TurnsError) as caught:
        session._invocation_call("invocation.register",
                                 {"invocation": "i1", "child": "sub", "keep_open": "yes"})
    assert caught.value.code == -32602


@_POSIX
@pytest.mark.parametrize("params", [{"invocation": "i1", "end": "nonsense"},
                                    {"invocation": "", "end": "passed"},
                                    {"invocation": "i1", "end": "passed", "reason": 3}])
def test_the_wire_refuses_bad_params(parent, params):
    ep, session = parent
    ep.invocations.register("i1", "sub", launch_s=30)
    with pytest.raises(TurnsError) as caught:
        session._invocation_call("report.ended", params)
    assert caught.value.code == -32602


@_POSIX
def test_the_flight_bound_is_turns_setting(turns_env, make_endpoint):
    from conftest import write_config
    write_config(turns_env, "[report]\nflight_s = 3\n")
    ep, _ = make_endpoint()
    assert ep.flight_s == 3.0 and ep.invocations.flight_s == 3.0


@_POSIX
def test_the_endpoints_end_ends_its_invocations(make_endpoint):
    from conftest import end_endpoint
    ep, _ = make_endpoint()
    ep.invocations.register("i1", "sub", launch_s=30)
    end_endpoint(ep)
    assert ep.invocations.state("i1") == {"state": ENDED, "end": "parent-gone"}
