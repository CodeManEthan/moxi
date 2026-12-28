"""Read machine memory and account for what holds it, without keeping command lines."""

from __future__ import annotations

import ctypes
import os
import re
import sqlite3
import subprocess
import sys
from collections import defaultdict
from collections.abc import Callable, Mapping
from contextlib import closing, suppress
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import psutil
from moxi import store as core_store

from . import agent_names, catalog, store, wake

MIB = 1 << 20
MEMINFO = Path("/proc/meminfo")
MOUNTINFO = Path("/proc/self/mountinfo")
PRESSURE = Path("/proc/pressure/memory")
HARNESS_NAMES = frozenset(catalog.HARNESSES)
_RUN_UNIT = re.compile(r"moxi-(?:check|dev(?:-[a-z-]+)?|run|static|test)-[a-f0-9]+\.scope")
_SCOPE = re.compile(r"moxi-[a-z-]+-[a-f0-9]+\.scope")
_SESSION_UNIT = re.compile(r"moxi-(?:job|pane|session)-[a-f0-9]+\.scope")


@dataclass(frozen=True, kw_only=True)
class MachineMemory:
    total_mib: int
    available_mib: int
    swap_used_mib: int = 0
    swap_free_mib: int = 0
    pressure: str = ""
    critical: bool = False


@dataclass(frozen=True)
class SessionRoot:
    pid: int
    started: float
    name: str
    to: str = ""


@dataclass(frozen=True)
class ProcessMemory:
    pid: int
    parent_pid: int
    started: float
    name: str
    held_mib: float | None
    scope: str = ""
    launch_word: str = ""
    watch: tuple[int, float, int, float] | None = None


@dataclass(frozen=True, kw_only=True)
class Holder:
    key: str
    name: str
    held_mib: float
    processes: tuple[ProcessMemory, ...] = ()
    session: bool = False
    to: str = ""
    launch_word: str = ""
    earliest: float = 0


@dataclass(frozen=True)
class Holders:
    groups: tuple[Holder, ...]
    unnamed_mib: float
    unreadable: int

    def sessions(self) -> dict[str, float]:
        return {group.key: group.held_mib for group in self.groups if group.session}


def _windows_commit() -> tuple[int, int]:
    """Pages committed and the system's commit limit, in the same units."""
    from ctypes import wintypes

    class PerformanceInformation(ctypes.Structure):
        _fields_ = [
            ("size", wintypes.DWORD),
            ("commit_total", ctypes.c_size_t),
            ("commit_limit", ctypes.c_size_t),
            ("commit_peak", ctypes.c_size_t),
            ("physical_total", ctypes.c_size_t),
            ("physical_available", ctypes.c_size_t),
            ("system_cache", ctypes.c_size_t),
            ("kernel_total", ctypes.c_size_t),
            ("kernel_paged", ctypes.c_size_t),
            ("kernel_nonpaged", ctypes.c_size_t),
            ("page_size", ctypes.c_size_t),
            ("handles", wintypes.DWORD),
            ("processes", wintypes.DWORD),
            ("threads", wintypes.DWORD),
        ]

    info = PerformanceInformation()
    info.size = ctypes.sizeof(info)
    call = ctypes.WinDLL("psapi", use_last_error=True).GetPerformanceInfo
    call.argtypes = (ctypes.POINTER(PerformanceInformation), wintypes.DWORD)
    call.restype = wintypes.BOOL
    if not call(ctypes.byref(info), info.size):
        raise ctypes.WinError(ctypes.get_last_error())
    return info.commit_total, info.commit_limit


def _mac_pressure() -> int:
    result = subprocess.run(
        ["/usr/sbin/sysctl", "-n", "kern.memorystatus_vm_pressure_level"],
        check=True, capture_output=True, timeout=1, text=True,
    )
    return int(result.stdout)


def _linux_pressure() -> float:
    for line in PRESSURE.read_text().splitlines():
        words = line.split()
        if words[:1] == ["some"]:
            return float(next(word[6:] for word in words if word.startswith("avg60=")))
    raise ValueError("no memory stall reading")


def read_pressure(platform: str) -> tuple[str, bool]:
    """The system's pressure display and whether it calls memory critical."""
    try:
        if platform == "darwin":
            words = {1: "normal", 2: "warning", 4: "critical"}
            level = _mac_pressure()
            return words.get(level, f"memory pressure level {level}"), level == 4
        if platform == "win32":
            used, limit = _windows_commit()
            if limit > 0:
                remaining = max(0, limit - used)
                return f"{100 * remaining / limit:.1f}% of commit limit free", remaining * 10 < limit
        if platform.startswith("linux"):
            return f"Linux memory stalls {_linux_pressure():.2f}% over 60 seconds", False
    except (OSError, StopIteration, ValueError, subprocess.SubprocessError):
        pass
    return "", False


def read_memory() -> MachineMemory:
    """Read physical memory, swap and the system's own pressure indicator."""
    memory = psutil.virtual_memory()
    available_mib = memory.available // MIB
    if sys.platform.startswith("linux"):
        with suppress(OSError, StopIteration, ValueError):
            available_mib = next(int(line.split()[1]) // 1024
                                 for line in MEMINFO.read_text().splitlines()
                                 if line.startswith("MemAvailable:"))
    swap_used_mib = swap_free_mib = 0
    # Windows can report commit while its optional page-file counter is disabled.
    with suppress(OSError, RuntimeError):
        swap = psutil.swap_memory()
        swap_used_mib, swap_free_mib = swap.used // MIB, swap.free // MIB
    pressure, critical = read_pressure(sys.platform)
    return MachineMemory(total_mib=memory.total // MIB,
                         available_mib=available_mib,
                         swap_used_mib=swap_used_mib, swap_free_mib=swap_free_mib,
                         pressure=pressure, critical=critical)


def _clean_name(name: str) -> str:
    return "".join(char for char in re.split(r"[/\\]", name)[-1]
                   if char.isprintable()).strip()[:80]


def _program(name: str) -> str:
    return name.casefold().removesuffix(".exe")


def _scope(pid: int) -> str:
    if not sys.platform.startswith("linux"):
        return ""
    with suppress(OSError):
        for part in reversed(Path(f"/proc/{pid}/cgroup").read_text().strip().split("/")):
            if _SCOPE.fullmatch(part):
                return part
    return ""


def _capped_run(scope: str) -> bool:
    return bool(_RUN_UNIT.fullmatch(scope))


def _watch_marker(process: psutil.Process) -> tuple[int, float, int, float] | None:
    with suppress(psutil.Error, OSError, ValueError):
        fields = process.environ().get("MOXI_CAP_WATCH", "").split(":")  # noqa: MX2 -- process marker has no public reader in the core
        if len(fields) == 5:
            return int(fields[0]), float(fields[1]), int(fields[2]), float(fields[3])
    return None


@cache
def _windows_jobs():
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenJobObjectW.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR)
    kernel.OpenJobObjectW.restype = wintypes.HANDLE
    kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.IsProcessInJob.argtypes = (wintypes.HANDLE, wintypes.HANDLE,
                                     ctypes.POINTER(wintypes.BOOL))
    kernel.IsProcessInJob.restype = wintypes.BOOL
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel.CloseHandle.restype = wintypes.BOOL
    return kernel


def _windows_run_root(pid: int) -> bool:
    api = _windows_jobs()
    job = api.OpenJobObjectW(0x0004, 0, f"Local\\moxi-cap-run-{pid}")
    if not job:
        return False
    try:
        process = api.OpenProcess(0x1000, 0, pid)
        if not process:
            return False
        try:
            from ctypes import wintypes

            inside = wintypes.BOOL()
            return bool(api.IsProcessInJob(process, job, ctypes.byref(inside)) and inside.value)
        finally:
            api.CloseHandle(process)
    finally:
        api.CloseHandle(job)


@cache
def _mac_rusage():
    call = ctypes.CDLL("/usr/lib/libSystem.B.dylib", use_errno=True).proc_pid_rusage
    call.argtypes = (ctypes.c_int, ctypes.c_int, ctypes.c_void_p)
    call.restype = ctypes.c_int
    return call


def _process_mib(process: psutil.Process) -> float | None:
    if sys.platform == "win32":
        return process.memory_info().private / MIB
    if sys.platform == "darwin":
        # RUSAGE_INFO_V0 places the footprint after the UUID and seven uint64 fields.
        info = ctypes.create_string_buffer(16 + 10 * 8)
        if _mac_rusage()(process.pid, 0, info) != 0:
            return None
        offset = 16 + 7 * 8
        return int.from_bytes(info.raw[offset:offset + 8], sys.byteorder) / MIB
    with suppress(OSError, ValueError):
        lines = Path(f"/proc/{process.pid}/status").read_text(errors="replace").splitlines()
        return sum(int(line.split()[1]) for line in lines
                   if line.startswith(("RssAnon:", "RssShmem:", "VmSwap:"))) / 1024
    return None


def _launch_word(process: psutil.Process, name: str) -> str:
    if _program(name) == "codex":
        with suppress(psutil.Error):
            if process.cmdline()[1:2] == ["exec"]:
                return "codex exec"
    return ""


def read_process(pid: int) -> ProcessMemory | None:
    """One process's available figures, with a missing size kept distinct from zero."""
    try:
        process = psutil.Process(pid)
        with process.oneshot():
            name = _clean_name(process.name())
            parent_pid, started = process.ppid(), process.create_time()
            try:
                held_mib = _process_mib(process)
            except (OSError, psutil.AccessDenied):
                held_mib = None
            scope = _scope(pid)
            if sys.platform == "win32" and _windows_run_root(pid):
                scope = f"moxi-run-{pid:x}.scope"
            watch = (_watch_marker(process) if sys.platform != "win32"
                     and held_mib and not _capped_run(scope) else None)
            return ProcessMemory(pid, parent_pid, started, name, held_mib, scope,
                                 _launch_word(process, name), watch)
    except (psutil.Error, OSError):
        return None


def read_roots() -> tuple[SessionRoot, ...]:
    """Known launcher sessions. A missing or busy launch log still permits process reads."""
    try:
        with closing(store.connect(read_only=True, timeout=0.1)) as conn:
            candidates = store.candidates(conn, include_child=False)
    except (OSError, sqlite3.Error, core_store.StoreError):
        return ()
    roots = []
    for candidate in candidates:
        if candidate.pid is None or candidate.pid_started is None:
            continue
        name = candidate.identity or ""
        to = agent_names._qualified(name, candidate.scope) if name else ""
        roots.append(SessionRoot(candidate.pid, candidate.pid_started, name, to))
    return tuple(roots)


def _attributed_run(process: ProcessMemory, table: Mapping[int, ProcessMemory]) -> str:
    for _ in range(64):
        if _capped_run(process.scope):
            return process.scope
        if process.watch is not None:
            watcher_pid, watcher_started, root_pid, root_started = process.watch
            watcher, root = table.get(watcher_pid), table.get(root_pid)
            if (watcher is not None and root is not None
                    and abs(watcher.started - watcher_started) < 1
                    and abs(root.started - root_started) < 1):
                return f"watch:{root_pid}:{root.started}"  # noqa: MX7 -- process identity key
        parent = table.get(process.parent_pid)
        if parent is None or parent.started > process.started or parent.pid == process.pid:
            break
        process = parent
    return ""


def _session_roots(table: Mapping[int, ProcessMemory],
                   known: tuple[SessionRoot, ...]) -> dict[int, SessionRoot]:
    roots = {}
    for root in known:
        found = table.get(root.pid)
        if found is not None and abs(root.started - found.started) < 1:
            roots.setdefault(root.pid, root)
    for process in table.values():
        if process.pid not in roots and _program(process.name) in HARNESS_NAMES:
            parent = table.get(process.parent_pid)
            if parent is not None and _program(parent.name) == _program(process.name):
                continue
            roots[process.pid] = SessionRoot(process.pid, process.started, "")
    return roots


def _owner(process: ProcessMemory, table: Mapping[int, ProcessMemory],
           roots: Mapping[int, SessionRoot]) -> SessionRoot | None:
    for _ in range(64):
        if process.pid in roots:
            return roots[process.pid]
        parent = table.get(process.parent_pid)
        if parent is None or parent.started > process.started or parent.pid == process.pid:
            break
        process = parent
    return None


def _shared_files() -> dict[str, float]:
    """Split Linux Shmem among visible tmpfs mounts, counting each device once."""
    if not sys.platform.startswith("linux"):
        return {}
    try:
        shmem_mib = next(int(line.split()[1]) / 1024 for line in MEMINFO.read_text().splitlines()
                         if line.startswith("Shmem:"))
        mounts = MOUNTINFO.read_text().splitlines()
    except (OSError, StopIteration, ValueError):
        return {}
    files = {}
    devices = set()
    for mount in mounts:
        before, _, after = mount.partition(" - ")
        fields = before.split()
        if not after.startswith("tmpfs ") or len(fields) < 5 or shmem_mib <= 0:
            continue
        device, place = fields[2], fields[4]
        if device in devices:
            continue
        with suppress(OSError):
            stats = os.statvfs(re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), place))
            held_mib = min(shmem_mib, (stats.f_blocks - stats.f_bfree) * stats.f_frsize / MIB)
            name = f"files kept in memory under {place}" if place in {"/tmp", "/dev/shm", "/run"} \
                else "other files kept in memory"
            devices.add(device)
            files[name] = files.get(name, 0) + held_mib
            shmem_mib -= held_mib
    return {name: size for name, size in files.items() if size > 0}


def account(processes: tuple[ProcessMemory, ...], roots: tuple[SessionRoot, ...],
            files: Mapping[str, float], memory: MachineMemory) -> Holders:
    """Put each process into one session, capped run or program group."""
    table = {p.pid: p for p in processes}
    root_by_pid = _session_roots(table, roots)
    root_by_scope = {table[pid].scope: root for pid, root in root_by_pid.items()
                     if _SESSION_UNIT.fullmatch(table[pid].scope)}
    groups: dict[str, list[ProcessMemory]] = defaultdict(list)
    owners: dict[str, SessionRoot] = {}
    for process in processes:
        run = _attributed_run(process, table)
        if run:
            key = f"test:{run}"
        else:
            root = _owner(process, table, root_by_pid) or root_by_scope.get(process.scope)
            if root is not None:
                key = f"session:{root.pid}:{table[root.pid].started}"  # noqa: MX7 -- process identity key
                owners[key] = root
            else:
                key = f"program:{process.name}"
        groups[key].append(process)
    found = []
    for key, members in groups.items():
        size_mib = sum(member.held_mib or 0 for member in members)
        root = owners.get(key)
        if root is not None:
            origin = table[root.pid]
            name = root.name or f"{origin.name} (PID {origin.pid})"
            found.append(Holder(key=key, name=name, held_mib=size_mib, processes=tuple(members),
                                session=True, to=root.to, launch_word=origin.launch_word,
                                earliest=origin.started))
        elif size_mib > 0:
            name = "capped test or check" if key.startswith("test:") else members[0].name
            found.append(Holder(key=key, name=name, held_mib=size_mib, processes=tuple(members),
                                earliest=min(member.started for member in members)))
    found.extend(Holder(key=f"files:{name}", name=name, held_mib=size)
                 for name, size in files.items())
    unreadable = sum(p.held_mib is None for p in processes)
    held_mib = sum(group.held_mib for group in found)
    unnamed_mib = max(0, memory.total_mib - memory.available_mib
                      + memory.swap_used_mib - held_mib)
    return Holders(tuple(found), unnamed_mib, unreadable)


def read_holders(memory: MachineMemory, *, before: Callable[[], bool]) -> Holders | None:
    """Read the process list once. A snapshot cut short by the deadline is discarded."""
    roots = read_roots()
    processes = []
    for pid in psutil.pids():
        if not before():
            return None
        found = read_process(pid)
        if found is not None:
            processes.append(found)
    if before():
        with suppress(OSError, RuntimeError):
            started = {process.pid: process.started for process in processes}
            roots += tuple(SessionRoot(session.pid, started[session.pid], "")
                           for session in wake.live_sessions() if session.pid in started)
    return account(tuple(processes), roots, _shared_files(), memory) if before() else None
