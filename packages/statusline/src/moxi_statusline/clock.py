"""The one place statusline turns a moment into a stored stamp.

Every time the module writes to a file (when the saved line was kept, when setup's answer
was recorded) goes through `stamp`, as UTC ISO 8601. A time shown to a person goes
through `moxi.times` instead, in the time settings' zone and clock.
"""

import time

__all__ = ["stamp"]


def stamp(when: float | None = None) -> str:
    """`when` (default now), in seconds since the epoch, as UTC ISO 8601 to the second:
    `2026-11-08T14:03:09Z`."""
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() if when is None  # noqa: MX7 -- a stored UTC stamp
                                                           else when))
