"""An OpenCode identity's session record: the roster's session file
(`opencode_roster.session_path`), one JSON object per identity.

The OpenCode adapter writes it: the session id once the session is found, the launch
that found it, the launch's chosen model and its status lines. `moxi comms explain`
(`cli._wrapper_status`) reads the status lines, what a launch said while its window
covered its terminal.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import moxi_turns
from moxi import files as moxi_files

#: The default agent's model, as turns' OpenCode host names it: its one home.
default_agent_model = moxi_turns.opencode.default_agent_model

#: Status lines the session file keeps, newest last.
STATUS_KEEP = 20

#: What one read of the session file found: no session, a session id, or a file that
#: exists but could not be read as one. Only `NONE` is evidence that a session the
#: launch then creates is new.
NONE, RECORDED, UNREADABLE = "none", "recorded", "unreadable"


def read_record(path: Path) -> dict:
    """The record at `path`, or an empty one when it is missing or unreadable."""
    try:
        record = json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return {}
    return record if isinstance(record, dict) else {}


def write_record(path: Path, record: dict) -> None:
    """Whole file, atomic replace, 0600 in a 0700 directory."""
    path = Path(path)
    moxi_files.private_dir(path.parent)
    moxi_files.atomic_write(path, json.dumps(record), mode=0o600)


def read_outcome(path: Path) -> tuple:
    """(NONE | RECORDED | UNREADABLE, the session id or None). `read_record` folds an
    unreadable file into an empty one; this read keeps them apart."""
    try:
        text = Path(path).read_text()
    except FileNotFoundError:
        return NONE, None
    except OSError:
        return UNREADABLE, None
    try:
        record = json.loads(text)
    except ValueError:
        return UNREADABLE, None
    if not isinstance(record, dict):
        return UNREADABLE, None
    session_id = record.get("session_id")
    if session_id is None or session_id == "":
        return NONE, None
    if not isinstance(session_id, str):
        return UNREADABLE, None
    return RECORDED, session_id


def update_record(path: Path, *, remove=(), **fields) -> dict:
    """Take the keys in `remove` out of the record at `path`, set `fields`, stamp
    `updated_at`, and write it whole."""
    record = {k: v for k, v in read_record(path).items() if k not in remove}
    record.update(fields)
    record["updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    write_record(path, record)
    return record


def status_lines(path: Path) -> list:
    """The identity's status lines, oldest first: `[{"at": ..., "text": ...}]`."""
    lines = read_record(path).get("status")
    return lines if isinstance(lines, list) else []


def add_status(path: Path, text: str) -> None:
    """Append one status line, keeping the newest `STATUS_KEEP`."""
    lines = status_lines(path)
    lines.append({"at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                  "text": text})
    update_record(path, status=lines[-STATUS_KEEP:])


__all__ = [
    "NONE",
    "RECORDED",
    "STATUS_KEEP",
    "UNREADABLE",
    "add_status",
    "default_agent_model",
    "read_outcome",
    "read_record",
    "status_lines",
    "update_record",
    "write_record",
]
