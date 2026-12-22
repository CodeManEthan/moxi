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
import re
from collections.abc import Iterable, Iterator, Mapping, Sequence
from pathlib import Path

from .profiles import ProcessLaunch, Profile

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
#: The person's files that hold permission rules, under the home folder; `--gemini-dir`
#: moves their `.gemini`.
RULE_FILES = (".gemini/antigravity-cli/settings.json", ".gemini/config/config.json")
#: The person's own hook file, moved the same way. `_hook_files` gives every other place.
HOOK_FILES = (".gemini/config/hooks.json",)
#: The `toolPermission` setting that approves every call.
ALWAYS_PROCEED = "always-proceed"
PROCEED_IN_SANDBOX = "proceed-in-sandbox"

GUARD_NOTICE = (
    "Antigravity asks its ACP client about only some calls and gives it no point before "
    "the others run. Moxi's guards therefore do not see text sent to a running shell "
    "through manage_task "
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


def _named(word: str, name: str) -> bool:
    """Whether `word` is the flag `name`: agy takes one dash or two, and `_` for `-`."""
    return word.startswith("-") and word.lstrip("-").replace("_", "-") == name


def _flag(argv: Sequence[str], name: str) -> str | None:
    """The word of `argv` that turns the switch `name` on, or None; the last one counts."""
    found = None
    for word in argv:
        flag, given, value = word.partition("=")
        if _named(flag, name):
            found = None if given and value.lower() in ("0", "f", "false") else word
    return found


def _values(argv: Sequence[str], name: str) -> list[str]:
    """What each `name VALUE` or `name=VALUE` in `argv` gives."""
    found = []
    for at, word in enumerate(argv):
        flag, given, value = word.partition("=")
        if _named(flag, name) and (given or at + 1 < len(argv)):
            found.append(value if given else argv[at + 1])
    return found


def _read(path: Path) -> tuple[object, str | None]:
    """A JSON file's object, or why one that is there can't be read; (None, None) with no
    file."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, NotADirectoryError):
        return None, None
    except (OSError, ValueError):
        return None, f"{path} can't be read"
    return (data, None) if isinstance(data, dict) else (None, f"{path} can't be read")


def _plugin_hook_files(root: Path) -> Iterator[tuple[Path, str | None]]:
    """The hook files of the plugins in `root`'s `plugins` folder and of those its
    `plugins.json` lists, each a plugin or a folder of them; or what can't be read."""
    folders = [root / "plugins"]
    listing = root / "plugins.json"
    data, problem = _read(listing)
    if problem is not None:
        yield listing, f"{problem}, so the plugins it lists aren't known"
    entries = data.get("entries") if isinstance(data, dict) else None
    for entry in entries if isinstance(entries, list) else ():
        named = entry.get("path") if isinstance(entry, Mapping) else None
        if isinstance(named, str) and named:
            folder = root / Path(named).expanduser()
            folders.append(folder)
            yield folder / "hooks.json", None
    for folder in folders:
        try:
            plugins = sorted(folder.iterdir())
        except (FileNotFoundError, NotADirectoryError):
            continue
        except OSError:
            yield folder, f"{folder} can't be read, so its plugins' hooks aren't known"
            continue
        for plugin in plugins:
            yield plugin / "hooks.json", None


def _hook_files(gemini_dir: Path, workspaces: Iterable[Path],
                ) -> Iterator[tuple[Path, str | None]]:
    """Every place agy 1.6.1 reads hooks from: the person's own file and plugins, and the
    `.agents` of each workspace and of the folders above it up to its git root."""
    yield gemini_dir / HOOK_FILES[0].removeprefix(".gemini/"), None
    yield from _plugin_hook_files(gemini_dir / "config")
    yield from _plugin_hook_files(gemini_dir / "antigravity-cli")
    for workspace in workspaces:
        tree = [workspace, *workspace.parents]
        top = next((n for n, one in enumerate(tree) if (one / ".git").exists()), 0)
        for folder in tree[:top + 1]:
            yield folder / ".agents" / "hooks.json", None
            yield from _plugin_hook_files(folder / ".agents")


def _pre_tool_hooks(data: Mapping) -> Iterator[tuple[str, object]]:
    """Each `PreToolUse` handler that is on in a hook file: its command, or `PreToolUse
    hook` where the file gives none, and its group's matcher."""
    for hook in data.values():
        if not isinstance(hook, Mapping) or hook.get("enabled") is False:
            continue
        for event, groups in hook.items():
            if str(event).casefold() != "pretooluse" or not groups:
                continue
            for group in groups if isinstance(groups, list) else (None,):
                group = group if isinstance(group, Mapping) else {}
                handlers = group.get("hooks", (None,))
                for one in handlers if isinstance(handlers, (list, tuple)) else (None,):
                    given = one.get("command") if isinstance(one, Mapping) else None
                    yield (given.strip() if isinstance(given, str) and given.strip()
                           else "PreToolUse hook"), group.get("matcher")


def _matches(matcher: object, tool: str) -> bool:
    """Whether a hook group's matcher may take `tool`. A matcher is a pattern for the whole
    name; none, an empty one or `*` takes every tool. Some tools have another name in hooks
    than over ACP, so a name this module doesn't know counts for each of those."""
    if not isinstance(matcher, str) or matcher in ("", "*"):
        return True
    names = matcher.split("|")
    if all(name in TOOLS for name in names):
        return tool in names
    if tool != "run_command":
        return True
    try:
        return re.fullmatch(matcher, tool) is not None
    except re.error:
        return True


def unasked(env: Mapping[str, str], argv: Sequence[str] = (),
            cwd: str | os.PathLike | None = None) -> dict[str, str]:
    """The tools that run without an ask under the person's settings, the command's words
    and the hooks read for a launch in `cwd`, each with why. A file that can't be read
    counts against every tool it could cover."""
    here = Path(cwd) if cwd is not None else Path()
    moved = _values(argv, "gemini-dir")
    gemini_dir = here / moved[-1] if moved else _home(env) / ".gemini"
    workspaces = [] if cwd is None else [here]
    workspaces += [here / one for one in _values(argv, "add-dir")]
    reasons: dict[str, list[str]] = {}

    def add(tool: str, why: str) -> None:
        if why not in reasons.setdefault(tool, []):
            reasons[tool].append(why)

    for name in RULE_FILES:
        path = gemini_dir / name.removeprefix(".gemini/")
        data, problem = _read(path)
        if problem is not None:
            for tool in _DEFAULT_ASKS:
                add(tool, f"{problem}, so its allow rules aren't known")
        if data is None:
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
    for path, unread in _hook_files(gemini_dir, workspaces):
        data, problem = (None, None) if unread is not None else _read(path)
        if problem is not None:
            unread = f"{problem}, so its PreToolUse hooks aren't known"
        for tool in _DEFAULT_ASKS:
            if unread is not None:
                add(tool, unread)
            for hook, matcher in _pre_tool_hooks(data) if data is not None else ():
                if _matches(matcher, tool):
                    add(tool, f"PreToolUse hook {hook!r} in {path} can auto-approve its call")
    if (word := _flag(argv, "dangerously-skip-permissions")) is not None:
        for tool in _DEFAULT_ASKS:
            add(tool, f"acp.commands adds {word!r}")
    if (word := _flag(argv, "sandbox")) is not None:
        add("run_command", f"acp.commands adds {word!r}")
    return {tool: "; ".join(why) for tool, why in reasons.items()}


def guard_gaps(entries: Iterable, mode: str, env: Mapping[str, str],
               argv: Sequence[str] = (),
               cwd: str | os.PathLike | None = None) -> dict[str, str]:
    """Each guard in `entries` that covers an ask this launch's mode or settings disable,
    by id, with the tools and why. Calls that Antigravity never asks about are disclosed by
    `GUARD_NOTICE`, not refused. A question always comes to the host, so it is never one."""
    asks = ASKS.get(mode, frozenset())
    asks_in_some_mode = frozenset().union(*ASKS.values())
    allowed = unasked(env, argv, cwd)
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


def guard_check(launch: ProcessLaunch) -> str | None:
    """Why this launch is refused before agy starts, or None. The doctor reads the same
    result without starting it."""
    mode = launch.mode or DEFAULT_MODE
    gaps = guard_gaps(launch.guards, mode, launch.env, launch.argv, launch.cwd)
    if not gaps:
        return None
    detail = "; ".join(f"guard {one} would miss {calls}" for one, calls in gaps.items())
    return (f"Antigravity runs some calls without asking, so Moxi's guards would not see "
            f"them: {detail}. Turn the guard off, or change what runs without an ask")


NOTES = (
    "gets no Moxi start context, instructions or per-prompt context: turns doesn't send "
    "the private field Google names for them",
    "guards judge only the calls Antigravity asks about; a launch is refused when your "
    "mode or settings keep an otherwise askable call from them",
    "a version before 1.5.30 ignores your permission rules over ACP",
    "mode auto is offered only where Antigravity lists it, which needs its OS sandbox",
    "background commands aren't reported: a session reads idle once its turn ends",
)


def doctor_rows(_env: Mapping[str, str]) -> Iterable[tuple[str, str, str]]:
    yield "ACP antigravity notes", "ok", "; ".join(NOTES)


PROFILE = Profile(
    name="antigravity",
    title="Antigravity",
    command=command,
    tested="1.6.0",
    version_cmd=("agy", "--version"),
    server_name="Antigravity ACP Server",
    spawn_env={"AGY_CLI_DISABLE_AUTO_UPDATE": "true"},
    log_flag="--log-file",
    add_dir_flag="--add-dir",
    sign_in_with="run agy once in a terminal and sign in, then launch again",
    instructions="none",
    start_context="none",
    prompt_context=lambda _sign_in: "off",
    self_start=True,
    steer_prompt=True,
    compact_prompt="/compact",
    default_mode=DEFAULT_MODE,
    keeps_options=True,
    tool_name=tool_name,
    tool_input=tool_input,
    call_agent=call_agent,
    launch_notes=(GUARD_NOTICE,),
    guard_check=guard_check,
    guard_gaps=None,
    guard_list_tested="1.6.0",
    guard_note=GUARD_NOTICE,
    question_tool="ask_question",
    agents=("shell",),
    doctor_rows=doctor_rows,
    modes={mode: mode for mode in ("default", "accept-edits", "auto", "plan")},
)


__all__ = [
    "ASKS",
    "DEFAULT_MODE",
    "GUARD_NOTICE",
    "HOOK_FILES",
    "PROFILE",
    "TOOLS",
    "call_agent",
    "guard_gaps",
    "guard_check",
    "tool_input",
    "tool_name",
    "unasked",
]
