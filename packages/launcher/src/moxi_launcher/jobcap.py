"""Memory caps for the sessions the launcher starts, and the queue's memory gate.

**A job scope per launch.** A headless launch's waiter starts its harness in a job scope
of its own when its kind's figures are on: a queued run (one the run queue made, found
by its request id) at `memory.job_max_mib` and `memory.job_swap_mib` in the `jobs`
group, any other headless or terminal launch at `memory.session_*` in `sessions`. A
kind is on when its swap figure is above 0; its max figure, when above 0, is the
scope's MemoryMax, past which the kernel ends the scope's largest process
(`OOMPolicy=continue`), usually a test the agent runs, sometimes the agent's harness.
The scope is bound to the waiter (`moxi.proc`'s binder), so it ends with it. Its unit is
`moxi-<kind>-<12 hex>.scope`, the hex read from the request id, so the queue knows it
before the launch.

`plan(kind, request_id)` says how a launch starts: None to start as today, a cap plan to
start under, or `Refused` with why. With the kind's figures at 0 (as shipped) a launch
starts as today, unless `memory_cap.required` is on: then it starts only under a cap
found above it (`moxi.proc.capped_here`), and is refused naming the key otherwise. A
machine with no job-scope backend (macOS, Linux without a user manager, WSL2) refuses a
launch whose figures are on, and every launch under `required`. Under `required` a job
scope with no MemoryMax is no cap, and is refused too.

The launch row's values keep the cap (`CAP`: backend, unit, kind, group, figures,
start time, pid and, on Linux, the scope's cgroup). The run queue's tick reads each live
job scope's use (U,
`anon + shmem + kernel - slab_reclaimable`, plus swap; page cache never counts) at each
pass and keeps the highest on the row (`PEAK`). An `ended` event names an end by the
cap (`cause = MEMORY`) when the kernel's journal names the harness and its own limit. A
run whose bound scope ended with its waiter reads `cause = WAITER_GONE`. On Windows,
where a job has no kill count, the job's memory limit ends every process in the job with
`JOB_MEMORY_EXIT`, and a harness that ended so reads `cause = MEMORY` too.

**The memory gate.** Each queue launch, a lost job's again included, asks
`moxi.memgate.admit` for its need (`need_mib`): the job figure, `memory.job_max_mib`
when set, else `memory_gate.job_need_mib`. A short moxi command takes none of the gate's
room, only its pressure line: a command job whose argv's first word is the `moxi` program
(by base name, `moxi` or `moxi.exe`) and whose next two words are `rounds check`,
`rounds finish` or `rounds merge-target` (`SHORT_VERBS`, read by `short_verb`). The check
line admits a check's run; a finish or a merge-target, its finish action and its rebuild
of generated files included, stays under its own job scope's MemoryMax. Any other
command job, a `moxi` wrapped in `env` or a shell included, needs the job figure.

While they run, the tick names the job scopes of its short moxi commands to the gate,
each with its verb (`commands`): a finish's or merge-target's scope counts no room, and
a check's counts none once the gate matches it to its run. The gate matches a check by
its run tag to the peak the check line expects of it, read through `CheckPeaks`, a
reader the tick makes once a pass. It loads rounds' read API at interface 3 only when the
gate first asks, reads `check_runs()` once and keeps the answer for the pass. Without
rounds, with a rounds too old for interface 3, or with a read that fails, it gives None,
and the gate counts each check's scopes up to their own bounds.
"""

from __future__ import annotations

import hashlib
import os
import select
import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from moxi import proc

#: The kinds of launch a job scope is made for, each with its settings and group.
JOB, SESSION = "job", "session"
GROUPS = {JOB: "jobs", SESSION: "sessions"}
#: The launch row's value that holds its cap.
CAP = "cap"
#: The launch row's value that holds its job scope's highest use, in MiB.
PEAK = "peak_mib"
#: An `ended` event's `cause` for a run its cap ended, and for one whose bound scope
#: ended with its waiter.
MEMORY = "memory"
WAITER_GONE = "waiter-gone"
#: The exit status a Windows job cap ends every process of its job with once the job
#: reaches its memory limit (STATUS_NO_MEMORY).
JOB_MEMORY_EXIT = 0xC0000017
#: The journal read's budget apart from the wait for a new record.
JOURNAL_WAIT_S = 2.0
#: The journal stamps when it receives a line, which can be after the process ends.
MEMORY_END_GRACE_S = 5.0
MEMORY_JOURNAL_RETRY_S = 0.2
RECENT_KILL_S = 60
#: The settings, per kind: the max figure and the swap figure.
KEYS = {kind: (f"memory.{kind}_max_mib", f"memory.{kind}_swap_mib") for kind in GROUPS}

#: The short moxi commands, by the two words after `moxi`: each takes none of the
#: gate's room, and its verb is the one `moxi.memgate.admit` reads in `commands`.
SHORT_VERBS = {
    ("rounds", "check"): "check",
    ("rounds", "finish"): "finish",
    ("rounds", "merge-target"): "merge-target",
}
#: rounds' interface with `check_runs()`.
ROUNDS_INTERFACE = 3

CGROUP_ROOT = Path("/sys/fs/cgroup")
MIB = 1 << 20
_U_KEYS = ("anon", "shmem", "kernel", "slab_reclaimable")
_REQUIRED = "this machine requires a memory cap (memory_cap.required)"


class Refused(Exception):
    """A launch its cap refuses: `words` say why."""

    def __init__(self, words: str):
        super().__init__(words)
        self.words = words


@dataclass(frozen=True)
class Figures:
    """One kind's figures, in MiB: on when its swap figure is above 0."""

    kind: str
    max_mib: int
    swap_mib: int

    @property
    def on(self) -> bool:
        return self.swap_mib > 0

    @property
    def max_key(self) -> str:
        return KEYS[self.kind][0]

    @property
    def swap_key(self) -> str:
        return KEYS[self.kind][1]


def figures(kind: str, settings: Mapping[str, Any] | None = None) -> Figures:
    """`kind`'s figures from the launcher's settings (`settings`, else read now)."""
    if settings is None:
        from . import settings as launcher_settings

        settings = launcher_settings.current()
    max_key, swap_key = KEYS[kind]
    return Figures(kind, _whole(settings, max_key), _whole(settings, swap_key))


def _whole(settings: Mapping[str, Any], key: str) -> int:
    try:
        value = settings[key]
    except (KeyError, TypeError):
        return 0
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


def unit_for(kind: str, request_id: str) -> str:
    """The job scope launch `request_id` of `kind` starts in."""
    digest = hashlib.sha256(request_id.encode()).hexdigest()[:12]
    return f"moxi-{kind}-{digest}.scope"


def plan(kind: str, request_id: str, *, settings: Mapping[str, Any] | None = None,
         env: Mapping[str, str] | None = None, waiter: bool = True):
    """How launch `request_id` of `kind` starts: None to start as today, the cap plan it
    starts under, or `Refused`. `waiter` binds the scope to this process (a terminal
    launch execs into its scope and has none). `moxi.config.ConfigError` when the
    settings can't be read."""
    make, held = proc.cap_plan, proc.capped_here
    found = figures(kind, settings)
    required = required_cap(env)
    probe = proc.Cap(found.max_mib or None, found.swap_mib, group=GROUPS[kind],
                     kind="job", name=kind, waiter=waiter)
    if not found.on:
        if not required:
            return None
        made = make(probe, env)
        if made.backend is None:
            raise Refused(f"{_REQUIRED} and has {made.why}")
        if held(env) is not None:
            return None
        raise Refused(f"{_REQUIRED}, {found.swap_key} is 0 and no cap holds this launch: "
                      f"set {found.swap_key} and {found.max_key}")
    if required and not found.max_mib:
        raise Refused(f"{_REQUIRED}, and a job scope with no MemoryMax can end nothing: "
                      f"a job scope carries a MemoryMax, past which the kernel ends its "
                      f"largest process; set {found.max_key}")
    made = make(probe, env)
    if made.backend is None:
        why = _REQUIRED if required else f"{found.swap_key} is on"
        raise Refused(f"{why} and this machine has {made.why}")
    if made.backend == "scope":
        made = replace(made, unit=unit_for(kind, request_id))
    return made


def required_cap(env: Mapping[str, str] | None = None) -> bool:
    """Whether the core's `memory_cap.required` is on. A cap or gate figure the core
    refuses that no job scope reads, such as `memory_cap.static_max_mib` below 0 or
    `memory_gate.job_need_mib` of the wrong type, leaves this reading `required` alone;
    the doctor names the figure. `moxi.config.ConfigError` when the file or `required`
    itself can't be read."""
    from moxi.config import ConfigError

    try:
        return proc.cap_policy(env).required
    except ConfigError as exc:
        if not (_other_cap_figure(exc) or _gate_figure(exc)):
            raise
        return _core_value("memory_cap.required", exc, env)


def admit(need: int | None, *, env: Mapping[str, str] | None = None,
          commands: Mapping[str, str] | None = None,
          expect_tags: Callable[[], Mapping[str, int] | None] | None = None):
    """The memory gate's answer for a queue launch that needs `need` MiB, now, without
    waiting for its lock (`moxi.memgate.admit`), with `commands` the running short moxi
    commands' job scopes, unit to verb, and `expect_tags` the reader of the running
    checks' expected peaks (`CheckPeaks`). A cap or gate figure the core refuses, below
    0 or of the wrong type, which a gate that is off (`memory_gate.reserve_mib` 0) never
    reads, leaves that gate admitting. `moxi.config.ConfigError` otherwise when the
    settings can't be read."""
    from moxi import memgate
    from moxi.config import ConfigError

    try:
        return memgate.admit(need, wait_s=0, env=env, commands=commands,
                             expect_tags=expect_tags)
    except ConfigError as exc:
        if not (_other_cap_figure(exc) or _other_gate_figure(exc)):
            raise
        if _core_value("memory_gate.reserve_mib", exc, env) != 0:
            raise
    return memgate.Admission(admitted=True, reason="off",
                             words="memory gate off (memory_gate.reserve_mib 0)")


def _other_cap_figure(exc) -> bool:
    """Whether `exc` refuses a `memory_cap.*` figure other than `memory_cap.required`."""
    key = getattr(exc, "key", None) or ""
    return key.startswith("memory_cap.") and key != "memory_cap.required"


def _gate_figure(exc) -> bool:
    """Whether `exc` refuses a `memory_gate.*` figure."""
    return (getattr(exc, "key", None) or "").startswith("memory_gate.")


def _other_gate_figure(exc) -> bool:
    """Whether `exc` refuses a `memory_gate.*` figure other than `memory_gate.reserve_mib`."""
    key = getattr(exc, "key", None) or ""
    return key.startswith("memory_gate.") and key != "memory_gate.reserve_mib"


def _core_value(name: str, exc: Exception, env: Mapping[str, str] | None):
    """Core setting `name` (a bool or an int with no environment override) as the core's
    file gives it, or its default when the file leaves it out. Only `name` is read from
    the file's TOML, so no other figure there, whatever its type or value, can refuse it.
    `exc` again when the file can't be read; `moxi.config.ConfigError` naming `name` when
    it is not of its type."""
    import tomllib

    from moxi import paths
    from moxi.config import ConfigError, Schema

    key = Schema.from_resource("moxi", "settings.toml").keys[name]
    path = paths.core().config_file(env)
    try:
        with open(path, "rb") as fh:
            data = tomllib.load(fh)
    except FileNotFoundError:
        data = {}
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        raise exc from None
    group, leaf = name.split(".")
    table = data.get(group, {})
    if not isinstance(table, dict):
        raise exc
    value = table.get(leaf, key.default)
    if key.type == "bool":
        if not isinstance(value, bool):
            raise ConfigError(path, name, f"is {value!r}, not a bool", "set it to a bool")
    elif isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(path, name, f"is {value!r}, not an int", "set it to an int")
    return value


def described(made) -> dict[str, object]:
    """What a launch row keeps of the cap plan `made`."""
    cap = made.cap
    return {"backend": made.backend, "unit": made.unit or None, "kind": cap.name,
            "group": cap.group, "max_mib": cap.max_mib, "swap_mib": cap.swap_max_mib}


def planned_cgroup(made, env: Mapping[str, str]) -> str | None:
    """The scope's path when it cannot be read from the live process. The user manager
    names its root, under which systemd puts the cap's slice and scope."""
    try:
        answer = subprocess.run(
            ["systemctl", "--user", "show", "--property=ControlGroup", "--value"],
            capture_output=True, text=True, errors="replace", env=env, timeout=2,
            stdin=subprocess.DEVNULL, check=True)
    except (OSError, subprocess.SubprocessError):
        return None
    root = answer.stdout.strip()
    if not root.startswith("/"):
        return None
    parts = made.slice_name.removesuffix(".slice").split("-")
    slices = "/".join("-".join(parts[:n]) + ".slice" for n in range(1, len(parts) + 1))
    return f"{root.rstrip('/')}/{slices}/{made.unit}"


def memory_records(row, ended_at: float, *, wait: bool = False,
                   log: proc.KillLog | None = None) -> proc.MemoryKills | None:
    """The launch's kernel records and the unit's oomd line around `ended_at`.

    The launch's own process and unit get a grace period for late journal records.
    With `wait`, retry until either matches or the grace expires. Return None for
    a launch without a scope or start record.
    """
    from . import store

    cap = cap_of(row)
    if not cap or cap.get("backend") != "scope" or not row.pid:
        return None
    started_at = cap.get("started_at")
    try:
        since = store.parse_time(started_at).timestamp() if started_at else row.pid_started
    except (TypeError, ValueError):
        return None
    if since is None or since > ended_at or cap.get("pid", row.pid) != row.pid:
        return None
    cgroup, unit = cap.get("cgroup") or "", cap.get("unit") or ""
    if not (cgroup or unit):
        return None
    until = ended_at + MEMORY_END_GRACE_S
    wait_s = max(0.0, min(MEMORY_END_GRACE_S, until - time.time())) if wait else 0.0
    log = log or proc.KillLog(journal=_journal_before(time.monotonic() + wait_s + JOURNAL_WAIT_S))
    deadline = log.clock() + wait_s

    def journal(*args: str) -> tuple[int, str]:
        if "--user" in args:
            args += (f"--since=@{since:.6f}",)
        if "short-unix" in args:
            args += (f"--until=@{until:.6f}",)
        return log.journal(*args)

    def is_process(kill: proc.MemoryKill) -> bool:
        return kill.pid == row.pid and kill.task_memcg == cgroup

    bounded_log = replace(log, journal=journal)
    while True:
        found = proc.memory_kills(cgroup, since, unit=unit, log=bounded_log)
        kills = tuple(k for k in found.kills if k.at is not None and since <= k.at <= until
                      and (k.at <= ended_at or is_process(k)))
        left_s = deadline - log.clock()
        if (found.by_oomd or found.log != "read" or left_s <= 0
                or any(is_process(k) for k in kills)):
            return replace(found, kills=kills)
        log.sleeper(min(left_s, MEMORY_JOURNAL_RETRY_S))


def _journal_before(deadline: float) -> Callable[..., tuple[int, str]]:
    """Read the journal within one shared budget across the core's calls."""
    def journal(*args: str) -> tuple[int, str]:
        left_s = deadline - time.monotonic()
        if left_s <= 0:
            return 124, ""
        try:
            answer = subprocess.run(["journalctl", "--no-pager", "--quiet", *args],
                                    capture_output=True, text=True, errors="replace",
                                    timeout=min(left_s, JOURNAL_WAIT_S), stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            return 124, ""
        except OSError:
            return 127, ""
        return answer.returncode, answer.stdout

    return journal


def memory_end(row, found: proc.MemoryKills | None, until: float, *, signal: object = None,
               infer: bool = False) -> dict[str, object]:
    """The memory evidence for an observed end, or for a terminal with no waiter
    (`infer`). A recent kill of another process can explain only that process's end."""
    cap = cap_of(row)
    if found is None or cap is None:
        return {}
    if signal == 9 or infer:
        own = next((k for k in reversed(found.kills)
                    if k.pid == row.pid and k.task_memcg == cap.get("cgroup")), None)
        if own is not None:
            return {"memory_end": own.cap}
        if found.by_oomd:
            return {"memory_end": "oomd"}
    if signal == 9 and (found.log == "unread" or
                        (found.log == "read" and not found.is_whole)):
        return {"memory_end": "unread"}
    if infer:
        return {}
    recent = next((k for k in reversed(found.kills) if k.pid is not None and k.pid != row.pid
                   and k.task and until - k.at <= RECENT_KILL_S), None)
    if recent is None:
        return {}
    return {"memory_peer": {"task": recent.task, "cap": recent.cap,
                            "before_s": round(until - recent.at)}}


def end_words(row, detail: Mapping[str, Any]) -> str | None:
    """The launch or queue job's words when its end carries memory evidence."""
    cause = detail.get("memory_end")
    cap = cap_of(row)
    if cap and (cause == "own" or (detail.get("cause") == MEMORY and
                                   job_limit_ended(row, detail.get("status")))):
        max_key, _ = KEYS.get(cap.get("kind"), KEYS[SESSION])
        swap = f" and {cap['swap_mib']} MiB of swap" if cap.get("backend") == "scope" else ""
        resume = (f" Go on with it: moxi launcher run --resume {sid}."
                  if row.harness != "command" and
                  (sid := row.newest_session_id or row.session_id) else "")
        figure = f" ({cap['max_mib']} MiB{swap})" if cap.get("max_mib") else ""
        return (f"ended: it reached its memory limit{figure}."
                f"{resume} Change the limit: moxi config set launcher {max_key} N")
    if cause in ("group", "machine"):
        return "ended: the computer ran out of memory. Its own limit wasn't the cause."
    if cause == "oomd":
        return "ended by the system because memory was short."
    if cause == "unread":
        return ("ended, signal 9. The system's log can't be read here, "
                "so Moxi can't say whether memory was the cause.")
    if peer := detail.get("memory_peer"):
        if detail.get("signal") is not None:
            ended = f"ended, signal {detail['signal']}"
        elif detail.get("status") is not None:
            ended = f"ended, exit {detail['status']}"
        else:
            ended = "ended"
        before_s = peer["before_s"]
        seconds = "second" if before_s == 1 else "seconds"
        where = {"own": "at its memory limit", "group": "at a group's memory limit",
                 "machine": "because the computer ran out of memory"}[peer["cap"]]
        return (f"{ended}. {before_s} {seconds} earlier the system ended "
                f"{peer['task']} in it, {where}.")
    return None


def job_limit_ended(row, status: object) -> bool:
    """Whether launch `row`'s harness, ended with exit `status`, was ended by its
    Windows job's memory limit: the row's cap is a job with a max, and the status is the
    one the cap ends the job with there."""
    cap = cap_of(row)
    return (cap is not None and cap.get("backend") == "job" and bool(cap.get("max_mib"))
            and status == JOB_MEMORY_EXIT)


def cap_of(row) -> Mapping[str, Any] | None:
    """The cap launch `row` records, or None."""
    value = (row.values or {}).get(CAP) if row is not None else None
    return value if isinstance(value, Mapping) else None


def peak_of(row) -> int | None:
    """The highest use the tick saw of launch `row`'s job scope, in MiB, or None."""
    value = (row.values or {}).get(PEAK) if row is not None else None
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def words(row) -> str | None:
    """Launch `row`'s cap as one line, or None when it has none."""
    cap = cap_of(row)
    if cap is None:
        return None
    figures_said = (f"max {cap.get('max_mib')} MiB" if cap.get("max_mib") else "no max")
    where = cap.get("unit") or cap.get("backend")
    peak = peak_of(row)
    return (f"{cap.get('kind')} cap ({cap.get('backend')}) {where}: {figures_said}, swap "
            f"{cap.get('swap_mib')} MiB" + (f"; peak {peak} MiB" if peak is not None else ""))


# -- the scope's cgroup (Linux) ------------------------------------------------------------

def cgroup_of(pid: int, *, root: Path = CGROUP_ROOT) -> str | None:
    """The cgroup process `pid` is in, as systemd names it (`/user.slice/...`), on Linux;
    None elsewhere or when it can't be read."""
    if not sys.platform.startswith("linux"):
        return None
    try:
        lines = Path(f"/proc/{pid}/cgroup").read_text().splitlines()
    except OSError:
        return None
    return next((line[3:].strip() for line in lines if line.startswith("0::")), None)


def _place(cgroup: str, root: Path) -> Path:
    return root / cgroup.strip().lstrip("/")


def _numbers(path: Path) -> dict[str, int]:
    out = {}
    for line in path.read_text().splitlines():
        key, _, value = line.partition(" ")
        if value.strip().isdigit():
            out[key] = int(value)
    return out


def use_mib(cgroup: str, *, root: Path = CGROUP_ROOT) -> int | None:
    """A scope's use now, U plus swap, in MiB; None when it is gone or unread."""
    place = _place(cgroup, root)
    try:
        stat = _numbers(place / "memory.stat")
    except OSError:
        return None
    if not all(key in stat for key in _U_KEYS):
        return None
    held = max(0, stat["anon"] + stat["shmem"] + stat["kernel"] - stat["slab_reclaimable"])
    try:
        swap = int((place / "memory.swap.current").read_text().strip() or 0)
    except (OSError, ValueError):
        swap = 0
    return (held + swap) // MIB


def oom_kills(cgroup: str, *, root: Path = CGROUP_ROOT) -> int | None:
    """How many processes the kernel killed in a scope at its MemoryMax; None when it is
    gone or unread."""
    try:
        return _numbers(_place(cgroup, root) / "memory.events").get("oom_kill", 0)
    except OSError:
        return None


class Kills:
    """A job scope's `oom_kill` count, read from its `memory.events` held open, so the
    count read before the scope went is kept; on Linux only, 0 elsewhere. `wait` sleeps until the file changes (the
    kernel signals each change) or `timeout_s` pass, then reads it again."""

    def __init__(self, cgroup: str, *, root: Path = CGROUP_ROOT):
        self.seen = 0
        self._fd: int | None = None
        if sys.platform.startswith("linux"):
            # Only Linux has a cgroup to read: elsewhere the count stays 0.
            try:
                self._fd = os.open(_place(cgroup, root) / "memory.events", os.O_RDONLY)
            except OSError:
                self._fd = None
        self.read()

    def read(self) -> int:
        """The highest count read so far."""
        if self._fd is not None:
            try:
                text = os.pread(self._fd, 4096, 0).decode()
            except OSError:
                text = ""
            for line in text.splitlines():
                key, _, value = line.partition(" ")
                if key == "oom_kill" and value.strip().isdigit():
                    self.seen = max(self.seen, int(value))
        return self.seen

    def wait(self, timeout_s: float) -> None:
        poll = getattr(select, "poll", None)
        if self._fd is None or poll is None:
            time.sleep(timeout_s)
            return
        waiting = poll()
        waiting.register(self._fd, select.POLLPRI | select.POLLERR)
        waiting.poll(int(timeout_s * 1000))
        self.read()

    def close(self) -> None:
        if self._fd is not None:
            os.close(self._fd)
            self._fd = None


def lives(cgroup: str, *, root: Path = CGROUP_ROOT) -> bool:
    """Whether a scope's cgroup still holds a process."""
    if not cgroup.strip().strip("/"):
        return False
    try:
        return bool((_place(cgroup, root) / "cgroup.procs").read_text().strip())
    except OSError:
        return False


# -- what the tick does --------------------------------------------------------------------

def keep_peak(conn, row, *, root: Path = CGROUP_ROOT) -> int | None:
    """Read launch `row`'s live job scope and keep its use on the row when it is the
    highest seen. Returns the use read, or None."""
    from . import store

    cap = cap_of(row)
    cgroup = cap.get("cgroup") if cap is not None else None
    if not isinstance(cgroup, str) or not cgroup:
        return None
    now = use_mib(cgroup, root=root)
    if now is None:
        return None
    before = peak_of(row)
    if before is None or now > before:
        store.add_values(conn, row.request_id, **{PEAK: now})
    return now


def reap_scopes() -> list[str]:
    """End every Moxi scope whose waiter is gone (`moxi.proc.reap`), such as a job
    scope whose binder was killed with its waiter, and say each one ended. The reaper's
    own trouble is said, never raised."""
    try:
        ended = proc.reap()
    except OSError as exc:
        return [f"the reaper could not run: {exc}"]
    return [f"ended {one.unit}: its waiter {one.waiter} is gone" for one in ended]


def scope_left(row, *, root: Path = CGROUP_ROOT) -> str | None:
    """The unit of launch `row`'s job scope while it still holds a process after the
    reaper has run, else None: a lost run is launched again only once it is gone."""
    cap = cap_of(row)
    cgroup = cap.get("cgroup") if cap is not None else None
    if not isinstance(cgroup, str) or not cgroup or not lives(cgroup, root=root):
        return None
    try:
        proc.reap()
    except OSError:
        pass
    return str(cap.get("unit") or cgroup) if lives(cgroup, root=root) else None


def short_verb(command: Sequence[str]) -> str | None:
    """The verb of a command job's argv when it runs a short moxi command (`SHORT_VERBS`):
    its first word is the `moxi` program, by base name `moxi` or `moxi.exe`, and its next
    two words name the command; else None."""
    if len(command) < 3:
        return None
    name = os.path.basename(str(command[0])).lower()
    if name not in ("moxi", "moxi.exe"):
        return None
    return SHORT_VERBS.get((str(command[1]), str(command[2])))


def need_mib(job, *, settings: Mapping[str, Any], gate_need: int) -> int | None:
    """The gate's room a queue launch of `job` needs: None for a short moxi command job
    (`short_verb`), else `memory.job_max_mib` when set, else `gate_need`
    (`memory_gate.job_need_mib`)."""
    if job.is_command and short_verb(job.command) is not None:
        return None
    return figures(JOB, settings).max_mib or gate_need


def command_scope(job, row) -> tuple[str, str] | None:
    """The job scope of a running short moxi command job `job`, launched as `row`, with
    its verb: `(unit, verb)` from the row's cap and the job's argv; None for any other
    job, or a launch with no job scope."""
    verb = short_verb(job.command) if job.is_command else None
    cap = cap_of(row) if verb is not None else None
    if cap is None or cap.get("backend") != "scope":
        return None
    unit = cap.get("unit")
    return (unit, verb) if isinstance(unit, str) and unit else None


class CheckPeaks:
    """The reader of the running checks' expected peaks the tick hands the gate, one a
    pass: called with no arguments, it gives each running check's run tag to the peak in
    MiB the check line expects of it, leaving out a check it expects none of, or None.
    Its first call loads rounds at `ROUNDS_INTERFACE` (`moxi.modules`, `available` then
    `load`) and reads `check_runs()`; every later call gives that first answer. None
    without rounds, with a rounds that offers no interface 3, or when the read fails."""

    def __init__(self) -> None:
        self._read = False
        self._found: dict[str, int] | None = None

    def __call__(self) -> dict[str, int] | None:
        if not self._read:
            self._read = True
            self._found = _check_peaks()
        return self._found


def _check_peaks() -> dict[str, int] | None:
    from moxi import modules

    try:
        if not modules.available("rounds"):
            return None
        found = modules.load("rounds", interface=ROUNDS_INTERFACE)
        if not found.ok:
            return None
        runs = found.api.check_runs()
        peaks: dict[str, int] = {}
        for run in runs:
            tag, expect = run.get("run_tag"), run.get("expect_mib")
            if (isinstance(tag, str) and tag and isinstance(expect, int)
                    and not isinstance(expect, bool)):
                peaks[tag] = max(expect, peaks.get(tag, expect))
        return peaks
    except Exception:  # noqa: BLE001 -- rounds unread: each check counts by its bounds
        return None


__all__ = [
    "CAP",
    "CheckPeaks",
    "Figures",
    "GROUPS",
    "JOB",
    "JOB_MEMORY_EXIT",
    "KEYS",
    "Kills",
    "MEMORY",
    "PEAK",
    "ROUNDS_INTERFACE",
    "Refused",
    "SESSION",
    "SHORT_VERBS",
    "WAITER_GONE",
    "admit",
    "cap_of",
    "cgroup_of",
    "command_scope",
    "described",
    "figures",
    "job_limit_ended",
    "keep_peak",
    "lives",
    "need_mib",
    "oom_kills",
    "peak_of",
    "plan",
    "reap_scopes",
    "required_cap",
    "scope_left",
    "short_verb",
    "unit_for",
    "use_mib",
    "words",
]
