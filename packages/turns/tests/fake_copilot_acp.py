"""A small `copilot --acp`: it runs the hooks of its `--plugin-dir`, sends session events,
and takes a mode, a model and an allow-all option."""

import json
import os
import subprocess
import sys
from pathlib import Path

SID, CHILD = "c-1", "child-1"
MODE = "https://agentclientprotocol.com/protocol/session-modes#"
env = os.environ
values = {"mode": MODE + "agent", "allow_all": env.get("FAKE_COPILOT_ALLOW", "off"),
          "model": "m"}
hooks, started, waiting, asked = {}, False, None, None


def send(**fields):
    print(json.dumps({"jsonrpc": "2.0", **fields}), flush=True)


def update(agent=None, **fields):
    meta = {"_meta": {"github.com/copilot": {"agentId": agent}}} if agent else {}
    send(method="session/update", params={"sessionId": SID, "update": {**fields, **meta}})


def event(name, agent=None):
    if not env.get("FAKE_COPILOT_NO_EVENTS"):
        send(method="github.com/copilot/sessionEvent", params={
            "sessionId": SID, "type": name, **({"agentId": agent} if agent else {})})


def say(text, agent=None):
    update(agent, sessionUpdate="agent_message_chunk", content={"type": "text", "text": text})


def hook(name, **given):
    """One hook's output, read as the real one reads it."""
    if name == "Stop" and env.get("FAKE_COPILOT_NO_STOP"):
        return {}
    out = {}
    for one in hooks.get(name, ()):
        done = subprocess.run([one["exec"], *one["args"]], capture_output=True, text=True,
                              input=json.dumps({"hook_event_name": name, "session_id": SID,
                                                **given}), timeout=one["timeoutSec"])
        out = json.loads(done.stdout) if done.stdout.strip() else {}
    return out


def options():
    return {"configOptions": [{"id": k, "type": "select", "category": k, "options": [],
                               "currentValue": v} for k, v in values.items()]}


def read_hooks():
    global hooks, started
    started = False
    if "--plugin-dir" in sys.argv and not env.get("FAKE_COPILOT_NO_HOOKS"):
        plugin_dir = Path(sys.argv[sys.argv.index("--plugin-dir") + 1])
        hooks = json.loads((plugin_dir / "hooks.json").read_text())["hooks"]


def write(call, agent=None):
    who = {"session_id": agent, "agent_id": agent, "parent_agent_id": SID} if agent else {}
    update(agent, sessionUpdate="tool_call", toolCallId=call, title="w", kind="edit",
           status="pending", rawInput={"path": "w.txt", "file_text": "x"})
    said = hook("PreToolUse", tool_name="Write", tool_use_id=call,
                tool_input={"path": "w.txt", "file_text": "x"}, **who)
    denied = said.get("hookSpecificOutput", {}).get("permissionDecision") == "deny"
    if not denied:
        Path(call + ".txt").write_text("x")
    say("denied " if denied else "wrote ", agent)


def end(n, reason="end_turn"):
    event("assistant.idle")
    event("session.idle")
    send(id=n, result={"stopReason": reason})


for line in sys.stdin:
    msg = json.loads(line)
    method, params, n = msg.get("method"), msg.get("params") or {}, msg.get("id")
    if method == "initialize":
        send(id=n, result={"protocolVersion": 1,
                           "agentInfo": {"name": "Copilot", "version": "1.0.129"},
                           "agentCapabilities": {"loadSession": True, "sessionCapabilities": {
                               "close": {}, "list": {}}, "mcpCapabilities": {"http": True}}})
    elif method == "session/new":
        read_hooks()
        send(id=n, result={"sessionId": SID, **options()})
    elif method == "session/load":
        send(id=n, error={"code": -32002, "message": "Resource not found"})
    elif method == "session/close":
        send(id=n, result={})
    elif method == "session/set_config_option":
        if not env.get("FAKE_COPILOT_KEEPS"):
            values[params["configId"]] = params["value"]
        send(id=n, result=options())
    elif method == "session/cancel" and waiting is not None:
        event("assistant.idle")
        send(id=waiting, result={"stopReason": "cancelled"})
        waiting = None
    elif method == "session/prompt":
        text = params["prompt"][0]["text"]
        if waiting is not None:
            send(id=waiting, result={"stopReason": "cancelled"})
            waiting = None
        if not started:
            started = True
            say(hook("SessionStart", source="new").get("additionalContext", ""))
        event("assistant.turn_start")
        if text == "write":
            write("w-main")
        elif text == "sub-write":
            event("assistant.turn_start", CHILD)
            write("w-sub", CHILD)
        elif text in ("shell", "hang"):
            waiting = n
            if text == "shell":
                say("shell runs")
                event("assistant.idle")
            continue
        elif text == "background":
            update(sessionUpdate="tool_call", toolCallId="t-1", title="t", kind="other",
                   rawInput={"agent_type": "x", "mode": "background"})
            event("assistant.turn_start", CHILD)
            event("assistant.idle")
            send(id=n, result={"stopReason": "end_turn"})
            continue
        elif text in ("ask", "ask-early"):
            asked = n
            if text == "ask":
                hook("PreToolUse", tool_name="Write", tool_use_id="p", tool_input={},
                     agent_id=CHILD)
            send(id="p-1", method="session/request_permission", params={
                "sessionId": SID, "toolCall": {"toolCallId": "p", "kind": "edit", "title": "e",
                                               "rawInput": {"path": "w.txt"}},
                "options": [{"optionId": "allow_once", "name": "Yes", "kind": "allow_once"},
                            {"optionId": "reject_once", "name": "No", "kind": "reject_once"}]})
            continue
        else:
            say(json.dumps([one["text"] for one in params["prompt"]]))
        stop = hook("Stop", stop_hook_active=False)
        if stop.get("decision") == "block":
            say("again: " + stop["reason"])
            hook("Stop", stop_hook_active=True)
        end(n)
        if text == "self":
            event("assistant.turn_start")
            say("by itself")
            event("assistant.idle")
    elif n == "p-1":
        say(json.dumps(msg["result"]))
        end(asked)
