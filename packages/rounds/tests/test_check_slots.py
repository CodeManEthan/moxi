"""The machine's check lock as a counting lock: its places, admission by memory, the
lander's place in line, `--no-wait`, the waiting lines, and rounds' read of whether a
run still lives. Every lock is in the test's own state folder; the memory reading is
injected."""

from __future__ import annotations

import functools
import json
import os
import signal
import subprocess
import sys
import textwrap
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

import pytest
from moxi import files, proc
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
    # no expected peak: its declared memory_mib stands in
    ([growing(1, use_mib=4000)], 13168, 3168, True),
    ([growing(1)], 17167, 7168, False),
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
    """`check_line.slot` waiting in a thread of its own, as the run `named` names: `said`
    gathers its lines, `taken` the place it got, `failed` what it raised."""

    def __init__(self, reader: Reader, *, memory_mib: int = 7168, available=None,
                 named: dict | None = None, **options):
        self.named = named or fields()
        self.options = options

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
            with check_line.slot(lock(), self.named, memory_mib=memory_mib,
                                 limits=self.reader, say=self.said.append,
                                 available=available or (lambda: 12000),
                                 **self.options) as taken:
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
    waiter = Waiter(reader, available=lambda: 20000)
    try:
        waiter.polls(5)
        assert waiter.taken is None and waiter.failed is None
        assert waiter.said[0].startswith("waiting for the check lock: 2 of 2 held (")

        reader.set(by_memory=True)
        wait_for(lambda: waiter.taken or waiter.failed, PROC_WAIT_S, what="the place")
        assert waiter.failed is None
        assert (waiter.taken.k, waiter.taken.decision.reason) == (3, "beside")
        assert waiter.taken.decision.reserved_mib == 2 * 7168
        assert checking.lock_fields(waiter.taken)["places_held"] == 2
        assert " s, beside proj-a/other B1, proj-a/other B1 (19.5G available, 14.0G kept " \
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


def wait_tag_shown(one, tag: str) -> None:
    """Wait until `one`'s environment reads with `tag`: in the instant of its exec it
    reads empty, and `run_alive` lets the pid and start time decide alone then."""
    wait_for(lambda: (proc.process_env(one.pid) or {}).get(proc.RUN_TAG_ENV) == tag,
             PROC_WAIT_S, what=f"process {one.pid}'s environment to show its tag")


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
    own = a_tag()
    one = started([PY, "-c", SLEEP], tag=own)
    wait_tag_shown(one, own)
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


@POSIX
def test_an_empty_env_of_the_live_first_process_says_nothing_of_its_tag(started,
                                                                         monkeypatch):
    """In the instant of its exec a process's environment can read as empty: its pid
    and start time decide alone then, as for one that can't be read."""
    tag = a_tag()
    one = started([PY, "-c", SLEEP], tag=tag)
    monkeypatch.setattr(proc, "process_env", lambda pid: {})
    assert check_line.run_alive(record(one, tag=tag))


@POSIX
def test_a_live_first_process_shown_with_another_tag_is_not_the_run(started, monkeypatch):
    one = started([PY, "-c", SLEEP], tag=a_tag())
    other = a_tag()
    monkeypatch.setattr(proc, "process_env", lambda pid: {proc.RUN_TAG_ENV: other})
    assert not check_line.run_alive(record(one, tag=a_tag()))


@POSIX
def test_an_empty_env_of_another_process_keeps_no_run_alive(started, monkeypatch):
    tag = a_tag()
    first = started([PY, "-c", "pass"], tag=tag)
    gone = record(first, tag=tag)
    first.wait(timeout=PROC_WAIT_S)
    started([PY, "-c", SLEEP])
    monkeypatch.setattr(proc, "process_env", lambda pid: {})
    assert not check_line.run_alive(gone)
    assert not check_line.run_alive({"run_tag": tag})


@POSIX
def test_a_tagged_process_read_empty_once_is_read_again(started, monkeypatch):
    """A run seen only by its tag, its one process caught in its exec at the first read,
    is read once more."""
    tag = a_tag()
    one = started([PY, "-c", SLEEP], tag=tag)
    read, caught = proc.process_env, []

    def env(pid: int):
        if pid == one.pid and not caught:
            caught.append(pid)
            return {}
        return read(pid)

    monkeypatch.setattr(proc, "process_env", env)
    assert check_line.run_alive({"run_tag": tag})
    assert caught == [one.pid]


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


# -- before any start: the free-memory floor, the load and the seconds between starts ------

SPACING = ((10.0, 15.0), (15.0, 30.0), (20.0, 120.0))
#: The `run_tag` of a place the line started last, as `started_ago` records it.
TAG = "a" * 32


def part(name: str = "proj-a/parts", part: str = "tests:a", **more) -> dict:
    """What a run of one pre-check part names itself."""
    return {**fields(name), "step": "precheck", "part": part, **more}


def command(name: str = "static") -> dict:
    """What a command held a place by hand names itself."""
    return {**check_line.me(), "step": "hold", "repo": "proj-a", "name": name}


def hold_as(holder, k: int, step: str, *, run: str = "proj-a/parts", **more):
    """A real process holding place `k` as a run of `step`, of the round `run`, whose
    record adds `more`; a held command's names no round and no stage."""
    found = hold(holder, k, memory_mib=more.pop("memory_mib", 7168), name=run)
    path = check_line.holder_file(check_line.slot_path(lock(), k))
    record = {**json.loads(path.read_text(encoding="utf-8")), "step": step, **more}
    if step == "hold":
        record = {key: value for key, value in record.items() if value not in (run, "B1")}
    path.write_text(json.dumps(record), encoding="utf-8")
    return found


def at_load(monkeypatch, load: float) -> None:
    monkeypatch.setattr(check_line, "load_now", lambda: load)


def started_ago(seconds: float, **more) -> str:
    """Record a start of the line `seconds` ago, of the run tagged `TAG` on place 1, with
    `more` in its place; the record's text."""
    path = check_line.last_start_file(lock())
    path.write_text(json.dumps({"at_s": time.time() - seconds, "k": 1, "run_tag": TAG,
                                **more}), encoding="utf-8")
    return path.read_text(encoding="utf-8")


def take_as(named: dict, *, limits: check_line.Limits, available=plenty, **options):
    """Take a place as the run `named` names, without waiting, and let it go."""
    with check_line.slot(lock(), named, wait=False, limits=lambda: limits,
                         available=available, **options) as taken:
        return taken


def refused_as(named: dict, **options) -> str:
    with pytest.raises(check_line.NotFree) as caught:
        take_as(named, **options)
    return caught.value.words


@pytest.mark.parametrize("beside", [False, True], ids=["alone", "beside"])
@pytest.mark.parametrize("load, since_s, any_load, reason, spacing_s", [
    (9.9, 14, False, "spacing", 15), (9.9, 15, False, None, 15),
    (10.0, 29, False, "spacing", 30), (10.0, 30, False, None, 30),
    (19.9, 119, False, "spacing", 120), (19.9, 120, False, None, 120),
    (9.9, None, False, None, 15),
    (20.0, None, False, "load", 120), (40.0, 9999, False, "load", 120),
    (40.0, 119, True, "spacing", 120), (40.0, 120, True, None, 120),
    (40.0, None, True, None, 120)])
def test_the_lowest_load_the_machine_is_under_spaces_the_starts(
        beside, load, since_s, any_load, reason, spacing_s):
    gate = check_line.Gate(spacing_s=SPACING, since_start_s=since_s, any_load=any_load)
    found = check_line.decide(100, [held(1, 200)] if beside else [], [2] if beside else [1],
                              at_once=2, need_mib=0, gate=gate, load=lambda: load,
                              available=plenty if beside else never)
    assert found.reason == (reason or ("beside" if beside else "alone"))
    assert (found.k is None) is (reason is not None)
    assert (found.load, found.load_max, found.spacing_s) == (load, 20.0, spacing_s)


@pytest.mark.parametrize("beside", [False, True], ids=["alone", "beside"])
def test_the_floor_holds_every_start_past_the_load_limit_too(beside):
    gate = check_line.Gate(free_mib=10000, spacing_s=SPACING, any_load=True)

    def found(have):
        return check_line.decide(100, [held(1, 200)] if beside else [], [2],
                                 at_once=2, need_mib=500, gate=gate, load=lambda: 50.0,
                                 available=lambda: have)
    assert (found(9999).k, found(9999).reason) == (None, "floor")
    assert found(10000).k == 2


def test_with_nothing_set_a_start_reads_no_load_and_keeps_no_record(fenced, monkeypatch):
    monkeypatch.setattr(check_line, "load_now", never)
    assert take_now().k == 1
    assert not check_line.last_start_file(lock()).exists()


#: A process that takes a place of the line at `argv[1]` as a part, its start spaced, and
#: holds it until its stdin closes.
HOLDS_PLACE = """
import sys
from pathlib import Path
from moxi_rounds import check_line
check_line.load_now = lambda: 5.0
limits = check_line.Limits(at_once=3, need_mib=0, start_spacing_s=((10.0, 15.0),))
named = {**check_line.me(), "round": "proj-a/parts", "stage": "B1", "step": "precheck",
         "repo": "proj-a", "part": "tests:a"}
with check_line.slot(Path(sys.argv[1]), named, memory_mib=100, limits=lambda: limits,
                     wait=False, available=lambda: 10**6):
    print("held", flush=True)
    sys.stdin.readline()
"""


#: A stand-in, where a venv's python.exe is no launcher, for the launcher it is on
#: Windows: it runs the Python its arguments name as its child and waits for it.
LAUNCHER = """
import subprocess
import sys
sys.exit(subprocess.call([sys.executable, *sys.argv[1:]]))
"""

#: Put before a launcher's child's code: as the real Python behind a killed launcher on
#: Windows, the child ends a moment after its launcher, not with it.
ENDS_AFTER_ITS_LAUNCHER = """
import os
import threading
import time
def _follow(launcher=os.getppid()):
    while os.getppid() == launcher:
        time.sleep(0.05)
    time.sleep(0.3)
    os._exit(1)
threading.Thread(target=_follow, daemon=True).start()
"""


def ended(named: proc.ProcId) -> None:
    """Wait until the process `named` has ended. On Windows the process a test starts with
    a venv's python.exe is a launcher, and the Python it names in a record is the
    launcher's child, which goes on a moment past the launcher's end."""
    wait_for(lambda: not proc.alive(named), timeout=PROC_WAIT_S,
             what=f"pid {named.pid} to end")


def named_by(record: dict) -> proc.ProcId:
    """The process a holder record names."""
    return proc.ProcId(int(record["pid"]), float(record["created"]))


@pytest.fixture
def first_start(fenced, started, monkeypatch, request):
    """The line's last start: a part that holds place 1 from a process of its own, at a
    load of 5. Gives the process and its holder record. With the parameter True the
    process is the `LAUNCHER` stand-in and the place is held by its child."""
    at_load(monkeypatch, 5.0)
    argv = [PY, "-c", HOLDS_PLACE, str(lock())]
    if getattr(request, "param", False):
        argv = [PY, "-c", LAUNCHER, "-c", ENDS_AFTER_ITS_LAUNCHER + HOLDS_PLACE, str(lock())]
    run = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert run.stdout.readline().strip() == "held"
        yield run, check_line.read_holder(lock())
    finally:
        if run.poll() is None:
            run.kill()
        # A test may have closed stdin to end the holder; communicate() on 3.12
        # raises on a closed stdin, so close and wait by hand.
        if not run.stdin.closed:
            run.stdin.close()
        run.wait(timeout=PROC_WAIT_S)
        run.stdout.close()


SPACED = check_line.Limits(at_once=3, need_mib=0, start_spacing_s=SPACING)


def test_the_next_start_waits_out_the_spacing_while_the_last_started_run_holds_its_place(
        first_start):
    run, held_now = first_start
    kept = json.loads(check_line.last_start_file(lock()).read_text(encoding="utf-8"))
    assert kept == {"at_s": kept["at_s"], "k": 1, "run_tag": held_now["run_tag"]}
    assert 0 <= time.time() - kept["at_s"] < 60

    started_ago(1, run_tag=held_now["run_tag"])
    assert refused_as(fields(), limits=SPACED, memory_mib=100).endswith(
        "; waiting between starts: 15 s apart at load 5.0, the last 1 s ago")
    started_ago(16, run_tag=held_now["run_tag"])
    assert take_as(fields(), limits=SPACED, memory_mib=100).k == 2

    started_ago(1, run_tag=held_now["run_tag"])
    run.stdin.close()
    run.wait(timeout=PROC_WAIT_S)
    assert take_as(fields(), limits=SPACED, memory_mib=100).k == 1


@pytest.mark.parametrize(("first_start", "orphan"), [
    (False, False), pytest.param(False, True, marks=POSIX),
    pytest.param(True, False, marks=POSIX)],
    ids=["nothing left", "its run still runs", "behind a launcher"], indirect=["first_start"])
def test_a_killed_holder_spaces_the_next_start_only_while_its_run_lives(
        first_start, started, orphan):
    run, held_now = first_start
    if orphan:
        started([PY, "-c", SLEEP], tag=held_now["run_tag"], setsid=True)
    run.kill()
    run.wait(timeout=PROC_WAIT_S)
    ended(named_by(held_now))
    started_ago(1, run_tag=held_now["run_tag"])
    if orphan:
        assert "15 s apart" in refused_as(fields(), limits=SPACED, memory_mib=100)
    else:
        assert take_as(fields(), limits=SPACED, memory_mib=100).k == 1


@pytest.mark.parametrize("more", [{"run_tag": "b" * 32}, {"k": 2}, {"k": None},
                                  {"run_tag": None}],
                         ids=["place taken since", "another place", "no place", "no tag"])
def test_a_last_start_whose_run_no_place_names_holds_nothing(
        fenced, holder, monkeypatch, more):
    at_load(monkeypatch, 5.0)
    hold_as(holder, 1, "merge", run="proj-a/lander", run_tag=TAG)
    started_ago(1)
    assert "15 s apart" in refused_as(fields(), limits=SPACED, memory_mib=100)
    started_ago(1, **more)
    assert take_as(fields(), limits=SPACED, memory_mib=100).k == 2


def test_the_lines_say_the_load_and_the_floor(fenced, monkeypatch):
    at_load(monkeypatch, 21.0)
    on = check_line.Limits(at_once=1, need_mib=0, start_spacing_s=SPACING)
    assert refused_as(fields(), limits=on).endswith(
        "; waiting for the machine's load: 21.0, a start needs it under 20")
    on = check_line.Limits(at_once=1, need_mib=0, start_free_mib=10240)
    assert refused_as(fields(), limits=on, available=lambda: 8192).endswith(
        "; waiting for free memory: 8.0G available, any start needs 10.0G")


@pytest.mark.parametrize("said", [
    '{"at_s": 1e999, "k": 1, "run_tag": "t"}', '{"at_s": "soon", "k": 1, "run_tag": "t"}',
    '{"at_s": null, "k": 1, "run_tag": "t"}', '{"at_s": 1}', '{"at_s": 1, "k": 1}',
    '{"at_s": 1, "run_tag": "t"}', "[]", "{"])
def test_a_last_start_that_cant_be_read_or_is_ahead_of_the_clock_holds_nothing(
        fenced, said):
    path = check_line.last_start_file(lock())
    places = [check_line.Held(1, {"run_tag": "t"})]
    path.write_text('{"at_s": 1, "k": 1, "run_tag": "t"}', encoding="utf-8")
    assert check_line.since_last_start(lock(), places, now_s=4.0) == 3.0
    path.write_text(said, encoding="utf-8")
    assert check_line.since_last_start(lock(), places) is None


def waiting_since(named: dict, seconds: float) -> None:
    """Make the ticket `named` names one taken `seconds` ago."""
    with check_line.changing(lock()):
        one = next(one for one in check_line.tickets(lock())
                   if named.items() <= one.fields.items())
        since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - seconds))
        check_line.files.atomic_write(one.path, json.dumps({**one.fields, "since": since}))


@pytest.mark.parametrize("ends", ["the spacing passes", "the run lets its place go"])
def test_a_ticket_that_waited_the_limit_frees_the_first_in_line_but_keeps_the_spacing(
        fenced, holder, monkeypatch, ends):
    """The clock is each ticket's own: a run whose earlier part ran long starts it anew."""
    monkeypatch.setattr(check_line, "LINE_POLL_S", 0.01)
    at_load(monkeypatch, 50.0)
    last = hold_as(holder, 1, "precheck", run="proj-a/last", run_tag=TAG)
    started_ago(60)
    reader = Reader(at_once=2, need_mib=0, start_spacing_s=SPACING, load_wait_max_s=600)
    waiter = Waiter(reader, named=part(line_n=1), available=plenty)
    try:
        waiter.polls(3)
        assert "waiting for the machine's load" in waiter.said[-1]
        behind = check_line.take(lock(), fields("proj-a/behind"))
        waiting_since(fields("proj-a/behind"), 599 - 60)
        waiter.polls(3)
        assert len(waiter.said) == 1

        waiting_since(fields("proj-a/behind"), 700)
        waiter.polls(3)
        assert waiter.taken is None
        assert "120 s apart at load 50.0" in waiter.said[-1]
        if ends == "the spacing passes":
            started_ago(121)
        else:
            last.stdin.close()
        wait_for(lambda: waiter.taken or waiter.failed, PROC_WAIT_S, what="the place")
        assert waiter.failed is None and behind.exists()
    finally:
        waiter.end()


def test_a_held_command_keeps_the_spacing_and_the_floor_but_waits_for_no_load(
        fenced, holder, monkeypatch):
    at_load(monkeypatch, 50.0)
    on = check_line.Limits(at_once=2, need_mib=0, start_spacing_s=SPACING,
                           start_free_mib=10000)
    last = hold_as(holder, 1, "precheck", run_tag=TAG)
    started_ago(119)
    assert "120 s apart at load 50.0" in refused_as(command(), limits=on, memory_mib=100)
    last.stdin.close()
    last.wait(timeout=PROC_WAIT_S)
    assert "machine's load" in refused_as(part(), limits=on)
    assert "any start needs" in refused_as(command(), limits=on, available=lambda: 9999)
    taken = take_as(command(), limits=on)
    kept = json.loads(check_line.last_start_file(lock()).read_text(encoding="utf-8"))
    assert (kept["k"], kept["run_tag"]) == (taken.k, taken.tag) == (1, taken.tag)
    assert time.time() - kept["at_s"] < 60


@pytest.mark.parametrize("load, most_s, apart_s", [
    (5.0, 30, 15), (17.0, 30, 30), (50.0, 30, 30), (50.0, 0, 120), (17.0, 0, 120)])
def test_a_held_commands_spacing_is_capped_at_any_load(
        fenced, holder, monkeypatch, load, most_s, apart_s):
    """Beside the last started run, at each load; a part's spacing is never capped."""
    at_load(monkeypatch, load)
    on = check_line.Limits(at_once=2, need_mib=0, start_spacing_s=SPACING,
                           hold_spacing_max_s=most_s, load_wait_max_s=1)
    hold_as(holder, 1, "precheck", run_tag=TAG)
    started_ago(apart_s - 2)
    words = refused_as(command(), limits=on, memory_mib=100)
    assert f"waiting between starts: {apart_s} s apart at load {load}, the last" in words
    started_ago(apart_s)
    assert take_as(command(), limits=on, memory_mib=100).k == 2
    if load == 17.0:
        started_ago(119)
        assert "120 s apart" in refused_as(part(), limits=on, memory_mib=100)


def test_a_held_command_starts_at_once_when_the_last_started_run_let_its_place_go(
        fenced, monkeypatch):
    at_load(monkeypatch, 17.0)
    started_ago(1)
    on = check_line.Limits(at_once=2, need_mib=0, start_spacing_s=SPACING,
                           hold_spacing_max_s=30)
    assert take_as(command(), limits=on).k == 1


def test_a_held_command_waits_behind_a_part_the_load_holds(fenced, monkeypatch):
    at_load(monkeypatch, 50.0)
    on = check_line.Limits(at_once=1, need_mib=0, start_spacing_s=SPACING,
                           hold_spacing_max_s=30)
    check_line.take(lock(), part())
    with pytest.raises(check_line.NotFree, match="1 ahead of you") as caught, \
            check_line.slot(lock(), command(), limits=lambda: on, limit_s=0):
        pass
    assert caught.value.timed_out


# -- a run of several tickets --------------------------------------------------------------

def rounds_in_line() -> list[str]:
    return [check_line.Held(one.n, one.fields).name.removesuffix(" B1")
            for one in check_line.remove_dead(lock())]


def test_a_runs_later_part_goes_behind_waiting_whole_checks_and_ahead_of_later_runs(fenced):
    path = lock()
    check_line.take(path, fields("proj-a/check-1"))
    check_line.take(path, fields("proj-a/check-2"))
    check_line.take(path, part("proj-a/later"))
    check_line.take(path, part("proj-a/run", line_n=1))
    assert rounds_in_line() == ["proj-a/check-1", "proj-a/check-2", "proj-a/run",
                                "proj-a/later"]


def test_a_runs_later_part_keeps_its_place_where_no_whole_check_waits_at_its_priority(
        fenced):
    path = lock()
    check_line.take(path, fields("proj-a/check"))
    check_line.take(path, part("proj-a/later", priority=2))
    check_line.take(path, part("proj-a/run", line_n=1, priority=2))
    check_line.take(path, {**fields("proj-a/lander"), "first": True})
    assert rounds_in_line() == ["proj-a/lander", "proj-a/run", "proj-a/later",
                                "proj-a/check"]


def test_a_dead_whole_check_moves_no_part_back(fenced):
    path = lock()
    check_line.take(path, {**fields("proj-a/gone"), "pid": -1})
    ticket = check_line.take(path, part(line_n=1))
    assert check_line.ticket_at(ticket).fields["line_n"] == 1


def test_a_place_hands_on_what_its_ticket_stood_at(fenced, monkeypatch):
    """A raise made between a waiter's last poll and the place it takes is kept."""
    monkeypatch.setattr(check_line, "LINE_POLL_S", 0.01)
    ahead = check_line.take(lock(), fields("proj-a/ahead"))
    waiter = Waiter(Reader(at_once=1, need_mib=0), named=part("proj-a/run"))
    try:
        waiter.polls(2)
        raised = check_line.prioritize(lock(), "proj-a/run", "B1", by="lead")
        assert isinstance(raised, check_line.Ticket)
        wait_for(lambda: waiter.taken or waiter.failed, PROC_WAIT_S, what="the place")
        assert waiter.failed is None and ahead.exists()
    finally:
        waiter.end()
    left = waiter.taken.left
    assert (left["priority"], left["priority_by"], left["line_n"]) == (1, "lead", 2)


# -- levels and ranks in the line ----------------------------------------------------------

def made_up(n: int, **fields) -> check_line.Ticket:
    """A ticket numbered `n` holding `fields`, as `tickets` reads one."""
    return check_line.Ticket(n, Path(f"{n:012d}.json"), fields, 0.0)


def test_the_line_stands_by_lander_level_rank_priority_line_number_and_ticket_number():
    table = [
        made_up(9, first=True, level_order=3, rank=-5),
        made_up(8, first=True),
        made_up(7, level_order=-2),
        made_up(6, level_order=-0.5, rank=-9),
        made_up(1, rank=7, priority=-3),
        made_up(2, rank=7, priority=-4),
        made_up(5, priority=4),
        made_up(12, line_n=3),
        made_up(4, line_n=3),
        made_up(10, line_n=5),
        made_up(11),
        made_up(3, level_order=0.5, rank=99, priority=50),
        made_up(13, level_order=1),
    ]
    found = sorted(reversed(table), key=check_line.order)
    assert [one.n for one in found] == [8, 9, 7, 6, 1, 2, 5, 4, 12, 10, 11, 3, 13]
    assert check_line.order(table[5]) == (1, 0, -7, 4, 2, 2)


@pytest.mark.parametrize("level_order", [None, "high", True, False, [1], {"a": 1},
                                         float("nan"), float("inf")])
@pytest.mark.parametrize("rank", [None, "9", True, 2.5, [3]])
def test_a_missing_or_malformed_level_or_rank_stands_at_the_plain_level_rank_0(
        level_order, rank):
    fields = {key: value for key, value in (("level_order", level_order), ("rank", rank))
              if value is not None}
    assert check_line.order(made_up(4, **fields))[1:3] == (0, 0)
    assert check_line.window_order(made_up(4, **fields))[1:3] == (0, 0)


def old_order(ticket: check_line.Ticket) -> tuple[int, int, int, int]:
    """`order` as it stood before tickets carried a level."""
    try:
        priority = int(ticket.fields.get("priority", 0))
    except (TypeError, ValueError):
        priority = 0
    line_n = ticket.fields.get("line_n")
    if isinstance(line_n, bool) or not isinstance(line_n, int) or line_n < 1:
        line_n = ticket.n
    return (0 if ticket.fields.get("first") else 1, -priority, line_n, ticket.n)


def old_window_order(ticket: check_line.Ticket) -> tuple[int, int, int, int, int]:
    """`window_order` as it stood before tickets carried a level."""
    first, priority, line_n, n = old_order(ticket)
    kept = ticket.fields.get("kept_n")
    if isinstance(kept, int) and not isinstance(kept, bool) and kept >= 1:
        line_n = kept
    return first, priority, 0 if ticket.fields.get("step") in ("precheck", "hold") else 1, \
        line_n, n


def test_a_line_with_no_level_sorts_as_it_did_before_levels():
    import random

    pick = random.Random(20261222)
    for _round in range(300):
        line = []
        for n in pick.sample(range(1, 60), 12):
            fields = {"step": pick.choice(["check", "precheck", "hold", None])}
            for key, values in (("first", [True]),
                                ("priority", [0, 1, 2, 5, -1, "3", "x", None, True]),
                                ("line_n", [1, 2, 7, 40, 0, -3, True, "2", None]),
                                ("kept_n", [1, 3, 9, 0, True, None])):
                if pick.random() < 0.4:
                    fields[key] = pick.choice(values)
            line.append(made_up(n, **fields))
        pick.shuffle(line)
        assert [one.n for one in sorted(line, key=check_line.order)] == [
            one.n for one in sorted(line, key=old_order)]
        assert [one.n for one in sorted(line, key=check_line.window_order)] == [
            one.n for one in sorted(line, key=old_window_order)]


def test_first_raises_a_ticket_among_its_own_level_and_rank_alone(fenced):
    path = lock()
    check_line.take(path, {**fields("proj-a/higher"), "level_order": -1})
    check_line.take(path, {**fields("proj-a/ranked"), "rank": 2})
    check_line.take(path, fields("proj-a/plain"))
    check_line.take(path, fields("proj-a/raised"))
    check_line.take(path, {**fields("proj-a/lower"), "level_order": 1})
    raised = check_line.prioritize(path, "proj-a/raised", "B1", by="lead")
    assert isinstance(raised, check_line.Ticket) and raised.fields["priority"] == 1
    assert rounds_in_line() == ["proj-a/higher", "proj-a/ranked", "proj-a/raised",
                                "proj-a/plain", "proj-a/lower"]


def test_a_runs_later_part_goes_behind_whole_checks_of_its_own_level_rank_and_priority(
        fenced):
    path = lock()
    check_line.take(path, fields("proj-a/same"))
    check_line.take(path, {**fields("proj-a/higher"), "level_order": -1})
    check_line.take(path, {**fields("proj-a/ranked"), "rank": 4})
    check_line.take(path, part("proj-a/later"))
    ticket = check_line.ticket_at(check_line.take(path, part("proj-a/run", line_n=1)))
    assert (ticket.fields["kept_n"], ticket.fields["line_n"]) == (1, 1)
    assert rounds_in_line() == ["proj-a/higher", "proj-a/ranked", "proj-a/same",
                                "proj-a/run", "proj-a/later"]
    ranked = check_line.ticket_at(check_line.take(
        path, part("proj-a/ranked-run", line_n=1, rank=4)))
    assert (ranked.fields["kept_n"], ranked.fields["line_n"]) == (1, 3)


@pytest.mark.parametrize("mine, theirs, raised", [
    ({"level_order": -1}, {}, True),
    ({"rank": 1}, {}, True),
    ({"level_order": -1}, {"level_order": -1}, False),
    ({"level_order": -1}, {"level_order": -2}, False),
    ({"level_order": -1, "priority": 1}, {"level_order": -1}, True),
    ({"level_order": 1, "priority": 5}, {"level_order": 2}, False),
    ({"rank": -1, "priority": 9}, {"rank": -3}, False),
    ({"level_order": -0.5}, {"rank": 99}, True),
], ids=["higher-level", "higher-rank", "same-level", "below-theirs", "raised-in-level",
        "after-plain", "rank-below-0", "half-step"])
@pytest.mark.parametrize("theirs_in", ["a ticket", "a part's place"])
def test_the_window_holds_a_whole_check_unless_its_level_rank_and_priority_stand_first(
        fenced, holder, wall, mine, theirs, raised, theirs_in):
    if theirs_in == "a ticket":
        check_line.take(lock(), part(**theirs))
    else:
        hold_as(holder, 1, "precheck", memory_mib=100, **theirs)
    opened()
    found = poll_once({**fields(), **mine})
    if raised:
        assert found.k == (1 if theirs_in == "a ticket" else 2)
        assert window()["ended_at_s"] == wall[0]
    else:
        assert WINDOW_LINE in found and "ended_at_s" not in window()


def test_the_first_in_line_is_read_by_level_and_rank_and_so_is_the_window(fenced, wall):
    """`front`, which decides as the line's own poll does and writes nothing."""
    def first() -> check_line.Front:
        return check_line.front(lock(), [], WINDOW, available=plenty)

    raised = whole("proj-a/raised", priority=9)
    assert first().ticket.path == raised
    ranked = whole("proj-a/ranked", rank=1)
    assert first().ticket.path == ranked
    opened()
    assert first().ticket.path == ranked and first().window is None
    ahead = check_line.take(lock(), part(level_order=-1, rank=2))
    whole("proj-a/leveled", level_order=-1, rank=2)
    # At one level and rank the window lets the part before the whole check.
    assert first().ticket.path == ahead
    leads = whole("proj-a/leads", level_order=-1, rank=3)
    found = first()
    assert found.ticket.path == leads and found.window is None and found.decision.k == 1
    assert "ended_at_s" not in window()


def test_a_rewritten_ticket_keeps_what_others_wrote_and_ends_its_lanes_ownership(fenced):
    path = lock()
    other = check_line.take(path, {**fields("proj-a/other"), "lanes": ["near"]})
    ticket = check_line.take(path, {**fields(), "lanes": ["far", "near"]})
    check_line.own_lanes(path, other)
    check_line.own_lanes(path, ticket)
    assert set(check_line.lane_owners(path)) == {"far", "near"}
    check_line.prioritize(path, "proj-a/mine", "B1", by="lead")
    with check_line.changing(path):
        check_line._note_waiting(ticket, "memory")
    before = dict(check_line.ticket_at(ticket).fields)
    check_line.write_lane_owners(path, {
        "far": {"wait": before["wait"], "turn": before["turn"]},
        "elsewhere": {"wait": "c" * 32, "turn": 1}})

    moved = check_line.restand(path, ticket, -1, 5)

    assert moved is not None and moved.path == ticket
    after = check_line.ticket_at(ticket).fields
    assert after == {**before, "level_order": -1, "rank": 5}
    assert after["priority"] == 1 and after["waiting_on"] == "memory"
    assert set(check_line.lane_owners(path)) == {"elsewhere"}
    assert check_line.restand(path, ticket, -1, 5) is None
    assert check_line.ticket_at(ticket).fields == after
    assert rounds_in_line()[0] == "proj-a/mine"


def test_a_plain_ticket_rewritten_at_the_plain_level_is_left_as_it_is(fenced):
    ticket = check_line.take(lock(), fields())
    before = check_line.ticket_at(ticket).fields
    assert check_line.restand(lock(), ticket, 0, 0) is None
    assert check_line.ticket_at(ticket).fields == before
    assert not check_line.lane_owners_file(lock()).exists()


def test_a_run_that_steps_out_and_back_in_keeps_its_raise_and_its_runs_place(fenced):
    path = lock()
    check_line.take(path, fields("proj-a/ahead"))
    ticket = check_line.take(path, part("proj-a/run", line_n=1, lanes=["far"],
                                        rank=2, level_order=1))
    check_line.own_lanes(path, ticket)
    check_line.prioritize(path, "proj-a/run", "B1", by="lead")
    with check_line.changing(path):
        check_line._note_waiting(ticket, "order")
    held = check_line.ticket_at(ticket).fields

    left = check_line.step_out(path, ticket)

    assert left == held and not ticket.exists()
    assert check_line.lane_owners(path) == {}
    assert rounds_in_line() == ["proj-a/ahead"]
    again = check_line.ticket_at(check_line.take_again(path, left, -1, 0))
    assert (again.fields["priority"], again.fields["priority_by"]) == (1, "lead")
    assert (again.fields["level_order"], again.fields["rank"]) == (-1, 0)
    assert (again.fields["kept_n"], again.fields["line_n"]) == (1, 1)
    assert again.fields["wait"] != held["wait"] and again.fields["turn"] == 1
    assert "waiting_on" not in again.fields and again.fields["since"]
    assert check_line.step_out(path, check_line.line_dir(path) / "000000000099.json") is None


def test_a_first_ticket_taken_again_goes_to_the_end_of_its_level(fenced):
    path = lock()
    ticket = check_line.take(path, fields("proj-a/run"))
    check_line.take(path, fields("proj-a/after"))
    left = check_line.step_out(path, ticket)
    plain = check_line.ticket_at(check_line.take_again(path, left, 0, 0))
    assert "level_order" not in plain.fields and "rank" not in plain.fields
    assert "line_n" not in plain.fields and "kept_n" not in plain.fields
    assert rounds_in_line() == ["proj-a/after", "proj-a/run"]


# -- a run's own ticket --------------------------------------------------------------------

class Ended(Exception):
    """How a test ends a wait it no longer needs."""


def named_in_line(name: str) -> list[check_line.Ticket]:
    return [one for one in check_line.tickets(lock()) if one.fields["round"] == name]


def at_polls(monkeypatch, steps: dict) -> list[int]:
    """Make each of a wait's polls a step of the test's: at its `n`-th sleep, the line's
    clock moves on a poll and `steps[n]` is called, if there is one. The list gains one
    entry per sleep."""
    clock = [0.0]
    slept: list[int] = []

    def sleep(_wait_s) -> None:
        slept.append(len(slept) + 1)
        clock[0] += check_line.LINE_POLL_S
        step = steps.get(len(slept))
        if step is not None:
            step()

    monkeypatch.setattr(check_line, "_monotonic", lambda: clock[0])
    monkeypatch.setattr(check_line, "_sleep", sleep)
    return slept


@pytest.mark.parametrize("taken_again", [False, True],
                         ids=["its number free", "its number taken"])
def test_a_waiter_whose_ticket_is_gone_takes_one_where_it_stood(
        fenced, monkeypatch, taken_again):
    """It stands ahead of a check that came after it and says so once; a ticket of another
    run at its number stays as it is, the wait's end included."""
    ahead = check_line.take(lock(), fields("proj-a/ahead"))
    said: list[str] = []
    seen: dict = {}

    def lose() -> None:
        if not taken_again:
            seen["later"] = check_line.take(lock(), fields("proj-a/later"))
        [seen["old"]] = named_in_line("proj-a/mine")
        check_line.remove(seen["old"].path)
        if taken_again:
            seen["other"] = check_line.take(lock(), fields("proj-a/other"))
            seen["other_fields"] = check_line.ticket_at(seen["other"]).fields
            seen["later"] = check_line.take(lock(), fields("proj-a/later"))

    def look() -> None:
        seen["line"] = [one.path for one in
                        sorted(check_line.tickets(lock()), key=check_line.order)]
        [seen["new"]] = named_in_line("proj-a/mine")
        raise Ended

    at_polls(monkeypatch, {1: lose, 3: look})
    with pytest.raises(Ended):
        with check_line.slot(lock(), fields(), say=said.append):
            pytest.fail("it took a place behind a live ticket")

    old, new = seen["old"], seen["new"]
    others = [seen["other"]] if taken_again else []
    assert seen["line"] == [ahead, *others, new.path, seen["later"]]
    assert new.path != old.path and new.fields["line_n"] == old.n
    assert new.fields[check_line.TICKET_TAG] == old.fields[check_line.TICKET_TAG]
    assert said.count(check_line.lost_words(old.path)) == 1
    assert len([line for line in said if "is gone from the check line" in line]) == 1
    if taken_again:
        assert seen["other"] == old.path
        assert check_line.ticket_at(old.path).fields == seen["other_fields"]
    assert [one.path for one in check_line.tickets(lock())] == [
        ahead, *others, seen["later"]]


def test_a_ticket_that_cannot_be_read_for_a_moment_is_not_taken_as_gone(fenced):
    """A second ticket would stand behind the wait's own first one."""
    tag = check_line.new_tag()
    own = check_line.take(lock(), {**fields(), check_line.TICKET_TAG: tag})
    last, whole = check_line.ticket_at(own), own.read_bytes()
    own.write_bytes(b"")
    assert check_line.keep_place(lock(), own, tag, last) is None
    own.write_bytes(whole)
    assert check_line.keep_place(lock(), own, tag, last).fields == last.fields
    assert [one.path for one in check_line.tickets(lock())] == [own]


def test_a_ticket_an_older_rounds_wrote_is_waited_behind_and_removed_when_dead(
        fenced, monkeypatch):
    """It holds no wait's tag: the wait leaves it as it is while it lives."""
    path = check_line.line_dir(lock()) / f"{1:012d}.json"
    written = {**fields("proj-a/older"), "since": "2026-12-01T00:00:00Z"}
    with check_line.changing(lock()):
        files.atomic_write(path, json.dumps(written))
    seen: list[dict] = []

    def look() -> None:
        seen.append(json.loads(path.read_text(encoding="utf-8")))

    def end() -> None:
        look()
        files.atomic_write(path, json.dumps({**written, "created": 1.0}))
    slept = at_polls(monkeypatch, {1: look, 2: end})
    with check_line.slot(lock(), fields()) as taken:
        assert taken.k == 1 and len(slept) == 2
    assert seen == [written, written]
    assert not path.exists() and check_line.tickets(lock()) == []


def test_a_parked_waiter_takes_no_ticket_until_it_runs_again(fenced, monkeypatch):
    """Out of the line it holds none, and none is taken for it; back in, it holds one."""
    check_line.take(lock(), fields("proj-a/ahead"))
    tag = check_line.new_tag()
    clock = [0.0]
    readings = [None, None, "never", "never", "never", None]
    out_of_line: list[list[str]] = []

    class Levels(checking._LevelWatch):
        def __init__(self):
            super().__init__(None, "proj-a/mine", "B1", None)

        def read(self) -> None:
            self.read_at = clock[0]
            runs = readings.pop(0) if len(readings) > 1 else readings[0]
            self.placed = None if runs is None else {
                "level": "stop", "as_set": {"runs": runs}, "rank": 0, "less": 2}

    def mine() -> list[str]:
        return [one.fields.get(check_line.TICKET_TAG) for one in
                named_in_line("proj-a/mine")]

    def level_sleep(wait_s) -> None:
        clock[0] += wait_s
        out_of_line.append(mine())

    in_line: list[list[str]] = []

    def line_sleep(_wait_s) -> None:
        clock[0] += checking.LEVEL_READ_S
        in_line.append(mine())
        if len(in_line) == 4:
            raise Ended
    monkeypatch.setattr(checking, "_monotonic", lambda: clock[0])
    monkeypatch.setattr(checking, "_sleep", level_sleep)
    monkeypatch.setattr(check_line, "_monotonic", lambda: clock[0])
    monkeypatch.setattr(check_line, "_sleep", line_sleep)
    watch = Levels()
    watch.read()
    said: list[str] = []
    with pytest.raises(Ended):
        with check_line.slot(lock(), fields(), say=said.append, ticket_tag=tag,
                             on_poll=functools.partial(watch.poll, lock(), None, tag=tag)):
            pytest.fail("it took a place behind a live ticket")

    assert out_of_line == [[], [], []]
    assert in_line == [[tag], [tag], [tag], [tag]]
    assert not any("is gone from the check line" in line for line in said)
    assert named_in_line("proj-a/mine") == []


@pytest.mark.parametrize("act", [
    "leave", "rewrite_takes", "restand", "step_out", "own_lanes", "place_away",
    "release_own_lanes", "note_waiting", "remove_dead", "coordinated_place"])
def test_no_act_of_a_wait_touches_a_ticket_another_took_at_its_number(fenced, act):
    path = lock()
    tag = check_line.new_tag()
    own = check_line.take(path, {**fields(), "lanes": ["far"], check_line.TICKET_TAG: tag})
    check_line.remove(own)
    other = check_line.take(path, {**fields("proj-a/other"), "lanes": ["far"]})
    assert other == own
    check_line.own_lanes(path, other)
    owners = check_line.lane_owners(path)
    before = check_line.ticket_at(other)
    os.utime(other, (before.touched_s - 30, before.touched_s - 30))
    before = check_line.ticket_at(other)

    if act == "leave":
        check_line.leave(path, own, tag)
    elif act == "rewrite_takes":
        assert not check_line.rewrite_takes(path, own, ["here"], for_cloud=True, tag=tag)
    elif act == "restand":
        assert check_line.restand(path, own, -1, 5, tag=tag) is None
    elif act == "step_out":
        assert check_line.step_out(path, own, tag=tag) is None
    elif act == "own_lanes":
        assert check_line.own_lanes(path, own, tag=tag) == ()
    elif act == "place_away":
        assert check_line.place_away(path, own, "far", tag) is None
    elif act == "release_own_lanes":
        assert check_line.release_own_lanes(path, own, tag)
    elif act == "note_waiting":
        with check_line.changing(path):
            check_line._note_waiting(own, "memory", tag=tag)
    elif act == "remove_dead":
        assert [one.path for one in check_line.remove_dead(path, own=own, tag=tag)] == [
            other]
    else:
        with pytest.raises(check_line.NotFree):
            with check_line.coordinated_place(path, own, fields(), tag=tag):
                pytest.fail("it took a place for a ticket not its own")

    assert check_line.ticket_at(other) == before
    assert check_line.lane_owners(path) == owners
    assert check_line.records(path) == [before]


def test_a_place_keeps_the_level_and_rank_its_ticket_had_last(fenced, monkeypatch):
    monkeypatch.setattr(check_line, "LINE_POLL_S", 0.01)
    ahead = check_line.take(lock(), fields("proj-a/ahead"))
    waiter = Waiter(Reader(at_once=1, need_mib=0), named=part("proj-a/run"))
    try:
        waiter.polls(2)
        [mine] = [one for one in check_line.tickets(lock())
                  if one.fields["round"] == "proj-a/run"]
        assert check_line.restand(lock(), mine.path, -1, 3) is not None
        check_line.remove(ahead)
        wait_for(lambda: waiter.taken or waiter.failed, PROC_WAIT_S, what="the place")
        assert waiter.failed is None
    finally:
        waiter.end()
    left = waiter.taken.left
    assert (left["level_order"], left["rank"]) == (-1, 3)


RAISE = """
import sys
from pathlib import Path
from moxi_rounds import check_line
try:
    found = check_line.prioritize(Path(sys.argv[1]), sys.argv[2], "B1", by="lead")
except ValueError as exc:
    print("refused:", exc)
else:
    print(type(found).__name__, found.k, found.record["priority"])
"""


def raise_elsewhere(name: str) -> str:
    """Raise `name` B1 from a second process; what it printed."""
    done = subprocess.run([PY, "-c", RAISE, str(lock()), name], capture_output=True,
                          text=True, timeout=PROC_WAIT_S, check=True)
    return done.stdout.strip()


def test_a_raise_from_another_process_reaches_a_part_that_holds_its_place(
        fenced, monkeypatch, started):
    monkeypatch.setattr(check_line, "SAMPLE_S", 0.01)
    reads = iter(range(1, 1_000_000))
    monkeypatch.setattr(check_line, "tree_mib", lambda first: check_line.Reading(
        next(reads), check_line.system_measure()))
    check_line.take(lock(), {**fields("proj-a/waits"), "priority": 4})
    used = lambda: check_line.read_holder(lock()).get("use_mib") or 0  # noqa: E731

    with check_line.slot(lock(), part("proj-a/run"), first=True) as taken:
        with check_line.sampling(taken.path):
            check_line.update_holder(taken.path, run_pid=os.getpid(),
                                     run_started=check_line.me()["created"])
            wait_for(lambda: used() > 3, PROC_WAIT_S, what="a few samples")
            assert raise_elsewhere("proj-a/run") == "Held 1 5"
            until = used() + 5
            wait_for(lambda: used() > until, PROC_WAIT_S, what="samples past the raise")
            assert check_line.read_holder(lock())["priority"] == 5
    assert (taken.left["priority"], taken.left["priority_by"]) == (5, "lead")

    assert raise_elsewhere("proj-a/run") == "refused: no live ticket for proj-a/run B1"


def test_a_whole_check_that_holds_its_place_has_nothing_to_raise(fenced):
    with check_line.slot(lock(), fields("proj-a/run")), \
            pytest.raises(ValueError, match="no live ticket"):
        check_line.prioritize(lock(), "proj-a/run", "B1", by="lead")


def test_the_priority_above_all_counts_tickets_and_parts_that_hold_places(fenced, holder):
    assert check_line.above_all(lock()) == 1
    check_line.take(lock(), {**fields(), "priority": 2})
    assert check_line.above_all(lock()) == 3
    hold_as(holder, 1, "precheck", priority=6)
    assert check_line.above_all(lock()) == 7


def test_the_lines_lock_refuses_its_own_thread_and_makes_another_wait(fenced):
    entered = threading.Event()

    def other():
        with check_line.changing(lock()):
            entered.set()

    thread = threading.Thread(target=other, daemon=True)
    with check_line.changing(lock()):
        with pytest.raises(RuntimeError), check_line.changing(lock()):
            pass
        thread.start()
        assert not entered.wait(0.1)
    thread.join(PROC_WAIT_S)
    assert entered.is_set()


# -- the window after a whole check --------------------------------------------------------

#: Two or three places by the runs' own memory, with ten minutes for other runs between
#: two whole checks.
WINDOW = check_line.Limits(at_once=3, need_mib=0, between_checks_s=600)
WINDOW_LINE = "waiting for the window after a whole check (check_lock.between_checks_s): "


@pytest.fixture
def wall(monkeypatch) -> list[float]:
    """A fake clock for the window's record, which alone reads it."""
    now = [1_000_000.0]
    monkeypatch.setattr(check_line, "_wall", lambda: now[0])
    return now


def opened(**more) -> None:
    """Record a window that opened now, by the window's clock, with `more` in its place."""
    lock()
    check_line.window_file(lock()).write_text(
        json.dumps({"at_s": check_line._wall(), **more}), encoding="utf-8")


def window() -> dict | None:
    """The window's record as its file holds it; None with no file."""
    path = check_line.window_file(lock())
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def whole(name: str = "proj-a/whole", **more) -> Path:
    """Take a whole check's ticket, its run's figures on it as `slot` puts them."""
    return check_line.take(lock(), {**fields(name), "memory_mib": 100, **more})


def poll_once(named: dict, *, limits: check_line.Limits = WINDOW, available=plenty,
              memory_mib: int | None = 100, **options) -> check_line.Taken | str:
    """One poll of a run that waits in line: the place it took, let go again, or its
    words when it got none."""
    try:
        with check_line.slot(lock(), named, memory_mib=memory_mib, limits=lambda: limits,
                             limit_s=0, available=available, **options) as taken:
            return taken
    except check_line.NotFree as exc:
        assert exc.timed_out
        return exc.words


def let_go(named: dict, *, limits: check_line.Limits = WINDOW, first: bool = False,
           waiting=()) -> None:
    """Hold place 1 as the run `named` names, take the tickets `waiting` gives meanwhile,
    and let the place go."""
    with check_line.slot(lock(), named, memory_mib=100, limits=lambda: limits, wait=False,
                         first=first, available=plenty):
        for one in waiting:
            one()


#: A process that waits in the line at `argv[1]` as the run `argv[2]` names, by the
#: figures `argv[3]`, with `argv[4]` MiB available: it prints each line it says, then
#: `held K`, and lets its place go once its stdin closes.
IN_LINE = """
import json, sys
from pathlib import Path
from moxi_rounds import check_line
check_line.LINE_POLL_S = 0.02
limits = check_line.Limits(**json.loads(sys.argv[3]))
named = {**json.loads(sys.argv[2]), **check_line.me()}
with check_line.slot(Path(sys.argv[1]), named, memory_mib=100, limits=lambda: limits,
                     available=lambda: int(sys.argv[4]),
                     say=lambda line: print(line, flush=True)) as taken:
    print("held", taken.k, flush=True)
    sys.stdin.readline()
"""


class InLine:
    """One `IN_LINE` process: `said` gathers its lines."""

    def __init__(self, named: dict, limits: check_line.Limits, available: int):
        figures = {key: value for key, value in vars(limits).items()
                   if key in ("at_once", "need_mib", "between_checks_s")}
        self.run = subprocess.Popen(
            [PY, "-c", IN_LINE, str(lock()), json.dumps(named), json.dumps(figures),
             str(available)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.said: list[str] = []
        self.let_go_already = False
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()

    def _read(self) -> None:
        for line in self.run.stdout:
            self.said.append(line.strip())

    @property
    def held(self) -> bool:
        return any(line.startswith("held") for line in self.said)

    def says(self, words: str) -> None:
        wait_for(lambda: any(words in line for line in self.said) or self.ended,
                 PROC_WAIT_S, what=f"{words!r}")
        assert any(words in line for line in self.said), self.said

    @property
    def ended(self) -> bool:
        return self.run.poll() is not None

    def let_go(self) -> None:
        self.run.stdin.close()
        self.let_go_already = True
        self.run.wait(timeout=PROC_WAIT_S)

    def end(self) -> None:
        if not self.ended:
            self.run.kill()
        self.run.wait(timeout=PROC_WAIT_S)
        self.reader.join(PROC_WAIT_S)
        if not self.let_go_already:
            self.run.stdin.close()
        self.run.stdout.close()


@pytest.fixture
def in_line(fenced):
    """`in_line(named, limits=WINDOW, available=...)`: a real process waiting in the
    line, ended with the test."""
    runs: list[InLine] = []

    def start(named: dict, *, limits=WINDOW, available: int = 10**6) -> InLine:
        runs.append(InLine(named, limits, available))
        return runs[-1]
    yield start
    for one in runs:
        one.end()


def test_after_a_whole_check_the_parts_start_ahead_of_the_whole_check_that_waits(in_line):
    first = in_line(fields("proj-a/first"), available=250)
    first.says("held 1")
    second = in_line(fields("proj-a/second"), available=0)
    second.says("waiting for memory")
    parts = []
    for name in ("a", "b", "c"):
        parts.append(in_line(part(f"proj-a/{name}"), available=250))
        parts[-1].says("ahead of you")
    assert window() is None
    first.let_go()
    parts[0].says("held")
    parts[1].says("held")
    parts[2].says("waiting for memory")
    second.says(WINDOW_LINE + "runs that are not whole checks may start first for ")
    kept = window()
    assert set(kept) == {"at_s"} and 0 <= time.time() - kept["at_s"] < 60
    assert not second.held and not parts[2].held
    parts[0].let_go()
    parts[2].says("held")
    assert not second.held


def test_the_window_lets_a_run_go_on_through_its_parts_before_the_runs_after_it(
        fenced, wall):
    """A run's later ticket is taken behind every whole check waiting and after the other
    runs' tickets, and still goes first while the window is open."""
    check_line.take(lock(), part("proj-a/b", line_n=2))
    whole()
    check_line.take(lock(), part("proj-a/c"))
    opened()
    later = part("proj-a/a", line_n=1)
    assert poll_once(later).k == 1
    ticket = check_line.ticket_at(check_line.take(lock(), later))
    assert (ticket.fields["kept_n"], ticket.fields["line_n"]) == (1, 3)
    check_line.remove(ticket.path)
    assert "2 ahead of you" in poll_once(part("proj-a/d"))
    wall[0] += 600
    assert "2 ahead of you" in poll_once(later)


@pytest.mark.parametrize("limits, named, first, waits", [
    (WINDOW, fields(), False, {}),
    (WINDOW, fields(), False, {"pid": -1}),
    (WINDOW, part(), False, {"step": "check"}),
    (WINDOW, command(), False, {"step": "check"}),
    (WINDOW, fields(), True, {"step": "check"}),
    (WINDOW, fields(), False, {"step": "precheck"}),
    (WINDOW, fields(), False, {"first": True}),
    (check_line.Limits(at_once=3, need_mib=0), fields(), False, {"step": "check"}),
], ids=["none-waits", "a-dead-one-waits", "a-part-ends", "a-hold-ends", "a-lander-ends",
        "a-part-waits", "a-lander-waits", "the-key-off"])
def test_no_window_opens_but_between_two_whole_checks(
        fenced, wall, limits, named, first, waits):
    let_go(named, limits=limits, first=first,
           waiting=[lambda: whole(**waits)] if waits else [])
    assert window() is None


def test_a_whole_check_not_touched_for_a_while_opens_no_window(fenced, wall):
    def stale():
        path = whole()
        old_s = time.time() - check_line.TICKET_STALE_S * 2
        os.utime(path, (old_s, old_s))
    let_go(fields(), waiting=[stale])
    assert window() is None


def test_once_the_window_is_over_the_whole_check_waits_only_for_the_places_held(
        fenced, holder, wall):
    """The run that holds a place finishes its part; its next ticket and those that came
    after the whole check stand behind it."""
    running = hold_as(holder, 1, "precheck", run="proj-a/a", memory_mib=100)
    opened()
    check = {**fields("proj-a/second"), "line_n": 2}
    short = {"available": lambda: 199}
    wall[0] += 599
    assert "for 1 s more; 0 ahead of you" in poll_once(check, **short)
    wall[0] += 1
    assert "waiting for memory" in poll_once(check, **short)

    ticket = check_line.take(lock(), check)
    check_line.take(lock(), part("proj-a/b"))
    later = check_line.take(lock(), part("proj-a/a", line_n=1))
    assert rounds_in_line() == ["proj-a/second", "proj-a/a", "proj-a/b"]
    check_line.remove(ticket)
    check_line.remove(later)
    running.stdin.close()
    running.wait(timeout=PROC_WAIT_S)
    assert poll_once(check, **short).k == 1


def test_a_lander_in_the_window_goes_first_and_leaves_it_open(fenced, holder, wall):
    hold_as(holder, 1, "precheck")
    whole()
    check_line.take(lock(), part())
    opened()
    before = window()
    taken = poll_once(lander(), first=True, available=never)
    assert (taken.k, window()) == (2, before)


def test_a_raised_whole_check_starts_in_the_window_and_ends_it(fenced, in_line):
    running = in_line(part("proj-a/a"))
    running.says("held 1")
    opened()
    waiting = in_line(fields("proj-a/second"))
    waiting.says(WINDOW_LINE)
    check_line.prioritize(lock(), "proj-a/a", "B1", by="lead")
    assert not waiting.held
    check_line.prioritize(lock(), "proj-a/second", "B1", by="lead")
    waiting.says("held 2")
    kept = window()
    assert set(kept) == {"at_s", "ended_at_s"} and kept["ended_at_s"] >= kept["at_s"]
    whole()
    check_line.take(lock(), part("proj-a/urgent", priority=9))
    assert check_line.remove_dead(lock())[0].fields[write.ROUND] == "proj-a/urgent"


@pytest.mark.parametrize("theirs", ["a ticket", "a part's place", "a hold's place"])
def test_a_priority_the_other_runs_share_does_not_raise_a_whole_check_past_the_window(
        fenced, holder, wall, theirs):
    if theirs == "a ticket":
        check_line.take(lock(), part(priority=2))
    else:
        hold_as(holder, 1, "precheck" if "part" in theirs else "hold", priority=2,
                memory_mib=100)
    opened()
    assert WINDOW_LINE in poll_once({**fields(), "priority": 2})
    assert "ended_at_s" not in window()
    taken = poll_once({**fields(), "priority": 3})
    assert taken.k == (1 if theirs == "a ticket" else 2)
    assert window()["ended_at_s"] == wall[0]


@pytest.mark.parametrize("text", [
    None, "{", "[]", "{}", '{"at_s": null}', '{"at_s": "soon"}', '{"at_s": NaN}',
    '{"at_s": 1000000.5}', '{"at_s": 999400}', '{"at_s": 999999, "ended_at_s": 999999}'])
def test_a_window_that_cant_be_read_or_is_over_reads_as_none(fenced, wall, text):
    path = check_line.window_file(lock())
    path.write_text('{"at_s": 999401}', encoding="utf-8")
    assert check_line.window_now(lock(), 600) == check_line.Window(999401.0, 1.0)
    assert check_line.window_now(lock(), 0) is None
    path.unlink()
    if text is not None:
        path.write_text(text, encoding="utf-8")
    assert check_line.window_now(lock(), 600) is None


def test_another_process_reads_the_same_window(fenced):
    script = ("import sys; from pathlib import Path; from moxi_rounds import check_line; "
              "print(check_line.window_now(Path(sys.argv[1]), 600))")

    def read() -> str:
        return subprocess.run([PY, "-c", script, str(lock())], capture_output=True,
                              text=True, check=True, timeout=PROC_WAIT_S).stdout.strip()
    assert read() == "None"
    opened()
    assert read().startswith(f"Window(at_s={window()['at_s']}, left_s=")
    opened(ended_at_s=time.time())
    assert read() == "None"


def test_a_whole_check_whose_holder_was_killed_opens_no_window(in_line):
    first = in_line(fields("proj-a/first"))
    first.says("held 1")
    second = in_line(fields("proj-a/second"), available=0)
    second.says("waiting for memory")
    first.run.kill()
    second.says("held 1")
    assert window() is None


def test_a_second_whole_check_that_ends_opens_the_window_anew(fenced, wall):
    """Two that end one after the other leave one record, dated by the later."""
    whole()
    opened(ended_at_s=wall[0])
    wall[0] += 100
    path = check_line.slot_path(lock(), 1)
    check_line.write_holder(path, fields("proj-a/other"))
    check_line.remove_holder(path, between_checks_s=600)
    assert window() == {"at_s": wall[0]}
    wall[0] += 5
    path = check_line.slot_path(lock(), 2)
    check_line.write_holder(path, fields("proj-a/third"))
    check_line.remove_holder(path, between_checks_s=600)
    assert window() == {"at_s": wall[0]}
    assert check_line.window_now(lock(), 600).left_s == 600


def test_with_no_time_set_a_recorded_window_changes_nothing(fenced, wall, monkeypatch):
    off = check_line.Limits(at_once=3, need_mib=0)
    opened()
    before = window()
    monkeypatch.setattr(check_line, "window_order", never)
    whole()
    assert "1 ahead of you" in poll_once(part("proj-a/a", line_n=1), limits=off)
    check_line.remove(check_line.tickets(lock())[0].path)
    assert poll_once(fields(), limits=off).k == 1
    assert window() == before


def test_a_lane_whole_check_waits_out_the_window_and_tries_no_place(
        fenced, wall, monkeypatch):
    opened()
    monkeypatch.setattr(check_line, "_try", never)
    mine = whole("proj-a/lane", lanes=["far"])
    with pytest.raises(check_line.NotFree, match="600 s more; 0 ahead") as caught, \
            check_line.coordinated_place(lock(), mine, fields("proj-a/lane"),
                                         limits=lambda: WINDOW):
        pass
    assert (caught.value.reason, caught.value.window.at_s) == ("window", wall[0])
    assert mine.exists()


def test_a_lane_whole_check_opens_the_window_as_it_lets_its_place_go(fenced, wall):
    mine = whole("proj-a/lane", lanes=["far"])
    with check_line.coordinated_place(lock(), mine, fields("proj-a/lane"), memory_mib=100,
                                      limits=lambda: WINDOW) as taken:
        whole("proj-a/next")
        assert (taken.k, window()) == (1, None)
    assert window() == {"at_s": wall[0]}


def test_the_waiting_line_names_the_window_once_and_again_for_the_next_one(
        fenced, wall, clock):
    said: list[str] = []
    polls = []

    def on_poll(_ticket):
        polls.append(len(said))
        wall[0] += 1
        if len(polls) == 2:
            opened()
    check_line.take(lock(), part())
    opened()
    with pytest.raises(check_line.NotFree, match="598 s more"), \
            check_line.slot(lock(), fields(), memory_mib=100, limits=lambda: WINDOW,
                            say=said.append, limit_s=2.0, on_poll=on_poll):
        pass
    assert polls == [1, 1, 2, 2]
    assert said == [WINDOW_LINE + "runs that are not whole checks may start first for "
                    "600 s more; 1 ahead of you"] * 2


#: What each way the line refuses a part says of the waiting whole check, the reason the
#: first word or two of its name: the limits, the holder's own fields, the part's and the
#: whole check's, and whether the window ends.
REFUSALS = {
    "held": ({"at_once": 1}, {}, {}, {}, False),
    "alone, the holder": ({}, {"alone": True}, {}, {}, False),
    "unknown": ({}, {"memory_mib": None}, {}, {}, False),
    "alone": ({}, {}, {"alone": True}, {}, True),
    "alone, both": ({}, {}, {"alone": True}, {"alone": True}, False),
    "own": ({}, {}, {"memory_mib": None}, {}, True),
    "own, both": ({}, {}, {"memory_mib": None}, {"memory_mib": None}, False),
    "memory": ({}, {}, {"memory_mib": 600}, {"memory_mib": 400}, True),
    "memory, the check needs too much": ({}, {}, {"memory_mib": 600},
                                         {"memory_mib": 401}, False),
    "memory, need_mib": ({"need_mib": 600}, {}, {}, {}, False),
    "memory, no figure": ({"need_mib": 600}, {}, {}, {"memory_mib": None}, False),
    "workers": ({"workers_max": 8}, {"workers": 4}, {"workers": 5}, {"workers": 4}, True),
    "workers, the check uses too many": ({"workers_max": 8}, {"workers": 4},
                                         {"workers": 5}, {"workers": 5}, False),
    "workers, no figure": ({"workers_max": 999}, {"workers": 4}, {"workers": 996}, {},
                           False),
    "disk": ({"disk_need_mib": 50}, {}, {"root": "short"}, {"cwd": "wide"}, True),
    "disk, the check's is short too": ({"disk_need_mib": 50}, {}, {"root": "short"},
                                       {"cwd": "short-too"}, False),
    "disk, the same root": ({"disk_need_mib": 50}, {}, {"root": "short"},
                            {"cwd": "short"}, False),
    "disk, no figure": ({"disk_need_mib": 50}, {}, {"root": "short"}, {}, False),
    "pressure": ({"need_mib": 100, "by_memory": True, "pressure_max": 10.0},
                 {"expect_mib": 0}, {}, {}, False),
    "floor": ({"start_free_mib": 501}, {}, {}, {}, False),
    "load": ({"start_spacing_s": ((10.0, 15.0),)}, {}, {}, {}, False),
    "spacing": ({"start_spacing_s": ((99.0, 15.0),)}, {"run_tag": TAG}, {}, {}, False),
}


@pytest.mark.parametrize("name", REFUSALS)
def test_a_refused_part_ends_the_window_only_for_what_would_not_hold_the_whole_check(
        fenced, holder, wall, monkeypatch, name):
    """Beside a lander that holds the memory, with 500 MiB available."""
    limits, holds, mine, check, ends = REFUSALS[name]
    decisions = []
    decide = check_line.decide
    monkeypatch.setattr(check_line, "decide", lambda *args, **how: decisions.append(
        decide(*args, **how)) or decisions[-1])
    started_ago(1)
    at_load(monkeypatch, 40.0)
    monkeypatch.setattr(check_line, "pressure_now", lambda: 11.0)
    monkeypatch.setattr(check_line, "disk_free_mib",
                        lambda path: 100 if Path(path).name == "wide" else 10)
    hold_as(holder, 1, "merge", run="proj-a/lander", **{"memory_mib": 100, **holds})
    opened()
    check_line.take(lock(), {**fields("proj-a/whole"), "memory_mib": 100, **check}
                    if check.get("memory_mib", 1) is not None else fields("proj-a/whole"))
    given = {**mine, **({"root": Path(mine["root"])} if "root" in mine else {})}
    said = poll_once(part(), limits=check_line.Limits(**{
        **{"at_once": 3, "need_mib": 0, "between_checks_s": 600}, **limits}),
        available=lambda: 500, **given)
    assert isinstance(said, str)
    assert [one.reason for one in decisions] == [name.partition(",")[0]]
    assert ("ended_at_s" in window()) is ends


def test_a_part_refused_beside_a_part_or_with_no_whole_check_leaves_the_window_open(
        fenced, holder, wall):
    running = hold_as(holder, 1, "precheck", memory_mib=100)
    opened()
    small = whole(memory_mib=10)
    big = {"memory_mib": 600, "available": lambda: 500}
    assert "waiting for memory" in poll_once(part(), **big)
    assert window() == {"at_s": wall[0]}
    running.stdin.close()
    running.wait(timeout=PROC_WAIT_S)

    hold_as(holder, 1, "merge", run="proj-a/lander", memory_mib=100)
    check_line.remove(small)
    assert "waiting for memory" in poll_once(part(), **big)
    assert window() == {"at_s": wall[0]}
    small = whole(memory_mib=10)
    assert "waiting for memory" in poll_once(part(), **big)
    assert window()["ended_at_s"] == wall[0]
    assert rounds_in_line()[0] == "proj-a/whole"


@pytest.mark.parametrize("declares", [True, False])
def test_a_part_by_its_own_estimate_weighs_the_whole_checks_estimate(
        fenced, holder, wall, declares):
    """A part with no peaks of its own and no memory_mib of its own (`need_mib` stands in)
    needs `need_mib`; the check's own peaks say less than its declared figure. A whole
    check that declares no memory_mib could not start beside the lander."""
    measure = check_line.system_measure()
    hold_as(holder, 1, "merge", run="proj-a/lander", memory_mib=100, expect_mib=0)
    on = check_line.Limits(at_once=3, need_mib=600, by_package=True, reserve_mib=10,
                           growth_mib=5, between_checks_s=600)
    opened()
    check_line.take(lock(), {**fields("proj-a/whole"),
                             **({"memory_mib": 600} if declares else {})})
    refused_part = {"limits": on, "available": lambda: 500,
                    "memory_mib": check_line.StandIn(600)}
    assert "waiting for memory" in poll_once(part(), **refused_part)
    assert "ended_at_s" not in window()
    for _ in range(5):
        check_line.remember_peak(lock(), "proj-a", "check", 486, measure=measure)
    assert "waiting for memory" in poll_once(part(), **refused_part)
    assert "ended_at_s" not in window()
    for _ in range(20):
        check_line.remember_peak(lock(), "proj-a", "check", 485, measure=measure)
    assert "waiting for memory" in poll_once(part(), **refused_part)
    assert ("ended_at_s" in window()) is declares


@pytest.mark.parametrize("gate", ["load", "floor"])
def test_the_gate_holds_the_parts_without_ending_the_window_and_then_they_start(
        fenced, wall, monkeypatch, gate):
    on = check_line.Limits(at_once=3, need_mib=0, between_checks_s=600,
                           start_spacing_s=SPACING, start_free_mib=1000)
    have = [999 if gate == "floor" else 10**6]
    at_load(monkeypatch, 40.0 if gate == "load" else 5.0)
    opened()
    whole()
    for _ in range(4):
        assert "waiting for" in poll_once(part(), limits=on, available=lambda: have[0])
        wall[0] += 100
    assert set(window()) == {"at_s"}
    at_load(monkeypatch, 5.0)
    have[0] = 1000
    assert WINDOW_LINE in poll_once(fields(), limits=on, available=lambda: have[0])
    assert poll_once(part(), limits=on, available=lambda: have[0]).k == 1


def test_past_the_wait_cap_a_part_starts_in_the_window_not_the_whole_check(
        fenced, wall, monkeypatch):
    on = check_line.Limits(at_once=3, need_mib=0, between_checks_s=600,
                           start_spacing_s=SPACING, load_wait_max_s=600)
    at_load(monkeypatch, 50.0)
    whole()
    opened()
    assert "machine's load" in poll_once(part(), limits=on)
    waiting_since(fields("proj-a/whole"), 700)
    assert WINDOW_LINE in poll_once(fields("proj-a/second"), limits=on)
    assert poll_once(part(), limits=on).k == 1
    assert set(window()) == {"at_s"}


def polls_of_a_whole_check(between=None, *, polls: int = 2) -> list[bool]:
    """Let a whole check wait in the window for `polls` polls, half a second apart, with
    `between` called after each but the last: whether the window was over after each."""
    over: list[bool] = []

    def on_poll(_ticket):
        over.append("ended_at_s" in window())
        if between is not None:
            between(len(over))
    with pytest.raises(check_line.NotFree), \
            check_line.slot(lock(), fields("proj-a/waits"), memory_mib=100,
                            limits=lambda: WINDOW, available=lambda: 0, on_poll=on_poll,
                            limit_s=(polls - 1) * check_line.LINE_POLL_S):
        pass
    return [*over, "ended_at_s" in window()]


def test_a_whole_check_ends_an_idle_window_at_its_second_poll_with_the_line_unchanged(
        fenced, wall, clock):
    opened()
    whole()
    assert polls_of_a_whole_check() == [False, True]


def test_the_moment_between_two_parts_of_a_run_ends_no_window(
        fenced, holder, wall, clock):
    """The run lets a place go before its next ticket is taken; each changes the line."""
    running = [hold_as(holder, 1, "precheck", memory_mib=100)]
    taken = []

    def between(poll: int) -> None:
        if poll == 1:
            running[0].stdin.close()
            running[0].wait(timeout=PROC_WAIT_S)
            check_line.remove(check_line.holder_file(lock()))
        elif poll == 2:
            taken.append(check_line.take(lock(), part(line_n=1)))
        elif poll == 4:
            check_line.remove(taken[0])
    opened()
    assert polls_of_a_whole_check(between, polls=6) == [False] * 5 + [True]


@pytest.mark.parametrize("waits, holds, over", [
    (None, None, True), (part(), None, False), (command(), None, False),
    (None, "precheck", False), (None, "hold", False), (None, "merge", True),
    (None, "no record", False)])
def test_only_a_run_the_window_is_for_keeps_it_open(
        fenced, holder, wall, clock, waits, holds, over):
    opened()
    if waits is not None:
        check_line.take(lock(), waits)
    if holds == "no record":
        place = hold(holder, 1, record=False)
    elif holds is not None:
        hold_as(holder, 1, holds, memory_mib=100)
    assert polls_of_a_whole_check() == [False, over]
    if holds == "no record":
        place.stdin.close()
        place.wait(timeout=PROC_WAIT_S)
        assert polls_of_a_whole_check() == [False, True]


def test_a_place_held_with_no_record_keeps_a_refused_part_from_ending_the_window(
        fenced, holder, wall):
    hold(holder, 1, record=False)
    opened()
    whole()
    assert "no memory_mib" in poll_once(part("proj-a/a"))
    assert "runs only alone" in poll_once(part("proj-a/a"), memory_mib=None)
    assert "ended_at_s" not in window()


@POSIX
def test_an_orphans_place_keeps_no_window_open(fenced, started, wall, clock):
    tag = a_tag()
    run = started([PY, "-c", SLEEP], tag=tag, setsid=True)
    check_line.write_holder(lock(), {**part(), "pid": -1, "created": 1.0,
                                     "memory_mib": 100, **record(run, tag=tag)})
    opened()
    assert polls_of_a_whole_check() == [False, True]
    opened()
    whole(memory_mib=10)
    assert "waiting for memory" in poll_once(part(), memory_mib=600,
                                             available=lambda: 500)
    assert "ended_at_s" in window()


# -- a lander beside pre-check parts and held commands -------------------------------------

BY_MEMORY = pytest.mark.parametrize("by_memory", [False, True], ids=["places", "by-memory"])


def lander_limits(at_once: int, *, by_memory: bool, **more) -> check_line.Limits:
    return check_line.Limits(**{"at_once": 1 if by_memory else at_once, "need_mib": 9728,
                                "by_memory": by_memory, **more})


def lander() -> dict:
    return {**fields("proj-a/lander"), "step": "merge"}


@BY_MEMORY
@pytest.mark.parametrize("wait", [True, False])
@pytest.mark.parametrize("steps, k", [(("precheck",), 2), (("hold",), 2),
                                      (("precheck", "precheck"), 3)])
def test_a_lander_takes_the_lowest_place_no_run_holds_and_reads_nothing(
        fenced, holder, monkeypatch, by_memory, wait, steps, k):
    for name in ("load_now", "pressure_now", "disk_free_mib"):
        monkeypatch.setattr(check_line, name, never)
    for at, step in enumerate(steps, start=1):
        hold_as(holder, at, step, name="static")
    on = lander_limits(2, by_memory=by_memory, pressure_max=10.0, disk_need_mib=5,
                       workers_max=1, start_spacing_s=SPACING, start_free_mib=10**9)
    before = started_ago(1)
    with check_line.slot(lock(), lander(), memory_mib=7296, workers=8, limits=lambda: on,
                         first=True, wait=wait, available=never) as taken:
        assert (taken.k, taken.decision.reason) == (k, "alone")
    assert check_line.last_start_file(lock()).read_text(encoding="utf-8") == before


@BY_MEMORY
def test_a_lander_beside_a_whole_check_reads_the_real_memory_and_no_parts_room(
        fenced, holder, by_memory):
    hold(holder, 1, memory_mib=7168)
    check_line.holder_file(lock()).write_text(json.dumps({
        **check_line.read_holder(lock()), "expect_mib": 8000, "use_mib": 6000,
        "workers": 8}), encoding="utf-8")
    for k in (2, 3):
        hold_as(holder, k, "precheck", expect_mib=9728, use_mib=0, workers=4)
    on = lander_limits(3, by_memory=by_memory, workers_max=16, reserve_growth=True)

    def take(have):
        return take_as(lander(), limits=on, available=lambda: have, memory_mib=7296,
                       workers=8, first=True)
    assert take(9728 + 2000).k == 4
    with pytest.raises(check_line.NotFree) as caught:
        take(9728 + 1999)
    assert "11.5G available, 2.0G kept for the running checks to grow" in caught.value.words
    assert "held by proj-a/other B1 for" in caught.value.words
    assert "proj-a/parts" not in caught.value.words


@BY_MEMORY
@POSIX
def test_a_part_left_running_by_a_job_that_died_holds_no_lander(fenced, started, by_memory):
    tag = a_tag()
    run = started([PY, "-c", SLEEP], tag=tag, setsid=True)
    check_line.write_holder(lock(), {**part(), "pid": -1, "created": 1.0,
                                     "memory_mib": 7168, "expect_mib": 9728,
                                     "measure": check_line.system_measure(),
                                     **record(run, tag=tag)})
    on = lander_limits(2, by_memory=by_memory, reserve_growth=True)
    assert take_as(lander(), limits=on, available=never, first=True).k == 2
    assert refused_as(fields(), limits=on, available=lambda: 2 * 9728 - 1, memory_mib=7168)
    found = take_as(fields(), limits=on, available=lambda: 2 * 9728, memory_mib=7168)
    assert (found.k, found.decision.held[0].orphan) == (2, True)


def test_a_lander_waits_for_the_whole_check_and_names_it_alone(fenced, holder, monkeypatch):
    monkeypatch.setattr(check_line, "LINE_POLL_S", 0.01)
    other = hold(holder, 1, memory_mib=7168)
    hold_as(holder, 2, "precheck")
    waiter = Waiter(Reader(at_once=1, need_mib=0), named=lander(), first=True)
    try:
        waiter.polls(3)
        assert waiter.said == ["waiting for the check lock: 1 of 1 held (proj-a/other B1 for "
                               "0 min); 0 ahead of you"]
        waiter.reader.set(at_once=2, need_mib=20000)
        waiter.polls(3)
        assert waiter.said[-1].startswith(
            "check lock 3, above check_lock.at_once 2, is free; waiting for memory: ")
        other.stdin.close()
        wait_for(lambda: waiter.taken or waiter.failed, PROC_WAIT_S, what="the place")
        assert (waiter.taken.k, waiter.failed) == (1, None)
    finally:
        waiter.end()


def test_a_lander_above_at_once_says_so(fenced, holder, monkeypatch):
    monkeypatch.setattr(check_line, "LINE_POLL_S", 0.01)
    hold_as(holder, 1, "precheck")
    ahead = check_line.take(lock(), {**lander(), "first": True})
    waiter = Waiter(Reader(at_once=1, need_mib=0), named=lander(), first=True)
    try:
        waiter.polls(3)
        assert waiter.said == ["waiting for the check lock: 0 of 1 held; 1 ahead of you"]
        check_line.remove(ahead)
        wait_for(lambda: waiter.taken or waiter.failed, PROC_WAIT_S, what="the place")
        assert waiter.taken.k == 2
        assert waiter.said[-1].startswith("got check lock 2, above check_lock.at_once 1, "
                                          "after ")
    finally:
        waiter.end()


def test_a_lander_with_no_wait_passes_a_waiting_part_but_not_a_waiting_lander(fenced):
    check_line.take(lock(), part())
    on = check_line.Limits(at_once=1, need_mib=0)
    assert take_as(lander(), limits=on, first=True).k == 1
    check_line.take(lock(), {**lander(), "first": True})
    assert refused_as(lander(), limits=on, first=True).endswith("; 1 waiting")


@pytest.mark.parametrize("named", [part(), command()], ids=["part", "command"])
@pytest.mark.parametrize("k", [1, 2])
def test_a_part_and_a_held_command_count_a_lander_like_a_whole_check(
        fenced, holder, named, k):
    hold_as(holder, k, "merge", run="proj-a/lander", memory_mib=7296, expect_mib=9000,
            use_mib=4000, workers=8)
    on = lander_limits(1, by_memory=True, workers_max=16)

    def take(have, workers=8):
        return take_as(named, limits=on, available=lambda: have, memory_mib=7168,
                       workers=workers)
    assert take(9728 + 5000).decision.reserved_mib == 5000
    with pytest.raises(check_line.NotFree, match="4.9G kept for the running checks"):
        take(9728 + 4999)
    with pytest.raises(check_line.NotFree, match="test workers 8 of 16 in use, yours 9"):
        take(10**6, workers=9)
    fixed = lander_limits(1, by_memory=False)
    assert "proj-a/lander B1" in refused_as(named, limits=fixed, memory_mib=7168)


def test_a_held_command_is_named_by_its_name(fenced, holder):
    hold_as(holder, 1, "hold", name="static")
    words = refused(at_once=1)
    assert "held by pid " in words and "(hold static, for 0 min)" in words
    assert check_line.Held(1, check_line.read_holder(lock())).name == "hold static"


# -- the pass: a whole check that fits starts ahead of tickets waiting on their own figures

PASS = check_line.Limits(at_once=3, need_mib=0)


def big(name: str = "proj-a/big", *, waiting_on: str | None = "memory",
        memory_mib: int = 8000, **more) -> Path:
    """A ticket ahead in line, of this live process, whose last decision was
    `waiting_on` (none written for None)."""
    return check_line.take(lock(), {**fields(name), "memory_mib": memory_mib, **more,
                                    **({} if waiting_on is None
                                       else {check_line.WAITING_ON: waiting_on})})


def stamp_ago(seconds_ago: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - seconds_ago))


def rewrite(path: Path, **more) -> None:
    """Add `more` to the ticket at `path`."""
    record = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps({**record, **more}), encoding="utf-8")


def poll_seen(named: dict, **options) -> tuple[check_line.Taken | str, dict]:
    """One poll of a run that waits in line (`poll_once`): the place it took or its
    words, and its own ticket as it stood once it had decided at that poll."""
    tag = uuid.uuid4().hex
    seen: dict = {}

    def say(_line: str) -> None:
        for one in check_line.tickets(lock()):
            if one.fields.get("run_tag") == tag:
                seen.update(one.fields)
    return poll_once(named, tag=tag, say=say, **options), seen


def small(**options) -> tuple[check_line.Taken | str, dict]:
    """One poll of a small whole check, 500 MiB, of another run."""
    return poll_seen(fields("proj-a/small"), **{"memory_mib": 500, "limits": PASS,
                                                "available": lambda: 2000, **options})


def passes(reason, monkeypatch, tmp_path) -> dict:
    """Set the line up so that the big ticket ahead really waits on `reason` and a small
    whole check fits: the small check's options."""
    if reason == "workers":
        monkeypatch.setattr(check_line, "cpu_count", lambda: 4)
        big(waiting_on="workers", memory_mib=100, workers=8)
        return {"limits": check_line.Limits(at_once=3, need_mib=0, workers_max=8),
                "workers": 2, "available": plenty}
    if reason == "disk":
        monkeypatch.setattr(check_line, "disk_free_mib",
                            lambda path: 10 if "big" in Path(path).name else 10**6)
        big(waiting_on="disk", memory_mib=100, cwd=str(tmp_path / "big"))
        return {"limits": check_line.Limits(at_once=3, need_mib=0, disk_need_mib=1000),
                "root": tmp_path / "small", "available": plenty}
    if reason == "pressure":
        monkeypatch.setattr(check_line, "pressure_now", lambda: 10.0)
        big(waiting_on="pressure")
        return {"limits": check_line.Limits(at_once=1, need_mib=1, by_memory=True,
                                            by_package=True, pressure_max=50.0),
                "available": lambda: 2000}
    big(waiting_on=reason)
    return {}


@pytest.mark.parametrize("reason", ["memory", "workers", "disk", "pressure"])
def test_a_small_whole_check_starts_while_a_big_one_ahead_waits_on_its_own_figures(
        fenced, holder, monkeypatch, tmp_path, reason):
    hold(holder, 1, memory_mib=1000)
    taken, _seen = small(**passes(reason, monkeypatch, tmp_path))
    assert isinstance(taken, check_line.Taken) and taken.k == 2
    assert taken.decision.reason == "beside"
    [passed] = check_line.tickets(lock())
    assert passed.fields[write.ROUND] == "proj-a/big"


@pytest.mark.parametrize("reason", [
    "held", "alone", "own", "unknown", "floor", "load", "spacing", "window", "order",
    None, "hungry"])
def test_a_ticket_waiting_on_anything_else_is_not_passed(fenced, holder, reason):
    hold(holder, 1, memory_mib=1000)
    big(waiting_on=reason)
    words, seen = small()
    assert isinstance(words, str) and words.endswith("; 1 ahead of you")
    assert seen[check_line.WAITING_ON] == "order"


def test_a_lander_ahead_is_not_passed(fenced, holder):
    hold(holder, 1, memory_mib=1000)
    big(first=True)
    words, seen = small()
    assert isinstance(words, str) and seen[check_line.WAITING_ON] == "order"


@pytest.mark.parametrize("second, passed", [("memory", True), ("order", False),
                                            ("workers", True), (None, False)])
def test_every_ticket_ahead_must_be_passable_not_only_the_first(fenced, holder, second,
                                                                 passed):
    hold(holder, 1, memory_mib=1000)
    big("proj-a/big")
    big("proj-a/bigger", waiting_on=second, memory_mib=9000)
    taken, _seen = small()
    assert isinstance(taken, check_line.Taken) is passed


def test_the_first_decides_first_and_starts_at_its_own_poll(fenced, holder):
    """Room for either, not both: the passer yields; the first takes the place."""
    hold(holder, 1, memory_mib=1000)
    ahead = big(memory_mib=900)
    words, seen = small()
    assert isinstance(words, str) and seen[check_line.WAITING_ON] == "order"
    assert "while waiting for the check lock: 1 of 3 held" in words
    check_line.remove(ahead)
    taken = poll_once(fields("proj-a/big"), limits=PASS, memory_mib=900,
                      available=lambda: 2000)
    assert taken.k == 2


def test_with_room_for_the_small_one_alone_the_passer_starts(fenced, holder):
    hold(holder, 1, memory_mib=1000)
    big(memory_mib=1100)
    taken, _seen = small()
    assert taken.k == 2


def test_the_firsts_figure_is_read_again_at_each_poll(fenced, holder):
    """A peak recorded meanwhile lowers the first's need: then it decides first."""
    on = check_line.Limits(at_once=3, need_mib=1, by_package=True)
    hold(holder, 1, memory_mib=1000)
    big(repo="proj-b")
    taken, _seen = small(limits=on)
    assert taken.k == 2
    for _ in range(5):
        check_line.remember_peak(lock(), "proj-b", "check", 1500,
                                 measure=check_line.system_measure())
    words, seen = small(limits=on)
    assert isinstance(words, str) and seen[check_line.WAITING_ON] == "order"


def test_one_poll_reads_the_memory_pressure_and_load_once_and_the_disk_once_per_root(
        fenced, holder, monkeypatch, tmp_path):
    reads = {"available": 0, "pressure": 0, "load": 0}
    disks: list[str] = []

    def count(name, value):
        def read(*_args):
            reads[name] += 1
            return value
        return read
    monkeypatch.setattr(check_line, "pressure_now", count("pressure", 10.0))
    monkeypatch.setattr(check_line, "load_now", count("load", 1.0))
    monkeypatch.setattr(check_line, "disk_free_mib",
                        lambda path: disks.append(Path(path).name) or 10**6)
    on = check_line.Limits(at_once=1, need_mib=1, by_memory=True, by_package=True,
                           pressure_max=50.0, start_spacing_s=((100.0, 0.0),),
                           disk_need_mib=10)
    hold(holder, 1, memory_mib=1000)
    big("proj-a/big", cwd=str(tmp_path / "theirs"))
    big("proj-a/bigger", memory_mib=9000, cwd=str(tmp_path / "theirs"))
    taken, _seen = small(limits=on, root=tmp_path / "mine",
                         available=count("available", 2000))
    assert taken.k == 2
    assert reads == {"available": 1, "pressure": 1, "load": 1}
    assert sorted(disks) == ["mine", "theirs"]


@pytest.mark.parametrize("named", [part(), {**fields(), "step": "precheck"}, command()],
                         ids=["part", "pre-check", "command"])
def test_parts_plain_pre_checks_and_held_commands_never_pass(fenced, holder, named):
    hold(holder, 1, memory_mib=1000)
    big()
    words, seen = poll_seen(named, memory_mib=500, limits=PASS, available=lambda: 2000)
    assert isinstance(words, str) and seen[check_line.WAITING_ON] == "order"


@pytest.mark.parametrize("named", [part(), {**fields(), "step": "precheck"}, command()],
                         ids=["part", "pre-check", "command"])
def test_a_whole_check_passes_a_part_first_in_line_waiting_on_its_own_figures(
        fenced, holder, named):
    hold(holder, 1, memory_mib=1000)
    check_line.take(lock(), {**named, "memory_mib": 8000, check_line.WAITING_ON: "memory"})
    taken, _seen = small()
    assert taken.k == 2


BEHIND = pytest.mark.parametrize(
    "behind", [part(), {**fields("proj-a/parts"), "step": "precheck"}, command()],
    ids=["part", "pre-check", "command"])


def in_turn(behind: dict, **more) -> Path:
    """A ticket of a run that never passes, held at its last poll by its turn alone."""
    return check_line.take(lock(), {**behind, "memory_mib": 100,
                                    check_line.WAITING_ON: "order", **more})


@BEHIND
def test_a_small_whole_check_passes_a_big_one_and_a_run_behind_it_that_never_tries(
        fenced, holder, monkeypatch, behind):
    """The run behind the big check is a real waiter, which writes `order` itself: the
    small check starts, and the run keeps its place and starts once it is first."""
    monkeypatch.setattr(check_line, "LINE_POLL_S", 0.01)
    hold(holder, 1, memory_mib=1000)
    ahead = big()
    waiter = Waiter(Reader(at_once=3, need_mib=0), memory_mib=100,
                    available=lambda: 2000, named=behind)

    def reasons() -> list:
        return [one.fields.get(check_line.WAITING_ON) for one in check_line.tickets(lock())]
    try:
        wait_for(lambda: reasons() == ["memory", "order"] or waiter.failed, PROC_WAIT_S,
                 what="the reason of the run behind it")
        taken, _seen = small()
        assert isinstance(taken, check_line.Taken) and taken.k == 2
        assert (reasons(), waiter.taken) == (["memory", "order"], None)
        check_line.remove(ahead)
        wait_for(lambda: waiter.taken or waiter.failed, PROC_WAIT_S, what="the place")
        assert waiter.failed is None and waiter.taken.k == 2
    finally:
        waiter.end()


@BEHIND
def test_the_passer_decides_for_the_big_one_and_not_for_the_run_in_turn_behind_it(
        fenced, holder, behind):
    """The run behind would fit now and holds nothing back; the big one that fits does."""
    hold(holder, 1, memory_mib=1000)
    ahead = big()
    in_turn(behind)
    taken, _seen = small()
    assert isinstance(taken, check_line.Taken)
    rewrite(ahead, memory_mib=900)
    words, seen = small()
    assert isinstance(words, str) and seen[check_line.WAITING_ON] == "order"


@BEHIND
def test_a_run_whose_turn_has_come_since_its_last_poll_is_not_passed(fenced, holder, behind):
    """First in line with `order` still written, it decides at its own next poll."""
    hold(holder, 1, memory_mib=1000)
    in_turn(behind)
    big()
    words, seen = small()
    assert isinstance(words, str) and seen[check_line.WAITING_ON] == "order"


@BEHIND
@pytest.mark.parametrize("fits", [False, True])
def test_a_run_first_in_line_and_refused_on_its_own_figures_still_decides_first(
        fenced, holder, behind, fits):
    hold(holder, 1, memory_mib=1000)
    in_turn(behind, memory_mib=900 if fits else 8000, **{check_line.WAITING_ON: "memory"})
    in_turn(part("proj-b/parts"))
    taken, seen = small()
    assert isinstance(taken, check_line.Taken) is not fits
    if fits:
        assert seen[check_line.WAITING_ON] == "order"


@BEHIND
@pytest.mark.parametrize("theirs", ["held", "alone", "window", "order", None])
def test_a_run_in_turn_behind_one_that_cant_be_passed_is_not_passed(
        fenced, holder, behind, theirs):
    hold(holder, 1, memory_mib=1000)
    big(waiting_on=theirs)
    in_turn(behind)
    words, seen = small()
    assert isinstance(words, str) and seen[check_line.WAITING_ON] == "order"


@pytest.mark.parametrize("pass_max_s, waited_s, passed", [
    (0, 10**6, True), (60, 10, True), (60, 120, False), (60, None, False)])
@BEHIND
def test_pass_max_s_counts_for_a_run_in_turn_too(
        fenced, holder, behind, pass_max_s, waited_s, passed):
    hold(holder, 1, memory_mib=1000)
    big()
    rewrite(in_turn(behind), since="never" if waited_s is None else stamp_ago(waited_s))
    taken, _seen = small(limits=check_line.Limits(at_once=3, need_mib=0,
                                                  pass_max_s=pass_max_s))
    assert isinstance(taken, check_line.Taken) is passed


@BEHIND
@pytest.mark.parametrize("first", [False, True])
def test_a_run_in_turn_put_first_is_not_passed(fenced, holder, behind, first):
    hold(holder, 1, memory_mib=1000)
    big(**({"first": True} if first else {}))
    in_turn(behind, **({"first": True} if first else {}))
    taken, _seen = small()
    assert isinstance(taken, check_line.Taken) is not first


@pytest.mark.parametrize("pass_max_s, waited_s, passed", [
    (0, 10**6, True), (60, 10, True), (60, 120, False), (60, None, False)])
def test_past_pass_max_s_nothing_passes_a_ticket_counted_from_its_own_since(
        fenced, holder, pass_max_s, waited_s, passed):
    hold(holder, 1, memory_mib=1000)
    ahead = big()
    rewrite(ahead, since="never" if waited_s is None else stamp_ago(waited_s))
    taken, _seen = small(limits=check_line.Limits(at_once=3, need_mib=0,
                                                  pass_max_s=pass_max_s))
    assert isinstance(taken, check_line.Taken) is passed


@pytest.mark.parametrize("on", [
    check_line.Limits(at_once=3, need_mib=0, passing=False),
    check_line.Limits(at_once=1, need_mib=0, by_memory=False)], ids=["pass off", "one"])
def test_with_pass_off_or_one_place_the_line_keeps_its_order(fenced, holder, on):
    hold(holder, 1, memory_mib=1000)
    big()
    words, seen = small(limits=on)
    assert isinstance(words, str) and seen[check_line.WAITING_ON] == "order"


def test_a_whole_check_the_window_holds_tries_nothing_and_writes_window(
        fenced, holder, wall, monkeypatch):
    hold(holder, 1, memory_mib=1000)
    opened()
    big()
    monkeypatch.setattr(check_line, "_try", never)
    words, seen = small(limits=WINDOW)
    assert WINDOW_LINE in words and seen[check_line.WAITING_ON] == "window"


@pytest.mark.parametrize("theirs, passed", [("memory", True), ("order", False)])
def test_a_raised_whole_check_follows_the_pass_in_the_window(fenced, holder, wall, theirs,
                                                             passed):
    hold(holder, 1, memory_mib=1000)
    opened()
    check_line.take(lock(), part(priority=0))
    big(waiting_on=theirs, priority=1)
    taken, seen = poll_seen({**fields("proj-a/small"), "priority": 1}, memory_mib=500,
                            limits=WINDOW, available=lambda: 2000)
    assert isinstance(taken, check_line.Taken) is passed
    if not passed:
        assert seen[check_line.WAITING_ON] == "order"


def test_the_gate_holds_a_passer_too(fenced, holder):
    hold(holder, 1, memory_mib=1000)
    big()
    words, seen = small(limits=check_line.Limits(at_once=3, need_mib=0,
                                                 start_free_mib=3000))
    assert "any start needs 2.9G" in words and seen[check_line.WAITING_ON] == "floor"


@pytest.mark.parametrize("big_fits", [False, True])
def test_a_passers_load_wait_is_its_own_and_the_firsts_is_every_tickets(
        fenced, holder, monkeypatch, big_fits):
    """`load_wait_max_s` lets the first in line start whatever the load once any ticket
    has waited that long; a passer counts only its own wait."""
    at_load(monkeypatch, 50.0)
    hold(holder, 1, memory_mib=1000)
    ahead = big(memory_mib=900 if big_fits else 8000)
    rewrite(ahead, since=stamp_ago(7200))
    on = check_line.Limits(at_once=3, need_mib=0, start_spacing_s=SPACING,
                           load_wait_max_s=60)
    words, seen = small(limits=on)
    assert isinstance(words, str)
    assert seen[check_line.WAITING_ON] == ("order" if big_fits else "load")


def test_a_passer_that_has_waited_long_itself_starts_whatever_the_load(
        fenced, holder, monkeypatch):
    at_load(monkeypatch, 50.0)
    hold(holder, 1, memory_mib=1000)
    big()
    mine = check_line.take(lock(), {**fields("proj-a/small"), "memory_mib": 500,
                                    "lanes": ["far"]})
    on = check_line.Limits(at_once=3, need_mib=0, start_spacing_s=SPACING,
                           load_wait_max_s=60)
    with pytest.raises(check_line.NotFree, match="waiting for the machine's load"):
        with check_line.coordinated_place(lock(), mine, fields("proj-a/small"),
                                          memory_mib=500, limits=lambda: on,
                                          available=lambda: 2000):
            pass
    assert check_line.ticket_at(mine).fields[check_line.WAITING_ON] == "load"
    rewrite(mine, since=stamp_ago(7200))
    with check_line.coordinated_place(lock(), mine, fields("proj-a/small"), memory_mib=500,
                                      limits=lambda: on, available=lambda: 2000) as taken:
        assert taken.k == 2


def test_waiting_on_is_written_kept_and_renewed_and_never_reaches_the_holder_record(
        fenced, holder, monkeypatch):
    monkeypatch.setattr(check_line, "LINE_POLL_S", 0.01)
    stamps = iter(f"2026-01-01T00:{n // 60:02d}:{n % 60:02d}Z" for n in range(3600))
    monkeypatch.setattr(check_line.log, "stamp", lambda: next(stamps))
    other = hold(holder, 1, memory_mib=7168)
    have = [12000]
    reader = Reader(at_once=2, need_mib=0)
    waiter = Waiter(reader, available=lambda: have[0])

    def mine() -> dict:
        return next(one.fields for one in check_line.tickets(lock())
                    if one.fields.get(write.ROUND) == "proj-a/mine")
    try:
        waiter.polls(3)
        first = mine()
        assert first[check_line.WAITING_ON] == "memory"
        waiter.polls(5)
        assert mine()[check_line.WAITING_SINCE] == first[check_line.WAITING_SINCE]
        check_line.prioritize(lock(), "proj-a/mine", "B1", by="lead")
        monkeypatch.setattr(check_line, "cpu_count", lambda: 4)
        reader.set(workers_max=4)
        waiter.polls(2)  # a poll begun on the old figures ends before the memory is free
        have[0] = 10**6
        waiter.polls(3)
        now = mine()
        assert now[check_line.WAITING_ON] == "workers"
        assert now[check_line.WAITING_SINCE] != first[check_line.WAITING_SINCE]
        assert (now["priority"], now["priority_by"]) == (1, "lead")
        reader.set(workers_max=0)
        wait_for(lambda: waiter.taken or waiter.failed, PROC_WAIT_S, what="the place")
        assert waiter.failed is None
        record = check_line.holder(waiter.taken.path)
        assert check_line.WAITING_ON not in record
        assert check_line.WAITING_SINCE not in record
    finally:
        waiter.end()
        other.stdin.close()


def test_a_waiting_reason_written_is_no_progress_to_the_stall_clock(fenced):
    ticket = check_line.take(lock(), fields())
    live = frozenset(one.n for one in check_line.tickets(lock()))
    before = check_line._shared_state(lock(), live, 2)
    with check_line.changing(lock()):
        check_line._note_waiting(ticket, "memory")
    assert check_line.ticket_at(ticket).fields[check_line.WAITING_ON] == "memory"
    assert check_line._shared_state(lock(), live, 2) == before


def test_a_refused_waiting_write_does_not_end_the_wait(fenced, monkeypatch):
    ticket = check_line.take(lock(), fields())

    def refuse(*_args, **_kwargs):
        raise PermissionError(13, "The process cannot access the file")
    monkeypatch.setattr(check_line, "REMOVE_RETRY_S", 0.0)
    monkeypatch.setattr(check_line.files, "atomic_write", refuse)
    with check_line.changing(lock()):
        check_line._note_waiting(ticket, "memory")
    assert check_line.WAITING_ON not in check_line.ticket_at(ticket).fields


# -- a signal while the line's lock is taken or let go -------------------------------------

@contextmanager
def handled(signum: int, handler):
    """`handler` as the handler of `signum` while the block runs."""
    before = signal.signal(signum, handler)
    try:
        yield
    finally:
        signal.signal(signum, signal.SIG_DFL if before is None else before)


class Asked(BaseException):
    """What a handler of the test's own raises."""


def raises_asked(_signum, _frame):
    raise Asked


@pytest.mark.parametrize("signum, handler, ends", [
    (signal.SIGINT, signal.default_int_handler, KeyboardInterrupt),
    (signal.SIGTERM, raises_asked, Asked)], ids=["a plain Ctrl-C", "a handler of its own"])
def test_a_signal_at_any_line_of_a_change_leaves_the_lines_lock_free(signum, handler, ends):
    """The signal is sent at the n-th line run in `changing` (its context manager's entry
    and exit and the core lock it takes included), for every n: it is raised, once, and
    the line's lock is left free, so a second change in the same thread works, puts the
    handler back, and `leave` removes a ticket. Another signal's handler still gets its
    signal at once, and is itself again after the second change."""
    import contextlib

    from moxi import files

    path = lock()
    ticket = check_line.take(path, fields())
    watched = {os.path.normcase(os.path.abspath(one))
               for one in (check_line.__file__, contextlib.__file__, files.__file__)}
    other = signal.SIGTERM if signum == signal.SIGINT else signal.SIGINT
    heard: list = []

    def hears(got, _frame):
        heard.append(got)

    n = 0
    while True:
        n += 1
        fired: list = []
        raised = 0

        def local(frame, event, _arg, fired=fired, n=n):
            if event == "line" and not fired:
                local.seen += 1
                if local.seen == n:
                    fired.append((frame.f_code.co_name, frame.f_lineno))
                    signal.raise_signal(signum)
            return local

        local.seen = 0

        def tracer(frame, _event, _arg, local=local):
            name = os.path.normcase(os.path.abspath(frame.f_code.co_filename))
            return local if name in watched else None

        with handled(signum, handler), handled(other, hears):
            sys.settrace(tracer)
            try:
                with check_line.changing(path):
                    pass
            except ends:
                raised += 1
            finally:
                sys.settrace(None)
            assert raised == len(fired), (n, fired)
            assert check_line._line_thread is None and \
                not check_line._LINE_GATE.locked(), (n, fired)
            signal.raise_signal(other)
            assert heard == [other], (n, fired)
            heard.clear()
            with check_line.changing(path):
                pass
            assert signal.getsignal(signum) is handler, (n, fired)
            assert signal.getsignal(other) is hears, (n, fired)
        if not fired:
            break
    assert n > 10
    check_line.leave(path, ticket)
    assert not ticket.exists()


def test_a_signal_ends_a_wait_for_the_lines_lock_and_a_second_one_is_dropped(monkeypatch):
    """Two that come while the gate is tried: the first ends the wait, and the change that
    cleans up after it isn't cut short by the other."""
    path = lock()
    ticket = check_line.take(path, fields())
    gate = check_line._LINE_GATE

    class Taken:
        def acquire(self, timeout):
            signal.raise_signal(signal.SIGINT)
            signal.raise_signal(signal.SIGINT)
            return False

    with handled(signal.SIGINT, signal.default_int_handler):
        monkeypatch.setattr(check_line, "_LINE_GATE", Taken())
        with pytest.raises(KeyboardInterrupt):
            check_line.leave(path, ticket)
        assert ticket.exists()
        monkeypatch.setattr(check_line, "_LINE_GATE", gate)
        check_line.leave(path, ticket)
    assert not ticket.exists()
