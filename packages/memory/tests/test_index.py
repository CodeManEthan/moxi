"""The index: its schema and tokenizer, the generations behind the pointer, the readers'
shared locks, the writer lock, the rebuild lock and its entry, and the tidy a child makes
when it takes the writer lock."""

import os
import subprocess
import sys
import textwrap
import time

import pytest
from moxi import files, store

from moxi_memory import index, state
from moxi_memory.rows import redact_version

# -- helpers --------------------------------------------------------------------------


class Holder:
    """A child process that runs `code`, prints `ready`, and then waits until it is told
    to go (or, with `crash`, ends at once without cleaning up)."""

    def __init__(self, code: str):
        body = textwrap.indent(textwrap.dedent(code), "    ")
        script = ("import os, sys\n"
                  "print(os.getpid(), flush=True)\n"
                  "from moxi_memory import index, state\n"
                  "def main():\n"
                  f"{body}\n"
                  "main()\n")
        self.proc = subprocess.Popen([sys.executable, "-c", script], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     text=True)
        # The child's own pid: on Windows `proc` can be the venv's launcher, its parent.
        self.pid = int(self.proc.stdout.readline())
        line = self.proc.stdout.readline().strip()
        if line != "ready":
            self.proc.kill()
            raise AssertionError(f"holder said {line!r}: {self.proc.stderr.read()}")

    def release(self) -> int:
        try:
            self.proc.stdin.close()
        except OSError:
            pass
        return self.proc.wait(timeout=30)


WAIT = "print('ready', flush=True)\nsys.stdin.read()\n"


def add_row(conn, key, text, *, session="s1"):
    conn.execute("INSERT INTO rows (key, harness, session_id, kind, text) "
                 "VALUES (?, 'claude', ?, 'user', ?)", (key, session, text))


def ingest_once(text="hello there", key="k1"):
    with index.writer() as w:
        conn = w.connect()
        try:
            add_row(conn, key, text)
        finally:
            conn.close()


def rebuild(texts):
    """A whole rebuild in this process: a new generation with `texts`, then the switch."""
    with index.writer() as w:
        with w.rebuilding():
            n, conn = w.new_generation()
            try:
                for i, text in enumerate(texts):
                    add_row(conn, f"r{i}", text)
            finally:
                conn.close()
            removed = w.switch(n)
    return n, removed


# -- the first generation, and the reader with none -----------------------------------

def test_a_reader_with_no_index_gets_index_missing_and_makes_nothing():
    with pytest.raises(index.IndexMissing):
        index.open_read()
    assert not index.index_dir().exists() or not os.listdir(index.index_dir())


def test_the_first_child_makes_generation_one_and_points_at_it_before_reading():
    with index.writer() as w:
        assert w.made_first and w.generation == 1
        assert index.current() == 1
        assert index.pointer_path().read_text() == "index-1.db\n"
        with index.open_read() as reader:  # a search now finds a filling index
            assert reader.generation == 1
            assert index.meta_get(reader.conn, "first_read") == "0"
            assert reader.conn.execute("SELECT count(*) FROM rows").fetchone() == (0,)
    with index.writer() as w:
        assert not w.made_first and w.generation == 1
    assert index.generations() == [1]


def test_a_generation_holds_the_tables_and_the_tokenizer():
    ingest_once()
    with index.open_read() as reader:
        names = {r[0] for r in reader.conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert {"rows", "rows_fts", "tails", "tails_fts", "sources", "meta"} <= names
        assert index.meta_get(reader.conn, "tokenizer") == \
            "porter unicode61 remove_diacritics 2"
        assert index.meta_get(reader.conn, "schema") == "5"
        sql = " ".join(r[0] for r in reader.conn.execute(
            "SELECT sql FROM sqlite_master WHERE name IN ('rows_fts', 'tails_fts')"))
        assert sql.count("tokenize = 'porter unicode61 remove_diacritics 2'") == 2
        assert "tokenchars" not in sql


def test_a_reader_cannot_write():
    ingest_once()
    import sqlite3

    with index.open_read() as reader:
        with pytest.raises(sqlite3.OperationalError):
            add_row(reader.conn, "k2", "more")


def test_meta_values_are_set_and_read_as_text():
    with index.writer() as w:
        conn = w.connect()
        index.meta_set(conn, "first_read", 1)
        index.meta_set(conn, "dropped", 3)
        assert index.meta_get(conn, "first_read") == "1"
        assert index.meta_get(conn, "nothing", "x") == "x"
        conn.close()


# -- stemming -------------------------------------------------------------------------

@pytest.mark.parametrize("query", ["run", "runs", "running"])
def test_a_stemmed_query_matches_its_other_forms(query):
    with index.writer() as w:
        conn = w.connect()
        add_row(conn, "a", "the runner was running all the tests")
        add_row(conn, "b", "it runs nightly")
        add_row(conn, "c", "nothing to see here")
        conn.close()
    with index.open_read() as reader:
        keys = {r[0] for r in reader.conn.execute(
            "SELECT rows.key FROM rows_fts JOIN rows ON rows.id = rows_fts.rowid "
            "WHERE rows_fts MATCH ?", (f'"{query}"',))}
    assert keys == {"a", "b"}


def test_diacritics_are_folded_and_tails_stem_too():
    with index.writer() as w:
        conn = w.connect()
        add_row(conn, "a", "a café résumé")
        conn.execute("INSERT INTO tails (key, harness, session_id, failed, text) "
                     "VALUES ('t', 'claude', 's1', 1, 'tests failed while compiling')")
        conn.close()
    with index.open_read() as reader:
        hit = reader.conn.execute("SELECT rowid FROM rows_fts WHERE rows_fts MATCH "
                                  "'\"resume\" AND \"cafe\"'").fetchall()
        tail = reader.conn.execute("SELECT rowid FROM tails_fts WHERE tails_fts MATCH "
                                   "'\"compile\" AND \"fail\"'").fetchall()
    assert len(hit) == 1 and len(tail) == 1


def test_a_replaced_row_is_found_by_its_new_text_only():
    with index.writer() as w:
        conn = w.connect()
        add_row(conn, "a", "first words")
        conn.execute("UPDATE rows SET text = 'second thoughts' WHERE key = 'a'")
        conn.close()
    with index.open_read() as reader:
        def count(q):
            return reader.conn.execute("SELECT count(*) FROM rows_fts WHERE rows_fts "
                                       "MATCH ?", (q,)).fetchone()[0]
        assert count('"first"') == 0 and count('"thought"') == 1


# -- generations and the pointer ------------------------------------------------------

def test_a_rebuild_switches_the_pointer_and_removes_the_old_generation():
    ingest_once("old text")
    n, removed = rebuild(["new text"])
    assert (n, removed) == (2, [1])
    assert index.current() == 2 and index.generations() == [2]
    assert not index.db_path(1).exists() and not index.lock_path(1).exists()
    with index.open_read() as reader:
        assert reader.generation == 2
        assert [r[0] for r in reader.conn.execute("SELECT text FROM rows")] == ["new text"]


def test_a_search_that_opened_the_old_generation_reads_it_to_the_end():
    ingest_once("old text")
    reader = index.open_read()
    try:
        cursor = reader.conn.execute("SELECT text FROM rows")
        rebuild(["new text"])
        assert [r[0] for r in cursor] == ["old text"]
        assert reader.conn.execute("SELECT count(*) FROM rows").fetchone() == (1,)
    finally:
        reader.close()


def test_an_old_generation_a_reader_holds_is_left_and_the_next_child_removes_it():
    ingest_once("old text")
    reader = index.open_read()
    try:
        n, removed = rebuild(["new text"])
        assert removed == [] and index.generations() == [1, 2]
        assert index.db_path(1).exists()
        assert reader.conn.execute("SELECT text FROM rows").fetchall() == [("old text",)]
        ingest_once("more", key="k2")  # the reader still holds it
        assert index.generations() == [1, 2]
    finally:
        reader.close()
    ingest_once("more again", key="k3")
    assert index.generations() == [2]
    assert not index.db_path(1).exists() and not index.lock_path(1).exists()


def test_an_old_generation_held_by_a_reader_in_another_process_is_left():
    ingest_once("old text")
    holder = Holder("""
        r = index.open_read()
        print('ready', flush=True)
        sys.stdin.read()
        r.close()
    """)
    try:
        rebuild(["new text"])
        assert index.generations() == [1, 2]
    finally:
        assert holder.release() == 0
    ingest_once("more", key="k2")
    assert index.generations() == [2]


def test_a_reader_holds_its_generation_through_the_cores_shared_lock(monkeypatch):
    ingest_once()
    asked = []
    real = files.shared_lock

    def watching(path, **kw):
        asked.append((path, kw))
        return real(path, **kw)

    monkeypatch.setattr(files, "shared_lock", watching)
    lock = index.lock_path(1)
    reader = index.open_read(lock_wait=0.7)
    try:
        assert asked == [(lock, {"timeout_s": 0.7})]
        with pytest.raises(files.LockTimeout):
            with files.lock(lock, timeout_s=0):
                pass
    finally:
        reader.close()
    with files.lock(lock, timeout_s=0):  # let go at close
        pass


def test_an_old_generation_whose_lock_file_is_open_goes_and_its_lock_file_follows():
    ingest_once("old text")
    with open(index.lock_path(1), "rb"):  # a reader that has opened it and holds no lock yet
        n, removed = rebuild(["new text"])
        assert (n, removed) == (2, [1])
        assert not index.db_path(1).exists()
        # Windows removes no open file, so there the next child takes the lock file.
        assert index.generations() == ([1, 2] if sys.platform == "win32" else [2])
    ingest_once("more", key="k2")
    assert index.generations() == [2] and not index.lock_path(1).exists()


def test_a_hold_on_a_generation_whose_database_is_gone_holds_nothing():
    ingest_once()
    index.db_path(1).unlink()  # its lock file goes last, so it can still be there
    with index.hold_shared(1) as held:
        assert held is False
        with files.lock(index.lock_path(1), timeout_s=0):
            pass
    index.lock_path(1).unlink()
    with index.hold_shared(1) as held:
        assert held is False


def test_a_reader_rereads_the_pointer_when_its_generation_went_away(monkeypatch):
    ingest_once("old text")
    rebuild(["new text"])
    readings = iter([1, 2])  # the first pointer read is stale: generation 1 is gone
    monkeypatch.setattr(index, "current", lambda env=None: next(readings))
    with index.open_read() as reader:
        assert reader.generation == 2


def test_a_reader_whose_generation_is_gone_twice_gets_index_missing(monkeypatch):
    ingest_once("old text")
    rebuild(["new text"])
    monkeypatch.setattr(index, "current", lambda env=None: 1)
    with pytest.raises(index.IndexMissing):
        index.open_read()


def test_a_reader_whose_database_is_gone_but_lock_remains_rereads_then_gives_up():
    ingest_once()
    index.db_path(1).unlink()
    with pytest.raises(index.IndexMissing):
        index.open_read()
    assert not index.db_path(1).exists()  # a reader never creates one


def test_a_damaged_generation_is_unreadable_not_missing():
    ingest_once()
    index.db_path(1).write_bytes(b"this is not a database at all" * 100)
    for suffix in ("-wal", "-shm"):
        index.db_path(1).with_name(f"index-1.db{suffix}").unlink(missing_ok=True)
    with pytest.raises(index.IndexUnreadable):
        index.open_read()


def test_a_generation_written_by_a_newer_memory_is_unreadable():
    ingest_once()
    with index.writer() as w:
        conn = w.connect()
        conn.execute("PRAGMA user_version = 99")
        conn.close()
    with pytest.raises(index.IndexUnreadable):
        index.open_read()


def test_the_writer_refuses_a_snapshots_generation_and_writes_nothing_in_it():
    ingest_once("frozen text")
    with index.writer() as w:
        conn = w.connect()
        index.meta_set(conn, index.SNAPSHOT_AT_KEY, 1_700_000_000.0)
        conn.close()
    before = index.db_path(1).read_bytes()
    with index.writer() as w:
        with pytest.raises(index.SnapshotIndex, match="snapshot"):
            w.connect()
        with pytest.raises(index.SnapshotIndex, match="snapshot"):
            w.new_generation()
    assert index.db_path(1).read_bytes() == before
    assert index.generations() == [1]
    with index.open_read() as reader:  # a reader still reads it
        assert reader.conn.execute("SELECT text FROM rows").fetchall() == [("frozen text",)]


@pytest.mark.parametrize("left", ["newer", "damaged"])
def test_a_new_generation_is_made_over_one_a_newer_memory_wrote_or_damaged(left):
    ingest_once()
    if left == "newer":
        with index.writer() as w:
            conn = w.connect()
            conn.execute("PRAGMA user_version = 99")
            conn.close()
    else:
        index.db_path(1).write_bytes(b"this is not a database at all" * 100)
    before = index.db_path(1).read_bytes()
    with index.writer() as w:
        n, conn = w.new_generation()
        conn.close()
    assert n == 2 and index.generations() == [1, 2]
    assert index.db_path(1).read_bytes() == before


def test_a_pointer_to_nothing_is_replaced_by_a_new_generation():
    ingest_once()
    index.db_path(1).unlink()
    with index.writer() as w:
        assert w.made_first and w.generation == 2
    assert index.generations() == [2] and index.current() == 2


def test_a_pointer_that_cannot_be_read_now_costs_no_generation():
    """A folder in the pointer's place stands in for a file that may not be opened."""
    ingest_once("kept text")
    pointer = index.pointer_path()
    aside = pointer.with_name("aside")
    pointer.rename(aside)
    pointer.mkdir()
    for opened in (index.writer, index.open_read):
        with pytest.raises(index.IndexUnreadable), opened():
            pass
    assert index.generations() == [1]
    pointer.rmdir()
    aside.rename(pointer)
    with index.writer() as w:
        assert w.generation == 1 and not w.made_first


# -- a lost pointer --------------------------------------------------------------------

def missing(pointer):
    pointer.unlink()


def cut_off(pointer):
    pointer.write_text("index-")


def empty(pointer):
    pointer.write_text("")


def naming_a_file_that_is_gone(pointer):
    pointer.write_text("index-7.db\n")


LOST = [missing, cut_off, empty, naming_a_file_that_is_gone]


def texts():
    with index.open_read() as reader:
        return [text for (text,) in reader.conn.execute("SELECT text FROM rows ORDER BY id")]


def two_generations():
    """Generation 1, in use, and a rebuild's generation 2 that was cut off halfway."""
    ingest_once("kept text")
    with index.writer() as w, w.rebuilding():
        _, conn = w.new_generation()
        add_row(conn, "x", "half built")
        conn.close()
    assert index.generations() == [1, 2]


@pytest.mark.parametrize("lose", LOST)
def test_a_lost_pointer_costs_nothing_where_one_index_is_there(lose):
    ingest_once("kept text")
    lose(index.pointer_path())
    left = index.pointer_path().read_text() if index.pointer_path().exists() else None
    assert texts() == ["kept text"]      # a reader goes on, and writes nothing
    assert (index.pointer_path().read_text() if index.pointer_path().exists() else None) == left
    ingest_once("more text", key="k2")
    assert index.pointer_path().read_text() == "index-1.db\n"
    assert texts() == ["kept text", "more text"] and index.generations() == [1]


@pytest.mark.parametrize("lose", LOST)
def test_a_lost_pointer_with_two_indexes_there_stops_and_names_both(lose):
    two_generations()
    lose(index.pointer_path())
    before = {n: index.db_path(n).read_bytes() for n in (1, 2)}
    for opened in (index.writer, index.open_read):
        with pytest.raises(index.PointerLost, match=r"index-1\.db, index-2\.db"), opened():
            pass
    assert str(index.pointer_path()) in index.pointer_fault()
    assert {n: index.db_path(n).read_bytes() for n in (1, 2)} == before
    index.pointer_path().write_text("index-1.db")     # what the message asks for
    assert index.pointer_fault() is None
    with index.writer():
        pass
    assert texts() == ["kept text"] and index.generations() == [1]


@pytest.mark.parametrize("lose", LOST)
def test_a_pointer_and_lock_file_lost_together_cost_nothing(lose):
    ingest_once("kept text")
    lose(index.pointer_path())
    index.lock_path(1).unlink()
    with index.writer() as w:
        assert w.generation == 1 and not w.made_first
    assert index.lock_path(1).is_file() and texts() == ["kept text"]


def test_a_rebuild_after_a_lost_pointer_reads_the_index_it_replaces():
    ingest_once("kept text")
    index.pointer_path().unlink()
    with index.writer() as w, w.rebuilding():
        with index.open_read() as replaced:
            assert replaced.generation == 1
        n, conn = w.new_generation()
        conn.close()
        assert w.switch(n) == [1]
    assert index.current() == n == 2


def test_a_damaged_index_is_not_removed_with_its_pointer_lost():
    ingest_once()
    damaged = b"this is not a database at all" * 100
    for suffix in ("-wal", "-shm"):
        index.db_path(1).with_name(f"index-1.db{suffix}").unlink(missing_ok=True)
    index.db_path(1).write_bytes(damaged)
    index.pointer_path().unlink()
    with index.writer() as w:
        assert w.generation == 1
    assert index.db_path(1).read_bytes() == damaged


@pytest.mark.parametrize("steps", range(len(index.SCHEMA) + 1))
def test_a_first_index_cut_off_in_its_making_is_missing_until_it_is_finished(steps):
    index.index_dir().mkdir(parents=True)
    index.lock_path(1).touch()
    index.db_path(1).touch()
    conn = store.connect(index.db_path(1), create=False)
    store.migrate(conn, index.SCHEMA[:steps])     # it doesn't say yet which `redact` it is under
    conn.close()
    with pytest.raises(index.IndexMissing):
        index.open_read()
    with index.writer() as w:
        assert w.made_first and w.generation == 1
    with index.open_read() as reader:
        assert index.schema_version(reader.conn) == len(index.SCHEMA)
        assert index.stored_redact_version(reader.conn) == redact_version()
        assert index.keeps_delivered(reader.conn)


# -- a crash mid-rebuild --------------------------------------------------------------

def test_a_crash_mid_rebuild_leaves_the_pointer_and_the_next_child_removes_the_file():
    ingest_once("old text")
    crashed = Holder("""
        with index.writer() as w:
            with w.rebuilding():
                n, conn = w.new_generation()
                conn.execute("INSERT INTO rows (key, harness, session_id, kind, text) "
                             "VALUES ('x', 'claude', 's', 'user', 'half built')")
                print('ready', flush=True)
                os._exit(1)
    """)
    assert crashed.release() == 1
    assert index.current() == 1
    assert 2 in index.generations() and index.db_path(2).exists()
    with index.open_read() as reader:  # searches read the old generation meanwhile
        assert reader.generation == 1
    assert index.rebuild_running() is None  # the crash freed the lock
    ingest_once("after", key="k2")
    assert index.generations() == [1] and not index.db_path(2).exists()
    assert not index.lock_path(2).exists()


# -- the writer lock ------------------------------------------------------------------

def test_a_child_that_finds_the_writer_lock_held_gets_writer_busy_at_once():
    holder = Holder("""
        with index.writer():
            print('ready', flush=True)
            sys.stdin.read()
    """)
    try:
        started = time.monotonic()
        with pytest.raises(index.WriterBusy):
            with index.writer():
                pass
        assert time.monotonic() - started < 1.0
    finally:
        assert holder.release() == 0
    with index.writer():
        pass


def test_the_writer_lock_is_a_file_in_memorys_state_dir():
    from moxi_memory.settings import state_dir

    with index.writer():
        assert index.writer_lock_path() == state_dir() / "writer.lock"
        assert files.lock_held(index.writer_lock_path())
    assert not files.lock_held(index.writer_lock_path())


def test_readers_never_take_the_writer_lock(monkeypatch):
    ingest_once()
    holder = Holder("""
        with index.writer():
            print('ready', flush=True)
            sys.stdin.read()
    """)
    try:
        taken = []
        real = files.lock

        def watching(path, **kw):
            taken.append(str(path))
            return real(path, **kw)

        monkeypatch.setattr(files, "lock", watching)
        with index.open_read() as reader:
            assert reader.conn.execute("SELECT count(*) FROM rows").fetchone() == (1,)
        assert index.rebuild_running() is None
        assert taken == []
    finally:
        assert holder.release() == 0


# -- the rebuild lock and its entry ---------------------------------------------------

def test_a_running_rebuild_is_seen_with_its_start_time_and_process_id():
    ingest_once()
    holder = Holder("""
        with index.writer() as w:
            with w.rebuilding() as started:
                print('ready', flush=True)
                sys.stdin.read()
    """)
    try:
        running = index.rebuild_running()
        assert running is not None
        assert running.pid == holder.pid
        assert abs(running.started - time.time()) < 60
        with index.open_read() as reader:  # a search during a rebuild reads the old one
            assert reader.generation == 1
    finally:
        assert holder.release() == 0
    assert index.rebuild_running() is None
    conn = state.connect()
    try:
        assert state.read_entry(conn) is None  # cleared at the end
    finally:
        conn.close()


def test_with_no_rebuild_lock_file_no_rebuild_is_running():
    assert not index.rebuild_lock_path().exists()
    assert index.rebuild_running() is None


@pytest.mark.parametrize("whose", ["dead", "live"])
def test_a_crashed_rebuilds_entry_reads_as_none_and_the_next_child_clears_it(whose):
    ingest_once()
    if whose == "live":
        pid = os.getpid()  # a process id that belongs to a live process: this one
    else:
        done = subprocess.Popen([sys.executable, "-c", "pass"])
        done.wait()
        pid = done.pid  # a process id whose process has ended
    with files.lock(index.rebuild_lock_path(), timeout_s=0):
        pass  # the lock file is there, and free, as a crash leaves it
    conn = state.connect()
    try:
        state.write_entry(conn, time.time() - 600, pid)
        assert index.rebuild_running() is None
        ingest_once("more", key="k2")
        assert state.read_entry(conn) is None
    finally:
        conn.close()


def test_a_crashed_rebuild_child_frees_the_lock_and_leaves_its_entry():
    ingest_once()
    crashed = Holder("""
        with index.writer() as w:
            with w.rebuilding():
                print('ready', flush=True)
                os._exit(1)
    """)
    assert crashed.release() == 1
    conn = state.connect()
    try:
        assert state.read_entry(conn) is not None
        assert index.rebuild_running() is None
        ingest_once("more", key="k2")
        assert state.read_entry(conn) is None
    finally:
        conn.close()


def test_a_rebuild_waits_out_a_readers_moment_on_its_lock():
    with index.writer():
        pass
    with files.lock(index.rebuild_lock_path(), timeout_s=0):
        pass
    # A reader's test, caught in the middle.
    with files.shared_lock(index.rebuild_lock_path(), timeout_s=0):
        with index.writer() as w:
            with pytest.raises(files.LockTimeout):
                with w.rebuilding(wait=0.1):
                    pass
    with index.writer() as w:
        with w.rebuilding(wait=1.0) as started:
            assert started <= time.time()


# -- the session table beside the index -----------------------------------------------

def test_a_reader_attaches_the_session_table_read_only():
    import sqlite3

    from moxi_memory import table

    ingest_once()
    with index.open_read() as reader:
        assert not reader.attach_state()  # no state store yet: nothing attached, none made
    assert not state.path().exists()
    conn = state.connect()
    try:
        table.write_read(conn, "claude", "s1", newest=1.0, kind="scratch", settled=True)
    finally:
        conn.close()
    with index.open_read() as reader:
        assert reader.attach_state("st")
        kinds = reader.conn.execute(
            "SELECT rows.key, st.sessions.kind FROM rows JOIN st.sessions "
            "USING (harness, session_id)").fetchall()
        assert kinds == [("k1", "scratch")]
        with pytest.raises(sqlite3.OperationalError):
            reader.conn.execute("DELETE FROM st.sessions")
