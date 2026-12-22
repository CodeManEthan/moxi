"""`tree_at`: a notes folder exported as it stood at a moment, from the last commit before
it for a folder in a git work tree, else from the files last changed before it."""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import moxi.files
import moxi_repo.api
import pytest

from moxi_notes import api
from moxi_notes.errors import NotesError, Refused

from notes_kit import git, git_env

#: The moment the tests export at, and times around it. It lies after any test's clock,
#: so a file a test makes now has every time the system keeps before it.
AT = 4_000_000_000.0
BEFORE = int(AT) - 3600
AFTER = int(AT) + 60
#: A wait longer than the steps of any system's file clock, so two changes get two times.
GAP_S = 0.3

posix = pytest.mark.skipif(sys.platform == "win32",
                           reason="Windows keeps no read-only bit on a folder")
linux = pytest.mark.skipif(sys.platform != "linux", reason="only Linux has file leases")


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
    """Write each text as it is given, with no line ending changed on any system."""
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode())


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
    assert sorted(made.left_out) == [("draft.md", "untracked"),
                                     ("late.md", "committed-later")]
    assert made.in_commit is True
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

    assert (made.commit, made.files, made.in_commit) == (before, 0, False)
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


# -- what the copy holds and lists ------------------------------------------------------

@pytest.mark.parametrize(("where", "rules"), [
    ("info", "* export-ignore\n"),
    ("global", "*.md export-ignore\n"),
    ("tree", "plan.md export-ignore\n"),
    ("info", "* text eol=crlf\n"),
])
def test_attributes_files_change_nothing_in_the_copy(tmp_path, where, rules):
    root = tmp_path / "notes"
    root.mkdir()
    git("init", "-q", str(root))
    write(root, {"plan.md": "line one\nline two\n", "work/a.md": "a\n"})
    if where == "tree":
        write(root, {".gitattributes": rules})
    commit_at(root, BEFORE, "notes")
    if where == "info":
        write(root, {".git/info/attributes": rules})
    elif where == "global":
        write(tmp_path, {"attributes": rules})
        with open(os.environ["GIT_CONFIG_GLOBAL"], "a", encoding="utf-8") as fh:
            fh.write(f"[core]\n\tattributesFile = {(tmp_path / 'attributes').as_posix()}\n")
    dest = tmp_path / "out"

    made = api.tree_at(AT, root, dest)

    held = {"plan.md": "line one\nline two\n", "work/a.md": "a\n"}
    if where == "tree":
        held[".gitattributes"] = rules
    assert {p.relative_to(dest).as_posix(): p.read_bytes()
            for p in dest.rglob("*") if p.is_file()} == {
        rel: text.encode() for rel, text in held.items()}
    assert (made.files, made.left_out) == (len(held), ())


def test_untracked_and_ignored_files_are_listed_and_an_ignored_dir_says_so(tmp_path):
    root = tmp_path / "notes"
    root.mkdir()
    git("init", "-q", str(root))
    write(root, {"plan.md": "plan\n", ".gitignore": "private/\n*.tmp\n"})
    before = commit_at(root, BEFORE, "notes")
    write(root, {"loose.md": "never added\n", "scratch.tmp": "ignored\n",
                 "private/a.md": "kept out\n", "private/deep/b.md": "kept out too\n"})

    made = api.tree_at(AT, root, tmp_path / "out")

    assert sorted(made.left_out) == [("loose.md", "untracked"),
                                     ("private/a.md", "ignored"),
                                     ("private/deep/b.md", "ignored"),
                                     ("scratch.tmp", "ignored")]
    assert tree(tmp_path / "out") == {".gitignore": "private/\n*.tmp\n", "plan.md": "plan\n"}

    alone = api.tree_at(AT, root / "private", tmp_path / "private-out")

    assert sorted(alone.left_out) == [("a.md", "ignored"), ("deep/b.md", "ignored")]
    assert (alone.commit, alone.files, alone.in_commit) == (before, 0, False)


def test_a_file_staged_and_never_committed_is_listed_as_uncommitted(tmp_path):
    root = tmp_path / "notes"
    root.mkdir()
    git("init", "-q", str(root))
    write(root, {"plan.md": "plan\n", "work/a.md": "a\n"})
    commit_at(root, BEFORE, "notes")
    write(root, {"staged.md": "added, never committed\n", "work/new.md": "added too\n",
                 "plan.md": "changed and staged\n"})
    git("add", "staged.md", "work/new.md", "plan.md", cwd=root)

    made = api.tree_at(AT, root, tmp_path / "out")

    assert sorted(made.left_out) == [("staged.md", "uncommitted"),
                                     ("work/new.md", "uncommitted")]
    assert tree(tmp_path / "out") == {"plan.md": "plan\n", "work/a.md": "a\n"}

    alone = api.tree_at(AT, root / "work", tmp_path / "work-out")

    assert alone.left_out == (("new.md", "uncommitted"),)


def test_a_file_committed_after_the_commit_taken_is_listed_as_committed_later(tmp_path):
    root = tmp_path / "notes"
    root.mkdir()
    git("init", "-q", str(root))
    write(root, {"plan.md": "plan\n"})
    before = commit_at(root, BEFORE, "notes")
    write(root, {"later.md": "committed after\n", "work/later.md": "a new folder\n",
                 "dropped.md": "committed, then taken out of the index\n"})
    commit_at(root, AFTER, "after")
    git("rm", "-q", "--cached", "dropped.md", cwd=root)

    made = api.tree_at(AT, root, tmp_path / "out")

    assert made.commit == before
    assert sorted(made.left_out) == [("dropped.md", "committed-later"),
                                     ("later.md", "committed-later"),
                                     ("work/later.md", "committed-later")]
    assert tree(tmp_path / "out") == {"plan.md": "plan\n"}

    alone = api.tree_at(AT, root / "work", tmp_path / "work-out")

    assert (alone.files, alone.in_commit) == (0, False)
    assert alone.left_out == (("later.md", "committed-later"),)


# -- the commit taken -------------------------------------------------------------------

@pytest.mark.parametrize("dated", ["committer", "author"])
def test_a_back_dated_commit_on_top_of_a_late_one_is_passed_over(tmp_path, dated):
    root = tmp_path / "notes"
    root.mkdir()
    git("init", "-q", str(root))
    write(root, {"plan.md": "v1\n"})
    first = commit_at(root, BEFORE, "v1")
    write(root, {"plan.md": "v2, after the moment\n"})
    late = {"committer": "COMMITTER", "author": "AUTHOR"}[dated]
    env = dict(os.environ, GIT_AUTHOR_DATE=f"@{BEFORE + 10} +0000",
               GIT_COMMITTER_DATE=f"@{BEFORE + 10} +0000")
    env[f"GIT_{late}_DATE"] = f"@{AFTER} +0000"
    git("add", "-A", cwd=root)
    subprocess.run(["git", "commit", "-q", "--no-verify", "-m", "v2"], cwd=root, env=env,
                   capture_output=True, timeout=30, check=True)
    write(root, {"plan.md": "v3, written after the moment, dated before it\n"})
    commit_at(root, int(AT) - 3500, "v3")

    made = api.tree_at(AT, root, tmp_path / "out")

    assert tree(tmp_path / "out") == {"plan.md": "v1\n"}
    assert (made.commit, made.committed_at) == (first, BEFORE)


def test_a_merge_of_a_late_branch_is_passed_over_though_dated_before(tmp_path):
    root = tmp_path / "notes"
    root.mkdir()
    git("init", "-q", str(root))
    write(root, {"plan.md": "v1\n"})
    first = commit_at(root, BEFORE, "v1")
    git("checkout", "-q", "-b", "side", cwd=root)
    write(root, {"side.md": "written after the moment\n"})
    commit_at(root, AFTER, "side")
    git("checkout", "-q", "main", cwd=root)
    env = dict(os.environ, GIT_AUTHOR_DATE=f"@{BEFORE + 10} +0000",
               GIT_COMMITTER_DATE=f"@{BEFORE + 10} +0000")
    subprocess.run(["git", "merge", "-q", "--no-ff", "--no-verify", "-m", "merge", "side"],
                   cwd=root, env=env, capture_output=True, timeout=30, check=True)

    made = api.tree_at(AT, root, tmp_path / "out")

    assert tree(tmp_path / "out") == {"plan.md": "v1\n"}
    assert made.commit == first


# -- a work tree git fails in -----------------------------------------------------------

def test_a_dir_under_a_git_entry_git_fails_on_is_refused_not_copied(tmp_path):
    source_dir = plain_source_dir(tmp_path)
    write(source_dir, {".git": "gitdir: ../nowhere\n"})

    with pytest.raises(NotesError, match="git fails"):
        api.tree_at(AT, source_dir / "deep", tmp_path / "out")
    assert not (tmp_path / "out").exists()


# -- a folder in no work tree -----------------------------------------------------------

@pytest.mark.parametrize("how", ["moved", "copied"])
def test_a_file_brought_in_after_the_moment_with_an_older_mtime_is_left_out(tmp_path, how):
    at = time.time() - 60
    source_dir = tmp_path / "plain"
    source_dir.mkdir()
    write(tmp_path / "elsewhere", {"old.md": "older text\n"})
    os.utime(tmp_path / "elsewhere" / "old.md", (at - 3600, at - 3600))
    bring = {"moved": os.rename, "copied": shutil.copy2}[how]
    bring(tmp_path / "elsewhere" / "old.md", source_dir / "old.md")
    assert (source_dir / "old.md").stat().st_mtime < at

    made = api.tree_at(at, source_dir, tmp_path / "out")

    assert made.left_out == (("old.md", "changed"),)
    assert (made.files, tree(tmp_path / "out")) == (0, {})


def test_symbolic_links_in_a_dir_in_no_work_tree_are_left_out(tmp_path):
    source_dir = plain_source_dir(tmp_path)
    try:
        os.symlink(source_dir / "old.md", source_dir / "file-link.md")
        os.symlink(source_dir / "deep", source_dir / "dir-link", target_is_directory=True)
    except OSError:
        pytest.skip("this Windows account can't make symbolic links")

    made = api.tree_at(AT, source_dir, tmp_path / "out")

    assert ("file-link.md", "symlink") in made.left_out
    assert ("dir-link", "symlink") in made.left_out
    assert not os.path.lexists(tmp_path / "out" / "file-link.md")
    assert not os.path.lexists(tmp_path / "out" / "dir-link")


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no named pipe in a folder")
def test_a_pipe_in_a_dir_in_no_work_tree_is_left_out_as_special(tmp_path):
    source_dir = plain_source_dir(tmp_path)
    os.mkfifo(source_dir / "pipe")

    made = api.tree_at(AT, source_dir, tmp_path / "out")

    assert ("pipe", "special") in made.left_out
    assert not os.path.lexists(tmp_path / "out" / "pipe")


def test_a_file_changed_while_it_is_read_is_taken_back(tmp_path, monkeypatch):
    source_dir = plain_source_dir(tmp_path)
    real = os.read
    changed = []

    def read_then_change(fd, size):
        data = real(fd, size)
        if not changed and os.path.samestat(os.fstat(fd), os.stat(source_dir / "old.md")):
            changed.append(data)
            with open(source_dir / "old.md", "ab") as fh:
                fh.write(b"more\n")
        return data

    monkeypatch.setattr(os, "read", read_then_change)

    made = api.tree_at(AT, source_dir, tmp_path / "out")

    assert changed == [b"old\n"]
    assert ("old.md", "changed") in made.left_out
    assert tree(tmp_path / "out") == {"deep/older.md": "older\n", "hand-tests/p.md":
                                      "a test prompt\n"}
    assert made.files == 2


def test_a_file_changed_some_time_after_it_was_made_is_copied(tmp_path):
    source_dir = tmp_path / "plain"
    write(source_dir, {"old.md": "first\n"})
    time.sleep(GAP_S)
    write(source_dir, {"old.md": "second\n"})

    made = api.tree_at(AT, source_dir, tmp_path / "out")

    assert made.left_out == ()
    assert tree(tmp_path / "out") == {"old.md": "second\n"}


def after_lstat(monkeypatch, path: Path, then) -> None:
    """Have the first look at `path` itself, not at its open file, give `then(found)`."""
    real = Path.lstat
    looked = []

    def lstat(self):
        found = real(self)
        if self != path or looked:
            return found
        looked.append(self)
        return then(found)

    monkeypatch.setattr(Path, "lstat", lstat)


def test_a_path_s_ctime_unlike_its_open_file_s_is_no_change(tmp_path, monkeypatch):
    source_dir = tmp_path / "plain"
    write(source_dir, {"old.md": "old\n"})

    def with_creation_time_as_ctime(found):
        fields = {name: getattr(found, name) for name in dir(found) if name.startswith("st_")}
        return SimpleNamespace(**fields | {"st_ctime": found.st_ctime - 60,
                                           "st_ctime_ns": found.st_ctime_ns - 60 * 10**9})

    after_lstat(monkeypatch, source_dir / "old.md", with_creation_time_as_ctime)

    made = api.tree_at(AT, source_dir, tmp_path / "out")

    assert made.left_out == ()
    assert tree(tmp_path / "out") == {"old.md": "old\n"}


@pytest.mark.parametrize(("put", "why"), [
    ("link", "symlink"), ("pipe", "special"), ("file", "changed")])
def test_what_is_put_at_a_path_after_the_first_look_is_left_out(
        tmp_path, monkeypatch, put, why):
    source_dir = tmp_path / "plain"
    write(source_dir, {"old.md": "old\n"})
    write(tmp_path / "elsewhere", {"other.md": "odd\n"})
    other, new = tmp_path / "elsewhere" / "other.md", tmp_path / "elsewhere" / "new"
    if put == "link":
        try:
            os.symlink(other, new)
        except OSError:
            pytest.skip("this Windows account can't make symbolic links")
    elif put == "pipe":
        if sys.platform == "win32":
            pytest.skip("Windows has no named pipe in a folder")
        os.mkfifo(new)
    else:
        os.rename(other, new)

    def replaced(found):
        os.replace(new, source_dir / "old.md")
        return found

    after_lstat(monkeypatch, source_dir / "old.md", replaced)

    made = api.tree_at(AT, source_dir, tmp_path / "out")

    assert made.left_out == (("old.md", why),)
    assert (made.files, tree(tmp_path / "out")) == (0, {})


@pytest.mark.parametrize("how", ["mtime set back", "moved in", "renamed"])
def test_a_file_changed_after_the_moment_with_older_times_is_left_out(tmp_path, how):
    source_dir = tmp_path / "plain"
    write(source_dir, {"old.md": "old\n", "same.md": "same\n"})
    write(tmp_path / "elsewhere", {"in.md": "older text\n"})
    time.sleep(GAP_S)
    at = time.time()
    time.sleep(GAP_S)
    if how == "mtime set back":
        write(source_dir, {"old.md": "new\n"})
        os.utime(source_dir / "old.md", (at - 3600, at - 3600))
        rel = "old.md"
    elif how == "moved in":
        os.rename(tmp_path / "elsewhere" / "in.md", source_dir / "in.md")
        rel = "in.md"
    else:
        os.rename(source_dir / "old.md", source_dir / "new-name.md")
        rel = "new-name.md"
    assert (source_dir / rel).stat().st_mtime < at

    made = api.tree_at(at, source_dir, tmp_path / "out")

    assert made.left_out == ((rel, "changed"),)
    assert "same.md" in tree(tmp_path / "out")


def link_dir(how: str, target_dir: Path, link: Path) -> None:
    """Put a link to `target_dir` at `link`, or skip where this system can't make one."""
    if how == "junction":
        if sys.platform != "win32":
            pytest.skip("only Windows has junctions")
        import _winapi

        _winapi.CreateJunction(str(target_dir), str(link))
        return
    try:
        os.symlink(target_dir, link, target_is_directory=True)
    except OSError:
        pytest.skip("this Windows account can't make symbolic links")


@pytest.mark.parametrize("when", ["its parent is listed", "it is listed itself",
                                  "its first file is read"])
@pytest.mark.parametrize("put", ["link", "junction", "another folder"])
def test_a_dir_swapped_after_it_is_listed_lets_in_no_file(tmp_path, monkeypatch, put, when):
    source_dir = tmp_path / "plain"
    write(source_dir, {"deep/a.md": "a\n", "deep/b.md": "b\n", "deep/in/c.md": "c\n",
                       "top.md": "top\n"})
    outside = {"a.md": "outside\n", "b.md": "outside\n", "in/c.md": "outside\n"}
    write(tmp_path / "elsewhere", outside)
    deep, new = source_dir / "deep", tmp_path / "new"
    if put == "another folder":
        write(new, outside)
    else:
        link_dir(put, tmp_path / "elsewhere", new)
    swapped = []

    def swap():
        if not swapped:
            swapped.append(True)
            os.rename(deep, tmp_path / "kept")
            os.rename(new, deep)

    if when == "its first file is read":
        real = moxi.files.read_checked

        def read_then_swap(path, **kw):
            got = real(path, **kw)
            if Path(path).parent == deep:
                swap()
            return got

        monkeypatch.setattr(moxi.files, "read_checked", read_then_swap)
    else:
        # `top.md` is looked at once `deep` is listed in its parent, `a.md` once `deep`'s
        # own files are.
        first = source_dir / "top.md" if when == "its parent is listed" else deep / "a.md"
        real_lstat = Path.lstat

        def swap_then_lstat(self):
            if self == first:
                swap()
            return real_lstat(self)

        monkeypatch.setattr(Path, "lstat", swap_then_lstat)

    made = api.tree_at(AT, source_dir, tmp_path / "out")

    assert swapped
    assert tree(tmp_path / "out") == {"top.md": "top\n"}
    left = dict(made.left_out)
    if when == "its parent is listed":
        assert left == {"deep": "symlink" if put == "link" else "changed"}
    else:
        assert left == {"deep/a.md": "changed", "deep/b.md": "changed",
                        "deep/in": "changed"}


def test_a_dir_swapped_for_a_link_whose_target_lacks_the_file_is_no_error(
        tmp_path, monkeypatch):
    source_dir = tmp_path / "plain"
    write(source_dir, {"deep/a.md": "a\n", "top.md": "top\n"})
    (tmp_path / "elsewhere").mkdir()
    link_dir("link", tmp_path / "elsewhere", tmp_path / "new")
    real_lstat = Path.lstat

    def swap_then_lstat(self):
        if self == source_dir / "deep" / "a.md" and (tmp_path / "new").is_symlink():
            os.rename(source_dir / "deep", tmp_path / "kept")
            os.rename(tmp_path / "new", source_dir / "deep")
        return real_lstat(self)

    monkeypatch.setattr(Path, "lstat", swap_then_lstat)

    made = api.tree_at(AT, source_dir, tmp_path / "out")

    assert made.left_out == (("deep/a.md", "changed"),)
    assert tree(tmp_path / "out") == {"top.md": "top\n"}


def test_a_source_dir_swapped_while_it_is_copied_is_an_error(tmp_path, monkeypatch):
    source_dir = tmp_path / "plain"
    write(source_dir, {"a.md": "a\n"})
    write(tmp_path / "other", {"a.md": "outside\n"})
    real_walk = os.walk

    def swap_then_walk(top, **kw):
        if Path(top) == source_dir:
            os.rename(source_dir, tmp_path / "kept")
            os.rename(tmp_path / "other", source_dir)
        return real_walk(top, **kw)

    monkeypatch.setattr(os, "walk", swap_then_walk)

    with pytest.raises(NotesError, match="replaced while it was copied"):
        api.tree_at(AT, source_dir, tmp_path / "out")
    assert tree(tmp_path / "out") == {}


def test_a_nested_tree_is_copied_whole_through_a_linked_source_dir_too(tmp_path):
    files = {"top.md": "top\n", "a/one.md": "1\n", "a/b/two.md": "2\n",
             "a/b/c/three.md": "3\n", "d/four.md": "4\n"}
    write(tmp_path / "plain", files)

    made = api.tree_at(AT, tmp_path / "plain", tmp_path / "out")

    assert (made.files, made.left_out, tree(tmp_path / "out")) == (5, (), files)

    link_dir("link", tmp_path / "plain", tmp_path / "linked")
    linked = api.tree_at(AT, tmp_path / "linked", tmp_path / "linked-out")

    assert (linked.files, linked.left_out, tree(tmp_path / "linked-out")) == (5, (), files)


#: A program that takes a write lease on the file it is given, and says on its output when
#: it holds it and when it is asked to let go, which it does only when told "lets go".
LEASE_HOLDER = """
import fcntl, os, signal, sys
fd = os.open(sys.argv[1], os.O_RDWR)
def asked(*_):
    os.write(1, b"asked\\n")
    if sys.argv[2] == "lets go":
        fcntl.fcntl(fd, fcntl.F_SETLEASE, fcntl.F_UNLCK)
signal.signal(signal.SIGIO, asked)
fcntl.fcntl(fd, fcntl.F_SETLEASE, fcntl.F_WRLCK)
os.write(1, b"held\\n")
while True:
    signal.pause()
"""


@contextmanager
def leased(path: Path, how: str):
    """Another program holds a write lease on `path` for the length of the block."""
    holder = subprocess.Popen([sys.executable, "-c", LEASE_HOLDER, str(path), how],
                              stdout=subprocess.PIPE)
    try:
        assert holder.stdout.readline() == b"held\n"
        yield holder
    finally:
        holder.kill()
        holder.communicate(timeout=30)


@linux
def test_a_file_under_another_program_s_lease_is_copied_once_it_lets_go(tmp_path):
    source_dir = tmp_path / "plain"
    write(source_dir, {"held.md": "held\n", "old.md": "old\n"})

    with leased(source_dir / "held.md", "lets go") as holder:
        made = api.tree_at(AT, source_dir, tmp_path / "out")
        assert holder.stdout.readline() == b"asked\n"

    assert made.left_out == ()
    assert tree(tmp_path / "out") == {"held.md": "held\n", "old.md": "old\n"}


@linux
def test_a_lease_that_is_never_let_go_fails_the_copy_by_the_file_s_name(
        tmp_path, monkeypatch):
    source_dir = tmp_path / "plain"
    write(source_dir, {"held.md": "held\n"})
    monkeypatch.setattr("moxi_notes.tree.LEASE_WAIT_S", 0.3)

    with leased(source_dir / "held.md", "keeps it"):
        with pytest.raises(NotesError, match=r"held\.md is held by another program"):
            api.tree_at(AT, source_dir, tmp_path / "out")


# -- odd trees --------------------------------------------------------------------------

def commit_tree(root: Path, entries: list[tuple[str, str, str, str]]) -> str:
    """Make `HEAD` a commit before the moment whose tree holds `entries`, each
    `(mode, kind, object, name)` as `git mktree` reads them, with no check on the names."""
    listing = "".join(f"{mode} {kind} {oid}\t{name}\n" for mode, kind, oid, name in entries)
    made = subprocess.run(["git", "mktree"], cwd=root, input=listing.encode(),
                          capture_output=True, timeout=30, check=True)
    env = dict(os.environ, GIT_AUTHOR_DATE=f"@{BEFORE} +0000",
               GIT_COMMITTER_DATE=f"@{BEFORE} +0000")
    sha = subprocess.run(["git", "commit-tree", "-m", "odd", made.stdout.decode().strip()],
                         cwd=root, env=env, capture_output=True, timeout=30,
                         check=True).stdout.decode().strip()
    git("update-ref", "HEAD", sha, cwd=root)
    return sha


def blob(root: Path, text: bytes) -> str:
    return subprocess.run(["git", "hash-object", "-w", "--stdin"], cwd=root, input=text,
                          capture_output=True, timeout=30, check=True).stdout.decode().strip()


def test_a_name_already_written_and_a_name_windows_refuses_are_unwritable(tmp_path):
    root = tmp_path / "notes"
    root.mkdir()
    git("init", "-q", str(root))
    text = blob(root, b"same\n")
    commit_tree(root, [("100644", "blob", text, "dup.md"), ("100644", "blob", text, "dup.md"),
                       ("100644", "blob", text, "nul.md")])

    made = api.tree_at(AT, root, tmp_path / "out")

    refused = [("nul.md", "unwritable-name")] if sys.platform == "win32" else []
    assert sorted(made.left_out) == sorted([("dup.md", "unwritable-name"), *refused])
    assert made.files == 2 - len(refused)
    assert tree(tmp_path / "out")["dup.md"] == "same\n"


def test_a_submodule_in_the_commit_is_left_out_as_special(tmp_path):
    root = tmp_path / "notes"
    root.mkdir()
    git("init", "-q", str(root))
    text = blob(root, b"kept\n")
    other = commit_tree(root, [("100644", "blob", text, "keep.md")])
    commit_tree(root, [("100644", "blob", text, "keep.md"),
                       ("160000", "commit", other, "module")])

    made = api.tree_at(AT, root, tmp_path / "out")

    assert made.left_out == (("module", "special"),)
    assert tree(tmp_path / "out") == {"keep.md": "kept\n"}
