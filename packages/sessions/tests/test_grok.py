"""Grok Build's update records map into sessions' shared shape."""

from __future__ import annotations

from moxi_sessions import grok
from moxi_sessions.shape import (Malformed, Message, Other, Request, ToolCall, ToolResult,
                                 UNKNOWN)
from moxi_sessions.testing import GrokSession, grok_usage


def mapped(session: GrokSession):
    mapper = grok.Mapper(session_id=session.session_id)
    out = []
    for number, line in enumerate(session.lines, start=1):
        out.extend(mapper.feed((line + "\n").encode(), line=number, offset=number * 10))
    out.extend(mapper.finish())
    return out


def test_prompt_waits_for_the_turn_written_on_the_next_line(tmp_path):
    session = GrokSession(tmp_path)
    session.user("Please inspect it.")
    session.other("background_tasks")
    session.assistant("Done.", turn_id="prompt-7")

    user, held, answer = mapped(session)
    assert isinstance(user, Message) and user.role == "user"
    assert user.turn_id == answer.turn_id == "prompt-7"
    assert isinstance(held, Other) and held.turn_id is UNKNOWN


def test_a_prompt_at_the_live_end_keeps_an_unknown_turn(tmp_path):
    session = GrokSession(tmp_path)
    session.user("Still being written.")
    [prompt] = mapped(session)
    assert prompt.turn_id is UNKNOWN


def test_messages_reasoning_and_tools_map_one_record_per_line(tmp_path):
    session = GrokSession(tmp_path)
    session.assistant("part one", turn_id="p1")
    session.assistant("part two", turn_id="p1")
    session.thought("thinking", turn_id="p1")
    call = session.tool_call("read_file", {"path": "notes.md"}, turn_id="p1")
    session.tool_result(call, "the notes", turn_id="p1")
    session.tool_result("bad", "failed", turn_id="p1", failed=True)

    first, second, thought, called, result, failed = mapped(session)
    assert [first.text, second.text] == ["part one", "part two"]
    assert thought.reasoning is True and thought.text == "thinking"
    assert isinstance(called, ToolCall) and called.name == "read_file"
    assert called.input == {"path": "notes.md"}
    assert isinstance(result, ToolResult) and result.output == "the notes"
    assert failed.is_error is True


def test_turn_usage_includes_a_nonzero_cache_write(tmp_path):
    session = GrokSession(tmp_path)
    session.turn_end("p1", usage=grok_usage(input_tokens=120, cache_read=50,
                                             cache_write=20, output=40, reasoning=15))

    request, ended = mapped(session)
    assert isinstance(request, Request) and request.request_id == "p1:grok-model-x"
    assert ended.marker == "turn_end" and ended.turn_id == "p1"
    assert request.input_tokens == 120 and request.cache_read_input_tokens == 50
    assert request.cache_creation_input_tokens == 20
    assert request.output_tokens == 40 and request.reasoning_output_tokens == 15
    assert request.cost_usd == 0.25 and ended.model_calls == 1


def test_compaction_progress_unknown_and_malformed_lines(tmp_path):
    session = GrokSession(tmp_path)
    session.compaction(started=True, turn_id="p1")
    session.compaction(started=False, turn_id="p1", tokens_before=900)
    session.other("plan", turn_id="p1")
    session.add_update("future_kind", {}, turn_id="p1")
    session.add_raw("not json")
    session.add_raw("[]")

    started, completed, known, unknown, broken, not_object = mapped(session)
    assert started.marker == completed.marker == "compaction"
    assert started.pre_tokens is UNKNOWN and completed.pre_tokens == 900
    assert known.recognised is True and unknown.recognised is False
    assert isinstance(broken, Malformed) and broken.why == "undecodable"
    assert isinstance(not_object, Malformed) and not_object.why == "not_object"
