"""The work tree's index after a committer commit: catching it up with the commit.

A committer pass stages and commits in an index of its own, so after its commit lands
the work tree's index (the shared one, `<git dir>/index`) still holds the commit's paths
as they were in its parent. `pay(where, parent, commit)` sets each of those paths to
`HEAD`'s entry while its shared entry still equals the entry in `parent`; any other entry
is someone else's staging and is left as it is.

It writes the shared index only under git's own lock, `<git dir>/index.lock`, created
exclusively, so no git writes that index while it does: it copies the index, edits the copy
with `update-index --index-info`, refreshes the copy so its entries carry the work tree
files' stat data (`--unmerged` before `--refresh`, so a path left in conflict doesn't fail
it), and writes the copy's bytes into the lock file, which then replaces the index
(`moxi.files.replace`, which on Windows tries a refused rename again), as git itself writes
an index. When the lock stays held past `INDEX_WAIT_S`, it changes nothing and says so.
`catch_up` does the same for a debt and, in the same hold, releases an old `stranded`
record: a path whose shared entry still holds the blob the record names is set to `HEAD`'s
entry.

A debt names the commit, its parent and the ref its landing moved. `settle(top, ref,
commit)` says whether it is due (the ref holds the commit) or can't come due: it opens a
transaction that verifies the ref's tip, its lock wait raised to `SETTLE_LOCK_MS`, so a
landing still in flight ends first; once that transaction holds the ref's lock and the
commit is still not in the ref, no landing of it can follow.

The git calls of a catch-up, every one on the copy:

| step | call |
|---|---|
| read | `ls-files -s -z`; `diff-tree -r -z --raw --no-renames <parent> <commit>` (`--root <commit>` without a parent); `ls-tree -r -z --full-tree HEAD` |
| write | `update-index -z --index-info`; `update-index -q --unmerged --refresh` |
| settle | `rev-parse -q --verify <ref>^{commit}`; `merge-base --is-ancestor <commit> <tip>` (`cat-file -e` when it fails); `-c core.filesRefLockTimeout=… -c reftable.lockTimeout=… update-ref --stdin` (`start`, `verify <ref> <tip>`, `prepare`, `abort`) |
"""

from __future__ import annotations

import contextlib
import os
import shutil
import time
from pathlib import Path

from moxi import files

from moxi_repo.gitrun import GitFailed, RefTransaction, git, own_index_env, zero_id

#: How long a pass waits for git's index lock, before landing and to catch the index up.
INDEX_WAIT_S = 30.0
#: The catch-up's copy of the shared index, in the committer's own dir.
SYNC = "sync"
#: A settling transaction waits this long (ms) for the branch's ref lock, and tries this
#: many times.
SETTLE_LOCK_MS = 5000
SETTLE_TRIES = 3

#: The clock and the sleep the waits use; tests replace them.
_monotonic = time.monotonic
_sleep = time.sleep


def _delays():
    """The polling delays of a wait: 50 ms, rising to 500 ms."""
    delay = 0.05
    while True:
        yield delay
        delay = min(0.5, delay * 2)


def index_lock_path(git_dir) -> Path:
    return Path(git_dir) / "index.lock"


def wait_index_free(git_dir, wait_s: float) -> bool:
    """Wait up to `wait_s` seconds for git's index lock to be free; True when it is."""
    lock = index_lock_path(git_dir)
    deadline = _monotonic() + wait_s
    for delay in _delays():
        if not lock.exists():
            return True
        if _monotonic() >= deadline:
            return False
        _sleep(min(delay, max(0.0, deadline - _monotonic())))
    return False


@contextlib.contextmanager
def held_index_lock(git_dir, wait_s: float):
    """Create git's index lock exclusively, waiting up to `wait_s` seconds; yields its
    open file descriptor, or None when another git held it past the wait. A lock the
    block didn't rename over the index is removed when the block ends."""
    lock = index_lock_path(git_dir)
    deadline = _monotonic() + wait_s
    fd = None
    for delay in _delays():
        try:
            fd = os.open(lock, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0),
                         0o666)
            break
        except FileExistsError:
            if _monotonic() >= deadline:
                break
            _sleep(min(delay, max(0.0, deadline - _monotonic())))
    if fd is None:
        yield None
        return
    state = {"fd": fd}
    try:
        yield state
    finally:
        if state.get("fd") is not None:
            with contextlib.suppress(OSError):
                os.close(state["fd"])
        if not state.get("renamed"):
            with contextlib.suppress(OSError):
                os.unlink(lock)


def _entries_index(top, index: Path) -> dict[str, tuple[str, str] | None]:
    """Path -> (mode, object) of each stage-0 entry; a path in conflict maps to None."""
    done = git(top, "ls-files", "-s", "-z", binary=True, extra_env=own_index_env(index))
    if done.returncode != 0:
        raise GitFailed(("ls-files",), done.returncode, done.stderr)
    out: dict[str, tuple[str, str] | None] = {}
    for item in done.stdout.split(b"\0"):
        if not item:
            continue
        meta, _, path = item.partition(b"\t")
        mode, obj, stage = meta.decode("ascii", "replace").split()
        name = os.fsdecode(path)
        out[name] = (mode, obj) if stage == "0" and name not in out else None
    return out


def _entries_tree(top, rev: str) -> dict[str, tuple[str, str]]:
    done = git(top, "ls-tree", "-r", "-z", "--full-tree", rev, binary=True)
    if done.returncode != 0:
        raise GitFailed(("ls-tree",), done.returncode, done.stderr)
    out: dict[str, tuple[str, str]] = {}
    for item in done.stdout.split(b"\0"):
        if not item:
            continue
        meta, _, path = item.partition(b"\t")
        mode, _kind, obj = meta.decode("ascii", "replace").split()
        out[os.fsdecode(path)] = (mode, obj)
    return out


def changed_paths(top, parent: str | None, commit: str) -> dict[str, tuple[str, str] | None]:
    """Each path `commit` changed against `parent` (None: a root commit), with its entry
    (mode, object) in `parent`, None where `parent` doesn't have it."""
    args = ["diff-tree", "-r", "-z", "--raw", "--no-renames"]
    args += [parent, commit] if parent else ["--root", "--no-commit-id", commit]
    done = git(top, *args, binary=True)
    if done.returncode != 0:
        raise GitFailed(("diff-tree",), done.returncode, done.stderr)
    out: dict[str, tuple[str, str] | None] = {}
    fields = done.stdout.split(b"\0")
    i = 0
    while i < len(fields):
        meta = fields[i]
        if not meta.startswith(b":"):
            i += 1
            continue
        old_mode, _new_mode, old_obj = meta[1:].decode("ascii", "replace").split()[:3]
        out[os.fsdecode(fields[i + 1])] = None if not old_mode.strip("0") else (old_mode,
                                                                                old_obj)
        i += 2
    return out


def pay(top, git_dir, own_dir, parent: str | None, commit: str, *,
        wait_s: float | None = None) -> bool:
    """Catch the shared index up with `commit`, whose parent is `parent`: each path
    `commit` changed whose shared entry still equals its entry in `parent` (absent
    counts) is set to `HEAD`'s entry (removed where `HEAD` has none). True when done;
    False when git's index lock was held past `wait_s` seconds (default `INDEX_WAIT_S`)
    and nothing changed. A git failure raises `GitFailed`."""
    return catch_up(top, git_dir, own_dir, owed=(parent, commit), wait_s=wait_s)


def catch_up(top, git_dir, own_dir, *, owed: tuple[str | None, str] | None = None,
             stranded: dict[str, str | None] | None = None,
             wait_s: float | None = None) -> bool:
    """`pay` for `owed` (parent, commit), and in the same hold of git's index lock the
    release of an old `stranded` record (path -> the blob it left staged, None for a
    staged deletion): a path whose shared entry still holds that blob (is still absent)
    is set to `HEAD`'s entry. True when done; False when the lock was held past
    `wait_s` seconds and nothing changed."""
    git_dir, own_dir = Path(git_dir), Path(own_dir)
    stranded = stranded or {}
    with held_index_lock(git_dir, INDEX_WAIT_S if wait_s is None else wait_s) as lock:
        if lock is None:
            return False
        index = git_dir / "index"
        own_dir.mkdir(parents=True, exist_ok=True)
        copy = own_dir / f"{SYNC}.{os.getpid()}"
        try:
            if index.exists():
                shutil.copy2(index, copy)
            else:
                copy.unlink(missing_ok=True)
            shared = _entries_index(top, copy)
            ours: list[str] = []
            if owed is not None:
                for path, before in changed_paths(top, owed[0], owed[1]).items():
                    if path in shared and shared[path] is None:
                        continue  # in conflict: someone else's
                    if shared.get(path) == before:
                        ours.append(path)
            for path, blob in stranded.items():
                if path in ours or (path in shared and shared[path] is None):
                    continue
                now = shared.get(path)
                if (now is None) if blob is None else (now is not None and now[1] == blob):
                    ours.append(path)
            if not ours:
                return True
            head = _entries_tree(top, "HEAD")
            lines = []
            for path in ours:
                now = head.get(path)
                if now is None:
                    if path in shared:
                        lines.append(f"0 {zero_id(top)}\t".encode("ascii")
                                     + os.fsencode(path) + b"\0")
                elif now != shared.get(path):
                    lines.append(f"{now[0]} {now[1]}\t".encode("ascii")
                                 + os.fsencode(path) + b"\0")
            if not lines:
                return True
            done = git(top, "update-index", "-z", "--index-info", stdin_data=b"".join(lines),
                       extra_env=own_index_env(copy))
            if done.returncode != 0:
                raise GitFailed(("update-index",), done.returncode, done.stderr)
            done = git(top, "update-index", "-q", "--unmerged", "--refresh",
                       extra_env=own_index_env(copy))
            if done.returncode != 0:
                raise GitFailed(("update-index",), done.returncode, done.stderr)
            fd = lock["fd"]
            with open(copy, "rb") as fh:
                data = fh.read()
            view = memoryview(data)
            while view:
                view = view[os.write(fd, view):]
            os.close(fd)
            lock["fd"] = None
            files.replace(index_lock_path(git_dir), index)
            lock["renamed"] = True
            return True
        finally:
            with contextlib.suppress(OSError):
                copy.unlink()


# -- settling a debt -----------------------------------------------------------------------

def _tip(top, ref: str) -> str | None:
    done = git(top, "rev-parse", "-q", "--verify", f"{ref}^{{commit}}")
    return done.stdout.strip() if done.returncode == 0 and done.stdout.strip() else None


def _contains(top, commit: str, tip: str | None) -> bool:
    """Whether `commit` is `tip` or an ancestor of it."""
    if tip is None:
        return False
    if tip == commit:
        return True
    done = git(top, "merge-base", "--is-ancestor", commit, tip)
    if done.returncode in (0, 1):
        return done.returncode == 0
    if git(top, "cat-file", "-e", f"{commit}^{{commit}}").returncode != 0:
        return False  # a commit that isn't there is in no branch
    raise GitFailed(("merge-base",), done.returncode, done.stderr)


def settle(top, ref: str, commit: str) -> str | None:
    """Where a debt's `commit` stands against `ref`, the ref its landing moved: "due"
    once `ref` holds it; "absent" once the pass has held `ref`'s lock itself (a settling
    transaction, its lock wait raised to `SETTLE_LOCK_MS`) and found it missing, so no
    landing of it is in flight; None when that lock was busy through `SETTLE_TRIES`
    tries."""
    no_deref = ref == "HEAD" and git(top, "symbolic-ref", "-q", "HEAD").returncode != 0
    config = (("core.filesRefLockTimeout", str(SETTLE_LOCK_MS)),
              ("reftable.lockTimeout", str(SETTLE_LOCK_MS)))
    for _ in range(SETTLE_TRIES):
        tip = _tip(top, ref)
        if _contains(top, commit, tip):
            return "due"
        with RefTransaction(top, config=config) as tx:
            tx.verify(ref, tip or zero_id(top), no_deref=no_deref)
            if not tx.prepare():
                continue
            found = _contains(top, commit, tip)
            tx.abort()
        return "due" if found else "absent"
    return None


__all__ = [
    "INDEX_WAIT_S",
    "SETTLE_LOCK_MS",
    "SETTLE_TRIES",
    "catch_up",
    "changed_paths",
    "held_index_lock",
    "index_lock_path",
    "pay",
    "settle",
    "wait_index_free",
]
