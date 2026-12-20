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


@pytest.mark.parametrize("kind", ["timer", "daemon"])
def test_task_program_splits_windows_arguments_and_reads_past_the_recorded_gate(
        tmp_path, kind):
    import xml.etree.ElementTree as ET

    from moxi.units._schtasks import NS, task_xml

    ref = r"\Moxi\demo-backup"
    argv = (r"C:\Python\pythonw.exe", "-m", "moxi", "run", "--record", "demo/backup",
            "--", r"C:\Program Files\backup.exe", "a b", "--")
    text = task_xml(source="moxi unit: demo/backup", description=None, user=r"PC\ana",
                    triggers=("    <CalendarTrigger />",), settings=(), command=argv,
                    cwd=None)
    path = tmp_path / "demo-backup.xml"
    _record("demo", "backup", kind, ((path, text),), argv[7:])
    current = ET.fromstring(text).find(f"{{{NS}}}Actions/{{{NS}}}Exec")
    assert current is not None

    def run(cmd, **kwargs):
        return _ran(cmd, text)

    with _backend.use(SchtasksBackend(user=r"PC\ana")):
        read = units.program(ref, runner=run)
    assert read.ok and read.argv == argv[7:]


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
    assert result.ok and set(result.restored) == {service, mixed, only}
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
        result = units.put_back("demo", "backup", keep=tmp_path / "keep", runner=_never)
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
