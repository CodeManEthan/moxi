"""Remind a Claude Code session once to register a long-lived background program."""

from __future__ import annotations

from collections.abc import Mapping
from hashlib import sha256
from pathlib import Path

from moxi import modules
from moxi.paths import Layout

NAME = "background-shell"
CALLS = {"claude": ("Bash", "PowerShell")}
MARKS = "background-shell-marks"


def on_for(env: Mapping[str, str]) -> bool:
    """Turn on the guard in sessions covered by its Claude Code call table."""
    return modules.load("turns", interface=15).ok


def judge(call):
    """Let the call run, with a line for the first marked background shell of the cycle."""
    if call.tool not in CALLS.get(call.harness, ()) or not call.session_id:
        return None
    flag = call.input.get("run_in_background")
    if flag is not True and not (isinstance(flag, str) and flag.strip().lower() == "true"):
        return None
    turns = modules.load("turns", interface=15).api
    if turns is None or "services" in turns.start_text_off(call.env):
        return None

    mark = _mark(call.session_id, call.env)
    if mark.exists():
        return None
    project = _project_key(call.cwd)
    mark.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        # Exclusive creation lets only one of several concurrent calls add the line.
        mark.touch(mode=0o600, exist_ok=False)
    except FileExistsError:
        return None

    option = f" --project {project}" if project else ""
    return turns.Allow(
        "If this should keep running after your session ends, register it: "
        f"moxi services add NAME{option} -- <command>. "
        "The person approves it before it is turned on."
    )


def _mark(session: str, env: Mapping[str, str]) -> Path:
    # The harness's session id is opaque and need not be a portable file name.
    name = sha256(session.encode()).hexdigest()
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
