"""The built-in formats, in the order an upload asks them: `claude-code`, `codex` and
`opencode-export` (`moxi_sessions.formats` says what a format is).

* `claude-code`: Claude Code transcripts copied from another machine. Claude Code has no
  export command, so moving a session means copying its files. A `.jsonl` whose lines are
  Claude Code's (a `type`, a `sessionId`, and a `uuid` on the message lines). A file named
  `<uuid>.jsonl` must name the session its lines do. A subagent's file is known by its
  lines (`isSidechain` true, an `agentId`) whatever its name, and a workflow agent's takes
  its workflow's id from its lines (`workflowId`), else from the one folder of its name
  after `workflows/`, once that passes `source.WORKFLOW_DIR`. Its `pick` skips, unopened,
  what a copied projects folder holds beside the transcripts: anything under a `memory/`
  or a `tool-results/` folder, and each subagent's `agent-<id>.meta.json`.
* `codex`: Codex rollouts copied from another machine (Codex has no export command
  either). A `rollout-<time>-<thread>.jsonl` whose line 1 is `session_meta` naming the
  same thread at the same time (the name's time is the machine's local time, so it may
  differ from the line's by a whole time zone). It is stored under a name rebuilt from
  `session_meta`. A `.jsonl.zst` is refused: sessions doesn't read compressed rollouts.
* `opencode-export`: `opencode export <id>`'s JSON: an object whose `info.id` starts
  `ses_`, with `info.time` and a `messages` list.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from datetime import datetime, timezone
from typing import Any

from . import claude, codex
from .claude_ai_export import CLAUDE_AI_EXPORT
from .formats import (MAIN, SUBAGENT, WORKFLOW, FileSession, Member, OpenCodeSession, Pick,
                      iter_lines)
from .shape import CLAUDE, CODEX
from .source import HEAD_BYTES as HEADER_BYTES
from .source import HEAD_LINES, WORKFLOW_DIR

#: A Claude Code main transcript's name, and a session id the store takes.
SESSION_FILE = re.compile(
    r"^([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\.jsonl$", re.I)
#: A subagent's agent id, as sessions' listing finds one in a file's name.
AGENT_ID = re.compile(r"^[A-Za-z0-9_-]+$")
#: The line types whose lines carry a `uuid` in a Claude Code transcript.
_MESSAGE_TYPES = frozenset({"user", "assistant"})
#: The line types a Claude Code transcript's message lines have.
_CLAUDE_TYPES = frozenset({"user", "assistant", "system", "attachment"})


def _objects(data: bytes, *, whole: bool) -> Iterator[dict]:
    for line in iter_lines(data, whole=whole):
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if isinstance(obj, dict):
            yield obj


class ClaudeCode:
    """Claude Code transcripts and subagent files, stored verbatim."""

    name = "claude-code"
    doc = "Claude Code transcripts (<session>.jsonl) and subagent files copied from a projects folder"

    def pick(self, members: tuple[tuple[str, int], ...]) -> Pick:
        skip = set()
        for name, _size in members:
            parts = name.split("/")
            parent_dirs = parts[:-1]
            if "memory" in parent_dirs or "tool-results" in parent_dirs or (
                    parts[-1].startswith("agent-") and parts[-1].endswith(".meta.json")):
                skip.add(name)
        return Pick(skip=frozenset(skip))

    def claims(self, member: Member) -> bool:
        if not member.base_name.endswith(".jsonl"):
            return False
        message_lines = 0
        for obj in _objects(member.head, whole=len(member.head) >= member.size):
            kind = obj.get("type")
            if not isinstance(kind, str):
                return False
            if kind in _MESSAGE_TYPES and not isinstance(obj.get("uuid"), str):
                return False
            if kind in _CLAUDE_TYPES and isinstance(obj.get("sessionId"), str):
                message_lines += 1
        return message_lines > 0

    def read(self, member: Member) -> Iterator[FileSession]:
        found: dict[str, Any] = {}
        size = 0
        with member.open() as fh:
            for _ in range(HEAD_LINES):
                line = fh.readline(HEADER_BYTES)
                if not line:
                    break
                size += len(line)
                entry = claude.parse_line(line)
                if entry is not None:
                    for key in ("sessionId", "agentId", "workflowId"):
                        if key not in found and isinstance(entry.get(key), str):
                            found[key] = entry[key]
                    if "isSidechain" not in found and isinstance(entry.get("isSidechain"), bool):
                        found["isSidechain"] = entry["isSidechain"]
                if "sessionId" in found and ("agentId" in found or not found.get("isSidechain")):
                    break
                if size >= HEADER_BYTES:
                    break
        session_id = found.get("sessionId")
        if session_id is None:
            raise ValueError("its first lines name no session")
        agent = found.get("agentId") if found.get("isSidechain") else None
        if agent is None:
            named = SESSION_FILE.match(member.base_name)
            if named and named.group(1).lower() != session_id.lower():
                raise ValueError("its name names another session than its lines do")
            yield FileSession(CLAUDE, session_id, ((MAIN, member),))
            return
        if not AGENT_ID.match(agent):
            raise ValueError("its agentId isn't an id sessions reads")
        workflow = self._workflow(member, found.get("workflowId"))
        role = f"{WORKFLOW} {workflow} {agent}" if workflow else f"{SUBAGENT} {agent}"
        yield FileSession(CLAUDE, session_id, ((role, member),))

    @staticmethod
    def _workflow(member: Member, from_lines: Any) -> str | None:
        """The workflow a subagent's file belongs to: its lines' id when that passes
        `WORKFLOW_DIR`, else the folder after `workflows/` in its name once that passes;
        None for a plain subagent. Raises ValueError for a name under `workflows/` that
        gives no id that passes."""
        if isinstance(from_lines, str) and WORKFLOW_DIR.match(from_lines):
            return from_lines
        parent_dirs = member.name.split("/")[:-1]
        if "workflows" not in parent_dirs:
            return None
        at = len(parent_dirs) - 1 - parent_dirs[::-1].index("workflows")
        candidate = parent_dirs[at + 1] if at + 1 < len(parent_dirs) else ""
        if WORKFLOW_DIR.match(candidate):
            return candidate
        raise ValueError("a workflow agent's file that names no workflow")


def _utc(stamp: Any) -> datetime | None:
    seconds = claude.parse_timestamp(stamp)
    if seconds is None:
        return None
    return datetime.fromtimestamp(int(seconds), timezone.utc)


def _name_agrees(name_time: str, line_time: datetime) -> bool:
    """Whether a rollout name's time is the line's time in some time zone: the two differ
    by whole quarter hours, at most 14 hours."""
    try:
        named = datetime.strptime(name_time, "%Y-%m-%dT%H-%M-%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return False
    gap = (named - line_time).total_seconds()
    return abs(gap) <= 14 * 3600 and gap % 900 == 0


_NAME_TIME = re.compile(r"^rollout-(\d{4}-\d{2}-\d{2}T\d{2}-\d{2}-\d{2})-")


def rollout_name(thread: str, started: datetime, rollout: str | None = None) -> str:
    """A rollout's name, rebuilt from its thread id and `session_meta` time (UTC)."""
    tail = f"_{rollout.lower()}" if rollout else ""
    name_time = started.strftime('%Y-%m-%dT%H-%M-%S')  # noqa: MX7 -- Codex's file name
    return f"rollout-{name_time}-{thread.lower()}{tail}.jsonl"


class Codex:
    """Codex rollouts, stored verbatim under a name rebuilt from `session_meta`."""

    name = "codex"
    doc = "Codex rollouts (rollout-<time>-<thread>.jsonl) copied from a sessions folder"

    def claims(self, member: Member) -> bool:
        named = codex.NAME_RE.match(member.base_name)
        if named is None:
            return False
        if named.group("zst"):
            return True
        return self._meta(member, named) is not None

    @staticmethod
    def _meta(member: Member, named: re.Match) -> datetime | None:
        """Line 1's `session_meta` time when it names the name's thread at the name's time."""
        first = next(iter_lines(member.head, whole=len(member.head) >= member.size), None)
        entry = claude.parse_line(first) if first is not None else None
        if entry is None or entry.get("type") != "session_meta":
            return None
        payload = entry.get("payload")
        if not isinstance(payload, dict) or not isinstance(payload.get("id"), str):
            return None
        if payload["id"].lower() != named.group("thread").lower():
            return None
        started = _utc(payload.get("timestamp"))
        when = _NAME_TIME.match(member.base_name)
        if started is None or when is None or not _name_agrees(when.group(1), started):
            return None
        return started

    def read(self, member: Member) -> Iterator[FileSession]:
        named = codex.NAME_RE.match(member.base_name)
        if named is None:
            raise ValueError("its name isn't a rollout's")
        if named.group("zst"):
            raise ValueError("a compressed rollout, which sessions doesn't read: "
                             "decompress it with zstd first")
        started = self._meta(member, named)
        if started is None:
            raise ValueError("its first line isn't the session_meta its name names")
        thread = named.group("thread").lower()
        role = rollout_name(thread, started, named.group("rollout"))
        yield FileSession(CODEX, thread, ((role, member),))


_OPENCODE_HEAD = (re.compile(rb'"info"\s*:\s*\{'), re.compile(rb'"id"\s*:\s*"ses_'),
                  re.compile(rb'"messages"\s*:'))


class OpenCodeExport:
    """`opencode export`'s JSON, stored as rows of the store's database."""

    name = "opencode-export"
    doc = "OpenCode sessions written by opencode export <id> (JSON)"

    def claims(self, member: Member) -> bool:
        head = member.head.lstrip()
        if not head.startswith(b"{"):
            return False
        if len(member.head) >= member.size:
            try:
                return valid_export(json.loads(member.head)) is None
            except ValueError:
                return False
        return all(pattern.search(head) for pattern in _OPENCODE_HEAD[:2])

    def read(self, member: Member) -> Iterator[OpenCodeSession]:
        with member.open() as fh:
            try:
                export = json.load(fh)
            except ValueError as exc:
                raise ValueError(f"isn't JSON: {exc}") from None
        why = valid_export(export)
        if why is not None:
            raise ValueError(why)
        yield OpenCodeSession(export)


def valid_export(export: Any) -> str | None:
    """Why `export` isn't an `opencode export` object, or None when it is one."""
    if not isinstance(export, dict) or not isinstance(export.get("info"), dict):
        return "it has no info object"
    info = export["info"]
    if not isinstance(info.get("id"), str) or not info["id"].startswith("ses_"):
        return "its info.id isn't an OpenCode session id"
    if not isinstance(info.get("time"), dict):
        return "its info has no time"
    if not isinstance(export.get("messages"), list):
        return "it has no messages list"
    return None


#: The built-in formats, in the order an upload asks them.
BUILT_IN = (ClaudeCode(), Codex(), OpenCodeExport(), CLAUDE_AI_EXPORT)

__all__ = ["BUILT_IN", "ClaudeCode", "Codex", "OpenCodeExport", "rollout_name",
           "valid_export", "SESSION_FILE", "AGENT_ID"]
