"""The writer: a module's daemons and timers as units of this system's supervisor.

A module declares `DAEMONS` and `TIMERS` in its announcement, and may name `UNITS_FROM`, a
target that returns more at run time. The core writes them as systemd user units, launchd
agents or Task Scheduler tasks, marks every file it writes as its own, and never touches a
file it did not mark unless told to move it aside (`replace=True`).

    backend()                      the supervisor here: "systemd", "launchd", "schtasks", None
    home_tag()                     the tag in this home's unit names (None: the default home)
    unit_env(module)               the variables the module's units are written with
    recorded_path()                the PATH units are written with, from the terminal record
    path_source()                  who gives this home's units their PATH (None: Moxi writes it,
                                   from recorded_path)
    search_path(module, name, kind="daemon")
                                   the PATH a written unit starts with (`SearchPath`)
    ids(module, name, kind="daemon")
                                   the supervisor's ids for one unit, with this home's tag
    declarations(module)           the module's merged declarations (`Declarations`)
    plan(module, only=None)        what writing them would change (`UnitChange` per unit)
    apply(changes, replace=False, restart=False)   carry a plan out (`Applied` per change)
    register_task(key, command, at=, mark=, cwd=, limit_minutes=, enabled=True)
                                   one command's timer task on Windows, `\\<key>-<SID>`,
                                   for a timer no module declares (`Registered`)
    remove_task(key, mark=, on_owned=None)   end and delete that task when its mark is `mark`
    remove(module)                 remove every unit the module's mark is on (uninstall)
    start|stop|restart|enable|disable(module, names, foreign=False, kinds=None)
                                   act on named units now (`Acted` per name)
    stop(module, names, stopped=[]) and resume(record)
                                   stop what runs, with a record, and start exactly that
    status(modules, foreign=(), kinds=None)
                                   what the supervisor says (`UnitState` per unit)
    armed_timers()                 the user's timers that are armed now (`ArmedTimers`)
    definition(ref)                what runs and when for one unit, as its supervisor
                                   holds it (`Definition`)
    schedule(ref)                  when a timer runs, as its supervisor holds it, with
                                   what is switched off left out (`TimerSchedule`)
    log_lines(module, name, count=)
                                   the newest whole lines of a unit's log, a foreign
                                   one's with module None (`LogLines`)
    written(module, name)          the last complete unit write (`Written`)
    program(ref)                   the program and arguments the unit starts (`Program`)
    differs(module, name)          what differs between the unit and its last write
                                   (`Difference`)
    put_back(module, name, keep=, whole=False)
                                   copy first, then restore the recorded program, or
                                   with `whole` what `differs` names (`PutBack`)
    read_env_line(line), plist_json(value)
                                   a recorded systemd `Environment=` line's name and value,
                                   and a launchd plist value in `definition`'s form
    hold(ref) and release(ref)     keep a foreign daemon's next start from using a change,
                                   without stopping its running process
    starts(found)                  what starts each socket daemon now: login or connection
    switched_timers(module, key)   the timers a setting is the switch of
    write_fix(module, replace=, shared=)
                                   the command that writes the module's units alone
    last_runs(module, timer, n=1)  the gate's newest run lines of a timer
    run_unit(env=None)             which unit's run the asking process is in, or None
    RUN_UNIT_ENV                   the name of the gate's run mark in its command's environment
    wrap(ref, module=, key=, name=) and unwrap(ref, module=)
                                   a foreign systemd timer's runs behind a switch
    wraps(module)                  the module's wraps, read back
    put_pause(module, name, until=, by=, why=, replacing=None),
    end_pauses(module, name, match), end_all_pauses(module, name, force=False)
                                   add or end a timer's pause entries, giving back
                                   each one removed (`moxi.units._pause`)
    pauses(module, name), pause_records(), pause_of(module, name), has_run_out(entry)
                                   read them, removing none
    is_listener(sock)              whether a socket the supervisor passed is listening
    has_session()                  whether the user's desktop session runs here (launchd)
    start_in_session(name, argv, env=, cwd=, output=)
                                   one job run once in that session (`SessionJob`)

`plan`, `armed_timers`, `definition`, `schedule`, `log_lines`, `program`, `differs`, `written`,
`last_runs`, `wraps` and the pause calls change no unit and take no core lock; a pause write takes only its record's
own lock. `status` changes no unit; it takes the core lock only when
that lock is free, to drop a hold entry that was never placed. `apply`, `remove`,
`put_back`, the acts, `resume`, `hold`, `release`, `wrap` and `unwrap` take the core lock
with `nested=True`, so a module or services may call them alone and the settle step calls
them under its install. To plan and apply as one step outside an install, hold
`moxi.files.lock(moxi.paths.core_lock(), nested=True)` around both, so a plan is never
applied after an install changed the files.

What `plan` decides for a unit (`UnitChange.action`, with `cause` for the last three):

    add       no file yet
    change    a file with this unit's mark whose text differs
    keep      a file with this unit's mark and the same text
    remove    a marked file the module no longer declares, or a daemon switched off
              (cause `switch`); never when `UNITS_FROM` failed
    refuse    editable (a development install), locator (this shell sets one of the
              module's own locators), foreign (an unmarked file is in the way), command
              (no such script), switch, socket (also: one of its addresses is held, or
              named by a socket file, by what isn't this home's own daemon), declaration
    skip      nobackend, platform, switch (a daemon switched off with no unit),
              declaration (`UNITS_FROM` failed: the units it named are left as they are)

Unit names belong to one Moxi home. The default home (no `MOXI_HOME`) names a unit
`moxi-<module>-<name>` (systemd), `moxi.<module>.<name>` (launchd) or
`\\Moxi\\<module>-<name>` (Task Scheduler); a home given by `MOXI_HOME` puts its tag,
`home_tag()`, after `moxi`, and its units run with that `MOXI_HOME`. A home reads as its
own only the names it gives itself, so an untagged unit is the default home's and a tagged
home never names one to stop or remove. Nothing outside this package builds a unit name.

A timer behind a switch whose declaration changed is written only by `moxi install`,
which resets the switch first, or by `moxi install <module> --units-only`, which writes a
timer that will run only when the person at the keyboard says yes; any other `apply`
leaves it as it is with one line (see `moxi.units._apply`).
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from ..config import switch_problem
from ..run import RUN_UNIT_ENV, run_unit
from . import _apply, _backend
from ._act import _marked_unit, disable, enable, foreign_unit, restart, resume, start, stop
from ._apply import apply, apply_held, core_lock, remove
from ._backend import Backend, backend
from ._declare import UNITS_FROM_SECONDS, declarations, digest
from ._home import unit_env, home_tag
from ._hold import hold, release
from ._listener import is_listener
from ._logs import LOG_LINES_MAX
from ._path import NOT_INSTALLED, NO_SUPERVISOR, recorded_path
from ._pause import (PauseRecord, PauseUnreadable, end_all_pauses, end_pauses, has_run_out,
                     pause_of, pause_records, pauses, put_pause)
from ._fence import TASK_REFS_ENV, FenceError
from ._plan import plan
from ._status import last_runs, status
from ._task import Registered, register_task, remove_task
from ._types import (
    TASK_STATUS_CODES, Acted, Applied, ArmedTimers, DeclarationError, Declarations,
    Definition, DiffFile, Difference, LoadTry, LogLine, LogLines, Stopped, UnitChange, PathSource, Pause,
    Program, PutBack, SearchPath, TakenPath, TimerSchedule, UnitState, Wrapped, Written)
from ._session import (SessionJob, SessionStartFailed, SessionUnavailable, has_session,
                       start_in_session)
from ._wrap import unwrap, wrap, wraps
from ._written import WriteRecordError


def ids(module: str, name: str, kind: str = "daemon") -> tuple[str, ...]:
    """The ids the supervisor here knows unit `<module>/<name>` by, with this home's tag
    in them (`home_tag`), in the order `stop` takes them; the empty tuple when there is no
    supervisor. `kind` is `daemon` or `timer`. On systemd a daemon's are its first socket
    unit `<stem>.socket` (whether or not the daemon has a socket or its file is there),
    each further `<stem>-<k>.socket` whose file is there, then `<stem>.service`; a timer's
    are `<stem>.timer` then `<stem>.service`. On launchd it is the label, on Task Scheduler
    the task path. Reads no supervisor. The one way for code outside this package to
    learn a unit's name. A supervisor this moxi has no writer for gives the empty tuple
    too, since nothing here wrote a unit for it."""
    if kind not in ("daemon", "timer"):
        raise ValueError(f"kind is {kind!r}, not daemon or timer")
    try:
        impl = _backend.implementation()
    except NotImplementedError:
        return ()
    if impl is None:
        return ()
    return tuple(impl.ids(module, name, kind))


def definition(ref: str, *, runner=None) -> Definition:
    """What runs and when for the unit `ref`, as the supervisor here holds it: a systemd
    `.timer` or `.service`, a launchd label, or a Task Scheduler task path. Read through
    the fence's read-only verbs (systemd `show`, Task Scheduler `/query /xml`) or, on
    launchd, from the label's plist in `~/Library/LaunchAgents`; it changes nothing and
    takes no lock.

    On systemd it is what the manager has loaded: a timer's schedule and what it
    triggers, then each triggered service's commands, working directory and environment,
    each with `NeedDaemonReload`, so an edited unit file not yet reloaded reads as a
    change; the gate a wrap adds to the service is left out, so wrapping or unwrapping a
    timer doesn't change it. On launchd it is the plist's keys and values; on Task
    Scheduler the task's XML, which holds no run history. What changes at each run (a
    command's last run, a timer's next elapse) is never in it, so `Definition.digest` of
    two reads differs exactly when the definition does.

    A unit that can't be read (no supervisor, a name the fence refuses, a unit the
    supervisor doesn't hold, a failed read) gives a `Definition` with `problem` set.
    Raises `ValueError` for a ref that is no string, empty, or padded with blank space."""
    if not isinstance(ref, str) or not ref.strip() or ref != ref.strip():
        raise ValueError(f"a unit's ref is a name with no blank space around it, not {ref!r}")
    try:
        impl = _backend.implementation()
    except NotImplementedError as exc:
        return Definition(ref, _backend.backend(), problem=str(exc))
    if impl is None:
        return Definition(ref, None, problem=NO_SUPERVISOR)
    try:
        return impl.definition(ref, _apply.fence(impl, runner))
    except FenceError as exc:
        return Definition(ref, impl.name, problem=f"{ref}: {exc}; not read")


def schedule(ref: str, *, runner=None) -> TimerSchedule:
    """When the timer `ref` runs, as its supervisor holds it, with what is switched off
    left out: a systemd `.timer`, a launchd label or a Task Scheduler task path, read
    through the same one read `definition` makes (systemd `show` of the timer, the plist,
    Task Scheduler `/query /xml`). It changes nothing and takes no lock.

    `TimerSchedule` gives `every`, `at` and `days` in a declaration's form only when the
    triggers that are on say exactly that; else, on systemd only, `text`, the manager's own
    words; else neither. A launchd schedule that doesn't fit, one entry with both `Day`
    and `Weekday` among them, gives neither; so does a Task Scheduler task with no trigger
    on, or one that is off itself. A unit that can't be read gives `problem`, as
    `definition` does. Raises `ValueError` for a ref that is no string, empty, or padded
    with blank space."""
    if not isinstance(ref, str) or not ref.strip() or ref != ref.strip():
        raise ValueError(f"a unit's ref is a name with no blank space around it, not {ref!r}")
    try:
        impl = _backend.implementation()
    except NotImplementedError as exc:
        return TimerSchedule(ref, _backend.backend(), problem=str(exc))
    if impl is None:
        return TimerSchedule(ref, None, problem=NO_SUPERVISOR)
    try:
        return impl.schedule(ref, _apply.fence(impl, runner))
    except FenceError as exc:
        return TimerSchedule(ref, impl.name, problem=f"{ref}: {exc}; not read")


def log_lines(module: str | None, name: str, *, count: int, kind: str | None = None,
              runner=None) -> LogLines:
    """The newest `count` whole lines of a unit's log, oldest first: the daemon or timer
    `name` of `module`, or with `module` None the foreign unit `name` (a systemd unit, a
    launchd label, a task path; `kind` is the hint `status` takes). It changes nothing and
    takes no lock.

    On systemd it is the unit's journal (a timer needs an identified service), read
    through the fence's read-only `journal` verb, each line with its time. An entry too
    long for journalctl to give is one line marked `too_long`. On launchd it is the
    end of the file the plist names, and on Task Scheduler the end of the gate's log;
    a task Moxi didn't write has none. A file must be a regular file, and at most the
    last 256 KiB of it are read, of a log that rolls on from its `.1`. Only whole lines
    are given: none that the read began inside, and not a last line with no line end,
    which may still be being written (`moxi.units._logs`).

    `LogLines.problem` says why fewer lines, or none, were read. Raises `ValueError` for
    a `count` that is not 1 to `LOG_LINES_MAX`, and for a `name` that is no string, empty,
    or padded with blank space."""
    if isinstance(count, bool) or not isinstance(count, int) or not (
            1 <= count <= LOG_LINES_MAX):
        raise ValueError(f"count is 1 to {LOG_LINES_MAX} lines, not {count!r}")
    if not isinstance(name, str) or not name.strip() or name != name.strip():
        raise ValueError(f"a unit's name has no blank space around it, not {name!r}")
    ref = name if module is None else f"{module}/{name}"
    if kind is not None and kind not in ("daemon", "timer"):
        raise ValueError(f"kind is {kind!r}, not daemon or timer")
    try:
        impl = _backend.implementation()
    except NotImplementedError as exc:
        return LogLines(ref, _backend.backend(), problem=str(exc))
    if impl is None:
        return LogLines(ref, None, problem=NO_SUPERVISOR)
    fence = _apply.fence(impl, runner)
    unit = (foreign_unit(impl, name, fence, kind) if module is None
            else _marked_unit(impl.marked(module), module, name))
    if isinstance(unit, str):
        return LogLines(ref, impl.name, problem=unit)
    try:
        lines, problem = impl.log_lines(unit, count, fence)
    except FenceError as exc:
        return LogLines(ref, impl.name, problem=f"{ref}: {exc}; not read")
    return LogLines(ref, impl.name, tuple(lines), problem)


def armed_timers(*, runner=None) -> ArmedTimers:
    """The user's timers that this system's supervisor currently holds armed.

    A system timer counts only when its file or enable link is on the user's own side.
    A user-manager timer made without a file counts too. A read that
    failed, in whole or in part, gives `ArmedTimers.problem`, beside the refs it did read;
    this call changes nothing and takes no lock.
    """
    try:
        impl = _backend.implementation()
    except NotImplementedError as exc:
        return ArmedTimers(_backend.backend(), problem=str(exc))
    if impl is None:
        return ArmedTimers(None, problem=NO_SUPERVISOR)
    try:
        return impl.armed_timers(_apply.fence(impl, runner))
    except FenceError as exc:
        return ArmedTimers(impl.name, problem=f"the timer inventory was not read: {exc}")


def written(module: str, name: str) -> Written | None:
    """The last complete daemon or timer write for ``module/name``, or None for no record.

    A record file that can't be read, or that a newer Moxi wrote, raises
    ``WriteRecordError`` naming the file.
    """
    from . import _written

    return _written.read(module, name)


def program(ref: str, *, runner=None) -> Program:
    """The program and arguments ``ref`` would start now, past Moxi's recorded gate.

    The gate is removed only when the current command still uses the exact prefix Moxi
    wrote. A unit that cannot be read returns a ``Program`` with ``problem`` set.
    """
    if not isinstance(ref, str) or not ref.strip() or ref != ref.strip():
        raise ValueError(f"a unit's ref is a name with no blank space around it, not {ref!r}")
    try:
        impl = _backend.implementation()
    except NotImplementedError as exc:
        return Program(ref, _backend.backend(), problem=str(exc))
    if impl is None:
        return Program(ref, None, problem=NO_SUPERVISOR)
    from . import _written

    try:
        return impl.program(ref, _apply.fence(impl, runner), _written.for_ref(impl, ref))
    except FenceError as exc:
        return Program(ref, impl.name, problem=f"{ref}: {exc}; not read")
    except WriteRecordError as exc:
        return Program(ref, impl.name, problem=f"{ref}: Moxi's gate can't be told: {exc}")


def differs(module: str, name: str, *, runner=None) -> Difference:
    """What differs between ``module/name`` as it is and what Moxi last wrote of it.

    It writes nothing and takes no lock. ``files`` are the files a whole ``put_back``
    would change, each with its lines now and as recorded: on systemd the unit's files and
    sockets, and each drop-in in a folder named for one of them exactly in the person's
    own folders (`systemd/user` and `systemd/user.control` in the config folder,
    `systemd/user` in the data folder) that carries no mark of Moxi's; on launchd the
    plist, compared by its keys and values; on Task Scheduler the task as it prints now
    against the text kept right after Moxi last registered it, both without their on and
    off settings, or, for a task with no kept text, its program alone. ``left`` and
    ``beside`` are files the put-back can't change, which set the program or don't;
    ``reload`` and ``load_again`` are what the supervisor holds (see `Difference`).

    A unit with no write record differs in nothing and has no problem. What could not be
    read (a record Moxi can't read, no supervisor, a failed read) is ``problem``: what
    differs is then not known. It is never raised for a failure it can describe.
    """
    try:
        record = written(module, name)
    except WriteRecordError as exc:
        return Difference(module, name, _backend.backend(), problem=str(exc))
    if record is None:
        return Difference(module, name, _backend.backend())
    try:
        impl = _backend.implementation()
    except NotImplementedError as exc:
        return Difference(module, name, _backend.backend(), problem=str(exc))
    if impl is None:
        return Difference(module, name, None, problem=NO_SUPERVISOR)
    try:
        return impl.differs(record, _apply.fence(impl, runner))
    except FenceError as exc:
        return Difference(module, name, impl.name, problem=f"{module}/{name}: {exc}")


def put_back(module: str, name: str, *, keep: Path, whole: bool = False,
             runner=None) -> PutBack:
    """Copy every file first, then restore Moxi's recorded program for ``module/name``.

    ``keep`` receives each whole pre-change file, and ``copied`` pairs each copy with its
    file. A copy failure changes nothing. The result names every copy, restored file, and
    effective file that had to be left alone. It is never raised: a failure it can
    describe is ``problem``, with what was copied, restored and left until then.

    Without ``whole`` it acts only when the program changed: other changes (an
    environment line, a limit) are left, and on systemd so is a drop-in that sets no
    program. With ``whole`` it puts back the whole unit: exactly what ``differs`` names,
    read by the same function, and nothing else. On systemd each recorded file is written
    as recorded and each drop-in ``differs`` names is removed whole, then one
    `daemon-reload` (also when only ``reload`` was set); on launchd the plist is written
    as recorded; on Task Scheduler the task is registered again from the recorded XML.
    When nothing differs, nothing is copied, written or reloaded; a reading with a problem
    changes nothing either.

    Either way, a task's on and off switch is kept as it is now, the process that runs
    is neither stopped nor started, and on launchd the unit's row gets a mark before the
    plist is written, so the next restart (`restart`, or an install's restart of a daemon
    it didn't change) loads the plist again with `bootout` and `bootstrap`, run by a
    detached process of its own, in place of `kickstart -k`.
    """
    keep = Path(keep)
    try:
        record = written(module, name)
    except WriteRecordError as exc:
        return PutBack(module, name, _backend.backend(), problem=str(exc))
    if record is None:
        return PutBack(module, name, _backend.backend(),
                       problem=f"{module}/{name} has no complete unit write record")
    try:
        impl = _backend.implementation()
    except NotImplementedError as exc:
        return PutBack(module, name, _backend.backend(), problem=str(exc))
    if impl is None:
        return PutBack(module, name, None, problem=NO_SUPERVISOR)
    with core_lock():
        try:
            return impl.put_back(record, keep, _apply.fence(impl, runner), whole=whole)
        except FenceError as exc:
            return PutBack(module, name, impl.name, problem=f"{module}/{name}: {exc}")


def read_env_line(line: str) -> tuple[str, str]:
    """The name and value of an `Environment=` line the systemd writer wrote, as the
    record holds it: `Environment="NAME=value"`, with `%%` read as `%` and `\\\\`, `\\"`,
    `\\n`, `\\t` and `\\xNN` as the characters they stand for. `ValueError` for a line of
    another form."""
    from ._systemd import unquote_env_line

    return unquote_env_line(line)


def plist_json(value) -> str:
    """A launchd plist value in the form `definition` gives it: canonical JSON, keys
    sorted, no ASCII escapes, with data as hex and a date or a UID as its text."""
    from ._launchd import plist_json as as_json

    return as_json(value)


def path_source() -> PathSource | None:
    """Who gives this home's units their PATH; None where Moxi writes the recorded PATH.

    None also means there is no backend, or this moxi has no writer for it.
    """
    try:
        impl = _backend.implementation()
    except NotImplementedError:
        return None
    return None if impl is None else impl.path_source()


def search_path(module: str, name: str, kind: str = "daemon", *, runner=None) -> SearchPath:
    """The PATH a written unit starts with, read without starting anything."""
    if kind not in ("daemon", "timer"):
        raise ValueError(f"kind is {kind!r}, not daemon or timer")
    try:
        impl = _backend.implementation()
    except NotImplementedError:
        impl = None
    if impl is None:
        return SearchPath(None, "", NO_SUPERVISOR)
    return impl.search_path(module, name, kind, _apply.fence(impl, runner))


def switched_daemons(module: str, key: str) -> list[str] | DeclarationError:
    """The daemons of `module` whose switch setting `key` sets (the key itself, or the
    switch table it is an entry of, or the table whose entries it holds), read through
    `declarations`. A daemon whose socket `start` names the key in its switch form
    (`{"login": key}`) counts as well, since the key decides what starts it. When
    `UNITS_FROM` fails, the `DAEMONS` entries alone are read, and the error is returned if
    none of them names `key`."""
    from .. import modules
    from ._declare import merge

    found = modules.load(module)
    if found.state != modules.PRESENT:
        return []
    try:
        daemons = merge(found).daemons
    except DeclarationError as exc:
        names = _naming(found.daemons, key)
        return names or exc
    return _naming(daemons, key)


def _naming(daemons, key: str) -> list[str]:
    from ..modules import login_switch
    from ._declare import is_switch_of

    return [name for name, entry in daemons.items()
            if any(switch and is_switch_of(key, switch)
                   for switch in (entry.get("switch"), login_switch(entry)))]


def starts(found, *, env=None) -> dict[str, str | None]:
    """What starts each daemon with a socket in `found` (a present `moxi.modules.Found`)
    now, as `plan` resolves it: `"login"` or `"connection"`, by its announcement's
    `DAEMONS` alone. A switch-form `start` whose key cannot be read, or is no bool
    setting read at use, is None. Reads the config only for a switch form; never runs
    `UNITS_FROM`. The value is what systemd and launchd do: on Windows the logon task
    starts every daemon at each logon whatever it says."""
    from .. import config
    from ..modules import login_switch
    from ._declare import switch_value

    out: dict[str, str | None] = {}
    schema: list = []
    for name, entry in found.daemons.items():
        socket = entry.get("socket")
        if not socket:
            continue
        key = login_switch(entry)
        if key is None:
            out[name] = socket.get("start", "connection")
            continue
        try:
            if not schema:
                schema.append(config.schema_for(found))
            if switch_problem(schema[0], key):
                out[name] = None
                continue
            on = switch_value(found.name, schema[0], key, env)
        except config.ConfigError:
            out[name] = None
            continue
        out[name] = "login" if on else "connection"
    return out


#: The refusal of turning a timer on from inside an agent's session, `{harness}` its name.
#: Nothing here uses it, and it must stay: moxi-services up to 0.1.3 reads it, and that
#: release takes any later 0.1 core.
TIMER_ON_REFUSED = ("Turning a timer on is for the operator, at their own terminal, and this "
                    "command runs inside an agent session ({harness}). Ask them to run it.")


def switched_timers(module: str, key: str) -> list[str]:
    """The timers of `module` whose switch setting `key` sets (the key itself, or the
    switch table it is an entry of), read through `declarations`; when `UNITS_FROM`
    fails, the `TIMERS` entries alone."""
    from .. import modules
    from ._declare import is_switch_of, merge

    found = modules.load(module)
    if found.state != modules.PRESENT:
        return []
    try:
        timers = merge(found).timers
    except DeclarationError:
        timers = found.timers
    return [name for name, entry in timers.items()
            if entry.get("switch") and is_switch_of(key, entry["switch"])]


#: The `moxi install` flag that writes an installed module's units alone; every line that
#: names the command takes it from `write_fix`.
UNITS_ONLY = "--units-only"


def write_fix(module: str, *, replace: bool = False, shared: str | None = None) -> str:
    """The command that writes `module`'s units alone (`moxi install <module>
    --units-only`), with `--replace` when `replace`: the remedy for a unit the plan would
    add, change or remove. With `shared`, a switch key other units of the module also
    use, it is the three commands that turn that key off, write the units, and turn it
    on again."""
    fix = f"moxi install {module} {UNITS_ONLY}" + (" --replace" if replace else "")
    if shared is None:
        return fix
    return (f"moxi config set {module} {shared} false, then: {fix}, then: "
            f"moxi config set {module} {shared} true")


def unwritten_timers(module: str, key: str) -> list[str]:
    """After a change of `module`'s `key`: one line for each timer `key` switches whose
    switch now reads on and whose unit is not written (the plan adds it), naming the
    command that writes it (`write_fix`, in its shared form when other units use the
    switch too, since writing it then waits for the switch to read off). Empty for the
    core's own settings, a key that switches no timer, and a module whose settings or
    units can't be read: the caller has made the change, and this only adds a line.
    Reads only."""
    from .. import config, names

    if module == names.HARNESS:
        return []
    timers = switched_timers(module, key)
    if not timers:
        return []
    try:
        settings = config.load(module, config._schema_of(module)[0])
        changes = plan(module)
    except Exception:  # noqa: BLE001 - the change is made; the line is only a pointer
        return []
    lines = []
    for change in changes:
        if (change.kind != "timer" or change.name not in timers or change.action != "add"
                or not settings[change.switch]):
            continue
        if _apply.sharers(change, changes):
            lines.append(f"{change.unit} is not written yet; to write it: "
                         f"{write_fix(module, shared=change.switch)}")
        else:
            lines.append(f"{change.unit} is not written yet; {write_fix(module)} writes it")
    return lines


def apply_switch(module: str, key: str, *, runner=None,
                 say: Callable[[str], object] = print) -> list[Applied]:
    """After `moxi config set` or `unset` of `key`: plan and apply the daemons whose switch
    it is, and nothing else of the module, under the core lock. The empty list when `key`
    is no daemon's switch."""
    names = switched_daemons(module, key)
    if isinstance(names, DeclarationError):
        say(f"{module}: UNITS_FROM failed ({names.text}), so {key} was not checked as a "
            f"daemon switch; `{write_fix(module)}` applies the units once it is fixed")
        return []
    if not names:
        return []
    say(f"{module}: applying units for {key}")
    with core_lock():
        applied = apply(plan(module, only=names), runner=runner, say=say)
    if any(not a.ok for a in applied):
        say(f"{module}: {key} stays set; `moxi install {module}` retries the units")
    return applied


__all__ = [
    # keep-sorted start
    "Acted",
    "Applied",
    "ArmedTimers",
    "Backend",
    "DeclarationError",
    "Declarations",
    "Definition",
    "DiffFile",
    "Difference",
    "LOG_LINES_MAX",
    "LoadTry",
    "LogLine",
    "LogLines",
    "NOT_INSTALLED",
    "NO_SUPERVISOR",
    "PathSource",
    "Pause",
    "PauseRecord",
    "PauseUnreadable",
    "Program",
    "PutBack",
    "RUN_UNIT_ENV",
    "Registered",
    "SearchPath",
    "SessionJob",
    "SessionStartFailed",
    "SessionUnavailable",
    "Stopped",
    "TASK_REFS_ENV",
    "TASK_STATUS_CODES",
    "TIMER_ON_REFUSED",
    "TakenPath",
    "TimerSchedule",
    "UNITS_FROM_SECONDS",
    "UnitChange",
    "UnitState",
    "Wrapped",
    "WriteRecordError",
    "Written",
    "apply",
    "apply_switch",
    "armed_timers",
    "backend",
    "core_lock",
    "declarations",
    "definition",
    "differs",
    "digest",
    "disable",
    "enable",
    "end_all_pauses",
    "end_pauses",
    "has_run_out",
    "has_session",
    "hold",
    "home_tag",
    "ids",
    "is_listener",
    "last_runs",
    "log_lines",
    "path_source",
    "pause_of",
    "pause_records",
    "pauses",
    "plan",
    "plist_json",
    "program",
    "put_back",
    "put_pause",
    "read_env_line",
    "recorded_path",
    "register_task",
    "release",
    "remove",
    "remove_task",
    "restart",
    "resume",
    "run_unit",
    "schedule",
    "search_path",
    "start",
    "start_in_session",
    "starts",
    "status",
    "stop",
    "switch_problem",
    "switched_daemons",
    "switched_timers",
    "unit_env",
    "unwrap",
    "unwritten_timers",
    "wrap",
    "wraps",
    "write_fix",
    "written",
    # keep-sorted end
]
