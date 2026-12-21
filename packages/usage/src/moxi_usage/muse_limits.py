"""Muse Code's limits, read from `muse usage --json`.

The reply names `schemaVersion` (only 1 is read), `allowance.weekly` and
`allowance.window`, each with `usedPercent` and `resetsAtMs`, plus `asOfMs` and
`tier`. The shorter window may name its length in `windowDurationMins`.

* `weekly` is limit `allowance`, 7 days, slot `weekly`.
* `window` is limit `allowance` with the length Muse gives in `windowDurationMins`
  (a whole number from 1 to 10080), or with no length when Muse gives none, slot
  `window`. No length is made up.
* A window with a length whose reset falls more than that length (plus a minute)
  after `asOfMs` does not fit, and is left out by name. So is a window whose
  percent or reset does not read. A window with no length has no such check.
* `usedPercent` is a finite number, 0 or more; it may pass 100.
* `tier` is the plan type. Nothing else from the reply is stored.
* `allowance` null or missing is the `no-data` outcome: Muse sends no usage data
  before the first use in a new window.

`decode` gives the readings and the parts it left out; the reader row in
`limit_commands` runs the command.
"""

from __future__ import annotations

import json
import math
from typing import Any

from .readings import Reading
from .windows import MUSE, MUSE_LIMIT, SEVEN_DAY

#: The `source` of a stored Muse reading.
SOURCE = "muse-usage"
#: The outcome of a reply with no usage data, and its fixed words.
NO_DATA = "no-data"
NO_DATA_REASON = ("Muse sent no usage data; it can do that before the first use in a "
                  "new window")

_SCHEMA = 1
_SLACK_S = 60.0
_WEEKLY = "weekly"
_WINDOW = "window"


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if math.isfinite(value) else None


def _length(value: Any) -> int | None | bool:
    """`windowDurationMins` as minutes, None when absent, False when it does not read."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= SEVEN_DAY:
        return False
    return value


def _window(part: Any, *, slot: str, minutes: int | None, as_of: float,
            observed_at: float, plan_type: str | None) -> Reading | None:
    if not isinstance(part, dict):
        return None
    used = _number(part.get("usedPercent"))
    reset_ms = _number(part.get("resetsAtMs"))
    if used is None or used < 0 or reset_ms is None or reset_ms <= 0:
        return None
    resets_at = reset_ms / 1000
    if minutes is not None and resets_at > as_of + minutes * 60 + _SLACK_S:
        return None
    return Reading(harness=MUSE, limit_id=MUSE_LIMIT, window_minutes=minutes, slot=slot,
                   used_percent=used, resets_at=resets_at, observed_at=observed_at,
                   source=SOURCE, plan_type=plan_type)


def decode(stdout: Any, *, observed_at: float, usage_account_id: str,
           source_root: str) -> Any:
    """`muse usage --json`'s stdout as readings (a `limit_commands.Decoded`)."""
    from .limit_commands import Decoded

    text = stdout.decode("utf-8") if isinstance(stdout, (bytes, bytearray)) else stdout
    reply = json.loads(text or "")
    if not isinstance(reply, dict) or reply.get("schemaVersion") != _SCHEMA \
            or isinstance(reply.get("schemaVersion"), bool):
        return Decoded()
    allowance = reply.get("allowance")
    if allowance is None:
        return Decoded(outcome=NO_DATA)
    if not isinstance(allowance, dict):
        return Decoded()
    as_of_ms = _number(reply.get("asOfMs"))
    as_of = as_of_ms / 1000 if as_of_ms is not None else float(observed_at)
    tier = reply.get("tier")
    plan_type = tier if isinstance(tier, str) and tier else None
    found: list[Reading] = []
    left_out: list[str] = []
    for slot in (_WEEKLY, _WINDOW):
        part = allowance.get(slot)
        if part is None:
            continue
        minutes: int | None | bool = SEVEN_DAY
        if slot == _WINDOW:
            minutes = _length(part.get("windowDurationMins")) if isinstance(part, dict) else None
        reading = None if minutes is False else _window(
            part, slot=slot, minutes=minutes, as_of=as_of,  # type: ignore[arg-type]
            observed_at=float(observed_at), plan_type=plan_type)
        if reading is None:
            left_out.append(slot)
        else:
            found.append(reading)
    return Decoded(readings=tuple(found), left_out=tuple(left_out))


__all__ = ["NO_DATA", "NO_DATA_REASON", "SOURCE", "decode"]
