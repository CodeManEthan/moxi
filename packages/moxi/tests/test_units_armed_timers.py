"""`moxi.units.armed_timers`: the user's armed timers, with fake supervisors."""

from __future__ import annotations

import plistlib
import subprocess
import sys

import pytest

from moxi import _win, units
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


def _launchd(agents):
    return LaunchdBackend(agents=agents, uid=501).armed_timers(
        Fence("launchd", lambda *args, **kwargs: None))


def test_a_launch_agent_that_cannot_be_parsed_is_a_failed_read_beside_the_timers(tmp_path):
    both = {"Label": "com.example.both", "ProgramArguments": ["/usr/bin/true"],
            "StartInterval": 600, "KeepAlive": True}
    (tmp_path / "com.example.both.plist").write_bytes(plistlib.dumps(both))
    del both["StartInterval"]
    (tmp_path / "com.example.kept.plist").write_bytes(
        plistlib.dumps({**both, "Label": "com.example.kept"}))
    (tmp_path / "com.example.broken.plist").write_text("<plist><dict><key>Label")

    found = _launchd(tmp_path)

    assert found.refs == ("com.example.both",) and not found.ok
    assert "com.example.broken.plist cannot be read as a plist" in found.problem
    assert "com.example.kept" not in found.problem


@pytest.mark.parametrize("body", [
    plistlib.dumps(["not", "a", "dict"]),
    b"",
    b"bplist00 cut short",
    b"<plist><dict><key>When</key><date>soon</date></dict></plist>",
], ids=["a list", "empty", "cut short", "a bad date"])
def test_every_kind_of_unreadable_plist_names_its_file(tmp_path, body):
    (tmp_path / "com.example.bad.plist").write_bytes(body)
    found = _launchd(tmp_path)
    assert found.refs == () and "com.example.bad.plist" in found.problem


def test_a_launch_agent_that_cannot_be_opened_is_a_failed_read(tmp_path):
    (tmp_path / "com.example.gone.plist").symlink_to(tmp_path / "nowhere")
    found = _launchd(tmp_path)
    assert "com.example.gone.plist cannot be opened" in found.problem


def test_a_launch_agents_directory_that_cannot_be_listed_is_a_failed_read(tmp_path):
    (tmp_path / "file").write_text("")
    assert "directory cannot be read" in _launchd(tmp_path / "file").problem
    assert _launchd(tmp_path / "absent") == units.ArmedTimers("launchd")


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

    backend = _backend_of({"pc\\ana": MINE, "pc\\other": OTHERS})
    found = backend.armed_timers(Fence("schtasks", scheduler))

    assert found == units.ArmedTimers(
        "schtasks", ("\\Mine", "\\SystemUserTurnedOn"))
    assert not any("\\Microsoft\\Windows\\System" in call for call in scheduler.calls[1:])


MINE = "S-1-5-21-1111111111-2222222222-3333333333-1001"
OTHERS = "S-1-5-21-1111111111-2222222222-3333333333-1002"


def _backend_of(names, *, asked=None):
    """The backend of the account `MINE`, where `names` maps the account names Windows
    can resolve to their SIDs."""
    def lookup(name):
        if asked is not None:
            asked.append(name)
        return names.get(name.casefold())

    return SchtasksBackend(user="PC\\ana", sid=MINE, lookup_sid=lookup)


def _scheduler(**principals):
    scheduler = Scheduler("PC\\ana")
    scheduler.xml = {f"\\{name}": _task_xml(user) for name, user in principals.items()}
    return scheduler


def test_a_task_whose_principal_is_this_accounts_sid_is_counted():
    asked = []
    scheduler = _scheduler(Mine=MINE, MineLower=MINE.lower(), Other=OTHERS,
                           System="S-1-5-18")

    found = _backend_of({}, asked=asked).armed_timers(Fence("schtasks", scheduler))

    assert found == units.ArmedTimers("schtasks", ("\\Mine", "\\MineLower"))
    assert asked == []


def test_a_principal_written_as_a_name_is_compared_by_its_sid():
    asked = []
    scheduler = _scheduler(Again="PC\\ana", Bare="ana", Full="PC\\ana", Gone="PC\\gone",
                           Other="PC\\bob")
    backend = _backend_of({"pc\\ana": MINE, "ana": MINE, "pc\\bob": OTHERS}, asked=asked)

    found = backend.armed_timers(Fence("schtasks", scheduler))

    assert found == units.ArmedTimers("schtasks", ("\\Again", "\\Bare", "\\Full"))
    assert sorted(asked) == ["PC\\ana", "PC\\bob", "PC\\gone", "ana"]


def test_an_account_whose_own_sid_cannot_be_read_is_a_failed_inventory(monkeypatch):
    def refused():
        raise OSError("OpenProcessToken failed")

    monkeypatch.setattr(_win, "user_sid", refused)
    found = SchtasksBackend(user="PC\\ana").armed_timers(
        Fence("schtasks", _scheduler(Mine=MINE)))
    assert found.refs == () and "OpenProcessToken failed" in found.problem


@pytest.mark.skipif(sys.platform != "win32", reason="asks Windows for real accounts")
def test_windows_resolves_this_accounts_name_to_its_token_sid():
    from moxi.units._schtasks import _account

    assert _win.account_sid(_account()) == _win.user_sid()
    assert _win.account_sid("no-such-account-here") is None
