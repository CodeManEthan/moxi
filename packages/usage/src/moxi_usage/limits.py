"""Limits: how much of each plan window is used, when it resets, and when it fills.

`limits(*, harness=None, now=None, pull=True)` answers from the readings store
(`moxi_usage.readings`), after bringing it up to date:

* **Codex, between passes**: the newest rollout by mtime is read backward for the
  readings written since the store's newest one from it.
* **Codex, a pull**: when the newest Codex reading is older than `limits.codex_pull_after_s`
  seconds and turns is installed, turns' `codex_rate_limits(timeout_s=3)` asks a live Codex
  host or a short-lived app-server for one more. A pull that fails, or turns absent,
  leaves the stored readings in place, and each Codex row older than the threshold says
  why no newer reading came. A failed pull's time is kept in the store's `meta`, and no
  pull is tried again until `limits.codex_pull_after_s` has passed since it.
* **Claude** readings come only from turns' `usage` event (`moxi_usage.listeners`), so
  with turns absent Claude's rows are `unavailable`, "turns is not installed".

Then one row per window, a window being `(harness, limit_id, window_minutes)`:

* **Picking.** Claude: among readings with a future `resets_at` and a known percent, the
  latest `resets_at` wins, so an idle session's old number never passes for fresh. Among
  those, the newest reading decides; a higher percent wins only among readings observed
  within `TIE_WINDOW_S` of the newest, so a counter cleared mid-window (its reset time
  unmoved) shows its new number. With none, the newest reading's state. Codex: the newest
  `observed_at`, from either source. A reading in another slot never moves a window's
  row: a 7-day reading in `primary` is the 7-day row's, and the 5-hour row keeps its own.
* **States.** `fresh`, `reset` or `unavailable`, the last two with a reason: no
  `resets_at` is `reset` (the harness reports none just after a five-hour reset), `now`
  at or past `resets_at` is `reset`, no percent is `unavailable` (a reading with neither,
  such as a spend limit in dollars, too).
* **Projection.** For a `fresh` row with at least 3 readings of its window's current
  period in the last `limits.projection_minutes`, a least-squares line of percent over
  time gives `full_at`, the time the window reaches 100%. A projection never fits across
  a reset: a reading is in the winner's period when its `resets_at` lies within half the
  window's duration of the winner's. `full_at` is given only when it falls before the
  reset, else None with "resets first".
* **The start.** `opened` is the reset less the window's duration: the start of a window
  of that length ending at that reset. A window is never said to have opened at or after
  a time it was already read at, nor from one reading that shows no use: `opened` is None
  when the reset or the duration is unknown, when that start is not earlier than the
  period's first reading, and for a window at 0% whose period holds one reading. An
  unused Codex window reports a reset that moves with the clock, and both cases catch it.

Readings older than `limits.history_days` are pruned here when the last prune is over an
hour old. Nothing here reads the clock but `limits()` and `window()` with no `now`.

`window(harness, limit_id, minutes, *, now=None)` reads one window alone: its row, picked
as `limits()` picks it, and the readings of the row's period. It is a pure read: it opens
the store only when it exists, and never creates it, prunes, reads a rollout or pulls.

`readings(harness, limit_id, minutes, *, now=None)` reads one window as `window()` does,
and answers its current period's readings with three paces (`Readings`):

* **recent** is the projection above, unchanged: the line fitted through the period's
  readings of the last `limits.projection_minutes` counted back from now. It is the one
  basis that runs from now (`from` is `now`), and its fill time is the row's `full_at`.
* **day** is the rise from the newest reading at or before 24 hours before the newest
  reading, to the newest reading; with no reading of the period that old, from 0 at
  `opened`. **window** is the rise from 0 at `opened` to the newest reading. Both run
  forward from the newest reading (`from` is `newest`), since no reading says where the
  window stands between it and now: the percent at the reset is the newest percent plus
  the rate times the hours from the newest reading to the reset, at most 100.

`needed_per_hour` is the percent left over the hours from the newest reading to the reset.
The newest reading is the row's own, the one `limits()` picks.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

from moxi_sessions.api import UNKNOWN

from . import readings as store
from .readings import CLAUDE, CODEX, FIVE_HOUR, SEVEN_DAY, Reading
# The row states, labels and main limits live in `windows`, which the status line segment
# loads alone; they are imported back here so callers find them where they always have.
from .windows import (FRESH, LABELS, MAIN_LIMIT, NO_PERCENT, RESET, ROW_STATES,
                      UNAVAILABLE, label, row_state)

if TYPE_CHECKING:
    import sqlite3

log = logging.getLogger("moxi.usage")

HARNESSES = (CLAUDE, CODEX)

#: Seconds turns' Codex pull may take.
PULL_TIMEOUT = 3.0
#: Seconds between prunes made by `limits()`.
PRUNE_EVERY = 3600.0
#: Readings a projection needs.
MIN_FIT = 3
#: Seconds in the day pace's day.
DAY_S = 86_400.0
#: Seconds before a window's newest reading within which a higher percent still wins a
#: tie on the reset time: sessions reporting at nearly the same time may lag each other.
#: An older reading never wins on percent, since a counter can be cleared mid-window
#: without its reset time moving.
TIE_WINDOW_S = 15 * 60.0
#: Where a key splits into words: an underscore, a hyphen, or a lower-case letter
#: followed by a capital.
_WORDS = re.compile(r"[_-]|(?<=[a-z])(?=[A-Z])")
#: Slack, in seconds, between a rollout's mtime and the time on its newest reading.
_MTIME_SLACK = 60.0

NO_TURNS = "turns is not installed"


# --- results --------------------------------------------------------------------------

@dataclass(frozen=True, kw_only=True, slots=True)
class Row:
    """One window, in one state (`fresh`, `reset` or `unavailable`, with `reason` for the
    last two), from its winning reading.

    What the reading gives (`window_minutes`, `slot`, `used_percent`, `resets_at`,
    `observed_at` in epoch seconds, `age_s`, `source`, `session_id`, `plan_type`)
    is `UNKNOWN` where the reading did not say, and all of it where no reading was found;
    the state and `reason` say which. `age_s` is `now - observed_at`. `full_at` is
    the projection's time the window reaches 100%, None with `projection` saying why
    there is none; `fit` counts the readings it fitted. `opened` is when the window
    started, None when the readings cannot say (module doc). `reason` and `note` are
    None when there is nothing to say; `note` says why no newer reading came when one was wanted.
    `extra` holds what else the reading said (a spend limit's dollars, say);
    `dollars(extra)` picks the dollar figures out of it.
    """

    harness: str
    limit_id: str
    window_minutes: Any = UNKNOWN
    label: str
    state: str
    reason: str | None = None
    slot: Any = UNKNOWN
    used_percent: Any = UNKNOWN
    resets_at: Any = UNKNOWN
    observed_at: Any = UNKNOWN
    age_s: Any = UNKNOWN
    source: Any = UNKNOWN
    session_id: Any = UNKNOWN
    plan_type: Any = UNKNOWN
    full_at: float | None = None
    projection: str | None = None
    fit: int = 0
    opened: float | None = None
    note: str | None = None
    extra: Mapping[str, Any] = field(default_factory=dict)

    @property
    def window(self) -> tuple[str, str, Any]:
        return (self.harness, self.limit_id, self.window_minutes)

    def as_dict(self) -> dict[str, Any]:
        """JSON-ready: times as ISO 8601 UTC, and an `UNKNOWN` value left out and named
        in `"unknown"`."""
        out: dict[str, Any] = {
            "harness": self.harness, "limit_id": self.limit_id,
            "window_minutes": self.window_minutes, "label": self.label,
            "state": self.state, "reason": self.reason, "slot": self.slot,
            "used_percent": self.used_percent, "resets_at": iso(self.resets_at),
            "observed_at": iso(self.observed_at), "age_s": self.age_s,
            "source": self.source, "session_id": self.session_id,
            "plan_type": self.plan_type, "full_at": iso(self.full_at),
            "projection": self.projection, "fit": self.fit, "opened": iso(self.opened),
            "note": self.note,
            "extra": dict(self.extra),
        }
        unknown = [name for name, value in out.items() if value is UNKNOWN]
        for name in unknown:
            del out[name]
        if unknown:
            out["unknown"] = unknown
        return out


@dataclass(frozen=True, kw_only=True, slots=True)
class Pull:
    """What `limits()` did about a stale Codex reading: `tried` the pull or not (turns
    absent), `ok` when it brought a reading, `added` new rows, `via` turns' route
    (`host` or `app-server`), and `reason` when it brought none."""

    tried: bool
    ok: bool
    reason: str | None = None
    via: str | None = None
    added: int = 0

    def as_dict(self) -> dict[str, Any]:
        return {"tried": self.tried, "ok": self.ok, "reason": self.reason, "via": self.via,
                "added": self.added}


@dataclass(frozen=True, kw_only=True, slots=True)
class Limits:
    """`limits()`'s answer: the rows at `now`, Claude's then Codex's; the Codex pull
    when one was wanted; and `notes`, the problems met on the way."""

    now: float
    rows: tuple[Row, ...]
    pull: Pull | None = None
    notes: tuple[str, ...] = ()

    def of(self, harness: str) -> list[Row]:
        """The rows of one harness."""
        return [row for row in self.rows if row.harness == harness]

    def as_dict(self) -> dict[str, Any]:
        return {"now": iso(self.now), "rows": [row.as_dict() for row in self.rows],
                "pull": None if self.pull is None else self.pull.as_dict(),
                "notes": list(self.notes)}


@dataclass(frozen=True, kw_only=True, slots=True)
class Pace:
    """One basis of a window's pace (`readings()`): `basis` (`recent`, `day` or
    `window`), `start` (epoch seconds) where its line starts, `per_hour` (percent an
    hour), `at_reset` (the percent it lands on at the reset, at most 100), `full_at`
    (epoch seconds when it reaches 100, if before the reset), `fitted` (how many readings
    it rests on), `start_from` (`now` or `newest`: where its projection runs from) and
    `reason`, why a figure is None. A basis whose start or end is unknown has every
    figure None."""

    basis: str
    start_from: str
    start: float | None = None
    per_hour: float | None = None
    at_reset: float | None = None
    full_at: float | None = None
    fitted: int = 0
    reason: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {"basis": self.basis, "from": self.start_from, "since": iso(self.start),
                "per_hour": self.per_hour, "at_reset": self.at_reset,
                "full_at": iso(self.full_at), "readings": self.fitted,
                "reason": self.reason}


@dataclass(frozen=True, kw_only=True, slots=True)
class Readings:
    """`readings()`'s answer: one window's current period at `now`. `used_percent` and
    `observed_at` are the newest reading's, the one the row is from; `points` are the
    period's readings as `(observed_at, used_percent)`, the oldest first; `level_since`
    is when the oldest reading at the newest percent was read; `recent_minutes` is the
    setting the recent pace fits over; `paces` are the recent, day and window paces; and
    `needed_per_hour` is the percent an hour that would use what is left by the reset.
    Times are epoch seconds."""

    now: float
    harness: str
    limit_id: str
    window_minutes: int
    opened: float | None
    resets_at: float
    used_percent: float
    observed_at: float
    points: tuple[tuple[float, float | None], ...]
    level_since: float
    recent_minutes: int
    paces: tuple[Pace, ...]
    needed_per_hour: float | None

    def as_dict(self) -> dict[str, Any]:
        """JSON-ready: times as ISO 8601 UTC but `now`; the answer of `/api/readings`."""
        return {"now": self.now, "harness": self.harness, "limit_id": self.limit_id,
                "window_minutes": self.window_minutes, "opened": iso(self.opened),
                "resets_at": iso(self.resets_at), "used_percent": self.used_percent,
                "at": iso(self.observed_at),
                "readings": [{"at": iso(at),
                              "used_percent": None if used is None else float(used)}
                             for at, used in self.points],
                "level_since": iso(self.level_since),
                "recent_minutes": self.recent_minutes,
                "paces": [pace.as_dict() for pace in self.paces],
                "needed_per_hour": self.needed_per_hour}


@dataclass(frozen=True, kw_only=True, slots=True)
class Current:
    """`current()`'s answer: one window's `fresh` row at `now`, the reading it is from
    (`last`), its period's readings, the oldest first (`held`), every stored reading of
    the window under the history cap (`found`), and the settings in force:
    `history_days` and `recent_minutes` (`limits.projection_minutes`)."""

    now: float
    row: Row
    last: Reading
    held: tuple[Reading, ...]
    found: tuple[Reading, ...]
    history_days: float
    recent_minutes: int


@dataclass(frozen=True, kw_only=True, slots=True)
class Window:
    """`window()`'s answer: one window's `row` at `now` and the readings of the row's
    period (`period`): how many (`count`), the reading the row is from (`last`) and the
    period's earliest (`first`), None when that is the row's own. With a row whose
    reset or duration is unknown there is no period: `count` is 0."""

    now: float
    row: Row
    last: Reading
    first: Reading | None = None
    count: int = 0


# --- the entry points -----------------------------------------------------------------

def limits(*, harness: str | None = None, now: float | None = None, pull: bool = True,
           env: Mapping[str, str] | None = None) -> Limits:
    """The limit rows of `harness` (`claude`, `codex`, or None for both) at `now`.

    Reads the newest Codex rollout, pulls through turns when `pull` and the newest Codex
    reading is stale, prunes when due, and picks a row per window (module doc). Raises
    ValueError for another harness, and `moxi.config.ConfigError` when usage's config
    cannot be read.
    """
    if harness is not None and harness not in HARNESSES:
        raise ValueError(f"{harness!r} is not a harness with limits; use claude or codex")
    from .settings import current

    now = time.time() if now is None else float(now)
    settings = current(env)
    days = float(settings["limits.history_days"])
    wanted = HARNESSES if harness is None else (harness,)
    notes: list[str] = []
    pulled: Pull | None = None
    conn = store.open_store(env)
    try:
        done = store.last_prune(conn)
        if done is None or now - done >= PRUNE_EVERY:
            store.prune_store(conn, now=now, days=days)
        if CODEX in wanted:
            notes.extend(_read_rollout(conn, now=now, days=days, env=env))
            if pull:
                pulled = _maybe_pull(conn, now=now, days=days,
                                     after=float(settings["limits.codex_pull_after_s"]))
        found = _stored(conn, wanted, store.cutoff(now, days))
    finally:
        conn.close()
    turns = _turns_available()
    rows: list[Row] = []
    for name in wanted:
        if name == CLAUDE and not turns:
            rows.extend(_missing(CLAUDE, minutes, NO_TURNS)
                        for minutes in (FIVE_HOUR, SEVEN_DAY))
            continue
        rows.extend(harness_rows(name, found.get(name, []), now=now, days=days,
                                 projection_minutes=float(
                                     settings["limits.projection_minutes"])))
    if pulled is not None and not pulled.ok:
        after = float(settings["limits.codex_pull_after_s"])
        rows = [_with_note(row, now, after, pulled.reason) for row in rows]
    return Limits(now=now, rows=tuple(rows), pull=pulled, notes=tuple(notes))


def window(harness: str, limit_id: str, minutes: int, *, now: float | None = None,
           env: Mapping[str, str] | None = None) -> Window | None:
    """One window, `(harness, limit_id, minutes)`, at `now`, from the readings store as
    it is: the row `limits()` would pick for it and the readings of the row's period.

    None when the store holds no reading of the window under the history cap: no store
    yet, a store an older usage wrote, or Claude with turns absent, whose rows `limits()`
    answers `unavailable`. Nothing is written: the store is not created, brought up to
    date or pruned, no rollout is read and nothing is pulled. Raises ValueError for
    another harness, `moxi.store.StoreTooNew` for a store a newer usage wrote, and
    `moxi.config.ConfigError` when usage's config cannot be read.
    """
    now = time.time() if now is None else float(now)
    loaded = _window_readings(harness, limit_id, minutes, now=now, env=env)
    if loaded is None:
        return None
    found, settings = loaded
    row = window_row(harness, found, now=now,
                     projection_minutes=float(settings["limits.projection_minutes"]))
    winner = pick(harness, found, now)
    readings = period(found, winner)
    first = readings[0] if readings and readings[0] != winner else None
    return Window(now=now, row=row, last=winner, first=first, count=len(readings))


def _window_readings(harness: str, limit_id: str, minutes: int, *, now: float,
                     env: Mapping[str, str] | None,
                     ) -> tuple[list[Reading], Mapping[str, Any]] | None:
    """The stored readings of one window under the history cap, with usage's settings;
    None where `window()` answers None. Opens the store only when it exists and writes
    nothing."""
    if harness not in HARNESSES:
        raise ValueError(f"{harness!r} is not a harness with limits; use claude or codex")
    from moxi.store import StoreError, StoreTooNew, connect

    from .settings import current

    settings = current(env)
    if harness == CLAUDE and not _turns_available():
        return None
    path = store.path(env)
    if not path.exists():
        return None
    try:
        conn = connect(path, create=False)
    except StoreTooNew:
        raise
    except StoreError:
        return None                       # removed between the look and the open
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version > len(store.STEPS):
            raise StoreTooNew(str(path), version, len(store.STEPS))
        if version != len(store.STEPS):
            return None
        found = [Reading(*row) for row in conn.execute(
            f"SELECT {', '.join(Reading._fields)} FROM readings WHERE harness = ? AND "
            "limit_id = ? AND window_minutes = ? AND observed_at >= ?",
            (harness, limit_id, minutes,
             store.cutoff(now, float(settings["limits.history_days"]))))]
    finally:
        conn.close()
    return (found, settings) if found else None


def current(harness: str, limit_id: str, minutes: int, *, now: float | None = None,
            env: Mapping[str, str] | None = None) -> Current | None:
    """One window's `fresh` row at `now` and the readings it is read from, as `window()`
    reads them; None where `window()` answers None and when the row is not `fresh`.
    Raises as `window()` does."""
    now = time.time() if now is None else float(now)
    loaded = _window_readings(harness, limit_id, minutes, now=now, env=env)
    if loaded is None:
        return None
    found, settings = loaded
    recent_minutes = int(settings["limits.projection_minutes"])
    row = window_row(harness, found, now=now, projection_minutes=recent_minutes)
    if row.state != FRESH:
        return None
    winner = pick(harness, found, now)
    return Current(now=now, row=row, last=winner, held=tuple(period(found, winner)),
                   found=tuple(found), history_days=float(settings["limits.history_days"]),
                   recent_minutes=recent_minutes)


def readings(harness: str, limit_id: str, minutes: int, *, now: float | None = None,
             env: Mapping[str, str] | None = None) -> Readings | None:
    """One window's current period at `now`, read as `window()` reads it, with its
    readings, the recent, day and window paces and the rate the rest of it needs
    (module doc). None where `window()` answers None and when the window's row is not
    `fresh`: a window whose reset has passed, or whose reading gave no percent, has no
    current period to read. Raises as `window()` does."""
    found = current(harness, limit_id, minutes, now=now, env=env)
    if found is None:
        return None
    now, row, winner, held = found.now, found.row, found.last, found.held
    recent_minutes = found.recent_minutes
    newest, used = winner.observed_at, float(winner.used_percent)
    level = min(r.observed_at for r in held
                if r.used_percent is not None and r.used_percent == winner.used_percent)
    paces = (_recent_pace(found.found, winner, row, now=now, minutes=recent_minutes),
             _day_pace(held, winner, row.opened),
             _window_pace(held, winner, row.opened))
    hours_left = (winner.resets_at - newest) / 3600
    needed = None if hours_left <= 0 else max(0.0, 100.0 - used) / hours_left
    return Readings(now=now, harness=harness, limit_id=limit_id,
                    window_minutes=int(winner.window_minutes), opened=row.opened,
                    resets_at=float(winner.resets_at), used_percent=used,
                    observed_at=newest,
                    points=tuple((r.observed_at, r.used_percent) for r in held),
                    level_since=level, recent_minutes=recent_minutes, paces=paces,
                    needed_per_hour=needed)


def _recent_pace(found: tuple[Reading, ...], winner: Reading, row: Row, *, now: float,
                 minutes: float) -> Pace:
    """The recent pace: the row's own projection, a line fitted through the period's
    readings of the last `minutes` before `now`. Its `per_hour` is the line's slope, its
    `at_reset` the line's value at the reset and its `full_at` the row's, with the row's
    reason when there is none."""
    fitted = _fit(found, winner, now=now, minutes=minutes)
    if len(fitted) == 2:
        reason, count = fitted
        return Pace(basis="recent", start_from="now", fitted=count, reason=reason)
    points, slope, mean_t, mean_p = fitted
    at_reset = min(100.0, mean_p + slope * (winner.resets_at - mean_t))
    return Pace(basis="recent", start_from="now", start=points[0][0], per_hour=slope * 3600,
                at_reset=at_reset, full_at=row.full_at, fitted=len(points),
                reason=row.projection)


def _day_pace(held: tuple[Reading, ...], winner: Reading, start: float | None) -> Pace:
    """The day pace: from the newest reading at or before a day before the newest
    reading, or from 0 at `start` (when the window opened) with none that old."""
    newest = winner.observed_at
    known = [r for r in held if r.used_percent is not None and r.observed_at <= newest]
    older = [r for r in known if r.observed_at <= newest - DAY_S]
    if older:
        first = older[-1]
        return _line("day", first.observed_at, float(first.used_percent), winner,
                     fitted=sum(1 for r in known if r.observed_at >= first.observed_at))
    return _from_start("day", start, winner, known)


def _window_pace(held: tuple[Reading, ...], winner: Reading, start: float | None) -> Pace:
    """The window pace: from 0 at `start`, when the window opened, to the newest
    reading."""
    known = [r for r in held if r.used_percent is not None
             and r.observed_at <= winner.observed_at]
    return _from_start("window", start, winner, known)


def _from_start(basis: str, start: float | None, winner: Reading,
                known: list[Reading]) -> Pace:
    if start is None:
        return Pace(basis=basis, start_from="newest",
                    reason="when the window opened is unknown")
    return _line(basis, start, 0.0, winner, fitted=len(known))


def _line(basis: str, start: float, start_percent: float, winner: Reading, *,
          fitted: int) -> Pace:
    """A pace from `(start, start_percent)` to the newest reading, run forward from the
    newest reading to the reset."""
    newest, used = winner.observed_at, float(winner.used_percent)
    hours = (newest - start) / 3600
    if hours <= 0:
        return Pace(basis=basis, start_from="newest", start=start, fitted=fitted,
                    reason="the readings are all from one moment")
    per_hour = (used - start_percent) / hours
    at_reset = min(100.0, used + per_hour * (winner.resets_at - newest) / 3600)
    full_at, reason = None, None
    if used >= 100:
        reason = "full"
    elif per_hour <= 0:
        reason = "not rising"
    else:
        full_at = newest + (100.0 - used) / per_hour * 3600
        if full_at >= winner.resets_at:
            full_at, reason = None, "resets first"
    return Pace(basis=basis, start_from="newest", start=start, per_hour=per_hour,
                at_reset=at_reset, full_at=full_at, fitted=fitted, reason=reason)


def harness_rows(harness: str, found: list[Reading], *, now: float, days: float,
                 projection_minutes: float) -> list[Row]:
    """One harness's rows from its stored readings: one per window, the main limit's 5h
    and 7d always among them, ordered by limit (the main one first) then duration."""
    by_window: dict[tuple, list[Reading]] = {}
    for reading in found:
        by_window.setdefault(reading.window, []).append(reading)
    rows = [window_row(harness, group, now=now, projection_minutes=projection_minutes)
            for group in by_window.values()]
    main = MAIN_LIMIT[harness]
    for minutes in (FIVE_HOUR, SEVEN_DAY):
        if (harness, main, minutes) not in by_window:
            rows.append(_missing(harness, minutes, _no_reading(harness, days)))
    rows.sort(key=lambda r: (r.limit_id != main, r.limit_id, r.window_minutes is UNKNOWN,
                             0 if r.window_minutes is UNKNOWN else r.window_minutes))
    return rows


def window_row(harness: str, found: list[Reading], *, now: float,
               projection_minutes: float) -> Row:
    """The row of one window from its readings (all of one window, at least one)."""
    winner = pick(harness, found, now)
    state, reason = row_state(winner.used_percent, winner.resets_at, now)
    full_at = None
    projection = None
    fit = 0
    if state == FRESH:
        full_at, projection, fit = project(found, winner, now=now,
                                           minutes=projection_minutes)
    return Row(harness=harness, limit_id=winner.limit_id,
               window_minutes=_said(winner.window_minutes),
               label=label(winner.window_minutes, winner.limit_id, winner.slot),
               state=state, reason=reason, slot=_said(winner.slot),
               used_percent=_said(winner.used_percent), resets_at=_said(winner.resets_at),
               observed_at=winner.observed_at, age_s=now - winner.observed_at,
               source=winner.source, session_id=_said(winner.session_id),
               plan_type=_said(winner.plan_type), full_at=full_at, projection=projection,
               fit=fit, opened=opened(found, winner), extra=_load_extra(winner.extra))


def _said(value: Any) -> Any:
    """A stored reading's value, `UNKNOWN` where the store holds NULL (not said)."""
    return UNKNOWN if value is None else value


# --- picking, states, projection ------------------------------------------------------

def pick(harness: str, found: list[Reading], now: float) -> Reading:
    """The winning reading of one window.

    Claude: among readings with a future `resets_at` and a known percent, those with the
    latest `resets_at`; of them, the ones observed within `TIE_WINDOW_S` of the newest,
    then the highest percent, then the newest. With none, the newest reading. Codex: the
    newest `observed_at`, then the highest percent.
    """
    if harness == CLAUDE:
        candidates = [r for r in found if r.resets_at is not None and r.resets_at > now
                      and r.used_percent is not None]
        if candidates:
            latest = max(r.resets_at for r in candidates)
            tied = [r for r in candidates if r.resets_at == latest]
            newest = max(r.observed_at for r in tied)
            return max((r for r in tied if r.observed_at >= newest - TIE_WINDOW_S),
                       key=lambda r: (r.used_percent, r.observed_at))
    return max(found, key=lambda r: (r.observed_at, -1.0 if r.used_percent is None
                                     else r.used_percent))


def project(found: list[Reading], winner: Reading, *, now: float,
            minutes: float) -> tuple[float | None, str | None, int]:
    """`(full_at, why_none, readings_fitted)` for one window's winning reading.

    Fits the readings of the winner's period (`period`) observed in the last `minutes`
    minutes, by least squares of percent over
    time. Needs at least `MIN_FIT` of them, at two times or more, and a rising line.
    `full_at` is given only when it falls after `now` and before the winner's reset.
    """
    fitted = _fit(found, winner, now=now, minutes=minutes)
    if len(fitted) == 2:
        reason, count = fitted
        return None, reason, count
    points, slope, mean_t, mean_p = fitted
    count = len(points)
    if slope <= 0:
        return None, "not rising", count
    full_at = mean_t + (100.0 - mean_p) / slope
    if full_at <= now:
        # The line through older readings crossed 100% already while the window has not
        # filled: they no longer say when it will.
        return None, "the fit reaches 100% before now", count
    if full_at >= winner.resets_at:
        return None, "resets first", count
    return full_at, None, count


def _fit(found: list[Reading], winner: Reading, *, now: float,
         minutes: float) -> tuple[str, int] | tuple[list[tuple[float, float]], float, float,
                                                     float]:
    """The least-squares line of percent over time through the readings of the winner's
    period observed in the last `minutes` before `now`: `(points, slope, mean_t,
    mean_p)`, the slope in percent a second; or `(why_none, count)` when there is no
    line: an unknown duration or reset, fewer than `MIN_FIT` readings, or all of them
    from one moment."""
    if winner.window_minutes is None:
        return "the window's duration is unknown", 0
    if winner.resets_at is None:
        return "the reading has no reset time", 0
    since = now - minutes * 60
    points = sorted({(r.observed_at, r.used_percent) for r in period(found, winner)
                     if r.observed_at >= since and r.used_percent is not None})
    count = len(points)
    if count < MIN_FIT:
        return (f"{count} reading{'s' if count != 1 else ''} of this period in the "
                f"last {minutes:g} minutes; a projection needs {MIN_FIT}"), count
    mean_t = sum(t for t, _ in points) / count
    mean_p = sum(p for _, p in points) / count
    spread = sum((t - mean_t) ** 2 for t, _ in points)
    if spread == 0:
        return "the readings are all from one moment", count
    slope = sum((t - mean_t) * (p - mean_p) for t, p in points) / spread
    return points, slope, mean_t, mean_p


def period(found: list[Reading], winner: Reading) -> list[Reading]:
    """The readings of the winner's period, the oldest first: those of `found` whose
    `resets_at` lies within half the window's duration of the winner's, so none from the
    other side of a reset. Empty when the winner's duration or reset is unknown."""
    if winner.window_minutes is None or winner.resets_at is None:
        return []
    half = winner.window_minutes * 60 / 2
    return sorted((r for r in found if r.resets_at is not None
                   and abs(r.resets_at - winner.resets_at) <= half),
                  key=lambda r: r.observed_at)


def opened(found: list[Reading], winner: Reading) -> float | None:
    """When the winning reading's window started: its reset less its duration, or None.

    None when the reset or the duration is unknown; when that start is not earlier than
    the first reading of the winner's period, since a window did not open at or after a
    time it was already read at; and for a window at 0% whose period holds one reading,
    since one reading that shows no use does not say the window has started.
    """
    readings = period(found, winner)
    if not readings:
        return None
    start = winner.resets_at - winner.window_minutes * 60
    if start >= readings[0].observed_at:
        return None
    if len(readings) == 1 and winner.used_percent is not None and winner.used_percent <= 0:
        return None
    return start


# --- bringing Codex up to date --------------------------------------------------------

def _read_rollout(conn: sqlite3.Connection, *, now: float, days: float,
                  env: Mapping[str, str] | None) -> list[str]:
    """Store the readings of the newest rollout by mtime written since the store's newest
    reading from it. Returns the problems met, in words."""
    from moxi_sessions import api as sessions

    oldest = store.cutoff(now, days)
    newest = conn.execute("SELECT max(observed_at) FROM readings WHERE harness = ? AND "
                          "source = ?", (CODEX, store.ROLLOUT)).fetchone()[0]
    since = oldest if newest is None else max(oldest, newest - _MTIME_SLACK)
    root = None if env is None else sessions.root(CODEX, env)
    try:
        listing = sessions.sources(CODEX, root=root, modified_since=since, heads=False)
    except Exception as exc:  # noqa: BLE001 - a listing problem is a note, not a failure
        return [f"Codex rollouts not listed: {exc}"]
    if not listing.ok:
        if not os.path.lexists(listing.root):
            return []                     # no Codex here: its rows say there is no reading
        return [f"Codex rollouts not listed: {listing.reason}"]
    entries = [entry for entry in listing if not entry.compressed]
    if not entries:
        return []
    entry = max(entries, key=lambda e: (e.mtime_ns or 0, e.rel_path or ""))
    held = conn.execute("SELECT max(observed_at) FROM readings WHERE harness = ? AND "
                        "source = ? AND session_id = ?",
                        (CODEX, store.ROLLOUT, entry.source.session_id)).fetchone()[0]
    stop = oldest if held is None else max(oldest, held)
    found: list[Reading] = []
    try:
        with sessions.records_back(entry, kinds={"limits"}) as back:
            for record in back:
                got = store.codex_readings(record)
                if got and got[0].observed_at <= stop:
                    break
                found.extend(got)
    except sessions.Unreadable as exc:
        return [f"the newest Codex rollout could not be read: {exc.reason}"]
    store.store(conn, found, now=now, days=days)
    return []


def _maybe_pull(conn: sqlite3.Connection, *, now: float, days: float,
                after: float) -> Pull | None:
    """Pull a Codex reading through turns when the newest stored one is older than
    `after` seconds, or there is none. None when no pull was wanted. A pull that was
    tried and brought no reading is remembered, and the next waits `after` seconds from
    it, so a call never waits out a pull that just failed."""
    newest = conn.execute("SELECT max(observed_at) FROM readings WHERE harness = ?",
                          (CODEX,)).fetchone()[0]
    if newest is not None and now - newest < after:
        return None
    failed = store.last_failed_pull(conn)
    if failed is not None and 0 <= now - failed < after:
        return Pull(tried=False, ok=False,
                    reason=f"the last pull, {_ago(now - failed)} ago, brought no reading; "
                           "the next waits for limits.codex_pull_after_s")
    pulled = _pull(conn, now=now, days=days)
    if pulled.tried:
        store.note_pull(conn, now=now, failed=not pulled.ok)
    return pulled


def _ago(seconds: float) -> str:
    seconds = int(seconds)
    return f"{seconds} s" if seconds < 120 else f"{seconds // 60} min"


def _pull(conn: sqlite3.Connection, *, now: float, days: float) -> Pull:
    fn, why = _puller()
    if fn is None:
        return Pull(tried=False, ok=False, reason=why)
    try:
        got = fn(timeout_s=PULL_TIMEOUT)
    except Exception as exc:  # noqa: BLE001 - a failed pull leaves the stored readings
        return Pull(tried=True, ok=False, reason=f"the pull failed: {_describe(exc)}")
    if got is None:
        return Pull(tried=True, ok=False,
                    reason="turns found no Codex host or app-server to ask, or it did "
                           "not answer in time")
    from moxi_sessions.api import codex

    via = getattr(got, "via", None)
    try:
        records = codex.limits_from_app_server(got.payload, float(got.received_at))
    except (AttributeError, TypeError, ValueError) as exc:
        return Pull(tried=True, ok=False, via=via,
                    reason=f"the pulled reading could not be read: {_describe(exc)}")
    found = [r for record in records for r in store.codex_readings(record)]
    if not found:
        return Pull(tried=True, ok=False, via=via,
                    reason="the pulled reading held no window with a duration")
    added = store.store(conn, found, now=now, days=days)
    return Pull(tried=True, ok=True, via=via, added=added)


def _puller() -> tuple[Callable[..., Any] | None, str | None]:
    """turns' Codex pull, or None with the reason it cannot be had."""
    from moxi import modules

    if not modules.available("turns"):
        return None, NO_TURNS
    found = modules.load("turns")
    if not found.ok or found.api is None:
        return None, f"turns could not be loaded: {found.reason or found.state}"
    fn = getattr(found.api, "codex_rate_limits", None)
    if not callable(fn):
        return None, "the installed turns offers no Codex limits pull"
    return fn, None


def _turns_available() -> bool:
    from moxi import modules

    return modules.available("turns")


# --- small pieces ---------------------------------------------------------------------

def _stored(conn: sqlite3.Connection, wanted: tuple[str, ...],
            oldest: float) -> dict[str, list[Reading]]:
    marks = ", ".join("?" * len(wanted))
    out: dict[str, list[Reading]] = {}
    for row in conn.execute(
            f"SELECT {', '.join(Reading._fields)} FROM readings "
            f"WHERE harness IN ({marks}) AND observed_at >= ?", (*wanted, oldest)):
        reading = Reading(*row)
        out.setdefault(reading.harness, []).append(reading)
    return out


def _missing(harness: str, minutes: int, reason: str) -> Row:
    limit_id = MAIN_LIMIT[harness]
    return Row(harness=harness, limit_id=limit_id, window_minutes=minutes,
               label=label(minutes, limit_id), state=UNAVAILABLE, reason=reason)


def _no_reading(harness: str, days: float) -> str:
    if harness == CLAUDE:
        return f"no Claude session has reported this window in the last {days:g} days"
    return f"no Codex reading of this window in the last {days:g} days"


def _with_note(row: Row, now: float, after: float, why: str | None) -> Row:
    from dataclasses import replace

    if row.harness != CODEX:
        return row
    if row.observed_at is not UNKNOWN and now - row.observed_at < after:
        return row
    return replace(row, note=f"no newer reading: {why}")


def dollars(extra: Mapping[str, Any]) -> list[tuple[str, float]]:
    """The dollar fields of a reading's `extra`, in the order written: each number whose
    key names dollars (`usedDollars`, `limit_usd`), at the top or one table down (a
    nested key is named `outer inner`). Everything else a harness sends beside a window
    (Codex's `credits`, an empty `individual_limit`) is kept in `extra` but is not a
    dollar figure."""
    found: list[tuple[str, float]] = []

    def take(name: str, key: str, value: Any) -> None:
        if (_names_dollars(key) and isinstance(value, (int, float))
                and not isinstance(value, bool)):
            found.append((name, float(value)))

    for key, value in extra.items():
        if isinstance(value, Mapping):
            for inner, deeper in value.items():
                take(f"{key} {inner}", str(inner), deeper)
        else:
            take(str(key), str(key), value)
    return found


def _names_dollars(key: str) -> bool:
    """True when `key` names a dollar figure: a word of it is dollar(s) or usd."""
    return any(word.lower() in ("dollar", "dollars", "usd") for word in _WORDS.split(key))


def _load_extra(text: str | None) -> Mapping[str, Any]:
    if not text:
        return {}
    try:
        value = json.loads(text)
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def _describe(exc: BaseException) -> str:
    text = str(exc)
    return f"{type(exc).__name__}: {text}" if text else type(exc).__name__


def iso(epoch: Any) -> Any:
    """Epoch seconds as ISO 8601 UTC; None and `UNKNOWN` as they are."""
    if epoch is None or epoch is UNKNOWN:
        return epoch
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat().replace("+00:00", "Z")


__all__ = ["limits", "window", "readings", "current", "Limits", "Window", "Readings", "Pace",
           "Current", "Row",
           "Pull", "pick", "row_state",
           "project", "period", "opened", "label", "dollars", "harness_rows", "window_row",
           "FRESH", "RESET", "UNAVAILABLE"]
