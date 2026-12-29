"""The launch log: its schema, the insert and a repeated request, state writes that only go
forward in every order, session ids and the resolver, the log read and picks."""

from __future__ import annotations

import itertools
import json
import os
import sqlite3
import stat
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from moxi import store as core_store
from moxi.paths import Layout

from moxi_launcher import store

CLAUDE_ID = "0b6f4a52-6a1d-4d0e-9a51-0c7f6a3d2e11"
OWNER_TABLE = "_moxi_store_owner"


@pytest.fixture
def conn(tmp_path):
    conn = store.connect(tmp_path / "launcher.db")
    yield conn
    conn.close()


def claude(conn, request_id="r1", session_id=CLAUDE_ID, **overrides):
    args = {"request_id": request_id, "by": "someone", "harness": "claude",
            "target": "slot", "cwd": "/work", "values": {"model": "opus", "effort": "high"},
            "argv": ["claude", "Brief from launcher", "--session-id", session_id],
            "env": {"MOXI_LAUNCHER_REQUEST": request_id}, "posture": "operator",
            "session_id": session_id, "preset_kind": "seat", "preset_name": "lead"}
    args.update(overrides)
    return store.insert(conn, **args)


def test_ended_counts_own_ids_once_and_excludes_sessions_that_run_again(conn, monkeypatch):
    from moxi_launcher import live

    monkeypatch.setattr(live, "alive_now", lambda: lambda row: row.pid == 42)
    midnight = store.parse_time("2026-01-02T00:00:00-06:00")
    before = store.stamp(midnight - timedelta(microseconds=1))

    def after(seconds):
        return store.stamp(midnight + timedelta(seconds=seconds))

    def end(request, *, seconds=0, kind="ended", session=None):
        at = after(seconds)
        store.set_state(conn, request, "started", at=at)
        store.add_event(conn, kind, request_id=request, session_id=session, at=at)
        return at

    claude(conn, "overnight", "past-midnight", at=before)
    exact = end("overnight")
    claude(conn, "original-run", "resumed", at=before)
    end("original-run", seconds=1)
    claude(conn, "first-resume", "resumed", resume_of="original-run", at=after(2))
    end("first-resume", seconds=60)
    claude(conn, "second-resume", "resumed", resume_of="first-resume", at=after(61))
    latest = end("second-resume", seconds=120)

    claude(conn, "cleared", "original", at=before)
    store.learn_session(conn, "cleared", "cleared-id", "clear")
    end("cleared", seconds=20, session="original")
    cleared = end("cleared", seconds=30, session="cleared-id")

    claude(conn, "no-session", None, harness="codex", at=before)
    end("no-session", seconds=40, session="event-only")
    claude(conn, "lost", "found-gone", at=before)
    gone = end("lost", seconds=10, kind="gone")

    claude(conn, "earlier", "came-back", at=before)
    end("earlier", seconds=50)
    # A resumed launch can hold a session as an alias rather than its own id.
    claude(conn, "running", "another-id", resume_of="earlier", at=after(121))
    assert store.learn_session(conn, "running", "came-back", "resume", at=after(121))
    store.set_state(conn, "running", "started", pid=42, at=after(121))

    claude(conn, "yesterday", "outside", at=before)
    store.add_event(conn, "ended", request_id="yesterday", at=before)

    count, items = store.ended_sessions(conn, since=midnight)
    assert count == 4
    assert [(row.request_id, row.session_id, at) for row, at in items] == [
        ("second-resume", "resumed", latest),
        ("cleared", "original", cleared),
        ("lost", "found-gone", gone),
        ("overnight", "past-midnight", exact),
    ]
    _, items = store.ended_sessions(conn, since=store.parse_time(before))
    assert items[-1][0].session_id == "outside"


def test_ended_counts_beyond_the_item_limit(conn):
    midnight = store.parse_time("2026-01-02T00:00:00Z")
    for n in range(105):
        at = store.stamp(midnight + timedelta(seconds=n))
        claude(conn, f"request-{n}", f"session-{n}", at=at)
        store.add_event(conn, "ended", request_id=f"request-{n}", at=at)
    count, items = store.ended_sessions(conn, since=midnight)
    assert count == 105
    assert [row.session_id for row, _ in items] == [f"session-{n}" for n in range(104, 4, -1)]


def codex(conn, request_id="c1", **overrides):
    args = {"request_id": request_id, "by": "someone", "harness": "codex",
            "target": "terminal", "cwd": "/work", "values": {"sandbox": "workspace-write"},
            "argv": ["moxi-turns-codex-host", "--cwd", "/work"],
            "env": {"MOXI_LAUNCHER_REQUEST": request_id}, "posture": "go"}
    args.update(overrides)
    return store.insert(conn, **args)


def old_store(patched, version):
    """Make `store` the launcher of schema `version`: its steps, and its launch columns
    from the title's step back."""
    patched.setattr(store, "STEPS", store.STEPS[:version])
    if version < 18:
        columns = tuple(c for c in store.COLUMNS if c != "title")
        patched.setattr(store, "COLUMNS", columns)
        patched.setattr(store, "_SELECT", "SELECT " + ", ".join(columns) + " FROM launches")


def count(conn, table):
    return conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


# -- schema ------------------------------------------------------------------------------


def test_a_new_store_is_at_the_newest_version_in_wal_and_private(tmp_path):
    db = tmp_path / "state" / "launcher.db"
    conn = store.connect(db)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 18
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        tables = {name for (name,) in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert tables - {OWNER_TABLE} == {
            "launches", "session_ids", "events", "picks", "runs", "run_events",
            "pending_compacts", "warm_holds", "exits", "park_entries", "declarations",
            "queue_jobs", "queue_events", "queue_bases", "queue_base_demand",
            "sqlite_sequence"}
        indexes = {name for (name,) in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'index' AND sql IS NOT NULL")}
        assert len(indexes) == 27
    finally:
        conn.close()
    if os.name == "posix":
        assert stat.S_IMODE(db.stat().st_mode) == 0o600


def test_the_launches_columns_are_the_ones_part_two_reads(conn):
    columns = [row[1] for row in conn.execute("PRAGMA table_info(launches)")]
    assert columns == list(store.COLUMNS)
    assert columns[0] == "request_id" and columns[-7:] == [
        "base_env_json", "fork_of", "declaration", "child_of", "child", "lifetime", "title"]


def test_opening_again_runs_no_step(tmp_path):
    db = tmp_path / "launcher.db"
    store.connect(db).close()
    conn = store.connect(db)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 18
    finally:
        conn.close()


def test_a_store_from_a_newer_launcher_is_refused(tmp_path):
    db = tmp_path / "launcher.db"
    store.connect(db).close()
    conn = sqlite3.connect(db)
    conn.execute(f"PRAGMA user_version = {len(store.STEPS) + 1}")
    conn.close()
    with pytest.raises(core_store.StoreTooNew) as caught:
        store.connect(db)
    assert caught.value.exit_code == 3


def test_a_log_at_its_version_is_given_to_the_cores_claim_at_each_open(tmp_path,
                                                                     monkeypatch):
    # The core's `migrate` at the current version is its claim: an installed launcher
    # takes the log, and writes it once (the core's own tests hold that).
    db = tmp_path / "launcher.db"
    store.connect(db).close()
    seen = []
    real = core_store.migrate

    def migrate(conn, steps):
        seen.append((conn.execute("PRAGMA user_version").fetchone()[0], tuple(steps)))
        return real(conn, steps)
    monkeypatch.setattr(core_store, "migrate", migrate)
    for create in (True, False):
        store.connect(db, create=create).close()
    assert seen == [(len(store.STEPS), store.STEPS)] * 2


def test_a_log_this_code_may_not_upgrade_is_refused_and_left_as_it_was(tmp_path,
                                                                       monkeypatch):
    db = tmp_path / "launcher.db"
    with monkeypatch.context() as patched:
        patched.setattr(store, "STEPS", store.STEPS[:-1])
        store.connect(db).close()
    refused = core_store.StoreUpgradeRefused(str(db), len(store.STEPS) - 1,
                                             len(store.STEPS), SimpleNamespace(kind="loose"),
                                             None)

    def refusing(conn, steps):
        raise refused
    monkeypatch.setattr(core_store, "migrate", refusing)
    for create in (True, False):
        with pytest.raises(core_store.StoreUpgradeRefused) as caught:
            store.connect(db, create=create)
        assert caught.value is refused and caught.value.exit_code == 3
    check_conn = sqlite3.connect(db)
    try:
        assert check_conn.execute("PRAGMA user_version").fetchone()[0] == \
            len(store.STEPS) - 1
    finally:
        check_conn.close()


def test_an_empty_file_is_not_a_store_to_a_connect_that_may_not_create(tmp_path):
    db = tmp_path / "launcher.db"
    db.touch()
    with pytest.raises(core_store.StoreError, match="holds no launch log yet") as caught:
        store.connect(db, create=False)
    assert not isinstance(caught.value, core_store.StoreTooNew)
    assert db.stat().st_size == 0

    conn = store.connect(db)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == len(store.STEPS)
    finally:
        conn.close()
    store.connect(db, create=False).close()


def test_an_older_store_is_still_moved_forward_by_a_connect_that_may_not_create(
        tmp_path, monkeypatch):
    db = tmp_path / "launcher.db"
    with monkeypatch.context() as patched:
        old_store(patched, 1)
        store.connect(db).close()
    conn = store.connect(db, create=False)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == len(store.STEPS)
    finally:
        conn.close()


def test_the_readers_see_an_empty_file_as_no_launch_log(tmp_path):
    env = {**os.environ, "MOXI_LAUNCHER_HOME": str(tmp_path / "launcher")}
    db = store.path(env)
    assert tmp_path in db.parents
    db.parent.mkdir(parents=True)
    db.touch()
    with store.reading(env=env) as conn:
        assert conn is None
    assert store.log_lines(env=env) == []
    assert db.stat().st_size == 0


def test_the_default_path_is_the_declared_store():
    assert store.path() == Layout("launcher").state_dir() / "launcher.db"


# -- insert ------------------------------------------------------------------------------


def test_insert_writes_a_spawning_row_and_the_minted_id(conn):
    inserted = claude(conn, brief="do the thing", handoff_path="/h/2026-10-30-lead.md",
                      handoff_key="lead")
    assert inserted.new
    row = store.get(conn, "r1")
    assert row == inserted.row
    assert row.state == "spawning" and row.reason is None
    assert row.created_at == row.updated_at and row.created_at.endswith("Z")
    assert row.values == {"model": "opus", "effort": "high"}
    assert row.argv[:2] == ["claude", "Brief from launcher"]
    assert row.env == {"MOXI_LAUNCHER_REQUEST": "r1"}
    assert row.relaunch_of is None and row.resume_of is None and row.endpoint is None
    assert store.session_ids(conn, "r1") == [(CLAUDE_ID, "minted")]
    assert conn.execute("SELECT path, key, session_id, request_id, how FROM picks"
                        ).fetchall() == [("/h/2026-10-30-lead.md", "lead", CLAUDE_ID, "r1",
                                          "given")]


def test_insert_leaves_the_connection_at_normal_sync(conn):
    claude(conn)
    assert conn.execute("PRAGMA synchronous").fetchone()[0] == 1  # NORMAL


def test_insert_commits_the_row_at_full_sync(conn):
    # The row must be on disk before the spawn, so its commit runs at FULL; the
    # connection goes back to NORMAL only after.
    said: list[str] = []
    conn.set_trace_callback(lambda statement: said.append(" ".join(statement.split())))
    try:
        claude(conn)
    finally:
        conn.set_trace_callback(None)
    full = said.index("PRAGMA synchronous = FULL")
    normal = said.index("PRAGMA synchronous = NORMAL")
    insert = next(i for i, s in enumerate(said) if s.startswith("INSERT INTO launches"))
    commit = next(i for i, s in enumerate(said) if s.upper().startswith("COMMIT"))
    assert full < insert < commit < normal
    assert not any("synchronous" in s for s in said[full + 1:normal])


def test_a_codex_launch_has_no_session_id_yet(conn):
    codex(conn)
    assert store.get(conn, "c1").session_id is None
    assert count(conn, "session_ids") == 0


def test_a_handoff_with_no_key_writes_no_pick(conn):
    claude(conn, handoff_path="/h/x.md")
    assert store.get(conn, "r1").handoff_path == "/h/x.md"
    assert count(conn, "picks") == 0


def test_a_repeated_request_writes_nothing_and_returns_the_stored_row(conn):
    first = claude(conn, handoff_path="/h/x.md", handoff_key="lead")
    store.set_state(conn, "r1", "started", pid=4242)
    again = claude(conn, session_id="9d4f0c1e-0000-4000-8000-000000000001",
                   values={"model": "other"}, handoff_path="/h/y.md", handoff_key="lead")
    assert not again.new
    assert again.row.request_id == "r1"
    assert again.row.state == "started" and again.row.pid == 4242
    assert again.row.values == first.row.values
    assert count(conn, "launches") == 1
    assert store.session_ids(conn, "r1") == [(CLAUDE_ID, "minted")]
    assert count(conn, "picks") == 1


def test_a_claude_launch_needs_its_session_id(conn):
    with pytest.raises(ValueError):
        claude(conn, session_id=None)
    assert count(conn, "launches") == 0


@pytest.mark.parametrize("field, value", [("harness", "gemini"), ("target", "tmux"),
                                          ("preset_kind", "blank")])
def test_insert_refuses_a_name_it_does_not_know(conn, field, value):
    with pytest.raises(ValueError):
        claude(conn, **{field: value})
    assert count(conn, "launches") == 0


def test_a_session_id_another_launch_holds_is_refused(conn):
    claude(conn)
    with pytest.raises(store.SessionTaken) as caught:
        claude(conn, request_id="r2")
    assert caught.value.request_id == "r1" and caught.value.exit_code == 3
    assert count(conn, "launches") == 1


@pytest.mark.parametrize("field", ["brief", "values_json", "argv_json"])
def test_a_value_past_the_cap_is_refused_not_cut(conn, field):
    big = "x" * (store.CAP + 1)
    overrides = {"brief": {"brief": big}, "values_json": {"values": {"note": big}},
                 "argv_json": {"argv": ["claude", big]}}[field]
    with pytest.raises(store.TooLarge) as caught:
        claude(conn, **overrides)
    assert caught.value.field == field and caught.value.exit_code == 3
    assert count(conn, "launches") == 0 and count(conn, "session_ids") == 0


def test_a_brief_of_exactly_the_cap_is_kept_whole(conn):
    brief = "é" * (store.CAP // 2)
    claude(conn, brief=brief)
    assert store.get(conn, "r1").brief == brief


def test_a_write_lock_held_past_the_timeout_is_busy(tmp_path):
    db = tmp_path / "launcher.db"
    holder_conn = store.connect(db)
    waiter_conn = store.connect(db, timeout=0.05)
    try:
        holder_conn.execute("BEGIN IMMEDIATE")
        with pytest.raises(store.Busy) as caught:
            claude(waiter_conn)
        assert caught.value.exit_code == 75
        holder_conn.execute("ROLLBACK")
        assert count(waiter_conn, "launches") == 0
        assert not waiter_conn.in_transaction
    finally:
        holder_conn.close()
        waiter_conn.close()


# -- forward-only state writes ---------------------------------------------------------

RANK = {state: index for index, state in enumerate(store.STATES)}
ENDS = {"first-sent", "failed"}

#: The state writes a launch makes, as each step names them.
STEP_WRITES = [
    ("started", ("spawning",)),                      # the start went through
    ("failed", ("spawning", "started")),              # the start failed
    ("ready", ("spawning", "started")),              # the ready recorder
    ("sending", ("spawning", "started", "ready")),   # the sender's claim
    ("first-sent", ("sending",)),                    # the first turn started
    ("failed", ("sending",)),                         # the first turn failed
    ("failed", ("spawning", "started", "ready")),    # not ready in time
]


def moves_forward(before, after):
    if before in ENDS:
        return after == before
    return after == before or after in ENDS or RANK[after] > RANK[before]


def test_every_order_of_the_steps_writes_only_forward(conn):
    for number, order in enumerate(itertools.permutations(STEP_WRITES)):
        request_id = f"p{number}"
        codex(conn, request_id=request_id)
        state = "spawning"
        for new, leaving in order:
            moved = store.set_state(conn, request_id, new, leaving=leaving, reason=new)
            after = store.get(conn, request_id).state
            assert moved == (state in leaving), (order, new, state)
            assert after == (new if moved else state)
            assert moves_forward(state, after), (order, state, after)
            state = after


def test_every_order_of_the_plain_writes_writes_only_forward(conn):
    writes = list(store.LEAVES)
    for length in range(1, len(writes) + 1):
        for number, order in enumerate(itertools.permutations(writes, length)):
            request_id = f"q{length}-{number}"
            codex(conn, request_id=request_id)
            state = "spawning"
            for new in order:
                moved = store.set_state(conn, request_id, new)
                after = store.get(conn, request_id).state
                assert moved == (state in store.LEAVES[new])
                assert moves_forward(state, after), (order, state, after)
                state = after


def test_nothing_leaves_an_end(conn):
    codex(conn, request_id="a")
    codex(conn, request_id="b")
    store.set_state(conn, "a", "failed", reason="exited")
    store.set_state(conn, "b", "sending")
    store.set_state(conn, "b", "first-sent")
    for state in store.LEAVES:
        assert not store.set_state(conn, "a", state)
        assert not store.set_state(conn, "b", state)
    assert store.get(conn, "a").state == "failed"
    assert store.get(conn, "a").reason == "exited"
    assert store.get(conn, "b").state == "first-sent"


def test_a_reason_goes_with_its_state(conn):
    codex(conn)
    assert store.set_state(conn, "c1", "failed", reason="no-ready",
                           leaving=("spawning", "started", "ready"))
    row = store.get(conn, "c1")
    assert (row.state, row.reason) == ("failed", "no-ready")
    assert row.updated_at >= row.created_at


def test_facts_are_written_whatever_the_state(conn):
    claude(conn)
    store.set_state(conn, "r1", "failed", reason="exited")
    assert not store.set_state(conn, "r1", "started", pid=99, pid_started=1.5,
                               pane_id="%3", slot="2")
    row = store.get(conn, "r1")
    assert (row.state, row.pid, row.pid_started, row.pane_id, row.slot) == \
        ("failed", 99, 1.5, "%3", "2")
    assert store.set_facts(conn, "r1", pid=100)
    assert store.get(conn, "r1").pid == 100


def test_a_write_to_a_missing_row_changes_nothing(conn):
    assert not store.set_state(conn, "nobody", "started")
    assert not store.set_facts(conn, "nobody", pid=1)
    assert count(conn, "launches") == 0


def test_a_state_write_may_not_name_a_backward_move(conn):
    codex(conn)
    with pytest.raises(ValueError):
        store.set_state(conn, "c1", "started", leaving=("ready",))
    with pytest.raises(ValueError):
        store.set_state(conn, "c1", "spawning")
    with pytest.raises(ValueError):
        store.set_facts(conn, "c1", endpoint="me")
    assert store.get(conn, "c1").state == "spawning"


# -- session ids and the resolver --------------------------------------------------------


def test_a_claude_launch_resolves_by_its_minted_id(conn):
    claude(conn)
    row = store.resolve(conn, CLAUDE_ID)
    assert row.request_id == "r1"
    assert row.session_id == CLAUDE_ID and row.newest_session_id == CLAUDE_ID


def test_a_pi_launch_needs_its_minted_id_and_resolves_by_it(conn):
    with pytest.raises(ValueError, match="a pi launch needs the session id minted"):
        claude(conn, harness="pi", session_id=None)
    claude(conn, harness="pi", argv=["pi", "--session-id", CLAUDE_ID])
    row = store.resolve(conn, CLAUDE_ID)
    assert row.request_id == "r1" and row.harness == "pi"
    assert store.session_ids(conn, "r1") == [(CLAUDE_ID, "minted")]


def test_a_cleared_session_resolves_from_either_id_to_the_newest(conn):
    claude(conn, at="2026-10-30T10:00:00.000000Z")
    assert store.learn_session(conn, "r1", CLAUDE_ID, "startup") is False
    assert store.learn_session(conn, "r1", "after-clear", "clear",
                               at="2026-10-30T11:00:00.000000Z")
    assert store.learn_session(conn, "r1", "after-compact", "compact",
                               at="2026-10-30T12:00:00.000000Z")
    for sid in (CLAUDE_ID, "after-clear", "after-compact"):
        row = store.resolve(conn, sid)
        assert row.request_id == "r1"
        assert row.session_id == CLAUDE_ID
        assert row.newest_session_id == "after-compact"
    assert store.session_ids(conn, "r1") == [(CLAUDE_ID, "minted"), ("after-clear", "clear"),
                                            ("after-compact", "compact")]


def test_a_codex_launch_resolves_only_once_its_id_is_learned(conn):
    codex(conn)
    assert store.resolve(conn, "thread-1") is None
    assert store.learn_session(conn, "c1", "thread-1", "sender")
    assert store.get(conn, "c1").session_id == "thread-1"
    assert store.learn_session(conn, "c1", "thread-2", "clear")
    assert store.get(conn, "c1").session_id == "thread-1"
    assert store.resolve(conn, "thread-1").newest_session_id == "thread-2"


def test_learning_an_id_leaves_the_state(conn):
    codex(conn)
    store.set_state(conn, "c1", "failed", reason="exited")
    assert store.learn_session(conn, "c1", "thread-1", "startup")
    row = store.get(conn, "c1")
    assert (row.state, row.session_id) == ("failed", "thread-1")


def test_an_id_held_by_another_launch_stays_with_it(conn):
    claude(conn)
    codex(conn)
    assert not store.learn_session(conn, "c1", CLAUDE_ID, "startup")
    assert store.resolve(conn, CLAUDE_ID).request_id == "r1"
    # The other launch's column is left empty too, so nothing reads it as c1's.
    assert store.get(conn, "c1").session_id is None
    assert store.session_ids(conn, "c1") == []
    # A Codex thread first learned by one launch is not taken by another.
    codex(conn, request_id="c2")
    assert store.learn_session(conn, "c1", "thread-1", "startup")
    assert not store.learn_session(conn, "c2", "thread-1", "startup")
    assert store.get(conn, "c2").session_id is None
    assert store.resolve(conn, "thread-1").request_id == "c1"


def test_learning_for_a_missing_launch_or_an_unknown_source(conn):
    assert not store.learn_session(conn, "nobody", "x", "startup")
    codex(conn)
    with pytest.raises(ValueError):
        store.learn_session(conn, "c1", "x", "guess")


def test_an_unknown_id_resolves_to_nothing(conn):
    claude(conn)
    assert store.resolve(conn, "not-there") is None


# -- events --------------------------------------------------------------------------------


def test_events_are_kept_in_order_with_their_detail(conn):
    claude(conn)
    first = store.add_event(conn, "screen", {"screen": "trust", "outcome": "answered"},
                            request_id="r1", at="2026-10-30T10:00:01.000000Z")
    second = store.add_event(conn, "gone", request_id="r1", session_id=CLAUDE_ID,
                             at="2026-10-30T10:00:02.000000Z")
    got = store.events(conn, "r1")
    assert [e.id for e in got] == [first, second]
    assert got[0].detail == {"screen": "trust", "outcome": "answered"}
    assert got[1].kind == "gone" and got[1].session_id == CLAUDE_ID and got[1].detail == {}


def test_last_event_is_the_newest_of_its_kind_on_the_launch(conn):
    claude(conn)
    claude(conn, request_id="r2", session_id="1c7a5b63-7b2e-4e1f-8b62-1d8a7b4e3f22")
    assert store.last_event(conn, "r1", "cover") is None
    store.add_event(conn, "cover", {"n": 1}, request_id="r1", at="2026-10-30T10:00:01.000000Z")
    tied = store.add_event(conn, "cover", {"n": 2}, request_id="r1",
                           at="2026-10-30T10:00:02.000000Z")
    store.add_event(conn, "cover", {"n": 0}, request_id="r1", at="2026-10-30T10:00:00.000000Z")
    store.add_event(conn, "other", {"n": 3}, request_id="r1", at="2026-10-30T10:00:09.000000Z")
    store.add_event(conn, "cover", {"n": 4}, request_id="r2", at="2026-10-30T10:00:09.000000Z")
    got = store.last_event(conn, "r1", "cover")
    assert got.id == tied and got.detail == {"n": 2} and got.kind == "cover"
    assert got.at == "2026-10-30T10:00:02.000000Z" and got.request_id == "r1"
    again = store.add_event(conn, "cover", {"n": 5}, request_id="r1",
                            at="2026-10-30T10:00:02.000000Z")
    assert store.last_event(conn, "r1", "cover").id == again


def test_last_event_is_one_query_on_the_launch_and_time_index(conn):
    ran = []
    conn.set_trace_callback(ran.append)
    try:
        store.last_event(conn, "r1", "cover")
    finally:
        conn.set_trace_callback(None)
    [sql] = ran
    plan = " ".join(r[-1] for r in conn.execute(f"EXPLAIN QUERY PLAN {sql}"))
    assert "events_request_at" in plan


# -- picks ---------------------------------------------------------------------------------


def test_a_given_handoff_counts_unless_its_launch_failed(conn):
    claude(conn, request_id="ok", session_id="s-ok", handoff_path="/h/a.md",
           handoff_key="lead", at="2026-10-30T10:00:00.000000Z")
    claude(conn, request_id="bad", session_id="s-bad", handoff_path="/h/b.md",
           handoff_key="lead", at="2026-10-30T11:00:00.000000Z")
    assert store.picked(conn, "lead") == ["/h/b.md", "/h/a.md"]
    store.set_state(conn, "bad", "failed", reason="refused")
    assert store.picked(conn, "lead") == ["/h/a.md"]
    store.set_state(conn, "ok", "started")
    assert store.picked(conn, "lead") == ["/h/a.md"]


def test_a_shown_handoff_counts_whatever_the_launch(conn):
    claude(conn, request_id="r1")
    store.add_pick(conn, "/h/c.md", "lead", "shown", session_id=CLAUDE_ID, request_id="r1")
    store.set_state(conn, "r1", "failed", reason="exited")
    assert store.picked(conn, "lead") == ["/h/c.md"]
    assert store.picked(conn, "other") == []
    with pytest.raises(ValueError):
        store.add_pick(conn, "/h/c.md", "lead", "seen")


# -- the log -------------------------------------------------------------------------------


def three(conn):
    for number, hour in enumerate((10, 11, 12)):
        codex(conn, request_id=f"c{number}", at=f"2026-10-30T{hour}:00:00.000000Z")


def test_the_log_is_newest_first_and_pages_by_time(conn):
    three(conn)
    assert [r.request_id for r in store.log(conn)] == ["c2", "c1", "c0"]
    assert [r.request_id for r in store.log(conn, limit=2)] == ["c2", "c1"]
    page = store.log(conn, limit=2)
    assert [r.request_id for r in store.log(conn, before=page[-1].created_at)] == ["c0"]


def test_a_before_time_in_another_spelling_means_the_same_moment(conn):
    three(conn)
    assert [r.request_id for r in store.log(conn, before="2026-10-30T12:00:00Z")] == \
        ["c1", "c0"]
    assert [r.request_id for r in store.log(conn, before="2026-10-30T13:00:00+01:00")] == \
        ["c1", "c0"]
    assert [r.request_id for r in store.log(conn, before="2026-10-31")] == ["c2", "c1", "c0"]
    with pytest.raises(ValueError):
        store.log(conn, before="yesterday")


def test_log_json_expands_the_json_columns_and_marks_stale_rows(tmp_path):
    db = tmp_path / "launcher.db"
    conn = store.connect(db)
    made = datetime(2026, 10, 30, 10, 0, tzinfo=timezone.utc)
    try:
        codex(conn, request_id="old", at=store.stamp(made))
        codex(conn, request_id="done", at=store.stamp(made + timedelta(seconds=1)))
        store.set_state(conn, "done", "started")
        codex(conn, request_id="fresh", at=store.stamp(made + timedelta(seconds=170)))
    finally:
        conn.close()
    lines = store.log_lines(db=db, stale_after=180,
                            when=made + timedelta(seconds=200))
    rows = [json.loads(line) for line in lines]
    assert [r["request_id"] for r in rows] == ["fresh", "done", "old"]
    assert [r["stale"] for r in rows] == [False, False, True]
    assert rows[0]["values_json"] == {"sandbox": "workspace-write"}
    assert rows[0]["argv_json"] == ["moxi-turns-codex-host", "--cwd", "/work"]
    assert rows[0]["env_json"] == {"MOXI_LAUNCHER_REQUEST": "fresh"}
    assert set(rows[0]) == set(store.COLUMNS) | {"stale", "end"}
    assert all("\n" not in line for line in lines)


def test_log_json_on_a_store_not_made_yet_is_empty_and_makes_nothing(tmp_path):
    db = tmp_path / "state" / "launcher.db"
    assert store.log_lines(db=db, stale_after=180) == []
    assert not db.exists()


def test_a_row_reads_stale_only_while_under_way():
    made = datetime(2026, 10, 30, tzinfo=timezone.utc)
    later = made + timedelta(seconds=181)
    base = dict.fromkeys(store.COLUMNS)
    base.update(created_at=store.stamp(made))
    for state in store.STATES:
        row = store.LaunchRow(**{**base, "state": state})
        assert row.stale(180, later) == (state in ("spawning", "sending"))
        assert not row.stale(180, made + timedelta(seconds=179))


def test_the_stale_bound_is_the_ready_and_first_waits():
    assert store.stale_after_s() == 60 + 120
    assert store.stale_after_s({"ready.wait_s": 5, "first.wait_s": 7}) == 12


# -- places ------------------------------------------------------------------------------


def placed(conn, request_id, hour, minute=0, **overrides):
    """A launch `operator` made at `hour`:`minute` of one day."""
    at = f"2026-10-30T{hour:02d}:{minute:02d}:00.000000Z"
    codex(conn, request_id=request_id, at=at, **{"by": "operator", **overrides})
    return at


def test_places_are_the_newest_launch_of_each_project_and_dir(conn):
    placed(conn, "a", 9, cwd="/work/one")
    placed(conn, "b", 10, cwd="/src/proj-a", project_key="proj-a")
    two = placed(conn, "c", 11, cwd="/work/one")
    inner = placed(conn, "d", 12, cwd="/src/proj-a/docs", project_key="proj-a")
    assert store.places(conn, "operator") == [
        store.Place("proj-a", "/src/proj-a/docs", inner),
        store.Place(None, "/work/one", two)]


def test_a_project_and_its_dir_launched_without_it_are_two_places(conn):
    bare = placed(conn, "a", 9, cwd="/src/proj-a")
    keyed = placed(conn, "b", 10, cwd="/src/proj-a", project_key="proj-a")
    assert store.places(conn, "operator") == [
        store.Place("proj-a", "/src/proj-a", keyed), store.Place(None, "/src/proj-a", bare)]


def test_places_leave_out_what_the_actor_would_not_launch_again(conn):
    kept = placed(conn, "kept", 9, cwd="/work/kept")
    placed(conn, "failed", 10, cwd="/work/failed")
    store.set_state(conn, "failed", "failed", reason="exited")
    placed(conn, "relaunch", 11, cwd="/work/relaunch", relaunch_of="kept")
    placed(conn, "resume", 12, cwd="/work/resume", resume_of="kept", session_id="thread-1")
    placed(conn, "other", 13, cwd="/work/other", by="alice")
    placed(conn, "scratch", 14, cwd="/tmp/scratch-1",
           values={"sandbox": "workspace-write", "scratch": True})
    assert store.places(conn, "operator") == [store.Place(None, "/work/kept", kept)]
    assert [p.cwd for p in store.places(conn, "alice")] == ["/work/other"]
    assert store.places(conn, "bob") == []


def test_a_place_whose_newest_launch_failed_is_its_newest_launch_that_counts(conn):
    good = placed(conn, "good", 9, cwd="/work/one")
    placed(conn, "bad", 10, cwd="/work/one")
    store.set_state(conn, "bad", "failed", reason="exited")
    assert store.places(conn, "operator") == [store.Place(None, "/work/one", good)]


def test_places_stop_at_five_and_at_the_limit_asked(conn):
    for number in range(7):
        placed(conn, f"r{number}", 9 + number, cwd=f"/work/{number}")
    assert [p.cwd for p in store.places(conn, "operator")] == [
        f"/work/{number}" for number in (6, 5, 4, 3, 2)]
    assert [p.cwd for p in store.places(conn, "operator", limit=2)] == ["/work/6", "/work/5"]


def test_a_place_older_than_the_rows_read_is_not_given(conn, monkeypatch):
    placed(conn, "old", 9, cwd="/work/old")
    placed(conn, "mid", 10, cwd="/work/new")
    placed(conn, "new", 11, cwd="/work/new")
    monkeypatch.setattr(store, "PLACES_SCAN", 2)
    assert [p.cwd for p in store.places(conn, "operator")] == ["/work/new"]


def test_a_version_14_log_moves_to_15_keeping_every_declaration_and_its_answer(tmp_path,
                                                                             monkeypatch):
    db = tmp_path / "launcher.db"
    with monkeypatch.context() as patched:
        old_store(patched, 14)
        old_conn = store.connect(db)
        try:
            assert old_conn.execute("PRAGMA user_version").fetchone()[0] == 14
            columns = [r[1] for r in old_conn.execute("PRAGMA table_info(declarations)")]
            assert "allow_module" not in columns and "allow_change" in columns
            rows = [("d-lead", "lead", None, None), ("d-asked", "one-off", "asked", None),
                    ("d-change", "change", "allowed", '[["on"]]'),
                    ("d-used", "one-off", "allowed", None)]
            for n, (rid, kind, state, steps) in enumerate(rows):
                values = {"declaration_id": rid, "actor": "someone",
                          "created_at": store.stamp(datetime(2026, 12, 1, 10, n,
                                                             tzinfo=timezone.utc)),
                          "name": f"seat-{n}", "seat": 1, "new": 0, "owner": "none",
                          "kind": kind, "allow": state, "allow_words": "yes, fine",
                          "allow_change": steps}
                old_conn.execute(f"INSERT INTO declarations ({', '.join(values)}) "
                                 f"VALUES ({', '.join('?' * len(values))})",
                                 list(values.values()))
            old_conn.commit()
            with pytest.raises(sqlite3.IntegrityError):
                old_conn.execute("UPDATE declarations SET kind = 'request' "
                                 "WHERE declaration_id = 'd-lead'")
            assert store.use_declaration(old_conn, "d-used", "r-away")
            before = old_conn.execute("SELECT rowid, * FROM declarations ORDER BY rowid"
                                      ).fetchall()
        finally:
            old_conn.close()
    conn = store.connect(db)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 18 == len(store.STEPS)
        after = conn.execute("SELECT rowid, * FROM declarations ORDER BY rowid").fetchall()
        width = len(before[0])
        assert [tuple(row[:width]) for row in after] == [tuple(row) for row in before]
        assert all(set(row[width:]) == {None} for row in after)
        columns = [r[1] for r in conn.execute("PRAGMA table_info(declarations)")]
        assert columns[-7:] == ["allow_module", "allow_digest", "allow_question",
                                "allow_command", "allow_asker", "allow_shown",
                                "allow_parts"]
        assert store.get_declaration(conn, "d-change").allow_change == '[["on"]]'
        assert store.get_declaration(conn, "d-used").request_id == "r-away"
        assert not store.use_declaration(conn, "d-used", "r-again")
        assert store.use_declaration(conn, "d-asked", "r-new")
        made = store.add_declaration(
            conn, name="<browsers>", by="agent-a", owner="none", kind=store.REQUEST_KIND,
            seat=False, new=False, allow={"allow": "asked", "allow_module": "browsers",
                                          "allow_digest": "abc", "allow_question": "Open it?",
                                          "allow_command": '["moxi", "browsers", "open"]'})
        assert store.get_declaration(conn, made.declaration_id) == made
        assert {r[1] for r in conn.execute("PRAGMA index_list(declarations)")} >= \
            {"declarations_created_at"}
    finally:
        conn.close()


def test_a_version_13_log_moves_to_14_keeping_its_declarations_in_order(tmp_path,
                                                                        monkeypatch):
    db = tmp_path / "launcher.db"
    with monkeypatch.context() as patched:
        old_store(patched, 13)
        old_conn = store.connect(db)
        try:
            assert old_conn.execute("PRAGMA user_version").fetchone()[0] == 13
            columns = [r[1] for r in old_conn.execute("PRAGMA table_info(declarations)")]
            assert "allow" not in columns
            made = [SimpleNamespace(declaration_id=f"d{n:011d}") for n in range(4)]
            for n, row in enumerate(made):
                values = {"declaration_id": row.declaration_id, "actor": "someone",
                          "created_at": store.stamp(datetime(2026, 12, 1, 10, n,
                                                             tzinfo=timezone.utc)),
                          "name": f"seat-{n}", "seat": 1, "new": 0, "owner": "none",
                          "kind": "one-off" if n % 2 else "lead"}
                old_conn.execute(f"INSERT INTO declarations ({', '.join(values)}) "
                            f"VALUES ({', '.join('?' * len(values))})", list(values.values()))
            old_conn.commit()
            claude(old_conn, request_id="r-used", declaration=made[1].declaration_id)
            assert store.use_declaration(old_conn, made[3].declaration_id, "r-away")
            before = old_conn.execute("SELECT rowid, * FROM declarations ORDER BY rowid").fetchall()
        finally:
            old_conn.close()
    conn = store.connect(db)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 18
        after = conn.execute("SELECT rowid, * FROM declarations ORDER BY rowid").fetchall()
        width = len(before[0])
        assert [tuple(row[:width]) for row in after] == [tuple(row) for row in before]
        assert all(set(row[width:]) == {None} for row in after)
        columns = [r[1] for r in conn.execute("PRAGMA table_info(declarations)")]
        assert columns[-len(store.ALLOW_FIELDS):] == list(store.ALLOW_FIELDS)
        assert [d.declaration_id for d in store.declarations_log(conn)] == \
            [d.declaration_id for d in reversed(made)]
        used = store.get_declaration(conn, made[1].declaration_id)
        assert used.request_id == "r-used" and used.allow is None
        assert conn.execute("SELECT declaration FROM launches WHERE request_id = 'r-used'"
                            ).fetchone()[0] == made[1].declaration_id
        assert not store.use_declaration(conn, made[1].declaration_id, "r-again")
        assert not store.use_declaration(conn, made[3].declaration_id, "r-again")
        assert store.use_declaration(conn, made[0].declaration_id, "r-new")
        assert store.use_declaration(conn, made[2].declaration_id, "r-new-2")
        assert {r[1] for r in conn.execute("PRAGMA index_list(declarations)")} >= \
            {"declarations_created_at"}
    finally:
        conn.close()


def test_a_change_row_and_its_answer_are_kept(conn):
    row = store.add_declaration(conn, name="<allow list>", by="someone", owner="none",
                                kind=store.CHANGE_KIND, seat=False, new=False,
                                allow={"allow": "asked", "allow_change": '[["on"]]'})
    assert store.set_allow(conn, row.declaration_id, states=("asked",), allow="allowed",
                           allow_words="yes")
    assert not store.set_allow(conn, row.declaration_id, states=("asked",), allow="refused")
    found = store.get_declaration(conn, row.declaration_id)
    assert (found.kind, found.allow, found.allow_words, found.allow_change) == (
        "change", "allowed", "yes", '[["on"]]')
    assert store.DECLARE_KINDS == ("lead", "one-off")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE declarations SET allow = 'maybe' WHERE declaration_id = ?",
                     (row.declaration_id,))
    with pytest.raises(ValueError):
        store.add_declaration(conn, name="x", by="someone", owner="none", kind="one-off",
                              seat=False, new=False, allow={"not_allow": "x"})


def test_a_note_is_written_once_and_can_be_dropped(conn):
    assert store.note_once(conn, "allow-unread", "d1:7")
    assert not store.note_once(conn, "allow-unread", "d1:7")
    assert store.note_once(conn, "allow-unread", "d1:8")
    store.drop_note(conn, "allow-unread", "d1:7")
    assert store.note_once(conn, "allow-unread", "d1:7")


# -- titles --------------------------------------------------------------------------------


def test_a_version_17_log_moves_to_18_with_every_launch_kept_and_no_title(tmp_path,
                                                                        monkeypatch):
    db = tmp_path / "launcher.db"
    with monkeypatch.context() as patched:
        old_store(patched, 17)
        old_conn = store.connect(db)
        try:
            claude(old_conn)
            codex(old_conn)
            before = old_conn.execute("SELECT rowid, * FROM launches ORDER BY rowid"
                                      ).fetchall()
        finally:
            old_conn.close()
    conn = store.connect(db)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 18
        after = conn.execute("SELECT rowid, * FROM launches ORDER BY rowid").fetchall()
        assert [tuple(row[:-1]) for row in after] == [tuple(row) for row in before]
        assert [store.get(conn, rid).title for rid in ("r1", "c1")] == [None, None]
    finally:
        conn.close()


def test_a_title_is_kept_cleared_and_leaves_the_rest_of_the_row(conn):
    made = codex(conn).row
    kept = store.set_title(conn, "c1", "Fix the login page")
    assert kept.title == "Fix the login page"
    assert dataclass_without_title(kept) == dataclass_without_title(made)
    assert store.get(conn, "c1").title == "Fix the login page"
    assert store.set_title(conn, "c1", "").title is None
    store.set_title(conn, "c1", "again")
    assert store.set_title(conn, "c1", None).title is None


def test_a_title_for_no_launch_writes_nothing(conn):
    codex(conn)
    assert store.set_title(conn, "nope", "a title") is None
    assert store.get(conn, "c1").title is None


def dataclass_without_title(row):
    out = row.as_json()
    out.pop("title")
    return out


@pytest.mark.parametrize("how", ["resume_of", "relaunch_of"])
def test_a_resume_or_relaunch_of_the_same_session_keeps_its_title(conn, how):
    codex(conn)
    store.set_title(conn, "c1", "Fix the login page")
    assert codex(conn, "c2", **{how: "c1"}).row.title == "Fix the login page"
    assert store.get(conn, "c2").title == "Fix the login page"
    assert codex(conn, "c3", **{how: "c2"}).row.title == "Fix the login page"


def test_a_resume_of_a_fork_keeps_the_forks_title(conn):
    codex(conn, "f1", fork_of="s-copied")
    store.set_title(conn, "f1", "Try the other fix")
    assert codex(conn, "f2", resume_of="f1", fork_of="s-copied").row.title \
        == "Try the other fix"


@pytest.mark.parametrize("how", ["resume_of", "relaunch_of"])
def test_a_replay_with_a_different_fork_mark_starts_without_a_title(conn, how):
    codex(conn, "f1", fork_of="s-copied")
    store.set_title(conn, "f1", "Try the other fix")
    new = codex(conn, "f2", fork_of="s-other", **{how: "f1"}).row
    assert new.title is None


def test_a_relaunched_child_keeps_its_title(conn):
    codex(conn, "k1", child_of="s-parent", child="reviewer", lifetime="until-report")
    store.set_title(conn, "k1", "Review")
    assert codex(conn, "k2", relaunch_of="k1").row.title == "Review"
    assert codex(conn, "k3", resume_of="k1", child_of="s-parent",
                 child="reviewer").row.title == "Review"


def test_a_fresh_launch_fork_or_child_takes_no_title(conn):
    codex(conn)
    store.set_title(conn, "c1", "Fix the login page")
    assert codex(conn, "n1").row.title is None
    assert codex(conn, "n2", fork_of="s-of-c1").row.title is None
    assert codex(conn, "n3", resume_of="c1", child_of="s-of-c1",
                 child="helper").row.title is None
    assert store.get(conn, "n3").title is None
