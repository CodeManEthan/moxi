"""What a build job's run counts at its settle: progress is a tree the job's runs didn't
start on or leave (`run_trees`), read from the run's own worktree and record; a context
end, a run its waiter ended past its stop included, spends `queue.context_handoffs` only
without progress, and an unasked hand-off counts toward the hand-off loop only without
it; a wall-clock end counts as any; `queue.marked_runs` bounds a build job's runs. Every
other job counts by its commits and has no bound."""
from __future__ import annotations

import subprocess
import tomllib
from importlib import resources
from pathlib import Path

import pytest
from moxi import proc

from moxi_launcher import queue, queue_store, store, tick, waiter
from test_queue_marks import commit, fire, fix_brief, git, write_handoff
from test_queue_stop_end import Launcher, build, stop_end_event, unmarked
from test_tick import (Comms, Usage, add, end_row, end_row_dead, find, notice_texts,
                       write_brief_result, write_rotation)

#: The keys a build job's run gets at its settle.
TREE_KEYS = ("start_tree", "end_tree", "start_work_tree", "end_work_tree", "progress")


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    monkeypatch.setattr(queue, "_comms_installed", lambda comms: False)
    monkeypatch.setattr(tick, "_settings", lambda: {"queue.enabled": True})
    monkeypatch.setattr(tick, "claude_stable_prefix_supported", lambda: True)


def settings(monkeypatch, **found) -> None:
    """The launcher's settings: the queue on and `found`, `queue.` before each name."""
    monkeypatch.setattr(tick, "_settings", lambda: {
        "queue.enabled": True, **{f"queue.{k}": v for k, v in found.items()}})


def work_dir(tmp_path) -> Path:
    return tmp_path / "work" / "j"


def repo(tmp_path) -> Path:
    """The job's folder, a git repository with one commit of a real file."""
    work = work_dir(tmp_path)
    work.mkdir(parents=True)
    git(work, "init", "-q", "-b", "main")
    git(work, "config", "core.autocrlf", "false")
    real(work, "start")
    return work


def real(work: Path, name: str) -> str:
    """Commit real work: a new file `name.txt`. Returns the new HEAD."""
    (work / f"{name}.txt").write_bytes(f"{name}\n".encode())
    git(work, "add", "--", f"{name}.txt")
    git(work, "commit", "-q", "-m", name)
    return git(work, "rev-parse", "HEAD")


def tree(work: Path, rev: str = "HEAD") -> str:
    return git(work, "rev-parse", f"{rev}^{{tree}}")


def build_job(tmp_path, *, git_dir: bool = True, **asked) -> queue_store.Job:
    """A running build job `j` (a build brief with a `hand_in_root` of its own), its folder
    a git repository with `git_dir`; its notify name is `lead`."""
    if git_dir:
        repo(tmp_path)
    return build(tmp_path, notify="lead", **asked)


def settle(comms: Comms | None = None) -> None:
    tick.tick(room_api=Usage(), teller=comms, launch=Launcher())


def context_end(job: queue_store.Job, comms: Comms | None = None, *,
                first_line: str = "state: left") -> queue_store.Job:
    """The running run hands off after a fired notice and ends; the tick settles it."""
    write_handoff(job, first_line)
    end_row(job.request_id, 0)
    settle(comms)
    return find("j")


def told(comms: Comms) -> list[str]:
    return [text for _, _, text in comms.sent]


def set_runs(job: queue_store.Job, runs: list[dict]) -> queue_store.Job:
    conn = store.connect()
    try:
        queue_store.update(conn, job.seq, runs=runs)
    finally:
        conn.close()
    return find("j")


# -- progress is a new tree ---------------------------------------------------------------


def test_a_build_jobs_runs_that_each_leave_a_new_tree_spend_nothing(
        tmp_path, monkeypatch):
    job = build_job(tmp_path)
    fire(monkeypatch, notice=1.0)
    for n in range(5):
        job = find("j")
        before = tree(work_dir(tmp_path))
        real(work_dir(tmp_path), f"slice-{n}")
        comms = Comms()
        job = context_end(job, comms)
        assert job.state == "running", n
        settled = job.runs[-2]
        assert settled["context_handoff"] == {"notice_at": 1.0, "spent": False}
        assert settled["progress"] is True
        assert settled["start_tree"] == before
        assert settled["end_tree"] == tree(work_dir(tmp_path))
        assert tick._context_handoffs(job.runs) == 0
        assert any("handed off after its context notice; it left a new tree: "
                   "context_handoffs not spent, 0 used, 3 left." in text
                   for text in notice_texts(job.seq)), notice_texts(job.seq)
    assert len(job.runs) == 6


def _empty(work: Path, earlier: list[str]) -> None:
    commit(work, "nothing")


def _amend(work: Path, earlier: list[str]) -> None:
    git(work, "commit", "-q", "--amend", "-m", "the same tree, reworded")


def _revert(work: Path, earlier: list[str]) -> None:
    git(work, "revert", "--no-edit", "HEAD")


def _reset(work: Path, earlier: list[str]) -> None:
    git(work, "reset", "-q", "--hard", earlier[0])


def _nothing(work: Path, earlier: list[str]) -> None:
    pass


@pytest.mark.parametrize(("do", "slices"), [
    (_empty, 1),
    (_amend, 1),
    (_revert, 1),
    (_reset, 2),
    (_nothing, 0),
    (_nothing, 1),
], ids=["empty-commit", "amend", "revert-to-first", "reset-to-earlier",
        "no-commit-first-run", "no-commit"])
def test_a_run_that_leaves_no_new_tree_spends_one(tmp_path, monkeypatch, do, slices):
    job = build_job(tmp_path)
    work = work_dir(tmp_path)
    fire(monkeypatch, notice=1.0)
    heads: list[str] = []
    for n in range(slices):
        heads.append(real(work, f"slice-{n}"))
        job = context_end(find("j"))
        assert job.runs[-2]["progress"] is True
    do(work, heads)
    comms = Comms()
    job = context_end(find("j"), comms)
    assert job.state == "running"
    settled = job.runs[-2]
    assert settled["progress"] is False
    assert settled["end_tree"] == tree(work)
    assert "spent" not in settled["context_handoff"]
    assert tick._context_handoffs(job.runs) == 1
    assert any("context_handoffs 1 used, 2 left." in text for text in notice_texts(job.seq))


def test_a_reset_to_the_tree_the_first_run_started_on_is_no_progress(
        tmp_path, monkeypatch):
    job = build_job(tmp_path)
    work = work_dir(tmp_path)
    first = tree(work)
    fire(monkeypatch, notice=1.0)
    real(work, "a")
    job = context_end(job)
    real(work, "b")
    job = context_end(job)
    git(work, "reset", "-q", "--hard", job.runs[0]["head"])
    job = context_end(job)
    assert [run["progress"] for run in job.runs[:3]] == [True, True, False]
    assert job.runs[2]["end_tree"] == first == job.runs[0]["start_tree"]


def test_a_run_that_does_nothing_on_a_commit_made_between_two_runs_spends(
        tmp_path, monkeypatch):
    job = build_job(tmp_path)
    work = work_dir(tmp_path)
    fire(monkeypatch, notice=1.0)
    real(work, "a")
    job = context_end(job)
    # Another session commits in the folder before the next run starts: the launch
    # records the HEAD it finds.
    theirs = real(work, "theirs")
    job = set_runs(job, [*job.runs[:-1], {**job.last_run, "head": theirs}])
    job = context_end(job)
    settled = job.runs[1]
    assert settled["start_tree"] == settled["end_tree"] == tree(work, theirs)
    assert settled["progress"] is False
    assert tick._context_handoffs(job.runs) == 1


def test_context_ends_before_the_first_real_commit_fail_the_job_at_the_cap(
        tmp_path, monkeypatch):
    job = build_job(tmp_path)
    work = work_dir(tmp_path)
    fire(monkeypatch, notice=1.0)
    for n in range(3):
        if n == 1:
            commit(work, "empty")
        comms = Comms()
        job = context_end(find("j"), comms)
    assert (job.state, job.reason) == ("failed", "context-handoff-loop")
    assert tick._context_handoffs(job.runs) == 3
    [text] = [one for one in told(comms) if "context-handoff-loop" in one]
    assert "3 context ends that left no new tree reached its cap" in text
    assert "verified" not in text


# -- the work tree ------------------------------------------------------------------------


def _staged_and_untracked(work: Path) -> None:
    (work / "left.txt").write_bytes(b"not committed\n")
    git(work, "add", "--", "left.txt")
    (work / "untracked.txt").write_bytes(b"not added\n")


@pytest.mark.parametrize("slices", [0, 1], ids=["first-run", "after-a-slice"])
def test_uncommitted_work_is_progress_and_spends_nothing(tmp_path, monkeypatch, slices):
    job = build_job(tmp_path)
    work = work_dir(tmp_path)
    fire(monkeypatch, notice=1.0)
    for n in range(slices):
        real(work, f"slice-{n}")
        job = context_end(find("j"))
    launched = find("j").last_run
    assert launched["start_work_tree"] == tree(work)
    _staged_and_untracked(work)
    job = context_end(find("j"))
    settled = job.runs[-2]
    assert settled["progress"] is True
    assert settled["end_tree"] == settled["start_tree"] == tree(work)
    assert settled["end_work_tree"] == tick.work_tree(str(work)) != tree(work)
    assert settled["context_handoff"] == {"notice_at": 1.0, "spent": False}
    assert tick._context_handoffs(job.runs) == 0


def test_going_on_in_a_file_already_changed_is_progress_and_stopping_is_not(
        tmp_path, monkeypatch):
    job = build_job(tmp_path)
    work = work_dir(tmp_path)
    fire(monkeypatch, notice=1.0)
    for words in (b"start\nmore\n", b"start\nmore\nand more\n"):
        (work / "start.txt").write_bytes(words)
        job = context_end(find("j"))
        assert job.runs[-2]["progress"] is True
    assert job.last_run["start_work_tree"] == job.runs[-2]["end_work_tree"]
    job = context_end(find("j"))
    assert job.runs[-2]["progress"] is False
    assert tick._context_handoffs(job.runs) == 1


def test_a_work_tree_an_earlier_run_left_is_no_progress(tmp_path, monkeypatch):
    job = build_job(tmp_path)
    work = work_dir(tmp_path)
    fire(monkeypatch, notice=1.0)
    for words in (b"one\n", b"two\n", b"one\n"):
        (work / "start.txt").write_bytes(words)
        job = context_end(find("j"))
    assert [run["progress"] for run in job.runs[:3]] == [True, True, False]
    assert job.runs[2]["end_work_tree"] == job.runs[0]["end_work_tree"]
    git(work, "checkout", "-q", "--", "start.txt")
    job = context_end(find("j"))
    assert job.runs[3]["progress"] is False
    assert job.runs[3]["end_work_tree"] == job.runs[0]["start_work_tree"] == tree(work)


def test_a_job_that_only_goes_round_with_uncommitted_work_still_ends(
        tmp_path, monkeypatch):
    fire(monkeypatch)
    job = build_job(tmp_path)
    work = work_dir(tmp_path)
    _staged_and_untracked(work)
    job = unasked(job)
    assert job.runs[0]["progress"] is True
    comms = Comms()
    for _ in range(3):
        job = unasked(find("j"), comms)
    assert [run["progress"] for run in job.runs] == [True, False, False, False]
    assert (job.state, job.reason) == ("failed", "hand-off-loop")


def test_an_ignored_file_is_no_progress(tmp_path, monkeypatch):
    job = build_job(tmp_path)
    work = work_dir(tmp_path)
    fire(monkeypatch, notice=1.0)
    (work / ".gitignore").write_bytes(b"*.log\n")
    git(work, "add", "--", ".gitignore")
    git(work, "commit", "-q", "-m", "ignore logs")
    job = context_end(find("j"))
    assert job.runs[0]["progress"] is True
    (work / "run.log").write_bytes(b"a log\n")
    job = context_end(find("j"))
    assert job.runs[1]["progress"] is False
    assert job.runs[1]["end_work_tree"] == tree(work)


def _what_is_seen(work: Path) -> dict[str, object]:
    """What a person or a build sees of `work`: its files, index, refs and status."""
    git_dir = Path(git(work, "rev-parse", "--absolute-git-dir"))
    return {"files": sorted((str(p.relative_to(work)), p.read_bytes())
                            for p in work.rglob("*") if p.is_file() and ".git" not in p.parts),
            "index": (git_dir / "index").read_bytes(),
            "refs": git(work, "for-each-ref"), "head": git(work, "rev-parse", "HEAD"),
            "status": git(work, "--no-optional-locks", "status", "--porcelain", "-z",
                          "--untracked-files=all"),
            "git_files": sorted(str(p.relative_to(git_dir)) for p in git_dir.rglob("*")
                                if p.is_file() and "objects" not in p.parts)}


def test_reading_the_work_tree_changes_nothing_but_adds_objects(tmp_path, monkeypatch):
    work = repo(tmp_path)
    temp = tmp_path / "temp"
    temp.mkdir()
    monkeypatch.setattr(tick.tempfile, "tempdir", str(temp))
    (work / "start.txt").write_bytes(b"changed\n")
    (work / "staged.txt").write_bytes(b"staged\n")
    git(work, "add", "--", "staged.txt")
    (work / "staged.txt").write_bytes(b"staged, then changed\n")
    (work / "untracked.txt").write_bytes(b"untracked\n")
    before = _what_is_seen(work)
    found = tick.work_tree(str(work))
    assert _what_is_seen(work) == before
    assert list(temp.iterdir()) == []
    listed = git(work, "ls-tree", "-r", "--name-only", found).split("\n")
    assert listed == ["staged.txt", "start.txt", "untracked.txt"]
    assert git(work, "show", f"{found}:staged.txt") == "staged, then changed"
    assert tick.work_tree(str(work)) == found
    (work / "start.txt").unlink()
    assert "start.txt" not in git(work, "ls-tree", "-r", "--name-only",
                                  str(tick.work_tree(str(work))))


def test_reading_the_work_tree_of_a_repository_with_no_index_starts_from_head(tmp_path):
    work = repo(tmp_path)
    (Path(git(work, "rev-parse", "--absolute-git-dir")) / "index").unlink()
    assert tick.work_tree(str(work)) == tree(work)
    assert tick.work_tree(str(tmp_path / "nowhere")) is None


def test_a_run_launched_without_a_work_tree_is_read_by_its_head(tmp_path, monkeypatch):
    job = build_job(tmp_path)
    work = work_dir(tmp_path)
    fire(monkeypatch, notice=1.0)
    job = set_runs(job, [{k: v for k, v in job.last_run.items()
                          if k != "start_work_tree"}])
    _staged_and_untracked(work)
    job = context_end(job)
    settled = job.runs[0]
    assert settled["progress"] is False
    assert "end_work_tree" not in settled
    assert tick._context_handoffs(job.runs) == 1


@pytest.mark.parametrize("failure", ["fails", "outlasts"])
@pytest.mark.parametrize("committed", [False, True], ids=["uncommitted", "committed"])
def test_a_work_tree_read_that_fails_or_outlasts_is_no_progress_by_itself(
        tmp_path, monkeypatch, failure, committed):
    job = build_job(tmp_path)
    work = work_dir(tmp_path)
    fire(monkeypatch, notice=1.0)
    _staged_and_untracked(work)
    if committed:
        real(work, "a")
    real_run = proc.run
    waits: list[float] = []

    def run(argv, *args, **kwargs):
        if isinstance(argv, list) and "write-tree" in argv:
            waits.append(kwargs.get("timeout_s"))
            if failure == "outlasts":
                raise subprocess.TimeoutExpired(argv, kwargs.get("timeout_s") or 0)
            return subprocess.CompletedProcess(argv, 128, b"", b"fatal: bad object")
        return real_run(argv, *args, **kwargs)

    monkeypatch.setattr(proc, "run", run)
    write_handoff(job, "state: left")
    end_row(job.request_id, 0)
    settle()
    monkeypatch.setattr(proc, "run", real_run)
    settled = find("j").runs[0]
    # A tree git gave no answer for is not known, unless the HEAD tree shows progress.
    assert settled["progress"] is (True if committed else
                                   None if failure == "outlasts" else False)
    assert "end_work_tree" not in settled
    assert waits and all(0 < wait <= tick.TREE_WAIT_S for wait in waits)


# -- a tree that can't be read --------------------------------------------------------------


def test_a_build_job_outside_git_spends_and_records_no_tree(tmp_path, monkeypatch):
    job = build_job(tmp_path, git_dir=False)
    fire(monkeypatch, notice=1.0)
    job = context_end(job)
    settled = job.runs[0]
    assert settled["progress"] is False
    assert "start_tree" not in settled and "end_tree" not in settled
    assert tick._context_handoffs(job.runs) == 1


def test_a_run_with_no_head_spends_and_records_its_end_tree(tmp_path, monkeypatch):
    job = build_job(tmp_path)
    work = work_dir(tmp_path)
    fire(monkeypatch, notice=1.0)
    last = {k: v for k, v in job.last_run.items() if k != "head"}
    job = set_runs(job, [last])
    real(work, "a")
    job = context_end(job)
    settled = job.runs[0]
    assert settled["progress"] is False
    assert settled["end_tree"] == tree(work) and "start_tree" not in settled
    assert tick._context_handoffs(job.runs) == 1


@pytest.mark.parametrize("failure", ["fails", "outlasts"])
def test_a_tree_read_that_fails_spends_and_one_that_outlasts_spends_nothing(
        tmp_path, monkeypatch, failure):
    job = build_job(tmp_path)
    work = work_dir(tmp_path)
    fire(monkeypatch, notice=1.0)
    real(work, "a")
    real_run = proc.run
    waits: list[float] = []

    def run(argv, *args, **kwargs):
        if isinstance(argv, list) and argv and str(argv[-1]).endswith("^{tree}"):
            waits.append(kwargs.get("timeout_s"))
            if failure == "outlasts":
                raise subprocess.TimeoutExpired(argv, kwargs.get("timeout_s") or 0)
            return subprocess.CompletedProcess(argv, 128, b"", b"fatal: bad object")
        return real_run(argv, *args, **kwargs)

    monkeypatch.setattr(proc, "run", run)
    write_handoff(job, "state: left")
    end_row(job.request_id, 0)
    settle()
    monkeypatch.setattr(proc, "run", real_run)
    job = find("j")
    settled = job.runs[0]
    assert settled["progress"] is (None if failure == "outlasts" else False)
    assert not set(settled) & {"start_tree", "end_tree"}
    # A tree git refused is no progress; one it gave no answer for is not known.
    assert tick._context_handoffs(job.runs) == (0 if failure == "outlasts" else 1)
    assert waits and set(waits) == {tick.TREE_WAIT_S} and tick.TREE_WAIT_S == 2.0


# -- a context stop and a waiter's end ----------------------------------------------------


def test_a_context_stop_counts_as_a_left_does(tmp_path, monkeypatch):
    job = build_job(tmp_path)
    work = work_dir(tmp_path)
    fire(monkeypatch, stop=2.0)
    real(work, "a")
    end_row(job.request_id, 0)
    comms = Comms()
    settle(comms)
    job = find("j")
    assert job.runs[0]["end"]["outcome"] == "context-stop"
    assert job.runs[0]["context_handoff"] == {"stop_at": 2.0, "spent": False}
    assert any("it left a new tree: context_handoffs not spent" in text
               for text in notice_texts(job.seq))
    commit(work, "empty")
    end_row(job.request_id, 0)
    settle()
    job = find("j")
    assert job.runs[1]["end"]["outcome"] == "context-stop"
    assert job.runs[1]["context_handoff"] == {"stop_at": 2.0}
    assert tick._context_handoffs(job.runs) == 1


def waiter_end(job: queue_store.Job, comms: Comms | None = None, *,
               first_line: str = "state: left") -> queue_store.Job:
    """The run's waiter ends it past its stop, its hand-off reading `first_line`."""
    write_handoff(job, first_line)
    stop_end_event(job)
    end_row_dead(job.request_id)
    settle(comms)
    return find("j")


@pytest.mark.parametrize("marked", [True, False], ids=["mark-fired", "no-mark"])
def test_a_waiters_end_is_a_context_end_and_fails_the_loop_at_the_cap(
        tmp_path, monkeypatch, marked):
    if marked:
        fire(monkeypatch, stop=2.0)
    else:
        unmarked(monkeypatch)
        fire(monkeypatch)
    job = build_job(tmp_path)
    for n in range(3):
        if n == 1:
            commit(work_dir(tmp_path), "empty")
        comms = Comms()
        job = waiter_end(find("j"), comms)
        settled = job.runs[n]
        assert settled["wrap_asked"] is True
        assert settled["context_handoff"] == (
            {"stop_at": 2.0, "stop_idle": True} if marked else {"stop_idle": True})
        assert settled["progress"] is False
    assert (job.state, job.reason) == ("failed", "context-handoff-loop")
    [text] = [one for one in told(comms) if "context-handoff-loop" in one]
    assert "verified" not in text and "hand-off-loop:" not in text


@pytest.mark.parametrize("marked", [True, False], ids=["mark-fired", "no-mark"])
def test_a_waiters_end_with_progress_spends_nothing(tmp_path, monkeypatch, marked):
    fire(monkeypatch, stop=2.0 if marked else None)
    job = build_job(tmp_path)
    for n in range(4):
        real(work_dir(tmp_path), f"slice-{n}")
        comms = Comms()
        job = waiter_end(find("j"), comms)
        assert job.state == "running"
        assert job.runs[n]["context_handoff"]["spent"] is False
        assert job.runs[n]["context_handoff"]["stop_idle"] is True
        assert any("past its queue stop; it continues, from the hand-off the queue wrote "
                   "for it; it left a new tree: context_handoffs not spent" in text
                   for text in notice_texts(job.seq)), notice_texts(job.seq)
    assert tick._context_handoffs(job.runs) == 0


@pytest.mark.parametrize(("first_line", "expected"), [
    ("state: done", ("done", "done")),
    ("state: blocked: no disk", ("failed", "blocked")),
])
def test_a_waiters_end_whose_hand_off_ends_the_job_spends_nothing(
        tmp_path, monkeypatch, first_line, expected):
    fire(monkeypatch)
    job = waiter_end(build_job(tmp_path), first_line=first_line)
    assert (job.state, job.runs[0]["end"]["outcome"]) == expected
    assert "context_handoff" not in job.runs[0]
    assert tick._context_handoffs(job.runs) == 0


# -- unasked hand-offs --------------------------------------------------------------------


def unasked(job: queue_store.Job, comms: Comms | None = None) -> queue_store.Job:
    write_handoff(job, "state: left")
    end_row(job.request_id, 0)
    settle(comms)
    return find("j")


def test_an_unasked_hand_off_that_left_a_new_tree_breaks_the_row(tmp_path, monkeypatch):
    fire(monkeypatch)
    job = build_job(tmp_path)
    work = work_dir(tmp_path)
    for n, progress in enumerate((False, False, True, False, False)):
        if progress:
            real(work, f"slice-{n}")
        else:
            commit(work, f"empty {n}")
        job = unasked(find("j"))
        assert job.state == "running", n
        assert job.runs[n]["progress"] is progress
        assert "context_handoff" not in job.runs[n]
    assert tick._self_handoffs(job.runs[:-1]) == 2
    comms = Comms()
    job = unasked(job, comms)
    assert (job.state, job.reason) == ("failed", "hand-off-loop")
    [text] = [one for one in told(comms) if "hand-off-loop" in one]
    assert "3 runs in a row handed off without being asked, none leaving a new tree" in text
    assert "known commit" not in text


def test_three_unasked_hand_offs_with_empty_commits_fail_the_hand_off_loop(
        tmp_path, monkeypatch):
    fire(monkeypatch)
    job = build_job(tmp_path)
    for n in range(3):
        commit(work_dir(tmp_path), f"empty {n}")
        comms = Comms()
        job = unasked(find("j"), comms)
    assert (job.state, job.reason) == ("failed", "hand-off-loop")
    assert all(run["commits"] for run in job.runs)
    assert any("none leaving a new tree" in text for text in told(comms))


# -- the wall clock -----------------------------------------------------------------------


def wall_clock_end(job: queue_store.Job, comms: Comms | None = None, *,
                   in_hand_in: bool) -> queue_store.Job:
    conn = store.connect()
    try:
        store.add_event(conn, "ended", {
            "status": None, "signal": 15, "cause": waiter.WALL_CLOCK, "bound_s": 600,
            "by": "waiter", "in_hand_in": in_hand_in, "at": store.now()},
            request_id=job.request_id)
    finally:
        conn.close()
    end_row_dead(job.request_id)
    settle(comms)
    return find("j")


@pytest.mark.parametrize("in_hand_in", [True, False])
@pytest.mark.parametrize("progress", [True, False])
def test_wall_clock_ends_count_toward_their_own_cap_alone(
        tmp_path, monkeypatch, in_hand_in, progress):
    fire(monkeypatch, notice=1.0)
    job = build_job(tmp_path)
    for n in range(3):
        if progress:
            real(work_dir(tmp_path), f"slice-{n}")
        job = wall_clock_end(find("j"), in_hand_in=in_hand_in)
        settled = job.runs[n]
        assert settled["end"]["outcome"] == "cut-off"
        assert settled["in_hand_in"] is in_hand_in
        assert settled["progress"] is progress
        assert "context_handoff" not in settled
    assert (job.state, job.reason) == ("failed", "wall-clock-loop")
    assert tick._context_handoffs(job.runs) == 0
    assert tick._self_handoffs(job.runs) == 0


# -- queue.marked_runs ----------------------------------------------------------------------


def test_a_build_job_fails_at_its_marked_run_bound_though_every_run_made_progress(
        tmp_path, monkeypatch):
    settings(monkeypatch, marked_runs=3)
    fire(monkeypatch, notice=1.0)
    job = build_job(tmp_path)
    add(fix_brief(tmp_path, "check"), tmp_path, "--id", "k", "--after", "j")
    for n in range(3):
        job = find("j")
        path = tick.handoff_path(job, job.last_run)
        real(work_dir(tmp_path), f"slice-{n}")
        comms = Comms()
        job = context_end(job, comms)
    assert (job.state, job.reason, len(job.runs)) == ("failed", "marked-run-bound", 3)
    assert job.last_run["end"]["outcome"] == "left"
    assert all(run["progress"] is True for run in job.runs)
    [text] = [one for one in told(comms) if "marked-run-bound" in one]
    assert ("j failed (marked-run-bound: 3 runs in total, queue.marked_runs is 3; the "
            f"last one ended left); its hand-off is {path}.") in text
    assert "Held behind it: 1 job(s), first k." in text
    assert find("k").reason == "after-failed j"


@pytest.mark.parametrize("ending", ["wall-clock", "rate-limited", "lost"])
def test_any_run_counts_toward_the_marked_run_bound(tmp_path, monkeypatch, ending):
    settings(monkeypatch, marked_runs=1)
    fire(monkeypatch)
    job = build_job(tmp_path)
    comms = Comms()
    if ending == "wall-clock":
        wall_clock_end(job, comms, in_hand_in=True)
        expected = "the last one ended cut-off (wall-clock))."
    elif ending == "rate-limited":
        write_brief_result(job.request_id, "error", "429 Too Many Requests")
        end_row(job.request_id, 0)
        settle(comms)
        expected = "the last one ended rate-limited)."
    else:
        end_row(job.request_id, lost=True)
        settle(comms)
        expected = "the last one ended lost)."
    job = find("j")
    assert (job.state, job.reason, len(job.runs)) == ("failed", "marked-run-bound", 1)
    assert job.last_run["end"]["outcome"] == ("cut-off" if ending == "wall-clock"
                                              else ending)
    [text] = [one for one in told(comms) if "marked-run-bound" in one]
    assert "1 runs in total, queue.marked_runs is 1; " + expected in text
    assert "its hand-off is" not in text


def test_a_run_that_ends_the_job_done_at_the_bound_is_done(tmp_path, monkeypatch):
    settings(monkeypatch, marked_runs=1)
    fire(monkeypatch, notice=1.0)
    job = context_end(build_job(tmp_path), first_line="state: done")
    assert (job.state, job.reason) == ("done", None)


def test_no_bound_at_zero(tmp_path, monkeypatch):
    settings(monkeypatch, marked_runs=0)
    fire(monkeypatch)
    job = build_job(tmp_path)
    for n in range(6):
        real(work_dir(tmp_path), f"slice-{n}")
        job = unasked(find("j"))
    assert (job.state, len(job.runs)) == ("running", 7)


def fix_on_run(tmp_path, n: int) -> queue_store.Job:
    """A fix job with its own `hand_in_root` whose run `n` is running, each run before it
    ended with a hand-off that left a new tree."""
    job = build_job(tmp_path, role="fix")
    earlier = [{"n": k, "request_id": f"old-{k}", "end": {"outcome": "left"},
                "commits": [f"c{k}"], "progress": True,
                "context_handoff": {"notice_at": 1.0, "spent": False}}
               for k in range(1, n)]
    return set_runs(job, [*earlier, {**job.last_run, "n": n}])


@pytest.mark.parametrize(("bound", "reason"), [
    (0, "session-cap"),
    (11, "session-cap"),
    (5, "marked-run-bound"),
])
def test_a_fix_job_with_a_hand_in_root_keeps_its_session_cap(
        tmp_path, monkeypatch, bound, reason):
    settings(monkeypatch, marked_runs=bound)
    fire(monkeypatch, notice=1.0)
    job = fix_on_run(tmp_path, 10)
    real(work_dir(tmp_path), "finding")
    job = context_end(job)
    assert (job.state, job.reason, len(job.runs)) == ("failed", reason, 10)


@pytest.mark.parametrize(("found", "expected"), [
    ({}, 0),
    ({"queue.marked_runs": 0}, 0),
    ({"queue.marked_runs": 7}, 7),
    ({"queue.marked_runs": 100}, 100),
    ({"queue.marked_runs": 101}, 100),
    ({"queue.marked_runs": -4}, 0),
    ({"queue.marked_runs": "many"}, 0),
    ({"queue.marked_runs": None}, 0),
])
def test_marked_runs_reads_its_default_and_bounds(found, expected):
    assert tick.marked_runs(found) == expected


def test_marked_runs_is_a_queue_setting_after_context_handoffs():
    text = resources.files("moxi_launcher").joinpath("settings.toml").read_text(
        encoding="utf-8")
    queue_keys = list(tomllib.loads(text)["queue"])
    assert queue_keys[queue_keys.index("context_handoffs") + 1] == "marked_runs"
    found = tomllib.loads(text)["queue"]["marked_runs"]
    assert (found["type"], found["default"], found["group"]) == ("int", 0, "Queue")
    assert "0 is no bound" in found["doc"] and "Every run counts" in found["doc"]
    assert "hand_in_root" in found["doc"]


# -- every other job, and runs recorded before ------------------------------------------------


def other_job(tmp_path, kind: str) -> queue_store.Job:
    repo(tmp_path)
    if kind == "plain":
        write_rotation(("a1", "claude", 1))
        brief = tmp_path / "plain.md"
        brief.write_text("Do the work.\n", encoding="utf-8")
        add(brief, tmp_path, "--id", "j", "--notify", "lead")
        settle()
        return find("j")
    role, hand_in = {"build-without-root": ("build", False),
                     "fix-without-root": ("fix", False),
                     "merge": ("merge", False), "check": ("check", False)}[kind]
    return build(tmp_path, notify="lead", role=role, hand_in=hand_in)


@pytest.mark.parametrize(("kind", "spends"), [
    ("build-without-root", False),
    ("fix-without-root", False),
    ("merge", True),
    ("check", True),
    ("plain", True),
])
def test_every_other_job_counts_by_its_commits_and_has_no_bound(
        tmp_path, monkeypatch, kind, spends):
    settings(monkeypatch, marked_runs=1)
    fire(monkeypatch, notice=1.0)
    job = other_job(tmp_path, kind)
    assert job.state == "running"
    commit(work_dir(tmp_path), "empty")
    job = context_end(job)
    assert (job.state, len(job.runs)) == ("running", 2)
    settled = job.runs[0]
    assert len(settled["commits"]) == 1
    assert not set(settled) & set(TREE_KEYS)
    assert ("spent" not in settled["context_handoff"]) is spends
    assert tick._context_handoffs(job.runs) == (1 if spends else 0)


def test_a_build_or_fix_job_without_its_own_root_loops_by_its_commits(
        tmp_path, monkeypatch):
    fire(monkeypatch)
    job = other_job(tmp_path, "build-without-root")
    for n in range(4):
        commit(work_dir(tmp_path), f"empty {n}")
        job = unasked(find("j"))
    assert (job.state, len(job.runs)) == ("running", 5)
    assert all(not set(run) & set(TREE_KEYS) for run in job.runs)


def legacy(job: queue_store.Job, first_head: str, *, commits: list[str],
           count: int = 1) -> queue_store.Job:
    """`count` earlier runs of `job` recorded without trees, the first starting on
    `first_head`, each ended `left` unasked with `commits`, before its running run."""
    last = job.last_run
    earlier = [{"n": k, "request_id": f"old-{k}", "cwd": last["cwd"],
                "branch": last["branch"], "end": {"outcome": "left"},
                "commits": commits, **({"head": first_head} if k == 1 else {})}
               for k in range(1, count + 1)]
    return set_runs(job, [*earlier, {**last, "n": count + 1}])


def test_earlier_runs_recorded_without_trees_count_by_their_commits(
        tmp_path, monkeypatch):
    fire(monkeypatch)
    work = repo(tmp_path)
    first_head = git(work, "rev-parse", "HEAD")
    job = legacy(build(tmp_path, notify="lead"), first_head, commits=[], count=2)
    assert tick._self_handoffs(job.runs[:-1]) == 2
    commit(work, "empty")
    job = unasked(job)
    assert (job.state, job.reason) == ("failed", "hand-off-loop")
    with_commits = [{"end": {"outcome": "left"}, "commits": ["c1"]}]
    assert tick._self_handoffs(with_commits) == 0


def test_a_run_after_runs_without_trees_is_compared_with_the_first_runs_start(
        tmp_path, monkeypatch):
    fire(monkeypatch, notice=1.0)
    work = repo(tmp_path)
    first_head = git(work, "rev-parse", "HEAD")
    first = tree(work)
    theirs = real(work, "a")
    job = legacy(build(tmp_path, notify="lead"), first_head, commits=[theirs])
    git(work, "revert", "--no-edit", "HEAD")
    job = context_end(job)
    settled = job.runs[1]
    assert settled["end_tree"] == first and settled["start_tree"] == tree(work, theirs)
    assert settled["progress"] is False
    assert tick._context_handoffs(job.runs) == 1


def test_made_progress_reads_progress_else_commits():
    assert tick._made_progress({"progress": True, "commits": []}) is True
    assert tick._made_progress({"progress": False, "commits": ["c"]}) is False
    assert tick._made_progress({"commits": ["c"]}) is True
    assert tick._made_progress({"commits": []}) is False
    assert tick._made_progress({}) is False


# -- the record ---------------------------------------------------------------------------


def test_the_trees_and_progress_are_on_the_run_and_queue_show_prints_them(
        tmp_path, monkeypatch):
    fire(monkeypatch, notice=1.0)
    job = build_job(tmp_path)
    work = work_dir(tmp_path)
    start = tree(work)
    real(work, "a")
    job = context_end(job)
    run = job.runs[0]
    assert (run["start_tree"], run["end_tree"], run["progress"]) == (
        start, tree(work), True)
    assert run["end_head"] == git(work, "rev-parse", "HEAD")
    shown = "\n".join(queue.show("j").lines)
    assert f"start_tree {start}" in shown
    assert f"end_tree {tree(work)}" in shown
    assert "progress True" in shown
