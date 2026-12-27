"""Where a session's message files go: the folder, a new file's name there, and its
removal once it is sent.

`moxi comms send --message-file` reads a file its sender writes first
(`message_file.py`). In the working folder that file would stay behind, and a project's
checkout would hold a file nobody meant to keep. So `message_file_dir(env)` names a
scratch or cache folder:

  * the launch's own scratch folder, where the launcher made one: `MOXI_LAUNCHER_SCRATCH`,
    when it is the absolute path of a real folder that is there;
  * else comms' own, CACHE/comms/message-files (`paths.message_files_dir`), private to
    this account;
  * None, the working folder, where the wrapper stamped `MOXI_COMMS_MESSAGE_FILE_DIR=cwd`:
    a launch that has no comms tools and isn't shown to write in that folder unasked
    (`adapters.shell_send`). None too where no home folder places comms' own.

Asking makes nothing. `new_message_file` names one new file there for a help or a
refusal, and only it makes comms' own folder. Help removes regular files in comms' own
folder that are older than `KEEP_S` and carry a name it gave. Where the folder is the
working folder itself or can't be made or written, it names a file in the working folder.

`remove_sent` removes a file whose message was posted, and only one that lies directly in
the folder: never a link, a folder, a file further down or one anywhere else, and never a
file that took the place of the one that was read.
"""

from __future__ import annotations

import os
import re
import secrets
import shlex
import stat
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from moxi import files

from . import paths
from .constants import MESSAGE_FILE_CWD, MESSAGE_FILE_DIR_ENV

#: The launcher's stamp: the absolute path of the launch's own scratch folder.
LAUNCHER_SCRATCH_ENV = "MOXI_LAUNCHER_SCRATCH"  # noqa: MX2 -- the launcher is optional; comms reads its stamp without importing it

#: A name comms gives a new message file: the prefix, random hex and `.json`.
PREFIX = "comms-message-"
SUFFIX = ".json"
_NAMED = re.compile(re.escape(PREFIX) + r"[0-9a-f]{16}" + re.escape(SUFFIX))

#: How long a file comms named stays in comms' own folder, in seconds.
KEEP_S = 86400.0


@dataclass(frozen=True)
class NewMessageFile:
    """A new message file's name, for a help or a refusal: `path` as an agent writes it
    (the full path, with `/` on Windows too, or a bare name in the working folder), and
    whether it lies `outside` the working folder, in `message_file_dir`."""

    path: str
    outside: bool

    @property
    def quoted(self) -> str:
        """`path` as one word of bash or zsh."""
        return shlex.quote(self.path)


def launcher_scratch(env=None, *, must_exist: bool = True) -> Path | None:
    """The scratch folder the launcher stamped on the launch: an absolute path to a real
    folder that is there, else None. `must_exist=False` takes an absolute path whose
    folder isn't there yet."""
    env = os.environ if env is None else env
    value = env.get(LAUNCHER_SCRATCH_ENV) or ""
    try:
        if not os.path.isabs(value):
            return None
        if not must_exist and not os.path.lexists(value):
            return Path(value)
        if os.path.isdir(value) and not _is_link(value):
            return Path(value)
    except (OSError, ValueError):
        pass
    return None


def _is_link(path) -> bool:
    return os.path.islink(path) or os.path.isjunction(path)


def own_dir(env=None) -> Path | None:
    """comms' own folder for message files, or None where nothing places it or a link
    stands at its place. Makes nothing."""
    try:
        found = paths.message_files_dir(env)
        return found if found.is_absolute() and not _is_link(found) else None
    except (OSError, RuntimeError, ValueError):
        return None


def same_dir(left, right) -> bool:
    """Whether two paths name the same folder, using the disk's own rule for case when
    both exist. A preview can name a scratch folder that is yet to be made."""
    try:
        return os.path.samefile(left, right)
    except OSError:
        return os.path.normcase(os.path.realpath(left)) == \
            os.path.normcase(os.path.realpath(right))


def unstamped_dir(env=None, *, cwd=None) -> Path | None:
    """`message_file_dir` with the wrapper's stamp left out: the folder a launch's test
    asks about before it stamps."""
    found = launcher_scratch(env) or own_dir(env)
    return None if found is not None and same_dir(found, cwd or os.curdir) else found


def message_file_dir(env=None, *, cwd=None) -> Path | None:
    """The folder a session with the environment `env` (this process's without one) writes
    its message files in, or None for its working folder. `cwd` is the session's
    working folder (this process's without one). Makes nothing."""
    env = os.environ if env is None else env
    if env.get(MESSAGE_FILE_DIR_ENV) == MESSAGE_FILE_CWD:
        return None
    return unstamped_dir(env, cwd=cwd)


def new_message_file(env=None, *, encoding: str | None = None, sweep: bool = True,
                     cwd=None) -> NewMessageFile:
    """A name for a new message file, another at every call. It makes comms' own folder
    where that is the one. `encoding` is the output's that will show the name: a path
    that output might not show as it is gives a name in the working folder. A refusal
    sets `sweep=False` to leave all drafts in place."""
    name = f"{PREFIX}{secrets.token_hex(8)}{SUFFIX}"
    ready = _ready_dir(env, sweep=sweep, cwd=cwd)
    if ready is not None:
        path = (ready / name).as_posix()
        if path.isprintable() and (path.isascii() or _is_utf8(encoding)):
            return NewMessageFile(path, outside=True)
    return NewMessageFile(name, outside=False)


def _is_utf8(encoding: str | None) -> bool:
    return (encoding or "utf-8").lower().replace("_", "-") in ("utf-8", "utf8", "utf-8-sig")


def _ready_dir(env, *, sweep: bool, cwd) -> Path | None:
    """`message_file_dir`, there and writable by this process, or None."""
    found = message_file_dir(env, cwd=cwd)
    if found is None:
        return None
    try:
        if found == own_dir(env):
            files.private_dir(found)
            if sweep:
                _remove_old(found)
        return found if files.writable(found) else None
    except (OSError, RuntimeError, ValueError):
        return None


def _remove_old(own: Path) -> None:
    """Remove the regular files of comms' own folder that carry a name comms gave and are
    older than `KEEP_S`. One that can't be looked at or removed is left."""
    before = time.time() - KEEP_S
    with os.scandir(own) as entries:
        for entry in entries:
            if not _NAMED.fullmatch(entry.name):
                continue
            try:
                info = os.lstat(entry.path)
                if stat.S_ISREG(info.st_mode) and info.st_mtime < before:
                    os.unlink(entry.path)
            except OSError:
                continue


def identity_of(info: os.stat_result) -> tuple[int, int, int, int]:
    """What tells a file apart from one that takes its place: its device and inode (both
    0 where the system gives no inode), its size and its time of change."""
    where = (info.st_dev, info.st_ino) if info.st_ino else (0, 0)
    return (*where, info.st_size, info.st_mtime_ns)


def remove_sent(path, identity, env=None, *, cwd=None) -> bool | str:
    """Remove the message file at `path` (relative to `cwd`, else the working folder)
    whose message was posted: True when it is gone by this call, False when it isn't one
    to remove (see the module's text), or why it couldn't be removed. `identity` is the
    `identity_of` of the file that was read."""
    kept = message_file_dir(env, cwd=cwd)
    if kept is None or identity is None or not identity[1]:
        return False
    where = Path(path)
    if not where.is_absolute():
        where = Path(cwd if cwd is not None else os.getcwd()) / where
    try:
        kept = kept.resolve()
        if not os.path.samefile(where.parent, kept) or same_dir(kept, cwd or os.curdir):
            return False
        where = kept / where.name
        if _regular_identity(where) != identity:
            return False
    except (OSError, ValueError):
        return False
    try:
        holding_dir = Path(tempfile.mkdtemp(prefix=".comms-sent-", dir=kept))
        try:
            files.private_dir(holding_dir)
            return _remove_captured(where, holding_dir / where.name, identity)
        finally:
            try:
                holding_dir.rmdir()
            except OSError:
                pass  # A draft there may still need to be recovered.
    except FileNotFoundError:
        return False
    except OSError as exc:
        return exc.strerror or type(exc).__name__


def _regular_identity(path: Path) -> tuple[int, int, int, int] | None:
    if not stat.S_ISREG(os.lstat(path).st_mode):
        return None
    # Use the same stat as the read. On Windows lstat can omit the device and inode.
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0)
                 | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0))
    try:
        info = os.fstat(fd)
        return identity_of(info) if stat.S_ISREG(info.st_mode) else None
    finally:
        os.close(fd)


def _remove_captured(where: Path, captured: Path, identity) -> bool | str:
    """Move the entry into a private folder in one rename, then verify the captured file.
    A retry of the rename may capture something else. Restore it without replacing
    anything written since the move, or give its recovery path."""
    files.windows_retry(lambda: os.rename(where, captured))
    why = None
    try:
        if _regular_identity(captured) == identity:
            files.windows_retry(captured.unlink)
            return True
    except OSError as exc:
        why = exc.strerror or type(exc).__name__
    try:
        if not stat.S_ISREG(captured.lstat().st_mode):
            return f"a draft was kept at {captured}"
        files.windows_retry(lambda: os.link(captured, where, follow_symlinks=False))
        files.windows_retry(captured.unlink)
    except OSError:
        return f"a draft was kept at {captured}"
    return why or False


def output_encoding(out=None) -> str:
    """The encoding of `out`, else of standard output."""
    return getattr(out if out is not None else sys.stdout, "encoding", None) or "utf-8"


__all__ = [
    # keep-sorted start
    "KEEP_S",
    "LAUNCHER_SCRATCH_ENV",
    "NewMessageFile",
    "PREFIX",
    "identity_of",
    "launcher_scratch",
    "message_file_dir",
    "new_message_file",
    "output_encoding",
    "own_dir",
    "remove_sent",
    "same_dir",
    "unstamped_dir",
    # keep-sorted end
]
