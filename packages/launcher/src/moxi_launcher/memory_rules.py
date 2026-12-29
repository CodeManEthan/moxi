"""Decide when a sequence of memory readings merits a message."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Literal

MINUTE_S = 60
GAP_S = 3 * MINUTE_S
GROWTH_S = 10 * MINUTE_S
DEFAULT_LOW_PERCENT = 10


@dataclass(frozen=True, kw_only=True)
class Reading:
    at: float
    total_mib: float
    available_mib: float
    critical: bool = False
    sessions: Mapping[str, float] | None = None
    starts_pass: bool = True
    ends_pass: bool = True


@dataclass(frozen=True)
class Signs:
    low: bool
    half_low: bool
    falling: bool
    growing: tuple[str, ...]

    @property
    def holds(self) -> bool:
        return self.low or self.falling or bool(self.growing)


@dataclass(frozen=True)
class Shortage:
    began_at: float
    last_sign_at: float
    first: Signs
    worsened: bool = False
    clear_passes: int = 0
    pass_clear: bool = False


@dataclass(frozen=True)
class Event:
    kind: Literal["warning", "worse", "over"]
    at: float
    began_at: float
    last_sign_at: float
    signs: Signs


@dataclass(frozen=True)
class Rules:
    history: tuple[Reading, ...] = ()
    shortage: Shortage | None = None


def _before(history: Sequence[Reading], at: float) -> Reading | None:
    return next((row for row in reversed(history) if row.at <= at), None)


def _falling(row: Reading, history: Sequence[Reading]) -> bool:
    if row.available_mib >= row.total_mib / 4:
        return False
    for age_s in (MINUTE_S, 20):
        old = _before(history, row.at - age_s)
        if old is None:
            return False
        fall_mib = old.available_mib - row.available_mib
        if fall_mib <= 0 or fall_mib * MINUTE_S < row.available_mib * (row.at - old.at):
            return False
    return True


def _growing(row: Reading, history: Sequence[Reading]) -> tuple[str, ...]:
    if not row.sessions:
        return ()
    snapshots = [old for old in history if old.sessions is not None]
    previous = [_before(snapshots, row.at - age_s) for age_s in (180, 120, 60)]
    if any(old is None for old in previous):
        return ()
    recent = [old.sessions or {} for old in previous if old is not None]
    past = [old.sessions or {} for old in snapshots if row.at - old.at <= GROWTH_S]
    growing = []
    for session, held_mib in row.sessions.items():
        if held_mib < row.total_mib / 5:
            continue
        if not past or held_mib - min(old.get(session, 0) for old in past) < row.total_mib / 10:
            continue
        series = [old.get(session, 0) for old in recent] + [held_mib]
        if all(b - a >= row.total_mib / 100 for a, b in zip(series, series[1:])):
            growing.append(session)
    return tuple(sorted(growing, key=lambda session: (-row.sessions[session], session)))


def _signs(row: Reading, history: Sequence[Reading], low_percent: float) -> Signs:
    low_mib = row.total_mib * low_percent / 100
    return Signs(
        low=row.critical or row.available_mib < low_mib,
        half_low=row.available_mib < low_mib / 2,
        falling=_falling(row, history),
        growing=_growing(row, history),
    )


def evaluate(readings: Sequence[Reading], *, state: Rules = Rules(),
             low_percent: float = DEFAULT_LOW_PERCENT) -> tuple[Rules, tuple[Event, ...]]:
    """Fold ordered readings into the shortage and its new messages.

    A pass is clear only if every reading in it is clear. A gap forgets the history
    and interrupts recovery. It does not give an ongoing shortage a second warning.
    """
    history = list(state.history)
    shortage = state.shortage
    events: list[Event] = []
    for row in readings:
        if history and (not 0 < row.at - history[-1].at <= GAP_S
                        or row.total_mib != history[-1].total_mib):
            history.clear()
            if shortage is not None:
                shortage = replace(shortage, clear_passes=0, pass_clear=False)
        history = [old for old in history if row.at - old.at <= GROWTH_S]
        signs = _signs(row, history, low_percent)
        history.append(row)
        if shortage is None:
            if signs.holds:
                shortage = Shortage(row.at, row.at, signs)
                events.append(Event("warning", row.at, row.at, row.at, signs))
            continue

        # A reading within the minute can invalidate the entire current pass.
        clear = (row.starts_pass or shortage.pass_clear) and not signs.holds
        clear = clear and row.available_mib > row.total_mib * 0.15
        clear_passes = shortage.clear_passes + int(row.ends_pass) if clear else 0
        last_sign_at = row.at if signs.holds else shortage.last_sign_at
        worse_now = (signs.low and not shortage.first.low
                     or signs.half_low and not shortage.first.half_low)
        worsened = shortage.worsened
        if worse_now and not worsened and row.at - shortage.began_at >= 2 * MINUTE_S:
            events.append(Event("worse", row.at, shortage.began_at, last_sign_at, signs))
            worsened = True
        if clear_passes >= 5:
            events.append(Event("over", row.at, shortage.began_at, last_sign_at, signs))
            shortage = None
        else:
            shortage = replace(shortage, last_sign_at=last_sign_at, worsened=worsened,
                               clear_passes=clear_passes, pass_clear=clear and not row.ends_pass)
    return Rules(tuple(history), shortage), tuple(events)
