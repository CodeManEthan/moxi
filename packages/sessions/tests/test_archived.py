"""The local index and the order in which it reports older sessions."""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import closing

from conftest import write_config
from moxi import store
from moxi.modules import load

from moxi_sessions import archived, lists

FIRST = archived.ArchiveKey("claude", "/first")
SECOND = archived.ArchiveKey("claude", "/second")
CODEX = archived.ArchiveKey("codex", "/codex")


def keep(conn, key, *records):
    assert archived.reserve_walk(conn, key, "test", 100)
    assert archived.write_batch(conn, key, "test", records, len(records), 100)
    archived.finish_walk(conn, key, "test")


def test_reads_do_not_make_a_store():
    assert archived.read_snapshot((FIRST,)) == archived.Snapshot((archived.ArchiveState(FIRST),))
    assert archived.read_archives((FIRST,)) == (archived.ArchiveState(FIRST),)
    assert not archived.sync_archives(())
    assert not archived.path().exists()


def test_old_store_is_rebuilt():
    with closing(store.connect(archived.path())) as conn:
        conn.execute("CREATE TABLE old (name TEXT)")
        conn.execute("PRAGMA user_version = 50")
    assert archived.read_snapshot((FIRST,)).rows == ()
    archived.sync_archives((FIRST,))
    with closing(sqlite3.connect(archived.path())) as conn:
        assert conn.execute("PRAGMA user_version").fetchone() == (archived.SCHEMA,)
        assert conn.execute("SELECT name FROM sqlite_master WHERE name = 'old'").fetchone() is None
    if os.name != "nt":
        assert archived.path().stat().st_mode & 0o777 == 0o600


def test_first_root_wins_even_offline_and_live_ids_win_over_all_archives():
    archived.sync_archives((FIRST, SECOND, CODEX))
    with closing(archived.connect()) as conn:
        keep(conn, FIRST, archived.FileRecord("first", "same", 100, 100, name="First"),
             archived.FileRecord("older-copy", "same", 100, 99, name="Older copy"))
        keep(conn, SECOND, archived.FileRecord("second", "same", 100, 200, name="Second"))
        keep(conn, CODEX,
             archived.FileRecord("rollout.zst", "zip", 100, 100, kind=archived.COMPRESSED),
             archived.FileRecord("rollout", "same", 100, 100, started=500),
             archived.FileRecord("child", "child", 100, 100, kind=archived.SPAWNED,
                                 parent_id="same"))
        assert archived.reserve_walk(conn, FIRST, "offline", 200)
        archived.finish_walk(conn, FIRST, "offline", reason="no answer")

    snapshot = archived.read_snapshot((FIRST, SECOND, CODEX))
    assert [(row.key, row.file.name, row.file.subagents) for row in snapshot.rows] == [
        (CODEX, None, 1), (FIRST, "First", None)]
    assert snapshot.archives[0].status(200) == ("offline", "no answer")
    assert snapshot.compressed == {("codex", "zip")}
    live = {("codex", "zip"), ("claude", "same")}
    snapshot = archived.read_snapshot((FIRST, SECOND, CODEX), live=live)
    assert tuple(row.key for row in snapshot.rows) == (CODEX,)
    assert not snapshot.compressed
    rows, states, held = lists.archived_rows((FIRST, SECOND, CODEX))
    assert held == {FIRST: 1, CODEX: 1}
    assert [(row["harness"], row["name"], row["subagents"]) for row in rows["rows"]] == [
        ("codex", None, 1), ("claude", "First", None)]
    assert states == snapshot.archives
    assert rows["compressed"] == 1
    assert lists.archived_rows((FIRST, SECOND), find="second")[0]["rows"] == []
    rows, _, held = lists.archived_rows((FIRST, SECOND, CODEX), live=live)
    assert held == {CODEX: 1}
    assert [row["harness"] for row in rows["rows"]] == ["codex"]
    assert rows["compressed"] == 0
    assert archived.sync_archives((SECOND, FIRST, CODEX))
    assert archived.read_snapshot((SECOND, FIRST)).rows[0].key == SECOND


def test_removed_archive_cannot_be_written_back_by_a_walk_it_started():
    archived.sync_archives((FIRST, SECOND))
    with closing(archived.connect()) as conn:
        record = archived.FileRecord("first", "same", 100, 100)
        keep(conn, FIRST, record)
        keep(conn, SECOND, record)
        assert archived.reserve_walk(conn, FIRST, "old", 101)
        assert archived.sync_archives((SECOND,))
        assert archived.read_snapshot((FIRST, SECOND)).rows[0].key == SECOND
        assert archived.sync_archives((FIRST, SECOND))
        assert not archived.write_batch(conn, FIRST, "old", (record,), 1, 102)
        archived.finish_walk(conn, FIRST, "old", reason="no answer")
        assert archived.read_archives((FIRST,)) == (archived.ArchiveState(FIRST),)
        assert archived.sync_archives(())
        assert not conn.execute("SELECT * FROM files").fetchall()


def test_reads_go_ahead_while_a_batch_is_uncommitted():
    archived.sync_archives((FIRST,))
    with closing(archived.connect()) as conn:
        record = archived.FileRecord("first", "same", 100, 100)
        keep(conn, FIRST, record)
        with store.transaction(conn):
            conn.execute("UPDATE files SET name = 'a new name'")
            assert archived.read_snapshot((FIRST,)).rows[0].file.name is None
        assert archived.read_snapshot((FIRST,)).rows[0].file.name == "a new name"


def test_older_rows_find_filter_and_page_from_the_store(monkeypatch):
    archived.sync_archives((FIRST, CODEX))
    with closing(archived.connect()) as conn:
        keep(conn, FIRST, *(
            archived.FileRecord(f"{index}.jsonl", f"session-{index:02}", 100, index,
                                last_at=100 + index, work_dir="/work/chart",
                                work_dir_exists=True)
            for index in range(32)
        ), archived.FileRecord("program.jsonl", "worker", 100, 100, last_at=500,
                               by_program=True))
        keep(conn, CODEX, archived.FileRecord("one.jsonl", "other", 100, 100, last_at=50,
                                               work_dir="/other/old-dir",
                                               not_downloaded=True, name="Custom name"))
    def forbidden(*args, **kwargs):
        raise AssertionError("a stored row must use its saved folder and name")

    def rows(**filters):
        return lists.archived_rows((FIRST, CODEX), **filters)[0]

    monkeypatch.setattr(lists, "_local_work_dir", forbidden)
    first = rows(harness="claude", find="CHART")
    assert (first["count"], first["oldest"], first["program"]) == (32, 100, {"count": 0})
    assert [row["session"] for row in first["rows"]] == [
        f"session-{index:02}" for index in range(31, 1, -1)]
    last = rows(before=first["before"], find="session-")
    assert [row["session"] for row in last["rows"]] == ["session-01", "session-00"]
    assert last["before"] is None
    assert rows(since=100, until=101)["count"] == 1
    assert rows(work_dir="/work/chart/")["count"] == 32
    assert rows(work_dir="/other/old-dir")["count"] == 0
    # Each folder counts the sessions of both kinds the filters leave, the program's too.
    assert lists.archived_rows((FIRST, CODEX))[2] == {FIRST: 33, CODEX: 1}
    assert lists.archived_rows((FIRST, CODEX), harness="codex")[2] == {CODEX: 1}
    assert lists.archived_rows((FIRST, CODEX), find="nothing-matches")[2] == {}
    assert rows(project="chart", projects={"/work/chart": "chart"})["count"] == 32
    assert rows(kind="program")["rows"][0]["session"] == "worker"
    assert rows(find="old-dir")["count"] == 1
    assert rows(find="CUSTOM")["count"] == 1
    prompt = rows(find="match", typed={("codex", "other"): (10, "match")})
    (row,) = prompt["rows"]
    assert row["typed"] == {"at": 10, "text": "match"}
    assert row["not_downloaded"] is True and row["held_in"] == "archive"


def test_page_cursor_uses_the_same_file_time_as_the_row():
    archived.sync_archives((FIRST,))
    first = archived.FileRecord("a.jsonl", "a", 100, 1_700_000_000_000_000_120)
    second = archived.FileRecord("b.jsonl", "b", 100, 1_700_000_000_000_000_000)
    with closing(archived.connect()) as conn:
        keep(conn, FIRST, first, second)

    def page(after=None):
        return archived.read_page((FIRST,), live=frozenset(), matches=lambda *_: True,
                                  program=False, after=after, limit=1)

    shown = page()
    assert shown.rows[0].file == first and shown.has_more
    cursor = (-round(first.at * 1_000_000_000), FIRST.harness, first.session_id)
    following = page(after=cursor)
    assert following.rows[0].file == second and not following.has_more


def test_walk_schedule_from_stored_times():
    assert archived.ArchiveState(FIRST, finished_at=20).due(19)
    assert not archived.ArchiveState(FIRST, finished_at=20).due(20)
    assert archived.ArchiveState(FIRST, finished_at=20).due(20 + archived.STALE_S)
    assert archived.ArchiveState(FIRST, finished_at=20).due(20, changed=True)
    assert not archived.ArchiveState(FIRST, failed_at=20).due(20)
    assert archived.ArchiveState(FIRST, failed_at=20).due(20 + archived.RETRY_S)
    active = archived.ArchiveState(FIRST, walk_id="active", progress_at=20)
    assert not active.due(21, changed=True)
    assert active.status(21) == ("reading", None)
    assert active.status(20 + archived.HUNG_S)[0] == "offline"
    assert active.due(20 + archived.HUNG_S)


def test_configured_order_leaves_out_live_roots_and_other_harnesses(own_config, tmp_path):
    live = str(tmp_path / "live")
    first = str(tmp_path / "first")
    second = str(tmp_path / "second")
    codex = str(tmp_path / "codex-old")
    write_config(own_config, f'[claude]\nprojects = {json.dumps(live)}\n'
                 f'archives = {json.dumps([live, first, second])}\n'
                 f'[codex]\narchives = {json.dumps([codex])}\n')
    assert archived.configured_archives() == (
        archived.ArchiveKey("claude", first), archived.ArchiveKey("claude", second),
        archived.ArchiveKey("codex", codex))


def test_purge_knows_the_index_is_a_rebuildable_sqlite_store():
    spec = load("sessions").stores["older-sessions"]
    assert spec["root"] == "state"
    assert spec["path"] == archived.path().name
    assert spec["kind"] == "sqlite"
    assert spec["rebuildable"]
