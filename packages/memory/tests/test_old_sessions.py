"""Old sessions: when memory was set up is settled once, by setup or an ingest child, and
an update starts no read of old sessions where none had begun."""

import contextlib
import io
import os
import sqlite3
from types import SimpleNamespace

import pytest
from moxi import config, doctor, files, modules, store
from moxi.config import ConfigError
from moxi_sessions import api

from moxi_memory import importer, index, ingest, links, old_sessions, settings, setup, state

T = api.testing


#: The modules whose setup the core records as run here.
SET_UP = set()


@pytest.fixture(autouse=True)
def memory_is_set_up(monkeypatch):
    """No moment ahead: these tests settle it themselves, beside a core whose record of
    the setups it ran is `SET_UP`."""
    SET_UP.clear()
    monkeypatch.setattr(modules, "setup_ran", SET_UP.__contains__)


def by_setup():
    return old_sessions.settle(from_setup=True)


def by_child():
    """A whole child, so what it does before it settles would show. An index that is no
    database stops it after that."""
    with contextlib.suppress(sqlite3.DatabaseError):
        ingest.run("walk", asked=True, launcher=links.Link(links.NONE),
                   then=lambda args: None)
    return moment()


def moment():
    sc = state.connect()
    try:
        return state.read_first_setup(sc).moment
    finally:
        sc.close()


def switch():
    """The switch's value and where it comes from."""
    read = settings.read()
    return read[old_sessions.KEY], read.source(old_sessions.KEY)


def plant(word="planted"):
    t = T.ClaudeTranscript(api.root("claude"),
                           session_id="0190b000-0000-7000-8000-00000000c1a0")
    t.user(word)
    t.write()


# -- what shows an earlier memory, and a read of old sessions that had begun ----------------

def setup_ran():
    SET_UP.add("memory")


def store_from_before():
    """A state store from before it kept the moment, with a session in it."""
    old_conn = store.connect(state.path())
    try:
        store.migrate(old_conn, state.SCHEMA[:7])
        old_conn.execute("INSERT INTO sessions (harness, session_id, settled, newest, "
                         "written) VALUES ('claude', 's1', 0, 1.0, 1.0)")
        old_conn.commit()
    finally:
        old_conn.close()


def index_with(**meta):
    with index.writer() as w:
        conn = w.connect()
        try:
            for key, value in meta.items():
                index.meta_set(conn, key.replace("__", "."), value)
        finally:
            conn.close()


def damaged_index():
    index_with(first_read=1)
    index.db_path(index.current()).write_bytes(b"no index at all" * 400)


def index_with_no_schema():
    index_with(first_read=1)
    conn = sqlite3.connect(index.db_path(index.current()))
    conn.executescript("PRAGMA user_version = 0;")
    conn.close()


def index_with_no_meta():
    index_with(first_read=1)
    conn = sqlite3.connect(index.db_path(index.current()))
    conn.executescript("DROP TABLE meta;")
    conn.close()


def asked_before():
    setup_ran()
    sc = state.connect()
    state.ask(sc, "all")
    sc.close()


def rebuild_cut_off():
    setup_ran()
    sc = state.connect()
    state.write_unfinished(sc, 5.0)
    sc.close()


def rebuild_killed():
    """The entry a killed rebuild leaves, which the next child has yet to tidy."""
    setup_ran()
    sc = state.connect()
    state.write_entry(sc, 5.0, 1)
    sc.close()


def imported_beside_setup():
    setup_ran()
    index_with(first_read=1, **{importer.IMPORTED_KEY: "/exports/a"})


NOT_BEGUN = [setup_ran, store_from_before, index_with, damaged_index, index_with_no_schema,
             index_with_no_meta, imported_beside_setup]
BEGUN = [lambda: index_with(first_read=1), lambda: index_with(listed__claude=3), asked_before,
         rebuild_cut_off, rebuild_killed,
         lambda: index_with(first_read=1, listed__claude=3,
                            **{importer.IMPORTED_KEY: "/exports/a"})]
CALLERS = [by_setup, by_child]


def test_a_new_install_gets_the_moment_from_setup_and_the_switch_stays_on():
    assert by_setup() == moment() is not None
    assert switch() == (True, config.DEFAULT)


def test_children_before_setup_leave_nothing_and_setup_still_finds_a_new_install():
    plant()
    for _ in range(2):
        report = ingest.run("walk", asked=True, launcher=links.Link(links.NONE),
                            then=lambda args: pytest.fail("a child was started"))
        assert report.not_set_up and "isn't set up here yet" in report.line()
        assert index.current() is None and moment() is None
        assert state.peek() == (None, None)
    assert by_setup() is not None
    assert switch() == (True, config.DEFAULT)


def test_an_import_alone_is_no_sign_of_an_earlier_read():
    index_with(first_read=1, **{importer.IMPORTED_KEY: "/exports/a"})
    assert by_child() is None
    assert by_setup() is not None
    assert switch() == (True, config.DEFAULT)


@pytest.mark.parametrize("call", CALLERS)
@pytest.mark.parametrize("before", NOT_BEGUN)
def test_an_update_turns_the_switch_off_where_no_read_had_begun(before, call):
    before()
    assert call() == moment() is not None
    assert switch() == (False, config.FILE)
    [line] = config.history("memory", old_sessions.KEY)
    assert old_sessions.BY in str(line)


@pytest.mark.parametrize("call", CALLERS)
@pytest.mark.parametrize("before", BEGUN)
def test_an_update_leaves_the_switch_on_where_a_read_had_begun(before, call):
    before()
    assert call() == moment() is not None
    assert switch() == (True, config.DEFAULT)


@pytest.mark.parametrize("call", CALLERS)
@pytest.mark.parametrize("value", [True, False])
def test_a_switch_the_person_set_stays_as_it_is(value, call):
    setup_ran()
    config.set_value("memory", old_sessions.KEY, value, by="test")
    assert call() == moment() is not None
    assert switch() == (value, config.FILE)
    assert len(config.history("memory", old_sessions.KEY)) == 1


def test_the_moment_is_never_moved(monkeypatch):
    first = by_setup()
    monkeypatch.setattr(old_sessions, "time", SimpleNamespace(time=lambda: first + 1000))
    assert by_setup() == by_child() == first
    os.unlink(index.pointer_path())     # an index gone and made again changes nothing
    assert by_child() == first


# -- an index that can't be read just now ---------------------------------------------------

@contextlib.contextmanager
def lock_held():
    """The generation's lock, held as a child holds it while it removes one."""
    with files.lock(index.lock_path(index.current())):
        yield


@contextlib.contextmanager
def held_by_sqlite():
    """Another connection with the file to itself, so SQLite answers that it is busy."""
    conn = sqlite3.connect(index.db_path(index.current()), isolation_level=None)
    try:
        conn.execute("PRAGMA journal_mode = DELETE")
        conn.execute("BEGIN EXCLUSIVE")
        yield
    finally:
        conn.close()


@contextlib.contextmanager
def written_by_a_newer_memory():
    def set_version(version):
        conn = sqlite3.connect(index.db_path(index.current()), isolation_level=None)
        conn.execute(f"PRAGMA user_version = {version}")
        conn.close()

    set_version(len(index.SCHEMA) + 1)
    yield
    set_version(len(index.SCHEMA))


@pytest.mark.parametrize("cant_be_read", [lock_held, held_by_sqlite,
                                          written_by_a_newer_memory])
def test_an_index_that_cant_be_read_now_settles_nothing(cant_be_read):
    plant()
    setup_ran()
    index_with(first_read=1)
    with cant_be_read():
        assert ingest.main(["--walk"]) == 1
        assert ingest.RECORD in (settings.state_dir() / doctor.RECORDS_FILE).read_text()
        out = io.StringIO()
        assert setup.setup(out=out) == 1
        assert "can't record when memory was set up here" in out.getvalue()
        assert setup.SETUP_LINE in out.getvalue()
        assert setup.INGEST_LINE not in out.getvalue()
        assert moment() is None and switch() == (True, config.DEFAULT)
    assert not has_source()
    assert by_setup() == moment() is not None
    assert switch() == (True, config.DEFAULT)


def has_source():
    with index.open_read() as reader:
        return reader.conn.execute("SELECT 1 FROM sources").fetchone() is not None


def refuse_the_write(monkeypatch):
    def refused(*args, **kw):
        raise ConfigError(None, old_sessions.KEY, "can't be written", "free some room")

    monkeypatch.setattr(config, "set_value", refused)


def test_a_switch_that_cant_be_written_leaves_no_moment_and_the_next_call_tries_again():
    setup_ran()
    plant()
    with pytest.MonkeyPatch.context() as patch:
        refuse_the_write(patch)
        with pytest.raises(ConfigError):
            by_child()
        assert moment() is None and index.current() is None
        assert ingest.main(["--walk"]) == 1
        out = io.StringIO()
        assert setup.setup(out=out) == 1
        assert "can't record when memory was set up here" in out.getvalue()
        assert "can't be written" in out.getvalue() and setup.SETUP_LINE in out.getvalue()
        assert setup.INGEST_LINE not in out.getvalue()
        assert moment() is None
    assert by_child() is not None
    assert switch() == (False, config.FILE)


def test_a_switch_written_without_its_moment_is_left_and_the_moment_written():
    setup_ran()
    with pytest.MonkeyPatch.context() as patch:
        def killed(*args):
            raise KeyboardInterrupt

        patch.setattr(state, "write_moment", killed)
        with pytest.raises(KeyboardInterrupt):
            by_setup()
    assert moment() is None and switch() == (False, config.FILE)
    assert by_child() is not None
    assert len(config.history("memory", old_sessions.KEY)) == 1
