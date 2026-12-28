"""`refresh_usage`'s answer: where usage stands now on this machine, built from usage's own
functions and nothing else.

The structured value is for an agent to parse: every time in it is ISO 8601 UTC ending in
`Z`, every duration whole seconds in a field whose name ends in _s, every amount US
dollars in a field whose name ends in _usd. A time or day the text shows has a field
beside it, its name ending in _shown, that gives it as `moxi.times` shows it (`Shown`).
Every string in it is a fixed word of this module, a value it formats, or an id that
matches its pattern (`LIMIT_ID`, `SESSION_ID`), but the zone's name and a session's name
and folder; no text of usage's reasons or notes, no exception, path or model id reaches
it. A session's name and folder are text from records: each goes out only through
secrets' chat redaction, the name with each local path in it cut to its last part and
the folder cut to its last part, the cut run between the redaction's two passes, as
sessions' `list_sessions` sends them. The zone's name is the
zone the text's times are in, as `zone_name` gives it: an IANA key, or the name the zone
gives itself. When the caller names no zone it is the zone Moxi shows times in by
default, the core's (`machine_zone`), by its IANA name; only where the core has no name
for the machine's zone, just a fixed offset, is it the machine's own as the system names
it.

* `limits_part(env, now, tz=...)` gives one row per plan window from
  `limits.limits(pull=False)`, which never asks a harness for a new reading. A row's
  state is usage's own (`windows.row_state`); its `why` is worked out from the row's
  data and the fixed not-reported reason. Its times are shown in the zone `tz` names.
* `today_part(env, now, tz=..., pass_step=...)` gives today's estimated cost from the
  `daily` report over the index as it is, the day cut in the zone `tz` names (the
  machine's own when None, as `reports` cuts days), with the index's state and age. A
  pass step, when one is given, runs before the read and names what it did; with none,
  `pass` is `not-needed` for an index brought up to date in the last `STALE_S` seconds,
  else `not-run`. On an index an older usage wrote no pass runs and `pass` is
  `old-version`, so the call log names why.
* `pass_step(env, now, lock=..., run=...)` is the tool's pass step: on an index whose
  last pass is more than `STALE_S` seconds old it takes `lock` without blocking and
  calls `run(env)`, `run_pass` with the call's deadline, which runs usage's index pass
  from this machine's harness files in one child process (`child`), never in this one,
  and holds `lock` until that child has ended. A pass that can't start because one is
  already running, in another thread or another process, is `busy`, never `failed`. A
  pass its deadline cuts keeps what it wrote and leaves the last-pass time, and is
  `cut`. It never asks a harness for a new reading.
* `run_pass(env, deadline=..., ...)` starts the child from this Python (`sys.executable`,
  no shell) with `env`, waits for it until `GRACE_S` seconds past `deadline`, and says
  what the pass did: a child that ended by then by its one outcome line; one still
  running is ended (terminated, then killed `KILL_S` seconds later) and is `cut`, and its
  warning ends with the last step line the child wrote to its standard error and the
  child's age at its first step line, or says the child wrote none, which means it never
  reached its `main`; one that
  ended with no outcome line, or couldn't start, is `failed`. It reaps the child in every
  case before it returns.
* `machine_zone()` is the zone used when the caller names none: the core's
  (`moxi.times.read()`), from the time settings, the run or the machine, as a
  `ZoneInfo`, so a time past a daylight-saving change gets that day's offset. It is None,
  the machine's own as the system gives it, where the core fell back to a fixed offset.
* `Shown(now, tz)` writes a time or a day as the text shows it, when the value is
  built: through `moxi.times` (`near`, `date`), in the clock the time settings give, in
  the zone `tz` names, the shown zone when None. A moment in a named zone is handed to
  `moxi.times` as the moment the shown zone reads at the same wall time, so a wall time
  the shown zone skips (a spring-forward gap) shows as the time after the gap.
* `text(value)` writes the text part, to be read aloud, from the structured value alone.
  Its `utc_offset`, `own_zone` and `history_days` fields and each _shown field carry
  every fact the render needs, so the text doesn't change with the settings or the wall
  clock after the value is built. Its first line names the zone and today's offset. A
  percent and an age are rounded down, so it never says more is used than is.
* `sessions_part(env, day, tz=..., redaction=...)` gives today's `SESSIONS_MAX`
  dearest sessions from the `sessions` report, rows whose id doesn't match `SESSION_ID`
  left out first. `redaction()` opens the chat redaction for the call
  (`open_redaction`, by default); when it can't, no session is read and the part is
  off, `redaction-off`, while the rest of the answer still goes out.
* `build(env, now=..., tz=..., pass_step=..., redaction=...)` reads usage's config
  first, so a config it can't read raises `moxi.config.ConfigError` before anything is
  read, then gives the `Answer`: the structured value under `OUTPUT` and its text. The
  value's top level names the zone `tz` names (`machine_zone`'s when None, which then
  cuts today's day and the sessions' too), `zone` and `utc_offset`, whether it is the
  zone Moxi shows times in by default (no zone was handed in), and the configured history
  in days, so a reader of the value alone can repeat its text.
"""

from __future__ import annotations

import datetime as dt
import logging
import math
import re
import subprocess
import sys
import threading
import time
import zoneinfo
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from moxi import times
from moxi.config import ConfigError
from moxi.store import StoreTooNew

from .. import claude_limits
from .. import harnesses as harnesses_mod
from .. import index as index_mod
from .. import limits as limits_mod
from .. import reports, store
from .. import settings as settings_mod
from ..windows import (CLAUDE, CODEX, GROK, FIVE_HOUR, FRESH, LABELS, MAIN_LIMIT, RESET,
                       SEVEN_DAY, row_state)

log = logging.getLogger("moxi.usage.connector")

HARNESSES = harnesses_mod.LIMITS
#: The harnesses a session row names; any other is `OTHER_HARNESS`.
SESSION_HARNESSES = harnesses_mod.SESSIONS
OTHER_HARNESS = "other"
#: A session id that goes out; a row with any other is left out.
SESSION_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
#: The most session rows an answer gives.
SESSIONS_MAX = 3
#: The most of a folder's last part that goes out, in UTF-8 bytes.
WORK_DIR_MAX_BYTES = 255
#: The secrets interface the chat redaction is reached through.
SECRETS_INTERFACE = 1
#: A limit id that goes out as it is; any other is `OTHER_LIMIT`.
LIMIT_ID = re.compile(r"[a-z0-9_]{1,32}")
OTHER_LIMIT = "other"
#: Seconds past which a reading is stale.
STALE_S = 600

#: Why a row is not fresh.
WHY_RESET = "reset"
WHY_RESET_NO_TIME = "reset-no-time"
WHY_NOT_REPORTED = "not-reported"
WHY_NO_READING = "no-reading"
WHY_NO_TURNS = "no-turns"
WHY_NO_PERCENT = "no-percent"
WHY_NO_WINDOW = "no-window"
WHYS = (
    WHY_NO_PERCENT,
    WHY_NO_READING,
    WHY_NO_TURNS,
    WHY_NO_WINDOW,
    WHY_NOT_REPORTED,
    WHY_RESET,
    WHY_RESET_NO_TIME,
)

#: Why a part could not be read.
TOO_NEW = "too-new"
READ_FAILED = "read-failed"

#: The index's states.
INDEX_OK = "ok"
INDEX_NONE = "none"
INDEX_OLD = "old-version"
INDEX_STATES = (INDEX_OK, INDEX_NONE, INDEX_OLD, TOO_NEW, READ_FAILED)
#: What the pass step did.
PASS_RAN = "ran"
PASS_CUT = "cut"
PASS_BUSY = "busy"
PASS_NOT_NEEDED = "not-needed"
PASS_NOT_RUN = "not-run"
PASS_OLD_VERSION = "old-version"
PASS_FAILED = "failed"
PASSES = (PASS_RAN, PASS_CUT, PASS_BUSY, PASS_NOT_NEEDED, PASS_NOT_RUN, PASS_OLD_VERSION,
          PASS_FAILED)
#: The lines the pass's child may print, each its outcome.
CHILD_LINES = (PASS_RAN, PASS_CUT, PASS_BUSY, PASS_FAILED)
#: The module the pass's child runs.
CHILD = "moxi_usage.connector.child"
#: Seconds past the deadline the child is waited for before it is ended.
GRACE_S = 2.0
#: Seconds a child is given to end after it is told to, before it is killed.
KILL_S = 1.0
#: The most of a failed child's standard error that goes to the log, its end kept.
CHILD_ERROR_LOGGED_CHARS = 4000
#: Why the sessions part is off: the chat redaction can't run, the index isn't readable
#: (`today.index.state` says why), or the sessions report raised.
REDACTION_OFF = "redaction-off"
INDEX_OFF = "index-off"
SESSIONS_OFFS = (REDACTION_OFF, INDEX_OFF, READ_FAILED)


_TIME = {"type": ["string", "null"], "pattern": r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$"}
_SECONDS = {"type": ["integer", "null"], "minimum": 0}
_COUNT = {"type": ["integer", "null"], "minimum": 0}
#: A time as the text shows it (`Shown`), null where its time is.
_SHOWN = {"type": ["string", "null"], "minLength": 1}

#: The structured value's schema.
OUTPUT: dict[str, Any] = {
    "type": "object",
    "properties": {
        "now": {**_TIME, "type": "string"},
        "zone": {"type": "string", "minLength": 1},
        "utc_offset": {"type": "string", "pattern": r"^[+-]\d{2}:\d{2}$"},
        "own_zone": {"type": "boolean"},
        "history_days": {"type": "integer", "minimum": 1},
        "harness_names": {"type": "object", "additionalProperties": {
            "type": "string", "minLength": 1}},
        "limits": {"type": ["array", "null"], "items": {
            "type": "object",
            "properties": {
                "harness": {"type": "string", "enum": list(HARNESSES)},
                "limit": {"type": "string", "pattern": r"^[a-z0-9_]{1,32}$"},
                "window": {"type": ["string", "null"], "pattern": r"^(5h|7d|\d+m)$"},
                "window_minutes": {"type": ["integer", "null"], "minimum": 1},
                "state": {"type": "string", "enum": ["fresh", "reset", "unavailable"]},
                "why": {"enum": [None, *WHYS]},
                "used_percent": {"type": ["number", "null"]},
                "resets_at": _TIME, "resets_in_s": _SECONDS,
                "full_at": _TIME, "full_in_s": _SECONDS,
                "read_at": _TIME, "read_age_s": _SECONDS,
                "resets_at_shown": _SHOWN, "full_at_shown": _SHOWN,
                "read_at_shown": _SHOWN,
                "stale": {"type": "boolean"},
            },
            "required": ["harness", "limit", "window", "window_minutes", "state", "why",
                         "used_percent", "resets_at", "resets_in_s", "full_at",
                         "full_in_s", "read_at", "read_age_s", "resets_at_shown",
                         "full_at_shown", "read_at_shown", "stale"],
            "additionalProperties": False,
        }},
        "limits_off": {"enum": [None, TOO_NEW, READ_FAILED]},
        "sessions": {"type": ["array", "null"], "maxItems": SESSIONS_MAX, "items": {
            "type": "object",
            "properties": {
                "harness": {"type": "string",
                            "enum": [*SESSION_HARNESSES, OTHER_HARNESS]},
                "session": {"type": "string", "pattern": r"^[A-Za-z0-9_-]{1,64}$"},
                "name": {"type": ["string", "null"]},
                "folder": {"type": ["string", "null"]},
                "cost_usd": {"type": "number"},
                "complete": {"type": "boolean"},
                "requests": {"type": "integer", "minimum": 0},
                "first_at": _TIME, "last_at": _TIME,
            },
            "required": ["harness", "session", "name", "folder", "cost_usd", "complete",
                         "requests", "first_at", "last_at"],
            "additionalProperties": False,
        }},
        "sessions_off": {"enum": [None, *SESSIONS_OFFS]},
        "today": {
            "type": "object",
            "properties": {
                "day": {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}$"},
                "day_shown": {"type": "string", "minLength": 1},
                "utc_offset": {"type": "string", "pattern": r"^[+-]\d{2}:\d{2}$"},
                "starts_at": {**_TIME, "type": "string"},
                "ends_at": {**_TIME, "type": "string"},
                "cost_usd": {"type": ["number", "null"]},
                "complete": {"type": ["boolean", "null"]},
                "unpriced_tokens": _COUNT,
                "requests": _COUNT,
                "index": {
                    "type": "object",
                    "properties": {
                        "state": {"type": "string", "enum": list(INDEX_STATES)},
                        "last_pass_at": _TIME,
                        "age_s": _SECONDS,
                        "pass": {"type": "string", "enum": list(PASSES)},
                    },
                    "required": ["state", "last_pass_at", "age_s", "pass"],
                    "additionalProperties": False,
                },
            },
            "required": ["day", "day_shown", "utc_offset", "starts_at", "ends_at",
                         "cost_usd", "complete", "unpriced_tokens", "requests", "index"],
            "additionalProperties": False,
        },
    },
    "required": ["now", "zone", "utc_offset", "own_zone", "history_days",
                 "harness_names", "limits",
                 "limits_off", "today", "sessions", "sessions_off"],
}


# --- values as they go out ------------------------------------------------------------

def number(value: Any) -> float | None:
    """A finite number as a float, else None. A bool is not a number."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if math.isfinite(value) else None


def utc(epoch: Any) -> str | None:
    """Epoch seconds as ISO 8601 UTC to the whole second, ending in `Z`; None for
    anything that is not a time."""
    value = number(epoch)
    if value is None:
        return None
    try:
        return dt.datetime.fromtimestamp(math.floor(value), dt.UTC).strftime(
            "%Y-%m-%dT%H:%M:%SZ")
    except (OverflowError, OSError, ValueError):
        return None


def whole_s(span: float) -> int:
    """A span in whole seconds, rounded down, never below 0."""
    return max(math.floor(span), 0)


def money(value: float) -> float:
    """US dollars to the cent."""
    return round(value, 2)


def offset_text(offset: dt.timedelta | None) -> str:
    """A UTC offset as `+02:00`."""
    total = 0 if offset is None else int(offset.total_seconds())
    sign = "-" if total < 0 else "+"
    total = abs(total)
    return f"{sign}{total // 3600:02d}:{total % 3600 // 60:02d}"


def machine_zone() -> dt.tzinfo | None:
    """The zone Moxi shows times in when none is named, as the core resolves it
    (`moxi.times.read()`): a `ZoneInfo` under the IANA name the time settings, the run or
    the machine give. None when the core fell back to a fixed offset because the machine
    names no zone, or the name doesn't load; then the machine's own zone is used, as the
    system gives it."""
    shown = times.read()
    if shown.zone_source == times.FALLBACK:
        return None
    try:
        return zoneinfo.ZoneInfo(shown.zone_name)
    except (zoneinfo.ZoneInfoNotFoundError, ValueError):
        return None


def local_moment(now: float, tz: dt.tzinfo | None) -> dt.datetime:
    """`now` as an aware time in the zone `tz` names, the machine's own when None."""
    if tz is None:
        return dt.datetime.fromtimestamp(now).astimezone()
    return dt.datetime.fromtimestamp(now, tz)


def zone_name(moment: dt.datetime) -> str:
    """The name of `moment`'s zone: its IANA key when the zone has one (a `ZoneInfo`),
    else the name `tzname()` gives, else its offset as `UTC+02:00`."""
    key = getattr(moment.tzinfo, "key", None)
    if isinstance(key, str) and key:
        return key
    return moment.tzname() or f"UTC{offset_text(moment.utcoffset())}"


class Shown:
    """The times and days of one answer as its text shows them, written when the value
    is built (module doc): through `moxi.times`, in the clock the time settings give, in
    the zone `tz` names, the shown zone when None. "Today" is `now`'s day in that zone."""

    def __init__(self, now: float, tz: dt.tzinfo | None = None):
        self.tz = tz
        self.now = self._carried(now)

    def _carried(self, epoch: float) -> float:
        """`epoch` as the moment whose wall time in the shown zone is `epoch`'s in `tz`."""
        if self.tz is None:
            return epoch
        try:
            wall = dt.datetime.fromtimestamp(epoch, self.tz).replace(tzinfo=None)
            return times.read_local(wall.isoformat(timespec="seconds"))
        except (OverflowError, OSError, ValueError):
            return epoch

    def __call__(self, epoch: Any) -> str | None:
        """A time: its time of day on today's day, else led by its date (`times.near`);
        None for anything `utc` doesn't take as a time."""
        if utc(epoch) is None:
            return None
        return times.near(self._carried(math.floor(number(epoch))), now=self.now)

    def day(self, day: dt.date) -> str:
        """A day with no time (`times.date`)."""
        return times.date(day.isoformat(), now=self.now)


def limit_id(value: Any) -> str:
    """A limit's id as it goes out: itself when it matches `LIMIT_ID`, else `other`."""
    return value if isinstance(value, str) and LIMIT_ID.fullmatch(value) else OTHER_LIMIT


# --- the limits part ------------------------------------------------------------------

def limits_part(env: Mapping[str, str] | None, now: float, *,
                tz: dt.tzinfo | None = None
                ) -> tuple[list[dict[str, Any]] | None, str | None]:
    """`(rows, None)`, one row per window, its times shown in the zone `tz` names
    (`Shown`), or `(None, code)` when the readings could not be read: `too-new` for a
    store a newer usage wrote, `read-failed` for anything else, which is logged.
    `moxi.config.ConfigError` is raised."""
    try:
        found = limits_mod.limits(pull=False, env=env, now=now)
    except ConfigError:
        raise
    except StoreTooNew:
        return None, TOO_NEW
    except Exception:  # noqa: BLE001 - logged, and the answer says only the code
        log.warning("refresh_usage: the limits could not be read", exc_info=True)
        return None, READ_FAILED
    shown = Shown(now, tz)
    return [limit_row(row, now, shown=shown) for row in found.rows
            if row.harness in HARNESSES], None


def why(row: limits_mod.Row, *, state: str | None = None) -> str | None:
    """Why a row is not fresh, from its data: `reset` with a reset time, `reset-no-time`
    without one, `not-reported` when newer readings omit the window, `no-turns` for
    Claude when both sources are off, `no-window` when Claude explicitly reported none,
    `no-reading` with no reading, else `no-percent`. `state` is the row's state as it
    goes out, its own when None."""
    state = row.state if state is None else state
    if state == FRESH:
        return None
    if row.reason == limits_mod.NOT_REPORTED:
        return WHY_NOT_REPORTED
    if row.reason == claude_limits.NO_WINDOW:
        return WHY_NO_WINDOW
    if state == RESET:
        return WHY_RESET if utc(row.resets_at) is not None else WHY_RESET_NO_TIME
    if row.reason == limits_mod.NO_TURNS:
        return WHY_NO_TURNS
    if utc(row.observed_at) is None:
        return WHY_NO_READING
    return WHY_NO_PERCENT


def limit_row(row: limits_mod.Row, now: float, *, shown: Shown | None = None
              ) -> dict[str, Any]:
    """One window as it goes out: `used_percent` only on a fresh row, `resets_at`
    whenever the reading gives one and `resets_in_s` only while it is to come, `full_at`
    only on a fresh row and before the reset, and when the figures were last reported;
    each time also as `shown` writes it (`Shown(now)`, the shown zone's, when None).

    A percent that is not a finite number, or a reset time that is not a time, goes out
    as none, and a fresh row with either is given the state usage's `row_state` gives
    the values as they go out: `unavailable` without its percent, `reset` without its
    reset time. So a fresh row always has both."""
    minutes = row.window_minutes
    minutes = (int(minutes) if isinstance(minutes, int) and not isinstance(minutes, bool)
               and minutes > 0 else None)
    resets = number(row.resets_at) if utc(row.resets_at) is not None else None
    percent = number(row.used_percent)
    state = row.state
    if state == FRESH and (percent is None or resets is None):
        state, _reason = row_state(percent, resets, now)
    fresh = state == FRESH
    full = number(row.full_at) if fresh and utc(row.full_at) is not None else None
    if full is not None and resets is not None and full >= resets:
        full = None
    shown = Shown(now) if shown is None else shown
    seen = number(row.seen_at)
    observed = number(row.observed_at) if utc(row.observed_at) is not None else None
    read = seen if seen is not None else observed
    aged = number(row.age_s)
    age = (None if row.reason == limits_mod.NOT_REPORTED
           else whole_s(aged) if aged is not None
           else None if read is None else whole_s(now - read))
    return {
        "harness": row.harness,
        "limit": limit_id(row.limit_id),
        "window": None if minutes is None else LABELS.get(minutes, f"{minutes}m"),
        "window_minutes": minutes,
        "state": state,
        "why": why(row, state=state),
        "used_percent": percent if fresh else None,
        "resets_at": utc(resets),
        "resets_in_s": (whole_s(resets - now) if resets is not None and resets > now
                        else None),
        "full_at": utc(full),
        "full_in_s": None if full is None else whole_s(full - now),
        "read_at": utc(read),
        "read_age_s": age,
        "resets_at_shown": shown(resets),
        "full_at_shown": shown(full),
        "read_at_shown": shown(read),
        "stale": age is not None and age > STALE_S,
    }


# --- today's part ---------------------------------------------------------------------

def index_state(env: Mapping[str, str] | None) -> str:
    """The index's state, from `reports.readable`: `ok` at this usage's version, `none`
    with no index, `old-version` for one an older usage wrote, `too-new` for one a newer
    usage wrote, `read-failed` for anything else, which is logged. Nothing is created."""
    try:
        if reports.readable(env):
            return INDEX_OK
    except ConfigError:
        raise
    except StoreTooNew:
        return TOO_NEW
    except Exception:  # noqa: BLE001 - logged, and the answer says only the code
        log.warning("refresh_usage: the index could not be read", exc_info=True)
        return READ_FAILED
    return INDEX_OLD if store.index_path(env).exists() else INDEX_NONE


def last_pass(env: Mapping[str, str] | None) -> float | None:
    """When the last finished pass ended, from the index's `meta`, or None with none. The
    index is opened as it is, never created or moved; a read that fails raises."""
    conn = store.connect(env=env, create=False)
    try:
        raw = store.get_meta(conn, store.META_LAST_PASS)
    finally:
        conn.close()
    try:
        return None if raw is None else number(float(raw))
    except ValueError:
        return None


def pass_step(env: Mapping[str, str] | None, now: float, *, lock: threading.Lock,
              run: Callable[[Mapping[str, str] | None], str]) -> str:
    """Bring the index up to date before today's cost is read, and say what was done (one
    of `PASSES`). Called on an index at this usage's version only (`today_part`).

    `not-needed` when the last pass ended `STALE_S` seconds or less before `now`. Else
    `lock` is taken without blocking (`busy` when held, and `run` isn't called), then
    `run(env)` runs the pass and answers `ran`, `cut`, `busy` or `failed` (`run_pass`);
    anything it raises is `failed`, logged. `lock` is released once `run` has returned,
    after the child it started has ended. A last-pass time that can't be read counts as
    none."""
    try:
        last = last_pass(env)
    except Exception:  # noqa: BLE001 - logged; the pass decides whether the index reads
        log.warning("refresh_usage: the last pass's time could not be read", exc_info=True)
        last = None
    if last is not None and now - last <= STALE_S:
        return PASS_NOT_NEEDED
    if not lock.acquire(blocking=False):
        return PASS_BUSY
    try:
        return run(env)
    except Exception:  # noqa: BLE001 - logged, and the answer says only the code
        log.warning("refresh_usage: the index pass failed", exc_info=True)
        return PASS_FAILED
    finally:
        lock.release()


def child_command() -> list[str]:
    """The command that starts the pass's child, before its one argument: this Python,
    isolated from the current folder and `PYTHON*` variables, running `CHILD`."""
    return [sys.executable, "-I", "-m", CHILD]


def run_pass(env: Mapping[str, str] | None, *, deadline: float,
             timer: Callable[[], float] = time.monotonic,
             command: Sequence[str] | None = None, grace_s: float = GRACE_S,
             kill_s: float = KILL_S) -> str:
    """Run usage's index pass in one child process started with `env`, and say what it
    did. `deadline` is a time by `timer`: the child is handed the seconds left until it,
    and its pass is cancelled then. `command` starts the child (`child_command()` by
    default) and gets the seconds left as its last argument.

    In order: a child that ends by `grace_s` seconds past `deadline` with one outcome
    line on standard output (`CHILD_LINES`) gives that outcome; one still running then is
    ended (`end_child`) and is `cut`, whatever it printed, and the warning for it ends
    with the last step line from its standard error and the child's age at its first
    step line (that line's wall-clock time less the wall-clock time this call started
    the child at), or says the child wrote none, which means it never reached its
    `main`; one that ends with no outcome
    line, or any other output, or that can't start, is `failed`, logged with the end of
    its standard error. The child is reaped in every case before this returns. Nothing
    the child prints reaches the answer but the outcome word."""
    started = timer()
    wall_started = time.time()
    left_s = max(deadline - started, 0.0)
    argv = [*(child_command() if command is None else command), f"{left_s:.3f}"]
    try:
        proc = subprocess.Popen(argv, env=None if env is None else dict(env),
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE)
    except (OSError, ValueError, subprocess.SubprocessError):
        log.warning("refresh_usage: the index pass's child could not start", exc_info=True)
        return PASS_FAILED
    try:
        out, err = proc.communicate(timeout=max(deadline + grace_s - timer(), 0.0))
    except subprocess.TimeoutExpired:
        err = end_child(proc, kill_s=kill_s)
        last = last_step(err)
        age = _first_step_age_s(err, wall_started)
        detail = (f"last step: {last}" if last is not None
                  else "the child wrote none (it never reached main)")
        if age is not None:
            detail += f"; first step at {age:.3f} s"
        log.warning("refresh_usage: the index pass's child was still running %s s past "
                    "its deadline, so it was ended; %s", grace_s, detail)
        return PASS_CUT
    except BaseException:
        end_child(proc, kill_s=kill_s)
        raise
    age = _first_step_age_s(err, wall_started)
    if age is not None:
        log.info("refresh_usage: the index pass's child reached its first step at "
                 "%.3f s", age)
    line = out.decode("ascii", "replace").strip()
    if line in CHILD_LINES and line != PASS_FAILED:
        return line
    said = err.decode("utf-8", "replace")[-CHILD_ERROR_LOGGED_CHARS:]
    log.warning("refresh_usage: the index pass failed in its child (exit %s): %s",
                proc.returncode, said.strip() or "nothing on standard error")
    return PASS_FAILED


def last_step(err: bytes) -> str | None:
    """The last step line in a child's standard error, or None when it wrote none."""
    for line in reversed(err.decode("utf-8", "replace").splitlines()):
        if line.startswith("index pass child:"):
            return line.strip()
    return None


_STEP_WALL_S = re.compile(r"^index pass child: .* wall (\d+(?:\.\d+)?)$")


def _first_step_age_s(err: bytes, wall_started: float) -> float | None:
    """The child's age at its first step line: that line's wall-clock time less
    `wall_started`, the wall-clock time its start was begun at. None when the child
    wrote no step line with a wall-clock time."""
    for line in err.decode("utf-8", "replace").splitlines():
        match = _STEP_WALL_S.match(line.strip())
        if match is not None:
            return max(float(match.group(1)) - wall_started, 0.0)
    return None


def end_child(proc: subprocess.Popen, *, kill_s: float = KILL_S) -> bytes:
    """End a child that is still running and reap it: terminate it, then kill it when it
    hasn't ended `kill_s` seconds later. It gives back the child's standard error."""
    proc.terminate()
    try:
        _out, err = proc.communicate(timeout=kill_s)
        return err or b""
    except subprocess.TimeoutExpired:
        pass
    proc.kill()
    _out, err = proc.communicate()
    return err or b""


def today_part(env: Mapping[str, str] | None, now: float, *,
               tz: dt.tzinfo | None = None,
               pass_step: Callable[[Mapping[str, str] | None, float], str] | None = None,
               ) -> dict[str, Any]:
    """Today's cost on this machine. The day is `now`'s in the zone `tz` names (the
    machine's when None). `pass_step(env, now)` runs only on an index at this usage's
    version, before the read, and answers one of `PASSES`. `moxi.config.ConfigError` is
    raised."""
    moment = local_moment(now, tz)
    day = moment.date()
    zone = reports.Zone(tz)
    out: dict[str, Any] = {
        "day": day.isoformat(),
        "day_shown": Shown(now, tz).day(day),
        "utc_offset": offset_text(moment.utcoffset()),
        "starts_at": utc(zone.start_of(day)),
        "ends_at": utc(zone.start_of(day + dt.timedelta(days=1))),
        "cost_usd": None, "complete": None, "unpriced_tokens": None, "requests": None,
    }
    state = index_state(env)
    index: dict[str, Any] = {"state": state, "last_pass_at": None, "age_s": None,
                             "pass": PASS_OLD_VERSION if state == INDEX_OLD
                             else PASS_NOT_RUN}
    out["index"] = index
    if state != INDEX_OK:
        return out
    done = pass_step(env, now) if pass_step is not None else None
    try:
        found = reports.read("daily", since=day.isoformat(), until=day.isoformat(),
                             tz=tz, env=env)
    except ConfigError:
        raise
    except StoreTooNew:
        index["state"] = TOO_NEW
        return out
    except Exception:  # noqa: BLE001 - logged, and the answer says only the code
        log.warning("refresh_usage: today's cost could not be read", exc_info=True)
        index["state"] = READ_FAILED
        return out
    last = number(found.index.get("last_pass"))
    if last is not None and utc(last) is not None:
        index["last_pass_at"] = utc(last)
        index["age_s"] = whole_s(now - last)
    if done is None:
        fresh = index["age_s"] is not None and index["age_s"] <= STALE_S
        done = PASS_NOT_NEEDED if fresh else PASS_NOT_RUN
    index["pass"] = done
    rows = [row for row in found.rows if row.get("day") == out["day"]]
    out["requests"] = sum(int(row.get("requests") or 0) for row in rows)
    out["unpriced_tokens"] = sum(int(row.get("unpriced_tokens") or 0) for row in rows)
    if rows:
        out["cost_usd"] = money(sum(number(row.get("cost")) or 0.0 for row in rows))
        out["complete"] = all(row.get("complete") is True for row in rows)
    return out


# --- the sessions part ----------------------------------------------------------------

class RedactionOff(Exception):
    """The chat redaction can't run for this call; the message says why."""


def open_redaction() -> Callable[..., str]:
    """secrets' `chat_redact` for one call, reached through `moxi.modules.load`. It is
    tried on an empty text, plain and with a `between` step, first; raises
    `RedactionOff` when secrets is missing or broken, offers no `chat_redact`, a chat set
    can't run, or its `chat_redact` takes no `between`."""
    from moxi import modules

    found = modules.load("secrets", interface=SECRETS_INTERFACE)
    if not found.ok or found.api is None:
        raise RedactionOff(f"the secrets module is {found.state}")
    chat_redact = getattr(found.api, "chat_redact", None)
    if not callable(chat_redact):
        raise RedactionOff("the secrets module offers no chat_redact")
    try:
        plain, between = chat_redact(""), chat_redact("", between=str)
    except TypeError as exc:
        raise RedactionOff("the secrets module's chat_redact takes no between") from exc
    except Exception as exc:  # noqa: BLE001 - any failure means no redaction
        raise RedactionOff("the chat sets can't run") from exc
    if plain != "" or between != "":
        raise RedactionOff("the chat sets came back unscanned on an empty text")
    return chat_redact


def cut_work_dir(text: str) -> str:
    """A folder as it goes out: its last part, split on `/` and `\\`, cut to
    `WORK_DIR_MAX_BYTES` UTF-8 bytes on a character boundary; `/` with no part."""
    parts = [part for part in re.split(r"[/\\]", text) if part]
    if not parts:
        return "/" if text else ""
    data = parts[-1].encode("utf-8", "surrogatepass")
    return data[:WORK_DIR_MAX_BYTES].decode("utf-8", "ignore") or "/"


def session_row(row: Mapping[str, Any], redact: Callable[..., str],
                env: Mapping[str, str] | None) -> dict[str, Any] | None:
    """One session as it goes out, or None when its id doesn't match `SESSION_ID`."""
    from moxi_sessions.api import cut_local

    session = row.get("session_id")
    if not isinstance(session, str) or not SESSION_ID.fullmatch(session):
        return None
    harness = row.get("harness")
    title, cwd = row.get("title"), row.get("cwd")
    name = (redact(title, between=lambda text: cut_local(text, env))
            if isinstance(title, str) and title else None)
    work_dir = (redact(cwd, between=cut_work_dir) if isinstance(cwd, str) and cwd
                else None)
    return {
        "harness": harness if harness in SESSION_HARNESSES else OTHER_HARNESS,
        "session": session,
        "name": name or None,
        "folder": work_dir or None,
        "cost_usd": money(number(row.get("cost")) or 0.0),
        "complete": row.get("complete") is True,
        "requests": max(int(number(row.get("requests")) or 0), 0),
        "first_at": utc(row.get("first_ts")),
        "last_at": utc(row.get("last_ts")),
    }


def sessions_part(env: Mapping[str, str] | None, day: str, *, tz: dt.tzinfo | None = None,
                  redaction: Callable[[], Callable[..., str]] = open_redaction,
                  ) -> tuple[list[dict[str, Any]] | None, str | None]:
    """`(rows, None)`, today's dearest sessions, at most `SESSIONS_MAX`, dearest first
    (the later last request first between equals), or `(None, code)`: `redaction-off`
    when `redaction()` raises `RedactionOff`, before anything is read, and `read-failed`,
    logged, for a report that raised or a row that raised while it was built (its
    redaction or its path cut). The rest of the answer still goes out.
    `moxi.config.ConfigError` from the report is raised."""
    try:
        redact = redaction()
    except RedactionOff as exc:
        log.warning("refresh_usage: the sessions are left out: %s", exc)
        return None, REDACTION_OFF
    try:
        found = reports.read("sessions", since=day, until=day, tz=tz, env=env)
    except ConfigError:
        raise
    except Exception:  # noqa: BLE001 - logged, and the answer says only the code
        log.warning("refresh_usage: today's sessions could not be read", exc_info=True)
        return None, READ_FAILED
    try:
        ranked = sorted((row for row in found.rows
                         if isinstance(row.get("session_id"), str)
                         and SESSION_ID.fullmatch(row["session_id"])),
                        key=lambda row: (number(row.get("cost")) or 0.0,
                                         number(row.get("last_ts")) or 0.0), reverse=True)
        rows = [session_row(row, redact, env) for row in ranked[:SESSIONS_MAX]]
    except Exception:  # noqa: BLE001 - logged, and the answer says only the code
        log.warning("refresh_usage: today's sessions could not be built", exc_info=True)
        return None, READ_FAILED
    return [row for row in rows if row is not None], None


# --- the text part --------------------------------------------------------------------

#: Words for a window by its minutes.
_WINDOW_WORDS = {FIVE_HOUR: "5-hour", SEVEN_DAY: "weekly"}
_HARNESS_NAMES = {CLAUDE: "Claude", CODEX: "Codex", index_mod.OPENCODE: "OpenCode",
                  GROK: "Grok"}
_NOT_COUNTED = "Use since that reading, this chat's included, isn't counted."
_DOCTOR = "moxi doctor usage may say why"
#: The index's states other than `ok`, as today's line says them.
_INDEX_WORDS = {
    INDEX_NONE: "usage has no token index yet, so there's no cost figure. moxi usage "
                "index builds it.",
    INDEX_OLD: "usage's index is from an older usage. moxi usage index brings it up.",
    TOO_NEW: "usage's index was written by a newer usage than the one serving this tool.",
    READ_FAILED: f"today's cost couldn't be read; {_DOCTOR}.",
}
#: What the pass step did, as today's line says it before the index's age; `ran`,
#: `not-needed`, `not-run` and `old-version` (the index's state says it) need no sentence
#: of their own.
_PASS_WORDS = {
    PASS_CUT: "The pass bringing the index up to date was cut off before it finished.",
    PASS_BUSY: "Another pass was bringing the index up to date, so it was read as it is.",
    PASS_FAILED: f"The pass bringing the index up to date failed; {_DOCTOR}.",
}
_LIMITS_OFF_WORDS = {
    TOO_NEW: "usage's readings were written by a newer usage than the one serving this "
             "tool.",
    READ_FAILED: f"The limits couldn't be read; {_DOCTOR}.",
}


def span(seconds: int) -> str:
    """A span in days, hours and minutes, rounded down: `2 d 18 h 40 min`; under a
    minute, its seconds."""
    days, rest = divmod(seconds, 86400)
    hours, rest = divmod(rest, 3600)
    minutes = rest // 60
    parts = [f"{n} {unit}" for n, unit in ((days, "d"), (hours, "h"), (minutes, "min"))
             if n]
    return " ".join(parts) if parts else f"{seconds} s"


def ago(seconds: int) -> str:
    return "just now" if seconds < 60 else f"{span(seconds)} ago"


def window_name(row: Mapping[str, Any]) -> str:
    """A row's name in the text: `5-hour`, `weekly`, `<n>-minute`, with the limit after
    it when it is not the harness's main one (`weekly opus`)."""
    minutes = row["window_minutes"]
    word = None if minutes is None else _WINDOW_WORDS.get(minutes, f"{minutes}-minute")
    if row["limit"] == MAIN_LIMIT.get(row["harness"]):
        return word or "a window"
    return f"{word} {row['limit']}" if word else row["limit"]


def row_text(row: Mapping[str, Any], *, history_days: int) -> str:
    """One row's sentence, its first letter not yet raised."""
    name = window_name(row)
    why_code = row["why"]
    if row["state"] == FRESH:
        said = (f"{name} {math.floor(row['used_percent'])}% used, resets "
                f"{row['resets_at_shown']}, in {span(row['resets_in_s'])}")
        if row["full_at"] is not None:
            said += f"; fills at this rate at {row['full_at_shown']}, before it resets"
        return said + "."
    if why_code == WHY_NOT_REPORTED:
        return f"{name} not reported since {row['read_at_shown']}."
    if why_code == WHY_NO_WINDOW:
        return f"Claude reports no {name} window for this account now."
    if why_code == WHY_RESET:
        return f"{name} has reset since, at {row['resets_at_shown']}, and hasn't been read since."
    if why_code == WHY_RESET_NO_TIME:
        return f"{name} has reset; its newest reading gives no new reset time yet."
    if why_code == WHY_NO_READING:
        return f"no {name} reading in the last {history_days} days."
    said = f"{name} has no percent in its reading"
    if row["resets_in_s"] is not None:
        said += f"; it resets at {row['resets_at_shown']}"
    return said + "."


def _raised(text: str) -> str:
    return text[:1].upper() + text[1:]


def harness_text(harness: str, rows: list[Mapping[str, Any]], *,
                 history_days: int) -> str | None:
    """One harness's line: how long ago it was read, then each window. None with no
    rows."""
    name = _HARNESS_NAMES.get(harness)
    if name is None:
        from moxi.harnesses import display_name

        name = display_name(harness)
    if not rows:
        return None
    if all(row["why"] == WHY_NO_TURNS for row in rows):
        return (f"{name}'s limits are unavailable. The limits.pull_claude setting is off "
                "and Moxi's turns module isn't installed.")
    ages = [row["read_age_s"] for row in rows if row["read_age_s"] is not None]
    newest = min(ages) if ages else None
    if newest is None:
        head = f"{name}: "
    else:
        head = f"{name}, read {ago(newest)}"
        head += ", so it may be behind: " if newest > STALE_S else ": "
    said = []
    for row in rows:
        sentence = row_text(row, history_days=history_days)
        sentence = _raised(sentence) if said else sentence
        age = row["read_age_s"]
        if newest is not None and age is not None and age - newest >= 60:
            behind = ", so it may be behind" if row["stale"] else ""
            sentence = f"{sentence[:-1]} (read {ago(age)}{behind})."
        said.append(sentence)
    line = head + " ".join(said)
    if harness == CLAUDE and newest is not None:
        line += " " + _NOT_COUNTED
    return line


def today_text(today: Mapping[str, Any]) -> str:
    """Today's line: the cost, then what the pass step did when that needs saying, then
    how old the index behind it is."""
    head = f"Today, {today['day_shown']}: "
    index = today["index"]
    if index["state"] != INDEX_OK:
        return head + _INDEX_WORDS[index["state"]]
    cost_usd = today["cost_usd"]
    if cost_usd is None:
        said = "nothing has been used."
    elif today["complete"]:
        said = f"about ${cost_usd:.2f} at API prices, an estimate."
    else:
        said = (f"at least ${cost_usd:.2f} at API prices, an estimate: some of today's use "
                "has no price or an unreported token count.")
    if index["pass"] in _PASS_WORDS:
        said += " " + _PASS_WORDS[index["pass"]]
    age = index["age_s"]
    if age is None:
        said += " The index has no finished pass yet, so today's figure may be short."
    elif age > STALE_S:
        said += (f" The index was last brought up to date {ago(age)}, so today's figure "
                 "may be short.")
    else:
        said += f" The index was brought up to date {ago(age)}."
    return head + said


def sessions_text(rows: list[Mapping[str, Any]] | None, off: str | None,
                  harness_names: Mapping[str, str]) -> str | None:
    """The dearest sessions' line, None with none to name or an index that isn't
    readable (today's line says why)."""
    if off == REDACTION_OFF:
        return ("Today's dearest sessions aren't named: secrets can't be checked right "
                "now. moxi doctor secrets says why.")
    if off == READ_FAILED:
        return f"Today's dearest sessions couldn't be read; {_DOCTOR}."
    if not rows:
        return None
    said = []
    for row in rows:
        label = row["name"] or row["folder"]
        amount = "" if row["complete"] else "at least "
        named = harness_names.get(row["harness"], row["harness"])
        if label:
            named += f' "{label}"'
        said.append(f"{named}, {amount}${row['cost_usd']:.2f}")
    return "Dearest sessions today: " + "; ".join(said) + "."


def text(value: Mapping[str, Any]) -> str:
    """The text part of the structured value `value`, built from it alone, its first line
    naming the zone this machine's when `own_zone`."""
    own, history_days = value["own_zone"], value["history_days"]
    offset = value["utc_offset"]
    zone = f"this machine's, UTC{offset}" if own else f"UTC{offset}"
    lines = [f"Usage on this machine, from Moxi usage's records. Times are {zone}."]
    rows = value["limits"]
    if rows is None:
        lines.append(_LIMITS_OFF_WORDS[value["limits_off"]])
    else:
        for harness in HARNESSES:
            line = harness_text(harness, [r for r in rows if r["harness"] == harness],
                                history_days=history_days)
            if line is not None:
                lines.append(line)
    lines.append(today_text(value["today"]))
    said = sessions_text(value["sessions"], value["sessions_off"], value["harness_names"])
    if said is not None:
        lines.append(said)
    return "\n".join(lines)


# --- the whole answer -----------------------------------------------------------------

@dataclass(frozen=True)
class Answer:
    """The structured value, under `OUTPUT`, and its text."""

    structured: dict[str, Any]
    text: str

    @property
    def rows(self) -> int:
        """The limits rows sent."""
        return len(self.structured["limits"] or ())

    @property
    def index_pass(self) -> str:
        return self.structured["today"]["index"]["pass"]

    @property
    def sessions(self) -> int:
        """The session rows sent."""
        return len(self.structured["sessions"] or ())


def build(env: Mapping[str, str] | None, *, now: float, tz: dt.tzinfo | None = None,
          pass_step: Callable[[Mapping[str, str] | None, float], str] | None = None,
          redaction: Callable[[], Callable[..., str]] = open_redaction) -> Answer:
    """The whole answer at `now`. Raises `moxi.config.ConfigError` when usage's config
    can't be read, before anything else is read. The sessions are read after today's
    cost, over the index that read, and only when that read succeeded."""
    history_days = int(settings_mod.current(env)["limits.history_days"])
    shown = tz if tz is not None else machine_zone()
    rows, off = limits_part(env, now, tz=shown)
    today = today_part(env, now, tz=shown, pass_step=pass_step)
    if today["index"]["state"] == INDEX_OK:
        sessions, sessions_off = sessions_part(env, today["day"], tz=shown,
                                               redaction=redaction)
    else:
        sessions, sessions_off = None, INDEX_OFF
    moment = local_moment(now, shown)
    from moxi.harnesses import known

    value: dict[str, Any] = {
        "now": utc(now), "zone": zone_name(moment),
        "utc_offset": offset_text(moment.utcoffset()), "own_zone": tz is None,
        "history_days": history_days,
        "harness_names": {name: facts.display_name
                          for name, facts in known(env).items()},
        "limits": rows, "limits_off": off, "today": today,
        "sessions": sessions, "sessions_off": sessions_off,
    }
    return Answer(value, text(value))


__all__ = ["OUTPUT", "Answer", "build", "text", "span", "ago", "window_name", "row_text",
           "harness_text", "today_text", "sessions_text", "Shown",
           "WORK_DIR_MAX_BYTES", "INDEX_OFF", "OTHER_HARNESS", "REDACTION_OFF",
           "RedactionOff", "SECRETS_INTERFACE", "SESSION_HARNESSES", "SESSION_ID",
           "SESSIONS_MAX", "SESSIONS_OFFS", "cut_work_dir", "open_redaction", "session_row",
           "sessions_part",
           "HARNESSES", "INDEX_STATES", "LIMIT_ID", "OTHER_LIMIT", "PASSES", "READ_FAILED",
           "STALE_S", "TOO_NEW", "WHYS", "WHY_NOT_REPORTED", "index_state",
           "last_pass", "limit_id",
           "limit_row", "limits_part", "local_moment", "machine_zone", "money", "number",
           "offset_text", "pass_step", "today_part", "utc", "whole_s", "why",
           "zone_name",
           "CHILD", "CHILD_ERROR_LOGGED_CHARS", "CHILD_LINES", "GRACE_S", "KILL_S",
           "child_command", "end_child", "last_step", "run_pass"]
