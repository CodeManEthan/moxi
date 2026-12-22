"""services' doctor checks: `rows()`, which the announcement's `DOCTOR` names.

The core's own doctor already reports every module's daemons and timers, and a written
row's unit as the core sees it (declared against installed, a refusal, an editable
install, a wrapped timer's last run line), each with its fix. These rows add only what
services knows, and repeat none of those:

- store: `fail` when services' store can't be read or is newer than this code; `warn`
  while it stays locked. A missing store is `ok`: the first add makes it.
- `services/<name>`, one per user row: the row's verdict, with its reason and fix. A
  stored row named as one of services' own units (`services/alerts`) is hidden by that
  module row, so it gets a `warn` instead, fixed by removing it; the module row itself
  is the core's doctor's.
- `project:<key>`, for a project key rows carry: `off` while projects is not installed
  (the rows keep their keys; needing projects, unless it is there but won't load),
  `warn` for a key projects does not have.
- `timer:<ref>`, one per armed timer no user row or Moxi unit holds: `warn`, with the
  command that registers it without turning it off.
- `timer inventory`, only when the armed timers were not all read: `warn`, with why. The
  timers that were read keep their rows.
- `message:<id>`, one per message the operator hasn't heard: `fail`, "the operator
  hasn't been told that ..." with what it tells of.
- `approval watch`, while something is approved and the approval watch's unit is off or
  missing: `fail`.
- `alerts`, the alert pass, read from its record and comms' settings (it never rings):
  `off` while `alerts.enabled` is false; `warn` with no comms, no queue owner (or a comms
  config that doesn't read, with its own fix), a record that doesn't read, or a ring of
  the last day answered `off` or `failed`; `ok` otherwise, with the last day's alerts
  counted by reader.
- `schedule guard`: `off` while turns isn't installed (needing turns) or nothing turns the
  guard on, neither its switch `schedule_guard.enabled` nor turns' `guards.run`, each with
  its fix; `warn` when turns won't load, the config doesn't read, or turns' guard loader
  doesn't take a guard that is on; `ok` while it is on, naming what turned it on.

They finish inside the doctor's limit whatever the row count: each supervisor read gets
`STATUS_SECONDS` in a worker thread. A status read that overruns leaves every stored row
`warn`, "unknown: the supervisor did not answer", and runs no health check; a timer
inventory that overruns gives its one `timer inventory` row. Otherwise every running
daemon's health check starts at once, each under its own limit.
"""

from __future__ import annotations

import re
import shlex
import subprocess
import sys
import time
from collections.abc import Iterator

import moxi.config
import moxi.units as units
from moxi.doctor import Row

from . import alerts, approvals, awake, projects_link, rows as rows_, state, store
from .errors import Busy, ServicesError, TooNew
from .rows import MODULE, is_own_ref, own_units
from .verdict import views, within

#: The row that says the timer inventory was not read in full.
TIMERS_ROW = "timer inventory"
#: Seconds the doctor waits for the supervisor read.
STATUS_SECONDS = 3.0
#: The alert pass's row.
ALERTS_ROW = "alerts"
#: The schedule guard's row.
SCHEDULE_GUARD_ROW = "schedule guard"
#: The row that counts the rows running without approval.
APPROVALS_ROW = "approvals"
#: How many of those rows the approvals row names.
APPROVALS_NAMED = 3
#: How long a ring answered `off` or `failed` keeps the `alerts` row at `warn`, in
#: seconds: the day a ring stays owed.
RING_WARN_S = awake.OWED_S
#: The fix for a ring answered `off`.
RING_OFF_FIX = ("open a Claude chat with the Moxi connector so its startup records the "
                "address, or moxi config set comms connector.ring_chat true")
#: The fix for a ring answered `failed`.
RING_FAILED_FIX = ("the next pass rings again; moxi doctor comms shows the connector's "
                   "ring")


def rows() -> Iterator[Row]:
    """Every check's row."""
    yield from _store_rows()
    yield from _unregistered_timer_rows()
    yield from _approval_rows()
    yield from _told_rows()
    yield alerts_row()
    yield schedule_guard_row()


def _unregistered_timer_rows() -> Iterator[Row]:
    """One warning for each armed timer no user row or Moxi unit holds, and one when the
    armed timers were not all read."""
    try:
        found = store.read_rows()
    except ServicesError:
        return
    done, inventory = within(units.armed_timers, STATUS_SECONDS)
    if not done:
        yield _unread_timers_row(f"the read timed out after {STATUS_SECONDS:g} s")
        return
    if not inventory.ok:
        yield _unread_timers_row(inventory.problem)
    windows = inventory.backend == "schtasks"
    held = {row.unit.casefold() if windows else row.unit
            for row in found if row.unit is not None}
    taken = {row.name for row in found} | set(own_units())
    for ref in inventory.refs:
        if is_own_ref(ref) or (ref.casefold() if windows else ref) in held:
            continue
        name = _register_name(ref, taken)
        fix = _command(["moxi", "services", "add", name, "--unit", ref, "--timer",
                        "--enable"])
        yield Row(MODULE, f"timer:{ref}", "warn",
                  f"{ref} is armed, but no services row holds it", fix)


def _approval_rows() -> Iterator[Row]:
    """One `warn` row counting the timers and daemons that run without approval, naming
    the first few, and one `warn` row for each row changed since it was approved. Read
    within `STATUS_SECONDS`; a read that can't be made gives no row."""
    try:
        done, found = within(_approval_states, STATUS_SECONDS)
    except Exception:  # noqa: BLE001 - a read that fails tells nothing here
        return
    if not done:
        return
    unapproved = [ident for ident, seen in found if seen.state == approvals.UNAPPROVED]
    if unapproved:
        named = ", ".join(unapproved[:APPROVALS_NAMED])
        more = len(unapproved) - APPROVALS_NAMED
        count = len(unapproved)
        yield Row(MODULE, APPROVALS_ROW, "warn",
                  f"{count} row{'s' if count != 1 else ''} run{'' if count != 1 else 's'} "
                  f"without approval: {named}" + (f", and {more} more" if more > 0 else ""),
                  "the operator approves each at their own terminal: moxi services "
                  "approve ID")
    for ident, seen in found:
        if seen.state == approvals.CHANGED:
            yield Row(MODULE, f"approval:{ident}", "warn",
                      f"{ident} changed since it was approved; a changed timer is turned "
                      "off and its approval ended at the approval watch's next pass, a "
                      "changed daemon's new version is held back, and the operator is "
                      "told; a module's own daemon stays as it is, and a turn-on from any "
                      "run but the operator's asks again",
                      f"moxi services show {ident} shows it; moxi services approve "
                      f"{ident} approves it as it is now")


#: The row for the approval watch.
WATCH_ROW = "approval watch"


def _told_rows() -> Iterator[Row]:
    """A `fail` row for each message the operator hasn't heard, and one while something
    is approved and the approval watch is off or missing."""
    from . import told, watch

    try:
        unheard = told.unheard()
        record = store.read_watch()
        name = watch.declared_name()
    except ServicesError:
        return
    for message in unheard:
        yield Row(MODULE, f"message:{message.id}", "fail",
                  f"the operator hasn't been told that {message.subject}",
                  "the next moxi services command or pass of the approval watch delivers "
                  "it through comms; moxi doctor comms shows whether comms can")
    if record is None or name is None or units.backend() is None:
        return
    try:
        done, found = within(lambda: state.read_one(watch.watch_row(name)), STATUS_SECONDS)
    except Exception:  # noqa: BLE001 - a read that fails tells nothing here
        return
    if not done or found is None or found.state == "unknown":
        return
    how = ("missing" if found.state in ("missing", "nobackend")
           else "off" if found.enabled is False else None)
    if how is not None:
        yield Row(MODULE, WATCH_ROW, "fail",
                  f"the approval watch {rows_.row_id(MODULE, name)} is {how} while "
                  "something is approved, so nothing is checked or delivered",
                  "any moxi services command that changes something puts it back, or "
                  "moxi install services")


def _approval_states() -> list[tuple[str, approvals.State]]:
    """Each timer's and daemon's approval state, by id: the user's rows, then the
    modules'."""
    own = own_units()
    found = [row for row in store.read_rows() if row.name not in own]
    modules, _problems = rows_.module_rows()
    found += modules
    found = [row for row in found if approvals.applies(row)]
    if not found:
        return []
    ledger = store.read_ledger()
    states = state.read(found)
    out = []
    for row in found:
        seen = approvals.state_of(row, ledger, flag=state.flag(row), st=states.get(row.id),
                                  digest=lambda row=row: approvals.read_digest(row))
        if seen is not None:
            out.append((row.id, seen))
    return out


def _unread_timers_row(problem: str) -> Row:
    return Row(MODULE, TIMERS_ROW, "warn",
               "this account's armed timers were not all read, so one that no services row "
               f"holds may be missing here: {problem}")


def _register_name(ref: str, taken: set[str]) -> str:
    """A valid unused services name derived from supervisor ref `ref`."""
    base = ref.removesuffix(".timer").casefold()
    base = re.sub(r"[^a-z0-9]+", "-", base).strip("-") or "timer"
    name = base
    place = 2
    while name in taken:
        name = f"{base}-{place}"
        place += 1
    taken.add(name)
    return name


def _command(argv: list[str]) -> str:
    """One command line for this system's shell."""
    return subprocess.list2cmdline(argv) if sys.platform == "win32" else shlex.join(argv)


def _store_rows() -> Iterator[Row]:
    try:
        found = store.read_rows()
    except TooNew as exc:
        yield Row(MODULE, "store", "fail", exc.reason, exc.fix)
        return
    except Busy as exc:
        yield Row(MODULE, "store", "warn", exc.reason, exc.fix)
        return
    except ServicesError as exc:
        yield Row(MODULE, "store", "fail", exc.reason, exc.fix)
        return
    count = len(found)
    yield Row(MODULE, "store", "ok",
              f"{count} row{'s' if count != 1 else ''} at {store.path()}" if count
              else "no rows yet: the first `moxi services add` makes them")
    if not found:
        return
    own = own_units()
    seen = [row for row in found if row.name not in own]
    if seen:
        for view in views(seen, check_health=True, status_seconds=STATUS_SECONDS,
                          health_seconds=state.HEALTH_SECONDS):
            verdict = view.verdict
            yield Row(MODULE, view.row.id, verdict.state, verdict.reason, verdict.fix)
    for row in found:
        if row.name in own:
            yield Row(MODULE, row.id, "warn",
                      f"a stored row named {row.name} is hidden by services' own "
                      f"{own[row.name]} {row.id}", f"moxi services remove {row.name}")
    yield from _projects(found)


def _projects(found) -> Iterator[Row]:
    keys: dict[str, list[str]] = {}
    for row in found:
        if row.project is not None:
            keys.setdefault(row.project, []).append(row.name)
    if not keys:
        return
    try:
        known = projects_link.known_keys()
    except ServicesError as exc:
        yield Row(MODULE, "project keys", "warn",
                  f"projects could not be read, so the rows' project keys were not "
                  f"checked: {exc.reason}", exc.fix)
        return
    needs = "projects" if known is None and projects_link.absent() else None
    for key in sorted(keys, key=lambda k: (k.casefold(), k)):
        names = ", ".join(keys[key])
        if known is None:
            yield Row(MODULE, f"project:{key}", "off",
                      f"projects is not installed; {names} keep the key", needs=needs)
        elif key.casefold() not in known:
            yield Row(MODULE, f"project:{key}", "warn",
                      f"projects has no project {key}, which {names} name",
                      f"add it with `moxi projects add {key} --root DIR`, or remove "
                      f"those rows and add them again without --project")


def alerts_row(*, now: float | None = None, comms=alerts.LOAD) -> Row:
    """The alert pass's row. `comms` stands in for comms' API (None: comms is absent; by
    default it is loaded here)."""
    try:
        enabled = bool(moxi.config.load(MODULE, state.schema())["alerts.enabled"])
    except moxi.config.ConfigError as exc:
        return Row(MODULE, ALERTS_ROW, "warn",
                   f"services' config can't be read, so the alert switch is unknown: "
                   f"{exc.problem}", exc.fix)
    if not enabled:
        return Row(MODULE, ALERTS_ROW, "off",
                   "alerts.enabled is off: no pass tells anyone of a failing check",
                   "moxi config set services alerts.enabled true")
    comms = alerts.comms_api() if comms is alerts.LOAD else comms
    if comms is None:
        return Row(MODULE, ALERTS_ROW, "warn", "alerts are on and comms is absent",
                   "moxi install comms")
    owner = alerts.queue_owner(comms)
    if not owner.name:
        detail = ("comms has no queue owner" if owner.why == "no queue owner is set"
                  else owner.why)
        return Row(MODULE, ALERTS_ROW, "warn", f"alerts are on and {detail}", owner.fix)
    try:
        record = alerts.read_record()
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return Row(MODULE, ALERTS_ROW, "warn",
                   f"{alerts.path()} doesn't read ({exc}); the next pass starts its "
                   f"counts again", "moxi services alerts runs a pass now")
    now = time.time() if now is None else float(now)
    ring = record.ring
    if (ring is not None and ring.state in ("off", "failed")
            and now - alerts.epoch(ring.at) <= RING_WARN_S):
        why = f": {ring.why}" if ring.why else ""
        if ring.state == "off":
            return Row(MODULE, ALERTS_ROW, "warn",
                       f"ringing the operator's chat is off{why}; an alert its owner "
                       f"didn't read waits in the comms mail", RING_OFF_FIX)
        return Row(MODULE, ALERTS_ROW, "warn",
                   f"the last ring of the operator's chat failed{why}", RING_FAILED_FIX)
    counts: dict[str, int] = {}
    for reader in record.readers.values():
        if now - alerts.epoch(reader.first_at) <= awake.OWED_S:
            counts[reader.reader] = counts.get(reader.reader, 0) + 1
    if not counts:
        return Row(MODULE, ALERTS_ROW, "ok", "on; no alert in the last day")
    total = sum(counts.values())
    by = ", ".join(f"{counts[name]} {name}" for name in awake.READERS if name in counts)
    return Row(MODULE, ALERTS_ROW, "ok",
               f"on; {total} alert{'s' if total != 1 else ''} in the last day, by "
               f"reader: {by}")


def schedule_guard_row() -> Row:
    """The schedule guard's row: `off` without turns or with nothing turning it on, `warn`
    when it is on and turns didn't take it, else `ok`. The guard is two in turns, one for a
    command and one for a script file (`moxi_services.guards`); the switch turns both on,
    turns' `guards.run` the ones it names."""
    from moxi import modules

    from .schedule import GUARD_ID, SCRIPTS_GUARD_ID, SWITCH

    def row(state_: str, detail: str, fix: str | None = None, **more) -> Row:
        return Row(MODULE, SCHEDULE_GUARD_ROW, state_, detail, fix, **more)

    turns = modules.load("turns")
    if turns.state == modules.ABSENT:
        return row("off", "turns isn't installed, so a shell command that turns on a timer "
                          "isn't refused", "moxi install turns", needs="turns")
    if not turns.ok:
        why = turns.reason or f"turns is {turns.state}"
        return row("warn", f"turns is broken ({why}), so a shell command that turns on a "
                           "timer isn't refused", "moxi doctor turns")
    try:
        enabled = bool(moxi.config.load(MODULE, state.schema())[SWITCH])
    except moxi.config.ConfigError as exc:
        return row("warn", "services' config can't be read, so the guard's switch is "
                           f"unknown: {exc.problem}", exc.fix)
    ids = (GUARD_ID, SCRIPTS_GUARD_ID)
    on, problem = _in_turns(ids)
    listed = [i for i in ids if i in on and "list" in on[i].by]
    if not enabled and not listed:
        return row("off", f"{SWITCH} is off, so a shell command that turns on a timer isn't "
                          "refused", f"moxi config set services {SWITCH} true")
    by = " and ".join([SWITCH] * enabled + ["turns' guards.run"] * bool(listed))
    if problem is None and enabled and len(on) < len(ids):
        problem = "it has no " + " or ".join(i for i in ids if i not in on)
    if problem is not None:
        return row("warn", f"on ({by}), but turns' guard loader reports: {problem}",
                   "moxi doctor turns")
    if GUARD_ID not in on:
        return row("ok", f"on ({by}) for script files alone: a script that turns on a timer "
                         "or a login service is refused, such a command isn't")
    if SCRIPTS_GUARD_ID not in on:
        return row("ok", f"on ({by}) for commands alone: one that turns on a timer or a "
                         "login service is refused and sent to moxi services, a script "
                         "file that does isn't")
    return row("ok", f"on ({by}): a shell command that turns on a timer or a login service "
                     "is refused and sent to moxi services")


def _in_turns(ids: tuple[str, ...]) -> tuple[dict, str | None]:
    """The guards of `ids` that turns' guard loader has on, by id, and what it reports
    against them, or None. turns' public names offer no read of which guards are on, so
    this imports its loader; one that can't be read is the problem."""
    import importlib

    try:
        loaded = importlib.import_module("moxi_turns.guards").load()
    except Exception as exc:  # noqa: BLE001 - a loader that can't be read is the problem
        return {}, f"{type(exc).__name__}: {exc}"
    problems = [p.reason for p in loaded.problems if p.id in (*ids, MODULE)]
    found = {i: loaded.get(i) for i in ids}
    return ({i: on for i, on in found.items() if on is not None},
            "; ".join(problems) if problems else None)


__all__ = ["ALERTS_ROW", "APPROVALS_NAMED", "APPROVALS_ROW", "RING_FAILED_FIX", "RING_OFF_FIX", "RING_WARN_S",
           "SCHEDULE_GUARD_ROW", "STATUS_SECONDS", "alerts_row", "rows",
           "schedule_guard_row"]
