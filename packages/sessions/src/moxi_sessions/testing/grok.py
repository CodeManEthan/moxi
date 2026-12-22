"""Synthetic Grok Build session records for tests."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from moxi.files import atomic_write

SESSION = "0190d000-0000-7000-8000-00000000a10a"
START = 1793354400.0


def grok_usage(*, input_tokens: int = 100, cache_read: int = 40,
               cache_write: int = 20, output: int = 30, reasoning: int = 10) -> dict:
    """A Grok turn's usage, including a nonzero cache write by default."""
    counts = {"inputTokens": input_tokens, "cachedReadTokens": cache_read,
              "cacheCreationTokens": cache_write, "outputTokens": output,
              "reasoningTokens": reasoning, "totalTokens": input_tokens + output,
              "modelCalls": 1, "costUsdTicks": 2_500_000_000}
    return {**counts, "modelUsage": {"grok-model-x": dict(counts)}}


class GrokSession:
    """A `<root>/<group>/<id>` session assembled from Grok's documented shapes."""

    def __init__(self, root: str | Path, *, session_id: str = SESSION,
                 group: str = "%2Fwork%2Fproject", cwd: str = "/work/project",
                 start: float = START):
        self.root = Path(root)
        self.session_id = session_id
        self.cwd = cwd
        self.clock = start
        self.path = self.root / group / session_id / "updates.jsonl"
        self.lines: list[str] = []
        self._calls = 0
        self._written = 0

    def add_raw(self, text: str) -> int:
        self.lines.append(text)
        return len(self.lines)

    def add_update(self, kind: str, fields: dict[str, Any], *,
                   turn_id: str | None = None) -> int:
        meta = {} if turn_id is None else {"promptId": turn_id}
        entry = {"method": "session/update",
                 "params": {"sessionId": self.session_id,
                            "update": {"sessionUpdate": kind, **fields}, "_meta": meta},
                 "timestamp": self.clock, "timestamp_us": int(self.clock * 1_000_000)}
        self.clock += 1
        self.lines.append(json.dumps(entry, separators=(",", ":")))
        return len(self.lines)

    def user(self, text: str = "Hello.") -> int:
        return self.add_update("user_message_chunk", {"content": text})

    def assistant(self, text: str = "Done.", *, turn_id: str) -> int:
        return self.add_update("agent_message_chunk", {"content": text}, turn_id=turn_id)

    def thought(self, text: str = "Thinking.", *, turn_id: str) -> int:
        return self.add_update("agent_thought_chunk", {"content": text}, turn_id=turn_id)

    def tool_call(self, name: str, tool_input: Any, *, turn_id: str) -> str:
        self._calls += 1
        call_id = f"call-{self._calls}"
        self.add_update("tool_call", {"toolCallId": call_id, "title": name,
                                      "rawInput": tool_input}, turn_id=turn_id)
        line = json.loads(self.lines[-1])
        line["params"]["_meta"]["x.ai/tool"] = {"name": name}
        self.lines[-1] = json.dumps(line, separators=(",", ":"))
        return call_id

    def tool_result(self, call_id: str, text: str, *, turn_id: str,
                    failed: bool = False) -> int:
        return self.add_update("tool_call_update", {
            "toolCallId": call_id, "status": "failed" if failed else "completed",
            "content": [{"type": "content", "content": text}]}, turn_id=turn_id)

    def turn_end(self, turn_id: str, *, usage: dict | None = None) -> int:
        return self.add_update("turn_completed", {
            "prompt_id": turn_id, "stop_reason": "end_turn", "elapsed_ms": 1200,
            "usage": usage if usage is not None else grok_usage()}, turn_id=turn_id)

    def compaction(self, *, started: bool, turn_id: str,
                   tokens_before: int | None = None) -> int:
        fields = {} if tokens_before is None else {"tokens_before": tokens_before}
        kind = "auto_compact_started" if started else "auto_compact_completed"
        return self.add_update(kind, fields, turn_id=turn_id)

    def other(self, kind: str, *, turn_id: str | None = None) -> int:
        return self.add_update(kind, {}, turn_id=turn_id)

    def write(self, *, title: str = "Synthetic session", headless: bool = True) -> Path:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(self.path, "".join(line + "\n" for line in self.lines), mode=0o644)
        created = datetime.fromtimestamp(START, timezone.utc).isoformat().replace("+00:00", "Z")
        summary = {"info": {"cwd": self.cwd, "id": self.session_id},
                   "generated_title": title, "created_at": created,
                   "updated_at": created, "last_active_at": created,
                   "current_model_id": "grok-model-x", "reasoning_effort": "high",
                   "agent_name": "Grok", "session_kind": "headless" if headless else None}
        atomic_write(self.path.with_name("summary.json"), json.dumps(summary), mode=0o644)
        self._written = len(self.lines)
        return self.path

    def flush(self) -> Path:
        """Append lines added since the last write, preserving the updates file."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as fh:
            for line in self.lines[self._written:]:
                fh.write(line + "\n")
        self._written = len(self.lines)
        return self.path

    def offset(self, line: int) -> int:
        return sum(len(text.encode()) + 1 for text in self.lines[:line - 1])


__all__ = ["GrokSession", "SESSION", "START", "grok_usage"]
