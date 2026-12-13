"""The silent-timer count: how long each timer has gone without a run line, counted in
awake time, and the doctor record of each timer that has gone silent.

Wall-clock time alone would read every sleep or suspend as silence, so the alert pass
counts awake time instead:

- For each timer services lists (every module's, and the user's written and wrapped
  adopted timers) whose unit is `active`, the count keeps the newest run line's time it
  has seen. A run line of any result is a tick, a switched-off one (`result: off`)
  included, since the gate writes one either way.
- Between two passes at most `AWAKE_GAP_S` apart, the gap is added to each timer's awake
  time without a tick; a newer run line sets it to zero. A longer gap (a sleep) adds
  nothing.
- A timer is silent when its awake time without a tick reaches `PERIODS` times its period
  and at least `FLOOR_S`. Its period is `every`; for an `at` schedule, the longest gap its
  times and days allow.
- A silent timer has the doctor record `silent <module>/<name>` of services, so `moxi
  doctor` shows it as a `fail` row. The record is cleared when the timer ticks again, or
  when it is gone or its unit is no longer active.

An adopted timer the gate doesn't wrap has no run lines and is left out, as is a timer
whose unit wasn't read. A daemon's own internal clock is not a timer unit, so this count
can't see it.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass

import moxi.doctor
from moxi import times

from . import state
from .rows import DAYS, MODULE, UserRow

#: The longest gap between two passes that counts as awake time, in seconds.
AWAKE_GAP_S = 30 * 60.0
#: A timer is silent after this many of its periods without a tick...
PERIODS = 3
#: ...and never before this many seconds.
FLOOR_S = 3600.0
#: The minutes in a week, the span an `at` schedule repeats over.
_WEEK_MINUTES = 7 * 24 * 60


@dataclass(frozen=True)
class Timer:
    """One timer the count watches: its row id `<module>/<name>`, its period in seconds,
    whether its unit is `active`, the newest run line's time (UTC text, None when the gate
    has written none), and the unit's log line (None when the backend gives none)."""

    id: str
    period_s: float
    active: bool
    last_at: str | None = None
    log: str | None = None


@dataclass(frozen=True)
class Count:
    """One timer's count as the record keeps it: the newest run line's time the count has
    seen, the awake seconds since, and whether its doctor record is written."""

    last_at: str | None
    awake_s: float = 0.0
    silent: bool = False

    def as_dict(self) -> dict:
        """The fields, as the alert record holds them."""
        return {"last_at": self.last_at, "awake_s": round(self.awake_s, 3),
                "silent": self.silent}


def from_record(value: object) -> dict[str, Count]:
    """The counts a record holds, by timer id; an entry that doesn't read is left out, so
    its count starts again."""
    out: dict[str, Count] = {}
    if not isinstance(value, Mapping):
        return out
    for key, entry in value.items():
        if not isinstance(key, str) or not isinstance(entry, Mapping):
            continue
        last_at, awake_s = entry.get("last_at"), entry.get("awake_s", 0.0)
        if last_at is not None and not isinstance(last_at, str):
            continue
        if isinstance(awake_s, bool) or not isinstance(awake_s, int | float):
            continue
        out[key] = Count(last_at, float(awake_s), silent=entry.get("silent") is True)
    return out


def as_record(counts: Mapping[str, Count]) -> dict[str, dict]:
    """The counts as the record holds them, by timer id in sorted order."""
    return {key: counts[key].as_dict() for key in sorted(counts)}


def period_s(every: object = None, at: object = None,
             days: object = None) -> float | None:
    """A schedule's period in seconds: `every` (`<n>m` or `<n>h`), or for `at` (`HH:MM`
    times) on `days` (all seven when None) the longest gap between two of its runs. None
    for a schedule that names neither."""
    if isinstance(every, str) and len(every) > 1 and every[:-1].isdigit():
        count = int(every[:-1])
        if every[-1] == "h":
            return count * 3600.0
        if every[-1] == "m":
            return count * 60.0
        return None
    if not at:
        return None
    try:
        minutes = sorted({int(t[:2]) * 60 + int(t[3:]) for t in at})
    except (TypeError, ValueError):
        return None
    on = [index for index, day in enumerate(DAYS) if days is None or day in days]
    moments = sorted(day * 24 * 60 + minute for day in on for minute in minutes)
    if not moments:
        return None
    gaps = [b - a for a, b in zip(moments, moments[1:])]
    gaps.append(moments[0] + _WEEK_MINUTES - moments[-1])
    return max(gaps) * 60.0


def timers(views: Iterable) -> list[Timer]:
    """The timers the count watches, from services' views (`verdict.views`): every timer
    row whose unit was read and whose schedule is known, apart from an adopted timer the
    gate doesn't wrap."""
    out = []
    for view in views:
        row, st = view.row, view.st
        if row.kind != "timer" or st is None:
            continue
        if isinstance(row, UserRow) and row.form == "adopted" and not state.is_wrapped(row):
            continue
        period = period_s(row.every, row.at, row.days)
        if period is None:
            continue
        line = {k: v for k, v in (st.last or {}).items() if k != "supervisor"}
        last_at = line.get("at")
        out.append(Timer(row.id, period, active=st.state == "active",
                         last_at=last_at if isinstance(last_at, str) else None,
                         log=st.log))
    return out


def is_silent(awake_s: float, period: float) -> bool:
    """True when `awake_s` without a tick is silence for a timer of period `period`."""
    return awake_s >= max(PERIODS * period, FLOOR_S)


def count(before: Mapping[str, Count], found: Sequence[Timer], *,
          gap_s: float | None) -> dict[str, Count]:
    """Each active timer's count after this pass, by id, from the last pass's counts and
    the seconds since that pass (`gap_s`, None when there was none). A timer that is gone
    or not active has no count."""
    adds = gap_s if gap_s is not None and 0 <= gap_s <= AWAKE_GAP_S else 0.0
    out: dict[str, Count] = {}
    for timer in found:
        if not timer.active:
            continue
        prev = before.get(timer.id)
        if prev is None or timer.last_at != prev.last_at:
            awake = 0.0
        else:
            awake = prev.awake_s + adds
        out[timer.id] = Count(timer.last_at, awake,
                              silent=is_silent(awake, timer.period_s))
    return out


def key(timer_id: str) -> str:
    """The doctor record's key for a silent timer."""
    return f"silent {timer_id}"


def text(timer: Timer, entry: Count) -> str:
    """The doctor record's words for a silent timer."""
    return (f"{timer.id} has not run in {times.duration(entry.awake_s)} of awake time "
            f"(it runs every {times.duration(timer.period_s)})")


def fix(timer: Timer) -> str:
    """What to run to see why: the unit's own log line, else `moxi services show`."""
    return timer.log or f"moxi services show {timer.id}"


def write_records(before: Mapping[str, Count], after: Mapping[str, Count],
                  found: Sequence[Timer], *,
                  record: Callable[..., None] = moxi.doctor.record,
                  clear: Callable[[str, str], None] = moxi.doctor.clear) -> None:
    """Write the doctor record of each timer silent after this pass, and clear the record
    of each that was silent and no longer is (it ticked, is gone, or is not active)."""
    by_id = {timer.id: timer for timer in found}
    for timer_id in sorted(after):
        entry = after[timer_id]
        if entry.silent:
            timer = by_id[timer_id]
            record(MODULE, text(timer, entry), key=key(timer_id), fix=fix(timer))
    for timer_id in sorted(before):
        if before[timer_id].silent and not (timer_id in after and after[timer_id].silent):
            clear(MODULE, key(timer_id))


__all__ = ["AWAKE_GAP_S", "FLOOR_S", "PERIODS", "Count", "Timer", "as_record", "count",
           "fix", "from_record", "is_silent", "key", "period_s", "text", "timers",
           "write_records"]
