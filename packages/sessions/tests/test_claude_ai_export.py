"""Synthetic Claude web exports through the upload and read entry points."""

import io
import json
import zipfile
from types import SimpleNamespace

import pytest

from moxi_sessions import api, claude_ai_export, find, formats, read, source, uploads
from moxi_sessions.testing import ChatExport


def test_export_zip_reads_only_conversations_in_its_own_archive(tmp_path, monkeypatch):
    export = ChatExport(tmp_path / "export.zip")
    question = export.message("question", "human", {"type": "text", "text": "Agenda?"})
    question["parent_message_uuid"] = "unavailable"
    question["attachments"] = [{"file_name": "paste.txt", "extracted_content": "Morning"}]
    question["files"] = [{"file_name": "plan.txt", "file_uuid": "file"}]
    old = export.message("old", "assistant", parent="question")
    answer = export.message(
        "answer", "assistant",
        {"type": "thinking", "thinking": "Read the agenda."},
        {"type": "tool_use", "id": "call", "name": "lookup", "input": {"key": "time"}},
        {"type": "tool_result", "tool_use_id": "call",
         "content": [{"type": "text", "text": "9 a.m."}], "is_error": False},
        {"type": "text", "text": "Nine."},
        {"type": "panel", "text": "Schedule"},
        parent="question", at="2026-01-02T03:04:06Z")
    export.conversation("meeting", question, answer, old)
    export.conversation("empty")
    export.write()
    other = tmp_path / "other.zip"
    with zipfile.ZipFile(other, "w") as archive:
        archive.writestr("users.json", "{}")
    opened = []
    original = zipfile.ZipFile.open

    def tracked(self, member, *args, **kwargs):
        opened.append((self.filename, member.filename))
        assert self.filename != str(export.path) or member.filename == "conversations.json"
        return original(self, member, *args, **kwargs)

    monkeypatch.setattr(zipfile.ZipFile, "open", tracked)
    result = uploads.upload_files([export.path])
    assert result.ok and result.counts["added"] == 2 and result.counts["skipped"] == 3
    assert result.members[0].dropped_messages == 1
    assert result.written() == {"chat": ["claude:meeting", "claude:empty"]}
    assert opened == [(str(export.path), "conversations.json")]
    assert uploads.disagreements() == []
    assert (source.upload_root("chat") / "claude" / "empty.jsonl").is_file()
    hit = find.find("chat", "claude:meeting").hits[0]
    with read.records(hit.source) as records:
        prompt, thought, call, response, answer_record, other_record = records
    assert prompt.text == "Agenda?\n[attachment paste.txt]\nMorning\n[file plan.txt]"
    assert thought.text == "Read the agenda."
    assert (call.call_id, response.call_id, response.output) == ("call", "call", "9 a.m.")
    assert answer_record.text == "Nine."
    assert (other_record.raw_kind, other_record.extra["text"]) == ("panel", "Schedule")

    result = uploads.upload_files([export.path, other])
    assert result.counts["unchanged"] == 2 and result.counts["refused"] == 1
    assert opened.count((str(other), "users.json")) == 1
    assert opened.count((str(export.path), "conversations.json")) == 2


@pytest.mark.parametrize("omit_parent", [False, True], ids=["null-parent", "absent-parent"])
def test_export_without_parent_ids_keeps_export_order(tmp_path, omit_parent):
    export = ChatExport(tmp_path / "conversations.json")
    messages = [
        export.message("question", "human", {"type": "text", "text": "Any rain?"}),
        export.message("answer", "assistant", {"type": "text", "text": "After lunch."},
                       at="2026-01-02T03:04:06Z"),
        export.message("followup", "human", {"type": "text", "text": "I'll bring a coat."}),
    ]
    if omit_parent:
        for message in messages:
            del message["parent_message_uuid"]
    export.conversation("weather", *messages)

    result = uploads.upload_files([export.write()])
    hit = find.find("chat", "claude:weather").hits[0]
    with read.records(hit.source) as records:
        assert [record.text for record in records] == [
            "Any rain?", "After lunch.", "I'll bring a coat.",
        ]
    assert result.members[0].dropped_messages == 0


def test_export_with_null_root_follows_newest_branch(tmp_path):
    export = ChatExport(tmp_path / "conversations.json")
    question = export.message("question", "human", {"type": "text", "text": "Which trail?"})
    old = export.message("old", "assistant", {"type": "text", "text": "The ridge."},
                         parent="question")
    answer = export.message("answer", "assistant", {"type": "text", "text": "The creek."},
                            parent="question", at="2026-01-02T03:04:06Z")
    export.conversation("hike", question, answer, old)

    result = uploads.upload_files([export.write()])
    hit = find.find("chat", "claude:hike").hits[0]
    with read.records(hit.source) as records:
        assert [record.text for record in records] == ["Which trail?", "The creek."]
    assert result.members[0].dropped_messages == 1


def test_invalid_and_oversized_conversations_are_refused_individually(tmp_path, monkeypatch):
    export = ChatExport(tmp_path / "conversations.json")
    export.conversation("first")
    export.conversation("large", title="x" * 2048)
    broken = export.message("broken", "human")
    del broken["sender"]
    export.conversation("broken", broken)
    literal = 'Brackets [{]} and "quotes" and a slash \\雪'
    export.conversation("last", title=literal)
    monkeypatch.setattr(claude_ai_export, "MAX_CONVERSATION_BYTES", 512)
    monkeypatch.setattr(claude_ai_export, "_CHUNK_BYTES", 3)
    result = uploads.upload_files([export.write()])
    assert result.counts["added"] == result.counts["refused"] == 2
    assert result.members[0].reasons == [
        "a conversation past 512 MiB", "a conversation has a missing or invalid sender",
    ]
    assert [s.id for s in uploads.uploads("chat")] == ["last", "first"]
    found = find.find("chat", "last").hits[0].source
    with read.records(found) as records:
        assert records.header.title == literal


def test_splitter_yields_before_reading_the_rest_of_the_array(monkeypatch):
    monkeypatch.setattr(claude_ai_export, "_CHUNK_BYTES", 8)
    rows = [dict(uuid=f"chat-{n}", chat_messages=[]) for n in range(3000)]
    data = json.dumps(rows).encode()
    stream = io.BytesIO(data)
    split = claude_ai_export._split_array(stream)
    assert json.loads(next(split)) == rows[0]
    assert stream.tell() < 64
    assert [json.loads(row) for row in split] == rows[1:]
    assert stream.tell() == len(data)


def test_chat_upload_dedupes_on_header_time_and_keeps_app_keys(tmp_path, monkeypatch):
    export = ChatExport(tmp_path / "conversations.json")
    row = export.conversation("meeting")
    assert uploads.upload_files([export.write()]).counts["added"] == 1
    row["name"] = "Changed title"
    assert uploads.upload_files([export.write()]).counts["kept"] == 1
    row["updated_at"] = "2026-01-03T03:04:05Z"
    assert uploads.upload_files([export.write()]).counts["updated"] == 1
    row["updated_at"] = "2026-01-01T03:04:05Z"
    assert uploads.upload_files([export.write()]).counts["kept"] == 1

    other = tmp_path / "custom.txt"
    other.write_text("example", encoding="utf-8")
    stamp = row["created_at"]
    fmt = SimpleNamespace(
        name="custom", doc="example", claims=lambda member: member.base_name == "custom.txt",
        read=lambda member: iter([
            api.ChatSession("other", "meeting", "Other meeting", stamp, stamp, ()),
            api.ChatSession("../escape", "meeting", None, stamp, stamp, ()),
            api.ChatSession("other", "../bad", None, stamp, stamp, ()),
            api.ChatSession("other", "missing-role", None, stamp, stamp,
                            ({"type": "message", "id": "broken"},)),
        ]))
    monkeypatch.setattr(uploads, "installed", lambda: formats.Installed((fmt,), ()))
    result = uploads.upload_files([other])
    assert result.counts["added"] == 1 and result.counts["refused"] == 3
    assert {(s.app, s.id) for s in uploads.uploads("chat")} == {
        ("claude", "meeting"), ("other", "meeting")}
    assert uploads.disagreements() == []
    with pytest.raises(LookupError, match="more than one app"):
        uploads.remove_upload("chat", "meeting")
    uploads.remove_upload("chat", "meeting", app="other")
    assert [s.app for s in uploads.uploads("chat")] == ["claude"]
    assert (source.upload_root("chat") / "other").is_dir()
