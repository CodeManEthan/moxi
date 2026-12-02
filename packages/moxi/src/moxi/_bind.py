"""The binder: what ends a Moxi scope when the process that started it (its waiter) ends.

`BIND` is a short standard-library program that `capped_argv` puts between
`systemd-run --scope` and the command, run as `python -I -c BIND STARTED WAITER TICKS UNIT
-- ARGV...`:

- `WAITER` and `TICKS` name the waiter by pid and kernel start time (`start_ticks`), or
  are both `-` for a scope with no waiter. With a waiter, the binder opens a pidfd on it
  and checks its start time; a waiter that is gone, or has another start time, makes the
  binder exit 3 without running anything. It then forks twice: the grandchild, the
  guard, stays in the scope in a session of its own, holding no descriptor of the run's,
  so it is no child of the command and a shell's `wait` never waits on it. The binder
  itself goes on to exec the command, so the command keeps the pid the caller saw.
- The guard waits on two pidfds, the waiter's and the command's. When the waiter's
  fires it writes `1` to its own scope's `cgroup.kill`, which ends every process in the
  scope, and exits; where the kernel has no `cgroup.kill` it SIGKILLs the scope's
  processes until none is left. When the command's fires first it exits, and leaves what
  the command left to its starter. A guard that finds itself in a cgroup other than
  `UNIT` (the binder run by hand, outside its scope) ends the command's process group
  instead, and never touches the cgroup it is in.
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

def end(unit, run_fd, run_pid):
    try:
        with open("/proc/self/cgroup") as fh:
            path = [line[3:].strip() for line in fh if line.startswith("0::")][0]
    except (OSError, IndexError):
        path = ""
    place = "/sys/fs/cgroup" + path
    if path and os.path.basename(place) == unit:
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
    if not select.select([run_fd], [], [], 0)[0]:
        try:
            os.killpg(run_pid, signal.SIGKILL)
        except OSError:
            signal.pidfd_send_signal(run_fd, signal.SIGKILL)

def guard(watch, run_fd, run_pid, unit):
    null = os.open(os.devnull, os.O_RDWR)
    for fd in (0, 1, 2):
        os.dup2(null, fd)
    low, high = sorted((watch, run_fd))
    os.closerange(3, low)
    os.closerange(low + 1, high)
    os.closerange(high + 1, 1 << 20)
    while True:
        ready = select.select([watch, run_fd], [], [])[0]
        if watch in ready:
            end(unit, run_fd, run_pid)
            os._exit(0)
        if run_fd in ready:
            os._exit(0)

started, waiter, start, unit = sys.argv[1:5]
if sys.argv[5:6] != ["--"] or len(sys.argv) < 7:
    print("the binder takes STARTED WAITER TICKS UNIT -- ARGV", file=sys.stderr)
    sys.exit(2)
argv = sys.argv[6:]
if waiter != "-":
    try:
        watch = os.pidfd_open(int(waiter))
    except OSError:
        sys.exit(3)
    if ticks(int(waiter)) != start:
        sys.exit(3)
    me = os.getpid()
    run_fd = os.pidfd_open(me)
    middle = os.fork()
    if middle == 0:
        try:
            os.setsid()
            if os.fork() == 0:
                guard(watch, run_fd, me, unit)
        finally:
            os._exit(0)
    os.waitpid(middle, 0)
    os.close(watch)
    os.close(run_fd)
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


__all__ = ["BIND", "WAITER_GONE", "start_ticks"]
