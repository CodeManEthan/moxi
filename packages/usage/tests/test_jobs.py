"""Passive account job observations: joins, vectors, boundaries and idempotence."""

import json
import math
from types import SimpleNamespace

import pytest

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
             path=None, **fields):
    conn = store.open_index()
    touched = set()
    lane = lane or f"account:{account}"
    path = str(path or (root / f"{session}.jsonl"))
    facts = {"rank": 0, "size": 100, "first_ts": min(row.ts for row in requests), **fields}
    try:
        with moxi.store.transaction(conn):
            file_id = store.upsert_file(
                conn, lane=lane, path=path, touched=touched, harness=harness,
                kind="main", session_id=session, mtime_ns=200, dev=3, ino=4,
                cursor="cursor-1", last_ts=max(row.ts for row in requests), read_at=300,
                source_root=accounts.normalize(root), usage_account_id=account, **facts)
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


def count_copies(monkeypatch):
    """Record the run id of every token copy and every windows pass the ingest makes."""
    made = {"tokens": [], "windows": []}
    copy, finish = jobs._copy_tokens, jobs._finish_windows

    def counted_copy(conn, index_conn, run_id, *args):
        made["tokens"].append(run_id)
        return copy(conn, index_conn, run_id, *args)

    def counted_finish(conn, index_conn, run_id, *args):
        made["windows"].append(run_id)
        return finish(conn, index_conn, run_id, *args)

    monkeypatch.setattr(jobs, "_copy_tokens", counted_copy)
    monkeypatch.setattr(jobs, "_finish_windows", counted_finish)
    return made


def test_a_second_pass_copies_nothing_for_complete_source_sessions(tmp_path,
                                                                   monkeypatch):
    root = configured(tmp_path, "muse", plan=False)
    add_file(root, "one", [request(1, 100), request(2, 110)], harness="muse")
    add_file(root, "two", [request(3, 200)], harness="muse")
    made = count_copies(monkeypatch)
    assert jobs.ingest_source_sessions() == 2
    assert len(made["tokens"]) == 2

    made["tokens"].clear()
    made["windows"].clear()
    assert jobs.ingest_source_sessions() == 0
    assert made == {"tokens": [], "windows": []}
    conn = readings.open_store()
    try:
        assert conn.execute("SELECT count(*) FROM usage_job_tokens").fetchone()[0] == 3
        states = {row[0] for row in conn.execute("SELECT telemetry_state FROM usage_jobs")}
        assert states == {"complete"}
    finally:
        conn.close()


def test_only_the_source_session_whose_end_moved_is_copied_again(tmp_path, monkeypatch):
    root = configured(tmp_path, "muse", plan=False)
    path = root / "growing.jsonl"
    add_file(root, "growing", [request(1, 100)], harness="muse", path=path)
    add_file(root, "still", [request(5, 150)], harness="muse")
    jobs.ingest_source_sessions()
    made = count_copies(monkeypatch)
    add_file(root, "growing", [request(1, 100), request(2, 200)], harness="muse",
             path=path)
    assert jobs.ingest_source_sessions() == 0
    grown = jobs._source_run_id("muse", accounts.normalize(root), "growing")
    assert made["tokens"] == [grown]
    conn = readings.open_store()
    try:
        assert conn.execute(
            "SELECT count(*) FROM usage_job_tokens WHERE run_id = ?", (grown,)
        ).fetchone()[0] == 2
        assert conn.execute(
            "SELECT ended_at, indexed_at, telemetry_state FROM usage_jobs "
            "WHERE run_id = ?", (grown,)).fetchone()[:] == (
                math.nextafter(200.0, math.inf), math.nextafter(200.0, math.inf),
                "complete")
    finally:
        conn.close()


def held_tokens(root, session):
    """The `(key, output)` of the tokens held for one Muse source session."""
    run_id = jobs._source_run_id("muse", accounts.normalize(root), session)
    conn = readings.open_store()
    try:
        return {(int(row[0]), row[1]) for row in conn.execute(
            "SELECT source_request_key, output FROM usage_job_tokens WHERE run_id = ?",
            (run_id,))}
    finally:
        conn.close()


def test_a_request_indexed_late_inside_a_complete_session_is_copied(tmp_path):
    root = configured(tmp_path, "muse", plan=False)
    add_file(root, "s", [request(1, 100), request(2, 200)], harness="muse")
    jobs.ingest_source_sessions()
    # a second file of the session, read later, holds a request between its ends
    add_file(root, "s", [request(3, 150)], harness="muse", path=root / "s-more.jsonl")
    jobs.ingest_source_sessions()
    assert held_tokens(root, "s") == {(1, 30), (2, 30), (3, 30)}


def test_a_request_rewritten_inside_a_complete_session_is_copied_again(tmp_path):
    root = configured(tmp_path, "muse", plan=False)
    path = root / "s.jsonl"
    add_file(root, "s", [request(1, 100), request(2, 200)], harness="muse", path=path)
    jobs.ingest_source_sessions()
    add_file(root, "s", [request(1, 100), request(2, 200, output=90)], harness="muse",
             path=path)
    jobs.ingest_source_sessions()
    assert held_tokens(root, "s") == {(1, 30), (2, 90)}


def test_a_claim_won_by_another_session_leaves_the_complete_one(tmp_path):
    root = configured(tmp_path, "muse", plan=False)
    add_file(root, "s", [request(1, 100), request(2, 200)], harness="muse")
    jobs.ingest_source_sessions()
    # t copies key 1 from an earlier start, so its file wins the claim
    add_file(root, "t", [request(1, 100)], harness="muse", first_ts=50)
    jobs.ingest_source_sessions()
    assert held_tokens(root, "s") == {(2, 30)}
    assert held_tokens(root, "t") == {(1, 30)}


def test_a_complete_session_whose_claims_did_not_change_is_left_alone(
        tmp_path, monkeypatch):
    root = configured(tmp_path, "muse", plan=False)
    add_file(root, "s", [request(1, 100), request(2, 200)], harness="muse")
    # another session's file changes between the passes
    add_file(root, "u", [request(7, 120)], harness="muse")
    jobs.ingest_source_sessions()
    made = count_copies(monkeypatch)
    add_file(root, "u", [request(7, 120), request(8, 130)], harness="muse")
    jobs.ingest_source_sessions()
    assert made["tokens"] == [jobs._source_run_id("muse", accounts.normalize(root), "u")]


def test_a_pending_source_session_is_copied_again(tmp_path, monkeypatch):
    root = configured(tmp_path, "muse", plan=False)
    add_file(root, "broken", [request(1, 100)], harness="muse")
    jobs.ingest_source_sessions()
    conn = readings.open_store()
    try:
        conn.execute("UPDATE usage_jobs SET telemetry_state = 'pending'")
        conn.commit()
    finally:
        conn.close()
    made = count_copies(monkeypatch)
    jobs.ingest_source_sessions()
    assert len(made["tokens"]) == 1


def test_a_complete_source_session_waiting_on_an_after_reading_finishes_its_window(
        tmp_path, monkeypatch):
    root = configured(tmp_path, "muse")
    add_muse_reading(root, 50, 10)
    add_file(root, "waits", [request(1, 100)], harness="muse")
    jobs.ingest_source_sessions()
    assert window_after() == (None, "no-after-reading")

    made = count_copies(monkeypatch)
    add_muse_reading(root, 200, 12)
    jobs.ingest_source_sessions()
    assert made["tokens"] == []
    assert len(made["windows"]) == 1
    assert window_after()[0] == 12

    made["windows"].clear()
    jobs.ingest_source_sessions()
    assert made == {"tokens": [], "windows": []}


def add_muse_reading(root, observed, used):
    conn = readings.open_store()
    try:
        row = readings.Reading(
            "muse", "codex", 300, "primary", used, 1000, observed, "app-server",
            session_id="limits", plan_type="pro", source_root=str(root),
            usage_account_id="main")
        assert readings.store(conn, [row], now=observed, days=8) == 1
    finally:
        conn.close()


def window_after():
    conn = readings.open_store()
    try:
        row = conn.execute(
            "SELECT after_percent, rejection_reason FROM usage_job_windows").fetchone()
        return tuple(row)
    finally:
        conn.close()


def test_the_ingest_keeps_to_the_lanes_it_is_given(tmp_path, monkeypatch):
    root = configured(tmp_path, "muse", plan=False)
    add_file(root, "mine", [request(1, 100)], harness="muse")
    made = count_copies(monkeypatch)
    assert jobs.ingest_source_sessions(lanes=[]) == 0
    assert jobs.ingest_source_sessions(lanes=["account:other"]) == 0
    assert made["tokens"] == []
    assert jobs.ingest_source_sessions(lanes=["account:main"]) == 1
    assert len(made["tokens"]) == 1


def test_a_reap_pass_sweeps_only_its_own_lanes(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(jobs, "ingest_source_sessions",
                        lambda *, lanes=None, env=None: seen.append(lanes) or 0)
    configured(tmp_path, "muse", plan=False)
    index.pass_(lanes=["account:main"], projects=None)
    index.pass_(projects=None)
    assert seen == [["account:main"], None]


def claim_fixture(tmp_path):
    """Three sessions of one root and one of another, whose files hold copies of the
    same keys at different claim orders, with an excluded file that would win them."""
    root = configured(tmp_path, "muse", plan=False)
    other = tmp_path / "other-home" / "muse" / "sessions"
    add_file(root, "a", [request(1, 100), request(2, 110), request(3, 120),
                         request(4, 130)], harness="muse", path=root / "a.jsonl")
    # an archive copy of a's later half, read first: it claims 3 and 4 back for a
    add_file(root, "a", [request(3, 121), request(4, 131)], harness="muse",
             path=root / "a-copy.jsonl", first_ts=95)
    # b repeats a's keys 2 and 3 from an earlier start, so it claims 2; 3 stays a-copy's
    add_file(root, "b", [request(2, 111), request(3, 122), request(5, 140)],
             harness="muse", first_ts=96)
    # c ties b's start and loses 5 to b's larger size
    add_file(root, "c", [request(5, 141), request(6, 150)], harness="muse",
             first_ts=96, size=50)
    # another root's copy of key 1 starts first, so a loses key 1
    add_file(other, "a", [request(1, 101)], harness="muse", account="other",
             lane="account:other", first_ts=10)
    # an excluded file would claim everything, but the claim leaves it out
    add_file(root, "x", [request(key, 90 + key) for key in range(1, 7)], harness="muse",
             first_ts=1, excluded="imported")
    return root, other


VIEW = ("SELECT c.file_id, c.key FROM claimed c WHERE c.harness = ? "
        "AND c.usage_account_id = ? AND c.source_root = ? AND c.session_id = ? "
        "AND c.ts >= ? AND c.ts < ? ORDER BY c.ts, c.seq, c.key")


@pytest.mark.parametrize("bounds", [(0, 1000), (105, 125), (121, 122), (500, 600)])
def test_the_narrowed_claim_read_returns_the_views_rows(tmp_path, bounds):
    root, other = claim_fixture(tmp_path)
    conn = store.connect()
    try:
        assert store.check(conn) == []
        accounts_ = [SimpleNamespace(harness="muse", id="main",
                                     source_root=accounts.normalize(root)),
                     SimpleNamespace(harness="muse", id="other",
                                     source_root=accounts.normalize(other))]
        compared = 0
        for account in accounts_:
            for session in ("a", "b", "c", "x"):
                args = (account.harness, account.id, account.source_root, session,
                        *bounds)
                want = [tuple(row) for row in conn.execute(VIEW, args)]
                claimed, given = jobs._session_claims(account, *bounds, session)
                got = [tuple(row) for row in conn.execute(
                    f"SELECT c.file_id, c.key FROM ({claimed}) c JOIN requests r "
                    "ON r.file_id = c.file_id AND r.key = c.key "
                    "ORDER BY r.ts, r.seq, r.key", given)]
                assert got == want, (account.id, session)
                compared += len(want)
        if bounds == (0, 1000):
            # the window matters: a keeps only key 2's loss to b and key 1's to other
            keys = {row[1] for row in conn.execute(
                VIEW, ("muse", "main", accounts.normalize(root), "a", *bounds))}
            assert keys == {3, 4}
            assert compared == 6
    finally:
        conn.close()


def test_a_source_session_copies_the_same_rows_the_claimed_view_gives(tmp_path):
    root, _other = claim_fixture(tmp_path)
    jobs.ingest_source_sessions(lanes=["account:main"])
    conn = readings.open_store()
    try:
        copied = {(row[0], int(row[1])) for row in conn.execute(
            "SELECT j.session_id, t.source_request_key FROM usage_job_tokens t "
            "JOIN usage_jobs j ON j.run_id = t.run_id")}
    finally:
        conn.close()
    assert copied == {("a", 3), ("a", 4), ("b", 2), ("b", 5), ("c", 6)}


# --- runs observed under the account their launch's root belongs to ----------------------

def observed_row(tmp_path, harness):
    """One usage row of `harness` at a home of its own, and the account a launch into
    that home is observed under (`client.observed_account`), with its root."""
    import os

    from moxi import harnesses as harness_table
    from moxi_usage import client

    home = tmp_path / f"{harness}-home"
    write_config(f'[[usage_account]]\nid = "main"\nname = "Main"\n'
                 f'harness = "{harness}"\nhome = {json.dumps(str(home))}\n')
    variable = harness_table.built_in()[harness].own_dir_env or "MUSE_SESSIONS_DIR"
    observed = client.observed_account(harness, launch_env={
        **os.environ, variable: str(home)})
    assert observed is not None and observed.usage_account_id == "main"
    return observed, accounts.by_id("main").source_root


def job_rows():
    conn = readings.open_store()
    try:
        names = ("run_id", "kind", "rotation_entry", "work", "outcome", "session_id",
                 "session_state", "telemetry_state")
        held = [dict(zip(names, row, strict=True)) for row in conn.execute(
            f"SELECT {', '.join(names)} FROM usage_jobs ORDER BY kind, run_id")]
        tokens = dict(conn.execute(
            "SELECT run_id, count(*) FROM usage_job_tokens GROUP BY run_id").fetchall())
        return held, tokens
    finally:
        conn.close()


def test_an_observed_codex_run_joins_its_session_and_logs_its_entry(tmp_path, monkeypatch):
    observed, root = observed_row(tmp_path, "codex")
    add_file(tmp_path / "codex-home" / "sessions", "codex-session",
             [request(1, 130), request(2, 140)])
    monkeypatch.setattr(index, "pass_", indexed)
    start = jobs.begin_job("run-c", "codex-lane", "codex", observed.usage_account_id,
                           "build", "model-a", 120)
    assert start.source_root == observed.source_root == root
    result = jobs.finish_job(start, 180, "done", "codex-session")
    assert (result.session_state, result.tokens) == ("matched", 2)
    held, tokens = job_rows()
    assert held == [{"run_id": "run-c", "kind": "run", "rotation_entry": "codex-lane",
                     "work": "build", "outcome": "done", "session_id": "codex-session",
                     "session_state": "matched", "telemetry_state": "complete"}]
    assert tokens == {"run-c": 2}


@pytest.mark.parametrize("harness", ["muse", "grok"])
def test_an_observed_run_with_no_session_is_logged_and_its_tokens_stay_with_the_source(
        tmp_path, monkeypatch, harness):
    from pathlib import Path

    observed, root = observed_row(tmp_path, harness)
    add_file(Path(root), "own-session", [request(1, 130), request(2, 140)],
             harness=harness)
    monkeypatch.setattr(index, "pass_", indexed)
    start = jobs.begin_job("run-h", f"{harness}-lane", harness,
                           observed.usage_account_id, "review", None, 120)
    first = jobs.finish_job(start, 180, "done", None)
    assert first.session_state == "missing" and first.tokens == 0
    assert jobs.ingest_source_sessions() == 1
    held, tokens = job_rows()
    run = next(row for row in held if row["kind"] == "run")
    assert run == {"run_id": "run-h", "kind": "run", "rotation_entry": f"{harness}-lane",
                   "work": "review", "outcome": "done", "session_id": None,
                   "session_state": "missing", "telemetry_state": "unavailable"}
    source = next(row for row in held if row["kind"] == "source-session")
    assert source["session_id"] == "own-session"
    assert "run-h" not in tokens and tokens == {source["run_id"]: 2}
    assert jobs.finish_job(start, 180, "done", None) == first
    assert job_rows() == (held, tokens)


def test_a_finish_with_no_session_runs_no_index_pass(tmp_path, monkeypatch):
    def refuse(**_kwargs):
        raise AssertionError("an index pass ran")

    observed, _ = observed_row(tmp_path, "grok")
    monkeypatch.setattr(index, "pass_", refuse)
    start = jobs.begin_job("run-n", "grok-lane", "grok", observed.usage_account_id,
                           "review", None, 120)
    result = jobs.finish_job(start, 180, "done", None)
    assert (result.session_state, result.telemetry_state, result.error) == (
        "missing", "unavailable", "no session id")
    joined = jobs.begin_job("run-j", "grok-lane", "grok", observed.usage_account_id,
                            "review", None, 120)
    assert jobs.finish_job(joined, 180, "done", "own-session").error == (
        "an index pass ran")


@pytest.mark.parametrize("harness", ["muse", "grok"])
def test_an_observed_run_with_its_session_holds_the_tokens_and_no_source_row(
        tmp_path, monkeypatch, harness):
    from pathlib import Path

    observed, root = observed_row(tmp_path, harness)
    add_file(Path(root), "run-session", [request(1, 130), request(2, 140)],
             harness=harness)
    monkeypatch.setattr(index, "pass_", indexed)
    start = jobs.begin_job("run-s", f"{harness}-lane", harness,
                           observed.usage_account_id, "review", None, 120)
    result = jobs.finish_job(start, 180, "done", "run-session")
    assert (result.session_state, result.tokens) == ("matched", 2)
    assert jobs.ingest_source_sessions() == 0
    held, tokens = job_rows()
    assert [row["kind"] for row in held] == ["run"]
    assert held[0]["session_id"] == "run-session" and tokens == {"run-s": 2}
