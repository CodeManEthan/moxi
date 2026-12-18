"""`tree_at`: a notes folder exported as it stood at a moment, from the last commit before
it for a folder in a git work tree, else from the files last changed before it."""

from __future__ import annotations

import os
import stat
import subprocess
import sys
from pathlib import Path

import moxi_repo.api
import pytest

from moxi_notes import api
from moxi_notes.errors import NotesError, Refused

from notes_kit import git, git_env

#: The moment the tests export at, and times around it.
AT = 1_800_000_000.0
BEFORE = int(AT) - 3600
AFTER = int(AT) + 60

posix = pytest.mark.skipif(sys.platform == "win32",
                           reason="Windows keeps no read-only bit on a folder")


@pytest.fixture(autouse=True)
def _git(tmp_path, monkeypatch):
    git_env(tmp_path, monkeypatch)


def commit_at(root: Path, when: int, message: str) -> str:
    """Commit everything in `root` with `when` as its author and committer time."""
    git("add", "-A", cwd=root)
    env = dict(os.environ, GIT_AUTHOR_DATE=f"@{when} +0000",
               GIT_COMMITTER_DATE=f"@{when} +0000")
    subprocess.run(["git", "commit", "-q", "--no-verify", "-m", message], cwd=root,
                   env=env, capture_output=True, timeout=30, check=True)
    return git("rev-parse", "HEAD", cwd=root).strip()


def write(root: Path, files: dict[str, str]) -> None:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def tree(dest: Path) -> dict[str, str]:
    """Every file under `dest`, by its `/` path, with its text."""
    return {p.relative_to(dest).as_posix(): p.read_text(encoding="utf-8")
            for p in sorted(dest.rglob("*")) if p.is_file()}


def notes_repo(tmp_path: Path) -> tuple[Path, str]:
    """A notes repo with a commit before the moment and one after it; returns the repo and
    the commit before."""
    root = tmp_path / "notes"
    root.mkdir()
    git("init", "-q", str(root))
    write(root, {"plan.md": "before\n", "work/api/design.md": "design one\n"})
    before = commit_at(root, BEFORE, "before")
    write(root, {"plan.md": "after\n", "late.md": "written after\n"})
    commit_at(root, AFTER, "after")
    return root, before


def test_a_git_dir_is_exported_from_the_last_commit_before_the_moment(tmp_path):
    root, before = notes_repo(tmp_path)
    write(root, {"draft.md": "never committed\n"})
    dest = tmp_path / "snap" / "notes" / "root"

    made = api.tree_at(AT, root, dest)

    assert isinstance(made, api.TreeAt)
    assert made.commit == before
    assert made.committed_at == BEFORE
    assert made.lag_s == AT - BEFORE
    assert made.files == 2
    assert made.left_out == ()
    assert tree(dest) == {"plan.md": "before\n", "work/api/design.md": "design one\n"}
    assert not (dest / ".git").exists()


def test_a_commit_made_at_the_moment_itself_is_not_before_it(tmp_path):
    root, before = notes_repo(tmp_path)
    write(root, {"plan.md": "at the moment\n"})
    commit_at(root, int(AT), "at")

    made = api.tree_at(AT, root, tmp_path / "out")

    assert made.commit == before
    assert tree(tmp_path / "out")["plan.md"] == "before\n"


def test_a_dir_inside_the_work_tree_exports_only_its_own_files(tmp_path):
    root, before = notes_repo(tmp_path)

    made = api.tree_at(AT, root / "work" / "api", tmp_path / "out")

    assert made.commit == before
    assert tree(tmp_path / "out") == {"design.md": "design one\n"}


def test_a_dir_the_commit_does_not_hold_exports_empty(tmp_path):
    root, before = notes_repo(tmp_path)
    write(root, {"newer/x.md": "made after\n"})
    commit_at(root, AFTER, "newer")

    made = api.tree_at(AT, root / "newer", tmp_path / "out")

    assert (made.commit, made.files) == (before, 0)
    assert (tmp_path / "out").is_dir()
    assert tree(tmp_path / "out") == {}


def test_no_commit_before_the_moment_is_refused_and_nothing_is_written(tmp_path):
    root = tmp_path / "notes"
    root.mkdir()
    git("init", "-q", str(root))
    write(root, {"plan.md": "late\n"})
    commit_at(root, AFTER, "late")

    with pytest.raises(Refused, match="no commit"):
        api.tree_at(AT, root, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_exclusions_leave_out_files_by_glob_and_by_path(tmp_path):
    root = tmp_path / "notes"
    root.mkdir()
    git("init", "-q", str(root))
    write(root, {"keep.md": "kept\n", "hand-tests/set-1/prompts.md": "a test prompt\n",
                 "work/marked.md": "holds a marker\n", "work/other.md": "other\n"})
    commit_at(root, BEFORE, "all")

    made = api.tree_at(AT, root, tmp_path / "out",
                       exclude=["hand-tests/**", "work/marked.md"])

    assert tree(tmp_path / "out") == {"keep.md": "kept\n", "work/other.md": "other\n"}
    assert sorted(made.left_out) == [("hand-tests/set-1/prompts.md", "excluded"),
                                     ("work/marked.md", "excluded")]
    assert made.files == 2


def test_a_committed_symbolic_link_is_left_out(tmp_path):
    root = tmp_path / "notes"
    root.mkdir()
    git("init", "-q", str(root))
    write(root, {"keep.md": "kept\n"})
    git("add", "-A", cwd=root)
    blob = subprocess.run(["git", "hash-object", "-w", "--stdin"], cwd=root,
                          input=b"../../outside", capture_output=True, timeout=30,
                          check=True).stdout.decode().strip()
    git("update-index", "--add", "--cacheinfo", f"120000,{blob},link", cwd=root)
    env = dict(os.environ, GIT_AUTHOR_DATE=f"@{BEFORE} +0000",
               GIT_COMMITTER_DATE=f"@{BEFORE} +0000")
    subprocess.run(["git", "commit", "-q", "--no-verify", "-m", "link"], cwd=root, env=env,
                   capture_output=True, timeout=30, check=True)

    made = api.tree_at(AT, root, tmp_path / "out")

    assert tree(tmp_path / "out") == {"keep.md": "kept\n"}
    assert not os.path.lexists(tmp_path / "out" / "link")
    assert made.left_out == (("link", "symlink"),)


def test_the_work_tree_and_its_history_are_left_as_they_were(tmp_path):
    root, _ = notes_repo(tmp_path)
    write(root, {"draft.md": "never committed\n"})
    head = git("rev-parse", "HEAD", cwd=root)
    status = git("status", "--porcelain", cwd=root)

    api.tree_at(AT, root, tmp_path / "out")

    assert git("rev-parse", "HEAD", cwd=root) == head
    assert git("status", "--porcelain", cwd=root) == status
    assert (root / "plan.md").read_text(encoding="utf-8") == "after\n"


def plain_source_dir(tmp_path: Path) -> Path:
    """A notes folder in no git work tree: two files last changed before the moment, one
    after it."""
    source_dir = tmp_path / "plain"
    write(source_dir, {"old.md": "old\n", "deep/older.md": "older\n",
                       "new.md": "changed after\n", "hand-tests/p.md": "a test prompt\n"})
    for rel in ("old.md", "deep/older.md", "hand-tests/p.md"):
        os.utime(source_dir / rel, (BEFORE, BEFORE))
    os.utime(source_dir / "new.md", (AFTER, AFTER))
    return source_dir


def test_a_dir_in_no_git_work_tree_copies_the_files_changed_before_the_moment(tmp_path):
    source_dir = plain_source_dir(tmp_path)

    made = api.tree_at(AT, source_dir, tmp_path / "out", exclude=["hand-tests/**"])

    assert (made.commit, made.committed_at, made.lag_s) == (None, None, None)
    assert tree(tmp_path / "out") == {"old.md": "old\n", "deep/older.md": "older\n"}
    assert sorted(made.left_out) == [("hand-tests/p.md", "excluded"),
                                     ("new.md", "changed")]
    assert made.files == 2


def test_a_file_changed_at_the_moment_itself_is_left_out(tmp_path):
    source_dir = plain_source_dir(tmp_path)
    os.utime(source_dir / "old.md", (AT, AT))

    made = api.tree_at(AT, source_dir, tmp_path / "out")

    assert ("old.md", "changed") in made.left_out
    assert "old.md" not in tree(tmp_path / "out")


def test_the_export_is_read_only(tmp_path):
    root, _ = notes_repo(tmp_path)
    dest = tmp_path / "out"

    api.tree_at(AT, root, dest)

    for path in dest.rglob("*"):
        if path.is_file():
            assert not path.stat().st_mode & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH), path


@posix
def test_the_export_s_dirs_are_read_only(tmp_path):
    root, _ = notes_repo(tmp_path)
    dest = tmp_path / "out"

    api.tree_at(AT, root, dest)

    for path in [dest, *dest.rglob("*")]:
        if path.is_dir():
            assert not path.stat().st_mode & stat.S_IWUSR, path


def test_a_destination_that_holds_files_is_refused(tmp_path):
    root, _ = notes_repo(tmp_path)
    dest = tmp_path / "out"
    write(dest, {"there.md": "already\n"})

    with pytest.raises(Refused, match="not empty"):
        api.tree_at(AT, root, dest)
    assert tree(dest) == {"there.md": "already\n"}


def test_relative_paths_and_a_missing_source_dir_are_refused(tmp_path):
    with pytest.raises(ValueError):
        api.tree_at(AT, Path("notes"), tmp_path / "out")
    with pytest.raises(ValueError):
        api.tree_at(AT, tmp_path, Path("out"))
    with pytest.raises(Refused, match="no folder"):
        api.tree_at(AT, tmp_path / "missing", tmp_path / "out")


def test_a_work_tree_git_can_t_run_in_is_refused_not_copied(tmp_path, monkeypatch):
    root, _ = notes_repo(tmp_path)

    def missing(*args, **kw):
        raise FileNotFoundError("git")

    monkeypatch.setattr(moxi_repo.api, "git", missing)
    with pytest.raises(NotesError, match="git can't be run"):
        api.tree_at(AT, root, tmp_path / "out")
    assert not (tmp_path / "out").exists()

    made = api.tree_at(AT, plain_source_dir(tmp_path), tmp_path / "plain-out")
    assert made.commit is None
    assert tree(tmp_path / "plain-out")["old.md"] == "old\n"
