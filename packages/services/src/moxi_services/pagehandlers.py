"""The handlers of services' page (`moxi_services.page` declares the routes), and the
poller that feeds its stream.

Each read and act is a plain function, which loopback's base runs off the event loop on
its threads. None calls `moxi.aio.offload` itself: a worker thread has no loop to offload
from.

**Reads** list every row the way `moxi services list --json` does: the user's rows from
the store, then every installed module's daemons and timers, one supervisor read, and each
row's verdict. A read never runs a health check. A running daemon's last health result
comes from the poller's last health pass, the same way `moxi services watch` carries one
between its passes. The supervisor read gets `STATUS_SECONDS`, past which every row is
`unknown`, "the supervisor did not answer". A store that can't be read is a 200 with
`state` `error` and the reason, and any other failure is `error` with a fixed sentence
naming only the exception's class, logged once.

**Acts** each check the request, then hand the act to services' one job thread
(`moxi_services.jobs`) and answer 202 with `/api/status?job=<id>` at once. The thread
runs the act the verb runs (`moxi_services.acts`), recorded as made by the page, and the
status route gives its state, lines and fix.

- A confirmed act's job id is its idempotency key. Within one server's life loopback
  answers a repeat of the key itself. A repeat it has dropped (it keeps the last 1,024)
  finds the job here, for the same act on the same row, and gets the same link, acting
  nothing; for another act or row it is a 422. After a restart, a key is new: stop
  and disable end where the first did, a remove of a removed row's id is refused here,
  and a start, run or restart runs again.
- Before the 202, a handler checks only what needs no lock and no supervisor: the row
  exists (an unknown id is a 422 with the fix), a timer's start and restart go through
  `/api/run` and a daemon's never do (422), and an add's fields are in shape. Everything
  else is the act's own refusal, in the job's record.
- **The person mark.** Each act's handler reads ui's person mark on its request
  (`page_person`, ui at interface 4) before the job is queued: the job runs on another
  thread, where the request's mark is gone. With the mark, the act is the operator's:
  enable and an add with enable turn the row on at once and record an approval of it,
  way `page`; disable ends its approval; Approve and Decline act on the request the
  page showed. Without it, the act is another run's: enable and an add with enable take
  the request path and are refused with its lines, disable pauses an approval, a remove
  of an approved row tells the operator, and Approve and Decline are refused before
  anything is queued (`NO_MARK`). A mark that can't be read, an older ui among them, is
  no mark. Each changing act runs `watch.after_command` before and after it, on the job
  thread, as the CLI does.
- **Approve and Decline** send the waiting request's id (none when none waits) and the
  digest the page drew; unless both are still the open ones under the core lock,
  nothing is approved or declined and the page draws the row again. A row's approval
  state, its waiting request's id and that request's digest are in every row; the block
  is only in `/api/row`, and only for a request with the mark, for a row that can be
  approved now (`approve` in its answer).
- `/api/act` is the desk's one plain act: the page mints its job id per press, and a
  repeat of it is answered as a confirmed act's key is. The confirmed routes stay for
  the phone. Every route refuses what the verb refuses, and also an enable or disable
  of a Moxi row (`ON_OFF_IN_SETTINGS`): the page never turns one on or off; its on and
  off is in Settings.
- A stop or restart of slots' server (`slots/server`, by id: no other module declares
  what its daemon's stop ends) is guarded: before the 202 the handler reads through
  slots' API what the stop would end, and goes ahead only when nothing is in use, or
  when the request's `ends`, the count the person was shown, covers what is in use now,
  or the read did not answer and the request's `ends_unread` confirms that warning. Else
  it is a 422,
  `SLOTS_IN_USE`, or `SLOTS_UNREAD` for any other press the read couldn't answer: a
  count Moxi couldn't read means the stop may end sessions, never that nothing is in
  use, and a count confirmed before is no longer the one in use.
  `/api/ends` answers the same read for the page's warning, its counts null when unread.
- `add` is a plain act: no key, so its handler mints the job id. A repeated add POST is a
  second job, which the thread refuses as the name being taken. A command's first word
  must be a full path, since this server's PATH is the service manager's, not the user's
  shell's. The command line and the health command are split as this system's shell
  splits them.
- A refusal is answered as the verb's exit code says: exit 2 and 3 are a 422 whose text is
  the reason and the fix, and a store locked past the wait (exit 75) is a 409, try again.
- A store that can't be read, or that a newer services wrote, is a 422 with a fixed
  sentence that names no file: the gateway passes a refusal's text to the phone as it
  is, and the store's reason carries its full path. The full text is logged once. A
  migration the core refuses is given with that refusal's own words: a 422 when the
  handler answers it, and the job's line and fix when the act meets it.

**The status route** reads the job's record; for a job this server holds no record of
(after a restart, or one never sent) it answers `unknown`, "no record of this act; the
row's state shows the outcome".

**The topic.** The stream route's first call starts one poller, an asyncio task, which
runs for the rest of the process's life. Every `PERIOD` seconds it starts a gather: the
supervisor read, and every `HEALTH_PERIOD` seconds a health pass too: every running
daemon's check, `HEALTH_AT_ONCE` at a time, each under services' own health limit. The
bound keeps the server's open files within its budget however many rows have a check;
each running check holds its pipes. A gather runs in a thread
of its own, never on the base's threads, and only one runs at a time: a tick that finds
the last one still running is skipped, and a skipped health pass runs at the next tick
that gathers. The topic is published only when its value changed.

**One consistent read.** A gather, and one row's read, read the store and then the
supervisor under the core lock (`acts.between_acts`), which every act holds around its
write to the store (a stop by hand, or its clear) and the supervisor call that goes with
it. So no row is judged from a store read older than the supervisor read it pairs with,
and a stop or a start never reads as `not-running` on the way. The lock is waited for
`ROWS_WAIT_S` seconds at most, the health pass runs after it is let go, and while an
install or a slow act holds it, a gather answers the last value it read here (its `at`
says when), or, with none, the error that the rows weren't read. The poller is not a
request, a stream or a busy hold, so it never delays the server's idle exit, and it
survives every exception, logged once per class.

Like `page`, this module reaches loopback only through `moxi.modules.load`.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import ntpath
import posixpath
import secrets
import sys
import threading
import time
from collections.abc import Callable, Mapping
from typing import Any

import moxi.paths
from moxi import modules, times, units

from . import acts, approvals, daemons, jobs, rows, slotsuse, state, store, verdict
from .cli import split_command
from .errors import Busy, ServicesError, TooNew, Unreadable, UpgradeRefused
from .page import STATUS_ROUTE, TOPIC, lb
from .pagelog import log_value
from .rows import MODULE, ModuleRow, UserRow

# The poller's cost, measured against the real systemd user manager on Linux (Fedora 43,
# systemd 258, Python 3.14, a 16-thread i7-13620H), CPU time from /proc over 3-minute
# windows. With no stream open the server used 0.08 CPU s a minute (0.13% of a core) at
# every size. With one stream open:
#   12 rows, 5 read at the supervisor, 3 with a health check: 0.28 s/min of its own,
#   0.38 with its children (each `systemctl show` and check), 0.64% of a core;
#   20 rows, 13 read, 6 with a check: 0.29 s/min of its own, 0.45 with its children,
#   0.75% of a core.
# The user manager answering the reads added 0.09 and 0.17 s/min. After the stream
# closed, the poller ran on at about the same rate (0.57% and 0.71% with children) until
# the idle exit. A row whose unit is missing costs no supervisor read. So loopback's
# default `idle_s` stays: the poller's run after the last stream closes costs about
# 3 CPU seconds, the user manager's share included.

#: Seconds between the poller's ticks: a supervisor read at each.
PERIOD = 5.0
#: Seconds between the poller's health passes.
HEALTH_PERIOD = 30.0
#: The most health checks the poller runs at once.
HEALTH_AT_ONCE = 8
#: Seconds after which the poller publishes the topic again though nothing but its
#: `at` changed, so a page's `read <time>` is never older than this.
REPUBLISH_S = 60.0
#: The most run lines a failing timer's streak counts back through.
STREAK_LINES = 50
#: The most run lines one row's read takes for its count of today's runs.
TODAY_LINES = 500
#: The newest runs one row's read shows.
RUNS_SHOWN = 5
#: Seconds a page read, or the poller, waits for the supervisor.
STATUS_SECONDS = 10.0
#: Seconds a gather, or one row's read, waits for the core lock while an act holds it.
ROWS_WAIT_S = 5.0
#: Who a change from the page is recorded as made by.
BY = approvals.BY_PAGE
#: What a status read says of a job this server holds no record of.
UNKNOWN = "no record of this act; the row's state shows the outcome"
#: What a key used for another act or row is told, as loopback says it.
KEY_REUSED = "this Idempotency-Key was used for another request"
#: A timer's start and restart, and a daemon's run.
TIMER_RUNS = "a timer runs through /api/run"
DAEMON_STARTS = "/api/run runs a timer; a daemon starts through /api/start"
#: What a read of one row or an act is told when services' store can't be read, or a
#: newer services wrote it. Neither names the file.
STORE_UNREADABLE = ("services' store can't be read; fix: `moxi services list` on this "
                    "machine names the file and how to fix it")
STORE_TOO_NEW = ("services' store was written by a newer moxi-services; fix: upgrade it "
                 "with `moxi install services`")
#: slots' server, and what its Stop or Restart is told when more runs in its slots than
#: the person was shown, or when its slots couldn't be read (`moxi_services.slotsuse`).
SLOTS_SERVER = slotsuse.SLOTS_SERVER
SLOTS_IN_USE = slotsuse.SLOTS_IN_USE
SLOTS_UNREAD = slotsuse.SLOTS_UNREAD
#: What `/api/ends` is told of any row but slots' server.
ENDS_SLOTS_ONLY = "only slots' server ends what runs in the slots"
#: What an act is told when its `ends` is below 0.
ENDS_NEGATIVE = "ends is how many the person was shown in use: 0 or more"
#: What an act is told when it carries both `ends` and `ends_unread`.
ENDS_ONE_CONFIRM = ("a press confirms either the count shown (ends) or that the slots "
                    "couldn't be read (ends_unread), not both")
#: What an enable or disable of a Moxi row is told: the page never turns one on or off.
ON_OFF_IN_SETTINGS = "Its on and off is in Settings › {module}."
#: The refusal of an approval act from a page without the person mark.
NO_MARK = ("This page was signed in from a run that isn't the operator's own terminal. "
           "Approving, declining and turning a timer on need a page opened with "
           "`moxi ui open` there.")
#: Who asks, in a request a page without the person mark records.
BY_UNMARKED = "the services page, opened without the person mark"
#: The longest block a row's read shows whole for a press to approve, measured as it is
#: sent: the length of its JSON, escapes included, as the page server writes it (ASCII,
#: so each character past ASCII is six bytes or twelve). The row's own command line
#: comes in the same answer, so the whole of it stays under the gateway's 1 MiB.
BLOCK_MAX = 500_000
#: Why `/api/row` gives no block to approve: no person mark on the request, nothing to
#: approve, a block that can't be read, or one too long to show whole.
NO_BLOCK_MARK, NO_BLOCK_APPROVED, NO_BLOCK_UNREAD, NO_BLOCK_LONG = (
    "mark", "approved", "unread", "long")
#: What `/api/act` is told of a job id that isn't 32 hex characters.
JOB_SHAPE = "job is 32 hex characters the page mints for each press"
#: What `/api/act` is told of a `restart`, an `ends` or an `ends_unread` its act doesn't
#: take.
RESTART_RUN_ONLY = "restart goes with run only"
ENDS_STOP_ONLY = "ends and ends_unread go with stop and restart only"

log = logging.getLogger("moxi.services.page")

_logged: set[type] = set()
_logged_lock = threading.Lock()


def page_person() -> bool:
    """Whether the request this thread answers carries ui's person mark. Any failure, a
    ui without the mark among them, is no mark."""
    try:
        found = modules.load("ui", interface=approvals.UI_MARK_INTERFACE)
        return bool(found.ok) and found.api.person() is True
    except Exception as exc:  # noqa: BLE001 - a mark that can't be read is no mark
        _log_once(exc, "reading the page's person mark failed")
        return False


def caller() -> approvals.Caller:
    """Who the request's act is for: the person with the mark, else another run."""
    if page_person():
        return approvals.PAGE_PERSON
    return approvals.other(name=BY_UNMARKED, asker=store.ASKER_NONE)


def _changing(work: Callable[[], acts.Outcome]) -> acts.Outcome:
    """A changing act, with `watch.after_command` before and after it, as the CLI runs
    it: marks finished, the launcher's asks of ended requests let go, what is owed
    delivered. Its lines are left out of the act's: they are the watch's own."""
    from . import watch

    watch.after_command(before=True)
    try:
        return work()
    finally:
        watch.after_command(before=False)


def _log_once(err: BaseException, what: str) -> None:
    with _logged_lock:
        first = type(err) not in _logged
        _logged.add(type(err))
    if first:
        log.error("%s (%s)", what, type(err).__name__, exc_info=err)


def _text(exc: ServicesError) -> str:
    if not exc.fix or exc.fix == exc.reason:
        return exc.reason
    return f"{exc.reason}; fix: {exc.fix}"


def _answer(exc: ServicesError) -> Exception:
    """The page's answer to a refusal: 409 for a lock or store busy past the wait (exit
    75), else 422, with the reason and the fix. A store that can't be read or is too new
    gets a fixed sentence naming no file, its full text logged once. A migration the
    core refuses is answered with that refusal's own words."""
    if isinstance(exc, UpgradeRefused):
        return lb.Refused(exc.reason)
    if isinstance(exc, Busy):
        return lb.Conflict(_text(exc))
    if isinstance(exc, Unreadable):
        _log_once(exc, f"services' store couldn't be read: {_text(exc)}")
        return lb.Refused(STORE_TOO_NEW if isinstance(exc, TooNew) else STORE_UNREADABLE)
    return lb.Refused(_text(exc))


def _unexpected(err: Exception) -> str:
    return (f"services' page server hit an unexpected error ({type(err).__name__}); its "
            f"log has the details")


# -- one row as the page shows it -----------------------------------------------------

def _iso(seconds: float | None) -> str | None:
    if seconds is None:
        return None
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(seconds))  # noqa: MX7 -- a UTC stamp the page formats


def _switch(row) -> str | None:
    if isinstance(row, ModuleRow):
        return row.switch
    if state.is_wrapped(row):
        return state.key(row.name)
    return None


def _list(value) -> list[str] | None:
    return None if value is None else list(value)


#: How far a timer's next run may move between reads and still be the one kept: the core
#: works a systemd monotonic next run out anew at each read, so it moves by a part of a
#: second, and a row that changed by that alone would be published again for nothing.
_NEXT_RUN_STEADY_S = 2.0

#: Each timer's next run as last given, by row id.
_next_runs: dict[str, float] = {}
_next_runs_lock = threading.Lock()


def _steady_next_run(ident: str, seconds: float | None) -> float | None:
    """Row `ident`'s next run, `seconds`, or the one last given for it while the two
    differ by less than `_NEXT_RUN_STEADY_S`. None forgets it."""
    with _next_runs_lock:
        if seconds is None:
            _next_runs.pop(ident, None)
            return None
        kept = _next_runs.get(ident)
        if kept is not None and abs(seconds - kept) < _NEXT_RUN_STEADY_S:
            return kept
        _next_runs[ident] = seconds
        return seconds


def _timing(row) -> dict[str, Any] | None:
    """A timer's schedule as declared: a written row's from the store, a module timer's
    from its declaration. None for a daemon and an adopted timer."""
    if row.kind != "timer" or (isinstance(row, UserRow) and row.form != "written"):
        return None
    return {"every": row.every, "at": _list(row.at), "days": _list(row.days)}


def _adopted_schedule(ref: str, deadline: float, *,
                      saved: UserRow | None = None) -> dict[str, Any] | None:
    """Read the timer within the request's supervisor budget. Use the saved schedule
    when a completed read gives no schedule in either form, or the core has no reader."""
    read = getattr(state.units, "schedule", None)
    if read is not None:
        remaining_s = deadline - time.monotonic()
        if remaining_s <= 0:
            return None
        try:
            done, schedule = verdict.within(lambda: read(ref), remaining_s)
        except Exception as exc:
            _log_once(exc, "reading an adopted timer's schedule")
            return None
        if not done or (schedule is not None and schedule.problem):
            return None
        if schedule is not None and (schedule.every or schedule.at or schedule.text):
            return {"every": schedule.every, "at": _list(schedule.at),
                    "days": _list(schedule.days), "text": schedule.text}
    if saved is not None and (saved.every or saved.at):
        return {"every": saved.every, "at": _list(saved.at),
                "days": _list(saved.days), "text": None}
    return None


#: True for slots' server, whose stop and restart end what runs in the slots.
ends_slots = slotsuse.ends_slots


def with_settings(found: list) -> frozenset[str]:
    """The modules among `found`'s module rows that have settings, so a row's
    `Settings` link leads somewhere. A module whose schema can't be read has none."""
    import moxi.config

    names = {r.module for r in found if isinstance(r, ModuleRow)}
    out = set()
    for name in names:
        loaded = modules.load(name)
        try:
            if loaded.ok and moxi.config.schema_for(loaded) is not None:
                out.add(name)
        except Exception as exc:  # noqa: BLE001 - an unreadable schema is no link
            _log_once(exc, f"{name}'s settings schema couldn't be read")
    return frozenset(out)


def approval_value(found: approvals.State | None) -> dict[str, Any] | None:
    """A row's `page.APPROVAL`: its state, the reason for an end or a change, and its
    waiting request's id and digest; None for a row with no on and off of its own."""
    if found is None:
        return None
    request = found.request
    return {"state": found.state, "reason": found.reason,
            "request": None if request is None else request.id,
            "digest": None if request is None else request.digest}


def approval_states(seen: list[verdict.View], ledger: store.Ledger
                    ) -> dict[str, approvals.State | None]:
    """Each row's approval state from one ledger read; a row's digest is read only where
    `approvals.state_of` needs it."""
    out = {}
    for view in seen:
        def digest(row=view.row) -> approvals.Digest:
            return approvals.read_digest(row)
        out[view.row.id] = approvals.state_of(view.row, ledger, flag=view.flag,
                                              st=view.st, digest=digest)
    return out


def row_value(view: verdict.View, *, settings: frozenset[str] = frozenset(),
              checked_at: str | None = None,
              streak: dict[str, Any] | None = None,
              approval: approvals.State | None = None) -> dict[str, Any]:
    """One `page.ROW`. `settings` holds the modules that have settings; `checked_at` is
    when the health pass that gave the row's health result began; `streak` a failing
    timer's streak (`count_streak`); `approval` its approval state."""
    row, st = view.row, view.st
    user = row if isinstance(row, UserRow) else None
    last = verdict.last_run(st) if row.kind == "timer" else None
    next_run = getattr(st, "next_run", None)
    # A verdict can be unknown before it reaches the pause check.
    if view.verdict.unknown and getattr(st, "pause", None) is not None:
        next_run = None
    return {
        "id": row.id, "module": row.module, "name": row.name, "form": row.form,
        "kind": row.kind, "doc": row.doc or "",
        "needed_by": row.needed_by if isinstance(row, ModuleRow) else None,
        "project": user.project if user else None,
        "purpose": row.purpose if isinstance(row, ModuleRow) else None,
        "launches_session": bool(user and user.launches_session),
        "flag": view.flag, "switch": _switch(row),
        "has_switch": not (isinstance(row, ModuleRow) and row.switch is None),
        "verdict": view.verdict.as_dict(),
        "state": None if st is None else st.state,
        "enabled": None if st is None else st.enabled,
        "pid": None if st is None else st.pid,
        "since": None if st is None else _iso(st.since),
        # An older core's state has no `ended`, `exit` or `next_run`: each is then null.
        "ended": _iso(getattr(st, "ended", None)),
        "exit": getattr(st, "exit", None),
        "next_run": _iso(_steady_next_run(row.id, next_run)),
        "detail": (st.detail or None) if st is not None else None,
        "last_run": None if last is None else {"failed": last.failed, "text": last.text,
                                               "at": last.at, "exit": last.exit},
        "checked": None if view.health is None else {"state": view.health[0],
                                                     "line": view.health[1],
                                                     "at": checked_at},
        "streak": streak,
        "timing": _timing(row),
        "title": row.title if isinstance(row, ModuleRow) else None,
        "ends_slots": ends_slots(row),
        "has_settings": user is None and row.module in settings,
        "argv": _list(user.argv) if user else None,
        "cwd": user.cwd if user else None,
        "unit": user.unit if user else None,
        "schedule": rows.schedule_text(user) if user else None,
        "health": _list(user.health) if user else None,
        "stopped": view.stopped,
        "removing": bool(user and user.removing),
        "platform": user.platform if user else None,
        "wrapped": state.is_wrapped(row),
        "approval": approval_value(approval),
    }


# -- a failing timer's streak -----------------------------------------------------------

#: Each failing timer's streak, by row id, with the `at` of the newest run line it was
#: counted from: the runs file is read again only when a newer line arrives.
_streaks: dict[str, tuple[str | None, dict[str, Any] | None]] = {}
_streaks_lock = threading.Lock()


def count_streak(lines: list[dict]) -> dict[str, Any] | None:
    """How many of `lines`' newest runs failed in a row (lines oldest first), when the
    oldest of them ran, and whether they share one exit code; None when the newest run
    did not fail."""
    failed = []
    for line in reversed(lines):
        if not verdict.run_of(line).failed:
            break
        failed.append(line)
    if not failed:
        return None
    exits = {line.get("exit") for line in failed}
    return {"count": len(failed), "since": failed[-1].get("at"),
            "same_exit": len(exits) == 1}


def _streak(view: verdict.View, kept: dict[str, tuple[str | None, dict | None]]
            ) -> dict[str, Any] | None:
    """A timer's streak when its verdict is a failed last run, else None. Counted from
    its newest `STREAK_LINES` run lines once per newest line, then taken from `kept`,
    which this call updates."""
    if view.verdict.cause != "last-run":
        return None
    last = verdict.last_run(view.st)
    newest = None if last is None else last.at
    held = kept.get(view.row.id)
    if held is not None and held[0] == newest:
        return held[1]
    found = count_streak(state.last_runs(view.row, STREAK_LINES))
    kept[view.row.id] = (newest, found)
    return found


def _streaks_of(seen: list[verdict.View], *, is_every_row: bool
                ) -> dict[str, dict[str, Any] | None]:
    """Each of `seen`'s streaks, by id. With `is_every_row`, the kept streaks of rows no
    longer failing, or gone, are dropped."""
    with _streaks_lock:
        kept = dict(_streaks)
    out = {v.row.id: _streak(v, kept) for v in seen}
    with _streaks_lock:
        if is_every_row:
            _streaks.clear()
        _streaks.update({i: kept[i] for i in out if out[i] is not None})
    return out


# -- the health results the poller last read -----------------------------------------

#: Each row's last health result, by id, with when the pass that ran it began.
_known: dict[str, tuple[str, str, str]] = {}
_known_lock = threading.Lock()


def _remember(seen: list[verdict.View], at: str) -> None:
    with _known_lock:
        _known.clear()
        _known.update({v.row.id: (*v.health, at) for v in seen if v.health is not None})


def _known_health() -> dict[str, tuple[str, str]]:
    with _known_lock:
        return {ident: (said, line) for ident, (said, line, _) in _known.items()}


def _checked_at(view: verdict.View, at: str | None = None) -> str | None:
    """When the pass that gave `view` its health result began: `at` for this gather's own
    pass, else the kept pass's."""
    if view.health is None:
        return None
    if at is not None:
        return at
    with _known_lock:
        kept = _known.get(view.row.id)
    return None if kept is None else kept[2]


# -- the reads -------------------------------------------------------------------------

def every_row() -> tuple[list, list[tuple[str, str]]]:
    """The user's rows (but one hidden by a services unit's name), then every installed
    module's daemons and timers; and the modules whose run-time declarations failed."""
    own = rows.own_units()
    user = [r for r in store.read_rows() if r.name not in own]
    found, problems = rows.module_rows()
    return [*user, *found], problems


#: The last value a gather read under the lock, by the core lock's path.
_gathered: dict[str, dict[str, Any]] = {}
_gathered_lock = threading.Lock()


def _read_steady(read: Callable[[], Any]) -> Any:
    """`read()`, under the core lock, waited for `ROWS_WAIT_S`; `Busy` past it."""
    with acts.between_acts(ROWS_WAIT_S):
        return read()


def gather(*, check_health: bool = False) -> dict[str, Any]:
    """The `rows` topic's value and `/api/rows`' answer. With `check_health`, every running
    daemon's check runs and its result is kept for the reads after. Never raises."""
    try:
        where = str(moxi.paths.core_lock())

        def read() -> tuple[list, list, str, verdict.Reading, store.Ledger]:
            found, problems = every_row()
            at = _iso(time.time())
            return (found, problems, at, verdict.read(found, status_seconds=STATUS_SECONDS),
                    store.read_ledger())
        try:
            found, problems, read_at, reading, ledger = _read_steady(read)
        except Busy:
            with _gathered_lock:
                last = _gathered.get(where)
            if last is not None:
                return last
            raise
        pass_at = None
        if check_health:
            pass_at = _iso(time.time())
            seen = verdict.views(found, check_health=True, reading=reading,
                                 health_seconds=state.HEALTH_SECONDS,
                                 health_at_once=HEALTH_AT_ONCE)
            _remember(seen, pass_at)
        else:
            seen = verdict.views(found, reading=reading, known_health=_known_health())
        settings = with_settings(found)
        streaks = _streaks_of(seen, is_every_row=True)
        states = approval_states(seen, ledger)
        listed = [row_value(v, settings=settings, checked_at=_checked_at(v, pass_at),
                            streak=streaks[v.row.id], approval=states[v.row.id])
                  for v in seen]
    except ServicesError as exc:
        return {"state": "error", "detail": _text(exc), "at": None, "rows": [],
                "problems": [], "in_machine_zone": times.in_machine_zone()}
    except Exception as unexpected_exc:  # noqa: BLE001 - the page says so, never a 500
        _log_once(unexpected_exc, "listing the rows failed")
        return {"state": "error", "detail": _unexpected(unexpected_exc), "at": None,
                "rows": [], "problems": [], "in_machine_zone": times.in_machine_zone()}
    value = {"state": "up", "detail": None, "at": read_at, "rows": listed,
             "problems": [{"module": m, "reason": r} for m, r in problems],
             "in_machine_zone": times.in_machine_zone()}
    with _gathered_lock:
        _gathered[where] = value
    return value


def listing(call: Any) -> dict[str, Any]:
    """`GET /api/rows`: every row now, with the last health results."""
    return gather()


def log_tail(call: Any) -> dict[str, Any]:
    """Read a row's log separately from its other facts."""
    count = int(call.query["lines"])

    def read() -> dict[str, Any]:
        row = acts.resolve(call.query["id"])
        if isinstance(row, UserRow) and not row.here:
            return {"lines": [], "problem": "This unit is for another system."}
        log_lines = getattr(units, "log_lines", None)
        if log_lines is None:
            return {"lines": [], "problem": None}
        kind = rows.unit_kind(row.kind)
        module, name = (None, row.unit) if row.form == "adopted" else (row.module, row.name)
        found = log_lines(module, name, kind=kind, count=count + 200)
        return log_value(found, count, _iso)

    try:
        done, result = verdict.within(read, STATUS_SECONDS)
    except ServicesError as exc:
        raise _answer(exc) from None
    if not done:
        return {"lines": [], "problem": None}
    return result


def _shown_day(utc: Any) -> str | None:
    seconds = verdict.utc_seconds(utc) if isinstance(utc, str) else None
    return None if seconds is None else times.day(seconds)


def count_today(lines: list[dict], *, limit: int = TODAY_LINES) -> dict[str, Any]:
    """`lines`' runs on today's date in the shown zone, of the newest `limit` read: how
    many, how many failed, and `more` when every line read is today's, so there may be
    more."""
    today = times.day(time.time())
    ran = [line for line in lines if _shown_day(line.get("at")) == today]
    return {"runs": len(ran), "failed": sum(verdict.run_of(line).failed for line in ran),
            "more": len(lines) >= limit and len(ran) == len(lines)}


def row(call: Any) -> dict[str, Any]:
    """`GET /api/row?id=ID`: one row, with a timer's newest runs, the count of its runs
    today, the units the supervisor knows it by, its log hint and its switch's label
    (`switch_label`) and an adopted timer's schedule; 422 for an id that names no row."""
    deadline = time.monotonic() + STATUS_SECONDS
    marked = page_person()
    try:
        def read() -> tuple[Any, verdict.Reading, store.Ledger]:
            one = acts.resolve(call.query["id"])
            return (one, verdict.read([one], status_seconds=STATUS_SECONDS),
                    store.read_ledger())
        found, reading, ledger = _read_steady(read)
        view = verdict.views([found], reading=reading, known_health=_known_health())[0]
        held = approval_states([view], ledger)[found.id]
        to_approve = approve_value(found, held, ledger, marked=marked)
        lines = state.last_runs(found, TODAY_LINES) if found.kind == "timer" else []
        ids = list(state.unit_ids(found))
    except ServicesError as exc:
        raise _answer(exc) from None
    runs = lines[-RUNS_SHOWN:]
    schedule = None
    if (isinstance(found, UserRow) and found.form == "adopted" and found.kind == "timer"
            and found.here and found.unit):
        schedule = _adopted_schedule(found.unit, deadline, saved=found)
    return {"adopted_schedule": schedule,
            "row": row_value(view, settings=with_settings([found]),
                             checked_at=_checked_at(view),
                             streak=_streaks_of([view], is_every_row=False)[found.id],
                             approval=held),
            "approve": to_approve,
            "put_back": put_back_value(found, held, ledger, marked=marked),
            "restarted": restarted_value(found),
            "switch_label": switch_label(found),
            "runs": [{"at": r.get("at"), "result": r.get("result"), "exit": r.get("exit"),
                      "seconds": r.get("seconds")} for r in runs],
            "log": None if view.st is None else view.st.log,
            "unit": state.unit_of(found),
            "units": ids,
            "today": count_today(lines) if state.keeps_runs(found) else None}


def approve_value(found, held: approvals.State | None, ledger: store.Ledger, *,
                  marked: bool) -> dict[str, Any] | None:
    """A row's `page.APPROVE`: the block a press approves, whole, with its code, the
    waiting request's id (None when none waits) and the digest, only for a request with
    the person mark and a row that can be approved now; else no block, and `why`. None
    for a row with no on and off of its own."""
    if held is None:
        return None
    none = {"block": None, "code": None, "request": None, "digest": None}
    if not marked:
        return {**none, "why": NO_BLOCK_MARK}
    request = held.request
    if request is None and held.state in (approvals.APPROVED, approvals.NOT_KNOWN):
        return {**none, "why": NO_BLOCK_APPROVED}
    if request is not None:
        block, digest, code = request.block.split("\n"), request.digest, request.code
    else:
        now = approvals.read_digest(found, decline=ledger.decline(found.id))
        if now.value is None:
            return {**none, "why": NO_BLOCK_UNREAD}
        block, digest, code = list(now.block), now.value, None
    if len(json.dumps(block, separators=(",", ":"))) > BLOCK_MAX:
        return {**none, "why": NO_BLOCK_LONG}
    return {"block": block, "code": code,
            "request": None if request is None else request.id, "digest": digest,
            "why": None}


#: Why `/api/row` gives no lines for a press of Put it back: no person mark on the
#: request.
NO_PUT_BACK_MARK = "mark"


def _approved(line: str, block: str, *, path: str = "") -> bool:
    """Whether the approved block shows the whole file line or its whole setting."""
    text = line.strip()
    if not text:
        return False
    escaped = approvals.escape(text)
    seen = {escaped}
    if path:
        seen.add(f"its file {approvals.escape(path)} now has: {approvals.escape(line)}")
    key, eq, value = text.partition("=")
    if eq and key.strip() == "Environment":
        try:
            assignment = "=".join(units.read_env_line(text))
        except (ValueError, AttributeError):
            assignment = value.strip().strip('"')
        if assignment:
            shown = approvals.escape(assignment)
            seen.update((shown, f"its environment now: {shown}"))
    elif eq:
        shown = approvals.escape(f"{key.strip()}={value.strip()}")
        seen.update((shown, f"its unit now sets {shown}", f"its plist now sets {shown}"))
    return any(approved.lstrip() in seen for approved in block.split("\n"))


def put_back_value(found, held: approvals.State | None, ledger: store.Ledger, *,
                   marked: bool) -> dict[str, Any] | None:
    """A row's `page.PUT_BACK`: what a press of Put it back puts back, for a module
    daemon's row that reads changed since approved, whose approval stands, and that a
    whole put-back would change; None for any other row, and from a core that can't say
    what differs."""
    if not (isinstance(found, ModuleRow) and found.kind == "daemon" and held is not None
            and held.state == approvals.CHANGED):
        return None
    standing = ledger.standing(found.id)
    if standing is None:
        return None
    offered = daemons.offered(found)
    if not offered:
        return None
    if not marked:
        return {"digest": None, "lines": None, "notes": [], "why": NO_PUT_BACK_MARK}
    block = "\n".join(approvals.approved_lines(ledger, standing))
    lines, notes = [], []
    for ident, reading in offered:
        for item in reading.files:
            now = list(item.now or ())
            then = list(item.recorded or ())
            path = str(item.path)
            lines += [{"file": path, "text": line, "goes": True,
                       "approved": _approved(line, block, path=path)}
                      for line in now if line not in then and line.strip()]
            lines += [{"file": path, "text": line, "goes": False, "approved": False}
                      for line in then if line not in now and line.strip()]
        if reading.reload:
            notes.append(f"{ident}: systemd holds an older version than its files; it is "
                         "loaded again.")
        notes += [f"{ident}: set outside this unit by {p}, which stays." for p in
                  reading.beside]
        if reading.backend == "schtasks":
            notes.append(f"{ident}: the task is registered again whole from what Moxi "
                         "wrote, so any other change made in the task goes too.")
        if reading.load_again:
            notes.append(f"{ident}: {daemons.LOAD_AGAIN}")
    return {"digest": approvals.read_digest(found).value, "lines": lines, "notes": notes,
            "why": None}


def switch_label(found) -> str | None:
    """The plain words `found`'s switch carries as its page `label` in its module's
    settings schema (`moxi.config`); None for a row with no switch, for a key with no
    label (a switch table's entry among them: the label is the table's), and for a
    schema that can't be read."""
    key = _switch(found)
    if key is None:
        return None
    import moxi.config

    try:
        loaded = modules.load(found.module)
        schema = moxi.config.schema_for(loaded) if loaded.ok else None
    except Exception as exc:  # noqa: BLE001 - an unreadable schema gives no label
        _log_once(exc, f"{found.module}'s settings schema couldn't be read")
        return None
    spec = None if schema is None else schema.keys.get(key)
    return None if spec is None else spec.label


def restarted_value(found) -> dict[str, Any] | None:
    """A row's `page.RESTARTED`: how a module daemon's last detached restart went in this
    login, as the core keeps it; None for any other row and for none tried."""
    if not (isinstance(found, ModuleRow) and found.kind == "daemon"):
        return None
    tried = daemons.load_try(found.module, found.name)
    if tried is None:
        return None
    return {"ok": bool(tried.ok), "line": daemons.restart_lines(tried)[0]}


def unit(call: Any) -> dict[str, Any]:
    """`GET /api/unit?ref=REF&kind=KIND`: what the supervisor says of a unit not yet
    adopted, for the adopt panel. `kind` is the person's choice where the supervisor
    can't tell a unit's kind (launchd, Task Scheduler); on systemd the suffix decides
    and a `kind` that disagrees is refused. A refusal is in `refused`, never a 422."""
    ref, asked = call.query["ref"], call.query.get("kind")
    backend = state.units.backend()
    answer: dict[str, Any] = {"found": None, "kind": asked, "asks_kind": False,
                              "enabled": None, "active": None, "wraps": False,
                              "refused": None, "adopted_schedule": None}
    try:
        # On systemd the suffix decides; a kind that disagrees gets the page's sentence
        # below, never the command line's words about `--timer`.
        kind = rows.check_ref(ref, backend,
                              is_timer=asked == "timer" and backend != "systemd",
                              triggered=asked == "triggered")
    except ServicesError as exc:
        answer["refused"] = _text(exc)
        return answer
    answer.update(kind=kind, asks_kind=backend != "systemd")
    if asked is not None and kind != asked:
        answer["refused"] = f"{ref} is a {_KIND_WORDS[kind]}, not a {_KIND_WORDS[asked]}"
        return answer
    deadline = time.monotonic() + STATUS_SECONDS
    done, st = verdict.within(lambda: state.read_foreign(ref, kind), STATUS_SECONDS)
    if not done or st is None or st.state in ("unknown", "nobackend"):
        return answer
    answer["found"] = st.state != "missing"
    if answer["found"]:
        answer.update(enabled=st.enabled, active=st.state == "active",
                      wraps=backend == "systemd" and kind == "timer")
        if kind == "timer":
            answer["adopted_schedule"] = _adopted_schedule(ref, deadline)
    return answer


_KIND_WORDS = {"daemon": "service", "timer": "timer", "triggered": "triggered service"}


# -- what a stop of slots' server ends -------------------------------------------------

#: A read of the slots that didn't answer, its counts null; and how many things a read
#: found in use, None when it didn't answer (`moxi_services.slotsuse`).
_unread = slotsuse.unread
in_use = slotsuse.in_use


def read_ends() -> dict[str, Any]:
    """What a stop of slots' server would end now (`slotsuse.read_ends`), read within
    `STATUS_SECONDS`."""
    return slotsuse.read_ends(timeout_s=STATUS_SECONDS)


def guard_slots(found, ends: int | None, *, ends_unread: bool = False) -> None:
    """Refuse a stop or restart of slots' server unless what it ends now is no more than
    the person was shown (`slotsuse.refusal`). `ends` is the count the warning showed,
    None for none; `ends_unread` True when the warning said the slots couldn't be read. A
    plain press sends neither, and `ends` 0 means nothing was in use as read. A read that
    didn't answer counts as "may end sessions", never as a number: only `ends_unread`
    goes past it. A plain press, or one confirmed against a count, is told the slots
    couldn't be read, so the page asks again with that warning. Any other row passes."""
    if not ends_slots(found):
        return
    if ends is not None and ends < 0:
        raise lb.Refused(ENDS_NEGATIVE)
    if ends is not None and ends_unread:
        raise lb.Refused(ENDS_ONE_CONFIRM)
    why = slotsuse.refusal(in_use(read_ends()), ends=ends, ends_unread=ends_unread)
    if why is not None:
        raise lb.Refused(why)


def ends(call: Any) -> dict[str, Any]:
    """`GET /api/ends?id=ID`: what a stop or restart of slots' server would end now (see
    `read_ends`); 422 for any other row."""
    try:
        found = acts.resolve(call.query["id"])
    except ServicesError as exc:
        raise _answer(exc) from None
    if not ends_slots(found):
        raise lb.Refused(ENDS_SLOTS_ONLY)
    return read_ends()


def projects(call: Any) -> dict[str, Any]:
    """`GET /api/projects`: every project by key, for the add form's picker; `reason`
    says why there is none (projects not installed, busy or unreadable)."""
    found = modules.load("projects", interface=1)
    if not found.ok:
        return {"projects": [], "reason": "projects is not installed; `moxi install "
                                          "services --with projects` adds it"}
    try:
        listed = found.api.list_projects()
    except Exception as exc:  # noqa: BLE001 - the picker says why, it never fails
        if type(exc).__name__ == "Busy":
            return {"projects": [], "reason": "projects is busy; try again"}
        _log_once(exc, "services' page couldn't list the projects")
        return {"projects": [], "reason": f"projects couldn't be listed "
                                          f"({type(exc).__name__})"}
    return {"projects": [{"key": str(p.key), "root": str(p.root)} for p in listed],
            "reason": None}


def status(call: Any) -> dict[str, Any]:
    """`GET /api/status?job=ID`: the job's record, or `unknown` when there is none. A
    fix that repeats one of the record's lines is left out, since the page prints the
    fix after the lines and would show that paragraph twice."""
    job = call.query["job"]
    found = JOBS.get(job)
    if found is None:
        return {"job": job, "act": None, "id": None, "state": "unknown", "code": None,
                "lines": [UNKNOWN], "fix": None}
    record = found.as_dict()
    if record["fix"] is not None and record["fix"] in record["lines"]:
        record["fix"] = None
    return record


# -- the acts --------------------------------------------------------------------------

#: The job thread and its records, for this server's life.
JOBS = jobs.Jobs(lb.busy)


def _link(job: str) -> Any:
    return lb.Accepted(f"{STATUS_ROUTE}?job={job}")


def _canonical(ident: str) -> str:
    return ident if "/" in ident else rows.row_id(MODULE, ident)


def _confirmed(call: Any, act: str, run: Callable[[str], acts.Outcome], *,
               is_timer: bool | None = None) -> Any:
    """A confirmed act on one row, queued under its idempotency key (`_queue`)."""
    return _queue(call.key, act, call.body["id"], run, is_timer=is_timer,
                  ends=call.body.get("ends"), ends_unread=bool(call.body.get("ends_unread")))


def _queue(job: str, act: str, ident: str, run: Callable[[str], acts.Outcome], *,
           is_timer: bool | None = None, ends: int | None = None,
           ends_unread: bool = False) -> Any:
    """An act on one row, queued as `job`: `is_timer` True for an act only a timer takes,
    False for one a timer takes through `/api/run`, None for either. An enable or
    disable of a Moxi row is refused, and a stop or restart of slots' server goes only
    as `guard_slots` lets it, with `ends` and `ends_unread`."""
    held = JOBS.get(job)
    if held is not None:
        if held.act == act and held.id == _canonical(ident):
            return _link(job)
        raise lb.Refused(KEY_REUSED)
    try:
        found = acts.resolve(ident)
    except ServicesError as exc:
        raise _answer(exc) from None
    if is_timer is False and found.kind == "timer":
        raise lb.Refused(TIMER_RUNS)
    if is_timer is True and found.kind != "timer":
        raise lb.Refused(DAEMON_STARTS)
    if act in ("enable", "disable") and isinstance(found, ModuleRow):
        raise lb.Refused(ON_OFF_IN_SETTINGS.format(module=found.module))
    if act in ("stop", "restart"):
        guard_slots(found, ends, ends_unread=ends_unread)
    record, _ = JOBS.submit(job, act, found.id, lambda: run(found.id))
    if record.act != act or record.id != found.id:
        raise lb.Refused(KEY_REUSED)
    return _link(job)


def start(call: Any) -> Any:
    """`POST /api/start`, confirmed: `moxi services start ID`, a daemon."""
    return _confirmed(call, "start", lambda i: acts.start(i, by=BY), is_timer=False)


def stop(call: Any) -> Any:
    """`POST /api/stop`, confirmed: `moxi services stop ID`, a daemon or a timer's run;
    slots' server's under the guard, with `ends`."""
    return _confirmed(call, "stop", lambda i: acts.stop(i, by=BY))


def restart(call: Any) -> Any:
    """`POST /api/restart`, confirmed: `moxi services restart ID`, a daemon; slots'
    server's under the guard, with `ends`."""
    return _confirmed(call, "restart", lambda i: acts.restart(i, by=BY), is_timer=False)


def run(call: Any) -> Any:
    """`POST /api/run`, confirmed: a timer's run now, its `start`; with `restart`, a run
    in progress ended first."""
    act = acts.restart if call.body.get("restart") else acts.start
    return _confirmed(call, "run", lambda i: act(i, by=BY), is_timer=True)


def enable(call: Any) -> Any:
    """`POST /api/enable`, confirmed: `moxi services enable ID`, for the caller the
    request's mark says; a Moxi row's is refused, its on and off being in Settings."""
    who = caller()
    return _confirmed(call, "enable",
                      lambda i: _changing(lambda: acts.enable(i, by=BY, caller=who)))


def disable(call: Any) -> Any:
    """`POST /api/disable`, confirmed: `moxi services disable ID`, as enable's."""
    who = caller()
    return _confirmed(call, "disable",
                      lambda i: _changing(lambda: acts.disable(i, by=BY, caller=who)))


def _shown(body: Mapping[str, Any]) -> acts.Shown:
    return body.get("request"), body["digest"]


def _approval(verb: str, i: str, body: Mapping[str, Any]) -> acts.Outcome:
    """Approve or decline on the job thread, for the person, of what the press showed;
    the question was the press itself."""
    act = acts.decline if verb == "decline" else acts.approve
    return _changing(lambda: act(i, caller=approvals.PAGE_PERSON, ask=lambda *_: True,
                                 by=BY, shown=_shown(body)))


def _approval_route(call: Any, verb: str) -> Any:
    if not page_person():
        raise lb.Refused(NO_MARK)
    body = dict(call.body)
    return _confirmed(call, verb, lambda i: _approval(verb, i, body))


def approve(call: Any) -> Any:
    """`POST /api/approve`, confirmed: the operator's approval, from a page with the
    person mark, of the row's waiting request `request` (none when absent) at `digest`,
    as the page drew them; refused without the mark (`NO_MARK`)."""
    return _approval_route(call, "approve")


def decline(call: Any) -> Any:
    """`POST /api/decline`, confirmed: the operator's decline, as approve's."""
    return _approval_route(call, "decline")


def _put_back(i: str, body: Mapping[str, Any]) -> acts.Outcome:
    """Put it back on the job thread, for the person, at the digest the press drew."""
    return _changing(lambda: acts.put_back(i, caller=approvals.PAGE_PERSON,
                                           digest=body["digest"], by=BY))


def put_back(call: Any) -> Any:
    """`POST /api/put-back`, confirmed: the operator's whole put-back of a module
    daemon's switch, from a page with the person mark, at `digest` as the page drew it;
    refused without the mark (`NO_MARK`)."""
    if not page_person():
        raise lb.Refused(NO_MARK)
    body = dict(call.body)
    return _confirmed(call, "put_back", lambda i: _put_back(i, body), is_timer=False)


def _run_act(i: str, *, restart: bool) -> acts.Outcome:
    return (acts.restart if restart else acts.start)(i, by=BY)


_Act = Callable[[str, Mapping[str, Any], approvals.Caller], acts.Outcome]

#: Each act `/api/act` takes: what it runs (given the row's id, the body and the caller
#: the request's mark says), and `is_timer` as `_queue` reads it.
_ACTS: dict[str, tuple[_Act, bool | None]] = {
    "approve": (lambda i, body, who: _approval("approve", i, body), None),
    "decline": (lambda i, body, who: _approval("decline", i, body), None),
    "disable": (lambda i, body, who: _changing(
        lambda: acts.disable(i, by=BY, caller=who)), None),
    "enable": (lambda i, body, who: _changing(
        lambda: acts.enable(i, by=BY, caller=who)), None),
    "put_back": (lambda i, body, who: _put_back(i, body), False),
    "remove": (lambda i, body, who: _changing(
        lambda: acts.remove(i, by=BY, caller=who)), None),
    "restart": (lambda i, body, who: acts.restart(i, by=BY), False),
    "run": (lambda i, body, who: _run_act(i, restart=bool(body.get("restart"))), True),
    "start": (lambda i, body, who: acts.start(i, by=BY), False),
    "stop": (lambda i, body, who: acts.stop(i, by=BY), None),
}
#: The acts that need the person mark, refused without it before anything is queued,
#: and whose body carries what the press showed.
_SHOWN_ONLY = ("approve", "decline", "put_back")
#: Why an `/api/act` body's `request` or `digest` was refused.
SHOWN_APPROVAL_ONLY = "request and digest go with approve, decline and put_back only"
REQUEST_APPROVAL_ONLY = "request goes with approve and decline only"
DIGEST_NEEDED = "approve, decline and put_back send the digest the page drew"


def act(call: Any) -> Any:
    """`POST /api/act`, the desk's one plain act: `act` on the row `id`, queued as `job`,
    32 hex characters the page mints per press. A repeat of a `job` for the same act and
    row gets the same link; for another, it is refused. `restart` goes with `run` only,
    `ends` and `ends_unread` with `stop` and `restart` only. Each act refuses what its
    confirmed route refuses."""
    body = call.body
    job, name = body["job"], body["act"]
    if not _is_job(job):
        raise lb.Refused(JOB_SHAPE)
    if "restart" in body and name != "run":
        raise lb.Refused(RESTART_RUN_ONLY)
    if ("ends" in body or "ends_unread" in body) and name not in ("stop", "restart"):
        raise lb.Refused(ENDS_STOP_ONLY)
    if ("request" in body or "digest" in body) and name not in _SHOWN_ONLY:
        raise lb.Refused(SHOWN_APPROVAL_ONLY)
    if "request" in body and name == "put_back":
        raise lb.Refused(REQUEST_APPROVAL_ONLY)
    if name in _SHOWN_ONLY and not body.get("digest"):
        raise lb.Refused(DIGEST_NEEDED)
    who = caller()
    if name in _SHOWN_ONLY and who.kind != approvals.PERSON_KIND:
        raise lb.Refused(NO_MARK)
    work, is_timer = _ACTS[name]
    return _queue(job, name, body["id"], lambda i: work(i, body, who), is_timer=is_timer,
                  ends=body.get("ends"), ends_unread=bool(body.get("ends_unread")))


def _is_job(job: str) -> bool:
    return len(job) == 32 and all(c in "0123456789abcdefABCDEF" for c in job)


def _absolute(path: str) -> bool:
    return posixpath.isabs(path) or (ntpath.isabs(path) and bool(ntpath.splitdrive(path)[0]))


def _split(text: str, what: str) -> list[str]:
    try:
        return split_command(text)
    except ServicesError:
        raise lb.Refused(f"the {what} is empty or its quotes don't balance; give it as "
                         "you would type it in your shell") from None


def not_a_full_path(word: str) -> str:
    """What an add whose command doesn't start with a full path is told."""
    return (f"{word} is not a full path: this page's server doesn't search your shell's "
            f"PATH; give the full path; `command -v {word}` in your shell prints it")


def add(call: Any) -> Any:
    """`POST /api/add`: `moxi services add`, queued under a job id this handler mints.
    `command` adds a written row, `unit` adopts one; the fields are checked here, and
    the name, the project and the unit by the act. An add with enable is for the caller
    the request's mark says, as enable's."""
    body = call.body
    who = caller()
    name, kind = body["name"], body["kind"]
    timer, triggered = kind == "timer", kind == "triggered"
    command, unit = body.get("command"), body.get("unit")
    if triggered:
        if command is not None or unit is None:
            raise lb.Refused("a triggered row adopts a unit; give the unit, not a command")
        if body.get("enable") is not None:
            raise lb.Refused("a triggered row stays on and takes no on or off")
        if any(body.get(key) is not None for key in ("every", "at", "days")):
            raise lb.Refused("a triggered row stays on and takes no schedule")
        if body.get("health") is not None:
            raise lb.Refused("a triggered row takes no health check: a health check runs only on a running daemon")
        if body.get("launches_session"):
            raise lb.Refused("a triggered row takes no spends-usage mark: only a timer's run asks before it spends usage")
    elif (command is None) == (unit is None):
        raise lb.Refused("give a command line to run, or the unit to adopt, not both")
    health = None if body.get("health") is None else _split(body["health"],
                                                            "health command")
    common = dict(health=health, project=body.get("project"),
                  launches_session=bool(body.get("launches_session", False)),
                  doc=body.get("doc", ""))
    fields = dict(name=name, kind=kind if triggered else "timer" if timer else "daemon",
                  platform=sys.platform, every=body.get("every"), at=body.get("at"),
                  days=body.get("days"), cwd=body.get("cwd"), **common)
    try:
        fields["at"] = rows.schedule_at(fields["at"])
    except ServicesError as exc:
        raise _answer(exc) from None
    if command is not None:
        argv = _split(command, "command line")
        if not _absolute(argv[0]):
            raise lb.Refused(not_a_full_path(argv[0]))
        fields.update(form="written", argv=argv)

        def work() -> acts.Outcome:
            return acts.add_written(name, argv, is_timer=timer, every=fields["every"],
                                    at=fields["at"], days=fields["days"],
                                    cwd=fields["cwd"], enable=bool(body.get("enable")),
                                    resolve_argv=False, by=BY, caller=who,
                                    **common)
    else:
        fields.update(form="adopted", unit=unit)

        def work() -> acts.Outcome:
            if triggered:
                return acts.add_adopted(name, unit, enable=None, triggered=True, by=BY,
                                        caller=who, **common)
            return acts.add_adopted(name, unit, enable=body.get("enable"), is_timer=timer,
                                    every=fields["every"], at=fields["at"],
                                    days=fields["days"], by=BY, caller=who,
                                    **common)
    try:
        rows.check_fields(fields)
    except ServicesError as exc:
        raise _answer(exc) from None
    job = secrets.token_urlsafe(32)
    JOBS.submit(job, "add", rows.row_id(MODULE, name), lambda: _changing(work))
    return _link(job)


# -- the stream and its poller -------------------------------------------------------

async def events(call: Any) -> Any:
    """`GET /api/events`: the stream over the `rows` topic. The first call starts the
    poller."""
    return call.stream(_feed().topics)


def _digest(value: Mapping[str, Any]) -> str:
    """The topic's value's digest, its `at` left out: a read that changed nothing else
    is not a change."""
    rest = {k: v for k, v in value.items() if k != "at"}
    return hashlib.sha256(json.dumps(rest, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode("utf-8")).hexdigest()


class _Feed:
    """The topic and the poller, on one event loop."""

    def __init__(self, loop: asyncio.AbstractEventLoop):
        self.loop = loop
        self.topics = lb.Topics(TOPIC)
        self.thread: threading.Thread | None = None
        self.skipped = 0
        self._health_at: float | None = None
        self._last: str | None = None
        self._published_at: float | None = None
        self.task = loop.create_task(self._poll(), name="services rows poller")

    async def _poll(self) -> None:
        while True:
            try:
                self.tick()
            except Exception as exc:  # noqa: BLE001 - the poller outlives every failure
                _log_once(exc, "the rows poller's tick failed")
            await asyncio.sleep(PERIOD)

    def tick(self) -> bool:
        """Start a gather, with a health pass when one is due; or, while the last gather
        still runs, skip this tick. True when a gather started."""
        if self.thread is not None and self.thread.is_alive():
            self.skipped += 1
            return False
        now = time.monotonic()
        check_health = self._health_at is None or now - self._health_at >= HEALTH_PERIOD
        if check_health:
            self._health_at = now
        self.thread = threading.Thread(target=self._gather, kwargs={"check_health": check_health}, daemon=True,
                                       name="services rows gather")
        self.thread.start()
        return True

    def _gather(self, *, check_health: bool) -> None:
        try:
            value = gather(check_health=check_health)
            digest = _digest(value)
            now = time.monotonic()
            stale = (self._published_at is None
                     or now - self._published_at >= REPUBLISH_S)
            if digest != self._last or stale:
                self.topics.publish(TOPIC, value)
                self._last, self._published_at = digest, now
        except Exception as exc:  # noqa: BLE001 - the next tick gathers again
            _log_once(exc, "the rows poller's gather failed")


_current: _Feed | None = None


def _feed() -> _Feed:
    # A page server runs one loop for its life; a loop of its own per in-process test
    # gets a fresh feed, since a task belongs to one loop.
    global _current
    loop = asyncio.get_running_loop()
    if _current is None or _current.loop is not loop:
        _current = _Feed(loop)
    return _current


__all__ = ["BY", "DAEMON_STARTS", "ENDS_NEGATIVE", "ENDS_ONE_CONFIRM", "ENDS_SLOTS_ONLY", "ENDS_STOP_ONLY",
           "HEALTH_PERIOD", "JOBS", "JOB_SHAPE", "KEY_REUSED", "NO_PUT_BACK_MARK", "ON_OFF_IN_SETTINGS",
           "PERIOD", "REPUBLISH_S", "REQUEST_APPROVAL_ONLY", "RESTART_RUN_ONLY", "ROWS_WAIT_S", "RUNS_SHOWN", "SLOTS_IN_USE",
           "SLOTS_SERVER", "SLOTS_UNREAD", "STATUS_SECONDS", "STREAK_LINES", "TIMER_RUNS",
           "TODAY_LINES", "UNKNOWN", "act", "add", "count_streak", "count_today", "disable", "enable",
           "ends", "ends_slots", "events", "every_row", "gather", "guard_slots", "in_use",
           "listing", "not_a_full_path", "projects", "put_back", "put_back_value", "read_ends", "restart",
           "restarted_value", "row", "row_value", "run", "start", "status", "stop", "switch_label", "unit",
           "with_settings"]
