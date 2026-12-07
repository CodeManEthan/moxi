"""The memory gate on made-up readings: the admission rule at its edge, the pressure
line, what each running scope keeps, the lock between two launches and its three
releases, the gate off, its settings and its doctor rows. Nothing here reads this
machine's memory or makes a scope."""

from __future__ import annotations

from pathlib import Path

import pytest
from moxi_dev.testing import time_settings

from moxi import _cap, config, memgate, times

MIB = 1 << 20
MANAGER = "user.slice/user-1000.slice/user@1000.service"


class Clock:
    """A clock that moves only when a launch sleeps or a test says so."""

    def __init__(self) -> None:
        self.at = 1_000_000.0
        self.slept: list[float] = []

    def now(self) -> float:
        return self.at

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.at += seconds


class Host:
    """A Linux machine with a user manager whose cgroup is under `tmp_path`, and the
    gate's reading files beside it."""

    def __init__(self, tmp_path: Path, *, platform: str = "linux"):
        self.root = tmp_path / "cgroup"
        self.manager = self.root / MANAGER
        self.manager.mkdir(parents=True)
        self.meminfo = tmp_path / "meminfo"
        self.pressure = tmp_path / "pressure"
        self.clock = Clock()
        self.set_available(10_000)
        self.set_pressure(0.0)

        def output(argv):
            if argv[:2] == ["systemctl", "--user"] and "--property=ControlGroup" in argv:
                return 0, f"/{MANAGER}\n"
            return 1, ""

        system = _cap.System(env={}, platform=platform, output=output,
                             which=lambda name: f"/usr/bin/{name}", cgroup_root=self.root)
        self.machine = memgate.Machine(system=system, meminfo=self.meminfo,
                                       pressure=self.pressure, now=self.clock.now,
                                       sleeper=self.clock.sleep)

    def set_available(self, mib: int) -> None:
        self.meminfo.write_text(f"MemTotal:       31781000 kB\n"
                                f"MemFree:          100000 kB\n"
                                f"MemAvailable:   {mib * 1024} kB\n")

    def set_pressure(self, avg60: float) -> None:
        self.pressure.write_text(f"some avg10=0.00 avg60={avg60:.2f} avg300=0.00 total=1\n"
                                 "full avg10=0.00 avg60=0.00 avg300=0.00 total=1\n")

    def scope(self, unit: str, group: str, *, max_mib: int | None, use_mib: int,
              swap_mib: int = 0) -> Path:
        place = self.manager / "moxi.slice" / f"moxi-{group}.slice" / unit
        place.mkdir(parents=True)
        (place / "memory.max").write_text(f"{max_mib * MIB}\n" if max_mib else "max\n")
        (place / "memory.stat").write_text(
            f"anon {use_mib * MIB}\nshmem 0\nkernel 0\nslab_reclaimable 0\nfile {9 * MIB}\n")
        (place / "memory.swap.current").write_text(f"{swap_mib * MIB}\n")
        return place


@pytest.fixture
def host(tmp_path):
    return Host(tmp_path)


def gate_on(reserve_mib: int = 1000, *, psi: float = 0.0, job_need_mib: int = 0) -> None:
    config.set_value("moxi", "memory_gate.reserve_mib", reserve_mib, by="test")
    config.set_value("moxi", "memory_gate.psi_some_avg60_max", psi, by="test")
    config.set_value("moxi", "memory_gate.job_need_mib", job_need_mib, by="test")


# -- the rule ----------------------------------------------------------------------------

def test_it_admits_when_what_is_left_is_the_reserve_and_holds_one_mib_below(host):
    gate_on(1000)
    host.set_available(3000)
    edge = memgate.admit(2000, machine=host.machine)
    assert (edge.admitted, edge.reason) == (True, "room")
    assert edge.words == "memory: 3000 - 0 - 2000 >= 1000"
    memgate.release(edge)
    held = memgate.admit(2001, machine=host.machine)
    assert (held.admitted, held.reason) == (False, "memory")
    assert held.words == "memory: 3000 - 0 - 2001 < 1000"
    assert held.lease is None


def test_it_holds_at_pressure_above_its_figure_and_admits_at_it(host):
    gate_on(1000, psi=10.0)
    host.set_pressure(10.5)
    held = memgate.admit(100, machine=host.machine)
    assert (held.admitted, held.reason, held.words) == (False, "pressure",
                                                        "memory: pressure 10.5 > 10")
    host.set_pressure(10.0)
    assert memgate.admit(100, machine=host.machine).admitted


def test_with_no_pressure_figure_it_reads_no_pressure(host):
    gate_on(1000)
    host.pressure.unlink()
    found = memgate.admit(100, machine=host.machine)
    assert found.admitted and found.pressure is None


def test_without_a_kernel_pressure_file_it_uses_room_and_the_doctor_warns(host):
    gate_on(1000, psi=10.0)
    host.pressure.unlink()
    found = memgate.admit(100, machine=host.machine)
    assert (found.admitted, found.reason, found.pressure) == (True, "room", None)
    [row] = memgate.doctor_rows(machine=host.machine)
    assert row.state == "warn"
    assert "pressure unavailable on this kernel; the room check stays active" in row.detail


def test_a_gate_that_cannot_read_memory_holds_the_launch_and_says_why(host):
    gate_on(1000, psi=10.0)
    host.pressure.write_text("nothing here\n")
    found = memgate.admit(100, machine=host.machine)
    assert (found.admitted, found.reason) == (False, "unread")
    assert "pressure can't be read" in found.words
    host.set_pressure(0.0)
    host.meminfo.write_text("MemTotal: 1 kB\n")
    found = memgate.admit(100, machine=host.machine)
    assert (found.admitted, found.reason) == (False, "unread")
    assert "available memory can't be read" in found.words


def test_a_launch_that_takes_no_room_is_held_only_by_pressure(host):
    gate_on(1000, psi=10.0)
    host.set_available(10)
    found = memgate.admit(None, machine=host.machine)
    assert (found.admitted, found.lease) == (True, None)
    host.set_pressure(50.0)
    assert memgate.admit(None, machine=host.machine).reason == "pressure"


# -- what the running scopes keep --------------------------------------------------------

def test_a_job_scope_keeps_its_need_less_its_use_and_page_cache_is_not_use(host):
    gate_on(1000)
    host.scope("moxi-job-aaaaaaaaaaaa.scope", "jobs", max_mib=4608, use_mib=1000,
               swap_mib=8)
    found = memgate.admit(100, machine=host.machine)
    [room] = found.rooms
    assert (room.unit, room.kind, room.expected_mib, room.use_mib) == (
        "moxi-job-aaaaaaaaaaaa.scope", "job", 4608, 1008)
    assert found.kept_mib == 4608 - 1008


def test_a_job_scope_with_no_max_keeps_the_job_need(host):
    gate_on(1000, job_need_mib=3000)
    host.scope("moxi-pane-aaaaaaaaaaaa.scope", "sessions", max_mib=None, use_mib=500)
    assert memgate.admit(100, machine=host.machine).kept_mib == 2500


def test_a_check_keeps_its_expected_growth_where_its_owner_gives_one(host):
    gate_on(1000)
    unit = "moxi-check-aaaaaaaaaaaa.scope"
    host.scope(unit, "checks", max_mib=7168, use_mib=1000)
    by_max = memgate.admit(100, machine=host.machine)
    assert by_max.kept_mib == 7168 - 1000
    memgate.release(by_max)
    by_rule = memgate.admit(100, expect_mib={unit: 3000}, machine=host.machine)
    assert by_rule.kept_mib == 2000
    memgate.release(by_rule)
    past = memgate.admit(100, expect_mib={unit: 800}, machine=host.machine)
    assert past.kept_mib == 0


def test_the_room_kept_comes_off_the_available_memory(host):
    gate_on(1000)
    host.set_available(8000)
    host.scope("moxi-job-aaaaaaaaaaaa.scope", "jobs", max_mib=4608, use_mib=608)
    host.scope("moxi-test-bbbbbbbbbbbb.scope", "tests", max_mib=2000, use_mib=1000)
    found = memgate.admit(3000, machine=host.machine)
    assert found.kept_mib == 4000 + 1000
    assert (found.admitted, found.words) == (False, "memory: 8000 - 5000 - 3000 < 1000")


def test_a_scope_outside_moxis_slices_is_not_counted(host):
    gate_on(1000)
    other = host.manager / "app.slice" / "moxi-job-aaaaaaaaaaaa.scope"
    other.mkdir(parents=True)
    (other / "memory.max").write_text(f"{4096 * MIB}\n")
    assert memgate.admit(100, machine=host.machine).kept_mib == 0


# -- the lock ----------------------------------------------------------------------------

def test_two_admissions_under_the_lock_count_each_other(host):
    gate_on(1000)
    host.set_available(8000)
    first = memgate.admit(3000, unit="moxi-job-aaaaaaaaaaaa.scope", machine=host.machine)
    assert first.admitted and first.lease
    # The second finds the lock held: it waits, and is held once its wait runs out.
    second = memgate.admit(3000, unit="moxi-job-bbbbbbbbbbbb.scope", wait_s=2,
                           machine=host.machine)
    assert (second.admitted, second.reason) == (False, "lock")
    assert "moxi-job-aaaaaaaaaaaa.scope" in second.words
    assert sum(host.clock.slept) == pytest.approx(2)
    # The first's scope shows: the lock is free, and the second counts it.
    host.scope("moxi-job-aaaaaaaaaaaa.scope", "jobs", max_mib=3000, use_mib=0)
    second = memgate.admit(3000, unit="moxi-job-bbbbbbbbbbbb.scope", wait_s=0,
                           machine=host.machine)
    assert second.kept_mib == 3000
    assert (second.admitted, second.words) == (True, "memory: 8000 - 3000 - 3000 >= 1000")
    host.scope("moxi-job-bbbbbbbbbbbb.scope", "jobs", max_mib=3000, use_mib=0)
    third = memgate.admit(3000, wait_s=0, machine=host.machine)
    assert (third.admitted, third.words) == (False, "memory: 8000 - 6000 - 3000 < 1000")


def test_a_waiting_launch_goes_once_the_scope_it_waits_on_shows(host):
    gate_on(1000)
    memgate.admit(100, unit="moxi-job-aaaaaaaaaaaa.scope", machine=host.machine)
    shown = []

    def sleep(seconds):
        host.clock.sleep(seconds)
        if not shown:
            shown.append(host.scope("moxi-job-aaaaaaaaaaaa.scope", "jobs", max_mib=100,
                                    use_mib=100))

    host.machine.sleeper = sleep
    found = memgate.admit(100, machine=host.machine)
    assert found.admitted
    assert sum(host.clock.slept) == pytest.approx(memgate.POLL_S)


def test_the_lock_is_freed_when_the_launch_fails(host):
    gate_on(1000)
    first = memgate.admit(100, unit="moxi-job-aaaaaaaaaaaa.scope", machine=host.machine)
    assert memgate.admit(100, wait_s=0, machine=host.machine).reason == "lock"
    memgate.release(first)
    assert memgate.admit(100, wait_s=0, machine=host.machine).admitted


def test_a_release_by_an_admission_that_no_longer_holds_the_lock_frees_nothing(host):
    gate_on(1000)
    first = memgate.admit(100, machine=host.machine)
    host.clock.at += memgate.RELEASE_S
    second = memgate.admit(100, machine=host.machine)
    assert second.admitted
    memgate.release(first)
    assert memgate.admit(100, wait_s=0, machine=host.machine).reason == "lock"
    memgate.release(second)


def test_the_lock_is_freed_after_its_time_with_no_scope(host):
    gate_on(1000)
    memgate.admit(100, machine=host.machine)
    host.clock.at += memgate.RELEASE_S - 1
    assert memgate.admit(100, wait_s=0, machine=host.machine).reason == "lock"
    host.clock.at += 1
    assert memgate.admit(100, wait_s=0, machine=host.machine).admitted


def test_the_lock_is_freed_when_the_wall_clock_moves_behind_its_admission(host):
    gate_on(1000)
    memgate.admit(100, machine=host.machine)
    host.clock.at -= 1
    assert memgate.admit(100, wait_s=0, machine=host.machine).admitted


def test_a_launch_that_takes_no_room_neither_waits_for_nor_takes_the_lock(host):
    gate_on(1000)
    memgate.admit(100, machine=host.machine)
    found = memgate.admit(None, wait_s=0, machine=host.machine)
    assert (found.admitted, found.lease) == (True, None)
    assert host.clock.slept == []


# -- off, and off Linux ------------------------------------------------------------------

def test_with_reserve_zero_it_admits_everything_and_reads_nothing(tmp_path):
    def unread(*_args, **_kw):
        raise AssertionError("the gate read something while off")

    machine = memgate.Machine(system=_cap.System(env={}, platform="linux", output=unread,
                                                 which=unread),
                              meminfo=tmp_path / "none", pressure=tmp_path / "none",
                              available=unread, now=unread, sleeper=unread)
    found = memgate.admit(10 ** 9, machine=machine)
    assert (found.admitted, found.reason, found.lease) == (True, "off", None)
    assert memgate.last_reading() is None


def test_off_linux_it_reads_available_memory_only(tmp_path):
    gate_on(1000, psi=10.0)

    def no_systemctl(argv):
        raise AssertionError(f"ran {argv}")

    clock = Clock()
    machine = memgate.Machine(system=_cap.System(env={}, platform="darwin",
                                                 output=no_systemctl),
                              pressure=tmp_path / "none", available=lambda: 5000,
                              now=clock.now, sleeper=clock.sleep)
    found = memgate.admit(4000, machine=machine)
    assert (found.admitted, found.kept_mib, found.pressure) == (True, 0, None)
    host_rows = memgate.doctor_rows(machine=machine)
    assert "reads available physical memory only" in host_rows[0].detail


def test_need_must_be_a_whole_number_of_mib(host):
    gate_on(1000)
    for bad in (-1, 1.5, True):
        with pytest.raises(ValueError):
            memgate.admit(bad, machine=host.machine)


# -- the settings ------------------------------------------------------------------------

def test_the_gate_settings_ship_off_and_are_read_at_each_call():
    policy = _cap.cap_policy()
    assert (policy.reserve_mib, policy.psi_some_avg60_max, policy.job_need_mib) == (0, 0.0, 0)
    gate_on(4096, psi=10.0, job_need_mib=4608)
    policy = _cap.cap_policy()
    assert (policy.reserve_mib, policy.psi_some_avg60_max, policy.job_need_mib) == (
        4096, 10.0, 4608)
    assert policy.on() == []


@pytest.mark.parametrize(("key", "value", "fix"), [
    ("memory_gate.reserve_mib", -1, "set it to 0 or more MiB"),
    ("memory_gate.psi_some_avg60_max", -0.5, "set it to 0 or more"),
])
def test_a_gate_figure_below_zero_is_refused(key, value, fix):
    config.set_value("moxi", key, value, by="test")
    with pytest.raises(config.ConfigError) as caught:
        memgate.admit(100)
    assert (caught.value.key, caught.value.fix) == (key, fix)


def test_a_bad_gate_figure_does_not_break_caps_or_their_doctor_row(host):
    config.set_value("moxi", "memory_gate.reserve_mib", -5, by="test")
    assert _cap.cap_policy().reserve_mib == -5
    cap_rows = _cap.doctor_rows(system=host.machine.system)
    assert cap_rows[0].name == "memory cap"
    assert cap_rows[0].state == "ok"


# -- the doctor --------------------------------------------------------------------------

class Found:
    """A present module as the doctor's rows read it."""

    def __init__(self, name: str, daemons: dict):
        self.name = name
        self.daemons = daemons


def test_the_doctor_says_the_gate_is_off_as_shipped(host):
    [row] = memgate.doctor_rows(machine=host.machine)
    assert (row.name, row.state) == ("memory gate", "ok")
    assert row.detail.startswith("off (memory_gate.reserve_mib 0)")


def test_the_doctor_shows_the_figures_and_the_last_reading(host):
    time_settings("Asia/Kolkata", "12-hour")
    gate_on(4096, psi=10.0, job_need_mib=4608)
    [row] = memgate.doctor_rows(machine=host.machine)
    assert row.detail == ("reserve 4096 MiB, pressure at most 10, a job's need 4608 MiB; "
                          "no reading yet")
    host.set_available(5000)
    memgate.admit(4608, machine=host.machine)
    [row] = memgate.doctor_rows(machine=host.machine)
    shown = times.moment(host.clock.at, show_seconds=True)
    assert row.detail.endswith(
        f"; last reading {shown}: held, memory: 5000 - 0 - 4608 < 4096")
    assert memgate.last_reading()["reason"] == "memory"


def test_the_doctor_fails_a_gate_figure_it_cannot_use(host):
    config.set_value("moxi", "memory_gate.reserve_mib", -5, by="test")
    [row] = memgate.doctor_rows(machine=host.machine)
    assert (row.state, row.fix) == ("fail", "set it to 0 or more MiB")


def test_the_doctor_names_each_daemons_slice_or_that_its_system_ignores_it(host,
                                                                         monkeypatch):
    from moxi import units

    present = [Found("slots", {"server": {"command": "moxi-slots-server",
                                          "slice": "moxi-sessions.slice"},
                               "other": {"command": "moxi-slots-other"}}),
               Found("comms", {"daemon": {"command": "moxi-comms-daemon"}})]
    monkeypatch.setattr(units, "backend", lambda: "systemd")
    rows = {row.name: row for row in memgate.doctor_rows(present, machine=host.machine)}
    assert rows["memory gate slices"].detail == "slots/server: moxi-sessions.slice"
    monkeypatch.setattr(units, "backend", lambda: "launchd")
    rows = {row.name: row for row in memgate.doctor_rows(present, machine=host.machine)}
    assert rows["memory gate slices"].detail == (
        "slots/server: moxi-sessions.slice; launchd ignores a slice, so these run "
        "outside it")
    rows = memgate.doctor_rows([present[1]], machine=host.machine)
    assert [row.name for row in rows] == ["memory gate"]


def test_moxi_doctor_shows_the_gate_row_with_the_memory_cap_rows():
    from moxi.doctor import _run

    names = [row.name for row in _run.run(["moxi"]) if row.name.startswith("memory")]
    assert names.index("memory gate") > names.index("memory cap")
