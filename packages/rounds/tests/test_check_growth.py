"""What a running check uses and is expected to reach: the holder's samples of its run's
memory (`check_line.tree_mib`, `check_line.sampling`), the peaks file beside the check
lock (`check_line.remember_peak`, `check_line.expected_mib`), and the expected peak a
holder record carries, with the default peak figures and with `check_lock.peak_runs` and
`check_lock.peak_min_runs` set in rounds' config. Real processes on every system; every
lock and file is in the test's own state folder."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
import threading
from pathlib import Path
from types import SimpleNamespace

import psutil
import pytest
from moxi import proc
from moxi_dev.testing import PROC_WAIT_S, wait_for
from test_check_slots import fields, lock

from moxi_rounds import check_line, checking, settings, write

PY = sys.executable

#: Holds 64 MiB, starts a grandchild that holds 64 MiB too, prints the grandchild's pid
#: once both hold it, then waits for stdin to close.
PARENT = textwrap.dedent("""
    import subprocess, sys
    held = b"\\x01" * (64 << 20)
    child = subprocess.Popen(
        [sys.executable, "-c",
         "import sys; held = b'\\\\x01' * (64 << 20); print('ready', flush=True); "
         "sys.stdin.read()"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    assert child.stdout.readline().strip() == "ready"
    print(child.pid, flush=True)
    sys.stdin.read()
    child.stdin.close()
    child.wait()
    """)


def test_tree_mib_sums_a_run_and_its_descendants(fenced):
    parent = subprocess.Popen([PY, "-c", PARENT], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, text=True)
    try:
        grandchild = int(parent.stdout.readline())
        first = proc.identity(parent.pid)
        assert first is not None and proc.identity(grandchild) is not None

        reading = check_line.tree_mib(first)
        assert reading.mib >= 128 and reading.measure == check_line.system_measure()
    finally:
        parent.stdin.close()
        parent.wait(timeout=PROC_WAIT_S)
        parent.stdout.close()

    wait_for(lambda: proc.identity(grandchild) is None
             or not proc.alive(proc.identity(grandchild)), PROC_WAIT_S,
             what="the grandchild to end")
    assert check_line.tree_mib(first) is None


class Member:
    """A stubbed process of a run's tree: reads `mib` MiB in either measure, or raises
    `fails` at its read; `ended` makes it read as ended right after its read, `"gone"`
    (`is_running()` False) or `"zombie"`."""

    def __init__(self, pid: int, *, mib: int = 64, fails: type | None = None,
                 ended: str | None = None):
        self.pid, self.mib, self.fails, self.ended = pid, mib, fails, ended

    def _bytes(self) -> int:
        if self.fails is not None:
            raise self.fails(self.pid)
        return self.mib << 20

    def memory_info(self):
        return SimpleNamespace(rss=self._bytes())

    def memory_full_info(self):
        found = self._bytes()
        return SimpleNamespace(rss=found, pss=found)

    def is_running(self) -> bool:
        return self.ended != "gone"

    def status(self) -> str:
        return psutil.STATUS_ZOMBIE if self.ended == "zombie" else psutil.STATUS_RUNNING

    def ppid(self) -> int:
        return 201

    def cwd(self) -> str:
        return os.getcwd()

    def name(self) -> str:
        return "member"


@pytest.mark.parametrize("measure", [check_line.PSS, check_line.RSS])
def test_a_tree_none_of_whose_members_yields_a_reading_reads_none(fenced, monkeypatch,
                                                                    measure):
    unread = [Member(201, fails=psutil.NoSuchProcess),
              Member(202, ended="gone"), Member(203, ended="zombie")]
    if measure == check_line.RSS:
        unread.append(Member(204, fails=psutil.AccessDenied))
    members = list(unread)
    monkeypatch.setattr(check_line, "_members", lambda first: members)
    monkeypatch.setattr(check_line, "system_measure", lambda: measure)
    monkeypatch.setattr(psutil, "WINDOWS", False)  # a zombie is read where psutil has one
    first = proc.ProcId(201, 1.0)

    assert check_line.tree_mib(first) is None
    assert check_line.tree_parts(first, ["a"], "pkg/{name}") is None

    members.append(Member(205))
    assert check_line.tree_mib(first) == check_line.Reading(64, measure)
    assert check_line.tree_parts(first, ["a"], "pkg/{name}") == (
        check_line.Reading(64, measure), {205: ""})


@pytest.mark.parametrize("measure", [check_line.PSS, check_line.RSS])
def test_a_windows_read_asks_no_status(fenced, monkeypatch, measure):
    asked = []

    class Unasked(Member):
        def status(self) -> str:
            asked.append(self.pid)
            return super().status()

    members = [Unasked(201), Unasked(202, ended="gone")]
    monkeypatch.setattr(check_line, "_members", lambda first: members)
    monkeypatch.setattr(check_line, "system_measure", lambda: measure)
    monkeypatch.setattr(psutil, "WINDOWS", True)
    first = proc.ProcId(201, 1.0)

    assert check_line.tree_mib(first) == check_line.Reading(64, measure)
    assert check_line.tree_parts(first, ["a"], "pkg/{name}") == (
        check_line.Reading(64, measure), {201: ""})
    assert asked == []


def test_tree_mib_of_a_pid_now_naming_another_process_is_none(fenced):
    me = proc.identity(os.getpid())
    assert check_line.tree_mib(proc.ProcId(me.pid, me.started - 3600)) is None


#: A check that holds 64 MiB until the holder record `argv[1]` shows a sample of at least
#: that (or 20 s pass), copies the record to `argv[2]`, and ends.
SAMPLED = textwrap.dedent("""
    import json, pathlib, sys, time
    held = b"\\x01" * (64 << 20)
    record, out = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        try:
            found = json.loads(record.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            found = {}
        if found.get("use_mib", 0) >= 64:
            break
        time.sleep(0.02)
    out.write_text(json.dumps(found), encoding="utf-8")
    """)


def test_sampling_writes_use_and_peak_and_remembers_the_peak(fenced, tmp_path,
                                                            monkeypatch):
    monkeypatch.setattr(check_line, "SAMPLE_S", 0.05)
    out = tmp_path / "record.json"

    with check_line.slot(lock(), fields(), wait=False) as taken:
        code, _duration_s = checking.run_held(
            taken, [PY, "-c", SAMPLED, str(check_line.holder_file(taken.path)), str(out)],
            cwd=tmp_path, output=tmp_path / "check.log", timeout_s=60)

    assert code == 0
    record = json.loads(out.read_text(encoding="utf-8"))
    assert record["use_mib"] >= 64 and record["peak_mib"] >= record["use_mib"]
    assert record["measure"] == check_line.system_measure()
    peaks = json.loads(check_line.peaks_file(lock(), check_line.system_measure()).read_text(encoding="utf-8"))
    [peak] = peaks["proj-a"]["check"]
    assert peak >= record["peak_mib"]


def test_run_held_passes_the_cap_and_every_existing_run_option(fenced, tmp_path,
                                                              monkeypatch):
    called = {}

    def run(argv, **options):
        called.update(argv=argv, **options)
        options["on_start"](proc.identity(os.getpid()))
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr(proc, "run", run)
    cap = object()
    output = tmp_path / "check.log"
    with check_line.slot(lock(), fields(), wait=False) as taken:
        code, _duration_s = checking.run_held(
            taken, [PY, "-c", "pass"], cwd=tmp_path, output=output, timeout_s=60,
            fix="fix it", cap=cap)

    assert code == 0
    assert called["argv"] == [PY, "-c", "pass"]
    assert called["timeout_s"] == 60 and called["cwd"] == tmp_path
    assert called["output"] == output and called["first_signal"] == "SIGINT"
    assert called["grace_s"] == checking.GRACE_S and called["tag"] == taken.tag
    assert called["end_leftovers"] is True and called["cap"] is cap
    assert callable(called["on_start"]) and not any(
        key.startswith("GIT_") for key in called["env"])


def test_a_windows_job_memory_end_is_recorded():
    plan = SimpleNamespace(cap=proc.Cap(128), backend="job")

    assert checking.cap_fields(plan, 0xC0000017) == {
        "cap_mib": 128, "cap_end": "memory"}


WATCH_LINE = (b"moxi capwatch: ended the run (pid 4242) for memory: it and its "
              b"descendants held 512 MiB, past its 128 MiB cap, in 2 samples a second "
              b"apart\n")


@pytest.mark.parametrize("code", [-15, -9])
def test_a_watch_memory_end_is_read_from_the_runs_output(tmp_path, code):
    plan = SimpleNamespace(cap=proc.Cap(128), backend="watch")
    output = tmp_path / "check.log"
    output.write_bytes(b"x" * 100_000 + b"\n" + WATCH_LINE)

    assert checking.cap_fields(plan, code, output) == {"cap_mib": 128, "cap_end": "memory"}


@pytest.mark.parametrize(("code", "said"), [(-9, b"killed\n"), (1, WATCH_LINE),
                                            (None, WATCH_LINE)])
def test_a_watch_run_with_no_memory_end_records_only_its_figure(tmp_path, code, said):
    plan = SimpleNamespace(cap=proc.Cap(128), backend="watch")
    output = tmp_path / "check.log"
    output.write_bytes(said)

    assert checking.cap_fields(plan, code, output) == {"cap_mib": 128}
    assert checking.cap_fields(plan, code, tmp_path / "gone.log") == {"cap_mib": 128}


def test_a_run_too_short_to_sample_remembers_no_peak(fenced, tmp_path):
    with check_line.slot(lock(), fields(), wait=False) as taken:
        checking.run_held(taken, [PY, "-c", "pass"], cwd=tmp_path,
                          output=tmp_path / "check.log", timeout_s=60)

    assert not check_line.peaks_file(lock(), check_line.system_measure()).exists()


def test_the_peaks_file_keeps_the_last_twenty_and_starts_afresh_when_unreadable(fenced):
    path = lock()
    for peak in range(1, 26):
        check_line.remember_peak(path, "proj-a", "check", peak, measure=check_line.system_measure())
    check_line.remember_peak(path, None, "ci.local", 7, measure=check_line.system_measure())

    found = json.loads(check_line.peaks_file(path, check_line.system_measure()).read_text(encoding="utf-8"))
    assert found == {"proj-a": {"check": list(range(6, 26))}, "": {"ci.local": [7]}}

    for broken in ("{not json", json.dumps({"proj-a": {"check": ["x"]}}), "[]"):
        check_line.peaks_file(path, check_line.system_measure()).write_text(broken, encoding="utf-8")
        check_line.remember_peak(path, "proj-a", "check", 9, measure=check_line.system_measure())
        assert json.loads(check_line.peaks_file(path, check_line.system_measure()).read_text(encoding="utf-8")) == {
            "proj-a": {"check": [9]}}


def test_expected_mib_needs_five_runs_then_gives_the_highest_of_the_last_twenty(fenced):
    path = lock()
    assert check_line.expected_mib(path, "proj-a", "check", measure=check_line.system_measure()) is None
    for peak in (100, 900, 300, 200):
        check_line.remember_peak(path, "proj-a", "check", peak, measure=check_line.system_measure())
    assert check_line.expected_mib(path, "proj-a", "check", measure=check_line.system_measure()) is None

    check_line.remember_peak(path, "proj-a", "check", 400, measure=check_line.system_measure())
    assert check_line.expected_mib(path, "proj-a", "check", measure=check_line.system_measure()) == 900
    assert check_line.expected_mib(path, "proj-a", "ci.local", measure=check_line.system_measure()) is None
    assert check_line.expected_mib(path, "proj-b", "check", measure=check_line.system_measure()) is None

    for _ in range(19):
        check_line.remember_peak(path, "proj-a", "check", 500, measure=check_line.system_measure())
    assert check_line.expected_mib(path, "proj-a", "check", measure=check_line.system_measure()) == 500


def test_hold_writes_expect_mib_when_known(fenced):
    path = lock()
    with check_line.slot(path, fields(), wait=False):
        assert "expect_mib" not in check_line.holder(path)
    for peak in (100, 800, 300, 200, 400):
        check_line.remember_peak(path, "proj-a", "check", peak, measure=check_line.system_measure())

    with check_line.slot(path, fields(), wait=False):
        assert check_line.holder(path)["expect_mib"] == 800
    with check_line.slot(path, {**fields(), "step": "ci.local"}, wait=False):
        assert "expect_mib" not in check_line.holder(path)


@pytest.mark.parametrize("measure", ["pss", "rss"])
@pytest.mark.parametrize("record, need_mib, expect", [
    ({"expect_mib": 3000, "memory_mib": 5000}, 9000, "expect"),
    ({"memory_mib": 5000}, 9000, 5000),
    ({}, 9000, 9000),
    ({}, 0, None),
])
def test_a_held_run_is_expected_to_reach_its_expect_mib_else_its_declared_figure(
        monkeypatch, measure, record, need_mib, expect):
    """`expect_mib` is read in this system's measure alone; a declared `memory_mib` is no
    measurement and is read in any; `need_mib` stands last, when above 0."""
    monkeypatch.setattr(check_line, "system_measure", lambda: "pss")
    held = check_line.Held(1, {write.ROUND: "r1", "stage": "B1", "measure": measure,
                               **record}, orphan=False)
    if expect == "expect":
        expect = 3000 if measure == "pss" else 5000
    assert check_line.held_expect_mib(held, need_mib) == expect
    assert check_line.growth_mib(held, need_mib) == (expect or 0)
    used = check_line.Held(1, {**held.record, "use_mib": 1000})
    assert check_line.growth_mib(used, need_mib) == max(
        0, (expect or 0) - (1000 if measure == "pss" else 0))


def test_the_peaks_keep_and_read_peak_runs_and_peak_min_runs_set_in_the_file(
        fenced, write_config, tmp_path, monkeypatch):
    write_config("[check_lock]\npeak_runs = 3\npeak_min_runs = 2\n")
    limits = checking.LockLimits(settings.load())
    figures = {"peak_runs": limits().peak_runs, "peak_min_runs": limits().peak_min_runs}
    path = lock()

    check_line.remember_peak(path, "proj-a", "check", 100, peak_runs=figures["peak_runs"], measure=check_line.system_measure())
    assert check_line.expected_mib(path, "proj-a", "check", **figures, measure=check_line.system_measure()) is None
    for peak in (900, 300, 200):
        check_line.remember_peak(path, "proj-a", "check", peak,
                                 peak_runs=figures["peak_runs"], measure=check_line.system_measure())
    assert json.loads(check_line.peaks_file(path, check_line.system_measure()).read_text(encoding="utf-8")) == {
        "proj-a": {"check": [900, 300, 200]}}
    assert check_line.expected_mib(path, "proj-a", "check", **figures, measure=check_line.system_measure()) == 900
    check_line.remember_peak(path, "proj-a", "check", 400, peak_runs=figures["peak_runs"], measure=check_line.system_measure())
    assert check_line.expected_mib(path, "proj-a", "check", **figures, measure=check_line.system_measure()) == 400

    with check_line.slot(path, fields(), limits=limits, wait=False):
        assert check_line.holder(path)["expect_mib"] == 400
    with check_line.slot(path, {**fields(), "step": "ci.local"}, limits=limits, wait=False):
        assert "expect_mib" not in check_line.holder(path)

    monkeypatch.setattr(check_line, "SAMPLE_S", 0.05)
    out = tmp_path / "record.json"
    with check_line.slot(path, fields(), limits=limits, wait=False) as taken:
        code, _duration_s = checking.run_held(
            taken, [PY, "-c", SAMPLED, str(check_line.holder_file(taken.path)), str(out)],
            cwd=tmp_path, output=tmp_path / "check.log", timeout_s=60)
    assert code == 0
    runs = json.loads(check_line.peaks_file(path, check_line.system_measure()).read_text(encoding="utf-8"))["proj-a"]
    assert runs["check"][:2] == [200, 400] and len(runs["check"]) == 3
    assert runs["check"][2] >= json.loads(out.read_text(encoding="utf-8"))["peak_mib"]


def test_update_holder_from_two_threads_keeps_every_field(fenced):
    path = lock()
    check_line.write_holder(path, {**check_line.me(), write.ROUND: "proj-a/mine"})
    me = proc.identity(os.getpid())
    start = threading.Barrier(2)

    def sampler():
        start.wait()
        for n in range(200):
            check_line.update_holder(path, use_mib=n, peak_mib=n)

    def runner():
        start.wait()
        for _ in range(200):
            check_line.name_first(path, me)
            check_line.update_holder(path, output=str(Path("check.log")))

    threads = [threading.Thread(target=sampler), threading.Thread(target=runner)]
    for one in threads:
        one.start()
    for one in threads:
        one.join(PROC_WAIT_S)

    record = check_line.read_holder(path)
    assert record["use_mib"] == record["peak_mib"] == 199
    assert record["run_pid"] == me.pid and record["output"] == "check.log"
    check_line.remove_holder(path)
