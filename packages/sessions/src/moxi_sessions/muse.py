"""Map Muse Code's `session.jsonl` records into sessions' shared shape."""

from __future__ import annotations

import json
from typing import Any

from .claude import parse_timestamp
from .shape import (BAD_STRUCTURE, NOT_OBJECT, UNDECODABLE, UNKNOWN, Malformed, Other,
                    Request)


class Mapper:
    """Map one durable Muse record at a time."""

    def __init__(self, *, session_id: str | None, agent_id: str | None = None,
                 keep_raw: bool = False, **_: Any):
        self.session_id = session_id
        self.agent_id = agent_id
        self.keep_raw = keep_raw
        self.closed: tuple[str, ...] = ()

    @property
    def held(self) -> bool:
        return False

    def feed(self, data: bytes, *, line: int, offset: int,
             unterminated: bool = False) -> list[Any]:
        return self.feed_line(data, line, offset, unterminated)

    def feed_line(self, data: bytes, line: int, offset: int,
                  unterminated: bool) -> list[Any]:  # noqa: FBT001 -- reader line state
        at = {"line": line, "offset": offset}
        try:
            entry = json.loads(data)
        except (UnicodeDecodeError, json.JSONDecodeError):
            return [Malformed(harness="muse", session_id=self.session_id,
                              agent_id=self.agent_id, at=at, raw=data,
                              unterminated=unterminated, why=UNDECODABLE)]
        if not isinstance(entry, dict):
            return [Malformed(harness="muse", session_id=self.session_id,
                              agent_id=self.agent_id, at=at, raw=data,
                              unterminated=unterminated, why=NOT_OBJECT)]
        payload = entry.get("payload")
        event = payload.get("event") if isinstance(payload, dict) else None
        if not isinstance(event, dict) or not isinstance(event.get("kind"), str):
            return [Malformed(harness="muse", session_id=self.session_id,
                              agent_id=self.agent_id, at=at,
                              raw=entry if self.keep_raw else data,
                              unterminated=unterminated, why=BAD_STRUCTURE)]
        kind = event["kind"]
        common = dict(harness="muse", session_id=self.session_id, agent_id=self.agent_id,
                      at=at, time=parse_timestamp(entry.get("recorded_at")) or UNKNOWN,
                      turn_id=(payload.get("run_id", UNKNOWN)
                               if isinstance(payload, dict) else UNKNOWN), raw_kind=kind,
                      raw=entry if self.keep_raw else None)
        if kind != "model_completed":
            return [Other(**common, recognised=True)]
        usage = event.get("usage")
        if not isinstance(usage, dict) or not isinstance(event.get("model"), str):
            return [Malformed(harness="muse", session_id=self.session_id,
                              agent_id=self.agent_id, at=at,
                              raw=entry if self.keep_raw else data,
                              unterminated=unterminated, why=BAD_STRUCTURE)]
        request_id = entry.get("id")
        if not isinstance(request_id, str) or not request_id:
            request_id = f"line:{line}"
        reasoning = usage.get("reasoning_tokens", UNKNOWN)
        output = usage.get("output_tokens", UNKNOWN)
        return [Request(**common, request_id=request_id, model=event["model"],
                        response_model=event["model"], provider="meta",
                        input_tokens=usage.get("input_tokens", UNKNOWN),
                        cache_read_input_tokens=usage.get("cache_read_tokens", UNKNOWN),
                        cache_creation_input_tokens=usage.get("cache_write_tokens", UNKNOWN),
                        output_tokens=output, reasoning_output_tokens=reasoning)]

    def finish(self) -> list[Any]:
        return []


__all__ = ["Mapper"]
