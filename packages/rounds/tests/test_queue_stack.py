"""Stacked merge-queue batches: their base, landing order, cascade, red wait, cap,
split halves, carry through a lower batch, records, refs, and queue view."""

from __future__ import annotations

import pytest
from test_queue_batch import (  # noqa: F401 -- fixtures
    DEPARTURES, OTHER, ROUND, Killed, back_from, configure, depart, fake, lander_pass, queue,
    ready, repo)
from test_queue_carry import install_reach, set_answers

from moxi_rounds import batching, ci, queue_ci, queue_file, queue_view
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
        repo, ready, fake, lander_pass, configure, tmp_path):
    log_path, answers = install_reach(
        tmp_path, configure, extra="batches_at_once = 2")
    lower, upper = make_stack(ready, fake, lander_pass)
    repo.commit("hand.txt", "main moved")
    head = repo.rev("main")
    set_answers(answers, {
        f"{lower.candidate} {lower.main}": ["lower-pkg"],
        f"{head} {lower.main}": ["main-pkg"],
        f"{upper.candidate} {upper.main}": ["upper-pkg"],
        "*": [],
    })
    fake.words[str(lower.candidate)] = ci.GREEN
    fake.words[str(upper.candidate)] = ci.GREEN

    lander_pass()

    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert queue().member(OTHER, "B1").state == queue_file.LANDED
    lower_carry = next(one for one in queue().batch(lower.id).runs
                       if one.get("kind") == batching.CARRY and one.get("carried"))
    upper_carry = next(one for one in queue().batch(upper.id).runs
                       if one.get("kind") == batching.CARRY and one.get("carried"))
    assert upper_carry["paths"] == ["hand.txt"]
    assert upper_carry["reach"] == {"batch": ["upper-pkg"], "main": ["main-pkg"]}
    assert upper_carry["onto"] == lower_carry["commit"]
    assert repo.rev("main") == upper_carry["commit"]
    assert log_path.read_text(encoding="utf-8").splitlines()[-1] == \
        f"{lower_carry['commit']} {lower_carry['commit']}"


def test_a_red_stack_ends_when_the_batch_below_lands_carried(
        repo, ready, fake, lander_pass, configure, tmp_path):
    _log_path, answers = install_reach(
        tmp_path, configure, extra="batches_at_once = 2")
    lower, upper = make_stack(ready, fake, lander_pass)
    red_upper_while_lower_runs(lower, upper, fake, lander_pass)
    repo.commit("hand.txt", "main moved")
    head = repo.rev("main")
    set_answers(answers, {
        f"{lower.candidate} {lower.main}": ["lower-pkg"],
        f"{head} {lower.main}": ["main-pkg"],
    })
    fake.words[str(lower.candidate)] = ci.GREEN
    fake.words[str(upper.candidate)] = ci.RED

    lander_pass(4.0)

    assert queue().batch(lower.id).why == batching.LANDED_WHY
    assert queue().batch(upper.id).why == batching.MOVED_WHY
    assert queue().member(OTHER, "B1").state == queue_file.QUEUED
    assert queue().waiting_on is None
    assert not any(one.get("kind") == batching.CARRY for one in queue().batch(upper.id).runs)
    assert not any(ref == "ci/main" for _commit, ref in fake.pushes)
