"""The git calls the launcher's page server reaches start git with its stdin closed. On
Windows a child that shares the page server's stdin, the pipe one of its threads reads,
may never come back, so a preview or a queue listing that runs git would hang there."""

from __future__ import annotations

import subprocess

import pytest

from moxi_launcher import brief_text, forkbase, queue, rotation, seed, tick


@pytest.fixture
def git_calls(monkeypatch):
    """Each git call's keyword arguments, the call itself run as it was asked."""
    calls: list[dict] = []
    real = subprocess.run

    def spy(argv, *args, **kwargs):
        if argv and argv[0] == "git":
            calls.append(kwargs)
        return real(argv, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", spy)
    return calls


@pytest.fixture
def repo(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True, stdin=subprocess.DEVNULL)
    return tmp_path


def _all_closed(calls: list[dict]) -> None:
    assert calls
    assert all(kwargs.get("stdin") is subprocess.DEVNULL for kwargs in calls), calls


def test_a_previews_git_tree_starts_git_with_stdin_closed(repo, git_calls):
    brief_text.git_tree(str(repo))
    _all_closed(git_calls)


def test_a_fork_base_common_dir_starts_git_with_stdin_closed(repo, git_calls):
    assert forkbase.common_dir(str(repo)) is not None
    _all_closed(git_calls)


def test_a_fork_base_ref_commit_starts_git_with_stdin_closed(repo, git_calls):
    assert rotation.ref_commit(str(repo), "HEAD") is None
    _all_closed(git_calls)


def test_a_trust_roots_git_starts_with_stdin_closed(repo, git_calls):
    assert seed.trust_root(repo) == repo.resolve()
    _all_closed(git_calls)


def test_a_trust_readings_common_dir_starts_git_with_stdin_closed(repo, git_calls):
    assert seed._common_dir(repo) == (repo / ".git").resolve()
    _all_closed(git_calls)


def test_the_queues_worktree_question_starts_git_with_stdin_closed(repo, git_calls):
    assert queue._in_git(str(repo))
    _all_closed(git_calls)


def test_the_count_of_uncommitted_paths_starts_git_with_stdin_closed(repo, git_calls):
    assert tick.uncommitted(str(repo)) == (0, [])
    _all_closed(git_calls)


def test_the_ticks_other_git_reads_start_git_with_stdin_closed(repo, git_calls):
    assert tick._git(str(repo), "rev-parse", "--is-inside-work-tree") == "true"
    _all_closed(git_calls)
