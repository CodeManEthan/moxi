"""The Antigravity profile: `agy acp`, the ACP server built into the Antigravity CLI.

Read on agy 1.6.1. Each tool call carries the harness's own tool name in `name` and the
tool's own input in `rawInput`. While a call-step guard is on, the host adds a folder of
its own to the session (`--add-dir`), made for the launch and removed with it, whose
`.agents/hooks.json` runs one `SessionStart` and one `PreToolUse` hook under a name made new
for each launch. Each runs a small program beside it that asks the host, as the other hook
harnesses' do, so the guards judge every call that hook sees, whether Antigravity asks about
it or not. Nothing is written into the person's or the project's settings. The host refuses a
file edit into that folder, and before every prompt compares each file in it with what it
wrote.

Moxi's start context and a launch's instructions go in `_meta.antigravity.systemPrompt.append`
(`RULES_KEY`), the channel Google names for a client's instructions, on every session the
host opens, new or reopened, and never in a prompt's text. agy says nothing back about it,
so the launch and the doctor say what was sent, never that it was read. No per-prompt
context rides an Antigravity prompt: nothing agy returns names the sign-in method.
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import sys
from collections.abc import Iterable, Mapping
from pathlib import Path

from ..codex_hooks import deny_antigravity
from .profiles import HookLaunch, HookPath, HookUnplaced, Profile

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
#: The systems the hook folder is placed on. agy itself ran it on Linux; on macOS and
#: Windows only Moxi's side, the program and the ping, is tested.
SYSTEMS = ("darwin", "linux", "win32")
#: Where in `session/new`'s and a reopen's `_meta` Moxi's start context and instructions go.
RULES_KEY = ("antigravity", "systemPrompt", "append")
#: The folder `--add-dir` names, under the launch's hook folder, before its token.
HOOK_DIR_PREFIX = "antigravity-hook-"
#: The tools whose `file_path` the host refuses inside that folder.
EDITS = ("edit_file", "write_file")

#: What the hook sees and no guard reads, one line at launch and in the doctor.
GUARD_NOTICE = (
    "Moxi's own hook judges every Antigravity call; the removal guard does not read the "
    "script inside run_workflow, nor text typed into a running shell (manage_task "
    "send_input), and no-nested-agents covers no Antigravity call."
)


def command(_settings: Mapping[str, object], _env: Mapping[str, str]) -> tuple[str, ...]:
    return ("agy", "acp")


def tool_name(call: Mapping[str, object]) -> str | None:
    name = call.get("name")
    return name if isinstance(name, str) else None


def tool_input(tool: str, given: Mapping[str, object]) -> Mapping[str, object]:
    """A call's input with the field names Moxi's guards read added: `command` for a shell
    call, and for the text `manage_task`'s `send_input` types into a shell already running;
    `file_path` and `content`, the text it puts in the file, for a write or an edit."""
    out = dict(given)
    if tool == "run_command" and "CommandLine" in given:
        out["command"] = given["CommandLine"]
    if tool == "manage_task" and given.get("Action") == "send_input" \
            and isinstance(given.get("Input"), str):
        out["command"] = given["Input"]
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


def tool_kind(tool: str) -> str:
    return TOOLS.get(tool, "other")


def _hook_dir(launch: HookLaunch) -> Path:
    return Path(launch.hooks_dir) / f"{HOOK_DIR_PREFIX}{launch.token}"


def _program_name(event: str) -> str:
    return f"moxi-{event}.cmd" if sys.platform == "win32" else f"moxi-{event}"


def _program(words: list[str]) -> str:
    """The program a hook runs: the ping's words, for `cmd.exe` on Windows and `sh`
    elsewhere."""
    if sys.platform != "win32":
        return "#!/bin/sh\nexec " + shlex.join(words) + "\n"
    if any('"' in word for word in words):
        raise HookUnplaced("turns' hook command holds a double quote, which cmd.exe can't "
                           "pass on")
    return "@" + " ".join('"' + word.replace("%", "%%") + '"' for word in words) + "\r\n"


def _files(launch: HookLaunch) -> dict[str, str]:
    """Each file of the folder's `.agents`, by name, with the text it holds."""
    run = (".\\" if sys.platform == "win32" else "./")
    hooks: dict[str, list] = {}
    files: dict[str, str] = {}
    for event, words, timeout in launch.commands:
        name = _program_name(event)
        files[name] = _program([*words, "--form", "antigravity"])
        one = {"type": "command", "command": run + name, "timeout": timeout}
        # agy reads a `SessionStart` hook bare, and a tool hook in a matcher group.
        hooks[event] = [one] if event == "SessionStart" else \
            [{"matcher": "*", "hooks": [one]}]
    files["hooks.json"] = json.dumps({f"moxi-{launch.token}": hooks}, indent=2) + "\n"
    return files


def place(launch: HookLaunch) -> tuple[str, ...]:
    """Write the launch's hook folder, where a call-step guard is on, and return the flag
    that adds it to the session."""
    if launch.pre_matcher is None:
        return ()
    from moxi.files import atomic_write

    agents = _hook_dir(launch) / ".agents"
    try:
        agents.mkdir(mode=0o700, parents=True)
        for name, text in _files(launch).items():
            atomic_write(agents / name, text, mode=0o600 if name == "hooks.json" else 0o700)
    except BaseException:
        remove(launch)
        raise
    return ("--add-dir", str(_hook_dir(launch)))


def check(launch: HookLaunch) -> str | None:
    """Why agy would not run this launch's hook as placed now, or None: a file of its folder
    is gone or changed."""
    if launch.pre_matcher is None:
        return None
    agents = _hook_dir(launch) / ".agents"
    for name, text in _files(launch).items():
        try:
            kept = (agents / name).read_bytes() == text.encode("utf-8")
        except OSError:
            kept = False
        if not kept:
            return f"turns' hook file {agents / name} is gone or changed"
    return None


def remove(launch: HookLaunch) -> None:
    """Take the launch's hook folder away."""
    shutil.rmtree(_hook_dir(launch), ignore_errors=True)


def _key(path: str) -> str:
    return os.path.normcase(os.path.realpath(path))


def protects(launch: HookLaunch, tool: str, given: Mapping[str, object]) -> str | None:
    """Why a file edit is refused: it writes into the launch's hook folder."""
    named = given.get("file_path")
    if launch.pre_matcher is None or tool not in EDITS or not isinstance(named, str) \
            or not named:
        return None
    hook_dir = _key(str(_hook_dir(launch)))
    target = _key(os.path.join(launch.cwd or os.getcwd(), named))
    try:
        inside = os.path.commonpath([hook_dir, target]) == hook_dir
    except ValueError:
        return None
    return ("Moxi's hook folder is not for editing: turns' guards run from it"
            if inside else None)


def render(event: str, reply: dict) -> str | None:
    """A host's answer as agy reads it: a refusal, or nothing, which leaves the call to
    agy's own asks."""
    reason = reply.get("deny")
    if event == "PreToolUse" and isinstance(reason, str) and reason:
        return deny_antigravity(reason)
    return None


NOTES = (
    "gets no per-prompt context, since nothing agy returns names the sign-in method",
    "guards judge every call through a hook in a folder Moxi adds to the session; the "
    "agent can reach that folder, so a shell command can switch the hook off",
    "a version before 1.5.30 ignores your permission rules over ACP",
    "mode auto is offered only where Antigravity lists it, which needs its OS sandbox",
    "background commands aren't reported: a session reads idle once its turn ends",
)


def _start_row(env: Mapping[str, str]) -> str:
    """What Moxi adds to an Antigravity session, and its size."""
    from .. import listeners

    # No listener is loaded: only the start list's settings bound the size.
    most = listeners.start_total(listeners.load((), env=env), PROFILE.name)
    return (f"Moxi's start context, at most {most} characters, and a launch's instructions "
            f"file go in _meta.{'.'.join(RULES_KEY)} of every session it opens or reopens; "
            "agy doesn't say whether it reads them, and the launch says how much it sent")


def doctor_rows(env: Mapping[str, str]) -> Iterable[tuple[str, str, str]]:
    yield "ACP antigravity start context", "ok", _start_row(env)
    yield "ACP antigravity notes", "ok", "; ".join(NOTES)


PROFILE = Profile(
    name="antigravity",
    title="Antigravity",
    command=command,
    tested="1.6.1",
    version_cmd=("agy", "--version"),
    server_name="Antigravity ACP Server",
    spawn_env={"AGY_CLI_DISABLE_AUTO_UPDATE": "true"},
    log_flag="--log-file",
    add_dir_flag="--add-dir",
    sign_in_with="run agy once in a terminal and sign in, then launch again",
    rules_meta_key=RULES_KEY,
    instructions="meta",
    start_context="meta",
    prompt_context=lambda _sign_in: "off",
    self_start=True,
    steer_prompt=True,
    compact_prompt="/compact",
    default_mode=DEFAULT_MODE,
    keeps_options=True,
    tool_name=tool_name,
    tool_input=tool_input,
    tool_kind=tool_kind,
    kind_tools={kind: tuple(t for t, k in TOOLS.items() if k == kind)
                for kind in sorted(set(TOOLS.values()))},
    call_agent=call_agent,
    hooks=HookPath(systems=SYSTEMS, place=place, check=check, render=render,
                   shell="argv", remove=remove, protects=protects),
    hooks_all_sessions=True,
    launch_notes=(GUARD_NOTICE,),
    guard_list_tested="1.6.1",
    guard_note=GUARD_NOTICE,
    question_tool="ask_question",
    agents=("shell",),
    doctor_rows=doctor_rows,
    modes={mode: mode for mode in ("default", "accept-edits", "auto", "plan")},
)


__all__ = [
    "DEFAULT_MODE",
    "GUARD_NOTICE",
    "PROFILE",
    "RULES_KEY",
    "SYSTEMS",
    "TOOLS",
    "call_agent",
    "check",
    "place",
    "protects",
    "remove",
    "render",
    "tool_input",
    "tool_kind",
    "tool_name",
]
