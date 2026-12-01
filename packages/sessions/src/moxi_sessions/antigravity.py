"""Map Antigravity's planner responses into sessions' shared shape."""

from __future__ import annotations

import json
from typing import Any

from .claude import parse_timestamp
from .shape import (BAD_STRUCTURE, NOT_OBJECT, UNDECODABLE, UNKNOWN, Malformed, Other,
                    Request)


class Mapper:
    """Map one Antigravity transcript record at a time."""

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
            return [Malformed(harness="antigravity", session_id=self.session_id,
                              agent_id=self.agent_id, at=at, raw=data,
                              unterminated=unterminated, why=UNDECODABLE)]
        if not isinstance(entry, dict):
            return [Malformed(harness="antigravity", session_id=self.session_id,
                              agent_id=self.agent_id, at=at, raw=data,
                              unterminated=unterminated, why=NOT_OBJECT)]
        kind = entry.get("type")
        if not isinstance(kind, str):
            return [Malformed(harness="antigravity", session_id=self.session_id,
                              agent_id=self.agent_id, at=at,
                              raw=entry if self.keep_raw else data,
                              unterminated=unterminated, why=BAD_STRUCTURE)]
        common = dict(harness="antigravity", session_id=self.session_id,
                      agent_id=self.agent_id, at=at,
                      time=parse_timestamp(entry.get("created_at")) or UNKNOWN,
                      turn_id=entry.get("step_index", UNKNOWN), raw_kind=kind,
                      raw=entry if self.keep_raw else None)
        if kind != "PLANNER_RESPONSE":
            return [Other(**common, recognised=True)]
        model = entry.get("model")
        fresh = entry.get("input_tokens")
        cache_read = (entry["cache_read_tokens"]
                      if "cache_read_tokens" in entry else UNKNOWN)
        if (not isinstance(model, str) or not _count(fresh)
                or (cache_read is not UNKNOWN and not _count(cache_read))):
            return [Malformed(harness="antigravity", session_id=self.session_id,
                              agent_id=self.agent_id, at=at,
                              raw=entry if self.keep_raw else data,
                              unterminated=unterminated, why=BAD_STRUCTURE)]
        output = entry.get("output_tokens", UNKNOWN)
        request_id = f"planner:{entry.get('step_index', line)}:{line}"
        return [Request(**common, request_id=request_id, model=model, response_model=model,
                        provider="google", input_tokens=(fresh + cache_read
                                                         if cache_read is not UNKNOWN
                                                         else fresh),
                        cache_read_input_tokens=cache_read,
                        cache_creation_input_tokens=UNKNOWN, output_tokens=output,
                        reasoning_output_tokens=UNKNOWN)]

    def finish(self) -> list[Any]:
        return []


def _count(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


__all__ = ["Mapper"]
