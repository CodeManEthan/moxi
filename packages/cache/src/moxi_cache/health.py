"""The watcher's health, the `HEALTH` target the doctor runs for cache's `watch` daemon.

The doctor runs it only while the watcher's unit is active, and gives it five seconds.
It reads the watcher's reading and the clock records, both local files, and asks the
supervisor for the unit's start time only when it needs one. The row is, in this order:

1. `fail` when `records.watching` says the watcher is not reading Claude's sessions
   (`not-reading`) or has stopped (`stopped`), worded as `moxi cache doctor` words its
   watcher line; the not-reading fix names the unit's log and, for a system where Claude
   Code isn't used, how to stop the watcher or turn it off;
2. `warn` when there is no reading and no record (`no-reading`) and the unit has been
   active for more than `FIRST_READING_S`; a watcher that just started has written none
   yet, and one whose start time can't be read is not judged;
3. among the live records (each seen within its own `stale_after`) whose session's
   process started at least `OLD_S` ago, when none has a clock: `fail` for two or more,
   `warn` for one, since one idle session that never sent a request is normal. A record
   has a clock when it holds a `last_request` and a `ttl`, the timer's own test; without
   one the timer starts no ask about that session;
4. `warn` when the reading names accounts whose live list could not be read
   (`unread`), each with why: their sessions' records stand still while the other
   accounts' are written;
5. `ok` otherwise, with the count of live records and of clocks.

`watcher_line` is the words of the first case and of `moxi cache doctor`'s watcher line,
so the two never differ; it ends with the accounts the fourth case names.
"""

from __future__ import annotations

import time
from collections.abc import Mapping, Sequence
from pathlib import Path

from moxi import times
from moxi.doctor import Row

from . import records

MODULE = "cache"
#: The watcher, as cache's announcement declares it among its `DAEMONS`.
WATCHER = "watch"
ROW_NAME = f"daemon {WATCHER} health"
#: A session whose process started at least this long ago has had time to send a request.
OLD_S = 30 * 60
#: A watcher active this long has ticked and written its reading.
FIRST_READING_S = 10 * 60
#: The restart of the watcher: by services where it runs the watcher, else by hand.
RESTART = ("moxi services restart cache/watch, or without services stop moxi cache watch "
           "and start it again")
#: The rest of the fix when the watcher can't list Claude's sessions: on a system with no
#: Claude Code it never can, so the row fails until the watcher stops.
NO_CLAUDE_CODE = ("where Claude Code isn't used the watcher has nothing to list: stop it "
                  "with moxi services stop cache/watch until the next login, or turn it "
                  "off for good with moxi uninstall cache")
#: The fix when an account's live list can't be read.
UNREAD_FIX = ("check the account's home in the core's accounts list (moxi config moxi) "
              "and that claude agents --json runs with its CLAUDE_CONFIG_DIR")


def load_records(records_dir: Path | None = None) -> list[dict]:
    """Every clock record in the records' directory that holds to the format."""
    records_dir = records.record_dir() if records_dir is None else records_dir
    found = []
    try:
        for path in records_dir.iterdir():
            if path.suffix == ".json":
                record = records.load(path)
                if record is not None:
                    found.append(record)
    except OSError:
        pass
    return found


def _when(t: float, now: float) -> str:
    """A shown time to the second, with its date when that is not today's."""
    return times.near(t, now=now, show_seconds=True)


def watcher_line(found: Sequence[dict], reading: Mapping | None, now: float,
                 records_dir: Path | None = None) -> str:
    """How the watcher stands and how its records stand. Each record is judged stale by
    its own `stale_after`, as the segment judges it. With the watcher's reading the line
    leads with `records.watching`'s outcome; without one it judges by the records alone."""
    words = _watcher_words(found, reading, now, records_dir)
    unread = unread_words(reading)
    return words if unread is None else f"{words}; {unread}"


def unread_words(reading: Mapping | None) -> str | None:
    """The accounts the reading names as unread, each with why; None when it names none."""
    unread = (reading or {}).get(records.UNREAD) or ()
    if not unread:
        return None
    named = "; ".join(f"account {entry['account']} ({entry['name']}): {entry['reason']}"
                      for entry in unread)
    return f"cannot list the live sessions of {named}"


def _watcher_words(found: Sequence[dict], reading: Mapping | None, now: float,
                   records_dir: Path | None) -> str:
    records_dir = records.record_dir() if records_dir is None else records_dir
    if reading is None:
        if not found:
            return (f"no clock records under {records_dir}: no watcher is running, so there "
                    "is no status line segment and no timer")
        return _records_words(found, records_dir, now, stopped=None)
    state = records.watching(reading, found, now)
    if state.outcome == records.FRESH:
        lead = None
    elif state.outcome == records.NOT_READING:
        lead = ("the watcher is running but "
                + (f"has not listed Claude's sessions since {_when(state.at, now)}"
                   if state.at is not None else "has never listed Claude's sessions")
                + "; its log says why")
    else:
        lead = f"the watcher stopped at {_when(state.last, now)}"
    if not found:
        if lead is None:
            return "the watcher is running; no live Claude Code session, so no clock record"
        return f"{lead}; no clock records under {records_dir}"
    words = _records_words(found, records_dir, now, stopped=state.outcome == records.STOPPED)
    return words if lead is None else f"{lead}; {words}"


def _records_words(found: Sequence[dict], records_dir, now: float, *,
                   stopped: bool | None) -> str:
    """How the records stand. `stopped` is whether the watcher stopped, by its reading,
    which the line has led with; None with no reading, when every judged record standing
    still is what says it stopped."""
    newest = max(r["seen_at"] for r in found)
    words = f"{len(found)} clock record(s) under {records_dir}, newest seen {now - newest:.0f}s ago"
    judged = [(r, records.thresholds(r)) for r in found]
    older = sum(1 for _, t in judged if t is None)
    stale = sum(1 for r, t in judged if t is not None and now - r["seen_at"] > t[1])
    every = stale and stale == len(found) - older
    notes = []
    if every and stopped is None:
        notes.append("the watcher has stopped, so the segment shows dim and no timer runs")
    elif every and stopped:
        notes.append("their segment shows dim and no timer runs")
    elif stale:
        notes.append(f"{stale} of them not rewritten within their own stale_after, so "
                     "their segment shows dim")
    if older:
        notes.append(f"{older} lack warn_before or stale_after (an older watcher wrote "
                     "them), so their segment shows nothing until the watcher rewrites them")
    return words + (": " + "; ".join(notes) if notes else "")


def has_clock(record: Mapping) -> bool:
    """Whether a record holds a clock the timer can count from: a `last_request` and a
    `ttl`, both numbers."""
    return all(isinstance(record.get(name), (int, float))
               and not isinstance(record.get(name), bool) for name in ("last_request", "ttl"))


def _live(record: Mapping, now: float) -> bool:
    found = records.thresholds(record)
    return found is not None and now - record["seen_at"] <= found[1]


def _old(record: Mapping, now: float) -> bool:
    started = record.get(records.PROCESS_STARTED)
    return (isinstance(started, (int, float)) and not isinstance(started, bool)
            and now - started >= OLD_S)


def _unit():
    """The watcher's unit state, or None when it can't be read."""
    from moxi import units

    try:
        return next((row for row in units.status(MODULE)
                     if row.name == WATCHER and row.kind == "daemon"), None)
    except Exception:  # noqa: BLE001 -- a health row reports; the supervisor's read is best effort
        return None


def _started(unit) -> float | None:
    """When the watcher's unit went active, or None when the supervisor doesn't say."""
    if unit is None or unit.state != "active":
        return None
    if unit.since is not None:
        return unit.since
    if unit.pid:
        from moxi import proc

        found = proc.identity(unit.pid)
        return found.started if found is not None else None
    return None


def check(now: float | None = None) -> Row:
    """The watcher's health row (see the module's docstring)."""
    now = time.time() if now is None else now
    found = load_records()
    reading = records.reading()
    state = records.watching(reading, found, now)
    if state.outcome == records.NOT_READING:
        unit = _unit()
        log = unit.log if unit is not None and unit.log else "moxi cache doctor"
        return Row(MODULE, ROW_NAME, "fail", watcher_line(found, reading, now),
                   f"{log}; {NO_CLAUDE_CODE}")
    if state.outcome == records.STOPPED:
        return Row(MODULE, ROW_NAME, "fail", watcher_line(found, reading, now), RESTART)
    if state.outcome == records.NO_READING:
        started = _started(_unit())
        if started is None:
            return Row(MODULE, ROW_NAME, "ok",
                       "the watcher has written no reading yet; its start time can't be "
                       "read, so it is not judged")
        age = now - started
        if age > FIRST_READING_S:
            return Row(MODULE, ROW_NAME, "warn",
                       f"the watcher has been active for {times.duration(age)} and has "
                       f"written no reading under {records.reading_path().parent}",
                       RESTART)
        return Row(MODULE, ROW_NAME, "ok",
                   f"the watcher started {times.duration(age)} ago and has written no "
                   "reading yet")
    live = [r for r in found if _live(r, now)]
    clocks = sum(1 for r in live if has_clock(r))
    old = [r for r in live if _old(r, now)]
    if old and not any(has_clock(r) for r in old):
        codes = sorted({r["code"] or r["kind"] for r in old})
        sessions = ", ".join(sorted(r["session"] for r in old))
        detail = (f"{len(old)} live session(s) started {OLD_S // 60} minutes ago or more "
                  f"and none has a clock ({', '.join(codes)}), so the timer asks nothing "
                  f"about them: {sessions}")
        return Row(MODULE, ROW_NAME, "fail" if len(old) >= 2 else "warn", detail,
                   f"moxi cache read {min(r['session'] for r in old)}")
    unread = unread_words(reading)
    if unread is not None:
        return Row(MODULE, ROW_NAME, "warn",
                   f"{unread}; their records stand still while the other accounts' are "
                   "written", UNREAD_FIX)
    return Row(MODULE, ROW_NAME, "ok",
               f"{len(live)} live clock record(s), {clocks} with a clock")


__all__ = [
    "FIRST_READING_S",
    "MODULE",
    "NO_CLAUDE_CODE",
    "OLD_S",
    "RESTART",
    "ROW_NAME",
    "UNREAD_FIX",
    "WATCHER",
    "check",
    "has_clock",
    "load_records",
    "unread_words",
    "watcher_line",
]
