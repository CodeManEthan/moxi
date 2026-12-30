"""The limits readings store, `STATE/usage/readings.db`, and how it is written.

Every limits reading usage sees is kept here for `limits.history_days` (8 by default: a
7-day window plus a day), so `limits()` answers with no live session and a window's
history can project when it fills. The store is apart from the token index, so a
listener's write never waits on a pass.

A reading is one window of one harness's report, one row:

* `harness`: `claude`, `codex`, `muse`, `grok` or `antigravity`.
* `limit_id`: Codex's limit id (`codex` when the reading names none); for Claude `plan`,
  or the scope of a per-model weekly cap; for Muse `allowance`; for Grok `credits`; for
  Antigravity `gemini` or `3p`.
* `window_minutes`: the window's duration. NULL for a Claude limit of a kind whose
  duration is not known, or a Muse shorter window whose length Muse did not give; a Codex
  window with no duration is not stored.
* `slot`: the harness's own name for the slot (`primary`, `five_hour`, ...), kept for
  display only.
* `used_percent` (0-100), `resets_at` and `observed_at` (epoch seconds, when the figures
  were first read).
* `seen_at` (epoch seconds): when those figures were last reported. NULL means the same
  as `observed_at`.
* `source`: `rollout`, `app-server`, `session-usage`, `muse-usage`, `grok-log` or
  `agy-usage`.
* `session_id`, `plan_type`, and `extra` (JSON text of whatever else the reading said).
* `source_root` and `usage_account_id`: the normalized root actually read and the exact
  configured-root match, or NULL for legacy or unresolved evidence, and for a reading
  observed inside one of its account's sign-in spans (`signin_spans`: while the
  account's folder was signed in to another account, as `signin` keeps them). Such a
  reading keeps its root and belongs to no account. `plan_epoch_id` identifies the
  effective account plan at that observation.

The rule: an attributed window is
`(usage_account_id, harness, limit_id, window_minutes)`, whatever slot the harness put
it in. Codex moves its weekly window between slots, so a slot name never identifies one.
When one reading names two slots with the same duration, they are one window and the
higher percent is kept.

The write path:

* `add_codex(records, *, now, env=None)` stores sessions' Codex `Limits` records, from a
  rollout or from the app-server (each record's `source` says which); the pass and
  `limits()` call it.
* `add_claude(rate_limits, *, observed_at, session_id, now, env=None)` stores one
  `$.session.usage()` result's `rateLimits`, unless it is identical to the session's
  previous one. A repeat stores nothing and moves `seen_at` on that session's newest
  rows to the later of its old value and the repeat's time.
* `prune(*, now, env=None)` deletes readings older than the history cap.

A reading older than the history cap is never stored, and a reading stored once is never
stored again: each write returns the number of new rows. A Claude result that repeats
its session's previous figures still returns 0, and moves `seen_at` forward.

Every write takes the account off each reading whose own `observed_at` is inside a
sign-in span of it (`without_span_accounts`), in its transaction and before anything
there uses the account, so such a reading stamps no plan epoch, and a Claude result is
compared with the session's previous one without an account. When a sign-in read opens
a span, `unattribute_span` takes the account off the readings already stored inside it.

Unscheduled resets. The insert both writes share checks each new attributed reading
against the newest earlier reading of its account window, in the same transaction. When
the earlier one is at `RESET_FROM_PERCENT` used or more, the new one at `RESET_TO_PERCENT`
or less, and the new one was observed before the earlier one's reset time, the window was
reset ahead of schedule, and a row goes into `unscheduled_resets`: the account window,
both readings' times and percents, and the reset time passed over. A window has one
row for each reset time passed over: a reading that would record a reset time within
`RESET_SAME_SECONDS` of one its window already has records nothing, so the same answer
stored from two sources, or a stale reading of the old percent and reset time that comes
in after the reset, gives no second row and no second notice. A reading with no
percent, or an earlier one with no reset time, decides nothing, and so does an
unattributed reading. Readings already stored are never checked again. The rows are
pruned with the readings, and `unattribute_span` removes those observed inside the span
it opens. `unscheduled_resets` and `stored_unscheduled_resets` read them. A fall that
stops above `RESET_TO_PERCENT` is no reset and gets no row here: `limits` tells a large
one of a Claude window from the readings themselves.

Claude Code's direct limits answers live in `claude_answers`. They update the
displayed limits and room, and do not enter the session readings or their write path.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple

# The window names and rules live in `windows`, which the status line segment loads alone;
# they are imported back here so callers find them where they always have.
from .windows import (CLAUDE, CLAUDE_KINDS, CODEX, CODEX_LIMIT, FIVE_HOUR, GROK,
                      GROK_LIMIT, PLAN_LIMIT, SEVEN_DAY, _finite, _SCOPED_WEEK,
                      claude_window, percent)

if TYPE_CHECKING:
    import sqlite3

    from moxi_sessions.api import Limits

#: The store's file name, under usage's state directory.
FILE = "readings.db"

ROLLOUT = "rollout"
APP_SERVER = "app-server"
CLAUDE_USAGE = "claude-usage"
SESSION_USAGE = "session-usage"
GROK_LOG = "grok-log"

#: What `percentUsed` in a `$.session.usage()` result is multiplied by to make 0-100.
#: turns' one live check found it already on 0-100, so it is read as given.
PERCENT_SCALE = 1.0

_CLAUDE_NAMED = frozenset({"kind", "percentUsed", "resetsAt"})

DAY = 86_400.0

#: Where the time of the last prune is kept, in the `meta` table.
LAST_PRUNE = "last_prune"
#: Where the time of the last Codex pull that brought no reading is kept.
LAST_FAILED_PULL = "last_failed_pull"

STEPS: Sequence[str] = (
    """
    CREATE TABLE readings (
      id INTEGER PRIMARY KEY,
      harness TEXT NOT NULL,
      limit_id TEXT NOT NULL,
      window_minutes INTEGER,
      slot TEXT,
      used_percent REAL,
      resets_at REAL,
      observed_at REAL NOT NULL,
      source TEXT NOT NULL,
      session_id TEXT,
      plan_type TEXT,
      extra TEXT);
    CREATE INDEX readings_window
      ON readings(harness, limit_id, window_minutes, observed_at);
    CREATE UNIQUE INDEX readings_once
      ON readings(harness, limit_id, coalesce(window_minutes, -1), observed_at, source,
                  coalesce(session_id, ''));
    CREATE TABLE meta (key TEXT PRIMARY KEY, value REAL);
    """,
    "ALTER TABLE readings ADD COLUMN seen_at REAL",
    """
    ALTER TABLE readings ADD COLUMN source_root TEXT;
    ALTER TABLE readings ADD COLUMN usage_account_id TEXT;
    ALTER TABLE readings ADD COLUMN plan_epoch_id INTEGER;
    DROP INDEX readings_window;
    DROP INDEX readings_once;
    CREATE INDEX readings_window
      ON readings(usage_account_id, harness, limit_id, window_minutes, observed_at);
    CREATE UNIQUE INDEX readings_once
      ON readings(coalesce(usage_account_id, ''), harness, limit_id,
                  coalesce(window_minutes, -1), observed_at, source,
                  coalesce(session_id, ''));
    CREATE TABLE account_plan_epochs (
      id INTEGER PRIMARY KEY,
      usage_account_id TEXT NOT NULL,
      harness TEXT NOT NULL,
      fingerprint TEXT NOT NULL,
      tier TEXT,
      provider_plan_id TEXT,
      windows TEXT NOT NULL,
      source TEXT NOT NULL,
      observed_at REAL,
      started_at REAL NOT NULL,
      ended_at REAL,
      close_reason TEXT,
      configured TEXT,
      detected TEXT,
      mismatch INTEGER NOT NULL DEFAULT 0);
    CREATE INDEX account_plan_epochs_account
      ON account_plan_epochs(usage_account_id, started_at, ended_at);
    CREATE UNIQUE INDEX account_plan_epochs_active
      ON account_plan_epochs(usage_account_id) WHERE ended_at IS NULL;
    """,
    """
    CREATE TABLE usage_jobs (
      run_id TEXT PRIMARY KEY,
      kind TEXT NOT NULL,
      rotation_entry TEXT,
      usage_account_id TEXT NOT NULL,
      harness TEXT NOT NULL,
      plan_epoch_id INTEGER,
      work TEXT,
      model TEXT,
      source_root_key TEXT NOT NULL,
      started_at REAL NOT NULL,
      ended_at REAL,
      outcome TEXT,
      session_id TEXT,
      session_state TEXT NOT NULL,
      telemetry_state TEXT NOT NULL,
      error TEXT,
      indexed_at REAL);
    CREATE INDEX usage_jobs_account_time
      ON usage_jobs(usage_account_id, started_at, ended_at);
    CREATE INDEX usage_jobs_session
      ON usage_jobs(harness, session_id);

    CREATE TABLE usage_job_tokens (
      run_id TEXT NOT NULL REFERENCES usage_jobs(run_id) ON DELETE CASCADE,
      source_request_key TEXT NOT NULL,
      source_generation TEXT NOT NULL,
      requested_at REAL,
      model TEXT,
      service_tier TEXT,
      speed TEXT,
      inclusive_input INTEGER,
      fresh_input INTEGER,
      cache_read INTEGER,
      cache_write INTEGER,
      cache_write_5m INTEGER,
      cache_write_1h INTEGER,
      output INTEGER,
      reasoning INTEGER,
      list_input_dollars REAL,
      list_cache_read_dollars REAL,
      list_cache_write_dollars REAL,
      list_output_dollars REAL,
      source_cost REAL,
      completeness TEXT NOT NULL,
      provenance TEXT NOT NULL,
      PRIMARY KEY (run_id, source_request_key, source_generation)) WITHOUT ROWID;
    CREATE INDEX usage_job_tokens_time ON usage_job_tokens(requested_at);

    CREATE TABLE usage_job_windows (
      run_id TEXT NOT NULL REFERENCES usage_jobs(run_id) ON DELETE CASCADE,
      usage_account_id TEXT NOT NULL,
      harness TEXT NOT NULL,
      limit_id TEXT NOT NULL,
      window_minutes INTEGER NOT NULL,
      before_reading_id INTEGER,
      before_plan_epoch_id INTEGER,
      before_percent REAL,
      before_resets_at REAL,
      before_observed_at REAL,
      before_source TEXT,
      before_precision REAL,
      after_reading_id INTEGER,
      after_plan_epoch_id INTEGER,
      after_percent REAL,
      after_resets_at REAL,
      after_observed_at REAL,
      after_source TEXT,
      after_precision REAL,
      delta_low REAL,
      delta_high REAL,
      rejection_reason TEXT,
      PRIMARY KEY (run_id, limit_id, window_minutes)) WITHOUT ROWID;
    CREATE INDEX usage_job_windows_account
      ON usage_job_windows(usage_account_id, harness, limit_id, window_minutes);
    """,
    # a source session's mark of the claimed requests its tokens were copied from
    "ALTER TABLE usage_jobs ADD COLUMN source_mark TEXT",
    """
    CREATE TABLE command_reads (
      usage_account_id TEXT NOT NULL,
      harness TEXT NOT NULL,
      claimed_at REAL,
      tried_at REAL,
      outcome TEXT,
      exit_code INTEGER,
      version TEXT,
      version_ok INTEGER,
      PRIMARY KEY (usage_account_id, harness));
    """,
    """
    CREATE TABLE signin_reads (
      usage_account_id TEXT NOT NULL,
      harness TEXT NOT NULL,
      observed_at REAL NOT NULL,
      state TEXT NOT NULL,
      tier TEXT,
      provider_plan_id TEXT,
      reason TEXT,
      exit_code INTEGER,
      PRIMARY KEY (usage_account_id, harness, observed_at));
    CREATE TABLE account_signins (
      usage_account_id TEXT PRIMARY KEY,
      harness TEXT NOT NULL,
      state TEXT NOT NULL,
      observed_at REAL NOT NULL,
      tier TEXT,
      provider_plan_id TEXT,
      reason TEXT,
      exit_code INTEGER,
      confirmed_tier TEXT,
      confirmed_provider_plan_id TEXT,
      pending_tier TEXT,
      pending_provider_plan_id TEXT,
      pending_at REAL,
      last_tier_change REAL);
    """,
    # who an account's folder is signed in to, kept as a digest, and the spans in which
    # it was signed in to another account
    """
    ALTER TABLE account_signins ADD COLUMN who_digest TEXT;
    ALTER TABLE account_signins ADD COLUMN matched_at REAL;
    CREATE TABLE signin_spans (
      id INTEGER PRIMARY KEY,
      usage_account_id TEXT NOT NULL,
      harness TEXT NOT NULL,
      started_at REAL NOT NULL,
      ended_at REAL);
    CREATE INDEX signin_spans_account ON signin_spans(usage_account_id, started_at);
    CREATE UNIQUE INDEX signin_spans_open
      ON signin_spans(usage_account_id) WHERE ended_at IS NULL;
    """,
    # the unscheduled resets: an account window's share that fell to near zero before
    # its scheduled reset
    """
    CREATE TABLE unscheduled_resets (
      usage_account_id TEXT NOT NULL,
      harness TEXT NOT NULL,
      limit_id TEXT NOT NULL,
      window_minutes INTEGER,
      before_observed_at REAL NOT NULL,
      before_percent REAL NOT NULL,
      observed_at REAL NOT NULL,
      used_percent REAL NOT NULL,
      scheduled_reset_at REAL NOT NULL);
    CREATE UNIQUE INDEX unscheduled_resets_once
      ON unscheduled_resets(usage_account_id, harness, limit_id,
                            coalesce(window_minutes, -1), observed_at);
    CREATE INDEX unscheduled_resets_time ON unscheduled_resets(observed_at);
    """,
    """
    CREATE TABLE claude_answers (
      usage_account_id TEXT NOT NULL,
      window_minutes INTEGER NOT NULL,
      slot TEXT NOT NULL,
      used_percent REAL,
      resets_at REAL,
      fetched_at REAL NOT NULL,
      PRIMARY KEY (usage_account_id, window_minutes));
    """,
    # a run's label, the group it was made for and its part in it, and each time a
    # group was opened
    """
    ALTER TABLE usage_jobs ADD COLUMN label_group TEXT;
    ALTER TABLE usage_jobs ADD COLUMN label_part TEXT;
    CREATE INDEX usage_jobs_label ON usage_jobs(label_group, started_at)
      WHERE label_group IS NOT NULL;
    CREATE TABLE usage_group_openings (
      label_group TEXT NOT NULL,
      opened_at REAL NOT NULL,
      closed_at REAL,
      outcome TEXT,
      missing_runs INTEGER NOT NULL DEFAULT 0,
      PRIMARY KEY (label_group, opened_at)) WITHOUT ROWID;
    CREATE UNIQUE INDEX usage_group_openings_open
      ON usage_group_openings(label_group) WHERE closed_at IS NULL;
    """,
    # an opening's repo, the usual ranges saved as its guess and what it was saved to
    # have used; an opening from before keeps them NULL
    """
    ALTER TABLE usage_group_openings ADD COLUMN repo TEXT;
    ALTER TABLE usage_group_openings ADD COLUMN guessed_at REAL;
    ALTER TABLE usage_group_openings ADD COLUMN guess_parts TEXT;
    ALTER TABLE usage_group_openings ADD COLUMN guess_low REAL;
    ALTER TABLE usage_group_openings ADD COLUMN guess_high REAL;
    ALTER TABLE usage_group_openings ADD COLUMN guess_builds INTEGER;
    ALTER TABLE usage_group_openings ADD COLUMN guess_part_low REAL;
    ALTER TABLE usage_group_openings ADD COLUMN guess_part_high REAL;
    ALTER TABLE usage_group_openings ADD COLUMN guess_part_builds INTEGER;
    ALTER TABLE usage_group_openings ADD COLUMN guess_landed INTEGER;
    ALTER TABLE usage_group_openings ADD COLUMN result_at REAL;
    ALTER TABLE usage_group_openings ADD COLUMN result_total REAL;
    ALTER TABLE usage_group_openings ADD COLUMN result_parts TEXT;
    ALTER TABLE usage_group_openings ADD COLUMN result_counted INTEGER;
    ALTER TABLE usage_group_openings ADD COLUMN result_uncounted INTEGER;
    ALTER TABLE usage_group_openings ADD COLUMN result_cloud_checks INTEGER;
    ALTER TABLE usage_group_openings ADD COLUMN result_complete INTEGER;
    ALTER TABLE usage_group_openings ADD COLUMN result_accounts TEXT;
    CREATE INDEX usage_group_openings_repo ON usage_group_openings(repo, closed_at)
      WHERE repo IS NOT NULL;
    """,
)

#: The step that added the sign-in spans: a store at it or later has `signin_spans`.
SPANS_STEP = 8
#: An unscheduled reset's earlier reading is at this percent used or more ...
RESET_FROM_PERCENT = 5.0
#: ... and its later reading at this percent or less.
RESET_TO_PERCENT = 1.0
#: Two unscheduled resets of an account window whose passed-over reset times are this
#: many seconds apart or less are one reset, recorded once.
RESET_SAME_SECONDS = 60.0

_COLUMNS = ("harness", "limit_id", "window_minutes", "slot", "used_percent", "resets_at",
            "observed_at", "source", "session_id", "plan_type", "extra", "seen_at",
            "source_root", "usage_account_id", "plan_epoch_id")
_INSERT = (f"INSERT OR IGNORE INTO readings ({', '.join(_COLUMNS)}) "
           f"VALUES ({', '.join('?' * len(_COLUMNS))})")


class UnscheduledReset(NamedTuple):
    """One recorded unscheduled reset of an account window (the module doc gives the
    rule): the earlier reading's time and percent, the later reading's, and the reset
    time the earlier reading named, which the later one came before."""

    usage_account_id: str
    harness: str
    limit_id: str
    window_minutes: int | None
    before_observed_at: float
    before_percent: float
    observed_at: float
    used_percent: float
    scheduled_reset_at: float

    @property
    def account_window(self) -> tuple[str, str, str, int | None]:
        """The account window that reset."""
        return (self.usage_account_id, self.harness, self.limit_id, self.window_minutes)


class Reading(NamedTuple):
    """One stored reading: one window of one report (the module doc names each field)."""

    harness: str
    limit_id: str
    window_minutes: int | None
    slot: str | None
    used_percent: float | None
    resets_at: float | None
    observed_at: float
    source: str
    session_id: str | None = None
    plan_type: str | None = None
    extra: str | None = None
    seen_at: float | None = None
    source_root: str | None = None
    usage_account_id: str | None = None
    plan_epoch_id: int | None = None

    @property
    def window(self) -> tuple[str, str, int | None]:
        """The window this reading is of: `(harness, limit_id, window_minutes)`."""
        return (self.harness, self.limit_id, self.window_minutes)

    @property
    def account_window(self) -> tuple[str | None, str, str, int | None]:
        """The account-aware identity of this window."""
        return (self.usage_account_id, self.harness, self.limit_id, self.window_minutes)


# --- the store ------------------------------------------------------------------------

def path(env: Mapping[str, str] | None = None) -> Path:
    """Where the store lives: usage's state directory, `readings.db`."""
    from moxi.paths import Layout

    return Layout("usage").state_dir(env) / FILE


def open_store(env: Mapping[str, str] | None = None) -> sqlite3.Connection:
    """Open the store, creating it and bringing its schema up to date. The caller closes
    the connection. Raises `moxi.store.StoreTooNew` for a store a newer usage wrote."""
    from moxi.store import connect, migrate

    conn = connect(path(env))
    try:
        migrate(conn, STEPS)
    except BaseException:
        conn.close()
        raise
    return conn


def history_days(env: Mapping[str, str] | None = None) -> int:
    """`limits.history_days` from usage's config. Raises `moxi.config.ConfigError`."""
    from .settings import current

    return int(current(env)["limits.history_days"])


def cutoff(now: float, days: float) -> float:
    """The oldest `observed_at` the history cap keeps at `now`."""
    return now - days * DAY


# --- the write path -------------------------------------------------------------------

def add_codex(records: Iterable[Limits], *, now: float,
              env: Mapping[str, str] | None = None, source_root: str | None = None,
              usage_account_id: str | None = None) -> int:
    """Store sessions' Codex limits records, one row per window with a known
    `window_minutes`, and return how many rows are new.

    Each record's `source` (`rollout` or `app-server`) is kept. Two slots of one duration
    in one record are one window, kept at the higher percent. A reading older than the
    history cap at `now` is skipped, and one already stored is ignored. A record that is
    not a `limits` record is skipped.
    """
    found = [reading for record in records for reading in codex_readings(record)]
    root, account_id = _ownership(CODEX, source_root, usage_account_id, env)
    found = [reading._replace(source_root=root, usage_account_id=account_id)
             for reading in found]
    if not found:
        return 0
    days = history_days(env)
    conn = open_store(env)
    try:
        return store(conn, found, now=now, days=days, env=env)
    finally:
        conn.close()


def add_claude(rate_limits: Any, *, observed_at: float, session_id: str | None,
               now: float, env: Mapping[str, str] | None = None,
               source_root: str | None = None,
               usage_account_id: str | None = None) -> int:
    """Store one `$.session.usage()` result's `rateLimits` list, as read at `observed_at`
    by session `session_id`, and return how many rows are new.

    A result identical to the session's previous stored one is not stored again, so a
    session that reports the same numbers each turn adds no row. `seen_at` on that
    session's newest rows becomes the later of its old value and this result's
    `observed_at`.
    """
    found = claude_readings(rate_limits, observed_at=observed_at, session_id=session_id)
    root, account_id = _ownership(CLAUDE, source_root, usage_account_id, env)
    found = [reading._replace(source_root=root, usage_account_id=account_id)
             for reading in found]
    if not found:
        return 0
    days = history_days(env)
    if observed_at < cutoff(now, days):
        return 0
    from moxi.store import transaction

    conn = open_store(env)
    try:
        with transaction(conn):
            found = without_span_accounts(conn, found)
            if _same_as_before(conn, found, session_id):
                _note_seen(conn, session_id, observed_at, found[0].usage_account_id)
                return 0
            found = _stamp_plan_epochs(conn, found, env=env)
            return _insert(conn, found)
    finally:
        conn.close()


def prune(*, now: float, env: Mapping[str, str] | None = None) -> int:
    """Delete the readings older than `limits.history_days` at `now`, note the time, and
    return how many were deleted."""
    days = history_days(env)
    conn = open_store(env)
    try:
        return prune_store(conn, now=now, days=days)
    finally:
        conn.close()


def unscheduled_resets(conn: sqlite3.Connection, *, since: float,
                       usage_account_ids: Iterable[str] | None = None,
                       ) -> list[UnscheduledReset]:
    """The unscheduled resets in ``conn`` observed at ``since`` or later, of the named
    accounts (every account for None), the oldest first."""
    query = (f"SELECT {', '.join(UnscheduledReset._fields)} FROM unscheduled_resets "
             "WHERE observed_at >= ?")
    args: list[Any] = [since]
    if usage_account_ids is not None:
        ids = sorted(set(usage_account_ids))
        if not ids:
            return []
        query += f" AND usage_account_id IN ({', '.join('?' * len(ids))})"
        args += ids
    return [UnscheduledReset(*row) for row in conn.execute(
        query + " ORDER BY observed_at, usage_account_id, harness, limit_id", args)]


def stored_unscheduled_resets(*, since: float, env: Mapping[str, str] | None = None,
                              ) -> list[UnscheduledReset]:
    """`unscheduled_resets` of every account in the store as it is, without creating or
    migrating it: nothing for no store or one from before the table. Raises
    `moxi.store.StoreTooNew` for a store a newer usage wrote, and `moxi.store.StoreError`
    or `sqlite3.Error` for one that can't be read."""
    from moxi.store import StoreTooNew, connect

    target = path(env)
    if not target.exists():
        return []
    conn = connect(target, create=False)
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version > len(STEPS):
            raise StoreTooNew(target, version, len(STEPS))
        if version < len(STEPS):
            return []
        return unscheduled_resets(conn, since=since)
    finally:
        conn.close()


def store(conn: sqlite3.Connection, found: Iterable[Reading], *, now: float,
          days: float, env: Mapping[str, str] | None = None) -> int:
    """Store `found` through an open store, in one transaction, under the history cap.
    Returns the count of new rows."""
    from moxi.store import transaction

    oldest = cutoff(now, days)
    kept = [reading for reading in found if reading.observed_at >= oldest]
    if not kept:
        return 0
    with transaction(conn):
        kept = without_span_accounts(conn, kept)
        kept = _stamp_plan_epochs(conn, kept, env=env)
        kept = [_fill_reset(conn, reading) for reading in kept]
        return _insert(conn, kept)


def keep_claude_answer(conn: sqlite3.Connection, usage_account_id: str,
                       found: Iterable[Reading]) -> int | None:
    """Replace the two windows together. None means the sign-in spans rule forbids
    the write. Concurrent attempts cannot replace a newer answer with an older one."""
    from moxi.store import transaction

    with transaction(conn):
        spans = spans_of(conn, [usage_account_id]).get(usage_account_id, ())
        held = tuple(found)
        if any(end is None for _, end in spans) or any(
                inside_span(spans, reading.observed_at) for reading in held):
            return None
        return conn.executemany(
            "INSERT INTO claude_answers (usage_account_id, window_minutes, slot, "
            "used_percent, resets_at, fetched_at) VALUES (?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(usage_account_id, window_minutes) DO UPDATE SET "
            "slot = excluded.slot, used_percent = excluded.used_percent, "
            "resets_at = excluded.resets_at, fetched_at = excluded.fetched_at "
            "WHERE excluded.fetched_at >= claude_answers.fetched_at",
            ((usage_account_id, reading.window_minutes, reading.slot,
              reading.used_percent, reading.resets_at, reading.observed_at)
             for reading in held)).rowcount


def claude_answers(conn: sqlite3.Connection, usage_account_id: str, *,
                   oldest: float, source_root: str) -> list[Reading]:
    """The direct answers in display form, under the history cap and outside all
    known sign-in spans. An explicit absence has 0% used and no reset."""
    spans = spans_of(conn, [usage_account_id]).get(usage_account_id, ())
    return [
        Reading(CLAUDE, PLAN_LIMIT, minutes, slot, used, resets_at, fetched_at,
                CLAUDE_USAGE, source_root=source_root, usage_account_id=usage_account_id)
        for minutes, slot, used, resets_at, fetched_at in conn.execute(
            "SELECT window_minutes, slot, coalesce(used_percent, 0), resets_at, fetched_at "
            "FROM claude_answers WHERE usage_account_id = ? "
            "AND (fetched_at >= ? OR used_percent IS NULL)", (usage_account_id, oldest))
        if not inside_span(spans, fetched_at)
    ]


def spans_of(conn: sqlite3.Connection, usage_account_ids: Iterable[str],
             ) -> dict[str, list[tuple[float, float | None]]]:
    """Each named account's sign-in spans in ``conn``, as ``(started_at, ended_at)``
    pairs in start order; an open span ends in None. An account with none is left out."""
    out: dict[str, list[tuple[float, float | None]]] = {}
    for account_id in sorted(set(usage_account_ids)):
        found = conn.execute(
            "SELECT started_at, ended_at FROM signin_spans WHERE usage_account_id = ? "
            "ORDER BY started_at", (account_id,)).fetchall()
        if found:
            out[account_id] = [(float(start), None if end is None else float(end))
                               for start, end in found]
    return out


def inside_span(spans: Iterable[tuple[float, float | None]], at: float) -> bool:
    """Whether ``at`` is inside one of ``spans``: after its start and before its end,
    both left out; an open span has no end."""
    return any(start < at and (end is None or at < end) for start, end in spans)


def stored_spans(env: Mapping[str, str] | None = None,
                 ) -> dict[str, list[tuple[float, float | None]]]:
    """Every account's sign-in spans in the store as it is, without creating or migrating
    it: nothing for no store or one from before the spans. Raises
    `moxi.store.StoreTooNew` for a store a newer usage wrote, and `moxi.store.StoreError`
    or `sqlite3.Error` for one that can't be read."""
    from moxi.store import StoreTooNew, connect

    target = path(env)
    if not target.exists():
        return {}
    conn = connect(target, create=False)
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version > len(STEPS):
            raise StoreTooNew(target, version, len(STEPS))
        if version < SPANS_STEP:
            return {}
        ids = [row[0] for row in conn.execute(
            "SELECT DISTINCT usage_account_id FROM signin_spans")]
        return spans_of(conn, ids)
    finally:
        conn.close()


def without_span_accounts(conn: sqlite3.Connection, found: Iterable[Reading],
                          ) -> list[Reading]:
    """``found``, each reading whose own ``observed_at`` is inside a sign-in span of its
    account taken off that account (and its plan epoch): it belongs to no account.
    Writes nothing."""
    found = list(found)
    spans = spans_of(conn, {reading.usage_account_id for reading in found
                            if reading.usage_account_id is not None})
    if not spans:
        return found
    return [reading._replace(usage_account_id=None, plan_epoch_id=None)
            if inside_span(spans.get(reading.usage_account_id, ()), reading.observed_at)
            else reading for reading in found]


def unattribute_span(conn: sqlite3.Connection, usage_account_id: str, *,
                     started_at: float) -> None:
    """Take ``usage_account_id`` off the stored readings inside the span that opens at
    ``started_at``, inside the caller's transaction.

    Each such reading loses its account and its plan epoch and keeps its root. Where the
    same reading is stored without an account already, one row stays. A reading from
    before the span whose ``seen_at`` was moved into it keeps its account, and its
    ``seen_at`` goes back to NULL (its ``observed_at``). The account's unscheduled resets
    observed inside the span are removed.
    """
    conn.execute(
        "DELETE FROM unscheduled_resets WHERE usage_account_id = ? AND observed_at > ?",
        (usage_account_id, started_at))
    conn.execute(
        "UPDATE OR REPLACE readings SET usage_account_id = NULL, plan_epoch_id = NULL "
        "WHERE usage_account_id = ? AND observed_at > ?", (usage_account_id, started_at))
    conn.execute(
        "UPDATE readings SET seen_at = NULL WHERE usage_account_id = ? "
        "AND observed_at <= ? AND seen_at > ?",
        (usage_account_id, started_at, started_at))


def _stamp_plan_epochs(conn: sqlite3.Connection, found: list[Reading], *,
                       env: Mapping[str, str] | None) -> list[Reading]:
    from . import accounts

    epochs: dict[str, int | None] = {}
    by_account: dict[str, list[Reading]] = {}
    for reading in found:
        if reading.usage_account_id is not None:
            by_account.setdefault(reading.usage_account_id, []).append(reading)
    for account_id, rows in by_account.items():
        try:
            account = accounts.by_id(account_id, env=env)
        except ValueError:
            continue
        observed_at = max(row.observed_at for row in rows)
        detected = accounts.detected_plan(rows, observed_at=observed_at)
        epoch_id, _ = sync_plan_epoch(conn, account, detected, observed_at=observed_at)
        epochs[account_id] = epoch_id
    return [reading._replace(plan_epoch_id=epochs.get(reading.usage_account_id))
            if reading.usage_account_id in epochs else reading for reading in found]


def prune_store(conn: sqlite3.Connection, *, now: float, days: float) -> int:
    """`prune` through an open store."""
    from moxi.store import transaction

    with transaction(conn):
        oldest = cutoff(now, days)
        deleted = conn.execute("DELETE FROM readings WHERE observed_at < ?", (oldest,)).rowcount
        conn.execute("DELETE FROM claude_answers WHERE used_percent IS NOT NULL "
                     "AND fetched_at < ?", (oldest,))
        conn.execute("DELETE FROM unscheduled_resets WHERE observed_at < ?",
                     (oldest,))
        conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                     (LAST_PRUNE, now))
    return deleted


def note_pull(conn: sqlite3.Connection, *, now: float, failed: bool) -> None:
    """Keep the time of a Codex pull that brought no reading, or clear it after one
    that did."""
    from moxi.store import transaction

    with transaction(conn):
        if failed:
            conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                         (LAST_FAILED_PULL, now))
        else:
            conn.execute("DELETE FROM meta WHERE key = ?", (LAST_FAILED_PULL,))


def last_failed_pull(conn: sqlite3.Connection) -> float | None:
    """When the last Codex pull that brought no reading was tried, or None."""
    row = conn.execute("SELECT value FROM meta WHERE key = ?",
                       (LAST_FAILED_PULL,)).fetchone()
    return None if row is None else row[0]


def claim_command_read(conn: sqlite3.Connection, *, usage_account_id: str,
                       harness: str, now: float, after_s: float) -> bool:
    """Claim one command read in one transaction: set `claimed_at` only when
    the last claim is at least `after_s` old. True when this caller claimed."""
    from moxi.store import transaction

    with transaction(conn):
        row = conn.execute(
            "SELECT claimed_at FROM command_reads WHERE usage_account_id = ? "
            "AND harness = ?", (usage_account_id, harness)).fetchone()
        if row is not None and row[0] is not None and now - row[0] < after_s:
            return False
        if row is None:
            conn.execute(
                "INSERT INTO command_reads (usage_account_id, harness, claimed_at) "
                "VALUES (?, ?, ?)", (usage_account_id, harness, now))
        else:
            conn.execute(
                "UPDATE command_reads SET claimed_at = ? WHERE usage_account_id = ? "
                "AND harness = ?", (now, usage_account_id, harness))
    return True


def command_read(conn: sqlite3.Connection, *, usage_account_id: str,
                 harness: str) -> dict[str, Any] | None:
    """The last claimed command read of one account and harness, or None."""
    row = conn.execute(
        "SELECT claimed_at, tried_at, outcome, exit_code, version, version_ok "
        "FROM command_reads WHERE usage_account_id = ? AND harness = ?",
        (usage_account_id, harness)).fetchone()
    if row is None:
        return None
    return {"claimed_at": row[0], "tried_at": row[1], "outcome": row[2],
            "exit_code": row[3], "version": row[4],
            "version_ok": None if row[5] is None else bool(row[5])}


def note_command_read(conn: sqlite3.Connection, *, usage_account_id: str,
                      harness: str, tried_at: float, outcome: str,
                      exit_code: int | None, version: str | None,
                      version_ok: bool | None) -> None:
    """Record one command read's attempt and outcome."""
    from moxi.store import transaction

    with transaction(conn):
        conn.execute(
            "INSERT INTO command_reads (usage_account_id, harness, claimed_at, "
            "tried_at, outcome, exit_code, version, version_ok) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(usage_account_id, harness) DO UPDATE SET tried_at = "
            "excluded.tried_at, outcome = excluded.outcome, exit_code = "
            "excluded.exit_code, version = excluded.version, version_ok = "
            "excluded.version_ok",
            (usage_account_id, harness, tried_at, tried_at, outcome, exit_code,
             version, None if version_ok is None else int(version_ok)))


def last_prune(conn: sqlite3.Connection) -> float | None:
    """When the store was last pruned, or None when it never was."""
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (LAST_PRUNE,)).fetchone()
    return None if row is None else row[0]


def _window_keys(windows: Iterable[Any]) -> frozenset[tuple[Any, ...]]:
    return frozenset((window.id, window.name, window.minutes, window.allowance, window.unit)
                     for window in windows)


def _decode_windows(raw: str | None) -> tuple[Any, ...]:
    from .accounts import PlanWindow

    if not raw:
        return ()
    try:
        items = json.loads(raw)
    except ValueError:
        return ()
    if not isinstance(items, list):
        return ()
    return tuple(
        PlanWindow(str(item["id"]), str(item["name"]), int(item["minutes"]),
                   item.get("allowance"), item.get("unit"))
        for item in items if isinstance(item, dict))


def _decode_plan(raw: str | None) -> Any:
    from .accounts import Plan, PlanWindow

    if not raw:
        return None
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    windows = tuple(
        PlanWindow(str(item["id"]), str(item["name"]), int(item["minutes"]),
                   item.get("allowance"), item.get("unit"))
        for item in data.get("windows") or () if isinstance(item, dict))
    return Plan(
        tier=data.get("tier"),
        windows=windows,
        provider_plan_id=data.get("provider_plan_id"),
        source=str(data.get("source") or "detected"),
        observed_at=data.get("observed_at"),
    )


def sync_plan_epoch(conn: sqlite3.Connection, account: Any, detected: Any = None, *,
                    observed_at: float) -> tuple[int | None, bool]:
    """Record ``account``'s effective plan and return its epoch id and mismatch state.

    Re-observing the same effective facts updates evidence on the open epoch. A sign-in
    read changes only tier and keeps the open epoch's windows; a changed provider plan
    id with the same tier updates the open epoch in place. When an epoch opened from a
    sign-in has no windows yet, the first reading's windows fill it in without closing
    it. A changed tier or changed non-empty windows closes the open epoch and starts
    another. An incomplete account with no detected plan has no epoch.
    """
    from . import signin
    from .accounts import effective_plan

    active = conn.execute(
        "SELECT id, fingerprint, tier, provider_plan_id, windows, source, detected "
        "FROM account_plan_epochs "
        "WHERE usage_account_id = ? AND ended_at IS NULL", (account.id,)).fetchone()
    active_windows = _decode_windows(active[4]) if active is not None else ()
    stored_detected = _decode_plan(active[6]) if active is not None else None
    effective_detected = detected if detected is not None else stored_detected
    effective, mismatch = effective_plan(
        getattr(account, "plan", None), effective_detected,
        signin.confirmed_plan(conn, account.id),
        open_windows=active_windows)
    if effective is None:
        return None, mismatch
    configured = getattr(account, "plan", None)
    configured_json = None if configured is None else json.dumps(configured.as_dict(),
                                                                  sort_keys=True)
    detected_json = (None if effective_detected is None
                     else json.dumps(effective_detected.as_dict(), sort_keys=True))
    windows = json.dumps([window.effective() for window in effective.windows],
                         sort_keys=True, separators=(",", ":"))
    same_epoch = False
    if active is not None:
        if active[1] == effective.fingerprint:
            same_epoch = True
        elif effective.source == "signin" and active[2] == effective.tier:
            same_epoch = (not active_windows
                          or _window_keys(active_windows) == _window_keys(effective.windows))
    if same_epoch:
        conn.execute(
            "UPDATE account_plan_epochs SET fingerprint = ?, provider_plan_id = ?, "
            "windows = ?, observed_at = ?, source = ?, configured = ?, "
            "detected = ?, mismatch = ? WHERE id = ?",
            (effective.fingerprint, effective.provider_plan_id, windows,
             observed_at, effective.source, configured_json, detected_json,
             int(mismatch), active[0]))
        return int(active[0]), mismatch
    if active is not None:
        conn.execute(
            "UPDATE account_plan_epochs SET ended_at = ?, close_reason = ? WHERE id = ?",
            (observed_at, "plan changed", active[0]))
    cursor = conn.execute(
        "INSERT INTO account_plan_epochs "
        "(usage_account_id, harness, fingerprint, tier, provider_plan_id, windows, "
        "source, observed_at, started_at, configured, detected, mismatch) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (account.id, account.harness, effective.fingerprint, effective.tier,
         effective.provider_plan_id, windows, effective.source, observed_at, observed_at,
         configured_json, detected_json, int(mismatch)))
    return int(cursor.lastrowid), mismatch


def _insert(conn: sqlite3.Connection, found: Iterable[Reading]) -> int:
    """Insert ``found``, the oldest first, and record the unscheduled reset each new
    reading shows; return how many are new."""
    added = 0
    for reading in sorted(found, key=lambda item: item.observed_at):
        new = conn.execute(_INSERT, tuple(reading)).rowcount
        if new:
            _note_unscheduled_reset(conn, reading)
        added += new
    return added


def _note_unscheduled_reset(conn: sqlite3.Connection, reading: Reading) -> None:
    """Record ``reading`` as the later reading of an unscheduled reset when the newest
    earlier reading of its account window says so (the module doc gives the rule)."""
    if (reading.usage_account_id is None or _finite(reading.used_percent) is None
            or reading.used_percent > RESET_TO_PERCENT):
        return
    row = conn.execute(
        "SELECT used_percent, resets_at, observed_at FROM readings "
        "WHERE usage_account_id = ? AND harness = ? AND limit_id = ? "
        "AND window_minutes IS ? AND observed_at < ? "
        "ORDER BY observed_at DESC, id DESC LIMIT 1",
        (reading.usage_account_id, reading.harness, reading.limit_id,
         reading.window_minutes, reading.observed_at)).fetchone()
    if row is None:
        return
    before_percent, scheduled, before_at = row
    if (_finite(before_percent) is None or before_percent < RESET_FROM_PERCENT
            or _finite(scheduled) is None or reading.observed_at >= scheduled):
        return
    if conn.execute(
            "SELECT 1 FROM unscheduled_resets WHERE usage_account_id = ? AND harness = ? "
            "AND limit_id = ? AND window_minutes IS ? "
            "AND abs(scheduled_reset_at - ?) <= ? LIMIT 1",
            (reading.usage_account_id, reading.harness, reading.limit_id,
             reading.window_minutes, scheduled, RESET_SAME_SECONDS)).fetchone():
        return
    conn.execute(
        f"INSERT OR IGNORE INTO unscheduled_resets ({', '.join(UnscheduledReset._fields)}) "
        f"VALUES ({', '.join('?' * len(UnscheduledReset._fields))})",
        (reading.usage_account_id, reading.harness, reading.limit_id,
         reading.window_minutes, before_at, before_percent, reading.observed_at,
         reading.used_percent, scheduled))


def _fill_reset(conn: sqlite3.Connection, reading: Reading) -> Reading:
    """An app-server reading with no reset time takes the one the newest earlier reading
    of its window gave, while that time is still ahead of this reading.

    Codex says a null in an app-server update means the value was not sent this time,
    not that it was cleared, so the reading is merged with the one before it. A rollout's
    null is kept as written: there it means the window has just reset.
    """
    if reading.source != APP_SERVER or reading.resets_at is not None:
        return reading
    row = conn.execute(
        "SELECT resets_at FROM readings WHERE usage_account_id IS ? AND harness = ? "
        "AND limit_id = ? "
        "AND window_minutes IS ? AND observed_at <= ? AND resets_at > ? "
        "ORDER BY observed_at DESC LIMIT 1",
        (reading.usage_account_id, reading.harness, reading.limit_id,
         reading.window_minutes, reading.observed_at, reading.observed_at)).fetchone()
    return reading if row is None else reading._replace(resets_at=row[0])


def _note_seen(conn: sqlite3.Connection, session_id: str | None, observed_at: float,
               usage_account_id: str | None) -> None:
    """Move the session's newest Claude rows' last-report time up to `observed_at`.

    An earlier repeat leaves `seen_at` where it is. A row that has never been reported
    again takes `observed_at` as its old value.
    """
    conn.execute(
        "UPDATE readings SET seen_at = max(coalesce(seen_at, observed_at), ?) "
        "WHERE usage_account_id IS ? AND harness = ? AND session_id IS ? AND observed_at = ("
        "SELECT max(observed_at) FROM readings WHERE usage_account_id IS ? "
        "AND harness = ? AND session_id IS ?)",
        (observed_at, usage_account_id, CLAUDE, session_id,
         usage_account_id, CLAUDE, session_id))


def _same_as_before(conn: sqlite3.Connection, found: list[Reading],
                    session_id: str | None) -> bool:
    """True when the session's newest stored Claude result says exactly what `found`
    says, time aside."""
    previous = conn.execute(
        "SELECT limit_id, window_minutes, slot, used_percent, resets_at, plan_type, extra, "
        "source_root, usage_account_id "
        "FROM readings WHERE usage_account_id IS ? AND harness = ? AND session_id IS ? "
        "AND observed_at = (SELECT max(observed_at) FROM readings "
        "WHERE usage_account_id IS ? AND harness = ? AND session_id IS ?)",
        (found[0].usage_account_id, CLAUDE, session_id,
         found[0].usage_account_id, CLAUDE, session_id)).fetchall()
    if not previous:
        return False
    now = {(r.limit_id, r.window_minutes, r.slot, r.used_percent, r.resets_at, r.plan_type,
            r.extra, r.source_root, r.usage_account_id) for r in found}
    return now == set(previous)


def _ownership(harness: str, source_root: str | None, usage_account_id: str | None,
               env: Mapping[str, str] | None) -> tuple[str | None, str | None]:
    """Normalize a supplied root and resolve it. A claimed id never overrides the root."""
    from moxi_sessions import api as sessions

    from . import accounts

    root = accounts.normalize(source_root if source_root is not None
                              else sessions.root(harness, env), env)
    matched = accounts.resolve(harness, root, env=env)
    if matched is None or (usage_account_id is not None and usage_account_id != matched.id):
        return root, None
    return root, matched.id


# --- mapping reports to readings ------------------------------------------------------

def codex_readings(record: Any) -> list[Reading]:
    """One sessions `Limits` record as readings: one per window with a known duration,
    two slots of one duration kept once at the higher percent."""
    if getattr(record, "kind", None) != "limits":
        return []
    observed = epoch(_said(getattr(record, "observed_at", None)))
    if observed is None:
        observed = epoch(_said(getattr(record, "time", None)))
    source = _said(getattr(record, "source", None))
    if observed is None or not isinstance(source, str) or not source:
        return []
    limit_id = _said(getattr(record, "limit_id", None))
    limit_id = limit_id if isinstance(limit_id, str) and limit_id else CODEX_LIMIT
    plan_type = _said(getattr(record, "plan_type", None))
    session_id = _said(getattr(record, "session_id", None))
    extra = {k: v for k, v in (("limit_name", _said(getattr(record, "limit_name", None))),
                               ("reached_type", _said(getattr(record, "reached_type", None))))
             if v is not None}
    extra.update(getattr(record, "extra", None) or {})
    out = []
    for window in getattr(record, "windows", ()) or ():
        minutes = _minutes(_said(getattr(window, "window_minutes", None)))
        if minutes is None:
            continue                      # a window with no duration has no identity
        out.append(Reading(
            harness=CODEX, limit_id=limit_id, window_minutes=minutes,
            slot=str(getattr(window, "name", "")) or None,
            used_percent=percent(_said(getattr(window, "used_percent", None))),
            resets_at=epoch(_said(getattr(window, "resets_at", None))),
            observed_at=observed, source=source,
            session_id=session_id if isinstance(session_id, str) else None,
            plan_type=plan_type if isinstance(plan_type, str) else None,
            extra=_extra(extra)))
    return one_per_window(out)


def claude_readings(rate_limits: Any, *, observed_at: float,
                    session_id: str | None) -> list[Reading]:
    """A `$.session.usage()` result's `rateLimits` entries as readings.

    `five_hour` is limit `plan`, 300 minutes; `seven_day` is `plan`, 10,080;
    `seven_day_<scope>` is limit `<scope>`, 10,080. Any other kind is a limit of its own,
    named by the kind, with no known duration. `percentUsed` is scaled to 0-100 by
    `PERCENT_SCALE`; `resetsAt` may be ISO 8601 text or epoch seconds. An entry's other
    fields (a spend limit's dollars, say) are kept in `extra`.
    """
    if not isinstance(rate_limits, (list, tuple)):
        return []
    out = []
    for entry in rate_limits:
        if not isinstance(entry, Mapping):
            continue
        kind = entry.get("kind")
        if not isinstance(kind, str) or not kind:
            continue
        limit_id, minutes = claude_window(kind)
        used = percent(entry.get("percentUsed"))
        out.append(Reading(
            harness=CLAUDE, limit_id=limit_id, window_minutes=minutes, slot=kind,
            used_percent=None if used is None else used * PERCENT_SCALE,
            resets_at=epoch(entry.get("resetsAt")), observed_at=float(observed_at),
            source=SESSION_USAGE, session_id=session_id,
            extra=_extra({k: v for k, v in entry.items() if k not in _CLAUDE_NAMED})))
    return one_per_window(out)


def grok_reading(entry: Any) -> Reading | None:
    """A Grok `billing: fetched credits config` log entry's weekly reading."""
    if not isinstance(entry, Mapping) or entry.get("msg") != "billing: fetched credits config":
        return None
    ctx = entry.get("ctx")
    config = ctx.get("config") if isinstance(ctx, Mapping) else None
    period = config.get("currentPeriod") if isinstance(config, Mapping) else None
    if not isinstance(period, Mapping) or period.get("type") != "USAGE_PERIOD_TYPE_WEEKLY":
        return None
    observed_at = epoch(entry.get("ts"))
    resets_at = epoch(period.get("end"))
    started_at = epoch(period.get("start"))
    used_percent = percent(config.get("creditUsagePercent"))
    if observed_at is None or resets_at is None or used_percent is None:
        return None
    minutes = (resets_at - started_at) / 60 if started_at is not None else SEVEN_DAY
    window_minutes = _minutes(minutes)
    if window_minutes is None:
        return None
    plan_type = ctx.get("subscriptionTier") if isinstance(ctx, Mapping) else None
    extra = {"period_type": period["type"]}
    return Reading(harness=GROK, limit_id=GROK_LIMIT, window_minutes=window_minutes,
                   slot="weekly", used_percent=used_percent, resets_at=resets_at,
                   observed_at=observed_at, source=GROK_LOG,
                   plan_type=plan_type if isinstance(plan_type, str) else None,
                   extra=_extra(extra))


def one_per_window(found: list[Reading]) -> list[Reading]:
    """Readings of one report with one per window: of two with the same window, the one
    with the higher percent (a known percent above an unknown one), else the first."""
    best: dict[tuple, Reading] = {}
    for reading in found:
        held = best.get(reading.window)
        if held is None or _rank(reading) > _rank(held):
            best[reading.window] = reading
    return list(best.values())


def _rank(reading: Reading) -> float:
    return -1.0 if reading.used_percent is None else reading.used_percent


# --- small conversions ------------------------------------------------------------------

def _said(value: Any) -> Any:
    """`value`, or None for sessions' `UNKNOWN`."""
    from moxi_sessions.api import UNKNOWN

    return None if value is UNKNOWN else value


def _minutes(value: Any) -> int | None:
    number = _finite(value)
    if number is None or number <= 0 or number != int(number):
        return None
    return int(number)


def epoch(value: Any) -> float | None:
    """Epoch seconds from a number or ISO 8601 text, or None."""
    number = _finite(value)
    if number is not None:
        return number
    if isinstance(value, str) and value.strip():
        text = value.strip()
        try:
            return float(text)
        except ValueError:
            pass
        try:
            moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        return moment.timestamp()
    return None


def _extra(values: Mapping[str, Any]) -> str | None:
    if not values:
        return None
    return json.dumps(values, sort_keys=True, default=str)


__all__ = ["Reading", "add_codex", "add_claude", "prune", "codex_readings",
           "claude_readings", "grok_reading", "claude_window", "path", "open_store",
           "STEPS"]
