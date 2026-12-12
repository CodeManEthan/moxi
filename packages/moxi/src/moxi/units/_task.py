"""One command's timer task on Windows: `register_task` and `remove_task`.

A module's declared units go through `plan` and `apply`. A timer no module declares (a
tool's own schedule, run for one account) goes through these two calls instead, so every
task the core registers is written by one writer: the XML comes from `_schtasks.task_xml`
and its triggers from the same `_triggers` the declared timers use, and every
`schtasks` call goes through the fence.

The task is `\\<key>-<SID>` in the root of the Task Scheduler library, `<SID>` this
account's SID, so two accounts on one machine each get their own task and neither can
read, replace or end the other's. Every task registered here runs as this account with
`InteractiveToken` and `LeastPrivilege` (no stored password, no administrator), at
`Priority` 4, the normal priority class with normal I/O and memory priority (Task
Scheduler's default, 7, runs it below normal), with `IgnoreNew`, `StartWhenAvailable`
false (a missed time is not run later) and `WakeToRun` false.

`register_task` reads the earlier task, registers the new one from a temporary UTF-16
file, reads it back and checks it; when the registration or the check fails it puts the
earlier task back (or deletes the new one when there was none) and raises `OSError`.
`remove_task` ends and deletes a task only when its mark is the caller's. Neither takes
the core lock: neither touches a declared unit.
"""

from __future__ import annotations

import os
import re
import tempfile
import xml.etree.ElementTree as ET
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from . import _schtasks
from ._backend import Schedule, backend
from ._fence import Fence, Ran

#: The priority every task registered here runs at: the normal priority class.
PRIORITY = 4

_KEY = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_DECLARATION = re.compile(r"^\s*<\?xml[^>]*\?>")
_TIME = re.compile(r"T(\d{2}):(\d{2})")


@dataclass(frozen=True)
class Registered:
    """What `register_task` registered: the task's path, and the mark of the task it
    replaced (None when there was none)."""

    task: str
    earlier_mark: str | None


def register_task(key: str, command: Sequence[str], *, at: Sequence[tuple[int, int]],
                  mark: str, cwd: str, limit_minutes: int, enabled: bool = True,
                  runner=None) -> Registered:
    """Register this account's task `\\<key>-<SID>` to run `command` in `cwd` daily at
    each local time of `at` (`(hour, minute)`), stopped after `limit_minutes`, with
    `mark` as its `RegistrationInfo/Source`, replacing this account's earlier task of
    that key. `enabled` is the task's `Settings/Enabled`: a task registered with it
    false never fires until it is turned on.

    `command` is an absolute argv: its first item the action's `Command`, the rest its
    `Arguments`. `key` is lowercase letters, digits and hyphens, and `mark` one line;
    anything else is `ValueError`. `runner` is the fence's runner (a test passes a fake).
    Raises `NotImplementedError` where the supervisor isn't Task Scheduler, and `OSError`
    with `schtasks`' own text, saying what was put back, when the task couldn't be
    registered or didn't read back as written."""
    _require_schtasks()
    task = _task(key)
    times = _times(at)
    if "\n" in mark or "\r" in mark or not mark.strip():
        raise ValueError("a task's mark is one line of text")
    if not command or not os.path.isabs(command[0]):
        raise ValueError("a task's command starts with an absolute path")
    if isinstance(limit_minutes, bool) or not isinstance(limit_minutes, int) or (
            limit_minutes < 1):
        raise ValueError("limit_minutes is a whole number of minutes, 1 or more")
    fence = Fence("schtasks", runner)
    earlier = _read(task, fence)
    text = _xml(mark=mark, times=times, command=command, cwd=cwd,
                limit_minutes=limit_minutes, enabled=enabled)
    ran = _create(task, text, fence)
    if not ran.ok:
        raise OSError(f"{ran.failure()}; {_put_back(task, earlier, fence)}")
    try:
        problem = _differs(_read(task, fence), mark=mark, times=times,
                           limit_minutes=limit_minutes, enabled=enabled)
    except OSError as exc:
        problem = f"it could not be read back: {exc}"
    if problem:
        raise OSError(f"{task} was registered, but {problem}; "
                      f"{_put_back(task, earlier, fence)}")
    return Registered(task, None if earlier is None else _mark(earlier))


def remove_task(key: str, *, mark: str, on_owned: Callable[[], None] | None = None,
                runner=None) -> bool:
    """End and delete this account's task `\\<key>-<SID>` when its mark is `mark`, and
    return True. After the mark matches and before the task is ended, call `on_owned`
    when given. With no such task, or one with another mark, touch nothing, don't call
    `on_owned` and return False. Raises `OSError` with `schtasks`' text when the read or
    the delete fails, and `NotImplementedError` where the supervisor isn't Task
    Scheduler."""
    _require_schtasks()
    task = _task(key)
    fence = Fence("schtasks", runner)
    text = _read(task, fence)
    if text is None or _mark(text) != mark:
        return False
    if on_owned is not None:
        on_owned()
    fence.run("/end", task)  # a task that isn't running is no failure here
    ran = fence.run("/delete", task)
    if not ran.ok:
        raise OSError(ran.failure())
    return True


def _require_schtasks() -> None:
    found = backend()
    if found != "schtasks":
        raise NotImplementedError(
            f"one command's timer task is a Task Scheduler task; the supervisor here is "
            f"{found or 'none'}")


def _task(key: str) -> str:
    if not isinstance(key, str) or not _KEY.fullmatch(key):
        raise ValueError(f"a task key is lowercase letters, digits and hyphens, not {key!r}")
    return f"\\{key}-{_sid()}"


def _sid() -> str:
    from .. import _win

    return _win.user_sid()


def _times(at: Sequence[tuple[int, int]]) -> tuple[tuple[int, int], ...]:
    times = tuple(sorted({(int(hour), int(minute)) for hour, minute in at}))
    if not times or not all(0 <= h < 24 and 0 <= m < 60 for h, m in times):
        raise ValueError("at holds one or more local times as (hour, minute)")
    return times


def _xml(*, mark: str, times, command: Sequence[str], cwd: str, limit_minutes: int,
         enabled: bool) -> str:
    settings = [
        "    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>",
        "    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>",
        "    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>",
        f"    <ExecutionTimeLimit>PT{limit_minutes}M</ExecutionTimeLimit>",
        "    <StartWhenAvailable>false</StartWhenAvailable>",
        f"    <Priority>{PRIORITY}</Priority>",
        "    <WakeToRun>false</WakeToRun>",
        f"    <Enabled>{'true' if enabled else 'false'}</Enabled>",
    ]
    return _schtasks.task_xml(
        source=mark, description=None, user=_schtasks._account(),
        triggers=_schtasks._triggers(Schedule(at=times), mark), settings=settings,
        command=[str(part) for part in command], cwd=cwd)


def _read(task: str, fence: Fence) -> str | None:
    """The task's XML as Task Scheduler holds it, or None when the listing doesn't hold
    the task. Raises `OSError` when either read fails."""
    ran = fence.run("/query")
    if not ran.ok:
        raise OSError(ran.failure())
    if task.casefold() not in _schtasks._listed_tasks(ran.stdout):
        return None
    ran = fence.run("/query", task, "/xml")
    if not ran.ok:
        raise OSError(ran.failure())
    return ran.stdout


def _create(task: str, text: str, fence: Fence) -> Ran:
    """Register `text` as `task` from a temporary UTF-16 file, removed afterwards."""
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


def _put_back(task: str, earlier: str | None, fence: Fence) -> str:
    """Undo a registration that failed: register the earlier XML again, or delete the new
    task when there was none. Says what it did."""
    if earlier is None:
        ran = fence.run("/delete", task)
        if ran.ok or ran.returncode is not None and _absent(task, fence):
            return "no task is left in its place"
        return f"the new task could not be deleted: {ran.failure()}"
    ran = _create(task, earlier, fence)
    if ran.ok:
        return "the earlier task was put back"
    return f"the earlier task could not be put back: {ran.failure()}"


def _absent(task: str, fence: Fence) -> bool:
    ran = fence.run("/query")
    return ran.ok and task.casefold() not in _schtasks._listed_tasks(ran.stdout)


def _parse(text: str) -> ET.Element:
    """The task XML `text`, parsed. Its declaration is dropped first: the text is already
    decoded, whatever encoding the declaration names. A NUL between characters (UTF-16
    read as single bytes) is dropped too."""
    if "\x00" in text:
        text = text.replace("\x00", "")
    return ET.fromstring(_DECLARATION.sub("", text.lstrip("﻿"), count=1))


def _find(root: ET.Element, path: str) -> list[ET.Element]:
    ns = {"t": _schtasks.NS}
    return root.findall("/".join(f"t:{part}" for part in path.split("/")), ns)


def _mark(text: str) -> str | None:
    """The task's `RegistrationInfo/Source`, or None when it has none or doesn't parse."""
    try:
        found = _find(_parse(text), "RegistrationInfo/Source")
    except ET.ParseError:
        return None
    return (found[0].text or "").strip() if found else None


def _differs(text: str | None, *, mark: str, times, limit_minutes: int,
             enabled: bool) -> str | None:
    """What in the task read back differs from what was written, or None."""
    if text is None:
        return "Task Scheduler doesn't list it"
    try:
        root = _parse(text)
    except ET.ParseError as exc:
        return f"its XML doesn't parse: {exc}"
    source = _find(root, "RegistrationInfo/Source")
    if not source or (source[0].text or "").strip() != mark:
        return "its mark reads back otherwise"
    starts = [_TIME.search(node.text or "") for node in
              _find(root, "Triggers/CalendarTrigger/StartBoundary")]
    read = tuple(sorted((int(m.group(1)), int(m.group(2))) for m in starts if m))
    if read != tuple(times) or len(starts) != len(times):
        return "its trigger times read back otherwise"
    priority = _find(root, "Settings/Priority")
    if not priority or (priority[0].text or "").strip() != str(PRIORITY):
        return f"its priority reads back otherwise than {PRIORITY}"
    limit = _find(root, "Settings/ExecutionTimeLimit")
    if not limit or not _same_limit((limit[0].text or "").strip(), limit_minutes):
        return f"its time limit reads back otherwise than {limit_minutes} minutes"
    switch = _find(root, "Settings/Enabled")
    # Task Scheduler may leave out a setting at its default, and Enabled's is true.
    held = (switch[0].text or "").strip() if switch else "true"
    want = "true" if enabled else "false"
    if held != want:
        return f"its Enabled reads back otherwise than {want}"
    return None


_DURATION = re.compile(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?")


def _same_limit(text: str, minutes: int) -> bool:
    """Whether the duration `text` (`PT40M`, or as Task Scheduler may rewrite it,
    `PT0H40M0S`) is `minutes` minutes."""
    found = _DURATION.fullmatch(text)
    if not found or text in ("P", "PT"):
        return False
    days, hours, mins, secs = (int(g or 0) for g in found.groups())
    return ((days * 24 + hours) * 60 + mins) * 60 + secs == minutes * 60
