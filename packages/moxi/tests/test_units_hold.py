"""Holding a foreign daemon's next start, with fake supervisors."""

from __future__ import annotations

import json
import plistlib
import subprocess

import pytest

from moxi import units
from moxi.units import _backend, _state
from moxi.units._launchd import LaunchdBackend
from moxi.units._schtasks import SchtasksBackend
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
  <Settings><Enabled>{enabled}</Enabled><RestartOnFailure><Interval>PT1M</Interval>
  <Count>3</Count></RestartOnFailure></Settings>
  <Actions><Exec><Command>C:\\backup.exe</Command></Exec></Actions>
</Task>
"""


class Tasks:
    """The Task Scheduler calls used by hold, release, status and definition."""

    def __init__(self):
        self.enabled = True
        self.calls: list[tuple[str, ...]] = []

    def __call__(self, cmd, *, env=None, timeout=None):
        if cmd[0] == "powershell.exe":
            self.calls.append(("tasks",))
            body = [{"path": "\\", "name": "Backup", "state": "Running",
                     "enabled": self.enabled, "last_run": "2026-12-20T01:02:03",
                     "last_result": 0x41301}]
            return _ran(cmd, json.dumps(body))
        args = tuple(cmd[1:])
        self.calls.append(args)
        if args[:3] == ("/query", "/tn", "\\Backup"):
            return _ran(cmd, TASK_XML.format(enabled=str(self.enabled).lower()))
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


def test_a_hold_stopped_after_its_disable_reads_held_and_is_released(world):
    (key,) = _keys_after_hold(world)
    _state.record_hold(key, disabled=False, placed=False)
    assert world.held() is True
    assert world.release().ok and world.enabled and _state.holds() == {}


def test_status_leaves_the_record_of_a_hold_being_placed(world):
    (key,) = _keys_after_hold(world)
    _state.record_hold(key, disabled=False, placed=False)
    world.person_sets(enabled=True)
    assert world.held() is False and set(_state.holds()) == {key}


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
