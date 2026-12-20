"""A reporting child's wait at its Stop for the main agent's awaited reply
(`report.await_wait_ms`): how long it waits, what ends it at once, what never waits, and
the session's Stop bound every harness layer waits past."""

from __future__ import annotations

import os
import threading
import time

import moxi_turns as turns
from conftest import write_config
from fake_harness import FakeHarness
from moxi_turns import report as rp
from moxi_turns.results import StopFacts
from moxi_turns.run_limit import RUN_LIMIT_ENV, run_limit_stamp

#: The test config: a short stop handler wait and an await bound well past it.
SHORT = "[stop_handler]\nwait_ms = 300\n[report]\nawait_wait_ms = {await_ms}\n"
LIST = ("assumptions", "claims")
#: One tick of the coarsest clock the tests run on: Windows reads the monotonic clock in
#: steps of about 15.6 ms, so a wait a timer ends can read up to that much short of
#: the timer's delay.
TICK_S = 0.02


def fork(make_endpoint, turns_env, *, await_ms=1500, config=None, limit_s=0,
         harness=None, session_id="c-wait", **kw):
    """A child stamped with a caller duty that awaits `reply`, its first turn open."""
    write_config(turns_env, config if config is not None else SHORT.format(await_ms=await_ms))
    d = rp.Duty(child="sub", parent=None, invocation="i-wait", target="caller",
                **{"await_by": "reply", **kw})
    env = {**os.environ, rp.REPORT_ENV: d.stamp()}
    if limit_s:
        env[RUN_LIMIT_ENV] = run_limit_stamp(limit_s, 0)
    ep, harness = make_endpoint(harness, session_id=session_id, env=env)
    assert harness.start_turn() == "t1"
    return ep, harness


def timed_stop(ep, started=None):
    """The Stop's answer, and the seconds since `started` (the Stop's start by default)."""
    started = time.monotonic() if started is None else started
    reason = ep.on_stop(StopFacts(turn_id="t1"))
    return reason, time.monotonic() - started


def later(delay_s, act):
    timer = threading.Timer(delay_s, act)
    timer.start()
    return timer


def test_a_passing_report_waits_past_the_stop_wait_until_the_reply_comes(
        make_endpoint, turns_env):
    ep, _ = fork(make_endpoint, turns_env, await_ms=3000)
    ep.reporter.hold("Found: it")
    started = time.monotonic()
    timer = later(0.8, lambda: ep.steer("The main agent's reply: done", by="reply"))
    reason, took_s = timed_stop(ep, started)
    timer.join()
    assert took_s >= 0.8 - TICK_S > ep.stop_wait_s
    assert "The main agent's reply: done" in reason
    assert ep.on_stop(StopFacts(turn_id="t1")) is None


def test_with_no_reply_the_stop_refuses_once_at_the_await_bound_uncounted(
        make_endpoint, turns_env):
    ep, _ = fork(make_endpoint, turns_env, await_ms=1000, limit_s=180, tries=1)
    ep.reporter.hold("Found: it")
    for _ in range(2):
        reason, took_s = timed_stop(ep)
        assert reason == rp.AWAITING
        assert 1.0 <= took_s < 1.5
    assert ep.reporter.owes


def test_the_run_limit_ends_the_wait_and_as_is_accepts_with_a_handler_still_asked(
        make_endpoint, turns_env):
    ep, _ = fork(make_endpoint, turns_env, config="[report]\nawait_wait_ms = 10000\n",
                 limit_s=180, at_limit="as-is")
    ep.reporter.hold("Found: it")
    session = turns.find(session_id="c-wait")
    handler = session.handle_stops(lambda facts: "the handler holds it")
    started = time.monotonic()     # timed from the limit's setting, after the setup
    ep.ledger.open.started_at = time.time() - 178     # the limit comes in about 2 s
    try:
        reason, took_s = timed_stop(ep, started)
    finally:
        handler.close()
    assert 1.9 <= took_s < 3.0
    assert reason == "the handler holds it"
    assert not ep.reporter.owes


def test_a_copy_of_the_next_prompt_ends_the_wait_at_once_before_or_during_it(
        make_endpoint, turns_env):
    ep, _ = fork(make_endpoint, turns_env,
                 config="[report]\nawait_wait_ms = 10000\n")   # the stop wait at its default
    assert ep.stop_wait_s == 2.0
    ep.reporter.hold("Found: it")
    ep.steer("The person's next prompt: one", by="launcher-prompt")
    reason, took_s = timed_stop(ep)
    assert "The person's next prompt: one" in reason
    assert took_s < 1.0
    started = time.monotonic()
    timer = later(0.3, lambda: ep.steer("The person's next prompt: two",
                                        by="launcher-prompt"))
    reason, took_s = timed_stop(ep, started)
    timer.join()
    assert "The person's next prompt: two" in reason
    assert 0.3 - TICK_S <= took_s < 1.2


def test_a_report_the_check_refuses_gets_its_refusal_at_once_not_the_wait(
        make_endpoint, turns_env):
    ep, _ = fork(make_endpoint, turns_env, config="[report]\nawait_wait_ms = 10000\n",
                 checklist=LIST, limit_s=180)
    ep.reporter.hold("Found: it")
    reason, took_s = timed_stop(ep)
    assert reason.startswith("missing checklist heading")
    assert took_s < 1.0


def test_no_report_answers_at_once_and_a_held_one_then_waits(make_endpoint, turns_env):
    ep, _ = fork(make_endpoint, turns_env, await_ms=1500, limit_s=180)
    reason, took_s = timed_stop(ep)
    assert reason == rp.NOT_SENT
    assert took_s < 1.0
    ep.reporter.hold("Found: it")
    reason, took_s = timed_stop(ep)
    assert reason == rp.AWAITING
    assert took_s >= 1.5


def test_a_report_sent_during_the_wait_ends_it_and_is_the_one_decided(make_endpoint,
                                                                      turns_env):
    ep, _ = fork(make_endpoint, turns_env, await_ms=3000, limit_s=180, checklist=LIST)
    ep.reporter.hold("Found: it\nAssumptions:\n- none\nClaims:\n- none\n")
    timer = later(0.3, lambda: ep.reporter.hold("Found: it, redone"))
    reason, took_s = timed_stop(ep)
    timer.join()
    assert 0.25 <= took_s < 2.0          # woken by the newer report, not the 3 s bound
    assert reason.startswith("missing checklist heading")


_BOUNDS = iter(range(1, 100))


def bound(make_endpoint, turns_env, *, harness=None, config=None, limit_s=0, **kw):
    ep, _ = fork(make_endpoint, turns_env, harness=harness, config=config,
                 limit_s=limit_s, session_id=f"c-bound-{next(_BOUNDS)}", **kw)
    return ep.stop_bound_s


def test_the_stop_bound_is_long_only_for_a_fork_awaiting_a_reply_on_a_harness_that_steers(
        make_endpoint, turns_env):
    assert bound(make_endpoint, turns_env) == 1.8
    assert bound(make_endpoint, turns_env, limit_s=1) == 1.3
    capped = FakeHarness()
    capped.stop_ceiling_s = 2.0
    assert round(bound(make_endpoint, turns_env, harness=capped), 6) == 1.0
    assert bound(make_endpoint, turns_env, await_by=None) == 0.3
    no_steer = FakeHarness(can=("deliver", "only-if-idle", "stop-handler"))
    assert bound(make_endpoint, turns_env, harness=no_steer) == 0.3
    assert bound(make_endpoint, turns_env,
                 config="[stop_handler]\nwait_ms = 300\n[report]\nawait_wait_ms = 0\n") == 0.3
    assert bound(make_endpoint, turns_env,
                 config="[stop_handler]\nwait_ms = 300\n[report]\nawait_wait_ms = -5\n") == 0.3
    write_config(turns_env, SHORT.format(await_ms=1500))
    main, _ = make_endpoint(session_id="main-1")
    assert main.reporter is None
    assert main.stop_bound_s == main.stop_wait_s == 0.3
