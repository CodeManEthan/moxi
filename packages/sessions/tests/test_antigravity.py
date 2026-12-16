"""Antigravity's reader keeps every record it doesn't map as an `unmapped` record with no
content, and reads a conversation's subagent tracking files on a whole read. Every
fixture is shaped like what Antigravity writes; none is a real conversation."""

from __future__ import annotations

import json
import os

import pytest

from moxi_sessions import antigravity
from moxi_sessions.find import sources
from moxi_sessions.read import records, records_back, window
from moxi_sessions.shape import ANTIGRAVITY, UNKNOWN, Request, Unmapped, from_json, to_json
from moxi_sessions.view import view_row, whole

SECRET = "the quick brown fox writes a secret line"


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
    {"type": "GENERIC", "created_at": "2026-12-01T01:02:05Z", "step_index": 2,
     "status": "RUNNING", "tool_call_id": "call-1",
     "args": {"command": SECRET, "id": "inner-1", "status": "inner"},
     "env": {"HOME": "/home/you", "PATH": "/usr/bin"},
     "output": SECRET},
]


def test_a_record_it_doesnt_map_keeps_type_key_names_and_metadata_values():
    [record] = _feed({"type": "GENERIC", "created_at": "2026-12-01T01:02:05Z",
                      "step_index": 4, "status": "RUNNING", "id": "rec-1",
                      "tool_call_id": "call-1", "conversationLink": "conv-2",
                      "parentId": "conv-1", "finished_at": None, "is_ok": True,
                      "content": SECRET})
    assert isinstance(record, Unmapped) and record.kind == "unmapped"
    assert record.raw_kind == "GENERIC" and record.turn_id == 4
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
    [record] = _feed({"type": "GENERIC", "status": value})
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
    [record] = _feed({"type": "GENERIC", "detail": inner})
    below = [key for key in record.keys if key.startswith("detail.")]
    assert len(below) == antigravity.KEYS_MAX


def test_a_planner_response_still_maps_to_a_request():
    [record] = _feed(ENTRIES[1])
    assert isinstance(record, Request) and record.model == "model-a"


def test_the_unmapped_record_survives_its_json_form():
    [record] = _feed(ENTRIES[2])
    back = from_json(to_json(record))
    assert isinstance(back, Unmapped)
    assert back.keys == record.keys and back.meta == record.meta


def test_a_conversation_with_no_tracking_file_says_so_and_the_read_goes_on(tmp_path):
    _conversation(tmp_path, ENTRIES)
    with records(_source(tmp_path)) as read:
        got = list(read)
    assert [r.kind for r in got] == ["unmapped", "request", "unmapped", "unmapped"]
    assert got[-1].raw_kind == antigravity.TRACKING_NONE and got[-1].linked is None


def test_tracking_files_give_their_records_as_linked(tmp_path):
    conversation_dir, _path = _conversation(tmp_path, ENTRIES)
    (conversation_dir / "subagents").mkdir()
    (conversation_dir / "subagents" / "Subagent-Tracking.jsonl").write_text(
        json.dumps({"type": "SUBAGENT", "childConversationId": "child-1",
                    "status": "RUNNING", "prompt": SECRET}) + "\n"
        + "not json\n")
    (conversation_dir / "subagents.jsonl").write_text(
        json.dumps({"conversation_id": "child-2", "created_at": "2026-12-01T01:02:06Z"})
        + "\n")
    (conversation_dir / "notes.jsonl").write_text(json.dumps({"type": "OTHER"}) + "\n")
    (conversation_dir / "subagent.txt").write_text(json.dumps({"type": "OTHER"}) + "\n")
    with records(_source(tmp_path)) as read:
        linked = [r for r in read if r.kind == "unmapped" and r.linked]
    assert [(r.linked, r.raw_kind, r.at["line"]) for r in linked] == [
        ("subagents.jsonl", "", 1),
        ("subagents/Subagent-Tracking.jsonl", "SUBAGENT", 1),
        ("subagents/Subagent-Tracking.jsonl", "", 2)]
    assert linked[0].meta == {"conversation_id": "child-2",
                              "created_at": "2026-12-01T01:02:06Z"}
    assert linked[1].meta == {"childConversationId": "child-1", "status": "RUNNING"}
    assert "prompt" in linked[1].keys and linked[2].keys == ()
    assert SECRET not in json.dumps([to_json(r) for r in linked])


def test_tracking_files_two_levels_down_or_through_a_symlink_are_not_read(tmp_path):
    conversation_dir, _path = _conversation(tmp_path, ENTRIES)
    deep = conversation_dir / "a" / "b"
    deep.mkdir(parents=True)
    (deep / "subagent.jsonl").write_text(json.dumps({"type": "X"}) + "\n")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "subagent.jsonl").write_text(json.dumps({"type": "X"}) + "\n")
    try:
        os.symlink(outside, conversation_dir / "linked", target_is_directory=True)
        os.symlink(outside / "subagent.jsonl", conversation_dir / "subagent-link.jsonl")
    except (OSError, NotImplementedError):
        pytest.skip("this system makes no symlink here")
    found = antigravity.tracking_files(conversation_dir)
    assert (found.files, found.skipped) == ([], 0)


def test_tracking_files_past_the_caps_are_counted_not_read(tmp_path, monkeypatch):
    conversation_dir, _path = _conversation(tmp_path, ENTRIES)
    for n in range(3):
        line = json.dumps({"type": "X"}) + "\n"
        (conversation_dir / f"subagent-{n}.jsonl").write_text(line)
    monkeypatch.setattr(antigravity, "TRACKING_FILES_MAX", 2)
    with records(_source(tmp_path)) as read:
        got = [r for r in read if r.kind == "unmapped"]
    assert [r.linked for r in got if r.linked] == ["subagent-0.jsonl", "subagent-1.jsonl"]
    assert got[-1].raw_kind == antigravity.TRACKING_SKIPPED
    assert got[-1].meta == {"files": 1}


def test_only_a_whole_forward_read_reads_the_tracking_files(tmp_path):
    conversation_dir, _path = _conversation(tmp_path, ENTRIES)
    (conversation_dir / "subagent.jsonl").write_text(json.dumps({"type": "X"}) + "\n")
    source = _source(tmp_path)
    with records(source, kinds={"request"}) as read:
        assert [r.kind for r in read] == ["request"]
    with records_back(source) as back:
        assert not any(getattr(r, "linked", None) or r.raw_kind.startswith("subagent_")
                       for r in back)
    shown = window(source, turns=5)
    assert not any(getattr(r, "linked", None) for r in shown.records)


def test_the_json_read_carries_the_rows_and_no_text(tmp_path):
    conversation_dir, _path = _conversation(tmp_path, ENTRIES)
    (conversation_dir / "subagent.jsonl").write_text(
        json.dumps({"type": "SUBAGENT", "conversationId": "child-1", "task": SECRET})
        + "\n")
    shown = whole(_source(tmp_path))
    rows = list(shown.rows)
    unmapped = [row for row in rows if row["kind"] == "unmapped"]
    assert unmapped[0]["raw_kind"] == "USER_INPUT" and "content" in unmapped[0]["keys"]
    assert unmapped[-1]["linked"] == "subagent.jsonl"
    assert unmapped[-1]["meta"] == {"conversationId": "child-1"}
    assert SECRET not in json.dumps(rows)
    assert view_row(Unmapped(harness=ANTIGRAVITY))["linked"] is None
