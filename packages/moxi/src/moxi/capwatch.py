"""The watch: a run's memory cap where no scope or job can be made (macOS, Linux with no
user manager or no memory controller, a sandbox that can't reach the manager).

    python -P -m moxi.capwatch STARTED WAITER MAX_MIB -- ARGV...

The process this starts is the run's root. It forks the watcher, which leaves in a
session of its own, then puts `MOXI_CAP_WATCH` in its environment
(`<watcher pid>:<watcher start>:<root pid>:<root start>:<max_mib>`, which
`moxi.proc.capped_here` reads), writes one byte to the descriptor `STARTED` names (or
nothing, for `-`), and execs ARGV, keeping its pid. `WAITER` is the process that started
the run, `<pid>:<start>`, or `-` for none.

The watcher follows the root by pid and start time, and the waiter the same way. Once a
second it reads the use of the root and every descendant (`use_mib`): on Linux each
process's `RssAnon + RssShmem + VmSwap`, on macOS its physical footprint, elsewhere its
resident size. Page cache is never counted, and a page two processes share counts once
for each, so the watch reads high and ends a run early, never late. Past MAX_MIB in two
samples in a row it prints why on the run's stderr and ends the whole tree
(`moxi.proc.end_tree`, no grace). When the waiter is gone it ends the tree too. It ends
when the root has ended. A process that left the tree is not followed. POSIX only:
Windows caps a run with a job.
"""

from __future__ import annotations

import os
import sys
import time

#: How often the watcher reads the tree's use, in seconds.
SAMPLE_S = 1.0
#: How many samples in a row past the figure end the run.
SAMPLES_PAST = 2
#: How often the watcher looks whether the root or the waiter has ended, in seconds.
LOOK_S = 0.1


def use_mib(pids, platform: str = sys.platform) -> int:
    """The memory `pids` hold that page cache can't give back, in MiB, summed over
    them; a process that is gone counts nothing."""
    total = 0
    for pid in pids:
        total += _held(pid, platform)
    return total >> 20


def _held(pid: int, platform: str) -> int:
    if platform.startswith("linux"):
        return _linux_held(pid)
    if platform == "darwin":
        return _mac_footprint(pid)
    import psutil

    try:
        return psutil.Process(pid).memory_info().rss
    except psutil.Error:
        return 0


def _linux_held(pid: int, root: str = "/proc") -> int:
    """`RssAnon + RssShmem + VmSwap` of `/proc/<pid>/status`, in bytes."""
    try:
        with open(os.path.join(root, str(pid), "status"), "rb") as fh:
            text = fh.read().decode("ascii", "replace")
    except OSError:
        return 0
    total = 0
    for line in text.splitlines():
        name, _, value = line.partition(":")
        if name in ("RssAnon", "RssShmem", "VmSwap"):
            parts = value.split()
            if parts and parts[0].isdigit():
                total += int(parts[0]) * 1024
    return total


# `struct rusage_info_v0` from <sys/resource.h>: a 16-byte uuid, then 64-bit fields of
# which the eighth is ri_phys_footprint.
_RUSAGE_INFO_V0 = 0
_RUSAGE_SIZE = 16 + 10 * 8
_FOOTPRINT_AT = 16 + 7 * 8


def _mac_footprint(pid: int) -> int:
    """macOS's physical footprint of `pid` (`proc_pid_rusage`), in bytes: its dirty
    anonymous memory, compressed and swapped pages included."""
    import ctypes
    import ctypes.util

    try:
        libc = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)
        call = libc.proc_pid_rusage
    except (OSError, AttributeError):
        return 0
    call.argtypes = (ctypes.c_int, ctypes.c_int, ctypes.c_void_p)
    call.restype = ctypes.c_int
    buffer = ctypes.create_string_buffer(_RUSAGE_SIZE)
    if call(pid, _RUSAGE_INFO_V0, buffer) != 0:
        return 0
    return int.from_bytes(buffer.raw[_FOOTPRINT_AT:_FOOTPRINT_AT + 8], sys.byteorder)


def tree(root: int) -> list[int]:
    """`root` and every descendant it has now, by pid."""
    import psutil

    try:
        top = psutil.Process(root)
        return [root] + [child.pid for child in top.children(recursive=True)]
    except psutil.Error:
        return []


def watch(root, waiter, max_mib: int, *, say=None, clock=time.monotonic,
          pause=time.sleep, measure=None) -> str:
    """Follow the run `root` (a `ProcId`) until it ends, ending it past `max_mib` or when
    `waiter` (a `ProcId`, or None) is gone. Returns why it stopped: `ended`, `memory` or
    `waiter`."""
    from .proc import alive, end_tree

    say = say or (lambda text: print(text, file=sys.stderr, flush=True))
    measure = measure or (lambda: use_mib(tree(root.pid)))
    past = 0
    next_sample = clock()
    while True:
        if not alive(root):
            return "ended"
        if waiter is not None and not alive(waiter):
            end_tree(root, grace_s=0)
            return "waiter"
        if clock() >= next_sample:
            next_sample += SAMPLE_S
            used = measure()
            past = past + 1 if used > max_mib else 0
            if past >= SAMPLES_PAST:
                say(f"moxi capwatch: ended the run (pid {root.pid}) for memory: it and "
                    f"its descendants held {used} MiB, past its {max_mib} MiB cap, in "
                    f"{SAMPLES_PAST} samples a second apart")
                end_tree(root, grace_s=0)
                return "memory"
        pause(LOOK_S)


def _watcher(root, waiter, max_mib: int) -> None:
    """The forked watcher's life: stdin and stdout let go, stderr kept for the reason."""
    null = os.open(os.devnull, os.O_RDWR)
    os.dup2(null, 0)
    os.dup2(null, 1)
    os.closerange(3, 1 << 20)
    os.chdir("/")
    try:
        watch(root, waiter, max_mib)
    finally:
        os._exit(0)


def _parse_id(text: str):
    from .proc import ProcId

    if text == "-":
        return None
    pid, _, started = text.partition(":")
    return ProcId(int(pid), float(started))


def main(argv: list[str]) -> int:
    from . import _cap
    from .proc import identity

    if len(argv) < 5 or argv[3] != "--":
        print("usage: python -P -m moxi.capwatch STARTED WAITER MAX_MIB -- ARGV...",
              file=sys.stderr)
        return 2
    started, waiter_text, max_text, command = argv[0], argv[1], argv[2], argv[4:]
    waiter = _parse_id(waiter_text)
    max_mib = int(max_text)
    me = identity(os.getpid())
    if me is None:
        print("moxi capwatch: this process's start time can't be read", file=sys.stderr)
        return 2
    read_end, write_end = os.pipe()
    middle = os.fork()
    if middle == 0:
        try:
            os.close(read_end)
            os.setsid()
            child = os.fork()
            if child == 0:
                os.close(write_end)
                _watcher(me, waiter, max_mib)
            os.write(write_end, str(child).encode())
        finally:
            os._exit(0)
    os.close(write_end)
    said = b""
    while True:
        part = os.read(read_end, 64)
        if not part:
            break
        said += part
    os.close(read_end)
    os.waitpid(middle, 0)
    watcher = identity(int(said)) if said.isdigit() else None
    if watcher is None:
        print("moxi capwatch: the watcher did not start", file=sys.stderr)
        return 2
    env = dict(os.environ)
    env[_cap.CAP_WATCH_ENV] = (f"{watcher.pid}:{watcher.started!r}:{me.pid}:"
                               f"{me.started!r}:{max_mib}")
    if started != "-":
        os.write(int(started), b"x")
        os.close(int(started))
    try:
        os.execvpe(command[0], command, env)
    except OSError as exc:
        print(f"{command[0]}: {exc.strerror}", file=sys.stderr)
        return 127


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
