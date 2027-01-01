"""Old sessions: when memory was set up is settled once, by setup or an ingest child, and
an update starts no read of old sessions where none had begun; and with the switch off no
line from before that time enters the index, whatever starts the read, while what it holds
stays."""

import ast
import contextlib
import inspect
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import textwrap
import time
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import config, doctor, files, modules, store
from moxi.config import ConfigError
from moxi_sessions import api

from moxi_memory import api as memory_api
from moxi_memory import doctor as memory_doctor
from moxi_memory import (cli, clock, export, importer, index, ingest, links, old_sessions, recalls,
                         roots, rows, settings, setup, snapshot, start, state, table)

T = api.testing


#: An export's folder: a path with a drive on Windows, where the config takes no other.
EXPORTS = os.path.abspath("/exports/a")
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


def said_by_setup():
    out = io.StringIO()
    assert setup.setup(out=out) == 0
    return out.getvalue()


DOESNT_CHANGE_IT = "and this install doesn't change that"


@pytest.mark.parametrize("before", [setup_ran, store_from_before, damaged_index])
def test_setup_that_turns_old_sessions_off_says_that_the_update_did(before, spawned):
    before()
    said = said_by_setup()
    assert switch() == (False, config.FILE)
    assert (f"{setup.TURNED_OFF}, since no read of them had begun: memory doesn't read "
            f"sessions from before {clock.show(moment())}. New ones are read. To read the old "
            f"ones too: {old_sessions.ENABLE_LINE}") in said
    assert DOESNT_CHANGE_IT not in said and spawned == []
    again = said_by_setup()
    assert DOESNT_CHANGE_IT in again and setup.TURNED_OFF not in again


def test_setup_after_a_child_turned_old_sessions_off_says_it_changes_nothing(spawned):
    setup_ran()
    by_child()
    assert switch() == (False, config.FILE)
    said = said_by_setup()
    assert DOESNT_CHANGE_IT in said and old_sessions.ENABLE_LINE in said
    assert setup.TURNED_OFF not in said


def test_setup_doesnt_say_it_turned_off_what_the_person_did(spawned):
    setup_ran()
    config.set_value("memory", old_sessions.KEY, value=False, by="test")
    said = said_by_setup()
    assert DOESNT_CHANGE_IT in said and setup.TURNED_OFF not in said


def test_setup_that_turns_old_sessions_off_and_then_fails_says_both(monkeypatch):
    def refused(*args):
        raise OSError("no room for the moment")

    setup_ran()
    monkeypatch.setattr(state, "write_moment", refused)
    out = io.StringIO()
    assert setup.setup(out=out) == 1
    assert switch() == (False, config.FILE) and moment() is None
    assert "no room for the moment" in out.getvalue()
    assert setup.TURNED_OFF in out.getvalue() and old_sessions.ENABLE_LINE in out.getvalue()


def test_setup_that_turns_old_sessions_off_beside_an_import_says_so():
    setup_ran()
    config.set_value("memory", importer.FROM_KEY, EXPORTS, by="test")
    said = said_by_setup()
    assert switch() == (False, config.FILE)
    assert (f"{setup.TURNED_OFF}, so sessions from before {clock.show(moment())} are left "
            f"out then. To read the old ones too: {old_sessions.ENABLE_LINE}") in said
    assert "Old sessions are off too" in said_by_setup()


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


# -- with the switch off --------------------------------------------------------------------

HARNESSES = ["claude", "codex", "opencode", "pi", "grok", "muse", "antigravity", "copilot"]


@pytest.fixture
def moment_past(monkeypatch):
    """Memory was set up an hour ago, in a home with no launcher; the moment."""
    monkeypatch.setattr(links, "launcher", lambda: links.Link(links.NONE))
    at = time.time() - 3600
    sc = state.connect()
    state.write_moment(sc, at)
    sc.close()
    return at


def turn_switch(*, on):
    config.set_value("memory", old_sessions.KEY, on, by="test")


def run(mode="walk", harness=None, sid=None):
    """One child under the config as it is."""
    return ingest.run(mode, harness, sid, asked=mode == "walk",
                      launcher=links.Link(links.NONE), then=lambda args: None)


def read_subagents():
    config.set_value("memory", "index.include_subagents", value=True, by="test")


class Chat:
    """A made-up session of one harness, begun at `at`. `say` adds a prompt and an answer
    that hold a word, `at` or later, and writes the file. An OpenCode session goes into
    the database of the one it is `beside`."""

    def __init__(self, harness, at, serial=0, beside=None):
        from test_ingest_whole import session

        self.harness = harness
        root = api.root(harness)
        sid = f"0190b000-0000-7000-8000-00000000e1a{serial}"
        if harness == "opencode":
            self.db = T.OpenCodeDb(os.path.dirname(root),
                                   start=at) if beside is None else beside.db
            self.made = self.db.session(at=at)
            sid = self.made.id
        elif harness == "codex":
            self.made = T.CodexRollout(root, thread_id=sid, start=at)
            self.made.turn()
        elif harness == "claude":
            self.made = T.ClaudeTranscript(root, session_id=sid, start=at)
            self.made._count = serial * 1000        # no two sessions share a line's id
        elif harness == "pi":
            self.made = T.PiSession(root, session_id=sid, start=at)
        else:
            self.made = session(harness, session_id=sid, start=at)
        self.sid = sid

    def say(self, word, at=None):
        made = self.made
        if at is not None and self.harness == "opencode":
            self.db.clock = int(at * 1000)
        elif at is not None:
            made.clock = at
        if self.harness == "opencode":
            made.user(f"{word} question")
            answer = made.assistant()
            answer.text(f"{word} answer")
            answer.complete()
            made.update()               # OpenCode stamps the session with each message
            self.db.write()
            return self
        if self.harness == "codex":
            made.turn(turn_id=turn_begun(made.clock))
        if self.harness in ("claude", "codex", "pi"):
            made.user(f"{word} question")
            made.assistant(f"{word} answer")
        else:
            made.turn(word)
        made.write()
        return self


def turn_begun(at):
    """A turn id as Codex makes one at `at`: a UUID that opens with the time."""
    made = f"{int(at * 1000):012x}7{'0' * 3}8{'0' * 15}"
    return str(uuid.UUID(made))


def held_words(*words):
    """Those of `words` the index holds in a row or a tail."""
    with index.open_read() as reader:
        texts = [text for (text,) in reader.conn.execute(
            "SELECT text FROM rows UNION ALL SELECT text FROM tails")]
    return {word for word in words if any(word in text for text in texts)}


def table_sessions():
    sc = state.connect()
    try:
        return {sid for (sid,) in sc.execute("SELECT session_id FROM sessions")}
    finally:
        sc.close()


def first_read():
    with index.open_read() as reader:
        return index.meta_get(reader.conn, "first_read")


def test_a_turn_reads_its_session_at_normal_priority_then_finishes_the_first_read(
        moment_past, monkeypatch, spawned):
    from moxi import proc

    turn = Chat("claude", moment_past + 60).say("turnword")
    other = Chat("claude", moment_past - 60, serial=1).say("otherword")
    events = []

    def lower_priority():
        events.append(held_words("turnword", "otherword"))
        return False

    monkeypatch.setattr(proc, "lower_priority", lower_priority)
    monkeypatch.setattr(sys, "argv", ["moxi-memory-ingest", "--turn", "claude", turn.sid])
    assert ingest.main() == 0
    assert events == [{"turnword"}]
    assert held_words("turnword", "otherword") == {"turnword", "otherword"}
    assert first_read() == "1" and spawned == [["--walk"]]

    # The follow-up catches a session changed while the first read held the lock.
    other.say("lateword")
    file_at = time.time() + 60
    os.utime(other.made.path, (file_at, file_at))
    monkeypatch.setattr(sys, "argv", ["moxi-memory-ingest", *spawned.pop()])
    assert ingest.main() == 0
    assert events == [{"turnword"}, {"turnword", "otherword"}]
    assert held_words("lateword") == {"lateword"} and spawned == []


@pytest.mark.parametrize("is_on", [True, False])
def test_a_turn_with_the_first_read_done_only_reads_its_own_session(
        is_on, moment_past, monkeypatch, spawned):
    turn_switch(on=is_on)
    run()
    turn = Chat("claude", moment_past + 60).say("turnword")
    Chat("claude", moment_past + 60, serial=1).say("otherword")

    def no_walk(*args, **kwargs):
        pytest.fail("a turn after the first read must skip the walk")

    monkeypatch.setattr(ingest.Ingest, "walk", no_walk)
    report = ingest.run("turn", "claude", turn.sid, before_walk=no_walk)
    assert report.sources == 1 and spawned == []
    assert held_words("turnword", "otherword") == {"turnword"}


@pytest.fixture
def root_offline(monkeypatch):
    """A live root that can't be listed, even though no file is visible under its path."""
    real = api.corpus
    calls = []

    def offline(harness, **kwargs):
        if harness == "codex":
            calls.append(harness)
            return (api.Listing(harness, str(api.root(harness)), ok=False,
                                reason="permission denied"),)
        return real(harness, **kwargs)

    monkeypatch.setattr(api, "corpus", offline)
    return calls


@pytest.mark.parametrize("wall_elapsed_s, elapsed_s, tries", [
    (3599, 3599, 1), (3600, 3600, 2), (-1, 60, 2), (3300, 3600, 2),
])
def test_an_unfinished_walk_pauses_turn_walks_for_an_hour(
        wall_elapsed_s, elapsed_s, tries, root_offline, moment_past, monkeypatch):
    # Whole seconds keep the elapsed ages exact at the pause boundary.
    now = 1_800_000_000.0
    ticks = 1000.0
    monkeypatch.setattr(ingest, "time",
                        SimpleNamespace(time=lambda: now, monotonic=lambda: ticks))
    run()
    assert first_read() == "0"
    now += wall_elapsed_s
    ticks += elapsed_s
    turn = Chat("claude", moment_past + 60).say("turnword")
    run("turn", "claude", turn.sid)
    assert len(root_offline) == tries
    assert held_words("turnword") == {"turnword"}


@pytest.mark.parametrize("mode", ["gone", "walk", "all"])
def test_only_turns_wait_for_the_pause(mode, root_offline, moment_past):
    run()
    run(mode, *(("claude", "session") if mode == "gone" else ()))
    assert len(root_offline) == 2 and first_read() == "0"


def test_a_killed_walk_leaves_no_pause_for_the_next_turn(
        root_offline, moment_past, monkeypatch):
    run()
    with monkeypatch.context() as patch:
        def killed(*args, **kwargs):
            raise KeyboardInterrupt

        patch.setattr(ingest.Ingest, "walk", killed)
        with pytest.raises(KeyboardInterrupt):
            run()
    run("turn", "claude", "session")
    assert len(root_offline) == 2


def test_a_walk_kept_out_by_the_writer_lock_leaves_no_pause(
        root_offline, moment_past):
    with index.writer():
        assert finds_the_lock_held("--walk")
    run("turn", "claude", "session")
    assert len(root_offline) == 1


@pytest.mark.parametrize("absent", [True, False])
def test_a_missing_or_empty_live_root_finishes_the_read_but_is_listed_whole_on_return(
        absent, moment_past, tmp_path):
    turn_switch(on=False)
    first = Chat("claude", moment_past + 60).say("earlierword")
    run()
    live = Path(api.root("claude"))
    returned = Chat("claude", moment_past - 60, serial=1).say("restoredword")
    file_at = moment_past - 60
    os.utime(returned.made.path, (file_at, file_at))
    moved = tmp_path / "away"
    live.rename(moved)
    if not absent:
        live.mkdir()

    turn_switch(on=True)
    report = run()
    assert report.finished_first_read
    with index.open_read() as reader:
        [rec] = [r for r in roots.read(reader.conn, "claude") if r.held_in == "live"]
        assert not rec.answered and not rec.listed_whole and rec.last_walk_at is None
    assert held_words("earlierword") == {"earlierword"} and first.sid in table_sessions()
    if not absent:
        live.rmdir()
    moved.rename(live)
    run()
    assert held_words("restoredword") == {"restoredword"}

def by_child_with(*args):
    return lambda old, new: ingest.main(list(args))


def each_session(start_one):
    """A path that reads one session: run on the old one and on the new one."""
    def path(old, new):
        for chat in (old, new):
            start_one(chat.harness, chat.sid)
    return path


def waiting_request(kind):
    def path(old, new):
        sc = state.connect()
        state.ask(sc, kind)
        sc.close()
        ingest.main(["--waiting"])
    return path


def waiting_removal(old, new):
    ask_removal()
    ingest.main(["--waiting"])


def event(name):
    return lambda harness, sid: start.fire(
        SimpleNamespace(event=name, harness=harness, session_id=sid))


#: Every way a read starts, each with how the test runs it: the child's modes, what
#: `moxi_memory.start` offers, and the kinds of request that can wait.
PATHS = {
    ("child", "turn"): each_session(lambda h, sid: ingest.main(["--turn", h, sid])),
    ("child", "gone"): each_session(lambda h, sid: ingest.main(["--gone", h, sid])),
    ("child", "walk"): by_child_with("--walk"),
    ("child", "all"): by_child_with("--all"),
    ("child", "rebuild"): by_child_with("--rebuild"),
    ("child", "relabel"): by_child_with("--relabel"),
    ("child", "waiting"): waiting_request("walk"),
    ("child", "waiting", "for a removal"): waiting_removal,
    ("setup", "first_ingest"): lambda old, new: said_by_setup(),
    ("start", "spawn"): lambda old, new: start.spawn(["--walk", "--asked"]),
    ("start", "start_turn"): each_session(start.start_turn),
    ("start", "start_gone"): each_session(start.start_gone),
    ("start", "start_walk"): lambda old, new: start.start_walk(asked=True),
    ("start", "start_all"): lambda old, new: start.start_all(),
    ("start", "start_rebuild"): lambda old, new: start.start_rebuild(relabel=True),
    ("start", "start_waiting"): waiting_request("all"),
    ("start", "stored"): lambda old, new: start.stored(old.harness, [old.sid]),
    ("start", "fire"): each_session(event("gone")),
    **{("kind", kind): waiting_request(kind) for kind in state.KINDS},
}


def test_every_way_a_read_starts_has_its_test():
    modes = set(re.findall(r"--([a-z]+)", ingest._parser().format_usage())) - {"asked"}
    started = {name for name in start.__all__ if inspect.isfunction(getattr(start, name))}
    assert {path[:2] for path in PATHS} == ({("child", mode) for mode in modes}
                          | {("setup", "first_ingest")}
                          | {("start", name) for name in started}
                          | {("kind", kind) for kind in state.KINDS})


@pytest.mark.parametrize("path", PATHS, ids="-".join)
def test_with_the_switch_off_no_old_session_is_read_whatever_starts_it(
        path, moment_past, monkeypatch):
    monkeypatch.setattr(start, "spawn", ingest.main)
    turn_switch(on=False)
    old = Chat("claude", moment_past - 9000).say("oldword")
    new = Chat("claude", moment_past + 60, serial=1).say("newword")
    PATHS[path](old, new)
    assert held_words("oldword", "newword") == {"newword"}
    assert table_sessions() == {new.sid}


#: The functions that make rows of a transcript or write any, each with why no old line
#: gets in by it.
MAKES_ROWS = {
    "ingest.py read_source": "its policy leaves old lines out",
    "ingest.py _gather": "its policy leaves old lines out",
}
WRITES_ROWS = {
    "ingest.py _put_exactly": "what `convert` made",
    "ingest.py _write": "what `convert` made",
    "ingest.py _put_copies": "a copy of what the index held",
    "importer.py _insert": "the export the person named",
    "snapshot_index.py purge": "only tidies the text tables of a snapshot's copy",
}


def functions_that(matches):
    """Each function of the package holding a syntax node `matches` takes, the innermost,
    as `<file> <name>`."""
    found = set()
    for path in sorted(Path(ingest.__file__).parent.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        within = {}
        for outer in ast.walk(tree):       # an inner function comes after its outer one
            if isinstance(outer, (ast.FunctionDef, ast.AsyncFunctionDef)):
                within.update(dict.fromkeys(ast.walk(outer), outer.name))
        found |= {f"{path.name} {within.get(node)}" for node in ast.walk(tree)
                  if matches(node)}
    return found


def test_only_the_listed_functions_make_rows_of_a_transcript():
    def reads(node):
        return isinstance(node, ast.Call) and (
            getattr(node.func, "attr", getattr(node.func, "id", None))
            in ("convert", "records_since"))

    assert functions_that(reads) == set(MAKES_ROWS)


def test_only_the_listed_functions_write_rows():
    def writes(node):
        if isinstance(node, ast.JoinedStr):
            text = "".join(part.value if isinstance(part, ast.Constant) else "{}"
                           for part in node.values)
        else:
            text = node.value if isinstance(node, ast.Constant) else None
        return isinstance(text, str) and re.search(
            r"(INSERT|REPLACE)[A-Z ]* INTO (rows|tails|\{\})", text) is not None

    found = functions_that(writes)
    assert {name for name in found if not name.startswith("index.py")} == set(WRITES_ROWS)


@pytest.mark.parametrize("harness", HARNESSES)
def test_a_session_that_crosses_the_moment_is_read_from_it_on(harness, moment_past):
    turn_switch(on=False)
    chat = Chat(harness, moment_past - 9000).say("beforeword")
    chat.say("afterword", moment_past + 60)
    run()
    assert held_words("beforeword", "afterword") == {"afterword"}
    assert table_sessions() == {chat.sid} and first_read() == "1"
    turn_switch(on=True)                    # and opening the gate reads the rest
    run()
    assert held_words("beforeword", "afterword") == {"beforeword", "afterword"}
    assert first_read() == "1"


@pytest.mark.parametrize("mode", ["walk", "all", "gone"])
@pytest.mark.parametrize("harness", HARNESSES)
def test_what_was_read_before_the_switch_went_off_stays(harness, mode, moment_past):
    chat = Chat(harness, moment_past - 9000).say("beforeword")
    run()
    turn_switch(on=False)
    chat.say("afterword", time.time() + 60)      # after the walk above
    run(mode, *((harness, chat.sid) if mode == "gone" else ()))
    assert held_words("beforeword", "afterword") == {"beforeword", "afterword"}


def test_an_old_session_opened_by_name_gets_no_row_in_the_session_table(moment_past):
    turn_switch(on=False)
    old = Chat("claude", moment_past - 9000).say("oldword")
    run("turn", "claude", old.sid)
    assert held_words("oldword") == set() and table_sessions() == set()


def test_a_secret_file_read_before_the_moment_gives_no_tail_after_it(moment_past):
    turn_switch(on=False)
    t = T.ClaudeTranscript(api.root("claude"), start=moment_past - 60)
    call = t.request().tool_use("Read", {"file_path": "/work/project/.env"})
    t.clock = moment_past + 60
    t.tool_result(call, "hiddenword")
    t.user("newword")
    t.write()
    run()
    assert held_words("hiddenword", "newword") == {"newword"}


def test_a_read_cut_off_after_the_switch_went_on_goes_on(moment_past, monkeypatch):
    """The marked index is opened in one step, so a kill before the walk ends leaves the
    next walk to read the rest."""
    turn_switch(on=False)
    chats = [Chat("claude", moment_past - 9000 + n, serial=n).say(f"old{n}word")
             for n in range(3)]
    run()
    with index.open_read() as reader:
        assert old_sessions.is_marked(reader.conn)
    turn_switch(on=True)
    real, read = ingest.Ingest.read_source, []

    def killed_at_the_second(self, *args, **kw):
        if read:
            raise KeyboardInterrupt
        read.append(real(self, *args, **kw))

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(ingest.Ingest, "read_source", killed_at_the_second)
        with pytest.raises(KeyboardInterrupt):
            run()
    assert first_read() == "0"
    with index.open_read() as reader:
        assert not old_sessions.is_marked(reader.conn)
        assert not any(rec.listed_whole for recs in roots.read_all(reader.conn).values()
                       for rec in recs)
    assert len(held_words("old0word", "old1word", "old2word")) == 1
    run()
    assert held_words("old0word", "old1word", "old2word") == {
        "old0word", "old1word", "old2word"}
    assert table_sessions() == {chat.sid for chat in chats} and first_read() == "1"


# -- which lines are old --------------------------------------------------------------------

def thread_id(serial):
    return f"0190b000-0000-7000-8000-0000000c0de{serial}"


def codex_thread(serial, at, word=None, **meta):
    """A Codex thread begun at `at` that says `word`, line 1 holding `meta` too."""
    t = T.CodexRollout(api.root("codex"), thread_id=thread_id(serial), start=at,
                       meta_fields=meta)
    t.turn()
    if word is not None:
        t.user(f"{word} question")
        t.assistant(f"{word} answer")
    t.write()
    return t


SPAWNED = {"subagent": {"thread_spawn": {"parent_thread_id": thread_id(1), "depth": 1}}}
POINTS = {"history_base": {"thread_id": thread_id(1), "ordinal": 4}}


@pytest.mark.parametrize("above, meta, is_in", [
    ("old", {"forked_from_id": thread_id(1)}, False),
    ("new", {"forked_from_id": thread_id(1)}, True),
    ("missing", {"forked_from_id": thread_id(1)}, False),
    ("with no time", {"forked_from_id": thread_id(1)}, False),
    ("old", {"forked_from_id": thread_id(1), **POINTS}, True),
    ("old", {"forked_from_id": thread_id(1), **POINTS,
             "subagent_history_start_ordinal": 9}, False),
    ("old", {"source": SPAWNED, "subagent_history_start_ordinal": 9}, False),
    ("new", {"source": SPAWNED, "subagent_history_start_ordinal": 9}, True),
    ("old", {"source": SPAWNED}, True),
    ("new", {"subagent_history_start_ordinal": 9}, False),
], ids=["a fork of an old one", "a fork of a new one", "a fork of one that is gone",
        "a fork of one with no time", "a fork that points", "a fork that points and copies",
        "a spawned copy of an old one", "a spawned copy of a new one",
        "a spawned one with no copy", "a copy that names none"])
def test_a_codex_thread_that_can_hold_copies_goes_by_the_threads_above(
        above, meta, is_in, moment_past):
    turn_switch(on=False)
    if above != "missing":
        codex_thread(1, moment_past + (-9000 if above == "old" else 10),
                     **({"timestamp": None} if above == "with no time" else {}))
    codex_thread(2, moment_past + 60, "forkedword", **meta)
    read_subagents()
    run()
    assert held_words("forkedword") == ({"forkedword"} if is_in else set())


@pytest.mark.parametrize("mode", ["walk", "turn"])
@pytest.mark.parametrize("top_at, is_in", [(-9000, False), (10, True)])
def test_a_fork_of_a_fork_goes_by_the_thread_at_the_top(top_at, is_in, mode, moment_past):
    turn_switch(on=False)
    codex_thread(1, moment_past + top_at)
    codex_thread(2, moment_past + 20, "middleword", forked_from_id=thread_id(1))
    codex_thread(3, moment_past + 30, "forkedword", forked_from_id=thread_id(2))
    for serial in (3, 2):
        run(mode, *(("codex", thread_id(serial)) if mode == "turn" else ()))
    words = {"middleword", "forkedword"}
    assert held_words(*words) == (words if is_in else set())


def test_a_fork_of_an_imported_codex_thread_is_left_out(moment_past):
    """Its lines are another harness's, copied when it was imported."""
    turn_switch(on=False)
    t = T.CodexRollout(api.root("codex"), thread_id=thread_id(1), start=moment_past + 10,
                       imported=True)
    t.turn()
    t.write()
    codex_thread(2, moment_past + 60, "forkedword", forked_from_id=thread_id(1))
    run()
    assert held_words("forkedword") == set()


def test_codex_forks_that_name_each_other_are_left_out(moment_past):
    turn_switch(on=False)
    codex_thread(1, moment_past + 10, "firstword", forked_from_id=thread_id(2))
    codex_thread(2, moment_past + 20, "secondword", forked_from_id=thread_id(1))
    run()
    assert held_words("firstword", "secondword") == set()


def test_opening_the_gate_reads_a_fork_left_out_whole(moment_past):
    turn_switch(on=False)
    codex_thread(1, moment_past - 9000)
    codex_thread(2, moment_past + 60, "forkedword", forked_from_id=thread_id(1))
    run()
    turn_switch(on=True)
    run()
    assert held_words("forkedword") == {"forkedword"}


def test_an_opencode_call_is_as_old_as_the_message_it_stands_in(moment_past):
    """A fork copies a message with its own time and gives its calls the time of the
    copy."""
    turn_switch(on=False)
    db = T.OpenCodeDb(os.path.dirname(api.root("opencode")), start=moment_past + 60)
    made = db.session()
    for word, at in (("copied", moment_past - 9000), ("fresh", moment_past + 70)):
        made.user(f"{word}prompt", at=at)
        answer = made.assistant(at=at)
        answer.tool("bash", {"command": f"{word}call"}, output=f"{word}output",
                    at=moment_past + 80)
        answer.complete()
    made.update()
    db.write()
    run()
    words = [f"{word}{part}" for word in ("copied", "fresh")
             for part in ("prompt", "call", "output")]
    assert held_words(*words) == {"freshprompt", "freshcall", "freshoutput"}
    turn_switch(on=True)
    run()
    assert held_words(*words) == set(words)


def test_an_opencode_call_with_no_message_before_it_is_left_out(moment_past):
    turn_switch(on=False)
    db = T.OpenCodeDb(os.path.dirname(api.root("opencode")), start=moment_past + 60)
    made = db.session()
    broken = made.assistant()
    broken.tool("bash", {"command": "orphancall"}, output="orphanoutput")
    broken.row["data"] = "no json"
    db.put("message", broken.row)
    made.user("freshprompt")
    db.write()
    run()
    assert held_words("orphancall", "orphanoutput", "freshprompt") == {"freshprompt"}


def without_time(line):
    entry = json.loads(line)
    return json.dumps({key: value for key, value in entry.items()
                       if key not in ("created_at", "timestamp")})


@pytest.mark.parametrize("harness", ["claude", "antigravity"])
@pytest.mark.parametrize("begun, untimed, held", [
    (60, "last", {"firstword", "lastword"}),
    (-9000, "last", set()),
    (60, "first", {"antigravity": {"lastword"}, "claude": {"firstword", "lastword"}}),
])
def test_a_line_with_no_time_goes_by_its_sessions_start(
        harness, begun, untimed, held, moment_past):
    """Claude Code's start is its first time wherever it stands among the first lines;
    where a file is read whole only the very first line's time says when it began."""
    turn_switch(on=False)
    chat = Chat(harness, moment_past + begun).say("firstword")
    count = len(chat.made.lines)
    chat.say("lastword")
    lines = chat.made.lines
    chat.made.lines[:] = [
        without_time(line) if (n < count) == (untimed == "first") else line
        for n, line in enumerate(lines)]
    chat.made.write()
    run()
    assert held_words("firstword", "lastword") == (
        held if isinstance(held, set) else held[harness])


@contextlib.contextmanager
def root_gone(tmp_path):
    grok_dir, away = Path(api.root("grok")), tmp_path / "away"
    grok_dir.rename(away)
    yield
    away.rename(grok_dir)


@contextlib.contextmanager
def sessions_too_old(tmp_path):
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(ingest, "reader_is_right", lambda harness: harness != "grok")
        yield


@pytest.mark.parametrize("cant_read", [root_gone, sessions_too_old])
def test_a_rebuild_with_the_switch_on_hides_nothing_left_out_before(
        cant_read, moment_past, tmp_path):
    """What it copies from a marked index, of a harness it can't read, is read from its
    start once the harness can be read."""
    turn_switch(on=False)
    chat = Chat("grok", moment_past - 9000).say("beforeword")
    chat.say("afterword", moment_past + 60)
    run()
    turn_switch(on=True)
    with cant_read(tmp_path):
        run("rebuild")
        assert held_words("beforeword", "afterword") == {"afterword"}
    run()
    assert held_words("beforeword", "afterword") == {"beforeword", "afterword"}


# -- a rebuild with the switch off ----------------------------------------------------------

def table_row(harness, sid):
    sc = state.connect()
    try:
        return table.row(sc, harness, sid)
    finally:
        sc.close()


def held():
    """Every row, tail and secret-path call the index holds, without the rows' numbers."""
    with index.open_read() as reader:
        return {name: sorted((tuple(row)[skipped:] for row in reader.conn.execute(
                    f"SELECT * FROM {name}")), key=repr)
                for name, skipped in (("rows", 1), ("tails", 1), ("secret_calls", 0))}


def make_versioned(monkeypatch):
    monkeypatch.setattr(rows, "redact_version", lambda: 10_000)


@pytest.fixture(params=["rebuild", "relabel", "version rebuild"])
def rebuild(request, monkeypatch):
    """One rebuild of each kind."""
    def go():
        if request.param == "version rebuild":
            make_versioned(monkeypatch)
        return run("relabel" if request.param == "relabel" else "rebuild")
    return go


@pytest.mark.parametrize("harness", HARNESSES)
def test_a_rebuild_keeps_what_was_read_of_old_sessions(harness, rebuild, moment_past):
    """One session that ended before the moment and one that crosses it, their rows,
    tails and entries in the session table."""
    old = Chat(harness, moment_past - 9000).say("oldword")
    if harness != "opencode":           # one database holds every session of the test
        crosses = Chat(harness, moment_past - 5000, serial=1)
        os.utime(old.made.path, (moment_past - 8000,) * 2)
    else:
        crosses = old
    crosses.say("beforeword").say("afterword", moment_past + 60)
    run()
    sc = state.connect()
    table.write_identity(sc, harness, old.sid, "a name")
    sc.close()
    before, entry = held(), table_row(harness, old.sid)
    turn_switch(on=False)
    report = rebuild()
    assert held() == before and any(before["rows"])
    after = table_row(harness, old.sid)
    assert (after.identity, after.label, after.kind, after.newest) == (
        "a name", entry.label, entry.kind, entry.newest)
    assert report.dropped == 0
    assert table_sessions() == {old.sid, crosses.sid} and first_read() == "1"
    crosses.say("laterword", time.time() + 60)
    run()
    words = {"oldword", "beforeword", "afterword", "laterword"}
    assert held_words(*words) == words
    turn_switch(on=True)
    run()
    assert held_words(*words) == words


# -- a rebuild that can't read the index in use ---------------------------------------------

@contextlib.contextmanager
def damaged_now():
    index.db_path(index.current()).write_bytes(b"no index at all" * 400)
    yield


@contextlib.contextmanager
def held_by_another():
    """The generation's lock, held by another process."""
    from test_index import WAIT, Holder

    holder = Holder("from moxi import files\n"
                    f"with files.lock(index.lock_path({index.current()})):\n"
                    + textwrap.indent(WAIT, "    "))
    try:
        yield
    finally:
        holder.release()


CANT_READ = [held_by_another, held_by_sqlite, written_by_a_newer_memory]


def old_gone_and_new(moment):
    """An old session, one whose file is gone since it was read, and a new one, all read."""
    old = Chat("claude", moment - 9000).say("oldword")
    gone = Chat("claude", moment - 8000, serial=1).say("goneword")
    new = Chat("claude", moment + 60, serial=2).say("newword")
    run()
    os.remove(gone.made.path)
    return old, gone, new


def waiting():
    return state.peek()[0]


def recorded():
    return (settings.state_dir() / doctor.RECORDS_FILE).read_text(encoding="utf-8")


@pytest.mark.parametrize("mode", ["rebuild", "relabel"])
@pytest.mark.parametrize("cant_read", CANT_READ)
def test_with_the_switch_off_a_rebuild_leaves_an_index_it_cant_read(
        cant_read, mode, moment_past, spawned, capsys):
    old_gone_and_new(moment_past)
    turn_switch(on=False)
    before, generation = held(), index.current()
    with cant_read():
        assert ingest.main([f"--{mode}"]) == 1
        assert "it stays as it is" in capsys.readouterr().err
        assert old_sessions.ENABLE_LINE in recorded()
        assert index.current() == generation and index.generations() == [generation]
    assert spawned == [] and held() == before
    if cant_read is written_by_a_newer_memory:
        assert waiting() is None and old_sessions.UPDATE_LINE in recorded()
    else:
        assert waiting().kind == mode


@pytest.mark.parametrize("cant_read", [*CANT_READ, damaged_now])
def test_with_the_switch_on_a_rebuild_replaces_an_index_it_cant_read(
        cant_read, moment_past, spawned):
    old_gone_and_new(moment_past)
    generation = index.current()
    with cant_read():
        assert ingest.main(["--rebuild"]) == 0
        assert index.current() > generation
        assert held_words("oldword", "goneword", "newword") == {"oldword", "newword"}
    assert waiting() is None


def test_with_the_switch_off_a_rebuild_replaces_a_damaged_index(moment_past, spawned):
    old_gone_and_new(moment_past)
    turn_switch(on=False)
    with damaged_now():
        assert ingest.main(["--rebuild"]) == 0
    assert held_words("oldword", "goneword", "newword") == {"newword"}
    turn_switch(on=True)
    run()
    assert held_words("oldword", "goneword", "newword") == {"oldword", "newword"}


def test_a_rebuild_stopped_by_a_lock_reads_what_is_new_and_runs_after_a_later_child(
        moment_past):
    old_gone_and_new(moment_past)
    turn_switch(on=False)
    generation, follow = index.current(), Followed()
    Chat("claude", time.time() + 60, serial=3).say("laterword")
    with lock_held():
        with pytest.raises(old_sessions.IndexStays):
            follow.run("rebuild")
        assert follow.started == []
        asked = waiting()
        follow.run("turn", "claude", "0190b000-0000-7000-8000-00000000e1a2")
        assert follow.started == [["--waiting"]]
        with pytest.raises(old_sessions.IndexStays):
            follow.run("waiting")
        assert follow.started == [["--waiting"]] and waiting() == asked
    words = {"oldword", "goneword", "newword", "laterword"}
    assert index.current() == generation and held_words(*words) == words
    follow.run("waiting")
    assert index.current() > generation and held_words(*words) == words
    assert waiting() is None and follow.started == [["--waiting"], ["--walk"]]


def test_what_was_asked_while_a_rebuild_stopped_is_started(moment_past, monkeypatch):
    old_gone_and_new(moment_past)
    turn_switch(on=False)
    follow, real = Followed(), old_sessions.why_it_stays

    def asked_meanwhile(*args):
        sc = state.connect()
        state.ask(sc, "walk")
        sc.close()
        return real(*args)

    monkeypatch.setattr(old_sessions, "why_it_stays", asked_meanwhile)
    with lock_held(), pytest.raises(old_sessions.IndexStays):
        follow.run("rebuild")
    assert follow.started == [["--waiting"]] and waiting().kind == "rebuild"


@pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0,
                    reason="a file's mode keeps nobody out here")
@pytest.mark.parametrize("closed", [index.db_path, index.lock_path])
def test_a_rebuild_leaves_an_index_it_may_not_open(closed, moment_past, spawned, capsys):
    old_gone_and_new(moment_past)
    turn_switch(on=False)
    before, generation = held(), index.current()
    path = closed(generation)
    mode = path.stat().st_mode
    path.chmod(0)
    try:
        assert memory(capsys, "reindex")[0] == 1 and spawned == []
        assert ingest.main(["--rebuild"]) == 1
    finally:
        path.chmod(mode)
    assert index.current() == generation and held() == before
    assert waiting().kind == "rebuild"


@pytest.mark.parametrize("on", [True, False])
@pytest.mark.parametrize("mode", ["--walk", "--rebuild"])
def test_no_child_replaces_an_index_whose_pointer_it_cant_read(mode, on, moment_past, spawned,
                                                              capsys):
    old_gone_and_new(moment_past)
    turn_switch(on=on)
    before, generation, pointer = held(), index.current(), index.pointer_path()
    aside = pointer.with_name("aside")
    pointer.rename(aside)
    pointer.mkdir()
    assert ingest.main([mode]) == 1
    if not on:
        assert memory(capsys, "reindex")[0] == 1 and spawned == []
    pointer.rmdir()
    aside.rename(pointer)
    assert index.current() == generation and held() == before


def something_else_in_its_place(pointer):
    pointer.unlink()
    pointer.mkdir()


def lost_beside_two_indexes(pointer):
    in_use = index.current()
    shutil.copy(index.db_path(in_use), index.db_path(in_use + 1))
    pointer.unlink()


@pytest.mark.parametrize("spoil", [something_else_in_its_place, lost_beside_two_indexes])
@pytest.mark.parametrize("on", [True, False])
def test_what_cant_read_the_pointer_names_it_and_no_rebuild(on, spoil, moment_past, spawned,
                                                            capsys):
    """No rebuild starts there, so none is the way out: the file is."""
    old_gone_and_new(moment_past)
    turn_switch(on=on)
    pointer = index.pointer_path()
    spoil(pointer)
    for argv in (["reindex"], ["ingest"], ["ingest", "--all"], ["search", "newword"],
                 ["weigh", "newword"], ["status"]):
        code, out, err = memory(capsys, *argv)
        assert code == 1 and str(pointer) in out + err, argv
        assert "reindex` " not in out + err and old_sessions.ENABLE_LINE not in out + err, argv
    assert memory(capsys, "old-sessions", "disable")[0] == 0
    said = said_by_setup()
    assert str(pointer) in said and "New ones are read" not in said
    code, out, err = memory(capsys, "old-sessions", "enable")
    assert code == 1 and str(pointer) in err and "didn't start" in err and out == ""
    turn_switch(on=on)
    assert spawned == []
    walked = next(row for row in memory_doctor.rows() if row.name == "folders")
    assert "can't be read" in walked.detail
    said = {row.name: row for row in memory_doctor.rows() if row.name in ("index", "ingest")}
    assert str(pointer) in said["index"].detail and "can't be read" in said["ingest"].detail
    assert "no index yet" not in said["ingest"].detail
    assert said["index"].problem == ("The file that names the index in use cannot be read, "
                                     "so memory reads and builds nothing")
    assert said["ingest"].problem == ("No session can be read into the index, as the index "
                                      "cannot be read")
    for row in said.values():
        assert row.fix == row.fix_words == "Make the file the detail names readable again"
        assert row.fix_command is None and old_sessions.REINDEX_LINE not in row.detail


@pytest.mark.parametrize("step", ["_keep_left_out", "copy_unread", "rebuild_waiting"])
def test_an_index_locked_while_a_rebuild_runs_stays(step, moment_past, monkeypatch, capsys,
                                                    spawned):
    """Another connection takes the file for itself between two reads of the old index."""
    old, gone, _ = old_gone_and_new(moment_past)
    old.say("afterword", moment_past + 90)      # so the rebuild opens it and meets old lines
    run()
    turn_switch(on=False)
    before, generation = held(), index.current()
    real = getattr(ingest.Ingest, step)

    class Busy:
        """The old index, whose next read finds the file held."""

        def execute(self, *args):
            exc = sqlite3.OperationalError("database is locked")
            exc.sqlite_errorcode = sqlite3.SQLITE_BUSY
            raise exc

    def then_held(self, *args):
        if self.rebuilding:
            self.prior = Busy()
            if step == "rebuild_waiting":
                self.prior.execute()
        return real(self, *args)

    with monkeypatch.context() as patch:
        patch.setattr(ingest.Ingest, step, then_held)
        assert ingest.main(["--rebuild"]) == 1
    assert "database is locked" in capsys.readouterr().err
    assert index.current() == generation and index.generations() == [generation]
    assert held() == before and waiting().kind == "rebuild" and spawned == []
    assert ingest.main(["--waiting"]) == 0
    assert index.current() > generation and held() == before


@pytest.mark.parametrize("began_on", [True, False])
def test_the_switch_thrown_while_a_rebuild_of_a_locked_index_runs(began_on, moment_past,
                                                                 monkeypatch):
    old_gone_and_new(moment_past)
    before, generation = held(), index.current()
    turn_switch(on=began_on)
    real = index.open_read

    def thrown(*args, **kw):
        turn_switch(on=not began_on)
        return real(*args, **kw)

    follow = Followed()
    with lock_held(), monkeypatch.context() as patch:
        patch.setattr(index, "open_read", thrown)
        if began_on:
            assert follow.run("rebuild").switched_off
        else:
            with pytest.raises(old_sessions.IndexStays):
                follow.run("rebuild")
    assert index.current() == generation and held() == before
    assert (waiting() is None) is began_on
    assert follow.started == ([["--walk"]] if began_on else [])


@pytest.mark.parametrize("argv", [["reindex"], ["reindex", "--relabel"]], ids=" ".join)
@pytest.mark.parametrize("cant_read", CANT_READ)
def test_reindex_with_the_switch_off_starts_nothing_over_an_index_it_cant_read(
        cant_read, argv, moment_past, spawned, capsys):
    old_gone_and_new(moment_past)
    is_newer = cant_read is written_by_a_newer_memory
    with cant_read():
        code, out, _ = memory(capsys, *argv)
        assert code == 0 and len(spawned) == 1 and "stays." not in out
        turn_switch(on=False)
        code, out, err = memory(capsys, *argv)
    assert code == 1 and len(spawned) == 1 and out == ""
    assert "nothing was started" in err and "it stays as it is" in err
    assert (old_sessions.UPDATE_LINE in err) is is_newer
    assert ("once it can be read again" in err) is not is_newer
    assert err.endswith(f"{old_sessions.ENABLE_LINE}, then {old_sessions.REINDEX_LINE}\n")


def test_reindex_with_the_switch_off_says_what_a_damaged_index_loses(moment_past, spawned,
                                                                    capsys):
    old_gone_and_new(moment_past)
    with damaged_now():
        _, out, _ = memory(capsys, "reindex")
        assert "damaged" not in out
        turn_switch(on=False)
        code, out, _ = memory(capsys, "reindex")
    assert code == 0 and len(spawned) == 2
    assert (f"what memory held from before {clock.show(moment_past)} goes with it. "
            f"{old_sessions.ENABLE_LINE} reads again what still has a file.") in out
    assert "stays." not in out


def test_enable_and_then_reindex_replaces_an_index_a_newer_memory_wrote(moment_past, capsys,
                                                                        monkeypatch):
    """The way out that the refusal names."""
    old_gone_and_new(moment_past)
    turn_switch(on=False)
    monkeypatch.setattr(start, "spawn", ingest.main)
    with written_by_a_newer_memory():
        assert memory(capsys, "reindex")[0] == 1
        assert ingest.main(["--walk"]) == 1         # it takes no new session either
        assert memory(capsys, "old-sessions", "enable")[0] == 0
        assert memory(capsys, "reindex")[0] == 0
    assert held_words("oldword", "goneword", "newword") == {"oldword", "newword"}


@pytest.mark.parametrize("cant_read", [*CANT_READ, damaged_now])
def test_the_doctor_names_no_rebuild_that_would_leave_the_index(cant_read, moment_past):
    old_gone_and_new(moment_past)

    def fixes():
        return {row.name: row for row in memory_doctor.rows()
                if row.name in ("index", "ingest")}

    with cant_read():
        on = fixes()
        assert {(row.fix_words, row.fix_command) for row in on.values()} == {
            ("Build the index again from the session files", memory_doctor.REINDEX)}
        assert on["index"].problem == ("The index cannot be read, so past sessions cannot be "
                                       "searched")
        assert "ld sessions" not in on["index"].detail
        turn_switch(on=False)
        off = fixes()
    if cant_read is damaged_now:
        # Run alone, the rebuild loses what the index held of old sessions: words alone.
        problem = "The index cannot be read, so past sessions cannot be searched"
        words = ("Build it again with moxi memory reindex, which loses what it held from "
                 "before memory was set up, as old sessions are off. Run moxi memory "
                 "old-sessions enable first to read again what still has a file")
        command = None
    elif cant_read is written_by_a_newer_memory:
        problem = "The index was written by a newer memory, so this memory cannot search it"
        words, command = "Update memory", old_sessions.UPDATE_LINE
    else:
        problem = "The index cannot be read just now, so past sessions cannot be searched"
        words = ("Try again once it can be read. If it never can, turn old sessions on and "
                 "build it again, which loses each session whose file is gone: moxi memory "
                 "old-sessions enable, then moxi memory reindex")
        command = None
    assert off["index"].problem == problem
    assert {(row.fix_words, row.fix_command) for row in off.values()} == {(words, command)}
    assert off["ingest"].problem == ("No session can be read into the index, as the index "
                                     "cannot be read")
    assert off["index"].state == "fail" and old_sessions.ENABLE_LINE in off["index"].detail


def test_a_rebuild_drops_a_gone_session_only_when_nothing_in_it_is_old(moment_past):
    old = Chat("claude", moment_past - 9000).say("oldword")
    crosses = Chat("claude", moment_past - 60, serial=1).say("crossword")
    crosses.say("crossedword", moment_past + 60)
    new = Chat("claude", moment_past + 60, serial=2).say("newword")
    run()
    turn_switch(on=False)
    for chat in (old, crosses, new):
        os.remove(chat.made.path)
    assert run("rebuild").dropped == 1
    words = ("oldword", "crossword", "crossedword", "newword")
    assert held_words(*words) == {"oldword", "crossword", "crossedword"}
    assert table_sessions() == {old.sid, crosses.sid}


def test_a_rebuild_drops_an_opencode_session_only_once_find_misses_it(moment_past):
    """Its key names no file, so nothing but `find` tells that it is gone."""
    db = T.OpenCodeDb(os.path.dirname(api.root("opencode")), start=moment_past + 60)
    stays, goes = db.session(), db.session()
    stays.user("stayword")
    goes.user("goneword")
    db.write()
    run()
    db.delete_session(goes.id)
    db.write()
    turn_switch(on=False)
    with pytest.MonkeyPatch.context() as patch:      # neither session is listed
        patch.setattr(ingest.Ingest, "_walk_harness", lambda self, harness, *, full:
                      self.run.setdefault(harness, {}))
        run("rebuild")
    assert held_words("stayword", "goneword") == {"stayword"}


def test_a_rebuild_keeps_the_sessions_of_a_root_that_doesnt_answer(tmp_path, moment_past):
    Chat("grok", moment_past + 60).say("newword")
    run()
    turn_switch(on=False)
    with root_gone(tmp_path):
        assert run("rebuild").kept == 1
        assert held_words("newword") == {"newword"}


def test_a_rebuild_counts_as_kept_only_what_it_couldnt_read(moment_past):
    """The doctor says of that count that a folder didn't answer."""
    old = Chat("claude", moment_past - 9000).say("oldword")
    os.utime(old.made.path, (moment_past - 8000,) * 2)
    run()
    turn_switch(on=False)
    assert run("rebuild").kept == 0 and held_words("oldword") == {"oldword"}


def test_a_rebuild_copies_nothing_the_config_leaves_out(moment_past):
    read_subagents()
    chat = Chat("claude", moment_past - 9000).say("oldword")
    sub = chat.made.subagent()
    sub._count = 5000
    sub.user("helperword")
    chat.made.write()
    codex = Chat("codex", moment_past - 9000).say("codexword")
    for path in (chat.made.path, sub.path, codex.made.path):
        os.utime(path, (moment_past - 8000,) * 2)
    run()
    words = ("oldword", "helperword", "codexword")
    turn_switch(on=False)
    run("rebuild")
    assert held_words(*words) == set(words)
    config.set_value("memory", "index.include_subagents", value=False, by="test")
    config.set_value("memory", "harnesses", ["claude"], by="test")
    run("rebuild")
    assert held_words(*words) == {"oldword"}
    with index.open_read() as reader:
        assert {source for (source,) in reader.conn.execute(
            "SELECT source FROM sources")} == {str(chat.made.path)}
    assert table_sessions() == {chat.sid, codex.sid}


def test_a_rebuild_copies_nothing_of_a_recalls_fork(moment_past, monkeypatch):
    read_subagents()
    chat = Chat("claude", moment_past - 9000).say("oldword")
    sub = chat.made.subagent()
    sub._count = 5000
    sub.user("forkword")
    chat.made.write()
    run()
    assert held_words("forkword") == {"forkword"}
    monkeypatch.setattr(recalls, "fork_ids",
                        lambda: frozenset({("claude", sub.agent_id)}))
    turn_switch(on=False)
    run("rebuild")
    assert held_words("oldword", "forkword") == {"oldword"}


def test_a_rebuild_leaves_the_name_a_start_gave_an_old_session_never_read(moment_past):
    """No transcript holds that name, so a row dropped here couldn't be made again."""
    turn_switch(on=False)
    Chat("claude", moment_past + 60).say("newword")
    sc = state.connect()
    for sid, newest in (("never-read", moment_past - 50), ("gone-since", moment_past + 50)):
        table.write_read(sc, "claude", sid, newest=newest, now=moment_past)
        table.write_identity(sc, "claude", sid, "a name", now=moment_past)
    sc.close()
    run("rebuild")
    assert table_row("claude", "never-read").identity == "a name"
    assert table_row("claude", "gone-since") is None


def test_a_version_rebuild_redacts_again_what_it_keeps_of_an_old_session(
        moment_past, monkeypatch):
    """And trims a stored cut, where half a secret can stand."""
    from test_ingest import TOKEN

    chat = Chat("claude", moment_past - 60).say("beforeword")
    chat.say("afterword", moment_past + 60)
    run()
    with index.writer() as w:
        conn = w.connect()
        for kind, text in (("user", f"wholeword {TOKEN}"), (
                "assistant", f"cutword {'plain words ' * 10}{TOKEN[:12]}"
                             " [... 50 more characters cut]")):
            conn.execute("UPDATE rows SET text = ? WHERE kind = ? AND time < ?",
                         (text, kind, moment_past))
        conn.close()
    turn_switch(on=False)
    make_versioned(monkeypatch)
    run("rebuild")
    assert held_words("wholeword", "cutword", "afterword", "REDACTED", TOKEN[:12]) == {
        "wholeword", "cutword", "afterword", "REDACTED"}


@pytest.mark.parametrize("mode", ["walk", "rebuild"])
def test_a_grok_helper_filed_anew_keeps_its_old_rows(mode, moment_past, monkeypatch):
    """Read as a session of its own, then found to be another's helper."""
    read_subagents()
    chat = Chat("grok", moment_past - 9000).say("beforeword")
    chat.say("afterword", moment_past + 60)
    run()
    turn_switch(on=False)
    monkeypatch.setattr(ingest.Ingest, "grok_main", lambda self, skey:
                        self.grok_parents() and "its-parent")
    run(mode)
    with index.open_read() as reader:
        filed = set(reader.conn.execute("SELECT session_id, agent_id FROM rows"))
    assert filed == {("its-parent", chat.sid)}
    assert held_words("beforeword question", "afterword question") == {
        "beforeword question", "afterword question"}


# -- the switch thrown during a read --------------------------------------------------------

# -- old sessions taken out -----------------------------------------------------------------

def ask_removal():
    sc = state.connect()
    try:
        state.ask_removal(sc)
    finally:
        sc.close()


def forget_removal():
    assert old_sessions.forget_removal()


def removal():
    """When someone asked for old sessions to be taken out, while that is to be done."""
    sc = state.connect()
    try:
        return state.read_removal(sc)
    finally:
        sc.close()


def named(harness, sid, name):
    sc = state.connect()
    try:
        table.write_identity(sc, harness, sid, name)
    finally:
        sc.close()


def test_a_removal_asked_for_twice_keeps_its_first_time():
    sc = state.connect()
    assert state.read_removal(sc) is None
    state.ask_removal(sc, 5.0)
    state.ask_removal(sc, 9.0)
    assert state.read_removal(sc) == 5.0
    state.clear_removal(sc)
    assert state.read_removal(sc) is None
    sc.close()


def typed_words(*words):
    with index.open_read() as reader:
        texts = [text for (text,) in reader.conn.execute("SELECT text FROM typed")]
    return {word for word in words if any(word in text for text in texts)}


def lose_files(*chats):
    """Take away what the harness keeps of these sessions."""
    for chat in chats:
        if chat.harness == "opencode":
            chat.db.delete_session(chat.sid)
            chat.db.write()
        else:
            os.remove(chat.made.path)


def old_crossing_and_new(harness, moment):
    """An old session, one that crosses the moment and a newer one, all read and named."""
    old = Chat(harness, moment - 9000).say("oldword")
    crosses = Chat(harness, moment - 5000, serial=1, beside=old).say("beforeword")
    crosses.say("afterword", moment + 60)
    new = Chat(harness, moment + 60, serial=2, beside=old).say("newword", moment + 90)
    run()
    for chat in (old, crosses, new):
        named(harness, chat.sid, f"name of {chat.sid}")
    return old, crosses, new


WORDS = ("oldword", "beforeword", "afterword", "newword")


@pytest.mark.parametrize("has_files", [True, False], ids=["read again", "gone"])
@pytest.mark.parametrize("harness", HARNESSES)
def test_a_removal_leaves_nothing_old_and_every_newer_session(harness, has_files, rebuild,
                                                             moment_past):
    old, crosses, new = old_crossing_and_new(harness, moment_past)
    assert held_words(*WORDS) == set(WORDS)
    typed = typed_words(*WORDS)         # none where the harness can't tell who typed
    assert typed in (set(), set(WORDS))
    turn_switch(on=False)
    ask_removal()
    if not has_files:
        lose_files(old, crosses, new)
    generation = index.current()
    report = rebuild()
    assert report.removed_old and report.dropped == 1 and "nothing old" in report.line()
    assert index.current() > generation and index.generations() == [index.current()]
    assert held_words(*WORDS) == {"afterword", "newword"}
    assert typed_words(*WORDS) == typed & {"afterword", "newword"}
    assert table_sessions() == {crosses.sid, new.sid}
    assert table_row(harness, crosses.sid).identity == f"name of {crosses.sid}"
    with index.open_read() as reader:
        assert old_sessions.is_marked(reader.conn)
        sources = {sid for (sid,) in reader.conn.execute("SELECT session_id FROM sources")}
    # A file changed since the moment is opened, so its source is known, with no line.
    assert sources - ({old.sid} if has_files else set()) == {crosses.sid, new.sid}
    assert removal() is None
    kept = held()
    assert not rebuild().removed_old        # and the next one is an ordinary one
    assert held() == kept or not has_files


def copied_thread(moment, harness="codex"):
    """A newer Codex thread of an older turn, as a fork that holds its parent's lines is
    stored, and of a turn of its own."""
    t = codex_thread(5, moment + 60)
    t.turn(turn_id=turn_begun(moment - 9000))
    t.user("copiedword")
    t.turn(turn_id=turn_begun(moment + 90))
    t.user("ownword")
    t.turn(turn_id="auto-compact-1")
    t.user("untoldword")
    t.write()
    return t


def test_a_removal_judges_a_codex_line_it_cant_read_again_by_its_turn(rebuild, moment_past):
    t = copied_thread(moment_past)
    run()
    words = ("copiedword", "ownword", "untoldword")
    assert held_words(*words) == set(words)
    turn_switch(on=False)
    ask_removal()
    os.remove(t.path)
    rebuild()
    assert held_words(*words) == {"ownword"}


def test_a_removal_keeps_a_newer_codex_thread_that_was_compressed(rebuild, moment_past):
    old = Chat("codex", moment_past - 9000).say("oldword")
    new = Chat("codex", moment_past + 60, serial=1).say("newword")
    run()
    for chat in (old, new):
        os.rename(chat.made.path, f"{chat.made.path}.zst")
    turn_switch(on=False)
    ask_removal()
    rebuild()
    assert held_words("oldword", "newword") == {"newword"}
    assert table_sessions() == {new.sid}


@pytest.mark.parametrize("crossing", [True, False])
def test_a_removal_judges_an_opencode_call_it_cant_read_again_by_its_session(
        crossing, rebuild, moment_past):
    """A fork gives the calls it copies the time of the copy."""
    db = T.OpenCodeDb(os.path.dirname(api.root("opencode")), start=moment_past + 60)
    made = db.session()
    made.user("firstprompt", at=moment_past + (-9000 if crossing else 65))
    answer = made.assistant(at=moment_past + 70)
    answer.tool("bash", {"command": "copiedcall"}, output="copiedoutput",
                at=moment_past + 80)
    answer.text("newanswer")
    answer.complete()
    made.update()
    db.write()
    run()
    words = {"firstprompt", "copiedcall", "copiedoutput", "newanswer"}
    assert held_words(*words) == words
    db.delete_session(made.id)
    db.write()
    turn_switch(on=False)
    ask_removal()
    rebuild()
    assert held_words(*words) == ({"newanswer"} if crossing else words)


@pytest.mark.parametrize("cant_read", [root_gone, sessions_too_old])
def test_a_removal_keeps_what_is_new_where_a_root_doesnt_answer(
        cant_read, rebuild, moment_past, tmp_path):
    old, crosses, new = old_crossing_and_new("grok", moment_past)
    turn_switch(on=False)
    ask_removal()
    with cant_read(tmp_path):
        assert rebuild().kept == 2
        assert held_words(*WORDS) == {"afterword", "newword"}
        assert table_sessions() == {crosses.sid, new.sid}
    crosses.say("laterword", time.time() + 60)
    run()
    assert held_words("laterword", *WORDS) == {"laterword", "afterword", "newword"}


def test_a_removal_keeps_a_newer_line_of_a_file_with_an_older_time(rebuild, moment_past):
    """A copy or a restore can leave a file a time before its lines', and no listing since
    the moment names it then."""
    chat = Chat("claude", moment_past - 60).say("beforeword").say("afterword",
                                                                 moment_past + 60)
    run()
    os.utime(chat.made.path, (moment_past - 8000,) * 2)
    turn_switch(on=False)
    ask_removal()
    rebuild()
    assert held_words("beforeword", "afterword") == {"afterword"}


def test_a_removal_copies_no_line_with_no_time(moment_past):
    chat = Chat("claude", moment_past + 60)
    chat.made.user("untimedword")
    chat.made.lines[-1] = without_time(chat.made.lines[-1])
    chat.say("newword")
    run()
    assert held_words("untimedword", "newword") == {"untimedword", "newword"}
    lose_files(chat)
    turn_switch(on=False)
    ask_removal()
    run("rebuild")
    assert held_words("untimedword", "newword") == {"newword"}


@pytest.mark.parametrize("removing", [True, False])
def test_a_removal_forgets_a_source_that_gave_no_session(removing, moment_past):
    Chat("claude", moment_past + 60).say("newword")
    run()
    conn = sqlite3.connect(index.db_path(index.current()), isolation_level=None)
    conn.execute("INSERT INTO sources (harness, source, read) VALUES ('claude', 'x', 1.0)")
    conn.close()
    turn_switch(on=False)
    if removing:
        ask_removal()
    run("rebuild")
    with index.open_read() as reader:
        sources = {source for (source,) in reader.conn.execute("SELECT source FROM sources")}
    assert ("x" in sources) is not removing and held_words("newword") == {"newword"}


def test_a_removal_leaves_a_session_with_a_line_left_in_the_table(moment_past):
    """Whatever time the table has for it."""
    chat = Chat("claude", moment_past + 60).say("newword")
    run()
    lose_files(chat)
    sc = state.connect()
    sc.execute("UPDATE sessions SET newest = ?", (moment_past - 9000,))
    sc.close()
    turn_switch(on=False)
    ask_removal()
    run("rebuild")
    assert held_words("newword") == {"newword"} and table_sessions() == {chat.sid}


@pytest.mark.parametrize("has_files", [True, False])
def test_a_removal_leaves_a_session_whose_helper_went_on_in_the_table(has_files, moment_past):
    """Its own lines are all old, and those of its subagent aren't."""
    read_subagents()
    chat = Chat("claude", moment_past - 9000)
    helper = chat.made.subagent()
    helper.clock = moment_past + 60
    helper.user("helperword")
    chat.say("oldword")
    run()
    named("claude", chat.sid, "a name")
    if not has_files:
        os.remove(chat.made.path)
        shutil.rmtree(Path(chat.made.path).with_suffix(""))
    turn_switch(on=False)
    ask_removal()
    run("rebuild")
    assert held_words("oldword", "helperword") == {"helperword"}
    assert table_row("claude", chat.sid).identity == "a name"


def test_a_removal_takes_a_session_with_no_lines_out_of_the_table(moment_past):
    """One a start wrote and no child read, and one that began while the rebuild ran."""
    sc = state.connect()
    table.write_start(sc, "claude", "old-start", None, now=moment_past - 60)
    sc.close()
    real = ingest.Ingest.walk

    def begun_meanwhile(self, **kw):
        table.write_start(self.sc, "claude", "new-start", None)
        return real(self, **kw)

    turn_switch(on=False)
    ask_removal()
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(ingest.Ingest, "walk", begun_meanwhile)
        run("rebuild")
    assert table_sessions() == {"new-start"} and removal() is None


@pytest.mark.parametrize("cant_read", [*CANT_READ, damaged_now])
def test_a_removal_leaves_an_index_it_cant_read(cant_read, moment_past, spawned):
    old_gone_and_new(moment_past)
    turn_switch(on=False)
    ask_removal()
    before, generation = held(), index.current()
    is_kept = cant_read is not damaged_now
    with cant_read():
        assert ingest.main(["--rebuild"]) == int(is_kept)
        assert (index.current() == generation) is is_kept
    assert (removal() is not None) is is_kept and spawned == ([] if is_kept else [["--walk"]])
    if is_kept:
        assert held() == before
    else:
        assert held_words("oldword", "goneword", "newword") == {"newword"}


NEWER = "0190b000-0000-7000-8000-00000000e1a2"      # the new one of `old_gone_and_new`


def newer_without_file(moment):
    """An old session and a newer one whose file is gone since it was read. Only a removal
    keeps the second: an ordinary rebuild drops it."""
    Chat("claude", moment - 9000).say("oldword")
    new = Chat("claude", moment + 60, serial=2).say("newword")
    run()
    lose_files(new)
    turn_switch(on=False)
    ask_removal()


def finds_the_lock_held(*args):
    """Whether a child in a process of its own finds the writer lock held."""
    child = subprocess.run([sys.executable, "-c",
                            "import sys\nfrom moxi_memory import ingest\n"
                            f"sys.exit(ingest.main({list(args) or ['--waiting']!r}))"],
                           capture_output=True, text=True, timeout=60)
    return child.returncode == 0 and "another ingest is running" in child.stdout


def is_removed():
    assert held_words("oldword", "newword") == {"newword"}
    return removal() is None and waiting() is None


def test_a_waiting_child_does_the_removal_with_no_request(moment_past):
    newer_without_file(moment_past)
    follow = Followed()
    report = follow.run("waiting")
    assert report.removed_old and is_removed() and follow.started == [["--walk"]]
    assert follow.run("waiting").idle and is_removed()


@pytest.mark.parametrize("mode", ["walk", "gone", "turn", "all"])
def test_a_removal_asked_for_while_another_child_reads_comes_after_it(mode, moment_past,
                                                                      monkeypatch):
    """The child of the command finds the lock held, and the one that holds it starts the
    next."""
    newer_without_file(moment_past)
    forget_removal()
    follow, real = Followed(), ingest._do

    def asked_meanwhile(*args, **kw):
        ask_removal()
        assert finds_the_lock_held()
        return real(*args, **kw)

    with monkeypatch.context() as patch:
        patch.setattr(ingest, "_do", asked_meanwhile)
        follow.run(mode, *(("claude", NEWER) if mode in ("turn", "gone") else ()))
    assert follow.started == [["--waiting"]] and removal() is not None
    assert held_words("oldword", "newword") == {"oldword", "newword"}
    follow.run("waiting")
    assert is_removed()


@pytest.mark.parametrize("mode", ["rebuild", "relabel"])
def test_a_rebuild_already_running_leaves_a_removal_to_the_next(mode, moment_past, monkeypatch):
    old_gone_and_new(moment_past)
    turn_switch(on=False)
    follow, real = Followed(), ingest.Ingest.walk

    def asked_meanwhile(self, **kw):
        ask_removal()
        return real(self, **kw)

    with monkeypatch.context() as patch:
        patch.setattr(ingest.Ingest, "walk", asked_meanwhile)
        assert not follow.run(mode).removed_old
    words = ("oldword", "goneword", "newword")
    assert held_words(*words) == set(words) and removal() is not None
    assert follow.started == [["--waiting"]]
    assert follow.run("waiting").removed_old and held_words(*words) == {"newword"}


def test_a_removal_asked_for_again_while_it_runs_loses_no_newer_session(moment_past,
                                                                        monkeypatch):
    newer_without_file(moment_past)
    follow, real = Followed(), ingest.Ingest.walk

    def asked_again(self, **kw):
        ask_removal()
        assert finds_the_lock_held()
        return real(self, **kw)

    with monkeypatch.context() as patch:
        patch.setattr(ingest.Ingest, "walk", asked_again)
        assert follow.run("waiting").removed_old
    assert is_removed() and follow.started == [["--walk"]]
    follow.run("waiting")
    follow.run("walk")
    assert is_removed()


class Children:
    """The children that commands and each other start, run one after another by `run`
    until none is left. One started while another runs finds the lock held."""

    def __init__(self, monkeypatch):
        self.left, self.reports, self.is_running = [], [], False
        monkeypatch.setattr(start, "spawn", self.spawn)

    def spawn(self, args):
        if self.is_running:
            assert finds_the_lock_held(*args)
        else:
            self.left.append(args)
        return 4242

    def run(self):
        while self.left:
            args = self.left.pop(0)
            self.is_running = True
            try:
                with contextlib.suppress(old_sessions.IndexStays):
                    self.reports.append(ingest.run(
                        args[0].strip("-"), asked="--asked" in args,
                        launcher=links.Link(links.NONE), then=self.left.append))
            finally:
                self.is_running = False

    def run_meanwhile(self, step, monkeypatch):
        """`run`, with `step` done once the first child has begun to read."""
        real, todo = ingest.Ingest.walk, [step]

        def begun(job, **kw):
            if todo:
                todo.pop()()
            return real(job, **kw)

        with monkeypatch.context() as patch:
            patch.setattr(ingest.Ingest, "walk", begun)
            self.run()


REMOVE_NOW = ["old-sessions", "remove", "--yes"]
REINDEXES = [["reindex"], ["reindex", "--relabel"]]


def test_a_child_reads_the_removal_note_before_taking_the_request(
        moment_past, monkeypatch):
    newer_without_file(moment_past)
    forget_removal()
    children = Children(monkeypatch)
    children.left.append(["--waiting"])
    read_note = ingest._is_removal_asked

    def asked_before_read(env):
        monkeypatch.setattr(ingest, "_is_removal_asked", read_note)
        with contextlib.closing(state.connect(env)) as conn:
            state.ask(conn, "rebuild")
            state.ask_removal(conn)
        return read_note(env)

    monkeypatch.setattr(ingest, "_is_removal_asked", asked_before_read)
    children.run()
    assert is_removed()
    assert [report.mode for report in children.reports] == ["rebuild", "walk"]


def test_joining_a_tried_removal_lets_the_next_turn_start_it(
        moment_past, spawned, capsys):
    newer_without_file(moment_past)
    follow = Followed()
    with lock_held(), pytest.raises(old_sessions.IndexStays):
        follow.run("waiting")
    follow.run("turn", "claude", NEWER)
    assert follow.started == []
    assert memory(capsys, "reindex")[0] == 0
    assert spawned == [["--waiting"]] and waiting() is None
    follow.run("turn", "claude", NEWER)
    assert follow.started == [["--waiting"]]


def test_a_blocked_removal_keeps_the_note_without_putting_the_request_back(moment_past):
    newer_without_file(moment_past)
    with contextlib.closing(state.connect()) as conn:
        state.ask(conn, "rebuild")
    follow = Followed()
    with lock_held(), pytest.raises(old_sessions.IndexStays):
        follow.run("waiting")
    assert removal() is not None and waiting() is None and follow.started == []
    follow.run("turn", "claude", NEWER)
    assert follow.started == []
    follow.run("waiting")
    assert is_removed()


@pytest.mark.parametrize("when", ["before it starts", "while it runs", "after a failed try"])
@pytest.mark.parametrize("argv", REINDEXES, ids=" ".join)
def test_reindex_typed_while_a_removal_is_to_be_done_is_that_removal(
        argv, when, moment_past, monkeypatch, capsys):
    """What it says holds once every child has run: old sessions go and newer ones stay."""
    newer_without_file(moment_past)
    forget_removal()
    children, said = Children(monkeypatch), []

    def reindex():
        said.append(memory(capsys, *argv))

    assert memory(capsys, *REMOVE_NOW)[0] == 0
    if when == "while it runs":
        children.run_meanwhile(reindex, monkeypatch)
    else:
        if when == "after a failed try":
            with lock_held():
                children.run()
            assert removal() is not None and children.reports == []
        reindex()
        assert waiting() is None
        children.run()
    (code, out, _), = said
    assert code == 0 and "goes, since you asked for that; newer sessions stay." in out
    assert "queued behind" not in out
    which = "does it, or, if that one can't, the next one does as soon as it ends"
    assert (which in out) is (when == "while it runs")
    assert is_removed() and children.reports[-1].mode == "walk"
    done = [report.mode for report in children.reports if report.removed_old]
    if "--relabel" not in argv:
        assert done == ["rebuild"]
    else:
        assert done == (["rebuild", "relabel"] if when == "while it runs" else ["relabel"])


@pytest.mark.parametrize("when", ["it waits", "its child comes late"])
@pytest.mark.parametrize("argv", REINDEXES, ids=" ".join)
def test_a_removal_typed_after_reindex_answers_it(argv, when, moment_past, monkeypatch,
                                                  capsys):
    """The rebuild asked for first doesn't run after the removal and drop a newer session,
    also where the child that is to record it finds the removal at work."""
    newer_without_file(moment_past)
    forget_removal()
    children = Children(monkeypatch)
    if when == "it waits":
        def both():
            memory(capsys, *argv)
            memory(capsys, *REMOVE_NOW)

        children.left.append(["--walk"])
        children.run_meanwhile(both, monkeypatch)
    else:
        memory(capsys, *argv)
        late = children.left.pop()
        memory(capsys, *REMOVE_NOW)
        children.run_meanwhile(lambda: children.spawn(late), monkeypatch)
    assert is_removed()
    assert ("relabel" in [r.mode for r in children.reports]) is ("--relabel" in argv)


@pytest.mark.parametrize("kind", ["rebuild", "relabel"])
def test_a_rebuild_that_stops_leaves_its_request_to_a_removal_asked_for_meanwhile(
        kind, moment_past, monkeypatch):
    newer_without_file(moment_past)
    forget_removal()
    follow, real = Followed(), old_sessions.why_it_stays

    def asked_meanwhile(*args):
        ask_removal()
        return real(*args)

    with monkeypatch.context() as patch:
        patch.setattr(old_sessions, "why_it_stays", asked_meanwhile)
        with lock_held(), pytest.raises(old_sessions.IndexStays):
            follow.run(kind)
    assert waiting() is None and follow.started == [["--waiting"]]
    report = follow.run("waiting")
    assert report.removed_old and report.mode == kind and is_removed()


def test_a_removal_that_stops_or_is_killed_still_derives_labels_again(moment_past,
                                                                      monkeypatch):
    newer_without_file(moment_past)
    sc = state.connect()
    state.ask(sc, "relabel")
    sc.close()
    with lock_held(), pytest.raises(old_sessions.IndexStays):
        Followed().run("waiting")
    assert waiting() is None and removal() is not None
    with monkeypatch.context() as patch:
        patch.setattr(ingest.Ingest, "walk", killed)
        with pytest.raises(KeyboardInterrupt):
            Followed().run("waiting")
    report = Followed().run("waiting")
    assert report.removed_old and report.mode == "relabel" and is_removed()


@pytest.mark.parametrize("kind", state.KINDS)
def test_a_request_waiting_beside_a_removal_is_done_too(kind, moment_past):
    newer_without_file(moment_past)
    sc = state.connect()
    state.ask(sc, kind)
    sc.close()
    follow = Followed()
    follow.run("waiting")
    if kind in ("walk", "all"):
        assert follow.started == [["--waiting"]] and removal() is not None
        follow.run("waiting")
    assert is_removed() and follow.started[-1] == ["--walk"]


def killed(self, *args, **kw):
    raise KeyboardInterrupt


@pytest.mark.parametrize("step", ["walk", "copy_unread", "rebuild_waiting"])
def test_a_removal_killed_half_way_is_done_after_the_next_sessions_end(step, moment_past,
                                                                       monkeypatch):
    newer_without_file(moment_past)
    before, generation = held(), index.current()

    with monkeypatch.context() as patch:
        patch.setattr(ingest.Ingest, step, killed)
        patch.setattr(ingest, "_after", lambda *args, **kw: None)
        patch.setattr(state, "clear_entry", lambda conn: None)
        with pytest.raises(KeyboardInterrupt):
            Followed().run("waiting")
    assert len(index.generations()) == 2 and index.current() == generation
    assert held() == before and removal() is not None and waiting() is None
    follow = Followed()
    follow.run("turn", "claude", NEWER)
    assert follow.started == []         # turns come often, and one child has tried
    follow.run("gone", "claude", NEWER)
    assert follow.started == [["--waiting"]]
    follow.run("waiting")
    assert is_removed()


def test_a_removal_killed_after_the_switch_is_done_again(moment_past, monkeypatch):
    newer_without_file(moment_past)
    with monkeypatch.context() as patch:
        patch.setattr(table, "remove_unseen", killed)
        patch.setattr(ingest, "_after", lambda *args, **kw: None)
        with pytest.raises(KeyboardInterrupt):
            Followed().run("waiting")
    assert held_words("oldword", "newword") == {"newword"} and removal() is not None
    Followed().run("waiting")
    assert is_removed() and len(table_sessions()) == 1


def test_a_removal_over_an_index_that_stays_locked_starts_no_chain(moment_past):
    newer_without_file(moment_past)
    before, generation, follow = held(), index.current(), Followed()
    with lock_held():
        for mode in ("waiting", "waiting"):
            with pytest.raises(old_sessions.IndexStays):
                follow.run(mode)
        assert follow.started == []
        follow.run("turn", "claude", NEWER)
        assert follow.started == []
        follow.run("gone", "claude", NEWER)
        assert follow.started == [["--waiting"]]
        with pytest.raises(old_sessions.IndexStays):
            follow.run("waiting")
        assert follow.started == [["--waiting"]]
    assert index.current() == generation and held() == before
    assert removal() is not None and waiting() is None
    follow.run("gone", "claude", NEWER)
    follow.run("waiting")
    assert is_removed()


def test_a_removal_tried_and_asked_for_again_is_started_by_a_turn_too(moment_past):
    newer_without_file(moment_past)
    follow = Followed()
    with lock_held(), pytest.raises(old_sessions.IndexStays):
        follow.run("waiting")
    follow.run("turn", "claude", NEWER)
    assert follow.started == []
    ask_removal()
    follow.run("turn", "claude", NEWER)
    assert follow.started == [["--waiting"]]


def test_a_removal_over_a_newer_memorys_index_waits_for_the_update(moment_past):
    newer_without_file(moment_past)
    before, follow = held(), Followed()
    with written_by_a_newer_memory():
        for mode in ("waiting", "gone", "waiting"):
            with pytest.raises((old_sessions.IndexStays, store.StoreError)):
                follow.run(mode, *(("claude", NEWER) if mode == "gone" else ()))
        assert follow.started in ([], [["--waiting"]])
        assert removal() is not None and waiting() is None
    assert held() == before
    follow.run("waiting")
    assert is_removed()


@pytest.mark.parametrize("spoil", [something_else_in_its_place, lost_beside_two_indexes])
def test_a_removal_guesses_no_index_when_the_pointer_breaks_meanwhile(spoil, moment_past):
    newer_without_file(moment_past)
    before, generation, follow = held(), index.current(), Followed()
    pointer = index.pointer_path()
    aside = pointer.with_name("aside")
    shutil.copy(pointer, aside)
    spoil(pointer)
    left = index.generations()
    for mode in ("waiting", "gone", "waiting"):
        with pytest.raises(index.PointerUnreadable):
            follow.run(mode, *(("claude", NEWER) if mode == "gone" else ()))
    assert follow.started == [] and removal() is not None and index.generations() == left
    if pointer.is_dir():
        pointer.rmdir()
    aside.rename(pointer)
    assert index.current() == generation and held() == before
    follow.run("gone", "claude", NEWER)
    assert follow.started == [["--waiting"]]
    follow.run("waiting")
    assert is_removed() and index.generations() == [index.current()]


def test_a_child_that_cant_take_its_request_starts_no_other(moment_past, monkeypatch):
    def full(env):
        raise sqlite3.OperationalError("database or disk is full")

    newer_without_file(moment_past)
    follow = Followed()
    with monkeypatch.context() as patch:
        patch.setattr(ingest, "_take", full)
        with pytest.raises(sqlite3.OperationalError):
            follow.run("waiting")
    assert follow.started == [] and removal() is not None


def test_a_removal_leaves_the_file_a_program_has_open_and_says_so(moment_past):
    """Its words leave the disk at a later read, so nothing says before that they are gone."""
    newer_without_file(moment_past)
    generation = index.current()
    held_open = index.open_read()
    try:
        report = Followed().run("waiting")
        assert report.removed_old and report.is_file_left
        assert "still has the last index's file open" in report.line()
        assert is_removed() and index.generations() == [generation, index.current()]
    finally:
        held_open.close()
    run()
    assert index.generations() == [index.current()]


# -- a removal called off --------------------------------------------------------------------

@pytest.mark.parametrize("mode", [*state.KINDS, "waiting", "turn", "gone"])
def test_a_child_that_finds_old_sessions_on_forgets_the_removal(mode, moment_past):
    """Turned on by hand, and off again later: nothing is taken out."""
    newer_without_file(moment_past)
    turn_switch(on=True)
    run(mode, *(("claude", NEWER) if mode in ("turn", "gone") else ()))
    assert removal() is None
    turn_switch(on=False)
    run("waiting")
    run("rebuild")
    assert held_words("oldword") == {"oldword"}


def test_a_child_that_finds_the_lock_held_forgets_the_removal_too(moment_past):
    newer_without_file(moment_past)
    turn_switch(on=True)
    with index.writer():
        assert finds_the_lock_held("--walk")
    assert removal() is None


def test_a_removal_asked_for_right_after_the_switch_went_off_is_not_forgotten(moment_past):
    """A child that read the config while old sessions were on looks at it again once
    nobody else can write the store."""
    newer_without_file(moment_past)
    assert not old_sessions.forget_removal(is_on=old_sessions.watch())
    assert removal() is not None
    turn_switch(on=True)
    assert old_sessions.forget_removal(is_on=old_sessions.watch()) and removal() is None
    assert not old_sessions.forget_removal()


@pytest.mark.parametrize("call_off", [lambda: turn_switch(on=True), forget_removal],
                         ids=["turned on", "note gone"])
@pytest.mark.parametrize("step", ["walk", "rebuild_waiting"])
def test_a_removal_called_off_while_it_runs_leaves_the_index_in_use(
        call_off, step, rebuild, moment_past, monkeypatch):
    old_gone_and_new(moment_past)
    turn_switch(on=False)
    ask_removal()
    before, sessions, generation = held(), table_sessions(), index.current()
    real = getattr(ingest.Ingest, step)

    def called_off(self, *args, **kw):
        call_off()
        return real(self, *args, **kw)

    with monkeypatch.context() as patch:
        patch.setattr(ingest.Ingest, step, called_off)
        report = rebuild()
    assert report.called_off and not report.removed_old
    assert "aren't to be taken out any more" in report.line()
    assert index.current() == generation and index.generations() == [generation]
    assert held() == before and table_sessions() == sessions


def test_a_removal_called_off_is_followed_by_a_walk(moment_past, monkeypatch):
    newer_without_file(moment_past)
    follow, real = Followed(), ingest.Ingest.rebuild_waiting

    def turned_on(self):
        turn_switch(on=True)
        return real(self)

    with monkeypatch.context() as patch:
        patch.setattr(ingest.Ingest, "rebuild_waiting", turned_on)
        assert follow.run("waiting").called_off
    assert follow.started == [["--walk"]]
    follow.run("walk")
    assert removal() is None and held_words("oldword", "newword") == {"oldword", "newword"}


def test_enable_and_disable_forget_a_removal_from_before(moment_past, spawned, capsys):
    newer_without_file(moment_past)
    assert memory(capsys, "old-sessions", "disable")[0] == 0
    assert removal() is not None            # still off, so it is still asked for
    assert memory(capsys, "old-sessions", "enable")[0] == 0 and removal() is None
    turn_switch(on=False)
    ask_removal()
    turn_switch(on=True)                    # and no child or command until the next
    assert memory(capsys, "old-sessions", "disable")[0] == 0 and removal() is None


class Followed:
    """One child whose switch is thrown from inside, and what it starts after."""

    def __init__(self):
        self.started = []

    def run(self, mode, harness=None, sid=None):
        return ingest.run(mode, harness, sid, asked=mode == "walk",
                          launcher=links.Link(links.NONE), then=self.started.append)


@contextlib.contextmanager
def thrown_after(count, monkeypatch):
    """Small batches, and the switch turned off once `count` of them were read."""
    real, read = api.records_since, []

    def counted(*args, **kw):
        batch = real(*args, **kw)
        read.append(batch)
        if len(read) == count:
            turn_switch(on=False)
        return batch

    with monkeypatch.context() as patch:
        patch.setattr(ingest, "MAX_BYTES", 400)
        patch.setattr(api, "records_since", counted)
        yield read


def long_chat(harness, at, serial=0):
    chat = Chat(harness, at, serial=serial)
    for n in range(6):
        chat.say(f"part{serial}x{n}word")
    return chat, [f"part{serial}x{n}word" for n in range(6)]


@pytest.mark.parametrize("mode", ["walk", "all"])
def test_a_running_read_stops_after_the_batch_it_is_in(mode, moment_past, monkeypatch):
    chat, words = long_chat("claude", moment_past - 9000)
    follow = Followed()
    with thrown_after(2, monkeypatch) as read:
        report = follow.run(mode)
    assert report.switched_off and "turned off" in report.line()
    assert len(read) == 2 and follow.started == [["--walk"]]
    kept = held_words(*words)
    assert kept and kept < set(words)
    assert table_sessions() == {chat.sid}
    run()                                   # the walk it started
    assert held_words(*words) == kept and first_read() == "1"
    turn_switch(on=True)
    run()
    assert held_words(*words) == set(words)


def test_a_read_stopped_and_turned_on_again_at_once_goes_on(moment_past, monkeypatch):
    """No child ran with the switch off, so nothing marked the index."""
    _, words = long_chat("claude", moment_past - 9000)
    with thrown_after(2, monkeypatch):
        Followed().run("walk")
    turn_switch(on=True)
    run()
    assert held_words(*words) == set(words)


@pytest.mark.parametrize("harness", ["grok", "antigravity"])
def test_a_file_read_whole_is_left_as_it_was_when_the_read_stops(
        harness, moment_past, monkeypatch):
    chat = Chat(harness, moment_past - 9000).say("firstword")
    run()
    before = held()
    for n in range(4):
        chat.say(f"more{n}word", time.time() + 60 + n)
    with thrown_after(1, monkeypatch) as read:
        assert Followed().run("walk").switched_off
    assert len(read) == 1 and held() == before


def test_a_read_stops_between_two_sources(moment_past, monkeypatch):
    for n in range(3):
        Chat("claude", moment_past - 9000, serial=n).say(f"old{n}word")
    real = ingest.Ingest.read_source

    def then_off(self, *args, **kw):
        ok = real(self, *args, **kw)
        turn_switch(on=False)
        return ok

    monkeypatch.setattr(ingest.Ingest, "read_source", then_off)
    follow = Followed()
    assert follow.run("walk").switched_off and follow.started == [["--walk"]]
    assert len(held_words("old0word", "old1word", "old2word")) == 1


@pytest.mark.parametrize("when", ["in a batch", "just before it ends"])
def test_a_rebuild_whose_switch_is_turned_off_leaves_the_index_in_use(
        when, moment_past, monkeypatch):
    chat, words = long_chat("claude", moment_past - 9000)
    run()
    before, generation, entry = held(), index.current(), table_row("claude", chat.sid)
    follow = Followed()
    if when == "in a batch":
        with thrown_after(2, monkeypatch):
            report = follow.run("rebuild")
    else:
        real = ingest.Ingest.rebuild_waiting

        def then_off(self):
            turn_switch(on=False)
            return real(self)

        monkeypatch.setattr(ingest.Ingest, "rebuild_waiting", then_off)
        report = follow.run("rebuild")
    assert report.switched_off and "the index in use stays" in report.line()
    assert follow.started == [["--walk"]]
    assert index.current() == generation and index.generations() == [generation]
    assert held() == before
    assert table_row("claude", chat.sid).newest == entry.newest
    assert state.peek() == (None, None)
    run()
    assert held() == before


def test_a_config_in_error_doesnt_stop_a_read(moment_past, monkeypatch, capsys):
    _, words = long_chat("claude", moment_past - 9000)
    real, read = api.records_since, []

    def breaks_the_config(*args, **kw):
        batch = real(*args, **kw)
        if not read:
            settings.read().file.write_text("no toml [", encoding="utf-8")
        read.append(batch)
        return batch

    turn_switch(on=True)                    # so there is a file
    monkeypatch.setattr(ingest, "MAX_BYTES", 400)
    monkeypatch.setattr(api, "records_since", breaks_the_config)
    assert not Followed().run("walk").switched_off
    assert held_words(*words) == set(words)


def test_with_the_switch_on_a_read_leaves_no_mark(moment_past):
    chats = [Chat(harness, moment_past - 9000).say("oldword") for harness in HARNESSES]
    run()
    with index.open_read() as reader:
        assert not old_sessions.is_marked(reader.conn)
    assert table_sessions() == {chat.sid for chat in chats}


# -- the commands ---------------------------------------------------------------------------

@pytest.fixture
def spawned(monkeypatch):
    calls = []
    monkeypatch.setattr(start, "spawn", lambda args: calls.append(args) or 4242)
    return calls


def memory(capsys, *argv):
    code = cli.main(list(argv))
    said = capsys.readouterr()
    return code, said.out, said.err


def test_disable_keeps_what_was_read_and_enable_reads_what_was_left_out(
        moment_past, monkeypatch, capsys):
    monkeypatch.setattr(start, "spawn", ingest.main)
    Chat("claude", moment_past - 9000).say("oldword")
    run()
    code, out, _ = memory(capsys, "old-sessions", "disable")
    assert code == 0 and switch() == (False, config.FILE)
    assert out == (f"Old sessions are off: nothing from before {clock.show(moment_past)} is "
                   "read from now on. 1 session read earlier can still be searched. To take them "
                   "out: moxi memory old-sessions remove\n")
    Chat("claude", moment_past - 8000, serial=1).say("otherword")
    Chat("codex", moment_past - 8000, serial=2).say("codexword")
    Chat("claude", moment_past + 60, serial=3).say("newword")
    words = ("oldword", "otherword", "codexword", "newword")
    assert memory(capsys, "ingest", "--all")[0] == 0
    assert held_words(*words) == {"oldword", "newword"}
    code, out, _ = memory(capsys, "old-sessions", "enable")
    assert code == 0 and switch() == (True, config.FILE)
    assert ("Old sessions are on. Memory reads them in the background. See how far it is: "
            "moxi memory status\n") in out
    assert held_words(*words) == set(words)
    assert [line["by"] for line in config.history("memory", old_sessions.KEY)] == [
        "moxi memory old-sessions"] * 2


def test_disable_counts_each_session_with_an_old_line_once(moment_past, spawned, capsys):
    Chat("claude", moment_past - 9000).say("one").say("two")
    Chat("codex", moment_past - 60, serial=1).say("three").say("four", moment_past + 60)
    Chat("claude", moment_past + 60, serial=2).say("five")
    run()
    assert old_sessions.count_kept(moment_past) == 2
    _, out, _ = memory(capsys, "old-sessions", "disable")
    assert " 2 sessions read earlier can still be searched." in out and spawned == []


def test_disable_says_nothing_of_earlier_reads_where_there_are_none(moment_past, spawned,
                                                                    capsys):
    code, out, _ = memory(capsys, "old-sessions", "disable")
    assert code == 0 and "read earlier" not in out and spawned == []


def test_disable_says_what_stays_though_the_index_cant_be_read_now(moment_past, capsys):
    index_with(first_read=1)
    with lock_held():
        code, out, _ = memory(capsys, "old-sessions", "disable")
    assert code == 0 and "What was read earlier stays." in out
    assert switch() == (False, config.FILE)


@pytest.mark.parametrize("verb, value", [("enable", True), ("disable", False)])
def test_the_commands_before_setup_set_the_switch_and_name_no_date(verb, value, spawned,
                                                                   capsys):
    code, out, _ = memory(capsys, "old-sessions", verb)
    assert code == 0 and switch() == (value, config.FILE)
    assert "Memory isn't set up yet" in out and setup.SETUP_LINE in out
    assert not re.search(r"\d", out)
    assert spawned == [] and moment() is None
    assert by_setup() is not None and switch() == (value, config.FILE)


@pytest.mark.parametrize("verb, value", [("enable", True), ("disable", False)])
def test_the_commands_on_an_imported_index_start_nothing(verb, value, spawned, capsys):
    config.set_value("memory", importer.FROM_KEY, EXPORTS, by="test")
    code, out, _ = memory(capsys, "old-sessions", verb)
    assert code == 0 and switch() == (value, config.FILE)
    assert "came from the export in" in out and setup.UNSET_IMPORT_LINE in out
    assert ("Old sessions are on" in out) is value
    assert ("from before memory was set up here are left out" in out) is not value
    assert spawned == [] and moment() is None


@pytest.mark.parametrize("verb, value", [("enable", True), ("disable", False)])
def test_the_commands_where_the_moment_cant_be_settled_now_say_so(verb, value, spawned,
                                                                  capsys):
    setup_ran()
    index_with(first_read=1)
    with lock_held():
        code, out, err = memory(capsys, "old-sessions", verb)
    assert code == (1 if value else 0) and switch() == (value, config.FILE)
    assert "can't tell when it was set up here" in out + err
    assert spawned == [] and moment() is None


def test_enable_whose_read_doesnt_start_says_how_to_start_it(moment_past, monkeypatch,
                                                             capsys):
    def refused(args):
        raise OSError("no room for a process")

    monkeypatch.setattr(start, "spawn", refused)
    code, _, err = memory(capsys, "old-sessions", "enable")
    assert code == 1 and "no room for a process" in err and "moxi memory ingest" in err
    assert switch() == (True, config.FILE)


# -- the commands that take old sessions out -------------------------------------------------

REMOVES = [["old-sessions", "remove"], ["old-sessions", "disable", "--remove"]]
STARTED = ("Memory is taking them out in the background, and reads your newer sessions again "
           "for it. Until it's done they can still be found. See how far it is: moxi memory "
           "status\n")


@pytest.fixture
def at_a_terminal(monkeypatch):
    """A person at a terminal, who gives `answers` in turn; the questions asked."""
    asked = []

    def answer(*answers):
        left = list(answers)
        monkeypatch.setattr("moxi.terminal.person", lambda: True)
        monkeypatch.setattr("builtins.input",
                            lambda question: asked.append(question) or left.pop(0))
        return asked
    return answer


@pytest.fixture(params=REMOVES, ids=" ".join)
def remove(request, capsys):
    """Either command as someone types it: `disable --remove` with old sessions still on."""
    def typed(*more):
        turn_switch(on=request.param[1] == "disable")
        return memory(capsys, *request.param, *more)
    return typed


def test_a_yes_takes_old_sessions_out(remove, moment_past, monkeypatch, at_a_terminal):
    monkeypatch.setattr(start, "spawn", ingest.main)
    old, gone, _ = old_gone_and_new(moment_past)
    asked = at_a_terminal("what", "y")
    code, out, _ = remove()
    assert code == 0 and out.endswith(STARTED) and switch() == (False, config.FILE)
    assert asked == [
        f"Take everything from before {clock.show(moment_past)} out of memory? That is 2 "
        "sessions, some only in part. Your session files stay. 1 of them has no file memory "
        "can read now; unless that changes, what goes of those can't be read again. [y/N] "] * 2
    assert held_words("oldword", "goneword", "newword") == {"newword"}
    assert removal() is None and os.path.exists(old.made.path)


@pytest.mark.parametrize("answer", ["", "n", "no"])
def test_a_no_takes_nothing_out(answer, remove, moment_past, spawned, at_a_terminal):
    old_gone_and_new(moment_past)
    at_a_terminal(answer)
    code, out, _ = remove()
    assert code == 0 and out.endswith("Nothing is taken out.\n")
    assert spawned == [] and removal() is None and switch() == (False, config.FILE)


def test_with_nobody_there_it_says_what_goes_and_needs_yes(remove, moment_past, spawned):
    old_gone_and_new(moment_past)
    code, out, err = remove()
    assert code == 1 and "add --yes" in err and "That is 2 sessions" in out
    assert spawned == [] and removal() is None and switch() == (False, config.FILE)
    code, out, _ = remove("--yes")
    assert code == 0 and "Taking everything from before" in out and "?" not in out
    assert out.endswith(STARTED) and spawned == [["--waiting"]] and removal() is not None


def test_typed_twice_it_asks_once_and_loses_no_newer_session(moment_past, spawned, capsys):
    newer_without_file(moment_past)
    forget_removal()
    for more in (["--yes"], [], []):
        code, out, _ = memory(capsys, "old-sessions", "remove", *more)
        assert code == 0 and out.endswith(STARTED)
    assert out == STARTED and spawned == [["--waiting"]] * 3 and waiting() is None
    for _ in spawned:
        run("waiting")
    assert is_removed()


def test_remove_with_old_sessions_on_names_the_command_that_does_both(moment_past, spawned,
                                                                      capsys):
    old_gone_and_new(moment_past)
    code, out, err = memory(capsys, "old-sessions", "remove", "--yes")
    assert code == 1 and out == "" and "moxi memory old-sessions disable --remove" in err
    assert spawned == [] and removal() is None and switch() == (True, config.DEFAULT)


def test_yes_without_remove_is_a_wrong_argument(moment_past, spawned, capsys):
    code, _, err = memory(capsys, "old-sessions", "disable", "--yes")
    assert code == 2 and "--remove" in err and switch() == (True, config.DEFAULT)


def test_it_says_when_there_is_nothing_to_take_out(remove, moment_past, spawned):
    code, out, _ = remove("--yes")                  # no index yet
    assert code == 0 and "Memory holds nothing from before" in out
    Chat("claude", moment_past + 60).say("newword")
    run()
    code, out, _ = remove("--yes")
    assert code == 0 and "Memory holds nothing from before" in out
    assert spawned == [] and removal() is None


def damaged_and_built_again(moment):
    """What the index held of an old session is lost; its entry stays."""
    chat = Chat("claude", moment - 9000).say("oldword")
    run()
    turn_switch(on=False)
    with damaged_now():
        run("rebuild")
    return chat.sid


def started_and_never_read(moment):
    sc = state.connect()
    table.write_start(sc, "claude", "s1", "a project", now=moment - 60)
    sc.close()
    return "s1"


@pytest.mark.parametrize("left", [damaged_and_built_again, started_and_never_read])
def test_an_old_session_only_the_table_holds_is_taken_out_too(left, remove, moment_past,
                                                              monkeypatch, capsys):
    sid = left(moment_past)
    children = Children(monkeypatch)
    turn_switch(on=False)
    said = memory(capsys, "old-sessions", "disable")[1]
    assert ". The list of sessions still names 1 session from before then. To take" in said
    assert "searched" not in said
    code, out, _ = remove()
    assert code == 1 and "That is 1 entry in the list of sessions, with its name" in out
    assert "no file" not in out and table_sessions() == {sid}
    code, out, _ = remove("--yes")
    assert code == 0 and out.endswith(STARTED)
    children.run()
    assert table_sessions() == set() and removal() is None
    assert "Memory holds nothing from before" in remove("--yes")[1]
    assert children.left == [] and removal() is None


def test_both_commands_tell_the_sessions_with_lines_from_those_only_listed(
        moment_past, spawned, capsys):
    old_gone_and_new(moment_past)
    started_and_never_read(moment_past)
    turn_switch(on=False)
    said = memory(capsys, "old-sessions", "disable")[1]
    assert (" 2 sessions read earlier can still be searched, and the list of sessions still "
            "names 1 more from before then. To take them out") in said
    said = memory(capsys, "old-sessions", "remove")[1]
    assert "That is 2 sessions, some only in part. The list of sessions names 1 more, " in said


def test_it_doesnt_say_nothing_is_there_while_the_last_index_is(moment_past, spawned, capsys):
    newer_without_file(moment_past)
    with index.open_read():
        run("waiting")
        _, out, _ = memory(capsys, "old-sessions", "remove", "--yes")
    assert "The one before it is still on the disk" in out and spawned == []


@pytest.mark.parametrize("cant_read", [*CANT_READ, damaged_now])
def test_it_starts_nothing_over_an_index_it_cant_read(cant_read, remove, moment_past, spawned):
    old_gone_and_new(moment_past)
    with cant_read():
        code, out, err = remove("--yes")
    assert code == 1 and "nothing was started" in err and spawned == []
    assert ("damaged" in err) is (cant_read is damaged_now)
    assert ("it stays as it is" in err) is (cant_read is not damaged_now)
    assert removal() is None and switch() == (False, config.FILE)
    assert STARTED not in out


def damage_in_part(name):
    """Spoil the first page of the table or index `name`, in a file that still opens."""
    path = index.db_path(index.current())
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    (page,), (size,) = (conn.execute(sql).fetchone() for sql in (
        f"SELECT rootpage FROM sqlite_master WHERE name = '{name}'", "PRAGMA page_size"))
    conn.close()
    with open(path, "r+b") as fh:
        fh.seek((page - 1) * size)
        fh.write(b"\xff" * size)


@pytest.mark.parametrize("name", ["rows", "sources"])
def test_it_starts_nothing_over_an_index_damaged_in_part(name, remove, moment_past,
                                                         monkeypatch, capsys):
    """And what it says to do works."""
    old_gone_and_new(moment_past)
    children = Children(monkeypatch)
    damage_in_part(name)
    code, out, err = remove("--yes")
    assert code == 1 and "nothing was started" in err and "damaged in part" in err
    assert children.left == [] and removal() is None and switch() == (False, config.FILE)
    assert STARTED not in out
    said = f"delete the folder {index.index_dir()}, then {old_sessions.REINDEX_LINE}"
    assert said in err
    shutil.rmtree(index.index_dir())
    assert memory(capsys, "reindex")[0] == 0
    children.run()
    assert held_words("oldword", "goneword", "newword") == {"newword"}


def test_disable_turns_old_sessions_off_over_an_index_damaged_in_part(moment_past, spawned,
                                                                      capsys):
    old_gone_and_new(moment_past)
    damage_in_part("rows")
    code, out, err = memory(capsys, "old-sessions", "disable")
    assert code == 0 and out.endswith("What was read earlier stays.\n") and err == ""
    assert switch() == (False, config.FILE) and spawned == []


def test_the_removal_child_records_how_to_replace_a_partly_damaged_index(
        moment_past, monkeypatch, spawned, capsys):
    newer_without_file(moment_past)
    forget_removal()
    generation = index.current()
    assert memory(capsys, *REMOVE_NOW)[0] == 0

    def damaged_text(*args):
        exc = sqlite3.DatabaseError("database disk image is malformed")
        exc.sqlite_errorcode = sqlite3.SQLITE_CORRUPT
        raise exc

    monkeypatch.setattr(ingest, "_stored", damaged_text)
    assert ingest.main(["--waiting"]) == 1
    record = json.loads(recorded())[ingest.RECORD]
    assert "damaged in part" in record["text"]
    assert f"delete the folder {index.index_dir()}, then {old_sessions.REINDEX_LINE}" in record["fix"]
    assert index.current() == generation and removal() is not None


def test_the_count_does_not_treat_a_sqlite_lock_as_damage(moment_past):
    old_gone_and_new(moment_past)
    with held_by_sqlite(), contextlib.closing(
            sqlite3.connect(index.db_path(index.current()), timeout=0)) as conn:
        with pytest.raises(sqlite3.OperationalError) as caught:
            with old_sessions.name_damage(None):
                conn.execute("SELECT * FROM rows").fetchone()
        assert old_sessions.is_busy(caught.value)


@pytest.mark.parametrize("spoil", [something_else_in_its_place, lost_beside_two_indexes])
def test_it_starts_nothing_over_a_pointer_it_cant_read(spoil, remove, moment_past, spawned):
    old_gone_and_new(moment_past)
    pointer = index.pointer_path()
    spoil(pointer)
    code, _, err = remove("--yes")
    assert code == 1 and str(pointer) in err and "nothing was started" in err
    assert old_sessions.REINDEX_LINE not in err
    assert spawned == [] and removal() is None and switch() == (False, config.FILE)


def test_before_setup_and_on_an_import_it_starts_nothing(remove, spawned):
    code, out, err = remove("--yes")
    assert "Memory isn't set up yet" in out + err and removal() is None
    config.set_value("memory", importer.FROM_KEY, EXPORTS, by="test")
    code, out, _ = remove("--yes")
    assert code == 1 and "came from the export in" in out
    assert spawned == [] and removal() is None


def test_a_removal_whose_child_doesnt_start_stays_asked_for(remove, moment_past, monkeypatch):
    def refused(args):
        raise OSError("no room for a process")

    old_gone_and_new(moment_past)
    monkeypatch.setattr(start, "spawn", refused)
    code, _, err = remove("--yes")
    assert code == 1 and "no room for a process" in err and "after the next session" in err
    assert removal() is not None


def test_both_commands_count_what_a_removal_takes(moment_past, spawned, capsys):
    """Each case that goes by something other than a line's time, and the same cases in
    files that are still there, which tell."""
    copied = copied_thread(moment_past)             # an older turn's line, copied
    compact = codex_thread(6, moment_past + 60)     # a turn whose id holds no time
    compact.turn(turn_id="auto-compact-1")
    compact.user("untoldword")
    compact.turn(turn_id=turn_begun(moment_past + 90))
    compact.user("ownword")
    compact.write()
    untimed = Chat("claude", moment_past + 60, serial=1)
    untimed.made.user("untimedword")
    untimed.made.lines[-1] = without_time(untimed.made.lines[-1])
    untimed.say("newword")
    plain = Chat("pi", moment_past + 60, serial=2).say("plainword")
    run()
    turn_switch(on=False)

    def said():
        _, disabled, _ = memory(capsys, "old-sessions", "disable")
        _, removed, _ = memory(capsys, "old-sessions", "remove")
        return disabled, removed

    disabled, removed = said()
    assert " 1 session read earlier" in disabled and "That is 1 session, or" in removed
    assert "Codex" not in removed and "no file" not in removed
    for path in (copied.path, compact.path, untimed.made.path, plain.made.path):
        os.remove(path)
    disabled, removed = said()
    assert " 2 sessions read earlier" in disabled and "That is 2 sessions" in removed
    assert "2 of them have no file" in removed and "1 newer Codex session loses" in removed
    before = {row[1] for row in held()["rows"]}
    ask_removal()
    run("waiting")
    assert before and held_words("copiedword", "untoldword", "untimedword", "newword",
                                 "ownword", "plainword") == {"newword", "ownword", "plainword"}


@pytest.mark.parametrize("versioned", [False, True])
def test_the_removal_question_names_excluded_harnesses_and_missing_files(
        remove, versioned, moment_past, monkeypatch, at_a_terminal):
    Chat("claude", moment_past - 9000).say("keptoldword")
    Chat("claude", moment_past + 60, serial=1).say("keptnewword")
    Chat("pi", moment_past - 9000).say("excludedoldword")
    missing = Chat("pi", moment_past + 60, serial=1).say("excludedmissingword")
    Chat("grok", moment_past + 60, serial=2).say("excludednewword")
    run()
    lose_files(missing)
    turn_switch(on=False)
    config.set_value("memory", "harnesses", ["claude"], by="test")
    if versioned:
        make_versioned(monkeypatch)
    children = Children(monkeypatch)
    questions = at_a_terminal("y")
    assert remove()[0] == 0
    [question] = questions
    assert ("2 Pi sessions go in full, including any newer ones." in question) is not versioned
    assert ("1 Grok Build session goes in full" in question) is not versioned
    if not versioned:
        assert "1 of them has no file memory can read now." in question
    children.run()
    kept = {"keptnewword", "excludedmissingword", "excludednewword"} if versioned else {"keptnewword"}
    assert held_words("keptoldword", "keptnewword", "excludedoldword",
                      "excludedmissingword", "excludednewword") == kept


@pytest.mark.parametrize("harness", ["claude", "codex", "opencode"])
def test_it_says_which_old_sessions_cant_be_read_again(harness, moment_past, spawned, capsys,
                                                       tmp_path):
    old = Chat(harness, moment_past - 9000).say("oldword")
    run()
    turn_switch(on=False)

    def says_no_file():
        return "no file memory can read" in memory(capsys, "old-sessions", "remove")[1]

    assert not says_no_file()
    if harness == "opencode":
        lose_files(old)
        assert says_no_file()
        return
    path = Path(old.made.path)
    archive = tmp_path / "archive"
    moved = archive / path.relative_to(api.root(harness))
    moved.parent.mkdir(parents=True)
    path.rename(moved)
    assert says_no_file()
    config.set_value("sessions", f"{harness}.archives", [str(archive)], by="test")
    assert not says_no_file()       # an archive folder sessions reads holds it
    if harness == "codex":
        moved.rename(f"{moved}.zst")
        assert says_no_file()
        run()                       # which notes the compressed file as a source
        with index.open_read() as reader:
            assert reader.conn.execute("SELECT count(*) FROM sources WHERE reuse IS NOT NULL "
                                       "AND source LIKE '%.zst'").fetchone()[0] == 1
        assert says_no_file()


NO_MODES = pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0,
                              reason="a file's mode keeps nobody out here")


@contextlib.contextmanager
def closed(path, tmp_path):
    mode = path.stat().st_mode
    path.chmod(0)
    try:
        yield
    finally:
        path.chmod(mode)


def closed_root(path, tmp_path):
    return closed(Path(api.root("codex" if "rollout" in path.name else "claude")), tmp_path)


def closed_dir(path, tmp_path):
    return closed(path.parent, tmp_path)


@contextlib.contextmanager
def dir_in_its_place(path, tmp_path):
    """What no program can open as a file, on any system."""
    path.rename(tmp_path / path.name)
    path.mkdir()
    try:
        yield
    finally:
        path.rmdir()
        (tmp_path / path.name).rename(path)


@pytest.mark.parametrize("cant_open", [
    pytest.param(closed, marks=NO_MODES), pytest.param(closed_dir, marks=NO_MODES),
    pytest.param(closed_root, marks=NO_MODES), dir_in_its_place])
@pytest.mark.parametrize("harness", ["claude", "codex"])
def test_a_file_memory_cant_open_counts_as_one_it_cant_read(
        harness, cant_open, moment_past, spawned, capsys, tmp_path):
    """The removal takes the whole old session and a newer Codex one's line of unknown age,
    and the question says so."""
    if harness == "claude":
        path = Path(Chat(harness, moment_past - 9000).say("oldword").made.path)
        words = ("oldword",)
        said = "It has no file memory can read now"
    else:
        path = Path(copied_thread(moment_past + 9060).path)     # nothing in it is old
        words = ("untoldword",)
        said = "1 newer Codex session loses lines too"
    run()
    turn_switch(on=False)
    assert said not in memory(capsys, "old-sessions", "remove")[1]
    with cant_open(path, tmp_path):
        disabled = memory(capsys, "old-sessions", "disable")[1]
        assert said in memory(capsys, "old-sessions", "remove")[1]
        assert (" 1 session read earlier" in disabled) is (harness == "claude")
        ask_removal()
        assert run("waiting").removed_old
        assert held_words(*words) == set()


def test_a_file_is_unreadable_when_an_intermediate_dir_cant_be_listed(
        moment_past, monkeypatch):
    path = Path(Chat("claude", moment_past - 9000).say("oldword").made.path)
    blocked_dir = path.parent
    assert blocked_dir != Path(api.root("claude"))
    scandir = os.scandir

    def list_dir(at_dir):
        if Path(at_dir) == blocked_dir:
            raise PermissionError(at_dir)
        return scandir(at_dir)

    assert ingest.readable_now()("claude", str(path))
    monkeypatch.setattr(os, "scandir", list_dir)
    assert not ingest.readable_now()("claude", str(path))


def test_a_file_under_an_archive_that_doesnt_answer_is_unreadable(
        moment_past, monkeypatch, tmp_path):
    path = Path(Chat("claude", moment_past - 9000).say("oldword").made.path)
    archive_dir = tmp_path / "archive"
    moved = archive_dir / path.relative_to(api.root("claude"))
    moved.parent.mkdir(parents=True)
    path.rename(moved)
    config.set_value("sessions", "claude.archives", [str(archive_dir)], by="test")
    assert ingest.readable_now()("claude", str(moved))

    def no_answer(paths):
        return {path: SimpleNamespace(ok=False) for path in paths}

    monkeypatch.setattr(api, "archive_answers", no_answer)
    assert not ingest.readable_now()("claude", str(moved))


def test_a_file_under_an_archive_no_longer_read_counts_as_one_it_cant_read(
        moment_past, spawned, capsys, tmp_path):
    path = Path(Chat("claude", moment_past - 9000).say("oldword").made.path)
    archive = tmp_path / "archive"
    moved = archive / path.relative_to(api.root("claude"))
    moved.parent.mkdir(parents=True)
    path.rename(moved)
    config.set_value("sessions", "claude.archives", [str(archive)], by="test")
    run()
    turn_switch(on=False)
    said = "It has no file memory can read now"
    assert said not in memory(capsys, "old-sessions", "remove")[1]
    config.set_value("sessions", "claude.archives", [], by="test")
    assert said in memory(capsys, "old-sessions", "remove")[1]


def test_it_names_the_snapshots_and_exports_that_hold_old_sessions(moment_past, spawned,
                                                                    tmp_path, capsys):
    def out_dir(name, *times):
        sessions_dir = tmp_path / name / export.SESSIONS_DIR
        sessions_dir.mkdir(parents=True)
        (sessions_dir / "s.jsonl").write_text("".join(
            json.dumps({"tier": 1, "time": at}) + "\n" for at in times), encoding="utf-8")
        return str(tmp_path / name)

    old_dir, new_dir = out_dir("old", moment_past + 5, moment_past - 5), out_dir(
        "new", moment_past + 5)
    config.set_value("memory", "export.dirs", {
        str(tmp_path / "a"): old_dir, str(tmp_path / "b"): new_dir,
        str(tmp_path / "c"): str(tmp_path / "none")}, by="test")
    new = Chat("claude", moment_past + 60).say("newword")
    cut_at = time.time()
    run()
    snapshot.add(snapshot.Ask(name="newer", at=cut_at))
    Chat("claude", moment_past - 9000, serial=1).say("oldword")
    run()
    snapshot.add(snapshot.Ask(name="older", at=cut_at))
    turn_switch(on=False)
    _, out, _ = memory(capsys, "old-sessions", "remove", "--yes")
    assert "The memory snapshot older holds" in out and "snapshot newer" not in out
    assert f"The export in {old_dir} holds" in out and new_dir not in out
    assert "none" not in out and new.sid not in out
    run("waiting")
    assert [kept.name for kept in snapshot.listed(decay=False)] == ["newer", "older"]


def test_disable_and_reindex_and_status_say_that_old_sessions_go(moment_past, spawned, capsys):
    old_gone_and_new(moment_past)
    turn_switch(on=False)
    line = "old sessions: to be taken out at the next read"
    assert line not in memory(capsys, "status")[1]
    assert "stays. A newer session" in memory(capsys, "reindex")[1]
    ask_removal()
    assert line in memory(capsys, "status")[1]
    said = memory(capsys, "reindex")[1]
    assert "goes, since you asked for that; newer sessions stay." in said
    assert "stays." not in said and "A newer session" not in said
    said = memory(capsys, "old-sessions", "disable")[1]
    assert "until they are taken out, as you asked" in said and "remove" not in said


def test_status_counts_earlier_sessions_in_json_and_shows_a_running_removal(
        moment_past, capsys):
    old_gone_and_new(moment_past)
    turn_switch(on=False)
    _, out, _ = memory(capsys, "status", "--json")
    assert json.loads(out)["old_sessions"] == {"state": "off", "before": moment_past, "kept": 2}
    ask_removal()
    with index.writer() as writer, writer.rebuilding():
        with contextlib.closing(state.connect()) as conn:
            state.begin_removal(conn, relabel=False)
        _, out, _ = memory(capsys, "status")
    assert [line for line in out.splitlines() if line.startswith("old sessions:")] == [
        "old sessions: being taken out now"]
    _, out, _ = memory(capsys, "status")
    assert f"old sessions: removal still pending. Run {old_sessions.REMOVE_LINE} to retry" in out


ASKS = [["ingest"], ["ingest", "--all"], ["reindex"], ["reindex", "--relabel"]]


@pytest.mark.parametrize("argv", ASKS, ids=" ".join)
def test_asking_for_a_read_with_the_switch_off_says_what_is_left_out(argv, moment_past,
                                                                     spawned, capsys):
    index_with(first_read=1)
    said = f"reads only sessions from {clock.show(moment_past)} on"
    _, out, _ = memory(capsys, *argv)
    assert said not in out and "Old sessions" not in out
    turn_switch(on=False)
    code, out, _ = memory(capsys, *argv)
    assert code == 0 and len(spawned) == 2
    assert said in out and old_sessions.ENABLE_LINE in out
    assert "every source from its start" not in out
    stays = f"What memory holds from before {clock.show(moment_past)} stays."
    assert (stays in out) is (argv[0] == "reindex")
    assert ("A newer session whose file is gone leaves." in out) is (argv[0] == "reindex")
    assert "drops each session whose transcript is gone" not in out


def test_a_rebuild_after_a_redact_change_with_the_switch_off_says_it_drops_none(
        moment_past, spawned, capsys):
    index_with(first_read=1, **{index.REDACT_VERSION_KEY: 1})
    turn_switch(on=False)
    code, out, _ = memory(capsys, "reindex")
    assert code == 0 and "stays.\n" in out and "It drops no session" in out
    assert "A newer session whose file is gone leaves" not in out
    assert "reads every transcript" not in out
    assert "drops today: each newer session" in out


def first_child_takes_its_request():
    sc = state.connect()
    try:
        assert state.take_request(sc).kind == "rebuild"
    finally:
        sc.close()


def test_two_reindex_typed_back_to_back_with_the_switch_off_say_what_each_drops(
        moment_past, spawned, capsys):
    """Neither child has run when the second is typed: it may run after the version
    rebuild, as an ordinary one."""
    index_with(first_read=1, **{index.REDACT_VERSION_KEY: 1})
    turn_switch(on=False)
    _, out1, _ = memory(capsys, "reindex")
    code, out, _ = memory(capsys, "reindex")
    assert "It drops no session" in out1 and "already" not in out1
    assert code == 0 and len(spawned) == 2 and "stays.\n" in out
    assert "drops no session" not in out and "it keeps those rows" not in out
    assert ("A rebuild is asked for already. If this one runs after it, rather than with "
            "it, it drops each newer session whose transcript is gone.") in out


def test_reindex_typed_while_a_rebuild_runs_with_the_switch_off_says_it_comes_after(
        moment_past, spawned, capsys):
    index_with(first_read=1, **{index.REDACT_VERSION_KEY: 1})
    turn_switch(on=False)
    memory(capsys, "reindex")
    first_child_takes_its_request()
    with files.lock(index.rebuild_lock_path()):
        code, out, _ = memory(capsys, "reindex")
    assert code == 0 and "stays.\n" in out and "drops no session" not in out
    assert ("A rebuild is going already, and this one runs after it. If that one "
            "finishes, this one drops each newer session whose transcript is gone.") in out


def test_reindex_typed_once_the_version_rebuild_is_through_with_the_switch_off(
        moment_past, spawned, capsys):
    index_with(first_read=1, **{index.REDACT_VERSION_KEY: 1})
    turn_switch(on=False)
    memory(capsys, "reindex")
    run("rebuild")
    code, out, _ = memory(capsys, "reindex")
    assert code == 0 and "redact version" not in out and "already" not in out
    assert "stays. A newer session whose file is gone leaves." in out


def test_reindex_that_joins_a_removal_while_a_rebuild_runs_says_no_more_than_holds(
        moment_past, monkeypatch, spawned, capsys):
    """The running rebuild may be the removal, which then does this one too, or one before
    it."""
    newer_without_file(moment_past)
    make_versioned(monkeypatch)
    with files.lock(index.rebuild_lock_path()):
        code, out, _ = memory(capsys, "reindex")
    assert code == 0 and "goes, since you asked for that; newer sessions stay." in out
    assert "drops no session" not in out and "redacts every row it keeps again" not in out
    assert ("A rebuild is going already. If this one runs after it, rather than being it, "
            "it drops each newer session whose transcript is gone.") in out
    assert spawned == [["--waiting"]]


def test_reindex_after_a_redact_change_says_what_a_removal_takes_and_keeps(
        moment_past, monkeypatch, capsys):
    """Both at once: each sentence holds for what the index has after it."""
    newer_without_file(moment_past)
    make_versioned(monkeypatch)
    children = Children(monkeypatch)
    code, out, _ = memory(capsys, "reindex")
    assert code == 0 and "goes, since you asked for that; newer sessions stay." in out
    assert "drops no session" not in out and "it keeps those rows" not in out
    assert "redacts every row it keeps again" in out
    assert f"keeps each row it can tell is from {clock.show(moment_past)} on" in out
    children.run()
    assert is_removed()
    _, out, _ = memory(capsys, "reindex")
    assert "redact version" not in out and "A newer session whose file is gone leaves" in out


@pytest.mark.parametrize("argv", ASKS, ids=" ".join)
def test_asking_for_a_read_before_setup_starts_nothing(argv, spawned, capsys):
    code, out, err = memory(capsys, *argv)
    assert code == 1 and out == "" and spawned == []
    assert "Memory isn't set up yet" in err and setup.SETUP_LINE in err


@pytest.mark.parametrize("argv", ASKS, ids=" ".join)
def test_asking_for_a_read_after_an_update_settles_first(argv, spawned, capsys):
    """An update that turns the switch off does so before the command says what it reads."""
    setup_ran()
    code, out, _ = memory(capsys, *argv)
    assert code == 0 and len(spawned) == 1 and switch() == (False, config.FILE)
    assert "Old sessions are off" in out and clock.show(moment()) in out


@pytest.mark.parametrize("argv", ASKS, ids=" ".join)
def test_asking_for_a_read_of_an_imported_index_names_the_switch_only_when_off(
        argv, moment_past, spawned, capsys):
    config.set_value("memory", importer.FROM_KEY, EXPORTS, by="test")
    code, out, _ = memory(capsys, *argv)
    assert code == 1 and "Old sessions" not in out
    turn_switch(on=False)
    code, out, _ = memory(capsys, *argv)
    assert code == 1 and spawned == []
    assert clock.show(moment_past) in out and old_sessions.ENABLE_LINE in out


def test_an_index_with_the_mark_shows_no_read_begun(moment_past):
    index_with(first_read=1, listed__claude=3)
    assert old_sessions.has_begun()
    index_with(**{old_sessions.LEFT_OUT_KEY: moment_past})
    assert not old_sessions.has_begun()


def test_a_rebuild_keeps_the_sessions_of_a_root_config_no_longer_names(moment_past,
                                                                         monkeypatch):
    """What `roots.lines` says of such a folder while old sessions are off."""
    chat = Chat("claude", moment_past - 9000).say("oldword")
    run()
    turn_switch(on=False)
    assert Path(api.root("claude")).exists() and chat.sid in table_sessions()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(Path(api.root("claude")).parent / "other"))
    run("rebuild")
    assert held_words("oldword") == {"oldword"} and chat.sid in table_sessions()
