"""The lander's order and take by level: bands, level order, rank and join line; a member
that runs alone, the old urgent band, the paused take, and a member that never runs."""

from __future__ import annotations

import pytest
from test_queue_batch import (  # noqa: F401 -- fixtures
    OTHER, ROUND, configure, events, fake, lander_pass, queue, ready, repo)
from test_queue_stack import HUNT, _built, configure_cap, pass_obj

from moxi_rounds import batching, doctor, lander, levels, queue_file, queue_view, write

#: Each shipped level's `as_set`, as a level mark records it.
AS_SET = {
    "critical": {"runs": "alone", "lands_while_paused": True, "side": "before"},
    "priority": {"runs": "batched", "lands_while_paused": False, "side": "before"},
    "normal": {"runs": "batched", "lands_while_paused": False, "side": "plain"},
    "low": {"runs": "batched", "lands_while_paused": False, "side": "after"},
    "parked": {"runs": "never", "lands_while_paused": False, "side": "after"},
}
PAUSED = {"event": queue_file.PAUSED, "reason": "a pause"}


def join(name: str, level: str | None = None, *, urgent: bool = False, rank: int = 0,
         **as_set) -> dict:
    """A join of `name`'s B1, at `level` when given, as a join with a level writes it."""
    event = {"event": queue_file.JOIN, write.ROUND: name, "stage": "B1", "tip": "a" * 40,
             "urgent": urgent}
    if level is not None:
        event.update(level=level, as_set={**AS_SET[level], **as_set}, rank=rank)
    return event


def level_event(name: str, level: str, *, rank: int = 0, **as_set) -> dict:
    """A queue `level` event moving `name`'s B1 to `level`."""
    return {"event": queue_file.LEVEL, write.ROUND: name, "stage": "B1", "level": level,
            "as_set": {**AS_SET[level], **as_set}, "rank": rank}


def urgent_event(name: str) -> dict:
    return {"event": queue_file.URGENT, write.ROUND: name, "stage": "B1", "tip": "a" * 40,
            "by": "lead"}


def fold(*events: dict) -> queue_file.Queue:
    return queue_file.fold("proj-a", list(events), levels=levels.configured())


def names(members) -> list[str]:
    return [one.name for one in members]


# -- the order ---------------------------------------------------------------------------

def test_waiting_goes_by_level_then_rank_then_join_line(fenced):
    found = fold(join("p/low", "low"), join("p/normal"), join("p/prio", "priority"),
                 join("p/prio-ranked", "priority", rank=2), join("p/crit", "critical"),
                 join("p/parked", "parked"), join("p/normal-level", "normal"))
    assert names(found.waiting()) == ["p/crit", "p/prio-ranked", "p/prio", "p/normal",
                                      "p/normal-level", "p/low", "p/parked"]


def test_old_urgent_stands_after_the_alone_levels_and_before_the_batched_ones(fenced):
    found = fold(join("p/prio", "priority"), join("p/old", urgent=True),
                 join("p/crit", "critical"), join("p/old-2", urgent=True))
    assert names(found.waiting()) == ["p/crit", "p/old", "p/old-2", "p/prio"]


def test_with_no_level_the_order_is_urgent_first_in_join_order_and_reads_no_config(
        monkeypatch):
    monkeypatch.setattr(levels, "configured", lambda *_a: pytest.fail("config read"))
    found = queue_file.fold("proj-a", [join("p/one"), join("p/two", urgent=True),
                                       join("p/three"), urgent_event("p/three")])
    assert names(found.waiting()) == ["p/two", "p/three", "p/one"]


def test_a_level_event_moves_a_waiting_member_and_a_later_join_takes_its_own(fenced):
    found = fold(join("p/one"), join("p/two"), level_event("p/two", "priority"))
    assert names(found.waiting()) == ["p/two", "p/one"]
    assert found.member("p/two", "B1").level == "priority"
    found = fold(join("p/one"), join("p/two"), level_event("p/two", "priority"),
                 join("p/two"))
    assert names(found.waiting()) == ["p/one", "p/two"]
    assert found.member("p/two", "B1").level is None


@pytest.mark.parametrize("level", ["normal", "low", "parked"])
def test_a_member_with_a_level_is_read_by_its_level_whatever_urgent_mark_it_carries(
        fenced, level):
    found = fold(join("p/plain"), join("p/marked", level, urgent=True),
                 join("p/later", level), urgent_event("p/later"))
    marked, later = found.member("p/marked", "B1"), found.member("p/later", "B1")
    assert not marked.old_urgent and not later.old_urgent
    taken = ["p/plain"] if level == "parked" else ["p/plain", "p/marked", "p/later"]
    assert names(batching.take(found)) == taken
    assert not any("urgent" in line
                   for line in queue_view.lines(found, lander_runs=True, now_s=0))


def test_a_level_that_keeps_the_urgent_place_stands_in_the_old_urgent_band(fenced):
    found = fold(join("p/prio", "priority"), join("p/old", urgent=True),
                 join("p/kept", "priority", keeps_urgent_place=True))
    assert names(found.waiting()) == ["p/old", "p/kept", "p/prio"]
    assert names(batching.take(found)) == ["p/old", "p/kept"]
    found = fold(join("p/kept", "priority", keeps_urgent_place=True), PAUSED)
    assert names(batching.take(found)) == ["p/kept"]


def test_a_level_no_longer_configured_stands_at_the_edge_of_its_recorded_side(fenced):
    found = fold(join("p/normal"), join("p/gone", "priority"), join("p/prio", "priority"))
    found.member("p/gone", "B1").level = "hotfix"
    assert names(found.waiting()) == ["p/prio", "p/gone", "p/normal"]


# -- the take ----------------------------------------------------------------------------

def test_a_member_that_runs_alone_is_taken_by_itself_and_only_while_no_batch_runs(fenced):
    found = fold(join("p/old", urgent=True), join("p/prio", "priority"),
                 join("p/crit", "critical"), join("p/crit-2", "critical"))
    assert names(batching.take(found)) == ["p/crit"]
    running = fold(join("p/crit", "critical"), join("p/other"), _built(9))
    assert batching.take(running) == []


def test_two_members_that_run_alone_go_by_rank_then_join_line(fenced):
    found = fold(join("p/one", "critical"), join("p/two", "critical", rank=3),
                 join("p/three", "critical", rank=3))
    assert names(batching.take(found)) == ["p/two"]


def test_take_batched_never_gives_a_member_that_runs_alone_or_never(fenced):
    found = fold(join("p/crit", "critical"), join("p/low", "low"), join("p/parked", "parked"),
                 join("p/normal"), join("p/prio", "priority"))
    assert names(batching.take_batched(found)) == ["p/prio", "p/normal", "p/low"]
    old = fold(join("p/crit", "critical"), join("p/old", urgent=True), join("p/normal"))
    assert names(batching.take_batched(old)) == ["p/old"]


def test_a_member_at_the_level_that_never_runs_is_never_taken(fenced):
    found = fold(join("p/parked", "parked"))
    assert batching.take(found) == [] and batching.take_batched(found) == []
    assert found.live() == [] and names(found.queued()) == ["p/parked"]


@pytest.mark.parametrize(("joins", "taken"), [
    ([join("p/normal"), join("p/prio", "priority")], []),
    ([join("p/normal"), join("p/old", urgent=True)], ["p/old"]),
    ([join("p/normal"), join("p/crit", "critical")], ["p/crit"]),
    ([join("p/normal"), join("p/crit", "critical", lands_while_paused=False),
      join("p/old", urgent=True)], ["p/old"]),
    ([join("p/normal"), join("p/prio", "priority", lands_while_paused=True)], ["p/prio"]),
], ids=["batched", "old urgent", "alone lands", "alone kept", "batched lands"])
def test_while_paused_only_old_urgent_and_levels_that_land_while_paused_are_taken(
        fenced, joins, taken):
    assert names(batching.take(fold(*joins, PAUSED))) == taken


# -- source groups -----------------------------------------------------------------------

def group(*members: str, why: str = "a member left") -> list[dict]:
    """A batch of `members` built and ended naming them as one group."""
    tips = [{write.ROUND: one, "stage": "B1", "tip": "a" * 40} for one in members]
    return [{"event": queue_file.BATCH, "state": queue_file.BUILT, "id": "g-1", "n": 1,
             "main": "m" * 40, "branch": "queue-g-1", "candidate": "c" * 40,
             "members": tips},
            {"event": queue_file.BATCH, "state": queue_file.ENDED, "id": "g-1", "why": why,
             "regroups": [[[one, "B1", "a" * 40] for one in members]]}]


def groups_built(fake, events: list[dict], *, running: bool = False) -> list[tuple]:
    """What one pass's `batches` asks `build` for on the queue `events` fold to, with a
    batch running first when `running`: each build's members, whether alone and whether
    from a source group, and "stack" where it asks `stack`."""
    lander = pass_obj(fake)
    asked: list[tuple] = []
    lander.build = lambda _q, members, **fields: asked.append(
        (names(members), fields.get("alone", False), fields.get("source") is not None))
    lander.advance = lambda *_a: None
    lander.cascade = lambda *_a: False
    lander.build_beside = lambda *_a: False
    lander.stack_beside = lambda *_a: False
    lander.stack = lambda *_a: asked.append("stack")
    built = [_built(7, target="main")] if running else []
    lander.short = False
    original = queue_file.read
    try:
        queue_file.read = lambda *_a, **_k: queue_file.fold("proj-a", events + built)
        lander.batches(queue_file.fold("proj-a", events + built))
    finally:
        queue_file.read = original
    return asked


def test_a_group_leaves_out_members_that_run_alone_or_never_and_they_wait(
        repo, fake, configure):
    events = [*group("p/crit", "p/normal", "p/parked"), join("p/crit", "critical"),
              join("p/normal"), join("p/parked", "parked")]
    assert groups_built(fake, events) == [(["p/crit"], True, False)]
    assert groups_built(fake, events, running=True) == [(["p/normal"], False, True)]


def test_a_group_of_one_member_that_runs_alone_is_built_alone_only_with_none_running(
        repo, fake, configure):
    events = [*group("p/crit"), join("p/crit", "critical")]
    assert groups_built(fake, events) == [(["p/crit"], True, True)]
    assert groups_built(fake, events, running=True) == []


def test_the_first_waiting_member_goes_before_a_group_of_lower_levels(
        repo, fake, configure):
    events = [*group("p/a", "p/b"), join("p/a"), join("p/b"), join("p/prio", "priority")]
    assert groups_built(fake, events) == [(["p/prio"], False, False)]
    same = [*group("p/a", "p/b"), join("p/a"), join("p/b", "priority"),
            join("p/prio", "priority")]
    assert groups_built(fake, same) == [(["p/a", "p/b"], False, True)]


def test_with_no_level_every_group_goes_first_as_before(repo, fake, configure):
    events = [*group("p/a", "p/b"), join("p/a"), join("p/b"), join("p/old", urgent=True)]
    assert groups_built(fake, events) == [(["p/a", "p/b"], False, True)]


def regrouped(found: queue_file.Queue) -> list[list[str]]:
    return [names(members) for _source, members in found.regrouped()]


@pytest.mark.parametrize("events", [
    [*group("p/c1", "p/c2"), join("p/c1", "critical"), join("p/c2", "critical", rank=1)],
    [*group("p/parked", "p/c2"), join("p/parked", "parked"), join("p/c2", "critical")],
    [*group("p/c2", "p/a"), join("p/c2"), join("p/a"), level_event("p/c2", "critical"),
     level_event("p/a", "parked")],
], ids=["two alone", "alone and parked", "levels changed while waiting"])
def test_a_group_with_no_member_it_could_build_is_dropped_and_its_alone_one_taken(
        repo, fake, configure, events):
    found = queue_file.fold("proj-a", events)
    assert regrouped(found) == []
    assert names(batching.take(found)) == ["p/c2"]
    assert groups_built(fake, events) == [(["p/c2"], True, False)]


@pytest.mark.parametrize("events", [
    [*group("p/parked"), join("p/parked", "parked")],
    [*group("p/crit", "p/parked"), join("p/crit", "critical"), join("p/parked", "parked")],
], ids=["one parked", "alone and parked"])
def test_a_group_with_no_member_it_could_build_keeps_back_no_stack(
        repo, fake, configure, events):
    assert regrouped(queue_file.fold("proj-a", events)) == []
    assert groups_built(fake, events, running=True) == ["stack"]


def test_a_group_keeps_only_the_members_it_could_build_and_one_alone_member_by_itself(
        fenced):
    mixed = fold(*group("p/crit", "p/a", "p/parked", "p/old"), join("p/crit", "critical"),
                 join("p/a"), join("p/parked", "parked"), join("p/old", urgent=True))
    assert regrouped(mixed) == [["p/a", "p/old"]]
    assert names(batching.take(mixed)) == ["p/crit"]
    lone = fold(*group("p/crit", "p/gone"), join("p/crit", "critical"))
    assert regrouped(lone) == [["p/crit"]]
    assert batching.take(lone) == []


def test_old_urgent_members_land_while_paused_whatever_alone_member_waits(
        repo, fake, configure):
    events = [*group("p/u1", "p/u2"), join("p/u1", urgent=True), join("p/u2", urgent=True),
              join("p/crit", "critical", lands_while_paused=False), PAUSED]
    assert groups_built(fake, events) == [(["p/u1", "p/u2"], False, True)]
    beside = [*group("p/u1"), join("p/u1", urgent=True), join("p/prio", "priority"), PAUSED]
    assert groups_built(fake, beside) == [(["p/u1"], False, True)]


def test_a_member_that_runs_alone_holds_back_no_group_while_a_batch_runs(
        repo, fake, configure):
    events = [*group("p/a", "p/b"), join("p/a"), join("p/b"), join("p/crit", "critical")]
    assert groups_built(fake, events) == [(["p/crit"], True, False)]
    assert groups_built(fake, events, running=True) == [(["p/a", "p/b"], False, True)]


@pytest.mark.parametrize(("outside", "group_goes"), [
    ([join("p/old", urgent=True), join("p/low", "low")], True),
    ([join("p/normal", "normal"), join("p/low", "low")], True),
    ([join("p/prio", "priority")], False),
], ids=["old urgent and a level", "the plain level", "a higher level"])
def test_the_first_waiting_rule_counts_an_old_urgent_member_at_the_plain_level(
        repo, fake, configure, outside, group_goes):
    events = [*group("p/a", "p/b"), join("p/a"), join("p/b"), *outside]
    assert ((["p/a", "p/b"], False, True) in groups_built(fake, events)) is group_goes
    urgent = [*group("p/u"), join("p/u", urgent=True), *outside]
    assert ((["p/u"], False, True) in groups_built(fake, urgent)) is group_goes


# -- a member that turns alone during a pass ---------------------------------------------

def beside_events(*joins: dict) -> list[dict]:
    return [*HUNT, _built(4, beside=True, target="main"),
            {"event": queue_file.RUN, "batch": "b-4", "kind": batching.PUSHED}, *joins]


#: A member held aside, set aside by a presence hold after its batch ended.
HELD = [join("p/crit", "critical"),
        {"event": queue_file.BATCH, "state": queue_file.BUILT, "id": "h-1", "n": 1,
         "main": "m" * 40, "branch": "queue-h-1", "candidate": "c" * 40,
         "members": [{write.ROUND: "p/crit", "stage": "B1", "tip": "a" * 40}]},
        {"event": queue_file.BATCH, "state": queue_file.ENDED, "id": "h-1",
         "why": batching.HELD_WHY},
        {"event": queue_file.HOLD, write.ROUND: "p/crit", "stage": "B1", "tip": "a" * 40,
         "batch": "h-1", "reason": "comparison did not prove the failure new"}]
RELEASE = {"event": queue_file.RELEASED, write.ROUND: "p/crit", "stage": "B1",
           "tip": "a" * 40, "batch": "h-1", "role": "released",
           "group_id": "h-1:released:1"}
#: How a member at the level that runs alone comes to wait after the pass started: the
#: events the pass's start saw, and those appended before `batches` reads the queue.
TURNS = {
    "released by holds": (HELD, [RELEASE]),
    "joined": ([], [join("p/crit", "critical")]),
    "raised": ([join("p/crit")], [level_event("p/crit", "critical")]),
}
#: Where a batch runs: a pushed batch a stack may stand on, a hunt a batch may run
#: beside, and a beside batch a stack beside the hunt may stand on.
RUNNING = {
    "stack": [_built(5, target="main"),
              {"event": queue_file.RUN, "batch": "b-5", "kind": batching.PUSHED}],
    "build_beside": HUNT,
    "stack_beside": beside_events(),
}


@pytest.mark.parametrize("turn", list(TURNS))
@pytest.mark.parametrize("where", list(RUNNING))
def test_a_member_that_turns_alone_during_a_pass_is_taken_by_nothing_while_one_runs(
        repo, fake, configure, monkeypatch, turn, where):
    configure_cap(configure, 2)
    before, after = TURNS[turn]
    start = [*RUNNING[where], *before, join("p/prio", "priority")]
    now = [*start, *after]
    lander = pass_obj(fake)
    asked: list[list[str]] = []
    lander.build = lambda _q, members, **_fields: asked.append(names(members))
    lander.advance = lambda *_a: None
    lander.cascade = lambda *_a: False
    monkeypatch.setattr(queue_file, "read",
                        lambda *_a, **_k: queue_file.fold("proj-a", now))
    lander.batches(queue_file.fold("proj-a", start))
    assert not any("p/crit" in one for one in asked)
    assert queue_file.fold("proj-a", now).member("p/crit", "B1").band \
        == queue_file.ALONE_BAND
    # A released member waits as its own group, which keeps back a stack until built.
    stays = turn == "released by holds" and where == "stack"
    assert asked == ([] if stays else [["p/prio"]])


# -- stacking ----------------------------------------------------------------------------

def stacks_asked(fake, events: list[dict], *, how: str = "stack_beside") -> list[list[str]]:
    lander = pass_obj(fake)
    asked: list[list[str]] = []
    lander.build = lambda _queue, members, **_fields: asked.append(names(members))
    found = queue_file.fold("proj-a", events)
    if how == "stack":
        lander.stack(found, found.running_batches())
    else:
        getattr(lander, how)(found)
    return asked


def test_stack_beside_takes_old_urgent_and_batched_levels_before_the_plain_one(
        repo, fake, configure):
    configure_cap(configure, 2)
    events = beside_events(join("p/plain"), join("p/old", urgent=True),
                           join("p/prio", "priority"), join("p/low", "low"),
                           join("p/crit", "critical"))
    assert stacks_asked(fake, events) == [["p/old", "p/prio"]]


def test_no_stack_build_beside_or_stack_beside_takes_a_member_that_runs_alone(
        repo, fake, configure):
    configure_cap(configure, 2)
    assert stacks_asked(fake, beside_events(join("p/crit", "critical"))) == []
    hunt = [*HUNT, join("p/crit", "critical")]
    assert stacks_asked(fake, hunt, how="build_beside") == []
    pushed = [_built(5, target="main"),
              {"event": queue_file.RUN, "batch": "b-5", "kind": batching.PUSHED},
              join("p/crit", "critical"), join("p/normal")]
    assert stacks_asked(fake, pushed, how="stack") == [["p/normal"]]


# -- a real pass -------------------------------------------------------------------------

def test_priority_merges_first_and_low_is_the_one_ejected_for_a_conflict(
        repo, ready, fake, lander_pass, tmp_path, fenced):
    ready(file="same.txt", text="the first\n")
    ready(OTHER, branch="other", file="same.txt", text="the second\n")
    queue_file.append("proj-a", level_event(ROUND, "low"))
    lander_pass()
    assert events(tmp_path, ROUND, "queue.ejected")[-1]["blocker"] == f"{OTHER} B1"
    assert [one[:2] for one in queue().running().members] == [(OTHER, "B1")]


def test_a_member_that_runs_alone_is_built_alone_and_recorded_so(
        repo, ready, fake, lander_pass, fenced):
    ready()
    ready(OTHER, branch="other", file="other.txt")
    queue_file.append("proj-a", level_event(OTHER, "critical"))
    lander_pass()
    running = queue().running()
    assert [one[:2] for one in running.members] == [(OTHER, "B1")] and running.alone


# -- what keeps a lander -----------------------------------------------------------------

def test_a_lander_with_only_parked_members_is_settled_and_the_doctor_names_none(
        fenced, monkeypatch):
    queue_file.append("proj-a", join("p/parked", "parked"))
    found = queue_file.read("proj-a")
    assert lander.settled("proj-a", found)
    monkeypatch.setattr(lander, "queue_repos", lambda *_a: ["proj-a"])
    monkeypatch.setattr(lander, "seen_running", lambda *_a: False)
    (row,) = doctor._queues()
    assert (row.state, row.detail) == ("ok", "0 member(s) wait")


def test_the_queue_view_of_a_queue_with_no_levels_is_as_before(fenced):
    found = queue_file.fold("proj-a", [join("p/one"), join("p/two", urgent=True)])
    assert queue_view.lines(found, lander_runs=True, now_s=0)[2:] == [
        "  1. p/two B1 at aaaaaaaaaaaa, urgent (by None)",
        "  2. p/one B1 at aaaaaaaaaaaa"]
