"""The native Windows server wrapper for `moxi-slots-server` and its IPC watcher.

On native Windows `moxi-slots-server` starts `wezterm-mux-server.exe --config-file
<server config>` in the foreground (no `--daemonize`) under `moxi.proc.spawn(...,
lifeline="watch")`, so stopping or crashing the wrapper closes the core Job Object and
ends the mux server and its ConPTY descendants.

The wrapper records its own pid in `server.pid`, records the mux server's identity in
`server.info`, and serves the watcher endpoint at `moxi.ipc.address("slots", "server")`.
"""

from __future__ import annotations

import asyncio
import json
import os
import signal
import subprocess
import time
from collections.abc import Mapping

from moxi import aio, exit as codes, files, ipc, log, paths, proc
from moxi.config import ConfigError
from moxi.log import LOG_FILE_ENV

from . import places, runs, server, settings, wezterm
from .errors import TmuxError, TryAgain
from .trampoline import strip_windows_term_names

#: Poll interval for checking whether the foreground mux process has exited.
MUX_POLL_S = 0.2


def server_env(env: Mapping[str, str] | None = None) -> dict[str, str]:
    """The mux server's environment: the wrapper's minus every Windows terminal-owned
    variable so each home shell starts without caller terminal variables."""
    source = os.environ if env is None else env
    return strip_windows_term_names(source)


def mux_argv(mux_exe: str, server_conf: str) -> list[str]:
    """Foreground argv for `wezterm-mux-server` (no `--daemonize`)."""
    return [mux_exe, "--config-file", server_conf]


class WatcherState:
    """In-memory server identity and watcher state served on the wrapper's IPC endpoint."""

    def __init__(self, *, mux_proc: subprocess.Popen, mux_pid: int,
                 mux_started: float, server_id: str, wrapper_pid: int | None = None):
        self.mux_proc = mux_proc
        self.mux_pid = mux_pid
        self.mux_started = mux_started
        self.server_id = server_id
        self.wrapper_pid = os.getpid() if wrapper_pid is None else wrapper_pid

    def mux_alive(self) -> bool:
        return self.mux_proc.poll() is None

    def ping_payload(self) -> dict[str, object]:
        return {
            "pid": self.mux_pid,
            "started": self.mux_started,
            "server_id": self.server_id,
            "wrapper_pid": self.wrapper_pid,
            "mux_alive": self.mux_alive(),
        }

    async def handle(self, conn: ipc.Connection, method: str, params: object) -> object:
        del conn, params
        if method == "ping":
            return self.ping_payload()
        raise ipc.RpcError(-32601, f"unknown method {method!r}")


def _write_server_info(pid: int, started: float, server_id: str) -> None:
    payload = {"pid": pid, "started": started, "server_id": server_id}
    files.atomic_write(places.server_info(), json.dumps(payload, separators=(",", ":")))


def _remove_quiet(path) -> None:
    try:
        os.remove(path)
    except OSError:
        pass


def _close_mux(mux_proc: subprocess.Popen) -> None:
    lifeline = getattr(mux_proc, "lifeline", None)
    if lifeline is not None:
        try:
            lifeline.close()
        except OSError:
            pass
    if mux_proc.poll() is None:
        try:
            mux_proc.terminate()
        except OSError:
            pass
        try:
            mux_proc.wait(timeout=2.0)
        except subprocess.TimeoutExpired:
            try:
                mux_proc.kill()
                mux_proc.wait(timeout=2.0)
            except OSError:
                pass


async def serve_mux(mux_proc: subprocess.Popen, state: WatcherState, *,
                    address: str | None = None,
                    stop_event: asyncio.Event | None = None) -> int:
    """Serve the watcher IPC endpoint until `mux_proc` exits or `stop_event` is set."""
    addr = ipc.address(places.MODULE, wezterm.WATCHER_ENDPOINT) if address is None else address
    stop = asyncio.Event() if stop_event is None else stop_event
    loop = asyncio.get_running_loop()
    for sig_name in ("SIGINT", "SIGTERM"):
        sig = getattr(signal, sig_name, None)
        if sig is None:
            continue
        try:
            loop.add_signal_handler(sig, stop.set)
        except (NotImplementedError, RuntimeError, ValueError):
            pass
    async with await ipc.serve(addr, state.handle):
        while not stop.is_set() and mux_proc.poll() is None:
            try:
                await asyncio.wait_for(stop.wait(), timeout=MUX_POLL_S)
            except TimeoutError:
                continue
    code = mux_proc.poll()
    return 0 if code is None else int(code)


def main(argv: list[str] | None = None) -> int:
    """`moxi-slots-server` on native Windows: run the WezTerm mux server in the
    foreground under a watch lifeline and serve the watcher IPC endpoint."""
    logger = log.setup(places.MODULE, "info")
    args = [] if argv is None else argv
    if args:
        logger.error("moxi-slots-server takes no arguments, got %s", " ".join(args))
        return codes.USAGE
    try:
        wez_exe = settings.wezterm_path()
        mux_exe = settings.mux_server_path()
    except settings.NotSetUp as exc:
        logger.error("%s", exc)
        return codes.ERROR
    except ConfigError as exc:
        logger.error("slots' config cannot be read: %s", exc)
        return codes.ERROR
    found = wezterm.version(wez_exe)
    if not found.ok:
        logger.error("%s is %s; slots needs WezTerm %s or newer", wez_exe, found.text,
                     wezterm.FLOOR_TEXT)
        return codes.REFUSED
    try:
        socket_path = wezterm.reserved_socket()
    except wezterm.SocketTooLong as exc:
        logger.error("%s", exc)
        return codes.REFUSED
    places.runtime_dir(create=True)
    existing = wezterm.watcher_ping()
    if existing is not None:
        logger.error("a slots WezTerm server (pid %s) already answers on %s; not starting "
                     "another", existing.get("pid"), socket_path)
        return codes.ERROR
    server_conf, _gui_conf = wezterm.ensure_configs()
    files.atomic_write(places.server_pid(), f"{os.getpid()}\n")
    argv_mux = mux_argv(mux_exe, str(server_conf))
    logger.info("starting %s (%s) on %s", mux_exe, found.text, socket_path)
    mux_proc = proc.spawn(argv_mux, lifeline="watch", env=server_env(os.environ))
    assert isinstance(mux_proc, subprocess.Popen)
    try:
        ident = proc.identity(mux_proc.pid)
        started = ident.started if ident is not None else time.time()
        sid = runs.server_id(mux_proc.pid, started=started)
        if sid is None:
            sid = f"win:{mux_proc.pid}@{int(round(started * 1000))}"
        _write_server_info(mux_proc.pid, started, sid)
        state = WatcherState(mux_proc=mux_proc, mux_pid=mux_proc.pid,
                             mux_started=started, server_id=sid)
        try:
            exit_code = aio.run(lambda: serve_mux(mux_proc, state))
        except KeyboardInterrupt:
            exit_code = 0
        return exit_code
    finally:
        _close_mux(mux_proc)
        _remove_quiet(places.server_info())


def _unit_words() -> str:
    """Why a supervised Windows server is not answering, from the supervisor's state."""
    state = server.unit_state()
    socket_path = str(places.wezterm_socket())
    if state is None:
        return f"no slots server answers on {socket_path}; `moxi doctor slots` says why"
    if state.state == "missing":
        if server.editable():
            return (f"no slots server answers on {socket_path}; this is an editable "
                    f"install, where no unit is written, so start `{server.SCRIPT}` by "
                    "hand (it runs in the foreground)")
        return (f"no slots server answers on {socket_path}, and its unit is not "
                "installed; run `moxi install slots`")
    hint = f"; its log: {state.log}" if state.log else ""
    return (f"no slots server answers on {socket_path}; its unit is {state.state}{hint}; "
            "`moxi doctor slots` says more")


def _start(wait_s: float) -> int:
    try:
        script = str(paths.script(server.SCRIPT))
    except FileNotFoundError as exc:
        raise TmuxError(f"the slots server cannot be started: {exc}") from None
    env = server_env(os.environ)
    env[LOG_FILE_ENV] = str(places.server_log())
    started_pid = proc.spawn([script], detached=True, output=places.server_log(), env=env)
    assert isinstance(started_pid, int)
    deadline = time.monotonic() + wait_s
    while True:
        srv = wezterm.live_server(timeout_s=1.0)
        if srv is not None:
            return srv.pid
        try:
            code = proc.status(started_pid)
        except LookupError:
            code = None
        if code is not None:
            raise TmuxError(f"the slots server exited {code} as it started; its output is "
                            f"in {places.server_log()}")
        if time.monotonic() >= deadline:
            raise TryAgain(f"the slots server started (pid {started_pid}) but did not "
                           f"answer on {places.wezterm_socket()} within {wait_s:g} s")
        time.sleep(0.05)


def ensure(*, wait_s: float = server.START_WAIT) -> int:
    """The pid of the Windows mux server answering through the watcher, starting the
    server wrapper detached where no supervisor runs."""
    srv = wezterm.live_server()
    if srv is not None:
        return srv.pid
    if server.supervised():
        raise TryAgain(_unit_words())
    wezterm.reserved_socket()
    places.runtime_dir(create=True)
    try:
        with files.lock(places.server_lock(), timeout_s=server.LOCK_WAIT):
            srv = wezterm.live_server()
            if srv is not None:
                return srv.pid
            return _start(wait_s)
    except files.LockTimeout:
        raise TryAgain(f"another caller is starting the slots server; it held "
                       f"{places.server_lock()} past {server.LOCK_WAIT:g} s") from None


__all__ = ["MUX_POLL_S", "server_env", "mux_argv", "WatcherState", "serve_mux", "main",
           "ensure"]
