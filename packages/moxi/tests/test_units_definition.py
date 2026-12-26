"""`moxi.units.definition`: a unit's definition as its supervisor holds it, per backend,
with fake runners and recorded supervisor output. No test here calls a real supervisor."""

from __future__ import annotations

import plistlib
import subprocess

import pytest

from moxi import units
from moxi.units import _backend, _written
from moxi.units._fence import Fence
from moxi.units._launchd import LaunchdBackend
from moxi.units._schtasks import SchtasksBackend
from moxi.units._systemd import SystemdBackend

GATE = "/opt/moxi/bin/moxi"

pytestmark = pytest.mark.usefixtures("default_home")


def _ran(cmd, out="", code=0, err=""):
    return subprocess.CompletedProcess(cmd, code, out, err)


def _exec(argv: str, *, pid: int = 101, at: str = "Sat 2026-12-12 08:45:30 UTC") -> str:
    """One command property's value as `show` prints it, with a last run."""
    path = argv.split(" ")[0]
    return (f"{{ path={path} ; argv[]={argv} ; flags= ; start_time=[{at}] ; "
            f"stop_time=[{at}] ; pid={pid} ; code=exited ; status=0 }}")


class Manager:
    """A runner for the systemd fence: `show` of the timer `backup.timer` and the service
    it triggers, `backup-run.service`. `pid`, `at` and `elapse` stand for what changes at
    each run; `reload` is `NeedDaemonReload`; `extra` maps a service property to more
    values; `load` is the timer's `LoadState`; `fail` makes every `show` fail."""

    def __init__(self, *, pid=101, at="Sat 2026-12-12 08:45:30 UTC",
                 elapse="Sat 2026-12-12 08:50:30 UTC", reload="no", extra=None,
                 load="loaded", dropins="", fail="", timer_field="TimersCalendar",
                 schedule="OnCalendar=*-*-* 03:00:00", command="/opt/backup --all",
                 cwd="/srv/backup", env="LEVEL=3"):
        self.pid, self.at, self.elapse, self.reload = pid, at, elapse, reload
        self.extra = extra or {}
        self.load, self.dropins, self.fail = load, dropins, fail
        self.timer_field, self.schedule = timer_field, schedule
        self.command, self.cwd, self.env = command, cwd, env
        self.calls: list[tuple[str, ...]] = []

    def __call__(self, cmd, *, env=None, timeout=None):
        args = tuple(a for a in cmd[2:] if a != "--")
        self.calls.append(args)
        assert args[0] == "show", args
        if self.fail:
            return _ran(cmd, code=1, err=self.fail)
        unit = args[-1]
        if unit.endswith(".timer"):
            return _ran(cmd, "\n".join([
                f"Id={unit}", f"LoadState={self.load}", "Triggers=backup-run.service",
                f"NeedDaemonReload={self.reload}",
                f"{self.timer_field}={{ {self.schedule} ; next_elapse={self.elapse} }}",
                "Persistent=yes", "AccuracyUSec=1min", "RandomizedDelayUSec=0"]) + "\n")
        lines = [f"Id={unit}", "LoadState=loaded", f"DropInPaths={self.dropins}",
                 f"NeedDaemonReload={self.reload}",
                 f"ExecStart={_exec(self.command, pid=self.pid, at=self.at)}"
                 .replace("flags=", "ignore_errors=no"),
                 f"ExecStartEx={_exec(self.command, pid=self.pid, at=self.at)}",
                 f"WorkingDirectory={self.cwd}", f"Environment={self.env}"]
        for name, values in self.extra.items():
            lines += [f"{name}={value}" for value in values]
        return _ran(cmd, "\n".join(lines) + "\n")


def _systemd(manager: Manager, ref: str = "backup.timer") -> units.Definition:
    return SystemdBackend().definition(ref, Fence("systemd", manager))


def test_a_systemd_timer_reads_its_schedule_then_its_services_command(tmp_path):
    read = _systemd(Manager())
    assert read.ok and read.backend == "systemd" and read.ref == "backup.timer"
    assert read.lines() == [
        "backup.timer: Triggers=backup-run.service",
        "backup.timer: TimersCalendar={ OnCalendar=*-*-* 03:00:00 }",
        "backup.timer: Persistent=yes",
        "backup.timer: AccuracyUSec=1min",
        "backup.timer: RandomizedDelayUSec=0",
        "backup.timer: NeedDaemonReload=no",
        "backup-run.service: ExecStart={ path=/opt/backup ; argv[]=/opt/backup --all ; "
        "flags= }",
        "backup-run.service: WorkingDirectory=/srv/backup",
        "backup-run.service: Environment=LEVEL=3",
        "backup-run.service: NeedDaemonReload=no",
    ]


def test_systemd_reads_only_with_show(tmp_path):
    manager = Manager()
    _systemd(manager)
    assert [call[:1] for call in manager.calls] == [("show",), ("show",)]
    assert manager.calls[0][-1] == "backup.timer"
    assert manager.calls[1][-1] == "backup-run.service"
    assert "NeedDaemonReload" in manager.calls[0][1]
    assert "ExecStartEx" in manager.calls[1][1]


def test_a_run_changes_nothing_a_definition_holds(tmp_path):
    before = _systemd(Manager())
    after = _systemd(Manager(pid=202, at="Sun 2026-12-13 03:00:00 UTC",
                             elapse="Mon 2026-12-14 03:00:00 UTC"))
    assert before.digest == after.digest and len(before.digest) == 64


@pytest.mark.parametrize("change", [
    {"schedule": "OnCalendar=*-*-* 04:00:00"},
    {"command": "/opt/backup --incremental"},
    {"cwd": "/srv/other"},
    {"env": "LEVEL=4"},
])
def test_a_changed_schedule_command_cwd_or_env_changes_the_digest(tmp_path, change):
    assert _systemd(Manager(**change)).digest != _systemd(Manager()).digest


def test_a_monotonic_timers_next_elapse_changes_nothing_the_definition_holds(tmp_path):
    before = _systemd(Manager(timer_field="TimersMonotonic",
                              schedule="OnUnitActiveUSec=5min",
                              elapse="Sat 2026-12-12 08:50:30 UTC"))
    after = _systemd(Manager(timer_field="TimersMonotonic",
                             schedule="OnUnitActiveUSec=5min",
                             elapse="Sat 2026-12-12 08:55:30 UTC"))
    assert before.digest == after.digest
    assert ("backup.timer", "TimersMonotonic", "{ OnUnitActiveUSec=5min }") in before.fields


@pytest.mark.parametrize("change", [
    dict(reload="yes"),
    dict(extra={"ExecStartPre": [_exec("/opt/prepare")]}),
    dict(extra={"EnvironmentFiles": ["/srv/backup.env (ignore_errors=no)"]}),
])
def test_a_pending_reload_or_a_new_command_or_setting_changes_the_digest(tmp_path, change):
    assert _systemd(Manager(**change)).digest != _systemd(Manager()).digest


def _wrap_dropin(tmp_path, *, record="services/backup", key="adopted.backup",
                 timer="backup.timer"):
    dropin = tmp_path / "backup-run.service.d" / "50-moxi-services.conf"
    dropin.parent.mkdir(exist_ok=True)
    dropin.write_text(f"# moxi wrap: {record}\n"
                      f"# moxi: timer = {timer}, if = services.{key}\n[Service]\n")
    return dropin


def _gate(record="services/backup", key="adopted.backup", home=()):
    run = f"{GATE} run" + "".join(f" {word}" for word in home)
    return {"ExecConditionEx": [_exec(f"{run} --if services.{key} --record {record} "
                                      "--condition")],
            "ExecStopPostEx": [_exec(f"{run} --record {record} --result")]}


@pytest.mark.parametrize("home", [(), ("--home", "/home/you/.moxi-b")])
def test_a_wraps_gate_is_left_out(tmp_path, home):
    dropin = _wrap_dropin(tmp_path)
    wrapped = _systemd(Manager(dropins=str(dropin), extra=_gate(home=home)))
    assert wrapped.ok and wrapped.digest == _systemd(Manager()).digest


def test_a_gate_command_with_no_wrap_drop_in_or_another_record_is_kept(tmp_path):
    bare = _systemd(Manager(extra=_gate()))
    assert [f[1] for f in bare.fields].count("ExecCondition") == 1
    dropin = _wrap_dropin(tmp_path)
    other = _systemd(Manager(dropins=str(dropin), extra=_gate(record="services/other")))
    assert [f[1] for f in other.fields].count("ExecStopPost") == 1
    assert other.digest != _systemd(Manager()).digest


def test_a_wrap_of_another_timer_leaves_nothing_out(tmp_path):
    dropin = _wrap_dropin(tmp_path, timer="other.timer")
    read = _systemd(Manager(dropins=str(dropin), extra=_gate()))
    assert {"ExecCondition", "ExecStopPost"} <= {f[1] for f in read.fields}


def test_the_plain_command_property_is_read_where_the_manager_has_no_ex_form(tmp_path):
    class Old(Manager):
        def __call__(self, cmd, *, env=None, timeout=None):
            done = super().__call__(cmd, env=env, timeout=timeout)
            out = "".join(line + "\n" for line in done.stdout.splitlines()
                          if not line.startswith("ExecStartEx="))
            return _ran(cmd, out)

    read = _systemd(Old())
    assert ("backup-run.service", "ExecStart",
            "{ path=/opt/backup ; argv[]=/opt/backup --all ; ignore_errors=no }") in read.fields


def test_a_service_ref_reads_the_service_alone(tmp_path):
    manager = Manager()
    read = _systemd(manager, "backup-run.service")
    assert read.ok and {f[0] for f in read.fields} == {"backup-run.service"}
    assert len(manager.calls) == 1


@pytest.mark.parametrize("manager, ref, words", [
    (Manager(load="not-found"), "backup.timer", "backup.timer is not loaded (not-found)"),
    (Manager(fail="Failed to connect to bus"), "backup.timer", "Failed to connect to bus"),
    (Manager(), "backup.socket", "backup.socket is not a .timer or a .service"),
])
def test_what_systemd_cannot_read_is_a_problem(tmp_path, manager, ref, words):
    read = _systemd(manager, ref)
    assert not read.ok and words in read.problem
    assert read.fields == () and read.digest is None


# -- launchd ---------------------------------------------------------------------------------

def _never(cmd, *, env=None, timeout=None):
    raise AssertionError(f"no supervisor call: {cmd}")


#: The domain as `launchctl print gui/501` prints it, with the login's audit session.
DOMAIN_PRINT = "gui/501 = {\n\tsecurity context = {\n\t\tasid = 100008\n\t}\n}\n"


def _login_reads(cmd, *, env=None, timeout=None):
    """The reads of the login a launchd put-back's mark names, and no other call."""
    if cmd == ["sysctl", "-n", "kern.bootsessionuuid"]:
        return _ran(cmd, "6F1A2B3C-0000-4000-8000-000000000001\n")
    if cmd == ["launchctl", "print", "gui/501"]:
        return _ran(cmd, DOMAIN_PRINT)
    raise AssertionError(f"no supervisor call but the login's reads: {cmd}")


def test_a_launchd_label_reads_its_plist_key_by_key(tmp_path):
    body = {"Label": "com.you.backup", "ProgramArguments": ["/opt/backup", "--all"],
            "StartCalendarInterval": {"Hour": 3, "Minute": 0},
            "EnvironmentVariables": {"LEVEL": "3"}, "Token": b"\x01\x02"}
    (tmp_path / "com.you.backup.plist").write_bytes(plistlib.dumps(body))
    backend = LaunchdBackend(agents=tmp_path, uid=501)
    read = backend.definition("com.you.backup", Fence("launchd", _never))
    assert read.ok and read.backend == "launchd"
    assert read.lines() == [
        'com.you.backup: EnvironmentVariables={"LEVEL":"3"}',
        'com.you.backup: Label="com.you.backup"',
        'com.you.backup: ProgramArguments=["/opt/backup","--all"]',
        'com.you.backup: StartCalendarInterval={"Hour":3,"Minute":0}',
        'com.you.backup: Token="0102"',
    ]
    # The same plist written as binary reads the same.
    (tmp_path / "com.you.backup.plist").write_bytes(
        plistlib.dumps(body, fmt=plistlib.FMT_BINARY))
    assert backend.definition("com.you.backup", Fence("launchd", _never)) == read
    body["StartCalendarInterval"]["Hour"] = 4
    (tmp_path / "com.you.backup.plist").write_bytes(plistlib.dumps(body))
    assert backend.definition("com.you.backup", Fence("launchd", _never)).digest != read.digest


def test_a_launchd_label_with_no_plist_or_a_broken_one_is_a_problem(tmp_path):
    backend = LaunchdBackend(agents=tmp_path, uid=501)
    gone = backend.definition("com.you.gone", Fence("launchd", _never))
    assert not gone.ok and "has no plist at" in gone.problem
    (tmp_path / "com.you.bad.plist").write_text("<plist><dict><key>")
    bad = backend.definition("com.you.bad", Fence("launchd", _never))
    assert not bad.ok and "can't be read as a plist" in bad.problem


# -- Task Scheduler --------------------------------------------------------------------------

TASK_XML = ('<?xml version="1.0" encoding="UTF-16"?>\r\r\n'
            '<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">'
            "\r\r\n  <Triggers>\r\r\n    <CalendarTrigger>\r\r\n"
            "      <StartBoundary>2026-12-12T03:00:00</StartBoundary>\r\r\n"
            "    </CalendarTrigger>\r\r\n  </Triggers>\r\r\n"
            "  <Settings>\r\r\n    <Priority>4</Priority>\r\r\n  </Settings>\r\r\n"
            "  <Actions><Exec><Command>C:\\backup.exe</Command></Exec></Actions>\r\r\n"
            "</Task>\r\r\n")


def test_a_task_reads_its_xml_without_the_declaration(tmp_path):
    calls = []

    def run(cmd, *, env=None, timeout=None):
        calls.append(cmd)
        return _ran(cmd, TASK_XML)

    read = SchtasksBackend().definition("Backup", Fence("schtasks", run))
    assert calls == [["schtasks", "/query", "/tn", "\\Backup", "/xml"]]
    [(source, name, value)] = read.fields
    assert (read.ok, source, name) == (True, "\\Backup", "xml")
    assert value.startswith("<Task ") and value.endswith("</Task>") and "\r" not in value
    utf8 = TASK_XML.replace("UTF-16", "UTF-8").replace("\r\r\n", "\n")
    again = SchtasksBackend().definition(
        "Backup", Fence("schtasks", lambda cmd, **_: _ran(cmd, utf8)))
    assert again.digest == read.digest


def test_turning_a_task_or_its_trigger_off_does_not_change_the_digest(tmp_path):
    disabled = TASK_XML.replace(
        "    </CalendarTrigger>",
        "      <Enabled>false</Enabled>\r\r\n    </CalendarTrigger>",
    ).replace(
        "  </Settings>",
        "    <Enabled>false</Enabled>\r\r\n  </Settings>",
    )
    enabled_read = SchtasksBackend().definition(
        "Backup", Fence("schtasks", lambda cmd, **_: _ran(cmd, TASK_XML)))
    disabled_read = SchtasksBackend().definition(
        "Backup", Fence("schtasks", lambda cmd, **_: _ran(cmd, disabled)))
    assert enabled_read.digest == disabled_read.digest
    assert all("Enabled" not in value for _, _, value in disabled_read.fields)


def test_a_task_the_scheduler_does_not_hold_is_a_problem(tmp_path):
    def run(cmd, *, env=None, timeout=None):
        return _ran(cmd, code=1, err="ERROR: The system cannot find the file specified.")

    read = SchtasksBackend().definition("\\Gone", Fence("schtasks", run))
    assert not read.ok and "cannot find the file specified" in read.problem


# -- the public call -------------------------------------------------------------------------

def test_the_public_call_reads_through_the_backend_here_with_the_runner_given(tmp_path):
    with _backend.use(SystemdBackend()):
        read = units.definition("backup.timer", runner=Manager())
    assert read.ok and read.digest == _systemd(Manager()).digest


def test_the_public_call_gives_a_name_the_fence_refuses_as_a_problem(tmp_path):
    with _backend.use(SystemdBackend()):
        read = units.definition("-x.timer", runner=_never)
    assert not read.ok and read.problem.startswith("-x.timer: ")


def test_the_public_call_with_no_supervisor(monkeypatch):
    monkeypatch.setattr(_backend, "backend", lambda: None)
    read = units.definition("backup.timer")
    assert (read.ok, read.backend, read.problem) == (False, None, units.NO_SUPERVISOR)


@pytest.mark.parametrize("ref", ["", " backup.timer", "backup.timer\n", None])
def test_the_public_call_refuses_a_ref_that_is_no_name(ref):
    with pytest.raises(ValueError):
        units.definition(ref)


# -- the program a unit starts ---------------------------------------------------------------

def _record(module, name, kind, files, program):
    change = units.UnitChange(
        module, name, kind, "add", None, tuple(path for path, _ in files),
        "".join(text for _, text in files), "test", texts=tuple(text for _, text in files),
        entry={"argv": list(program), "every": "5m"} if kind == "timer"
        else {"argv": list(program)}, program=tuple(program))
    _written.record(change)


def test_systemd_program_reads_past_the_recorded_gate_and_keeps_program_dashes(tmp_path):
    ref = "moxi-demo-backup.timer"
    service = tmp_path / "moxi-demo-backup.service"
    timer = tmp_path / ref
    raw = f'{GATE} run --record demo/backup -- /opt/backup "a b" --'
    _record("demo", "backup", "timer",
            ((service, f"[Service]\nExecStart={raw}\n"), (timer, "[Timer]\n")),
            ("/opt/backup", "a b", "--"))
    backend = SystemdBackend(root=tmp_path)
    with _backend.use(backend):
        read = units.program(ref, runner=Manager(command=raw))
    assert read.ok and read.argv == ("/opt/backup", "a b", "--")


@pytest.mark.parametrize("current, expected", [
    (f"{GATE} run --record demo/backup -- /opt/new", ("/opt/new",)),
    ("/other/gate run --record demo/backup -- /opt/new",
     ("/other/gate", "run", "--record", "demo/backup", "--", "/opt/new")),
])
def test_systemd_program_reads_a_change_from_the_loaded_unit_or_drop_in(
        tmp_path, current, expected):
    ref = "moxi-demo-backup.timer"
    service = tmp_path / "moxi-demo-backup.service"
    timer = tmp_path / ref
    old = f"{GATE} run --record demo/backup -- /opt/backup"
    _record("demo", "backup", "timer",
            ((service, f"[Service]\nExecStart={old}\n"), (timer, "[Timer]\n")),
            ("/opt/backup",))
    with _backend.use(SystemdBackend(root=tmp_path)):
        read = units.program(ref, runner=Manager(command=current))
    assert read.ok and read.argv == expected


def test_launchd_program_reads_past_the_recorded_gate(tmp_path):
    ref = "moxi.demo.backup"
    path = tmp_path / f"{ref}.plist"
    argv = [GATE, "run", "--record", "demo/backup", "--", "/opt/backup", "a b", "--"]
    text = plistlib.dumps({"Label": ref, "ProgramArguments": argv}).decode()
    path.write_text(text)
    _record("demo", "backup", "timer", ((path, text),), ("/opt/backup", "a b", "--"))
    with _backend.use(LaunchdBackend(agents=tmp_path, uid=501)):
        read = units.program(ref, runner=_never)
    assert read.ok and read.argv == ("/opt/backup", "a b", "--")


#: The gate as a Windows task holds it: as written now, and as an earlier version wrote it.
GATES = [("-P", "-m", "moxi", "run"), ("-m", "moxi", "run")]


@pytest.mark.parametrize("gate", GATES)
@pytest.mark.parametrize("kind", ["timer", "daemon"])
def test_task_program_splits_windows_arguments_and_reads_past_the_recorded_gate(
        tmp_path, kind, gate):
    import xml.etree.ElementTree as ET

    from moxi.units._schtasks import NS, task_xml

    ref = r"\Moxi\demo-backup"
    argv = (r"C:\Python\pythonw.exe", *gate, "--record", "demo/backup",
            "--", r"C:\Program Files\backup.exe", "a b", "--")
    program = argv[argv.index("--") + 1:]
    text = task_xml(source="moxi unit: demo/backup", description=None, user=r"PC\ana",
                    triggers=("    <CalendarTrigger />",), settings=(), command=argv,
                    cwd=None)
    path = tmp_path / "demo-backup.xml"
    _record("demo", "backup", kind, ((path, text),), program)
    current = ET.fromstring(text).find(f"{{{NS}}}Actions/{{{NS}}}Exec")
    assert current is not None

    def run(cmd, **kwargs):
        return _ran(cmd, text)

    with _backend.use(SchtasksBackend(user=r"PC\ana")):
        read = units.program(ref, runner=run)
    assert read.ok and read.argv == program


@pytest.mark.parametrize("gate", GATES)
def test_past_gate_takes_either_form_of_the_gate_exactly(gate):
    from moxi.units._written import past_gate

    recorded = (r"C:\Python\pythonw.exe", *gate, "--record", "demo/backup", "--",
                r"C:\backup.exe")
    other = GATES[1] if gate == GATES[0] else GATES[0]
    assert past_gate(recorded, recorded) == (r"C:\backup.exe",)
    changed = (r"C:\Python\pythonw.exe", *other, "--record", "demo/backup", "--",
               r"C:\backup.exe")
    assert past_gate(changed, recorded) == changed


# -- putting the recorded program back ------------------------------------------------------

def test_systemd_put_back_copies_every_change_preserves_other_drop_in_lines_and_leaves_outside(
        tmp_path):
    ref = "moxi-demo-backup.timer"
    service = tmp_path / "moxi-demo-backup.service"
    timer = tmp_path / ref
    saved = f"[Service]\nExecStart={GATE} run --record demo/backup -- /opt/backup\n"
    service.write_text(saved)
    timer.write_text("[Timer]\n")
    _record("demo", "backup", "timer", ((service, saved), (timer, "[Timer]\n")),
            ("/opt/backup",))
    service.write_text("[Service]\nExecStart=/opt/edited\nEnvironment=BASE=changed\n")
    inside = tmp_path / "moxi-demo-backup.service.d"
    inside.mkdir()
    mixed = inside / "10-mixed.conf"
    mixed.write_text("[Service]\nExecStart=\nExecStart=/opt/drop-in\nEnvironment=LEVEL=3\n")
    only = inside / "20-program.conf"
    only.write_text("[Service]\nExecStart=\nExecStart=/opt/alone\n")
    outside_dir = tmp_path / "system" / "moxi-demo-backup.service.d"
    outside_dir.mkdir(parents=True)
    outside = outside_dir / "30-outside.conf"
    outside.write_text("[Service]\nExecStart=/opt/outside\n")
    manager = Manager(dropins=" ".join(str(p) for p in (mixed, only, outside)))

    def run(cmd, **kwargs):
        if "daemon-reload" in cmd:
            return _ran(cmd)
        return manager(cmd, **kwargs)

    keep = tmp_path / "keep"
    with _backend.use(SystemdBackend(root=tmp_path)):
        result = units.put_back("demo", "backup", keep=keep, runner=run)
    assert not result.ok and result.problem is None
    assert set(result.restored) == {service, mixed, only}
    assert result.left == (outside,)
    assert service.read_text() == saved
    assert mixed.read_text() == "[Service]\nEnvironment=LEVEL=3\n"
    assert not only.exists() and outside.read_text().endswith("ExecStart=/opt/outside\n")
    assert {path.name for path in result.copies} == {
        service.name, mixed.name, only.name}


def test_put_back_changes_nothing_when_a_copy_fails(tmp_path, monkeypatch):
    service = tmp_path / "moxi-demo-backup.service"
    timer = tmp_path / "moxi-demo-backup.timer"
    saved = "[Service]\nExecStart=/opt/backup\n"
    current = "[Service]\nExecStart=/opt/edited\n"
    service.write_text(current)
    timer.write_text("[Timer]\n")
    _record("demo", "backup", "timer", ((service, saved), (timer, "[Timer]\n")),
            ("/opt/backup",))
    monkeypatch.setattr(_written.shutil, "copy2",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("disk full")))
    calls = []

    def run(cmd, **kwargs):
        calls.append(cmd)
        return Manager()(cmd, **kwargs)

    with _backend.use(SystemdBackend(root=tmp_path)):
        result = units.put_back("demo", "backup", keep=tmp_path / "keep", runner=run)
    assert not result.ok and "disk full" in result.problem
    assert service.read_text() == current
    assert not any("daemon-reload" in call for call in calls)


def test_launchd_put_back_copies_and_restores_the_whole_plist(tmp_path):
    ref = "moxi.demo.backup"
    path = tmp_path / f"{ref}.plist"
    old_argv = [GATE, "run", "--record", "demo/backup", "--", "/opt/backup"]
    saved = plistlib.dumps({"Label": ref, "ProgramArguments": old_argv,
                            "EnvironmentVariables": {"LEVEL": "1"}}).decode()
    _record("demo", "backup", "timer", ((path, saved),), ("/opt/backup",))
    current = plistlib.dumps({"Label": ref, "ProgramArguments": ["/opt/edited"],
                              "EnvironmentVariables": {"LEVEL": "9"}})
    path.write_bytes(current)
    with _backend.use(LaunchdBackend(agents=tmp_path, uid=501)):
        result = units.put_back("demo", "backup", keep=tmp_path / "keep",
                                runner=_login_reads)
    assert result.ok and result.restored == (path,)
    assert plistlib.loads(path.read_bytes())["ProgramArguments"] == old_argv
    assert plistlib.loads(result.copies[0].read_bytes())["EnvironmentVariables"] == {
        "LEVEL": "9"}


def test_task_put_back_copies_and_restores_the_whole_task(tmp_path):
    from moxi.units._schtasks import task_xml

    old = (r"C:\Python\pythonw.exe", "-m", "moxi", "run", "--record", "demo/backup",
           "--", r"C:\backup.exe")
    saved = task_xml(source="moxi unit: demo/backup", description="old", user=r"PC\ana",
                     triggers=("    <CalendarTrigger />",), settings=("    <Priority>4</Priority>",),
                     command=old, cwd=None)
    path = tmp_path / "demo-backup.xml"
    _record("demo", "backup", "timer", ((path, saved),), (r"C:\backup.exe",))
    current = task_xml(source="moxi unit: demo/backup", description="edited",
                       user=r"PC\ana", triggers=("    <CalendarTrigger />",),
                       settings=("    <Priority>9</Priority>",), command=(r"C:\other.exe",),
                       cwd=None)
    calls = []

    def run(cmd, **kwargs):
        calls.append(cmd)
        return _ran(cmd, current if "/query" in cmd else "")

    with _backend.use(SchtasksBackend(user=r"PC\ana")):
        result = units.put_back("demo", "backup", keep=tmp_path / "keep", runner=run)
    assert result.ok and result.restored == (path,)
    assert path.read_bytes().decode("utf-16") == saved
    assert "edited" in result.copies[0].read_bytes().decode("utf-16")
    assert any("/create" in call for call in calls)


def _edited_service(tmp_path):
    """A recorded systemd timer whose service was edited by hand, and a runner that
    answers `show` and `daemon-reload`."""
    service = tmp_path / "moxi-demo-backup.service"
    timer = tmp_path / "moxi-demo-backup.timer"
    saved = f"[Service]\nExecStart={GATE} run --record demo/backup -- /opt/backup\n"
    timer.write_text("[Timer]\n")
    _record("demo", "backup", "timer", ((service, saved), (timer, "[Timer]\n")),
            ("/opt/backup",))
    service.write_text("[Service]\nExecStart=/opt/edited\n")
    return service, saved


def _systemd_runner(dropins=(), calls=None):
    manager = Manager(dropins=" ".join(str(p) for p in dropins))

    def run(cmd, **kwargs):
        if calls is not None:
            calls.append(cmd)
        if "daemon-reload" in cmd:
            return _ran(cmd)
        return manager(cmd, **kwargs)

    return run


def _unusable_keep(tmp_path, how):
    if how == "a file":
        keep = tmp_path / "keep"
        keep.write_text("not a folder")
    else:
        (tmp_path / "plain").write_text("")
        keep = tmp_path / "plain" / "keep"
    return keep


@pytest.mark.parametrize("how", ["a file", "under a file"])
def test_put_back_returns_a_problem_for_a_keep_dir_it_cannot_make(tmp_path, how):
    service, _ = _edited_service(tmp_path)
    keep = _unusable_keep(tmp_path, how)
    calls = []
    with _backend.use(SystemdBackend(root=tmp_path)):
        result = units.put_back("demo", "backup", keep=keep, runner=_systemd_runner(
            calls=calls))
    assert not result.ok and str(keep) in result.problem
    assert result.copies == () and result.restored == ()
    assert service.read_text() == "[Service]\nExecStart=/opt/edited\n"
    assert not any("daemon-reload" in call for call in calls)


def test_put_back_makes_a_missing_keep_dir(tmp_path):
    service, saved = _edited_service(tmp_path)
    keep = tmp_path / "not" / "yet"
    with _backend.use(SystemdBackend(root=tmp_path)):
        result = units.put_back("demo", "backup", keep=keep, runner=_systemd_runner())
    assert result.ok and result.restored == (service,)
    assert result.copies == (keep / service.name,) and service.read_text() == saved


def test_systemd_put_back_refuses_the_units_own_dir_as_keep(tmp_path):
    service, _ = _edited_service(tmp_path)
    with _backend.use(SystemdBackend(root=tmp_path)):
        result = units.put_back("demo", "backup", keep=tmp_path, runner=_systemd_runner())
    assert not result.ok and "folder of its own" in result.problem
    assert result.copies == () and not (tmp_path / f"2-{service.name}").exists()
    assert service.read_text() == "[Service]\nExecStart=/opt/edited\n"


def test_launchd_put_back_refuses_the_units_own_dir_and_an_unusable_keep(tmp_path):
    ref = "moxi.demo.backup"
    path = tmp_path / f"{ref}.plist"
    saved = plistlib.dumps({"Label": ref, "ProgramArguments": ["/opt/backup"]}).decode()
    _record("demo", "backup", "timer", ((path, saved),), ("/opt/backup",))
    current = plistlib.dumps({"Label": ref, "ProgramArguments": ["/opt/edited"]})
    path.write_bytes(current)
    with _backend.use(LaunchdBackend(agents=tmp_path, uid=501)):
        own = units.put_back("demo", "backup", keep=tmp_path, runner=_never)
        unusable = units.put_back("demo", "backup", keep=_unusable_keep(tmp_path, "a file"),
                                  runner=_never)
    assert not own.ok and "folder of its own" in own.problem
    assert not unusable.ok and "keep" in unusable.problem
    assert path.read_bytes() == current and len(list(tmp_path.glob("*.plist"))) == 1


def _task_record(tmp_path):
    from moxi.units._schtasks import task_xml

    old = (r"C:\Python\pythonw.exe", "-m", "moxi", "run", "--record", "demo/backup",
           "--", r"C:\backup.exe")
    saved = task_xml(source="moxi unit: demo/backup", description="old", user=r"PC\ana",
                     triggers=("    <CalendarTrigger />",), settings=(), command=old,
                     cwd=None)
    path = tmp_path / "demo-backup.xml"
    path.write_bytes(saved.encode("utf-16"))
    _record("demo", "backup", "timer", ((path, saved),), (r"C:\backup.exe",))
    current = task_xml(source="moxi unit: demo/backup", description="edited",
                       user=r"PC\ana", triggers=("    <CalendarTrigger />",), settings=(),
                       command=(r"C:\other.exe",), cwd=None)
    calls = []

    def run(cmd, **kwargs):
        calls.append(cmd)
        return _ran(cmd, current if "/query" in cmd else "")

    return path, saved, run, calls


def test_task_put_back_refuses_the_units_own_dir_and_an_unusable_keep(tmp_path):
    path, saved, run, calls = _task_record(tmp_path)
    with _backend.use(SchtasksBackend(user=r"PC\ana")):
        own = units.put_back("demo", "backup", keep=tmp_path, runner=run)
        unusable = units.put_back("demo", "backup", keep=_unusable_keep(tmp_path, "a file"),
                                  runner=run)
    assert not own.ok and "folder of its own" in own.problem
    assert not unusable.ok and "keep" in unusable.problem
    assert not any("/create" in call for call in calls)
    assert len(list(tmp_path.glob("*.xml"))) == 1


def test_task_put_back_returns_a_failed_restore_write(tmp_path, monkeypatch):
    import moxi.files

    path, saved, run, calls = _task_record(tmp_path)
    real = moxi.files.atomic_write

    def write(target, data, **kwargs):
        if target == path:
            raise OSError("read-only")
        return real(target, data, **kwargs)

    monkeypatch.setattr(moxi.files, "atomic_write", write)
    with _backend.use(SchtasksBackend(user=r"PC\ana")):
        result = units.put_back("demo", "backup", keep=tmp_path / "keep", runner=run)
    assert not result.ok and "read-only" in result.problem
    assert len(result.copies) == 1 and result.restored == () and result.left == (path,)
    assert not any("/create" in call for call in calls)


def test_launchd_put_back_returns_a_failed_restore_write(tmp_path, monkeypatch):
    import moxi.files

    ref = "moxi.demo.backup"
    path = tmp_path / f"{ref}.plist"
    saved = plistlib.dumps({"Label": ref, "ProgramArguments": ["/opt/backup"]}).decode()
    _record("demo", "backup", "timer", ((path, saved),), ("/opt/backup",))
    path.write_bytes(plistlib.dumps({"Label": ref, "ProgramArguments": ["/opt/edited"]}))
    real = moxi.files.atomic_write
    monkeypatch.setattr(moxi.files, "atomic_write", lambda target, data, **kw: (
        (_ for _ in ()).throw(OSError("read-only")) if target == path
        else real(target, data, **kw)))
    with _backend.use(LaunchdBackend(agents=tmp_path, uid=501)):
        result = units.put_back("demo", "backup", keep=tmp_path / "keep",
                                runner=_login_reads)
    assert not result.ok and "read-only" in result.problem
    assert len(result.copies) == 1 and result.restored == () and result.left == (path,)


def test_systemd_put_back_reports_a_restore_that_fails_on_the_second_of_three(
        tmp_path, monkeypatch):
    import moxi.files

    service, saved = _edited_service(tmp_path)
    inside = tmp_path / "moxi-demo-backup.service.d"
    inside.mkdir()
    mixed = inside / "10-mixed.conf"
    mixed.write_text("[Service]\nExecStart=\nExecStart=/opt/drop-in\nEnvironment=A=1\n")
    only = inside / "20-program.conf"
    only.write_text("[Service]\nExecStart=\nExecStart=/opt/alone\n")
    real = moxi.files.atomic_write

    def write(target, data, **kwargs):
        if target == mixed:
            raise OSError("read-only")
        return real(target, data, **kwargs)

    monkeypatch.setattr(moxi.files, "atomic_write", write)
    calls = []
    with _backend.use(SystemdBackend(root=tmp_path)):
        result = units.put_back("demo", "backup", keep=tmp_path / "keep",
                                runner=_systemd_runner((mixed, only), calls))
    assert not result.ok and str(mixed) in result.problem
    assert result.restored == (service,) and result.left == (mixed, only)
    assert len(result.copies) == 3 and service.read_text() == saved
    assert "ExecStart=/opt/drop-in" in mixed.read_text() and only.exists()
    assert any("daemon-reload" in call for call in calls)


def test_systemd_put_back_names_an_unreadable_drop_in_and_is_not_ok(tmp_path):
    service, saved = _edited_service(tmp_path)
    inside = tmp_path / "moxi-demo-backup.service.d"
    inside.mkdir()
    readable = inside / "10-program.conf"
    readable.write_text("[Service]\nExecStart=\nExecStart=/opt/alone\n")
    unreadable = inside / "20-unread.conf"
    unreadable.mkdir()  # a folder at the drop-in's name: reading it fails everywhere
    with _backend.use(SystemdBackend(root=tmp_path)):
        result = units.put_back("demo", "backup", keep=tmp_path / "keep",
                                runner=_systemd_runner((readable, unreadable)))
    assert not result.ok and str(unreadable) in result.problem
    assert result.left == (unreadable,)
    assert set(result.restored) == {service, readable}
    assert service.read_text() == saved and not readable.exists()


@pytest.mark.parametrize("which", ["service", "drop-in"])
def test_systemd_put_back_names_a_file_that_is_not_utf8_and_is_not_ok(tmp_path, which):
    service, saved = _edited_service(tmp_path)
    inside = tmp_path / "moxi-demo-backup.service.d"
    inside.mkdir()
    dropin = inside / "10-program.conf"
    dropin.write_text("[Service]\nExecStart=\nExecStart=/opt/alone\n")
    binary = service if which == "service" else dropin
    binary.write_bytes(b"[Service]\nExecStart=/opt/\xff\xfe\n")
    with _backend.use(SystemdBackend(root=tmp_path)):
        result = units.put_back("demo", "backup", keep=tmp_path / "keep",
                                runner=_systemd_runner((dropin,)))
    assert not result.ok and str(binary) in result.problem
    assert result.left == (binary,)
    assert binary.read_bytes() == b"[Service]\nExecStart=/opt/\xff\xfe\n"
    if which == "service":
        assert result.restored == (dropin,) and not dropin.exists()
    else:
        assert result.restored == (service,) and service.read_text() == saved


@pytest.mark.parametrize("bad", [b"{not json", b'{"version": 2, "units": {}}'])
def test_put_back_and_program_name_a_record_they_cannot_read(tmp_path, bad):
    service, _ = _edited_service(tmp_path)
    _written.path().write_bytes(bad)
    with _backend.use(SystemdBackend(root=tmp_path)):
        result = units.put_back("demo", "backup", keep=tmp_path / "keep",
                                runner=_systemd_runner())
        read = units.program("moxi-demo-backup.timer", runner=Manager())
    assert not result.ok and str(_written.path()) in result.problem
    assert not read.ok and str(_written.path()) in read.problem
    assert service.read_text() == "[Service]\nExecStart=/opt/edited\n"
    assert _written.path().read_bytes() == bad


def test_a_systemd_socket_daemon_is_recorded_whole_and_put_back_whole(tmp_path):
    from moxi.units import _apply

    service = tmp_path / "moxi-demo-relay.service"
    socket = tmp_path / "moxi-demo-relay.socket"
    service_text = f"[Service]\nExecStart={GATE} run --record demo/relay -- /opt/relay\n"
    socket_text = "[Socket]\nListenStream=127.0.0.1:7000\n"
    entry = {"argv": ["/opt/relay"], "socket": {"port": 7000}}
    common = dict(entry=entry, program=("/opt/relay",))
    daemon = units.UnitChange("demo", "relay", "daemon", "add", None, (service,),
                              service_text, "test", texts=(service_text,), **common)
    sockets = units.UnitChange("demo", "relay", "socket", "add", None, (socket,),
                               socket_text, "test", texts=(socket_text,), **common)
    backend = SystemdBackend(root=tmp_path)
    io = _apply._io(backend, _systemd_runner(), print, replace=False)
    io.write(daemon)
    io.write(sockets)
    record = units.written("demo", "relay")
    assert record is not None and record.kind == "daemon"
    assert record.files == ((service, service_text), (socket, socket_text))
    assert record.text == service_text + socket_text

    io.write(daemon)  # a later daemon write keeps the socket files
    assert units.written("demo", "relay").files[1] == (socket, socket_text)

    socket.write_text("[Socket]\nListenStream=0.0.0.0:7000\n")
    service.write_text("[Service]\nExecStart=/opt/edited\n")
    with _backend.use(backend):
        result = units.put_back("demo", "relay", keep=tmp_path / "keep",
                                runner=_systemd_runner())
    assert result.ok and set(result.restored) == {service, socket}
    assert socket.read_text() == socket_text and service.read_text() == service_text
    assert {copy.name for copy in result.copies} == {service.name, socket.name}

    io.delete(sockets)  # the daemon no longer listens: its socket files leave the record
    assert units.written("demo", "relay").files == ((service, service_text),)


# -- moxi.units.schedule ---------------------------------------------------------------------

def test_schedule_reads_the_timer_once_through_the_backend_here(tmp_path):
    manager = Manager(schedule="OnCalendar=Mon,Tue *-*-* 03:15:00")
    with _backend.use(SystemdBackend(tmp_path)):
        read = units.schedule("backup.timer", runner=manager)
    assert (read.ref, read.backend, read.at, read.days, read.every, read.text) == (
        "backup.timer", "systemd", (), (), None,
        "Mon,Tue *-*-* 03:15:00, AccuracyUSec=1min, Persistent=yes")
    assert len(manager.calls) == 1 and manager.calls[0][-1] == "backup.timer"


def test_schedule_gives_the_failed_read_and_the_fences_refusal_as_a_problem(tmp_path):
    with _backend.use(SystemdBackend(tmp_path)):
        failed = units.schedule("backup.timer", runner=Manager(fail="Access denied"))
        refused = units.schedule("-x.timer", runner=Manager())
    assert "Access denied" in failed.problem and failed.at == ()
    assert refused.problem.startswith("-x.timer: ") and refused.problem.endswith("; not read")


@pytest.mark.parametrize("ref", ["", " a.timer", 3])
def test_schedule_refuses_a_ref_that_is_no_name(ref):
    with pytest.raises(ValueError):
        units.schedule(ref)
