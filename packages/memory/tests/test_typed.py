"""The prompts a person typed: the `typed` table (schema 5), the triggers that keep it in
step with `rows` through ingest, a rebuild, an import and a snapshot's cut, and
`find_typed`: its matches, what it leaves out, when it can't answer (None) and when its
time runs out (`TimeoutError`)."""

import json
import math
import random
import sqlite3
import threading
import time
from contextlib import contextmanager

import pytest
from moxi import files, store
from moxi_sessions import api

from moxi_memory import importer, index, ingest, links, rows, snapshot_index, typed
from moxi_memory.typed import Typed, find_typed

T = api.testing
WAIT_S = 10.0
NOT_PERSON = ("model", "unknown", "peer", "coordinator", "channel", "hook", "task",
              "harness", "summary", None)
NOT_USER = ("assistant", "tool")

# -- helpers --------------------------------------------------------------------------


def add(conn, key, text, *, harness="claude", session="s1", kind="user",
        writer="person", agent=None, at=1.0):
    conn.execute("INSERT INTO rows (key, harness, session_id, agent_id, time, kind, text, "
                 "writer) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                 (key, harness, session, agent, at, kind, text, writer))


def upsert(conn, key, text, *, writer="person", kind="user", agent=None):
    """A change as ingest writes it: an upsert on the row's key."""
    conn.execute("INSERT INTO rows (key, harness, session_id, agent_id, time, kind, text, "
                 "writer) VALUES (?, 'claude', 's1', ?, 1.0, ?, ?, ?) "
                 "ON CONFLICT (key) DO UPDATE SET agent_id = excluded.agent_id, "
                 "kind = excluded.kind, text = excluded.text, writer = excluded.writer",
                 (key, agent, kind, text, writer))


def make_index(fill=None, *, first_read=True):
    """The current generation, filled by `fill(conn)`, its first full read finished or
    not."""
    with index.writer() as w:
        conn = w.connect()
        try:
            with store.transaction(conn):
                if fill is not None:
                    fill(conn)
                index.meta_set(conn, "first_read", 1 if first_read else 0)
        finally:
            conn.close()


def held(conn):
    """`typed` as stored, and what it ought to hold from `rows`, each by row id."""
    got = conn.execute("SELECT id, harness, session_id, time, text FROM typed "
                       "ORDER BY id").fetchall()
    wanted = conn.execute("SELECT id, harness, session_id, time, text FROM rows WHERE "
                          "kind = 'user' AND writer = 'person' AND agent_id IS NULL "
                          "ORDER BY id").fetchall()
    return got, wanted


def typed_texts(conn=None):
    if conn is None:
        with index.open_read() as reader:
            return typed_texts(reader.conn)
    got, wanted = held(conn)
    assert got == wanted
    return [row[-1] for row in got]


def generation_at(steps, fill):
    """A generation made at the first `steps` schema steps, filled by `fill(conn)` and
    its first full read finished, named by the pointer, as an older memory left it."""
    index.index_dir().mkdir(parents=True, exist_ok=True)
    with files.lock(index.lock_path(1), timeout_s=0):
        pass
    conn = store.connect(index.db_path(1), create=True)
    try:
        store.migrate(conn, index.SCHEMA[:steps])
        with store.transaction(conn):
            fill(conn)
            conn.execute("UPDATE meta SET value = '1' WHERE key = 'first_read'")
    finally:
        conn.close()
    files.atomic_write(index.pointer_path(), "index-1.db\n", mode=0o600)


def mixed(conn):
    """One typed prompt and one row of every other writer, kind and agent."""
    add(conn, "k-typed", "typed by the person", at=2.0)
    for n, writer in enumerate(NOT_PERSON):
        add(conn, f"k-writer-{n}", f"written by {writer}", writer=writer)
    for kind in NOT_USER:
        add(conn, f"k-kind-{kind}", f"a row of kind {kind}", kind=kind)
    add(conn, "k-agent", "typed in a subagent", agent="agent-1")


def find(text, **kw):
    return find_typed(text, timeout_s=kw.pop("timeout_s", WAIT_S))


# -- the table ------------------------------------------------------------------------


def test_the_step_fills_typed_from_an_index_at_the_schema_before_it():
    generation_at(len(index.SCHEMA) - 1, mixed)
    with index.open_read() as reader:
        assert index.schema_version(reader.conn) == index.TYPED_SCHEMA - 1
        assert reader.conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'typed'"
                                   ).fetchone() is None
    assert find("typed") is None
    with index.writer() as w:
        w.connect().close()
    with index.open_read() as reader:
        assert index.schema_version(reader.conn) == index.TYPED_SCHEMA == len(index.SCHEMA)
        assert index.meta_get(reader.conn, "schema") == "5"
        assert typed_texts(reader.conn) == ["typed by the person"]
    assert find("typed") == {("claude", "s1"): Typed(2.0, "typed by the person")}


def test_the_table_has_no_full_text_index():
    make_index()
    with index.open_read() as reader:
        names = {name for (name,) in reader.conn.execute(
            "SELECT name FROM sqlite_master WHERE sql LIKE '%fts5%'")}
    assert names == {"rows_fts", "tails_fts"}


def test_every_other_writer_kind_and_a_subagents_row_stay_out_of_typed():
    make_index(mixed)
    assert typed_texts() == ["typed by the person"]
    for text in ("written", "kind", "subagent"):
        assert find(text) == {}, text


def test_the_triggers_follow_an_insert_an_upsert_and_a_delete():
    with index.writer() as w:
        conn = w.connect()
        try:
            add(conn, "k1", "the first words")
            add(conn, "k2", "a model's answer", kind="assistant", writer="model")
            assert typed_texts(conn) == ["the first words"]
            upsert(conn, "k1", "the words changed")
            assert typed_texts(conn) == ["the words changed"]
            upsert(conn, "k1", "the words changed", writer="harness")
            assert typed_texts(conn) == []
            upsert(conn, "k1", "the words changed")
            assert typed_texts(conn) == ["the words changed"]
            upsert(conn, "k1", "the words changed", kind="assistant")
            assert typed_texts(conn) == []
            upsert(conn, "k1", "the words changed", agent="agent-1")
            assert typed_texts(conn) == []
            upsert(conn, "k2", "now typed")
            assert typed_texts(conn) == ["now typed"]
            conn.execute("UPDATE rows SET time = 9.0 WHERE key = 'k2'")
            assert conn.execute("SELECT time FROM typed").fetchall() == [(9.0,)]
            conn.execute("DELETE FROM rows WHERE key = 'k2'")
            assert typed_texts(conn) == []
            conn.execute("DELETE FROM rows")
            assert conn.execute("SELECT count(*) FROM typed").fetchone() == (0,)
        finally:
            conn.close()


def ingest_config():
    return {"harnesses": ["claude"], "index.include_subagents": False,
            "index.tail_chars": 1000, "redact.sets": ["credentials", "broad"]}


def run(mode="walk"):
    return ingest.run(mode, None, None, config=ingest_config(),
                      launcher=links.Link(links.NONE), then=lambda args: None)


def test_ingest_and_a_rebuild_keep_typed_in_step():
    t = T.ClaudeTranscript(api.root("claude"), session_id="0190b000-0000-7000-8000-0000000e7a01")
    t.user("deploy the zebrafish pipeline", origin="human")
    t.user("a line with no origin")
    t.user("mail about the zebrafish", origin="peer")
    t.assistant("the zebrafish pipeline is deployed")
    t.write()
    run()
    assert typed_texts() == ["deploy the zebrafish pipeline"]
    found = find("zebrafish")
    assert list(found) == [("claude", t.session_id)]
    assert found[("claude", t.session_id)].text == "deploy the zebrafish pipeline"
    with index.open_read() as reader:
        before = reader.generation
    run("rebuild")
    with index.open_read() as reader:
        assert reader.generation != before
        assert typed_texts(reader.conn) == ["deploy the zebrafish pipeline"]
    assert list(find("zebrafish")) == [("claude", t.session_id)]


def write_export(export_dir, lines):
    (export_dir / "sessions").mkdir(parents=True)
    version = rows.redact_version()
    (export_dir / "export.json").write_text(json.dumps(
        {"format": 1, "redact_version": version, "export_redact_version": version}),
        encoding="utf-8")
    (export_dir / "sessions" / "one.jsonl").write_text(
        "".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")


def test_an_import_that_holds_one_key_twice_leaves_only_the_second_text(tmp_path):
    row = {"tier": 1, "key": "claude|s|1", "harness": "claude", "session_id": "s-import",
           "kind": "user", "writer": "person", "time": 5.0}
    write_export(tmp_path / "out", [{**row, "text": "the first quokka text"},
                                    {**row, "text": "the second quokka text"}])
    done = importer.import_export(tmp_path / "out")
    assert done.ok, done.lines
    with index.open_read() as reader:
        assert reader.conn.execute("SELECT text FROM rows").fetchall() == [
            ("the second quokka text",)]
        assert typed_texts(reader.conn) == ["the second quokka text"]
        assert reader.conn.execute(
            "SELECT count(*) FROM rows_fts WHERE rows_fts MATCH 'first'").fetchone() == (0,)
    assert find("quokka") == {("claude", "s-import"): Typed(5.0, "the second quokka text")}


def test_no_statement_on_rows_replaces():
    from pathlib import Path

    source = Path(typed.__file__).parent
    for path in sorted(source.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        assert "OR REPLACE INTO rows" not in text, path.name
        assert "REPLACE INTO rows" not in text, path.name


def test_a_snapshots_cut_keeps_typed_in_step(tmp_path):
    db = tmp_path / "index-1.db"
    conn = store.connect(db, create=True)
    try:
        store.migrate(conn, index.SCHEMA[:len(index.SCHEMA) - 1])
        with store.transaction(conn):
            add(conn, "k-kept", "kept before the moment", session="kept", at=1.0)
            add(conn, "k-late", "typed after the moment", session="kept", at=5.0)
            add(conn, "k-out", "in a session the cut list leaves out", session="out")
    finally:
        conn.close()
    cut_list = tmp_path / "sessions.jsonl"
    cut_list.write_text(json.dumps({"harnesses": ["claude"]}) + "\n" + json.dumps(
        {"harness": "claude", "session": "kept", "root": str(tmp_path), "held_in": "live",
         "path": str(tmp_path / "none.jsonl"), "byte": 0}) + "\n", encoding="utf-8")
    snapshot_index.trim(db, at=3.0, cut_list=cut_list)
    conn = store.connect(db, create=False)
    try:
        assert typed_texts(conn) == ["kept before the moment"]
    finally:
        conn.close()


# -- the read -------------------------------------------------------------------------


def test_no_index_gives_none():
    assert find("anything") is None
    assert find("") is None


def test_an_index_whose_first_read_is_unfinished_gives_none():
    make_index(lambda conn: add(conn, "k1", "typed while filling"), first_read=False)
    assert find("typed") is None
    assert find("") is None


def test_an_index_at_the_older_schema_gives_none():
    generation_at(len(index.SCHEMA) - 1, lambda conn: add(conn, "k1", "an older prompt"))
    assert find("older") is None
    assert find("") is None


def test_no_match_and_an_empty_text_give_an_empty_dict():
    make_index(lambda conn: add(conn, "k1", "the only prompt"))
    assert find("absent") == {}
    assert find("") == {}
    assert find("  \t\n ") == {}


def test_while_a_rebuild_runs_the_old_generation_answers():
    make_index(lambda conn: add(conn, "k1", "the old generation's prompt"))
    with index.writer() as w, w.rebuilding():
        n, conn = w.new_generation()
        try:
            add(conn, "k2", "the new generation's prompt")
            index.meta_set(conn, "first_read", 1)
            conn.commit()
        finally:
            conn.close()
        assert index.rebuild_running() is not None
        assert find("generation's") == {("claude", "s1"): Typed(
            1.0, "the old generation's prompt")}
        w.switch(n)
    assert find("generation's") == {("claude", "s1"): Typed(
        1.0, "the new generation's prompt")}


def many(conn):
    add(conn, "a", "Deploy the WIDGET today", session="s-a", at=1.0)
    add(conn, "b", "the widget broke again", session="s-b", at=2.0)
    add(conn, "c", "100% of 1x0 a_b axb it's \"quoted\"", session="s-c", at=3.0)
    add(conn, "d", "configuration of the école", session="s-d", at=4.0)
    add(conn, "e", "ÉCOLE in capitals", session="s-e", at=5.0)


def test_a_match_holds_every_word_in_any_order_anywhere_in_a_word_in_either_case():
    make_index(many)
    assert set(find("widget")) == {("claude", "s-a"), ("claude", "s-b")}
    assert set(find("WIDGET deploy")) == {("claude", "s-a")}
    assert set(find("deploy widget")) == {("claude", "s-a")}
    assert set(find("idge")) == {("claude", "s-a"), ("claude", "s-b")}
    assert set(find("conf")) == {("claude", "s-d")}
    assert find("widget missing") == {}


def test_percent_underscore_and_quotes_stand_for_themselves():
    make_index(many)
    assert set(find("100%")) == {("claude", "s-c")}
    assert find("1%0") == {}
    assert find("a%b") == {}
    assert set(find("a_b")) == {("claude", "s-c")}
    assert find("x_b") == {}
    assert find("w_dget") == {}
    assert set(find("it's")) == {("claude", "s-c")}
    assert set(find('"quoted"')) == {("claude", "s-c")}
    assert find("'quoted'") == {}
    assert find("\\") == {}


def test_a_word_outside_ascii_is_compared_case_folded():
    make_index(many)
    assert set(find("École")) == {("claude", "s-d"), ("claude", "s-e")}
    assert set(find("école")) == {("claude", "s-d"), ("claude", "s-e")}
    assert set(find("cole")) == {("claude", "s-d"), ("claude", "s-e")}
    assert set(find("ÉCOLE capitals")) == {("claude", "s-e")}
    assert set(find("capitals école")) == {("claude", "s-e")}


def test_the_answer_is_each_sessions_newest_matching_prompt():
    def fill(conn):
        add(conn, "a1", "plan the release", at=1.0)
        add(conn, "a3", "plan the release notes", at=3.0)
        add(conn, "a2", "plan the release date", at=2.0)
        add(conn, "a4", "something else entirely", at=4.0)
        add(conn, "b1", "plan the release", harness="codex", at=7.0)
    make_index(fill)
    assert find("plan release") == {
        ("claude", "s1"): Typed(3.0, "plan the release notes"),
        ("codex", "s1"): Typed(7.0, "plan the release")}


#: Distinct words, none inside another, for searches longer than the statement's share
#: and than SQLite's limit on an expression's depth (1,000).
MANY_WORDS = [f"q{n:04d}z" for n in range(1100)]


@pytest.mark.parametrize("count", [typed.SQL_MAX_WORDS, typed.SQL_MAX_WORDS + 1, 1100])
def test_a_search_of_any_length_checks_every_word(count):
    make_index(lambda conn: add(conn, "k1", " ".join(MANY_WORDS)))
    words = MANY_WORDS[:count]
    assert set(find(" ".join(words))) == {("claude", "s1")}
    # Past the statement's share, a word is still compared in either case.
    assert set(find(" ".join(words[:-1] + [words[-1].upper()]))) == {("claude", "s1")}
    # A word the prompt lacks, last of all, past the statement's share when there is one.
    assert find(" ".join(words + ["absent"])) == {}
    assert find(" ".join(words[:-1] + ["absent"])) == {}


def test_the_statements_share_of_words_stays_under_the_connections_limits():
    conn = sqlite3.connect(":memory:")
    try:
        assert typed.sql_words(conn) == typed.SQL_MAX_WORDS
        conn.setlimit(sqlite3.SQLITE_LIMIT_EXPR_DEPTH, 20)
        assert typed.sql_words(conn) == 20 - typed.DEPTH_SPARE
        conn.setlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, 3)
        assert typed.sql_words(conn) == 3
        sql, params, *_ = typed.query(MANY_WORDS, at_most=typed.sql_words(conn))
        conn.execute("CREATE TABLE typed (id INTEGER PRIMARY KEY, harness, session_id, "
                     "time, text)")
        assert len(params) == 3
        assert conn.execute(sql, params).fetchall() == []
    finally:
        conn.close()


def test_a_nul_in_a_prompt_or_in_the_search_is_text_like_any_other(tmp_path):
    row = {"tier": 1, "harness": "pi", "kind": "user", "writer": "person", "time": 5.0}
    write_export(tmp_path / "out", [
        {**row, "key": "pi|s-nul|1", "session_id": "s-nul", "text": "prefix\0after-nul"},
        {**row, "key": "pi|s-plain|1", "session_id": "s-plain", "text": "prefix only"}])
    done = importer.import_export(tmp_path / "out")
    assert done.ok, done.lines
    with index.open_read() as reader:
        assert "prefix\0after-nul" in typed_texts(reader.conn)
    nul = ("pi", "s-nul")
    assert find("after-nul") == {nul: Typed(5.0, "prefix\0after-nul")}
    assert set(find("AFTER-NUL prefix")) == {nul}
    assert set(find("x\0a")) == {nul}
    assert set(find("prefix\0after")) == {nul}
    assert find("prefix\0absent") == {}
    assert find("after-nul absent") == {}
    assert set(find("prefix")) == {nul, ("pi", "s-plain")}


LEFT_OUT = [
    ("claude", "Brief from launcher, launched by someone: deploy the widget"),
    ("claude", "Handoff from launcher, launched by someone: deploy the widget"),
    ("claude", "Handoff from launcher, relaunched by someone: deploy the widget"),
    ("claude", "\n  Brief from launcher, launched by someone: deploy the widget"),
    ("pi", '<file name="/work/brief.md">\nBrief from launcher, launched by x: deploy the '
           'widget\n</file>\n'),
    ("claude", '<file name="/work/brief.md">\nBrief from launcher, launched by x: deploy '
               'the widget\n</file>\n'),
    ("claude", "<command-name>/deploy</command-name> widget"),
    ("claude", "<command-message>deploy widget</command-message>"),
    ("claude", "<bash-stderr>deploy widget failed</bash-stderr>"),
    ("claude", "<task-notification>deploy widget</task-notification>"),
    ("claude", "<local-command-stdout>deploy widget</local-command-stdout>"),
    ("pi", '<file name="/work/notes.md">\nthe notes\n</file>\ndeploy the widget'),
    ("pi", '<skill name="deploy" location="/skills/deploy">\nthe skill\n</skill>\n\n'
           'deploy the widget'),
]

FOUND_THOUGH = [
    ("claude", "please read: Brief from launcher, launched by someone, deploy the widget"),
    ("claude", "what does <command-name> mean when I deploy the widget"),
    ("claude", "deploy the widget, then <bash-stderr> shows"),
    ("claude", '<file name="/work/notes.md">\nthe notes\n</file>\ndeploy the widget'),
    ("codex", '<skill name="deploy">deploy the widget'),
    ("pi", 'deploy the widget from <file name="/work/notes.md">'),
]


@pytest.mark.parametrize(("harness", "text"), LEFT_OUT)
def test_each_left_out_opening_is_not_found(harness, text):
    make_index(lambda conn: add(conn, "k1", text, harness=harness, writer="person"))
    assert typed_texts() == [text]  # stored: it is left out at the read
    assert find("deploy widget") == {}


@pytest.mark.parametrize(("harness", "text"), FOUND_THOUGH)
def test_a_prompt_holding_such_a_text_further_on_is_found(harness, text):
    make_index(lambda conn: add(conn, "k1", text, harness=harness))
    assert find("deploy widget") == {(harness, "s1"): Typed(1.0, text)}


def test_an_older_prompt_not_left_out_still_counts():
    def fill(conn):
        add(conn, "k1", "deploy the widget by hand", at=1.0)
        add(conn, "k2", "<command-name>/deploy</command-name> widget", at=2.0)
        add(conn, "k3", "Brief from launcher, launched by x: deploy the widget", at=3.0)
    make_index(fill)
    assert find("deploy widget") == {("claude", "s1"): Typed(1.0, "deploy the widget by hand")}


def test_the_launcher_headers_are_the_launchers():
    first = pytest.importorskip("moxi_launcher.first")
    assert typed.LAUNCHER_HEADERS == first._HEADER_STARTS


def test_the_entry_point_loads_and_is_the_function():
    from importlib.metadata import entry_points

    found = [ep for ep in entry_points(group="moxi.sessions.typed") if ep.name == "memory"]
    assert len(found) == 1
    assert found[0].value == "moxi_memory.typed:find_typed"
    assert found[0].load() is find_typed


@pytest.mark.parametrize("words", [["widget"], ["deploy", "widget"], ["école"],
                                   ["école", "widget"]])
def test_the_reads_plan_touches_typed_and_never_rows(words):
    make_index(many)
    sql, params, *_ = typed.query(words)
    with index.open_read() as reader:
        plan = [row[-1] for row in reader.conn.execute(f"EXPLAIN QUERY PLAN {sql}", params)]
    assert any("typed" in step for step in plan), plan
    assert not any("rows" in step.split() for step in plan), plan
    assert not any("rows_" in step for step in plan), plan


# -- the time -------------------------------------------------------------------------

#: A statement that runs far longer than any test waits: it counts to a billion.
LONG = ("WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM n "
        "WHERE x < 1000000000) SELECT 'claude', 's1', 1.0, 'never' FROM n WHERE x < 0")


def test_a_query_that_runs_long_raises_timeout_soon_after_its_time(monkeypatch):
    make_index(lambda conn: add(conn, "k1", "the widget"))
    real = typed.query
    monkeypatch.setattr(typed, "query",
                        lambda words, **kw: (LONG, [], typed.Words(), typed.Words()))
    started = time.monotonic()
    with pytest.raises(TimeoutError):
        find_typed("widget", timeout_s=0.3)
    took = time.monotonic() - started
    assert 0.3 <= took < 1.3, took
    monkeypatch.setattr(typed, "query", real)
    assert find("widget") == {("claude", "s1"): Typed(1.0, "the widget")}


def test_no_time_at_all_raises_timeout():
    make_index(lambda conn: add(conn, "k1", "the widget"))
    for timeout_s in (0, 0.0, -1.0):
        with pytest.raises(TimeoutError):
            find_typed("widget", timeout_s=timeout_s)
        with pytest.raises(TimeoutError):
            find_typed("", timeout_s=timeout_s)
    assert find("widget") == {("claude", "s1"): Typed(1.0, "the widget")}


@pytest.mark.parametrize("then", ["opens", "missing", "unreadable"])
def test_time_used_up_while_the_index_opens_raises_timeout(monkeypatch, then):
    make_index(lambda conn: add(conn, "k1", "the widget"))
    real = index.open_read
    queried = []

    def slow_open(*args, **kw):
        time.sleep(0.4)
        if then == "missing":
            raise index.IndexMissing("gone")
        if then == "unreadable":
            raise index.IndexUnreadable("damaged")
        return real(*args, **kw)

    monkeypatch.setattr(index, "open_read", slow_open)
    monkeypatch.setattr(typed, "query", lambda words, **kw: queried.append(words) or (
        "", [], typed.Words(), typed.Words()))
    started = time.monotonic()
    with pytest.raises(TimeoutError):
        find_typed("widget", timeout_s=0.2)
    assert time.monotonic() - started < 1.4
    assert queried == []
    monkeypatch.undo()
    assert find("widget") == {("claude", "s1"): Typed(1.0, "the widget")}


def test_time_used_up_waiting_for_the_generations_lock_raises_timeout():
    make_index(lambda conn: add(conn, "k1", "the widget"))
    n = index.current()
    started = time.monotonic()
    with files.lock(index.lock_path(n), timeout_s=0):
        with pytest.raises(TimeoutError):
            find_typed("widget", timeout_s=0.3)
    took = time.monotonic() - started
    assert 0.3 <= took < 1.3, took
    assert find("widget") == {("claude", "s1"): Typed(1.0, "the widget")}


@contextmanager
def sqlite_locked(path):
    """The generation's file locked by another connection of SQLite's, so a reader's
    statement waits in SQLite's busy handler."""
    conn = sqlite3.connect(path, isolation_level=None)
    try:
        conn.execute("PRAGMA locking_mode = EXCLUSIVE")
        conn.execute("BEGIN EXCLUSIVE")
        yield
    finally:
        conn.close()


@contextmanager
def let_go_after(lock, seconds):
    """`lock` held by another thread for `seconds` from the block's start."""
    taken = threading.Event()

    def hold():
        with lock:
            taken.set()
            time.sleep(seconds)

    thread = threading.Thread(target=hold)
    thread.start()
    try:
        assert taken.wait(WAIT_S)
        yield
    finally:
        thread.join()


def test_the_lock_and_sqlites_wait_at_the_open_share_one_deadline(monkeypatch):
    make_index(lambda conn: add(conn, "k1", "the widget"))
    n = index.current()
    real_hold, real_connect, real_busy = index._hold, store.connect_read_only, index.set_busy_wait
    held, sqlites = [], []

    def timed_hold(n, env, wait):
        began = time.monotonic()
        try:
            return real_hold(n, env, wait)
        finally:
            held.append((wait, time.monotonic() - began))

    def noted_connect(path, *, timeout_s, **kw):
        sqlites.append(timeout_s)
        return real_connect(path, timeout_s=timeout_s, **kw)

    def noted_busy(conn, wait_s):
        sqlites.append(wait_s)
        real_busy(conn, wait_s)

    monkeypatch.setattr(index, "_hold", timed_hold)
    monkeypatch.setattr(store, "connect_read_only", noted_connect)
    monkeypatch.setattr(index, "set_busy_wait", noted_busy)
    with sqlite_locked(index.db_path(n)):
        with let_go_after(files.lock(index.lock_path(n), timeout_s=0), 0.7):
            started = time.monotonic()
            with pytest.raises(TimeoutError):
                find_typed("widget", timeout_s=1.0)
            took = time.monotonic() - started
    # The whole second went, and SQLite was given only what the lock's wait left of it,
    # by the clock the search keeps: a loaded machine's late return moves neither.
    assert took >= 1.0, took
    [(wait, waited)] = held
    assert wait <= 1.0
    assert sqlites and all(left <= wait - waited + 1e-9 for left in sqlites), (held, sqlites)
    assert find("widget") == {("claude", "s1"): Typed(1.0, "the widget")}


def test_the_second_tries_lock_waits_only_for_what_is_left(monkeypatch):
    make_index(lambda conn: add(conn, "k1", "the widget"))
    real = index._hold
    waits, gone_for = [], []

    def gone_at_first(n, env, wait):
        waits.append(wait)
        if len(waits) == 1:
            began = time.monotonic()
            time.sleep(0.3)
            gone_for.append(time.monotonic() - began)
            return None
        return real(n, env, wait)

    monkeypatch.setattr(index, "_hold", gone_at_first)
    assert find_typed("widget", timeout_s=1.0) == {("claude", "s1"): Typed(1.0, "the widget")}
    assert len(waits) == 2
    assert waits[0] <= 1.0
    # By the clock the search keeps, which on Windows can see a 0.3 s sleep as less.
    assert waits[1] <= waits[0] - gone_for[0] + 1e-9, (waits, gone_for)


def test_sqlites_wait_before_the_query_is_what_is_left(monkeypatch):
    make_index(lambda conn: add(conn, "k1", "the widget"))
    real = index.meta_get
    gone_for = []

    def slow_meta_get(conn, key, default=None):
        began = time.monotonic()
        time.sleep(0.6)
        gone_for.append(time.monotonic() - began)
        return real(conn, key, default)

    # The statement answers with the busy handler's wait it runs under, in milliseconds.
    waits = ("SELECT 'claude', 's1', 1.0, CAST((SELECT * FROM pragma_busy_timeout) AS TEXT)")
    monkeypatch.setattr(index, "meta_get", slow_meta_get)
    monkeypatch.setattr(typed, "query",
                        lambda words, **kw: (waits, [], typed.Words(), typed.Words()))
    found = find_typed("widget", timeout_s=1.0)
    # By the clock the search keeps, which on Windows can see a 0.6 s sleep as less; the
    # busy handler's wait is rounded up to the next millisecond.
    [gone] = gone_for
    assert int(found["claude", "s1"].text) <= math.ceil((1.0 - gone) * 1000 + 1e-6), (
        found, gone)


def refuse(path, *, late=False):
    if late:
        time.sleep(0.4)
    raise PermissionError(13, "Permission denied", str(path))


def refuse_to_open(monkeypatch, where, *, late=False):
    """Have the open of the generation's lock file, or of its database, fail as a file
    that can't be read does, at once or once `late` has used up the time."""
    if where == "lock":
        @contextmanager
        def refused_lock(path, *, timeout_s=None):
            refuse(path, late=late)
            yield

        monkeypatch.setattr(files, "shared_lock", refused_lock)
    else:
        monkeypatch.setattr(store, "connect_read_only",
                            lambda path, **kw: refuse(path, late=late))


@pytest.mark.parametrize("where", ["lock", "file"])
def test_a_file_of_the_index_that_cant_be_opened_gives_none_while_time_is_left(
        monkeypatch, where):
    make_index(lambda conn: add(conn, "k1", "the widget"))
    refuse_to_open(monkeypatch, where)
    assert find("widget") is None
    monkeypatch.undo()
    assert find("widget") == {("claude", "s1"): Typed(1.0, "the widget")}


@pytest.mark.parametrize("where", ["lock", "file"])
def test_a_file_of_the_index_that_cant_be_opened_once_time_is_up_raises_timeout(
        monkeypatch, where):
    make_index(lambda conn: add(conn, "k1", "the widget"))
    refuse_to_open(monkeypatch, where, late=True)
    with pytest.raises(TimeoutError):
        find_typed("widget", timeout_s=0.2)
    monkeypatch.undo()
    assert find("widget") == {("claude", "s1"): Typed(1.0, "the widget")}


def test_time_running_out_in_the_python_comparison_raises_timeout(monkeypatch):
    make_index(lambda conn: [add(conn, f"k{n}", f"école number {n}", session=f"s{n}",
                                 at=float(n)) for n in range(200)])
    real = typed.holds
    looked = []

    def slow_holds(body, words):
        looked.append(body)
        time.sleep(0.02)
        return real(body, words)

    monkeypatch.setattr(typed, "holds", slow_holds)
    started = time.monotonic()
    with pytest.raises(TimeoutError):
        find_typed("école", timeout_s=0.3)
    took = time.monotonic() - started
    assert 0.3 <= took < 1.3, took
    assert 0 < len(looked) < 200
    monkeypatch.undo()
    assert len(find("école")) == 200


def test_an_answer_reached_past_the_time_is_not_given(monkeypatch):
    make_index(lambda conn: add(conn, "k1", "the widget"))
    real = index.Reader.close

    def slow_close(self):
        time.sleep(0.4)
        real(self)

    monkeypatch.setattr(index.Reader, "close", slow_close)
    with pytest.raises(TimeoutError):
        find_typed("widget", timeout_s=0.2)
    monkeypatch.undo()
    assert find("widget") == {("claude", "s1"): Typed(1.0, "the widget")}


# -- the speed ------------------------------------------------------------------------

VOCABULARY = ("deploy", "widget", "pipeline", "release", "notes", "review", "the",
              "tests", "failing", "branch", "merge", "config", "schema", "index", "page",
              "session", "search", "please", "check", "again", "build", "import", "wire")


def big_index(prompts):
    """An index of `prompts` typed prompts, ten to a session, each of twenty-four words
    from `VOCABULARY`, and as many rows of the model's answers."""
    rng = random.Random(prompts)

    def fill(conn):
        batch = []
        for n in range(prompts):
            text = " ".join(rng.choice(VOCABULARY) for _ in range(24))
            batch.append((f"u{n}", "claude", f"s{n // 10}", None, float(n), "user", text,
                          "person"))
            batch.append((f"m{n}", "claude", f"s{n // 10}", None, float(n), "assistant",
                          text, "model"))
        conn.executemany("INSERT INTO rows (key, harness, session_id, agent_id, time, kind, "
                         "text, writer) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", batch)
    make_index(fill)


@pytest.mark.timed
@pytest.mark.parametrize(("prompts", "budget_ms"), [(10_000, 100), (100_000, 500)])
def test_a_search_of_typed_prompts_stays_inside_its_budget(prompts, budget_ms,
                                                            timed_reading):
    from moxi_dev.testing import timed_slack

    big_index(prompts)
    # The first search that reads prompts also loads sessions' readers of Claude Code and
    # Codex, once in a process (70 to 100 ms on Windows). The limit is for a search.
    assert find("tests")
    took = []
    for query in ("widget", "deploy wire", "schema import branch"):
        started = time.perf_counter()
        found = find_typed(query, timeout_s=WAIT_S)
        took.append((time.perf_counter() - started) * 1000)
        assert found
    slowest = max(took)
    timed_reading(slowest, budget_ms, "ms")
    assert slowest < budget_ms * timed_slack(), took
