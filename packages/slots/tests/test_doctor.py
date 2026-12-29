"""slots' doctor rows and the server's health check, on fakes."""

from __future__ import annotations

import os
import sys
import time
from types import SimpleNamespace

import pytest

from moxi import config, files, paths, proc, units
from moxi.doctor import Row
from moxi.units import UnitState
from moxi_slots import doctor, health, places, runs, server, shell, support, tmux

from slots_kit import record, write_tool

pytestmark = pytest.mark.touches("packages/slots/src/moxi_slots/doctor.py",
                                 "packages/slots/src/moxi_slots/settings.py",
                                 "packages/slots/src/moxi_slots/health.py")


@pytest.fixture(autouse=True)
def linux(monkeypatch):
    monkeypatch.setattr(support, "system", lambda *a: support.LINUX)


POSIX = pytest.mark.skipif(sys.platform == "win32", reason="POSIX tmux/socket test")


def by_name(rows) -> dict[str, Row]:
    return {row.name: row for row in rows}


def test_an_unsupported_os_shows_one_off_row(monkeypatch):
    monkeypatch.setattr(support, "system", lambda *a: "freebsd14")
    rows = list(doctor.rows())
    assert len(rows) == 1
    assert rows[0].name == "system" and rows[0].state == "off"
    assert "in-terminal and headless" in rows[0].detail


@POSIX
def test_the_rows_on_a_system_slots_runs_on(fake_tmux, monkeypatch):
    record("tmux", str(fake_tmux()))
    monkeypatch.setattr(units, "backend", lambda: None)
    names = [row.name for row in doctor.rows()]
    assert names == ["system", "memory cap", "tmux", "server mode", "options", "socket",
                     "launch files", "trampoline", "mismatches", "registry", "holds", "hooks"]


@pytest.mark.parametrize("reserve_mib", [0, 4096])
def test_native_windows_slots_uses_the_core_memory_limit_suggestion(monkeypatch, reserve_mib):
    monkeypatch.setattr(support, "system", lambda: support.WINDOWS)
    suggested_cap = proc.suggested_cap
    system = SimpleNamespace(platform="win32")
    monkeypatch.setattr(proc, "suggested_cap",
                        lambda: suggested_cap(total_mib=32 * 1024, system=system))
    config.set_value("moxi", "memory_gate.reserve_mib", reserve_mib, by="test")

    row = doctor.memory_cap_row()
    assert row.state == "off"
    assert "For this computer: 5632 MiB." in row.detail
    assert "swap" not in row.detail
    assert ("queue jobs may wait for it" in row.detail) == bool(reserve_mib)
    assert row.fix == "Turn it on with `moxi config set slots memory.pane_max_mib 5632`"

    record("memory.pane_swap_mib", 1024)
    assert doctor.memory_cap_row() == row
    record("memory.pane_max_mib", 2048)
    row = doctor.memory_cap_row()
    assert row.state == "ok"
    assert "2048 MiB. Windows slot runs ignore the swap setting (1024 MiB)." in row.detail
    assert "For this computer: 5632 MiB." in row.detail
    assert ("queue jobs may wait for it" in row.detail) == bool(reserve_mib)
    assert row.fix is None


def test_linux_slots_doctor_recommends_both_memory_and_swap(monkeypatch):
    monkeypatch.setattr(proc, "suggested_cap", lambda: proc.SuggestedCap(5632, 3072, 32768))

    row = doctor.memory_cap_row()
    assert row.state == "off"
    assert "5632 MiB, and 3072 MiB of swap" in row.detail
    assert row.fix == ("Turn it on with `moxi config set slots memory.pane_max_mib 5632`, "
                       "then `moxi config set slots memory.pane_swap_mib 3072`")


def test_slots_doctor_explains_an_unavailable_memory_limit(monkeypatch):
    monkeypatch.setattr(proc, "suggested_cap",
                        lambda: proc.SuggestedCap(None, None, 8192, "no systemd user manager"))
    row = doctor.memory_cap_row()
    assert row.state == "off"
    assert row.detail == "No slot memory limit can be made here (no systemd user manager)."
    assert row.fix is None


def test_slots_doctor_shows_the_configured_memory_limit(monkeypatch):
    monkeypatch.setattr(proc, "suggested_cap", lambda: proc.SuggestedCap(5632, 3072, 32768))
    record("memory.pane_max_mib", 4096)
    record("memory.pane_swap_mib", 2048)
    row = doctor.memory_cap_row()
    assert row.state == "ok"
    assert "4096 MiB and 2048 MiB" in row.detail
    assert "5632 MiB, and 3072 MiB of swap" in row.detail
    assert row.fix is None


@POSIX
def test_the_tmux_row(fake_tmux, fence):
    row = doctor.tmux_row()
    assert row.state == "fail" and "not recorded" in row.detail
    assert "moxi install slots" in row.fix and "install tmux" in row.fix
    record("tmux", str(fence.short / "gone"))
    assert "not an executable file" in doctor.tmux_row().detail
    record("tmux", str(fake_tmux("tmux 3.1")))
    row = doctor.tmux_row()
    assert row.state == "fail" and "tmux 3.1" in row.detail
    path = fake_tmux("tmux 3.5a", where="new")
    record("tmux", str(path))
    assert doctor.tmux_row() == Row("slots", "tmux", "ok", f"{path} (tmux 3.5a)")


@pytest.mark.parametrize(("written", "used"), [(0, 1), (-4, 1), (1200, 999)])
def test_max_slots_outside_its_range_reads_as_the_nearest_end_with_a_warning(written, used):
    from moxi_slots import settings

    record("max_slots", written)
    assert settings.max_slots() == (used, written)
    assert doctor.max_slots_rows() == [Row(
        "slots", "max_slots", "warn", f"max_slots is written as {written} and read as {used}",
        f"moxi config set slots max_slots {used}")]


@pytest.mark.parametrize("written", [1, 7, 999])
def test_max_slots_inside_its_range_gives_no_row(written):
    from moxi_slots import settings

    record("max_slots", written)
    assert settings.max_slots() == (written, None)
    assert doctor.max_slots_rows() == []


def test_max_slots_defaults_to_999():
    from moxi_slots import settings

    assert settings.max_slots() == (999, None)


def test_the_server_mode_row(monkeypatch):
    monkeypatch.setattr(units, "backend", lambda: "systemd")
    assert doctor.server_mode_row().state == "ok"
    monkeypatch.setattr(units, "backend", lambda: None)
    row = doctor.server_mode_row()
    assert row.state == "warn" and "first use" in row.detail
    monkeypatch.setattr(support, "system", lambda *a: support.WSL2)
    row = doctor.server_mode_row()
    assert "dies with the WSL VM" in row.detail and "systemd=true" in row.fix


@POSIX
@pytest.mark.parametrize("value, state", [("no", "warn"), ("yes", "ok")])
def test_the_linger_row_on_systemd(fence, monkeypatch, value, state):
    monkeypatch.setattr(units, "backend", lambda: "systemd")
    bin_dir = fence.short / "lbin"
    write_tool(bin_dir / "loginctl", f'echo "Linger={value}"\n')
    monkeypatch.setenv("PATH", str(bin_dir))
    monkeypatch.setenv("USER", "someone")
    row = doctor.linger_row()
    assert row.state == state
    if value == "no":
        assert row.fix == "loginctl enable-linger someone"


def test_no_linger_row_without_systemd(monkeypatch):
    monkeypatch.setattr(units, "backend", lambda: "launchd")
    assert doctor.linger_row() is None


@POSIX
def test_the_options_row_reads_the_live_values(fake_tmux, monkeypatch):
    record("tmux", str(fake_tmux()))
    shell_command = shell.command(str(paths.script(shell.SCRIPT)), {})
    calls = []

    def call(*args, timeout):
        calls.append(args)
        return tmux.Result(args, 0, f"off\non\n{shell_command}\noff\n", "")

    monkeypatch.setattr(tmux, "call", call)
    row = doctor.options_row()
    assert row.state == "warn" and "exit-unattached is on, not off" in row.detail
    assert "default-command" not in row.detail
    assert calls[0] == ("show-options", "-s", "-v", "exit-empty", ";", "show-options", "-s",
                        "-v", "exit-unattached", ";", "show-options", "-g", "-v",
                        "default-command", ";", "show-options", "-g", "-v",
                        "destroy-unattached")
    monkeypatch.setattr(tmux, "call", lambda *a, timeout: tmux.Result(
        a, 0, f"off\noff\n{shell_command} MOXI_HOME=/m\noff\n", ""))
    assert doctor.options_row().state == "ok"


@POSIX
def test_the_options_row_warns_of_a_default_command_that_is_not_slots_shell(fake_tmux,
                                                                           monkeypatch):
    record("tmux", str(fake_tmux()))
    monkeypatch.setattr(tmux, "call", lambda *a, timeout: tmux.Result(
        a, 0, "off\noff\nexec zsh\noff\n", ""))
    row = doctor.options_row()
    assert row.state == "warn"
    assert "default-command is exec zsh, not moxi-slots-shell" in row.detail
    assert "outside its memory cap" in row.detail


@POSIX
def test_the_socket_row_fails_on_an_open_runtime_dir():
    runtime = places.runtime_dir(create=True)
    assert doctor.socket_row().state == "ok"
    runtime.chmod(0o755)
    row = doctor.socket_row()
    assert row.state == "fail" and "0755" in row.detail and row.fix.startswith("chmod 700")


@POSIX
def test_the_launch_files_row_removes_stale_ones():
    launch_dir = places.launch_dir()
    launch_dir.mkdir(parents=True, mode=0o700)
    stale = launch_dir / "a1"
    stale.write_text("{}")
    past = time.time() - 600
    os.utime(stale, (past, past))
    row = doctor.launch_files_row()
    assert row.state == "warn" and "removed 1" in row.detail
    assert not stale.exists()
    assert doctor.launch_files_row().state == "ok"


def test_the_trampoline_row_fails_without_its_script(monkeypatch):
    from moxi import paths

    def missing(name):
        raise FileNotFoundError(f"{name} is not installed in this environment")

    monkeypatch.setattr(paths, "script", missing)
    row = doctor.trampoline_row()
    assert row.state == "fail" and "moxi-slots-exec" in row.detail


def test_the_mismatches_row_counts():
    assert doctor.mismatches_row().detail.startswith("0 saved")
    mismatches_dir = places.mismatches_dir()
    mismatches_dir.mkdir(parents=True)
    (mismatches_dir / "one.txt").write_text("")
    assert doctor.mismatches_row().detail.startswith("1 saved")


@POSIX
def test_further_checks_run_after_the_fixed_rows(fake_tmux, monkeypatch):
    record("tmux", str(fake_tmux()))
    monkeypatch.setattr(units, "backend", lambda: None)
    monkeypatch.setattr(doctor, "CHECKS", [lambda: [Row("slots", "registry", "ok", "x")]])
    assert [row.name for row in doctor.rows()][-1] == "registry"


# -- health ------------------------------------------------------------------------------

@POSIX
def test_health_fails_with_no_answer(monkeypatch):
    monkeypatch.setattr(tmux, "ping", lambda timeout: None)
    row = health.check()
    assert row.state == "fail" and "no tmux server answered" in row.detail


@POSIX
def test_health_compares_the_supervisors_pid(monkeypatch):
    monkeypatch.setattr(tmux, "ping", lambda timeout: 100)
    monkeypatch.setattr(server, "supervised", lambda: True)
    monkeypatch.setattr(server, "unit_state", lambda: UnitState(
        "slots", "server", "daemon", "systemd", "active", pid=100))
    assert health.check().state == "ok"
    monkeypatch.setattr(server, "unit_state", lambda: UnitState(
        "slots", "server", "daemon", "systemd", "active", pid=200))
    row = health.check()
    assert row.state == "fail" and "another tmux server" in row.detail


@POSIX
def test_health_without_a_supervisor_compares_the_recorded_pid(monkeypatch):
    monkeypatch.setattr(tmux, "ping", lambda timeout: 100)
    monkeypatch.setattr(server, "supervised", lambda: False)
    monkeypatch.setattr(server, "recorded_pid", lambda: 100)
    assert health.check().state == "ok"
    monkeypatch.setattr(server, "recorded_pid", lambda: None)
    assert health.check().state == "warn"


def test_health_is_off_on_an_unsupported_os(monkeypatch):
    monkeypatch.setattr(support, "system", lambda *a: "freebsd14")
    assert health.check().state == "off"


def test_a_run_end_the_hook_failed_to_write_is_logged_and_the_doctor_warns():
    assert doctor.hooks_rows()[0].state == "ok"
    places.state_dir().mkdir(parents=True, exist_ok=True)
    places.registry().write_text("not json")
    assert runs.main([str(places.state_dir()), "2", "t-1", "0", "", "5"]) == 0
    [logged] = files.read_records(places.hooks_log())
    assert (logged["slot"], logged["run"]) == ("2", "t-1")
    assert logged["error"].startswith("RegistryError")
    [row] = doctor.hooks_rows()
    assert row.state == "warn" and "slot 2" in row.detail
    assert "reads crashed" in row.fix


def test_failed_hook_writes_older_than_the_days_looked_back_are_not_reported():
    places.state_dir().mkdir(parents=True, exist_ok=True)
    old = time.time() - (doctor.HOOK_FAILURES_DAYS + 1) * 86400
    files.append_record(places.hooks_log(), {"at": old, "slot": "2", "run": "t",
                                             "error": "TryAgain: lock"})
    assert doctor.hooks_rows()[0].state == "ok"
