"""Passive account job observations: joins, vectors, boundaries and idempotence."""

import json
import math
from types import SimpleNamespace

import moxi.store
from moxi_usage import accounts, index, jobs, readings, store

from conftest import write_config


def indexed(**_kwargs):
    return SimpleNamespace(lanes={"account:main": {"state": index.ONLINE}})


def configured(tmp_path, harness="codex", *, plan=True):
    home = tmp_path / f"{harness}-home"
    plan_text = (
        '\nplan = {tier = "pro", provider_plan_id = "pro", windows = '
        '[{id = "codex", name = "5h", minutes = 300}]}' if plan else "")
    write_config(
        f'[[usage_account]]\nid = "main"\nname = "Main"\n'
        f'harness = "{harness}"\nhome = {json.dumps(str(home))}{plan_text}\n')
    # Codex's sessions follow CODEX_HOME; Muse's follow no home variable, so its home
    # is its root.
    suffix = {"codex": ("sessions",), "muse": ()}[harness]
    return home.joinpath(*suffix)


def add_file(root, session, requests, *, harness="codex", account="main", lane=None,
             path=None):
    conn = store.open_index()
    touched = set()
    lane = lane or f"account:{account}"
    path = str(path or (root / f"{session}.jsonl"))
    try:
        with moxi.store.transaction(conn):
            file_id = store.upsert_file(
                conn, lane=lane, path=path, touched=touched, harness=harness, rank=0,
                kind="main", session_id=session, size=100, mtime_ns=200, dev=3, ino=4,
                cursor="cursor-1", first_ts=min(row.ts for row in requests),
                last_ts=max(row.ts for row in requests), read_at=300,
                source_root=accounts.normalize(root), usage_account_id=account)
            store.upsert_requests(conn, file_id, requests, touched=touched)
            store.claim(conn, touched)
    finally:
        conn.close()


def request(key, ts, *, model="model-a", input_tokens=100, cache_read=20,
            cache_write=10, cache_write_1h=4, output=30, reasoning=5,
            service_tier="standard", speed=None, cost=0.25):
    unknown = [name for name, value in (
        ("input", input_tokens), ("cache_read", cache_read),
        ("cache_write", cache_write), ("output", output),
    ) if value is None]
    return store.RequestRow(
        key, key, ts, model, model, "provider", input_tokens, cache_read,
        cache_write, cache_write_1h, output, reasoning, service_tier, speed, cost,
        0, 0, f"turn-{key}", None, ",".join(unknown) or None, 200_000)


def add_reading(root, observed, used, *, reset=1000, session="limits",
                plan_type="pro"):
    conn = readings.open_store()
    try:
        row = readings.Reading(
            "codex", "codex", 300, "primary", used, reset, observed, "app-server",
            session_id=session, plan_type=plan_type, source_root=str(root),
            usage_account_id="main")
        assert readings.store(conn, [row], now=observed, days=8) == 1
    finally:
        conn.close()


def test_begin_and_finish_are_idempotent_and_preserve_mixed_vectors(tmp_path,
                                                                   monkeypatch):
    root = configured(tmp_path)
    add_reading(root, 100, 10)
    add_file(root, "session-1", [
        request(1, 140),
        request(2, 150, model="model-b", cache_write=None, cache_write_1h=None,
                service_tier=None, speed="fast", cost=None),
    ])
    start = jobs.begin_job("run-1", "codex-main", "codex", "main", "build",
                           "model-a", 120)
    assert jobs.begin_job("run-1", "codex-main", "codex", "main", "build",
                          "model-a", 120) == start
    add_reading(root, 200, 12)
    monkeypatch.setattr(index, "pass_", indexed)

    result = jobs.finish_job(start, 180, "done", "session-1")
    repeated = jobs.finish_job(start, 180, "done", "session-1")
    assert result == repeated
    assert (result.session_state, result.telemetry_state, result.tokens, result.windows) == (
        "matched", "partial", 2, 1)

    conn = readings.open_store()
    try:
        rows = conn.execute(
            "SELECT model, service_tier, speed, inclusive_input, fresh_input, "
            "cache_read, cache_write, cache_write_5m, cache_write_1h, output, "
            "reasoning, source_cost, completeness, provenance, "
            "list_input_dollars FROM usage_job_tokens ORDER BY requested_at"
        ).fetchall()
        assert tuple(rows[0][:13]) == (
            "model-a", "standard", None, 100, 70, 20, 10, 6, 4, 30, 5, 0.25,
            "complete")
        assert tuple(rows[1][0:13]) == (
            "model-b", None, "fast", 100, None, 20, None, None, None, 30, 5,
            None, "unknown:cache_write")
        assert json.loads(rows[0][13]) == {
            "normalization": "sessions-request-v1", "source": "usage-token-index"}
        assert rows[0][14] is None
        window = conn.execute(
            "SELECT before_percent, after_percent, rejection_reason, delta_low, "
            "delta_high FROM usage_job_windows").fetchone()
        assert tuple(window[:3]) == (10, 12, None)
        assert tuple(window[3:]) == (1, 3)
        assert conn.execute("SELECT count(*) FROM usage_jobs").fetchone()[0] == 1
    finally:
        conn.close()


def test_continuations_and_retries_are_separate_time_bounded_observations(tmp_path,
                                                                          monkeypatch):
    root = configured(tmp_path)
    add_file(root, "shared", [request(1, 125), request(2, 175), request(3, 225)])
    monkeypatch.setattr(index, "pass_", indexed)
    first = jobs.begin_job("attempt-1", "codex-main", "codex", "main", "check",
                           None, 100)
    second = jobs.begin_job("attempt-2", "codex-main", "codex", "main", "check",
                            None, 150)
    continuation = jobs.begin_job(
        "continuation", "codex-main", "codex", "main", "check", None, 200)
    assert jobs.finish_job(first, 150, "retry", "shared").tokens == 1
    assert jobs.finish_job(second, 200, "done", "shared").tokens == 1
    assert jobs.finish_job(continuation, 250, "done", "shared").tokens == 1


def test_finish_records_the_end_before_an_index_failure(tmp_path, monkeypatch):
    configured(tmp_path)
    start = jobs.begin_job("run-error", "codex-main", "codex", "main", "build",
                           None, 100)

    def fail(**_kwargs):
        raise OSError("reader unavailable")

    monkeypatch.setattr(index, "pass_", fail)
    result = jobs.finish_job(start, 200, "failed", "session-1")
    assert (result.session_state, result.telemetry_state) == ("index-error", "error")
    conn = readings.open_store()
    try:
        row = conn.execute(
            "SELECT ended_at, outcome, session_id, error FROM usage_jobs"
        ).fetchone()
        assert tuple(row) == (200, "failed", "session-1", "reader unavailable")
    finally:
        conn.close()


def test_a_held_listing_cannot_reuse_an_old_session_join(tmp_path, monkeypatch):
    root = configured(tmp_path)
    add_file(root, "held", [request(1, 150)])
    start = jobs.begin_job("held", "codex-main", "codex", "main", "build", None, 100)
    monkeypatch.setattr(
        index, "pass_",
        lambda **_kwargs: SimpleNamespace(
            lanes={"account:main": {"state": index.HELD}}))
    result = jobs.finish_job(start, 200, "done", "held")
    assert (result.session_state, result.telemetry_state, result.tokens) == (
        "listing-unavailable", "unavailable", 0)


def test_session_join_never_assigns_a_different_root_by_time(tmp_path, monkeypatch):
    root = configured(tmp_path)
    other = tmp_path / "other" / "sessions"
    add_file(other, "same-stamp", [request(1, 150)], account="other",
             lane="account:other")
    start = jobs.begin_job("run-missing", "codex-main", "codex", "main", "build",
                           None, 100)
    monkeypatch.setattr(index, "pass_", indexed)
    result = jobs.finish_job(start, 200, "done", "same-stamp")
    assert (result.session_state, result.telemetry_state, result.tokens) == (
        "not-found", "unavailable", 0)


def test_colliding_claude_sessions_never_sum_across_accounts(tmp_path, monkeypatch):
    one_home = tmp_path / "one"
    two_home = tmp_path / "two"
    one_root = one_home / "projects"
    two_root = two_home / "projects"
    write_config(
        f'[[usage_account]]\nid = "one"\nname = "One"\nharness = "claude"\n'
        f'home = {json.dumps(str(one_home))}\ndefault = true\n'
        f'[[usage_account]]\nid = "two"\nname = "Two"\nharness = "claude"\n'
        f'home = {json.dumps(str(two_home))}\n')
    add_file(one_root, "same-session", [request(1, 150, output=11)],
             harness="claude", account="one")
    add_file(two_root, "same-session", [request(2, 150, output=99)],
             harness="claude", account="two")
    start = jobs.begin_job(
        "one-run", "claude-one", "claude", "one", "build", None, 100)
    monkeypatch.setattr(
        index, "pass_",
        lambda **_kwargs: SimpleNamespace(
            lanes={"account:one": {"state": index.ONLINE}}))

    result = jobs.finish_job(start, 200, "done", "same-session")

    assert (result.session_state, result.tokens) == ("matched", 1)
    conn = readings.open_store()
    try:
        rows = conn.execute(
            "SELECT output FROM usage_job_tokens WHERE run_id = 'one-run'"
        ).fetchall()
        assert [row[0] for row in rows] == [11]
    finally:
        conn.close()


def test_reset_crossing_and_local_gap_reject_window_deltas(tmp_path, monkeypatch):
    root = configured(tmp_path)
    add_reading(root, 100, 10, reset=300)
    add_file(root, "job", [request(1, 150)])
    first = jobs.begin_job("reset", "codex-main", "codex", "main", "build", None, 120)
    add_reading(root, 200, 1, reset=800)
    monkeypatch.setattr(index, "pass_", indexed)
    jobs.finish_job(first, 180, "done", "job")

    add_reading(root, 220, 2, reset=800)
    add_file(root, "other", [request(4, 230)])
    second = jobs.begin_job("stale", "codex-main", "codex", "main", "build", None, 250)
    add_reading(root, 300, 3, reset=800)
    jobs.finish_job(second, 280, "done", "job")
    conn = readings.open_store()
    try:
        reasons = dict(conn.execute(
            "SELECT run_id, rejection_reason FROM usage_job_windows ORDER BY run_id"))
        assert reasons == {"reset": "reset-crossing", "stale": "stale-before"}
    finally:
        conn.close()


def test_in_job_reading_after_the_final_request_is_the_fallback_boundary(tmp_path,
                                                                        monkeypatch):
    root = configured(tmp_path)
    add_reading(root, 100, 10, session="earlier")
    add_file(root, "fallback", [request(1, 150)])
    start = jobs.begin_job(
        "fallback", "codex-main", "codex", "main", "build", None, 120)
    add_reading(root, 170, 12, session="fallback")
    monkeypatch.setattr(index, "pass_", indexed)
    jobs.finish_job(start, 180, "done", "fallback")
    conn = readings.open_store()
    try:
        row = conn.execute(
            "SELECT after_observed_at, after_percent, rejection_reason "
            "FROM usage_job_windows").fetchone()
        assert tuple(row) == (170, 12, None)
    finally:
        conn.close()


def test_a_plan_mismatch_rejects_the_window_delta(tmp_path, monkeypatch):
    root = configured(tmp_path)
    add_reading(root, 100, 10)
    add_file(root, "mismatch", [request(1, 150)])
    start = jobs.begin_job(
        "mismatch", "codex-main", "codex", "main", "build", None, 120)
    add_reading(root, 200, 12, plan_type="team")
    monkeypatch.setattr(index, "pass_", indexed)
    jobs.finish_job(start, 180, "done", "mismatch")
    conn = readings.open_store()
    try:
        assert conn.execute(
            "SELECT rejection_reason FROM usage_job_windows").fetchone()[0] == (
                "plan-mismatch")
    finally:
        conn.close()


def test_compact_before_values_survive_raw_reading_pruning(tmp_path, monkeypatch):
    root = configured(tmp_path)
    add_reading(root, 100, 10)
    add_file(root, "pruned", [request(1, 150)])
    start = jobs.begin_job("pruned", "codex-main", "codex", "main", "build", None, 120)
    conn = readings.open_store()
    try:
        conn.execute("DELETE FROM readings WHERE observed_at = 100")
    finally:
        conn.close()
    add_reading(root, 200, 12)
    monkeypatch.setattr(index, "pass_", indexed)
    jobs.finish_job(start, 180, "done", "pruned")
    conn = readings.open_store()
    try:
        row = conn.execute(
            "SELECT before_percent, after_percent, rejection_reason "
            "FROM usage_job_windows").fetchone()
        assert tuple(row) == (10, 12, None)
    finally:
        conn.close()


def test_unqueued_source_sessions_are_observed_once_and_nulls_stay_null(tmp_path):
    root = configured(tmp_path, "muse", plan=False)
    add_file(root, "muse-session", [
        request(11, 100, cache_write=None, cache_write_1h=None),
        request(12, 110, model=None, output=None),
    ], harness="muse")
    assert jobs.ingest_source_sessions() == 1
    assert jobs.ingest_source_sessions() == 0
    conn = readings.open_store()
    try:
        job = conn.execute(
            "SELECT kind, harness, session_id, telemetry_state FROM usage_jobs"
        ).fetchone()
        assert tuple(job) == ("source-session", "muse", "muse-session", "partial")
        vectors = conn.execute(
            "SELECT fresh_input, cache_write, output, completeness "
            "FROM usage_job_tokens ORDER BY requested_at").fetchall()
        assert [tuple(row) for row in vectors] == [
            (None, None, 30, "unknown:cache_write"),
            (None, 10, None, "unknown:output"),
        ]
    finally:
        conn.close()


def test_negative_fresh_input_is_a_contract_error_and_never_clamped(tmp_path,
                                                                    monkeypatch):
    root = configured(tmp_path)
    add_file(root, "negative", [request(1, 150, input_tokens=10, cache_read=8,
                                                 cache_write=5)])
    start = jobs.begin_job("negative", "codex-main", "codex", "main", "build",
                           None, 100)
    monkeypatch.setattr(index, "pass_", indexed)
    assert jobs.finish_job(start, 200, "done", "negative").telemetry_state == (
        "contract-error")
    conn = readings.open_store()
    try:
        row = conn.execute(
            "SELECT fresh_input, completeness FROM usage_job_tokens").fetchone()
        assert tuple(row) == (-3, "contract-error:negative-fresh-input")
    finally:
        conn.close()


def test_job_retention_prunes_only_ended_observations(tmp_path):
    configured(tmp_path)
    jobs.begin_job("open", "codex-main", "codex", "main", "build", None, 1)
    ended = jobs.begin_job("ended", "codex-main", "codex", "main", "build", None, 1)
    conn = readings.open_store()
    try:
        conn.execute("UPDATE usage_jobs SET ended_at = 2 WHERE run_id = 'ended'")
        conn.commit()
        assert jobs.prune_store(conn, now=100 * readings.DAY, days=90) == 1
        assert conn.execute("SELECT run_id FROM usage_jobs").fetchone()[0] == "open"
    finally:
        conn.close()


def test_source_observation_uses_an_open_end_for_the_last_request(tmp_path):
    root = configured(tmp_path, "muse", plan=False)
    stamp = math.nextafter(100.0, math.inf)
    add_file(root, "one", [request(1, 100)], harness="muse")
    jobs.ingest_source_sessions()
    conn = readings.open_store()
    try:
        row = conn.execute("SELECT ended_at FROM usage_jobs").fetchone()
        assert row[0] == stamp
        assert conn.execute("SELECT count(*) FROM usage_job_tokens").fetchone()[0] == 1
    finally:
        conn.close()


def test_source_observation_extends_when_the_same_session_grows(tmp_path):
    root = configured(tmp_path, "muse", plan=False)
    path = root / "growing.jsonl"
    add_file(root, "growing", [request(1, 100)], harness="muse", path=path)
    assert jobs.ingest_source_sessions() == 1
    add_file(root, "growing", [request(1, 100), request(2, 200)], harness="muse",
             path=path)
    assert jobs.ingest_source_sessions() == 0
    conn = readings.open_store()
    try:
        assert conn.execute("SELECT count(*) FROM usage_jobs").fetchone()[0] == 1
        assert conn.execute("SELECT count(*) FROM usage_job_tokens").fetchone()[0] == 2
        assert conn.execute("SELECT ended_at FROM usage_jobs").fetchone()[0] == (
            math.nextafter(200.0, math.inf))
    finally:
        conn.close()
