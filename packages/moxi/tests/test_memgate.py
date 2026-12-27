"""The memory gate on made-up readings: the admission rule at its edge, the pressure
line, what each running scope keeps (its bound by MemoryMax, a declared line and an
owner's figure, short moxi commands' scopes, checks grouped by their expected peak and
the fallback where no peak matches), a replay of the scopes that once held every
launch, the lock between two launches and its three releases, the gate off, its
settings and its doctor rows. Nothing here reads this machine's memory or makes a
scope."""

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
        #: Each unit's Description, as `systemctl --user show` gives it; with
        #: `descriptions_read` False that call fails.
        self.descriptions: dict[str, str] = {}
        self.descriptions_read = True
        self.shows: list[list[str]] = []
        #: Each pid's environment, as `moxi.proc.process_env` would read it.
        self.envs: dict[int, dict[str, str]] = {}
        self.next_pid = 1000

        def output(argv):
            if argv[:2] == ["systemctl", "--user"] and "--property=ControlGroup" in argv:
                return 0, f"/{MANAGER}\n"
            if argv[:2] == ["systemctl", "--user"] and "--property=Id,Description" in argv:
                self.shows.append(argv[4:])
                if not self.descriptions_read:
                    return 1, ""
                return 0, "\n\n".join(f"Id={unit}\nDescription={self.descriptions[unit]}"
                                       for unit in argv[4:] if unit in self.descriptions)
            return 1, ""

        system = _cap.System(env={}, platform=platform, output=output,
                             which=lambda name: f"/usr/bin/{name}", cgroup_root=self.root)
        self.machine = memgate.Machine(system=system, meminfo=self.meminfo,
                                       pressure=self.pressure, now=self.clock.now,
                                       sleeper=self.clock.sleep,
                                       process_env=self.envs.get)

    def set_available(self, mib: int) -> None:
        self.meminfo.write_text(f"MemTotal:       31781000 kB\n"
                                f"MemFree:          100000 kB\n"
                                f"MemAvailable:   {mib * 1024} kB\n")

    def set_pressure(self, avg60: float) -> None:
        self.pressure.write_text(f"some avg10=0.00 avg60={avg60:.2f} avg300=0.00 total=1\n"
                                 "full avg10=0.00 avg60=0.00 avg300=0.00 total=1\n")

    def scope(self, unit: str, group: str, *, max_mib: int | None, use_mib: int,
              swap_mib: int = 0, high_mib: int | None = None, line: bool = False,
              tags: tuple[str | None, ...] = ()) -> Path:
        """A live scope; with `line`, its Description declares one, and each of `tags`
        is a process in it, carrying that run tag (None: a process with no tag)."""
        place = self.manager / "moxi.slice" / f"moxi-{group}.slice" / unit
        place.mkdir(parents=True)
        (place / "memory.max").write_text(f"{max_mib * MIB}\n" if max_mib else "max\n")
        (place / "memory.high").write_text(f"{high_mib * MIB}\n" if high_mib else "max\n")
        (place / "memory.stat").write_text(
            f"anon {use_mib * MIB}\nshmem 0\nkernel 0\nslab_reclaimable 0\nfile {9 * MIB}\n")
        (place / "memory.swap.current").write_text(f"{swap_mib * MIB}\n")
        fields = "line; " if line else ""
        self.descriptions[unit] = f"moxi cap; {fields}waiter 4242:99"
        pids = []
        for tag in tags:
            self.next_pid += 1
            self.envs[self.next_pid] = {"PATH": "/bin", **({"MOXI_RUN_TAG": tag} if tag else {})}
            pids.append(self.next_pid)
        (place / "cgroup.procs").write_text("".join(f"{pid}\n" for pid in reversed(pids)))
        return place

    def end(self, place: Path, *, freed_mib: int) -> None:
        """A scope that has ended, its use back in the available memory."""
        for name in place.iterdir():
            name.unlink()
        place.rmdir()
        meminfo = self.meminfo.read_text()
        available = int(meminfo.split("MemAvailable:")[1].split()[0]) // 1024
        self.set_available(available + freed_mib)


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
    assert row.problem == (
        "The system gives no memory pressure reading, so Moxi checks only for enough memory")
    assert row.fix_command is None


def test_a_gate_that_cannot_read_memory_holds_the_launch_and_says_why(host):
    gate_on(1000, psi=10.0)
    host.pressure.write_text("nothing here\n")
    found = memgate.admit(100, machine=host.machine)
    assert (found.admitted, found.reason) == (False, "unread")
    assert "pressure can't be read" in found.words
    [row] = memgate.doctor_rows(machine=host.machine)
    assert row.state == "warn"
    assert row.problem == "Moxi could not read memory pressure, so it holds jobs that need a reading"
    assert row.fix_command is None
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


def test_a_scope_that_declares_a_line_counts_to_its_memory_high(host):
    gate_on(1000)
    host.scope("moxi-check-aaaaaaaaaaaa.scope", "tests", max_mib=9536, high_mib=8000,
               line=True, use_mib=6000)
    found = memgate.admit(100, machine=host.machine)
    assert found.kept_mib == 8000 - 6000
    assert host.shows == [["moxi-check-aaaaaaaaaaaa.scope"]]


def test_a_high_without_a_line_or_a_line_without_a_high_counts_to_memory_max(host):
    gate_on(1000)
    host.scope("moxi-test-aaaaaaaaaaaa.scope", "tests", max_mib=9536, high_mib=8000,
               use_mib=1000)
    host.scope("moxi-dev-bbbbbbbbbbbb.scope", "tests", max_mib=4000, line=True,
               use_mib=1000)
    found = memgate.admit(100, machine=host.machine)
    assert found.kept_mib == (9536 - 1000) + (4000 - 1000)
    assert host.shows == [["moxi-test-aaaaaaaaaaaa.scope"]]


def test_a_line_whose_description_cannot_be_read_counts_to_memory_max(host):
    gate_on(1000)
    host.scope("moxi-check-aaaaaaaaaaaa.scope", "tests", max_mib=9536, high_mib=8000,
               line=True, use_mib=6000)
    host.descriptions_read = False
    assert memgate.admit(100, machine=host.machine).kept_mib == 9536 - 6000


def test_an_owners_figure_is_the_lowest_bound_never_above_memory_max(host):
    gate_on(1000)
    unit = "moxi-check-aaaaaaaaaaaa.scope"
    host.scope(unit, "tests", max_mib=9536, high_mib=8000, line=True, use_mib=1000)
    assert memgate.admit(100, expect_mib={unit: 20000},
                         machine=host.machine).kept_mib == 8000 - 1000


def test_a_finish_or_merge_target_scope_counts_no_room(host):
    gate_on(1000)
    host.scope("moxi-job-aaaaaaaaaaaa.scope", "jobs", max_mib=4608, use_mib=120)
    host.scope("moxi-job-bbbbbbbbbbbb.scope", "jobs", max_mib=4608, use_mib=120)
    host.scope("moxi-job-cccccccccccc.scope", "jobs", max_mib=4608, use_mib=120)
    found = memgate.admit(100, commands={"moxi-job-aaaaaaaaaaaa.scope": "finish",
                                         "moxi-job-bbbbbbbbbbbb.scope": "merge-target"},
                          machine=host.machine)
    assert found.kept_mib == 4608 - 120
    assert [one.expected_mib for one in found.rooms] == [0, 0, 4608]


def test_a_command_verb_outside_the_list_is_refused(host):
    gate_on(1000)
    with pytest.raises(ValueError, match="verb is one of check, finish, merge-target"):
        memgate.admit(100, commands={"moxi-job-aaaaaaaaaaaa.scope": "watch"},
                      machine=host.machine)


class Reader:
    """An `expect_tags` reader that counts its calls."""

    def __init__(self, peaks=None, *, raises: bool = False):
        self.peaks = peaks
        self.raises = raises
        self.calls = 0

    def __call__(self):
        self.calls += 1
        if self.raises:
            raise RuntimeError("rounds can't be read")
        return self.peaks


def test_a_checks_run_scopes_count_once_by_its_expected_peak_where_it_is_lower(host):
    gate_on(1000)
    host.scope("moxi-check-aaaaaaaaaaaa.scope", "tests", max_mib=9536, high_mib=8000,
               line=True, use_mib=1000, tags=(None, "T1"))
    host.scope("moxi-test-bbbbbbbbbbbb.scope", "tests", max_mib=4000, use_mib=500,
               tags=("T1",))
    host.scope("moxi-job-cccccccccccc.scope", "jobs", max_mib=4608, use_mib=100,
               tags=("T1",))
    commands = {"moxi-job-cccccccccccc.scope": "check"}
    low = memgate.admit(100, commands=commands, expect_tags=Reader({"T1": 4000}),
                        machine=host.machine)
    assert low.kept_mib == 4000 - 1500
    assert [(one.unit, one.expected_mib, one.run_tag, one.peak_mib) for one in low.rooms] == [
        ("moxi-job-cccccccccccc.scope", 0, None, None),
        ("moxi-check-aaaaaaaaaaaa.scope", 8000, "T1", 4000),
        ("moxi-test-bbbbbbbbbbbb.scope", 4000, "T1", 4000)]
    memgate.release(low)
    high = memgate.admit(100, commands=commands, expect_tags=Reader({"T1": 14336}),
                         machine=host.machine)
    assert high.kept_mib == (8000 - 1000) + (4000 - 500)


def test_a_check_command_scope_with_no_run_scope_is_its_checks_group(host):
    gate_on(1000)
    host.scope("moxi-job-cccccccccccc.scope", "jobs", max_mib=4608, use_mib=1000,
               tags=("T1",))
    commands = {"moxi-job-cccccccccccc.scope": "check"}
    found = memgate.admit(100, commands=commands, expect_tags=Reader({"T1": 3000}),
                          machine=host.machine)
    assert found.kept_mib == 3000 - 1000


@pytest.mark.parametrize("peaks, tags", [
    (None, ("T1",)),
    ({}, ("T1",)),
    ({"T2": 3000}, ("T1",)),
    ({"T1": 3000}, (None,)),
    ({"T1": 3000}, ()),
])
def test_a_scope_no_peak_matches_counts_by_its_own_bound(host, peaks, tags):
    gate_on(1000)
    host.scope("moxi-check-aaaaaaaaaaaa.scope", "tests", max_mib=9536, high_mib=8000,
               line=True, use_mib=1000, tags=tags)
    host.scope("moxi-job-cccccccccccc.scope", "jobs", max_mib=4608, use_mib=100,
               tags=tags)
    found = memgate.admit(100, commands={"moxi-job-cccccccccccc.scope": "check"},
                          expect_tags=Reader(peaks), machine=host.machine)
    assert found.kept_mib == (8000 - 1000) + (4608 - 100)


def test_a_tag_whose_process_env_cannot_be_read_is_no_match(host):
    gate_on(1000)
    host.scope("moxi-job-cccccccccccc.scope", "jobs", max_mib=4608, use_mib=100,
               tags=("T1",))
    host.envs.clear()
    found = memgate.admit(100, commands={"moxi-job-cccccccccccc.scope": "check"},
                          expect_tags=Reader({"T1": 200}), machine=host.machine)
    assert found.kept_mib == 4608 - 100


def test_the_reader_is_called_once_and_only_when_a_run_or_check_scope_is_counted(host):
    gate_on(1000)
    reader = Reader({"T1": 3000})
    host.scope("moxi-job-aaaaaaaaaaaa.scope", "jobs", max_mib=4608, use_mib=100,
               tags=("T1",))
    host.scope("moxi-job-bbbbbbbbbbbb.scope", "jobs", max_mib=4608, use_mib=100,
               tags=("T1",))
    finishes = {"moxi-job-aaaaaaaaaaaa.scope": "finish"}
    found = memgate.admit(100, commands=finishes, expect_tags=reader, machine=host.machine)
    assert reader.calls == 0
    memgate.release(found)
    assert memgate.admit(None, expect_tags=reader, machine=host.machine).admitted
    assert reader.calls == 0
    host.scope("moxi-check-cccccccccccc.scope", "tests", max_mib=4000, use_mib=100,
               tags=("T1",))
    memgate.admit(100, commands=finishes, expect_tags=reader, machine=host.machine)
    assert reader.calls == 1


def test_off_or_off_linux_the_reader_is_never_called(tmp_path):
    reader = Reader({"T1": 3000})
    off = Host(tmp_path / "off")
    off.scope("moxi-check-aaaaaaaaaaaa.scope", "tests", max_mib=4000, use_mib=100,
              tags=("T1",))
    assert memgate.admit(100, expect_tags=reader, machine=off.machine).reason == "off"
    gate_on(1000)
    darwin = Host(tmp_path / "darwin", platform="darwin")
    darwin.scope("moxi-check-aaaaaaaaaaaa.scope", "tests", max_mib=4000, use_mib=100,
                 tags=("T1",))
    darwin.machine.available = lambda: 50_000
    assert memgate.admit(100, expect_tags=reader, machine=darwin.machine).admitted
    assert reader.calls == 0


# -- the replay: the scopes that held every launch ---------------------------------------

TAGS = {"TA": 11311, "TB": 11311}
COMMANDS = {"moxi-job-000000000001.scope": "check", "moxi-job-000000000002.scope": "check"}
AGENT = 4608


class Replay:
    """Two moxi-dev check scopes with lines and tags (A and B), their check command jobs'
    scopes (job 1 and 2), an agent's job scope (job 3), a static scope (D) and a
    full-size `moxi-dev cap` scope with a line (C), on a gate with a 4096 reserve and a
    pressure figure of 10, pressure 0.8."""

    def __init__(self, host: Host, *, a_mib: int, b_mib: int, d_mib: int,
                 available_mib: int):
        gate_on(4096, psi=10.0, job_need_mib=AGENT)
        self.host = host
        host.set_available(available_mib)
        host.set_pressure(0.8)
        host.scope("moxi-check-00000000000a.scope", "tests", max_mib=9536, high_mib=8000,
                   line=True, use_mib=a_mib, tags=("TA", "TA"))
        host.scope("moxi-check-00000000000b.scope", "tests", max_mib=9536, high_mib=8000,
                   line=True, use_mib=b_mib, tags=("TB",))
        host.scope("moxi-job-000000000001.scope", "jobs", max_mib=4608, use_mib=120,
                   tags=(None, "TA"))
        host.scope("moxi-job-000000000002.scope", "jobs", max_mib=4608, use_mib=120,
                   tags=("TB",))
        host.scope("moxi-job-000000000003.scope", "jobs", max_mib=4608, use_mib=450,
                   tags=(None,))
        host.scope("moxi-static-00000000000d.scope", "tests", max_mib=3584, use_mib=d_mib)
        self.full = host.scope("moxi-dev-00000000000c.scope", "tests", max_mib=12608,
                               high_mib=11072, line=True, use_mib=600, tags=("TC",))

    def admit(self, need_mib, *, today: bool = False, reader=None):
        """One launch's answer, by the count here or, with `today`, by the count that
        read every scope to its MemoryMax and took no commands or peaks."""
        self.host.descriptions_read = not today
        found = memgate.admit(need_mib, commands=None if today else COMMANDS,
                              expect_tags=None if today else (reader or Reader(TAGS)),
                              machine=self.host.machine)
        memgate.release(found)
        return found


@pytest.mark.parametrize("case, kept, kept_gone, today, today_gone", [
    (dict(a_mib=6000, b_mib=5500, d_mib=1500, available_mib=19700),
     21214, 10742, 34798, 22790),
    (dict(a_mib=300, b_mib=300, d_mib=300, available_mib=20700),
     33314, 22842, 46898, 34890),
], ids=["part-way", "fresh"])
def test_the_replay_lets_finishes_through_and_an_agent_once_the_full_run_is_gone(
        host, case, kept, kept_gone, today, today_gone):
    replay = Replay(host, **case)
    finish = replay.admit(None)
    assert (finish.admitted, finish.reason) == (True, "room")
    agent = replay.admit(AGENT)
    assert (agent.admitted, agent.kept_mib) == (False, kept)
    old = replay.admit(AGENT, today=True)
    assert (old.admitted, old.kept_mib) == (False, today)
    host.end(replay.full, freed_mib=600)
    assert replay.admit(None).admitted
    gone = replay.admit(AGENT)
    assert gone.kept_mib == kept_gone
    assert gone.admitted is (case["a_mib"] == 6000)
    old = replay.admit(AGENT, today=True)
    assert (old.admitted, old.kept_mib) == (False, today_gone)


@pytest.mark.parametrize("reader", [None, Reader(None), Reader(TAGS, raises=True)],
                         ids=["no reader", "no peaks", "raises"])
def test_the_replay_with_no_peaks_counts_check_command_scopes_to_their_max(host, reader):
    replay = Replay(host, a_mib=6000, b_mib=5500, d_mib=1500, available_mib=19700)
    host.end(replay.full, freed_mib=600)
    host.descriptions_read = True
    found = memgate.admit(AGENT, commands=COMMANDS, expect_tags=reader,
                          machine=host.machine)
    assert (found.admitted, found.kept_mib) == (False, 19718)
    assert found.words == "memory: 20300 - 19718 - 4608 < 4096"
    finish = memgate.admit(None, commands=COMMANDS, expect_tags=reader,
                           machine=host.machine)
    assert finish.admitted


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
    assert row.problem == "Moxi could not use its settings for delaying jobs when memory is low"
    assert row.fix_command is None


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
