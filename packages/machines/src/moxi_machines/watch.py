"""The watch: a five-minute pass that tells the queue owner when a watched machine stops
answering, and when it answers again.

Each pass asks every machine reached by ssh that holds a role of `watch.roles` whether it
answers, with `probe.check_many` (the check `moxi machines check` runs). A machine with
`reach = "none"` is never asked. A machine that answers but differs from the record is no
stall here; `moxi machines check` reports it.

`STATE/machines/watch.json` keeps, per watched machine: `answers`, `since` (the first pass
that saw this answer, ISO 8601 UTC), `failures` (passes in a row it didn't answer),
`reason` (the check's own words for the last failure) and `told` (the teller key of the
drop's alert, once told). A machine that fails `watch.notice_after_failures` passes in a
row is told once, under `("machine-down", <name>, <since>)`; when a machine that was told
answers again, one clear line goes under `("machine-up", <name>, <since>)`. Each goes
through comms' teller (interface 5) under machines' reserved send-only name to the queue
owner, `[policy] queue_owner`. A pass sends before it writes the record, so a pass that
stops between them sends nothing twice: the teller keeps the key. The record is
rebuildable: a lost or unreadable file only starts the counts again.

Without comms each tell is printed as what would be told, and the record is kept all the
same. The whole pass holds `watch.lock`, so a pass by hand never runs beside the timer's.
"""

from __future__ import annotations

import argparse
import json
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

from moxi import exit as codes
from moxi import files, times
from moxi.paths import Layout

from . import probe, settings
from .record import Machine, RecordError

MODULE = "machines"
#: machines' reserved send-only comms name, which every tell goes under.
SENDER = "machines"
FILE = "watch.json"
LOCK = "watch.lock"
VERSION = 1
#: The comms interface whose teller has the queue owner route.
COMMS_INTERFACE = 5
DOWN = "machine-down"
UP = "machine-up"


class WatchBusy(Exception):
    """Another watch pass holds the lock."""

    exit_code = codes.TEMPFAIL

    def __init__(self, holder: int | None):
        who = f"pid {holder}" if holder else "another process"
        super().__init__(f"another watch pass is running ({who})")
        self.holder = holder


@dataclass(frozen=True)
class Seen:
    """One watched machine as the record keeps it."""

    name: str
    answers: bool
    since: str
    failures: int = 0
    reason: str | None = None
    told: tuple[str, ...] | None = None

    def as_dict(self) -> dict:
        """The fields, as `watch.json` and `--json` hold them."""
        return {"name": self.name, "answers": self.answers, "since": self.since,
                "failures": self.failures, "reason": self.reason,
                "told": None if self.told is None else list(self.told)}


@dataclass(frozen=True)
class Tell:
    """One line owed to the queue owner, under its teller key."""

    key: tuple[str, ...]
    text: str


@dataclass(frozen=True)
class Watched:
    """What a pass found: each watched machine's entry, in the record's order, what it
    told (or, in a dry run, would tell), and the roles it watched."""

    seen: tuple[Seen, ...]
    tells: tuple[Tell, ...]
    roles: tuple[str, ...] = ()


def path(env: Mapping[str, str] | None = None) -> Path:
    """`STATE/machines/watch.json`."""
    return Layout(MODULE).state_dir(env) / FILE


def lock_path(env: Mapping[str, str] | None = None) -> Path:
    """The lock a pass holds, beside the record."""
    return Layout(MODULE).state_dir(env) / LOCK


def iso(epoch: float) -> str:
    """Epoch seconds as ISO 8601 UTC, to the second."""
    return datetime.fromtimestamp(epoch, UTC).isoformat(timespec="seconds").replace(
        "+00:00", "Z")


def _epoch(text: str) -> float:
    return datetime.fromisoformat(text).timestamp()


def read_record(env: Mapping[str, str] | None = None) -> dict[str, Seen]:
    """The record's entries by machine name; empty when the file is absent. Raises
    `ValueError` for a file that doesn't read as this version's record."""
    try:
        raw = path(env).read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    value = json.loads(raw)
    if not isinstance(value, dict) or value.get("v") != VERSION or not isinstance(
            value.get("machines"), list):
        raise ValueError("watch.json has a shape this machines can't read")
    found = {}
    for entry in value["machines"]:
        told = entry.get("told")
        seen = Seen(name=str(entry["name"]), answers=bool(entry["answers"]),
                    since=str(entry["since"]), failures=int(entry.get("failures", 0)),
                    reason=entry.get("reason"),
                    told=None if told is None else tuple(str(part) for part in told))
        _epoch(seen.since)
        found[seen.name] = seen
    return found


def _write_record(seen: Sequence[Seen], env: Mapping[str, str] | None) -> None:
    body = {"v": VERSION, "machines": [one.as_dict() for one in seen]}
    files.atomic_write(path(env), json.dumps(body, indent=2) + "\n")


def watched(machines: Sequence[Machine], roles: Sequence[str]) -> list[Machine]:
    """The machines a pass asks: reached by ssh and holding a role of `roles`."""
    wanted = set(roles)
    return [m for m in machines if m.by_ssh and wanted.intersection(m.roles)]


def decide(machine: Machine, checked: probe.Checked, before: Seen | None, *, now: float,
           after_failures: int) -> tuple[Seen, Tell | None]:
    """One machine's new entry from its last one and this pass's check, and the line owed
    to the queue owner, if any. The new entry's `told` is the down alert's key once it is
    owed; the caller sends before it records."""
    if checked.answered:
        if before is not None and before.answers:
            return replace(before, failures=0, reason=None, told=None), None
        entry = Seen(name=machine.name, answers=True, since=iso(now))
        if before is None or before.told is None:
            return entry, None
        down_s = max(0.0, now - _epoch(before.since))
        return entry, Tell((UP, machine.name, before.since),
                           f"machines: {machine.name} answers again (down "
                           f"{times.duration(down_s)}).")
    if before is not None and not before.answers:
        entry = replace(before, failures=before.failures + 1, reason=checked.reason)
    else:
        entry = Seen(name=machine.name, answers=False, since=iso(now), failures=1,
                     reason=checked.reason)
    if entry.told is not None or entry.failures < after_failures:
        return entry, None
    key = (DOWN, machine.name, entry.since)
    return replace(entry, told=key), Tell(key, down_text(machine, checked, entry))


def down_text(machine: Machine, checked: probe.Checked, entry: Seen) -> str:
    """The alert for a machine that stopped answering: the check's own reason and fix."""
    what = ", ".join((probe.SYSTEM_NAMES[machine.os], *machine.roles))
    checks = "1 check" if entry.failures == 1 else f"{entry.failures} checks"
    reason = (checked.reason or "it didn't answer").rstrip(".")
    fix = (checked.fix or f"check that ssh {machine.host} works here").rstrip(".")
    return (f"machines: {machine.name} ({what}) hasn't answered since "
            f"{times.clock(entry.since)} ({checks}): {reason}. Fix: {fix}.\n"
            f"Check it: moxi machines check {machine.name}")


def _comms():
    """comms' teller with the queue owner route (interface 5), or None without it."""
    from moxi import modules

    found = modules.load("comms", interface=COMMS_INTERFACE)
    api = found.api if found.ok else None
    if api is None or not all(callable(getattr(api, name, None))
                              for name in ("tell", "retry_told")):
        return None
    return api


def run(*, dry_run: bool = False, now: float | None = None,
        env: Mapping[str, str] | None = None,
        say: Callable[[str], None] = print) -> Watched:
    """One pass. A dry run asks the machines and says what it would record and tell; it
    writes, sends and locks nothing. Raises `record.RecordError` when the record or the
    settings can't be read, and `WatchBusy` when another pass holds the lock."""
    if dry_run:
        return _pass(dry_run=True, now=now, env=env, say=say)
    try:
        with files.lock(lock_path(env), timeout_s=0):
            return _pass(dry_run=False, now=now, env=env, say=say)
    except files.LockTimeout as exc:
        raise WatchBusy(exc.holder) from None


def _pass(*, dry_run: bool, now: float | None, env: Mapping[str, str] | None,
          say: Callable[[str], None]) -> Watched:
    current = settings.watch(env)
    asked = watched(settings.read(env), current.roles)
    comms = _comms()
    if comms is not None and not dry_run:
        comms.retry_told(MODULE)
    checked = probe.check_many(asked)
    now = time.time() if now is None else float(now)
    try:
        before = read_record(env)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        say(f"machines watch: {path(env)} doesn't read ({exc}); its counts start again")
        before = {}
    seen, tells = [], []
    for machine, found in zip(asked, checked, strict=True):
        entry, tell = decide(machine, found, before.get(machine.name), now=now,
                             after_failures=current.notice_after_failures)
        seen.append(entry)
        if tell is not None:
            tells.append(tell)
    for tell in tells:
        _tell(comms, tell, dry_run=dry_run, say=say)
    if not dry_run:
        _write_record(seen, env)
    return Watched(tuple(seen), tuple(tells), current.roles)


def _tell(comms, tell: Tell, *, dry_run: bool, say: Callable[[str], None]) -> None:
    if comms is None:
        say(f"would tell the queue owner, but comms is not available: {tell.text}")
        return
    told = comms.tell(MODULE, SENDER, key=tell.key, to=(), text=tell.text,
                      to_queue_owner=True, dry_run=dry_run)
    for line in told.lines():
        say(line)


def line(entry: Seen) -> str:
    """A pass's line for one watched machine."""
    since = times.near(entry.since)
    if entry.answers:
        return f"{entry.name}: answers (since {since})"
    checks = "1 check" if entry.failures == 1 else f"{entry.failures} checks"
    told = "; told" if entry.told is not None else ""
    return (f"{entry.name}: hasn't answered since {since} ({checks}): "
            f"{entry.reason}{told}")


def main(argv: Sequence[str] | None = None) -> int:
    """`moxi-machines-watch`: one pass of the watch."""
    parser = argparse.ArgumentParser(
        prog="moxi-machines-watch",
        description="Ask each watched machine once whether it answers, and tell the "
                    "queue owner of a drop and a return.")
    parser.add_argument("--dry-run", action="store_true",
                        help="ask the machines and print what would be recorded and told; "
                             "write and send nothing")
    args = parser.parse_args(argv)
    try:
        found = run(dry_run=args.dry_run)
    except WatchBusy as exc:
        print(f"moxi-machines-watch: {exc}", flush=True)
        return exc.exit_code
    except RecordError as exc:
        print(f"moxi-machines-watch: {exc}", flush=True)
        return codes.ERROR
    for entry in found.seen:
        print(line(entry))
    return codes.OK


__all__ = ["COMMS_INTERFACE", "DOWN", "SENDER", "UP", "Seen", "Tell", "WatchBusy",
           "Watched", "decide", "down_text", "iso", "line", "lock_path", "main", "path",
           "read_record", "run", "watched"]
