"""The sizes of the last real start, which the start count (`startcost`) reads for an
entry that gives no preview: a module's `start` rows with no entry in the preview group,
and a run entry.

At the end of each start that asks the start list (`listeners`), turns records, for the
harness and each entry that answered, how many characters its answer had before any cut,
how many of them were kept text, the time and the session's launch directory. An entry
that answered nothing is recorded as 0; one that raised or was late keeps the record it
had. An entry whose text the launch went without was still asked, so it is recorded too.
No text is ever recorded: only those numbers, the time and the directory.

The record is one JSON file in turns' state directory, `start-sizes.json`:

    {"harnesses": {"claude": {"comms": {"chars": 812, "kept_chars": 0,
                                        "at": 1767000000.0, "cwd": "/home/you/x"}}}}

It is replaced whole under its lock file, `start-sizes.json.lock`. Two starts that write
at once both land: each entry keeps the later of its two records. Entries that are no
longer on the start list are dropped at each write.

A record never slows, breaks or fails a start: it is written on a daemon thread once the
start's answer is ready, waits at most `LOCK_WAIT_S` for the lock, and on any failure the
start goes on without it, logged once per process. A fork's start asks no entry and
records nothing. A file that cannot be read, or has another shape, reads as no record.

Imports nothing beyond the standard library at load; the core's files and paths are
imported in the writing thread.
"""

from __future__ import annotations

import json
import logging
import math
import threading
import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger("moxi.turns.start_sizes")

#: The record's file, in turns' state directory.
FILE = "start-sizes.json"
#: The most a write waits for the record's lock, in seconds.
LOCK_WAIT_S = 1.0
#: The most of the file a read takes, in bytes; a longer file reads as no record.
READ_MAX_BYTES = 1 << 20

#: Threads of this process queue for the lock file with this lock first: the core's lock
#: is not shared between threads of one process.
_gate = threading.Lock()
#: Whether a failed write was logged: once per process.
_said_failed = False
#: The writes still running, so a caller can wait for them (`wait_written`).
_writing: set[threading.Thread] = set()
_writing_lock = threading.Lock()


@dataclass(frozen=True)
class Size:
    """One entry's record: its characters before any cut, how many were kept text, when
    the start was (`time.time()` seconds) and its launch directory (None when it had
    none)."""

    chars: int
    kept_chars: int
    at: float
    cwd: str | None


def store_path(env: Mapping[str, str] | None = None) -> Path:
    """`STATE/turns/start-sizes.json`."""
    from moxi.paths import Layout

    from .config import MODULE

    return Layout(MODULE).state_dir(env) / FILE


def read(harness: str, env: Mapping[str, str] | None = None) -> dict[str, Size]:
    """The last recorded size of each entry for `harness`, from the record that `env`
    places (this process's environment when None). Empty when there is no record, or it
    cannot be read or has another shape. Writes nothing; never raises."""
    try:
        path = store_path(env)
        with open(path, "rb") as fh:
            data = fh.read(READ_MAX_BYTES + 1)
    except Exception:  # noqa: BLE001 - a record that cannot be read is no record
        return {}
    if len(data) > READ_MAX_BYTES:
        return {}
    found = _parsed(data)
    if found is None:
        return {}
    return {entry: Size(r["chars"], r["kept_chars"], r["at"], r["cwd"])
            for entry, r in found.get(harness, {}).items()}


def _parsed(data: bytes | None) -> dict[str, dict[str, dict]] | None:
    """The record's harnesses, each its entries' records, or None for bytes of another
    shape."""
    if data is None:
        return None
    try:
        found = json.loads(data.decode("utf-8"))
    except (ValueError, RecursionError):
        return None
    if not isinstance(found, dict) or not isinstance(found.get("harnesses"), dict):
        return None
    out: dict[str, dict[str, dict]] = {}
    for harness, entries in found["harnesses"].items():
        if not isinstance(entries, dict):
            return None
        for entry, record in entries.items():
            if not _well_formed(record):
                return None
        out[harness] = entries
    return out


def _well_formed(record: object) -> bool:
    if not isinstance(record, dict):
        return False
    chars, kept_chars, at, cwd = (record.get(key) for key in ("chars", "kept_chars", "at",
                                                               "cwd"))
    whole = all(isinstance(n, int) and not isinstance(n, bool) and n >= 0
                for n in (chars, kept_chars))
    return (whole and kept_chars <= chars
            and isinstance(at, (int, float)) and not isinstance(at, bool)
            and math.isfinite(at) and (cwd is None or isinstance(cwd, str)))


def record_later(harness: str, cwd: str | None, sizes: Mapping[str, tuple[int, int]],
                 listed: Iterable[str]) -> threading.Thread | None:
    """Record a start's `sizes`, `{entry: (characters before any cut, kept ones)}`, for
    `harness` and the launch directory `cwd`, on a daemon thread, and drop the entries
    not in `listed` (the start list). The file is the one this process's environment
    places. Returns the thread, or None when it could not start. Never raises."""
    try:
        path = store_path()
        at = time.time()
        records = {entry: (int(chars), int(kept_chars))
                   for entry, (chars, kept_chars) in sizes.items()}
        thread = threading.Thread(target=_write,
                                  args=(path, harness, cwd, records, tuple(listed), at),
                                  name="turns-start-sizes", daemon=True)
        # Listed once it runs, so `wait_written` never joins one that hasn't started; its
        # end takes the same lock, so it can't leave the list before it is on it.
        with _writing_lock:
            thread.start()
            _writing.add(thread)
    except Exception as exc:  # noqa: BLE001 - a record never fails a start
        _failed(exc)
        return None
    return thread


def wait_written(timeout_s: float) -> bool:
    """Wait up to `timeout_s` for the writes this process has started; True when none is
    still running."""
    deadline = time.monotonic() + max(0.0, timeout_s)
    with _writing_lock:
        threads = list(_writing)
    for thread in threads:
        thread.join(max(0.0, deadline - time.monotonic()))
    with _writing_lock:
        return not any(t.is_alive() for t in _writing)


def _write(path: Path, harness: str, cwd: str | None, records: dict[str, tuple[int, int]],
           listed: tuple[str, ...], at: float) -> None:
    try:
        from moxi import files

        deadline = time.monotonic() + LOCK_WAIT_S
        if not _gate.acquire(timeout=LOCK_WAIT_S):
            raise TimeoutError(f"another write held {path.name} past {LOCK_WAIT_S} s")
        try:
            lock_path = path.with_name(path.name + ".lock")
            path.parent.mkdir(parents=True, exist_ok=True)
            with files.lock(lock_path, timeout_s=max(0.0, deadline - time.monotonic())):
                try:
                    old = path.read_bytes()
                except FileNotFoundError:
                    old = None
                files.atomic_write(path, _merged(old, harness, cwd, records, listed, at))
        finally:
            _gate.release()
    except Exception as exc:  # noqa: BLE001 - a record never fails a start
        _failed(exc)
    finally:
        with _writing_lock:
            _writing.discard(threading.current_thread())


def _merged(old: bytes | None, harness: str, cwd: str | None,
            records: Mapping[str, tuple[int, int]], listed: Iterable[str],
            at: float) -> bytes:
    """The record's new bytes: `old` (none when it has another shape) with each entry of
    `records` for `harness` unless `old` holds a later one, and with no entry that is
    not in `listed`."""
    on_list = set(listed)
    harnesses = {
        name: {entry: record for entry, record in entries.items() if entry in on_list}
        for name, entries in (_parsed(old) or {}).items()}
    mine = harnesses.setdefault(harness, {})
    for entry, (chars, kept_chars) in records.items():
        if entry not in on_list:
            continue
        before = mine.get(entry)
        if before is not None and before["at"] > at:
            continue
        mine[entry] = {"chars": chars, "kept_chars": kept_chars, "at": at, "cwd": cwd}
    harnesses = {name: entries for name, entries in harnesses.items() if entries}
    return (json.dumps({"harnesses": harnesses}, sort_keys=True, indent=1) + "\n").encode()


def _failed(exc: BaseException) -> None:
    global _said_failed
    if not _said_failed:
        _said_failed = True
        log.warning("turns could not record this start's sizes (%s: %s); the start count "
                    "goes without them", type(exc).__name__, exc)


__all__ = ["FILE", "LOCK_WAIT_S", "Size", "read", "record_later", "store_path",
           "wait_written"]
