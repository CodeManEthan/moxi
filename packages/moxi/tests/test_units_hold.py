"""Holding a foreign daemon's next start, with fake supervisors."""

from __future__ import annotations

import json
import os
import plistlib
import subprocess
import sys
import time

import pytest

from moxi import units
from moxi.units import _backend, _state
from moxi.units._launchd import LaunchdBackend, _hold_key as _launchd_hold_key
from moxi.units._schtasks import SchtasksBackend, _hold_key as _task_hold_key
from moxi.units._systemd import SystemdBackend, hold_dropin_name


def _ran(cmd, out="", code=0, err=""):
    return subprocess.CompletedProcess(cmd, code, out, err)


class Manager:
    """The systemd calls used by hold, release, status and definition."""

    def __init__(self, root):
        self.root = root
        self.calls: list[tuple[str, ...]] = []

    @property
    def dropin(self):
        return self.root / "backup.service.d" / hold_dropin_name()

    def __call__(self, cmd, *, env=None, timeout=None):
        args = tuple(a for a in cmd[2:] if a != "--")
        self.calls.append(args)
        if args == ("daemon-reload",):
            return _ran(cmd)
        if args[:2] == ("show", "--property=Version"):
            return _ran(cmd, "Version=257\n")
        if args[:2] == ("show", "--property=Id,LoadState"):
            return _ran(cmd, f"Id={args[-1]}\nLoadState=loaded\n")
        if args[:2] == ("show", "--property=Id,Triggers"):
            return _ran(cmd, f"Id={args[-1]}\nTriggers=backup.service\n")
        if args[0] == "show" and args[-1] == "backup.service":
            paths = str(self.dropin) if self.dropin.is_file() else ""
            lines = [
                "Id=backup.service", "LoadState=loaded", "ActiveState=active",
                "SubState=running", "MainPID=123", "UnitFileState=enabled",
                f"DropInPaths={paths}",
                "ExecStartEx={ path=/opt/backup ; argv[]=/opt/backup ; flags= ; "
                "start_time=[] ; stop_time=[] ; pid=0 ; code= ; status=0 }",
            ]
            if self.dropin.is_file():
                lines.append(
                    "ExecConditionEx={ path=/usr/bin/false ; argv[]=/usr/bin/false ; "
                    "flags= ; start_time=[] ; stop_time=[] ; pid=0 ; code= ; status=0 }")
            return _ran(cmd, "\n".join(lines) + "\n")
        raise AssertionError(args)


def test_systemd_hold_and_release_keep_the_process_and_read_back(tmp_path):
    manager = Manager(tmp_path)
    backend = SystemdBackend(tmp_path)
    with _backend.use(backend):
        before = units.definition("backup.service", runner=manager).digest
        held = units.hold("backup.service", runner=manager)
        state, = units.status([], foreign=["backup.service"], runner=manager)
        during = units.definition("backup.service", runner=manager).digest
        released = units.release("backup.service", runner=manager)
        after = units.definition("backup.service", runner=manager).digest
    assert held.ok and released.ok
    assert state.state == "active" and state.pid == 123 and state.held is True
    assert before == during == after
    assert not manager.dropin.exists()
    assert [call[0] for call in manager.calls].count("daemon-reload") == 2
    assert not any(call[0] in ("start", "stop", "restart") for call in manager.calls)


def test_systemd_hold_refuses_an_old_manager_without_writing(tmp_path):
    class Old(Manager):
        def __call__(self, cmd, *, env=None, timeout=None):
            args = tuple(a for a in cmd[2:] if a != "--")
            if args[:2] == ("show", "--property=Version"):
                return _ran(cmd, "Version=242\n")
            return super().__call__(cmd, env=env, timeout=timeout)

    manager = Old(tmp_path)
    with _backend.use(SystemdBackend(tmp_path)):
        acted = units.hold("backup.service", runner=manager)
    assert not acted.ok and acted.lines == (
        "systemd 242 has no ExecCondition= (it needs 243); not held",)
    assert not manager.dropin.exists()


def test_systemd_hold_never_takes_a_timer_or_moxis_unit(tmp_path):
    manager = Manager(tmp_path)
    with _backend.use(SystemdBackend(tmp_path)):
        timer = units.hold("backup.timer", runner=manager)
        own = units.hold("moxi-demo-relay.service", runner=manager)
    assert not timer.ok and "timer" in timer.lines[0]
    assert not own.ok and "own unit namespace" in own.lines[0]


class Launchctl:
    """The launchd calls used by hold, release and status."""

    domain = "gui/501"

    def __init__(self, label):
        self.label = label
        self.disabled = False
        self.calls: list[tuple[str, ...]] = []

    def __call__(self, cmd, *, env=None, timeout=None):
        args = tuple(cmd[1:])
        self.calls.append(args)
        if args[0] == "disable":
            self.disabled = True
        elif args[0] == "enable":
            self.disabled = False
        elif args[0] == "print":
            flag = (f'\t\t"{self.label}" => disabled\n' if self.disabled else "")
            return _ran(cmd, f"{self.domain} = {{\n\tservices = {{\n"
                        f"\t\t123 - {self.label}\n\t}}\n"
                        f"\tdisabled services = {{\n{flag}\t}}\n}}\n")
        else:
            raise AssertionError(args)
        return _ran(cmd)


def test_launchd_hold_and_release_keep_the_loaded_process_and_digest(tmp_path):
    label = "com.example.backup"
    path = tmp_path / f"{label}.plist"
    path.write_bytes(plistlib.dumps({"Label": label,
                                     "ProgramArguments": ["/opt/backup"],
                                     "KeepAlive": {"SuccessfulExit": False}}))
    launchctl = Launchctl(label)
    backend = LaunchdBackend(agents=tmp_path, uid=501)
    with _backend.use(backend):
        before = units.definition(label, runner=launchctl).digest
        held = units.hold(label, runner=launchctl)
        state, = units.status([], foreign=[label], runner=launchctl)
        during = units.definition(label, runner=launchctl).digest
        released = units.release(label, runner=launchctl)
        after = units.definition(label, runner=launchctl).digest
    assert held.ok and released.ok
    assert state.state == "active" and state.pid == 123 and state.held is True
    assert before == during == after
    assert [call[0] for call in launchctl.calls] == ["print", "disable", "print", "enable"]


TASK_XML = """<?xml version="1.0" encoding="UTF-16"?>
<Task xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <Triggers>{trigger}</Triggers>
  <Settings><Enabled>{enabled}</Enabled><RestartOnFailure><Interval>PT1M</Interval>
  <Count>3</Count></RestartOnFailure></Settings>
  <Actions><Exec><Command>C:\\backup.exe</Command></Exec></Actions>
</Task>
"""


class Tasks:
    """The Task Scheduler calls used by hold, release, status and definition."""

    def __init__(self):
        self.enabled = True
        self.trigger = "<LogonTrigger><Enabled>true</Enabled></LogonTrigger>"
        self.denied: set[str] = set()
        self.calls: list[tuple[str, ...]] = []

    def __call__(self, cmd, *, env=None, timeout=None):
        if cmd[0] == "powershell.exe":
            self.calls.append(("tasks",))
            if "tasks" in self.denied:
                return _ran(cmd, code=1, err="Get-ScheduledTask : Access denied")
            body = [{"path": "\\", "name": "Backup", "state": "Running",
                     "enabled": self.enabled, "last_run": "2026-12-20T01:02:03",
                     "last_result": 0x41301}]
            return _ran(cmd, json.dumps(body))
        args = tuple(cmd[1:])
        self.calls.append(args)
        if args[:3] == ("/query", "/tn", "\\Backup"):
            if "/query" in self.denied:
                return _ran(cmd, code=1, err="ERROR: Access is denied.")
            return _ran(cmd, TASK_XML.format(enabled=str(self.enabled).lower(),
                                             trigger=self.trigger))
        if args[:3] == ("/change", "/tn", "\\Backup"):
            self.enabled = args[3] == "/enable"
            return _ran(cmd)
        raise AssertionError(args)


def test_task_hold_and_release_keep_the_running_task_and_digest():
    tasks = Tasks()
    with _backend.use(SchtasksBackend()):
        before = units.definition("Backup", runner=tasks).digest
        held = units.hold("Backup", runner=tasks)
        state, = units.status([], foreign=["Backup"], kinds={"Backup": "daemon"},
                              runner=tasks)
        during = units.definition("Backup", runner=tasks).digest
        released = units.release("Backup", runner=tasks)
        after = units.definition("Backup", runner=tasks).digest
    assert held.ok and released.ok
    assert state.state == "active" and state.held is True
    assert before == during == after
    assert not any(call[0] in ("/run", "/end") for call in tasks.calls)
    assert [call for call in tasks.calls if call[0] == "/change"] == [
        ("/change", "/tn", "\\Backup", "/disable"),
        ("/change", "/tn", "\\Backup", "/enable"),
    ]


# -- a hold is told apart from a disable a person made ------------------------------------------

class World:
    """One supervisor with one on/off setting: its ref, its fake and its backend."""

    def __init__(self, system, tmp_path):
        self.system = system
        if system == "launchd":
            self.ref = "com.example.backup"
            self.plist = tmp_path / f"{self.ref}.plist"
            self.write_plist()
            self.fake = Launchctl(self.ref)
            self.backend = LaunchdBackend(agents=tmp_path, uid=501)
        else:
            self.ref = "Backup"
            self.fake = Tasks()
            self.backend = SchtasksBackend()

    def write_plist(self, **more):
        self.plist.write_bytes(plistlib.dumps(
            {"Label": self.ref, "ProgramArguments": ["/opt/backup"], **more}))

    @property
    def enabled(self):
        return not self.fake.disabled if self.system == "launchd" else self.fake.enabled

    def person_sets(self, *, enabled):
        if self.system == "launchd":
            self.fake.disabled = not enabled
        else:
            self.fake.enabled = enabled

    def hold(self):
        return units.hold(self.ref, runner=self.fake)

    def release(self):
        return units.release(self.ref, runner=self.fake)

    def held(self):
        state, = units.status([], foreign=[self.ref], kinds={self.ref: "daemon"},
                              runner=self.fake)
        return state.held


@pytest.fixture(params=["launchd", "schtasks"])
def world(request, tmp_path):
    found = World(request.param, tmp_path)
    with _backend.use(found.backend):
        yield found


def test_a_daemon_a_person_disabled_is_not_held_and_release_leaves_it(world):
    world.person_sets(enabled=False)
    assert world.held() is False
    world.fake.calls.clear()
    released = world.release()
    assert released.ok and "is not held" in released.lines[0]
    assert not world.enabled and world.fake.calls == []


def test_a_release_with_no_hold_calls_nothing(world):
    assert world.release().ok
    assert world.enabled and world.fake.calls == [] and not _state.path().exists()


def test_a_daemon_disabled_before_its_hold_stays_disabled_after_release(world):
    world.person_sets(enabled=False)
    assert world.hold().ok and world.held() is True
    assert world.hold().ok and world.held() is True
    assert world.release().ok
    assert not world.enabled and world.held() is False and _state.holds() == {}


def test_a_second_hold_keeps_what_was_there_before_the_first(world):
    assert world.hold().ok and world.hold().ok
    assert world.held() is True and not world.enabled
    assert world.release().ok
    assert world.enabled and world.held() is False


def test_a_held_daemon_a_person_enabled_is_not_held_and_its_record_goes(world):
    assert world.hold().ok and len(_state.holds()) == 1
    world.person_sets(enabled=True)
    assert world.held() is False and _state.holds() == {}
    world.person_sets(enabled=False)
    assert world.held() is False
    assert world.release().ok and not world.enabled


def test_release_drops_the_record_of_a_hold_a_person_ended(world):
    assert world.hold().ok
    world.person_sets(enabled=True)
    assert world.release().ok
    assert world.enabled and _state.holds() == {}


def test_a_hold_the_supervisor_refuses_leaves_no_record(world):
    def runner(cmd, *, env=None, timeout=None):
        if "disable" in cmd or "/disable" in cmd:
            return _ran(cmd, code=5, err="Access is denied.")
        return world.fake(cmd, env=env, timeout=timeout)

    acted = units.hold(world.ref, runner=runner)
    assert not acted.ok and "Access is denied." in acted.lines[0]
    assert world.enabled and world.held() is False and _state.holds() == {}


def test_a_hold_is_not_placed_when_the_daemon_cannot_be_read(world):
    calls = []

    def runner(cmd, *, env=None, timeout=None):
        calls.append(cmd)
        return _ran(cmd, code=1, err="no answer")

    acted = units.hold(world.ref, runner=runner)
    assert not acted.ok and acted.lines[0].endswith("no answer; not held")
    assert len(calls) == 1 and _state.holds() == {}


def test_a_release_the_supervisor_refuses_keeps_the_hold(world):
    assert world.hold().ok
    acted = units.release(world.ref, runner=lambda cmd, *, env=None, timeout=None:
                          _ran(cmd, code=5, err="Access is denied."))
    assert not acted.ok and world.held() is True
    assert world.release().ok and world.enabled


def test_a_hold_stopped_before_it_was_placed_is_not_held(world):
    """The disable ran and the unit is off, but the entry was never marked placed.
    That is not a hold, so release leaves the unit disabled and the entry goes."""
    (key,) = _keys_after_hold(world)
    _state.record_hold(key, disabled=False, placed=False)
    assert not world.enabled
    assert world.held() is False and _state.holds() == {}
    world.fake.calls.clear()
    released = world.release()
    assert released.ok and "is not held" in released.lines[0]
    assert not world.enabled and world.fake.calls == []


def test_status_drops_an_unplaced_record_and_the_unit_stays_enabled(world):
    _state.record_hold(_record_key(world), disabled=False, placed=False)
    assert world.held() is False and world.enabled and _state.holds() == {}


def test_a_person_disabling_after_an_unplaced_record_is_not_a_hold(world):
    """A hold stopped after its record and before its disable. The unit is still on,
    then a person turns it off. Status must not read that as Moxi's hold."""
    _state.record_hold(_record_key(world), disabled=False, placed=False)
    assert world.enabled
    world.person_sets(enabled=False)
    assert world.held() is False and not world.enabled and _state.holds() == {}


def test_release_drops_an_unplaced_record_and_leaves_the_unit_disabled(world):
    _state.record_hold(_record_key(world), disabled=False, placed=False)
    world.person_sets(enabled=False)
    world.fake.calls.clear()
    released = world.release()
    assert released.ok and "is not held" in released.lines[0]
    assert not world.enabled and world.fake.calls == [] and _state.holds() == {}


def test_a_hold_that_completes_still_reads_held(world):
    assert world.hold().ok
    assert world.held() is True and not world.enabled
    assert world.release().ok and world.enabled and world.held() is False


def test_a_status_beside_a_hold_between_its_steps_keeps_the_entry(world, tmp_path):
    """While hold still has the core lock, between the unplaced record and the disable,
    a status in another process must not drop the entry, even when it reads the unit
    as disabled. Once the hold finishes, the unit reads held."""
    ready = tmp_path / "ready"
    go = tmp_path / "go"
    result = tmp_path / "result"
    agents = world.plist.parent if world.system == "launchd" else tmp_path
    proc = subprocess.Popen(
        [sys.executable, "-c", _BESIDE, world.system, world.ref, str(agents),
         str(ready), str(go), str(result)],
        env=os.environ.copy(), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

    def runner(cmd, *, env=None, timeout=None):
        args = tuple(cmd[1:])
        pausing = (args[:1] == ("disable",) if world.system == "launchd"
                   else "/disable" in args)
        if pausing:
            ready.write_text("ready")
            deadline = time.monotonic() + 20
            while not go.exists():
                if proc.poll() is not None:
                    raise AssertionError(proc.stderr.read())
                if time.monotonic() >= deadline:
                    raise AssertionError("the other status did not finish")
                time.sleep(0.02)
        return world.fake(cmd, env=env, timeout=timeout)

    try:
        acted = units.hold(world.ref, runner=runner)
        out = proc.communicate(timeout=20)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5)
    assert proc.returncode == 0, out[1]
    report = json.loads(result.read_text())
    assert report["held"] is False and report["keys"] == [_record_key(world)]
    assert acted.ok and world.held() is True and not world.enabled


_BESIDE = """\
import json, sys, time
from pathlib import Path

system, ref, agents, ready, go, result = sys.argv[1:7]
ready_path, go_path, result_path = Path(ready), Path(go), Path(result)
deadline = time.monotonic() + 20
while not ready_path.exists():
    if time.monotonic() >= deadline:
        raise SystemExit("the hold did not reach its disable")
    time.sleep(0.02)
try:
    import subprocess

    from moxi import units
    from moxi.units import _backend, _state

    if system == "launchd":
        from moxi.units._launchd import LaunchdBackend

        class Runner:
            def __call__(self, cmd, *, env=None, timeout=None):
                text = ("gui/501 = {\\n\\tservices = {\\n"
                        f"\\t\\t123 - {ref}\\n\\t}}\\n"
                        "\\tdisabled services = {\\n"
                        f'\\t\\t"{ref}" => disabled\\n'
                        "\\t}}\\n}\\n")
                return subprocess.CompletedProcess(cmd, 0, text, "")

        backend = LaunchdBackend(agents=Path(agents), uid=501)
    else:
        from moxi.units._schtasks import SchtasksBackend

        class Runner:
            def __call__(self, cmd, *, env=None, timeout=None):
                if cmd[0] == "powershell.exe":
                    body = [{"path": "\\\\", "name": ref, "state": "Running",
                             "enabled": False, "last_run": "2026-12-20T01:02:03",
                             "last_result": 0}]
                    return subprocess.CompletedProcess(cmd, 0, json.dumps(body), "")
                return subprocess.CompletedProcess(cmd, 1, "", "not used")

        backend = SchtasksBackend()
    with _backend.use(backend):
        state, = units.status([], foreign=[ref], kinds={ref: "daemon"}, runner=Runner())
    result_path.write_text(json.dumps({
        "held": state.held, "enabled": state.enabled, "state": state.state,
        "detail": state.detail, "keys": sorted(_state.holds())}))
except Exception as exc:
    result_path.write_text(json.dumps({"error": f"{type(exc).__name__}: {exc}"}))
    raise
finally:
    go_path.write_text("1")
"""


def _record_key(world):
    if world.system == "launchd":
        return _launchd_hold_key(world.ref)
    ref = world.ref if world.ref.startswith("\\") else "\\" + world.ref
    return _task_hold_key(ref)


def _keys_after_hold(world):
    assert world.hold().ok
    return list(_state.holds())


def test_a_plist_disabled_by_its_own_key_is_left_to_it(tmp_path):
    world = World("launchd", tmp_path)
    world.write_plist(Disabled=True)
    with _backend.use(world.backend):
        assert world.held() is False
        assert world.hold().ok and world.held() is True
        assert world.release().ok and world.held() is False
    assert not any(call[0] in ("enable", "disable") for call in world.fake.calls)


def test_holds_and_timers_share_the_record_without_touching_each_other():
    _state.record("demo", "sweep", "d1")
    _state.record_hold("launchd:com.example.a", disabled=False, placed=True)
    _state.record_hold("launchd:com.example.b", disabled=True, placed=True)
    old = _state.holds()["launchd:com.example.a"]
    _state.forget_hold("launchd:com.example.a", seen={**old, "placed": False})
    assert set(_state.holds()) == {"launchd:com.example.a", "launchd:com.example.b"}
    _state.forget_hold("launchd:com.example.a", seen=old)
    _state.forget("demo")
    assert set(_state.holds()) == {"launchd:com.example.b"}
    assert _state.recorded("demo", "sweep") is None
    _state.forget_hold("launchd:com.example.b")
    assert _state.read() == {}


def test_a_task_is_one_unit_however_its_ref_is_written():
    tasks = Tasks()
    with _backend.use(SchtasksBackend()):
        assert units.hold("Backup", runner=tasks).ok
        assert units.release("\\Backup", runner=tasks).ok
    assert tasks.enabled and _state.holds() == {}


# -- which units are daemons, and a denied task read ----------------------------------------------

@pytest.mark.parametrize("trigger", [
    "<TimeTrigger><Repetition><Interval>PT5M</Interval></Repetition></TimeTrigger>",
    "<CalendarTrigger><ScheduleByDay><DaysInterval>1</DaysInterval></ScheduleByDay>"
    "</CalendarTrigger>",
    "<LogonTrigger /><TimeTrigger><Enabled>false</Enabled></TimeTrigger>",
])
def test_a_scheduled_task_is_refused_as_a_timer(trigger):
    tasks = Tasks()
    tasks.trigger = trigger
    with _backend.use(SchtasksBackend()):
        acted = units.hold("Backup", runner=tasks)
    assert not acted.ok and acted.lines == ("Backup is a timer; hold takes a daemon",)
    assert tasks.enabled and _state.holds() == {}


@pytest.mark.parametrize("schedule", [
    {"StartInterval": 300}, {"StartCalendarInterval": {"Hour": 3, "Minute": 0}}])
def test_a_scheduled_label_is_refused_as_a_timer(tmp_path, schedule):
    world = World("launchd", tmp_path)
    world.write_plist(**schedule)
    with _backend.use(world.backend):
        acted = world.hold()
    assert not acted.ok and acted.lines == (f"{world.ref} is a timer; hold takes a daemon",)
    assert world.fake.calls == [] and _state.holds() == {}


def test_a_held_task_given_a_schedule_is_still_released():
    tasks = Tasks()
    with _backend.use(SchtasksBackend()):
        assert units.hold("Backup", runner=tasks).ok
        tasks.trigger = "<TimeTrigger />"
        assert units.release("Backup", runner=tasks).ok
    assert tasks.enabled


def test_status_reads_held_from_the_xml_where_the_task_read_is_denied(tmp_path):
    world = World("schtasks", tmp_path)
    world.fake.denied = {"tasks"}

    def read():
        state, = units.status([], foreign=["Backup"], kinds={"Backup": "daemon"},
                              runner=world.fake)
        return state

    with _backend.use(world.backend):
        before = read()
        assert world.hold().ok
        during = read()
        assert world.release().ok
        after = read()
        world.person_sets(enabled=False)
        by_hand = read()
    assert [(s.enabled, s.held) for s in (before, during, after, by_hand)] == [
        (True, False), (False, True), (True, False), (False, False)]
    # The XML doesn't say whether the task runs, so the state stays unread.
    assert during.state == "unknown" and "Access denied" in during.detail


def test_status_reads_no_hold_where_both_task_reads_are_denied(tmp_path):
    world = World("schtasks", tmp_path)
    with _backend.use(world.backend):
        assert world.hold().ok
        world.fake.denied = {"tasks", "/query"}
        assert world.held() is None
    assert len(_state.holds()) == 1


# -- systemd: the directory around the drop-in ----------------------------------------------------

def test_systemd_release_leaves_a_dropin_dir_that_was_there_before(tmp_path):
    manager = Manager(tmp_path)
    manager.dropin.parent.mkdir()
    with _backend.use(SystemdBackend(tmp_path)):
        assert units.hold("backup.service", runner=manager).ok
        assert units.hold("backup.service", runner=manager).ok
        assert units.release("backup.service", runner=manager).ok
    assert manager.dropin.parent.is_dir() and not manager.dropin.exists()


def test_systemd_release_removes_the_dropin_dir_its_hold_made(tmp_path):
    manager = Manager(tmp_path)
    with _backend.use(SystemdBackend(tmp_path)):
        assert units.hold("backup.service", runner=manager).ok
        assert units.hold("backup.service", runner=manager).ok
        assert units.release("backup.service", runner=manager).ok
    assert not manager.dropin.parent.exists()


def test_systemd_release_keeps_a_file_someone_put_beside_its_hold(tmp_path):
    manager = Manager(tmp_path)
    with _backend.use(SystemdBackend(tmp_path)):
        assert units.hold("backup.service", runner=manager).ok
        other = manager.dropin.with_name("10-mine.conf")
        other.write_text("[Service]\n")
        assert units.release("backup.service", runner=manager).ok
    assert other.is_file() and not manager.dropin.exists()


def test_systemd_release_with_no_hold_changes_nothing(tmp_path):
    manager = Manager(tmp_path)
    manager.dropin.parent.mkdir()
    with _backend.use(SystemdBackend(tmp_path)):
        assert units.release("backup.service", runner=manager).ok
    assert manager.calls == [] and manager.dropin.parent.is_dir()
