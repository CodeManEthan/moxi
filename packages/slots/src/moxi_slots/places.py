"""Where slots keeps its files, each read from `moxi.paths` at the call, so a process that
changes `MOXI_HOME` reaches another server and another registry.

Runtime directory (0700 / user-private, made by the server wrapper):
    tmux.sock      the tmux server's socket on POSIX (or a hashed path, see
                   `moxi.paths.socket_path`)
    wezterm.sock   the WezTerm mux server's socket on Windows (no fallback directory)
    server.conf    the tmux config the wrapper writes before it starts tmux
    server.pid     the pid the wrapper wrote when starting the server
    server.info    the Windows server wrapper's identity JSON (pid, started, server_id)
    server.lock    held while a caller starts the server on demand
    launch/        one private file per launch on POSIX, read and emptied by the trampoline

Config directory (user-private):
    config.toml         slots' settings
    wezterm-server.lua  generated WezTerm mux server config (written only when changed)
    wezterm-gui.lua     generated WezTerm GUI config (written only when changed)

State directory:
    slots.json     the registry
    slots.lock     the module lock around every change
    mismatches/    the regions of screens that did not match, the last 20
    server.log     the output of a server started on demand
    hooks.log      one JSON line per failed run-end write or failed home move
"""

from __future__ import annotations

from pathlib import Path

from moxi import paths

MODULE = "slots"
#: The file, in the state directory, where run-end write or move failures are logged.
HOOKS_LOG = "hooks.log"
#: The tmux socket's name, as `moxi.paths.socket_path` takes it.
SOCKET_NAME = "tmux"
#: The WezTerm reserved socket file name inside the runtime directory.
WEZTERM_SOCKET = "wezterm.sock"
#: The generated WezTerm config file names inside the private config directory.
WEZTERM_SERVER_CONF = "wezterm-server.lua"
WEZTERM_GUI_CONF = "wezterm-gui.lua"


def layout() -> paths.Layout:
    return paths.Layout(MODULE)


def runtime_dir(*, create: bool = False) -> Path:
    """The runtime directory; `create=True` makes it private and checks its owner."""
    return layout().runtime_dir(create=create)


def state_dir() -> Path:
    return layout().state_dir()


def config_dir(*, create: bool = False) -> Path:
    """The module's config directory; `create=True` makes it private."""
    path = layout().config_dir()
    if create:
        from moxi import files

        files.private_dir(path)
    return path


def socket() -> str:
    """The one socket every tmux call names with `-S`."""
    return paths.socket_path(MODULE, SOCKET_NAME)


def wezterm_socket() -> Path:
    """The reserved WezTerm Unix socket path inside slots' runtime directory."""
    return runtime_dir() / WEZTERM_SOCKET


def wezterm_server_conf() -> Path:
    """The generated WezTerm mux server Lua config in slots' config directory."""
    return config_dir() / WEZTERM_SERVER_CONF


def wezterm_gui_conf() -> Path:
    """The generated WezTerm GUI Lua config in slots' config directory."""
    return config_dir() / WEZTERM_GUI_CONF


def server_conf() -> Path:
    return runtime_dir() / "server.conf"


def server_pid() -> Path:
    return runtime_dir() / "server.pid"


def server_info() -> Path:
    """The Windows server wrapper's live server identity record, in runtime_dir."""
    return runtime_dir() / "server.info"


def server_lock() -> Path:
    return runtime_dir() / "server.lock"


def launch_dir() -> Path:
    return runtime_dir() / "launch"


def registry() -> Path:
    return state_dir() / "slots.json"


def module_lock() -> Path:
    return state_dir() / "slots.lock"


def mismatches_dir() -> Path:
    return state_dir() / "mismatches"


def server_log() -> Path:
    return state_dir() / "server.log"


def hooks_log(state_dir_given: Path | None = None) -> Path:
    """The log of failed run-end writes and home moves, in `state_dir_given` or the state
    directory."""
    return (state_dir() if state_dir_given is None else Path(state_dir_given)) / HOOKS_LOG


__all__ = ["MODULE", "SOCKET_NAME", "WEZTERM_SOCKET", "WEZTERM_SERVER_CONF",
           "WEZTERM_GUI_CONF", "layout", "runtime_dir", "state_dir", "config_dir",
           "socket", "wezterm_socket", "wezterm_server_conf", "wezterm_gui_conf",
           "server_conf", "server_pid", "server_info", "server_lock", "launch_dir",
           "registry", "module_lock", "mismatches_dir", "server_log", "HOOKS_LOG",
           "hooks_log"]
