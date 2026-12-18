"""A notes folder exported as it stood at a moment, for a frozen copy of the notes.

`tree_at(at, source_dir, dest, *, exclude=())` writes into `dest` the files of
`source_dir` as they stood just before `at` (epoch seconds), and returns a `TreeAt`:

- **A folder in a git work tree** is exported from the last commit strictly before `at`
  on its work tree's `HEAD`, walked by first parent and committer time, by `git archive`
  of that commit's tree at the folder's place in it. So the export holds no `.git` and
  nothing committed later, and the work tree, its index and its history are only read.
  What was written in the folder after that commit and before `at` is missing; `lag_s`
  says how long that gap is. A folder the commit doesn't hold exports empty. A work tree
  with no commit before `at` is refused.
- **A folder in no git work tree** is copied file by file: a file last changed before
  `at` is copied, and one changed at or after it is left out as `changed`, since its
  text at `at` is unknown. A `.git` entry is never copied.

Either way, a path one of the `exclude` globs matches is left out as `excluded` (globs
under the folder, `/` between names, as the exports table's `exclude`: `**` any run of
folders, `*` and `?` within one name, a folder's glob covering what it holds), a symbolic
link as `symlink`, anything that is not a plain file as `special`, and a name this system
can't hold as `unwritable-name`. Then every file is made read-only, and every folder too
but on Windows, which keeps no read-only bit on a folder.

git runs through the repo module's git API, `moxi_repo.api.git`. Nothing is written
outside `dest`, but for the archive, a temporary file beside `dest` that is removed
before the call returns.
"""

from __future__ import annotations

import math
import os
import stat
from dataclasses import dataclass
from pathlib import Path

from .errors import NotesError, Refused

#: How long one git call may take, in seconds: an archive of a large notes folder is
#: written to a file, a few seconds a gigabyte.
GIT_TIMEOUT_S = 600.0
#: Why a file is left out, one of these.
REASONS = ("changed", "excluded", "special", "symlink", "unwritable-name")


@dataclass(frozen=True)
class TreeAt:
    """What `tree_at` wrote. `commit` is the commit the export came from, None for a
    folder in no git work tree; `committed_at` its committer time and `lag_s` how long
    before the moment it was made (both None with no commit). `files` counts the files
    written, and `left_out` holds each file left out as `(path, why)`, its path relative
    to the source folder with `/` between names, `why` one of `REASONS`."""

    commit: str | None
    committed_at: float | None
    lag_s: float | None
    files: int
    left_out: tuple[tuple[str, str], ...]


def tree_at(at: float, source_dir, dest, *, exclude=()) -> TreeAt:
    """Write `source_dir` as it stood just before `at` into `dest` (see the module's
    text). Both paths are absolute, or `ValueError`. `dest` is made, parents included,
    and must be absent or an empty folder outside `source_dir`. Raises `Refused` for a
    missing source folder, a `dest` inside it or holding anything, or a git work tree
    with no commit before `at`, and `NotesError` when git fails; what was written by
    then stays in `dest`, for the caller to remove."""
    source_dir, dest = Path(source_dir), Path(dest)
    for path in (source_dir, dest):
        if not path.is_absolute():
            raise ValueError(f"{path} is not an absolute path")
    if not source_dir.is_dir():
        raise Refused(f"there is no folder at {source_dir}")
    if dest.resolve().is_relative_to(source_dir.resolve()):
        raise Refused(f"{dest} is inside {source_dir}", "export into a folder outside it")
    if dest.exists() and (not dest.is_dir() or any(dest.iterdir())):
        raise Refused(f"{dest} is not empty", "give a new folder to export into")
    from .export import glob_regex

    globs = [glob_regex(g) for g in exclude]
    work = _work_tree(source_dir)
    if work is None:
        dest.mkdir(parents=True, exist_ok=True)
        written = _Written(dest, globs)
        _copy_before(at, source_dir, written)
        found = TreeAt(None, None, None, written.files, tuple(written.left_out))
    else:
        run, prefix = work
        commit, committed_at = _commit_before(run, at, source_dir)
        dest.mkdir(parents=True, exist_ok=True)
        written = _Written(dest, globs)
        _archive(run, f"{commit}:{prefix}", written)
        found = TreeAt(commit, committed_at, at - committed_at, written.files,
                       tuple(written.left_out))
    _make_read_only(dest)
    return found


# -- git --------------------------------------------------------------------------------

def _work_tree(source_dir: Path):
    """`(run, prefix)` for a folder in a git work tree, `run` calling git at the work
    tree's top and `prefix` the folder's place in its tree (empty at the top, else ending
    in `/`); None for a folder in none. git runs at the top because `git archive` run in
    a subfolder archives only that subfolder of the tree it is given. A folder git can't
    be run in is refused when a `.git` lies at it or above it, so a work tree is never
    copied as a plain folder."""
    from moxi_repo.api import git

    try:
        done = git(source_dir, "rev-parse", "--is-inside-work-tree", "--show-toplevel",
                   "--show-prefix", timeout_s=GIT_TIMEOUT_S)
    except OSError as exc:
        if any((place / ".git").exists() for place in (source_dir, *source_dir.parents)):
            raise NotesError(f"git can't be run for {source_dir}: {exc}",
                             "install git, or put it on PATH") from None
        return None
    lines = done.stdout.splitlines()
    if done.returncode != 0 or len(lines) < 2 or lines[0].strip() != "true":
        return None
    top_dir, prefix = lines[1], (lines[2] if len(lines) > 2 else "")

    def run(*args: str):
        return git(top_dir, *args, timeout_s=GIT_TIMEOUT_S)

    return run, prefix


def _commit_before(run, at: float, source_dir: Path) -> tuple[str, float]:
    """The last commit on `HEAD` by first parent whose committer time is strictly before
    `at`, with that time."""
    from moxi import times

    # git compares whole seconds and keeps a commit at the bound itself.
    until = math.ceil(at) - 1
    bound = f"--until=@{until} +0000"  # noqa: MX7 -- git's own raw date, never shown
    done = run("log", "-1", "--first-parent", bound, "--format=%H %ct", "HEAD", "--")
    sha, _, when = done.stdout.strip().partition(" ")
    if done.returncode != 0 or not sha:
        raise Refused(f"no commit in the work tree of {source_dir} is before "
                      f"{times.moment(at, show_seconds=True)}",
                      "give a later moment, or export a folder that was committed by then")
    committed_at = float(when)
    if committed_at >= at:
        raise NotesError(f"git gave {sha[:12]} as the last commit before "
                         f"{times.moment(at, show_seconds=True)}, and it is not before it")
    return sha, committed_at


def _archive(run, treeish: str, written: _Written) -> None:
    """Write the files of `treeish` through `git archive` into `written`. A tree-ish
    whose path the commit doesn't hold writes nothing."""
    import tarfile
    import tempfile

    if run("cat-file", "-t", treeish).stdout.strip() != "tree":
        return
    held, tar_path = tempfile.mkstemp(prefix=f".{written.dest.name}.", suffix=".tar",
                                      dir=written.dest.parent)
    os.close(held)
    try:
        done = run("archive", "--format=tar", "-o", tar_path, treeish)
        if done.returncode != 0:
            raise NotesError(f"git archive of {treeish} failed: "
                             f"{done.stderr.strip() or done.returncode}")
        with tarfile.open(tar_path, "r:") as tar_fh:
            for member in tar_fh:
                _take_member(tar_fh, member, written)
    finally:
        os.unlink(tar_path)


def _take_member(tar_fh, member, written: _Written) -> None:
    """Write one archive member into `written`, or leave it out."""
    import tarfile

    if member.isdir() or member.type in (tarfile.XGLTYPE, tarfile.XHDTYPE):
        return
    rel = member.name.removeprefix("./")
    if written.excluded(rel):
        return
    if member.issym() or member.islnk():
        written.leave(rel, "symlink")
        return
    if not member.isfile():
        written.leave(rel, "special")
        return
    source = tar_fh.extractfile(member)
    if source is None:
        written.leave(rel, "special")
        return
    with source:
        written.file(rel, source, executable=bool(member.mode & 0o111))


# -- a folder in no work tree -----------------------------------------------------------

def _copy_before(at: float, source_dir: Path, written: _Written) -> None:
    """Copy each file of `source_dir` last changed before `at` into `written`."""
    for top, dirs, names in os.walk(source_dir):
        top_dir = Path(top)
        kept = []
        for name in sorted(dirs):
            path = top_dir / name
            if name == ".git":
                continue
            if path.is_symlink():
                rel = path.relative_to(source_dir).as_posix()
                if not written.excluded(rel):
                    written.leave(rel, "symlink")
                continue
            kept.append(name)
        dirs[:] = kept
        for name in sorted(names):
            if name == ".git":
                continue
            path = top_dir / name
            rel = path.relative_to(source_dir).as_posix()
            if not written.excluded(rel):
                _copy_one(at, path, rel, written)


def _copy_one(at: float, path: Path, rel: str, written: _Written) -> None:
    """Copy one file when it was last changed before `at`, checked again once it is
    copied, so a file written while it was read is left out as `changed`."""
    found = path.lstat()
    if stat.S_ISLNK(found.st_mode):
        written.leave(rel, "symlink")
        return
    if not stat.S_ISREG(found.st_mode):
        written.leave(rel, "special")
        return
    if found.st_mtime >= at:
        written.leave(rel, "changed")
        return
    with open(path, "rb") as fh:
        if not written.file(rel, fh, executable=bool(found.st_mode & 0o111)):
            return
        after = os.fstat(fh.fileno())
    if (after.st_mtime_ns, after.st_size) != (found.st_mtime_ns, found.st_size):
        written.take_back(rel)
        written.leave(rel, "changed")


# -- writing ----------------------------------------------------------------------------

class _Written:
    """The files written into `dest` and those left out."""

    def __init__(self, dest: Path, globs) -> None:
        self.dest, self.globs = dest, globs
        self.files = 0
        self.left_out: list[tuple[str, str]] = []

    def leave(self, rel: str, why: str) -> None:
        self.left_out.append((rel, why))

    def excluded(self, rel: str) -> bool:
        """True, and `rel` left out, when an exclusion glob matches it."""
        if any(g.fullmatch(rel) for g in self.globs):
            self.leave(rel, "excluded")
            return True
        return False

    def file(self, rel: str, source, *, executable: bool) -> bool:
        """Write `source`'s bytes at `rel`, read-only, through `moxi.files`; False, and
        `rel` left out, when this system can't hold its name: one Windows refuses, or one
        that lands on a name already written (two names that differ only by case, on a
        file system that ignores case)."""
        from moxi import files

        from .export import windows_refuses

        parts = rel.split("/")
        if (not rel or rel.startswith("/") or any(p in ("", ".", "..") for p in parts)
                or (os.name == "nt" and windows_refuses(rel))):
            self.leave(rel, "unwritable-name")
            return False
        target = self.dest.joinpath(*parts)
        try:
            if os.path.lexists(target):
                raise FileExistsError(target)
            files.atomic_write(target, source.read(), mode=0o555 if executable else 0o444)
        except (FileExistsError, NotADirectoryError):
            self.leave(rel, "unwritable-name")
            return False
        self.files += 1
        return True

    def take_back(self, rel: str) -> None:
        self.dest.joinpath(*rel.split("/")).unlink()
        self.files -= 1


def _make_read_only(dest: Path) -> None:
    """Take the write bits off every file under `dest`, and off every folder, `dest`
    included, but on Windows."""
    lock_dirs = os.name != "nt"
    for top, dirs, names in os.walk(dest, topdown=False):
        for name in names:
            path = os.path.join(top, name)
            os.chmod(path, stat.S_IMODE(os.lstat(path).st_mode) & ~0o222)
        if lock_dirs:
            for name in dirs:
                path = os.path.join(top, name)
                os.chmod(path, stat.S_IMODE(os.lstat(path).st_mode) & ~0o222)
    if lock_dirs:
        os.chmod(dest, stat.S_IMODE(os.lstat(dest).st_mode) & ~0o222)


__all__ = ["REASONS", "TreeAt", "tree_at"]
