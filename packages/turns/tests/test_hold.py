"""The hold: a prompt row's `Fired` answer, the wait until its invocation ends, the cap,
and a report placed into the held prompt by its invocation id."""

from __future__ import annotations

import sys
import threading
import time

import pytest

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

    def register_after_word(invocation, child, *, launch_s, lifetime):
        registered = register(invocation, child, launch_s=launch_s, lifetime=lifetime)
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
    assert len(told) == 1


def test_a_failed_report_under_an_open_hold_is_not_handed_in_again(parent, monkeypatch):
    told = []
    monkeypatch.setattr(parent, "deliver", lambda text, by=None: told.append(text))
    FIRED.append(Fired("i8", "sub", "until-report", wait_s=10))
    threading.Timer(0.2, lambda: parent.invocations.ended("i8", "failed", "no field",
                                                          by="child")).start()
    assert parent.prompt("hi", "composer").endswith("[child sub failed to report: no field]")
    assert told == []
