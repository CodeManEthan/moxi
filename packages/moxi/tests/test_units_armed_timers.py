"""`moxi.units.armed_timers`: the user's armed timers, with fake supervisors."""

from __future__ import annotations

import plistlib
import subprocess

from moxi import units
from moxi.units import _backend
from moxi.units._fence import Fence
from moxi.units._launchd import LaunchdBackend
from moxi.units._schtasks import NS, SchtasksBackend
from moxi.units._systemd import SystemdBackend


def _ran(cmd, out="", code=0, err=""):
    return subprocess.CompletedProcess(cmd, code, out, err)


class Manager:
    def __init__(self, root):
        self.root = root
        self.calls = []
        self.fragments = {
            "app.timer": root / "app.timer",
            "other.timer": root.parent / "other" / "other.timer",
            "system.timer": "/usr/lib/systemd/user/system.timer",
            "user-enabled.timer": "/usr/lib/systemd/user/user-enabled.timer",
            "transient.timer": "/run/user/1000/systemd/transient/transient.timer",
        }

    def __call__(self, cmd, *, env=None, timeout=None):
        args = tuple(a for a in cmd[2:] if a != "--")
        self.calls.append(args)
        if args[0] == "list-units":
            return _ran(cmd, "".join(f"{ref} loaded active waiting x\n"
                                     for ref in reversed(self.fragments)))
        refs = [arg for arg in args[2:] if not arg.startswith("--")]
        blocks = []
        for ref in refs:
            blocks.append("\n".join([
                f"Id={ref}",
                f"FragmentPath={self.fragments[ref]}",
                f"Transient={'yes' if ref == 'transient.timer' else 'no'}",
            ]))
        return _ran(cmd, "\n\n".join(blocks) + "\n")


def test_systemd_lists_the_users_file_enable_link_and_transient_timer(tmp_path):
    root = tmp_path / "user"
    root.mkdir()
    (root / "app.timer").write_text("[Timer]\n")
    wants = root / "timers.target.wants"
    wants.mkdir()
    (wants / "user-enabled.timer").symlink_to("/usr/lib/systemd/user/user-enabled.timer")
    manager = Manager(root)

    found = SystemdBackend(root).armed_timers(Fence("systemd", manager))

    assert found == units.ArmedTimers("systemd", (
        "app.timer", "transient.timer", "user-enabled.timer"))
    assert [call[0] for call in manager.calls] == ["list-units", "show"]


def test_systemd_inventory_failure_is_not_an_empty_success(tmp_path):
    def refused(cmd, *, env=None, timeout=None):
        return _ran(cmd, code=1, err="Failed to connect to bus")

    found = SystemdBackend(tmp_path).armed_timers(Fence("systemd", refused))
    assert not found.ok and found.refs == () and "Failed to connect" in found.problem


def test_the_public_call_uses_the_backend_and_runner(tmp_path):
    manager = Manager(tmp_path)
    with _backend.use(SystemdBackend(tmp_path)):
        found = units.armed_timers(runner=manager)
    assert found.backend == "systemd" and found.refs == ("transient.timer",)


def _plist(path, label, *, scheduled=True):
    body = {"Label": label, "ProgramArguments": ["/usr/bin/true"]}
    if scheduled:
        body["StartCalendarInterval"] = {"Hour": 3}
    path.write_bytes(plistlib.dumps(body))


def test_launchd_lists_scheduled_plists_from_this_accounts_agents_dir(tmp_path):
    agents = tmp_path / "you" / "Library" / "LaunchAgents"
    agents.mkdir(parents=True)
    _plist(agents / "com.example.mine.plist", "com.example.mine")
    _plist(agents / "com.example.daemon.plist", "com.example.daemon", scheduled=False)
    system = tmp_path / "Library" / "LaunchAgents"
    system.mkdir(parents=True)
    _plist(system / "com.example.system.plist", "com.example.system")
    (agents / "com.example.user-enabled.plist").symlink_to(
        system / "com.example.system.plist")
    other = tmp_path / "other" / "Library" / "LaunchAgents"
    other.mkdir(parents=True)
    _plist(other / "com.example.other.plist", "com.example.other")

    found = LaunchdBackend(agents=agents, uid=501).armed_timers(
        Fence("launchd", lambda *args, **kwargs: None))

    assert found == units.ArmedTimers(
        "launchd", ("com.example.mine", "com.example.system"))


def _task_xml(user, trigger="CalendarTrigger", *, enabled=True):
    flag = "true" if enabled else "false"
    return (f'<Task xmlns="{NS}"><Triggers><{trigger}><Enabled>{flag}</Enabled>'
            f'</{trigger}></Triggers><Principals><Principal><UserId>{user}</UserId>'
            f'</Principal></Principals><Settings><Enabled>{flag}</Enabled></Settings></Task>')


class Scheduler:
    def __init__(self, user):
        self.calls = []
        self.xml = {
            "\\Mine": _task_xml(user),
            "\\Microsoft\\Windows\\System": _task_xml(user),
            "\\Other": _task_xml("PC\\other"),
            "\\SystemUserTurnedOn": _task_xml(user, "TimeTrigger"),
            "\\Off": _task_xml(user, enabled=False),
        }

    def __call__(self, cmd, *, env=None, timeout=None):
        self.calls.append(tuple(cmd))
        if "/tn" not in cmd:
            return _ran(cmd, "".join(f'"{ref}","N/A","Ready"\n' for ref in self.xml))
        ref = cmd[cmd.index("/tn") + 1]
        return _ran(cmd, self.xml[ref])


def test_task_scheduler_lists_this_users_time_tasks_outside_microsoft():
    user = "PC\\ana"
    scheduler = Scheduler(user)

    found = SchtasksBackend(user=user).armed_timers(Fence("schtasks", scheduler))

    assert found == units.ArmedTimers(
        "schtasks", ("\\Mine", "\\SystemUserTurnedOn"))
    assert not any("\\Microsoft\\Windows\\System" in call for call in scheduler.calls[1:])
