"""Muse Code over ACP (`muse acp`): its profile, its per-launch hooks and its doctor rows.

Muse takes turns' hooks for one launch through a hook file of turns' own, named by
`-c managed_hooks_path=FILE`, which runs beside the person's and the project's hooks and
needs no folder trust. `-c hooks=` is never used: it replaces the person's hooks. A person
who names a `managed_hooks_path` or `managed_hooks_env_vars` in Muse's settings keeps
theirs: `place` copies that file's hooks into turns' own ahead of turns' hooks, and adds
turns' variables to their list. Settings or a file that can't be read place no hook.

Muse runs a hook command in `/bin/sh` on Linux and macOS and in `cmd.exe` on Windows, with
a cleared environment but for `managed_hooks_env_vars`. A hook that fails, or that Muse
drops, lets the call run, and Muse says nothing. So the ping itself refuses a call a deny
guard covers when the host gives no answer, and the host ends a turn whose agent works
before any of its hooks was heard (`AcpHost`).
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from collections.abc import Iterator, Mapping
from pathlib import Path

from .profiles import HookLaunch, HookPath, HookUnplaced, Mcp, Profile


#: The systems a deny was seen to stop every kind of call on.
SYSTEMS = ("darwin", "linux", "win32")
#: Muse's code for a prompt it refused because the session is busy, and its reason.
BUSY_CODE, BUSY_REASON = -32030, "runtime_busy"
#: Muse's code for a session another process holds.
IN_USE_CODE = -32021
#: The launcher's `session_mode` values, loosest first, and Muse's `mode` option for each.
MODES = {
    "allow-all": "allowAll",
    "on-request": "onRequest",
    "ask-unmatched": "promptUnmatched",
    "deny-unmatched": "denyUnmatched",
}
EXIT_CODES = {
    2: "it refused a flag it was started with",
    3: "its config or sign-in was refused; run `muse login`, or check its settings",
    5: ("its ACP mode is switched off, by Meta's remote switch; "
        "MUSE_EXPERIMENTAL_ACP=on in your own environment opens it"),
}
#: The variables turns' ping finds the host's address by.
HOOK_ENV = ("LOCALAPPDATA", "MOXI_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME",
            "XDG_RUNTIME_DIR", "XDG_STATE_HOME")
#: Muse's own override of the managed file; which of the two wins is not known.
OWN_PATH_ENV = "TBH_MANAGED_HOOKS_PATH"
TRUST_FLAG = "--trust-workspace"
HOOKS_FILE = "muse-hooks.json"


def command(_settings: Mapping[str, object], env: Mapping[str, str]) -> tuple[str, ...]:
    """`muse acp`. On Windows `muse` is a script that starts the newest `muse-bin-*.exe`
    beside it, and a script can't take the quotes in turns' flags, so that program is named
    itself."""
    if sys.platform == "win32" and (found := shutil.which("muse", path=env.get("PATH"))):
        programs = sorted(Path(found).parent.glob("muse-bin-*.exe"),
                          key=lambda p: p.stat().st_mtime)
        return (str(programs[-1]) if programs else found, "acp")
    return ("muse", "acp")


def settings_path(env: Mapping[str, str]) -> Path:
    """Muse's own settings file."""
    base = env.get("XDG_CONFIG_HOME")
    home = env.get("HOME") or env.get("USERPROFILE") or str(Path.home())
    return (Path(base) if base else Path(home) / ".config") / "muse" / "settings.json"


def _object(path: Path, what: str) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise HookUnplaced(f"{what} ({path}) does not read: {exc}") from exc
    if not isinstance(value, dict):
        raise HookUnplaced(f"{what} ({path}) is not a JSON object")
    return value


def place(launch: HookLaunch) -> tuple[str, ...]:
    """Write turns' hook file and return the flags that name it. Raises `HookUnplaced`
    where that would lose a hook or a variable of the person's."""
    if launch.env.get(OWN_PATH_ENV):
        raise HookUnplaced(f"{OWN_PATH_ENV} is set, and Muse takes one managed hook file")
    path = settings_path(launch.env)
    settings = _object(path, "Muse's settings file") if path.exists() else {}
    table: dict[str, list] = {}
    theirs = settings.get("managed_hooks_path")
    if theirs:
        own = Path(str(theirs)).expanduser()
        if not own.is_absolute():
            raise HookUnplaced(f"managed_hooks_path in {path} is not a full path")
        given = _object(own, "your managed hook file").get("hooks", {})
        if not isinstance(given, dict) or not all(isinstance(v, list) for v in given.values()):
            raise HookUnplaced(f"your managed hook file ({own}) has no table of hooks")
        table = {event: list(groups) for event, groups in given.items()}
    names = settings.get("managed_hooks_env_vars") or []
    if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
        raise HookUnplaced(f"managed_hooks_env_vars in {path} is not a list of names")
    for event, command, timeout in launch.commands:
        table.setdefault(event, []).append(
            {"hooks": [{"type": "command", "command": command, "timeout": timeout}]})
    from moxi.files import atomic_write

    out = Path(launch.hooks_dir) / HOOKS_FILE
    atomic_write(out, json.dumps({"hooks": table}, indent=1) + "\n", mode=0o600)
    names = list(dict.fromkeys([*names, *(n for n in HOOK_ENV if launch.env.get(n))]))
    return ("-c", f"managed_hooks_path={json.dumps(str(out))}",
            "-c", f"managed_hooks_env_vars={json.dumps(names)}")


def snapshot(launch: HookLaunch) -> bytes:
    """The exact managed hook file this launch placed."""
    path = Path(launch.hooks_dir) / HOOKS_FILE
    try:
        return path.read_bytes()
    except OSError as exc:
        raise HookUnplaced(f"turns' managed hook file ({path}) does not read: {exc}") from exc


def tool_input(tool: str, given: Mapping[str, object]) -> Mapping[str, object]:
    """A call's input as the guards read it: text typed into a live shell is a command."""
    if tool in ("bash_input", "powershell_input") and isinstance(given.get("chars"), str):
        return {**given, "command": given["chars"]}
    return given


def _meta(update: Mapping[str, object]) -> Mapping[str, object]:
    meta = update.get("_meta")
    own = meta.get("dev.muse") if isinstance(meta, Mapping) else None
    return own if isinstance(own, Mapping) else {}


def is_hook_run(update: Mapping[str, object]) -> bool:
    """Whether an update only reports that Muse ran a hook, which it sends as a tool call."""
    return _meta(update).get("unknownItemKind") == "hookRun"


def is_busy(error: Exception) -> bool:
    """Whether Muse refused a prompt because it is still busy, after a compaction."""
    data = getattr(error, "data", None)
    return getattr(error, "code", None) == BUSY_CODE and isinstance(data, Mapping) \
        and data.get("reason") == BUSY_REASON


def refused(error: Exception) -> str | None:
    """Why Muse refused to open a session, in plain words, or None."""
    if getattr(error, "code", None) == IN_USE_CODE:
        return "the session is open in another process; close it there first"
    if "log in" in str(error) or "logged in" in str(error):
        return "Muse is not signed in; run `muse login`"
    return None


def mcp_note(args: tuple[str, ...]) -> str | None:
    """What keeps Moxi's MCP servers from starting, where a launch doesn't trust its folder."""
    if TRUST_FLAG in args:
        return None
    return ("Muse starts MCP servers only in a trusted folder, and skips them without a "
            "word elsewhere: launch with trust_cwd on, or trust the folder in Muse")


def doctor_rows(env: Mapping[str, str]) -> Iterator[tuple[str, str, str]]:
    """Muse's own rows: (name, state, detail)."""
    if sys.platform.startswith("linux"):
        found = shutil.which("bwrap", path=env.get("PATH"))
        yield ("ACP muse sandbox", "ok" if found else "warn",
               "bubblewrap is installed" if found else
               "Muse's shell sandbox needs bubblewrap (bwrap), which is not on PATH")
    elif sys.platform == "win32":
        yield ("ACP muse sandbox", "ok",
               "Muse's first run may raise a Windows permission prompt, which holds a "
               "launch nobody watches: run `muse` once yourself first")
    yield ("ACP muse switch", "ok", f"exit 5 means {EXIT_CODES[5]}")
    yield ("ACP muse approvals", "ok",
           "in \"on request\" Muse's own reviewer can approve a call, one outside the "
           "sandbox included, without asking Moxi; an approval open when a session was "
           "closed is not asked again over ACP, and may wait in Muse's own screen")
    if env.get("META_API_KEY"):
        yield ("ACP muse API key", "warn",
               "META_API_KEY is set, but Moxi removes it from Muse launches; an account "
               "sign-in is required, so a key-only account cannot use Muse over ACP")
    try:
        path = settings_path(env)
        given = _object(path, "Muse's settings file") if path.exists() else {}
    except HookUnplaced as exc:
        yield "ACP muse contributor mode", "warn", str(exc)
        return
    mode = given.get("contributor_mode_enabled")
    said = {True: "on in Muse's settings", False: "off in Muse's settings"}.get(
        mode, "not set in Muse's settings; Muse turns it on for subscribers")
    yield "ACP muse contributor mode", "ok", f"{said}; Moxi leaves it as set"


PROFILE = Profile(
    name="muse",
    title="Muse",
    command=command,
    tested="1.5.1",
    version_cmd=("muse", "--version"),
    server_name="muse",
    instructions="first-prompt",
    start_context="hook",
    self_start=True,
    hooks=HookPath(systems=SYSTEMS, place=place,
                   shell="cmd-bare" if sys.platform == "win32" else "posix",
                   snapshot=snapshot),
    mcp=Mcp(bridge=False, stdin=True),
    tool_name=lambda call: call.get("name") if isinstance(call.get("name"), str) else None,
    tool_input=tool_input,
    reject_fallback="abort",
    pre_tool_complete=True,
    no_ask_modes=("allow-all",),
    agents=("shell", "subagent"),
    modes=MODES,
    is_busy=is_busy,
    is_noise=is_hook_run,
    refused=refused,
    exit_codes=EXIT_CODES,
    mcp_note=mcp_note,
    doctor_rows=doctor_rows,
    version_from_command=True,
)


__all__ = ["MODES", "PROFILE", "SYSTEMS", "doctor_rows", "is_busy", "is_hook_run", "mcp_note",
           "place", "refused", "settings_path", "snapshot", "tool_input"]
