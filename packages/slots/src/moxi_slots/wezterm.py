"""The WezTerm adapter for native Windows slots.

Every `wezterm cli` call slots makes goes through `cli()` here, which always passes
`--config-file <server config> cli --no-auto-start` (never `--prefer-mux` and never a
domain flag), strips every Windows terminal-owned variable (`trampoline.is_windows_term_name`)
and sets `WEZTERM_UNIX_SOCKET` to the reserved socket path under slots' runtime directory.

The reserved socket path is `<runtime_dir("slots")>/wezterm.sock` and must be shorter
than `moxi.paths.SOCKET_MAX` (100 bytes in UTF-8), with no fallback directory.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from moxi import files, paths, proc
from moxi.doctor import Row

from . import places, registry, runs, server, settings, support
from .errors import RegistryError, TmuxError, TryAgain
from .model import (ENDED, FREE, MISSING, OCCUPIED, Drift, Ended, Hold, Job, Listing,
                    PaneUse, Placed, Slot, launchable)
from .panes import ServerNow
from .registry import BackendRow, ProcRef, Registry
from .support import Support
from .trampoline import strip_windows_term_names

#: The WezTerm unix domain name slots owns in both generated Lua configs.
DOMAIN = "moxi-slots"
#: The title given to each slot's persistent home shell tab.
HOME_TITLE = "moxi-home"
#: Workspace name prefix for slots (`moxi-slot-1` .. `moxi-slot-999`).
WORKSPACE_PREFIX = "moxi-slot-"
#: Workspace name for detached jobs.
JOBS_WORKSPACE = "moxi-jobs"
#: Minimum stable WezTerm release (`YYYYMMDD-HHMMSS` prefix).
FLOOR = (20240203, 110809)
FLOOR_TEXT = "20240203-110809-5046fc22"
#: Minimum Windows 10 build with ConPTY support.
CONPTY_MIN_BUILD = 17763
#: CLI subcommands probed at setup and by doctor.
REQUIRED_SUBCOMMANDS = ("list", "list-clients", "spawn", "activate-pane", "get-text",
                        "send-text", "set-tab-title", "kill-pane")
#: The flags slots passes, by subcommand, probed in each one's `--help` at setup and by
#: doctor. The flags `cli_argv` passes to `cli` itself are probed in `cli --help`.
REQUIRED_FLAGS: dict[str, tuple[str, ...]] = {
    "list": ("--format",),
    "list-clients": ("--format",),
    "spawn": ("--new-window", "--workspace", "--cwd", "--pane-id"),
    "activate-pane": ("--pane-id",),
    "get-text": ("--pane-id", "--escapes"),
    "send-text": ("--pane-id", "--no-paste"),
    "set-tab-title": ("--pane-id",),
    "kill-pane": ("--pane-id",),
}
#: Seconds an ordinary WezTerm CLI call gets.
CLI_TIMEOUT_S = 5.0
#: Seconds a ping / health probe gets.
PING_TIMEOUT_S = 2.0
#: Seconds the doctor gives each run worker's ping; all of them share `PING_TIMEOUT_S`.
WORKER_PING_TIMEOUT_S = 0.5
#: Per-call timeout for a watcher home move so up to three tries fit within five seconds.
MOVE_CALL_TIMEOUT_S = 1.5
#: Seconds a launch placed in a slot (its token written, no child, no outcome, no end)
#: reads occupied, so no second launch takes the slot while the first is placed.
LAUNCH_IN_FLIGHT_S = 60.0
#: Core IPC endpoint name for the server wrapper's watcher.
WATCHER_ENDPOINT = "server"
#: Console script for the Windows run and job worker.
RUN_SCRIPT = "moxi-slots-run"
#: Markers in stderr indicating no mux server answers on the reserved socket.
_NO_SERVER = ("no such file", "cannot find the file", "connection refused",
              "failed to connect", "broken pipe", "not found", "os error 2",
              "os error 10061", "no server", "unable to connect", "is not running")

_WORKSPACE_RE = re.compile(r"moxi-slot-([1-9][0-9]{0,2})")
_VERSION_RE = re.compile(r"wezterm\s+(\d{8})-(\d{6})(?:-\S+)?", re.IGNORECASE)

#: Install hints printed when WezTerm is absent on native Windows.
INSTALL_INSTRUCTIONS = (
    "install WezTerm " + FLOOR_TEXT + " or newer using one of:\n"
    "  - winget install wez.wezterm\n"  # noqa: MX6 -- Windows
    "  - scoop bucket add extras && scoop install wezterm\n"  # noqa: MX6 -- Windows
    "  - portable zip from https://github.com/wezterm/wezterm/releases "
    "(put wezterm.exe and wezterm-mux-server.exe on PATH, or run "
    "`moxi config set slots wezterm <path-to-wezterm.exe>`)\n"
    f"then run `{settings.REINSTALL}` again"
)


class SocketTooLong(TmuxError):
    """The reserved WezTerm socket path reaches or exceeds `moxi.paths.SOCKET_MAX`."""


@dataclass(frozen=True)
class CliResult:
    """One completed WezTerm CLI call."""

    args: tuple[str, ...]
    code: int
    out: str
    err: str
    #: The call got no answer within its timeout (`code` is then -1).
    timed_out: bool = False

    @property
    def ok(self) -> bool:
        return self.code == 0


@dataclass(frozen=True)
class Version:
    """What `wezterm --version` reported and whether it meets the floor. `ran` is False
    when WezTerm did not run or gave no answer, so no version was read at all."""

    text: str
    ok: bool
    ran: bool = True


@dataclass(frozen=True)
class WezPane:
    """One pane row from `wezterm cli list --format json`."""

    window_id: str
    tab_id: str
    pane_id: str
    workspace: str
    tab_title: str
    title: str
    cols: int
    rows: int
    is_active: bool = False


@dataclass(frozen=True)
class WezClient:
    """One client row from `wezterm cli list-clients --format json`."""

    pid: int | None
    workspace: str
    focused_pane_id: str | None
    idle_s: float | None


@dataclass(frozen=True)
class HomeRead:
    """What the process read says about one home pane.

    `idle` is true only when the matched home shell has no live direct child. `why`
    names a read that could not tell. `children` names the direct children that make a
    conclusive read busy, so doctor can expose a shell setup that stays busy forever.
    `unmatched` is true when no mux child carries the pane: its shell exited and the
    pane is held, or `WEZTERM_PANE` was changed in it.
    """

    idle: bool
    why: str | None = None
    children: tuple[str, ...] = ()
    unmatched: bool = False


def workspace_name(number: int) -> str:
    return f"{WORKSPACE_PREFIX}{number}"


def workspace_number(workspace: str) -> int | None:
    """The slot number of `moxi-slot-<n>` (1..999), or None for any other workspace."""
    found = _WORKSPACE_RE.fullmatch(workspace)
    return int(found.group(1)) if found else None


def reserved_socket(socket_path: Path | None = None) -> str:
    """The reserved WezTerm socket path, verified to be shorter than `paths.SOCKET_MAX`
    (100 bytes UTF-8). Raises `SocketTooLong` with no fallback directory."""
    path = places.wezterm_socket() if socket_path is None else socket_path
    text = str(path)
    byte_len = len(text.encode("utf-8"))
    # Windows AF_UNIX allows 108 bytes; slots holds the core's paths.SOCKET_MAX (100) bound.
    if byte_len >= paths.SOCKET_MAX:
        raise SocketTooLong(
            f"the reserved WezTerm socket path {text!r} is {byte_len} UTF-8 bytes, "
            f"which reaches or exceeds the {paths.SOCKET_MAX}-byte limit; set a shorter "
            "MOXI_HOME or MOXI_SLOTS_RUNTIME_DIR"
        )
    return text


def _lua_string(value: str) -> str:
    escaped = (value.replace("\\", "\\\\")
               .replace('"', '\\"')
               .replace("\n", "\\n")
               .replace("\r", "\\r")
               .replace("\t", "\\t")
               .replace("\0", "\\0"))
    return f'"{escaped}"'


def server_config_lua(socket_path: str, shell: str, default_cwd: str) -> str:
    """The generated WezTerm mux server Lua config. Loads no user config and sets no
    event handlers."""
    return "\n".join([
        "-- Generated by moxi slots; edits here are overwritten by setup or server start.",
        "return {",
        "  unix_domains = {",
        "    {",
        f"      name = {_lua_string(DOMAIN)},",
        f"      socket_path = {_lua_string(socket_path)},",
        "      no_serve_automatically = true,",
        "    },",
        "  },",
        f"  default_prog = {{ {_lua_string(shell)} }},",
        f"  default_cwd = {_lua_string(default_cwd)},",
        "  set_environment_variables = {},",
        '  exit_behavior = "Hold",',
        "}",
        "",
    ])


def gui_config_lua(socket_path: str, server_conf_path: str, gui_conf_path: str) -> str:
    """The generated WezTerm GUI Lua config.

    Writes no home path: only slots' own two config file paths and the reserved socket.
    At GUI start it looks up the user's own WezTerm config in WezTerm's lookup order,
    loads it inside `pcall`, and overrides only `unix_domains` and `default_domain`.
    """
    return "\n".join([
        "-- Generated by moxi slots; edits here are overwritten by setup or server start.",
        'local wezterm = require("wezterm")',
        'local sep = package.config:sub(1, 1)',
        'local path_sep = (sep == "\\\\") and ";" or ":"',
        f"local own_server = {_lua_string(server_conf_path)}",
        f"local own_gui = {_lua_string(gui_conf_path)}",
        "",
        "local function norm(p)",
        '  if not p then return "" end',
        '  local out = p:gsub("/", "\\\\")',
        '  if sep == "\\\\" then out = out:lower() end',
        "  return out",
        "end",
        "",
        "local function is_own(p)",
        "  local n = norm(p)",
        "  return n == norm(own_server) or n == norm(own_gui)",
        "end",
        "",
        "local function readable(p)",
        '  if not p or p == "" then return false end',
        '  local fh = io.open(p, "r")',
        "  if fh then fh:close(); return true end",
        "  return false",
        "end",
        "",
        "local function dirname(p)",
        '  return p:match("^(.*)[/\\\\][^/\\\\]+$") or "."',
        "end",
        "",
        "local function find_user_config()",
        '  local env_file = os.getenv("WEZTERM_CONFIG_FILE")',
        '  if env_file and env_file ~= "" and not is_own(env_file) and readable(env_file) then',
        "    return env_file",
        "  end",
        "  if wezterm.executable_dir then",
        '    local portable = wezterm.executable_dir .. sep .. "wezterm.lua"',
        "    if readable(portable) then return portable end",
        "  end",
        "  if wezterm.home_dir then",
        '    local dot = wezterm.home_dir .. sep .. ".wezterm.lua"',
        "    if readable(dot) then return dot end",
        "  end",
        '  local xdg = os.getenv("XDG_CONFIG_HOME")',
        '  if xdg and xdg ~= "" then',
        '    local p = xdg .. sep .. "wezterm" .. sep .. "wezterm.lua"',
        "    if readable(p) then return p end",
        "  elseif wezterm.home_dir then",
        '    local p = wezterm.home_dir .. sep .. ".config" .. sep .. "wezterm" .. sep .. "wezterm.lua"',
        "    if readable(p) then return p end",
        "  end",
        '  local dirs = os.getenv("XDG_CONFIG_DIRS")',
        '  if dirs and dirs ~= "" then',
        '    for dir in dirs:gmatch("[^" .. path_sep .. "]+") do',
        '      local p = dir .. sep .. "wezterm" .. sep .. "wezterm.lua"',
        "      if readable(p) then return p end",
        "    end",
        "  end",
        "  return nil",
        "end",
        "",
        "local config = {}",
        "local user_file = find_user_config()",
        "if user_file then",
        "  local user_dir = dirname(user_file)",
        '  package.path = user_dir .. sep .. "?.lua;" .. user_dir .. sep .. "?" .. sep .. "init.lua;" .. package.path',
        "  local ok, loaded = pcall(dofile, user_file)",
        '  if ok and type(loaded) == "table" then',
        "    config = loaded",
        "  end",
        "end",
        "",
        "config.unix_domains = {",
        "  {",
        f"    name = {_lua_string(DOMAIN)},",
        f"    socket_path = {_lua_string(socket_path)},",
        "    no_serve_automatically = true,",
        "  },",
        "}",
        f"config.default_domain = {_lua_string(DOMAIN)}",
        "config.default_workspace = nil",
        "return config",
        "",
    ])


def _norm_compare(path: str) -> str:
    return path.replace("/", "\\").lower()


def find_user_config(env: Mapping[str, str] | None = None, *,
                     wezterm_exe: str | None = None,
                     home_dir: str | None = None,
                     server_conf: str | None = None,
                     gui_conf: str | None = None) -> str | None:
    """The user WezTerm config file that the generated GUI config would load, in
    WezTerm's lookup order, or None when none is readable."""
    source = os.environ if env is None else env
    own = {
        _norm_compare(server_conf or str(places.wezterm_server_conf())),
        _norm_compare(gui_conf or str(places.wezterm_gui_conf())),
    }
    candidates: list[str] = []
    env_file = ""
    for key, val in source.items():
        if key.upper() == "WEZTERM_CONFIG_FILE" and val:
            env_file = val
            break
    if env_file and _norm_compare(env_file) not in own:
        candidates.append(env_file)
    if wezterm_exe:
        candidates.append(os.path.join(os.path.dirname(wezterm_exe), "wezterm.lua"))
    if home_dir is None:
        try:
            home_dir = str(paths.home(source))
        except LookupError:
            home_dir = None
    if home_dir:
        candidates.append(os.path.join(home_dir, ".wezterm.lua"))
    xdg_home = ""
    for key, val in source.items():
        if key.upper() == "XDG_CONFIG_HOME" and val:
            xdg_home = val
            break
    if xdg_home:
        candidates.append(os.path.join(xdg_home, "wezterm", "wezterm.lua"))
    elif home_dir:
        candidates.append(os.path.join(home_dir, ".config", "wezterm", "wezterm.lua"))
    xdg_dirs = ""
    for key, val in source.items():
        if key.upper() == "XDG_CONFIG_DIRS" and val:
            xdg_dirs = val
            break
    if xdg_dirs:
        sep = ";" if ";" in xdg_dirs or sys.platform == "win32" else ":"
        for entry in xdg_dirs.split(sep):
            if entry:
                candidates.append(os.path.join(entry, "wezterm", "wezterm.lua"))
    for candidate in candidates:
        if os.path.isfile(candidate):
            return candidate
    return None


def _write_if_changed(path: Path, text: str) -> bool:
    """Write `text` to `path` only when missing or different, avoiding reloads of an
    attached WezTerm GUI watching the config directory."""
    try:
        if path.read_text(encoding="utf-8") == text:
            return False
    except OSError:
        pass
    files.atomic_write(path, text)
    return True


def ensure_configs(*, shell: str | None = None,
                   default_cwd: str | None = None) -> tuple[Path, Path]:
    """Ensure the generated server and GUI Lua configs exist and match current settings.
    Rewrites a file only when its text changed."""
    socket_path = reserved_socket()
    if shell is None:
        shell, _ = settings.resolved_windows_shell()
    if default_cwd is None:
        try:
            default_cwd = str(paths.home())
        except LookupError:
            default_cwd = os.path.expanduser("~")
    places.config_dir(create=True)
    server_conf = places.wezterm_server_conf()
    gui_conf = places.wezterm_gui_conf()
    _write_if_changed(server_conf, server_config_lua(socket_path, shell, default_cwd))
    _write_if_changed(gui_conf, gui_config_lua(socket_path, str(server_conf), str(gui_conf)))
    return server_conf, gui_conf


def cli_env(socket_path: str, env: Mapping[str, str] | None = None) -> dict[str, str]:
    """Environment for every `wezterm cli` call: every Windows terminal-owned variable
    stripped, and `WEZTERM_UNIX_SOCKET` set to `socket_path`."""
    source = os.environ if env is None else env
    cleaned = strip_windows_term_names(source)
    cleaned["WEZTERM_UNIX_SOCKET"] = socket_path
    return cleaned


def cli_argv(wezterm_exe: str, server_conf: str, args: Sequence[str]) -> list[str]:
    """The one argv shape for every `wezterm cli` call slots makes: always
    `--config-file <server_conf> cli --no-auto-start`, never `--prefer-mux` and never a
    domain flag."""
    return [wezterm_exe, "--config-file", server_conf, "cli", "--no-auto-start", *args]


def cli_flags() -> list[str]:
    """The flags `cli_argv` passes to `cli` itself, after `cli`."""
    argv = cli_argv("wezterm", "server.lua", [])
    return argv[argv.index("cli") + 1:]


def _run(argv: list[str], timeout_s: float, env: Mapping[str, str],
         stdin_data: str | bytes | None = None) -> subprocess.CompletedProcess:
    """The one place a WezTerm subprocess starts."""
    return proc.run(argv, timeout_s=timeout_s, env=env, stdin_data=stdin_data)


def _text(data: bytes | str | None) -> str:
    if data is None:
        return ""
    return data if isinstance(data, str) else data.decode("utf-8", "replace")


def no_server(err: str) -> bool:
    """Whether WezTerm CLI stderr says nothing answers on the reserved socket."""
    low = err.lower()
    return any(marker in low for marker in _NO_SERVER)


def cli(*args: str, timeout_s: float = CLI_TIMEOUT_S,
        stdin_data: str | bytes | None = None, check: bool = True,
        wezterm_exe: str | None = None, server_conf: str | None = None,
        socket_path: str | None = None) -> CliResult:
    """Run one `wezterm cli` call through the single CLI rule.

    Every WezTerm CLI call in slots (adapter, watcher, slot creation, job worker tab
    removal, setup feature probe, doctor) goes through this function. With `check`
    False it never raises for the call itself: a call that gets no answer within
    `timeout_s` or cannot be run returns a result with code -1 and the reason in `err`,
    `timed_out` telling the two apart.
    """
    exe = settings.wezterm_path() if wezterm_exe is None else wezterm_exe
    sock = reserved_socket() if socket_path is None else socket_path
    conf = str(places.wezterm_server_conf()) if server_conf is None else server_conf
    argv = cli_argv(exe, conf, args)
    env = cli_env(sock)
    try:
        done = _run(argv, timeout_s, env, stdin_data=stdin_data)
    except subprocess.TimeoutExpired:
        words = (f"wezterm cli {args[0] if args else ''} got no answer on {sock} "
                 f"within {timeout_s:g} s")
        if not check:
            return CliResult(tuple(args), -1, "", words, timed_out=True)
        raise TryAgain(words) from None
    except OSError as exc:
        words = (f"wezterm could not be run ({exe}: {exc}); run "
                 f"`{settings.REINSTALL}` to look it up again")
        if not check:
            return CliResult(tuple(args), -1, "", words)
        raise TmuxError(words) from None
    result = CliResult(tuple(args), done.returncode, _text(done.stdout), _text(done.stderr))
    if not check or result.ok:
        return result
    err = result.err.strip()
    if no_server(err):
        raise TryAgain(f"no slots WezTerm mux server answers on {sock}: {err}")
    raise TmuxError(f"wezterm cli {args[0] if args else ''} failed (exit {result.code}): "
                    f"{err or 'no message'}")


def _raise_unanswered(result: CliResult) -> None:
    """Raise for a `check=False` call that got no answer in time (`TryAgain`) or could
    not be run (`TmuxError`); a call that ran, whatever its exit, passes."""
    if result.code != -1:
        return
    if result.timed_out:
        raise TryAgain(result.err)
    raise TmuxError(result.err)


def judge_version(text: str) -> Version:
    """Judge `wezterm --version` output against the `FLOOR` release."""
    cleaned = text.strip()
    found = _VERSION_RE.search(cleaned)
    if not found:
        return Version(cleaned or "no output", ok=False)
    stamp = (int(found.group(1)), int(found.group(2)))
    return Version(cleaned, ok=stamp >= FLOOR)


def version(path: str, *, timeout_s: float = CLI_TIMEOUT_S) -> Version:
    """Run `<path> --version` and judge it against `FLOOR`. Never raises."""
    try:
        done = _run([path, "--version"], timeout_s, strip_windows_term_names(os.environ))
    except subprocess.TimeoutExpired:
        return Version(f"{path} --version gave no answer within {timeout_s:g} s", ok=False,
                       ran=False)
    except OSError as exc:
        return Version(f"{path} could not be run: {exc}", ok=False, ran=False)
    if done.returncode != 0:
        return Version(f"{path} --version exited {done.returncode}: "
                       f"{_text(done.stderr).strip() or 'no message'}", ok=False, ran=False)
    return judge_version(_text(done.stdout))


@dataclass(frozen=True)
class Features:
    """What the feature probe found. `missing` names each required subcommand absent
    from `cli --help`, and each `<subcommand> <flag>` (`cli <flag>` for `cli` itself)
    absent from that subcommand's own `--help`. `unread` says why a `--help` could not
    be read, None when every one was: `retry` when it got no answer in time,
    `runnable` False when WezTerm could not be run at all."""

    missing: tuple[str, ...] = ()
    unread: str | None = None
    retry: bool = False
    runnable: bool = True

    @property
    def ok(self) -> bool:
        return not self.missing and self.unread is None


def _has_word(text: str, word: str) -> bool:
    return re.search(rf"(?m)(?<![\w-]){re.escape(word)}(?![\w-])", text) is not None


def probe_features(*, wezterm_exe: str | None = None, server_conf: str | None = None,
                   socket_path: str | None = None) -> Features:
    """Probe through `cli()` that `cli --help` lists every `REQUIRED_SUBCOMMANDS` and
    the flags `cli_argv` passes after `cli`, then that each subcommand's `--help` names
    the flags `REQUIRED_FLAGS` gives it: one call each, each with `CLI_TIMEOUT_S`,
    stopping at a missing subcommand or flag in `cli --help` and at the first call that
    gets no answer or cannot be run."""
    missing: list[str] = []
    for sub, flags in (("", cli_flags()), *REQUIRED_FLAGS.items()):
        args = (sub, "--help") if sub else ("--help",)
        result = cli(*args, timeout_s=CLI_TIMEOUT_S, check=False,
                     wezterm_exe=wezterm_exe, server_conf=server_conf,
                     socket_path=socket_path)
        if result.code == -1:
            if result.timed_out:
                return Features(tuple(missing), result.err, retry=True)
            return Features(tuple(missing), result.err, runnable=False)
        if not result.ok:
            said = (result.err.strip() or result.out.strip()).splitlines()
            return Features(tuple(missing),
                            f"wezterm cli {' '.join(args)} exited {result.code}: "
                            f"{said[0] if said else 'no message'}")
        haystack = result.out + "\n" + result.err
        if not sub:
            missing += [s for s in REQUIRED_SUBCOMMANDS if not _has_word(haystack, s)]
        missing += [f"{sub or 'cli'} {flag}" for flag in flags
                    if not _has_word(haystack, flag)]
        if not sub and missing:
            return Features(tuple(missing))
    return Features(tuple(missing))


def home_hash() -> str:
    """Stable 8-hex-digit hash of slots' runtime directory for the GUI window class."""
    resolved = os.path.normcase(os.path.realpath(places.runtime_dir()))
    return hashlib.sha256(os.fsencode(resolved)).hexdigest()[:8]


def attach_class() -> str:
    return f"moxi.slots.{home_hash()}"


def attach_argv_for(number: int, *, wezterm_exe: str | None = None,
                    gui_conf: str | None = None) -> list[str]:
    """The attach argv for slot `number` on native Windows."""
    exe = settings.wezterm_path() if wezterm_exe is None else wezterm_exe
    conf = str(places.wezterm_gui_conf()) if gui_conf is None else gui_conf
    return [exe, "--config-file", conf, "connect", "--class", attach_class(),
            "--workspace", workspace_name(number), DOMAIN]


def attach_env_for(env: Mapping[str, str] | None = None) -> dict[str, str]:
    """Environment for `wezterm connect`: drops `WEZTERM_UNIX_SOCKET` and `WEZTERM_PANE`
    so an attach from inside a slot does not inherit pane pointers, while keeping
    `WEZTERM_CONFIG_FILE` so the generated GUI config can load the user's file."""
    source = os.environ if env is None else env
    dropped = {"WEZTERM_UNIX_SOCKET", "WEZTERM_PANE"}
    return {k: v for k, v in source.items() if k.upper() not in dropped}


def parse_panes(text: str) -> list[WezPane]:
    """Parse `wezterm cli list --format json` output."""
    if not text.strip():
        return []
    try:
        items = json.loads(text)
    except ValueError:
        return []
    if not isinstance(items, list):
        return []
    out: list[WezPane] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        size = item.get("size") if isinstance(item.get("size"), dict) else {}
        cols = size.get("cols", 80)
        rows = size.get("rows", 24)
        out.append(WezPane(
            window_id=str(item.get("window_id", "")),
            tab_id=str(item.get("tab_id", "")),
            pane_id=str(item.get("pane_id", "")),
            workspace=str(item.get("workspace", "")),
            tab_title=str(item.get("tab_title", "")),
            title=str(item.get("title", "")),
            cols=int(cols) if isinstance(cols, int) else 80,
            rows=int(rows) if isinstance(rows, int) else 24,
            is_active=bool(item.get("is_active", False)),
        ))
    return out


def _duration_s(value: object) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    if isinstance(value, dict):
        secs = value.get("secs")
        nanos = value.get("nanos", 0)
        if isinstance(secs, (int, float)) and not isinstance(secs, bool):
            extra = float(nanos) / 1e9 if isinstance(nanos, (int, float)) else 0.0
            return float(secs) + extra
    return None


def parse_clients(text: str) -> list[WezClient]:
    """Parse `wezterm cli list-clients --format json` output."""
    if not text.strip():
        return []
    try:
        items = json.loads(text)
    except ValueError:
        return []
    if not isinstance(items, list):
        return []
    out: list[WezClient] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        pid_raw = item.get("pid")
        pid = int(pid_raw) if isinstance(pid_raw, int) and not isinstance(pid_raw, bool) else None
        focused_raw = item.get("focused_pane_id")
        focused = None if focused_raw is None else str(focused_raw)
        out.append(WezClient(
            pid=pid,
            workspace=str(item.get("workspace") or ""),
            focused_pane_id=focused,
            idle_s=_duration_s(item.get("idle_time")),
        ))
    return out


def _proc_alive(ref: ProcRef | None) -> bool:
    if ref is None:
        return False
    return proc.alive(proc.ProcId(ref.pid, ref.started))


def _shell_basename(shell_path: str) -> str:
    base = os.path.basename(shell_path.replace("\\", "/")).lower()
    return base[:-4] if base.endswith(".exe") else base


_CHILD_READ_SHELLS = frozenset({
    "cmd",
    "powershell",
    "pwsh",
})


def _env_value(env: Mapping[str, str], name: str) -> str | None:
    """The value of environment name `name`, comparing names without case."""
    wanted = name.casefold()
    return next((value for key, value in env.items() if key.casefold() == wanted), None)


def _child_name(child: proc.ProcId) -> str:
    """A direct child's executable name, or its pid when its command line can't be read."""
    argv = proc.cmdline(child.pid)
    if not argv or not argv[0]:
        return f"pid {child.pid}"
    return os.path.basename(argv[0].replace("\\", "/")) or f"pid {child.pid}"


def read_homes(server_now: ServerNow | None, pane_ids: Sequence[str], shell: str
               ) -> dict[str, HomeRead]:
    """Read each home pane's shell through the mux server's process children.

    A pane is idle only when exactly one mux child carries its `WEZTERM_PANE` value and
    that shell has no live direct child. Every unknown result is busy and carries the
    reason doctor shows. Shells not proved to start their programs as Windows children
    are busy without a process read.
    """
    panes = tuple(dict.fromkeys(pane_ids))
    if not panes:
        return {}
    if _shell_basename(shell) not in _CHILD_READ_SHELLS:
        return {pane_id: HomeRead(idle=False) for pane_id in panes}
    if server_now is None or server_now.start_time is None:
        return {
            pane_id: HomeRead(idle=False, why="the mux server's identity is unknown")
            for pane_id in panes
        }

    mux_children = proc.children(proc.ProcId(server_now.pid, server_now.start_time))
    if mux_children is None:
        return {
            pane_id: HomeRead(idle=False, why="the mux server's children can't be read")
            for pane_id in panes
        }

    matches: dict[str, list[proc.ProcId]] = {pane_id: [] for pane_id in panes}
    for child in mux_children:
        env = proc.process_env(child.pid)
        pane_id = None if env is None else _env_value(env, "WEZTERM_PANE")
        if pane_id in matches:
            matches[pane_id].append(child)

    reads: dict[str, HomeRead] = {}
    for pane_id in panes:
        found = matches[pane_id]
        if not found:
            reads[pane_id] = HomeRead(
                idle=False,
                why=f"no process in the mux server carries pane {pane_id}",
                unmatched=True,
            )
            continue
        if len(found) > 1:
            reads[pane_id] = HomeRead(
                idle=False,
                why=f"two processes carry pane {pane_id}",
            )
            continue
        shell_children = proc.children(found[0])
        if shell_children is None:
            reads[pane_id] = HomeRead(
                idle=False,
                why="the home shell's children can't be read",
            )
            continue
        reads[pane_id] = HomeRead(
            idle=not shell_children,
            children=tuple(_child_name(child) for child in shell_children),
        )
    return reads


def _client_workspace(client: WezClient, pane_workspace: Mapping[str, str]) -> str:
    """Resolve which workspace a `list-clients` entry belongs to.

    WezTerm may report an empty `workspace` field on a client; fall back to the
    workspace of its `focused_pane_id`.
    """
    if client.workspace:
        return client.workspace
    if client.focused_pane_id is not None:
        return pane_workspace.get(client.focused_pane_id, "")
    return ""


def reconcile(reg: Registry, wez_panes: Sequence[WezPane],
              wez_clients: Sequence[WezClient], current_server: ServerNow | None, *,
              now: float | None = None, shell: str | None = None,
              alive_fn: Callable[[ProcRef | None], bool] = _proc_alive,
              home_fn: Callable[[ServerNow | None, Sequence[str], str],
                                Mapping[str, HomeRead]] | None = None) -> Listing:
    """Join WezTerm workspaces, clients and registry rows into a `Listing`.

    Ignores every workspace outside `moxi-slot-<n>` (and `moxi-jobs`, read elsewhere),
    including the server's initial `default` workspace. Ties every backend id hint to
    `current_server.server_id` so a server restart always reads slots `missing` rather
    than attaching a reused pane id.
    """
    now = time.time() if now is None else now
    if shell is None:
        shell, _ = settings.resolved_windows_shell()
    home_reader = read_homes if home_fn is None else home_fn
    home_reads = home_reader(
        current_server,
        tuple(pane.pane_id for pane in wez_panes if pane.tab_title == HOME_TITLE),
        shell,
    )
    pane_ws = {p.pane_id: p.workspace for p in wez_panes}
    by_slot: dict[int, list[WezPane]] = {}
    for pane in wez_panes:
        num = workspace_number(pane.workspace)
        if num is not None:
            by_slot.setdefault(num, []).append(pane)
    attached_by_ws: dict[str, int] = {}
    for client in wez_clients:
        ws = _client_workspace(client, pane_ws)
        if ws:
            attached_by_ws[ws] = attached_by_ws.get(ws, 0) + 1

    server_id_now = current_server.server_id if current_server is not None else None
    slots_out: list[Slot] = []
    unregistered: list[Slot] = []
    drift: list[Drift] = []

    for number in sorted(set(reg.rows) | set(by_slot)):
        ws = workspace_name(number)
        ws_panes = by_slot.get(number, [])
        row = reg.rows.get(number)
        attached = attached_by_ws.get(ws, 0)

        if row is None:
            home_panes = [p for p in ws_panes if p.tab_title == HOME_TITLE]
            home_runs = (len(home_panes) == 1
                         and home_reads.get(home_panes[0].pane_id,
                                            HomeRead(idle=False)).idle)
            unregistered.append(Slot(
                number=number, name=None, state=FREE, hold=None, launchable=False,
                idle=attached == 0 and home_runs and len(ws_panes) == len(home_panes),
                attached=attached, label=None, pane_id=None, window_id=None,
                pane_pid=None, current_command=None, dead_status=None, last=None,
                created=None, crashed=False, home_runs_shell=home_runs,
            ))
            drift.append(Drift(number, "no-row",
                               f"workspace {ws} runs with no registry row"))
            continue

        hold: Hold | None = row.live_hold(now)
        last = row.last
        be = row.backend
        same_server = (server_id_now is not None and be is not None
                       and be.server == server_id_now)

        if not ws_panes or not same_server:
            state = MISSING
            slots_out.append(Slot(
                number=number, name=row.name, state=state, hold=hold,
                launchable=False, idle=False, attached=0, label=None,
                pane_id=None, window_id=None, pane_pid=None, current_command=None,
                dead_status=None, last=last, created=row.created,
                crashed=runs.crashed(state, last, current_server),
                home_runs_shell=False,
            ))
            drift.append(Drift(number, "no-session",
                               f"slot {number} is registered but has no workspace; "
                               f"`moxi slots create {number}` makes it again"))
            continue

        assert be is not None
        tabs: dict[str, list[WezPane]] = {}
        for pane in ws_panes:
            tabs.setdefault(pane.tab_id, []).append(pane)
        home_tabs = [g for g in tabs.values() if g[0].tab_title == HOME_TITLE]
        home_runs = (len(home_tabs) == 1 and len(home_tabs[0]) == 1
                     and home_reads.get(home_tabs[0][0].pane_id,
                                        HomeRead(idle=False)).idle)

        has_run = (last is not None and last.server == server_id_now
                   and last.run is not None)
        run_pane_id = be.run_pane_id if has_run else None
        run_tab_id = be.run_tab_id if has_run else None
        if not has_run:
            state = FREE
            child_live = False
        else:
            worker_live = alive_fn(be.worker_proc)
            child_live = (last.ended is None and worker_live
                          and alive_fn(be.child_proc))
            # A launch still being placed (no child, no outcome, no end) holds the slot.
            in_flight = (last.ended is None and be.child_proc is None
                         and be.exec_outcome is None
                         and now - last.at < LAUNCH_IN_FLIGHT_S)
            state = OCCUPIED if child_live or in_flight else ENDED

        dead_status = (last.ended.status
                       if (state == ENDED and last is not None and last.ended is not None
                           and last.status_trusted)
                       else None)
        pane_pid = (be.child_proc.pid
                    if state == OCCUPIED and be.child_proc is not None
                    else None)
        known_tab_ids = {g[0].tab_id for g in home_tabs}
        if be.run_tab_id is not None and be.run_tab_id in tabs:
            known_tab_ids.add(be.run_tab_id)
        extra_tabs = [tid for tid in tabs if tid not in known_tab_ids]
        idle = (attached == 0 and home_runs and not extra_tabs and state != OCCUPIED)

        slots_out.append(Slot(
            number=number,
            name=row.name,
            state=state,
            hold=hold,
            launchable=launchable(state, hold),
            idle=idle,
            attached=attached,
            label=last.label if has_run and last is not None else None,
            pane_id=run_pane_id,
            window_id=run_tab_id,
            pane_pid=pane_pid,
            current_command=None,
            dead_status=dead_status,
            last=last,
            created=row.created,
            crashed=runs.crashed(state, last, current_server),
            home_runs_shell=home_runs,
        ))

    return Listing(ok=True, why="", slots=tuple(slots_out),
                   unregistered=tuple(unregistered), drift=tuple(drift))


# -- server info / watcher ping ----------------------------------------------------------

def read_server_info() -> ServerNow | None:
    """Read the Windows server wrapper's recorded server identity (`runtime/server.info`),
    or None when absent or unreadable."""
    try:
        data = json.loads(places.server_info().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    pid = data.get("pid")
    started = data.get("started")
    sid = data.get("server_id")
    if (isinstance(pid, int) and not isinstance(pid, bool) and pid > 0
            and isinstance(started, (int, float)) and not isinstance(started, bool)
            and isinstance(sid, str) and sid):
        return ServerNow(pid=pid, start_time=float(started), server_id=sid)
    return None


def watcher_ping(timeout_s: float = PING_TIMEOUT_S) -> dict | None:
    """Ping the server wrapper's watcher over core IPC; return its payload or None."""
    from moxi import ipc

    try:
        addr = ipc.address(places.MODULE, WATCHER_ENDPOINT)
        with ipc.connect(addr, timeout_s=timeout_s) as client:
            ans = client.call("ping", {}, timeout_s=timeout_s)
            return ans if isinstance(ans, dict) else None
    except (ipc.IpcError, OSError, ValueError):
        return None


def live_server(timeout_s: float = PING_TIMEOUT_S) -> ServerNow | None:
    """The live Windows mux server now, verified through the watcher IPC; None when
    nothing answers."""
    info = watcher_ping(timeout_s=timeout_s)
    if info is None:
        return None
    if not info.get("mux_alive", True):
        return None
    pid = info.get("pid")
    started = info.get("started")
    sid = info.get("server_id")
    if (isinstance(pid, int) and not isinstance(pid, bool) and pid > 0
            and isinstance(sid, str) and sid):
        start_val = float(started) if isinstance(started, (int, float)) else None
        return ServerNow(pid=pid, start_time=start_val, server_id=sid)
    return None


# -- setup, health, doctor ---------------------------------------------------------------

def _setup_wrote_wezterm() -> bool:
    from moxi import config

    try:
        changes = config.history(places.MODULE, "wezterm", tail=1)
    except Exception:
        return False
    return (bool(changes) and changes[-1].get("by") == settings.SETUP_BY
            and changes[-1].get("op") == "set")


def resolve_wezterm(value: str, env: Mapping[str, str] | None = None) -> tuple[str | None, str]:
    """Resolve the `wezterm` setting to an absolute path and source, or `(None, reason)`."""
    source = os.environ if env is None else env
    if settings._is_abs_path(value) and not _setup_wrote_wezterm():
        if settings._is_runnable(value):
            return value, "kept as set"
        return None, (f"the wezterm setting names {value}, which is not an executable "
                      f"file; set another with `moxi config set {places.MODULE} wezterm "
                      f"PATH`, or `moxi config unset {places.MODULE} wezterm` to look "
                      "WezTerm up on PATH")
    name = os.path.basename(value) if settings._is_abs_path(value) else value
    found = paths.which(name, source)
    if found is None and not name.lower().endswith(".exe"):
        found = paths.which(f"{name}.exe", source)
    if found is None:
        return None, f"{name} is not on PATH; {INSTALL_INSTRUCTIONS}"
    return os.path.abspath(found), "found on PATH"


def setup_wezterm() -> int:
    """`SETUP` on native Windows: check WezTerm's version, its sibling mux server, the
    socket length and the CLI features, then record the absolute paths of `wezterm.exe`
    and `wezterm-mux-server.exe` and write the generated Lua configs. A refusal records
    and writes nothing. A `windows_shell` that is not an absolute path to an executable
    file is warned about, not refused."""
    from moxi import config, exit as codes

    try:
        current = settings.current()
        value = current["wezterm"]
        recorded_mux = current[settings.MUX_SERVER_KEY]
    except config.ConfigError as exc:
        print(f"{places.MODULE}: {exc}")
        return codes.ERROR
    path, how = resolve_wezterm(value)
    if path is None:
        print(f"{places.MODULE}: {how}")
        return codes.REFUSED
    mux = settings.sibling_mux_server(path)
    if mux is None:
        print(f"{places.MODULE}: wezterm-mux-server.exe was not found beside {path}; "
              f"{INSTALL_INSTRUCTIONS}")
        return codes.REFUSED
    found = version(path)
    if not found.ok:
        print(f"{places.MODULE}: {path} is {found.text}; slots needs WezTerm "
              f"{FLOOR_TEXT} or newer. {INSTALL_INSTRUCTIONS}")
        return codes.REFUSED
    try:
        socket_path = reserved_socket()
    except SocketTooLong as exc:
        print(f"{places.MODULE}: {exc}")
        return codes.REFUSED
    features = probe_features(wezterm_exe=path,
                              server_conf=str(places.wezterm_server_conf()),
                              socket_path=socket_path)
    if features.retry:
        print(f"{places.MODULE}: {features.unread}; try `{settings.REINSTALL}` again")
        return codes.TEMPFAIL
    if not features.runnable:
        print(f"{places.MODULE}: {features.unread}")
        return codes.ERROR
    if features.unread is not None:
        print(f"{places.MODULE}: {features.unread}; {INSTALL_INSTRUCTIONS}")
        return codes.REFUSED
    if features.missing:
        print(f"{places.MODULE}: {path} cli is missing required subcommand(s) or "
              f"flag(s): {', '.join(features.missing)}; {INSTALL_INSTRUCTIONS}")
        return codes.REFUSED
    if path != value:
        config.set_value(places.MODULE, "wezterm", path, by=settings.SETUP_BY)
    if mux != recorded_mux:
        config.set_value(places.MODULE, settings.MUX_SERVER_KEY, mux, by=settings.SETUP_BY)
    server_conf, gui_conf = ensure_configs()
    print(f"{places.MODULE}: wezterm is {path} ({found.text}, {how}); "
          f"mux server {mux}; configs {server_conf}, {gui_conf}")
    shell_problem = settings.windows_shell_problem()
    if shell_problem is not None:
        print(f"{places.MODULE}: warning: {shell_problem}, so every slot's home tab "
              f"fails to start; {settings.WINDOWS_SHELL_FIX}")
    return codes.OK


def windows_build_number() -> int | None:
    """Current Windows build number when running on Windows, else None."""
    if sys.platform != "win32":
        return None
    ver = getattr(sys, "getwindowsversion", None)
    if ver is not None:
        return int(ver().build)
    parts = platform.version().split(".")
    if len(parts) >= 3 and parts[2].isdigit():
        return int(parts[2])
    return None


def windows_system_row() -> Row:
    build = windows_build_number()
    if build is None:
        return Row(places.MODULE, "system", "ok", support.label(support.WINDOWS))
    if build < CONPTY_MIN_BUILD:
        return Row(places.MODULE, "system", "fail",
                   f"native Windows build {build} is below {CONPTY_MIN_BUILD} (ConPTY "
                   "required)",
                   problem=(f"This Windows is too old for slots, which needs Windows 10 "
                            f"build {CONPTY_MIN_BUILD} or newer"),
                   fix_words=f"Upgrade to Windows 10 build {CONPTY_MIN_BUILD} or newer")
    return Row(places.MODULE, "system", "ok",
               f"native Windows (build {build}, ConPTY-capable)")


def check_wezterm() -> Row:
    """`HEALTH` check on native Windows."""
    from .doctor import INSTALL_AGAIN
    from .health import NAME, expected_pid

    try:
        socket_path = reserved_socket()
    except SocketTooLong as exc:
        return Row(places.MODULE, NAME, "fail", str(exc),
                   problem=SOCKET_TOO_LONG, fix_words=SOCKET_TOO_LONG_WORDS)
    for read, missing in ((settings.wezterm_path, "Slots has no record of where WezTerm is"),
                          (settings.mux_server_path,
                           "Slots has no record of where WezTerm's mux server is")):
        try:
            read()
        except settings.NotSetUp as exc:
            return Row(places.MODULE, NAME, "fail", str(exc), problem=missing,
                       fix_words=SETUP_WORDS, fix_command=list(INSTALL_AGAIN))
    info = watcher_ping(PING_TIMEOUT_S)
    if info is None:
        return Row(places.MODULE, NAME, "fail",
                   f"no slots WezTerm server answered on {socket_path} within "
                   f"{PING_TIMEOUT_S:g} s",
                   problem="The slots server does not answer")
    if not info.get("mux_alive", True):
        return Row(places.MODULE, NAME, "fail",
                   f"the slots server wrapper is running, but its WezTerm mux server on "
                   f"{socket_path} is not alive",
                   problem="The slots server runs, but the WezTerm mux server it holds has "
                           "stopped")
    wrapper_pid = info.get("wrapper_pid")
    mux_pid = info.get("pid")
    want, whose = expected_pid()
    if want is None:
        return Row(places.MODULE, NAME, "warn",
                   f"WezTerm mux (pid {mux_pid}) answers on {socket_path}, but no "
                   f"supervisor pid to compare it with: {whose}",
                   problem=("A slots server answers, but slots cannot tell whether it is the "
                            "one it expects"))
    if wrapper_pid is not None and wrapper_pid != want and mux_pid != want:
        return Row(places.MODULE, NAME, "fail",
                   f"the slots server answering on {socket_path} is pid {wrapper_pid} "
                   f"(mux pid {mux_pid}), not {whose}, {want}",
                   problem="The slots server that answers is not the one slots expects")
    return Row(places.MODULE, NAME, "ok",
               f"WezTerm mux (pid {mux_pid}, server {info.get('server_id')}) answers on "
               f"{socket_path}")


#: The sentence and the words of a socket path too long for the system.
SOCKET_TOO_LONG = "The path of the slots server's socket is too long for this system"
SOCKET_TOO_LONG_WORDS = "Set a shorter MOXI_HOME or MOXI_SLOTS_RUNTIME_DIR"
#: The words of a remedy that installs slots again to record WezTerm, `INSTALL_AGAIN`.
SETUP_WORDS = ("Install slots again, which runs its setup and records where WezTerm is. If "
               "WezTerm is missing, install it first, for example with winget install "  # noqa: MX6 -- Windows
               "wez.wezterm")
#: The words and the command that set the home shell right.
SHELL_WORDS = ("Unset windows_shell, so slots uses COMSPEC, then cmd.exe, or set it to the "
               "full path of a program with moxi config set slots windows_shell PATH")
SHELL_COMMAND = ("moxi", "config", "unset", places.MODULE, "windows_shell")
#: The words of a remedy that installs a newer WezTerm, then slots again.
NEWER_WORDS = (f"Install WezTerm {FLOOR_TEXT} or newer, for example with winget install "  # noqa: MX6 -- Windows
               "wez.wezterm, then install slots again with moxi install slots, so its setup "
               "records it")


def doctor_rows_wezterm() -> Iterator[Row]:
    """Every Windows doctor row."""
    from moxi import ipc
    from moxi.config import ConfigError

    from . import doctor

    # 1. wezterm + CLI features
    exe: str | None = None
    try:
        value = settings.current()["wezterm"]
    except ConfigError as exc:
        yield Row(places.MODULE, "wezterm", "fail", f"slots' config cannot be read: {exc}",
                  exc.fix, problem="Slots' settings cannot be read")
        value = ""
    else:
        if not settings._is_abs_path(value):
            yield Row(places.MODULE, "wezterm", "fail",
                      f"wezterm's path is not recorded (the setting reads {value!r})",
                      problem="Slots has no record of where WezTerm is",
                      fix_words=SETUP_WORDS, fix_command=list(doctor.INSTALL_AGAIN))
        elif not settings._is_runnable(value):
            yield Row(places.MODULE, "wezterm", "fail",
                      f"the recorded wezterm, {value}, is not an executable file",
                      problem="The WezTerm that slots recorded can no longer be run",
                      fix_words=SETUP_WORDS, fix_command=list(doctor.INSTALL_AGAIN))
        else:
            found = version(value)
            detail = f"{value} is {found.text}; slots needs WezTerm {FLOOR_TEXT} or newer"
            if not found.ran:
                yield Row(places.MODULE, "wezterm", "fail", detail,
                          problem=("The WezTerm that slots recorded did not answer when asked "
                                   "its version"),
                          fix_words=SETUP_WORDS, fix_command=list(doctor.INSTALL_AGAIN))
            elif not found.ok:
                yield Row(places.MODULE, "wezterm", "fail", detail,
                          problem=(f"Slots needs WezTerm {FLOOR_TEXT} or newer, and the "
                                   "WezTerm it recorded is not"),
                          fix_words=NEWER_WORDS)
            else:
                exe = value
                try:
                    sock = reserved_socket()
                except SocketTooLong:
                    sock = str(places.wezterm_socket())
                features = probe_features(wezterm_exe=exe,
                                          server_conf=str(places.wezterm_server_conf()),
                                          socket_path=sock)
                if features.retry:
                    yield Row(places.MODULE, "wezterm", "warn",
                              f"{exe} ({found.text}); its CLI features were not "
                              f"checked: {features.unread}; try again",
                              problem=("WezTerm did not answer in time, so slots could not "
                                       "check what it can do"),
                              fix_words="Check slots again",
                              fix_command=["moxi", "doctor", places.MODULE])
                elif features.unread is not None:
                    yield Row(places.MODULE, "wezterm", "fail",
                              f"{exe} ({found.text}): {features.unread}",
                              problem="Slots could not ask the recorded WezTerm what it can do",
                              fix_words=SETUP_WORDS, fix_command=list(doctor.INSTALL_AGAIN))
                elif features.missing:
                    yield Row(places.MODULE, "wezterm", "fail",
                              f"{exe} ({found.text}) is missing CLI subcommand(s) or "
                              f"flag(s): {', '.join(features.missing)}",
                              problem="The recorded WezTerm lacks commands or options slots needs",
                              fix_words=NEWER_WORDS)
                else:
                    yield Row(places.MODULE, "wezterm", "ok",
                              f"{exe} ({found.text}, required CLI features present)")

    # 2. recorded mux server path
    if exe is None:
        yield Row(places.MODULE, "mux server", "off", "not checked: wezterm is not set up")
    else:
        try:
            mux = settings.mux_server_path()
        except settings.NotSetUp as exc:
            yield Row(places.MODULE, "mux server", "fail", str(exc),
                      problem="Slots has no record of where WezTerm's mux server is",
                      fix_words=SETUP_WORDS, fix_command=list(doctor.INSTALL_AGAIN))
        else:
            yield Row(places.MODULE, "mux server", "ok", mux)

    # 3. max_slots
    yield from doctor.max_slots_rows()

    # 4. server mode, supervisor unit state & process identity
    mode_row = doctor.server_mode_row()
    parts = [mode_row.detail]
    unit_problem: str | None = None
    unit_missing = False
    if server.supervised():
        unit = server.unit_state()
        if unit is None:
            unit_problem = "Slots could not read the state of its server's unit"
            parts.append("its unit's state could not be read")
        elif unit.state == "active":
            parts.append("its unit is active")
        else:
            parts.append(f"its unit is {unit.state}"
                         + (f" (its log: {unit.log})" if unit.log else ""))
            if unit.state == "missing" and server.editable():
                parts.append(f"an editable install writes no unit, so start "
                             f"`{server.SCRIPT}` by hand")
            elif unit.state == "missing":
                unit_missing = True
                unit_problem = "The slots server has no unit, so its supervisor does not run it"
            else:
                unit_problem = "The slots server is not running under its supervisor"
    info = watcher_ping(PING_TIMEOUT_S)
    if info is not None:
        parts.append(f"mux pid {info.get('pid')}, server {info.get('server_id')}")
    if unit_problem is None:
        yield mode_row._replace(detail="; ".join(parts))
    else:
        yield Row(places.MODULE, "server mode", "warn", "; ".join(parts),
                  problem=unit_problem,
                  fix_words=("Install slots again, which writes the server's unit"
                             if unit_missing else None),
                  fix_command=list(doctor.INSTALL_AGAIN) if unit_missing else None)

    # 5. reserved socket & length + private runtime dir
    raw_sock = str(places.wezterm_socket())
    byte_len = len(raw_sock.encode("utf-8"))
    if byte_len >= paths.SOCKET_MAX:
        yield Row(places.MODULE, "socket", "fail",
                  f"{raw_sock} is {byte_len} UTF-8 bytes (limit < {paths.SOCKET_MAX})",
                  problem=SOCKET_TOO_LONG, fix_words=SOCKET_TOO_LONG_WORDS)
    else:
        runtime = places.runtime_dir()
        if not runtime.is_dir():
            yield Row(places.MODULE, "socket", "ok",
                      f"{raw_sock} ({byte_len}/{paths.SOCKET_MAX} bytes; runtime "
                      "directory is made private when the server starts)")
        elif not files.is_private(runtime):
            yield Row(places.MODULE, "socket", "fail",
                      f"the runtime directory {runtime} is not private to you, so "
                      f"another account may reach {raw_sock}",
                      problem=("The folder that holds the slots server's socket is not "
                               "private to you"),
                      fix_words=(f"Stop the slots server, which ends every session in every "
                                 f"slot, remove {runtime}, and start the server again: it "
                                 "makes the folder private"))
        else:
            yield Row(places.MODULE, "socket", "ok",
                      f"{raw_sock} ({byte_len}/{paths.SOCKET_MAX} bytes, private "
                      f"runtime directory {runtime})")

    # 6. core IPC endpoints (watcher + workers, each worker pinged)
    watcher_addr = ipc.address(places.MODULE, WATCHER_ENDPOINT)
    worker_eps: list[tuple[int, str]] = []
    try:
        reg_ipc = registry.read()
    except RegistryError:
        reg_ipc = None
    if reg_ipc is not None and info is not None:
        sid = info.get("server_id")
        for num, row in sorted(reg_ipc.rows.items()):
            be = row.backend
            if be is not None and be.server == sid and be.worker_endpoint:
                worker_eps.append((num, be.worker_endpoint))
    if info is None:
        workers_note = (f"; {len(worker_eps)} worker endpoint(s)"
                        if worker_eps else "; no registered worker endpoints")
        yield Row(places.MODULE, "ipc", "off",
                  f"watcher not answering at {watcher_addr}{workers_note}")
    elif not worker_eps:
        yield Row(places.MODULE, "ipc", "ok",
                  f"watcher answering at {watcher_addr}; no registered worker endpoints")
    else:
        silent = _silent_workers(worker_eps)
        if silent:
            one = len(silent) == 1
            yield Row(places.MODULE, "ipc", "warn",
                      f"watcher answering at {watcher_addr}; {len(worker_eps)} worker "
                      f"endpoint(s), not answering: {', '.join(silent)}",
                      problem=("A slot's run worker does not answer" if one else
                               "The run workers of some slots do not answer"),
                      fix_words=("Nothing needs doing now: the next launch or respawn in "
                                 + ("that slot" if one else "each of those slots")
                                 + " makes a fresh run worker tab"))
        else:
            yield Row(places.MODULE, "ipc", "ok",
                      f"watcher answering at {watcher_addr}; {len(worker_eps)} worker "
                      "endpoint(s), each answering")

    # 7. generated configs & user config lookup
    s_conf = places.wezterm_server_conf()
    g_conf = places.wezterm_gui_conf()
    missing_confs = [str(p) for p in (s_conf, g_conf) if not p.is_file()]
    user_cfg = find_user_config(wezterm_exe=exe, server_conf=str(s_conf),
                                gui_conf=str(g_conf))
    user_note = f"user config {user_cfg}" if user_cfg else "no user WezTerm config (defaults)"
    if missing_confs:
        one = len(missing_confs) == 1
        yield Row(places.MODULE, "configs", "fail",
                  f"missing generated config(s): {', '.join(missing_confs)}; {user_note}",
                  problem=("A WezTerm config that slots writes is missing" if one else
                           "The WezTerm configs that slots writes are missing"),
                  fix_words="Install slots again, which runs its setup and writes "
                            + ("it" if one else "them"),
                  fix_command=list(doctor.INSTALL_AGAIN))
    else:
        yield Row(places.MODULE, "configs", "ok", f"{s_conf}, {g_conf}; {user_note}")

    # 8. resolved home shell
    resolved_shell: str | None = None
    try:
        settings.windows_shell()
    except ConfigError as exc:
        yield Row(places.MODULE, "shell", "fail",
                  f"slots' config cannot be read: {exc}, so every slot's home tab fails to "
                  "start", exc.fix,
                  problem="Slots' settings cannot be read, so no slot's home tab can start")
        shell_problem = None
        unread = True
    else:
        shell_problem = settings.windows_shell_problem()
        unread = False
    if shell_problem is not None:
        yield Row(places.MODULE, "shell", "fail",
                  f"{shell_problem}, so every slot's home tab fails to start",
                  problem=("The shell set for slots' home tabs cannot be started, so no "
                           "home tab starts"),
                  fix_words=SHELL_WORDS, fix_command=list(SHELL_COMMAND))
    elif not unread:
        resolved_shell, source = settings.resolved_windows_shell()
        if _shell_basename(resolved_shell) not in _CHILD_READ_SHELLS:
            yield Row(places.MODULE, "shell", "warn",
                      f"{resolved_shell} (from {source}) starts programs slots can't see; "
                      "every home tab reads busy, so `moxi slots remove` needs `--force`",
                      problem=("Slots cannot see what the home shell runs, so every home "
                               "tab reads busy"),
                      fix_words=("Set windows_shell to the full path of cmd.exe, PowerShell "
                                 "or another shell slots can read, with moxi config set slots "
                                 "windows_shell PATH. Until then a slot is only removed with "
                                 "--force, which ends whatever runs in it"))
        else:
            yield Row(places.MODULE, "shell", "ok", f"{resolved_shell} (from {source})")

    # 9. run worker script + stale workers
    try:
        script_path = paths.script(RUN_SCRIPT)
    except FileNotFoundError as exc:
        yield Row(places.MODULE, "run worker", "fail", str(exc),
                  problem="The program that runs each launch in a slot is not installed",
                  fix_words="Install slots again, which puts its programs back",
                  fix_command=list(doctor.INSTALL_AGAIN))
    else:
        stale_workers: list[str] = []
        reg_for_checks: Registry | None = None
        try:
            reg_for_checks = registry.read()
        except RegistryError:
            reg_for_checks = None
        if reg_for_checks is not None and info is not None:
            sid = info.get("server_id")
            for num, row in sorted(reg_for_checks.rows.items()):
                be = row.backend
                if (be is not None and be.server == sid
                        and be.worker_proc is not None and not _proc_alive(be.worker_proc)):
                    stale_workers.append(f"slot {num} (pid {be.worker_proc.pid})")
        if stale_workers:
            one = len(stale_workers) == 1
            yield Row(places.MODULE, "run worker", "warn",
                      f"{script_path}; stale worker(s): {', '.join(stale_workers)}",
                      problem=("A slot's run worker has stopped" if one else
                               "The run workers of some slots have stopped"),
                      fix_words=("Nothing needs doing now: the next respawn in "
                                 + ("that slot" if one else "each of those slots")
                                 + " makes a fresh run worker tab"))
        else:
            yield Row(places.MODULE, "run worker", "ok", str(script_path))

    # 10. held job records
    try:
        reg_jobs = registry.read().jobs
    except RegistryError:
        yield Row(places.MODULE, "jobs", "off", "not checked: the registry can't be read")
    else:
        held_jobs = [name for name, rec in sorted(reg_jobs.items())
                     if rec.worker_proc is not None and not _proc_alive(rec.worker_proc)]
        if held_jobs:
            one = len(held_jobs) == 1
            yield Row(places.MODULE, "jobs", "warn",
                      f"held job record(s) with dead worker: {', '.join(held_jobs)}",
                      problem=("A job's worker has stopped, but its record and tab are kept"
                               if one else
                               "Some jobs' workers have stopped, but their records and tabs "
                               "are kept"),
                      fix_words="List the jobs, which clears the kept records and their tabs",
                      fix_command=["moxi", "slots", "jobs"])
        else:
            yield Row(places.MODULE, "jobs", "ok", f"{len(reg_jobs)} job record(s), none held")

    # 11. home tabs
    if exe is not None and info is not None:
        try:
            panes_now = parse_panes(cli("list", "--format", "json",
                                        timeout_s=PING_TIMEOUT_S).out)
            reg_now = registry.read()
        except (TmuxError, TryAgain, RegistryError):
            yield Row(places.MODULE, "home tabs", "off", "not checked: mux list could not be read")
        else:
            missing_homes: list[int] = []
            home_panes: dict[int, WezPane] = {}
            sid = info.get("server_id")
            for num, row in sorted(reg_now.rows.items()):
                if row.backend is None or row.backend.server != sid:
                    continue
                ws = workspace_name(num)
                ws_panes = [p for p in panes_now if p.workspace == ws]
                homes = [p for p in ws_panes if p.tab_title == HOME_TITLE]
                if ws_panes and not homes:
                    missing_homes.append(num)
                elif len(homes) == 1:
                    home_panes[num] = homes[0]

            read_problems: list[str] = []
            unmatched_homes: list[tuple[int, str]] = []
            unread_homes = busy_homes = 0
            if resolved_shell is not None and home_panes:
                raw_pid = info.get("pid")
                raw_started = info.get("started")
                mux = ServerNow(
                    pid=raw_pid if isinstance(raw_pid, int) and not isinstance(raw_pid, bool)
                    else 0,
                    start_time=(float(raw_started)
                                if isinstance(raw_started, (int, float))
                                and not isinstance(raw_started, bool) else None),
                    server_id=sid if isinstance(sid, str) else None,
                )
                reads = read_homes(
                    mux,
                    tuple(pane.pane_id for pane in home_panes.values()),
                    resolved_shell,
                )
                for num, pane in home_panes.items():
                    home_read = reads.get(pane.pane_id, HomeRead(
                        idle=False,
                        why=f"no process read was returned for pane {pane.pane_id}",
                    ))
                    if home_read.why is not None:
                        read_problems.append(f"slot {num}: {home_read.why}")
                        if home_read.unmatched:
                            unmatched_homes.append((num, pane.pane_id))
                        else:
                            unread_homes += 1
                    elif home_read.children:
                        busy_homes += 1
                        noun = "process" if len(home_read.children) == 1 else "processes"
                        read_problems.append(
                            f"slot {num}'s home shell has child {noun} "
                            f"({', '.join(home_read.children)}), so it reads busy"
                        )

            if missing_homes or read_problems:
                details: list[str] = []
                if missing_homes:
                    gone = ", ".join(f"slot {num}" for num in missing_homes)
                    details.append(f"home tab '{HOME_TITLE}' is gone in {gone}")
                details.extend(read_problems)
                yield Row(places.MODULE, "home tabs", "warn", "; ".join(details),
                          problem=_home_tabs_problem(len(missing_homes), len(unmatched_homes),
                                                     unread_homes, busy_homes),
                          fix_words=_home_tabs_words(missing_homes, unmatched_homes))
            else:
                yield Row(places.MODULE, "home tabs", "ok", "all live slots have their home tab")
    else:
        yield Row(places.MODULE, "home tabs", "off", "not checked: no server answers")

    # 12. mismatches, registry drift, holds, run-end & move failures
    yield doctor.mismatches_row()
    yield from doctor.registry_rows()
    yield from doctor.holds_rows()
    yield from run_end_doctor_rows()


def _home_tabs_problem(gone: int, unmatched: int, unread: int, busy: int) -> str:
    """The sentence of the home tabs row: each count is of the slots with that fault, a
    home tab gone, a home shell not found, one not read, one with programs of its own."""
    kinds = [count for count in (gone, unmatched, unread, busy) if count]
    if len(kinds) > 1:
        return "The home tabs of some slots are gone or cannot be read as idle"
    one = kinds[0] == 1
    if gone:
        return "A slot's home tab is gone" if one else "The home tabs of some slots are gone"
    if unmatched:
        return ("Slots cannot find a slot's home shell" if one else
                "Slots cannot find the home shells of some slots")
    if unread:
        return ("Slots could not read what a slot's home shell runs" if one else
                "Slots could not read what the home shells of some slots run")
    return ("A slot's home shell runs programs of its own, so the slot reads busy" if one else
            "The home shells of some slots run programs of their own, so they read busy")


def _home_tabs_words(gone: Sequence[int], unmatched: Sequence[tuple[int, str]]) -> str | None:
    """The words of the home tabs row: for slots whose home tab is gone, and for each home
    shell not found; None when neither is among its faults. Each way out removes the slot
    with --force, which ends whatever runs in it, so none is a command of its own."""
    words = []
    if gone:
        n = gone[0]
        again = f"moxi slots remove {n} --force, then moxi slots create {n}"
        words.append(f"Make slot {n} again with {again}" if len(gone) == 1 else
                     f"Make each slot whose home tab is gone again, as for slot {n} with "
                     f"{again}")
        words.append("Removing a slot ends whatever runs in it")
    for num, pane_id in unmatched:
        words.append(f"If slot {num}'s home shell has exited, make the slot again with moxi "
                     f"slots remove {num} --force, then moxi slots create {num}, which ends "
                     f"whatever runs in it. If WEZTERM_PANE was changed in that shell, set it "
                     f"back to {pane_id}")
    return ". ".join(words) or None


def _silent_workers(endpoints: Sequence[tuple[int, str]]) -> list[str]:
    """Each `(slot, endpoint)` whose run worker does not answer a ping, as `slot N
    (address)`. Each ping gets `WORKER_PING_TIMEOUT_S`, and all of them together
    `PING_TIMEOUT_S`; one not reached in that time is named as not pinged."""
    from moxi import ipc

    from . import worker

    deadline = time.monotonic() + PING_TIMEOUT_S
    silent: list[str] = []
    for num, endpoint in endpoints:
        addr = ipc.address(places.MODULE, endpoint)
        left_s = deadline - time.monotonic()
        if left_s <= 0:
            silent.append(f"slot {num} ({addr}, not pinged in {PING_TIMEOUT_S:g} s)")
            continue
        pong = worker._worker_ping(endpoint, timeout_s=min(WORKER_PING_TIMEOUT_S, left_s))
        if not (pong and pong.get("ok")):
            silent.append(f"slot {num} ({addr})")
    return silent


def run_end_doctor_rows() -> list[Row]:
    """Doctor row for run-end write failures and failed home moves in `hooks.log`."""
    from . import doctor

    path = places.hooks_log()
    try:
        records = files.read_records(path)
    except FileNotFoundError:
        records = []
    except (OSError, ValueError) as exc:
        return [Row(places.MODULE, "run ends", "warn", f"{path} cannot be read: {exc}",
                    problem="Slots cannot read its log of failed run ends and home moves")]
    since = time.time() - doctor.HOOK_FAILURES_DAYS * 86400
    recent = [r for r in records
              if isinstance(r.get("at"), (int, float)) and r["at"] >= since]
    if not recent:
        return [Row(places.MODULE, "run ends", "ok",
                     f"no failed run-end writes or home moves in "
                     f"{doctor.HOOK_FAILURES_DAYS} days")]
    moves = [r for r in recent if r.get("kind") == "move"]
    writes = [r for r in recent if r.get("kind") != "move"]
    parts = []
    if writes:
        parts.append(f"{len(writes)} failed run-end write(s)")
    if moves:
        parts.append(f"{len(moves)} failed home move(s)")
    last = recent[-1]
    if writes and moves:
        problem = ("Slots could not record how some runs ended, nor bring windows back to "
                   "their home tabs")
    elif writes:
        problem = ("Slots could not record how a run ended" if len(writes) == 1 else
                   "Slots could not record how some runs ended")
    else:
        problem = ("Slots could not bring a window back to its slot's home tab after a run"
                   if len(moves) == 1 else
                   "Slots could not bring windows back to their slots' home tabs after runs")
    return [Row(places.MODULE, "run ends", "warn",
                f"{', '.join(parts)} in {doctor.HOOK_FAILURES_DAYS} days, the last for "
                f"slot {last.get('slot')}: {last.get('error')}",
                problem=problem, fix_words=f"See each failure, and why, in {path}")]


# -- backend adapter ---------------------------------------------------------------------

def _remove_made(ws: str, pane_id: str) -> None:
    """Kill what a failed slot creation made in workspace `ws`: pane `pane_id` when the
    spawn named it, else every pane in `ws`. Its own failures are swallowed, so the
    creation's error is the one raised."""
    try:
        if pane_id:
            cli("kill-pane", "--pane-id", pane_id, check=False)
            return
        listed = parse_panes(cli("list", "--format", "json", check=False).out)
        for pane in listed:
            if pane.workspace == ws:
                cli("kill-pane", "--pane-id", pane.pane_id, check=False)
    except Exception:
        pass


class WezTermBackend:
    """The WezTerm standalone mux backend for native Windows."""

    name = "wezterm"

    def supported(self) -> Support:
        try:
            settings.wezterm_path()
            settings.mux_server_path()
            reserved_socket()
        except (settings.NotSetUp, SocketTooLong) as exc:
            return Support(ok=False, why=str(exc))
        return Support(ok=True)

    def setup(self) -> int:
        return setup_wezterm()

    def ping(self, timeout_s: float | None = None) -> int | None:
        srv = live_server(PING_TIMEOUT_S if timeout_s is None else timeout_s)
        return None if srv is None else srv.pid

    def ensure(self, *, wait_s: float | None = None) -> int:
        from . import watcher

        return watcher.ensure(wait_s=server.START_WAIT if wait_s is None else wait_s)

    def snapshot(self, reg: Registry, *, now: float | None = None) -> Listing:
        srv = live_server()
        if srv is None:
            return reconcile(reg, [], [], None, now=now)
        try:
            panes_res = cli("list", "--format", "json", timeout_s=CLI_TIMEOUT_S)
            clients_res = cli("list-clients", "--format", "json", timeout_s=CLI_TIMEOUT_S)
        except TryAgain:
            return reconcile(reg, [], [], None, now=now)
        return reconcile(reg, parse_panes(panes_res.out),
                         parse_clients(clients_res.out), srv, now=now)

    def create_slot(self, number: int, reg: Registry) -> None:
        """Make slot `number`'s window with its home tab. When a step fails, the panes
        it made in the workspace are killed before the error is raised, so no half-made
        window is left for the next create to add a second home beside."""
        srv = live_server()
        if srv is None or srv.server_id is None:
            raise TryAgain("no slots WezTerm server answers; start `moxi-slots-server`")
        ws = workspace_name(number)
        try:
            home_dir = str(paths.home())
        except LookupError:
            home_dir = os.path.expanduser("~")
        pane_id = ""
        try:
            spawned = cli("spawn", "--new-window", "--workspace", ws, "--cwd", home_dir)
            pane_id = (spawned.out.strip().splitlines()[-1].strip()
                       if spawned.out.strip() else "")
            if not pane_id:
                raise TmuxError(f"wezterm cli spawn gave no pane id for {ws}")
            cli("set-tab-title", "--pane-id", pane_id, HOME_TITLE)
            listed = parse_panes(cli("list", "--format", "json").out)
            pane = next((p for p in listed if p.pane_id == pane_id), None)
            if pane is None:
                raise TmuxError(f"created pane {pane_id} for {ws} did not appear in cli "
                                "list")
        except BaseException:
            _remove_made(ws, pane_id)
            raise
        row = reg.rows[number]
        row.backend = BackendRow(
            kind="wezterm",
            server=srv.server_id,
            window_id=pane.window_id,
            home_tab_id=pane.tab_id,
            home_pane_id=pane.pane_id,
        )

    def kill_slot(self, number: int, reg: Registry) -> None:
        """Close every pane of slot `number`'s workspace. With no mux server answering
        there is none to close, and a pane already gone is passed over. A list or
        kill-pane call that gets no answer in time raises `TryAgain`, and one wezterm
        can't run raises `TmuxError`, so the caller keeps the slot's row while its panes
        may still live."""
        ws = workspace_name(number)
        found = cli("list", "--format", "json", check=False)
        _raise_unanswered(found)
        if not found.ok:
            if no_server(found.err):
                return
            raise TmuxError(f"wezterm cli list failed (exit {found.code}): "
                            f"{found.err.strip() or 'no message'}")
        for pane in parse_panes(found.out):
            if pane.workspace == ws:
                _raise_unanswered(cli("kill-pane", "--pane-id", pane.pane_id, check=False))

    def attach_argv(self, number: int, reg: Registry) -> list[str]:
        ensure_configs()
        return attach_argv_for(number)

    def attach_env(self, argv: list[str],
                   env: Mapping[str, str] | None = None) -> dict[str, str]:
        return attach_env_for(env)

    def quote_argv(self, argv: list[str]) -> str:
        return subprocess.list2cmdline(argv)

    def start_run(self, slot: int | str | None, argv: list[str], *,
                  env: dict[str, str], cwd: str, label: str, meta: dict | None,
                  hold: str | None, create: bool, status_trusted: bool) -> Placed:
        from . import worker

        return worker.start_run(
            self, slot, argv, env=env, cwd=cwd, label=label, meta=meta, hold=hold,
            create=create, status_trusted=status_trusted)

    def respawn_run(self, slot: int | str, argv: list[str], *,
                    env: dict[str, str], cwd: str, label: str, meta: dict | None,
                    hold: str | None, status_trusted: bool) -> Placed:
        from . import worker

        return worker.respawn_run(
            self, slot, argv, env=env, cwd=cwd, label=label, meta=meta, hold=hold,
            status_trusted=status_trusted)

    def move_home(self, number: int, reg: Registry) -> bool:
        """Activate slot `number`'s recorded home pane, once confirmed in a fresh `cli
        list`: in the slot's workspace, on a tab titled `HOME_TITLE`. With no recorded
        home pane, or none confirmed, there is no home and nobody is moved."""
        ws = workspace_name(number)
        row = reg.rows.get(number)
        hint_pane = row.backend.home_pane_id if row and row.backend else None
        if not hint_pane:
            return False
        listed = parse_panes(cli("list", "--format", "json",
                                 timeout_s=MOVE_CALL_TIMEOUT_S).out)
        home = next((p for p in listed
                     if p.pane_id == hint_pane and p.workspace == ws
                     and p.tab_title == HOME_TITLE), None)
        if home is None:
            return False
        res = cli("activate-pane", "--pane-id", home.pane_id,
                  timeout_s=MOVE_CALL_TIMEOUT_S, check=False)
        return res.ok

    def move_to_run(self, number: int, reg: Registry) -> bool:
        row = reg.rows.get(number)
        pane_id = row.backend.run_pane_id if row and row.backend else None
        if not pane_id:
            return False
        return cli("activate-pane", "--pane-id", pane_id,
                   timeout_s=CLI_TIMEOUT_S, check=False).ok

    def wait_ended(self, number: int, *, pane_id: str, timeout_s: float) -> Ended:
        from . import worker

        return worker.wait_ended(number, pane_id=pane_id, timeout_s=timeout_s)

    def list_jobs(self) -> list[Job]:
        from . import worker

        return worker.list_jobs()

    def run_job(self, name: str, argv: list[str], *, env: dict[str, str],
                cwd: str) -> Job:
        from . import worker

        return worker.run_job(name, argv, env=env, cwd=cwd)

    def open_pane(self, number: int, pane_id: str):
        from . import worker

        return worker.WezTermPane(number, pane_id)

    def pane_use(self, number: int, pane_id: str) -> PaneUse:
        from . import worker

        return worker.pane_use(number, pane_id)

    def health_row(self) -> Row:
        return check_wezterm()

    def doctor_rows(self) -> Iterator[Row]:
        return doctor_rows_wezterm()

    def run_server(self, argv: list[str]) -> int:
        from . import watcher

        return watcher.main(argv)


__all__ = ["DOMAIN", "HOME_TITLE", "WORKSPACE_PREFIX", "JOBS_WORKSPACE", "FLOOR",
           "FLOOR_TEXT", "CONPTY_MIN_BUILD", "REQUIRED_SUBCOMMANDS", "REQUIRED_FLAGS",
           "CLI_TIMEOUT_S", "PING_TIMEOUT_S", "WORKER_PING_TIMEOUT_S",
           "MOVE_CALL_TIMEOUT_S", "LAUNCH_IN_FLIGHT_S", "WATCHER_ENDPOINT", "RUN_SCRIPT",
           "INSTALL_INSTRUCTIONS", "SocketTooLong", "CliResult", "Version", "WezPane",
           "WezClient", "workspace_name", "workspace_number", "reserved_socket",
           "server_config_lua", "gui_config_lua", "find_user_config", "ensure_configs",
           "cli_env", "cli_argv", "cli_flags", "no_server", "cli", "judge_version", "version",
           "Features", "probe_features", "home_hash", "attach_class", "attach_argv_for",
           "attach_env_for", "parse_panes", "parse_clients", "reconcile",
           "read_server_info", "watcher_ping", "live_server", "resolve_wezterm",
           "setup_wezterm", "windows_build_number", "windows_system_row",
           "check_wezterm", "doctor_rows_wezterm", "run_end_doctor_rows",
           "WezTermBackend"]
