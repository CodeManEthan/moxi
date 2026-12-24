"""`moxi remote sweep`: remove stale marked work directories on recorded machines.

The sweep sends the same far script a run's start sweep sends, through machines' recorded
ssh. With names it sweeps those machines; with none, every machine reached by ssh that
holds a role of `sweep.roles`. The far script names each child of `work_dir` it met and
what it did with it, and with `sweep.prune_uv_cache` on what it did with uv's cache
there; `line` turns that into one line per machine.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from moxi import config, files
from moxi import exit as codes
from moxi.paths import Layout
from moxi_machines import api as machines

from . import far, run, settings

#: How long one machine's sweep may take before it counts as not reached.
SWEEP_TIMEOUT_S = 300
#: The same while the sweep clears uv's cache too: a prune takes minutes on a slow disk.
UV_SWEEP_TIMEOUT_S = 1800
#: What the far script says it did with a child, in the order a line names them.
KINDS = ("removed", "would-remove", "live", "failed", "young", "first-seen", "unmarked",
         "link")
#: What the far script says it did with uv's cache.
UV_KINDS = ("cleared", "would-clear", "live", "in-use", "failed", "no-uv", "other", "link")
_FAR_PREFIX = "moxi remote run: "
# What the far guard says of a work_dir no run has made yet: nothing there to sweep.
_MISSING = "work_dir does not exist: "
MODULE = "remote"
RESULT_FILE = "sweep.json"
RESULT_VERSION = 1


@dataclass(frozen=True)
class Child:
    """One direct child of `work_dir` the far sweep named."""

    kind: str
    name: str
    by_hand: bool


@dataclass(frozen=True)
class UvCache:
    """What the far sweep did with uv's cache: one of `UV_KINDS`, and its words.

    `detail` is a count of editable builds removed (and, for `cleared`, the bytes that
    came free or `-`), the live folders, the cache folder, or what uv said.
    """

    kind: str
    detail: str


@dataclass(frozen=True)
class Result:
    """One machine's sweep: what it found, or why it wasn't swept.

    `reason` and `fix` are None when the far sweep ran; `notes` are what the far script
    said on stderr while it ran (a first-seen file it could not write, say).
    `missing` says the far machine has no `work_dir` yet, so there was nothing to sweep.
    """

    machine: str
    work_dir: str | None
    children: tuple[Child, ...] = ()
    notes: tuple[str, ...] = ()
    missing: bool = False
    reason: str | None = None
    fix: str | None = None
    uv: UvCache | None = None

    @property
    def swept(self) -> bool:
        return self.reason is None


@dataclass(frozen=True, kw_only=True)
class TimedMachine:
    """One machine's line in the last timed sweep record."""

    name: str
    swept: bool
    line: str


@dataclass(frozen=True)
class TimedRun:
    """The last timed sweep, completed at `at`; `problem` stopped the pass before it
    reached any machine."""

    at: float
    machines: tuple[TimedMachine, ...] = ()
    problem: str | None = None


def result_path(env: Mapping[str, str] | None = None) -> Path:
    """The last timed sweep's record."""
    return Layout(MODULE).state_dir(env) / RESULT_FILE


def _timed_dict(found: TimedRun) -> dict:
    return {"v": RESULT_VERSION, "at": found.at,
            "machines": [{"name": machine.name, "swept": machine.swept,
                          "line": machine.line} for machine in found.machines],
            "problem": found.problem}


def write_timed(found: TimedRun, env: Mapping[str, str] | None = None) -> None:
    """Replace the last timed sweep record."""
    files.atomic_write(result_path(env), json.dumps(_timed_dict(found), indent=2) + "\n")


def read_timed(env: Mapping[str, str] | None = None) -> TimedRun | None:
    """Read the last timed sweep, or None before one exists.

    Raises `ValueError` when the file does not have this version's shape.
    """
    try:
        value = json.loads(result_path(env).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    if (not isinstance(value, dict) or value.get("v") != RESULT_VERSION
            or isinstance(value.get("at"), bool)
            or not isinstance(value.get("at"), (int, float))
            or not math.isfinite(value["at"])
            or not isinstance(value.get("machines"), list)
            or value.get("problem") is not None
            and not isinstance(value.get("problem"), str)):
        raise ValueError(f"{RESULT_FILE} has a shape this remote can't read")
    found = []
    for entry in value["machines"]:
        if (not isinstance(entry, dict) or not isinstance(entry.get("name"), str)
                or not isinstance(entry.get("swept"), bool)
                or not isinstance(entry.get("line"), str)):
            raise ValueError(f"{RESULT_FILE} has a shape this remote can't read")
        found.append(TimedMachine(name=entry["name"], swept=entry["swept"],
                                  line=entry["line"]))
    return TimedRun(float(value["at"]), tuple(found), value.get("problem"))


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


def parse_uv(stdout: bytes) -> UvCache | None:
    """What the far sweep's uv line says it did with uv's cache, or None without one."""
    for line in stdout.decode("utf-8", errors="replace").splitlines():
        parts = line.rstrip("\r").split("\t", 2)
        if len(parts) == 3 and parts[0] == "uv" and parts[1] in UV_KINDS:
            return UvCache(parts[1], parts[2])
    return None


def sweep_machine(machine, *, dry_run: bool = False,
                  env: Mapping[str, str] | None = None) -> Result:
    """Sweep one machine already resolved through machines' record."""
    try:
        machine_settings = settings.read(machine, env)
    except config.ConfigError as exc:
        refused = _refusal(exc, "remote config")
        return Result(machine.name, None, reason=refused.reason, fix=refused.fix)
    payload = far.script(machine.os, "sweep", work_dir=machine_settings.work_dir,
                         age_hours=machine_settings.age_hours, dry_run=dry_run,
                         uv_cache=machine_settings.prune_uv_cache)
    timeout_s = (UV_SWEEP_TIMEOUT_S if machine_settings.prune_uv_cache and not dry_run
                 else SWEEP_TIMEOUT_S)
    argv = machines.ssh_argv(machine, far.command(machine.os), options=run.KEEPALIVE)
    work_dir = machine_settings.work_dir
    try:
        done = subprocess.run(argv, input=far.packet(payload), capture_output=True,
                              timeout=timeout_s, check=False,
                              env=dict(os.environ))
    except OSError as exc:
        found = machines.unreached(machine, error=exc)
        return Result(machine.name, work_dir, reason=found.reason, fix=found.fix)
    except subprocess.TimeoutExpired:
        return Result(machine.name, work_dir,
                      reason=f"the sweep gave no answer in {timeout_s} s",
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
    return Result(machine.name, work_dir, parse(done.stdout), said,
                  uv=parse_uv(done.stdout))


def sweep(machine_list: Sequence, *, dry_run: bool = False,
          env: Mapping[str, str] | None = None) -> list[Result]:
    """Sweep each machine in turn; a machine not reached is a result, never a raise."""
    return [sweep_machine(machine, dry_run=dry_run, env=env) for machine in machine_list]


def _names(children: list[Child]) -> str:
    return ", ".join(child.name + (" (made by hand)" if child.by_hand else "")
                     for child in children)


def _size(count: int) -> str:
    if count >= settings.GIB:
        return f"{count / settings.GIB:.2f} GiB"
    return f"{count / (1024 * 1024):.0f} MiB"


def _builds(count: str) -> str:
    return f"{count} editable build" + ("" if count == "1" else "s")


def uv_words(found: UvCache) -> str:
    """The part of a machine's line that says what the sweep did with uv's cache."""
    head = "uv's cache: "
    if found.kind == "cleared":
        removed, _, freed = found.detail.partition(" ")
        came = ("free space not read" if not freed.isdigit()
                else f"{_size(int(freed))} came free")
        return f"{head}removed {_builds(removed)} and pruned; {came}"
    if found.kind == "would-clear":
        return f"{head}would remove {_builds(found.detail)} and prune"
    if found.kind == "live":
        return f"{head}left for the next sweep while a run is live: {found.detail}"
    if found.kind == "in-use":
        if found.detail in ("", "0"):
            return f"{head}another uv uses it, left for the next sweep"
        return (f"{head}removed {_builds(found.detail)}; another uv uses it, so the prune "
                "is left for the next sweep")
    if found.kind == "failed":
        return f"{head}uv cache prune failed: {found.detail}"
    if found.kind == "no-uv":
        return f"{head}no uv there"
    if found.kind == "link":
        return f"{head}{found.detail} is a link: left"
    where = f" in {found.detail}" if found.detail != "-" else ""
    return f"{head}no editable builds folder{where}: left"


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
    if result.uv is not None:
        parts.append(uv_words(result.uv))
    parts += [f"said: {note}" for note in result.notes]
    if result.missing:
        parts.append(f"nothing to sweep: {result.work_dir} does not exist there")
    elif not parts:
        parts.append(f"nothing in {result.work_dir}")
    lead = f"{result.machine} (dry run)" if dry_run else result.machine
    return f"{lead}: " + "; ".join(parts)


def timed(*, env: Mapping[str, str] | None = None, now: float | None = None,
          say=print) -> TimedRun:
    """One timed pass. It records every machine's line and treats an unreached machine as
    a result, not a failure of the local timer process."""
    try:
        machine_list = targets([], env)
    except run.RemoteError as exc:
        problem = exc.reason + (f"; fix: {exc.fix}" if exc.fix else "")
        found = TimedRun(time.time() if now is None else now, problem=problem)
        write_timed(found, env)
        say(f"moxi-remote-sweep: not run: {problem}")
        return found
    results = sweep(machine_list, env=env)
    entries = tuple(TimedMachine(name=result.machine, swept=result.swept,
                                 line=line(result))
                    for result in results)
    found = TimedRun(time.time() if now is None else now, entries)
    write_timed(found, env)
    for entry in entries:
        say(entry.line)
    return found


def main(argv: Sequence[str] | None = None) -> int:
    """`moxi-remote-sweep`: one recorded pass for the hourly timer."""
    parser = argparse.ArgumentParser(
        prog="moxi-remote-sweep",
        description="Sweep stale marked work directories on the configured machines.")
    try:
        parser.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else codes.USAGE
    found = timed()
    return codes.ERROR if found.problem else codes.OK


__all__ = ["KINDS", "RESULT_FILE", "RESULT_VERSION", "SWEEP_TIMEOUT_S", "UV_KINDS",
           "UV_SWEEP_TIMEOUT_S", "Child", "Result", "TimedMachine", "TimedRun", "UvCache",
           "line", "main", "parse", "parse_uv", "read_timed", "result_path", "sweep",
           "sweep_machine", "targets", "timed", "uv_words", "write_timed"]
