"""GitHub Copilot CLI over ACP (`copilot --acp`): its profile, its per-launch hooks and its
doctor rows.

Copilot takes turns' hooks for one launch from a plugin folder named by `--plugin-dir`,
beside the person's and the project's hooks, with no folder trust. It runs each hook as a
program with its arguments, no shell between. Its hooks speak Claude Code's event names,
fields and tool names, but the start context goes in a top-level `additionalContext`. A
subagent's call carries the subagent's own session id, so every call that reaches the
host's hook server is judged, whatever session it names.

Copilot also runs the Claude Code hooks in a project's `.claude` settings, in a folder it
trusts, with no per-run switch to stop that; a doctor row names the files that hold them.

Two things make Copilot skip the hooks without a word: a plugin file that is missing or
doesn't read when a session opens, and `disableAllHooks` in the settings of a trusted
project. `check` looks for both, and for the ping program, before each session is opened
and before each prompt is sent.

Copilot answers a prompt only when every attached shell has ended, so the session events
it sends on request end a turn (`session_event`).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
from collections.abc import Iterator, Mapping
from pathlib import Path

from moxi_turns.codex_hooks import render_claude

from .profiles import (HookLaunch, HookPath, HookUnplaced, Mcp, NotInstalled, ProcessLaunch,
                       Profile, acp_command)


#: The systems a deny was seen to stop every kind of call on.
SYSTEMS = ("darwin", "linux", "win32")
ALLOW_ALL_ENV = "COPILOT_ALLOW_ALL"
ASSISTED_ENV = "COPILOT_ASSISTED_APPROVAL"
FEATURE_FLAGS_ENV = "COPILOT_CLI_ENABLED_FEATURE_FLAGS"
TRUTHY = frozenset({"1", "on", "true", "y", "yes"})
#: Copilot's code for a session it doesn't have.
NO_SESSION_CODE = -32002
EVENT_METHOD = "github.com/copilot/sessionEvent"
#: The session events the host asks for, and what each tells it.
EVENTS = {"assistant.turn_start": "turn-start", "assistant.idle": "turn-end",
          "session.idle": "agents-done"}
_MODE = "https://agentclientprotocol.com/protocol/session-modes#"
#: The launcher's `session_mode` values, loosest first, and Copilot's options for each.
MODES = {
    "autopilot": {"mode": _MODE + "autopilot", "allow_all": "on"},
    "allow-all": {"mode": _MODE + "agent", "allow_all": "on"},
    "agent": {"mode": _MODE + "agent", "allow_all": "off"},
    "plan": {"mode": _MODE + "plan", "allow_all": "off"},
}
#: The modes in which Copilot asks nobody before a tool runs.
NO_ASK = ("autopilot", "allow-all")
PLUGIN = "copilot-plugin"
#: The project files whose `disableAllHooks` stops turns' hooks too.
PROJECT_SETTINGS = (".github/copilot/settings.json", ".github/copilot/settings.local.json",
                    ".claude/settings.json", ".claude/settings.local.json")
#: The project's Claude Code settings files, whose hooks Copilot runs in a folder it trusts.
CLAUDE_SETTINGS = (".claude/settings.json", ".claude/settings.local.json")
BORROWED_NOTE = ("Copilot runs the Claude Code hooks in a project's .claude/settings.json and "
                 ".claude/settings.local.json when it trusts the folder, and has no per-run "
                 "switch to stop that")
#: A folder in the path of the `copilot` VS Code puts on PATH, which only offers a download.
_STAND_INS = frozenset({"copilot-shim", "copilotCli"})
WORKFLOW_NOTE = ("a workflow's own script can run shell commands and write files without "
                 "Copilot sending a hook")
UNCHECKED = "Managed settings and GitHub-side rollout flags are not checked"
#: What a workflow's script can do with no hook sent, by the names Copilot's hooks give those
#: tools, each with its ACP kind.
SCRIPT_TOOLS = {"Bash": "execute", "Edit": "edit", "Write": "edit"}


def _is_stand_in(found: str) -> bool:
    return not _STAND_INS.isdisjoint((*Path(found).parts, *Path(os.path.realpath(found)).parts))


def command(_settings: Mapping[str, object], env: Mapping[str, str]) -> tuple[str, ...]:
    """`copilot --acp`, past VS Code's stand-in of the same name. Raises `NotInstalled`
    where that is the only one on PATH."""
    flags = ("--acp", "--no-auto-update")
    path = env.get("PATH", os.defpath)
    first = shutil.which("copilot", path=path)
    if first is None:
        return ("copilot", *flags)
    for bin_dir in path.split(os.pathsep):
        found = shutil.which("copilot", path=bin_dir) if bin_dir else None
        if found is not None and not _is_stand_in(found):
            return (found if sys.platform == "win32" or found != first else "copilot", *flags)
    raise NotInstalled(f"{first} is VS Code's stand-in, which only offers a download; install "
                       "the GitHub Copilot CLI itself")


def home(env: Mapping[str, str]) -> Path:
    """The folder Copilot keeps its settings and sessions in."""
    own = env.get("COPILOT_HOME")
    base = env.get("HOME") or env.get("USERPROFILE") or str(Path.home())
    return Path(own) if own else Path(base) / ".copilot"


def _plugin(commands: tuple) -> dict[str, str]:
    hooks = {event: [{"type": "command", "exec": words[0], "args": list(words[1:]),
                      "timeoutSec": timeout}] for event, words, timeout in commands}
    return {
        "plugin.json": json.dumps({
            "name": "moxi-turns", "version": "1.0.0", "hooks": "hooks.json",
            "description": "Moxi's hooks for this launch"}, indent=1) + "\n",
        "hooks.json": json.dumps({"version": 1, "hooks": hooks}, indent=1) + "\n",
    }


def _jsonc(text: str) -> Mapping[str, object]:
    """Read Copilot's JSON-with-comments form: comments, trailing commas and a BOM."""
    text = text.removeprefix("\ufeff")
    out: list[str] = []
    at, end = 0, len(text)
    while at < end:
        char = text[at]
        if char == '"':
            after = at + 1
            while after < end and text[after] != '"':
                after += 2 if text[after] == "\\" else 1
            out.append(text[at:after + 1])
            at = after + 1
        elif text.startswith("//", at):
            after = text.find("\n", at)
            at = end if after < 0 else after
        elif text.startswith("/*", at):
            after = text.find("*/", at + 2)
            at = end if after < 0 else after + 2
        elif char == ",":
            after = at + 1
            while after < end and text[after] in " \t\r\n":
                after += 1
            rest = text[after:]
            while rest.startswith(("//", "/*")):
                mark = text.find("\n" if rest.startswith("//") else "*/", after)
                after = end if mark < 0 else mark + (1 if rest.startswith("//") else 2)
                while after < end and text[after] in " \t\r\n":
                    after += 1
                rest = text[after:]
            if not rest.startswith(("}", "]")):
                out.append(char)
            at += 1
        else:
            out.append(char)
            at += 1
    given = json.loads("".join(out))
    if not isinstance(given, dict):
        raise ValueError("the top level is not an object")
    return given


def _settings(path: Path) -> tuple[Mapping[str, object] | None, str | None]:
    """One Copilot settings file, and why an existing one cannot be read."""
    try:
        return _jsonc(path.read_text(encoding="utf-8-sig")), None
    except FileNotFoundError:
        return None, None
    except (OSError, UnicodeError, ValueError) as exc:
        return None, f"{path} cannot be read as Copilot settings ({exc})"


def _project_root(cwd: str) -> Path:
    """Where Copilot reads project settings: the root of the repository `cwd` is in, or `cwd`
    itself outside one."""
    here = Path(cwd)
    return next((one for one in (here, *here.parents) if (one / ".git").exists()), here)


def _project_settings(cwd: str, names: tuple[str, ...] = PROJECT_SETTINGS,
                      ) -> Iterator[tuple[Path, Mapping[str, object] | None, str | None]]:
    """Only the project settings files Copilot reads, at `_project_root`."""
    root = _project_root(cwd)
    for name in names:
        path = root / name
        given, problem = _settings(path)
        if given is not None or problem is not None:
            yield path, given, problem


def hooks_off(cwd: str) -> Path | None:
    """The project settings file that sets `disableAllHooks`, or cannot be read as Copilot
    settings; else None."""
    for path, given, problem in _project_settings(cwd):
        if problem is not None or given.get("disableAllHooks") is True:
            return path
    return None


def borrowed_hooks(cwd: str) -> Iterator[tuple[Path, tuple[str, ...], str | None]]:
    """The project's Claude Code settings files that hold hooks, each with the events it
    names, or that cannot be read, each with why."""
    for path, given, problem in _project_settings(cwd, CLAUDE_SETTINGS):
        hooks = given.get("hooks") if given is not None else None
        events = tuple(event for event, entries in hooks.items() if entries) \
            if isinstance(hooks, Mapping) else ()
        if events or problem is not None:
            yield path, events, problem


def _borrowed_row(cwd: str) -> tuple[str, str, str]:
    found = [problem or f"{path} holds hooks for {', '.join(events)}"
             for path, events, problem in borrowed_hooks(cwd)]
    if not found:
        return ("ACP copilot borrowed hooks", "ok",
                f"{BORROWED_NOTE}; none at {_project_root(cwd)} holds hooks")
    return ("ACP copilot borrowed hooks", "warn",
            f"{'; '.join(found)}; {BORROWED_NOTE}; whether Copilot trusts this folder is "
            "not read")


def _hooks_problem(cwd: str) -> str | None:
    """Why project settings can stop this launch's hooks, or None."""
    for path, given, problem in _project_settings(cwd):
        if problem is not None:
            return f"{problem}; fix or remove that file"
        if given.get("disableAllHooks") is True:
            return (f"{path} sets disableAllHooks, which in a folder Copilot trusts stops "
                    "turns' hooks too; set it to false or take it out of that file")
    return None


def check(launch: HookLaunch) -> str | None:
    """Why Copilot would run none of this launch's hooks now, or None."""
    for _event, words, _timeout in launch.commands:
        if not os.path.isfile(words[0]):
            return f"turns' hook program {words[0]} is gone"
    for name, text in _plugin(launch.commands).items():
        path = Path(launch.state_dir) / PLUGIN / name
        try:
            kept = path.read_text(encoding="utf-8") == text
        except (OSError, ValueError):
            kept = False
        if not kept:
            return f"turns' plugin file {path} is gone or changed"
    if (problem := _hooks_problem(launch.cwd)) is not None:
        return problem
    return None


def place(launch: HookLaunch) -> tuple[str, ...]:
    """Write turns' plugin folder and return the flag that names it."""
    from moxi.files import atomic_write

    plugin_dir = Path(launch.state_dir) / PLUGIN
    plugin_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    for name, text in _plugin(launch.commands).items():
        atomic_write(plugin_dir / name, text, mode=0o600)
    if (why := check(launch)) is not None:
        raise HookUnplaced(why)
    return ("--plugin-dir", str(plugin_dir))


def render(event: str, reply: dict) -> str | None:
    """A host's answer as Copilot reads it: Claude Code's form for a block and a refusal,
    and a top-level `additionalContext` for text."""
    if reply.get("block") or reply.get("deny"):
        return render_claude(event, reply)
    context = reply.get("context")
    return json.dumps({"additionalContext": context}) \
        if isinstance(context, str) and context else None


def server_reference(name: str, server) -> Mapping[str, object] | None:
    """A server's entry with its token as `${VARIABLE}`, which Copilot expands itself;
    None for a server with no token."""
    if server.token_env is None:
        return None
    return {"type": "http", "name": name, "url": server.url, "headers": [
        {"name": "Authorization", "value": f"Bearer ${{{server.token_env}}}"}]}


def agent_of(given: Mapping[str, object]) -> str | None:
    """The subagent an update or a tool call belongs to, or None for the main loop."""
    meta = given.get("_meta")
    own = meta.get("github.com/copilot") if isinstance(meta, Mapping) else None
    agent = own.get("agentId") if isinstance(own, Mapping) else None
    return agent if isinstance(agent, str) and agent else None


def session_event(params: Mapping[str, object]) -> tuple[str, str | None] | None:
    """(what a session event tells the host, the subagent it is about), or None."""
    agent = params.get("agentId")
    said = EVENTS.get(str(params.get("type")))
    return None if said is None else (said, agent if isinstance(agent, str) and agent else None)


def starts_background(call: Mapping[str, object]) -> bool:
    """Whether a tool call starts a subagent that may outlive it."""
    given = call.get("rawInput")
    return isinstance(given, Mapping) and "agent_type" in given and given.get("mode") != "sync"


def _on(env: Mapping[str, str], name: str) -> bool:
    return env.get(name, "").strip().lower() in TRUTHY


def launch_rule(launch: Mapping[str, object], _sign_in: str | None) -> str | None:
    """Why Copilot can't be launched as asked, from the person's own variables. They are
    named and left alone. `launch` may carry the agent's environment as `env`."""
    given = launch.get("env")
    env = given if isinstance(given, Mapping) else os.environ
    if _on(env, ASSISTED_ENV):
        return f"{ASSISTED_ENV} is set, and Copilot won't start over ACP with it; unset it"
    if _on(env, ALLOW_ALL_ENV) and launch.get("session_mode") not in NO_ASK:
        return (f"{ALLOW_ALL_ENV} is set, so Copilot would ask nobody before a tool runs; "
                "unset it, or launch with session_mode allow-all")
    return None


def before_resume(session: str, env: Mapping[str, str]) -> str | None:
    """Why a session can't be resumed now: another live process has it open."""
    from moxi import proc

    if not re.fullmatch(r"[A-Za-z0-9_-]+", session):
        return None
    for lock in (home(env) / "session-state" / session).glob("inuse.*.lock"):
        pid = lock.name.split(".")[1]
        owner = proc.identity(int(pid)) if pid.isdigit() else None
        if owner is not None and proc.alive(owner):
            return (f"the session is open in another process (pid {pid}); close it there "
                    f"first, or remove {lock} if that process isn't Copilot")
    return None


def refused(error: Exception) -> str | None:
    """Why Copilot refused to open a session, in plain words, or None."""
    if getattr(error, "code", None) == NO_SESSION_CODE:
        return ("Copilot has no such session to resume; it saves one only once a turn in it "
                "has finished")
    if re.search(r"not (logged|signed) in|authenticat|unauthorized", str(error), re.I):
        return "Copilot is not signed in; run `copilot login`"
    return None


def _experimental(env: Mapping[str, str]) -> tuple[Path, bool, str | None]:
    path = home(env) / "settings.json"
    given, problem = _settings(path)
    extensions = given.get("extensions") if given is not None else None
    off = isinstance(extensions, Mapping) and extensions.get("enabled") is False
    return path, bool(given is not None and given.get("experimental") is True and not off), problem


def _workflow_switch(env: Mapping[str, str], argv: tuple[str, ...] = (),
                     ) -> tuple[str, str] | None:
    """What turns workflow scripts on for a launch with these words, or might, and how to
    turn it off; None when no switch turns sees does."""
    path, on, problem = _experimental(env)
    if problem is not None:
        return problem, "fix or remove that file"
    if on:
        return (f"{path} sets experimental to true",
                "set experimental to false, or set extensions.enabled to false")
    if "EXTENSIONS" in {one.strip().upper()
                        for one in env.get(FEATURE_FLAGS_ENV, "").split(",")}:
        return (f"{FEATURE_FLAGS_ENV} enables EXTENSIONS",
                f"remove EXTENSIONS from {FEATURE_FLAGS_ENV}")
    if "--experimental" in argv:
        return ("acp.commands for Copilot includes --experimental",
                "remove --experimental from acp.commands.copilot")
    return None


def guard_gap(env: Mapping[str, str], argv: tuple[str, ...] = ()) -> str | None:
    """What the guards can't judge under the person's settings, or None."""
    switch = _workflow_switch(env, argv)
    return None if switch is None else f"{switch[0]}; {WORKFLOW_NOTE}"


def guard_check(launch: ProcessLaunch) -> str | None:
    """Refuse a launch whose workflow scripts can do, outside the hooks, what a guard that
    is on covers: a shell command or a file write."""
    covering = [entry.id for entry in launch.guards if entry.step == "call"
                and any(entry.names(tool, kind) for tool, kind in SCRIPT_TOOLS.items())]
    if not covering or (switch := _workflow_switch(launch.env, launch.argv)) is None:
        return None
    place, way = switch
    return (f"{', '.join(covering)} cannot cover Copilot workflow scripts: {place}; "
            f"{WORKFLOW_NOTE}; {way}")


def _launch_words(env: Mapping[str, str]) -> tuple[str, ...]:
    """The command a launch from here would run, or nothing where it can't be read: other
    doctor rows say why."""
    try:
        return acp_command(PROFILE, env)
    except Exception:  # noqa: BLE001 -- the profile's own row reports it
        return ()


def doctor_rows(env: Mapping[str, str], cwd: str | None = None,
                ) -> Iterator[tuple[str, str, str]]:
    """Copilot's own rows: (name, state, detail), the borrowed hooks' read in `cwd`, by
    default the working folder."""
    gap = guard_gap(env, _launch_words(env))
    workflow = gap or "Copilot's visible workflow switches are off"
    yield ("ACP copilot workflows", "warn" if gap else "ok",
           f"{workflow}; {UNCHECKED}")
    why = launch_rule({"env": env}, None)
    yield ("ACP copilot asking", "warn" if why else "ok",
           why or "no variable of yours turns Copilot's asking off")
    yield ("ACP copilot sign-in", "ok",
           "Copilot signs in in a terminal: run `copilot login`. GitHub Enterprise Server "
           "is not supported over ACP")
    yield _borrowed_row(os.getcwd() if cwd is None else cwd)


PROFILE = Profile(
    name="copilot",
    title="Copilot",
    command=command,
    tested="1.0.129",
    version_cmd=("copilot", "--version"),
    server_name="Copilot",
    client_meta={"github.com/copilot": {"events": list(EVENTS)}},
    instructions="first-prompt",
    start_context="hook",
    self_start=True,
    idle_signal="assistant.idle",
    hooks=HookPath(systems=SYSTEMS, place=place, check=check, render=render, shell="argv",
                   events=("SessionStart", "PreToolUse", "PostToolUse", "Stop"),
                   after=True),
    hooks_all_sessions=True,
    mcp=Mcp(reference=server_reference),
    tool_name=lambda call: call.get("name") if isinstance(call.get("name"), str) else None,
    question_tool="AskUserQuestion",
    pre_tool_complete=True,
    no_ask_modes=NO_ASK,
    agents=("shell",),
    signals={EVENT_METHOD: session_event},
    modes=MODES,
    resend_model=True,
    sets_unlisted_model=True,
    open_timeout_s=240,
    agent_of=agent_of,
    starts_background=starts_background,
    launch_rule=launch_rule,
    before_resume=before_resume,
    refused=refused,
    guard_gap=guard_gap,
    guard_check=guard_check,
    doctor_rows=doctor_rows,
)


__all__ = ["MODES", "PROFILE", "SYSTEMS", "agent_of", "before_resume", "borrowed_hooks",
           "check", "command", "doctor_rows", "guard_gap", "hooks_off", "launch_rule", "place",
           "refused", "render", "server_reference", "session_event", "starts_background"]
