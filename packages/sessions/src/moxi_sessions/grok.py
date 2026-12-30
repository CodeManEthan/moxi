"""Map Grok Build's `updates.jsonl` records into sessions' shared shape."""

from __future__ import annotations

import json
import os
from dataclasses import replace
from pathlib import Path
from typing import Any

from .shape import (BAD_STRUCTURE, NOT_OBJECT, UNDECODABLE, UNKNOWN, Malformed, Marker,
                    Message, Other, Request, ToolCall, ToolResult, tool_summary)

CHECKED_VERSIONS = ("1.0.92",)
_KNOWN_OTHER = frozenset({"plan", "background_tasks", "task_backgrounded",
                          "task_completed", "compaction_checkpoint"})


def _text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "\n".join(piece for item in value if (piece := _text(item)))
    if isinstance(value, dict):
        for key in ("text", "content", "message", "newText", "new_text"):
            if key in value:
                return _text(value[key])
    return ""


def _result_output(update: dict[str, Any]) -> str:
    content = update.get("content")
    if isinstance(content, list):
        pieces = []
        for item in content:
            if not isinstance(item, dict):
                continue
            text = _text(item)
            path = item.get("path")
            pieces.append(f"{path}\n{text}" if item.get("type") == "diff"
                          and isinstance(path, str) else text)
        if any(pieces):
            return "\n".join(piece for piece in pieces if piece)
    raw = update.get("rawOutput")
    if isinstance(raw, str):
        return raw
    return "" if raw is None else json.dumps(raw, sort_keys=True, default=str)


class Mapper:
    """A stateful mapper that holds a prompt until a following line names its turn."""

    def __init__(self, *, session_id: str | None, agent_id: str | None = None,
                 keep_raw: bool = False, **_: Any):
        self.session_id = session_id
        self.agent_id = agent_id
        self.keep_raw = keep_raw
        self._held: list[Any] = []
        self.held_line: int | None = None
        self.held_offset: int | None = None
        self.closed: tuple[str, ...] = ()

    @property
    def held(self) -> bool:
        return bool(self._held)

    def feed(self, data: bytes, *, line: int, offset: int,
             unterminated: bool = False) -> list[Any]:
        return self.feed_line(data, line, offset, unterminated)

    def feed_line(self, data: bytes, line: int, offset: int,
                  unterminated: bool) -> list[Any]:  # noqa: FBT001 -- reader line state
        """Feed one line when a reader already holds all of its positional state."""
        mapped = self._map(data, line=line, offset=offset, unterminated=unterminated)
        records = mapped if isinstance(mapped, list) else [mapped]
        if (len(records) == 1 and isinstance(records[0], Message)
                and records[0].raw_kind == "user_message_chunk"
                and records[0].turn_id is UNKNOWN):
            released = self.finish()
            self._held = records
            self.held_line = line
            self.held_offset = offset
            return released
        if self._held:
            turn_id = next((record.turn_id for record in records
                            if record.turn_id is not UNKNOWN), UNKNOWN)
            if turn_id is UNKNOWN:
                self._held.extend(records)
                return []
            prompt, *between = self._held
            self._held = []
            self.held_line = self.held_offset = None
            return [replace(prompt, turn_id=turn_id), *between, *records]
        return records

    def finish(self) -> list[Any]:
        held, self._held = self._held, []
        self.held_line = self.held_offset = None
        return held

    def _map(self, data: bytes, *, line: int, offset: int,
             unterminated: bool) -> Any:
        at = {"line": line, "offset": offset}
        try:
            entry = json.loads(data)
        except (UnicodeDecodeError, json.JSONDecodeError):
            return Malformed(harness="grok", session_id=self.session_id,
                             agent_id=self.agent_id, at=at, raw=data,
                             unterminated=unterminated, why=UNDECODABLE)
        if not isinstance(entry, dict):
            return Malformed(harness="grok", session_id=self.session_id,
                             agent_id=self.agent_id, at=at, raw=data,
                             unterminated=unterminated, why=NOT_OBJECT)
        params = entry.get("params")
        update = params.get("update") if isinstance(params, dict) else None
        if not isinstance(update, dict) or not isinstance(update.get("sessionUpdate"), str):
            return Malformed(harness="grok", session_id=self.session_id,
                             agent_id=self.agent_id, at=at,
                             raw=entry if self.keep_raw else data,
                             unterminated=unterminated, why=BAD_STRUCTURE)
        kind = update["sessionUpdate"]
        meta = params.get("_meta") if isinstance(params.get("_meta"), dict) else {}
        turn_id = meta.get("promptId", UNKNOWN)
        if kind == "turn_completed":
            turn_id = update.get("prompt_id", turn_id)
        stamp = entry.get("timestamp_us")
        time = stamp / 1_000_000 if isinstance(stamp, (int, float)) else entry.get(
            "timestamp", UNKNOWN)
        common = dict(harness="grok", session_id=self.session_id, agent_id=self.agent_id,
                      at=at, time=time, turn_id=turn_id, raw_kind=kind,
                      raw=entry if self.keep_raw else None)
        if kind in {"user_message_chunk", "agent_message_chunk", "agent_thought_chunk"}:
            role = "user" if kind == "user_message_chunk" else "assistant"
            return Message(**common, role=role, text=_text(update),
                           reasoning=kind == "agent_thought_chunk",
                           # The store doesn't say who typed a prompt.
                           injected=UNKNOWN if role == "user" else False)
        if kind == "tool_call":
            tool = meta.get("x.ai/tool") if isinstance(meta.get("x.ai/tool"), dict) else {}
            name = tool.get("name", update.get("title", UNKNOWN))
            tool_input = update.get("rawInput")
            size = meta.get("totalTokens", UNKNOWN)
            return ToolCall(**common, call_id=update.get("toolCallId", UNKNOWN), name=name,
                            input=tool_input, summary=tool_summary(name, tool_input),
                            context_tokens=(size if isinstance(size, int)
                                            and not isinstance(size, bool) and size >= 0
                                            else UNKNOWN))
        if kind == "tool_call_update" and update.get("status") in {"completed", "failed"}:
            output = _result_output(update)
            return ToolResult(**common, call_id=update.get("toolCallId", UNKNOWN),
                              output=output, size_bytes=len(output.encode("utf-8")),
                              is_error=update.get("status") == "failed")
        if kind == "turn_completed":
            usage = update.get("usage") if isinstance(update.get("usage"), dict) else {}
            prompt_id = turn_id if isinstance(turn_id, str) and turn_id else f"line:{line}"
            model_usage = usage.get("modelUsage")
            requests = []
            if isinstance(model_usage, dict):
                for model, counts in model_usage.items():
                    if not isinstance(model, str) or not isinstance(counts, dict):
                        continue
                    cost_ticks = counts.get("costUsdTicks")
                    requests.append(Request(
                        **common, request_id=f"{prompt_id}:{model}", model=model,
                        response_model=model, provider="xai",
                        input_tokens=counts.get("inputTokens", UNKNOWN),
                        cache_read_input_tokens=counts.get("cachedReadTokens", UNKNOWN),
                        cache_creation_input_tokens=counts.get(
                            "cacheCreationTokens", UNKNOWN),
                        output_tokens=counts.get("outputTokens", UNKNOWN),
                        reasoning_output_tokens=counts.get("reasoningTokens", UNKNOWN),
                        cost_usd=(cost_ticks / 10_000_000_000
                                  if isinstance(cost_ticks, (int, float))
                                  and not isinstance(cost_ticks, bool) else UNKNOWN)))
            fields = {"duration_ms": update.get("elapsed_ms", UNKNOWN),
                      "input_tokens": usage.get("inputTokens", UNKNOWN),
                      "cache_read_input_tokens": usage.get("cachedReadTokens", UNKNOWN),
                      "cache_creation_input_tokens": usage.get("cacheCreationTokens", UNKNOWN),
                      "output_tokens": usage.get("outputTokens", UNKNOWN),
                      "reasoning_output_tokens": usage.get("reasoningTokens", UNKNOWN),
                      "cost_usd": (usage["costUsdTicks"] / 10_000_000_000
                                   if isinstance(usage.get("costUsdTicks"), (int, float))
                                   else UNKNOWN),
                      "model_calls": usage.get("modelCalls", UNKNOWN),
                      "stop_reason": update.get("stop_reason", UNKNOWN)}
            return [*requests, Marker(**common, marker="turn_end", fields=fields)]
        if kind in {"auto_compact_started", "auto_compact_completed"}:
            return Marker(**common, marker="compaction",
                          fields={"trigger": "auto",
                                  "pre_tokens": update.get("tokens_before", UNKNOWN)})
        recognised = kind in _KNOWN_OTHER or kind == "tool_call_update" \
            or kind.startswith("task_")
        return Other(**common, recognised=recognised)


#: The folder in a session's folder that ties its helpers to it: one folder per helper,
#: each with a `meta.json`.
HELPERS_DIR = "subagents"


def helper_links(session_dir: Path) -> tuple[list[tuple[str, dict[str, Any]]],
                                             list[tuple[str, str]], str | None]:
    """The helpers a Grok session's folder ties to it: `(links, parts, unreadable)`.

    `links` is `(child session id, meta)` for each `subagents/<id>/meta.json` that names
    a child; `parts` is `(path, why)` for each one that can't be read or names none;
    `unreadable` says why the `subagents` folder itself couldn't be listed (None when it
    could, or isn't there). A helper's own helper is tied in the top session's folder,
    not in its parent's, so the links of a session's folder are every helper of its
    tree."""
    helpers_dir = session_dir / HELPERS_DIR
    try:
        names = sorted(entry.name for entry in os.scandir(helpers_dir) if entry.is_dir())
    except FileNotFoundError:
        return [], [], None
    except OSError as exc:
        return [], [], exc.strerror or str(exc)
    links, parts = [], []
    for name in names:
        meta_path = helpers_dir / name / "meta.json"
        try:
            meta = json.loads(meta_path.read_bytes())
        except FileNotFoundError:
            parts.append((str(meta_path), "no meta.json"))
            continue
        except OSError as exc:
            parts.append((str(meta_path), exc.strerror or str(exc)))
            continue
        except (UnicodeDecodeError, json.JSONDecodeError):
            parts.append((str(meta_path), "meta.json is not JSON"))
            continue
        child = meta.get("child_session_id") if isinstance(meta, dict) else None
        if not isinstance(child, str) or not child or "/" in child or "\\" in child:
            parts.append((str(meta_path), "meta.json names no child session"))
            continue
        links.append((child, meta))
    return links, parts, None


__all__ = ["CHECKED_VERSIONS", "HELPERS_DIR", "Mapper", "helper_links"]
