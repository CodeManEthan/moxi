"""The lander's critical hold: while a member at a level that runs alone is in the
queue, no other batch runs CI. When it is on, what the pass builds while it is, how each
batch already running is decided (let finish, landed, or ended with its members back in
their places), the estimate of CI left that decision rests on, the target's full runs it
puts off, when it lifts, what the queue view says, and a lander killed midway."""

from __future__ import annotations

import pytest
from test_queue_batch import (  # noqa: F401 -- fixtures
    IN_SCOPED, OTHER, ROUND, Killed, back_from, beside_hunt, configure, events, fake,
    halve_four, lander_pass, queue, ready, repo)
from test_queue_levels import fold, group, groups_built, join, level_event
from test_queue_stack import HUNT, _built, _ended, configure_cap, pass_obj

from moxi_rounds import (batching, ci, critical_hold, joining, queue_ci, queue_file,
                         queue_log, queue_view, write)

THIRD = "proj-a/c-round"
CI_TABLE = 'ci = { workflows = ["ci.yml"], local = "none" }'
REF_CI = ('ci = { workflows = ["ci.yml"], local = "none", ref = "ci/{branch}", '
          'remote = "origin" }')


def raise_alone(name: str) -> None:
    """Move `name`'s B1 to the shipped level that runs alone, where it stands."""
    queue_file.append("proj-a", level_event(name, "critical"))


def history(*took_s: float) -> None:
    """Batches of the repo that read green with no rerun, oldest first, each taking
    `took_s` from its push to its green read: what the estimate reads."""
    for index, took in enumerate(took_s):
        batch_id = f"old-{index}"
        for event in (
                {"event": queue_file.BATCH, "state": queue_file.BUILT, "id": batch_id,
                 "n": 0, "main": "0" * 40, "branch": f"queue-{batch_id}",
                 "candidate": "0" * 40, "target": "main", "members": []},
                {"event": queue_file.RUN, "batch": batch_id, "kind": batching.PUSHED,
                 "pushed_s": -100000.0},
                {"event": queue_file.RUN, "batch": batch_id, "kind": batching.READ,
                 "reading": ci.GREEN, "at_s": -100000.0 + took},
                {"event": queue_file.BATCH, "state": queue_file.ENDED, "id": batch_id,
                 "why": batching.LANDED_WHY, "keeps_members": True}):
            queue_file.append("proj-a", event)


def decisions(batch_id: str) -> list[dict]:
    return [one for one in queue().batch(batch_id).runs
            if one.get("kind") == critical_hold.DECIDED]


def hold_events() -> list[str]:
    return [one["state"] for one in queue().events
            if one.get("event") == queue_file.CRITICAL_HOLD]


def alone_batches() -> list[queue_file.Batch]:
    return [one for one in queue().batches if one.alone]


def kept_places(tmp_path, batch_id: str, names: list[str]) -> None:
    """`batch_id` ended for the hold, and each of `names` waits again in its place, its
    round's log naming the batch and the why; nothing was ejected or left."""
    found = queue()
    assert found.batch(batch_id).ended and found.batch(batch_id).why == batching.CRITICAL_WHY
    for name in names:
        assert found.member(name, "B1").state == queue_file.QUEUED
        back_from(tmp_path, name, batch_id)
        assert events(tmp_path, name, queue_log.REQUEUED)[-1]["why"] == batching.CRITICAL_WHY
    assert not any(one.get("event") in (queue_file.EJECTED, queue_file.LEFT)
                   for one in found.events)


def pending_then_alone(ready, fake, lander_pass, *, now: float = 60.0) -> queue_file.Batch:
    """ROUND built alone in a batch, pushed at 0 and pending; then OTHER joined and moved
    to the level that runs alone, and one pass at `now`. The batch."""
    fake.word = ci.PENDING
    ready()
    lander_pass(0.0)
    batch = queue().running()
    ready(OTHER, branch="other", file="other.txt")
    raise_alone(OTHER)
    lander_pass(now)
    return batch


# -- when it is on -----------------------------------------------------------------------

def built(n: int, *members: str, **fields) -> dict:
    return {**_built(n, **fields),
            "members": [{write.ROUND: one, "stage": "B1", "tip": "a" * 40}
                        for one in members]}


@pytest.mark.parametrize(("events", "member", "batch"), [
    ([join("p/crit", "critical"), built(1, "p/crit", alone=True)], "p/crit", "b-1"),
    ([join("p/plain"), join("p/crit", "critical")], "p/crit", None),
    ([*group("p/crit"), join("p/crit", "critical")], "p/crit", None),
    ([join("p/plain"), join("p/raised"), built(1, "p/plain", "p/raised"),
      level_event("p/raised", "critical")], "p/raised", "b-1"),
], ids=["a running alone batch", "waiting in the line", "in an unbuilt source group",
        "raised in a batched batch"])
def test_the_hold_is_on_for_an_alone_member_wherever_it_is_in_the_queue(
        fenced, events, member, batch):
    found = fold(*events).critical_hold()
    assert found is not None and found.member.name == member
    assert (None if found.batch is None else found.batch.id) == batch


def test_the_hold_names_the_running_alone_batch_first_then_the_first_alone_member_waiting(
        fenced):
    found = fold(join("p/one", "critical"), join("p/two", "critical", rank=2),
                 join("p/three"), built(1, "p/three"), level_event("p/three", "critical"))
    assert found.critical_hold().member.name == "p/two"
    running = fold(join("p/one", "critical"), join("p/two", "critical", rank=2),
                   built(1, "p/one", alone=True))
    assert running.critical_hold().member.name == "p/one"


@pytest.mark.parametrize("events", [
    [join("p/plain"), join("p/prio", "priority"), join("p/old", urgent=True)],
    [join("p/parked", "parked"), built(1, "p/parked")],
    [join("p/one"), built(1, "p/one"),
     {"event": queue_file.LANDED, write.ROUND: "p/one", "stage": "B1", "tip": "a" * 40},
     level_event("p/one", "critical")],
], ids=["no alone level", "parked", "landed then raised"])
def test_the_hold_is_off_with_no_alone_member_in_the_queue(fenced, events):
    assert fold(*events).critical_hold() is None


def test_a_member_set_aside_by_a_presence_hold_does_not_count(fenced):
    from test_queue_levels import HELD, RELEASE

    assert fold(*HELD).critical_hold() is None
    assert fold(*HELD, RELEASE).critical_hold().member.name == "p/crit"


def test_a_member_that_turns_alone_during_a_pass_turns_the_hold_on_at_the_next(
        repo, ready, fake, lander_pass, monkeypatch):
    fake.word = ci.PENDING
    ready()
    ready(OTHER, branch="other", file="other.txt")
    lander_pass(0.0)
    (batch,) = queue().running_batches()
    ready(THIRD, branch="third", file="third.txt")
    real = batching._Pass.holds

    def turns(self):
        raise_alone(THIRD)
        monkeypatch.setattr(batching._Pass, "holds", real)
        real(self)

    monkeypatch.setattr(batching._Pass, "holds", turns)
    lander_pass(1.0)
    assert hold_events() == [] and not queue().batch(batch.id).ended
    lander_pass(2.0)
    assert hold_events() == [critical_hold.ON]
    assert queue().batch(batch.id).why == batching.CRITICAL_WHY


# -- what it builds ----------------------------------------------------------------------

def asked_builds(fake, events: list[dict]) -> list[tuple[list[str], bool]]:
    """What one pass's `batches` asks `build` for on the queue `events` fold to, the
    running batches' own steps left out: each build's members and whether alone."""
    lander = pass_obj(fake)
    found = queue_file.fold("proj-a", events)
    lander.critical = found.critical_hold()
    asked: list[tuple[list[str], bool]] = []
    lander.build = lambda _q, members, **fields: asked.append(
        ([one.name for one in members], fields.get("alone", False)))
    lander.advance = lambda *_a: None
    lander.cascade = lambda *_a: False
    lander.held_step = lambda *_a: False
    original = queue_file.read
    try:
        queue_file.read = lambda *_a, **_k: queue_file.fold("proj-a", events)
        lander.batches(found)
    finally:
        queue_file.read = original
    return asked


PUSHED_5 = [_built(5, target="main"),
            {"event": queue_file.RUN, "batch": "b-5", "kind": batching.PUSHED}]
BESIDE = [*HUNT, _built(4, beside=True, target="main"),
          {"event": queue_file.RUN, "batch": "b-4", "kind": batching.PUSHED}]
#: Each way a batched batch is built, the queue it is built on, and what is built there.
BUILDS = {
    "take": ([join("p/plain")], [(["p/plain"], False)]),
    "stack": ([*PUSHED_5, join("p/plain")], [(["p/plain"], False)]),
    "beside a hunt": ([*HUNT, join("p/plain")], [(["p/plain"], False)]),
    "stack beside a hunt": ([*BESIDE, join("p/old", urgent=True)], [(["p/old"], False)]),
    "a source group": ([*group("p/a", "p/b"), join("p/a"), join("p/b")],
                       [(["p/a", "p/b"], False)]),
}


@pytest.mark.parametrize("how", list(BUILDS))
def test_while_the_hold_is_on_no_batched_batch_is_built_and_off_each_is_built_as_today(
        repo, fake, configure, how):
    configure_cap(configure, 2)
    events, today = BUILDS[how]
    assert asked_builds(fake, events) == today
    held = asked_builds(fake, [*events, join("p/crit", "critical")])
    running = any(not one.ended for one in queue_file.fold("proj-a", events).batches)
    assert held == ([] if running else [(["p/crit"], True)])


def test_the_alone_member_is_built_by_itself_from_its_source_group(repo, fake, configure):
    events = [*group("p/crit"), join("p/crit", "critical"), join("p/plain")]
    assert asked_builds(fake, events) == [(["p/crit"], True)]


# -- a batch running when the hold starts ------------------------------------------------

def test_the_whole_of_it_once(repo, ready, fake, lander_pass, tmp_path):
    history(900, 1000, 1100, 1200, 1300)
    batch = pending_then_alone(ready, fake, lander_pass)
    (record,) = decisions(batch.id)
    assert record["decision"] == critical_hold.END and record["left_s"] == 1040.0
    kept_places(tmp_path, batch.id, [ROUND])
    assert alone_batches() == []

    lander_pass(120.0)
    (alone,) = alone_batches()
    assert [one[:2] for one in alone.members] == [(OTHER, "B1")]
    assert queue().member(ROUND, "B1").state == queue_file.QUEUED


def test_a_let_finish_batch_that_reads_green_lands(repo, ready, fake, lander_pass):
    history(300, 300, 300, 300, 300)
    batch = pending_then_alone(ready, fake, lander_pass)
    (record,) = decisions(batch.id)
    assert (record["decision"], record["left_s"], record["until"], record["at_s"],
            record["hold"]) == (critical_hold.FINISH, 240.0, 660.0, 60.0,
                                critical_hold.open_hold(queue()))
    assert alone_batches() == []
    fake.words[str(batch.candidate)] = ci.GREEN
    lander_pass(120.0)
    assert queue().batch(batch.id).why == batching.LANDED_WHY
    lander_pass(180.0)
    assert [one[:2] for one in alone_batches()[0].members] == [(OTHER, "B1")]


def test_a_let_finish_batch_still_running_at_until_is_ended(
        repo, ready, fake, lander_pass, tmp_path):
    history(300, 300, 300, 300, 300)
    batch = pending_then_alone(ready, fake, lander_pass)
    lander_pass(659.0)
    assert not queue().batch(batch.id).ended
    lander_pass(660.0)
    kept_places(tmp_path, batch.id, [ROUND])
    assert len(decisions(batch.id)) == 1


@pytest.mark.parametrize("took", [660, 2000], ids=["at the threshold", "over it"])
def test_a_batch_whose_estimate_is_at_or_over_the_threshold_is_ended(
        repo, ready, fake, lander_pass, tmp_path, took):
    history(*[took] * 5)
    batch = pending_then_alone(ready, fake, lander_pass)
    (record,) = decisions(batch.id)
    assert (record["decision"], record["left_s"]) == (critical_hold.END, took - 60.0)
    kept_places(tmp_path, batch.id, [ROUND])


def test_a_batch_with_no_estimate_is_ended(repo, ready, fake, lander_pass, tmp_path):
    batch = pending_then_alone(ready, fake, lander_pass)
    (record,) = decisions(batch.id)
    assert record == {**record, "decision": critical_hold.END} and "left_s" not in record
    kept_places(tmp_path, batch.id, [ROUND])


def test_with_let_finish_minutes_0_every_running_batch_is_ended(
        repo, ready, fake, lander_pass, configure, tmp_path):
    configure(f"let_finish_minutes = 0\nbatches_at_once = 2\n{CI_TABLE}")
    history(300, 300, 300, 300, 300)
    fake.word = ci.PENDING
    ready()
    lander_pass(0.0)
    ready(OTHER, branch="other", file="other.txt")
    lander_pass(0.0)
    lower, upper = queue().running_batches()
    fake.words[str(upper.candidate)] = ci.GREEN
    ready(THIRD, branch="third", file="third.txt")
    raise_alone(THIRD)
    lander_pass(60.0)
    assert [decisions(one.id)[0]["decision"] for one in (lower, upper)] == [
        critical_hold.END, critical_hold.END]
    kept_places(tmp_path, lower.id, [ROUND])
    kept_places(tmp_path, upper.id, [OTHER])


def test_a_batch_built_and_not_pushed_is_ended(repo, ready, fake, lander_pass, tmp_path):
    history(300, 300, 300, 300, 300)
    fake.refusal = "the network is down"
    batch = pending_then_alone(ready, fake, lander_pass)
    assert not any(one.get("kind") == batching.PUSHED for one in queue().batch(batch.id).runs)
    assert decisions(batch.id)[0]["decision"] == critical_hold.END
    kept_places(tmp_path, batch.id, [ROUND])


@pytest.mark.parametrize("word", [ci.ABSENT, ci.CANCELLED], ids=["absent", "cancelled"])
def test_a_batch_whose_reading_is_absent_or_cancelled_is_ended(
        repo, ready, fake, lander_pass, tmp_path, word):
    history(300, 300, 300, 300, 300)
    fake.word = ci.PENDING
    ready()
    lander_pass(0.0)
    batch = queue().running()
    fake.word = word
    ready(OTHER, branch="other", file="other.txt")
    raise_alone(OTHER)
    lander_pass(60.0)
    assert decisions(batch.id)[0]["decision"] == critical_hold.END
    kept_places(tmp_path, batch.id, [ROUND])


@pytest.mark.parametrize("local", ["not run", "failed"])
def test_a_batch_whose_local_check_is_not_run_or_failed_is_ended(
        repo, ready, fake, lander_pass, configure, tmp_path, local):
    configure('ci = { workflows = ["ci.yml"], local = { command = "ci-local" } }')
    history(300, 300, 300, 300, 300)
    if local == "not run":
        fake.local_refusal = "the check line made no progress for 21600 s"
    else:
        fake.local_code = 1
    batch = pending_then_alone(ready, fake, lander_pass)
    assert decisions(batch.id)[0]["decision"] == critical_hold.END
    kept_places(tmp_path, batch.id, [ROUND])
    assert fake.reruns == []


def red_rerun(ready, fake, lander_pass) -> queue_file.Batch:
    """ROUND's batch read red at 0 and its failed jobs rerun, at 0."""
    history(300, 300, 300, 300, 300)
    fake.word, fake.failed = ci.RED, [IN_SCOPED]
    ready()
    lander_pass(0.0)
    lander_pass(0.0)
    batch = queue().running()
    assert [one["kind"] for one in batch.runs][-1] == batching.RERUN and len(fake.reruns) == 1
    return batch


@pytest.mark.parametrize("then", [ci.GREEN, ci.RED])
def test_a_batch_in_its_red_rerun_under_the_threshold_finishes_on_green_and_ends_on_red(
        repo, ready, fake, lander_pass, tmp_path, then):
    batch = red_rerun(ready, fake, lander_pass)
    fake.word = ci.PENDING
    ready(OTHER, branch="other", file="other.txt")
    raise_alone(OTHER)
    lander_pass(60.0)
    (record,) = decisions(batch.id)
    assert (record["decision"], record["left_s"]) == (critical_hold.FINISH, 240.0)
    fake.word = then
    lander_pass(120.0)
    if then == ci.GREEN:
        assert queue().batch(batch.id).why == batching.LANDED_WHY
    else:
        kept_places(tmp_path, batch.id, [ROUND])
        assert len(fake.reruns) == 1 and fake.failure_reads == []


def test_a_batch_red_past_its_rerun_is_ended(repo, ready, fake, lander_pass, tmp_path):
    batch = red_rerun(ready, fake, lander_pass)
    ready(OTHER, branch="other", file="other.txt")
    raise_alone(OTHER)
    lander_pass(60.0)
    assert decisions(batch.id)[0]["decision"] == critical_hold.END
    kept_places(tmp_path, batch.id, [ROUND])
    assert len(fake.reruns) == 1


@pytest.mark.parametrize("main", [ci.PENDING, ci.ABSENT],
                         ids=["a full run going", "a comparison not yet started"])
def test_a_batch_waiting_on_its_base_is_ended_and_the_alone_batch_built_the_next_pass(
        repo, ready, fake, lander_pass, configure, tmp_path, main):
    configure(REF_CI)
    main_head = repo.rev("main")
    fake.words[main_head] = main
    batch = red_rerun(ready, fake, lander_pass)
    lander_pass(batching.ABSENT_S)
    found = queue().batch(batch.id)
    assert not found.ended and queue().waiting_on["reason"].startswith("the full run of main")
    assert any(one.get("kind") == batching.COMPARISON for one in found.runs)
    assert (main == ci.ABSENT) == (main_head in [commit for commit, _ref in fake.pushes])
    ready(OTHER, branch="other", file="other.txt")
    raise_alone(OTHER)
    lander_pass(batching.ABSENT_S + 1)
    kept_places(tmp_path, batch.id, [ROUND])
    lander_pass(batching.ABSENT_S + 2)
    (alone,) = alone_batches()
    assert [one[:2] for one in alone.members] == [(OTHER, "B1")]


def test_a_hunts_halves_are_ended_and_keep_their_role(repo, ready, fake, lander_pass,
                                                      tmp_path):
    parent, names, halves, _said = halve_four(repo, ready, fake, lander_pass, [IN_SCOPED])
    assert len(halves) == 2 and all(one.role == batching.HALF for one in halves)
    ready(THIRD, branch="third", file="third.txt")
    raise_alone(THIRD)
    lander_pass(batching.ABSENT_S + 1)
    for half in halves:
        assert decisions(half.id)[0]["decision"] == critical_hold.END
        assert queue().batch(half.id).why == batching.CRITICAL_WHY
    roles = sorted(queue().group_fields(source)["role"] for source, _m in queue().regrouped())
    assert roles == [batching.HALF, batching.HALF]
    assert sorted(one.name for _s, members in queue().regrouped() for one in members) == \
        sorted(names)
    assert not any(one.get("event") in (queue_file.EJECTED, queue_file.LEFT)
                   for one in queue().events)
    lander_pass(batching.ABSENT_S + 2)
    assert [one[:2] for one in alone_batches()[0].members] == [(THIRD, "B1")]


def test_a_confirmation_is_ended_and_keeps_its_role(repo, ready, fake, lander_pass,
                                                     tmp_path):
    fake.word, fake.failed = ci.RED, [IN_SCOPED]
    fake.words[repo.rev("main")] = ci.GREEN
    ready()
    lander_pass(0.0)
    lander_pass(0.0)
    lander_pass(batching.ABSENT_S)
    confirming = queue().running()
    assert confirming.role == batching.CONFIRMATION
    ready(OTHER, branch="other", file="other.txt")
    raise_alone(OTHER)
    lander_pass(batching.ABSENT_S + 1)
    assert decisions(confirming.id)[0]["decision"] == critical_hold.END
    assert queue().batch(confirming.id).why == batching.CRITICAL_WHY
    ((source, members),) = queue().regrouped()
    assert queue().group_fields(source)["role"] == batching.CONFIRMATION
    assert [one.name for one in members] == [ROUND]


def test_an_ended_candidates_unfinished_run_is_cancelled_once(
        repo, ready, fake, lander_pass):
    fake.going = lambda: True
    batch = pending_then_alone(ready, fake, lander_pass)
    assert queue().batch(batch.id).why == batching.CRITICAL_WHY
    assert fake.cancels == [("101",)]
    lander_pass(120.0)
    assert fake.cancels == [("101",)]


def test_members_of_an_ended_batch_wait_at_their_own_join_lines_in_their_order(
        repo, ready, fake, lander_pass, tmp_path):
    fake.word = ci.PENDING
    ready()
    ready(OTHER, branch="other", file="other.txt")
    lander_pass(0.0)
    batch = queue().running()
    ready(THIRD, branch="third", file="third.txt")
    raise_alone(THIRD)
    lander_pass(60.0)
    kept_places(tmp_path, batch.id, [ROUND, OTHER])
    assert [one.name for one in queue().waiting()] == [THIRD, ROUND, OTHER]
    assert queue().regrouped() == []


def test_a_green_batch_stacked_on_a_let_finish_batch_lands_after_it(
        repo, ready, fake, lander_pass, configure):
    configure_cap(configure, 2)
    history(300, 300, 300, 300, 300)
    fake.word = ci.PENDING
    ready()
    lander_pass(0.0)
    ready(OTHER, branch="other", file="other.txt")
    lander_pass(0.0)
    lower, upper = queue().running_batches()
    fake.words[str(upper.candidate)] = ci.GREEN
    ready(THIRD, branch="third", file="third.txt")
    raise_alone(THIRD)
    lander_pass(60.0)
    assert [decisions(one.id)[0]["decision"] for one in (lower, upper)] == [
        critical_hold.FINISH, critical_hold.LAND]
    fake.words[str(lower.candidate)] = ci.GREEN
    lander_pass(120.0)
    assert [queue().batch(one.id).why for one in (lower, upper)] == [
        batching.LANDED_WHY, batching.LANDED_WHY]


def test_a_green_batch_stacked_on_a_let_finish_batch_is_ended_with_it(
        repo, ready, fake, lander_pass, configure, tmp_path):
    configure_cap(configure, 2)
    history(300, 300, 300, 300, 300)
    fake.word = ci.PENDING
    ready()
    lander_pass(0.0)
    ready(OTHER, branch="other", file="other.txt")
    lander_pass(0.0)
    lower, upper = queue().running_batches()
    fake.words[str(upper.candidate)] = ci.GREEN
    ready(THIRD, branch="third", file="third.txt")
    raise_alone(THIRD)
    lander_pass(60.0)
    lander_pass(660.0)
    kept_places(tmp_path, lower.id, [ROUND])
    kept_places(tmp_path, upper.id, [OTHER])
    assert [len(decisions(one.id)) for one in (lower, upper)] == [1, 1]


def test_a_green_batch_whose_carrys_check_still_runs_at_until_is_ended(
        repo, ready, fake, lander_pass, tmp_path):
    import threading

    fake.word = ci.PENDING
    ready()
    lander_pass(0.0)
    batch = queue().running()
    repo.commit("hand.txt", "main moved")
    fake.check_gate = threading.Event()
    fake.words[str(batch.candidate)] = ci.GREEN
    lander_pass(1.0)
    assert len(fake.started) == 1 and not fake.started[0].ended()
    ready(OTHER, branch="other", file="other.txt")
    raise_alone(OTHER)
    lander_pass(2.0)
    (record,) = decisions(batch.id)
    assert (record["decision"], record["until"]) == (critical_hold.LAND, 602.0)
    assert not queue().batch(batch.id).ended
    lander_pass(602.0)
    kept_places(tmp_path, batch.id, [ROUND])
    lander_pass(603.0)
    assert [one.get("why") for one in queue().batch(batch.id).runs
            if one.get("kind") == batching.CARRY_CHECK_ENDED] == ["its batch ended"]


def test_a_green_batch_beside_a_hunt_lands_once_the_hunts_batches_are_ended(
        repo, ready, fake, lander_pass, tmp_path):
    _parent, halves, beside, now = beside_hunt(repo, ready, fake, lander_pass)
    fake.words[str(beside.candidate)] = ci.GREEN
    ready(THIRD, branch="third", file="third.txt")
    raise_alone(THIRD)
    lander_pass(now)
    for half in halves:
        assert queue().batch(half.id).why == batching.CRITICAL_WHY
    assert decisions(beside.id)[0]["decision"] == critical_hold.LAND
    assert queue().batch(beside.id).why == batching.LANDED_WHY
    lander_pass(now + 1)
    assert [one[:2] for one in alone_batches()[0].members] == [(THIRD, "B1")]


def test_a_batch_whose_landing_commit_is_on_the_target_is_finished_as_landed(
        repo, ready, fake, lander_pass):
    fake.word = ci.PENDING
    ready()
    lander_pass(0.0)
    batch = queue().running()
    repo.git("merge", "--ff-only", "--quiet", str(batch.candidate))
    ready(OTHER, branch="other", file="other.txt")
    raise_alone(OTHER)
    lander_pass(60.0)
    assert decisions(batch.id)[0]["decision"] == critical_hold.END
    assert queue().batch(batch.id).why == batching.LANDED_WHY
    assert queue().member(ROUND, "B1").state == queue_file.LANDED


# -- the target's full runs --------------------------------------------------------------

def head_runs(head: str) -> list[dict]:
    return [one for one in queue().head_runs if one.get("head") == head]


def owe(head: str, **fields) -> None:
    """`head` pushed for a full run at 0, to the target's ref."""
    queue_file.append("proj-a", {"event": queue_file.RUN, "head": head,
                                 "kind": batching.PUSHED, "ref": "ci/main", "pushed_s": 0.0,
                                 "code": 0, "said": "", **fields})


def main_red_at(head: str) -> None:
    queue_file.append("proj-a", {"event": queue_file.RED, "head": head, "run": ["9"],
                                 "covers": [], "failures": [], "since": head,
                                 "owner": None, "owning": None, "starts": True})


def held_by_a_finishing_batch(ready, fake, lander_pass, now: float) -> queue_file.Batch:
    """ROUND's batch pushed at 0 and pending, let finish when OTHER, raised to the level
    that runs alone, starts the hold at `now`: the hold stays on and no alone batch runs."""
    history(*[now + 300] * 5)
    fake.word = ci.PENDING
    ready()
    lander_pass(0.0)
    return queue().running()


def test_under_the_hold_owed_heads_are_neither_pushed_nor_rerun_and_after_it_they_are(
        repo, ready, fake, lander_pass, configure):
    configure(REF_CI)
    red = repo.commit("h0.txt", "a red head")
    pushed_again = repo.commit("h1.txt", "a head owed a second push")
    rerun_owed = repo.commit("h2.txt", "a head owed a rerun")
    fake.words[repo.commit("h3.txt", "the target's head")] = ci.PENDING
    batch = held_by_a_finishing_batch(ready, fake, lander_pass, 700.0)
    main_red_at(red)
    owe(pushed_again)
    owe(rerun_owed)
    fake.words[pushed_again] = ci.ABSENT
    fake.words[rerun_owed] = ci.RED
    fake.full_run_ids[rerun_owed] = "404"
    before = (len(head_runs(pushed_again)), len(head_runs(rerun_owed)), list(fake.pushes))
    ready(OTHER, branch="other", file="other.txt")
    raise_alone(OTHER)

    for now in (700.0, 760.0):
        lander_pass(now)
        assert hold_events() == [critical_hold.ON]
        assert decisions(batch.id)[0]["decision"] == critical_hold.FINISH
        assert (len(head_runs(pushed_again)), len(head_runs(rerun_owed)),
                list(fake.pushes)) == before
        assert fake.reruns == [] and fake.cancels == []

    queue_file.append("proj-a", level_event(OTHER, "normal"))
    lander_pass(800.0)
    assert hold_events() == [critical_hold.ON, critical_hold.OFF]
    assert (pushed_again, "ci/main") in fake.pushes
    assert fake.reruns == [(("404",), True)]


def test_under_the_hold_a_red_targets_landing_is_not_pushed_and_after_it_it_is(
        repo, ready, fake, lander_pass, configure):
    configure(REF_CI)
    red = repo.commit("h1.txt", "a red head")
    landing = repo.commit("h2.txt", "a landing never pushed")
    fake.words[landing] = ci.ABSENT
    batch = held_by_a_finishing_batch(ready, fake, lander_pass, 700.0)
    main_red_at(red)
    queue_file.append("proj-a", {"event": queue_file.LANDED, write.ROUND: "proj-a/fix",
                                 "stage": "B1", "tip": "f" * 40, "landing": landing})
    ready(OTHER, branch="other", file="other.txt")
    raise_alone(OTHER)
    before = head_runs(landing)
    lander_pass(700.0)
    assert decisions(batch.id)[0]["decision"] == critical_hold.FINISH
    assert head_runs(landing) == before and (landing, "ci/main") not in fake.pushes
    queue_file.append("proj-a", level_event(OTHER, "normal"))
    lander_pass(760.0)
    assert (landing, "ci/main") in fake.pushes


def test_under_the_hold_a_full_run_going_is_not_cancelled_and_its_green_read_is_recorded(
        repo, ready, fake, lander_pass, configure):
    configure(REF_CI)
    going = repo.commit("h1.txt", "a head whose full run goes")
    fake.words[repo.commit("h2.txt", "the target's head")] = ci.PENDING
    held_by_a_finishing_batch(ready, fake, lander_pass, 700.0)
    owe(going)
    fake.words[going] = ci.RED
    fake.full_run_ids[going] = "505"
    fake.going = lambda: True
    ready(OTHER, branch="other", file="other.txt")
    raise_alone(OTHER)
    lander_pass(700.0)
    assert ("505",) not in fake.cancels and fake.reruns == []
    assert [one["kind"] for one in head_runs(going)] == [batching.PUSHED]
    fake.words[going] = ci.GREEN
    lander_pass(760.0)
    assert hold_events() == [critical_hold.ON]
    assert queue().main_at(going)["event"] == queue_file.GREEN
    assert ("505",) not in fake.cancels


def test_a_push_the_alone_batchs_red_path_needs_is_made_beside_a_put_off_older_head(
        repo, ready, fake, lander_pass, configure):
    configure(REF_CI)
    older = repo.commit("h1.txt", "an older head whose run has ended")
    main_head = repo.commit("h2.txt", "the alone batch's base")
    fake.words[older] = ci.ABSENT
    fake.words[main_head] = ci.ABSENT
    fake.word, fake.failed = ci.RED, [IN_SCOPED]
    ready()
    raise_alone(ROUND)
    lander_pass(0.0)
    (alone,) = alone_batches()
    assert alone.main == main_head
    owe(older)
    lander_pass(0.0)
    assert len(fake.reruns) == 1
    lander_pass(batching.ABSENT_S)
    assert (main_head, "ci/main") in fake.pushes
    assert fake.pushes.count((older, "ci/main")) == 0
    assert [one["kind"] for one in head_runs(older)] == [batching.PUSHED]


def test_the_fix_of_a_red_target_landing_alone_is_pushed_in_the_same_pass_and_the_lift_told(
        repo, ready, fake, lander_pass, configure):
    configure(REF_CI)
    red = repo.commit("h1.txt", "a red head")
    fake.words[red] = ci.PENDING
    main_red_at(red)
    ready()
    raise_alone(ROUND)
    lander_pass(0.0)
    (alone,) = alone_batches()
    assert hold_events() == [critical_hold.ON]
    fake.full_word = ci.ABSENT
    lander_pass(1.0)
    assert queue().batch(alone.id).why == batching.LANDED_WHY
    assert hold_events() == [critical_hold.ON, critical_hold.OFF]
    assert (alone.candidate, "ci/main") in fake.pushes
    told = [one for one in queue().told if one.get("about") == "critical hold"]
    assert [str(one["key"]).split(":")[1] for one in told] == [critical_hold.ON,
                                                               critical_hold.OFF]
    from moxi_rounds import lander

    assert not lander.settled("proj-a", queue())


# -- when it lifts -----------------------------------------------------------------------

def member_event(kind: str, name: str = OTHER, **fields) -> dict:
    return {"event": kind, write.ROUND: name, "stage": "B1",
            "tip": queue().member(name, "B1").tip, **fields}


#: How the one member at the level that runs alone, waiting, stops counting.
GONE = {
    "ejected": lambda: member_event(queue_file.EJECTED, reason="the scan named its tip"),
    "left": lambda: member_event(queue_file.LEFT, reason=queue_file.BY_HAND, by="coder"),
    "lowered": lambda: level_event(OTHER, "normal"),
    "set aside": lambda: member_event(queue_file.HOLD, batch="h-1",
                                      reason="comparison did not prove the failure new"),
}


@pytest.mark.parametrize("how", list(GONE))
def test_the_hold_lifts_at_the_first_pass_that_starts_with_no_alone_member(
        repo, ready, fake, lander_pass, how):
    batch = held_by_a_finishing_batch(ready, fake, lander_pass, 700.0)
    ready(OTHER, branch="other", file="other.txt")
    raise_alone(OTHER)
    lander_pass(700.0)
    assert hold_events() == [critical_hold.ON]
    queue_file.append("proj-a", GONE[how]())
    lander_pass(760.0)
    assert hold_events() == [critical_hold.ON, critical_hold.OFF]
    assert not queue().batch(batch.id).ended and len(decisions(batch.id)) == 1
    lander_pass(2000.0)
    assert not queue().batch(batch.id).ended and alone_batches() == []
    assert hold_events() == [critical_hold.ON, critical_hold.OFF]


@pytest.mark.parametrize("back", ["released", "joined again"])
def test_a_release_or_a_new_join_brings_the_hold_back_and_decides_each_batch_anew(
        repo, ready, fake, lander_pass, back):
    batch = held_by_a_finishing_batch(ready, fake, lander_pass, 700.0)
    ready(OTHER, branch="other", file="other.txt")
    raise_alone(OTHER)
    lander_pass(700.0)
    first = decisions(batch.id)[0]["hold"]
    queue_file.append("proj-a", GONE["set aside" if back == "released" else "left"]())
    lander_pass(760.0)
    if back == "released":
        queue_file.append("proj-a", member_event(
            queue_file.RELEASED, batch="h-1", role="released", group_id="h-1:released:1"))
    else:
        tip = queue().member(OTHER, "B1").tip
        queue_file.append("proj-a", {**join(OTHER, "critical"), "tip": tip})
    lander_pass(820.0)
    assert hold_events() == [critical_hold.ON, critical_hold.OFF, critical_hold.ON]
    second = decisions(batch.id)
    assert [one["hold"] for one in second] == [first, critical_hold.open_hold(queue())]
    assert first != second[-1]["hold"] and second[-1]["decision"] == critical_hold.FINISH
    fake.words[str(batch.candidate)] = ci.GREEN
    lander_pass(880.0)
    assert queue().batch(batch.id).why == batching.LANDED_WHY
    lander_pass(940.0)
    assert [one[:2] for one in alone_batches()[0].members] == [(OTHER, "B1")]


def test_lowering_the_member_of_a_running_alone_batch_lifts_the_hold_once_the_batch_ends(
        repo, ready, fake, lander_pass):
    fake.word = ci.PENDING
    ready(OTHER, branch="other", file="other.txt")
    raise_alone(OTHER)
    lander_pass(0.0)
    (alone,) = alone_batches()
    queue_file.append("proj-a", level_event(OTHER, "normal"))
    lander_pass(60.0)
    assert hold_events() == [critical_hold.ON]
    assert not queue().batch(alone.id).ended
    fake.words[str(alone.candidate)] = ci.GREEN
    lander_pass(120.0)
    assert queue().batch(alone.id).why == batching.LANDED_WHY
    assert hold_events() == [critical_hold.ON, critical_hold.OFF]


def test_the_hold_lifts_in_the_pass_its_alone_batch_lands(repo, ready, fake, lander_pass):
    fake.word = ci.PENDING
    ready()
    raise_alone(ROUND)
    lander_pass(0.0)
    (alone,) = alone_batches()
    fake.words[str(alone.candidate)] = ci.GREEN
    lander_pass(60.0)
    assert queue().batch(alone.id).why == batching.LANDED_WHY
    assert hold_events() == [critical_hold.ON, critical_hold.OFF]
    lander_pass(120.0)
    assert hold_events() == [critical_hold.ON, critical_hold.OFF]


def test_two_alone_members_are_built_alone_one_after_the_other_under_one_hold(
        repo, ready, fake, lander_pass):
    fake.word = ci.PENDING
    ready()
    ready(OTHER, branch="other", file="other.txt")
    raise_alone(ROUND)
    raise_alone(OTHER)
    lander_pass(0.0)
    (first,) = alone_batches()
    assert [one[:2] for one in first.members] == [(ROUND, "B1")]
    fake.words[str(first.candidate)] = ci.GREEN
    lander_pass(60.0)
    assert queue().batch(first.id).why == batching.LANDED_WHY
    assert hold_events() == [critical_hold.ON]
    lander_pass(120.0)
    second = alone_batches()[-1]
    assert [one[:2] for one in second.members] == [(OTHER, "B1")]
    fake.words[str(second.candidate)] = ci.GREEN
    lander_pass(180.0)
    assert hold_events() == [critical_hold.ON, critical_hold.OFF]


def test_an_alone_member_whose_level_does_not_land_while_paused_holds_while_paused(
        repo, ready, fake, lander_pass):
    batch = held_by_a_finishing_batch(ready, fake, lander_pass, 700.0)
    ready(OTHER, branch="other", file="other.txt")
    queue_file.append("proj-a", level_event(OTHER, "critical", lands_while_paused=False))
    lander_pass(700.0)
    queue_file.append("proj-a", {"event": queue_file.PAUSED, "reason": "paused by hand"})
    for now in (760.0, 1300.0, 1400.0):
        lander_pass(now)
    assert hold_events() == [critical_hold.ON]
    assert queue().batch(batch.id).why == batching.CRITICAL_WHY
    assert alone_batches() == []


def test_after_the_lift_a_member_waiting_at_a_higher_level_goes_before_a_kept_place(
        repo, ready, fake, lander_pass, tmp_path):
    batch = pending_then_alone(ready, fake, lander_pass)
    kept_places(tmp_path, batch.id, [ROUND])
    ready(THIRD, branch="third", file="third.txt")
    queue_file.append("proj-a", level_event(THIRD, "priority"))
    lander_pass(120.0)
    (alone,) = alone_batches()
    fake.words[str(alone.candidate)] = ci.GREEN
    lander_pass(180.0)
    assert hold_events() == [critical_hold.ON, critical_hold.OFF]
    lander_pass(240.0)
    built_after = queue().running_batches()[0]
    assert [one[0] for one in built_after.members][0] == THIRD


# -- the estimate ------------------------------------------------------------------------

def timed(batch_id: str, *runs: dict) -> list[dict]:
    return [{"event": queue_file.BATCH, "state": queue_file.BUILT, "id": batch_id, "n": 0,
             "main": "0" * 40, "branch": f"queue-{batch_id}", "candidate": "0" * 40,
             "members": []},
            *({"event": queue_file.RUN, "batch": batch_id, **one} for one in runs)]


def pushed(at: float | None) -> dict:
    return {"kind": batching.PUSHED, **({} if at is None else {"pushed_s": at})}


def read(word: str, at: float | None) -> dict:
    return {"kind": batching.READ, "reading": word, **({} if at is None else {"at_s": at})}


def test_the_estimate_is_the_median_of_the_newest_five_green_batches_with_no_rerun(fenced):
    events = [event for index, took in enumerate([9000, 100, 200, 300, 400, 500])
              for event in timed(f"t-{index}", pushed(0.0), read(ci.PENDING, 5.0),
                                 read(ci.GREEN, took))]
    assert critical_hold.estimate_s(fold(*events)) == 300.0
    assert critical_hold.estimate_s(fold(*events[:4])) == 9000.0
    assert critical_hold.estimate_s(fold()) is None


@pytest.mark.parametrize("runs", [
    [pushed(0.0), read(ci.RED, 50.0),
     {"kind": batching.RERUN, "why": batching.RED_WHY, "at_s": 60.0}, read(ci.GREEN, 99.0)],
    [pushed(0.0), {"kind": batching.MOVE_RERUN}, read(ci.GREEN, 99.0)],
    [pushed(None), read(ci.GREEN, 99.0)],
    [pushed(0.0), read(ci.GREEN, None)],
    [pushed(0.0), read(ci.PENDING, 99.0)],
], ids=["a red rerun", "a moved job's rerun", "no push time", "no read time",
        "not green"])
def test_a_batch_with_a_rerun_or_with_no_times_is_left_out_of_the_estimate(fenced, runs):
    assert critical_hold.estimate_s(fold(*timed("t-1", *runs))) is None


def test_time_run_counts_from_the_newest_push_or_from_the_red_rerun_while_it_runs(fenced):
    found = fold(*timed("t-1", pushed(0.0), pushed(100.0), read(ci.PENDING, 150.0)))
    assert critical_hold.elapsed_s(found.batch("t-1"), 400.0) == 300.0
    rerun = {"kind": batching.RERUN, "why": batching.RED_WHY, "at_s": 250.0, "code": 0}
    found = fold(*timed("t-1", pushed(0.0), read(ci.RED, 200.0), rerun))
    assert critical_hold.elapsed_s(found.batch("t-1"), 400.0) == 150.0
    found = fold(*timed("t-1", pushed(0.0), read(ci.RED, 200.0), rerun,
                        read(ci.RED, 300.0)))
    assert critical_hold.elapsed_s(found.batch("t-1"), 400.0) == 400.0


def test_the_kinds_and_whys_read_here_are_those_the_lander_writes():
    assert (critical_hold.PUSHED, critical_hold.LOCAL, critical_hold.READ,
            critical_hold.RERUN, critical_hold.MOVE_RERUN, critical_hold.RED_WHY,
            critical_hold.DECIDED) == (
        batching.PUSHED, batching.LOCAL, batching.READ, batching.RERUN,
        batching.MOVE_RERUN, batching.RED_WHY, batching.DECIDED)
    assert (critical_hold.GREEN, critical_hold.PENDING, critical_hold.RED,
            critical_hold.CANCELLED, critical_hold.ABSENT) == (
        ci.GREEN, ci.PENDING, ci.RED, queue_ci.CANCELLED, ci.ABSENT)


# -- a lander killed midway --------------------------------------------------------------

def kill_once(monkeypatch, name: str) -> None:
    """`_Pass.name` raises `Killed` the first time it is called, as a lander killed there."""
    real = getattr(batching._Pass, name)

    def killed(self, *args, **kwargs):
        monkeypatch.setattr(batching._Pass, name, real)
        raise Killed

    monkeypatch.setattr(batching._Pass, name, killed)


def told_about_hold() -> list[str]:
    return [str(one["key"]) for one in queue().told if one.get("about") == "critical hold"]


@pytest.mark.parametrize("where", ["end_for_hold", "tell_ended_for_hold", "tell_hold"],
                         ids=["after the held record", "after the end",
                              "after the critical hold event"])
def test_a_lander_killed_midway_finishes_the_hold_once_at_the_next_pass(
        repo, ready, fake, lander_pass, monkeypatch, tmp_path, where):
    fake.word = ci.PENDING
    ready()
    lander_pass(0.0)
    batch = queue().running()
    ready(OTHER, branch="other", file="other.txt")
    raise_alone(OTHER)
    kill_once(monkeypatch, where)
    with pytest.raises(Killed):
        lander_pass(60.0)
    lander_pass(61.0)
    lander_pass(62.0)
    assert hold_events() == [critical_hold.ON]
    assert len(decisions(batch.id)) == 1
    assert [one for one in queue().events if one.get("event") == queue_file.BATCH
            and one.get("state") == queue_file.ENDED and one.get("id") == batch.id
            and one.get("why") == batching.CRITICAL_WHY] != []
    kept_places(tmp_path, batch.id, [ROUND])
    told = told_about_hold()
    assert len([key for key in told if key.startswith("critical hold:on:")]) == 1
    ended = [key for key in told if key.startswith(f"critical hold:{batch.id}:")]
    assert len(ended) == len(set(ended)) and ended
    assert [one[:2] for one in alone_batches()[0].members] == [(OTHER, "B1")]


# -- the queue view ----------------------------------------------------------------------

ON_EVENT = {"event": queue_file.CRITICAL_HOLD, "state": critical_hold.ON,
            write.ROUND: "p/crit", "stage": "B1", "at_s": 0.0}


def view(found: queue_file.Queue, now_s: float = 0.0) -> list[str]:
    return queue_view.lines(found, lander_runs=True, now_s=now_s)


def test_the_view_names_the_hold_and_where_its_member_is(fenced):
    waiting = fold(join("p/plain"), join("p/crit", "critical"))
    assert view(waiting)[2] == "critical hold: p/crit B1 (waiting); other batches wait"
    running = fold(join("p/crit", "critical"), built(1, "p/crit", alone=True))
    assert view(running)[2] == "critical hold: p/crit B1 (in batch b-1); other batches wait"


def test_the_view_says_how_long_a_let_finish_batch_has_left_and_when_it_is_ended(fenced):
    from moxi import times

    events = [join("p/plain"), built(7, "p/plain"),
              {"event": queue_file.RUN, "batch": "b-7", "kind": batching.PUSHED,
               "pushed_s": 0.0},
              join("p/crit", "critical"), ON_EVENT]
    hold = len(events)
    until = 1000.0 + 600.0
    events.append({"event": queue_file.RUN, "batch": "b-7", "kind": critical_hold.DECIDED,
                   "decision": critical_hold.FINISH, "left_s": 480.0, "until": until,
                   "at_s": 1000.0, "hold": hold})
    found = fold(*events)
    assert critical_hold.open_hold(found) == hold
    said = view(found, now_s=1120.0)
    assert said[2:4] == [
        "critical hold: p/crit B1 (waiting); other batches wait",
        f"batch b-7 finishing first: about 6 min left, ended at {times.clock(until)} "
        "if still running"]
    assert "about 0 min left" in view(found, now_s=5000.0)[3]


def test_with_no_alone_member_the_view_has_no_hold_line(fenced, monkeypatch):
    found = fold(join("p/plain"), join("p/prio", "priority"), built(1, "p/plain"),
                 ON_EVENT, {**ON_EVENT, "state": critical_hold.OFF})
    said = view(found)
    assert queue_view.hold_lines(found, 0.0) == []
    monkeypatch.setattr(queue_view, "hold_lines", lambda *_a: [])
    assert view(found) == said
    assert not any("critical" in line for line in said)
