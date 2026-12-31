"""The acts on rows: start, stop, restart, enable, disable, add and remove, and the
approval acts: approve, decline and revoke.

Each act takes one row id (`<module>/<name>`, `services/<name>` or a bare `<name>`), or
for `add` the new row, and returns one `Outcome`: the exit code (0 done; 1 an act or a
write failed, or the state read after it does not match; 2 asked wrongly; 3 refused; 75
the store or the core lock stayed busy), the lines to print and the fix. It never prints.

What each act calls, by the row's form (services builds no supervisor command; the core's
writer, `moxi.units`, does the rest):

- a module row M/N: `units.<act>(M, [N])` to start, stop or restart it (a daemon's
  stop recorded in the store's `module_stops`, cleared by start, restart and enable);
  `moxi.config.set_value(M, <its switch>, ...)` to enable or disable it (refused without a
  switch); add and remove are refused, since it comes and goes with its module.
- a written row N: `units.<act>("services", [N])`; enable and disable set the store's
  flag, then `apply(plan("services", only=[N]))`; add writes the row, then its unit;
  remove takes the unit, then the row.
- an adopted row N of unit REF: `units.<act>("services", [REF], foreign=True,
  kinds={REF: <its kind>})`, enable and disable included, after the flag (only Task
  Scheduler reads the kind; a task adopted without --timer is a daemon there, judged by
  whether its process runs); an adopted Linux timer's on/off is its key
  `adopted.N` in services' config instead. add records the row and makes the unit match
  it; remove forgets the row and leaves the unit as it was.

Every act on a row terminates in every state. The rules that make it so:

- An act that changes the store takes the core lock first (`moxi.files.lock(
  moxi.paths.core_lock(), nested=True)`, so the core's own calls inside it yield to it),
  and holds it around the write and the supervisor call that goes with it. Past its
  timeout nothing is written and the act exits 75. No store transaction is held across a
  supervisor call: each write is one short transaction. A reader that takes the same lock
  (`between_acts`) around its store read and its supervisor read never sees an act's
  write without the supervisor call that goes with it.
- `add` deletes its own row whenever the core will not write the unit, so no row
  outlives a refused add. `remove` deletes the row whenever no unit or drop-in of it
  remains, or none can exist here (a row of another system, no supervisor, an editable
  install); the row stays, marked as being removed, only while a unit or drop-in the
  supervisor failed to take away remains, and `remove` again retries.
- `remove`, of every form, takes three steps, all inside its claim on the row's name, a
  lock file that a second removal of that name finds held and is refused on: under the
  core lock it marks the row as being removed, and from then on acts on that row alone,
  told by its `created`; with no lock held it calls each removal listener
  (`api.REMOVALS`), each in a child process of its own with a limit
  (`removals.call`); under the core lock, held to the row's end, it takes the unit and
  the row away. A marked written row's unit stays declared until that last step. A
  listener that refuses, can't be loaded or listed, or doesn't end in time stops it:
  the mark this run set comes off under the core lock, and it is refused (exit 3) with
  the listener's reason and fix. While something of a listener's call still runs the
  mark stays. A mark an earlier run left stays; a stop at any step leaves the row
  marked, and `remove` again calls every listener again and finishes.
- An act that read a row before it took the core lock reads it again under the lock
  (`_still`), so one that waited while a removal marked the row, or removed it and a
  new one of its name came, is refused.
- A row of another system, a row being removed, and every row while there is no
  supervisor allow `remove` and the reads, nothing else.
- A turn-on of a timer or a daemon (`enable`, and `add_written` or `add_adopted` with
  `enable`) is for the caller its `caller` names (`approvals.Caller`). The person's acts
  at once and records an approval of the row as it then stands, in use, once it
  succeeded, by the caller's way: the terminal's, or the services page's for a press
  that carries ui's person mark. A press without the mark is another caller. Any other
  caller's, and a call
  that names no caller, needs a standing approval of the row's digest as it is now. The
  approval, the digest and the switch are read and made under the one core lock, so
  nothing changes between them. Without an approval it records a request and is refused
  (exit 3) with the block and the ways to approve; an add adds the row off first. An
  adopted unit that a caller other than the person adds with `enable` and that is fully on
  already is registered on, with nothing at the supervisor changed, and reads as running
  without approval. `disable` by the person ends the row's approval; by any
  other caller it first records, under the core lock, the end a read works out (an off
  made outside `moxi services`, a change), then pauses only an approval that still
  stands; `remove` ends it and its waiting request.
- `enable` of a module's timer with no switch whose unit is not written as declared is
  the write of that unit (`_write_on`, approvals' module doc), for the caller by the same
  rule: the person's writes at once, any other's on a standing approval of the row's
  digest, which the write uses up. The write is the core's own, of that timer alone.
- After each act the supervisor is read again: a daemon's start and restart must read
  `active` and its stop must not; enable and disable must read the schedule or login
  start matching the flag (a daemon also running or not, an adopted Linux timer its
  key). A timer's start, stop and restart are judged by what the core's act returned,
  since a run may end before any read. A value the supervisor can't give is printed
  with its reason and does not fail the act.
"""

from __future__ import annotations

import os
import shutil
import threading
import sys
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, replace
from functools import wraps
from pathlib import Path

import moxi.config
import moxi.exit
import moxi.files
import moxi.paths
import moxi.times
from moxi import units

from . import approvals, asking, projects_link, rows, state, store, verdict
from .errors import Busy, Refused, ServicesError, Usage
from .rows import MODULE, ModuleRow, UserRow
from .units import leaving

#: Who a change is recorded as made by, unless the caller says otherwise.
BY = approvals.BY_ACTS
#: How long an act waits for the core lock (an install, or another act), in seconds.
LOCK_TIMEOUT = 30.0
#: The kinds of plan the core may make for a unit that it will write.
_WRITES = ("add", "change", "keep")
#: Who a turn-off or hold for a changed row is recorded as made by.
BY_CHANGE = "moxi services, for a changed row"
#: What a command prints when it turned off a changed row the operator approved.
TURNED_OFF = ("This changed a timer the operator approved, so it is off now, and they are "
              "being told. Run `moxi services enable {id}` to ask for approval of the new "
              "version.")
#: Who a `remove` is for, while it runs.
_remover = threading.local()

Row = UserRow | ModuleRow


@dataclass(frozen=True)
class Outcome:
    """What one act did on one row: `code` is the exit code, `lines` what to print (the
    core's and the supervisor's lines verbatim among them), `fix` the one command or step
    that fixes a failure, or None."""

    id: str
    act: str
    code: int
    lines: tuple[str, ...] = ()
    fix: str | None = None
    #: Lines the core printed itself while the act ran (a module daemon switch's units
    #: applied by `moxi.config.set`), kept apart so a verb does not print them twice.
    said: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        return self.code == moxi.exit.OK


class _Lines(list):
    """An act's lines, and apart from them (`said`) the lines the core printed itself."""

    def __init__(self):
        super().__init__()
        self.said: list[str] = []


class _Done(Exception):
    """Ends an act early with its outcome's code, lines and fix."""

    def __init__(self, code: int, lines: Sequence[str], fix: str | None = None):
        super().__init__(lines[0] if lines else "")
        self.code = code
        self.lines = tuple(lines)
        self.fix = fix


def _outcome(act: str) -> Callable:
    """Wrap an act so that every way it ends is an `Outcome`: a `ServicesError` gives
    its own exit code, reason and fix; a `moxi.config.ConfigError` is a refusal (exit 3)
    with its text, or 75 when the config file stayed locked."""

    def decorate(fn: Callable) -> Callable:
        @wraps(fn)
        def run(target, *args, **kwargs) -> Outcome:
            ident = _ident(target)
            lines = _Lines()
            try:
                code, fix = fn(target, *args, lines=lines, **kwargs)
            except _Done as done_exc:
                return Outcome(ident, act, done_exc.code, tuple(lines) + done_exc.lines, done_exc.fix,
                               tuple(lines.said))
            except ServicesError as exc:
                return Outcome(ident, act, exc.exit_code, (*lines, exc.reason), exc.fix,
                               tuple(lines.said))
            except moxi.config.ConfigError as exc:
                code = moxi.exit.TEMPFAIL if exc.exit_code == moxi.exit.TEMPFAIL \
                    else moxi.exit.REFUSED
                return Outcome(ident, act, code, (*lines, str(exc)), exc.fix,
                               tuple(lines.said))
            return Outcome(ident, act, code, tuple(lines), fix, tuple(lines.said))
        return run
    return decorate


def _ident(target) -> str:
    if isinstance(target, str):
        return target if "/" in target else rows.row_id(MODULE, target)
    return getattr(target, "id", str(target))


# --- finding a row ----------------------------------------------------------------------

def resolve(ident: str) -> Row:
    """The row an id names: a user row from the store, or a module row from the
    installed modules' declarations. `services/<name>` with the name of one of services'
    own units names that module row, never a stored row. An unknown id is `Refused`
    (exit 3)."""
    module, name = rows.parse_id(ident)
    if rows.is_user(module) and name not in rows.own_units():
        row = store.get(name)
        if row is None:
            raise Refused(f"no service is named {name}",
                          "`moxi services list` shows every row's id")
        return row
    found, _ = rows.module_rows([module])
    for row in found:
        if row.name == name:
            return row
    raise Refused(f"{module}/{name} is no daemon or timer of an installed module",
                  "`moxi services list` shows every row's id")


def _refuse_own_name(name: str) -> None:
    """`Refused` (exit 3) when `name` is one of services' own units, which no user row
    may take."""
    kind = rows.own_units().get(name)
    if kind is None and name == _reserved_watch_name():
        kind = "timer"
    if kind is not None:
        raise Refused(f"{name} is services' own {kind}; choose another name", None)


def _reserved_watch_name() -> str | None:
    """The approval watch's name, which no user row may take: the store's, or the name
    it would take when the store holds none yet."""
    from . import watch

    try:
        return watch.reserved_name()
    except ServicesError:
        return None


def _refuse_watch(row: Row, act: str) -> None:
    """`Refused` (exit 3) when `row` is the approval watch and this run is not the
    person's: services keeps it while something is approved."""
    from . import watch

    if watch.is_watch(row) and not approvals.is_person():
        raise Refused(f"{row.id}: {watch.KEEPS}; only the operator at their own terminal "
                      f"can {act} it", None)


def _refuse_unless_actable(row: Row) -> None:
    """Refuse (exit 3) every act but `remove` and the reads on a row being removed, a
    row of another system, and any row while there is no supervisor."""
    if isinstance(row, UserRow):
        if not row.here:
            raise Refused(f"{row.id} was added on {row.platform}; on this system only "
                          "the reads and remove work",
                          f"moxi services remove {row.name}")
        if row.removing:
            raise Refused(f"{row.id}: remove not finished",
                          f"moxi services remove {row.name}")
    if units.backend() is None:
        raise Refused(f"{row.id}: no supervisor on this system, so there is nothing to "
                      "act on; only the reads and remove work", None)


def _still(row: Row) -> Row:
    """`row` as the store holds it now, for an act that read it before it took the core
    lock: a user row gone, added again since, or marked as being removed meanwhile is
    refused (exit 3). A module row is given back as it is. The caller holds the core
    lock."""
    if not isinstance(row, UserRow):
        return row
    now = store.get(row.name)
    if now is None or now.created != row.created:
        raise Refused(f"{row.id} was removed while this act waited for the core lock; "
                      "nothing was done", "`moxi services list` shows every row's id")
    if now.removing:
        raise Refused(f"{row.id}: remove not finished", f"moxi services remove {row.name}")
    return now


# --- the core lock ----------------------------------------------------------------------

def _take_core_lock(stack: ExitStack, timeout_s: float) -> None:
    """The core lock, entered on `stack`, waited for the whole `timeout_s` seconds before
    `moxi.files.LockTimeout`. A timed lock wait on Windows ends on the system's clock
    tick (about 15.6 ms), so it can give up a tick early; a wait that ends before the
    deadline, read on the performance counter, is waited again for the time left."""
    deadline = time.perf_counter() + timeout_s
    left = timeout_s
    while True:
        try:
            stack.enter_context(moxi.files.lock(moxi.paths.core_lock(),
                                                timeout_s=max(left, 0.0), nested=True))
            return
        except moxi.files.LockTimeout:
            left = deadline - time.perf_counter()
            if left <= 0:
                raise


@contextmanager
def _locked() -> Iterator[None]:
    """The core lock, waited for `LOCK_TIMEOUT` seconds; then `Busy` (exit 75), with
    nothing written."""
    stack = ExitStack()
    try:
        _take_core_lock(stack, LOCK_TIMEOUT)
    except moxi.files.LockTimeout as exc:
        who = f"pid {exc.holder}" if exc.holder else "another process"
        raise Busy(f"the core lock stayed held by {who} (an install, or another act) "
                   f"past {LOCK_TIMEOUT:g} s; nothing was changed",
                   str(exc.path)) from None
    with stack:
        yield


@contextmanager
def between_acts(timeout_s: float) -> Iterator[None]:
    """The core lock, for a read of the store and the supervisor together, so no act's
    write and supervisor call fall between them; waited for `timeout_s` seconds, then
    `Busy`."""
    stack = ExitStack()
    try:
        _take_core_lock(stack, timeout_s)
    except moxi.files.LockTimeout as exc:
        who = f"pid {exc.holder}" if exc.holder else "another process"
        raise Busy(f"the rows weren't read: the core lock stayed held by {who} (an "
                   f"install, or an act) past {timeout_s:g} s", str(exc.path)) from None
    with stack:
        yield


# --- reading again after an act ---------------------------------------------------------

def _unknown(st: units.UnitState | None) -> str | None:
    """The reason a state can't be judged, or None when it can."""
    if st is None:
        return "the supervisor read did not cover it"
    if st.state in ("unknown", "nobackend"):
        return st.detail or st.state
    return None


def _log_fix(st: units.UnitState | None) -> str | None:
    return f"its log: {st.log}" if st is not None and st.log else None


#: How long a daemon's re-read after a stop waits for it to read stopped, in seconds:
#: launchd answers a stop while the process is still closing.
STOP_WAIT_S = 5.0
#: The pause between those reads, in seconds.
STOP_READ_EVERY_S = 0.1


def _check_running(row: Row, *, want: bool, lines: list[str]) -> int:
    """A daemon's re-read after start, restart or stop: `active` exactly when `want`.
    After a stop it reads again until the daemon no longer reads `active`, for at most
    `STOP_WAIT_S` seconds, before the verdict."""
    st = state.read_one(row)
    if not want:
        st = _read_until_stopped(row, st)
    why = _unknown(st)
    if why is not None:
        lines.append(f"{row.id}: unknown after the act: {why}")
        return moxi.exit.OK
    running = st.state == "active"
    if running == want:
        return moxi.exit.OK
    detail = f" ({st.detail})" if st.detail else ""
    lines.append(f"{row.id} reads {st.state}{detail}, not "
                 f"{'running' if want else 'stopped'}")
    raise _Done(moxi.exit.ERROR, (), _log_fix(st))


def _read_until_stopped(row: Row, st: units.UnitState | None) -> units.UnitState | None:
    """`st`, or a later read of `row` while `st` reads `active`, until one doesn't or
    `STOP_WAIT_S` has passed."""
    deadline = time.monotonic() + STOP_WAIT_S
    while st is not None and st.state == "active" and time.monotonic() < deadline:
        time.sleep(STOP_READ_EVERY_S)
        st = state.read_one(row)
    return st


def _check_enabled(row: Row, *, enabled: bool, lines: list[str], wrapped: bool = False) -> int:
    """The re-read after enable or disable (and after add): the schedule or the start at
    login matches the flag, a daemon is running or not to match, an adopted Linux timer
    is wrapped and its key matches."""
    st = state.read_one(row)
    why = _unknown(st)
    if why is not None:
        lines.append(f"{row.id}: unknown after the act: {why}")
        return moxi.exit.OK
    wrong: list[str] = []
    if st.state == "missing":
        wrong.append("has no unit")
    elif wrapped:
        if st.wrapped is None:
            wrong.append("is not wrapped")
        key_on = state.flag(row)
        if key_on is None:
            lines.append(f"{row.id}: its key {state.key(row.name)} can't be read")
        elif key_on != enabled:
            wrong.append(f"its key {state.key(row.name)} is not {_word(enabled=enabled)}")
        if enabled and st.enabled is False:
            wrong.append("its schedule is not armed")
    else:
        if st.enabled is None:
            lines.append(f"{row.id}: whether it is enabled is unknown"
                         + (f": {st.detail}" if st.detail else ""))
        elif st.enabled != enabled:
            wrong.append(f"reads {'disabled' if enabled else 'enabled'}")
        if row.kind == "daemon" and (st.state == "active") != enabled:
            wrong.append(f"reads {st.state}, not {'running' if enabled else 'stopped'}")
    if not wrong:
        return moxi.exit.OK
    lines.append(f"{row.id} {', and '.join(wrong)}")
    raise _Done(moxi.exit.ERROR, (), _log_fix(st))


def _kinds(row: UserRow) -> dict[str, str]:
    """The `kinds` an adopted row's acts pass: its unit read as the row's kind, a
    triggered row's as a daemon. Only Task Scheduler reads it, where a task doesn't say
    its own kind."""
    return {row.unit: rows.unit_kind(row.kind)}


def _word(*, enabled: bool) -> str:
    return "on" if enabled else "off"


def _acted(results: Sequence[units.Acted], lines: list[str]) -> bool:
    ok = True
    for acted in results:
        lines.extend(acted.lines)
        ok = ok and acted.ok
    return ok


def _applied(results: Sequence[units.Applied], lines: list[str]) -> bool:
    ok = True
    for applied in results:
        lines.extend(applied.lines)
        ok = ok and applied.ok
    return ok


def _quiet(line: str) -> None:
    """The core's `say`: its lines are in each `Applied` already."""


# --- start, stop, restart ---------------------------------------------------------------

def start(ident: str, *, by: str = BY) -> Outcome:
    """Start a row: a daemon now, a timer's run now."""
    return _run("start", ident, by=by)


def stop(ident: str, *, by: str = BY) -> Outcome:
    """Stop a row: a daemon until the next login or start, a timer's run in progress. No
    flag changes; a daemon's stop is recorded."""
    return _run("stop", ident, by=by)


def restart(ident: str, *, by: str = BY) -> Outcome:
    """Restart a row: stop, then start; a timer's run ended, then run once."""
    return _run("restart", ident, by=by)


def _run(act: str, ident: str, *, by: str) -> Outcome:
    return _outcome(act)(_run_body)(ident, act, by=by)


def _run_body(ident: str, act: str, *, by: str, lines: list[str]):
    row = resolve(ident)
    if act != "start":
        _refuse_watch(row, act)
    _refuse_unless_actable(row)
    if act != "stop":
        held = paused_words(row)
        if held is not None:
            raise Refused(f"{row.id} is paused ({held[0]}), so a run by hand is refused",
                          f"{held[1]} ends the pause")
    call = getattr(units, act)
    if isinstance(row, ModuleRow) and row.kind == "daemon":
        with _locked():
            # A stop by hand is recorded; start and restart clear it.
            _record_module_stop([row.id], store.now() if act == "stop" else None, by=by)
            ok = _acted(call(row.module, [row.name]), lines)
    elif isinstance(row, ModuleRow):
        ok = _acted(call(row.module, [row.name]), lines)
    else:
        with _locked():
            row = _still(row)
            if row.kind == "daemon":
                # A stop by hand is recorded; start and restart clear it.
                when = store.now() if act == "stop" else None
                if row.stopped != when:
                    store.write(lambda c: store.set_stopped(c, row.name, when, by=by))
            if row.form == "written":
                ok = _acted(call(MODULE, [row.name]), lines)
            else:
                ok = _acted(call(MODULE, [row.unit], foreign=True, kinds=_kinds(row)),
                            lines)
    if not ok:
        return moxi.exit.ERROR, None
    if row.kind == "daemon":
        return _check_running(row, want=act != "stop", lines=lines), None
    if act != "stop":
        _note_gate_off(row, lines)
    return moxi.exit.OK, None


def _record_module_stop(idents: Sequence[str], when: str | None, *, by: str) -> None:
    """Record a module daemon's stop by hand at `when`, or clear the records of `idents`
    with None; a clear with nothing recorded writes nothing. The caller holds the core
    lock."""
    if when is None:
        idents = [i for i in idents if i in store.read_module_stops()]
        if not idents:
            return

    def change(conn):
        for ident in idents:
            store.set_module_stop(conn, ident, when, by=by)
    store.write(change)


def _note_gate_off(row: Row, lines: list[str]) -> None:
    """A module or adopted Linux timer runs now through its gate; with its switch or key
    off the gate records the run `off` and runs nothing. Say so."""
    if isinstance(row, ModuleRow):
        if row.switch is not None and state.switch_on(row.module, row.switch) is False:
            lines.append(f"{row.id}: its switch {row.switch} is off, so the run is "
                         "recorded off and nothing ran; turn it on with: "
                         f"moxi services enable {row.id}")
    elif state.is_wrapped(row) and state.flag(row) is False:
        lines.append(f"{row.id}: its key {state.key(row.name)} is off, so the run is "
                     "recorded off and nothing ran; turn it on with: "
                     f"moxi services enable {row.name}")


# --- enable, disable --------------------------------------------------------------------

def enable(ident: str, *, by: str = BY,
           caller: approvals.Caller | None = None) -> Outcome:
    """Turn a row on: a daemon enabled and running, a timer's schedule armed, when it
    returns. A module row through its declared switch.

    `caller` says who asks (module doc): the person's turn-on acts at once and records an
    approval, by the caller's way (`terminal`, or `page` for a press with the person
    mark); any other, and None, needs a standing approval of
    the row as it is now, or it records a request and is refused (exit 3). With
    `caller.message`, that comms message is read as the approval first."""
    done = _outcome("enable")(_switch_body)(ident, enabled=True, by=by, caller=caller)
    if not done.ok:
        return done
    try:
        held = paused_words(resolve(ident))
    except ServicesError:
        held = None
    if held is None:
        return done
    return replace(done, lines=(*done.lines, f"{done.id}: its runs wait, since it is "
                                             f"paused: {held[0]}"))


def disable(ident: str, *, by: str = BY,
            caller: approvals.Caller | None = None) -> Outcome:
    """Turn a row off: a daemon disabled and stopped, a timer's schedule off (a run in
    progress finishes) or its runs held by the gate. A module row through its switch.
    The row's approval ends when `caller` is the person, and is paused for
    any other caller and for None, unless a read already ends it (turned off outside
    `moxi services`, changed): that end is recorded instead."""
    return _outcome("disable")(_switch_body)(ident, enabled=False, by=by, caller=caller)


def _switch_body(ident: str, *, enabled: bool, by: str,
                 caller: approvals.Caller | None, lines: list[str]):
    caller = approvals.other() if caller is None else caller
    row = resolve(ident)
    if not enabled:
        _refuse_watch(row, "disable")
    _refuse_unless_actable(row)
    if isinstance(row, UserRow) and row.kind == "triggered":
        raise Refused(f"{row.id} runs when another unit's run ends; turn that unit's "
                      "row off", None)
    if not approvals.applies(row):
        if enabled and approvals.writes(row):
            return _write_on(ident, caller, by=by, lines=lines)
        return _switch_row(row, enabled=enabled, by=by, lines=lines)
    if not enabled:
        return _turn_off(ident, caller, by=by, lines=lines)
    if caller.kind == approvals.PERSON_KIND:
        return _person_on(ident, caller, by=by, lines=lines)
    return _other_on(ident, caller, by=by, lines=lines)


def _settle(row: Row, *, by: str = approvals.BY_OUTSIDE,
            lines: list[str] | None = None) -> None:
    """Record what a read works out of `row`'s standing approval now
    (`approvals.settle`), and finish the mark that leaves. The caller holds the core
    lock."""
    ledger = store.read_ledger()
    if ledger.standing(row.id) is not None:
        _settle_read(row, ledger, approvals.read_digest(row), flag=state.flag(row),
                     st=state.read_one(row), by=by, lines=lines)


def _settle_read(row: Row, ledger: store.Ledger, digest: approvals.Digest, *,
                 flag: bool | None, st, by: str = approvals.BY_OUTSIDE,
                 lines: list[str] | None = None) -> store.Approval | None:
    """`approvals.settle`, then the mark it left finished at once (the order of
    `finish_marks`). The caller holds the core lock."""
    standing = approvals.settle(row, ledger, digest, flag=flag, st=st, by=by)
    if standing is None and ledger.standing(row.id) is not None:
        mark = store.read_ledger().mark(row.id)
        said = _Lines()
        if mark is not None and _finish_mark(mark, said) and mark.mark == "to turn off" \
                and lines is not None:
            said.append(TURNED_OFF.format(id=approvals.arg(row)))
        if lines is not None:
            lines.extend(said)
    return standing


def finish_marks(lines: list[str] | None = None) -> int:
    """Finish every mark on record, under the core lock: a changed row turned off, an
    adopted daemon's new version held back, and the mark cleared. A mark whose step fails
    stays for the next run. Returns how many are left. Never raises for a step that
    failed."""
    lines = [] if lines is None else lines
    said = _Lines()
    try:
        marks = store.read_ledger().marks
        if not marks:
            return 0
        with _locked():
            for mark in store.read_ledger().marks:
                _finish_mark(mark, said)
        return len(store.read_ledger().marks)
    except ServicesError as exc:
        said.append(f"a turn-off still to finish was left for the next run: {exc.reason}")
        return -1
    finally:
        lines.extend(said)


def _finish_mark(mark: store.Mark, lines: list[str]) -> bool:
    """Do what `mark` says is left, and clear it; whether it is done."""
    try:
        row = resolve(mark.row)
    except Refused:
        store.write(lambda c: store.clear_mark(c, mark.row))
        return True
    done = True
    if mark.mark == "to turn off":
        if not approvals.reads_off(row, state.read_one(row), flag=state.flag(row)):
            try:
                code, _fix = _switch_row(row, enabled=False, by=BY_CHANGE, lines=lines)
            except ServicesError as exc:
                lines.append(f"{row.id}: {exc.reason}")
                code = moxi.exit.ERROR
            done = code == moxi.exit.OK
    elif isinstance(row, UserRow) and row.form == "adopted" and row.kind == "daemon":
        acted = units.hold(row.unit)
        lines.extend(getattr(acted, "lines", ()) or ())
        done = bool(getattr(acted, "ok", False))
        if done:
            store.write(lambda c: store.set_hold(c, row.id, row.unit))
    if done:
        store.write(lambda c: store.clear_mark(c, mark.row))
    return done


def _release(row: Row, lines: list[str]) -> None:
    """Release the hold of an adopted daemon's earlier version, once its new one is
    approved and on, or the row removed."""
    try:
        held = store.read_ledger().hold(row.id)
    except ServicesError:
        return
    if held is None:
        return
    acted = units.release(held.unit)
    if getattr(acted, "ok", False):
        store.write(lambda c: store.clear_hold(c, row.id))
    else:
        lines.extend(getattr(acted, "lines", ()) or ())


def settle_seen(views: Sequence[verdict.View]) -> None:
    """For a pass that has read `views`: each row turned on or off since its standing
    approval's record was written is read again under the core lock, and what that read
    works out recorded. A store that can't be read or written, a lock that stays held and
    a row gone since leave it to the next pass."""
    try:
        ledger = store.read_ledger()
        for view in views:
            if approvals.applies(view.row) and approvals.moved(
                    view.row, ledger, flag=view.flag, st=view.st):
                with between_acts(LOCK_TIMEOUT):
                    _settle(resolve(view.row.id), lines=[])
    except ServicesError:
        return


def _turn_off(ident: str, caller: approvals.Caller, *, by: str, lines: list[str]):
    """A turn-off of a row with an on and off of its own, under the core lock. For a
    caller that isn't the person, the end a read works out (an off made
    outside `moxi services`, a change) is recorded first, before the switch, so its
    pause is written only over an approval that still stands (approvals' rule)."""
    with _locked():
        row = resolve(ident)
        _refuse_unless_actable(row)
        if caller.kind == approvals.OTHER_KIND:
            _settle(row, lines=lines)
        code, fix = _switch_row(row, enabled=False, by=by, lines=lines)
        if code == moxi.exit.OK:
            approvals.turned_off(row, caller)
    return code, fix


def _switch_row(row: Row, *, enabled: bool, by: str, lines: list[str]):
    """Turn `row` on or off as its form does."""
    if isinstance(row, ModuleRow):
        return _switch_module(row, enabled=enabled, by=by, lines=lines)
    if row.form == "written":
        return _switch_written(row, enabled=enabled, by=by, lines=lines)
    if state.is_wrapped(row):
        return _switch_wrapped(row, enabled=enabled, by=by, lines=lines)
    return _switch_adopted(row, enabled=enabled, by=by, lines=lines)


def _person_on(ident: str, caller: approvals.Caller, *, by: str, lines: list[str]):
    """The person's turn-on: at once, and, once it succeeded, an approval of the row as
    it stood, read under the same lock, recorded as in use (approvals' rule), by the
    caller's way and name."""
    with _locked():
        row = resolve(ident)
        _refuse_unless_actable(row)
        digest = approvals.read_digest(row)
        code, fix = _switch_row(row, enabled=True, by=by, lines=lines)
    if code == moxi.exit.OK and digest.value is not None:
        with _locked():
            _record_person(row, digest, caller)
            _clear_mark(row)
            _release(row, lines)
    return code, fix


def _record_person(row: Row, digest: approvals.Digest, caller: approvals.Caller) -> None:
    """The person's approval of `row` at `digest`, in use: it is on now."""
    name = caller.name or approvals.BY_PERSON
    approvals.record(row, digest.value, way=caller.way, pointer=None, by=name,
                     used_by=name, block=digest.block)


def _clear_mark(row: Row) -> None:
    """The operator's own turn-on of a marked row: what the mark left is theirs now."""
    if store.read_ledger().mark(row.id) is not None:
        store.write(lambda c: store.clear_mark(c, row.id))


def _other_on(ident: str, caller: approvals.Caller, *, by: str, lines: list[str],
              again: bool = True):
    """A turn-on by a caller that isn't the person. Under the core lock: the row and its
    digest read again, the ends a read works out recorded, the launcher's answer to the
    request's ask weighed (`_weigh`), a message read as the approval when
    `caller.message` names one, then the switch when an approval of that digest stands.
    Without one: the decline's refusal, or a request, the launcher's ask added to it
    (`asking.ask`), and its refusal. With `caller.request` nothing is asked."""
    message = connector = None
    if caller.message is not None:
        # Read before the lock: a comms read may take seconds.
        try:
            message, connector = approvals.read_message(caller.message)
        except Refused as exc:
            row = resolve(ident)
            lines += [exc.reason, "Nothing is recorded or turned on.", "",
                      "They can approve in any of these ways:",
                      *approvals.ways(row, "")[:1]]
            return moxi.exit.REFUSED, None
    # The launcher is read before the lock too: its read may ask comms.
    api = asking.launcher()
    answer = asking.heard(api, resolve(ident).id, caller.request)
    refused: str | None = None
    request = None
    with _locked():
        row = resolve(ident)
        _refuse_unless_actable(row)
        ledger = store.read_ledger()
        decline = ledger.decline(row.id)
        digest = approvals.read_digest(row, decline=decline)
        if digest.value is None:
            raise Refused(f"{digest.problem}; no request is recorded and nothing is "
                          "turned on", None)
        standing = _settle_read(row, ledger, digest, flag=state.flag(row),
                                st=state.read_one(row), lines=lines)
        if standing is None and not ledger.mark(row.id) and approvals.install_yes(row):
            # A yes typed at `moxi install` for exactly this version: recorded now.
            taken = store.read_ledger().taken
            if (row.id, digest.value) not in taken:
                approvals.record(row, digest.value, way="install", pointer=None,
                                 by=approvals.BY_INSTALL, block=digest.block)
                standing = store.read_ledger().standing(row.id)
        ledger = store.read_ledger()
        waiting = ledger.waiting(row.id)
        if standing is None or standing.digest != digest.value:
            weighed = _weigh(api, answer, row, digest, waiting, caller, message, connector)
            if weighed is not None:
                standing, decline, digest, waiting = weighed
        if (caller.request is not None
                and (standing is None or standing.digest != digest.value)):
            # `--request` asks nothing: a yes found turned the row on above.
            pass
        elif caller.message is not None and (standing is None
                                             or standing.digest != digest.value):
            refused = approvals.message_refusal(message, waiting, connector,
                                                caller.message)
            if refused is None and waiting.digest != digest.value:
                refused = "the row changed since the request"
            switched = refused is None and approvals.switched_since(row, waiting.asked)
            if switched:
                store.write(lambda conn: store.end_request(conn, row.id,
                                                           approvals.ENDED_SWITCHED))
                lines.append(f"{row.id}: comms:{caller.message} is not counted: "
                             f"{approvals.ENDED_SWITCHED}. They are asked again.")
            if refused is None and not switched:
                approvals.record(row, digest.value, way="comms",
                                 pointer=f"comms:{caller.message}",
                                 by=str(message["author"].get("name")),
                                 block=digest.block)
                standing = store.read_ledger().standing(row.id)
        if refused is None and standing is not None and standing.digest == digest.value:
            code, fix = _switch_row(row, enabled=True, by=by, lines=lines)
        elif refused is None and caller.request is not None:
            return _request_refused(row, caller.request, answer, waiting, lines)
        elif refused is None:
            if decline is not None and decline.live and decline.digest == digest.value:
                raise Refused(approvals.declined_text(row, decline), None)
            name, kind = ((caller.name, caller.asker) if caller.name
                          else approvals.asker())
            request = approvals.ask(row, digest, asked_by=name, asker=kind)
    # The ways are read after the lock: each is a read of comms.
    if refused is not None:
        lines.append(f"{row.id}: comms:{caller.message} does not approve it: {refused}. "
                     "Nothing is recorded or turned on.")
        lines += ["", "They can approve in any of these ways:"]
        lines += (approvals.ways(row, waiting.code) if waiting is not None else
                  approvals.ways(row, "")[:1])
        return moxi.exit.REFUSED, None
    if request is not None:
        return _asked(api, row, request, caller, by=by, lines=lines, again=again,
                      ident=ident)
    if code == moxi.exit.OK:
        with _locked():
            approvals.mark_used(row, by=caller.name or approvals.NO_SESSION)
            _release(row, lines)
    return code, fix


def _unwritten(row: Row) -> units.UnitChange | None:
    """The write the core plans for the timer of a row with no switch
    (`approvals.writes`): its `add` or `change`, or None when its unit is as declared or
    the plan would not write it (another program's file is there, the install is
    editable). The caller holds the core lock."""
    for change in units.plan(row.module, only=[row.name]):
        if (change.kind == "timer" and change.name == row.name
                and change.action in ("add", "change")):
            return change
    return None


def _write_on(ident: str, caller: approvals.Caller, *, by: str, lines: list[str]):
    """`enable` of a module's timer with no switch whose unit is not written as declared:
    the write `moxi install MODULE --units-only` keeps for the person at the keyboard
    (approvals' module doc). Under the core lock the row, the plan and the digest are
    read; the person's own run writes at once; any other writes only on a standing
    approval of that digest, a message read as one first when `caller.message` names it.
    Without one: the decline's refusal, or a request and its refusal. The write ends the
    approval it used. A timer whose unit is as declared is refused as before
    (`_switch_module`): there is nothing to write."""
    person = caller.kind == approvals.PERSON_KIND
    message = connector = None
    if not person and caller.message is not None:
        # Read before the lock: a comms read may take seconds.
        try:
            message, connector = approvals.read_message(caller.message)
        except Refused as exc:
            lines += [exc.reason, "Nothing is recorded or written.", "",
                      "They can approve in any of these ways:",
                      *approvals.ways(resolve(ident), "")[:1]]
            return moxi.exit.REFUSED, None
    refused: str | None = None
    request = waiting = None
    with _locked():
        row = resolve(ident)
        _refuse_unless_actable(row)
        ledger = store.read_ledger()
        if not approvals.writes(row) or _unwritten(row) is None:
            if ledger.standing(row.id) is not None or ledger.waiting(row.id) is not None:
                # Written since, by the person's own install: nothing is left to approve.
                def over(conn):
                    store.end_approval(conn, row.id, approvals.ENDED_WRITTEN)
                    store.end_request(conn, row.id, approvals.ENDED_WRITTEN)
                store.write(over)
            return _switch_row(row, enabled=True, by=by, lines=lines)
        decline = ledger.decline(row.id)
        digest = approvals.read_digest(row, decline=decline)
        if digest.value is None:
            raise Refused(f"{digest.problem}; no request is recorded and nothing is "
                          "written", None)
        if person:
            name = caller.name or approvals.BY_PERSON
            code, fix = _write_unit(row, lines)
            if code == moxi.exit.OK:
                approvals.record(row, digest.value, way=caller.way, pointer=None, by=name,
                                 used_by=name, block=digest.block)
                store.write(lambda conn: store.end_approval(
                    conn, row.id, approvals.ENDED_WRITTEN))
            return code, fix
        standing = ledger.standing(row.id)
        if standing is not None and standing.digest != digest.value:
            store.write(lambda conn: store.end_approval(conn, row.id,
                                                        approvals.ENDED_CHANGED))
            standing = None
        waiting = ledger.waiting(row.id)
        if standing is None and caller.message is not None:
            refused = approvals.message_refusal(message, waiting, connector,
                                                caller.message)
            if refused is None and waiting.digest != digest.value:
                refused = "the row changed since the request"
            if refused is None:
                approvals.record(row, digest.value, way="comms",
                                 pointer=f"comms:{caller.message}",
                                 by=str(message["author"].get("name")),
                                 block=digest.block)
                standing = store.read_ledger().standing(row.id)
        if standing is not None:
            code, fix = _write_unit(row, lines)
            if code == moxi.exit.OK:
                def used(conn):
                    store.mark_used(conn, row.id, by=caller.name or approvals.NO_SESSION)
                    store.end_approval(conn, row.id, approvals.ENDED_WRITTEN)
                store.write(used)
                lines.append(f"{row.id}: written on the approval {standing.given_by} gave")
            return code, fix
        if refused is None:
            if decline is not None and decline.live and decline.digest == digest.value:
                raise Refused(approvals.declined_text(row, decline), None)
            name, kind = ((caller.name, caller.asker) if caller.name
                          else approvals.asker())
            request = approvals.ask(row, digest, asked_by=name, asker=kind)
    # The ways are read after the lock: each is a read of comms.
    if refused is not None:
        lines.append(f"{row.id}: comms:{caller.message} does not approve it: {refused}. "
                     "Nothing is recorded or written.")
        lines += ["", "They can approve in any of these ways:"]
        lines += (approvals.ways(row, waiting.code) if waiting is not None else
                  approvals.ways(row, "")[:1])
        return moxi.exit.REFUSED, None
    lines += approvals.refusal(row, request.block.split("\n"),
                               approvals.ways(row, request.code))
    return moxi.exit.REFUSED, None


def _write_unit(row: Row, lines: list[str]):
    """Write the unit of a timer with no switch through the core's writer, that timer
    alone and cleared by name, as the units-only write clears it. The caller holds the
    core lock."""
    changes = [change for change in units.plan(row.module, only=[row.name])
               if change.kind == "timer" and change.name == row.name]
    cleared = {change.unit for change in changes}
    if not _applied(units.apply(changes, say=_quiet, cleared=cleared), lines):
        return moxi.exit.ERROR, units.write_fix(row.module)
    return moxi.exit.OK, None


def _weigh(api, answer, row: Row, digest: approvals.Digest, waiting, caller, message,
           connector):
    """Under the core lock: the launcher's answer to the open request's ask. A yes for
    the row as it is now is taken and recorded; a no is recorded as a decline and ends
    the request, unless a message's yes for it is later. None where nothing changed,
    else the standing approval, the decline, the digest and the open request after it.
    A row behind a settings switch changed outside `moxi services` since the request has
    its request ended instead, and is asked again."""
    if api is None or answer is None or not asking.fits(waiting, answer):
        return None
    if answer.state in asking.YES_STATES and waiting.digest == digest.value:
        if approvals.switched_since(row, waiting.asked):
            store.write(lambda conn: store.end_request(conn, row.id,
                                                       approvals.ENDED_SWITCHED))
            return None, store.read_ledger().decline(row.id), digest, None
        if not asking.take(api, answer):
            return None
        approvals.record(row, digest.value, way="launcher",
                         pointer=f"launcher:{answer.id}",
                         by=answer.by or asking.BY_LAUNCHER, block=digest.block)
        ledger = store.read_ledger()
        return ledger.standing(row.id), ledger.decline(row.id), digest, None
    if answer.state != "refused":
        return None
    if caller.message is not None and approvals.message_refusal(
            message, waiting, connector, caller.message) is None:
        said, no = (approvals.instant((message or {}).get("timestamp")),
                    approvals.instant(answer.at))
        if said is not None and no is not None and said > no:
            return None
    at, by = asking.stamp_of(answer.at), answer.by or asking.BY_LAUNCHER

    def change(conn):
        store.set_decline(conn, row.id, waiting.digest, by=by, at=at)
        store.end_request(conn, row.id, approvals.ENDED_DECLINED)
    store.write(change)
    decline = store.read_ledger().decline(row.id)
    if waiting.digest == digest.value:
        raise Refused(approvals.declined_text(row, decline), None)
    return None, decline, approvals.read_digest(row, decline=decline), None


def watch_yes(api, answer, message: store.Message, request: store.Request,
              lines: list[str]) -> None:
    """The operator's yes to the watch's own message: under the core lock, the row, its
    digest, the open request and the switch's history are read again, and only where the
    row is the version the message showed is the yes used, to do what the message asked
    (`message.asks`) and no more. A row changed since gets a new message; a read that
    fails raises, and the next pass reads again."""
    from . import told
    from .watch import BY_WATCH

    with _locked():
        now = next((m for m in store.read_messages() if m.id == message.id), None)
        if now is None or now.ask_state != store.ASK_ASKED:
            return
        try:
            row = resolve(request.row)
        except Refused:
            _done(message)
            return
        if store.read_ledger().waiting(row.id) != request:
            _done(message)
            return
        digest = approvals.read_digest(row)
        if digest.value is None:
            raise Busy(f"{row.id} can't be read ({digest.problem})", None)
        if digest.value != request.digest:
            store.write(lambda conn: asking.replace(conn, now, row, digest))
            lines.append(f"services: {row.id} changed since the operator was asked; the "
                         "yes is not used, and the version there is now is asked about")
            return
        st, flag = state.read_one(row), state.flag(row)
        if getattr(st, "state", None) == "unknown":
            raise Busy(f"{row.id}: its supervisor can't be read now", None)
        switched = approvals.switched_since(row, request.asked, unread=None)
        if switched is None:
            raise Busy(f"{row.id}: its settings history can't be read now", None)
        if switched:
            store.write(lambda conn: store.end_request(conn, row.id,
                                                       approvals.ENDED_SWITCHED))
            _done(message)
            return
        if not asking.take(api, answer):
            return
        running = approvals.reads_on(row, st, flag=flag)
        approvals.record(row, digest.value, way="launcher",
                         pointer=f"launcher:{answer.id}",
                         by=answer.by or asking.BY_LAUNCHER, block=digest.block,
                         used_by=BY_WATCH if running and message.asks != store.ASK_ON
                         else None)
        _done(message)
        said = _Lines()
        if message.asks == store.ASK_ON:
            code, _fix = _switch_row(row, enabled=True, by=BY_WATCH, lines=said)
        elif message.asks == store.ASK_REPLACE:
            _release(row, said)
            code = moxi.exit.OK
            # Only a version that runs is replaced: a row paused or stopped since gets
            # the approval alone.
            if running and getattr(st, "state", None) == "active" and \
                    isinstance(row, UserRow) and row.unit:
                acted = units.restart(MODULE, [row.unit], foreign=True, kinds=_kinds(row))
                code = moxi.exit.OK if _acted(acted, said) else moxi.exit.ERROR
        else:
            code = moxi.exit.OK
        lines.extend(said)
        if code != moxi.exit.OK:
            subject, text = told.still_off(row.id, list(said))
            store.write(lambda conn: told.owe(conn, subject, text, [row.id]))
        elif message.asks == store.ASK_ON:
            approvals.mark_used(row, by=BY_WATCH)


def _done(message: store.Message) -> None:
    store.write(lambda conn: store.set_message(conn, message.id,
                                               ask_state=store.ASK_DONE))


def _request_refused(row: Row, rid: str, answer, waiting, lines: list[str]):
    """`--request RID` with no yes found: 3 for an id that fits no open request, 75 while
    its ask still waits, else 3."""
    if answer is None and asking.launcher() is None:
        lines.append(f"{row.id}: --request {rid} is read through the launcher, which isn't "
                     "installed here; nothing is turned on. Run it without --request.")
        return moxi.exit.REFUSED, None
    if not asking.fits(waiting, answer):
        lines += asking.not_fit(row, rid)
        return moxi.exit.REFUSED, None
    lines.append(f"{row.id}: request {rid} holds no yes that turns it on ({answer.state}); "
                 "nothing is turned on.")
    if answer.state == "asked":
        lines.append("Run it again once the operator has answered.")
        return moxi.exit.TEMPFAIL, None
    lines.append("Run it without --request to ask again.")
    return moxi.exit.REFUSED, None


def _asked(api, row: Row, request: store.Request, caller, *, by: str, lines: list[str],
           again: bool, ident: str):
    """The refusal of a turn-on with a request, the launcher's ask added to it where the
    launcher is installed: 75 while that ask waits at a door, else 3. An ask the launcher
    gives back with a yes in it is used at once."""
    if api is None:
        lines += approvals.refusal(row, request.block.split("\n"),
                                   approvals.ways(row, request.code))
        return moxi.exit.REFUSED, None
    found = asking.ask(api, row, request, locked=_locked)
    approval = found.approval
    if approval is not None and approval.state in asking.YES_STATES and again:
        return _other_on(ident, caller, by=by, lines=lines, again=False)
    if found.busy:
        lines.append(f"{row.id}: {found.why}; nothing was sent. Run this command again "
                     "in a minute.")
        return moxi.exit.TEMPFAIL, None
    if approval is None:
        lines += approvals.refusal(row, request.block.split("\n"),
                                   approvals.ways(row, request.code))
        lines += asking.unasked_line(found.why)
        return moxi.exit.REFUSED, None
    name, kind = (caller.name, caller.asker) if caller.name else approvals.asker()
    lines += asking.refusal(api, row, request, approval, asker_kind=kind, asker_name=name)
    return (moxi.exit.TEMPFAIL if approval.state == "asked" else moxi.exit.REFUSED), None


def _switch_module(row: ModuleRow, *, enabled: bool, by: str, lines: list[str]):
    """A module unit is turned on and off only through the switch its module declares;
    one that declares none is refused, never forced. Turned on, each timer of the switch
    whose unit is not written yet gets one more line, naming the command that writes it."""
    if row.switch is None:
        raise Refused(f"{row.id} declares no switch, so it has no on and off of its own",
                      f"stop it with `moxi services stop {row.id}`, or remove its module "
                      f"with `moxi uninstall {row.module}`")
    with _locked():
        if enabled:
            # Turning the switch on starts every daemon it covers, so their stops by
            # hand no longer hold.
            found, _ = rows.module_rows([row.module])
            _record_module_stop([r.id for r in found if r.switch == row.switch
                                 and r.kind == "daemon"], None, by=by)
        applied = moxi.config.set_value(row.module, row.switch, enabled, by=by)
    lines.append(f"{row.module} {row.switch} set to {str(enabled).lower()}")
    # `moxi.config.set` prints the lines of a daemon switch's units as it applies them.
    failed = not _applied(applied, lines.said)
    # A timer the switch turned on whose unit is not written yet: the command that writes
    # it.
    if enabled:
        lines.extend(units.unwritten_timers(row.module, row.switch))
    if failed:
        return moxi.exit.ERROR, f"moxi install {row.module}"
    return moxi.exit.OK, None


def _set_flag(row: UserRow, *, enabled: bool, by: str) -> None:
    def change(conn):
        store.set_enabled(conn, row.name, enabled=enabled, by=by)
        if enabled and row.stopped is not None:
            store.set_stopped(conn, row.name, None, by=by)
    store.write(change)


def _switch_written(row: UserRow, *, enabled: bool, by: str, lines: list[str]):
    with _locked():
        row = _still(row)
        _set_flag(row, enabled=enabled, by=by)
        changes = units.plan(MODULE, only=[row.name])
        code = _plan_refused(changes, row.name, lines)
        if code is not None:
            return code, None
        if not _applied(units.apply(changes, say=_quiet), lines):
            return moxi.exit.ERROR, f"moxi services {'enable' if enabled else 'disable'} {row.name}"
    return _check_enabled(row, enabled=enabled, lines=lines), None


def _switch_adopted(row: UserRow, *, enabled: bool, by: str, lines: list[str]):
    with _locked():
        row = _still(row)
        _set_flag(row, enabled=enabled, by=by)
        call = units.enable if enabled else units.disable
        ok = _acted(call(MODULE, [row.unit], foreign=True, kinds=_kinds(row)), lines)
    if not ok:
        return moxi.exit.ERROR, f"moxi services {'enable' if enabled else 'disable'} {row.name}"
    return _check_enabled(row, enabled=enabled, lines=lines), None


def _switch_wrapped(row: UserRow, *, enabled: bool, by: str, lines: list[str]):
    """An adopted Linux timer: wrapped again when its drop-in is gone, then its key set;
    `enable` also arms the schedule when it isn't."""
    retry = f"moxi services {'enable' if enabled else 'disable'} {row.name}"
    with _locked():
        row = _still(row)
        _set_flag(row, enabled=enabled, by=by)
        if row.unit not in units.wraps(MODULE):
            if not _wrap(row, lines):
                return moxi.exit.ERROR, retry
        if not _set_key(row, enabled=enabled, by=by, lines=lines):
            return moxi.exit.ERROR, retry
        if enabled:
            st = state.read_one(row)
            if st is not None and st.enabled is False:
                if not _acted(units.enable(MODULE, [row.unit], foreign=True,
                                           kinds=_kinds(row)), lines):
                    return moxi.exit.ERROR, retry
    return _check_enabled(row, enabled=enabled, lines=lines, wrapped=True), None


def _set_key(row: UserRow, *, enabled: bool, by: str, lines: list[str]) -> bool:
    """Set an adopted Linux timer's key; a config file that refuses it is a failure of
    the act (exit 1), since the row is already written."""
    try:
        moxi.config.set_value(MODULE, state.key(row.name), enabled, by=by)
    except moxi.config.ConfigError as exc:
        lines.append(str(exc))
        return False
    lines.append(f"{row.unit}: runs {_word(enabled=enabled)} ({MODULE} {state.key(row.name)} = "
                 f"{str(enabled).lower()})")
    return True


def _wrap(row: UserRow, lines: list[str]) -> bool:
    """Wrap an adopted Linux timer. Every caller sets its key right after, and says how
    the key now stands, so on a success the core's lines telling the user to set that
    key (the backend's and the core's own) are left out."""
    key = state.key(row.name)
    acted = units.wrap(row.unit, module=MODULE, key=key, name=row.name)
    told = f"moxi config set {MODULE} {key} "
    lines.extend([line for line in acted.lines if told not in line] if acted.ok
                 else acted.lines)
    return acted.ok


def _plan_refused(changes: Sequence[units.UnitChange], name: str,
                  lines: list[str]) -> int | None:
    """None when the core plans to write `name`'s unit; else its reason in `lines` and
    the exit code: 3 for a refusal, 1 for a skip or no plan at all."""
    mine = [c for c in changes if c.name == name and c.kind != "socket"]
    if mine and all(c.action in _WRITES for c in mine):
        return None
    if not mine:
        lines.append(f"{rows.row_id(MODULE, name)}: the core planned no unit for it")
        return moxi.exit.ERROR
    for change in mine:
        if change.action not in _WRITES:
            lines.append(f"{change.unit}: {change.reason}")
    if any(c.action == "refuse" for c in mine):
        return moxi.exit.REFUSED
    return moxi.exit.ERROR


# --- add --------------------------------------------------------------------------------

def add_written(name: str, argv: Sequence[str], *, is_timer: bool = False,
                every: str | None = None, at: Sequence[str] | None = None,
                days: Sequence[str] | None = None, cwd: str | None = None,
                health: Sequence[str] | None = None, project: str | None = None,
                launches_session: bool = False, doc: str = "", enable: bool = False,
                resolve_argv: bool = True, by: str = BY,
                caller: approvals.Caller | None = None) -> Outcome:
    """Add a written row, then its unit: `argv` run as a daemon, or with `is_timer` on the
    schedule `every` or `at` (and `days`). `at`'s times of day are in the machine's zone,
    each in either clock (`5:30 PM`, `17:30`), and stored as `HH:MM`. It starts off unless
    `enable`.

    `resolve_argv` finds `argv[0]` on PATH (`.exe` on Windows) and stores its absolute
    path, refused (exit 3) when it is not found; without it `argv[0]` must already be
    absolute. A project key is checked through projects and stored as projects spells it.
    Whenever the core will not write the unit, the row is deleted again.

    With `enable`, `caller` says who asks, as `enable`'s does: a caller other than the
    person, and None, gets the row added off and its request recorded, and
    the outcome is the refusal (exit 3)."""
    caller = approvals.other() if caller is None else caller
    gated = enable and caller.kind == approvals.OTHER_KIND
    added = _outcome("add")(_add_written)(
        name, argv, is_timer=is_timer, every=every, at=at, days=days, cwd=cwd, health=health,
        project=project, launches_session=launches_session, doc=doc,
        enable=enable and not gated, resolve_argv=resolve_argv, by=by)
    return _after_add(added, name, enable=enable, caller=caller, by=by)


def _after_add(added: Outcome, name: str, *, enable: bool | None,
               caller: approvals.Caller, by: str) -> Outcome:
    """After an add: the person's added on records an approval, in use (approvals'
    rule); another caller's added off when it asked for on takes the request path, its
    lines after the add's."""
    if not added.ok or enable is not True:
        return added
    row = store.get(name)
    if row is None:
        return added
    if caller.kind == approvals.PERSON_KIND:
        digest = approvals.read_digest(row)
        if digest.value is not None:
            with _locked():
                _record_person(row, digest, caller)
        return added
    if row.enabled:
        # An adopted unit that was on already: registered on, without approval.
        return added
    asked = _turn_on(row.id, by=by, caller=caller)
    return Outcome(added.id, added.act, asked.code, added.lines + asked.lines, asked.fix,
                   added.said + asked.said)


def _add_written(name, argv, *, is_timer, every, at, days, cwd, health, project,
                 launches_session, doc, enable, resolve_argv, by, lines):
    rows.check_name(name)
    _refuse_own_name(name)
    argv = list(argv)
    if not argv or not isinstance(argv[0], str) or not argv[0]:
        raise Usage("give the command to run after --", None)
    if resolve_argv:
        found = shutil.which(argv[0])
        if found is None:
            where = "" if os.path.dirname(argv[0]) else " on PATH"
            raise Refused(f"{argv[0]} is not found{where}, or is not executable",
                          "give the absolute path of a program that runs")
        argv[0] = os.path.abspath(found)
    fields = dict(name=name, form="written", kind="timer" if is_timer else "daemon",
                  argv=argv, cwd=cwd, every=every, at=rows.schedule_at(_list(at)),
                  days=_list(days), health=_list(health), project=project,
                  platform=sys.platform, doc=doc, launches_session=launches_session)
    rows.check_fields(fields)
    if project is not None:
        fields["project"] = projects_link.lookup(project)
    if units.backend() is None:
        raise Refused("no supervisor on this system, so a service can't be added here",
                      None)
    with _locked():
        store.write(lambda c: store.insert(c, enabled=enable, by=by, **fields))
        try:
            changes = units.plan(MODULE, only=[name])
        except Exception as exc:  # noqa: BLE001 - any failure to plan deletes the row
            _forget(name)
            lines.append(f"{rows.row_id(MODULE, name)}: the core could not plan its unit: "
                         f"{exc}")
            return moxi.exit.ERROR, None
        code = _plan_refused(changes, name, lines)
        if code is not None:
            _forget(name)
            lines.append(f"{rows.row_id(MODULE, name)} not added")
            return code, None
        if not _applied(units.apply(changes, say=_quiet), lines):
            # Its unit may be partly written: the row stays, for remove, enable or
            # disable to finish.
            return moxi.exit.ERROR, f"moxi services remove {name}"
    lines.append(f"{rows.row_id(MODULE, name)} added, {_word(enabled=enable)}")
    row = store.get(name)
    return _check_enabled(row, enabled=enable, lines=lines), None


def _list(value) -> list | None:
    return None if value is None else list(value)


def _forget(name: str, *, created: str | None = None) -> None:
    """Delete row `name`, ending its approval and its waiting request in the same write;
    its decline stays on record, to show. A removal by a run that isn't the person's
    of a row the operator approved records the message in the same write. With
    `created`, only the row added at that time: another row of that name is left, and
    `Refused` raised."""
    caller = getattr(_remover, "caller", None)
    row = store.get(name)
    if created is not None and (row is None or row.created != created):
        raise Refused(f"services/{name} is no longer the service this removal marked; it "
                      "is left alone", f"moxi services remove {name}")
    if row is not None:
        _release(row, [])

    def change(conn):
        if created is not None:
            now = store.fetch(conn, name)
            if now is None or now.created != created:
                raise Refused(f"services/{name} is no longer the service this removal "
                              "marked; it is left alone", f"moxi services remove {name}")
        store.delete(conn, name)
        if row is not None:
            approvals.forget(conn, row, caller=caller)
        else:
            store.forget_approvals(conn, rows.row_id(MODULE, name))
    store.write(change)


def add_adopted(name: str, ref: str, *, enable: bool | None, is_timer: bool = False,
                triggered: bool = False,
                every: str | None = None, at: Sequence[str] | None = None,
                days: Sequence[str] | None = None,
                health: Sequence[str] | None = None, project: str | None = None,
                launches_session: bool = False, doc: str = "", by: str = BY,
                caller: approvals.Caller | None = None) -> Outcome:
    """Adopt foreign unit `ref` as row `name`, recording `enable` as what is true at the
    supervisor and making the unit match it. Its own file is never written; a Linux timer
    is wrapped by the core's drop-in, or not adopted. A timer's `every`, or `at` with
    `days`, is the schedule its unit runs on, recorded on the row and never written into
    the unit; a timer given none has no period of its own.

    `triggered` adopts a systemd service another unit's run starts. The row is stored on,
    and the unit's own on/off is left as it is: `enable` is None, and there is no
    `--timer`, schedule, `health` or `launches_session`. Elsewhere it is refused.

    `enable` None is asked wrongly (exit 2), with what the supervisor reads now, except
    for a triggered row. A unit that is missing, whose on/off can't be read (unless it is
    triggered), in moxi's own namespace, or already held by another row is refused (exit
    3). On systemd a unit is held too when it is tied by a timer's Triggers to one another
    row holds: the service a timer triggers, or the timer that triggers a service.

    With `enable` True, `caller` says who asks, as `enable`'s does. For a caller other
    than the person, and for None, nothing that runs is changed: a unit the
    supervisor reads as fully on (a timer's schedule armed; a daemon starting at login
    and running) is registered on, with no approval, and reads as running without
    approval; any other is stored off with its unit left as the supervisor has it (a
    systemd timer still wrapped, its key off), and its request is recorded and refused
    (exit 3)."""
    caller = approvals.other() if caller is None else caller
    leave = enable is True and caller.kind == approvals.OTHER_KIND
    added = _outcome("add")(_add_adopted)(
        name, ref, enable=enable, is_timer=is_timer, triggered=triggered, every=every,
        at=at, days=days, health=health, project=project,
        launches_session=launches_session, doc=doc, by=by, leave=leave)
    return _after_add(added, name, enable=enable, caller=caller, by=by)


def _add_adopted(name, ref, *, enable, is_timer, triggered, every, at, days, health,
                 project, launches_session, doc, by, leave, lines):
    rows.check_name(name)
    _refuse_own_name(name)
    if triggered:
        if is_timer:
            raise Usage("--triggered takes no --timer", None)
        if enable is not None:
            raise Usage("--triggered takes neither --enable nor --disable", None)
        if every is not None or at is not None or days is not None:
            raise Usage("--triggered takes no schedule", None)
        if health:
            raise Usage("--triggered takes no --health: a health check runs only on a running daemon", None)
        if launches_session:
            raise Usage("--triggered takes no --launches-session: only a timer's run asks before it spends usage", None)
    backend = units.backend()
    if triggered and backend != "systemd":
        raise Refused("only systemd starts a unit when another unit's run ends", None)
    if backend is None:
        raise Refused("no supervisor on this system, so there is no unit to adopt", None)
    kind = rows.check_ref(ref, backend, is_timer=is_timer, triggered=triggered)
    fields = dict(name=name, form="adopted", kind=kind, unit=ref, every=every,
                  at=rows.schedule_at(_list(at)), days=_list(days), health=_list(health),
                  project=project, platform=sys.platform, doc=doc,
                  launches_session=launches_session)
    rows.check_fields(fields)
    _held(name, ref)
    if backend == "launchd":
        plist = Path.home() / "Library" / "LaunchAgents" / f"{ref}.plist"
        if not plist.is_file():
            raise Refused(f"{ref} has no plist in ~/Library/LaunchAgents; services adopts "
                          "only the user's own agents", None)
    # Other rows' timers here are read with the REF, in the same status call, for what
    # their Triggers name.
    timers = _timers(name) if backend == "systemd" else []
    kinds = {ref: rows.unit_kind(kind)}
    read = {s.name: s for s in units.status([], foreign=[ref, *timers], kinds=kinds)}
    st = read.get(ref)
    triggers = {unit: read[unit].triggers for unit in timers if unit in read}
    _held(name, ref, st, triggers)
    _adoptable(ref, kind, st, enable=enable)
    if project is not None:
        fields["project"] = projects_link.lookup(project)
    stored_on = True if kind == "triggered" else enable
    if leave and kind != "triggered":
        # Nothing that runs is changed: on only when it is fully on already.
        stored_on = st.enabled is True and (kind == "timer" or st.state == "active")
    probe = UserRow(**{**dict.fromkeys(UserRow._fields), **fields, "enabled": stored_on,
                       "removing": False})
    wrapped = state.is_wrapped(probe) and backend == "systemd"
    retry = f"moxi services {'enable' if enable else 'disable'} {name}"
    with _locked():
        # Again under the lock: another add of the same unit, or of one its Triggers
        # ties to it, may have written its row since the check above.
        _held(name, ref, st, triggers)
        store.write(lambda c: store.insert(c, enabled=stored_on, by=by, **fields))
        if kind == "triggered":
            # Its on and off belong to the unit whose run starts it. Leave this unit as
            # the supervisor has it, including a static instance that says neither.
            lines.append(f"{rows.row_id(MODULE, name)} adopts {ref} as triggered, on")
            return moxi.exit.OK, None
        if wrapped:
            if not _wrap(probe, lines):
                return _wrap_refused(probe, lines), None
            if not _set_key(probe, enabled=stored_on, by=by, lines=lines):
                return moxi.exit.ERROR, retry
            if enable and not leave and st.enabled is False:
                if not _acted(units.enable(MODULE, [ref], foreign=True, kinds=kinds),
                              lines):
                    return moxi.exit.ERROR, retry
        elif not leave:
            call = units.enable if enable else units.disable
            if not _acted(call(MODULE, [ref], foreign=True, kinds=kinds), lines):
                return moxi.exit.ERROR, retry
    if leave:
        ident = rows.row_id(MODULE, name)
        if not stored_on:
            lines.append(f"{ident} adopts {ref} as a {kind}, off; {ref} is left as the "
                         "supervisor has it")
            return moxi.exit.OK, None
        lines.append(f"{ident} adopts {ref} as a {kind}, on: it was on already, and it "
                     "runs without approval until the operator approves it")
        _tell_registered(store.get(name))
        return _check_enabled(store.get(name), enabled=True, lines=lines,
                              wrapped=wrapped), None
    lines.append(f"{rows.row_id(MODULE, name)} adopts {ref} as a {kind}, {_word(enabled=enable)}")
    return _check_enabled(store.get(name), enabled=enable, lines=lines, wrapped=wrapped), None


def _tell_registered(row: UserRow | None) -> None:
    """A unit registered on while running with no approval: the operator is told,
    once."""
    from . import watch

    if row is not None:
        watch.tell_found([row], [])


def _held(name: str, ref: str, st: units.UnitState | None = None,
          triggers: dict[str, str | None] | None = None) -> None:
    """Refuse a unit another row already holds: one adopted by another row, or a Linux
    timer another module or row has wrapped.

    Given the REF's state `st`, also a unit tied to it by a systemd timer's Triggers:
    for a timer REF, the service it triggers when another row adopted that service or
    it is in moxi's own namespace (a written or module row's unit); and another row's
    timer that triggers the REF, or the same service as a timer REF. `triggers` holds
    what other rows' timers trigger, by unit; a timer row not in it is read here and
    added. Only systemd reports Triggers, so elsewhere the REF alone is compared."""
    others = [r for r in store.read_rows() if r.form == "adopted" and r.name != name]
    for other in others:
        if other.unit == ref:
            raise Refused(f"{ref} is already adopted as {other.id}",
                          f"`moxi services show {other.name}` shows it")
    wrapped = units.wraps(MODULE).get(ref)
    if wrapped is not None:
        raise Refused(f"{ref} is already wrapped for services/{wrapped.name}",
                      f"moxi services remove {wrapped.name}")
    if st is None or st.backend != "systemd":
        return
    service = st.triggers
    if service is not None:
        if rows.is_own_ref(service):
            raise Refused(f"{ref} triggers {service}, a unit in moxi's own namespace; "
                          "that unit is a row already", None)
        for other in others:
            if other.unit == service:
                raise Refused(f"{ref} triggers {service}, already adopted as {other.id}",
                              f"`moxi services show {other.name}` shows it")
    if triggers is None:
        triggers = {}
    timers = [o for o in others if o.kind == "timer" and o.here]
    unread = [o.unit for o in timers if o.unit not in triggers]
    if unread:
        triggers.update({s.name: s.triggers for s in units.status([], foreign=unread)})
    for other in timers:
        named = triggers.get(other.unit)
        if named is not None and named == ref:
            raise Refused(f"{ref} is triggered by {other.unit}, already adopted as "
                          f"{other.id}", f"`moxi services show {other.name}` shows it")
        if named is not None and named == service:
            raise Refused(f"{ref} triggers {service}, as {other.unit} does, already "
                          f"adopted as {other.id}",
                          f"`moxi services show {other.name}` shows it")


def _timers(name: str) -> list[str]:
    """The units of the timers other rows adopted on this system."""
    return [r.unit for r in store.read_rows()
            if r.form == "adopted" and r.kind == "timer" and r.here and r.name != name]


def _adoptable(ref: str, kind: str, st: units.UnitState | None,
               *, enable: bool | None) -> None:
    """Refuse a unit services can't record truly; without `--enable` or `--disable`,
    say what the supervisor reads now."""
    if st is None or st.state in ("missing", "nobackend"):
        why = f": {st.detail}" if st is not None and st.detail else ""
        raise Refused(f"{ref} is not a unit the supervisor knows{why}", None)
    if st.state == "unknown":
        raise Refused(f"{ref} can't be read: {st.detail or 'the supervisor did not say'}",
                      None)
    if st.wrapped is not None:
        raise Refused(f"{ref} is already wrapped by {st.wrapped.module} for "
                      f"{st.wrapped.module}/{st.wrapped.name}", None)
    if kind == "triggered":
        # A static template's instance reads neither enabled nor disabled. This kind is
        # the one whose on/off the supervisor may not be able to say.
        return
    if st.enabled is None:
        raise Refused(f"{ref}: whether it is on can't be read"
                      + (f" ({st.detail})" if st.detail else "")
                      + ", so a row could not record it", None)
    if enable is None:
        raise Usage(f"{ref}: {_reads(kind, st)}; {_how(kind, st)}", None)


def _how(kind: str, st: units.UnitState) -> str:
    """How to adopt a unit, for the usage line. On Task Scheduler it names the kind the
    task is adopted as and what that means, since a task doesn't say its kind and a
    daemon is the default there."""
    if st.backend != "schtasks":
        return "adopt it with --enable to keep it on, or --disable to turn it off"
    if kind == "daemon":
        return ("adopt it as a daemon (judged by whether its process runs; --enable also "
                "starts it now) with --enable or --disable, or add --timer for a "
                "scheduled task or one whose action starts a program and exits")
    return ("adopt it as a timer (judged by its schedule and last run) with --enable to "
            "keep it on, or --disable to turn it off")


def _reads(kind: str, st: units.UnitState) -> str:
    """What the supervisor reads of a unit, in a few words."""
    if kind == "timer":
        said = "schedule armed" if st.enabled else "schedule off"
        last = verdict.last_run(st)
        if last is None:
            return f"{said}, no run known"
        return f"{said}, last run {'failed, ' if last.failed else ''}{last.text}"
    said = "starts at login" if st.enabled else "does not start at login"
    if st.state == "active":
        return f"{said}, running"
    if st.state == "inactive":
        return f"{said}, not running"
    return f"{said}, not running ({st.state}" + (f": {st.detail})" if st.detail else ")")


def _wrap_refused(row: UserRow, lines: list[str]) -> int:
    """After a wrap that did not succeed: the row is deleted. When no drop-in was left,
    the core refused it (exit 3); when one was, it is taken away again (exit 1)."""
    if row.unit in units.wraps(MODULE):
        _acted([units.unwrap(row.unit, module=MODULE)], lines)
        if row.unit in units.wraps(MODULE):
            # A drop-in that can't be taken away keeps the row, so remove can retry.
            store.write(lambda c: store.set_removing(c, row.name, by=BY))
            lines.append(f"{row.id}: its drop-in is still there")
            raise _Done(moxi.exit.ERROR, (), f"moxi services remove {row.name}")
        _forget(row.name)
        lines.append(f"{row.id} not added")
        return moxi.exit.ERROR
    _forget(row.name)
    lines.append(f"{row.id} not added")
    return moxi.exit.REFUSED


#: `enable`, for the code whose parameter of that name hides it.
_turn_on = enable


# --- approve, decline, revoke -----------------------------------------------------------

#: The refusal of `approve` and `decline` from a run that isn't the person's.
PERSON_ONLY = ("moxi services {verb} is for the operator at their own terminal, and this "
               "run is not one (an agent's session, a run with no terminal, a pipe, a "
               "unit, or a run Moxi started). Nothing was asked or written.")


#: What a press approves or declines: the id of the waiting request it showed (None when
#: none waited) and the digest it showed.
Shown = tuple[str | None, str]


def approve(ident: str, *, caller: approvals.Caller,
            ask: Callable[[Sequence[str], str], bool], by: str = BY,
            shown: Shown | None = None) -> Outcome:
    """The person's approval of a row: the block of its waiting request, or of the row
    as it is now when none waits, shown through `ask(block, question)`, and on a yes an
    approval recorded of that digest, in use when the row already reads on. Nothing is
    turned on. When the row's digest moved
    while the question stood, nothing is approved and a new request is recorded (exit
    3). Refused (exit 3), with nothing asked or written, unless `caller` is the person.
    It is recorded by the caller's way and name.

    `shown` is what a press on the services page showed: the waiting request's id, or
    None, and the digest. Unless both are still the open ones when it is read, and
    again under the core lock, nothing is approved and nothing is written (exit 3), so
    the page draws the row again."""
    return _outcome("approve")(_approve_body)(ident, caller=caller, ask=ask, by=by,
                                              declining=False, expect=shown)


def decline(ident: str, *, caller: approvals.Caller,
            ask: Callable[[Sequence[str], str], bool], by: str = BY,
            shown: Shown | None = None) -> Outcome:
    """The person's decline of a row, after the same question as `approve`: its waiting
    request and its approval end, and the decline is kept by the row's id, so the same
    turn-on of the row unchanged is refused with the decline's words. Refused (exit 3),
    with nothing asked or written, unless `caller` is the person. `shown` as
    `approve`'s."""
    return _outcome("decline")(_approve_body)(ident, caller=caller, ask=ask, by=by,
                                              declining=True, expect=shown)


def _moved(row: Row, verb: str) -> Refused:
    """A press whose request or digest is no longer the open one."""
    return Refused(f"{row.id} is not as the page showed it: its request was replaced or "
                   f"what it runs changed. Nothing is {verb}d; look at it again.", None)


def _same_as_shown(row: Row, ledger: store.Ledger, expect: Shown, verb: str) -> None:
    """Refuse unless the row's open request is the one a press showed (or none waits and
    it showed none), and the digest it approves, the request's or else the row's now,
    is the one shown."""
    waiting = ledger.waiting(row.id)
    if (waiting.id if waiting is not None else None) != expect[0]:
        raise _moved(row, verb)
    digest = (waiting.digest if waiting is not None
              else approvals.read_digest(row, decline=ledger.decline(row.id)).value)
    if digest is None or digest != expect[1]:
        raise _moved(row, verb)


def _approvable(ident: str) -> Row:
    row = resolve(ident)
    if approvals.writes(row):
        with _locked():
            if _unwritten(row) is not None:
                return row
        raise Refused(f"{row.id} has no on and off of its own and its unit is written "
                      "as declared, so there is nothing to approve or decline", None)
    if not approvals.applies(row):
        raise Refused(f"{row.id} has no on and off of its own, so there is nothing to "
                      "approve or decline", None)
    return row


def _approve_body(ident: str, *, caller: approvals.Caller, ask, by: str,
                  declining: bool, lines: list[str], expect: Shown | None = None):
    verb = "decline" if declining else "approve"
    if caller.kind != approvals.PERSON_KIND:
        raise Refused(PERSON_ONLY.format(verb=verb), None)
    name_by = caller.name or approvals.BY_PERSON
    row = _approvable(ident)
    ledger = store.read_ledger()
    waiting = ledger.waiting(row.id)
    if expect is not None:
        _same_as_shown(row, ledger, expect, verb)
    if waiting is not None:
        shown, block = waiting.digest, waiting.block.split("\n")
    else:
        now = approvals.read_digest(row, decline=ledger.decline(row.id))
        if now.value is None:
            raise Refused(f"{now.problem}; nothing is {verb}d", None)
        shown, block = now.value, list(now.block)
    if not ask(block, "Decline? [y/N] " if declining else "Approve? [y/N] "):
        lines.append(f"{row.id}: nothing {verb}d")
        return moxi.exit.REFUSED, None
    request = None
    with _locked():
        row = _approvable(ident)
        if expect is not None:
            _same_as_shown(row, store.read_ledger(), expect, verb)
        if declining:
            approvals.decline(row, shown, by=name_by)
        else:
            ledger = store.read_ledger()
            current = approvals.read_digest(row, decline=ledger.decline(row.id))
            if current.value is None:
                raise Refused(f"{current.problem}; nothing is approved", None)
            if current.value != shown:
                request = approvals.ask(row, current, asked_by=(
                    waiting.asked_by if waiting is not None else name_by))
            else:
                # A row that already reads on runs on this approval from now: in use,
                # so an off made outside moxi services ends it (approvals' rule).
                on = not approvals.writes(row) and approvals.reads_on(
                    row, state.read_one(row), flag=state.flag(row))
                approvals.record(row, shown, way=caller.way, pointer=None, by=name_by,
                                 used_by=name_by if on else None, block=block)
    name = approvals.arg(row)
    if declining:
        lines.append(f"{row.id} declined. A turn-on of it as it stands is refused until "
                     f"you approve it with: moxi services approve {name}")
        return moxi.exit.OK, None
    if request is not None:
        lines += [f"{row.id} changed while the question stood, so nothing is approved. "
                  "A new request is recorded:", "", *request.block.split("\n"), "",
                  f"Approve it with: moxi services approve {name}"]
        return moxi.exit.REFUSED, None
    if approvals.writes(row):
        lines.append(f"{row.id} approved. Its unit is not written; this writes it: "
                     f"moxi services enable {name}")
        return moxi.exit.OK, None
    lines.append(f"{row.id} approved. It is not turned on; this turns it on: "
                 f"moxi services enable {name}")
    return moxi.exit.OK, None


#: The refusal of a put-back from a caller that isn't the person.
PUT_BACK_PERSON_ONLY = ("Put it back is for the operator, from a services page opened with "
                        "the person mark. Nothing was changed.")


def put_back(ident: str, *, caller: approvals.Caller, digest: str, by: str = BY) -> Outcome:
    """The person's whole put-back of module daemon row `ident`'s switch, from the page:
    each daemon of the switch that differs from what Moxi wrote is written again as
    recorded, the whole of each file copied first (`daemons.put_back_whole`), and one
    write settles every row the switch covers (`daemons.settle_whole`). It approves
    nothing and sends no message.

    `digest` is the row's digest as the page drew it. Under the core lock the row is read
    again: another digest, no standing approval, a row that reads approved, a core that
    can't say what differs, or nothing that differs, refuses it (exit 3) with nothing
    changed, and the page draws the row again. A put-back that fails in part exits 1."""
    return _outcome("put_back")(_put_back_body)(ident, caller=caller, digest=digest, by=by)


def _put_back_body(ident: str, *, caller: approvals.Caller, digest: str, by: str,
                   lines: list[str]):
    from . import daemons

    if caller.kind != approvals.PERSON_KIND:
        raise Refused(PUT_BACK_PERSON_ONLY, None)
    with _locked():
        row = resolve(ident)
        if not (isinstance(row, ModuleRow) and row.kind == "daemon"
                and approvals.applies(row)):
            raise Refused(f"{row.id} is no module daemon with a switch, so it has nothing "
                          "to put back", None)
        standing = store.read_ledger().standing(row.id)
        now = approvals.read_digest(row)
        if now.value is None or now.value != digest:
            raise Refused(f"{row.id} is not as the page showed it. Nothing was changed; "
                          "look at it again.", None)
        if standing is None or standing.digest == now.value:
            raise Refused(f"{row.id} has no approval it changed from. Nothing was "
                          "changed.", None)
        found = daemons.offered(row)
        if not found:
            raise Refused(f"Moxi can't tell what of {row.id} differs from what it wrote, "
                          "or nothing does. Nothing was changed.", None)
        done = daemons.put_back_whole(row, found)
        daemons.settle_whole(row, [item.keep for item in done])
        lines += daemons.whole_lines(done)
        lines += daemons.after_lines(row, standing)
    failed = any(item.result is None or item.result.problem is not None for item in done)
    return (moxi.exit.ERROR if failed else moxi.exit.OK), None


def note(ident: str, pointer: str, *, by: str) -> Outcome:
    """Put `pointer`, where a record of the operator's yes is, beside row `ident`, as
    `by` wrote it. It approves nothing."""
    return _outcome("note")(_note_body)(ident, pointer, by=by)


def _note_body(ident: str, pointer: str, *, by: str, lines: list[str]):
    text = str(pointer).strip()
    if not text or "\n" in text or "\r" in text:
        raise Usage("--approval takes a pointer on one line, such as comms:<id>", None)
    with _locked():
        # Read under the lock a removal marks under: a row being removed takes no note.
        row = resolve(ident)
        if isinstance(row, UserRow) and row.removing:
            raise Refused(f"{row.id}: remove not finished",
                          f"moxi services remove {row.name}")
        store.write(lambda c: store.set_note(c, row.id, text, by=by))
    lines.append(f"{row.id}: noted {approvals.escape(text)}; it approves nothing")
    return moxi.exit.OK, None


def revoke(ident: str, *, by: str = BY) -> Outcome:
    """End a row's approval and its waiting request, for any caller. The row stays on or
    off as it is, and the outcome says which, naming `disable`."""
    return _outcome("revoke")(_revoke_body)(ident, by=by)


def _revoke_body(ident: str, *, by: str, lines: list[str]):
    row = _approvable(ident)
    ledger = store.read_ledger()
    had = any(ledger.standing(i) is not None for i in approvals.covered(row)) or \
        ledger.waiting(row.id) is not None
    name = approvals.arg(row)
    if not had:
        lines.append(f"{row.id} has no approval and no waiting request; nothing to revoke")
        return moxi.exit.OK, None
    with _locked():
        approved, asked = approvals.revoke(_approvable(ident))
    done = [what for what, was in (("its approval", approved),
                                   ("its waiting request", asked)) if was]
    lines.append(f"{row.id}: {' and '.join(done)} ended")
    on = state.flag(row)
    if on is True:
        lines.append(f"{row.id} is still on, as it was; turn it off with: "
                     f"moxi services disable {name}")
    elif on is False:
        lines.append(f"{row.id} is off, as it was")
    else:
        lines.append(f"whether {row.id} is on can't be read; it is left as it was, and "
                     f"moxi services disable {name} turns it off")
    return moxi.exit.OK, None


# --- remove -----------------------------------------------------------------------------

def remove(ident: str, *, by: str = BY,
           caller: approvals.Caller | None = None) -> Outcome:
    """Remove a user row: a written row's unit, then the row; an adopted row with its unit
    left as it was (a Linux timer unwrapped, and disabled first when its key was off,
    since without the gate it would run). A module row is refused: it goes with its
    module. A user row stored under the name of one of services' own units, which every
    other act and read leaves hidden, is removed here. `caller` is who it is for: a
    removal by a run that isn't the person's of a row the operator approved tells
    them (None: no one is told)."""
    before = getattr(_remover, "caller", None)
    _remover.caller = caller
    try:
        return _outcome("remove")(_remove_body)(ident, by=by)
    finally:
        _remover.caller = before


def _remove_body(ident: str, *, by: str, lines: list[str]):
    # A stored row under the name of one of services' own units is reached only here.
    module, name = rows.parse_id(ident)
    row = store.get(name) if rows.is_user(module) else None
    if row is None:
        row = resolve(ident)
    if isinstance(row, ModuleRow):
        _refuse_watch(row, "remove")
        raise Refused(f"{row.id} comes with its module", f"moxi uninstall {row.module}")
    with _claim(row):
        # 1. The mark, under the core lock: from here `api.service` gives None for the
        # row, every other act refuses it, and no row of its name can be added. `row` is
        # the row as marked, read under that lock: its `created` names it to the end.
        row, marked_now = _mark_removing(row, by)
        # 2. Each removal listener, with no lock held.
        failed, left = _call_listeners(row, earlier=not marked_now)
        if failed or left:
            return _take_back(row, failed, left=left, marked_now=marked_now, by=by,
                              lines=lines)
        # 3. The unit and the row, under the core lock, held to the row's end.
        with _locked():
            _same_row(row)
            if row.form == "written":
                with leaving(row):
                    return _remove_written(row, by, lines)
            if state.is_wrapped(row):
                return _remove_wrapped(row, by, lines)
            _forget(row.name, created=row.created)
        lines.append(f"{row.id} removed; {row.unit} is left as it is")
        return moxi.exit.OK, None


@contextmanager
def _claim(row: UserRow) -> Iterator[None]:
    """This run's claim on removing `row`'s name, held from before the mark to the end:
    a second removal of the same row while one runs is refused, so neither ever acts on
    the other's row or on a row of that name added after. The claim is a lock file of
    services' own that only a removal of that name ever tries, and never waits for; the
    system lets it go when the process ends, however it ends, so a removal that died
    leaves its mark and no claim, and `remove` again goes on."""
    where = moxi.paths.Layout(MODULE).state_dir() / "removing"
    where.mkdir(parents=True, exist_ok=True)
    stack = ExitStack()
    try:
        stack.enter_context(moxi.files.lock(where / f"{row.name}.lock", timeout_s=0))
    except (moxi.files.LockTimeout, RuntimeError) as exc:
        # RuntimeError: another thread of this process holds it.
        holder = getattr(exc, "holder", None)
        who = f" (pid {holder})" if holder else ""
        raise Refused(f"{row.id}: another removal of it is running{who}; this one is "
                      "refused, so that it never acts on a service of this name added "
                      "after", f"moxi services remove {row.name} once that one has "
                      "ended") from None
    with stack:
        yield


def _mark_removing(row: UserRow, by: str) -> tuple[UserRow, bool]:
    """Mark `row` as being removed, under the core lock: the row as marked, and True
    when this run set the mark, False when an earlier run left it. Only the row this
    removal resolved, told by its `created`: a row added again under its name meanwhile
    is refused, with nothing marked and no listener called."""
    with _locked():
        now = store.get(row.name)
        if now is None:
            raise Refused(f"no service is named {row.name}",
                          "`moxi services list` shows every row's id")
        if now.created != row.created:
            raise Refused(f"{row.id} was added again meanwhile, so this removal is "
                          "refused and nothing is marked; `moxi services remove "
                          f"{row.name}` removes the one there now",
                          f"moxi services remove {row.name}")
        if now.removing:
            return now, False
        return store.write(lambda c: store.set_removing(c, row.name, by=by)), True


def _same_row(row: UserRow) -> UserRow:
    """`row` as the store holds it now, still marked and with the same `created`;
    `Refused` (exit 3) when it isn't. The caller holds the core lock."""
    now = store.get(row.name)
    if now is None or now.created != row.created or not now.removing:
        raise Refused(f"{row.id} is no longer the service this removal marked; it is "
                      "left alone", f"moxi services remove {row.name}")
    return now


def _tag(row: UserRow) -> str:
    """What every process of a listener's call for `row` carries, as
    `moxi.proc.RUN_TAG_ENV`."""
    return f"moxi-services-removal:{row.name}:{row.created}"  # noqa: MX7 -- a machine tag, never shown


def _call_listeners(row: UserRow, *, earlier: bool,
                    ) -> tuple[list[tuple[str, str | None]], tuple[int, ...]]:
    """Call every entry of `api.REMOVALS` with `row`'s id, in name order, with no lock
    held, each in a child process of its own (`removals.call`), each even after one
    failed. A `(reason, fix)` for each one that refused, couldn't be loaded, didn't end
    in time or couldn't be listed; and the pids of what of a call still runs, while which
    the mark stays. After an `earlier` run's mark, nothing is called while something of
    its calls still runs."""
    from . import removals

    tag = _tag(row)
    if earlier:
        left = removals.running(tag)
        if left:
            return [("a removal listener's call from an earlier run still runs "
                     f"(pid {', '.join(map(str, left))})", None)], left
    found = removals.listing()
    failed: list[tuple[str, str | None]] = []
    if found.problem is not None:
        failed.append((f"the list of removal listeners can't be read whole: "
                       f"{found.problem}",
                       "install the package whose metadata can't be read again, or "
                       "uninstall it"))
    left: tuple[int, ...] = ()
    for entry in found.entries:
        answer = removals.call(entry, row.id, tag=tag)
        left += answer.left
        if answer.ok:
            continue
        fix = answer.fix
        if answer.broken:
            fix = (f"install {entry.module} again (moxi install {entry.module}), or "
                   f"uninstall it first: moxi uninstall {entry.module}")
        elif fix is None and answer.left:
            fix = f"moxi services remove {row.name} once it has ended"
        failed.append((answer.reason or f"{entry.name} refused", fix))
    return failed, tuple(sorted(set(left)))


def _take_back(row: UserRow, failed: list[tuple[str, str | None]], *,
               left: tuple[int, ...], marked_now: bool, by: str, lines: list[str]):
    """After a listener refused: the mark this run set comes off, under the core lock,
    when nothing of a listener's call still runs; a mark an earlier run left stays. The
    unit stayed declared while the row was marked, so an install meanwhile left it; one
    missing now is said. A refusal (exit 3) with each listener's reason, and the first
    fix one gave as its fix."""
    fix = next((f for _, f in failed if f), None)
    for reason, own_fix in failed:
        lines.append(f"{row.id} is not removed: {reason}"
                     + (f"; {own_fix}" if own_fix and own_fix != fix else ""))
    if left:
        lines.append(f"{row.id}: the removal is not finished, since something of a "
                     f"listener's call still runs (pid {', '.join(map(str, left))}); it "
                     f"stays marked, and `moxi services remove {row.name}` goes on once "
                     "that has ended")
        return moxi.exit.REFUSED, fix or f"moxi services remove {row.name}"
    if not marked_now:
        lines.append(f"{row.id}: remove not finished, from an earlier run; it stays "
                     "marked")
        return moxi.exit.REFUSED, fix
    with _locked():
        now = _same_row(row)
        store.write(lambda c: store.set_removing(c, row.name, removing=False, by=by))
        missing = now.form == "written" and _no_unit_here(now) is None and \
            _unit_missing(now)
    if missing:
        lines.append(f"{row.id} is kept, but its unit is not there; "
                     "`moxi install services` writes it again")
        return moxi.exit.REFUSED, fix
    lines.append(f"{row.id} is left as it was")
    return moxi.exit.REFUSED, fix


def _unit_missing(row: UserRow) -> bool:
    """Whether the supervisor reads written row `row`'s unit as missing."""
    try:
        st = state.read_one(row)
    except Exception:  # noqa: BLE001 - a read that fails says nothing is missing
        return False
    return st is not None and st.state == "missing"


def _remove_written(row: UserRow, by: str, lines: list[str]):
    """A written row's unit, then the row. The caller holds the core lock and has left
    the row out of services' declarations."""
    why = _no_unit_here(row)
    if why is not None:
        _forget(row.name, created=row.created)
        lines.append(f"{row.id} removed: {why}")
        return moxi.exit.OK, None
    try:
        changes = units.plan(MODULE, only=[row.name])
    except Exception as exc:  # noqa: BLE001 - the row stays, marked, for a retry
        lines.append(f"{row.id}: the core could not plan its removal: {exc}")
        return moxi.exit.ERROR, f"moxi services remove {row.name}"
    mine = [c for c in changes if c.name == row.name]
    if any(c.action == "refuse" and c.cause == "editable" for c in mine):
        _forget(row.name, created=row.created)
        lines.append(f"{row.id} removed: this is an editable install, where no unit "
                     "is written")
        return moxi.exit.OK, None
    _applied(units.apply(changes, say=_quiet), lines)
    st = state.read_one(row)
    if st is None or st.state == "missing":
        _forget(row.name, created=row.created)
        lines.append(f"{row.id} removed")
        return moxi.exit.OK, None
    detail = f" ({st.detail})" if st.detail else ""
    lines.append(f"{row.id}: its unit is still there, {st.state}{detail}; the row stays "
                 "until it goes")
    return moxi.exit.ERROR, f"moxi services remove {row.name}"


def _no_unit_here(row: UserRow) -> str | None:
    """Why a row can have no unit here, or None."""
    kind = rows.own_units().get(row.name)
    if kind is not None:
        # The unit of that name is services' own, never this row's: it is left alone.
        return f"its name is services' own {kind}'s, whose unit is left as it is"
    if not row.here:
        return (f"it was added on {row.platform}; a unit left there is removed by the "
                "next install there")
    if units.backend() is None:
        return "there is no supervisor on this system, so it has no unit here"
    return None


def _remove_wrapped(row: UserRow, by: str, lines: list[str]):
    """An adopted Linux timer: its key off means its schedule is disabled first, since
    without the gate it would run; then the drop-in goes, then the key, then the row.
    Once the drop-in is gone the schedule is as it was before the adoption, and is left
    alone: a run stopped after the drop-in went, its key gone or not, decides nothing
    again. The caller holds the core lock."""
    if not row.here or units.backend() != "systemd":
        # No systemd here to reload a drop-in. With its key gone, the gate holds the
        # timer's runs off wherever the drop-in is left.
        moxi.config.unset(MODULE, state.key(row.name), by=by)
        _forget(row.name, created=row.created)
        where = row.platform if not row.here else "this system, which has no systemd"
        lines.append(f"{row.id} removed; its drop-in on {row.unit} stays on {where}, and "
                     f"with its key gone the gate holds its runs off there")
        return moxi.exit.OK, None
    retry = f"moxi services remove {row.name}"
    if row.unit in units.wraps(MODULE):
        # The row is marked: a config file that can't be read or written is
        # a failure of the act (exit 1), and remove again retries.
        try:
            key_on = state.key_on(row.name)
        except moxi.config.ConfigError as exc:
            lines.append(str(exc))
            return moxi.exit.ERROR, retry
        if not key_on:
            st = state.read_one(row)
            if st is not None and st.state == "missing":
                # Gone from the supervisor: nothing can run, so there is no schedule to
                # disable, and only the drop-in is left to take away.
                lines.append(f"{row.unit} is gone from the supervisor, so there is no "
                             "schedule to disable")
            else:
                acted = units.disable(MODULE, [row.unit], foreign=True,
                                      kinds=_kinds(row))
                lines.append(f"{row.unit}: its key was off, so its schedule is disabled "
                             "first; without the gate it would run")
                if not _acted(acted, lines):
                    return moxi.exit.ERROR, retry
        _acted([units.unwrap(row.unit, module=MODULE)], lines)
        if row.unit in units.wraps(MODULE):
            lines.append(f"{row.id}: its drop-in on {row.unit} is still there; the row "
                         "stays until it goes")
            return moxi.exit.ERROR, retry
    try:
        moxi.config.unset(MODULE, state.key(row.name), by=by)
    except moxi.config.ConfigError as exc:
        lines.append(str(exc))
        return moxi.exit.ERROR, retry
    _forget(row.name, created=row.created)
    lines.append(f"{row.id} removed; {row.unit} runs as it did before it was adopted")
    return moxi.exit.OK, None



# --- pause, resume ----------------------------------------------------------------------

#: The shortest and longest timed pause, and the length of one that names none, in
#: seconds.
PAUSE_MIN_S, PAUSE_MAX_S, PAUSE_DEFAULT_S = 60.0, 86400.0, 3600.0
#: Who the operator's pause entries are made by.
BY_OPERATOR = {"name": "the operator", "operator": "yes"}
#: Why a timer whose runs no gate of Moxi's reads can't be paused.
NO_GATE = "its runs don't go through Moxi's gate, so a pause can't hold them"
#: The ends of the variables the core's harness rows name that hold a session's id.
_SESSION_MARKS = ("SESSION_ID", "THREAD_ID")


def pause_seconds(text: str) -> float:
    """`--for`'s length in seconds: `<n>m` or `<n>h`, from `1m` to `24h`. Raises `Usage`
    (exit 2) for anything else."""
    import re

    found = re.fullmatch(r"\s*(\d+)\s*([mh])\s*", text or "")
    seconds = (int(found.group(1)) * (60 if found.group(2) == "m" else 3600)
               if found else None)
    if seconds is None or not PAUSE_MIN_S <= seconds <= PAUSE_MAX_S:
        raise Usage(f"--for {text!r}: give minutes or hours from 1m to 24h (30m, 4h)",
                    None)
    return float(seconds)


def session_id(harness: str | None = None, env=None) -> str:
    """The calling agent's session id: Claude Code's variable (`prompt_approval.
    SESSION_ID_ENV`), else the first one set of the variables the core's harness rows
    (`moxi.harnesses.built_in`) name for a session's or a thread's id, `harness`'s own
    first. Empty when none is set."""
    from moxi import harnesses

    from .prompt_approval import SESSION_ID_ENV

    env = os.environ if env is None else env
    names = [SESSION_ID_ENV]
    try:
        known = harnesses.built_in()
    except Exception:  # noqa: BLE001 - rows that won't load name no variable
        known = {}
    for name in sorted(known, key=lambda n: n != harness):
        names += [mark for mark in known[name].tool_marks if mark.endswith(_SESSION_MARKS)]
    return next((env[name] for name in names if env.get(name)), "")


def maker(*, is_person: bool | None = None) -> dict[str, str]:
    """Who a pause entry is made by: `BY_OPERATOR` for the person (`approvals.
    is_person`), else `name` (as `approvals.asker` names the caller), with `comms` when
    that is the run's comms name, `harness` the agent test's harness and `session` the
    session id (`session_id`) where each is known. A caller with no comms name and no
    harness is named by its session id."""
    import moxi.terminal

    if approvals.is_person() if is_person is None else is_person:
        return dict(BY_OPERATOR)
    name, kind = approvals.asker()
    try:
        harness = moxi.terminal.agent()
    except Exception:  # noqa: BLE001 - an agent test that fails names no harness
        harness = None
    harness = harness if isinstance(harness, str) else ""
    by = {"name": name}
    if kind == store.ASKER_COMMS:
        by["comms"] = name
    if harness:
        by["harness"] = harness
    session = session_id(harness or None)
    if session:
        by["session"] = session
        if kind == store.ASKER_NONE:
            # The name every reader shows: a caller known only by its session.
            by["name"] = f"session {session}"
    return by


def is_same_maker(made: dict, me: dict) -> bool:
    """Whether an entry made by `made` is the caller `me`'s own: the operator's is the
    operator's alone; a caller with a comms name or a session id owns an entry with the
    same comms name or the same session id; a caller with neither owns one with neither
    and the same harness (or none)."""
    if made.get("operator") or me.get("operator"):
        return bool(made.get("operator")) and bool(me.get("operator"))
    comms, session = me.get("comms", ""), me.get("session", "")
    if comms or session:
        return bool((comms and made.get("comms") == comms)
                    or (session and made.get("session") == session))
    return (not made.get("comms") and not made.get("session")
            and made.get("harness", "") == me.get("harness", ""))


def pause_record(row: Row) -> tuple[str, str]:
    """The `(module, name)` a timer's gate records its runs and reads its pause under:
    a module row's own, `services/<name>` for a written or wrapped one."""
    return (row.module, row.name) if isinstance(row, ModuleRow) else (MODULE, row.name)


def _who(by: dict) -> str:
    return by.get("name") or "nobody named"


def _unreadable(ident: str, arg: str, exc: units.PauseUnreadable) -> Refused:
    return Refused(f"{ident}: its pause record {exc.path} can't be read ({exc.text})",
                   f"the operator runs `moxi services resume {arg}` at their own terminal, "
                   "which empties it")


def _pausable(ident: str, *, person: bool) -> tuple[Row, bool]:
    """The row `ident` names and whether it reads off, when this caller may pause it
    (the README's table); else `Refused` (exit 3)."""
    from . import watch

    row = resolve(ident)
    arg = approvals.arg(row)
    if watch.is_watch(row):
        raise Refused(f"{row.id} is the approval watch, which tells of a pause that ran "
                      "out, so it can't be paused", None)
    if row.kind == "daemon":
        raise Refused(f"{row.id} is a daemon, and a pause holds a timer's runs only",
                      f"moxi services restart {arg}")
    if row.kind != "timer":
        raise Refused(f"{row.id} runs when another unit's run ends, and a pause holds a "
                      "timer's runs only", None)
    _refuse_unless_actable(row)
    if not state.keeps_runs(row):
        raise Refused(f"{row.id}: {NO_GATE}", None)
    if isinstance(row, UserRow) and row.form == "adopted":
        wrap = state.read_one(row)
        if wrap is None or wrap.wrapped is None:
            raise Refused(f"{row.id}: its wrap is gone, so {NO_GATE}", None)
    try:
        units.pauses(*pause_record(row))
    except units.PauseUnreadable as exc:
        raise _unreadable(row.id, arg, exc) from None
    flag = state.flag(row)
    if person:
        return row, flag is False
    if isinstance(row, ModuleRow) and row.switch is None:
        return row, False
    st = state.read_one(row)
    if not approvals.reads_on(row, st, flag=flag):
        if flag is None:
            raise Refused(f"{row.id}: whether it is on can't be read, so an agent can't "
                          "pause it", f"moxi services show {arg}")
        return row, True
    found = approvals.state_of(row, store.read_ledger(), flag=flag, st=st,
                               digest=lambda: approvals.read_digest(row))
    if found is not None and found.state in (approvals.APPROVED, approvals.NOT_KNOWN):
        return row, False
    why = ("changed since the operator approved it"
           if found is not None and found.state == approvals.CHANGED
           else "on and not approved by the operator")
    raise Refused(f"{row.id} is {why}, so an agent can't pause it",
                  f"moxi services enable {arg} asks the operator to approve it; or leave "
                  "it running")


def _owe_ran_out(ident: str, row: Row | None, entries, at: float) -> None:
    """Record, owed, one message for each of `entries` that ran out by `at` and isn't
    the operator's own, before it is removed; none while the timer reads off, or has no
    row any more, since it doesn't run again."""
    out = [e for e in entries if units.has_run_out(e, at) and not e["by"].get("operator")]
    if not out or row is None or state.flag(row) is False:
        return
    from . import told

    def change(conn):
        for entry in out:
            subject, text = told.pause_ran_out(ident, who=_who(entry["by"]),
                                               made=entry["at"], until=entry["until"],
                                               why=entry["why"])
            told.owe(conn, subject, text, [ident])
    store.write(change)


def pause(idents: Sequence[str], *, for_s: float | None = None,
          keep: str | None = None) -> list[Outcome]:
    """Pause each timer `idents` names: its gate skips its runs until the pause ends
    (`for_s` seconds from now, an hour when None), or with `keep` (why) until it is
    ended by `resume --kept`. Every id is checked first, and none is paused if one is
    refused. The caller's own earlier timed entry is moved, never another maker's; `keep`
    puts the caller's kept entry in place of both of its own."""
    person = approvals.is_person()
    me = maker(is_person=person)
    checked, refused = [], []
    for ident in idents:
        try:
            checked.append(_pausable(ident, person=person))
        except ServicesError as exc:
            refused.append(Outcome(_ident(ident), "pause", exc.exit_code, (exc.reason,),
                                   exc.fix))
    if refused:
        return [*refused, Outcome(", ".join(_ident(i) for i in idents), "pause",
                                  moxi.exit.REFUSED, ("nothing was paused",))]
    until = None if keep is not None else time.time() + (for_s or PAUSE_DEFAULT_S)
    why = keep if keep is not None else (
        f"a pause of {moxi.times.duration(for_s or PAUSE_DEFAULT_S)}")
    out, done = [], []
    try:
        with _locked():
            store.write(lambda conn: None)  # the watch's record, for the watch to keep
            for row, off in checked:
                lines = _pause_one(row, off=off, me=me, until=until, why=why,
                                   is_kept=keep is not None, done=done)
                out.append(Outcome(row.id, "pause", moxi.exit.OK, tuple(lines)))
    except (units.PauseUnreadable, ServicesError, OSError) as exc:
        reason = getattr(exc, "reason", None) or str(exc)
        code = getattr(exc, "exit_code", moxi.exit.ERROR)
        if code == moxi.exit.REFUSED:
            code = moxi.exit.ERROR
        left = ("; paused already: " + ", ".join(done)) if done else "; none was paused"
        out.append(Outcome(", ".join(r.id for r, _ in checked), "pause", code,
                           (f"the pause wasn't finished: {reason}{left}",),
                           "moxi services resume ID ends each one paused, or its time does"
                           if done else None))
    return out


def _pause_one(row: Row, *, off: bool, me: dict, until: float | None, why: str,
               is_kept: bool, done: list[str]) -> list[str]:
    """Write one timer's entry under the core lock, telling first of each of the
    caller's own entries it replaces that ran out. Its id joins the list of timers
    paused once the entry stands, before anything after it can fail."""
    from . import told

    module, name = pause_record(row)
    arg = approvals.arg(row)

    def replaces(entry: dict) -> bool:
        return is_same_maker(entry["by"], me) and (is_kept or entry["until"] is not None)
    now = time.time()
    _owe_ran_out(row.id, row, [e for e in units.pauses(module, name) if replaces(e)], now)
    units.put_pause(module, name, until=until, by=me, why=why, replacing=replaces)
    done.append(row.id)
    if until is None:
        lines = [f"{row.id} kept off: {why}; `moxi services resume --kept {arg}` ends it"]
        if not me.get("operator"):
            subject, text = told.pause_kept(row.id, who=_who(me), why=why)
            store.write(lambda conn: told.owe(conn, subject, text, [row.id]))
    else:
        lines = [f"{row.id} paused until {moxi.times.near(until)}: its runs are skipped "
                 f"until then, or until `moxi services resume {arg}`"]
    if off:
        lines.append(f"{row.id} is off, so it doesn't run anyway; it stays off afterwards")
    return lines


def resume(idents: Sequence[str], *, kept: bool = False) -> list[Outcome]:
    """End the caller's own timed pause of each timer `idents` names; with `kept` also
    every agent's kept one. The operator's ends every entry, and empties a record that
    can't be read. Each outcome names the entries that still stand."""
    person = approvals.is_person()
    me = maker(is_person=person)
    return [_outcome("resume")(_resume_body)(ident, person=person, me=me, kept=kept)
            for ident in idents]


def _resume_target(ident: str) -> tuple[Row | None, str, str, str]:
    """The row (None when it is gone and its record holds an entry), its pause record's
    module and name, and its id."""
    try:
        row = resolve(ident)
    except Refused:
        module, name = rows.parse_id(ident)
        try:
            found = units.pauses(module, name)
        except units.PauseUnreadable:
            found = [None]
        except ValueError:
            found = []
        if not found:
            raise
        return None, module, name, f"{module}/{name}"
    module, name = pause_record(row)
    return row, module, name, row.id


def _resume_body(ident: str, *, person: bool, me: dict, kept: bool, lines: list[str]):
    row, module, name, ident = _resume_target(ident)
    arg = approvals.arg(row) if row is not None else ident

    def ends(entry: dict) -> bool:
        if person:
            return True
        if entry["until"] is None:
            return kept and not entry["by"].get("operator")
        return is_same_maker(entry["by"], me)
    with _locked():
        try:
            entries = units.pauses(module, name)
        except units.PauseUnreadable as exc:
            if not person:
                raise _unreadable(ident, arg, exc) from None
            units.end_all_pauses(module, name, force=True)
            lines.append(f"{ident}: its pause record {exc.path} couldn't be read, and is "
                         "emptied now; its runs go on at their next time")
            return moxi.exit.OK, None
        now = time.time()
        _owe_ran_out(ident, row, [e for e in entries if ends(e)], now)
        removed = units.end_pauses(module, name, ends)
        left = units.pauses(module, name)
    standing = [e for e in left if not units.has_run_out(e, now)]
    ran_out = [e for e in removed if units.has_run_out(e, now)]
    for entry in ran_out:
        if is_same_maker(entry["by"], me):
            lines.append(f"{ident}: your pause had run out at "
                         f"{moxi.times.near(entry['until'])}"
                         + ("" if standing else ", so its runs have gone on since then"))
    if removed and not standing:
        if len(ran_out) < len(removed) or not lines:
            lines.append(f"{ident}: the pause is ended; its runs go on at their next time")
        return moxi.exit.OK, None
    if not standing:
        lines.append(f"{ident} is not paused")
        return moxi.exit.OK, None
    if removed:
        lines.append(f"{ident}: your pause is ended, and others still hold its runs:")
    else:
        lines.append(f"{ident}: you have no pause of it to end, and others still hold "
                     "its runs:")
    for entry in standing:
        held = ("kept, with no end" if entry["until"] is None
                else f"until {moxi.times.near(entry['until'])}")
        lines.append(f"  {_who(entry['by'])}, {held}: {entry['why'] or 'no reason given'}")
    if removed:
        return moxi.exit.OK, None
    return moxi.exit.REFUSED, "its runs go on once these end"


def end_run_out(lines: list[str]) -> None:
    """Tell of every pause entry that ran out, then remove it, under the core lock: one
    owed message for each agent's entry of a timer that doesn't read off, recorded before
    the entry goes, so a kill between the two tells it twice and never not at all."""
    now = time.time()
    if not any(record.entries and any(units.has_run_out(e, now) for e in record.entries)
               for record in units.pause_records()):
        return
    with _locked():
        for record in units.pause_records():
            out = [e for e in record.entries or () if units.has_run_out(e, now)]
            if not out:
                continue
            try:
                row = resolve(f"{record.module}/{record.name}")
            except ServicesError:
                row = None
            ident = row.id if row is not None else f"{record.module}/{record.name}"
            try:
                _owe_ran_out(ident, row, out, now)
                units.end_pauses(record.module, record.name, lambda e, out=out: e in out)
            except units.PauseUnreadable as exc:
                lines.append(f"{ident}: its pause record can't be read: {exc.text}")


def paused_words(row: Row) -> tuple[str, str] | None:
    """`(text, fix)` for a timer whose pause stands or whose record can't be read, else
    None."""
    if row.kind != "timer" or not state.keeps_runs(row):
        return None
    found = units.pause_of(*pause_record(row))
    if found is None:
        return None
    arg = approvals.arg(row)
    if found.level == "fail":
        return (f"{found.text} ({found.file})",
                f"the operator runs `moxi services resume {arg}` at their own terminal, "
                "which empties it")
    kept = any(e["until"] is None for e in found.entries)
    return found.text, f"moxi services resume {'--kept ' if kept else ''}{arg}"


__all__ = [
    "BY", "LOCK_TIMEOUT", "Outcome", "PERSON_ONLY", "resolve", "start", "stop", "restart",
    "enable", "disable", "add_written", "add_adopted", "remove", "between_acts",
    "approve", "decline", "revoke", "settle_seen",
    # keep-sorted start
    "BY_CHANGE",
    "BY_OPERATOR",
    "NO_GATE",
    "PAUSE_DEFAULT_S",
    "PAUSE_MAX_S",
    "PAUSE_MIN_S",
    "PUT_BACK_PERSON_ONLY",
    "TURNED_OFF",
    "end_run_out",
    "finish_marks",
    "is_same_maker",
    "maker",
    "note",
    "pause",
    "pause_record",
    "pause_seconds",
    "paused_words",
    "put_back",
    "resume",
    "session_id",
    # keep-sorted end
]
