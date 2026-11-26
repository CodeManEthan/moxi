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
"""

from __future__ import annotations

import datetime as dt
import logging
import math
import re
from collections.abc import Callable, Mapping
from typing import Any

from moxi.config import ConfigError
from moxi.store import StoreTooNew

from .. import limits as limits_mod
from .. import reports, store
from ..windows import CLAUDE, CODEX, FRESH, LABELS, RESET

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


__all__ = ["HARNESSES", "INDEX_STATES", "LIMIT_ID", "OTHER_LIMIT", "PASSES", "READ_FAILED",
           "STALE_S", "TOO_NEW", "WHYS", "index_state", "limit_id", "limit_row",
           "limits_part", "local_moment", "money", "number", "offset_text", "today_part",
           "utc", "whole_s", "why"]
