"""What a committer pass owes the shared index, and the ref transaction it lands and
settles with: `RefTransaction`, `own_index_env` and `changes()` on an index of its own;
the debt a landing writes, the catch-up that pays it, the settling that clears one whose
commit never landed, and the old stranded record released once. The repo shapes at the
end (unborn, split index, linked worktree) run on every system."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

import moxi_repo
from moxi_repo import catchup, committer, gitrun
from tests.conftest import git, head
from tests.test_commit_records import OPEN, commit_key, doctor_records, is_open, text
from tests.test_committer import in_head, last_files, spec, staged, write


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
if what == "hold":
    sys.stdin.read()
    txn.abort()
    raise SystemExit(0)
time.sleep(0.5)
txn.commit()
txn.close()
"""


def _holder(repo: Path, new: str, old: str, what: str) -> subprocess.Popen:
    proc = subprocess.Popen([sys.executable, "-c", HOLDER, str(repo), new, old, what],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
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


def test_gitrun_names_its_exports_in_sorted_order():
    assert gitrun.__all__ == sorted(gitrun.__all__)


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


# -- the debt ------------------------------------------------------------------------------

@pytest.fixture
def short_wait(monkeypatch):
    """A pass waits for git's index lock 0.2 s, not 30 s."""
    monkeypatch.setattr(catchup, "INDEX_WAIT_S", 0.2)


def index_lock(repo: Path) -> Path:
    return repo / ".git" / "index.lock"


def owed(repo: Path) -> dict | None:
    return committer.read_state(repo / ".git").get(committer.OWED)


def entry(repo: Path, name: str = "demo/snap") -> dict:
    return committer.read_state(repo / ".git")["specs"].get(name, {})


def entries(repo: Path) -> str:
    return git(repo, "ls-files", "-s").stdout


def lock_at_catch_up(monkeypatch, repo: Path, before=None, lock: Path | None = None):
    """git's index lock (`lock`, default the main worktree's) is taken just as the landing
    pass starts its catch-up (after `before`, when given); the returned call puts the real
    catch-up back."""
    real = catchup.pay

    def pay(*args, **kw):
        if before is not None:
            before()
        (lock or index_lock(repo)).write_text("", encoding="utf-8")
        return real(*args, **kw)

    monkeypatch.setattr(catchup, "pay", pay)
    return lambda: monkeypatch.setattr(catchup, "pay", real)


def made_by_hand(repo: Path, name: str, content: str = "by hand\n") -> tuple[str, str]:
    """The parent B (HEAD) and a commit C of `name` made in an index of its own, as a
    pass makes it; the shared index and every ref are left as they were."""
    b = head(repo)
    write(repo, name, content)
    own = {"GIT_INDEX_FILE": str(repo / ".git" / "by-hand-index")}
    git(repo, "read-tree", b, env=own)
    git(repo, "add", name, env=own)
    tree = git(repo, "write-tree", env=own).stdout.strip()
    (repo / ".git" / "by-hand-index").unlink()
    return b, git(repo, "commit-tree", tree, "-p", b, "-m", "by hand").stdout.strip()


def owe(repo: Path, b: str | None, c: str, spec_name: str = "demo/snap") -> None:
    debt = {"commit": c, "parent": b, "ref": "refs/heads/main", "spec": spec_name, "at": 1.0,
            "top": str(repo), "git_dir": str(repo / ".git"), "tree": "."}
    committer._change_data(repo / ".git", lambda data: data.__setitem__(committer.OWED, debt))


def test_a_catch_up_that_meets_the_lock_stays_owed_until_a_later_pass_pays(
        repo, monkeypatch, short_wait):
    b = head(repo)
    write(repo, "notes/a.md")
    restore = lock_at_catch_up(monkeypatch, repo)
    result = moxi_repo.commit(spec(repo))
    restore()
    sha = result.sha
    assert result.status == "committed" and sha == head(repo), result
    assert result.detail == ("the index of 1 committed path is owed: git's index lock was "
                             "held for 0.2 s")
    assert result.detail in result.line()
    debt = owed(repo)
    assert (debt["commit"], debt["parent"], debt["ref"], debt["spec"]) == (
        sha, b, "refs/heads/main", "demo/snap")
    key = commit_key(repo)
    assert is_open(key) == OPEN
    assert (f"commit {sha[:7]}'s 1 path is behind in the index; a plain git commit now "
            "would undo it") in text(key)
    assert doctor_records()[key]["fix"].endswith("the next pass catches the index up")
    # Owed: every later pass, throttled or not, ends index-busy and commits nothing.
    write(repo, "notes/b.md")
    want = f"git's index lock is held; the index of 1 path commit {sha[:7]} changed is owed"
    for interval in (3600, 0):
        busy = moxi_repo.commit(spec(repo, min_interval_s=interval))
        assert (busy.status, busy.detail, head(repo)) == ("index-busy", want, sha)
    assert entry(repo)["index_busy_passes"] == 2
    index_lock(repo).unlink()
    paid = moxi_repo.commit(spec(repo, min_interval_s=3600))
    assert paid.status == "throttled"
    assert owed(repo) is None and is_open(key) == set()
    assert staged(repo) == [] and head(repo) == sha


def test_the_lock_held_before_landing_lands_nothing_and_owes_nothing(repo, short_wait):
    b = head(repo)
    write(repo, "notes/a.md")
    index_lock(repo).write_text("", encoding="utf-8")
    try:
        result = moxi_repo.commit(spec(repo))
    finally:
        index_lock(repo).unlink()
    assert result.status == "index-busy" and "nothing was committed" in result.detail
    assert head(repo) == b and owed(repo) is None
    assert entry(repo)["index_busy_passes"] == 1


def test_a_path_staged_while_the_catch_up_waits_is_kept(repo, monkeypatch):
    monkeypatch.setattr(catchup, "INDEX_WAIT_S", 10.0)
    write(repo, "notes/a.md", "ours\n")
    timers = []

    def theirs():
        write(repo, "notes/a.md", "theirs\n")
        git(repo, "add", "notes/a.md")
        timer = threading.Timer(0.3, index_lock(repo).unlink)
        timers.append(timer)

    restore = lock_at_catch_up(monkeypatch, repo, before=theirs)
    # Free the lock 0.3 s into the catch-up's wait.
    waits = catchup.held_index_lock

    def held(git_dir, wait_s):
        for timer in timers:
            timer.start()
        return waits(git_dir, wait_s)

    monkeypatch.setattr(catchup, "held_index_lock", held)
    result = moxi_repo.commit(spec(repo))
    for timer in timers:
        timer.join()
    restore()
    assert result.status == "committed" and result.detail == "", result
    assert git(repo, "show", "HEAD:notes/a.md").stdout == "ours\n"
    blob = git(repo, "hash-object", "notes/a.md").stdout.strip()
    assert git(repo, "ls-files", "-s", "notes/a.md").stdout.split()[1] == blob
    assert owed(repo) is None


def test_a_debt_whose_commit_landed_is_paid_by_the_next_pass(repo):
    b, c = made_by_hand(repo, "notes/a.md")
    owe(repo, b, c)
    git(repo, "update-ref", "refs/heads/main", c, b)
    assert "notes/a.md" in git(repo, "status", "--porcelain").stdout
    result = moxi_repo.commit(spec(repo))
    assert result.status == "clean" and result.left == (), result
    assert git(repo, "status", "--porcelain").stdout == "" and owed(repo) is None


def test_a_debt_whose_commit_never_landed_is_cleared_and_the_index_left(repo):
    b, c = made_by_hand(repo, "notes/a.md")
    owe(repo, b, c)
    before = entries(repo)
    result = moxi_repo.commit(spec(repo, paths=("docs",)))
    assert result.status == "clean", result
    assert owed(repo) is None and head(repo) == b and entries(repo) == before


def test_a_landing_in_flight_is_waited_out_then_paid(repo):
    b, c = made_by_hand(repo, "notes/a.md")
    proc = _holder(repo, c, b, "commit")
    owe(repo, b, c)
    result = moxi_repo.commit(spec(repo))
    assert proc.wait(timeout=30) == 0
    assert result.status == "clean", result
    assert head(repo) == c and owed(repo) is None
    assert git(repo, "status", "--porcelain").stdout == ""


def test_a_ref_lock_held_through_the_settle_is_index_busy_and_not_counted(repo, monkeypatch):
    monkeypatch.setattr(catchup, "SETTLE_LOCK_MS", 50)
    b, c = made_by_hand(repo, "notes/a.md")
    other = git(repo, "commit-tree", git(repo, "rev-parse", "HEAD^{tree}").stdout.strip(),
                "-p", b, "-m", "other").stdout.strip()
    owe(repo, b, c)
    proc = _holder(repo, other, b, "hold")
    try:
        result = moxi_repo.commit(spec(repo))
    finally:
        proc.stdin.close()
        assert proc.wait(timeout=30) == 0
    assert result.status == "index-busy", result
    assert result.detail.startswith("the lock of refs/heads/main was held through 3 tries; "
                                    f"the index of 1 path commit {c[:7]} changed is owed")
    assert "index_busy_passes" not in entry(repo)
    assert owed(repo)["commit"] == c and head(repo) == b
    # Freed, the next pass finds the commit absent and clears the debt.
    assert moxi_repo.commit(spec(repo)).status == "committed"
    assert owed(repo) is None and staged(repo) == []


def test_one_specs_debt_is_paid_by_another_specs_pass(repo, monkeypatch, short_wait):
    write(repo, "notes/a.md")
    restore = lock_at_catch_up(monkeypatch, repo)
    first = moxi_repo.commit(spec(repo))
    restore()
    index_lock(repo).unlink()
    assert first.status == "committed" and owed(repo)["spec"] == "demo/snap"
    assert is_open(commit_key(repo)) == OPEN
    write(repo, "docs/b.md")
    other = moxi_repo.commit(spec(repo, name="demo/other", paths=("notes", "docs")))
    assert other.status == "committed" and other.files == ("docs/b.md",), other
    assert other.left == ()
    assert owed(repo) is None and is_open(commit_key(repo)) == set()
    assert staged(repo) == []


def test_a_debt_the_lock_blocks_counts_toward_the_stale_run(repo, monkeypatch, short_wait):
    write(repo, "notes/a.md")
    restore = lock_at_catch_up(monkeypatch, repo)
    moxi_repo.commit(spec(repo))
    restore()
    key = commit_key(repo, "demo/other")
    try:
        for n in range(1, committer.STALE_INDEX_PASSES + 1):
            busy = moxi_repo.commit(spec(repo, name="demo/other", min_interval_s=3600))
            assert busy.status == "index-busy"
            assert entry(repo, "demo/other")["index_busy_passes"] == n
            assert is_open(key) == (OPEN if n == committer.STALE_INDEX_PASSES else set())
        assert "index.lock" in text(key)
    finally:
        index_lock(repo).unlink()
    assert moxi_repo.commit(spec(repo, name="demo/other")).status == "clean"
    assert is_open(key) == set() and owed(repo) is None


def test_a_debt_that_cannot_be_written_aborts_the_landing(repo, monkeypatch):
    b = head(repo)
    write(repo, "notes/a.md")

    def fails(*args, **kw):
        raise OSError("disk full")

    monkeypatch.setattr(committer, "_owe", fails)
    result = moxi_repo.commit(spec(repo))
    assert result.status == "error" and "nothing landed" in result.detail, result
    assert head(repo) == b and owed(repo) is None
    assert not (repo / ".git" / "refs" / "heads" / "main.lock").exists()
    assert staged(repo) == []


def test_a_head_detached_mid_pass_moves_no_branch(repo):
    b = head(repo)
    write(repo, "notes/a.md")
    seen = []

    def prepare(ctx):
        if not seen:
            git(repo, "checkout", "-q", "--detach")
        seen.append(True)
        return moxi_repo.Prepared()

    result = moxi_repo.commit(spec(repo, prepare=prepare))
    assert result.status == "committed" and len(seen) == 2, result
    assert git(repo, "rev-parse", "refs/heads/main").stdout.strip() == b
    assert head(repo) == result.sha and owed(repo) is None


def test_a_legacy_stranded_record_is_released_once_and_its_paths_committed(repo):
    write(repo, "notes/x.md", "x\n")
    write(repo, "notes/y.md", "y\n")
    git(repo, "add", "notes/x.md", "notes/y.md")
    git(repo, "rm", "-q", "--cached", "a.md")
    blobs = {line.split("\t")[1]: line.split()[1]
             for line in git(repo, "ls-files", "-s", "notes").stdout.splitlines()}
    write(repo, "notes/y.md", "y edited since\n")

    def seed(specs):
        specs["demo/snap"] = {"stranded": blobs}
        specs["demo/other"] = {"stranded": {"a.md": None}}

    committer._change_state(repo / ".git", seed)
    result = moxi_repo.commit(spec(repo))
    assert result.status == "committed" and result.left == (), result
    assert result.files == ("notes/x.md", "notes/y.md")
    assert git(repo, "show", "HEAD:notes/y.md").stdout == "y edited since\n"
    assert "a.md" in in_head(repo)
    assert staged(repo) == [] and git(repo, "status", "--porcelain").stdout == ""
    specs = committer.read_state(repo / ".git")["specs"]
    assert not any("stranded" in e for e in specs.values())
    write(repo, "notes/z.md")
    assert moxi_repo.commit(spec(repo)).status == "committed"
    assert "stranded" not in entry(repo)


# -- repo shapes, on every system ----------------------------------------------------------

def test_an_unborn_branch_lands_once_with_no_parent(repo):
    git(repo.parent, "init", "-q", "unborn")
    fresh = repo.parent / "unborn"
    write(fresh, "notes/a.md")
    result = moxi_repo.commit(spec(fresh))
    assert result.status == "committed" and result.files == ("notes/a.md",), result
    assert git(fresh, "rev-list", "--parents", "-1", "HEAD").stdout.split() == [result.sha]
    assert staged(fresh) == [] and git(fresh, "status", "--porcelain").stdout == ""
    reflog = git(fresh, "reflog", "-1", "--format=%gs", "refs/heads/main").stdout.strip()
    assert reflog == "commit (initial): demo/snap: 1 path"


def test_a_split_index_is_read_and_written_whole(repo):
    git(repo, "config", "core.splitIndex", "true")
    git(repo, "update-index", "--split-index")
    write(repo, "notes/a.md")
    result = moxi_repo.commit(spec(repo))
    assert result.status == "committed", result
    assert staged(repo) == [] and git(repo, "status", "--porcelain").stdout == ""


def test_a_linked_worktree_commits_on_its_own_branch(repo):
    linked = repo.parent / "linked"
    git(repo, "worktree", "add", "-q", "-b", "side", str(linked))
    main_head = head(repo)
    write(linked, "notes/a.md")
    result = moxi_repo.commit(spec(linked))
    assert result.status == "committed", result
    assert git(repo, "rev-parse", "side").stdout.strip() == result.sha
    assert head(repo) == main_head and last_files(linked) == ["notes/a.md"]
    assert staged(linked) == [] and git(linked, "status", "--porcelain").stdout == ""
    assert not list((repo / ".git" / "moxi-repo").glob("index.*"))


def test_a_debt_is_paid_to_the_worktree_it_is_owed_to(repo, monkeypatch, short_wait):
    linked = repo.parent / "linked"
    git(repo, "worktree", "add", "-q", "-b", "side", str(linked))
    write(repo, "notes/a.md")
    restore = lock_at_catch_up(monkeypatch, repo)
    landed = moxi_repo.commit(spec(repo))
    restore()
    assert landed.status == "committed" and owed(repo)["commit"] == landed.sha, landed
    # A pass in the linked worktree meets the debt while the main worktree's lock is held.
    write(linked, "notes/b.md")
    busy = moxi_repo.commit(spec(linked))
    assert busy.status == "index-busy", busy
    top = Path(git(repo, "rev-parse", "--show-toplevel").stdout.strip())
    assert busy.detail.startswith(f"git's index lock of {top} is held; "), busy.detail
    assert owed(repo)["commit"] == landed.sha
    index_lock(repo).unlink()
    # Freed: the linked pass pays the main worktree's index, then commits its own path.
    other = moxi_repo.commit(spec(linked))
    assert other.status == "committed" and other.files == ("notes/b.md",), other
    assert owed(repo) is None
    assert staged(repo) == [] and git(repo, "status", "--porcelain").stdout == ""
    assert staged(linked) == [] and git(linked, "status", "--porcelain").stdout == ""
    write(repo, "notes/a.md", "edited\n")
    again = moxi_repo.commit(spec(repo))
    assert again.status == "committed" and again.left == (), again


def test_a_debt_owed_to_a_removed_worktree_is_cleared(repo, monkeypatch, short_wait):
    linked = repo.parent / "linked"
    git(repo, "worktree", "add", "-q", "-b", "side", str(linked))
    write(linked, "notes/b.md")
    git_dir = git(linked, "rev-parse", "--path-format=absolute", "--git-dir").stdout.strip()
    restore = lock_at_catch_up(monkeypatch, linked, lock=Path(git_dir) / "index.lock")
    landed = moxi_repo.commit(spec(linked))
    restore()
    assert landed.status == "committed" and owed(repo)["commit"] == landed.sha, landed
    git(repo, "worktree", "remove", "--force", str(linked))
    write(repo, "notes/a.md")
    result = moxi_repo.commit(spec(repo))
    assert result.status == "committed" and result.files == ("notes/a.md",), result
    assert owed(repo) is None and staged(repo) == []


def test_a_debt_owed_to_a_moved_worktree_is_paid_where_it_now_is(
        repo, monkeypatch, short_wait):
    linked = repo.parent / "linked"
    git(repo, "worktree", "add", "-q", "-b", "side", str(linked))
    write(linked, "notes/b.md")
    git_dir = Path(git(linked, "rev-parse", "--path-format=absolute",
                       "--git-dir").stdout.strip())
    restore = lock_at_catch_up(monkeypatch, linked, lock=git_dir / "index.lock")
    landed = moxi_repo.commit(spec(linked))
    restore()
    assert landed.status == "committed" and owed(repo)["commit"] == landed.sha, landed
    (git_dir / "index.lock").unlink()
    moved = repo.parent / "moved"
    git(repo, "worktree", "move", str(linked), str(moved))
    # A pass in the main worktree finds the moved worktree by its git dir and pays it.
    write(repo, "notes/a.md")
    result = moxi_repo.commit(spec(repo))
    assert result.status == "committed" and result.files == ("notes/a.md",), result
    assert owed(repo) is None
    assert staged(moved) == [] and git(moved, "status", "--porcelain").stdout == ""
    write(moved, "notes/b.md", "edited\n")
    again = moxi_repo.commit(spec(moved))
    assert again.status == "committed" and again.left == (), again


def test_a_debt_owed_to_a_moved_repo_is_paid_by_its_pass_there(
        repo, monkeypatch, short_wait):
    write(repo, "notes/a.md")
    restore = lock_at_catch_up(monkeypatch, repo)
    landed = moxi_repo.commit(spec(repo))
    restore()
    assert landed.status == "committed" and owed(repo)["commit"] == landed.sha, landed
    index_lock(repo).unlink()
    moved = repo.parent / "moved"
    repo.rename(moved)
    write(moved, "notes/b.md")
    result = moxi_repo.commit(spec(moved))
    assert result.status == "committed" and result.files == ("notes/b.md",), result
    assert owed(moved) is None
    assert staged(moved) == [] and git(moved, "status", "--porcelain").stdout == ""
