"""A small ACP v1 agent used by turns' host tests."""

from __future__ import annotations

import json
import sys
import uuid


def send(frame: dict) -> None:
    print(json.dumps(frame, separators=(",", ":")), flush=True)


def result(request_id, value) -> None:
    send({"jsonrpc": "2.0", "id": request_id, "result": value})


for line in sys.stdin:
    frame = json.loads(line)
    method = frame.get("method")
    params = frame.get("params") or {}
    request_id = frame.get("id")
    if method == "initialize":
        result(request_id, {
            "protocolVersion": 1,
            "agentInfo": {"name": "moxi-test-acp", "version": "1.0"},
            "agentCapabilities": {
                "loadSession": True,
                "resumeSession": True,
                "sessionCapabilities": {"close": True, "systemPrompt": True},
            },
        })
    elif method in ("session/new", "session/load", "session/resume"):
        result(request_id, {"sessionId": params.get("sessionId") or str(uuid.uuid4())})
    elif method == "session/prompt":
        text = "".join(part.get("text", "") for part in params.get("prompt", []))
        send({"jsonrpc": "2.0", "method": "session/update", "params": {
            "sessionId": params["sessionId"],
            "update": {"sessionUpdate": "agent_message_chunk", "content": {
                "type": "text", "text": f"answer:{text}"}},
        }})
        result(request_id, {"stopReason": "end_turn"})
    elif method in ("session/cancel", "session/close"):
        if request_id is not None:
            result(request_id, {})
    elif method == "test/request-client":
        send({"jsonrpc": "2.0", "id": "from-agent", "method": "test/echo",
              "params": params})
        result(request_id, {})
    else:
        send({"jsonrpc": "2.0", "id": request_id,
              "error": {"code": -32601, "message": f"unknown {method}"}})
