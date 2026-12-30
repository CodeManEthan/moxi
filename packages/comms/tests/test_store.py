"""comms.db: its tables, the one opener and its gate, and the read-only opener."""

from __future__ import annotations

import os
import re
import sqlite3
import threading
from pathlib import Path

import pytest
from moxi.store import transaction

from conftest import CHECKS_MODE_BITS
from moxi_comms import bindings, directory, module, paths, provision, ring, store
from moxi_comms import chat_address as address_mod
from moxi_comms.local_record import LocalRecord
from moxi_comms.store import schema

SRC = Path(__file__).resolve().parents[1] / "src" / "moxi_comms"
OWNER_TABLE = "_moxi_store_owner"

#: Each table of the store and its columns, in order.
COLUMNS = {
    "meta": ["key", "value"],
    "rooms": ["room_id", "name", "kind", "created_at"],
    "messages": ["id", "room_id", "author_id", "author_kind", "author_display", "content",
                 "timestamp", "interrupt", "expires_at", "withdrawn_at", "person"],
    "queue": ["name", "message_id", "queued_at", "held", "state", "binding_id",
              "digest_id", "digested_once"],
    "digests": ["id", "name", "binding_id", "opened_at", "ids", "text", "started_at",
                "ended_at", "outcome"],
    "cursors": ["name", "message_id", "updated_at"],
    "bindings": ["id", "qualified", "name", "scope", "tier", "adapter", "bound_at",
                 "released_at", "fenced", "kind"],
    "identities": ["name", "scope", "status", "kind", "created_at"],
    "operators": ["user_id", "name", "created_at", "token_hash"],
    "reserved": ["name", "module", "token_hash", "state", "reserved_at", "freed_at",
                 "note", "holder"],
    "dropped": ["message_id", "name", "reason", "at"],
    "principals": ["principal_id", "name"],
    "denied": ["principal_id", "channel_id"],
    "mcp_tokens": ["token_hash", "claim_key", "identity", "adapter", "binding_id",
                   "created_at", "revoked_at", "revoked_why"],
    "scoped": ["word", "module", "declared_by", "description", "token_hash", "state",
               "declared_at", "freed_at", "note"],
    "spans": ["id", "session_id", "qualified", "binding_id", "from_at", "until_at"],
    "grants": ["id", "name", "recipient", "word", "launch", "claimed", "revoked",
               "credential_hash", "claim_pid", "claim_started", "granted_at", "claimed_at",
               "revoked_at", "unclaimed_s"],
    "grant_posts": ["message_id", "grant_id", "invocation", "kind"],
    "expiry_notices": ["message_id", "expired_recipient", "source_author",
                       "source_sent_at", "expired_at", "state", "owner", "attempted_at",
                       "delivery", "reason", "resolved_at", "resolved_by"],
    "hands": ["id", "message_id", "name", "launch", "adapter", "binding_id", "queued_at",
              "sent_at", "told_at", "told_to", "ended_at", "ended", "ended_by", "refused",
              "withdrawn_at"],
    "reply_marks": ["message_id", "name", "interval_id", "recipients", "until_at",
                    "ended_at", "marked_at"],
    "kept_asks": ["message_id", "kept_by", "kept_at"],
}


def zero_two(*which):
    """Put comms 0.2's files (empty stand-ins) under their 0.2 names."""
    made = []
    for name in which:
        path = {"record": paths.record_db, "directory": paths.directory_db,
                "bindings": paths.bindings_db}[name]()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"")
        made.append(path)
    return made


def mark(target):
    conn = store.open_write(target)
    try:
        conn.execute("INSERT INTO meta(key, value) VALUES (?, '0.2')",
                     (schema.META_MIGRATED_FROM,))
    finally:
        conn.close()


# --------------------------------------------------------------------------- the tables

def test_a_new_store_has_every_table_at_the_current_version():
    conn = store.open_write()
    try:
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert tables - {OWNER_TABLE} == set(COLUMNS) == set(schema.TABLES)
        for table, columns in COLUMNS.items():
            assert [r[1] for r in conn.execute(f"PRAGMA table_info({table})")] == columns
        assert conn.execute("PRAGMA user_version").fetchone()[0] == len(schema.STEPS) == 13
        assert conn.execute("SELECT value FROM meta WHERE key = 'next_id'"
                            ).fetchone()[0] == str(2 ** 62)
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    finally:
        conn.close()
    assert store.path() == paths.state_dir() / "comms.db"
    if CHECKS_MODE_BITS:
        assert oct(os.stat(store.path()).st_mode & 0o777) == "0o600"


def test_a_version_one_store_renames_the_operators_kind_at_its_next_open():
    """Version 1 wrote the operator's messages as `user`. The next writer's open steps the
    store to version 2, which renames them `operator` and leaves every other row alone."""
    target = store.path()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(target)
    try:
        conn.executescript(schema.V1)
        conn.executemany(
            "INSERT INTO messages(id, room_id, author_id, author_kind, author_display, "
            "content, timestamp) VALUES (?, 'r', ?, ?, ?, 'x', 't')",
            [(1, "u-1", "user", "operator"), (2, "planner", "identity", "planner"),
             (3, "w-1", "webhook", "a hook")])
        conn.execute("PRAGMA user_version = 1")
        conn.commit()
    finally:
        conn.close()
    conn = store.open_write()
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 13
        assert conn.execute("SELECT id, author_kind FROM messages ORDER BY id").fetchall() \
            == [(1, "operator"), (2, "identity"), (3, "webhook")]
    finally:
        conn.close()


def test_a_version_two_store_gains_the_tool_tokens_table_at_its_next_open():
    """Version 3 adds `mcp_tokens`, empty, and leaves every older row as it was."""
    target = store.path()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(target)
    try:
        conn.executescript(schema.V1)
        conn.executescript(schema.V2)
        conn.execute("INSERT INTO bindings(qualified, name, scope, tier, adapter, "
                     "bound_at) VALUES ('planner@proj-a', 'planner', 'proj-a', 'chosen', "
                     "'codex', 't')")
        conn.execute("PRAGMA user_version = 2")
        conn.commit()
    finally:
        conn.close()
    conn = store.open_write()
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 13
        assert [r[1] for r in conn.execute("PRAGMA table_info(mcp_tokens)")] \
            == COLUMNS["mcp_tokens"]
        assert conn.execute("SELECT COUNT(*) FROM mcp_tokens").fetchone()[0] == 0
        assert conn.execute("SELECT qualified, released_at FROM bindings").fetchall() \
            == [("planner@proj-a", None)]
    finally:
        conn.close()


def test_a_version_three_store_says_who_holds_each_reserved_name_at_its_next_open():
    """Version 4 adds `reserved.holder`: every row a module's declaration wrote, active or
    in conflict, is a module's, and an unowned row an older comms kept has no holder."""
    target = store.path()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(target)
    try:
        for step in schema.STEPS[:3]:
            conn.executescript(step)
        conn.executemany("INSERT INTO reserved(name, module, token_hash, state, note) "
                         "VALUES (?, ?, ?, ?, ?)",
                         [("console", "launcher", "h", "active", None),
                          ("pager", None, None, "conflict", "two modules declare it"),
                          ("herald", None, None, "unowned", "kept")])
        conn.execute("PRAGMA user_version = 3")
        conn.commit()
    finally:
        conn.close()
    conn = store.open_write()
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 13
        assert conn.execute("SELECT name, module, state, holder FROM reserved "
                            "ORDER BY name").fetchall() == [
            ("console", "launcher", "active", "module"),
            ("herald", None, "unowned", None),
            ("pager", None, "conflict", "module")]
    finally:
        conn.close()


def test_a_version_seven_store_gains_pending_notices_for_existing_expiries():
    target = store.path()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(target)
    try:
        for step in schema.STEPS[:7]:
            conn.executescript(step)
        conn.execute("INSERT INTO messages(id, room_id, author_id, author_kind, "
                     "author_display, content, timestamp) VALUES "
                     "(7, 'r', 'sender', 'identity', 'sender', 'text', 'sent-at')")
        conn.executemany("INSERT INTO dropped(message_id, name, reason, at) "
                         "VALUES (7, ?, ?, ?)",
                         [("planner", "expired", "expired-at"),
                          ("reviewer", "withdrawn", "withdrawn-at")])
        conn.execute("PRAGMA user_version = 7")
        conn.commit()
    finally:
        conn.close()
    conn = store.open_write()
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 13
        assert [r[1] for r in conn.execute("PRAGMA table_info(expiry_notices)")] \
            == COLUMNS["expiry_notices"]
        assert conn.execute(
            "SELECT message_id, expired_recipient, source_author, source_sent_at, "
            "expired_at, state FROM expiry_notices").fetchall() == [
                (7, "planner", "sender", "sent-at", "expired-at", "pending")]
    finally:
        conn.close()


def test_a_version_eight_store_marks_its_existing_granted_posts_as_reports():
    target = store.path()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(target)
    try:
        for step in schema.STEPS[:8]:
            conn.executescript(step)
        conn.execute("INSERT INTO rooms(room_id, name, kind, created_at) "
                     "VALUES ('r', 'names', 'names', 't')")
        conn.execute("INSERT INTO messages(id, room_id, author_id, author_kind, "
                     "author_display, content, timestamp) VALUES "
                     "(7, 'r', 'sender', 'reserved', 'sender', 'text', 'sent-at')")
        conn.execute("INSERT INTO grants(id, name, recipient, word, launch, granted_at, "
                     "unclaimed_s) VALUES "
                     "('g', 'sender', 'recipient', 'subconscious', 'launch', 't', 60)")
        conn.execute("INSERT INTO grant_posts(message_id, grant_id, invocation) "
                     "VALUES (7, 'g', 'inv-1')")
        conn.execute("PRAGMA user_version = 8")
        conn.commit()
    finally:
        conn.close()
    conn = store.open_write()
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 13
        assert conn.execute("SELECT invocation, kind FROM grant_posts").fetchall() == [
            ("inv-1", "report")]
    finally:
        conn.close()


def test_a_version_nine_store_gains_an_empty_hands_table_and_keeps_its_rows():
    """Its waiting, handed and digest rows, and the digest, open at step 10 as they were."""
    target = store.path()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(target)
    try:
        for step in schema.STEPS[:9]:
            conn.executescript(step)
        conn.executemany("INSERT INTO queue(name, message_id, queued_at, state, "
                         "binding_id, digest_id) VALUES ('reviewer', ?, 't', ?, ?, ?)",
                         [(7, "waiting", None, None), (8, "handed", 3, None),
                          (9, "in_digest", 3, 1)])
        conn.execute("INSERT INTO digests(id, name, binding_id, opened_at, ids, text) "
                     "VALUES (1, 'reviewer', 3, 't', '[9]', '')")
        conn.execute("PRAGMA user_version = 9")
        conn.commit()
    finally:
        conn.close()
    conn = store.open_write()
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 13
        assert [r[1] for r in conn.execute("PRAGMA table_info(hands)")] == COLUMNS["hands"]
        assert conn.execute("SELECT COUNT(*) FROM hands").fetchone()[0] == 0
        assert conn.execute("SELECT name, message_id, state, binding_id, digest_id FROM "
                            "queue ORDER BY message_id").fetchall() == [
            ("reviewer", 7, "waiting", None, None), ("reviewer", 8, "handed", 3, None),
            ("reviewer", 9, "in_digest", 3, 1)]
        assert conn.execute("SELECT id, ids, ended_at FROM digests").fetchall() == [
            (1, "[9]", None)]
    finally:
        conn.close()


def test_a_version_ten_stores_messages_carry_no_person_mark():
    """Messages from before the mark, the operator's among them, open with none."""
    target = store.path()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(target)
    try:
        for step in schema.STEPS[:10]:
            conn.executescript(step)
        conn.execute("INSERT INTO messages(id, room_id, author_id, author_kind, "
                     "author_display, content, timestamp) VALUES "
                     "(7, 'r', '900001', 'operator', 'operator', 'approve amber fox', 't')")
        conn.execute("PRAGMA user_version = 10")
        conn.commit()
    finally:
        conn.close()
    conn = store.open_write()
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 13
        assert conn.execute("SELECT id, person FROM messages").fetchall() == [(7, 0)]
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("UPDATE messages SET person = 2 WHERE id = 7")
    finally:
        conn.close()


def test_a_name_holds_one_open_hand_of_a_message_and_one_per_launch():
    conn = store.open_write()
    hand = ("INSERT INTO hands(message_id, name, launch, adapter, queued_at, sent_at) "
            "VALUES (?, 'reviewer', ?, 'grok', 't', 't')")
    try:
        conn.execute(hand, (7, "launch-a"))
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(hand, (7, "launch-b"))
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(hand, (8, "launch-a"))
        conn.execute("UPDATE hands SET ended_at = 't', ended = 'seen' WHERE message_id = 7")
        conn.execute(hand, (7, "launch-a"))
        assert conn.execute("SELECT COUNT(*) FROM hands").fetchone()[0] == 2
    finally:
        conn.close()


@pytest.mark.parametrize("table, row", [
    ("queue", "INSERT INTO queue(name, message_id, queued_at, state) "
              "VALUES ('a', 1, 't', 'gone')"),
    ("bindings", "INSERT INTO bindings(qualified, name, scope, tier, adapter, bound_at, "
                 "kind) VALUES ('a', 'a', 'global', 'chosen', 'x', 't', 'other')"),
    ("reserved", "INSERT INTO reserved(name, state) VALUES ('console', 'held')"),
    ("reserved", "INSERT INTO reserved(name, state, holder) "
                 "VALUES ('ticker', 'active', 'service')"),
    ("dropped", "INSERT INTO dropped(message_id, name, reason, at) "
                "VALUES (1, 'a', 'lost', 't')"),
    ("expiry_notices", "INSERT INTO expiry_notices(message_id, expired_recipient, "
                       "expired_at, state) VALUES (1, 'a', 't', 'lost')"),
    ("hands", "INSERT INTO hands(message_id, name, launch, adapter, queued_at, sent_at, "
              "ended_at, ended) VALUES (1, 'a', 'k', 'grok', 't', 't', 't', 'lost')"),
    ("hands", "INSERT INTO hands(message_id, name, launch, adapter, queued_at, sent_at, "
              "ended_at) VALUES (1, 'a', 'k', 'grok', 't', 't', 't')"),
    ("mcp_tokens", "INSERT INTO mcp_tokens(token_hash, claim_key, identity, adapter, "
                   "created_at, revoked_at, revoked_why) "
                   "VALUES ('h', 'k', 'a', 'codex', 't', 't', 'expired')"),
    ("mcp_tokens", "INSERT INTO mcp_tokens(token_hash, claim_key, identity, adapter, "
                   "created_at, revoked_at) VALUES ('h', 'k', 'a', 'codex', 't', 't')"),
    ("messages", "INSERT INTO messages(id, room_id, author_id, author_kind, "
                 "author_display, content, timestamp, interrupt) "
                 "VALUES (1, 'r', 'a', 'identity', 'a', 'x', 't', 2)"),
])
def test_the_schema_refuses_a_value_outside_its_set(table, row):
    conn = store.open_write()
    try:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(row)
    finally:
        conn.close()


def test_a_send_shaped_write_lands_whole_or_not_at_all():
    """The message, the counter and one queue row per recipient share one transaction."""
    conn = store.open_write()

    def send(*, fail: bool):
        with transaction(conn):
            conn.execute("UPDATE meta SET value = value + 1 WHERE key = 'next_id'")
            mid = int(conn.execute("SELECT value FROM meta WHERE key = 'next_id'"
                                   ).fetchone()[0])
            conn.execute("INSERT INTO messages(id, room_id, author_id, author_kind, "
                         "author_display, content, timestamp, expires_at) "
                         "VALUES (?, 'r', 'a', 'identity', 'a', 'x', 't', 1900000000)",
                         (mid,))
            for name in ("planner", "reviewer"):
                conn.execute("INSERT INTO queue(name, message_id, queued_at, state, "
                             "binding_id) VALUES (?, ?, 't', 'handed', 7)", (name, mid))
                if fail:
                    raise RuntimeError("injected")

    try:
        with pytest.raises(RuntimeError):
            send(fail=True)
        assert conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM queue").fetchone()[0] == 0
        assert conn.execute("SELECT value FROM meta WHERE key = 'next_id'"
                            ).fetchone()[0] == str(2 ** 62)
        send(fail=False)
        assert conn.execute("SELECT COUNT(*) FROM queue WHERE state = 'handed'"
                            ).fetchone()[0] == 2
    finally:
        conn.close()


def test_the_record_and_the_dir_share_one_store(tmp_path):
    record = LocalRecord(poll_interval=0.02)
    try:
        made = provision.provision(record, paths.comms_db())
        conn = directory.connect(read_only=True)
        try:
            room = directory.room_by_name(conn, provision.NAMES)
            assert room["room_id"] == made.rooms[provision.NAMES]
            assert room["kind"] == "names"
            assert conn.execute("SELECT COUNT(*) FROM rooms").fetchone()[0] == 1
        finally:
            conn.close()
        assert record.path == paths.comms_db()
    finally:
        record.close()
    assert sorted(p.name for p in paths.state_dir().iterdir()
                  if p.suffix == ".db") == ["comms.db"]
    assert not paths.directory_db().exists() and not paths.bindings_db().exists()


def test_the_binding_history_is_kept_in_the_store():
    history = bindings.BindingHistory()
    assert history.open()
    try:
        row = history.bind(qualified="planner", name="planner", scope="global",
                           tier="chosen", adapter="claude-shim")
        history.release(row)
    finally:
        history.close()
    conn = bindings.connect(read_only=True)
    try:
        got = conn.execute("SELECT kind, released_at IS NOT NULL FROM bindings").fetchall()
    finally:
        conn.close()
    assert [tuple(r) for r in got] == [("session", 1)]


def test_comms_declares_its_stores():
    assert module.STORES["comms"] == {
        "root": "state", "path": "comms.db", "kind": "sqlite", "private": True,
        "retention": "keep", "rebuildable": False}
    assert set(module.STORES) == {"comms", "cards", "tokens", "codex", "opencode",
                                  "chat-activity", "chat-address", "chat-address-lock",
                                  "chat-addresses",
                                  "message-files", "ring", "wakes", "wakes-lock"}
    addresses = module.STORES["chat-addresses"]
    assert addresses == {"root": "state", "path": "chat-addresses", "kind": "dir",
                         "private": True, "retention": "keep", "rebuildable": False,
                         "lazy": True}
    for name in ("cards", "tokens", "codex", "opencode", "ring"):
        assert module.STORES[name]["kind"] == "dir" and module.STORES[name]["lazy"]
    address = module.STORES["chat-address"]
    assert (address["path"], address["kind"], address["private"], address["lazy"]) == (
        "chat-address.json", "file", True, True)
    lock = module.STORES["chat-address-lock"]
    assert (lock["path"], lock["kind"], lock["private"], lock["lazy"]) == (
        "chat-address.json.lock", "file", True, True)
    assert module.STORES["ring"]["path"] == ring.RING_DIR
    assert lock["path"] == address_mod.address_path(
        name="claude-app", names=("claude-app",)).name + ".lock"


# --------------------------------------------------------------------------- the gate

def test_with_no_0_2_files_the_opener_creates_then_reopens_the_store():
    assert not store.path().exists()
    store.open_write().close()
    assert store.state_of(store.path()) == store.UNMARKED
    conn = store.open_write()
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == len(schema.STEPS)
    finally:
        conn.close()
    assert (paths.state_dir() / store.MIGRATE_LOCK).exists()


@pytest.mark.parametrize("which", [("record",), ("directory",), ("bindings",),
                                   ("record", "directory", "bindings")])
def test_0_2_files_without_a_store_are_not_written_over(which):
    """An empty stand-in isn't a 0.2 database: the move refuses, and writes nothing."""
    made = zero_two(*which)
    with pytest.raises(store.StoreRefused) as e:
        store.open_write()
    assert e.value.path == made[0]
    assert "is empty" in str(e.value) and "nothing was moved" in str(e.value)
    assert not store.path().exists()
    assert all(p.read_bytes() == b"" for p in made)


def test_a_store_without_the_marker_beside_0_2_files_is_refused():
    store.open_write().close()
    before = store.path().read_bytes()
    made = zero_two("record", "directory")
    for opener in (store.open_write, directory.init, LocalRecord):
        with pytest.raises(store.StoreRefused) as e:
            opener()
        assert "wasn't made by moving them; nothing was written" in str(e.value)
        assert str(made[0]) in str(e.value)
    assert store.path().read_bytes() == before


def test_a_marked_store_beside_0_2_files_goes_to_the_finishing_step():
    mark(store.path())
    zero_two("bindings")
    with pytest.raises(store.StoreRefused, match="changed after they were moved"):
        store.open_write()


def test_a_marked_store_with_no_0_2_files_left_opens():
    mark(store.path())
    conn = store.open_write()
    conn.close()
    assert store.state_of(store.path()) == store.MARKED


def test_a_cursor_dir_with_no_store_beside_it_is_comms_0_2s():
    (paths.cursors_dir() / "local").mkdir(parents=True)
    assert store.zero_two_files() == [paths.cursors_dir()]


@pytest.mark.parametrize("marked", [False, True], ids=["fresh-store", "marked-store"])
def test_a_cursor_dir_an_earlier_build_left_beside_a_store_is_left_alone(marked):
    """An earlier build's adapters wrote cursor files after its store was made. No move
    fingerprinted the folder, so it isn't comms 0.2's: the gate opens the store, reads
    and renames nothing."""
    if marked:
        mark(store.path())
    else:
        store.open_write().close()
    cursor_dir = paths.cursors_dir() / "local"
    cursor_dir.mkdir(parents=True)
    (cursor_dir / "reviewer@proj-a.json").write_text('{"cursor": "1"}')
    assert store.zero_two_files() == []
    store.open_write().close()
    store.open_read().close()
    assert (cursor_dir / "reviewer@proj-a.json").exists()
    assert not (paths.cursors_dir().parent / "cursors.0.2-moved").exists()


def test_the_binding_history_does_not_open_a_store_the_gate_refuses():
    store.open_write().close()
    zero_two("directory")
    with pytest.raises(store.StoreRefused):
        bindings.BindingHistory().open()


def test_threads_of_one_process_queue_for_the_gate():
    errors, conns = [], []

    def opener():
        try:
            conns.append(store.open_write())
        except BaseException as exc:        # noqa: BLE001 - the test reports it
            errors.append(exc)

    threads = [threading.Thread(target=opener) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    for conn in conns:
        conn.close()
    assert errors == [] and len(conns) == 8


# --------------------------------------------------------------------------- readers

def test_the_reader_writes_nothing():
    store.open_write().close()
    conn = store.open_read()
    try:
        assert conn.execute("SELECT COUNT(*) FROM meta").fetchone()[0] == 1
        with pytest.raises(sqlite3.OperationalError):
            conn.execute("INSERT INTO meta(key, value) VALUES ('x', 'y')")
    finally:
        conn.close()


def test_the_reader_leaves_a_wal_its_writer_left_unflushed_as_it_is():
    # A writer that exited without checkpointing, as one stopped or crashed does.
    writer = store.open_write()
    target = paths.comms_db()
    writer.execute("PRAGMA wal_autocheckpoint = 0")
    with transaction(writer):
        writer.execute("INSERT INTO meta(key, value) VALUES ('left', 'in the wal')")
    writer.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE)
    writer.close()
    wal = target.with_name(target.name + "-wal")
    before, wal_before = target.read_bytes(), wal.read_bytes()
    assert wal_before

    conn = store.open_read()
    try:
        found = conn.execute("SELECT value FROM meta WHERE key = 'left'").fetchone()
    finally:
        conn.close()
    assert found == ("in the wal",)
    assert target.read_bytes() == before
    assert wal.read_bytes() == wal_before


def test_the_reader_of_a_missing_store_gets_sqlites_error():
    with pytest.raises(sqlite3.OperationalError):
        store.open_read()
    assert not store.path().exists()


def test_the_reader_waits_while_0_2_files_are_unmoved():
    store.open_write().close()
    zero_two("record")
    with pytest.raises(store.Unmoved) as e:
        store.open_read()
    assert e.value.exit_code == 75
    assert "aren't moved yet" in str(e.value)


def test_the_reader_reads_a_marked_store_beside_0_2_files():
    mark(store.path())
    zero_two("record")
    store.open_read().close()


def at_step(step: int) -> None:
    """Make comms.db by running only the schema's first `step` steps, and set its
    `user_version` to `step` (past `len(STEPS)` for a store a newer comms wrote)."""
    import moxi.store as moxi_store

    conn = moxi_store.connect(store.path())
    try:
        moxi_store.migrate(conn, schema.STEPS[:step])
        conn.execute(f"PRAGMA user_version = {step}")
    finally:
        conn.close()


def user_version() -> int:
    conn = sqlite3.connect(f"file:{store.path()}?mode=ro", uri=True)
    try:
        return conn.execute("PRAGMA user_version").fetchone()[0]
    finally:
        conn.close()


def test_the_reader_reads_a_store_at_any_step_unless_asked_to_check_it():
    at_step(len(schema.STEPS) - 1)
    store.open_read().close()
    with pytest.raises(store.StepMismatch) as older:
        store.open_read(check_step=True)
    assert user_version() == len(schema.STEPS) - 1
    steps = len(schema.STEPS)
    assert older.value.exit_code == 75 and f"step {steps - 1} of {steps}" in str(older.value)
    store.open_write().close()
    assert user_version() == len(schema.STEPS)
    store.open_read(check_step=True).close()


def test_the_step_check_refuses_a_store_a_newer_comms_wrote():
    at_step(len(schema.STEPS) + 1)
    with pytest.raises(store.StepMismatch) as newer:
        store.open_read(check_step=True)
    assert newer.value.exit_code == 3 and "newer comms" in str(newer.value)
    assert user_version() == len(schema.STEPS) + 1


# --------------------------------------------------------------------------- the rule

def test_only_the_store_package_calls_moxi_store_connect():
    """Every other comms module opens comms.db through `store.open_write` or
    `store.open_read`."""
    pattern = re.compile(r"moxi\.store\.connect|from moxi\.store import[^\n]*\bconnect\b"
                         r"|from moxi import[^\n]*\bstore\b|import moxi\.store\b"
                         r"|_store\.connect\(")
    found = []
    for path in SRC.rglob("*.py"):
        if (SRC / "store") in path.parents:
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if pattern.search(line):
                found.append(f"{path.relative_to(SRC)}:{number}: {line.strip()}")
    assert found == []
