"""browsers' doctor checks: `rows()`, which the announcement's `DOCTOR` names.

Each row is one entry of `CHECKS`, a name and a function of the account's places and
policy; a check that raises gives a `fail` row of its own and hides no other. No row
opens a browser, takes a profile's mutex or writes a profile's state.

- holds: `ok` with no hold waiting; `warn` naming each held profile and its reasons,
  with the command the person runs at their own terminal, over SSH too; `fail` naming a
  hold file that can't be read, with `moxi browsers repair-audit`.
- locks: judged as `lock.recover` judges a record (`lock.examine`). `ok` naming each open
  in use; `warn` naming one left behind, which the next open recovers, one to close first
  because its session ended and its browser runs, or a record that can't be read, each
  with what to do; `off` with no open.
- audit: `ok` when the audit reads whole, browsers' state folder is writable and each
  registered profile has its history and hold file in line with it; `fail` for a
  missing, damaged or unreadable audit, a repair owed or unfinished, a profile with no
  history, a hold file that can't be read, or a state folder that can't be written,
  naming `moxi browsers repair-audit` and, where access is the cause, that it must be
  restored first; `warn` for a hold file out of line with the audit.
- display: whether this system's provider can make a separate display for an agent's
  browser, found without starting one (`display.status`). `ok` naming what it uses and
  each open's display in use; `warn` when it can't, saying why and what would let it,
  for a recorded display that no longer runs or stays separate, and for a display
  folder no open record keeps, which nothing serves once its display has ended.
"""

from __future__ import annotations

from collections.abc import Iterator

from moxi import files
from moxi.doctor import Row

from . import audit, display, holds, lock
from .places import Places, PlacesError, of_account
from .records import RecordError

MODULE = "browsers"
PERSON_RUNS = "the person runs it at their own terminal, over SSH too"


def rows() -> Iterator[Row]:
    """Every check's row."""
    from moxi.config import ConfigError

    from . import settings

    try:
        places = of_account()
    except PlacesError as exc:
        yield Row(MODULE, "places", "fail", exc.reason, exc.fix)
        return
    try:
        policy = settings.read_at(places)
    except ConfigError:
        # The core's settings row says what is wrong with the config.
        return
    for name, check in CHECKS:
        try:
            yield check(places, policy)
        except Exception as exc:  # noqa: BLE001 - one broken check never hides the rest
            yield Row(MODULE, name, "fail", f"the check failed: {exc}")


def _names(policy) -> list[str]:
    return [profile.name for profile in policy.profiles]


def _damaged(places: Places, names: list[str]) -> dict[str, holds.HoldFileDamaged]:
    found = {name: holds.damage(places, name) for name in names}
    return {name: one for name, one in found.items() if one is not None}


def check_holds(places: Places, policy) -> Row:
    history = audit.read_history(places)
    names = _names(policy)
    damaged = _damaged(places, names)
    waiting = []
    for name in names:
        if name in damaged:
            continue
        held = holds.standing(places, name, history)
        if held:
            reasons = "; ".join(one.reason or one.hold for one in held)
            waiting.append((name, reasons))
    detail = "; ".join(f"{name}: {reasons}" for name, reasons in waiting)
    if damaged:
        found = "; ".join(one.found for one in damaged.values())
        return Row(MODULE, "holds", "fail", f"{found}; held: {detail}" if detail else found,
                   f"{next(iter(damaged.values())).fix}: {PERSON_RUNS}")
    if not waiting:
        return Row(MODULE, "holds", "ok", "no hold is waiting for the person")
    fix = " or ".join(holds.CLEAR_COMMAND.format(name=name) for name, _ in waiting)
    return Row(MODULE, "holds", "warn", f"held: {detail}", f"{fix}: {PERSON_RUNS}")


def check_locks(places: Places, policy) -> Row:
    live, found, fixes = [], [], []
    lock_dir = places.state_dir / lock.LOCKS_DIR
    names = sorted(path.stem for path in lock_dir.glob("*.json")) if lock_dir.is_dir() else []
    for name in names:
        try:
            record, refused = lock.examine(places, name)
        except OSError as exc:
            found.append(f"profile {name}'s open record can't be read ({exc})")
            fixes.append(f"restore this account's access to {lock.record_path(places, name)}")
            continue
        if refused is not None and refused.kind == lock.BUSY:
            owner = "the person" if record.owner.kind == "person" else (
                record.owner.comms or f"session {record.owner.session}")
            live.append(f"{name} ({record.phase}, {owner})")
        elif refused is not None:
            found.append(refused.reason)
            fixes.append(refused.fix)
        elif record is not None:
            found.append(f"profile {name}'s {record.phase} open was left behind")
            fixes.append(f"the next open of {name} recovers it")
    if found:
        return Row(MODULE, "locks", "warn", "; ".join(found), "; ".join(fixes))
    if not live:
        return Row(MODULE, "locks", "off", "no profile is open")
    return Row(MODULE, "locks", "ok", "open: " + ", ".join(live))


def check_audit(places: Places, policy) -> Row:
    repair_fix = f"{audit.REPAIR_COMMAND}: {PERSON_RUNS}"
    history = audit.read_history(places)
    if history.state == audit.UNREADABLE or (
            places.state_dir.is_dir() and not files.writable(places.state_dir)):
        detail = history.problem or f"{places.state_dir} can't be written"
        return Row(MODULE, "audit", "fail", detail,
                   f"restore this account's access to {places.state_dir}, then "
                   f"{repair_fix}")
    names = _names(policy)
    found = [audit.problem(places, name, history) for name in names]
    found = [one for one in found if one]
    record = audit.read_repair(places)
    if record is not None or found or (not history.intact and history.state != audit.MISSING):
        detail = found[0] if found else (history.problem or record.reason)
        return Row(MODULE, "audit", "fail", detail, repair_fix)
    if history.state == audit.MISSING:
        return Row(MODULE, "audit", "off", "no audit yet: no profile is registered")
    damaged = _damaged(places, names)
    if damaged:
        first = next(iter(damaged.values()))
        return Row(MODULE, "audit", "fail", first.found, f"{first.fix}: {PERSON_RUNS}")
    for name in names:
        listed = {one.hold for one in holds.read_file(places, name)}
        now = {one.hold for one in holds.standing(places, name, history)}
        if listed != now:
            return Row(MODULE, "audit", "warn",
                       f"profile {name}'s hold file is out of line with the audit",
                       "the next open or clear of the profile settles it")
    count = len(history.lines)
    return Row(MODULE, "audit", "ok",
               f"{count} line{'' if count == 1 else 's'}, readable and in line with the holds")


def check_display(places: Places, policy) -> Row:
    found = display.status(places)
    if not found.available:
        return Row(MODULE, "display", "warn", found.detail, found.fix)
    used, problems, keep = [], [], []
    lock_dir = places.state_dir / lock.LOCKS_DIR
    names = sorted(path.stem for path in lock_dir.glob("*.json")) if lock_dir.is_dir() else []
    for name in names:
        try:
            record = lock.read_open(places, name)
        except (OSError, RecordError):
            continue
        if record is None or record.display is None:
            continue
        keep.append(record.display.resources.get("generation", ""))
        problem = display.probe(record.display)
        shown = record.display.resources.get("display") or record.display.resources.get(
            "desktop", "")
        if problem:
            problems.append(f"profile {name}'s display: {problem}")
        else:
            used.append(f"{name} ({shown})")
    left = display.abandoned(places, keep)
    if left:
        problems.append("display folders no open keeps: " + ", ".join(
            str(path) for path in left))
    if problems:
        return Row(MODULE, "display", "warn", "; ".join(problems),
                   "the next open of the profile recovers it and its display; a folder no open "
                   "keeps holds only a used key and can be removed by hand once its "
                   "display has ended")
    detail = found.detail + ("; in use: " + ", ".join(used) if used else "")
    return Row(MODULE, "display", "ok", detail)


#: The checks, in the order their rows show.
CHECKS = (
    ("holds", check_holds),
    ("locks", check_locks),
    ("audit", check_audit),
    ("display", check_display),
)


__all__ = [
    "CHECKS",
    "check_audit",
    "check_display",
    "check_holds",
    "check_locks",
    "rows",
]
