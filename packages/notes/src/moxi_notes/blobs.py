"""The one blob reader every judge uses: what changed, and each blob's whole content.

A judge never reads a diff. It takes blob ids from git's `-z --raw` output (`diff-index`,
`diff-tree`) or from the committer's prepare context, and reads each blob's whole content
through repo's blob reader with the ids on stdin. So no path is parsed
from a diff header, and a commit, a range and a snapshot use one reader.

Every read by id skips replacement refs (`--no-replace-objects`), so a judge, and the
export's copy, read the blob that is stored, never a local stand-in for it. What a push or
the index adds comes from repo's shared reader, through `added`.

Every function takes `git`, a callable that runs git in the repo being judged:
`git(*args, stdin_data=None, timeout_s=..., binary=True)` returning a finished process. Both
`HookContext.git` and `PrepareContext.git` have that shape, so a git hook piece reads the
index git is committing and a prepare step reads the snapshot's.

Standard library only.
"""

from __future__ import annotations

import os
import subprocess
from contextlib import contextmanager
from dataclasses import dataclass

#: Seconds any one git call here may take.
TIMEOUT = 30.0
#: A gitlink: a submodule's commit, not a blob.
GITLINK = "160000"
#: git's option that reads each object as stored, never a replacement ref's stand-in.
NO_REPLACE = "--no-replace-objects"


class GitError(Exception):
    """A git call a judge made failed, or gave output it can't read. `fix`, when set, is
    the command that shows what git says."""

    def __init__(self, text: str, fix: str | None = None):
        super().__init__(text)
        self.fix = fix


@dataclass(frozen=True)
class Entry:
    """One changed path of `-z --raw` output. `status` is git's letter; `blob` is the new
    side's id, None for a deletion or a gitlink; `old_path` is a rename's or copy's old
    side. `path` holds git's bytes exactly (`os.fsencode(path)` gives them back)."""

    status: str
    path: str
    blob: str | None = None
    old_path: str | None = None


def _zero(oid: str) -> bool:
    return not oid.strip("0")


def parse_raw(data: bytes) -> list[Entry]:
    """`git diff-index` or `diff-tree --raw -z` output as entries.

    A field that is not a `:` entry (a commit id line of `diff-tree --stdin`) is skipped.
    """
    fields = data.split(b"\0")
    out: list[Entry] = []
    i = 0
    while i < len(fields):
        meta = fields[i]
        if not meta.startswith(b":"):
            i += 1
            continue
        parts = meta[1:].decode("ascii", "replace").split()
        if len(parts) < 5 or i + 1 >= len(fields):
            raise GitError("git gave a raw diff line that can't be read")
        mode, blob, status = parts[1], parts[3], parts[4][:1]
        if status in ("R", "C"):
            if i + 2 >= len(fields):
                raise GitError("git gave a raw diff line that can't be read")
            old, new = os.fsdecode(fields[i + 1]), os.fsdecode(fields[i + 2])
            i += 3
        else:
            old, new = None, os.fsdecode(fields[i + 1])
            i += 2
        keep = not _zero(blob) and mode != GITLINK and status != "D"
        out.append(Entry(status, new, blob if keep else None, old))
    return out


def _text(data) -> str:
    return data.decode("utf-8", "replace") if isinstance(data, bytes) else (data or "")


def _command(args) -> str:
    """The git command `args` run, past any option given to git itself."""
    return next((a for a in args if not a.startswith("-")), args[0] if args else "")


def run(git, *args: str, stdin_data: bytes | None = None) -> bytes:
    """`git <args>`'s stdout; `GitError` when it fails, runs past `TIMEOUT` or can't
    start."""
    name = _command(args)
    try:
        done = git(*args, stdin_data=stdin_data, timeout_s=TIMEOUT, binary=True)
    except subprocess.TimeoutExpired:
        raise GitError(f"git {name} ran past {int(TIMEOUT)} s") from None
    except OSError as exc:
        raise GitError(f"git {name} could not start ({exc})") from None
    if done.returncode != 0:
        lines = (done.stderr or "").strip().splitlines()
        raise GitError(f"git {name} exited {done.returncode}"
                       + (f": {lines[-1]}" if lines else ""))
    return done.stdout or b""


def log_encoding(git) -> str:
    """The encoding `git log` prints in when no `--encoding` is given, chosen as git
    chooses it: `i18n.logOutputEncoding`, else `i18n.commitEncoding`, else UTF-8."""
    for key in ("i18n.logOutputEncoding", "i18n.commitEncoding"):
        try:
            done = git("config", "--get", key, timeout_s=TIMEOUT, binary=True)
        except (subprocess.TimeoutExpired, OSError) as exc:
            raise GitError(f"git config could not be read ({exc})") from None
        value = os.fsdecode(done.stdout or b"").strip() if done.returncode == 0 else ""
        if value:
            return value
    return "UTF-8"


@contextmanager
def commit_reader(git):
    """Bound the caller's Git reads and keep notes' wording for commit read failures."""
    from moxi_repo.api import ReadError

    failed: list[str] = []

    def bounded(*args, **more):
        done = git(*args, **{"timeout_s": TIMEOUT, **more})
        failed[:] = []
        if done.returncode != 0:
            lines = _text(done.stderr).strip().splitlines()
            failed[:] = [f"git {_command(args)} exited {done.returncode}"
                         + (f": {lines[-1]}" if lines else "")]
        return done

    try:
        yield bounded
    except ReadError as exc:
        if getattr(exc, "fix", None):
            # repo's `Unanswered`: its text is already clean of userinfo.
            raise GitError(str(exc), fix=exc.fix) from None
        # The reader raises on the read that just failed: word it as `run` does.
        raise GitError(failed[0] if failed else str(exc)) from None
    except subprocess.TimeoutExpired:
        raise GitError(f"a git read ran past {int(TIMEOUT)} s") from None
    except OSError as exc:
        raise GitError(f"git could not start ({exc})") from None


def added(git, **kw):
    """Read Git additions, raising `GitError` on failure."""
    from moxi_repo.api import read_added

    with commit_reader(git) as bounded:
        return read_added(bounded, **kw)


def sizes(git, ids) -> dict[str, int]:
    """Each blob id's size in bytes. An id that is not a blob is left out; one git
    doesn't have raises `GitError`."""
    from moxi_repo.api import BlobReadError, blob_sizes

    try:
        return blob_sizes(git, ids)
    except BlobReadError as exc:
        raise GitError(str(exc)) from None


def contents(git, ids) -> dict[str, bytes]:
    """Each blob's whole content, from one `git cat-file --batch` with the ids on
    stdin."""
    from moxi_repo.api import BlobReadError, blob_contents

    try:
        return blob_contents(git, ids)
    except BlobReadError as exc:
        raise GitError(str(exc)) from None


def read(git, ids, *, max_bytes: int) -> tuple[dict[str, bytes], dict[str, int]]:
    """(content by id, size by id of each blob over `max_bytes`). A blob over the cap is
    never read; an id that is not a blob is in neither."""
    from moxi_repo.api import BlobReadError, read_blobs

    try:
        return read_blobs(git, ids, max_bytes=max_bytes)
    except BlobReadError as exc:
        raise GitError(str(exc)) from None


def text(data: bytes) -> str:
    """A blob as the scan reads it: UTF-8, with bytes that aren't kept as surrogates."""
    return data.decode("utf-8", "surrogateescape")


__all__ = ["TIMEOUT", "NO_REPLACE", "GitError", "Entry", "added", "commit_reader", "contents",
           "log_encoding", "parse_raw", "read", "run", "sizes", "text"]
