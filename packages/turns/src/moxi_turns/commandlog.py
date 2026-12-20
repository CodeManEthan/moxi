"""The command record: what Claude's endpoint took and how each command settled.

Claude's endpoint writes one line when it takes a session command (`clear`, `exit`,
`compact`) to hand the runner, and one line when that command settles, with the result.
A command with a `taken` line and no `settled` line was received and never settled: it
did not run, or the endpoint's process died before it settled. An endpoint that ends
settles its open commands `failed` with its reason, and they get their `settled` line.
A command the core accepted that settled before the endpoint handed it to the runner (it
expired in the core's queue, or the endpoint ended first) has a `settled` line alone,
marked `"taken": false`, in the file of the session current at its settle.

The lines go to `commands/<session id>.jsonl` under turns' state directory, one file
per session: the session the command was taken in (a `clear`'s settled line goes to the
same file as its taken line, and names the new session's id in its result). Each line is
one JSON object:

    {"at": 1765250000.123, "line": "taken", "request": "<request id>",
     "command": "clear", "stop_shells": false, "session": "<session id>"}
    {"at": 1765250001.456, "line": "settled", "request": "<request id>",
     "command": "clear", "stop_shells": false, "session": "<session id>",
     "result": {"kind": "ran", "new_session_id": "<new id>"}}

`at` is epoch seconds; `result` is the result's wire form (`ran`, `passed`, `failed` with
its `reason`, `refused` with its `reason`).

The record stays bounded: each file keeps its newest `KEEP_LINES` lines, and each write
first removes the session files (and their locks) not written for `KEEP_DAYS` days. A
write that fails costs a log line, never the command. Nothing in turns reads the record.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

log = logging.getLogger("moxi.turns.commandlog")

#: The store's name in `STORES`, and its folder under turns' state directory.
STORE = "commands"
DIR = "commands"
#: The newest lines each session's file keeps.
KEEP_LINES = 500
#: A session file not written for this many days is removed at the next write.
KEEP_DAYS = 14
#: The file name of a command taken before the endpoint knew its session.
NO_SESSION = "no-session"

_SAFE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")


def store_dir(env=None) -> Path:
    """`STATE/turns/commands`."""
    from moxi.paths import Layout

    from .config import MODULE

    return Layout(MODULE).state_dir(env) / DIR


def file_name(session_id: str | None) -> str:
    """The file a session's lines go to: its id when that is a plain file name (a
    Claude Code session id is), else a digest of it; `no-session.jsonl` without one."""
    if not session_id:
        return f"{NO_SESSION}.jsonl"
    if _SAFE_NAME.fullmatch(session_id) and session_id != NO_SESSION:
        return f"{session_id}.jsonl"
    return f"id-{hashlib.sha256(session_id.encode()).hexdigest()[:32]}.jsonl"


def _result_wire(result: Any) -> dict[str, Any]:
    to_wire = getattr(result, "to_wire", None)
    if callable(to_wire):
        return to_wire()
    return {"kind": "unknown", "text": str(result)}


class CommandLog:
    """One endpoint's writer of the command record.

    `taken` remembers which session's file each taken command went to, so its `settled`
    line goes to the same file. A settle for a command this writer never took is written
    alone, marked `"taken": false`, to the file of the session `settled` is given. Neither
    call raises."""

    def __init__(self, records_dir: str | os.PathLike | None = None, *,
                 now: Callable[[], float] = time.time):
        self.records_dir = store_dir() if records_dir is None else Path(records_dir)
        self.now = now
        self._open: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()

    def taken(self, request, session_id: str | None) -> None:
        """The endpoint took `request` (a `CommandRequest`) in session `session_id`."""
        head = {"request": request.id, "command": request.name,
                "stop_shells": bool(request.stop_shells), "session": session_id}
        with self._lock:
            self._open[request.id] = head
        self._write(head, {"line": "taken"})

    def settled(self, request, result, session_id: str | None = None) -> None:
        """`request` settled with `result` (a `Ran`, `Passed`, `Failed` or `Refused`).
        `session_id` is the session current at the settle: the file of a command never
        taken."""
        with self._lock:
            head = self._open.pop(request.id, None)
        tail: dict[str, Any] = {"line": "settled", "result": _result_wire(result)}
        if head is None:
            head = {"request": request.id, "command": request.name,
                    "stop_shells": bool(request.stop_shells), "session": session_id}
            tail["taken"] = False
        self._write(head, tail)

    def _write(self, head: dict[str, Any], tail: dict[str, Any]) -> None:
        now = self.now()
        record = {"at": round(now, 3), "line": tail["line"], **head}
        if "taken" in tail:
            record["taken"] = tail["taken"]
        if "result" in tail:
            record["result"] = tail["result"]
        try:
            append(self.records_dir, head["session"], record, now=now)
        except (OSError, ValueError) as exc:
            log.warning("the command record of /%s (%s) could not be written: %s",
                        head["command"], head["request"], exc)


def append(records_dir: Path, session_id: str | None, record: dict[str, Any], *,
           now: float | None = None) -> Path:
    """Append `record` to the session's file under `records_dir`, keeping its newest
    `KEEP_LINES` lines, after removing the files older than `KEEP_DAYS` days. Returns
    the file's path."""
    from moxi import files

    now = time.time() if now is None else now
    records_dir = files.private_dir(records_dir)
    remove_old(records_dir, now=now)
    path = records_dir / file_name(session_id)
    line = json.dumps(record, separators=(",", ":"), ensure_ascii=False).encode() + b"\n"

    def add(old: bytes | None) -> bytes:
        lines = [] if old is None else [x + b"\n" for x in old.split(b"\n") if x]
        lines.append(line)
        return b"".join(lines[-KEEP_LINES:])

    files.update(path, add)
    return path


def remove_old(records_dir: Path, *, now: float | None = None) -> list[str]:
    """Remove the session files (and their lock files) under `records_dir` not written
    for `KEEP_DAYS` days. Returns the names removed."""
    now = time.time() if now is None else now
    cutoff = now - KEEP_DAYS * 86400
    gone: list[str] = []
    try:
        entries = list(os.scandir(records_dir))
    except FileNotFoundError:
        return gone
    for entry in entries:
        if not entry.name.endswith((".jsonl", ".jsonl.lock")):
            continue
        try:
            if not entry.is_file(follow_symlinks=False) \
                    or entry.stat(follow_symlinks=False).st_mtime >= cutoff:
                continue
            os.remove(entry.path)
        except FileNotFoundError:
            continue
        except OSError as exc:
            log.warning("an old command record %s could not be removed: %s", entry.path,
                        exc)
            continue
        gone.append(entry.name)
    return gone


__all__ = ["STORE", "DIR", "KEEP_LINES", "KEEP_DAYS", "NO_SESSION", "CommandLog",
           "store_dir", "file_name", "append", "remove_old"]
