"""The local backend: the things only a SQLite record can get wrong.

Everything the seam shares with the other backend is covered by the parametrised
suites (conftest's `BOTH_BACKENDS`). What is here is local-only: the id counter surviving a
trim, two PROCESSES writing without collision, N subscriptions each seeing each id once,
retention, the two reads the daemon does in bursts staying cheap on a full record, and the
daemon refusing a `--backend` flag that disagrees with the box.
"""

from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
import time

import pytest
from conftest import WINDOWS_ACL, FakeClock, wait_until, widen_to_everyone, write_config
from moxi_dev.testing import toml_string

from moxi import exit as moxi_exit
from moxi_comms import config, daemon as daemon_mod, record as record_mod, paths
from moxi_comms.record import Forbidden, RecordError
from moxi_comms.local_record import (
    ID_BASE,
    META_OPERATOR_TOKEN_HASH,
    LocalRecord,
    token_hash)
from moxi_comms.mock_record import MockRecord
from moxi_comms.pagereads import stamp


@pytest.fixture
def gw(tmp_path):
    """A record of its own, with the pump fast enough for a test to wait on it."""
    record = LocalRecord(tmp_path / "record.db", poll_interval=0.02)
    try:
        yield record
    finally:
        record.close()


def post(record, channel_id, text, username="planner"):
    return record.post_as_identity(username, channel_id, text)


def test_both_backends_expose_the_remaining_posting_contract():
    active = {"post_as_user", "post_as_identity", "history", "count_before", "get_message",
              "subscribe", "create_channel", "delete_channel", "register_principal"}
    retired = {"create_webhook", "resolve_secret", "execute_webhook", "webhook_channel"}
    for backend in (LocalRecord, MockRecord):
        assert all(callable(getattr(backend, name, None)) for name in active)
        assert all(not hasattr(backend, name) for name in retired)


# --------------------------------------------------------------------------- the file

def test_the_record_lives_in_state_beside_the_cursors_and_tokens():
    """STATE, per box, and not DATA."""
    assert paths.comms_db() == paths.cursors_dir().parent / "comms.db"
    assert paths.comms_db().parent == paths.tokens_dir().parent


def test_the_file_is_wal_with_its_pragmas(gw):
    conn = gw._conn()
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert conn.execute("PRAGMA synchronous").fetchone()[0] == 1        # NORMAL
    assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == 5000


POSIX = pytest.mark.skipif(sys.platform == "win32", reason="POSIX file modes")


@POSIX
def test_a_new_record_is_created_private(tmp_path):
    record = LocalRecord(tmp_path / "state" / "record.db")
    try:
        assert (tmp_path / "state" / "record.db").stat().st_mode & 0o777 == 0o600
    finally:
        record.close()


@POSIX
def test_a_record_in_a_shared_dir_opens_there_and_leaves_it_shared(tmp_path):
    shared = tmp_path / "shared"
    shared.mkdir()
    shared.chmod(0o775)
    record = LocalRecord(shared / "record.db")
    try:
        assert shared.stat().st_mode & 0o777 == 0o775
        assert (shared / "record.db").stat().st_mode & 0o777 == 0o600
    finally:
        record.close()


@POSIX
@pytest.mark.usefixtures("needs_symlinks")
def test_a_record_through_a_linked_dir_opens_and_leaves_the_link(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    real.chmod(0o755)
    link = tmp_path / "link"
    link.symlink_to(real)
    record = LocalRecord(link / "record.db")
    try:
        assert link.is_symlink()
        assert real.stat().st_mode & 0o777 == 0o755
        assert (real / "record.db").stat().st_mode & 0o777 == 0o600
    finally:
        record.close()


@POSIX
def test_a_missing_record_dir_is_made_private(tmp_path):
    record = LocalRecord(tmp_path / "state" / "comms" / "record.db")
    try:
        assert (tmp_path / "state").stat().st_mode & 0o777 == 0o700
        assert (tmp_path / "state" / "comms").stat().st_mode & 0o777 == 0o700
    finally:
        record.close()


@POSIX
def test_an_existing_record_keeps_its_mode_and_is_not_rewritten(tmp_path):
    """The record is reported, never changed: an existing file is opened as it is."""
    import sqlite3

    path = tmp_path / "record.db"
    first = LocalRecord(path)
    first.close()
    path.chmod(0o644)
    before = path.read_bytes()
    second = LocalRecord(path)
    try:
        second._conn().execute("SELECT 1")
        assert path.stat().st_mode & 0o777 == 0o644
        assert path.read_bytes() == before
    finally:
        second.close()
    with sqlite3.connect(path) as conn:
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"


# The twins of the POSIX-mode tests above, through the core's `is_private`: the owner and,
# on Windows, an access list of this user alone. A store the record creates is private on
# every system, and so is a folder it makes; a folder or store that is there already is
# opened as it is, on Windows its access list kept.

def test_a_new_record_is_created_private_on_every_system(tmp_path):
    from moxi import files

    record = LocalRecord(tmp_path / "state" / "record.db")
    try:
        assert files.is_private(tmp_path / "state" / "record.db")
    finally:
        record.close()


def test_a_missing_record_dir_is_made_private_on_every_system(tmp_path):
    from moxi import files

    record = LocalRecord(tmp_path / "state" / "comms" / "record.db")
    try:
        assert files.is_private(tmp_path / "state")
        assert files.is_private(tmp_path / "state" / "comms")
    finally:
        record.close()


@WINDOWS_ACL
def test_on_windows_a_record_in_a_shared_dir_opens_there_and_leaves_it_shared(tmp_path):
    from moxi import files

    shared = tmp_path / "shared"
    shared.mkdir()
    widen_to_everyone(shared)
    record = LocalRecord(shared / "record.db")
    try:
        assert not files.is_private(shared)
        assert files.is_private(shared / "record.db")
    finally:
        record.close()


@WINDOWS_ACL
@pytest.mark.usefixtures("needs_symlinks")
def test_on_windows_a_record_through_a_linked_dir_opens_and_leaves_the_link(tmp_path):
    from moxi import files

    real = tmp_path / "real"
    real.mkdir()
    widen_to_everyone(real)
    link = tmp_path / "link"
    link.symlink_to(real, target_is_directory=True)
    record = LocalRecord(link / "record.db")
    try:
        assert link.is_symlink()
        assert not files.is_private(real)
        assert files.is_private(real / "record.db")
    finally:
        record.close()


@WINDOWS_ACL
def test_on_windows_an_existing_record_keeps_its_access_list_and_is_not_rewritten(tmp_path):
    from moxi import files

    path = tmp_path / "record.db"
    first = LocalRecord(path)
    first.close()
    widen_to_everyone(path)
    before = path.read_bytes()
    second = LocalRecord(path)
    try:
        second._conn().execute("SELECT 1")
        assert not files.is_private(path)
        assert path.read_bytes() == before
    finally:
        second.close()
    with sqlite3.connect(path) as conn:
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"


def test_release_closes_the_calling_threads_connection_and_only_that(gw):
    import sqlite3
    import threading

    mine = gw._conn()
    theirs: list = []
    held = threading.Event()
    done = threading.Event()

    def other():
        theirs.append(gw._conn())
        held.set()
        done.wait(10)
        gw.release()

    thread = threading.Thread(target=other)
    thread.start()
    held.wait(10)
    assert len(gw._conns) == 2
    gw.release()
    assert gw._conns == [theirs[0]]
    with pytest.raises(sqlite3.ProgrammingError):
        mine.execute("SELECT 1")
    theirs[0].execute("SELECT 1")               # the other thread's is still open
    done.set()
    thread.join(10)
    assert gw._conns == []
    gw.release()                                # a thread with none: nothing happens
    again = gw._conn()                          # and the next call opens a new one
    assert again is not mine and gw._conns == [again]
    assert gw.channel_by_name("nothing") is None


def test_the_daemon_holds_a_bounded_set_of_record_connections_however_many_clients(rig):
    """One connection per client once stayed open for the daemon's life. The daemon now
    runs every client's methods on its fixed pool, whose threads keep one connection each,
    so the record's connections are bounded by the pool, not by the clients served."""
    from moxi_comms import wire

    if rig.backend != "local":
        pytest.skip("only the local record holds connections")
    clients = wire.WORKERS + 8
    for n in range(clients):
        rig.shim(name=f"leaver{n}", scope="proj-a").stop()
    assert wait_until(lambda: not any(b.startswith("leaver") for b in rig.daemon.bindings))
    # The pool, plus the daemon's own loops and the test's thread.
    assert len(rig.record._conns) <= wire.WORKERS + 6 < clients


def test_the_schema_has_no_retired_credential_table_or_reply_column(gw):
    conn = gw._conn()
    tables = {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert {"rooms", "principals", "denied", "messages", "meta", "queue"} <= tables
    assert not {"webhooks", "slots", "channels"} & tables
    columns = [r[1] for r in conn.execute("PRAGMA table_info(messages)")]
    # `Message`'s seven fields, then what the store keeps about delivery
    assert columns == ["id", "room_id", "author_id", "author_kind", "author_display",
                       "content", "timestamp", "interrupt", "expires_at", "withdrawn_at",
                       "person"]
    assert "reply_to" not in columns


# --------------------------------------------------------------------------- ids

def test_the_counter_outlives_a_trim_to_empty(gw):
    """The regression: `MAX(id)+1` over a table retention also empties
    hands out an id every reader's cursors already compare as past."""
    channel = gw.create_channel("#names")
    first = post(gw, channel, "one")
    last = post(gw, channel, "two")
    assert gw.trim(retain_days=0) == 0, "0 disables trimming"
    gw.clock = lambda: time.time() + 100 * 86400        # a hundred days pass
    assert gw.trim(retain_days=90) == 2
    assert gw.history(channel) == []
    after = post(gw, channel, "three")
    assert int(after.id) > int(last.id) > int(first.id)


def test_every_id_comes_from_one_sequence_above_every_older_id(gw):
    channel = gw.create_channel("#names")
    principal = gw.register_principal("comms-reader")
    msg = post(gw, channel, "hello")
    assert channel.startswith("ch-")
    numbers = [int(channel.removeprefix("ch-")), int(principal.removeprefix("pr-")),
               int(msg.id)]
    assert numbers == sorted(numbers) and len(set(numbers)) == 3
    assert all(n > ID_BASE for n in numbers)
    # message ids ride the wire as bare digits, exactly as today
    assert msg.id.isdigit()


def test_two_processes_writing_never_collide_and_never_go_backwards(gw, tmp_path):
    """`BEGIN IMMEDIATE` serialises the writers on SQLite's own lock.

    A real second PROCESS, because that is the case the counter exists for: the CLI
    posting while the daemon posts a notice, two connections, one file.
    """
    channel = gw.create_channel("#names")
    child = subprocess.Popen(
        [sys.executable, "-c", CHILD_WRITER, str(tmp_path / "record.db"), channel, "40"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    mine = [int(post(gw, channel, f"parent {i}").id) for i in range(40)]
    out, err = child.communicate(timeout=60)
    assert child.returncode == 0, err
    theirs = [int(line) for line in out.split()]

    assert mine == sorted(mine), "this process's own ids never went backwards"
    assert theirs == sorted(theirs), "the other process's ids never went backwards"
    assert not set(mine) & set(theirs), "no id was issued twice"
    everything = [int(m.id) for m in gw.history(channel)]
    assert everything == sorted(set(mine) | set(theirs))


CHILD_WRITER = """
import sys
from moxi_comms.local_record import LocalRecord

record, channel, count = sys.argv[1:4]
gw = LocalRecord(record, poll_interval=60)
for i in range(int(count)):
    print(gw.post_as_identity("helper", channel, "child %d" % i).id)
gw.close()
"""


def test_the_identity_post_obeys_the_cap_and_denial(gw):
    channel = gw.create_channel("#names")
    gw.deny_send("planner", channel)
    with pytest.raises(Forbidden):
        gw.post_as_user("planner", channel, "denied")


def test_the_cap_is_sixteen_thousand(gw):
    """One cap on one message, 16,000 characters."""
    channel = gw.create_channel("#names")
    assert gw.max_content_length == 16_000
    assert post(gw, channel, "x" * 16_000).content == "x" * 16_000
    with pytest.raises(RecordError, match="cap on one message"):
        post(gw, channel, "x" * 16_001)
    assert len(gw.history(channel)) == 1


def test_an_identity_post_writes_one_stamped_row_on_both_backends(rig):
    message = rig.record.post_as_identity(
        "planner@proj-a", rig.names_channel, "bound sender")

    assert (message.author_kind, message.author_id, message.author_display) == \
        ("identity", "planner@proj-a", "planner@proj-a")
    assert rig.record.history(rig.names_channel) == [message]


def test_an_overlong_identity_post_writes_nothing_on_both_backends(rig):
    with pytest.raises(RecordError, match="cap on one message"):
        rig.record.post_as_identity(
            "planner@proj-a", rig.names_channel,
            "x" * (rig.record.max_content_length + 1))

    assert rig.record.history(rig.names_channel) == []


def test_a_reserved_name_post_writes_one_reserved_row_on_both_backends(rig):
    message = rig.record.post_as_reserved("console", rig.names_channel, "a module's post")

    assert (message.author_kind, message.author_id, message.author_display) == \
        ("reserved", "console", "console")
    assert rig.record.history(rig.names_channel) == [message]
    with pytest.raises(RecordError, match="cap on one message"):
        rig.record.post_as_reserved("console", rig.names_channel,
                                    "x" * (rig.record.max_content_length + 1))
    assert rig.record.history(rig.names_channel) == [message]


def test_the_reader_denial_is_a_real_check(gw):
    channel = gw.create_channel("#names")
    reader = gw.register_principal("comms-reader")
    assert gw.can_send(reader, channel)
    gw.deny_send(reader, channel)
    assert not gw.can_send(reader, channel)
    gw.deny_send(reader, channel)              # idempotent, as provision calls it


# --------------------------------------------------------------------------- operator

def test_the_operator_lane_compares_the_token_against_the_stored_hash(gw):
    """The lane needs a credential like every other lane. The SENDER side of the guard
    is the send verb's; the compare is this backend's."""
    channel = gw.create_channel("#names")
    assert gw.post_as_user("900001", channel, "before provisioning").author_kind == "operator"
    gw.meta_set(META_OPERATOR_TOKEN_HASH, token_hash("the-operator-token"))
    assert gw.post_as_user("900001", channel, "with the token",
                           token="the-operator-token").content == "with the token"
    with pytest.raises(Forbidden, match="bad operator token"):
        gw.post_as_user("900001", channel, "with a guess", token="guessed")
    with pytest.raises(Forbidden, match="bad operator token"):
        # A stored hash makes the token REQUIRED: omitting it is not a pass.
        gw.post_as_user("900001", channel, "without one")
    assert len(gw.history(channel)) == 2


def test_a_registered_principal_wears_its_own_display(gw):
    channel = gw.create_channel("#names")
    operator = gw.register_principal("operator")
    assert gw.post_as_user(operator, channel, "hi").author_display == "operator"
    assert gw.post_as_user("900001", channel, "hi").author_display == "operator"


# --------------------------------------------------------------------------- the record

def test_history_with_a_limit_takes_the_tail(gw):
    channel = gw.create_channel("#names")
    other = gw.create_channel("#elsewhere")
    ids = [post(gw, channel, f"m{i}").id for i in range(10)]
    post(gw, other, "another channel")
    assert [m.id for m in gw.history(channel)] == ids
    assert [m.id for m in gw.history(channel, limit=3)] == ids[-3:]
    assert [m.id for m in gw.history(channel, after=ids[6])] == ids[7:]
    assert [m.id for m in gw.history(channel, after=ids[0], limit=2)] == ids[-2:]
    assert len(gw.history(other)) == 1, "a channel's history is its own"


@pytest.mark.parametrize("kind", ["local", "mock"])
def test_since_with_until_reads_only_the_span_both_ends_kept(kind, tmp_path):
    record = (LocalRecord(tmp_path / "record.db", poll_interval=0.02) if kind == "local"
              else MockRecord(tmp_path / "mock.json"))
    try:
        channel = record.create_channel("#names")
        sent = []
        for second in (100, 200, 300, 400):
            record.clock = lambda second=second: float(second)
            sent.append(post(record, channel, f"at {second}"))
        assert [m.id for m in record.since(channel, stamp(200), until=stamp(300))] == [
            sent[1].id, sent[2].id]
        assert [m.id for m in record.since(channel, stamp(200))] == [m.id for m in sent[1:]]
    finally:
        record.close()


def test_get_message_and_max_message_id(gw):
    channel = gw.create_channel("#names")
    other = gw.create_channel("#elsewhere")
    assert gw.max_message_id() is None and gw.max_message_id(channel) is None
    msg = post(gw, channel, "one")
    assert gw.get_message(msg.id).content == "one"
    assert gw.get_message("4611686018427387000") is None
    assert gw.get_message("not-a-message-id") is None
    assert gw.max_message_id() == msg.id == gw.max_message_id(channel)
    assert gw.max_message_id(other) is None


# --------------------------------------------------------------------------- retention

def test_retention_drops_what_is_past_the_window_and_keeps_the_rest(gw):
    channel = gw.create_channel("#names")
    now = time.time()
    gw.clock = lambda: now - 120 * 86400
    ancient = post(gw, channel, "a hundred and twenty days ago")
    gw.clock = lambda: now - 10 * 86400
    recent = post(gw, channel, "ten days ago")
    gw.clock = lambda: now

    assert gw.trim(retain_days=0) == 0
    assert len(gw.history(channel)) == 2
    assert gw.trim(retain_days=90) == 1
    assert [m.id for m in gw.history(channel)] == [recent.id]
    assert gw.get_message(ancient.id) is None


@pytest.mark.parametrize("retain_days", [None, 90])
def test_the_daemon_trims_old_messages_at_boot_only_with_a_day_limit(retain_days):
    if retain_days is not None:
        write_config(None, f"[local]\nretain_days = {retain_days}\n")
    clock = FakeClock()
    record = record_mod.open_record(role="daemon")
    daemon = daemon_mod.Daemon(record, clock=clock, start_trim_thread=False)
    try:
        record.clock = clock
        channel = record.create_channel("#names")
        old = post(record, channel, "old mail")
        clock.advance(365 * 86400)
        recent = post(record, channel, "recent mail")

        daemon.start()

        assert (record.get_message(old.id) is None) is (retain_days is not None)
        assert record.get_message(recent.id) is not None
    finally:
        daemon.stop()
        record.close()


def test_the_daemon_trims_at_boot_and_only_where_there_is_a_record(rig):
    """The daemon is the process that runs all day, so the daily trim is its job.

    On the mock there is nothing to trim, and `trim_record` has to be a no-op rather
    than an error: one daemon, three backends.
    """
    assert rig.daemon._last_trim > 0, "the boot trim ran, or was asked and declined"
    rig.daemon.trim_record()
    assert hasattr(rig.record, "trim") is (rig.backend == "local")


# --------------------------------------------------------------------------- fanout

def test_two_subscriptions_each_see_every_id_exactly_once(gw):
    """The pump iterates `_subs` per pass and each subscription's `last_id` moves
    under the record's own lock."""
    channel = gw.create_channel("#names")
    first = gw.subscribe(from_id="0")
    second = gw.subscribe(from_id="0")
    assert first.next_event(timeout=1.0)["t"] == "READY"
    assert second.next_event(timeout=1.0)["t"] == "READY"

    posted = [post(gw, channel, f"m{i}").id for i in range(25)]
    for sub in (first, second):
        seen = []
        while len(seen) < len(posted):
            event = sub.next_event(timeout=2.0)
            assert event is not None, f"only saw {len(seen)} of {len(posted)}"
            assert event["t"] == "MESSAGE_CREATE"
            seen.append(event["d"]["id"])
        assert seen == posted, "in id order, each id once"
        assert sub.next_event(timeout=0.1) is None, "and nothing twice"
    gw.unsubscribe(first)
    gw.unsubscribe(second)


def _busy_once(record, monkeypatch):
    """The record's next push to its subscriptions finds the store busy, once."""
    real, calls = record._fanout, []

    def push():
        calls.append(1)
        if len(calls) == 1:
            raise sqlite3.OperationalError("database is locked")
        return real()

    monkeypatch.setattr(record, "_fanout", push)


def test_a_push_that_fails_after_the_commit_still_answers_the_post(gw, monkeypatch):
    """The post is committed before the push, so the caller gets its message, and the
    pump pushes it on its next pass."""
    channel = gw.create_channel("#names")
    sub = gw.subscribe(from_id="0")
    assert sub.next_event(timeout=1.0)["t"] == "READY"
    _busy_once(gw, monkeypatch)
    message = post(gw, channel, "once")
    assert gw.history(channel) == [message]
    event = sub.next_event(timeout=2.0)
    assert event["t"] == "MESSAGE_CREATE" and event["d"]["id"] == message.id
    gw.unsubscribe(sub)


def test_a_send_whose_push_fails_after_the_commit_is_sent_once(rig, monkeypatch):
    """The send verb's try-again exit means nothing was sent; a post that committed
    before its push failed was sent, and a retry would post it twice."""
    if rig.backend != "local":
        pytest.skip("only the local record pushes after its own commit")
    before = len(rig.record.history(rig.names_channel))
    _busy_once(rig.record, monkeypatch)
    code, _ = rig.cli(["send", "--posture", "none", "main@proj-a", "hello once"],
                      name="captain", scope="proj-a")
    assert code == moxi_exit.OK
    assert len(rig.record.history(rig.names_channel)) == before + 1


def test_a_subscription_says_ready_first_so_the_daemon_sees_the_shapes_it_knows(gw):
    sub = gw.subscribe()
    assert sub.next_event(timeout=1.0) == {"t": "READY", "resumed": True}
    gw.unsubscribe(sub)


def test_the_pump_finds_what_another_process_wrote(gw, tmp_path):
    """Layer 3, the safety net: no nudge arrives from another process (that is the
    daemon's socket op), and the poll finds the row anyway."""
    channel = gw.create_channel("#names")
    sub = gw.subscribe(from_id="0")
    assert sub.next_event(timeout=1.0)["t"] == "READY"
    out = subprocess.run(
        [sys.executable, "-c", CHILD_WRITER, str(tmp_path / "record.db"), channel, "1"],
        capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    event = sub.next_event(timeout=3.0)
    assert event["t"] == "MESSAGE_CREATE" and event["d"]["id"] == out.stdout.strip()
    gw.unsubscribe(sub)


def test_nudge_wakes_the_pump_without_waiting_out_the_interval(tmp_path):
    record = LocalRecord(tmp_path / "record.db", poll_interval=30)
    try:
        channel = record.create_channel("#names")
        sub = record.subscribe(from_id="0")
        assert sub.next_event(timeout=1.0)["t"] == "READY"
        # a row written behind the record's back: only the pump can find it, and only
        # the nudge can make it look before the 30-second interval is up
        with record._write() as conn:
            record._insert(conn, channel_id=channel, author_id="planner",
                            author_kind="identity", author_display="planner",
                            content="nudged")
        assert sub.next_event(timeout=0.3) is None
        record.nudge()
        event = sub.next_event(timeout=2.0)
        assert event is not None and event["d"]["content"] == "nudged"
    finally:
        record.close()


def test_a_reconnect_without_resume_makes_the_daemon_rescan(gw):
    channel = gw.create_channel("#names")
    sub = gw.subscribe(from_id="0")
    assert sub.next_event(timeout=1.0)["t"] == "READY"
    gw.disconnect()
    post(gw, channel, "into the gap")
    assert sub.next_event(timeout=0.2) is None
    gw.reconnect(resume=False)
    assert sub.next_event(timeout=1.0) == {"t": "READY", "resumed": False}
    assert sub.next_event(timeout=0.2) is None, "a fresh IDENTIFY loses the gap"


# --------------------------------------------------------------------------- the reads

def test_the_daemons_two_hot_reads_stay_cheap_on_a_full_record(gw):
    """`max_message_id` is the register boundary read (taken in bursts at a restart)
    and `history(limit=RESCAN_LIMIT)` is the boot rescan. Both are index walks, so the
    target is under 5 ms on 100,000 rows.

    Two claims, because a wall clock alone cannot carry this inside a suite:

      * the PLAN, which is the statement that matters and cannot flake. Neither read may
        SCAN `messages`: both walk the primary key or `messages_channel`, which is what
        makes the cost O(log n) rather than O(n).
      * the COST, the 5 ms target, measured as CPU this thread spent
        (`time.thread_time`) and not as wall clock. Wall clock here measures the box,
        not the query: run after `test_guards.py`, which leaves a `Daemon` unstopped and
        its event loop spinning, the same reads take a thousand times longer by the wall
        and exactly as long by the clock that counts work. Best of fifty passes after a
        warm-up, so a scheduler hiccup cannot fail a test about a query plan.

    Nothing here reads the channel whole to show the ratio, deliberately: building
    100,000 `Message` objects inside a process the size of this suite spends its time in
    the garbage collector, and a fixture that slow is a test that looks hung.
    """
    channel = gw.create_channel("#names")
    fill(gw, channel, 100_000)
    assert gw._conn().execute("SELECT count(*) FROM messages").fetchone()[0] == 100_000

    for sql, params in (
            ("SELECT MAX(id) FROM messages", ()),
            ("SELECT MAX(id) FROM messages WHERE room_id = ?", (channel,)),
            ("SELECT id FROM messages WHERE room_id = ? ORDER BY id DESC LIMIT ?",
             (channel, 500)),
            ("SELECT id FROM messages WHERE room_id = ? AND id > ? "
             "ORDER BY id DESC LIMIT ?", (channel, 0, 500))):
        plan = " ".join(row[3] for row in
                        gw._conn().execute("EXPLAIN QUERY PLAN " + sql, params))
        assert "SCAN" not in plan, f"{sql} reads the table, not an index: {plan}"

    def best(call, passes=50):
        for _ in range(3):
            call()
        return min(_timed(call) for _ in range(passes))

    assert best(lambda: gw.max_message_id(channel)) < 0.005
    assert best(lambda: gw.max_message_id()) < 0.005
    assert best(lambda: gw.history(channel, limit=500)) < 0.005
    assert len(gw.history(channel, limit=500)) == 500


def _timed(call) -> float:
    """CPU seconds THIS thread spent in `call`.

    Not `perf_counter`: a read that costs 0.6 ms of work reads as a second of wall clock
    when another thread in the process is spinning, which measures the suite and not the
    index. Every read here is served out of the page cache, so the CPU the thread spends
    is the whole of what the query costs.
    """
    started = time.thread_time()
    call()
    return time.thread_time() - started


def fill(record, channel_id, count):
    """`count` rows straight into the table: this is a fixture, not a posting path.

    One statement, generated inside SQLite by a recursive CTE, rather than 100,000 tuples
    built in Python and handed to `executemany`. The Python version takes seconds alone
    and minutes inside the full suite, because every row wants the GIL back and the rig's
    daemon threads are competing for it: a fixture that slow is a test that looks hung.
    """
    with record._write() as conn:
        start = record._next_id(conn)
        conn.execute(
            "WITH RECURSIVE seq(n) AS (SELECT 0 UNION ALL SELECT n + 1 FROM seq "
            "                          WHERE n + 1 < ?) "
            "INSERT INTO messages(id, room_id, author_id, author_kind, author_display, "
            "                     content, timestamp) "
            "SELECT ? + n, ?, 'wh-filler', 'webhook', 'filler', 'line ' || n, ? FROM seq",
            (count, start, channel_id, "2026-09-12T00:00:00Z"))
        conn.execute("UPDATE meta SET value = ? WHERE key = 'next_id'",
                     (str(start + count - 1),))


# --------------------------------------------------------------------------- selection

def test_local_is_one_of_two_backends_and_open_record_returns_it(monkeypatch, tmp_path):
    assert record_mod.BACKENDS == ("local", "mock")
    monkeypatch.setenv("MOXI_COMMS_BACKEND", "local")
    monkeypatch.setenv("MOXI_COMMS_LOCAL_RECORD", str(tmp_path / "elsewhere.db"))
    assert record_mod.backend_name() == "local"
    opened = record_mod.open_record(role="reader")
    try:
        assert isinstance(opened, LocalRecord)
        assert opened.path == tmp_path / "elsewhere.db"
        assert not hasattr(opened, "role")        # selection accepts it; record does not use it
        assert opened.retain_days == 0
    finally:
        opened.close()


def test_the_local_table_is_read_and_a_token_shaped_key_in_it_is_still_refused():
    record, other = os.path.abspath("/srv/record.db"), os.path.abspath("/srv/other.db")
    write_config(None, f'backend = "local"\n\n[local]\nrecord = {toml_string(record)}\n'
                       'retain_days = 30\n')
    loaded = config.load()
    assert (loaded.backend, loaded.local.record, loaded.local.retain_days) == \
        ("local", record, 30)
    env = dict(os.environ, MOXI_COMMS_LOCAL_RECORD=other)
    assert config.load(env=env).local.record == other

    write_config(None, '[local]\nrecord_token = "abc"\n')
    with pytest.raises(config.ConfigError, match="looks like a secret"):
        config.load()


@pytest.mark.parametrize("value", ['"forever"', "-1"])
def test_a_retain_days_that_is_not_a_count_of_days_is_a_refusal(value):
    write_config(None, f"[local]\nretain_days = {value}\n")
    with pytest.raises(config.ConfigError) as caught:
        config.load()
    assert caught.value.key == "local.retain_days"


def test_the_retention_has_one_owner():
    """`[local] retain_days` is declared once, in the schema; the record's default is
    that declaration, not a second number."""
    from moxi_comms import local_record

    assert local_record.RETAIN_DAYS == config.LOCAL_RETAIN_DAYS == \
        config.schema().keys["local.retain_days"].default == 0


def test_the_cli_opens_the_local_record_in_process(monkeypatch, tmp_path):
    """Reads are direct WAL reads and writes are direct inserts, so the CLI works
    with the daemon down."""
    from moxi_comms import cli

    monkeypatch.setenv("MOXI_COMMS_LOCAL_RECORD", str(tmp_path / "record.db"))
    ctx = cli.Context(env={"MOXI_COMMS_BACKEND": "local",
                           "MOXI_COMMS_LOCAL_RECORD": str(tmp_path / "record.db")})
    try:
        assert isinstance(ctx.record, LocalRecord)
    finally:
        ctx.record.close()


# ---------------------------------------------------------------------------

def test_the_daemon_refuses_a_record_flag_that_disagrees_with_the_box(monkeypatch):
    """Every adapter and the CLI resolve the backend with no flag, so a
    daemon holding a different record is a box that looks connected and delivers
    nothing."""
    monkeypatch.setenv("MOXI_COMMS_BACKEND", "local")
    monkeypatch.setenv("MOXI_COMMS_MOCK_BACKEND", "")
    with pytest.raises(SystemExit) as excinfo:
        daemon_mod.main(["--backend", "mock"])
    assert "disagrees" in str(excinfo.value) and "local" in str(excinfo.value)


def test_the_daemon_takes_a_flag_that_agrees_and_mock_with_a_scratch_store(monkeypatch,
                                                                          tmp_path):
    """The exception: `mock` with a scratch store is the test and
    by-hand case, whatever the box is configured for."""
    reached: list = []

    def sentinel(*args, **kwargs):
        reached.append((args, kwargs))
        raise RuntimeError("open_record reached")

    monkeypatch.setenv("MOXI_COMMS_BACKEND", "local")
    monkeypatch.setenv("MOXI_COMMS_MOCK_BACKEND", "")
    monkeypatch.setattr(record_mod, "open_record", sentinel)
    for argv in (["--backend", "local"], ["--backend", "mock", "--backend-store",
                                          str(tmp_path / "store.json")], []):
        reached.clear()
        with pytest.raises(RuntimeError, match="open_record reached"):
            daemon_mod.main(argv)
        assert reached, f"{argv} should have got past the flag check"


@pytest.mark.parametrize("has_sighup", [
    pytest.param(True, marks=pytest.mark.skipif(sys.platform == "win32",
                                                 reason="Windows has no SIGHUP to install")),
    False])
def test_the_daemon_stops_on_sigterm_and_on_sighup_where_there_is_one(monkeypatch, tmp_path,
                                                                    has_sighup):
    """Windows has no SIGHUP; the daemon starts there all the same, and takes Ctrl+Break
    (SIGBREAK) where the system has one."""
    import signal

    installed: list = []

    class Refusing:
        def __init__(self, *args, **kwargs):
            pass

        def start(self):
            raise RuntimeError("stop here")

    monkeypatch.setenv("MOXI_COMMS_BACKEND", "mock")
    monkeypatch.setenv("MOXI_COMMS_MOCK_BACKEND", str(tmp_path / "store.json"))
    monkeypatch.setattr(record_mod, "open_record",
                        lambda *a, **k: MockRecord(tmp_path / "store.json"))
    monkeypatch.setattr(daemon_mod, "Daemon", Refusing)
    monkeypatch.setattr(signal, "signal", lambda sig, handler: installed.append(sig))
    if not has_sighup:
        monkeypatch.delattr(signal, "SIGHUP", raising=False)
    with pytest.raises(SystemExit, match="stop here"):
        daemon_mod.main([])
    expected = [signal.SIGTERM] + ([signal.SIGHUP] if has_sighup else []) + (
        [signal.SIGBREAK] if hasattr(signal, "SIGBREAK") else [])
    assert installed == expected


def test_a_local_record_the_daemon_opens_delivers_through_the_seam(rig):
    """The whole point, said once on both backends: a post through the seam reaches the
    daemon's subscription and comes back out of the record."""
    reviewer = rig.shim(name="reviewer", scope="proj-a")
    rig.post_as("agent-6", ["reviewer@proj-a"], "hello from the record")
    wait_until(lambda: len(reviewer.queue) >= 1)
    assert reviewer.queue[0]["message_id"] in [
        m.id for m in rig.record.history(rig.names_channel)]
