"""A small `muse acp`: a mode option, calls named apart from their permission request, a
prompt refused as busy, a call it never answers, a prompt it runs nothing for, and an
exit code."""

import json
import os
import sys
import time

if code := os.environ.get("FAKE_MUSE_EXIT"):
    sys.exit(int(code))
mode = os.environ.get("FAKE_MUSE_MODE", "onRequest")
busy = int(os.environ.get("FAKE_MUSE_BUSY", "0"))
asked = None
session_number = 0
session_id = "m-1"


def send(**fields):
    print(json.dumps({"jsonrpc": "2.0", **fields}), flush=True)


def update(**fields):
    send(method="session/update", params={"sessionId": session_id, "update": fields})


def options():
    return {"configOptions": [{"id": "mode", "category": "mode", "type": "select",
                               "currentValue": mode, "options": []}]}


for line in sys.stdin:
    msg = json.loads(line)
    method, params, n = msg.get("method"), msg.get("params") or {}, msg.get("id")
    if method is not None and method == os.environ.get("FAKE_MUSE_NO_ANSWER"):
        continue
    if method == "initialize":
        send(id=n, result={"protocolVersion": 1,
                           "agentInfo": {"name": "muse", "version": "1.5.1"},
                           "agentCapabilities": {"loadSession": True,
                                                 "mcpCapabilities": {"http": True}}})
    elif method == "session/new":
        if os.environ.get("FAKE_MUSE_NEW_IDS"):
            session_number += 1
            session_id = f"m-{session_number}"
        send(id=n, result={"sessionId": session_id, **options()})
    elif method == "session/load":
        send(id=n, error={"code": -32021, "message": "in use", "data": {}})
    elif method == "session/set_config_option":
        if not os.environ.get("FAKE_MUSE_KEEPS_MODE"):
            mode = params["value"]
        send(id=n, result=options())
    elif method == "session/prompt":
        text = params["prompt"][0]["text"]
        if busy:
            busy -= 1
            send(id=n, error={"code": -32030, "message": "session is busy",
                              "data": {"reason": "runtime_busy"}})
        elif text == "ask":
            asked = n
            update(sessionUpdate="tool_call", toolCallId="c-1", name="write_file",
                   kind="edit", title="write_file w.txt", rawInput={"path": "w.txt"})
            send(id="p-1", method="session/request_permission", params={
                "sessionId": "m-1", "toolCall": {"toolCallId": "c-1"},
                "options": [{"optionId": "allow_once", "name": "Yes", "kind": "allow_once"},
                            {"optionId": "abort", "name": "No", "kind": "reject_once"}]})
        else:
            update(sessionUpdate="tool_call", toolCallId="h-1", title="hook", kind="other",
                   _meta={"dev.muse": {"unknownItemKind": "hookRun"}})
            if not os.environ.get("FAKE_MUSE_SILENT"):
                update(sessionUpdate="agent_message_chunk",
                       content={"type": "text", "text": json.dumps(params["prompt"])})
            send(id=n, result={"stopReason": "end_turn"})
    elif n == "p-1":
        update(sessionUpdate="agent_message_chunk",
               content={"type": "text", "text": json.dumps(msg["result"])})
        send(id=asked, result={"stopReason": "end_turn"})

if os.environ.get("FAKE_MUSE_OUTLIVE_EOF"):
    time.sleep(60)
