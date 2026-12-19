"""The Antigravity profile: `agy acp`, the ACP server built into the Antigravity CLI.

Read on agy 1.6.0. Each tool call carries the harness's own tool name in `name` and the
tool's own input in `rawInput`. A call is asked about by the session's mode (`ASKS`) and by
the person's permission rules; turns has no point before a call, so its guards judge only
the calls Antigravity asks about. `guard_gaps` names each guard that is on and covers an
ask the person's mode or settings disabled, and the host refuses such a launch. Calls no
mode asks about are disclosed instead.

Moxi gives Antigravity no start context and no per-prompt context: the one channel Google
names for a client's instructions is a private field, which turns doesn't send.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterable, Mapping
from pathlib import Path

from .profiles import Profile

#: Antigravity's tools, as its calls name them, each with the ACP kind it carries.
TOOLS = {
    "ask_question": "other",
    "call_mcp_tool": "execute",
    "define_subagent": "other",
    "edit_file": "edit",
    "invoke_subagent": "other",
    "manage_subagents": "other",
    "manage_task": "execute",
    "read_file": "read",
    "run_command": "execute",
    "run_workflow": "execute",
    "schedule": "other",
    "search_web": "read",
    "send_message": "other",
    "swarm": "other",
    "update_steps": "other",
    "write_file": "edit",
}
#: The mode a launch that names none runs in: shell commands, file writes and MCP calls ask.
DEFAULT_MODE = "default"
_DEFAULT_ASKS = frozenset(
    {"call_mcp_tool", "edit_file", "run_command", "run_workflow", "write_file"})
#: The tools each mode asks about. A mode not named here is read as asking about none.
ASKS = {
    "accept-edits": frozenset({"call_mcp_tool", "run_command", "run_workflow"}),
    "default": _DEFAULT_ASKS,
    "plan": _DEFAULT_ASKS,
}
#: The tools each kind of permission rule covers (`command(git status)`, `mcp(a/b)`).
RULE_TOOLS = {
    "command": ("run_command",),
    "edit_file": ("edit_file",),
    "mcp": ("call_mcp_tool",),
    "unsandboxed": ("run_command",),
    "write_file": ("edit_file", "write_file"),
}
#: The person's files that hold permission rules, under the home folder.
RULE_FILES = (".gemini/antigravity-cli/settings.json", ".gemini/config/config.json")
#: The `toolPermission` setting that approves every call.
ALWAYS_PROCEED = "always-proceed"
PROCEED_IN_SANDBOX = "proceed-in-sandbox"

GUARD_NOTICE = (
    "Antigravity guards do not see text sent to a running shell through manage_task "
    "send_input; calls to define_subagent, invoke_subagent, manage_subagents, manage_task, "
    "read_file, schedule, search_web, send_message, swarm or update_steps; or the script "
    "inside run_workflow."
)


def command(_settings: Mapping[str, object], _env: Mapping[str, str]) -> tuple[str, ...]:
    return ("agy", "acp")


def tool_name(call: Mapping[str, object]) -> str | None:
    name = call.get("name")
    return name if isinstance(name, str) else None


def tool_input(tool: str, given: Mapping[str, object]) -> Mapping[str, object]:
    """A call's input with the field names Moxi's guards read added: `command` for a shell
    call; `file_path` and `content`, the text it puts in the file, for a write or an edit."""
    out = dict(given)
    if tool == "run_command" and "CommandLine" in given:
        out["command"] = given["CommandLine"]
    if tool in ("edit_file", "write_file"):
        if "Path" in given:
            out["file_path"] = given["Path"]
        edits = given.get("Edits")
        if "Content" in given:
            out["content"] = given["Content"]
        elif isinstance(edits, list):
            out["content"] = "\n".join(
                one["Replacement"] for one in edits
                if isinstance(one, Mapping) and isinstance(one.get("Replacement"), str))
        elif "Replacement" in given:
            out["content"] = given["Replacement"]
    return out


def call_agent(call: Mapping[str, object]) -> str | None:
    """The subagent a call belongs to, or None for the main agent: a subagent's call comes
    under its parent's session, its id written `<subagent's id>:<call id>`."""
    call_id = call.get("toolCallId")
    if not isinstance(call_id, str):
        return None
    child, colon, rest = call_id.partition(":")
    return child if colon and child and rest else None


def _home(env: Mapping[str, str]) -> Path:
    named = env.get("USERPROFILE" if os.name == "nt" else "HOME")
    return Path(named) if named else Path.home()


def unasked(env: Mapping[str, str]) -> dict[str, str]:
    """The tools the person's own settings let run without an ask, each with why. A file
    that can't be read as settings counts against every tool a rule can cover."""
    reasons: dict[str, list[str]] = {}

    def add(tool: str, why: str) -> None:
        if why not in reasons.setdefault(tool, []):
            reasons[tool].append(why)

    for name in RULE_FILES:
        path = _home(env) / name
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            continue
        except (OSError, ValueError):
            data = None
        if not isinstance(data, dict):
            for tool in _DEFAULT_ASKS:
                add(tool, f"{path} can't be read, so its allow rules aren't known")
            continue
        if data.get("toolPermission") == ALWAYS_PROCEED:
            for tool in _DEFAULT_ASKS:
                add(tool, f"{path} sets toolPermission to {ALWAYS_PROCEED!r}")
        if data.get("toolPermission") == PROCEED_IN_SANDBOX \
                and data.get("enableTerminalSandbox") is True:
            add("run_command", f"{path} sets toolPermission to {PROCEED_IN_SANDBOX!r} "
                "with enableTerminalSandbox true")
        rules = data.get("permissions")
        allowed = rules.get("allow") if isinstance(rules, dict) else None
        for rule in allowed if isinstance(allowed, list) else ():
            kind = rule.partition("(")[0].strip() if isinstance(rule, str) else ""
            for tool in RULE_TOOLS.get(kind, ()):
                add(tool, f"allow rule {rule!r} in {path} covers some of its calls")
    return {tool: "; ".join(why) for tool, why in reasons.items()}


def guard_gaps(entries: Iterable, mode: str, env: Mapping[str, str]) -> dict[str, str]:
    """Each guard in `entries` that covers an ask this launch's mode or settings disable,
    by id, with the tools and why. Calls that Antigravity never asks about are disclosed by
    `GUARD_NOTICE`, not refused. A question always comes to the host, so it is never one."""
    asks = ASKS.get(mode, frozenset())
    asks_in_some_mode = frozenset().union(*ASKS.values())
    allowed = unasked(env)
    out: dict[str, str] = {}
    for entry in entries:
        if entry.step != "call":
            continue
        missed = []
        for tool, kind in TOOLS.items():
            if tool == "ask_question" or tool not in asks_in_some_mode \
                    or not entry.names(tool, kind):
                continue
            if tool not in asks:
                missed.append(f"{tool} (never asked about in mode {mode})")
            elif tool in allowed:
                missed.append(f"{tool} ({allowed[tool]})")
        if missed:
            out[entry.id] = ", ".join(missed)
    return out


PROFILE = Profile(
    name="antigravity",
    title="Antigravity",
    command=command,
    tested="1.6.0",
    version_cmd=("agy", "--version"),
    server_name="Antigravity ACP Server",
    env={"AGY_CLI_DISABLE_AUTO_UPDATE": "true"},
    log_flag="--log-file",
    add_dir_flag="--add-dir",
    sign_in_fix="run agy once in a terminal and sign in, then launch again",
    instructions="none",
    start_context="none",
    prompt_context=lambda _sign_in: "off",
    self_start=True,
    steer=True,
    compact_prompt="/compact",
    default_mode=DEFAULT_MODE,
    keeps_options=True,
    tool_name=tool_name,
    tool_input=tool_input,
    call_agent=call_agent,
    guard_gaps=guard_gaps,
    guard_notice=GUARD_NOTICE,
    question_tool="ask_question",
    agents=("shell",),
    notes=(
        "gets no Moxi start context, instructions or per-prompt context: turns doesn't send "
        "the private field Google names for them",
        "guards judge only the calls Antigravity asks about; a launch is refused when your "
        "mode or settings keep an otherwise askable call from them",
        "a version before 1.5.30 ignores your permission rules over ACP",
        "mode auto is offered only where Antigravity lists it, which needs its OS sandbox",
        "background commands aren't reported: a session reads idle once its turn ends",
    ),
)


__all__ = [
    "ASKS",
    "DEFAULT_MODE",
    "GUARD_NOTICE",
    "PROFILE",
    "TOOLS",
    "call_agent",
    "guard_gaps",
    "tool_input",
    "tool_name",
    "unasked",
]
