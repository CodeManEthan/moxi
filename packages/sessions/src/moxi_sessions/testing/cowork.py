"""`CoworkAudit`: a Cowork `audit.jsonl` stream-json log written line by line, for tests.

    a = CoworkAudit(cowork_root)
    a.init()
    a.user("summarise the brief")
    call = a.assistant("reading it", tool_uses=[("Read", {"file_path": "/sessions/vm/mnt/outputs/brief.md"})])
    a.tool_result(call, "the brief")
    a.assistant("done")
    path = a.write()

By default, writes to `<cowork_root>/<org>/<user>/<local_dir>/audit.jsonl` (depth 3).
Pass `sub_path` (for example `("org-1", "user-1", "agent")`) to place the session folder
at another depth (such as depth 4 for `local_ditto_*`). Every line gets the next time on
the builder's clock (`start`, then `step` seconds apart) as `_audit_timestamp`, and user
tool-result lines also carry `timestamp` unless `timestamp=False`. Person prompt lines
carry `desktop_session_id` (Desktop's own id) rather than `session_id` (Claude's id),
as Claude Desktop writes them.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from moxi.files import atomic_write

from .claude import MODEL, START, usage as usage_block

#: Default CLI session id written in `system/init`.
SESSION = "0190b000-0000-7000-8000-00000000c001"
#: Default Desktop session folder name (`local_<id>`).
LOCAL_DIR = "local_0190b000-0000-7000-8000-00000000d001"
#: Default Desktop session id carried by person prompt lines.
DESKTOP_SESSION = "local_desktop_0001"
#: Default VM working directory written in `system/init`.
CWD = "/sessions/test-vm/mnt/outputs"


def _stamp(epoch: float) -> str:
    moment = datetime.fromtimestamp(epoch, timezone.utc)
    return moment.strftime("%Y-%m-%dT%H:%M:%S.") + f"{moment.microsecond // 1000:03d}Z"


class CoworkAudit:
    """Builder for a Cowork `local_*/audit.jsonl` stream-json log."""

    def __init__(self, root: str | Path, *, session_id: str = SESSION,
                 local_dir: str = LOCAL_DIR,
                 sub_path: tuple[str, ...] = ("org-1", "user-1"),
                 desktop_session_id: str = DESKTOP_SESSION,
                 cwd: str = CWD, version: str = "2.1.78", model: str = MODEL,
                 start: float = START, step: float = 1.0):
        self.root = Path(root)
        self.session_id = session_id
        self.local_dir = local_dir
        self.sub_path = tuple(sub_path)
        self.desktop_session_id = desktop_session_id
        self.cwd = cwd
        self.version = version
        self.model = model
        self._clock = start
        self._step = step
        self._seq = 0
        self._call_seq = 0
        self._msg_seq = 0
        self._lines: list[bytes] = []

    @property
    def session_dir(self) -> Path:
        return self.root.joinpath(*self.sub_path, self.local_dir)

    @property
    def path(self) -> Path:
        return self.session_dir / "audit.jsonl"

    def _tick(self, at: float | None = None) -> float:
        if at is not None:
            self._clock = at + self._step
            return at
        now = self._clock
        self._clock += self._step
        return now

    def _next_uuid(self, uuid: str | None) -> str:
        self._seq += 1
        return uuid if uuid is not None else f"audit-u-{self._seq:04d}"

    def _add(self, obj: dict[str, Any]) -> int:
        self._lines.append(
            json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n"
        )
        return len(self._lines)

    def raw(self, line: str | bytes) -> int:
        """Append one raw line verbatim (for malformed or custom line tests)."""
        data = line.encode("utf-8") if isinstance(line, str) else line
        if not data.endswith(b"\n"):
            data += b"\n"
        self._lines.append(data)
        return len(self._lines)

    def init(self, *, session_id: str | None = None, cwd: str | None = None,
             version: str | None = None, model: str | None = None,
             at: float | None = None, uuid: str | None = None) -> int:
        """Add a `system/init` line naming the CLI session id, cwd, version and model."""
        stamp = _stamp(self._tick(at))
        obj: dict[str, Any] = {
            "type": "system",
            "subtype": "init",
            "session_id": self.session_id if session_id is None else session_id,
            "cwd": self.cwd if cwd is None else cwd,
            "claude_code_version": self.version if version is None else version,
            "model": self.model if model is None else model,
            "uuid": self._next_uuid(uuid),
            "_audit_timestamp": stamp,
        }
        return self._add(obj)

    def user(self, text: str, *, uuid: str | None = None, at: float | None = None,
             timestamp: float | None = None, parent_tool_use_id: str | None = None,
             is_replay: bool = False, is_synthetic: bool = False,
             use_desktop_id: bool = True, as_blocks: bool = False) -> int:
        """Add a `user` text line. Person prompts carry Desktop's session id by default."""
        audit_at = _stamp(self._tick(at))
        content: Any = [{"type": "text", "text": text}] if as_blocks else text
        obj: dict[str, Any] = {
            "type": "user",
            "session_id": (self.desktop_session_id if use_desktop_id and parent_tool_use_id is None
                           else self.session_id),
            "parent_tool_use_id": parent_tool_use_id,
            "message": {"role": "user", "content": content},
            "uuid": self._next_uuid(uuid),
            "_audit_timestamp": audit_at,
        }
        if timestamp is not None:
            obj["timestamp"] = _stamp(timestamp)
        if is_replay:
            obj["isReplay"] = True
        if is_synthetic:
            obj["isSynthetic"] = True
        return self._add(obj)

    def assistant(self, text: str | None = None, *, thinking: str | None = None,
                  tool_uses: list[tuple[str, dict[str, Any]]] | None = None,
                  model: str | None = None, usage: dict[str, Any] | None = None,
                  message_id: str | None = None, uuid: str | None = None,
                  at: float | None = None,
                  parent_tool_use_id: str | None = None) -> list[str]:
        """Add an `assistant` line with any combination of thinking, text and tool_use
        blocks. Returns the list of generated `tool_use` call ids."""
        audit_at = _stamp(self._tick(at))
        self._msg_seq += 1
        blocks: list[dict[str, Any]] = []
        call_ids: list[str] = []
        if thinking is not None:
            blocks.append({"type": "thinking", "thinking": thinking, "signature": "sig"})
        if text is not None:
            blocks.append({"type": "text", "text": text})
        for name, tool_input in tool_uses or ():
            self._call_seq += 1
            cid = f"toolu_audit_{self._call_seq:04d}"
            call_ids.append(cid)
            blocks.append({"type": "tool_use", "id": cid, "name": name, "input": tool_input})
        msg: dict[str, Any] = {
            "id": message_id or f"msg_audit_{self._msg_seq:04d}",
            "type": "message",
            "role": "assistant",
            "model": self.model if model is None else model,
            "content": blocks,
            "usage": usage_block(output=20) if usage is None else usage,
        }
        obj: dict[str, Any] = {
            "type": "assistant",
            "session_id": self.session_id,
            "parent_tool_use_id": parent_tool_use_id,
            "message": msg,
            "uuid": self._next_uuid(uuid),
            "_audit_timestamp": audit_at,
        }
        self._add(obj)
        return call_ids

    def tool_result(self, call_id: str, content: str, *, is_error: bool = False,
                    uuid: str | None = None, at: float | None = None,
                    parent_tool_use_id: str | None = None,
                    tool_use_result: dict[str, Any] | None = None) -> int:
        """Add a `user` line carrying a `tool_result` block, and `tool_use_result` when
        given (a subagent's call has `{"agentId": ..., "status": "completed", ...}`)."""
        ts = self._tick(at)
        stamp = _stamp(ts)
        obj: dict[str, Any] = {
            "type": "user",
            "session_id": self.session_id,
            "parent_tool_use_id": parent_tool_use_id,
            "timestamp": stamp,
            "message": {
                "role": "user",
                "content": [{
                    "type": "tool_result",
                    "tool_use_id": call_id,
                    "content": content,
                    "is_error": is_error,
                }],
            },
            "uuid": self._next_uuid(uuid),
            "_audit_timestamp": stamp,
        }
        if tool_use_result is not None:
            obj["tool_use_result"] = tool_use_result
        return self._add(obj)

    def ignored(self, kind: str, *, subtype: str | None = None,
                at: float | None = None, uuid: str | None = None) -> int:
        """Add an ignored stream-json line (`rate_limit_event`, `result`, `tool_use_summary`,
        `system/status`, `system/api_retry`, `system/permission_request`, etc.)."""
        stamp = _stamp(self._tick(at))
        obj: dict[str, Any] = {
            "type": kind,
            "session_id": self.session_id,
            "uuid": self._next_uuid(uuid),
            "_audit_timestamp": stamp,
        }
        if subtype is not None:
            obj["subtype"] = subtype
        return self._add(obj)

    def write(self) -> Path:
        """Write the audit log atomically and return its path."""
        self.session_dir.mkdir(parents=True, exist_ok=True)
        atomic_write(self.path, b"".join(self._lines))
        return self.path


__all__ = ["CoworkAudit", "SESSION", "LOCAL_DIR", "DESKTOP_SESSION", "CWD"]
