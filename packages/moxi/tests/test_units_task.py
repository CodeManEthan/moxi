"""`moxi.units.register_task` and `remove_task`: one command's timer task on Windows,
driven through a fake `schtasks.exe` on every system, with a made-up SID and account."""

from __future__ import annotations

import os
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from moxi import units
from moxi.units import _schtasks, _task

N = {"t": _schtasks.NS}
SID = "S-1-5-21-1000-2000-3000-1001"
TASK = f"\\moxi-dev-timed-{SID}"
PY = os.path.abspath(os.path.join(os.sep, "uv", "python", "pythonw.exe"))
RUN_DIR = os.path.abspath(os.path.join(os.sep, "data", "moxi-dev", "timed", "ab12"))
MARK = f"moxi-dev timed: {RUN_DIR}"
AT = [(8, 0), (9, 0), (10, 0), (11, 0)]


class FakeSchtasks:
    """`schtasks.exe` over tasks kept in memory: `tasks` maps a task path to its XML text.

    `fail` maps a verb (`/create`, `/delete`, `/query-xml`) to the stderr it fails with;
    `fail_once` does the same for its next call only. `read_back`, when set, rewrites the
    XML a `/query /xml` gives. `files` records each `/create` file's path and raw bytes,
    and whether the file was still there after the call."""

    def __init__(self):
        self.tasks: dict[str, str] = {}
        self.calls: list[tuple[str, ...]] = []
        self.fail: dict[str, str] = {}
        self.fail_once: dict[str, str] = {}
        self.read_back = None
        self.files: list[tuple[str, bytes]] = []

    def _failing(self, verb):
        if verb in self.fail_once:
            return self.fail_once.pop(verb)
        return self.fail.get(verb)

    def __call__(self, cmd, *, env=None, timeout=None):
        verb = cmd[1]
        if verb == "/query" and cmd[-1] == "/xml":
            self.calls.append(("/query-xml", cmd[3]))
            err = self._failing("/query-xml")
            if err:
                return subprocess.CompletedProcess(cmd, 1, "", err)
            text = self.tasks.get(cmd[3])
            if text is None:
                return subprocess.CompletedProcess(cmd, 1, "", "ERROR: no such task")
            if self.read_back:
                text = self.read_back(text)
            return subprocess.CompletedProcess(cmd, 0, text, "")
        if verb == "/query":
            self.calls.append(("/query",))
            rows = "".join(f'"{t}","N/A","Ready"\r\n' for t in self.tasks)
            return subprocess.CompletedProcess(cmd, 0, rows, "")
        task = cmd[3]
        self.calls.append((verb, task))
        if verb == "/create":
            raw = Path(cmd[5]).read_bytes()
            self.files.append((cmd[5], raw))
        err = self._failing(verb)
        if err:
            return subprocess.CompletedProcess(cmd, 1, "", err)
        if verb == "/create":
            self.tasks[task] = raw.decode("utf-16")
        elif verb == "/delete":
            if self.tasks.pop(task, None) is None:
                return subprocess.CompletedProcess(cmd, 1, "", "ERROR: no such task")
        elif verb == "/end" and task not in self.tasks:
            return subprocess.CompletedProcess(cmd, 1, "", "ERROR: no such task")
        return subprocess.CompletedProcess(cmd, 0, "", "")


@pytest.fixture
def fake(monkeypatch):
    monkeypatch.setattr(_task, "backend", lambda: "schtasks")
    monkeypatch.setattr(_task, "_sid", lambda: SID)
    monkeypatch.setattr(_schtasks, "_account", lambda: "BOX\\ana")
    return FakeSchtasks()


def register(fake, **over):
    args = dict(at=AT, mark=MARK, cwd=RUN_DIR, limit_minutes=40, runner=fake)
    args.update(over)
    command = args.pop("command", [PY, "-I", os.path.join(RUN_DIR, "tick.py")])
    return units.register_task(args.pop("key", "moxi-dev-timed"), command, **args)


def parsed(text: str) -> ET.Element:
    return ET.fromstring(text.encode("utf-16"))


def test_the_task_is_the_key_and_this_accounts_sid_in_the_root(fake):
    done = register(fake)
    assert done == units.Registered(TASK, None)
    assert list(fake.tasks) == [TASK]


def test_two_accounts_get_two_tasks(fake, monkeypatch):
    register(fake)
    monkeypatch.setattr(_task, "_sid", lambda: "S-1-5-21-9")
    register(fake)
    assert sorted(fake.tasks) == sorted([TASK, "\\moxi-dev-timed-S-1-5-21-9"])


@pytest.mark.parametrize("key", ["Moxi", "a_b", "-a", "a-", "", "a b", "a\\b", "a--b"])
def test_a_key_outside_lowercase_letters_digits_and_hyphens_is_refused(fake, key):
    with pytest.raises(ValueError, match="task key"):
        register(fake, key=key)
    assert fake.calls == []


@pytest.mark.parametrize("mark", ["a\nb", "a\rb", " "])
def test_a_mark_that_is_not_one_line_is_refused(fake, mark):
    with pytest.raises(ValueError, match="one line"):
        register(fake, mark=mark)
    assert fake.calls == []


def test_a_relative_command_is_refused(fake):
    with pytest.raises(ValueError, match="absolute"):
        register(fake, command=["pythonw.exe", "tick.py"])


def test_the_xml_is_utf16_with_a_bom_and_holds_everything_written(fake):
    register(fake, command=[PY, "-I", os.path.join(RUN_DIR, "a & b", "tick.py")],
             cwd=os.path.join(RUN_DIR, "<dir>"))
    [(_, raw)] = fake.files
    assert raw[:2] in (b"\xff\xfe", b"\xfe\xff")
    root = parsed(raw.decode("utf-16"))
    assert root.find("t:RegistrationInfo/t:Source", N).text == MARK
    assert root.find("t:RegistrationInfo/t:Description", N) is None
    starts = [n.text for n in root.findall("t:Triggers/t:CalendarTrigger/t:StartBoundary", N)]
    assert [s[-8:] for s in starts] == ["08:00:00", "09:00:00", "10:00:00", "11:00:00"]
    assert len(root.findall("t:Triggers/t:CalendarTrigger/t:ScheduleByDay", N)) == 4
    settings = {child.tag.split("}")[1]: child.text for child in root.find("t:Settings", N)}
    assert settings == {
        "MultipleInstancesPolicy": "IgnoreNew", "DisallowStartIfOnBatteries": "false",
        "StopIfGoingOnBatteries": "false", "ExecutionTimeLimit": "PT40M",
        "StartWhenAvailable": "false", "Priority": "4", "WakeToRun": "false",
        "Enabled": "true"}
    principal = root.find("t:Principals/t:Principal", N)
    assert principal.find("t:UserId", N).text == "BOX\\ana"
    assert principal.find("t:LogonType", N).text == "InteractiveToken"
    assert principal.find("t:RunLevel", N).text == "LeastPrivilege"
    action = root.find("t:Actions/t:Exec", N)
    assert action.find("t:Command", N).text == PY
    assert action.find("t:Arguments", N).text == subprocess.list2cmdline(
        ["-I", os.path.join(RUN_DIR, "a & b", "tick.py")])
    assert action.find("t:WorkingDirectory", N).text == os.path.join(RUN_DIR, "<dir>")
    assert b"&amp;" in raw.decode("utf-16").encode() and b"&lt;dir&gt;" in (
        raw.decode("utf-16").encode())


@pytest.mark.parametrize("enabled, written", [(None, "true"), (True, "true"),
                                              (False, "false")])
def test_enabled_is_written_and_reads_back_as_written(fake, enabled, written):
    over = {} if enabled is None else {"enabled": enabled}
    assert register(fake, **over) == units.Registered(TASK, None)
    root = parsed(fake.tasks[TASK])
    assert root.find("t:Settings/t:Enabled", N).text == written


def test_a_task_registered_off_that_reads_back_on_is_put_back(fake):
    register(fake, mark="moxi-dev timed: earlier")
    earlier = fake.tasks[TASK]
    fake.read_back = lambda t: (t if "earlier" in t else t.replace(
        "<Enabled>false</Enabled>", "<Enabled>true</Enabled>"))
    with pytest.raises(OSError, match="its Enabled reads back otherwise than false.*"
                                      "earlier task was put back"):
        register(fake, enabled=False)
    assert fake.tasks[TASK] == earlier


def test_the_limit_comes_from_limit_minutes(fake):
    register(fake, limit_minutes=7)
    root = parsed(fake.tasks[TASK])
    assert root.find("t:Settings/t:ExecutionTimeLimit", N).text == "PT7M"


def test_the_temporary_file_is_gone_after_the_call(fake):
    register(fake)
    fake.fail["/create"] = "ERROR: access denied"
    with pytest.raises(OSError):
        register(fake)
    assert len(fake.files) == 3  # the first, the refused one and the put-back
    assert not any(os.path.exists(path) for path, _ in fake.files)


def test_the_earlier_mark_is_given_back(fake):
    register(fake, mark="moxi-dev timed: elsewhere")
    done = register(fake)
    assert done.earlier_mark == "moxi-dev timed: elsewhere"
    assert parsed(fake.tasks[TASK]).find("t:RegistrationInfo/t:Source", N).text == MARK


def test_the_earlier_task_is_read_before_the_new_one_is_made(fake):
    register(fake)
    fake.calls.clear()
    register(fake)
    assert fake.calls[:3] == [("/query",), ("/query-xml", TASK), ("/create", TASK)]


def _read_back_changes(text, what):
    return {
        "mark": lambda t: t.replace(MARK, "moxi-dev timed: other"),
        "triggers": lambda t: t.replace("T11:00:00", "T12:00:00"),
        "priority": lambda t: t.replace("<Priority>4</Priority>", "<Priority>7</Priority>"),
        "limit": lambda t: t.replace("PT40M", "PT72H"),
        "enabled": lambda t: t.replace("<Enabled>true</Enabled>",
                                       "<Enabled>false</Enabled>"),
    }[what](text)


@pytest.mark.parametrize("what", ["enabled", "limit", "mark", "priority", "triggers"])
def test_a_read_back_that_differs_puts_the_earlier_task_back_and_raises(fake, what):
    register(fake, mark="moxi-dev timed: earlier")
    earlier = fake.tasks[TASK]
    fake.read_back = lambda t: (t if "earlier" in t else _read_back_changes(t, what))
    said = {"mark": "mark", "triggers": "trigger times", "priority": "priority",
            "limit": "time limit", "enabled": "Enabled"}[what]
    with pytest.raises(OSError, match=f"its {said} reads? back otherwise.*"
                                      "earlier task was put back"):
        register(fake)
    assert fake.tasks[TASK] == earlier


@pytest.mark.parametrize("what", ["mark", "priority"])
def test_a_read_back_that_differs_with_no_earlier_task_deletes_the_new_one(fake, what):
    fake.read_back = lambda t: _read_back_changes(t, what)
    with pytest.raises(OSError, match="no task is left in its place"):
        register(fake)
    assert fake.tasks == {}


def test_a_read_back_that_fails_puts_the_earlier_task_back(fake, monkeypatch):
    register(fake, mark="moxi-dev timed: earlier")
    earlier = fake.tasks[TASK]
    reads = []
    failing = fake._failing

    def second_read_fails(verb):
        if verb == "/query-xml":
            reads.append(1)
            if len(reads) == 2:
                return "ERROR: read refused"
        return failing(verb)

    monkeypatch.setattr(fake, "_failing", second_read_fails)
    with pytest.raises(OSError, match="read refused.*earlier task was put back"):
        register(fake)
    assert fake.tasks[TASK] == earlier


def test_a_failed_create_puts_the_earlier_task_back_with_schtasks_text(fake):
    register(fake, mark="moxi-dev timed: earlier")
    earlier = fake.tasks[TASK]
    fake.fail_once["/create"] = "ERROR: The task XML is malformed."
    with pytest.raises(OSError, match="The task XML is malformed.*earlier task was put back"):
        register(fake)
    assert fake.tasks[TASK] == earlier
    assert [c for c in fake.calls if c[0] == "/create"][-1] == ("/create", TASK)


def test_a_failed_create_with_no_earlier_task_leaves_none(fake):
    fake.fail["/create"] = "ERROR: Access is denied."
    with pytest.raises(OSError, match="Access is denied.*no task is left"):
        register(fake)
    assert fake.tasks == {}


def test_an_earlier_task_that_cannot_be_put_back_says_so(fake):
    register(fake, mark="moxi-dev timed: earlier")
    fake.fail["/create"] = "ERROR: Access is denied."
    with pytest.raises(OSError, match="could not be put back"):
        register(fake)


def test_remove_task_ends_and_deletes_a_task_with_its_mark(fake):
    register(fake)
    fake.calls.clear()
    assert units.remove_task("moxi-dev-timed", mark=MARK, runner=fake) is True
    assert fake.tasks == {}
    assert fake.calls[-2:] == [("/end", TASK), ("/delete", TASK)]


def test_remove_task_leaves_a_task_with_another_mark(fake):
    register(fake, mark="moxi-dev timed: elsewhere")
    fake.calls.clear()
    called = []
    assert units.remove_task("moxi-dev-timed", mark=MARK,
                             on_owned=lambda: called.append(True), runner=fake) is False
    assert called == []
    assert TASK in fake.tasks
    assert not any(c[0] in ("/end", "/delete") for c in fake.calls)


def test_remove_task_with_no_task_returns_false(fake):
    assert units.remove_task("moxi-dev-timed", mark=MARK, runner=fake) is False
    assert fake.calls == [("/query",)]


def test_remove_task_calls_on_owned_after_the_mark_check_and_before_deleting(fake):
    register(fake)
    fake.calls.clear()
    seen = []

    def on_owned():
        seen.append((list(fake.calls), dict(fake.tasks)))

    assert units.remove_task("moxi-dev-timed", mark=MARK, on_owned=on_owned,
                             runner=fake) is True
    assert len(seen) == 1
    calls, tasks = seen[0]
    assert calls == [("/query",), ("/query-xml", TASK)]
    assert list(tasks) == [TASK]
    assert fake.calls[-2:] == [("/end", TASK), ("/delete", TASK)]


def test_remove_task_raises_when_the_delete_fails(fake):
    register(fake)
    fake.fail["/delete"] = "ERROR: Access is denied."
    with pytest.raises(OSError, match="Access is denied"):
        units.remove_task("moxi-dev-timed", mark=MARK, runner=fake)


def test_a_read_back_xml_in_another_form_still_matches():
    """Task Scheduler may give the XML back with no declaration, a time limit spelled
    out in hours and seconds, or no `Enabled`, which then reads as its default, true."""
    text = ('<Task xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">'
            f"<RegistrationInfo><Source>{MARK}</Source></RegistrationInfo>"
            "<Triggers><CalendarTrigger><StartBoundary>2000-01-01T08:00:00"
            "</StartBoundary></CalendarTrigger></Triggers>"
            "<Settings><Priority>4</Priority><ExecutionTimeLimit>PT0H40M0S"
            "</ExecutionTimeLimit></Settings></Task>")
    assert _task._differs(text, mark=MARK, times=((8, 0),), limit_minutes=40,
                          enabled=True) is None
    assert "Enabled" in _task._differs(text, mark=MARK, times=((8, 0),), limit_minutes=40,
                                       enabled=False)
    assert _task._mark("﻿" + '<?xml version="1.0" encoding="UTF-16"?>' + text) == MARK


@pytest.mark.parametrize("call", ["register", "remove"])
def test_both_calls_refuse_off_task_scheduler(fake, monkeypatch, call):
    monkeypatch.setattr(_task, "backend", lambda: "systemd")
    with pytest.raises(NotImplementedError):
        if call == "register":
            register(fake)
        else:
            units.remove_task("moxi-dev-timed", mark=MARK, runner=fake)
    assert fake.calls == []
