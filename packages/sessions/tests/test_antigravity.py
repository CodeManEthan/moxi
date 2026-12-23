"""Antigravity's reader gives a prompt, a model's response and a tool output as messages,
tool calls, tool results and requests, keeps every record it doesn't map as an `unmapped`
record with no content, and reads a conversation's subagent tracking files on a whole read.
Every fixture is shaped like what Antigravity writes; none is a real conversation."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

from moxi_sessions import antigravity, view
from moxi_sessions.find import sources
from moxi_sessions.read import records, records_back, records_since, window
from moxi_sessions.shape import (ANTIGRAVITY, UNKNOWN, Malformed, Message, Request,
                                 ToolCall, ToolResult, Unmapped, from_json, to_json)
from moxi_sessions.view import view_row, whole
from moxi_sessions.writer import MODEL, UNKNOWN_WRITER, writer

SECRET = "the quick brown fox writes a secret line"

needs_permissions = pytest.mark.skipif(
    os.name != "posix" or os.geteuid() == 0,
    reason="Windows has no POSIX modes to take a read away with, and permission bits do "
           "not hold for root")


def _feed(entry):
    mapper = antigravity.Mapper(session_id="brain-1")
    return mapper.feed(json.dumps(entry).encode(), line=3, offset=40)


def _conversation(tmp_path, entries, *, name="brain-1"):
    conversation_dir = tmp_path / "brain" / name
    path = conversation_dir / ".system_generated" / "logs" / "transcript.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text("".join(json.dumps(entry) + "\n" for entry in entries))
    return conversation_dir, path


def _source(tmp_path):
    [listed] = list(sources(ANTIGRAVITY, root=tmp_path))
    return listed.source


ENTRIES = [
    {"type": "USER_INPUT", "created_at": "2026-12-01T01:02:03Z", "step_index": 0,
     "content": SECRET},
    {"type": "PLANNER_RESPONSE", "created_at": "2026-12-01T01:02:04Z", "step_index": 1,
     "model": "model-a", "input_tokens": 3, "output_tokens": 2, "status": "DONE",
     "source": "MODEL", "content": SECRET},
    {"type": "SYSTEM_MESSAGE", "created_at": "2026-12-01T01:02:05Z", "step_index": 2,
     "status": "RUNNING", "tool_call_id": "call-1",
     "args": {"command": SECRET, "id": "inner-1", "status": "inner"},
     "env": {"HOME": "/home/you", "PATH": "/usr/bin"},
     "output": SECRET},
]


ADDED = ("<ADDITIONAL_METADATA>\nThe current local time is noon.\n</ADDITIONAL_METADATA>\n"
         "<USER_SETTINGS_CHANGE>\nThe model was changed.\n</USER_SETTINGS_CHANGE>")


def _prompt(content):
    [record] = _feed({"type": "USER_INPUT", "created_at": "2026-12-01T01:02:03Z",
                      "step_index": 0, "source": "USER_EXPLICIT", "status": "DONE",
                      "content": content})
    return record


def test_a_prompt_is_a_user_message_holding_what_its_request_block_holds():
    record = _prompt(f"<USER_REQUEST>\nfix the  door\n\n  - quietly\n</USER_REQUEST>\n{ADDED}")
    assert isinstance(record, Message) and record.role == "user"
    assert record.text == "fix the  door\n\n  - quietly"
    assert record.injected is UNKNOWN and writer(record) == UNKNOWN_WRITER
    assert record.reasoning is False and record.raw_kind == "USER_INPUT"
    assert record.turn_id == 0 and record.at == {"line": 3, "offset": 40}
    assert record.time == 1796086923.0


@pytest.mark.parametrize(("content", "text"), [
    ("<USER_REQUEST>\nfix the door, which", "fix the door, which"),
    ("<USER_REQUEST>one</USER_REQUEST>\n<USER_REQUEST>\r\ntwo\r\n</USER_REQUEST>", "one\n\ntwo"),
    (f"<USER_REQUEST>one</USER_REQUEST>\n{ADDED}\n<USER_REQUEST>\ntwo", "one\n\ntwo"),
    (f"{ADDED}\n<USER_REQUEST>\nlate\n</USER_REQUEST>", "late"),
    (f"<USER_REQUEST>\n</USER_REQUEST>\n{ADDED}", ""),
    ("fix the door", "fix the door"),
    ("", ""),
    (None, ""),
], ids=["open", "two", "two, the last open", "not first", "empty", "no block", "no text",
        "null"])
def test_a_prompt_with_an_open_block_several_blocks_or_none(content, text):
    record = _prompt(content)
    assert isinstance(record, Message) and record.text == text


def test_a_prompt_whose_content_isnt_text_isnt_recognised():
    record = _prompt([{"text": SECRET}])
    assert isinstance(record, Unmapped) and "content" in record.keys
    assert SECRET not in json.dumps(to_json(record))


def test_a_record_it_doesnt_map_keeps_type_key_names_and_metadata_values():
    [record] = _feed({"type": "CHECKPOINT", "created_at": "2026-12-01T01:02:05Z",
                      "step_index": 4, "status": "RUNNING", "id": "rec-1",
                      "tool_call_id": "call-1", "conversationLink": "conv-2",
                      "parentId": "conv-1", "finished_at": None, "is_ok": True,
                      "content": SECRET})
    assert isinstance(record, Unmapped) and record.kind == "unmapped"
    assert record.raw_kind == "CHECKPOINT" and record.turn_id == 4
    assert record.time != UNKNOWN and record.linked is None
    assert record.keys == ("type", "created_at", "step_index", "status", "id",
                           "tool_call_id", "conversationLink", "parentId", "finished_at",
                           "is_ok", "content")
    assert record.meta == {"created_at": "2026-12-01T01:02:05Z", "step_index": 4,
                           "status": "RUNNING", "id": "rec-1", "tool_call_id": "call-1",
                           "conversationLink": "conv-2", "parentId": "conv-1",
                           "finished_at": None}


@pytest.mark.parametrize("value", [SECRET, "x" * 65, "", "two\twords", {"a": 1}, [1]])
def test_a_metadata_key_with_a_value_that_isnt_one_word_gives_its_name_alone(value):
    [record] = _feed({"type": "CHECKPOINT", "status": value})
    assert "status" in record.keys
    assert "status" not in record.meta


def test_an_object_gives_its_key_names_one_level_down_and_no_values():
    [record] = _feed(ENTRIES[2])
    assert "args.command" in record.keys and "args.id" in record.keys
    assert "args.status" in record.keys
    assert "env" in record.keys
    assert not any(key.startswith("env.") for key in record.keys)
    assert record.meta == {"created_at": "2026-12-01T01:02:05Z", "step_index": 2,
                           "status": "RUNNING", "tool_call_id": "call-1"}
    assert SECRET not in json.dumps(to_json(record))
    assert "inner-1" not in json.dumps(to_json(record))


def test_an_object_gives_at_most_its_cap_of_key_names():
    inner = {f"field_{n:02}": n for n in range(30)}
    [record] = _feed({"type": "CHECKPOINT", "detail": inner})
    below = [key for key in record.keys if key.startswith("detail.")]
    assert len(below) == antigravity.KEYS_MAX


RESPONSE = {"type": "PLANNER_RESPONSE", "created_at": "2026-12-01T01:02:04Z", "step_index": 4,
            "source": "MODEL", "status": "DONE", "model": "model-a", "input_tokens": 3,
            "cache_read_tokens": 5, "output_tokens": 2, "thinking": "look first",
            "content": "I'll look.",
            "tool_calls": [{"name": "view_file", "args": {"path": "/srv/a.txt"}},
                           {"name": "run_command", "args": {"command": "ls"}}]}


def test_a_response_gives_its_thought_answer_and_calls_and_then_its_request():
    thought, answer, view, run, request = _feed(RESPONSE)
    assert isinstance(thought, Message) and thought.reasoning is True
    assert thought.text == "look first"
    assert isinstance(answer, Message) and answer.reasoning is False
    assert answer.text == "I'll look."
    for said in (thought, answer):
        assert said.role == "assistant" and said.injected is False and writer(said) == MODEL
    assert isinstance(view, ToolCall) and isinstance(run, ToolCall)
    assert (view.call_id, view.name, view.input, view.summary) == (
        "step:5", "view_file", {"path": "/srv/a.txt"}, "view_file(/srv/a.txt)")
    assert (run.call_id, run.name, run.summary) == ("step:6", "run_command",
                                                    "run_command(ls)")
    assert isinstance(request, Request) and request.request_id == "planner:4:3"
    assert (request.model, request.input_tokens, request.cache_read_input_tokens,
            request.output_tokens) == ("model-a", 8, 5, 2)
    assert {(r.turn_id, r.raw_kind, r.at["line"], r.time)
            for r in (thought, answer, view, run, request)} == {
        (4, "PLANNER_RESPONSE", 3, 1796086924.0)}


def test_a_response_with_nothing_said_and_no_call_is_its_request_alone():
    bare = {key: value for key, value in RESPONSE.items()
            if key not in ("thinking", "content", "tool_calls")}
    for more in ({}, {"thinking": "", "content": "", "tool_calls": []},
                 {"thinking": None, "content": None, "tool_calls": None}):
        [record] = _feed({**bare, **more})
        assert isinstance(record, Request)


@pytest.mark.parametrize("bad", [{"input_tokens": "3"}, {"input_tokens": None},
                                 {"cache_read_tokens": -1}, {"model": None}])
def test_a_response_whose_tokens_cant_be_read_still_gives_what_it_said_and_called(bad):
    *given, last = _feed({**RESPONSE, **bad})
    assert given == _feed(RESPONSE)[:-1]
    assert isinstance(last, Malformed) and last.why == "bad_structure"


def test_a_call_that_isnt_an_object_keeps_its_place():
    records = _feed({**RESPONSE, "tool_calls": ["odd", {"name": "run_command"}]})
    odd, run = [r for r in records if isinstance(r, ToolCall)]
    assert odd.call_id == "step:5" and odd.name is UNKNOWN and odd.input == "odd"
    assert run.call_id == "step:6" and run.input is None and run.summary == "run_command()"


@pytest.mark.parametrize("step", [None, "4", -1, True])
def test_a_response_with_no_step_number_gives_calls_with_no_known_id(step):
    calls = [r for r in _feed({**RESPONSE, "step_index": step}) if isinstance(r, ToolCall)]
    assert [call.call_id for call in calls] == [UNKNOWN, UNKNOWN]


def test_a_responses_calls_come_after_the_request_before_and_before_their_own(tmp_path):
    later = {**RESPONSE, "step_index": 7, "tool_calls": [{"name": "run_command", "args": {}}]}
    _conversation(tmp_path, [RESPONSE, later])
    kinds = {"request", "tool_call"}
    with records(_source(tmp_path), kinds=kinds) as read:
        got = [getattr(r, "request_id", None) or r.call_id for r in read]
    assert got == ["step:5", "step:6", "planner:4:1", "step:8", "planner:7:2"]
    with records_back(_source(tmp_path), kinds=kinds) as back:
        assert [getattr(r, "request_id", None) or r.call_id for r in back] == got[::-1]
    batch = records_since(_source(tmp_path), kinds=kinds)
    assert [getattr(r, "request_id", None) or r.call_id for r in batch.records] == got


def _output(step, content, **more):
    return {"type": "GENERIC", "created_at": "2026-12-01T01:02:05Z", "step_index": step,
            "source": "MODEL", "status": "DONE", "content": content, **more}


@pytest.mark.parametrize("status", ["DONE", "RUNNING"])
def test_a_tool_output_is_a_tool_result_named_by_its_own_step(status):
    [record] = _feed(_output(5, "caf\u00e9\n", status=status))
    assert isinstance(record, ToolResult)
    assert (record.call_id, record.output, record.size_bytes) == ("step:5", "caf\u00e9\n", 6)
    assert record.is_error is UNKNOWN and record.raw_kind == "GENERIC"
    assert record.turn_id == 5 and record.time == 1796086925.0


def test_a_tool_output_with_no_content_is_empty_and_one_that_isnt_text_isnt_recognised():
    [empty] = _feed(_output(5, None))
    assert isinstance(empty, ToolResult) and empty.output == "" and empty.size_bytes == 0
    [odd] = _feed(_output(5, {"text": SECRET}))
    assert isinstance(odd, Unmapped) and SECRET not in json.dumps(to_json(odd))


def test_a_tool_output_with_no_step_number_has_no_known_call_id():
    [record] = _feed(_output(None, "out"))
    assert isinstance(record, ToolResult) and record.call_id is UNKNOWN


#: Two responses, the first with two calls whose outputs come at the two steps after it.
PAIRED = [
    {"type": "USER_INPUT", "created_at": "2026-12-01T01:02:03Z", "step_index": 3,
     "content": "<USER_REQUEST>\ngo\n</USER_REQUEST>"},
    RESPONSE, _output(5, "text of a"), _output(6, "a.txt"),
    {"type": "SYSTEM_MESSAGE", "step_index": 7, "content": SECRET},
    {**RESPONSE, "step_index": 8, "tool_calls": [{"name": "run_command", "args": {}}]},
    _output(9, "done"),
]


def test_each_output_has_the_id_of_its_call_in_one_read_and_across_small_batches(tmp_path):
    _conversation(tmp_path, PAIRED)
    source = _source(tmp_path)
    whole_read = records_since(source)
    assert whole_read.complete
    calls = {r.call_id: r.name for r in whole_read.records if isinstance(r, ToolCall)}
    outputs = {r.call_id: r.output for r in whole_read.records if isinstance(r, ToolResult)}
    assert calls == {"step:5": "view_file", "step:6": "run_command", "step:9": "run_command"}
    assert outputs == {"step:5": "text of a", "step:6": "a.txt", "step:9": "done"}
    got, cursor, batches = [], None, 0
    while True:
        batch = records_since(source, cursor, max_bytes=1)
        got.extend(batch.records)
        cursor, batches = batch.cursor, batches + 1
        if batch.complete:
            break
        assert batches < 20
    assert batches == len(PAIRED) and tuple(got) == whole_read.records


@pytest.mark.parametrize("kind", ["SYSTEM_MESSAGE", "CHECKPOINT", "user_input", "NEW_KIND"])
def test_a_record_of_any_other_type_shows_no_content(kind):
    [record] = _feed({**RESPONSE, "type": kind, "content": SECRET, "thinking": SECRET,
                      "tool_calls": [{"name": SECRET, "args": {"command": SECRET}}]})
    assert isinstance(record, Unmapped) and record.raw_kind == kind
    assert {"content", "thinking", "tool_calls"} <= set(record.keys)
    assert SECRET not in json.dumps(to_json(record))


def test_the_unmapped_record_survives_its_json_form():
    [record] = _feed(ENTRIES[2])
    back = from_json(to_json(record))
    assert isinstance(back, Unmapped)
    assert back.keys == record.keys and back.meta == record.meta


def test_a_conversation_with_no_tracking_file_says_so_and_the_read_goes_on(tmp_path):
    _conversation(tmp_path, ENTRIES)
    with records(_source(tmp_path)) as read:
        got = list(read)
    assert [r.kind for r in got] == ["message", "message", "request", "unmapped",
                                     "unmapped"]
    assert got[-1].raw_kind == antigravity.TRACKING_NONE and got[-1].linked is None


def _subagents_dir(conversation_dir):
    subagents_dir = conversation_dir / ".system_generated" / "subagents"
    subagents_dir.mkdir(parents=True, exist_ok=True)
    return subagents_dir


def test_tracking_links_name_each_child_by_its_file_and_read_no_content(tmp_path):
    conversation_dir, _path = _conversation(tmp_path, ENTRIES)
    subagents_dir = _subagents_dir(conversation_dir)
    (subagents_dir / "child-1.json").write_text(SECRET)
    (subagents_dir / "Child-2.JSON").write_text(SECRET)
    found = antigravity.tracking_links(conversation_dir)
    assert [entry.child_id for entry in found.links] == ["Child-2", "child-1"]
    assert found.files == [".system_generated/subagents/Child-2.JSON",
                           ".system_generated/subagents/child-1.json"]
    assert found.holds == []
    with records(_source(tmp_path)) as read:
        linked = [r for r in read if r.kind == "unmapped" and r.linked]
    assert [(r.linked, dict(r.meta)) for r in linked] == [
        (".system_generated/subagents/Child-2.JSON", {"childConversationId": "Child-2"}),
        (".system_generated/subagents/child-1.json", {"childConversationId": "child-1"})]
    assert all(r.keys == () for r in linked)
    assert SECRET not in json.dumps([to_json(r) for r in linked])


def test_tracking_entries_that_arent_links_are_records_with_no_id(tmp_path):
    conversation_dir, _path = _conversation(tmp_path, ENTRIES)
    subagents_dir = _subagents_dir(conversation_dir)
    (subagents_dir / "...json").write_text("")
    (subagents_dir / "x.json").mkdir()
    (subagents_dir / "child-1.json.tmp").write_text("")
    (subagents_dir / "notes.json-old").write_text("")
    (subagents_dir / "x.json5").write_text("")
    (subagents_dir / "x.jsonl").write_text("")
    (subagents_dir / "x.json~").write_text("")
    (subagents_dir / ".DS_Store").write_text("")
    (subagents_dir / "notes.txt").write_text("")
    found = antigravity.tracking_links(conversation_dir)
    assert [entry.name for entry in found.holds] == ["...json", "child-1.json.tmp", "x.json"]
    assert found.links == []
    with records(_source(tmp_path)) as read:
        linked = [r for r in read if r.kind == "unmapped" and r.linked]
    assert [r.linked for r in linked] == [entry.linked for entry in found.holds]
    assert all(dict(r.meta) == {} for r in linked)


def test_tracking_a_symlink_named_json_is_not_a_link(tmp_path):
    conversation_dir, _path = _conversation(tmp_path, ENTRIES)
    subagents_dir = _subagents_dir(conversation_dir)
    outside = tmp_path / "outside.json"
    outside.write_text("")
    try:
        os.symlink(outside, subagents_dir / "child-9.json")
    except (OSError, NotImplementedError):
        pytest.skip("this system makes no symlink here")
    found = antigravity.tracking_links(conversation_dir)
    assert found.links == []
    assert [entry.name for entry in found.holds] == ["child-9.json"]


def test_tracking_files_elsewhere_or_with_old_names_are_ignored(tmp_path):
    conversation_dir, _path = _conversation(tmp_path, ENTRIES)
    (conversation_dir / "subagents.jsonl").write_text(json.dumps({"type": "X"}) + "\n")
    deep = _subagents_dir(conversation_dir) / "deeper"
    deep.mkdir()
    (deep / "child-1.json").write_text("")
    found = antigravity.tracking_links(conversation_dir)
    assert found.entries == []


@needs_permissions
@pytest.mark.parametrize("mode", [0o444, 0])
def test_tracking_links_say_unreadable_when_an_entry_cannot_be_looked_at(tmp_path, mode):
    conversation_dir, _path = _conversation(tmp_path, ENTRIES)
    subagents_dir = _subagents_dir(conversation_dir)
    (subagents_dir / "child-1.json").write_text("")
    subagents_dir.chmod(mode)
    try:
        found = antigravity.tracking_links(conversation_dir)
    finally:
        subagents_dir.chmod(0o755)
    assert found.entries == [] and found.links == [] and found.holds == []
    assert found.unreadable is not None


def test_a_tracking_file_gone_since_the_listing_is_no_link_and_no_fault(
        tmp_path, monkeypatch):
    conversation_dir, _path = _conversation(tmp_path, ENTRIES)
    _subagents_dir(conversation_dir)
    monkeypatch.setattr(Path, "iterdir",
                        lambda self: iter([self / "gone.json", self / "gone.json.tmp"]))
    found = antigravity.tracking_links(conversation_dir)
    assert [(e.name, e.child_id) for e in found.entries] == [("gone.json", None)]
    assert found.unreadable is None


def test_tracking_links_have_no_cap_but_the_reads_display_does(tmp_path):
    conversation_dir, _path = _conversation(tmp_path, ENTRIES)
    subagents_dir = _subagents_dir(conversation_dir)
    for n in range(70):
        (subagents_dir / f"child-{n:02}.json").write_text("")
    found = antigravity.tracking_links(conversation_dir)
    assert len(found.links) == 70
    with records(_source(tmp_path)) as read:
        got = [r for r in read if r.kind == "unmapped"]
    linked = [r for r in got if r.linked]
    assert len(linked) == antigravity.TRACKING_FILES_MAX
    assert got[-1].raw_kind == antigravity.TRACKING_SKIPPED
    assert got[-1].meta == {"files": 6}


def test_an_empty_subagents_dir_says_none(tmp_path):
    conversation_dir, _path = _conversation(tmp_path, ENTRIES)
    _subagents_dir(conversation_dir)
    with records(_source(tmp_path)) as read:
        got = list(read)
    assert got[-1].raw_kind == antigravity.TRACKING_NONE


def test_only_a_whole_forward_read_reads_the_tracking_files(tmp_path):
    conversation_dir, _path = _conversation(tmp_path, ENTRIES)
    _subagents_dir(conversation_dir).joinpath("child-1.json").write_text("")
    source = _source(tmp_path)
    with records(source, kinds={"request"}) as read:
        assert [r.kind for r in read] == ["request"]
    with records_back(source) as back:
        assert not any(getattr(r, "linked", None) or r.raw_kind.startswith("subagent_")
                       for r in back)
    shown = window(source, turns=5)
    assert not any(getattr(r, "linked", None) for r in shown.records)


def test_the_json_read_carries_a_conversations_text(tmp_path):
    _conversation(tmp_path, PAIRED)
    rows = list(whole(_source(tmp_path)).rows)
    assert [(row["role"], row["reasoning"], row["text"]) for row in rows
            if row["kind"] == "message"] == [
        ("user", False, "go"), ("assistant", True, "look first"),
        ("assistant", False, "I'll look."), ("assistant", True, "look first"),
        ("assistant", False, "I'll look.")]
    assert [row["call_id"] for row in rows if row["kind"] in ("tool_call", "tool_result")] \
        == ["step:5", "step:6", "step:5", "step:6", "step:9", "step:9"]
    assert SECRET not in json.dumps(rows)


def test_the_json_read_carries_an_unmapped_records_row_and_no_text(tmp_path):
    conversation_dir, _path = _conversation(tmp_path, [
        {"type": "CHECKPOINT", "step_index": 0, "content": SECRET}, ENTRIES[2]])
    _subagents_dir(conversation_dir).joinpath("child-1.json").write_text(SECRET)
    shown = whole(_source(tmp_path))
    rows = list(shown.rows)
    unmapped = [row for row in rows if row["kind"] == "unmapped"]
    assert unmapped[0]["raw_kind"] == "CHECKPOINT" and "content" in unmapped[0]["keys"]
    assert unmapped[-1]["linked"] == ".system_generated/subagents/child-1.json"
    assert unmapped[-1]["meta"] == {"childConversationId": "child-1"}
    assert SECRET not in json.dumps(rows)
    assert view_row(Unmapped(harness=ANTIGRAVITY))["linked"] is None


def _shown_outputs(entries):
    """Each tool output of `entries` as a read with `--results` shows it: what it shows,
    and why it is withheld."""
    mapper = antigravity.Mapper(session_id="brain-1")
    shown = view.Outputs(view.redactor().secret_path)
    rows = [view_row(record, outputs=shown)
            for line, entry in enumerate(entries, start=1)
            for record in mapper.feed(entry if isinstance(entry, bytes)
                                      else json.dumps(entry).encode(), line=line, offset=0)]
    return [(row["output"], row["withheld_why"]) for row in rows
            if row["kind"] == "tool_result"]


def _asks(step, *commands):
    return {"type": "PLANNER_RESPONSE", "step_index": step, "model": "model-a",
            "input_tokens": 3, "output_tokens": 2, "source": "MODEL", "status": "DONE",
            "tool_calls": [{"name": "run", "args": {"command": command}}
                           for command in commands]}


def _gives(step, output):
    return {"type": "GENERIC", "step_index": step, "source": "MODEL", "status": "DONE",
            "content": output}


def test_no_output_of_a_response_that_names_a_secret_path_is_shown():
    # `ls` left no output, so the secret file's content sits at the step `ls` names.
    assert _shown_outputs([_asks(1, "ls", "cat /srv/app/.env"), _gives(2, SECRET)]) == [
        (None, view.WITHHELD_RESPONSE)]
    assert _shown_outputs([_asks(1, "cat /srv/app/.env", "ls"), _gives(2, SECRET),
                           _gives(3, "a.txt")]) == [
        (None, view.WITHHELD_SECRET), (None, view.WITHHELD_RESPONSE)]


def test_the_outputs_of_other_responses_are_still_shown():
    assert _shown_outputs([_asks(1, "ls", "pwd"), _gives(2, "a.txt"), _gives(3, "/srv"),
                           _asks(4, "cat /srv/app/.env"), _gives(5, SECRET),
                           _asks(6, "date"), _gives(7, "noon")]) == [
        ("a.txt", None), ("/srv", None), (None, view.WITHHELD_SECRET), ("noon", None)]


ENV = "cat /srv/app/.env"
NOTE = {"type": "SYSTEM_MESSAGE", "step_index": 3, "content": "noted"}


@pytest.mark.parametrize("entries", [
    pytest.param([_asks(1, "ls", "pwd", "date"), _asks(2, ENV), NOTE, _gives(4, SECRET)],
                 id="a note stands before the secret call's output"),
    pytest.param([_asks(1, "ls", "pwd"), _asks(None, ENV), _gives(3, SECRET)],
                 id="the secret call's response has no step number"),
    pytest.param([_asks(1, "ls"), _asks(2, ENV), _gives(2, SECRET)],
                 id="the output repeats its response's step"),
    pytest.param([_asks(1, "ls", "pwd"), b'{"type": "PLANNER_RESP', _gives(3, SECRET)],
                 id="the line of the response can't be read"),
    pytest.param([_asks(1, "ls", "pwd"), _asks(2), _gives(3, SECRET)],
                 id="the nearest response made no call"),
])
def test_an_output_the_nearest_response_has_no_call_for_is_withheld(entries):
    assert _shown_outputs(entries) == [(None, view.WITHHELD_NOT_NEAREST)]


def test_an_output_whose_id_a_response_with_a_secret_path_gave_too_is_withheld():
    assert _shown_outputs([_asks(1, ENV, "ls"), _asks(2, "pwd"), _gives(3, SECRET)]) == [
        (None, view.WITHHELD_RESPONSE)]


def test_an_output_before_its_call_is_withheld():
    assert _shown_outputs([_gives(2, "a.txt"), _asks(1, "ls")]) == [
        (None, view.WITHHELD_UNSEEN)]


def test_the_outputs_of_a_response_whose_tokens_cant_be_read_are_shown():
    asks = {**_asks(1, "ls", "pwd"), "model": None}
    assert _shown_outputs([asks, _gives(2, "a.txt"), NOTE, _gives(3, "/srv")]) == [
        ("a.txt", None), ("/srv", None)]


def test_the_last_turns_show_the_outputs_the_whole_read_shows(tmp_path):
    _conversation(tmp_path, [_asks(1, "ls", "pwd"), _gives(2, "a.txt"), _gives(3, "/srv"),
                             _asks(4, "date", ENV), _gives(5, SECRET)])
    secret_path = view.redactor().secret_path
    for shown in (whole(_source(tmp_path), outputs=view.Outputs(secret_path)),
                  view.last(_source(tmp_path), 20, outputs=view.Outputs(secret_path))):
        assert [row["output"] for row in shown.rows if row["kind"] == "tool_result"] == [
            "a.txt", "/srv", None]


# --- the turns ---------------------------------------------------------------------------
#
# A turn of an Antigravity session runs from one user message to just before the next,
# whatever the step numbers its records carry as `turn_id`.

#: When the made-up conversations below start, in epoch seconds; each step is a second on.
START = 1796086800.0


def _stamp(step):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(START + step))


def _turn_entries(first_step, ask, *, calls=3, output="out"):
    """A user message at `first_step`, then `calls` responses of one call each, each call's
    output at the step after it."""
    entries = [{"type": "USER_INPUT", "created_at": _stamp(first_step),
                "step_index": first_step, "content": f"<USER_REQUEST>\n{ask}\n</USER_REQUEST>"}]
    step = first_step + 1
    for n in range(calls):
        entries.append({**_asks(step, f"command {n}"), "created_at": _stamp(step)})
        entries.append({**_gives(step + 1, f"{output} {n}"), "created_at": _stamp(step + 1)})
        step += 2
    return entries


def _chat(tmp_path, asks, *, before=(), calls=3, output="out"):
    """A conversation of `before`'s entries, then a turn for each of `asks`; its source."""
    entries = list(before)
    for ask in asks:
        entries += _turn_entries(len(entries), ask, calls=calls, output=output)
    _conversation(tmp_path, entries)
    return _source(tmp_path)


def _asked(records_):
    """The text of each user message among `records_`, in order."""
    return [r.text for r in records_ if isinstance(r, Message) and r.role == "user"]


def _read_records(source):
    """Every record of the transcript's own lines, forward: the tracking note left out."""
    with records(source) as read:
        return [r for r in read if r.raw_kind != antigravity.TRACKING_NONE]


def _places(records_):
    return [(r.kind, r.at["offset"]) for r in records_]


def _pages(source, turns, **kw):
    pages, before = [], None
    while True:
        shown = window(source, turns=turns, before=before, **kw)
        pages.append(list(shown.records))
        if not shown.has_earlier:
            return pages
        before = shown.before


def test_a_turn_is_a_user_message_and_every_step_up_to_the_next(tmp_path):
    source = _chat(tmp_path, ["ask 0", "ask 1", "ask 2", "ask 3"])
    whole = _read_records(source)
    last = window(source, turns=1)
    assert _asked(last.records) == ["ask 3"]
    assert isinstance(last.records[0], Message) and last.records[0].role == "user"
    assert _places(last.records) == _places(whole[-len(last.records):])
    assert sum(isinstance(r, ToolResult) for r in last.records) == 3
    assert last.has_earlier and last.before == last.records[0].at["offset"]
    two = window(source, turns=2)
    assert _asked(two.records) == ["ask 2", "ask 3"] and two.has_earlier
    every = window(source, turns=10)
    assert _asked(every.records) == ["ask 0", "ask 1", "ask 2", "ask 3"]
    assert _places(every.records) == _places(whole)
    assert not every.has_earlier and every.before is None and every.ended == "start"


def test_paging_back_by_before_reaches_the_first_record_once(tmp_path):
    source = _chat(tmp_path, ["ask 0", "ask 1", "ask 2", "ask 3"])
    pages = _pages(source, 1)
    assert [_asked(page) for page in pages] == [["ask 3"], ["ask 2"], ["ask 1"], ["ask 0"]]
    flat = [r for page in reversed(pages) for r in page]
    assert _places(flat) == _places(_read_records(source))


def test_the_steps_before_the_first_user_message_are_a_turn_of_their_own(tmp_path):
    source = _chat(tmp_path, ["ask 0", "ask 1"],
                   before=[{"type": "CHECKPOINT", "step_index": 0},
                           {**_asks(1, "ls"), "created_at": _stamp(1)},
                           _gives(2, "a.txt")])
    pages = _pages(source, 1)
    assert [_asked(page) for page in pages] == [["ask 1"], ["ask 0"], []]
    assert [r.kind for r in pages[-1]] == ["unmapped", "tool_call", "request", "tool_result"]
    assert pages[-1][0].at["offset"] == 0
    flat = [r for page in reversed(pages) for r in page]
    assert _places(flat) == _places(_read_records(source))
    every = window(source, turns=3)
    assert _places(every.records) == _places(flat) and not every.has_earlier
    assert window(source, turns=2).has_earlier


def test_a_user_message_whose_content_cant_be_read_opens_a_turn_too(tmp_path):
    entries = _turn_entries(0, "ask 0")
    odd = {**_turn_entries(len(entries), "ask 1")[0], "content": {"text": SECRET}}
    entries += [odd, *_turn_entries(len(entries), "ask 2")[1:]]
    _conversation(tmp_path, entries)
    last = window(_source(tmp_path), turns=1)
    assert isinstance(last.records[0], Unmapped)
    assert last.records[0].raw_kind == "USER_INPUT" and _asked(last.records) == []
    assert len(last.records) == 1 + 3 * 3
    assert _asked(window(_source(tmp_path), turns=2).records) == ["ask 0"]


def test_a_record_with_no_step_or_that_cant_be_read_joins_the_turn_it_falls_in(tmp_path):
    entries = _turn_entries(0, "ask 0") + _turn_entries(7, "ask 1")
    lines = [json.dumps(entry).encode() for entry in entries]
    lines.insert(10, b'{"type": "PLANNER_RESP')
    no_step = {key: value for key, value in _gives(0, "no step").items()
               if key != "step_index"}
    lines.insert(11, json.dumps(no_step).encode())
    _conversation(tmp_path, [])[1].write_bytes(b"".join(line + b"\n" for line in lines))
    source = _source(tmp_path)
    last = window(source, turns=1)
    assert _asked(last.records) == ["ask 1"]
    assert any(isinstance(r, Malformed) for r in last.records)
    assert any(isinstance(r, ToolResult) and r.turn_id is UNKNOWN for r in last.records)
    assert len(window(source, turns=2).records) == len(_read_records(source))


def test_a_window_cut_by_its_limit_leaves_out_the_turn_it_cut(tmp_path):
    # The limit is checked before each 64 KiB block, so the file is several blocks long.
    source = _chat(tmp_path, [f"ask {n}" for n in range(30)], calls=2, output="x" * 3000)
    shown = window(source, turns=50, limit=70000)
    assert shown.ended == "limit" and shown.has_earlier
    asked = _asked(shown.records)
    assert 1 < len(asked) < 30 and asked == [f"ask {n}" for n in range(30 - len(asked), 30)]
    assert isinstance(shown.records[0], Message) and shown.records[0].role == "user"
    assert shown.before == shown.records[0].at["offset"]
    assert len(shown.records) == len(asked) * (1 + 2 * 3)


def test_the_records_keep_their_step_as_turn_id(tmp_path):
    source = _chat(tmp_path, ["ask 0", "ask 1"])
    shown = window(source, turns=1)
    assert [r.turn_id for r in shown.records] == [7, 8, 8, 9, 10, 10, 11, 12, 12, 13]
    assert [r.call_id for r in shown.records if isinstance(r, ToolResult)] == [
        "step:9", "step:11", "step:13"]


def test_the_turns_read_last_and_around_a_time_are_grouped_by_user_message(tmp_path):
    source = _chat(tmp_path, ["ask 0", "ask 1", "ask 2", "ask 3"],
                   before=[{**_asks(0, "ls"), "created_at": _stamp(0)},
                           {**_gives(1, "a.txt"), "created_at": _stamp(1)}])
    whole = _read_records(source)
    last = view.turns_last(source, 2)
    assert [_asked(group) for group in last.groups] == [["ask 2"], ["ask 3"]]
    assert all(isinstance(group[0], Message) for group in last.groups)
    assert _places([r for group in last.groups for r in group]) == _places(
        whole[-sum(len(group) for group in last.groups):])
    assert last.earlier
    # Turn 1 runs from its user message at step 9 to step 15.
    around = view.turns_around(source, START + 12, 1)
    assert [_asked(group) for group in around.groups] == [["ask 1"]]
    assert len(around.groups[0]) == 1 + 3 * 3 and around.earlier and around.later
    first = view.turns_around(source, START, 3)
    assert [_asked(group) for group in first.groups] == [[], ["ask 0"], ["ask 1"]]
    assert not first.earlier and first.later
    assert [r.kind for r in first.groups[0]] == ["tool_call", "request", "tool_result"]
