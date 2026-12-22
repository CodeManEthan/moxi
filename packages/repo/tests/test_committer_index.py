"""The committer's own index: one base, the commit landed by a compare-and-swap of the
branch, no maintenance under the own index, and the git hooks it runs itself, which may
take a path back out without it ever reaching the shared index."""

from __future__ import annotations

from pathlib import Path

import pytest

import moxi_repo
from moxi_repo import _records, api, committer, proof_record
from tests.conftest import NEEDS_CONFIG_GIT, POSIX_ONLY, git, head
from tests.test_committer import in_head, last_files, spec, staged, write

pytestmark = POSIX_ONLY


def hook(repo: Path, event: str, body: str) -> Path:
    path = repo / ".git" / "hooks" / event
    path.write_text("#!/bin/sh\n" + body, encoding="utf-8")
    path.chmod(0o755)
    return path


def index_bytes(repo: Path) -> bytes:
    return (repo / ".git" / "index").read_bytes()


def entry(repo: Path) -> dict:
    return committer.read_state(repo / ".git")["specs"]["demo/snap"]


# -- one base ------------------------------------------------------------------------------

def _theirs(repo: Path, how: str) -> None:
    """Another author's commit, made mid-pass."""
    if how == "only":
        write(repo, "other.md", "theirs\n")
        git(repo, "add", "other.md")
        git(repo, "commit", "-q", "-m", "theirs", "--only", "other.md")
    elif how == "rm-cached":
        git(repo, "rm", "-q", "--cached", "README.md")
        git(repo, "commit", "-q", "-m", "theirs")
    else:
        git(repo, "commit", "-q", "--amend", "-m", "amended")


@pytest.mark.parametrize("when", ["prepare", "dirty"])
@pytest.mark.parametrize("how", ["only", "rm-cached", "amend"])
def test_another_commit_mid_pass_is_kept_and_the_pass_starts_again(demo, monkeypatch, how,
                                                                    when):
    repo = demo.repo()
    write(repo, "notes/a.md")
    done = []

    def once():
        if not done:
            done.append(True)
            _theirs(repo, how)

    prepare = None
    if when == "prepare":
        def prepare(ctx):
            once()
            return moxi_repo.Prepared()
    else:
        real = committer._dirty

        def dirty(p, paths):
            out = real(p, paths)
            once()
            return out

        monkeypatch.setattr(committer, "_dirty", dirty)
    result = moxi_repo.commit(spec(repo, prepare=prepare))
    assert result.status == "committed", result
    assert result.sha == head(repo) and last_files(repo) == ["notes/a.md"]
    theirs = git(repo, "rev-parse", "HEAD^").stdout.strip()
    assert git(repo, "log", "-1", "--format=%an %s", theirs).stdout.strip() != "snap-bot"
    if how == "only":
        assert "other.md" in in_head(repo)
    elif how == "rm-cached":
        assert "README.md" not in in_head(repo)
    else:
        assert git(repo, "log", "-1", "--format=%s", theirs).stdout.strip() == "amended"
    assert not any("dropped by a git hook" in why for _, why in result.left)
    assert staged(repo) == []


def test_a_branch_that_moves_on_both_tries_ends_index_busy_and_owes_nothing(demo):
    repo = demo.repo()
    write(repo, "notes/a.md")
    seen = []

    def prepare(ctx):
        write(repo, f"other-{len(seen)}.md")
        git(repo, "add", f"other-{len(seen)}.md")
        git(repo, "commit", "-q", "-m", "theirs")
        seen.append(index_bytes(repo))
        return moxi_repo.Prepared()

    result = moxi_repo.commit(spec(repo, prepare=prepare))
    assert result.status == "index-busy" and len(seen) == 2
    assert result.detail == "another git committed during the pass"
    assert index_bytes(repo) == seen[-1]
    assert "notes/a.md" not in in_head(repo)
    # Not git's index lock: the stale run doesn't count it.
    assert "index_busy_passes" not in entry(repo)
    assert "owed" not in committer.read_state(repo / ".git")


def test_prepare_reads_our_staging_and_not_what_others_staged(demo):
    repo = demo.repo()
    write(repo, "notes/theirs.md")
    git(repo, "add", "notes/theirs.md")
    write(repo, "notes/ours.md")
    seen = {}

    def prepare(ctx):
        seen["cached"] = ctx.git("diff", "--cached", "--name-only").stdout.split()
        seen["index"] = ctx.index
        return moxi_repo.Prepared()

    result = moxi_repo.commit(spec(repo, prepare=prepare))
    assert result.status == "committed", result
    assert seen["cached"] == ["notes/ours.md"]
    assert seen["index"] is not None and not Path(seen["index"]).exists()
    assert staged(repo) == ["notes/theirs.md"]


def test_a_drop_while_head_moved_keeps_their_change_and_the_next_pass_commits_it(demo):
    repo = demo.repo()
    write(repo, "notes/a.md")
    write(repo, "notes/b.md", "base\n")
    assert moxi_repo.commit(spec(repo)).status == "committed"
    write(repo, "notes/a.md", "ours\n")
    calls = []

    def prepare(ctx):
        if not calls:
            write(repo, "notes/b.md", "theirs\n")
            git(repo, "commit", "-q", "-m", "theirs", "--only", "notes/b.md")
            write(repo, "notes/b.md", "ours\n")
        calls.append(True)
        return moxi_repo.Prepared(drop=[("notes/b.md", "not yet")])

    result = moxi_repo.commit(spec(repo, prepare=prepare))
    assert result.status == "committed" and result.files == ("notes/a.md",)
    assert dict(result.left) == {"notes/b.md": "dropped: not yet"}
    assert git(repo, "show", "HEAD:notes/b.md").stdout == "theirs\n"
    assert staged(repo) == []
    again = moxi_repo.commit(spec(repo))
    assert again.status == "committed" and again.files == ("notes/b.md",)
    assert git(repo, "show", "HEAD:notes/b.md").stdout == "ours\n"


# -- no maintenance under the own index ----------------------------------------------------

def _packs(repo: Path) -> int:
    return len(list((repo / ".git" / "objects" / "pack").glob("*.pack")))


def test_no_gc_runs_on_the_own_index_and_the_upkeep_after_keeps_what_others_staged(demo):
    repo = demo.repo()
    # Two packs of one size, which git's upkeep packs into one.
    git(repo, "repack", "-q", "-a", "-d")
    write(repo, "base.md")
    git(repo, "add", "base.md")
    git(repo, "commit", "-q", "-m", "base")
    git(repo, "repack", "-q")
    assert _packs(repo) == 2
    git(repo, "config", "gc.autoPackLimit", "1")
    git(repo, "config", "gc.pruneExpire", "now")
    write(repo, "notes/staged.md", "in no commit\n")
    git(repo, "add", "notes/staged.md")
    blob = git(repo, "rev-parse", ":notes/staged.md").stdout.strip()
    ran = demo.tmp / "gc-ran"
    hook(repo, "pre-commit", f"git gc --auto && echo ran > '{ran}'\n")
    write(repo, "notes/a.md")
    result = moxi_repo.commit(spec(repo))
    assert result.status == "committed", result
    assert ran.exists()
    assert git(repo, "cat-file", "-e", blob, check=False).returncode == 0
    assert staged(repo) == ["notes/staged.md"]
    assert _packs(repo) == 1
    assert git(repo, "cat-file", "-e", blob, check=False).returncode == 0


# -- the git hooks -------------------------------------------------------------------------

def test_a_hook_that_resets_a_path_drops_it_from_the_commit_only(demo):
    repo = demo.repo()
    write(repo, "notes/a.md")
    write(repo, "notes/b.md")
    gate = hook(repo, "pre-commit", "git reset -q -- notes/b.md\n")
    result = moxi_repo.commit(spec(repo))
    assert result.status == "committed" and result.files == ("notes/a.md",)
    assert result.left == (("notes/b.md", "dropped by a git hook"),)
    assert "notes/b.md (dropped by a git hook)" in result.line()
    assert staged(repo) == []
    [record] = [r for r in _records.open_of(repo / ".git") if r["kind"] == "commit"]
    assert "notes/b.md (dropped by a git hook)" in record["text"]
    assert entry(repo)["left"]["notes/b.md"]["why"] == "dropped by a git hook"
    gate.unlink()
    again = moxi_repo.commit(spec(repo))
    assert again.status == "committed" and again.files == ("notes/b.md",)
    assert staged(repo) == []


def test_a_hook_shaped_like_the_old_filter_strands_nothing(demo):
    repo = demo.repo()
    write(repo, "notes/old.md", "old\n")
    write(repo, "notes/keep.md", "keep\n")
    assert moxi_repo.commit(spec(repo)).status == "committed"
    (repo / "notes/old.md").unlink()
    write(repo, "notes/keep.md", "kept\n")
    write(repo, "notes/secret.md", "a secret\n")
    gate = hook(repo, "pre-commit",
                "git reset -q -- notes/secret.md\n"
                "git diff --cached --name-only -z --diff-filter=D | "
                "xargs -0 -r git reset -q --\n")
    result = moxi_repo.commit(spec(repo))
    assert result.status == "committed" and result.files == ("notes/keep.md",)
    assert dict(result.left) == {"notes/old.md": "dropped by a git hook",
                                 "notes/secret.md": "dropped by a git hook"}
    assert staged(repo) == []
    gate.unlink()
    again = moxi_repo.commit(spec(repo))
    assert again.status == "committed"
    assert again.files == ("notes/old.md", "notes/secret.md")
    assert staged(repo) == []


def test_a_hook_that_leaves_nothing_refuses(demo):
    repo = demo.repo()
    write(repo, "notes/a.md")
    hook(repo, "pre-commit", "git reset -q -- notes/a.md\n")
    result = moxi_repo.commit(spec(repo))
    assert result.status == "refused" and result.detail == "a git hook left nothing to commit"
    assert staged(repo) == [] and "notes/a.md" not in in_head(repo)


@NEEDS_CONFIG_GIT
def test_the_pieces_run_on_a_committer_commit(demo):
    repo = demo.repo()
    api.add(repo, ["demo/gate", "demo/msg", "demo/watch"])
    seen = demo.tmp / "post-commit.txt"
    hook(repo, "post-commit", f"git rev-parse HEAD > '{seen}'\n"
                              f"git diff --cached --name-only >> '{seen}'\n")
    write(repo, "notes/a.md")
    result = moxi_repo.commit(spec(repo, message="a summary"))
    assert result.status == "committed", result
    runs = {r["id"]: r for r in demo.runs()}
    assert set(runs) >= {"demo/gate", "demo/msg", "demo/watch"}
    assert runs["demo/msg"]["message"] == "a summary\n"
    assert all(r["committer"] == "demo/snap" for r in runs.values())
    assert seen.read_text().split() == [result.sha]


def test_commit_proof_records_the_tree_the_pass_lands(demo):
    repo = demo.repo()
    api.add(repo, ["repo/commit-proof"])
    # Someone else's staging keeps the shared index's tree away from the pass's.
    write(repo, "other.md", "theirs\n")
    git(repo, "add", "other.md")
    shared = git(repo, "write-tree").stdout.strip()
    write(repo, "notes/a.md")
    result = moxi_repo.commit(spec(repo))
    assert result.status == "committed", result
    landed = git(repo, "rev-parse", f"{result.sha}^{{tree}}").stdout.strip()
    assert landed != shared
    proved = api.proof(repo, result.sha).commits
    assert [(c.commit, c.how) for c in proved] == [(result.sha, "committer")]
    assert proof_record.read(repo).proved[result.sha]["tree"] == landed
    assert staged(repo) == ["other.md"]


def test_someone_elses_staging_survives_every_kind_of_pass(demo, monkeypatch):
    repo = demo.repo()
    write(repo, "notes/theirs.md")
    git(repo, "add", "notes/theirs.md")
    blob = git(repo, "rev-parse", ":notes/theirs.md").stdout.strip()
    write(repo, "notes/a.md")
    debug = git(repo, "ls-files", "-s", "--debug").stdout
    gate = hook(repo, "pre-commit", "echo no >&2; exit 1\n")
    refused = moxi_repo.commit(spec(repo))
    assert refused.status == "refused" and refused.detail == "no"
    assert git(repo, "ls-files", "-s", "--debug").stdout == debug
    assert "owed" not in committer.read_state(repo / ".git")
    gate.unlink()
    monkeypatch.setattr(committer, "_message", lambda s, ours: (_ for _ in ()).throw(
        OSError("no message")))
    error = moxi_repo.commit(spec(repo))
    assert error.status == "error"
    assert git(repo, "ls-files", "-s", "--debug").stdout == debug
    monkeypatch.undo()
    committed = moxi_repo.commit(spec(repo))
    assert committed.status == "committed" and committed.files == ("notes/a.md",)
    assert git(repo, "rev-parse", ":notes/theirs.md").stdout.strip() == blob
    assert staged(repo) == ["notes/theirs.md"]


PAIRED = "the same text, long enough to pair as a rename\n" * 3


def test_after_a_commit_git_sees_no_changed_file(demo):
    repo = demo.repo()
    write(repo, "notes/a.md")
    result = moxi_repo.commit(spec(repo))
    assert result.status == "committed", result
    assert git(repo, "diff-files", "--name-only").stdout == ""
    assert git(repo, "diff", "--name-only").stdout == ""


def test_a_pass_commits_through_a_conflicted_shared_index(demo):
    repo = demo.repo()
    write(repo, "c.txt", "base\n")
    git(repo, "add", "c.txt")
    git(repo, "commit", "-q", "-m", "base")
    git(repo, "checkout", "-q", "-b", "side")
    write(repo, "c.txt", "side\n")
    git(repo, "commit", "-q", "-am", "side")
    git(repo, "checkout", "-q", "main")
    write(repo, "c.txt", "main\n")
    git(repo, "commit", "-q", "-am", "main")
    merge = git(repo, "merge", "side", check=False)
    assert merge.returncode != 0
    assert git(repo, "diff", "--name-only", "--diff-filter=U").stdout.splitlines() == ["c.txt"]

    write(repo, "notes/a.md", "one\n")
    first = moxi_repo.commit(spec(repo))
    assert first.status == "committed", first
    assert first.detail == "", first
    assert first.files == ("notes/a.md",)
    assert "owed" not in committer.read_state(repo / ".git")
    assert "notes/a.md" not in staged(repo)
    assert "notes/a.md" not in git(repo, "diff-files", "--name-only").stdout.splitlines()
    assert git(repo, "diff", "--name-only", "--diff-filter=U").stdout.splitlines() == ["c.txt"]

    write(repo, "notes/b.md", "two\n")
    second = moxi_repo.commit(spec(repo))
    assert second.status == "committed", second
    assert second.detail == "", second
    assert second.files == ("notes/b.md",)
    assert "owed" not in committer.read_state(repo / ".git")
    assert "notes/b.md" not in staged(repo)
    assert "notes/b.md" not in git(repo, "diff-files", "--name-only").stdout.splitlines()
    assert {"notes/a.md", "notes/b.md"} <= set(in_head(repo))
    assert git(repo, "diff", "--name-only", "--diff-filter=U").stdout.splitlines() == ["c.txt"]


def test_renames_and_deletions_commit_and_leave_the_index_in_step(demo):
    repo = demo.repo()
    write(repo, "notes/old.md", PAIRED)
    write(repo, "notes/gone.md")
    assert moxi_repo.commit(spec(repo)).status == "committed"
    (repo / "notes/old.md").rename(repo / "notes/new.md")
    (repo / "notes/gone.md").unlink()
    result = moxi_repo.commit(spec(repo))
    assert result.status == "committed"
    assert result.files == ("notes/gone.md", "notes/new.md", "notes/old.md")
    assert staged(repo) == []
    assert git(repo, "status", "--porcelain").stdout == ""


# -- odd repos (unborn, split index and linked worktree: test_committer_debt.py) ------

def test_a_detached_head_moves_and_no_branch_does(demo):
    repo = demo.repo()
    git(repo, "checkout", "-q", "--detach")
    write(repo, "notes/a.md")
    result = moxi_repo.commit(spec(repo))
    assert result.status == "committed" and head(repo) == result.sha
    assert git(repo, "rev-parse", "main").stdout.strip() != result.sha


# -- the message ---------------------------------------------------------------------------

MESSAGE = "summary  \n\n\n# a comment\nbody line   \n\n"


@pytest.mark.parametrize("cleanup", [None, "strip", "verbatim", "whitespace"])
def test_the_message_is_what_git_commit_gives_for_the_same_input(demo, cleanup):
    repo = demo.repo()
    if cleanup:
        git(repo, "config", "commit.cleanup", cleanup)
    write(repo, "notes/a.md")
    result = moxi_repo.commit(spec(repo, message=MESSAGE, trailers=lambda c, s: [
        ("Sig", "one"), ("Other-Key", "two")]))
    assert result.status == "committed", result
    ours = git(repo, "cat-file", "commit", "HEAD").stdout.split("\n\n", 1)[1]
    # The committer's message ends in one newline, as `_message` gives it.
    given = demo.tmp / "msg.txt"
    given.write_text(MESSAGE.rstrip("\n") + "\n", encoding="utf-8")
    git(repo, "commit", "-q", "--allow-empty", "-F", str(given), "--trailer", "Sig=one",
        "--trailer", "Other-Key=two")
    theirs = git(repo, "cat-file", "commit", "HEAD").stdout.split("\n\n", 1)[1]
    assert ours == theirs


def test_a_hook_that_empties_the_message_refuses(demo):
    repo = demo.repo()
    hook(repo, "commit-msg", ': > "$1"\n')
    write(repo, "notes/a.md")
    result = moxi_repo.commit(spec(repo))
    assert result.status == "refused"
    assert result.detail == "the commit message is empty after the git hooks"
    assert "notes/a.md" not in in_head(repo) and staged(repo) == []
