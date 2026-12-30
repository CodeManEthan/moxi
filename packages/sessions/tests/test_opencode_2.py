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


# --- a 1.x session OpenCode 2 copied into its own store ---------------------------------

#: A session OpenCode 1.19.6 wrote, with a text answer and a tool call, and the copy
#: OpenCode 2.7.0 made of it at its first start: message rows only, an assistant's
#: content in its own `data.content`. A stand-in model made up every answer.
USER_1 = "msg_2c6e80470001F0BTfof7Omst5n"
STEP_1 = "msg_2c6e808c600156HeVqpz3ia3vn"
STEP_2 = "msg_2c6e80cd4001rBJxaJu4x1Kbvm"
MODEL_2 = {"providerID": "standin", "id": "fake-1", "variant": "default"}
TOKENS = {"input": 100, "output": 5, "reasoning": 2, "cache": {"write": 0, "read": 20}}
ASSISTANT_1 = {"parentID": USER_1, "role": "assistant", "mode": "build", "agent": "build",
               "path": {"cwd": "/work/project", "root": "/"}, "cost": 0,
               "tokens": {"total": 127, **TOKENS}, "modelID": "fake-1",
               "providerID": "standin"}
ROWS_1 = [
    (USER_1, {"role": "user", "time": {"created": 1798633423984}, "agent": "build",
              "model": {"providerID": "standin", "modelID": "fake-1"},
              "summary": {"diffs": []}},
     [("prt_2c6e80479001Lq6bhUE9Jy1u10", {"type": "text",
                                          "text": "USE-SHELL: run the echo"})]),
    (STEP_1, {**ASSISTANT_1, "time": {"created": 1798633425094, "completed": 1798633426128},
              "finish": "tool-calls"},
     [("prt_2c6e80cad001DWSk2rxJDiVS1Z", {"type": "step-start"}),
      ("prt_2c6e80cb20017PjETSdzsjbIFx", {
          "type": "tool", "tool": "invalid", "callID": "call_1",
          "state": {"status": "completed",
                    "input": {"tool": "shell",
                              "error": "Model tried to call unavailable tool 'shell'."},
                    "output": "The arguments provided to the tool are invalid.",
                    "metadata": {"truncated": False}, "title": "Invalid Tool",
                    "time": {"start": 1798633426109, "end": 1798633426113}}}),
      ("prt_2c6e80cc8001V2aoYawX1dgipl", {"reason": "tool-calls", "type": "step-finish",
                                          "tokens": {"total": 127, **TOKENS}, "cost": 0})]),
    (STEP_2, {**ASSISTANT_1, "time": {"created": 1798633426132, "completed": 1798633426193},
              "finish": "stop"},
     [("prt_2c6e80cfc001IddhmPVIuIZMEA", {"type": "step-start"}),
      ("prt_2c6e80d00001d1w7LQrfdycHfY", {"type": "text", "text": "Stand-in answer 2.",
                                          "time": {"start": 1798633426176,
                                                   "end": 1798633426182}}),
      ("prt_2c6e80d0a001S5BOPabSS4sOXI", {"reason": "stop", "type": "step-finish",
                                          "tokens": {"total": 127, **TOKENS},
                                          "cost": 0})]),
]
ROWS_2 = [
    (0, "user", USER_1, 1798633423984,
     {"text": "USE-SHELL: run the echo", "time": {"created": 1798633423984}}),
    (1, "assistant", STEP_1, 1798633425094,
     {"agent": "build", "model": MODEL_2, "content": [{
         "type": "tool", "id": "call_1", "name": "invalid",
         "state": {"status": "completed",
                   "input": {"tool": "shell",
                             "error": "Model tried to call unavailable tool 'shell'."},
                   "content": [{"type": "text",
                                "text": "The arguments provided to the tool are invalid."}],
                   "metadata": {"truncated": False}},
         "time": {"created": 1798633426109, "completed": 1798633426113}}],
      "finish": "tool-calls", "cost": 0, "tokens": TOKENS,
      "time": {"created": 1798633425094, "completed": 1798633426129}}),
    (2, "assistant", STEP_2, 1798633426132,
     {"agent": "build", "model": MODEL_2,
      "content": [{"type": "text", "text": "Stand-in answer 2."}], "finish": "stop",
      "cost": 0, "tokens": TOKENS,
      "time": {"created": 1798633426132, "completed": 1798633426194}}),
]


@pytest.fixture
def copied(tmp_path):
    """A database where OpenCode 1.19.6 wrote a session and OpenCode 2.7.0 copied it."""
    first = OpenCodeDb(tmp_path / "opencode")
    old = first.session(title="echo", version="1.19.6", at=1798633423.0)
    for mid, data, parts in ROWS_1:
        ms = data["time"]["created"]
        first.put("message", {"id": mid, "session_id": old.id, "time_created": ms,
                              "time_updated": ms, "data": json.dumps(data)})
        for pid, pdata in parts:
            first.put("part", {"id": pid, "message_id": mid, "session_id": old.id,
                               "time_created": ms, "time_updated": ms,
                               "data": json.dumps(pdata)})
    first.write()
    second = OpenCode2Db(tmp_path / "opencode", start=1798633500.0)
    row = dict(first.rows["session"][old.id])
    second.put("session_v2", {**{c: None for c in ("fork_session_id", "fork_boundary",
                                                   "time_busy", "time_idle",
                                                   "idle_outcome")},
                              **row, "path": "", "tokens_input": 200, "tokens_output": 10})
    for seq, mtype, mid, ms, data in ROWS_2:
        second.put("session_message", {"id": mid, "session_id": old.id, "type": mtype,
                                       "seq": seq, "time_created": ms, "time_updated": ms,
                                       "data": json.dumps(data)})
    second.write()
    return first, second, old.id


def shown(records):
    """What a read shows of a turn: each message's text, each call and each result."""
    out = []
    for r in records:
        if r.kind == "message":
            out.append(("message", r.role, r.text))
        elif r.kind == "tool_call":
            out.append(("tool_call", r.call_id, r.name, json.dumps(r.input)))
        elif r.kind == "tool_result":
            out.append(("tool_result", r.call_id, r.output, r.is_error))
    return out


def test_a_session_2x_copied_from_1x_reads_its_answers_and_tool_calls(copied):
    first, _second, sid = copied
    with Snapshot(first.path) as snap:
        assert snap.store_of(sid) == STORE_2
        got = list(snap.records(sid))
    assert shown(got) == [
        ("message", "user", "USE-SHELL: run the echo"),
        ("message", "assistant", ""),
        ("tool_call", "call_1", "invalid",
         json.dumps({"tool": "shell",
                     "error": "Model tried to call unavailable tool 'shell'."})),
        ("tool_result", "call_1", "The arguments provided to the tool are invalid.", False),
        ("message", "assistant", "Stand-in answer 2.")]
    call = next(r for r in got if r.kind == "tool_call")
    assert call.at == {"table": "session_message.content", "id": f"{STEP_1}:0"}
    assert call.time == 1798633426.109
    # The same as the 1.x rows read, call and result included.
    conn = sqlite3.connect(first.path)
    try:
        conn.execute("DROP TABLE session_part")
        conn.execute("DROP TABLE session_inbox")
        conn.execute("DROP TABLE session_message")
        conn.execute("DROP TABLE session_v2")
    finally:
        conn.close()
    with Snapshot(first.path) as snap:
        assert shown(snap.records(sid)) == shown(got)


def test_a_2x_message_reads_its_parts_when_it_has_any_else_its_content(db):
    s = db.session()
    s.user("think, then call")
    inline = s.message("assistant", {
        "agent": "build", "model": MODEL_2, "finish": "tool-calls",
        "content": [{"type": "reasoning", "text": "which one?",
                     "time": {"created": 1793354500000, "completed": 1793354500001}},
                    {"type": "text", "text": "calling"},
                    {"type": "tool", "id": "call_x", "name": "shell",
                     "state": {"status": "error", "input": {"command": "false"},
                               "error": {"type": "tool.execution", "message": "exit 1"}},
                     "time": {"created": 1793354500002, "completed": 1793354500003}},
                    "not an item"]})
    both = s.assistant()
    both.text("from the part")
    both.update({"content": [{"type": "text", "text": "from the content"}]})
    got = read(db.write(), s.id)
    of_inline = [r for r in got if r.at["id"].startswith(inline.id)]
    assert [(r.kind, r.at["id"]) for r in of_inline] == [
        ("message", inline.id), ("message", f"{inline.id}:0"),
        ("tool_call", f"{inline.id}:2"), ("tool_result", f"{inline.id}:2"),
        ("malformed", f"{inline.id}:3"), ("request", inline.id)]
    assert of_inline[0].text == "calling"
    assert of_inline[1].reasoning is True and of_inline[1].text == "which one?"
    assert of_inline[3].output == "exit 1" and of_inline[3].is_error is True
    assert [r.text for r in got if r.kind == "message" and r.at["id"] == both.id] == [
        "from the part"]


def test_a_whole_read_gives_a_copied_message_once_from_the_1x_store(copied):
    first, second, sid = copied
    whole = since(first.path)
    requests = [r for r in whole.records if r.kind == "request"]
    assert [r.request_id for r in requests] == ["prt_2c6e80cad001DWSk2rxJDiVS1Z",
                                                "prt_2c6e80cfc001IddhmPVIuIZMEA"]
    assert {r.at["table"] for r in whole.records} <= {"message", "part"}
    # A read of the one session reads the 2.x copy, which wins there.
    one = since(first.path, session_id=sid)
    assert [r.request_id for r in one.records if r.kind == "request"] == [STEP_1, STEP_2]
    # A new turn in 2.x comes in the whole read; the copies stay out.
    handle = second.sessions2.setdefault(sid, type(second.session())(second, sid))
    handle.seq = 2
    handle.user("and now in two")
    reply = handle.assistant()
    reply.text("two's own answer")
    reply.complete(input_tokens=7, output=3)
    second.write()
    later = since(first.path, whole.cursor)
    assert [r.request_id for r in later.records if r.kind == "request"] == [reply.id]
    assert later.gone == 0
    # Once the 1.x rows are gone, the copies count: gone sends the caller back to a
    # whole read, which reads them from the 2.x store.
    conn = sqlite3.connect(first.path)
    try:
        conn.execute("DELETE FROM part")
        conn.execute("DELETE FROM message")
        conn.commit()
    finally:
        conn.close()
    gone = since(first.path, later.cursor)
    assert gone.gone >= 1
    again = since(first.path)
    assert [r.request_id for r in again.records if r.kind == "request"] == [
        STEP_1, STEP_2, reply.id]


def test_a_dropped_1x_store_reads_as_gone(copied):
    first, _second, _sid = copied
    whole = since(first.path)
    conn = sqlite3.connect(first.path)
    try:
        for table in ("part", "message", "session"):
            conn.execute(f"DROP TABLE {table}")
    finally:
        conn.close()
    assert since(first.path, whole.cursor).gone >= 3


def test_a_completed_compaction_ends_at_its_rows_own_time(db):
    s = db.session()
    s.user("go")
    done = s.compaction(status="completed", used={"input": 100, "output": 5,
                                                  "reasoning": 2,
                                                  "cache": {"read": 20, "write": 0}})
    row = dict(done.row)
    row["time_updated"] = row["time_created"] + 49
    db.put("session_message", row)
    running = s.compaction(status="running")
    got = read(db.write(), s.id)
    [request] = [r for r in got if r.kind == "request"]
    assert request.at["id"] == done.id
    assert request.start_time == row["time_created"] / 1000
    assert request.time == row["time_updated"] / 1000
    assert request.input_tokens == 120 and request.output_tokens == 7
    assert not [r for r in got if r.kind == "request" and r.at["id"] == running.id]


# --- the forward cursor after a fork -----------------------------------------------------

def fork(db: OpenCode2Db, source, *, stamps: str = "source"):
    """A fork of `source` as OpenCode 2.7.0 makes one: each source message copied with id
    `msg_<id>_<seq>`, then a notice `msg_fork_notice_<session id>`. `stamps` "source"
    gives the copies the source's times, "now" the time of the fork."""
    made = db.session(title="(fork #1)", fork_of=source.id)
    copies = []
    for row in sorted((r for r in db.rows["session_message"].values()
                       if r["session_id"] == source.id), key=lambda r: r["seq"]):
        at = row["time_created"] / 1000 if stamps == "source" else None
        copy = made.message(row["type"], row["data"], seq=row["seq"], at=at,
                            message_id=f"msg_{made.id[4:]}_{row['seq']}")
        copies.append(copy.id)
        made.seq = max(made.seq, row["seq"])
    made.message("synthetic", {"text": "<fork-notice>a fork</fork-notice>"},
                 message_id=f"msg_fork_notice_{made.id}")
    return made, copies


def ids_read(got):
    """The message rows a forward read read, by id."""
    return {r.at["id"] for r in got.records if r.at["table"] in ("message", "session_message")}


def test_after_a_fork_a_delete_and_a_new_message_read_as_gone(db):
    s, _user, _first, second = one_turn(db)
    fork(db, s)
    db.write()
    start = since(db.path)
    db.delete(second.id)
    s.user("one more")
    got = since(db.write(), start.cursor)
    assert got.gone >= 1


def test_after_a_fork_a_new_message_stamped_behind_the_cursor_is_read(db):
    s, *_ = one_turn(db)
    fork(db, s)
    db.write()
    start = since(db.path)
    late = s.user("from a clock set back", at=1793354400.0)
    got = since(db.write(), start.cursor)
    assert ids_read(got) == {late.id} and got.gone == 0


def test_a_second_forks_copies_are_each_read_once_whatever_their_stamps(db):
    s, *_ = one_turn(db)
    fork(db, s, stamps="now")
    db.write()
    start = since(db.path)
    again, copies = fork(db, s)                      # the source's times, behind the cursor
    got = since(db.write(), start.cursor)
    assert ids_read(got) == {*copies, f"msg_fork_notice_{again.id}"}
    assert got.gone == 0
    s.user("later")
    after = since(db.write(), got.cursor)
    assert ids_read(after) <= {r["id"] for r in db.rows["session_message"].values()
                               if r["session_id"] == s.id} and after.gone == 0


def test_after_a_fork_a_message_written_further_never_reads_as_gone(db):
    s, *_ = one_turn(db)
    fork(db, s)
    db.write()
    cursor = since(db.path).cursor
    s.user("go on")
    reply = s.assistant()
    db.write()
    for step in range(3):
        reply.text(f"piece {step}")
        db.write()
        got = since(db.path, cursor)
        assert got.gone == 0 and reply.id in ids_read(got)
        cursor = got.cursor
    reply.complete(output=4)
    got = since(db.write(), cursor)
    assert got.gone == 0 and ids_read(got) == {reply.id}


def test_a_deleted_fork_reads_as_gone(db):
    s, *_ = one_turn(db)
    made, copies = fork(db, s)
    db.write()
    start = since(db.path)
    for mid in [*copies, f"msg_fork_notice_{made.id}"]:
        db.delete(mid)
    s.user("one more")
    got = since(db.write(), start.cursor)
    assert got.gone == len(copies) + 1


def test_the_marks_of_a_fork_round_trip_and_a_mark_without_them_reads_forks_once(db):
    s, *_ = one_turn(db)
    made, copies = fork(db, s)
    db.write()
    whole = since(db.path)
    assert whole.cursor.second.forks == (
        (f"msg_{made.id[4:]}", len(copies)), (f"msg_fork_notice_{made.id}", 1))
    assert "_" not in whole.cursor.second.m[4:]
    assert Cursor.from_dict(json.loads(json.dumps(whole.cursor.to_dict()))) == whole.cursor
    older = whole.cursor.to_dict()
    del older["second"]["forks"]
    s.user("one more")
    db.write()
    got = since(db.path, Cursor.from_dict(older))
    assert ids_read(got) >= {*copies, f"msg_fork_notice_{made.id}"} and got.gone == 0
    stuck = {**older, "second": {**older["second"], "m": f"msg_fork_notice_{made.id}"}}
    got = since(db.path, Cursor.from_dict(stuck))
    assert not got.cursor.second.m.startswith("msg_fork")
    late = s.user("from a clock set back", at=1793354400.0)
    assert late.id in ids_read(since(db.write(), got.cursor))
    bad = whole.cursor.to_dict()
    bad["second"]["forks"] = [["x", "one"]]
    assert Cursor.from_dict(bad) is None


def test_the_1x_cursor_has_no_fork_marks_and_reads_as_before(tmp_path):
    first = OpenCodeDb(tmp_path / "opencode")
    s = first.session()
    s.user("go")
    first.write()
    whole = since(first.path)
    assert whole.cursor.second is None
    assert set(whole.cursor.to_dict()) == {"ino", "size", "mtime_ns", "wal", "t",
                                           "t_messages", "t_parts", "m", "count",
                                           "session"}
    late = s.user("from a clock set back", at=1793354000.0)
    got = since(first.write(), whole.cursor)
    assert ids_read(got) == {late.id}
