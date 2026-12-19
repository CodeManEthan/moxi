"""Synthetic Muse Code session records for tests."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from moxi.files import atomic_write

SESSION = "0190e000-0000-7000-8000-00000000b20b"
START = 1793354400.0


def muse_usage(*, input_tokens: int = 120, cache_read: int = 40,
               cache_write: int = 10, output: int = 30, reasoning: int = 20) -> dict:
    """One model call's usage, including a nonzero cache write by default."""
    return {"input_tokens": input_tokens, "cache_read_tokens": cache_read,
            "cache_write_tokens": cache_write, "cached_tokens": cache_read,
            "output_tokens": output, "reasoning_tokens": reasoning}


class MuseSession:
    """A `<root>/YYYY/MM/DD/<id>` session assembled from Muse's documented shapes."""

    def __init__(self, root: str | Path, *, session_id: str = SESSION,
                 cwd: str = "/work/project", start: float = START,
                 date: tuple[str, str, str] = ("2026", "11", "29")):
        self.root = Path(root)
        self.session_id = session_id
        self.cwd = cwd
        self.clock = start
        self.path = self.root / date[0] / date[1] / date[2] / session_id / "session.jsonl"
        self.lines: list[str] = []
        self._calls = 0
        self._written = 0
        self._seq = 0

    def _add(self, payload_type: str, payload: dict[str, Any]) -> int:
        self._seq += 1
        entry = {"id": f"record-{self._seq}", "recorded_at": int(self.clock * 1_000_000),
                 "record_type": "event", "payload_type": payload_type,
                 "payload_schema_version": 1, "payload": payload}
        self.clock += 1
        self.lines.append(json.dumps(entry, separators=(",", ":")))
        return len(self.lines)

    def _run(self, kind: str, event: dict[str, Any], *, run_id: str | None) -> int:
        payload: dict[str, Any] = {"event": {"kind": kind, **event}}
        if run_id is not None:
            payload["run_id"] = run_id
        return self._add("runtime.session", payload)

    def add_raw(self, text: str) -> int:
        self.lines.append(text)
        return len(self.lines)

    def head(self, *, model_id: str = "muse-model-x", provider_id: str = "meta",
             version: str = "1.4.25") -> None:
        self._add("session.opened.observed", {
            "kind": "session_opened",
            "record": {"session_id": self.session_id, "workspace_kind": "local",
                       "resume": False, "security_mode": "standard"}})
        self._add("runtime.session.metadata", {
            "kind": "metadata",
            "record": {"model_id": model_id, "provider_id": provider_id,
                       "workspace_root": self.cwd,
                       "build": {"semver": version, "sha": "abc123"}}})
        self._add("runtime.session.route_facts", {
            "kind": "route_facts", "record": {"cwd": self.cwd, "pid": 4242}})

    def user(self, text: str = "Hello.") -> int:
        return self._add("runtime.user_intent.accepted", {
            "surface": "main", "semantic_kind": {"kind": "prompt"},
            "model_messages": [{"content": [{"kind": "text", "text": text}]}],
            "source_session_id": self.session_id})

    def started(self, run_id: str, *, prompt: str = "") -> int:
        return self._run("started", {"prompt": prompt}, run_id=run_id)

    def assistant(self, text: str = "Done.", *, run_id: str) -> int:
        return self._run("assistant_message_committed",
                         {"message_id": f"msg-{run_id}", "text": text}, run_id=run_id)

    def reasoning(self, text: str = "Thinking.", *, run_id: str) -> int:
        return self._run("reasoning_committed",
                         {"message_id": f"rsn-{run_id}", "text": text}, run_id=run_id)

    def tool_call(self, name: str, args: Any, *, run_id: str) -> str:
        self._calls += 1
        call_id = f"call-{self._calls}"
        self._run("assistant_tool_calls_committed", {
            "message_id": f"msg-{run_id}",
            "tool_calls": [{"id": call_id, "call_id": call_id, "name": name,
                            "args": args}]}, run_id=run_id)
        return call_id

    def tool_result(self, call_id: str, text: str, *, run_id: str) -> int:
        return self._run("tool_result_batch_committed", {
            "batch_id": f"batch-{run_id}",
            "results": [{"tool_call_id": call_id, "text": text}]}, run_id=run_id)

    def model_completed(self, *, run_id: str, model: str = "muse-model-x",
                        usage: dict | None = None) -> int:
        return self._run("model_completed", {
            "model": model, "duration_ms": 900, "finish_reason": "stop",
            "usage": usage if usage is not None else muse_usage()}, run_id=run_id)

    def terminal(self, *, run_id: str, duration_ms: int = 5000) -> int:
        return self._run("terminal", {"terminal": "completed",
                                      "turn_duration_ms": duration_ms},
                         run_id=run_id)

    def name_changed(self, name: str, *, source: str = "automatic") -> int:
        return self._add("session.name.changed", {
            "session_id": self.session_id, "new_name": name, "source": source,
            "previous_name": None})

    def model_configured(self, *, model: str = "muse-model-x",
                         provider: str = "meta") -> int:
        return self._add("run.model.configured", {
            "kind": "run_model",
            "record": {"model_id": model, "provider_id": provider}})

    def other(self, payload_type: str = "runtime.session.task") -> int:
        return self._add(payload_type, {"event": {"kind": "proposed", "task_id": "t1"},
                                        "task_id": "t1"})

    def write(self) -> Path:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(self.path, "".join(line + "\n" for line in self.lines), mode=0o644)
        self._written = len(self.lines)
        return self.path

    def flush(self) -> Path:
        """Append lines added since the last write, preserving the session file."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as fh:
            for line in self.lines[self._written:]:
                fh.write(line + "\n")
        self._written = len(self.lines)
        return self.path

    def offset(self, line: int) -> int:
        return sum(len(text.encode()) + 1 for text in self.lines[:line - 1])


__all__ = ["MuseSession", "SESSION", "START", "muse_usage"]
