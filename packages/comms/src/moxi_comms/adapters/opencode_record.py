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

from moxi import files as moxi_files

#: Status lines the session file keeps, newest last.
STATUS_KEEP = 20

#: What one read of the session file found: no session, a session id, or a file that
#: exists but could not be read as one. Only `NONE` is evidence that a session the
#: launch then creates is new.
NONE, RECORDED, UNREADABLE = "none", "recorded", "unreadable"

#: OpenCode's built-in agents: whether each is a primary agent a prompt with no agent
#: can run on (1.18.34, `agent/agent.ts`).
BUILTIN_AGENTS = {"build": "primary", "plan": "primary", "general": "subagent",
                  "explore": "subagent", "compaction": "hidden", "title": "hidden",
                  "summary": "hidden"}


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


def default_agent_model(config) -> dict | None:
    """`{"agent": name, "model": "provider/model" or None}` for the agent OpenCode runs
    a prompt that names none on, from the merged config `opencode debug config`
    prints, or None when comms cannot name it from that config.

    `default_agent` when the config sets it; else `build`, unless the config disables,
    hides, renames or demotes it. In any other case OpenCode takes the first visible
    primary agent of a list the config does not print, so this answers None."""
    if not isinstance(config, dict):
        return None
    agents = config.get("agent") if isinstance(config.get("agent"), dict) else {}
    modes = config.get("mode") if isinstance(config.get("mode"), dict) else {}

    def entry(name):
        a, m = agents.get(name, {}), modes.get(name)
        if not isinstance(a, dict) or (m is not None and not isinstance(m, dict)):
            return None
        merged = dict(a)
        if m is not None:
            merged.update(m)
            merged["mode"] = "primary"
        return merged

    def usable(name, merged) -> bool:
        if merged is None:
            return False
        if merged.get("disable") is True or merged.get("hidden") is True:
            return False
        if merged.get("name") not in (None, name):
            return False
        mode = merged.get("mode")
        if mode is None:
            if name not in agents and name not in modes:
                return BUILTIN_AGENTS.get(name) == "primary"
            mode = {"primary": "primary"}.get(BUILTIN_AGENTS.get(name), "all")
        return mode in ("primary", "all")

    default = config.get("default_agent")
    name = default if default is not None else "build"
    if not isinstance(name, str) or not name:
        return None
    merged = entry(name)
    if not usable(name, merged):
        return None
    model = merged.get("model")
    if model is not None and (not isinstance(model, str) or "/" not in model):
        return None
    return {"agent": name, "model": model}


def update_record(path: Path, **fields) -> dict:
    """Set `fields` in the record at `path`, stamp `updated_at`, and write it whole."""
    record = read_record(path)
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
    "BUILTIN_AGENTS",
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
