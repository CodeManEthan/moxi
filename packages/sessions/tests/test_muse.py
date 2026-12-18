"""Muse Code's record mapping: one test per row of the mapping."""

from __future__ import annotations

import json

from moxi_sessions import muse
from moxi_sessions.read import records
from moxi_sessions.shape import MUSE, UNKNOWN, Malformed, Marker, Message, Other, Request
from moxi_sessions.source import Source
from moxi_sessions.testing import MuseSession


def made(tmp_path, *, head: bool = True):
    session = MuseSession(tmp_path)
    if head:
        session.head()
    return session


def read_all(session):
    source = Source(MUSE, str(session.write()), session.session_id)
    with records(source) as read:
        return list(read)


def test_prompt_waits_for_the_runs_started_line(tmp_path):
    session = made(tmp_path)
    session.user("first")
    session.started("run-1")
    session.assistant("answer", run_id="run-1")
    out = read_all(session)
    prompt = next(r for r in out if isinstance(r, Message) and r.role == "user")
    assert prompt.turn_id == "run-1" and prompt.text == "first"
    assert prompt.injected is UNKNOWN


def test_a_mid_run_prompt_takes_the_next_runs_id(tmp_path):
    session = made(tmp_path)
    session.user("first")
    session.started("run-1")
    session.assistant("one", run_id="run-1")
    session.user("second")
    session.started("run-2")
    session.assistant("two", run_id="run-2")
    out = read_all(session)
    prompts = [r for r in out if isinstance(r, Message) and r.role == "user"]
    assert [r.turn_id for r in prompts] == ["run-1", "run-2"]


def test_a_prompt_at_the_live_end_keeps_an_unknown_turn(tmp_path):
    session = made(tmp_path)
    session.user("waiting")
    out = read_all(session)
    assert out[-1].role == "user" and out[-1].turn_id is UNKNOWN


def test_messages_reasoning_tools_and_turn_markers(tmp_path):
    session = made(tmp_path)
    session.user("go")
    session.started("run-1")
    session.reasoning("thinking", run_id="run-1")
    call = session.tool_call("read_file", {"path": "notes.md"}, run_id="run-1")
    session.tool_result(call, "the notes", run_id="run-1")
    session.assistant("done", run_id="run-1")
    session.terminal(run_id="run-1", duration_ms=4200)
    out = read_all(session)
    kinds = [r.kind for r in out]
    assert kinds.count("tool_call") == 1 and kinds.count("tool_result") == 1
    tool = next(r for r in out if r.kind == "tool_call")
    assert tool.call_id == call and tool.name == "read_file"
    result = next(r for r in out if r.kind == "tool_result")
    assert result.call_id == call and result.output == "the notes"
    reasoning = next(r for r in out if r.kind == "message" and r.reasoning)
    assert reasoning.text == "thinking"
    markers = [r for r in out if isinstance(r, Marker)]
    assert markers[0].marker == "turn_start"
    assert markers[-1].marker == "turn_end" and markers[-1].duration_ms == 4200


def test_model_completed_maps_tokens_and_ignores_cached_tokens(tmp_path):
    session = made(tmp_path)
    session.user("go")
    session.started("run-1")
    session.model_completed(run_id="run-1")
    out = read_all(session)
    request = next(r for r in out if isinstance(r, Request))
    assert (request.input_tokens, request.cache_read_input_tokens,
            request.cache_creation_input_tokens) == (120, 40, 10)
    assert request.output_tokens == 30 and request.reasoning_output_tokens == 20
    assert request.provider == "meta" and request.model == "muse-model-x"


def test_malformed_run_events_carry_the_lines_bytes(tmp_path):
    session = made(tmp_path)
    bad_lines = []
    for event in ({"kind": "assistant_tool_calls_committed", "tool_calls": "nope"},
                  {"kind": "tool_result_batch_committed", "results": {}},
                  {"kind": "model_completed", "model": "muse-model-x"}):
        line = json.dumps({"id": "record-bad", "recorded_at": 1793354400000000,
                           "payload_type": "runtime.session",
                           "payload": {"run_id": "run-1", "event": event}})
        bad_lines.append(line)
        session.add_raw(line)
    out = read_all(session)
    bad = [r for r in out if isinstance(r, Malformed)]
    assert len(bad) == 3
    assert [r.raw for r in bad] == [(line + "\n").encode() for line in bad_lines]


def test_title_and_settings_markers(tmp_path):
    session = made(tmp_path)
    session.name_changed("my session")
    session.model_configured(model="m2", provider="meta")
    out = read_all(session)
    title = next(r for r in out if isinstance(r, Marker) and r.marker == "title")
    assert title.title == "my session" and title.source == "automatic"
    settings = next(r for r in out if isinstance(r, Marker) and r.marker == "settings")
    assert settings.model == "m2" and settings.provider == "meta"


def test_known_other_unknown_and_malformed_lines(tmp_path):
    session = made(tmp_path, head=False)
    session.other()
    session.add_raw(json.dumps({"payload_type": "brand.new", "payload": {}}))
    session.add_raw("not json")
    session.add_raw("[1]")
    out = read_all(session)
    others = [r for r in out if isinstance(r, Other)]
    assert [r.recognised for r in others] == [True, False]
    bad = [r for r in out if isinstance(r, Malformed)]
    assert len(bad) == 2
    assert muse.CHECKED_VERSIONS == ("1.4.25",)
