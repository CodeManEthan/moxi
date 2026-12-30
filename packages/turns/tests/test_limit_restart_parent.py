"""A child whose time limit started again tells its parent, whose endpoint counts the
child's life bound again: through two real endpoints, what the child learns at its start,
when it tells, and a child that outlives its first limit and still has its report placed."""

from __future__ import annotations

import logging
import os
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
    told = told_renewals(ep)
    ep.steer("a new question", by="launcher", restart_limit=True)
    renewed = clock.now + LIFE_S
    # The child tells the parent as the steer is admitted and again as the harness takes
    # it. Only once both words are told does the clock move past the bound: a word that
    # came after the move would count the bound again from the moved clock.
    assert until(lambda: told() == 2 and not renewing())
    assert life_by(parent) == renewed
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


def renewing():
    """The threads now telling a parent that a time limit started again."""
    return [t for t in threading.enumerate() if t.name == "turns-endpoint-renew"]


def told_renewals(ep):
    """Count the times `ep` is asked to tell its parent that a steer started its time
    limit again; the count so far, called. Each ask has started the thread that tells, or
    left it one more word to send, by the time it is counted."""
    asks = []
    real = ep._renew_at_parent

    def counted(d):
        real(d)
        asks.append(d.id)

    ep._renew_at_parent = counted
    return lambda: len(asks)


def told(ep):
    """Every word `ep` sends its parent from here on, by invocation."""
    words = []
    real = ep.reporter.renew_life
    ep.reporter.renew_life = lambda invocation: words.append(invocation) or real(invocation)
    return words


def test_the_parent_is_told_at_the_admission_and_again_once_the_harness_took_the_steer(
        pair, clock):  # noqa: F811
    parent, _, child = pair
    ep, _ = child(harness=FakeHarness(auto_steer=False))
    words = told(ep)
    clock.now += 50
    d = ep.steer("a new question", by="launcher", restart_limit=True)
    assert until(lambda: life_by(parent) == clock.now + LIFE_S)
    assert until(lambda: not renewing()) and words == ["i1"]
    reply = ep.steer("a reply", by="reply")
    ep.on_steered(reply.id)
    assert not renewing() and words == ["i1"]
    clock.now += 20
    ep.on_steered(d.id)
    assert until(lambda: life_by(parent) == clock.now + LIFE_S)
    assert until(lambda: not renewing()) and words == ["i1", "i1"]


def test_a_harness_that_takes_the_steer_after_the_old_bound_still_has_its_child(
        pair, clock):  # noqa: F811
    parent, parent_harness, child = pair
    ep, _ = child(harness=FakeHarness(auto_steer=False))
    began = clock.now
    tick(parent, clock, 170)
    d = ep.steer("a new question", by="launcher", restart_limit=True)
    assert until(lambda: life_by(parent) == began + 170 + LIFE_S)
    tick(parent, clock, 130)                        # a tool call ran past the old bound
    assert ep._past_limit() is False
    ep.on_steered(d.id)
    assert until(lambda: life_by(parent) == began + 300 + LIFE_S)
    ep.reporter.hold("Found: the answer to both")
    assert ep.reporter.wait_verdict(10)
    assert until(lambda: ep.on_stop(StopFacts(turn_id="t1")) is None)
    assert until(lambda: parent.invocations.state("i1")["state"] == ENDED)
    assert parent.invocations.state("i1")["end"] == "passed"
    assert until(lambda: parent_harness.submitted)


def test_a_steer_told_and_then_not_taken_leaves_the_child_its_own_limit(pair, clock):  # noqa: F811
    parent, _, child = pair
    ep, _ = child(harness=FakeHarness(auto_steer=False))
    began = clock.now
    tick(parent, clock, 100)
    d = ep.steer("a new question", by="launcher", restart_limit=True)
    assert until(lambda: life_by(parent) == began + 100 + LIFE_S)
    ep.on_refused(d.id, "idle")
    tick(parent, clock, LIMIT_S - 100)
    assert ep._past_limit() is True
    assert ep.steer("another", by="launcher", restart_limit=True).early == Refused("idle")
    assert life_by(parent) == began + 100 + LIFE_S  # later than needed, and harmless
    ep.reporter.hold("Found: the first answer")
    assert ep.reporter.wait_verdict(10)
    assert until(lambda: ep.on_stop(StopFacts(turn_id="t1")) is None)
    assert until(lambda: parent.invocations.state("i1")["end"] == "passed")


def test_prompts_close_together_send_one_word_at_a_time_and_the_last_counts(
        pair, clock):  # noqa: F811
    parent, _, child = pair
    ep, _ = child(harness=FakeHarness(auto_steer=False))
    real, words, answer = ep.reporter.renew_life, [], threading.Event()

    def slow(invocation):
        words.append(invocation)
        assert answer.wait(10)
        return real(invocation)

    ep.reporter.renew_life = slow
    assert until(lambda: not renewing())
    clock.now += 50
    one = ep.steer("one", by="launcher", restart_limit=True)
    assert until(lambda: words)                     # the first word is in flight
    clock.now += 5
    two = ep.steer("two", by="launcher", restart_limit=True)
    ep.on_steered(one.id)
    ep.on_steered(two.id)
    assert len(renewing()) == 1 and words == ["i1"]
    answer.set()
    assert until(lambda: not renewing())
    assert words == ["i1", "i1"]                    # one more word for all three
    assert life_by(parent) == clock.now + LIFE_S


def test_an_older_word_left_unanswered_gives_way_to_the_newer(
        pair, clock, caplog, monkeypatch):  # noqa: F811
    parent, _, child = pair
    ep, _ = child(harness=FakeHarness(auto_steer=False))
    monkeypatch.setattr(endpoint_mod, "RENEW_FOR_S", 0)     # one try for each word
    caplog.set_level(logging.INFO, logger="moxi.turns")
    real, words, answer = ep.reporter.renew_life, [], threading.Event()

    def first_unanswered(invocation):
        words.append(invocation)
        if len(words) > 1:
            return real(invocation)
        assert answer.wait(10)
        return None

    ep.reporter.renew_life = first_unanswered
    clock.now += 50
    ep.steer("one", by="launcher", restart_limit=True)
    assert until(lambda: words)
    clock.now += 5
    ep.steer("two", by="launcher", restart_limit=True)
    answer.set()
    assert until(lambda: life_by(parent) == clock.now + LIFE_S)
    assert until(lambda: not renewing()) and len(words) == 2
    assert "was not told" not in caplog.text


def test_a_child_that_owes_nothing_by_the_time_the_steer_is_taken_tells_no_more(
        pair, clock):  # noqa: F811
    _, _, child = pair
    ep, _ = child(harness=FakeHarness(auto_steer=False))
    words = told(ep)
    d = ep.steer("a new question", by="launcher", restart_limit=True)
    assert until(lambda: words and not renewing())
    ep.reporter._s.state = "announced"
    ep.on_steered(d.id)
    assert until(lambda: not renewing()) and words == ["i1"]


def test_a_word_the_parent_takes_nothing_from_is_logged_while_a_report_is_owed(
        pair, clock, caplog):  # noqa: F811
    parent, _, child = pair
    ep, _ = child(harness=FakeHarness(auto_steer=False))
    bound = life_by(parent)
    parent.invocations.get("i1").ending = True      # its timer is ending it at its bound
    caplog.set_level(logging.INFO, logger="moxi.turns")
    clock.now += 50
    ep.steer("a new question", by="launcher", restart_limit=True)
    assert until(lambda: "moved no life bound" in caplog.text)
    assert life_by(parent) == bound
    assert until(lambda: not renewing())
    caplog.clear()

    def reported_meanwhile(invocation):
        ep.reporter._s.state = "announced"
        return {"taken": False, "state": ENDED, "end": "passed"}

    ep.reporter.renew_life = reported_meanwhile
    ep.steer("another", by="launcher", restart_limit=True)
    assert until(lambda: not ep.reporter.owes and not renewing())
    assert "run-limit.parent" not in caplog.text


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
    ep, _ = child(harness=FakeHarness(auto_steer=False))    # the admission's word alone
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
