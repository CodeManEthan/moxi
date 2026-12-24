"""repo's `git()`, `git_env()` and `RefTransaction` over the core's git call: what repo
adds to the environment, what a caller sees of a git that gives no answer, and which git
is started."""

from __future__ import annotations

import os
import subprocess
import sys

import pytest
from moxi import git as core
from moxi import proc
from moxi_dev.testing import console_script

from moxi_repo import api, checks, gitrun
from tests.conftest import git

SSH_VARS = ("GIT_SSH", "GIT_SSH_COMMAND")


@pytest.fixture(autouse=True)
def own_env(tmp_path, monkeypatch):
    """No git settings and no ssh of the account's."""
    for name in (*core.LOCAL_VARS, *core.PATHSPEC_VARS, *SSH_VARS):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q", "r")
    return tmp_path / "r"


@pytest.fixture
def calls(monkeypatch):
    """`proc.run` replaced by one that notes each command and its environment, and gives
    the next of `ends`: an exception to raise or an exit code (0 when none is left)."""
    seen: list[tuple[list[str], dict]] = []
    ends: list = []

    def run(argv, **options):
        seen.append((argv, options["env"]))
        end = ends.pop(0) if ends else 0
        if isinstance(end, BaseException):
            raise end
        return subprocess.CompletedProcess(argv, end, b"", b"")

    monkeypatch.setattr(proc, "run", run)
    return seen, ends


# -- the environment ------------------------------------------------------------------------

def test_the_local_variables_are_the_cores_and_no_git_is_asked(calls):
    assert gitrun.local_env_vars() == core.LOCAL_VARS
    assert api.PATHSPEC_VARS == core.PATHSPEC_VARS
    assert calls[0] == []


def test_the_env_drops_gits_variables_the_settings_included(monkeypatch):
    for name in (*core.LOCAL_VARS, *core.PATHSPEC_VARS):
        monkeypatch.setenv(name, "1")
    env = gitrun.git_env()
    assert not {*core.LOCAL_VARS, *core.PATHSPEC_VARS} & set(env)
    assert env["GIT_TERMINAL_PROMPT"] == "0"
    kept = gitrun.git_env(clean_env=False)
    assert {*core.LOCAL_VARS, *core.PATHSPEC_VARS} <= set(kept)


def test_the_env_sets_batch_ssh_unless_the_user_set_an_ssh(monkeypatch):
    assert gitrun.git_env()["GIT_SSH_COMMAND"] == core.BATCH_SSH
    assert "GIT_SSH_COMMAND" not in gitrun.git_env(batch_ssh=False)
    monkeypatch.setenv("GIT_SSH", "my-ssh")
    assert "GIT_SSH_COMMAND" not in gitrun.git_env()
    monkeypatch.setenv("GIT_SSH_COMMAND", "my-ssh -v")
    assert gitrun.git_env()["GIT_SSH_COMMAND"] == "my-ssh -v"


def test_the_callers_variables_win_over_the_author_and_the_rest():
    env = gitrun.git_env(author=("bot", "bot@example.invalid"),
                         extra={"GIT_AUTHOR_NAME": "ann", "GIT_SSH_COMMAND": "their-ssh",
                                "GIT_TERMINAL_PROMPT": "1", "GIT_INDEX_FILE": "own"})
    assert (env["GIT_AUTHOR_NAME"], env["GIT_COMMITTER_NAME"]) == ("ann", "bot")
    assert env["GIT_AUTHOR_EMAIL"] == env["GIT_COMMITTER_EMAIL"] == "bot@example.invalid"
    assert (env["GIT_SSH_COMMAND"], env["GIT_TERMINAL_PROMPT"], env["GIT_INDEX_FILE"]) == (
        "their-ssh", "1", "own")


def test_every_command_runs_ssh_in_batch_mode_not_only_one_that_names_a_remote(calls, repo):
    # A checkout in a partial clone fetches by itself.
    gitrun.git(repo, "checkout", "main")
    [(argv, env)] = calls[0]
    assert argv[1:] == ["-C", str(repo), "checkout", "main"]
    assert env["GIT_SSH_COMMAND"] == core.BATCH_SSH


@pytest.mark.parametrize("config, sent", [(0, None), (1, core.BATCH_SSH)])
def test_a_push_gives_way_to_the_repos_own_ssh_and_else_asks_nothing(calls, repo, monkeypatch,
                                                                     config, sent):
    seen, _ = calls

    def run(argv, **options):
        seen.append((argv, options["env"]))
        read = "core.sshCommand" in argv
        return subprocess.CompletedProcess(argv, config if read else 0,
                                           b"my-ssh\n" if read and config == 0 else b"", b"")

    monkeypatch.setattr(proc, "run", run)
    gitrun.git(repo, "push", "origin")
    assert [argv[3] for argv, _ in seen] == ["config", "push"]
    assert seen[-1][1].get("GIT_SSH_COMMAND") == sent


def test_the_repo_named_is_read_from_inside_another_repos_hook(tmp_path, repo, monkeypatch):
    git(tmp_path, "init", "-q", "other")
    monkeypatch.setenv("GIT_DIR", str(tmp_path / "other" / ".git"))
    done = gitrun.git(repo, "rev-parse", "--show-toplevel")
    assert os.path.samefile(done.stdout.strip(), repo)
    hooked = gitrun.git(repo, "rev-parse", "--git-dir", clean_env=False)
    assert os.path.samefile(hooked.stdout.strip(), tmp_path / "other" / ".git")


# -- what a caller gets ---------------------------------------------------------------------

def test_stdout_is_text_or_bytes_and_stderr_is_text(repo):
    done = gitrun.git(repo, "hash-object", "--stdin", stdin_data="å\n")
    assert done.returncode == 0 and isinstance(done.stdout, str)
    raw = gitrun.git(repo, "hash-object", "--stdin", stdin_data="å\n".encode(), binary=True)
    assert raw.stdout == done.stdout.encode()
    bad = gitrun.git(repo, "rev-parse", "--verify", "no-such", binary=True)
    assert bad.returncode == 128 and bad.stdout == b"" and isinstance(bad.stderr, str)
    assert bad.stderr


def test_a_git_past_its_limit_raises(tmp_path, repo, monkeypatch):
    slow = tmp_path / "slow"
    slow.mkdir()
    console_script(slow, "git", "import time; time.sleep(60)")
    monkeypatch.setenv("PATH", str(slow) + os.pathsep + os.environ["PATH"])
    with pytest.raises(subprocess.TimeoutExpired) as caught:
        gitrun.git(repo, "status", timeout_s=1)
    assert caught.value.timeout == 1


def test_a_missing_git_raises_and_one_in_the_folder_is_left_alone(tmp_path, monkeypatch):
    here = tmp_path / "here"
    here.mkdir()
    console_script(here, "git", "import pathlib; pathlib.Path('ran.txt').write_text('x')")
    monkeypatch.chdir(here)
    monkeypatch.setenv("PATH", str(tmp_path / "nothing"))
    with pytest.raises(FileNotFoundError):
        gitrun.git(here, "status")
    txn = gitrun.RefTransaction(here)
    with pytest.raises(FileNotFoundError):
        txn.start()
    assert txn.state == "new"
    txn.close()
    assert not (here / "ran.txt").exists()


def test_a_push_is_not_started_when_git_doesnt_say_which_ssh_is_the_users(calls, repo):
    seen, ends = calls
    ends.append(subprocess.TimeoutExpired(["git"], 30))
    with pytest.raises(subprocess.TimeoutExpired):
        gitrun.git(repo, "push", "origin")
    assert [argv[3] for argv, _ in seen] == ["config"]


# -- which git ------------------------------------------------------------------------------

def test_a_transaction_starts_the_git_the_core_finds(repo):
    with gitrun.RefTransaction(repo) as txn:
        assert txn.argv[0] == core.find()
        assert txn.abort()


def test_the_doctor_asks_the_git_it_names(tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    named = console_script(other, "git", "print('git version 2.41.0')")
    assert checks._version_of(str(named)) == (2, 41, 0)
    broken = tmp_path / "broken"
    broken.mkdir()
    assert checks._version_of(str(console_script(broken, "git", "raise SystemExit(3)"))) is None
    assert checks._version_of(str(tmp_path / "gone" / "git")) is None
