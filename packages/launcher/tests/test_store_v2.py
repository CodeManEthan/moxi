"""The launch log at schema version 2: the step that carries a version 1 log forward with
no row lost, the session ids keyed by the pair, the base environment column, and runs (one
open run per launch, states that only go forward in every order, a stale run is one whose
job is gone, retention)."""

from __future__ import annotations

import itertools
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from moxi import store as core_store

from moxi_launcher import queue_store, store

V1_DUMP = Path(__file__).with_name("launcher_v1.sql")
#: The ids the version 1 log holds for launch `r-slot`: minted, then a clear and a compact
#: learned in the same second, so only the row order says which is newest.
MINTED = "3c1d2e4f-5a6b-4c7d-8e9f-0a1b2c3d4e5f"
CLEARED = "7e8f9a0b-1c2d-4e3f-9a5b-6c7d8e9f0a1b"
COMPACTED = "a1b2c3d4-e5f6-4a7b-8c9d-0e1f2a3b4c5d"
V1_TABLES = ("launches", "session_ids", "events", "picks")
V1_COLUMNS = store.COLUMNS[:-7]
T0 = datetime(2026, 10, 30, 12, 0, tzinfo=timezone.utc)


def at(seconds: float = 0) -> str:
    return store.stamp(T0 + timedelta(seconds=seconds))


def version_1(path: Path) -> Path:
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA journal_mode = WAL")
    conn.executescript(V1_DUMP.read_text())
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 1
    conn.close()
    return path


def old_store(patched, version):
    """Make `store` the launcher of schema `version`: its steps, and its launch columns
    from the title's step back."""
    patched.setattr(store, "STEPS", store.STEPS[:version])
    if version < 18:
        columns = tuple(c for c in store.COLUMNS if c != "title")
        patched.setattr(store, "COLUMNS", columns)
        patched.setattr(store, "_SELECT", "SELECT " + ", ".join(columns) + " FROM launches")


def rows(conn, table, columns="*"):
    return conn.execute(f"SELECT rowid, {columns} FROM {table} ORDER BY rowid").fetchall()


def snapshot(conn):
    return {"launches": rows(conn, "launches", ", ".join(V1_COLUMNS)),
            **{t: rows(conn, t) for t in V1_TABLES if t != "launches"}}


@pytest.fixture
def conn(tmp_path):
    conn = store.connect(tmp_path / "launcher.db")
    yield conn
    conn.close()


def launch(conn, request_id="r1", session_id=None, **overrides):
    session_id = session_id or f"{request_id}-0000-4000-8000-000000000000"
    args = {"request_id": request_id, "by": "someone", "harness": "claude",
            "target": "slot", "cwd": "/work", "values": {"model": "opus"},
            "argv": ["claude", "--session-id", session_id],
            "env": {"MOXI_LAUNCHER_REQUEST": request_id}, "posture": "operator",
            "session_id": session_id, "slot": "3"}
    args.update(overrides)
    return store.insert(conn, **args).row


def run(conn, request_id="r1", **overrides):
    args = {"kind": "relaunch", "mode": "self", "request_id": request_id,
            "session_id": f"{request_id}-0000-4000-8000-000000000000", "by": "someone",
            "at": at()}
    args.update(overrides)
    return store.insert_run(conn, **args)


# -- the step from version 1 ---------------------------------------------------------------


def test_a_version_1_log_is_carried_forward_with_no_row_lost(tmp_path):
    db = version_1(tmp_path / "launcher.db")
    raw_conn = sqlite3.connect(db)
    before = snapshot(raw_conn)
    raw_conn.close()
    assert sum(len(v) for v in before.values()) == 14

    conn = store.connect(db)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == len(store.STEPS)
        assert snapshot(conn) == before
        assert [r[0] for r in conn.execute("SELECT base_env_json FROM launches")] == [None] * 4
        assert [r[0] for r in conn.execute("SELECT fork_of FROM launches")] == [None] * 4
        assert all(row.base_env_json is None and row.base_env is None
                   for row in store.log(conn))
        for table in ("runs", "run_events", "pending_compacts", "warm_holds", "exits"):
            assert conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0
    finally:
        conn.close()


def test_a_version_3_log_moves_to_4_with_fork_of_and_keeps_its_park_entries(
        tmp_path, monkeypatch):
    db = version_1(tmp_path / "launcher.db")
    with monkeypatch.context() as patched:
        old_store(patched, 3)
        conn = store.connect(db)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == 3
            store.add_entry(conn, park_id="p1", kind="park", by="someone", slot=3,
                            request_id="r-slot", session_id=COMPACTED, harness="claude")
            before = snapshot(conn)
        finally:
            conn.close()
    assert "fork_of" not in [r[1] for r in sqlite3.connect(db).execute(
        "PRAGMA table_info(launches)")]

    conn = store.connect(db)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == len(store.STEPS)
        assert snapshot(conn) == before
        assert [r[0] for r in conn.execute("SELECT fork_of FROM launches")] == [None] * 4
        assert [e.slot for e in store.open_entries(conn)] == [3]
        assert conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'index' "
                            "AND name = 'launches_fork_of'").fetchone() is not None
        launch(conn, "r-fork", fork_of=COMPACTED)
        assert store.get(conn, "r-fork").fork_of == COMPACTED
    finally:
        conn.close()


def test_a_fresh_log_is_made_at_version_13_with_queue_child_and_base_parts(conn):
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 18 == len(store.STEPS)
    assert conn.execute("SELECT count(*) FROM queue_jobs").fetchone()[0] == 0
    assert conn.execute("SELECT count(*) FROM queue_bases").fetchone()[0] == 0
    columns = [r[1] for r in conn.execute("PRAGMA table_info(launches)")]
    assert columns[-6:] == ["fork_of", "declaration", "child_of", "child", "lifetime",
                            "title"]
    assert conn.execute("SELECT count(*) FROM park_entries").fetchone()[0] == 0
    launch(conn, "r1")
    launch(conn, "r2", fork_of="r1-0000-4000-8000-000000000000")
    assert store.get(conn, "r1").fork_of is None
    assert store.get(conn, "r2").fork_of == "r1-0000-4000-8000-000000000000"


def test_the_carried_log_reads_as_it_did(tmp_path):
    conn = store.connect(version_1(tmp_path / "launcher.db"))
    try:
        for sid in (MINTED, CLEARED, COMPACTED):
            row = store.resolve(conn, sid)
            assert (row.request_id, row.newest_session_id) == ("r-slot", COMPACTED)
        assert store.session_ids(conn, "r-slot") == [
            (MINTED, "minted"), (CLEARED, "clear"), (COMPACTED, "compact")]
        assert store.resolve(conn, "thread-1").newest_session_id == "thread-2"
        assert store.resolve(conn, "nobody") is None
        row = store.get(conn, "r-slot")
        assert (row.endpoint, row.state, row.pane_id) == (
            "4194903@1761735600.000000", "first-sent", "%7")
        assert [e.kind for e in store.events(conn, "r-slot")] == ["screen", "reclaimed"]
        assert store.picked(conn, "seat:lead") == ["/work/one/handoffs/h0.md",
                                                   "/work/one/handoffs/h1.md"]
        # And it takes new writes: an act's run, and a launch with its base environment.
        assert run(conn, "r-slot", session_id=COMPACTED).state == "armed"
        assert store.learn_session(conn, "r-codex", "thread-3", "compact")
    finally:
        conn.close()


def test_session_ids_are_keyed_by_the_pair_with_an_index_on_the_id(conn):
    key = sorted((row[5], row[1]) for row in conn.execute("PRAGMA table_info(session_ids)")
                 if row[5])
    assert key == [(1, "session_id"), (2, "request_id")]
    indexes = {name: cols for name, cols in (
        (n, [c[2] for c in conn.execute(f"PRAGMA index_info({n})")])
        for (n,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'index' "
                                 "AND tbl_name = 'session_ids' AND sql IS NOT NULL"))}
    assert indexes == {"session_ids_session_id": ["session_id"]}
    launch(conn, "r1", session_id="shared")
    launch(conn, "r2", session_id="r2-own")
    # The schema holds one id for two launches (a resume writes that); one pair once.
    conn.execute("INSERT INTO session_ids VALUES ('shared', 'r2', 'resume', ?)", (at(),))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO session_ids VALUES ('shared', 'r2', 'resume', ?)", (at(),))


def test_learning_an_id_still_leaves_it_with_the_launch_that_has_it(conn):
    launch(conn, "r1", session_id="shared")
    launch(conn, "r2", session_id="r2-own")
    assert not store.learn_session(conn, "r2", "shared", "startup")
    assert store.session_ids(conn, "r2") == [("r2-own", "minted")]
    assert store.learn_session(conn, "r1", "after", "clear")
    assert not store.learn_session(conn, "r1", "after", "clear")


def test_a_step_that_fails_leaves_the_version_1_log_whole(tmp_path):
    db = version_1(tmp_path / "launcher.db")
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE runs (x)")  # step 2 can't make its own `runs` now
    conn.commit()
    before = snapshot(conn)
    conn.close()
    with pytest.raises(sqlite3.OperationalError):
        store.connect(db)
    conn = sqlite3.connect(db)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 1
        assert snapshot(conn) == before
        columns = [r[1] for r in conn.execute("PRAGMA table_info(launches)")]
        assert "base_env_json" not in columns
        assert [r[1] for r in conn.execute("PRAGMA table_info(session_ids)") if r[5]] == [
            "session_id"]
    finally:
        conn.close()


def test_the_base_env_column_is_empty_until_written(conn):
    row = launch(conn)
    assert row.base_env_json is None and store.get(conn, "r1").base_env is None
    conn.execute("UPDATE launches SET base_env_json = ? WHERE request_id = 'r1'",
                 ('{"HOME":"/users/someone","LANG":"C.UTF-8"}',))
    row = store.get(conn, "r1")
    assert row.base_env == {"HOME": "/users/someone", "LANG": "C.UTF-8"}
    assert row.as_json()["base_env_json"] == {"HOME": "/users/someone", "LANG": "C.UTF-8"}


def test_a_claim_names_its_endpoint_by_pid_and_start():
    assert store.parse_endpoint("4242@1761728401.500000") == (4242, 1761728401.5)
    assert store.parse_endpoint("4242") == (4242, None)
    assert store.parse_endpoint("endpoint-7") is None
    assert store.parse_endpoint("4242@later") is None
    assert not store.endpoint_gone("endpoint-7")


# -- runs ---------------------------------------------------------------------------------


def test_a_run_is_inserted_armed_with_a_sixteen_digit_id(conn):
    launch(conn)
    made = run(conn, job="slots:relaunch-x", handoff_path="/h.md", slot="3",
               turn_number=4)
    assert len(made.run_id) == 16 and int(made.run_id, 16) >= 0
    assert made == store.get_run(conn, made.run_id)
    assert (made.state, made.kind, made.mode, made.repeats) == ("armed", "relaunch", "self", 0)
    assert store.open_run(conn, "r1") == made
    assert made.as_json()["turn_number"] == 4


def test_one_open_run_per_launch(conn):
    launch(conn, "r1")
    launch(conn, "r2")
    first = run(conn, "r1")
    with pytest.raises(store.RunOpen) as caught:
        run(conn, "r1", kind="keep-warm", mode="ask", state="acting")
    assert caught.value.run == first and caught.value.exit_code == 3
    assert first.run_id in str(caught.value)
    assert run(conn, "r2").request_id == "r2"
    assert store.end_run(conn, first.run_id, "relaunched", new_request_id="r3")
    second = run(conn, "r1", kind="exit", mode="verb")
    assert store.open_run(conn, "r1") == second
    assert [r.run_id for r in store.runs(conn, request_id="r1")] == [second.run_id,
                                                                     first.run_id]


def test_the_open_run_index_holds_against_a_raw_insert(conn):
    launch(conn)
    made = run(conn)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO runs (run_id, kind, mode, request_id, session_id, actor, "
                     "state, created_at, updated_at) VALUES ('x', 'exit', 'verb', 'r1', "
                     "'s', 'a', 'waiting', ?, ?)", (at(), at()))
    assert store.get_run(conn, made.run_id).state == "armed"


def test_insert_run_refuses_what_it_does_not_know(conn):
    launch(conn)
    with pytest.raises(ValueError):
        run(conn, kind="sleep")
    with pytest.raises(ValueError):
        run(conn, state="ended")
    with pytest.raises(sqlite3.IntegrityError):
        run(conn, request_id="no-such-launch")


def test_a_crossing_is_recorded_once(conn):
    launch(conn, "r1")
    launch(conn, "r2")
    run(conn, "r1", kind="compact", mode="limit", crossing_key="s|1x|2026")
    with pytest.raises(sqlite3.IntegrityError):
        run(conn, "r2", kind="compact", mode="limit", crossing_key="s|1x|2026")


def moves_forward(before: str, after: str) -> bool:
    return before != "ended" and store.RUN_STATES.index(after) >= store.RUN_STATES.index(
        before)


@pytest.mark.parametrize("start", ["armed", "acting"])
def test_every_order_of_the_state_writes_only_goes_forward(conn, start):
    launch(conn)
    writes = ["waiting", "acting", "ended", "waiting", "acting"]
    for order in set(itertools.permutations(writes)):
        made = run(conn, state=start)
        state = start
        for target in order:
            moved = store.advance_run(conn, made.run_id, target)
            assert moved == moves_forward(state, target), (order, state, target)
            if moved:
                state = target
            assert store.get_run(conn, made.run_id).state == state
        store.end_run(conn, made.run_id, "done")


def test_a_job_learns_its_run_was_ended_under_it(conn):
    launch(conn)
    made = run(conn)
    assert store.advance_run(conn, made.run_id, "waiting")
    assert store.advance_run(conn, made.run_id, "waiting")
    assert store.end_run(conn, made.run_id, "error", word="job-gone")
    # Its next act checks first: nothing matches, and it does not act.
    assert not store.advance_run(conn, made.run_id, "acting", turn_number=9)
    assert not store.end_run(conn, made.run_id, "relaunched")
    ended = store.get_run(conn, made.run_id)
    assert (ended.outcome, ended.word, ended.turn_number) == ("error", "job-gone", None)


def test_a_state_write_names_only_states_it_may_leave(conn):
    launch(conn)
    made = run(conn)
    with pytest.raises(ValueError):
        store.advance_run(conn, made.run_id, "armed")
    with pytest.raises(ValueError):
        store.advance_run(conn, made.run_id, "waiting", leaving=["acting"])
    with pytest.raises(ValueError):
        store.advance_run(conn, made.run_id, "waiting", colour="red")
    assert not store.advance_run(conn, made.run_id, "acting", leaving=["waiting"])
    assert store.advance_run(conn, made.run_id, "acting", leaving=["armed"])


def test_a_long_detail_loses_its_front(conn):
    launch(conn)
    made = run(conn)
    detail = "start " + "x" * 9000 + " the last words"
    store.end_run(conn, made.run_id, "not-exited", word="mismatch", detail=detail)
    kept = store.get_run(conn, made.run_id).detail
    assert len(kept.encode()) <= store.DETAIL_CAP
    assert kept.endswith(" the last words") and not kept.startswith("start")
    assert store.cut("short") == "short" and store.cut(None) is None
    assert store.cut("é" * 3000).encode()  # never splits a character


def test_run_events_are_kept_in_order(conn):
    launch(conn)
    made = run(conn)
    store.add_run_event(conn, made.run_id, "wait", {"word": "person"}, at=at(2))
    store.add_run_event(conn, made.run_id, "armed", at=at(1))
    assert [(e.kind, e.detail) for e in store.run_events(conn, made.run_id)] == [
        ("armed", {}), ("wait", {"word": "person"})]


# -- stale runs ---------------------------------------------------------------------------


def never_gone(job):
    raise AssertionError(f"a run inside its grace was tested: {job}")


def test_a_run_is_never_stale_inside_its_grace(conn):
    launch(conn)
    made = run(conn)
    now = T0 + timedelta(seconds=store.RUN_GRACE_S)
    assert not store.run_stale(made, never_gone, now)


def test_a_run_with_no_job_after_its_grace_is_stale(conn):
    launch(conn)
    made = run(conn)
    now = T0 + timedelta(seconds=store.RUN_GRACE_S + 1)
    assert store.run_stale(made, never_gone, now)


def test_a_run_with_a_job_is_stale_exactly_when_the_job_is_gone(conn):
    launch(conn)
    made = run(conn, job="proc:4242@1761728401.500000")
    # A limit compact waits up to half an hour: past 1,200 s its job is still there.
    later = T0 + timedelta(seconds=1300)
    asked = []
    assert not store.run_stale(made, lambda job: asked.append(job) or False, later)
    assert store.run_stale(made, lambda job: True, later)
    assert asked == ["proc:4242@1761728401.500000"]
    store.end_run(conn, made.run_id, "done")
    assert not store.run_stale(store.get_run(conn, made.run_id), lambda job: True, later)


def test_an_insert_ends_a_run_whose_job_is_gone_and_takes_the_launch(conn):
    launch(conn)
    old = run(conn, kind="compact", mode="limit", job="proc:1@1.0", state="acting")
    new = run(conn, kind="exit", mode="verb", gone=lambda job: True, at=at(1300))
    ended = store.get_run(conn, old.run_id)
    assert (ended.state, ended.outcome, ended.word) == ("ended",) + store.JOB_GONE
    assert ended.updated_at == at(1300)
    assert [e.kind for e in store.run_events(conn, old.run_id)] == ["ended"]
    assert store.open_run(conn, "r1") == new


def test_an_insert_loses_to_a_run_whose_job_is_alive(conn):
    launch(conn)
    old = run(conn, kind="compact", mode="limit", job="proc:1@1.0", state="acting")
    with pytest.raises(store.RunOpen) as caught:
        run(conn, kind="relaunch", mode="self", gone=lambda job: False, at=at(1300))
    assert caught.value.run == old
    assert store.get_run(conn, old.run_id).state == "acting"


def test_an_insert_loses_to_a_job_that_wrote_its_run_while_it_was_tested(conn):
    launch(conn)
    old = run(conn, job="slots:relaunch-x")

    def gone(job):
        # The job moves on while the insert tests it: it is alive after all.
        store.advance_run(conn, old.run_id, "waiting", at=at(1299))
        return True

    with pytest.raises(store.RunOpen) as caught:
        run(conn, kind="exit", mode="verb", gone=gone, at=at(1300))
    assert caught.value.run.state == "waiting"
    assert store.get_run(conn, old.run_id).outcome is None


def test_without_a_test_an_open_run_is_never_ended(conn):
    launch(conn)
    old = run(conn)
    with pytest.raises(store.RunOpen):
        run(conn, at=at(10_000))
    assert store.get_run(conn, old.run_id).state == "armed"


# -- holds and exits ----------------------------------------------------------------------


def test_one_open_hold_of_a_name_per_launch(conn):
    launch(conn)
    conn.execute("INSERT INTO warm_holds VALUES ('r1', 'review', ?, NULL)", (at(),))
    conn.execute("INSERT INTO warm_holds VALUES ('r1', 'other', ?, NULL)", (at(),))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO warm_holds VALUES ('r1', 'review', ?, NULL)", (at(),))
    conn.execute("UPDATE warm_holds SET released_at = ? WHERE name = 'review'", (at(1),))
    conn.execute("INSERT INTO warm_holds VALUES ('r1', 'review', ?, NULL)", (at(2),))


# -- retention ----------------------------------------------------------------------------


def old_run(conn, request_id, days_ago, *, state="ended", events=1, exits=0):
    when = at(-days_ago * 86400)
    made = run(conn, request_id, at=when)
    for n in range(events):
        store.add_run_event(conn, made.run_id, "step", {"n": n}, at=when)
    for _ in range(exits):
        conn.execute("INSERT INTO exits (at, run_id, request_id, session_id, verdict) "
                     "VALUES (?, ?, ?, 's', 'exited')", (when, made.run_id, request_id))
    if state == "ended":
        store.end_run(conn, made.run_id, "done", at=when)
    return made


def test_prune_deletes_old_ended_runs_with_their_events_and_exits(conn):
    for rid in ("r1", "r2", "r3"):
        launch(conn, rid)
    gone = old_run(conn, "r1", 100, events=2, exits=1)
    kept_recent = old_run(conn, "r2", 10)
    kept_open = old_run(conn, "r3", 200, state="armed")
    conn.execute("INSERT INTO warm_holds VALUES ('r1', 'old', ?, ?)",
                 (at(-120 * 86400), at(-100 * 86400)))
    conn.execute("INSERT INTO warm_holds VALUES ('r1', 'open', ?, NULL)", (at(-200 * 86400),))
    conn.execute("INSERT INTO warm_holds VALUES ('r2', 'new', ?, ?)",
                 (at(-20 * 86400), at(-10 * 86400)))
    counts = store.prune(conn, 90, at=at())
    assert counts == {"run_events": 2, "exits": 1, "runs": 1, "warm_holds": 1,
                      "park_entries": 0, "declarations": 0, "pending_compacts": 0,
                      "limit_runs_ended": 0}
    assert store.get_run(conn, gone.run_id) is None
    assert store.get_run(conn, kept_recent.run_id) is not None
    assert store.get_run(conn, kept_open.run_id).state == "armed"
    assert {n for (n,) in conn.execute("SELECT name FROM warm_holds")} == {"open", "new"}


def test_prune_takes_at_most_its_limit_of_each_table_and_finishes_later(conn):
    launch(conn, "r1")
    made = [old_run(conn, "r1", 100 + n, events=2) for n in range(3)]
    first = store.prune(conn, 90, at=at(), limit=2)
    assert first["run_events"] == 2 and first["runs"] == 1
    store.prune(conn, 90, at=at(), limit=2)
    store.prune(conn, 90, at=at(), limit=2)
    assert all(store.get_run(conn, m.run_id) is None for m in made)
    assert conn.execute("SELECT count(*) FROM run_events").fetchone()[0] == 0


# -- what a compact at the context limit left ---------------------------------------------

RETIRED_DETAIL = "the launcher no longer compacts a session at a context limit"


def test_prune_turns_each_pending_compact_into_a_dropped_event(conn):
    launch(conn, "r1")
    launch(conn, "r2")
    conn.execute("INSERT INTO pending_compacts VALUES ('r1', 'sid-1|1x|t1', ?)", (at(-5),))
    conn.execute("INSERT INTO pending_compacts VALUES ('r2', '|1x|t2', ?)", (at(-4),))
    counts = store.prune(conn, 90, at=at())
    assert counts["pending_compacts"] == 2
    assert conn.execute("SELECT count(*) FROM pending_compacts").fetchone()[0] == 0
    [first] = [e for e in store.events(conn, "r1") if e.kind == "pending-compact-dropped"]
    assert first.session_id == "sid-1" and first.at == at()
    assert first.detail == {"crossing_key": "sid-1|1x|t1", "pended_at": at(-5),
                            "word": "retired", "detail": RETIRED_DETAIL}
    [second] = [e for e in store.events(conn, "r2") if e.kind == "pending-compact-dropped"]
    assert second.session_id is None
    assert store.prune(conn, 90, at=at(1))["pending_compacts"] == 0


def test_prune_ends_an_open_limit_compact_with_no_compact_event_failed(conn):
    launch(conn, "r1")
    made = run(conn, "r1", kind="compact", mode="limit", state="armed", at=at(-30))
    store.add_run_event(conn, made.run_id, "wait", {"word": "turn"}, at=at(-20))
    assert store.prune(conn, 90, at=at())["limit_runs_ended"] == 1
    ended = store.get_run(conn, made.run_id)
    assert (ended.state, ended.outcome, ended.word, ended.detail, ended.updated_at) == (
        "ended", "failed", "retired", RETIRED_DETAIL, at())
    assert [e.kind for e in store.run_events(conn, made.run_id)] == ["wait", "ended"]


def test_prune_ends_an_open_limit_compact_past_its_compact_event_error(conn):
    # It may have compacted the session, so it ends error, where its compact event bounds
    # it as a compaction of unknown outcome, never failed, which marks nothing.
    launch(conn, "r1")
    made = run(conn, "r1", kind="compact", mode="limit", state="acting", at=at(-30))
    store.add_run_event(conn, made.run_id, "compact", {"turn_number": 4}, at=at(-10))
    store.prune(conn, 90, at=at())
    ended = store.get_run(conn, made.run_id)
    assert (ended.outcome, ended.word, ended.detail) == ("error", "retired", RETIRED_DETAIL)
    [*_, last] = store.run_events(conn, made.run_id)
    assert last.kind == "ended" and last.detail["outcome"] == "error"


@pytest.mark.parametrize("kind, mode", [("compact", "expiry"), ("relaunch", "self"),
                                        ("clear", "expiry"), ("keep-warm", "expiry")])
def test_prune_leaves_open_runs_of_other_kinds_and_modes(conn, kind, mode):
    launch(conn, "r1")
    made = run(conn, "r1", kind=kind, mode=mode, state="armed", at=at(-30))
    assert store.prune(conn, 90, at=at())["limit_runs_ended"] == 0
    assert store.get_run(conn, made.run_id).state == "armed"


def test_prune_leaves_an_ended_limit_compact_as_it_ended(conn):
    launch(conn, "r1")
    made = run(conn, "r1", kind="compact", mode="limit", at=at(-30))
    store.end_run(conn, made.run_id, "compacted", at=at(-20))
    store.prune(conn, 90, at=at())
    assert store.get_run(conn, made.run_id).outcome == "compacted"


def test_no_launcher_code_reads_or_writes_pending_compacts_but_prune():
    import moxi_launcher

    package = Path(moxi_launcher.__file__).parent
    found = sorted(str(f.relative_to(package)) for f in package.rglob("*.py")
                   if "pending_compacts" in f.read_text(encoding="utf-8"))
    assert found == ["store.py"]
    text = (package / "store.py").read_text(encoding="utf-8")
    body = text[text.index("def _retire_limit_compacts("):]
    body = body[:body.index("\ndef ", 1)]
    assert text.count("FROM pending_compacts") == body.count("FROM pending_compacts") == 2


def test_a_version_6_log_moves_to_13_with_no_child_launch(tmp_path, monkeypatch):
    db = version_1(tmp_path / "launcher.db")
    with monkeypatch.context() as patched:
        old_store(patched, 6)
        conn = store.connect(db)
        try:
            before = snapshot(conn)
        finally:
            conn.close()
    conn = store.connect(db)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 18
        assert snapshot(conn) == before
        assert set(conn.execute("SELECT child_of, child, lifetime FROM launches")) \
            == {(None, None, None)}
        launch(conn, "r9", child_of="parent-s", child="sub", lifetime="until-report")
        launch(conn, "r10", child_of="other-s", child="sub")
        assert [r.request_id for r in store.children_of(conn, ["parent-s", "nope"])] \
            == ["r9"]
        assert store.children_of(conn, ["parent-s"], child="else") == []
        assert store.children_of(conn, []) == []
        assert store.get(conn, "r9").lifetime == "until-report"
    finally:
        conn.close()


def test_a_version_7_log_moves_to_13_with_child_columns_and_rows_kept(
        tmp_path, monkeypatch):
    db = version_1(tmp_path / "launcher.db")
    with monkeypatch.context() as patched:
        old_store(patched, 7)
        conn = store.connect(db)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == 7
            columns = [r[1] for r in conn.execute("PRAGMA table_info(launches)")]
            assert "child_of" not in columns
            assert "child" not in columns
            assert "lifetime" not in columns
            conn.execute(
                "INSERT INTO queue_jobs (job_id, created_at, actor, work, harness, chain,"
                " cwd, state, brief, settings_json, runs_json, updated_at)"
                " VALUES ('job-7', ?, 'someone', 'work', 'claude', 'chain', '/work',"
                " 'waiting', 'brief', '{}', '[]', ?)", (at(), at()))
            before = snapshot(conn)
        finally:
            conn.close()
    conn = store.connect(db)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 18 == len(store.STEPS)
        assert snapshot(conn) == before
        assert conn.execute("SELECT job_id, state FROM queue_jobs").fetchall() == [
            ("job-7", "waiting")]
        assert set(conn.execute("SELECT child_of, child, lifetime FROM launches")) \
            == {(None, None, None)}
        assert conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'index' "
                            "AND name = 'launches_child_of'").fetchone() is not None
        launch(conn, "r9", child_of="parent-s", child="sub", lifetime="until-report")
        assert [r.request_id for r in store.children_of(conn, ["parent-s"])] == ["r9"]
        assert store.get(conn, "r9").lifetime == "until-report"
    finally:
        conn.close()


def test_a_version_9_log_moves_to_13_keeping_every_build_and_its_ids(
        tmp_path, monkeypatch):
    db = version_1(tmp_path / "launcher.db")
    base = ("INSERT INTO queue_bases (entry, work, common_dir, generation, oid, "
            "inputs_digest, rows_digest, cause, state, job_id, started_at) "
            "VALUES ('c1', 'check', '/repo/.git', 'g', 'o', 'i', 'r', 'first', ?, ?, ?)")
    with monkeypatch.context() as patched:
        old_store(patched, 9)
        conn = store.connect(db)
        try:
            for n, state in enumerate(("ready", "failed", "building")):
                conn.execute(base, (state, f"b{n}", at(n)))
            conn.execute("DELETE FROM queue_bases WHERE job_id = 'b2'")
            with pytest.raises(sqlite3.IntegrityError):
                conn.execute(base, ("expired", "bx", at()))
            before = conn.execute("SELECT * FROM queue_bases ORDER BY id").fetchall()
        finally:
            conn.close()
    conn = store.connect(db)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 18 == len(store.STEPS)
        columns = ("id, entry, work, common_dir, generation, oid, inputs_digest, "
                   "rows_digest, cause, state, why, job_seq, job_id, request_id, "
                   "session_id, started_at, ended_at")
        assert conn.execute(f"SELECT {columns} FROM queue_bases ORDER BY id").fetchall() \
            == before
        assert conn.execute("SELECT model, base_file FROM queue_bases ORDER BY id").fetchall() \
            == [("", ""), ("", "")]
        kept = queue_store.bases(conn, ("c1", "check", "/repo/.git", "", ""))
        assert [(b.id, b.state, b.model, b.base_file) for b in kept] == [
            (2, "failed", "", ""), (1, "ready", "", "")]
        assert queue_store.bases(conn, ("c1", "check", "/repo/.git", "", "sha")) == []
        current_base = ("INSERT INTO queue_bases (entry, work, common_dir, model, "
                        "generation, oid, inputs_digest, rows_digest, cause, state, "
                        "job_id, started_at) VALUES ('c1', 'check', '/repo/.git', '', "
                        "'g', 'o', 'i', 'r', 'first', ?, ?, ?)")
        for state in ("expired", "displaced"):
            conn.execute(current_base, (state, state, at()))
        # Ids go on past every id used before, the swept one too.
        assert [i for (i,) in conn.execute("SELECT id FROM queue_bases ORDER BY id")] \
            == [1, 2, 4, 5]
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(current_base, ("gone", "by", at()))
        assert conn.execute("SELECT count(*) FROM queue_base_demand").fetchone()[0] == 0
        assert conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'index' "
                            "AND name = 'queue_bases_key'").fetchone() is not None
    finally:
        conn.close()


def test_the_schema_is_at_the_newest_version(conn):
    assert len(store.STEPS) == 18
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 18


def test_a_version_4_log_moves_to_5_keeping_every_pick_and_allowing_taken(
        tmp_path, monkeypatch):
    db = version_1(tmp_path / "launcher.db")
    with monkeypatch.context() as patched:
        old_store(patched, 4)
        conn = store.connect(db)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == 4
            with pytest.raises(sqlite3.IntegrityError):
                conn.execute("INSERT INTO picks (path, key, how, at) "
                             "VALUES ('/h/x.md', 'lead', 'taken', 'now')")
            before = snapshot(conn)
        finally:
            conn.close()
    assert [how for (_, *_, how, _) in before["picks"]] == ["given", "shown"]

    conn = store.connect(db)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == len(store.STEPS)
        assert snapshot(conn) == before
        assert conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'index' "
                            "AND name = 'picks_key_at'").fetchone() is not None
        store.add_pick(conn, "/work/one/handoffs/h2.md", "seat:lead", "taken")
        assert store.picked(conn, "seat:lead")[0] == "/work/one/handoffs/h2.md"
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO picks (path, key, how, at) "
                         "VALUES ('/h/x.md', 'lead', 'seen', 'now')")
    finally:
        conn.close()


def test_a_version_5_log_moves_forward_keeping_every_row_with_no_declaration(
        tmp_path, monkeypatch):
    db = version_1(tmp_path / "launcher.db")
    with monkeypatch.context() as patched:
        old_store(patched, 5)
        conn = store.connect(db)
        try:
            before = snapshot(conn)
        finally:
            conn.close()
    conn = store.connect(db)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == len(store.STEPS)
        assert snapshot(conn) == before
        assert {r[0] for r in conn.execute("SELECT declaration FROM launches")} == {None}
        assert conn.execute("SELECT count(*) FROM declarations").fetchone()[0] == 0
    finally:
        conn.close()


def test_a_newer_store_than_this_launchers_is_refused(tmp_path):
    db = tmp_path / "launcher.db"
    store.connect(db).close()
    conn = sqlite3.connect(db)
    conn.execute(f"PRAGMA user_version = {len(store.STEPS) + 1}")
    conn.close()
    with pytest.raises(core_store.StoreTooNew):
        store.connect(db)


def test_a_version_6_log_moves_to_13_keeping_every_row_with_an_empty_queue(
        tmp_path, monkeypatch):
    db = version_1(tmp_path / "launcher.db")
    with monkeypatch.context() as patched:
        old_store(patched, 6)
        conn = store.connect(db)
        try:
            before = snapshot(conn)
        finally:
            conn.close()
    conn = store.connect(db)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 18
        assert snapshot(conn) == before
        for table in ("queue_jobs", "queue_events"):
            assert conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0
    finally:
        conn.close()


# -- the steps to versions 11, 12 and 13 ----------------------------------------------------


def _version_10(db: Path, monkeypatch) -> dict:
    """A version 10 log holding launches and the rows that reference them."""
    with monkeypatch.context() as patched:
        old_store(patched, 10)
        conn = store.connect(db)
        try:
            launch(conn, "r1")
            launch(conn, "gone", session_id="gone-0000-4000-8000-000000000000")
            conn.execute("DELETE FROM session_ids WHERE request_id = 'gone'")
            conn.execute("DELETE FROM launches WHERE request_id = 'gone'")
            launch(conn, "r2", relaunch_of="r1", fork_of="r1-0000-4000-8000-000000000000",
                   child_of="parent-s", child="sub")
            run(conn, "r1")
            store.learn_session(conn, "r2", "r2-cleared", source="clear")
            assert conn.execute("PRAGMA user_version").fetchone()[0] == 10
            return {t: rows(conn, t) for t in ("launches", "session_ids", "runs")}
        finally:
            conn.close()


def test_a_version_10_log_moves_to_13_with_every_row_and_reference_kept(
        tmp_path, monkeypatch):
    db = tmp_path / "launcher.db"
    before = _version_10(db, monkeypatch)
    conn = store.connect(db)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 18 == len(store.STEPS)
        after = {t: rows(conn, t) for t in before}
        assert [row[:-1] for row in after.pop("launches")] == before.pop("launches")
        assert after == before
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        indexes = {name for (name,) in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'index' "
            "AND tbl_name = 'launches' AND sql IS NOT NULL")}
        assert indexes == {"launches_session_id", "launches_created_at",
                           "launches_relaunch_of", "launches_resume_of", "launches_fork_of",
                           "launches_child_of"}
        made = store.insert(conn, request_id="r3", by="someone", harness="claude",
                            target="acp", cwd="/work", values={}, argv=["host"], env={},
                            posture="operator").row
        assert (made.target, made.session_id) == ("acp", None)
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO session_ids (session_id, request_id, source, seen_at)"
                         " VALUES ('s', 'nobody', 'acp', '2026-12-17T00:00:00Z')")
    finally:
        conn.close()


def test_a_version_11_log_gives_existing_bases_and_demands_the_empty_model(
        tmp_path, monkeypatch):
    db = tmp_path / "launcher.db"
    with monkeypatch.context() as patched:
        old_store(patched, 11)
        conn = store.connect(db)
        try:
            conn.execute(
                "INSERT INTO queue_bases (entry, work, common_dir, generation, oid, "
                "inputs_digest, rows_digest, cause, state, job_id, started_at) VALUES "
                "('c1', 'check', '/repo/.git', 'g', 'o', 'i', 'r', 'first', 'ready', "
                "'base-ready', ?)", (at(),))
            conn.execute(
                "INSERT INTO queue_base_demand (entry, work, common_dir, cause, job_id, "
                "notify, at) VALUES ('c1', 'check', '/repo/.git', 'expiry', 'asker', "
                "'lead', ?)", (at(1),))
            assert conn.execute("PRAGMA user_version").fetchone()[0] == 11
        finally:
            conn.close()

    conn = store.connect(db)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 18 == len(store.STEPS)
        [base] = conn.execute(
            "SELECT entry, work, common_dir, model, base_file, state, job_id "
            "FROM queue_bases")
        assert base == ("c1", "check", "/repo/.git", "", "", "ready", "base-ready")
        [demand] = conn.execute(
            "SELECT entry, work, common_dir, model, base_file, cause, job_id, notify "
            "FROM queue_base_demand")
        assert demand == ("c1", "check", "/repo/.git", "", "", "expiry", "asker", "lead")
        assert [b.key for b in queue_store.bases(
            conn, ("c1", "check", "/repo/.git", "", ""))] == [
                ("c1", "check", "/repo/.git", "", "")]
        assert [d.key for d in queue_store.demands(conn)] == [
            ("c1", "check", "/repo/.git", "", "")]
    finally:
        conn.close()


def test_a_failed_step_leaves_foreign_keys_on_and_the_version_where_it_was(
        tmp_path, monkeypatch):
    db = tmp_path / "launcher.db"
    before = _version_10(db, monkeypatch)

    def fails(_conn):
        raise RuntimeError("step failed")

    with monkeypatch.context() as patched:
        patched.setattr(store, "STEPS", store.STEPS[:10] + (fails,))
        conn = core_store.connect(db)
        try:
            with pytest.raises(RuntimeError, match="step failed"):
                store._migrate(conn)
            assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
            assert conn.execute("PRAGMA user_version").fetchone()[0] == 10
            assert {t: rows(conn, t) for t in before} == before
        finally:
            conn.close()


def test_a_step_that_breaks_a_reference_is_refused(tmp_path, monkeypatch):
    db = tmp_path / "launcher.db"
    _version_10(db, monkeypatch)
    breaks = "DELETE FROM launches WHERE request_id = 'r1'"
    with monkeypatch.context() as patched:
        patched.setattr(store, "STEPS", store.STEPS[:10] + (breaks,))
        with pytest.raises(core_store.StoreError, match="broken reference"):
            store.connect(db)


# -- the step to version 13 ----------------------------------------------------------------


def test_a_version_11_log_moves_through_12_to_13_keeping_each_ask(
        tmp_path, monkeypatch):
    db = tmp_path / "launcher.db"
    with monkeypatch.context() as patched:
        old_store(patched, 11)
        conn = store.connect(db)
        try:
            conn.execute("INSERT INTO queue_base_demand (entry, work, common_dir, cause, "
                         "job_id, notify, at) VALUES ('c1', 'build', '/repo/.git', "
                         "'expiry', 'j1', 'lead', ?)", (at(),))
        finally:
            conn.close()
    conn = store.connect(db)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 18 == len(store.STEPS)
        own = ("c1", "build", "/repo/.git", "", "")
        [ask] = queue_store.demands(conn)
        assert (ask.key, ask.cause, ask.job_id, ask.notify, ask.at) == (
            own, "expiry", "j1", "lead", at())
        # An ask for a named base is kept beside the table's own, and dropped alone.
        named = (*own[:4], "sha")
        queue_store.demand(conn, named, "first")
        assert {d.key for d in queue_store.demands(conn)} == {own, named}
        queue_store.drop_demand(conn, named)
        assert [d.key for d in queue_store.demands(conn)] == [own]
    finally:
        conn.close()
    with monkeypatch.context() as patched:
        old_store(patched, 11)
        with pytest.raises(core_store.StoreTooNew):
            store.connect(db)


def test_a_version_12_log_moves_to_13_keeping_models_and_older_launchers_refuse_13(
        tmp_path, monkeypatch):
    db = tmp_path / "launcher.db"
    with monkeypatch.context() as patched:
        old_store(patched, 12)
        conn = store.connect(db)
        try:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == 12
            assert "base_file" not in [
                r[1] for r in conn.execute("PRAGMA table_info(queue_bases)")]
            assert "base_file" not in [
                r[1] for r in conn.execute("PRAGMA table_info(queue_base_demand)")]
            conn.execute(
                "INSERT INTO queue_bases (entry, work, common_dir, model, generation, oid, "
                "inputs_digest, rows_digest, cause, state, job_id, started_at) VALUES "
                "('c1', 'check', '/repo/.git', 'opus', 'g1', 'o', 'i', 'r', 'first', "
                "'ready', 'base-opus', ?)", (at(),))
            conn.execute(
                "INSERT INTO queue_bases (entry, work, common_dir, model, generation, oid, "
                "inputs_digest, rows_digest, cause, state, job_id, started_at) VALUES "
                "('c1', 'check', '/repo/.git', '', 'g0', 'o', 'i', 'r', 'first', "
                "'failed', 'base-plain', ?)", (at(1),))
            conn.execute(
                "INSERT INTO queue_base_demand (entry, work, common_dir, model, cause, "
                "job_id, notify, at) VALUES ('c1', 'check', '/repo/.git', 'opus', "
                "'expiry', 'j-opus', 'lead', ?)", (at(2),))
            conn.execute(
                "INSERT INTO queue_base_demand (entry, work, common_dir, model, cause, "
                "job_id, notify, at) VALUES ('c1', 'check', '/repo/.git', 'sonnet', "
                "'first', 'j-sonnet', 'lead', ?)", (at(3),))
        finally:
            conn.close()

    conn = store.connect(db)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 18 == len(store.STEPS)
        opus_own = ("c1", "check", "/repo/.git", "opus", "")
        plain_own = ("c1", "check", "/repo/.git", "", "")
        sonnet_own = ("c1", "check", "/repo/.git", "sonnet", "")
        [kept_opus] = queue_store.bases(conn, opus_own)
        assert (kept_opus.model, kept_opus.base_file, kept_opus.state, kept_opus.job_id) == (
            "opus", "", "ready", "base-opus")
        [kept_plain] = queue_store.bases(conn, plain_own)
        assert (kept_plain.model, kept_plain.base_file, kept_plain.state) == (
            "", "", "failed")
        assert queue_store.bases(conn, (*opus_own[:4], "sha")) == []
        assert queue_store.bases(conn, sonnet_own) == []
        assert [(d.key, d.cause, d.job_id) for d in queue_store.demands(conn)] == [
            (opus_own, "expiry", "j-opus"),
            (sonnet_own, "first", "j-sonnet"),
        ]
        opus_named = (*opus_own[:4], "sha")
        queue_store.demand(conn, opus_named, "first")
        assert {d.key for d in queue_store.demands(conn)} == {
            opus_own, sonnet_own, opus_named}
        queue_store.drop_demand(conn, opus_named)
        assert [d.key for d in queue_store.demands(conn)] == [opus_own, sonnet_own]
    finally:
        conn.close()

    with monkeypatch.context() as patched:
        old_store(patched, 12)
        with pytest.raises(core_store.StoreTooNew):
            store.connect(db)
