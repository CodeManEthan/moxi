"""The stretches of a build's time (`stretches`): each record that moves a build, each
place it can stand in, each thing owed before its merge, live and over, what an ended
stretch is called, and no gap or overlap for any order of records."""

from __future__ import annotations

import random

import pytest

from moxi_rounds import flows, log, state, stretches
from moxi_rounds.stretches import (BUILDING, BUILT_AND_CHECKED, CHECKING, FIXED_OR_WAITING,
                                   FIXING, MERGING, NOT_RECORDED, PICTURES, REPORT,
                                   TO_BUILD, TO_CHECK, TO_FIX, WAITED_AND_CHECKED)

HOUR_S = 3600
START_S = 1_780_000_000

START = {"type": "build.commissioned", "stage": "B1"}
CLAIM = {"type": "build.claimed", "role": "builder"}
READS = {"type": "build.claimed", "role": "checker"}
JUDGES = {"type": "build.claimed", "role": "judge"}
OTHER = {"type": "build.claimed", "role": "proofreader"}
JOIN = {"type": "queue.join", "tip": "a"}
BY_HAND = {"type": "queue.left", "reason": "by hand"}
MOVED = {"type": "queue.left", "reason": "moved"}
EJECTED = {"type": "queue.ejected", "reason": "a new failure"}
LANDED = {"type": "queue.landed", "batch": "b1"}
DONE = {"type": "finish.done", "tip": "a"}
DROPPED = {"type": "build.dropped"}


def handed(tip="a", state="done"):
    return {"type": "build.handed_in", "state": state, "tip": tip}


def report(verdict="publishable", head="a", **more):
    return {"type": "verdict.recorded", "kind": "build", "verdict": verdict, "head": head,
            **more}


def judged(verdict="publishable", head="a"):
    return report(verdict, head, kind="step", step="render")


def ran(commit="a", exit_code=0, **more):
    return {"type": "check.ran", "step": "check", "commit": commit, "exit_code": exit_code,
            **more}


def shot(pages, **more):
    return {"type": "render.ran", "shot_at": "tip", "tip": "a", "exit_code": 0,
            "pages": pages, "missing": [], **more}


def events(*given):
    """The records, one an hour from the build's commission, each with its line and
    time; one that has an `hour` of its own keeps it."""
    return [{"stage": "B1", "n": n, "at": log.stamp(START_S + one.get("hour", n) * HOUR_S),
             **{key: value for key, value in one.items() if key != "hour"}}
            for n, one in enumerate((START, *given))]


def found(*given, owed=None, flow=None):
    history = stretches.BuildHistory(tuple(events(*given)), flow or stretches.Flow())
    return stretches.of_build(history, owed_now=owed)


def parts(*given, **more):
    return [one.part for one in found(*given, **more).parts]


def now(*given, **more):
    return found(*given, **more).now.part


def ended_by(record, *given):
    """What the stretch is called that `record`, the one after `given`, ended."""
    ended_at = log.stamp(START_S + (len(given) + 1) * HOUR_S)
    return next(one.part for one in found(*given, record).parts if one.to_at == ended_at)


BAD = report("fold-first")
#: Handed in, run green and reported on: nothing is left but the merge.
PASSED = (CLAIM, handed(), ran(), report(), shot(0))


# -- each record that moves a build --------------------------------------------------------

@pytest.mark.parametrize(("given", "step"), [
    ((), TO_BUILD),
    ((CLAIM,), BUILDING),
    ((CLAIM, handed()), TO_CHECK),
    ((handed(),), TO_CHECK),
    ((CLAIM, handed(state="left")), BUILDING),
    ((CLAIM, handed(state="blocked: a question")), BUILDING),
    ((CLAIM, handed(), READS), CHECKING),
    ((CLAIM, handed(), JUDGES), CHECKING),
    ((CLAIM, handed(), OTHER), CHECKING),
    ((CLAIM, handed(), READS, BAD), TO_FIX),
    ((CLAIM, handed(), READS, BAD, CLAIM), FIXING),
    ((CLAIM, handed(), READS, BAD, CLAIM, CLAIM), FIXING),
    ((CLAIM, handed(), READS, BAD, handed("b")), TO_CHECK),
    ((CLAIM, handed(), READS, BAD, CLAIM, handed("b")), TO_CHECK),
    ((CLAIM, handed(), report()), TO_CHECK),
    ((CLAIM, handed(), judged("fold-first")), TO_FIX),
    (PASSED, MERGING),
    ((*PASSED, JOIN), MERGING),
    ((*PASSED, CLAIM), BUILDING),
    ((*PASSED, JOIN, BY_HAND), MERGING),
    ((*PASSED, JOIN, MOVED), TO_CHECK),
    ((*PASSED, JOIN, EJECTED), TO_FIX),
    ((*PASSED, JOIN, EJECTED, CLAIM), FIXING),
    ((CLAIM, handed(), ran(exit_code=1)), TO_FIX),
    ((CLAIM, ran(exit_code=1)), BUILDING),
    ((ran(),), TO_BUILD),
    # Nothing else moves it: a report of the round's own step, a level, a run of another
    # command, a run of a batch.
    ((CLAIM, handed(), report("fold-first", kind="step", step="proof")), TO_CHECK),
    ((CLAIM, {"type": "build.level"}), BUILDING),
    ((CLAIM, handed(), {**ran(exit_code=1), "step": "check.local"}), TO_CHECK),
    ((CLAIM, handed(), ran(exit_code=1, batch="b1")), TO_CHECK),
])
def test_each_record_moves_a_build_to_its_step(given, step):
    assert now(*given) == step


@pytest.mark.parametrize("end", [
    LANDED, DONE, DROPPED, {"type": "round.dropped"}, {"type": "round.closed"}, START])
def test_each_end_ends_the_last_stretch_and_what_comes_after_moves_nothing(end):
    over = found(CLAIM, end, handed(), JOIN)
    assert over.now is None and over.failed is None
    assert [one.part for one in over.parts] == [TO_BUILD, BUILDING]
    assert over.parts[-1].to_at == log.stamp(START_S + 2 * HOUR_S)


def test_only_a_leave_an_ejection_and_the_end_move_a_queued_build():
    queued = (*PASSED, JOIN)
    for one in (CLAIM, READS, handed("b"), BAD, ran(exit_code=1), shot(2)):
        assert now(*queued, one) == MERGING
    assert parts(*queued, READS, LANDED)[-1] == MERGING


def test_a_claim_made_in_the_queue_counts_once_it_left():
    assert now(*PASSED, JOIN, READS, BY_HAND) == CHECKING
    # A builder's claim there ends what the check and the claims before it said.
    assert now(*PASSED, JOIN, READS, CLAIM, BY_HAND, owed=(REPORT,)) == TO_CHECK


def test_a_builder_s_claim_and_a_join_end_a_claim_nobody_reported_on():
    assert now(CLAIM, handed(), READS, CLAIM, handed("b")) == TO_CHECK
    assert now(*PASSED, READS, JOIN, BY_HAND) == MERGING


def test_a_run_began_its_length_before_its_record():
    over = found(CLAIM, handed(), ran(duration_s=1800), LANDED)
    assert [(one.part, one.to_at) for one in over.parts[2:4]] == [
        (TO_CHECK, log.stamp(START_S + int(2.5 * HOUR_S))),
        (CHECKING, log.stamp(START_S + 3 * HOUR_S))]


def test_a_run_going_when_the_report_comes_is_still_a_check():
    assert parts(CLAIM, handed(), READS, report(), ran(duration_s=2.5 * HOUR_S),
                 LANDED)[2:] == [TO_CHECK, CHECKING, MERGING]


def test_a_run_begun_while_building_counts_once_the_build_is_handed_in():
    assert parts(CLAIM, handed(), {**ran(duration_s=1.5 * HOUR_S), "hour": 3})[2:] == [
        CHECKING, TO_CHECK]


# -- which run counts, and what answers a failure ------------------------------------------

def test_the_run_that_counts_is_at_the_named_commit_or_later():
    checked = (CLAIM, handed(), report(), shot(0))
    assert now(*checked, ran("b")) == MERGING
    assert now(CLAIM, ran("b"), handed("a"), report(), shot(0)) == TO_CHECK
    assert now(CLAIM, ran("a"), ran("b", 1), handed("a"), report(), shot(0)) == MERGING
    # A new tip handed in while it waits asks for a run there.
    assert parts(*PASSED, handed("b"))[-2:] == [MERGING, TO_CHECK]


def test_a_later_run_that_passes_answers_a_failed_run_and_an_ejection_but_no_report():
    assert now(*PASSED, ran(exit_code=1), ran()) == MERGING
    assert now(*PASSED, JOIN, EJECTED, ran()) == MERGING
    assert now(CLAIM, handed(), BAD, ran()) == TO_FIX


def test_a_hand_in_at_the_failed_run_s_commit_waits_for_the_check_again():
    assert now(CLAIM, handed(), ran(exit_code=1), handed()) == TO_CHECK


@pytest.mark.parametrize("cut", [{"exit_code": None}, {"exit_code": 75},
                                 {"exit_code": 1, "cap_end": "memory"}])
def test_a_run_that_was_cut_gives_no_answer(cut):
    assert now(CLAIM, handed(), report(), shot(0), ran(**cut)) == TO_CHECK
    assert now(*PASSED, ran(**cut)) == MERGING


def test_a_read_of_ci_is_a_run_when_it_is_green_or_red():
    def read(reading):
        return {"type": "ci.read", "commit": "a", "reading": reading}

    checked = (CLAIM, handed(), report(), shot(0))
    assert now(*checked, read("green")) == MERGING
    assert now(*checked, read("red")) == TO_FIX
    for reading in ("pending", "absent", "cancelled"):
        assert now(*checked, read(reading)) == TO_CHECK


def test_failed_says_what_last_sent_the_build_back():
    assert found(CLAIM, handed(), BAD).failed == "check"
    assert found(CLAIM, handed(), ran(exit_code=1), CLAIM).failed == "check"
    assert found(*PASSED, JOIN, EJECTED).failed == "merge"
    assert found(*PASSED, JOIN, EJECTED, CLAIM).failed == "merge"
    assert found(*PASSED, JOIN, EJECTED, BAD).failed == "check"
    # The ejection is answered, the report is not.
    assert found(*PASSED, BAD, JOIN, EJECTED, ran()).failed == "check"
    assert found(*PASSED, JOIN, EJECTED, CLAIM, handed("b")).failed is None


# -- what is owed before the merge ---------------------------------------------------------

NEXT = (JOIN, LANDED)


@pytest.mark.parametrize(("given", "live", "over"), [
    # The check is owed with no run that counts, and not after one that passed.
    ((CLAIM, handed(), report(), shot(0)), TO_CHECK, TO_CHECK),
    ((CLAIM, handed(), report(), shot(0), ran()), MERGING, MERGING),
    # The checker's report is owed with none, and not after one that passed.
    ((CLAIM, handed(), ran(), shot(0)), TO_CHECK, TO_CHECK),
    ((CLAIM, handed(), ran(), shot(0), report()), MERGING, MERGING),
    # The pictures are owed while a set lists a page, or one it couldn't take, and no
    # judge has reported since.
    ((CLAIM, handed(), ran(), report(), shot(2)), TO_CHECK, TO_CHECK),
    ((CLAIM, handed(), ran(), report(), shot(0, missing=["home"])), TO_CHECK, TO_CHECK),
    ((CLAIM, handed(), ran(), report(), shot(2), judged()), MERGING, MERGING),
    ((CLAIM, handed(), ran(), report(), shot(2), shot(0)), MERGING, MERGING),
])
def test_what_the_log_says_is_owed_names_the_wait_without_a_board(given, live, over):
    assert now(*given) == live
    assert parts(*given, *NEXT) == [*parts(*given)[:-1], *dict.fromkeys((over, MERGING))]


#: Passed, claimed again, handed in and run green: whether anyone looks again is open.
REWORKED = (*PASSED, CLAIM, handed("b"), ran("b"))


@pytest.mark.parametrize(("given", "kind", "record", "called"), [
    (REWORKED, REPORT, READS, TO_CHECK),
    (REWORKED, REPORT, report(head="b"), WAITED_AND_CHECKED),
    (REWORKED, PICTURES, JUDGES, TO_CHECK),
    (REWORKED, PICTURES, judged(head="b"), WAITED_AND_CHECKED),
    (REWORKED, PICTURES, shot(0), TO_CHECK),
    # Pictures that were never taken.
    ((CLAIM, handed(), ran(), report()), PICTURES, shot(0), TO_CHECK),
    ((CLAIM, handed(), ran(), report()), PICTURES, JUDGES, TO_CHECK),
])
def test_what_the_log_leaves_open_is_said_by_the_steps_live_and_by_the_end_after(
        given, kind, record, called):
    assert now(*given) == MERGING
    assert now(*given, owed=(kind,)) == TO_CHECK
    assert ended_by(record, *given) == called
    # Anything else that ended it shows that nobody had to look again.
    for other in (CLAIM, DROPPED, DONE):
        assert ended_by(other, *given) == MERGING
    assert found(*given, JOIN).parts == found(*given).parts


def test_a_claim_in_a_role_of_the_round_s_own_shows_no_second_look_was_owed():
    assert ended_by(OTHER, *REWORKED) == MERGING


def test_a_set_that_failed_or_was_shot_at_the_base_says_nothing():
    checked = (CLAIM, handed(), ran(), report())
    for one in (shot(2, exit_code=1), shot(2, problems=["no index"]),
                shot(2, shot_at="base")):
        assert now(*checked, one) == MERGING


def test_a_step_the_flow_has_not_is_never_owed():
    def needing(*needs):
        return stretches.Flow(needs=frozenset(needs))

    assert now(CLAIM, handed(), flow=needing()) == MERGING
    assert now(CLAIM, handed(), ran(), flow=needing("check")) == MERGING
    assert now(CLAIM, handed(), report(), flow=needing("report")) == MERGING
    assert now(CLAIM, handed(), report(), flow=needing("report")) == MERGING


def test_the_flow_gives_the_steps_and_the_roles():
    def of(steps):
        opened = {"type": "round.opened", "flow": "own", "steps": steps}
        return stretches.by_build(events(opened, START))[2].flow

    built = {"step": "build", "by": "coder"}
    flow = of([built, {"step": "verify-build", "by": "reader"},
               {"step": "render", "by": "eye"}])
    assert flow == stretches.Flow(frozenset({"check", "report", "pictures"}), "coder",
                                  "reader", "eye")
    assert of([built]).needs == {"check", "pictures"}


def replay(*given, before=()):
    opened = {"type": "round.opened", "flow": "full", "steps": flows.BUILT_IN["full"],
              "description": "a placeholder round"}
    records = events(opened, *before, START, *given)
    folded = state.fold([{"v": 1, "actor": "lead", **one} for one in records[1:]])
    build = stretches.by_build(folded.history)[2 + len(before)]
    return stretches.of_build(build)


@pytest.mark.parametrize("kind", ["flow.changed", "ruling.recorded"])
def test_roles_of_past_claims_survive_a_flow_change(kind):
    by = {"build": "coder", "verify-build": "reader"}
    changed = {"type": kind, "rules": "flow:own", "flow": "own",
               "steps": [{**one, "by": by.get(one["step"], one["by"])}
                         for one in flows.BUILT_IN["full"]]}
    found = replay(CLAIM, handed(), READS, changed, report(), ran(), shot(0))
    assert [one.part for one in found.parts] == [
        TO_BUILD, BUILDING, TO_CHECK, CHECKING, TO_CHECK, MERGING]
    assert replay(CLAIM, changed, {**CLAIM, "role": "coder"}).now.part == BUILDING


def skip(step):
    return {"type": "ruling.recorded", "stage": None, "id": "C1",
            "rules": f"skip:{step}:B1"}


@pytest.mark.parametrize(("step", "bad"), [
    ("check", ran(exit_code=1)), ("verify-build", BAD), ("render", judged("fold-first")),
])
def test_a_skip_retires_only_its_own_failure_and_preserves_the_prior_stretch(step, bad):
    skipped = replay(*PASSED, bad, skip(step))
    assert skipped.now.part == MERGING
    assert skipped.failed is None
    assert skipped.parts[-2].part == TO_FIX
    assert skipped.parts[-2].to_at == skipped.now.from_at

    independent = BAD if step == "check" else ran(exit_code=1)
    both = replay(*PASSED, bad, independent, skip(step))
    assert (both.now.part, both.failed) == (TO_FIX, "check")

    taken_back = {"type": "ruling.recorded", "stage": None, "id": "C2", "revokes": "C1"}
    restored = replay(*PASSED, bad, skip(step), taken_back)
    assert (restored.now.part, restored.failed) == (TO_FIX, "check")

    skipped_earlier = replay(*PASSED, bad, before=(skip(step),))
    assert skipped_earlier.now.part == MERGING


@pytest.mark.parametrize("given", [(CLAIM, handed(), report(), ran()), PASSED])
def test_a_skip_ends_a_wait_as_a_wait_for_that_step(given):
    found = replay(*given, skip("render"), DONE)
    assert [one.part for one in found.parts][-2:] == [TO_CHECK, MERGING]


def test_a_skip_does_not_retire_an_ejection_or_another_stage_s_failure():
    found = replay(*PASSED, BAD, JOIN, EJECTED, skip("verify-build"))
    assert (found.now.part, found.failed) == (TO_FIX, "merge")
    other_stage = {**skip("verify-build"), "rules": "skip:verify-build:B2"}
    found = replay(*PASSED, BAD, other_stage)
    assert (found.now.part, found.failed) == (TO_FIX, "check")


def test_a_skip_updates_the_reason_for_fixing_without_ending_the_stretch():
    given = (*PASSED, BAD, CLAIM)
    fixing = replay(*given)
    skipped = replay(*given, skip("verify-build"))
    assert skipped.now == fixing.now
    assert (skipped.now.part, skipped.failed) == (FIXING, None)


def test_an_empty_set_while_a_render_finding_is_open_does_not_settle_the_wait():
    bad = {**judged("fold-first"), "findings": [{"id": "L1", "state": "open"}]}
    given = (*PASSED, bad, CLAIM, handed(), ran(), shot(0))
    assert replay(*given).now.part == TO_CHECK
    found = replay(*given, JOIN, DONE)
    assert [one.part for one in found.parts][-2:] == [TO_CHECK, MERGING]
    marked = {"type": "finding.marked", "stage": None, "id": "B1.L1", "state": "fixed"}
    found = replay(*PASSED, bad, CLAIM, handed(), ran(), marked, shot(0))
    assert found.now.part == MERGING


# -- what an ended stretch is called -------------------------------------------------------

@pytest.mark.parametrize(("given", "called"), [
    ((CLAIM,), TO_BUILD),
    ((READS,), NOT_RECORDED),
    ((handed(),), NOT_RECORDED),
    ((DROPPED,), NOT_RECORDED),
    ((CLAIM, handed()), BUILDING),
    ((CLAIM, READS), BUILDING),
    ((CLAIM, report()), BUILT_AND_CHECKED),
    ((CLAIM, handed(), BAD, CLAIM), TO_FIX),
    ((CLAIM, handed(), BAD, handed("b")), TO_FIX),
    ((CLAIM, handed(), BAD, READS), FIXED_OR_WAITING),
    ((CLAIM, handed(), BAD, report()), FIXED_OR_WAITING),
    ((CLAIM, handed(), BAD, DROPPED), FIXED_OR_WAITING),
    ((CLAIM, handed(), BAD, CLAIM, handed("b")), FIXING),
    ((CLAIM, handed(), BAD, CLAIM, READS), FIXED_OR_WAITING),
    ((CLAIM, handed(), READS), TO_CHECK),
    ((CLAIM, handed(), JOIN), TO_CHECK),
    ((CLAIM, handed(), report()), WAITED_AND_CHECKED),
    ((CLAIM, handed(), READS, report()), CHECKING),
])
def test_an_ended_stretch_is_called_by_its_step_only_with_both_its_ends(given, called):
    ended = [one for one in found(*given).parts if one.to_at is not None]
    assert ended[-1].part == called


def test_neighbours_with_one_name_are_one_stretch():
    assert parts(CLAIM, CLAIM, handed(), shot(0), report(), ran(), JOIN, LANDED) == [
        TO_BUILD, BUILDING, WAITED_AND_CHECKED, TO_CHECK, MERGING]


# -- a build's events, and any order of them -----------------------------------------------

def test_each_build_has_the_events_from_its_commission_to_its_end():
    lines = [START, {**START, "stage": "B2"}, CLAIM, DROPPED, {**CLAIM, "act": "late"},
             START, {**START, "stage": "B2"}, {"type": "round.closed", "stage": None},
             CLAIM]
    logged = [{"n": n, "stage": "B1", **one} for n, one in enumerate(lines)]
    assert {n: [one["n"] for one in found_.events]
            for n, found_ in stretches.by_build(logged).items()} == {
        0: [0, 2, 3], 1: [1, 6], 5: [5, 7], 6: [6, 7]}


def test_any_order_of_records_leaves_no_gap_and_no_overlap():
    pick = random.Random(7)
    records = (CLAIM, READS, JUDGES, OTHER, handed(), handed("b"), handed("b", "left"), BAD,
               report(), report(head="b"), judged(), judged("fold-first"), ran(),
               ran("b", 1), ran("b", duration_s=5000), ran(None, None, duration_s=90000),
               shot(0), shot(3), JOIN, BY_HAND, MOVED, EJECTED)
    for _round in range(1500):
        given = [{**pick.choice(records), "hour": pick.randint(0, 12)}
                 for _one in range(pick.randint(1, 14))]
        is_over = pick.random() < 0.5
        if is_over:
            given.append({**pick.choice((LANDED, DONE, DROPPED)), "hour": 13})
        made = found(*given, owed=pick.choice(((), (REPORT,), (PICTURES,))))
        times = [(one.from_at, one.to_at) for one in made.parts]
        assert times[0][0] == log.stamp(START_S)
        assert all(one[1] == after[0] for one, after in zip(times, times[1:], strict=False))
        assert all(start <= end for start, end in times if end is not None)
        assert (made.now is None) is is_over
        if is_over:
            assert times[-1][1] == log.stamp(START_S + 13 * HOUR_S)
        else:
            assert made.now.part in stretches.STEPS
        assert (made.failed is not None) == (
            made.now is not None and made.now.part in (TO_FIX, FIXING))
