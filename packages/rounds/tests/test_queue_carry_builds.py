"""A carry's merge made once and kept: the `carry merge` record, the same commit after a
machine's end of its check and a new lander, the path rule asked again with the settings
of the pass that uses it, and a run of failed CI reads that the record does not break."""

from __future__ import annotations

from test_queue_batch import (  # noqa: F401 -- fixtures
    OTHER, ROUND, configure, fake, lander_pass, queue, ready, repo, through)
from test_queue_carry import (carry_checks, configure_with, forget_carries, gated, moved,
                              recording)
from test_queue_stack import configure_cap, make_stack, red_upper_while_lower_runs

from moxi_rounds import batching, ci, queue_file, settings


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
