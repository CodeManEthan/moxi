"""The audit: one history of every profile's acts, its read, and its repair.

`audit.jsonl` in browsers' state folder holds one `records.AuditLine` per line. `append`
writes a line under the audit's mutex (`lock.audit_mutex`), flushed to disk before it
returns, and the file never rolls. `line` builds one: the act, its result, who acted
(`Who`, with the approval a person act keeps) and the computer, by its name.

`read_history` reads the whole file under the mutex into a `History`: `intact`,
`missing`, `damaged` (a line that is no audit line, which it names) or `unreadable`. A
profile's history is missing when an intact audit holds no `register` line of it.

`repair(places, names, who)` is the person's repair of a missing or damaged audit, over
the registered profiles `names`, and of their damaged hold files. Under every one's
mutex, in name order, then the audit's:

1. It writes `repair.json`, which keeps every open refused until the repair is done.
2. It moves a damaged audit, and each profile's damaged hold file, to `kept/` under a
   name no other kept file has; nothing kept is overwritten or deleted. A missing audit is
   recorded as missing.
3. It writes the new audit whole: a `repair` line, then a `register` and a `hold` line
   for each profile, so each stays shut until it is cleared, one clear each.
4. It writes each profile's hold file, then removes `repair.json`.

A repair that stops partway leaves `repair.json`, and the next `repair` finishes it: an
audit that starts with this repair's line is the new one, any other is kept first.
`repair.json` is also written, as needed, when a hold's line can't be appended
(`mark_needed`), so the profile's opens stay refused until a repair. With an intact
audit, every profile's history and no `repair.json`, the audit stays: `repair` replaces
each damaged hold file (`holds.repair_file`), which holds that profile alone, and with
none it does nothing.
"""

from __future__ import annotations

import hashlib
import json
import platform
import time
import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path

from moxi import files

from . import lock
from .places import Places
from .records import PERSON, UNKNOWN, Approval, AuditLine, RecordError, stamp

AUDIT_FILE = "audit.jsonl"
KEPT_DIR = "kept"
REPAIR_FILE = "repair.json"
#: A history's states.
INTACT = "intact"
MISSING = "missing"
DAMAGED = "damaged"
UNREADABLE = "unreadable"
#: A repair record's phases: a repair is owed, or one has started.
NEEDED = "needed"
PENDING = "pending"
#: The reason a repair gives each profile's hold.
REPAIR_REASON = "the audit was repaired; review the profile before agents use it again"
REPAIR_COMMAND = "moxi browsers repair-audit"


@dataclass(frozen=True)
class Who:
    """Who an act is by: an agent's comms name, `person` or `unknown`, its session and
    harness, and for a person act the approval it keeps."""

    by: str = UNKNOWN
    session: str = ""
    harness: str = ""
    approval: Approval | None = None

    @classmethod
    def person(cls, approval: Approval) -> Who:
        return cls(by=PERSON, approval=approval)


@dataclass(frozen=True)
class History:
    """The audit as read: its state, its lines, what is wrong ("") and the file's
    digest ("" when missing)."""

    state: str
    lines: tuple[AuditLine, ...] = ()
    problem: str = ""
    digest: str = ""

    @property
    def intact(self) -> bool:
        return self.state == INTACT

    def registered(self, name: str) -> bool:
        return any(one.act == "register" and one.profile == name for one in self.lines)


@dataclass(frozen=True)
class RepairRecord:
    """`repair.json`: a repair owed (`NEEDED`) or started (`PENDING`)."""

    phase: str
    reason: str
    at: str
    repair: str = ""
    kept: tuple[str, ...] = ()
    missing: bool = False
    digest: str = ""

    def to_dict(self) -> dict:
        return {"v": 1, "phase": self.phase, "reason": self.reason, "at": self.at,
                "repair": self.repair, "kept": list(self.kept), "missing": self.missing,
                "digest": self.digest}

    @classmethod
    def from_dict(cls, value) -> RepairRecord:
        names = {"v", "phase", "reason", "at", "repair", "kept", "missing", "digest"}
        if not isinstance(value, Mapping) or set(value) != names or value["v"] != 1:
            raise RecordError(f"the repair record is not one: {value!r}")
        if value["phase"] not in (NEEDED, PENDING) or not isinstance(value["kept"], list):
            raise RecordError(f"the repair record is not one: {value!r}")
        return cls(phase=value["phase"], reason=str(value["reason"]), at=str(value["at"]),
                   repair=str(value["repair"]), kept=tuple(map(str, value["kept"])),
                   missing=bool(value["missing"]), digest=str(value["digest"]))


@dataclass(frozen=True)
class Repaired:
    """What a repair did: nothing (`done` false), or the kept files, whether the audit
    was missing, and the hold it set on each profile it held."""

    done: bool
    kept: tuple[str, ...] = ()
    missing: bool = False
    holds: Mapping[str, str] = field(default_factory=dict)


def audit_path(places: Places) -> Path:
    return places.state_dir / AUDIT_FILE


def repair_path(places: Places) -> Path:
    return places.state_dir / REPAIR_FILE


def machine_name() -> str:
    """This computer's name, as an audit line names it."""
    return platform.node() or UNKNOWN


def line(act: str, result: str, who: Who, *, profile: str = "", url: str = "",
         detail: Mapping[str, object] | None = None, at: float | None = None) -> AuditLine:
    """One audit line of `act` by `who`, now unless `at` is given."""
    return AuditLine(at=stamp(time.time() if at is None else at), by=who.by,  # noqa: MX7 -- a stored stamp
                     act=act, result=result, machine=machine_name(), session=who.session,
                     harness=who.harness, profile=profile, url=url, approval=who.approval,
                     detail=dict(detail or {}))


def append(places: Places, *lines: AuditLine) -> None:
    """Append `lines` to the audit, flushed, under its mutex (taken here unless this
    thread holds it)."""
    if not lock.holding():
        with lock.audit_mutex(places):
            append(places, *lines)
            return
    for one in lines:
        files.append_record(audit_path(places), one.to_dict(), max_bytes=None, durable=True)


def read_history(places: Places) -> History:
    """The audit as it is now, under its mutex (taken here unless this thread holds it,
    and not when browsers' state folder doesn't exist)."""
    if not lock.holding() and places.state_dir.is_dir():
        with lock.audit_mutex(places):
            return read_history(places)
    try:
        data = audit_path(places).read_bytes()
    except FileNotFoundError:
        return History(MISSING, problem=f"{audit_path(places)} is missing")
    except OSError as exc:
        return History(UNREADABLE, problem=f"{audit_path(places)} can't be read "
                       f"({exc.strerror or exc})")
    digest = hashlib.sha256(data).hexdigest()
    found = []
    for number, text in enumerate(data.decode("utf-8", "replace").split("\n"), 1):
        if not text.strip():
            continue
        try:
            found.append(AuditLine.from_line(text))
        except RecordError as exc:
            return History(DAMAGED, tuple(found), f"line {number} of "
                           f"{audit_path(places)} is no audit line: {exc}", digest)
    return History(INTACT, tuple(found), digest=digest)


def read_repair(places: Places) -> RepairRecord | None:
    """`repair.json`, or None. One that can't be read stands as a repair owed."""
    try:
        text = repair_path(places).read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except OSError as exc:
        return RepairRecord(NEEDED, f"{repair_path(places)} can't be read ({exc})", "")
    try:
        return RepairRecord.from_dict(json.loads(text))
    except ValueError as exc:
        return RepairRecord(NEEDED, f"{repair_path(places)} is damaged ({exc})", "")


def mark_needed(places: Places, reason: str) -> None:
    """Record that the audit needs a repair, unless a repair record is there already."""
    if read_repair(places) is None:
        _write_repair(places, RepairRecord(NEEDED, reason, stamp(time.time())))  # noqa: MX7 -- a stored stamp


def problem(places: Places, name: str, history: History | None = None) -> str:
    """Why profile `name`'s history can't be trusted, or "": a repair owed or started, an
    audit that isn't intact, or no `register` line of the profile."""
    record = read_repair(places)
    if record is not None:
        started = "didn't finish" if record.phase == PENDING else "is owed"
        return f"an audit repair {started} ({record.reason})"
    history = read_history(places) if history is None else history
    if not history.intact:
        return history.problem
    if not history.registered(name):
        return f"the audit holds no history of profile {name}"
    return ""


def repair(places: Places, names: Iterable[str], who: Who) -> Repaired:
    """Repair the audit over the registered profiles `names`, by the steps above. `who`
    keeps the person act's approval."""
    if who.approval is None:
        raise ValueError("a repair is a person act and keeps its approval")
    from . import holds

    names = tuple(sorted(set(names)))
    with lock.profile_mutexes(places, names), lock.audit_mutex(places):
        record = read_repair(places)
        history = read_history(places)
        if (record is None and history.intact
                and all(history.registered(name) for name in names)):
            fixed = {name: holds.repair_file(places, name, who) for name in names
                     if holds.damage(places, name)}
            return Repaired(done=bool(fixed), kept=tuple(kept for kept, _ in fixed.values()),
                            holds={name: hold for name, (_, hold) in fixed.items()})
        if record is None or record.phase == NEEDED:
            reason = history.problem or (record.reason if record else "a profile's history "
                                         "is missing")
            record = RepairRecord(PENDING, reason, stamp(time.time()),  # noqa: MX7 -- a stored stamp
                                  repair=uuid.uuid4().hex, missing=history.state == MISSING,
                                  digest=history.digest)
            _write_repair(places, record)
        if audit_path(places).exists() and not _is_new(places, record.repair):
            record = _keep(places, record, audit_path(places), "audit")
        for name in names:
            if holds.damage(places, name):
                record = _keep(places, record, holds.holds_path(places, name),
                               f"hold-{name}")
        lines = _new_lines(places, record, names, who)
        if lines:
            if audit_path(places).exists():
                append(places, *lines)
            else:
                files.atomic_write(audit_path(places),
                                   "".join(one.to_line() + "\n" for one in lines))
        held = {}
        for name in names:
            held[name] = holds.write_repair_hold(places, name, record.repair)
        repair_path(places).unlink()
    return Repaired(done=True, kept=record.kept, missing=record.missing, holds=held)


def _write_repair(places: Places, record: RepairRecord) -> None:
    files.atomic_write(repair_path(places), json.dumps(record.to_dict()) + "\n")


def _is_new(places: Places, repair_id: str) -> bool:
    """Whether the audit there now starts with repair `repair_id`'s line."""
    try:
        with audit_path(places).open("rb") as fh:
            first = AuditLine.from_line(fh.readline().decode("utf-8", "replace"))
    except (OSError, RecordError):
        return False
    return first.act == "repair" and first.detail.get("repair") == repair_id


def kept_path(places: Places, stem: str, suffix: str) -> Path:
    """A path in `kept/`, which it makes, that no kept file has."""
    kept_dir = files.private_dir(places.state_dir / KEPT_DIR)
    while True:
        path = kept_dir / f"{stem}-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}-{uuid.uuid4().hex[:8]}{suffix}"  # noqa: MX7 -- a stored file name
        if not path.exists():
            return path


def _keep(places: Places, record: RepairRecord, source: Path, stem: str) -> RepairRecord:
    """Move the file `source` under a new name in `kept/`, and say so in the repair
    record."""
    kept = kept_path(places, stem, source.suffix)
    files.replace(source, kept)
    record = replace(record, kept=(*record.kept, kept.name))
    _write_repair(places, record)
    return record


def _new_lines(places: Places, record: RepairRecord, names: tuple[str, ...],
               who: Who) -> list[AuditLine]:
    """The lines the new audit still lacks: its `repair` line first, then a `register`
    and a `hold` line of this repair for each profile without them."""
    have = read_history(places) if audit_path(places).exists() else History(MISSING)
    out = []
    if not have.lines:
        out.append(line("repair", "done", who, detail={
            "repair": record.repair, "kept": list(record.kept), "missing": record.missing,
            "digest": record.digest, "profiles": list(names)}))
    for name in names:
        mine = [one for one in have.lines
                if one.profile == name and one.detail.get("repair") == record.repair]
        if not any(one.act == "register" for one in mine):
            out.append(line("register", "done", who, profile=name,
                            detail={"repair": record.repair}))
        if not any(one.act == "hold" for one in mine):
            out.append(line("hold", "done", who, profile=name, detail={
                "hold": hold_id_of_repair(record.repair, name), "reason": REPAIR_REASON,
                "repair": record.repair}))
    return out


def hold_id_of_repair(repair_id: str, name: str) -> str:
    """The id of the hold repair `repair_id` sets on profile `name`."""
    return hashlib.sha256(f"{repair_id}:{name}".encode()).hexdigest()[:32]


__all__ = [
    "AUDIT_FILE",
    "DAMAGED",
    "History",
    "INTACT",
    "KEPT_DIR",
    "MISSING",
    "NEEDED",
    "PENDING",
    "REPAIR_COMMAND",
    "REPAIR_FILE",
    "REPAIR_REASON",
    "RepairRecord",
    "Repaired",
    "UNREADABLE",
    "Who",
    "append",
    "audit_path",
    "hold_id_of_repair",
    "kept_path",
    "line",
    "machine_name",
    "mark_needed",
    "problem",
    "read_history",
    "read_repair",
    "repair",
    "repair_path",
]
