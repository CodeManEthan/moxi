"""The measure a run's memory is read in (`check_line.system_measure`): each process's
PSS where the system gives it, else its RSS, named with every figure, and the peaks kept
one measure to a file. Fake processes stand in for psutil's, each with a known PSS and
RSS, so this runs alike on every system; every lock and file is in the test's own state
folder."""

from __future__ import annotations

import json
import os
from types import SimpleNamespace

import psutil
import pytest
from moxi import proc
from moxi_dev.testing import PROC_WAIT_S, wait_for
from test_check_slots import fields, lock

from moxi_rounds import check_line

MIB = 1024 * 1024
REAL_PROCESS = psutil.Process


class FakeProcess:
    """A process of a fake tree: `tree` maps each pid to its spec, `{"pss", "rss",
    "name", "parent", "refuses", "gone"}`; the first pid is the run's first process.
    `platform` decides whether `memory_full_info` carries a `pss` figure. This process
    read with no pid is fake too; any other pid is psutil's own."""

    tree: dict = {}
    platform = "linux"
    reads = 0

    def __new__(cls, pid: int | None = None):
        if pid is not None and pid not in cls.tree:
            return REAL_PROCESS(pid)
        return super().__new__(cls)

    def __init__(self, pid: int | None = None):
        self.pid = os.getpid() if pid is None else pid

    def _spec(self) -> dict:
        return FakeProcess.tree.get(self.pid, {"pss": 1, "rss": 1, "name": "me"})

    def children(self, *, recursive: bool = False):
        assert recursive
        return [FakeProcess(pid) for pid in list(FakeProcess.tree)[1:]]

    def memory_info(self):
        spec = self._spec()
        if spec.get("gone"):
            raise psutil.NoSuchProcess(self.pid)
        return SimpleNamespace(rss=spec["rss"] * MIB)

    def memory_full_info(self):
        spec = self._spec()
        FakeProcess.reads += 1
        if spec.get("gone"):
            raise psutil.NoSuchProcess(self.pid)
        if spec.get("refuses"):
            raise psutil.AccessDenied(self.pid)
        if FakeProcess.platform == "linux":
            return SimpleNamespace(rss=spec["rss"] * MIB, uss=spec["pss"] * MIB,
                                   pss=spec["pss"] * MIB)
        return SimpleNamespace(rss=spec["rss"] * MIB, uss=spec["pss"] * MIB)

    def is_running(self) -> bool:
        return True

    def name(self) -> str:
        return self._spec()["name"]

    def ppid(self) -> int:
        return self._spec().get("parent", 1)

    def status(self) -> str:
        return psutil.STATUS_RUNNING

    def cwd(self) -> str:
        return os.getcwd()


@pytest.fixture
def fake_tree(monkeypatch):
    """Fake processes in place of psutil's, the first always alive; the measure read
    again for each test."""
    monkeypatch.setattr(psutil, "Process", FakeProcess)
    monkeypatch.setattr(proc, "alive", lambda first: True)
    monkeypatch.setattr(FakeProcess, "reads", 0)
    check_line.system_measure.cache_clear()

    def build(platform: str = "linux", **more: dict) -> proc.ProcId:
        specs = {101: {"pss": 100, "rss": 300, "name": "first"},
                 102: {"pss": 100, "rss": 300, "name": "worker", "parent": 101},
                 103: {"pss": 100, "rss": 300, "name": "worker", "parent": 101}}
        for pid, spec in more.items():
            specs[int(pid.removeprefix("p"))] = spec
        monkeypatch.setattr(FakeProcess, "tree", specs)
        monkeypatch.setattr(FakeProcess, "platform", platform)
        return proc.ProcId(101, 1.0)

    yield build
    check_line.system_measure.cache_clear()


@pytest.mark.parametrize(("platform", "measure", "mib"), [
    ("linux", "pss", 300), ("darwin", "rss", 900), ("win32", "rss", 900)])
def test_a_tree_reads_in_its_systems_measure(fenced, fake_tree, tmp_path, platform, measure, mib):
    first = fake_tree(platform)

    assert check_line.system_measure() == measure
    assert check_line.tree_mib(first) == check_line.Reading(mib, measure)
    reading, parts = check_line.tree_parts(first, ["a"], "pkg/{name}", root=str(tmp_path))
    assert reading == check_line.Reading(mib, measure)
    assert set(parts) == {101, 102, 103}


def record_where(lock_path, test) -> dict | None:
    """The holder record of the place whose lock file is `lock_path`, read once, when it
    is there and `test` holds of it; else None, for a wait to read as not yet."""
    found = check_line.read_holder(lock_path)
    return found if found is not None and test(found) else None


def test_a_refused_pss_read_gives_no_figure(fenced, fake_tree, tmp_path, monkeypatch,
                                            capsys):
    first = fake_tree(p104={"pss": 100, "rss": 300, "name": "ssh-agent", "parent": 101,
                            "refuses": True})
    assert check_line.tree_mib(first) == check_line.Reading(None, "pss", "104 ssh-agent")
    reading, _parts = check_line.tree_parts(first, ["a"], "pkg/{name}", root=str(tmp_path))
    assert reading == check_line.Reading(None, "pss", "104 ssh-agent")

    # A process gone mid-read is left out, as before.
    first = fake_tree(p104={"pss": 100, "rss": 300, "name": "gone", "gone": True})
    assert check_line.tree_mib(first) == check_line.Reading(300, "pss")

    # The holder's samples: a figure first, then a refusal; the run records no peak.
    first = fake_tree()
    monkeypatch.setattr(check_line, "SAMPLE_S", 0.02)
    output = tmp_path / "check.log"
    output.write_text("", encoding="utf-8")
    with check_line.slot(lock(), fields(), wait=False) as taken:
        check_line.update_holder(taken.path, output=str(output))
        check_line.name_first(taken.path, first)
        with check_line.sampling(taken.path) as found:
            wait_for(lambda: record_where(taken.path, lambda r: r.get("use_mib") == 300),
                     PROC_WAIT_S, what="a sample with a figure")
            FakeProcess.tree[102]["refuses"] = True
            wait_for(lambda: record_where(taken.path,
                                          lambda r: "use_mib" in r and r["use_mib"] is None),
                     PROC_WAIT_S, what="a sample with no figure")
            seen = FakeProcess.reads
            wait_for(lambda: FakeProcess.reads >= seen + 9, PROC_WAIT_S,
                     what="more samples with no figure")
            record = wait_for(lambda: record_where(taken.path, lambda _r: True),
                              PROC_WAIT_S, what="the holder record")
            assert record["use_mib"] is None and record["measure"] == "pss"
            assert check_line.Held(1, record).use_mib is None
    assert found.peak_mib == 300 and found.unrecorded is not None
    for measure in ("pss", "rss"):
        assert not check_line.peaks_file(lock(), measure).exists()
        assert not check_line.package_peaks_file(lock(), measure).exists()
    said = capsys.readouterr().err.splitlines()
    assert said == ["the run's memory could not be read page by page (102 worker "
                    "refused); its peak is not recorded"]


def test_a_sampler_that_fails_says_so_once_and_records_no_peak(fenced, fake_tree, tmp_path,
                                                               monkeypatch, capsys):
    first = fake_tree()
    monkeypatch.setattr(check_line, "SAMPLE_S", 0.02)
    output = tmp_path / "check.log"

    def broken(_first):
        raise RuntimeError("no reading")

    monkeypatch.setattr(check_line, "tree_mib", broken)
    with check_line.slot(lock(), fields(), wait=False) as taken:
        check_line.update_holder(taken.path, output=str(output))
        check_line.name_first(taken.path, first)
        with check_line.sampling(taken.path) as found:
            wait_for(lambda: found.unrecorded is not None, PROC_WAIT_S,
                     what="the sampler to fail")
    assert capsys.readouterr().err.splitlines() == [
        "the run's memory sampler stopped (RuntimeError('no reading')); its peak is not "
        "recorded"]
    assert not check_line.peaks_file(lock(), "pss").exists()


def test_peaks_are_kept_by_measure(fenced):
    path = lock()
    check_line.remember_peak(path, "proj-a", "check", 500, measure="pss")
    check_line.remember_parts(path, "proj-a", "check", {"": 200, "a": 500}, measure="pss")
    assert check_line.peaks_file(path, "pss").name == "check.peaks.pss.json"
    assert check_line.package_peaks_file(path, "pss").name == "check.package-peaks.pss.json"
    assert not check_line.peaks_file(path, "rss").exists()
    assert not check_line.package_peaks_file(path, "rss").exists()

    check_line.remember_peak(path, "proj-a", "check", 900, measure="rss")
    check_line.remember_parts(path, "proj-a", "check", {"a": 900}, measure="rss")
    assert check_line.peaks_file(path, "rss").name == check_line.PEAKS_FILE
    assert check_line.package_peaks_file(path, "rss").name == check_line.PACKAGE_PEAKS_FILE
    read = {measure: (json.loads(check_line.peaks_file(path, measure).read_text("utf-8")),
                      json.loads(check_line.package_peaks_file(path, measure)
                                 .read_text("utf-8")))
            for measure in ("pss", "rss")}
    assert read["pss"] == ({"proj-a": {"check": [500]}},
                           {"proj-a": {"check": {"": [200], "a": [500]}}})
    assert read["rss"] == ({"proj-a": {"check": [900]}},
                           {"proj-a": {"check": {"a": [900]}}})
    with pytest.raises(ValueError, match="no such measure"):
        check_line.peaks_file(path, "uss")


@pytest.mark.parametrize("rss_peak", [100, 9000])
def test_old_rss_peaks_do_not_count_for_pss(fenced, monkeypatch, rss_peak):
    monkeypatch.setattr(check_line, "system_measure", lambda: "pss")
    path = lock()
    record = {"repo": "proj-a", "step": "check", "pick": ["a", "b"]}
    for _ in range(20):
        check_line.remember_peak(path, "proj-a", "check", rss_peak, measure="rss")
        check_line.remember_parts(path, "proj-a", "check", {"": rss_peak, "a": rss_peak},
                                  measure="rss")
    for peak in (1000, 2000, 3000, 4000):
        check_line.remember_peak(path, "proj-a", "check", peak, measure="pss")
        check_line.remember_parts(path, "proj-a", "check", {"a": peak + 1000},
                                  measure="pss")

    assert check_line.expected_mib(path, "proj-a", "check", measure="pss") is None
    assert check_line.estimate_mib(path, record, measure="pss") is None
    figures = check_line.Limits(at_once=2, need_mib=6000, reserve_growth=True)

    def limits():
        return figures

    with check_line.slot(path, fields(), limits=limits, wait=False) as taken:
        held = check_line.Held(1, check_line.holder(taken.path))
        assert held.measure == "pss" and held.expect_mib is None
        assert check_line.growth_mib(held, 6000) == 6000

    check_line.remember_peak(path, "proj-a", "check", 2500, measure="pss")
    check_line.remember_parts(path, "proj-a", "check", {"a": 5500}, measure="pss")
    assert check_line.expected_mib(path, "proj-a", "check", measure="pss") == 4000
    # Part "a" reads its own five; "" and the unseen "b" read the repo's PSS figure.
    assert check_line.estimate_mib(path, record, measure="pss") == 5500
    assert check_line.estimate_mib(path, {**record, "pick": ["b"]}, measure="pss") == 4000
    with check_line.slot(path, fields(), limits=limits, wait=False) as taken:
        record = check_line.holder(taken.path)
        assert record["measure"] == "pss" and record["expect_mib"] == 4000
