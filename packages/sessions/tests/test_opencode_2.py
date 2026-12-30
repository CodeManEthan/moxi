"""OpenCode 2's store: found by its own tables, listed and read, alone and beside OpenCode
1's in one database; its rows into the one shape, child sessions, forks, compactions, and
the forward cursor over it.

Every database here is built by `moxi_sessions.testing.OpenCode2Db` (and `OpenCodeDb` for
the first store) under the test's tmp.
"""

from __future__ import annotations

import json
import sqlite3

import pytest

from moxi_sessions import catalog, cli, opencode
from moxi_sessions.find import find, sources, subagents
from moxi_sessions.opencode import (STORE_1, STORE_2, Cursor, MissingSession, Snapshot,
                                    UnknownSchema, since)
from moxi_sessions.read import last_request, records, records_back, records_since, window
from moxi_sessions.shape import (UNKNOWN, Malformed, Marker, Message, Other, Request,
                                 ToolCall, ToolResult)
from moxi_sessions.source import Source
from moxi_sessions.testing import OpenCode2Db, OpenCodeDb


@pytest.fixture
def db(tmp_path) -> OpenCode2Db:
    return OpenCode2Db(tmp_path / "opencode")


def one_turn(db: OpenCode2Db):
    """A session: a prompt, a step with a thought and a tool call, a step that answers,
    and the execution's end."""
    s = db.session(title="fix the tests")
    user = s.user("run the tests")
    first = s.assistant()
    first.reasoning("which suite?")
    first.tool("shell", {"command": "pytest -q"}, output="3 passed", call_id="call_1")
    first.complete(input_tokens=900, output=40, reasoning=3, cache_read=1200, cache_write=7,
                   cost=0.25, finish="tool-calls")
    second = s.assistant()
    second.text("all green")
    second.complete(input_tokens=5, output=6, cache_read=2100)
    s.idle()
    return s, user, first, second


def read(path, session_id, **kw):
    with Snapshot(path) as snap:
        return list(snap.records(session_id, **kw))


# --- the store's tables ---------------------------------------------------------------

def test_the_builder_has_the_real_stores_tables_column_for_column(db):
    db.session()
    conn = sqlite3.connect(db.write())
    try:
        tables = {name for (name,) in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")}
        columns = {table: [row[1] for row in conn.execute(f"PRAGMA table_info({table})")]
                   for table in ("session_v2", "session_message", "session_part",
                                 "session_inbox")}
    finally:
        conn.close()
    assert {"session_v2", "session_message", "session_part", "session_inbox"} <= tables
    assert not {"session", "message", "part"} & tables
    assert len(columns["session_v2"]) == 38
    assert columns["session_message"] == ["id", "session_id", "type", "seq",
                                          "time_created", "time_updated", "data"]
    assert columns["session_part"] == ["message_id", "session_id", "ordinal", "type",
                                       "call_id", "time_created", "time_updated", "data"]
    assert columns["session_inbox"] == ["id", "session_id", "type", "payload", "delivery",
                                        "wake_on_restart", "enqueued_seq", "time_created"]
    for table in ("session_v2", "session_message", "session_part"):
        assert set(opencode.COLUMNS[table]) <= set(columns[table])


def test_a_2x_store_alone_is_found_by_its_own_tables(db):
    s, *_ = one_turn(db)
    with Snapshot(db.write()) as snap:
        assert snap.stores() == (STORE_2,)
        assert snap.require_stores() == (STORE_2,)
        assert snap.store_of(s.id) == STORE_2
        assert snap.has_session(s.id) and not snap.has_session("ses_missing")


def test_a_database_with_neither_store_is_an_unknown_schema(tmp_path):
    path = tmp_path / "opencode.db"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE project (id text)")
    conn.close()
    with Snapshot(path) as snap, pytest.raises(UnknownSchema, match="no `session` table"):
        snap.sessions()


def test_a_2x_store_missing_a_column_the_reader_reads_names_it(tmp_path):
    path = tmp_path / "opencode.db"
    conn = sqlite3.connect(path)
    conn.executescript("CREATE TABLE session_v2 (id text, parent_id text);")
    conn.close()
    with Snapshot(path) as snap:
        with pytest.raises(UnknownSchema, match="`session_v2` table has no `title` column"):
            snap.sessions()


def test_a_later_2x_with_a_column_more_still_reads(db):
    s, *_ = one_turn(db)
    path = db.write()
    conn = sqlite3.connect(path)
    conn.execute("ALTER TABLE session_v2 ADD COLUMN later text")
    conn.execute("ALTER TABLE session_message ADD COLUMN later text")
    conn.close()
    with Snapshot(path) as snap:
        assert [row.id for row in snap.sessions()] == [s.id]
        assert snap.last_request(s.id) is not None


def test_the_reader_only_reads_the_2x_store(db, monkeypatch):
    # Every statement the reader runs on a 2.x store is one its authorizer allows, and
    # it writes nothing: the database is byte for byte the same after the reads.
    s, _user, first, _second = one_turn(db)
    child = s.child(title="look around")
    child.user("look")
    first.tool("subagent", {"prompt": "look"}, metadata={"sessionID": child.id},
               call_id="c2")
    path = db.write()
    before = path.read_bytes()
    decisions = []
    real = opencode.authorize

    def recording(*args):
        verdict = real(*args)
        decisions.append((args[:3], verdict))
        return verdict

    monkeypatch.setattr(opencode, "authorize", recording)
    with Snapshot(path) as snap:
        snap.require_stores()
        snap.sessions(updated_since=0)
        snap.session(s.id)
        snap.children(s.id)
        snap.records_back(s.id)
        snap.last_request(child.id)
    got = since(path)
    first.update_part((first.id, 0), {"text": "which suite, then?"})
    db.write()
    before = path.read_bytes()
    since(path, got.cursor, session_id=s.id)
    since(path, got.cursor)
    assert decisions and [d for d in decisions if d[1] != sqlite3.SQLITE_OK] == []
    assert path.read_bytes() == before


# --- a home with both stores ----------------------------------------------------------

@pytest.fixture
def both(tmp_path):
    """A database OpenCode 1 wrote first, with OpenCode 2's tables added beside."""
    first = OpenCodeDb(tmp_path / "opencode")
    old = first.session(title="from one", at=1793354400.0)
    old.user("hello one")
    first.write()
    second = OpenCode2Db(tmp_path / "opencode", start=1793358000.0)
    new = second.session(title="from two")
    new.user("hello two")
    a = new.assistant()
    a.text("hi")
    a.complete(input_tokens=10, output=2)
    second.write()
    return first, old, second, new


def test_a_home_with_both_stores_lists_the_sessions_of_both_each_once(both):
    first, old, _second, new = both
    with Snapshot(first.path) as snap:
        assert snap.stores() == (STORE_2, STORE_1)
        assert [row.id for row in snap.sessions()] == [old.id, new.id]
        assert snap.store_of(old.id) == STORE_1 and snap.store_of(new.id) == STORE_2
        assert snap.session(old.id).title == "from one"
        assert snap.session(new.id).version == "2.7.0"
        assert [r.text for r in snap.records(old.id) if r.kind == "message"] == [
            "hello one"]
        assert [r.text for r in snap.records(new.id) if r.kind == "message"] == [
            "hello two", "hi"]
        with pytest.raises(MissingSession):
            snap.session("ses_missing")


def test_a_session_both_stores_hold_lists_once_as_the_2x_row(both, tmp_path):
    first, old, second, _new = both
    copy = second.session(title="moved over")
    second.rows["session_v2"].pop((copy.id,))
    second._dirty.pop(("session_v2", (copy.id,)))
    row = dict(first.rows["session"][old.id])
    second.put("session_v2", {**{c: None for c in
                                 ("fork_session_id", "fork_boundary", "time_busy",
                                  "time_idle", "idle_outcome")},
                              **{k: row[k] for k in row if k != "time_archived"},
                              "path": "", "title": "the 2.x row", "version": "2.7.0"})
    second.write()
    with Snapshot(first.path) as snap:
        listed = [r for r in snap.sessions() if r.id == old.id]
        assert [r.title for r in listed] == ["the 2.x row"]
        assert snap.store_of(old.id) == STORE_2


def test_find_and_list_reach_both_stores(both, tmp_path):
    first, old, _second, new = both
    listing = sources("opencode", root=first.path)
    assert listing.ok
    assert [e.source.session_id for e in listing] == [old.id, new.id]
    assert [e.header.title for e in listing] == ["from one", "from two"]
    for session in (old, new):
        hit = find("opencode", session.id, root=first.path)
        assert [h.source.session_id for p in hit.probes for h in p.hits] == [session.id]


def test_moxi_sessions_lists_a_2x_session(both, tmp_path, monkeypatch, capsys):
    first, old, _second, new = both
    home = tmp_path / "home"
    data = home / ".local" / "share" / "opencode"
    data.mkdir(parents=True)
    (data / "opencode.db").write_bytes(first.path.read_bytes())
    monkeypatch.setenv("HOME", str(home))
    for name in ("CLAUDE_CONFIG_DIR", "CODEX_HOME", "XDG_DATA_HOME", "GROK_HOME"):
        monkeypatch.delenv(name, raising=False)
    catalog.reset()
    try:
        code = cli.main(["list", "--harness", "opencode", "--json"], prog="moxi sessions")
        out, _err = capsys.readouterr()
    finally:
        catalog.reset()
    assert code == 0
    listed = json.dumps(json.loads(out))
    assert new.id in listed and old.id in listed
    code = cli.main(["find", new.id, "--harness", "opencode"], prog="moxi sessions")
    out, _err = capsys.readouterr()
    assert (code, out) == (0, f"{data / 'opencode.db'}\n")


def test_the_api_reads_a_2x_session_and_its_header(db):
    s, *_ = one_turn(db)
    path = db.write()
    with records(Source("opencode", str(path), s.id)) as got:
        row = got.header.session_row
        kinds = [r.kind for r in got]
    assert row.title == "fix the tests" and row.version == "2.7.0"
    assert row.model == {"id": "big-pickle", "providerID": "opencode"}
    assert kinds.count("request") == 2 and "tool_call" in kinds


# --- the mapping ------------------------------------------------------------------------

def test_a_turn_maps_into_the_one_shape(db):
    s, user, first, second = one_turn(db)
    got = read(db.write(), s.id)
    assert [(r.kind, r.raw_kind) for r in got] == [
        ("message", "message/user"),
        ("message", "message/assistant"), ("message", "part/reasoning"),
        ("tool_call", "part/tool"), ("tool_result", "part/tool"),
        ("request", "message/assistant"),
        ("message", "message/assistant"), ("request", "message/assistant"),
        ("other", "message/idle")]
    prompt = got[0]
    assert prompt.role == "user" and prompt.text == "run the tests"
    assert prompt.turn_id == user.id and prompt.injected is UNKNOWN
    assert prompt.at == {"table": "session_message", "id": user.id}
    assert all(r.turn_id == user.id for r in got)
    assert got[2].reasoning is True and got[2].text == "which suite?"
    assert got[2].at == {"table": "session_part", "id": f"{first.id}:0"}
    call, result = got[3], got[4]
    assert isinstance(call, ToolCall) and call.name == "shell" and call.call_id == "call_1"
    assert call.input == {"command": "pytest -q"}
    assert isinstance(result, ToolResult) and result.output == "3 passed"
    assert result.is_error is False and result.size_bytes == 8
    req = got[5]
    assert isinstance(req, Request) and req.request_id == first.id and req.final
    assert (req.provider, req.model) == ("opencode", "big-pickle")
    assert req.input_tokens == 900 + 1200 + 7 and req.output_tokens == 43
    assert req.cache_read_input_tokens == 1200 and req.cache_creation_input_tokens == 7
    assert req.reasoning_output_tokens == 3 and req.cost_usd == 0.25
    data = first.data
    assert req.start_time == data["time"]["created"] / 1000
    assert req.time == data["time"]["completed"] / 1000
    assert req.extra["message_time"] == req.start_time
    assert req.extra["finish"] == "tool-calls"
    assert got[6].text == "all green" and got[6].content_kinds == ("text",)
    assert isinstance(got[8], Other) and got[8].recognised is True
    assert got[8].extra["outcome"] == "succeeded"


def test_a_step_still_running_is_not_final_and_has_no_tokens(db):
    s = db.session()
    s.user("go")
    a = s.assistant()
    a.tool("shell", {"command": "sleep 9"}, status="running")
    got = read(db.write(), s.id)
    req = [r for r in got if r.kind == "request"]
    assert len(req) == 1 and req[0].final is False
    assert req[0].input_tokens is UNKNOWN and req[0].time is UNKNOWN
    assert known_start(req[0])
    assert [r.kind for r in got].count("tool_result") == 0
    with Snapshot(db.path) as snap:
        assert snap.last_request(s.id) is None


def known_start(req) -> bool:
    return isinstance(req.start_time, float)


def test_a_failed_tool_gives_its_error_as_the_result(db):
    s = db.session()
    s.user("go")
    a = s.assistant()
    a.tool("shell", {"command": "false"}, status="error", error="exit 1")
    a.complete(finish="tool-calls")
    result = [r for r in read(db.write(), s.id) if r.kind == "tool_result"]
    assert [(r.output, r.is_error) for r in result] == [("exit 1", True)]


def test_a_synthetic_message_is_injected_and_opens_a_turn(db):
    s = db.session()
    s.user("start a helper")
    note = s.synthetic("<background-result>done</background-result>",
                       metadata={"source": "subagent"})
    a = s.assistant()
    a.complete(input_tokens=1)
    got = read(db.write(), s.id)
    message = got[1]
    assert message.role == "user" and message.injected is True
    assert message.raw_kind == "message/synthetic"
    assert got[-1].kind == "request" and got[-1].turn_id == note.id


def test_unknown_message_and_part_types_are_passed_over(db):
    s = db.session()
    s.user("go")
    s.message("model-switched", {"model": {"id": "x", "providerID": "y"}})
    s.message("hologram", {"what": "a later kind"})
    a = s.assistant()
    a.part("diagram", {"type": "diagram"})
    a.complete()
    got = read(db.write(), s.id)
    others = [(r.raw_kind, r.recognised) for r in got if isinstance(r, Other)]
    assert others == [("message/model-switched", True), ("message/hologram", False),
                      ("part/diagram", False)]
    assert [r.kind for r in got if r.kind == "request"] == ["request"]


def test_a_row_that_does_not_decode_is_malformed(db):
    s = db.session()
    s.user("go")
    s.message("assistant", "{not json")
    got = read(db.write(), s.id)
    assert isinstance(got[1], Malformed) and got[1].raw_kind == "message/assistant"


def test_a_compaction_is_a_message_a_request_and_a_marker_once_completed(db):
    s = db.session()
    s.user("go")
    s.compaction(status="failed", used={"input": 200, "output": 10, "reasoning": 0,
                                        "cache": {"read": 0, "write": 0}})
    s.compaction(status="running")
    done = s.compaction(status="completed", reason="auto", summary="So far.",
                        used={"input": 300, "output": 20, "reasoning": 0,
                              "cache": {"read": 0, "write": 0}})
    got = read(db.write(), s.id)
    compact = [r for r in got if r.raw_kind == "message/compaction"]
    assert [r.kind for r in compact] == ["message", "request", "message", "message",
                                         "request", "marker"]
    marker = compact[-1]
    assert isinstance(marker, Marker) and marker.marker == "compaction"
    assert marker.trigger == "auto" and marker.at["id"] == done.id
    assert compact[3].text == "So far." and compact[3].injected is True
    with Snapshot(db.path) as snap:
        assert snap.last_request(s.id).request_id == done.id
        assert snap.session(s.id).tokens_input == 500


def test_session_totals_and_the_row_read_as_on_1x(db):
    s, *_ = one_turn(db)
    s.update(revert='{"messageID":"msg_x"}')
    with Snapshot(db.write()) as snap:
        row = snap.session(s.id)
    assert row.parent_id is None and row.work_dir == "/work/project"
    assert row.revert_pending is True and row.time_compacting is None
    assert (row.tokens_input, row.tokens_output, row.tokens_reasoning,
            row.tokens_cache_read, row.tokens_cache_write) == (905, 46, 3, 3300, 7)
    assert row.cost == 0.25


# --- children and forks -----------------------------------------------------------------

def test_a_subagents_session_is_a_child_named_by_its_call(db):
    s, _user, first, _second = one_turn(db)
    child = s.child(title="look around")
    child.user("look")
    first.tool("subagent", {"agent": "general", "prompt": "look"},
               metadata={"sessionID": child.id, "status": "running"}, call_id="call_sub")
    path = db.write()
    with Snapshot(path) as snap:
        kids = snap.children(s.id)
        assert [(k.agent_id, k.agent_type, k.description, k.tool_use_id, k.spawn_depth)
                for k in kids] == [(child.id, "general", "look around", "call_sub", 1)]
        assert all(r.agent_id == child.id for r in snap.records(child.id))
        assert snap.children(child.id) == []
    listing = subagents(Source("opencode", str(path), s.id))
    assert [e.agent_id for e in listing] == [child.id]


def test_a_fork_is_a_session_of_its_own_not_a_child(db):
    s, *_ = one_turn(db)
    fork = db.session(title="fix the tests (fork #1)", fork_of=s.id)
    fork.message("user", {"text": "run the tests"},
                 message_id=f"msg_{s.id[4:]}_4")
    fork.synthetic("<fork-notice>a fork</fork-notice>")
    fork.user("go on")
    path = db.write()
    with Snapshot(path) as snap:
        assert snap.session(fork.id).parent_id is None
        assert snap.children(s.id) == []
        got = [r for r in snap.records(fork.id) if r.kind == "message"]
    assert [r.text for r in got] == ["run the tests", "<fork-notice>a fork</fork-notice>",
                                     "go on"]
    assert all(r.agent_id is None for r in got)


# --- the forward cursor -----------------------------------------------------------------

def test_the_cursor_reads_what_changed_in_the_2x_store(db):
    s, _user, _first, second = one_turn(db)
    path = db.write()
    got = since(path, session_id=s.id)
    assert got.read and got.cursor.second is not None
    assert len([r for r in got.records if r.kind == "request"]) == 2
    # The first read opens the database's write-ahead log, which changes the files.
    got = since(path, got.cursor, session_id=s.id)
    assert got.records == ()
    assert since(path, got.cursor, session_id=s.id).read is False

    s.user("and again")
    third = s.assistant()
    third.text("again")
    db.write()
    later = since(path, got.cursor, session_id=s.id)
    assert [(r.kind, r.raw_kind) for r in later.records] == [
        ("message", "message/user"), ("message", "message/assistant"),
        ("request", "message/assistant")]
    second.update_part((second.id, 0), {"text": "all green, really"})
    db.write()
    changed = since(path, later.cursor, session_id=s.id)
    assert [r.text for r in changed.records if r.kind == "message"] == [
        "all green, really"]
    assert {r.turn_id for r in changed.records} == {_user.id}
    db.delete(third.id)
    db.write()
    assert since(path, changed.cursor, session_id=s.id).gone == 1


def test_the_cursor_round_trips_and_an_older_one_reads_the_2x_store_whole(both):
    first, old, _second, new = both
    whole = since(first.path)
    assert {r.session_id for r in whole.records} == {old.id, new.id}
    back = Cursor.from_dict(json.loads(json.dumps(whole.cursor.to_dict())))
    assert back == whole.cursor
    older = whole.cursor.to_dict()
    del older["second"]
    stale = Cursor.from_dict(older)
    assert stale is not None and stale.second is None
    second_read = since(first.path, Cursor.from_dict({**older, "size": 0}))
    assert {r.session_id for r in second_read.records} == {new.id}
    assert Cursor.from_dict({**whole.cursor.to_dict(), "second": {"t": "x"}}) is None


def test_records_since_reads_a_2x_session(db):
    s, *_ = one_turn(db)
    path = db.write()
    batch = records_since(Source("opencode", str(path), s.id), kinds=("request",))
    assert [r.kind for r in batch.records] == ["request", "request"]
    assert batch.header is not None and batch.header.session_row.id == s.id


def test_the_backward_reads_and_the_window_read_a_2x_session(db):
    s, user, _first, second = one_turn(db)
    later = s.user("and now?")
    a = s.assistant()
    a.text("now this")
    a.complete(input_tokens=3)
    path = db.write()
    source = Source("opencode", str(path), s.id)
    with records(source) as forward:
        ahead = list(forward)
    back = records_back(source)
    assert list(back) == list(reversed(ahead))
    assert last_request(source).request.request_id == a.id
    seen = window(source, turns=1)
    assert {r.turn_id for r in seen.records} == {later.id}
    assert seen.has_earlier and seen.before == later.id
    earlier = window(source, turns=1, before=seen.before)
    assert {r.turn_id for r in earlier.records} == {user.id}
    assert second.id in {r.at["id"] for r in earlier.records}
