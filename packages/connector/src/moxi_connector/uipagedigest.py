"""The page server's digest of the call log: each day file read once, then only what was
appended.

The call log (`calllog`) is a file per UTC day, `RETAIN_DAYS` kept. A `Digest` keeps, per
file, its identity (device and file number), the offset read so far, and what the page's
reads need of the rows before that offset:

- `calls`: each granted tool call's time and the offset of its line, which `lines` reads
  again for `/api/calls`;
- `errors`: the `request` ids of the `tool-error` rows;
- `minutes` and `hours`: counts of the rows without a grant, by class and minute; a
  per-minute `summary` adds its count at the minute of its `since`, an hourly one at the
  hour of its `since` and to no minute;
- `events`: the sign-in events (`EVENTS`), each with its time and fields;
- `checks`: the newest `check` row of each `url`, and `unsigned_refused`, the times of
  the checks whose call without a sign-in was refused (401).

**Each file is read once, then only what was appended, and no file is held open between
reads.** Today's and yesterday's UTC files open on every refresh. An older file opens
when it is new to the digest or its listed size or modification time changes. Each
open file closes before the refresh returns, so Windows can prune it. A line counts
once it ends in LF, so a row being written is read whole next time; a line that isn't
a JSON object is skipped. An opened file that shrank or was replaced (another identity)
is read again from the start. A gone file is dropped.

The class of a row without a grant is the one the log collapses it under
(`<route>-<status>`, or `<route>-<status>-<why>` for a token of a grant the file holds,
refused for `why`; `register` for a registration), so a row written whole and the
summary that counts the rest of its minute add up.
"""

from __future__ import annotations

import datetime as _dt
import json
import os
import threading
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from moxi import times

from . import calllog

#: The sign-in events the digest keeps, with their fields.
EVENTS = frozenset({
    "code-burned", "code-minted", "code-miss", "code-redeemed", "grant-dropped",
    "grant-stale", "key-minted", "refresh", "refresh-reuse", "register", "revoke", "token",
})
#: The status of a check's call without a sign-in that was refused.
REFUSED = 401
#: Bytes read from a file at a time.
CHUNK = 1024 * 1024


def epoch(at: Any) -> float | None:
    """A row's `at` (UTC, ISO 8601) as seconds since the epoch, or None."""
    if not isinstance(at, str):
        return None
    try:
        when = _dt.datetime.fromisoformat(at)
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=_dt.UTC)
    return when.timestamp()


def row_class(row: dict[str, Any]) -> str | None:
    """The class a row without a grant collapses under, or None for a row the log never
    collapses (a granted call, an event other than a registration, a summary)."""
    kind = row.get("kind")
    if kind == "register":
        return "register"
    if kind != "request" or row.get("grant") is not None:
        return None
    why = row.get("refused_why")
    out = f"{row.get('route')}-{row.get('status') or 0}"
    return f"{out}-{why}" if why else out


@dataclass
class Day:
    """What the digest holds of one day file, `name` (`YYYY-MM-DD`, UTC)."""

    name: str
    identity: tuple[int, int] | None = None
    offset: int = 0
    calls: list[tuple[float, int]] = field(default_factory=list)
    errors: set[str] = field(default_factory=set)
    minutes: Counter = field(default_factory=Counter)
    hours: Counter = field(default_factory=Counter)
    events: list[tuple[float, dict[str, Any]]] = field(default_factory=list)
    checks: dict[str, tuple[float, dict[str, Any]]] = field(default_factory=dict)
    unsigned_refused: list[float] = field(default_factory=list)
    #: The file's size and modification time at its last open.
    file_stamp: tuple[int, int] | None = None

    def take(self, line: bytes, at: int) -> None:
        """Add the row of `line`, whose first byte is at offset `at`."""
        try:
            row = json.loads(line)
        except ValueError:
            return
        if not isinstance(row, dict):
            return
        t = epoch(row.get("at"))
        if t is None:
            return
        kind = row.get("kind")
        if kind == "request":
            if row.get("grant") is not None:
                if row.get("tool") is not None:
                    self.calls.append((t, at))
                return
        elif kind == "tool-error":
            if isinstance(row.get("request"), str):
                self.errors.add(row["request"])
            return
        elif kind == "summary":
            self._summary(row)
            return
        elif kind == "check":
            self._check(t, row)
            return
        if kind in EVENTS:
            self.events.append((t, row))
        name = row_class(row)
        if name is not None:
            self.minutes[(name, int(t // 60))] += 1

    def _summary(self, row: dict[str, Any]) -> None:
        since = epoch(row.get("since"))
        count = row.get("count")
        name = row.get("class")
        if since is None or not isinstance(name, str) or not isinstance(count, int):
            return
        if row.get("per") == "hour":
            self.hours[(name, int(since // 3600) * 3600)] += count
        else:
            self.minutes[(name, int(since // 60))] += count

    def _check(self, t: float, row: dict[str, Any]) -> None:
        url = row.get("url")
        if isinstance(url, str):
            had = self.checks.get(url)
            if had is None or had[0] <= t:
                self.checks[url] = (t, row)
        if row.get("unsigned_status") == REFUSED:
            self.unsigned_refused.append(t)


def _identity(stat: os.stat_result) -> tuple[int, int]:
    return (stat.st_dev, stat.st_ino)


class Digest:
    """The digest of the call log's day files in `log_dir` (`calllog.calls_dir()`)."""

    def __init__(self, log_dir: str | os.PathLike | None = None):
        self.dir = Path(log_dir) if log_dir is not None else calllog.calls_dir()
        self.days: dict[str, Day] = {}
        self._lock = threading.Lock()

    def refresh(self, *, reread: str | None = None) -> dict[str, Day]:
        """Read what each day file gained since the last read; drop the files that are
        gone. Reopen `reread` even if its listing is unchanged. Gives the days by name,
        oldest first."""
        with self._lock:
            try:
                with os.scandir(self.dir) as entries:
                    files = sorted((entry for entry in entries if entry.name.endswith(".jsonl")
                                    and calllog.is_day(entry.name[:-6])), key=lambda e: e.name)
            except OSError:
                files = []
            yesterday = calllog.day(time.time() - 86_400)
            kept = {}
            for entry in files:
                name = entry.name[:-6]
                day = self.days.get(name)
                if day is not None and name < yesterday and name != reread:
                    try:
                        stat = entry.stat()
                    except OSError:
                        pass
                    else:
                        if day.file_stamp == (stat.st_size, stat.st_mtime_ns):
                            kept[name] = day
                            continue
                day = self._read(day or Day(name))
                if day is not None:
                    kept[name] = day
            self.days = kept
            return dict(kept)

    def _path(self, name: str) -> Path:
        return self.dir / f"{name}.jsonl"

    def _read(self, day: Day) -> Day | None:
        try:
            handle = self._path(day.name).open("rb")
        except OSError:
            return None
        with handle:
            stat = os.fstat(handle.fileno())
            if day.identity != _identity(stat) or stat.st_size < day.offset:
                day = Day(day.name, identity=_identity(stat))
            day.file_stamp = (stat.st_size, stat.st_mtime_ns)
            if stat.st_size == day.offset:
                return day
            handle.seek(day.offset)
            at = day.offset
            rest = b""
            while True:
                chunk = handle.read(CHUNK)
                if not chunk:
                    break
                chunk = rest + chunk
                start = 0
                while True:
                    end = chunk.find(b"\n", start)
                    if end < 0:
                        break
                    day.take(chunk[start:end], at + start)
                    start = end + 1
                at += start
                rest = chunk[start:]
            day.offset = at
        return day

    def lines(self, day: Day, offsets: list[int]) -> list[dict[str, Any]] | None:
        """The rows at `offsets` of `day`'s file, a row that no longer reads as an object
        left out; None when the file is gone or is another file now."""
        out: list[dict[str, Any]] = []
        try:
            handle = self._path(day.name).open("rb")
        except OSError:
            return None
        with handle:
            if _identity(os.fstat(handle.fileno())) != day.identity:
                return None
            for offset in offsets:
                handle.seek(offset)
                try:
                    row = json.loads(handle.readline())
                except ValueError:
                    continue
                if isinstance(row, dict):
                    out.append(row)
        return out


#: `bounds`' zone when none is given: the shown zone, read then.
SHOWN = object()


def bounds(day: str, zone: Any = SHOWN) -> tuple[float, float]:
    """The start and end of `day` (`YYYY-MM-DD`) in `zone`, a `tzinfo` or None for the
    machine's own (by default the shown zone, `moxi.times.zone()`), in seconds since the
    epoch; the end is the next day's start."""
    first = _dt.date.fromisoformat(day)
    after = first + _dt.timedelta(days=1)
    if zone is SHOWN:
        zone = times.zone()
    if zone is None:
        return (time.mktime((first.year, first.month, first.day, 0, 0, 0, 0, 0, -1)),
                time.mktime((after.year, after.month, after.day, 0, 0, 0, 0, 0, -1)))
    return (_dt.datetime(first.year, first.month, first.day, tzinfo=zone).timestamp(),
            _dt.datetime(after.year, after.month, after.day, tzinfo=zone).timestamp())


def files_of(start: float, end: float) -> list[str]:
    """The names of the UTC day files that hold some of `[start, end)`."""
    first = calllog.day(start)
    last = calllog.day(end - 1)
    out = []
    when = _dt.date.fromisoformat(first)
    while when.isoformat() <= last:
        out.append(when.isoformat())
        when += _dt.timedelta(days=1)
    return out


_shared: Digest | None = None
_shared_lock = threading.Lock()


def shared() -> Digest:
    """The page server's one digest of the call log, made at its first use."""
    global _shared
    with _shared_lock:
        if _shared is None or _shared.dir != calllog.calls_dir():
            _shared = Digest()
        return _shared


__all__ = ["CHUNK", "Day", "Digest", "EVENTS", "REFUSED", "SHOWN", "bounds", "epoch", "files_of",
           "row_class", "shared"]
