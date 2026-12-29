"""The native Windows run worker (`moxi-slots-run`), job worker (`--job`), and
WezTerm backend runtime operations (start, respawn, wait, jobs, screen answers, use).

`moxi-slots-run` runs inside a slot's run tab (or a job's tab in `moxi-jobs`) and serves
one random endpoint through `moxi.ipc.address("slots", <endpoint>)`. It accepts a launch
only when the registry row's slot/job, server id and run token match, resolves `argv[0]`
against the launch's cwd and environment, enforces the batch-file rule (`batch-argv`),
applies the Windows terminal-names rule, and spawns one child at a time under
`moxi.proc.spawn(..., lifeline="watch")`. A slot's child gets a job with the pane's
memory limit when configured.
"""

from __future__ import annotations

import argparse
import asyncio
import dataclasses
import os
import secrets
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Mapping, Sequence

from moxi import aio, exit as codes, ipc, log, paths, proc

from . import (answer, launch, places, registry, runs, settings, shell, slots, trampoline,
               watcher, wezterm)
from .errors import PaneCapError, Refused, RegistryError, TmuxError, TryAgain, UsageError
from .model import (ENDED, FAILED, FREE, MISSING, STARTED, UNCONFIRMED, Ended, Hold, Job,
                    Last, PaneScope, PaneUse, Placed, RunEnd)
from .registry import BackendRow, JobRecord, ProcRef, Row as SlotRow


def _job_cap_failed(exc: OSError) -> bool:
    """Recognize a cap refusal or an error from the core's Windows job setup."""
    if isinstance(exc, proc.CapError):
        return True
    # The core's job setup adds the operation to the native error text.
    # A CreateProcess error carries only the system's error text.
    return getattr(exc, "winerror", None) is not None and (exc.strerror or "").startswith((
        "CreateFileMappingW failed:",
        "CreateIoCompletionPort failed:",
        "CreateJobObjectW failed:",
        "MapViewOfFile failed:",
        "SetInformationJobObject failed:",
        "opening process ",
        "putting process ",
    ))


#: Windows batch file endings run through `cmd.exe`, equal to
#: `moxi_launcher.targets.BATCH_ENDINGS`.
BATCH_ENDINGS = (".cmd", ".bat")
#: Characters whose `cmd.exe` meaning breaks batch argv preservation, equal to
#: `moxi_launcher.tick.BATCH_ARGV_SPECIAL`.
BATCH_ARGV_SPECIAL = frozenset('&|<>^%!"()\r\n')
#: Seconds `start_run` / `respawn_run` / `run_job` wait for a worker launch verdict. A
#: slot's launch waits `REGISTER_RUN_S` more: its worker first waits that long for the
#: watcher to take the run.
LAUNCH_BOUND_S = 5.0
#: Seconds waited for a newly spawned worker tab to register its IPC endpoint.
WORKER_READY_S = 10.0
#: Seconds a job record with no worker recorded yet reads as starting, not held: `run_job`
#: waits up to `WORKER_READY_S` for the worker's ping, then up to the module lock's wait
#: to record it, plus a margin.
JOB_STARTING_S = WORKER_READY_S + registry.LOCK_WAIT + 5.0
#: Seconds `wait_ended` waits, once a run's child is dead, for the worker's end record
#: (whose write waits on the module lock) while the worker lives.
END_RECORD_WAIT_S = registry.LOCK_WAIT
#: Seconds between `wait_ended`'s registry reads when nothing else waits between them.
END_POLL_S = 0.05
#: Seconds a run worker waits for the watcher to take its run, which first settles the
#: slot's previous run end (its home move included).
REGISTER_RUN_S = watcher.SETTLE_WAIT_S + 2.0
#: ANSI/control sequences sent through `wezterm cli send-text --no-paste` for `answer.KEYS`.
KEY_SEQUENCES = {"Enter": "\r", "Up": "\x1b[A", "Down": "\x1b[B"}


def _has_dir_part(program: str) -> bool:
    return "/" in program or "\\" in program or bool(os.path.dirname(program))


def resolve_command(argv0: str, cwd: str, env: Mapping[str, str]) -> str | None:
    """Resolve `argv0` against the launch's `cwd` and `env`, never the worker's cwd.

    A relative path with a folder part is joined to `cwd` before `moxi.paths.which`
    checks it with `env`'s `PATHEXT`. A bare name is looked up on `env`'s `PATH` only.
    """
    if not argv0:
        return None
    if _has_dir_part(argv0):
        candidate = argv0 if settings._is_abs_path(argv0) else os.path.join(cwd, argv0)
        return paths.which(os.path.normpath(candidate), env)
    return paths.which(argv0, env)


def check_batch_argv(program: str, argv: Sequence[str]) -> tuple[bool, str]:
    """Check the batch-file rule for resolved `program` and `argv`.

    Returns `(True, "")` when safe, or `(False, words)` when `program` ends in
    `BATCH_ENDINGS` and any argument in `argv[1:]` holds a character of
    `BATCH_ARGV_SPECIAL`.
    """
    if program.lower().endswith(BATCH_ENDINGS) and any(
            BATCH_ARGV_SPECIAL.intersection(word) for word in argv[1:]):
        return False, (
            f"{program} can't take these words through a batch file safely; "
            "run an .exe, or pass the words another way"
        )
    return True, ""


def flush_console_input() -> None:
    """Discard any unread console input events before starting the next child on Windows."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        std_input_handle = -10
        handle = ctypes.windll.kernel32.GetStdHandle(std_input_handle)
        if handle and handle != -1:
            ctypes.windll.kernel32.FlushConsoleInputBuffer(handle)
    except Exception:  # noqa: BLE001 -- best-effort console flush
        pass


def _watcher_call(method: str, params: dict[str, object], *,
                  timeout_s: float = wezterm.CLI_TIMEOUT_S) -> dict | None:
    try:
        addr = ipc.address(places.MODULE, wezterm.WATCHER_ENDPOINT)
        with ipc.connect(addr, timeout_s=timeout_s) as client:
            ans = client.call(method, params, timeout_s=timeout_s)
            return ans if isinstance(ans, dict) else None
    except (ipc.IpcError, OSError, ValueError):
        return None


def _worker_call(endpoint: str, method: str, params: dict[str, object], *,
                 timeout_s: float = LAUNCH_BOUND_S) -> dict:
    addr = ipc.address(places.MODULE, endpoint)
    with ipc.connect(addr, timeout_s=timeout_s) as client:
        ans = client.call(method, params, timeout_s=timeout_s)
        if not isinstance(ans, dict):
            raise TmuxError(f"run worker at {endpoint} returned malformed answer")
        return ans


def _worker_ping(endpoint: str, *, timeout_s: float = 1.0) -> dict | None:
    try:
        return _worker_call(endpoint, "ping", {}, timeout_s=timeout_s)
    except (ipc.IpcError, OSError, ValueError, TmuxError):
        return None


def _proc_alive(ref: ProcRef | None) -> bool:
    if ref is None:
        return False
    return proc.alive(proc.ProcId(ref.pid, ref.started))


def _worker_script() -> str:
    try:
        return str(paths.script(wezterm.RUN_SCRIPT))
    except FileNotFoundError as exc:
        raise TmuxError(f"{exc}; reinstall slots (`{settings.REINSTALL}`)") from None


# -- run worker process (`moxi-slots-run`) -----------------------------------------------

class RunWorker:
    """In-tab IPC worker that launches one child at a time under a core watch lifeline."""

    def __init__(self, *, endpoint: str, server_id: str, slot: int | None = None,
                 job_name: str | None = None, pane_id: str | None = None,
                 pane_env: Mapping[str, str] | None = None,
                 watcher_call_fn: Callable[[str, dict[str, object]], dict | None] | None = None,
                 spawn_fn: Callable[..., subprocess.Popen] | None = None,
                 kill_pane_fn: Callable[[str], None] | None = None):
        if (slot is None) == (job_name is None):
            raise ValueError("RunWorker requires exactly one of slot or job_name")
        self.endpoint = endpoint
        self.server_id = server_id
        self.slot = slot
        self.job_name = job_name
        self.pane_id = pane_id or os.environ.get("WEZTERM_PANE") or None
        self.pane_env = dict(os.environ if pane_env is None else pane_env)
        self._watcher_call = (
            (lambda m, p: _watcher_call(
                m, p, timeout_s=REGISTER_RUN_S if m == "register_run"
                else wezterm.CLI_TIMEOUT_S))
            if watcher_call_fn is None else watcher_call_fn
        )
        self._spawn = proc.spawn if spawn_fn is None else spawn_fn
        self._kill_pane = (
            (lambda pid: wezterm.cli("kill-pane", "--pane-id", pid, check=False))
            if kill_pane_fn is None else kill_pane_fn
        )
        self._lock = threading.Lock()
        self._active_child: subprocess.Popen | None = None
        self._stop_event: asyncio.Event | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._wait_threads: list[threading.Thread] = []
        self._launching = 0
        self._stop_pending = False

    def is_job(self) -> bool:
        return self.job_name is not None

    def child_running(self) -> bool:
        with self._lock:
            return self._active_child is not None and self._active_child.poll() is None

    def busy(self) -> bool:
        """Whether a child of this worker runs or a launch is still being handled."""
        with self._lock:
            return self._launching > 0 or (self._active_child is not None
                                           and self._active_child.poll() is None)

    def register_with_watcher(self) -> bool:
        if self.slot is None:
            return True
        ident = proc.identity(os.getpid())
        started = ident.started if ident is not None else time.time()
        ans = self._watcher_call("register_worker", {
            "slot": self.slot,
            "endpoint": self.endpoint,
            "pane_id": self.pane_id,
            "pid": os.getpid(),
            "started": started,
        })
        return bool(ans and ans.get("ok"))

    def _signal_stop(self) -> None:
        """Stop serving; while a launch is being answered, stop once its answer is
        queued, so the caller always gets it."""
        with self._lock:
            if self._launching:
                self._stop_pending = True
                return
        if self._loop is not None and self._stop_event is not None:
            try:
                self._loop.call_soon_threadsafe(self._stop_event.set)
            except RuntimeError:
                pass

    def _verify_request(self, data: dict) -> tuple[str, list[str], dict[str, str], str]:
        req_server = data.get("server")
        token = data.get("token")
        argv = data.get("argv")
        env = data.get("env")
        cwd = data.get("cwd")
        if req_server != self.server_id or not isinstance(token, str) or not token:
            raise ipc.RpcError(-32010, "launch server or token rejected")
        if (not isinstance(argv, list) or not argv
                or not all(isinstance(a, str) for a in argv)
                or not isinstance(env, dict)
                or not all(isinstance(k, str) and isinstance(v, str) for k, v in env.items())
                or not isinstance(cwd, str) or not cwd):
            raise ipc.RpcError(-32602, "invalid launch payload")

        try:
            reg = registry.read()
        except RegistryError as exc:
            raise ipc.RpcError(-32011, f"registry unreadable: {exc}") from None

        if self.slot is not None:
            if data.get("slot") != self.slot:
                raise ipc.RpcError(-32010, "launch slot mismatch")
            row = reg.rows.get(self.slot)
            if (row is None or row.last is None or row.last.run != token
                    or row.last.server != self.server_id):
                raise ipc.RpcError(-32010, "launch token does not match registry row")
        else:
            assert self.job_name is not None
            if data.get("job") != self.job_name:
                raise ipc.RpcError(-32010, "launch job mismatch")
            jrec = reg.jobs.get(self.job_name)
            if (jrec is None or jrec.worker_token != token
                    or jrec.server != self.server_id):
                raise ipc.RpcError(-32010, "job token does not match registry record")
        return token, argv, env, cwd

    def _finish_job_record(self, token: str) -> None:
        assert self.job_name is not None
        try:
            with registry.locked(timeout=5.0):
                reg = registry.read()
                jrec = reg.jobs.get(self.job_name)
                if jrec is not None and jrec.worker_token == token:
                    del reg.jobs[self.job_name]
                    registry.write(reg)
        except Exception:  # noqa: BLE001 -- best-effort cleanup on job end
            pass

    def _record_slot_end(self, token: str, status: int | None) -> None:
        assert self.slot is not None
        try:
            runs.write_ended(self.slot, token, status, None, time.time())
        except Exception as exc:  # noqa: BLE001 -- logged for doctor; never stops watcher report
            watcher.log_hook_failure(self.slot, token, "write", f"{type(exc).__name__}: {exc}")

    def _wait_slot_child(self, child: subprocess.Popen, token: str) -> None:
        assert self.slot is not None
        try:
            code = _wait_ignoring_interrupt(child)
        finally:
            _close_child_jobs(child)
            with self._lock:
                if self._active_child is child:
                    self._active_child = None
        self._record_slot_end(token, code)
        self._watcher_call("report_end", {
            "slot": self.slot, "token": token, "status": code, "reason": "child-exit",
        })

    def _wait_job_child(self, child: subprocess.Popen, token: str) -> None:
        try:
            _wait_ignoring_interrupt(child)
        finally:
            _close_child_jobs(child)
            with self._lock:
                if self._active_child is child:
                    self._active_child = None
        self._finish_job_record(token)
        if self.pane_id:
            try:
                self._kill_pane(self.pane_id)
            except Exception:  # noqa: BLE001 -- best-effort tab cleanup
                pass
        self._signal_stop()

    def _end_unstarted(self, token: str, reason: str) -> None:
        """End run `token`, which started no child: the slot's end write and watcher
        report, or a job's record removal and worker stop."""
        if self.slot is not None:
            self._record_slot_end(token, None)
            self._watcher_call("report_end", {
                "slot": self.slot, "token": token, "reason": reason,
            })
        else:
            self._finish_job_record(token)
            self._signal_stop()

    def _spawn_slot(self, argv: list[str], cwd: str,
                    env: dict[str, str]) -> tuple[subprocess.Popen, PaneScope | None]:
        cap, required, swap_mib = shell.windows_pane_cap()
        if cap is not None:
            try:
                child = self._spawn(argv, lifeline="watch", cwd=cwd, env=env, cap=cap)
            except OSError as exc:
                if not _job_cap_failed(exc):
                    raise
                why = f"no memory limit could be made here: {exc}"
                if required:
                    raise PaneCapError(f"{shell.REQUIRED}, and {why}") from None
                print(f"{wezterm.RUN_SCRIPT}: {why}", file=sys.stderr, flush=True)
            else:
                return child, PaneScope("", None, child.pid, cap.max_mib, cap.swap_max_mib)
        elif swap_mib:
            print(f"{wezterm.RUN_SCRIPT}: Windows slot runs ignore {shell.SWAP_KEY}. "
                  f"Set {shell.MAX_KEY} to limit this slot's memory.", file=sys.stderr, flush=True)
        return self._spawn(argv, lifeline="watch", cwd=cwd, env=env), None

    def _commit_child(self, token: str, child_argv: list[str], cwd: str,
                      child_env: dict[str, str]) -> tuple[subprocess.Popen, float] | None:
        """Spawn the child and record it in the registry under one hold of the module
        lock, only while `token` is still the open run of this worker's slot or job.

        Returns `(child, started)`, or None when the caller has since withdrawn or
        replaced the launch. A spawn error propagates with nothing recorded. Once the
        child is started it is kept even when its record cannot be written: the caller
        records it from the answer."""
        with registry.locked():
            reg = registry.read()
            row = jrec = None
            if self.slot is not None:
                row = reg.rows.get(self.slot)
                if (row is None or row.backend is None or row.last is None
                        or row.last.run != token or row.last.ended is not None):
                    return None
            else:
                assert self.job_name is not None
                jrec = reg.jobs.get(self.job_name)
                if jrec is None or jrec.worker_token != token:
                    return None
            if row is not None:
                child, scope = self._spawn_slot(child_argv, cwd, child_env)
                row.last = dataclasses.replace(row.last, scope=scope)
            else:
                child = self._spawn(child_argv, lifeline="watch", cwd=cwd, env=child_env)
            with self._lock:
                self._active_child = child
            ident = proc.identity(child.pid)
            started = ident.started if ident is not None else time.time()
            ref = ProcRef(child.pid, started)
            if row is not None and row.backend is not None:
                row.backend.child_proc = ref
                row.backend.exec_outcome = STARTED
                row.backend.exec_line = "exec"
            elif jrec is not None:
                jrec.child_proc = ref
            try:
                registry.write(reg)
            except Exception as exc:  # noqa: BLE001 -- the child runs; the caller records it
                if self.slot is not None:
                    watcher.log_hook_failure(self.slot, token, "write",
                                             f"{type(exc).__name__}: {exc}")
        return child, started

    def _handle_launch_sync(self, data: dict) -> dict[str, object]:
        token, argv, launch_env, cwd = self._verify_request(data)
        with self._lock:
            if self._active_child is not None and self._active_child.poll() is None:
                return {"status": "refused", "reason": "live-pane",
                        "words": "a child is still running in this worker"}

        resolved = resolve_command(argv[0], cwd, launch_env)
        if resolved is not None:
            safe, why = check_batch_argv(resolved, argv)
            if not safe:
                if self.is_job():
                    self._finish_job_record(token)
                    self._signal_stop()
                return {"status": "refused", "reason": "batch-argv", "words": why}

        # Register the run token with the watcher before starting (or failing lookup),
        # so the watcher settles any prior run first. A run the watcher did not take is
        # never started: nothing would see its end or move a person home after it.
        if self.slot is not None:
            taken = self._watcher_call("register_run", {
                "slot": self.slot, "token": token, "endpoint": self.endpoint})
            if not (taken and taken.get("ok")):
                why = (taken or {}).get("why") or "it gave no answer"
                self._end_unstarted(token, "unregistered")
                return {"status": "failed",
                        "line": f"failed: the slots server did not take the run: {why}"}

        if resolved is None:
            self._end_unstarted(token, "lookup-failed")
            return {"status": "failed", "line": f"failed: command not found: {argv[0]}"}

        flush_console_input()
        child_env = trampoline.windows_child_env(launch_env, self.pane_env)
        try:
            committed = self._commit_child(token, [resolved, *argv[1:]], cwd, child_env)
        except PaneCapError as exc:
            self._end_unstarted(token, "pane-cap")
            return {"status": "cap-error", "words": str(exc)}
        except Exception as exc:  # noqa: BLE001 -- any spawn failure ends the run as failed
            self._end_unstarted(token, "spawn-failed")
            return {"status": "failed", "line": f"failed: {exc}"}
        if committed is None:
            self._end_unstarted(token, "withdrawn")
            return {"status": "failed",
                    "line": "failed: the launch was withdrawn before it started"}
        child, started = committed

        if self.slot is not None:
            self._watcher_call("register_child", {
                "slot": self.slot, "token": token, "pid": child.pid, "started": started,
            })
            thread = threading.Thread(
                target=self._wait_slot_child, args=(child, token),
                name=f"moxi-slots-wait-{self.slot}", daemon=True)
        else:
            thread = threading.Thread(
                target=self._wait_job_child, args=(child, token),
                name=f"moxi-slots-job-{self.job_name}", daemon=True)
        self._wait_threads.append(thread)
        thread.start()
        return {"status": "started", "pid": child.pid, "started": started, "line": "exec"}

    async def handle(self, conn: ipc.Connection, method: str, params: object) -> object:
        del conn
        data = params if isinstance(params, dict) else {}
        if method == "ping":
            ident = proc.identity(os.getpid())
            return {
                "ok": True,
                "pid": os.getpid(),
                "started": ident.started if ident is not None else time.time(),
                "slot": self.slot,
                "job": self.job_name,
                "pane_id": self.pane_id,
                "busy": self.busy(),
            }
        if method == "launch":
            with self._lock:
                self._launching += 1
            try:
                return await asyncio.to_thread(self._handle_launch_sync, data)
            finally:
                with self._lock:
                    self._launching -= 1
                    stop_now = self._stop_pending and not self._launching
                    if stop_now:
                        self._stop_pending = False
                # The answer is queued as this handler returns, before the server's
                # stop wait wakes and closes it.
                if stop_now and self._stop_event is not None:
                    self._stop_event.set()
        if method == "stop":
            self._signal_stop()
            return {"ok": True}
        raise ipc.RpcError(-32601, f"unknown method {method!r}")

    async def serve(self, *, address: str | None = None,
                    stop_event: asyncio.Event | None = None) -> int:
        self._loop = asyncio.get_running_loop()
        self._stop_event = asyncio.Event() if stop_event is None else stop_event
        addr = ipc.address(places.MODULE, self.endpoint) if address is None else address
        async with await ipc.serve(addr, self.handle):
            if self.slot is not None:
                await asyncio.to_thread(self.register_with_watcher)
            await self._stop_event.wait()
        return codes.OK


def _wait_ignoring_interrupt(child: subprocess.Popen) -> int:
    while True:
        try:
            return int(child.wait())
        except KeyboardInterrupt:
            continue


def _close_child_jobs(child: subprocess.Popen) -> None:
    """Release the memory job's watch and the child's lifeline when its run ends."""
    for job in (getattr(child, "cap_job", None), getattr(child, "lifeline", None)):
        if job is not None:
            try:
                job.close()
            except OSError:
                pass


def main(argv: list[str] | None = None) -> int:
    """`moxi-slots-run`: run-tab or one-shot job worker on native Windows."""
    parser = argparse.ArgumentParser(prog=wezterm.RUN_SCRIPT)
    parser.add_argument("--slot", type=int, default=None)
    parser.add_argument("--job", type=str, default=None)
    parser.add_argument("--endpoint", required=True)
    parser.add_argument("--server", required=True)
    parser.add_argument("--pane-id", default=None)
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    logger = log.setup(places.MODULE, "info")
    if (args.slot is None) == (args.job is None):
        logger.error("give either --slot or --job")
        return codes.USAGE
    worker = RunWorker(endpoint=args.endpoint, server_id=args.server,
                       slot=args.slot, job_name=args.job, pane_id=args.pane_id)
    while True:
        try:
            return aio.run(lambda: worker.serve(), workers=2)
        except KeyboardInterrupt:
            if worker.child_running():
                continue
            return codes.OK


# -- backend runtime calls (start, respawn, wait, jobs, answers, pane_use) ---------------

@dataclasses.dataclass(frozen=True)
class _SpawnedWorker:
    tab_id: str
    pane_id: str
    endpoint: str
    worker_proc: ProcRef


def _spawn_slot_worker(number: int, home_pane_id: str, server_id: str) -> _SpawnedWorker:
    endpoint = f"run-{number}-{secrets.token_hex(6)}"
    script = _worker_script()
    spawned = wezterm.cli(
        "spawn", "--pane-id", home_pane_id, "--",
        script, "--slot", str(number), "--endpoint", endpoint, "--server", server_id,
    )
    pane_id = spawned.out.strip().splitlines()[-1].strip() if spawned.out.strip() else ""
    if not pane_id:
        raise TmuxError(f"wezterm cli spawn gave no pane id for slot {number}'s run worker")
    ready = _watcher_call("wait_worker", {
        "slot": number, "endpoint": endpoint, "timeout_s": WORKER_READY_S,
    }, timeout_s=WORKER_READY_S + 2.0)
    if not ready or not ready.get("ready"):
        wezterm.cli("kill-pane", "--pane-id", pane_id, check=False)
        raise TryAgain(f"slot {number}'s run worker did not register within {WORKER_READY_S:g} s")
    listed = wezterm.parse_panes(wezterm.cli("list", "--format", "json").out)
    pane = next((p for p in listed if p.pane_id == pane_id), None)
    tab_id = pane.tab_id if pane is not None else pane_id
    return _SpawnedWorker(
        tab_id=tab_id,
        pane_id=pane_id,
        endpoint=endpoint,
        worker_proc=ProcRef(int(ready["pid"]), float(ready["started"])),
    )


def _find_home_pane(number: int, be: BackendRow | None) -> str:
    ws = wezterm.workspace_name(number)
    listed = wezterm.parse_panes(wezterm.cli("list", "--format", "json").out)
    hint = be.home_pane_id if be is not None else None
    if hint is not None:
        found = next((p for p in listed if p.workspace == ws and p.pane_id == hint), None)
        if found is not None:
            return found.pane_id
    found = next((p for p in listed if p.workspace == ws and p.tab_title == wezterm.HOME_TITLE),
                 None)
    if found is None:
        found = next((p for p in listed if p.workspace == ws), None)
    if found is None:
        raise Refused("missing", f"slot {number} has no live workspace; `moxi slots create "
                                 f"{number}` makes it again")
    return found.pane_id


def _worker_is_usable(be: BackendRow | None, server_id: str, number: int,
                      occupied: str) -> bool:
    """Whether slot `number`'s recorded run worker takes the next launch; refuses with
    `occupied` when it answers that a child of its own still runs."""
    if (be is None or be.server != server_id or not be.worker_endpoint
            or not be.run_pane_id or not _proc_alive(be.worker_proc)):
        return False
    pong = _worker_ping(be.worker_endpoint, timeout_s=1.0)
    if pong and pong.get("ok") and pong.get("busy"):
        raise Refused(occupied, f"slot {number}'s run worker still runs a child; wait for "
                                "it to end, or pick another slot")
    return bool(pong and pong.get("ok"))


def _cli_quiet(*args: str) -> None:
    """A WezTerm CLI call whose failure or timeout changes no verdict."""
    try:
        wezterm.cli(*args, check=False)
    except (TryAgain, TmuxError, settings.NotSetUp):
        pass


@dataclasses.dataclass(frozen=True)
class _Claim:
    """A launch's hold on slot `number`: its token, written under the module lock, and
    the row as it was, to put back when the launch is refused or never placed."""

    number: int
    token: str
    server_id: str
    prev_last: Last | None
    prev_hold: Hold | None
    prev_backend: BackendRow


def _claim_locked(reg: registry.Registry, number: int, server_id: str, *, label: str,
                  meta: dict | None, hold: str | None, status_trusted: bool) -> _Claim:
    """Write a new run token into slot `number`'s row in `reg` (the caller holds the
    lock and writes `reg`). The slot then reads occupied until the launch is decided."""
    row = reg.rows.get(number)
    if row is None or row.backend is None or row.backend.server != server_id:
        raise Refused("missing", f"slot {number} has no live workspace; `moxi slots create "
                                 f"{number}` makes it again")
    claim = _Claim(number, runs.new_token(), server_id, row.last, row.hold,
                   dataclasses.replace(row.backend))
    be = row.backend
    be.worker_token = claim.token
    be.child_proc = None
    be.exec_outcome = None
    be.exec_line = None
    row.last = Last(time.time(), label, meta, run=claim.token, server=server_id,
                    status_trusted=status_trusted)
    if hold is not None and row.hold is not None and row.hold.holder == hold:
        row.hold = None
    return claim


def _release_claim(claim: _Claim) -> None:
    """Put slot `claim.number`'s row back as it was, while `claim` is still its run."""
    with registry.locked():
        reg = registry.read()
        row = reg.rows.get(claim.number)
        if row is not None and row.last is not None and row.last.run == claim.token:
            row.last = claim.prev_last
            row.hold = claim.prev_hold
            row.backend = claim.prev_backend
            registry.write(reg)


def _settle_unanswered(claim: _Claim) -> tuple[str, str, ProcRef | None]:
    """Decide a launch whose worker gave no answer: `(outcome, line, child)`.

    Under the module lock the worker either recorded its child (started) or ended the
    run (failed); otherwise the run is ended here, untrusted, and the worker, which
    starts a child only while the run is open, never starts it (unconfirmed)."""
    try:
        with registry.locked():
            reg = registry.read()
            row = reg.rows.get(claim.number)
            if (row is None or row.backend is None or row.last is None
                    or row.last.run != claim.token):
                return UNCONFIRMED, "unconfirmed", None
            be = row.backend
            if be.child_proc is not None:
                return STARTED, be.exec_line or "exec", be.child_proc
            if row.last.ended is None:
                row.last = runs._with_ended(row.last, RunEnd(time.time(), None, None),
                                            trust=False)
                be.exec_outcome = UNCONFIRMED
                be.exec_line = "unconfirmed"
                registry.write(reg)
                return UNCONFIRMED, "unconfirmed", None
            be.exec_outcome = be.exec_outcome or FAILED
            be.exec_line = be.exec_line or "failed"
            registry.write(reg)
            return FAILED, be.exec_line, None
    except TryAgain:
        return UNCONFIRMED, "unconfirmed", None


def _record_outcome(claim: _Claim, outcome: str, line: str,
                    child: ProcRef | None) -> None:
    with registry.locked():
        reg = registry.read()
        row = reg.rows.get(claim.number)
        if (row is not None and row.last is not None and row.last.run == claim.token
                and row.backend is not None):
            if child is not None:
                row.backend.child_proc = child
            row.backend.exec_outcome = outcome
            row.backend.exec_line = line
            registry.write(reg)


def _place_wezterm(claim: _Claim, *, argv: list[str], env: dict[str, str], cwd: str,
                   label: str, made_new: bool, occupied: str) -> Placed:
    """Place `claim`'s launch: reuse the slot's idle run worker or open a fresh run tab,
    send the launch, and record its verdict. The old run tab is removed only once the
    new one holds the run; a refused or unplaced launch removes the new tab instead."""
    number, token, server_id = claim.number, claim.token, claim.server_id
    be_pre = claim.prev_backend
    spawned: _SpawnedWorker | None = None
    old_run_pane: str | None = None
    try:
        if _worker_is_usable(be_pre, server_id, number, occupied):
            assert be_pre.worker_endpoint is not None and be_pre.run_pane_id is not None
            endpoint = be_pre.worker_endpoint
            run_pane_id = be_pre.run_pane_id
            run_tab_id = be_pre.run_tab_id or run_pane_id
        else:
            if be_pre.server == server_id and be_pre.run_pane_id:
                old_run_pane = be_pre.run_pane_id
            home_pane_id = _find_home_pane(number, be_pre)
            spawned = _spawn_slot_worker(number, home_pane_id, server_id)
            with registry.locked():
                reg = registry.read()
                row = reg.rows.get(number)
                if (row is None or row.backend is None or row.last is None
                        or row.last.run != token):
                    raise Refused("missing", f"slot {number} was removed while its launch "
                                             "was placed")
                be = row.backend
                be.run_tab_id = spawned.tab_id
                be.run_pane_id = spawned.pane_id
                be.worker_endpoint = spawned.endpoint
                be.worker_proc = spawned.worker_proc
                registry.write(reg)
            endpoint = spawned.endpoint
            run_pane_id = spawned.pane_id
            run_tab_id = spawned.tab_id
    except BaseException:
        if spawned is not None:
            _cli_quiet("kill-pane", "--pane-id", spawned.pane_id)
        _release_claim(claim)
        raise

    try:
        ans = _worker_call(endpoint, "launch", {
            "slot": number,
            "server": server_id,
            "token": token,
            "argv": argv,
            "env": env,
            "cwd": cwd,
            "label": label,
        }, timeout_s=REGISTER_RUN_S + LAUNCH_BOUND_S)
    except (ipc.IpcError, OSError, TmuxError):
        outcome, line, child = _settle_unanswered(claim)
    else:
        status = ans.get("status")
        if status in ("refused", "cap-error"):
            if spawned is not None:
                _cli_quiet("kill-pane", "--pane-id", spawned.pane_id)
            _release_claim(claim)
            if status == "cap-error":
                raise PaneCapError(str(ans["words"]))
            raise Refused(str(ans.get("reason") or "batch-argv"),
                          str(ans.get("words") or "launch refused"))
        if status == "started":
            outcome, line = STARTED, str(ans.get("line") or "exec")
            child = ProcRef(int(ans["pid"]), float(ans["started"]))
        else:
            outcome, line, child = FAILED, str(ans.get("line") or "failed"), None
        _record_outcome(claim, outcome, line, child)

    if outcome == STARTED:
        _cli_quiet("set-tab-title", "--pane-id", run_pane_id, label)
        _cli_quiet("activate-pane", "--pane-id", run_pane_id)
    if old_run_pane and old_run_pane != run_pane_id:
        _cli_quiet("kill-pane", "--pane-id", old_run_pane)
    return Placed(number, run_pane_id, run_tab_id, outcome, line, None, made_new=made_new)


def _pane_argv(argv: list[str], env: dict[str, str], cwd: str) -> list[str]:
    """`shell.pane_argv` for a detached job tab, where no cap holds above the pane.
    A command not found is left alone: the worker says so. Raises `PaneCapError` while
    the pane cap is on, since none is made for the tab, and while the core's
    `memory_cap.required` is on with the pane cap off."""
    if resolve_command(argv[0], cwd, env) is None:
        return list(argv)
    return shell.pane_argv(argv, env, above=lambda: None)


def start_run(backend_obj: wezterm.WezTermBackend, slot: int | str | None,
              argv: list[str], *, env: dict[str, str], cwd: str, label: str,
              meta: dict | None, hold: str | None, create: bool,
              status_trusted: bool) -> Placed:
    backend_obj.ensure()
    server_id = _live_server_id()
    made_new = False
    with registry.locked():
        reg = registry.read()
        listing = backend_obj.snapshot(reg)
        if slot is None:
            found = next((s for s in listing.slots
                          if launch._takes(s, hold, create=create)), None)
            if found is not None and found.state == MISSING:
                number = found.number
                backend_obj.create_slot(number, reg)
                reg.rows[number].created = time.time()
            elif found is not None:
                number = found.number
            elif create:
                slots.refuse_past_cap(reg, 1, launch=True)
                number = slots._lowest_free(reg, listing)
                if number is None:
                    raise Refused("no-free-slot",
                                  "every number from 1 to 999 is a slot and none takes a "
                                  "launch")
                reg.rows[number] = SlotRow(time.time())
                try:
                    backend_obj.create_slot(number, reg)
                except BaseException:
                    reg.rows.pop(number, None)
                    raise
                made_new = True
            else:
                raise Refused("no-free-slot",
                              "no slot is free; `moxi slots create` makes one, or start "
                              "with create=True")
        else:
            number = slots.resolve(slot, reg)
            found = launch._registered(listing.find(number), number, reg)
            launch._taken(found, number, hold, occupied="occupied")
        claim = _claim_locked(reg, number, server_id, label=label, meta=meta, hold=hold,
                              status_trusted=status_trusted)
        registry.write(reg)

    return _place_wezterm(claim, argv=argv, env=env, cwd=cwd, label=label,
                          made_new=made_new, occupied="occupied")


def respawn_run(backend_obj: wezterm.WezTermBackend, slot: int | str,
                argv: list[str], *, env: dict[str, str], cwd: str, label: str,
                meta: dict | None, hold: str | None, status_trusted: bool) -> Placed:
    backend_obj.ensure()
    server_id = _live_server_id()
    with registry.locked():
        reg = registry.read()
        listing = backend_obj.snapshot(reg)
        number = slots.resolve(slot, reg)
        found = launch._registered(listing.find(number), number, reg)
        launch._taken(found, number, hold, occupied="live-pane")
        if found.state != ENDED:
            raise Refused("missing", f"slot {number} has no run pane to reuse; `start` "
                                     "places a launch there")
        claim = _claim_locked(reg, number, server_id, label=label, meta=meta, hold=hold,
                              status_trusted=status_trusted)
        registry.write(reg)
    return _place_wezterm(claim, argv=argv, env=env, cwd=cwd, label=label,
                          made_new=False, occupied="live-pane")


def _live_server_id() -> str:
    srv = wezterm.live_server()
    if srv is None or srv.server_id is None:
        raise TryAgain("no slots WezTerm server answers; start `moxi-slots-server`")
    return srv.server_id


def wait_ended(number: int, *, pane_id: str, timeout_s: float) -> Ended:
    """Wait for slot `number`'s run in `pane_id` to end; deciding read is the registry."""
    deadline = time.monotonic() + max(0.0, timeout_s)
    srv = wezterm.live_server()
    if srv is None or srv.server_id is None:
        return Ended(number, pane_id, ended=True, dead_status=None, gone=True)
    server_id = srv.server_id

    reg = registry.read()
    row = reg.rows.get(number)
    if (row is None or row.backend is None or row.backend.server != server_id
            or row.backend.run_pane_id != pane_id or row.last is None
            or row.last.server != server_id or row.last.run is None):
        return Ended(number, pane_id, ended=True, dead_status=None, gone=True)
    token = row.last.run

    while True:
        reg = registry.read()
        row = reg.rows.get(number)
        if (row is None or row.backend is None or row.backend.server != server_id
                or row.last is None or row.last.run != token):
            return Ended(number, pane_id, ended=True, dead_status=None, gone=True)
        if row.last.ended is not None:
            dead_status = row.last.ended.status if row.last.status_trusted else None
            return Ended(number, pane_id, ended=True, dead_status=dead_status)
        if not _proc_alive(row.backend.worker_proc):
            return Ended(number, pane_id, ended=True, dead_status=None, gone=True)
        if row.backend.child_proc is not None and not _proc_alive(row.backend.child_proc):
            return _ended_after_child(number, pane_id, token)

        left = deadline - time.monotonic()
        if left <= 0:
            return Ended(number, pane_id, ended=False)
        slice_s = min(1.0, left)
        ans = _watcher_call("wait_ended", {
            "slot": number, "token": token, "timeout_s": slice_s,
        }, timeout_s=slice_s + 1.0)
        if ans is None:
            if wezterm.live_server(timeout_s=0.5) is None:
                return Ended(number, pane_id, ended=True, dead_status=None, gone=True)
            time.sleep(min(0.2, max(0.0, deadline - time.monotonic())))
        elif ans.get("ended"):
            # The watcher saw the end before the registry holds it: read again shortly.
            time.sleep(min(END_POLL_S, max(0.0, deadline - time.monotonic())))


def _ended_after_child(number: int, pane_id: str, token: str) -> Ended:
    """Slot `number`'s run `token`, whose child is dead: its status from the worker's
    trusted end record, waited for up to `END_RECORD_WAIT_S` while the worker lives and
    the run is still the slot's; None when no trusted end is recorded by then."""
    give_up = time.monotonic() + END_RECORD_WAIT_S
    while True:
        row = registry.read().rows.get(number)
        if row is None or row.last is None or row.last.run != token:
            return Ended(number, pane_id, ended=True, dead_status=None)
        if row.last.ended is not None:
            dead_status = row.last.ended.status if row.last.status_trusted else None
            return Ended(number, pane_id, ended=True, dead_status=dead_status)
        if (row.backend is None or not _proc_alive(row.backend.worker_proc)
                or time.monotonic() >= give_up):
            return Ended(number, pane_id, ended=True, dead_status=None)
        time.sleep(END_POLL_S)


# -- jobs on WezTerm ---------------------------------------------------------------------

def _job_starting(rec: JobRecord, now: float) -> bool:
    """Whether job record `rec` is still being placed: no worker recorded yet, and its tab
    made less than `JOB_STARTING_S` ago."""
    return (rec.worker_proc is None and rec.placed_at is not None
            and abs(now - rec.placed_at) < JOB_STARTING_S)


def _running_job(name: str, rec: JobRecord) -> Job | None:
    """Job `name` as `list_jobs` shows it, while its worker and child both run."""
    if (rec.child_proc is None or not _proc_alive(rec.worker_proc)
            or not _proc_alive(rec.child_proc)):
        return None
    return Job(name, rec.tab_id or "", rec.pane_id or "", running=True,
               pane_pid=rec.child_proc.pid)


def _clean_jobs_locked(reg: registry.Registry, server_id: str) -> tuple[bool, list[Job]]:
    """Drop old-server and held job records from `reg` (removing held tabs on the current
    server) and return `(changed, running_jobs)`. A record still being placed
    (`_job_starting`) is kept."""
    changed = False
    running: list[Job] = []
    live_panes: dict[str, wezterm.WezPane] | None = None
    now = time.time()

    for name in list(reg.jobs):
        rec = reg.jobs[name]
        if rec.server != server_id:
            del reg.jobs[name]
            changed = True
            continue
        if not _proc_alive(rec.worker_proc):
            if _job_starting(rec, now):
                continue
            if rec.pane_id:
                if live_panes is None:
                    try:
                        live_panes = {p.pane_id: p for p in wezterm.parse_panes(
                            wezterm.cli("list", "--format", "json").out)}
                    except (TryAgain, TmuxError):
                        live_panes = {}
                if rec.pane_id in live_panes:
                    wezterm.cli("kill-pane", "--pane-id", rec.pane_id, check=False)
            del reg.jobs[name]
            changed = True
            continue
        job = _running_job(name, rec)
        if job is not None:
            running.append(job)
    return changed, running


def list_jobs() -> list[Job]:
    """Every running WezTerm job in `moxi-jobs`, cleaning up held/stale job records.

    With no slots server answering, which records are stale can't be told, so none is
    removed, and the jobs whose worker and child still run are listed."""
    srv = wezterm.live_server()
    reg = registry.read()
    if not reg.jobs:
        return []
    if srv is None or srv.server_id is None:
        return [job for name, rec in reg.jobs.items()
                if (job := _running_job(name, rec)) is not None]
    with registry.locked():
        reg = registry.read()
        changed, running = _clean_jobs_locked(reg, srv.server_id)
        if changed:
            registry.write(reg)
    return running


def _wait_job_worker_ping(endpoint: str, timeout_s: float) -> dict | None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        pong = _worker_ping(endpoint, timeout_s=0.5)
        if pong is not None and pong.get("ok"):
            return pong
        time.sleep(0.05)
    return None


def _remove_job_tab(pane_id: str, endpoint: str) -> None:
    """Remove a job tab that holds no record. With its pane id unknown, the worker at
    `endpoint` is asked for it once it answers."""
    if not pane_id:
        pong = _wait_job_worker_ping(endpoint, WORKER_READY_S)
        pane_id = str(pong.get("pane_id") or "") if pong is not None else ""
    if pane_id:
        _cli_quiet("kill-pane", "--pane-id", pane_id)


def _settle_unanswered_job(name: str, token: str, tab_id: str, pane_id: str) -> Job:
    """Decide job `name`'s launch whose worker gave no answer.

    Under the module lock the worker either recorded its child (started), or the record is
    removed here, so the worker, which starts a child only while the record holds `token`,
    never starts it, and the tab is removed after (unconfirmed)."""
    try:
        with registry.locked():
            reg = registry.read()
            rec = reg.jobs.get(name)
            if rec is not None and rec.worker_token == token:
                if rec.child_proc is not None:
                    return Job(name, tab_id, pane_id, running=_proc_alive(rec.child_proc),
                               pane_pid=rec.child_proc.pid, exec=STARTED, exec_line="exec",
                               dead_status=None)
                del reg.jobs[name]
                registry.write(reg)
    except TryAgain:
        return Job(name, tab_id, pane_id, running=False, pane_pid=None,
                   exec=UNCONFIRMED, exec_line="unconfirmed", dead_status=None)
    _cli_quiet("kill-pane", "--pane-id", pane_id)
    return Job(name, tab_id, pane_id, running=False, pane_pid=None,
               exec=UNCONFIRMED, exec_line="unconfirmed", dead_status=None)


def run_job(name: str, argv: list[str], *, env: dict[str, str], cwd: str) -> Job:
    """Run detached job `name` in a one-shot job worker tab in `moxi-jobs`. Refuses
    `job-running` while a record of `name` has a live worker or is still being placed."""
    argv = _pane_argv(argv, env, cwd)
    watcher.ensure()
    srv = wezterm.live_server()
    if srv is None or srv.server_id is None:
        raise TryAgain("no slots WezTerm server answers; start `moxi-slots-server`")
    server_id = srv.server_id
    script = _worker_script()
    endpoint = f"job-{secrets.token_hex(8)}"
    token = runs.new_token()
    made_tab = False
    pane_id = ""

    try:
        with registry.locked():
            reg = registry.read()
            changed, running = _clean_jobs_locked(reg, server_id)
            held = reg.jobs.get(name)
            if held is not None:
                if changed:
                    registry.write(reg)
                live = next((j for j in running if j.name == name), None)
                doing = "is running" if live is not None else "is being started"
                raise Refused("job-running", f"job {name} {doing} (pane {held.pane_id}); "
                                             "wait for it to end, or pick another name")
            listed = wezterm.parse_panes(wezterm.cli("list", "--format", "json").out)
            job_pane = next((p for p in listed if p.workspace == wezterm.JOBS_WORKSPACE),
                            None)
            if job_pane is None:
                spawned = wezterm.cli(
                    "spawn", "--new-window", "--workspace", wezterm.JOBS_WORKSPACE, "--",
                    script, "--job", name, "--endpoint", endpoint, "--server", server_id,
                )
            else:
                spawned = wezterm.cli(
                    "spawn", "--pane-id", job_pane.pane_id, "--",
                    script, "--job", name, "--endpoint", endpoint, "--server", server_id,
                )
            made_tab = True
            pane_id = (spawned.out.strip().splitlines()[-1].strip()
                       if spawned.out.strip() else "")
            if not pane_id:
                raise TmuxError(f"wezterm cli spawn gave no pane id for job {name}")
            listed_after = wezterm.parse_panes(wezterm.cli("list", "--format", "json").out)
            created = next((p for p in listed_after if p.pane_id == pane_id), None)
            window_id = created.window_id if created is not None else None
            tab_id = created.tab_id if created is not None else pane_id
            reg.jobs[name] = JobRecord(
                kind="wezterm",
                server=server_id,
                window_id=window_id,
                tab_id=tab_id,
                pane_id=pane_id,
                worker_endpoint=endpoint,
                worker_token=token,
                placed_at=time.time(),
            )
            registry.write(reg)
    except BaseException:
        if made_tab:
            _remove_job_tab(pane_id, endpoint)
        raise

    pong = _wait_job_worker_ping(endpoint, WORKER_READY_S)
    if pong is None:
        wezterm.cli("kill-pane", "--pane-id", pane_id, check=False)
        with registry.locked():
            reg = registry.read()
            if name in reg.jobs and reg.jobs[name].worker_token == token:
                del reg.jobs[name]
                registry.write(reg)
        raise TryAgain(f"job {name}'s worker did not answer within {WORKER_READY_S:g} s")

    worker_ref = ProcRef(int(pong["pid"]), float(pong["started"]))
    with registry.locked():
        reg = registry.read()
        if name in reg.jobs and reg.jobs[name].worker_token == token:
            reg.jobs[name].worker_proc = worker_ref
            registry.write(reg)

    try:
        ans = _worker_call(endpoint, "launch", {
            "job": name,
            "server": server_id,
            "token": token,
            "argv": argv,
            "env": env,
            "cwd": cwd,
        }, timeout_s=LAUNCH_BOUND_S)
    except (ipc.IpcError, OSError, TmuxError):
        settled = _settle_unanswered_job(name, token, tab_id, pane_id)
        if settled.exec == STARTED:
            _cli_quiet("set-tab-title", "--pane-id", pane_id, name)
        return settled

    status = ans.get("status")
    if status == "refused":
        wezterm.cli("kill-pane", "--pane-id", pane_id, check=False)
        raise Refused(str(ans.get("reason") or "batch-argv"),
                      str(ans.get("words") or "launch refused"))
    if status == "started":
        child_ref = ProcRef(int(ans["pid"]), float(ans["started"]))
        with registry.locked():
            reg = registry.read()
            if name in reg.jobs and reg.jobs[name].worker_token == token:
                reg.jobs[name].child_proc = child_ref
                registry.write(reg)
        wezterm.cli("set-tab-title", "--pane-id", pane_id, name, check=False)
        return Job(name, tab_id, pane_id, running=_proc_alive(child_ref),
                   pane_pid=child_ref.pid, exec=STARTED,
                   exec_line=str(ans.get("line") or "exec"), dead_status=None)
    wezterm.cli("kill-pane", "--pane-id", pane_id, check=False)
    return Job(name, tab_id, pane_id, running=False, pane_pid=None, exec=FAILED,
               exec_line=str(ans.get("line") or "failed"), dead_status=None)


# -- screens, answers and client use -----------------------------------------------------

def _run_child_alive(number: int, pane_id: str) -> bool:
    """Whether slot `number`'s recorded run in `pane_id` has a live child process."""
    try:
        reg = registry.read()
    except RegistryError:
        return False
    row = reg.rows.get(number)
    if row is None or row.backend is None or row.backend.run_pane_id != pane_id:
        return False
    if row.last is None or row.last.ended is not None:
        return False
    return _proc_alive(row.backend.worker_proc) and _proc_alive(row.backend.child_proc)


class WezTermPane:
    """A WezTerm run pane implementing `backend.PaneHandle` for `answer.drive`."""

    def __init__(self, number: int, pane_id: str):
        self.number = number
        self.pane_id = pane_id

    def read(self) -> answer.Frame | None:
        try:
            listed = wezterm.parse_panes(wezterm.cli("list", "--format", "json").out)
        except TryAgain:
            return None
        pane = next((p for p in listed if p.pane_id == self.pane_id), None)
        if pane is None:
            return None
        try:
            text_res = wezterm.cli("get-text", "--pane-id", self.pane_id)
        except TryAgain:
            return None
        dead = not _run_child_alive(self.number, self.pane_id)
        # Copy mode and overlays live in the WezTerm GUI client and never block send-text,
        # so `in_mode` is always False for a run pane.
        return answer.Frame(text=text_res.out, width=pane.cols, dead=dead, in_mode=False)

    def send(self, key: str) -> None:
        if key not in answer.KEYS:
            raise ValueError(f"slots sends only {', '.join(answer.KEYS)}, not {key!r}")
        if not _run_child_alive(self.number, self.pane_id):
            return
        wezterm.cli("send-text", "--pane-id", self.pane_id, "--no-paste",
                    stdin_data=KEY_SEQUENCES[key])

    def ended(self, timeout_s: float) -> bool:
        return wait_ended(self.number, pane_id=self.pane_id, timeout_s=timeout_s).ended

    def ansi(self) -> str:
        res = wezterm.cli("get-text", "--pane-id", self.pane_id, "--escapes", check=False)
        return res.out if res.ok else ""

    now = staticmethod(time.monotonic)
    sleep = staticmethod(time.sleep)


def pane_use(number: int, pane_id: str, *, now: float | None = None) -> PaneUse:
    """Client attachment and human activity on slot `number`'s run pane from WezTerm's
    `list-clients` output. Never substitutes output activity for human activity."""
    try:
        listed = wezterm.parse_panes(wezterm.cli("list", "--format", "json").out)
    except TryAgain:
        return PaneUse(number, None)
    pane = next((p for p in listed if p.pane_id == pane_id), None)
    if pane is None:
        return PaneUse(number, None)
    try:
        clients = wezterm.parse_clients(wezterm.cli("list-clients", "--format", "json").out)
    except TryAgain:
        clients = []
    pane_ws = {p.pane_id: p.workspace for p in listed}
    ws = wezterm.workspace_name(number)
    attached = sum(1 for c in clients if wezterm._client_workspace(c, pane_ws) == ws)
    focused_idles = [
        c.idle_s for c in clients
        if c.focused_pane_id == pane_id and c.idle_s is not None
    ]
    now_t = time.time() if now is None else now
    client_activity = (now_t - min(focused_idles)) if focused_idles else None
    return PaneUse(
        slot=number,
        pane_id=pane_id,
        pane_in_mode=False,
        attached=attached,
        client_activity=client_activity,
        pane_activity=None,
    )


__all__ = ["BATCH_ENDINGS", "BATCH_ARGV_SPECIAL", "LAUNCH_BOUND_S", "WORKER_READY_S",
           "KEY_SEQUENCES", "resolve_command", "check_batch_argv", "flush_console_input",
           "RunWorker", "main", "start_run", "respawn_run", "wait_ended", "list_jobs",
           "run_job", "WezTermPane", "pane_use"]
