"""Grok Build's ACP profile (`grok agent --no-leader stdio`), on standard ACP alone.

Grok sends no `agentInfo`, so the host knows it by the sign-in method it always offers.
It asks over ACP only for some calls: a read, a read-only shell command and a call the
person's own rules allow run with no permission request, so no guard can judge them here
(`guard_reach`). It takes its permission mode from its own config and from Claude Code's
settings files, and shows it nowhere over ACP, so `off_posture` reads those files before
a launch.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Iterable, Iterator, Mapping
from pathlib import Path
from typing import TYPE_CHECKING

from .profiles import GuardReach, Profile

if TYPE_CHECKING:
    from moxi_turns.guards import On

#: The `defaultMode` values that change what Grok asks about: each lets some calls run,
#: or refuses them, with no question to the person.
OFF_MODES = ("acceptEdits", "auto", "bypassPermissions", "dontAsk", "plan")
#: Claude Code's managed settings file, by `sys.platform`, where Grok reads it.
MANAGED = {
    "darwin": "/Library/Application Support/ClaudeCode/managed-settings.json",
    "linux": "/etc/claude-code/managed-settings.json",
}
SETTINGS = ("settings.json", "settings.local.json")

NOTE = ("over ACP the guards judge only the calls Grok asks permission for: a read, a "
        "read-only shell command and a call your own rules allow run unjudged, in a "
        "subagent too")


def _home_dir(env: Mapping[str, str]) -> Path:
    named = env.get("USERPROFILE" if os.name == "nt" else "HOME")
    return Path(named) if named else Path.home()


def _project_dirs(cwd: Path) -> list[Path]:
    """`cwd` and each folder above it up to the git repository's root; `cwd` alone
    outside a repository."""
    for depth, parent_dir in enumerate((cwd, *cwd.parents)):
        if (parent_dir / ".git").exists():
            return [cwd, *cwd.parents][:depth + 1]
    return [cwd]


def settings_files(cwd: str, env: Mapping[str, str]) -> Iterator[Path]:
    """Every Claude Code settings file Grok may take a permission mode from in a session
    started in `cwd`, the person's own first. Grok does not follow `CLAUDE_CONFIG_DIR`."""
    managed = MANAGED.get(sys.platform)
    if managed is not None:
        yield Path(managed)
    seen = set()
    for base_dir in (_home_dir(env), *_project_dirs(Path(os.path.abspath(cwd)))):
        if base_dir in seen:
            continue
        seen.add(base_dir)
        for name in SETTINGS:
            yield base_dir / ".claude" / name


def _default_mode(path: Path) -> str | None:
    """The `defaultMode` Grok reads from one settings file: under `permissions`, else at
    the top level. None where there is none, or the file does not read."""
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    permissions = data.get("permissions")
    if isinstance(permissions, dict) and "defaultMode" in permissions:
        mode = permissions["defaultMode"]
    else:
        mode = data.get("defaultMode")
    return mode if isinstance(mode, str) else None


def off_posture(cwd: str, env: Mapping[str, str]) -> str | None:
    """Why a launch in `cwd` is off the default posture: the first settings file that
    gives Grok another permission mode, and the mode. None when none does."""
    for path in settings_files(cwd, env):
        mode = _default_mode(path)
        if mode in OFF_MODES:
            return (f"{path} sets defaultMode {mode!r}, which Grok takes as its own "
                    "permission mode")
    return None


def guard_reach(on: Iterable[On]) -> GuardReach:
    """What the guards that are on can judge of Grok's calls over ACP.

    A guard with an entry for Grok or for ACP is refused where calls it covers would run
    unjudged: every call-step guard, since some calls never ask; an ask-step guard
    matched by Grok's tool names, which a request does not give in standard ACP; and one
    for subagents only, since a subagent's request carries the parent's session id. A
    guard with neither entry judges nothing on Grok, and is named as idle."""
    missed, idle = [], []
    for one in on:
        guard = one.guard
        by_kind = bool(guard.patterns("acp"))
        if not by_kind and not guard.patterns("grok"):
            idle.append(one.id)
        elif guard.step != "ask":
            missed.append(f"{one.id} (a read, a read-only shell command or a call your own "
                          "rules allow runs without asking, so it would not be judged)")
        elif not by_kind:
            missed.append(f"{one.id} (it matches Grok's tool names, which a permission "
                          "request over ACP does not give)")
        elif guard.who == "agents":
            missed.append(f"{one.id} (it covers subagents, and a subagent's request looks "
                          "like the main session's)")
    refuse = None
    if missed:
        refuse = ("these guards are on and would miss calls Grok makes over ACP: "
                  + "; ".join(missed)
                  + "; turn them off, or launch Grok with another target")
    return GuardReach(note=NOTE, refuse=refuse, idle=tuple(idle))


PROFILE = Profile(
    name="grok",
    title="Grok Build",
    command=lambda _settings, _env: ("grok", "agent", "--no-leader", "stdio"),
    tested="1.0.92",
    version_cmd=("grok", "--version"),
    auth_method="grok.com",
    sign_in_with="run `grok` and sign in there, or set XAI_API_KEY",
    spawn_env={"GROK_DISABLE_AUTOUPDATER": "1"},
    instructions="first-prompt",
    start_context="first-prompt",
    self_start=True,
    idle_method="_x.ai/session_notification",
    idle_signal="turn_completed",
    # Its last update comes before a prompt's response, and work it begins by itself can
    # start within a tenth of a second of one.
    late_grace_ms=0,
    # A background shell is never reported, and a subagent's end is not.
    agents=("shell", "subagent"),
    guard_reach=guard_reach,
    off_posture=off_posture,
    doctor_notes={
        "sandbox": "Grok applies the sandbox your own Grok config or GROK_SANDBOX names; "
                   "it has no OS sandbox on Windows",
        "terms": "xAI's terms of service could not be read when this profile was written; "
                 "its docs offer ACP for running Grok Build in other apps",
    },
)


__all__ = ["OFF_MODES", "PROFILE", "guard_reach", "off_posture", "settings_files"]
