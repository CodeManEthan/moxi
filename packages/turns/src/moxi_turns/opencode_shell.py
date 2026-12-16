"""OpenCode's agent-shell selector and bare-command lookup.

The mirror is pinned to OpenCode 1.18.34's ``Shell.acceptable(cfg.shell)`` order. The
resolved ``shell`` comes from ``opencode debug config``. OpenCode versions outside that
pin, an unreadable config, or a shell value the mirror cannot identify use the OS
default dialect: PowerShell on Windows and POSIX elsewhere.

The lookup runs in the selected shell itself: ``command -v moxi`` in a POSIX shell,
``Get-Command moxi`` in PowerShell, or ``where moxi`` in cmd. Only one absolute
application path is accepted; aliases, functions and every failed lookup are unavailable.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from collections.abc import Mapping
from pathlib import PurePath

from . import codex_shell

PINNED_VERSION = "1.18.34"
CONFIG_WAIT_S = 5.0
ARGS = {
    codex_shell.POSIX: ("-c",),
    codex_shell.POWERSHELL: ("-Command",),
    codex_shell.CMD: ("/c",),
}


def _system() -> str:
    return "windows" if os.name == "nt" else "macos" if sys.platform == "darwin" \
        else "linux"


def _kind(path: str) -> str | None:
    name = PurePath(path.replace("\\", "/")).name.lower()
    if name.endswith(".exe"):
        name = name[:-4]
    if name in {"sh", "bash", "zsh"}:
        return codex_shell.POSIX
    if name in {"pwsh", "powershell"}:
        return codex_shell.POWERSHELL
    if name == "cmd":
        return codex_shell.CMD
    return None


def _find(value: str, env: Mapping[str, str], *, which=shutil.which,
          isfile=os.path.isfile) -> str | None:
    if os.path.isabs(value) or (len(value) > 2 and value[1:3] in {":\\", ":/"}):
        return value if isfile(value) else None
    path = next((item for key, item in env.items() if key.lower() == "path"), None)
    return which(value, path=path)


def _selected(value: object, env: Mapping[str, str], *, which=shutil.which,
              isfile=os.path.isfile) -> codex_shell.HookShell | None:
    if not isinstance(value, str) or not value.strip():
        return None
    program = _find(value, env, which=which, isfile=isfile)
    kind = _kind(value)
    if program is None or kind is None:
        return None
    return codex_shell.HookShell(kind, program, ARGS[kind])


def default_shell(env: Mapping[str, str], *, system: str | None = None,
                  which=shutil.which) -> codex_shell.HookShell:
    """The total fallback when OpenCode's pinned shell choice cannot be read."""
    system = _system() if system is None else system
    path = next((item for key, item in env.items() if key.lower() == "path"), None)
    if system == "windows":
        program = which("powershell", path=path) or "powershell.exe"
        return codex_shell.HookShell(codex_shell.POWERSHELL, program,
                                     ARGS[codex_shell.POWERSHELL])
    return codex_shell.HookShell(codex_shell.POSIX, "/bin/sh", ARGS[codex_shell.POSIX])


def pinned_shell(config: Mapping[str, object], env: Mapping[str, str], *,
                 system: str | None = None, which=shutil.which,
                 isfile=os.path.isfile) -> codex_shell.HookShell | None:
    """Mirror OpenCode 1.18.34's configured, process-shell and OS fallback order."""
    system = _system() if system is None else system
    selected = _selected(config.get("shell"), env, which=which, isfile=isfile)
    if selected is not None:
        return selected
    selected = _selected(env.get("SHELL"), env, which=which, isfile=isfile)
    if selected is not None:
        return selected
    names = (("powershell", "pwsh", "bash", "cmd") if system == "windows" else
             ("zsh", "bash", "sh") if system == "macos" else ("bash", "sh"))
    for name in names:
        selected = _selected(name, env, which=which, isfile=isfile)
        if selected is not None:
            return selected
    return None


def _config(binary: str, env: Mapping[str, str], *, run=subprocess.run,
            timeout_s: float = CONFIG_WAIT_S) -> dict | None:
    try:
        proc = run([binary, "debug", "config"], capture_output=True, text=True,
                   env=dict(env), timeout=timeout_s, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    try:
        value = json.loads(proc.stdout)
    except (TypeError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def command_lookup(binary: str, version: str, env: Mapping[str, str] | None = None, *,
                   config_run=subprocess.run, lookup_run=None,
                   system: str | None = None, which=shutil.which,
                   isfile=os.path.isfile) -> codex_shell.CommandLookup:
    """Resolve bare ``moxi`` in the shell an OpenCode agent command will use."""
    effective = dict(os.environ if env is None else env)
    version_parts = version.split(maxsplit=1)
    config = _config(binary, effective, run=config_run) \
        if version_parts and version_parts[0] == PINNED_VERSION else None
    shell = pinned_shell(config, effective, system=system, which=which, isfile=isfile) \
        if config is not None else None
    if shell is None:
        shell = default_shell(effective, system=system, which=which)
    return codex_shell.lookup_moxi(shell, effective, run=lookup_run)


opencode_command_lookup = command_lookup


__all__ = [
    "ARGS", "CONFIG_WAIT_S", "PINNED_VERSION", "command_lookup", "default_shell",
    "opencode_command_lookup", "pinned_shell",
]
