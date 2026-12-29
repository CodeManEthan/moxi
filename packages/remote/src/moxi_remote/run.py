"""The near side of `moxi remote run`."""

from __future__ import annotations

import json
import os
import re
import secrets
import signal
import socket
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import BinaryIO

from moxi import config, git
from moxi_machines import api as machines

from . import far, settings

KEEPALIVE = ("ServerAliveInterval=15", "ServerAliveCountMax=4")
#: The seconds one read of git may take. Listing the files of a very large tree can take
#: minutes, so only a git that hangs reaches it.
GIT_TIMEOUT_S = 300.0
PREPARE_SILENCE_S = 120
REMOVE_TIMEOUT_S = 90
HEARTBEAT_S = 10
END_GRACE_S = 60
_EXIT_CODE = re.compile(rb"\s*(-?\d+)\s*")
_LOW_SPACE = re.compile(re.escape(far.LOW_SPACE) + r" free=(\d+) needed=(\d+)")


class RemoteError(Exception):
    """A refusal or failure of remote itself."""

    def __init__(self, reason: str, fix: str | None = None, *, exit_code: int = 125):
        super().__init__(reason)
        self.reason = reason
        self.fix = fix
        self.exit_code = exit_code


@dataclass(frozen=True)
class Request:
    """One parsed remote run request."""

    name: str
    job: str | None
    from_dir: str | None
    no_tree: bool
    env: tuple[tuple[str, str], ...]
    system_temp: bool
    timeout_s: float
    command: tuple[str, ...]
    line: str | None
    cwd: str


@dataclass(frozen=True)
class Tree:
    """The tree shipped to the far side and where its command starts."""

    source_dir: Path | None
    cwd: str
    archive_fh: BinaryIO
    size: int
    names: str = ""


def _archive_fh() -> BinaryIO:
    archive_fh = tempfile.SpooledTemporaryFile(max_size=1, mode="w+b")
    archive_fh.rollover()
    return archive_fh


def _machine(name: str):
    try:
        found = machines.machine(name)
    except config.ConfigError as exc:
        raise RemoteError(f"{exc.file or 'machines config'}: {exc.problem}", exc.fix,
                          exit_code=125) from None
    if found is None:
        raise RemoteError(f"there is no recorded machine {name!r}",
                          f"moxi machines add {name}")
    if not found.by_ssh:
        raise RemoteError(f"machine {found.name} has reach none",
                          f"moxi machines set {found.name} --reach ssh")
    return found


def _git(cwd: Path, *args: str) -> git.Answer:
    """What git answers in `cwd`, or a refusal that says why it gave no such answer. Only a
    folder git finds no repository for is said to be outside a git worktree."""
    answer = git.run(cwd, *args, timeout_s=GIT_TIMEOUT_S, tell_no_repo=True)
    if answer.ok:
        return answer
    if answer.state == git.NO_REPO:
        reason = f"{cwd} is not in a git worktree"
        fix = "give --from DIR in a git worktree, or use --no-tree"
    else:
        # Without git's words, `said` is only how the call ended; they follow in full.
        reason = f"git could not read {cwd}: {replace(answer, err=b'').said}"
        fix = ("install git, or use --no-tree" if answer.state == git.NOT_RUN else
               "correct what git reports, give --from DIR in another git worktree, or use "
               "--no-tree" if answer.answered else "try the run again, or use --no-tree")
    words = answer.err.decode("utf-8", "replace").strip()
    raise RemoteError(reason + (f": {words}" if words else ""), fix, exit_code=125)


def _tree(request: Request, os_name: str) -> Tree:
    if request.no_tree:
        return Tree(None, ".", _archive_fh(), 0)
    start = Path(request.from_dir or request.cwd).expanduser().resolve()
    if not start.is_dir():
        raise RemoteError(f"--from directory does not exist: {start}",
                          "give a directory in a git worktree, or use --no-tree",
                          exit_code=125)
    root = Path(_git(start, "rev-parse", "--show-toplevel").line).resolve()
    source = start if request.from_dir else root
    try:
        prefix = source.relative_to(root)
    except ValueError:
        raise RemoteError(f"{source} is outside its git worktree {root}",
                          "give a directory inside the worktree", exit_code=125) from None
    pathspec = "." if prefix == Path(".") else prefix.as_posix()
    names = _git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard",
                 "--full-name", "--", pathspec).out.split(b"\0")
    shipped: dict[str, Path] = {}
    for raw in names:
        if not raw:
            continue
        rel_root = Path(os.fsdecode(raw))
        try:
            rel_source = rel_root.relative_to(prefix)
        except ValueError:
            continue
        # A tracked file deleted in the working tree is not shipped.
        if os.path.lexists(root / rel_root):
            shipped[rel_source.as_posix()] = rel_root
    sent, renames = far.tree_names(os_name, shipped)
    archive_fh = _archive_fh()
    try:
        with tarfile.TarFile(fileobj=archive_fh, mode="w", dereference=False) as archive:
            for arcname, rel_root in shipped.items():
                archive.add(root / rel_root, arcname=sent[arcname], recursive=False)
    except OSError as exc:
        archive_fh.close()
        raise RemoteError(f"the worktree changed while it was packed ({exc})",
                          "try the run again", exit_code=125) from None
    cwd = Path(request.cwd).resolve()
    try:
        far_cwd = cwd.relative_to(source).as_posix()
    except ValueError:
        far_cwd = "."
    size = archive_fh.tell()
    archive_fh.seek(0)
    return Tree(source, far_cwd or ".", archive_fh, size, renames)


def _job(request: Request, tree: Tree) -> str:
    """The full label, escaped for a single marker line."""
    raw = request.job
    if raw is None:
        raw = tree.source_dir.name if tree.source_dir is not None else "run"
    label = json.dumps(raw or "run", ensure_ascii=False)[1:-1]
    return label.encode("utf-8", errors="backslashreplace").decode("utf-8")


def _argv(machine) -> list[str]:
    return machines.ssh_argv(machine, far.command(machine.os), options=KEEPALIVE)


def _unreached(machine, stderr: bytes, error: OSError | None = None) -> RemoteError:
    found = machines.unreached(machine, stderr=stderr.decode(errors="replace"), error=error)
    return RemoteError(found.reason, found.fix, exit_code=125)


class _Progress:
    """When the prepare session last moved: a chunk sent or a line received."""

    def __init__(self):
        self._lock = threading.Lock()
        self._at = time.monotonic()

    def moved(self) -> None:
        with self._lock:
            self._at = time.monotonic()

    def quiet_s(self) -> float:
        with self._lock:
            return time.monotonic() - self._at


def _collect(stream: BinaryIO, kept: list[bytes], progress: _Progress) -> None:
    try:
        for line in iter(stream.readline, b""):
            kept.append(line)
            progress.moved()
    except (OSError, ValueError):
        pass


def _send(child: subprocess.Popen, head: bytes, archive_fh: BinaryIO,
          progress: _Progress) -> None:
    try:
        child.stdin.write(head)
        child.stdin.flush()
        while chunk := archive_fh.read(64 * 1024):
            child.stdin.write(chunk)
            child.stdin.flush()
            progress.moved()
    except (OSError, ValueError):
        pass
    finally:
        try:
            child.stdin.close()
        except (OSError, ValueError):
            pass


def _prepare(machine, machine_settings: settings.MachineSettings, job: str,
             tree: Tree) -> str:
    """Ship the tree and return the far run directory.

    Both far streams are read while the tree is sent, and the session ends only after
    `PREPARE_SILENCE_S` with no chunk sent and no line received, never at a fixed time.
    """
    names = {"names": tree.names} if tree.names else {}
    run_name = "r" + secrets.token_hex(4)
    payload = far.script(machine.os, "prepare", work_dir=machine_settings.work_dir,
                         job=job, run_name=run_name, from_name=socket.gethostname(),
                         age_hours=machine_settings.age_hours, tar_bytes=tree.size,
                         min_free_bytes=machine_settings.min_free_bytes, **names)
    try:
        child = subprocess.Popen(_argv(machine), stdin=subprocess.PIPE,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 env=dict(os.environ))
    except OSError as exc:
        raise _unreached(machine, b"", exc) from None
    progress = _Progress()
    stdout: list[bytes] = []
    stderr: list[bytes] = []
    threads = [
        threading.Thread(target=_collect, args=(child.stdout, stdout, progress),
                         name="moxi-remote-prepare-out", daemon=True),
        threading.Thread(target=_collect, args=(child.stderr, stderr, progress),
                         name="moxi-remote-prepare-err", daemon=True),
        threading.Thread(target=_send, args=(child, far.packet(payload), tree.archive_fh,
                                             progress),
                         name="moxi-remote-prepare-send", daemon=True),
    ]
    for thread in threads:
        thread.start()
    while child.poll() is None:
        if progress.quiet_s() >= PREPARE_SILENCE_S:
            child.terminate()
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
            for thread in threads:
                thread.join(timeout=5)
            raise RemoteError(f"prepare showed no progress for {PREPARE_SILENCE_S} s",
                              machines.unreached(machine).fix, exit_code=125)
        try:
            child.wait(timeout=min(1.0, PREPARE_SILENCE_S))
        except subprocess.TimeoutExpired:
            pass
    for thread in threads:
        thread.join(timeout=5)
    said_lines = [line for line in stderr if line.strip() != far.PROGRESS_MARK.encode()]
    if child.returncode == 255:
        raise _unreached(machine, b"".join(said_lines))
    if child.returncode:
        said = b"".join(said_lines).decode(errors="replace").strip()
        if low := _LOW_SPACE.search(said):
            raise _low_space(machine, machine_settings, int(low[1]), int(low[2]))
        raise RemoteError(said or f"prepare failed with exit {child.returncode}",
                          "correct the work directory or command", exit_code=125)
    lines = b"".join(stdout).decode("utf-8", errors="replace").splitlines()
    if not lines or not lines[-1].strip():
        raise RemoteError("prepare returned no work directory", machines.unreached(machine).fix,
                          exit_code=125)
    run_dir = lines[-1].strip()
    if re.split(r"[\\/]", run_dir)[-1] != run_name:
        raise RemoteError(f"prepare returned a folder named for another run: {run_dir}",
                          f"run it again; the sweep removes that folder after "
                          f"{machine_settings.age_hours} h", exit_code=125)
    return run_dir


def _gib(count: int) -> str:
    return f"{count / settings.GIB:.2f} GiB"


def _low_space(machine, machine_settings: settings.MachineSettings, free: int,
               needed: int) -> RemoteError:
    floor = machine_settings.min_free_bytes
    return RemoteError(
        f"{machine.name} has {_gib(free)} free on the disk of {machine_settings.work_dir}, "
        f"and this run needs {_gib(needed)}: {_gib(needed - floor)} for its shipped tree "
        f"and the floor {settings.MIN_FREE_GIB}, {_gib(floor)}",
        f"free room there: moxi remote sweep {machine.name} removes stale work; or lower "
        f"{settings.MIN_FREE_GIB} in the file moxi config remote path prints (0 turns the "
        "look off)", exit_code=125)


def _run_payload(machine, machine_settings, request: Request, tree: Tree,
                 run_dir: str, nonce: str) -> bytes:
    def replace(value: str) -> str:
        return value.replace("{work}", run_dir)

    values: dict[str, object] = {
        "nonce": nonce,
        "work_dir": machine_settings.work_dir,
        "run_dir": run_dir,
        "cwd": tree.cwd,
        "timeout_s": request.timeout_s,
        "system_temp": request.system_temp,
        "mode": "line" if request.line is not None else "words",
        "line": replace(request.line or ""),
        "env_count": len(request.env),
        "arg_count": len(request.command),
    }
    for index, (key, value) in enumerate(request.env):
        values[f"env_{index}"] = f"{key}={replace(value)}"
    for index, value in enumerate(request.command):
        values[f"arg_{index}"] = replace(value)
    return far.script(machine.os, "run", **values)


class _ExitFilter:
    """Pass the far stderr through, taking out the run's exit line."""

    def __init__(self, nonce: str, out: BinaryIO):
        self._token = f"{far.EXIT_MARK} {nonce} ".encode("ascii")
        self._out = out
        self._held = b""
        self.code: int | None = None

    def _write(self, data: bytes) -> None:
        if data:
            self._out.write(data)
            self._out.flush()

    def feed(self, data: bytes) -> None:
        held = self._held + data
        while (at := held.find(self._token)) >= 0:
            end = held.find(b"\n", at)
            if end < 0:
                break
            self._write(held[:at])
            found = _EXIT_CODE.fullmatch(held[at + len(self._token):end])
            if found:
                self.code = int(found.group(1))
            held = held[end + 1:]
        else:
            keep = next((size for size in range(min(len(held), len(self._token) - 1), 0, -1)
                         if self._token.startswith(held[-size:])), 0)
            self._write(held[:len(held) - keep])
            self._held = held[len(held) - keep:]
            return
        self._write(held[:at])
        self._held = held[at:]

    def close(self) -> None:
        self._write(self._held)
        self._held = b""


def _stderr_out() -> BinaryIO:
    return getattr(sys.stderr, "buffer", None) or _TextOut(sys.stderr)


class _TextOut:
    def __init__(self, stream):
        self._stream = stream

    def write(self, data: bytes) -> None:
        self._stream.write(data.decode("utf-8", errors="replace"))

    def flush(self) -> None:
        self._stream.flush()


def _pump(stream: BinaryIO, exit_filter: _ExitFilter) -> None:
    try:
        while chunk := os.read(stream.fileno(), 64 * 1024):
            exit_filter.feed(chunk)
    except (OSError, ValueError):
        pass
    exit_filter.close()


def _heartbeat(child: subprocess.Popen, condition: threading.Condition) -> None:
    while True:
        with condition:
            condition.wait(HEARTBEAT_S)
        if child.poll() is not None:
            return
        try:
            child.stdin.write(b"\n")
            child.stdin.flush()
        except (BrokenPipeError, OSError, ValueError):
            return


def _session(machine, payload: bytes, timeout_s: float, nonce: str) -> int:
    """Run the far session; its code is the far exit line's, or 255 without one."""
    try:
        child = subprocess.Popen(_argv(machine), stdin=subprocess.PIPE,
                                 stderr=subprocess.PIPE, env=dict(os.environ))
    except OSError as exc:
        raise _unreached(machine, b"", exc) from None
    exit_filter = _ExitFilter(nonce, _stderr_out())
    pump = threading.Thread(target=_pump, args=(child.stderr, exit_filter),
                            name="moxi-remote-stderr", daemon=True)
    pump.start()
    condition = threading.Condition()
    thread = threading.Thread(target=_heartbeat, args=(child, condition),
                              name="moxi-remote-heartbeat", daemon=True)
    try:
        try:
            child.stdin.write(far.packet(payload, b"\n"))
            child.stdin.flush()
        except OSError:
            pass
        thread.start()
        try:
            child.wait(timeout=timeout_s + END_GRACE_S)
        except subprocess.TimeoutExpired:
            child.terminate()
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
            return 255
        # A far process the run could not end may still hold the stream open.
        pump.join(timeout=5)
        return 255 if exit_filter.code is None else exit_filter.code
    except KeyboardInterrupt:
        if child.stdin:
            try:
                child.stdin.close()
            except OSError:
                pass
        try:
            child.wait(timeout=END_GRACE_S)
        except subprocess.TimeoutExpired:
            child.terminate()
        return 130
    finally:
        with condition:
            condition.notify_all()
        if child.stdin:
            try:
                child.stdin.close()
            except OSError:
                pass
        if thread.is_alive():
            thread.join(timeout=1)
        pump.join(timeout=1)


def _remove(machine, work_dir: str, run_dir: str) -> tuple[bool, str]:
    payload = far.script(machine.os, "remove", work_dir=work_dir, run_dir=run_dir)
    try:
        done = subprocess.run(_argv(machine), input=far.packet(payload),
                              capture_output=True, timeout=REMOVE_TIMEOUT_S, check=False,
                              env=dict(os.environ))
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, str(exc)
    if done.returncode == 0:
        return True, ""
    said = done.stderr.decode(errors="replace").strip()
    return False, said or f"remove exited {done.returncode}"


def _interrupt(signum, frame) -> None:
    raise KeyboardInterrupt


def run(request: Request) -> int:
    """Run one request and return its public exit code.

    SIGTERM is taken as Ctrl-C while it runs, so the remove session and the last line
    still follow.
    """
    previous = None
    if threading.current_thread() is threading.main_thread():
        previous = signal.signal(signal.SIGTERM, _interrupt)
    try:
        return _run(request)
    finally:
        if previous is not None:
            signal.signal(signal.SIGTERM, previous)


def _run(request: Request) -> int:
    machine = _machine(request.name)
    try:
        machine_settings = settings.read(machine)
    except config.ConfigError as exc:
        raise RemoteError(f"{exc.file or 'remote config'}: {exc.problem}", exc.fix,
                          exit_code=125) from None
    tree = _tree(request, machine.os)
    try:
        job = _job(request, tree)
        run_dir = _prepare(machine, machine_settings, job, tree)
    finally:
        tree.archive_fh.close()
    print(f"moxi remote run: {run_dir} (job={job})", file=sys.stderr)
    code = 255
    removed = False
    why = "the run session ended without a result"
    try:
        nonce = secrets.token_hex(8)
        payload = _run_payload(machine, machine_settings, request, tree, run_dir, nonce)
        code = _session(machine, payload, request.timeout_s, nonce)
    finally:
        removed, why = _remove(machine, machine_settings.work_dir, run_dir)
    if removed:
        print(f"moxi remote run: exit {code}, folder removed", file=sys.stderr)
    else:
        print(f"moxi remote run: exit {code}, folder left: {why}; the sweep removes it "
              f"after {machine_settings.age_hours} h", file=sys.stderr)
    return code


__all__ = ["END_GRACE_S", "HEARTBEAT_S", "KEEPALIVE", "RemoteError", "Request", "Tree",
           "run"]
