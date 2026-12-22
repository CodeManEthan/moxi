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
    written(module, name)          the last complete unit write (`Written`)
    program(ref)                   the program and arguments the unit starts (`Program`)
    put_back(module, name, keep=)  copy first, then restore the recorded program
                                   (`PutBack`)
    hold(ref) and release(ref)     keep a foreign daemon's next start from using a change,
                                   without stopping its running process
    starts(found)                  what starts each socket daemon now: login or connection
    switched_timers(module, key)   the timers a setting is the switch of
    write_fix(module, replace=, shared=)
                                   the command that writes the module's units alone
    timer_turned_on(module, key, op, value)
                                   whether `moxi config set`/`unset` would turn one on
    last_runs(module, timer, n=1)  the gate's newest run lines of a timer
    wrap(ref, module=, key=, name=) and unwrap(ref, module=)
                                   a foreign systemd timer's runs behind a switch
    wraps(module)                  the module's wraps, read back
    is_listener(sock)              whether a socket the supervisor passed is listening
    has_session()                  whether the user's desktop session runs here (launchd)
    start_in_session(name, argv, env=, cwd=, output=)
                                   one job run once in that session (`SessionJob`)

`plan`, `armed_timers`, `definition`, `program`, `written`, `last_runs` and `wraps` change
no unit and take no core lock. `status` changes no unit; it takes the core lock only when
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

from . import _apply, _backend
from ._act import disable, enable, restart, resume, start, stop
from ._apply import apply, apply_held, core_lock, remove
from ._backend import Backend, backend
from ._declare import UNITS_FROM_SECONDS, declarations, digest, switch_problem
from ._home import unit_env, home_tag
from ._hold import hold, release
from ._listener import is_listener
from ._path import NOT_INSTALLED, NO_SUPERVISOR, recorded_path
from ._fence import TASK_REFS_ENV, FenceError
from ._plan import plan
from ._status import last_runs, status
from ._task import Registered, register_task, remove_task
from ._types import (
    TASK_STATUS_CODES, Acted, Applied, ArmedTimers, DeclarationError, Declarations,
    Definition, Stopped, UnitChange, PathSource, Program, PutBack, SearchPath, TakenPath,
    UnitState, Wrapped, Written)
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


def put_back(module: str, name: str, *, keep: Path, runner=None) -> PutBack:
    """Copy every file first, then restore Moxi's recorded program for ``module/name``.

    ``keep`` receives each whole pre-change file. A copy failure changes nothing. The
    result names every copy, restored file, and effective file that had to be left alone.
    It is never raised: a failure it can describe is ``problem``, with what was copied,
    restored and left until then.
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
            return impl.put_back(record, keep, _apply.fence(impl, runner))
        except FenceError as exc:
            return PutBack(module, name, impl.name, problem=f"{module}/{name}: {exc}")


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


#: The refusal of an act that would turn a timer on from inside an agent's session
#: (`moxi.terminal.agent()` names the harness). Timers are for the person to turn on.
TIMER_ON_REFUSED = ("Turning a timer on is for the person at the keyboard, and this "
                    "command runs inside an agent session ({harness}). Ask them to run it, "
                    "or to turn it on from the services page.")


def switched_timers(module: str, key: str) -> list[str]:
    """The timers of `module` whose switch setting `key` sets (the key itself, or the
    switch table it is an entry of), read through `declarations`; when `UNITS_FROM`
    fails, the `TIMERS` entries alone."""
    return list(_timer_switches(module, key))


def _timer_switches(module: str, key: str) -> dict[str, str]:
    """`switched_timers`, each with its switch."""
    from .. import modules
    from ._declare import is_switch_of, merge

    found = modules.load(module)
    if found.state != modules.PRESENT:
        return {}
    try:
        timers = merge(found).timers
    except DeclarationError:
        timers = found.timers
    return {name: entry["switch"] for name, entry in timers.items()
            if entry.get("switch") and is_switch_of(key, entry["switch"])}


def timer_turned_on(module: str, key: str, op: str, value=None, *, text: bool = True) -> bool:
    """Whether `moxi config set MODULE KEY VALUE` (`op` "set", `value` as typed when
    `text`) or `unset` (`op` "unset") would turn on a timer `switched_timers` names: one
    whose switch reads off now and on after. Reads only; raises `moxi.config.ConfigError`
    for a value the key refuses."""
    from .. import config

    switches = set(_timer_switches(module, key).values())
    if not switches or op not in ("set", "unset"):
        return False
    schema, _ = config._schema_of(module)
    if op == "set":
        _, _, new = config._prepared(schema, module, key, value, config._config_file(module),
                                     text=text)
        after = config.check_text(module, schema, config.draft_text(module, [(key, new)])[0])
    else:
        after = config.check_text(module, schema, "")
    now = config.load(module, schema)
    return any(bool(after[switch]) and not bool(now[switch]) for switch in switches)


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
    "NOT_INSTALLED",
    "NO_SUPERVISOR",
    "PathSource",
    "Program",
    "PutBack",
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
    "digest",
    "disable",
    "enable",
    "has_session",
    "hold",
    "home_tag",
    "ids",
    "is_listener",
    "last_runs",
    "path_source",
    "plan",
    "program",
    "put_back",
    "recorded_path",
    "register_task",
    "release",
    "remove",
    "remove_task",
    "restart",
    "resume",
    "search_path",
    "start",
    "start_in_session",
    "starts",
    "status",
    "stop",
    "switch_problem",
    "switched_daemons",
    "switched_timers",
    "timer_turned_on",
    "unit_env",
    "unwrap",
    "unwritten_timers",
    "wrap",
    "wraps",
    "write_fix",
    "written",
    # keep-sorted end
]
