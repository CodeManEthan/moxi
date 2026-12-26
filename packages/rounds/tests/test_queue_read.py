"""The one reader in rounds of the launcher's queue: what it tells apart, the rule that
ties a job to a round's work, and that nothing else in the package asks the launcher
for its jobs."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

import moxi_rounds
from moxi_rounds import notice_timer, queue_read
from moxi_rounds.errors import RoundsError

NAME = "proj-a/a-round"


class Launcher:
    """A stand-in for the launcher's API at interface 7: `jobs` as `stage_jobs` gives
    them, `asked` each `ended_since` it was asked from, and `fails` what it raises."""

    def __init__(self, jobs=(), *, fails: Exception | None = None):
        self.jobs = list(jobs)
        self.asked: list[str] = []
        self.fails = fails
        self.loads: list[dict] = []

    def stage_jobs(self, ended_since: str):
        self.asked.append(ended_since)
        if self.fails is not None:
            raise self.fails
        return tuple(self.jobs)

    def running(self):
        return ({"cwd": "/work/a-place"},)


def stand_in(monkeypatch, launcher: Launcher | None = None, *, installed: bool = True,
             old: str | None = None) -> Launcher:
    """Put `launcher` in place of the launcher's API, as `moxi.modules` gives it:
    `installed` false for none, `old` the reason of one older than interface 7."""
    launcher = Launcher() if launcher is None else launcher
    available, real_load = queue_read.modules.available, queue_read.modules.load

    def load(name, *, interface=None):
        if name != "launcher":
            return real_load(name, interface=interface)
        launcher.loads.append({"name": name, "interface": interface})
        if old is not None:
            return SimpleNamespace(ok=False, reason=old)
        return SimpleNamespace(ok=True, api=launcher)

    monkeypatch.setattr(queue_read.modules, "available",
                        lambda name: installed if name == "launcher" else available(name))
    monkeypatch.setattr(queue_read.modules, "load", load)
    return launcher


def job(job_id="job-1", state="running", *, name=NAME, stage="B1", step="build",
        work_dir=None, ended_at=None, **more) -> dict:
    """A job as `stage_jobs` gives it at interface 7, with the fields of a later
    interface in `more`."""
    return {"job_id": job_id, "state": state, "work_dir": work_dir, "round": name,
            "stage": stage, "step": step, "ended_at": ended_at, **more}


class Busy(Exception):
    """The launcher's refusal of a store held past the read's time limit."""


# -- what a read tells apart -------------------------------------------------------------

def test_a_launcher_that_is_not_installed_is_never_loaded_and_says_so(monkeypatch):
    launcher = stand_in(monkeypatch, installed=False)

    found = queue_read.read("2026-01-01T00:00:00Z")

    assert (found.how, found.ok, found.jobs) == (queue_read.NOT_INSTALLED, False, ())
    assert found.reason == "the launcher is not installed"
    assert launcher.loads == [] and launcher.asked == []


@pytest.mark.parametrize("reason, words", [
    ("it offers interfaces 1 to 6", "it offers interfaces 1 to 6"),
    ("", "it is older than interface 7")])
def test_a_launcher_older_than_interface_7_can_t_be_read_and_says_why(monkeypatch, reason,
                                                                       words):
    launcher = stand_in(monkeypatch, old=reason)

    found = queue_read.read("2026-01-01T00:00:00Z")

    assert (found.how, found.jobs) == (queue_read.UNREADABLE, ())
    assert found.reason == f"the launcher can't be read: {words}"
    assert launcher.loads == [{"name": "launcher", "interface": 7}]
    assert launcher.asked == []


@pytest.mark.parametrize("fails, words", [
    (Busy("the launch log is busy: database is locked"),
     "the launch log is busy: database is locked"),
    (ValueError("the store was written by a newer launcher"),
     "the store was written by a newer launcher"),
    (OSError(), "OSError")])
def test_a_busy_too_new_or_raising_store_can_t_be_read_and_says_why(monkeypatch, fails,
                                                                    words):
    stand_in(monkeypatch, Launcher([job()], fails=fails))

    found = queue_read.read("2026-01-01T00:00:00Z")

    assert (found.how, found.jobs, found.detail) == (queue_read.UNREADABLE, (), words)
    assert found.reason == f"the launcher can't be read: {words}"


def test_a_read_that_works_gives_the_jobs_once_and_the_launches_only_when_asked(
        monkeypatch):
    launcher = stand_in(monkeypatch, Launcher([job(), job("job-2", "waiting")]))

    found = queue_read.read("2026-01-01T00:00:00Z")
    both = queue_read.read("2026-02-01T00:00:00Z", launches=True)

    assert (found.how, found.ok, found.reason) == (queue_read.READ, True, None)
    assert [one["job_id"] for one in found.jobs] == ["job-1", "job-2"]
    assert found.launches == ()
    assert both.launches == ({"cwd": "/work/a-place"},)
    assert launcher.asked == ["2026-01-01T00:00:00Z", "2026-02-01T00:00:00Z"]


def test_the_notice_pass_reads_through_it_in_its_own_words(monkeypatch):
    stand_in(monkeypatch, installed=False)
    assert notice_timer._read_launcher("2026-01-01T00:00:00Z") == ((), ())

    stand_in(monkeypatch, old="")
    with pytest.raises(RoundsError, match=re.escape(
            "the launcher can't be read (it is older than interface 7)")):
        notice_timer._read_launcher("2026-01-01T00:00:00Z")

    stand_in(monkeypatch, Launcher(fails=Busy("busy")))
    with pytest.raises(RoundsError, match=re.escape("the launcher can't be read (busy)")):
        notice_timer._read_launcher("2026-01-01T00:00:00Z")

    stand_in(monkeypatch, Launcher([job()]))
    jobs, launches = notice_timer._read_launcher("2026-01-01T00:00:00Z")
    assert [one["job_id"] for one in jobs] == ["job-1"] and len(launches) == 1


# -- the tie -----------------------------------------------------------------------------

def test_a_job_is_tied_by_the_round_and_stage_it_records():
    tied = queue_read.tied

    assert tied(job(), name=NAME, stage="B1")
    assert tied(job(name=None), name=NAME, stage="B1")
    assert not tied(job(name="proj-a/other"), name=NAME, stage="B1")
    assert not tied(job(stage="B2"), name=NAME, stage="B1")
    # A recorded round and stage decide; the folder is not asked.
    assert not tied(job(stage="B2", work_dir="/work/a"), name=NAME, stage="B1",
                    places=("/work/a",))


def test_a_job_that_records_no_round_is_tied_by_its_work_place(tmp_path):
    work_dir = tmp_path / "work"
    work_dir.mkdir()
    bare = job(name=None, stage=None, step=None, work_dir=str(work_dir))

    assert queue_read.tied(bare, name=NAME, stage="B1", places=(work_dir,))
    assert not queue_read.tied(bare, name=NAME, stage="B1", places=(tmp_path / "else",))
    assert not queue_read.tied(bare, name=NAME, stage="B1")


def test_a_place_reached_through_a_symlink_is_the_same_place(tmp_path):
    work_dir = tmp_path / "work"
    work_dir.mkdir()
    link = tmp_path / "link"
    try:
        link.symlink_to(work_dir, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("this system makes no symlink here")
    bare = job(name=None, stage=None, step=None, work_dir=str(link))

    assert queue_read.tied(bare, name=NAME, stage="B1", places=(work_dir,))


def test_a_place_spelled_in_another_case_is_the_same_where_case_folds(
        monkeypatch):
    monkeypatch.setattr(queue_read.accounts, "_CASELESS", True)
    bare = job(name=None, stage=None, step=None, work_dir="/WORK/proj-a")

    assert queue_read.tied(bare, name=NAME, stage="B1", places=("/work/Proj-A",))
    assert queue_read.same_place("/work/PROJ-A", "/work/proj-a")
    assert not queue_read.same_place(None, "/work/proj-a")


def test_a_round_s_own_step_ties_a_job_of_its_round_and_step_with_no_stage(tmp_path):
    def tied(one):
        return queue_read.tied(one, name=NAME, stage=None, step="design",
                               places=(tmp_path,))

    assert tied(job(stage=None, step="design"))
    assert tied(job(stage=None, step=None))
    assert not tied(job(stage=None, step="retro"))
    assert not tied(job(stage="B1", step="design"))
    assert not tied(job(name="proj-a/other", stage=None, step="design"))
    assert tied(job(name=None, stage=None, step=None, work_dir=str(tmp_path)))


def test_open_ended_and_failed_after_a_time():
    assert queue_read.is_open(job(state="held"))
    assert not queue_read.is_open(job(state="failed"))
    failed = job(state="failed", ended_at="2026-03-02T10:00:00Z")
    assert queue_read.ended_after(failed, "2026-03-02T09:59:59Z")
    assert not queue_read.ended_after(failed, "2026-03-02T10:00:00Z")
    assert not queue_read.ended_after(job(), "2026-03-02T09:00:00Z")
    assert not queue_read.ended_after(failed, None)
    assert queue_read.entry(failed) == {"job": "job-1", "state": "failed", "step": "build",
                                        "ended": "2026-03-02T10:00:00Z", "requeued": None}
    assert queue_read.field(SimpleNamespace(state="running"), "state") == "running"


def test_an_entry_carries_a_re_queue_only_where_the_row_says_so():
    at = "2026-03-02T10:05:00Z"
    # An older launcher's row, at interface 7 or 16: no re-queue is read from its reason.
    assert queue_read.entry(job(state="waiting"))["requeued"] is None
    assert queue_read.entry(job(state="waiting", reason="requeued-until 10:05",
                                requeues=2))["requeued"] is None
    assert queue_read.entry(job(state="waiting", reason="requeued lost", requeues=1,
                                requeued=False, requeue_at=None))["requeued"] is None
    assert queue_read.entry(job(state="waiting", requeues=2, requeued=True,
                                requeue_at=at))["requeued"] == {"count": 2, "at": at}
    # A quota card's re-queue: not counted, no time.
    assert queue_read.entry(job(state="waiting", requeues=0, requeued=True,
                                requeue_at=None))["requeued"] == {"count": 0, "at": None}


def test_a_time_is_due_at_or_after_it_and_one_unread_never_is():
    now = datetime(2026, 3, 2, 10, 5, tzinfo=timezone.utc)
    assert queue_read.due("2026-03-02T10:05:00Z", now)
    assert queue_read.due("2026-03-02T10:04:59Z", now)
    assert not queue_read.due("2026-03-02T10:05:01Z", now)
    assert not queue_read.due("soon", now) and not queue_read.due(None, now)


# -- one reader --------------------------------------------------------------------------

def test_only_this_module_of_the_package_asks_the_launcher_for_its_jobs():
    package = Path(moxi_rounds.__file__).parent
    asking = sorted(path.relative_to(package).as_posix()
                    for path in package.rglob("*.py")
                    if re.search(r"\bstage_jobs\s*\(", path.read_text(encoding="utf-8")))

    assert asking == ["queue_read.py"]
