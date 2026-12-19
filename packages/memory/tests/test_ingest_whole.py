"""Grok and Muse sessions in the index: found with their project, read whole and put there
in one transaction, and left out with a sessions too old to read them right."""

import os
import sqlite3
import sys
from types import SimpleNamespace

import pytest
from moxi import modules
from moxi_sessions import api

from moxi_memory import api as memory_api
from moxi_memory import index, ingest, links, rows, state, table

T = api.testing
opens_the_index = pytest.mark.skipif(
    sys.platform == "win32", reason="Windows: memory's index locks with fcntl")
both = pytest.mark.parametrize("harness", ["grok", "muse"])


def config(**over):
    return {"harnesses": ["claude", "codex", "opencode", "pi", "grok", "muse"],
            "index.include_subagents": False, "index.tail_chars": 1000,
            "redact.sets": ["credentials", "broad"], **over}


def run(mode="walk", harness=None, sid=None, **over):
    return ingest.run(mode, harness, sid, config=config(**over),
                      launcher=links.Link(links.NONE), then=lambda args: None)


def session(harness, **kw):
    """A made-up session of `harness` with one way to add to it: `turn` writes a prompt, a
    call with its result, and an answer."""
    made = (T.GrokSession if harness == "grok" else T.MuseSession)(api.root(harness), **kw)
    named = "turn_id" if harness == "grok" else "run_id"
    if harness == "muse":
        made.head()

    def turn(name, *, command="make"):
        turn_id = {named: f"turn-{name}"}
        made.user(f"{name} question")
        if harness == "muse":
            made.started(f"turn-{name}")
        call = made.tool_call("Bash", {"command": f"{command} {name}"}, **turn_id)
        made.tool_result(call, f"{name} output", **turn_id)
        made.assistant(f"{name} answer", **turn_id)

    made.turn = turn
    return made


def later(made):
    """Move the file's time on, so a walk lists it whatever the clock's grain."""
    st = os.stat(made.path)
    os.utime(made.path, ns=(st.st_atime_ns, st.st_mtime_ns + 2_000_000_000))


def held():
    """Everything the index holds, for a whole comparison."""
    with index.open_read() as r:
        return {name: r.conn.execute(f"SELECT * FROM {name} ORDER BY 1, 2, 3").fetchall()
                for name in ("rows", "tails", "sources", "secret_calls")}


def found(words, **kw):
    return {h.session_id for h in memory_api.search(words, **kw).hits}


def lock_is_free():
    with index.writer():
        return True


# -- found ---------------------------------------------------------------------------------

@opens_the_index
@both
def test_a_session_is_found_with_its_answer_its_project_and_its_result(harness, tmp_path):
    project = tmp_path / "gadgets"
    (project / ".git").mkdir(parents=True)
    made = session(harness, cwd=str(project))
    made.turn("zebra")
    made.write()
    assert run().sources == 1
    hits = memory_api.search("zebra answer", project="gadgets", harness=harness).hits
    assert hits and {(h.harness, h.session_id) for h in hits} == {(harness, made.session_id)}
    with index.open_read() as r:
        assert set(r.conn.execute("SELECT kind, writer, agent_id FROM rows")) >= {
            ("user", "unknown", None), ("assistant", "model", None), ("tool", "model", None)}
    assert found("output") == set()
    assert found("output", results=True) == {made.session_id}
    assert table.row(state.connect(), harness, made.session_id).cwd == str(project)


@opens_the_index
def test_an_index_from_before_gains_the_sessions_on_an_ordinary_walk():
    claude = T.ClaudeTranscript(api.root("claude"))
    claude.user("zebra in claude")
    claude.write()
    for harness in ("grok", "muse"):
        made = session(harness)
        made.turn("zebra")
        made.write()
    four = ["claude", "codex", "opencode", "pi"]
    run(harnesses=four)
    assert {h.harness for h in memory_api.search("zebra").hits} == {"claude"}
    with index.open_read() as r:
        generation = r.generation
    assert run().sources == 2
    assert {h.harness for h in memory_api.search("zebra").hits} == {"claude", "grok", "muse"}
    with index.open_read() as r:
        assert r.generation == generation


# -- a file written again ------------------------------------------------------------------

@opens_the_index
@both
@pytest.mark.parametrize("grown", [False, True])
def test_the_turns_a_cut_file_lost_are_found_in_neither_tier(harness, grown):
    made = session(harness)
    made.turn("kept")
    keep = len(made.lines)
    made.turn("zebra", command="cat ~/.ssh/id_rsa")
    made.write()
    run()
    assert found("zebra") and held()["secret_calls"]
    size = os.path.getsize(made.path)
    del made.lines[keep:]
    if grown:
        for n in range(8):
            made.turn(f"walrus{n}")
    made.write()
    assert (os.path.getsize(made.path) > size) is grown
    later(made)
    run()
    assert found("zebra") == found("zebra", results=True) == set()
    assert found("kept") and found("kept", results=True)
    assert held()["secret_calls"] == []
    assert bool(found("walrus3", results=True)) is grown


@opens_the_index
def test_a_source_whose_path_differs_only_by_a_wildcard_character_loses_nothing():
    ids = [f"0190d000-0000-7000-8000-00000000a1{n:02}" for n in range(3)]
    made = [session("grok", session_id=sid, group=group)
            for sid, group in zip(ids, ("%2Fwork%2Fa_b", "%2Fwork%2FaXb", "x2Fworkx2Fa_b"))]
    for n, each in enumerate(made):
        each.turn(f"zebra{n}")
        each.write()
    run()
    del made[0].lines[1:]
    made[0].write()
    later(made[0])
    run()
    assert found("zebra0") == set()
    assert found("zebra1") == {ids[1]} and found("zebra2", results=True) == {ids[2]}


@opens_the_index
@both
def test_a_line_written_again_with_another_time_takes_it(harness):
    made = session(harness)
    made.turn("zebra")
    made.write()
    run()
    before = held()
    again = session(harness, start=made.clock + 5000)
    again.turn("zebra")
    again.write()
    later(again)
    run()
    after = held()
    with index.open_read() as r:
        times = [t for (t,) in r.conn.execute("SELECT time FROM rows UNION ALL "
                                              "SELECT time FROM tails")]
    assert len(after["rows"]) == len(before["rows"])
    assert min(times) >= made.clock + 5000


# -- a read that doesn't finish ------------------------------------------------------------

@opens_the_index
@both
@pytest.mark.parametrize("how", ["fails", "is killed", "is killed as it writes", "is stuck",
                                 "is written again"])
def test_a_read_that_does_not_finish_changes_nothing_and_is_done_again(harness, how,
                                                                        monkeypatch):
    made = session(harness)
    made.turn("old")
    made.write()
    run()
    before = held()
    made.lines.clear()
    if harness == "muse":
        made.head()
    made.turn("zebra")
    made.turn("walrus")
    made.write()
    later(made)
    real, calls = api.records_since, []

    def broken(item, cursor=None, **kw):
        if getattr(item, "source", item).harness != harness:
            return real(item, cursor, **kw)
        calls.append(cursor)
        assert len(calls) < 50, "the read never ends"
        batch = real(item, cursor, **{**kw, "max_bytes": 400})
        if len(calls) < 3:
            return batch
        if how == "fails":
            raise api.Unreadable("the disk went away")
        if how == "is killed":
            raise KeyboardInterrupt
        if how == "is written again":
            batch.reset = True
            return batch
        return SimpleNamespace(records=(), cursor=cursor, reset=False, complete=False)

    with monkeypatch.context() as patch:
        if how == "is killed as it writes":
            put = ingest._put_exactly

            def killed(conn, name, *rest):
                if name == "tails":
                    raise KeyboardInterrupt
                return put(conn, name, *rest)

            patch.setattr(ingest, "_put_exactly", killed)
        else:
            patch.setattr(api, "records_since", broken)
        if how.startswith("is killed"):
            with pytest.raises(KeyboardInterrupt):
                run()
        else:
            assert run().unreadable == 1
            assert [w.harness for w in state.read_waiting(state.connect())] == [harness]
    assert held() == before
    assert lock_is_free()
    run()
    assert found("zebra") and found("walrus") and found("old") == set()
    assert state.read_waiting(state.connect()) == []


@opens_the_index
@both
def test_a_file_that_ends_on_a_prompt_with_no_turn_is_read_to_its_end(harness):
    made = session(harness)
    made.turn("zebra")
    made.user("cancelled prompt")
    made.write()
    assert run().unreadable == 0
    assert found("zebra") and found("cancelled") == set()


# -- who asks ------------------------------------------------------------------------------

@opens_the_index
@both
def test_an_unchanged_file_is_not_opened_again(harness, monkeypatch):
    made = session(harness)
    made.turn("zebra")
    made.write()
    os.utime(made.path, (T.grok.START, T.grok.START))       # older than the walk
    run()

    def opened(*args, **kw):
        raise AssertionError("an unchanged file was read")

    for name in ("records_since", "records"):
        monkeypatch.setattr(api, name, opened)
    assert run().sources == 0
    later(made)         # its time moved, still before the last walk
    assert run().sources == 0


@opens_the_index
@both
@pytest.mark.parametrize("mode", ["turn", "gone"])
def test_a_session_read_at_its_turn_or_its_end_is_read_whole(harness, mode, monkeypatch):
    made = session(harness)
    made.turn("zebra")
    made.write()
    run()
    made.lines.clear()
    if harness == "muse":
        made.head()
    for n in range(4):
        made.turn(f"walrus{n}")
    made.write()
    later(made)
    real, cursors = api.records_since, []

    def noted(item, cursor=None, **kw):
        cursors.append(cursor)
        return real(item, cursor, **kw)

    monkeypatch.setattr(api, "records_since", noted)
    run(mode, harness, made.session_id)
    assert cursors == [None]        # at a session's end, the walk after it reads it no more
    run()
    assert cursors == [None]        # nor does a later walk: the file hasn't changed since
    assert found("zebra", results=True) == set() and found("walrus0") and found("walrus3")


# -- rebuilds ------------------------------------------------------------------------------

@opens_the_index
def test_a_version_rebuild_brings_back_no_row_of_a_source_it_read_whole(monkeypatch):
    """One session in two places, one of them gone: the row the gone file gave is kept,
    and the last turn the file still there has lost is not."""
    here, gone = session("grok"), session("grok", group="%2Felsewhere")
    here.turn("gnu")
    keep = len(here.lines)
    here.turn("zebra")
    here.write()
    gone.turn("walrus")
    run()
    with index.writer() as w:
        conn = w.connect()
        conn.execute("INSERT INTO rows (key, harness, session_id, kind, text) "
                     "VALUES (?, 'grok', ?, 'user', 'walrus kept')",
                     (f"grok|{gone.path}@line:1|0", gone.session_id))
        conn.execute("INSERT INTO sources (harness, source, session_id) "
                     "VALUES ('grok', ?, ?)", (str(gone.path), gone.session_id))
        conn.close()
    del here.lines[keep:]
    here.write()
    monkeypatch.setattr(rows, "redact_version", lambda: 10_000)
    run("rebuild")
    assert found("gnu") and found("walrus") and found("zebra", results=True) == set()


# -- an older sessions ---------------------------------------------------------------------

def older(monkeypatch):
    real = modules.load
    monkeypatch.setattr(modules, "load", lambda name, *, interface=None: (
        SimpleNamespace(api=None, reason="older", state="failing")
        if name == "sessions" and interface is not None and interface > 12
        else real(name, interface=interface)))


@opens_the_index
def test_with_an_older_sessions_neither_is_read_or_recorded(monkeypatch):
    for harness in ("grok", "muse"):
        made = session(harness)
        made.turn("zebra")
        made.write()
    with monkeypatch.context() as patch:
        older(patch)
        assert run().sources == 0
        run("turn", "grok", T.grok.SESSION)
        assert held() == {"rows": [], "tails": [], "sources": [], "secret_calls": []}
        with index.open_read() as r:
            assert not [k for (k,) in r.conn.execute("SELECT key FROM meta")
                        if k.endswith((".grok", ".muse"))]
            assert index.meta_get(r.conn, "first_read") == "1"
    assert run().sources == 2       # the first walk with a newer one reads them


@opens_the_index
def test_a_rebuild_with_an_older_sessions_keeps_what_the_index_held(monkeypatch):
    made = session("grok")
    made.turn("zebra")
    made.write()
    run()
    before = held()
    older(monkeypatch)
    run("rebuild")
    assert [r[1:] for r in held()["rows"]] == [r[1:] for r in before["rows"]]
    assert held()["sources"] == before["sources"]
    assert table.row(state.connect(), "grok", made.session_id) is not None


@opens_the_index
def test_a_config_that_lists_four_harnesses_reads_only_those():
    for harness in ("grok", "muse"):
        made = session(harness)
        made.turn("zebra")
        made.write()
    assert run(harnesses=["claude", "codex", "opencode", "pi"]).sources == 0
    assert found("zebra") == set()


# -- a source's keys, on any system --------------------------------------------------------

@pytest.mark.parametrize("path", [
    "/home/you/.grok/sessions/%2Fwork%2Fa_b/s-1/updates.jsonl",
    r"C:\Users\you\.grok\sessions\C%3A%5Cwork%5Ca_b\s-1\updates.jsonl",
    r"\\nas\you@home\muse\2026\11\29\s-1\session.jsonl"])
def test_only_a_sources_own_rows_are_replaced(path):
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE tails (key TEXT NOT NULL UNIQUE, text TEXT)")
    others = [f"grok|{path.replace('_', 'X')}@line:1|0", f"grok|{path.replace('%', '_')}x@line:1|0",
              f"grok|{path}.bak@line:1|0", f"muse|{path}@line:1|0", f"grok|{path}@x/y@line:1|0",
              f"grok|{path.upper()}@line:1|0"]
    own = [f"grok|{path}@line:{n}|0" for n in (1, 2, 10)]
    others = [key for key in others if key not in own]      # a path with no such character
    conn.executemany("INSERT INTO tails VALUES (?, 'old')", [(k,) for k in others + own])
    wrote = ingest._put_exactly(conn, "tails", "grok", path, [
        {"key": own[0], "text": "old"}, {"key": own[1], "text": "new"},
        {"key": f"grok|{path}@line:11|0", "text": "new"}])
    assert wrote == 2
    assert dict(conn.execute("SELECT key, text FROM tails")) == {
        **dict.fromkeys(others, "old"), own[0]: "old", own[1]: "new",
        f"grok|{path}@line:11|0": "new"}
    assert ingest._put_exactly(conn, "tails", "grok", path, []) == 0
    assert {k for (k,) in conn.execute("SELECT key FROM tails")} == set(others)
