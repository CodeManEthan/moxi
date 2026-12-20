"""GitHub Copilot CLI over ACP (`copilot --acp`): its profile, its per-launch hooks and its
doctor rows.

Copilot takes turns' hooks for one launch from a plugin folder named by `--plugin-dir`,
beside the person's and the project's hooks, with no folder trust. It runs each hook as a
program with its arguments, no shell between. Its hooks speak Claude Code's event names,
fields and tool names, but the start context goes in a top-level `additionalContext`. A
subagent's call carries the subagent's own session id, so every call that reaches the
host's hook server is judged, whatever session it names.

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

from .profiles import HookLaunch, HookPath, HookUnplaced, Mcp, NotInstalled, Profile


#: The systems a deny was seen to stop every kind of call on.
SYSTEMS = ("darwin", "linux", "win32")
ALLOW_ALL_ENV = "COPILOT_ALLOW_ALL"
ASSISTED_ENV = "COPILOT_ASSISTED_APPROVAL"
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
_HOOKS_OFF = re.compile(r'"disableAllHooks"\s*:\s*true\b')
#: A folder in the path of the `copilot` VS Code puts on PATH, which only offers a download.
_STAND_INS = frozenset({"copilot-shim", "copilotCli"})
WORKFLOW_NOTE = ("Copilot's experimental features are on, so a workflow's own script runs "
                 "without a hook: the guards judge its agents' calls, not what the script "
                 "does itself")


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


def hooks_off(cwd: str) -> Path | None:
    """The project settings file that sets `disableAllHooks`, from `cwd` up to the root of
    its git repository, or None. Read as text, since the file may hold comments."""
    here = Path(cwd)
    tree = [here, *here.parents]
    root = next((n for n, one in enumerate(tree) if (one / ".git").exists()), 0)
    for tree_dir in tree[:root + 1]:
        for name in PROJECT_SETTINGS:
            path = tree_dir / name
            try:
                if _HOOKS_OFF.search(path.read_text(encoding="utf-8", errors="replace")):
                    return path
            except OSError:
                continue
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
    if (found := hooks_off(launch.cwd)) is not None:
        return (f"{found} sets disableAllHooks, which in a folder Copilot trusts stops "
                "turns' hooks too; take it out of that file")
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


def _experimental(env: Mapping[str, str]) -> bool:
    try:
        given = json.loads((home(env) / "settings.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(given, dict) and given.get("experimental") is True


def guard_gap(env: Mapping[str, str]) -> str | None:
    """What the guards can't judge under the person's settings, or None."""
    return WORKFLOW_NOTE if _experimental(env) else None


def doctor_rows(env: Mapping[str, str]) -> Iterator[tuple[str, str, str]]:
    """Copilot's own rows: (name, state, detail)."""
    gap = guard_gap(env)
    yield ("ACP copilot workflows", "warn" if gap else "ok",
           gap or "Copilot's experimental features are not on in its settings; with them on, "
                  "a workflow's own script would run without a hook")
    why = launch_rule({"env": env}, None)
    yield ("ACP copilot asking", "warn" if why else "ok",
           why or "no variable of yours turns Copilot's asking off")
    yield ("ACP copilot sign-in", "ok",
           "Copilot signs in in a terminal: run `copilot login`. GitHub Enterprise Server "
           "is not supported over ACP")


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
                   events=("SessionStart", "PreToolUse", "Stop"), all_sessions=True),
    mcp=Mcp(reference=server_reference),
    tool_name=lambda call: call.get("name") if isinstance(call.get("name"), str) else None,
    question_tool="AskUserQuestion",
    pre_tool_complete=True,
    agents=("shell",),
    extensions={EVENT_METHOD: session_event},
    modes=MODES,
    resend_model=True,
    open_timeout_s=240,
    agent_of=agent_of,
    starts_background=starts_background,
    launch_rule=launch_rule,
    before_resume=before_resume,
    refused=refused,
    guard_gap=guard_gap,
    doctor_rows=doctor_rows,
)


__all__ = ["MODES", "PROFILE", "SYSTEMS", "agent_of", "before_resume", "check", "command",
           "doctor_rows", "guard_gap", "hooks_off", "launch_rule", "place", "refused",
           "render", "server_reference", "session_event", "starts_background"]
