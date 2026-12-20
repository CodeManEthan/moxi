"""A notes folder exported as it stood at a moment, for a frozen copy of the notes.

`tree_at(at, source_dir, dest, *, exclude=())` writes into `dest` the files of
`source_dir` as they stood just before `at` (epoch seconds), and returns a `TreeAt`.

The rule it keeps: nothing changed at or after the moment reaches the copy, but by the
routes named below for a folder in no git work tree, and every file the folder holds that
the copy lacks is listed in `left_out` with why.

- **A folder in a git work tree** is exported from one commit of its work tree's `HEAD`:
  the newest on `HEAD`'s first-parent chain beneath which no commit, itself included,
  has a committer or author time at or after `at`. So a commit dated before the moment
  on top of one dated after it is passed over. The files of that commit's tree at the
  folder's place are written from git's own objects, byte for byte, whatever any
  attributes file says, so the export holds no `.git` and nothing committed later, and
  the work tree, its index and its history are only read. What was written in the
  folder after that commit and before `at` is missing; `lag_s` says how long that gap
  is. A folder that commit doesn't hold exports empty, and `in_commit` is False. A file
  git holds at the folder's place that the commit lacks is left out as
  `committed-later` when `HEAD` holds it, so it was committed after that commit, and as
  `uncommitted` when only the index holds it, so it was staged and never committed. A
  file in the folder that git doesn't track is left out as `untracked`, or `ignored`
  when a git ignore rule covers it. A work tree with no such commit is refused, and so
  is a folder in a work tree where git can't be run or fails: a work tree is never
  copied as a plain folder.
- **A folder in no git work tree** is copied file by file: a file is copied when every
  time this system keeps for it is before `at`, and left out as `changed` otherwise,
  since its text at `at` is unknown. Those times are its last change of text (mtime),
  its ctime and its creation time where the system keeps one (macOS and Windows do),
  read from the open file before its text is read. They are read again after, and a file
  that changed in between is left out as `changed`. The open file's ctime is its last
  change of any kind, on Windows too, where a path's own can be the creation time. A copy
  into the folder sets it, and a move sets it too on the common file systems, NTFS
  included. So a file whose times all predate the moment is copied though it was put in
  the folder after it, by two routes: a whole folder moved in, on any system, which
  changes the moved folder's times but not its files', and a file moved in on a file
  system where a move sets no time. Such a file's bytes date from before the moment; only
  its place in the folder is later. By a third route the bytes themselves can be later
  than the moment: on a file system that keeps no time of last change of any kind (FAT,
  exFAT) the ctime can follow the mtime, so a file rewritten after the moment can be
  copied with its new text when its mtime is set back, and on FAT32, whose times go in
  steps of 2 s, when it was rewritten less than 2 s after the moment. A link, a pipe or
  another file put at a file's path while the folder is copied is left out too, and so
  are the files of a folder found to be a link or another folder than the one listed,
  each file by its own path or the folder by its. A file another program holds a lease
  on (Linux) is waited for, and `NotesError` names it when the lease outlasts the wait.
  A `.git` entry is never copied.

Either way, a path one of the `exclude` globs matches is left out as `excluded` (globs
under the folder, `/` between names, as the exports table's `exclude`: `**` any run of
folders, `*` and `?` within one name, a folder's glob covering what it holds), a symbolic
link as `symlink`, anything that is not a plain file (a submodule, a pipe) as `special`,
and a name this system can't hold as `unwritable-name`. Then every file is made
read-only, and every folder too but on Windows, which keeps no read-only bit on a
folder.

git runs through the repo module's git API, `moxi_repo.api.git`. Nothing is written
outside `dest`.
"""

from __future__ import annotations

import os
import stat
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from .errors import NotesError, Refused

#: How long one git call may take, in seconds: a batch of file text read from a large
#: notes repo takes a few seconds a gigabyte.
GIT_TIMEOUT_S = 600.0
#: How much file text one git call reads into memory, in MiB; a larger file is read alone.
BATCH_MIB = 64
#: How long a file another program holds a lease on is waited for, in seconds: a little
#: more than the 45 s after which Linux, as it ships, takes the lease away.
LEASE_WAIT_S = 50.0
#: How often such a file is tried again, in seconds.
LEASE_POLL_S = 0.1
#: Why a file is left out, one of these.
REASONS = (
    "changed",
    "committed-later",
    "excluded",
    "ignored",
    "special",
    "symlink",
    "uncommitted",
    "untracked",
    "unwritable-name",
)


@dataclass(frozen=True)
class TreeAt:
    """What `tree_at` wrote. `commit` is the commit the export came from, None for a
    folder in no git work tree; `committed_at` its committer time and `lag_s` how long
    before the moment it was made (both None with no commit). `files` counts the files
    written, and `left_out` holds each file left out as `(path, why)`, its path relative
    to the source folder with `/` between names, `why` one of `REASONS`. `in_commit` is
    False when the commit holds nothing at the folder's place, so nothing in the folder
    was committed by the moment and the export is empty; None with no commit."""

    commit: str | None
    committed_at: float | None
    lag_s: float | None
    files: int
    left_out: tuple[tuple[str, str], ...]
    in_commit: bool | None = None


def tree_at(at: float, source_dir, dest, *, exclude=()) -> TreeAt:
    """Write `source_dir` as it stood just before `at` into `dest` (see the module's
    text). Both paths are absolute, or `ValueError`. `dest` is made, parents included,
    and must be absent or an empty folder outside `source_dir`. Raises `Refused` for a
    missing source folder, a `dest` inside it or holding anything, or a git work tree
    with no commit to export, and `NotesError` when git can't be run or fails for a
    folder in a work tree, when another program keeps its lease on a file, or when
    `source_dir` is replaced before its files are listed (replaced later, the files not
    yet copied are left out as `changed`); what was written by then stays in `dest`, for
    the caller to remove."""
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
        commit, committed_at, head = _commit_before(run, at, source_dir)
        dest.mkdir(parents=True, exist_ok=True)
        written = _Written(dest, globs)
        held = _write_tree(run, f"{commit}:{prefix}", written)
        _leave_uncommitted(run, prefix, head, held or set(), written)
        found = TreeAt(commit, committed_at, at - committed_at, written.files,
                       tuple(written.left_out), in_commit=held is not None)
    _make_read_only(dest)
    return found


# -- git --------------------------------------------------------------------------------

def _work_tree(source_dir: Path):
    """`(run, prefix)` for a folder in a git work tree, `run` calling git at the work
    tree's top and `prefix` the folder's place in its tree (empty at the top, else ending
    in `/`); None for a folder in none. A folder git can't be run in, or where git
    fails, is refused when a `.git` lies at it or above it, so a work tree is never
    copied as a plain folder."""
    from moxi_repo.api import git

    try:
        done = git(source_dir, "rev-parse", "--is-inside-work-tree", "--show-toplevel",
                   "--show-prefix", timeout_s=GIT_TIMEOUT_S)
    except OSError as exc:
        if _under_git(source_dir):
            raise NotesError(f"git can't be run for {source_dir}: {exc}",
                             "install git, or put it on PATH") from None
        return None
    lines = done.stdout.splitlines()
    if lines[:1] == ["false"]:
        return None
    if done.returncode != 0 or len(lines) < 2 or lines[0].strip() != "true":
        if _under_git(source_dir):
            raise NotesError(f"git fails for {source_dir}, which lies in a git work tree: "
                             f"{done.stderr.strip() or done.returncode}",
                             "fix the work tree so git can read it")
        return None
    top_dir, prefix = lines[1], (lines[2] if len(lines) > 2 else "")

    def run(*args: str, **kw):
        return git(top_dir, *args, timeout_s=GIT_TIMEOUT_S, **kw)

    return run, prefix


def _under_git(source_dir: Path) -> bool:
    """True when a `.git` lies at `source_dir` or above it."""
    return any((place / ".git").exists() for place in (source_dir, *source_dir.parents))


def _commit_before(run, at: float, source_dir: Path) -> tuple[str, float, str]:
    """The newest commit on `HEAD`'s first-parent chain beneath which no commit, itself
    included, has a committer or author time at or after `at`, with its committer time
    and the commit `HEAD` named when it was read."""
    from moxi import times

    done = run("log", "--topo-order", "--reverse", "--format=%H %ct %at %P", "HEAD", "--")
    rows = [line.split() for line in done.stdout.splitlines() if line.strip()]
    first_parent: dict[str, str | None] = {}
    committed: dict[str, float] = {}
    late: set[str] = set()
    for sha, commit_s, author_s, *parents in rows:
        # Parents come before their children, so `late` holds every late parent here.
        if (float(commit_s) >= at or float(author_s) >= at
                or any(parent in late for parent in parents)):
            late.add(sha)
        first_parent[sha] = parents[0] if parents else None
        committed[sha] = float(commit_s)
    # `HEAD` is the only commit with no child among them, so it comes last.
    head = sha = rows[-1][0] if done.returncode == 0 and rows else None
    while sha in late:
        sha = first_parent[sha]
    if sha is None or sha not in committed:
        raise Refused(f"no commit in the work tree of {source_dir} is before "
                      f"{times.moment(at, show_seconds=True)} with every commit beneath "
                      "it before it too",
                      "give a later moment, or export a folder that was committed by then")
    return sha, committed[sha], head


def _write_tree(run, treeish: str, written: _Written) -> set[str] | None:
    """Write the files of `treeish` into `written` from git's objects, byte for byte,
    and return the path of every entry it holds, written or not; None, writing nothing,
    when the commit holds no folder at its path."""
    if run("cat-file", "-t", treeish).stdout.strip() != "tree":
        return None
    done = run("ls-tree", "-r", "-z", "-l", treeish)
    if done.returncode != 0:
        raise NotesError(f"git ls-tree of {treeish} failed: "
                         f"{done.stderr.strip() or done.returncode}")
    held: set[str] = set()
    batch: list[tuple[str, str, bool]] = []
    batch_bytes = 0
    for entry in done.stdout.split("\0"):
        if not entry:
            continue
        meta, _, rel = entry.partition("\t")
        mode, kind, oid, size = meta.split()
        held.add(rel)
        if written.excluded(rel):
            continue
        if mode == "120000":
            written.leave(rel, "symlink")
            continue
        if kind != "blob":
            written.leave(rel, "special")
            continue
        if batch and batch_bytes + int(size) > BATCH_MIB * 2**20:
            _write_blobs(run, batch, written)
            batch, batch_bytes = [], 0
        batch.append((rel, oid, mode == "100755"))
        batch_bytes += int(size)
    if batch:
        _write_blobs(run, batch, written)
    return held


def _write_blobs(run, batch: list[tuple[str, str, bool]], written: _Written) -> None:
    """Write each `(path, blob id, executable)` of `batch` into `written`, the text read
    from git in one call."""
    asked = "".join(f"{oid}\n" for _, oid, _ in batch)
    done = run("cat-file", "--batch", stdin_data=asked, binary=True)
    if done.returncode != 0:
        raise NotesError(f"git cat-file failed: {done.stderr.strip() or done.returncode}")
    out, position = done.stdout, 0
    for rel, _, executable in batch:
        end = out.find(b"\n", position)
        header = out[position:end].split() if end >= 0 else []
        if len(header) != 3 or header[1] != b"blob":
            raise NotesError(f"git cat-file gave no text for {rel}")
        start = end + 1
        stop = start + int(header[2])
        written.file(rel, out[start:stop], executable=executable)
        position = stop + 1


def _leave_uncommitted(run, prefix: str, head: str, held: set[str],
                       written: _Written) -> None:
    """List each file under the folder that the chosen commit's tree, whose paths are
    `held`, lacks: as `committed-later` when `head`'s tree holds it, `uncommitted` when
    only the index does, and, for a file git doesn't track, `untracked`, or `ignored`
    when a git ignore rule covers it."""
    spec = ["--", f":(literal){prefix}"] if prefix else []
    where = prefix or "the work tree"
    listed = set(held)

    def paths(*args: str) -> list[str]:
        done = run(*args, *spec)
        if done.returncode != 0:
            raise NotesError(f"git {args[0]} for {where} failed: "
                             f"{done.stderr.strip() or done.returncode}")
        return [path.removeprefix(prefix).rstrip("/")
                for path in done.stdout.split("\0") if path]

    committed = set(paths("ls-tree", "-r", "-z", "--name-only", "--full-tree", head))
    staged = set(paths("ls-files", "-z", "--cached"))
    for why, found in (("committed-later", committed), ("uncommitted", staged - committed),
                       ("untracked", paths("ls-files", "-z", "--others",
                                           "--exclude-standard")),
                       ("ignored", paths("ls-files", "-z", "--others", "--ignored",
                                         "--exclude-standard"))):
        for rel in sorted(set(found) - listed):
            listed.add(rel)
            if rel and not written.excluded(rel):
                written.leave(rel, why)


# -- a folder in no work tree -----------------------------------------------------------

def _copy_before(at: float, source_dir: Path, written: _Written) -> None:
    """Copy each file of `source_dir` with every time before `at` into `written`, each
    only from the folder it was listed in.

    A folder's identity is taken when its parent is listed and looked at again once it is
    listed itself, and before and after each of its files is read. One that is a link or
    another folder by then is left out, or the file is."""

    def identity(path: Path) -> tuple[int, int, int] | None:
        """What is at `path`, a link itself but at `source_dir`; None for nothing. A look
        at the path, since on Windows a listing's own entry holds no file number."""
        try:
            found = path.stat(follow_symlinks=path == source_dir)
        except OSError:
            return None
        return found.st_dev, found.st_ino, stat.S_IFMT(found.st_mode)

    waiting = {source_dir: identity(source_dir)}
    swapped = []
    for top, dirs, names in os.walk(source_dir):
        top_dir = Path(top)
        listed = waiting.pop(top_dir)
        below = {name: identity(top_dir / name) for name in dirs}
        if identity(top_dir) != listed:
            swapped.append(top_dir)
            dirs.clear()
            continue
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
            waiting[path] = below[name]
        dirs[:] = kept
        for name in sorted(names):
            if name == ".git":
                continue
            path = top_dir / name
            rel = path.relative_to(source_dir).as_posix()
            if not written.excluded(rel):
                _copy_one(at, path, rel, written, lambda: identity(top_dir) == listed)
    # The walk passes over a folder that has become a link, and says nothing.
    swapped += [path for path, listed in waiting.items() if identity(path) != listed]
    for path in swapped:
        if path == source_dir:
            raise NotesError(f"{source_dir} was replaced while it was copied", "try again")
        rel = path.relative_to(source_dir).as_posix()
        if not written.excluded(rel):
            written.leave(rel, "symlink" if path.is_symlink() else "changed")


def _times(found: os.stat_result) -> tuple[float, ...]:
    """Every time this system keeps for a file: mtime, ctime and, where kept, its
    creation time."""
    birth = getattr(found, "st_birthtime", None)
    return (found.st_mtime, found.st_ctime, *(() if birth is None else (birth,)))


def _odd(found: os.stat_result) -> str | None:
    """Why a file of this kind is left out, or None for a plain file."""
    if stat.S_ISLNK(found.st_mode):
        return "symlink"
    return None if stat.S_ISREG(found.st_mode) else "special"


def _read_held(path: Path, found: os.stat_result) -> tuple[bytes, os.stat_result]:
    """Read the file first seen at `path` as `found`, through the core's checked read.

    On Linux another program, a file server say, can hold a lease on a file. Opening the
    file asks that program to let go and is refused meanwhile, so it is tried again for up
    to `LEASE_WAIT_S`; past that, `NotesError` names the file."""
    from moxi import files

    deadline = time.monotonic() + LEASE_WAIT_S
    while True:
        try:
            return files.read_checked(path, cap_bytes=sys.maxsize, expected=found,
                                      follow_symlinks=False)
        except BlockingIOError:
            if time.monotonic() >= deadline:
                raise NotesError(f"{path} is held by another program, which kept its lease "
                                 f"on it for {LEASE_WAIT_S:g} seconds",
                                 "close the file there, then try again") from None
        time.sleep(LEASE_POLL_S)


def _copy_one(at: float, path: Path, rel: str, written: _Written, in_place) -> None:
    """Copy one file when every time kept for it is before `at` and `in_place()`, which
    says its folder is still the one listed, holds before and after the read."""
    why, data, executable = "changed", b"", False
    if in_place():
        try:
            why, data, executable = _read_before(at, path)
        except OSError:
            if in_place():
                raise
        if not in_place():
            why = "changed"
    if why is not None:
        written.leave(rel, why)
        return
    written.file(rel, data, executable=executable)


def _read_before(at: float, path: Path) -> tuple[str | None, bytes, bool]:
    """`(why, data, executable)` for one file: `why` it is left out, or None when every
    time kept for it is before `at`.

    The open file decides: its kind, its times before and after the read, and that it is
    the file first seen at `path`, so a link, a pipe or another file put there since is
    left out. The path's own times can only leave a file out. They are never compared
    with the open file's: on Windows a path's ctime can be the creation time where the
    open file's is the last change."""
    from moxi import files

    found = path.lstat()
    why = _odd(found) or ("changed" if max(_times(found)) >= at else None)
    if why is None:
        try:
            data, held = _read_held(path, found)
        except files.ReadError as exc:
            if exc.reason == "read-failed":
                raise exc.__cause__ from None
            why = ("symlink" if path.is_symlink()
                   else "special" if exc.reason == "not-regular" else "changed")
        except OSError:
            # A link is refused by the open itself where the system can, and so is a
            # socket or a folder.
            why = _odd(path.lstat())
            if why is None:
                raise
        else:
            if max(_times(held)) >= at:
                why = "changed"
    if why is not None:
        return why, b"", False
    return None, data, bool(held.st_mode & 0o111)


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

    def file(self, rel: str, data: bytes, *, executable: bool) -> bool:
        """Write `data` at `rel`, read-only, through `moxi.files`; False, and `rel` left
        out, when this system can't hold its name: one Windows refuses, or one that lands
        on a name already written (two names that differ only by case, on a file system
        that ignores case)."""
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
            files.atomic_write(target, data, mode=0o555 if executable else 0o444)
        except (FileExistsError, NotADirectoryError):
            self.leave(rel, "unwritable-name")
            return False
        self.files += 1
        return True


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
