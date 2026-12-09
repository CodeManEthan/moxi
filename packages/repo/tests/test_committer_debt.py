"""What a committer pass owes the shared index, and the ref transaction it lands and
settles with: `RefTransaction`, `own_index_env` and `changes()` on an index of its own."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from moxi_repo import gitrun
from tests.conftest import git, head


@pytest.fixture
def repo(tmp_path, monkeypatch) -> Path:
    """A repo with two commits on main, its branch back at the first: (repo)."""
    gitconfig = tmp_path / "gitconfig"
    gitconfig.write_text("[user]\n\tname = sample-bot\n\temail = bot@example.invalid\n"
                         "[init]\n\tdefaultBranch = main\n", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(gitconfig))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for name in ("GIT_CONFIG_COUNT", "GIT_INDEX_FILE"):
        monkeypatch.delenv(name, raising=False)
    path = tmp_path / "r"
    git(tmp_path, "init", "-q", "r")
    (path / "a.md").write_text("one\n", encoding="utf-8")
    git(path, "add", "a.md")
    git(path, "commit", "-q", "-m", "one")
    return path


def two_commits(repo: Path) -> tuple[str, str]:
    """B, HEAD now, and C, a child of B no ref holds."""
    b = head(repo)
    tree = git(repo, "write-tree").stdout.strip()
    c = git(repo, "commit-tree", tree, "-p", b, "-m", "two").stdout.strip()
    return b, c


# -- RefTransaction -------------------------------------------------------------------------

def test_an_update_from_the_right_old_value_lands_on_commit(repo):
    b, c = two_commits(repo)
    with gitrun.RefTransaction(repo, message="commit: two") as txn:
        txn.update("refs/heads/main", c, b)
        assert txn.prepare()
        assert head(repo) == b
        assert txn.commit()
    assert txn.state == "committed"
    assert head(repo) == c
    log = git(repo, "reflog", "-1", "--format=%gs", "refs/heads/main").stdout.strip()
    assert log == "commit: two"


def test_a_ref_that_moved_refuses_prepare_and_keeps_its_value(repo):
    b, c = two_commits(repo)
    with gitrun.RefTransaction(repo) as txn:
        txn.update("refs/heads/main", b, c)
        assert not txn.prepare()
    assert txn.state == "failed"
    assert "refs/heads/main" in txn.error
    assert head(repo) == b


def test_abort_and_a_close_before_commit_leave_the_ref(repo):
    b, c = two_commits(repo)
    with gitrun.RefTransaction(repo) as txn:
        txn.update("refs/heads/main", c, b)
        assert txn.prepare()
        assert txn.abort()
    assert txn.state == "aborted"
    with gitrun.RefTransaction(repo) as txn:
        txn.update("refs/heads/main", c, b)
        assert txn.prepare()
    assert txn.state == "aborted"
    assert head(repo) == b


def test_a_prepared_transaction_holds_the_ref_lock(repo):
    b, c = two_commits(repo)
    with gitrun.RefTransaction(repo) as txn:
        txn.update("refs/heads/main", c, b)
        assert txn.prepare()
        other = git(repo, "update-ref", "refs/heads/main", c, b, check=False)
        assert other.returncode != 0
        txn.commit()
    assert head(repo) == c


HOLDER = """
import sys, time
from moxi_repo import gitrun
repo, new, old, what = sys.argv[1:]
txn = gitrun.RefTransaction(repo)
txn.start()
txn.update("refs/heads/main", new, old)
assert txn.prepare()
print("prepared", flush=True)
if what == "die":
    import os
    os._exit(9)
time.sleep(0.5)
txn.commit()
txn.close()
"""


def _holder(repo: Path, new: str, old: str, what: str) -> subprocess.Popen:
    proc = subprocess.Popen([sys.executable, "-c", HOLDER, str(repo), new, old, what],
                            stdout=subprocess.PIPE, text=True)
    assert proc.stdout.readline().strip() == "prepared"
    return proc


def test_a_process_that_dies_after_prepare_changes_nothing(repo):
    b, c = two_commits(repo)
    proc = _holder(repo, c, b, "die")
    assert proc.wait(timeout=30) == 9
    deadline = time.monotonic() + 10
    while (Path(repo) / ".git" / "refs" / "heads" / "main.lock").exists():
        assert time.monotonic() < deadline
        time.sleep(0.05)
    assert head(repo) == b


def test_a_raised_lock_timeout_waits_out_a_landing_in_flight(repo):
    b, c = two_commits(repo)
    proc = _holder(repo, c, b, "commit")
    started = time.monotonic()
    config = (("core.filesRefLockTimeout", "5000"), ("reftable.lockTimeout", "5000"))
    with gitrun.RefTransaction(repo, config=config) as txn:
        txn.verify("refs/heads/main", c)
        assert txn.prepare(), txn.error
    assert time.monotonic() - started >= 0.3
    assert proc.wait(timeout=30) == 0
    assert head(repo) == c


def test_a_new_ref_needs_the_zero_id_and_is_made_once(repo):
    b, _ = two_commits(repo)
    zero = gitrun.zero_id(repo)
    assert zero == "0" * len(b)
    for want in (True, False):
        with gitrun.RefTransaction(repo) as txn:
            txn.update("refs/heads/other", b, zero)
            assert txn.prepare() is want
            if want:
                assert txn.commit()
    assert git(repo, "rev-parse", "refs/heads/other").stdout.strip() == b


def test_no_deref_moves_a_detached_head(repo):
    b, c = two_commits(repo)
    git(repo, "checkout", "-q", "--detach")
    with gitrun.RefTransaction(repo) as txn:
        txn.update("HEAD", c, b, no_deref=True)
        assert txn.prepare() and txn.commit()
    assert head(repo) == c
    assert git(repo, "rev-parse", "main").stdout.strip() == b


def test_an_unanswered_step_times_out_and_kills_git(repo, monkeypatch):
    txn = gitrun.RefTransaction(repo, timeout_s=0.2)
    monkeypatch.setattr(txn, "_send", lambda line: True)
    monkeypatch.setattr(gitrun.RefTransaction, "argv", property(
        lambda self: [sys.executable, "-c", "import time; time.sleep(30)"]))
    started = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired):
        txn.start()
    assert txn.state == "failed"
    txn.close()
    assert time.monotonic() - started < 10


# -- the own index --------------------------------------------------------------------------

def test_own_index_env_appends_after_the_callers_config_entries(repo, monkeypatch):
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "user.name")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "from-env")
    extra = gitrun.own_index_env(repo / ".git" / "own")
    assert extra["GIT_CONFIG_COUNT"] == "4"
    assert extra["GIT_CONFIG_KEY_1"] == "gc.auto"
    for key, want in (("user.name", "from-env"), ("gc.auto", "0"),
                      ("maintenance.auto", "false"), ("core.splitIndex", "false")):
        done = gitrun.git(repo, "config", "--get", key, extra_env=extra)
        assert done.stdout.strip() == want, key


def test_own_index_env_without_entries_starts_at_zero(repo):
    extra = gitrun.own_index_env("x")
    assert extra["GIT_INDEX_FILE"] == "x"
    assert extra["GIT_CONFIG_COUNT"] == str(len(gitrun.OWN_INDEX_CONFIG))
    assert extra["GIT_CONFIG_KEY_0"] == "gc.auto"


def test_changes_reads_an_index_of_its_own_against_a_base(repo):
    b = head(repo)
    own = repo / ".git" / "own-index"
    env = {**os.environ, "GIT_INDEX_FILE": str(own)}
    git(repo, "read-tree", b, env=env)
    (repo / "b.md").write_text("two\n", encoding="utf-8")
    git(repo, "add", "b.md", env=env)
    (repo / "c.md").write_text("three\n", encoding="utf-8")
    git(repo, "add", "c.md")
    assert [c.path for c in gitrun.changes(repo, index=own)] == ["b.md"]
    assert [c.path for c in gitrun.changes(repo)] == ["c.md"]
    git(repo, "commit", "-q", "-m", "c")
    got = gitrun.changes(repo, index=own, base=b)
    assert [(c.status, c.path) for c in got] == [("A", "b.md")]
    moved = gitrun.changes(repo, index=own)
    assert sorted((c.status, c.path) for c in moved) == [("A", "b.md"), ("D", "c.md")]


def test_changes_raises_on_a_bad_base(repo):
    with pytest.raises(gitrun.GitFailed):
        gitrun.changes(repo, base="0" * 40)


def test_a_thread_holding_a_transaction_does_not_block_another_ref(repo):
    b, c = two_commits(repo)
    done = threading.Event()
    with gitrun.RefTransaction(repo) as txn:
        txn.update("refs/heads/main", c, b)
        assert txn.prepare()

        def other():
            with gitrun.RefTransaction(repo) as second:
                second.update("refs/heads/side", b, gitrun.zero_id(repo))
                assert second.prepare() and second.commit()
            done.set()

        thread = threading.Thread(target=other)
        thread.start()
        thread.join(timeout=30)
        assert done.is_set()
        txn.commit()
    assert head(repo) == c
