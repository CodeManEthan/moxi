"""The cited-session lookup a report's check asks memory for: it answers through the
index's indexes, and the schema step that adds the two it needs reaches an older
generation when memory next writes to it."""

import json
import sqlite3
import sys
import time

import pytest

from moxi_memory import index, references

pytestmark = pytest.mark.skipif(sys.platform == "win32",
                                reason="Windows: memory's index locks with fcntl, so memory doesn't run there")

LOOKUP_INDEXES = ("rows_by_session", "tails_by_session", "sources_by_session", "rows_by_agent")


class _Watched:
    """A connection that keeps each statement run through it, with its parameters."""

    def __init__(self, conn, seen):
        self._conn, self._seen = conn, seen

    def execute(self, sql, params=()):
        self._seen.append((sql, params))
        return self._conn.execute(sql, params)

    def __getattr__(self, name):
        return getattr(self._conn, name)


def _lookup(monkeypatch, session_id):
    """Resolve `session_id` and return what it found and the statements it ran."""
    seen = []
    real = index.open_read

    def watched(*args, **kwargs):
        reader = real(*args, **kwargs)
        reader.conn = _Watched(reader.conn, seen)
        return reader

    monkeypatch.setattr(index, "open_read", watched)
    found = references.SESSION.resolve(session_id, "/no/such")
    monkeypatch.setattr(index, "open_read", real)
    return found, seen


def _plan(sql, params):
    with index.open_read() as reader:
        return [row[3] for row in reader.conn.execute(f"EXPLAIN QUERY PLAN {sql}", params)]


def _scans(plan):
    """The plan's scans of the index's tables or their indexes. The lookup's own short
    lists of harness names may be scanned; they are not the index."""
    return [step for step in plan if step.split()[:2] in (
        ["SCAN", "rows"], ["SCAN", "tails"], ["SCAN", "sources"])]


def _indexes(conn):
    return {name for (name,) in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'index' AND sql IS NOT NULL")}


def _fill(conn, *, sessions=1, rows_each=1, pad_chars=0):
    """Store `sessions` main sessions of `rows_each` rows, each with a subagent row, a
    tail and a source; `pad_chars` lengthens each main row's text. Returns the last
    row's subagent id."""
    rows, tails, sources = [], [], []
    for s in range(sessions):
        session_id = f"sess-{s:06d}"
        for r in range(rows_each):
            rows.append((f"claude|{session_id}|{r}", "claude", session_id, None,
                         f"row {r} of {session_id} " + "x" * pad_chars, float(s)))
        rows.append((f"claude|{session_id}|agent", "claude", session_id,
                     f"agent-{s:06d}", f"a subagent of {session_id}", float(s)))
        tails.append((f"claude|{session_id}|tail", "claude", session_id, f"tail of {session_id}"))
        sources.append(("claude", f"src-{s:06d}", session_id))
    with conn:
        conn.executemany("INSERT INTO rows (key, harness, session_id, agent_id, kind, text, "
                         "time) VALUES (?, ?, ?, ?, 'user', ?, ?)", rows)
        conn.executemany("INSERT INTO tails (key, harness, session_id, text) "
                         "VALUES (?, ?, ?, ?)", tails)
        conn.executemany("INSERT INTO sources (harness, source, session_id) VALUES (?, ?, ?)",
                         sources)
    return f"agent-{sessions - 1:06d}"


def _generation_at(steps):
    """A generation made at the first `steps` schema steps, named by the pointer, as an
    older memory left it."""
    from moxi import files, store

    index.index_dir().mkdir(parents=True, exist_ok=True)
    with files.lock(index.lock_path(1), timeout_s=0):
        pass
    conn = store.connect(index.db_path(1), create=True)
    try:
        store.migrate(conn, index.SCHEMA[:steps])
        _fill(conn, sessions=3)
    finally:
        conn.close()
    files.atomic_write(index.pointer_path(), "index-1.db\n", mode=0o600)


def test_the_lookup_answers_through_the_indexes_and_scans_no_table(monkeypatch):
    with index.writer() as writer:
        conn = writer.connect()
        try:
            _fill(conn, sessions=3)
        finally:
            conn.close()
    found, seen = _lookup(monkeypatch, "agent-000002")
    assert found is True
    assert len(seen) == 1
    plan = _plan(*seen[0])
    assert _scans(plan) == [], plan
    for name in LOOKUP_INDEXES:
        assert any(name in step for step in plan), (name, plan)


def test_a_cited_id_in_the_last_row_answers_in_a_fraction_of_a_scan(monkeypatch):
    with index.writer() as writer:
        conn = writer.connect()
        try:
            last = _fill(conn, sessions=1000, rows_each=4, pad_chars=2000)
        finally:
            conn.close()
    found, seen = _lookup(monkeypatch, last)
    assert found is True

    def best(sql, params):
        times = []
        with index.open_read() as reader:
            for _ in range(5):
                started = time.perf_counter()
                assert reader.conn.execute(sql, params).fetchone() is not None
                times.append(time.perf_counter() - started)
        return min(times)

    lookup_s = best(*seen[0])
    scan_s = best("SELECT 1 FROM rows NOT INDEXED WHERE agent_id = ? LIMIT 1", (last,))
    assert lookup_s * 10 < scan_s, (lookup_s, scan_s)


def test_a_schema_three_generation_gains_the_lookup_indexes_when_memory_next_writes(
        monkeypatch):
    _generation_at(3)
    with index.open_read() as reader:
        assert index.schema_version(reader.conn) == 3
        assert not {"sources_by_session", "rows_by_agent"} & _indexes(reader.conn)
    # Until then the lookup still answers, its session branches through their indexes.
    for session_id in ("sess-000001", "agent-000001", "sess-missing"):
        found, seen = _lookup(monkeypatch, session_id)
        assert found is (session_id in ("sess-000001", "agent-000001"))
    plan = _plan(*seen[0])
    assert any("rows_by_session" in step for step in plan), plan
    assert any("tails_by_session" in step for step in plan), plan

    with index.writer() as writer:
        writer.connect().close()
    with index.open_read() as reader:
        assert index.schema_version(reader.conn) == len(index.SCHEMA) == 4
        assert index.meta_get(reader.conn, "schema") == "4"
        assert {"sources_by_session", "rows_by_agent"} <= _indexes(reader.conn)
    for session_id in ("sess-000002", "agent-000002"):
        assert references.SESSION.resolve(session_id, "/no/such") is True
    found, seen = _lookup(monkeypatch, "agent-000000")
    assert found is True
    assert _scans(_plan(*seen[0])) == []


def test_a_new_generation_has_the_lookup_indexes():
    with index.writer() as writer:
        n, conn = writer.new_generation()
        try:
            assert index.schema_version(conn) == len(index.SCHEMA)
            assert set(LOOKUP_INDEXES) <= _indexes(conn)
        finally:
            conn.close()


def test_the_schema_steps_make_the_lookup_indexes_on_a_fresh_connection():
    conn = sqlite3.connect(":memory:")
    for step in index.SCHEMA:
        conn.executescript(step)
    assert set(LOOKUP_INDEXES) <= _indexes(conn)


def test_a_session_imported_under_a_harness_memory_does_not_know_is_found(tmp_path, monkeypatch):
    from moxi_memory import export, importer, rows

    version = rows.redact_version()
    (tmp_path / export.SESSIONS_DIR).mkdir()
    (tmp_path / export.MANIFEST).write_text(json.dumps(
        {"format": export.FORMAT, "redact_version": version,
         "export_redact_version": version}))
    lines = [
        {"tier": 1, "key": "elsewhere|far-main|0", "harness": "elsewhere",
         "session_id": "far-main", "kind": "user", "text": "a row", "time": 1.0},
        {"tier": 2, "key": "elsewhere|far-tail|0", "harness": "elsewhere",
         "session_id": "far-tail", "text": "a tail", "time": 1.0},
        {"tier": 1, "key": "zz-later|far-other|0", "harness": "zz-later",
         "session_id": "far-other", "kind": "user", "text": "a row", "time": 1.0},
    ]
    (tmp_path / export.SESSIONS_DIR / "far.jsonl").write_text(
        "".join(json.dumps(line) + "\n" for line in lines))
    assert importer.import_export(tmp_path).ok

    for session_id in ("far-main", "far-tail", "far-other"):
        found, seen = _lookup(monkeypatch, session_id)
        assert found is True, session_id
    assert _lookup(monkeypatch, "far-missing")[0] is False
    assert _scans(_plan(*seen[0])) == []
