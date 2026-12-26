"""Stacked merge-queue batches: their base, landing order, cascade, red wait, cap,
split halves, carry through a lower batch, records, refs, and queue view; and a batch
beside a hunt: its carry, the stack on it (urgent members while the hunt runs, any once
it ends), and the queue's beside line."""

from __future__ import annotations

import threading

import pytest
from test_queue_batch import (  # noqa: F401 -- fixtures
    DEPARTURES, IN_SCOPED, OTHER, ROUND, STEP_S, Killed, back_from, batch_of, beside_hunt,
    beside_ids, built_event, configure, depart, fake, halve_four, join_round, lander_pass,
    queue, ready, repo, run_until, running_in, state_of, through)

from moxi_rounds import batching, ci, joining, queue_ci, queue_file, queue_view, write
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
    # Sure to end, the red stack ended during the lower batch's check, and its member
    # was built again on the lower batch's merge.
    again = queue().batch(queue().member(OTHER, "B1").batch)
    assert again.id != upper.id and again.main == repo.rev("main")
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
    # A pass that starts the beside batch's carry builds nothing after it, so the
    # halves are built at the pass that lands the carry, on the head it made.
    now = run_until(lander_pass, now + STEP_S, lambda: queue().batch(second.id).ended
                    and len(running_in(parent)) == 2)
    assert queue().batch(second.id).why == batching.HALVED_WHY
    ended = queue().batch(beside.id)
    halves = running_in(parent)
    assert len(halves) == 2
    hunt = [one for one in queue().batches if queue().trees().root(one).id == parent]
    assert not any(one.why == batching.MOVED_WHY or any(
        run.get("kind") == batching.CARRY for run in one.runs) for one in hunt)
    if carried:
        assert ended.why == batching.LANDED_WHY and state_of(fifth) == queue_file.LANDED
        (carry,) = [run for run in ended.runs if run.get("kind") == batching.CARRY]
        assert carry["carried"] is True and carry["check"]["kind"] == "scoped"
        assert {one.main for one in halves} == {repo.rev("main")}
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


# -- a stack beside a hunt ---------------------------------------------------------------

def stacked_on(batch_id: str) -> list[queue_file.Batch]:
    return [one for one in queue().batches if one.on == batch_id]


def beside_line_of(batches_at_once: int) -> str | None:
    return next((line for line in queue_view.lines(queue(), lander_runs=False,
                                                   batches_at_once=batches_at_once)
                 if line.startswith("beside:")), None)


def test_an_urgent_member_stacks_on_the_beside_batch_at_once_and_no_other_member_does(
        repo, ready, fake, lander_pass, configure):
    configure_cap(configure, 2)
    _parent, halves, beside, now = beside_hunt(repo, ready, fake, lander_pass)
    repo.git("branch", "next")
    configure('into = "next"\nbatches_at_once = 2\n'
              'ci = { workflows = ["ci.yml"], local = "none" }')
    elsewhere = join_round(ready, 8, urgent=True)
    configure_cap(configure, 2)
    plain = join_round(ready, 6)
    urgent = join_round(ready, 7, urgent=True)
    pushes = len(fake.pushes)

    lander_pass(now)

    stacked = batch_of(urgent)
    built = built_event(stacked.id)
    assert built["on"] == beside.id and "beside" not in built and "source" not in built
    assert stacked.main == beside.candidate and stacked.target == beside.target
    assert [one[0] for one in stacked.members] == [urgent]
    assert any(commit == stacked.candidate for commit, _ref in fake.pushes[pushes:])
    assert state_of(plain) == queue_file.QUEUED
    assert state_of(elsewhere) == queue_file.QUEUED
    assert not any(queue().batch(one.id).ended for one in (*halves, beside))


@pytest.mark.parametrize("cap", [1, 2, 3])
def test_the_beside_trees_batches_count_against_batches_at_once_among_themselves(
        repo, ready, fake, lander_pass, configure, cap):
    configure_cap(configure, cap)
    _parent, halves, beside, now = beside_hunt(repo, ready, fake, lander_pass)
    sixth = join_round(ready, 6, urgent=True)
    lander_pass(now)
    if cap == 1:
        assert state_of(sixth) == queue_file.QUEUED and stacked_on(beside.id) == []
        assert beside_line_of(1) == (
            f"beside: batch {beside.id}'s tree holds the beside place, 1/1 batches "
            "running; urgent members wait at batches_at_once, the others until it ends")
        return
    first = batch_of(sixth)
    assert first.on == beside.id
    seventh = join_round(ready, 7, urgent=True)

    lander_pass(now + STEP_S)

    if cap == 2:
        assert state_of(seventh) == queue_file.QUEUED and stacked_on(first.id) == []
        assert beside_line_of(2) == (
            f"beside: batch {beside.id}'s tree holds the beside place, 2/2 batches "
            "running; urgent members wait at batches_at_once, the others until it ends")
    else:
        second = batch_of(seventh)
        assert second.on == first.id and second.main == first.candidate
        assert not second.beside
    assert not any(queue().batch(one.id).ended for one in halves)


@pytest.mark.parametrize("stacked_word", [ci.GREEN, ci.RED])
def test_a_stack_beside_a_hunt_waits_for_the_hunt_and_follows_the_beside_batchs_carry(
        repo, ready, fake, lander_pass, configure, stacked_word):
    configure_cap(configure, 2)
    _parent, (first, second), beside, now = beside_hunt(repo, ready, fake, lander_pass)
    fifth = "proj-a/r5-round"
    urgent = join_round(ready, 6, urgent=True)
    lander_pass(now)
    stacked = batch_of(urgent)
    assert stacked.on == beside.id
    fake.words[str(beside.candidate)] = ci.GREEN
    fake.words[str(stacked.candidate)] = stacked_word
    now = run_until(lander_pass, now + STEP_S,
                    lambda: queue().waiting_on is not None, most=4) \
        if stacked_word == ci.RED else now + STEP_S
    lander_pass(now)
    assert not queue().batch(beside.id).ended and not queue().batch(stacked.id).ended
    fake.words[str(first.candidate)] = ci.GREEN

    lander_pass(now + STEP_S)

    assert queue().batch(first.id).why == batching.LANDED_WHY
    assert not queue().batch(beside.id).ended and not queue().batch(stacked.id).ended
    for name, _stage, _tip in second.members:
        joining.leave(name, "B1", by="coder")
    run_until(lander_pass, now + 2 * STEP_S,
              lambda: queue().batch(stacked.id).ended and queue().batch(beside.id).ended,
              most=8)
    landed = queue().batch(beside.id)
    assert landed.why == batching.LANDED_WHY and state_of(fifth) == queue_file.LANDED
    (carry,) = [run for run in landed.runs if run.get("kind") == batching.CARRY]
    assert carry["carried"] is True and carry["onto"] == first.candidate
    ended = queue().batch(stacked.id)
    if stacked_word == ci.GREEN:
        assert ended.why == batching.LANDED_WHY and state_of(urgent) == queue_file.LANDED
        (upper,) = [run for run in ended.runs if run.get("kind") == batching.CARRY]
        assert upper["carried"] is True and upper["onto"] == carry["commit"]
        assert repo.rev("main") == upper["commit"]
        landings = [one.get(write.ROUND) for one in queue().events
                    if one.get("event") == queue_file.LANDED]
        assert landings.index(fifth) < landings.index(urgent)
    else:
        # Sure to end, the red stack ended during the beside batch's check.
        assert ended.why == batching.MOVED_WHY and state_of(urgent) != queue_file.LANDED
        assert not any(run.get("kind") == batching.CARRY for run in ended.runs)
        assert repo.rev("main") == carry["commit"]
        assert not any(ref == "ci/main" for _commit, ref in fake.pushes)


def test_a_beside_batch_halved_ends_its_stack_and_nothing_stacks_while_two_hunts_run(
        repo, ready, fake, lander_pass, configure):
    configure_cap(configure, 2)
    parent, _halves, beside, now = beside_hunt(repo, ready, fake, lander_pass, members=2)
    urgent = join_round(ready, 7, urgent=True)
    lander_pass(now)
    stacked = batch_of(urgent)
    assert stacked.on == beside.id
    fake.words[str(beside.candidate)] = ci.RED
    now = run_until(lander_pass, now + STEP_S, lambda: queue().batch(beside.id).ended)
    assert queue().batch(beside.id).why == batching.HALVED_WHY

    lander_pass(now)

    assert queue().batch(stacked.id).why == (
        f"the batch below, {beside.id}, ended: {batching.HALVED_WHY}")
    assert state_of(urgent) == queue_file.QUEUED
    assert [one.id for one in queue().trees().hunts()] == [parent, beside.id]
    assert beside_ids() == [beside.id]
    assert not any(one.on is not None for one in queue().running_batches())
    assert beside_line_of(2) == (f"beside: 2 hunts running ({parent}, {beside.id}); "
                                 "members wait until one ends")


def test_while_paused_a_group_the_pause_keeps_back_leaves_an_urgent_member_a_stack_beside(
        repo, ready, fake, lander_pass, configure):
    configure_cap(configure, 2)
    _parent, _names, (first, second), _said = halve_four(repo, ready, fake, lander_pass,
                                                         [IN_SCOPED])
    pass_obj(fake).pause("a test pause", first)
    assert queue().batch(first.id).why == batching.PAUSED_WHY and queue().paused
    fifth = join_round(ready, 5, urgent=True)
    lander_pass(3 * STEP_S)
    beside = batch_of(fifth)
    assert beside.beside
    urgent = join_round(ready, 6, urgent=True)

    lander_pass(4 * STEP_S)

    assert batch_of(urgent).on == beside.id
    assert not queue().batch(second.id).ended
    assert [source for source, _members in queue().regrouped()] == [(first.id, 0)]


def test_no_stack_is_built_beside_while_a_carrys_check_runs_and_the_pass_after_builds_it(
        repo, ready, fake, lander_pass, configure):
    configure_cap(configure, 2)
    _parent, (first, second), beside, now = beside_hunt(repo, ready, fake, lander_pass)
    urgent = join_round(ready, 6, urgent=True)
    gate = fake.check_gate = threading.Event()
    repo.commit("hand.txt", "main moved")
    fake.words[str(first.candidate)] = ci.GREEN

    lander_pass(now)
    assert len(fake.started) == 1 and not fake.started[0].ended()
    lander_pass(now + 1)

    assert state_of(urgent) == queue_file.QUEUED and stacked_on(beside.id) == []
    gate.set()
    fake.started[0].wait(fake.GATE_S)
    lander_pass(now + 2)
    assert queue().batch(first.id).why == batching.LANDED_WHY
    assert not queue().batch(second.id).ended
    assert batch_of(urgent).on == beside.id


HUNT = [_built(1), _ended(1, batching.HALVED_WHY),
        _built(2, source=["b-1", 0], role=batching.HALF),
        _built(3, source=["b-1", 1], role=batching.HALF)]


def _join(name: str, *, urgent: bool) -> dict:
    return {"event": queue_file.JOIN, write.ROUND: name, "stage": "B1", "tip": "w" * 40,
            "urgent": urgent}


def _run(n: int, kind: str, **fields) -> dict:
    return {"event": queue_file.RUN, "batch": f"b-{n}", "kind": kind, **fields}


def stacks_asked(fake, events: list[dict]) -> list[tuple[str | None, list[str]]]:
    """The batches `stack_beside` asks `build` for on the queue `events` fold to: each
    one's `on` and its members' rounds."""
    lander = pass_obj(fake)
    asked: list[tuple[str | None, list[str]]] = []

    def build(_queue, members, **fields):
        asked.append((fields.get("on"), [one.name for one in members]))

    lander.build = build
    lander.stack_beside(queue_file.fold("proj-a", events))
    return asked


@pytest.mark.parametrize(("runs", "stacks"), [
    ([], False),
    ([{"kind": batching.PUSHED}], True),
    ([{"kind": batching.PUSHED}, {"kind": batching.READ, "reading": ci.RED}], False),
    ([{"kind": batching.PUSHED},
      {"kind": batching.READ, "reading": queue_ci.CANCELLED}], False),
    ([{"kind": batching.PUSHED}, {"kind": batching.READ, "reading": ci.ABSENT}], False),
    ([{"kind": batching.PUSHED}, {"kind": batching.LOCAL, "exit_code": 1}], False),
    ([{"kind": batching.PUSHED}, {"kind": batching.LOCAL, "exit_code": 0}], True),
], ids=["not pushed", "pushed", "red", "cancelled", "absent", "red local", "green local"])
def test_a_stack_stands_on_a_beside_batch_only_once_pushed_with_no_bad_reading(
        repo, fake, configure, runs, stacks):
    configure_cap(configure, 2)
    events = [*HUNT, _built(4, beside=True, target="main"),
              *(_run(4, **one) for one in runs),
              _join("p/plain", urgent=False), _join("p/urgent", urgent=True)]
    assert stacks_asked(fake, events) == ([("b-4", ["p/urgent"])] if stacks else [])


@pytest.mark.parametrize(("why", "role"), [(batching.DIAGNOSING_WHY, batching.REST),
                                           ("a member left", None)],
                         ids=["diagnosing rest", "survivors"])
def test_no_stack_stands_on_a_source_group_of_the_beside_tree(
        repo, fake, configure, why, role):
    configure_cap(configure, 3)
    events = [*HUNT, _built(4, beside=True, target="main"), _ended(4, why),
              _built(5, source=["b-4", 0], target="main",
                     **({} if role is None else {"role": role})),
              _run(5, batching.PUSHED), _join("p/urgent", urgent=True)]
    assert stacks_asked(fake, events) == []


def test_the_beside_line_says_whether_urgent_members_stack_on_the_beside_tree():
    waits = _join("p/waits", urgent=False)
    room = queue_file.fold("proj-a", [*HUNT, _built(4, beside=True), waits])
    assert queue_view.beside_line(room, batches_at_once=2) == (
        "beside: batch b-4's tree holds the beside place, 1/2 batches running; urgent "
        "members stack on it, the others wait until it ends")
    full = queue_file.fold("proj-a", [*HUNT, _built(4, beside=True), _built(5, on="b-4"),
                                      waits])
    assert queue_view.beside_line(full, batches_at_once=2) == (
        "beside: batch b-4's tree holds the beside place, 2/2 batches running; urgent "
        "members wait at batches_at_once, the others until it ends")
    assert queue_view.beside_line(full, batches_at_once=3).endswith(
        "2/3 batches running; urgent members stack on it, the others wait until it ends")


# -- the critical hold -------------------------------------------------------------------

ALONE_SET = {"runs": "alone", "lands_while_paused": True, "side": "before"}


def raised(name: str) -> dict:
    return {"event": queue_file.LEVEL, write.ROUND: name, "stage": "B1",
            "level": "critical", "as_set": ALONE_SET, "rank": 0}


@pytest.mark.parametrize("alone", [False, True], ids=["batched", "alone"])
def test_a_stack_never_stands_on_a_batch_built_alone(repo, fake, alone):
    found = queue_file.fold("proj-a", [_built(1, alone=alone, target="main"),
                                       _run(1, batching.PUSHED)])
    assert pass_obj(fake).stackable(found.batch("b-1")) is not alone


def test_nothing_stacks_on_a_running_alone_batch(repo, ready, fake, lander_pass, configure):
    configure_cap(configure, 2)
    fake.word = ci.PENDING
    ready()
    queue_file.append("proj-a", raised(ROUND))
    lander_pass()
    (alone,) = queue().running_batches()
    assert alone.alone
    ready(OTHER, branch="other", file="other.txt")
    lander_pass()
    lander_pass()
    assert [one.id for one in queue().running_batches()] == [alone.id]
    assert stacked_on(alone.id) == []
    assert queue().member(OTHER, "B1").state == queue_file.QUEUED


def test_nothing_stacks_on_a_batch_let_finish_under_the_critical_hold(
        repo, ready, fake, lander_pass, configure):
    configure_cap(configure, 2)
    for index in range(5):
        for event in (
                {"event": queue_file.BATCH, "state": queue_file.BUILT, "id": f"old-{index}",
                 "n": 0, "main": "0" * 40, "branch": f"queue-old-{index}",
                 "candidate": "0" * 40, "target": "main", "members": []},
                {"event": queue_file.RUN, "batch": f"old-{index}",
                 "kind": batching.PUSHED, "pushed_s": 0.0},
                {"event": queue_file.RUN, "batch": f"old-{index}", "kind": batching.READ,
                 "reading": ci.GREEN, "at_s": 60.0},
                {"event": queue_file.BATCH, "state": queue_file.ENDED, "id": f"old-{index}",
                 "why": batching.LANDED_WHY, "keeps_members": True}):
            queue_file.append("proj-a", event)
    fake.word = ci.PENDING
    ready()
    lander_pass()
    lower = queue().running()
    assert not lower.alone and [one[0] for one in lower.members] == [ROUND]
    ready(OTHER, branch="other", file="other.txt")
    queue_file.append("proj-a", raised(OTHER))
    ready(THIRD, branch="third", file="third.txt")
    lander_pass()
    (record,) = [one for one in queue().batch(lower.id).runs
                 if one.get("kind") == batching.DECIDED]
    assert record["decision"] == "finish"
    lander_pass()
    assert [one.id for one in queue().running_batches()] == [lower.id]
    assert stacked_on(lower.id) == []
    assert queue().member(THIRD, "B1").state == queue_file.QUEUED
