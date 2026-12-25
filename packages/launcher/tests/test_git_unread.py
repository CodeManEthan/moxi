"""A settle's git reads go through one reader: what git leaves unanswered is not known,
is recorded on the run (`git_unread`), and nothing is decided from it; what git did
answer is used."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest
from moxi import proc

from moxi_launcher import queue, tick
from test_queue_marks import (commit, commit_notices, fire, git, run_tick, started,
                              write_handoff)
from test_queue_stop_counts import build_job, real, told, unasked, work_dir
from test_queue_stop_counts import settle as settle_build
from test_tick import Comms, Usage, end_row, find, notice_texts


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


def silent(monkeypatch, hangs, *, answers_after: int | None = None) -> list[list[str]]:
    """Make each git start whose arguments `hangs` picks give no answer (its time limit
    passes), or, with `answers_after`, only that many times; returns those starts."""
    real_run = proc.run
    seen: list[list[str]] = []

    def run(argv, *args, **kwargs):
        if isinstance(argv, list) and argv and Path(str(argv[0])).stem == "git" \
                and hangs([str(one) for one in argv[1:]]) \
                and (answers_after is None or len(seen) < answers_after):
            seen.append([str(one) for one in argv])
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


def test_a_folder_git_refuses_fails_with_git_s_words(tmp_path):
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
        job = unasked(find("j"))
        assert job.state == "running", n
    assert [one["progress"] for one in job.runs[:3]] == [False, None, False]
    comms = Comms()
    job = unasked(find("j"), comms)
    assert (job.state, job.reason) == ("failed", "hand-off-loop")
    [text] = [one for one in told(comms) if "hand-off-loop" in one]
    named = text.split("Read their hand-offs first: ")[1]
    assert re.findall(r"[\\/](\d+\.md)", named) == ["1.md", "3.md", "4.md"]


def test_three_unread_hand_offs_in_a_row_fail_as_git_unread(tmp_path, monkeypatch):
    fire(monkeypatch)
    job = build_job(tmp_path)
    silent_settles(monkeypatch, {1, 2, 3})
    for n in range(2):
        job = unasked(find("j"))
        assert job.state == "running", n
        assert job.runs[n]["progress"] is None
        assert job.runs[n]["git_unread"]["open"] == ["branch", "commits", "progress"]
    comms = Comms()
    job = unasked(find("j"), comms)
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
        job = find("j")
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
        job = unasked(find("j"))
        assert job.state == "running", n
    assert [one["progress"] for one in job.runs[:5]] == [None, None, True, None, None]
