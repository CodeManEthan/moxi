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
* **low** and **high** are the lowest and highest output a point any one climb ran at,
  and `low_cost` and `high_cost` the lowest and highest dollars a point. They need two
  climbs; with one or none they are None, and the reason says how many there were. The
  typical rate always comes with how many climbs there were, so no reader gets the one
  rate without knowing whether a range stands beside it.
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
    climbs_at = _climbs([r for r in found.held if r.used_percent is not None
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


def _climbs(known: Sequence[Reading]) -> list[tuple[Reading, Reading]]:
    """The climbs of a period's readings (oldest first, each with a percent): each from
    a reading to the first later one at least `CLIMB_POINTS` higher, the next starting
    where the last ended."""
    out: list[tuple[Reading, Reading]] = []
    if not known:
        return out
    start = known[0]
    for reading in known[1:]:
        if float(reading.used_percent) - float(start.used_percent) >= CLIMB_POINTS:
            out.append((start, reading))
            start = reading
    return out


def _per_point(spent: Spent, points: float) -> Rate:
    return Rate(output=spent.output / points,
                cost=None if spent.cost is None else spent.cost / points,
                complete=spent.complete)


def _range(climbs: Sequence[Climb]) -> tuple[Rate, Rate, str | None]:
    """The lowest and highest rate a point the climbs ran at, each measure on its own,
    and why there are none: fewer than two climbs."""
    if len(climbs) < 2:
        count = len(climbs)
        return (Rate(), Rate(),
                f"{count} climb{'' if count == 1 else 's'} of {CLIMB_POINTS:g} points or "
                "more in this window; a range needs 2")
    rates = [_per_point(climb.spent, climb.points) for climb in climbs]
    outputs = [rate.output for rate in rates]
    costs = [rate.cost for rate in rates if rate.cost is not None]
    complete = all(rate.complete for rate in rates)
    return (Rate(output=min(outputs), cost=min(costs) if costs else None, complete=complete),
            Rate(output=max(outputs), cost=max(costs) if costs else None, complete=complete),
            None)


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


__all__ = ["CLIMB_POINTS", "NOTE", "Climb", "PerPercent", "Rate", "Spent", "Summer",
           "per_percent"]
