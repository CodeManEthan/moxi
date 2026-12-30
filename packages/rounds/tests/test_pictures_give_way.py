"""A picture run in the machine's check line: where its ticket stands by its build's
level, whom it gives way to while it runs, the stop that ends its command, the place
given back only once nothing of it lives, the halves a run that gave way keeps, and
what an older rounds in the same line does with its ticket. Every lock is in the test's
own state folder."""

from __future__ import annotations

import functools
import json
import sys
from pathlib import Path

import pytest
from moxi import proc
from moxi_dev.testing import wait_for
from test_render_step import (ROUND, command, opened, ran, repo, shoot,  # noqa: F401
                              stand_in, work)

from moxi_rounds import check_line, checking, render_step

PY = sys.executable


def lock() -> Path:
    path = checking.lock_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def fields(name: str = "proj-a/mine", *, step: str = "check", **more) -> dict:
    return {**check_line.me(), "round": name, "stage": "B1", "step": step,
            "repo": "proj-a", **more}


def check(name: str, *, level: float = 0, rank: int = 0, waiting: str | None = None,
          **more) -> Path:
    """A live check's ticket of this process at `level` and `rank`, waiting on
    `waiting` when given."""
    return check_line.take(lock(), fields(
        name, **check_line.ticket_level(level, rank),
        **({} if waiting is None else {check_line.WAITING_ON: waiting}), **more))


def pictures(name: str = "proj-a/pics", *, level: float = 0, rank: int = 0,
             gave: int = 0) -> dict:
    return fields(name, step="render", **check_line.pictures_level(level, rank, gave))


def names(tickets) -> list[str]:
    return [one.fields["round"] for one in sorted(tickets, key=check_line.order)]


def old_order(ticket: check_line.Ticket) -> tuple:
    """`order` as an older rounds reads a ticket: by `first`, `level_order`, `rank`,
    `priority` and its numbers alone; it knows nothing of `pictures`."""
    level = ticket.fields.get("level_order", 0)
    rank = ticket.fields.get("rank", 0)
    return (0 if ticket.fields.get("first") else 1, level, -rank,
            -int(ticket.fields.get("priority", 0)), ticket.fields.get("line_n", ticket.n),
            ticket.n)


# -- where a picture run's ticket stands --------------------------------------------------

def test_a_picture_ticket_stands_behind_every_check_of_its_level_and_ahead_of_the_next(
        fenced):
    check_line.take(lock(), pictures("proj-a/pics-plain"))
    check_line.take(lock(), pictures("proj-a/pics-urgent", level=-1))
    check("proj-a/plain")
    check("proj-a/plain-ranked", rank=3)
    check("proj-a/later", level=1)
    check("proj-a/urgent", level=-1)

    assert names(check_line.tickets(lock())) == [
        "proj-a/urgent", "proj-a/pics-urgent", "proj-a/plain-ranked", "proj-a/plain",
        "proj-a/pics-plain", "proj-a/later"]


def test_the_checks_stand_in_the_same_order_with_and_without_a_picture_ticket(fenced):
    for name, level, rank in (("proj-a/one", 0, 0), ("proj-a/two", -1, 0),
                              ("proj-a/three", 0, 2), ("proj-a/four", 1, 0)):
        check(name, level=level, rank=rank)
    before = names(check_line.tickets(lock()))
    check_line.take(lock(), pictures(level=0))

    every = check_line.tickets(lock())
    assert [one for one in names(every) if one != "proj-a/pics"] == before
    assert names(every)[0] == before[0]


def test_an_older_rounds_orders_the_line_with_a_picture_ticket_as_this_one_does(fenced):
    check_line.take(lock(), pictures(level=0))
    check("proj-a/plain")
    check("proj-a/urgent", level=-1)
    check("proj-a/later", level=1)
    every = check_line.tickets(lock())

    assert sorted(every, key=old_order) == sorted(every, key=check_line.order)


def test_a_picture_ticket_carries_its_builds_level_and_how_often_it_gave_way():
    assert check_line.pictures_level(-1, 2, 1) == {
        "level_order": -1 + check_line.PICTURES_BEHIND, "rank": 2, "pictures": -1,
        "gave_way": 1}
    assert check_line.is_pictures(check_line.pictures_level(0, 0))
    assert not check_line.is_pictures({"step": "render"})
    assert check_line.gave_way({"gave_way": True}) == 0


# -- whom it gives way to -----------------------------------------------------------------

@pytest.mark.parametrize("waiting", check_line.GIVES_WAY_FOR)
def test_it_gives_way_to_the_first_check_of_its_level_waiting_for_its_room(fenced, waiting):
    path = check("proj-a/plain", waiting=waiting)

    found = check_line.gives_way_to(lock(), pictures())

    assert found is not None and found.path == path


@pytest.mark.parametrize("waiting", [None, "order", "pressure", "disk", "load", "spacing",
                                     "window", "checks"])
def test_a_check_that_waits_for_nothing_it_holds_is_given_nothing(fenced, waiting):
    check("proj-a/plain", waiting=waiting)

    assert check_line.gives_way_to(lock(), pictures()) is None


def test_it_gives_way_to_a_more_urgent_check(fenced):
    path = check("proj-a/urgent", level=-1, waiting="held")

    assert check_line.gives_way_to(lock(), pictures(level=0)).path == path


def test_an_ordinary_check_takes_no_room_back_from_an_urgent_builds_pictures(fenced):
    check("proj-a/plain", waiting="held")

    assert check_line.gives_way_to(lock(), pictures(level=-1)) is None


def test_after_giving_way_twice_it_keeps_its_place_to_the_end(fenced):
    check("proj-a/plain", waiting="held")

    assert check_line.gives_way_to(lock(), pictures(gave=1)) is not None
    assert check_line.gives_way_to(lock(), pictures(gave=check_line.GIVE_WAY_MAX)) is None


def test_two_checks_that_come_at_once_are_given_way_once_to_the_first(fenced):
    first = check("proj-a/one", waiting="held")
    check("proj-a/two", waiting="memory", rank=0)

    assert check_line.gives_way_to(lock(), pictures()).path == first


def test_landers_other_picture_runs_dead_and_stale_tickets_are_given_nothing(fenced,
                                                                             monkeypatch):
    check_line.take(lock(), {**fields("queue/proj-a"), "first": True,
                             check_line.WAITING_ON: "held"})
    check_line.take(lock(), {**pictures("proj-a/other-pics"), check_line.WAITING_ON: "held"})
    check_line.take(lock(), {**fields("proj-a/gone"), "pid": 2 ** 22 + 7,
                             check_line.WAITING_ON: "held"})
    assert check_line.gives_way_to(lock(), pictures()) is None

    path = check("proj-a/plain", waiting="held")
    assert check_line.gives_way_to(lock(), pictures()).path == path
    later = check_line.ticket_at(path).touched_s + check_line.TICKET_STALE_S + 1
    assert check_line.gives_way_to(lock(), pictures(), now_s=later) is None


def test_an_older_rounds_ticket_is_waited_for_and_an_older_picture_run_gives_no_way(
        fenced):
    # A check of an older rounds that writes no reason: the picture run runs on, and the
    # check waits for its place as it always did.
    check_line.take(lock(), fields("proj-a/old-check"))
    assert check_line.gives_way_to(lock(), pictures()) is None
    # An older picture run's record names no build level: it never gives way.
    check("proj-a/plain", waiting="held")
    assert check_line.gives_way_to(lock(), fields("proj-a/old-pics", step="render")) is None


# -- the stop and the place given back ----------------------------------------------------

#: A command that writes its pid to `argv[1]` and runs until it is ended.
RUNS_ON = """
import os, pathlib, sys, time
pathlib.Path(sys.argv[1]).write_text(str(os.getpid()))
time.sleep(600)
"""


def test_giving_way_ends_the_command_and_lets_the_place_go_once_nothing_of_it_lives(
        fenced, tmp_path):
    pid_file = tmp_path / "pid"
    record = pictures()
    with check_line.slot(lock(), record, wait=False) as taken:
        waiting = check("proj-a/plain", waiting="held")
        with pytest.raises(checking.GaveWay) as gave:
            checking.run_held(taken, [PY, "-c", RUNS_ON, str(pid_file)], cwd=tmp_path,
                              output=tmp_path / "out.log", timeout_s=120,
                              give_way=functools.partial(check_line.gives_way_to, lock(),
                                                         record))
        holder = check_line.read_holder(taken.path)
        # The place is still held as the run gives way, and nothing of the run lives.
        assert holder is not None and holder["run_tag"] == taken.tag
        assert check_line.run_left(holder) == []
        assert not check_line.run_alive(holder)
    assert gave.value.ticket.path == waiting
    assert check_line.read_holder(taken.path) is None


def test_a_command_that_ends_by_itself_ends_as_it_ended(fenced, tmp_path):
    with check_line.slot(lock(), pictures(), wait=False) as taken:
        code, _ = checking.run_held(taken, [PY, "-c", "raise SystemExit(9)"], cwd=tmp_path,
                                    output=tmp_path / "out.log", timeout_s=120,
                                    give_way=lambda: None)
    assert code == 9


def test_a_run_that_ends_in_the_instant_the_check_comes_is_not_stopped():
    asked = []
    watch = checking._GiveWay(lambda: asked.append(1) or "a ticket", lambda _first: None)
    watch.started(proc.ProcId(2 ** 22 + 7, 1.0))
    # The command returned before the watch decided: nothing is stopped or asked.
    assert watch.end() is None
    watch._watch()
    assert watch.stopped is None and asked == []


def test_a_stop_once_sent_counts_though_the_command_had_just_ended():
    watch = checking._GiveWay(lambda: "a ticket", lambda _first: None)
    watch.started(proc.ProcId(2 ** 22 + 7, 1.0))
    watch.begin()
    wait_for(lambda: watch.stopped is not None)
    assert watch.end() == "a ticket"


def test_a_check_that_comes_while_the_run_stops_is_asked_nothing_and_stands_ahead(
        fenced, tmp_path):
    asked: list = []

    def ask():
        asked.append(1)
        check("proj-a/two", waiting="held")
        return check_line.ticket_at(one)

    with check_line.slot(lock(), pictures(), wait=False) as taken:
        one = check("proj-a/one", waiting="held")
        with pytest.raises(checking.GaveWay):
            checking.run_held(taken, [PY, "-c", RUNS_ON, str(tmp_path / "pid")],
                              cwd=tmp_path, output=tmp_path / "out.log", timeout_s=120,
                              give_way=ask)
    assert asked == [1]
    check_line.take(lock(), pictures(gave=1))
    assert names(check_line.tickets(lock())) == ["proj-a/one", "proj-a/two", "proj-a/pics"]


def test_what_still_runs_past_the_bound_is_named_and_the_place_kept_until_it_ends(
        fenced, monkeypatch):
    clock = [0.0]
    left = [["python (4242)"]] * 3 + [[]]
    monkeypatch.setattr(checking, "_monotonic", lambda: clock[0])
    monkeypatch.setattr(checking, "_sleep",
                        lambda s: clock.__setitem__(0, clock[0] + checking.GIVE_WAY_END_S))
    monkeypatch.setattr(check_line, "run_left", lambda _record: left.pop(0))
    said: list[str] = []
    with check_line.slot(lock(), pictures(), wait=False) as taken:
        checking._let_it_end(taken, said.append)
        assert check_line.read_holder(taken.path) is not None
    assert left == []
    assert said == [f"the picture run gave way, but python (4242) still runs "
                    f"{checking.GIVE_WAY_END_S:g} s after its end; its place is kept "
                    "until it ends"]


def test_a_picture_run_whose_process_died_without_a_word_holds_no_place(fenced):
    path = check_line.slot_path(lock(), 1)
    check_line.write_holder(path, {**pictures(), "pid": 2 ** 22 + 7, "check_lock": 1,
                                   "run_tag": check_line.new_tag()})

    with check_line.slot(lock(), fields("proj-a/plain"), wait=False) as taken:
        assert taken.k == 1


# -- the render verb that gives way -------------------------------------------------------

@pytest.fixture
def gives_way(monkeypatch):
    """`checking.run_held` that gives way at the calls whose numbers the list holds,
    from 1, without running the half; each call's record (its `gave_way`, level and
    whether it was asked to give way) is kept in `calls`."""
    real = checking.run_held
    at: list[int] = []
    calls: list[dict] = []

    def run_held(taken, argv, **options):
        record = check_line.read_holder(taken.path)
        calls.append({"gave_way": record.get("gave_way"), "pictures": record.get("pictures"),
                      "level_order": record.get("level_order"),
                      "asks": options.get("give_way") is not None})
        if len(calls) in at:
            raise checking.GaveWay("a ticket")
        return real(taken, argv, **options)

    monkeypatch.setattr(checking, "run_held", run_held)
    return at, calls


def test_a_run_that_gave_way_in_its_tip_half_shoots_it_again_and_records_once(
        opened, work, gives_way):
    at, calls = gives_way
    at.append(1)
    said: list[str] = []

    rendered = shoot(say=said.append)

    assert rendered.has_set and rendered.merge_base is not None
    assert [one["gave_way"] for one in calls] == [0, 1, 1]
    assert all(one["pictures"] == 0 for one in calls)
    assert len(ran(opened)) == 1
    assert any("gave way to a check waiting for its room (1 of 2)" in one for one in said)


def test_a_finished_tip_half_is_kept_when_the_base_half_gives_way(opened, work, gives_way):
    at, calls = gives_way
    at.append(2)
    said: list[str] = []

    rendered = shoot(say=said.append)

    # Tip, base stopped, then the base alone on the next place.
    assert [one["gave_way"] for one in calls] == [0, 0, 1]
    assert rendered.has_set and rendered.compare is not None
    tip = work.rev()
    halves = [json.loads((one / render_step.HALF_FILE).read_text())
              for one in (rendered.shots_dir, rendered.shots_dir / "base")]
    assert [one["shot_at"] for one in halves] == ["tip", "base"]
    assert all(one["tip"] == tip for one in halves)
    assert any("tip half shot at" in one and "is kept" in one for one in said)
    assert len(ran(opened)) == 1


def test_after_giving_way_twice_the_run_is_asked_no_more(opened, work, gives_way):
    at, calls = gives_way
    at.extend([1, 2])

    rendered = shoot()

    assert rendered.has_set
    assert [(one["gave_way"], one["asks"]) for one in calls] == [
        (0, True), (1, True), (2, False), (2, False)]


def test_a_picture_ticket_carries_the_builds_level(opened, work, gives_way, monkeypatch):
    _, calls = gives_way
    monkeypatch.setattr(checking, "build_stands", lambda state, stage, settings: (-1, 2))

    shoot()

    assert calls[0]["pictures"] == -1
    assert calls[0]["level_order"] == -1 + check_line.PICTURES_BEHIND


def test_with_no_picture_run_a_check_takes_its_place_as_before(fenced, tmp_path):
    with check_line.slot(lock(), fields("proj-a/plain"), wait=False) as taken:
        code, _ = checking.run_held(taken, [PY, "-c", "print('ok')"], cwd=tmp_path,
                                    output=tmp_path / "out.log", timeout_s=120)
        assert not check_line.is_pictures(check_line.read_holder(taken.path))
    assert code == 0

