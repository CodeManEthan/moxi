"""The handoff prompt: one prompt to an idle session shortly before its prompt cache
expires, asking it to write its handoff, for a launch with `handoff_before_expiry` on.

**The minutes.** `handoff_before_expiry.minutes` says how long before expiry the prompt
goes: 5 as shipped, read as 3 to 6 (`minutes`), a number outside as the nearest.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

#: The launch row that turns the prompt on, and the setting holding its minutes.
ROW = "handoff_before_expiry"
MINUTES_KEY = "handoff_before_expiry.minutes"
#: The minutes as shipped, and the least and the most the setting is read as.
MINUTES_DEFAULT = 5
MINUTES_MIN = 3
MINUTES_MAX = 6


def minutes(settings: Mapping[str, Any]) -> int:
    """How many minutes before expiry the prompt goes, from `settings`: the setting's
    whole number, read as the nearest of `MINUTES_MIN` to `MINUTES_MAX`; `MINUTES_DEFAULT`
    for a value that is no whole number."""
    try:
        value = settings[MINUTES_KEY]
    except KeyError:
        return MINUTES_DEFAULT
    if isinstance(value, bool) or not isinstance(value, int):
        return MINUTES_DEFAULT
    return max(MINUTES_MIN, min(MINUTES_MAX, value))


__all__ = [
    # keep-sorted start
    "MINUTES_DEFAULT",
    "MINUTES_KEY",
    "MINUTES_MAX",
    "MINUTES_MIN",
    "ROW",
    "minutes",
    # keep-sorted end
]
