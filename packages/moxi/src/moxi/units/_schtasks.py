"""The Windows Task Scheduler backend: `schtasks.exe` with a task XML, no pywin32.

Each unit is one task, `\\Moxi\\<module>-<name>`, registered from an XML file the core
keeps as `STATE/moxi/units/<module>-<name>.xml` (UTF-16 with a byte-order mark). That
file is what `plan` compares, so `plan` reads no supervisor. A home given by `MOXI_HOME`
puts its tasks in a folder of its tag, `\\Moxi\\<tag>\\<module>-<name>`
(`moxi.units.home_tag`); its XML, runtime files and logs are under its own roots already.
The mark is the `\\Moxi\\` folder together with the XML's `<Source>moxi unit:
<module>/<name></Source>` line.

`task_xml` writes the XML of every task the core registers: these declared units', and
the one-command timers `moxi.units.register_task` registers (`moxi.units._task`), which
take their triggers from the same `_triggers`.

The action is the gate under a window-less interpreter, so no console window opens at
logon: `pythonw.exe -P -m moxi run --record <module>/<name> --log <log> ... --
<command>`.
A task has no environment of its own, so a tagged home's gate is given `--home <path>`, the
home's real path, and sets `MOXI_HOME` for itself and the command.
A task's PATH is the user's stored environment: the system PATH then the user PATH from
the registry, read at each start, so Moxi writes none.
A daemon's task starts at logon and its gate runs with `--restart` and `--runtime`; a
timer's task fires on a time or calendar trigger and its gate runs with `--if` when the
timer has a switch. A daemon's `socket` is skipped here, with one line, and the daemon runs
without it.

Task Scheduler prints a task its own way, with more than it was given, so Moxi's own XML
is never compared with what it prints. Right after each `/create` of a module's task (an
install, a put-back), the task is read again (`/query /tn <task> /xml`) and that text is
kept in the unit's row of the write record (`moxi.units._written`, `printed`);
`moxi.units.differs` reads a task as changed when it no longer prints so, apart from its
on and off settings. A task with no such text is read by its program alone, and gets the
text when it is next registered. A read that fails after a `/create` keeps no text, and
is no failure of the registering. A put-back registers the recorded task with the on and
off of the task and of each of its triggers as the task has them now; that text also
tells each recorded trigger's counterpart in the task now (`_with_trigger_switches`).

Reading state: one `schtasks /query /fo csv /nh`, read by position (its status column is
translated, so its text is never read), plus the gate's runtime file
`RUNTIME/moxi/units/<module>-<name>.json` (`{"pid", "started"}`), which names the running
daemon. A task's `enabled`, and a foreign task's state and last result, come from the
fence's one PowerShell read (`Get-ScheduledTask` with `Get-ScheduledTaskInfo`, as JSON).

A marked daemon may name a `stop_command`. Before Task Scheduler's hard `/end`, the
backend runs that command and gives it a bounded wait; `/end` remains the backstop. This
is how a daemon that has a private control channel can finish its own drain on Windows.

A foreign task is read and acted on as a timer unless its caller says it is a daemon
(`foreign(ref, fence, kind="daemon")`). Read as a daemon it is `active` only while its
`State` is `Running`, and `failed` when it reads `Ready` with a last result outside
Task Scheduler's success band (`TASK_STATUS_CODES`). Task Scheduler sees only the
action's own process, so a task whose action starts a program and exits reads `inactive`
while that program runs: such a task is a timer. Its acts read the task around `/run`
and `/end`, which return before `State` changes (see `_act_foreign_daemon`). For the same
reason, removing a task reads it after its `/end` and deletes it only once it has stopped
or `SETTLE_SECONDS` have passed (see `_remove`).
"""

from __future__ import annotations

import csv
import json
import math
import os
import re
import subprocess
import time
import xml.etree.ElementTree as ET
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace as _replaced
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape

from ..paths import HOME_ENV
from . import _state
from ._backend import ApplyIO, ReadError, Rendered, RenderError, Schedule, Spec, UnitRef
from ._fence import Fence, Ran, default_runner, task_refs_env
from ._hold import place, settle_hold, take_off
from ._home import home_tag
from ._logs import file_lines
from ._types import (
    TASK_STATUS_CODES, Acted, ArmedTimers, DeclarationError, Definition, DiffFile, Difference,
    PathSource, Program, PutBack, SearchPath, UnitChange, UnitState, Wrapped, Written)

#: A SID as text, the form Task Scheduler usually keeps a principal in.
_SID = re.compile(r"S-1(-[0-9]+)+", re.IGNORECASE)
#: The task folder that is moxi's namespace on this backend.
TASK_DIR = "\\Moxi\\"
#: The registry key holding the system PATH.
SYSTEM_PATH_KEY = r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"
#: The registry key holding the user's PATH.
USER_PATH_KEY = "Environment"
#: The XML's namespace.
NS = "http://schemas.microsoft.com/windows/2004/02/mit/task"
#: The schedule's anchor: a fixed day in the past, local time.
ANCHOR = "2000-01-01"
#: How long an act on a foreign daemon task waits for the task's `State` to follow a
#: `/run` or an `/end`, and the removal of a task for its `/end`, and how often each
#: reads the task meanwhile, in seconds.
SETTLE_SECONDS = 5.0
SETTLE_EVERY = 0.25
#: How long a daemon's optional stop command gets before Task Scheduler's `/end` follows.
STOP_COMMAND_WAIT_S = 30.0

_MARK = re.compile(r"<Source>\s*moxi unit: ([^<\s]+)\s*</Source>")
_SETTINGS = re.compile(r"<Settings>(.*?)</Settings>", re.S)
_DAY_NAMES = {"mon": "Monday", "tue": "Tuesday", "wed": "Wednesday", "thu": "Thursday",
              "fri": "Friday", "sat": "Saturday", "sun": "Sunday"}


def _definition_xml(text: str) -> str:
    """Task XML without the settings that turning the task or a trigger on and off
    changes. If Task Scheduler prints malformed XML, keep the normalized text so the
    definition still records what it printed."""
    parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True, insert_pis=True))
    try:
        root = ET.fromstring(text, parser=parser)
    except ET.ParseError:
        return text
    for parent in root.iter():
        parent_name = _xml_name(parent.tag)
        if parent_name != "Settings" and not parent_name.endswith("Trigger"):
            continue
        previous = None
        for child in list(parent):
            if _xml_name(child.tag) == "Enabled":
                if previous is None:
                    parent.text = child.tail
                else:
                    previous.tail = child.tail
                parent.remove(child)
            else:
                previous = child
    namespace = root.tag[1:].partition("}")[0] if root.tag.startswith("{") else None
    if namespace == NS:
        ET.register_namespace("", NS)
    return ET.tostring(root, encoding="unicode")


def _xml_enabled(root: ET.Element) -> bool:
    """Whether task XML has the task turned on: its `Settings`' own `Enabled`, on when it
    names none."""
    flags = [(setting.text or "").strip().lower() for part in root
             if _xml_name(part.tag) == "Settings" for setting in part
             if _xml_name(setting.tag) == "Enabled"]
    return not any(flag in ("false", "0") for flag in flags)


def _printed(text: str) -> str | None:
    """Task XML as `schtasks /query /xml` printed it, made comparable: its line ends as
    `\n`, its XML declaration (whose encoding names the pipe's, not the task's) and outer
    blank space taken off; None when it holds no XML that parses."""
    text = re.sub(r"\r+\n?", "\n", text.lstrip("\ufeff")).strip()
    text = re.sub(r"\A<\?xml[^>]*\?>\s*", "", text)
    try:
        ET.fromstring(text)
    except ET.ParseError:
        return None
    return text


def _switch(text: str) -> bool | None:
    """Whether printed task XML has the task turned on (`_xml_enabled`); None when it
    doesn't parse."""
    found = _printed(text)
    return None if found is None else _xml_enabled(ET.fromstring(found))


def _switched(text: str, *, enabled: bool) -> str:
    """Moxi's task XML with its `Settings`' own `Enabled` set to `enabled`."""
    value = "true" if enabled else "false"
    found = _SETTINGS.search(text)
    if found is None:
        return text
    inner = found.group(1)
    if re.search(r"<Enabled>[^<]*</Enabled>", inner):
        inner = re.sub(r"<Enabled>[^<]*</Enabled>", f"<Enabled>{value}</Enabled>", inner,
                       count=1)
    else:
        inner = f"\n    <Enabled>{value}</Enabled>" + inner
    return text[:found.start(1)] + inner + text[found.end(1):]


def _xml_triggers(text: str | None) -> list[ET.Element] | None:
    """The triggers of printed task XML, in order; None when it doesn't parse."""
    found = None if text is None else _printed(text)
    if found is None:
        return None
    return [trigger for part in ET.fromstring(found) if _xml_name(part.tag) == "Triggers"
            for trigger in part if _xml_name(trigger.tag)]


def _trigger_on(trigger: ET.Element) -> bool:
    """Whether a trigger is turned on: its own `Enabled`, on when it names none."""
    flags = [(child.text or "").strip().lower() for child in trigger
             if _xml_name(child.tag) == "Enabled"]
    return not any(flag in ("false", "0") for flag in flags)


def _trigger_key(trigger: ET.Element) -> str:
    """A trigger as text without its own `Enabled` and without blank space between its
    elements, so that two printings of one trigger compare equal."""
    import copy

    found = copy.deepcopy(trigger)
    for child in [child for child in found if _xml_name(child.tag) == "Enabled"]:
        found.remove(child)
    for node in found.iter():
        if node.text is not None and not node.text.strip():
            node.text = None
        if node.tail is not None and not node.tail.strip():
            node.tail = None
    found.tail = None
    return ET.tostring(found, encoding="unicode")


def _counterparts(kinds: Sequence[str], keys: Sequence[str] | None,
                  now: Sequence[ET.Element]) -> list[int | None]:
    """For each trigger then (its kind, and its `_trigger_key` or None for none), the
    place of its counterpart among the triggers `now`, or None for none. Equal ones pair
    first; the rest pair in order within the same kind."""
    now_kinds = [_xml_name(trigger.tag) for trigger in now]
    now_keys = [_trigger_key(trigger) for trigger in now]
    pairs: list[int | None] = [None] * len(kinds)
    used: set[int] = set()

    def first(match: Callable[[int], bool]) -> int | None:
        found = next((place for place in range(len(now)) if place not in used
                      and match(place)), None)
        if found is not None:
            used.add(found)
        return found

    for place, key in enumerate(keys or ()):
        pairs[place] = first(lambda other, key=key: now_keys[other] == key)
    for place, kind in enumerate(kinds):
        if pairs[place] is None:
            pairs[place] = first(lambda other, kind=kind: now_kinds[other] == kind)
    return pairs


_TRIGGERS = re.compile(r"<Triggers>(.*?)</Triggers>", re.S)
_TRIGGER = re.compile(r"<(\w*Trigger)\b[^>]*?(?:/>|>.*?</\1>)", re.S)
_TRIGGER_ENABLED = re.compile(r"<Enabled>([^<]*)</Enabled>")
#: The elements every trigger may hold before its own `Enabled`, in the schema's order.
_TRIGGER_BASE = re.compile(
    r"</(?:Repetition|StartBoundary|EndBoundary|ExecutionTimeLimit)>"
    r"|<(?:Repetition|StartBoundary|EndBoundary|ExecutionTimeLimit)\b[^>]*/>")


def _trigger_switched(text: str, *, enabled: bool) -> str:
    """One trigger of Moxi's task XML with its own `Enabled` set to `enabled`."""
    value = "true" if enabled else "false"
    if _TRIGGER_ENABLED.search(text):
        return _TRIGGER_ENABLED.sub(f"<Enabled>{value}</Enabled>", text, count=1)
    if text.endswith("/>"):
        kind = re.match(r"<(\w+)", text).group(1)
        return f"{text[:-2].rstrip()}><Enabled>{value}</Enabled></{kind}>"
    ends = [found.end() for found in _TRIGGER_BASE.finditer(text)]
    at = max(ends) if ends else text.index(">") + 1
    return f"{text[:at]}<Enabled>{value}</Enabled>{text[at:]}"


def _with_trigger_switches(text: str, printed: str | None, current: str) -> str:
    """Moxi's task XML `text` with each trigger turned on or off as its counterpart in
    the task printed now (`current`). Counterparts are found between the text Task
    Scheduler printed right after the task was registered (`printed`, whose triggers are
    `text`'s in order) and `current` (`_counterparts`); with no such text, or one whose
    triggers aren't `text`'s, `text`'s triggers pair with `current`'s in order within the
    same kind. A trigger with no counterpart is left as it is."""
    block = _TRIGGERS.search(text)
    now = _xml_triggers(current)
    if block is None or not now:
        return text
    spans = list(_TRIGGER.finditer(block.group(1)))
    kinds = [span.group(1) for span in spans]
    then = _xml_triggers(printed)
    keys = None
    if then is not None and [_xml_name(trigger.tag) for trigger in then] == kinds:
        keys = [_trigger_key(trigger) for trigger in then]
    inner, last = [], 0
    for span, pair in zip(spans, _counterparts(kinds, keys, now), strict=True):
        part = span.group(0)
        if pair is not None:
            found = _TRIGGER_ENABLED.search(part)
            recorded = found is None or found.group(1).strip().lower() not in ("false", "0")
            if _trigger_on(now[pair]) != recorded:
                part = _trigger_switched(part, enabled=not recorded)
        inner += [block.group(1)[last:span.start()], part]
        last = span.end()
    inner.append(block.group(1)[last:])
    return text[:block.start(1)] + "".join(inner) + text[block.end(1):]


def _create_from(task: str, text: str, fence: Fence) -> Ran:
    """Register `text` as `task` from a temporary UTF-16 file, removed afterwards."""
    import tempfile

    fd, name = tempfile.mkstemp(prefix="moxi-task-", suffix=".xml")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(text.encode("utf-16"))
        return fence.run("/create", task, name)
    finally:
        try:
            os.unlink(name)
        except OSError:
            pass


def _xml_scheduled(root: ET.Element) -> bool:
    """Whether task XML has a trigger that fires at a time, turned on or not."""
    return any(_xml_name(trigger.tag) in ("TimeTrigger", "CalendarTrigger")
               for part in root if _xml_name(part.tag) == "Triggers" for trigger in part)


def _xml_name(tag) -> str:
    """An ElementTree tag's local name, or empty for a comment or instruction."""
    return tag.rpartition("}")[2] if isinstance(tag, str) else ""


def _task_argv(text: str) -> tuple[str, ...] | None:
    """The first Exec action's command and Windows-split arguments."""
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return None
    action = next((node for node in root.iter() if _xml_name(node.tag) == "Exec"), None)
    if action is None:
        return None
    fields = {_xml_name(node.tag): node.text or "" for node in action}
    command = fields.get("Command")
    if not command:
        return None
    return (command, *_windows_argv(fields.get("Arguments", "")))


def _windows_argv(line: str) -> tuple[str, ...]:
    """Split the command line form emitted by ``subprocess.list2cmdline``."""
    out: list[str] = []
    word: list[str] = []
    have = quoted = False
    place = 0
    while place < len(line):
        char = line[place]
        if char == "\\":
            end = place
            while end < len(line) and line[end] == "\\":
                end += 1
            count = end - place
            if end < len(line) and line[end] == '"':
                word.append("\\" * (count // 2))
                if count % 2:
                    word.append('"')
                    end += 1
                place, have = end, True
                continue
            word.append("\\" * count)
            place, have = end, True
            continue
        if char == '"':
            quoted, have = not quoted, True
        elif char in " \t" and not quoted:
            if have:
                out.append("".join(word))
            word, have = [], False
        else:
            word.append(char)
            have = True
        place += 1
    if have:
        out.append("".join(word))
    return tuple(out)


class SchtasksBackend:
    """The `Backend` protocol over Task Scheduler.

    `user` is the account the tasks run as and log on with, `DOMAIN\\user`; it is read
    from this process's token when first needed unless given. `sid` is that account's SID,
    read the same way, and `lookup_sid` gives the SID of an account name, or None for one
    that can't be resolved (`moxi._win.account_sid`). `task_dir` is the task
    folder (`\\Moxi\\`; a proof row uses another). `clock` (seconds, monotonic) and
    `sleep` time the reads an act on a foreign daemon task, or the removal of a task,
    makes while it waits for `State` to follow; a test passes its own so nothing waits.
    `registry` is `winreg` or a stand-in with `OpenKey`, `QueryValueEx`,
    `ExpandEnvironmentStrings`, `HKEY_LOCAL_MACHINE`, `HKEY_CURRENT_USER` and
    `REG_EXPAND_SZ`.
    """

    name = "schtasks"
    supervisor = "schtasks"
    encoding = "utf-16"
    sockets = "none"

    def __init__(self, *, user: str | None = None, sid: str | None = None,
                 lookup_sid: Callable[[str], str | None] | None = None,
                 task_dir: str = TASK_DIR,
                 clock: Callable[[], float] | None = None,
                 sleep: Callable[[float], object] | None = None, registry=None):
        self._user = user
        self._sid = sid
        self._lookup_sid = lookup_sid
        self.task_dir = task_dir
        self._clock = clock or time.monotonic
        self._sleep = sleep or time.sleep
        self.registry = registry

    # -- where things are ------------------------------------------------------------------

    def path_source(self) -> PathSource:
        """The registry PATH Task Scheduler reads at each start."""
        return PathSource("the registry: your system then user PATH, read at each start")

    def split_path(self, text: str) -> tuple[None, str]:
        """Task XML carries no PATH of its own."""
        return None, text

    def _reg(self):
        if self.registry is None:
            import winreg

            self.registry = winreg
        return self.registry

    def registry_path(self) -> str | None:
        """The system then user Path values from the registry, expanded and joined."""
        reg = self._reg()
        values = []
        for root, key_name in ((reg.HKEY_LOCAL_MACHINE, SYSTEM_PATH_KEY),
                               (reg.HKEY_CURRENT_USER, USER_PATH_KEY)):
            try:
                key = reg.OpenKey(root, key_name)
                value, value_type = reg.QueryValueEx(key, "Path")
            except OSError:
                continue
            if value_type == reg.REG_EXPAND_SZ:
                value = reg.ExpandEnvironmentStrings(value)
            values.append(value)
        return ";".join(values) if values else None

    def search_path(self, module: str, name: str, kind: str, fence: Fence) -> SearchPath:
        """The registry PATH a written task reads at its next start."""
        from . import _path

        if not self.files(module, name, kind)[0].exists():
            return SearchPath(None, "", _path.NOT_INSTALLED)
        value = self.registry_path()
        if value is None:
            return SearchPath(None, "the registry",
                              "the registry holds no Path value, system or user")
        return SearchPath(
            value, "the registry: your system then user PATH, read at each start", None,
            "add the folder to your user PATH in Windows' Environment Variables settings; "
            "the next run reads it, with no reinstall")

    def task(self, module: str, name: str) -> str:
        """The task's path, `\\Moxi\\<module>-<name>`, or `\\Moxi\\<tag>\\<module>-<name>`
        for a tagged home."""
        return f"{self.home_dir()}{module}-{name}"

    def home_dir(self) -> str:
        """The folder this home's tasks are in: the folder itself, or its subfolder of
        this home's tag."""
        tag = home_tag()
        return self.task_dir if tag is None else f"{self.task_dir}{tag}\\"

    @staticmethod
    def xml_path(module: str, name: str) -> Path:
        """Where the task's XML is kept: `STATE/moxi/units/<module>-<name>.xml`."""
        from .. import paths

        return paths.core().state_dir() / "units" / f"{module}-{name}.xml"

    @staticmethod
    def runtime_file(module: str, name: str) -> Path:
        """The gate's runtime file for a daemon: `RUNTIME/moxi/units/<module>-<name>.json`."""
        from .. import paths

        return paths.core().runtime_dir() / "units" / f"{module}-{name}.json"

    @staticmethod
    def log_path(module: str, name: str) -> Path:
        """The gate's `--log` file: `STATE/<module>/logs/<name>.log`."""
        from .. import paths

        return paths.Layout(module).state_dir() / "logs" / f"{name}.log"

    def user(self) -> str:
        if self._user is None:
            self._user = _account()
        return self._user

    def sid(self) -> str:
        """The SID of this process's account; `OSError` when the token can't be read."""
        if self._sid is None:
            from .. import _win

            self._sid = _win.user_sid()
        return self._sid

    def _principal_sid(self, user_id: str) -> str | None:
        """The SID of a task principal's `UserId`, which is a SID or an account name; None
        for a name that can't be resolved."""
        if _SID.fullmatch(user_id):
            return user_id
        if self._lookup_sid is not None:
            return self._lookup_sid(user_id)
        from .. import _win

        return _win.account_sid(user_id)

    # -- writing ---------------------------------------------------------------------------

    def render(self, spec: Spec) -> tuple[Rendered, ...]:
        from .. import paths

        pythonw = paths.python().parent / "pythonw.exe"
        if not pythonw.is_file():
            raise RenderError("command", f"no pythonw.exe beside {paths.python()}; a task "
                                         "runs the gate under it so no window opens")
        daemon = spec.kind == "daemon"
        log = self.log_path(spec.module, spec.name)
        gate = ["-P", "-m", "moxi", "run"]
        home = dict(spec.env).get(HOME_ENV)
        if home:
            gate += ["--home", home]
        if not daemon and spec.switch:
            gate += ["--if", f"{spec.module}.{spec.switch}"]
        gate += ["--record", spec.unit, "--log", str(log)]
        if daemon:
            gate += ["--restart", "--runtime"]
        if spec.stop == "process":  # its detached children may leave the gate's job
            gate += ["--stop", "process"]
        gate += ["--", *spec.command]
        user = self.user()
        triggers = ([f"    <LogonTrigger><Enabled>true</Enabled><UserId>{escape(user)}"
                     "</UserId></LogonTrigger>"] if daemon
                    else _triggers(spec.schedule, spec.unit))
        settings = [
            "    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>",
            "    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>",
            "    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>",
            "    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>",
        ]
        if daemon:
            settings.append("    <RestartOnFailure><Interval>PT1M</Interval><Count>999</Count>"
                            "</RestartOnFailure>")
        settings += ["    <StartWhenAvailable>false</StartWhenAvailable>",
                     f"    <Enabled>{'true' if spec.enabled else 'false'}</Enabled>"]
        text = task_xml(source=f"moxi unit: {spec.unit}",
                        description=f"Moxi {spec.module}: {spec.doc}", user=user,
                        triggers=triggers, settings=settings, command=[str(pythonw), *gate],
                        cwd=spec.cwd)
        return (Rendered(spec.kind, ((self.xml_path(spec.module, spec.name), text),)),)

    def mark(self, text: str) -> str | None:
        found = _MARK.search(text)
        return found.group(1) if found else None

    def enabled(self, text: str) -> bool:
        settings = _SETTINGS.search(text)
        return not (settings and re.search(r"<Enabled>\s*false\s*</Enabled>",
                                           settings.group(1)))

    def socket_files(self) -> tuple[tuple[Path, str, tuple[tuple[str, int], ...]], ...]:
        """None: Task Scheduler writes no socket, and each daemon binds its own."""
        return ()

    def marked(self, module: str) -> tuple[UnitRef, ...]:
        task_dir = self.xml_path(module, "x").parent
        out = []
        for path in sorted(task_dir.glob(f"{module}-*.xml")):
            try:
                text = path.read_bytes().decode(self.encoding, errors="replace")
            except OSError:
                continue
            mark = self.mark(text)
            if not mark or mark.partition("/")[0] != module:
                continue
            name = mark.partition("/")[2]
            if path.name != f"{module}-{name}.xml":
                continue
            kind = "daemon" if "<LogonTrigger>" in text else "timer"
            out.append(UnitRef(module, name, kind, (self.task(module, name),), (path,),
                               self.enabled(text)))
        return tuple(out)

    def apply(self, changes: Sequence[UnitChange], *, restart: bool, io: ApplyIO) -> None:
        fence = io.fence
        for change in changes:
            if change.action == "remove":
                self._remove(change, io)
        for change in changes:
            if change.action in ("add", "change"):
                self._write(change, io)
        if restart:
            daemons = [c for c in changes if c.action == "keep" and c.kind == "daemon"
                       and c.enabled and c.entry.get("upgrade", "restart") == "restart"]
            try:
                running = self.running([self.task(c.module, c.name) for c in daemons],
                                       fence)
            except ReadError as exc:
                for change in daemons:
                    io.fail(change, exc.ran)
                return
            for change in daemons:
                task = self.task(change.module, change.name)
                if task not in running:
                    continue
                ran = self._stop_change(change, io, check_idle=True)
                if not ran.ok:
                    io.fail(change, ran)
                    continue
                ran = fence.run("/run", task)
                if not ran.ok:
                    io.fail(change, ran)

    def _remove(self, change: UnitChange, io: ApplyIO) -> None:
        """End the task, wait up to `SETTLE_SECONDS` for it to stop reading `Running`,
        then delete it and drop its XML.

        `/end` returns before `State` changes, and the gate's processes hold the
        module's files (its `.exe` shims, its database, its logs) until they exit, so an
        uninstall's later steps wait on this one. A task that still reads `Running` at the
        deadline is deleted anyway, with a line saying so; one that isn't running costs
        one read. When the read fails (no PowerShell, an error, or the task not found by
        it) the task is deleted without a wait, with a line saying why."""
        task = self.task(change.module, change.name)
        self._stop_change(change, io)  # a task that is not running is no failure here
        settled, info, why = self._settle(
            task, io.fence, lambda read: read.get("state") != "Running")
        if info is None:
            io.say(change, f"{task}'s state couldn't be read ({why}); deleted without "
                           "waiting for it to stop, so its processes may still hold "
                           "their files")
        elif not settled:
            io.say(change, f"{task} still runs {SETTLE_SECONDS:g} s after /end; deleted "
                           "anyway, so its processes may still hold their files")
        ran = io.fence.run("/delete", task)
        if not ran.ok and self._listed(task, io.fence) is not False:
            from . import write_fix
            io.fail(change, ran, "the task is left in place; fix the cause and run "
                                 f"`{write_fix(change.module)}`")
            return
        io.delete(change)

    def _write(self, change: UnitChange, io: ApplyIO) -> None:
        fence = io.fence
        task = self.task(change.module, change.name)
        daemon = change.kind == "daemon"
        changed = change.action == "change"
        disabling = changed and not change.enabled and change.enabled_before is not False
        keep = (daemon and changed and change.enabled and change.enabled_before is not False
                and change.entry.get("upgrade", "restart") == "keep")
        if changed and not keep and not disabling:
            self._stop_change(change, io)  # ended so the new task starts clean; idle is fine
        log = self.log_path(change.module, change.name).parent
        try:
            from .. import files

            files.private_dir(log)
        except OSError as exc:
            io.say(change, f"{change.unit}: its log folder {log} could not be made: {exc}")
        io.write(change)
        if daemon and change.entry.get("socket"):
            io.say(change, f"{change.unit}: its socket is skipped on Windows; the daemon "
                           "runs without it")
        ran = fence.run("/create", task, str(change.paths[0]))
        if not ran.ok:
            io.fail(change, ran)
            return
        self._keep_printed(change.module, change.name, task, fence)
        if not change.enabled:
            if disabling and daemon:
                ran = self._stop_change(change, io, check_idle=True)
                if not ran.ok:
                    io.fail(change, ran)
            return
        if keep:
            io.say(change, f"{task} rewritten; the new code runs from its next start")
            return
        if daemon:
            ran = fence.run("/run", task)
            if not ran.ok:
                io.fail(change, ran)

    # -- acting and reading ----------------------------------------------------------------

    def own(self, ref: str) -> bool:
        path = _path(ref).casefold()
        return path.startswith(TASK_DIR.casefold()) or path.startswith(self.task_dir.casefold())

    def foreign(self, ref: str, fence: Fence | None, kind: str | None = None) -> UnitRef:
        """The task `ref` (a leading `\\` added when it has none), read and acted on as
        `kind`: a timer when no kind is given, since a task's own definition doesn't say
        whether it is meant to keep running, and a timer's acts never end a run the user
        started. No supervisor call, with a fence or without one."""
        if kind not in (None, "daemon", "timer"):
            raise ValueError(f"a foreign unit is read as a daemon or a timer, not {kind!r}")
        return UnitRef(None, ref, kind or "timer", (_path(ref),))

    def ids(self, module: str, name: str, kind: str) -> tuple[str, ...]:
        """The task path `\\Moxi\\<module>-<name>` (with this home's tag folder), for a
        daemon and a timer alike, whether or not the task is registered. No supervisor
        call."""
        return (self.task(module, name),)

    def files(self, module: str, name: str, kind: str) -> tuple[Path, ...]:
        return (self.xml_path(module, name),)

    def act(self, act: str, unit: UnitRef, fence: Fence) -> Acted:
        task = unit.ids[0]
        daemon = unit.kind == "daemon"
        steps = {
            "start": [("/run",)],
            "stop": [("/end",)],
            "restart": [("/end",), ("/run",)],
            "enable": [("/change", "/enable")] + ([("/run",)] if daemon else []),
            "disable": [("/change", "/disable")] + ([("/end",)] if daemon else []),
        }.get(act)
        if steps is None:
            return Acted(unit.module, unit.name, act, ok=False,
                         lines=(f"no such act {act!r}",))
        if daemon and not unit.marked:
            return self._act_foreign_daemon(act, unit, steps, fence)
        lines: list[str] = []
        entry = self._daemon_entry(unit.module, unit.name) if daemon else None
        for verb, *rest in steps:
            if verb == "/end" and daemon:
                ran, line = self._stop_marked(unit.module, unit.name, task, fence,
                                              entry=entry)
                if line:
                    lines.append(line)
            else:
                ran = self._end(task, fence) if verb == "/end" else fence.run(
                    verb, task, *rest)
            if not ran.ok:
                return Acted(unit.module, unit.name, act, ok=False,
                             lines=(*lines, ran.failure()))
        return Acted(unit.module, unit.name, act, ok=True, lines=tuple(lines))

    def _act_foreign_daemon(self, act: str, unit: UnitRef, steps, fence: Fence) -> Acted:
        """`act`'s steps on a foreign task read as a daemon, around reads of the task.

        `/run` and `/end` return before `State` changes, and a foreign task's
        `MultipleInstancesPolicy` is its owner's, so:

        - One copy: a task that reads `Running` gets no `/run`.
        - A settle accepts only a read newer than the act. After `/run` it ends when the
          task reads `Running`, or when its `LastRunTime` is later than the mark (the
          `LastRunTime` of the read just before `/run`), meaning a run started since and
          may have ended already. When the mark is None (the task never ran, or its
          `LastRunTime` doesn't parse), any `LastRunTime` that parses ends it. A read
          that still shows the run from before the act doesn't, even when that run's
          crash code reads `failed`. After `/end` it ends when the task stops reading
          `Running`.
        - A step a later step depends on must settle; the last step need not. `restart`
          whose `/end` hasn't settled in `SETTLE_SECONDS` stops there with `ok=False`
          and never runs `/run`. A last step that hasn't settled leaves the act `ok`:
          the supervisor took the command, and the caller's own read says what it sees.
        - When a read fails (no PowerShell, an error, or the task not found by it), the
          steps from there on run unchecked, with one line saying so.
        """
        task = unit.ids[0]
        info, why = self._read_one(task, fence)
        unchecked: list[str] = []
        for i, (verb, *rest) in enumerate(steps):
            if info is None:
                unchecked.append(verb)
                ran = (self._end(task, fence) if verb == "/end"
                       else fence.run(verb, task, *rest))
                if not ran.ok:
                    return Acted(unit.module, unit.name, act, ok=False,
                                 lines=(ran.failure(), *_unchecked(task, why, unchecked)))
                continue
            if verb == "/change":
                ran = fence.run(verb, task, *rest)
            elif verb == "/run":
                if info.get("state") == "Running":
                    continue
                mark = _epoch(info.get("last_run"))
                ran = fence.run("/run", task)
                if ran.ok:
                    _, info, why = self._settle(
                        task, fence, lambda read: read.get("state") == "Running"
                        or _newer(_epoch(read.get("last_run")), mark))
            else:
                ran = self._end(task, fence)
                if ran.ok:
                    settled, info, why = self._settle(
                        task, fence, lambda read: read.get("state") != "Running")
                    if not settled and info is not None and i < len(steps) - 1:
                        return Acted(unit.module, unit.name, act, ok=False, lines=(
                            f"{task} still runs {SETTLE_SECONDS:g} s after /end; not "
                            "started again",))
            if not ran.ok:
                return Acted(unit.module, unit.name, act, ok=False,
                             lines=(ran.failure(),))
        return Acted(unit.module, unit.name, act, ok=True,
                     lines=_unchecked(task, why, unchecked))

    def _settle(self, task: str, fence: Fence, done: Callable[[dict], bool]
                ) -> tuple[bool, dict | None, str | None]:
        """Read `task` every `SETTLE_EVERY` s until `done(read)` or `SETTLE_SECONDS` have
        passed: `(settled, the last read, None)`, or `(False, None, why)` when a read
        fails."""
        deadline = self._clock() + SETTLE_SECONDS
        while True:
            info, why = self._read_one(task, fence)
            if info is None:
                return False, None, why
            if done(info):
                return True, info, None
            if self._clock() >= deadline:
                return False, info, None
            self._sleep(SETTLE_EVERY)

    def _read_one(self, task: str, fence: Fence) -> tuple[dict | None, str | None]:
        """The PowerShell read of one task: `(item, None)`, or `(None, why)`."""
        tasks, why = self._read_tasks([task], fence)
        if tasks is None:
            return None, why or "the task read failed"
        info = tasks.get(task.casefold())
        if info is None:
            return None, f"the task read did not find {task}"
        return info, None

    def running(self, ids: Sequence[str], fence: Fence) -> frozenset[str]:
        """The tasks of `ids` whose gate's runtime file names a live process, read from the
        files (no supervisor call). A task outside the folder has no runtime file and is
        not running. A runtime file that is there and cannot be read, or holds no
        `{"pid", "started"}`, raises `ReadError`: it may name a daemon that runs."""
        out = set()
        task_dir = self.home_dir()
        for task in ids:
            path = _path(task)
            if not path.casefold().startswith(task_dir.casefold()):
                continue
            module, dash, name = path[len(task_dir):].partition("-")
            if not dash or "\\" in module:
                continue
            file = self.runtime_file(module, name)
            try:
                live = self._live_file(file, strict=True)
            except (OSError, ValueError, KeyError, TypeError) as exc:
                raise ReadError(Ran(ok=False, returncode=None, stdout="", stderr="",
                                    argv=("read", str(file)),
                                    reason=f"{type(exc).__name__}: {exc}")) from None
            if live is not None:
                out.add(task)
        return frozenset(out)

    def stop_id(self, unit: str, fence: Fence) -> Ran:
        marked = self._task_unit(unit)
        if marked is None:
            return self._end(unit, fence)
        module, name = marked
        return self._stop_marked(module, name, unit, fence)[0]

    def start_id(self, unit: str, fence: Fence) -> Ran:
        return fence.run("/run", unit)

    def status(self, units: Sequence[UnitRef], fence: Fence) -> list[UnitState]:
        units = list(units)
        if not units:
            return []
        marked = [u for u in units if u.marked]
        listed: set[str] | None = set()
        query: Ran | None = None
        if marked:
            query = fence.run("/query")
            listed = _listed_tasks(query.stdout) if query.ok else None
        holds = _state.holds()
        tasks, why = self._read_tasks([u.ids[0] for u in units], fence)
        out = []
        for unit in units:
            task = unit.ids[0]
            info = None if tasks is None else tasks.get(task.casefold())
            if unit.marked:
                out.append(self._marked_state(unit, listed, query, tasks, info, why))
            else:
                out.append(self._foreign_state(unit, tasks, info, why, holds, fence))
        return out

    def _marked_state(self, unit: UnitRef, listed, query, tasks, info, why) -> UnitState:
        """A task in moxi's folder. Not listed by `/query`, `missing`; the query failed,
        `unknown`. A timer reads its schedule: `active` unless the PowerShell read gives its
        `State` as `Disabled` (`inactive`); without that read, `active` with `enabled` None
        and a `detail` saying the disabled check could not run. A daemon reads its gate's
        runtime file: a live `ProcId` is `active`; none, `inactive`, or `failed` when its
        newest run line has a non-zero exit. `last` is None: the core adds the run line."""
        task = unit.ids[0]
        common = dict(module=unit.module, name=unit.name, kind=unit.kind, backend=self.name)
        if listed is None:
            return UnitState(state="unknown", detail=query.failure(), **common)
        if task.casefold() not in listed:
            return UnitState(state="missing", detail=f"{task} is not registered", **common)
        enabled = None if tasks is None else (
            None if info is None else info.get("state") != "Disabled")
        if unit.kind == "timer":
            if enabled is False:
                state, detail = "inactive", "disabled"
            elif enabled is True:
                state, detail = "active", info.get("state") or "listed"
            else:
                state = "active"
                detail = ("listed; whether it is disabled could not be checked: "
                          + (why if tasks is None else f"the task read did not find {task}"))
            next_run = None
            if enabled is True and info.get("enabled") is not False:
                next_run = _epoch(info.get("next_run"))
            return UnitState(state=state, detail=detail, enabled=enabled,
                             log=self.log(unit), next_run=next_run, **common)
        last = _newest_run(unit.module, unit.name)
        live = self._runtime(unit.module, unit.name)
        if live is not None:
            pid, since = live
            state, detail, more = "active", f"running (pid {pid})", dict(pid=pid, since=since)
        else:
            if last is not None and last.get("exit") not in (0, None):
                state, detail = "failed", f"its last run exited {last.get('exit')}"
            else:
                state, detail = "inactive", "not running"
            ended, code = _last_run_end(last, info,
                                        self.runtime_file(unit.module, unit.name))
            more = dict(ended=ended, exit=code)
        return UnitState(state=state, detail=detail, enabled=enabled,
                         log=self.log(unit), **more, **common)

    def _foreign_state(self, unit: UnitRef, tasks, info, why, holds, fence) -> UnitState:
        """A task outside moxi's folder, from the PowerShell read. Read as a timer (the
        kind with no hint): `State` `Disabled` is `inactive`, any other `active` with the
        raw `State` in `detail` (so a run in progress still shows). `last` holds
        `LastRunTime` and `LastTaskResult` as they came; whether that result is a failure
        is the caller's to judge, and no timer state here is `failed`. Read as a daemon,
        see `_foreign_daemon_state`; its `held` is the core's own record of a hold (one of
        `holds`), true while the task is also disabled, so a task disabled with no record
        is not held. A ref the read doesn't find is `missing`; no
        PowerShell, or a failed read, `unknown`. Then a daemon's `enabled` and `held` still
        come from its task XML where that can be read; whether it runs is not in there."""
        common = dict(module=None, name=unit.name, kind=unit.kind, backend=self.name)
        if tasks is None:
            read = UnitState(state="unknown", detail=why or "the task read failed", **common)
            root = (self._read_xml(unit.ids[0], fence)[0] if unit.kind == "daemon"
                    else None)
            if root is None:
                return read
            enabled = _xml_enabled(root)
            return _replaced(read, enabled=enabled, held=settle_hold(
                holds, _hold_key(unit.ids[0]), enabled=enabled))
        if info is None:
            return UnitState(state="missing", detail=f"{unit.ids[0]} is not registered",
                             **common)
        raw = info.get("state") or ""
        code = info.get("last_result")
        last = {"last_run": info.get("last_run"), "last_result": code}
        if unit.kind == "daemon":
            read = _foreign_daemon_state(info, last, common)
            return _replaced(read, held=settle_hold(holds, _hold_key(unit.ids[0]),
                                                    enabled=read.enabled),
                             exit=None if read.state == "active" else _process_exit(code))
        state = "inactive" if raw == "Disabled" else "active"
        detail = raw if not isinstance(code, int) else f"{raw}, last result 0x{code:08X}"
        flag = info.get("enabled")
        armed = state == "active" and (flag if isinstance(flag, bool) else True)
        return UnitState(state=state, detail=detail, last=last, enabled=raw != "Disabled",
                         next_run=_epoch(info.get("next_run")) if armed else None, **common)

    def log(self, unit: UnitRef) -> str | None:
        if not unit.marked:
            return None
        return str(self.log_path(unit.module, unit.name))

    def definition(self, ref: str, fence: Fence) -> Definition:
        """`ref`'s task XML as Task Scheduler holds it (`/query /tn <task> /xml`), which
        holds the task's definition and none of its run history: one field, `xml`, its
        text without the XML declaration (whose encoding names the pipe's, not the
        task's), its line ends as `\\n`, its on/off settings left out and its outer
        blank space stripped."""
        task = _path(ref)
        ran = fence.run("/query", task, "/xml")
        if not ran.ok:
            return Definition(ref, self.name, problem=ran.failure())
        text = re.sub(r"\r+\n?", "\n", ran.stdout).strip()
        text = re.sub(r"\A<\?xml[^>]*\?>\s*", "", text)
        if not text:
            return Definition(ref, self.name, problem=f"`{ran.command}` printed no XML")
        return Definition(ref, self.name, ((task, "xml", _definition_xml(text)),))

    def log_lines(self, unit: UnitRef, count: int, fence: Fence):
        """The newest `count` whole lines of the gate's `--log` file, read on from its
        `.1`; a task Moxi didn't write has no log, since Task Scheduler keeps none."""
        if not unit.marked:
            return (), f"{unit.ids[0]}: Task Scheduler keeps no log of a task's output"
        path = self.log_path(unit.module, unit.name)
        return file_lines(path, path.with_name(path.name + ".1"), count)

    def schedule(self, ref: str, fence: Fence):
        """`ref`'s schedule from the same `/query /tn <task> /xml` that `definition`
        makes, read from the printed XML before its on and off settings are taken out
        (`_read_schedule`)."""
        from ._types import TimerSchedule

        ran = fence.run("/query", _path(ref), "/xml")
        if not ran.ok:
            return TimerSchedule(ref, self.name, problem=ran.failure())
        text = _printed(ran.stdout)
        if text is None:
            return TimerSchedule(ref, self.name,
                                 problem=f"`{ran.command}` printed no XML that parses")
        return _read_schedule(ref, text, self.name)

    def armed_timers(self, fence: Fence) -> ArmedTimers:
        """Enabled tasks outside `\\Microsoft\\` with an enabled time trigger and this
        account as principal, compared by SID: a task keeps its principal as a SID or as
        an account name. The task list and each definition use schtasks' fixed read-only
        query forms."""
        listed = fence.run("/query")
        if not listed.ok:
            return ArmedTimers(self.name, problem=listed.failure())
        refs = sorted({row[0] for row in csv.reader(
            line for line in listed.stdout.splitlines() if line.strip())
                       if row and row[0].startswith("\\")}, key=str.casefold)
        try:
            account = self.sid().casefold()
        except OSError as exc:
            return ArmedTimers(self.name, problem=f"this account's SID cannot be read: {exc}")
        sids: dict[str, str | None] = {}

        def is_own(user_id: str) -> bool:
            if user_id not in sids:
                sids[user_id] = self._principal_sid(user_id)
            return (sids[user_id] or "").casefold() == account

        own = []
        for ref in refs:
            if ref.casefold().startswith("\\microsoft\\"):
                continue
            ran = fence.run("/query", ref, "/xml")
            if not ran.ok:
                return ArmedTimers(self.name, problem=ran.failure())
            try:
                root = ET.fromstring(ran.stdout)
            except ET.ParseError as exc:
                return ArmedTimers(
                    self.name, problem=f"{ref}'s task definition cannot be read: {exc}")
            if _task_is_armed_timer(root, is_own):
                own.append(ref)
        return ArmedTimers(self.name, tuple(own))

    def program(self, ref: str, fence: Fence, written: Written | None) -> Program:
        """The task action, split by Windows' command-line rules, past the recorded gate."""
        from ._written import past_gate

        task = _path(ref)
        ran = fence.run("/query", task, "/xml")
        if not ran.ok:
            return Program(ref, self.name, problem=ran.failure())
        argv = _task_argv(ran.stdout)
        if argv is None:
            return Program(ref, self.name, problem=f"{task} has no readable Exec action")
        recorded = None
        if written is not None:
            for path, text in written.files:
                if path.suffix == ".xml":
                    recorded = _task_argv(text)
                    break
        return Program(ref, self.name, past_gate(argv, recorded))

    def differs(self, written: Written, fence: Fence) -> Difference:
        """The task as Task Scheduler prints it now against the text kept right after
        Moxi last registered it, both without their on and off settings; a task with no
        kept text by its program alone (`put_back`'s reading). One `/query /tn <task>
        /xml`."""
        return self._differs(written, fence)[0]

    def _differs(self, written: Written, fence: Fence) -> tuple[Difference, str | None]:
        """`differs`, with the task's XML as it was printed (None with a problem), whose
        on and off switch a put-back keeps."""
        from . import _written
        from ._written import past_gate

        def no(problem: str) -> tuple[Difference, None]:
            return Difference(written.module, written.name, self.name, problem=problem), None

        task = self.ids(written.module, written.name, written.kind)[0]
        saved = next(((path, text) for path, text in written.files if path.suffix == ".xml"),
                     None)
        if saved is None:
            return no("the write record has no task XML")
        saved_path, saved_text = saved
        ran = fence.run("/query", task, "/xml")
        if not ran.ok:
            return no(ran.failure())
        current = _printed(ran.stdout)
        if current is None:
            return no(f"`{ran.command}` printed no XML that parses")
        try:
            printed = _written.row(written.module, written.name).get("printed")
        except _written.WriteRecordError as exc:
            return no(str(exc))
        now = _definition_xml(current)
        if isinstance(printed, str):
            then = _definition_xml(printed)
            same = now == then
        else:
            argv, recorded = _task_argv(ran.stdout), _task_argv(saved_text)
            if argv is None or recorded is None:
                return no(f"{task} has no readable Exec action")
            same = past_gate(argv, recorded) == written.program
            then = _definition_xml(_printed(saved_text) or saved_text)
        files = () if same else (DiffFile(saved_path, tuple(now.splitlines()),
                                          tuple(then.splitlines())),)
        return Difference(written.module, written.name, self.name, files), ran.stdout

    def put_back(self, written: Written, keep: Path, fence: Fence, *,
                 whole: bool = False) -> PutBack:
        """Copy the exported task XML, then register the whole recorded task again, when
        its program changed; with ``whole``, when `differs` names it.

        The on and off switches of the task and of each of its triggers are inside its
        XML and are not part of what is put back: the task is registered with the switch
        it has now, and each recorded trigger with the switch of its counterpart in the
        task now (`_with_trigger_switches`), from a temporary copy of the recorded XML
        when that differs from the recorded one. A recorded trigger with no counterpart
        comes back as recorded. The kept XML is the recorded one either way. Right after,
        the task is read again and that text kept (`_keep_printed`)."""
        from . import _written
        from ._fence import FenceError
        from ._written import copy_before, past_gate, restore

        def back(copies=(), restored=(), left=(), problem=None, copied=()) -> PutBack:
            return PutBack(written.module, written.name, self.name, tuple(copies),
                           tuple(restored), tuple(left), problem, tuple(copied))

        task = self.ids(written.module, written.name, written.kind)[0]
        saved = next(((path, text) for path, text in written.files if path.suffix == ".xml"),
                     None)
        if saved is None:
            return back(problem="the write record has no task XML")
        saved_path, saved_text = saved
        try:
            printed = _written.row(written.module, written.name).get("printed")
        except _written.WriteRecordError:
            printed = None
        if not isinstance(printed, str):
            printed = None
        if whole:
            diff, current = self._differs(written, fence)
            if diff.problem is not None or current is None:
                return back(problem=diff.problem)
            if not diff.changed:
                return back()
        else:
            ran = fence.run("/query", task, "/xml")
            if not ran.ok:
                return back(problem=ran.failure())
            current = ran.stdout
            argv = _task_argv(current)
            recorded = _task_argv(saved_text)
            if argv is None or recorded is None:
                return back(problem=f"{task} has no readable Exec action")
            if past_gate(argv, recorded) == written.program:
                return back()
        copies, problem = copy_before(((saved_path, current.encode("utf-16")),), keep)
        copied = tuple(zip((saved_path,), copies))
        if problem is not None:
            return back(copies, problem=problem, copied=copied)
        changed, left, problem = restore([(saved_path, saved_text.encode("utf-16"))],
                                         mode=0o600)
        if problem is not None:
            return back(copies, changed, left, problem, copied)
        text = saved_text
        enabled = _switch(current)
        if enabled is not None and enabled != self.enabled(saved_text):
            text = _switched(text, enabled=enabled)
        text = _with_trigger_switches(text, printed, current)
        try:
            if text == saved_text:
                ran = fence.run("/create", task, str(saved_path))
            else:
                ran = _create_from(task, text, fence)
        except FenceError as exc:
            return back(copies, changed, problem=f"/create {task}: {exc}", copied=copied)
        except OSError as exc:
            return back(copies, changed, problem=f"/create {task}: its XML could not be "
                                                 f"written for it: {exc}", copied=copied)
        if not ran.ok:
            return back(copies, changed, problem=ran.failure(), copied=copied)
        self._keep_printed(written.module, written.name, task, fence)
        return back(copies, changed, copied=copied)

    def _keep_printed(self, module: str, name: str, task: str, fence: Fence) -> None:
        """Right after `task` was registered: read it again and keep what Task Scheduler
        printed in the unit's row of the write record. A read that fails, or prints no
        XML that parses, keeps no text (an earlier one is dropped); neither it nor a
        record that can't be written is a failure of the registering."""
        from . import _written

        ran = fence.run("/query", task, "/xml")
        text = _printed(ran.stdout) if ran.ok else None
        try:
            _written.keep_printed(module, name, text)
        except (_written.WriteRecordError, OSError):
            pass

    # -- holding a foreign daemon -----------------------------------------------------------

    def hold(self, ref: str, fence: Fence) -> Acted:
        """Disable the task without ending a run in progress, and record the hold. What
        the task is now comes from its XML, which an account may read where PowerShell's
        task read is denied. A task with a time or calendar trigger is a timer, and is
        refused: the caller's word for its kind is not taken."""
        task = _path(ref)
        root, why = self._read_xml(task, fence)
        if root is None:
            return Acted(None, ref, "hold", ok=False, lines=(f"{why}; not held",))
        if _xml_scheduled(root):
            return Acted(None, ref, "hold", ok=False,
                         lines=(f"{ref} is a timer; hold takes a daemon",))
        return place(ref, _hold_key(task), enabled=_xml_enabled(root),
                     disable=lambda: fence.run("/change", task, "/disable"))

    def release(self, ref: str, fence: Fence) -> Acted:
        """Enable the task a recorded hold disabled, without starting it."""
        task = _path(ref)
        return take_off(ref, _hold_key(task),
                        enable=lambda: fence.run("/change", task, "/enable"))

    # -- a foreign timer's wrap: systemd only ------------------------------------------------

    def wrap(self, ref: str, *, module: str, key: str, name: str, fence: Fence) -> Acted:
        return Acted(None, ref, "wrap", ok=False,
                     lines=(f"wrap is systemd only; {ref} runs as it is",))

    def wraps(self, module: str) -> tuple[tuple[str, str, Wrapped], ...]:
        """Empty: Task Scheduler has no wraps."""
        return ()

    def unwrap(self, ref: str, *, module: str, fence: Fence) -> Acted:
        return Acted(None, ref, "unwrap", ok=True,
                     lines=(f"{ref} is not wrapped by {module}",))

    def unwrap_all(self, module: str, fence: Fence) -> list[Acted]:
        return []

    # -- helpers ---------------------------------------------------------------------------

    def _stop_change(self, change: UnitChange, io: ApplyIO, *,
                     check_idle: bool = False) -> Ran:
        """Run a daemon change's graceful command, then Task Scheduler's end.

        With `check_idle`, a failed `/end` reads the task and treats an idle task as done.
        Callers that already settle the task or replace it keep the original single call.
        """
        task = self.task(change.module, change.name)
        line = self._graceful_stop(change.module, change.name, task, io.fence,
                                   entry=change.entry)
        if line:
            io.say(change, line)
        return self._end(task, io.fence) if check_idle else io.fence.run("/end", task)

    def _stop_marked(self, module: str | None, name: str, task: str, fence: Fence, *,
                     entry: Mapping | None = None) -> tuple[Ran, str | None]:
        """Ask a live marked daemon to stop through its optional command, then `/end`.

        The command is tried only while the gate's runtime file names a live process, so
        stopping an idle task costs no command and says no spurious failure. A failed or
        late command changes no stop capability: `/end` follows and its result decides
        the act, with one line naming the missed graceful stop.
        """
        line = self._graceful_stop(module, name, task, fence, entry=entry)
        return self._end(task, fence), line

    def _graceful_stop(self, module: str | None, name: str, task: str, fence: Fence, *,
                       entry: Mapping | None = None) -> str | None:
        """Run a live marked daemon's optional stop command, returning its failure line."""
        if entry is None and module is not None:
            entry = self._daemon_entry(module, name)
        command = entry.get("stop_command") if entry is not None else None
        if not isinstance(command, str) or module is None \
                or self._runtime(module, name) is None:
            return None
        return self._run_stop_command(command, task, fence)

    @staticmethod
    def _run_stop_command(command: str, task: str, fence: Fence) -> str | None:
        runner = fence.runner or default_runner()
        from .. import paths

        try:
            script = paths.script(command)
        except FileNotFoundError:
            why = f"no {command} in this environment"
        else:
            try:
                done = runner([str(script)], env=None, timeout=STOP_COMMAND_WAIT_S)
            except subprocess.TimeoutExpired:
                why = f"timed out after {STOP_COMMAND_WAIT_S:g} s"
            except OSError as exc:
                why = f"did not run: {exc}"
            else:
                if done.returncode == 0:
                    return None
                stderr = _output_text(getattr(done, "stderr", ""))
                stdout = _output_text(getattr(done, "stdout", ""))
                said = (stderr.strip() or stdout.strip()).splitlines()
                why = said[-1] if said else f"exit {done.returncode}"
        return (f"{task}: its stop command {command} failed ({why}); Task Scheduler's "
                "hard stop followed")

    @staticmethod
    def _daemon_entry(module: str | None, name: str) -> Mapping | None:
        if module is None:
            return None
        from ._declare import declarations

        try:
            return declarations(module).daemons.get(name)
        except (DeclarationError, ValueError):
            return None

    def _task_unit(self, task: str) -> tuple[str, str] | None:
        """The marked module and name encoded in one task path, or None."""
        path = _path(task)
        task_dir = self.home_dir()
        if not path.casefold().startswith(task_dir.casefold()):
            return None
        module, dash, name = path[len(task_dir):].partition("-")
        return (module, name) if dash and module and name else None

    def _end(self, task: str, fence: Fence) -> Ran:
        """`schtasks /end`, where a task that was not running is no failure: when `/end`
        fails, the PowerShell read says whether the task is running, and a task it finds
        and that isn't `Running` has nothing left to end.

        Without PowerShell, or when that read fails, `/end`'s failure stands, with a note
        that the check could not run: so stopping an already stopped task may read as
        failed there. That stays until a Windows host records what `/end` of an idle task
        exits with; if that code names the idle state, it can be read as done here."""
        ran = fence.run("/end", task)
        if ran.ok:
            return ran
        tasks, why = self._read_tasks([task], fence)
        info = None if tasks is None else tasks.get(task.casefold())
        if info is not None and info.get("state") != "Running":
            return _replaced(ran, ok=True)
        if tasks is None:
            said = ran.stderr.strip() or ran.stdout.strip() or f"exit {ran.returncode}"
            return _replaced(ran, stderr=f"{said} (whether {task} was already stopped "
                                         f"could not be checked: {why})")
        return ran

    def _listed(self, task: str, fence: Fence) -> bool | None:
        """Whether `/query` lists `task`; None when the query fails."""
        ran = fence.run("/query")
        return task.casefold() in _listed_tasks(ran.stdout) if ran.ok else None

    def _read_tasks(self, refs: Sequence[str], fence: Fence
                    ) -> tuple[dict[str, dict] | None, str | None]:
        """The PowerShell read of `refs` (task paths): a map of each found task's path,
        case-folded, to `{path, name, state, last_run, last_result, enabled}`; or None
        and the reason when PowerShell is missing or the call fails."""
        found: dict[str, dict] = {}
        for env in task_refs_env([_split(r) for r in refs]):
            ran = fence.run("tasks", env=env)
            if not ran.ok:
                return None, ran.failure()
            try:
                data = json.loads(ran.stdout.lstrip("﻿").strip() or "[]")
            except ValueError as exc:
                return None, f"the task read printed no JSON: {exc}"
            if isinstance(data, dict):
                data = [data]
            if not isinstance(data, list):
                return None, "the task read printed no list"
            for item in data:
                if isinstance(item, dict):
                    path = f"{item.get('path') or ''}{item.get('name') or ''}"
                    found[path.casefold()] = item
        return found, None

    def _read_xml(self, task: str, fence: Fence) -> tuple[ET.Element | None, str | None]:
        """`task`'s XML as Task Scheduler holds it: `(root, None)`, or `(None, why)`."""
        ran = fence.run("/query", task, "/xml")
        if not ran.ok:
            return None, ran.failure()
        try:
            return ET.fromstring(re.sub(r"\A\s*<\?xml[^>]*\?>\s*", "", ran.stdout)), None
        except ET.ParseError as exc:
            return None, f"`{ran.command}` printed no XML that parses: {exc}"

    def _runtime(self, module: str, name: str) -> tuple[int, float] | None:
        return self._live_file(self.runtime_file(module, name))

    @staticmethod
    def _live_file(path: Path | None, *, strict: bool = False) -> tuple[int, float] | None:
        """`(pid, started)` from a runtime file whose process is still the one it names
        (same pid, same start time), else None. With `strict`, a file that is there and
        cannot be read or parsed raises instead of reading as None."""
        if path is None:
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            pid, started = int(data["pid"]), float(data["started"])
        except FileNotFoundError:
            return None
        except (OSError, ValueError, KeyError, TypeError):
            if strict:
                raise
            return None
        from .. import proc

        return (pid, started) if proc.alive(proc.ProcId(pid, started)) else None


BACKEND = SchtasksBackend()


def task_xml(*, source: str, description: str | None, user: str, triggers: Sequence[str],
             settings: Sequence[str], command: Sequence[str], cwd: str | None) -> str:
    """A task's XML, as every task the core registers is written: the declared units'
    (`SchtasksBackend.render`) and one command's timer (`moxi.units.register_task`).

    `source` is the `RegistrationInfo/Source` line (the task's mark), `description` its
    `Description` or None for none, `user` the account it runs as (`DOMAIN\\user`) with
    `InteractiveToken` and `LeastPrivilege`, `triggers` and `settings` the inner lines of
    `Triggers` and `Settings`, and `command` the argv the action runs: its first item the
    `Command`, the rest its `Arguments`. Text is escaped here; the lines in `triggers`
    and `settings` are written as given."""
    exec_ = [f"      <Command>{escape(command[0])}</Command>",
             f"      <Arguments>{escape(subprocess.list2cmdline(command[1:]))}</Arguments>"]
    if cwd:
        exec_.append(f"      <WorkingDirectory>{escape(cwd)}</WorkingDirectory>")
    info = [f"    <Source>{escape(source)}</Source>"]
    if description is not None:
        info.append(f"    <Description>{escape(description)}</Description>")
    lines = [
        '<?xml version="1.0" encoding="UTF-16"?>',
        f'<Task version="1.2" xmlns="{NS}">',
        "  <RegistrationInfo>", *info, "  </RegistrationInfo>",
        "  <Triggers>", *triggers, "  </Triggers>",
        "  <Principals>",
        '    <Principal id="Author">',
        f"      <UserId>{escape(user)}</UserId>",
        "      <LogonType>InteractiveToken</LogonType>",
        "      <RunLevel>LeastPrivilege</RunLevel>",
        "    </Principal>",
        "  </Principals>",
        "  <Settings>", *settings, "  </Settings>",
        '  <Actions Context="Author">',
        "    <Exec>", *exec_, "    </Exec>",
        "  </Actions>",
        "</Task>",
    ]
    return "\n".join(lines) + "\n"


def _triggers(schedule: Schedule | None, unit: str) -> list[str]:
    """A timer's triggers: one repeating `TimeTrigger` for `every`, else one
    `CalendarTrigger` per time of `at`, daily or on its weekdays. `unit` names the timer
    in the refusal of a missing schedule."""
    if schedule is None:
        raise RenderError("declaration", f"{unit} is a timer with no schedule")
    if schedule.every:
        hours, minutes = divmod(schedule.every, 60)
        interval = f"PT{hours}H" if hours and not minutes else f"PT{schedule.every}M"
        return ["    <TimeTrigger>",
                f"      <Repetition><Interval>{interval}</Interval></Repetition>",
                f"      <StartBoundary>{ANCHOR}T00:00:00</StartBoundary>",
                "      <Enabled>true</Enabled>",
                "    </TimeTrigger>"]
    if schedule.daily:
        when = "      <ScheduleByDay><DaysInterval>1</DaysInterval></ScheduleByDay>"
    else:
        days = "".join(f"<{_DAY_NAMES[d]} />" for d in schedule.days)
        when = (f"      <ScheduleByWeek><DaysOfWeek>{days}</DaysOfWeek>"
                "<WeeksInterval>1</WeeksInterval></ScheduleByWeek>")
    out = []
    for hour, minute in schedule.at:
        out += ["    <CalendarTrigger>",
                f"      <StartBoundary>{ANCHOR}T{hour:02d}:{minute:02d}:00</StartBoundary>",
                "      <Enabled>true</Enabled>",
                when,
                "    </CalendarTrigger>"]
    return out


def _foreign_daemon_state(info: dict, last: dict, common: dict) -> UnitState:
    """A foreign task read as a daemon. Running and enabled are read apart: running from
    `State`, `enabled` from the task's own setting (the read's `enabled`; `State` isn't
    `Disabled` when the item has none).

        State      LastTaskResult                     state     since
        Running    any                                active    LastRunTime
        Ready      0, None, or in TASK_STATUS_CODES   inactive  None
        Ready      any other int                      failed    None
        Queued     any                                inactive  None
        Disabled   any                                inactive  None
        other      any                                unknown   None

    `detail` is `State`, with `, last result 0x...` when the result is an int; an unknown
    `State` reads "Task Scheduler reads <State>". `pid` is None: the read names no
    process."""
    raw = info.get("state") or ""
    code = info.get("last_result")
    if isinstance(code, bool) or not isinstance(code, int):
        code = None
    flag = info.get("enabled")
    enabled = flag if isinstance(flag, bool) else raw != "Disabled"
    detail = raw if code is None else f"{raw}, last result 0x{code & 0xFFFFFFFF:08X}"
    since = None
    if raw == "Running":
        state, since = "active", _epoch(info.get("last_run"))
    elif raw == "Ready":
        state = "failed" if _failure(code) else "inactive"
    elif raw in ("Queued", "Disabled"):
        state = "inactive"
    else:
        state, detail = "unknown", f"Task Scheduler reads {raw or 'no state'}"
    return UnitState(state=state, detail=detail, last=last, enabled=enabled, since=since,
                     **common)


def _process_exit(code) -> int | None:
    """A foreign task's `LastTaskResult` as `UnitState.exit`: only a failure a process
    exited with, so None for success, for Task Scheduler's own codes
    (`TASK_STATUS_CODES`, `0x8004....`) and for a Windows error (`0x8007....`)."""
    if isinstance(code, bool) or not isinstance(code, int) or not _failure(code):
        return None
    raw = code & 0xFFFFFFFF
    return None if raw >> 16 in (0x8004, 0x8007) else raw


def _last_run_end(last: dict | None, info: dict | None,
                  runtime: Path) -> tuple[float | None, int | None]:
    """When Moxi's daemon task last stopped running and what it exited with, from its
    gate's newest run line (start + `seconds`, and `exit`, None on a `not-started` line).

    A gate that was killed writes no line. The recorded start must be later than the
    task's `LastRunTime`. A whole-second `at` on a legacy line gives no evidence for
    which run wrote it if the task also started in that second. A runtime file naming
    a process started after the line's run ended makes both facts unknown as well."""
    if last is None or info is None:
        return None, None
    at = last["started"] if "started" in last else _run_at(last.get("at"))
    task_started = _epoch(info.get("last_run"))
    seconds = last.get("seconds")
    if (not isinstance(at, float) or not math.isfinite(at) or task_started is None
            or at <= task_started or isinstance(seconds, bool)
            or not isinstance(seconds, (int, float))):
        return None, None
    ended = at + seconds
    try:
        left = json.loads(runtime.read_text(encoding="utf-8"))
        if float(left["started"]) > ended:
            return None, None
    except FileNotFoundError:
        pass
    except (OSError, ValueError, KeyError, TypeError):
        return None, None
    code = last.get("exit")
    if last.get("result") == "not-started" or isinstance(code, bool) or not isinstance(
            code, int):
        code = None
    return ended, code


def _run_at(value) -> float | None:
    """A run line's `at` (`2026-12-26T08:16:36Z`) as seconds since 1970, or None."""
    from datetime import timezone

    if not isinstance(value, str):
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=timezone.utc).timestamp()
    except ValueError:
        return None


_WEEK = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_INTERVAL = re.compile(r"PT(?:(?P<h>[0-9]+)H)?(?:(?P<m>[0-9]+)M)?")
_LOCAL_BOUNDARY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T(?P<h>[0-9]{2}):(?P<m>[0-9]{2}):00"
                             r"(?:\.0+)?")


def _read_schedule(ref: str, text: str, backend: str):
    """Printed task XML's schedule in a declaration's form, as `moxi.units.schedule`
    gives it, from the triggers that are on. A task that is off itself, or has no trigger
    on, has none. One repeating `TimeTrigger` is `every`; `CalendarTrigger`s daily, or
    weekly on one set of days, each at a whole minute, are `at` and `days`. Anything
    else (another kind, an end, a delay, a mix) is not known in that form, and Task
    Scheduler has no words of its own for it."""
    from ._types import TimerSchedule

    unknown = TimerSchedule(ref, backend)
    if not _xml_enabled(ET.fromstring(text)):
        return unknown
    triggers = [t for t in (_xml_triggers(text) or []) if _trigger_on(t)]
    if not triggers:
        return unknown
    kinds = {_xml_name(t.tag) for t in triggers}
    if kinds == {"TimeTrigger"} and len(triggers) == 1:
        every = _trigger_every(triggers[0])
        return unknown if every is None else TimerSchedule(ref, backend, every=every)
    if kinds != {"CalendarTrigger"}:
        return unknown
    times, day_sets = set(), set()
    for trigger in triggers:
        read = _calendar_trigger(trigger)
        if read is None:
            return unknown
        times.add(read[0])
        day_sets.add(read[1])
    if len(day_sets) != 1:
        return unknown
    days = day_sets.pop()
    return TimerSchedule(ref, backend, at=tuple(sorted(times)),
                         days=() if len(days) == 7 else days)


def _parts(element: ET.Element) -> dict[str, ET.Element] | None:
    """An element's children by name; None when a name comes twice."""
    out: dict[str, ET.Element] = {}
    for child in element:
        name = _xml_name(child.tag)
        if not name:
            continue
        if name in out:
            return None
        out[name] = child
    return out


def _trigger_every(trigger: ET.Element) -> str | None:
    """A `TimeTrigger` that repeats without end as a declaration's `every`, or None."""
    parts = _parts(trigger)
    if parts is None or set(parts) - {"StartBoundary", "Enabled", "Repetition"}:
        return None
    repetition = _parts(parts["Repetition"]) if "Repetition" in parts else None
    if repetition is None or set(repetition) - {"Interval", "StopAtDurationEnd"}:
        return None
    stop = repetition.get("StopAtDurationEnd")
    if stop is not None and (stop.text or "").strip().lower() not in ("false", "0"):
        return None
    found = _INTERVAL.fullmatch((repetition["Interval"].text or "").strip()) if (
        "Interval" in repetition) else None
    if found is None or not (found["h"] or found["m"]):
        return None
    minutes = int(found["h"] or 0) * 60 + int(found["m"] or 0)
    if not 1 <= minutes <= 1440:
        return None
    return f"{minutes // 60}h" if minutes % 60 == 0 else f"{minutes}m"


def _calendar_trigger(trigger: ET.Element) -> tuple[str, tuple[str, ...]] | None:
    """A local `CalendarTrigger` that fires once a day, every day or weekly on its days,
    as its `HH:MM` and its days in week order."""
    parts = _parts(trigger)
    if parts is None or "StartBoundary" not in parts:
        return None
    by = set(parts) - {"StartBoundary", "Enabled"}
    found = _LOCAL_BOUNDARY.fullmatch((parts["StartBoundary"].text or "").strip())
    if found is None or len(by) != 1:
        return None
    at = f"{found['h']}:{found['m']}"
    names = {v: k for k, v in _DAY_NAMES.items()}
    inner = _parts(parts[next(iter(by))])
    if inner is None:
        return None
    if by == {"ScheduleByDay"}:
        interval = inner.get("DaysInterval")
        if set(inner) != {"DaysInterval"} or (interval.text or "").strip() != "1":
            return None
        return at, _WEEK
    if by == {"ScheduleByWeek"}:
        interval = inner.get("WeeksInterval")
        week = inner.get("DaysOfWeek")
        if set(inner) - {"DaysOfWeek", "WeeksInterval"} or week is None or (
                interval is not None and (interval.text or "").strip() != "1"):
            return None
        days = set()
        for child in week:
            day = names.get(_xml_name(child.tag))
            if day is None:
                return None
            days.add(day)
        if not days:
            return None
        return at, tuple(d for d in _WEEK if d in days)
    return None


def _failure(code: int | None) -> bool:
    """A task's last result is a failure exactly when it is non-zero and outside Task
    Scheduler's success band."""
    return code is not None and code != 0 and (code & 0xFFFFFFFF) not in TASK_STATUS_CODES


def _epoch(value) -> float | None:
    """A `LastRunTime` as the read gives it (PowerShell's `'o'` format) as seconds since
    the epoch; one with no offset is local time. None for None or a value that doesn't
    parse."""
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value).timestamp()
    except (ValueError, OverflowError, OSError):
        return None


def _newer(seen: float | None, mark: float | None) -> bool:
    """Whether a `LastRunTime` read after `/run` shows a run that started since the
    mark: later than the mark, or, with no mark, any that parses."""
    return seen is not None and (mark is None or seen > mark)


def _unchecked(task: str, why: str | None, verbs: list[str]) -> tuple[str, ...]:
    """The line an act on a foreign daemon task adds when it ran `verbs` without reading
    the task, or nothing when every step was checked."""
    if not verbs:
        return ()
    line = (f"{task}'s state couldn't be read ({why}); ran {' '.join(verbs)} unchecked")
    if "/run" in verbs:
        line += ", so a task that allows parallel instances may now run a second copy"
    return (line,)


def _hold_key(task: str) -> str:
    """The key of `task`'s hold in the core's record; Task Scheduler ignores case."""
    return f"schtasks:{task.casefold()}"


def _path(ref: str) -> str:
    """A task ref as a full task path: a leading `\\` added when it has none."""
    return ref if ref.startswith("\\") else "\\" + ref


def _split(ref: str) -> tuple[str, str]:
    """A task path's folder (with its trailing `\\`) and name, as `Get-ScheduledTask`
    gives `TaskPath` and `TaskName`."""
    head, _, name = _path(ref).rpartition("\\")
    return head + "\\", name


def _task_is_armed_timer(root: ET.Element, is_own: Callable[[str], bool]) -> bool:
    """Whether task XML is enabled, has an enabled time trigger, and runs as an account
    `is_own` says yes to, given a principal's `UserId`."""
    settings = next((element for element in root.iter()
                     if _local_tag(element) == "Settings"), None)
    if settings is not None and _own_enabled(settings) is False:
        return False
    triggers = next((element for element in root.iter()
                     if _local_tag(element) == "Triggers"), None)
    if triggers is None or not any(
            _local_tag(trigger) in ("CalendarTrigger", "TimeTrigger")
            and _own_enabled(trigger) is not False for trigger in triggers):
        return False
    principals = [element for element in root.iter() if _local_tag(element) == "Principals"]
    return any(is_own(element.text.strip()) for principals_element in principals
               for element in principals_element.iter()
               if _local_tag(element) == "UserId" and element.text and element.text.strip())


def _local_tag(element: ET.Element) -> str:
    return element.tag.rpartition("}")[2]


def _own_enabled(element: ET.Element) -> bool | None:
    for child in element:
        if _local_tag(child) == "Enabled" and child.text:
            return child.text.strip().casefold() != "false"
    return None


def _listed_tasks(text: str) -> set[str]:
    """The task paths `schtasks /query /fo csv /nh` lists, case-folded, read from the
    first column only."""
    rows = csv.reader(line for line in text.splitlines() if line.strip())
    return {row[0].casefold() for row in rows if row and row[0].startswith("\\")}


def _output_text(value) -> str:
    """Captured command output as text for one stop-command failure line."""
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return str(value)


def _newest_run(module: str, name: str) -> dict | None:
    """The newest run line of `<module>/<name>` in `STATE/<module>/runs.jsonl`."""
    from .. import files, paths

    unit = f"{module}/{name}"
    try:
        records = files.read_records(paths.Layout(module).state_dir() / "runs.jsonl",
                                     tail=500)
    except OSError:
        return None
    for record in reversed(records):
        if record.get("unit") == unit:
            return record
    return None


def _account() -> str:
    """This process's account as `DOMAIN\\user` (`GetUserNameExW`'s SAM-compatible name),
    or `USERDOMAIN\\USERNAME` where that call is not there."""
    try:
        import ctypes

        secur32 = ctypes.WinDLL("secur32")  # type: ignore[attr-defined]
        size = ctypes.c_ulong(0)
        secur32.GetUserNameExW(2, None, ctypes.byref(size))
        buffer = ctypes.create_unicode_buffer(size.value or 256)
        if secur32.GetUserNameExW(2, buffer, ctypes.byref(size)):
            return buffer.value
    except (AttributeError, OSError):
        pass
    domain = os.environ.get("USERDOMAIN") or ""
    user = os.environ.get("USERNAME") or ""
    if not user:
        import getpass

        user = getpass.getuser()
    return f"{domain}\\{user}" if domain else user
