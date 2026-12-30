"""Passive, account-scoped job observations over the sessions token index.

The launcher brackets a run with :func:`begin_job` and :func:`finish_job`.  The first
call fixes the account, source-root proof, plan epoch and pre-run window readings.  The
second records the end before it does fallible indexing, then copies only the joined
source session's normalized request vectors and matching window boundaries into the
compact readings store.  Repeating either call with the same facts is harmless.

A run may carry a label, a group and a part (`moxi_usage.groups`), given at its start or
later by its id.  An ended run that belongs to an open opening of its group is kept
past the retention days until that opening closes.

The tables deliberately contain no prompts, responses, credentials, environment or
configured home path.  A SHA-256 key proves which configured source root was expected;
the path itself remains in config and the token index, where the join is performed.
"""

from __future__ import annotations

import hashlib
import json
import math
import sqlite3
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass
from typing import Any

from . import accounts, groups, readings

TOKEN_PROVENANCE = json.dumps(
    {"normalization": "sessions-request-v1", "source": "usage-token-index"},
    sort_keys=True, separators=(",", ":"))


@dataclass(frozen=True, slots=True)
class JobStart:
    """The stable handle returned by :func:`begin_job` and passed to ``finish_job``."""

    run_id: str
    usage_account_id: str
    harness: str
    source_root: str
    started_at: float

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class JobResult:
    """The compact ingestion state after a finish call."""

    run_id: str
    session_state: str
    telemetry_state: str
    tokens: int
    windows: int
    error: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def begin_job(run_id: str, entry: str, harness: str, usage_account: str, work: str,
              model: str | None, started_at: float, *,
              group: str | None = None, part: str | None = None,
              env: Mapping[str, str] | None = None) -> JobStart:
    """Start one passive observation and return its stable handle.

    ``run_id`` is the launcher's request id.  The immutable facts must match when a
    repeated call finds the row.  The configured source root is used for the later join,
    but only its digest is copied to the compact tables.

    ``group`` and ``part`` are the run's label, given together or not at all.  A repeated
    call that gives a label sets it on a row that has none, and is refused when the row
    holds another.
    """
    ident = _text(run_id, "run_id")
    rotation = _text(entry, "entry")
    harness_name = _text(harness, "harness")
    account_id = _text(usage_account, "usage_account")
    work_label = _text(work, "work")
    model_name = _optional_text(model, "model")
    started = _number(started_at, "started_at")
    label = groups.run_label(group, part)
    account = accounts.by_id(account_id, env=env)
    if account.harness != harness_name:
        raise ValueError(
            f"usage account {account_id!r} belongs to {account.harness}, not "
            f"{harness_name}")
    root_key = _root_key(account.source_root)

    import moxi.store

    conn = _open_store(env)
    try:
        with moxi.store.transaction(conn):
            epoch_id = _active_epoch(conn, account, started)
            values = (ident, "run", rotation, account.id, harness_name, epoch_id,
                      work_label, model_name, root_key, started, "pending", "pending")
            conn.execute(
                "INSERT OR IGNORE INTO usage_jobs "
                "(run_id, kind, rotation_entry, usage_account_id, harness, "
                "plan_epoch_id, work, model, source_root_key, started_at, "
                "session_state, telemetry_state) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, "
                "?, ?)", values)
            row = conn.execute("SELECT * FROM usage_jobs WHERE run_id = ?", (ident,)
                               ).fetchone()
            assert row is not None
            expected = {
                "kind": "run", "rotation_entry": rotation,
                "usage_account_id": account.id, "harness": harness_name,
                "work": work_label, "model": model_name,
                "source_root_key": root_key, "started_at": started,
            }
            _same_identity(row, expected)
            if label is not None:
                conn.execute(
                    "UPDATE usage_jobs SET label_group = ?, label_part = ? "
                    "WHERE run_id = ? AND label_group IS NULL", (*label, ident))
                _same_identity(
                    conn.execute("SELECT * FROM usage_jobs WHERE run_id = ?", (ident,)
                                 ).fetchone(),
                    {"label_group": label.group, "label_part": label.part})
            _begin_windows(conn, row, account)
        prune_store(conn, now=started, days=_history_days(env))
    finally:
        conn.close()
    return JobStart(ident, account.id, harness_name, account.source_root, started)


def finish_job(start: JobStart, ended_at: float, outcome: str,
               session_id: str | None = None, *,
               env: Mapping[str, str] | None = None) -> JobResult:
    """Finish and ingest one observation, preserving the end if indexing fails. A run
    with no session id has nothing to join, so it runs no index pass."""
    if not isinstance(start, JobStart):
        raise TypeError("start must be the JobStart returned by begin_job")
    ended = _number(ended_at, "ended_at")
    if ended < start.started_at:
        raise ValueError("ended_at must not be before started_at")
    outcome_name = _text(outcome, "outcome")
    session = _optional_text(session_id, "session_id")
    row = _record_end(start, ended, outcome_name, session, env)
    if row["telemetry_state"] == "complete":
        return _result(row, env)

    try:
        from . import index

        lane = next((item for item in index.configured_lanes(env=env)
                     if item.usage_account_id == start.usage_account_id
                     and item.harness == start.harness), None)
        if lane is None or _root_key(lane.source_root) != row["source_root_key"]:
            return _set_failure(start.run_id, "root-mismatch", "unavailable",
                                "configured source root changed", env)
        if session is None:
            return _set_failure(start.run_id, "missing", "unavailable", "no session id", env)
        indexed = index.pass_(lanes=[lane.id], env=env, now=ended)
        if indexed is not None and indexed.lanes.get(lane.id, {}).get("state") != index.ONLINE:
            return _set_failure(start.run_id, "listing-unavailable", "unavailable",
                                "source root was not listed", env)
        return _ingest_run(start.run_id, env=env)
    except Exception as exc:  # the already-recorded end is the protocol's durable fact
        return _set_failure(start.run_id, "index-error", "error", str(exc), env)


def ingest_source_sessions(*, lanes: Iterable[str] | None = None,
                           env: Mapping[str, str] | None = None) -> int:
    """Record newly indexed unqueued Muse, Grok and Antigravity source sessions.

    A row is made only when the index's exact source root still resolves to its one
    configured account.  The deterministic id makes every index pass idempotent.
    ``lanes`` keeps the sessions of those index lanes, the ones a pass just read; None
    takes every lane.

    A session whose observation is already complete for the same start, end and claimed
    requests is left alone: its tokens are not copied again, and its windows are worked
    out again only while one of them has a before reading and waits for its after
    reading.  The claimed requests are matched by the mark the copy keeps (see
    `_CLAIM_LINE`), read from the index's settled claims, so a request indexed late,
    one rewritten, or a claim won or lost brings the copy again although neither end
    moves.  So a pass copies only new sessions and sessions whose claimed requests
    changed.
    """
    from . import store
    from .settings import current

    wanted = None if lanes is None else sorted(set(lanes))
    if wanted is not None and not wanted:
        return 0
    settings = current(env)
    index_conn = store.connect(env=env)
    readings_conn = _open_store(env)
    added = 0
    try:
        in_lanes = ("" if wanted is None
                    else f"AND f.lane IN ({','.join('?' * len(wanted))}) ")
        # The inner order is the order each session's claim lines are joined in: an
        # order that changed between passes would only bring one more copy.
        rows = [(*row[:6], _claim_mark(row[6])) for row in index_conn.execute(
            "SELECT harness, source_root, usage_account_id, session_id, min(ts), max(ts), "
            "group_concat(line, ';') FROM ("
            " SELECT f.harness, f.source_root, f.usage_account_id, f.session_id, r.ts,"
            f" CASE WHEN r.won = 1 AND r.ts IS NOT NULL THEN {_CLAIM_LINE} END AS line"
            " FROM files f JOIN requests r ON r.file_id = f.id"
            " WHERE f.harness IN ('muse', 'grok', 'antigravity')"
            " AND f.source_root IS NOT NULL AND f.usage_account_id IS NOT NULL"
            " AND f.session_id IS NOT NULL AND f.excluded IS NULL " + in_lanes +
            " ORDER BY f.harness, f.source_root, f.usage_account_id, f.session_id,"
            " r.file_id, r.key) "
            "GROUP BY harness, source_root, usage_account_id, session_id",
            wanted or ())]
        done = {row["run_id"]: row for row in readings_conn.execute(
            "SELECT run_id, started_at, ended_at, indexed_at, source_mark FROM usage_jobs "
            "WHERE kind = 'source-session' AND telemetry_state != 'pending'")}
        waiting = {row[0] for row in readings_conn.execute(
            "SELECT DISTINCT w.run_id FROM usage_job_windows w "
            "JOIN usage_jobs j ON j.run_id = w.run_id WHERE j.kind = 'source-session' "
            "AND w.before_reading_id IS NOT NULL AND w.after_reading_id IS NULL")}
        for harness, source_root, account_id, session_id, started, ended, mark in rows:
            if started is None or ended is None:
                continue
            account = accounts.resolve(harness, source_root, settings, env=env)
            if account is None or account.id != account_id:
                continue
            queued = readings_conn.execute(
                "SELECT 1 FROM usage_jobs WHERE kind = 'run' AND harness = ? "
                "AND usage_account_id = ? AND session_id = ? AND started_at <= ? "
                "AND ended_at >= ? LIMIT 1",
                (harness, account_id, session_id, ended, started)).fetchone()
            if queued is not None:
                continue
            run_id = _source_run_id(harness, source_root, session_id)
            source_end = math.nextafter(float(ended), math.inf)
            held = done.get(run_id)
            if (held is not None and held["ended_at"] == source_end
                    and held["indexed_at"] == source_end
                    and held["started_at"] <= float(started)
                    and held["source_mark"] == mark):
                if run_id in waiting:
                    _finish_windows(readings_conn, index_conn, run_id, account,
                                    held["started_at"], source_end, session_id)
                continue
            if _ensure_source_job(readings_conn, run_id, account, float(started),
                                  source_end, session_id):
                added += 1
            count, state = _copy_tokens(readings_conn, index_conn, run_id, account,
                                        float(started), source_end, session_id)
            _finish_windows(readings_conn, index_conn, run_id, account,
                            float(started), source_end, session_id)
            _mark_complete(readings_conn, run_id, source_end,
                           telemetry=state if count else "empty", source_mark=mark)
    finally:
        index_conn.close()
        readings_conn.close()
    return added


def prune_store(conn: Any, *, now: float, days: float) -> int:
    """Delete ended compact observations older than ``points.history_days``, except a
    labelled run that belongs to an open opening of its group. Keep a count of lost
    runs for each recorded closed opening, apart from runs that started no turn."""
    from moxi.store import transaction

    from . import points

    cutoff = now - days * readings.DAY
    with transaction(conn):
        affected = conn.execute(
            "SELECT DISTINCT o.label_group, o.opened_at, o.closed_at "
            "FROM usage_jobs j JOIN usage_group_openings o ON o.label_group = j.label_group "
            "AND o.opened_at <= j.started_at AND j.started_at < o.closed_at "
            "WHERE j.ended_at < ?", (cutoff,)).fetchall()
        for group, opened_at, closed_at in affected:
            expired = points._expiring_group_runs(conn, group, opened_at, closed_at, cutoff)
            if expired:
                conn.execute(
                    "INSERT INTO meta (key, value) VALUES (?, ?) "
                    "ON CONFLICT (key) DO UPDATE SET value = value + excluded.value",
                    (groups._expired_runs_key(group, opened_at), expired))
        return conn.execute(
            "DELETE FROM usage_jobs WHERE ended_at < ? "
            "AND NOT EXISTS (SELECT 1 FROM usage_group_openings o "
            "WHERE o.label_group = usage_jobs.label_group AND o.closed_at IS NULL "
            "AND o.opened_at <= usage_jobs.started_at)", (cutoff,)
        ).rowcount


def _record_end(start: JobStart, ended: float, outcome: str, session_id: str | None,
                env: Mapping[str, str] | None) -> Any:
    import moxi.store

    conn = _open_store(env)
    try:
        with moxi.store.transaction(conn):
            row = conn.execute("SELECT * FROM usage_jobs WHERE run_id = ?", (start.run_id,)
                               ).fetchone()
            if row is None:
                raise ValueError(f"unknown usage job {start.run_id!r}")
            _same_identity(row, {
                "usage_account_id": start.usage_account_id,
                "harness": start.harness,
                "source_root_key": _root_key(start.source_root),
                "started_at": start.started_at,
            })
            for name, given in (("ended_at", ended), ("outcome", outcome),
                                ("session_id", session_id)):
                held = row[name]
                if held is not None and held != given:
                    raise ValueError(
                        f"usage job {start.run_id!r} already has {name}={held!r}")
            conn.execute(
                "UPDATE usage_jobs SET ended_at = ?, outcome = ?, session_id = ?, "
                "session_state = ? WHERE run_id = ?",
                (ended, outcome, session_id, "pending" if session_id else "missing",
                 start.run_id))
        return conn.execute("SELECT * FROM usage_jobs WHERE run_id = ?", (start.run_id,)
                            ).fetchone()
    finally:
        conn.close()


def _ingest_run(run_id: str, *, env: Mapping[str, str] | None) -> JobResult:
    from . import store

    index_conn = store.connect(env=env)
    conn = _open_store(env)
    try:
        row = conn.execute("SELECT * FROM usage_jobs WHERE run_id = ?", (run_id,)
                           ).fetchone()
        assert row is not None
        if row["session_id"] is None:
            return _set_failure(run_id, "missing", "unavailable", "no session id", env)
        account = accounts.by_id(row["usage_account_id"], env=env)
        if _root_key(account.source_root) != row["source_root_key"]:
            return _set_failure(run_id, "root-mismatch", "unavailable",
                                "configured source root changed", env)
        files = index_conn.execute(
            "SELECT id FROM files WHERE harness = ? AND usage_account_id = ? "
            "AND source_root = ? AND session_id = ? AND excluded IS NULL",
            (row["harness"], account.id, account.source_root, row["session_id"])
        ).fetchall()
        if not files:
            return _set_failure(run_id, "not-found", "unavailable",
                                "joined source session not found", env)
        count, state = _copy_tokens(conn, index_conn, run_id, account,
                                    row["started_at"], row["ended_at"], row["session_id"])
        _finish_windows(conn, index_conn, run_id, account, row["started_at"],
                        row["ended_at"], row["session_id"])
        telemetry = state if count else "empty"
        _mark_complete(conn, run_id, row["ended_at"], telemetry=telemetry)
        return _result(conn.execute("SELECT * FROM usage_jobs WHERE run_id = ?", (run_id,)
                                    ).fetchone(), env, conn=conn)
    finally:
        index_conn.close()
        conn.close()


def _copy_tokens(conn: Any, index_conn: Any, run_id: str, account: Any,
                 started: float, ended: float, session_id: str) -> tuple[int, str]:
    claimed, args = _session_claims(account, started, ended, session_id)
    rows = index_conn.execute(
        "SELECT r.*, f.id AS source_file_id, f.dev AS source_dev, f.ino AS source_ino, "
        f"f.cursor AS source_cursor FROM ({claimed}) c JOIN requests r "
        "ON r.file_id = c.file_id AND r.key = c.key JOIN files f ON f.id = r.file_id "
        "ORDER BY r.ts, r.seq, r.key", args).fetchall()
    import moxi.store

    states: set[str] = set()
    with moxi.store.transaction(conn):
        conn.execute("DELETE FROM usage_job_tokens WHERE run_id = ?", (run_id,))
        for row in rows:
            vector = _token_vector(row)
            states.add(vector["completeness"])
            generation = _generation(row)
            conn.execute(
                "INSERT INTO usage_job_tokens "
                "(run_id, source_request_key, source_generation, requested_at, model, "
                "service_tier, speed, inclusive_input, fresh_input, cache_read, "
                "cache_write, cache_write_5m, cache_write_1h, output, reasoning, "
                "source_cost, completeness, provenance) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (run_id, str(row["key"]), generation, row["ts"], row["model"],
                 row["service_tier"], row["speed"], vector["inclusive_input"],
                 vector["fresh_input"], vector["cache_read"], vector["cache_write"],
                 vector["cache_write_5m"], vector["cache_write_1h"], vector["output"],
                 row["reasoning"], row["harness_cost"], vector["completeness"],
                 TOKEN_PROVENANCE))
    state = ("contract-error" if any(item.startswith("contract-error") for item in states)
             else "partial" if any(item.startswith("unknown") for item in states)
             else "complete")
    return len(rows), state


def _token_vector(row: Any) -> dict[str, Any]:
    inclusive = row["input"]
    cache_read = row["cache_read"]
    cache_write = row["cache_write"]
    output = row["output"]
    required = {"inclusive_input": inclusive, "cache_read": cache_read,
                "cache_write": cache_write, "output": output}
    missing = [name for name, value in required.items() if value is None]
    fresh = None
    if missing:
        completeness = "unknown:" + ",".join(missing)
    else:
        fresh = inclusive - cache_read - cache_write
        completeness = ("contract-error:negative-fresh-input" if fresh < 0
                        else "complete")
    one_hour = row["cache_write_1h"]
    five_minute = (cache_write - one_hour
                   if cache_write is not None and one_hour is not None else None)
    if five_minute is not None and five_minute < 0:
        completeness = "contract-error:negative-cache-write-split"
        five_minute = None
    return {**required, "fresh_input": fresh, "cache_write_5m": five_minute,
            "cache_write_1h": one_hour, "completeness": completeness}


def _begin_windows(conn: Any, job: Any, account: Any) -> None:
    windows = _known_windows(conn, job, account)
    for limit_id, minutes in windows:
        before = conn.execute(
            "SELECT * FROM readings WHERE usage_account_id = ? AND harness = ? "
            "AND limit_id = ? AND window_minutes = ? AND observed_at <= ? "
            "ORDER BY observed_at DESC, id DESC LIMIT 1",
            (account.id, account.harness, limit_id, minutes, job["started_at"])
        ).fetchone()
        values = _boundary(before)
        conn.execute(
            "INSERT OR IGNORE INTO usage_job_windows "
            "(run_id, usage_account_id, harness, limit_id, window_minutes, "
            "before_reading_id, before_plan_epoch_id, before_percent, before_resets_at, "
            "before_observed_at, before_source, before_precision, rejection_reason) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (job["run_id"], account.id, account.harness, limit_id, minutes,
             *values, None if before is not None else "no-before-reading"))


def _finish_windows(conn: Any, index_conn: Any, run_id: str, account: Any,
                    started: float, ended: float, session_id: str) -> int:
    job = conn.execute("SELECT * FROM usage_jobs WHERE run_id = ?", (run_id,)).fetchone()
    if job is None:
        return 0
    _begin_windows(conn, job, account)
    rows = conn.execute("SELECT * FROM usage_job_windows WHERE run_id = ?", (run_id,)
                        ).fetchall()
    claimed, args = _session_claims(account, started, ended, session_id)
    final_request = index_conn.execute(
        f"SELECT max(r.ts) FROM ({claimed}) c JOIN requests r "
        "ON r.file_id = c.file_id AND r.key = c.key", args).fetchone()[0]
    plan_mismatch = False
    if job["plan_epoch_id"] is not None:
        epoch = conn.execute("SELECT mismatch FROM account_plan_epochs WHERE id = ?",
                             (job["plan_epoch_id"],)).fetchone()
        plan_mismatch = epoch is None or bool(epoch[0])
    import moxi.store

    with moxi.store.transaction(conn):
        for window in rows:
            after = conn.execute(
                "SELECT * FROM readings WHERE usage_account_id = ? AND harness = ? "
                "AND limit_id = ? AND window_minutes = ? AND observed_at >= ? "
                "ORDER BY observed_at, id LIMIT 1",
                (account.id, account.harness, window["limit_id"],
                 window["window_minutes"], ended)).fetchone()
            fallback = False
            if after is None and final_request is not None:
                after = conn.execute(
                    "SELECT * FROM readings WHERE usage_account_id = ? AND harness = ? "
                    "AND limit_id = ? AND window_minutes = ? AND session_id = ? "
                    "AND observed_at >= ? AND observed_at <= ? "
                    "ORDER BY observed_at DESC, id DESC LIMIT 1",
                    (account.id, account.harness, window["limit_id"],
                     window["window_minutes"], session_id, final_request, ended)
                ).fetchone()
                fallback = after is not None
            reason, low, high = _window_delta(
                index_conn, job, window, after, account, ended, final_request,
                fallback=fallback, plan_mismatch=plan_mismatch)
            conn.execute(
                "UPDATE usage_job_windows SET after_reading_id = ?, "
                "after_plan_epoch_id = ?, after_percent = ?, after_resets_at = ?, "
                "after_observed_at = ?, after_source = ?, after_precision = ?, "
                "delta_low = ?, delta_high = ?, "
                "rejection_reason = ? WHERE run_id = ? AND limit_id = ? "
                "AND window_minutes = ?",
                (*_boundary(after), low, high, reason, run_id,
                 window["limit_id"], window["window_minutes"]))
    return len(rows)


def _window_delta(index_conn: Any, job: Any, window: Any, after: Any, account: Any,
                  ended: float, final_request: float | None,
                  *, fallback: bool,
                  plan_mismatch: bool) -> tuple[str | None, float | None, float | None]:
    if window["before_reading_id"] is None:
        return "no-before-reading", None, None
    if after is None:
        return "no-after-reading", None, None
    if job["plan_epoch_id"] is None:
        return "no-plan-epoch", None, None
    if plan_mismatch:
        return "plan-mismatch", None, None
    if (window["before_plan_epoch_id"] != job["plan_epoch_id"]
            or after["plan_epoch_id"] != job["plan_epoch_id"]):
        return "plan-epoch-changed", None, None
    if window["before_resets_at"] is None or after["resets_at"] is None:
        return "unknown-reset", None, None
    if window["before_resets_at"] != after["resets_at"]:
        return "reset-crossing", None, None
    before_percent, after_percent = window["before_percent"], after["used_percent"]
    if before_percent is None or after_percent is None:
        return "unknown-percent", None, None
    if after_percent < before_percent:
        return "counter-decreased", None, None
    if _has_request(index_conn, account, window["before_observed_at"], job["started_at"]):
        return "stale-before", None, None
    if not fallback and _has_request(index_conn, account, ended, after["observed_at"]):
        return "stale-after", None, None
    if fallback and (final_request is None or after["session_id"] != job["session_id"]):
        return "unresolved-after-gap", None, None
    before_precision = window["before_precision"] or 1.0
    after_precision = _precision(after_percent)
    delta = after_percent - before_percent
    uncertainty = (before_precision + after_precision) / 2
    return None, max(0.0, delta - uncertainty), delta + uncertainty


def _has_request(index_conn: Any, account: Any, after: float | None,
                 before: float | None) -> bool:
    if after is None or before is None or before <= after:
        return False
    from . import store

    claimed, args = store.claimed_within(
        "f.harness = ? AND f.usage_account_id = ? AND f.source_root = ? "
        "AND r.ts > ? AND r.ts < ?",
        (account.harness, account.id, account.source_root, after, before))
    return index_conn.execute(f"SELECT 1 FROM ({claimed}) LIMIT 1", args
                              ).fetchone() is not None


def _session_claims(account: Any, started: float, ended: float,
                    session_id: str) -> tuple[str, list[Any]]:
    """The `(file_id, key)` rows of the session's claimed requests in `[started, ended)`
    under the account's source root, and their arguments."""
    from . import store

    return store.claimed_within(
        "f.harness = ? AND f.usage_account_id = ? AND f.source_root = ? "
        "AND f.session_id = ? AND r.ts >= ? AND r.ts < ?",
        (account.harness, account.id, account.source_root, session_id, started, ended))


def _known_windows(conn: Any, job: Any, account: Any) -> list[tuple[str, int]]:
    found: set[tuple[str, int]] = set()
    if job["plan_epoch_id"] is not None:
        row = conn.execute("SELECT windows FROM account_plan_epochs WHERE id = ?",
                           (job["plan_epoch_id"],)).fetchone()
        if row is not None:
            for item in json.loads(row[0]):
                if isinstance(item.get("id"), str) and isinstance(item.get("minutes"), int):
                    found.add((item["id"], item["minutes"]))
    found.update((row[0], row[1]) for row in conn.execute(
        "SELECT DISTINCT limit_id, window_minutes FROM readings "
        "WHERE usage_account_id = ? AND harness = ? AND window_minutes IS NOT NULL",
        (account.id, account.harness)))
    return sorted(found, key=lambda item: (item[1], item[0]))


def _ensure_source_job(conn: Any, run_id: str, account: Any, started: float,
                       ended: float, session_id: str) -> bool:
    import moxi.store

    with moxi.store.transaction(conn):
        epoch_id = _active_epoch(conn, account, started)
        cursor = conn.execute(
            "INSERT OR IGNORE INTO usage_jobs "
            "(run_id, kind, rotation_entry, usage_account_id, harness, plan_epoch_id, "
            "work, model, source_root_key, started_at, ended_at, outcome, session_id, "
            "session_state, telemetry_state) "
            "VALUES (?, 'source-session', NULL, ?, ?, ?, 'interactive', NULL, ?, ?, ?, "
            "'observed', ?, 'matched', 'pending')",
            (run_id, account.id, account.harness, epoch_id, _root_key(account.source_root),
             started, ended, session_id))
        job = conn.execute("SELECT * FROM usage_jobs WHERE run_id = ?", (run_id,)).fetchone()
        assert job is not None
        _same_identity(job, {
            "kind": "source-session", "usage_account_id": account.id,
            "harness": account.harness, "source_root_key": _root_key(account.source_root),
            "session_id": session_id,
        })
        if not cursor.rowcount:
            conn.execute(
                "UPDATE usage_jobs SET started_at = min(started_at, ?), "
                "ended_at = max(ended_at, ?), telemetry_state = 'pending', error = NULL "
                "WHERE run_id = ?", (started, ended, run_id))
            job = conn.execute("SELECT * FROM usage_jobs WHERE run_id = ?",
                               (run_id,)).fetchone()
            assert job is not None
        _begin_windows(conn, job, account)
        return bool(cursor.rowcount)


def _active_epoch(conn: Any, account: Any, observed_at: float) -> int | None:
    row = conn.execute(
        "SELECT id FROM account_plan_epochs WHERE usage_account_id = ? "
        "AND ended_at IS NULL", (account.id,)).fetchone()
    if row is not None:
        return int(row[0])
    epoch_id, _ = readings.sync_plan_epoch(conn, account, observed_at=observed_at)
    return epoch_id


def _mark_complete(conn: Any, run_id: str, indexed_at: float, *,
                   telemetry: str = "complete", source_mark: str | None = None) -> None:
    import moxi.store

    with moxi.store.transaction(conn):
        conn.execute(
            "UPDATE usage_jobs SET session_state = 'matched', telemetry_state = ?, "
            "error = NULL, indexed_at = ?, source_mark = ? WHERE run_id = ?",
            (telemetry, indexed_at, source_mark, run_id))


def _set_failure(run_id: str, session_state: str, telemetry_state: str, error: str,
                 env: Mapping[str, str] | None) -> JobResult:
    conn = _open_store(env)
    try:
        conn.execute(
            "UPDATE usage_jobs SET session_state = ?, telemetry_state = ?, error = ? "
            "WHERE run_id = ?", (session_state, telemetry_state, error, run_id))
        conn.commit()
        row = conn.execute("SELECT * FROM usage_jobs WHERE run_id = ?", (run_id,)
                           ).fetchone()
        assert row is not None
        return _result(row, env, conn=conn)
    finally:
        conn.close()


def _result(row: Any, env: Mapping[str, str] | None,
            *, conn: Any = None) -> JobResult:
    own = conn is None
    if conn is None:
        conn = _open_store(env)
    try:
        tokens = conn.execute("SELECT count(*) FROM usage_job_tokens WHERE run_id = ?",
                              (row["run_id"],)).fetchone()[0]
        windows = conn.execute("SELECT count(*) FROM usage_job_windows WHERE run_id = ?",
                               (row["run_id"],)).fetchone()[0]
        return JobResult(row["run_id"], row["session_state"], row["telemetry_state"],
                         int(tokens), int(windows), row["error"])
    finally:
        if own:
            conn.close()


def _same_identity(row: Any, expected: Mapping[str, Any]) -> None:
    for name, value in expected.items():
        if row[name] != value:
            raise ValueError(
                f"usage job {row['run_id']!r} already has {name}={row[name]!r}, "
                f"not {value!r}")


def _boundary(row: Any) -> tuple[Any, ...]:
    if row is None:
        return (None,) * 7
    return (row["id"], row["plan_epoch_id"], row["used_percent"], row["resets_at"],
            row["observed_at"], row["source"], _precision(row["used_percent"]))


def _precision(value: Any) -> float | None:
    if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value):
        return None
    text = format(float(value), ".12f").rstrip("0").rstrip(".")
    return 1.0 if "." not in text else 10.0 ** -len(text.rsplit(".", 1)[1])


#: One claimed request as the source-session mark sees it: every column the token copy
#: reads, its file's among them (the generation). `quote` keeps NULL apart from text.
_CLAIM_LINE = " || ' ' || ".join(f"quote({column})" for column in (
    "r.file_id", "r.key", "r.ts", "r.model", "r.service_tier", "r.speed", "r.input",
    "r.cache_read", "r.cache_write", "r.cache_write_1h", "r.output", "r.reasoning",
    "r.harness_cost", "f.dev", "f.ino", "f.cursor"))


def _claim_mark(lines: str | None) -> str:
    """The mark of a source session's claimed requests: a digest of their claim lines,
    so any request claimed, dropped or changed gives another mark."""
    return hashlib.sha256((lines or "").encode()).hexdigest()


def _generation(row: Any) -> str:
    value = json.dumps({"cursor": row["source_cursor"], "dev": row["source_dev"],
                        "file": row["source_file_id"], "ino": row["source_ino"]},
                       sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(value.encode()).hexdigest()


def _source_run_id(harness: str, root: str, session_id: str) -> str:
    value = f"{harness}\0{root}\0{session_id}".encode()
    return "source:" + hashlib.sha256(value).hexdigest()


def _root_key(root: str) -> str:
    return hashlib.sha256(root.encode()).hexdigest()


def _history_days(env: Mapping[str, str] | None) -> int:
    from .settings import current

    return int(current(env)["points.history_days"])


def _open_store(env: Mapping[str, str] | None) -> sqlite3.Connection:
    conn = readings.open_store(env)
    conn.row_factory = sqlite3.Row
    return conn


def _text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be non-empty text")
    return value.strip()


def _optional_text(value: Any, name: str) -> str | None:
    if value is None:
        return None
    return _text(value, name)


def _number(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite epoch number")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{name} must be a finite epoch number")
    return number


__all__ = ["JobResult", "JobStart", "begin_job", "finish_job"]
