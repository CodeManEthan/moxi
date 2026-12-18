"""A steer that starts a reporting child's time limit again: what it moves, what it leaves,
and how the earlier start comes back when the harness does not take it."""

from __future__ import annotations

import os
import sys
import time
from types import SimpleNamespace

import pytest

from fake_harness import FakeHarness
from moxi_turns import claude_leg as leg
from moxi_turns import endpoint as endpoint_mod
from moxi_turns import ledger as ledger_mod
from moxi_turns import report as rp
from moxi_turns import run_limit as rl
from moxi_turns.claude_endpoint import ClaudeHarness, guard_ask
from moxi_turns.client import Session
from moxi_turns.guards import Deny
from moxi_turns.pi_endpoint import PiHarness
from moxi_turns.results import Lost, Refused, Started

_POSIX = pytest.mark.skipif(sys.platform == "win32",
                            reason="moxi.ipc's named pipe client comes later")

LIMIT_S = 180


class Clock:
    """The wall clock turns reads, moved only by the test; every other name of `time` is
    the real module's."""

    def __init__(self):
        self.now = 1_000_000.0

    def time(self):
        return self.now

    def __getattr__(self, name):
        return getattr(time, name)


@pytest.fixture
def clock(monkeypatch):
    clock = Clock()
    monkeypatch.setattr(endpoint_mod, "time", clock)
    monkeypatch.setattr(ledger_mod, "time", clock)
    monkeypatch.setattr(rl, "_clock", clock.time)
    rl._reset()
    yield clock
    rl._reset()


def duty(**kw):
    return rp.Duty(**{"child": "sub", "parent": "p-none", "invocation": "i1", **kw})


def child(make_endpoint, *, d=None, limit_s=LIMIT_S, calls=0, harness=None, renews=True):
    """A reporting child's endpoint with its first turn open. `renews`: its parent takes
    the word that its life bound counts again."""
    env = {**os.environ, rp.REPORT_ENV: (d or duty()).stamp()}
    if limit_s or calls:
        env[rl.RUN_LIMIT_ENV] = rl.run_limit_stamp(limit_s, calls)
    ep, harness = make_endpoint(harness, session_id="c-restart", env=env)
    ep.parent_renews_life = renews
    harness.start_turn()
    return ep, harness


def until(check, timeout_s=10.0):
    deadline = time.monotonic() + timeout_s
    while not check() and time.monotonic() < deadline:
        time.sleep(0.01)
    return check()


def test_a_restarting_steer_gives_the_turn_its_whole_limit_again(make_endpoint, clock):
    ep, _ = child(make_endpoint)
    began = clock.now
    clock.now = began + 170
    d = ep.steer("a new question", by="launcher", restart_limit=True)
    assert d.early is None and d.limit_restarted is True
    assert ep.turn_started_at() == began            # the turn's own start stands
    assert ep.limit_started_at() == began + 170
    clock.now = began + 170 + LIMIT_S - 1
    assert ep._past_limit() is False
    assert ep.steer("a reply", by="reply").early is None
    clock.now += 1
    assert ep._past_limit() is True
    late = ep.steer("another question", by="launcher", restart_limit=True)
    assert late.early == Refused("idle") and late.limit_restarted is False
    assert ep._past_limit() is True


def test_every_restarting_steer_restarts_and_no_other_steer_does(make_endpoint, clock):
    ep, _ = child(make_endpoint)
    began = clock.now
    clock.now = began + 100
    assert ep.steer("the main agent's reply", by="reply").limit_restarted is None
    assert ep.limit_started_at() is None
    ep.steer("two", by="launcher", restart_limit=True)
    clock.now = began + 250
    ep.steer("three", by="launcher", restart_limit=True)
    assert ep.limit_started_at() == began + 250
    clock.now = began + 260
    ep.steer("an ask", by="launcher")
    assert ep.limit_started_at() == began + 250


def test_the_steer_says_the_limit_starts_again_and_for_how_long(make_endpoint, clock):
    ep, harness = child(make_endpoint)
    ep.steer("a new question", by="launcher", restart_limit=True)
    ep.steer("a reply", by="reply")
    assert until(lambda: len(harness.appended) == 2)
    line = rp.LIMIT_RESTARTED_LINE.format(seconds=LIMIT_S)
    assert harness.appended[0].text == f"a new question\n\n{line}"
    assert str(LIMIT_S) in line
    assert harness.appended[1].text == "a reply"


def test_with_the_calls_spent_the_seconds_restart_and_the_line_stays_out(make_endpoint, clock,
                                                                         marks):
    ep, harness = child(make_endpoint, calls=1)
    assert not isinstance(rl.admit(asked(ep)), Deny)        # the one call it has
    clock.now += 60
    d = ep.steer("a new question", by="launcher", restart_limit=True)
    assert d.limit_restarted is True and ep.limit_started_at() == clock.now
    assert until(lambda: harness.appended)
    assert harness.appended[0].text == "a new question"


@pytest.mark.parametrize("case", ["no-seconds", "caller", "parent-cannot", "guard-cannot",
                                  "no-duty", "reported"])
def test_where_the_limit_cannot_start_again_the_steer_goes_in_and_moves_nothing(
        make_endpoint, clock, case):
    harness = FakeHarness()
    if case == "guard-cannot":
        harness.guards_read_restarts = False
    if case == "no-duty":
        ep, _ = make_endpoint(harness, session_id="c-restart")
        harness.start_turn()
    else:
        ep, _ = child(
            make_endpoint, harness=harness, renews=case != "parent-cannot",
            limit_s=0 if case == "no-seconds" else LIMIT_S,
            calls=5 if case == "no-seconds" else 0,
            d=duty(target="caller", parent=None) if case == "caller" else None)
    if case == "reported":
        ep.reporter._s.state = "announced"
    clock.now += 60
    d = ep.steer("a new question", by="launcher", restart_limit=True)
    assert d.early is None and d.limit_restarted is False
    assert ep.limit_started_at() is None
    assert until(lambda: harness.appended)
    assert harness.appended[0].text == "a new question"


def refused(ep, d):
    ep.on_refused(d.id, "idle")
    assert d.started == Refused("idle")


def expired_word(ep, d):
    ep.on_refused(d.id, endpoint_mod.EXPIRED)


def lost(ep, d):
    ep.lost(d.id, "untied: no answer")
    assert isinstance(d.started, Lost)


def expired(ep, d):
    ep._expire(time.monotonic() + ep.pending_ttl_s + 1)
    assert isinstance(d.started, Lost)
    assert d.started.reason.startswith(endpoint_mod.EXPIRED)


def held(ep, d):
    ep.on_steer_held(d.id)


@pytest.mark.parametrize("turn_away", [refused, expired_word, lost, expired, held])
def test_a_restarting_steer_not_taken_brings_the_earlier_start_back(make_endpoint, clock,
                                                                    turn_away):
    ep, _ = child(make_endpoint, harness=FakeHarness(auto_steer=False))
    began = clock.now
    clock.now = began + 100
    d = ep.steer("a new question", by="launcher", restart_limit=True)
    assert ep.limit_started_at() == began + 100
    turn_away(ep, d)
    assert ep.limit_started_at() is None
    clock.now = began + LIMIT_S
    assert ep._past_limit() is True


def test_of_two_open_restarts_the_latest_still_standing_counts(make_endpoint, clock):
    ep, _ = child(make_endpoint, harness=FakeHarness(auto_steer=False))
    began = clock.now
    clock.now = began + 50
    one = ep.steer("one", by="launcher", restart_limit=True)
    clock.now = began + 90
    two = ep.steer("two", by="launcher", restart_limit=True)
    refused(ep, one)
    assert ep.limit_started_at() == began + 90
    refused(ep, two)
    assert ep.limit_started_at() is None
    clock.now = began + 100
    three = ep.steer("three", by="launcher", restart_limit=True)
    clock.now = began + 120
    four = ep.steer("four", by="launcher", restart_limit=True)
    refused(ep, four)
    assert ep.limit_started_at() == began + 100
    ep.on_steered(three.id)
    assert three.started == Started("t1")
    assert ep.limit_started_at() == began + 100


def test_a_steer_refused_after_its_turn_ended_leaves_the_next_turns_restart(make_endpoint,
                                                                            clock):
    harness = FakeHarness(auto_steer=False)
    ep, _ = child(make_endpoint, harness=harness)
    clock.now += 50
    one = ep.steer("one", by="launcher", restart_limit=True)
    harness.end_turn()
    assert ep.limit_started_at() is None            # the turn's end drops it
    harness.start_turn()
    assert ep.limit_started_at() is None
    clock.now += 50
    ep.steer("two", by="launcher", restart_limit=True)
    refused(ep, one)
    assert ep.limit_started_at() == clock.now


@pytest.fixture
def marks(monkeypatch, tmp_path):
    monkeypatch.setattr(rl, "store_dir", lambda harness, env=None: tmp_path / harness)
    monkeypatch.setattr(rl, "_warn_settings", lambda env: (80, ""))


def asked(ep, name="claude"):
    """A tool call as the Claude and Pi endpoints make it for the guards."""
    call, _, _ = guard_ask({"call": {"tool": "Read"}, "guards": []},
                           session_id="c-restart", record_path=None, env=ep.env,
                           launch_cwd=os.getcwd(), turn_started_at=ep.turn_started_at(),
                           limit_start=ep.limit_started_at, harness=name)
    return call


def test_the_guard_counts_from_the_restart_and_marks_nothing(make_endpoint, clock, marks):
    ep, _ = child(make_endpoint)
    began = clock.now
    clock.now = began + 170
    ep.steer("a new question", by="launcher", restart_limit=True)
    clock.now = began + 300
    call = asked(ep)
    assert call.turn_started_at == began and call.limit_started_at == began + 170
    assert rl.judge(call) is None and rl.admit(call) is None
    assert rl.run_limit_reached("claude", "c-restart") is False
    clock.now = began + 350
    assert rl.judge(asked(ep)) == Deny("run limit reached (1 calls, 180 s): finish now")
    assert rl.run_limit_reached("claude", "c-restart") is True


@pytest.mark.parametrize("name", ["claude", "pi"])
def test_each_harness_that_gives_the_turns_start_gives_the_restart_too(make_endpoint, clock,
                                                                       name):
    ep, _ = child(make_endpoint)
    calls = []

    class Guards:
        def ask(self, call, ids, step):
            calls.append(call)
            return SimpleNamespace(to_leg=dict)

    adapter = SimpleNamespace(endpoint=ep, record_path=None, cwd=os.getcwd(), guards=Guards())
    body = {"call": {"tool": "Read"}, "guards": []}
    clock.now += 60
    ep.steer("a new question", by="launcher", restart_limit=True)
    if name == "claude":
        ClaudeHarness._guard(adapter, body)
    else:
        PiHarness.handle(adapter, leg.PATH_GUARD, body)
    assert calls[0].limit_started_at == clock.now
    assert calls[0].turn_started_at == clock.now - 60
    clock.now += 60
    ep.steer("another", by="launcher", restart_limit=True)
    assert calls[0].limit_start() == clock.now
    assert ClaudeHarness.guards_read_restarts and PiHarness.guards_read_restarts


def test_a_call_asked_before_a_restart_and_judged_after_it_is_neither_refused_nor_marked(
        make_endpoint, clock, marks):
    ep, _ = child(make_endpoint)
    began = clock.now
    clock.now = began + LIMIT_S - 1
    call = asked(ep)
    assert call.limit_started_at is None
    ep.steer("a new question", by="launcher", restart_limit=True)
    clock.now = began + LIMIT_S + 5
    assert rl.judge(call) is None
    assert rl.admit(call) is None
    assert rl.run_limit_reached("claude", "c-restart") is False


@_POSIX
def test_the_wire_carries_the_option_and_says_whether_the_limit_restarted(make_endpoint,
                                                                          clock):
    ep, _ = child(make_endpoint)
    session = Session(ep.address, ep.session(), endpoint_dir=ep.dir)
    try:
        clock.now += 60
        assert session.steer("a reply", by="reply").limit_restarted is False
        assert ep.limit_started_at() is None
        assert session.steer("a new question", by="launcher",
                             restart_limit=True).limit_restarted is True
        assert ep.limit_started_at() == clock.now
        with pytest.raises(Exception, match="restart_limit"):
            session._hand("steer", {"text": "x", "restart_limit": "yes"}, None)
    finally:
        session.close()
