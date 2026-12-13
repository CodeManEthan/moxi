"""Cowork `audit.jsonl` stream-json reader: record mapping, isReplay, line ids, times,
subagents by parent_tool_use_id, forward/backward/cursor/window reads."""

from __future__ import annotations

from moxi_sessions import catalog, cowork, find, read
from moxi_sessions.shape import CLAUDE, UNKNOWN
from moxi_sessions.source import Source
from moxi_sessions.testing import CoworkAudit
from moxi_sessions.writer import MODEL, PERSON, writer

SID = "0190b000-0000-7000-8000-00000000a101"


def test_audit_line_types_times_uuids_is_replay_and_desktop_prompt_id(tmp_path):
    cw_root = tmp_path / "local-agent-mode-sessions"
    a = CoworkAudit(cw_root, session_id=SID, start=1_700_000_000.0, step=10.0)
    a.init(cwd="/sessions/vm/mnt/outputs", version="2.1.119", model="claude-opus-4-7")
    a.ignored("system", subtype="status")
    a.ignored("system", subtype="api_retry")
    a.ignored("system", subtype="permission_request")
    a.ignored("system", subtype="permission_response")
    a.ignored("rate_limit_event")
    a.ignored("result", subtype="success")
    a.ignored("tool_use_summary")

    # Person prompt carries Desktop's own session id, no timestamp (falls back to _audit_timestamp)
    a.user("summarise the notes", uuid="u-prompt-1", at=1_700_000_100.0)
    # Replay of the prompt is skipped
    a.user("summarise the notes", uuid="u-replay-1", at=1_700_000_101.0, is_replay=True)
    # Assistant with thinking, text, and tool_use
    (call_id,) = a.assistant(
        "reading it now",
        thinking="let me inspect the file",
        tool_uses=[("Read", {"file_path": "/sessions/vm/mnt/outputs/notes.md"})],
        uuid="u-asst-1",
        at=1_700_000_110.0,
    )
    # Tool result carries explicit timestamp distinct from _audit_timestamp
    a.tool_result(call_id, "notes body", uuid="u-res-1", at=1_700_000_120.0)
    # User text with explicit timestamp preferred over _audit_timestamp
    a.user("thanks", uuid="u-prompt-2", at=1_700_000_150.0, timestamp=1_700_000_145.0)
    a.assistant("you are welcome", uuid="u-asst-2", at=1_700_000_160.0)
    path = a.write()

    src = Source(CLAUDE, str(path), SID)
    assert cowork.is_audit_source(src)

    res = read.records(src)
    assert res.header.session_id == SID
    assert res.header.cwd == "/sessions/vm/mnt/outputs"
    assert res.header.version == "2.1.119"
    assert res.header.extra.get("model") == "claude-opus-4-7"

    recs = list(res)
    by_kind = [r for r in recs if r.kind in ("message", "tool_call", "tool_result")]

    # Expected sequence: user prompt 1, thinking, assistant text, tool_call, tool_result,
    # user prompt 2, assistant text 2 (replay and ignored lines omitted).
    assert [(r.kind, getattr(r, "role", None), getattr(r, "reasoning", None)) for r in by_kind] == [
        ("message", "user", False),
        ("message", "assistant", True),
        ("message", "assistant", False),
        ("tool_call", None, None),
        ("tool_result", None, None),
        ("message", "user", False),
        ("message", "assistant", False),
    ]
    assert [r.extra.get("uuid") for r in by_kind] == [
        "u-prompt-1", "u-asst-1", "u-asst-1", "u-asst-1", "u-res-1", "u-prompt-2", "u-asst-2",
    ]
    assert all(r.session_id == SID for r in by_kind)
    assert writer(by_kind[0]) == PERSON
    assert writer(by_kind[2]) == MODEL
    # Time uses timestamp when present, else _audit_timestamp
    assert by_kind[0].time == 1_700_000_100.0
    assert by_kind[5].time == 1_700_000_145.0

    # Backward read matches forward read in reverse
    back_recs = [r for r in reversed(list(read.records_back(src)))
                 if r.kind in ("message", "tool_call", "tool_result")]
    assert [(r.kind, r.extra.get("uuid")) for r in back_recs] == [
        (r.kind, r.extra.get("uuid")) for r in by_kind
    ]

    # Window read returns turns
    win = read.window(src, turns=2)
    win_msgs = [r for r in win.records if r.kind == "message" and not r.reasoning]
    assert [m.text for m in win_msgs] == [
        "summarise the notes", "reading it now", "thanks", "you are welcome",
    ]


def test_audit_subagents_are_split_by_parent_tool_use_id(tmp_path):
    cw_root = tmp_path / "local-agent-mode-sessions"
    a = CoworkAudit(cw_root, session_id=SID)
    a.init()
    a.user("delegate two tasks", uuid="u-main-1")
    call_a, call_b = a.assistant(
        "spawning agents",
        tool_uses=[("Agent", {"prompt": "task A"}), ("Agent", {"prompt": "task B"})],
        uuid="u-main-2",
    )
    # Interleaved lines from subagent A and subagent B
    a.user("do task A", uuid="u-a-1", parent_tool_use_id=call_a)
    a.user("do task B", uuid="u-b-1", parent_tool_use_id=call_b)
    a.assistant("done A", uuid="u-a-2", parent_tool_use_id=call_a)
    a.assistant("done B", uuid="u-b-2", parent_tool_use_id=call_b)
    a.tool_result(call_a, "result A", uuid="u-main-3")
    a.tool_result(call_b, "result B", uuid="u-main-4")
    a.assistant("all done", uuid="u-main-5")
    path = a.write()

    main_src = Source(CLAUDE, str(path), SID)
    listing = find.subagents(main_src)
    assert listing.state == find.LISTED
    assert [s.agent_id for s in listing.entries] == [call_a, call_b]
    assert [s.tool_use_id for s in listing.entries] == [call_a, call_b]

    # Main read has no subagent lines
    main_uuids = {r.extra.get("uuid") for r in read.records(main_src)
                  if isinstance(r.extra, dict) and r.extra.get("uuid")}
    assert main_uuids == {"u-main-1", "u-main-2", "u-main-3", "u-main-4", "u-main-5"}

    # Each subagent read has only its own lines, with its own agent_id and cursor
    for entry, expected_uuids in zip(listing.entries,
                                     ({"u-a-1", "u-a-2"}, {"u-b-1", "u-b-2"})):
        batch = read.records_since(entry.source)
        assert batch.complete
        got_uuids = {r.extra.get("uuid") for r in batch.records
                     if isinstance(r.extra, dict) and r.extra.get("uuid")}
        assert got_uuids == expected_uuids
        assert all(r.agent_id == entry.agent_id for r in batch.records)
        assert all(r.session_id == SID for r in batch.records)
        # Incremental read from cursor returns nothing new
        again = read.records_since(entry.source, batch.cursor)
        assert again.records == ()


def test_an_audit_log_cursor_is_kept_when_a_read_asks_for_skill_loads(tmp_path):
    a = CoworkAudit(tmp_path / "local-agent-mode-sessions", session_id=SID)
    a.init()
    a.user("first", uuid="u1")
    a.assistant("one", uuid="u2")
    a.user("second", uuid="u3")
    path = a.write()
    lines = path.read_bytes().splitlines(keepends=True)
    path.write_bytes(b"".join(lines[:-1]))
    src = Source(CLAUDE, str(path), SID)

    first = read.records_since(src)
    assert {r.extra.get("uuid") for r in first.records if r.kind == "message"} == {"u1", "u2"}

    kinds = {"message", "skill_load"}
    same = read.records_since(src, first.cursor, kinds=kinds)
    assert not same.reset
    assert same.records == ()

    with open(path, "ab") as fh:
        fh.write(lines[-1])
    more = read.records_since(src, same.cursor, kinds=kinds)
    assert not more.reset
    assert [r.extra.get("uuid") for r in more.records] == ["u3"]
    assert not [r for r in more.records if r.kind == "skill_load"]


def test_an_audit_subagent_ends_at_its_calls_result(tmp_path):
    a = CoworkAudit(tmp_path / "local-agent-mode-sessions", session_id=SID)
    a.init()
    a.user("delegate", uuid="u1")
    done_call, open_call = a.assistant(
        "spawning", tool_uses=[("Agent", {"prompt": "x"}), ("Agent", {"prompt": "y"})],
        uuid="u2")
    a.user("do x", uuid="ua1", parent_tool_use_id=done_call)
    a.user("do y", uuid="ub1", parent_tool_use_id=open_call)
    a.assistant("done x", uuid="ua2", parent_tool_use_id=done_call)
    a.tool_result(done_call, "result x", uuid="u3", at=1_700_000_500.0,
                  tool_use_result={"agentId": "a1", "status": "completed",
                                   "content": [], "prompt": "x"})
    path = a.write()
    subs = find.subagents(Source(CLAUDE, str(path), SID))

    times = catalog.Catalog().subagent_times(subs)

    assert times[done_call]["ended"] is not None
    assert times[done_call]["ended"]["status"] == "completed"
    assert times[done_call]["ended"]["at"] == 1_700_000_500.0
    assert times[open_call]["ended"] is None


def test_audit_header_without_init_gives_unknown_fields(tmp_path):
    path = tmp_path / "local_x" / "audit.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text('{"type":"user","uuid":"u1","_audit_timestamp":"2026-11-01T10:00:00Z",'
                    '"message":{"role":"user","content":"hi"}}\n')
    sid, reason = cowork.audit_session_id(path)
    assert sid is None and reason is not None
    with open(path, "rb") as fh:
        hdr = cowork.audit_header(Source(CLAUDE, str(path), None), fh, path.stat().st_size)
    assert hdr.cwd is UNKNOWN and hdr.version is UNKNOWN and hdr.session_id is UNKNOWN
