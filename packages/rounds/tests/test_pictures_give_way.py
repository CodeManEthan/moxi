"""A picture run in the machine's check line: where its ticket stands by its build's
level, whom it gives way to while it runs, the stop that ends its command, the place
given back only once nothing of it lives, the halves a run that gave way keeps, and
what an older rounds in the same line does with its ticket. Every lock is in the test's
own state folder."""

from __future__ import annotations

import functools
import json
import socket
import sys
import textwrap
from contextlib import contextmanager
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
#
# What it gives way to is decided by the line's own admission (`_admit`): the first
# check is kept from a place with the picture run's place held, and given one with it
# free.

TWO = check_line.Limits(at_once=2, need_mib=0)
ONE = check_line.Limits(at_once=1, need_mib=0)


@contextmanager
def holding(record: dict | None = None, *, limits: check_line.Limits = ONE,
            memory_mib: int | None = None):
    """A picture run of `record` (`pictures()` when None) holding a place of the line."""
    with check_line.slot(lock(), record or pictures(), wait=False, at_once=limits.at_once,
                         memory_mib=memory_mib) as taken:
        yield taken


def gives(taken, record: dict | None = None, *, limits: check_line.Limits = ONE,
          **more):
    return check_line.gives_way_to(lock(), record or pictures(), limits, k=taken.k,
                                   available=lambda: 1 << 20, **more)


def test_it_gives_way_to_the_first_check_of_its_level_when_every_place_is_held(fenced):
    with holding() as taken:
        path = check("proj-a/plain", memory_mib=100)

        found = gives(taken)

    assert found is not None and found.path == path


def test_it_gives_way_to_a_check_that_declares_no_memory_behind_it_alone(fenced):
    """Two places, the picture run in one: a check that declares no memory waits on
    `own`, and would take the first place were the picture run gone."""
    with holding(limits=TWO) as taken:
        path = check("proj-a/plain")

        found = gives(taken, limits=TWO)

    assert found is not None and found.path == path


def test_a_check_that_would_start_beside_it_is_given_nothing(fenced):
    with holding(limits=TWO, memory_mib=100) as taken:
        check("proj-a/plain", memory_mib=100)

        assert gives(taken, limits=TWO) is None


def test_a_check_its_place_would_not_start_is_given_nothing(fenced):
    """With the picture run's place free, the check still waits for the free memory any
    start needs: the run keeps it from nothing."""
    floor = check_line.Limits(at_once=1, need_mib=0, start_free_mib=1 << 30)
    with holding(limits=floor) as taken:
        check("proj-a/plain", memory_mib=100)

        assert gives(taken, limits=floor) is None


def test_an_older_rounds_picture_ticket_is_no_check(fenced):
    """A ticket of the step `render` with no `pictures`, as an older rounds' picture run
    writes it, waiting with a reason: it is given nothing."""
    with holding() as taken:
        check_line.take(lock(), {**fields("proj-a/old-pics", step="render"),
                                 check_line.WAITING_ON: "held"})

        assert gives(taken) is None


def test_it_gives_way_to_a_more_urgent_check(fenced):
    with holding() as taken:
        path = check("proj-a/urgent", level=-1)

        assert gives(taken).path == path


def test_an_ordinary_check_takes_no_room_back_from_an_urgent_builds_pictures(fenced):
    record = pictures(level=-1)
    with holding(record) as taken:
        check("proj-a/plain")

        assert gives(taken, record) is None


def test_after_giving_way_twice_it_keeps_its_place_to_the_end(fenced):
    with holding() as taken:
        check("proj-a/plain")

        assert gives(taken, pictures(gave=1)) is not None
        assert gives(taken, pictures(gave=check_line.GIVE_WAY_MAX)) is None


def test_two_checks_that_come_at_once_are_given_way_once_to_the_first(fenced):
    with holding() as taken:
        first = check("proj-a/one")
        check("proj-a/two", rank=0)

        assert gives(taken).path == first


def test_landers_other_picture_runs_dead_and_stale_tickets_are_given_nothing(fenced):
    with holding() as taken:
        check_line.take(lock(), {**fields("queue/proj-a"), "first": True})
        check_line.take(lock(), pictures("proj-a/other-pics"))
        check_line.take(lock(), {**fields("proj-a/gone"), "pid": 2 ** 22 + 7})
        assert gives(taken) is None

        path = check("proj-a/plain")
        assert gives(taken).path == path
        later = check_line.ticket_at(path).touched_s + check_line.TICKET_STALE_S + 1
        assert gives(taken, now_s=later) is None


def test_an_older_picture_run_gives_no_way(fenced):
    # An older picture run's record names no build level: it never gives way.
    record = fields("proj-a/old-pics", step="render")
    with holding(record) as taken:
        check("proj-a/plain")
        assert gives(taken, record) is None


# -- the stop and the place given back ----------------------------------------------------

#: A command that writes its pid to `argv[1]` and runs until it is ended.
RUNS_ON = """
import os, pathlib, sys, time
pathlib.Path(sys.argv[1]).write_text(str(os.getpid()))
time.sleep(600)
"""


def asks(record: dict, taken):
    return functools.partial(check_line.gives_way_to, lock(), record, ONE, k=taken.k,
                             available=lambda: 1 << 20)


def test_giving_way_ends_the_command_and_lets_the_place_go_once_nothing_of_it_lives(
        fenced, tmp_path):
    pid_file = tmp_path / "pid"
    record = pictures()
    with check_line.slot(lock(), record, wait=False) as taken:
        waiting = check("proj-a/plain")
        with pytest.raises(checking.GaveWay) as gave:
            checking.run_held(taken, [PY, "-c", RUNS_ON, str(pid_file)], cwd=tmp_path,
                              output=tmp_path / "out.log", timeout_s=120,
                              give_way=asks(record, taken))
        holder = check_line.read_holder(taken.path)
        # The place is still held as the run gives way, and nothing of the run lives.
        assert holder is not None and holder["run_tag"] == taken.tag
        assert not check_line.run_alive(holder)
    assert gave.value.ticket.path == waiting
    assert check_line.read_holder(taken.path) is None


#: A command that ignores the first stop, and starts a child that leaves its group and
#: ignores it too.
STUBBORN = """
import os, pathlib, signal, subprocess, sys, time
signal.signal(signal.SIGINT, signal.SIG_IGN)
if len(sys.argv) > 2:
    kw = {"start_new_session": True} if os.name != "nt" else {}
    subprocess.Popen([sys.executable, sys.argv[0], sys.argv[1]], **kw)
pathlib.Path(sys.argv[1] + ("-leader" if len(sys.argv) > 2 else "-child")).write_text(
    str(os.getpid()))
time.sleep(600)
"""


def test_a_command_and_a_child_that_ignore_the_first_stop_are_ended_before_the_place_goes(
        fenced, tmp_path, monkeypatch):
    monkeypatch.setattr(checking, "GRACE_S", 1.0)
    stubborn = tmp_path / "stubborn.py"
    stubborn.write_text(STUBBORN)
    mark = str(tmp_path / "pid")
    record = pictures()
    with check_line.slot(lock(), record, wait=False) as taken:
        check("proj-a/plain")
        ask = asks(record, taken)

        def give_way():
            # Asked only once both are running.
            if not (Path(mark + "-leader").exists() and Path(mark + "-child").exists()):
                return None
            return ask()

        with pytest.raises(checking.GaveWay):
            checking.run_held(taken, [PY, str(stubborn), mark, "leader"], cwd=tmp_path,
                              output=tmp_path / "out.log", timeout_s=120,
                              give_way=give_way)
        leader = int(Path(mark + "-leader").read_text())
        child = int(Path(mark + "-child").read_text())
        assert check_line.read_holder(taken.path) is not None
        assert proc.identity(leader) is None or not proc.alive(proc.identity(leader))
        assert proc.identity(child) is None or not proc.alive(proc.identity(child))


def test_a_command_that_ends_by_itself_ends_as_it_ended(fenced, tmp_path):
    with check_line.slot(lock(), pictures(), wait=False) as taken:
        code, _ = checking.run_held(taken, [PY, "-c", "raise SystemExit(9)"], cwd=tmp_path,
                                    output=tmp_path / "out.log", timeout_s=120,
                                    give_way=lambda: None)
    assert code == 9


def test_a_run_that_ends_in_the_instant_the_check_comes_keeps_its_end(fenced, tmp_path,
                                                                      monkeypatch):
    """The run is held where it decides, by an event, while its command ends by itself:
    the command's own end is the result, no stop is sent and nothing gives way."""
    server = socket.create_server(("127.0.0.1", 0))
    port = server.getsockname()[1]
    waits = tmp_path / "waits.py"
    waits.write_text(textwrap.dedent(f"""
        import socket, sys
        with socket.create_connection(("127.0.0.1", {port})) as conn:
            conn.recv(1)
        sys.exit(4)
    """))
    accepted: list = []
    decided: list = []

    def deciding(_stop, first):
        accepted[0].sendall(b"x")
        first.wait()
        decided.append(first.returncode)

    monkeypatch.setattr(proc.Stop, "_deciding", deciding)

    def give_way():
        if not accepted:
            accepted.append(server.accept()[0])
        return "a ticket"

    with check_line.slot(lock(), pictures(), wait=False) as taken:
        code, _ = checking.run_held(taken, [PY, str(waits)], cwd=tmp_path,
                                    output=tmp_path / "out.log", timeout_s=120,
                                    give_way=give_way)
    accepted[0].close()
    server.close()
    assert decided == [4]
    assert code == 4


def test_the_watch_sends_no_signal_and_gives_nothing_when_the_run_was_not_stopped():
    class Stop:
        stopped = False
        asked = 0

        def ask(self):
            self.asked += 1

    stop = Stop()
    watch = checking._GiveWay(lambda: "a ticket", stop, lambda _first: None)
    watch.started(proc.ProcId(2 ** 22 + 7, 1.0))
    watch.begin()
    wait_for(lambda: stop.asked == 1)
    assert watch.end() is None
    stop.stopped = True
    assert watch.end() == "a ticket"
    assert stop.asked == 1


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


class _Left:
    """A stop whose `left` gives the readings in `left`, one a call."""

    def __init__(self, left):
        self.readings = list(left)

    def left(self):
        return self.readings.pop(0)


def test_what_still_runs_past_the_bound_is_named_and_the_place_kept_until_it_ends(
        fenced, monkeypatch):
    clock = [0.0]
    stop = _Left([["python (4242)"]] * 3 + [[]])
    monkeypatch.setattr(checking, "_monotonic", lambda: clock[0])
    monkeypatch.setattr(checking, "_sleep",
                        lambda s: clock.__setitem__(0, clock[0] + checking.GIVE_WAY_END_S))
    said: list[str] = []
    with check_line.slot(lock(), pictures(), wait=False) as taken:
        checking._let_it_end(stop, said.append)
        assert check_line.read_holder(taken.path) is not None
    assert stop.readings == []
    assert said == [f"the picture run gave way, but python (4242) still runs "
                    f"{checking.GIVE_WAY_END_S:g} s after its end; its place is kept "
                    "until it ends"]


def test_a_run_that_raises_while_it_stops_keeps_its_place_until_nothing_lives(
        fenced, tmp_path, monkeypatch):
    readings = [["python (4242)"], ["the processes of its job, whose count can't be read"],
                []]
    monkeypatch.setattr(proc.Stop, "left", lambda _stop: readings.pop(0))
    monkeypatch.setattr(checking, "_sleep", lambda _s: None)

    def raises(*_args, **_options):
        raise RuntimeError("the run broke while it stopped")

    monkeypatch.setattr(checking, "_run_to_end", raises)
    with check_line.slot(lock(), pictures(), wait=False) as taken:
        with pytest.raises(RuntimeError):
            checking.run_held(taken, [PY, "-c", "pass"], cwd=tmp_path,
                              output=tmp_path / "out.log", timeout_s=120,
                              give_way=lambda: None)
        assert check_line.read_holder(taken.path) is not None
    assert readings == []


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


@pytest.mark.parametrize("stands", [[(0, 0), (-1, 2)], [(-1, 0), (1, 0)]],
                         ids=["raised", "lowered"])
def test_a_new_ticket_after_giving_way_carries_the_level_recorded_now(
        opened, work, gives_way, monkeypatch, stands):
    at, calls = gives_way
    at.append(1)
    read = list(stands)
    monkeypatch.setattr(checking, "build_stands",
                        lambda state, stage, settings: read.pop(0))

    shoot()

    assert read == []
    level, rank = stands[1]
    assert (calls[1]["pictures"], calls[1]["level_order"]) == (
        level, level + check_line.PICTURES_BEHIND)


def test_with_no_picture_run_a_check_takes_its_place_as_before(fenced, tmp_path,
                                                              monkeypatch):
    def no_stop():
        raise AssertionError("a run with no picture run makes no stop")

    monkeypatch.setattr(proc, "Stop", no_stop)
    with check_line.slot(lock(), fields("proj-a/plain"), wait=False) as taken:
        code, _ = checking.run_held(taken, [PY, "-c", "print('ok')"], cwd=tmp_path,
                                    output=tmp_path / "out.log", timeout_s=120)
        assert not check_line.is_pictures(check_line.read_holder(taken.path))
    assert code == 0

