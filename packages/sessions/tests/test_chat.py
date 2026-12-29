"""Made-up chats through the sessions read and list entry points."""

import json

from moxi_sessions import catalog, cli, find, lists, read, source
from moxi_sessions.readguard import decide
from moxi import modules

AT = "2026-01-02T03:04:05Z"
SESSION = "meeting"
TITLE = "Planning the spring meeting"


def write_chat(app="notes", *, title=TITLE):
    path = source.root("chat") / app / f"{SESSION}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = [
        dict(type="chat", format=1, app=app, id=SESSION, title=title,
             created_at=AT, updated_at=AT, read_by="example"),
        dict(type="message", id="question", role="user", at=AT,
             blocks=[dict(type="text", text="Who will take notes?")]),
        dict(type="message", id="reply", role="assistant", at=AT,
             blocks=[dict(type="text", text="I can.")]),
    ]
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    return path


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
