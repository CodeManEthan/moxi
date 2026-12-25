"""One verdict per row: `ok`, `warn`, `fail` or `off`, with its reason and fix.

`judge` is the one function that turns what the supervisor says of a row, the row's
on/off and its health into a verdict. The list, `show`, `watch` and the doctor all show
what it returns, so a row reads the same everywhere.

The rule:

- A timer is judged by whether its schedule is armed against its on/off, and by its last
  result; never by whether a process runs. Idle between runs is `ok`; a last run that
  failed is `warn`; a gate run line `off` (the run held by its switch) or `paused` (held
  by a pause) is no failure. A timer that is on and paused reads as its pause does
  (`moxi.units.pause_of`): `off` while timed entries stand, `warn` with a kept one, `fail`
  when its pause record can't be read, with the record's path.
- A state is `fail` only for a daemon that is on and not running with no stop recorded,
  a timer that is on whose schedule is not armed, and a unit that is missing while on.
- A value the supervisor can't give is `unknown`, with the reason, and shows as `warn`.
- A running daemon whose declared health check fails is `fail`, with the check's first
  line: a check the user declared and the doctor read, not inferred.

The first case that matches gives the verdict:

    a row of another system; no supervisor          off
    being removed                                   warn, remove not finished
    a module unit whose switch is off               off
    the state can't be read                         warn, unknown
    missing                                         on: fail; off: warn
    an adopted Linux timer whose drop-in is gone    warn, not wrapped
    a daemon that is on                             running: ok; else a recorded stop
                                                    warn, none fail "not running"
    a daemon that is off                            running or starting at login: warn;
                                                    else off
    a timer that is on                              not armed: fail; paused: as its
                                                    pause reads; last run failed:
                                                    warn (an adopted Windows task's says
                                                    it is judged as a timer); else ok
    a timer that is off                             a module or adopted Linux timer: off
                                                    (its gate holds the runs); else armed:
                                                    warn, not armed: off

A daemon's stop by hand is recorded, a user daemon's on its row and a module daemon's
in the store's `module_stops`; one older than the machine's last boot is ignored, since
the daemon started again at login after it. So a daemon that is on and not running is
`fail`, "not running", only when no stop by hand holds.
"""

from __future__ import annotations

import calendar
import threading
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass

from moxi import times, units

from . import state, store
from .rows import ModuleRow, UserRow

Row = UserRow | ModuleRow

#: The verdicts, best first.
STATES = ("ok", "off", "warn", "fail")
#: Task Scheduler's own success codes (0x41300 to 0x413FF: "ready", "running", "has not
#: yet run", "queued" and the like), which a task's last result may hold. None is a
#: failure.
_SCHED_STATUS = units.TASK_STATUS_CODES
#: What an adopted Windows timer whose last run failed adds to its reason: a task adopted
#: before Windows tasks could be daemons is a timer, and a crashed logon task then reads
#: only as a failed run.
AS_TIMER = ("judged as a timer, so if it should keep running, remove it and add it again "
            "without --timer")


#: The words a verdict's `cause` holds, one per case `judge` tells apart, so a reader
#: tells a verdict's case without reading its reason. services' README lists what each
#: means. The set may grow; a reader treats a word it does not know, and None, as its
#: fallback.
CAUSES = ("elsewhere", "no-supervisor", "removing", "switched-off", "unknown", "not-here",
          "missing", "not-wrapped", "listening", "idle", "stopped", "not-running",
          "no-login", "running", "running-off", "login-off", "off", "armed-off",
          "not-armed", "schedule-failed", "paused", "last-run", "armed", "health")


@dataclass(frozen=True)
class Verdict:
    """A row's verdict. `state` is `ok`, `warn`, `fail` or `off`; `unknown` is True when
    the verdict is `warn` because a value could not be read; `reason` says why in a few
    words, a time in it in the core's shown zone and clock (`moxi.times`); `fix` is one
    command, or where the log is, or None; `cause` one of `CAUSES`, or None."""

    state: str
    reason: str
    fix: str | None = None
    unknown: bool = False
    cause: str | None = None

    def as_dict(self) -> dict[str, object]:
        return {"state": self.state, "reason": self.reason, "fix": self.fix,
                "unknown": self.unknown, "cause": self.cause}


@dataclass(frozen=True)
class LastRun:
    """A timer's last run: `failed`, a few words, when (as given, or None), and the exit
    code its gate line gives (None for a result the supervisor gave, or a line with
    none)."""

    failed: bool
    text: str
    at: str | None
    exit: int | None = None


def worst(states: Iterable[str]) -> str:
    """The worst of several verdict states (`ok` when there are none)."""
    found = list(states)
    return max(found, key=STATES.index) if found else "ok"


# --- a timer's last run -----------------------------------------------------------------

def last_run(st: units.UnitState | None) -> LastRun | None:
    """How a timer's last run went: from the gate's newest run line when there is one
    (module, written and adopted Linux timers), else from the supervisor's own last
    result (an adopted timer on macOS or Windows, or a Linux timer whose drop-in is
    gone). None when nothing is known."""
    if st is None or not st.last:
        return None
    line = {k: v for k, v in st.last.items() if k != "supervisor"}
    if line:
        return _gate_line(line)
    supervisor = st.last.get("supervisor")
    if isinstance(supervisor, Mapping):
        return _supervisor_last(supervisor)
    return None


def run_of(line: Mapping) -> LastRun:
    """How the run one gate run line records went."""
    return _gate_line(line)


def _gate_line(line: Mapping) -> LastRun:
    at = line.get("at")
    result, code = line.get("result"), line.get("exit")
    number = code if isinstance(code, int) and not isinstance(code, bool) else None
    if result == "off":
        return LastRun(failed=False, text="held off by its switch", at=at, exit=number)
    if result == "paused":
        return LastRun(failed=False, text="paused", at=at, exit=number)
    if result == "ran" and code == 0:
        return LastRun(failed=False, text="ok", at=at, exit=number)
    if result == "ran":
        return LastRun(failed=True, text=f"exit {code}", at=at, exit=number)
    if result == "unreadable" and line.get("pause_file"):
        return LastRun(failed=True, text=f"its pause record {line['pause_file']} could not "
                       "be read", at=at, exit=number)
    if result == "unreadable":
        return LastRun(failed=True, text="its switch's config file could not be read", at=at,
                       exit=number)
    if result == "not-started":
        return LastRun(failed=True, text="the command did not start", at=at, exit=number)
    return LastRun(code not in (0, None), f"{result}, exit {code}", at, number)


def _supervisor_last(found: Mapping) -> LastRun | None:
    if "last_result" in found:  # a Task Scheduler task
        code = _int(found.get("last_result"))
        at = found.get("last_run")
        if code is None:
            return None
        if code == 0 or code in _SCHED_STATUS:
            return LastRun(failed=False,
                           text="ok" if code == 0 else f"result 0x{code:08X}", at=at)
        return LastRun(failed=True, text=f"result 0x{code & 0xFFFFFFFF:08X}", at=at)
    if "result" in found:  # systemd: the timer's service
        result = str(found.get("result") or "")
        status = str(found.get("status") or "")
        if not result and not status:
            return None
        if result in ("", "success") and status in ("", "0"):
            return LastRun(failed=False, text="ok", at=None)
        said = f"exit {status}" if status not in ("", "0") else result
        return LastRun(failed=True, text=said, at=None)
    if "status" in found:  # launchd: the last exit status
        code = _int(found.get("status"))
        if code is None:
            return None
        return LastRun(code != 0, "ok" if code == 0 else f"exit {code}", None)
    return None


def _int(value) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value, 0)
        except ValueError:
            return None
    return None


# --- the stop recorded by hand ----------------------------------------------------------

_booted: list[float] = []


def boot_time() -> float | None:
    """When the machine last booted (seconds since the epoch), or None when it can't be
    read."""
    if not _booted:
        try:
            import psutil

            _booted.append(float(psutil.boot_time()))
        except Exception:  # noqa: BLE001 - an unreadable boot time ignores no stop
            return None
    return _booted[0]


def utc_seconds(utc: str) -> float | None:
    """Seconds since the epoch of a UTC time written `YYYY-MM-DDTHH:MM:SSZ`, or None."""
    return _seconds(utc)


def _seconds(utc: str) -> float | None:
    try:
        return float(calendar.timegm(time.strptime(utc, "%Y-%m-%dT%H:%M:%SZ")))
    except (TypeError, ValueError):
        return None


def stop_recorded(row: Row, booted: float | None,
                  module_stop: str | None = None) -> str | None:
    """The time of a daemon's stop by hand that still holds, or None: a user daemon's
    from its row, a module daemon's from `module_stop`, its record in the store. A stop
    from before the last boot no longer holds: the daemon started again at login since."""
    recorded = row.stopped if isinstance(row, UserRow) else module_stop
    if recorded is None:
        return None
    when = _seconds(recorded)
    if booted is not None and when is not None and when < booted:
        return None
    return recorded


# --- the verdict ------------------------------------------------------------------------

def _cmd(verb: str, row: Row) -> str:
    """`moxi services <verb> <id>`: a user row by its name, a module row by its id."""
    return f"moxi services {verb} {row.name if isinstance(row, UserRow) else row.id}"


def _unknown(reason: str) -> Verdict:
    return Verdict("warn", f"unknown: {reason}", None, unknown=True, cause="unknown")


def judge(row: Row, st: units.UnitState | None, *, is_enabled: bool | None, health: tuple[str, str] | None = None, socket: units.UnitState | None = None,
          supervisor: bool = True, booted: float | None = None,
          unread: str | None = None, module_stop: str | None = None) -> Verdict:
    """The verdict of one row.

    `st` is what the supervisor said of it (None when the read did not cover it, and
    then `unread` says why), `is_enabled` its on/off (`state.flag`; None when unreadable),
    `health` its health check's `(verdict, line)` when one ran, `socket` a module
    daemon's listening-socket state, `supervisor` False when this system has none,
    `booted` the last boot time, before which a recorded stop no longer holds, and
    `module_stop` a module daemon's recorded stop by hand."""
    found = _state_verdict(row, st, is_enabled, socket=socket, supervisor=supervisor,
                           booted=booted, unread=unread, module_stop=module_stop)
    if health is None or found.state not in ("ok", "warn") or found.unknown:
        return found
    said, line = health
    if said == "fail":
        return Verdict("fail", f"health check failed: {line}",
                       st.log if st is not None else None, cause="health")
    if said == "warn" and found.state == "ok":
        return Verdict("warn", f"health check: {line}", None, cause="health")
    return found


def _state_verdict(row: Row, st, is_enabled, *, socket, supervisor, booted, unread,
                   module_stop) -> Verdict:
    user = isinstance(row, UserRow)
    if user and not row.here:
        return Verdict("off", f"added on {row.platform}", cause="elsewhere")
    if not supervisor or (st is not None and st.state == "nobackend"):
        return Verdict("off", "no supervisor", cause="no-supervisor")
    if user and row.removing:
        return Verdict("warn", "remove not finished", _cmd("remove", row), cause="removing")
    if not user and is_enabled is False:
        return Verdict("off", f"its switch {row.switch} is off", cause="switched-off")
    if is_enabled is None:
        what = (f"its switch {row.switch}" if not user
                else f"its key {state.key(row.name)}")
        return _unknown(f"{what} can't be read")
    if st is None:
        return _unknown(unread or "the supervisor read did not cover it")
    if st.state == "unknown":
        return _unknown(st.detail or "the supervisor did not say")
    if st.state == "off":
        return Verdict("off", st.detail or "not for this system", cause="not-here")
    if st.state == "missing":
        return _missing(row, is_enabled=is_enabled)
    if user and state.is_wrapped(row) and st.wrapped is None:
        return Verdict("warn", "not wrapped: runs are neither gated nor recorded",
                       _cmd("enable" if is_enabled else "disable", row), cause="not-wrapped")
    if row.kind == "triggered":
        return _triggered(st)
    if row.kind == "daemon":
        return _daemon(row, st, is_enabled=is_enabled, socket=socket, booted=booted,
                       module_stop=module_stop)
    return _timer(row, st, is_enabled=is_enabled)


def _triggered(st) -> Verdict:
    """A service another unit's run starts: missing was already said. A failed run is
    warned with its log; a run in progress is ok; otherwise it is idle until that unit
    ends a run."""
    if st.state == "failed":
        detail = f" ({st.detail})" if st.detail else ""
        return Verdict("warn", f"last run failed{detail}", st.log, cause="last-run")
    if st.state == "active":
        return Verdict("ok", "running", cause="running")
    return Verdict("ok", "idle until another unit's run starts it", cause="idle")


def _missing(row: Row, *, is_enabled: bool) -> Verdict:
    if isinstance(row, ModuleRow):
        # A core without `write_fix` has no `--units-only` either, so it gets the bare
        # install it takes.
        write_fix = getattr(units, "write_fix", None)
        fix = write_fix(row.module) if write_fix is not None else f"moxi install {row.module}"
    elif row.form == "written":
        fix = _cmd("enable" if is_enabled else "disable", row)
    else:
        fix = _cmd("remove", row)
    what = "its unit is missing" if row.form != "adopted" else f"{row.unit} is missing"
    return Verdict("fail" if is_enabled else "warn", what, fix, cause="missing")


def _daemon(row: Row, st, *, is_enabled: bool, socket, booted, module_stop) -> Verdict:
    running = st.state == "active"
    listening = (socket is not None and socket.state == "active" and not running
                 and st.state == "inactive")
    enabled = st.enabled
    if enabled is None and socket is not None:
        enabled = socket.enabled
    if is_enabled:
        if listening:
            return Verdict("ok", "idle, socket listening", cause="listening")
        if not running:
            stopped = stop_recorded(row, booted, module_stop)
            if stopped is not None:
                return Verdict("warn", f"stopped by hand at {times.moment(stopped)}",
                               _cmd("start", row), cause="stopped")
            why = f" (failed: {st.detail})" if st.state == "failed" and st.detail else (
                " (failed)" if st.state == "failed" else "")
            return Verdict("fail", f"not running{why}", _cmd("start", row),
                           cause="not-running")
        if enabled is None:
            return _unknown("whether it starts at login can't be read"
                            + (f" ({st.detail})" if st.detail else ""))
        if enabled is False:
            fix = (f"moxi install {row.module}" if isinstance(row, ModuleRow)
                   else _cmd("enable", row))
            return Verdict("warn", "won't start at login", fix, cause="no-login")
        return Verdict("ok", "running", cause="running")
    if running:
        return Verdict("warn", "running, off at next login", _cmd("disable", row),
                       cause="running-off")
    if enabled is None:
        return _unknown("whether it starts at login can't be read"
                        + (f" ({st.detail})" if st.detail else ""))
    if enabled:
        return Verdict("warn", "starts at login, flag off", _cmd("disable", row),
                       cause="login-off")
    return Verdict("off", "off", cause="off")


def _timer(row: Row, st, *, is_enabled: bool) -> Verdict:
    module_or_wrapped = isinstance(row, ModuleRow) or state.is_wrapped(row)
    if not is_enabled:
        if module_or_wrapped:
            return Verdict("off", "off; its gate holds the runs", cause="off")
        if st.enabled is None:
            return _unknown("whether its schedule is armed can't be read"
                            + (f" ({st.detail})" if st.detail else ""))
        if st.enabled:
            return Verdict("warn", "schedule armed, flag off", _cmd("disable", row),
                           cause="armed-off")
        return Verdict("off", "off", cause="off")
    if st.enabled is None:
        return _unknown("whether its schedule is armed can't be read"
                        + (f" ({st.detail})" if st.detail else ""))
    fix = (f"moxi install {row.module}" if isinstance(row, ModuleRow)
           else _cmd("enable", row))
    if st.enabled is False:
        return Verdict("fail", "schedule not armed", fix, cause="not-armed")
    if st.state == "failed":
        return Verdict("fail", "its schedule failed"
                       + (f" ({st.detail})" if st.detail else ""), st.log or fix,
                       cause="schedule-failed")
    held = _paused(row, st)
    if held is not None:
        return held
    last = last_run(st)
    if last is not None and last.failed:
        ran = f" at {times.moment(last.at)}" if last.at else ""
        hint = f"; {AS_TIMER}" if _adopted_task(row, st) else ""
        return Verdict("warn", f"last run failed ({last.text}{ran}){hint}", st.log,
                       cause="last-run")
    if last is None:
        return Verdict("ok", "armed, no run yet", cause="armed")
    return Verdict("ok", "armed", cause="armed")


def _paused(row: Row, st) -> Verdict | None:
    """A timer's pause, as the core's status read gives it (`UnitState.pause`)."""
    found = getattr(st, "pause", None)
    if found is None:
        return None
    arg = row.name if isinstance(row, UserRow) else row.id
    if found.level == "fail":
        return Verdict("fail", f"{found.text} ({found.file})",
                       f"moxi services resume {arg}, run by the operator at their own "
                       "terminal, empties it", cause="paused")
    kept = any(entry.get("until") is None for entry in found.entries)
    return Verdict(found.level, found.text,
                   f"moxi services resume {'--kept ' if kept else ''}{arg}", cause="paused")


def _adopted_task(row: Row, st) -> bool:
    """An adopted Task Scheduler task: a row whose kind the user chose, since a task
    doesn't say whether it is meant to keep running."""
    return (isinstance(row, UserRow) and row.form == "adopted"
            and st is not None and st.backend == "schtasks")


# --- every row at once ------------------------------------------------------------------

@dataclass(frozen=True)
class View:
    """One row as the reads show it: the row, what the supervisor said (`st`, None when
    not read), its on/off (`is_enabled`), its health check's `(verdict, line)` when one ran,
    its verdict, and its recorded stop by hand (`stopped`, UTC, or None)."""

    row: Row
    st: units.UnitState | None
    flag: bool | None
    health: tuple[str, str] | None
    verdict: Verdict
    stopped: str | None = None


def flags(rows: Sequence[Row]) -> dict[str, bool | None]:
    """Each row's on/off by id, reading each module's settings once."""
    switches: dict[tuple[str, str | None], bool | None] = {}
    out: dict[str, bool | None] = {}
    for row in rows:
        if isinstance(row, ModuleRow):
            key = (row.module, row.switch)
            if key not in switches:
                switches[key] = state.flag(row)
            out[row.id] = switches[key]
        else:
            out[row.id] = state.flag(row)
    return out


def healths(pairs: Sequence[tuple[Row, units.UnitState | None]],
            seconds: float | None = None, *,
            at_once: int | None = None) -> dict[str, tuple[str, str]]:
    """Every health check that applies, each under its own limit; by row id. They all
    start at once, or with `at_once`, no more than that many run at a time, the rest
    waiting their turn. A check still running, or still waiting, after `seconds`
    (default: the health limit and a second) for each turn the checks need is `fail`:
    "did not finish", or "did not get its turn" for one still waiting, which then never
    runs."""
    limit = (state.HEALTH_SECONDS + 1.0) if seconds is None else seconds
    out: dict[str, tuple[str, str]] = {}
    threads: list[tuple[str, threading.Thread]] = []
    lock = threading.Lock()
    turns = threading.BoundedSemaphore(at_once) if at_once else None
    over = threading.Event()
    started: set[str] = set()

    def check(row: Row, st) -> None:
        try:
            found = state.health(row, st)
        except Exception as exc:  # noqa: BLE001 - a check that breaks is a failing check
            found = ("fail", f"the check could not run: {exc}")
        if found is not None:
            with lock:
                out[row.id] = found

    def run(row: Row, st) -> None:
        if turns is None:
            check(row, st)
            return
        with turns:
            with lock:
                if over.is_set():
                    return
                started.add(row.id)
            check(row, st)

    for row, st in pairs:
        if row.kind != "daemon" or st is None or st.state != "active":
            continue
        if isinstance(row, UserRow) and not row.health:
            continue
        thread = threading.Thread(target=run, args=(row, st), daemon=True,
                                  name=f"services health {row.id}")
        thread.start()
        threads.append((row.id, thread))
    rounds = 1 if not at_once else max(1, -(-len(threads) // at_once))
    deadline = time.monotonic() + limit * rounds
    for ident, thread in threads:
        thread.join(max(0.0, deadline - time.monotonic()))
    with lock:
        over.set()
        for ident, thread in threads:
            if not thread.is_alive() or ident in out:
                continue
            if turns is not None and ident not in started:
                out[ident] = ("fail", "did not get its turn: the other checks took the "
                                      "health pass's time")
            else:
                out[ident] = ("fail", f"did not finish in {state.HEALTH_SECONDS:g} s")
        return dict(out)


def within(fn: Callable[[], object], seconds: float):
    """`fn()` in a worker thread, waited on for `seconds`: `(True, value)`, or
    `(False, None)` when it did not return in time. What it raises is raised here. A
    thread that overran is left to finish on its own."""
    box: list = []

    def work():
        try:
            box.append((True, fn()))
        except BaseException as exc:  # handed back to the caller
            box.append((False, exc))

    thread = threading.Thread(target=work, daemon=True, name="services status")
    thread.start()
    thread.join(seconds)
    if not box:
        return False, None
    ok, value = box[0]
    if not ok:
        raise value
    return True, value


@dataclass(frozen=True)
class Reading:
    """What the supervisor and the store said of some rows, read together: each row's
    unit state and socket by id, why the supervisor wasn't read (`unread`, else None),
    each row's on/off, and the module daemons' recorded stops by hand."""

    states: Mapping[str, units.UnitState | None]
    sockets: Mapping[str, units.UnitState | None]
    unread: str | None
    flags: Mapping[str, bool | None]
    module_stops: Mapping[str, str]


def read(rows: Sequence[Row], *, status_seconds: float | None = None) -> Reading:
    """One read of the supervisor for `rows`, then of their on/off and the module
    daemons' stops by hand. With `status_seconds`, the supervisor read gets that long in
    a worker thread; past it every row's state is None, with `unread` saying so. A
    caller that holds the core lock across the store read that gave `rows` and this
    gets one consistent picture: an act writes a row's stop and its unit under that
    lock."""
    rows = list(rows)
    unread = None
    if status_seconds is None:
        states, sockets = state.read_with_sockets(rows)
    else:
        done, value = within(lambda: state.read_with_sockets(rows), status_seconds)
        if done:
            states, sockets = value
        else:
            states, sockets = {r.id: None for r in rows}, {}
            unread = f"the supervisor did not answer in {status_seconds:g} s"
    module_stops = (store.read_module_stops()
                    if any(isinstance(r, ModuleRow) and r.kind == "daemon" for r in rows)
                    else {})
    return Reading(states, sockets, unread, flags(rows), module_stops)


def views(rows: Sequence[Row], *, check_health: bool = False,
          status_seconds: float | None = None,
          health_seconds: float | None = None, health_at_once: int | None = None,
          known_health: Mapping[str, tuple[str, str]] | None = None,
          reading: Reading | None = None) -> list[View]:
    """Every row's view, from one supervisor read: `reading`, or one made now (see
    `read`). With `check_health`, every running
    daemon's check runs, all at once or `health_at_once` at a time, waited on for
    `health_seconds` a turn (see `healths`);
    `known_health` gives results of an earlier run to judge with instead. With
    `status_seconds`, the read gets that long in a worker thread; past it every row read
    is `unknown` and no health runs."""
    rows = list(rows)
    supervisor = units.backend() is not None
    if reading is None:
        reading = read(rows, status_seconds=status_seconds)
    states, sockets, unread = reading.states, reading.sockets, reading.unread
    if unread is not None:
        check_health = False
    on = reading.flags
    if check_health:
        checked = healths([(r, states.get(r.id)) for r in rows], health_seconds,
                          at_once=health_at_once)
    elif known_health is not None and unread is None:
        checked = {r.id: known_health[r.id] for r in rows if r.id in known_health
                   and (st := states.get(r.id)) is not None and st.state == "active"}
    else:
        checked = {}
    booted = boot_time()
    module_stops = reading.module_stops
    out = []
    for row in rows:
        st = states.get(row.id)
        stopped = row.stopped if isinstance(row, UserRow) else module_stops.get(row.id)
        verdict = judge(row, st, is_enabled=on[row.id], health=checked.get(row.id),
                        socket=sockets.get(row.id), supervisor=supervisor, booted=booted,
                        unread=unread, module_stop=module_stops.get(row.id))
        out.append(View(row, st, on[row.id], checked.get(row.id), verdict, stopped))
    return out


__all__ = ["STATES", "CAUSES", "Verdict", "LastRun", "View", "worst", "last_run", "run_of",
           "boot_time", "utc_seconds", "stop_recorded", "judge", "flags", "healths", "within", "Reading",
           "read", "views"]
