"""slots' config, read through `moxi.config` at each use.

Keys:
- `tmux`: the tmux binary on Linux, macOS and WSL2, which `SETUP` turns into the absolute
  path every slots process uses;
- `tmux_conf`: a config file for the tmux server (None: the user's own);
- `max_slots`: the most slots the registry may hold (`max_slots()`);
- `wezterm`: the WezTerm binary on native Windows, recorded by `SETUP`;
- `wezterm_mux_server`: the `wezterm-mux-server.exe` beside it, recorded by `SETUP`;
- `windows_shell`: an optional absolute executable path for the Windows home shell
  (empty delegates to `COMSPEC`, then `cmd.exe`).

No slots process looks tmux or WezTerm up on PATH at run time. `tmux_path()`,
`wezterm_path()` and `mux_server_path()` return the recorded path only when it is
absolute and names an executable file; anything else raises `NotSetUp` naming
`moxi install slots`.
"""

from __future__ import annotations

import os
import re
import sys
from collections.abc import Mapping

from moxi.config import ConfigError, Schema, Settings, load

from .errors import TmuxError
from .model import HIGHEST, LOWEST
from .places import MODULE

SCHEMA_RESOURCE = "settings.toml"
#: The `by` that `SETUP` writes recorded binary paths under, in the core's settings history.
SETUP_BY = "slots setup"
#: The command that records the backend binary path again.
REINSTALL = f"moxi install {MODULE}"
#: The setting `SETUP` records the WezTerm mux server's absolute path in.
MUX_SERVER_KEY = "wezterm_mux_server"
#: How to set the Windows home shell right.
WINDOWS_SHELL_FIX = (f"set an absolute path to an executable with `moxi config set {MODULE} "
                     f"windows_shell PATH`, or `moxi config unset {MODULE} windows_shell` "
                     "to use COMSPEC, then cmd.exe")

_schema: Schema | None = None


def schema() -> Schema:
    """The module's schema, parsed once per process."""
    global _schema
    if _schema is None:
        _schema = Schema.from_resource(__package__, SCHEMA_RESOURCE)
    return _schema


def current() -> Settings:
    """The settings now. Raises `moxi.config.ConfigError` on a file that cannot be read."""
    return load(MODULE, schema())


class NotSetUp(TmuxError):
    """The backend executable's path cannot be read or does not name a program."""


class TmuxPathUnrecorded(NotSetUp):
    """Slots has no recorded absolute tmux path."""


class TmuxSettingsUnreadable(NotSetUp):
    """The settings error that kept slots from reading its tmux path."""

    def __init__(self, exc: ConfigError):
        super().__init__(f"slots' config cannot be read: {exc}")
        self.fix = exc.fix


_WIN_DRIVE_ABS = re.compile(r"^[A-Za-z]:[/\\]")


def _is_abs_path(value: str) -> bool:
    return os.path.isabs(value) or bool(_WIN_DRIVE_ABS.match(value))


def _is_runnable(path: str) -> bool:
    if not os.path.isfile(path):
        return False
    if sys.platform == "win32":
        return True
    return os.access(path, os.X_OK)


def tmux_path() -> str:
    """The recorded absolute path of tmux. Raises `NotSetUp` when the setting is not an
    absolute path to an executable file, or the config file cannot be read."""
    try:
        value = current()["tmux"]
    except ConfigError as exc:
        raise TmuxSettingsUnreadable(exc) from None
    if not os.path.isabs(value):
        raise TmuxPathUnrecorded(f"tmux's path is not recorded (the setting reads {value!r}); "
                                 f"run `{REINSTALL}` to record it")
    if not (os.path.isfile(value) and os.access(value, os.X_OK)):
        raise NotSetUp(f"the recorded tmux, {value}, is not an executable file; run "
                       f"`{REINSTALL}` to look it up again")
    return value


def wezterm_path() -> str:
    """The recorded absolute path of WezTerm. Raises `NotSetUp` when the setting is not
    an absolute path to an executable file, or the config file cannot be read."""
    try:
        value = current()["wezterm"]
    except ConfigError as exc:
        raise NotSetUp(f"slots' config cannot be read: {exc}") from None
    if not _is_abs_path(value):
        raise NotSetUp(f"wezterm's path is not recorded (the setting reads {value!r}); "
                       f"run `{REINSTALL}` to record it")
    if not _is_runnable(value):
        raise NotSetUp(f"the recorded wezterm, {value}, is not an executable file; run "
                       f"`{REINSTALL}` to look it up again")
    return value


def sibling_mux_server(wezterm_exe: str) -> str | None:
    """The sibling `wezterm-mux-server.exe` (or `wezterm-mux-server`) beside
    `wezterm_exe`, or None when absent."""
    parent_dir = os.path.dirname(wezterm_exe)
    candidates = ["wezterm-mux-server.exe"]
    if sys.platform != "win32":
        candidates.append("wezterm-mux-server")
    for name in candidates:
        candidate = os.path.join(parent_dir, name)
        if _is_runnable(candidate):
            return candidate
    return None


def mux_server_path() -> str:
    """The recorded absolute path of the WezTerm mux server; while none is recorded, the
    one beside the recorded `wezterm` binary. Raises `NotSetUp` when neither names an
    executable file, or the config file cannot be read."""
    try:
        value = current()[MUX_SERVER_KEY]
    except ConfigError as exc:
        raise NotSetUp(f"slots' config cannot be read: {exc}") from None
    if not value:
        exe = wezterm_path()
        found = sibling_mux_server(exe)
        if found is None:
            raise NotSetUp(f"wezterm-mux-server.exe was not found beside {exe}; install a "
                           f"full WezTerm release and run `{REINSTALL}`")
        return found
    if not _is_abs_path(value):
        raise NotSetUp(f"wezterm-mux-server.exe's path is not recorded (the setting reads "
                       f"{value!r}); run `{REINSTALL}` to record it")
    if not _is_runnable(value):
        raise NotSetUp(f"the recorded wezterm-mux-server.exe, {value}, is not an executable "
                       f"file; install a full WezTerm release and run `{REINSTALL}`")
    return value


#: The setting that caps how many slots there may be.
MAX_SLOTS_KEY = "max_slots"


def max_slots() -> tuple[int, int | None]:
    """`max_slots` now: the cap used, and the value written when it lies outside 1 to 999
    and was read as the nearest end (else None). A value below 1 is read as 1 and one
    above 999 as 999, never as unset, so a mistyped value can't lift the cap. Raises
    `NotSetUp` when the config file cannot be read, as `tmux_path` does."""
    try:
        written = int(current()[MAX_SLOTS_KEY])
    except ConfigError as exc:
        raise NotSetUp(f"slots' config cannot be read: {exc}") from None
    used = min(max(written, LOWEST), HIGHEST)
    return used, None if used == written else written


def tmux_conf() -> str | None:
    """The tmux server's config file, or None for the user's own usual config."""
    value = current()["tmux_conf"]
    return str(value) if value else None


def windows_shell() -> str | None:
    """The configured Windows home shell path, or None when unset."""
    value = current()["windows_shell"]
    return str(value) if value else None


def windows_shell_problem() -> str | None:
    """What is wrong with the `windows_shell` setting, or None when it is empty or names
    an executable file. The config refuses a relative path itself, so that one comes
    back as the config error naming it."""
    try:
        configured = windows_shell()
    except ConfigError as exc:
        return f"slots' config cannot be read: {exc}"
    if not configured:
        return None
    if not os.path.isfile(configured):
        return f"the windows_shell setting names {configured}, which is not found"
    if not _is_runnable(configured):
        return f"the windows_shell setting names {configured}, which is not executable"
    return None


def resolved_windows_shell(env: Mapping[str, str] | None = None) -> tuple[str, str]:
    """The resolved Windows home shell executable and where it came from:
    `windows_shell` when set, else `COMSPEC`, else `cmd.exe`."""
    configured = windows_shell()
    if configured:
        return configured, "windows_shell setting"
    source = os.environ if env is None else env
    for key, val in source.items():
        if key.upper() == "COMSPEC" and val.strip():
            return val.strip(), "COMSPEC"
    return "cmd.exe", "default"


__all__ = ["SCHEMA_RESOURCE", "SETUP_BY", "REINSTALL", "MUX_SERVER_KEY", "WINDOWS_SHELL_FIX",
           "MAX_SLOTS_KEY", "NotSetUp", "schema", "current", "tmux_path", "wezterm_path",
           "sibling_mux_server", "mux_server_path", "max_slots", "tmux_conf",
           "windows_shell", "windows_shell_problem", "resolved_windows_shell"]
