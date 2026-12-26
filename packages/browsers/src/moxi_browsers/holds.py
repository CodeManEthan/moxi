"""Holds: a stop on a profile that only the person lifts.

A hold lives in two places that are read as one: its `hold` line in the audit, and the
profile's hold file, `holds/<name>.json`, which lists the holds it knows. A hold stands
while either names it and no `clear` line of the audit names it. So a crash between the
two writes, or a deleted hold file, opens nothing; a hold file whose hold the audit
never logged stays held until a clear names it; and a file entry the audit has cleared
is dropped when the file is next settled (`settle`).

`hold` sets one: under the profile's mutex, then the audit's, it appends the `hold` line,
flushed, then writes the hold file. When the line can't be appended it still writes the
file, records that the audit needs a repair (`audit.mark_needed`) and raises
`NotLogged`; the caller closes the browser either way. Once the hold is written, `notify`
sends one notice of it through comms, under browsers' reserved name, to `notify.to`.

`clear` is the person act that lifts them. Its caller names the holds that stood when the
person approved; when those are not exactly the holds that stand now it raises `Changed`
and changes nothing. Otherwise it appends one `clear` line naming each, then removes the
hold file. A crash after that line leaves a file that the next `settle` removes.

A hold file that can't be read as one (`HoldFileDamaged`) shuts its profile, and nothing
writes over it: `hold` logs its hold in the audit and leaves the file, `clear` refuses.
The person's `audit.repair` is the way out: `repair_file` keeps the file under a new name
and holds the profile, for the person to clear.

`refusal(places, name)` says why a profile may not open, or "": its history can't be
trusted (`audit.problem`), its hold file is damaged or a hold stands.
"""

from __future__ import annotations

import contextlib
import json
import time
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from moxi import files

from . import audit, lock
from .places import Places
from .records import AuditLine, stamp

HOLDS_DIR = "holds"
CLEAR_COMMAND = "moxi browsers clear {name}"
#: The send-only name a hold's notice goes under, which browsers reserves in comms.
NOTICE_NAME = "browsers"
#: The reason of the hold that stands in for a damaged hold file's own.
DAMAGED_REASON = ("its hold file was damaged and may have listed other holds; review the "
                  "profile before agents use it again")


class NotLogged(OSError):
    """A hold set in the hold file whose audit line couldn't be written."""

    def __init__(self, hold: Hold, exc: OSError):
        super().__init__(f"profile {hold.profile} is held, but its audit line couldn't be "
                         f"written ({exc}); {audit.REPAIR_COMMAND} restores the history")
        self.hold = hold


class HoldFileDamaged(Exception):
    """A profile's hold file that can't be read as one, so what it holds isn't known.
    `found` says what is wrong and `fix` what to run."""

    exit_code = 3

    def __init__(self, places: Places, name: str, exc: OSError | ValueError):
        path = holds_path(places, name)
        self.fix = audit.REPAIR_COMMAND
        if isinstance(exc, OSError):
            why = exc.strerror or type(exc).__name__
            self.fix = f"restore this account's access to {path}, then {self.fix}"
        elif isinstance(exc, (json.JSONDecodeError, UnicodeDecodeError)):
            why = "it isn't whole JSON"
        else:
            why = str(exc)
        self.found = f"profile {name}'s hold file {path} can't be read: {why}"
        super().__init__(f"{self.found}; the profile stays shut until the person acts: "
                         f"{self.fix}, which keeps the file and holds the profile")


class Untrusted(Exception):
    """An act refused on a profile whose history can't be trusted."""

    exit_code = 3

    def __init__(self, found: str):
        super().__init__(f"{found}; the person runs {audit.REPAIR_COMMAND} first")


class Changed(Exception):
    """The holds a clear names are not the holds that stand."""

    exit_code = 3

    def __init__(self, name: str, named: Iterable[str], standing: Iterable[str]):
        self.named = tuple(sorted(named))
        self.standing = tuple(sorted(standing))
        super().__init__(f"profile {name}'s holds changed: the clear names "
                         f"{', '.join(self.named) or 'none'} and "
                         f"{', '.join(self.standing) or 'none'} stand now; nothing changed")


@dataclass(frozen=True)
class Hold:
    """One hold: its id, its profile, when it was set and why, and whether the audit
    logged it."""

    hold: str
    profile: str
    at: str
    reason: str
    logged: bool = True


def holds_path(places: Places, name: str) -> Path:
    return places.state_dir / HOLDS_DIR / f"{name}.json"


def read_file(places: Places, name: str) -> list[Hold]:
    """The holds profile `name`'s hold file lists. A file that can't be read raises
    `HoldFileDamaged`: it is never taken as no hold. On Windows a read refused while the
    file is being replaced is tried again first (`moxi.files.windows_retry`)."""
    path = holds_path(places, name)
    try:
        return _parse(name, files.windows_retry(lambda: path.read_text(encoding="utf-8")))
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as exc:
        raise HoldFileDamaged(places, name, exc) from None


def damage(places: Places, name: str) -> HoldFileDamaged | None:
    """What is wrong with profile `name`'s hold file, or None when it reads or there is
    none."""
    try:
        read_file(places, name)
    except HoldFileDamaged as exc:
        return exc
    return None


def _parse(name: str, text: str) -> list[Hold]:
    value = json.loads(text)
    if not isinstance(value, dict) or not isinstance(value.get("holds"), list):
        raise ValueError("it is no hold file")
    out = []
    for entry in value["holds"]:
        if not isinstance(entry, dict) or not all(
                isinstance(entry.get(k), str) and entry.get(k) for k in ("hold", "at")):
            raise ValueError(f"it lists {entry!r}, which is no hold")
        out.append(Hold(hold=entry["hold"], profile=name, at=entry["at"],
                        reason=str(entry.get("reason", "")), logged=False))
    return out


def standing(places: Places, name: str, history: audit.History | None = None
             ) -> tuple[Hold, ...]:
    """The holds that stand on profile `name`, the audit's first, in the order set; a
    hold the audit doesn't log has `logged` false. Raises `HoldFileDamaged`."""
    history = audit.read_history(places) if history is None else history
    logged, cleared = _replay(history.lines, name)
    out = [hold for hold in logged.values() if hold.hold not in cleared]
    for hold in read_file(places, name):
        if hold.hold not in cleared and hold.hold not in logged:
            out.append(hold)
    return tuple(out)


def refusal(places: Places, name: str) -> str:
    """Why profile `name` may not open now, or "": its history can't be trusted, its hold
    file can't be read, or a hold stands."""
    history = audit.read_history(places)
    found = audit.problem(places, name, history)
    if found:
        return f"{found}; the person runs {audit.REPAIR_COMMAND}"
    try:
        held = standing(places, name, history)
    except HoldFileDamaged as exc:
        return str(exc)
    if held:
        reasons = "; ".join(hold.reason or hold.hold for hold in held)
        return (f"profile {name} is held: {reasons}; the person runs "
                f"{CLEAR_COMMAND.format(name=name)}")
    return ""


def hold(places: Places, name: str, reason: str, who: audit.Who, *, url: str = "") -> Hold:
    """Set a hold on profile `name` for `reason`, by the steps above, under the profile's
    mutex (taken here unless this thread holds it), then send its notice. Raises
    `NotLogged` when its audit line couldn't be written."""
    try:
        new = _hold(places, name, reason, who, url=url)
    except NotLogged as exc:
        notify(places, name, exc.hold)
        raise
    notify(places, name, new)
    return new


def notify(places: Places, name: str, held: Hold) -> str:
    """Send the one notice of `held` through comms' teller under browsers' reserved name,
    to `notify.to`; returns what came of it, "" when nothing was sent. Without comms or a
    target nothing is sent; a send that fails changes nothing."""
    from . import caller, settings

    try:
        target = settings.read_at(places).notify_to
    except Exception:  # noqa: BLE001 - a config that can't be read names no target
        return ""
    api = caller.comms_api() if target else None
    if api is None or not callable(getattr(api, "tell", None)):
        return ""
    text = (f"Browser profile {name} is held: {held.reason}. Nothing retries it. Deal with "
            f"it, then lift the hold with: {CLEAR_COMMAND.format(name=name)}")
    try:
        told = api.tell(NOTICE_NAME, NOTICE_NAME, key=("hold", name, held.hold),
                        to=(target,), text=text)
    except Exception as exc:  # noqa: BLE001 - the hold stands whatever the send did
        return f"raised: {exc}"
    return str(getattr(told, "state", ""))


def _hold(places: Places, name: str, reason: str, who: audit.Who, *, url: str) -> Hold:
    mine = contextlib.nullcontext() if lock.holding(name) else lock.profile_mutex(places, name)
    with mine, lock.audit_mutex(places):
        new = Hold(hold=uuid.uuid4().hex, profile=name, at=stamp(time.time()),  # noqa: MX7 -- a stored stamp
                   reason=reason)
        failed = None
        try:
            audit.append(places, audit.line("hold", "done", who, profile=name, url=url,
                                            detail={"hold": new.hold, "reason": reason}))
        except OSError as exc:
            failed = exc
        # A damaged file is left as it is: it shuts the profile until its repair.
        with contextlib.suppress(HoldFileDamaged):
            _write(places, name, [*read_file(places, name), new])
        if failed is not None:
            audit.mark_needed(places, f"the hold line of profile {name} ({reason}) couldn't "
                              f"be written ({failed})")
            raise NotLogged(new, failed)
        return new


def clear(places: Places, name: str, named: Iterable[str], who: audit.Who) -> tuple[str, ...]:
    """Lift the holds `named` on profile `name`, the person act above. Returns the ids
    cleared, none when no hold stands. Raises `Changed`, `Untrusted`,
    `HoldFileDamaged`, and `ValueError` with no approval."""
    if who.approval is None:
        raise ValueError("a clear is a person act and keeps its approval")
    named = set(named)
    mutex = lock.profile_mutex(places, name) if not lock.holding(name) \
        else contextlib.nullcontext()
    with mutex, lock.audit_mutex(places):
        history = audit.read_history(places)
        found = audit.problem(places, name, history)
        if found:
            raise Untrusted(found)
        now = {hold.hold for hold in standing(places, name, history)}
        if named != now:
            raise Changed(name, named, now)
        if not now:
            return ()
        audit.append(places, audit.line("clear", "done", who, profile=name,
                                        detail={"holds": sorted(now)}))
        holds_path(places, name).unlink(missing_ok=True)
        return tuple(sorted(now))


def settle(places: Places, name: str) -> tuple[Hold, ...]:
    """Bring profile `name`'s hold file in line with an intact audit, under the
    profile's mutex: a hold the audit logs and the file lacks is written back, and one the
    audit cleared is dropped. Returns the holds that stand. With a history that can't be
    trusted the file is left as it is. Raises `HoldFileDamaged`."""
    with lock.profile_mutex(places, name) if not lock.holding(name) else contextlib.nullcontext():
        history = audit.read_history(places)
        now = standing(places, name, history)
        if audit.problem(places, name, history):
            return now
        if {hold.hold for hold in read_file(places, name)} != {hold.hold for hold in now}:
            if now:
                _write(places, name, list(now))
            else:
                holds_path(places, name).unlink(missing_ok=True)
        return now


def write_repair_hold(places: Places, name: str, repair_id: str) -> str:
    """Add the hold repair `repair_id` sets on profile `name` to its hold file, under the
    mutexes the repair holds; returns its id. Raises `HoldFileDamaged`, and writes
    nothing, for a damaged file: the repair moves that one to `kept/` first."""
    hold_id = audit.hold_id_of_repair(repair_id, name)
    kept = [one for one in read_file(places, name) if one.hold != hold_id]
    _write(places, name, [*kept, Hold(hold=hold_id, profile=name, at=stamp(time.time()),  # noqa: MX7 -- a stored stamp
                                      reason=audit.REPAIR_REASON)])
    return hold_id


def repair_file(places: Places, name: str, who: audit.Who) -> tuple[str, str]:
    """Replace profile `name`'s damaged hold file while the audit is intact, under the
    mutexes the repair holds: log a new hold on the profile, move the file to `kept/`
    under a new name, and write a hold file of the holds the audit says stand. Returns the
    kept file's name and the hold's id. The hold is logged first, so a stop at any step
    leaves the profile shut."""
    kept = audit.kept_path(places, f"hold-{name}", ".json")
    hold_id = uuid.uuid4().hex
    audit.append(places, audit.line("hold", "done", who, profile=name, detail={
        "hold": hold_id, "reason": DAMAGED_REASON, "kept": [kept.name]}))
    files.replace(holds_path(places, name), kept)
    settle(places, name)
    return kept.name, hold_id


def _replay(lines: Iterable[AuditLine], name: str) -> tuple[dict[str, Hold], set[str]]:
    logged: dict[str, Hold] = {}
    cleared: set[str] = set()
    for one in lines:
        if one.profile != name or one.result != "done":
            continue
        if one.act == "hold" and isinstance(one.detail.get("hold"), str):
            hold_id = one.detail["hold"]
            logged[hold_id] = Hold(hold=hold_id, profile=name, at=one.at,
                                   reason=str(one.detail.get("reason", "")))
        elif one.act == "clear":
            cleared.update(one.detail.get("holds", ()))
    return logged, cleared


def _write(places: Places, name: str, held: list[Hold]) -> None:
    files.private_dir(places.state_dir / HOLDS_DIR)
    entries = [{"hold": one.hold, "at": one.at, "reason": one.reason} for one in held]
    files.atomic_write(holds_path(places, name),
                       json.dumps({"v": 1, "profile": name, "holds": entries}) + "\n")


__all__ = [
    "CLEAR_COMMAND",
    "Changed",
    "DAMAGED_REASON",
    "HOLDS_DIR",
    "Hold",
    "HoldFileDamaged",
    "NOTICE_NAME",
    "NotLogged",
    "Untrusted",
    "clear",
    "damage",
    "hold",
    "holds_path",
    "notify",
    "read_file",
    "refusal",
    "repair_file",
    "settle",
    "standing",
    "write_repair_hold",
]
