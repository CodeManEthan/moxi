"""The number of checks by memory (`check_lock.by_memory`), the test-worker budget
(`check_lock.workers_max`), a run that must run alone (`alone`), the free disk
(`check_lock.disk_need_mib`) and the memory pressure limit (the core memory gate's
reading against the core's `memory_gate.psi_some_avg60_max`): open places, the memory
rule over every held check's expected peak, the budget with a run that declares no
workers counted as every logical CPU, one reading per poll, the lines, `places_held`, and
each read again at each poll. Every lock is in the test's own state folder; the memory
reading, the CPU count, the free disk and the pressure reading are injected."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from contextlib import ExitStack

import pytest
from moxi import config, memgate, proc
from moxi_dev.testing import PROC_WAIT_S, wait_for
from test_check_estimate import learned, picking
from test_check_slots import fields, lock, never, plenty

from moxi_rounds import check_line, checking, settings, write

#: A run's own need by its pick: a 2400 MiB estimate plus both headroom figures, 11104 MiB.
NEED = check_line.Need(2400, 4096, 4608)


def place(k: int, *, expect_mib: int, use_mib: int | None = None,
          workers: int | None = None, orphan: bool = False) -> check_line.Held:
    """A held place whose run declares 7168 MiB, with what its record says it is
    expected to reach, uses now, and its test workers."""
    record = {write.ROUND: f"r{k}", "stage": "B1", "memory_mib": 7168, "expect_mib": expect_mib,
              "measure": check_line.system_measure(),
              **({} if use_mib is None else {"use_mib": use_mib}),
              **({} if workers is None else {"workers": workers})}
    return check_line.Held(k, record, orphan=orphan)


def by_memory(held, available, **figures) -> check_line.Decision:
    """`decide` with `by_memory` on, `at_once` 1 (not read) and the run's own need
    `NEED`, every free place above the held ones offered."""
    taken = {one.k for one in held}
    free = [k for k in range(1, len(held) + 2) if k not in taken]
    return check_line.decide(7168, held, free, at_once=1, need_mib=14336,
                             available=available, own_need=NEED, by_memory=True,
                             **figures)


# -- the memory rule ---------------------------------------------------------------------

@pytest.mark.parametrize("held", [
    [place(1, expect_mib=8192, use_mib=2000), place(2, expect_mib=3072, use_mib=3072)],
    [place(1, expect_mib=8192), place(2, expect_mib=3072, use_mib=1000)],
    [place(1, expect_mib=8192, use_mib=6000), place(2, expect_mib=3072, use_mib=500),
     place(3, expect_mib=5000, use_mib=5000)],
    [place(1, expect_mib=3072), place(2, expect_mib=3072), place(3, expect_mib=3072)],
], ids=["two-growing", "two-one-fresh", "three-mixed", "three-fresh"])
def test_the_memory_rule_is_the_sum_of_expected_peaks(held):
    uses = sum(one.use_mib or 0 for one in held)
    line = sum(one.expect_mib for one in held) + NEED.mib - uses

    found = by_memory(held, lambda: line)
    assert (found.k, found.reason) == (len(held) + 1, "beside")
    assert line + uses == sum(one.expect_mib for one in held) + NEED.mib
    assert found.reserved_mib == sum(one.expect_mib - (one.use_mib or 0) for one in held)

    short = by_memory(held, lambda: line - 1)
    assert (short.k, short.reason) == (None, "memory")
    assert (short.available_mib, short.need_mib) == (line - 1, NEED.mib)


def test_a_holder_above_its_expect_keeps_nothing():
    held = [place(1, expect_mib=3072, use_mib=5000), place(2, expect_mib=4096, use_mib=1000)]

    assert by_memory(held, lambda: NEED.mib + 3096).reason == "beside"
    assert by_memory(held, lambda: NEED.mib + 3095).reason == "memory"
    assert by_memory(held, lambda: NEED.mib + 3096).reserved_mib == 3096


def test_by_memory_takes_the_lowest_free_place_of_any_number_whatever_at_once_says():
    held = [place(1, expect_mib=1024), place(3, expect_mib=1024), place(4, expect_mib=1024)]

    found = check_line.decide(7168, held, [2, 5], at_once=2, need_mib=14336,
                              available=plenty, own_need=NEED, by_memory=True)
    assert (found.k, found.reason) == (2, "beside")


def test_by_memory_with_no_estimate_needs_need_mib_and_keeps_room_for_growth():
    found = check_line.decide(7168, [place(1, expect_mib=5000, use_mib=1000)], [2],
                              at_once=1, need_mib=14336, available=lambda: 18335,
                              by_memory=True)
    assert (found.reason, found.need_mib, found.reserved_mib) == ("memory", 14336, 4000)


def test_a_lone_run_reads_nothing_with_by_memory(fenced, monkeypatch):
    found = check_line.decide(None, [], [1, 2], at_once=1, need_mib=14336, available=never,
                              own_need=NEED, by_memory=True, workers_max=16,
                              own_workers=None, cpus=never)
    assert (found.k, found.reason) == (1, "alone")

    monkeypatch.setattr(check_line, "cpu_count", never)
    figures = check_line.Limits(at_once=1, need_mib=14336, by_memory=True, workers_max=16)
    with check_line.slot(lock(), fields(), limits=lambda: figures, wait=False,
                         available=never) as taken:
        assert (taken.k, taken.decision.reason) == (1, "alone")
        assert checking.lock_fields(taken) == {"check_lock": 1}


# -- the test-worker budget -----------------------------------------------------------

@pytest.mark.parametrize("memory", [True, False], ids=["by-memory", "at-once"])
@pytest.mark.parametrize("held, own, admitted", [
    ([8], 8, True),
    ([8], 9, False),
    ([8, 8], 1, False),
    ([None], 1, False),
    ([None], None, False),
    ([4], None, False),
], ids=["fits", "one-over", "two-full", "undeclared-held", "both-undeclared",
        "undeclared-own"])
def test_the_worker_budget_holds_a_run_and_counts_an_undeclared_one_as_every_cpu(
        memory, held, own, admitted):
    holders = [place(k, expect_mib=1024, workers=workers)
               for k, workers in enumerate(held, 1)]
    found = check_line.decide(7168, holders, [len(held) + 1], at_once=3, need_mib=4096,
                              available=plenty, by_memory=memory, workers_max=16,
                              own_workers=own, cpus=lambda: 16)
    assert found.reason == ("beside" if admitted else "workers")
    every = [16 if one is None else one for one in held]
    assert (found.workers, found.workers_held, found.workers_max) == (
        16 if own is None else own, sum(every), 16)


def test_the_cpu_count_is_read_only_for_a_run_or_place_that_declares_no_workers():
    found = check_line.decide(7168, [place(1, expect_mib=1024, workers=8)], [2], at_once=2,
                              need_mib=4096, available=plenty, workers_max=16,
                              own_workers=8, cpus=never)
    assert found.reason == "beside"


def test_the_worker_budget_is_read_from_the_settings_with_by_memory_off(
        fenced, write_config, holder):
    write_config("[check_lock]\nat_once = 3\nneed_mib = 4096\nworkers_max = 16\n")
    from moxi_rounds import settings

    limits = checking.LockLimits(settings.load())
    assert (limits().by_memory, limits().workers_max) == (False, 16)
    hold_place(holder, 1, workers=8)
    hold_place(holder, 2, workers=8)

    with pytest.raises(check_line.NotFree) as caught, check_line.slot(
            lock(), fields(), memory_mib=7168, workers=8, limits=limits, wait=False,
            available=plenty):
        pass
    assert caught.value.words.endswith("; test workers 16 of 16 in use, yours 8")


def hold_place(holder, k: int, *, workers: int | None = None, memory_mib: int = 7168,
               expect_mib: int | None = None, use_mib: int | None = None,
               name: str = "proj-a/other", alone: bool = False):
    """A real process holding place `k`, with a holder record naming it, its
    `memory_mib`, its `workers`, `expect_mib` and `use_mib` when given, and `alone` when
    its run must run alone."""
    path = check_line.slot_path(lock(), k)
    held = holder(path)
    ident = proc.identity(held.pid)
    check_line.write_holder(path, {
        "pid": held.pid, "created": ident.started, write.ROUND: name, "stage": "B1",
        "step": "check", "repo": "proj-a", "check_lock": k, "memory_mib": memory_mib,
        "measure": check_line.system_measure(),
        **{key: value for key, value in (("workers", workers), ("expect_mib", expect_mib),
                                         ("use_mib", use_mib)) if value is not None},
        **({"alone": True} if alone else {})})
    return held


# -- admission at one reading ---------------------------------------------------------

#: The first of two runs, in a process of its own (a lock is the process's, and refuses a
#: second taker in it): it takes a place by the figures `argv[2]` with the memory read as
#: `argv[3]`, prints the place and the room it kept, and holds it until stdin closes.
FIRST = """
import json, pathlib, sys
from moxi_rounds import check_line
figures = check_line.Limits(**json.loads(sys.argv[2]))
record = {**check_line.me(), "round": "proj-a/first", "stage": "B1", "step": "check",
          "repo": "proj-a", "pick": ["a"]}
with check_line.slot(pathlib.Path(sys.argv[1]), record, memory_mib=7168,
                     limits=lambda: figures, wait=False,
                     available=lambda: int(sys.argv[3])) as taken:
    print(json.dumps([taken.k, taken.decision.reserved_mib]), flush=True)
    sys.stdin.read()
"""


def test_two_waiters_on_one_reading_are_not_both_admitted(fenced, holder):
    path = learned(repo=[5000] * 5, parts={"": [800] * 5, "a": [2400] * 5})
    hold_place(holder, 1, expect_mib=8192, use_mib=8192)
    figures = {"at_once": 1, "need_mib": 14336, "by_memory": True, "by_package": True,
               "reserve_mib": 4096, "growth_mib": 4608}
    room_for_one = NEED.mib + NEED.estimate_mib - 1

    first = subprocess.Popen([sys.executable, "-c", FIRST, str(path), json.dumps(figures),
                              str(room_for_one)], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, text=True)
    try:
        assert json.loads(first.stdout.readline()) == [2, 0]
        fresh = check_line.holder(check_line.slot_path(path, 2))
        assert fresh["expect_mib"] == NEED.estimate_mib and "use_mib" not in fresh
        with pytest.raises(check_line.NotFree) as caught, check_line.slot(
                path, picking("a"), memory_mib=7168,
                limits=lambda: check_line.Limits(**figures), wait=False,
                available=lambda: room_for_one):
            pass
    finally:
        first.stdin.close()
        first.wait(PROC_WAIT_S)
    assert caught.value.words.endswith(
        "; 13.2G available, 2.3G kept for the running checks to grow, 10.8G needed (its "
        "pick's estimate 2.3G, 4.0G reserve and 4.5G for the rest of the machine)")


def test_turning_by_memory_off_starts_nothing_beside_three_held(fenced, holder):
    for k in (1, 2, 3):
        hold_place(holder, k, expect_mib=1024, use_mib=1024)
    on = check_line.Limits(at_once=2, need_mib=4096, by_memory=True)

    with check_line.slot(lock(), fields(), memory_mib=7168, limits=lambda: on,
                         wait=False, available=plenty) as taken:
        assert (taken.k, taken.decision.reason) == (4, "beside")
        assert checking.lock_fields(taken)["places_held"] == 3

    off = check_line.Limits(at_once=2, need_mib=4096)
    with pytest.raises(check_line.NotFree) as caught, check_line.slot(
            lock(), fields(), memory_mib=7168, limits=lambda: off, wait=False,
            available=never):
        pass
    assert "held by proj-a/other B1" in caught.value.words


@pytest.mark.parametrize("files, by_memory, at_two", [
    ([], [1, 2], [1, 2]),
    ([1], [1, 2], [1, 2]),
    ([1, 2, 5], [1, 2, 3, 4, 5, 6], [1, 2, 3, 4, 5]),
])
def test_open_places_are_every_place_there_is_and_one_more(fenced, files, by_memory, at_two):
    for k in files:
        check_line.slot_path(lock(), k).touch()
    assert check_line.places(lock(), None) == by_memory
    assert check_line.places(lock(), 2) == at_two


def place_files() -> list[str]:
    """The names of the check lock's place files on disk, sorted."""
    return sorted(entry.name for entry in lock().parent.iterdir()
                  if entry.name == lock().name or check_line._SLOT_NAME.fullmatch(entry.name))


def test_looks_by_a_waiter_create_no_lock_file(fenced, holder):
    for k in (1, 2):
        hold_place(holder, k, expect_mib=1024, use_mib=1024)
    before = place_files()
    short = check_line.Limits(at_once=1, need_mib=4096, by_memory=True)

    for _ in range(1000):
        with pytest.raises(check_line.NotFree), check_line.slot(
                lock(), fields(), memory_mib=7168, limits=lambda: short, wait=False,
                available=lambda: 0):
            pass

    assert place_files() == before == ["check-2.lock", "check.lock"]


def test_a_run_taking_the_top_place_creates_one_lock_file(fenced, holder):
    for k in (1, 2):
        hold_place(holder, k, expect_mib=1024, use_mib=1024)
    on = check_line.Limits(at_once=1, need_mib=4096, by_memory=True)

    with check_line.slot(lock(), fields(), memory_mib=7168, limits=lambda: on,
                         wait=False, available=plenty) as taken:
        assert (taken.k, taken.decision.reason) == (3, "beside")
        assert place_files() == ["check-2.lock", "check-3.lock", "check.lock"]
        assert check_line.lock_pid(check_line.slot_path(lock(), 3)) == os.getpid()
    assert place_files() == ["check-2.lock", "check-3.lock", "check.lock"]


def test_a_top_place_whose_lock_fails_reads_held(fenced, holder, monkeypatch):
    for k in (1, 2):
        hold_place(holder, k, expect_mib=1024, use_mib=1024)
    top = check_line.slot_path(lock(), 3)
    real = check_line.files.lock

    def lock_but_the_top(path, **kwargs):
        if path == top:
            raise check_line.files.LockTimeout(path, None)
        return real(path, **kwargs)

    monkeypatch.setattr(check_line.files, "lock", lock_but_the_top)
    on = check_line.Limits(at_once=1, need_mib=4096, by_memory=True)
    with check_line.changing(lock()), ExitStack() as stack:
        decision = check_line._try(lock(), stack, own_mib=7168, record=fields(),
                                   limits=on, available=plenty)
    assert (decision.k, decision.reason) == (None, "held")
    assert [one.k for one in decision.held] == [1, 2, 3]


# -- each limit unread at 0, and one reading per poll ---------------------------------

@pytest.mark.parametrize("case", ["workers_max-0", "by_memory-sum-mode", "disk_need_mib-0"])
def test_each_limit_is_unread_at_zero(case):
    if case == "disk_need_mib-0":
        found = check_line.decide(7168, [place(1, expect_mib=1024)], [2], at_once=2,
                                  need_mib=4096, available=plenty, by_memory=True,
                                  disk_need_mib=0, disk=never)
        assert (found.reason, found.disk_mib, found.disk_need_mib) == ("beside", None, None)
        return
    if case == "workers_max-0":
        found = check_line.decide(7168, [place(1, expect_mib=1024, workers=1000)], [2],
                                  at_once=2, need_mib=4096, available=plenty,
                                  by_memory=True, workers_max=0, own_workers=1000,
                                  cpus=never)
        assert (found.reason, found.workers_max) == ("beside", None)
        return
    held = [place(1, expect_mib=1024), place(2, expect_mib=1024)]
    found = check_line.decide(100, held, [3], at_once=2, need_mib=0, available=never,
                              by_memory=True)
    assert (found.k, found.reason) == (None, "held")
    beside = check_line.decide(100, held[:1], [2], at_once=2, need_mib=0,
                               available=lambda: 7268, by_memory=True)
    assert (beside.reason, beside.need_mib, beside.reserved_mib) == ("beside", 7268, None)


def test_every_limit_reads_one_reading_per_poll():
    calls = {"available": 0, "cpus": 0, "pressure": 0, "disk": 0}
    readings = iter([NEED.mib + 1024, 0])
    pressures = iter([5.0, 50.0])
    disks = iter([2048, 0])

    def available() -> int:
        calls["available"] += 1
        return next(readings)

    def cpus() -> int:
        calls["cpus"] += 1
        return 4

    def pressure() -> float:
        calls["pressure"] += 1
        return next(pressures)

    def disk() -> int:
        calls["disk"] += 1
        return next(disks)

    found = by_memory([place(1, expect_mib=1024)], available, workers_max=16,
                      own_workers=None, cpus=cpus, pressure_max=10.0, pressure=pressure,
                      disk_need_mib=2048, disk=disk)
    assert (found.reason, found.available_mib, found.pressure) == (
        "beside", NEED.mib + 1024, 5.0)
    assert (found.disk_mib, found.disk_need_mib) == (2048, 2048)
    assert calls == {"available": 1, "cpus": 1, "pressure": 1, "disk": 1}


def test_default_settings_read_nothing_new(fenced, holder, monkeypatch):
    defaults = checking.lock_limits({})
    assert (defaults.by_memory, defaults.workers_max, defaults.fixed_places) == (False, 0, 1)
    assert defaults.disk_need_mib == 0
    monkeypatch.setattr(check_line, "cpu_count", never)
    monkeypatch.setattr(check_line, "estimate_mib", never)
    monkeypatch.setattr(check_line, "disk_free_mib", never)
    monkeypatch.setattr(check_line, "pressure_now", never)
    monkeypatch.setattr(settings, "core_pressure_max", never)
    assert checking.LockLimits({})() == defaults
    hold_place(holder, 1, workers=8, expect_mib=1024)

    with pytest.raises(check_line.NotFree) as caught, check_line.slot(
            lock(), fields(), memory_mib=7168, workers=8, limits=lambda: defaults,
            wait=False, available=never):
        pass
    assert "held by pid" in caught.value.words

    two = check_line.Limits(at_once=2, need_mib=0)
    for held in ([place(1, expect_mib=1024, workers=8)],
                 [place(1, expect_mib=1024), place(2, expect_mib=1024)]):
        args = (7168, held, [len(held) + 1])
        new = check_line.decide(*args, at_once=two.at_once, need_mib=two.need_mib,
                                available=lambda: 20000, by_memory=two.by_memory,
                                workers_max=two.workers_max, own_workers=8, cpus=never)
        old = check_line.decide(*args, at_once=2, need_mib=0, available=lambda: 20000)
        assert new == old


# -- the lines and the record ---------------------------------------------------------

class Figures:
    """The figures a waiter reads at each poll, changed by the test; counts its calls."""

    def __init__(self, **figures):
        self.figures = check_line.Limits(**figures)
        self.calls = 0

    def set(self, **changed):
        self.figures = check_line.Limits(**{**vars(self.figures), **changed})

    def __call__(self) -> check_line.Limits:
        self.calls += 1
        return self.figures

    def polls(self, n: int, failed: list) -> None:
        until = self.calls + n
        wait_for(lambda: self.calls >= until or failed, PROC_WAIT_S,
                 what=f"{n} more polls")


def test_each_reason_has_its_line_and_got_names_the_workers(fenced, holder, monkeypatch):
    monkeypatch.setattr(check_line, "LINE_POLL_S", 0.01)
    other = hold_place(holder, 1, workers=8, expect_mib=8192, use_mib=2048)
    figures = Figures(at_once=1, need_mib=4096, by_memory=True, workers_max=8)
    memory = {"mib": 8000}
    said: list[str] = []
    taken: list = []
    failed: list = []

    def run():
        try:
            with check_line.slot(lock(), fields(), memory_mib=7168, workers=8,
                                 limits=figures, say=said.append,
                                 available=lambda: memory["mib"]) as got:
                taken.append(got)
        except BaseException as exc:  # noqa: BLE001 -- handed to the test to read
            failed.append(exc)

    waiter = threading.Thread(target=run, daemon=True)
    waiter.start()
    try:
        figures.polls(3, failed)
        memory["mib"] = 12288
        figures.polls(3, failed)
        figures.set(workers_max=16)
        waiter.join(PROC_WAIT_S)
    finally:
        other.stdin.close()
    assert not failed and taken
    assert said[0] == ("check lock 2 is free; waiting for memory: 7.8G available, 6.0G kept "
                       "for the running checks to grow, a check needs 4.0G; read every "
                       "0.01 s")
    assert said[1] == ("check lock 2 is free; waiting for test workers: 8 of 8 in use, "
                       "yours 8; read every 0.01 s")
    assert said[2].startswith("got check lock 2 after ")
    assert said[2].endswith(", beside proj-a/other B1 (12.0G available, 6.0G kept for "
                            "growth, 4.0G needed; 16 of 16 workers)")
    assert len(said) == 3


def test_a_run_beside_two_records_places_held(fenced, holder):
    hold_place(holder, 1, expect_mib=1024, use_mib=1024)
    hold_place(holder, 2, expect_mib=1024, use_mib=1024)
    figures = check_line.Limits(at_once=1, need_mib=4096, by_memory=True)

    with check_line.slot(lock(), fields(), memory_mib=7168, limits=lambda: figures,
                         wait=False, available=lambda: 5000) as taken:
        record = checking.lock_fields(taken)
    assert record == {"check_lock": 3, "available_mib": 5000, "need_mib": 4096,
                      "places_held": 2, "reserved_mib": 0,
                      "measure": check_line.system_measure()}


def test_a_settings_problem_says_places_follow_memory():
    said = check_line.FiguresSaid()
    figures = check_line.Limits(at_once=1, need_mib=4096, by_memory=True, problem="bad")
    assert said.note(figures) == [
        "rounds' settings can't be read now (bad); waiting with the check lock's figures "
        "read last: places by memory, 4.0G needed"]


# -- a run that must run alone ----------------------------------------------------------

@pytest.mark.parametrize("figures", [
    {"at_once": 1, "need_mib": 4096, "by_memory": True},
    {"at_once": 3, "need_mib": 4096},
], ids=["by-memory", "at-once-3"])
def test_an_alone_run_waits_for_every_place_and_nothing_starts_beside_it(
        fenced, holder, figures):
    limits = check_line.Limits(**figures, disk_need_mib=2048)
    for held in ([place(1, expect_mib=1024)],
                 [place(1, expect_mib=1024), place(2, expect_mib=1024)]):
        free = [len(held) + 1]
        found = check_line.decide(7168, held, free, at_once=limits.at_once,
                                  need_mib=limits.need_mib, available=never,
                                  by_memory=limits.by_memory, alone=True,
                                  disk_need_mib=2048, disk=never)
        assert (found.k, found.reason) == (None, "alone")
        assert check_line.alone_words(found) == (
            "this check runs alone, so it starts once no place is held")
    assert check_line.decide(7168, [], [1, 2, 3], at_once=limits.at_once,
                             need_mib=limits.need_mib, available=never,
                             by_memory=limits.by_memory, alone=True).k == 1

    with check_line.slot(lock(), fields("proj-a/alone"), memory_mib=7168, alone=True,
                         limits=lambda: limits, wait=False, available=never) as taken:
        assert (taken.k, taken.decision.reason) == (1, "alone")
        assert check_line.read_holder(taken.path)["alone"] is True
    other = hold_place(holder, 1, alone=True, expect_mib=1024, use_mib=1024)
    try:
        with pytest.raises(check_line.NotFree) as caught, check_line.slot(
                lock(), fields(), memory_mib=7168, limits=lambda: limits, wait=False,
                available=never):
            pass
    finally:
        other.stdin.close()
    assert caught.value.words.endswith("; proj-a/other B1 runs alone")

    hold_place(holder, 2, expect_mib=1024, use_mib=1024)
    with pytest.raises(check_line.NotFree) as caught, check_line.slot(
            lock(), fields(), memory_mib=7168, alone=True, limits=lambda: limits,
            wait=False, available=never):
        pass
    assert caught.value.words.endswith(
        "; this check runs alone, so it starts once no place is held")


def test_alone_is_not_read_while_one_run_holds_the_lock_at_a_time():
    found = check_line.decide(7168, [place(1, expect_mib=1024)], [], at_once=1,
                              need_mib=0, available=never, alone=True)
    assert (found.k, found.reason) == (None, "held")


# -- free disk --------------------------------------------------------------------------

@pytest.mark.parametrize("figures", [
    {"at_once": 1, "need_mib": 4096, "by_memory": True},
    {"at_once": 2, "need_mib": 4096},
    {"at_once": 2, "need_mib": 0},
], ids=["by-memory", "at-once", "at-once-sum-mode"])
def test_disk_below_its_figure_holds_a_run_beside_others(
        fenced, holder, monkeypatch, tmp_path, figures):
    root = tmp_path / "worktree"
    free = {"mib": 2047}
    read: list = []

    def disk_free_mib(path) -> int:
        read.append(path)
        return free["mib"]

    monkeypatch.setattr(check_line, "disk_free_mib", disk_free_mib)
    limits = check_line.Limits(**figures, disk_need_mib=2048)
    other = hold_place(holder, 1, memory_mib=100, expect_mib=1024, use_mib=1024)
    try:
        with pytest.raises(check_line.NotFree) as caught, check_line.slot(
                lock(), fields(), memory_mib=100, root=root, limits=lambda: limits,
                wait=False, available=plenty):
            pass
        assert caught.value.words.endswith(
            "; disk 2.0G free where it runs, a check needs 2.0G")
        assert read == [root]

        free["mib"] = 2048
        with check_line.slot(lock(), fields(), memory_mib=100, root=root,
                             limits=lambda: limits, wait=False,
                             available=plenty) as taken:
            assert (taken.k, taken.decision.reason) == (2, "beside")
            assert (taken.decision.disk_mib, taken.decision.disk_need_mib) == (2048, 2048)
            assert check_line.read_holder(taken.path)["cwd"] == str(root)
    finally:
        other.stdin.close()


def test_a_lone_run_reads_no_disk(fenced, monkeypatch, tmp_path):
    monkeypatch.setattr(check_line, "disk_free_mib", never)
    limits = check_line.Limits(at_once=2, need_mib=4096, disk_need_mib=2048)
    with check_line.slot(lock(), fields(), memory_mib=100, root=tmp_path,
                         limits=lambda: limits, wait=False, available=never) as taken:
        assert (taken.k, taken.decision.reason) == (1, "alone")


def test_the_disk_figure_is_read_from_the_settings_with_by_memory_off(
        fenced, write_config, holder, monkeypatch, tmp_path):
    write_config("[check_lock]\nat_once = 3\nneed_mib = 4096\ndisk_need_mib = 2048\n")
    from moxi_rounds import settings

    limits = checking.LockLimits(settings.load())
    assert (limits().by_memory, limits().disk_need_mib) == (False, 2048)
    monkeypatch.setattr(check_line, "disk_free_mib", lambda _path: 1536)
    hold_place(holder, 1)

    with pytest.raises(check_line.NotFree) as caught, check_line.slot(
            lock(), fields(), memory_mib=7168, root=tmp_path, limits=limits,
            wait=False, available=plenty):
        pass
    assert caught.value.words.endswith("; disk 1.5G free where it runs, a check needs 2.0G")


@pytest.mark.parametrize("value", ["-1", "true", "1.5", '"2048"'])
def test_disk_need_mib_refuses_what_cant_be_read(value):
    from moxi import config

    from moxi_rounds import settings

    with pytest.raises(config.ConfigError) as caught:
        settings.check_text(f"[check_lock]\ndisk_need_mib = {value}\n")
    assert caught.value.key == "check_lock.disk_need_mib"


def test_the_free_disk_is_read_where_the_run_runs_or_its_nearest_parent(fenced, tmp_path):
    import psutil

    there = psutil.disk_usage(str(tmp_path)).free // (1024 * 1024)
    for path in (tmp_path, tmp_path / "not" / "made"):
        assert abs(check_line.disk_free_mib(path) - there) < 1024
    reader = check_line.disk_reader(lock(), {"cwd": str(tmp_path / "gone")})
    assert abs(reader() - there) < 1024


def test_alone_then_disk_have_their_lines(fenced, holder, monkeypatch, tmp_path):
    monkeypatch.setattr(check_line, "LINE_POLL_S", 0.01)
    free = {"mib": 1536}
    monkeypatch.setattr(check_line, "disk_free_mib", lambda _path: free["mib"])
    other = hold_place(holder, 1, alone=True, expect_mib=1024, use_mib=1024)
    path = check_line.slot_path(lock(), 1)
    figures = Figures(at_once=2, need_mib=4096, disk_need_mib=2048)
    said: list[str] = []
    taken: list = []
    failed: list = []

    def run():
        try:
            with check_line.slot(lock(), fields(), memory_mib=7168, root=tmp_path,
                                 limits=figures, say=said.append,
                                 available=plenty) as got:
                taken.append(got)
        except BaseException as exc:  # noqa: BLE001 -- handed to the test to read
            failed.append(exc)

    waiter = threading.Thread(target=run, daemon=True)
    waiter.start()
    try:
        figures.polls(3, failed)
        record = check_line.read_holder(path)
        check_line.write_holder(path, {key: value for key, value in record.items()
                                       if key != "alone"})
        figures.polls(3, failed)
        free["mib"] = 2048
        waiter.join(PROC_WAIT_S)
    finally:
        other.stdin.close()
    assert not failed and taken
    assert said[0] == "check lock 2 of 2 is free; waiting: proj-a/other B1 runs alone"
    assert said[1] == ("check lock 2 of 2 is free; waiting for disk: 1.5G free where it "
                       "runs, a check needs 2.0G; read every 0.01 s")
    assert said[2].startswith("got check lock 2 of 2 after ")
    assert len(said) == 3


# -- memory pressure ------------------------------------------------------------------

@pytest.fixture
def gate_reads(monkeypatch):
    """The core memory gate's pressure reading, as `gate_reads["now"]` gives it, on a
    system taken to be Linux for the length of one `pressure_now` call."""
    reading = {"now": 14.0, "calls": 0}

    def read(machine) -> float:
        reading["calls"] += 1
        found = reading["now"]
        if isinstance(found, BaseException):
            raise found
        return found

    monkeypatch.setattr(memgate, "pressure", read)

    def on_linux() -> float | None:
        with monkeypatch.context() as here:
            here.setattr(sys, "platform", "linux")
            return check_line.pressure_now()

    reading["on_linux"] = on_linux
    return reading


def room() -> int:
    """Memory enough for one more run beside one 1024 MiB holder: memory never holds it."""
    return NEED.mib + 4096


def test_pressure_above_the_core_figure_holds_a_run(gate_reads):
    held = [place(1, expect_mib=1024)]

    over = by_memory(held, room, pressure_max=10.0, pressure=gate_reads["on_linux"])
    assert (over.k, over.reason, over.pressure, over.pressure_max) == (
        None, "pressure", 14.0, 10.0)
    assert check_line.pressure_words(over) == "14.0 over 10.0"

    gate_reads["now"] = 10.0
    at = by_memory(held, room, pressure_max=10.0, pressure=gate_reads["on_linux"])
    assert (at.k, at.reason) == (2, "beside")

    gate_reads["now"] = 9.0
    under = by_memory(held, room, pressure_max=10.0, pressure=gate_reads["on_linux"])
    assert (under.k, under.reason, under.pressure) == (2, "beside", 9.0)
    assert check_line.pressure_words(under) == "9.0, at most 10.0"
    assert gate_reads["calls"] == 3

    gate_reads["now"] = 99.0
    unread = by_memory(held, room, pressure_max=0.0, pressure=never)
    assert (unread.reason, unread.pressure_max) == ("beside", None)


def test_the_pressure_limit_is_read_only_with_places_following_memory(gate_reads):
    held = [place(1, expect_mib=1024)]
    off = check_line.decide(7168, held, [2], at_once=2, need_mib=14336,
                            available=lambda: 100000, own_need=NEED, pressure_max=10.0,
                            pressure=never)
    assert (off.reason, off.pressure_max) == ("beside", None)
    sum_mode = check_line.decide(7168, held, [2], at_once=2, need_mib=0,
                                 available=lambda: 100000, by_memory=True,
                                 pressure_max=10.0, pressure=never)
    assert (sum_mode.reason, sum_mode.pressure_max) == ("beside", None)


def test_a_pressure_reading_that_fails_holds_the_run(gate_reads):
    gate_reads["now"] = OSError("no some line")
    held = [place(1, expect_mib=1024)]
    found = by_memory(held, room, pressure_max=10.0, pressure=gate_reads["on_linux"])
    assert (found.k, found.reason, found.pressure_problem) == (None, "pressure",
                                                                "no some line")
    assert check_line.pressure_words(found) == "it can't be read (no some line)"


def test_no_pressure_reading_passes(gate_reads, monkeypatch):
    gate_reads["now"] = FileNotFoundError("/proc/pressure/memory")
    assert gate_reads["on_linux"]() is None
    calls = gate_reads["calls"]
    for system in ("darwin", "win32"):
        with monkeypatch.context() as here:
            here.setattr(sys, "platform", system)
            assert check_line.pressure_now() is None
    assert gate_reads["calls"] == calls

    held = [place(1, expect_mib=1024)]
    found = by_memory(held, room, pressure_max=10.0, pressure=lambda: None)
    assert (found.k, found.reason, found.pressure, found.pressure_max) == (
        2, "beside", None, 10.0)
    assert check_line.pressure_words(found) == (
        "not read here (the core memory gate reads none), at most 10.0")


def test_the_core_figure_is_read_again_at_each_poll(write_config, fenced):
    write_config("[check_lock]\nneed_mib = 14336\nby_memory = true\n")
    limits = checking.LockLimits(settings.load())
    assert limits().pressure_max == 0.0

    config.set_value("moxi", "memory_gate.psi_some_avg60_max", 10.0, by="test")
    assert limits().pressure_max == 10.0
    config.set_value("moxi", "memory_gate.psi_some_avg60_max", 7.25, by="test")
    assert limits().pressure_max == 7.25

    off = checking.LockLimits({"check_lock.need_mib": 14336})
    assert off().pressure_max == 0.0


def test_the_last_core_figure_stands_while_the_core_config_cant_be_read(monkeypatch):
    figures = {"check_lock.need_mib": 14336, "check_lock.by_memory": True}
    read = {"figure": 10.0}

    def core(env=None) -> float:
        found = read["figure"]
        if isinstance(found, BaseException):
            raise found
        return found

    monkeypatch.setattr(settings, "core_pressure_max", core)
    limits = checking.LockLimits(figures)
    assert limits().pressure_max == 10.0
    read["figure"] = config.ConfigError("moxi.toml", None, "is not valid TOML", "fix it")
    found = limits()
    assert (found.pressure_max, found.problem) == (10.0, None)


def test_no_run_starts_beside_others_before_a_core_figure_is_read(monkeypatch):
    figures = {"check_lock.need_mib": 14336, "check_lock.by_memory": True}
    read = {"figure": config.ConfigError("moxi.toml", None, "is not valid TOML", "fix it")}

    def core(env=None) -> float:
        found = read["figure"]
        if isinstance(found, BaseException):
            raise found
        return found

    monkeypatch.setattr(settings, "core_pressure_max", core)
    limits = checking.LockLimits(figures)
    first = limits()
    assert (first.pressure_max, first.problem) == (0.0, None)
    assert first.pressure_problem == str(read["figure"])

    held = [place(1, expect_mib=1024)]
    found = by_memory(held, room, pressure_max=first.pressure_max, pressure=never,
                      pressure_unread=first.pressure_problem)
    assert (found.k, found.reason, found.pressure_max) == (None, "pressure", None)
    assert check_line.pressure_words(found) == (
        "its limit, the core's memory_gate.psi_some_avg60_max, can't be read "
        f"({read['figure']})")
    alone = check_line.decide(7168, [], [1], at_once=1, need_mib=14336, available=never,
                              by_memory=True, pressure_unread=first.pressure_problem)
    assert (alone.k, alone.reason) == (1, "alone")

    read["figure"] = 10.0
    assert (limits().pressure_max, limits().pressure_problem) == (10.0, None)
    read["figure"] = config.ConfigError("moxi.toml", None, "is not valid TOML", "fix it")
    assert (limits().pressure_max, limits().pressure_problem) == (10.0, None)

    off = checking.LockLimits({"check_lock.need_mib": 14336})()
    assert (off.pressure_max, off.pressure_problem) == (0.0, None)


def test_a_core_config_that_cant_be_read_holds_a_run_beside_others(fenced):
    from moxi import paths

    core_file = paths.core().config_file()
    core_file.parent.mkdir(parents=True, exist_ok=True)
    core_file.write_text("[memory_gate\n", encoding="utf-8")
    found = checking.with_pressure(check_line.Limits(at_once=1, need_mib=14336,
                                                     by_memory=True))
    assert found.pressure_max == 0.0 and found.pressure_problem
    assert checking.with_pressure(check_line.Limits(at_once=1, need_mib=14336,
                                                    by_memory=True),
                                  last=7.5).pressure_max == 7.5


def test_a_wait_for_the_core_figure_has_its_line(fenced, holder, monkeypatch):
    monkeypatch.setattr(check_line, "LINE_POLL_S", 0.01)
    monkeypatch.setattr(check_line, "pressure_now", lambda: 1.0)
    other = hold_place(holder, 1, expect_mib=1024, use_mib=1024)
    figures = Figures(at_once=1, need_mib=4096, by_memory=True,
                      pressure_problem="moxi.toml: is not valid TOML")
    said: list[str] = []
    taken: list = []
    failed: list = []

    def run():
        try:
            with check_line.slot(lock(), fields(), memory_mib=7168, limits=figures,
                                 say=said.append, available=lambda: 12288) as got:
                taken.append(got)
        except BaseException as exc:  # noqa: BLE001 -- handed to the test to read
            failed.append(exc)

    waiter = threading.Thread(target=run, daemon=True)
    waiter.start()
    try:
        figures.polls(3, failed)
        assert not taken
        figures.set(pressure_problem=None, pressure_max=10.0)
        waiter.join(PROC_WAIT_S)
    finally:
        other.stdin.close()
    assert not failed and taken
    assert said[0] == ("check lock 2 is free; waiting for memory pressure: its limit, the "
                       "core's memory_gate.psi_some_avg60_max, can't be read (moxi.toml: is "
                       "not valid TOML); read every 0.01 s")
    assert said[1].endswith("; memory pressure 1.0, at most 10.0)")


def test_a_wait_for_pressure_has_its_line_and_got_names_the_reading(
        fenced, holder, monkeypatch):
    monkeypatch.setattr(check_line, "LINE_POLL_S", 0.01)
    reading = {"now": 14.0}
    monkeypatch.setattr(check_line, "pressure_now", lambda: reading["now"])
    other = hold_place(holder, 1, expect_mib=1024, use_mib=1024)
    figures = Figures(at_once=1, need_mib=4096, by_memory=True, pressure_max=10.0)
    said: list[str] = []
    taken: list = []
    failed: list = []

    def run():
        try:
            with check_line.slot(lock(), fields(), memory_mib=7168, limits=figures,
                                 say=said.append, available=lambda: 12288) as got:
                taken.append(got)
        except BaseException as exc:  # noqa: BLE001 -- handed to the test to read
            failed.append(exc)

    waiter = threading.Thread(target=run, daemon=True)
    waiter.start()
    try:
        figures.polls(3, failed)
        reading["now"] = 9.0
        waiter.join(PROC_WAIT_S)
    finally:
        other.stdin.close()
    assert not failed and taken
    assert said[0] == ("check lock 2 is free; waiting for memory pressure: 14.0 over 10.0; "
                       "read every 0.01 s")
    assert said[1].startswith("got check lock 2 after ")
    assert said[1].endswith(", beside proj-a/other B1 (12.0G available, 0.0G kept for "
                            "growth, 4.0G needed; memory pressure 9.0, at most 10.0)")
    assert len(said) == 2


def test_a_no_wait_refusal_names_the_pressure(fenced, holder, monkeypatch):
    monkeypatch.setattr(check_line, "pressure_now", lambda: 14.0)
    hold_place(holder, 1, expect_mib=1024, use_mib=1024)
    figures = check_line.Limits(at_once=1, need_mib=4096, by_memory=True, pressure_max=10.0)

    with pytest.raises(check_line.NotFree) as caught, check_line.slot(
            lock(), fields(), memory_mib=7168, limits=lambda: figures, wait=False,
            available=lambda: 12288):
        pass
    assert caught.value.words.endswith("; 0 waiting; memory pressure 14.0 over 10.0")


def test_pressure_now_calls_the_gates_own_reader_unpatched():
    found = check_line.pressure_now()
    if not sys.platform.startswith("linux"):
        assert found is None
        return
    assert found is None or (isinstance(found, float) and found >= 0)


@pytest.mark.parametrize("measure", [None, "rss", "pss"])
def test_a_holder_of_another_measure_counts_as_unrecorded(monkeypatch, measure):
    monkeypatch.setattr(check_line, "system_measure", lambda: "pss")
    record = {write.ROUND: "r1", "stage": "B1", "memory_mib": 7168, "expect_mib": 3072,
              "use_mib": 1000, **({} if measure is None else {"measure": measure})}
    held = check_line.Held(1, record)
    if measure == "pss":
        assert (held.expect_mib, held.use_mib) == (3072, 1000)
        assert check_line.growth_mib(held, 8192) == 2072
    else:
        assert held.measure == "rss"
        assert (held.expect_mib, held.use_mib) == (None, None)
        # a declared figure is no measurement: it is read in any measure
        assert check_line.growth_mib(held, 8192) == 7168
