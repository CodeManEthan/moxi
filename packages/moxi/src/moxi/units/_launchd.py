"""The launchd backend: a module's units as launch agents in the user's `gui/<uid>` domain.

Each unit is one plist, `~/Library/LaunchAgents/moxi.<module>.<name>.plist`, with the label
`moxi.<module>.<name>`, written 0644 with `atomic_write`. A home given by `MOXI_HOME` puts
its tag in the label, `moxi.<tag>.<module>.<name>` (`moxi.units.home_tag`), and its plists
carry `MOXI_HOME` in EnvironmentVariables. The mark is the XML comment
`<!-- moxi unit: <module>/<name> -->` before the `<plist>` element, and a unit declared
`enabled = false` carries `<!-- moxi: enabled = false -->` under it.

A daemon:

    Label, ProgramArguments (the absolute command), WorkingDirectory (a run-time `cwd`),
    RunAtLoad, KeepAlive {SuccessfulExit: false}, ThrottleInterval 2,
    ProcessType Background, StandardOutPath and StandardErrorPath (the unit's log file,
    `STATE/<module>/logs/<name>.log`), EnvironmentVariables {MOXI_LOG_FILE: that file,
    MOXI_HOME for a tagged home, and PATH, the PATH taken from the person's terminal record
    (`moxi.units.recorded_path`) when there is one},
    and AbandonProcessGroup (only with `stop = "process"`).

A daemon with a `socket` adds Sockets, one key per address written: `Listeners` for the
first address in `addresses` and `Listeners-<k>` for the k-th after it, each one
{SockNodeName, SockServiceName (the port), SockType: stream} dict. The daemon takes each by
its key with `launch_activate_socket`, so it can tell which addresses it holds. Under
`start = "connection"` (the default) such a daemon has no RunAtLoad and no KeepAlive:
RunAtLoad would start it at every login, and KeepAlive's SuccessfulExit makes launchd run
the job once at load to learn an exit status. With neither, launchd holds the sockets from
the job's load and starts the job at a connection on any of them; after any exit, a crash
included, the next connection starts it again, with ThrottleInterval still spacing those
starts. Under `start = "login"` the daemon keeps RunAtLoad and KeepAlive {SuccessfulExit:
false} beside Sockets: launchd runs it at load, holds its sockets from the load and
restarts it after a crash, and it still takes each socket with `launch_activate_socket`.
A change of `start` alone leaves Sockets as they were and touches only RunAtLoad and
KeepAlive, so whatever `upgrade` says it is handled as a `keep` change is: the plist is
rewritten, a loaded job is not booted out, and launchd reads the new keys at the job's
next load, the next login. Its sockets are the job's, so
there is no `socket` change in a plan, and `status` reads the socket from the job (see
`status`): launchd never reports a socket it could not bind, so the socket is never
`failed` here.

A timer has no RunAtLoad and no KeepAlive. Its ProgramArguments is the gate's argv,
`<scripts>/moxi run [--if <module>.<switch>] --record <module>/<name> -- <command>`;
`every` is StartInterval in seconds; `at` is a StartCalendarInterval array of {Hour,
Minute} dicts, crossed with Weekday (0 is Sunday) when `days` is not all seven. It keeps
the daemon's log file, ProcessType, MOXI_LOG_FILE, MOXI_HOME for a tagged home and PATH
from the terminal record, and AbandonProcessGroup with `stop = "process"`, so what a run
starts detached outlives the run.

Every supervisor call goes through the fence's launchd verbs: `bootstrap gui/<uid> <plist>`,
`bootout`, `enable`, `disable`, `kickstart -k` and `kill SIGTERM` of `gui/<uid>/<label>`,
and `print gui/<uid>`, the one read of the domain. "Not loaded" for a bootout and "already
loaded" for a bootstrap are not failures; each is told apart from a real refusal by the
domain's own `services` block, read only when the call failed, so no message text of
launchctl's is relied on.

The shapes of `launchctl print gui/<uid>` this reads, a `services = {` block of
`<pid> <last exit status> <label>` lines and a `disabled services = {` block of
`"<label>" => disabled` lines, are tested here against recorded text; their proof on a
real Mac is owed, and so is that of the socket keys, the socket read and the reload of a
job whose sockets changed.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping, Sequence
from dataclasses import replace as _replaced
from pathlib import Path

from ..log import LOG_FILE_ENV

from . import _state
from ._backend import (
    ApplyIO, ReadError, Rendered, RenderError, Spec, UnitRef, listen_address, socket_name)
from ._fence import Fence, Ran
from ._fence import argv as _argv
from ._hold import place, settle_hold, take_off
from ._home import home_tag
from ._types import (Acted, ArmedTimers, Definition, Program, PutBack, SearchPath, UnitChange,
                     UnitState, Wrapped, Written)

#: The mark's comment, around `<module>/<name>`.
MARK = "<!-- moxi unit: {} -->"
#: The comment under the mark of a unit declared `enabled = false`.
DISABLED = "<!-- moxi: enabled = false -->"

#: The PATH launchd supplies when a job sets none.
DEFAULT_PATH = "/usr/bin:/bin:/usr/sbin:/sbin"

_HEADER = ('<?xml version="1.0" encoding="UTF-8"?>\n'
           '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
           '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n')
_MARK = re.compile(r"<!-- moxi unit: ([a-z0-9-]+/[a-z0-9-]+) -->")
_TIMER_KEY = re.compile(r"<key>Start(Interval|CalendarInterval)</key>")
_WEEKDAY = {"sun": 0, "mon": 1, "tue": 2, "wed": 3, "thu": 4, "fri": 5, "sat": 6}
# XML 1.0 has no form for these characters, escaped or not.
_UNWRITABLE = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f￾￿\ud800-\udfff]")
# The bootout of a label that is not loaded: ESRCH, and "could not find service".
_NOT_LOADED = (3, 113)


class LaunchdBackend:
    """The `Backend` protocol on launchd.

    `agents` is the LaunchAgents directory (default `~/Library/LaunchAgents`, read when
    used), `uid` the domain's user (default this process's), `gate` the `moxi` script a
    timer runs (default `moxi.paths.script("moxi")`) and `runner` the fence's runner when
    a call passes none. Tests set all four; `BACKEND` sets none.
    """

    name = "launchd"
    supervisor = "launchd"
    encoding = "utf-8"
    sockets = "job"

    def __init__(self, *, agents: Path | None = None, uid: int | None = None,
                 gate: str | None = None, runner=None):
        self._agents = Path(agents) if agents is not None else None
        self._uid = uid
        self._gate = gate
        if runner is not None:
            self.runner = runner

    # -- names -------------------------------------------------------------------------------

    @property
    def agents(self) -> Path:
        if self._agents is not None:
            return self._agents
        return Path(os.path.expanduser("~")) / "Library" / "LaunchAgents"

    @property
    def domain(self) -> str:
        return f"gui/{self._uid if self._uid is not None else os.getuid()}"

    def target(self, label: str) -> str:
        return f"{self.domain}/{label}"

    @staticmethod
    def label(module: str, name: str) -> str:
        """`moxi.<module>.<name>`, or `moxi.<tag>.<module>.<name>` for a tagged home."""
        tag = home_tag()
        return f"moxi.{module}.{name}" if tag is None else f"moxi.{tag}.{module}.{name}"

    def plist(self, label: str) -> Path:
        return self.agents / f"{label}.plist"

    @staticmethod
    def log_file(module: str, name: str) -> Path:
        """The unit's log file, `STATE/<module>/logs/<name>.log`."""
        from .. import paths

        return paths.Layout(module).state_dir() / "logs" / f"{name}.log"

    # -- writing -----------------------------------------------------------------------------

    def path_source(self) -> None:
        """None: launchd has no user-level source for a unit's PATH."""
        return None

    def split_path(self, text: str) -> tuple[str | None, str]:
        """The plist's PATH and normalized plist text without it."""
        import plistlib

        try:
            body = plistlib.loads(text.encode("utf-8"))
        except Exception as exc:  # noqa: BLE001 -- plistlib's parse failures vary by format
            raise ValueError(f"the plist cannot be read: {exc}") from exc
        if not isinstance(body, dict):
            raise ValueError("the plist's top level is not a dict")
        body = dict(body)
        value = None
        variables = body.get("EnvironmentVariables")
        if isinstance(variables, dict):
            variables = dict(variables)
            value = variables.pop("PATH", None)
            body["EnvironmentVariables"] = variables
        rest = _prologue(text) + plistlib.dumps(body, sort_keys=True).decode("utf-8")
        return value, rest

    def search_path(self, module: str, name: str, kind: str, fence: Fence) -> SearchPath:
        """The PATH the written plist starts with, or launchd's default."""
        from ..terminal._lines import RECORD_COMMAND
        from . import _path, write_fix

        path = self.files(module, name, kind)[0]
        if not path.exists():
            return SearchPath(None, "", _path.NOT_INSTALLED)
        body = _load(path)
        if body is None:
            return SearchPath(None, "the unit file", "it can't be read as a plist")
        fix = (write_fix(module) if _path.recorded_path().value is not None else
               f"type {RECORD_COMMAND} in your own terminal, then {write_fix(module)}")
        variables = body.get("EnvironmentVariables")
        if isinstance(variables, dict) and "PATH" in variables:
            return SearchPath(variables["PATH"],
                              "the unit file, from your terminal record", None, fix)
        return SearchPath(DEFAULT_PATH, "launchd's default", None, fix)

    def render(self, spec: Spec) -> tuple[Rendered, ...]:
        label = self.label(spec.module, spec.name)
        log = str(self.log_file(spec.module, spec.name))
        body: dict = {"Label": label}
        if spec.kind == "daemon":
            body["ProgramArguments"] = list(spec.command)
            if spec.cwd:
                body["WorkingDirectory"] = spec.cwd
            if spec.socket is None or spec.socket.start == "login":
                body["RunAtLoad"] = True
                body["KeepAlive"] = {"SuccessfulExit": False}
            body["ThrottleInterval"] = 2
        else:
            gate = [self.gate(), "run"]
            if spec.switch:
                gate += ["--if", f"{spec.module}.{spec.switch}"]
            body["ProgramArguments"] = gate + ["--record", spec.unit, "--", *spec.command]
            if spec.cwd:
                body["WorkingDirectory"] = spec.cwd
            body.update(_schedule(spec))
        body["ProcessType"] = "Background"
        body["StandardOutPath"] = log
        body["StandardErrorPath"] = log
        body["EnvironmentVariables"] = {LOG_FILE_ENV: log, **dict(spec.env)}
        if spec.stop == "process":
            body["AbandonProcessGroup"] = True
        if spec.kind == "daemon" and spec.socket is not None:
            body["Sockets"] = _sockets(spec)
        head = [MARK.format(spec.unit)] + ([DISABLED] if not spec.enabled else [])
        try:
            text = _document(head, body)
        except ValueError as exc:
            raise RenderError("command", f"{spec.unit}: {exc}") from None
        kind = "daemon" if spec.kind == "daemon" else "timer"
        return (Rendered(kind, ((self.plist(label), text),)),)

    def gate(self) -> str:
        """The `moxi` script a timer's plist runs; `RenderError` when there is none."""
        if self._gate is not None:
            return self._gate
        from .. import paths

        try:
            return str(paths.script("moxi"))
        except FileNotFoundError:
            raise RenderError("command", "no moxi in this environment; a timer runs "
                                         "through `moxi run`") from None

    def mark(self, text: str) -> str | None:
        found = _MARK.search(_prologue(text))
        return found.group(1) if found else None

    def enabled(self, text: str) -> bool:
        return DISABLED not in _prologue(text)

    def marked(self, module: str) -> tuple[UnitRef, ...]:
        out = []
        for path in sorted(self.agents.glob(f"{self.label(module, '')}*.plist")):
            if not path.is_file():
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            mark = self.mark(text)
            if mark is None or mark.partition("/")[0] != module:
                continue
            # Only a plist at the name `render` gives this mark is the writer's.
            if path.name != f"{self.label(module, mark.partition('/')[2])}.plist":
                continue
            kind = "timer" if _TIMER_KEY.search(text) else "daemon"
            out.append(UnitRef(module, mark.partition("/")[2], kind,
                               (path.name.removesuffix(".plist"),), (path,),
                               self.enabled(text)))
        return tuple(out)

    def socket_files(self) -> tuple[tuple[Path, str, tuple[tuple[str, int], ...]], ...]:
        out = []
        for path in sorted(self.agents.glob("*.plist")):
            if not path.is_file():
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            mark = self.mark(text)
            if mark is None:
                continue
            body = _load(path)
            sockets = body.get("Sockets") if body else None
            if not isinstance(sockets, dict):
                continue
            listens = []
            for value in sockets.values():
                for entry in value if isinstance(value, list) else [value]:
                    if not isinstance(entry, dict):
                        continue
                    node, service = entry.get("SockNodeName"), entry.get("SockServiceName")
                    if not isinstance(node, str) or not isinstance(service, (str, int)):
                        continue
                    found = listen_address(f"[{node}]:{service}" if ":" in node
                                           else f"{node}:{service}")
                    if found is not None:
                        listens.append(found)
            if listens:
                out.append((path, mark, tuple(listens)))
        return tuple(out)

    def apply(self, changes: Sequence[UnitChange], *, restart: bool, io: ApplyIO) -> None:
        """Each `remove`: `bootout`, then the plist deleted. Each `add` or `change`: a
        change is booted out first; the plist is written; then `enable` and `bootstrap`,
        or, for a unit declared `enabled = false`, `disable` only. A changed daemon with
        `upgrade = "keep"` whose job is loaded is only rewritten. With `restart=True`, an
        unchanged daemon that has a pid and `upgrade = "restart"` is `kickstart -k`ed.

        launchd takes a job's sockets only when it loads the plist, so a changed daemon
        whose old and new plists differ in `Sockets` (a key added, dropped or changed, or
        the whole dict gained or lost, compared as parsed values) is booted out, written,
        enabled and bootstrapped whatever `upgrade` says: a changed socket set reaches
        launchd at once. An old plist that can't be parsed counts as differing, since the
        two can't be shown equal. With `upgrade = "keep"`, only a change outside
        `Sockets` waits for the job's next load.

        A login-only change, a changed daemon whose old and new plists differ only in
        `RunAtLoad` and `KeepAlive` (its `start` moved between `login` and
        `connection`), is handled as a `keep` change whatever `upgrade` says: a loaded
        job is rewritten and not booted out, and runs with its old keys until its next
        load. With `restart=True` it is restarted as an unchanged daemon is."""
        from . import write_fix

        fence = io.fence
        removes = [c for c in changes if c.action == "remove"]
        writes = [c for c in changes if c.action in ("add", "change")]
        # Read before the plists are replaced.
        login_only = {id(c) for c in writes if _login_only(c)}
        kept = [c for c in writes if c.action == "change"
                and (_keeps(c) or id(c) in login_only) and not _sockets_differ(c)]
        reloads = {id(c) for c in writes if c.action == "change" and _keeps(c)} - {
            id(c) for c in kept}
        restarts = [c for c in changes if restart
                    and (c.action == "keep" or id(c) in login_only)
                    and c.kind == "daemon" and c.enabled
                    and c.entry.get("upgrade", "restart") == "restart"]
        # One read of the domain serves every unit that needs one.
        read = self._services(fence) if kept or restarts else None
        for change in removes:
            if self._bootout(self._label_of(change), fence, io, change,
                             "the unit is left in place; fix the cause and run "
                             f"`{write_fix(change.module)}`"):
                io.delete(change)
        for change in writes:
            self._write(change, io, read, reload=id(change) in reloads,
                        login_only=id(change) in login_only)
        for change in restarts:
            label = self._label_of(change)
            if isinstance(read, Ran):
                io.fail(change, read, "the daemon runs its old code until it restarts: "
                                      f"`launchctl kickstart -k {self.target(label)}`")
                continue
            if read.get(label, (None, None))[0]:
                self._run(io, change, "kickstart", self.target(label))

    def _write(self, change: UnitChange, io: ApplyIO, read, *, reload: bool,
               login_only: bool = False) -> None:
        from . import write_fix

        fence = io.fence
        label = self._label_of(change)
        if change.action == "change" and (_keeps(change) or login_only) and not reload \
                and (isinstance(read, Ran) or label in read):
            io.write(change)
            if login_only:
                now = ("starts it" if _runs_at_load(change) else "no longer starts it")
                io.say(change, f"{label} rewritten: from the next login, a login {now}; "
                               "the loaded job is left as it is")
            else:
                io.say(change, f"{label} rewritten; the new code runs from its next start")
            return
        if change.action == "change" and not self._bootout(
                label, fence, io, change, "the unit is left as it was; fix the cause and "
                                          f"run `{write_fix(change.module)}`"):
            return
        io.write(change)
        if not change.enabled:
            self._run(io, change, "disable", self.target(label))
            return
        problem = self._logs(change.module, change.name)
        if problem is not None:
            io.fail(change, problem)
            return
        if self._run(io, change, "enable", self.target(label)):
            self._run(io, change, "bootstrap", self.domain, str(change.paths[0]))

    def _logs(self, module: str, name: str) -> Ran | None:
        """Make the unit's log directory private before its plist is loaded; the failure
        as a `Ran` for the line, or None."""
        from .. import files

        logs = self.log_file(module, name).parent
        try:
            files.private_dir(logs)
        except OSError as exc:
            return Ran(ok=False, returncode=None, stdout="", stderr="",
                       argv=("mkdir", "-m", "700", str(logs)), reason=str(exc))
        return None

    def _label_of(self, change: UnitChange) -> str:
        if change.paths:
            return change.paths[0].name.removesuffix(".plist")
        return self.label(change.module, change.name)

    def _run(self, io: ApplyIO, change: UnitChange, verb: str, *args: str) -> bool:
        ran = io.fence.run(verb, *args)
        if not ran.ok:
            io.fail(change, ran)
        return ran.ok

    def _bootout(self, label: str, fence: Fence, io: ApplyIO, change: UnitChange,
                 remedy: str) -> bool:
        ran = self._unload(label, fence)
        if not ran.ok:
            io.fail(change, ran, remedy)
        return ran.ok

    # -- acting and reading ----------------------------------------------------------------

    def own(self, ref: str) -> bool:
        return ref.startswith("moxi.")

    def foreign(self, ref: str, fence: Fence | None, kind: str | None = None) -> UnitRef:
        """A foreign label, its plist read from `~/Library/LaunchAgents/<label>.plist`
        when there is one (a timer when it has a StartInterval or StartCalendarInterval,
        whatever `kind` says). No supervisor call, with a fence or without one."""
        path = self.plist(ref)
        body = _load(path)
        kind = "timer" if body and ("StartInterval" in body
                                    or "StartCalendarInterval" in body) else "daemon"
        return UnitRef(None, ref, kind, (ref,), (path,) if path.is_file() else ())

    def ids(self, module: str, name: str, kind: str) -> tuple[str, ...]:
        """The label `moxi.<module>.<name>`, for a daemon and a timer alike, whether or
        not its plist is there. No supervisor call."""
        return (self.label(module, name),)

    def files(self, module: str, name: str, kind: str) -> tuple[Path, ...]:
        return (self.plist(self.label(module, name)),)

    def act(self, act: str, unit: UnitRef, fence: Fence) -> Acted:
        label = unit.ids[0]
        lines: list[str] = []

        def done(ran: Ran) -> bool:
            if not ran.ok:
                lines.append(ran.failure())
            return ran.ok

        if act in ("start", "enable") and (unit.kind == "daemon" or act == "enable"):
            path = unit.paths[0] if unit.paths else self.plist(label)
            if not path.is_file():
                return Acted(unit.module, unit.name, act, ok=False,
                             lines=(f"{label} has no plist at {path}",))
        if unit.marked and act in ("start", "enable", "restart"):
            problem = self._logs(unit.module, unit.name)
            if problem is not None:
                return Acted(unit.module, unit.name, act, ok=False,
                             lines=(problem.failure(),))
        if act == "enable":
            ok = done(fence.run("enable", self.target(label))) and done(
                self._load(label, fence, path))
        elif act == "disable":
            ok = done(self._unload(label, fence)) and done(
                fence.run("disable", self.target(label)))
        elif unit.kind == "daemon":
            if act == "start":
                ok = done(self._load(label, fence, path))
            elif act == "stop":
                ok = done(self._unload(label, fence))
            elif act == "restart":
                ok = done(self._restart(label, fence, unit))
            else:
                raise ValueError(f"no such act {act!r}")
        elif act == "start":
            ok = done(fence.run("kickstart", self.target(label)))
        elif act == "stop":
            ok = done(self._end_run(label, fence))
        elif act == "restart":
            ok = done(self._end_run(label, fence)) and done(
                fence.run("kickstart", self.target(label)))
        else:
            raise ValueError(f"no such act {act!r}")
        return Acted(unit.module, unit.name, act, ok, tuple(lines))

    def running(self, ids: Sequence[str], fence: Fence) -> frozenset[str]:
        """The labels of `ids` loaded in the domain, with a pid or not: a loaded job with
        `Sockets` or `KeepAlive` can start on its own. One `print gui/<uid>`; `ReadError`
        when it fails."""
        if not ids:
            return frozenset()
        read = self._services(fence)
        if isinstance(read, Ran):
            raise ReadError(read)
        return frozenset(label for label in ids if label in read)

    def stop_id(self, unit: str, fence: Fence) -> Ran:
        return self._unload(unit, fence)

    def start_id(self, unit: str, fence: Fence) -> Ran:
        return self._load(unit, fence, self.plist(unit))

    def status(self, units: Sequence[UnitRef], fence: Fence) -> list[UnitState]:
        """One `launchctl print gui/<uid>` for all of `units`. A loaded daemon with a pid
        is `active`, without one `failed` when its last exit status is not zero, else
        `inactive`. A timer reads its schedule, never its runs: loaded and not listed
        disabled is `active` (with a pid or not), loaded and listed disabled `inactive`;
        its last exit status goes in `last`, so a timer whose last run failed still reads
        `active`. A label that is not loaded is `inactive` ("not loaded") when its plist is
        there, else `missing`. `enabled` is False for a label the `disabled services` block
        lists disabled, True otherwise, None when `missing`. When the print fails, every
        unit is `unknown` with the failure in `detail`.

        A `socket` ref is a daemon's sockets, passed with the daemon's own label and
        plist: launchd holds a loaded job's sockets whether the job runs or not, so the
        socket is `active` while the label is loaded, `inactive` with the plist there and
        not loaded, and `missing` with no plist, or with a plist that has no `Sockets`
        (written before the daemon declared one). Its `pid`, `since` and `epoch` are None
        and its `enabled` is the label's. It is never `failed`: the print says nothing of
        a socket launchd could not bind, so a job whose address the system lacks still
        reads `active`. The daemon's own state follows the daemon rule above, so one
        idle under its sockets reads `inactive`, and one that was killed or exited
        non-zero reads `failed` until the next connection starts it again.

        One state per unit, in the order of `units`. `last` is launchd's own result only,
        `{"status": <last exit status>}` for a timer (None for a daemon and a socket); the
        core adds the gate's run line. A foreign label from `foreign(ref, None)` is read
        in the same call. A foreign daemon's `held` is the core's own record of a hold,
        true while the label is also disabled; a label disabled with no record is not
        held."""
        if not units:
            return []
        from . import write_fix

        holds = _state.holds()
        ran = fence.run("print", self.domain)
        services, disabled = _domain(ran.stdout) if ran.ok else ({}, {})
        out = []
        for unit in units:
            label = unit.ids[0]
            path = unit.paths[0] if unit.paths else self.plist(label)
            pid = since = last = None
            body = _load(path)
            if not ran.ok:
                state, detail = "unknown", ran.failure()
            elif unit.kind == "socket" and not path.is_file():
                state, detail = "missing", f"no plist at {path}"
            elif unit.kind == "socket" and not (body and body.get("Sockets")):
                state, detail = "missing", (f"the plist at {path} has no Sockets; "
                                            f"`{write_fix(unit.module)}` writes them")
            elif unit.kind == "socket":
                state, detail = (("active", "loaded, listening") if label in services
                                 else ("inactive", "not loaded"))
            elif label in services:
                pid, code = services[label]
                if unit.kind == "timer":
                    state = "inactive" if disabled.get(label) is False else "active"
                    last = {"status": code}
                elif pid:
                    state = "active"
                else:
                    state = "failed" if code not in (None, 0) else "inactive"
                detail = (f"loaded, pid {pid}" if pid else "loaded") + (
                    ", disabled" if unit.kind == "timer" and state == "inactive" else "") + (
                    f", last exit {code}" if code is not None else "")
                since = _started(pid) if pid else None
            elif path.is_file():
                state, detail = "inactive", "not loaded"
            else:
                state, detail = "missing", f"no plist at {path}"
            enabled = None if state in ("missing", "unknown") else disabled.get(label, True)
            held = (settle_hold(holds, _hold_key(label),
                                enabled=_starts(label, disabled, body))
                    if unit.module is None and unit.kind == "daemon"
                    and enabled is not None else None)
            out.append(UnitState(unit.module, unit.name, unit.kind, self.name, state,
                                 pid=pid, since=since, last=last, detail=detail,
                                 log=None if state == "missing" else _log(body),
                                 enabled=enabled, held=held))
        return out

    def log(self, unit: UnitRef) -> str | None:
        """The plist's StandardOutPath (or StandardErrorPath), None when it has neither."""
        return _log(_load(unit.paths[0] if unit.paths else self.plist(unit.ids[0])))

    def definition(self, ref: str, fence: Fence) -> Definition:
        """`ref`'s plist, `~/Library/LaunchAgents/<label>.plist`: one field per top-level
        key, in key order, its value as canonical JSON. No supervisor call."""
        import json

        path = self.plist(ref)
        if not path.is_file():
            return Definition(ref, self.name, problem=f"{ref} has no plist at {path}")
        body = _load(path)
        if body is None:
            return Definition(ref, self.name,
                              problem=f"the plist at {path} can't be read as a plist")
        return Definition(ref, self.name, tuple(
            (ref, key, json.dumps(body[key], sort_keys=True, ensure_ascii=False,
                                  separators=(",", ":"), default=_plain))
            for key in sorted(body)))

    def armed_timers(self, fence: Fence) -> ArmedTimers:
        """Scheduled plists in this account's LaunchAgents directory.

        The plist on disk is the account-owned definition; no loaded-domain read is
        needed to decide whether it belongs to this account. A plist that can't be read
        may be a timer, so each one is named in `problem`, beside the refs the others gave.
        """
        try:
            # Not `Path.glob`, which takes a directory it can't list for an empty one.
            paths = sorted(self.agents / name for name in os.listdir(self.agents)
                           if name.endswith(".plist"))
        except FileNotFoundError:
            return ArmedTimers(self.name)
        except OSError as exc:
            return ArmedTimers(self.name,
                               problem=f"the LaunchAgents directory cannot be read: {exc}")
        refs = set()
        unread = []
        for path in paths:
            try:
                body = _read_plist(path)
            except ValueError as exc:
                unread.append(str(exc))
                continue
            if not any(key in body for key in ("StartInterval", "StartCalendarInterval")):
                continue
            label = body.get("Label")
            if isinstance(label, str) and label:
                refs.add(label)
        return ArmedTimers(self.name, tuple(sorted(refs)), "; ".join(unread) or None)

    def program(self, ref: str, fence: Fence, written: Written | None) -> Program:
        """The plist's ``ProgramArguments``, with Moxi's recorded gate removed."""
        from ._written import past_gate

        path = self.plist(ref)
        if not path.is_file():
            return Program(ref, self.name, problem=f"{ref} has no plist at {path}")
        body = _load(path)
        if body is None:
            return Program(ref, self.name,
                           problem=f"the plist at {path} can't be read as a plist")
        argv = body.get("ProgramArguments")
        if not isinstance(argv, list) or not argv or not all(isinstance(v, str) for v in argv):
            return Program(ref, self.name, problem=f"{ref} has no readable ProgramArguments")
        recorded = None
        if written is not None:
            import plistlib

            for saved, text in written.files:
                if saved.suffix != ".plist":
                    continue
                try:
                    old = plistlib.loads(text.encode("utf-8"))
                except (ValueError, TypeError):
                    break
                value = old.get("ProgramArguments") if isinstance(old, dict) else None
                if isinstance(value, list) and all(isinstance(v, str) for v in value):
                    recorded = tuple(value)
                break
        return Program(ref, self.name, past_gate(tuple(argv), recorded))

    def put_back(self, written: Written, keep: Path, fence: Fence) -> PutBack:
        """Copy and restore the whole plist when its program changed."""
        from ._written import copy_before, restore

        ref = self.ids(written.module, written.name, written.kind)[0]
        current = self.program(ref, fence, written)
        if not current.ok:
            return PutBack(written.module, written.name, self.name, problem=current.problem)
        if current.argv == written.program:
            return PutBack(written.module, written.name, self.name)
        saved = next((text for path, text in written.files if path.suffix == ".plist"), None)
        if saved is None:
            return PutBack(written.module, written.name, self.name,
                           problem="the write record has no launchd plist")
        path = self.plist(ref)
        copies, problem = copy_before(((path, None),), keep)
        if problem is not None:
            return PutBack(written.module, written.name, self.name, copies=copies,
                           problem=problem)
        changed, left, problem = restore([(path, saved.encode("utf-8"))], mode=0o644)
        return PutBack(written.module, written.name, self.name, copies, changed, left,
                       problem)

    # -- holding a foreign daemon -----------------------------------------------------------

    def hold(self, ref: str, fence: Fence) -> Acted:
        """Set launchd's disabled override without unloading the running job, and record
        the hold."""
        path = self.plist(ref)
        if not path.is_file():
            return Acted(None, ref, "hold", ok=False,
                         lines=(f"{ref} has no plist at {path}; not held",))
        ran = fence.run("print", self.domain)
        if not ran.ok:
            return Acted(None, ref, "hold", ok=False,
                         lines=(ran.failure() + "; not held",))
        return place(ref, _hold_key(ref),
                     enabled=_starts(ref, _domain(ran.stdout)[1], _load(path)),
                     disable=lambda: fence.run("disable", self.target(ref)))

    def release(self, ref: str, fence: Fence) -> Acted:
        """Clear the disabled override a recorded hold set, without loading the job."""
        return take_off(ref, _hold_key(ref),
                        enable=lambda: fence.run("enable", self.target(ref)))

    # -- a foreign timer's wrap: systemd only --------------------------------------------------

    def wrap(self, ref: str, *, module: str, key: str, name: str, fence: Fence) -> Acted:
        return Acted(None, ref, "wrap", ok=False,
                     lines=(f"wrap is systemd only; {ref} runs as it is",))

    def wraps(self, module: str) -> tuple[tuple[str, str, Wrapped], ...]:
        """Empty: launchd has no wraps."""
        return ()

    def unwrap(self, ref: str, *, module: str, fence: Fence) -> Acted:
        return Acted(None, ref, "unwrap", ok=True,
                     lines=(f"{ref} is not wrapped by {module}",))

    def unwrap_all(self, module: str, fence: Fence) -> list[Acted]:
        return []

    # -- the verbs, with "not loaded" and "already loaded" read as done ---------------------------

    def _services(self, fence: Fence) -> dict[str, tuple[int | None, int | str | None]] | Ran:
        """The domain's loaded labels, each `(pid, last exit status)`, or the failed
        `Ran` of the read."""
        ran = fence.run("print", self.domain)
        return _domain(ran.stdout)[0] if ran.ok else ran

    def _unload(self, label: str, fence: Fence) -> Ran:
        """`bootout`; a label that was not loaded is done."""
        ran = fence.run("bootout", self.target(label))
        if ran.ok:
            return ran
        if ran.reason is None and ran.returncode in _NOT_LOADED:
            return _replaced(ran, ok=True)
        read = self._services(fence)
        if not isinstance(read, Ran) and label not in read:
            return _replaced(ran, ok=True)
        return ran

    def _load(self, label: str, fence: Fence, path: Path) -> Ran:
        """`bootstrap` of the plist at `path`; a label already loaded is done."""
        if not path.is_file():
            return Ran(ok=False, returncode=None, stdout="", stderr="",
                       argv=tuple(_argv("launchd", "bootstrap", self.domain, str(path))),
                       reason=f"no plist at {path}")
        ran = fence.run("bootstrap", self.domain, str(path))
        if ran.ok or ran.reason is not None:
            return ran
        read = self._services(fence)
        if not isinstance(read, Ran) and label in read:
            return _replaced(ran, ok=True)
        return ran

    def _restart(self, label: str, fence: Fence, unit: UnitRef) -> Ran:
        """`kickstart -k`; a daemon that is not loaded is bootstrapped instead."""
        ran = fence.run("kickstart", self.target(label))
        if ran.ok or ran.reason is not None:
            return ran
        read = self._services(fence)
        if not isinstance(read, Ran) and label not in read:
            return self._load(label, fence, unit.paths[0] if unit.paths else self.plist(label))
        return ran

    def _end_run(self, label: str, fence: Fence) -> Ran:
        """`kill SIGTERM` of a timer's run; a timer with no run in progress is done."""
        ran = fence.run("kill", self.target(label))
        if ran.ok or ran.reason is not None:
            return ran
        read = self._services(fence)
        if not isinstance(read, Ran) and not read.get(label, (None, None))[0]:
            return _replaced(ran, ok=True)
        return ran


# -- the plist text ---------------------------------------------------------------------------

#: The base of a daemon's socket keys: `Listeners`, then `Listeners-<k>`.
LISTENERS = "Listeners"


def _sockets(spec: Spec) -> dict:
    """The `Sockets` dict: one key per address written, `socket_name(LISTENERS, place)`,
    each one listener dict, so the daemon tells its addresses apart by key."""
    socket = spec.socket
    if not socket.listens:
        raise RenderError("socket", f"{spec.unit}: its socket has no address to listen on")
    port = str(socket.port)
    return {socket_name(LISTENERS, place): {"SockNodeName": address,
                                            "SockServiceName": port, "SockType": "stream"}
            for place, address in socket.listens}


def _schedule(spec: Spec) -> dict:
    schedule = spec.schedule
    if schedule is None:
        raise RenderError("declaration", f"{spec.unit}: a timer with no schedule")
    if schedule.every:
        return {"StartInterval": schedule.every * 60}
    if schedule.daily:
        return {"StartCalendarInterval": [{"Hour": h, "Minute": m}
                                          for h, m in schedule.at]}
    return {"StartCalendarInterval": [{"Weekday": _WEEKDAY[day], "Hour": h, "Minute": m}
                                      for h, m in schedule.at for day in schedule.days]}


def _document(head: list[str], body: Mapping) -> str:
    """The plist text: the XML declaration and doctype, the comments in `head`, then the
    top-level dict with one key per line, its value beside it (a container on the next
    line)."""
    lines = [_HEADER.rstrip("\n"), *head, '<plist version="1.0">', "<dict>"]
    for key, value in body.items():
        if isinstance(value, (dict, list)):
            lines += [f"  <key>{_escape(key)}</key>", f"  {_value(value)}"]
        else:
            lines.append(f"  <key>{_escape(key)}</key>{_value(value)}")
    lines += ["</dict>", "</plist>"]
    return "\n".join(lines) + "\n"


def _value(value) -> str:
    if value is True:
        return "<true/>"
    if value is False:
        return "<false/>"
    if isinstance(value, int):
        return f"<integer>{value}</integer>"
    if isinstance(value, str):
        return f"<string>{_escape(value)}</string>"
    if isinstance(value, list):
        return "<array>" + "".join(_value(v) for v in value) + "</array>"
    if isinstance(value, dict):
        return "<dict>" + "".join(f"<key>{_escape(k)}</key>{_value(v)}"
                                  for k, v in value.items()) + "</dict>"
    raise ValueError(f"{value!r} has no plist form")


def _escape(text: str) -> str:
    if _UNWRITABLE.search(text):
        raise ValueError(f"{text!r} holds a character a plist cannot carry")
    return (text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace("\r", "&#13;"))


def _prologue(text: str) -> str:
    """The text before the `<plist` element, where the mark comments are."""
    return text.split("<plist", 1)[0]


def _plain(value) -> str:
    """A plist value JSON has no form for: data as hex, a date or a UID as its text."""
    return value.hex() if isinstance(value, bytes) else str(value)


def _load(path: Path) -> dict | None:
    """A plist file's top-level dict (XML or binary), or None, also for XML that doesn't
    parse."""
    import plistlib
    from xml.parsers.expat import ExpatError

    try:
        with open(path, "rb") as fh:
            body = plistlib.load(fh)
    except (OSError, ValueError, ExpatError):
        return None
    return body if isinstance(body, dict) else None


def _read_plist(path: Path) -> dict:
    """A plist file's top-level dict (XML or binary); `ValueError`, naming the file and
    why, when it can't be opened or parsed or holds something else."""
    import plistlib

    try:
        with open(path, "rb") as fh:
            body = plistlib.load(fh)
    except OSError as exc:
        raise ValueError(f"{path} cannot be opened: {exc.strerror or exc}") from exc
    except Exception as exc:  # noqa: BLE001 -- plistlib's parse failures vary by format
        raise ValueError(f"{path} cannot be read as a plist: "
                         f"{exc or type(exc).__name__}") from exc
    if not isinstance(body, dict):
        raise ValueError(f"{path} cannot be read as a plist: its top level is not a dict")
    return body


def _sockets_differ(change: UnitChange) -> bool:
    """Whether a changed daemon's plist on disk and its new text differ in `Sockets`, as
    parsed values; True when the old plist (or the new text) can't be parsed."""
    import plistlib
    from xml.parsers.expat import ExpatError

    old = _load(change.paths[0]) if change.paths else None
    if old is None:
        return True
    try:
        new = plistlib.loads((change.text or "").encode("utf-8"))
    except (ValueError, ExpatError):
        return True
    return not isinstance(new, dict) or old.get("Sockets") != new.get("Sockets")


def _log(body: dict | None) -> str | None:
    """A plist body's StandardOutPath (or StandardErrorPath), None when it has neither."""
    if not body:
        return None
    found = body.get("StandardOutPath") or body.get("StandardErrorPath")
    return found if isinstance(found, str) else None


# -- the domain read ----------------------------------------------------------------------------

_DISABLED_LINE = re.compile(r'"(?P<label>[^"]+)"\s*=>\s*(?P<value>\w+)')


def _domain(text: str) -> tuple[dict[str, tuple[int | None, int | str | None]],
                                dict[str, bool]]:
    """The `services` and `disabled services` blocks of `launchctl print gui/<uid>`.

    `services` maps each loaded label to `(pid, last exit status)`: the pid None when
    the line has `-` or 0, the status None for `-`, an int when it reads as one, else
    its text. `disabled` maps each listed label to whether it is enabled: `disabled` (and
    the older `true`) is False, `enabled` (and `false`) True. Only blocks directly inside
    the domain's own block are read.
    """
    services: dict[str, tuple[int | None, int | str | None]] = {}
    disabled: dict[str, bool] = {}
    depth = 0
    block = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.endswith("{"):
            if depth == 1 and line in ("services = {", "disabled services = {"):
                block = line.split(" = ")[0]
            depth += 1
            continue
        if line.startswith("}"):
            depth -= 1
            if depth <= 1:
                block = None
            continue
        if depth != 2 or block is None:
            continue
        if block == "services":
            parts = line.split(None, 2)
            if len(parts) != 3 or not (parts[0] == "-" or parts[0].isdigit()):
                continue
            pid = int(parts[0]) if parts[0].isdigit() and int(parts[0]) > 0 else None
            status: int | str | None = None
            if parts[1] != "-":
                try:
                    status = int(parts[1])
                except ValueError:
                    status = parts[1]
            services[parts[2].strip()] = (pid, status)
        else:
            found = _DISABLED_LINE.fullmatch(line)
            if found and found["value"] in ("disabled", "enabled", "true", "false"):
                disabled[found["label"]] = found["value"] in ("enabled", "false")
    return services, disabled


def _hold_key(label: str) -> str:
    """The key of `label`'s hold in the core's record."""
    return f"launchd:{label}"


def _starts(label: str, disabled: Mapping[str, bool], body: Mapping | None) -> bool:
    """Whether launchd would load `label`: its override when the domain lists one, else
    whatever the plist's own `Disabled` key says."""
    return disabled.get(label, not (body and body.get("Disabled") is True))


def _started(pid: int) -> float | None:
    import psutil

    try:
        return psutil.Process(pid).create_time()
    except psutil.Error:
        return None


#: The plist keys a daemon's `start` decides; a change in these alone is login-only.
_LOGIN_KEYS = ("RunAtLoad", "KeepAlive")


def _login_only(change: UnitChange) -> bool:
    """Whether a changed daemon that stays enabled has an old plist on disk and a new
    text that differ, as parsed values, only in `_LOGIN_KEYS`. False when either can't
    be parsed."""
    import plistlib
    from xml.parsers.expat import ExpatError

    if change.kind != "daemon" or change.action != "change" or not change.paths \
            or not change.enabled or change.enabled_before is False:
        return False
    old = _load(change.paths[0])
    try:
        new = plistlib.loads((change.text or "").encode("utf-8"))
    except (ValueError, ExpatError):
        return False
    if old is None or not isinstance(new, dict):
        return False

    def rest(body: dict) -> dict:
        return {k: v for k, v in body.items() if k not in _LOGIN_KEYS}

    return old != new and rest(old) == rest(new)


def _runs_at_load(change: UnitChange) -> bool:
    """Whether a daemon's new plist text has `RunAtLoad` true."""
    import plistlib
    from xml.parsers.expat import ExpatError

    try:
        body = plistlib.loads((change.text or "").encode("utf-8"))
    except (ValueError, ExpatError):
        return False
    return isinstance(body, dict) and body.get("RunAtLoad") is True


def _keeps(change: UnitChange) -> bool:
    """A daemon with `upgrade = "keep"` that stays enabled: rewritten without a restart."""
    return (change.kind == "daemon" and change.entry.get("upgrade") == "keep"
            and change.enabled and change.enabled_before is not False)


BACKEND = LaunchdBackend()
