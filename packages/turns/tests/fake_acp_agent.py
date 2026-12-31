"""A small ACP v1 agent used by turns' host tests.

`FAKE_ACP_AUDIO` set: its answer to `initialize` says its prompts may hold sound
(`promptCapabilities.audio`), and a prompt's `audio` blocks are answered by what it heard:
`heard:<media type>:<bytes>` for each, then the text. `FAKE_ACP_NAME`: the name it reports
in place of `moxi-test-acp`."""

from __future__ import annotations

import base64
import json
import os
import sys
import threading
import time
import uuid
from pathlib import Path


def send(frame: dict) -> None:
    print(json.dumps(frame, separators=(",", ":")), flush=True)


def result(request_id, value) -> None:
    send({"jsonrpc": "2.0", "id": request_id, "result": value})


pending_prompt = None
pending_client = None
pending_interaction = None
pending_session = None
loads = 0
news = 0
first_session = None

CONFIG_OPTIONS = [{"id": "model", "name": "Model", "category": "model", "type": "select",
                   "currentValue": "fast",
                   "options": [{"value": "fast", "name": "Fast"},
                               {"value": "deep", "name": "Deep"}]}]
LEGACY_MODES = {"currentModeId": "ask",
                "availableModes": [{"id": "ask", "name": "Ask"},
                                   {"id": "code", "name": "Code"}]}


if modes := os.environ.get("FAKE_ACP_AGENT_MODE"):
    CONFIG_OPTIONS = [{"id": "mode", "name": "Mode", "category": "mode", "type": "select",
                       "currentValue": modes, "options": []}]
if os.environ.get("FAKE_ACP_EFFORT"):
    # An effort option whose set puts the model back to FAKE_ACP_EFFORT's value.
    CONFIG_OPTIONS = [*CONFIG_OPTIONS,
                      {"id": "effort", "name": "Effort", "category": "thought_level",
                       "type": "select", "currentValue": "low",
                       "options": [{"value": "low", "name": "Low"},
                                   {"value": "high", "name": "High"}]}]


def opened(value: dict, kind: str | None = None) -> dict:
    """A session/new or session/load result, with the options its kind names."""
    if kind is None:
        kind = os.environ.get("FAKE_ACP_OPTIONS")
    if kind in ("config", "both"):
        value["configOptions"] = CONFIG_OPTIONS
    if kind in ("legacy", "both"):
        value["modes"] = LEGACY_MODES
    return value


# ACP is UTF-8 on every system; Windows would read it in its own code page.
sys.stdin.reconfigure(encoding="utf-8")
for line in sys.stdin:
    frame = json.loads(line)
    if log_path := os.environ.get("FAKE_ACP_LOG"):
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(frame, sort_keys=True) + "\n")
    method = frame.get("method")
    params = frame.get("params") or {}
    request_id = frame.get("id")
    if method is None and request_id == "from-agent":
        if pending_client is not None:
            result(pending_client, {"client_answer": frame.get("result")})
            pending_client = None
        continue
    if method is None and str(request_id).startswith("emitted-"):
        # The answer to a request a test had sent with `test/emit`: the log holds it.
        continue
    if method is None and str(request_id).startswith("trust-"):
        # The answer to Grok's folder-trust request: the log holds it.
        continue
    if method is None and request_id in ("perm-1", "elic-1", "grok-q"):
        if pending_prompt is not None:
            send({"jsonrpc": "2.0", "method": "session/update", "params": {
                "sessionId": pending_session,
                "update": {"sessionUpdate": "agent_message_chunk", "content": {
                    "type": "text", "text": f"interaction:{json.dumps(frame.get('result'), sort_keys=True)}"}},
            }})
            result(pending_prompt, {"stopReason": "end_turn"})
            pending_prompt = None
            pending_interaction = None
        continue
    if method == os.environ.get("FAKE_ACP_SILENT"):
        continue
    if method == "session/new" and os.environ.get("FAKE_ACP_SIGNED_OUT"):
        send({"jsonrpc": "2.0", "id": request_id,
              "error": {"code": -32000, "message": "Authentication required"}})
        continue
    if method == "initialize" and (auth := os.environ.get("FAKE_ACP_AUTH_METHODS")):
        # An agent that sends no agentInfo and names its own extensions, as Grok does.
        marks = {} if os.environ.get("FAKE_ACP_NO_MARKS") else {
            "_meta": {"x.ai/hooks": {}, "x.ai/fs_notify": True}}
        result(request_id, {
            "protocolVersion": 1, "authMethods": [{"id": one} for one in auth.split(",")],
            "agentCapabilities": {"loadSession": True, "sessionCapabilities": {
                "close": {}, "resume": {}}, **marks}})
        continue
    if method == "initialize":
        if delay := os.environ.get("FAKE_ACP_INITIALIZE_DELAY"):
            time.sleep(float(delay))
        if contact := os.environ.get("MOXI_TURNS_OPENCODE_PLUGIN_CONTACT"):
            mark = json.loads(contact)
            how = os.environ.get("FAKE_ACP_PLUGIN_CONTACT", "right")
            if how == "late":
                # The right mark, written after initialize has answered, as a plugin that
                # loads later does.
                writer = threading.Timer(
                    float(os.environ.get("FAKE_ACP_PLUGIN_CONTACT_DELAY", "0.3")),
                    Path(mark["path"]).write_text, (mark["value"],), {"encoding": "utf-8"})
                writer.daemon = True
                writer.start()
            elif how == "two-steps":
                # The file is there with the value's beginning, and whole only later (never,
                # with no delay given), as a reader may find one that is being written.
                first = os.environ.get("FAKE_ACP_PLUGIN_CONTACT_FIRST", "")
                Path(mark["path"]).write_text(first, encoding="utf-8")
                if delay := os.environ.get("FAKE_ACP_PLUGIN_CONTACT_DELAY"):
                    writer = threading.Timer(
                        float(delay), Path(mark["path"]).write_text, (mark["value"],),
                        {"encoding": "utf-8"})
                    writer.daemon = True
                    writer.start()
            elif how != "missing":
                Path(mark["path"]).write_text(
                    mark["value"] if how == "right" else "wrong", encoding="utf-8")
        bad = os.environ.get("FAKE_ACP_BAD")
        # The version it reports, as JSON: null leaves the version out.
        version = json.loads(os.environ.get("FAKE_ACP_AGENT_VERSION", '"1.0"'))
        result(request_id, {
            "protocolVersion": 2 if bad == "version" else 1,
            "agentInfo": {"name": "other-agent" if bad == "name"
                          else os.environ.get("FAKE_ACP_NAME", "moxi-test-acp"),
                          **({} if version is None else {"version": version})},
            "agentCapabilities": {
                "loadSession": True,
                "sessionCapabilities": {"close": {}, "resume": {}}
                if os.environ.get("FAKE_ACP_NO_PROMPT_CAP") else
                {"close": {}, "resume": {}, "systemPrompt": True},
                **({"promptCapabilities": {"audio": True}}
                   if os.environ.get("FAKE_ACP_AUDIO") else {}),
            },
        })
    elif method == "session/new":
        if delay := os.environ.get("FAKE_ACP_SESSION_NEW_DELAY"):
            time.sleep(float(delay))
        news += 1
        if str(news) == os.environ.get("FAKE_ACP_FAIL_NEW"):
            send({"jsonrpc": "2.0", "id": request_id,
                  "error": {"code": -32603, "message": "the new session failed"}})
            continue
        session_id = str(uuid.uuid4())
        first_session = first_session or session_id
        clear_kind = os.environ.get("FAKE_ACP_CLEAR_OPTIONS") if news > 1 else None
        # Grok asks whether to trust a folder with project configuration as a session
        # opens, without holding the session's own answer for it.
        trust = os.environ.get("FAKE_ACP_TRUST")
        asked = {"jsonrpc": "2.0", "id": f"trust-{news}",
                 "method": "_x.ai/folder_trust/request", "params": {
                     "sessionId": session_id, "cwd": os.getcwd(),
                     "workspace": os.getcwd(), "configKinds": ["mcp"]}}
        if trust == "before":
            send(asked)
        result(request_id, opened({"sessionId": session_id}, clear_kind))
        if trust == "after":
            send(asked)
        if os.environ.get("FAKE_ACP_UPDATE_ON_NEW"):
            send({"jsonrpc": "2.0", "method": "session/update", "params": {
                "sessionId": session_id,
                "update": {"sessionUpdate": "available_commands_update", "availableCommands": []},
            }})
    elif method in ("session/load", "session/resume"):
        if method == "session/load":
            loads += 1
            if str(loads) == os.environ.get("FAKE_ACP_FAIL_LOAD"):
                send({"jsonrpc": "2.0", "id": request_id,
                      "error": {"code": -32603, "message": "the load failed"}})
                continue
        for update in json.loads(os.environ.get("FAKE_ACP_REPLAY_UPDATES", "[]")):
            send({"jsonrpc": "2.0", "method": "session/update", "params": {
                "sessionId": params.get("sessionId"), "update": update}})
        if os.environ.get("FAKE_ACP_REPLAY"):
            for kind, text in (("user_message_chunk", "asked"),
                               ("agent_message_chunk", "replayed")):
                send({"jsonrpc": "2.0", "method": "session/update", "params": {
                    "sessionId": params.get("sessionId"),
                    "update": {"sessionUpdate": kind, "content": {
                        "type": "text", "text": text}},
                }})
        result(request_id, opened({}))
    elif method == "session/set_config_option" and (
            reads := os.environ.get("FAKE_ACP_SET_READS")):
        # The answer gives the options: at the value set, or as they were with `keep`.
        for row in CONFIG_OPTIONS if reads != "keep" else ():
            if row["id"] == params.get("configId"):
                row["currentValue"] = params.get("value")
            if row["id"] == "model" and params.get("configId") == "effort":
                row["currentValue"] = os.environ.get("FAKE_ACP_EFFORT", row["currentValue"])
        result(request_id, {"configOptions": CONFIG_OPTIONS})
    elif method in ("session/set_config_option", "session/set_mode"):
        result(request_id, {})
    elif method == "session/prompt":
        text = "".join(part.get("text", "") for part in params.get("prompt", []))
        if silent := os.environ.get("FAKE_ACP_SILENT"):
            if silent == "usage":
                send({"jsonrpc": "2.0", "method": "session/update", "params": {
                    "sessionId": params["sessionId"],
                    "update": {"sessionUpdate": "usage_update", "used": 1},
                }})
            elif silent == "metadata":
                send({"jsonrpc": "2.0", "method": "session/update", "params": {
                    "sessionId": params["sessionId"],
                    "update": {"sessionUpdate": "available_commands_update",
                               "availableCommands": []},
                }})
                send({"jsonrpc": "2.0", "method": "session/update", "params": {
                    "sessionId": params["sessionId"],
                    "update": {"sessionUpdate": "usage_update", "used": 0,
                               "size": 1000},
                }})
            elif silent == "response-usage":
                result(request_id, {"stopReason": "end_turn",
                                    "usage": {"totalTokens": 0}})
                continue
            result(request_id, {"stopReason": "end_turn"})
            continue
        if "hold-me" in text:
            pending_prompt = request_id
            continue
        if text in ("ask-permission", "ask-permission-child",
                    "ask-permission-fallback", "ask-permission-cancel"):
            pending_prompt = request_id
            pending_session = params["sessionId"]
            pending_interaction = "perm-1"
            options = [
                {"optionId": "once", "name": "Allow once", "kind": "allow_once"},
                {"optionId": "always", "name": "Always allow", "kind": "allow_always"},
                {"optionId": "no", "name": "Reject", "kind": "reject_once"},
            ]
            if text == "ask-permission-fallback":
                options = [
                    {"optionId": "once", "name": "Allow once", "kind": "allow_once"},
                    {"optionId": "cancel", "name": "Cancel", "kind": "reject_always"},
                ]
            if tool := os.environ.get("FAKE_ACP_CALL_TITLE"):
                send({"jsonrpc": "2.0", "method": "session/update", "params": {
                    "sessionId": params["sessionId"],
                    "update": {"sessionUpdate": "tool_call", "toolCallId": "call-1",
                               "title": tool, "kind": "execute", "status": "pending"}}})
            send({"jsonrpc": "2.0", "id": "perm-1",
                  "method": "session/request_permission", "params": {
                      "sessionId": "child-9" if text == "ask-permission-child"
                      else params["sessionId"],
                      "toolCall": {"toolCallId": "call-1", "title": "Run a command",
                                   "kind": os.environ.get("FAKE_ACP_KIND", "execute"),
                                   "rawInput": {"command": "ls"}},
                      "options": options}})
            if text == "ask-permission-cancel":
                send({"jsonrpc": "2.0", "method": "$/cancel_request",
                      "params": {"requestId": "perm-1"}})
                result(request_id, {"stopReason": "end_turn"})
                pending_prompt = None
                pending_interaction = None
            continue
        if text == "ask-given":
            # `FAKE_ACP_ASK` gives the updates sent first, then the request's params.
            given = json.loads(os.environ["FAKE_ACP_ASK"])
            pending_prompt = request_id
            pending_session = params["sessionId"]
            pending_interaction = "perm-1"
            for update in given["updates"]:
                send({"jsonrpc": "2.0", "method": "session/update", "params": {
                    "sessionId": params["sessionId"], "update": update}})
            send({"jsonrpc": "2.0", "id": "perm-1", "method": "session/request_permission",
                  "params": {"sessionId": params["sessionId"], **given["request"]}})
            continue
        if text == "ask-question":
            pending_prompt = request_id
            pending_session = params["sessionId"]
            pending_interaction = "elic-1"
            send({"jsonrpc": "2.0", "id": "elic-1",
                  "method": "elicitation/create", "params": {
                      "mode": "form", "message": "Which colour?",
                      "requestedSchema": {"type": "object", "properties": {
                          "colour": {"type": "string"}}}}})
            continue
        if text in ("ask-grok-question", "ask-grok-child-question"):
            pending_prompt = request_id
            pending_session = params["sessionId"]
            pending_interaction = "grok-q"
            question_meta = {"_meta": {"x.ai/requestingSessionId": "child-9"}} \
                if text == "ask-grok-child-question" else {}
            send({"jsonrpc": "2.0", "id": "grok-q",
                  "method": "_x.ai/ask_user_question", "params": {
                      "sessionId": params["sessionId"], "toolCallId": "call-q",
                      "questions": [{"question": "Pick?", "options": [
                          {"label": "A", "description": "a"},
                          {"label": "B", "description": "b"}]}], **question_meta}})
            continue
        if text in ("ask-mcp", "ask-mcp-url", "ask-mcp-child", "ask-plan", "ask-plan-null",
                    "ask-plan-child"):
            # Grok's private MCP question and plan approval, answered as `grok-q`.
            pending_prompt = request_id
            pending_session = params["sessionId"]
            pending_interaction = "grok-q"
            child_meta = {"_meta": {"x.ai/requestingSessionId": "child-9"}} \
                if text.endswith("-child") else {}
            if text.startswith("ask-mcp"):
                send({"jsonrpc": "2.0", "id": "grok-q", "method": "_x.ai/mcp/elicit",
                      "params": {"sessionId": params["sessionId"],
                                 "toolCallId": "mcp-elicit-1", "serverName": "tickets",
                                 "message": "Which ticket?",
                                 "mode": "url" if text == "ask-mcp-url" else "form",
                                 "requestedSchema": {"type": "object", "properties": {
                                     "ticket": {"type": "string"}}},
                                 **child_meta}})
            else:
                send({"jsonrpc": "2.0", "id": "grok-q", "method": "_x.ai/exit_plan_mode",
                      "params": {"sessionId": params["sessionId"], "toolCallId": "plan-1",
                                 "planContent": None if text == "ask-plan-null"
                                 else "1. read\n2. write", **child_meta}})
            continue
        if text.startswith("show-env "):
            text = os.environ.get(text.partition(" ")[2], "unset")
        if text == "exit-agent":
            sys.stdout.flush()
            os._exit(3)
        heard = [f"heard:{part.get('mimeType')}:{len(base64.b64decode(part['data']))}"
                 for part in params.get("prompt", []) if part.get("type") == "audio"]
        if heard:
            text = " ".join([*heard, text])
        send({"jsonrpc": "2.0", "method": "session/update", "params": {
            "sessionId": params["sessionId"],
            "update": {"sessionUpdate": "agent_message_chunk", "content": {
                "type": "text", "text": f"answer:{text}"}},
        }})
        stop_reason = {"cancel-me": "cancelled", "refuse-me": "refusal",
                       "limit-me": "max_tokens"}.get(text, "end_turn")
        result(request_id, {"stopReason": stop_reason})
    elif method == "session/cancel":
        if pending_prompt is not None:
            result(pending_prompt, {"stopReason": "cancelled"})
            pending_prompt = None
        if request_id is not None:
            result(request_id, {})
    elif method == "session/close":
        if request_id is not None:
            result(request_id, {})
    elif method == "_x.ai/interject":
        result(request_id, {"result": {"status": "queued"}})
    elif method == "_x.ai/subagent/list_running":
        result(request_id, {"result": {"subagents": json.loads(
            os.environ.get("FAKE_ACP_SUBAGENTS", "[]"))}})
    elif method == "_x.ai/task/kill":
        # Each task id's answer: killed, not_found, gone (a session Grok no longer has),
        # error or silent.
        how = json.loads(os.environ.get("FAKE_ACP_KILL", "{}")).get(
            params.get("taskId"), "killed")
        if how == "silent":
            continue
        if how == "error":
            send({"jsonrpc": "2.0", "id": request_id,
                  "error": {"code": -32603, "message": "the kill failed"}})
            continue
        result(request_id, {"result": None, "error": "session not found"} if how == "gone"
               else {"result": {"taskId": params.get("taskId"), "outcome": how}})
        if os.environ.get("FAKE_ACP_KILL_NOTICES"):
            # What the session left still sends once a task of it is killed.
            for update in (
                    {"sessionUpdate": "background_tasks", "tasks": [
                        {"task_id": params.get("taskId"), "status": "running"}]},
                    {"sessionUpdate": "queue_changed", "queue": []},
                    {"sessionUpdate": "turn_completed", "stop_reason": "end_turn"}):
                send({"jsonrpc": "2.0", "method": "_x.ai/session_notification",
                      "params": {"sessionId": params.get("sessionId"), "update": update}})
            send({"jsonrpc": "2.0", "method": "session/update", "params": {
                "sessionId": params.get("sessionId"),
                "update": {"sessionUpdate": "agent_message_chunk", "content": {
                    "type": "text", "text": "the task was killed"}}}})
    elif method == "_x.ai/task/list":
        # The tasks listed are the first session's; a later one has none of its own.
        tasks = json.loads(os.environ.get("FAKE_ACP_TASKS", "[]"))
        if isinstance(tasks, list) and first_session not in (None, params.get("sessionId")):
            tasks = []
        result(request_id, {"result": {"tasks": tasks}})
    elif method == "test/request-client":
        pending_client = request_id
        send({"jsonrpc": "2.0", "id": "from-agent",
              "method": params.get("method", "test/echo"),
              "params": params.get("params", params)})
    elif method == "test/emit":
        send({"jsonrpc": "2.0", **params})
        result(request_id, {})
    elif method == "test/finish":
        # Answer the held prompt as the test says: with a stop reason, or an error.
        if pending_prompt is not None:
            if "error" in params:
                send({"jsonrpc": "2.0", "id": pending_prompt, "error": params["error"]})
            else:
                result(pending_prompt, {"stopReason": params.get("stopReason", "end_turn")})
            pending_prompt = None
        result(request_id, {})
    elif method == "test/emit-child":
        send({"jsonrpc": "2.0", "method": "session/update", "params": {
            "sessionId": "child-1",
            "update": {"sessionUpdate": "agent_message_chunk", "content": {
                "type": "text", "text": "child text"}},
        }})
        result(request_id, {})
    else:
        send({"jsonrpc": "2.0", "id": request_id,
              "error": {"code": -32601, "message": f"unknown {method}"}})

if os.environ.get("FAKE_ACP_OUTLIVE_EOF"):
    time.sleep(60)
