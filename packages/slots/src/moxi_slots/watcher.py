"""The native Windows server wrapper for `moxi-slots-server` and its IPC watcher.

On native Windows `moxi-slots-server` starts `wezterm-mux-server.exe --config-file
<server config>` in the foreground (no `--daemonize`) under `moxi.proc.spawn(...,
lifeline="watch")`, so stopping or crashing the wrapper closes the core Job Object and
ends the mux server and its ConPTY descendants.

The wrapper records its own pid in `server.pid`, records the mux server's identity in
`server.info`, and serves the watcher endpoint at `moxi.ipc.address("slots", "server")`.
It tracks each slot's run worker and active child `ProcId`, settles any previous run end
before accepting the next run's token, records an untrusted `RunEnd` when a worker dies
before writing its own, and moves attached GUI clients back to the slot's home tab once
per run end via `wezterm cli activate-pane`.
"""

from __future__ import annotations

import asyncio
import json
import os
import signal
import subprocess
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

from moxi import aio, exit as codes, files, ipc, log, paths, proc
from moxi.config import ConfigError
from moxi.log import LOG_FILE_ENV

from . import places, registry, runs, server, settings, wezterm
from .errors import RegistryError, TmuxError, TryAgain
from .registry import ProcRef
from .trampoline import strip_windows_term_names

#: Poll interval for checking whether the foreground mux process has exited.
MUX_POLL_S = 0.2
#: Poll interval for checking registered worker and child process identities.
MONITOR_POLL_S = 0.2
#: Maximum attempts for one primary home move when the mux is unreachable or times out.
MOVE_RETRY_MAX = 3
#: Total time window in seconds for retrying one failed home move.
MOVE_RETRY_WINDOW_S = 5.0
#: Pause between failed home-move retries.
MOVE_RETRY_BACKOFF_S = 0.25
#: Cap on remembered moved run tokens per slot to keep memory bounded.
MOVED_TOKENS_MAX = 256
#: Seconds `register_run` waits for the previous run's home move to finish: one move's
#: retry window and a margin.
SETTLE_WAIT_S = MOVE_RETRY_WINDOW_S + 1.0


def server_env(env: Mapping[str, str] | None = None) -> dict[str, str]:
    """The mux server's environment: the wrapper's minus every Windows terminal-owned
    variable so each home shell starts without caller terminal variables."""
    source = os.environ if env is None else env
    return strip_windows_term_names(source)


def mux_argv(mux_exe: str, server_conf: str) -> list[str]:
    """Foreground argv for `wezterm-mux-server` (no `--daemonize`)."""
    return [mux_exe, "--config-file", server_conf]


def _default_alive(ref: ProcRef | None) -> bool:
    if ref is None:
        return False
    return proc.alive(proc.ProcId(ref.pid, ref.started))


def log_hook_failure(slot: int, token: str, kind: str, error: str) -> None:
    """Append a run-end write or home-move failure record to `hooks.log`."""
    try:
        files.append_record(
            places.hooks_log(),
            {"at": time.time(), "slot": slot, "run": token, "kind": kind,
             "error": error[:500]},
            max_bytes=runs.HOOKS_LOG_BYTES,
        )
    except Exception:  # noqa: BLE001 -- nothing left to log into
        pass


def move_home_once(slot: int, *, server_id: str | None = None,
                   retry_max: int = MOVE_RETRY_MAX,
                   window_s: float = MOVE_RETRY_WINDOW_S,
                   backoff_s: float = MOVE_RETRY_BACKOFF_S,
                   clock: Callable[[], float] = time.monotonic,
                   sleep: Callable[[float], None] = time.sleep) -> tuple[bool, str | None]:
    """Perform the primary home move for `slot`: confirm the recorded home pane in a
    fresh `cli list` on workspace `moxi-slot-<slot>` with tab title `moxi-home`, then
    call `cli activate-pane --pane-id <home pane>` once.

    Returns `(ok, error)`. If the home tab is gone, returns `(True, None)` without
    moving anything (doctor reports missing home tabs). Unreachable or timed-out CLI
    calls are retried at most `retry_max` times within `window_s` seconds; a call that
    succeeds is never repeated.
    """
    ws = wezterm.workspace_name(slot)
    hint_pane: str | None = None
    try:
        reg = registry.read()
        row = reg.rows.get(slot)
        if row is not None and row.backend is not None:
            if server_id is None or row.backend.server == server_id:
                hint_pane = row.backend.home_pane_id
    except RegistryError:
        hint_pane = None

    deadline = clock() + window_s
    last_error = "home move did not run"
    for attempt in range(1, retry_max + 1):
        left = deadline - clock()
        if left <= 0 and attempt > 1:
            break
        call_timeout_s = min(wezterm.MOVE_CALL_TIMEOUT_S, max(0.2, left))
        try:
            listed = wezterm.parse_panes(
                wezterm.cli("list", "--format", "json", timeout_s=call_timeout_s).out)
            home = None
            if hint_pane is not None:
                home = next((p for p in listed
                             if p.workspace == ws and p.tab_title == wezterm.HOME_TITLE
                             and p.pane_id == hint_pane), None)
            if home is None:
                home = next((p for p in listed
                             if p.workspace == ws and p.tab_title == wezterm.HOME_TITLE), None)
            if home is None:
                return True, None
            left_after = deadline - clock()
            act_timeout_s = min(wezterm.MOVE_CALL_TIMEOUT_S, max(0.2, left_after))
            wezterm.cli("activate-pane", "--pane-id", home.pane_id,
                        timeout_s=act_timeout_s)
            return True, None
        except (TryAgain, TmuxError) as exc:
            last_error = str(exc)
            if attempt < retry_max:
                remaining = deadline - clock()
                if remaining > 0:
                    sleep(min(backoff_s, remaining))
    return False, last_error


def _default_write_untrusted(slot: int, token: str) -> bool:
    return runs.write_ended(slot, token, None, None, time.time(),
                            only_if_absent=True, trust=False)


@dataclass
class SlotWatch:
    """In-memory state tracked by the watcher for one slot."""

    slot: int
    worker_endpoint: str | None = None
    worker_pane_id: str | None = None
    worker_proc: ProcRef | None = None
    current_token: str | None = None
    child_proc: ProcRef | None = None
    moved_tokens: list[str] = field(default_factory=list)
    untrusted_tokens: list[str] = field(default_factory=list)
    retired_tokens: list[str] = field(default_factory=list)
    worker_event: asyncio.Event = field(default_factory=asyncio.Event)
    ended_event: asyncio.Event = field(default_factory=asyncio.Event)
    #: Per run token being settled, set once its home move has finished (or given up).
    settling: dict[str, asyncio.Event] = field(default_factory=dict)

    def has_moved(self, token: str) -> bool:
        return token in self.moved_tokens

    def mark_moved(self, token: str) -> None:
        if token not in self.moved_tokens:
            self.moved_tokens.append(token)
            if len(self.moved_tokens) > MOVED_TOKENS_MAX:
                del self.moved_tokens[:-MOVED_TOKENS_MAX]

    def retire(self, token: str) -> None:
        if token not in self.retired_tokens:
            self.retired_tokens.append(token)
            if len(self.retired_tokens) > MOVED_TOKENS_MAX:
                del self.retired_tokens[:-MOVED_TOKENS_MAX]

    def has_untrusted(self, token: str) -> bool:
        return token in self.untrusted_tokens

    def mark_untrusted(self, token: str) -> None:
        if token not in self.untrusted_tokens:
            self.untrusted_tokens.append(token)
            if len(self.untrusted_tokens) > MOVED_TOKENS_MAX:
                del self.untrusted_tokens[:-MOVED_TOKENS_MAX]


class WatcherState:
    """In-memory server identity and watcher state served on the wrapper's IPC endpoint."""

    def __init__(self, *, mux_proc: subprocess.Popen | None, mux_pid: int,
                 mux_started: float, server_id: str, wrapper_pid: int | None = None,
                 alive_fn: Callable[[ProcRef | None], bool] = _default_alive,
                 move_home_fn: Callable[[int, str], tuple[bool, str | None]] | None = None,
                 write_untrusted_fn: Callable[[int, str], bool] = _default_write_untrusted,
                 log_failure_fn: Callable[[int, str, str, str], None] = log_hook_failure):
        self.mux_proc = mux_proc
        self.mux_pid = mux_pid
        self.mux_started = mux_started
        self.server_id = server_id
        self.wrapper_pid = os.getpid() if wrapper_pid is None else wrapper_pid
        self._alive_fn = alive_fn
        self._move_home_fn = (
            (lambda s, _tok: move_home_once(s, server_id=self.server_id))
            if move_home_fn is None else move_home_fn
        )
        self._write_untrusted_fn = write_untrusted_fn
        self._log_failure_fn = log_failure_fn
        self._slots: dict[int, SlotWatch] = {}
        self._pending_tasks: set[asyncio.Task] = set()

    def slot_watch(self, slot: int) -> SlotWatch:
        watch = self._slots.get(slot)
        if watch is None:
            watch = self._slots[slot] = SlotWatch(slot=slot)
        return watch

    def mux_alive(self) -> bool:
        if self.mux_proc is None:
            return True
        return self.mux_proc.poll() is None

    def ping_payload(self) -> dict[str, object]:
        return {
            "pid": self.mux_pid,
            "started": self.mux_started,
            "server_id": self.server_id,
            "wrapper_pid": self.wrapper_pid,
            "mux_alive": self.mux_alive(),
        }

    def _start_untrusted_write(self, slot: int, token: str) -> None:
        """Start the untrusted end write for `(slot, token)` at most once; nothing waits
        for it but the watcher's own shutdown."""
        watch = self.slot_watch(slot)
        if watch.has_untrusted(token):
            return
        watch.mark_untrusted(token)
        self._track(asyncio.create_task(self._write_untrusted(slot, token),
                                        name=f"moxi-slots-write-{slot}"))

    async def _write_untrusted(self, slot: int, token: str) -> None:
        try:
            await asyncio.to_thread(self._write_untrusted_fn, slot, token)
        except Exception as exc:  # noqa: BLE001 -- write failure logged for doctor
            self._log_failure_fn(slot, token, "write", f"{type(exc).__name__}: {exc}")

    async def _settle_end(self, slot: int, token: str, *, write_untrusted: bool) -> bool:
        """Handle a run end for `(slot, token)` at most once.

        Marks `token` moved synchronously before awaiting any I/O so a concurrent or
        repeated report for the same token never fires a second move. The end write
        and home move are independent: a failure in either never blocks the other.
        """
        watch = self.slot_watch(slot)
        if watch.has_moved(token):
            if write_untrusted:
                self._start_untrusted_write(slot, token)
            return False
        watch.mark_moved(token)
        done = watch.settling[token] = asyncio.Event()
        watch.ended_event.set()

        # The write runs beside the move: neither waits for the other.
        if write_untrusted:
            self._start_untrusted_write(slot, token)
        try:
            ok, err = await asyncio.to_thread(self._move_home_fn, slot, token)
        except Exception as exc:  # noqa: BLE001 -- move failure is logged for doctor
            ok, err = False, f"{type(exc).__name__}: {exc}"
        finally:
            done.set()
            watch.settling.pop(token, None)
        if not ok and err:
            self._log_failure_fn(slot, token, "move", err)
        return True

    def _track(self, task: asyncio.Task) -> None:
        self._pending_tasks.add(task)
        task.add_done_callback(self._pending_tasks.discard)

    def _schedule_end(self, slot: int, token: str, *, write_untrusted: bool) -> None:
        watch = self.slot_watch(slot)
        if watch.has_moved(token) and (not write_untrusted or watch.has_untrusted(token)):
            return
        self._track(asyncio.create_task(
            self._settle_end(slot, token, write_untrusted=write_untrusted),
            name=f"moxi-slots-end-{slot}",
        ))

    async def check_processes(self) -> None:
        """One pass checking whether any tracked worker or child has exited.

        Checks the worker before the child so a worker death whose Job Object also
        ended its child still records the watcher's untrusted `RunEnd`.
        """
        for watch in list(self._slots.values()):
            token = watch.current_token
            if not token:
                continue
            worker_dead = (watch.worker_proc is not None
                           and not self._alive_fn(watch.worker_proc))
            if worker_dead:
                if not watch.has_moved(token) or not watch.has_untrusted(token):
                    self._schedule_end(watch.slot, token, write_untrusted=True)
                continue
            if watch.has_moved(token):
                continue
            if watch.child_proc is not None and not self._alive_fn(watch.child_proc):
                self._schedule_end(watch.slot, token, write_untrusted=False)

    async def wait_pending(self) -> None:
        """Wait for every end settle and end write, including those a settle starts."""
        while True:
            pending = [task for task in self._pending_tasks if not task.done()]
            if not pending:
                return
            await asyncio.gather(*pending, return_exceptions=True)

    async def handle(self, conn: ipc.Connection, method: str, params: object) -> object:
        del conn
        data = params if isinstance(params, dict) else {}
        if method == "ping":
            return self.ping_payload()
        if method == "register_worker":
            return self._handle_register_worker(data)
        if method == "register_run":
            return await self._handle_register_run(data)
        if method == "register_child":
            return self._handle_register_child(data)
        if method == "report_end":
            return await self._handle_report_end(data)
        if method == "wait_worker":
            return await self._handle_wait_worker(data)
        if method == "wait_ended":
            return await self._handle_wait_ended(data)
        raise ipc.RpcError(-32601, f"unknown method {method!r}")

    def _require_slot(self, data: dict) -> int:
        slot = data.get("slot")
        if isinstance(slot, bool) or not isinstance(slot, int) or slot < 1:
            raise ipc.RpcError(-32602, "slot must be a positive integer")
        return slot

    def _handle_register_worker(self, data: dict) -> dict[str, object]:
        slot = self._require_slot(data)
        endpoint = data.get("endpoint")
        pane_id = data.get("pane_id")
        pid = data.get("pid")
        started = data.get("started")
        if (not isinstance(endpoint, str) or not endpoint
                or isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0
                or isinstance(started, bool) or not isinstance(started, (int, float))):
            raise ipc.RpcError(-32602, "invalid worker registration")
        watch = self.slot_watch(slot)
        watch.worker_endpoint = endpoint
        watch.worker_pane_id = str(pane_id) if pane_id is not None else watch.worker_pane_id
        watch.worker_proc = ProcRef(pid, float(started))
        watch.worker_event.set()
        return {"ok": True, "server_id": self.server_id}

    async def _handle_register_run(self, data: dict) -> dict[str, object]:
        slot = self._require_slot(data)
        token = data.get("token")
        if not isinstance(token, str) or not token:
            raise ipc.RpcError(-32602, "token must be a non-empty string")
        endpoint = data.get("endpoint")
        watch = self.slot_watch(slot)
        # Only the slot's registered worker places a run, and a run once ended or replaced
        # never becomes current again.
        if endpoint is not None and endpoint != watch.worker_endpoint:
            return {"ok": False, "why": "not the slot's registered run worker"}
        if token != watch.current_token and (watch.has_moved(token)
                                             or token in watch.retired_tokens):
            return {"ok": False, "why": "this run has already ended"}
        # Settle the previous run before accepting the next one so its end never moves a
        # person off the new run: its home move has finished, not only begun.
        prev = watch.current_token
        if prev is not None and prev != token:
            if not watch.has_moved(prev):
                worker_dead = (watch.worker_proc is None
                               or not self._alive_fn(watch.worker_proc))
                child_dead = (watch.child_proc is None
                              or not self._alive_fn(watch.child_proc))
                if worker_dead or child_dead:
                    await self._settle_end(slot, prev, write_untrusted=worker_dead)
            moving = watch.settling.get(prev)
            if moving is not None:
                try:
                    await asyncio.wait_for(moving.wait(), timeout=SETTLE_WAIT_S)
                except TimeoutError:
                    pass
            watch.retire(prev)
        watch.current_token = token
        watch.child_proc = None
        watch.ended_event = asyncio.Event()
        return {"ok": True}

    def _handle_register_child(self, data: dict) -> dict[str, object]:
        slot = self._require_slot(data)
        token = data.get("token")
        pid = data.get("pid")
        started = data.get("started")
        if (not isinstance(token, str) or not token
                or isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0
                or isinstance(started, bool) or not isinstance(started, (int, float))):
            raise ipc.RpcError(-32602, "invalid child registration")
        watch = self.slot_watch(slot)
        if watch.current_token != token:
            return {"ok": False}
        watch.child_proc = ProcRef(pid, float(started))
        return {"ok": True}

    async def _handle_report_end(self, data: dict) -> dict[str, object]:
        slot = self._require_slot(data)
        token = data.get("token")
        if not isinstance(token, str) or not token:
            raise ipc.RpcError(-32602, "token must be a non-empty string")
        watch = self.slot_watch(slot)
        if token != watch.current_token:
            # A run that is not the slot's current one moves nobody: its end was settled
            # when the next run was accepted, or it never started.
            return {"ok": True, "moved": False}
        moved = await self._settle_end(slot, token, write_untrusted=False)
        return {"ok": True, "moved": moved}

    async def _handle_wait_worker(self, data: dict) -> dict[str, object]:
        slot = self._require_slot(data)
        endpoint = data.get("endpoint")
        timeout_s = float(data.get("timeout_s", 5.0))
        if not isinstance(endpoint, str) or not endpoint:
            raise ipc.RpcError(-32602, "endpoint must be a non-empty string")
        watch = self.slot_watch(slot)
        deadline = time.monotonic() + max(0.0, timeout_s)
        while True:
            if watch.worker_endpoint == endpoint and watch.worker_proc is not None:
                return {
                    "ready": True,
                    "pid": watch.worker_proc.pid,
                    "started": watch.worker_proc.started,
                    "pane_id": watch.worker_pane_id,
                }
            left = deadline - time.monotonic()
            if left <= 0:
                return {"ready": False}
            watch.worker_event.clear()
            if watch.worker_endpoint == endpoint and watch.worker_proc is not None:
                continue
            try:
                await asyncio.wait_for(watch.worker_event.wait(), timeout=min(0.25, left))
            except TimeoutError:
                continue

    async def _handle_wait_ended(self, data: dict) -> dict[str, object]:
        slot = self._require_slot(data)
        token = data.get("token")
        timeout_s = float(data.get("timeout_s", 5.0))
        if not isinstance(token, str) or not token:
            raise ipc.RpcError(-32602, "token must be a non-empty string")
        watch = self.slot_watch(slot)
        deadline = time.monotonic() + max(0.0, timeout_s)
        while True:
            if watch.has_moved(token) or (watch.current_token is not None
                                          and watch.current_token != token):
                return {"ended": True}
            if watch.current_token == token:
                if watch.child_proc is not None and not self._alive_fn(watch.child_proc):
                    return {"ended": True}
                if watch.worker_proc is not None and not self._alive_fn(watch.worker_proc):
                    return {"ended": True}
            left = deadline - time.monotonic()
            if left <= 0:
                return {"ended": False}
            try:
                await asyncio.wait_for(watch.ended_event.wait(), timeout=min(0.25, left))
            except TimeoutError:
                continue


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


async def serve_mux(mux_proc: subprocess.Popen | None, state: WatcherState, *,
                    address: str | None = None,
                    stop_event: asyncio.Event | None = None) -> int:
    """Serve the watcher IPC endpoint and monitor processes until `mux_proc` exits or
    `stop_event` is set."""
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

    async def monitor() -> None:
        while not stop.is_set() and (mux_proc is None or mux_proc.poll() is None):
            await state.check_processes()
            try:
                await asyncio.wait_for(stop.wait(), timeout=MONITOR_POLL_S)
            except TimeoutError:
                continue

    async with await ipc.serve(addr, state.handle):
        mon_task = asyncio.create_task(monitor(), name="moxi-slots-monitor")
        try:
            while not stop.is_set() and (mux_proc is None or mux_proc.poll() is None):
                try:
                    await asyncio.wait_for(stop.wait(), timeout=MUX_POLL_S)
                except TimeoutError:
                    continue
        finally:
            mon_task.cancel()
            try:
                await mon_task
            except asyncio.CancelledError:
                pass
            await state.wait_pending()
    code = None if mux_proc is None else mux_proc.poll()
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
            exit_code = aio.run(lambda: serve_mux(mux_proc, state), workers=4)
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


__all__ = ["MUX_POLL_S", "MONITOR_POLL_S", "MOVE_RETRY_MAX", "MOVE_RETRY_WINDOW_S",
           "MOVE_RETRY_BACKOFF_S", "MOVED_TOKENS_MAX", "SETTLE_WAIT_S", "server_env", "mux_argv",
           "log_hook_failure", "move_home_once", "SlotWatch", "WatcherState",
           "serve_mux", "main", "ensure"]
