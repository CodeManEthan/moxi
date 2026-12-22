"""The machine's check lock as a counting lock: its places, admission by memory, the
lander's place in line, `--no-wait`, the waiting lines, and rounds' read of whether a
run still lives. Every lock is in the test's own state folder; the memory reading is
injected."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import textwrap
import threading
import time
import uuid
from pathlib import Path

import pytest
from moxi import proc
from moxi_dev.testing import PROC_WAIT_S, wait_for

from moxi_rounds import check_line, checking, paths, write
from moxi_rounds.cli import main

POSIX = pytest.mark.skipif(sys.platform == "win32", reason="POSIX sessions and environments")
PY = sys.executable


def never() -> int:
    raise AssertionError("the memory was read")


def plenty() -> int:
    return 1_000_000


def lock() -> Path:
    path = checking.lock_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def fields(name: str = "proj-a/mine") -> dict:
    return {**check_line.me(), "round": name, "stage": "B1", "step": "check",
            "repo": "proj-a"}


def hold(holder, k: int, *, memory_mib: int | None = None, record: bool = True,
         name: str = "proj-a/other"):
    """A real process holding place `k`, with a holder record naming it (and
    `memory_mib`) unless `record` is false."""
    path = check_line.slot_path(lock(), k)
    held = holder(path)
    if record:
        ident = proc.identity(held.own_pid)
        check_line.write_holder(path, {
            "pid": held.own_pid, "created": ident.started, "round": name, "stage": "B1",
            "step": "check", "repo": "proj-a", "check_lock": k,
            "measure": check_line.system_measure(),
            **({} if memory_mib is None else {"memory_mib": memory_mib})})
    return held


def refuse_holder_reads(monkeypatch, lock_path: Path, times: int | None, *,
                        windows: bool) -> list[float]:
    """Make the first `times` opens of the holder record beside `lock_path` (every open,
    for None) raise `PermissionError`, as Windows raises while a new record is renamed
    over the file, with `check_line._WINDOWS` set to `windows`. The list returned gains
    one entry per open of the file: `check_line._monotonic()` at that open."""
    target = check_line.holder_file(lock_path)
    real = Path.read_text
    opens: list[float] = []

    def read_text(self, *args, **kwargs):
        if self != target:
            return real(self, *args, **kwargs)
        opens.append(check_line._monotonic())
        if times is None or len(opens) <= times:
            raise PermissionError(13, "The process cannot access the file", str(self))
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", read_text)
    monkeypatch.setattr(check_line, "_WINDOWS", windows)
    return opens


def take_now(**options):
    """Take a place without waiting; the `Taken`, the place let go at once."""
    with check_line.slot(lock(), fields(), wait=False, **options) as taken:
        return taken


def refused(**options) -> str:
    with pytest.raises(check_line.NotFree) as caught:
        take_now(**options)
    return caught.value.words


def after_lock(words: str) -> str:
    head = f"{lock()}: "
    assert head in words
    return words.split(head, 1)[1]


# -- deciding ----------------------------------------------------------------------------

def held(k: int, memory_mib: int | None) -> check_line.Held:
    return check_line.Held(k, {"round": f"r{k}", "stage": "B1",
                               **({} if memory_mib is None else {"memory_mib": memory_mib})})


def test_a_run_that_would_be_alone_takes_the_first_and_reads_no_memory():
    found = check_line.decide(None, [], [1, 2], at_once=2, need_mib=0, available=never)
    assert (found.k, found.reason) == (1, "alone")


@pytest.mark.parametrize("need_mib, have, admitted", [
    (0, 300, True), (0, 299, False), (500, 500, True), (500, 499, False)])
def test_admission_needs_the_sum_or_need_mib_to_the_mib(need_mib, have, admitted):
    found = check_line.decide(100, [held(1, 200)], [2], at_once=2, need_mib=need_mib,
                              available=lambda: have)
    assert (found.k is not None) is admitted
    assert found.reason == ("beside" if admitted else "memory")
    assert (found.available_mib, found.need_mib) == (have, need_mib or 300)


def test_with_three_places_the_need_sums_both_held():
    found = check_line.decide(100, [held(1, 200), held(2, 300)], [3], at_once=3,
                              need_mib=0, available=lambda: 600)
    assert (found.k, found.need_mib) == (3, 600)


def test_a_run_with_no_memory_mib_waits_until_it_would_be_alone():
    found = check_line.decide(None, [held(1, 200)], [2], at_once=2, need_mib=0,
                              available=never)
    assert (found.k, found.reason) == (None, "own")


@pytest.mark.parametrize("other", [held(1, None), check_line.Held(1, None)])
def test_nothing_starts_beside_a_holder_with_no_memory_mib_or_no_record(other):
    found = check_line.decide(100, [other], [2], at_once=2, need_mib=0, available=never)
    assert (found.k, found.reason) == (None, "unknown")


def test_with_every_place_held_a_run_waits_and_reads_no_memory():
    found = check_line.decide(100, [held(1, 100), held(2, 100)], [], at_once=2,
                              need_mib=0, available=never)
    assert (found.k, found.reason) == (None, "held")


def growing(k: int, *, expect_mib: int | None = None, use_mib: int | None = None,
            orphan: bool = False) -> check_line.Held:
    """A held place whose run declares 7168 MiB, with what its record says it is
    expected to reach and uses now."""
    record = {write.ROUND: f"r{k}", "stage": "B1", "memory_mib": 7168,
              "measure": check_line.system_measure(),
              **({} if expect_mib is None else {"expect_mib": expect_mib}),
              **({} if use_mib is None else {"use_mib": use_mib})}
    return check_line.Held(k, record, orphan=orphan)


@pytest.mark.parametrize("holders, have, kept, admitted", [
    # expected 8000, using 2000: 6000 kept; 10000 + 6000 is the line
    ([growing(1, expect_mib=8000, use_mib=2000)], 16000, 6000, True),
    ([growing(1, expect_mib=8000, use_mib=2000)], 15999, 6000, False),
    # no expected peak: need_mib stands in
    ([growing(1, use_mib=4000)], 16000, 6000, True),
    ([growing(1)], 19999, 10000, False),
    # an orphan's use counts 0
    ([growing(1, expect_mib=8000, use_mib=7000, orphan=True)], 17999, 8000, False),
    # a run above its expected peak keeps nothing
    ([growing(1, expect_mib=3000, use_mib=5000)], 10000, 0, True),
    # two places held: both kept
    ([growing(1, expect_mib=8000, use_mib=2000), growing(2, expect_mib=5000, use_mib=4000)],
     17000, 7000, True),
])
def test_reserving_takes_each_holders_growth_off_the_available_memory(
        holders, have, kept, admitted):
    found = check_line.decide(7168, holders, [len(holders) + 1], at_once=len(holders) + 1,
                              need_mib=10000, available=lambda: have, reserve_growth=True)
    assert found.reserved_mib == kept
    assert (found.k is not None) is admitted
    assert (found.available_mib, found.need_mib) == (have, 10000)


@pytest.mark.parametrize("need_mib, reserve_growth", [(10000, False), (0, True)])
def test_with_reserving_off_or_the_sum_the_decision_is_unchanged(need_mib, reserve_growth):
    holders = [growing(1, expect_mib=8000, use_mib=2000)]
    found = check_line.decide(7168, holders, [2], at_once=2, need_mib=need_mib,
                              available=lambda: 14336, reserve_growth=reserve_growth)
    assert found.reserved_mib is None
    assert (found.k, found.need_mib) == (2, need_mib or 14336)


def test_the_lines_name_the_room_kept_while_reserving(fenced, holder):
    other = hold(holder, 1, memory_mib=7168)
    record = check_line.read_holder(lock())
    check_line.holder_file(lock()).write_text(json.dumps({
        **record, "expect_mib": 8000, "use_mib": 1800}), encoding="utf-8")

    words = refused(memory_mib=7168, at_once=2, need_mib=10240, reserve_growth=True,
                    available=lambda: 12800)
    assert words.endswith("; 12.5G available, 6.1G kept for the running checks to grow, "
                          "10.0G needed")

    reads = iter([12800, 12800])
    said: list[str] = []
    with check_line.slot(lock(), fields(), memory_mib=7168, at_once=2, need_mib=10240,
                         reserve_growth=True, say=said.append,
                         available=lambda: next(reads, 17305)) as taken:
        assert taken.decision.reserved_mib == 6200
    assert said[0] == ("check lock 2 of 2 is free; waiting for memory: 12.5G available, "
                       "6.1G kept for the running checks to grow, a second check needs "
                       "10.0G (yours 7.0G, proj-a/other B1's 7.0G); read every 0.5 s")
    assert said[1].endswith(" s, beside proj-a/other B1 (16.9G available, 6.1G kept for "
                            "growth, 10.0G needed)")
    other.stdin.close()


# -- the places --------------------------------------------------------------------------

def test_the_places_and_their_records_are_named_beside_the_first(fenced):
    path = lock()
    assert check_line.holder_file(path).name == "check.holder.json"
    assert check_line.slot_path(path, 2).name == "check-2.lock"
    assert check_line.holder_file(check_line.slot_path(path, 2)).name == "check-2.holder.json"
    assert check_line.places(path, 2) == [1, 2]
    check_line.slot_path(path, 4).touch()
    assert check_line.places(path, 1) == [1, 2, 3, 4]


def test_one_place_behaves_as_one_lock_and_reads_no_memory(fenced):
    with check_line.slot(lock(), fields(), memory_mib=100, wait=False,
                         available=never) as taken:
        record = check_line.holder(lock())
        assert (taken.k, taken.at_once, taken.beside) == (1, 1, False)
        assert record["check_lock"] == 1 and record["memory_mib"] == 100
        assert record["run_tag"] == taken.tag and len(taken.tag) == 32
    assert not check_line.holder_file(lock()).exists()


# -- reading a holder record -------------------------------------------------------------

@pytest.fixture
def clock(monkeypatch) -> list[float]:
    """A fake clock for check_line's waits: each `_sleep` moves it on by its seconds."""
    now = [0.0]

    def sleep(seconds: float) -> None:
        now[0] += seconds

    monkeypatch.setattr(check_line, "_monotonic", lambda: now[0])
    monkeypatch.setattr(check_line, "_sleep", sleep)
    return now


@pytest.mark.parametrize("read", ["holder", "read_holder"])
def test_on_windows_a_refused_open_is_made_again_and_gives_the_record(
        fenced, monkeypatch, clock, read):
    check_line.write_holder(lock(), fields())
    opens = refuse_holder_reads(monkeypatch, lock(), 3, windows=True)

    found = getattr(check_line, read)(lock())

    assert found is not None and found.items() >= fields().items()
    assert len(opens) == 4 and clock[0] < 1.0


@pytest.mark.parametrize("read", ["holder", "read_holder"])
def test_on_windows_an_open_refused_past_the_bound_gives_none(
        fenced, monkeypatch, clock, read):
    check_line.write_holder(lock(), fields())
    opens = refuse_holder_reads(monkeypatch, lock(), None, windows=True)

    assert getattr(check_line, read)(lock()) is None

    assert len(opens) > 1
    assert check_line.HOLDER_READ_RETRY_S <= clock[0] < 1.0
    assert clock[0] - check_line.HOLDER_READ_RETRY_S <= check_line.HOLDER_READ_STEP_S
    assert all(b - a == pytest.approx(check_line.HOLDER_READ_STEP_S)
               for a, b in zip(opens, opens[1:]))


@pytest.mark.parametrize("read", ["holder", "read_holder"])
def test_on_posix_a_refused_open_gives_none_at_once(fenced, monkeypatch, clock, read):
    check_line.write_holder(lock(), fields())
    opens = refuse_holder_reads(monkeypatch, lock(), 1, windows=False)

    assert getattr(check_line, read)(lock()) is None
    assert opens == [0.0] and clock[0] == 0.0


@pytest.mark.parametrize("windows", [True, False])
@pytest.mark.parametrize("read", ["holder", "read_holder"])
def test_a_holder_record_not_there_gives_none_at_once(fenced, monkeypatch, clock, read,
                                                       windows):
    opens = refuse_holder_reads(monkeypatch, lock(), 0, windows=windows)

    assert getattr(check_line, read)(lock()) is None
    assert opens == [0.0] and clock[0] == 0.0


def test_two_places_hold_two_runs_and_a_third_is_refused(fenced, holder):
    hold(holder, 1, memory_mib=100)
    with check_line.slot(lock(), fields(), memory_mib=100, at_once=2, wait=False,
                         available=plenty) as taken:
        assert (taken.k, taken.beside) == (2, True)
        assert (taken.decision.available_mib, taken.decision.need_mib) == (plenty(), 200)
        assert check_line.holder(taken.path)["check_lock"] == 2
    hold(holder, 2, memory_mib=100, name="proj-a/second")
    words = refused(memory_mib=100, at_once=2, available=never)
    assert "held by proj-a/other B1" in words and "proj-a/second B1" in words


def test_the_lowest_free_place_is_taken(fenced, holder):
    hold(holder, 2, memory_mib=100)
    assert take_now(memory_mib=100, at_once=2, available=plenty).k == 1


def test_a_place_freed_beside_a_held_one_starts_a_second_check_not_a_first(
        fenced, holder, monkeypatch):
    monkeypatch.setenv(paths.STATE_HOME_ENV, str(fenced.short / "x150"))
    hold(holder, 2, memory_mib=100)
    said = after_lock(refused(memory_mib=100, at_once=2, available=lambda: 150))
    assert "150" not in said
    assert said.endswith("; 0 waiting; 0.1G available, 0.2G needed")


def test_lowering_at_once_while_a_higher_place_is_held_starts_nothing(fenced, holder):
    other = hold(holder, 2, memory_mib=100)
    refused(memory_mib=100, at_once=1, available=never)
    other.stdin.close()
    other.wait(timeout=PROC_WAIT_S)
    taken = take_now(memory_mib=100, at_once=1, available=never)
    assert (taken.k, taken.beside) == (1, False)


def test_raising_at_once_lets_the_next_run_in_only_by_the_memory_test(fenced, holder):
    hold(holder, 1, memory_mib=100)
    assert "available" in refused(memory_mib=100, at_once=2, available=lambda: 10)
    assert take_now(memory_mib=100, at_once=2, available=plenty).beside


def test_a_held_place_above_at_once_counts_in_the_sum(fenced, holder):
    hold(holder, 3, memory_mib=500)
    taken = take_now(memory_mib=100, at_once=2, available=plenty)
    assert (taken.k, taken.decision.need_mib) == (1, 600)


def test_nothing_starts_beside_a_lock_held_with_no_record(fenced, holder):
    hold(holder, 1, record=False)
    words = refused(memory_mib=100, at_once=2, available=never)
    assert "no memory_mib" in words


def test_no_wait_is_refused_while_a_ticket_waits(fenced):
    check_line.take(lock(), fields("proj-a/ahead"))
    words = refused(memory_mib=100, at_once=2, available=never)
    assert words.endswith("; 1 waiting")


def test_no_wait_with_one_place_says_what_it_said_before(fenced, holder):
    other = hold(holder, 1, record=False)
    words = refused()
    assert words == (f"another check holds or waits for the machine's check lock {lock()}: "
                     f"held by pid {other.own_pid}; 0 waiting")


def test_a_wait_with_no_line_progress_reaches_the_stall_limit(fenced, holder):
    other = hold(holder, 1, record=False)

    with pytest.raises(check_line.NotFree) as caught:
        with check_line.slot(lock(), fields(), stall_s=0.05):
            pass

    assert caught.value.timed_out
    assert caught.value.words == (
        "check line stalled for 0.05 s while waiting for the machine's check lock, "
        f"held by pid {other.own_pid}; 0 ahead of you")
    assert check_line.tickets(lock()) == []
    other.stdin.close()


def test_a_wait_with_a_total_limit_ends_there_though_the_line_keeps_moving(
        fenced, holder, monkeypatch):
    other = hold(holder, 1, record=False)
    now = 0.0
    behind: list = []

    def sleep(_seconds):
        nonlocal now
        now += 0.4
        assert now < 10.0, "the wait ran past its total limit"
        if behind:
            check_line.remove(behind.pop())
        else:
            behind.append(check_line.take(lock(), fields("proj-a/behind")))

    monkeypatch.setattr(check_line, "_monotonic", lambda: now)
    monkeypatch.setattr(check_line, "_sleep", sleep)

    with pytest.raises(check_line.NotFree) as caught:
        with check_line.slot(lock(), fields(), first=True, stall_s=1.0, limit_s=2.0):
            pass

    assert caught.value.timed_out and 2.0 <= now < 2.8
    assert caught.value.words.startswith("check line still busy after 2 s while ")
    assert [one.path for one in check_line.tickets(lock())] == behind
    other.stdin.close()


def test_a_third_waiter_reads_holder_and_run_progress_past_the_stall_limit(
        fenced, holder, monkeypatch):
    first = check_line.take(lock(), fields("proj-a/first"))
    second = check_line.take(lock(), fields("proj-a/second"))
    other = hold(holder, 1, memory_mib=100)
    now = 0.0
    polls = 0

    def sleep(_seconds):
        nonlocal now, polls
        polls += 1
        now += 0.4
        if polls == 1:
            record = check_line.read_holder(lock())
            assert record is not None
            check_line.holder_file(lock()).write_text(json.dumps({
                **record, "since": "2026-11-30T01:00:00Z",
            }), encoding="utf-8")
        elif polls == 2:
            record = check_line.read_holder(lock())
            ident = proc.identity(other.pid)
            assert record is not None and ident is not None
            check_line.holder_file(lock()).write_text(json.dumps({
                **record, "run_pid": other.pid, "run_started": ident.started,
            }), encoding="utf-8")
        elif polls == 3:
            record = check_line.read_holder(lock())
            assert record is not None
            record.pop("run_pid")
            record.pop("run_started")
            check_line.holder_file(lock()).write_text(json.dumps(record), encoding="utf-8")
        elif polls == 4:
            check_line.remove(first)
        elif polls == 5:
            check_line.remove(second)

    monkeypatch.setattr(check_line, "_monotonic", lambda: now)
    monkeypatch.setattr(check_line, "_sleep", sleep)

    with check_line.slot(lock(), fields(), memory_mib=100, at_once=2, available=plenty,
                         stall_s=1.0) as taken:
        assert taken.k == 2

    assert now > 1.0 and polls == 5


def test_a_place_whose_holder_was_killed_reads_free_in_the_waiting_line(fenced, holder):
    hold(holder, 1, memory_mib=100)
    killed = hold(holder, 2, memory_mib=100, name="proj-a/killed")
    killed.kill()
    os.kill(killed.own_pid, signal.SIGTERM)
    killed.wait(timeout=PROC_WAIT_S)
    wait_for(lambda: proc.identity(killed.own_pid) is None, what="the holder to end")
    assert check_line.lock_pid(check_line.slot_path(lock(), 2)) == killed.own_pid
    words = check_line._held_words(lock(), 2, 0)
    assert words.startswith("waiting for the check lock: 1 of 2 held (proj-a/other B1 for ")
    assert "killed" not in words and "check lock 2" not in words


def test_with_no_place_held_the_waiting_line_has_no_empty_parentheses(fenced):
    assert check_line._held_words(lock(), 2, 1) == (
        "waiting for the check lock: 0 of 2 held; 1 ahead of you")


def test_back_at_one_place_the_lines_read_as_one_lock_with_check_2_on_disk(fenced, holder):
    check_line.slot_path(lock(), 2).touch()
    other = hold(holder, 1, record=False)
    assert check_line._held_words(lock(), 1, 0) == (
        f"waiting for the machine's check lock, held by pid {other.own_pid}; 0 ahead of you")
    assert refused() == (f"another check holds or waits for the machine's check lock "
                         f"{lock()}: held by pid {other.own_pid}; 0 waiting")


def test_at_one_place_a_held_place_above_it_keeps_the_count_words(fenced, holder):
    hold(holder, 2, memory_mib=100)
    assert check_line._held_words(lock(), 1, 0).startswith(
        "waiting for the check lock: 1 of 1 held (proj-a/other B1 for ")


# -- the line ----------------------------------------------------------------------------

def test_a_landers_ticket_goes_ahead_of_tickets_that_came_first(fenced):
    path = lock()
    early = check_line.take(path, fields("proj-a/early"))
    lander = check_line.take(path, {**fields("proj-a/lander"), "first": True})
    later = check_line.take(path, {**fields("proj-a/lander-2"), "first": True})
    assert [one.path for one in check_line.remove_dead(path)] == [lander, later, early]
    assert check_line.remove_dead(path, own=early) != []
    assert [one.path for one in check_line.remove_dead(path, own=later)] == [lander]
    assert check_line.remove_dead(path, own=lander) == []


def test_a_higher_priority_ticket_goes_first_and_records_who_set_it(fenced):
    path = lock()
    early = check_line.take(path, fields("proj-a/early"))
    later = check_line.take(path, {**fields("proj-a/later"), "priority": 3})

    changed = check_line.prioritize(path, "proj-a/early", "B1", by="planner")

    assert changed.fields["priority"] == 4
    assert changed.fields["priority_by"] == "planner"
    assert [one.path for one in check_line.remove_dead(path)] == [early, later]


def test_equal_priorities_keep_ticket_fifo(fenced):
    path = lock()
    early = check_line.take(path, {**fields("proj-a/early"), "priority": 4})
    later = check_line.take(path, {**fields("proj-a/later"), "priority": 4})

    assert [one.path for one in check_line.remove_dead(path)] == [early, later]


def test_a_dead_prioritised_ticket_is_removed(fenced):
    path = lock()
    dead = check_line.take(path, {**fields("proj-a/dead"), "pid": -1, "priority": 99})
    live = check_line.take(path, fields("proj-a/live"))

    assert [one.path for one in check_line.remove_dead(path)] == [live]
    assert not dead.exists()


def test_line_first_command_prioritises_a_waiting_ticket(fenced):
    path = lock()
    ticket = check_line.take(path, fields("proj-a/later"))

    assert main(["line", "--first", "proj-a/later", "B1", "--as", "planner"]) == 0

    found = next(one for one in check_line.tickets(path) if one.path == ticket)
    assert found.fields["priority"] == 1 and found.fields["priority_by"] == "planner"


def test_a_waiter_says_each_reason_once_then_where_it_got_in(fenced, holder):
    hold(holder, 1, memory_mib=1024)
    reads = iter([1024, 1024, 1024])
    said: list[str] = []
    with check_line.slot(lock(), fields(), memory_mib=1024, at_once=2, say=said.append,
                         available=lambda: next(reads, 4096)) as taken:
        assert taken.k == 2
    assert len(said) == 2
    assert said[0] == ("check lock 2 of 2 is free; waiting for memory: 1.0G available, a "
                       "second check needs 2.0G (yours 1.0G, proj-a/other B1's 1.0G); read "
                       "every 0.5 s")
    assert said[1].startswith("got check lock 2 of 2 after ")
    assert said[1].endswith(" s, beside proj-a/other B1 (4.0G available, 2.0G needed)")
    assert check_line.tickets(lock()) == []


def test_a_waiter_in_line_behind_a_run_waiting_on_memory_does_not_pass_it(fenced, holder):
    """The first in line waits on memory; a later, smaller run does not pass it."""
    hold(holder, 1, memory_mib=100)
    ahead = check_line.take(lock(), {**fields("proj-a/big"), "memory_mib": 4000})
    words = refused(memory_mib=64, at_once=2, available=plenty)
    assert words.endswith("; 1 waiting")
    check_line.remove(ahead)


# -- figures read again while a run waits ------------------------------------------------

class Reader:
    """A stand-in for `checking.LockLimits`: it gives `figures` as they stand now, and
    counts its calls."""

    def __init__(self, **figures):
        self.figures = check_line.Limits(**figures)
        self.calls = 0

    def set(self, **changed):
        self.figures = check_line.Limits(**{**vars(self.figures), **changed})

    def __call__(self) -> check_line.Limits:
        self.calls += 1
        return self.figures


class Waiter:
    """`check_line.slot` waiting in a thread of its own: `said` gathers its lines,
    `taken` the place it got, `failed` what it raised."""

    def __init__(self, reader: Reader, *, memory_mib: int = 7168, available=None):
        import threading

        self.said: list[str] = []
        self.taken = None
        self.failed = None
        self.reader = reader
        self.release = threading.Event()
        self.thread = threading.Thread(target=self.run, args=(memory_mib, available),
                                       daemon=True)
        self.thread.start()

    def run(self, memory_mib, available):
        try:
            with check_line.slot(lock(), fields(), memory_mib=memory_mib,
                                 limits=self.reader, say=self.said.append,
                                 available=available or (lambda: 12000)) as taken:
                self.taken = taken
                self.release.wait(PROC_WAIT_S)
        except BaseException as exc:  # noqa: BLE001 -- handed to the test to read
            self.failed = exc

    def polls(self, n: int) -> None:
        """Wait until the reader has been called `n` more times."""
        until = self.reader.calls + n
        wait_for(lambda: self.reader.calls >= until or self.failed, PROC_WAIT_S,
                 what=f"{n} more polls")

    def end(self) -> None:
        self.release.set()
        self.thread.join(PROC_WAIT_S)


MEMORY_LINE = ("check lock 2 of 2 is free; waiting for memory: 11.7G available, a second "
               "check needs {need} (yours 7.0G, proj-a/other B1's 7.0G); read every "
               "{poll:g} s")


def test_a_lowered_need_admits_a_waiting_run_without_a_restart(fenced, holder, monkeypatch):
    monkeypatch.setattr(check_line, "LINE_POLL_S", 0.01)
    other = hold(holder, 1, memory_mib=7168)
    reader = Reader(at_once=2, need_mib=14592)
    waiter = Waiter(reader)
    try:
        waiter.polls(5)
        assert waiter.taken is None and waiter.failed is None
        assert waiter.said == [MEMORY_LINE.format(need="14.2G", poll=0.01)]

        reader.set(need_mib=12288)
        waiter.polls(3)
        assert waiter.taken is None
        reader.set(need_mib=10240)
        wait_for(lambda: waiter.taken or waiter.failed, PROC_WAIT_S, what="the place")
        assert waiter.failed is None
        assert (waiter.taken.k, waiter.taken.decision.reason) == (2, "beside")
        assert waiter.taken.decision.need_mib == 10240
        assert waiter.said[:2] == [MEMORY_LINE.format(need="14.2G", poll=0.01),
                                   MEMORY_LINE.format(need="12.0G", poll=0.01)]
        assert waiter.said[2].endswith(
            " s, beside proj-a/other B1 (11.7G available, 10.0G needed)")
        assert len(waiter.said) == 3
    finally:
        waiter.end()
        other.stdin.close()


def test_turning_by_package_on_admits_a_waiting_run_by_its_estimate(fenced, holder,
                                                                    monkeypatch):
    monkeypatch.setattr(check_line, "LINE_POLL_S", 0.01)
    for _ in range(5):
        check_line.remember_peak(lock(), "proj-a", "check", 2048, measure=check_line.system_measure())
    other = hold(holder, 1, memory_mib=7168)
    reader = Reader(at_once=2, need_mib=14592)
    waiter = Waiter(reader)
    try:
        waiter.polls(5)
        assert waiter.said == [MEMORY_LINE.format(need="14.2G", poll=0.01)]

        reader.set(by_package=True, reserve_mib=4096, growth_mib=6144)
        waiter.polls(3)
        assert waiter.taken is None and waiter.failed is None
        reader.set(growth_mib=4096)
        wait_for(lambda: waiter.taken or waiter.failed, PROC_WAIT_S, what="the place")
        assert waiter.failed is None
        assert waiter.taken.decision.need_mib == 10240
        assert waiter.taken.decision.own_need == check_line.Need(2048, 4096, 4096,
                                                                 by_pick=False)
        assert waiter.said[1] == (
            "check lock 2 of 2 is free; waiting for memory: 11.7G available, a check "
            "needs 12.0G (its repo's estimate 2.0G, 4.0G reserve and 6.0G for the rest "
            "of the machine); read every 0.01 s")
        assert waiter.said[2].endswith(
            " s, beside proj-a/other B1 (11.7G available, 10.0G needed)")
        assert check_line.holder(waiter.taken.path)["expect_mib"] == 2048
    finally:
        waiter.end()
        other.stdin.close()


def test_turning_by_memory_on_opens_a_place_beside_every_held_one(fenced, holder,
                                                                  monkeypatch):
    monkeypatch.setattr(check_line, "LINE_POLL_S", 0.01)
    others = [hold(holder, k, memory_mib=7168) for k in (1, 2)]
    reader = Reader(at_once=2, need_mib=3072)
    waiter = Waiter(reader)
    try:
        waiter.polls(5)
        assert waiter.taken is None and waiter.failed is None
        assert waiter.said[0].startswith("waiting for the check lock: 2 of 2 held (")

        reader.set(by_memory=True)
        wait_for(lambda: waiter.taken or waiter.failed, PROC_WAIT_S, what="the place")
        assert waiter.failed is None
        assert (waiter.taken.k, waiter.taken.decision.reason) == (3, "beside")
        assert waiter.taken.decision.reserved_mib == 2 * 3072
        assert checking.lock_fields(waiter.taken)["places_held"] == 2
        assert " s, beside proj-a/other B1, proj-a/other B1 (11.7G available, 6.0G kept " \
            "for growth, 3.0G needed)" in waiter.said[-1]
        assert waiter.said[-1].startswith("got check lock 3 after ")
    finally:
        waiter.end()
        for other in others:
            other.stdin.close()


def test_a_raised_at_once_opens_a_place_to_a_waiting_run(fenced, holder, monkeypatch):
    monkeypatch.setattr(check_line, "LINE_POLL_S", 0.01)
    other = hold(holder, 1, memory_mib=7168)
    reader = Reader(at_once=1, need_mib=10240)
    waiter = Waiter(reader)
    try:
        waiter.polls(5)
        assert waiter.taken is None and waiter.failed is None
        assert waiter.said == [f"waiting for the machine's check lock, held by pid "
                               f"{other.own_pid} (proj-a/other B1, for 0 min); 0 ahead of you"]

        reader.set(at_once=2)
        wait_for(lambda: waiter.taken or waiter.failed, PROC_WAIT_S, what="the place")
        assert waiter.failed is None
        assert (waiter.taken.k, waiter.taken.at_once) == (2, 2)
        assert waiter.taken.decision.reason == "beside"
    finally:
        waiter.end()
        other.stdin.close()


def test_a_settings_problem_keeps_the_last_figures_and_is_said_once(
        fenced, holder, monkeypatch):
    monkeypatch.setattr(check_line, "LINE_POLL_S", 0.01)
    other = hold(holder, 1, memory_mib=7168)
    reader = Reader(at_once=2, need_mib=14592)
    waiter = Waiter(reader)
    try:
        waiter.polls(3)
        reader.set(problem="rounds.toml: is not valid TOML")
        waiter.polls(10)
        assert waiter.taken is None and waiter.failed is None
        assert waiter.said == [
            MEMORY_LINE.format(need="14.2G", poll=0.01),
            "rounds' settings can't be read now (rounds.toml: is not valid TOML); waiting "
            "with the check lock's figures read last: 2 at once, 14.2G needed"]

        reader.set(need_mib=10240, problem=None)
        wait_for(lambda: waiter.taken or waiter.failed, PROC_WAIT_S, what="the place")
        assert waiter.failed is None and waiter.taken.k == 2
        assert waiter.said[2] == "rounds' settings read again: 2 at once, 10.0G needed"
        assert waiter.said[3].startswith("got check lock 2 of 2 after ")
    finally:
        waiter.end()
        other.stdin.close()


def test_a_samplers_writes_do_not_reset_the_stall_clock(fenced, holder, monkeypatch):
    other = hold(holder, 1, memory_mib=7168)
    now = 0.0
    polls = 0

    def sleep(_seconds):
        nonlocal now, polls
        polls += 1
        now += 0.4
        record = check_line.read_holder(lock())
        check_line.holder_file(lock()).write_text(json.dumps({
            **record, "use_mib": polls * 10, "peak_mib": polls * 10}), encoding="utf-8")

    monkeypatch.setattr(check_line, "_monotonic", lambda: now)
    monkeypatch.setattr(check_line, "_sleep", sleep)

    with pytest.raises(check_line.NotFree) as caught:
        with check_line.slot(lock(), fields(), memory_mib=7168, at_once=2,
                             need_mib=14592, available=lambda: 12000, stall_s=2.0):
            pass

    assert caught.value.timed_out
    assert caught.value.words.startswith("check line stalled for 2 s: check lock 2 of 2")
    assert polls == 5
    other.stdin.close()


class Sleeper:
    """A thread that sleeps and reads the clock through the `time` module in a loop, as a
    thread another test left behind may, counting its rounds."""

    def __init__(self):
        self.rounds = 0
        self._changed = threading.Condition()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self):
        while not self._stop.is_set():
            time.sleep(0.001)
            time.monotonic()
            with self._changed:
                self.rounds += 1
                self._changed.notify_all()

    def ran(self, more: int) -> None:
        """Wait until the thread has run `more` rounds past this call."""
        with self._changed:
            until = self.rounds + more
            self._changed.wait_for(lambda: self.rounds >= until, PROC_WAIT_S)

    def end(self):
        self._stop.set()
        self._thread.join(PROC_WAIT_S)


def test_a_fake_wait_clock_counts_only_the_waits_own_polls_while_another_thread_sleeps(
        fenced, holder, monkeypatch):
    other = hold(holder, 1, memory_mib=7168)
    sleeper = Sleeper()
    own = threading.get_ident()
    now = 0.0
    polls = 0

    def sleep(_seconds):
        nonlocal now, polls
        polls += 1
        now += 0.4
        if threading.get_ident() == own:
            sleeper.ran(2)

    monkeypatch.setattr(check_line, "_monotonic", lambda: now)
    monkeypatch.setattr(check_line, "_sleep", sleep)
    try:
        with pytest.raises(check_line.NotFree) as caught:
            with check_line.slot(lock(), fields(), memory_mib=7168, at_once=2,
                                 need_mib=14592, available=lambda: 12000, stall_s=2.0):
                pass
        sleeper.ran(2)
    finally:
        sleeper.end()
        other.stdin.close()

    assert caught.value.timed_out
    assert (polls, now) == (5, 2.0)


# -- whether a run lives -----------------------------------------------------------------

SLEEP = "import time; time.sleep(120)"
LEADER = textwrap.dedent("""
    import subprocess, sys, time
    member = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    print(member.pid, flush=True)
    time.sleep(120)
""")


@pytest.fixture
def started():
    """`started(argv, tag=None, setsid=False)`: a real process, killed when the test
    ends; with `tag`, its environment carries it."""
    procs = []

    def start(argv, *, tag=None, setsid=False, stdout=None):
        env = dict(os.environ)
        env.pop(proc.RUN_TAG_ENV, None)
        if tag is not None:
            env[proc.RUN_TAG_ENV] = tag
        one = subprocess.Popen(argv, env=env, start_new_session=setsid, stdout=stdout,
                               text=True)
        procs.append(one)
        wait_for(lambda: proc.identity(one.pid) is not None, PROC_WAIT_S,
                 what="the process to start")
        return one

    yield start
    for one in procs:
        if one.poll() is None:
            one.kill()
        one.wait(timeout=PROC_WAIT_S)
        if one.stdout is not None:
            one.stdout.close()


def a_tag() -> str:
    return uuid.uuid4().hex


def record(one=None, *, tag=None, started_s=None) -> dict:
    found: dict = {"run_tag": tag}
    if one is not None:
        found.update(run_pid=one.pid,
                     run_started=proc.identity(one.pid).started if started_s is None
                     else started_s)
    return found


@POSIX
def test_a_live_first_process_named_by_pid_and_start_time_is_the_run(started):
    tag = a_tag()
    assert check_line.run_alive(record(started([PY, "-c", SLEEP], tag=tag), tag=tag))


@POSIX
def test_a_tagged_process_keeps_the_run_alive_once_the_first_has_ended(started):
    tag = a_tag()
    first = started([PY, "-c", "pass"], tag=tag)
    gone = record(first, tag=tag)
    first.wait(timeout=PROC_WAIT_S)
    assert not check_line.run_alive(gone)
    started([PY, "-c", SLEEP], tag=tag, setsid=True)
    assert check_line.run_alive(gone)
    assert check_line.run_alive({"run_tag": tag})  # named before its first process was


@POSIX
def test_a_run_is_not_alive_once_all_of_it_is_gone(started):
    tag = a_tag()
    one = started([PY, "-c", SLEEP], tag=tag)
    found = record(one, tag=tag)
    one.kill()
    one.wait(timeout=PROC_WAIT_S)
    assert not check_line.run_alive(found)


@POSIX
def test_a_live_pid_with_another_start_time_is_not_the_run(started):
    one = started([PY, "-c", SLEEP])
    assert not check_line.run_alive(record(one, tag=a_tag(), started_s=12345.0))


@POSIX
def test_a_first_pid_match_carrying_another_tag_is_not_the_run(started):
    one = started([PY, "-c", SLEEP], tag=a_tag())
    assert not check_line.run_alive(record(one, tag=a_tag()))


@POSIX
def test_a_later_group_leader_under_the_pid_and_its_members_are_not_the_run(started):
    """The reused-pid case: a process that made itself a group leader under the pid
    the record names, started after the run, carries no tag; nor does a member of its
    group."""
    leader = started([PY, "-c", LEADER], setsid=True, stdout=subprocess.PIPE)
    member = int(leader.stdout.readline())
    assert os.getpgid(member) == leader.pid
    stale = record(leader, tag=a_tag(), started_s=proc.identity(leader.pid).started - 100)
    assert not check_line.run_alive(stale)


@POSIX
def test_an_env_that_cant_be_read_counts_as_no_tag(started, monkeypatch):
    tag = a_tag()
    one = started([PY, "-c", SLEEP], tag=tag)
    monkeypatch.setattr(proc, "process_env", lambda pid: None)
    assert check_line.run_alive(record(one, tag=tag))  # pid and start time decide alone
    assert not check_line.run_alive({"run_tag": tag})


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only; owed to Windows")
def test_on_windows_pid_and_start_time_alone_decide(started):
    one = started([PY, "-c", SLEEP])
    assert check_line.run_alive(record(one, tag=a_tag()))
    assert not check_line.run_alive({"run_tag": a_tag()})


@POSIX
def test_an_orphans_run_keeps_its_place_taken(fenced, started):
    tag = a_tag()
    run = started([PY, "-c", SLEEP], tag=tag, setsid=True)
    dead = started([PY, "-c", "pass"])
    dead.wait(timeout=PROC_WAIT_S)
    path = lock()
    check_line.write_holder(path, {"pid": dead.pid, "created": time.time() - 50,
                                   "round": "proj-a/gone", "stage": "B1",
                                   "check_lock": 1, "memory_mib": 100, **record(run, tag=tag)})
    assert check_line.orphan(path)["round"] == "proj-a/gone"
    refused(memory_mib=100, at_once=1, available=never)
    assert take_now(memory_mib=100, at_once=2, available=plenty).k == 2
    run.kill()
    run.wait(timeout=PROC_WAIT_S)
    assert check_line.orphan(path) is None
    assert take_now(memory_mib=100, at_once=1, available=never).k == 1
    assert not check_line.holder_file(path).exists()


def test_the_holder_record_of_each_place_is_json(fenced, holder):
    hold(holder, 2, memory_mib=100)
    found = json.loads(check_line.holder_file(check_line.slot_path(lock(), 2)).read_text())
    assert found["check_lock"] == 2
