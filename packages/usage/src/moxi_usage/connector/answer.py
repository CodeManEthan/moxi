"""`refresh_usage`'s answer: where usage stands now on this machine, built from usage's own
functions and nothing else.

The structured value is for an agent to parse: every time in it is ISO 8601 UTC ending
in `Z`, every duration whole seconds in a field ending `_s`, every amount US dollars in a
field ending `_usd`. Every string in it is a fixed word of this module, a value it
formats, or an id that matches its pattern (`LIMIT_ID`); no text of usage's reasons or
notes, no exception, path, title or model id reaches it.

* `limits_part(env, now)` gives one row per plan window from `limits.limits(pull=False)`,
  which never asks a harness for a new reading. A row's state is usage's own
  (`windows.row_state`); its `why` is worked out from the row's data, never from usage's
  reason text.
* `today_part(env, now, tz=..., pass_step=...)` gives today's estimated cost from the
  `daily` report over the index as it is, the day cut in the zone `tz` names (the
  machine's own when None, as `reports` cuts days), with the index's state and age. A
  pass step, when one is given, runs before the read and names what it did; with none,
  `pass` is `not-needed` for an index brought up to date in the last `STALE_S` seconds,
  else `not-run`.
* `pass_step(env, now, lock=..., cancel=...)` is the tool's pass step: on an index whose
  last pass is more than `STALE_S` seconds old it runs usage's index pass from this
  machine's harness files, in this process with no worker pool and no wait for another
  pass's lock, under `lock` taken without blocking. A pass that can't start because one
  is already running, in another thread or another process, is `busy`, never `failed`;
  `failed` is only for a pass that started and raised. A pass `cancel` cuts keeps what
  it wrote and leaves the last-pass time, and is `cut`. It never asks a harness for a
  new reading.
* `text(value, now=..., tz=..., history_days=...)` writes the text part, to be read
  aloud, from the structured value alone. A time in it is in the zone `tz` names (the
  machine's when None), 24-hour, a time on today's local day alone and another day's
  led by its weekday and date; its first line names the zone. A percent and an age are
  rounded down, so it never says more is used than is.
* `build(env, now=..., tz=..., pass_step=...)` reads usage's config first, so a config
  it can't read raises `moxi.config.ConfigError` before anything is read, then gives the
  `Answer`: the structured value under `OUTPUT` and its text.
"""

from __future__ import annotations

import datetime as dt
import logging
import math
import re
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from moxi.config import ConfigError
from moxi.files import LockTimeout
from moxi.store import StoreTooNew

from .. import index as index_mod
from .. import limits as limits_mod
from .. import reports, store
from .. import settings as settings_mod
from ..windows import CLAUDE, CODEX, FIVE_HOUR, FRESH, LABELS, MAIN_LIMIT, RESET, SEVEN_DAY

log = logging.getLogger("moxi.usage.connector")

HARNESSES = (CLAUDE, CODEX)
#: A limit id that goes out as it is; any other is `OTHER_LIMIT`.
LIMIT_ID = re.compile(r"[a-z0-9_]{1,32}")
OTHER_LIMIT = "other"
#: Seconds past which a reading is stale.
STALE_S = 600

#: Why a row is not fresh.
WHY_RESET = "reset"
WHY_RESET_NO_TIME = "reset-no-time"
WHY_NO_READING = "no-reading"
WHY_NO_TURNS = "no-turns"
WHY_NO_PERCENT = "no-percent"
WHYS = (WHY_RESET, WHY_RESET_NO_TIME, WHY_NO_READING, WHY_NO_TURNS, WHY_NO_PERCENT)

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
PASS_FAILED = "failed"
PASSES = (PASS_RAN, PASS_CUT, PASS_BUSY, PASS_NOT_NEEDED, PASS_NOT_RUN, PASS_FAILED)


_TIME = {"type": ["string", "null"], "pattern": r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$"}
_SECONDS = {"type": ["integer", "null"], "minimum": 0}
_COUNT = {"type": ["integer", "null"], "minimum": 0}

#: The structured value's schema.
OUTPUT: dict[str, Any] = {
    "type": "object",
    "properties": {
        "now": {**_TIME, "type": "string"},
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
                "stale": {"type": "boolean"},
            },
            "required": ["harness", "limit", "window", "window_minutes", "state", "why",
                         "used_percent", "resets_at", "resets_in_s", "full_at",
                         "full_in_s", "read_at", "read_age_s", "stale"],
            "additionalProperties": False,
        }},
        "limits_off": {"enum": [None, TOO_NEW, READ_FAILED]},
        "today": {
            "type": "object",
            "properties": {
                "day": {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}$"},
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
            "required": ["day", "utc_offset", "starts_at", "ends_at", "cost_usd",
                         "complete", "unpriced_tokens", "requests", "index"],
            "additionalProperties": False,
        },
    },
    "required": ["now", "limits", "limits_off", "today"],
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


def local_moment(now: float, tz: dt.tzinfo | None) -> dt.datetime:
    """`now` as an aware time in the zone `tz` names, the machine's own when None."""
    if tz is None:
        return dt.datetime.fromtimestamp(now).astimezone()
    return dt.datetime.fromtimestamp(now, tz)


def limit_id(value: Any) -> str:
    """A limit's id as it goes out: itself when it matches `LIMIT_ID`, else `other`."""
    return value if isinstance(value, str) and LIMIT_ID.fullmatch(value) else OTHER_LIMIT


# --- the limits part ------------------------------------------------------------------

def limits_part(env: Mapping[str, str] | None, now: float
                ) -> tuple[list[dict[str, Any]] | None, str | None]:
    """`(rows, None)`, one row per window, or `(None, code)` when the readings could not
    be read: `too-new` for a store a newer usage wrote, `read-failed` for anything else,
    which is logged. `moxi.config.ConfigError` is raised."""
    try:
        found = limits_mod.limits(pull=False, env=env, now=now)
    except ConfigError:
        raise
    except StoreTooNew:
        return None, TOO_NEW
    except Exception:  # noqa: BLE001 - logged, and the answer says only the code
        log.warning("refresh_usage: the limits could not be read", exc_info=True)
        return None, READ_FAILED
    return [limit_row(row, now) for row in found.rows if row.harness in HARNESSES], None


def why(row: limits_mod.Row) -> str | None:
    """Why a row is not fresh, from its data: `reset` with a reset time, `reset-no-time`
    without one, `no-turns` for Claude with turns absent, `no-reading` with no reading,
    else `no-percent`."""
    if row.state == FRESH:
        return None
    if row.state == RESET:
        return WHY_RESET if utc(row.resets_at) is not None else WHY_RESET_NO_TIME
    if row.reason == limits_mod.NO_TURNS:
        return WHY_NO_TURNS
    if utc(row.observed_at) is None:
        return WHY_NO_READING
    return WHY_NO_PERCENT


def limit_row(row: limits_mod.Row, now: float) -> dict[str, Any]:
    """One window as it goes out: `used_percent` only on a fresh row, `resets_at`
    whenever the reading gives one and `resets_in_s` only while it is to come, `full_at`
    only on a fresh row and before the reset, and the reading's time and age."""
    minutes = row.window_minutes
    minutes = (int(minutes) if isinstance(minutes, int) and not isinstance(minutes, bool)
               and minutes > 0 else None)
    fresh = row.state == FRESH
    resets = number(row.resets_at) if utc(row.resets_at) is not None else None
    full = number(row.full_at) if fresh and utc(row.full_at) is not None else None
    if full is not None and resets is not None and full >= resets:
        full = None
    observed = number(row.observed_at) if utc(row.observed_at) is not None else None
    age = None if observed is None else whole_s(now - observed)
    return {
        "harness": row.harness,
        "limit": limit_id(row.limit_id),
        "window": None if minutes is None else LABELS.get(minutes, f"{minutes}m"),
        "window_minutes": minutes,
        "state": row.state,
        "why": why(row),
        "used_percent": number(row.used_percent) if fresh else None,
        "resets_at": utc(resets),
        "resets_in_s": (whole_s(resets - now) if resets is not None and resets > now
                        else None),
        "full_at": utc(full),
        "full_in_s": None if full is None else whole_s(full - now),
        "read_at": utc(observed),
        "read_age_s": age,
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
              cancel: Callable[[], bool]) -> str:
    """Bring the index up to date before today's cost is read, and say what was done (one
    of `PASSES`). Called on an index at this usage's version only (`today_part`).

    `not-needed` when the last pass ended `STALE_S` seconds or less before `now`. Else
    `lock` is taken without blocking (`busy` when held), and `index.pass_` runs with
    `wait=0` (`busy` when another process holds the index's lock), `workers=1` and
    `cancel`: `cut` when it was cancelled, `ran` when it finished, `failed`, logged, for
    anything else it raised. A last-pass time that can't be read counts as none."""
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
        found = index_mod.pass_(env=env, wait=0, workers=1, cancel=cancel)
    except LockTimeout:
        return PASS_BUSY
    except Exception:  # noqa: BLE001 - logged, and the answer says only the code
        log.warning("refresh_usage: the index pass failed", exc_info=True)
        return PASS_FAILED
    finally:
        lock.release()
    return PASS_CUT if found.cancelled else PASS_RAN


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
        "utc_offset": offset_text(moment.utcoffset()),
        "starts_at": utc(zone.start_of(day)),
        "ends_at": utc(zone.start_of(day + dt.timedelta(days=1))),
        "cost_usd": None, "complete": None, "unpriced_tokens": None, "requests": None,
    }
    state = index_state(env)
    index: dict[str, Any] = {"state": state, "last_pass_at": None, "age_s": None,
                             "pass": PASS_NOT_RUN}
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


# --- the text part --------------------------------------------------------------------

#: Words for a window by its minutes.
_WINDOW_WORDS = {FIVE_HOUR: "5-hour", SEVEN_DAY: "weekly"}
_HARNESS_NAMES = {CLAUDE: "Claude", CODEX: "Codex"}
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
#: `not-needed` and `not-run` need no sentence of their own.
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


def parse_utc(text: str) -> dt.datetime:
    """A time of the structured value, back as an aware time."""
    return dt.datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.UTC)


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


class _Clock:
    """Times for the text, in one zone, against one local day."""

    def __init__(self, now: float, tz: dt.tzinfo | None):
        self.tz = tz
        self.today = local_moment(now, tz).date()

    def __call__(self, text: str) -> str:
        when = parse_utc(text).astimezone(self.tz)
        if when.date() == self.today:
            return when.strftime("%H:%M")
        return f"{when:%a} {when.day} {when:%b} {when:%H:%M}"


def window_name(row: Mapping[str, Any]) -> str:
    """A row's name in the text: `5-hour`, `weekly`, `<n>-minute`, with the limit after
    it when it is not the harness's main one (`weekly opus`)."""
    minutes = row["window_minutes"]
    word = None if minutes is None else _WINDOW_WORDS.get(minutes, f"{minutes}-minute")
    if row["limit"] == MAIN_LIMIT[row["harness"]]:
        return word or "a window"
    return f"{word} {row['limit']}" if word else row["limit"]


def row_text(row: Mapping[str, Any], clock: _Clock, *, history_days: int) -> str:
    """One row's sentence, its first letter not yet raised."""
    name = window_name(row)
    why_code = row["why"]
    if row["state"] == FRESH:
        said = (f"{name} {math.floor(row['used_percent'])}% used, resets "
                f"{clock(row['resets_at'])}, in {span(row['resets_in_s'])}")
        if row["full_at"] is not None:
            said += f"; fills at this rate at {clock(row['full_at'])}, before it resets"
        return said + "."
    if why_code == WHY_RESET:
        return f"{name} has reset since, at {clock(row['resets_at'])}, and hasn't been read since."
    if why_code == WHY_RESET_NO_TIME:
        return f"{name} has reset; its newest reading gives no new reset time yet."
    if why_code == WHY_NO_READING:
        return f"no {name} reading in the last {history_days} days."
    said = f"{name} has no percent in its reading"
    if row["resets_in_s"] is not None:
        said += f"; it resets at {clock(row['resets_at'])}"
    return said + "."


def _raised(text: str) -> str:
    return text[:1].upper() + text[1:]


def harness_text(harness: str, rows: list[Mapping[str, Any]], clock: _Clock, *,
                 history_days: int) -> str | None:
    """One harness's line: how long ago it was read, then each window. None with no
    rows."""
    name = _HARNESS_NAMES[harness]
    if not rows:
        return None
    if all(row["why"] == WHY_NO_TURNS for row in rows):
        return (f"{name}'s limits are read through Moxi's turns module, which isn't "
                "installed here.")
    ages = [row["read_age_s"] for row in rows if row["read_age_s"] is not None]
    newest = min(ages) if ages else None
    if newest is None:
        head = f"{name}: "
    else:
        head = f"{name}, read {ago(newest)}"
        head += ", so it may be behind: " if newest > STALE_S else ": "
    said = []
    for row in rows:
        sentence = row_text(row, clock, history_days=history_days)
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
    day = dt.date.fromisoformat(today["day"])
    head = f"Today, {day.day} {day:%b}: "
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


def text(value: Mapping[str, Any], *, now: float, tz: dt.tzinfo | None = None,
         history_days: int) -> str:
    """The text part of the structured value `value`, built from it alone."""
    clock = _Clock(now, tz)
    offset = value["today"]["utc_offset"]
    zone = f"this machine's, UTC{offset}" if tz is None else f"UTC{offset}"
    lines = [f"Usage on this machine, from Moxi usage's records. Times are {zone}."]
    rows = value["limits"]
    if rows is None:
        lines.append(_LIMITS_OFF_WORDS[value["limits_off"]])
    else:
        for harness in HARNESSES:
            line = harness_text(harness, [r for r in rows if r["harness"] == harness],
                                clock, history_days=history_days)
            if line is not None:
                lines.append(line)
    lines.append(today_text(value["today"]))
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


def build(env: Mapping[str, str] | None, *, now: float, tz: dt.tzinfo | None = None,
          pass_step: Callable[[Mapping[str, str] | None, float], str] | None = None,
          ) -> Answer:
    """The whole answer at `now`. Raises `moxi.config.ConfigError` when usage's config
    can't be read, before anything else is read."""
    history_days = int(settings_mod.current(env)["limits.history_days"])
    rows, off = limits_part(env, now)
    value: dict[str, Any] = {
        "now": utc(now), "limits": rows, "limits_off": off,
        "today": today_part(env, now, tz=tz, pass_step=pass_step),
    }
    return Answer(value, text(value, now=now, tz=tz, history_days=history_days))


__all__ = ["OUTPUT", "Answer", "build", "text", "span", "ago", "window_name", "row_text",
           "harness_text", "today_text", "parse_utc",
           "HARNESSES", "INDEX_STATES", "LIMIT_ID", "OTHER_LIMIT", "PASSES", "READ_FAILED",
           "STALE_S", "TOO_NEW", "WHYS", "index_state", "last_pass", "limit_id",
           "limit_row", "limits_part", "local_moment", "money", "number", "offset_text",
           "pass_step", "today_part", "utc", "whole_s", "why"]
