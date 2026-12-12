"""Pi session files for tests, in the shapes Pi 1.9.0 writes (session format version 3)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from moxi.files import atomic_write

SESSION = "0190d000-0000-7000-8000-0000000000p1"
CWD = "/home/you/work"
START = 1796867624.506


def iso(at: float) -> str:
    """An epoch time as Pi writes an entry's time: ISO 8601 in UTC to the millisecond."""
    stamp = datetime.fromtimestamp(at, tz=timezone.utc)
    return stamp.strftime("%Y-%m-%dT%H:%M:%S.") + f"{stamp.microsecond // 1000:03d}Z"


def pi_usage(*, fresh: int = 4, output: int = 20, cache_read: int = 0,
             cache_write: int = 0, cost_total: float = 0.001, reasoning: int = 0,
             cache_write_1h: int = 0) -> dict:
    """An assistant message's `usage` as Pi writes it."""
    return {"input": fresh, "output": output, "cacheRead": cache_read,
            "cacheWrite": cache_write,
            "totalTokens": fresh + output + cache_read + cache_write,
            "cost": {"input": 0.0, "output": 0.0, "cacheRead": 0.0, "cacheWrite": 0.0,
                     "total": cost_total, "totalFromProvider": False},
            "cacheWrite1h": cache_write_1h, "reasoning": reasoning}


class PiSession:
    """A `<root>/--<cwd>--/<time>_<id>.jsonl` session file assembled from Pi's documented
    entry shapes. Each entry's parent is the one before it unless `parent` says another;
    `write` writes the header and every entry."""

    def __init__(self, root: str | Path, *, session_id: str = SESSION, cwd: str = CWD,
                 start: float = START, parent_session: str | None = None,
                 version: int | None = 3):
        from ..pi import cwd_dir_name

        self.root = Path(root)
        self.session_id = session_id
        self.cwd = cwd
        self.start = start
        self.clock = start
        name = iso(start).replace(":", "-").replace(".", "-")
        self.path = self.root / cwd_dir_name(cwd) / f"{name}_{session_id}.jsonl"
        self.header: dict[str, Any] = {"type": "session"}
        if version is not None:
            self.header["version"] = version
        self.header.update({"id": session_id, "timestamp": iso(start), "cwd": cwd})
        if parent_session is not None:
            self.header["parentSession"] = parent_session
        self.entries: list[dict[str, Any]] = []
        self.raw_lines: dict[int, list[str]] = {}
        self._ids = 0

    @property
    def leaf(self) -> str | None:
        return self.entries[-1].get("id") if self.entries else None

    def tick(self, seconds: float = 1.0) -> float:
        self.clock += seconds
        return self.clock

    def add(self, kind: str, fields: dict[str, Any], *, parent: str | None | bool = True,
            entry_id: str | None = None) -> str:
        """An entry of `kind`; `parent=True` puts it after the current leaf."""
        self._ids += 1
        new_id = entry_id or f"{self._ids:08x}"
        entry = {"type": kind, "id": new_id,
                 "parentId": self.leaf if parent is True else parent,
                 "timestamp": iso(self.tick()), **fields}
        self.entries.append(entry)
        return new_id

    def message(self, message: dict[str, Any], **how: Any) -> str:
        message = {**message, "timestamp": int(self.clock * 1000)}
        return self.add("message", {"message": message}, **how)

    def user(self, text: str = "Hello.", **how: Any) -> str:
        return self.message({"role": "user", "content": [{"type": "text", "text": text}]},
                            **how)

    def assistant(self, text: str = "Done.", *, usage: dict | None = None,
                  tool_calls: list[dict] | None = None, thinking: str | None = None,
                  response_id: str | None = None, api: str = "anthropic-messages",
                  provider: str = "anthropic", model: str = "claude-haiku-5-5",
                  stop_reason: str = "stop", **how: Any) -> str:
        content: list[dict] = []
        if thinking:
            content.append({"type": "thinking", "thinking": thinking})
        if text:
            content.append({"type": "text", "text": text})
        for call in tool_calls or ():
            content.append({"type": "toolCall", **call})
        message = {"role": "assistant", "content": content, "api": api,
                   "provider": provider, "model": model,
                   "usage": usage if usage is not None else pi_usage(),
                   "stopReason": stop_reason}
        if response_id is not None:
            message["responseId"] = response_id
        return self.message(message, **how)

    def tool_result(self, call_id: str, text: str, *, tool: str = "read",
                    is_error: bool = False, **how: Any) -> str:
        return self.message({"role": "toolResult", "toolCallId": call_id, "toolName": tool,
                             "content": [{"type": "text", "text": text}],
                             "isError": is_error}, **how)

    def custom_message(self, text: str, *, custom_type: str = "moxi-turns",
                       display: bool = True, **how: Any) -> str:
        return self.add("custom_message", {"customType": custom_type, "content": text,
                                           "display": display}, **how)

    def model_change(self, model: str = "claude-haiku-5-5", *,
                     provider: str = "anthropic", **how: Any) -> str:
        return self.add("model_change", {"provider": provider, "modelId": model}, **how)

    def usage_entry(self, usage: dict, *, kind: str = "cache_warm",
                    model: str = "claude-haiku-5-5", provider: str = "anthropic",
                    **how: Any) -> str:
        return self.add("usage", {"kind": kind, "provider": provider, "model": model,
                                  "usage": usage}, **how)

    def raw(self, text: str) -> None:
        """A line written as `text`, after the entries added so far."""
        self.raw_lines.setdefault(len(self.entries), []).append(text)

    def lines(self) -> list[str]:
        out = [json.dumps(self.header, separators=(",", ":"))]
        for number, entry in enumerate(self.entries):
            out.extend(self.raw_lines.get(number, ()))
            out.append(json.dumps(entry, separators=(",", ":")))
        out.extend(self.raw_lines.get(len(self.entries), ()))
        return out

    def write(self) -> Path:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(self.path, "".join(line + "\n" for line in self.lines()))
        return self.path


def fork(parent: PiSession, *, session_id: str, at: float,
         cwd: str | None = None) -> PiSession:
    """A fork of `parent` as `pi --fork <file>` makes one: every entry copied verbatim
    under a new header, whose time is `at`, naming the parent's file."""
    child = PiSession(parent.root, session_id=session_id, cwd=cwd or parent.cwd, start=at,
                      parent_session=str(parent.path))
    child.entries = [dict(entry) for entry in parent.entries]
    child._ids = parent._ids + 1000
    return child


#: The research pair's two sessions' own spend, in dollars, as Pi recorded it.
PARENT_COST = 0.005099525000000001 + 0.00041982499999999997
FORK_OWN_COST = 0.00041043


def research_pair(root: str | Path) -> tuple[PiSession, PiSession]:
    """Pi's `parent1` session and its fork `fork1`, rebuilt from the two files of the fork
    cache measurement: the same ids, times, response ids, roles and usage figures, with
    the prompt shortened and the folder a made-up one. The parent read a file and
    answered; the fork, made 10 seconds later, asked one more question. Written."""
    parent = PiSession(root, session_id="parent1", start=1796867624.506)
    parent.add("model_change", {"provider": "anthropic", "modelId": "claude-haiku-5-5"},
               parent=None, entry_id="274d98ef")
    parent.entries[-1]["timestamp"] = "2026-12-10T01:53:44.626Z"
    parent.add("thinking_level_change", {"thinkingLevel": "low"}, entry_id="f756b041")
    parent.entries[-1]["timestamp"] = "2026-12-10T01:53:44.626Z"
    parent.add("message", {"message": {
        "role": "system", "content": "",
        "sections": {"preamble": "You are a coding assistant running inside pi.",
                     "cwd": f"<cwd>\n{CWD}\n</cwd>"},
        "toolsAdded": [{"name": "read"}, {"name": "bash"}], "timestamp": 1796867624669}},
        entry_id="3c854f7a")
    parent.entries[-1]["timestamp"] = "2026-12-10T01:53:44.675Z"
    parent.add("message", {"message": {
        "role": "user",
        "content": [{"type": "text", "text": "<file name=\"big.txt\">...</file>\nUse the "
                     "read tool to read small.txt, then reply with its one word."}],
        "timestamp": 1796867624667}}, entry_id="a8b76e20")
    parent.entries[-1]["timestamp"] = "2026-12-10T01:53:44.676Z"
    parent.add("message", {"message": {
        "role": "assistant",
        "content": [{"type": "toolCall", "id": "toolu_01HWdEfdrmjeTeY89MD3FPBu",
                     "name": "read",
                     "arguments": {"path": "small.txt", "offset": None, "limit": None}}],
        "api": "anthropic-messages", "provider": "anthropic", "model": "claude-haiku-5-5",
        "usage": {"input": 4, "output": 92, "cacheRead": 0, "cacheWrite": 40425,
                  "totalTokens": 40521,
                  "cost": {"input": 4.0000000000000003e-07, "output": 4.6e-05,
                           "cacheRead": 0, "cacheWrite": 0.005053125,
                           "total": 0.005099525000000001, "totalFromProvider": False},
                  "cacheWrite1h": 0, "reasoning": 0},
        "stopReason": "toolUse", "timestamp": 1796867624716,
        "responseId": "msg_011ChsDBKsz2bJQsbZ2UBYWN", "thinkingLevel": "low"}},
        entry_id="33f53422")
    parent.entries[-1]["timestamp"] = "2026-12-10T01:53:52.409Z"
    parent.add("message", {"message": {
        "role": "toolResult", "toolCallId": "toolu_01HWdEfdrmjeTeY89MD3FPBu",
        "toolName": "read", "content": [{"type": "text", "text": "pelican\n"}],
        "isError": False, "timestamp": 1796867632415}}, entry_id="07556a7c")
    parent.entries[-1]["timestamp"] = "2026-12-10T01:53:52.415Z"
    parent.add("message", {"message": {
        "role": "assistant", "content": [{"type": "text", "text": "pelican"}],
        "api": "anthropic-messages", "provider": "anthropic", "model": "claude-haiku-5-5",
        "usage": {"input": 2, "output": 5, "cacheRead": 40425, "cacheWrite": 103,
                  "totalTokens": 40535,
                  "cost": {"input": 2.0000000000000002e-07, "output": 2.5e-06,
                           "cacheRead": 0.00040425, "cacheWrite": 1.2875e-05,
                           "total": 0.00041982499999999997, "totalFromProvider": False},
                  "cacheWrite1h": 0, "reasoning": 0},
        "stopReason": "stop", "timestamp": 1796867632418,
        "responseId": "msg_011ChsDBsrLvTSJ4WobZoS4N", "thinkingLevel": "low"}},
        entry_id="5b59f77c")
    parent.entries[-1]["timestamp"] = "2026-12-10T01:53:54.045Z"
    parent.write()

    child = fork(parent, session_id="fork1", at=1796867644.315)
    child.add("message", {"message": {
        "role": "user", "content": [{"type": "text", "text": "Reply with only the word FORK."}],
        "timestamp": 1796867644482}}, entry_id="c600dc16")
    child.entries[-1]["timestamp"] = "2026-12-10T01:54:04.488Z"
    child.add("message", {"message": {
        "role": "assistant", "content": [{"type": "text", "text": "FORK"}],
        "api": "anthropic-messages", "provider": "anthropic", "model": "claude-haiku-5-5",
        "usage": {"input": 4, "output": 5, "cacheRead": 40528, "cacheWrite": 18,
                  "totalTokens": 40555,
                  "cost": {"input": 4.0000000000000003e-07, "output": 2.5e-06,
                           "cacheRead": 0.00040528, "cacheWrite": 2.25e-06,
                           "total": 0.00041043, "totalFromProvider": False},
                  "cacheWrite1h": 0, "reasoning": 0},
        "stopReason": "stop", "timestamp": 1796867644501,
        "responseId": "msg_011ChsDCmvgF24ngHU6mEw6x", "thinkingLevel": "low"}},
        entry_id="21a868d9")
    child.entries[-1]["timestamp"] = "2026-12-10T01:54:06.020Z"
    child.write()
    return parent, child


__all__ = ["PiSession", "pi_usage", "fork", "research_pair", "iso", "PARENT_COST",
           "FORK_OWN_COST"]
