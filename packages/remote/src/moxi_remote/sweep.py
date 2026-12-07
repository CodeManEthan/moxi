"""`moxi remote sweep`: remove stale marked work directories on recorded machines.

The sweep sends the same far script a run's start sweep sends, through machines' recorded
ssh. With names it sweeps those machines; with none, every machine reached by ssh that
holds a role of `sweep.roles`. The far script names each child of `work_dir` it met and
what it did with it; `line` turns that into one line per machine.
"""

from __future__ import annotations

import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from moxi import config
from moxi_machines import api as machines

from . import far, run, settings

#: How long one machine's sweep may take before it counts as not reached.
SWEEP_TIMEOUT_S = 300
#: What the far script says it did with a child, in the order a line names them.
KINDS = ("removed", "would-remove", "live", "failed", "young", "first-seen", "unmarked",
         "link")
_FAR_PREFIX = "moxi remote run: "
# What the far guard says of a work_dir no run has made yet: nothing there to sweep.
_MISSING = "work_dir does not exist: "


@dataclass(frozen=True)
class Child:
    """One direct child of `work_dir` the far sweep named."""

    kind: str
    name: str
    by_hand: bool


@dataclass(frozen=True)
class Result:
    """One machine's sweep: what it found, or why it wasn't swept.

    `reason` and `fix` are None when the far sweep ran; `notes` are what the far script
    said on stderr while it ran (a `moxi-sweep.seen.new` that is a directory, say).
    `missing` says the far machine has no `work_dir` yet, so there was nothing to sweep.
    """

    machine: str
    work_dir: str | None
    children: tuple[Child, ...] = ()
    notes: tuple[str, ...] = ()
    missing: bool = False
    reason: str | None = None
    fix: str | None = None

    @property
    def swept(self) -> bool:
        return self.reason is None


def _refusal(exc: config.ConfigError, what: str) -> run.RemoteError:
    return run.RemoteError(f"{exc.file or what}: {exc.problem}", exc.fix, exit_code=1)


def _named(name: str, env: Mapping[str, str] | None):
    found = machines.machine(name, env)
    if found is None:
        raise run.RemoteError(f"there is no recorded machine {name!r}",
                              f"moxi machines add {name}", exit_code=1)
    if not found.by_ssh:
        raise run.RemoteError(f"machine {found.name} has reach none",
                              f"moxi machines set {found.name} --reach ssh", exit_code=1)
    return found


def targets(names: Sequence[str], env: Mapping[str, str] | None = None) -> list:
    """The machines a sweep reaches: the named ones, each once, or with no name every
    machine reached by ssh holding a role of `sweep.roles`, in the record's order.

    Raises `run.RemoteError` for an unknown name, a machine with reach none, or a record or
    config that can't be read; it reads remote's config only after every name resolves.
    """
    try:
        if names:
            found = [_named(name, env) for name in names]
            return list({machine.name: machine for machine in found}.values())
        record = machines.machines(env)
    except config.ConfigError as exc:
        raise _refusal(exc, "machines config") from None
    held = set(roles(env))
    return [machine for machine in record if machine.by_ssh and held & set(machine.roles)]


def roles(env: Mapping[str, str] | None = None) -> tuple[str, ...]:
    """`sweep.roles`: the roles whose machines a sweep with no name reaches.

    Raises `run.RemoteError` for a remote config that can't be read.
    """
    try:
        return settings.sweep_roles(env)
    except config.ConfigError as exc:
        raise _refusal(exc, "remote config") from None


def parse(stdout: bytes) -> tuple[Child, ...]:
    """The children named in the far sweep's report lines; other lines are skipped."""
    found = []
    for line in stdout.decode("utf-8", errors="replace").splitlines():
        parts = line.rstrip("\r").split("\t", 3)
        if len(parts) == 4 and parts[0] == "sweep" and parts[1] in KINDS:
            found.append(Child(parts[1], parts[3], parts[2] == "hand"))
    return tuple(found)


def sweep_machine(machine, *, dry_run: bool = False,
                  env: Mapping[str, str] | None = None) -> Result:
    """Sweep one machine already resolved through machines' record."""
    try:
        machine_settings = settings.read(machine, env)
    except config.ConfigError as exc:
        refused = _refusal(exc, "remote config")
        return Result(machine.name, None, reason=refused.reason, fix=refused.fix)
    payload = far.script(machine.os, "sweep", work_dir=machine_settings.work_dir,
                         age_hours=machine_settings.age_hours, dry_run=dry_run)
    argv = machines.ssh_argv(machine, far.command(machine.os), options=run.KEEPALIVE)
    work_dir = machine_settings.work_dir
    try:
        done = subprocess.run(argv, input=far.packet(payload), capture_output=True,
                              timeout=SWEEP_TIMEOUT_S, check=False)
    except OSError as exc:
        found = machines.unreached(machine, error=exc)
        return Result(machine.name, work_dir, reason=found.reason, fix=found.fix)
    except subprocess.TimeoutExpired:
        return Result(machine.name, work_dir,
                      reason=f"the sweep gave no answer in {SWEEP_TIMEOUT_S} s",
                      fix=machines.unreached(machine).fix)
    said = tuple(line.strip().removeprefix(_FAR_PREFIX)
                 for line in done.stderr.decode("utf-8", errors="replace").splitlines()
                 if line.strip())
    if done.returncode == 255:
        found = machines.unreached(machine, stderr=done.stderr.decode(errors="replace"))
        return Result(machine.name, work_dir, reason=found.reason, fix=found.fix)
    if done.returncode and any(note.startswith(_MISSING) for note in said):
        return Result(machine.name, work_dir, missing=True)
    if done.returncode:
        return Result(machine.name, work_dir,
                      reason="; ".join(said) or f"the far sweep exited {done.returncode}",
                      fix=f"correct work_dir for {machine.name} in the file moxi config "
                          "remote path prints")
    return Result(machine.name, work_dir, parse(done.stdout), said)


def sweep(machine_list: Sequence, *, dry_run: bool = False,
          env: Mapping[str, str] | None = None) -> list[Result]:
    """Sweep each machine in turn; a machine not reached is a result, never a raise."""
    return [sweep_machine(machine, dry_run=dry_run, env=env) for machine in machine_list]


def _names(children: list[Child]) -> str:
    return ", ".join(child.name + (" (made by hand)" if child.by_hand else "")
                     for child in children)


def line(result: Result, *, dry_run: bool = False) -> str:
    """One machine's line: what it removed, left live, left young, left as not marked,
    or why it wasn't reached."""
    if not result.swept:
        tail = f"; fix: {result.fix}" if result.fix else ""
        return f"{result.machine}: not swept: {result.reason}{tail}"
    heads = {
        "removed": "removed",
        "would-remove": "would remove",
        "live": "left live",
        "failed": "left half removed, for the next sweep",
        "young": "left young",
        "first-seen": ("first seen now, not recorded (dry run)" if dry_run
                       else "first seen now"),
        "unmarked": "not marked: left",
        "link": "a link: left",
    }
    parts = []
    for kind in KINDS:
        children = [child for child in result.children if child.kind == kind]
        if children:
            parts.append(f"{heads[kind]} {_names(children)}")
    parts += [f"said: {note}" for note in result.notes]
    if result.missing:
        parts.append(f"nothing to sweep: {result.work_dir} does not exist there")
    elif not parts:
        parts.append(f"nothing in {result.work_dir}")
    lead = f"{result.machine} (dry run)" if dry_run else result.machine
    return f"{lead}: " + "; ".join(parts)


__all__ = ["KINDS", "SWEEP_TIMEOUT_S", "Child", "Result", "line", "parse", "sweep",
           "sweep_machine", "targets"]
