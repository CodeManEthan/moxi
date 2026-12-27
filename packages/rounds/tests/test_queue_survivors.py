"""A survivors group outside a hunt, what is left of a batch a member left, is treated as
an ordinary batch: a full pass builds it on the newest running batch when that one takes a
stack and else on the target's head, it ends with the batch below it, and it ends early
once the target's change can't be carried past it. Every other group an ended batch names
is built on the target's head and keeps its run."""

from __future__ import annotations

import pytest
from test_queue_batch import (  # noqa: F401 -- fixtures
    ROUND, STEP_S, batch_of, beside_hunt, configure, fake, lander_pass, queue, ready, repo,
    state_of)
from test_queue_carry import carry_checks, gated
from test_queue_stack import _built, _ended, _join, _run, pass_obj, raised
from test_queue_stack_rerun import BEFORE, RED_OPEN

from moxi_rounds import batching, ci, critical_hold, joining, queue_file, write

SECOND, THIRD, FOURTH, FIFTH = (f"proj-a/{one}-round" for one in "bcde")
FAILED = {"job": "linux", "test": "tests/test_one.py::test_one"}
LANDS_PAUSED = {"runs": "batched", "lands_while_paused": True, "side": "before"}


def configure_cap(configure, cap: int, *, shared: str = "shared.txt") -> None:
    """The project's settings with `cap` and one path no carry goes past."""
    configure(f'batches_at_once = {cap}\nshared_paths = ["{shared}"]\n'
              'ci = { workflows = ["ci.yml"], local = "none" }')


def join(ready, *names: str) -> None:
    for name in names:
        slug = name.split("/")[1]
        ready(name, branch=slug, file=f"{slug}.txt")


def two_batches(ready, fake, lander_pass, configure, *, cap: int = 2,
                names: tuple[str, ...] = (SECOND, THIRD)):
    """A pending batch of one member and, on it, one of `names`: both batches."""
    configure_cap(configure, cap)
    fake.word = ci.PENDING
    join(ready, ROUND)
    lander_pass()
    join(ready, *names)
    lander_pass()
    lower, upper = queue().running_batches()
    assert upper.on == lower.id and [one[0] for one in upper.members] == list(names)
    return lower, upper


def survivors_on_lower(ready, fake, lander_pass, configure, **made):
    """`two_batches`, then the upper one's first member left and the pass that sees it:
    the lower batch, the batch the member left and the survivors' batch."""
    lower, upper = two_batches(ready, fake, lander_pass, configure, **made)
    joining.leave(upper.members[0][0], "B1", by="coder")
    lander_pass(1.0)
    assert queue().batch(upper.id).why == "a member left"
    survivors = batch_of(upper.members[1][0])
    assert survivors.on == lower.id and survivors.main == lower.candidate
    return lower, upper, survivors


def lone_survivors(repo, ready, fake, lander_pass, configure, *,
                   names: tuple[str, ...] = (SECOND, THIRD)):
    """A lone batch a member left, and the batch of its survivors `names`, on the target's
    head."""
    configure_cap(configure, 2)
    fake.word = ci.PENDING
    join(ready, ROUND, *names)
    lander_pass()
    whole = queue().running()
    joining.leave(ROUND, "B1", by="coder")
    lander_pass(1.0)
    (survivors,) = queue().running_batches()
    assert survivors.source == (whole.id, 0) and survivors.role == batching.SURVIVORS
    assert survivors.on is None and survivors.main == repo.rev("main")
    return whole, survivors


def blamed(name: str) -> list[dict]:
    return [one for one in queue().events if one.get(write.ROUND) == name
            and one.get("event") in (queue_file.EJECTED, queue_file.HOLD,
                                     queue_file.MERGE_FAILED)]


def carries(batch_id: str) -> list[dict]:
    return [one for one in queue().batch(batch_id).runs
            if one.get("kind") == batching.CARRY]


# -- where they stand ------------------------------------------------------------------

def test_survivors_are_built_on_the_running_batch_below_and_land_after_it(
        repo, ready, fake, lander_pass, configure):
    lower, upper, survivors = survivors_on_lower(ready, fake, lander_pass, configure)

    assert survivors.source == (upper.id, 0) and survivors.role == batching.SURVIVORS
    assert survivors.group_id == f"{upper.id}:survivors"
    assert [one[0] for one in survivors.members] == [THIRD]
    assert fake.pushes[-1][0] == survivors.candidate
    trees = queue().trees()
    assert trees.root(survivors).id == lower.id and not trees.hunting(survivors)

    fake.words[str(survivors.candidate)] = ci.GREEN
    lander_pass(2.0)
    assert state_of(THIRD) == queue_file.IN_BATCH
    fake.words[str(lower.candidate)] = ci.GREEN
    lander_pass(3.0)

    assert state_of(ROUND) == state_of(THIRD) == queue_file.LANDED
    assert repo.rev("main") == survivors.candidate
    assert fake.checks == [] and carries(survivors.id) == []


def test_survivors_end_with_a_red_batch_below_blamed_for_nothing_and_are_built_on_the_head(
        repo, ready, fake, lander_pass, configure):
    main = repo.rev("main")
    lower, _upper, survivors = survivors_on_lower(ready, fake, lander_pass, configure)
    fake.failed = [FAILED]
    fake.words[main] = ci.GREEN
    fake.words[str(lower.candidate)] = fake.words[str(survivors.candidate)] = ci.RED

    lander_pass(2.0)
    lander_pass(2.0 + batching.ABSENT_S)

    ended = queue().batch(survivors.id)
    assert queue().batch(lower.id).why == batching.CONFIRM_WHY
    assert ended.why == f"the batch below, {lower.id}, ended: {batching.CONFIRM_WHY}"
    assert not any(one.get("kind") in (batching.COMPARISON, batching.RETEST)
                   for one in ended.runs)
    assert ended.regroups == [] and state_of(THIRD) == queue_file.QUEUED
    (confirmation,) = queue().running_batches()
    assert confirmation.role == batching.CONFIRMATION and confirmation.main == main

    fake.words[str(confirmation.candidate)] = ci.RED
    now = 3.0 + batching.ABSENT_S
    for _turn in range(4):
        lander_pass(now)
        now += batching.ABSENT_S
    assert state_of(ROUND) == queue_file.EJECTED
    again = batch_of(THIRD)
    assert again.id != survivors.id and again.main == main and again.on is None
    assert blamed(THIRD) == [] and queue().member(THIRD, "B1").merge_failures == 0


@pytest.mark.parametrize("newest", ["red", "red local", "absent", "at the cap"])
def test_survivors_are_built_on_the_head_at_once_when_the_newest_batch_takes_no_stack(
        repo, ready, fake, lander_pass, configure, newest):
    names = (SECOND, THIRD)
    if newest == "at the cap":
        configure_cap(configure, 3)
        fake.word = ci.PENDING
        join(ready, ROUND)
        lander_pass()
        join(ready, FOURTH)
        lander_pass()
        join(ready, *names)
        lander_pass()
        lower, upper = batch_of(ROUND), batch_of(THIRD)
        assert upper.on == batch_of(FOURTH).id
        configure_cap(configure, 2)
    else:
        lower, upper = two_batches(ready, fake, lander_pass, configure, cap=3)
        run = {"red": {"kind": batching.READ, "reading": ci.RED, "runs": ["101"]},
               "red local": {"kind": batching.LOCAL, "exit_code": 1},
               "absent": {"kind": batching.READ, "reading": ci.ABSENT, "runs": []}}
        queue_file.append("proj-a", {"event": queue_file.RUN, "batch": lower.id,
                                     **run[newest]})
    joining.leave(SECOND, "B1", by="coder")

    lander_pass(1.0)

    survivors = batch_of(THIRD)
    assert survivors.source == (upper.id, 0) and survivors.role == batching.SURVIVORS
    assert survivors.on is None and survivors.main == repo.rev("main")
    assert not queue().batch(lower.id).ended


@pytest.mark.parametrize("shown", [False, True], ids=["not shown", "on its red jobs"])
def test_survivors_stand_on_a_red_batch_only_once_its_rerun_goes_on_its_red_jobs(
        repo, ready, fake, lander_pass, configure, shown):
    lower, _upper = two_batches(ready, fake, lander_pass, configure)
    fake.jobs = BEFORE
    fake.words[str(lower.candidate)] = ci.RED
    lander_pass(1.0)
    assert not queue().batch(lower.id).ended and fake.reruns
    fake.words[str(lower.candidate)] = ci.PENDING
    if shown:
        fake.jobs = RED_OPEN
    joining.leave(SECOND, "B1", by="coder")

    lander_pass(2.0)

    survivors = batch_of(THIRD)
    assert survivors.role == batching.SURVIVORS
    assert survivors.on == (lower.id if shown else None)
    assert survivors.main == (lower.candidate if shown else repo.rev("main"))


def test_at_one_batch_at_once_survivors_are_built_on_the_head(
        repo, ready, fake, lander_pass, configure):
    lower, upper = two_batches(ready, fake, lander_pass, configure)
    configure_cap(configure, 1)
    joining.leave(SECOND, "B1", by="coder")

    lander_pass(1.0)

    survivors = batch_of(THIRD)
    assert survivors.source == (upper.id, 0)
    assert survivors.on is None and survivors.main == repo.rev("main")
    assert not queue().batch(lower.id).ended


def test_survivors_of_a_beside_batch_are_built_on_the_head_while_the_hunt_runs(
        repo, ready, fake, lander_pass, configure):
    configure_cap(configure, 4)
    _parent, halves, beside, now = beside_hunt(repo, ready, fake, lander_pass, members=2)
    leaver, stays = (one[0] for one in beside.members)
    joining.leave(leaver, "B1", by="coder")

    lander_pass(now)

    survivors = batch_of(stays)
    assert survivors.source == (beside.id, 0) and survivors.role == batching.SURVIVORS
    assert survivors.on is None and survivors.main == repo.rev("main")
    assert not any(queue().batch(one.id).ended for one in halves)


def test_a_member_leaving_the_survivors_batch_has_the_rest_built_on_the_same_batch(
        repo, ready, fake, lander_pass, configure):
    lower, _upper, survivors = survivors_on_lower(
        ready, fake, lander_pass, configure, names=(SECOND, THIRD, FOURTH))
    joining.leave(THIRD, "B1", by="coder")

    lander_pass(2.0)

    again = batch_of(FOURTH)
    assert queue().batch(survivors.id).why == "a member left"
    assert again.source == (survivors.id, 0) and again.role == batching.SURVIVORS
    assert again.on == lower.id and again.main == lower.candidate


def test_a_member_that_leaves_and_joins_again_never_comes_back_into_the_survivors(
        repo, ready, fake, lander_pass, configure):
    lower, _upper, survivors = survivors_on_lower(ready, fake, lander_pass, configure,
                                                  cap=3)
    built = len(queue().batches)
    for turn in range(3):
        joining.join(SECOND, "B1", by="coder")
        lander_pass(2.0 + turn)
        assert batch_of(SECOND).on == survivors.id
        joining.leave(SECOND, "B1", by="coder")
        lander_pass(2.5 + turn)
    assert len(queue().batches) == built + 3
    assert [one.id for one in queue().running_batches()] == [lower.id, survivors.id]


def test_a_build_behind_the_survivors_stacks_on_them_up_to_the_cap(
        repo, ready, fake, lander_pass, configure):
    _lower, _upper, survivors = survivors_on_lower(ready, fake, lander_pass, configure,
                                                   cap=3)
    join(ready, FOURTH)
    lander_pass(2.0)
    fourth = batch_of(FOURTH)
    assert fourth.on == survivors.id and fourth.main == survivors.candidate
    join(ready, FIFTH)
    lander_pass(3.0)
    assert state_of(FIFTH) == queue_file.QUEUED


def test_a_critical_hold_ends_the_survivors_with_the_batch_below_and_all_keep_their_places(
        repo, ready, fake, lander_pass, configure):
    lower, _upper, survivors = survivors_on_lower(ready, fake, lander_pass, configure)
    join(ready, FOURTH)
    queue_file.append("proj-a", raised(FOURTH))

    lander_pass(2.0)

    for one in (lower, survivors):
        ended = queue().batch(one.id)
        assert ended.why == batching.CRITICAL_WHY and ended.regroups == []
        (record,) = [run for run in ended.runs if run.get("kind") == batching.DECIDED]
        assert record["decision"] == critical_hold.END
    assert [one.name for one in queue().waiting()] == [FOURTH, ROUND, THIRD]


def test_while_paused_only_survivors_that_land_while_paused_are_built_on_the_batch_below(
        repo, ready, fake, lander_pass, configure):
    lower, upper = two_batches(ready, fake, lander_pass, configure,
                               names=(SECOND, THIRD, FOURTH))
    queue_file.append("proj-a", {"event": queue_file.LEVEL, write.ROUND: FOURTH,
                                 "stage": "B1", "level": "landing",
                                 "as_set": LANDS_PAUSED, "rank": 0})
    queue_file.append("proj-a", {"event": queue_file.PAUSED, "reason": "a pause"})
    joining.leave(SECOND, "B1", by="coder")

    lander_pass(1.0)

    survivors = batch_of(FOURTH)
    assert survivors.source == (upper.id, 0) and survivors.on == lower.id
    assert [one[0] for one in survivors.members] == [FOURTH]
    assert state_of(THIRD) == queue_file.QUEUED


def survivors_place(fake, *events: dict, target: str = "main", role=batching.SURVIVORS,
                    **ended) -> dict:
    """Where a full pass builds the group batch `b-9`, built for `target`, named with
    `role` when it ended, on the queue `events` and that batch fold to."""
    group = {"id": "b-9:group", "role": role, "members": [["p/r9", "B1", "t" * 40]]}
    found = queue_file.fold("proj-a", [
        _join("p/r9", urgent=False), *events, _built(9, target=target),
        {**_ended(9, "a member left"), "groups": [group]}])
    return pass_obj(fake).survivors_place(found, ("b-9", 0))


def test_survivors_stand_only_on_a_pushed_batch_of_their_own_target(repo, fake, configure):
    configure_cap(configure, 2)
    running = [_built(1, target="main"), _run(1, batching.PUSHED)]
    on_it = {"base": "c" * 40, "target": "main", "on": "b-1"}
    assert survivors_place(fake, *running) == on_it
    assert survivors_place(fake, *running, target="next") == {}
    assert survivors_place(fake, running[0]) == {}
    assert survivors_place(fake) == {}
    assert survivors_place(fake, _built(1, target="main", alone=True), running[1]) == {}
    # A source group of any other role runs alone; a survivors group takes a stack.
    source = [_built(0), _ended(0, "a member left")]
    rest = _built(1, target="main", source=["b-0", 0], role=batching.REST)
    assert survivors_place(fake, *source, rest, running[1]) == {}
    assert survivors_place(fake, *source, {**rest, "role": batching.SURVIVORS},
                           running[1]) == on_it


# -- the target moves ------------------------------------------------------------------

@pytest.mark.parametrize("path", ["shared.txt", "hand.txt"], ids=["refused", "carried"])
def test_survivors_the_target_moved_past_end_early_and_the_next_build_stacks_on_them_again(
        repo, ready, fake, lander_pass, configure, path):
    _whole, survivors = lone_survivors(repo, ready, fake, lander_pass, configure)
    base = survivors.main
    repo.commit(path, "a hand commit on main")

    lander_pass(2.0)

    found = queue().batch(survivors.id)
    if path == "hand.txt":
        assert not found.ended and carries(survivors.id) == []
        return
    (refused,) = carries(survivors.id)
    assert refused["carried"] is False and refused["reading"] == ci.PENDING
    assert refused["base"] == base and refused["shared"] == [path]
    assert found.why == batching.MOVED_WHY and fake.checks == []
    again = batch_of(THIRD)
    assert again.id != survivors.id and again.main == repo.rev("main")
    assert [one[0] for one in again.members] == [SECOND, THIRD]
    # Built again as the survivors they are, so the next such move ends them early too.
    assert again.role == batching.SURVIVORS and again.source == (survivors.id, 0)
    assert again.group_id == survivors.group_id
    assert blamed(SECOND) == blamed(THIRD) == []

    join(ready, FOURTH)
    lander_pass(3.0)
    assert batch_of(FOURTH).on == again.id
    repo.commit(path, "main moves once more")
    lander_pass(4.0)
    assert queue().batch(again.id).why == batching.MOVED_WHY
    assert batch_of(THIRD).main == repo.rev("main")


def test_survivors_on_a_batch_that_landed_end_early_and_one_that_runs_keeps_them(
        repo, ready, fake, lander_pass, configure):
    lower, _upper, survivors = survivors_on_lower(ready, fake, lander_pass, configure)
    fake.words[str(lower.candidate)] = ci.GREEN
    lander_pass(2.0)
    assert repo.rev("main") == lower.candidate == survivors.main
    assert not queue().batch(survivors.id).ended
    repo.commit("shared.txt", "a hand commit on main")

    lander_pass(3.0)

    assert queue().batch(survivors.id).why == batching.MOVED_WHY
    again = batch_of(THIRD)
    assert again.main == repo.rev("main") and again.on is None
    assert again.role == batching.SURVIVORS


def moved_at_the_landing(repo, fake, lander_pass, monkeypatch, survivors) -> str:
    """The target moves between a pass's read of it and the landing re-read."""
    repo.commit("hand.txt", "a hand commit on main")
    pass_obj(fake).land(survivors, target="main")
    return batching.MOVED_WHY


def gate_lost_at_the_landing(repo, fake, lander_pass, monkeypatch, survivors) -> str:
    """The first survivor no longer passes a gate the landing re-read asks."""
    real = batching._Pass.gate_problem
    monkeypatch.setattr(batching._Pass, "gate_problem", lambda self, member: (
        "gate 2: a reason" if member.name == SECOND else real(self, member)))
    fake.words[str(survivors.candidate)] = ci.GREEN
    pass_obj(fake).land(survivors, target="main")
    return f"rebuilt without {SECOND} B1"


def moved_while_red(repo, fake, lander_pass, monkeypatch, survivors) -> str:
    """The target moves before the red survivor asked for its comparison."""
    fake.failed = [FAILED]
    fake.words[str(survivors.candidate)] = ci.RED
    lander_pass(2.0)
    fake.words[str(survivors.candidate)] = ci.PENDING
    lander_pass(3.0)
    repo.commit("hand.txt", "a hand commit on main")
    fake.words[str(survivors.candidate)] = ci.RED
    lander_pass(4.0)
    return batching.MOVED_WHY


def carry_refused(repo, fake, lander_pass, monkeypatch, survivors) -> str:
    """The target moves by a change the green survivors can't be carried past."""
    repo.commit("shared.txt", "a hand commit on main")
    fake.words[str(survivors.candidate)] = ci.GREEN
    lander_pass(2.0)
    return batching.MOVED_WHY


@pytest.mark.parametrize("hunt", [False, True], ids=["no hunt", "of a hunt"])
@pytest.mark.parametrize("ends", [moved_at_the_landing, gate_lost_at_the_landing,
                                  moved_while_red, carry_refused])
def test_survivors_that_end_with_no_fault_found_are_survivors_again_but_a_hunts_are_not(
        repo, ready, fake, lander_pass, configure, monkeypatch, ends, hunt):
    left = [SECOND, THIRD]
    if ends is moved_while_red:
        # One member, on a target with no full run read, so it asks for a comparison.
        left, fake.main_word = [THIRD], ci.ABSENT
    whole, survivors = lone_survivors(repo, ready, fake, lander_pass, configure,
                                      names=tuple(left))
    if hunt:
        queue_file.append("proj-a", {**_built(0, source=[whole.id, 1]), "members": []})
        queue_file.append("proj-a", _ended(0, batching.HALVED_WHY))
        assert queue().trees().hunting(survivors)

    why = ends(repo, fake, lander_pass, monkeypatch, survivors)

    ended = queue().batch(survivors.id)
    assert ended.why == why
    if ends is gate_lost_at_the_landing:
        left = [THIRD]
    assert [[one[0] for one in group] for group in ended.regroups] == [left]
    assert ended.regroup_roles == [None if hunt else batching.SURVIVORS]
    assert ended.regroup_ids == [None if hunt else survivors.group_id]
    lander_pass(5.0)
    again = batch_of(THIRD)
    assert again.source == (survivors.id, 0) and again.main == repo.rev("main")
    assert again.role == (None if hunt else batching.SURVIVORS)
    join(ready, FOURTH)
    lander_pass(6.0)
    assert batch_of(THIRD).id == again.id
    if hunt:
        assert not any(one.on == again.id for one in queue().batches)
    else:
        assert batch_of(FOURTH).on == again.id


@pytest.mark.parametrize("role", [batching.HALF, batching.SUSPECT, batching.REST,
                                  batching.EACH_ALONE, batching.CONFIRMATION, None,
                                  "a hunt's survivors"])
def test_any_other_group_is_built_on_the_head_and_keeps_its_run_when_the_target_moves(
        repo, ready, fake, lander_pass, configure, role):
    lower, upper = two_batches(ready, fake, lander_pass, configure, cap=4, names=(SECOND,))
    if role == "a hunt's survivors":
        role = batching.SURVIVORS
        queue_file.append("proj-a", {**_built(0, on=lower.id), "members": []})
        queue_file.append("proj-a", _ended(0, batching.HALVED_WHY))
        assert queue().trees().hunting(upper)
    group = [[SECOND, "B1", upper.members[0][2]]]
    queue_file.append("proj-a", {
        **_ended(1, "x"), "id": upper.id,
        **({"regroups": [group]} if role is None else
           {"groups": [{"id": f"{upper.id}:{role}", "role": role, "members": group}]})})

    lander_pass(1.0)

    built = batch_of(SECOND)
    assert built.source == (upper.id, 0) and built.role == role
    assert built.on is None and built.main == repo.rev("main")
    repo.commit("shared.txt", "a hand commit on main")
    lander_pass(2.0)
    assert not queue().batch(built.id).ended and carries(built.id) == []
    # An ordinary batch at the same base ends.
    assert queue().batch(lower.id).why == batching.MOVED_WHY


def test_survivors_that_cant_follow_a_carrys_merge_are_built_on_it_before_the_waiting(
        repo, ready, fake, lander_pass, configure, monkeypatch):
    lower, _upper, survivors = survivors_on_lower(ready, fake, lander_pass, configure)
    real = batching._Pass.merge_onto

    def merge_onto(self, batch, head):
        if batch.id == survivors.id:
            return None, "the merge conflicts on c-round.txt", {}
        return real(self, batch, head)

    monkeypatch.setattr(batching._Pass, "merge_onto", merge_onto)
    repo.commit("hand.txt", "a hand commit on main")
    join(ready, FOURTH)
    gate = gated(fake)
    fake.words[str(lower.candidate)] = ci.GREEN

    lander_pass(2.0)

    (started,) = carry_checks(lower.id)
    assert queue().batch(survivors.id).why == batching.MOVED_WHY
    again = batch_of(THIRD)
    assert again.source == (survivors.id, 0) and again.role == batching.SURVIVORS
    assert again.on == lower.id and again.main == started["commit"]
    assert state_of(FOURTH) == queue_file.QUEUED

    lander_pass(3.0)

    assert batch_of(FOURTH).on == again.id
    assert not fake.started[0].ended()
    gate.set()
