"""Memory caps for the runs `moxi.proc` starts: what a cap is, which backend makes it on
this machine, the command line that starts a run under it, and what caps this process.

A `Cap` is one unit's figures: a run (one test run or check, ended whole past its
MemoryMax) or a job (one agent or shell, whose MemoryMax, when it has one, the kernel
enforces by ending its largest process). `cap_plan` picks the backend, the first that
holds:

1. `scope`: Linux, `systemd-run` and `systemctl` on PATH, a user manager that answers,
   whose version and the client's read, and whose cgroup delegates the memory controller
   (`find_host`). The run starts in `systemd-run --user --scope` in the slice
   `moxi-<group>.slice`, with a binder (`moxi._bind`) between `systemd-run` and the
   command that ends the scope when its waiter, the process that started it, ends.
2. `job`: Windows. A job object with kill-on-close and, for a run, a job memory limit
   whose completion message ends the whole job (`moxi._win.Job`).
3. `watch`: every other system, runs only. `moxi.capwatch` follows the run's tree once a
   second and ends it past its figure, or when its waiter ends.

A job cap where neither `scope` nor `job` holds has no backend: its plan's `backend` is
None and its start is refused (`CapError`). `capped_argv` builds a `scope` or `watch`
command line; `moxi.proc.run` and `spawn` take a cap and start it. `capped_here` says
what cap can end this process, and `cap_policy` reads the core's `memory_cap.*` keys at
each call. Every cap the core can make ships off: a caller passes one only where its
own setting turns it on. `suggested_cap` gives the figures to suggest for one session's
limit on this machine, or says that no such limit can be made here.
"""

from __future__ import annotations

import os
import re
import secrets
import shutil
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

#: The groups a cap may name, each a slice `moxi-<group>.slice` under `moxi.slice`.
GROUPS = ("checks", "jobs", "sessions", "tests")
#: The kinds of cap: `run` holds one test run or check, `job` one agent or shell.
KINDS = ("job", "run")
#: The backends `cap_plan` picks from, in its order.
BACKENDS = ("scope", "job", "watch")
#: The names whose units are run scopes, `moxi-<name>-<12 hex>.scope`; a unit named
#: `moxi-job-`, `moxi-session-`, `moxi-pane-` or anything else is a job scope. A cap
#: whose name would read as the other kind gets its kind first (`cap_plan`).
RUN_NAMES = ("check", "dev", "run", "static", "test")
#: The variable every process under a Windows cap's job carries: the name of the cell
#: that holds the pid its job is named for (`moxi._win.cap_root_name`).
CAP_JOB_ENV = "MOXI_CAP_JOB"
#: The variable a watched run carries:
#: `<watcher pid>:<watcher start>:<root pid>:<root start>:<max_mib>`.
CAP_WATCH_ENV = "MOXI_CAP_WATCH"
#: The four `memory.stat` lines U, a scope's unreclaimable charge, is made of.
U_KEYS = ("anon", "shmem", "kernel", "slab_reclaimable")
#: The core's settings this module reads, each shipped 0 or false.
POLICY_KEYS = ("memory_cap.checks", "memory_cap.dev_scopes", "memory_cap.required",
               "memory_cap.static_max_mib", "memory_cap.tests", "memory_cap.tests_max_mib")
#: The memory gate's settings (`moxi.memgate`), read with them, each shipped 0.
GATE_KEYS = ("memory_gate.job_need_mib", "memory_gate.psi_some_avg60_max",
             "memory_gate.reserve_mib")
#: What each backend measures, as the doctor names it.
MEASURES = {
    "scope": "the cgroup's charge, page cache reclaimed before the kernel acts at MemoryMax",
    "job": "the job's committed private memory",
    "watch": "each process's anonymous, shared and swapped memory, read once a second",
}

MIB = 1 << 20
CGROUP_ROOT = Path("/sys/fs/cgroup")
PROC_CGROUP = Path("/proc/self/cgroup")
# The first part of every slice name a cap uses; tests replace it with one of their own.
_SLICE_ROOT = "moxi"
# The waiter `capped_argv` binds a scope or watch to: this process. Tests replace it.
_own_pid = os.getpid
_NAME = re.compile(r"[a-z][a-z0-9]*(-[a-z0-9]+)*")
#: How a scope's Description starts: `moxi cap; ` and its fields, joined by `; `.
CAP_WORDS = "moxi cap; "
#: The field a scope's Description carries when its starter ends its run at a line below
#: its MemoryHigh (`Cap.line`).
LINE_FIELD = "line"


class CapError(OSError):
    """A cap that is on can't be made, so its run is refused; the message says why."""


# -- the cap ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Cap:
    """One unit's memory figures, in MiB, and where its scope goes.

    `max_mib` is the MemoryMax (None only for a job cap that has none); `swap_max_mib` the
    MemorySwapMax, 0 for a run; `high_mib` a MemoryHigh, kept only on a run, below its
    max, and set only where the user manager reports the figures it throttles on. `group`
    is one of `GROUPS`, `kind` one of `KINDS`, and `name` the middle of the unit's name,
    the kind's own name when not given. With `waiter`, given by keyword, the scope is
    bound to the process that starts it and ends with it. With `line`, given by keyword
    and only on a run cap with a `high_mib`, its starter declares that it ends the run at
    a line below that MemoryHigh, so the memory gate counts the scope's room up to its
    MemoryHigh, not its MemoryMax (`moxi.memgate`).
    """

    max_mib: int | None
    swap_max_mib: int = 0
    high_mib: int | None = None
    group: str = "tests"
    kind: str = "run"
    name: str | None = None
    waiter: bool = field(default=True, kw_only=True)
    line: bool = field(default=False, kw_only=True)

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise ValueError(f"a cap's kind is one of {', '.join(KINDS)}, not {self.kind!r}")
        if self.name is None:
            object.__setattr__(self, "name", self.kind)
        if self.group not in GROUPS:
            raise ValueError(f"a cap's group is one of {', '.join(GROUPS)}, "
                             f"not {self.group!r}")
        if not isinstance(self.name, str) or not _NAME.fullmatch(self.name):
            raise ValueError(f"a cap's name is lower-case words joined by -, "
                             f"not {self.name!r}")
        for label, value, least in (("max_mib", self.max_mib, 1),
                                    ("swap_max_mib", self.swap_max_mib, 0),
                                    ("high_mib", self.high_mib, 1)):
            if value is None and label != "swap_max_mib":
                continue
            if isinstance(value, bool) or not isinstance(value, int) or value < least:
                raise ValueError(f"a cap's {label} is a whole number of MiB, {least} or "
                                 f"more, not {value!r}")
        if self.max_mib is None and self.kind == "run":
            raise ValueError("a run cap has a MemoryMax")
        if self.high_mib is not None:
            if self.kind != "run":
                raise ValueError("only a run cap keeps a MemoryHigh")
            if self.high_mib >= self.max_mib:
                raise ValueError(f"a cap's high_mib ({self.high_mib}) is below its "
                                 f"max_mib ({self.max_mib})")
        if self.line and (self.kind != "run" or self.high_mib is None):
            raise ValueError("only a run cap with a high_mib declares a line")


@dataclass(frozen=True)
class Described:
    """A Moxi scope's Description, read by `described`: the waiter its last field names
    (`waiter`, the `<pid>:<ticks>` as written, which may be malformed; None when it names
    none), and whether it declares a line (`line`)."""

    waiter: str | None
    line: bool


def described(words: str) -> Described | None:
    """A scope's Description read by its fields, or None when it doesn't start with
    `moxi cap; ` (`CAP_WORDS`), so is not one `capped_argv` wrote.

    The fields follow `moxi cap; `, joined by `; `. A last field `waiter <pid>:<ticks>`
    names the waiter; a `line` field (`LINE_FIELD`) declares the line; any other field,
    `no waiter` among them, is ignored. `capped_argv` writes the waiter field, when there
    is one, last, and any other field before it, so a Description that starts with
    `moxi cap; waiter ` has no other field."""
    if not words.startswith(CAP_WORDS):
        return None
    fields = [part.strip() for part in words[len(CAP_WORDS):].split(";")]
    waiter = None
    if fields[-1] == "waiter" or fields[-1].startswith("waiter "):
        waiter = fields.pop()[len("waiter"):].strip()
    return Described(waiter=waiter, line=LINE_FIELD in fields)


def _unit_kind(unit: str) -> str:
    """The kind of cap a unit named `unit` holds, read from its name: `run` for
    `moxi-<a RUN_NAMES name>-...`, else `job`."""
    return "run" if re.match(rf"moxi-({'|'.join(RUN_NAMES)})-", unit) else "job"


def slice_name(group: str) -> str:
    """The slice a cap of `group` starts in: `moxi-<group>.slice`."""
    return f"{_SLICE_ROOT}-{group}.slice"


# -- the host --------------------------------------------------------------------------

# Runs a command and returns its exit code and stdout; tests replace it.
Output = Callable[[Sequence[str]], tuple[int, str]]


def _output(env: Mapping[str, str]) -> Output:
    def output(argv: Sequence[str]) -> tuple[int, str]:
        try:
            done = subprocess.run(list(argv), env=dict(env), capture_output=True,
                                  text=True, timeout=30)
        except (OSError, subprocess.SubprocessError):
            return 127, ""
        return done.returncode, done.stdout
    return output


@dataclass(frozen=True)
class Host:
    """What the systemd in use understands."""

    client: int                 # the systemd-run client's version
    manager: int                # the user manager's version
    line_figures: bool          # the user manager's memory.stat has the four U lines

    @property
    def expands(self) -> bool:
        """Whether `--expand-environment=no` is understood (client 254 or later)."""
        return self.client >= 254

    @property
    def oom_policy(self) -> bool:
        """Whether a scope takes `OOMPolicy=` (manager 253 or later)."""
        return self.manager >= 253

    @property
    def memory_peak(self) -> bool:
        """Whether the manager reports a unit's `MemoryPeak` (255 or later)."""
        return self.manager >= 255


@dataclass
class System:
    """The calls a plan makes to the machine; tests replace them."""

    env: Mapping[str, str]
    platform: str = sys.platform
    output: Output | None = None
    which: Callable[[str], str | None] | None = None
    cgroup_root: Path = CGROUP_ROOT
    proc_cgroup: Path = PROC_CGROUP

    def __post_init__(self) -> None:
        if self.output is None:
            self.output = _output(self.env)
        if self.which is None:
            path = self.env.get("PATH")
            self.which = lambda name: shutil.which(name, path=path)

    def systemctl(self, *args: str) -> tuple[int, str]:
        return self.output(["systemctl", "--user", *args])

    def cgroup_dir(self, control_group: str) -> Path:
        """The directory of a cgroup systemd names by its path (`/user.slice/...`)."""
        return self.cgroup_root / control_group.strip().lstrip("/")


def _system(env: Mapping[str, str] | None) -> System:
    return System(env=os.environ if env is None else env)


def read_stat(path: Path) -> dict[str, int]:
    """A `memory.stat` (or `memory.events`) file's lines as numbers; OSError when it
    can't be read."""
    stat = {}
    for line in path.read_text().splitlines():
        key, _, value = line.partition(" ")
        if value.strip().isdigit():
            stat[key] = int(value)
    return stat


def unreclaimable(stat: Mapping[str, int]) -> int | None:
    """U: `anon + shmem + kernel - slab_reclaimable`, never below 0; None when a line is
    missing."""
    if not all(key in stat for key in U_KEYS):
        return None
    return max(0, stat["anon"] + stat["shmem"] + stat["kernel"] - stat["slab_reclaimable"])


def find_host(system: System) -> Host | str:
    """The host's systemd, or the reason no scope is made there: not Linux; no
    `systemd-run` or `systemctl` on PATH; no user manager answers; a version that can't
    be read; or a user manager whose cgroup doesn't delegate the memory controller."""
    if not system.platform.startswith("linux"):
        return "not Linux"
    if not (system.which("systemd-run") and system.which("systemctl")):
        return "no systemd-run"
    code, said = system.systemctl("show", "--property=Version", "--value")
    if code != 0:
        return "no systemd user manager"
    manager = re.match(r"\s*(\d+)", said)
    code, said = system.output(["systemd-run", "--version"])
    first = said.splitlines()[0] if code == 0 and said.strip() else ""
    client = re.match(r"systemd (\d+)", first)
    if not (manager and client):
        return "systemd version unreadable"
    code, group = system.systemctl("show", "--property=ControlGroup", "--value")
    manager_dir = system.cgroup_dir(group) if code == 0 and group.strip() else None
    try:
        delegated = (manager_dir is not None and "memory" in
                     (manager_dir / "cgroup.subtree_control").read_text().split())
    except OSError:
        delegated = False
    if not delegated:
        return "the user manager has no memory controller"
    try:
        line_figures = all(key in read_stat(manager_dir / "memory.stat") for key in U_KEYS)
    except OSError:
        line_figures = False
    return Host(client=int(client.group(1)), manager=int(manager.group(1)),
                line_figures=line_figures)


# -- the plan --------------------------------------------------------------------------

@dataclass(frozen=True)
class CapPlan:
    """How a cap is made here: `backend` is `scope`, `job` or `watch`, or None where no
    backend makes this kind of cap; `why` says why, naming each backend passed over.
    A scope plan carries its unit's name, its slice and the host's systemd."""

    cap: Cap
    backend: str | None
    why: str
    unit: str = ""
    slice_name: str = ""
    host: Host | None = None

    @property
    def measure(self) -> str:
        """What the backend counts, as the doctor names it."""
        return MEASURES.get(self.backend or "", "nothing: no backend")

    def refuse(self) -> None:
        """Raise `CapError` when no backend makes this cap here."""
        if self.backend is None:
            raise CapError(f"no memory cap can be made here: {self.why}")


def cap_plan(cap: Cap, env: Mapping[str, str] | None = None, *,
             system: System | None = None) -> CapPlan:
    """Which backend makes `cap` on this machine, and why; starts nothing.

    A scope's unit is `moxi-<name>-<12 hex>.scope`, or `moxi-<kind>-<name>-<12 hex>.scope`
    where the name alone would read as the other kind (`_unit_kind`), so `capped_here`
    inside reads the cap's own kind. `env` is the environment the host is read with
    (None: this process's); `system` replaces the machine's calls (tests)."""
    if not isinstance(cap, Cap):
        raise TypeError(f"cap is a Cap, not {cap!r}")
    system = system or _system(env)
    host = find_host(system)
    if isinstance(host, Host):
        middle = cap.name if _unit_kind(f"moxi-{cap.name}-") == cap.kind else (
            f"{cap.kind}-{cap.name}")
        return CapPlan(cap, "scope", "a systemd user manager that delegates memory",
                       unit=f"moxi-{middle}-{secrets.token_hex(6)}.scope",
                       slice_name=slice_name(cap.group), host=host)
    if system.platform == "win32":
        return CapPlan(cap, "job", "Windows: a job object")
    if cap.kind == "job":
        return CapPlan(cap, None, f"no job-scope backend (no scope: {host}; not Windows)")
    return CapPlan(cap, "watch", f"no scope ({host}) and not Windows: a watch")


def capped_argv(plan: CapPlan, argv: Sequence[str | os.PathLike], *,
                started_fd: int | None = None, python: str | None = None) -> list[str]:
    """The command line that runs `argv` under `plan`'s cap, for a `scope` or `watch`
    plan; the command keeps its pid through each exec.

    A scope: `systemd-run --user --scope` with the cap's properties, then the binder,
    then `argv`; a run's scope where the user manager takes no `OOMPolicy=` (below 253)
    has the binder set its `memory.oom.group`, so the kernel's kill there ends the whole
    run, as `OOMPolicy=kill` does; where that write fails the binder runs nothing and
    exits `NOT_WHOLE` with the reason. A watch: `python -P -m moxi.capwatch`, which starts
    the watch and execs `argv`. Either writes one byte to `started_fd`, when given, just
    before `argv` runs, so a caller can tell a cap that failed from a command that did.
    The waiter, with
    `cap.waiter`, is this process. A `job` plan is started by `run` or `spawn`, and has
    no command line: ValueError. A plan with no backend raises `CapError`.
    """
    from . import _bind
    from .paths import python as env_python

    plan.refuse()
    command = [os.fspath(part) for part in argv]
    if not command:
        raise ValueError("argv is empty")
    python = python or str(env_python())
    started = "-" if started_fd is None else str(started_fd)
    cap = plan.cap
    if plan.backend == "watch":
        waiter = "-"
        if cap.waiter:
            from .proc import identity

            me = identity(_own_pid())
            waiter = f"{me.pid}:{me.started!r}" if me is not None else "-"
        return [python, "-P", "-m", "moxi.capwatch", started, waiter, str(cap.max_mib),
                "--", *command]
    if plan.backend != "scope":
        raise ValueError(f"a {plan.backend} cap has no command line: run or spawn starts it")
    host = plan.host
    waiter_pid = _own_pid()
    ticks = _bind.start_ticks(waiter_pid) if cap.waiter else None
    if cap.waiter and ticks is None:
        raise CapError("this process's start time can't be read, so no scope can be "
                       "bound to it")
    fields = [LINE_FIELD] if cap.line and host.line_figures else []
    fields.append(f"waiter {waiter_pid}:{ticks}" if cap.waiter else "no waiter")
    description = CAP_WORDS + "; ".join(fields)
    out = ["systemd-run", "--user", "--scope", "--quiet"]
    if host.expands:
        out.append("--expand-environment=no")
    out += [f"--unit={plan.unit}", f"--slice={plan.slice_name}",
            f"--description={description}"]
    if cap.max_mib is not None:
        out += ["-p", f"MemoryMax={cap.max_mib}M"]
    if cap.high_mib is not None and host.line_figures:
        out += ["-p", f"MemoryHigh={cap.high_mib}M"]
    out += ["-p", f"MemorySwapMax={cap.swap_max_mib}M"]
    if host.oom_policy:
        out += ["-p", f"OOMPolicy={'kill' if cap.kind == 'run' else 'continue'}"]
    waiter = [str(waiter_pid), ticks] if cap.waiter else ["-", "-"]
    whole = "1" if cap.kind == "run" and not host.oom_policy else "-"
    return [*out, "--", python, "-I", "-c", _bind.BIND, started, *waiter, plan.unit, whole,
            "--", *command]


# -- the tests group's figure ----------------------------------------------------------

def set_group_figure(plan: CapPlan, policy: Policy, system: System | None = None) -> None:
    """Before a scope starts in the `tests` group, give the group's slice the figure
    `memory_cap.tests_max_mib` sets, where it reads another: a runtime property, written
    nowhere under the user's config, which a reboot clears and the next start sets again.
    0 sets none. `CapError` when it can't be set."""
    if plan.backend != "scope" or plan.cap.group != "tests" or policy.tests_max_mib <= 0:
        return
    system = system or _system(None)
    want = policy.tests_max_mib * MIB
    code, said = system.systemctl("show", "--property=MemoryMax", "--value",
                                  plan.slice_name)
    if code == 0 and said.strip() == str(want):
        return
    code, _ = system.systemctl("set-property", "--runtime", plan.slice_name,
                               f"MemoryMax={policy.tests_max_mib}M")
    if code != 0:
        raise CapError(f"the tests group's MemoryMax ({policy.tests_max_mib} MiB, "
                       f"memory_cap.tests_max_mib) could not be set on {plan.slice_name}: "
                       f"systemctl exited {code}")


# -- what caps this process ------------------------------------------------------------

@dataclass(frozen=True)
class HeldCap:
    """A cap that can end this process: `backend` is `scope` (any cgroup with a
    `memory.max`), `job` (a Windows job memory limit) or `watch`; `kind` is `run` or
    `job`; `where` names it (a cgroup path, the job, the watcher); `unit` is the cgroup's
    own name and `group` the Moxi group whose slice holds it, if any. Figures in MiB.
    `above` is the next cap further up, if any."""

    backend: str
    kind: str
    where: str
    max_mib: int
    unit: str = ""
    group: str | None = None
    swap_max_mib: int | None = None
    high_mib: int | None = None
    above: HeldCap | None = field(default=None, repr=False)


def capped_here(env: Mapping[str, str] | None = None, *,
                system: System | None = None) -> HeldCap | None:
    """The nearest cap that can end this process, or None.

    Only what ends a process counts: on Linux a `memory.max` other than `max` on this
    process's cgroup or an ancestor (a `memory.high` alone throttles and ends nothing);
    on Windows a job or process memory limit on the job this process is in (a cap's job
    found through `MOXI_CAP_JOB` or named for this process or an ancestor reads as the
    cap's kind); anywhere, a
    `MOXI_CAP_WATCH` marker whose watcher lives with its start time and whose root is
    this process or an ancestor with its start time. The watch, a run's own, is nearest.
    A cgroup's kind is read from its unit's name (`RUN_NAMES`); any other is a job scope.
    """
    system = system or _system(env)
    found = _cgroup_caps(system) if system.platform.startswith("linux") else None
    if system.platform == "win32":
        found = _job_cap(system.env)
    watch = _watch_cap(system.env, above=found)
    return watch or found


def _cgroup_caps(system: System) -> HeldCap | None:
    try:
        lines = system.proc_cgroup.read_text().splitlines()
    except OSError:
        return None
    path = next((line[3:].strip() for line in lines if line.startswith("0::")), None)
    if path is None:
        return None
    here = system.cgroup_dir(path)
    chain = []
    while here != system.cgroup_root and system.cgroup_root in here.parents:
        top = _figure(here / "memory.max")
        if top is not None:
            chain.append(here)
        here = here.parent
    held = None
    for place in reversed(chain):
        unit = place.name
        kind = _unit_kind(unit)
        parent = place.parent.name
        prefix = f"{_SLICE_ROOT}-"
        group = parent[len(prefix):-len(".slice")] if (
            parent.startswith(prefix) and parent.endswith(".slice")) else None
        held = HeldCap("scope", kind, "/" + place.relative_to(system.cgroup_root).as_posix(),
                       _figure(place / "memory.max") // MIB, unit=unit,
                       group=group if group in GROUPS else None,
                       swap_max_mib=_mib(place / "memory.swap.max"),
                       high_mib=_mib(place / "memory.high"), above=held)
    return held


def _figure(path: Path) -> int | None:
    """A cgroup file holding one number of bytes; None where it is missing or `max`."""
    try:
        text = path.read_text().strip()
    except OSError:
        return None
    return int(text) if text.isdigit() else None


def _mib(path: Path) -> int | None:
    value = _figure(path)
    return None if value is None else value // MIB


def _job_cap(env: Mapping[str, str]) -> HeldCap | None:
    from . import _win
    from .proc import _windows_parents

    parents = _windows_parents() or {}
    ancestors, pid = [], os.getpid()
    while len(ancestors) < 64 and parents.get(pid) and parents[pid] not in ancestors:
        pid = parents[pid]
        ancestors.append(pid)
    try:
        found = _win.cap_job_limit(ancestors, env.get(CAP_JOB_ENV))
    except OSError:
        return None
    if found is None:
        return None
    kind, limit = found
    where = "the job this process is in" if not kind else "a memory cap's job"
    return HeldCap("job", kind or "job", where, limit // MIB)


def _watch_cap(env: Mapping[str, str], above: HeldCap | None) -> HeldCap | None:
    from .proc import ProcId, alive, parent

    parts = env.get(CAP_WATCH_ENV, "").split(":")
    if len(parts) != 5:
        return None
    try:
        watcher = ProcId(int(parts[0]), float(parts[1]))
        root = ProcId(int(parts[2]), float(parts[3]))
        max_mib = int(parts[4])
    except ValueError:
        return None
    if not (alive(watcher) and alive(root)):
        return None
    pid, seen = os.getpid(), set()
    while pid and pid not in seen and pid != root.pid:
        seen.add(pid)
        pid = parent(pid)
    if pid != root.pid:
        return None
    return HeldCap("watch", "run", f"watch {watcher.pid}", max_mib, above=above)


# -- the figure to suggest -------------------------------------------------------------

#: A session's suggested MemoryMax is this part of the machine's memory,
SUGGESTED_PART = 6
#: at least this much, in MiB,
SUGGESTED_LEAST_MIB = 4096
#: and it and its swap figure, half of it, are each rounded up to a multiple of this.
SUGGESTED_STEP_MIB = 512
MEMINFO = Path("/proc/meminfo")


@dataclass(frozen=True)
class SuggestedCap:
    """The memory limit to suggest for one agent session on this machine: `max_mib` and
    `swap_max_mib`, both None where no job cap can be made here, with `why` saying so
    (a `CapPlan`'s `why`); `total_mib` is the machine's memory the figures come from."""

    max_mib: int | None
    swap_max_mib: int | None
    total_mib: int
    why: str = ""


def _up(figure: int) -> int:
    return -(-figure // SUGGESTED_STEP_MIB) * SUGGESTED_STEP_MIB


def suggested_cap(env: Mapping[str, str] | None = None, *, total_mib: int | None = None,
                  system: System | None = None) -> SuggestedCap:
    """The figures to suggest for one session's memory limit on this machine: a sixth of
    its memory, at least `SUGGESTED_LEAST_MIB`, rounded up to the next
    `SUGGESTED_STEP_MIB`, and half of that for swap, rounded up the same way. Every
    caller that suggests a figure calls this, so they agree. Where no job cap can be
    made (`cap_plan` of a job cap finds no backend) it suggests nothing and says why.

    `total_mib` is the machine's memory (None: read here, `MemTotal` on Linux, else the
    system's physical memory; OSError when it can't be read). `env` and `system` are
    `cap_plan`'s."""
    system = system or _system(env)
    if total_mib is None:
        total_mib = _total_mib(system)
    plan = cap_plan(Cap(None, kind="job", group="jobs", name="job"), system=system)
    if plan.backend is None:
        return SuggestedCap(None, None, total_mib, plan.why)
    max_mib = _up(max(-(-total_mib // SUGGESTED_PART), SUGGESTED_LEAST_MIB))
    return SuggestedCap(max_mib, _up(max_mib // 2), total_mib)


def _total_mib(system: System, meminfo: Path = MEMINFO) -> int:
    if system.platform.startswith("linux"):
        for line in meminfo.read_text().splitlines():
            key, _, value = line.partition(":")
            if key == "MemTotal":
                return int(value.split()[0]) // 1024
        raise OSError(f"{meminfo} has no MemTotal line")
    import psutil

    return psutil.virtual_memory().total // MIB


# -- the policy ------------------------------------------------------------------------

@dataclass(frozen=True)
class Policy:
    """The core's `memory_cap.*` and `memory_gate.*` settings as one read: which caps
    are on, the figures that are settings, whether every run must be capped, and the
    memory gate's figures (`reserve_mib` 0: the gate is off)."""

    required: bool = False
    tests: bool = False
    static_max_mib: int = 0
    dev_scopes: bool = False
    checks: bool = False
    tests_max_mib: int = 0
    reserve_mib: int = 0
    psi_some_avg60_max: float = 0.0
    job_need_mib: int = 0

    def on(self) -> list[str]:
        """The keys whose caps are on, by name."""
        return [key for key in POLICY_KEYS if key != "memory_cap.required"
                and getattr(self, key.removeprefix("memory_cap."))]


def cap_policy(env: Mapping[str, str] | None = None) -> Policy:
    """The `memory_cap.*` and `memory_gate.*` keys read from the core's config file now,
    so a change shows at the next call. A cap figure below 0 raises
    `moxi.config.ConfigError`, as a file that can't be read does. Gate figures are
    validated when the gate reads them, so a bad gate figure cannot stop a capped run."""
    return _read_policy(env, validate_gate=False)


def _gate_policy(env: Mapping[str, str] | None = None) -> Policy:
    """The core's cap and gate settings, with both sets of figures validated."""
    return _read_policy(env, validate_gate=True)


def _read_policy(env: Mapping[str, str] | None, *, validate_gate: bool) -> Policy:
    from . import config

    settings = config.load("moxi", config._core_schema(), env=env)
    values = {}
    for key in (*POLICY_KEYS, *GATE_KEYS):
        value = settings[key]
        if (key in POLICY_KEYS or validate_gate) and not isinstance(value, bool) and value < 0:
            fix = "set it to 0 or more MiB" if key.endswith("_mib") else "set it to 0 or more"
            raise config.ConfigError(settings.file, key, f"is {value}, below 0", fix)
        values[key.partition(".")[2]] = value
    return Policy(**values)


# -- the doctor ------------------------------------------------------------------------

def doctor_rows(*, fix: bool = False, env: Mapping[str, str] | None = None,
                system: System | None = None) -> list:
    """The doctor's memory cap rows: the backend this machine gets and its measure,
    `required` and which caps are on; on the scope backend the `tests` group's figure and
    use, and each Moxi scope whose waiter is gone (ended, with `fix`)."""
    from . import _reap, config
    from .doctor import Row

    system = system or _system(env)
    try:
        policy = cap_policy(env)
    except config.ConfigError as exc:
        return [Row("moxi", "memory cap", "fail", exc.problem if exc.key else str(exc),
                    exc.fix, problem="Moxi could not use its memory cap settings")]
    run_plan = cap_plan(Cap(64), system=system)
    job_plan = cap_plan(Cap(None, kind="job", group="jobs", name="job"), system=system)
    on = ", ".join(policy.on()) or "none"
    detail = (f"{run_plan.backend} ({run_plan.measure}); required "
              f"{'on' if policy.required else 'off'}; caps on: {on}")
    rows = []
    if job_plan.backend is None:
        detail += f"; {job_plan.why}"
        if policy.required:
            rows.append(Row("moxi", "memory cap", "warn",
                            detail + ": with memory_cap.required on, every queue job, "
                            "session and pane start is refused",
                            problem="The required memory cap is unavailable, so jobs, sessions and panes cannot start"))
    if not rows:
        rows.append(Row("moxi", "memory cap", "ok", detail))
    if run_plan.backend != "scope":
        return rows
    rows.append(_group_row(policy, system))
    rows.append(_reap.doctor_row(system, fix=fix))
    return rows


def _group_row(policy: Policy, system: System):
    from .doctor import Row

    name = slice_name("tests")
    code, said = system.systemctl("show", "--property=MemoryMax,ControlGroup", name)
    shown = dict(line.partition("=")[::2] for line in said.splitlines() if line) \
        if code == 0 else {}
    figure = shown.get("MemoryMax", "")
    now = "none" if figure in ("", "infinity") else (
        f"{int(figure) // MIB} MiB" if figure.isdigit() else figure)
    use = ""
    group = shown.get("ControlGroup", "").strip()
    if group:
        try:
            stat = read_stat(system.cgroup_dir(group) / "memory.stat")
        except OSError:
            stat = {}
        held = unreclaimable(stat)
        swap = _figure(system.cgroup_dir(group) / "memory.swap.current") or 0
        if held is not None:
            use = f", use {(held + swap) // MIB} MiB"
    want = policy.tests_max_mib
    setting = f"{want} MiB" if want else "0 (none)"
    detail = f"{name}: memory_cap.tests_max_mib {setting}, the slice reads {now}{use}"
    if want and now != f"{want} MiB":
        detail += "; the next test run's start sets it"
    return Row("moxi", "memory cap tests group", "ok", detail)


__all__ = ["BACKENDS", "CAP_JOB_ENV", "CAP_WATCH_ENV", "Cap", "CapError", "CapPlan", "GATE_KEYS",
           "GROUPS", "HeldCap", "Host", "KINDS", "Policy", "SuggestedCap", "System", "cap_plan",
           "cap_policy", "capped_argv", "capped_here", "doctor_rows", "find_host",
           "set_group_figure", "slice_name", "suggested_cap"]
