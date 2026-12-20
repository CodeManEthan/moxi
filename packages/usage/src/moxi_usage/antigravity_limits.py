"""Antigravity's limits, read from `agy usage --json`.

The reply's top-level `status` must be `SUCCESS`; any other is the `failed`
outcome. Its rows come from `command.data.groups[].buckets[]`. A bucket has an
`id` (`gemini-weekly`, `3p-5h`), a `window` (`weekly` or `5h`), a
`remaining_fraction` from 0 to 1, a `reset_time` in UTC and `disabled`.

* A bucket's limit id is its `id` with `-weekly` or `-5h` taken off the end:
  `gemini`, Antigravity's main limit, and `3p`, its Claude and GPT group. An id
  that does not end so, or whose rest is not `[a-z0-9_]{1,32}`, is left out by
  its id. So is a bucket whose window, id ending, fraction or reset does not read.
* `weekly` is 7 days, `5h` is 300 minutes.
* The used percent is `(1 - remaining_fraction) * 100`. A bucket with no
  `remaining_fraction` is stored with no percent.
* A bucket with no `reset_time`, or the epoch's zero time, is stored with no
  reset: an unused window.
* `disabled: true` is stored with no percent and no reset, and `extra`
  `{"disabled": true}`, whatever its fraction says.
* `extra` keeps the group's `name`. Group descriptions are not stored.
* A group with no buckets adds nothing.

`decode` gives the readings and the parts it left out; the reader row in
`limit_commands` runs the command.
"""

from __future__ import annotations

import json
import math
import re
from datetime import datetime
from typing import Any

from .readings import Reading
from .windows import ANTIGRAVITY, FIVE_HOUR, SEVEN_DAY

#: The `source` of a stored Antigravity reading.
SOURCE = "agy-usage"

_SUCCESS = "SUCCESS"
_WINDOWS = {"weekly": ("-weekly", SEVEN_DAY), "5h": ("-5h", FIVE_HOUR)}
_LIMIT_ID = re.compile(r"[a-z0-9_]{1,32}")


def _fraction(value: Any) -> float | None | bool:
    """`remaining_fraction`, None when absent, False when it does not read."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    value = float(value)
    if not math.isfinite(value) or not 0.0 <= value <= 1.0:
        return False
    return value


def _reset(value: Any) -> float | None | bool:
    """`reset_time` as epoch seconds, None when absent or the epoch's zero, False when
    it does not read."""
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        return False
    text = value.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        when = datetime.fromisoformat(text)
    except ValueError:
        return False
    if when.tzinfo is None or when.utcoffset() is None:
        return False
    seconds = when.timestamp()
    return None if seconds <= 0 else seconds


def _bucket(bucket: dict[str, Any], *, group: str | None,
            observed_at: float) -> Reading | None:
    bucket_id = bucket.get("id")
    window = bucket.get("window")
    if not isinstance(bucket_id, str) or window not in _WINDOWS:
        return None
    ending, minutes = _WINDOWS[window]
    if not bucket_id.endswith(ending):
        return None
    limit_id = bucket_id[:-len(ending)]
    if _LIMIT_ID.fullmatch(limit_id) is None:
        return None
    extra: dict[str, Any] = {}
    if group is not None:
        extra["group"] = group
    used: float | None = None
    resets_at: float | None = None
    if bucket.get("disabled") is True:
        extra["disabled"] = True
    else:
        fraction = _fraction(bucket.get("remaining_fraction"))
        reset = _reset(bucket.get("reset_time"))
        if fraction is False or reset is False:
            return None
        used = None if fraction is None else (1.0 - fraction) * 100.0
        resets_at = reset  # type: ignore[assignment]
    return Reading(harness=ANTIGRAVITY, limit_id=limit_id, window_minutes=minutes,
                   slot=window, used_percent=used, resets_at=resets_at,
                   observed_at=observed_at, source=SOURCE,
                   extra=json.dumps(extra, sort_keys=True) if extra else None)


def decode(stdout: Any, *, observed_at: float, usage_account_id: str,
           source_root: str) -> Any:
    """`agy usage --json`'s stdout as readings (a `limit_commands.Decoded`)."""
    from .limit_commands import FAILED, Decoded

    text = stdout.decode("utf-8") if isinstance(stdout, (bytes, bytearray)) else stdout
    reply = json.loads(text or "")
    if not isinstance(reply, dict):
        return Decoded()
    if reply.get("status") != _SUCCESS:
        return Decoded(outcome=FAILED)
    command = reply.get("command")
    data = command.get("data") if isinstance(command, dict) else None
    groups = data.get("groups") if isinstance(data, dict) else None
    if not isinstance(groups, list):
        return Decoded()
    found: list[Reading] = []
    left_out: list[str] = []
    for group in groups:
        if not isinstance(group, dict):
            continue
        name = group.get("name")
        buckets = group.get("buckets")
        if not isinstance(buckets, list):
            continue
        for bucket in buckets:
            if not isinstance(bucket, dict):
                continue
            reading = _bucket(bucket, group=name if isinstance(name, str) and name else None,
                              observed_at=float(observed_at))
            if reading is None:
                bucket_id = bucket.get("id")
                left_out.append(bucket_id if isinstance(bucket_id, str) and
                                _LIMIT_ID.fullmatch(bucket_id.replace("-", "_")) else "a bucket")
            else:
                found.append(reading)
    return Decoded(readings=tuple(found), left_out=tuple(left_out))


__all__ = ["SOURCE", "decode"]
