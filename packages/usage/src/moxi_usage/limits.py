"""Limits: how much of each plan window is used, when it resets, and when it fills.

`limits(*, harness=None, usage_account=None, now=None, pull=True)` answers from the readings store
(`moxi_usage.readings`), after bringing it up to date:

* **Codex, between passes**: the newest rollout by mtime is read backward for the
  readings written since the store's newest one from it.
* **Codex, a pull**: when the newest Codex reading is older than `limits.codex_pull_after_s`
  seconds and turns is installed, turns' `codex_rate_limits(timeout_s=3)` asks a live Codex
  host or a short-lived app-server for one more. A pull that fails, or turns absent,
  leaves the stored readings in place, and each Codex row older than the threshold says
  why no newer reading came. A failed pull's time is kept in the store's `meta`, and no
  pull is tried again until `limits.codex_pull_after_s` has passed since it.
* **Claude** session readings come from turns' `usage` event (`moxi_usage.listeners`).
  When the account's latest report is old, Claude Code can answer for its two main
  windows without a prompt, with or without turns. Each answer takes precedence until
  a session reports that window again. Claude's rows say "turns is not installed"
  when turns is absent and `limits.pull_claude` is off.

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
  The exception is a reset window the latest reading of the same limit no longer
  reports: its `age_s` is `UNKNOWN`. The pick, the periods and the projection stay on
  `observed_at`.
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

* **An unscheduled reset.** A row carries `unscheduled_reset`, the newest reset its
  account window had ahead of schedule in the row's period (`readings` records them),
  or None. A reset counts only when it was observed no later than the row's reading.
  It is of the row's period when the first reading from it on that gives a reset time is
  one of `period`'s, so a reset time that drifts during the period keeps it. A row with
  no period, its reading giving no reset time or no length, takes a reset observed no
  earlier than one window before that reading, or any when the length is unknown.
* **A fall.** A Claude row carries `fall`, the newest large fall of its window in the
  row's period that was no reset, or None. Two consecutive readings of the period make
  one when the later is `FALL_POINTS` or more under the earlier, above
  `readings.RESET_TO_PERCENT` (at or under it the fall is an unscheduled reset's) and
  observed before the earlier one's reset time. A fall counts only when it was observed
  no later than the row's reading, and when it stands: no reading of the period in the
  `TIE_WINDOW_S` after it is back within `FALL_POINTS` of the earlier percent, as a
  session that lags another's reports would have it.

Readings older than `limits.history_days` are pruned here when the last prune is over an
hour old. `room()` answers whether a harness has room under a limit rule, from these
same rows, so its pull and its prune are this one's. A mark is over by one test, which
the wrap marks use too. Nothing here reads the clock but `limits()`, `window()` and
`room()` with no `now`.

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
import math
import os
import re
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, NamedTuple

from moxi_sessions.api import UNKNOWN

from . import claude_limits
from . import harnesses
from . import readings as store
from .readings import CLAUDE, CODEX, FIVE_HOUR, GROK, SEVEN_DAY, Reading
# The row states, labels and main limits live in `windows`, which the status line segment
# loads alone; they are imported back here so callers find them where they always have.
from .windows import (CHOSEN_LENGTH, DISABLED, FRESH, LABELS, MAIN_LIMIT, NO_PERCENT,
                      RESET, ROW_STATES, UNAVAILABLE, label, row_state, windows)

if TYPE_CHECKING:
    import sqlite3

    from moxi.config import Settings

log = logging.getLogger("moxi.usage")

HARNESSES = harnesses.LIMITS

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
#: Percent points a Claude window's share falls by, or more, between two consecutive
#: readings of one period for the row to tell the fall (module doc, A fall).
FALL_POINTS = 20.0
#: Where a key splits into words: an underscore, a hyphen, or a lower-case letter
#: followed by a capital.
_WORDS = re.compile(r"[_-]|(?<=[a-z])(?=[A-Z])")
#: Slack, in seconds, between a rollout's mtime and the time on its newest reading.
_MTIME_SLACK = 60.0

NO_TURNS = "turns is not installed"
NOT_REPORTED = ("not reported since the last reading: newer readings of this limit "
                "name no such window")


# --- results --------------------------------------------------------------------------

class Fall(NamedTuple):
    """A large fall of a window before its reset that was no reset (the module doc gives
    the rule): the earlier reading's time and percent, the later reading's, and the reset
    time the earlier reading named, which the later one came before."""

    before_observed_at: float
    before_percent: float
    observed_at: float
    used_percent: float
    scheduled_reset_at: float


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
    The exception is a reset window the latest reading of the same limit no longer
    reports: its `age_s` is `UNKNOWN`.
    `full_at` is the projection's time the window reaches 100%, None with `projection`
    saying why there is none; `fit` counts the readings it fitted. `opened` is when the
    window started, None when the readings cannot say (module doc). `reason` and `note`
    are None when there is nothing to say; `note` says why no newer reading came when one
    was wanted.
    `extra` holds what else the reading said (a spend limit's dollars, say);
    `dollars(extra)` picks the dollar figures out of it. `unscheduled_reset` is the
    reset of the row's period that came ahead of schedule, or None (module doc). `fall`
    is the large fall of the row's period that was no reset, or None (module doc).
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
    usage_account_id: str | None = None
    usage_account_name: str | None = None
    source_root: str | None = None
    plan_epoch_id: int | None = None
    signin_state: str | None = None
    unscheduled_reset: store.UnscheduledReset | None = None
    fall: Fall | None = None

    @property
    def window(self) -> tuple[str, str, Any]:
        return (self.harness, self.limit_id, self.window_minutes)

    @property
    def account_window(self) -> tuple[str | None, str, str, Any]:
        """The account-aware window identity."""
        return (self.usage_account_id, self.harness, self.limit_id,
                self.window_minutes)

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
            "usage_account_id": self.usage_account_id,
            "usage_account_name": self.usage_account_name,
            "source_root": self.source_root,
            "plan_epoch_id": self.plan_epoch_id,
            "signin_state": self.signin_state,
            "unscheduled_reset": _reset_dict(self.unscheduled_reset),
            "fall": _reset_dict(self.fall),
        }
        unknown = [name for name, value in out.items() if value is UNKNOWN]
        for name in unknown:
            del out[name]
        if unknown:
            out["unknown"] = unknown
        return out


def _reset_dict(reset: store.UnscheduledReset | Fall | None) -> dict[str, Any] | None:
    if reset is None:
        return None
    return {"observed_at": iso(reset.observed_at), "used_percent": reset.used_percent,
            "before_observed_at": iso(reset.before_observed_at),
            "before_percent": reset.before_percent,
            "scheduled_reset_at": iso(reset.scheduled_reset_at)}


def unscheduled_reset_words(row: Row, *, now: float) -> str | None:
    """A row's unscheduled reset in words, or None: `Weekly reset early at Fri 22:01,
    88% used before, ahead of Tue 00:52`. When the two times fall on different days in
    the shown zone, both name their day, today's as `today 18:52`."""
    reset = row.unscheduled_reset
    if reset is None:
        return None
    from moxi import times

    seen, scheduled = reset.observed_at, reset.scheduled_reset_at
    named = times.day(seen) != times.day(scheduled)
    return (f"{row.label} reset early at {times.near(seen, now=now, say_today=named)}, "
            f"{reset.before_percent:.0f}% used before, ahead of "
            f"{times.near(scheduled, now=now, say_today=named)}")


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
    """`limits()`'s answer: the rows at `now`, in the limit harnesses' order; the
    Codex pull when one was wanted; and `notes`, the problems met on the way.
    `projection_minutes` is how many minutes of readings back from `now` each row's
    projection fitted (`limits.projection_minutes`), for the text line to name; None
    when not given. `as_dict()` leaves it out."""

    now: float
    rows: tuple[Row, ...]
    pull: Pull | None = None
    notes: tuple[str, ...] = ()
    projection_minutes: float | None = None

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
           env: Mapping[str, str] | None = None,
           usage_account: str | None = None) -> Limits:
    """The limit rows of `harness` (every harness in `harnesses.LIMITS`, or None
    for all) at `now`.

    ``usage_account`` selects one stable id before windows are picked. With a harness
    and no id, its sole or configured default account is the compatibility account;
    several accounts without a default are ambiguous.

    Reads the newest Codex rollout and Grok credit report. With `pull` it asks the
    command readers and turns' Codex reader for any due readings. It prunes when due
    and picks a row per window (module doc). Raises ValueError for another harness, and
    `moxi.config.ConfigError` when usage's config cannot be read.
    """
    if harness is not None and harness not in HARNESSES:
        raise ValueError(f"{harness!r} is not a harness with limits; use {' or '.join(HARNESSES)}")
    from .settings import current

    now = time.time() if now is None else float(now)
    settings = current(env)
    days = float(settings["limits.history_days"])
    projection_minutes = float(settings["limits.projection_minutes"])
    targets = _account_targets(harness, usage_account, settings, env)
    can_read_claude = _turns_available(settings)
    oldest = store.cutoff(now, days)
    notes: list[str] = []
    pulled: Pull | None = None
    command_outcomes: dict[tuple[str, str], Any] = {}
    conn = store.open_store(env)
    try:
        done = store.last_prune(conn)
        if done is None or now - done >= PRUNE_EVERY:
            store.prune_store(conn, now=now, days=days)
        for account in targets:
            if account.harness == CODEX:
                notes.extend(_read_rollout(conn, now=now, days=days, env=env,
                                           source_root=account.source_root,
                                           usage_account_id=account.id,
                                           include_legacy=not account.configured))
                if pull and _is_process_root(account, env):
                    pulled = _maybe_pull(
                        conn, now=now, days=days,
                        after=float(settings["limits.codex_pull_after_s"]),
                        source_root=account.source_root, usage_account_id=account.id,
                        env=env, include_legacy=not account.configured)
            if account.harness == GROK:
                notes.extend(_read_grok(conn, now=now, days=days, env=env,
                                        source_root=account.source_root,
                                        usage_account_id=account.id,
                                        include_legacy=not account.configured))
        if pull:
            command_outcomes, notes = _run_command_readers(
                conn, targets, now=now, days=days, settings=settings, env=env,
                notes=notes)
        found = _stored(conn, targets, oldest)
        answers = {account.id: store.claude_answers(
            conn, account.id, oldest=oldest, source_root=account.source_root)
            for account in targets if can_read_claude and account.harness == CLAUDE}
        resets = store.unscheduled_resets(conn, since=oldest,
                                          usage_account_ids=[a.id for a in targets])
    finally:
        conn.close()
    rows: list[Row] = []
    for account in targets:
        name = account.harness
        if name == CLAUDE and not can_read_claude:
            command_outcomes.pop((account.id, name), None)
            rows.extend(replace(
                _missing(CLAUDE, minutes, NO_TURNS,
                         usage_account_id=account.id, source_root=account.source_root),
                usage_account_name=account.name)
                        for minutes in (FIVE_HOUR, SEVEN_DAY))
            continue
        account_rows = harness_rows(
            name, found.get(account.id, []), now=now, days=days,
            usage_account_id=account.id, source_root=account.source_root,
            projection_minutes=projection_minutes)
        if name == CLAUDE:
            reports = _window_reports(found.get(account.id, []))
            newer = {answer.window: _claude_answer_row(answer, now=now)
                     for answer in answers[account.id]
                     if answer.observed_at > reports.get(answer.window, float("-inf"))}
            account_rows = [newer.get(row.window, row) for row in account_rows]
            outcome = command_outcomes.pop((account.id, name), None)
            if outcome is not None and not outcome.ok:
                after_s = float(settings["limits.claude_pull_after_s"])
                account_rows = [
                    _with_command_note(row, outcome)
                    if row.limit_id == MAIN_LIMIT[CLAUDE]
                    and row.window_minutes in (FIVE_HOUR, SEVEN_DAY)
                    and now - max(reports.get(row.window, float("-inf")),
                                  float("-inf") if row.seen_at is UNKNOWN else row.seen_at)
                    >= after_s
                    else row
                    for row in account_rows]
        rows.extend(replace(row, usage_account_id=account.id,
                            usage_account_name=account.name,
                            source_root=row.source_root or account.source_root)
                    for row in account_rows)
    if pulled is not None and not pulled.ok:
        after = float(settings["limits.codex_pull_after_s"])
        rows = [_with_note(row, now, after, pulled.reason) for row in rows]
    for (account_id, name), result in command_outcomes.items():
        notes.extend(result.notes)
        if result.ok:
            continue
        rows = [_with_command_note(row, result) if row.usage_account_id == account_id
                and row.harness == name else row for row in rows]
    from moxi import harnesses as core_harnesses

    from . import signin

    signin_by_account: dict[str, str] = {}
    for account in targets:
        facts = core_harnesses.built_in().get(account.harness)
        if facts is not None and facts.signin_status is not None:
            result = signin.effective(signin.latest(account.id, env=env), now=now)
            if result is None:
                continue
            signin_by_account[account.id] = result.state
            note = signin.words(result, name=f"{account.name} ({account.id})", env=env)
            if (result.state == signin.SIGNED_IN
                    and account.plan is not None and account.plan.tier is not None
                    and result.tier is not None and account.plan.tier != result.tier):
                note += f"; configured tier {account.plan.tier} is not used"
            notes.append(note)
    if signin_by_account:
        rows = [replace(row, signin_state=signin_by_account.get(row.usage_account_id))
                if row.usage_account_id in signin_by_account else row
                for row in rows]
    if resets:
        rows = [_with_unscheduled_reset(row, resets, found.get(row.usage_account_id, []),
                                        now=now) for row in rows]
    rows = [_with_fall(row, found.get(row.usage_account_id, []), now=now) for row in rows]
    return Limits(now=now, rows=tuple(rows), pull=pulled, notes=tuple(notes),
                  projection_minutes=projection_minutes)


def _with_unscheduled_reset(row: Row, resets: list[store.UnscheduledReset],
                            found: list[Reading], *, now: float) -> Row:
    """``row`` with the newest of ``resets`` that is of its period (module doc); ``found``
    is the stored readings of the row's account."""
    if row.observed_at is UNKNOWN or row.source == store.CLAUDE_USAGE:
        return row
    minutes = None if row.window_minutes is UNKNOWN else row.window_minutes
    seen = [reset for reset in resets
            if reset.account_window == (row.usage_account_id, row.harness, row.limit_id,
                                        minutes)
            and reset.observed_at <= row.observed_at]
    if not seen:
        return row
    if minutes is not None and row.resets_at is not UNKNOWN:
        group = [reading for reading in found
                 if reading.window == (row.harness, row.limit_id, minutes)]
        winner = pick(row.harness, group, now)
        seen = [reset for reset in seen
                if period(_first_timed(group, since=reset.observed_at), winner)]
    elif minutes is not None:
        seen = [reset for reset in seen
                if reset.observed_at >= row.observed_at - minutes * 60]
    if not seen:
        return row
    return replace(row, unscheduled_reset=max(seen, key=lambda reset: reset.observed_at))


def _with_fall(row: Row, found: list[Reading], *, now: float) -> Row:
    """``row`` with the newest fall of its period (module doc); ``found`` is the stored
    readings of the row's account. Only a Claude row with a reading of its own, a length
    and a reset time takes one."""
    if (row.harness != CLAUDE or row.source == store.CLAUDE_USAGE
            or any(value is UNKNOWN
                   for value in (row.observed_at, row.window_minutes, row.resets_at))):
        return row
    group = [reading for reading in found if reading.window == row.window]
    if not group:
        return row
    said = [reading for reading in period(group, pick(row.harness, group, now))
            if reading.used_percent is not None and reading.observed_at <= row.observed_at]
    for position in range(len(said) - 1, 0, -1):
        before, after = said[position - 1], said[position]
        if (before.used_percent - after.used_percent < FALL_POINTS
                or after.used_percent <= store.RESET_TO_PERCENT
                or after.observed_at >= before.resets_at):
            continue
        back = before.used_percent - FALL_POINTS
        if any(later.used_percent > back for later in said[position + 1:]
               if later.observed_at <= after.observed_at + TIE_WINDOW_S):
            continue
        return replace(row, fall=Fall(before.observed_at, before.used_percent,
                                      after.observed_at, after.used_percent,
                                      before.resets_at))
    return row


def _first_timed(found: list[Reading], *, since: float) -> list[Reading]:
    """The first of ``found`` observed at ``since`` or later that gives a reset time, with
    any others observed at that same moment."""
    timed = [reading for reading in found
             if reading.resets_at is not None and reading.observed_at >= since]
    first = min((reading.observed_at for reading in timed), default=None)
    return [reading for reading in timed if reading.observed_at == first]


def window(harness: str, limit_id: str, minutes: int, *, now: float | None = None,
           env: Mapping[str, str] | None = None,
           usage_account: str | None = None) -> Window | None:
    """One window, `(harness, limit_id, minutes)`, at `now`, from the readings store as
    it is: the row `limits()` would pick for it and the readings of the row's period.

    None when the store holds no reading of the window under the history cap: no store
    yet, a store an older usage wrote, or Claude with turns absent and
    `limits.pull_claude` off, whose rows `limits()` answers `unavailable`. Nothing is
    written: the store is not created, brought up to date or pruned, no rollout is read
    and nothing is pulled. Raises ValueError for
    another harness, `moxi.store.StoreTooNew` for a store a newer usage wrote, and
    `moxi.config.ConfigError` when usage's config cannot be read.
    """
    now = time.time() if now is None else float(now)
    loaded = _load_window(harness, limit_id, minutes, now=now, env=env,
                          usage_account=usage_account, include_answer=True)
    if loaded is None:
        return None
    found, settings, account, answer = loaded
    if answer is not None:
        row = replace(_claude_answer_row(answer, now=now), usage_account_name=account.name)
        return Window(now=now, row=row, last=answer, first=None, count=0)
    row = replace(window_row(
        harness, found, now=now,
        projection_minutes=float(settings["limits.projection_minutes"])),
        usage_account_id=account.id, usage_account_name=account.name,
        source_root=found[0].source_root or account.source_root)
    winner = pick(harness, found, now)
    readings = period(found, winner)
    first = readings[0] if readings and readings[0] != winner else None
    return Window(now=now, row=row, last=winner, first=first, count=len(readings))


def _window_readings(harness: str, limit_id: str, minutes: int, *, now: float,
                     env: Mapping[str, str] | None, usage_account: str | None = None,
                     ) -> tuple[list[Reading], Mapping[str, Any], Any] | None:
    """Only stored evidence of one window under the history cap, with its settings."""
    loaded = _load_window(harness, limit_id, minutes, now=now, env=env,
                          usage_account=usage_account, include_answer=False)
    if loaded is None:
        return None
    found, settings, account, _ = loaded
    return found, settings, account


def _load_window(harness: str, limit_id: str, minutes: int, *, now: float,
                 env: Mapping[str, str] | None, usage_account: str | None,
                 include_answer: bool,
                 ) -> tuple[list[Reading], Mapping[str, Any], Any, Reading | None] | None:
    """Open an existing store without writing. A direct answer is returned only
    when requested and newer than every session report of this window."""
    if harness not in HARNESSES:
        raise ValueError(f"{harness!r} is not a harness with limits; use {' or '.join(HARNESSES)}")
    from moxi.store import StoreError, StoreTooNew, connect

    from .settings import current

    settings = current(env)
    account = _account_targets(harness, usage_account, settings, env)[0]
    if harness == CLAUDE and not _turns_available(settings):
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
        ownership = ("(usage_account_id = ? OR usage_account_id IS NULL)"
                     if not account.configured else "usage_account_id = ?")
        oldest = store.cutoff(now, float(settings["limits.history_days"]))
        found = [Reading(*row) for row in conn.execute(
            f"SELECT {', '.join(Reading._fields)} FROM readings WHERE {ownership} "
            "AND harness = ? AND limit_id = ? AND window_minutes = ? "
            "AND observed_at >= ?",
            (account.id, harness, limit_id, minutes, oldest))]
        answer = None
        if include_answer and harness == CLAUDE and limit_id == MAIN_LIMIT[CLAUDE]:
            newest = _window_reports(found).get((harness, limit_id, minutes), float("-inf"))
            answer = next((item for item in store.claude_answers(
                conn, account.id, oldest=oldest, source_root=account.source_root)
                if item.window_minutes == minutes and item.observed_at > newest), None)
    finally:
        conn.close()
    return (found, settings, account, answer) if found or answer is not None else None


def current(harness: str, limit_id: str, minutes: int, *, now: float | None = None,
            env: Mapping[str, str] | None = None,
            usage_account: str | None = None) -> Current | None:
    """One window's `fresh` row at `now` and the readings it is read from, as `window()`
    reads them; None where `window()` answers None, the row is from a direct Claude
    answer or the row is not `fresh`.
    Raises as `window()` does."""
    now = time.time() if now is None else float(now)
    loaded = _load_window(harness, limit_id, minutes, now=now, env=env,
                          usage_account=usage_account, include_answer=True)
    if loaded is None:
        return None
    found, settings, account, answer = loaded
    if answer is not None:
        return None
    recent_minutes = int(settings["limits.projection_minutes"])
    row = replace(window_row(harness, found, now=now,
                             projection_minutes=recent_minutes),
                  usage_account_id=account.id, usage_account_name=account.name,
                  source_root=found[0].source_root or account.source_root)
    if row.state != FRESH:
        return None
    winner = pick(harness, found, now)
    return Current(now=now, row=row, last=winner, held=tuple(period(found, winner)),
                   found=tuple(found), history_days=float(settings["limits.history_days"]),
                   recent_minutes=recent_minutes)


def readings(harness: str, limit_id: str, minutes: int, *, now: float | None = None,
             env: Mapping[str, str] | None = None,
             usage_account: str | None = None) -> Readings | None:
    """One window's current period at `now`, read as `window()` reads it, with its
    readings, the recent, day and window paces and the rate the rest of it needs
    (module doc). None where `window()` answers None and when the window's row is not
    `fresh`: a window whose reset has passed, or whose reading gave no percent, has no
    current period to read. Raises as `window()` does."""
    found = current(harness, limit_id, minutes, now=now, env=env,
                    usage_account=usage_account)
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


def fall_words(row: Row, *, now: float) -> str | None:
    """A row's fall in words, or None: `7d fell to 19% used at 19:01, 68% used before,
    ahead of its reset at Tue 00:52`. The two times name their days as
    `unscheduled_reset_words` has them."""
    fall = row.fall
    if fall is None:
        return None
    from moxi import times

    seen, scheduled = fall.observed_at, fall.scheduled_reset_at
    named = times.day(seen) != times.day(scheduled)
    return (f"{row.label} fell to {fall.used_percent:.0f}% used at "
            f"{times.near(seen, now=now, say_today=named)}, "
            f"{fall.before_percent:.0f}% used before, ahead of its reset at "
            f"{times.near(scheduled, now=now, say_today=named)}")


def harness_rows(harness: str, found: list[Reading], *, now: float, days: float,
                 projection_minutes: float, usage_account_id: str | None = None,
                 source_root: str | None = None) -> list[Row]:
    """One harness's rows from its stored readings: one per window, the 5h and 7d of its
    reader's `windows()` always among them, ordered by limit (the main one first) then
    duration. A harness in `CHOSEN_LENGTH` gets one shorter row (`_one_shorter`)."""
    found = _one_shorter(harness, found)
    by_window: dict[tuple, list[Reading]] = {}
    for reading in found:
        by_window.setdefault(reading.window, []).append(reading)
    rows = [window_row(harness, group, now=now, projection_minutes=projection_minutes)
            for group in by_window.values()]
    newest: dict[str, float] = {}
    for reading in found:
        newest[reading.limit_id] = max(newest.get(reading.limit_id, float("-inf")),
                                       _reported_at(reading))
    rows = [replace(row, reason=NOT_REPORTED, age_s=UNKNOWN)
            if row.state == RESET and row.seen_at < newest[row.limit_id] else row
            for row in rows]
    main = MAIN_LIMIT[harness]
    for window_name in windows(harness):
        minutes = FIVE_HOUR if window_name == "5h" else SEVEN_DAY
        if (harness, main, minutes) not in by_window:
            rows.append(_missing(harness, minutes, _no_reading(harness, days),
                                 usage_account_id=usage_account_id,
                                 source_root=source_root))
    rows.sort(key=lambda r: (r.limit_id != main, r.limit_id, r.window_minutes is UNKNOWN,
                             0 if r.window_minutes is UNKNOWN else r.window_minutes))
    return rows


def _one_shorter(harness: str, found: list[Reading]) -> list[Reading]:
    """`found` with one shorter window, for a harness in `CHOSEN_LENGTH`.

    Of the main limit's readings that aren't 7 days, it keeps those of the length of the
    one reported last (`_reported_at`), or those of no length when that one gives none.
    The others stay in the store, untouched until the history cap prunes them, and give
    no row. Any other harness's readings come back as they are."""
    if harness not in CHOSEN_LENGTH:
        return found
    main = MAIN_LIMIT[harness]
    shorter = [r for r in found if r.limit_id == main and r.window_minutes != SEVEN_DAY]
    if not shorter:
        return found
    keep = max(shorter, key=lambda r: (_reported_at(r), r.observed_at)).window_minutes
    return [r for r in found
            if r.limit_id != main or r.window_minutes in (SEVEN_DAY, keep)]


def window_row(harness: str, found: list[Reading], *, now: float,
               projection_minutes: float) -> Row:
    """The row of one window from its readings (all of one window, at least one)."""
    winner = pick(harness, found, now)
    state, reason = row_state(winner.used_percent, winner.resets_at, now)
    if _load_extra(winner.extra).get("disabled") is True:
        state, reason = UNAVAILABLE, DISABLED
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
               fit=fit, opened=opened(found, winner), extra=_load_extra(winner.extra),
               usage_account_id=winner.usage_account_id,
               source_root=winner.source_root, plan_epoch_id=winner.plan_epoch_id)


def _reported_at(reading: Reading) -> float:
    """When this reading's figures were last reported: `seen_at`, else `observed_at`."""
    return reading.observed_at if reading.seen_at is None else reading.seen_at


def _window_reports(found: list[Reading]) -> dict[tuple[str, str, int | None], float]:
    reports: dict[tuple[str, str, int | None], float] = {}
    for reading in found:
        reports[reading.window] = max(reports.get(reading.window, float("-inf")),
                                      reading.observed_at, _reported_at(reading))
    return reports


def _claude_answer_row(answer: Reading, *, now: float) -> Row:
    state, reason = row_state(answer.used_percent, answer.resets_at, now)
    if answer.resets_at is None:
        reason = claude_limits.NO_WINDOW
    return Row(harness=answer.harness, limit_id=answer.limit_id,
               window_minutes=answer.window_minutes,
               label=label(answer.window_minutes, answer.limit_id, answer.slot),
               state=state, reason=reason, slot=answer.slot,
               used_percent=answer.used_percent, resets_at=_said(answer.resets_at),
               observed_at=answer.observed_at, seen_at=answer.observed_at,
               age_s=now - answer.observed_at, source=answer.source,
               usage_account_id=answer.usage_account_id, source_root=answer.source_root)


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


# --- bringing Grok up to date ---------------------------------------------------------

def _read_grok(conn: sqlite3.Connection, *, now: float, days: float,
               env: Mapping[str, str] | None, source_root: str,
               usage_account_id: str, include_legacy: bool = False) -> list[str]:
    """Store new weekly credit readings from Grok's unified log."""
    from moxi_sessions import api as sessions

    path = os.path.join(os.path.dirname(source_root), "logs", "unified.jsonl")
    from pathlib import Path

    path = Path(path)
    if not path.exists():
        return []
    ownership = ("(usage_account_id = ? OR usage_account_id IS NULL)"
                 if include_legacy else "usage_account_id = ?")
    newest = conn.execute(
        f"SELECT max(observed_at) FROM readings WHERE {ownership} "
        "AND harness = ? AND source = ?",
        (usage_account_id, GROK, store.GROK_LOG)).fetchone()[0]
    stop = store.cutoff(now, days) if newest is None else max(store.cutoff(now, days), newest)
    found: list[Reading] = []
    try:
        with sessions.read_back(path, block=65_536, limit=8_388_608) as back:
            for raw, _ in back:
                try:
                    entry = json.loads(raw)
                except (UnicodeDecodeError, ValueError):
                    continue
                reading = store.grok_reading(entry)
                if reading is None:
                    continue
                if reading.observed_at <= stop:
                    break
                found.append(reading._replace(source_root=source_root,
                                              usage_account_id=usage_account_id))
    except OSError as exc:
        return [f"Grok credits log could not be read: {_describe(exc)}"]
    store.store(conn, found, now=now, days=days, env=env)
    return []


# --- bringing Codex up to date --------------------------------------------------------

def _read_rollout(conn: sqlite3.Connection, *, now: float, days: float,
                  env: Mapping[str, str] | None, source_root: str,
                  usage_account_id: str, include_legacy: bool = False) -> list[str]:
    """Store the readings of the newest rollout by mtime written since the store's newest
    reading from it. Returns the problems met, in words."""
    from moxi_sessions import api as sessions

    oldest = store.cutoff(now, days)
    ownership = ("(usage_account_id = ? OR usage_account_id IS NULL)"
                 if include_legacy else "usage_account_id = ?")
    newest = conn.execute(
        f"SELECT max(observed_at) FROM readings WHERE {ownership} "
        "AND harness = ? AND source = ?",
        (usage_account_id, CODEX, store.ROLLOUT)).fetchone()[0]
    since = oldest if newest is None else max(oldest, newest - _MTIME_SLACK)
    try:
        listing = sessions.sources(CODEX, root=source_root, modified_since=since,
                                   heads=False)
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
    held = conn.execute(
        f"SELECT max(observed_at) FROM readings WHERE {ownership} "
        "AND harness = ? AND source = ? AND session_id = ?",
        (usage_account_id, CODEX, store.ROLLOUT,
         entry.source.session_id)).fetchone()[0]
    stop = oldest if held is None else max(oldest, held)
    found: list[Reading] = []
    try:
        with sessions.records_back(entry, kinds={"limits"}) as back:
            for record in back:
                got = store.codex_readings(record)
                if got and got[0].observed_at <= stop:
                    break
                found.extend(reading._replace(source_root=source_root,
                                              usage_account_id=usage_account_id)
                             for reading in got)
    except sessions.Unreadable as exc:
        return [f"the newest Codex rollout could not be read: {exc.reason}"]
    store.store(conn, found, now=now, days=days, env=env)
    return []


def _maybe_pull(conn: sqlite3.Connection, *, now: float, days: float,
                after: float, source_root: str, usage_account_id: str,
                env: Mapping[str, str] | None,
                include_legacy: bool = False) -> Pull | None:
    """Pull a Codex reading through turns when the newest stored one is older than
    `after` seconds, or there is none. None when no pull was wanted. A pull that was
    tried and brought no reading is remembered, and the next waits `after` seconds from
    it, so a call never waits out a pull that just failed."""
    ownership = ("(usage_account_id = ? OR usage_account_id IS NULL)"
                 if include_legacy else "usage_account_id = ?")
    newest = conn.execute(
        f"SELECT max(observed_at) FROM readings WHERE {ownership} AND harness = ?",
        (usage_account_id, CODEX)).fetchone()[0]
    if newest is not None and now - newest < after:
        return None
    failed = store.last_failed_pull(conn)
    if failed is not None and 0 <= now - failed < after:
        return Pull(tried=False, ok=False,
                    reason=f"the last pull, {_ago(now - failed)} ago, brought no reading; "
                           "the next waits for limits.codex_pull_after_s")
    pulled = _pull(conn, now=now, days=days, source_root=source_root,
                   usage_account_id=usage_account_id, env=env)
    if pulled.tried:
        store.note_pull(conn, now=now, failed=not pulled.ok)
    return pulled


def _run_command_readers(conn: sqlite3.Connection, targets: list[Any], *, now: float,
                         days: float, settings: Any, env: Mapping[str, str] | None,
                         notes: list[str]) -> tuple[dict[tuple[str, str], Any], list[str]]:
    """Claim and run the due harness usage commands for `targets`, side by side."""
    from . import limit_commands

    outcomes: dict[tuple[str, str], Any] = {}
    jobs: list[Any] = []
    job_keys: list[tuple[str, str]] = []

    def store_failed(reader: Any) -> Any:
        log.warning("usage command read failed: %s %s", reader.harness,
                    limit_commands.UNSUPPORTED)
        return limit_commands.CommandRead(
            harness=reader.harness, outcome=limit_commands.UNSUPPORTED,
            reason=limit_commands.reason_for(reader, limit_commands.UNSUPPORTED,
                                             env=env))

    for account in targets:
        reader = limit_commands.reader_for(account.harness)
        if reader is None:
            continue
        key = (account.id, account.harness)
        if not limit_commands.is_on(reader, settings):
            outcomes[key] = limit_commands.CommandRead(
                harness=reader.harness, outcome=limit_commands.TURNED_OFF,
                reason=limit_commands.reason_for(reader, limit_commands.TURNED_OFF,
                                                 env=env))
            continue
        try:
            can_select = reader.account_env is not None or _is_process_root(account, env)
        except Exception:  # noqa: BLE001 - limits() never raises for a reader
            outcomes[key] = store_failed(reader)
            continue
        if not can_select:
            outcomes[key] = limit_commands.CommandRead(
                harness=reader.harness, outcome=limit_commands.OTHER_ACCOUNT,
                reason=limit_commands.reason_for(reader, limit_commands.OTHER_ACCOUNT,
                                                 env=env))
            continue
        after = limit_commands.pull_after_s(reader, settings)
        ownership = ("(usage_account_id = ? OR usage_account_id IS NULL)"
                     if not account.configured else "usage_account_id = ?")
        reported = ("max(observed_at, coalesce(seen_at, observed_at))"
                    if account.harness == CLAUDE else "observed_at")
        newest = conn.execute(
            f"SELECT max({reported}) FROM readings WHERE {ownership} AND harness = ?",
            (account.id, account.harness)).fetchone()[0]
        if account.harness == CLAUDE:
            answers = store.claude_answers(conn, account.id, oldest=store.cutoff(now, days),
                                           source_root=account.source_root)
            times = [answer.observed_at for answer in answers]
            if newest is not None:
                times.append(newest)
            newest = max(times, default=None)
        if newest is not None and now - newest < after:
            continue
        try:
            if account.harness == CLAUDE:
                refusal = claude_limits.refusal(conn, account.id, now=now, env=env)
                if refusal is not None:
                    outcomes[key] = limit_commands.CommandRead(
                        harness=reader.harness, outcome=refusal,
                        reason=limit_commands.reason_for(reader, refusal, env=env))
                    continue
            last = store.command_read(conn, usage_account_id=account.id,
                                      harness=account.harness)
        except Exception:  # noqa: BLE001 - limits() never raises for a reader
            outcomes[key] = store_failed(reader)
            continue
        last_attempt = None
        if last is not None:
            times = [value for value in (last["claimed_at"], last["tried_at"])
                     if value is not None]
            last_attempt = max(times) if times else None
        if last_attempt is not None and now - last_attempt < after:
            if last is not None and last["outcome"] and last["outcome"] != limit_commands.OK:
                outcomes[key] = limit_commands.CommandRead(
                    harness=reader.harness, outcome=last["outcome"],
                    reason=limit_commands.reason_for(
                        reader, last["outcome"], env=env, version=last["version"],
                        exit_code=last["exit_code"]),
                    exit_code=last["exit_code"], version=last["version"],
                    version_ok=last["version_ok"])
            continue
        try:
            claimed = store.claim_command_read(
                conn, usage_account_id=account.id, harness=account.harness,
                now=now, after_s=after)
            if claimed and reader.terminal is not None:
                # a screen read can outlast this process, which must leave an outcome
                store.note_command_read(
                    conn, usage_account_id=account.id, harness=account.harness,
                    tried_at=now, outcome=limit_commands.NOT_FINISHED, exit_code=None,
                    version=None, version_ok=None)
        except Exception:  # noqa: BLE001 - limits() never raises for a reader
            outcomes[key] = store_failed(reader)
            continue
        if not claimed:
            continue

        def job(on_start: Any, on_done: Any, *, _reader: Any = reader,
                _account: Any = account) -> tuple[tuple[str, str], Any]:
            result = limit_commands.read_one(
                _reader, usage_account_id=_account.id,
                source_root=_account.source_root, now=now, days=days, env=env,
                on_start=on_start, on_done=on_done)
            if result.outcome == limit_commands.INTERRUPTED:
                return (_account.id, _account.harness), result
            try:
                noted = store.open_store(env)
                try:
                    store.note_command_read(
                        noted, usage_account_id=_account.id,
                        harness=_reader.harness, tried_at=now,
                        outcome=result.outcome, exit_code=result.exit_code,
                        version=result.version, version_ok=result.version_ok)
                finally:
                    noted.close()
            except Exception:  # noqa: BLE001 - limits() never raises for a reader
                log.warning("usage command read failed: %s %s", _reader.harness,
                            limit_commands.UNSUPPORTED)
                return (_account.id, _account.harness), limit_commands.CommandRead(
                    harness=_reader.harness, outcome=limit_commands.UNSUPPORTED,
                    reason=limit_commands.reason_for(
                        _reader, limit_commands.UNSUPPORTED, env=env))
            return (_account.id, _account.harness), result

        jobs.append(job)
        job_keys.append(key)
    if jobs:
        for key, result in limit_commands.run_due(jobs):
            if result.outcome == limit_commands.INTERRUPTED:
                continue
            outcomes[key] = result
    return outcomes, notes


def _with_command_note(row: Row, result: Any) -> Row:
    if row.observed_at is UNKNOWN:
        return replace(row, state=UNAVAILABLE, reason=result.reason)
    return replace(row, note=f"no newer reading: {result.reason}")


def _ago(seconds: float) -> str:
    seconds = int(seconds)
    return f"{seconds} s" if seconds < 120 else f"{seconds // 60} min"


def _pull(conn: sqlite3.Connection, *, now: float, days: float, source_root: str,
          usage_account_id: str, env: Mapping[str, str] | None) -> Pull:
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
    found = [r._replace(source_root=source_root, usage_account_id=usage_account_id)
             for record in records for r in store.codex_readings(record)]
    if not found:
        return Pull(tried=True, ok=False, via=via,
                    reason="the pulled reading held no window with a duration")
    added = store.store(conn, found, now=now, days=days, env=env)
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


def _turns_available(settings: Settings) -> bool:
    """Whether either source of Claude limits is available."""
    from moxi import modules

    return settings["limits.pull_claude"] or modules.available("turns")


# --- small pieces ---------------------------------------------------------------------

def _account_targets(harness: str | None, usage_account: str | None,
                     settings: Any, env: Mapping[str, str] | None) -> list[Any]:
    from . import accounts

    if usage_account is not None:
        account = accounts.by_id(usage_account, settings, env=env)
        if harness is not None and account.harness != harness:
            raise ValueError(
                f"usage account {usage_account!r} belongs to {account.harness}, not {harness}")
        if account.harness not in HARNESSES:
            raise ValueError(f"usage account {usage_account!r} has no limits reader")
        return [account]
    if harness is not None:
        return [accounts.compatibility(harness, settings, env=env)]
    return [account for account in accounts.all_accounts(settings, env=env)
            if account.harness in HARNESSES]


def _is_process_root(account: Any, env: Mapping[str, str] | None) -> bool:
    from moxi_sessions import api as sessions

    from .accounts import normalize

    return normalize(sessions.root(account.harness, env), env) == account.source_root


def _stored(conn: sqlite3.Connection, wanted: list[Any],
            oldest: float) -> dict[str, list[Reading]]:
    out: dict[str, list[Reading]] = {}
    for account in wanted:
        ownership = ("(usage_account_id = ? OR usage_account_id IS NULL)"
                     if not account.configured else "usage_account_id = ?")
        for row in conn.execute(
                f"SELECT {', '.join(Reading._fields)} FROM readings "
                f"WHERE {ownership} AND harness = ? AND observed_at >= ?",
                (account.id, account.harness, oldest)):
            reading = Reading(*row)
            out.setdefault(account.id, []).append(reading)
    return out


def _missing(harness: str, minutes: int, reason: str, *,
             usage_account_id: str | None = None,
             source_root: str | None = None) -> Row:
    limit_id = MAIN_LIMIT[harness]
    return Row(harness=harness, limit_id=limit_id, window_minutes=minutes,
               label=label(minutes, limit_id), state=UNAVAILABLE, reason=reason,
               usage_account_id=usage_account_id, source_root=source_root)


def _no_reading(harness: str, days: float) -> str:
    if harness == CLAUDE:
        return f"Claude has not reported this window in the last {days:g} days"
    from moxi.harnesses import display_name

    return f"no {display_name(harness)} reading of this window in the last {days:g} days"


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


def format_reset(epoch: Any, now: float) -> str:
    """A reset in the shown zone and clock: `18:20` today, `Fri Nov 13 09:00` in the
    coming week, `Nov 4 19:12` beyond it; `unknown` for None or `UNKNOWN`."""
    if epoch is None or epoch is UNKNOWN:
        return "unknown"
    from moxi import times

    return times.near(epoch, now=now)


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
    """Room marks, wrap marks, a floor of usage points, what to do when a window can't be
    told, and the reader.

    `when_unknown` is `wait` or `go`, for the marks. `min_usage_points_left` is the
    usage points of 100 a window must keep after the job, None for no floor;
    `when_usage_points_unknown` (`wait` or `go`) answers a window where the floor can't
    be told. `plan` names the harness whose plan readings the rule reads; None reads the
    entry harness. A rule with no marks, no wrap marks and no floor is no rule.
    """

    marks: tuple[LimitMark, ...] = ()
    wrap_marks: tuple[LimitMark, ...] = ()
    when_unknown: str = "wait"
    plan: str | None = None
    min_usage_points_left: float | None = None
    when_usage_points_unknown: str = "wait"


_RULE_FIELDS = frozenset({"marks", "min_usage_points_left", "plan", "wrap_marks",
                          "when_unknown", "when_usage_points_unknown"})
_MARK_FIELDS = frozenset({"window", "percent", "pace"})
_MAIN_WINDOWS = ("5h", "7d")
_WINDOW_MINUTES = {"5h": FIVE_HOUR, "7d": SEVEN_DAY}
_SCOPED_WINDOW = re.compile(r"(5h|7d|[1-9]\d*m) (\S+)\Z")
_MINUTE_WINDOW = re.compile(r"([1-9]\d*)m\Z")


def rule(mapping: Mapping[str, Any]) -> Rule:
    """The limit rule `mapping` describes.

    `plan`, when present, names a harness in `HARNESSES`; it does not need to match the
    harness whose room is being checked. Raises `RuleError`, naming the key, for every
    other bad field or value.
    """
    problems = _shape_problems(mapping)
    if problems:
        raise RuleError(problems[0])
    return Rule(marks=_marks_of(mapping.get("marks", ())),
                wrap_marks=_marks_of(mapping.get("wrap_marks", ())),
                when_unknown=str(mapping.get("when_unknown", "wait")),
                plan=mapping.get("plan"),
                min_usage_points_left=_number(mapping.get("min_usage_points_left")),
                when_usage_points_unknown=str(
                    mapping.get("when_usage_points_unknown", "wait")))


def check_rule(harness: str, mapping: Mapping[str, Any]) -> list[str]:
    """Every problem with `mapping` as a limit rule for `harness`.

    The shape problems are those `rule` raises, all of them. Reader problems use
    `mapping["plan"]` when present, otherwise `harness`. A selected harness with no
    reader, and a main window (`5h` or `7d`) its reader does not give, are named too.
    This reads no reading.
    """
    plan = _plan_harness(harness, mapping)
    return _shape_problems(mapping) + _harness_problems(plan, mapping)


def _shape_problems(mapping: Any) -> list[str]:
    if not isinstance(mapping, Mapping):
        return ["rule: a limit rule is a table"]
    problems: list[str] = []
    for key in sorted(set(mapping) - _RULE_FIELDS):
        problems.append(f"{key}: unknown field")
    if "plan" in mapping and mapping["plan"] not in HARNESSES:
        problems.append(
            f"plan: {mapping['plan']!r} is not a harness whose plan limits usage reads")
    if "when_unknown" in mapping and mapping["when_unknown"] not in ("wait", "go"):
        problems.append(f"when_unknown: {mapping['when_unknown']!r} is not wait or go")
    if ("when_usage_points_unknown" in mapping
            and mapping["when_usage_points_unknown"] not in ("wait", "go")):
        problems.append("when_usage_points_unknown: "
                        f"{mapping['when_usage_points_unknown']!r} is not wait or go")
    if "min_usage_points_left" in mapping:
        floor = _number(mapping["min_usage_points_left"])
        if floor is None or not 0 <= floor <= 100:
            problems.append("min_usage_points_left: "
                            f"{mapping['min_usage_points_left']!r} is not a number from "
                            "0 to 100")
    if "marks" in mapping:
        problems.extend(_mark_problems("marks", mapping["marks"], pace_ok=True))
    if "wrap_marks" in mapping:
        problems.extend(_mark_problems("wrap_marks", mapping["wrap_marks"], pace_ok=False))
    return problems


def _plan_harness(harness: str, mapping: Any) -> str:
    """The harness whose plan the rule reads, falling back to the entry harness when
    the mapping or its `plan` field is not valid enough to select a reader."""
    if not isinstance(mapping, Mapping):
        return harness
    plan = mapping.get("plan")
    return plan if isinstance(plan, str) and plan in HARNESSES else harness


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


# --- the room answer ------------------------------------------------------------------

_STALE = "stale"
_UNREAD = "unread"


@dataclass(frozen=True, kw_only=True, slots=True)
class WindowRoom:
    """One mark of a rule on its window.

    `kind` is `mark` or `wrap`. `percent` is set for a percent mark and `pace` for a
    pace mark; the other is None. `line_percent` is a pace mark's line at `now`, None
    when the mark has no line to draw. `state` is `fresh`, `reset`, `stale`, `unread`
    or `unavailable`. `over` is true only when the mark is over; under and a window
    that cannot be told are both false, and `state` says which. `room_at` is when this
    mark stops being over if only the clock moves, None when it is not over. A reset
    window's `used_percent` is the reading's figure; the mark is judged as 0% used.
    """

    window: str
    kind: str
    state: str
    over: bool
    percent: float | None = None
    pace: float | None = None
    line_percent: float | None = None
    used_percent: Any = UNKNOWN
    resets_at: Any = UNKNOWN
    age_s: Any = UNKNOWN
    room_at: float | None = None

    def as_dict(self) -> dict[str, Any]:
        """JSON-ready: times as ISO 8601 UTC, and an `UNKNOWN` value left out and named
        in `"unknown"`."""
        out: dict[str, Any] = {
            "window": self.window, "kind": self.kind, "percent": self.percent,
            "pace": self.pace, "line_percent": self.line_percent, "state": self.state,
            "used_percent": self.used_percent, "resets_at": iso(self.resets_at),
            "age_s": self.age_s, "over": self.over, "room_at": iso(self.room_at),
        }
        unknown = [name for name, value in out.items() if value is UNKNOWN]
        for name in unknown:
            del out[name]
        if unknown:
            out["unknown"] = unknown
        return out


@dataclass(frozen=True, kw_only=True, slots=True)
class Room:
    """Whether `harness` has room under its limit rule at `now`.

    `has_room` is the answer. `reason` is `no-rule`, `under` or `no-rate` (a floor alone,
    on no window with a rate ever known) when it does, `signed-out`, `at-mark`, `pace`,
    `usage-points` (a window would keep less than the floor) or `no-reader` when it does
    not, and `stale`, `unread` or `unavailable` when the deciding mark's window cannot be
    told (room is then the rule's `when_unknown`), or `usage-points-unknown` when a
    floor window cannot be told (room is then `when_usage_points_unknown`). `signed-out` holds room only while the account's stored
    signed-out read is at most two hours old (`signin.SIGNED_OUT_MAX_AGE_S`); older reads count
    as unknown and leave the limits decision unchanged.
    `window` is the key of the window that decided, None for `signed-out`, `no-rule` and
    `no-reader`.
    `used_percent`, `resets_at` and `age_s` are that window's, `UNKNOWN` where it was
    not read. `room_at` is when room is expected if only the clock moves, None when no
    mark is over. `wrap` is true when a wrap mark is over. `windows` is one
    `WindowRoom` per mark and wrap mark, marks first. `floor_windows` is one
    `points.FloorWindow` per plan window of the account when the rule has a floor, and
    `floor_window` the one that decided the floor, None when it applies to no window.
    `why` is one line in words.
    """

    harness: str
    has_room: bool
    reason: str
    wrap: bool
    windows: tuple[WindowRoom, ...]
    now: float
    why: str
    usage_account_id: str | None = None
    window: str | None = None
    used_percent: Any = UNKNOWN
    resets_at: Any = UNKNOWN
    age_s: Any = UNKNOWN
    room_at: float | None = None
    floor_windows: tuple[Any, ...] = ()
    floor_window: Any = None

    def as_dict(self) -> dict[str, Any]:
        """JSON-ready: times as ISO 8601 UTC, and an `UNKNOWN` value left out and named
        in `"unknown"`."""
        out: dict[str, Any] = {
            "harness": self.harness, "has_room": self.has_room, "reason": self.reason,
            "window": self.window, "used_percent": self.used_percent,
            "resets_at": iso(self.resets_at), "age_s": self.age_s,
            "room_at": iso(self.room_at), "wrap": self.wrap,
            "windows": [item.as_dict() for item in self.windows],
            "now": iso(self.now), "why": self.why,
            "usage_account_id": self.usage_account_id,
            "floor_windows": [item.as_dict() for item in self.floor_windows],
            "floor_window": (None if self.floor_window is None
                             else self.floor_window.as_dict()),
        }
        unknown = [name for name, value in out.items() if value is UNKNOWN]
        for name in unknown:
            del out[name]
        if unknown:
            out["unknown"] = unknown
        return out


def room(harness: str, rule: Mapping[str, Any] | Rule | None = None, *,
         now: float | None = None, pull: bool = True,
         env: Mapping[str, str] | None = None,
         usage_account: str | None = None, work: str | None = None) -> Room:
    """Whether `harness` has room under `rule` at `now`.

    `rule` is a limit-rule mapping or a `Rule`. Its `plan` selects the harness whose
    readings, compatible account and wording are used; it defaults to `harness`.
    The answer's `harness` remains the harness being checked. An explicit
    `usage_account` must belong to the selected plan harness. Before marks are
    considered, a stored `signed-out` read at most two hours old (`signin.SIGNED_OUT_MAX_AGE_S`)
    has no room, reason `signed-out` and no wrap, even with no rule; an older
    `signed-out` read counts as `unknown` and changes no room. Otherwise, None, or a
    rule with no marks and no wrap marks, is no rule: room, and no wrap. A bad rule
    raises `RuleError`. A selected harness with no reader, or a main window its reader
    does not give, answers `no-reader` and is not an error.

    A mark is over, under or cannot be told by `_mark_over`, and the wrap marks use
    that same test. The first match decides room: a recent `signed-out` read; no marks;
    no reader; some mark over
    (the one whose `room_at` is latest, a tie going to the first in the rule); some
    mark that cannot be told (the first, and room is `when_unknown`); else under, and
    the deciding mark is the one with the least room left. A known no beats a window
    that cannot be told. `wrap` is worked out on its own: true when any wrap mark is
    over. A wrap mark that cannot be told sets no wrap.

    A floor (`min_usage_points_left`) is checked on each plan window of the account by
    `points.floor_windows`, for one job of `work` as `harness` runs it. A known no
    from either rule refuses: a mark over first, then a window the job would leave
    under the floor (`usage-points`). Then a mark that cannot be told follows
    `when_unknown`, and a floor window that cannot be told follows
    `when_usage_points_unknown` (`usage-points-unknown`). A window with no rate ever
    known takes no part in the floor; a floor alone on no such window is room
    (`no-rate`). The floor is not a mark: a harness with no reader is not `no-reader`
    for it.

    `pull` is as in `limits()`. This launches nothing and reads no launcher config.
    Raises `moxi.config.ConfigError` when a rule that is read needs usage's config and
    it cannot be read. `now` None is the clock.
    """
    parsed = _as_rule(rule)
    now = time.time() if now is None else float(now)
    plan = parsed.plan or harness
    from moxi.config import ConfigError

    from . import signin
    from .settings import current

    try:
        account = _room_account(plan, usage_account, env)
    except ConfigError:
        if usage_account is not None or _is_rule(parsed):
            raise
        return _room_answer(harness, has_room=True, reason="no-rule", deciding=None,
                            wrap=False, built=[], now=now, why=_no_rule_why(harness))
    status = signin.effective(signin.latest(account.id, env=env), now=now)
    if status is not None and status.state == signin.SIGNED_OUT:
        return _room_answer(
            harness, has_room=False, reason="signed-out", deciding=None,
            wrap=False, built=[], now=now,
            why=f"{account.name} ({account.id}) is signed out, so there is no room.",
            usage_account_id=account.id)
    if not _is_rule(parsed):
        return _room_answer(harness, has_room=True, reason="no-rule", deciding=None,
                            wrap=False, built=[], now=now, why=_no_rule_why(harness),
                            usage_account_id=account.id)
    settings = current(env)
    max_age = float(settings["limits.max_age_s"])
    days = float(settings["limits.history_days"])
    rows, turns_down = _limit_rows(plan, now=now, pull=pull, env=env,
                                   settings=settings, usage_account_id=account.id)
    built = _build_rooms(parsed, harness=plan, rows=rows, turns_down=turns_down, now=now,
                         max_age=max_age)
    wrap = any(item.over for item in built if item.kind == "wrap")
    floor = parsed.min_usage_points_left
    if not parsed.marks and floor is None:
        return _room_answer(harness, has_room=True, reason="no-rule", deciding=None,
                            wrap=wrap, built=built, now=now,
                            why=_no_rule_why(harness, wrap=wrap),
                            usage_account_id=account.id)
    gap = _reader_gap(plan, parsed) if parsed.marks else None
    if gap is not None:
        return _room_answer(harness, has_room=False, reason="no-reader", deciding=None,
                            wrap=wrap, built=built, now=now, why=gap,
                            usage_account_id=account.id)
    marks = [item for item in built if item.kind == "mark"]
    decided = (_decide(marks, when_unknown=parsed.when_unknown) if marks else None)
    floored: list[Any] = []
    floor_note = None
    if floor is not None:
        from . import points

        floored, floor_note = points.floor_windows(
            account.id, harness=harness, work=work, floor=floor, rows=rows, now=now,
            max_age_s=max_age, env=env)
    point = _floor_decision(floored, when_unknown=parsed.when_usage_points_unknown)
    mark_why = (None if decided is None else
                _why(plan, decided[2], reason=decided[1], has_room=decided[0], days=days,
                     now=now, turns_down=turns_down))
    point_why = (None if floor is None else
                 _floor_why(plan, floored, point, note=floor_note))
    has_room, reason, deciding, deciding_floor = _combine(decided, point)
    parts = ((point_why, mark_why) if reason in _FLOOR_REASONS else (mark_why, point_why))
    why = " ".join(text for text in parts if text)
    return _room_answer(harness, has_room=has_room, reason=reason, deciding=deciding,
                        wrap=wrap, built=built, now=now, why=why,
                        usage_account_id=account.id, floor_windows=tuple(floored),
                        floor_window=deciding_floor)


_FLOOR_REASONS = ("usage-points", "usage-points-unknown")


def _is_rule(parsed: Rule) -> bool:
    return bool(parsed.marks or parsed.wrap_marks
                or parsed.min_usage_points_left is not None)


def _floor_decision(floored: list[Any], *,
                    when_unknown: str) -> tuple[bool, str, Any] | None:
    """`(has_room, reason, deciding window)` under the floor, None with no window it
    applies to. A short window refuses (the one leaving least); else a window that can't
    be told is `when_unknown` (the first); else room, the one leaving least deciding."""
    from . import points

    applies = [item for item in floored if item.state != points.NO_RATE]
    if not applies:
        return None

    def least(items: list[Any]) -> Any:
        return min(items, key=lambda item: item.after.value)

    short = [item for item in applies if item.state == points.SHORT]
    if short:
        return False, "usage-points", least(short)
    unknown = [item for item in applies if item.state == points.POINTS_UNKNOWN]
    if unknown:
        return when_unknown == "go", "usage-points-unknown", unknown[0]
    return True, "under", least(applies)


def _combine(decided: tuple[bool, str, WindowRoom] | None,
             point: tuple[bool, str, Any] | None,
             ) -> tuple[bool, str, WindowRoom | None, Any]:
    """The marks' and the floor's answers as one: a known no from either refuses, a
    mark over first; then a mark that can't be told and says wait; then a floor window
    that can't be told and says wait; else room."""
    mark_room = None if decided is None else decided[0]
    mark_over = decided is not None and decided[1] in ("at-mark", "pace")
    mark_deciding = None if decided is None else decided[2]
    point_window = None if point is None else point[2]
    if mark_over:
        return False, decided[1], mark_deciding, point_window
    if point is not None and point[1] == "usage-points":
        return False, point[1], None, point_window
    if decided is not None and decided[1] != "under" and not mark_room:
        return False, decided[1], mark_deciding, point_window
    if point is not None and point[1] == "usage-points-unknown" and not point[0]:
        return False, point[1], None, point_window
    if decided is not None and decided[1] != "under":
        return True, decided[1], mark_deciding, point_window
    if point is not None and point[1] == "usage-points-unknown":
        return True, point[1], None, point_window
    if decided is None and point is None:
        return True, "no-rate", None, None
    return True, "under", mark_deciding, point_window


def _floor_why(harness: str, floored: list[Any], point: tuple[bool, str, Any] | None, *,
               note: str | None) -> str:
    """The floor's part of the answer in words."""
    from moxi import times

    from . import points

    if note is not None:
        return f"The usage-point floor doesn't apply: {note}."
    if point is None:
        reasons = "; ".join(f"{item.window}: {item.reason}" for item in floored)
        if not floored:
            return "The usage-point floor doesn't apply: the account has no window."
        return f"The usage-point floor doesn't apply ({reasons})."
    has_room, reason, item = point
    window = f"{harness} {item.window}"
    if reason == "usage-points-unknown":
        tail = ("The rule says go, so the floor holds nothing." if has_room
                else "The floor waits.")
        clears = f" {item.clears[0].upper()}{item.clears[1:]}." if item.clears else ""
        return f"{window}'s usage points can't be told: {item.reason}.{clears} {tail}"
    shown = points.shown_points
    rate = ("" if item.rate_age_s is None else
            f", at its last known rate, {times.duration(item.rate_age_s)} old")
    verb = "under" if reason == "usage-points" else "at or above"
    text = (f"{window} has {shown(item.usage_points_left.value)} usage points left; the "
            f"job's predicted share is {shown(item.predicted.value)}{rate}, leaving "
            f"{shown(item.after.value)}, {verb} the floor of {_num(item.floor)}.")
    for other in floored:
        if other.reason == claude_limits.NO_WINDOW:
            text += f" Claude reports no {other.window} window now, so it counts as 0% used."
    skipped = [other.window for other in floored if other.state == points.NO_RATE]
    if skipped:
        text += (f" The floor doesn't apply to {', '.join(skipped)}: no rate was ever "
                 "known there.")
    return text


def _room_account(harness: str, usage_account: str | None,
                  env: Mapping[str, str] | None) -> Any:
    from . import accounts
    from .settings import current

    settings = current(env)
    if usage_account is None:
        return accounts.compatibility(harness, settings, env=env)
    account = accounts.by_id(usage_account, settings, env=env)
    if account.harness != harness:
        raise ValueError(
            f"usage account {usage_account!r} belongs to {account.harness}, not {harness}")
    return account


def _no_rule_why(harness: str, *, wrap: bool = False) -> str:
    text = f"{harness} has no limit rule, so it has room."
    if wrap:
        return f"{text} A wrap mark is over."
    return text


def _as_rule(value: Mapping[str, Any] | Rule | None) -> Rule:
    if value is None:
        return Rule()
    if isinstance(value, Rule):
        return rule(_rule_mapping(value))
    return rule(value)


def _rule_mapping(value: Rule) -> dict[str, Any]:
    """A `Rule` as the mapping `rule()` reads, so a hand-built one is checked by the
    same shape rules. A field that is not what a `Rule` holds is passed as it is, for
    the check to name."""
    mapping = {"marks": _marks_mapping(value.marks),
               "wrap_marks": _marks_mapping(value.wrap_marks),
               "when_unknown": value.when_unknown}
    if value.plan is not None:
        mapping["plan"] = value.plan
    if value.min_usage_points_left is not None:
        mapping["min_usage_points_left"] = value.min_usage_points_left
    mapping["when_usage_points_unknown"] = value.when_usage_points_unknown
    return mapping


def _marks_mapping(marks: Any) -> Any:
    if isinstance(marks, (str, bytes)) or not isinstance(marks, (list, tuple)):
        return marks
    return [_mark_mapping(mark) if isinstance(mark, LimitMark) else mark for mark in marks]


def _mark_mapping(mark: LimitMark) -> dict[str, Any]:
    found: dict[str, Any] = {"window": mark.window}
    if mark.percent is not None:
        found["percent"] = mark.percent
    if mark.pace is not None:
        found["pace"] = mark.pace
    return found


def _listed(parsed: Rule) -> list[tuple[str, LimitMark]]:
    """Marks, then wrap marks, each with its kind."""
    return ([("mark", mark) for mark in parsed.marks]
            + [("wrap", mark) for mark in parsed.wrap_marks])


def _reader_gap(harness: str, parsed: Rule) -> str | None:
    """The no-reader line, or None when every main window of the rule can be read."""
    given = windows(harness)
    if not given:
        return f"{harness} has no reader, so a limit rule cannot be read"
    missing: list[str] = []
    for mark in parsed.marks + parsed.wrap_marks:
        if (mark.window in _MAIN_WINDOWS and mark.window not in given
                and mark.window not in missing):
            missing.append(mark.window)
    if not missing:
        return None
    return f"{harness}'s reader does not give {missing[0]}"


def _limit_rows(harness: str, *, now: float, pull: bool, env: Mapping[str, str] | None,
                settings: Settings, usage_account_id: str) -> tuple[list[Row], bool]:
    """The account's limits rows and, for Claude, whether it cannot be read: turns
    absent and `limits.pull_claude` off."""
    if not windows(harness) or harness not in HARNESSES:
        return [], False
    rows = list(limits(harness=harness, now=now, pull=pull, env=env,
                       usage_account=usage_account_id).rows)
    return rows, harness == CLAUDE and not _turns_available(settings)


def _build_rooms(parsed: Rule, *, harness: str, rows: list[Row], turns_down: bool,
                 now: float, max_age: float) -> list[WindowRoom]:
    given = windows(harness)
    built: list[WindowRoom] = []
    for kind, mark in _listed(parsed):
        blocked = not given or (mark.window in _MAIN_WINDOWS and mark.window not in given)
        row = None if blocked else _find_row(rows, harness, mark.window)
        built.append(_window_room(mark, kind=kind, row=row, now=now, max_age=max_age,
                                  blocked=blocked, turns_down=turns_down))
    return built


def _find_row(rows: list[Row], harness: str, key: str) -> Row | None:
    """The limits row `key` names, or None when the store has no such window."""
    parsed = _window_limit(key)
    if parsed is None:
        return None
    minutes, limit_id = parsed
    if limit_id is None:
        limit_id = MAIN_LIMIT.get(harness)
        if limit_id is None:
            return None
    for row in rows:
        if (row.harness == harness and row.limit_id == limit_id
                and row.window_minutes == minutes):
            return row
    return None


def _window_limit(key: str) -> tuple[int, str | None] | None:
    """`(minutes, limit id)` for a window key. The limit id is None for the harness's
    main limit (`5h`, `7d`, `<n>m`)."""
    minutes = _window_minutes(key)
    if minutes is None or not isinstance(key, str):
        return None
    scoped = _SCOPED_WINDOW.fullmatch(key)
    if scoped:
        return minutes, scoped.group(2)
    return minutes, None


def _window_room(mark: LimitMark, *, kind: str, row: Row | None, now: float,
                 max_age: float, blocked: bool, turns_down: bool) -> WindowRoom:
    if blocked:
        state, used, resets, age = UNAVAILABLE, UNKNOWN, UNKNOWN, UNKNOWN
    else:
        state, used, resets, age = _classify(row, max_age=max_age, turns_down=turns_down)
    is_over, line, room_at = _mark_over(mark, state=state, used=used, resets=resets,
                                        now=now)
    return WindowRoom(window=mark.window, kind=kind, state=state, over=is_over,
                      percent=mark.percent, pace=mark.pace, line_percent=line,
                      used_percent=used, resets_at=resets, age_s=age, room_at=room_at)


def _classify(row: Row | None, *, max_age: float,
              turns_down: bool) -> tuple[str, Any, Any, Any]:
    """A window's room state and the reading's percent, reset and age."""
    if row is None:
        if turns_down:
            return UNAVAILABLE, UNKNOWN, UNKNOWN, UNKNOWN
        return _UNREAD, UNKNOWN, UNKNOWN, UNKNOWN
    if row.reason == NO_TURNS:
        return UNAVAILABLE, UNKNOWN, UNKNOWN, UNKNOWN
    if row.observed_at is UNKNOWN and row.used_percent is UNKNOWN:
        return _UNREAD, UNKNOWN, UNKNOWN, UNKNOWN
    used, resets, age = row.used_percent, row.resets_at, row.age_s
    if row.state == UNAVAILABLE or used is UNKNOWN:
        return UNAVAILABLE, used, resets, age
    if row.state == RESET:
        return RESET, used, resets, age
    if age is UNKNOWN or age > max_age:
        return _STALE, used, resets, age
    return FRESH, used, resets, age


def _mark_over(mark: LimitMark, *, state: str, used: Any, resets: Any,
               now: float) -> tuple[bool, float | None, float | None]:
    """Whether one mark is over, its pace line at `now`, and when it stops being over.

    Room marks and wrap marks both use this. A window that has reset is under, and
    counts as 0% used, however long ago it reset. A reading with a percent and a
    reset still ahead is over when a percent mark's used percent is at or past the
    mark, or a pace mark's is strictly above its line, however old the reading is.
    Not over on a current reading is under. Not over on a stale reading, or a window
    with no usable reading, cannot be told: that is not over, so a wrap mark in that
    state sets no wrap. The line is None for a percent mark and when no line can be
    drawn. The third value is set only when the mark is over.
    """
    if state == RESET or state not in (FRESH, _STALE):
        return False, None, None
    if not _finite_number(used) or not _finite_number(resets):
        return False, None, None
    minutes = _window_minutes(mark.window)
    if mark.pace is not None:
        if minutes is None:
            return False, None, None
        line = _pace_line(mark.pace, now=now, resets_at=float(resets), minutes=minutes)
        if float(used) > line:
            return True, line, _pace_room_at(mark.pace, used=float(used),
                                             resets_at=float(resets), minutes=minutes)
        return False, line, None
    if mark.percent is None or float(used) < mark.percent:
        return False, None, None
    return True, None, float(resets)


def _pace_line(pace: float, *, now: float, resets_at: float, minutes: int) -> float:
    """`pace` times the even rate, as a percent of the window at `now`.

    The line is `pace × elapsed × 100`, `elapsed` being how far `now` is from the
    start (`resets_at` less the window's length) toward the reset, and never below 0.
    """
    length = minutes * 60.0
    start = resets_at - length
    elapsed = 0.0 if length <= 0 else max(0.0, (now - start) / length)
    return pace * elapsed * 100.0


def _pace_room_at(pace: float, *, used: float, resets_at: float, minutes: int) -> float:
    """When a pace line reaches `used`, or the reset, whichever is first."""
    length = minutes * 60.0
    start = resets_at - length
    reached = start + used / (pace * 100.0) * length
    return min(reached, resets_at)


def _finite_number(value: Any) -> bool:
    return (_number(value) is not None)


def _decide(marks: list[WindowRoom], *,
            when_unknown: str) -> tuple[bool, str, WindowRoom]:
    """`(has_room, reason, deciding mark)` once the rule has marks and a reader."""
    over = [item for item in marks if item.over]
    if over:
        chosen = max(enumerate(over),
                     key=lambda pair: (pair[1].room_at or 0.0, -pair[0]))[1]
        return False, ("pace" if chosen.pace is not None else "at-mark"), chosen
    for item in marks:
        if item.state in (_STALE, _UNREAD, UNAVAILABLE):
            return when_unknown == "go", item.state, item
    chosen = min(enumerate(marks), key=lambda pair: (_headroom(pair[1]), pair[0]))[1]
    return True, "under", chosen


def _headroom(item: WindowRoom) -> float:
    """Percentage points between the used percent and the mark's percent or its line.

    A window that has reset counts as 0% used. A pace mark on one has no line yet, so
    it does not decide while any other mark can.
    """
    if item.state == RESET:
        used = 0.0
    elif _finite_number(item.used_percent):
        used = float(item.used_percent)
    else:
        return math.inf
    if item.percent is not None:
        return item.percent - used
    if item.line_percent is not None:
        return item.line_percent - used
    return math.inf


def _why(harness: str, deciding: WindowRoom, *, reason: str, has_room: bool,
         days: float, now: float, turns_down: bool) -> str:
    """The answer in one line. A time in it is in the shown zone and clock; the fields
    keep UTC."""
    window = deciding.window
    if reason == "at-mark":
        return (f"{harness} {window} is at {_num(deciding.used_percent)}%, "
                f"at or past {_num(deciding.percent)}%. "
                f"Room at {format_reset(deciding.room_at, now)}.")
    if reason == "pace":
        return (f"{harness} {window} is at {_num(deciding.used_percent)}%, above its "
                f"pace line of {_num(deciding.line_percent)}% (pace {_num(deciding.pace)}). "
                f"Room at {format_reset(deciding.room_at, now)}.")
    if reason == _STALE:
        tail = ("The rule says go, so it has room." if has_room
                else "There is no room until a newer reading.")
        return (f"{harness} {window} was last reported {_age_words(deciding.age_s)} ago, "
                f"past limits.max_age_s, and was under its mark. {tail}")
    if reason == _UNREAD:
        fact = _no_reading(harness, days)
        if has_room:
            return f"{harness} {window}: {fact}. The rule says go, so it has room."
        return f"{harness} {window}: {fact}, so there is no room until it reports."
    if reason == UNAVAILABLE:
        if turns_down:
            fact = f"{harness} {window} cannot be read: {NO_TURNS}."
        else:
            fact = f"{harness} {window} has no percent."
        if has_room:
            return f"{fact} The rule says go, so it has room."
        return f"{fact} There is no room until it can be read."
    if deciding.state == RESET:
        if deciding.percent is not None:
            return (f"{harness} has room. {window} has reset, so it counts as 0%, "
                    f"{_points(deciding.percent)} under its mark of "
                    f"{_num(deciding.percent)}%.")
        return (f"{harness} has room. {window} has reset, so it counts as 0% and is "
                f"under its pace of {_num(deciding.pace)}.")
    if deciding.percent is not None:
        points = deciding.percent - float(deciding.used_percent)
        return (f"{harness} has room. {window} is at {_num(deciding.used_percent)}%, "
                f"{_points(points)} under its mark of {_num(deciding.percent)}%.")
    points = float(deciding.line_percent) - float(deciding.used_percent)
    return (f"{harness} has room. {window} is at {_num(deciding.used_percent)}%, "
            f"{_points(points)} under its pace line of {_num(deciding.line_percent)}%.")


def _age_words(age: Any) -> str:
    if not _finite_number(age):
        return "an unknown time"
    return _ago(float(age))


def _num(value: Any) -> str:
    return f"{round(float(value), 4):g}"


def _points(value: float) -> str:
    text = _num(value)
    return f"{text} point" if text == "1" else f"{text} points"


def _room_answer(harness: str, *, has_room: bool, reason: str,
                 deciding: WindowRoom | None, wrap: bool, built: list[WindowRoom],
                 now: float, why: str, usage_account_id: str | None = None,
                 floor_windows: tuple[Any, ...] = (), floor_window: Any = None) -> Room:
    if deciding is None:
        window, used, resets, age, room_at = None, UNKNOWN, UNKNOWN, UNKNOWN, None
        if floor_window is not None:
            window = floor_window.window
    else:
        window = deciding.window
        used, resets, age = deciding.used_percent, deciding.resets_at, deciding.age_s
        room_at = deciding.room_at if reason in ("at-mark", "pace") else None
    return Room(harness=harness, has_room=has_room, reason=reason, window=window,
                used_percent=used, resets_at=resets, age_s=age, room_at=room_at,
                wrap=wrap, windows=tuple(built), now=now, why=why,
                usage_account_id=usage_account_id, floor_windows=floor_windows,
                floor_window=floor_window)


__all__ = ["limits", "window", "readings", "current", "Limits", "Window", "Readings", "Pace",
           "Current", "Row", "Fall", "FALL_POINTS", "fall_words", "Pull", "pick", "row_state",
           "project", "period", "opened", "label", "dollars", "harness_rows", "window_row",
           "FRESH", "RESET", "UNAVAILABLE", "NOT_REPORTED", "Rule", "LimitMark",
           "RuleError", "rule",
           "check_rule", "room", "Room", "WindowRoom"]
