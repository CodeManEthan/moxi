"""A stand-in for the core's writer, `moxi.units`, that services' acts and reads call.

Tests put it in place of the `units` that `moxi_services.acts` and `moxi_services.state`
call through, so no test reaches a supervisor. It keeps the units it was told about in
three tables, records every call, and can be told to fail in the ways the acts must
survive. Its records are the core's public ones (`UnitChange`, `Applied`, `Acted`,
`UnitState`, `Wrapped`), and its plan reads services' real `declared()`, so a written
row's unit follows from the store here as it does under the core.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import moxi.units
from moxi.units import (Acted, Applied, ArmedTimers, Definition, Program, PutBack,
                        UnitChange, UnitState, Wrapped)

from moxi_services import units as services_units


@dataclass
class Unit:
    """One unit the fake supervisor holds."""

    kind: str
    enabled: bool | None = False
    active: bool = False
    last: dict | None = None
    detail: str = ""
    #: the unit a foreign systemd timer's Triggers names; None means the service of its
    #: own name, as systemd reads a timer that names no unit.
    triggers: str | None = None
    #: a running daemon's process id, read only while it is active.
    pid: int | None = None
    #: when it entered its active state (seconds since the epoch); the state read carries
    #: it only while the unit is active, as the core sets `since`.
    since: float | None = None
    #: a daemon that is not active reads `failed` rather than `inactive`.
    failed: bool = False
    #: when it last stopped running and what its last process exited with; the state
    #: read carries them only on a daemon that is not active, as the core sets them.
    ended: float | None = None
    exit: int | None = None
    #: when a timer fires next; the state read carries it only on an active timer.
    next_run: float | None = None
    #: a timer that is stopped though still enabled: it reads `inactive`.
    stopped: bool = False
    #: the gate's run lines for a timer, oldest first; the newest is its `last` when
    #: `last` is not given.
    runs: list = field(default_factory=list)


class WrittenUnits(dict):
    """services' written units, by name; called as `written(module, name)`, it is the
    core's write record of `module/name` (`FakeUnits.records`)."""

    def __init__(self, units: dict, owner: "FakeUnits") -> None:
        super().__init__(units)
        self.owner = owner

    def __call__(self, module, name):
        self.owner.calls.append(("written", module, name))
        if self.owner.record_raises is not None:
            raise self.owner.record_raises
        return self.owner.records.get((module, name))


@dataclass
class FakeUnits:
    """The fake writer. `supervisor` is what `backend()` answers ("systemd", "launchd",
    "schtasks" or None)."""

    supervisor: str | None = "systemd"
    calls: list = field(default_factory=list)
    #: services' written units, by name.
    written: dict = field(default_factory=dict)
    #: foreign units, by the supervisor's own name.
    foreign: dict = field(default_factory=dict)
    #: other modules' units, by (module, name).
    modules: dict = field(default_factory=dict)
    #: the `cleared` set of each `apply`, in order; None for a call that gave none.
    cleared: list = field(default_factory=list)
    #: foreign timers wrapped, by name.
    wrapped: dict = field(default_factory=dict)
    #: (act, name) pairs whose act fails.
    fail: set = field(default_factory=set)
    #: (action, cause, reason) every planned unit gets in place of add or change.
    plan_as: tuple | None = None
    #: an exception plan raises.
    plan_raises: Exception | None = None
    #: apply fails to write or to remove a unit, leaving it as it was.
    apply_fails: bool = False
    #: an act that succeeds leaves the unit's state as it was (a drift the re-read sees).
    drift: bool = False
    #: every state reads unknown, as after a failed supervisor read.
    unknown: bool = False
    #: wrap refuses with this line, writing nothing.
    wrap_refuses: str | None = None
    #: wrap fails after writing its drop-in.
    wrap_fails: bool = False
    #: unwrap fails, leaving the drop-in.
    unwrap_fails: bool = False
    #: whether services holds the core lock, asked at each call that writes or acts.
    probe: object = None
    #: what `probe` said, by call, in order.
    locked: list = field(default_factory=list)
    #: the `kinds` each status read and act was given, by call, in order: (call, kinds).
    kinds: list = field(default_factory=list)
    #: on systemd, the further socket units a daemon has, by (module, name): a count.
    sockets: dict = field(default_factory=dict)
    #: the user's timer refs the inventory read returns.
    armed: tuple[str, ...] = ()
    #: a failed inventory read, or None.
    armed_problem: str | None = None
    #: unit definitions as the supervisor holds them, by ref: a tuple of `(source, name,
    #: value)` fields, or a problem's text. A foreign unit with none set reads as one
    #: command named for it (a timer's with a schedule and the service it triggers).
    definitions: dict = field(default_factory=dict)
    #: the refs `definition` was asked for, in order.
    defined: list = field(default_factory=list)
    #: the core's write records (`moxi.units.Written`), by (module, name).
    records: dict = field(default_factory=dict)
    #: an exception a read of a write record raises.
    record_raises: Exception | None = None
    #: what `program` reads, by ref: the argv, or a problem's text. A ref with none set
    #: can't be read.
    programs: dict = field(default_factory=dict)
    #: how `put_back` of (module, name) goes: `problem` (its text, after the copy),
    #: `copy_fails` (nothing changed), `left` (files left, the program not back),
    #: `restored` (the files it says it wrote, in place of the one it would), each as a
    #: key of the dict given; with none set, the recorded program is back.
    put_backs: dict = field(default_factory=dict)
    #: the folders `put_back` was given its copies in, in order.
    kept: list = field(default_factory=list)
    #: what `differs` reads, by (module, name): a `moxi.units.Difference`; one with none
    #: set differs in nothing. Only a fake given `with_differs` has `differs`.
    differences: dict = field(default_factory=dict)
    #: the foreign daemons a hold keeps, and the refs whose hold or release fails.
    held_refs: set = field(default_factory=set)
    hold_fails: set = field(default_factory=set)

    def __post_init__(self):
        self.written = WrittenUnits(self.written, self)

    # -- the calls services makes ------------------------------------------------------

    def backend(self):
        return self.supervisor

    def armed_timers(self):
        self.calls.append(("armed_timers",))
        return ArmedTimers(self.supervisor, self.armed, self.armed_problem)

    def ids(self, module, name, kind="daemon"):
        """As the core names a unit here: on systemd a daemon's first socket unit
        (whether or not it has one), each further socket, then its service; a timer's
        timer then its service; a launchd label; a Task Scheduler path."""
        if kind not in ("daemon", "timer"):
            raise ValueError(f"kind is {kind!r}, not daemon or timer")
        stem = f"moxi-{module}-{name}"
        if self.supervisor == "systemd":
            if kind == "timer":
                return (f"{stem}.timer", f"{stem}.service")
            more = self.sockets.get((module, name), 0)
            return (f"{stem}.socket", *(f"{stem}-{k}.socket" for k in range(1, more + 1)),
                    f"{stem}.service")
        if self.supervisor == "launchd":
            return (f"moxi.{module}.{name}",)
        if self.supervisor == "schtasks":
            return (f"\\Moxi\\{module}\\{name}",)
        return ()

    def plan(self, module, *, only=None):
        self.calls.append(("plan", module, tuple(only or ())))
        self._held()
        if self.plan_raises is not None:
            raise self.plan_raises
        if module != "services":
            return self._plan_module(module, only)
        declared = services_units.declared()
        out = []
        names = set()
        for key, kind in (("daemons", "daemon"), ("timers", "timer")):
            for name, entry in declared.get(key, {}).items():
                if only is not None and name not in only:
                    continue
                names.add(name)
                if self.plan_as is not None:
                    action, cause, reason = self.plan_as
                else:
                    action = "change" if name in self.written else "add"
                    cause, reason = None, f"{action} {name}"
                out.append(UnitChange(module, name, kind, action, cause, (), None, reason,
                                      entry=entry))
        for name, unit in self.written.items():
            if name not in names and (only is None or name in only):
                # An editable install refuses every unit, a marked one no longer
                # declared too.
                action, cause, reason = (self.plan_as if self.plan_as is not None
                                         and self.plan_as[1] == "editable"
                                         else ("remove", None, "no longer declared"))
                out.append(UnitChange(module, name, unit.kind, action, cause, (), None,
                                      reason))
        return out

    def _plan_module(self, module, only):
        """Another module's plan, from its real declarations: a unit this fake holds
        (`modules`) is kept, any other added."""
        declared = moxi.units.declarations(module)
        out = []
        for kind, table in (("daemon", declared.daemons), ("timer", declared.timers)):
            for name, entry in table.items():
                if only is not None and name not in only:
                    continue
                if self.plan_as is not None:
                    action, cause, reason = self.plan_as
                else:
                    action = "keep" if (module, name) in self.modules else "add"
                    cause, reason = None, f"{action} {name}"
                out.append(UnitChange(module, name, kind, action, cause, (), None, reason,
                                      entry=entry))
        return out

    def apply(self, changes, *, say=print, replace=False, restart=False, runner=None,
              cleared=None):
        self.calls.append(("apply", tuple((c.name, c.action) for c in changes)))
        self._held()
        self.cleared.append(cleared)
        out = []
        for change in changes:
            if change.module != "services" and change.action in ("add", "change", "keep"):
                # Another module's unit: a timer is written only when cleared by name,
                # as the core writes under a cleared set.
                held = (change.kind == "timer" and cleared is not None
                        and change.unit not in cleared)
                if self.apply_fails and not held:
                    out.append(Applied(change, ok=False,
                                       lines=(f"{change.unit}: Job failed",)))
                    continue
                if change.action != "keep" and not held:
                    self.modules[(change.module, change.name)] = Unit(change.kind, enabled=True)
                    out.append(Applied(change, ok=True,
                                       lines=(f"{change.unit} {change.action}",)))
                else:
                    out.append(Applied(change, ok=True))
                continue
            if change.action in ("refuse", "skip"):
                out.append(Applied(change, change.cause == "editable"
                                   if change.action == "refuse" else True,
                                   (f"{change.unit}: {change.reason}",)))
                continue
            if self.apply_fails:
                out.append(Applied(change, ok=False, lines=(f"{change.unit}: Job failed",)))
                continue
            if change.action == "remove":
                self.written.pop(change.name, None)
            elif change.action in ("add", "change"):
                on = change.enabled
                self.written[change.name] = Unit(change.kind, on,
                                                 on and change.kind == "daemon")
            out.append(Applied(change, ok=True, lines=(f"{change.unit} {change.action}",)))
        return out

    def start(self, module, names, *, foreign=False, kinds=None, runner=None):
        return self._act("start", module, names, foreign, kinds)

    def stop(self, module, names, *, foreign=False, kinds=None, runner=None):
        return self._act("stop", module, names, foreign, kinds)

    def restart(self, module, names, *, foreign=False, kinds=None, runner=None):
        return self._act("restart", module, names, foreign, kinds)

    def enable(self, module, names, *, foreign=False, kinds=None, runner=None):
        return self._act("enable", module, names, foreign, kinds)

    def disable(self, module, names, *, foreign=False, kinds=None, runner=None):
        return self._act("disable", module, names, foreign, kinds)

    def _table(self, module, foreign):
        if foreign:
            return self.foreign, lambda name: name
        if module == "services":
            return self.written, lambda name: name
        return self.modules, lambda name: (module, name)

    def _act(self, act, module, names, foreign, kinds=None):
        if kinds is not None and not foreign:
            raise ValueError("kinds is for foreign=True")
        self.calls.append((act, module, tuple(names), foreign))
        self.kinds.append((act, kinds))
        self._held()
        table, key = self._table(module, foreign)
        out = []
        for name in names:
            unit = table.get(key(name))
            owner = None if foreign else module
            if unit is None:
                out.append(Acted(owner, name, act, ok=False, lines=(f"{name}: no such unit",)))
                continue
            if (act, name) in self.fail:
                out.append(Acted(owner, name, act, ok=False, lines=(f"{name}: Job for {name} failed",)))
                continue
            if not self.drift:
                if act in ("start", "restart"):
                    unit.active = unit.kind == "daemon"
                elif act == "stop":
                    unit.active = False
                elif act == "enable":
                    unit.enabled, unit.active = True, unit.kind == "daemon"
                    unit.stopped = False
                elif act == "disable":
                    unit.enabled, unit.active = False, False
            out.append(Acted(owner, name, act, ok=True, lines=(f"{name} {act}ed",)))
        return out

    def status(self, modules=None, *, foreign=(), kinds=None, runner=None):
        modules = [modules] if isinstance(modules, str) else list(modules or ())
        foreign = [foreign] if isinstance(foreign, str) else list(foreign)
        self.calls.append(("status", tuple(modules), tuple(foreign)))
        self.kinds.append(("status", kinds))
        out = []
        for module in modules:
            if module == "services":
                # As the core reads a module: every declared unit, a missing one
                # `missing`, then the marked units no longer declared.
                declared = services_units.declared()
                names = [n for key in ("daemons", "timers")
                         for n in declared.get(key, {})]
                for name in names:
                    if name not in self.written:
                        kind = "daemon" if name in declared.get("daemons", {}) else "timer"
                        out.append(UnitState(module, name, kind, self.supervisor,
                                             "missing" if self.supervisor else "nobackend",
                                             detail="not installed"))
                units = sorted(self.written.items())
            else:
                units = sorted((name, unit) for (m, name), unit in self.modules.items()
                               if m == module)
            for name, unit in units:
                out.append(self._state(module, name, unit))
        for ref in foreign:
            unit = self.foreign.get(ref)
            if unit is None:
                kind = "timer" if ref.endswith(".timer") else "daemon"
                out.append(UnitState(None, ref, kind, self.supervisor, "missing",
                                     detail=f"{ref} is not loaded"))
            else:
                out.append(self._state(None, ref, unit, self.wrapped.get(ref), foreign=True))
        return out

    def _state(self, module, name, unit, wrapped=None, *, foreign=False):
        # As the core's on systemd: only a foreign timer's state carries `wrapped` (the
        # table is keyed by timer), and a timer's carries `triggers`; a missing, unknown
        # or unread one carries neither. Other backends report no `triggers`.
        if self.supervisor is None:
            return UnitState(module, name, unit.kind, None, "nobackend",
                             detail="no supervisor on this system")
        if self.unknown:
            return UnitState(module, name, unit.kind, self.supervisor, "unknown",
                             detail="systemctl show failed")
        if unit.kind == "timer":
            st = "active" if (unit.enabled or unit.active) and not unit.stopped else "inactive"
        else:
            st = "active" if unit.active else ("failed" if unit.failed else "inactive")
        triggers = None
        if self.supervisor == "systemd" and unit.kind == "timer" and foreign:
            triggers = unit.triggers or name.removesuffix(".timer") + ".service"
        last = unit.last
        if last is None and unit.runs:
            last = dict(unit.runs[-1])
        running = st == "active"
        stopped_daemon = not running and unit.kind == "daemon"
        return UnitState(module, name, unit.kind, self.supervisor, st, last=last,
                         ended=unit.ended if stopped_daemon else None,
                         exit=unit.exit if stopped_daemon else None,
                         next_run=unit.next_run if running and unit.kind == "timer" else None,
                         detail=unit.detail, enabled=unit.enabled, wrapped=wrapped,
                         log=f"journalctl --user -u {name}", triggers=triggers,
                         pid=unit.pid if running and unit.kind == "daemon" else None,
                         since=unit.since if running else None)

    def definition(self, ref, *, runner=None):
        """A unit's definition, as `definitions` sets it, else one made from the foreign
        unit of that ref; a ref the fake supervisor doesn't hold has a problem."""
        self.defined.append(ref)
        found = self.definitions.get(ref)
        if isinstance(found, str):
            return Definition(ref, self.supervisor, problem=found)
        if found is not None:
            return Definition(ref, self.supervisor, tuple(found))
        if self.supervisor is None:
            return Definition(ref, None, problem=moxi.units.NO_SUPERVISOR)
        if ref not in self.foreign:
            return Definition(ref, self.supervisor, problem=f"{ref} is not loaded (not-found)")
        stem = ref.rsplit(".", 1)[0]
        service = f"{stem}.service"
        run = (service, "ExecStart", f"{{ path=/usr/bin/{stem} ; argv[]=/usr/bin/{stem} }}")
        if ref.endswith(".timer"):
            return Definition(ref, self.supervisor, (
                (ref, "TimersCalendar", "{ OnCalendar=*-*-* 02:00:00 }"),
                (ref, "Triggers", service), run))
        return Definition(ref, self.supervisor, (run,))

    def program(self, ref, *, runner=None):
        """What `programs` sets for `ref`; a ref with none can't be read."""
        self.calls.append(("program", ref))
        found = self.programs.get(ref)
        if found is None:
            return Program(ref, self.supervisor, problem=f"{ref} is not read here")
        if isinstance(found, str):
            return Program(ref, self.supervisor, problem=found)
        return Program(ref, self.supervisor, tuple(found))

    def put_back(self, module, name, *, keep, whole=False, runner=None):
        """As the core's: the whole file copied into `keep` first (a drop-in on systemd,
        the plist on launchd, the task's XML on Task Scheduler), then the recorded program
        is what the unit starts. It never touches whether a unit runs. With `whole`, what
        `differences` names of the unit is put back (`_put_back_whole`)."""
        if whole:
            return self._put_back_whole(module, name, Path(keep))
        self.calls.append(("put_back", module, name))
        record = self.records.get((module, name))
        if self.supervisor is None:
            return PutBack(module, name, None, problem=moxi.units.NO_SUPERVISOR)
        if record is None:
            return PutBack(module, name, self.supervisor,
                           problem=f"{module}/{name} has no complete unit write record")
        how = self.put_backs.get((module, name), {})
        keep = Path(keep)
        self.kept.append(keep)
        ref = self.ids(module, name, record.kind)[-1]
        if self.supervisor == "systemd":
            source = (Path.home() / ".config" / "systemd" / "user" / f"{ref}.d"
                      / "override.conf")
        elif self.supervisor == "launchd":
            source = Path.home() / "Library" / "LaunchAgents" / f"{ref}.plist"
        else:
            source = Path.home() / "tasks" / f"{name}.xml"
        if "copy_fails" in how:
            return PutBack(module, name, self.supervisor,
                           problem=f"could not copy {source} before changing it")
        keep.mkdir(parents=True, exist_ok=True)
        copy = keep / source.name
        copy.write_text(f"the old {ref}\n")
        if "left" in how:
            return PutBack(module, name, self.supervisor, (copy,), (), tuple(how["left"]))
        self.programs[ref] = tuple(record.program)
        if self.supervisor != "systemd":
            # The whole plist or task is written as recorded: its other edits go too.
            self.definitions.pop(ref, None)
        return PutBack(module, name, self.supervisor, (copy,),
                       tuple(how.get("restored", (source,))), problem=how.get("problem"))

    def with_differs(self):
        """Give this fake core `differs`, which reads `differences`; without it the fake is
        a core that can't say what differs."""
        self.differs = self._differs
        return self

    def _differs(self, module, name, *, runner=None):
        self.calls.append(("differs", module, name))
        found = self.differences.get((module, name))
        if found is None:
            return moxi.units.Difference(module, name, self.supervisor)
        return found

    def _put_back_whole(self, module, name, keep):
        """A whole put-back: each file `differences` names copied into `keep` first, then
        written as recorded (a drop-in Moxi didn't write removed), the program and the
        definition back as Moxi wrote them; `put_backs` as `put_back` reads it, and its
        `partial`, the files that still differ after it."""
        self.calls.append(("put_back_whole", module, name))
        self.kept.append(keep)
        how = self.put_backs.get((module, name), {})
        found = self.differences.get((module, name))
        if found is None or not found.changed:
            return PutBack(module, name, self.supervisor)
        if "copy_fails" in how:
            return PutBack(module, name, self.supervisor,
                           problem=f"could not copy {found.files[0].path} before changing it")
        keep.mkdir(parents=True, exist_ok=True)
        copied = []
        for item in found.files:
            copy = keep / item.path.name
            copy.write_text("\n".join(item.now or ()))
            copied.append((item.path, copy))
        record = self.records.get((module, name))
        ref = self.ids(module, name, "daemon")[-1]
        if record is not None:
            self.programs[ref] = tuple(record.program)
        self.definitions.pop(ref, None)
        self.differences[(module, name)] = moxi.units.Difference(
            module, name, self.supervisor, files=tuple(how.get("partial", ())),
            load_again=self.supervisor == "launchd")
        return PutBack(module, name, self.supervisor, tuple(c for _f, c in copied),
                       tuple(item.path for item in found.files), problem=how.get("problem"),
                       copied=tuple(copied))

    def hold(self, ref, *, runner=None):
        self.calls.append(("hold", ref))
        self._held()
        if ref in self.hold_fails:
            return Acted(None, ref, "hold", ok=False, lines=(f"{ref}: the hold failed",))
        self.held_refs.add(ref)
        return Acted(None, ref, "hold", ok=True, lines=(f"{ref} held",))

    def release(self, ref, *, runner=None):
        self.calls.append(("release", ref))
        self._held()
        if ref in self.hold_fails:
            return Acted(None, ref, "release", ok=False,
                         lines=(f"{ref}: the release failed",))
        self.held_refs.discard(ref)
        return Acted(None, ref, "release", ok=True, lines=(f"{ref} released",))

    def declarations(self, module, *, env=None):
        return moxi.units.declarations(module, env=env)

    def digest(self, entry):
        return moxi.units.digest(entry)

    # The pause records are files in the test's own home: the core's own calls.
    PauseUnreadable = moxi.units.PauseUnreadable
    pauses = staticmethod(moxi.units.pauses)
    put_pause = staticmethod(moxi.units.put_pause)
    end_pauses = staticmethod(moxi.units.end_pauses)
    end_all_pauses = staticmethod(moxi.units.end_all_pauses)
    pause_records = staticmethod(moxi.units.pause_records)
    pause_of = staticmethod(moxi.units.pause_of)
    has_run_out = staticmethod(moxi.units.has_run_out)

    write_fix = staticmethod(moxi.units.write_fix)

    def unwritten_timers(self, module, key):
        """No timer of a switch lacks its unit here; a test that needs one says so."""
        return []

    def last_runs(self, module, timer, n=1):
        """The newest `n` run lines of a written or module timer, oldest first."""
        self.calls.append(("last_runs", module, timer, n))
        table, key = self._table(module, foreign=False)
        unit = table.get(key(timer))
        return [] if unit is None or n == 0 else [dict(r) for r in unit.runs[-n:]]

    def wrap(self, ref, *, module, key, name, runner=None):
        self.calls.append(("wrap", ref, module, key, name))
        self._held()
        if self.wrap_refuses is not None:
            return Acted(module, ref, "wrap", ok=False, lines=(self.wrap_refuses,))
        self.wrapped[ref] = Wrapped(module, key, name)
        if self.wrap_fails:
            return Acted(module, ref, "wrap", ok=False, lines=(f"{ref}: daemon-reload failed",))
        # As the core's over systemd: the backend's two lines, the second telling the
        # user to set the key, then the core's own line saying how the key stands.
        return Acted(module, ref, "wrap", ok=True,
                     lines=(f"{ref}: its runs are behind the switch",
                            f"turn them on with: moxi config set {module} {key} true",
                            f"{ref} wrapped; its runs are off until: moxi config set {module} "
                            f"{key} true"))

    def unwrap(self, ref, *, module, runner=None):
        self.calls.append(("unwrap", ref, module))
        self._held()
        if self.unwrap_fails:
            return Acted(module, ref, "unwrap", ok=False, lines=(f"{ref}: daemon-reload failed",))
        self.wrapped.pop(ref, None)
        return Acted(module, ref, "unwrap", ok=True, lines=(f"{ref} unwrapped",))

    def wraps(self, module):
        return {ref: w for ref, w in self.wrapped.items() if w.module == module}

    def _held(self):
        if self.probe is not None:
            self.locked.append((self.calls[-1][0], self.probe()))

    # -- for the tests -----------------------------------------------------------------

    def acts(self):
        """The acts called, as (act, module, names, foreign)."""
        return [c for c in self.calls if c[0] in ("start", "stop", "restart", "enable",
                                                   "disable")]


def plist(home: Path, label: str) -> Path:
    """Write a launchd agent's plist for `label` under `home`."""
    path = home / "Library" / "LaunchAgents" / f"{label}.plist"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("<plist/>")
    return path
