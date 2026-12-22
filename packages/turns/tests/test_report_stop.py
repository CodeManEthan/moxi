"""A reporting child's Stop: the checklist and its four marks, the copy check, the awaited
steer, the time limit's `as-is` acceptance, and the endpoint's ending mark and steer
refusals around them."""

from __future__ import annotations

import os
import threading
import time

import pytest

from moxi_turns import report as rp
from moxi_turns.run_limit import RUN_LIMIT_ENV, run_limit_stamp
from moxi_turns.results import Refused, Started, StopFacts

from test_report import Parent, Route, duty

LIST = ("assumptions", "claims")
GOOD = """Found: it.
Assumptions:
- the branch is merged: TRUE
- the file exists: no record -- nothing names it
Claims:
- none
"""


def child(tmp_path, d=None, *, limit_s=0):
    parent, route = Parent(), Route()
    r = rp.Reporter(d or duty(), cwd=str(tmp_path), session=lambda: "c-1",
                    parent=lambda: parent, route_obj=route, known=rp.kinds(entries=[]),
                    limit_s=limit_s)
    return r, parent, route


# -- the stamp and the duty text ----------------------------------------------------------


def test_the_new_keys_read_back_and_stay_out_of_the_stamp_at_their_defaults():
    d = duty(checklist=LIST + ("Risks: each risk named",), at_limit="as-is",
             await_by="launcher.reply")
    assert rp.read_duty({rp.REPORT_ENV: d.stamp()}) == d
    plain = duty().stamp()
    assert "checklist" not in plain and "at_limit" not in plain and "await_by" not in plain


@pytest.mark.parametrize("extra", [{"checklist": ["no heading"]}, {"checklist": ["X:"]},
                                   {"at_limit": "later"}, {"await_by": ""}])
def test_a_checklist_entry_or_limit_turns_cannot_read_is_refused(extra):
    import json
    raw = json.loads(duty().stamp())
    with pytest.raises(rp.DutyError):
        rp.read_duty({rp.REPORT_ENV: json.dumps({**raw, **extra})})


def test_the_duty_text_shows_every_heading_and_the_four_marks():
    text = rp.duty_text(duty(checklist=LIST + ("Risks: each risk named",)))
    for part in ("`Assumptions:`", "`Claims:` each claim the person's own prompts",
                 "`Risks:` each risk named", "true, false, no record or not applicable",
                 "`- none`"):
        assert part in text


# -- the checklist --------------------------------------------------------------------------


def test_each_heading_needs_its_items_marked_with_one_of_the_four_marks(tmp_path):
    d = duty(checklist=LIST)
    known = rp.kinds(entries=[])
    assert rp.check(GOOD, d, str(tmp_path), known).verdict == "passed"
    applicable = GOOD.replace("TRUE", "Not Applicable")
    assert rp.check(applicable, d, str(tmp_path), known).verdict == "passed"
    missing = rp.check("Assumptions:\n- a: true\n", d, str(tmp_path), known)
    assert missing.reason == "missing checklist heading: Claims:"
    unmarked = rp.check(GOOD.replace("TRUE", "probably"), d, str(tmp_path), known)
    assert unmarked.verdict == "refused"
    assert "Assumptions: unmarked line: - the branch is merged: probably" in unmarked.reason
    empty = rp.check("Assumptions:\n\nClaims:\n- none\n", d, str(tmp_path), known)
    assert "Assumptions: has no item lines" in empty.reason


def test_an_empty_checklist_checks_nothing(tmp_path):
    assert rp.check("Found: it", duty(), str(tmp_path), {}).verdict == "passed"


# -- the copy check --------------------------------------------------------------------------


def test_a_steer_the_fork_saw_before_its_report_is_not_quoted(tmp_path):
    r, parent, _ = child(tmp_path)
    r.steered_in("s1", "The person's next prompt: more", "launcher")
    r.confirmed("s1")
    r.hold("Found: it")
    assert r.at_stop() is None
    assert parent.calls == [("accepted", "i1")]


def test_a_steer_after_the_report_refuses_the_stop_once_quoted_and_uncounted(tmp_path):
    r, parent, _ = child(tmp_path, duty(tries=1))
    r.hold("Found: it")
    r.steered_in("s1", "The person's next prompt: more", "launcher")
    reason = r.at_stop()
    assert reason.startswith("these reached you after your report was kept")
    assert "- from launcher: The person's next prompt: more" in reason
    assert r.at_stop() is None                   # quoted once; tries untouched
    assert parent.calls == [("accepted", "i1")]


def test_a_steer_unconfirmed_when_the_report_was_kept_is_quoted(tmp_path):
    r, _, _ = child(tmp_path)
    r.steered_in("s1", "late copy", None)
    r.hold("Found: it")
    r.confirmed("s1")
    assert "- late copy" in r.at_stop()


def test_with_no_report_every_steer_not_quoted_yet_is_quoted_once(tmp_path):
    r, _, _ = child(tmp_path)
    r.steered_in("s1", "first", "launcher")
    r.confirmed("s1")
    assert r.at_stop().startswith("these were steered into your turn")
    assert r.at_stop() == rp.NOT_SENT


# -- the awaited steer ------------------------------------------------------------------------


def test_the_stop_waits_for_the_awaited_sender_without_counting(tmp_path):
    r, parent, _ = child(tmp_path, duty(tries=1, await_by="reply"), limit_s=180)
    r.hold("Found: it")
    for _ in range(3):
        assert r.at_stop() == rp.AWAITING
    r.steered_in("s1", "The main agent's reply: hi", "reply")
    assert "The main agent's reply: hi" in r.at_stop()
    assert r.at_stop() is None
    assert parent.calls == [("accepted", "i1")]


def test_with_no_candidate_the_await_does_not_gate_and_tries_still_ends_it(tmp_path):
    r, parent, _ = child(tmp_path, duty(tries=1, await_by="reply"), limit_s=180)
    assert not r.awaiting()
    assert r.at_stop() == rp.NOT_SENT
    assert r.at_stop() is None
    assert parent.calls == [("ended", "i1", "failed", rp.NOT_SENT, "child")]


def test_a_trailing_text_after_the_mark_refusal_says_to_put_the_mark_last(tmp_path):
    d = duty(checklist=LIST)
    got = rp.check("Assumptions:\n- the branch is merged: true because it said so\n"
                   "Claims:\n- none\n", d, str(tmp_path), rp.kinds(entries=[]))
    assert got.verdict == "refused"
    assert "put the mark last on the line" in got.reason


def test_with_no_time_limit_the_await_counts_against_tries(tmp_path):
    r, parent, _ = child(tmp_path, duty(tries=1, await_by="reply"))
    r.hold("Found: it")
    assert r.at_stop() == rp.AWAITING
    assert r.at_stop() is None
    assert parent.calls[0][:3] == ("ended", "i1", "failed")


def test_past_the_limit_a_checked_stop_runs_the_check_without_the_wait(tmp_path):
    r, parent, _ = child(tmp_path, duty(await_by="reply"), limit_s=180)
    r.hold("Found: it")
    assert r.at_stop(past_limit=True) is None
    assert parent.calls == [("accepted", "i1")]


# -- the time limit, as-is ---------------------------------------------------------------------


def test_as_is_refusals_before_the_limit_are_not_counted(tmp_path):
    r, _, _ = child(tmp_path, duty(tries=1, checklist=LIST, at_limit="as-is"), limit_s=180)
    r.hold("Found: nothing marked")
    for _ in range(4):
        assert r.at_stop().startswith("missing checklist heading")
    assert r.owes


def test_past_the_limit_the_report_is_accepted_as_it_is_with_its_first_line(tmp_path):
    d = duty(checklist=LIST, at_limit="as-is", await_by="reply")
    r, parent, route = child(tmp_path, d, limit_s=180)
    r.hold("Found: half of it\nClaims:\n- none")
    assert r.at_stop(past_limit=True) is None
    first, rest = route.posts[0][2].split("\n", 1)
    assert first == ("[turns: cut at the time limit and accepted as it is; unmarked: "
                     "Assumptions; the main agent's reply had not reached it]")
    assert rest.startswith("Found: half of it")
    assert parent.calls == [("accepted", "i1")]


def test_a_complete_report_past_the_limit_carries_no_line(tmp_path):
    r, _, route = child(tmp_path, duty(checklist=LIST, at_limit="as-is"), limit_s=180)
    r.hold(GOOD)
    assert r.at_stop(past_limit=True) is None
    assert route.posts[0][2] == GOOD


def test_past_the_limit_with_no_report_the_stop_is_asked_once_then_fails(tmp_path):
    r, parent, _ = child(tmp_path, duty(tries=1, at_limit="as-is"), limit_s=180)
    assert r.at_stop(past_limit=True) == rp.SEND_NOW
    assert r.at_stop(past_limit=True) is None
    assert parent.calls == [("ended", "i1", "failed", rp.NO_REPORT_BY_LIMIT, "child")]


# -- through the endpoint ------------------------------------------------------------------------


def stamped(make_endpoint, d, *, limit_s=0):
    env = {**os.environ, rp.REPORT_ENV: d.stamp()}
    if limit_s:
        env[RUN_LIMIT_ENV] = run_limit_stamp(limit_s, 0)
    ep, harness = make_endpoint(session_id="c-stop", env=env)
    assert harness.start_turn() == "t1"
    return ep, harness


def until(test, timeout_s=5.0):
    """Wait for `test()`: the endpoint hands a steer to the harness on its worker."""
    deadline = time.monotonic() + timeout_s
    while not test():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.01)


def caller(**kw):
    return rp.Duty(child="worker", parent=None, invocation="i-stop", target="caller", **kw)


def test_a_stop_let_through_marks_the_turn_ending_and_refuses_later_steers(make_endpoint):
    ep, _ = stamped(make_endpoint, caller())
    early = ep.steer("before", by="launcher")
    assert early.early is None
    until(lambda: isinstance(early.started, Started))
    assert ep.reporter.hold("Found: it")
    assert ep.on_stop(StopFacts(turn_id="t1")) is None
    assert ep.ledger.open.ending
    late = ep.steer("after", by="launcher")
    assert late.early == Refused("idle")


def test_a_steer_taken_after_the_report_holds_the_stop_through_the_endpoint(make_endpoint):
    ep, _ = stamped(make_endpoint, caller())
    ep.reporter.hold("Found: it")
    ep.steer("The person's next prompt: and this", by="launcher")
    reason = ep.on_stop(StopFacts(turn_id="t1"))
    assert "The person's next prompt: and this" in reason
    assert not ep.ledger.open.ending
    assert ep.on_stop(StopFacts(turn_id="t1")) is None


def test_past_the_limit_steers_are_refused_and_the_limit_line_goes_in_once(make_endpoint):
    ep, harness = stamped(make_endpoint, caller(at_limit="as-is"), limit_s=180)
    ep.ledger.open.started_at = time.time() - 200
    assert ep.steer("a copy", by="launcher").early == Refused("idle")
    ep._steer_limit_line()
    until(lambda: harness.appended)
    ep._steer_limit_line()
    assert [d.text for d in harness.appended] == [rp.LIMIT_LINE]
    assert ep.on_stop(StopFacts(turn_id="t1")) == rp.SEND_NOW


def test_the_stop_waits_for_the_awaited_steer_and_quotes_it(make_endpoint):
    ep, _ = stamped(make_endpoint, caller(await_by="reply"), limit_s=180)
    ep.reporter.hold("Found: it")
    timer = threading.Timer(0.2, lambda: ep.steer("The main agent's reply: done",
                                                  by="reply"))
    timer.start()
    started = time.monotonic()
    reason = ep.on_stop(StopFacts(turn_id="t1"))
    timer.join()
    assert "The main agent's reply: done" in reason
    assert time.monotonic() - started < ep.stop_wait_s
    assert ep.on_stop(StopFacts(turn_id="t1")) is None
