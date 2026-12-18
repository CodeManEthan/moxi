"""What a reporting child is told about the person's next prompt: the answer to the first
report handed in after a steer carried one, and the Stop's quote of one it had not seen."""

from __future__ import annotations

import sys

import pytest

from fake_harness import FakeHarness
from moxi_turns import report as rp
from moxi_turns import run_limit as rl
from moxi_turns.client import Session
from moxi_turns.guards import Deny
from moxi_turns.results import StopFacts

from test_limit_restart import (  # noqa: F401
    LIMIT_S, asked, child, clock, expired, expired_word, held, lost, marks, refused)

PROMPT = "The person's next prompt: is it merged?"
#: The answer to a report handed in after a prompt, up to what ends the turn.
SEARCH_FIRST = ("report held: the check runs when you stop. The person's next prompt "
                "reached you while you worked. If you have not searched for it, do that now "
                "and send a new report; else ")
#: What a quote of a prompt adds, with a report held and with none.
QUOTED = ("The person's next prompt is among these. If you have not searched for it, do "
          "that now and send a new report; else stop again.")
QUOTED_NO_REPORT = ("The person's next prompt is among these. If you have not searched for "
                    "it, do that before you report.")


@pytest.fixture
def fork(make_endpoint, clock):  # noqa: F811
    """A function making a reporting child whose steers wait for the test's word."""
    def make(**kw):
        ep, _ = child(make_endpoint, harness=FakeHarness(auto_steer=False), **kw)
        return ep
    return make


def prompt(ep, text=PROMPT, *, taken=True):
    d = ep.steer(text, by="launcher", restart_limit=True)
    assert d.early is None
    if taken:
        ep.on_steered(d.id)
    return d


def hand_in(ep, text="Found: it"):
    answer = ep.hold_report(text)
    assert ep.reporter.wait_verdict(10)
    return answer


def stop(ep):
    return ep.on_stop(StopFacts(turn_id="t1"))


@pytest.mark.parametrize("one_word, end", [(False, "stop now."), (True, "end with one word.")])
def test_the_first_report_after_a_prompt_is_told_to_search_and_the_next_is_not(
        fork, one_word, end):
    ep = fork()
    usual = rp.HELD
    if one_word:
        ep.reporter.end_in_one_word()
        usual = rp.HELD_ONE_WORD
    prompt(ep)
    assert hand_in(ep) == SEARCH_FIRST + end
    assert hand_in(ep, "Found: both") == usual
    assert stop(ep) is None                         # the child had seen it: nothing to quote


def test_each_prompt_has_its_own_first_report(fork):
    ep = fork()
    assert hand_in(ep) == rp.HELD
    prompt(ep)
    assert hand_in(ep).startswith(SEARCH_FIRST)
    prompt(ep, "another")
    prompt(ep, "and another")
    assert hand_in(ep).startswith(SEARCH_FIRST)
    assert hand_in(ep) == rp.HELD


def test_a_prompt_on_its_way_as_the_report_is_handed_in_is_answered_and_quoted(fork):
    ep = fork()
    d = prompt(ep, taken=False)
    assert hand_in(ep).startswith(SEARCH_FIRST)
    ep.on_steered(d.id)
    reason = stop(ep)
    assert f"- from launcher: {PROMPT}\n" in reason and reason.endswith(QUOTED)
    assert "[turns:" not in reason                  # the line about the time is past
    assert stop(ep) is None


def test_a_prompt_after_the_report_is_quoted_once_and_the_new_report_answered(fork):
    ep = fork()
    assert hand_in(ep) == rp.HELD
    prompt(ep)
    reason = stop(ep)
    assert reason.startswith("these reached you after your report was kept")
    assert reason.endswith(QUOTED)
    assert hand_in(ep, "Found: both").startswith(SEARCH_FIRST)
    assert stop(ep) is None


def test_a_stop_with_no_report_quotes_a_prompt_to_search_before_reporting(fork):
    ep = fork()
    prompt(ep)
    assert stop(ep).endswith(QUOTED_NO_REPORT)
    assert stop(ep) == rp.NOT_SENT


def test_no_other_steer_changes_the_answer_or_the_quote(fork):
    ep = fork()
    ep.on_steered(ep.steer("the main agent's reply", by="reply").id)
    assert hand_in(ep) == rp.HELD
    ep.on_steered(ep.steer("an ask", by="launcher").id)
    assert stop(ep).endswith("- from launcher: an ask")


@pytest.mark.parametrize("kw", [{"renews": False}, {"limit_s": 0}], ids=["parent", "no-limit"])
def test_the_answers_hold_where_the_time_limit_does_not_start_again(fork, kw):
    ep = fork(**kw)
    d = prompt(ep)
    assert d.limit_restarted is False
    assert hand_in(ep).startswith(SEARCH_FIRST)
    prompt(ep)
    assert stop(ep).endswith(QUOTED)


@pytest.mark.parametrize("renews", [True, False])
@pytest.mark.parametrize("turn_away", [refused, expired_word, lost, expired, held])
def test_a_prompt_the_harness_did_not_take_is_quoted_as_any_steer(fork, turn_away, renews):
    ep = fork(renews=renews)
    turn_away(ep, prompt(ep, taken=False))
    assert hand_in(ep) == rp.HELD
    assert stop(ep).endswith(f"- from launcher: {PROMPT}")


def test_one_prompt_not_taken_leaves_the_other_standing(fork):
    ep = fork()
    one = prompt(ep, "one", taken=False)
    prompt(ep, "two")
    refused(ep, one)
    assert hand_in(ep).startswith(SEARCH_FIRST)


def test_past_the_limit_neither_asks_for_a_search(fork, clock):  # noqa: F811
    ep = fork()
    prompt(ep, taken=False)
    clock.now += LIMIT_S
    assert hand_in(ep) == rp.HELD
    assert stop(ep).endswith(f"- from launcher: {PROMPT}")


def test_with_the_calls_spent_neither_asks_for_a_search(fork, marks):  # noqa: F811
    ep = fork(calls=1)
    assert not isinstance(rl.admit(asked(ep)), Deny)        # the one call it has
    prompt(ep, taken=False)
    assert hand_in(ep) == rp.HELD
    assert stop(ep).endswith(f"- from launcher: {PROMPT}")


@pytest.mark.skipif(sys.platform == "win32", reason="moxi.ipc's named pipe client comes later")
def test_the_report_call_carries_the_answer(fork):
    ep = fork()
    prompt(ep)
    session = Session(ep.address, ep.session(), endpoint_dir=ep.dir)
    try:
        assert session.report("Found: it")["reason"] == SEARCH_FIRST + "stop now."
        assert session.report("Found: both")["reason"] == rp.HELD
    finally:
        session.close()
