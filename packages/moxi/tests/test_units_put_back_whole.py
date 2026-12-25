"""`moxi.units.differs` and the whole `put_back` on systemd, the public read-back of what
the core wrote (`read_env_line`, `plist_json`), and the write record's keys for the core.

systemd runs through `Manager`, a fake user manager over the test's folders that loads
drop-ins at each `daemon-reload` as systemd does. No test here calls a real supervisor."""

from __future__ import annotations

import json
import plistlib
import subprocess

import pytest

from moxi import units
from moxi.units import _apply, _backend, _written
from moxi.units._systemd import SystemdBackend, environment_line

pytestmark = pytest.mark.usefixtures("default_home")

GATE = "/opt/moxi/bin/moxi"
SERVICE = "moxi-demo-relay.service"
SOCKET = "moxi-demo-relay.socket"


def _ran(cmd, out="", code=0, err=""):
    return subprocess.CompletedProcess(cmd, code, out, err)


class Manager:
    """A systemd user manager over `dirs` (in its search order): `show` gives each unit's
    `DropInPaths` as loaded at the last `daemon-reload` (a `NAME.d`, a folder for a
    name's beginning `PREFIX-.service.d`, and one for every unit of the kind,
    `service.d`), and `NeedDaemonReload=yes` while a unit file or drop-in has changed
    since. `fail` makes `show` fail; `calls` lists each call's verb."""

    def __init__(self, dirs, units_=(SERVICE, SOCKET)):
        self.dirs = list(dirs)
        self.units = list(units_)
        self.fail = ""
        self.calls: list[str] = []
        self.reload()

    def _dropin_dirs(self, unit: str) -> list[str]:
        stem, _, suffix = unit.rpartition(".")
        prefixes = [stem[:at + 1] for at, ch in enumerate(stem) if ch == "-"]
        return [f"{suffix}.d", *(f"{p}.{suffix}.d" for p in prefixes), f"{unit}.d"]

    def _dropins(self, unit: str) -> list:
        return [path for found in self.dirs for dropin_dir in self._dropin_dirs(unit)
                for path in sorted((found / dropin_dir).glob("*.conf"))]

    def _seen(self, unit: str) -> dict:
        files = [found / unit for found in self.dirs] + self._dropins(unit)
        return {str(path): path.read_bytes() for path in files if path.is_file()}

    def reload(self) -> None:
        self.loaded = {unit: self._dropins(unit) for unit in self.units}
        self.snapshot = {unit: self._seen(unit) for unit in self.units}

    def __call__(self, cmd, *, env=None, timeout=None):
        args = [a for a in cmd[2:] if a != "--"]
        self.calls.append(args[0])
        if args[0] == "daemon-reload":
            self.reload()
            return _ran(cmd)
        assert args[0] == "show", args
        if self.fail:
            return _ran(cmd, code=1, err=self.fail)
        blocks = []
        for unit in args[2:]:
            reload = "yes" if self._seen(unit) != self.snapshot.get(unit) else "no"
            blocks.append("\n".join([
                f"Id={unit}", "LoadState=loaded",
                "DropInPaths=" + " ".join(str(p) for p in self.loaded.get(unit, [])),
                f"NeedDaemonReload={reload}"]))
        return _ran(cmd, "\n\n".join(blocks) + "\n")


@pytest.fixture
def linux(tmp_path):
    """The person's three folders, the system's, the runtime one and the vendor one, a
    socket daemon written and recorded in the first, and the manager over them all."""
    import types

    config = tmp_path / "config" / "systemd" / "user"
    control = tmp_path / "config" / "systemd" / "user.control"
    data = tmp_path / "data" / "systemd" / "user"
    system = tmp_path / "etc" / "systemd" / "user"
    runtime = tmp_path / "run" / "systemd" / "user"
    vendor = tmp_path / "lib" / "systemd" / "user"
    for found in (config, control, data, system, runtime, vendor):
        found.mkdir(parents=True)
    backend = SystemdBackend(root=config, control_dir=control, data_dir=data)
    service, socket = config / SERVICE, config / SOCKET
    service_text = (f"# moxi unit: demo/relay\n[Service]\n"
                    f"ExecStart={GATE} run --record demo/relay -- /opt/relay\n"
                    'Environment="LEVEL=3"\n')
    socket_text = "# moxi unit: demo/relay\n[Socket]\nListenStream=127.0.0.1:7000\n"
    common = dict(entry={"argv": ["/opt/relay"], "socket": {"port": 7000}},
                  program=("/opt/relay",))
    io = _apply._io(backend, None, print, replace=False)
    io.write(units.UnitChange("demo", "relay", "daemon", "add", None, (service,),
                              service_text, "test", texts=(service_text,), **common))
    io.write(units.UnitChange("demo", "relay", "socket", "add", None, (socket,),
                              socket_text, "test", texts=(socket_text,), **common))
    manager = Manager([control, runtime, config, system, data, vendor])
    with _backend.use(backend):
        yield types.SimpleNamespace(
            config=config, control=control, data=data, system=system, runtime=runtime,
            vendor=vendor, service=service, socket=socket, service_text=service_text,
            socket_text=socket_text, manager=manager, keep=tmp_path / "keep")


def _dropin(unit_dir, name: str, text: str):
    unit_dir.mkdir(parents=True, exist_ok=True)
    path = unit_dir / name
    path.write_text(text)
    return path


def _differs(linux):
    return units.differs("demo", "relay", runner=linux.manager)


def _whole(linux):
    return units.put_back("demo", "relay", keep=linux.keep, whole=True, runner=linux.manager)


def test_an_untouched_unit_differs_in_nothing_and_its_put_back_changes_nothing(linux):
    diff = _differs(linux)
    assert diff.ok and not diff.changed and diff.files == () and diff.beside == ()
    result = _whole(linux)
    assert result.ok and result.copies == () and result.restored == ()
    assert linux.manager.calls == ["show", "show"] and not linux.keep.exists()


def test_an_env_line_a_limit_and_a_changed_unit_file_each_go_whole(linux):
    env = _dropin(linux.config / f"{SERVICE}.d", "env.conf",
                  "[Service]\nEnvironment=LEVEL=9\n")
    limit = _dropin(linux.config / f"{SERVICE}.d", "limit.conf",
                    "[Service]\nLimitNOFILE=64\n")
    edited = linux.service_text.replace("LEVEL=3", "LEVEL=4")
    linux.service.write_text(edited)
    linux.manager.reload()
    before = _differs(linux)
    named = {item.path for item in before.files}
    assert named == {env, limit, linux.service}
    unit_file = next(item for item in before.files if item.path == linux.service)
    assert 'Environment="LEVEL=4"' in unit_file.now
    assert 'Environment="LEVEL=3"' in unit_file.recorded
    assert next(item for item in before.files if item.path == env).recorded is None
    result = _whole(linux)
    assert result.ok and set(result.restored) == named
    copies = dict(result.copied)
    assert set(copies) == named and set(copies.values()) == set(result.copies)
    assert copies[linux.service].read_text() == edited
    assert copies[env].read_text() == "[Service]\nEnvironment=LEVEL=9\n"
    assert copies[limit].read_text() == "[Service]\nLimitNOFILE=64\n"
    assert linux.service.read_text() == linux.service_text
    assert not env.exists() and not limit.exists()
    assert linux.manager.calls.count("daemon-reload") == 1
    after = _differs(linux)
    assert after.ok and not after.changed


def test_drop_ins_in_each_of_the_persons_unit_dirs_go_for_the_service_and_its_socket(linux):
    program = _dropin(linux.config / f"{SERVICE}.d", "override.conf",
                      "[Service]\nExecStart=\nExecStart=/opt/other\n")
    same_name = _dropin(linux.data / f"{SERVICE}.d", "override.conf",
                        "[Service]\nNice=5\n")
    control = _dropin(linux.control / f"{SERVICE}.d", "50-MemoryMax.conf",
                      "# This is a drop-in unit file extension, created via \"systemctl "
                      "set-property\"\n[Service]\nMemoryMax=1G\n")
    socket = _dropin(linux.config / f"{SOCKET}.d", "backlog.conf", "[Socket]\nBacklog=8\n")
    linux.manager.reload()
    before = _differs(linux)
    assert {item.path for item in before.files} == {program, same_name, control, socket}
    result = _whole(linux)
    assert result.ok and set(result.restored) == {program, same_name, control, socket}
    assert len(result.copies) == 4 and len({copy.name for copy in result.copies}) == 4
    for source, copy in result.copied:
        assert copy.parent == linux.keep and not source.exists()
    assert {copy.read_text() for _, copy in result.copied} >= {
        "[Service]\nExecStart=\nExecStart=/opt/other\n", "[Service]\nNice=5\n"}
    assert not _differs(linux).changed


def test_a_drop_in_with_moxis_own_mark_is_no_difference(linux):
    marked = _dropin(linux.config / f"{SERVICE}.d", "80-moxi-hold.conf",
                     "# moxi hold: \\Moxi\\x\n[Service]\nExecCondition=/bin/false\n")
    linux.manager.reload()
    diff = _differs(linux)
    assert diff.ok and not diff.changed
    assert _whole(linux).ok and marked.exists()


@pytest.mark.parametrize("program", [False, True])
def test_a_drop_in_of_the_system_or_for_every_service_stays(linux, program):
    line = "ExecStart=\nExecStart=/opt/vendor\n" if program else "Nice=5\n"
    system = _dropin(linux.system / f"{SERVICE}.d", "distro.conf", f"[Service]\n{line}")
    every = _dropin(linux.vendor / "service.d", "10-distro.conf", "[Service]\nNice=1\n")
    prefix = _dropin(linux.config / "moxi-.service.d", "all.conf", "[Service]\nNice=2\n")
    runtime = _dropin(linux.runtime / f"{SERVICE}.d", "run.conf", "[Service]\nNice=3\n")
    edited = linux.service_text.replace("LEVEL=3", "LEVEL=4")
    linux.service.write_text(edited)
    linux.manager.reload()
    diff = _differs(linux)
    assert diff.ok and [item.path for item in diff.files] == [linux.service]
    if program:
        assert diff.left == (system,) and set(diff.beside) == {every, prefix, runtime}
    else:
        assert diff.left == () and set(diff.beside) == {system, every, prefix, runtime}
    result = _whole(linux)
    assert result.ok is not program and result.problem is None
    assert result.restored == (linux.service,) and result.left == diff.left
    assert all(path.exists() for path in (system, every, prefix, runtime))


def test_a_file_put_right_by_hand_and_not_reloaded_reloads_alone(linux):
    linux.service.write_text(linux.service_text.replace("LEVEL=3", "LEVEL=4"))
    linux.manager.reload()
    linux.service.write_text(linux.service_text, newline="\n")
    diff = _differs(linux)
    assert diff.ok and diff.files == () and diff.reload and diff.changed
    result = _whole(linux)
    assert result.ok and result.copies == () and result.restored == ()
    assert linux.manager.calls.count("daemon-reload") == 1
    assert not _differs(linux).reload


def test_a_whole_put_back_whose_copy_fails_changes_nothing(linux, monkeypatch):
    env = _dropin(linux.config / f"{SERVICE}.d", "env.conf", "[Service]\nNice=9\n")
    linux.service.write_text("[Service]\nExecStart=/opt/edited\n")
    monkeypatch.setattr(_written.shutil, "copy2",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("disk full")))
    result = _whole(linux)
    assert not result.ok and "disk full" in result.problem and result.restored == ()
    assert env.exists() and linux.service.read_text() == "[Service]\nExecStart=/opt/edited\n"
    assert "daemon-reload" not in linux.manager.calls


def test_a_whole_put_back_that_fails_in_the_middle_names_what_it_reached(linux, monkeypatch):
    import moxi.files

    linux.service.write_text("[Service]\nExecStart=/opt/edited\n")
    linux.socket.write_text("[Socket]\nListenStream=0.0.0.0:7000\n")
    env = _dropin(linux.config / f"{SERVICE}.d", "env.conf", "[Service]\nNice=9\n")
    real = moxi.files.atomic_write

    def write(target, data, **kwargs):
        if target == linux.socket:
            raise OSError("read-only")
        return real(target, data, **kwargs)

    monkeypatch.setattr(moxi.files, "atomic_write", write)
    result = _whole(linux)
    assert not result.ok and str(linux.socket) in result.problem
    assert result.restored == (linux.service,) and result.left == (linux.socket, env)
    assert linux.service.read_text() == linux.service_text and env.exists()
    assert len(result.copied) == 3 and "daemon-reload" in linux.manager.calls


def test_a_read_that_fails_is_a_problem_and_the_put_back_changes_nothing(linux):
    linux.service.write_text("[Service]\nExecStart=/opt/edited\n")
    linux.manager.fail = "Failed to connect to bus"
    diff = _differs(linux)
    assert not diff.ok and "Failed to connect to bus" in diff.problem and not diff.changed
    result = _whole(linux)
    assert not result.ok and result.copies == () and result.restored == ()
    assert linux.service.read_text() == "[Service]\nExecStart=/opt/edited\n"


def test_a_drop_in_that_cannot_be_read_is_a_problem_and_the_put_back_changes_nothing(linux):
    linux.service.write_text("[Service]\nExecStart=/opt/edited\n")
    unread = linux.config / f"{SERVICE}.d" / "20-unread.conf"
    unread.mkdir(parents=True)  # a folder at the drop-in's name: reading it fails everywhere
    diff = _differs(linux)
    assert not diff.ok and str(unread) in diff.problem
    result = _whole(linux)
    assert not result.ok and result.restored == ()
    assert linux.service.read_text() == "[Service]\nExecStart=/opt/edited\n"


def test_a_unit_with_no_write_record_differs_in_nothing(linux):
    diff = units.differs("demo", "other", runner=linux.manager)
    assert diff.ok and not diff.changed and linux.manager.calls == []


def test_without_whole_a_drop_in_that_sets_no_program_is_left_alone(linux):
    env = _dropin(linux.config / f"{SERVICE}.d", "env.conf", "[Service]\nNice=9\n")
    linux.manager.reload()
    result = units.put_back("demo", "relay", keep=linux.keep, runner=linux.manager)
    assert result.ok and result.restored == () and env.exists()
    assert _differs(linux).files[0].path == env


def _conf(dropin_dir, name: str, text: str):
    """A drop-in written as systemd reads it on every system: UTF-8, `\\n` line ends."""
    dropin_dir.mkdir(parents=True, exist_ok=True)
    path = dropin_dir / name
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


@pytest.mark.parametrize("unit", [SERVICE, SOCKET])
@pytest.mark.parametrize("place", ["config", "control", "data"])
def test_a_drop_in_folder_the_whole_put_back_leaves_empty_goes_with_it(linux, place, unit):
    dropin_dir = getattr(linux, place) / f"{unit}.d"
    section = "Service" if unit == SERVICE else "Socket"
    dropin = _conf(dropin_dir, "override.conf", f"[{section}]\nNice=5\n")
    linux.manager.reload()
    result = _whole(linux)
    assert result.ok and result.restored == (dropin,)
    assert not dropin_dir.exists() and getattr(linux, place).is_dir()
    assert not _differs(linux).changed


def test_a_drop_in_folder_with_another_file_in_it_stays(linux):
    dropin_dir = linux.config / f"{SERVICE}.d"
    dropin = _conf(dropin_dir, "override.conf", "[Service]\nNice=5\n")
    other = _conf(dropin_dir, "notes.txt", "kept\n")
    linux.manager.reload()
    result = _whole(linux)
    assert result.ok and result.restored == (dropin,)
    assert not dropin.exists() and other.read_text(encoding="utf-8") == "kept\n"


def test_a_drop_in_folder_that_cannot_be_removed_is_left_and_no_failure(linux, monkeypatch):
    import os

    dropin_dir = linux.config / f"{SERVICE}.d"
    dropin = _conf(dropin_dir, "override.conf", "[Service]\nNice=5\n")
    linux.manager.reload()
    tried = []

    def refuse(path, *args, **kwargs):
        tried.append(path)
        raise PermissionError("not allowed")

    monkeypatch.setattr(os, "rmdir", refuse)
    result = _whole(linux)
    assert result.ok and result.problem is None and result.restored == (dropin,)
    assert tried == [dropin_dir] and dropin_dir.is_dir() and not dropin.exists()


def test_without_whole_the_folder_of_a_program_drop_in_it_deletes_goes_when_empty(linux):
    dropin_dir = linux.config / f"{SERVICE}.d"
    dropin = _conf(dropin_dir, "override.conf", "[Service]\nExecStart=\nExecStart=/opt/b\n")
    linux.manager.reload()
    result = units.put_back("demo", "relay", keep=linux.keep, runner=linux.manager)
    assert result.ok and result.restored == (dropin,)
    assert not dropin_dir.exists()


# -- reading back what the core wrote ---------------------------------------------------------

VALUES = ["50% off", "a\nb", "a\tb", 'say "hi"', "back\\slash", "naïve – 日本"]


@pytest.mark.parametrize("value", VALUES)
def test_a_systemd_env_line_reads_back_as_written(value):
    assert units.read_env_line(environment_line("NAME", value)) == ("NAME", value)


@pytest.mark.parametrize("value", VALUES)
def test_a_launchd_plist_value_reads_back_as_written(tmp_path, value):
    from moxi.units._launchd import LaunchdBackend, _document

    body = {"Label": "moxi.demo.relay", "EnvironmentVariables": {"NAME": value}}
    path = tmp_path / "moxi.demo.relay.plist"
    path.write_text(_document([], body), encoding="utf-8")
    read = plistlib.loads(path.read_bytes())["EnvironmentVariables"]
    want = json.dumps({"NAME": value}, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"))
    assert units.plist_json(read) == want
    shown = LaunchdBackend(agents=tmp_path, uid=501).definition("moxi.demo.relay", None)
    assert ("moxi.demo.relay", "EnvironmentVariables", want) in shown.fields


def test_read_env_line_refuses_a_line_of_another_form():
    with pytest.raises(ValueError):
        units.read_env_line("Environment=NAME=value")


# -- the write record's keys for the core -----------------------------------------------------

MARK = {"id": "m1", "at": "2026-12-24T10:00:00Z", "boot": "b", "asid": "1"}
TRIED = {"id": "t1", "mark": "m1", "at": "2026-12-24T10:00:01Z", "ok": False,
         "answer": "no", "boot": "b", "asid": "1"}


def _change(kind="daemon", text="[Service]\n", digest_entry=None):
    from pathlib import Path

    path = Path("/units") / f"moxi-demo-relay.{'socket' if kind == 'socket' else 'service'}"
    return units.UnitChange("demo", "relay", kind, "change", None, (path,), text, "test",
                            texts=(text,), entry=digest_entry or {"argv": ["/opt/relay"]},
                            program=("/opt/relay",))


def test_each_write_of_a_row_that_is_no_load_keeps_the_mark():
    _written.record(_change())
    _written.set_load_again("demo", "relay", MARK)
    _written.end_load_again(_written.path(), "demo", "relay", TRIED)
    kept = {"load_again": MARK, "load_tried": TRIED}

    def core_keys():
        row = _written.row("demo", "relay")
        return {key: row[key] for key in ("load_again", "load_tried") if key in row}

    _written.record(_change(text="[Service]\nNice=1\n"))
    assert core_keys() == kept
    _written.record(_change("socket", "[Socket]\n"))
    assert core_keys() == kept
    _written.unrecord(_change("socket"))
    assert core_keys() == kept
    _written.mark_person("demo", "relay", "another-digest")
    assert core_keys() == kept
    _written.keep_printed("demo", "relay", "<Task/>")
    assert core_keys() == kept
    assert _written.take_load_again("demo", "relay")
    assert core_keys() == {} and not _written.take_load_again("demo", "relay")


def test_a_successful_load_takes_off_only_the_mark_it_read():
    _written.record(_change())
    _written.set_load_again("demo", "relay", {**MARK, "id": "m2"})
    _written.end_load_again(_written.path(), "demo", "relay", {**TRIED, "ok": True})
    row = _written.row("demo", "relay")
    assert row["load_again"]["id"] == "m2" and row["load_tried"]["ok"] is True
    _written.end_load_again(_written.path(), "demo", "relay",
                            {**TRIED, "mark": "m2", "ok": True})
    row = _written.row("demo", "relay")
    assert "load_again" not in row and "load_tried" not in row


def test_the_printed_task_text_is_kept_only_while_the_row_text_stays():
    _written.record(_change(text="<Task>a</Task>"))
    _written.keep_printed("demo", "relay", "<Task>printed</Task>")
    _written.record(_change(text="<Task>a</Task>"))
    assert _written.row("demo", "relay")["printed"] == "<Task>printed</Task>"
    _written.record(_change(text="<Task>b</Task>"))
    assert "printed" not in _written.row("demo", "relay")


def test_the_core_keys_are_extra_keys_of_a_row_at_version_one():
    _written.record(_change())
    _written.set_load_again("demo", "relay", MARK)
    data = json.loads(_written.path().read_text())
    assert data["version"] == 1
    assert units.written("demo", "relay") is not None


@pytest.mark.parametrize("write", [
    lambda: _written.set_load_again("demo", "relay", MARK),
    lambda: _written.take_load_again("demo", "relay"),
    lambda: _written.end_load_again(_written.path(), "demo", "relay", TRIED),
    lambda: _written.keep_printed("demo", "relay", "<Task/>"),
])
def test_a_record_of_a_newer_version_is_left_as_it_is_and_named(write):
    bad = b'{"version": 2, "units": {"demo/relay": {"load_again": {"id": "x"}}}}'
    _written.path().parent.mkdir(parents=True, exist_ok=True)
    _written.path().write_bytes(bad)
    with pytest.raises(_written.WriteRecordError, match="schema version 2"):
        write()
    assert _written.path().read_bytes() == bad
    diff = units.differs("demo", "relay")
    assert not diff.ok and str(_written.path()) in diff.problem
