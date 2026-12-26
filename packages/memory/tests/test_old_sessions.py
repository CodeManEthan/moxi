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
import sqlite3
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import config, doctor, files, modules, store
from moxi.config import ConfigError
from moxi_sessions import api

from moxi_memory import api as memory_api
from moxi_memory import (importer, index, ingest, links, old_sessions, roots, settings, setup,
                         start, state)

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
    that hold a word, `at` or later, and writes the file."""

    def __init__(self, harness, at, serial=0):
        from test_ingest_whole import session

        self.harness = harness
        root = api.root(harness)
        sid = f"0190b000-0000-7000-8000-00000000e1a{serial}"
        if harness == "opencode":
            self.db = T.OpenCodeDb(os.path.dirname(root), start=at)
            self.made = self.db.session()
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
        if self.harness in ("claude", "codex", "pi"):
            made.user(f"{word} question")
            made.assistant(f"{word} answer")
        else:
            made.turn(word)
        made.write()
        return self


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
    assert set(PATHS) == ({("child", mode) for mode in modes}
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
    "ingest.py _copy_one": "a copy of what the index held",
    "ingest.py _copy_unread_one": "a copy of what the index held",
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


def test_with_the_switch_on_a_read_leaves_no_mark(moment_past):
    chats = [Chat(harness, moment_past - 9000).say("oldword") for harness in HARNESSES]
    run()
    with index.open_read() as reader:
        assert not old_sessions.is_marked(reader.conn)
    assert table_sessions() == {chat.sid for chat in chats}
