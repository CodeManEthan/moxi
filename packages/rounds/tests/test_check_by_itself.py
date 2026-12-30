"""A whole check Moxi started by itself (`check_line.SELF_STARTED`, the check a launcher's
queue job runs with `--if-due`): it takes no place here while another whole check of any
build holds one, says why, keeps its ticket and its turn, and goes on once that one ends;
while it waits it stands ahead of nobody, so a check asked for by hand, a pre-check part,
a held command, a picture set and a lander behave as without it. No check waits for
itself, and two that Moxi started never wait for each other. Every lock is in the test's
own state folder; the memory reading is injected."""

from __future__ import annotations

import threading

import pytest
from moxi import proc
from moxi_dev.testing import PROC_WAIT_S, wait_for
from test_check_slots import lock, never, plenty

from moxi_rounds import check_line, write

#: Memory for two checks, places by memory.
FIGURES = check_line.Limits(at_once=1, need_mib=4096, by_memory=True)


def fields(name: str, *, by_itself: bool = False, step: str = "check") -> dict:
    return {**check_line.me(), write.ROUND: name, "stage": "B1", "step": step,
            "repo": "proj-a", "memory_mib": 1024,
            **({check_line.SELF_STARTED: True} if by_itself else {})}


def held(k: int, *, step: str = "check", lander: bool = False,
         by_itself: bool = False) -> check_line.Held:
    record = {write.ROUND: f"proj-a/r{k}", "stage": "B1", "step": step,
              "memory_mib": 1024, "measure": check_line.system_measure(),
              **({"first": True} if lander else {}),
              **({check_line.SELF_STARTED: True} if by_itself else {})}
    return check_line.Held(k, record)


def hold_place(holder, k: int, *, step: str = "check", name: str = "proj-a/other"):
    """A real process holding place `k`, with a holder record naming a run of `step`."""
    path = check_line.slot_path(lock(), k)
    found = holder(path)
    ident = proc.identity(found.own_pid)
    check_line.write_holder(path, {
        "pid": found.own_pid, "created": ident.started, write.ROUND: name, "stage": "B1",
        "step": step, "repo": "proj-a", "check_lock": k, "memory_mib": 1024,
        "measure": check_line.system_measure()})
    return found


def decide(held_places, *, beside_checks: bool) -> check_line.Decision:
    taken = {one.k for one in held_places}
    free = [k for k in range(1, len(held_places) + 2) if k not in taken]
    return check_line.decide(1024, list(held_places), free, at_once=1, need_mib=4096,
                             available=plenty, by_memory=True,
                             beside_checks=beside_checks)


# -- the decision ----------------------------------------------------------------------

def test_a_check_started_by_itself_waits_beside_a_whole_check_and_one_asked_for_does_not():
    found = decide([held(1)], beside_checks=False)
    assert (found.k, found.reason) == (None, "checks")
    assert check_line.checks_words(found) == (
        "proj-a/r1 B1 holds a place, and a check Moxi started by itself runs beside no "
        "other whole check on this machine; it keeps its turn")

    assert (decide([held(1)], beside_checks=True).k,
            decide([held(1)], beside_checks=True).reason) == (2, "beside")
    # With no place held it starts as any run does.
    assert check_line.decide(1024, [], [1], at_once=1, need_mib=4096, available=never,
                             by_memory=True, beside_checks=False).k == 1


@pytest.mark.parametrize("other", ["precheck", "hold", "render", "lander"])
def test_what_is_no_whole_check_holds_no_check_started_by_itself(other):
    place = held(1, lander=True) if other == "lander" else held(1, step=other)
    assert not place.is_whole_check
    found = decide([place], beside_checks=False)
    assert (found.k, found.reason) == (2, "beside")


def test_a_check_started_by_itself_waits_for_one_that_moxi_started_too():
    found = decide([held(1, by_itself=True)], beside_checks=False)
    assert found.reason == "checks"


def test_a_ticket_is_started_by_itself_only_as_a_whole_check_with_the_field():
    assert check_line.is_self_started(fields("proj-a/a", by_itself=True))
    assert not check_line.is_self_started(fields("proj-a/a"))
    assert not check_line.is_self_started(fields("proj-a/a", by_itself=True,
                                                 step="precheck"))
    assert not check_line.is_self_started({**fields("proj-a/a", by_itself=True),
                                           "first": True})


# -- the line ------------------------------------------------------------------------

def test_while_it_waits_it_stands_ahead_of_nobody_and_keeps_its_turn(fenced, holder):
    path = lock()
    mine = check_line.take(path, fields("proj-a/mine", by_itself=True))
    asked = check_line.take(path, fields("proj-a/asked"))
    try:
        # With no whole check holding a place it is first, ahead of the one behind it.
        assert [one.path for one in check_line._remove_dead(path, own=asked)] == [mine]
        assert check_line.front(path, [], FIGURES, available=plenty).ticket.path == mine

        other = hold_place(holder, 1)
        assert [one.k for one in check_line.whole_checks_held(path)] == [1]
        assert check_line._remove_dead(path, own=asked) == []
        first = check_line.front(path, check_line.whole_checks_held(path), FIGURES,
                                 available=plenty)
        assert first.ticket.path == asked
        assert (first.decision.k, first.decision.reason) == (2, "beside")
        # Its own poll waits, and says why.
        assert [one.path for one in check_line._remove_dead(path, own=mine)] == []

        other.stdin.close()
        other.wait(timeout=PROC_WAIT_S)
        wait_for(lambda: not check_line.whole_checks_held(path), timeout=PROC_WAIT_S)
        assert [one.path for one in check_line._remove_dead(path, own=asked)] == [mine]
    finally:
        check_line.leave(path, mine)
        check_line.leave(path, asked)


def test_two_checks_started_by_itself_in_one_minute_the_second_waits_and_runs_after(
        fenced, holder):
    """Memory for two: the first holds a place, the second waits and says why, a check
    asked for by hand starts beside the first, and the second starts once the first
    ends."""
    path = lock()
    first = hold_place(holder, 1, name="proj-a/first")
    with pytest.raises(check_line.NotFree) as caught, check_line.slot(
            path, fields("proj-a/second", by_itself=True), memory_mib=1024,
            limits=lambda: FIGURES, wait=False, available=plenty):
        pass
    assert caught.value.words.endswith(
        "; proj-a/first B1 holds a place, and a check Moxi started by itself runs "
        "beside no other whole check on this machine; it keeps its turn")

    with check_line.slot(path, fields("proj-a/asked"), memory_mib=1024,
                         limits=lambda: FIGURES, wait=False, available=plenty) as taken:
        assert (taken.k, taken.decision.reason) == (2, "beside")

    said: list[str] = []
    got: list[int] = []

    def second() -> None:
        with check_line.slot(path, fields("proj-a/second", by_itself=True),
                             memory_mib=1024, limits=lambda: FIGURES, wait=True,
                             say=said.append, available=plenty) as taken:
            got.append(taken.k)

    waiter = threading.Thread(target=second)
    waiter.start()
    try:
        wait_for(lambda: any("Moxi started by itself" in line for line in said),
                 timeout=PROC_WAIT_S)
        [ticket] = check_line.tickets(path)
        assert ticket.fields[check_line.WAITING_ON] == "checks"
        assert got == []
    finally:
        first.stdin.close()
        first.wait(timeout=PROC_WAIT_S)
    waiter.join(timeout=PROC_WAIT_S * 4)
    assert not waiter.is_alive()
    assert got == [1]


def test_no_check_started_by_itself_waits_for_itself(fenced):
    path = lock()
    with check_line.slot(path, fields("proj-a/mine", by_itself=True), memory_mib=1024,
                         limits=lambda: FIGURES, wait=False, available=plenty) as taken:
        assert (taken.k, check_line.read_holder(taken.path)[check_line.SELF_STARTED]) == (
            1, True)
        # Its place is a whole check's: a part of its own run starts beside it, and one
        # more check Moxi started waits for it rather than it for that one.
        mine = check_line.whole_checks_held(path)
        assert [one.k for one in mine] == [1]
        assert decide(mine, beside_checks=True).k == 2
        assert decide(mine, beside_checks=False).reason == "checks"
    assert check_line.whole_checks_held(path) == []
