"""`today_at`, a seed time that stays on today's date in a test's zone.

A test that writes a record meant to be today usually times it `now - age`. In the first
minutes after midnight that lands on yesterday. `today_at` keeps it on today in `zone`,
or in the process's local zone when none is given. It is `now - age_s` while the oldest
of the test's today-records, `oldest_s` before `now`, is still today; otherwise every age
is scaled by one factor, so the oldest lands halfway between midnight and `now` and the
records keep their order.
"""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo


def today_at(age_s: float, *, oldest_s: float, now: float, zone: str | None = None) -> float:
    """The time `age_s` seconds before `now`, kept on `now`'s date in `zone`, or the
    process's local zone when `zone` is None. `oldest_s` is the largest age of the records
    the test means to be today; give every one of them the same `oldest_s`, `now` and
    `zone`."""
    midnight = datetime.fromtimestamp(now, ZoneInfo(zone) if zone is not None else None).replace(
        hour=0, minute=0, second=0, microsecond=0
    ).timestamp()
    if now - oldest_s > midnight:
        return now - age_s
    return now - age_s * (now - midnight) / (2 * oldest_s)
