"""Which session a process is in: the membership rule.

A binding records its session's ROOTS in its claim file (`claimfile`), each a pid, that
pid's start time (on Linux field 22 of `/proc/<pid>/stat`, elsewhere the core's) and a reach: `tree` (the root and
everything descended from it) or `self` (that one process only). A process is inside
the session of the first root met walking from the process itself up its ancestry,
among the roots of every live claim file, where a `self` root counts only for the
process itself. A process that meets no root is inside no session.

So descent alone never decides: sessions nest, and a socket somewhere in a process's
ancestry does not admit it. A pid whose start time differs from the recorded one is not
that root, so a reused pid neither admits a stranger nor keeps a dead session's file
live.

Everything here reads processes and the claim files in the runtime dir, nothing on the
daemon. Processes are read through the core's `moxi.proc` (`CoreView`, the default on
every system); `ProcView` (a `/proc` tree) and `PsutilView` stay as seams a test hands in.

`sessions_of(..., strict=True)` is the walk a check that must not guess makes: a live
process it can't read before the walk reaches the top raises `Unplaceable`, where the
plain walk stops and reads "inside no session". A gone parent, or a parent whose start
time is later than its child's, is the top of the walk.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

TREE, SELF = "tree", "self"
REACHES = (TREE, SELF)

_WINDOWS = sys.platform == "win32"


def _pid_gone(pid: int) -> bool:
    """Whether no process `pid` runs. POSIX asks with signal 0. Windows has no such
    signal: there `os.kill(pid, 0)` sends Ctrl-C (CTRL_C_EVENT is 0) to the console
    group, so the system's own process table answers instead."""
    if _WINDOWS:
        import psutil

        return not psutil.pid_exists(pid)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    except OSError:
        pass
    return False


@dataclass(frozen=True)
class Root:
    pid: int
    start: str
    reach: str = TREE

    def as_dict(self) -> dict:
        return {"pid": self.pid, "start": self.start, "reach": self.reach}

    @classmethod
    def from_dict(cls, raw) -> "Root | None":
        if not isinstance(raw, dict):
            return None
        pid, start, reach = raw.get("pid"), raw.get("start"), raw.get("reach", TREE)
        if (isinstance(pid, bool) or not isinstance(pid, int) or not isinstance(start, str)
                or reach not in REACHES):
            return None
        return cls(pid, start, reach)


@dataclass(frozen=True)
class _StatRead:
    """One process-table read. No value is either a gone process or an unreadable one."""

    value: tuple[int, str] | None
    gone: bool = False


class ProcView:
    """Reads a process's parent and start time from `/proc`. `stat(pid)` answers
    `(ppid, start)` or None when there is no such process (or it cannot be read)."""

    def __init__(self, root: str = "/proc"):
        self.root = root

    def stat(self, pid: int):
        return self._read_proc_stat(pid).value

    def read_stat(self, pid: int) -> _StatRead:
        """Read `(parent, start)` and distinguish a gone process from an unreadable one.

        A subclass that only overrides `stat` keeps its old behavior: `None` means
        unreadable unless the subclass also supplies `gone(pid)`.
        """
        if type(self).stat is ProcView.stat:
            return self._read_proc_stat(pid)
        value = self.stat(pid)
        if value is not None:
            return _StatRead(value)
        gone = getattr(self, "gone", None)
        if callable(gone) and gone(pid) is True:
            return _StatRead(None, gone=True)
        return _StatRead(None)

    def _read_proc_stat(self, pid: int) -> _StatRead:
        try:
            process_dir = f"{self.root}/{int(pid)}"
            with open(f"{process_dir}/stat", "rb") as fh:
                raw = fh.read().decode("utf-8", "replace")
        except ValueError:
            return _StatRead(None)
        except OSError:
            try:
                os.stat(process_dir)
            except FileNotFoundError:
                if self.root == "/proc":
                    return _StatRead(None, gone=_pid_gone(int(pid)))
                return _StatRead(None, gone=True)
            except (OSError, ValueError):
                return _StatRead(None)
            return _StatRead(None)
        # The command name sits in parentheses and may itself hold spaces or parens;
        # everything after the LAST `)` is space-separated, starting at field 3.
        tail = raw[raw.rfind(")") + 1:].split()
        try:
            return _StatRead((int(tail[1]), tail[19]))
        except (IndexError, ValueError):
            return _StatRead(None)

    def start_time(self, pid: int) -> str | None:
        st = self.stat(pid)
        return None if st is None else st[1]

    def parent(self, pid: int) -> int | None:
        st = self.stat(pid)
        return None if st is None else st[0]

    def alive(self, pid: int, start: str) -> bool:
        return self.start_time(pid) == start

    def ancestry(self, pid: int, limit: int = 4096, *, strict: bool = False):
        """The process itself, then each ancestor up to (not including) pid 0. With
        `strict`, an unreadable live process, or a walk that loops or runs past `limit`,
        raises `Unplaceable` instead of ending the walk. A gone parent, or a parent
        newer than its child, ends the walk as its top. A gone starting process still
        raises under `strict`."""
        seen = set()
        child_start = None
        while pid and pid > 0:
            if pid in seen or len(seen) >= limit:
                if strict:
                    raise Unplaceable(pid)
                return
            seen.add(pid)
            read = self.read_stat(pid)
            if read.value is None:
                if read.gone and child_start is not None:
                    return
                if strict:
                    raise Unplaceable(pid)
                return
            st = read.value
            if child_start is not None and _later_start(st[1], child_start):
                return
            yield pid, st[1]
            child_start = st[1]
            pid = st[0]


class PsutilView(ProcView):
    """Reads a process's parent and start time through psutil: where there is no
    `/proc` (macOS, Windows). The start time is psutil's `create_time()`, spelled as a
    string, so roots written on such a machine compare with what this reads."""

    def __init__(self):
        super().__init__(root="")

    def stat(self, pid: int):
        return self.read_stat(pid).value

    def read_stat(self, pid: int) -> _StatRead:
        import psutil

        try:
            p = psutil.Process(int(pid))
        except psutil.ZombieProcess:
            return _StatRead(None, gone=True)
        except psutil.NoSuchProcess:
            return _StatRead(None, gone=True)
        except (psutil.AccessDenied, OSError, ValueError):
            return _StatRead(None)

        values = []
        zombie_reads = 0
        for read in (p.ppid, p.create_time):
            try:
                values.append(read())
            except psutil.ZombieProcess:
                values.append(None)
                zombie_reads += 1
            except psutil.NoSuchProcess:
                return _StatRead(None, gone=True)
            except (psutil.AccessDenied, OSError, ValueError):
                return _StatRead(None)
        if zombie_reads:
            return _StatRead(None, gone=zombie_reads == len(values))
        return _StatRead((int(values[0]), repr(values[1])))


class Unplaceable(Exception):
    """A strict walk met an unreadable live process before the top of the tree, or its
    starting process was gone: whether the process is inside a session can't be told."""

    def __init__(self, pid: int):
        super().__init__(f"process {pid} can't be read")
        self.pid = pid


class CoreView(ProcView):
    """Reads a process through the core's `moxi.proc`, on every system: its parent from
    `moxi.proc.parent`, its start time from `moxi.proc.identity`. A start time keeps
    the spelling each system has always had, so a root written before reads the same:
    on Linux the ticks since boot (field 22 of `/proc/<pid>/stat`, which the core
    doesn't give), elsewhere `identity`'s start as `repr` spells it.

    On macOS and Windows that start is wall-clock, so a backward clock step between a
    parent's start and its child's can make the parent read as newer and end the walk
    there early."""

    def __init__(self):
        super().__init__(root="/proc")
        self._linux = sys.platform.startswith("linux")

    def stat(self, pid: int):
        return self.read_stat(pid).value

    def read_stat(self, pid: int) -> _StatRead:
        from moxi import proc as core

        if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
            return _StatRead(None)
        if self._linux:
            read = self._read_proc_stat(pid)
            if read.value is None:
                return read
            start = read.value[1]
        else:
            found = core.identity(pid)
            if found is None:
                return _StatRead(None, gone=_ended(pid))
            start = repr(found.started)
        ppid = core.parent(pid)
        if ppid is None:
            return _StatRead(None, gone=_ended(pid))
        return _StatRead((ppid, start))


def _ended(pid: int) -> bool:
    """Whether `pid` is gone or a zombie: ended, its parent not yet told."""
    if _pid_gone(pid):
        return True
    import psutil

    try:
        return psutil.Process(pid).status() == psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return True
    except (psutil.Error, OSError):
        return False


DEFAULT_PROC = CoreView()


def gone(proc: ProcView, pid: int) -> bool:
    """Did a process-table read positively establish that ``pid`` is gone?

    Older and test process views may expose only the ``gone(pid)`` hook. New views
    carry the same positive evidence on ``read_stat``.
    """
    hook = getattr(proc, "gone", None)
    if callable(hook):
        try:
            return hook(pid) is True
        except Exception:                                        # noqa: BLE001
            return False
    try:
        return proc.read_stat(pid).gone is True
    except Exception:                                            # noqa: BLE001
        return False


def _later_start(parent: str, child: str) -> bool:
    """Whether `parent` is numerically later than `child`; false for non-numbers."""
    try:
        return Decimal(parent) > Decimal(child)
    except (InvalidOperation, ValueError):
        return False


def root_of(pid: int, reach: str = TREE, proc: ProcView | None = None) -> Root | None:
    """A root for a running process, with its start time read now."""
    start = (proc or DEFAULT_PROC).start_time(pid)
    return None if start is None else Root(int(pid), start, reach)


def sessions_of(pid: int, files, proc: ProcView | None = None, *,
                strict: bool = False) -> list:
    """The claim-file keys whose session `pid` is inside: the files holding a root at
    the nearest level of `pid`'s ancestry that holds any. More than one key only for a
    holder that is a `self` root of several bindings (a module's own loop holding
    several names, a `ClaimServer` per binding). `files` is an iterable of `(key, roots)`, roots as `Root`s.
    An empty list: inside no session. With `strict`, an unreadable live process short of
    a root raises `Unplaceable`. A gone parent, or a parent newer than its child, is the
    top of the walk and returns the matches found before it. A gone starting process
    still raises `Unplaceable`."""
    proc = proc or DEFAULT_PROC
    table = [(key, [r for r in roots if r is not None]) for key, roots in files]
    for depth, (at, start) in enumerate(proc.ancestry(pid, strict=strict)):
        hits = []
        for key, roots in table:
            for r in roots:
                if r.pid != at or r.start != start:
                    continue
                if r.reach == SELF and depth != 0:
                    continue                  # a self root admits only itself
                hits.append(key)
                break
        if hits:
            return hits
    return []


def inside(pid: int, key: str, files, proc: ProcView | None = None) -> bool:
    """Is `pid` inside the session whose claim file is `key`?"""
    return key in sessions_of(pid, files, proc)


__all__ = ["DEFAULT_PROC", "REACHES", "SELF", "TREE", "CoreView", "ProcView", "PsutilView",
           "Root", "Unplaceable", "gone", "inside", "root_of", "sessions_of"]
