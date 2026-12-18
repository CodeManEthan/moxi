"""A child whose time limit started again tells its parent, whose endpoint counts the
child's life bound again: through two real endpoints, what the child learns at its start,
when it tells, and a child that outlives its first limit and still has its report placed."""

from __future__ import annotations

import logging
import os
import sys
import threading

import pytest

from conftest import write_config
from fake_harness import FakeHarness
from moxi_turns import endpoint as endpoint_mod
from moxi_turns import report as rp
from moxi_turns import run_limit as rl
from moxi_turns.client import Session, TurnsError
from moxi_turns.invocations import ENDED, OPEN
from moxi_turns.results import Refused, StopFacts

from test_limit_restart import LIMIT_S, clock, duty, until  # noqa: F401

pytestmark = pytest.mark.skipif(sys.platform == "win32",
                                reason="moxi.ipc's named pipe client comes later")

#: The child's whole life bound: its limit and the time its report gets past it.
LIFE_S = LIMIT_S + 60
METHOD = "invocation.renew_life"


class Wall:
    """The route a child's report takes: posted to the parent's endpoint, as comms does."""

    def __init__(self, parent):
        self.parent = parent

    def claim(self, grant):
        return f"cred-{grant}"

    def deliver(self, claim, invocation, text):
        session = Session(self.parent.address, self.parent.session(),
                          endpoint_dir=self.parent.dir)
        try:
            session.deliver(text, report=invocation)
        finally:
            session.close()


@pytest.fixture
def pair(make_endpoint, turns_env, monkeypatch, clock):  # noqa: F811
    """A parent holding invocation i1, launched with a life bound on the test's clock, and
    a function making its child, stamped with the limit, its first turn open."""
    write_config(turns_env, "[stop_handler]\nwait_ms = 600\n")
    monkeypatch.setattr(endpoint_mod, "RENEW_STEP_S", 0.02)
    monkeypatch.setattr(endpoint_mod, "RENEW_FOR_S", 0.2)
    parent, parent_harness = make_endpoint(session_id="p-restart")
    parent.invocations._clock = clock.time
    monkeypatch.setattr(rp, "route", lambda name="session", entries=None: Wall(parent))
    parent.register_child("i1", "sub", launch_s=30, life_s=LIFE_S)
    parent.invocations.launched("i1", "launch-1")

    def child(*, harness=None, knows=True, **kw):
        d = duty(parent="p-restart", grant="g1", at_limit="as-is", **kw)
        env = {**os.environ, rp.REPORT_ENV: d.stamp(),
               rl.RUN_LIMIT_ENV: rl.run_limit_stamp(LIMIT_S, 0)}
        ep, harness = make_endpoint(harness, session_id="c-restart", env=env)
        assert until(lambda: ep.parent_renews_life) is knows if knows else True
        harness.start_turn()
        return ep, harness

    return parent, parent_harness, child


def life_by(parent):
    return parent.invocations.get("i1").life_by


def tick(parent, clock, seconds):  # noqa: F811
    """Move the clock and let the parent's bounds read it."""
    clock.now += seconds
    with parent.invocations._lock:
        parent.invocations._cond.notify_all()


def test_a_child_past_its_first_limit_sends_its_report_and_it_is_placed(pair, clock):  # noqa: F811
    parent, parent_harness, child = pair
    ep, _ = child()
    began = clock.now
    tick(parent, clock, 170)
    d = ep.steer("a new question", by="launcher", restart_limit=True)
    assert d.limit_restarted is True
    assert until(lambda: life_by(parent) == began + 170 + LIFE_S)
    tick(parent, clock, 130)                        # 300 s: past the old limit and bound
    assert parent.invocations.state("i1")["state"] == OPEN
    assert ep.steer("the main agent's reply", by="reply").early is None
    ep.reporter.hold("Found: the answer to both")
    assert ep.reporter.wait_verdict(10)
    assert until(lambda: ep.on_stop(StopFacts(turn_id="t1")) is None)
    assert until(lambda: parent.invocations.state("i1")["state"] == ENDED)
    assert parent.invocations.state("i1")["end"] == "passed"
    assert until(lambda: parent_harness.submitted)
    assert parent_harness.submitted[0].text == "Found: the answer to both"
    assert "passed" in [r["outcome"] for r in rp.outcomes("p-restart")]


def test_the_renewed_bound_still_ends_a_child_that_never_reports(pair, clock):  # noqa: F811
    parent, _, child = pair
    ep, _ = child()
    tick(parent, clock, 100)
    ep.steer("a new question", by="launcher", restart_limit=True)
    renewed = clock.now + LIFE_S
    assert until(lambda: life_by(parent) == renewed)
    tick(parent, clock, LIFE_S)
    assert until(lambda: parent.invocations.state("i1")["end"] == "capped")
    assert "counted again" in parent.invocations.get("i1").reason


@pytest.mark.parametrize("why", ["older", "unreachable"])
def test_with_a_parent_that_cannot_take_the_word_the_child_runs_as_before(
        pair, clock, monkeypatch, why):  # noqa: F811
    parent, _, child = pair
    asked = threading.Event()
    if why == "older":
        methods = parent._rpc._methods
        del methods[METHOD]
        real = rp.Reporter.parent_renews_life

        def asking(self):
            answer = real(self)
            assert answer is False
            asked.set()
            return answer
    else:
        def asking(self):
            asked.set()
            return None
    monkeypatch.setattr(rp.Reporter, "parent_renews_life", asking)
    bound = life_by(parent)
    ep, harness = child(knows=False)
    assert asked.wait(10)
    clock.now += 100
    d = ep.steer("a new question", by="launcher", restart_limit=True)
    assert d.early is None and d.limit_restarted is False
    assert until(lambda: harness.appended)
    assert harness.appended[0].text == "a new question"
    assert ep.limit_started_at() is None and ep.parent_renews_life is False
    clock.now += 80
    assert ep.steer("another", by="launcher", restart_limit=True).early == Refused("idle")
    assert life_by(parent) == bound


def test_the_parent_is_told_once_the_harness_took_the_steer(pair, clock):  # noqa: F811
    parent, _, child = pair
    ep, _ = child(harness=FakeHarness(auto_steer=False))
    bound = life_by(parent)
    clock.now += 50
    told = []
    real = ep.reporter.renew_life
    ep.reporter.renew_life = lambda invocation: told.append(invocation) or real(invocation)
    one = ep.steer("one", by="launcher", restart_limit=True)
    two = ep.steer("two", by="launcher", restart_limit=True)
    reply = ep.steer("a reply", by="reply")
    ep.on_refused(one.id, "idle")
    ep.on_steered(reply.id)
    assert life_by(parent) == bound and told == []
    ep.on_steered(two.id)
    assert until(lambda: life_by(parent) == clock.now + LIFE_S)
    assert told == ["i1"]


def test_a_steer_held_at_the_turns_end_opens_a_turn_with_its_own_start(pair, clock):  # noqa: F811
    parent, _, child = pair
    harness = FakeHarness(auto_steer=False)
    ep, _ = child(harness=harness)
    clock.now += 50
    d = ep.steer("a new question", by="launcher", restart_limit=True)
    ep.on_steered(d.id)
    assert until(lambda: life_by(parent) == clock.now + LIFE_S)
    clock.now += 20
    ep.on_steer_held(d.id)                          # the harness says so before the end
    harness.end_turn()
    assert until(lambda: harness.open_turn == "t2")
    assert ep.turn_started_at() == clock.now and ep.limit_started_at() is None
    assert until(lambda: life_by(parent) == clock.now + LIFE_S)


def test_a_word_the_parent_does_not_answer_is_sent_again_then_logged(pair, clock, caplog):  # noqa: F811
    parent, _, child = pair
    ep, _ = child()
    find, tries = ep.reporter._parent, []

    def flaky():
        tries.append(1)
        return None if len(tries) < 3 else find()

    ep.reporter._parent = flaky
    clock.now += 50
    ep.steer("a new question", by="launcher", restart_limit=True)
    assert until(lambda: life_by(parent) == clock.now + LIFE_S)
    assert len(tries) == 3
    ep.reporter._parent = lambda: None
    caplog.set_level(logging.WARNING, logger="moxi.turns")
    ep.steer("another", by="launcher", restart_limit=True)
    assert until(lambda: "was not told" in caplog.text)


def test_a_word_that_lands_after_the_parent_ended_the_child_changes_nothing_and_is_logged(
        pair, clock, caplog):  # noqa: F811
    parent, _, child = pair
    ep, _ = child()
    parent.invocations.ended("i1", "capped", "its life bound passed", by="endpoint")
    caplog.set_level(logging.WARNING, logger="moxi.turns")
    ep.steer("a new question", by="launcher", restart_limit=True)
    assert until(lambda: "had ended capped" in caplog.text)
    assert parent.invocations.state("i1") == {"state": ENDED, "end": "capped"}


def test_the_call_on_the_wire_and_its_check_only_form(pair, clock):  # noqa: F811
    parent, _, _ = pair
    session = Session(parent.address, parent.session(), endpoint_dir=parent.dir)
    try:
        bound = life_by(parent)
        clock.now += 10
        assert session.renew_life("i1", check_only=True) == {
            "taken": False, "state": OPEN, "end": None}
        assert life_by(parent) == bound
        assert session.renew_life("i1") == {"taken": True, "state": OPEN, "end": None}
        assert life_by(parent) == bound + 10
        with pytest.raises(TurnsError) as caught:
            session._invocation_call(METHOD, {"invocation": "i1", "check_only": "yes"})
        assert caught.value.code == -32602
    finally:
        session.close()
