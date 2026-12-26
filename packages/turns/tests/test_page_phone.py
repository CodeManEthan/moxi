"""What the phone is sent of an ACP session's requests and chat, through a real gateway: a
shell in gateway mode, its own redaction, and a host with a stand-in agent whose tool input
and output hold a made-up secret wherever an agent may repeat it."""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import pytest

from moxi.paths import Layout
from moxi_dev.testing import short_dir
from moxi_turns.acp.host import launch
from moxi_turns.acp.profiles import test_profile as make_test_profile

pytestmark = pytest.mark.skipif(sys.platform == "win32",
                                reason="moxi.ipc's named pipe server comes later")

FAKE = Path(__file__).with_name("fake_acp_agent.py")
SECRET = "made-up-secret"
OUTPUT = "three files written"
WAIT_S = 30.0


def text_block(text: str) -> dict:
    return {"type": "content", "content": {"type": "text", "text": text}}


DIFF = {"type": "diff", "path": f"/work/diff-{SECRET}", "oldText": f"old {SECRET}",
        "newText": f"new {SECRET}"}
CALL = {"toolCallId": "call-1", "title": f"Execute `send {SECRET}`", "kind": "execute",
        "rawInput": {"command": f"send {SECRET}"}, "locations": [{"path": f"/work/{SECRET}"}]}
ASK = {
    "updates": [
        {"sessionUpdate": "tool_call", **CALL},
        # The input's own words as content, before the call runs, and never replaced.
        {"sessionUpdate": "tool_call_update", "toolCallId": "call-1",
         "content": [text_block(f"about {SECRET}")]},
        {"sessionUpdate": "tool_call_update", "toolCallId": "call-1", "status": "completed"},
        {"sessionUpdate": "tool_call", **CALL, "toolCallId": "call-2", "kind": "edit",
         "status": "completed", "content": [text_block(OUTPUT), DIFF]},
    ],
    "request": {"toolCall": {**CALL, "toolCallId": "call-3"}, "options": [
        {"optionId": "once", "name": "Allow once", "kind": "allow_once"},
        {"optionId": "always", "name": f"Always allow send {SECRET}", "kind": "allow_always"},
    ]},
}

REPLY = "All three are written."
#: What each call of `PRINTED` printed, by the call's status.
SAID = {status: f"{SECRET} printed by a {status} call"
        for status in ("completed", "failed", "in_progress")}
PRINTED = {
    "updates": [
        {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": REPLY}},
        *({"sessionUpdate": "tool_call", "toolCallId": f"call-{status}", "title": "Run it",
           "kind": "execute", "status": "in_progress"} for status in SAID),
        *({"sessionUpdate": "tool_call_update", "toolCallId": f"call-{status}",
           "status": status, "content": [text_block(said)]} for status, said in SAID.items()),
    ],
    # The failed call asked for again, with what it printed still in it.
    "request": {"toolCall": {"toolCallId": "call-failed", "title": "Run it", "kind": "execute",
                             "content": [text_block(SAID["failed"])]},
                "options": [{"optionId": "once", "name": "Allow once", "kind": "allow_once"}]},
}


@pytest.fixture(scope="module")
def gateway():
    """A gateway-mode shell, the phone paired with it, and turns' runtime root in it."""
    kit = pytest.importorskip("moxi_ui.testing.phone", reason="ui is not installed")
    with short_dir("tp-") as home:
        shell = kit.gateway_shell(home)
        root = Layout("turns").runtime_dir(shell.env).parent
        try:
            with kit.PhoneBridge(shell.home, shell.gateway_port) as bridge:
                yield shell, bridge.pair(shell), root
        finally:
            shell.stop()


@pytest.fixture
def hosted(gateway, turns_env, tmp_path, monkeypatch):
    """The gateway's shell and phone with a host whose agent has been asked `prompt`."""
    shell, phone, root = gateway
    monkeypatch.setenv("MOXI_TURNS_RUNTIME_DIR", str(root))
    endpoints = []

    def start(prompt: str, ask: dict = ASK):
        host, endpoint = launch(make_test_profile((sys.executable, str(FAKE))), cwd=tmp_path,
                                env={**os.environ, "FAKE_ACP_ASK": json.dumps(ask)})
        endpoints.append(endpoint)
        endpoint.deliver(prompt, by="test")
        return shell.session(), phone, host.session_id

    yield start
    for endpoint in endpoints:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)


def request_of(reader, session_id: str) -> dict:
    """The session's one open request, once `reader` is sent it."""
    deadline = time.monotonic() + WAIT_S
    while True:
        status, data = reader.get("/m/turns/api/interactions")
        rows = [row for row in data["interactions"] if row["session_id"] == session_id] \
            if status == 200 else []
        if rows:
            return rows[0]
        assert time.monotonic() < deadline, (status, data)
        time.sleep(0.1)


def test_no_byte_the_phone_is_sent_holds_a_tools_input_and_the_desk_has_it_all(hosted):
    desk, phone, sid = hosted("ask-given")
    seen, sent = request_of(desk, sid), request_of(phone, sid)
    chats = {}
    for name, reader in (("desk", desk), ("phone", phone)):
        status, chats[name] = reader.get(f"/m/turns/api/chat?session={sid}")
        assert status == 200, status
    pushed = {}
    for topic in ("interactions", "chat"):
        with phone.stream(f"/m/ui/api/push?topics=turns.{topic}", timeout=WAIT_S) as events:
            _, pushed[topic] = events.until(
                lambda name, data, topic=topic: name == f"turns.{topic}" and sid in json.dumps(data))
    for what in (sent, chats["phone"], pushed["interactions"], pushed["chat"]):
        assert SECRET not in json.dumps(what)
    assert pushed["interactions"] == [sent]
    assert pushed["chat"][0]["items"] == chats["phone"]["items"]
    assert seen["session_key"]
    assert sent["session_key"] is None

    assert sent["title"] == "Run a command" and sent["detail"]["kind"] == "execute"
    assert [(one["option"], one["kind"]) for one in sent["options"]] == [
        ("once", "allow_once"), ("always", "allow_always")]
    [ran, edited] = [one for one in chats["phone"]["items"] if one["kind"] == "tool"]
    assert (ran["tool_kind"], ran["status"]) == ("execute", "completed")
    assert (edited["tool_kind"], edited["status"]) == ("edit", "completed")
    [asked] = [one for one in chats["phone"]["items"] if one["interaction"]]
    assert asked["interaction"] == {key: value for key, value in sent.items() if key != "session_key"}

    assert seen["detail"]["title"] == CALL["title"]
    assert json.loads(seen["detail"]["rawInput"]) == CALL["rawInput"]
    assert seen["detail"]["locations"] == CALL["locations"]
    assert [one["name"] for one in seen["options"]] == [
        one["name"] for one in ASK["request"]["options"]]
    [ran, edited] = [one for one in chats["desk"]["items"] if one["kind"] == "tool"]
    assert ran["title"] == edited["title"] == CALL["title"]
    assert json.loads(edited["input"]) == CALL["rawInput"]
    assert edited["locations"] == CALL["locations"]
    assert json.loads(ran["whole_content"]) == [text_block(f"about {SECRET}")]
    assert json.loads(edited["content"]) == [text_block(OUTPUT)]
    assert json.loads(edited["whole_content"]) == [text_block(OUTPUT), DIFF]


def raw_read(phone, path: str) -> bytes:
    """The bytes of one answer the phone is sent."""
    conn = phone.bridge.connection(timeout=WAIT_S)
    try:
        conn.request("GET", path, headers=phone.headers())
        answer = conn.getresponse()
        assert answer.status == 200, answer.status
        return answer.read()
    finally:
        conn.close()


def raw_pushed(phone, topic: str, sid: str) -> bytes:
    """The bytes of a topic's stream up to the end of the first value that names `sid`."""
    with phone.stream(f"/m/ui/api/push?topics=turns.{topic}", timeout=WAIT_S) as events:
        lines = []
        while not (lines and lines[-1].startswith(b"data:") and sid.encode() in lines[-1]):
            lines.append(events.response.readline())
            assert lines[-1], "the stream ended"
        return b"".join(lines)


def test_no_byte_the_phone_is_sent_holds_what_a_tool_printed_and_the_desk_has_it(hosted):
    desk, phone, sid = hosted("ask-given", PRINTED)
    request_of(desk, sid)
    status, whole = desk.get(f"/m/turns/api/chat?session={sid}")
    assert status == 200, status
    sent = {
        "/api/chat": raw_read(phone, f"/m/turns/api/chat?session={sid}"),
        "/api/interactions": raw_read(phone, "/m/turns/api/interactions"),
        "the chat topic": raw_pushed(phone, "chat", sid),
        "the interactions topic": raw_pushed(phone, "interactions", sid),
    }
    assert [name for name, raw in sent.items() if sid.encode() not in raw] == []
    assert [name for name, raw in sent.items() if SECRET.encode() in raw] == []

    items = json.loads(sent["/api/chat"])["items"]
    assert [(one["tool_kind"], one["status"], one["content"], one["whole_content"])
            for one in items if one["kind"] == "tool"] == [
        ("execute", status, None, None) for status in SAID]
    assert [one["text"] for one in items if one["kind"] == "message"] == ["ask-given", REPLY]

    printed = {one["status"]: json.loads(one["content"]) for one in whole["items"]
               if one["kind"] == "tool"}
    assert printed == {status: [text_block(said)] for status, said in SAID.items()}


def test_the_phone_is_sent_a_questions_title_and_form(hosted):
    _, phone, sid = hosted("ask-question")
    sent = request_of(phone, sid)
    assert (sent["kind"], sent["title"]) == ("question", "Which colour?")
    assert json.loads(sent["schema"])["properties"] == {"colour": {"type": "string"}}
