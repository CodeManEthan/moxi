"""The next batch going on while a carry's check runs: the carry's merge made once and
kept, the next batch built and pushed on the commit the target will be at, the cap of a
short pass, the batches that end, what stays off and what the queue says; and a
survivors group built so, its place in the trees and what becomes of it."""

from __future__ import annotations

import pytest
from test_queue_batch import (  # noqa: F401 -- fixtures
    OTHER, ROUND, busy_round, configure, fake, lander_pass, queue, ready, release_busy,
    repo, through)
from test_queue_carry import (_stop_landing, a_new_lander, carry_checks, configure_with,
                              forget_carries, gated, moved, recording)
from test_queue_stack import (configure_cap, make_stack, pass_obj, raised,
                              red_upper_while_lower_runs)

from moxi_rounds import (batching, ci, joining, levels, queue_file, queue_view, settings,
                         write)


def merges(batch_id: str) -> list[dict]:
    return [one for one in queue().batch(batch_id).runs
            if one.get("kind") == batching.CARRY_MERGE]


def test_the_merge_is_made_once_and_kept_across_a_machine_end_and_a_new_lander(
        repo, ready, fake, lander_pass, monkeypatch):
    base, _candidate, _branch, head = moved(repo, ready, lander_pass)
    batch = queue().running()
    calls: list[str] = []
    recording(monkeypatch, calls, batching._Pass, "merge_onto", "merge")
    fake.check_code = batching.MACHINE_EXIT

    through(fake, lander_pass)

    (kept,) = merges(batch.id)
    commit = kept["commit"]
    assert (kept["onto"], kept["base"], kept["paths"]) == (head, base, ["hand.txt"])
    assert (kept["shared"], kept["meeting"]) == ([], [])
    assert kept["ignored"] == {"batch": [], "main": []}
    assert [one["commit"] for one in queue().batch(batch.id).runs
            if one.get("kind") == batching.CARRY_WAIT] == [commit]

    forget_carries()
    fake.check_code = 0
    through(fake, lander_pass, 1.0)

    assert calls == ["merge"]
    assert len(merges(batch.id)) == 1
    assert [one["values"]["tip"] for one in fake.checks] == [commit, commit]
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert repo.rev("main") == commit


def test_a_kept_merge_asks_the_path_rule_with_the_settings_of_its_pass(
        repo, ready, fake, lander_pass, configure):
    moved(repo, ready, lander_pass)
    batch = queue().running()
    fake.check_code = batching.MACHINE_EXIT
    through(fake, lander_pass)
    assert len(merges(batch.id)) == 1

    configure_with(configure, extra='shared_paths = ["hand.txt"]')
    fake.check_code = 0
    through(fake, lander_pass, 1.0)

    (carried,) = [one for one in queue().batch(batch.id).runs
                  if one.get("kind") == batching.CARRY]
    assert carried["carried"] is False
    assert carried["why"] == "main's change holds a shared path: hand.txt"
    assert queue().batch(batch.id).why == batching.MOVED_WHY
    assert len(fake.checks) == 1


def test_a_merge_made_ahead_between_failed_reads_keeps_their_count():
    failed = {"kind": batching.READ_FAILED, "said": "no answer"}
    runs = [{"kind": batching.PUSHED}, *[failed] * 4,
            {"kind": batching.CARRY_MERGE, "onto": "h" * 40, "commit": "k" * 40}, failed]

    assert len(batching._failed_reads(runs)) == 5


THIRD, FOURTH, FIFTH = "proj-a/c-round", "proj-a/d-round", "proj-a/e-round"


def join(ready, name: str) -> None:
    ready(name, branch=name.split("/")[1], file=f"{name.split('/')[1]}.txt")


def batch_of(name: str):
    return queue().batch(queue().member(name, "B1").batch)


def carried_alone(repo, ready, fake, lander_pass, configure, cap: int = 2):
    """A green batch alone at `cap`, main moved under it, a member waiting, and the
    pass that starts the carry's check, held by a gate. The batch, the gate and the
    check's start."""
    configure_cap(configure, cap)
    ready()
    lander_pass()
    lower = queue().running()
    repo.commit("hand.txt", "a hand commit on main")
    join(ready, OTHER)
    gate = gated(fake)
    fake.words[str(lower.candidate)] = ci.GREEN
    fake.word = ci.PENDING
    lander_pass(1.0)
    (started,) = carry_checks(lower.id)
    return lower, gate, started


def let_go(fake, gate) -> None:
    gate.set()
    assert fake.started[-1].wait(fake.GATE_S)


def test_the_next_member_is_built_on_the_merge_and_lands_after_it_with_no_check(
        repo, ready, fake, lander_pass, configure):
    lower, gate, started = carried_alone(repo, ready, fake, lander_pass, configure)
    merge = started["commit"]

    upper = batch_of(OTHER)
    assert upper.on == lower.id and upper.main == merge
    assert upper.id.startswith(f"{merge[:12]}-")
    assert fake.pushes[-1][0] == upper.candidate
    # The build used the lander's worktree: the carry's and its branch stay at the merge.
    carry_place = batching.carry_place_of(settings.load(), "proj-a")
    assert repo.git("-C", str(carry_place), "rev-parse", "HEAD") == merge
    assert repo.git("rev-parse", f"{lower.branch}-carry") == merge
    assert not fake.started[0].ended()

    fake.words[str(upper.candidate)] = ci.GREEN
    let_go(fake, gate)
    lander_pass(2.0)

    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert queue().member(OTHER, "B1").state == queue_file.LANDED
    assert repo.rev("main") == upper.candidate
    assert [one["values"]["tip"] for one in fake.checks] == [merge]


def test_a_green_stack_is_merged_onto_the_merge_ahead_and_its_carry_checks_that_commit(
        repo, ready, fake, lander_pass, configure, monkeypatch):
    configure_cap(configure, 2)
    lower, upper = make_stack(ready, fake, lander_pass)
    repo.commit("hand.txt", "a hand commit on main")
    join(ready, THIRD)
    gate = gated(fake)
    fake.words[str(lower.candidate)] = ci.GREEN
    fake.words[str(upper.candidate)] = ci.GREEN
    calls: list[str] = []
    recording(monkeypatch, calls, batching._Pass, "merge_onto", "merge")

    lander_pass(1.0)

    (started,) = carry_checks(lower.id)
    (ahead,) = merges(upper.id)
    assert ahead["onto"] == started["commit"]
    third = batch_of(THIRD)
    assert third.on == upper.id and third.main == ahead["commit"]
    fake.words[str(third.candidate)] = ci.GREEN

    let_go(fake, gate)
    for now in (2.0, 3.0, 4.0):
        lander_pass(now)

    assert calls == ["merge", "merge"]
    assert [one["values"]["tip"] for one in fake.checks] == [started["commit"],
                                                            ahead["commit"]]
    assert all(queue().member(name, "B1").state == queue_file.LANDED
               for name in (ROUND, OTHER, THIRD))
    assert repo.rev("main") == third.candidate


def test_the_cap_counts_batches_whose_deciding_jobs_still_run(
        repo, ready, fake, lander_pass, configure):
    lower, gate, _started = carried_alone(repo, ready, fake, lander_pass, configure)
    first = batch_of(OTHER)
    join(ready, THIRD)
    lander_pass(2.0)
    second = batch_of(THIRD)
    assert second.on == first.id and second.main == first.candidate

    join(ready, FOURTH)
    lander_pass(3.0)
    assert queue().member(FOURTH, "B1").state == queue_file.QUEUED

    fake.words[str(first.candidate)] = ci.GREEN
    lander_pass(4.0)
    assert batch_of(FOURTH).on == second.id
    assert not fake.started[0].ended()
    let_go(fake, gate)


def test_at_one_batch_at_once_nothing_is_built_during_the_check(
        repo, ready, fake, lander_pass, configure):
    _lower, gate, _started = carried_alone(repo, ready, fake, lander_pass, configure, 1)

    lander_pass(2.0)

    assert queue().member(OTHER, "B1").state == queue_file.QUEUED
    assert len(queue().batches) == 1
    let_go(fake, gate)


def test_a_refused_carry_ends_the_batch_on_its_merge_and_its_member_waits_again(
        repo, ready, fake, lander_pass, configure):
    lower, gate, _started = carried_alone(repo, ready, fake, lander_pass, configure)
    upper = batch_of(OTHER)
    fake.check_code = 1

    let_go(fake, gate)
    lander_pass(2.0)

    assert queue().batch(lower.id).why == batching.MOVED_WHY
    assert queue().batch(upper.id).why.startswith(f"the batch below, {lower.id}, ended")
    assert queue().member(OTHER, "B1").state != queue_file.LANDED
    assert upper.id not in [one.id for one in queue().running_batches()]


def test_main_moving_again_ends_the_batch_on_the_old_merge_and_builds_it_on_the_new(
        repo, ready, fake, lander_pass, configure):
    lower, gate, started = carried_alone(repo, ready, fake, lander_pass, configure)
    upper = batch_of(OTHER)
    repo.commit("hand-2.txt", "main moved again")

    lander_pass(2.0)

    assert queue().batch(upper.id).why == (
        f"the merge it stood on, {started['commit'][:12]}, was given up")
    newer = carry_checks(lower.id)[-1]
    assert newer["onto"] == repo.rev("main") and newer["commit"] != started["commit"]
    again = batch_of(OTHER)
    assert again.id != upper.id and again.main == newer["commit"]
    assert again.on == lower.id
    let_go(fake, gate)


def test_a_red_stack_with_its_failures_listed_ends_and_its_member_is_built_on_the_merge(
        repo, ready, fake, lander_pass, configure):
    configure_cap(configure, 2)
    lower, upper = make_stack(ready, fake, lander_pass)
    red_upper_while_lower_runs(lower, upper, fake, lander_pass)
    assert batching.FAILURES in [one.get("kind") for one in queue().batch(upper.id).runs]
    repo.commit("hand.txt", "a hand commit on main")
    gate = gated(fake)
    fake.words[str(lower.candidate)] = ci.GREEN

    lander_pass(4.0)

    (started,) = carry_checks(lower.id)
    assert queue().batch(upper.id).why == batching.MOVED_WHY
    again = batch_of(OTHER)
    assert again.id != upper.id and again.main == started["commit"]
    assert again.on == lower.id
    let_go(fake, gate)


@pytest.mark.parametrize("ends", ["meeting", "conflicting"])
def test_a_stack_that_cant_follow_the_merge_ends_and_its_member_is_built_on_the_merge(
        repo, ready, fake, lander_pass, configure, monkeypatch, ends):
    configure_cap(configure, 2)
    lower, upper = make_stack(ready, fake, lander_pass)
    repo.commit("other.txt" if ends == "meeting" else "hand.txt", "a hand commit on main")
    if ends == "conflicting":
        real = batching._Pass.merge_onto

        def merge_onto(self, batch, head):
            if batch.id == upper.id:
                return None, "the merge conflicts on other.txt", {}
            return real(self, batch, head)

        monkeypatch.setattr(batching._Pass, "merge_onto", merge_onto)
    join(ready, THIRD)
    gate = gated(fake)
    fake.words[str(lower.candidate)] = ci.GREEN
    fake.words[str(upper.candidate)] = ci.GREEN

    lander_pass(1.0)

    (started,) = carry_checks(lower.id)
    (refused,) = merges(upper.id)
    assert "commit" not in refused and refused["why"]
    assert queue().batch(upper.id).why == batching.MOVED_WHY
    third = batch_of(THIRD)
    assert third.main == started["commit"] and third.on == lower.id
    assert not fake.started[0].ended()
    let_go(fake, gate)


def test_a_survivors_group_beside_the_carried_batch_is_left_alone_and_nothing_is_built(
        repo, ready, fake, lander_pass, configure):
    configure_cap(configure, 3)
    fake.word = ci.PENDING
    ready()
    lander_pass()
    lower = queue().running()
    join(ready, OTHER)
    join(ready, THIRD)
    lander_pass()
    upper = batch_of(OTHER)
    assert upper.on == lower.id and len(upper.members) == 2
    # At the cap the survivors are built on the target's head, beside the lower batch.
    configure_cap(configure, 1)
    joining.leave(OTHER, "B1", by="coder")
    lander_pass()
    configure_cap(configure, 3)
    survivors = batch_of(THIRD)
    assert survivors.role == batching.SURVIVORS and survivors.on is None
    repo.commit("hand.txt", "a hand commit on main")
    join(ready, FOURTH)
    gate = gated(fake)
    fake.words[str(lower.candidate)] = ci.GREEN
    fake.words[str(survivors.candidate)] = ci.GREEN

    lander_pass(1.0)

    (started,) = carry_checks(lower.id)
    assert survivors.id in [one.id for one in queue().running_batches()]
    assert queue().member(FOURTH, "B1").state == queue_file.QUEUED
    assert merges(survivors.id) == []
    let_go(fake, gate)


def test_a_member_that_runs_alone_is_not_built_during_the_check(
        repo, ready, fake, lander_pass, configure):
    lower, gate, _started = carried_alone(repo, ready, fake, lander_pass, configure, 3)
    upper = batch_of(OTHER)
    join(ready, THIRD)
    queue_file.append("proj-a", raised(THIRD))

    lander_pass(2.0)

    assert queue().member(THIRD, "B1").state == queue_file.QUEUED
    assert [one.id for one in queue().batches] == [lower.id, upper.id]
    assert queue().critical_hold() is not None
    let_go(fake, gate)


def test_the_critical_hold_ends_a_batch_on_the_merge_that_owes_its_local_check(
        repo, ready, fake, lander_pass, configure):
    configure('batches_at_once = 2\n'
              'ci = { workflows = ["ci.yml"], local = { command = "ci-local" } }')
    ready()
    lander_pass()
    lower = queue().running()
    repo.commit("hand.txt", "a hand commit on main")
    join(ready, OTHER)
    gate = gated(fake)
    fake.words[str(lower.candidate)] = ci.GREEN
    fake.word = ci.PENDING
    lander_pass(1.0)
    (started,) = carry_checks(lower.id)
    upper = batch_of(OTHER)
    assert upper.main == started["commit"]
    fake.words[str(upper.candidate)] = ci.GREEN
    lander_pass(2.0)
    join(ready, THIRD)
    queue_file.append("proj-a", raised(THIRD))

    lander_pass(3.0)

    assert queue().batch(upper.id).why == batching.CRITICAL_WHY
    assert not any(one.get("kind") == batching.LOCAL_STARTED
                   for one in queue().batch(upper.id).runs)
    assert queue().member(THIRD, "B1").state == queue_file.QUEUED
    assert not queue().batch(lower.id).ended
    let_go(fake, gate)


def test_while_paused_only_members_that_land_while_paused_are_built_during_the_check(
        repo, ready, fake, lander_pass, configure):
    lower, gate, _started = carried_alone(repo, ready, fake, lander_pass, configure, 3)
    upper = batch_of(OTHER)
    queue_file.append("proj-a", {"event": queue_file.PAUSED, "reason": "a pause"})
    join(ready, THIRD)
    ready(FOURTH, branch="d-round", file="d-round.txt", joins=False)
    joining.join(FOURTH, "B1", by="coder", urgent=True)

    lander_pass(2.0)

    urgent = batch_of(FOURTH)
    assert urgent.on == upper.id and urgent.main == upper.candidate
    assert [one[0] for one in urgent.members] == [FOURTH]
    assert queue().member(THIRD, "B1").state == queue_file.QUEUED
    # A short pass lands nothing and pushes no target run, whatever it builds.
    assert queue().member(ROUND, "B1").state == queue_file.IN_BATCH
    assert [ref for _commit, ref in fake.pushes if not ref.startswith("queue-")] == []
    let_go(fake, gate)


def test_a_red_batch_on_the_merge_waits_then_compares_at_the_merge_once_it_is_the_head(
        repo, ready, fake, lander_pass, configure):
    lower, gate, started = carried_alone(repo, ready, fake, lander_pass, configure)
    merge = started["commit"]
    upper = batch_of(OTHER)
    fake.failed = [{"job": "linux", "test": "tests/test_one.py::test_one"}]
    fake.words[str(upper.candidate)] = ci.RED
    lander_pass(2.0)
    fake.words[str(upper.candidate)] = ci.PENDING
    lander_pass(3.0)
    fake.words[str(upper.candidate)] = ci.RED
    lander_pass(4.0)
    assert queue().batch(upper.id).ended is False

    let_go(fake, gate)
    lander_pass(5.0)
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert repo.rev("main") == merge
    lander_pass(6.0)
    # A commit pushed by hand after the batch asked for main's run doesn't end it.
    repo.commit("later.txt", "main moved after the lower batch landed")
    lander_pass(7.0)
    assert queue().batch(upper.id).why != batching.MOVED_WHY
    queue_file.append("proj-a", {"event": queue_file.GREEN, "head": merge, "run": ["202"]})

    lander_pass(8.0)

    assert queue().batch(upper.id).why == batching.CONFIRM_WHY
    assert queue().running().role == batching.CONFIRMATION


def test_a_batch_on_the_merge_stays_when_the_lander_died_after_the_fast_forward(
        repo, ready, fake, lander_pass, configure, monkeypatch, holder):
    flag = _stop_landing(monkeypatch)
    lower, gate, started = carried_alone(repo, ready, fake, lander_pass, configure)
    merge = started["commit"]
    upper = batch_of(OTHER)
    fake.words[str(upper.candidate)] = ci.GREEN
    let_go(fake, gate)
    lander_pass(2.0)
    repo.git("merge", "--ff-only", merge)
    forget_carries()
    flag["stop"] = False

    busy = busy_round(holder)
    try:
        lander_pass(3.0)
    finally:
        release_busy(busy)

    assert upper.id in [one.id for one in queue().running_batches()]
    through(fake, lander_pass, 4.0)
    through(fake, lander_pass, 5.0)
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert queue().member(OTHER, "B1").state == queue_file.LANDED
    assert repo.rev("main") == upper.candidate
    assert len(fake.checks) == 1


def test_the_queue_says_a_batch_on_a_merge_and_what_the_cap_counts_during_the_check(
        repo, ready, fake, lander_pass, configure):
    lower, gate, started = carried_alone(repo, ready, fake, lander_pass, configure)
    first = batch_of(OTHER)
    join(ready, THIRD)
    lander_pass(2.0)
    second = batch_of(THIRD)
    join(ready, FOURTH)
    lander_pass(3.0)

    said = queue_view.lines(queue(), lander_runs=True, batches_at_once=2)

    line = next(one for one in said if one.startswith(f"batch {first.id} "))
    assert f"batch {first.id} on {started['commit'][:12]}:" in line
    assert f", on {lower.id}'s merge" in line
    line = next(one for one in said if one.startswith(f"batch {second.id} "))
    assert line.count(f", on {first.id}") == 1 and "'s merge" not in line
    assert ("stack: 2/2 batches whose deciding jobs run while a carry's check runs; "
            "members wait at batches_at_once") in said
    let_go(fake, gate)


# -- a survivors group during the check ------------------------------------------------

LANDS_PAUSED = {"runs": "batched", "lands_while_paused": True, "side": "before"}


def upper_on_merge(repo, ready, fake, lander_pass, configure, *, cap: int = 2,
                   names: tuple[str, ...] = (OTHER, THIRD)):
    """A green batch carried onto a moved main, its check held by a gate, and the batch
    of `names` the pass that started the check built on the carry's merge: the carried
    batch, the batch on its merge, the gate and the check's start."""
    configure_cap(configure, cap)
    ready()
    lander_pass()
    lower = queue().running()
    repo.commit("hand.txt", "a hand commit on main")
    for name in names:
        join(ready, name)
    gate = gated(fake)
    fake.words[str(lower.candidate)] = ci.GREEN
    fake.word = ci.PENDING
    lander_pass(1.0)
    (started,) = carry_checks(lower.id)
    upper = batch_of(names[0])
    assert upper.on == lower.id and upper.main == started["commit"]
    assert [one[0] for one in upper.members] == list(names)
    return lower, upper, gate, started


def survivors_on_merge(repo, ready, fake, lander_pass, configure, **made):
    """`upper_on_merge`, then its first member left, and the pass that sees it: the
    carried batch, the batch the member left, the survivors' batch, the gate and the
    check's start."""
    lower, upper, gate, started = upper_on_merge(repo, ready, fake, lander_pass, configure,
                                                 **made)
    joining.leave(upper.members[0][0], "B1", by="coder")
    lander_pass(2.0)
    assert queue().batch(upper.id).why == "a member left"
    return lower, upper, batch_of(upper.members[1][0]), gate, started


def ends_and_holds(name: str) -> list[dict]:
    return [one for one in queue().events if one.get(write.ROUND) == name
            and one.get("event") in (queue_file.EJECTED, queue_file.HOLD,
                                     queue_file.MERGE_FAILED)]


def test_survivors_of_a_batch_on_the_merge_are_built_on_the_merge_during_the_check(
        repo, ready, fake, lander_pass, configure):
    lower, upper, survivors, gate, started = survivors_on_merge(
        repo, ready, fake, lander_pass, configure)
    merge = started["commit"]

    assert survivors.id != upper.id
    assert survivors.source == (upper.id, 0) and survivors.role == batching.SURVIVORS
    assert survivors.group_id == f"{upper.id}:survivors"
    assert survivors.on == lower.id and survivors.main == merge
    assert [one[0] for one in survivors.members] == [THIRD]
    assert fake.pushes[-1][0] == survivors.candidate
    assert queue().regrouped() == []
    # The build used the lander's worktree: the carry's and its branch stay at the merge.
    carry_place = batching.carry_place_of(settings.load(), "proj-a")
    assert repo.git("-C", str(carry_place), "rev-parse", "HEAD") == merge
    assert repo.git("rev-parse", f"{lower.branch}-carry") == merge
    assert not fake.started[0].ended()
    trees = queue().trees()
    assert trees.root(survivors).id == trees.root(lower).id
    assert not trees.hunting(survivors)
    let_go(fake, gate)


def test_survivors_on_the_merge_land_by_fast_forward_once_the_check_is_green(
        repo, ready, fake, lander_pass, configure):
    lower, _upper, survivors, gate, started = survivors_on_merge(
        repo, ready, fake, lander_pass, configure)
    fake.words[str(survivors.candidate)] = ci.GREEN

    let_go(fake, gate)
    lander_pass(3.0)
    lander_pass(4.0)

    assert queue().batch(lower.id).why == batching.LANDED_WHY
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert queue().member(THIRD, "B1").state == queue_file.LANDED
    assert queue().member(OTHER, "B1").state == queue_file.LEFT
    assert repo.rev("main") == survivors.candidate
    assert [one["values"]["tip"] for one in fake.checks] == [started["commit"]]
    assert merges(survivors.id) == []


def test_a_refused_check_ends_the_survivors_with_it_and_they_are_built_on_the_head(
        repo, ready, fake, lander_pass, configure):
    lower, _upper, survivors, gate, _started = survivors_on_merge(
        repo, ready, fake, lander_pass, configure)
    fake.check_code = 1

    let_go(fake, gate)
    lander_pass(3.0)

    assert queue().batch(lower.id).why == batching.MOVED_WHY
    assert queue().batch(survivors.id).why.startswith(f"the batch below, {lower.id}, ended")
    assert ends_and_holds(THIRD) == []
    assert queue().member(THIRD, "B1").merge_failures == 0
    assert [one.name for one in queue().waiting()] == [ROUND, THIRD]

    lander_pass(4.0)

    again = batch_of(THIRD)
    assert again.id not in (lower.id, survivors.id)
    assert again.main == repo.rev("main") and again.on is None and again.source is None
    assert [one[0] for one in again.members] == [ROUND, THIRD]


def test_a_build_behind_the_survivors_stacks_on_them_up_to_the_cap(
        repo, ready, fake, lander_pass, configure):
    _lower, _upper, survivors, gate, _started = survivors_on_merge(
        repo, ready, fake, lander_pass, configure)
    join(ready, FOURTH)

    lander_pass(3.0)

    fourth = batch_of(FOURTH)
    assert fourth.on == survivors.id and fourth.main == survivors.candidate
    join(ready, FIFTH)
    lander_pass(4.0)
    assert queue().member(FIFTH, "B1").state == queue_file.QUEUED
    assert not fake.started[0].ended()
    let_go(fake, gate)


def test_the_carried_batch_beside_a_hunt_keeps_the_survivors_on_it_after_it(repo, fake):
    events = [
        built_event(1),
        ended_event(1, "a member left", groups=[{"id": "b-1:survivors",
                                                 "role": batching.SURVIVORS,
                                                 "members": [["p/r1", "B1", "t" * 40]]}]),
        built_event(2), ended_event(2, batching.HALVED_WHY),
        built_event(3, source=["b-2", 0], role=batching.HALF),
        ended_event(3, batching.LANDED_WHY),
        built_event(4, beside=True),
        built_event(5, source=["b-1", 0], role=batching.SURVIVORS, on="b-4")]
    for event in events:
        queue_file.append("proj-a", event)
    found = queue()
    trees = found.trees()

    assert [one.id for one in trees.landing_order()] == ["b-4", "b-5"]
    assert trees.root(found.batch("b-5")).id == "b-4"
    assert trees.hunts() == [] and not trees.hunting(found.batch("b-5"))
    # Read through `source` first, the survivors would come before the batch they stand on.
    assert old_root(found, found.batch("b-5")).id == "b-1"
    lander = pass_obj(fake)
    assert lander.behind(found.batch("b-5")) and not lander.behind(found.batch("b-4"))


def test_a_stack_on_the_batch_that_lost_its_member_ends_and_waits_for_the_survivors(
        repo, ready, fake, lander_pass, configure):
    lower, upper, gate, started = upper_on_merge(repo, ready, fake, lander_pass, configure,
                                                 cap=3)
    join(ready, FOURTH)
    lander_pass(2.0)
    stacked = batch_of(FOURTH)
    assert stacked.on == upper.id
    joining.leave(OTHER, "B1", by="coder")

    lander_pass(3.0)

    assert queue().batch(stacked.id).why.startswith(f"the batch below, {upper.id}, ended")
    survivors = batch_of(THIRD)
    assert survivors.source == (upper.id, 0) and survivors.on == lower.id
    assert survivors.main == started["commit"]
    assert queue().member(FOURTH, "B1").state == queue_file.QUEUED

    lander_pass(4.0)

    again = batch_of(FOURTH)
    assert again.on == survivors.id and again.main == survivors.candidate
    assert again.n > survivors.n
    let_go(fake, gate)


def test_the_carried_batch_losing_a_member_ends_the_survivors_on_it_as_any_stack(
        repo, ready, fake, lander_pass, configure):
    lower, _upper, survivors, gate, _started = survivors_on_merge(
        repo, ready, fake, lander_pass, configure)
    joining.leave(ROUND, "B1", by="coder")

    lander_pass(3.0)

    assert fake.started[0].ended()
    assert queue().batch(lower.id).why == "a member left"
    assert queue().batch(survivors.id).why == (
        f"the batch below, {lower.id}, ended: a member left")
    assert [one.name for one in queue().waiting()] == [THIRD]

    lander_pass(4.0)

    again = batch_of(THIRD)
    assert again.id != survivors.id and again.main == repo.rev("main")
    assert again.on is None
    assert ends_and_holds(THIRD) == []
    gate.set()


def test_a_member_leaving_the_survivors_batch_has_the_rest_built_again_on_the_merge(
        repo, ready, fake, lander_pass, configure):
    lower, _upper, survivors, gate, started = survivors_on_merge(
        repo, ready, fake, lander_pass, configure, names=(OTHER, THIRD, FOURTH))
    assert [one[0] for one in survivors.members] == [THIRD, FOURTH]
    joining.leave(THIRD, "B1", by="coder")

    lander_pass(3.0)

    assert queue().batch(survivors.id).why == "a member left"
    again = batch_of(FOURTH)
    assert again.source == (survivors.id, 0) and again.role == batching.SURVIVORS
    assert again.on == lower.id and again.main == started["commit"]
    assert not fake.started[0].ended()
    let_go(fake, gate)


def test_red_survivors_on_the_merge_wait_for_the_batch_below_before_they_are_judged(
        repo, ready, fake, lander_pass, configure):
    lower, _upper, survivors, gate, started = survivors_on_merge(
        repo, ready, fake, lander_pass, configure, names=(OTHER, THIRD, FOURTH))
    fake.failed = [{"job": "linux", "test": "tests/test_one.py::test_one"}]
    fake.words[str(survivors.candidate)] = ci.RED
    lander_pass(3.0)
    fake.words[str(survivors.candidate)] = ci.PENDING
    lander_pass(4.0)
    fake.words[str(survivors.candidate)] = ci.RED

    lander_pass(5.0)

    found = queue().batch(survivors.id)
    assert not found.ended
    assert batching.FAILURES in [one.get("kind") for one in found.runs]
    assert queue().waiting_on["reason"] == f"the batch below, {lower.id}, to land"
    assert not any(one.get("kind") in (batching.COMPARISON, batching.RETEST)
                   for one in found.runs)
    assert all(ends_and_holds(name) == [] for name in (THIRD, FOURTH))
    assert not fake.started[0].ended()

    let_go(fake, gate)
    lander_pass(6.0)

    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert repo.rev("main") == started["commit"]


def test_main_moving_again_ends_the_survivors_on_the_old_merge_and_builds_them_on_the_new(
        repo, ready, fake, lander_pass, configure):
    lower, _upper, survivors, gate, started = survivors_on_merge(
        repo, ready, fake, lander_pass, configure)
    repo.commit("hand-2.txt", "main moved again")

    lander_pass(3.0)

    assert queue().batch(survivors.id).why == (
        f"the merge it stood on, {started['commit'][:12]}, was given up")
    newer = carry_checks(lower.id)[-1]
    assert newer["onto"] == repo.rev("main") and newer["commit"] != started["commit"]
    again = batch_of(THIRD)
    assert again.id != survivors.id and again.main == newer["commit"]
    assert again.on == lower.id
    let_go(fake, gate)


@pytest.mark.parametrize("role", [batching.HALF, batching.SUSPECT, batching.REST,
                                  batching.EACH_ALONE, batching.CONFIRMATION, None],
                         ids=["half", "suspect", "rest", "each-alone", "confirmation",
                              "no role"])
def test_while_any_other_group_waits_nothing_is_built_during_the_check(
        repo, ready, fake, lander_pass, configure, role):
    lower, upper, gate, _started = upper_on_merge(repo, ready, fake, lander_pass,
                                                  configure, cap=3, names=(OTHER,))
    group = [[OTHER, "B1", upper.members[0][2]]]
    queue_file.append("proj-a", {
        "event": queue_file.BATCH, "state": queue_file.ENDED, "id": upper.id, "why": "x",
        **({"regroups": [group]} if role is None else
           {"groups": [{"id": f"{upper.id}:{role}", "role": role, "members": group}]})})
    join(ready, THIRD)

    lander_pass(2.0)

    assert [one.id for one in queue().batches] == [lower.id, upper.id]
    assert queue().member(THIRD, "B1").state == queue_file.QUEUED
    assert queue().member(OTHER, "B1").state == queue_file.QUEUED
    let_go(fake, gate)


def test_which_waiting_group_a_short_pass_builds():
    survivors = {"id": "b-2:survivors", "role": batching.SURVIVORS,
                 "members": [["p/r2", "B1", "t" * 40]]}
    table = levels.configured({"levels": {
        "plain": {"order": 50, "runs": "batched", "plain": True},
        "landing": {"order": 10, "runs": "batched", "lands_while_paused": True}}})

    def chosen(*events, waits: bool = True) -> tuple[bool, tuple[str, int] | None]:
        joins = [{"event": queue_file.JOIN, write.ROUND: name, "stage": "B1",
                  "tip": "t" * 40}
                 for name in ("p/r1", "p/r2", *(["p/waits"] if waits else []))]
        found = queue_file.fold("proj-a", [*joins, *events], levels=table)
        return batching._carry_group(found, found.regrouped())

    plain = [built_event(1, members=["p/r1"]), built_event(2, members=["p/r2"], on="b-1"),
             ended_event(2, "a member left", groups=[survivors])]
    assert chosen(*plain) == (True, ("b-2", 0))
    hunt = [built_event(1, members=["p/r1"]), ended_event(1, batching.HALVED_WHY),
            built_event(2, members=["p/r2"], source=["b-1", 0], role=batching.HALF),
            ended_event(2, "a member left", groups=[survivors])]
    assert chosen(*hunt) == (False, None)
    alone = {"event": queue_file.LEVEL, write.ROUND: "p/r2", "stage": "B1",
             "level": "critical", "as_set": {"runs": "alone"}, "rank": 0}
    assert chosen(*plain, alone, waits=False) == (False, None)
    paused = {"event": queue_file.PAUSED, "reason": "a pause"}
    assert chosen(*plain, paused) == (False, None)
    # A member waiting before every member of the group is stacked first.
    before = {"event": queue_file.LEVEL, write.ROUND: "p/waits", "stage": "B1",
              "level": "landing", "as_set": LANDS_PAUSED, "rank": 0}
    assert chosen(*plain, before) == (True, None)


def test_at_one_batch_at_once_waiting_survivors_are_not_built_during_the_check(
        repo, ready, fake, lander_pass, configure):
    lower, upper, gate, _started = upper_on_merge(repo, ready, fake, lander_pass,
                                                  configure)
    configure_cap(configure, 1)
    joining.leave(OTHER, "B1", by="coder")

    lander_pass(2.0)

    assert [one.id for one in queue().batches] == [lower.id, upper.id]
    assert [source for source, _members in queue().regrouped()] == [(upper.id, 0)]
    let_go(fake, gate)


@pytest.mark.parametrize("raises", [FOURTH, THIRD], ids=["held", "runs alone"])
def test_a_critical_hold_or_a_survivor_that_runs_alone_builds_nothing_during_the_check(
        repo, ready, fake, lander_pass, configure, raises):
    lower, upper, gate, _started = upper_on_merge(repo, ready, fake, lander_pass,
                                                  configure, cap=3)
    if raises == FOURTH:
        join(ready, FOURTH)
    queue_file.append("proj-a", raised(raises))
    joining.leave(OTHER, "B1", by="coder")

    lander_pass(2.0)

    assert [one.id for one in queue().batches] == [lower.id, upper.id]
    assert queue().critical_hold() is not None
    let_go(fake, gate)


def test_while_paused_only_survivors_that_land_while_paused_are_built_during_the_check(
        repo, ready, fake, lander_pass, configure):
    lower, upper, gate, started = upper_on_merge(repo, ready, fake, lander_pass,
                                                 configure, cap=3,
                                                 names=(OTHER, THIRD, FOURTH))
    queue_file.append("proj-a", {"event": queue_file.LEVEL, write.ROUND: FOURTH,
                                 "stage": "B1", "level": "landing",
                                 "as_set": LANDS_PAUSED, "rank": 0})
    queue_file.append("proj-a", {"event": queue_file.PAUSED, "reason": "a pause"})
    joining.leave(OTHER, "B1", by="coder")

    lander_pass(2.0)

    survivors = batch_of(FOURTH)
    assert survivors.source == (upper.id, 0) and survivors.on == lower.id
    assert survivors.main == started["commit"]
    assert [one[0] for one in survivors.members] == [FOURTH]
    assert queue().member(THIRD, "B1").state == queue_file.QUEUED
    let_go(fake, gate)


def test_a_new_lander_goes_on_with_the_survivors_on_the_merge_and_builds_none_twice(
        repo, ready, fake, lander_pass, configure):
    lower, _upper, survivors, gate, started = survivors_on_merge(
        repo, ready, fake, lander_pass, configure)
    built = len(queue().batches)
    a_new_lander(fake, gate)

    lander_pass(3.0)

    assert len(queue().batches) == built
    assert survivors.id in [one.id for one in queue().running_batches()]
    again = carry_checks(lower.id)[-1]
    assert again["commit"] == started["commit"] and again["tag"] != started["tag"]
    fake.words[str(survivors.candidate)] = ci.GREEN
    gate.set()
    assert fake.started[-1].wait(fake.GATE_S)
    lander_pass(4.0)
    lander_pass(5.0)

    assert queue().member(THIRD, "B1").state == queue_file.LANDED
    assert repo.rev("main") == survivors.candidate
    assert len(queue().batches) == built


def test_an_older_file_of_source_groups_and_stacks_reads_its_trees_as_before():
    events = [
        built_event(1), built_event(2, on="b-1"),
        ended_event(1, "a member left", groups=[{"id": "b-1:survivors",
                                                 "role": batching.SURVIVORS,
                                                 "members": [["p/r1", "B1", "t" * 40]]}]),
        ended_event(2, "the batch below, b-1, ended: a member left"),
        built_event(3, source=["b-1", 0], role=batching.SURVIVORS),
        built_event(4, on="b-3"),
        built_event(5), ended_event(5, batching.HALVED_WHY),
        built_event(6, source=["b-5", 0], role=batching.HALF),
        built_event(7, source=["b-5", 1], role=batching.HALF),
        built_event(8, beside=True), built_event(9, on="b-8")]
    found = queue_file.fold("proj-a", events)
    trees = found.trees()

    assert all(trees.root(one).id == old_root(found, one).id for one in found.batches)
    assert [trees.root(one).id for one in found.batches] == [
        "b-1", "b-1", "b-1", "b-1", "b-5", "b-5", "b-5", "b-8", "b-8"]
    assert [one.id for one in trees.landing_order()] == [
        "b-3", "b-4", "b-6", "b-7", "b-8", "b-9"]
    assert [one.id for one in trees.hunts()] == ["b-5"]
    assert trees.beside_tree() == ()
    without = queue_file.fold("proj-a", [one for one in events
                                         if one.get("id") not in ("b-3", "b-4")]).trees()
    assert [one.id for one in without.beside_tree()] == ["b-8", "b-9"]
    assert [one.id for one in without.landing_order()] == ["b-6", "b-7", "b-8", "b-9"]


def built_event(n: int, *, members: list[str] | None = None, **fields) -> dict:
    return {"event": queue_file.BATCH, "state": queue_file.BUILT, "id": f"b-{n}", "n": n,
            "main": "m" * 40, "branch": f"queue-b-{n}", "candidate": "c" * 40,
            "target": "main",
            "members": [{write.ROUND: name, "stage": "B1", "tip": "t" * 40}
                        for name in (members or [f"p/r{n}"])],
            **{key: value for key, value in fields.items() if value is not None}}


def ended_event(n: int, why: str, **fields) -> dict:
    return {"event": queue_file.BATCH, "state": queue_file.ENDED, "id": f"b-{n}",
            "why": why, **fields}


def old_root(queue_read: queue_file.Queue, batch: queue_file.Batch) -> queue_file.Batch:
    """`batch`'s root read through `source` first, then `on`."""
    seen: set[str] = set()
    while True:
        seen.add(batch.id)
        parent_id = batch.source[0] if batch.source else batch.on
        parent = None if parent_id is None else queue_read.batch(str(parent_id))
        if parent is None or parent.id in seen:
            return batch
        batch = parent
