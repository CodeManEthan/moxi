"""A profile's mutex, its open record, and the recovery of an open left behind.

Every state change of a profile happens under its mutex, `locks/<name>.mutex` in
browsers' state folder, taken with `moxi.files.lock` for at most `MUTEX_TIMEOUT_S` and
left in place. The audit's own mutex, `audit.mutex`, is taken after the profile mutexes,
never before: `profile_mutex` refuses (`OrderError`) a profile mutex asked for while this
thread holds the audit mutex, or one whose name doesn't sort after every profile mutex
the thread holds, so two commands never wait on each other. A mutex another process holds
past the bound raises `Busy`, naming that process. Threads of one process (an agent's
supervisor and its watch) take a mutex in turn.

`locks/<name>.json` holds one `OpenRecord`, written whole by `publish` under the mutex.
`read_open` reads it through `read_text`, which on Windows tries a read again for a
moment while another process replaces the file.
`new_generation` names an open; `release` removes the record only while it still holds
the generation its caller examined, so a second command can't remove the first's.

`recover` makes a profile's store free for a new open, under the mutex:

1. An open still being opened or closed by a living command, an agent's open whose
   session and supervisor live, and the person's open whose browser lives, are busy. An
   agent's open whose session ended while its browser lives must be closed first.
2. It ends each recorded process whose identity (`moxi.proc.ProcId`) still matches, and
   refuses when one outlives `CLEANUP_S`.
3. It looks at the store's own lock. On Linux and macOS `SingletonLock` names the host and
   pid of the browser that holds it; on Windows the browser holds `lockfile` open so no
   one else can. Any process whose arguments or working folder name the store, a lock
   pid that still uses the store, a lock of another host, one that can't be read, a
   process that can't be read, and a `lockfile` held open (an open of it that shares
   nothing fails, `ERROR_SHARING_VIOLATION`) that no process explains, each refuse
   (`Refused`), naming what was found and how to look.
4. With no browser left and the lock's pid gone or no longer using the store, it reads
   the lock again and, unchanged, removes the `SingletonLock`, `SingletonCookie` and
   `SingletonSocket` links of this store, never what they point to. Windows' `lockfile`
   is left: the browser takes a free one itself.
5. It hands the recorded display to the caller's cleaner, appends a `recover` line to
   the audit, and removes the examined generation.
"""

from __future__ import annotations

import contextlib
import os
import socket
import stat
import sys
import threading
import time
import uuid
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

from moxi import files, owned, proc

from .places import Places
from .records import Display, OpenRecord, RecordError

#: The longest wait for a profile's or the audit's mutex, in seconds.
MUTEX_TIMEOUT_S = 10.0
#: The longest wait for recorded processes to end, in seconds.
CLEANUP_S = 5.0
LOCKS_DIR = "locks"
AUDIT_MUTEX = "audit.mutex"
#: The store's lock entries on Linux and macOS, all links.
SINGLETON_NAMES = ("SingletonLock", "SingletonCookie", "SingletonSocket")
#: The store's lock file on Windows.
WINDOWS_LOCKFILE = "lockfile"
#: The Windows errors an exclusive open of `lockfile` answers.
ERROR_FILE_NOT_FOUND = 2
ERROR_PATH_NOT_FOUND = 3
ERROR_ACCESS_DENIED = 5
ERROR_SHARING_VIOLATION = 32
_GENERIC_READ = 0x80000000
_OPEN_EXISTING = 3
#: Why a recovery refuses: the store is in use, the open must be closed first, a recorded
#: process outlived the bound, or what was found can't be told apart from use.
BUSY = "busy"
NEEDS_CLOSE = "needs-close"
LEFT_RUNNING = "left-running"
UNCERTAIN = "uncertain"

_WINDOWS = sys.platform == "win32"
_held = threading.local()
#: One lock per mutex path, so threads of this process take a mutex in turn.
_turns: dict[str, threading.Lock] = {}
_turns_guard = threading.Lock()


class Busy(Exception):
    """A mutex another process holds past the bound. `holder` names it."""

    exit_code = 75

    def __init__(self, what: str, holder: str):
        super().__init__(f"{what} is held by {holder}; try again once it is done")
        self.holder = holder


class OrderError(RuntimeError):
    """A mutex asked for out of order: a profile's after the audit's, or out of name
    order."""


class Refused(Exception):
    """A recovery that can't make the store free. `kind` is one of `BUSY`,
    `NEEDS_CLOSE`, `LEFT_RUNNING` and `UNCERTAIN`; `fix` says what to do."""

    exit_code = 3

    def __init__(self, kind: str, reason: str, fix: str):
        super().__init__(f"{reason}; {fix}")
        self.kind = kind
        self.reason = reason
        self.fix = fix


@dataclass(frozen=True)
class Recovered:
    """What a recovery did: the generation it removed (""), the processes it ended and
    the store's lock entries it removed."""

    generation: str = ""
    ended: tuple[str, ...] = ()
    removed: tuple[str, ...] = ()

    @property
    def did_nothing(self) -> bool:
        return not (self.generation or self.ended or self.removed)


# -- the mutexes ---------------------------------------------------------------------------

def mutex_path(places: Places, name: str) -> Path:
    return places.state_dir / LOCKS_DIR / f"{name}.mutex"


def record_path(places: Places, name: str) -> Path:
    return places.state_dir / LOCKS_DIR / f"{name}.json"


def _stack() -> list[str]:
    if not hasattr(_held, "keys"):
        _held.keys = []
    return _held.keys


def holding(name: str | None = None) -> bool:
    """Whether this thread holds profile `name`'s mutex, or the audit's with no name."""
    return (AUDIT_MUTEX if name is None else f"profile:{name}") in _stack()


@contextlib.contextmanager
def profile_mutex(places: Places, name: str, *,
                  timeout_s: float = MUTEX_TIMEOUT_S) -> Iterator[None]:
    """Hold profile `name`'s mutex. Raises `OrderError` or `Busy`."""
    keys = _stack()
    if AUDIT_MUTEX in keys:
        raise OrderError(f"profile {name}'s mutex is taken before the audit's, not after")
    held = [key.split(":", 1)[1] for key in keys if key.startswith("profile:")]
    if any(other >= name for other in held):
        raise OrderError(f"profile {name}'s mutex is taken in name order, before "
                         f"{max(held)}'s")
    with _take(mutex_path(places, name), f"profile:{name}", f"profile {name}", timeout_s):
        yield


@contextlib.contextmanager
def profile_mutexes(places: Places, names: Iterable[str], *,
                    timeout_s: float = MUTEX_TIMEOUT_S) -> Iterator[None]:
    """Hold the mutexes of every profile in `names`, taken in name order."""
    with contextlib.ExitStack() as stack:
        for name in sorted(set(names)):
            stack.enter_context(profile_mutex(places, name, timeout_s=timeout_s))
        yield


@contextlib.contextmanager
def audit_mutex(places: Places, *, timeout_s: float = MUTEX_TIMEOUT_S) -> Iterator[None]:
    """Hold the audit's mutex, after any profile mutexes. Raises `Busy`."""
    with _take(places.state_dir / AUDIT_MUTEX, AUDIT_MUTEX, "the audit", timeout_s):
        yield


@contextlib.contextmanager
def _take(path: Path, key: str, what: str, timeout_s: float) -> Iterator[None]:
    files.private_dir(path.parent)
    with _turn(path, key, what, timeout_s):
        try:
            with files.lock(path, timeout_s=timeout_s):
                _stack().append(key)
                try:
                    yield
                finally:
                    _stack().remove(key)
        except files.LockTimeout as exc:
            raise Busy(what, _describe(exc.holder)) from None


@contextlib.contextmanager
def _turn(path: Path, key: str, what: str, timeout_s: float) -> Iterator[None]:
    """Wait behind another thread of this process that holds the mutex at `path`, as one
    process waits behind another; `moxi.files.lock` refuses a second thread outright. A
    thread that holds it already goes straight on, for `files.lock` to refuse."""
    if key in _stack():
        yield
        return
    with _turns_guard:
        turn = _turns.setdefault(os.path.abspath(path), threading.Lock())
    if not turn.acquire(timeout=timeout_s):
        raise Busy(what, "another thread of this process")
    try:
        yield
    finally:
        turn.release()


def _describe(pid: int | None) -> str:
    if not pid:
        return "another process"
    words = proc.cmdline(pid)
    return f"pid {pid} ({' '.join(words)[:120]})" if words else f"pid {pid}"


# -- the open record -----------------------------------------------------------------------

def new_generation() -> str:
    """A new open's generation: unique among every open of every profile."""
    return uuid.uuid4().hex


def read_text(path: Path, until: float | None = None) -> str:
    """`path`'s text, as UTF-8. On Windows a read is refused (`PermissionError`) for a
    moment while another process replaces the file, so a refused read is tried again
    every `moxi.files.POLL` seconds until `until`, a `time.monotonic()` time, or for
    `moxi.files.REPLACE_RETRY` seconds with none; past it the refusal is raised. A
    caller with a deadline of its own passes it. Every other error, and any error
    elsewhere, is raised at once."""
    if until is None:
        until = time.monotonic() + files.REPLACE_RETRY
    while True:
        try:
            return path.read_text(encoding="utf-8")
        except PermissionError:
            if not _WINDOWS or time.monotonic() >= until:
                raise
            time.sleep(files.POLL)


def read_open(places: Places, name: str, until: float | None = None) -> OpenRecord | None:
    """Profile `name`'s open record, or None when it has none. Raises `RecordError` for
    one that doesn't hold to its shape, and `OSError` for one that can't be read, read as
    `read_text` reads (`until` is its bound)."""
    import json

    try:
        text = read_text(record_path(places, name), until)
    except FileNotFoundError:
        return None
    try:
        return OpenRecord.from_dict(json.loads(text))
    except ValueError as exc:
        raise RecordError(f"profile {name}'s open record: {exc}") from None


def publish(places: Places, record: OpenRecord) -> None:
    """Write `record` whole as its profile's open record, under that profile's mutex."""
    import json

    _require(record.profile)
    files.atomic_write(record_path(places, record.profile),
                       json.dumps(record.to_dict(), indent=1) + "\n")


def release(places: Places, name: str, generation: str) -> bool:
    """Remove profile `name`'s open record while it still holds `generation`, under the
    mutex; whether it did."""
    _require(name)
    try:
        found = read_open(places, name)
    except RecordError:
        return False
    if found is None or found.generation != generation:
        return False
    record_path(places, name).unlink()
    return True


def _require(name: str) -> None:
    if not holding(name):
        raise RuntimeError(f"profile {name}'s open record changes under its mutex")


# -- recovery ------------------------------------------------------------------------------

def recover(places: Places, name: str, store_dir: str | os.PathLike, who, *,
            clean_display: Callable[[Display], None] | None = None) -> Recovered:
    """Make profile `name`'s store free for a new open, by the steps above, under its
    mutex (taken here when this thread doesn't hold it). `who` is the `audit.Who` its
    `recover` line names. Raises `Refused`, `Busy` or `OrderError`."""
    if not holding(name):
        with profile_mutex(places, name):
            return recover(places, name, store_dir, who, clean_display=clean_display)
    record, refused = examine(places, name)
    if refused is not None:
        raise refused
    ended = [] if record is None else end_recorded(record)
    store = Path(store_dir)
    removed = _free_store(store)
    if record is None and not removed:
        return Recovered()
    if record is not None and record.display is not None and clean_display is not None:
        clean_display(record.display)
    from . import audit

    detail = {"ended": ended, "removed": removed}
    if record is not None:
        detail["generation"] = record.generation
    audit.append(places, audit.line("recover", "done", who, profile=name, detail=detail))
    if record is not None:
        release(places, name, record.generation)
    return Recovered(generation="" if record is None else record.generation,
                     ended=tuple(ended), removed=tuple(removed))


def examine(places: Places, name: str) -> tuple[OpenRecord | None, Refused | None]:
    """Profile `name`'s open record, None when it has none or a damaged one, and why
    `recover` refuses it before it ends anything (step 1), None when it doesn't. Changes
    nothing. Raises `OSError` for a record that can't be read."""
    try:
        record = read_open(places, name)
    except RecordError as exc:
        return None, Refused(UNCERTAIN, str(exc),
                             f"look at {record_path(places, name)} and move it aside by "
                             "hand once no browser of the profile runs")
    return record, None if record is None else _in_use(record)


def owner_alive(record: OpenRecord) -> bool:
    """Whether the open's owner is healthy: an agent's session and supervisor live, or
    the person's browser does."""
    if record.owner.kind == "person":
        return record.browser is not None and proc.alive(record.browser)
    return (record.owner.session_proc is not None and proc.alive(record.owner.session_proc)
            and record.supervisor is not None and proc.alive(record.supervisor))


def _in_use(record: OpenRecord) -> Refused | None:
    name = record.profile
    if record.phase in ("opening", "closing") and proc.alive(record.command):
        return Refused(BUSY, f"profile {name} is being {record.phase[:-3]}ed by pid "
                       f"{record.command.pid}", "try again once that command ends")
    if record.phase == "opening":
        return None
    if owner_alive(record):
        owner = ("the person" if record.owner.kind == "person"
                 else record.owner.comms or f"session {record.owner.session}")
        return Refused(BUSY, f"profile {name} is open by {owner}",
                       "it stays theirs until they close it")
    if (record.owner.kind == "agent" and record.browser is not None
            and proc.alive(record.browser)):
        return Refused(NEEDS_CLOSE, f"the session that opened profile {name} ended while "
                       f"its browser, pid {record.browser.pid}, still runs",
                       f"close it first: moxi browsers close {name}")
    return None


def end_recorded(record: OpenRecord) -> list[str]:
    """End each process `record` names (its supervisor, browser and display) whose
    identity still matches, and return their pids. Raises `Refused` when one outlives
    `CLEANUP_S`. Changes no record and writes no line."""
    procs = [one for one in (record.supervisor, record.browser,
                             record.display.proc if record.display else None)
             if one is not None and proc.alive(one)]
    for one in procs:
        proc.end_tree(one, grace_s=CLEANUP_S)
    deadline = time.monotonic() + CLEANUP_S
    while any(proc.alive(one) for one in procs) and time.monotonic() < deadline:
        time.sleep(0.05)
    left = [one for one in procs if proc.alive(one)]
    if left:
        raise Refused(LEFT_RUNNING, f"pid {left[0].pid} of profile {record.profile}'s "
                      f"open still runs after {CLEANUP_S:g} seconds",
                      f"end pid {left[0].pid} by hand, then try again")
    return [str(one.pid) for one in procs]


def _free_store(store: Path) -> list[str]:
    """Steps 3 and 4: refuse a store in use, and remove its stale lock links. Returns the
    names removed."""
    inspect = f"look at the processes using {store} and end the browser there by hand"
    users = owned.Processes(reads=(owned.argument_words, owned.cwd)).using([store])
    if users:
        raise Refused(BUSY, f"the store {store} is in use outside Moxi: {users[0]}", inspect)
    if _WINDOWS:
        _windows_lock(store, inspect)
        return []
    deadline = time.monotonic() + CLEANUP_S
    while True:
        target = _lock_target(store, inspect)
        if target is None:
            return []
        _lock_owner_ended(store, target, inspect)
        if _lock_target(store, inspect) == target:
            return _remove_links(store)
        if time.monotonic() >= deadline:
            raise Refused(UNCERTAIN, f"the lock of {store} kept changing while it was read",
                          inspect)


def _lock_target(store: Path, inspect: str) -> str | None:
    try:
        return os.readlink(store / SINGLETON_NAMES[0])
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise Refused(UNCERTAIN, f"{store / SINGLETON_NAMES[0]} can't be read as the "
                      f"browser's lock ({exc.strerror or exc})", inspect) from None


def _lock_owner_ended(store: Path, target: str, inspect: str) -> None:
    host, _, pid_text = target.rpartition("-")
    if not host or not pid_text.isdigit():
        raise Refused(UNCERTAIN, f"the lock of {store} names {target!r}, no host and pid",
                      inspect)
    if host != socket.gethostname():
        raise Refused(UNCERTAIN, f"the lock of {store} belongs to the computer {host!r}",
                      "a store is used on one computer: close the browser there, or "
                      "look at the lock by hand")
    pid = int(pid_text)
    found = proc.identity(pid)
    if found is None or not proc.alive(found):
        return
    words = proc.cmdline(pid)
    if words is None:
        raise Refused(UNCERTAIN, f"pid {pid}, which holds the lock of {store}, can't be "
                      "read", inspect)
    named = [part for word in words for part in (word, word.partition("=")[2])]
    users = owned.Processes(reads=(owned.open_files,)).using([store])
    if any(_under(path, store) for path in named) or any(
            one.startswith(f"pid {pid} ") for one in users):
        raise Refused(BUSY, f"pid {pid} holds the lock of {store} and uses the store",
                      inspect)


def _under(path: str, store: Path) -> bool:
    folded, root = os.path.normcase(path), os.path.normcase(str(store)).rstrip(os.sep)
    return folded == root or folded.startswith(root + os.sep)


def _remove_links(store: Path) -> list[str]:
    removed = []
    for entry in SINGLETON_NAMES:
        path = store / entry
        try:
            if not stat.S_ISLNK(os.lstat(path).st_mode):
                continue
            path.unlink()
        except FileNotFoundError:
            continue
        removed.append(entry)
    return removed


def _windows_lock(store: Path, inspect: str) -> None:
    path = store / WINDOWS_LOCKFILE
    error = _open_exclusive(path)
    if error in (0, ERROR_FILE_NOT_FOUND, ERROR_PATH_NOT_FOUND):
        return
    if error not in (ERROR_SHARING_VIOLATION, ERROR_ACCESS_DENIED):
        raise Refused(UNCERTAIN, f"{path} can't be opened to see whether a browser holds "
                      f"it (Windows error {error})", inspect)
    reads = (owned.argument_words, owned.cwd, owned.open_files)
    users = owned.Processes(reads=reads).using([store])
    if users:
        raise Refused(BUSY, f"the store {store} is in use: {users[0]}", inspect)
    raise Refused(UNCERTAIN, f"{path} is held open and no process found explains it",
                  inspect)


def _open_exclusive(path: Path) -> int:
    """Open `path` with no sharing at all and close it again: 0 when that worked, else
    the Windows error (`ERROR_SHARING_VIOLATION` while a browser holds it open)."""
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel32.CreateFileW
    create.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                       wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    create.restype = wintypes.HANDLE
    handle = create(str(path), _GENERIC_READ, 0, None, _OPEN_EXISTING, 0, None)
    if handle is None or handle == wintypes.HANDLE(-1).value:
        return ctypes.get_last_error() or ERROR_ACCESS_DENIED
    kernel32.CloseHandle(wintypes.HANDLE(handle))
    return 0


__all__ = [
    "AUDIT_MUTEX",
    "BUSY",
    "Busy",
    "CLEANUP_S",
    "ERROR_ACCESS_DENIED",
    "ERROR_FILE_NOT_FOUND",
    "ERROR_PATH_NOT_FOUND",
    "ERROR_SHARING_VIOLATION",
    "LEFT_RUNNING",
    "LOCKS_DIR",
    "MUTEX_TIMEOUT_S",
    "NEEDS_CLOSE",
    "OrderError",
    "Recovered",
    "Refused",
    "SINGLETON_NAMES",
    "UNCERTAIN",
    "WINDOWS_LOCKFILE",
    "audit_mutex",
    "end_recorded",
    "examine",
    "holding",
    "mutex_path",
    "new_generation",
    "owner_alive",
    "profile_mutex",
    "profile_mutexes",
    "publish",
    "read_open",
    "read_text",
    "record_path",
    "recover",
    "release",
]
