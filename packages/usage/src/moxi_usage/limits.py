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
* **Age.** `age_s` is the time since those figures were last reported, not since they
  were first read. It is `now` minus the latest `seen_at` (or `observed_at`, when
  `seen_at` was not set) among the window's readings of the winning percent and reset.
  The pick, the periods and the projection stay on `observed_at`.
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
"""

from __future__ import annotations

import json
import logging
import math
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
                      UNAVAILABLE, label, row_state, windows)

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
    `observed_at` and `seen_at` in epoch seconds, `age_s`, `source`, `session_id`,
    `plan_type`) is `UNKNOWN` where the reading did not say, and all of it where no
    reading was found; the state and `reason` say which. `observed_at` is when the
    winning figures were first read. `seen_at` is when a harness last reported them, and
    `age_s` is `now` minus that time: the latest `seen_at`, or `observed_at` where
    `seen_at` was not set, among this window's readings of the winning percent and reset.
    `full_at` is the projection's time the window reaches 100%, None with `projection`
    saying why there is none; `fit` counts the readings it fitted. `opened` is when the
    window started, None when the readings cannot say (module doc). `reason` and `note`
    are None when there is nothing to say; `note` says why no newer reading came when one
    was wanted.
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
    seen_at: Any = UNKNOWN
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
            "observed_at": iso(self.observed_at), "seen_at": iso(self.seen_at),
            "age_s": self.age_s,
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
    if harness not in HARNESSES:
        raise ValueError(f"{harness!r} is not a harness with limits; use claude or codex")
    from moxi.store import StoreError, StoreTooNew, connect

    from .settings import current

    now = time.time() if now is None else float(now)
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
    if not found:
        return None
    row = window_row(harness, found, now=now,
                     projection_minutes=float(settings["limits.projection_minutes"]))
    winner = pick(harness, found, now)
    readings = period(found, winner)
    first = readings[0] if readings and readings[0] != winner else None
    return Window(now=now, row=row, last=winner, first=first, count=len(readings))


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
    reported = _last_report_at(found, winner)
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
               observed_at=winner.observed_at, seen_at=reported, age_s=now - reported,
               source=winner.source, session_id=_said(winner.session_id),
               plan_type=_said(winner.plan_type), full_at=full_at, projection=projection,
               fit=fit, opened=opened(found, winner), extra=_load_extra(winner.extra))


def _reported_at(reading: Reading) -> float:
    """When this reading's figures were last reported: `seen_at`, else `observed_at`."""
    return reading.observed_at if reading.seen_at is None else reading.seen_at


def _last_report_at(found: list[Reading], winner: Reading) -> float:
    """The latest report of the winner's percent and reset, among `found`."""
    times = [_reported_at(reading) for reading in found
             if reading.used_percent == winner.used_percent
             and reading.resets_at == winner.resets_at]
    return max(times) if times else _reported_at(winner)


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
    if winner.window_minutes is None:
        return None, "the window's duration is unknown", 0
    if winner.resets_at is None:
        return None, "the reading has no reset time", 0
    since = now - minutes * 60
    points = sorted({(r.observed_at, r.used_percent) for r in period(found, winner)
                     if r.observed_at >= since and r.used_percent is not None})
    count = len(points)
    if count < MIN_FIT:
        return None, (f"{count} reading{'s' if count != 1 else ''} of this period in the "
                      f"last {minutes:g} minutes; a projection needs {MIN_FIT}"), count
    mean_t = sum(t for t, _ in points) / count
    mean_p = sum(p for _, p in points) / count
    spread = sum((t - mean_t) ** 2 for t, _ in points)
    if spread == 0:
        return None, "the readings are all from one moment", count
    slope = sum((t - mean_t) * (p - mean_p) for t, p in points) / spread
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


# --- a limit rule ---------------------------------------------------------------------

class RuleError(ValueError):
    """A limit rule's shape is refused. The message names the key."""


@dataclass(frozen=True, slots=True)
class LimitMark:
    """One mark: a window key and either a percent or a pace."""

    window: str
    percent: float | None = None
    pace: float | None = None


@dataclass(frozen=True, slots=True)
class Rule:
    """Room marks, wrap marks, and what to do when a window can't be told.

    `when_unknown` is `wait` or `go`. A rule with no marks and no wrap marks is no rule.
    """

    marks: tuple[LimitMark, ...] = ()
    wrap_marks: tuple[LimitMark, ...] = ()
    when_unknown: str = "wait"


_RULE_FIELDS = frozenset({"marks", "wrap_marks", "when_unknown"})
_MARK_FIELDS = frozenset({"window", "percent", "pace"})
_MAIN_WINDOWS = ("5h", "7d")
_WINDOW_MINUTES = {"5h": FIVE_HOUR, "7d": SEVEN_DAY}
_SCOPED_WINDOW = re.compile(r"(5h|7d|[1-9]\d*m) (\S+)\Z")
_MINUTE_WINDOW = re.compile(r"([1-9]\d*)m\Z")


def rule(mapping: Mapping[str, Any]) -> Rule:
    """The limit rule `mapping` describes.

    Raises `RuleError`, naming the key, when the shape is refused: a window key that
    does not parse, a mark with neither or both of `percent` and `pace`, a percent
    outside 0 to 100, a pace that is not a number above 0, a pace mark in `wrap_marks`,
    an unknown field, or a `when_unknown` other than `wait` or `go`.
    """
    problems = _shape_problems(mapping)
    if problems:
        raise RuleError(problems[0])
    return Rule(marks=_marks_of(mapping.get("marks", ())),
                wrap_marks=_marks_of(mapping.get("wrap_marks", ())),
                when_unknown=str(mapping.get("when_unknown", "wait")))


def check_rule(harness: str, mapping: Mapping[str, Any]) -> list[str]:
    """Every problem with `mapping` as a limit rule for `harness`.

    The shape problems are those `rule` raises, all of them. A harness with no reader,
    and a main window (`5h` or `7d`) its reader does not give, are named too. A window
    such as `7d opus` or `60m` is not a main window: it passes here and reads unread
    when the store has none. This reads no reading.
    """
    return _shape_problems(mapping) + _harness_problems(harness, mapping)


def _shape_problems(mapping: Any) -> list[str]:
    if not isinstance(mapping, Mapping):
        return ["rule: a limit rule is a table"]
    problems: list[str] = []
    for key in sorted(set(mapping) - _RULE_FIELDS):
        problems.append(f"{key}: unknown field")
    if "when_unknown" in mapping and mapping["when_unknown"] not in ("wait", "go"):
        problems.append(f"when_unknown: {mapping['when_unknown']!r} is not wait or go")
    if "marks" in mapping:
        problems.extend(_mark_problems("marks", mapping["marks"], pace_ok=True))
    if "wrap_marks" in mapping:
        problems.extend(_mark_problems("wrap_marks", mapping["wrap_marks"], pace_ok=False))
    return problems


def _mark_problems(name: str, marks: Any, *, pace_ok: bool) -> list[str]:
    if isinstance(marks, (str, bytes)) or not isinstance(marks, (list, tuple)):
        return [f"{name}: {name} is a list of marks"]
    problems: list[str] = []
    for index, mark in enumerate(marks):
        where = f"{name}[{index}]"
        if not isinstance(mark, Mapping):
            problems.append(f"{where}: a mark is a table")
            continue
        for key in sorted(set(mark) - _MARK_FIELDS):
            problems.append(f"{where}.{key}: unknown field")
        if "window" not in mark:
            problems.append(f"{where}.window: a mark needs a window")
        elif _window_minutes(mark.get("window")) is None:
            problems.append(f"{where}.window: {mark.get('window')!r} is not a window")
        has_percent = "percent" in mark
        has_pace = "pace" in mark
        if pace_ok:
            if has_percent and has_pace:
                problems.append(f"{where}.percent: give percent or pace, not both")
            elif not has_percent and not has_pace:
                problems.append(f"{where}.percent: give percent or pace")
            elif has_percent:
                problems.extend(_percent_problem(f"{where}.percent", mark["percent"]))
            else:
                problems.extend(_pace_problem(f"{where}.pace", mark["pace"]))
        else:
            if has_pace:
                problems.append(f"{where}.pace: a wrap mark takes a percent")
            if not has_percent:
                problems.append(f"{where}.percent: a wrap mark takes a percent")
            else:
                problems.extend(_percent_problem(f"{where}.percent", mark["percent"]))
    return problems


def _percent_problem(key: str, value: Any) -> list[str]:
    number = _number(value)
    if number is None or number < 0 or number > 100:
        return [f"{key}: a percent is a number from 0 to 100"]
    return []


def _pace_problem(key: str, value: Any) -> list[str]:
    number = _number(value)
    if number is None or number <= 0:
        return [f"{key}: a pace is a number above 0"]
    return []


def _marks_of(marks: Any) -> tuple[LimitMark, ...]:
    if not marks:
        return ()
    return tuple(_mark_of(mark) for mark in marks)


def _mark_of(mark: Mapping[str, Any]) -> LimitMark:
    percent = mark.get("percent")
    pace = mark.get("pace")
    return LimitMark(window=mark["window"],
                     percent=None if percent is None else float(percent),
                     pace=None if pace is None else float(pace))


def _harness_problems(harness: str, mapping: Any) -> list[str]:
    if not isinstance(mapping, Mapping) or not _has_mark(mapping):
        return []
    given = windows(harness)
    if not given:
        return [f"{harness} has no reader, so a limit rule cannot be read"]
    problems: list[str] = []
    seen: set[str] = set()
    for window in _mark_windows(mapping):
        if window in _MAIN_WINDOWS and window not in given and window not in seen:
            seen.add(window)
            problems.append(f"{harness}'s reader does not give {window}")
    return problems


def _has_mark(mapping: Mapping[str, Any]) -> bool:
    for name in ("marks", "wrap_marks"):
        marks = mapping.get(name)
        if isinstance(marks, (list, tuple)) and not isinstance(marks, (str, bytes)) and marks:
            return True
    return False


def _mark_windows(mapping: Mapping[str, Any]) -> list[str]:
    found: list[str] = []
    for name in ("marks", "wrap_marks"):
        marks = mapping.get(name)
        if isinstance(marks, (str, bytes)) or not isinstance(marks, (list, tuple)):
            continue
        for mark in marks:
            window = mark.get("window") if isinstance(mark, Mapping) else None
            if isinstance(window, str):
                found.append(window)
    return found


def _window_minutes(key: Any) -> int | None:
    """The duration of a window key, in minutes, or None when it does not parse.

    `5h`, `7d`, `<n>m` for n at least 1, and `<label> <limit id>` for a limit other
    than a harness's main one (`plan`, `codex`).
    """
    if not isinstance(key, str):
        return None
    if key in _WINDOW_MINUTES:
        return _WINDOW_MINUTES[key]
    match = _MINUTE_WINDOW.fullmatch(key)
    if match:
        return int(match.group(1))
    scoped = _SCOPED_WINDOW.fullmatch(key)
    if scoped is None or scoped.group(2) in MAIN_LIMIT.values():
        return None
    head = scoped.group(1)
    if head in _WINDOW_MINUTES:
        return _WINDOW_MINUTES[head]
    return int(head[:-1])


def _number(value: Any) -> float | None:
    """A finite number as a float, else None. A bool is not a number."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if math.isfinite(value) else None


__all__ = ["limits", "window", "Limits", "Window", "Row", "Pull", "pick", "row_state",
           "project", "period", "opened", "label", "dollars", "harness_rows", "window_row",
           "FRESH", "RESET", "UNAVAILABLE", "Rule", "LimitMark", "RuleError", "rule",
           "check_rule"]
