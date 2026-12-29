"""The kernel's memory kills in one scope: reading them from the system's log and
sorting each by the limit that was reached.

On Linux the kernel logs one `oom-kill:` line for each process it ends for memory. The
line names the cgroup whose limit was reached (`oom_memcg`, or `global_oom` where the
whole machine ran out), the cgroup of the process it ended (`task_memcg`), that
process's name (`task`) and its pid. `scope_kills` reads such lines from text a caller
hands it and keeps those whose process was in a scope or under it. Each kill's `cap` is
one of `CAPS`: `own` where the limit reached was the scope's own, `group` where it was
another cgroup's (a slice or unit above the scope, or a cgroup inside it), `machine`
where the machine ran out.

`memory_kills` (`moxi.proc.memory_kills`) reads the log itself, with `journalctl`:

1. `journalctl -k -b -n 1`: whether this user can read the kernel's log at all;
2. `journalctl -k -o short-unix --since=@<since>`: the kernel's lines of this start of
   the computer since that time, read again every `retry_s` for up to `wait_s` until a
   kill in the scope shows (one of process `pid`, where a pid is given): the kernel's
   line lands a few ms after the process's end is seen;
3. `journalctl --user --unit=<unit> -o short-unix`, where a unit is named: whether the
   user manager logged "systemd-oomd killed" for that unit.

Its answer's `log` is one of `LOGS`. `read`: the kernel's log was read, and `kills`
holds every kill in the scope since that time, oldest first, none included. `unread`:
it could not be read (`why` says so: no scope was named, this user may not read it,
`journalctl` could not be started or gave no answer within `JOURNAL_TIMEOUT_S`), and
`kills` is empty, which then says nothing about the scope. `absent`: this system keeps
no such log (macOS, Windows), and nothing was read. No state is an error: the function
raises nothing for a log it can't read.

`is_whole` says whether a log that was read reaches back to `since`. `journalctl -k`
shows this start of the computer only, so a start later than `since` (`btime` in
`/proc/stat`) leaves the time before it unread; a start time that can't be read counts
the same. `by_oomd` is True or False where the user journal was read for the unit, and
None where it was not asked for or could not be read.

With `ended_at`, the time a caller saw the process end, the reads are bounded by that end
and `MEMORY_END_GRACE_S` after it, since the log stamps a line when it receives it, which
can be after the end: both journal reads get `--until=@<end + grace>` and the user
journal `--since=@<since>` too; a kill stamped after the end is kept only where it is the
ended process's own (`pid`, in the scope itself), and the wait lasts no longer than the
grace, reading the unit's line again on each pass, until that process's kill or the
oomd line shows.

The function lists and sorts. Which kill, if any, explains an end is the caller's to
say: a caller that knows which process's end ended its work looks for that pid.
"""

from __future__ import annotations

import re
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

#: What a kill's `cap` may be: the limit that was reached.
CAPS = ("group", "machine", "own")
#: What an answer's `log` may be.
LOGS = ("absent", "read", "unread")
#: How long one `journalctl` call may take, in seconds.
JOURNAL_TIMEOUT_S = 10.0
#: How long `memory_kills` waits between two reads of the kernel's log, in seconds.
RETRY_S = 0.2
#: How long after an end the log may still stamp the ended process's record, in seconds:
#: it stamps a line when it receives it.
MEMORY_END_GRACE_S = 5.0
#: The exit code the journal call gives for a `journalctl` that gave no answer in time,
#: and for one that could not be started.
HUNG = 124
NOT_STARTED = 127
#: Where Linux keeps the time the computer started (`btime`).
STAT = Path("/proc/stat")

_OOM_KILL = re.compile(r"\boom-kill:(.*)$")
_TASK_MEMCG = re.compile(r"(?:^|,)task_memcg=(.*?),task=")
_OOM_MEMCG = re.compile(r"(?:^|,)oom_memcg=(.*?),task_memcg=")
_GLOBAL_OOM = re.compile(r"(?:^|,)global_oom(?:,|$)")
_TASK = re.compile(r",task=(.*),pid=(\d+)(?:,|\s*$)")
_STAMP = re.compile(r"\s*(\d+(?:\.\d+)?)\s")
#: The user manager's line for a unit systemd-oomd ended.
_OOMD_KILLED = "systemd-oomd killed"


@dataclass(frozen=True)
class MemoryKill:
    """One process the kernel ended for memory: when (`at`, seconds since 1970, None
    where the line carries no such stamp), its `pid` (None where the line has none) and
    name (`task`), the cgroup it was in (`task_memcg`), the cgroup whose limit was
    reached (`oom_memcg`, None where the machine ran out), and `cap`, one of `CAPS`."""

    at: float | None
    pid: int | None
    task: str
    task_memcg: str
    oom_memcg: str | None
    cap: str


@dataclass(frozen=True)
class MemoryKills:
    """What the system's log holds of memory kills in one scope since a time (module
    doc): `log` is one of `LOGS`, `why` says why a log is `unread` or `absent`, `kills`
    is oldest first, `is_whole` whether the log read reaches back to that time, and
    `by_oomd` whether systemd-oomd ended the unit (None: not asked, or not readable)."""

    log: str
    why: str = ""
    kills: tuple[MemoryKill, ...] = ()
    is_whole: bool = False
    by_oomd: bool | None = None


def _journal(*args: str) -> tuple[int, str]:
    """`journalctl` with `args`, quiet and unpaged: its exit code and what it printed;
    `HUNG` past `JOURNAL_TIMEOUT_S`, `NOT_STARTED` where it could not be started."""
    try:
        done = subprocess.run(["journalctl", "--no-pager", "--quiet", *args],
                              stdin=subprocess.DEVNULL, capture_output=True, text=True,
                              errors="replace", timeout=JOURNAL_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        return HUNG, ""
    except (OSError, subprocess.SubprocessError):
        return NOT_STARTED, ""
    return done.returncode, done.stdout


@dataclass
class KillLog:
    """The calls `memory_kills` makes to the machine; tests replace each. `journal`
    takes `journalctl`'s arguments and gives its exit code and output; `clock` times the
    wait, and `now` is the time of day, in seconds since 1970, that an end is held to."""

    journal: Callable[..., tuple[int, str]] = _journal
    platform: str = sys.platform
    stat: Path = STAT
    clock: Callable[[], float] = time.monotonic
    sleeper: Callable[[float], None] = time.sleep
    now: Callable[[], float] = time.time


def scope_kills(text: str, scope_path: str) -> list[MemoryKill]:
    """The memory kills in kernel log lines (`text`, as `journalctl -k -o short-unix`
    prints them) whose process was in the scope at the cgroup path `scope_path` or under
    it, in the lines' order. An empty `scope_path` keeps every kill, each sorted as
    `group` or `machine`."""
    scope_path = scope_path.rstrip("/")
    kills = []
    for line in text.splitlines():
        body = _OOM_KILL.search(line)
        task = body and _TASK_MEMCG.search(body.group(1))
        if not task:
            continue
        if _GLOBAL_OOM.search(body.group(1)):
            oom_memcg = None
        elif oom := _OOM_MEMCG.search(body.group(1)):
            oom_memcg = oom.group(1)
        else:
            continue
        task_memcg = task.group(1)
        if scope_path and task_memcg != scope_path \
                and not task_memcg.startswith(scope_path + "/"):
            continue
        if oom_memcg is None:
            cap = "machine"
        elif scope_path and oom_memcg.rstrip("/") == scope_path:
            cap = "own"
        else:
            cap = "group"
        named = _TASK.search(body.group(1))
        stamp = _STAMP.match(line)
        kills.append(MemoryKill(at=float(stamp.group(1)) if stamp else None,
                                pid=int(named.group(2)) if named else None,
                                task=named.group(1) if named else "",
                                task_memcg=task_memcg, oom_memcg=oom_memcg, cap=cap))
    return kills


def memory_kills(scope_path: str, since: float, *, unit: str = "", pid: int | None = None,
                 ended_at: float | None = None, wait_s: float = 0.0, retry_s: float = RETRY_S,
                 oomd_after_kill: bool = True, log: KillLog | None = None) -> MemoryKills:
    """The kernel's memory kills since `since` (seconds since 1970) in the scope at the
    cgroup path `scope_path` (`/user.slice/.../moxi-job-<hex>.scope`), and whether
    systemd-oomd ended `unit` (module doc).

    With `wait_s` the kernel's log is read again every `retry_s` until a kill in the
    scope shows, one of process `pid` where that is given, or `wait_s` have passed.
    `pid` only ends that wait early: `kills` holds every kill in the scope either way.
    With `oomd_after_kill` false the user journal is not read once a kill is listed.
    With `ended_at` the reads and the wait keep to that end and its grace (module doc).
    `log` replaces the machine's calls (tests, or a caller with its own `journalctl`
    call and clock)."""
    log = log or KillLog()
    if ended_at is not None:
        return _kills_around_end(scope_path.rstrip("/"), since, ended_at, unit=unit, pid=pid,
                                 wait_s=wait_s, retry_s=retry_s, log=log)
    if not log.platform.startswith("linux"):
        return MemoryKills("absent", "this system keeps no log of the kernel's memory "
                                     "kills (Linux does)")
    scope_path = scope_path.rstrip("/")
    state, why, kills = "unread", "", ()
    if not scope_path:
        why = "no scope was named, so no kill could be tied to one"
    else:
        code, said = log.journal("-k", "-b", "-n", "1")
        if code != 0 or not said.strip():
            why = _why_unread(code)
        else:
            state = "read"
            deadline = log.clock() + wait_s
            while True:
                code, said = log.journal("-k", "-o", "short-unix", f"--since=@{since:.6f}")
                if code == HUNG:
                    state, why, kills = "unread", _why_unread(code), ()
                    break
                kills = tuple(scope_kills(said, scope_path)) if code == 0 else ()
                if any(pid is None or kill.pid == pid for kill in kills) \
                        or log.clock() >= deadline:
                    break
                log.sleeper(retry_s)
    by_oomd = None
    if unit and (oomd_after_kill or not kills):
        by_oomd = _oomd_ended(log, unit)
    is_whole = False
    if state == "read":
        booted_at = _booted_at(log.stat)
        is_whole = booted_at is not None and booted_at <= since
    return MemoryKills(state, why, kills, is_whole=is_whole, by_oomd=by_oomd)


def _kills_around_end(scope_path: str, since: float, ended_at: float, *, unit: str,
                      pid: int | None, wait_s: float, retry_s: float,
                      log: KillLog) -> MemoryKills:
    """`memory_kills` with `ended_at` (module doc): each pass reads the bounded log
    once, with no wait of its own, and keeps the kills between `since` and the grace's
    end; a later pass follows while the grace is open and neither the process's own
    kill nor the oomd line is found."""
    until = ended_at + MEMORY_END_GRACE_S

    def journal(*args: str) -> tuple[int, str]:
        if "--user" in args:
            args += (f"--since=@{since:.6f}",)
        if "short-unix" in args:
            args += (f"--until=@{until:.6f}",)
        return log.journal(*args)

    def is_own(kill: MemoryKill) -> bool:
        return (pid is None or kill.pid == pid) and kill.task_memcg == scope_path

    bounded = KillLog(journal=journal, platform=log.platform, stat=log.stat,
                      clock=log.clock, sleeper=log.sleeper, now=log.now)
    deadline = log.clock() + max(0.0, min(wait_s, until - log.now()))
    while True:
        found = memory_kills(scope_path, since, unit=unit, log=bounded)
        kills = tuple(kill for kill in found.kills
                      if kill.at is not None and since <= kill.at <= until
                      and (kill.at <= ended_at or is_own(kill)))
        left_s = deadline - log.clock()
        if (found.by_oomd or found.log != "read" or left_s <= 0
                or any(is_own(kill) for kill in kills)):
            return MemoryKills(found.log, found.why, kills, is_whole=found.is_whole,
                               by_oomd=found.by_oomd)
        log.sleeper(min(left_s, retry_s))


def _why_unread(code: int) -> str:
    if code == HUNG:
        return f"journalctl gave no answer within {JOURNAL_TIMEOUT_S:.0f} seconds"
    if code == NOT_STARTED:
        return "journalctl could not be started"
    return ("this user can't read the kernel's log (journalctl -k -b -n 1 gives no line; "
            "the groups adm, systemd-journal or wheel can read it)")


def _oomd_ended(log: KillLog, unit: str) -> bool | None:
    """Whether the user journal holds the user manager's "systemd-oomd killed" line for
    `unit`; None where the unit's lines can't be read."""
    code, said = log.journal("--user", f"--unit={unit}", "-o", "short-unix")
    if code != 0 or not said.strip():
        return None
    return any(_OOMD_KILLED in line for line in said.splitlines())


def _booted_at(stat: Path) -> int | None:
    """When the computer started, seconds since 1970 (`btime`); None when unread."""
    try:
        text = stat.read_text()
    except OSError:
        return None
    for line in text.splitlines():
        words = line.split()
        if len(words) == 2 and words[0] == "btime" and words[1].isdigit():
            return int(words[1])
    return None


__all__ = ["CAPS", "HUNG", "JOURNAL_TIMEOUT_S", "KillLog", "LOGS", "MemoryKill",
           "MemoryKills", "NOT_STARTED", "RETRY_S", "memory_kills", "scope_kills"]
