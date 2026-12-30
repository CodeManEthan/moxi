"""Remind a Claude Code session once to register a long-lived background program."""

from __future__ import annotations

from collections.abc import Mapping
from hashlib import sha256
from pathlib import Path

from moxi import modules
from moxi.paths import Layout

from .listeners import is_background_shell

MARKS = "background-shell-marks"
# Hex characters of the session id's digest that name its mark: enough to tell one
# session's mark from another's, and short enough that a deep state folder on Windows
# keeps the mark's path under its 260-character limit.
MARK_NAME_CHARS = 16


def judge(call):
    """Offer the reminder until a background shell has run in this cycle."""
    if not call.session_id or not is_background_shell(call.harness, call.tool, call.input):
        return None
    turns = _reminder_turns(call.env)
    if turns is None or _mark(call.session_id, call.env).exists():
        return None

    project = _project_key(call.cwd)
    option = f" --project {project}" if project else ""
    return turns.Allow(
        "If this should keep running after your session ends, register it: "
        f"moxi services add NAME{option} -- <command>. "
        "The person approves it before it is turned on."
    )


def mark_reminded(session: str, env: Mapping[str, str]) -> None:
    """Mark the session after a background shell ran."""
    if _reminder_turns(env) is None:
        return
    mark = _mark(session, env)
    mark.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        mark.touch(mode=0o600, exist_ok=False)
    except FileExistsError:
        pass


def _reminder_turns(env: Mapping[str, str]):
    turns = modules.load("turns", interface=15).api
    if turns is None or "services" in turns.start_text_off(env):
        return None
    return turns


def _mark(session: str, env: Mapping[str, str]) -> Path:
    # The harness's session id is opaque and need not be a portable file name.
    name = sha256(session.encode()).hexdigest()[:MARK_NAME_CHARS]
    return Layout("services").state_dir(env) / MARKS / name


def _project_key(cwd: str | None) -> str | None:
    if not cwd:
        return None
    found = modules.load("projects", interface=1)
    if not found.ok or found.api is None:
        return None
    try:
        project = found.api.for_path(cwd)
    except found.api.Unreadable:
        return None
    return project.key if project is not None else None


def on_session_cycle(event) -> None:
    """Remove the mark at a clear, compaction or session end."""
    if event.harness != "claude" or not event.session_id:
        return
    if event.event == "gone" or event.source in ("clear", "compact"):
        _mark(event.session_id, event.env).unlink(missing_ok=True)
