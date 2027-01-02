"""Made-up chats through the sessions read and list entry points."""

import json

from moxi_sessions import catalog, cli, find, lists, read, source
from moxi_sessions.readguard import decide
from moxi_sessions.writer import writer
from moxi import modules

AT = "2026-01-02T03:04:05Z"
SESSION = "meeting"
TITLE = "Planning the spring meeting"


def write_chat(app="notes", *, title=TITLE, version=1, messages=None):
    path = source.root("chat") / app / f"{SESSION}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    if messages is None:
        messages = [
            message("question", "user", dict(type="text", text="Who will take notes?")),
            message("reply", "assistant", dict(type="text", text="I can.")),
        ]
    header = dict(type="chat", format=version, app=app, id=SESSION, title=title,
                  created_at=AT, updated_at=AT, read_by="example")
    rows = [header, *messages]
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    return path


def message(message_id, role, *blocks):
    return dict(type="message", id=message_id, role=role, at=AT, blocks=list(blocks))


def test_chat_records_and_window():
    write_chat(version=2, messages=[
        message("question", "user",
                dict(type="attachment", name="long-paste.txt", text="Agenda"),
                dict(type="file", name="notes.doc"),
                dict(type="text", text="Who will take notes?", future_key=True)),
        message("reply", "assistant",
                dict(type="thinking", text="Check the agenda."),
                dict(type="tool_use", id="call", name="lookup", input={"key": "agenda"}),
                dict(type="tool_result", tool_use_id="call", text="Café", is_error=True),
                dict(type="text", text="I can."),
                dict(type="other", kind="card", text="Agenda card"),
                dict(type="future", text="Future card")),
        message("next", "user", dict(type="text", text="When shall we meet?")),
        message("answer", "assistant", dict(type="text", text="Tuesday.")),
    ])
    picked = find.find("chat", SESSION).hits[0].source
    with read.records(picked) as forward:
        rows = tuple(forward)
        assert forward.header.started == 1767323045
    user, thought, call, result, assistant, card, future, next_user, answer = rows
    assert user.text == "Who will take notes?\n[attachment long-paste.txt]\nAgenda\n[file notes.doc]"
    assert user.injected is False and user.extra["id"] == "question"
    assert writer(user) == "person"
    assert writer(assistant) == "model"
    assert thought.reasoning and thought.text == "Check the agenda."
    assert (call.kind, call.call_id, call.name, call.input) == (
        "tool_call", "call", "lookup", {"key": "agenda"})
    assert (result.kind, result.call_id, result.output, result.size_bytes, result.is_error) == (
        "tool_result", "call", "Café", 5, True)
    assert (card.kind, card.raw_kind, card.extra["text"]) == ("other", "card", "Agenda card")
    assert (future.kind, future.raw_kind, future.extra["text"]) == ("other", "future", "Future card")
    assert all(row.at == thought.at and row.turn_id == "question" for row in rows[1:7])
    with read.records_back(picked) as backward:
        assert tuple(backward) == rows[::-1]
    latest = read.window(picked, turns=1)
    assert latest.records == (next_user, answer)
    assert read.window(picked, turns=1, before=latest.before).records == rows[:7]


def test_chat_cursor_keeps_the_user_turn_and_reports_malformed_lines():
    path = write_chat(messages=[message("question", "user", dict(type="text", text="Hello"))])
    picked = find.find("chat", SESSION).hits[0].source
    batch = read.records_since(picked)
    with path.open("ab") as fh:
        fh.write((json.dumps(message("reply", "assistant", dict(type="text", text="Hi")))
                  + '\n[]\n{"type":"message","role":"user","blocks":[]}\n').encode())
    next_batch = read.records_since(picked, batch.cursor, keep_raw=True)
    reply, array, missing_id = next_batch.records
    assert next_batch.reset is False and next_batch.complete is True
    assert reply.turn_id == "question" and reply.extra["id"] == reply.raw["id"] == "reply"
    assert reply.at["line"] == 3
    assert [row.kind for row in (array, missing_id)] == ["malformed", "malformed"]


def test_chat_store_lists_and_reads_without_a_live_root(capsys, monkeypatch):
    assert source.roots("chat") == ()
    path = write_chat()
    upload_root = source.root("chat")
    assert source.roots("chat") == (source.HarnessRoot(upload_root, "uploaded"),)
    found = find.find("chat", SESSION)
    assert found.held_in == "uploaded"
    assert found.hits[0].source.path == str(path)
    assert find.session_of("chat", upload_root, path) == f"notes:{SESSION}"
    with read.records(found.hits[0].source) as records:
        assert records.header.title == TITLE
        assert records.header.cwd is None
        assert [row.text for row in records] == ["Who will take notes?", "I can."]
    cat = catalog.Catalog()
    monkeypatch.setattr(catalog, "shared", lambda: cat)
    answer = lists.newest_sessions(cat, recent_s=60, harness="chat")
    row, = answer["rows"]
    assert (row["app"], row["title"], row["name"], row["held_in"]) == (
        "notes", TITLE, None, "uploaded")
    assert cli.main(["list", "--harness", "chat"]) == 0
    printed = capsys.readouterr().out
    assert TITLE in printed and "chat · notes" in printed


def test_chat_lookup_qualifies_ids_shared_by_apps():
    first = write_chat()
    second = write_chat("messages")
    assert not find.find("chat", SESSION).found
    assert find.find("chat", f"notes:{SESSION}").hits[0].source.path == str(first)
    assert find.find("chat", f"messages:{SESSION}").hits[0].source.path == str(second)
    listing = find.sources("chat")
    assert {row.source.session_id for row in listing} == {"notes:meeting", "messages:meeting"}


def test_guard_names_the_chat_harness_for_an_upload():
    path = write_chat()
    call = modules.load("turns").api.ToolCall(
        harness="claude", tool="Read", input={"file_path": str(path)}, session_id=SESSION,
        agent_id=None, tool_use_id="read", cwd=str(path.parent), env={})
    denial = decide(call, roots=(("chat", str(source.root("chat"))),), archives=(),
                    cowork_roots=())
    assert denial and "moxi sessions read <session> --harness chat" in denial
