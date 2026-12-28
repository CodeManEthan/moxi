"""Job scopes for the launcher's launches: a queued run's and a session's figures and
group, the start as before with the figures at 0, the refusals (a failed cap, no cap
under `memory_cap.required`, no job-scope backend, no MemoryMax under `required`), the
end by the cap, each job's recorded peak, and the queue's memory gate and its wait for a
lost run's scope."""

from __future__ import annotations

import os
import sys
from datetime import datetime, timezone
from functools import partial
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import config, memgate, paths, proc, times

from moxi_launcher import jobcap, live, queue, queue_store, state, store, targets, tick, waiter

ON = {"memory.job_max_mib": 4608, "memory.job_swap_mib": 2560,
      "memory.session_max_mib": 3072, "memory.session_swap_mib": 1024}
OFF = dict.fromkeys(ON, 0)


@pytest.fixture
def machine(monkeypatch):
    """A machine whose cap plan, policy and caps above are this test's."""
    given = SimpleNamespace(required=False, backend="scope", above=None, plans=[])

    def cap_plan(cap, env=None):
        given.plans.append(cap)
        if given.backend is None:
            return proc.CapPlan(cap, None, "no job-scope backend (not Linux)")
        return proc.CapPlan(cap, given.backend, "faked", unit="moxi-job-x.scope",
                            slice_name=f"moxi-{cap.group}.slice")

    monkeypatch.setattr(proc, "cap_plan", cap_plan)
    monkeypatch.setattr(proc, "cap_policy",
                        lambda env=None: proc.Policy(required=given.required))
    monkeypatch.setattr(proc, "capped_here", lambda env=None: given.above)
    monkeypatch.setattr(jobcap, "planned_cgroup", lambda made, env: f"/scope/{made.unit}")
    return given


# -- the plan ----------------------------------------------------------------------------

def test_with_the_figures_at_0_a_launch_starts_as_before(machine):
    assert jobcap.plan(jobcap.JOB, "r1", settings=OFF) is None
    assert jobcap.plan(jobcap.SESSION, "r1", settings={}) is None
    assert machine.plans == []


@pytest.mark.parametrize(("kind", "group", "figures"), [
    (jobcap.JOB, "jobs", (4608, 2560)), (jobcap.SESSION, "sessions", (3072, 1024))])
def test_a_queued_run_and_a_session_take_their_own_figures_and_group(machine, kind, group,
                                                                      figures):
    made = jobcap.plan(kind, "req-1", settings=ON)
    cap = made.cap
    assert (cap.max_mib, cap.swap_max_mib, cap.group, cap.kind, cap.name) == (
        *figures, group, "job", kind)
    assert cap.high_mib is None and cap.waiter
    assert made.unit == jobcap.unit_for(kind, "req-1")
    assert made.unit.startswith(f"moxi-{kind}-") and made.unit.endswith(".scope")
    assert jobcap.unit_for(kind, "req-1") != jobcap.unit_for(kind, "req-2")


def test_a_terminal_launch_has_no_waiter(machine):
    assert not jobcap.plan(jobcap.SESSION, "r1", settings=ON, waiter=False).cap.waiter


def test_a_swap_figure_alone_starts_a_scope_with_no_max(machine):
    made = jobcap.plan(jobcap.JOB, "r1", settings={**OFF, "memory.job_swap_mib": 512})
    assert (made.cap.max_mib, made.cap.swap_max_mib) == (None, 512)


def test_required_with_the_figures_at_0_refuses_naming_the_key(machine):
    machine.required = True
    with pytest.raises(jobcap.Refused) as refused:
        jobcap.plan(jobcap.JOB, "r1", settings=OFF)
    assert "memory_cap.required" in refused.value.words
    assert "memory.job_swap_mib" in refused.value.words
    machine.above = object()
    assert jobcap.plan(jobcap.JOB, "r1", settings=OFF) is None


def test_required_refuses_a_job_scope_with_no_memory_max(machine):
    machine.required = True
    with pytest.raises(jobcap.Refused) as refused:
        jobcap.plan(jobcap.SESSION, "r1", settings={**OFF, "memory.session_swap_mib": 64})
    assert "MemoryMax" in refused.value.words
    assert "memory.session_max_mib" in refused.value.words


@pytest.mark.parametrize(("settings", "required", "refused"), [
    (ON, False, True), (OFF, True, True), (ON, True, True), (OFF, False, False)])
def test_with_no_job_scope_backend_a_launch_on_or_required_is_refused(
        machine, settings, required, refused):
    machine.backend, machine.required = None, required
    if not refused:
        assert jobcap.plan(jobcap.JOB, "r1", settings=settings) is None
        return
    with pytest.raises(jobcap.Refused) as said:
        jobcap.plan(jobcap.JOB, "r1", settings=settings)
    assert "no job-scope backend (not Linux)" in said.value.words


def test_a_check_command_takes_none_of_the_gates_room():
    check = SimpleNamespace(is_command=True, command=("/x/bin/moxi", "rounds", "check"))
    other = SimpleNamespace(is_command=True, command=("pytest", "-q"))
    agent = SimpleNamespace(is_command=False, command=())
    assert jobcap.need_mib(check, settings=ON, gate_need=100) is None
    assert jobcap.need_mib(other, settings=ON, gate_need=100) == 4608
    assert jobcap.need_mib(agent, settings=OFF, gate_need=100) == 100


@pytest.mark.parametrize(("argv", "verb"), [
    (("/x/bin/moxi", "rounds", "check", "moxi/x", "B1"), "check"),
    (("moxi", "rounds", "finish", "moxi/x", "B1"), "finish"),
    (("MOXI.EXE", "rounds", "merge-target", "moxi/x", "B1"), "merge-target"),
])
def test_a_short_moxi_command_takes_none_of_the_gates_room(argv, verb):
    job = SimpleNamespace(is_command=True, command=argv)
    assert jobcap.short_verb(argv) == verb
    assert jobcap.need_mib(job, settings=ON, gate_need=100) is None


@pytest.mark.parametrize("argv", [
    ("env", "A=1", "moxi", "rounds", "finish", "moxi/x", "B1"),
    ("bash", "-c", "moxi rounds finish moxi/x B1"),
    ("moxi", "rounds", "list"),
    ("moxi", "rounds"),
    ("moxi-dev", "rounds", "finish"),
])
def test_any_other_command_job_needs_the_job_figure(argv):
    job = SimpleNamespace(is_command=True, command=argv)
    assert jobcap.short_verb(argv) is None
    assert jobcap.need_mib(job, settings=ON, gate_need=100) == 4608
    assert jobcap.need_mib(job, settings=OFF, gate_need=100) == 100


def test_a_short_commands_scope_is_its_rows_unit_with_its_verb():
    finish = SimpleNamespace(is_command=True, command=("moxi", "rounds", "finish", "r"))
    other = SimpleNamespace(is_command=True, command=("pytest",))
    capped = SimpleNamespace(values={jobcap.CAP: {"backend": "scope",
                                                  "unit": "moxi-job-a.scope"}})
    windows = SimpleNamespace(values={jobcap.CAP: {"backend": "job", "unit": None}})
    assert jobcap.command_scope(finish, capped) == ("moxi-job-a.scope", "finish")
    assert jobcap.command_scope(other, capped) is None
    assert jobcap.command_scope(finish, windows) is None
    assert jobcap.command_scope(finish, SimpleNamespace(values={})) is None
    assert jobcap.command_scope(finish, None) is None


# -- the running checks' expected peaks ------------------------------------------------------

@pytest.fixture
def rounds_api(monkeypatch):
    """rounds as `moxi.modules` finds it: installed, at interface 3, its `check_runs`
    giving `runs`; each load counted."""
    from moxi import modules

    given = SimpleNamespace(installed=True, ok=True, runs=[], loads=[])

    def load(name, interface=None):
        given.loads.append((name, interface))
        if callable(given.runs):
            check_runs = given.runs
        else:
            def check_runs():
                return given.runs
        return SimpleNamespace(ok=given.ok, api=SimpleNamespace(check_runs=check_runs))

    monkeypatch.setattr(modules, "available", lambda name: given.installed)
    monkeypatch.setattr(modules, "load", load)
    return given


def test_the_reader_gives_each_running_checks_tag_its_expected_peak(rounds_api):
    rounds_api.runs = [
        {"check_lock": 1, "run_tag": "a", "expect_mib": 11311, "orphan": False},
        {"check_lock": 2, "run_tag": "b", "expect_mib": None, "orphan": False},
        {"check_lock": 3, "run_tag": "c", "expect_mib": 2000, "orphan": True},
        {"check_lock": 4, "run_tag": "c", "expect_mib": 3000, "orphan": False},
        {"check_lock": 5, "run_tag": None, "expect_mib": 1000, "orphan": False},
        {"check_lock": 6, "run_tag": "d", "expect_mib": True, "orphan": False}]
    reader = jobcap.CheckPeaks()
    assert rounds_api.loads == []
    assert reader() == {"a": 11311, "c": 3000}
    assert reader() == {"a": 11311, "c": 3000}
    assert rounds_api.loads == [("rounds", 3)]


def test_without_rounds_or_its_interface_3_the_reader_gives_none(rounds_api):
    rounds_api.installed = False
    assert jobcap.CheckPeaks()() is None
    assert rounds_api.loads == []
    rounds_api.installed, rounds_api.ok = True, False
    assert jobcap.CheckPeaks()() is None


def test_a_read_that_fails_gives_none_and_is_not_tried_again_that_pass(rounds_api):
    calls = []

    def check_runs():
        calls.append(1)
        raise OSError("unreadable")

    rounds_api.runs = check_runs
    reader = jobcap.CheckPeaks()
    assert reader() is None
    assert reader() is None
    assert calls == [1]


def test_the_launchers_admit_hands_the_gate_its_commands_and_reader(monkeypatch):
    asked = []
    monkeypatch.setattr(memgate, "admit", lambda need_mib, **kw: asked.append(
        (need_mib, kw)) or memgate.Admission(admitted=True, reason="room", words="ok"))
    reader = jobcap.CheckPeaks()
    jobcap.admit(4608, commands={"moxi-job-a.scope": "finish"}, expect_tags=reader)
    [(need, kw)] = asked
    assert need == 4608 and kw["wait_s"] == 0
    assert kw["commands"] == {"moxi-job-a.scope": "finish"}
    assert kw["expect_tags"] is reader


@pytest.mark.parametrize("need", [4608, None])
def test_an_off_gate_or_a_launch_that_takes_no_room_never_reads_rounds(rounds_api, need):
    rounds_api.runs = [{"check_lock": 1, "run_tag": "a", "expect_mib": 1, "orphan": False}]
    if need is None:
        config.set_value("moxi", "memory_gate.reserve_mib", 100, by="test")
    found = jobcap.admit(need, commands={"moxi-job-a.scope": "check"},
                         expect_tags=jobcap.CheckPeaks())
    assert found.admitted, found
    assert rounds_api.loads == []


def test_a_bad_cap_figure_no_job_scope_reads_leaves_a_launch_as_before():
    config.set_value("moxi", "memory_cap.static_max_mib", -1, by="test")
    assert jobcap.plan(jobcap.SESSION, "r1", settings=OFF) is None
    assert jobcap.plan(jobcap.JOB, "r1", settings=OFF) is None
    config.set_value("moxi", "memory_cap.required", value=True, by="test")
    assert jobcap.required_cap() is True


def test_a_gate_that_is_on_still_refuses_a_bad_cap_figure():
    config.set_value("moxi", "memory_cap.static_max_mib", -1, by="test")
    config.set_value("moxi", "memory_gate.reserve_mib", 100, by="test")
    with pytest.raises(config.ConfigError):
        jobcap.admit(0)


@pytest.mark.parametrize("key", ["memory_gate.job_need_mib",
                                 "memory_gate.psi_some_avg60_max"])
def test_an_off_gate_admits_whatever_gate_figure_it_never_reads_is_bad(key):
    config.set_value("moxi", key, -1, by="test")
    assert jobcap.admit(0).reason == "off"
    config.set_value("moxi", "memory_gate.reserve_mib", 100, by="test")
    with pytest.raises(config.ConfigError) as refused:
        jobcap.admit(0)
    assert refused.value.key == key


def test_a_bad_reserve_figure_is_still_refused():
    config.set_value("moxi", "memory_gate.reserve_mib", -1, by="test")
    with pytest.raises(config.ConfigError) as refused:
        jobcap.admit(0)
    assert refused.value.key == "memory_gate.reserve_mib"


def hand_written(*lines: str) -> None:
    """The core's config file written by hand, as `moxi config set` refuses to write it."""
    path = paths.core().config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")


WRONG_TYPES = ['memory_gate.job_need_mib = "abc"', "memory_gate.job_need_mib = true",
               "memory_gate.job_need_mib = 1.5", 'memory_gate.psi_some_avg60_max = "x"',
               'memory_cap.static_max_mib = "x"']


@pytest.mark.parametrize("line", WRONG_TYPES)
def test_an_off_gate_admits_and_launches_plan_past_a_figure_of_the_wrong_type(line):
    hand_written(line)
    assert jobcap.admit(512).reason == "off"
    assert jobcap.admit(None).reason == "off"
    assert jobcap.plan(jobcap.SESSION, "r1", settings=OFF) is None
    assert jobcap.required_cap() is False


@pytest.mark.parametrize("line", WRONG_TYPES)
def test_a_figure_of_the_wrong_type_leaves_required_and_an_on_gate_read(line):
    hand_written(line, "memory_cap.required = true", "memory_gate.reserve_mib = 100")
    assert jobcap.required_cap() is True
    with pytest.raises(config.ConfigError) as refused:
        jobcap.admit(0)
    assert refused.value.key == line.split(" ")[0]


@pytest.mark.parametrize(("lines", "key"), [
    (['memory_cap.static_max_mib = "x"', 'memory_gate.reserve_mib = "y"'],
     "memory_gate.reserve_mib"),
    (['memory_gate.job_need_mib = "x"', "memory_gate.reserve_mib = 1.5"],
     "memory_gate.reserve_mib"),
])
def test_a_reserve_figure_of_the_wrong_type_is_still_refused(lines, key):
    hand_written(*lines)
    assert jobcap.plan(jobcap.SESSION, "r1", settings=OFF) is None
    with pytest.raises(config.ConfigError) as refused:
        jobcap.admit(0)
    assert refused.value.key == key


def test_a_required_of_the_wrong_type_is_still_refused():
    hand_written('memory_cap.static_max_mib = "x"', 'memory_cap.required = "yes"')
    with pytest.raises(config.ConfigError) as refused:
        jobcap.required_cap()
    assert refused.value.key == "memory_cap.required"


# -- the waiter --------------------------------------------------------------------------

@pytest.fixture
def conn(tmp_path):
    db_conn = store.connect(tmp_path / "launcher.db")
    store.insert(db_conn, request_id="r1", by="ann", harness="command", target="headless",
                 cwd=str(tmp_path), values={}, argv=["x"], env={}, posture="")
    yield db_conn
    db_conn.close()


@pytest.fixture
def spawned(monkeypatch):
    """The waiter's spawn, recording the cap it was given and starting the command
    plainly."""
    seen = []

    def spawn(argv, **kwargs):
        seen.append(kwargs.pop("cap", None))
        return proc.spawn(argv, **kwargs)

    monkeypatch.setattr(targets, "_spawn", spawn)
    return seen


def settings_are(monkeypatch, found):
    from moxi_launcher import settings

    monkeypatch.setattr(settings, "current", lambda: found)


def begin(conn, tmp_path):
    return waiter.begin(conn, "r1", [sys.executable, "-c", "pass"], cwd=str(tmp_path),
                        output=tmp_path / "r1.log")


def test_a_session_starts_in_its_scope_and_its_row_keeps_the_cap(
        conn, tmp_path, machine, spawned, monkeypatch):
    settings_are(monkeypatch, ON)
    pid = begin(conn, tmp_path)
    assert pid is not None and spawned[0].unit == jobcap.unit_for(jobcap.SESSION, "r1")
    assert spawned[0].cap.group == "sessions"
    cap = jobcap.cap_of(store.get(conn, "r1"))
    assert (cap["kind"], cap["max_mib"], cap["swap_mib"]) == ("session", 3072, 1024)
    assert cap["pid"] == pid and store.parse_time(cap["started_at"]).tzinfo is not None
    assert cap["cgroup"].endswith(f"/{cap['unit']}")
    assert "session cap (scope)" in jobcap.words(store.get(conn, "r1"))


def test_a_queued_run_starts_at_the_job_figures(conn, tmp_path, machine, spawned,
                                                 monkeypatch):
    settings_are(monkeypatch, ON)
    monkeypatch.setattr(queue_store, "of_request",
                        lambda c, rid: object() if rid == "r1" else None)
    assert begin(conn, tmp_path) is not None
    assert spawned[0].cap.group == "jobs" and spawned[0].cap.max_mib == 4608


def test_with_the_figures_at_0_the_waiter_starts_as_before(conn, tmp_path, machine,
                                                           spawned, monkeypatch):
    settings_are(monkeypatch, OFF)
    assert begin(conn, tmp_path) is not None
    assert spawned == [None] and jobcap.cap_of(store.get(conn, "r1")) is None


def test_a_cap_that_fails_to_start_ends_the_row_failed(conn, tmp_path, machine,
                                                       monkeypatch):
    settings_are(monkeypatch, ON)

    def spawn(argv, **kwargs):
        raise proc.CapError("the memory cap could not be made (scope, exit 1): no")

    monkeypatch.setattr(targets, "_spawn", spawn)
    assert begin(conn, tmp_path) is None
    row = store.get(conn, "r1")
    assert (row.state, row.reason) == ("failed", targets.SPAWN_FAILED)


def test_a_refused_launch_starts_nothing(conn, tmp_path, machine, spawned, monkeypatch):
    settings_are(monkeypatch, OFF)
    machine.required = True
    assert begin(conn, tmp_path) is None
    assert spawned == []
    row = store.get(conn, "r1")
    assert (row.state, row.reason) == ("failed", targets.SPAWN_FAILED)
    [failed] = [e for e in store.events(conn, "r1") if e.kind == "start-failed"]
    assert "memory_cap.required" in failed.detail["why"]


def test_a_capped_start_leaves_the_launch_log_free_to_write(conn, tmp_path, machine,
                                                          monkeypatch):
    settings_are(monkeypatch, ON)
    wrote = []

    def spawn(argv, **kwargs):
        # Another writer while the scope starts, giving up at once when it is locked.
        other_conn = store.connect(tmp_path / "launcher.db")
        try:
            other_conn.execute("PRAGMA busy_timeout = 0")
            wrote.append(store.add_values(other_conn, "r1", probe=1))
        finally:
            other_conn.close()
        kwargs.pop("cap")
        return proc.spawn(argv, **kwargs)

    monkeypatch.setattr(targets, "_spawn", spawn)
    assert begin(conn, tmp_path) is not None
    assert wrote == [True]
    assert store.get(conn, "r1").state == "started"


def test_a_capped_start_whose_row_left_spawning_meanwhile_is_ended(conn, tmp_path, machine,
                                                                    monkeypatch):
    settings_are(monkeypatch, ON)
    ended = []

    def spawn(argv, **kwargs):
        store.set_state(conn, "r1", "failed", reason="gave-up", leaving=("spawning",))
        kwargs.pop("cap")
        return proc.spawn([sys.executable, "-c", "import time; time.sleep(30)"], **kwargs)

    real_end = proc.end_tree
    monkeypatch.setattr(proc, "end_tree", lambda ident, **kw: ended.append(ident.pid)
                        or real_end(ident, **kw))
    monkeypatch.setattr(targets, "_spawn", spawn)
    assert begin(conn, tmp_path) is None
    assert len(ended) == 1 and store.get(conn, "r1").state == "failed"


class Counted:
    """A stand-in for `jobcap.Kills`: each wait reads the next count."""

    def __init__(self, counts):
        self.counts, self.seen = list(counts), 0

    def read(self):
        return self.seen

    def wait(self, timeout_s):
        if self.counts:
            self.seen = self.counts.pop(0)


SCOPE = "/user.slice/user-1000.slice/user@1000.service/moxi.slice/" \
        "moxi-sessions.slice/moxi-session-a.scope"
BEGAN = 1_800_000_000
ENDED_AT = BEGAN + 5 * 3600
HARNESS_PID = 11223


def stamp(at):
    return store.stamp(datetime.fromtimestamp(at, timezone.utc))


def begin_record(conn, rid="r1", *, kind="session"):
    store.set_state(conn, rid, "started", leaving=("spawning",), pid=HARNESS_PID,
                    pid_started=BEGAN)
    store.add_values(conn, rid, cap={"backend": "scope", "cgroup": SCOPE,
                                    "unit": SCOPE.rsplit("/", 1)[-1], "kind": kind,
                                    "max_mib": 5632, "swap_mib": 2560,
                                    "started_at": stamp(BEGAN), "pid": HARNESS_PID})


def record(at, *, pid=HARNESS_PID, task="codex", cap=SCOPE, scope=SCOPE):
    constraint = (f"CONSTRAINT_MEMCG,nodemask=(null),cpuset=/,mems_allowed=0,oom_memcg={cap}"
                  if cap else "CONSTRAINT_NONE,nodemask=(null),cpuset=/,mems_allowed=0,global_oom")
    return (f"{at:.6f} host kernel: oom-kill:constraint={constraint},task_memcg={scope},"
            f"task={task},pid={pid},uid=1000")


def kill_log(tmp_path, *reads, can_read=True, booted_at=BEGAN - 1, unit_line="",
             platform="linux"):
    stat = tmp_path / "stat"
    stat.write_text(f"btime {booted_at}\n")
    age_s = 0.0
    returned = iter(reads)
    latest = [""]

    def journal(*args):
        if args[:3] == ("-k", "-b", "-n"):
            return (0, "kernel line") if can_read else (1, "")
        if "--user" in args:
            assert f"--since=@{BEGAN:.6f}" in args
            assert f"--until=@{ENDED_AT + 5:.6f}" in args
            return 0, unit_line
        assert f"--until=@{ENDED_AT + 5:.6f}" in args
        latest[0] = next(returned, latest[0])
        return 0, latest[0]

    def sleep(seconds):
        nonlocal age_s
        age_s += seconds

    return proc.KillLog(journal=journal, platform=platform, stat=stat,
                        clock=lambda: age_s, sleeper=sleep)


@pytest.mark.parametrize(("records", "code", "expected", "cause"), [
    ([record(ENDED_AT - 1)], -9,
     "ended: it reached its memory limit (5632 MiB and 2560 MiB of swap). "
     "Change the limit: moxi config set launcher memory.session_max_mib N", "own"),
    ([record(ENDED_AT - 4 * 3600, pid=456, task="chrome-headless")], -9,
     "ended, signal 9", None),
    ([record(ENDED_AT - 10, pid=456, cap="/user.slice"), record(ENDED_AT - 1)], -9,
     "ended: it reached its memory limit (5632 MiB and 2560 MiB of swap). "
     "Change the limit: moxi config set launcher memory.session_max_mib N", "own"),
    ([], -9, "ended, signal 9", None),
    ([record(ENDED_AT - 20, pid=456)], 1,
     "ended, exit 1. 20 seconds earlier the system ended codex in it, at its memory limit.", None),
    pytest.param([record(ENDED_AT + 1)], -9,
                 "ended: it reached its memory limit (5632 MiB and 2560 MiB of swap). "
                 "Change the limit: moxi config set launcher memory.session_max_mib N", "own",
                 id="journal-stamp-after-end"),
    pytest.param([record(ENDED_AT + 5.001)], -9, "ended, signal 9", None,
                 id="journal-stamp-past-grace"),
    ([record(BEGAN - 1), record(ENDED_AT + 1, scope=SCOPE + "/child")],
     -9, "ended, signal 9", None),
    ([record(ENDED_AT + 1, pid=456)], -9, "ended, signal 9", None),
    ([record(ENDED_AT - 1, cap="/user.slice")], -9,
     "ended: the computer ran out of memory. Its own limit wasn't the cause.", "group"),
    ([record(ENDED_AT - 1, cap=None)], -9,
     "ended: the computer ran out of memory. Its own limit wasn't the cause.", "machine"),
])
def test_the_waiter_words_for_the_journals_end(conn, tmp_path, monkeypatch,
                                               records, code, expected, cause):
    if code < 0 and sys.platform == "win32":
        monkeypatch.setattr(waiter, "ended_detail", lambda code: {"signal": -code, "status": None})
    begin_record(conn)
    monkeypatch.setattr(store, "now", lambda: stamp(ENDED_AT))
    detail = waiter.follow(conn, "r1", HARNESS_PID, status=lambda pid: code,
                           kills=Counted([1]), log=kill_log(tmp_path, "\n".join(records)))
    assert detail.get("memory_end") == cause
    assert (detail.get("cause") == jobcap.MEMORY) == (cause == "own")
    assert live.end_words(conn, store.get(conn, "r1")) == expected


@pytest.mark.parametrize(("can_read", "booted_at", "unit_line", "platform", "expected"), [
    (False, BEGAN - 1, "", "linux", "unread"),
    (True, BEGAN + 1, "", "linux", "unread"),
    (False, BEGAN - 1, "systemd[42]: systemd-oomd killed", "linux", "oomd"),
    (False, BEGAN - 1, "", "darwin", None),
])
def test_the_waiter_reads_the_unit_and_distinguishes_unread_from_absent(
        conn, tmp_path, monkeypatch, can_read, booted_at, unit_line, platform, expected):
    begin_record(conn)
    monkeypatch.setattr(store, "now", lambda: stamp(ENDED_AT))
    monkeypatch.setattr(waiter, "ended_detail", lambda code: {"signal": 9, "status": None})
    detail = waiter.follow(conn, "r1", HARNESS_PID, status=lambda pid: -9,
                           log=kill_log(tmp_path, can_read=can_read, booted_at=booted_at,
                                        unit_line=unit_line, platform=platform))
    assert detail.get("memory_end") == expected
    words = live.end_words(conn, store.get(conn, "r1"))
    assert words == {
        "unread": "ended, signal 9. The system's log can't be read here, "
                  "so Moxi can't say whether memory was the cause.",
        "oomd": "ended by the system because memory was short.",
        None: "ended, signal 9",
    }[expected]


@pytest.mark.parametrize(("unit_at", "read_at", "expected", "reads"), [
    pytest.param(ENDED_AT + 1, ENDED_AT + 0.9, "oomd", [0.0, 0.2],
                 id="oomd-stamp-after-end"),
    pytest.param(ENDED_AT + 5.001, ENDED_AT + 6, None, [0.0],
                 id="oomd-stamp-past-grace"),
])
def test_waiter_uses_oomd_records_within_the_grace(
        conn, tmp_path, monkeypatch, unit_at, read_at, expected, reads):
    begin_record(conn)
    monkeypatch.setattr(store, "now", lambda: stamp(ENDED_AT))
    monkeypatch.setattr(jobcap.time, "time", lambda: read_at)
    monkeypatch.setattr(waiter, "ended_detail", lambda code: {"signal": 9, "status": None})
    log = kill_log(tmp_path)
    kernel_journal = log.journal
    unit_reads = []

    def journal(*args):
        if "--user" not in args:
            return kernel_journal(*args)
        unit_reads.append(log.clock())
        until = next((float(arg.removeprefix("--until=@")) for arg in args
                      if arg.startswith("--until=@")), float("inf"))
        if unit_at <= min(until, read_at + log.clock()):
            return 0, f"{unit_at:.6f} host systemd[42]: systemd-oomd killed the scope"
        return 0, ""

    log.journal = journal
    detail = waiter.follow(conn, "r1", HARNESS_PID, status=lambda pid: -9, log=log)
    assert detail.get("memory_end") == expected
    assert unit_reads == reads


def test_the_waiter_waits_for_its_process_after_an_earlier_browser_kill(conn, tmp_path,
                                                                         monkeypatch):
    begin_record(conn)
    monkeypatch.setattr(store, "now", lambda: stamp(ENDED_AT))
    monkeypatch.setattr(jobcap.time, "time", lambda: ENDED_AT)
    monkeypatch.setattr(waiter, "ended_detail", lambda code: {"signal": 9, "status": None})
    browser = record(ENDED_AT - 2, task="chrome-headless", pid=456)
    child = record(ENDED_AT + 0.2, scope=SCOPE + "/child")
    wrong_scope = "\n".join((browser, child))
    late = "\n".join((wrong_scope, record(ENDED_AT + 1)))
    detail = waiter.follow(conn, "r1", HARNESS_PID, status=lambda pid: -9,
                           log=kill_log(tmp_path, browser, *[wrong_scope] * 4, late))
    assert detail["cause"] == jobcap.MEMORY


def test_the_waiter_stops_retrying_at_the_grace_deadline(conn, tmp_path, monkeypatch):
    begin_record(conn)
    monkeypatch.setattr(store, "now", lambda: stamp(ENDED_AT))
    monkeypatch.setattr(jobcap.time, "time", lambda: ENDED_AT + 4)
    monkeypatch.setattr(waiter, "ended_detail", lambda code: {"signal": 9, "status": None})
    log = kill_log(tmp_path)
    detail = waiter.follow(conn, "r1", HARNESS_PID, status=lambda pid: -9, log=log)
    assert "cause" not in detail
    assert log.clock() == 1


@pytest.mark.parametrize(("alive", "killed"), [(False, False), (False, True), (True, False)])
def test_show_reads_a_terminal_end_and_its_last_three_limit_kills(conn, tmp_path,
                                                                  monkeypatch, alive, killed):
    conn.execute("UPDATE launches SET target = 'terminal', harness = 'codex' WHERE request_id = 'r1'")
    begin_record(conn)
    monkeypatch.setattr(store, "now", lambda: stamp(ENDED_AT))
    monkeypatch.setattr(live, "alive", lambda row: alive)
    lines = [record(ENDED_AT - n, pid=n, task=f"browser-{n}") for n in (5, 4, 3, 2)]
    if killed:
        lines.append(record(ENDED_AT - 1))
    got = state.show("r1", conn=conn, turns=None, slots_api=None, cache=None,
                     log=kill_log(tmp_path, "\n".join(lines)))
    end = got.data["end"]
    assert (end is not None) == killed
    if killed:
        assert end.startswith("ended: it reached its memory limit")
        assert "launcher memory.session_max_mib" in end
    expected = ["codex", "browser-2", "browser-3"] if killed else [
        "browser-2", "browser-3", "browser-4"]
    assert [k["task"] for k in got.data["memory_kills"]] == expected
    assert all(f"memory limit: ended {k['task']} at {times.moment(k['at'], show_seconds=True)}"
               in got.lines for k in got.data["memory_kills"])


def test_an_end_with_no_kill_names_no_cause(conn, tmp_path):
    child = proc.spawn([sys.executable, "-c", "pass"], detached=True)
    detail = waiter.follow(conn, "r1", child, kills=Counted([0]))
    assert "cause" not in detail and "oom_kills" not in detail


@pytest.mark.parametrize(("cap", "named"), [
    ({"backend": "job", "max_mib": 256}, True),
    ({"backend": "job", "max_mib": None}, False),
    ({"backend": "scope", "max_mib": 256}, False),
    (None, False)])
def test_a_windows_job_its_memory_limit_ended_names_the_memory_cause(conn, cap, named):
    if cap is not None:
        store.add_values(conn, "r1", cap=cap)
    child = proc.spawn([sys.executable, "-c", "pass"], detached=True)

    def status(pid):
        # The child's end, read as the status a Windows job's memory limit gives it.
        return None if proc.status(pid) is None else jobcap.JOB_MEMORY_EXIT

    detail = waiter.follow(conn, "r1", child, status=status)
    assert detail["status"] == jobcap.JOB_MEMORY_EXIT
    assert (detail.get("cause") == "memory") is named


# -- the tick's reading of a scope ---------------------------------------------------------

def scope_dir(root: Path, *, anon: int, swap: int = 0, procs: str = "1\n") -> str:
    place = root / "user.slice" / "moxi.slice" / "moxi-jobs.slice" / "moxi-job-a.scope"
    place.mkdir(parents=True, exist_ok=True)
    mib = 1 << 20
    (place / "memory.stat").write_text(
        f"anon {anon * mib}\nfile {999 * mib}\nshmem 0\nkernel {mib}\n"
        f"slab_reclaimable {mib}\n")
    (place / "memory.swap.current").write_text(f"{swap * mib}\n")
    (place / "memory.events").write_text("oom 2\noom_kill 1\n")
    (place / "cgroup.procs").write_text(procs)
    return "/" + place.relative_to(root).as_posix()


def test_the_tick_keeps_a_scopes_highest_use_plus_swap(conn, tmp_path):
    root = tmp_path / "cg"
    cgroup = scope_dir(root, anon=100, swap=20)
    store.add_values(conn, "r1", cap={"backend": "scope", "cgroup": cgroup})
    row = store.get(conn, "r1")
    assert jobcap.keep_peak(conn, row, root=root) == 120
    scope_dir(root, anon=50)
    assert jobcap.keep_peak(conn, store.get(conn, "r1"), root=root) == 50
    assert jobcap.peak_of(store.get(conn, "r1")) == 120
    assert jobcap.oom_kills(cgroup, root=root) == 1
    assert jobcap.lives(cgroup, root=root) and not jobcap.lives("", root=root)


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="a cgroup is Linux's")
def test_the_kill_count_read_before_the_scope_went_is_kept(tmp_path):
    root = tmp_path / "cg"
    cgroup = scope_dir(root, anon=1)
    held = jobcap.Kills(cgroup, root=root)
    (root / cgroup.lstrip("/") / "memory.events").unlink()
    assert held.read() == 1
    held.close()


def test_off_linux_the_kill_count_opens_and_reads_nothing(tmp_path, monkeypatch):
    root = tmp_path / "cg"
    cgroup = scope_dir(root, anon=1)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.delattr(os, "pread", raising=False)
    held = jobcap.Kills(cgroup, root=root)
    held.wait(0)
    assert held.read() == 0
    held.close()


def test_a_lost_runs_scope_is_waited_for_until_the_reaper_ends_it(conn, tmp_path,
                                                                  monkeypatch):
    root = tmp_path / "cg"
    cgroup = scope_dir(root, anon=1)
    store.add_values(conn, "r1", cap={"backend": "scope", "unit": "moxi-job-a.scope",
                                      "cgroup": cgroup})
    reaped = []
    monkeypatch.setattr(jobcap, "CGROUP_ROOT", root)
    monkeypatch.setattr(proc, "reap", lambda: reaped.append(1))
    row = store.get(conn, "r1")
    assert jobcap.scope_left(row, root=root) == "moxi-job-a.scope" and reaped == [1]
    monkeypatch.setattr(proc, "reap", lambda: scope_dir(root, anon=1, procs=""))
    assert jobcap.scope_left(row, root=root) is None


# -- the queue's gate ----------------------------------------------------------------------

@pytest.fixture
def queue_on(monkeypatch):
    monkeypatch.setattr(queue, "_comms_installed", lambda comms: False)
    monkeypatch.setattr(tick, "_settings", lambda: {
        "queue.enabled": True, "queue.commands_max": 4,
        "queue.command_wall_clock_s": 14400})


def add_command(tmp_path: Path, job_id: str) -> None:
    work = tmp_path / job_id
    work.mkdir()
    queue.add(queue.Asked(command=True, argv=(sys.executable, "-c", "pass"), job_id=job_id,
                          cwd=str(work), caller_cwd=str(tmp_path)))


def job(job_id: str) -> queue_store.Job:
    conn = store.connect()
    try:
        return queue_store.find(conn, job_id)
    finally:
        conn.close()


def test_a_queue_jobs_end_shows_its_own_setting(tmp_path, queue_on, monkeypatch):
    add_command(tmp_path, "c1")
    monkeypatch.setattr(waiter, "ended_detail", lambda code: {"signal": 9, "status": None})
    log = kill_log(tmp_path, record(ENDED_AT - 1))

    def start(launch, argv, output):
        with monkeypatch.context() as patched:
            patched.setattr(store, "now", lambda: stamp(ENDED_AT))
            begin_record(launch.conn, launch.request_id, kind="job")
            waiter.follow(launch.conn, launch.request_id, HARNESS_PID,
                          status=lambda pid: -9, log=log)
        return HARNESS_PID

    monkeypatch.setattr(waiter, "start", start)
    tick.tick(room_api=None, teller=None)
    tick.tick(room_api=None, teller=None)
    end = job("c1").runs[-1]["end"]
    assert end["cause"] == jobcap.MEMORY
    assert end["words"] == ("ended: it reached its memory limit (5632 MiB and 2560 MiB of swap). "
                            "Change the limit: moxi config set launcher memory.job_max_mib N")


def test_the_gate_holds_a_launch_says_why_and_admits_it_once_there_is_room(
        tmp_path, queue_on, monkeypatch):
    add_command(tmp_path, "c1")
    asked = []
    room = {"ok": False}

    def admit(need_mib, **kwargs):
        asked.append((need_mib, kwargs.get("wait_s")))
        if room["ok"]:
            return memgate.Admission(admitted=True, reason="room",
                                     words="memory: 9000 - 0 - 0 >= 4096")
        return memgate.Admission(admitted=False, reason="memory",
                                 words="memory: 100 - 0 - 0 < 4096")

    monkeypatch.setattr(memgate, "admit", admit)
    done = tick.tick(room_api=None, teller=None)
    assert any("held by the memory gate (memory: 100 - 0 - 0 < 4096)" in line
               for line in done.lines)
    held = job("c1")
    assert held.state == "waiting"
    assert held.reason == "memory-gate memory: memory: 100 - 0 - 0 < 4096"
    assert asked == [(0, 0)]
    room["ok"] = True
    tick.tick(room_api=None, teller=None)
    assert job("c1").state in ("launching", "running", "done")


def test_a_launch_made_again_passes_the_gate_too(tmp_path, queue_on, monkeypatch):
    add_command(tmp_path, "c1")
    conn = store.connect()
    try:
        found = queue_store.find(conn, "c1")
        queue_store.update(conn, found.seq, state="launching", request_id="again-1",
                           runs=[{"n": 1, "request_id": "again-1", "entry": "command"}])
    finally:
        conn.close()
    monkeypatch.setattr(memgate, "admit", lambda need_mib, **kw: memgate.Admission(
        admitted=False, reason="pressure", words="memory: pressure 40 > 10"))
    done = tick.tick(room_api=None, teller=None)
    assert any("held by the memory gate" in line for line in done.lines)
    assert job("c1").state == "launching"
    conn = store.connect()
    try:
        assert store.get(conn, "again-1") is None
    finally:
        conn.close()


def running_command(job_id: str, argv: list[str], request_id: str, unit: str) -> None:
    """Make command job `job_id` a running one of `argv`, launched as `request_id` in the
    job scope `unit`."""
    conn = store.connect()
    try:
        found = queue_store.find(conn, job_id)
        store.insert(conn, request_id=request_id, by="ann", harness="command",
                     target="headless", cwd=found.cwd, values={}, argv=argv, env={},
                     posture="")
        store.add_values(conn, request_id, cap={"backend": "scope", "unit": unit})
        queue_store.update(conn, found.seq, state="running", request_id=request_id,
                           settings={**found.settings, "argv": argv},
                           runs=[{"n": 1, "request_id": request_id, "entry": "command"}])
    finally:
        conn.close()


def test_the_tick_names_its_running_short_commands_scopes_and_one_reader_a_pass(
        tmp_path, queue_on, monkeypatch):
    for job_id in ("f1", "m1", "p1", "c1", "c2"):
        add_command(tmp_path, job_id)
    running_command("f1", ["moxi", "rounds", "finish", "moxi/x", "B1"], "fin-1",
                    "moxi-job-f.scope")
    running_command("m1", ["moxi", "rounds", "merge-target", "moxi/x", "B2"], "mrg-1",
                    "moxi-job-m.scope")
    running_command("p1", ["env", "moxi", "rounds", "finish", "moxi/x", "B3"], "env-1",
                    "moxi-job-p.scope")
    monkeypatch.setattr(tick, "end_of", lambda conn, row: None)
    monkeypatch.setattr(tick.waiter, "start", lambda *a, **k: (_ for _ in ()).throw(
        OSError("not started here")))
    asked = []

    def admit(need_mib, **kw):
        asked.append((need_mib, kw.get("commands"), kw.get("expect_tags")))
        return memgate.Admission(admitted=False, reason="memory", words="held")

    monkeypatch.setattr(memgate, "admit", admit)
    tick.tick(room_api=None, teller=None)
    assert [need for need, _, _ in asked] == [0, 0]
    assert all(commands == {"moxi-job-f.scope": "finish",
                            "moxi-job-m.scope": "merge-target"}
               for _, commands, _ in asked)
    [first, second] = [reader for _, _, reader in asked]
    assert isinstance(first, jobcap.CheckPeaks) and second is first
    asked.clear()
    tick.tick(room_api=None, teller=None)
    assert asked[0][2] is not first


def test_a_short_commands_launch_hands_the_gate_no_scopes(tmp_path, queue_on,
                                                          monkeypatch):
    add_command(tmp_path, "f1")
    conn = store.connect()
    try:
        found = queue_store.find(conn, "f1")
        queue_store.update(conn, found.seq, settings={
            **found.settings, "argv": ["moxi", "rounds", "finish", "moxi/x", "B1"]})
    finally:
        conn.close()
    asked = []
    monkeypatch.setattr(memgate, "admit", lambda need_mib, **kw: asked.append(
        (need_mib, kw.get("commands"))) or memgate.Admission(
        admitted=False, reason="pressure", words="held"))
    tick.tick(room_api=None, teller=None)
    assert asked == [(None, None)]


def test_a_failed_launch_frees_the_gates_lock(tmp_path, queue_on, monkeypatch):
    add_command(tmp_path, "c1")
    freed = []
    monkeypatch.setattr(memgate, "admit", lambda need_mib, **kw: memgate.Admission(
        admitted=True, reason="room", words="ok", lease="l1"))
    monkeypatch.setattr(memgate, "release", lambda admission, **kw: freed.append(
        admission.lease))
    monkeypatch.setattr(tick.waiter, "start", lambda *a, **k: (_ for _ in ()).throw(
        OSError("no waiter")))
    tick.tick(room_api=None, teller=None)
    assert job("c1").state == "failed" and freed == ["l1"]


def test_a_lost_run_whose_scope_ended_with_its_waiter_says_so(tmp_path, queue_on,
                                                              monkeypatch):
    add_command(tmp_path, "c1")
    monkeypatch.setattr(tick, "end_of", lambda conn, row: {"lost": True})

    def start(launch, *args, **kwargs):
        store.add_values(launch.conn, launch.request_id,
                         cap={"backend": "scope", "unit": "moxi-job-a.scope"})
        store.set_state(launch.conn, launch.request_id, "started", leaving=("spawning",),
                        pid=os.getpid())
        return os.getpid()

    monkeypatch.setattr(tick.waiter, "start", start)
    tick.tick(room_api=None, teller=None)
    tick.tick(room_api=None, teller=None)
    ended = job("c1")
    # A lost command job is re-queued (test_requeue.py); its end still says why.
    assert (ended.state, ended.runs[-1]["end"]["outcome"]) == ("waiting", "lost")
    assert ended.runs[-1]["end"]["cause"] == jobcap.WAITER_GONE


@pytest.mark.parametrize("enabled", [True, False])
def test_every_tick_ends_the_scopes_whose_waiter_is_gone(tmp_path, monkeypatch, enabled):
    monkeypatch.setattr(tick, "_settings", lambda: {"queue.enabled": enabled})
    reaped = []
    monkeypatch.setattr(proc, "reap", lambda: reaped.append(1) or [
        proc.Reaped("moxi-job-a.scope", "41:99", 12)])
    done = tick.tick(room_api=None, teller=None)
    assert reaped == [1]
    assert "ended moxi-job-a.scope: its waiter 41:99 is gone" in done.lines


def test_a_reaper_that_fails_never_stops_the_tick(tmp_path, queue_on, monkeypatch):
    def reap():
        raise OSError("no user manager")

    monkeypatch.setattr(proc, "reap", reap)
    add_command(tmp_path, "c1")
    done = tick.tick(room_api=None, teller=None)
    assert "the reaper could not run: no user manager" in done.lines
    assert job("c1").state in ("launching", "running", "done")


@pytest.mark.parametrize("key", ["memory_cap.static_max_mib", "memory_gate.job_need_mib",
                                 "memory_gate.psi_some_avg60_max"])
def test_an_off_gate_admits_a_launch_whatever_figure_it_never_reads_is_bad(tmp_path,
                                                                           queue_on, key):
    config.set_value("moxi", key, -1, by="test")
    add_command(tmp_path, "c1")
    done = tick.tick(room_api=None, teller=None)
    assert not any("memory gate" in line for line in done.lines), done.lines
    assert job("c1").state in ("launching", "running", "done"), (done.lines, done.data)


@pytest.mark.parametrize("line", WRONG_TYPES)
def test_an_off_gate_launches_past_a_figure_of_the_wrong_type(tmp_path, queue_on, line):
    hand_written(line)
    add_command(tmp_path, "c1")
    done = tick.tick(room_api=None, teller=None)
    assert not any("memory gate" in said for said in done.lines), done.lines
    assert job("c1").state in ("launching", "running", "done")


def test_an_on_gate_holds_a_launch_on_a_bad_need_figure(tmp_path, queue_on):
    config.set_value("moxi", "memory_gate.job_need_mib", -1, by="test")
    config.set_value("moxi", "memory_gate.reserve_mib", 100, by="test")
    add_command(tmp_path, "c1")
    done = tick.tick(room_api=None, teller=None)
    held = job("c1")
    assert held.state == "waiting", done.lines
    assert held.reason.startswith("memory-gate unread")


@pytest.fixture
def fake_cgroups(tmp_path, monkeypatch):
    """jobcap's reads of a scope, the tick's included, from a cgroup tree under the
    test's own folder."""
    root = tmp_path / "cg"
    monkeypatch.setattr(jobcap, "lives", partial(jobcap.lives, root=root))
    monkeypatch.setattr(jobcap, "scope_left", partial(jobcap.scope_left, root=root))
    monkeypatch.setattr(jobcap, "keep_peak", partial(jobcap.keep_peak, root=root))
    return root


def test_a_tick_holds_a_lost_jobs_launch_while_its_scope_lives(tmp_path, queue_on,
                                                               fake_cgroups, monkeypatch):
    cgroup = scope_dir(fake_cgroups, anon=1)
    add_command(tmp_path, "c1")
    conn = store.connect()
    try:
        store.insert(conn, request_id="old-1", by="ann", harness="command",
                     target="headless", cwd=str(tmp_path), values={}, argv=["x"], env={},
                     posture="")
        store.add_values(conn, "old-1", cap={"backend": "scope", "unit": "moxi-job-a.scope",
                                             "cgroup": cgroup})
        found = queue_store.find(conn, "c1")
        queue_store.update(conn, found.seq, state="waiting", runs=[
            {"n": 1, "request_id": "old-1", "end": {"outcome": "lost"}}])
    finally:
        conn.close()
    done = tick.tick(room_api=None, teller=None)
    held = job("c1")
    assert (held.state, held.reason) == ("waiting", "scope-lives moxi-job-a.scope"), \
        done.lines
    monkeypatch.setattr(proc, "reap", lambda: scope_dir(fake_cgroups, anon=1, procs="")
                        and [])
    tick.tick(room_api=None, teller=None)
    assert job("c1").state in ("launching", "running", "done")


@pytest.mark.parametrize("shows", [True, False])
def test_a_tick_frees_the_gates_lock_once_the_started_scope_shows(
        tmp_path, queue_on, fake_cgroups, monkeypatch, shows):
    cgroup = scope_dir(fake_cgroups, anon=1, procs="1\n" if shows else "")
    add_command(tmp_path, "c1")
    freed = []
    monkeypatch.setattr(memgate, "admit", lambda need_mib, **kw: memgate.Admission(
        admitted=True, reason="room", words="ok", lease="l1"))
    monkeypatch.setattr(memgate, "release", lambda admission, **kw: freed.append(
        admission.lease))

    def start(launch, *args, **kwargs):
        store.add_values(launch.conn, launch.request_id,
                         cap={"backend": "scope", "unit": "moxi-job-a.scope",
                              "cgroup": cgroup})
        store.set_state(launch.conn, launch.request_id, "started", leaving=("spawning",),
                        pid=os.getpid())
        return os.getpid()

    monkeypatch.setattr(tick.waiter, "start", start)
    tick.tick(room_api=None, teller=None)
    assert job("c1").state in ("launching", "running")
    assert freed == (["l1"] if shows else [])


# -- the terminal ----------------------------------------------------------------------------

@pytest.fixture
def terminal_launch(conn, tmp_path, monkeypatch):
    execs = []
    monkeypatch.setattr(targets, "_wrapped", lambda composition: False)
    monkeypatch.setattr(targets, "_execve", lambda command, argv, env: execs.append(
        (command, argv)))
    launch = targets.Launch(conn=conn, request_id="r1",
                            composition=SimpleNamespace(first=None),
                            argv=("claude", "--x"), command="/bin/claude", env={},
                            cwd=str(tmp_path))
    here = os.getcwd()
    yield launch, execs
    os.chdir(here)


@pytest.mark.skipif(sys.platform == "win32", reason="the terminal execs on POSIX")
def test_a_terminal_launch_execs_into_its_scope_with_no_waiter(terminal_launch, machine,
                                                               monkeypatch):
    launch, execs = terminal_launch
    settings_are(monkeypatch, ON)
    monkeypatch.setattr(proc, "capped_argv", lambda plan, argv: [
        "systemd-run", f"--unit={plan.unit}", f"waiter={plan.cap.waiter}", "--", *argv])
    started = targets.Terminal().start(launch)
    assert started.state == "started"
    [(command, argv)] = execs
    assert argv == ["systemd-run", f"--unit={jobcap.unit_for('session', 'r1')}",
                    "waiter=False", "--", "/bin/claude", "--x"]
    assert command.endswith("systemd-run")
    cap = jobcap.cap_of(store.get(launch.conn, "r1"))
    assert cap["group"] == "sessions" and cap["cgroup"] == f"/scope/{cap['unit']}"
    assert cap["pid"] == started.pid and store.parse_time(cap["started_at"]).tzinfo is not None


@pytest.mark.skipif(sys.platform == "win32", reason="the terminal execs on POSIX")
def test_a_terminal_launch_with_the_figures_at_0_execs_as_before(terminal_launch, machine,
                                                                 monkeypatch):
    launch, execs = terminal_launch
    settings_are(monkeypatch, OFF)
    targets.Terminal().start(launch)
    assert execs == [("/bin/claude", ["claude", "--x"])]


def test_a_refused_terminal_launch_execs_nothing(terminal_launch, machine, monkeypatch):
    launch, execs = terminal_launch
    settings_are(monkeypatch, ON)
    machine.backend = None
    started = targets.Terminal().start(launch)
    assert (started.state, started.reason) == ("failed", targets.SPAWN_FAILED)
    assert execs == []
