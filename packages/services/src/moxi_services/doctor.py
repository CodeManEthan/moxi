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
import time
from collections.abc import Iterator

import moxi.config
import moxi.units as units
from moxi.doctor import Row

from . import alerts, approvals, awake, projects_link, rows as rows_, state, store
from .errors import Busy, ServicesError, TooNew, UpgradeRefused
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
#: The fix for a ring answered `off`, in words: which of the two applies is in the row's
#: detail, so neither is the row's command.
RING_OFF_FIX = ("Open a Claude chat with the Moxi connector so its startup records the "
                "address, or turn ringing on with moxi config set comms "
                "connector.ring_chat true")
#: The fix for a ring answered `failed`, in words; its command is `moxi doctor comms`.
RING_FAILED_FIX = ("Check the connector's ring in comms' checks; the next alert pass "
                   "rings again")
#: What is wrong with a user row, by its verdict's cause (`verdict.CAUSES`) and state,
#: with `{what}` for "timer", "daemon" or "service". A cause with one sentence has it
#: under None.
_VERDICT_PROBLEMS = {
    "removing": {None: "The removal of this {what} was started and never finished"},
    "unknown": {None: "Services could not read this {what}'s state, so it is not known "
                      "whether it runs"},
    "missing": {"fail": "This {what} is on, but its unit is missing from the system, so "
                        "it does not run",
                "warn": "This {what}'s unit is missing from the system"},
    "not-wrapped": {None: "This adopted timer lost the wrapper services gave it, so its "
                          "runs are neither held nor recorded"},
    "stopped": {None: "This daemon was stopped by hand and has not been started again"},
    "not-running": {None: "This daemon is on, but it is not running"},
    "no-login": {None: "This daemon runs now, but it will not start at the next login"},
    "running-off": {None: "This daemon is off, but it still runs until the next login"},
    "login-off": {None: "This daemon is off, but it is still set to start at login"},
    "armed-off": {None: "This timer is off, but its schedule is still armed, so it "
                        "keeps running"},
    "not-armed": {None: "This timer is on, but its schedule is not armed, so it never "
                        "runs"},
    "schedule-failed": {None: "This timer's schedule failed, so it does not run"},
    "paused": {"fail": "This timer's pause record could not be read, so it is not known "
                       "whether it is paused",
               "warn": "This timer is kept off by a pause that ends only when someone "
                       "resumes it"},
    "last-run": {None: "The last run of this {what} failed"},
    "health": {"fail": "This daemon is running, but its health check fails",
               "warn": "This daemon is running, but its health check gives a warning"},
}
#: The everyday word for a row's kind.
_KIND_WORDS = {"daemon": "daemon", "timer": "timer", "triggered": "service"}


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
        yield _unread_timers_row(
            f"the read timed out after {STATUS_SECONDS:g} s",
            "The read of this account's armed timers timed out, so one that no row "
            "holds may be missing")
        return
    if not inventory.ok:
        yield _unread_timers_row(
            inventory.problem,
            "Some of this account's armed timers could not be read, so one that no "
            "row holds may be missing")
    windows = inventory.backend == "schtasks"
    held = {row.unit.casefold() if windows else row.unit
            for row in found if row.unit is not None}
    taken = {row.name for row in found} | set(own_units())
    for ref in inventory.refs:
        if is_own_ref(ref) or (ref.casefold() if windows else ref) in held:
            continue
        name = _register_name(ref, taken)
        yield Row(MODULE, f"timer:{ref}", "warn",
                  f"{ref} is armed, but no services row holds it",
                  problem="A timer is armed on this account that the services list does "
                          "not hold",
                  fix_words=f"Add it to the services list as {name}, which leaves it on",
                  fix_command=["moxi", "services", "add", name, "--unit", ref, "--timer",
                               "--enable"])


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
        if count == 1:
            problem = "A timer or daemon runs without the operator's approval"
            words = "Approve it at the operator's own terminal"
        else:
            problem = "Some timers or daemons run without the operator's approval"
            words = ("Approve each one at the operator's own terminal: the first with "
                     "this command, the others the same way with their own ids")
        yield Row(MODULE, APPROVALS_ROW, "warn",
                  f"{count} row{'s' if count != 1 else ''} run{'' if count != 1 else 's'} "
                  f"without approval: {named}" + (f", and {more} more" if more > 0 else ""),
                  problem=problem, fix_words=words,
                  fix_command=["moxi", "services", "approve", unapproved[0]])
    for ident, seen in found:
        if seen.state == approvals.CHANGED:
            yield Row(MODULE, f"approval:{ident}", "warn",
                      f"{ident} changed since it was approved; a changed timer is turned "
                      "off and its approval ended at the approval watch's next pass, a "
                      "changed daemon's new version is held back, and the operator is "
                      "told; a module's own daemon stays as it is, and a turn-on from any "
                      "run but the operator's asks again",
                      problem="A timer or daemon was changed after the operator "
                              "approved it",
                      fix_words="Look at it as it is now; if the change is wanted, "
                                f"approve it with moxi services approve {ident}",
                      fix_command=["moxi", "services", "show", ident])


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
                  problem="A message from services has not reached the operator yet",
                  fix_words="Check whether comms can deliver it; the next moxi services "
                            "command or pass of the approval watch sends it again",
                  fix_command=["moxi", "doctor", "comms"])
    if record is None or name is None or units.backend() is None:
        return
    try:
        done, found = within(lambda: state.read_one(watch.watch_row(name)), STATUS_SECONDS)
    except Exception:  # noqa: BLE001 - a read that fails tells nothing here
        return
    if not done or found is None or found.state == "unknown":
        return
    how = ("missing" if found.state in ("missing", "nobackend")
           else "off" if watch.is_off(found) else None)
    if how is not None:
        yield Row(MODULE, WATCH_ROW, "fail",
                  f"the approval watch {rows_.row_id(MODULE, name)} is {how} while "
                  "something is approved, so nothing is checked or delivered",
                  problem=("The approval watch is missing while something is approved, "
                           "so no change is caught or reported" if how == "missing" else
                           "The approval watch is off while something is approved, so "
                           "no change is caught or reported"),
                  fix_words="Install services again, which puts the approval watch "
                            "back; any moxi services command that changes something "
                            "does so too",
                  fix_command=["moxi", "install", "services"])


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


def _unread_timers_row(why: str, problem: str) -> Row:
    """The `timer inventory` row: `why` is what the read said, `problem` its sentence."""
    return Row(MODULE, TIMERS_ROW, "warn",
               "this account's armed timers were not all read, so one that no services row "
               f"holds may be missing here: {why}", problem=problem)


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


def _verdict_problem(row, verdict) -> str:
    """What is wrong with user row `row`, from its verdict's cause and state."""
    what = _KIND_WORDS.get(row.kind, "timer or daemon")
    found = _VERDICT_PROBLEMS.get(verdict.cause, {})
    sentence = found.get(verdict.state) or found.get(None)
    if sentence is None:
        sentence = ("This {what} is not as it should be" if verdict.state == "warn"
                    else "This {what} does not work as it should")
    return sentence.format(what=what)


def _store_rows() -> Iterator[Row]:
    try:
        found = store.read_rows()
    except TooNew as exc:
        yield Row(MODULE, "store", "fail", exc.reason, exc.fix,
                  problem="The services list was written by a newer version of "
                          "services, so this one cannot read it")
        return
    except Busy as exc:
        yield Row(MODULE, "store", "warn", exc.reason, exc.fix,
                  problem="Another process kept the services list locked, so its rows "
                          "were not checked")
        return
    except UpgradeRefused as exc:
        yield Row(MODULE, "store", "fail", exc.reason, exc.fix,
                  problem="Moxi refused to upgrade the services list, so its rows were "
                          "not checked")
        return
    except ServicesError as exc:
        yield Row(MODULE, "store", "fail", exc.reason, exc.fix,
                  problem="The services list could not be read, so its rows were not "
                          "checked")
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
            yield Row(MODULE, view.row.id, verdict.state, verdict.reason, verdict.fix,
                      problem=_verdict_problem(view.row, verdict))
    for row in found:
        if row.name in own:
            yield Row(MODULE, row.id, "warn",
                      f"a stored row named {row.name} is hidden by services' own "
                      f"{own[row.name]} {row.id}",
                      problem="A row you added has the name of one of services' own "
                              "units, so it never shows",
                      fix_words="Remove the row you added",
                      fix_command=["moxi", "services", "remove", row.name])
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
                  f"checked: {exc.reason}", exc.fix,
                  problem="Projects could not be read, so the rows' project keys were "
                          "not checked")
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
                      problem=("A services row names a project that projects does "
                               "not have" if len(keys[key]) == 1 else
                               "Some services rows name a project that projects does "
                               "not have"),
                      fix_words=f"Add it with moxi projects add {key} --root DIR, "
                                "giving the project's folder, or remove those rows and "
                                "add them again without --project")


def alerts_row(*, now: float | None = None, comms=alerts.LOAD) -> Row:
    """The alert pass's row. `comms` stands in for comms' API (None: comms is absent; by
    default it is loaded here)."""
    try:
        enabled = bool(moxi.config.load(MODULE, state.schema())["alerts.enabled"])
    except moxi.config.ConfigError as exc:
        return Row(MODULE, ALERTS_ROW, "warn",
                   f"services' config can't be read, so the alert switch is unknown: "
                   f"{exc.problem}", exc.fix,
                   problem="Services' settings could not be read, so it is not known "
                           "whether alerts are on")
    if not enabled:
        return Row(MODULE, ALERTS_ROW, "off",
                   "alerts.enabled is off: no pass tells anyone of a failing check",
                   "moxi config set services alerts.enabled true")
    comms = alerts.comms_api() if comms is alerts.LOAD else comms
    if comms is None:
        return Row(MODULE, ALERTS_ROW, "warn", "alerts are on and comms is absent",
                   problem="Alerts are on, but comms is not installed, so nobody is "
                           "told of a failing check",
                   fix_words="Install comms", fix_command=["moxi", "install", "comms"])
    owner = alerts.queue_owner(comms)
    if not owner.name:
        unset = owner.why == "no queue owner is set"
        detail = "comms has no queue owner" if unset else owner.why
        if owner.fix != alerts.OWNER_FIX:
            # The fix of comms' config error, as that error gives it.
            return Row(MODULE, ALERTS_ROW, "warn", f"alerts are on and {detail}",
                       owner.fix,
                       problem="Alerts are on, but comms' settings could not be read, "
                               "so nobody is told of a failing check")
        return Row(MODULE, ALERTS_ROW, "warn", f"alerts are on and {detail}",
                   problem=("Alerts are on, but comms has no queue owner, so nobody is "
                            "told of a failing check" if unset else
                            "Alerts are on, but comms' queue owner could not be read, "
                            "so nobody is told of a failing check"),
                   fix_words=f"Name the queue owner: {alerts.OWNER_FIX}")
    try:
        record = alerts.read_record()
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return Row(MODULE, ALERTS_ROW, "warn",
                   f"{alerts.path()} doesn't read ({exc}); the next pass starts its "
                   f"counts again",
                   problem="The alert pass's record could not be read, so the next "
                           "pass starts its counts again",
                   fix_words="Run an alert pass now, which writes the record again",
                   fix_command=["moxi", "services", "alerts"])
    now = time.time() if now is None else float(now)
    ring = record.ring
    if (ring is not None and ring.state in ("off", "failed")
            and now - alerts.epoch(ring.at) <= RING_WARN_S):
        why = f": {ring.why}" if ring.why else ""
        if ring.state == "off":
            return Row(MODULE, ALERTS_ROW, "warn",
                       f"ringing the operator's chat is off{why}; an alert its owner "
                       f"didn't read waits in the comms mail",
                       problem="Ringing the operator's chat is off, so an alert nobody "
                               "read waits in the comms mail",
                       fix_words=RING_OFF_FIX)
        return Row(MODULE, ALERTS_ROW, "warn",
                   f"the last ring of the operator's chat failed{why}",
                   problem="The last ring of the operator's chat failed",
                   fix_words=RING_FAILED_FIX, fix_command=["moxi", "doctor", "comms"])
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
                           "timer isn't refused",
                   problem="Turns is broken, so a shell command that turns on a timer "
                           "is not refused",
                   fix_words="Run turns' checks to see what is wrong with it",
                   fix_command=["moxi", "doctor", "turns"])
    try:
        enabled = bool(moxi.config.load(MODULE, state.schema())[SWITCH])
    except moxi.config.ConfigError as exc:
        return row("warn", "services' config can't be read, so the guard's switch is "
                           f"unknown: {exc.problem}", exc.fix,
                   problem="Services' settings could not be read, so it is not known "
                           "whether the schedule guard is on")
    ids = (GUARD_ID, SCRIPTS_GUARD_ID)
    on, problem = _in_turns(ids)
    listed = [i for i in ids if i in on and "list" in on[i].by]
    if not enabled and not listed:
        return row("off", f"{SWITCH} is off, so a shell command that turns on a timer isn't "
                          "refused", f"moxi config set services {SWITCH} true")
    by = " and ".join([SWITCH] * enabled + ["turns' guards.run"] * bool(listed))
    sentence = "The schedule guard is on, but turns reports a problem with it"
    if problem is None and enabled and len(on) < len(ids):
        problem = "it has no " + " or ".join(i for i in ids if i not in on)
        sentence = "The schedule guard is on, but turns does not run every part of it"
    if problem is not None:
        return row("warn", f"on ({by}), but turns' guard loader reports: {problem}",
                   problem=sentence,
                   fix_words="Run turns' checks to see what its guard loader reports",
                   fix_command=["moxi", "doctor", "turns"])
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
