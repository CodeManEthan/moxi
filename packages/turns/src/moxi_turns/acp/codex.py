"""Codex over ACP: its process config, hooks, guard completeness and doctor rows.

A Codex that Moxi started keeps its live terminal. With a shell-command guard on, the
guard runner's plain-shell check (`guards.plain_shell`) refuses a call that opens a plain
shell, and the launch says `UNSEEN` in one line.
"""

from __future__ import annotations

import json
import shutil
import sys
from collections.abc import Iterator, Mapping, MutableMapping

from moxi_turns import codex_hooks

from .profiles import HookLaunch, HookPath, HookUnplaced, Mcp, ProcessConfig, ProcessLaunch, Profile


CONFIG_ENV = "CODEX_CONFIG"
PATH_ENV = "CODEX_PATH"
SYSTEMS = ("darwin", "linux", "win32")
MODES = {
    "read-only": "read-only",
    "workspace-write": "workspace-write",
    "agent": "agent",
    "agent-full-access": "agent-full-access",
}
AIR = {
    "jetbrains": {
        "air": {
            "version": 1,
            "capabilities": [
                "diffPatch",
                "asyncTasks",
                "agentFileChangeReport",
                "sessionFailure",
                "codexHooks",
            ],
        },
    },
}
#: What no guard sees in a Codex session, whatever is on.
UNSEEN = ("no guard sees text typed into a program that was allowed to open (Python, vim, "
          "a debugger, ssh, tmux, screen, script), and a shell opened from inside one runs "
          "whatever is typed; in full-access mode Codex asks nothing either")
#: The line a launch says while a shell-command guard is on.
GUARD_WARNING = f"a shell-command guard is on, and Codex keeps its live terminal: {UNSEEN}"
#: What the doctor says of Codex's terminal.
TERMINAL = ("a Codex Moxi started keeps its live terminal; with a shell-command guard on, a "
            "call that opens a plain shell is refused and the agent is told to run each "
            f"command directly; {UNSEEN}")
_LABELS = {event.event: event.label for event in (*codex_hooks.EVENTS,
                                                   *codex_hooks.TOOL_EVENTS)}


def command(_settings: Mapping[str, object], env: Mapping[str, str]) -> tuple[str, ...]:
    """`codex-acp`. npm installs it as a `.cmd` on Windows, which starts only by its path."""
    if sys.platform == "win32" and (found := shutil.which("codex-acp", path=env.get("PATH"))):
        return (found,)
    return ("codex-acp",)


def own_program(found: str) -> str:
    """The Codex the adapter is to start. The adapter passes it this launch's hooks as
    arguments, which npm's `codex.cmd` can't take, so the program behind that is named."""
    from moxi_turns.codex_appserver import native_program

    return native_program(found)


def _config(env: Mapping[str, str]) -> dict:
    from moxi_turns.opencode import config_content

    return config_content(env, variable=CONFIG_ENV)


def _without_outer_hooks(config: dict) -> dict:
    """`config` without the hooks a turns host put in it. A launch from a shell of an ACP
    Codex session inherits that session's object, and its host's hooks would refuse this
    one's calls once that host is gone."""
    hooks = config.get("hooks")
    if not isinstance(hooks, dict):
        return config
    state = hooks.get("state") if isinstance(hooks.get("state"), dict) else {}
    for event, label in _LABELS.items():
        groups = hooks.get(event)
        if not isinstance(groups, list):
            continue
        theirs = [n for n, group in enumerate(groups) if _is_host_hook(group)]
        # A host appends its own, so the person's keep the places their trust names.
        for n in reversed(theirs):
            groups.pop(n)
            state.pop(codex_hooks.hook_key(label, n, 0), None)
        if theirs and not groups:
            del hooks[event]
    return config


def _is_host_hook(group: object) -> bool:
    handlers = group.get("hooks") if isinstance(group, Mapping) else None
    return isinstance(handlers, list) and any(
        isinstance(one, Mapping) and codex_hooks.PING_SCRIPT in str(one.get("command"))
        # As `form_command` writes it for a POSIX shell and for PowerShell.
        and any(flag in str(one.get("command")) for flag in (" --hooks ", " '--hooks' "))
        for one in handlers)


def _table(config: dict, name: str) -> dict:
    value = config.get(name)
    if value is None:
        value = {}
        config[name] = value
    if not isinstance(value, dict):
        raise ValueError(f"{CONFIG_ENV}.{name} must be an object")
    return value


def _shell_guarded(guards) -> bool:
    return any(entry.step == "call" and entry.names("Bash", "execute") for entry in guards)


def process_config(launch: ProcessLaunch) -> ProcessConfig:
    """Lay Moxi's references over the exported object. A shell-command guard that is on
    makes the launch say `GUARD_WARNING`; what the exported object sets of Codex's own
    features goes through as given."""
    from moxi_turns.additions import codex_server

    config = _without_outer_hooks(_config(launch.env))
    mcp_servers = _table(config, "mcp_servers") if launch.servers else {}
    for name, spec in launch.servers.items():
        mcp_servers[name] = codex_server(spec)
    token_names = [spec.token_env for spec in launch.servers.values()
                   if spec.token_env is not None]
    if token_names:
        policy = _table(config, "shell_environment_policy")
        excluded = policy.get("exclude", [])
        if not isinstance(excluded, list) or not all(isinstance(item, str)
                                                     for item in excluded):
            raise ValueError(f"{CONFIG_ENV}.shell_environment_policy.exclude must be a list")
        policy["exclude"] = list(dict.fromkeys([*excluded, *token_names]))

    encoded = json.dumps(config, separators=(",", ":"))
    return ProcessConfig(
        env={CONFIG_ENV: encoded},
        unset=(CONFIG_ENV,),
        guard_warning=GUARD_WARNING if _shell_guarded(launch.guards) else None,
    )


def place(launch: HookLaunch) -> tuple[str, ...]:
    """Append turns' process-wide hooks and their per-launch trust to CODEX_CONFIG."""
    if not isinstance(launch.env, MutableMapping):
        raise HookUnplaced("the Codex launch environment cannot hold its hooks")
    if not launch.hooks_name:
        raise HookUnplaced("the Codex launch has no hook host name")
    launch.env.pop(codex_hooks.HOST_ENV, None)
    launch.env[codex_hooks.IPC_HOST_ENV] = launch.hooks_name
    config = _config(launch.env)
    hooks = _table(config, "hooks")
    state = hooks.get("state")
    if state is None:
        state = {}
        hooks["state"] = state
    if not isinstance(state, dict):
        raise HookUnplaced(f"{CONFIG_ENV}.hooks.state must be an object")
    for event, command_line, timeout in launch.commands:
        if event == "PreToolUse" and launch.pre_matcher is None:
            continue
        groups = hooks.get(event)
        if groups is None:
            groups = []
            hooks[event] = groups
        if not isinstance(groups, list):
            raise HookUnplaced(f"{CONFIG_ENV}.hooks.{event} must be a list")
        one = {"type": "command", "command": command_line, "timeout": timeout,
               "async": False}
        matcher = launch.pre_matcher if event == "PreToolUse" else None
        group = {"hooks": [one]}
        if matcher is not None:
            group["matcher"] = matcher
        index = len(groups)
        groups.append(group)
        label = _LABELS[event]
        state[codex_hooks.hook_key(label, index, 0)] = {
            "trusted_hash": codex_hooks.trusted_hash(label, one, matcher),
        }
    launch.env[CONFIG_ENV] = json.dumps(config, separators=(",", ":"))
    return ()


def reference(_name: str, _spec) -> Mapping[str, object]:
    """The server is carried in CODEX_CONFIG, not the ACP mcpServers array."""
    return {}


def tool_name(call: Mapping[str, object]) -> str | None:
    name = call.get("name")
    if isinstance(name, str) and name:
        return name
    title = call.get("title")
    if isinstance(title, str) and (title.startswith("mcp__")
                                   or title.startswith("collaboration")):
        return title
    return {"execute": "Bash", "edit": "apply_patch"}.get(call.get("kind"))


def tool_kind(tool: str) -> str:
    if tool == "Bash":
        return "execute"
    if tool == "apply_patch":
        return "edit"
    return "other"


def doctor_rows(env: Mapping[str, str]) -> Iterator[tuple[str, str, str]]:
    from moxi.config import ConfigError

    from moxi_turns import config as turns_config

    try:
        settings = turns_config.load(env)
    except ConfigError:
        settings = {}
    bundled = settings["acp.bundled_cli"] if "acp.bundled_cli" in settings else []
    use_bundled = isinstance(bundled, (list, tuple)) and "codex" in bundled
    # As a launch chooses it: the host sets or removes CODEX_PATH itself, whatever is
    # exported.
    env = {name: value for name, value in env.items() if name != PATH_ENV}
    argv = PROFILE.argv(settings, env) if use_bundled else ()
    program = argv[0] if argv else shutil.which("codex", path=env.get("PATH"))
    if not program:
        yield "ACP codex CLI", "off", "codex is not on PATH; use acp.bundled_cli or install it"
    yield "ACP codex terminal shells", "ok", TERMINAL
    yield ("ACP codex permissions", "ok",
           "a deny at a permission ask cancels the turn, for a shell command as for an edit")
    yield "ACP codex lost hook", "ok", LOST_HOOK
    yield ("ACP codex limits", "ok",
           "a Codex session over ACP gives no account rate limits, so turns and usage read "
           "none from it")


LOST_HOOK = ("the host checks turns' hook program before every prompt; if it is lost or fails "
             "in the middle of a turn, Codex runs a covered call with nothing judging it")


PROFILE = Profile(
    name="codex",
    title="Codex",
    command=command,
    tested="2.12.1",
    version_cmd=("codex-acp", "--version"),
    server_name="@agentclientprotocol/codex-acp",
    process_config=process_config,
    client_meta=AIR,
    system_prompt_blocks=True,
    start_context="hook",
    self_start=True,
    hooks=HookPath(systems=SYSTEMS, place=place,
                   shell="powershell" if sys.platform == "win32" else "posix"),
    hooks_all_sessions=True,
    own_cli=(PATH_ENV, "codex"),
    own_cli_program=own_program,
    mcp=Mcp(reference=reference, bridge=False, shell_filter=True),
    tool_name=tool_name,
    tool_kind=tool_kind,
    kind_tools={"edit": ("apply_patch",), "execute": ("Bash",),
                "other": (codex_hooks.EVERY_TOOL,)},
    hook_proof="a shell call is proved on macOS, Linux and Windows; a patch, an MCP call and "
               "a subagent's call on Linux",
    reject_fallback="cancel",
    pre_tool_complete=True,
    no_ask_modes=("agent-full-access",),
    idle_question_prompt=True,
    agents=("shell",),
    modes=MODES,
    doctor_rows=doctor_rows,
    guard_note=UNSEEN,
)


__all__ = ["AIR", "CONFIG_ENV", "GUARD_WARNING", "MODES", "PATH_ENV", "PROFILE", "SYSTEMS",
           "TERMINAL", "UNSEEN", "command", "doctor_rows", "own_program", "place",
           "process_config", "reference", "tool_kind", "tool_name"]
