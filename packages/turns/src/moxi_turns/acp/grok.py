"""Grok Build's ACP profile (`grok agent --no-leader stdio`), on standard ACP alone.

Grok sends no `agentInfo`, so the host knows it by the `x.ai/` extensions its capabilities
name (`is_grok`). It asks over ACP only for some calls: a read, a read-only shell command
and a call the person's own rules allow run with no permission request, so no guard can
judge them here (`guard_reach`). It takes its permission mode from its own `config.toml` and
from Claude Code's settings files when a session opens, and shows it nowhere over ACP, so
`off_posture` reads those files before each one.
"""

from __future__ import annotations

import json
import os
import sys
import tomllib
from collections.abc import Iterable, Iterator, Mapping
from pathlib import Path
from typing import TYPE_CHECKING

from moxi_turns.guards.run import glob_regex

from .profiles import GuardReach, Profile

if TYPE_CHECKING:
    from moxi_turns.guards import On

#: The `defaultMode` values that change what Grok asks about: each lets some calls run,
#: or refuses them, with no question to the person.
OFF_MODES = ("acceptEdits", "auto", "bypassPermissions", "dontAsk", "plan")
#: The `[ui] permission_mode` values of Grok's own `config.toml` that let calls run unasked:
#: `auto` lets a file edit through and judges a shell command by itself. Grok matches them
#: by letter case, and asks under any other value.
OWN_OFF_MODES = ("always-approve", "auto")
#: The ACP kinds of the calls Grok asks about: a file edit, a shell command, a web fetch, and
#: an MCP tool's call or a subagent's start.
ASKED_KINDS = frozenset({"edit", "execute", "fetch", "other"})
#: The kinds of call each `defaultMode` lets run unasked. `dontAsk` refuses what it doesn't
#: allow and `plan` changes nothing over ACP, so neither hides a call from a guard.
MODE_KINDS = {"acceptEdits": frozenset({"edit"}), "auto": ASKED_KINDS,
              "bypassPermissions": ASKED_KINDS}
#: The kinds of call an allow rule lets run unasked, by the tool it names, in each of the
#: two forms Grok reads. Other names change nothing: Grok never asks about a read or a
#: search, and skips a tool it doesn't know.
RULE_KINDS = {"*": ASKED_KINDS, "Bash": frozenset({"execute"}), "Edit": frozenset({"edit"}),
              "MCPTool": frozenset({"other"}), "WebFetch": frozenset({"fetch"}),
              "Write": frozenset({"edit"})}
TABLE_RULE_KINDS = {"any": ASKED_KINDS, "bash": frozenset({"execute"}),
                    "edit": frozenset({"edit"}), "mcp": frozenset({"other"}),
                    "webfetch": frozenset({"fetch"})}
#: Claude Code's managed settings file, by `sys.platform`, where Grok reads it.
MANAGED = {
    "darwin": "/Library/Application Support/ClaudeCode/managed-settings.json",
    "linux": "/etc/claude-code/managed-settings.json",
}
SETTINGS = ("settings.json", "settings.local.json")

NEVER_ASKED = ("a read, a read-only shell command and a call an earlier \"always allow\" "
               "answer covers run unjudged, in a subagent too")
NOTE = f"over ACP the guards judge only the calls Grok asks permission for: {NEVER_ASKED}"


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


def own_config(env: Mapping[str, str]) -> Path:
    """The person's own Grok `config.toml`: under `GROK_HOME`, else in the home folder."""
    named = env.get("GROK_HOME")
    return (Path(named) if named else _home_dir(env) / ".grok") / "config.toml"


def config_files(cwd: str, env: Mapping[str, str]) -> list[Path]:
    """Every `config.toml` Grok takes permission rules from in a session started in `cwd`,
    the person's own first."""
    project = [base_dir / ".grok" / "config.toml"
               for base_dir in _project_dirs(Path(os.path.abspath(cwd)))]
    return list(dict.fromkeys((own_config(env), *project)))


def _settings(path: Path) -> dict:
    """One Claude Code settings file's table; empty where there is none or it does not
    read, as Grok takes such a file."""
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _config(path: Path) -> dict | None:
    """One `config.toml`'s table: empty where there is no file, None where it does not read
    here. Grok's own reader takes forms this one refuses, so None says nothing about it."""
    try:
        return tomllib.loads(path.read_text(encoding="utf-8-sig"))
    except (FileNotFoundError, NotADirectoryError):
        return {}
    except (OSError, ValueError):
        return None


def _table(data: Mapping, name: str) -> Mapping:
    found = data.get(name)
    return found if isinstance(found, dict) else {}


def _default_mode(path: Path) -> str | None:
    """The `defaultMode` Grok reads from one settings file: under `permissions`, else at
    the top level. None where there is none."""
    data = _settings(path)
    permissions = _table(data, "permissions")
    mode = permissions.get("defaultMode", data.get("defaultMode"))
    return mode if isinstance(mode, str) else None


def _own_mode(env: Mapping[str, str]) -> str | None:
    """The `[ui] permission_mode` of the person's own `config.toml`, or None."""
    mode = _table(_config(own_config(env)) or {}, "ui").get("permission_mode")
    return mode if isinstance(mode, str) else None


def off_posture(cwd: str, env: Mapping[str, str]) -> str | None:
    """Why a session in `cwd` is off the default posture: the first file that gives Grok
    another permission mode, and the mode, or the person's own `config.toml` where it
    can't be read. None when every file leaves Grok asking."""
    for path in settings_files(cwd, env):
        mode = _default_mode(path)
        if mode in OFF_MODES:
            return (f"{path} sets defaultMode {mode!r}, which Grok takes as its own "
                    "permission mode")
    path = own_config(env)
    if _config(path) is None:
        return f"{path} could not be read, so the permission mode it sets is not known"
    mode = _own_mode(env)
    if mode in OWN_OFF_MODES:
        return f"{path} sets permission_mode {mode!r} under [ui]"
    return None


def _rule_kinds(rule: object) -> frozenset[str]:
    """The kinds of call one compact allow rule (`Bash(git *)`) lets run unasked."""
    if not isinstance(rule, str):
        return frozenset()
    name = rule.partition("(")[0].strip()
    return RULE_KINDS.get("MCPTool" if name.startswith("mcp__") else name, frozenset())


def _allows(cwd: str, env: Mapping[str, str]) -> Iterator[tuple[frozenset[str], str]]:
    """Each allow rule Grok reads for a session in `cwd`: the kinds of call it lets run
    unasked, and the file and the rule in words."""
    for path in settings_files(cwd, env):
        allow = _table(_settings(path), "permissions").get("allow")
        for rule in allow if isinstance(allow, list) else ():
            yield _rule_kinds(rule), f"{path} allows {rule}"
    for path in config_files(cwd, env):
        permission = _table(_config(path) or {}, "permission")
        allow, rules = permission.get("allow"), permission.get("rules")
        for rule in allow if isinstance(allow, list) else ():
            yield _rule_kinds(rule), f"{path} allows {rule}"
        for rule in rules if isinstance(rules, list) else ():
            if isinstance(rule, dict) and rule.get("action") == "allow":
                tool = rule.get("tool", "any")
                kinds = TABLE_RULE_KINDS.get(tool) if isinstance(tool, str) else None
                yield kinds or frozenset(), f"{path} has an allow rule for {tool}"


def _unasked(cwd: str, env: Mapping[str, str]) -> Iterator[tuple[frozenset[str], str]]:
    """Each setting of the person's that lets calls run unasked in a session in `cwd`: the
    kinds of call, and the file with its mode or rule in words."""
    for path in settings_files(cwd, env):
        mode = _default_mode(path)
        yield MODE_KINDS.get(mode, frozenset()), f"{path} sets defaultMode {mode!r}"
    mode = _own_mode(env)
    if mode in OWN_OFF_MODES:
        yield ASKED_KINDS, f"{own_config(env)} sets permission_mode {mode!r}"
    yield from _allows(cwd, env)


def guard_reach(on: Iterable[On], cwd: str, env: Mapping[str, str]) -> GuardReach:
    """What the guards that are on can judge of Grok's calls in a session in `cwd`.

    A request gives a call's ACP kind and no tool name, and a subagent's carries the
    parent's session id, so a guard with no `acp` entry and one for subagents only judge
    nothing, and a call-step guard misses the calls Grok never asks about. Those refuse
    nothing: they are `said`. A guard whose calls run unasked by a mode or an allow rule of
    the person's own is refused, with the guard and the setting named."""
    unasked = [(kinds, why) for kinds, why in _unasked(cwd, env) if kinds]
    no_entry, agents_only, partly, missed = [], [], [], []
    for one in on:
        patterns = [glob_regex(p) for p in one.guard.patterns("acp")]
        if not patterns:
            no_entry.append(one.id)
            continue
        if one.guard.who == "agents":
            agents_only.append(one.id)
            continue
        if one.guard.step != "ask":
            partly.append(one.id)
        why = next((why for kinds, why in unasked
                    if any(p.fullmatch(kind) for p in patterns for kind in kinds)), None)
        if why is not None:
            missed.append(f"{one.id} ({why})")
    said = [f"{', '.join(ids)} ({why})" for ids, why in (
        (partly, "judging only the calls Grok asks about: " + NEVER_ASKED),
        (no_entry, "judging nothing: a permission request gives a call's kind and no tool "
                   "name, and there is no acp entry to match it"),
        (agents_only, "judging nothing: a subagent's request looks like the main session's"),
    ) if ids]
    if partly or missed:
        said += [f"{path} could not be read, so a rule or mode there that keeps more calls "
                 "from them is not known"
                 for path in config_files(cwd, env) if _config(path) is None]
    refuse = None
    if missed:
        refuse = ("these guards are on, and a setting of yours lets calls they cover run on "
                  "Grok Build without asking, so they would not be judged: "
                  + "; ".join(missed) + "; change that setting, or turn the guard off")
    return GuardReach(note=NOTE, refuse=refuse,
                      said="guards that miss calls on Grok Build over ACP: "
                      + "; ".join(said) if said else None)


def is_grok(initialized: Mapping[str, object]) -> bool:
    """Whether an `initialize` answer is Grok Build's: its capabilities name `x.ai/`
    extensions. It offers other sign-in methods in each sign-in setup, so none is a mark."""
    meta = _table(_table(initialized, "agentCapabilities"), "_meta")
    return any(str(name).startswith("x.ai/") for name in meta)


PROFILE = Profile(
    name="grok",
    title="Grok Build",
    command=lambda _settings, _env: ("grok", "agent", "--no-leader", "stdio"),
    tested="1.0.92",
    version_cmd=("grok", "--version"),
    is_agent=is_grok,
    sign_in_with="run `grok` and sign in there",
    key_env=("XAI_API_KEY", "GROK_CODE_XAI_API_KEY"),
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


__all__ = ["OFF_MODES", "OWN_OFF_MODES", "PROFILE", "config_files", "guard_reach", "is_grok",
           "off_posture", "own_config", "settings_files"]
