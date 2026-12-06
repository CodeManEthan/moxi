"""Job scopes for the launcher's launches: a queued run's and a session's figures and
group, the start as before with the figures at 0, the refusals (a failed cap, no cap
under `memory_cap.required`, no job-scope backend, no MemoryMax under `required`), the
end by the cap, each job's recorded peak, and the queue's memory gate and its wait for a
lost run's scope."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import memgate, proc

from moxi_launcher import jobcap, queue, queue_store, store, targets, tick, waiter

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
    if sys.platform.startswith("linux"):
        assert cap["cgroup"].startswith("/")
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


class Counted:
    """A stand-in for `jobcap.Kills`: each wait reads the next count."""

    def __init__(self, counts):
        self.counts, self.seen = list(counts), 0

    def read(self):
        return self.seen

    def wait(self, timeout_s):
        if self.counts:
            self.seen = self.counts.pop(0)


@pytest.mark.skipif(sys.platform == "win32", reason="a signal ends the process")
def test_an_end_by_the_cap_names_the_memory_cause(conn, tmp_path):
    child = proc.spawn([sys.executable, "-c", "import os, signal; "
                        "os.kill(os.getpid(), signal.SIGKILL)"], detached=True)
    detail = waiter.follow(conn, "r1", child, kills=Counted([0, 1]))
    assert (detail["signal"], detail["cause"], detail["oom_kills"]) == (9, "memory", 1)


def test_an_end_with_no_kill_names_no_cause(conn, tmp_path):
    child = proc.spawn([sys.executable, "-c", "pass"], detached=True)
    detail = waiter.follow(conn, "r1", child, kills=Counted([0]))
    assert "cause" not in detail and "oom_kills" not in detail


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
    held = jobcap.Kills(cgroup, root=root)
    (root / cgroup.lstrip("/") / "memory.events").unlink()
    assert held.read() == 1
    held.close()
    assert jobcap.lives(cgroup, root=root) and not jobcap.lives("", root=root)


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
    assert ended.state == "failed"
    assert ended.runs[-1]["end"]["cause"] == jobcap.WAITER_GONE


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
    assert jobcap.cap_of(store.get(launch.conn, "r1"))["group"] == "sessions"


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
