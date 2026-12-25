"""A settle's git reads go through one reader: what git leaves unanswered is not known,
is recorded on the run (`git_unread`), and nothing is decided from it; what git did
answer is used."""
from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest
from moxi import proc

from moxi_launcher import queue, queue_store, tick
from test_queue_marks import (commit, commit_notices, fire, git, run_tick, started,
                              write_handoff)
from test_queue_stop_counts import build_job, real, repo, told, tree, unasked, work_dir
from test_queue_stop_counts import settle as settle_build
from test_tick import (HARNESS_A, Comms, Usage, end_row, find, notice_texts,
                       write_rotation)


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    monkeypatch.setattr(queue, "_comms_installed", lambda comms: False)
    monkeypatch.setattr(tick, "_settings", lambda: {"queue.enabled": True})
    monkeypatch.setattr(tick, "claude_stable_prefix_supported", lambda: True)


@pytest.fixture
def usage():
    return Usage()


@pytest.fixture
def brief(tmp_path):
    path = tmp_path / "job.md"
    path.write_text("Do the work.\n")
    return path


class Clock:
    """The tick's `time`, whose monotonic clock a test moves on by `pass_s`, so that
    time passes with no waiting."""

    def __init__(self) -> None:
        self.passed_s = 0.0

    def __getattr__(self, name: str):
        return getattr(time, name)

    def monotonic(self) -> float:
        return time.monotonic() + self.passed_s

    def pass_s(self, seconds: float) -> None:
        self.passed_s += seconds


@pytest.fixture
def clock(monkeypatch) -> Clock:
    made = Clock()
    monkeypatch.setattr(tick, "time", made)
    return made


def silent(monkeypatch, hangs, *, answers_after: int | None = None,
           clock: Clock | None = None) -> list[list[str]]:
    """Make each git start whose arguments `hangs` picks give no answer (its time limit
    passes, on `clock` when given), or, with `answers_after`, only that many times;
    returns those starts."""
    real_run = proc.run
    seen: list[list[str]] = []

    def run(argv, *args, **kwargs):
        if isinstance(argv, list) and argv and Path(str(argv[0])).stem == "git" \
                and hangs([str(one) for one in argv[1:]]) \
                and (answers_after is None or len(seen) < answers_after):
            seen.append([str(one) for one in argv])
            if clock is not None:
                clock.pass_s(kwargs["timeout_s"])
            raise subprocess.TimeoutExpired(argv, kwargs.get("timeout_s") or 0)
        return real_run(argv, *args, **kwargs)

    monkeypatch.setattr(proc, "run", run)
    return seen


def everything(args: list[str]) -> bool:
    return True


def head_read(args: list[str]) -> bool:
    return args[-2:] == ["rev-parse", "HEAD"]


def rev_list(args: list[str]) -> bool:
    return "rev-list" in args


def status(args: list[str]) -> bool:
    return "status" in args


def trees(args: list[str]) -> bool:
    return bool(args) and args[-1].endswith("^{tree}")


# -- a finished job -------------------------------------------------------------------------


def test_a_finished_job_whose_git_is_silent_settles_by_its_hand_off(
        usage, brief, tmp_path, monkeypatch):
    job = started(usage, brief, tmp_path, git_dir=True)
    commit(Path(job.cwd), "change")
    write_handoff(job, "state: done")
    end_row(job.request_id, 0)
    starts = silent(monkeypatch, everything)
    comms = Comms()
    run_tick(usage, comms=comms)
    job = find("j")
    assert (job.state, job.reason) == ("done", None)
    run = job.runs[0]
    assert run["git_unread"]["at"] == "end"
    assert run["git_unread"]["open"] == ["branch", "commits"]
    assert "gave no answer" in run["git_unread"]["said"]
    assert "commits" not in run and "end_head" not in run
    assert commit_notices(comms) == []
    assert len(starts) == 2, "the first read is asked once more, then git is silent"
    [text] = [one for one in notice_texts(job.seq) if "ended done" in one]
    assert "Its branch and commits weren't checked: git gave no answer in" in text


def test_a_git_that_answers_at_the_second_try_changes_nothing(
        usage, brief, tmp_path, monkeypatch):
    job = started(usage, brief, tmp_path, git_dir=True)
    oids = [commit(Path(job.cwd), f"change {n}") for n in range(2)]
    end_row(job.request_id, 0)
    starts = silent(monkeypatch, everything, answers_after=1)
    comms = Comms()
    run_tick(usage, comms=comms)
    job = find("j")
    assert job.state == "done" and job.runs[0]["commits"] == oids
    assert "git_unread" not in job.runs[0]
    assert len(starts) == 1
    assert len(commit_notices(comms)) == 1


def test_commits_git_gave_no_answer_for_are_not_counted(
        usage, brief, tmp_path, monkeypatch):
    job = started(usage, brief, tmp_path, git_dir=True)
    work = Path(job.cwd)
    commit(work, "change")
    end_row(job.request_id, 0)
    silent(monkeypatch, rev_list)
    comms = Comms()
    run_tick(usage, comms=comms)
    job = find("j")
    run = job.runs[0]
    assert job.state == "done"
    assert run["end_head"] == git(work, "rev-parse", "HEAD") and "commits" not in run
    assert run["git_unread"]["open"] == ["commits"]
    assert commit_notices(comms) == []


# -- the branch ---------------------------------------------------------------------------


def test_a_branch_read_as_another_then_silence_is_still_off_branch(
        usage, brief, tmp_path, monkeypatch):
    job = started(usage, brief, tmp_path, git_dir=True)
    git(Path(job.cwd), "switch", "-q", "-c", "elsewhere")
    end_row(job.request_id, 0)
    silent(monkeypatch, head_read)
    run_tick(usage)
    job = find("j")
    assert (job.state, job.reason) == ("failed", "off-branch")
    assert job.runs[0]["git_unread"]["open"] == []


def test_a_repository_that_is_really_gone_is_off_branch_as_today(
        usage, brief, tmp_path):
    job = started(usage, brief, tmp_path, git_dir=True)
    (Path(job.cwd) / ".git").rename(tmp_path / "gone.git")
    end_row(job.request_id, 0)
    run_tick(usage)
    job = find("j")
    assert (job.state, job.reason) == ("failed", "off-branch")
    assert "git_unread" not in job.runs[0]


def test_a_work_dir_git_refuses_fails_with_git_s_words(tmp_path):
    work = tmp_path / "w"
    work.mkdir()
    git(work, "init", "-q", "-b", "main")
    head = commit(work, "start")
    (work / ".git" / "HEAD").write_text("not a ref\n")
    run = {"cwd": str(work), "branch": "main", "head": head}
    moved = tick.off_branch(run)
    assert moved is not None
    assert moved.startswith(("git can't read its folder: ",
                             "its folder is no longer in a git repository"))


def test_an_ancestor_git_gave_no_answer_for_leaves_the_branch_open(
        tmp_path, monkeypatch):
    work = tmp_path / "w"
    work.mkdir()
    git(work, "init", "-q", "-b", "main")
    one = commit(work, "one")
    git(work, "commit", "-q", "--amend", "--allow-empty", "-m", "rewritten")
    silent(monkeypatch, lambda args: "merge-base" in args)
    reads = tick.GitReads(str(work), budget_s=tick.SETTLE_GIT_S, at="end")
    run = {"cwd": str(work), "branch": "main", "head": one}
    assert tick.off_branch(run, reads=reads) is None
    assert reads.unread()["open"] == ["branch"]


@pytest.mark.parametrize("exit_code", [1, 128])
def test_an_ancestor_question_is_no_at_exit_1_and_128(tmp_path, monkeypatch, exit_code):
    real_run = proc.run

    def run(argv, *args, **kwargs):
        if isinstance(argv, list) and "merge-base" in [str(one) for one in argv]:
            return subprocess.CompletedProcess(argv, exit_code, b"", b"fatal: x")
        return real_run(argv, *args, **kwargs)

    monkeypatch.setattr(proc, "run", run)
    assert tick._is_ancestor(str(tmp_path), "a" * 40, "b" * 40) is False


# -- a build job's trees --------------------------------------------------------------------


def test_a_build_job_whose_tree_alone_is_unread_keeps_its_branch_and_commits(
        tmp_path, monkeypatch):
    job = build_job(tmp_path)
    work = work_dir(tmp_path)
    made = real(work, "a")
    write_handoff(job, "state: left")
    end_row(job.request_id, 0)
    silent(monkeypatch, trees)
    settle_build()
    job = find("j")
    run = job.runs[0]
    assert run["commits"] == [made] and run["end_head"] == made
    assert run["progress"] is None
    assert run["git_unread"]["open"] == ["progress"]
    assert run["end"]["outcome"] == "left"


# -- the counting ---------------------------------------------------------------------------


def silent_settles(monkeypatch, which: set[int], hangs=everything) -> None:
    """Make git give no answer to the reads `hangs` picks during the settles numbered in
    `which` (the first is 1), and answer every other read, a start's among them."""
    real_settle = tick.settle
    settles = {"n": 0, "on": False}

    def settle(*args, **kwargs):
        settles["n"] += 1
        settles["on"] = settles["n"] in which
        try:
            return real_settle(*args, **kwargs)
        finally:
            settles["on"] = False

    monkeypatch.setattr(tick, "settle", settle)
    silent(monkeypatch, lambda args: settles["on"] and hangs(args))


def picked() -> queue_store.Job:
    """Job `j` once started again: a tick whose settle met a silent git picks no job, so
    the next one starts it."""
    job = find("j")
    if job.state == "continuing":
        settle_build()
        job = find("j")
    return job


def unasked_on(job: queue_store.Job, comms: Comms | None = None) -> queue_store.Job:
    """`unasked`, then `picked`."""
    job = unasked(job, comms)
    return picked() if job.state == "continuing" else job


def test_made_progress_is_not_known_for_what_git_gave_no_answer_for():
    unread = {"at": "end", "open": ["branch", "commits"], "said": "x"}
    assert tick._made_progress({"progress": None}) is None
    assert tick._made_progress({"git_unread": unread}) is None
    assert tick._made_progress({"git_unread": {**unread, "open": []},
                                "commits": []}) is False


def test_an_unread_run_is_stepped_over_by_the_hand_off_loop():
    left = {"outcome": "left"}
    unread = {"git_unread": {"at": "end", "open": ["commits"], "said": "x"}}
    runs = [{"n": 1, "end": left, "commits": []}, {"n": 2, "end": left, **unread},
            {"n": 3, "end": left, "commits": []},
            {"n": 4, "end": {"outcome": "context-stop"}, "wrap_asked": True, **unread}]
    assert [one["n"] for one in tick._self_handoff_runs(runs)] == [3, 1]
    assert tick._unread_row(runs) == 1
    assert tick._unread_row([*runs, {"end": left, **unread}]) == 2


def test_hand_offs_with_no_progress_fail_at_the_third_git_answered_and_name_those(
        tmp_path, monkeypatch):
    fire(monkeypatch)
    job = build_job(tmp_path)
    silent_settles(monkeypatch, {2}, trees)
    for n in range(3):
        commit(work_dir(tmp_path), f"empty {n}")
        job = unasked_on(find("j"))
        assert job.state == "running", n
    assert [one["progress"] for one in job.runs[:3]] == [False, None, False]
    comms = Comms()
    job = unasked_on(find("j"), comms)
    assert (job.state, job.reason) == ("failed", "hand-off-loop")
    [text] = [one for one in told(comms) if "hand-off-loop" in one]
    named = text.split("Read their hand-offs first: ")[1]
    assert re.findall(r"[\\/](\d+\.md)", named) == ["1.md", "3.md", "4.md"]


def test_three_unread_hand_offs_in_a_row_fail_as_git_unread(tmp_path, monkeypatch):
    fire(monkeypatch)
    job = build_job(tmp_path)
    silent_settles(monkeypatch, {1, 2, 3})
    for n in range(2):
        job = unasked_on(find("j"))
        assert job.state == "running", n
        assert job.runs[n]["progress"] is None
        assert job.runs[n]["git_unread"]["open"] == ["branch", "commits", "progress"]
    comms = Comms()
    job = unasked_on(find("j"), comms)
    assert (job.state, job.reason) == ("failed", "git-unread")
    assert job.runs[-1]["end"]["outcome"] == "git-unread"
    [text] = [one for one in told(comms) if "git-unread" in one]
    assert "git gave no answer about its folder in 3 runs in a row (git gave no answer" \
        in text
    assert text.count(".md") == 3


def test_an_unread_context_end_of_a_build_job_spends_nothing_and_ends_as_git_unread(
        tmp_path, monkeypatch):
    fire(monkeypatch, notice=1.0)
    job = build_job(tmp_path)
    silent_settles(monkeypatch, {1, 2, 3})
    for n in range(2):
        write_handoff(find("j"), "state: left")
        end_row(find("j").request_id, 0)
        settle_build()
        job = picked()
        assert job.state == "running", n
        assert job.runs[n]["context_handoff"] == {"notice_at": 1.0, "spent": False}
        assert any("git gave no answer about its progress: context_handoffs not spent, "
                   "0 used, 3 left." in text for text in notice_texts(job.seq))
    assert tick._context_handoffs(job.runs) == 0
    write_handoff(job, "state: left")
    end_row(job.request_id, 0)
    settle_build()
    job = find("j")
    assert (job.state, job.reason) == ("failed", "git-unread")


def test_a_context_stop_with_no_hand_off_counts_in_the_unread_row(tmp_path, monkeypatch):
    fire(monkeypatch, stop=2.0)
    job = build_job(tmp_path)
    silent_settles(monkeypatch, {1, 2, 3})
    for n in range(3):
        end_row(find("j").request_id, 0)
        comms = Comms()
        settle_build(comms)
        picked()
    job = find("j")
    assert [one["end"]["outcome"] for one in job.runs] == ["context-stop"] * 2 + \
        ["git-unread"]
    assert (job.state, job.reason) == ("failed", "git-unread")


def test_a_run_git_answered_for_breaks_the_unread_row(tmp_path, monkeypatch):
    fire(monkeypatch)
    job = build_job(tmp_path)
    silent_settles(monkeypatch, {1, 2, 4, 5})
    for n in range(5):
        if n == 2:
            real(work_dir(tmp_path), "slice")
        job = unasked_on(find("j"))
        assert job.state == "running", n
    assert [one["progress"] for one in job.runs[:5]] == [None, None, True, None, None]


# -- the start, the lock and the words ------------------------------------------------------


def read(starts: list[list[str]]) -> list[list[str]]:
    return [one for one in starts if "--show-toplevel" not in one]


def repo_job(usage, brief, tmp_path, job_id: str, *, merges: bool = False) -> None:
    """Queue job `job_id` in a git repository of its own, with a `--pre-merge` of the
    branch `topic` when it `merges`."""
    work = tmp_path / "work" / job_id
    work.mkdir(parents=True)
    git(work, "init", "-q", "-b", "main")
    commit(work, "start")
    queue.add(queue.Asked(brief_file=str(brief), cwd=str(work), caller_cwd=str(tmp_path),
                          job_id=job_id, notify="lead", harness=HARNESS_A,
                          pre_merge=("topic",) if merges else ()))


def test_a_second_ended_run_is_settled_at_the_next_tick_with_its_own_end(
        usage, brief, tmp_path, monkeypatch):
    write_rotation(("a1", HARNESS_A, 2))
    for job_id in ("j", "k"):
        repo_job(usage, brief, tmp_path, job_id)
    run_tick(usage)
    jobs = {job_id: find(job_id) for job_id in ("j", "k")}
    assert {job.state for job in jobs.values()} == {"running"}
    repo_job(usage, brief, tmp_path, "m")
    write_handoff(jobs["j"], "state: done")
    write_handoff(jobs["k"], "state: left")
    end_row(jobs["j"].request_id, 0)
    end_row(jobs["k"].request_id, 1)
    silent_settles(monkeypatch, {1})
    said = run_tick(usage)
    assert (find("j").state, find("k").state, find("m").state) == \
        ("done", "running", "waiting")
    assert "k: settled at the next tick, after a git that gave no answer" in said.lines
    run_tick(usage)
    k = find("k")
    assert k.runs[0]["end"]["status"] == 1 and "git_unread" not in k.runs[0]
    assert k.runs[0]["commits"] == []
    assert find("m").state == "running"


def test_a_run_git_gave_no_answer_for_at_its_start_asks_git_nothing_at_its_settle(
        usage, brief, tmp_path, monkeypatch):
    write_rotation(("a1", HARNESS_A, 1))
    repo_job(usage, brief, tmp_path, "j")
    starts = silent(monkeypatch, everything)
    comms = Comms()
    for n in range(3):
        run_tick(usage, comms=comms)
        job = find("j")
        assert job.state == "running", n
        run = job.runs[-1]
        assert "head" not in run and "branch" not in run
        assert run["git_unread"]["at"] == "start"
        assert run["git_unread"]["open"] == ["branch", "commits"]
        # The launch's own trust check (`--show-toplevel`) is no read of the queue's.
        assert len(read(starts)) == 2 * (n + 1), "two at each start, none at a settle"
        write_handoff(job, "state: left")
        end_row(job.request_id, 0)
        run_tick(usage, comms=comms)
    job = find("j")
    assert len(read(starts)) == 6
    assert (job.state, job.reason) == ("failed", "git-unread")
    assert [one["git_unread"]["at"] for one in job.runs] == ["start"] * 3
    said = queue.show("j")
    assert any(line.startswith("  commits: 0; not known for run 1, 2, 3: git gave no")
               for line in said.lines)
    assert said.data["commits_not_known"] == [1, 2, 3]
    assert said.data["run_details"][0]["git_unread"]["at"] == "start"


def test_a_start_git_is_silent_for_starts_no_other_agent_job(
        usage, brief, tmp_path, monkeypatch):
    write_rotation(("a1", HARNESS_A, 2))
    for job_id in ("j", "k"):
        repo_job(usage, brief, tmp_path, job_id)
    silent(monkeypatch, everything)
    said = run_tick(usage)
    assert (find("j").state, find("k").state) == ("running", "waiting")
    assert find("j").runs[0]["git_unread"]["at"] == "start"
    run_tick(usage)
    assert find("k").state == "running"
    assert said.data["launched"] and len(said.data["launched"]) == 1


def test_a_branch_switch_after_an_unread_run_is_told_once_and_put_down_to_nobody(
        usage, brief, tmp_path, monkeypatch):
    job = started(usage, brief, tmp_path, git_dir=True)
    work = Path(job.cwd)
    silent_settles(monkeypatch, {1})
    write_handoff(job, "state: left")
    end_row(job.request_id, 0)
    run_tick(usage)
    job = find("j")
    assert job.state == "continuing"
    assert job.runs[0]["git_unread"]["open"] == ["branch", "commits"]
    git(work, "checkout", "-q", "-b", "other")
    head = commit(work, "by a person")
    run_tick(usage)
    job = find("j")
    assert job.state == "running"
    assert (job.runs[1]["branch"], job.runs[1]["head"]) == ("other", head)
    assert "commits" not in job.runs[0]
    moved = [one for one in notice_texts(job.seq) if "is on other" in one]
    assert len(moved) == 1
    assert "its run 1 started on main, and git gave no answer about its branch when it " \
        "ended. Run 2 starts there." in moved[0]
    write_handoff(job, "state: done")
    end_row(job.request_id, 0)
    run_tick(usage)
    job = find("j")
    assert job.state == "done" and job.runs[1]["commits"] == []
    assert len([one for one in notice_texts(job.seq) if "is on other" in one]) == 1


def test_a_build_job_whose_start_work_tree_git_gave_no_answer_for_reads_progress_unknown(
        tmp_path, monkeypatch):
    fire(monkeypatch)
    build_job(tmp_path)
    real_settle, at_start = tick.settle, {"on": True}

    def settle(*args, **kwargs):
        at_start["on"] = False
        try:
            return real_settle(*args, **kwargs)
        finally:
            at_start["on"] = True

    monkeypatch.setattr(tick, "settle", settle)
    silent(monkeypatch, lambda args: at_start["on"] and not at_start.get("answers")
           and "write-tree" in args)
    job = unasked(find("j"))
    run = job.runs[-1]
    assert job.state == "running" and "head" in run and "start_work_tree" not in run
    assert run["git_unread"] == {"at": "start", "open": ["progress"],
                                 "said": run["git_unread"]["said"]}
    at_start["answers"] = True
    job = unasked(job)
    assert job.runs[1]["progress"] is None and job.runs[1]["commits"] == []
    assert job.runs[1]["git_unread"]["at"] == "start"


# -- git's own time, and a git that takes none ----------------------------------------------


def topic_to_merge(work: Path) -> str:
    """Give `work` a branch `topic` with a file of its own, and return `main`'s HEAD."""
    git(work, "config", "user.name", "t")  # a merge asks who makes it
    git(work, "config", "user.email", "t@example.invalid")
    git(work, "switch", "-q", "-c", "topic")
    (work / "topic.txt").write_text("topic\n")
    git(work, "add", "--", "topic.txt")
    commit(work, "topic")
    git(work, "switch", "-q", "main")
    return commit(work, "more")


def slow_merge(monkeypatch, clock: Clock) -> None:
    """Make a job's pre-merge take longer than every git read of its start may."""
    real_merge = tick.pre_merge

    def pre_merge(*args, **kwargs):
        clock.pass_s(tick.START_GIT_S * 2)
        return real_merge(*args, **kwargs)

    monkeypatch.setattr(tick, "pre_merge", pre_merge)


def test_a_slow_pre_merge_takes_nothing_from_the_start_s_git_reads(
        usage, brief, tmp_path, monkeypatch, clock):
    write_rotation(("a1", HARNESS_A, 2))
    repo_job(usage, brief, tmp_path, "j", merges=True)
    work = tmp_path / "work" / "j"
    head = topic_to_merge(work)
    repo_job(usage, brief, tmp_path, "k")
    slow_merge(monkeypatch, clock)
    run_tick(usage)
    assert (find("j").state, find("k").state) == ("running", "running")
    run = find("j").runs[0]
    assert (run["branch"], run["head"], run["dirty_at_start"]) == ("main", head, 0)
    assert "git_unread" not in run
    merged = commit(work, "merged")
    write_handoff(find("j"), "state: done")
    end_row(find("j").request_id, 0)
    run_tick(usage)
    job = find("j")
    assert job.state == "done" and job.runs[0]["commits"] == [merged]


def test_a_first_run_with_a_pre_merge_starts_from_what_the_merge_found(
        usage, brief, tmp_path):
    write_rotation(("a1", HARNESS_A, 1))
    repo_job(usage, brief, tmp_path, "j", merges=True)
    work = tmp_path / "work" / "j"
    head = topic_to_merge(work)
    (work / "left.txt").write_text("left by an earlier session\n")
    run_tick(usage)
    run = find("j").runs[0]
    assert (work / "topic.txt").is_file(), "the merge is in the work tree"
    assert tick.uncommitted(str(work))[0] == 2
    assert (run["dirty_at_start"], run["branch"], run["head"]) == (1, "main", head)
    merged = commit(work, "merged")
    end_row(find("j").request_id, 0)
    run_tick(usage)
    job = find("j")
    assert job.state == "done"
    assert job.runs[0]["commits"] == [merged]
    assert "uncommitted" not in job.runs[0]


def test_what_passes_between_a_settle_s_git_reads_takes_nothing_from_them(
        usage, brief, tmp_path, monkeypatch, clock):
    job = started(usage, brief, tmp_path, git_dir=True)
    (Path(job.cwd) / "left.txt").write_text("left\n")
    real_result = tick.handoff_result

    def handoff_result(*args, **kwargs):
        clock.pass_s(tick.SETTLE_GIT_S * 2)
        return real_result(*args, **kwargs)

    monkeypatch.setattr(tick, "handoff_result", handoff_result)
    end_row(job.request_id, 0)
    run_tick(usage)
    run = find("j").runs[0]
    assert run["uncommitted"] == {"count": 1, "first": ["left.txt"]}
    assert "git_unread" not in run


@pytest.mark.parametrize("merges", [False, True], ids=["alone", "pre-merge"])
def test_a_status_that_uses_its_time_costs_a_first_run_its_baseline_alone(
        usage, brief, tmp_path, monkeypatch, clock, merges):
    write_rotation(("a1", HARNESS_A, 1))
    repo_job(usage, brief, tmp_path, "j", merges=merges)
    work = tmp_path / "work" / "j"
    head = topic_to_merge(work)
    silent(monkeypatch, status, clock=clock)
    run_tick(usage)
    run = find("j").runs[0]
    assert (run["branch"], run["head"]) == ("main", head)
    assert "dirty_at_start" not in run
    assert (run["git_unread"]["at"], run["git_unread"]["open"]) == ("start", [])
    merged = commit(work, "work")
    end_row(find("j").request_id, 0)
    run_tick(usage)
    job = find("j")
    assert job.state == "done" and job.runs[0]["commits"] == [merged]


@pytest.mark.parametrize("merges", [False, True], ids=["alone", "pre-merge"])
def test_a_git_that_never_answers_takes_one_budget_of_a_first_start(
        usage, brief, tmp_path, monkeypatch, clock, merges):
    write_rotation(("a1", HARNESS_A, 1))
    repo_job(usage, brief, tmp_path, "j", merges=merges)
    monkeypatch.setattr(tick, "pre_merge", lambda *args, **kwargs: None)
    silent(monkeypatch, lambda args: "--show-toplevel" not in args, clock=clock)
    run_tick(usage)
    run = find("j").runs[0]
    assert run["git_unread"]["open"] == ["branch", "commits"]
    assert clock.passed_s == pytest.approx(tick.START_GIT_S, abs=0.5)


def test_a_settle_whose_status_alone_is_unread_records_it_and_is_the_tick_s_last(
        usage, brief, tmp_path, monkeypatch, clock):
    write_rotation(("a1", HARNESS_A, 3))
    names = ("j", "k", "m")
    for job_id in names:
        repo_job(usage, brief, tmp_path, job_id)
    run_tick(usage)
    made = {job_id: commit(tmp_path / "work" / job_id, "work") for job_id in names}
    for job_id in names:
        write_handoff(find(job_id), "state: done")
        end_row(find(job_id).request_id, 0)
    silent(monkeypatch, status, clock=clock)
    for settled, job_id in enumerate(names, 1):
        run_tick(usage)
        assert [find(one).state for one in names] == \
            ["done"] * settled + ["running"] * (len(names) - settled)
        assert clock.passed_s <= settled * 2 * tick.GIT_WAIT_S
        run = find(job_id).runs[0]
        assert run["commits"] == [made[job_id]] and "uncommitted" not in run
        assert (run["git_unread"]["at"], run["git_unread"]["open"]) == ("end", [])
        assert not any("checked" in text for text in notice_texts(find(job_id).seq))


def test_a_settle_that_faults_every_pass_holds_back_no_other_ended_run_for_good(
        usage, brief, tmp_path, monkeypatch, clock):
    write_rotation(("a1", HARNESS_A, 2))
    for job_id in ("j", "k"):
        repo_job(usage, brief, tmp_path, job_id)
    run_tick(usage)
    for job_id, state in (("j", "state: left"), ("k", "state: done")):
        write_handoff(find(job_id), state)
        end_row(find(job_id).request_id, 0)
    silent(monkeypatch, status, clock=clock)
    decide = tick.requeue.decide

    def broken(job, *args, **kwargs):
        if job.job_id == "j":
            raise RuntimeError("no verdict on j")
        return decide(job, *args, **kwargs)

    monkeypatch.setattr(tick.requeue, "decide", broken)
    run_tick(usage)
    assert [find(one).state for one in ("j", "k")] == ["running", "running"]
    run_tick(usage)
    assert [find(one).state for one in ("j", "k")] == ["running", "done"]
    assert not notice_texts(find("j").seq)
    run_tick(usage)
    [told] = notice_texts(find("j").seq)
    assert "no verdict on j" in told


def test_a_git_that_cannot_be_started_holds_back_no_other_job(
        usage, brief, tmp_path, monkeypatch):
    write_rotation(("a1", HARNESS_A, 2))
    for job_id in ("j", "k"):
        repo_job(usage, brief, tmp_path, job_id)
    no_git_dir = tmp_path / "no-git"
    no_git_dir.mkdir()
    monkeypatch.setenv("PATH", str(no_git_dir))
    run_tick(usage)
    jobs = [find("j"), find("k")]
    assert [job.state for job in jobs] == ["running", "running"]
    for job in jobs:
        assert job.runs[0]["git_unread"] == {
            "at": "start", "open": ["branch", "commits"], "said": "no git is on PATH"}
        write_handoff(job, "state: done")
        end_row(job.request_id, 0)
    run_tick(usage)
    assert [find(job.job_id).state for job in jobs] == ["done", "done"]
    for job in jobs:
        [text] = [one for one in notice_texts(job.seq) if "ended done" in one]
        assert "Its branch and commits weren't checked: no git is on PATH." in text


def test_a_git_gone_at_the_settle_holds_back_no_other_ended_run(
        usage, brief, tmp_path, monkeypatch):
    write_rotation(("a1", HARNESS_A, 2))
    for job_id in ("j", "k"):
        repo_job(usage, brief, tmp_path, job_id)
    run_tick(usage)
    for job_id in ("j", "k"):
        write_handoff(find(job_id), "state: done")
        end_row(find(job_id).request_id, 0)
    no_git_dir = tmp_path / "no-git"
    no_git_dir.mkdir()
    monkeypatch.setenv("PATH", str(no_git_dir))
    run_tick(usage)
    assert (find("j").state, find("k").state) == ("done", "done")
    for job_id in ("j", "k"):
        unread = find(job_id).runs[0]["git_unread"]
        assert (unread["at"], unread["said"]) == ("end", "no git is on PATH")


# -- a git ended in the middle of its work --------------------------------------------------


#: A clean filter that never comes to its end on its first `sys.argv[1]` runs, each kept
#: as a file beside it, and hands its input on after that.
SLOW_FILTER = """\
import pathlib, shutil, sys, time
runs = pathlib.Path(__file__).with_name("runs")
runs.mkdir(exist_ok=True)
n = len(list(runs.iterdir()))
(runs / str(n)).touch()
if n < int(sys.argv[1]):
    time.sleep(60)
shutil.copyfileobj(sys.stdin.buffer, sys.stdout.buffer)
"""


def held_add(work: Path, tmp_path: Path, times: int) -> Path:
    """Leave work in `work` that a real `git add` hangs on, the first `times` times;
    returns the dir that holds one file for each time git began on it."""
    script = tmp_path / "filter" / "slow.py"
    script.parent.mkdir()
    script.write_text(SLOW_FILTER, encoding="utf-8")
    (work / ".git" / "info").mkdir(exist_ok=True)
    (work / ".git" / "info" / "attributes").write_text("slow.txt filter=slow\n")
    git(work, "config", "filter.slow.clean",
        f'"{Path(sys.executable).as_posix()}" -I "{script.as_posix()}" {times}')
    (work / "slow.txt").write_bytes(b"work\n")
    return script.parent / "runs"


def ended_outright(monkeypatch) -> list[str]:
    """End each git that outlasts its limit with no signal before, as Windows always
    does, so that it can't clear up; returns the last argument of each one ended."""
    real_run = proc.run
    ended: list[str] = []

    def run(argv, *args, **kwargs):
        if os.name != "nt":
            kwargs = {**kwargs, "first_signal": "SIGKILL", "grace_s": 0}
        try:
            return real_run(argv, *args, **kwargs)
        except subprocess.TimeoutExpired:
            ended.append(str(argv[-1]))
            raise

    monkeypatch.setattr(proc, "run", run)
    return ended


def test_an_add_ended_at_its_limit_leaves_nothing_the_second_try_meets(
        tmp_path, monkeypatch):
    monkeypatch.setattr(tick, "TREE_WAIT_S", 5.0)
    work = repo(tmp_path)
    runs = held_add(work, tmp_path, 1)
    ended = ended_outright(monkeypatch)
    reads = tick.GitReads(str(work), budget_s=tick.SETTLE_GIT_S, at="end")
    found = tick.work_tree(str(work), reads)
    assert ended == ["--all"] and len(list(runs.iterdir())) == 2
    assert reads.unread() is None
    assert git(work, "ls-tree", "--name-only", str(found)).split() == \
        ["slow.txt", "start.txt"]
    assert not (work / ".git" / "index.lock").exists()


def test_a_work_tree_whose_add_is_ended_twice_leaves_progress_open(tmp_path, monkeypatch):
    monkeypatch.setattr(tick, "TREE_WAIT_S", 3.0)
    fire(monkeypatch)
    job = build_job(tmp_path)
    held_add(work_dir(tmp_path), tmp_path, 9)
    ended = ended_outright(monkeypatch)
    write_handoff(job, "state: left")
    end_row(job.request_id, 0)
    settle_build()
    run = find("j").runs[0]
    assert ended == ["--all", "--all"]
    assert run["end"]["outcome"] == "left" and run["commits"] == []
    assert run["progress"] is None
    assert (run["git_unread"]["at"], run["git_unread"]["open"]) == ("end", ["progress"])


def test_a_start_whose_add_is_ended_twice_records_its_work_tree_as_unread(
        usage, tmp_path, monkeypatch):
    monkeypatch.setattr(tick, "TREE_WAIT_S", 3.0)
    fire(monkeypatch)
    build_job(tmp_path)
    write_handoff(find("j"), "state: left")
    end_row(find("j").request_id, 0)
    monkeypatch.setattr(tick, "run_trees", lambda runs, **kwargs: {"progress": True})
    held_add(work_dir(tmp_path), tmp_path, 9)
    ended_outright(monkeypatch)
    settle_build()
    run = find("j").runs[1]
    assert "head" in run and "start_work_tree" not in run
    assert (run["git_unread"]["at"], run["git_unread"]["open"]) == ("start", ["progress"])


@pytest.mark.parametrize("step", ["read-tree", "--all", "write-tree"])
def test_each_step_of_the_work_tree_read_can_be_tried_again(tmp_path, monkeypatch, step):
    work = repo(tmp_path)
    (work / "new.txt").write_bytes(b"new\n")
    expected = tick.work_tree(str(work))
    if step == "read-tree":
        (work / ".git" / "index").unlink()
    real_run = proc.run
    locks: list[Path] = []

    def run(argv, *args, **kwargs):
        if step in argv and not locks:
            index = Path(kwargs["env"]["GIT_INDEX_FILE"])
            locks.append(index.with_name(f"{index.name}.lock"))
            locks[0].touch()
            raise subprocess.TimeoutExpired(argv, kwargs["timeout_s"])
        return real_run(argv, *args, **kwargs)

    monkeypatch.setattr(proc, "run", run)
    assert expected != tree(work)
    assert tick.work_tree(str(work)) == expected
    assert len(locks) == 1


def test_reading_the_work_tree_writes_no_submodule_s_index(tmp_path):
    work, library = repo(tmp_path), tmp_path / "library"
    library.mkdir()
    git(library, "init", "-q", "-b", "main")
    real(library, "part")
    git(work, "-c", "protocol.file.allow=always", "submodule", "--quiet", "add",
        library.as_posix(), "library")
    git(work, "commit", "-q", "-m", "library")
    part = work / "library" / "part.txt"
    os.utime(part, (1_000_000_000, 1_000_000_000))  # its index entry is out of date
    index = work / ".git" / "modules" / "library" / "index"
    before = index.read_bytes()
    assert tick.work_tree(str(work)) == tree(work)
    assert index.read_bytes() == before


# -- the words ------------------------------------------------------------------------------


@pytest.mark.parametrize(("length_s", "words"), [
    (20.0, "20 seconds"), (19.98664, "20 seconds"), (9.98664, "10 seconds"),
    (9.94, "9.9 seconds"), (1.99783, "2 seconds"), (1.02, "1 second"),
    (0.1, "0.1 seconds")])
def test_a_limit_is_named_in_a_time_a_person_reads(length_s, words):
    assert tick._seconds(length_s) == words


def test_a_second_try_with_a_cut_limit_names_no_raw_number(
        usage, brief, tmp_path, monkeypatch, clock):
    write_rotation(("a1", HARNESS_A, 1))
    repo_job(usage, brief, tmp_path, "j")
    monkeypatch.setattr(tick, "START_GIT_S", 2 * tick.GIT_WAIT_S - 0.01336)
    silent(monkeypatch, everything, clock=clock)
    run_tick(usage)
    said = find("j").runs[0]["git_unread"]["said"]
    assert re.fullmatch(r"git gave no answer in (10|9\.\d) seconds", said), said


def test_a_read_with_next_to_no_time_left_starts_no_git(tmp_path, monkeypatch, clock):
    starts = silent(monkeypatch, everything, clock=clock)
    reads = tick.GitReads(str(tmp_path), budget_s=5.02, at="end")
    assert reads.ask("rev-parse", "HEAD", wait_s=5.0) is None
    assert len(starts) == 1
    assert reads.said == "its git reads used their 5 seconds"
