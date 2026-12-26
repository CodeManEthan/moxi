"""What each started build and unfinished design is doing and the one place it stands in
(`right_now`): each place by a set time, the step of a design and what ends it, and the
asks that stop a build's step."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest
from test_board import (ROUND, append, build_verdict, commission, kit, part, question,  # noqa: F401
                        ran, seen_of, stage, verified)

from moxi_rounds import (board, build_count, ci_times, flows, log, render_step, right_now,
                         session_work, showing, state, steps, stretches)
from moxi_rounds.errors import Unmet
from moxi_rounds.right_now import ASK, PARKED, RUNNING, STUCK

PROJECT = "wren"
NOW = datetime(2026, 5, 1, 12, 0, tzinfo=timezone.utc)
QUIET = timedelta(hours=build_count.QUIET_HOURS)
SECOND = timedelta(seconds=1)


def iso(ago: timedelta) -> str:
    return ci_times.iso(NOW - ago)


# -- the place -----------------------------------------------------------------------------

def built(stage_id="B1", *, last: timedelta, commissioned: timedelta = 3 * QUIET,
          **facts) -> session_work.OpenBuild:
    return session_work.OpenBuild(
        build_count.Build(
            round_name=f"{PROJECT}/alpha", stage=stage_id, repo=PROJECT, n=1,
            commissioned_at=NOW - commissioned, added_by="lead", flow="full",
            in_fix_round=False, ended=None, ended_at=None, last_at=NOW - last,
            verdict=None),
        None, None, right_now.BuildFacts(**{
            "step": stretches.TO_CHECK, "since_at": iso(last), **facts}))


def drawn(*, last: timedelta, opened: timedelta = 4 * QUIET, step=stretches.BUILDING):
    return right_now.DesignFacts(step, iso(last), iso(last), iso(opened))


def doing(*builds, design=None, on_hold=(), parked_projects=(), now=NOW, slug="alpha"):
    name = f"{PROJECT}/{slug}"
    held = session_work.RoundWork(name, PROJECT, slug, None, builds, design)
    return right_now.doing(
        [held], on_hold={name: [{"stage": one} for one in on_hold]},
        parked_projects=parked_projects, now=now)


def place(*builds, **more) -> str:
    [entry] = doing(*builds, **more)
    return entry["place"]


@pytest.mark.parametrize(("last", "facts", "on_hold", "expected"), [
    # What is not quiet runs, parked or not, whatever asks for it.
    (QUIET - SECOND, {}, (), RUNNING),
    (QUIET - SECOND, {}, ("B1",), RUNNING),
    (QUIET - SECOND, {"held_by": ("Q1",)}, (), RUNNING),
    # What the merge queue holds is never quiet.
    (3 * QUIET, {"is_queued": True}, (), RUNNING),
    (3 * QUIET, {"is_queued": True, "held_by": ("Q1",)}, ("B1",), RUNNING),
    # Quiet starts at twelve hours to the second.
    (QUIET, {}, ("B1",), PARKED),
    (QUIET, {"held_by": ("Q1",)}, ("B1",), PARKED),
    (QUIET, {"held_by": ("Q1",)}, (), ASK),
    (QUIET, {"held_by": ("Q1",)}, ("B2",), ASK),
    (QUIET, {}, (), STUCK),
    (QUIET, {}, ("B2",), STUCK),
])
def test_a_build_stands_in_the_first_place_that_fits(last, facts, on_hold, expected):
    assert place(built(last=last, **facts), on_hold=on_hold) == expected


@pytest.mark.parametrize(("last", "parked_projects", "expected"), [
    (QUIET - SECOND, (), RUNNING),
    (QUIET - SECOND, (PROJECT,), RUNNING),
    (QUIET, (PROJECT,), PARKED),
    (QUIET, ("other",), STUCK),
    (QUIET, (), STUCK),
])
def test_a_design_is_parked_by_its_project_alone(last, parked_projects, expected):
    assert place(design=drawn(last=last), on_hold=("B1",),
                 parked_projects=parked_projects) == expected


def test_a_build_turns_quiet_as_only_the_clock_moves():
    one = built(last=timedelta(0))
    assert [place(one, now=NOW + later) for later in (timedelta(0), QUIET - SECOND, QUIET)
            ] == [RUNNING, RUNNING, STUCK]


def test_each_entry_holds_its_facts_and_they_come_oldest_first():
    found = doing(
        built("B2", last=QUIET / 2, commissioned=QUIET),
        built("B1", last=QUIET, commissioned=2 * QUIET, step=stretches.FIXING,
              failed=stretches.BY_MERGE, held_by=("Q2", "Q1")),
        design=drawn(last=QUIET / 3, opened=1.5 * QUIET, step=stretches.TO_FIX))
    assert [one["stage"] for one in found] == ["B1", None, "B2"]
    assert found[0] == {
        "round": f"{PROJECT}/alpha", "stage": "B1", "place": ASK, "step": "fixing",
        "since_at": iso(QUIET), "last_at": iso(QUIET), "failed": "merge",
        "held_by": ["Q2", "Q1"]}
    assert found[1] == {
        "round": f"{PROJECT}/alpha", "stage": None, "place": RUNNING, "step": "to-fix",
        "since_at": iso(QUIET / 3), "last_at": iso(QUIET / 3), "failed": "check",
        "held_by": []}


# -- the design ----------------------------------------------------------------------------

START_S = 1_780_000_000
HOUR_S = 3600


def at(n: int) -> str:
    return log.stamp(START_S + n * HOUR_S)


def frozen(version=1, **more):
    return {"type": "design.frozen", "version": version, "digest": str(version) * 64,
            "trace": {"asked": False}, **more}


def checked(verdict, version=1):
    return {"type": "verdict.recorded", "kind": "design", "pass": "full",
            "verdict": verdict, "design": version}


def claimed(step):
    return {"type": "step.claimed", "step": step, "role": "someone"}


def planned(*ids):
    """A version that declares the stages `ids`."""
    return frozen(declared={"stage": [
        {"id": one, "repo": PROJECT, "branch": f"work-{one.lower()}"} for one in ids]},
        added={"stages": list(ids)})


#: What git's reading of the design says of one that changed since it was frozen.
MOVED = {None: steps.Seen(state="", design=Unmet("design.md changed", "freeze it"))}


def part_of(*given, flow="full", seen=None) -> board.Part:
    """The part of a round on the built-in flow `flow`, its records one an hour from its
    opening."""
    opened = {"type": "round.opened", "description": "a placeholder round", "flow": flow,
              "steps": flows.BUILT_IN[flow]}
    found = state.fold([{"v": 1, "n": n, "at": at(n), "actor": "lead", **one}
                        for n, one in enumerate((opened, *given))])
    return board.part(showing.Shown(f"{PROJECT}/alpha", PROJECT, "alpha", None,
                                    state=found), seen or {})


def design_of(*given, **more):
    return right_now.design_of(part_of(*given, **more))


SENT_BACK = checked("fold-first")


@pytest.mark.parametrize(("given", "step", "since"), [
    ((), stretches.BUILDING, 0),
    ((claimed("design"),), stretches.BUILDING, 0),
    ((frozen(),), stretches.TO_CHECK, 1),
    ((frozen(), frozen(2)), stretches.TO_CHECK, 1),
    ((frozen(), claimed("verify-design")), stretches.CHECKING, 2),
    ((frozen(), claimed("verify-design"), SENT_BACK), stretches.TO_FIX, 3),
    ((frozen(), SENT_BACK, claimed("design")), stretches.BUILDING, 3),
    ((frozen(), SENT_BACK, frozen(2)), stretches.TO_CHECK, 3),
    # A step of the round that is not the design's, and a stage's records, say nothing.
    ((frozen(), claimed("retro")), stretches.TO_CHECK, 1),
    ((planned("B1"), {"type": "build.claimed", "stage": "B1", "role": "builder"}),
     stretches.TO_CHECK, 1),
])
def test_a_design_s_step_is_its_newest_record_s(given, step, since):
    found = design_of(*given)
    assert (found.step, found.since_at, found.opened_at) == (step, at(since), at(0))


def test_a_design_that_passed_is_finished_until_it_changes_while_it_holds_a_build():
    passed = (planned("B1", "B2"), checked("publishable"))
    assert design_of(*passed) is None
    changed = design_of(*passed, seen=MOVED)
    assert (changed.step, changed.since_at) == (stretches.BUILDING, at(2))
    both = [{"type": "build.commissioned", "stage": one, "repo": PROJECT,
             "branch": f"work-{one.lower()}"} for one in ("B1", "B2")]
    # With B2 to come it holds a build; with both commissioned it holds none.
    assert design_of(*passed, both[0], seen=MOVED) is not None
    assert design_of(*passed, *both, seen=MOVED) is None


def test_a_flow_that_does_not_verify_its_design_leaves_nothing_to_check():
    assert design_of(flow="small").step == stretches.BUILDING
    assert design_of(planned("B1"), flow="small") is None
    changed = design_of(planned("B1"), flow="small", seen=MOVED)
    assert (changed.step, changed.since_at) == (stretches.BUILDING, at(1))


SKIP_DESIGN = {"type": "ruling.recorded", "id": "C1", "rules": "skip:verify-design"}
TAKE_BACK_DESIGN_SKIP = {"type": "ruling.recorded", "id": "C2", "revokes": "C1"}


@pytest.mark.parametrize("settlement", [
    (checked("publishable"), frozen(2, records_only=True)),
    (SKIP_DESIGN,),
    (SENT_BACK, {"type": "thread.decided", "thread": "scope", "decision": "close"}),
])
def test_a_moved_design_with_verification_settled_is_being_written(settlement):
    made = part_of(planned("B1"), *settlement, seen=MOVED)
    assert made.step(steps.VERIFIES, None).settled
    assert not made.step(steps.COMMISSION, "B1").settled
    found = right_now.design_of(made)
    assert (found.step, found.since_at) == (stretches.BUILDING, at(1 + len(settlement)))


def test_taking_back_a_design_skip_restores_the_newest_check_record():
    found = design_of(planned("B1"), claimed("verify-design"), SKIP_DESIGN,
                      TAKE_BACK_DESIGN_SKIP, seen=MOVED)
    assert (found.step, found.since_at) == (stretches.CHECKING, at(2))


def test_a_flow_with_no_design_has_no_design_to_finish():
    assert design_of(flow="fix") is None


@pytest.mark.parametrize(("event", "counts"), [
    ({"type": "ruling.tagged", "id": "C1", "tags": ["a"]}, True),
    ({"type": "question.asked", "id": "Q1", "text": "Which?", "state": "open"}, True),
    ({"type": "build.level", "stage": "B1"}, False),
    ({"type": "stage.changed", "id": "B1", "after": []}, False),
    ({"type": "ruling.recorded", "id": "C1", "rules": "B1.M1=accept"}, False),
    ({"type": "ruling.recorded", "id": "C1", "stages": ["B1"]}, False),
    ({"type": "wait.marked", "id": "B1.W1", "state": "done"}, False),
    ({"type": "act.agent", "act": "of-b1", "agent": None}, False),
    ({"type": "act.agent", "act": "of-the-design", "agent": None}, True),
])
def test_a_design_s_last_event_is_the_newest_that_names_no_stage(event, counts):
    given = (planned("B1"), {**claimed("verify-design"), "act": "of-the-design"},
             {"type": "build.claimed", "stage": "B1", "role": "builder", "act": "of-b1"})
    assert design_of(*given).last_at == at(2)
    assert design_of(*given, event).last_at == at(4 if counts else 2)


# -- the asks that stop a step -------------------------------------------------------------

@pytest.fixture
def waits_to_finish(kit):  # noqa: F811
    """A round whose B1 passed everything before its finish, held by Q1 and not by Q2,
    which holds B2 alone."""
    round_dir = kit()
    verified(round_dir, stage("B1"), stage("B2"), question("Q1", '["B1"]'),
             question("Q2", '["B2"]'))
    commission(round_dir)
    build_verdict(round_dir, "publishable")
    ran(round_dir)
    return round_dir


def facts_of(items, made=None) -> right_now.BuildFacts:
    made = part(seen=seen_of("B1")) if made is None else made
    [build] = [one for one in build_count.builds_of(ROUND, made.state.history)[0]]
    return right_now.build_facts(
        made, build, stretches.by_build(made.state.history)[build.n], items)


ASKS = board.Items(questions=("Q1", "Q2"))


def test_a_question_that_stops_the_finish_is_the_build_s_ask(waits_to_finish):
    found = facts_of(ASKS)
    assert (found.step, found.held_by) == (stretches.MERGING, ("Q1",))
    # One that is not the operator's now stops nothing of theirs.
    assert facts_of(board.Items(questions=("Q2",))).held_by == ()


def test_a_question_stops_no_build_that_has_a_step_before_its_finish(waits_to_finish):
    build_verdict(waits_to_finish, "fold-first")
    found = facts_of(ASKS)
    assert (found.step, found.failed, found.held_by) == (stretches.TO_FIX, "check", ())


@pytest.mark.parametrize(("event", "is_queued"), [
    ({"event_type": "queue.join", "tip": "1" * 40}, True),
    ({"event_type": "queue.batch", "batch": "b1"}, True),
    ({"event_type": "queue.held", "batch": "b1", "reason": "not compared"}, False),
    ({"event_type": "queue.released", "why": "it was compared"}, True),
    ({"event_type": "queue.left", "reason": "by hand"}, False),
])
def test_a_build_the_queue_holds_aside_or_that_left_is_not_queued(waits_to_finish, event,
                                                                  is_queued):
    append(waits_to_finish, "queue.join", stage="B1", tip="1" * 40)
    append(waits_to_finish, stage="B1", **event)
    found = facts_of(ASKS)
    assert (found.step, found.is_queued) == (stretches.MERGING, is_queued)


@pytest.mark.parametrize("owed", [None, "check", "verify-build", "render"])
def test_the_open_wait_uses_the_board_for_each_step_that_can_hold_the_merge(
        waits_to_finish, owed):
    append(waits_to_finish, "verdict.recorded", stage="B1", kind="step", step="render",
           verdict="publishable", head="1" * 40)
    seen = seen_of("B1")
    if owed == "check":
        seen = seen_of("B1", check=("new-check",))
    if owed == "verify-build":
        seen["B1"] = replace(seen["B1"], since=("2" * 40,))
    if owed == "render":
        seen = seen_of("B1", render=render_step.Owed(owed=True, why="a page changed"))
    made = part(seen=seen)
    assert {name for name in stretches.STEP_OF.values()
            if not made.step(name, "B1").settled} == ({owed} if owed else set())
    found = facts_of(ASKS, made)
    assert found.step == (stretches.TO_CHECK if owed else stretches.MERGING)


def test_a_build_that_leaves_by_hand_uses_the_board_for_its_wait(waits_to_finish):
    append(waits_to_finish, "queue.join", stage="B1", tip="1" * 40)
    made = part(seen=seen_of("B1", check=("new-check",)))
    assert facts_of(ASKS, made).step == stretches.MERGING

    append(waits_to_finish, "queue.left", stage="B1", reason="by hand")
    made = part(seen=seen_of("B1", check=("new-check",)))
    found = facts_of(ASKS, made)
    assert (found.step, found.is_queued) == (stretches.TO_CHECK, False)


def test_a_check_the_repo_does_not_declare_is_never_owed(kit):  # noqa: F811
    round_dir = kit()
    verified(round_dir, stage("B1"))
    commission(round_dir)
    append(round_dir, "build.handed_in", stage="B1", state="done", tip="1" * 40,
           block=True)
    build_verdict(round_dir, "publishable")
    assert facts_of(board.Items()).step == stretches.TO_CHECK
    made = part(seen=seen_of("B1", check=None))
    [build] = build_count.builds_of(ROUND, made.state.history)[0]
    assert right_now.build_facts(
        made, build, stretches.by_build(made.state.history)[build.n],
        board.Items()).step == stretches.MERGING
