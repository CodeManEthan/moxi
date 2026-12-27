"""The records `moxi.units` hands back: plans, results, states and declarations."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType

#: What `plan` may decide for one unit.
ACTIONS = ("add", "change", "keep", "remove", "refuse", "skip")
#: The causes a `refuse`, `skip` or `remove` carries.
CAUSES = ("editable", "locator", "foreign", "command", "switch", "socket", "declaration",
          "nobackend", "platform")
#: A unit's kinds. A `socket` is a daemon's listening sockets, under its daemon's name. In
#: a plan it is the socket units a backend writes apart from the daemon's own file
#: (systemd's, one per address); in `status` every daemon with a `socket` has one, on every
#: backend.
KINDS = ("daemon", "timer", "socket")
#: What `status` may read for one unit.
STATES = ("active", "inactive", "failed", "missing", "nobackend", "off", "unknown")
#: Task Scheduler's own success codes, which a task's `LastTaskResult` may hold: every
#: `SCHED_S_*` code (0x41300 to 0x41308 "ready", "running", "has not yet run" and the like,
#: 0x4131B, 0x4131C, and 0x41325 "queued") lies in this band. A result that is non-zero and
#: outside it is a run that failed or was refused.
TASK_STATUS_CODES = range(0x41300, 0x41400)

_EMPTY: Mapping = MappingProxyType({})


@dataclass(frozen=True)
class UnitChange:
    """What `plan` decided for one unit of a module, and what `apply` needs to carry it out.

    `kind` is `daemon`, `timer` or `socket`. `action` is one of `ACTIONS`; `cause` says why
    for a `refuse` and a `skip` (and for a `remove` of a daemon switched off, `switch`),
    and is None otherwise. `paths` are the unit's files, in the backend's order (a systemd
    timer's `.service` then its `.timer`). `text` is the new text: one file's text, or, for
    a unit of several files, their texts joined in `paths` order; `texts` holds them one
    per path. Both are empty for a `remove`, a `skip` and a `refuse` with nothing rendered.
    `reason` is one line for a person. `foreign` is the unmarked file in the way of a
    `refuse` with cause `foreign`, which `apply(..., replace=True)` moves aside.

    A `socket` change is a daemon's whole set of socket units, `paths` in unit order (the
    first address's unit, then `-1`, `-2`, ...): `add` when none is written, `keep` when
    the written set names the same files and each is byte-equal, else `change`.
    `dropped` lists the written socket units the new render no longer names (an address
    taken out, or left out for want of IPv6), in unit order; `apply` disables each with
    `--now` and deletes it, as it does a `remove`. It is empty for every other change.

    The fields after `foreign` are for `apply` and the backends: `entry` is the
    declaration the unit was rendered from, `enabled_before` whether the written unit
    said it is enabled (None when no marked file was there), and `digest` the
    declaration digest of a switched timer (None for every other unit).
    """

    module: str
    name: str
    kind: str
    action: str
    cause: str | None
    paths: tuple[Path, ...]
    text: str | None
    reason: str
    foreign: Path | None = None
    dropped: tuple[Path, ...] = ()
    texts: tuple[str, ...] = field(default=(), repr=False)
    entry: Mapping = field(default=_EMPTY, repr=False, compare=False)
    enabled_before: bool | None = field(default=None, repr=False)
    digest: str | None = field(default=None, repr=False)
    program: tuple[str, ...] = field(default=(), repr=False, compare=False)

    @property
    def unit(self) -> str:
        """`<module>/<name>`, the unit's name in lines and records."""
        return f"{self.module}/{self.name}"

    @property
    def enabled(self) -> bool:
        """Whether the declaration lets `apply` enable and start the unit."""
        return self.entry.get("enabled", True) is not False

    @property
    def switch(self) -> str | None:
        return self.entry.get("switch")


@dataclass(frozen=True)
class Applied:
    """What `apply` did with one `UnitChange`. `ok` is False when a step failed, or the
    change is a `refuse` for any cause but `editable`; `lines` are what it printed for
    this unit."""

    change: UnitChange
    ok: bool
    lines: tuple[str, ...] = ()


@dataclass(frozen=True)
class Written:
    """The last unit text Moxi wrote for ``module/name``.

    ``digest`` identifies the declaration that produced ``text``. ``program`` is the
    program and arguments that declaration starts, without Moxi's run gate. ``at`` is
    the stored UTC write time. ``person`` is true only when a person said yes to this
    exact digest at their own terminal (``moxi install MODULE --units-only``).

    ``files`` holds each written file and its complete text for the core's restore path.
    Callers normally use the other fields. The keys the record keeps beside a row for
    the core alone (what Windows printed of a task, a launchd plist's mark that it is to
    be loaded again, how its last detached restart went) are not here.
    """

    module: str
    name: str
    kind: str
    text: str
    digest: str
    program: tuple[str, ...]
    at: str
    person: bool = False
    files: tuple[tuple[Path, str], ...] = field(default=(), repr=False, compare=False)


@dataclass(frozen=True)
class Program:
    """The program and arguments a supervisor unit would start now."""

    ref: str
    backend: str | None
    argv: tuple[str, ...] = ()
    problem: str | None = None

    @property
    def ok(self) -> bool:
        return self.problem is None


@dataclass(frozen=True)
class PutBack:
    """Files copied and restored by ``moxi.units.put_back``.

    ``copies`` are the backup paths made before any change, and ``copied`` pairs each
    with the file it is a whole copy of, ``(file, copy)``. ``restored`` are the unit
    files changed: written as recorded, or, for a drop-in the person added, removed.
    ``left`` are files Moxi could not change or read and that may still set the program,
    such as a systemd drop-in outside the person's own folders or one it can't read, and
    files a failed restore did not reach. ``problem`` names a failed read, copy, restore
    or supervisor step; a copy failure leaves every unit file unchanged. ``ok`` holds when
    nothing is left and there is no problem.
    """

    module: str
    name: str
    backend: str | None
    copies: tuple[Path, ...] = ()
    restored: tuple[Path, ...] = ()
    left: tuple[Path, ...] = ()
    problem: str | None = None
    copied: tuple[tuple[Path, Path], ...] = ()

    @property
    def ok(self) -> bool:
        return self.problem is None and not self.left


@dataclass(frozen=True)
class DiffFile:
    """One file a whole put-back would change, read by ``moxi.units.differs``.

    ``now`` is its lines as they are, None when the file is not there. ``recorded`` is
    its lines as Moxi wrote them, None for a file Moxi did not write, which the put-back
    removes (a systemd drop-in). A launchd plist's lines are ``Key=<value>``, one per
    top-level key in key order, each value in the form ``moxi.units.plist_json`` gives;
    a task's are the lines of its XML without its on and off settings.
    """

    path: Path
    now: tuple[str, ...] | None
    recorded: tuple[str, ...] | None


@dataclass(frozen=True)
class LoadTry:
    """How the last detached restart of a launchd daemon went: ``at`` the stored UTC time
    it was tried, ``ok`` whether its ``bootstrap`` loaded the plist, and ``answer`` what
    the supervisor said, or the step that failed."""

    at: str
    ok: bool
    answer: str


@dataclass(frozen=True)
class Difference:
    """What differs between a unit and what Moxi wrote of it, read by
    ``moxi.units.differs``; a whole ``put_back`` changes exactly what it names.

    ``files`` are the files the whole put-back would change. ``left`` are files it can't
    change that set the program (``PutBack.left``). ``beside`` are other files it can't
    change that apply to the unit: a systemd drop-in in the system's folders, in the
    runtime folder, or for every service or a name's beginning; they never count as a
    change. ``reload`` is set when systemd holds an older version of the unit than its
    files (``NeedDaemonReload``). ``load_again`` is set when launchd may still run what it
    loaded before a put-back wrote the plist, so a restart loads the plist again;
    ``load_try`` is how the last such restart went, when one was tried in this login.
    ``problem`` says what could not be read: what differs is then not known, and the
    whole put-back changes nothing.
    """

    module: str
    name: str
    backend: str | None
    files: tuple[DiffFile, ...] = ()
    left: tuple[Path, ...] = ()
    beside: tuple[Path, ...] = ()
    reload: bool = False
    load_again: bool = False
    load_try: LoadTry | None = None
    problem: str | None = None

    @property
    def ok(self) -> bool:
        return self.problem is None

    @property
    def changed(self) -> bool:
        """Whether a whole put-back would change a file or reload the supervisor."""
        return bool(self.files) or self.reload


@dataclass(frozen=True)
class Acted:
    """What one act (`start`, `stop`, `restart`, `enable`, `disable`, `wrap`, `unwrap`)
    did on one unit. `module` is None for a foreign unit."""

    module: str | None
    name: str
    act: str
    ok: bool
    lines: tuple[str, ...] = ()


@dataclass(frozen=True)
class Definition:
    """A unit's definition as its supervisor holds it, read by `moxi.units.definition`.

    `fields` are `(source, name, value)` triples in the order the read gives them. On
    systemd, `source` is a unit id (the timer, then each service it triggers), `name` a
    property and `value` one of its values as `systemctl show` prints it, with what
    changes at each run left out (a command's last run, a timer's next elapse). On launchd
    `source` is the label, `name` a plist key and `value` its value as canonical JSON. On
    Task Scheduler `source` is the task path, `name` is `xml` and `value` the task's XML.
    `problem` says why there is no definition (no supervisor, a unit the supervisor does
    not hold, a read that failed), and `fields` is then empty."""

    ref: str
    backend: str | None
    fields: tuple[tuple[str, str, str], ...] = ()
    problem: str | None = None

    @property
    def ok(self) -> bool:
        return self.problem is None

    @property
    def digest(self) -> str | None:
        """The sha256 of the backend, the ref and the fields as canonical JSON; None when
        there is a problem. Two reads digest the same exactly when they read the same."""
        if self.problem is not None:
            return None
        import hashlib
        import json

        text = json.dumps([self.backend, self.ref, [list(f) for f in self.fields]],
                          ensure_ascii=False, separators=(",", ":"))
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def lines(self) -> list[str]:
        """One `source: name=value` line per field, for a person."""
        return [f"{source}: {name}={value}" for source, name, value in self.fields]


@dataclass(frozen=True)
class ArmedTimers:
    """The user's timers that the supervisor currently holds armed.

    `refs` are supervisor names, sorted. `problem` says why the inventory could not be
    read in full; `refs` then holds only what was read, which may be nothing.
    """

    backend: str | None
    refs: tuple[str, ...] = ()
    problem: str | None = None

    @property
    def ok(self) -> bool:
        return self.problem is None


@dataclass(frozen=True)
class Wrapped:
    """A foreign timer's wrap drop-in, read back: the module that wrote it, its switch key
    and the run record's name."""

    module: str
    key: str
    name: str


@dataclass(frozen=True)
class TakenPath:
    """A PATH taken from the terminal record.

    `value` is the joined PATH, or None. `left_out` holds each omitted entry and the
    word for its rule, in record order. `problem` says why `value` is None. `case` is
    `record`, `unreadable` or `path` for a missing value, and None for a value.
    """

    value: str | None
    left_out: tuple[tuple[str, str], ...] = ()
    problem: str | None = None
    case: str | None = None


@dataclass(frozen=True)
class PathSource:
    """What gives units their PATH.

    `source` names it. `problem` says why Moxi cannot tell, or is None. `file` is the
    environment.d file that sets PATH, or the directory or file that cannot be read;
    it is None for every other source.
    """

    source: str
    problem: str | None = None
    file: Path | None = None


@dataclass(frozen=True)
class SearchPath:
    """The PATH a written unit starts with.

    `value` is that PATH, or None. `source` names where it came from. `problem` says why
    `value` is None, or is None. `fix` is that system's way to add a directory.
    """

    value: str | None
    source: str
    problem: str | None = None
    fix: str | None = None


@dataclass(frozen=True)
class UnitState:
    """What `status` read for one unit. `module` is None for a foreign unit.

    `state` is one of `STATES`. A timer's state is its schedule on every backend: `active`
    while the backend will run it at its next time, `inactive` when it won't, `failed` only
    when the schedule itself failed (a systemd `.timer` in `failed`), never because of a run.
    `unknown` means the supervisor read that covers the unit failed, on any backend, with
    the failure in `detail`; a foreign daemon of Task Scheduler may still have `enabled` and
    `held` then, from its task XML. `since` is a wall-clock time. `log` is the hint for reading
    the unit's output (`journalctl --user -u <unit>`, a log file's path), or None.
    `enabled` is whether it starts at login or on schedule, None when the backend cannot
    say. `held` is set only for a foreign daemon: whether a hold `moxi.units.hold` placed
    keeps its next start from using a changed definition, or None when it cannot be read.
    A daemon a person disabled is not held, and neither is one a person enabled since,
    nor one whose hold was never placed.
    `wrapped` is set only for a foreign timer that a module wrapped.

    A daemon with a `socket` has a second state, kind `socket`, under its name, right
    after its own, on every backend. On systemd it reads the daemon's socket units:
    `active` when every one is active, `failed` when one has failed (each failed unit
    named in `detail`), else `inactive` (naming the units not active), and `missing` when
    none is written; `since` is the latest of their activation times, `pid` None, and
    `enabled` True when every unit is enabled, False when one is disabled, else None. Under
    `start = "connection"` such a daemon's service has no install section and reads
    `static`, so its own `enabled` is its socket's; under `start = "login"` its service
    keeps its install section, and its own `enabled` is the service's, as any daemon's.
    On launchd the socket state is the daemon's job's: `active` while it
    is loaded (launchd then holds its sockets, with the daemon running or not), else
    `inactive` with its plist there and `missing` without; launchd says nothing of a
    socket it could not bind, so it is never `failed` there. On Task Scheduler it is
    `off`: the socket is skipped on Windows and the daemon binds its own. Wherever the
    daemon is `off` or `nobackend`, so is its socket. A daemon's own state is its
    process's, so one idle under a listening socket reads `inactive`: read its socket
    state beside it before calling it down.

    `epoch` is set on a systemd socket state only, and only while it is `active`:
    `<unit>=<InvocationID>` for each socket unit, in unit order, joined by `,`. systemd
    gives a unit a new `InvocationID` each time it starts, so the epoch changes exactly
    when a socket unit starts again. It is None for every other state and kind, and on
    launchd and Task Scheduler.

    `triggers` is set on a systemd timer's state only, marked or foreign: the unit its
    `.timer`'s `Triggers` names, read in the same `show` as its state, so it costs no
    call. A marked timer's is `<stem>.service`; a foreign one's is the unit its `Unit=`
    names, or the service of its own name when it names none. systemd lets a timer name
    one unit and ignores a second `Unit=`, so this is one name. It is None for a daemon
    and a socket; for a timer that is `missing` (systemd shows an empty `Triggers` for a
    unit it does not hold), `unknown` (nothing was read), `off` or `nobackend` (no read
    was made), or whose `Triggers` is empty; and always on launchd and Task Scheduler,
    where a label or a task is its own job with no second unit. When the `show` of the
    unit a foreign timer names fails after its `.timer` was read, `triggers` is still
    set and `last` is None.

    `last` is how the unit's last run went, None when nothing is known. Its keys at the top
    level are the gate's newest run line (`unit`, `at`, `seconds`, `result`, `exit`), the
    same on every backend, present for a marked unit (and a wrapped foreign timer) once
    the gate has run it. The supervisor's own last result, where it has one, is beside
    them under `"supervisor"`, in each backend's shape:

        systemd       a timer's service: {"result": Result, "status": ExecMainStatus}
                      (strings, as `systemctl show` prints them)
        launchd       a timer: {"status": last exit status} (an int, or None)
        Task Scheduler  a foreign task: {"last_run": LastRunTime, "last_result":
                      LastTaskResult} (Task Scheduler's own status codes, such as
                      0x41303 for "has not yet run", are among its values)

    A foreign Task Scheduler task read as a daemon (`status(..., kinds=...)`) keeps that
    `{"last_run", "last_result"}` entry. Any other daemon has no `"supervisor"` entry, nor
    does a marked Task Scheduler unit. To tell
    whether a timer's last run failed the same way on every backend, read the run line
    (`exit`, `result`), as the doctor does, or `last_runs`.

    `pause` is set on a timer's state, marked or a wrapped foreign one, while an entry of
    its pause record stands or the record can't be read (`moxi.units.pause_of`, under the
    record name its gate's run lines carry: the wrap's for a wrapped timer); else None.

    `ended` and `exit` are set only on a daemon that is not `active`. `ended` is when it
    last stopped running, wall-clock seconds; `exit` what its last process exited with, 128
    + the signal for one a signal ended, as a run line's `exit` is. `exit` is a code only
    when a process ran and ended with it, never a supervisor's own error code. Each is None
    where the system doesn't say it:

        systemd       `InactiveEnterTimestamp`, and `ExecMainStatus` (128 + it for
                      `ExecMainCode` 2 or 3); both None when `ExecMainCode` is 0 (nothing
                      ran, such as a skipped condition), and `exit` None for one of
                      systemd's own codes (`SYSTEMD_EXIT_CODES`)
        launchd       `ended` None (the domain print gives no time); `exit` the last exit
                      status, 128 + the signal for a negative one, None for 78, which
                      launchd gives a program it could not start
        Task Scheduler  Moxi's daemon: the gate's newest run line's `at` + `seconds` and its
                      `exit` (None on a `not-started` line), both None unless that line is
                      the last run's: not older than the task's `LastRunTime`, and no
                      runtime file left naming a process started after it ended. A foreign
                      task: `ended` None, `exit` its `LastTaskResult` when that is a failure
                      and not Task Scheduler's own (`0x000413..`, `0x8004....`, `0x8007....`)

    `next_run` is set only on a timer that will fire, wall-clock seconds: on systemd one
    that is `active` (the earlier of `NextElapseUSecRealtime` and
    `NextElapseUSecMonotonic`), on launchd and Task Scheduler one that is `active` and
    `enabled` (launchd from the plist's `StartCalendarInterval`, None with a
    `StartInterval`; Task Scheduler its `NextRunTime`). It is None where the system can't
    say. A monotonic one is worked out anew at each read, so it may move by a part of a
    second between reads.
    """

    module: str | None
    name: str
    kind: str
    backend: str | None
    state: str
    pid: int | None = None
    since: float | None = None
    last: Mapping | None = None
    detail: str = ""
    log: str | None = None
    enabled: bool | None = None
    wrapped: Wrapped | None = None
    epoch: str | None = None
    triggers: str | None = None
    held: bool | None = None
    pause: Pause | None = None
    ended: float | None = None
    exit: int | None = None
    next_run: float | None = None


@dataclass(frozen=True)
class TimerSchedule:
    """A timer's schedule as its supervisor holds it, read by `moxi.units.schedule`, with
    what is switched off left out.

    `every` (`"15m"`, `"2h"`), `at` (`"HH:MM"` local times, sorted) and `days` (`mon`..`sun`
    in week order, empty for every day) are in the form a declaration uses, and set only
    when the triggers that are on say exactly that. Else `text` is the system's own words,
    on systemd only (each `OnCalendar=` spec, or `<Name>=<length>` for a monotonic one,
    joined by `, `). With neither the schedule is not known in either form. `problem` says
    why nothing could be read (no supervisor, a unit the supervisor doesn't hold, a failed
    read)."""

    ref: str
    backend: str | None
    every: str | None = None
    at: tuple[str, ...] = ()
    days: tuple[str, ...] = ()
    text: str | None = None
    problem: str | None = None


@dataclass(frozen=True)
class LogLine:
    """One whole line of a unit's log, read by `moxi.units.log_lines`: its `text`, with
    colour codes and control characters taken out, and `at`, when the supervisor wrote it
    (wall-clock seconds; None where the log keeps no times, a file's). `too_long` marks a
    journal entry too long to be given, whose `text` is empty."""

    text: str
    at: float | None = None
    too_long: bool = False


@dataclass(frozen=True)
class LogLines:
    """The newest lines of a unit's log, oldest first, read by `moxi.units.log_lines`.
    `ref` is the module's `<module>/<name>` or the foreign ref asked for. `problem` says
    why fewer lines, or none, could be read (no supervisor, a unit that has no log here,
    a log that is not a regular file, a failed read, a last line too long to read whole),
    beside the lines that were."""

    ref: str
    backend: str | None
    lines: tuple[LogLine, ...] = ()
    problem: str | None = None


@dataclass(frozen=True)
class Pause:
    """How a timer's pause record reads (`moxi.units.pause_of`). `level` is `off` while
    only timed entries stand, `warn` while a kept one does, and `fail` when the record
    can't be read. `text` says each standing entry, joined by `; `: `paused until <time>
    by NAME` or `kept off by NAME: WHY`, or why the record can't be read. `file` is the
    record's path; `entries` the standing entries, empty for `fail`."""

    level: str
    text: str
    file: str
    entries: tuple[Mapping, ...] = ()


@dataclass(frozen=True)
class Declarations:
    """A module's merged declarations: `DAEMONS` and `TIMERS`, with what `UNITS_FROM`
    returned, each a read-only table of name to entry.

    `rejected` maps `(kind, name)` to the reason for every run-time entry that failed its
    checks (`kind` "daemon" or "timer"); `plan` refuses each one. It also holds
    `("health", key)` for a `HEALTH` key that names no daemon of the merged set, which
    `plan` leaves alone and the doctor shows.
    """

    module: str
    daemons: Mapping[str, Mapping]
    timers: Mapping[str, Mapping]
    rejected: Mapping[tuple[str, str], str] = _EMPTY


class DeclarationError(Exception):
    """A module's `UNITS_FROM` target raised, did not finish in time, or returned something
    other than a table of daemons and timers. `text` says which, for a line."""

    def __init__(self, module: str, text: str):
        super().__init__(f"{module}: UNITS_FROM failed: {text}")
        self.module = module
        self.text = text


@dataclass(frozen=True)
class Stopped:
    """One backend unit that `stop(..., stopped=...)` stopped, so `resume` can start it
    again. `unit` is the backend's exact id; `marked` whether it carried the module's mark.
    `token` is issued by `stop` in this process; `resume` acts only on an entry whose
    token is still outstanding."""

    module: str
    name: str
    unit: str
    backend: str
    marked: bool
    token: object = field(default=None, repr=False, compare=False)
