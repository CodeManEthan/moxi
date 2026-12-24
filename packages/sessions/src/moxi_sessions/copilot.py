"""Map GitHub Copilot CLI's `events.jsonl` lines into sessions' shared shape, and list a
session's helpers from its file.

A Copilot session is `<home>/session-state/<session id>/events.jsonl` (`STATE_DIR`,
`EVENTS_FILE`), one JSON object a line: `type`, `data`, `id`, `timestamp`, `parentId`, and
`agentId` on a line a helper wrote. Copilot writes the file at its first flush, so a
session folder can hold `workspace.yaml` and no file yet. A helper has no file of its own:
the lines of every agent of the session, a helper's helper's included, are in the one
file, each helper's with its own `agentId`. So a source names its agent as well as the
file: the session's source (`agent_id` None) reads the main agent's lines and a helper's
source (its `agentId`) the helper's.

**Whose lines a read gives.** A mapper made for the main agent (`agent_id` None) maps the
lines with no `agentId`; one made for a helper maps the lines with that `agentId`; every
other line gives nothing. With `helpers=True` it maps every agent's lines, each record
naming its agent (None for the main one). A line that can't be decoded belongs to no
agent, so only the main agent's read and a read with `helpers` give it, as a malformed
record.

**The mapping.**

| Line | Record |
|---|---|
| `user.message` | a user `Message`; `injected` when `data.source` is set (a prompt from Copilot itself, such as a helper's task), else unknown |
| `assistant.message` | an assistant `Message`, when its `content` holds text |
| `tool.execution_start`, `tool.execution_complete` | `ToolCall`, `ToolResult` (`is_error` when `success` is false) |
| `session.usage_record` | a `Request`, its id `accounting.usageId`: one a model call |
| `assistant.turn_start`, `assistant.turn_end`, `abort` | `turn_start`, `turn_end`, `turn_aborted` markers |
| `session.compaction_complete` | a `compaction` marker, `pre_tokens` from `preCompactionTokens` |
| `session.model_change` | a `settings` marker |
| any other type the shipped schema names (`SCHEMA_TYPES`) | `Other`, recognised |
| a type the schema doesn't name | `Unmapped`, by Antigravity's rule: its key names and metadata, no content |

The sums in `session.shutdown` and `subagent.completed` are never requests; both are
`Other`. So is `assistant.usage`, which the schema marks ephemeral: it is never written to
the file.

**Turns.** A record's `turn_id` is the `interactionId` of the prompt it answers. Copilot
writes it on the prompt and on most lines after it, but not on every line (a tool call's
start, a usage record, a turn's end), so the mapper carries each agent's newest one to
the lines that have none. A read that starts past the prompt gives `UNKNOWN` until a line
names it, unless it is handed the turns an earlier read held (`turns`), as
`read.records_since` hands them on through its cursor. Copilot's own `turnId` counts the
model rounds of a prompt from 0 and starts again at the next prompt, so it isn't a turn
key.

**Helpers.** `helper_starts` reads a file's `subagent.started` lines, each naming the
helper's `agentId` and, in `data`, its `agentName`, `agentDescription`, `agentType`,
`model` and `toolCallId`, the call of its parent that started it; the parent is the
agent whose `tool.execution_start` has that `toolCallId`.

`workspace_name` reads the session's title from `workspace.yaml` beside the file.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .antigravity import metadata, names
from .claude import parse_timestamp
from .shape import (BAD_STRUCTURE, NOT_OBJECT, UNDECODABLE, UNKNOWN, Malformed, Marker,
                    Message, Other, Request, ToolCall, ToolResult, Unmapped, tool_summary)

COPILOT = "copilot"
CHECKED_VERSIONS = ("1.0.129",)
#: The folder under Copilot's home that holds one folder per session, and a session's file.
STATE_DIR = "session-state"
EVENTS_FILE = "events.jsonl"

#: Every event type in the session-events schema Copilot 1.0.129 ships.
SCHEMA_TYPES = frozenset({
    "abort", "agent.interrupted", "assistant.fusion_phase_activity",
    "assistant.fusion_phase_completed", "assistant.fusion_phase_failed",
    "assistant.fusion_phase_started", "assistant.idle", "assistant.intent",
    "assistant.message", "assistant.message_delta", "assistant.message_start",
    "assistant.reasoning", "assistant.reasoning_delta", "assistant.server_tool_progress",
    "assistant.service_tier_wait", "assistant.streaming_delta",
    "assistant.tool_call_delta", "assistant.turn_end", "assistant.turn_retry",
    "assistant.turn_start", "assistant.usage", "auto_mode_recovery.outcome",
    "auto_mode_recovery_consent.completed", "auto_mode_recovery_consent.requested",
    "auto_mode_switch.completed", "auto_mode_switch.requested", "capabilities.changed",
    "command.completed", "command.execute", "command.queued", "commands.changed",
    "elicitation.completed", "elicitation.requested", "exit_plan_mode.completed",
    "exit_plan_mode.requested", "external_tool.completed", "external_tool.requested",
    "hook.end", "hook.progress", "hook.start", "human_response.recorded",
    "ide.add_file_reference", "ide.connection_changed", "ide.elicitation_complete",
    "ide.selection_changed", "instruction.update", "instruction.update_delivery",
    "mcp.headers_refresh_completed", "mcp.headers_refresh_required", "mcp.oauth_completed",
    "mcp.oauth_recovery_completed", "mcp.oauth_required", "mcp.prompts.list_changed",
    "mcp.resources.list_changed", "mcp.tools.list_changed", "mcp_app.tool_call_complete",
    "model.call_failure", "model.call_final_result", "model.call_finished",
    "model.call_start", "next_action_prediction.changed", "pending_messages.modified",
    "permission.assentDetected", "permission.carriedForward", "permission.completed",
    "permission.contextualAuthorization", "permission.messageAuthorization",
    "permission.messageAuthorizationDegraded", "permission.messageAuthorizationRead",
    "permission.requested", "program.execution", "program.permission_requested",
    "program.tool_execution_complete", "program.tool_execution_start",
    "prompt_cache_break", "prompt_cache_prefix_change", "prompt_cache_tool_update",
    "sampling.completed", "sampling.requested", "sandbox.decision",
    "session.auto_mode_resolved", "session.auto_tier_recommendation",
    "session.auto_tier_switch_failed", "session.autopilot_objective_changed",
    "session.autopilot_stopped", "session.background_tasks_changed",
    "session.binary_asset", "session.canvas.closed", "session.canvas.opened",
    "session.canvas.recorded", "session.canvas.registry_changed", "session.canvas.removed",
    "session.canvas.unavailable", "session.compaction_complete",
    "session.compaction_start", "session.compaction_summarized",
    "session.completion_receipt", "session.context_changed", "session.context_cleared",
    "session.custom_agents_updated", "session.custom_notification", "session.error",
    "session.escalated", "session.escalation_reset",
    "session.extensions.attachments_pushed", "session.extensions_loaded",
    "session.feedback_nudge", "session.fusion_change_checkpoint",
    "session.fusion_commit_started", "session.fusion_completed",
    "session.fusion_feedback_completed", "session.fusion_feedback_detail_submitted",
    "session.fusion_feedback_requested", "session.fusion_follow_up_started",
    "session.fusion_handoff", "session.fusion_resolved",
    "session.fusion_route_context_prepared", "session.fusion_route_failed",
    "session.fusion_route_started", "session.handoff", "session.idle",
    "session.indexed_search", "session.info", "session.journal_link",
    "session.managed_plugin_progress", "session.managed_settings_enforced",
    "session.managed_settings_resolved", "session.mcp_server_needs_reconnect",
    "session.mcp_server_removed", "session.mcp_server_status_changed",
    "session.mcp_server_tools_loaded", "session.mcp_servers_loaded",
    "session.memory_changed", "session.mode_changed", "session.mode_notice_delivered",
    "session.model_change", "session.model_deselected",
    "session.permission_grants_recorded", "session.permission_recovery",
    "session.permissions_changed", "session.plan_changed", "session.quota_observation",
    "session.remote_steerable_changed", "session.request_body_compression_disabled",
    "session.resume", "session.sandbox_state_changed", "session.schedule_cancelled",
    "session.schedule_created", "session.schedule_rearmed",
    "session.sensitivity_label_observation", "session.service_tier_changed",
    "session.session_limits_changed", "session.shutdown", "session.skills_loaded",
    "session.snapshot_rewind", "session.start", "session.task_complete",
    "session.title_changed", "session.todos_changed", "session.tool_baseline",
    "session.tool_outcomes_recorded", "session.tool_update", "session.tools_updated",
    "session.truncation", "session.usage_checkpoint", "session.usage_info",
    "session.usage_record", "session.warning", "session.workspace_file_changed",
    "session_limits_exhausted.completed", "session_limits_exhausted.requested",
    "skill.context_delivered", "skill.context_delivered_ref", "skill.invoked",
    "skill.invoked_ref", "subagent.completed", "subagent.configured",
    "subagent.deselected", "subagent.failed", "subagent.selected", "subagent.started",
    "system.message", "system.notification", "tool.execution_complete",
    "tool.execution_progress", "tool.execution_start", "tool.shell_output",
    "tool.user_requested", "tool_search.activated", "ui.ephemeral_query", "user.message",
    "user_input.completed", "user_input.requested", "workflow.run_settled",
    "workflow.run_started", "workflow.run_updated"
})

#: The most bytes of `workspace.yaml` read for its name.
WORKSPACE_MAX_BYTES = 64 * 1024
#: A plain YAML value can't start with these, so a name that does gives no title.
_NOT_PLAIN_START = frozenset("-?:,[]{}#&*!|>'\"%@`")
_NULLS = frozenset({"~", "null", "Null", "NULL"})


def _owner(entry: dict[str, Any]) -> str | None:
    agent = entry.get("agentId")
    return agent if isinstance(agent, str) and agent else None


def _count(value: Any) -> Any:
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    return UNKNOWN


def _said(data: dict[str, Any], key: str) -> Any:
    value = data.get(key)
    return value if isinstance(value, str) and value else UNKNOWN


class Mapper:
    """Map one Copilot session's lines, for the agent it was made for or, with `helpers`,
    for all of them. It holds each agent's newest `interactionId` as read so far:
    `turns`, which starts from the one handed in (agent id, None for the main agent, to
    interaction id), so a read that goes on from an earlier one keeps its turns."""

    def __init__(self, *, session_id: str | None, agent_id: str | None = None,
                 keep_raw: bool = False, helpers: bool = False,
                 turns: Mapping[str | None, str] | None = None, **_: Any):
        self.session_id = session_id
        self.agent_id = agent_id
        self.keep_raw = keep_raw
        self.helpers = helpers
        self._turns: dict[str | None, Any] = dict(turns or {})
        self.closed: tuple[str, ...] = ()

    @property
    def held(self) -> bool:
        return False

    @property
    def turns(self) -> dict[str | None, str]:
        """Each agent's newest `interactionId` read so far, as `turns` takes it."""
        return dict(self._turns)

    def feed(self, data: bytes, *, line: int, offset: int,
             unterminated: bool = False) -> list[Any]:
        return self.feed_line(data, line, offset, unterminated)

    def feed_line(self, data: bytes, line: int, offset: int,
                  unterminated: bool) -> list[Any]:  # noqa: FBT001 -- reader line state
        at = {"line": line, "offset": offset}
        try:
            entry = json.loads(data)
        except (UnicodeDecodeError, json.JSONDecodeError):
            return self._malformed(None, at, data, UNDECODABLE, unterminated=unterminated)
        if not isinstance(entry, dict):
            return self._malformed(None, at, data, NOT_OBJECT, unterminated=unterminated)
        owner = _owner(entry)
        if not self.helpers and owner != self.agent_id:
            return []
        kind = entry.get("type")
        body = entry.get("data")
        line_raw = entry if self.keep_raw else data
        if not isinstance(kind, str) or not isinstance(body, dict):
            return self._malformed(owner, at, line_raw, BAD_STRUCTURE,
                                   unterminated=unterminated)
        if isinstance(body.get("interactionId"), str) and body["interactionId"]:
            self._turns[owner] = body["interactionId"]
        stamp = parse_timestamp(entry.get("timestamp"))
        common = dict(harness=COPILOT, session_id=self.session_id, agent_id=owner, at=at,
                      time=stamp if stamp is not None else UNKNOWN,
                      turn_id=self._turns.get(owner, UNKNOWN), raw_kind=kind,
                      raw=entry if self.keep_raw else None)
        if kind == "session.usage_record":
            return [self._request(body, common, line_raw, unterminated=unterminated)]
        return self._map(kind, body, entry, common)

    def finish(self) -> list[Any]:
        return []

    def _malformed(self, owner: str | None, at: dict[str, int], raw: Any, why: str, *,
                   unterminated: bool) -> list[Any]:
        if owner is None and not self.helpers and self.agent_id is not None:
            return []
        return [Malformed(harness=COPILOT, session_id=self.session_id, agent_id=owner,
                          at=at, raw=raw, unterminated=unterminated, why=why)]

    def _map(self, kind: str, data: dict[str, Any], entry: dict[str, Any],
             common: dict[str, Any]) -> list[Any]:
        if kind == "user.message":
            source = data.get("source")
            return [Message(**common, role="user", text=_text(data.get("content")),
                            injected=True if isinstance(source, str) and source
                            else UNKNOWN)]
        if kind == "assistant.message":
            text = _text(data.get("content"))
            if text:
                return [Message(**common, role="assistant", text=text,
                                model=_said(data, "model"), injected=False)]
        elif kind == "tool.execution_start":
            name = _said(data, "toolName")
            tool_input = data.get("arguments")
            return [ToolCall(**common, call_id=_said(data, "toolCallId"), name=name,
                             input=tool_input, summary=tool_summary(name, tool_input))]
        elif kind == "tool.execution_complete":
            output = _result(data)
            return [ToolResult(**common, call_id=_said(data, "toolCallId"), output=output,
                               size_bytes=len(output.encode("utf-8", "surrogatepass")),
                               is_error=(data["success"] is False
                                         if isinstance(data.get("success"), bool)
                                         else UNKNOWN))]
        elif kind == "assistant.turn_start":
            return [Marker(**common, marker="turn_start", fields={})]
        elif kind == "assistant.turn_end":
            return [Marker(**common, marker="turn_end", fields={})]
        elif kind == "abort":
            return [Marker(**common, marker="turn_aborted", fields={})]
        elif kind == "session.compaction_complete":
            return [Marker(**common, marker="compaction",
                           fields={"trigger": _said(data, "trigger"),
                                   "pre_tokens": _count(data.get("preCompactionTokens"))})]
        elif kind == "session.model_change":
            tier = data.get("serviceTier")
            return [Marker(**common, marker="settings",
                           fields={"model": _said(data, "newModel"),
                                   "provider": _said(data, "providerId"),
                                   "service_tier": (_said(tier, "tier")
                                                    if isinstance(tier, dict)
                                                    else UNKNOWN)})]
        if kind in SCHEMA_TYPES:
            return [Other(**common, recognised=True)]
        return [Unmapped(**common, keys=names(entry), meta=metadata(entry))]

    def _request(self, data: dict[str, Any], common: dict[str, Any], line_raw: Any, *,
                 unterminated: bool) -> Any:
        """A usage record's request; one with no model is malformed, holding the line as
        every malformed record does: its bytes, or its object when `keep_raw` is on."""
        usage = data.get("usage")
        model = usage.get("model") if isinstance(usage, dict) else None
        if not isinstance(model, str) or not model:
            return Malformed(**{**common, "raw": line_raw}, unterminated=unterminated,
                             why=BAD_STRUCTURE)
        accounting = usage.get("accounting")
        request_id = (accounting.get("usageId")
                      if isinstance(accounting, dict) else None)
        if not isinstance(request_id, str) or not request_id:
            request_id = f"line:{common['at']['line']}"
            if common["agent_id"] is not None:
                request_id = f"{common['agent_id']}:{request_id}"
        provider = usage.get("provider")
        return Request(**common, request_id=request_id, model=model, response_model=model,
                       provider=(_said(provider, "id") if isinstance(provider, dict)
                                 else UNKNOWN),
                       input_tokens=_count(usage.get("inputTokens")),
                       cache_read_input_tokens=_count(usage.get("cacheReadTokens")),
                       cache_creation_input_tokens=_count(usage.get("cacheWriteTokens")),
                       output_tokens=_count(usage.get("outputTokens")),
                       reasoning_output_tokens=_count(usage.get("reasoningTokens")))


def _text(value: Any) -> str:
    return value if isinstance(value, str) else ""


def _result(data: dict[str, Any]) -> str:
    """A finished tool's output: its result's content, else its error's message."""
    result = data.get("result")
    if isinstance(result, dict) and isinstance(result.get("content"), str):
        return result["content"]
    error = data.get("error")
    if isinstance(error, dict) and isinstance(error.get("message"), str):
        return error["message"]
    return ""


@dataclass(frozen=True)
class Started:
    """One `subagent.started` line: the helper's `agent_id`, the parent's call that
    started it (`call_id`), what the line says of it (`name`, `description`, `agent_type`,
    `model`, each None where it says nothing), and its line number."""

    agent_id: str
    call_id: str | None
    name: str | None
    description: str | None
    agent_type: str | None
    model: str | None
    line: int


@dataclass(frozen=True)
class Helpers:
    """What `helper_starts` read of a file: each helper's start (`started`, in file
    order, one per helper), the agent each tool call belongs to (`callers`, call id to
    agent id, None for the main agent), and the `subagent.started` lines that name no
    helper or can't be read (`unread`, `(line, why)`)."""

    started: tuple[Started, ...]
    callers: Mapping[str, str | None]
    unread: tuple[tuple[int, str], ...]

    def parent(self, start: Started) -> tuple[bool, str | None]:
        """`(known, parent)`: whether the agent that started `start` is told, and which
        (None for the main agent)."""
        if start.call_id is None or start.call_id not in self.callers:
            return False, None
        return True, self.callers[start.call_id]


def _named(data: dict[str, Any], key: str) -> str | None:
    value = data.get(key)
    return value if isinstance(value, str) and value else None


def helper_starts(path: str | Path, end: int | None = None) -> Helpers:
    """The helpers a session's file starts and the agent of each tool call, read from its
    lines up to `end` (the whole file with None). Only a line that holds
    `subagent.started` or `tool.execution_start` is decoded. Raises OSError when the file
    can't be read."""
    started: list[Started] = []
    seen: set[str] = set()
    callers: dict[str, str | None] = {}
    unread: list[tuple[int, str]] = []
    with open(path, "rb") as fh:
        offset = number = 0
        while end is None or offset < end:
            data = fh.readline(-1 if end is None else end - offset)
            if not data:
                break
            number += 1
            offset += len(data)
            is_start = b'"subagent.started"' in data
            if not is_start and b'"tool.execution_start"' not in data:
                continue
            try:
                entry = json.loads(data)
            except (UnicodeDecodeError, json.JSONDecodeError):
                entry = None
            body = entry.get("data") if isinstance(entry, dict) else None
            kind = entry.get("type") if isinstance(entry, dict) else None
            if not isinstance(body, dict) or not isinstance(kind, str):
                if is_start:
                    unread.append((number, "a line that names subagent.started can't "
                                           "be read"))
                continue
            if kind == "tool.execution_start":
                call_id = _named(body, "toolCallId")
                if call_id is not None:
                    callers.setdefault(call_id, _owner(entry))
                continue
            if kind != "subagent.started":
                continue
            agent = _owner(entry)
            if agent is None:
                unread.append((number, "its subagent.started line names no agentId"))
                continue
            if agent in seen:
                continue
            seen.add(agent)
            started.append(Started(agent_id=agent, call_id=_named(body, "toolCallId"),
                                   name=_named(body, "agentName"),
                                   description=_named(body, "agentDescription"),
                                   agent_type=_named(body, "agentType"),
                                   model=_named(body, "model"), line=number))
    return Helpers(tuple(started), callers, tuple(unread))


def workspace_name(session_dir: str | Path) -> str | None:
    """The `name` a session's `workspace.yaml` gives, read as one plain line: a line
    `name: <value>` at the left edge whose value is a plain one-line YAML value. None when
    the file can't be read or holds no such line, and when the value is quoted, empty,
    null, starts with a character a plain value can't, holds `: ` or ` #`, or goes on
    to an indented next line: no YAML parser is used, so such a value gives no title
    rather than a wrong one."""
    try:
        with open(Path(session_dir) / "workspace.yaml", "rb") as fh:
            data = fh.read(WORKSPACE_MAX_BYTES + 1)
    except OSError:
        return None
    if len(data) > WORKSPACE_MAX_BYTES:
        data = data[:WORKSPACE_MAX_BYTES].rsplit(b"\n", 1)[0]
    try:
        lines = data.decode("utf-8").splitlines()
    except UnicodeDecodeError:
        return None
    for index, line in enumerate(lines):
        if not line.startswith("name:"):
            continue
        value = line[len("name:"):]
        if value and not value[0].isspace():
            return None
        value = value.strip()
        following = lines[index + 1] if index + 1 < len(lines) else ""
        if (not value or value in _NULLS or value[0] in _NOT_PLAIN_START
                or ": " in value or " #" in value or value.endswith(":")
                or following[:1].isspace()):
            return None
        return value
    return None


__all__ = ["CHECKED_VERSIONS", "COPILOT", "EVENTS_FILE", "Helpers", "Mapper", "SCHEMA_TYPES",
           "STATE_DIR", "Started", "WORKSPACE_MAX_BYTES", "helper_starts", "workspace_name"]
