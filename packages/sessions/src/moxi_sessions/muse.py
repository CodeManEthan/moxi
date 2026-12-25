"""Map Muse Code's `session.jsonl` records into sessions' shared shape."""

from __future__ import annotations

import json
import os
from dataclasses import replace
from typing import Any

from .claude import parse_timestamp
from .shape import (BAD_STRUCTURE, NOT_OBJECT, UNDECODABLE, UNKNOWN, Malformed, Marker,
                    Message, Other, Request, ToolCall, ToolResult, tool_summary)

CHECKED_VERSIONS = ("1.4.25",)

#: Payload types the mapping knows besides the run events under `runtime.session`.
_KNOWN_PAYLOAD_TYPES = frozenset({
    "runtime.user_intent.accepted", "runtime.user_intent.materialized",
    "session.name.changed", "run.model.configured", "session.opened.observed",
    "session.started", "session.end", "runtime.session.metadata",
    "runtime.session.route_facts", "runtime.session.task",
    "tool_batch.effect.started", "tool_batch.effect.terminal",
    "runtime.session.capture_selection", "runtime.command_intake.received",
    "runtime.command_intake.settled", "runtime.command_intake.session_name.received",
    "runtime.model_reconfigure.completed", "runtime.retained_fact",
    "runtime.session_start.intake_v3", "session.startup_phases.observed",
    "session.workspace_branch.observed", "command.invoked",
})

#: Run event kinds the mapping knows besides the ones it maps to records.
_KNOWN_RUN_KINDS = frozenset({
    "model_response_created", "model_input_trace_recorded",
    "model_request_configured", "provider_request_options_configured",
    "context_block_updated", "context_block_diagnostic", "todo_snapshot_updated",
    "memory_reminder_child_session_linked", "resource_usage_sampled",
    "goal_usage_attribution", "reminder_proposal", "reminder_reconciler_outcome",
    "skill_read_observed", "task_stream_linked", "reasoning_summary_delta",
    "proposed", "accepted", "scheduled", "completed", "failed", "status", "output",
    "side_effect_intent", "tool_output_ref",
})


def _time(value: Any) -> Any:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value / 1_000_000
    stamp = parse_timestamp(value)
    return stamp if stamp is not None else UNKNOWN


def _text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "\n".join(piece for item in value if (piece := _text(item)))
    if isinstance(value, dict):
        for key in ("text", "content"):
            if key in value:
                return _text(value[key])
    return ""


def _intent_text(payload: dict[str, Any]) -> str:
    messages = payload.get("model_messages")
    if not isinstance(messages, list):
        return ""
    return "\n".join(piece for item in messages if (piece := _text(item)))


class Mapper:
    """Map Muse records, holding a prompt until its run's `started` line names it and
    the session's provider, from its metadata or model-configured line, for its
    requests. A read resumed from a cursor hands the provider back in (`provider`), so
    its requests carry the provider a whole read gives."""

    def __init__(self, *, session_id: str | None, agent_id: str | None = None,
                 keep_raw: bool = False, provider: Any = UNKNOWN, **_: Any):
        self.session_id = session_id
        self.agent_id = agent_id
        self.keep_raw = keep_raw
        self._held: list[Any] = []
        self.held_line: int | None = None
        self.held_offset: int | None = None
        self._provider: Any = provider if isinstance(provider, str) else UNKNOWN
        self.closed: tuple[str, ...] = ()

    @property
    def held(self) -> bool:
        return bool(self._held)

    @property
    def provider(self) -> Any:
        """The session's provider as read so far, `UNKNOWN` before either line names it."""
        return self._provider

    def feed(self, data: bytes, *, line: int, offset: int,
             unterminated: bool = False) -> list[Any]:
        return self.feed_line(data, line, offset, unterminated)

    def feed_line(self, data: bytes, line: int, offset: int,
                  unterminated: bool) -> list[Any]:  # noqa: FBT001 -- reader line state
        records = self._map(data, line=line, offset=offset, unterminated=unterminated)
        if (len(records) == 1 and isinstance(records[0], Message)
                and records[0].role == "user" and records[0].turn_id is UNKNOWN):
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
             unterminated: bool) -> list[Any]:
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
        if "omitted_record" in entry or "retained_frame" in entry:
            kind = "omitted_record" if "omitted_record" in entry else "retained_frame"
            return [Other(harness="muse", session_id=self.session_id,
                          agent_id=self.agent_id, at=at, time=UNKNOWN, turn_id=UNKNOWN,
                          raw_kind=kind, raw=entry if self.keep_raw else None,
                          recognised=True)]
        payload = entry.get("payload")
        payload_type = entry.get("payload_type")
        if not isinstance(payload, dict):
            return [Malformed(harness="muse", session_id=self.session_id,
                              agent_id=self.agent_id, at=at, raw=data,
                              unterminated=unterminated, why=BAD_STRUCTURE)]
        time = _time(entry.get("recorded_at"))
        raw = entry if self.keep_raw else None
        if payload_type == "runtime.user_intent.accepted" or (
                payload_type is None and "model_messages" in payload):
            return [Message(harness="muse", session_id=self.session_id,
                            agent_id=self.agent_id, at=at, time=time, turn_id=UNKNOWN,
                            raw_kind="runtime.user_intent.accepted", raw=raw,
                            role="user", text=_intent_text(payload), injected=UNKNOWN)]
        event = payload.get("event")
        if isinstance(event, dict) and isinstance(event.get("kind"), str):
            return self._run_event(entry, payload, event, data, at=at, time=time,
                                   line=line, unterminated=unterminated)
        if payload_type == "session.name.changed":
            return [Marker(harness="muse", session_id=self.session_id,
                           agent_id=self.agent_id, at=at, time=time, turn_id=UNKNOWN,
                           raw_kind="session.name.changed", raw=raw, marker="title",
                           fields={"title": payload.get("new_name", UNKNOWN),
                                   "source": payload.get("source", UNKNOWN)})]
        if payload_type == "run.model.configured":
            record = payload.get("record") if isinstance(payload.get("record"), dict) \
                else {}
            model = record.get("model_id", UNKNOWN)
            provider = record.get("provider_id", UNKNOWN)
            if isinstance(provider, str):
                self._provider = provider
            return [Marker(harness="muse", session_id=self.session_id,
                           agent_id=self.agent_id, at=at, time=time, turn_id=UNKNOWN,
                           raw_kind="run.model.configured", raw=raw, marker="settings",
                           fields={"model": model, "provider": provider})]
        if payload_type == "runtime.session.metadata":
            record = payload.get("record") if isinstance(payload.get("record"), dict) \
                else {}
            if isinstance(record.get("provider_id"), str):
                self._provider = record["provider_id"]
        recognised = payload_type in _KNOWN_PAYLOAD_TYPES or (
            payload_type == "runtime.session"
            and isinstance(payload.get("kind"), str))
        return [Other(harness="muse", session_id=self.session_id,
                      agent_id=self.agent_id, at=at, time=time, turn_id=UNKNOWN,
                      raw_kind=payload_type if isinstance(payload_type, str) else "",
                      raw=raw, recognised=recognised)]

    def _run_event(self, entry: dict[str, Any], payload: dict[str, Any],
                   event: dict[str, Any], data: bytes, *, at: dict[str, int], time: Any,
                   line: int, unterminated: bool) -> list[Any]:
        kind = event["kind"]
        common = dict(harness="muse", session_id=self.session_id,
                      agent_id=self.agent_id, at=at, time=time,
                      turn_id=payload.get("run_id", UNKNOWN), raw_kind=kind,
                      raw=entry if self.keep_raw else None)
        if kind == "started" and (common["turn_id"] is not UNKNOWN
                                  or "prompt" in event):
            return [Marker(**common, marker="turn_start", fields={})]
        if kind == "assistant_message_committed":
            return [Message(**common, role="assistant",
                            text=_text(event.get("text", "")), injected=False)]
        if kind in ("reasoning_committed", "reasoning_summary_committed"):
            return [Message(**common, role="assistant",
                            text=_text(event.get("text", "")), reasoning=True,
                            injected=False)]
        if kind == "assistant_tool_calls_committed":
            calls = event.get("tool_calls")
            if not isinstance(calls, list):
                return [Malformed(harness="muse", session_id=self.session_id,
                                  agent_id=self.agent_id, at=at,
                                  raw=data,
                                  unterminated=unterminated, why=BAD_STRUCTURE)]
            out = []
            for item in calls:
                if not isinstance(item, dict):
                    continue
                call_id = item.get("call_id", item.get("id", UNKNOWN))
                name = item.get("name", UNKNOWN)
                tool_input = item.get("args")
                out.append(ToolCall(**common, call_id=call_id, name=name,
                                    input=tool_input,
                                    summary=tool_summary(name, tool_input)))
            return out
        if kind == "tool_result_batch_committed":
            results = event.get("results")
            if not isinstance(results, list):
                return [Malformed(harness="muse", session_id=self.session_id,
                                  agent_id=self.agent_id, at=at,
                                  raw=data,
                                  unterminated=unterminated, why=BAD_STRUCTURE)]
            out = []
            for item in results:
                if not isinstance(item, dict):
                    continue
                output = item.get("text")
                output = output if isinstance(output, str) else (
                    "" if output is None else json.dumps(output, sort_keys=True,
                                                         default=str))
                out.append(ToolResult(**common,
                                      call_id=item.get("tool_call_id", UNKNOWN),
                                      output=output,
                                      size_bytes=len(output.encode("utf-8"))))
            return out
        if kind == "model_completed":
            usage = event.get("usage")
            if not isinstance(usage, dict) or not isinstance(event.get("model"), str):
                return [Malformed(harness="muse", session_id=self.session_id,
                                  agent_id=self.agent_id, at=at,
                                  raw=data,
                                  unterminated=unterminated, why=BAD_STRUCTURE)]
            request_id = entry.get("id")
            if not isinstance(request_id, str) or not request_id:
                request_id = f"line:{line}"
            return [Request(**common, request_id=request_id, model=event["model"],
                            response_model=event["model"], provider=self._provider,
                            input_tokens=usage.get("input_tokens", UNKNOWN),
                            cache_read_input_tokens=usage.get("cache_read_tokens",
                                                              UNKNOWN),
                            cache_creation_input_tokens=usage.get("cache_write_tokens",
                                                                  UNKNOWN),
                            output_tokens=usage.get("output_tokens", UNKNOWN),
                            reasoning_output_tokens=usage.get("reasoning_tokens",
                                                              UNKNOWN))]
        if kind == "terminal":
            return [Marker(**common, marker="turn_end",
                           fields={"duration_ms": event.get("turn_duration_ms",
                                                            UNKNOWN)})]
        return [Other(**common, recognised=kind in _KNOWN_RUN_KINDS
                      or kind == "started")]


#: The folder under a session's folder that holds its helpers' folders, one per child
#: session, each with its own `session.jsonl`.
HELPERS_DIR = "subagent"
#: The storage layout of a bound child that sits in `HELPERS_DIR`.
NESTED_LAYOUT = "nested_session_v1"


def bound_helpers(path: str | os.PathLike, end: int | None = None) -> dict[str, str]:
    """The helpers a Muse session's file binds, by child session id, each to its
    `subagent_id`: its `subagent.control.child_session_bound` lines whose layout is
    `NESTED_LAYOUT`, read up to `end` (the whole file when None). The reminder observers
    Muse starts itself (`memory_reminder_child_session_linked`) are not helpers and are
    left out. Raises OSError when the file can't be read."""
    out: dict[str, str] = {}
    with open(path, "rb") as fh:
        data = fh.read() if end is None else fh.read(end)
    for line in data.splitlines():
        if b"child_session_bound" not in line:
            continue
        try:
            entry = json.loads(line)
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue
        payload = entry.get("payload") if isinstance(entry, dict) else None
        record = payload.get("record") if isinstance(payload, dict) else None
        if (entry.get("payload_type") != "subagent.control.child_session_bound"
                or not isinstance(record, dict)
                or record.get("storage_layout") != NESTED_LAYOUT):
            continue
        child, agent = record.get("child_session_id"), record.get("subagent_id")
        if isinstance(child, str) and child and isinstance(agent, str) and agent:
            out.setdefault(child, agent)
    return out


__all__ = ["CHECKED_VERSIONS", "HELPERS_DIR", "Mapper", "NESTED_LAYOUT", "bound_helpers"]
