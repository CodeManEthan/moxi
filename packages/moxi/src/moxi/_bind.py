"""The binder: what ends a Moxi scope when the process that started it (its waiter) ends.

`BIND` is a short standard-library program that `capped_argv` puts between
`systemd-run --scope` and the command, run as `python -I -c BIND STARTED WAITER TICKS UNIT
WHOLE -- ARGV...`:

- `WAITER` and `TICKS` name the waiter by pid and kernel start time (`start_ticks`), or
  are both `-` for a scope with no waiter. With a waiter, the binder opens a pidfd on it
  (`os.pidfd_open`, or the system call where a Python build lacks it) and checks its
  start time; a waiter that is gone, or has another start time, makes the binder exit 3
  without running anything. It then forks twice: the grandchild, the
  guard, stays in the scope in a session of its own, holding no descriptor of the run's,
  so it is no child of the command and a shell's `wait` never waits on it. The binder
  itself goes on to exec the command, so the command keeps the pid the caller saw.
- The guard waits on two pidfds, the waiter's and the command's (where one can't be
  opened, it reads that process's start ticks five times a second instead). When the
  waiter's fires it writes `1` to its own scope's `cgroup.kill`, which ends every process in the
  scope, and exits; where the kernel has no `cgroup.kill` it SIGKILLs the scope's
  processes until none is left. When the command's fires first it exits, and leaves what
  the command left to its starter. A guard that finds itself in a cgroup other than
  `UNIT` (the binder run by hand, outside its scope) ends the command's process group
  instead, and never touches the cgroup it is in.
- `WHOLE` is `1` to have the kernel end the scope's processes together when it kills one
  for memory: the binder, in its scope `UNIT`, writes `1` to the scope's
  `memory.oom.group`, as `OOMPolicy=kill` does where the user manager takes it (253 and
  later). Where the write fails, the binder exits 4 (`NOT_WHOLE`) with the reason on
  stderr, before `STARTED` and without running anything. `-` leaves the file alone, as
  does a binder outside `UNIT`.
- `STARTED` is a descriptor to write one byte to just before the exec, or `-`.

A command that can't be run exits 127 with the reason on stderr.
"""

from __future__ import annotations

BIND = """\
import os, select, signal, sys, time

def ticks(pid):
    try:
        with open(f"/proc/{pid}/stat", "rb") as fh:
            stat = fh.read()
    except OSError:
        return None
    fields = stat[stat.rfind(b")") + 2:].split()
    if len(fields) < 20 or fields[0] in (b"Z", b"X", b"x"):
        return None
    return fields[19].decode()

def pidfd(pid):
    try:
        opener = getattr(os, "pidfd_open", None)
        if opener is not None:
            return opener(pid)
        import ctypes
        libc = ctypes.CDLL(None, use_errno=True)
        fd = libc.syscall(434, ctypes.c_int(pid), ctypes.c_uint(0))
        return fd if fd >= 0 else None
    except (OSError, AttributeError):
        return None

def scope_dir(unit):
    try:
        with open("/proc/self/cgroup") as fh:
            path = [line[3:].strip() for line in fh if line.startswith("0::")][0]
    except (OSError, IndexError):
        return None
    place = "/sys/fs/cgroup" + path
    return place if path and os.path.basename(place) == unit else None

def end(unit, run_pid, run_ticks):
    place = scope_dir(unit)
    if place is not None:
        try:
            with open(os.path.join(place, "cgroup.kill"), "w") as fh:
                fh.write("1")
            return
        except OSError:
            pass
        me, deadline = os.getpid(), time.monotonic() + 5
        while time.monotonic() < deadline:
            try:
                with open(os.path.join(place, "cgroup.procs")) as fh:
                    pids = [int(n) for n in fh.read().split() if int(n) != me]
            except OSError:
                return
            if not pids:
                return
            for pid in pids:
                try:
                    os.kill(pid, signal.SIGKILL)
                except OSError:
                    pass
            time.sleep(0.05)
        return
    if ticks(run_pid) == run_ticks:
        try:
            os.killpg(run_pid, signal.SIGKILL)
        except OSError:
            try:
                os.kill(run_pid, signal.SIGKILL)
            except OSError:
                pass

def guard(waiter, waiter_ticks, run_pid, run_ticks, unit, fds):
    null = os.open(os.devnull, os.O_RDWR)
    for fd in (0, 1, 2):
        os.dup2(null, fd)
    keep = sorted(fd for fd in fds if fd is not None)
    low = 3
    for fd in keep:
        os.closerange(low, fd)
        low = fd + 1
    os.closerange(low, 1 << 20)
    watch, run_fd = fds
    while True:
        ready = select.select(keep, [], [], 0.2 if None in fds else None)[0]
        gone = watch in ready if watch is not None else ticks(waiter) != waiter_ticks
        if gone:
            end(unit, run_pid, run_ticks)
            os._exit(0)
        if run_fd in ready if run_fd is not None else ticks(run_pid) != run_ticks:
            os._exit(0)

started, waiter, start, unit, whole = sys.argv[1:6]
if sys.argv[6:7] != ["--"] or len(sys.argv) < 8:
    print("the binder takes STARTED WAITER TICKS UNIT WHOLE -- ARGV", file=sys.stderr)
    sys.exit(2)
argv = sys.argv[7:]
if whole == "1" and (place := scope_dir(unit)) is not None:
    try:
        with open(os.path.join(place, "memory.oom.group"), "w") as fh:
            fh.write("1")
    except OSError as exc:
        print(f"the run's scope can't be made to end whole past its memory cap: "
              f"its memory.oom.group can't be written ({exc.strerror}), and this user "
              f"manager takes no OOMPolicy=kill", file=sys.stderr)
        sys.exit(4)
if waiter != "-":
    watch = pidfd(int(waiter))
    if ticks(int(waiter)) != start:
        sys.exit(3)
    me = os.getpid()
    my_ticks = ticks(me)
    run_fd = pidfd(me)
    middle = os.fork()
    if middle == 0:
        try:
            os.setsid()
            if os.fork() == 0:
                guard(int(waiter), start, me, my_ticks, unit, (watch, run_fd))
        finally:
            os._exit(0)
    os.waitpid(middle, 0)
    for fd in (watch, run_fd):
        if fd is not None:
            os.close(fd)
if started != "-":
    os.write(int(started), b"x")
    os.close(int(started))
try:
    os.execvp(argv[0], argv)
except OSError as exc:
    print(f"{argv[0]}: {exc.strerror}", file=sys.stderr)
    sys.exit(127)
"""

#: The binder's exit status when its waiter is gone before it starts.
WAITER_GONE = 3

#: The binder's exit status when `WHOLE` is `1` and its scope's `memory.oom.group` can't
#: be written, so the scope could not end whole.
NOT_WHOLE = 4


def start_ticks(pid: int) -> str | None:
    """Process `pid`'s start time in clock ticks since boot, as Linux's `/proc/<pid>/stat`
    gives it (its 22nd field), or None when it is gone, has ended, or can't be read. Two
    processes with one pid never share it, and it never moves with the wall clock."""
    try:
        with open(f"/proc/{pid}/stat", "rb") as fh:
            stat = fh.read()
    except OSError:
        return None
    fields = stat[stat.rfind(b")") + 2:].split()
    if len(fields) < 20 or fields[0] in (b"Z", b"X", b"x"):
        return None
    return fields[19].decode()


__all__ = ["BIND", "NOT_WHOLE", "WAITER_GONE", "start_ticks"]
