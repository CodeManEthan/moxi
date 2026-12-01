"""How memory shows a time to a person: `show(at)`.

Every time memory prints for a person goes through `show`, which hands it to the core's
formatter (`moxi.times.moment`), so it follows the time settings: the zone and the 12- or
24-hour clock. Machine-readable output (`--json`, stored times, the `--around` time handed
to `moxi sessions read`) is ISO 8601 in UTC instead and does not come through here.
"""

from __future__ import annotations

from moxi import times

#: Shown for a time that isn't known.
NONE = "-"


def show(at: float | None) -> str:
    """Seconds since the epoch as a full time to the minute in the time settings
    (`2026-11-08 19:12` or `2026-11-08 7:12 PM`); `-` for None."""
    return NONE if at is None else times.moment(at)


__all__ = ["show"]
