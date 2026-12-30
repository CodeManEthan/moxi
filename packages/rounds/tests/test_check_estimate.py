"""A check's need from the packages it picks: each process of a run placed in its part
(`check_line.tree_parts`), each part's peak kept beside the check lock
(`check_line.remember_parts`), a run's estimate (`check_line.estimate_mib`), and
admission and the holder record by that estimate plus both headroom figures
(`check_line.own_need`, `check_line.decide`). Real processes on every system; every lock
and file is in the test's own state folder."""

from __future__ import annotations

import json
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest
from moxi import proc
from moxi_dev.testing import PROC_WAIT_S
from test_check_slots import fields, hold, lock

from moxi_rounds import check_line, checking, write

PY = sys.executable

#: A process of a run's tree: holds 64 MiB, starts the children `argv[1]` names (each
#: `{"name", "cwd", "kids"}`, run with this same script), prints `{name: pid}` for
#: itself and every descendant once all of them hold their memory, then waits for stdin
#: to close and closes its children's.
KID = textwrap.dedent("""
    import json, os, subprocess, sys
    held = b"\\x01" * (64 << 20)
    me = json.loads(sys.argv[1])
    kids = [subprocess.Popen([sys.executable, __file__, json.dumps(one)], cwd=one["cwd"],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
            for one in me["kids"]]
    pids = {me["name"]: os.getpid()}
    for kid in kids:
        pids.update(json.loads(kid.stdout.readline()))
    print(json.dumps(pids), flush=True)
    sys.stdin.read()
    for kid in kids:
        kid.stdin.close()
        kid.wait()
    """)

#: A run's first process, which holds nothing of its own: for each phase of `argv[3]`
#: (each `{"kids": [...], "grow_mib": n}`), it starts that phase's children with the
#: script `argv[2]`, then waits until the holder record `argv[1]` shows a sample at
#: least `grow_mib` above the one it showed when the phase began (or 20 s pass). When
#: `argv[4]` is present, it first moves there, standing in for a launcher that reports a
#: different working directory. Then it ends every child and ends.
RUN = textwrap.dedent("""
    import json, os, pathlib, subprocess, sys, time
    record, kid, phases = pathlib.Path(sys.argv[1]), sys.argv[2], json.loads(sys.argv[3])
    if len(sys.argv) > 4:
        os.chdir(sys.argv[4])

    def use():
        try:
            return json.loads(record.read_text(encoding="utf-8")).get("use_mib", 0)
        except (OSError, ValueError):
            return 0

    kids = []
    for phase in phases:
        start = use()
        for one in phase["kids"]:
            kids.append(subprocess.Popen([sys.executable, kid, json.dumps(one)],
                                         cwd=one["cwd"], stdin=subprocess.PIPE,
                                         stdout=subprocess.PIPE, text=True))
            kids[-1].stdout.readline()
        deadline = time.monotonic() + 20
        while use() < start + phase["grow_mib"] and time.monotonic() < deadline:
            time.sleep(0.02)
    for one in kids:
        one.stdin.close()
        one.wait()
    """)


def script(tmp_path: Path, name: str, text: str) -> str:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return str(path)


def tree(tmp_path: Path) -> tuple[Path, Path]:
    """The run's root, with `pkg/a` and `pkg/b` in it, and a folder outside it."""
    root = tmp_path / "root"
    for name in ("a", "b"):
        (root / "pkg" / name).mkdir(parents=True)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    return root, elsewhere


def kid(name: str, cwd: Path, *kids: dict) -> dict:
    return {"name": name, "cwd": str(cwd), "kids": list(kids)}


def picking(*names: str) -> dict:
    return {**fields(), "pick": list(names), "pick_folder": "pkg/{name}"}


# -- each process's part -----------------------------------------------------------------

def test_a_sample_credits_each_process_to_the_package_it_works_in_or_its_parents(
        fenced, tmp_path):
    root, elsewhere = tree(tmp_path)
    parent = subprocess.Popen(
        [PY, script(tmp_path, "kid.py", KID),
         json.dumps(kid("parent", root, kid("child", root / "pkg" / "a",
                                            kid("grandchild", elsewhere))))],
        cwd=root, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        pids = json.loads(parent.stdout.readline())
        first = proc.identity(parent.pid)

        use, parts = check_line.tree_parts(
            first, ["a", "b"], "pkg/{name}", root=str(root))
    finally:
        parent.stdin.close()
        parent.wait(timeout=PROC_WAIT_S)
        parent.stdout.close()

    assert use.mib >= 3 * 64 and use.measure == check_line.system_measure()
    assert {name: parts[pid] for name, pid in pids.items()} == {
        "parent": "", "child": "a", "grandchild": "a"}
    assert check_line.tree_parts(first, ["a"], "pkg/{name}", root=str(root)) is None


def run(tmp_path: Path, record_fields: dict, phases: list,
        *, first_cwd: Path | None = None) -> int:
    """Run `RUN` with `phases` under a place held with `record_fields`, sampling every
    0.05 s; its exit code."""
    with check_line.slot(lock(), record_fields, wait=False) as taken:
        argv = [PY, script(tmp_path, "run.py", RUN),
                str(check_line.holder_file(taken.path)),
                script(tmp_path, "kid.py", KID), json.dumps(phases)]
        if first_cwd is not None:
            argv.append(str(first_cwd))
        code, _duration_s = checking.run_held(
            taken, argv,
            cwd=tmp_path / "root", output=tmp_path / "check.log", timeout_s=60)
    return code


def package_peaks() -> dict:
    return json.loads(check_line.package_peaks_file(lock(), check_line.system_measure()).read_text(encoding="utf-8"))


def peaks() -> dict:
    return json.loads(check_line.peaks_file(lock(), check_line.system_measure()).read_text(encoding="utf-8"))


def test_two_packages_present_at_once_are_each_credited_the_whole_tree(
        fenced, tmp_path, monkeypatch):
    monkeypatch.setattr(check_line, "SAMPLE_S", 0.05)
    root, _elsewhere = tree(tmp_path)

    assert run(tmp_path, picking("a", "b"), [
        {"kids": [kid("a", root / "pkg" / "a"), kid("b", root / "pkg" / "b")],
         "grow_mib": 2 * 64}]) == 0

    [whole] = peaks()["proj-a"]["check"]
    parts = package_peaks()["proj-a"]["check"]
    assert whole >= 2 * 64
    assert parts["a"] == parts["b"] == [whole]


def test_a_run_uses_its_recorded_root_when_the_first_process_reports_another(
        fenced, tmp_path, monkeypatch):
    monkeypatch.setattr(check_line, "SAMPLE_S", 0.05)
    root, elsewhere = tree(tmp_path)

    assert run(tmp_path, picking("a"), [
        {"kids": [kid("a", root / "pkg" / "a")], "grow_mib": 64}],
        first_cwd=elsewhere) == 0

    assert package_peaks()["proj-a"]["check"]["a"]


def test_a_run_records_each_parts_peak(fenced, tmp_path, monkeypatch):
    monkeypatch.setattr(check_line, "SAMPLE_S", 0.05)
    root, _elsewhere = tree(tmp_path)

    assert run(tmp_path, picking("a", "b"), [
        {"kids": [], "grow_mib": 1},
        {"kids": [kid("a", root / "pkg" / "a")], "grow_mib": 64}]) == 0

    parts = package_peaks()["proj-a"]["check"]
    assert sorted(parts) == ["", "a"]
    [own], [a] = parts[""], parts["a"]
    assert a >= own + 64
    assert peaks()["proj-a"]["check"] == [a]


def test_a_run_with_no_pick_records_no_part(fenced, tmp_path, monkeypatch):
    monkeypatch.setattr(check_line, "SAMPLE_S", 0.05)
    root, _elsewhere = tree(tmp_path)

    assert run(tmp_path, fields(), [
        {"kids": [kid("a", root / "pkg" / "a")], "grow_mib": 64}]) == 0

    assert peaks()["proj-a"]["check"]
    assert not check_line.package_peaks_file(lock(), check_line.system_measure()).exists()


def test_the_package_peaks_file_keeps_the_newest_and_starts_afresh_when_unreadable(
        fenced):
    path = lock()
    for peak in range(1, 7):
        check_line.remember_parts(path, "proj-a", "check", {"": peak, "a": 10 * peak},
                                  peak_runs=3, measure=check_line.system_measure())
    check_line.remember_parts(path, None, "ci.local", {"b": 7}, measure=check_line.system_measure())

    assert package_peaks() == {"proj-a": {"check": {"": [4, 5, 6], "a": [40, 50, 60]}},
                               "": {"ci.local": {"b": [7]}}}

    for broken in ("{not json", json.dumps({"proj-a": {"check": {"a": ["x"]}}}),
                   json.dumps({"proj-a": {"check": [1]}}), "[]"):
        check_line.package_peaks_file(path, check_line.system_measure()).write_text(broken, encoding="utf-8")
        check_line.remember_parts(path, "proj-a", "check", {"a": 9}, measure=check_line.system_measure())
        assert package_peaks() == {"proj-a": {"check": {"a": [9]}}}


# -- a run's estimate --------------------------------------------------------------------

def learned(*, repo: list[int], parts: dict[str, list[int]]) -> Path:
    """A peaks file with `repo`'s peaks for proj-a's check, and a package peaks file
    with each part's."""
    path = lock()
    for peak in repo:
        check_line.remember_peak(path, "proj-a", "check", peak, measure=check_line.system_measure())
    for part, runs in parts.items():
        for peak in runs:
            check_line.remember_parts(path, "proj-a", "check", {part: peak}, measure=check_line.system_measure())
    return path


@pytest.mark.parametrize("repo, parts, pick, estimate", [
    # every part known: the highest of them, below the repo's figure
    ([5000] * 5, {"": [800] * 5, "a": [2400, 2000, 1900, 2100, 2200]}, ["a"], 2400),
    ([5000] * 5, {"": [3000] * 5, "a": [2400] * 5}, ["a"], 3000),
    # the run's own part counts though the pick names no package
    ([5000] * 5, {"": [800] * 5}, [], 800),
    # one part unseen (too few runs) reads as the repo's figure
    ([5000] * 5, {"": [800] * 5, "a": [2400] * 5, "b": [1000] * 4}, ["a", "b"], 5000),
    ([5000] * 5, {"a": [2400] * 5}, ["a"], 5000),
    # an unseen part with no repo figure gives no estimate
    ([5000] * 4, {"": [800] * 5, "b": [1000] * 4}, ["b"], None),
    # a run with no pick is expected to reach its repo's figure
    ([5000] * 5, {"": [800] * 5}, None, 5000),
    ([5000] * 4, {"": [800] * 5}, None, None),
])
def test_the_estimate_is_the_highest_part(fenced, repo, parts, pick, estimate):
    path = learned(repo=repo, parts=parts)
    record = fields() if pick is None else {**fields(), "pick": pick}

    assert check_line.estimate_mib(path, record, measure=check_line.system_measure()) == estimate


def test_the_estimate_reads_the_newest_peak_runs_once_there_are_peak_min_runs(fenced):
    path = learned(repo=[9000] * 5, parts={"": [3000, 100, 200, 300], "a": [500, 400]})
    record = {**fields(), "pick": ["a"]}

    assert check_line.estimate_mib(path, record, peak_runs=3, peak_min_runs=2, measure=check_line.system_measure()) == 500
    assert check_line.estimate_mib(path, record, peak_runs=3, peak_min_runs=3, measure=check_line.system_measure()) == 9000
    assert check_line.estimate_mib(path, record, peak_runs=4, peak_min_runs=2, measure=check_line.system_measure()) == 3000


# -- admission by the estimate -----------------------------------------------------------

def growing(k: int, *, expect_mib: int, use_mib: int) -> check_line.Held:
    return check_line.Held(k, {write.ROUND: f"r{k}", "stage": "B1", "memory_mib": 7168,
                               "expect_mib": expect_mib, "use_mib": use_mib,
                               "measure": check_line.system_measure()})


NEED = check_line.Need(2400, 4096, 4608)


@pytest.mark.parametrize("reserve_growth, kept", [(True, 6000), (False, 0)])
def test_by_package_admits_on_the_estimate_plus_both_headroom_figures(reserve_growth,
                                                                      kept):
    holders = [growing(1, expect_mib=8000, use_mib=2000)]
    line = kept + 2400 + 4096 + 4608

    def decide(have: int, own_need) -> check_line.Decision:
        return check_line.decide(7168, holders, [2], at_once=2, need_mib=14336,
                                 available=lambda: have, reserve_growth=reserve_growth,
                                 own_need=own_need)

    admitted = decide(line, NEED)
    assert (admitted.k, admitted.need_mib, admitted.own_need) == (2, 11104, NEED)
    assert decide(line - 1, NEED).k is None
    assert decide(line - 1, NEED).reason == "memory"
    # Without a per-package need, need_mib governs admission.
    assert decide(line, None).k is None
    assert decide(kept + 14336, None).k == 2
    assert decide(kept + 14336, None).need_mib == 14336


def test_a_lone_run_reads_no_memory_with_its_own_need():
    def never() -> int:
        raise AssertionError("the memory was read")

    found = check_line.decide(7168, [], [1], at_once=2, need_mib=14336, available=never,
                              own_need=NEED)
    assert (found.k, found.reason, found.own_need) == (1, "alone", NEED)


def limits(**figures) -> check_line.Limits:
    return check_line.Limits(**{"at_once": 2, "need_mib": 14336, "by_package": True,
                                "reserve_mib": 4096, "growth_mib": 4608, **figures})


def test_own_need_is_read_only_with_by_package_and_need_mib(fenced):
    path = learned(repo=[5000] * 5, parts={"": [800] * 5, "a": [2400] * 5})
    record = {**fields(), "pick": ["a"]}

    assert check_line.own_need(path, record, limits()) == NEED
    assert check_line.own_need(path, fields(), limits()) == check_line.Need(
        5000, 4096, 4608, by_pick=False)
    assert check_line.own_need(path, record, limits(by_package=False)) is None
    assert check_line.own_need(path, record, limits(need_mib=0)) is None
    assert check_line.own_need(path, {**fields(), "repo": "proj-b"}, limits()) is None


def test_with_no_estimate_a_run_needs_its_declared_figure_and_both_headroom_figures(
        fenced):
    path = learned(repo=[5000] * 5, parts={"": [800] * 5, "a": [2400] * 5})
    declared = {**fields(), "repo": "proj-b", "memory_mib": 2048}

    # an estimate wins over the declared figure
    assert check_line.own_need(path, {**fields(), "memory_mib": 2048}, limits()) == \
        check_line.Need(5000, 4096, 4608, by_pick=False)
    assert check_line.own_need(path, declared, limits()) == check_line.Need(
        2048, 4096, 4608, by_pick=False, by_declared=True)
    assert check_line.own_need(path, declared, limits()).mib == 2048 + 4096 + 4608
    assert check_line.own_need(path, {**fields(), "repo": "proj-b"}, limits()) is None
    assert check_line.own_need(path, declared, limits(by_package=False)) is None
    assert check_line.own_need(path, declared, limits(need_mib=0)) is None
    assert check_line.own_need(path, {**declared, "memory_mib": True}, limits()) is None


@pytest.mark.parametrize("named", [{"step": "precheck", "part": "tests:a"},
                                   {"step": "hold", "name": "static"}])
def test_the_stand_in_of_a_part_or_held_command_that_declares_none_needs_need_mib(
        fenced, write_config, named):
    """`checking.declared_mib` puts `need_mib` on the ticket of a run whose table declares
    no memory_mib; that is no declaration, so the run needs `need_mib` itself."""
    from moxi_rounds import settings

    write_config("[check_lock]\nat_once = 2\nneed_mib = 14336\nby_package = true\n"
                 "reserve_mib = 4096\ngrowth_mib = 4608\n")
    read = settings.load()
    stand_in = checking.declared_mib(read, {})
    assert stand_in == 14336 and isinstance(stand_in, check_line.StandIn)
    assert type(checking.declared_mib(read, {"memory_mib": 2048})) is int
    record = {**fields(), **named, **check_line._declared(stand_in, None)}
    assert record[check_line.STAND_IN] is True
    assert check_line.own_need(lock(), record, checking.lock_limits(read)) is None
    found = check_line.decide(stand_in, [check_line.Held(1, {"memory_mib": 100,
                                                             "expect_mib": 100})],
                              [2], at_once=2, need_mib=14336, available=lambda: 14336,
                              own_need=None)
    assert (found.k, found.need_mib) == (2, 14336)

    with check_line.slot(lock(), {**fields(), **named}, memory_mib=stand_in,
                         limits=lambda: checking.lock_limits(read), wait=False) as taken:
        held = check_line.holder(taken.path)
        assert (held["memory_mib"], held[check_line.STAND_IN]) == (14336, True)
        assert held["expect_mib"] == 14336
    declares = {**fields(), **named, "memory_mib": 2048}
    assert check_line.own_need(lock(), declares, checking.lock_limits(read)).by_declared


def test_a_run_admitted_on_its_declared_figure_expects_it_and_records_no_estimate(fenced):
    path = learned(repo=[5000] * 5, parts={})
    record = {**fields(), "repo": "proj-b"}

    with check_line.slot(path, record, memory_mib=2048, limits=limits,
                         wait=False) as taken:
        assert taken.decision.own_need.by_declared
        assert check_line.holder(path)["expect_mib"] == 2048
        assert checking.lock_fields(taken) == {"check_lock": 1}


def test_the_lines_name_the_declared_figure_and_both_headroom_figures(fenced, holder):
    path = learned(repo=[5000] * 5, parts={})
    other = hold(holder, 1, memory_mib=7168)
    record = {**fields(), "repo": "proj-b"}
    figures = "(declared 2.0G, 4.0G reserve and 4.5G for the rest of the machine)"

    with pytest.raises(check_line.NotFree) as caught, check_line.slot(
            path, record, memory_mib=2048, limits=limits, wait=False,
            available=lambda: 10000):
        pass
    assert caught.value.words.endswith(f"; 9.8G available, 10.5G needed {figures}")

    reads = iter([10000])
    said: list[str] = []
    with check_line.slot(path, record, memory_mib=2048, limits=limits,
                         say=said.append, available=lambda: next(reads, 10752)) as taken:
        assert "estimate_mib" not in checking.lock_fields(taken)
        assert checking.lock_fields(taken)["need_mib"] == 10752
    assert said[0] == ("check lock 2 of 2 is free; waiting for memory: 9.8G available, "
                       f"a check needs 10.5G {figures}; read every 0.5 s")
    assert said[1].endswith(f" s, beside proj-a/other B1 (10.5G available, 10.5G needed "
                            f"{figures})")
    other.stdin.close()


def test_hold_writes_the_estimate_as_expect_mib(fenced):
    path = learned(repo=[5000] * 5, parts={"": [800] * 5, "a": [2400] * 5})

    with check_line.slot(path, picking("a"), limits=limits, wait=False) as taken:
        assert check_line.holder(path)["expect_mib"] == 2400
        assert checking.lock_fields(taken) == {"check_lock": 1, "estimate_mib": 2400,
                                               "measure": check_line.system_measure()}
    with check_line.slot(path, picking("a"), limits=lambda: limits(by_package=False),
                         wait=False) as taken:
        assert check_line.holder(path)["expect_mib"] == 5000
        assert checking.lock_fields(taken) == {"check_lock": 1}


def test_the_lines_name_the_estimate_and_both_headroom_figures(fenced, holder):
    path = learned(repo=[5000] * 5, parts={"": [800] * 5, "a": [2400] * 5})
    other = hold(holder, 1, memory_mib=7168)

    with pytest.raises(check_line.NotFree) as caught, check_line.slot(
            path, picking("a"), memory_mib=7168, limits=limits, wait=False,
            available=lambda: 10000):
        pass
    assert caught.value.words.endswith(
        "; 9.8G available, 10.8G needed (its pick's estimate 2.3G, 4.0G reserve and "
        "4.5G for the rest of the machine)")

    reads = iter([10000])
    said: list[str] = []
    with check_line.slot(path, picking("a"), memory_mib=7168, limits=limits,
                         say=said.append, available=lambda: next(reads, 11104)) as taken:
        assert checking.lock_fields(taken)["estimate_mib"] == 2400
    assert said[0] == ("check lock 2 of 2 is free; waiting for memory: 9.8G available, "
                       "a check needs 10.8G (its pick's estimate 2.3G, 4.0G reserve and "
                       "4.5G for the rest of the machine); read every 0.5 s")
    assert said[1].endswith(" s, beside proj-a/other B1 (10.8G available, 10.8G needed)")
    other.stdin.close()


# -- a pre-check part's and a held command's own figure -----------------------------------

@pytest.mark.parametrize("named, key", [
    ({"step": "check"}, "check"), ({"step": "check", "part": "x", "name": "y"}, "check"),
    ({"step": "precheck", "part": "tests:a"}, "precheck:tests:a"),
    ({"step": "precheck"}, "precheck"),
    ({"step": "hold", "name": "static"}, "hold:static"), ({}, None)])
def test_a_runs_peaks_are_kept_under_its_step_and_its_part_or_name(named, key):
    assert check_line.peaks_key(named) == key


PART = {"step": "precheck", "part": "tests:a"}
COMMAND = {"step": "hold", "name": "static"}


@pytest.mark.parametrize("named", [PART, COMMAND])
def test_a_parts_peak_is_recorded_and_read_under_its_own_key(fenced, tmp_path, monkeypatch,
                                                             named):
    monkeypatch.setattr(check_line, "SAMPLE_S", 0.05)
    key = check_line.peaks_key(named)
    record = {**fields(), **named}
    root, _ = tree(tmp_path)
    assert run(tmp_path, record, [{"kids": [kid("a", root)], "grow_mib": 30}]) == 0
    assert list(peaks()["proj-a"]) == [key]
    for mib in (3000, 3100, 3200, 3300):
        check_line.remember_peak(lock(), "proj-a", key, mib,
                                 measure=check_line.system_measure())
    on = limits(by_package=True, need_mib=9728)
    assert check_line.own_need(lock(), record, on).estimate_mib == 3300


def test_a_block_may_say_its_runs_peak_is_not_one_to_keep(fenced):
    with check_line.slot(lock(), {**fields(), **PART}) as taken, \
            check_line.sampling(taken.path) as found:
        found.peak_mib = 900
        found.unrecorded = "it runs on"
    assert not check_line.peaks_file(lock(), check_line.system_measure()).exists()


@pytest.mark.parametrize("named", [PART, COMMAND])
@pytest.mark.parametrize("by_package", [False, True])
def test_a_part_with_too_few_peaks_is_admitted_on_need_mib_and_keeps_that_room(
        fenced, named, by_package):
    """Other parts' peaks, and with `by_package` off its own, say nothing of it."""
    for key, runs in (("precheck:tests:b", 9), ("check", 9),
                      (check_line.peaks_key(named), 4 if by_package else 9)):
        for _ in range(runs):
            check_line.remember_peak(lock(), "proj-a", key, 700,
                                     measure=check_line.system_measure())
    on = limits(by_package=by_package, need_mib=9728)
    record = {**fields(), **named}
    assert check_line.own_need(lock(), record, on) is None
    with check_line.slot(lock(), record, limits=lambda: on) as taken:
        assert check_line.holder(taken.path)["expect_mib"] == 9728


def test_a_part_with_enough_peaks_keeps_room_for_its_own_highest(fenced):
    for mib in (500, 600, 700, 600, 500):
        check_line.remember_peak(lock(), "proj-a", "precheck:tests:a", mib,
                                 measure=check_line.system_measure())
    on = limits(by_package=True, need_mib=9728)
    with check_line.slot(lock(), {**fields(), **PART}, limits=lambda: on) as taken:
        assert check_line.holder(taken.path)["expect_mib"] == 700
