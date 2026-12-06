"""Mixed-root import into the canonical account-aware stores."""

import json
import sqlite3

import moxi.store
from moxi_sessions.api import Request
from moxi_usage import accounts, migrations, readings, store

from conftest import write_config


def account_config(tmp_path):
    ultra = tmp_path / "ultra"
    maximum = tmp_path / "max"
    codex = tmp_path / "codex"
    write_config(
        f'[[usage_account]]\nid = "ultra"\nname = "Ultra"\nharness = "claude"\n'
        f'home = {json.dumps(str(ultra))}\ndefault = true\n'
        f'[[usage_account]]\nid = "max"\nname = "Max"\nharness = "claude"\n'
        f'home = {json.dumps(str(maximum))}\n'
        f'[[usage_account]]\nid = "codex-main"\nname = "Codex"\nharness = "codex"\n'
        f'home = {json.dumps(str(codex))}\ndefault = true\n')
    return ultra / "projects", maximum / "projects", codex / "sessions"


def add_source_file(conn, path, *, lane, harness, session, output):
    touched = set()
    with moxi.store.transaction(conn):
        file_id = store.upsert_file(
            conn, lane=lane, path=str(path), touched=touched, harness=harness,
            rank=0, kind="main", session_id=session, read_at=1.0, cursor="done",
            marks_read=1, prompts_read=1)
        request = Request(harness=harness, request_id=f"{lane}-{output}",
                          output_tokens=output)
        store.upsert_requests(conn, file_id,
                              [store.request_row(request, lane=lane, path=str(path))],
                              touched=touched)
        store.claim(conn, touched)


def source_readings(path):
    conn = moxi.store.connect(path)
    moxi.store.migrate(conn, readings.STEPS)
    return conn


def test_mixed_roots_files_requests_and_readings_import_once(tmp_path):
    ultra, maximum, codex = account_config(tmp_path)
    source_index = tmp_path / "split-index.db"
    conn = store.open_index(path=source_index)
    add_source_file(conn, ultra / "p" / "same.jsonl", lane="claude", harness="claude",
                    session="same", output=10)
    add_source_file(conn, maximum / "p" / "same.jsonl", lane="claude-backup",
                    harness="claude", session="same", output=20)
    add_source_file(conn, codex / "2026" / "rollout.jsonl", lane="codex", harness="codex",
                    session="thread", output=30)
    conn.close()

    source_limits = tmp_path / "split-readings.db"
    conn = source_readings(source_limits)
    conn.execute(
        "INSERT INTO readings (harness, limit_id, window_minutes, slot, used_percent, "
        "resets_at, observed_at, source, session_id, plan_type, extra, seen_at, "
        "source_root, usage_account_id, plan_epoch_id) "
        "VALUES ('claude', 'plan', 300, 'five_hour', 10, 200, 100, "
        "'session-usage', 'same', NULL, NULL, NULL, NULL, NULL, NULL)")
    conn.execute(
        "INSERT INTO readings (harness, limit_id, window_minutes, slot, used_percent, "
        "resets_at, observed_at, source, session_id, plan_type, extra, seen_at, "
        "source_root, usage_account_id, plan_epoch_id) "
        "VALUES ('codex', 'codex', 300, 'primary', 20, 200, 101, "
        "'app-server', NULL, 'pro', NULL, NULL, NULL, NULL, NULL)")
    conn.commit()
    conn.close()

    result = migrations.import_stores(index_source=source_index,
                                      readings_source=source_limits)
    assert (result.files, result.requests, result.readings,
            result.unattributed_readings) == (3, 3, 2, 1)
    target = store.open_index()
    try:
        owned = {(row["session_id"], row["usage_account_id"], row["source_root"])
                 for row in store.files(target)}
        assert ("same", "ultra", accounts.normalize(ultra)) in owned
        assert ("same", "max", accounts.normalize(maximum)) in owned
        assert ("thread", "codex-main", accounts.normalize(codex)) in owned
        assert target.execute("SELECT count(*) FROM requests").fetchone()[0] == 3
    finally:
        target.close()
    target = readings.open_store()
    try:
        rows = target.execute(
            "SELECT harness, usage_account_id, source_root FROM readings "
            "ORDER BY harness").fetchall()
        assert rows[0] == ("claude", None, None)
        assert rows[1] == ("codex", "codex-main", accounts.normalize(codex))
    finally:
        target.close()

    again = migrations.import_stores(index_source=source_index,
                                     readings_source=source_limits)
    assert again.files == 0 and again.readings == 0
    assert again.duplicate_files == 3 and again.duplicate_readings == 2


def test_a_reading_with_a_carried_root_uses_only_that_root(tmp_path):
    ultra, maximum, _ = account_config(tmp_path)
    source_limits = tmp_path / "readings.db"
    conn = source_readings(source_limits)
    conn.execute(
        "INSERT INTO readings (harness, limit_id, window_minutes, slot, used_percent, "
        "resets_at, observed_at, source, source_root) "
        "VALUES ('claude', 'plan', 300, 'five_hour', 10, 200, 100, "
        "'session-usage', ?)", (str(maximum),))
    conn.commit()
    conn.close()
    result = migrations.import_stores(readings_source=source_limits)
    assert result.readings == 1 and result.unattributed_readings == 0
    conn = readings.open_store()
    try:
        assert conn.execute(
            "SELECT usage_account_id, source_root FROM readings").fetchone() == (
                "max", accounts.normalize(maximum))
    finally:
        conn.close()


def test_skill_loads_follow_their_file_and_read_version(tmp_path):
    ultra, _, _ = account_config(tmp_path)
    source_index = tmp_path / "split-index.db"
    path = ultra / "p" / "session.jsonl"
    conn = store.open_index(path=source_index)
    touched = set()
    with moxi.store.transaction(conn):
        file_id = store.upsert_file(
            conn, lane="claude", path=str(path), touched=touched, harness="claude",
            rank=0, kind="main", session_id="session", read_at=1.0, cursor="done",
            marks_read=1, prompts_read=1, carried_read=1, loads_read=1)
        load = store.LoadRow(
            key=store.load_key("claude", "load-1", lane="claude", path=str(path)),
            load_id="load-1", harness="claude", name="review",
            skill_dir="/work/skills/review", via="skill", why=None, copy=0, final=1,
            turn="turn-1", agent=None, at=2.0, ok=1)
        store.upsert_loads(conn, file_id, [load], touched=touched)
        store.claim(conn, touched)
    conn.close()

    result = migrations.import_stores(index_source=source_index)

    assert result.files == 1
    target = store.open_index()
    try:
        assert target.execute("SELECT loads_read FROM files").fetchone()[0] == 1
        assert tuple(target.execute(
            "SELECT id, name, dir, via, turn, at, ok, won FROM loads"
        ).fetchone()) == ("load-1", "review", "/work/skills/review", "skill",
                          "turn-1", 2.0, 1, 1)
    finally:
        target.close()
