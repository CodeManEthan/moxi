"""What a plan window's points cost: the token index summed against a window's readings.

`per_percent(harness, limit_id, minutes, *, now=None, env=None)` reads one window as
`moxi_usage.limits.current` does and answers what a point of it cost on this machine
(`PerPercent`):

* **typical** is the window so far: the harness's requests from the window's start
  (`opened`) up to the newest reading, over the newest reading's percent, in output
  tokens and dollars a point. None with its reason when the start is unknown or the newest
  percent is 0.
* **A climb** runs from a reading of the period to the first later reading at least
  `CLIMB_POINTS` higher, and the next climb starts at the reading where the last ended; a
  smaller rise left at the end makes no climb. Plan readings come in whole percents, so a
  smaller step is mostly rounding. Each climb sums the harness's requests between its two
  readings.
* **low** and **high** are the climbs that ran at the lowest and the highest output a
  point, each that one climb's output and dollars a point together. They need two
  climbs; with one or none they are None, and the reason says how many there were.
  The answer's `climb_count`, how many climbs there were, lets a caller tell whether a
  range is available beside the typical rate.
* **buys** is what the percent left (100 less the newest) buys at the typical, low and
  high rates.

Spend is summed against a window only where every request of the harness counts toward
it: the harness's main limit (`MAIN_LIMIT`). For another limit, such as a per-model weekly
cap, every figure is None and the reasons say so. With no index at this usage's version,
every figure is None too.

The plan's percent counts the whole account (other machines, the apps) and the index this
machine's requests alone, so this is what a point costs in this machine's work; `NOTE`
says so in the answer.

A span's requests are those the token index holds of the harness from its first instant,
included, to its last, excluded, as a report's `since` and `until` cut them, so the climbs
share no request. A sum holding unpriced tokens is not `complete`, and its cost is at
least what it shows; a rate resting on it is not complete either.

`periods(harness, limit_id, minutes, *, count=13, now=None, env=None)` answers the last
`count` periods of one window, the current one first, cut at its start (`opened`) and
stepped back by the window's duration (`Periods`). Each period carries every harness's
requests in it (`by_harness`) and up to the same elapsed point as the current period
(`to_elapsed`), so an earlier window's cost compares like with like with this one's so
far, and the percent it last stood at in the readings the store still holds, the reading
picked as `moxi_usage.limits.pick` picks a window's. A period that ended before the
window's oldest stored reading is `projected`: its cut is stepped back from today's and
was not read. `usual` is each harness's median over the closed periods, which needs three. For a
limit that is not the harness's main one, nothing is summed and `reason` says why.

Nothing here writes: the readings store and the index are read as they are.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from . import limits as plan
from .readings import Reading

#: The least rise, in points, that makes a climb.
CLIMB_POINTS = 3.0
#: How many periods `periods` answers unless asked, and the most it answers.
PERIODS_DEFAULT = 13
PERIODS_MAX = 53
#: How many closed periods a usual figure needs.
USUAL_MIN = 3
#: What the figures measure, said in each answer.
NOTE = ("the plan's percent counts the whole account (other machines and the apps) and the "
        "token index this machine's requests alone: this is what a point costs in this "
        "machine's work")
NOT_MAIN = "spend is summed only against the harness's main limit"
NO_INDEX = "there is no token index at this usage's version to read"


# --- results --------------------------------------------------------------------------

@dataclass(frozen=True, kw_only=True, slots=True)
class Spent:
    """The harness's requests in one span: their output tokens and their cost (None when
    none of it could be priced), `complete` false when any of it was unpriced or had a
    count the harness did not report."""

    output: int
    cost: float | None
    complete: bool

    def as_dict(self) -> dict[str, Any]:
        return {"output": self.output, "cost": self.cost, "complete": self.complete}


@dataclass(frozen=True, kw_only=True, slots=True)
class Climb:
    """One climb: from one reading to the next at least `CLIMB_POINTS` higher, the points
    it rose and what the requests between them spent. Times are epoch seconds."""

    start: float
    end: float
    points: float
    spent: Spent

    def as_dict(self) -> dict[str, Any]:
        return {"from": plan.iso(self.start), "to": plan.iso(self.end),
                "points": self.points, **self.spent.as_dict()}


@dataclass(frozen=True, kw_only=True, slots=True)
class Rate:
    """A rate a point, or what the points left buy at it: output tokens and dollars,
    each None where it cannot be said, and `complete` false when a sum it rests on
    is."""

    output: float | None = None
    cost: float | None = None
    complete: bool = True

    def as_dict(self) -> dict[str, Any]:
        return {"output": self.output, "cost": self.cost, "complete": self.complete}


@dataclass(frozen=True, kw_only=True, slots=True)
class PerPercent:
    """`per_percent()`'s answer (module doc): the window, its newest percent and time,
    what the window so far spent (`spent`, None when it cannot be summed), the typical,
    low and high rates a point with the reasons any is None, the climbs, the points
    `left` and what they buy, and `NOTE`. Times are epoch seconds."""

    now: float
    harness: str
    limit_id: str
    window_minutes: int
    opened: float | None
    used_percent: float
    observed_at: float
    spent: Spent | None
    typical: Rate
    typical_reason: str | None
    low: Rate
    high: Rate
    range_reason: str | None
    climbs: tuple[Climb, ...]
    left: float
    buys: Mapping[str, Rate]

    def as_dict(self) -> dict[str, Any]:
        """JSON-ready, the answer of `/api/per-percent`: times as ISO 8601 UTC but
        `now`."""
        return {"now": self.now, "harness": self.harness, "limit_id": self.limit_id,
                "window_minutes": self.window_minutes, "opened": plan.iso(self.opened),
                "used_percent": self.used_percent, "at": plan.iso(self.observed_at),
                "spent": None if self.spent is None else self.spent.as_dict(),
                "typical": self.typical.as_dict(), "typical_reason": self.typical_reason,
                "low": self.low.as_dict(), "high": self.high.as_dict(),
                "range_reason": self.range_reason, "climb_count": len(self.climbs),
                "climbs": [climb.as_dict() for climb in self.climbs], "left": self.left,
                "buys": {name: rate.as_dict() for name, rate in self.buys.items()},
                "note": NOTE}


@dataclass(frozen=True, kw_only=True, slots=True)
class Period:
    """One period of a window: its start and reset (epoch seconds), whether it is the
    current one (`is_open`), each harness's sums over all of it (`by_harness`) and up to
    the current period's elapsed point (`to_elapsed`), each by harness name and None where
    spend is not summed, and the percent it last stood at in the stored readings, picked as
    `limits.pick` picks, or None."""

    opened: float
    resets_at: float
    is_open: bool
    by_harness: Mapping[str, Mapping[str, Any]] | None
    to_elapsed: Mapping[str, Mapping[str, Any]] | None
    used_percent: float | None

    def as_dict(self) -> dict[str, Any]:
        return {"opened": plan.iso(self.opened), "resets_at": plan.iso(self.resets_at),
                "open": self.is_open, "by_harness": _sums_list(self.by_harness),
                "to_elapsed": _sums_list(self.to_elapsed),
                "used_percent": self.used_percent}


@dataclass(frozen=True, kw_only=True, slots=True)
class Periods:
    """`periods()`'s answer (module doc): the periods, the current first; `elapsed_s`,
    how far into the current period `now` is; `usual`, each harness's median cost and
    output over the closed periods, whole and to the elapsed point (None with fewer than
    `USUAL_MIN` closed periods, or where spend is not summed); `reason`, why nothing is
    summed; `history_days`, the days of readings the store keeps; and `projected`, true
    when a period ended before the window's oldest stored reading."""

    now: float
    harness: str
    limit_id: str
    window_minutes: int
    elapsed_s: float
    periods: tuple[Period, ...]
    usual: Mapping[str, Mapping[str, float | None]] | None
    reason: str | None
    history_days: float
    projected: bool

    def as_dict(self) -> dict[str, Any]:
        """JSON-ready, the answer of `/api/periods`: times as ISO 8601 UTC but `now`."""
        return {"now": self.now, "harness": self.harness, "limit_id": self.limit_id,
                "window_minutes": self.window_minutes, "elapsed_s": self.elapsed_s,
                "periods": [found.as_dict() for found in self.periods],
                "usual": None if self.usual is None else [
                    {"harness": name, **values} for name, values in self.usual.items()],
                "reason": self.reason, "history_days": self.history_days,
                "projected": self.projected}


def _sums_list(found: Mapping[str, Mapping[str, Any]] | None) -> list[dict[str, Any]] | None:
    return None if found is None else [{"harness": name, **values}
                                       for name, values in found.items()]


# --- the reads ------------------------------------------------------------------------

def per_percent(harness: str, limit_id: str, minutes: int, *, now: float | None = None,
                env: Mapping[str, str] | None = None) -> PerPercent | None:
    """What a point of one window cost on this machine (module doc). None where
    `moxi_usage.limits.current` answers None: no reading of the window, Claude without
    turns, or a row that is not `fresh`. Raises ValueError for a harness with no limits,
    `moxi.store.StoreTooNew` for a store or an index a newer usage wrote, and
    `moxi.config.ConfigError` when usage's config cannot be read."""
    found = plan.current(harness, limit_id, minutes, now=now, env=env)
    if found is None:
        return None
    now, row, winner = found.now, found.row, found.last
    used = float(winner.used_percent)
    left = max(0.0, 100.0 - used)
    climbs_at = climb_pairs([r for r in found.held if r.used_percent is not None
                             and r.observed_at <= winner.observed_at])
    reason = None
    if limit_id != plan.MAIN_LIMIT[harness]:
        reason = NOT_MAIN
    elif not _readable(env):
        reason = NO_INDEX
    if reason is not None:
        none = Rate()
        return PerPercent(now=now, harness=harness, limit_id=limit_id,
                          window_minutes=int(winner.window_minutes), opened=row.opened,
                          used_percent=used, observed_at=winner.observed_at, spent=None,
                          typical=none, typical_reason=reason, low=none, high=none,
                          range_reason=reason, climbs=(), left=left,
                          buys=dict.fromkeys(("typical", "low", "high"), none))
    summer = Summer(harness, env=env)
    spent, typical, typical_reason = None, Rate(), None
    if row.opened is None:
        typical_reason = "when the window opened is unknown"
    elif used <= 0:
        typical_reason = "the window shows no use yet"
    if row.opened is not None:
        spent = summer.between(row.opened, winner.observed_at)
        if typical_reason is None:
            typical = _per_point(spent, used)
    climbs = tuple(Climb(start=start.observed_at, end=end.observed_at,
                         points=float(end.used_percent) - float(start.used_percent),
                         spent=summer.between(start.observed_at, end.observed_at))
                   for start, end in climbs_at)
    low, high, range_reason = _range(climbs)
    buys = {name: _buys(rate, left) for name, rate in
            (("typical", typical), ("low", low), ("high", high))}
    return PerPercent(now=now, harness=harness, limit_id=limit_id,
                      window_minutes=int(winner.window_minutes), opened=row.opened,
                      used_percent=used, observed_at=winner.observed_at, spent=spent,
                      typical=typical, typical_reason=typical_reason, low=low, high=high,
                      range_reason=range_reason, climbs=climbs, left=left, buys=buys)


def periods(harness: str, limit_id: str, minutes: int, *, count: int = PERIODS_DEFAULT,
            now: float | None = None, env: Mapping[str, str] | None = None,
            ) -> Periods | None:
    """The last `count` periods of one window (module doc). None where `per_percent`
    answers None, and when the window's start is unknown, since no period can be cut
    without it. Raises ValueError for a `count` outside 1 to `PERIODS_MAX`, and as
    `per_percent` does."""
    if isinstance(count, bool) or not isinstance(count, int) or not (
            1 <= count <= PERIODS_MAX):
        raise ValueError(f"count is a number of periods, 1 to {PERIODS_MAX}")
    found = plan.current(harness, limit_id, minutes, now=now, env=env)
    if found is None or found.row.opened is None:
        return None
    now, winner = found.now, found.last
    duration = int(winner.window_minutes) * 60
    opened = float(found.row.opened)
    elapsed = min(now, float(winner.resets_at)) - opened
    starts = [opened - k * duration for k in range(count)]
    reason = None if limit_id == plan.MAIN_LIMIT[harness] else NOT_MAIN
    whole = to_elapsed = None
    if reason is None:
        from . import reports

        sums = reports.harness_sums(
            [span for start in starts
             for span in ((start, start + duration), (start, start + elapsed))], env=env)
        if sums is None:
            reason = NO_INDEX
        else:
            whole = [_cut(item) for item in sums[0::2]]
            to_elapsed = [_cut(item) for item in sums[1::2]]
    oldest = min(r.observed_at for r in found.found)
    out = tuple(Period(opened=start, resets_at=start + duration, is_open=k == 0,
                       by_harness=None if whole is None else whole[k],
                       to_elapsed=None if to_elapsed is None else to_elapsed[k],
                       used_percent=_last_percent(harness, found.found, start + duration,
                                                  duration, now))
                for k, start in enumerate(starts))
    usual = None if whole is None else _usual(whole[1:], to_elapsed[1:])
    return Periods(now=now, harness=harness, limit_id=limit_id,
                   window_minutes=int(winner.window_minutes), elapsed_s=elapsed,
                   periods=out, usual=usual, reason=reason,
                   history_days=found.history_days,
                   projected=any(start + duration <= oldest for start in starts))


def _cut(by: Mapping[str, Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """Each harness's sums as a period carries them: cost (None when unknown), output,
    requests and complete."""
    return {name: {"cost": float(row["cost"]) if _number(row.get("cost")) else None,
                   "output": int(row.get("output") or 0),
                   "requests": int(row.get("requests") or 0),
                   "complete": bool(row.get("complete", True))}
            for name, row in by.items()}


def _last_percent(harness: str, found: Sequence[Reading], resets_at: float,
                  duration: float, now: float) -> float | None:
    """The percent the period that resets at `resets_at` last stood at: of the stored
    readings whose reset lies within half the duration of it, the one `limits.pick`
    takes at the newest of them, or at `now` when that is sooner. For the current period
    that is the reading `limits.current` takes."""
    held = [r for r in found if r.resets_at is not None and r.used_percent is not None
            and abs(r.resets_at - resets_at) <= duration / 2]
    if not held:
        return None
    at = min(now, max(r.observed_at for r in held))
    return float(plan.pick(harness, held, at).used_percent)


def _usual(whole: Sequence[Mapping[str, Mapping[str, Any]]],
           to_elapsed: Sequence[Mapping[str, Mapping[str, Any]]],
           ) -> dict[str, dict[str, float | None]] | None:
    """Each harness's median cost and output over the closed periods, whole and to the
    elapsed point; None with fewer than `USUAL_MIN` of them. A median of costs is over
    the periods whose cost is known, None with fewer than `USUAL_MIN` of those."""
    if len(whole) < USUAL_MIN:
        return None
    out = {}
    for name in whole[0]:
        out[name] = {"cost": _median([p[name]["cost"] for p in whole]),
                     "output": _median([p[name]["output"] for p in whole]),
                     "cost_to_elapsed": _median([p[name]["cost"] for p in to_elapsed]),
                     "output_to_elapsed": _median([p[name]["output"] for p in to_elapsed])}
    return out


def _median(values: Sequence[float | None]) -> float | None:
    known = sorted(float(value) for value in values if value is not None)
    if len(known) < USUAL_MIN:
        return None
    middle = len(known) // 2
    return known[middle] if len(known) % 2 else (known[middle - 1] + known[middle]) / 2


def climb_pairs(known: Sequence[Any]) -> list[tuple[Any, Any]]:
    """The climbs of a period's readings (oldest first, each with a percent): each from
    a reading to the first later one at least `CLIMB_POINTS` higher, the next starting
    where the last ended. A reset change or lower counter starts another partition."""
    out: list[tuple[Any, Any]] = []
    if not known:
        return out
    start = known[0]
    for reading in known[1:]:
        start_reset = _reading_field(start, "resets_at")
        reset = _reading_field(reading, "resets_at")
        start_percent = _reading_field(start, "used_percent")
        percent = _reading_field(reading, "used_percent")
        if (start_reset is None or reset is None
                or float(start_reset) != float(reset)
                or float(percent) < float(start_percent)):
            start = reading
            continue
        if float(percent) - float(start_percent) >= CLIMB_POINTS:
            out.append((start, reading))
            start = reading
    return out


def _reading_field(reading: Any, name: str) -> Any:
    if hasattr(reading, name):
        return getattr(reading, name)
    return reading[name]


def _per_point(spent: Spent, points: float) -> Rate:
    return Rate(output=spent.output / points,
                cost=None if spent.cost is None else spent.cost / points,
                complete=spent.complete)


def _range(climbs: Sequence[Climb]) -> tuple[Rate, Rate, str | None]:
    """The rates a point of the climbs that ran at the lowest and the highest output a
    point, each one climb's output and cost (the first such climb on a tie), and why
    there are none: fewer than two climbs."""
    if len(climbs) < 2:
        count = len(climbs)
        return (Rate(), Rate(),
                f"{count} climb{'' if count == 1 else 's'} of {CLIMB_POINTS:g} points or "
                "more in this window; a range needs 2")
    rates = [_per_point(climb.spent, climb.points) for climb in climbs]
    return (min(rates, key=lambda rate: rate.output),
            max(rates, key=lambda rate: rate.output), None)


def _buys(rate: Rate, left: float) -> Rate:
    return Rate(output=None if rate.output is None else rate.output * left,
                cost=None if rate.cost is None else rate.cost * left,
                complete=rate.complete)


# --- the index ------------------------------------------------------------------------

def _readable(env: Mapping[str, str] | None) -> bool:
    from . import reports

    return reports.readable(env)


class Summer:
    """Sums one harness's requests in spans of the token index as it is, with one model
    table for every span. `between(since, until)` is the requests from `since`, included,
    to `until`, excluded."""

    def __init__(self, harness: str | None, *, env: Mapping[str, str] | None = None):
        from . import models

        self.harness = harness
        self.env = env
        self.table = models.table(env)

    def between(self, since: float, until: float) -> Spent:
        return self.sums(since, until)[0]

    def sums(self, since: float, until: float) -> tuple[Spent, dict[str, Any]]:
        """The span's `Spent`, and the report's whole total, with its `requests`."""
        from . import reports

        if not until > since:
            return Spent(output=0, cost=0.0, complete=True), {"requests": 0, "output": 0}
        total = reports.read("models", since=since, until=until, harness=self.harness,
                             env=self.env, table=self.table).as_dict()["total"]
        cost = total.get("cost")
        return (Spent(output=int(total.get("output") or 0),
                      cost=float(cost) if _number(cost) else None,
                      complete=bool(total.get("complete", True))), total)


def _number(value: Any) -> bool:
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value))


__all__ = ["CLIMB_POINTS", "NOTE", "PERIODS_DEFAULT", "PERIODS_MAX", "USUAL_MIN", "Climb",
           "PerPercent", "Period", "Periods", "Rate", "Spent", "Summer", "per_percent",
           "periods"]
