"""Stacked merge-queue batches: their base, landing order, cascade, red wait, cap,
split halves, carry through a lower batch, records, refs, and queue view; and a batch
beside a hunt: its carry, the stack on it, and the queue's beside line."""

from __future__ import annotations

import pytest
from test_queue_batch import (  # noqa: F401 -- fixtures
    DEPARTURES, OTHER, ROUND, STEP_S, Killed, back_from, batch_of, beside_hunt, beside_ids,
    configure, depart, fake, join_round, lander_pass, queue, ready, repo, run_until,
    running_in, state_of, through)

from moxi_rounds import batching, ci, queue_ci, queue_file, queue_view, write
from moxi_rounds import settings as own

THIRD = "proj-a/c-round"


def configure_cap(configure, cap: int) -> None:
    configure(f'batches_at_once = {cap}\n'
              'ci = { workflows = ["ci.yml"], local = "none" }')


def make_stack(ready, fake, lander_pass):
    """Build a pending lower batch and one batch on its candidate."""
    fake.word = ci.PENDING
    ready()
    lander_pass()
    ready(OTHER, branch="other", file="other.txt")
    lander_pass()
    running = queue().running_batches()
    assert len(running) == 2
    lower, upper = running
    assert upper.on == lower.id
    assert upper.main == lower.candidate
    assert upper.id.startswith(f"{str(lower.candidate)[:12]}-")
    return lower, upper


def pass_obj(fake):
    return batching._Pass("proj-a", settings=own.load(), candidate_ci=fake, env=None,
                          comms=None, say=lambda _line: None, clock=lambda: 0.0)


def test_a_batch_built_on_the_running_candidate_lands_after_it_by_fast_forward(
        repo, ready, fake, lander_pass, configure):
    configure_cap(configure, 2)
    lower, upper = make_stack(ready, fake, lander_pass)
    fake.words[str(lower.candidate)] = ci.GREEN
    fake.words[str(upper.candidate)] = ci.GREEN

    lander_pass()

    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert queue().member(OTHER, "B1").state == queue_file.LANDED
    assert repo.rev("main") == upper.candidate
    assert queue().running_batches() == []
    built = next(one for one in queue().events
                 if one.get("event") == queue_file.BATCH and one.get("id") == upper.id)
    assert built["on"] == lower.id and built["main"] == lower.candidate


def test_the_default_cap_keeps_the_next_member_waiting_as_before(
        ready, fake, lander_pass, configure):
    configure()
    fake.word = ci.PENDING
    ready()
    lander_pass()
    ready(OTHER, branch="other", file="other.txt")

    lander_pass()

    assert len(queue().running_batches()) == 1
    assert queue().member(OTHER, "B1").state == queue_file.QUEUED
    assert "stack: 1/1 batches running; members wait at batches_at_once" in \
        queue_view.lines(queue(), lander_runs=False, batches_at_once=1)


def test_the_queue_names_the_batch_below_and_the_stack_at_its_cap(
        ready, fake, lander_pass, configure):
    configure_cap(configure, 2)
    lower, upper = make_stack(ready, fake, lander_pass)
    ready(THIRD, branch="third", file="third.txt")

    said = queue_view.lines(queue(), lander_runs=False, batches_at_once=2)

    assert any(f"batch {upper.id} on {str(lower.candidate)[:12]}" in line
               and f", on {lower.id}" in line for line in said)
    assert "stack: 2/2 batches running; members wait at batches_at_once" in said


@pytest.mark.parametrize("reading", [ci.RED, queue_ci.CANCELLED, ci.ABSENT])
def test_a_bad_reading_on_the_newest_batch_blocks_a_stack(
        ready, fake, lander_pass, configure, reading):
    configure_cap(configure, 2)
    fake.word = ci.PENDING
    ready()
    lander_pass()
    lower = queue().running()
    queue_file.append("proj-a", {"event": queue_file.RUN, "batch": lower.id,
                                  "kind": batching.READ, "reading": reading,
                                  "runs": ["101"]})
    ready(OTHER, branch="other", file="other.txt")

    lander_pass()

    assert len(queue().running_batches()) == 1
    assert queue().member(OTHER, "B1").state == queue_file.QUEUED


def test_a_conflict_with_the_batch_below_names_its_member(
        ready, fake, lander_pass, configure):
    configure_cap(configure, 2)
    fake.word = ci.PENDING
    ready(file="same.txt", text="lower")
    lander_pass()
    ready(OTHER, branch="other", file="same.txt", text="upper")

    lander_pass()

    member = queue().member(OTHER, "B1")
    assert member.state == queue_file.EJECTED
    assert member.blocker == f"{ROUND} B1"
    assert f"conflict with {ROUND} B1" in str(member.reason)


@pytest.mark.parametrize("why", [
    batching.RED_WHY,
    batching.SPLIT_WHY,
    "rebuilt without proj-a/a-round B1",
    batching.MOVED_WHY,
    batching.PAUSED_WHY,
    batching.ABSENT_WHY,
    batching.SCAN_WHY,
])
def test_a_kill_after_the_lower_batch_ends_is_cascaded_on_the_next_pass(
        repo, ready, fake, lander_pass, configure, why):
    configure_cap(configure, 2)
    lower, upper = make_stack(ready, fake, lander_pass)
    pass_obj(fake).end_batch(lower, why)
    assert queue().batch(upper.id).ended is False

    lander_pass()

    ended = queue().batch(upper.id)
    cascade = f"the batch below, {lower.id}, ended: {why}"
    assert ended.ended and ended.why == cascade
    assert queue().member(OTHER, "B1").state == queue_file.QUEUED
    assert upper.branch in fake.removed
    assert repo.git("branch", "--list", upper.branch) == ""


def test_a_kill_during_a_middle_cascade_finishes_it_and_its_descendant(
        repo, ready, fake, lander_pass, configure, tmp_path):
    configure_cap(configure, 3)
    lower, middle = make_stack(ready, fake, lander_pass)
    ready(THIRD, branch="third", file="third.txt")
    lander_pass()
    top = queue().running_batches()[-1]
    assert top.on == middle.id
    pass_obj(fake).end_batch(lower, batching.RED_WHY)

    lander = pass_obj(fake)

    def killed(*_args):
        raise Killed

    lander.mirror = killed
    with pytest.raises(Killed):
        lander.batches(queue())
    assert queue().batch(middle.id).ended is False

    lander_pass()

    middle_ended = queue().batch(middle.id)
    top_ended = queue().batch(top.id)
    assert middle_ended.ended and middle_ended.why == \
        f"the batch below, {lower.id}, ended: {batching.RED_WHY}"
    assert top_ended.ended and top_ended.why == \
        f"the batch below, {middle.id}, ended: {middle_ended.why}"
    assert queue().member(OTHER, "B1").state == queue_file.QUEUED
    assert queue().member(THIRD, "B1").state == queue_file.QUEUED
    assert f"back from batch {middle.id}" in back_from(tmp_path, OTHER, middle.id)
    assert f"back from batch {top.id}" in back_from(tmp_path, THIRD, top.id)
    assert middle.branch in fake.removed and top.branch in fake.removed
    assert repo.git("branch", "--list", middle.branch) == ""
    assert repo.git("branch", "--list", top.branch) == ""


def test_a_stack_above_a_held_parent_cascades(
        ready, fake, lander_pass, configure):
    configure_cap(configure, 2)
    lower, upper = make_stack(ready, fake, lander_pass)
    member = queue().member(ROUND, "B1")
    pass_obj(fake).hold(lower, member, [
        {"job": "linux", "test": "tests/test_one.py::test_one"}], "not compared")
    fake.full_read_fails = True

    lander_pass()

    ended = queue().batch(upper.id)
    assert ended.why == f"the batch below, {lower.id}, ended: {batching.HELD_WHY}"
    assert queue().member(ROUND, "B1").state == queue_file.HELD


@pytest.mark.parametrize("how", DEPARTURES)
def test_a_departure_while_green_behind_rebuilds_the_survivor_in_the_same_pass(
        ready, fake, lander_pass, configure, how):
    configure_cap(configure, 2)
    fake.word = ci.PENDING
    ready()
    lander_pass()
    ready(OTHER, branch="other", file="other.txt")
    third = ready(THIRD, branch="third", file="third.txt")
    lander_pass()
    lower, upper = queue().running_batches()
    assert [one[0] for one in upper.members] == [OTHER, THIRD]
    fake.words[str(lower.candidate)] = ci.PENDING
    fake.words[str(upper.candidate)] = ci.GREEN
    lander_pass()
    assert queue().batch(upper.id).ended is False
    depart(how, third, THIRD)

    lander_pass()

    assert queue().batch(upper.id).why == "a member left"
    assert queue().member(THIRD, "B1").state == queue_file.LEFT
    survivor = next(one for one in queue().running_batches() if one.source is not None)
    assert [one[0] for one in survivor.members] == [OTHER]


def test_split_halves_run_alone_and_never_take_a_stacked_batch(
        ready, fake, lander_pass, configure):
    configure_cap(configure, 3)
    fake.word = ci.PENDING
    ready()
    ready(OTHER, branch="other", file="other.txt")
    lander_pass()
    whole = queue().running()
    queue_file.append("proj-a", {
        "event": queue_file.BATCH, "state": queue_file.ENDED, "id": whole.id,
        "why": batching.SPLIT_WHY, "regroups": [[list(one)] for one in whole.members]})
    lander_pass()
    halves = queue().running_batches()
    assert len(halves) == 2 and all(one.source is not None for one in halves)
    ready(THIRD, branch="third", file="third.txt")

    lander_pass()

    assert len(queue().running_batches()) == 2
    assert queue().member(THIRD, "B1").state == queue_file.QUEUED


def red_upper_while_lower_runs(lower, upper, fake, lander_pass) -> None:
    fake.failed = [{"job": "linux", "test": "tests/test_one.py::test_one"}]
    fake.words[str(lower.candidate)] = ci.PENDING
    fake.words[str(upper.candidate)] = ci.RED
    lander_pass(1.0)
    fake.words[str(upper.candidate)] = ci.PENDING
    lander_pass(2.0)
    fake.words[str(upper.candidate)] = ci.RED
    lander_pass(3.0)


def test_a_red_stacked_batch_reruns_then_waits_for_the_batch_below(
        ready, fake, lander_pass, configure):
    configure_cap(configure, 2)
    lower, upper = make_stack(ready, fake, lander_pass)

    red_upper_while_lower_runs(lower, upper, fake, lander_pass)

    assert queue().waiting_on["reason"] == f"the batch below, {lower.id}, to land"
    assert len(queue().running_batches()) == 2
    assert not any(ref == "ci/main" for _commit, ref in fake.pushes)


def test_a_red_stack_compares_its_recorded_base_after_main_moves_again(
        repo, ready, fake, lander_pass, configure):
    configure_cap(configure, 2)
    lower, upper = make_stack(ready, fake, lander_pass)
    red_upper_while_lower_runs(lower, upper, fake, lander_pass)
    pass_obj(fake).land(lower, target="main")
    queue_file.append("proj-a", {
        "event": queue_file.GREEN, "head": upper.main, "run": ["202"]})
    repo.commit("later.txt", "main moved after the lower batch landed")

    lander_pass(4.0)

    assert queue().batch(lower.id).why == batching.LANDED_WHY
    assert queue().batch(upper.id).why == batching.CONFIRM_WHY
    assert queue().member(OTHER, "B1").state == queue_file.IN_BATCH
    assert queue().running().role == batching.CONFIRMATION
    assert upper.main not in fake.full_reads
    assert not any(ref == "ci/main" for _commit, ref in fake.pushes)


def test_a_green_stack_lands_through_the_lower_batchs_carry(
        repo, ready, fake, lander_pass, configure):
    configure_cap(configure, 2)
    lower, upper = make_stack(ready, fake, lander_pass)
    repo.commit("hand.txt", "main moved")
    fake.words[str(lower.candidate)] = ci.GREEN
    fake.words[str(upper.candidate)] = ci.GREEN

    through(fake, lander_pass)
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    through(fake, lander_pass)

    assert queue().member(OTHER, "B1").state == queue_file.LANDED
    lower_carry = next(one for one in queue().batch(lower.id).runs
                       if one.get("kind") == batching.CARRY and one.get("carried"))
    upper_carry = next(one for one in queue().batch(upper.id).runs
                       if one.get("kind") == batching.CARRY and one.get("carried"))
    assert upper_carry["paths"] == ["hand.txt"]
    assert upper_carry["ignored"] == {"batch": [], "main": []}
    assert "reach" not in upper_carry
    assert upper_carry["onto"] == lower_carry["commit"]
    assert repo.rev("main") == upper_carry["commit"]
    assert [one["argv"][-1] for one in fake.checks] == [str(lower.main), str(upper.main)]
    assert [one["values"]["tip"] for one in fake.checks] == [lower_carry["commit"],
                                                             upper_carry["commit"]]


def test_a_red_stack_ends_when_the_batch_below_lands_carried(
        repo, ready, fake, lander_pass, configure):
    configure_cap(configure, 2)
    lower, upper = make_stack(ready, fake, lander_pass)
    red_upper_while_lower_runs(lower, upper, fake, lander_pass)
    repo.commit("hand.txt", "main moved")
    fake.words[str(lower.candidate)] = ci.GREEN
    fake.words[str(upper.candidate)] = ci.RED

    through(fake, lander_pass, 4.0)

    assert queue().batch(lower.id).why == batching.LANDED_WHY
    assert queue().batch(upper.id).why == batching.MOVED_WHY
    assert queue().member(OTHER, "B1").state == queue_file.QUEUED
    assert queue().waiting_on is None
    assert not any(one.get("kind") == batching.CARRY for one in queue().batch(upper.id).runs)
    assert not any(ref == "ci/main" for _commit, ref in fake.pushes)


@pytest.mark.parametrize("carried", [True, False], ids=["carried", "shared"])
def test_a_beside_batch_the_hunt_landed_under_is_carried_or_rebuilt_and_no_hunt_group_is(
        repo, ready, fake, configure, lander_pass, carried):
    configure('ci = { workflows = ["ci.yml"], local = "none" }\n'
              + ("" if carried else 'shared_paths = ["m1.txt"]\n'))
    parent, (first, second), beside, now = beside_hunt(repo, ready, fake, lander_pass)
    fifth = "proj-a/r5-round"
    fake.words[str(first.candidate)] = ci.GREEN
    fake.words[str(beside.candidate)] = ci.GREEN
    lander_pass(now)
    assert queue().batch(first.id).why == batching.LANDED_WHY
    assert not queue().batch(beside.id).ended
    fake.words[str(second.candidate)] = ci.RED
    now = run_until(lander_pass, now + STEP_S, lambda: queue().batch(second.id).ended)
    assert queue().batch(second.id).why == batching.HALVED_WHY
    ended = queue().batch(beside.id)
    halves = running_in(parent)
    assert len(halves) == 2
    hunt = [one for one in queue().batches if queue().trees().root(one).id == parent]
    assert not any(one.why == batching.MOVED_WHY or any(
        run.get("kind") == batching.CARRY for run in one.runs) for one in hunt)
    if carried:
        # The beside batch's carry starts its check as the pass's last step, after the
        # halves were built, so they stand on the head it was carried onto; the next
        # pass lands it first.
        built_on = repo.rev("main")
        assert not ended.ended
        lander_pass(now)
        ended = queue().batch(beside.id)
        assert ended.why == batching.LANDED_WHY and state_of(fifth) == queue_file.LANDED
        (carry,) = [run for run in ended.runs if run.get("kind") == batching.CARRY]
        assert carry["carried"] is True and carry["check"]["kind"] == "scoped"
        assert carry["onto"] == built_on
        assert {one.main for one in halves} == {built_on}
    else:
        assert ended.why == batching.MOVED_WHY
        lander_pass(now)
        assert batch_of(fifth).beside and batch_of(fifth).id != beside.id


def test_nothing_stacks_on_a_beside_batch_while_a_hunt_runs_and_one_stacked_later_lands_after(
        repo, ready, fake, lander_pass, configure):
    configure_cap(configure, 3)
    _parent, halves, beside, now = beside_hunt(repo, ready, fake, lander_pass)
    sixth = join_round(ready, 6)
    lander_pass(now)
    assert state_of(sixth) == queue_file.QUEUED
    assert not any(one.on == beside.id for one in queue().batches)
    for name in ("proj-a/r1-round", "proj-a/r2-round", "proj-a/r3-round",
                 "proj-a/r4-round"):
        depart("leave", None, name)
    run_until(lander_pass, now + STEP_S, lambda: state_of(sixth) != queue_file.QUEUED,
              most=3)
    stacked = batch_of(sixth)
    assert stacked.on == beside.id and not stacked.beside
    assert all(queue().batch(one.id).ended for one in halves)
    fake.words[str(beside.candidate)] = ci.GREEN
    fake.words[str(stacked.candidate)] = ci.GREEN
    lander_pass(now + 4 * STEP_S)
    assert [queue().batch(one).why for one in (beside.id, stacked.id)] == [
        batching.LANDED_WHY, batching.LANDED_WHY]
    assert repo.rev("main") == stacked.candidate


def _built(n: int, **fields) -> dict:
    return {"event": queue_file.BATCH, "state": queue_file.BUILT, "id": f"b-{n}", "n": n,
            "main": "m" * 40, "branch": f"queue-b-{n}", "candidate": "c" * 40,
            "members": [{write.ROUND: f"p/r{n}", "stage": "B1", "tip": "t" * 40}], **fields}


def _ended(n: int, why: str) -> dict:
    return {"event": queue_file.BATCH, "state": queue_file.ENDED, "id": f"b-{n}",
            "why": why}


def test_the_queue_names_what_keeps_waiting_members_from_a_beside_batch():
    waits = {"event": queue_file.JOIN, write.ROUND: "p/waits", "stage": "B1",
             "tip": "w" * 40}
    hunt = [_built(1), _ended(1, batching.HALVED_WHY),
            _built(2, source=["b-1", 0], role=batching.HALF),
            _built(3, source=["b-1", 1], role=batching.HALF)]
    two = hunt + [_built(4, beside=True), _ended(4, batching.HALVED_WHY),
                  _built(5, source=["b-4", 0], role=batching.HALF), waits]
    said = queue_view.lines(queue_file.fold("proj-a", two), lander_runs=False)
    assert "beside: 2 hunts running (b-1, b-4); members wait until one ends" in said
    unique = hunt + [_built(4, beside=True), _ended(4, batching.DIAGNOSING_WHY),
                     _built(5, source=["b-4", 0], role=batching.REST), waits]
    said = queue_view.lines(queue_file.fold("proj-a", unique), lander_runs=False)
    assert ("beside: batch b-4's tree holds the beside place; members wait until it "
            "ends") in said
    open_place = queue_view.lines(queue_file.fold("proj-a", hunt + [waits]),
                                  lander_runs=False)
    plain = queue_view.lines(queue_file.fold("proj-a", [_built(1), waits]),
                             lander_runs=False)
    for lines in (open_place, plain):
        assert not any(line.startswith("beside:") for line in lines)
    assert "stack: 1/1 batches running; members wait at batches_at_once" in plain
