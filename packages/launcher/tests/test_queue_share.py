"""The run queue shares each lane's places between projects: a job counts as its round's
project, else as its folder's registered project, else as the one group of the rest; the
walk is merged project by project, the fewest running first and a tie to the project
that has waited longest; a job passes a lane over (`share`) for another project with
fewer jobs running there, and is walked again once so no place stays empty; a level that
runs alone goes ahead of every project; and with one project the picks are the ones the
walk's own order gives."""

from __future__ import annotations

import os
import sys
import uuid
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import modules

from moxi_launcher import (levels_read, presets, queue, queue_store, round_step, share, store,
                           targets, tick)
from test_queue_levels import LevelRounds, at_level
from test_tick import RULE, Launcher, Usage

T0 = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
#: projects' `for_paths` as the share finds it installed.
INSTALLED_FOR_PATHS = share.installed_for_paths
REAL_AVAILABLE, REAL_LOAD = modules.available, modules.load
#: The folder each test's jobs work in (`work/<project>/<job id>`) and the brief they read.
WORK: dict[str, object] = {}


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    monkeypatch.setattr(queue, "_comms_installed", lambda comms: False)
    monkeypatch.setattr(tick, "_settings", lambda: {"queue.enabled": True,
                                                    "queue.commands_max": 2})
    monkeypatch.setattr(tick, "claude_stable_prefix_supported", lambda: True)


def project_of_path(root: Path, path: str) -> str | None:
    """The project a folder is in: the first part under `root`, none under `loose`."""
    try:
        parts = Path(os.path.realpath(path)).relative_to(os.path.realpath(root)).parts
    except ValueError:
        return None
    return parts[0] if parts and parts[0] != "loose" else None


@pytest.fixture(autouse=True)
def work(tmp_path, monkeypatch):
    """Each job's folder under `work/<project>`, projects' `for_paths` mapping each to
    its project, and one entry in rotation with two places."""
    root = tmp_path / "work"
    root.mkdir()
    brief = tmp_path / "make.md"
    brief.write_text("Do it.\n")
    calls: list[list[str]] = []

    def for_paths(paths):
        paths = list(paths)
        calls.append(paths)
        return {path: project_of_path(root, path) for path in paths}

    monkeypatch.setattr(share, "installed_for_paths", lambda: for_paths)
    WORK.update(root=root, brief=brief, calls=calls)
    write_entries(("a1", 2, None))
    yield root
    WORK.clear()


def write_entries(*entries: tuple[str, int, list[str] | None]) -> None:
    """Rotation entries as (name, max_running, accepts), each Claude with a rule."""
    text = ""
    for name, most, accepts in entries:
        text += f"\n[rotation.{name}]\nharness = \"claude\"\nmax_running = {most}\n"
        if accepts is not None:
            text += "accepts = [" + ", ".join(f"\"{one}\"" for one in accepts) + "]\n"
        text += RULE.format(name=name)
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text)


def make(job_id: str, project: str = "alpha", *, work: str = "build",
         tie: str | None = None, urgent: bool = False, level: str | None = None,
         command: bool = False, after: tuple[str, ...] = (),
         state: str | None = None) -> queue_store.Job:
    """A job added as `queue add` adds one, in `work/<project>/<job id>`; tied to a
    build of round `tie`, given `level`, or set to `state` by hand after."""
    work_dir = WORK["root"] / project / job_id
    work_dir.mkdir(parents=True, exist_ok=True)
    if command:
        said = queue.add(queue.Asked(command=True, argv=(sys.executable, "-c", "pass"),
                                     job_id=job_id, cwd=str(work_dir),
                                     caller_cwd=str(work_dir), after=after))
    else:
        said = queue.add(queue.Asked(brief_file=str(WORK["brief"]), job_id=job_id,
                                     cwd=str(work_dir), caller_cwd=str(work_dir),
                                     harness="claude", work=work,
                                     one_per=queue.ONE_PER[1], urgent=urgent,
                                     after=after), rounds=None)
    settings = dict(said.data["job"]["settings"])
    if tie is not None:
        settings[round_step.ROUND_STEP] = {"round": tie, "stage": "B1", "step": "build",
                                           "role": "builder"}
    if level is not None:
        settings[levels_read.LEVEL] = level
    conn = store.connect()
    try:
        job = queue_store.find(conn, job_id)
        changes = {"settings": settings} if settings != job.settings else {}
        if state is not None:
            changes["state"] = state
        return queue_store.update(conn, job.seq, **changes) if changes else job
    finally:
        conn.close()


def find(job_id: str) -> queue_store.Job:
    conn = store.connect()
    try:
        return queue_store.find(conn, job_id)
    finally:
        conn.close()


def run_tick(rounds=None, *, launcher=None):
    return tick.tick(room_api=Usage(), teller=None, launch=launcher or Launcher(),
                     rounds_api=rounds, check_api=None)


def started() -> set[str]:
    conn = store.connect()
    try:
        return {job.job_id for job in queue_store.jobs(conn, ("launching", "running"))}
    finally:
        conn.close()


def listed() -> list[str]:
    return [row["job_id"] for row in tick.listing().data["waiting"]]


def end_run(job_id: str) -> None:
    """End `job_id`'s run as its waiter would, so the next tick settles it."""
    from test_tick import end_row

    end_row(find(job_id).request_id)


@pytest.fixture
def passes(monkeypatch) -> list[tuple[str, str | None]]:
    """Every answer the pass-over gives, by job."""
    seen: list[tuple[str, str | None]] = []
    real = share.Share.passes

    def spy(self, job, lane):
        said = real(self, job, lane)
        seen.append((job.job_id, said))
        return said

    monkeypatch.setattr(share.Share, "passes", spy)
    return seen


def start_command(self, job, *, request_id=None):
    """The tick's command start, with a launch row that reads as running and no
    process."""
    request_id = request_id or str(uuid.uuid4())
    conn = store.connect()
    try:
        store.insert(conn, request_id=request_id, by="queue", harness="command",
                     target="headless", cwd=job.cwd, values={}, argv=["x"], env={},
                     posture="go", session_id=None)
        targets._on_started(conn, request_id, os.getpid())
    finally:
        conn.close()
    return queue_store.update(self.conn, job.seq, expect=queue_store.PICKABLE,
                              state="running", request_id=request_id,
                              runs=[{"n": 1, "request_id": request_id}])


# -- pure: a job's project, the merged order -----------------------------------------------


def row(seq: int, *, created: datetime = T0, state: str = "waiting",
        runs: tuple = (), settings: dict | None = None, place: str | None = None,
        cwd: str = "/work/x", entry: str | None = None) -> queue_store.Job:
    stamp = store.stamp(created)
    return queue_store.Job(
        seq=seq, job_id=f"j{seq}", created_at=stamp, actor="t", work="build",
        harness="claude", chain=f"j{seq}", notify=None, cwd=cwd, state=state,
        reason=None, brief="", settings=dict(settings or {}), runs=list(runs),
        entry=entry, request_id=None, place=place, updated_at=stamp, ended_at=None)


def ended_run(at: datetime) -> dict:
    return {"n": 1, "request_id": "r", "end": {"outcome": "done", "at": store.stamp(at)}}


def by(projects: dict[int, str], running: dict[str, int] | None = None) -> share.Projects:
    return share.Projects(of=projects, running=running or {})


def seqs(found) -> list[int]:
    return [job.seq for job in found]


def test_a_job_in_a_round_counts_as_its_rounds_project_wherever_it_runs(work):
    tied = row(1, settings={round_step.ROUND_STEP: {"round": "alpha/r1", "stage": "B1"}},
               cwd=str(work / "beta" / "x"))
    whole = row(2, settings={round_step.ROUND_STEP: {"round": "solo", "stage": "B1"}})
    own = row(3, cwd=str(work / "beta" / "y"))
    placed = row(4, cwd=str(work / "beta" / "z"), place=str(work / "gamma" / "z"),
                 state="running", entry="a1")
    loose = row(5, cwd=str(work / "loose" / "q"))
    nowhere = row(6, cwd="")
    base = row(7, settings={"base": {"id": 1, "entry": "a1"}}, state="running", entry="a1")
    found = share.read([tied, whole, own, placed, loose, nowhere, base])
    assert found.of == {1: "alpha", 2: "solo", 3: "beta", 4: "gamma",
                        5: share.NO_PROJECT, 6: share.NO_PROJECT}
    assert found.running == {"gamma": 1}
    # One call for every folder of a job outside a round, each once.
    assert WORK["calls"] == [sorted({str(work / "beta" / "y"), str(work / "gamma" / "z"),
                                     str(work / "loose" / "q")})]


@pytest.mark.parametrize("how", ["missing", "older-interface", "no-call", "raises",
                                 "not-a-mapping"])
def test_a_projects_read_that_fails_counts_every_job_outside_a_round_as_one_group(
        work, monkeypatch, how):
    monkeypatch.setattr(share, "installed_for_paths", INSTALLED_FOR_PATHS)

    def raising(paths):
        raise RuntimeError("projects is busy")

    found = {
        "missing": (False, None),
        "older-interface": (True, SimpleNamespace(ok=False, api=None, state="broken")),
        "no-call": (True, SimpleNamespace(ok=True, api=SimpleNamespace(), state="ok")),
        "raises": (True, SimpleNamespace(ok=True, api=SimpleNamespace(for_paths=raising),
                                         state="ok")),
        "not-a-mapping": (True, SimpleNamespace(
            ok=True, api=SimpleNamespace(for_paths=lambda paths: ["x"]), state="ok")),
    }[how]
    asked: list[tuple] = []

    def load(name, *, interface=None):
        if name != "projects" or interface != share.PATHS_INTERFACE:
            return REAL_LOAD(name, interface=interface)
        asked.append((name, interface))
        return found[1]

    monkeypatch.setattr(modules, "available", lambda name: (
        found[0] if name == "projects" else REAL_AVAILABLE(name)))
    monkeypatch.setattr(modules, "load", load)
    tied = row(1, settings={round_step.ROUND_STEP: {"round": "alpha/r1", "stage": "B1"}})
    jobs = [tied, row(2, cwd=str(work / "alpha" / "a")), row(3, cwd=str(work / "beta" / "b"))]
    assert share.read(jobs).of == {1: "alpha", 2: share.NO_PROJECT, 3: share.NO_PROJECT}
    assert asked == ([] if how == "missing" else [("projects", share.PATHS_INTERFACE)])
    # The queue goes on: a tick picks, and the list and add answer.
    make("one", "alpha")
    make("two", "beta")
    run_tick()
    assert started() == {"one", "two"}
    said = queue.add(queue.Asked(brief_file=str(WORK["brief"]), job_id="three",
                                 cwd=str(work), caller_cwd=str(work)), rounds=None)
    assert said.data["ahead"] == 0
    rows = tick.listing().data["waiting"]
    assert [(r["job_id"], r["position"], r["project"]) for r in rows] == [
        ("three", 1, share.NO_PROJECT)]


def test_the_merged_order_takes_projects_by_turns_the_fewest_running_first():
    jobs = [row(n, created=T0 + timedelta(minutes=n)) for n in range(1, 7)]
    projects = by({1: "a", 2: "a", 3: "a", 4: "b", 5: "b", 6: "c"})
    assert seqs(queue_store.shared_order(jobs, None, projects)) == [1, 4, 6, 2, 5, 3]
    running = by(projects.of, {"a": 2, "b": 1})
    assert seqs(queue_store.shared_order(jobs, None, running)) == [6, 4, 1, 5, 2, 3]
    assert queue_store.positions(jobs, None, running) == {6: 1, 4: 2, 1: 3, 5: 4, 2: 5,
                                                          3: 6}


def test_a_tie_goes_to_the_project_that_has_waited_longest():
    early, late = row(1, created=T0 + timedelta(hours=1)), row(2, created=T0)
    assert seqs(queue_store.shared_order([early, late], None, by({1: "a", 2: "b"}))) \
        == [2, 1]
    # A continuation waits from its last run's end, not from its add.
    cont = row(3, created=T0 - timedelta(days=1), state="continuing",
               runs=(ended_run(T0 + timedelta(hours=2)),))
    plain = row(4, created=T0 + timedelta(hours=1))
    assert seqs(queue_store.shared_order([cont, plain], None, by({3: "a", 4: "b"}))) \
        == [4, 3]
    cont_early = row(3, created=T0 - timedelta(days=1), state="continuing",
                     runs=(ended_run(T0),))
    assert seqs(queue_store.shared_order([cont_early, plain], None,
                                         by({3: "a", 4: "b"}))) == [3, 4]
    # So does a job waiting again after a run.
    again = row(5, created=T0 - timedelta(days=1), runs=(ended_run(T0 + timedelta(hours=3)),))
    assert queue_store.waiting_since(again) == T0 + timedelta(hours=3)
    assert queue_store.waiting_since(plain) == T0 + timedelta(hours=1)
    assert seqs(queue_store.shared_order([again, plain], None, by({5: "a", 4: "b"}))) \
        == [4, 5]


def test_a_job_at_a_level_that_runs_alone_goes_ahead_of_every_project():
    jobs = [row(1), row(2), row(3), row(4)]
    levels = {4: levels_read.Placed(level="critical", order=-2, is_plain=False,
                                    alone=True)}
    projects = by({1: "a", 2: "a", 3: "b", 4: "b"}, {"b": 5})
    assert seqs(queue_store.shared_order(jobs, levels, projects)) == [4, 1, 2, 3]


@pytest.mark.parametrize("mark", ["urgent", "first", "priority", "low"])
def test_urgent_first_and_other_levels_go_ahead_inside_their_own_project_only(mark):
    settings = ({queue_store.URGENT: True} if mark == "urgent" else
                {queue_store.FIRST_RANK: 0} if mark == "first" else {})
    levels = ({4: levels_read.Placed(level="priority", order=-1, is_plain=False)}
              if mark == "priority" else
              {1: levels_read.Placed(level="low", order=1, is_plain=False),
               2: levels_read.Placed(level="low", order=1, is_plain=False)}
              if mark == "low" else {})
    jobs = [row(1), row(2), row(3), row(4, settings=settings)]
    projects = by({1: "a", 2: "a", 3: "b", 4: "b"}, {"b": 1})
    order = seqs(queue_store.shared_order(jobs, levels, projects))
    if mark == "low":
        # A Low job of the project with fewer running goes before another's Normal one.
        assert order == [1, 2, 3, 4]
    else:
        # Ahead of its own project's job, not of the other project's.
        assert order == [1, 2, 4, 3]


def test_held_parked_and_base_jobs_take_no_turn_and_keep_their_places():
    held = row(2, state="held", settings={"held_from": "waiting"})
    jobs = [row(1), held, row(3), row(4), row(5, settings={"base": {"id": 1}})]
    parked = {3: levels_read.Placed(level="parked", parked=True)}
    projects = by({1: "a", 2: "a", 3: "a", 4: "b"})
    assert seqs(queue_store.shared_order(jobs, parked, projects)) == [1, 4, 2, 3, 5]
    assert queue_store.positions([job for job in jobs if job.seq != 2], parked,
                                 projects) == {1: 1, 4: 2, 5: 3}


def test_with_one_project_the_merged_order_is_the_walks_own():
    jobs = [row(n, created=T0 + timedelta(minutes=n % 3),
                state="continuing" if n % 4 == 0 else "waiting",
                settings={queue_store.URGENT: True} if n % 3 == 0 else
                {queue_store.FIRST_RANK: n} if n % 5 == 0 else {})
            for n in range(1, 25)]
    jobs.append(row(30, state="held", settings={"held_from": "waiting"}))
    levels = {7: levels_read.Placed(level="critical", order=-2, is_plain=False,
                                    alone=True),
              8: levels_read.Placed(level="low", order=1, is_plain=False),
              9: levels_read.Placed(level="parked", parked=True)}
    for projects in (by({job.seq: "a" for job in jobs}, {"a": 3}),
                     by({job.seq: share.NO_PROJECT for job in jobs})):
        assert queue_store.shared_order(jobs, levels, projects) == sorted(
            jobs, key=lambda job: queue_store.walk_key(job, levels))
        assert queue_store.positions(jobs, levels, projects) \
            == queue_store.positions(jobs, levels)


# -- the pass-over, on fakes ---------------------------------------------------------------


def entry(name: str, accepts: tuple[str, ...] | None = None) -> SimpleNamespace:
    return SimpleNamespace(name=name, harness="claude",
                           takes=lambda work: accepts is None or work in accepts)


def test_a_fork_base_counts_for_no_project_and_is_no_contender(work):
    alpha = row(1, cwd=str(work / "alpha" / "a"), state="running", entry="a1")
    base_running = row(2, settings={"base": {"id": 1, "entry": "a1"}}, state="running",
                       entry="a1", cwd=str(work / "beta" / "base"))
    next_alpha = row(3, cwd=str(work / "alpha" / "b"))
    base_waiting = row(4, settings={"base": {"id": 2, "entry": "a1"}},
                       cwd=str(work / "beta" / "base2"))
    sharing = share.Share([alpha, base_running, next_alpha, base_waiting], levels={},
                          is_held=lambda job: False)
    assert sharing.on_lane == {"a1": {"alpha": 1}}
    assert sharing.project(base_waiting) is None
    list(sharing.walk([next_alpha, base_waiting]))
    # The base waits for a1 but contends for nothing: alpha's job is not passed over.
    assert sharing.passes(next_alpha, entry("a1")) is None
    beta = row(5, cwd=str(work / "beta" / "c"))
    sharing = share.Share([alpha, base_running, next_alpha, base_waiting, beta], levels={},
                          is_held=lambda job: False)
    list(sharing.walk([next_alpha, base_waiting, beta]))
    assert sharing.passes(next_alpha, entry("a1")) == "share a1"
    assert sharing.passes(beta, entry("a1")) is None


def test_the_pass_over_names_the_lane_and_leaves_out_who_cant_contend(work):
    alpha_running = row(1, cwd=str(work / "alpha" / "r"), state="running", entry="a1")
    alpha = row(2, cwd=str(work / "alpha" / "a"))
    beta = row(3, cwd=str(work / "beta" / "b"))
    held = {3: False}
    sharing = share.Share([alpha_running, alpha, beta], levels={},
                          is_held=lambda job: held[job.seq])
    list(sharing.walk([alpha, beta]))
    assert sharing.passes(alpha, entry("a1")) == "share a1"
    # An entry that doesn't take the beta job's work has no contender.
    assert sharing.passes(alpha, entry("a1", ("check",))) is None
    # Nor is the command lane passed over, where alpha runs nothing.
    assert sharing.passes(alpha, None) is None
    # The walk found the beta job unable to start on a1: it no longer contends there.
    sharing.walked(beta, ["row-refused a1: model"])
    assert sharing.passes(alpha, entry("a1")) is None
    # A held job doesn't contend.
    sharing = share.Share([alpha_running, alpha, beta], levels={},
                          is_held=lambda job: True)
    list(sharing.walk([alpha, beta]))
    assert sharing.passes(alpha, entry("a1")) is None


def test_a_job_passed_over_for_one_that_was_itself_passed_over_takes_the_place_left(work):
    running = [row(n, cwd=str(work / project / f"run-{n}"), state="running", entry=lane)
               for n, (project, lane) in enumerate(
                   [("alpha", "a1")] * 2 + [("beta", "a1")] + [("beta", "b1")] * 3
                   + [("gamma", "b1")] * 5, start=1)]
    alpha, beta, gamma = (row(n, cwd=str(work / project / "next"))
                          for n, project in ((21, "alpha"), (22, "beta"), (23, "gamma")))
    sharing = share.Share([*running, alpha, beta, gamma], levels={},
                          is_held=lambda job: False)
    lane, said, waits = entry("a1"), [], []
    for job in sharing.walk([alpha, beta, gamma]):
        why = sharing.passes(job, lane)
        said.append((job.job_id, why))
        if sharing.walked(job, [why] if why else [], lane=lane, to_start=not why):
            continue
        if why:
            waits.append(job.job_id)
        elif job is not gamma:  # the memory gate holds gamma's job
            sharing.note_started(replace(job, state="running"), lane)
    # Beta's job waits for gamma's, which can't start; alpha's waits for beta's.
    assert said[:3] == [("j21", "share a1"), ("j22", "share a1"), ("j23", None)]
    assert sharing.started == {alpha.seq, beta.seq}
    assert waits == []


def test_a_wait_for_the_share_is_written_once_in_the_last_pass(work):
    alpha_running = row(1, cwd=str(work / "alpha" / "r"), state="running", entry="a1")
    alpha = row(2, cwd=str(work / "alpha" / "a"))
    beta = row(3, cwd=str(work / "beta" / "b"))
    sharing = share.Share([alpha_running, alpha, beta], levels={},
                          is_held=lambda job: False)
    written = []
    for job in sharing.walk([alpha, beta]):
        # Beta's job waits for a time of its own, which says nothing of the entry.
        why = sharing.passes(job, entry("a1")) or "after j9"
        if not sharing.walked(job, [why, "full b1"], lane=entry("a1")):
            written.append(job.job_id)
    assert written == ["j3", "j2"]


def test_the_reasons_a_job_cant_start_on_an_entry_name_it():
    assert share.refused_on(["full a1", "no-room b1: 5h at 93%", "row-refused c1: model",
                             f"{round_step.NO_TIER_MODEL} d1", "backoff e1 until x",
                             "share f1", "harness-not-in-rotation codex"]) \
        == {"a1", "b1", "c1", "d1", "e1"}


# -- the tick ------------------------------------------------------------------------------


def test_two_projects_take_one_place_each_and_a_third_project_goes_before_either_second(
        work, capsys):
    for n in (1, 2, 3):
        make(f"a-{n}", "alpha")
    for n in (1, 2, 3):
        make(f"b-{n}", "beta")
    assert listed() == ["a-1", "b-1", "a-2", "b-2", "a-3", "b-3"]
    run_tick()
    assert started() == {"a-1", "b-1"}
    assert listed() == ["a-2", "b-2", "a-3", "b-3"]
    assert find("a-2").reason == "full a1"
    (work / "gamma").mkdir()
    said = queue.add(queue.Asked(brief_file=str(WORK["brief"]), job_id="c-1",
                                 cwd=str(work / "gamma"), caller_cwd=str(work),
                                 harness="claude"), rounds=None)
    assert said.data["ahead"] == 0
    assert listed() == ["c-1", "a-2", "b-2", "a-3", "b-3"]
    write_entries(("a1", 3, None))
    run_tick()
    assert started() == {"a-1", "b-1", "c-1"}
    assert listed() == ["a-2", "b-2", "a-3", "b-3"]
    rows = tick.listing().data["waiting"]
    assert [(r["job_id"], r["position"], r["project"]) for r in rows] == [
        ("a-2", 1, "alpha"), ("b-2", 2, "beta"), ("a-3", 3, "alpha"), ("b-3", 4, "beta")]
    lines = tick.listing().lines
    waiting = lines[lines.index("waiting:") + 1:lines.index("ended:")]
    assert waiting[0] == ("  a-2  waiting, position 1 of 4, work build, harness claude, "
                          "project alpha: full a1")
    assert all(line.split(", project ")[1].split(":")[0] in ("alpha", "beta")
               for line in waiting)


def test_a_place_freed_by_a_projects_end_goes_by_the_tie_to_who_waited_longest(work):
    make("a-1", "alpha")
    make("b-1", "beta")
    make("a-2", "alpha")
    make("b-2", "beta")
    run_tick()
    assert started() == {"a-1", "b-1"}
    make("c-1", "gamma")
    end_run("a-1")
    run_tick()
    # alpha is back at none running: its next job waited longer than gamma's.
    assert find("a-1").state == "done"
    assert started() == {"b-1", "a-2"}
    assert listed() == ["c-1", "b-2"]


def test_a_job_passes_an_entry_over_for_a_project_with_fewer_running_there(work, passes):
    write_entries(("a1", 2, ["build"]), ("c1", 2, ["check"]))
    make("a-1", "alpha")
    make("b-1", "beta", work="check")
    make("b-2", "beta", work="check")
    run_tick()
    assert started() == {"a-1", "b-1", "b-2"}
    # alpha runs one, beta two: alpha's job is walked first, and passes a1 over.
    make("a-2", "alpha")
    make("b-3", "beta")
    assert listed() == ["a-2", "b-3"]
    passes.clear()
    run_tick()
    assert ("a-2", "share a1") in passes
    assert "b-3" in started() and "a-2" not in started()
    assert find("a-2").reason == "full a1"


@pytest.mark.parametrize("why", ["row", "tier", "memory-gate"])
def test_the_second_pass_gives_the_place_away_when_the_contender_cant_use_it(
        work, monkeypatch, passes, why):
    write_entries(("a1", 2, ["build"]), ("c1", 2, ["check"]))
    make("a-1", "alpha")
    make("b-1", "beta", work="check")
    make("b-2", "beta", work="check")
    run_tick()
    make("a-2", "alpha")
    make("b-3", "beta")
    if why == "row":
        real_row = tick.row_refused
        monkeypatch.setattr(tick, "row_refused", lambda job, item, found: (
            "model" if job.job_id == "b-3" else real_row(job, item, found)))
    elif why == "tier":
        real_tier = tick.tier_refused
        monkeypatch.setattr(tick, "tier_refused", lambda job, item: (
            job.job_id == "b-3" or real_tier(job, item)))
    else:
        real_admit = tick._Tick._admit

        def admit(self, job):
            if job.job_id != "b-3":
                return real_admit(self, job)
            reasons = [f"{tick.MEMORY_GATE} held: no memory"]
            self.gate_held = (self._waits(job, reasons), reasons)
            return None

        monkeypatch.setattr(tick._Tick, "_admit", admit)
    passes.clear()
    run_tick()
    assert ("a-2", "share a1") in passes
    assert "a-2" in started() and "b-3" not in started()
    reason = find("b-3").reason
    assert reason.startswith({"row": "row-refused a1: model",
                              "tier": f"{round_step.NO_TIER_MODEL} a1",
                              "memory-gate": tick.MEMORY_GATE}[why])


@pytest.mark.parametrize("how", ["after", "by-hand", "other-work"])
def test_a_held_job_and_one_whose_work_the_entry_doesnt_take_are_no_contenders(
        work, passes, how):
    write_entries(("a1", 2, ["build"]), ("c1", 2, ["check"]))
    make("a-1", "alpha")
    make("b-1", "beta", work="check")
    make("b-2", "beta", work="check")
    run_tick()
    make("a-2", "alpha")
    if how == "after":
        make("b-3", "beta", after=("a-1",))
    elif how == "by-hand":
        make("b-3", "beta", state="held")
    else:
        make("b-3", "beta", work="check")
    passes.clear()
    run_tick()
    assert "a-2" in started() and "b-3" not in started()
    assert ("a-2", "share a1") not in passes


def test_the_command_lane_is_shared_too(work, monkeypatch, passes):
    monkeypatch.setattr(tick._Tick, "_start_command", start_command)
    write_entries(("a1", 2, None))
    make("cmd-a1", "alpha", command=True)
    make("b-1", "beta")
    make("b-2", "beta")
    run_tick()
    assert started() == {"cmd-a1", "b-1", "b-2"}
    # alpha runs one, beta two: alpha's command is walked first, and passes the lane over.
    make("cmd-a2", "alpha", command=True)
    make("cmd-b1", "beta", command=True)
    assert listed() == ["cmd-a2", "cmd-b1"]
    passes.clear()
    run_tick()
    assert ("cmd-a2", "share commands") in passes
    assert "cmd-b1" in started() and "cmd-a2" not in started()
    assert find("cmd-a2").reason == "commands-full"


def test_a_command_the_lane_passes_over_takes_it_when_the_contender_is_held(
        work, monkeypatch, passes):
    monkeypatch.setattr(tick._Tick, "_start_command", start_command)
    make("cmd-a1", "alpha", command=True)
    make("b-1", "beta")
    make("b-2", "beta")
    run_tick()
    make("cmd-a2", "alpha", command=True)
    make("cmd-b1", "beta", command=True)
    real_admit = tick._Tick._admit

    def admit(self, job):
        if job.job_id != "cmd-b1":
            return real_admit(self, job)
        reasons = [f"{tick.MEMORY_GATE} held: no memory"]
        self.gate_held = (self._waits(job, reasons), reasons)
        return None

    monkeypatch.setattr(tick._Tick, "_admit", admit)
    passes.clear()
    run_tick()
    assert ("cmd-a2", "share commands") in passes
    assert "cmd-a2" in started() and "cmd-b1" not in started()


@pytest.fixture
def rounds(monkeypatch, tmp_path):
    step_dir = tmp_path / "worktree"
    step_dir.mkdir()
    found = LevelRounds(step_dir)
    monkeypatch.setattr(round_step, "rounds_api", lambda: found)
    return found


@pytest.mark.parametrize("level", ["critical", "priority"])
def test_only_a_level_that_runs_alone_takes_a_place_ahead_of_another_project(
        work, rounds, passes, level):
    make("a-1", "alpha")
    run_tick(rounds)
    assert started() == {"a-1"}
    make("b-1", "beta")
    make("a-hot", "beta", tie="alpha/r1")
    rounds.answers[("alpha/r1", "B1")] = at_level(level)
    if level == "critical":
        assert listed() == ["a-hot", "b-1"]
    else:
        assert listed() == ["b-1", "a-hot"]
    run_tick(rounds)
    if level == "critical":
        # The tied job counts as alpha's, wherever it runs, and is never passed over.
        assert "a-hot" in started() and "b-1" not in started()
        assert ("a-hot", "share a1") not in passes
    else:
        assert "b-1" in started() and "a-hot" not in started()


def test_a_job_s_own_level_that_runs_alone_goes_ahead_of_every_project(work, rounds):
    make("a-1", "alpha")
    run_tick(rounds)
    make("b-1", "beta")
    make("a-own", "alpha", level="critical")
    assert listed() == ["a-own", "b-1"]
    run_tick(rounds)
    assert "a-own" in started() and "b-1" not in started()


def test_an_urgent_job_or_one_put_first_goes_ahead_inside_its_project_only(work):
    make("a-1", "alpha")
    run_tick()
    make("b-1", "beta")
    make("a-urgent", "alpha", urgent=True)
    make("a-first", "alpha")
    make("a-plain", "alpha")
    said = queue.move_first(["a-first"])
    # Behind the urgent job, ahead of the plain one, and behind beta's job.
    assert said.data["jobs"][0]["position"] == 3
    assert listed() == ["b-1", "a-urgent", "a-first", "a-plain"]
    run_tick()
    assert "b-1" in started() and "a-urgent" not in started()


def test_show_replace_and_add_count_the_list_s_order(work):
    make("a-1", "alpha")
    run_tick()
    make("a-2", "alpha")
    make("a-3", "alpha")
    for name in ("beta", "gamma"):
        (work / name).mkdir()
    said = queue.add(queue.Asked(brief_file=str(WORK["brief"]), job_id="b-1",
                                 cwd=str(work / "beta"), caller_cwd=str(work),
                                 harness="claude"), rounds=None)
    assert said.data["ahead"] == 0
    assert listed() == ["b-1", "a-2", "a-3"]
    assert "position 1 of 3" in "\n".join(queue.show("b-1").lines)
    assert "position 2 of 3" in "\n".join(queue.show("a-2").lines)
    replaced = queue.replace("a-3", queue.Asked(brief_file=str(WORK["brief"])))
    assert "kept place 3" in replaced.lines[0]
    command = queue.add(queue.Asked(command=True, argv=(sys.executable, "-c", "pass"),
                                    job_id="cmd-c", cwd=str(work / "gamma"),
                                    caller_cwd=str(work)))
    assert command.data["ahead"] == listed().index("cmd-c")


# -- with one project, the picks of the walk's own order ----------------------------------


def scenario(launcher: Launcher) -> list[list[str]]:
    """Jobs of one project added and ended across ticks; what each tick starts."""
    write_entries(("a1", 2, None), ("a2", 1, ["build", "check"]))
    seen: list[list[str]] = []

    def one_tick():
        before = started()
        run_tick(launcher=launcher)
        seen.append(sorted(started() - before))

    for n in range(1, 5):
        make(f"j-{n}", "alpha", work="check" if n % 2 else "build")
    make("u-1", "alpha", urgent=True)
    one_tick()
    make("j-5", "alpha")
    make("c-1", "alpha", command=True)
    queue.move_first(["j-5"])
    one_tick()
    for job_id in sorted(started()):
        if not job_id.startswith("c-"):
            end_run(job_id)
            break
    make("j-6", "alpha", urgent=True)
    one_tick()
    for job_id in sorted(started()):
        if not job_id.startswith("c-"):
            end_run(job_id)
    one_tick()
    one_tick()
    return seen


def test_with_one_project_each_tick_picks_what_the_walks_own_order_picks(
        work, tmp_path, monkeypatch):
    monkeypatch.setattr(tick._Tick, "_start_command", start_command)
    shared = scenario(Launcher())
    monkeypatch.setenv("MOXI_LAUNCHER_HOME", str(tmp_path / "plain-home"))
    monkeypatch.setattr(queue_store, "shared_order", lambda jobs, levels=None,
                        projects=None: sorted(jobs, key=lambda job: queue_store.walk_key(
                            job, levels)))
    monkeypatch.setattr(share.Share, "passes", lambda self, job, lane: None)
    plain = scenario(Launcher())
    assert shared == plain
    assert sum(len(one) for one in shared) >= 6
