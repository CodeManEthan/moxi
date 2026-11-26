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
"""

from __future__ import annotations

import datetime as dt
import logging
import math
import re
from collections.abc import Mapping
from typing import Any

from moxi.config import ConfigError
from moxi.store import StoreTooNew

from .. import limits as limits_mod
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


__all__ = ["HARNESSES", "LIMIT_ID", "OTHER_LIMIT", "READ_FAILED", "STALE_S", "TOO_NEW",
           "WHYS", "limit_id", "limit_row", "limits_part", "number", "utc", "whole_s",
           "why"]
