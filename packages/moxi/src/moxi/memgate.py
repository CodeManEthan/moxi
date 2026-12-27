"""The memory gate: whether a queue launch may start now.

A launch starts only when the memory available now, less the room every running Moxi
scope may still take (`kept`), less the launch's own need, leaves the reserve, and
memory pressure is at or under its figure:

    kept   = sum over check groups of each group's room
           + sum over the other live moxi-*.scope units of max(0, bound - use now)
    admit  when available - kept - need >= memory_gate.reserve_mib
           and pressure (some avg60) <= memory_gate.psi_some_avg60_max

A scope's `bound` is the lowest of its MemoryMax (for a job scope with none,
`memory_gate.job_need_mib`); its MemoryHigh, where its Description declares a line
(`moxi._cap.Cap.line`) and its `memory.high` is set; and the peak its owner expects of
it, where the caller passes one (`expect_mib`, by unit name). A scope that declares a
line has its run ended once its use holds past the line, just under that MemoryHigh,
so it counts up to its MemoryHigh. The Descriptions are read in one `systemctl --user
show` call; where that call fails, or `memory.high` reads `max`, no line counts.

The caller names the job scopes of its running short moxi commands (`commands`: unit
to verb, one of `VERBS`). A `finish` or `merge-target` command's scope counts no room:
whatever it runs stays under its own MemoryMax, the pressure line and the reserve. A
`check` command's scope counts no room when its check's run has a scope of its own.

A check is counted by the check line's expected peak for it, read through `expect_tags`:
a reader, called with no arguments, that gives each running check's run tag
(`MOXI_RUN_TAG`, `moxi.proc.RUN_TAG_ENV`) to its expected peak in MiB, or None. A
scope's tag is the `MOXI_RUN_TAG` of the lowest-numbered process in its `cgroup.procs`
that carries one (`Machine.process_env`). Only run scopes and `check` command scopes are
read for a tag. The run scopes whose tag has an expected peak E form that check's
group, counted once as

    min(sum of each scope's room by its own bound, max(0, E - sum of their use))

A `check` command's scope with that tag counts nothing while the group has a run
scope; with none, the check runs in that scope, and the scope is its group. A scope the
gate can't match to an expected peak (no reader, a reader that raises or gives None, no
tag read, a tag the reader doesn't name) counts by its own bound, as above. The gate
calls the reader at most once a reading, and only when it counts scopes and one of
them is a run scope or a `check` command's scope.

Each scope's use is U (`anon + shmem + kernel - slab_reclaimable`) plus
`memory.swap.current`; page cache is never counted. On Linux the gate reads
`MemAvailable` (`/proc/meminfo`), the pressure file `/proc/pressure/memory` when its
figure is above 0, and each live scope's cgroup under the user manager's `moxi.slice`.
Elsewhere it reads the available physical memory only: no pressure file, no scopes to
sum, no reader called.

`admit(need_mib)` decides one launch. An admission that takes room (`need_mib` not None)
holds the gate's lock, a record in the core's state directory (`LEASE_FILE`), until the
first of: the scope it names (`unit`) shows in the cgroup tree, its launch fails
(`release`), or `RELEASE_S` pass. A launch that finds the lock held waits for it, up to
its `wait_s`, then is held with the reason. So two launches never count the same room:
the second reads once the first's scope counts in `kept`, or once its start has had
`RELEASE_S` to show in the available memory. `need_mib=None` is a launch that takes none
of the gate's room (a short moxi command, which the check line or its own job scope
bounds): only the pressure line holds it, it takes no lock, and it counts no scopes.

With `memory_gate.reserve_mib` 0 (as shipped) the gate is off: `admit` admits every
launch and reads nothing. A gate that is on and can't read the memory holds the launch
and says why. Each decision is kept as the gate's last reading, which the doctor shows
(`doctor_rows`).
"""

from __future__ import annotations

import json
import os
import secrets
import sys
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path

from . import _cap, times

#: Seconds an admission holds the gate's lock when its scope never shows: half the
#: run queue's one-minute tick, so a launch that shows no scope frees it before the
#: next tick.
RELEASE_S = 30.0
#: Seconds between two looks at a held lock while a launch waits for it.
POLL_S = 0.5
#: The gate's lock and last reading, in the core's state directory.
LEASE_FILE = "memgate.json"
#: The reasons an `Admission` gives: `off` (the gate is off), `room` (admitted),
#: `memory`, `pressure`, `unread` (a reading failed) and `lock` (held behind another
#: launch's admission).
REASONS = ("lock", "memory", "off", "pressure", "room", "unread")
#: The verbs of the short moxi commands whose scopes a caller names (`commands`).
VERBS = ("check", "finish", "merge-target")

MEMINFO = Path("/proc/meminfo")
PRESSURE = Path("/proc/pressure/memory")


# -- what the gate reads -----------------------------------------------------------------

def _process_env(pid: int) -> Mapping[str, str] | None:
    from .proc import process_env

    return process_env(pid)


@dataclass
class Machine:
    """Where the gate reads, and its clock; tests replace each."""

    system: _cap.System
    meminfo: Path = MEMINFO
    pressure: Path = PRESSURE
    available: Callable[[], int] | None = None
    process_env: Callable[[int], Mapping[str, str] | None] = _process_env
    now: Callable[[], float] = time.time
    sleeper: Callable[[float], None] = time.sleep

    @property
    def linux(self) -> bool:
        return self.system.platform.startswith("linux")


#: Gives each running check's run tag to its expected peak in MiB, or None.
PeakReader = Callable[[], Mapping[str, int] | None]


def _machine(env: Mapping[str, str] | None) -> Machine:
    return Machine(system=_cap.System(env=os.environ if env is None else env))


@dataclass(frozen=True)
class Room:
    """One live Moxi scope as the gate counts it: its unit, its kind (`run` or `job`), the
    bound it is counted up to (`expected_mib`), what it uses now, in MiB (`use_mib` None
    when its figures can't be read, so it counts from 0), and the room it may still take.
    A scope in a check's group carries the check's run tag (`run_tag`) and expected peak
    (`peak_mib`); its group's room is counted once (`kept_mib`)."""

    unit: str
    kind: str
    expected_mib: int
    use_mib: int | None
    run_tag: str | None = None
    peak_mib: int | None = None

    @property
    def room_mib(self) -> int:
        return max(0, self.expected_mib - (self.use_mib or 0))


def kept_mib(rooms: Iterable[Room]) -> int:
    """The room every scope in `rooms` may still take: each check's group once, by the
    lower of its scopes' rooms and its expected peak less their use, and every other
    scope by its own room."""
    kept = 0
    groups: dict[str, list[Room]] = {}
    for one in rooms:
        if one.run_tag is None or one.peak_mib is None:
            kept += one.room_mib
        else:
            groups.setdefault(one.run_tag, []).append(one)
    for group in groups.values():
        use = sum(one.use_mib or 0 for one in group)
        kept += min(sum(one.room_mib for one in group), max(0, group[0].peak_mib - use))
    return kept


def scopes(machine: Machine, policy: _cap.Policy,
           expect_mib: Mapping[str, int] | None = None, *,
           commands: Mapping[str, str] | None = None,
           expect_tags: PeakReader | None = None) -> list[Room]:
    """Every live `moxi-*.scope` in the user manager's Moxi slices, with its bound and
    use, read from its cgroup and Description, and grouped by check (module doc). None
    off Linux or where no user manager answers."""
    if not machine.linux:
        return []
    places = _places(machine)
    if not places:
        return []
    commands = commands or {}
    expect_mib = expect_mib or {}
    lined = _lined(machine, places)
    tagged = [place for place in places
              if _cap._unit_kind(place.name) == "run" or commands.get(place.name) == "check"]
    peaks = _peaks(expect_tags) if tagged else None
    tags = {}
    if peaks:
        for place in tagged:
            tag = _run_tag(machine, place)
            if tag in peaks:
                tags[place.name] = tag
    run_tags = {tags[place.name] for place in tagged
                if place.name in tags and _cap._unit_kind(place.name) == "run"}
    out = []
    for place in places:
        room = _room(place, policy, expect_mib, lined=place.name in lined)
        verb, tag = commands.get(place.name), tags.get(place.name)
        if verb in ("finish", "merge-target") or (verb == "check" and tag in run_tags):
            room = replace(room, expected_mib=0)
        elif tag is not None:
            room = replace(room, run_tag=tag, peak_mib=peaks[tag])
        out.append(room)
    return out


def _places(machine: Machine) -> list[Path]:
    code, group = machine.system.systemctl("show", "--property=ControlGroup", "--value")
    if code != 0 or not group.strip():
        return []
    top = machine.system.cgroup_dir(group) / f"{_cap._SLICE_ROOT}.slice"
    try:
        slices = sorted(top.glob(f"{_cap._SLICE_ROOT}-*.slice"))
        return [place for slice_dir in slices
                for place in sorted(slice_dir.glob("moxi-*.scope"))]
    except OSError:
        return []


def _lined(machine: Machine, places: list[Path]) -> set[str]:
    """The units among `places` whose Description declares a line and whose
    `memory.high` is set, read in one `systemctl --user show` call; none when it fails."""
    high = [place.name for place in places if _cap._figure(place / "memory.high") is not None]
    if not high:
        return set()
    code, said = machine.system.systemctl("show", "--property=Id,Description", *high)
    if code != 0:
        return set()
    out = set()
    for block in said.split("\n\n"):
        shown = dict(line.partition("=")[::2] for line in block.splitlines() if line)
        read = _cap.described(shown.get("Description", ""))
        if read is not None and read.line and shown.get("Id") in high:
            out.add(shown["Id"])
    return out


def _peaks(expect_tags: PeakReader | None) -> dict[str, int] | None:
    """The reader's answer, run tag to expected peak in MiB, leaving out a figure that is
    not a whole number of MiB; None with no reader, or one that raises or gives None."""
    if expect_tags is None:
        return None
    try:
        found = expect_tags()
    except Exception:
        return None
    if not isinstance(found, Mapping):
        return None
    return {tag: mib for tag, mib in found.items()
            if isinstance(tag, str) and tag and isinstance(mib, int)
            and not isinstance(mib, bool) and mib >= 0}


def _run_tag(machine: Machine, place: Path) -> str | None:
    """The `MOXI_RUN_TAG` of the lowest-numbered process in the scope's `cgroup.procs`
    that carries one; None when none does, or no process's environment can be read."""
    from .proc import RUN_TAG_ENV

    try:
        pids = sorted(int(word) for word in (place / "cgroup.procs").read_text().split()
                      if word.isdigit())
    except OSError:
        return None
    for pid in pids:
        env = machine.process_env(pid)
        if env and env.get(RUN_TAG_ENV):
            return env[RUN_TAG_ENV]
    return None


def _room(place: Path, policy: _cap.Policy, expect_mib: Mapping[str, int], *,
          lined: bool) -> Room:
    unit, kind = place.name, _cap._unit_kind(place.name)
    top = _cap._mib(place / "memory.max")
    if top is not None:
        bound = top
    else:
        bound = policy.job_need_mib if kind == "job" else 0
    high = _cap._mib(place / "memory.high") if lined else None
    if high is not None:
        bound = min(bound, high)
    if unit in expect_mib:
        bound = min(bound, expect_mib[unit])
    try:
        held = _cap.unreclaimable(_cap.read_stat(place / "memory.stat"))
    except OSError:
        held = None
    use = None
    if held is not None:
        use = (held + (_cap._figure(place / "memory.swap.current") or 0)) // _cap.MIB
    return Room(unit, kind, bound, use)


def available_mib(machine: Machine) -> int:
    """The memory available now, in MiB: `MemAvailable` on Linux, else the system's
    available physical memory. OSError when it can't be read."""
    if machine.available is not None:
        return machine.available()
    if machine.linux:
        for line in machine.meminfo.read_text().splitlines():
            key, _, value = line.partition(":")
            if key == "MemAvailable":
                return int(value.split()[0]) // 1024
        raise OSError(f"{machine.meminfo} has no MemAvailable line")
    import psutil

    return psutil.virtual_memory().available // _cap.MIB


def pressure(machine: Machine) -> float:
    """Memory pressure now, `some avg60` (a percent). OSError when it can't be read."""
    for line in machine.pressure.read_text().splitlines():
        words = line.split()
        if words and words[0] == "some":
            for word in words[1:]:
                key, _, value = word.partition("=")
                if key == "avg60":
                    return float(value)
    raise OSError(f"{machine.pressure} has no some avg60 figure")


# -- the decision ------------------------------------------------------------------------

@dataclass(frozen=True)
class Admission:
    """One launch's answer: whether it may start (`admitted`), why (`reason`, one of
    `REASONS`), and the line that says so (`words`), with the figures read, in MiB. While
    an admission that took room holds the gate's lock, `lease` is its id."""

    admitted: bool
    reason: str
    words: str
    available_mib: int | None = None
    kept_mib: int | None = None
    need_mib: int | None = None
    reserve_mib: int | None = None
    pressure: float | None = None
    rooms: tuple[Room, ...] = field(default=(), repr=False)
    lease: str | None = None


def admit(need_mib: int | None, *, unit: str = "", wait_s: float = RELEASE_S,
          expect_mib: Mapping[str, int] | None = None,
          commands: Mapping[str, str] | None = None,
          expect_tags: PeakReader | None = None,
          env: Mapping[str, str] | None = None,
          machine: Machine | None = None) -> Admission:
    """Whether a launch that needs `need_mib` may start now, by the rule above.

    `unit` is the scope the launch will start, when it starts one: its showing frees the
    gate's lock. A launch that finds the lock held waits up to `wait_s` for it. A
    `need_mib` of None takes none of the gate's room: only the pressure line holds it.
    `expect_mib` gives a scope's expected peak by unit name, where its owner knows one;
    `commands` the running short moxi commands' scopes, unit to verb (`VERBS`); and
    `expect_tags` the reader of the running checks' expected peaks by run tag, called
    only when the gate counts a run scope or a `check` command's scope (module doc).
    ValueError for a `commands` verb not in `VERBS`; `moxi.config.ConfigError` when the
    core's settings can't be read."""
    if need_mib is not None and (isinstance(need_mib, bool) or not isinstance(need_mib, int)
                                 or need_mib < 0):
        raise ValueError(f"need_mib is a whole number of MiB, 0 or more, or None, "
                         f"not {need_mib!r}")
    for command_unit, verb in (commands or {}).items():
        if verb not in VERBS:
            raise ValueError(f"a command's verb is one of {', '.join(VERBS)}, not {verb!r} "
                             f"(for {command_unit})")
    policy = _cap._gate_policy(env)
    if policy.reserve_mib <= 0:
        return Admission(admitted=True, reason="off",
                         words="memory gate off (memory_gate.reserve_mib 0)")
    machine = machine or _machine(env)
    path = _lease_path(env)
    deadline = machine.now() + max(0.0, wait_s)
    while True:
        box: list[Admission] = []

        def decide(old: bytes | None, box=box) -> bytes:
            state = _load(old)
            holder = state.get("holder")
            if need_mib is not None and holder and not _freed(holder, machine):
                found = _held_by_lock(holder, machine, policy, need_mib)
            else:
                if need_mib is not None:
                    state.pop("holder", None)
                found = _read(machine, policy, need_mib, expect_mib, commands, expect_tags)
            if found.admitted and need_mib is not None:
                lease = secrets.token_hex(8)
                state["holder"] = {"lease": lease, "unit": unit, "need_mib": need_mib,
                                   "at": machine.now(), "pid": os.getpid()}
                found = _with_lease(found, lease)
            state["last"] = {"at": machine.now(), "admitted": found.admitted,
                             "reason": found.reason, "words": found.words}
            box.append(found)
            return _dump(state)

        from . import files

        files.update(path, decide)
        found = box[0]
        if found.reason != "lock" or machine.now() >= deadline:
            return found
        machine.sleeper(min(POLL_S, max(0.0, deadline - machine.now())))


def release(admission: Admission, *, env: Mapping[str, str] | None = None) -> None:
    """Free the gate's lock an admission holds, because its launch failed. Does nothing
    when it holds none, or no longer holds it."""
    if admission.lease is None:
        return
    from . import files

    def drop(old: bytes | None) -> bytes:
        state = _load(old)
        if (state.get("holder") or {}).get("lease") == admission.lease:
            state.pop("holder")
        return _dump(state)

    files.update(_lease_path(env), drop)


def last_reading(env: Mapping[str, str] | None = None) -> dict | None:
    """The gate's last decision as it kept it (`at`, `admitted`, `reason`, `words`), or
    None when it has made none. Reads only."""
    try:
        state = _load(_lease_path(env).read_bytes())
    except OSError:
        return None
    last = state.get("last")
    return last if isinstance(last, dict) else None


def _read(machine: Machine, policy: _cap.Policy, need_mib: int | None,
          expect_mib: Mapping[str, int] | None, commands: Mapping[str, str] | None,
          expect_tags: PeakReader | None) -> Admission:
    reserve = policy.reserve_mib
    found_pressure = None
    if machine.linux and policy.psi_some_avg60_max > 0:
        try:
            found_pressure = pressure(machine)
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as exc:
            return Admission(admitted=False, reason="unread",
                             words=f"memory: the pressure can't be read ({exc})",
                             need_mib=need_mib, reserve_mib=reserve)
        if (found_pressure is not None
                and found_pressure > policy.psi_some_avg60_max):
            return Admission(admitted=False, reason="pressure",
                             words=f"memory: pressure {found_pressure:g} > "
                                   f"{policy.psi_some_avg60_max:g}",
                             need_mib=need_mib, reserve_mib=reserve,
                             pressure=found_pressure)
    if need_mib is None:
        words = ("memory: pressure under its figure" if found_pressure is not None
                 else "memory: no pressure figure to hold it")
        return Admission(admitted=True, reason="room", words=words, reserve_mib=reserve,
                         pressure=found_pressure)
    try:
        available = available_mib(machine)
    except (OSError, ValueError) as exc:
        return Admission(admitted=False, reason="unread",
                         words=f"memory: the available memory can't be read ({exc})",
                         need_mib=need_mib, reserve_mib=reserve, pressure=found_pressure)
    rooms = tuple(scopes(machine, policy, expect_mib, commands=commands,
                         expect_tags=expect_tags))
    kept = kept_mib(rooms)
    left = available - kept - need_mib
    figures = dict(available_mib=available, kept_mib=kept, need_mib=need_mib,
                   reserve_mib=reserve, pressure=found_pressure, rooms=rooms)
    if left < reserve:
        return Admission(admitted=False, reason="memory",
                         words=f"memory: {available} - {kept} - {need_mib} < {reserve}",
                         **figures)
    return Admission(admitted=True, reason="room",
                     words=f"memory: {available} - {kept} - {need_mib} >= {reserve}",
                     **figures)


def _with_lease(found: Admission, lease: str) -> Admission:
    return replace(found, lease=lease)


def _freed(holder: Mapping, machine: Machine) -> bool:
    """Whether a held lock is free: its time is up, or the scope it named shows."""
    at = holder.get("at")
    age_s = machine.now() - at if isinstance(at, (int, float)) else None
    if age_s is None or age_s < 0 or age_s >= RELEASE_S:
        return True
    unit = holder.get("unit")
    return bool(unit) and _shows(str(unit), machine)


def _shows(unit: str, machine: Machine) -> bool:
    if not machine.linux:
        return False
    code, group = machine.system.systemctl("show", "--property=ControlGroup", "--value")
    if code != 0 or not group.strip():
        return False
    top = machine.system.cgroup_dir(group) / f"{_cap._SLICE_ROOT}.slice"
    try:
        return any(top.glob(f"{_cap._SLICE_ROOT}-*.slice/{unit}"))
    except OSError:
        return False


def _held_by_lock(holder: Mapping, machine: Machine, policy: _cap.Policy,
                  need_mib: int) -> Admission:
    age = max(0.0, machine.now() - float(holder.get("at", 0)))
    named = holder.get("unit") or "a launch that names no scope"
    return Admission(admitted=False, reason="lock",
                     words=f"memory: the gate's lock is held by {named}, admitted "
                           f"{age:.0f} s ago; it frees when that scope shows or "
                           f"{RELEASE_S:.0f} s pass",
                     need_mib=need_mib, reserve_mib=policy.reserve_mib)


def _lease_path(env: Mapping[str, str] | None) -> Path:
    from .paths import core

    return core().state_dir(env) / LEASE_FILE


def _load(data: bytes | None) -> dict:
    try:
        state = json.loads(data) if data else {}
    except ValueError:
        return {}
    return state if isinstance(state, dict) else {}


def _dump(state: Mapping) -> bytes:
    return (json.dumps(state, sort_keys=True) + "\n").encode()


# -- the doctor --------------------------------------------------------------------------

def doctor_rows(present=(), *, env: Mapping[str, str] | None = None,
                machine: Machine | None = None) -> list:
    """The doctor's memory gate rows: the gate's figures and its last reading, and each
    daemon of the `present` modules (`moxi.modules.Found`) that declares a `slice`, with
    the slice, or that this system's supervisor ignores it."""
    from . import config, units
    from .doctor import Row

    machine = machine or _machine(env)
    rows = []
    try:
        policy = _cap._gate_policy(env)
    except config.ConfigError as exc:
        policy = None
        rows.append(Row("moxi", "memory gate", "fail",
                        exc.problem if exc.key else str(exc), exc.fix,
                        problem="Moxi could not use its settings for delaying jobs when memory is low"))
    if policy is not None and policy.reserve_mib <= 0:
        rows.append(Row("moxi", "memory gate", "ok",
                        "off (memory_gate.reserve_mib 0): every queue launch starts as it "
                        "comes"))
    elif policy is not None:
        state = "ok"
        problem = ""
        psi = (f"pressure at most {policy.psi_some_avg60_max:g}"
               if policy.psi_some_avg60_max > 0 else "no pressure figure")
        if machine.linux and policy.psi_some_avg60_max > 0:
            try:
                pressure(machine)
            except FileNotFoundError:
                state = "warn"
                psi = "pressure unavailable on this kernel; the room check stays active"
                problem = "The system gives no memory pressure reading, so Moxi checks only for enough memory"
            except (OSError, ValueError) as exc:
                state = "warn"
                psi = f"pressure can't be read ({exc})"
                problem = "Moxi could not read memory pressure, so it holds jobs that need a reading"
        detail = (f"reserve {policy.reserve_mib} MiB, {psi}, a job's need "
                  f"{policy.job_need_mib} MiB")
        if not machine.linux:
            detail += ("; reads available physical memory only here (no pressure, no "
                       "scopes to sum), so the queue starts at most one launch per tick")
        last = last_reading(env)
        if last:
            when = times.moment(float(last.get("at", 0)), show_seconds=True)
            verdict = "admitted" if last.get("admitted") else "held"
            detail += f"; last reading {when}: {verdict}, {last.get('words', '')}"
        else:
            detail += "; no reading yet"
        rows.append(Row("moxi", "memory gate", state, detail, problem=problem))
    sliced = []
    for found in present:
        for name, entry in sorted((getattr(found, "daemons", None) or {}).items()):
            if isinstance(entry, Mapping) and entry.get("slice"):
                sliced.append(f"{found.name}/{name}: {entry['slice']}")
    if sliced:
        supervisor = units.backend()
        detail = ", ".join(sliced)
        if supervisor != "systemd":
            detail += (f"; {supervisor or 'this system'} ignores a slice, so these run "
                       "outside it")
        rows.append(Row("moxi", "memory gate slices", "ok", detail))
    return rows


__all__ = ["LEASE_FILE", "POLL_S", "REASONS", "RELEASE_S", "VERBS", "Admission", "Machine",
           "PeakReader", "Room", "admit", "available_mib", "doctor_rows", "kept_mib",
           "last_reading", "pressure", "release", "scopes"]
