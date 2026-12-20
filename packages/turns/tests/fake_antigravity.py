"""A small stand-in for `agy acp` 1.6.0: its options, its early return on a steer, its
tool calls' shapes and its questions, as read from the real one's wire."""

from __future__ import annotations

import json
import os
import sys

MODELS = ("gemini-4-neon", "gemini-4-hydrogen")
MODES = ("default", "accept-edits", "auto", "plan")
LEVELS = ("low", "medium", "high")
DEFAULTS = {"model": MODELS[0], "thought_level": "high", "mode": "default"}
now = dict(DEFAULTS)
open_prompts: list = []
news = 0


def send(frame: dict) -> None:
    print(json.dumps({"jsonrpc": "2.0", **frame}), flush=True)


def update(session_id: str, **fields) -> None:
    send({"method": "session/update", "params": {"sessionId": session_id, "update": fields}})


def say(session_id: str, text: str) -> None:
    update(session_id, sessionUpdate="agent_message_chunk",
           content={"type": "text", "text": text})


def options() -> list[dict]:
    return [{"id": name, "name": name, "category": name, "type": "select",
             "currentValue": now[name], "options": [{"value": v, "name": v} for v in values]}
            for name, values in (("model", MODELS), ("thought_level", LEVELS),
                                 ("mode", MODES))]


def ask(session_id: str, call_id: str, name: str, kind: str, given: dict) -> None:
    call = {"toolCallId": call_id, "name": name, "kind": kind, "title": name,
            "status": "pending", "rawInput": given}
    update(session_id, sessionUpdate="tool_call", **call)
    send({"id": "ask-1", "method": "session/request_permission", "params": {
        "sessionId": session_id, "toolCall": call, "options": [
            {"optionId": "allow", "name": "Allow", "kind": "allow_once"},
            {"optionId": "deny", "name": "Deny", "kind": "reject_once"}]}})


for line in sys.stdin:
    frame = json.loads(line)
    with open(os.environ["FAKE_AGY_LOG"], "a", encoding="utf-8") as fh:
        fh.write(json.dumps({**frame, "argv": sys.argv[1:],
                             "no_update": os.environ.get("AGY_CLI_DISABLE_AUTO_UPDATE")})
                 + "\n")
    method, params, request_id = frame.get("method"), frame.get("params") or {}, frame.get("id")
    session_id = params.get("sessionId")
    if method is None:
        owner, prompt_id = open_prompts.pop()
        say(owner, json.dumps(frame.get("result"), sort_keys=True))
        send({"id": prompt_id, "result": {"stopReason": "end_turn"}})
    elif method == "initialize":
        send({"id": request_id, "result": {
            "protocolVersion": 1,
            "agentInfo": {"name": "Antigravity ACP Server",
                          "version": os.environ.get("FAKE_AGY_VERSION", "1.6.0")},
            "agentCapabilities": {"loadSession": True, "sessionCapabilities": {
                "close": {}, "resume": {}}}}})
    elif method in ("session/new", "session/load", "session/resume"):
        if os.environ.get("FAKE_AGY_SIGNED_OUT"):
            send({"id": request_id, "error": {"code": -32000, "message": "auth required"}})
            continue
        news += 1
        now = dict(DEFAULTS)
        send({"id": request_id, "result": {"sessionId": session_id or f"conv-{news}",
                                           "configOptions": options()}})
    elif method == "session/set_config_option":
        now[params["configId"]] = params["value"]
        send({"id": request_id, "result": {"configOptions": options()}})
    elif method == "session/prompt":
        text = params["prompt"][0]["text"]
        if text in ("work", "more work", "child work"):
            # A prompt sent while one is open takes the work over: the open one returns.
            if open_prompts:
                send({"id": open_prompts.pop()[1], "result": {"stopReason": "end_turn"}})
            open_prompts.append((session_id, request_id))
            if text == "child work":
                update(session_id, sessionUpdate="tool_call", toolCallId="kid-2:call-4",
                       name="read_file", kind="read", title="child reads",
                       status="in_progress", rawInput={"Path": "work.txt"})
        elif text == "finish":
            if open_prompts:
                send({"id": open_prompts.pop()[1], "result": {"stopReason": "end_turn"}})
            say(session_id, "all done")
            send({"id": request_id, "result": {"stopReason": "end_turn"}})
        elif text.startswith("run "):
            open_prompts.append((session_id, request_id))
            ask(session_id, "call-1", "run_command", "execute", {"CommandLine": text[4:]})
        elif text.startswith("child runs "):
            open_prompts.append((session_id, request_id))
            ask(session_id, "kid-1:call-2", "run_command", "execute",
                {"CommandLine": text[11:]})
        elif "question" in text:
            open_prompts.append((session_id, request_id))
            send({"id": "form-1", "method": "elicitation/create", "params": {
                "sessionId": session_id, "toolCallId": "call-3", "mode": "form",
                "message": "The agent has a question.", "requestedSchema": {
                    "type": "object", "properties": {"q1": {"type": "string"}}}}})
        else:
            if text != "/compact":
                say(session_id, f"answer:{text}")
            send({"id": request_id, "result": {"stopReason": "end_turn"}})
    elif method == "session/cancel":
        while open_prompts:
            send({"id": open_prompts.pop()[1], "result": {"stopReason": "cancelled"}})
    elif request_id is not None:
        send({"id": request_id, "result": {}})
