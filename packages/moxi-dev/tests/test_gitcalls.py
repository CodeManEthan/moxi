"""`moxi_dev.gitcalls`: the git calls the steps share."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from moxi import git
from moxi_dev import gitcalls

ENDED = 0xC000013A if sys.platform == "win32" else -9


def run_git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path) -> Path:
    """A repository with a tracked file, an untracked one and an ignored one."""
    root = tmp_path / "repo"
    (root / "sub").mkdir(parents=True)
    run_git(root, "init", "-q")
    (root / ".gitignore").write_text("ignored.py\n", encoding="utf-8")
    for name in ("b.py", "sub/näme.py", "ignored.py"):
        (root / name).write_text("", encoding="utf-8")
    run_git(root, "add", "b.py", ".gitignore")
    return root


def ended(monkeypatch) -> None:
    """Make every git one that was ended before it finished."""
    def run(root, *args, **options):
        return git.Answer(("git", *args), git.FAILED, ENDED, b"half\0", b"half a word", 600.0)

    monkeypatch.setattr(gitcalls.git, "run", run)


def no_git(monkeypatch, tmp_path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))


# --- the list of files ---------------------------------------------------------------------

def test_files_are_the_tracked_and_the_untracked_less_the_ignored(repo):
    assert gitcalls.files(repo) == [".gitignore", "b.py", "sub/näme.py"]
    assert gitcalls.files(repo, "*.py") == ["b.py", "sub/näme.py"]
    assert gitcalls.files(repo / "sub") == ["näme.py"]


def test_a_file_in_conflict_is_listed_once(repo):
    run_git(repo, "config", "user.name", "Test")
    run_git(repo, "config", "user.email", "test@example.com")
    run_git(repo, "commit", "-qm", "start")
    run_git(repo, "checkout", "-qb", "theirs")
    (repo / "b.py").write_text("theirs\n", encoding="utf-8")
    run_git(repo, "commit", "-qam", "theirs")
    run_git(repo, "checkout", "-q", "-")
    (repo / "b.py").write_text("ours\n", encoding="utf-8")
    run_git(repo, "commit", "-qam", "ours")
    subprocess.run(["git", "-C", str(repo), "merge", "-q", "theirs"], capture_output=True)
    stages = gitcalls.read(repo, "ls-files", "-z", "--unmerged").text
    assert stages.count("b.py") == 3
    assert gitcalls.files(repo).count("b.py") == 1


def test_files_are_read_from_the_callers_index_unless_told_otherwise(repo, tmp_path,
                                                                     monkeypatch):
    """A pre-commit hook's `git commit <path>` hands a step an index of its own."""
    monkeypatch.setenv("GIT_INDEX_FILE", str(tmp_path / "hook-index"))
    (repo / "only-there.py").write_text("", encoding="utf-8")
    run_git(repo, "add", "only-there.py")
    (repo / "only-there.py").unlink()
    assert "only-there.py" in gitcalls.files(repo)
    assert "only-there.py" not in gitcalls.files(repo, clean_env=True)


def test_outside_a_repository_only_walk_lists_the_files(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    root = tmp_path / "plain"
    (root / "sub").mkdir(parents=True)
    (root / "sub" / "a.py").write_text("", encoding="utf-8")
    assert gitcalls.files(root, walk=True) == ["sub/a.py"]
    with pytest.raises(subprocess.CalledProcessError):
        gitcalls.files(root)


def test_a_git_without_an_answer_is_never_walked_past(repo, tmp_path, monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(gitcalls, "TIMEOUT_S", 0)
        with pytest.raises(subprocess.TimeoutExpired):
            gitcalls.files(repo, walk=True)
    with monkeypatch.context() as patch:
        ended(patch)
        with pytest.raises(subprocess.CalledProcessError):
            gitcalls.files(repo, walk=True)
    no_git(monkeypatch, tmp_path)
    with pytest.raises(FileNotFoundError):
        gitcalls.files(repo, walk=True)


# --- an answer, or the step's own error ----------------------------------------------------

class StepError(Exception):
    pass


def test_read_gives_the_answer_or_the_steps_error(repo):
    assert gitcalls.read(repo, "rev-parse", "--is-inside-work-tree").line == "true"
    assert gitcalls.read(repo, "cat-file", "--batch-check", stdin_data=b"no-such\n").out == (
        b"no-such missing\n")
    seen = []

    def refusal(answer):
        seen.append(answer)
        return StepError(gitcalls.words(answer))

    with pytest.raises(StepError, match="Needed a single revision"):
        gitcalls.read(repo, "rev-parse", "--verify", "no-such-rev", refusal=refusal)
    assert [answer.state for answer in seen] == [git.FAILED]


def test_read_tells_no_repository_from_a_refusal_when_asked(repo, tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    states = []

    def refusal(answer):
        states.append(answer.state)
        return StepError()

    for root in (tmp_path, repo / "gone"):
        with pytest.raises(StepError):
            gitcalls.read(root, "rev-parse", "HEAD", refusal=refusal, tell_no_repo=True)
    assert states == [git.NO_REPO, git.FAILED]


def test_answered_gives_a_no_and_raises_only_without_an_answer(repo, tmp_path, monkeypatch):
    assert gitcalls.answered(repo, "rev-parse", "--is-inside-work-tree").line == "true"
    assert gitcalls.answered(repo, "rev-parse", "--verify", "-q", "HEAD").code == 1
    seen = []

    def refusal(answer):
        seen.append(answer.state)
        return StepError()

    def asked():
        with pytest.raises(StepError):
            gitcalls.answered(repo, "rev-parse", "HEAD", refusal=refusal)

    with monkeypatch.context() as patch:
        patch.setattr(gitcalls, "TIMEOUT_S", 0)
        asked()
    with monkeypatch.context() as patch:
        ended(patch)
        asked()
    no_git(monkeypatch, tmp_path)
    asked()
    assert seen == [git.TIMED_OUT, git.FAILED, git.NOT_RUN]


def test_a_place_is_none_only_in_no_repository(repo, tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    top = ("--show-toplevel",)
    assert Path(gitcalls.place(repo / "sub", *top)).samefile(repo)
    plain = tmp_path / "plain"
    plain.mkdir()
    assert gitcalls.place(plain, *top) is None
    # A format no git knows: the repository is there, and git refuses to read it.
    run_git(repo, "config", "core.repositoryformatversion", "99")
    with pytest.raises(subprocess.CalledProcessError):
        gitcalls.place(repo, *top)
    monkeypatch.setattr(gitcalls, "TIMEOUT_S", 0)
    with pytest.raises(StepError):
        gitcalls.place(plain, *top, refusal=lambda answer: StepError(answer.state))


def test_words_are_all_git_wrote_or_why_it_gave_no_answer():
    def words(state, code, err):
        return gitcalls.words(git.Answer(("git",), state, code, b"", err, 600.0))

    assert words(git.FAILED, 128, b"warning: one\nfatal: two\n") == "warning: one\nfatal: two"
    assert words(git.FAILED, 1, b"") == "git exited 1"
    assert words(git.TIMED_OUT, None, b"half") == "git gave no answer in 600 seconds"
    assert words(git.NOT_RUN, None, b"") == "no git is on PATH"
    assert words(git.FAILED, ENDED, b"half").startswith("git was ended ")


def test_every_call_gets_the_time_limit_and_may_ask(monkeypatch, tmp_path):
    seen = []

    def run(root, *args, **options):
        seen.append(options)
        return git.Answer(("git",), git.OK, 0, b"", b"", options["timeout_s"])

    monkeypatch.setattr(gitcalls.git, "run", run)
    gitcalls.ask(tmp_path, "status")
    gitcalls.read(tmp_path, "status", clean_env=True)
    gitcalls.files(tmp_path)
    assert [(one["timeout_s"], one["asks"], one["clean_env"]) for one in seen] == [
        (600.0, True, False), (600.0, True, True), (600.0, True, False)]
