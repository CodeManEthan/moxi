"""A queued run's context marks and commits: the 1x notice and harness queue stop asked
for every Claude run and every build run from queue facts alone, the same run unmarked
where a part of the mark path is missing, the queue stop's request and stamps, the slice
words, settlement by the marks that fired inside the run, and the commits a job makes,
recorded once and told once when they are not one, and the build job that made none and
whose harness stopped its background work."""
from __future__ import annotations

import dataclasses
import re
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import modules

from moxi_launcher import (catalog, forkbase, presets, queue, queue_store, rotation,
                           round_step, store, targets, tick)
from moxi_launcher.compose import common
from test_forkbase import World, base_job, builds, finish, reads
from test_forkbase import run as run_bases
from test_tick import (HARNESS_A, Comms, Launcher, Usage, add, end_at_wall_clock, end_row,
                       end_row_dead, find, notice_texts, write_brief_result,
                       write_rotation)

#: The marks a marked run carries, as typed and as recorded on its run.
MARKS = {"warn_at": "1x", "stop_at": "1.5x"}


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    monkeypatch.setattr(queue, "_comms_installed", lambda comms: False)
    monkeypatch.setattr(tick, "_settings", lambda: {"queue.enabled": True})
    monkeypatch.setattr(tick, "claude_stable_prefix_supported", lambda: True)


@pytest.fixture
def usage():
    return Usage()


@pytest.fixture
def brief(tmp_path):
    path = tmp_path / "job.md"
    path.write_text("Do the work.\n")
    return path


def entry(harness: str) -> rotation.Entry:
    return rotation.entry("a1", {"harness": harness})


def started(usage, brief, tmp_path, *argv: str, harness: str = HARNESS_A,
            git_dir: bool = False) -> queue_store.Job:
    """One job `j` launched on entry `a1`, its folder a git repository with `git_dir`."""
    write_rotation(("a1", harness, 1))
    if git_dir:
        work = tmp_path / "work" / "j"
        work.mkdir(parents=True)
        git(work, "init", "-q", "-b", "main")
        commit(work, "start")
    add(brief, tmp_path, "--id", "j", "--notify", "lead", "--harness", harness, *argv)
    run_tick(usage)
    job = find("j")
    assert job.state == "running"
    return job


def run_tick(usage, launcher=None, comms=None) -> tick.Ticked:
    return tick.tick(room_api=usage, teller=comms, launch=launcher or Launcher())


def git(work: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(work), "-c", "user.name=t", "-c",
                           "user.email=t@example.invalid", *args], check=True,
                          capture_output=True, text=True).stdout.strip()


def commit(work: Path, message: str) -> str:
    git(work, "commit", "-q", "--allow-empty", "-m", message)
    return git(work, "rev-parse", "HEAD")


def write_handoff(job: queue_store.Job, first_line: str) -> None:
    path = tick.handoff_path(job, job.last_run)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{first_line}\n")


def fire(monkeypatch, *, notice: float | None = None, stop: float | None = None) -> None:
    """Make every run read as one during which these marks fired."""
    monkeypatch.setattr(tick, "marks_fired",
                        lambda row, end: tick.MarksFired(notice, stop))


def commit_notices(comms: Comms) -> list[str]:
    return [text for _, _, text in comms.sent
            if "commits, where one is expected" in text
            or "commits, where none is expected" in text]


# -- which runs are marked -----------------------------------------------------------------


@pytest.mark.parametrize(("harness", "work", "marked"), [
    ("claude", "build", True),
    ("claude", "check", True),
    ("codex", "build", True),
    ("codex", "check", False),
])
def test_marks_are_asked_for_every_claude_run_and_every_build_run(
        brief, tmp_path, harness, work, marked):
    write_rotation(("a1", harness, 1))
    job = add(brief, tmp_path, "--id", "j", "--harness", harness, "--work", work)
    request = tick.launch_request(job, entry(harness), "r", first=True)
    choice = tick.mark_choice(job, entry(harness))
    assert (choice.intended, choice.missing) == (marked, None)
    if marked:
        expected = {"warn_at": "1x", "stop_at": tick.queue_stop_at(harness)}
        assert {row: request.typed[row] for row in MARKS} == expected
        assert request.context_handoff == tick.CONTEXT_HANDOFF
        assert request.queue_stop == request.typed["handoff_to"]
        assert choice.as_run(harness) == {"marks": expected}
    else:
        assert not set(MARKS) & set(request.typed)
        assert request.context_handoff is None and request.queue_stop is None
        assert choice.as_run(harness) == {}


@pytest.mark.parametrize(("harness", "stop_at"), [
    ("claude", "1.5x"),
    ("codex", "2.5x"),
    ("grok", "1.5x"),
    ("made-up", "1.5x"),
])
def test_a_marked_run_uses_and_records_its_harness_queue_stop(
        brief, tmp_path, harness, stop_at):
    write_rotation(("a1", HARNESS_A, 1))
    job = add(brief, tmp_path, "--id", "j")
    choice = tick.MarkChoice(intended=True)
    request = tick.launch_request(
        job, entry(harness), "r", first=True, marks_choice=choice)
    assert tick.queue_stop_at(harness) == stop_at
    assert request.typed["warn_at"] == "1x"
    assert request.typed["stop_at"] == stop_at
    assert choice.as_run(harness) == {
        "marks": {"warn_at": "1x", "stop_at": stop_at}}


def test_a_continuation_is_marked_with_its_own_hand_off_file(usage, brief, tmp_path):
    job = started(usage, brief, tmp_path)
    write_handoff(job, "state: left")
    request = tick.launch_request(find("j"), entry(HARNESS_A), "r2", first=False, run_n=2)
    assert {row: request.typed[row] for row in MARKS} == MARKS
    assert request.queue_stop == str(tick.handoff_path(job, {"n": 2}))
    assert request.typed["handoff"] == str(tick.handoff_path(job, job.last_run))


def test_no_role_is_read_from_the_brief(tmp_path):
    write_rotation(("a1", "codex", 1))
    builder = tmp_path / "builder.md"
    builder.write_text("You are the builder of this slice. Build it and commit.\n")
    checker = tmp_path / "checker.md"
    checker.write_text("You are the checker. Read the diff and report.\n")
    as_check = add(builder, tmp_path, "--id", "a", "--harness", "codex", "--work", "check")
    as_build = add(checker, tmp_path, "--id", "b", "--harness", "codex", "--work", "build")
    assert not tick.mark_choice(as_check, entry("codex")).intended
    assert tick.mark_choice(as_build, entry("codex")).marked


def test_a_preset_cannot_shift_the_marks(brief, tmp_path):
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(f'[project.marked]\nharness = "{HARNESS_A}"\nwarn_at = "2x"\n'
                    'stop_at = "3x"\n\n'
                    f'[rotation.a1]\nharness = "{HARNESS_A}"\nmax_running = 1\n'
                    'preset = "project.marked"\n')
    job = add(brief, tmp_path, "--id", "j")
    [item] = rotation.entries(presets.read())
    resolved = presets.resolve(tick.launch_request(job, item, "r", first=True))
    assert {row: resolved.values[row] for row in MARKS} == MARKS


# -- a missing part leaves the same run unmarked --------------------------------------------


def parts(monkeypatch, *, absent=(), lacking=(), readers=None, points=None) -> None:
    """Stand in for the installed modules: `absent` not installed, `lacking` installed
    without the interface asked for, and usage reading only `readers`' sessions."""
    real = modules.load

    def load(name, *, interface=None):
        if name in absent:
            return SimpleNamespace(ok=False, state=modules.ABSENT, api=None)
        if name in lacking and interface is not None:
            return SimpleNamespace(ok=False, state=modules.BROKEN, api=None)
        found = real(name, interface=interface)
        if name == "usage" and readers is not None:
            attrs = {"session_readers": lambda: readers}
            if hasattr(found.api, "cost_multiple"):
                attrs["cost_multiple"] = found.api.cost_multiple
            return SimpleNamespace(ok=found.ok, state=found.state,
                                   api=SimpleNamespace(**attrs))
        if name == "turns" and points is not None:
            return SimpleNamespace(ok=found.ok, state=found.state,
                                   api=SimpleNamespace(opencode_points=points))
        return found

    monkeypatch.setattr(modules, "load", load)


@pytest.mark.parametrize(("case", "kw", "missing"), [
    ("usage-absent", {"absent": ("usage",)}, "usage is not installed"),
    ("turns-absent", {"absent": ("turns",)}, "turns is not installed"),
    ("usage-old", {"lacking": ("usage",)}, "usage lacks interface 9"),
    ("turns-old", {"lacking": ("turns",)}, "turns lacks interface 2"),
    ("no-reader", {"readers": ("codex",)}, "usage reads no claude sessions"),
])
def test_each_missing_module_part_is_named(monkeypatch, case, kw, missing):
    parts(monkeypatch, **kw)
    assert tick.marks_missing("claude") == missing, case


def test_a_catalog_without_a_mark_row_is_named(monkeypatch):
    real = catalog.offered
    monkeypatch.setattr(catalog, "offered", lambda harness, *a: {
        name: row for name, row in real(harness, *a).items() if name != "stop_at"})
    assert tick.marks_missing("claude") == "claude's catalog offers no stop_at"


def test_a_grok_build_runs_unmarked_today():
    # Grok's catalog links no usage, so it offers no mark row, and usage reads no Grok
    # sessions.
    assert tick.marks_missing("grok") == "grok's catalog offers no warn_at"


def test_an_opencode_build_is_marked_only_with_both_points_for_its_env(
        brief, tmp_path, monkeypatch):
    seen = []

    def points(env):
        seen.append(env)
        return {"pre": True, "after": True, "reason": ""}

    env = {"OPENCODE_CONFIG_DIR": "/account/config"}
    parts(monkeypatch, readers=("opencode",), points=points)
    monkeypatch.setattr(presets, "opencode_host", lambda: "/bin/opencode-host")
    write_rotation(("a1", "opencode", 1))
    job = add(brief, tmp_path, "--id", "j", "--harness", "opencode", "--work", "build")
    request = tick.launch_request(
        job, entry("opencode"), "r", first=True, mark_env=env)
    assert {row: request.typed[row] for row in MARKS} == MARKS
    assert tick.mark_choice(job, entry("opencode"), env=env).marked
    assert seen == [env, env]


@pytest.mark.parametrize(("points", "words"), [
    ({"pre": False, "after": True, "reason": "the pre point is old"},
     "the pre point is old"),
    ({"pre": True, "after": False, "reason": "the after point is missing"},
     "the after point is missing"),
])
def test_an_opencode_build_without_either_point_is_unmarked(
        brief, tmp_path, monkeypatch, points, words):
    parts(monkeypatch, readers=("opencode",), points=lambda env: points)
    monkeypatch.setattr(presets, "opencode_host", lambda: "/bin/opencode-host")
    write_rotation(("a1", "opencode", 1))
    job = add(brief, tmp_path, "--id", "j", "--harness", "opencode", "--work", "build")
    choice = tick.mark_choice(job, entry("opencode"),
                              env={"OPENCODE_CONFIG_DIR": "/account/config"})
    assert choice.intended and not choice.marked
    assert choice.missing == f"{words}; run moxi install turns"


def test_an_opencode_build_outside_the_host_is_unmarked(
        brief, tmp_path, monkeypatch):
    parts(monkeypatch, readers=("opencode",), points=lambda env: pytest.fail(
        "points are not read outside host mode"))
    monkeypatch.setattr(presets, "opencode_host", lambda: None)
    write_rotation(("a1", "opencode", 1))
    job = add(brief, tmp_path, "--id", "j", "--harness", "opencode", "--work", "build")
    choice = tick.mark_choice(job, entry("opencode"))
    assert choice.missing == (
        "turns' OpenCode host can't start here; run moxi install turns")


def test_an_opencode_build_reads_points_from_its_resolved_profile(
        usage, brief, tmp_path, monkeypatch):
    profile_dir = tmp_path / "account"
    caller_dir = tmp_path / "caller"
    seen = []

    def points(env):
        seen.append(dict(env))
        own = env.get("OPENCODE_CONFIG_DIR") == str(profile_dir)
        return {"pre": own, "after": own, "reason": "the wrong profile was read"}

    parts(monkeypatch, readers=("opencode",), points=points)
    monkeypatch.setattr(presets, "opencode_host", lambda: "/bin/opencode-host")
    monkeypatch.setenv("OPENCODE_CONFIG_DIR", str(caller_dir))
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(
        '[seat.account]\nharness = "opencode"\n'
        f'profile_dir = {catalog.toml_literal(profile_dir)}\n\n'
        '[rotation.a1]\nharness = "opencode"\nmax_running = 1\n'
        'preset = "seat.account"\n')
    add(brief, tmp_path, "--id", "j", "--harness", "opencode", "--work", "build")
    launcher = Launcher()

    run_tick(usage, launcher)

    job = find("j")
    assert job.last_run["marks"] == MARKS
    assert {row: launcher.requests[0].typed[row] for row in MARKS} == MARKS
    assert [env["OPENCODE_CONFIG_DIR"] for env in seen] == [str(profile_dir)]


@pytest.mark.parametrize(("stored", "new_points", "marked"), [
    ({"marks": MARKS}, {"pre": False, "after": False}, True),
    ({"marks_missing": "the plugin was missing"},
     {"pre": True, "after": True}, False),
])
def test_a_lost_launch_keeps_its_picked_mark_choice(
        usage, brief, tmp_path, monkeypatch, stored, new_points, marked):
    seen = []

    def points(env):
        seen.append(env)
        return new_points

    parts(monkeypatch, readers=("opencode",), points=points)
    monkeypatch.setattr(presets, "opencode_host", lambda: "/bin/opencode-host")
    write_rotation(("a1", "opencode", 1))
    job = add(brief, tmp_path, "--id", "j", "--harness", "opencode", "--work",
              "build")
    run = {"n": 1, "request_id": "rid-1", "entry": "a1", "harness": "opencode",
           **stored}
    conn = store.connect()
    try:
        queue_store.update(conn, job.seq, state="launching", request_id="rid-1",
                           entry="a1", runs=[run])
    finally:
        conn.close()
    launcher = Launcher()

    run_tick(usage, launcher)

    request = launcher.requests[0]
    assert (set(MARKS) <= set(request.typed)) is marked
    assert {key: find("j").last_run[key] for key in stored} == stored
    assert seen == []


@pytest.mark.parametrize(("recorded_harness", "retry_harness"), [
    ("claude", "codex"),
    ("codex", "claude"),
])
def test_a_lost_launch_keeps_its_recorded_stop_after_the_entry_changes_harness(
        usage, brief, tmp_path, recorded_harness, retry_harness):
    write_rotation(("a1", retry_harness, 1))
    job = add(brief, tmp_path, "--id", "j", "--work", "build")
    recorded_marks = {
        "warn_at": tick.QUEUE_WARN_AT,
        "stop_at": tick.queue_stop_at(recorded_harness),
    }
    run = {"n": 1, "request_id": "rid-1", "entry": "a1",
           "harness": recorded_harness, "marks": recorded_marks}
    conn = store.connect()
    try:
        queue_store.update(conn, job.seq, state="launching", request_id="rid-1",
                           entry="a1", runs=[run])
    finally:
        conn.close()
    launcher = Launcher()

    run_tick(usage, launcher)

    request = launcher.requests[0]
    assert {row: request.typed[row] for row in MARKS} == recorded_marks
    assert find("j").last_run["marks"] == recorded_marks


@pytest.mark.parametrize("harness", ["claude", "grok"])
def test_an_unmarked_run_launches_on_the_same_entry_with_its_gap_shown(
        usage, brief, tmp_path, monkeypatch, harness):
    if harness == "claude":
        parts(monkeypatch, absent=("usage",))
        gap = "usage is not installed"
    else:
        gap = "grok's catalog offers no warn_at"
    write_rotation(("a1", harness, 1))
    add(brief, tmp_path, "--id", "j", "--harness", harness, "--work", "build")
    launcher = Launcher()
    run_tick(usage, launcher)
    job = find("j")
    assert (job.state, job.entry) == ("running", "a1")
    assert job.last_run["marks_missing"] == gap and "marks" not in job.last_run
    [request] = launcher.requests
    assert not set(MARKS) & set(request.typed)
    assert request.queue_stop is None and request.context_handoff is None
    said = queue.show("j")
    assert f"    marks: none, a known unbounded-run gap: {gap}" in said.lines
    assert said.data["run_details"][0]["marks_missing"] == gap


def test_a_marked_run_records_and_shows_its_marks(usage, brief, tmp_path):
    job = started(usage, brief, tmp_path)
    assert job.last_run["marks"] == MARKS and "marks_missing" not in job.last_run
    assert "    marks: notice at 1x, queue stop at 1.5x" in queue.show("j").lines


# -- the queue stop's request ----------------------------------------------------------------


def test_the_queue_stop_is_taken_without_a_slot_or_a_self_relaunch(brief, tmp_path):
    write_rotation(("a1", HARNESS_A, 1))
    job = add(brief, tmp_path, "--id", "j")
    request = tick.launch_request(job, entry(HARNESS_A), "r", first=True)
    resolved = presets.resolve(request)
    assert resolved.values["stop_at"] == "1.5x"
    assert resolved.values.get("recycle_at_limit") != "relaunch"
    assert resolved.values.get("target") != "slot"
    # The same values asked by anything but the queue need the self relaunch.
    with pytest.raises(catalog.StopMark):
        presets.resolve(dataclasses.replace(request, queue_stop=None))


QUEUED = {"harness": "claude", "target": "headless", "cwd": "/work", **MARKS}


def test_the_queue_stop_stamps_its_mark_way_out_and_hand_off_file():
    handoff = str(Path("/state/queue/j/1.md"))
    assert common.option_stamps(QUEUED, queue_stop=handoff) == {
        "MOXI_USAGE_STOP_AT": "1.5x", "MOXI_USAGE_STOP_WAY_OUT": "queue",
        "MOXI_USAGE_STOP_HANDOFF": handoff, "MOXI_USAGE_CLI": "off"}
    # Without the queue's file the same values stamp no stop: they relaunch nothing.
    assert common.option_stamps(QUEUED) == {"MOXI_USAGE_CLI": "off"}


def test_a_usage_without_the_queue_stop_gets_no_queue_stamps(monkeypatch):
    parts(monkeypatch, lacking=("usage",))
    assert common.option_stamps(QUEUED, queue_stop="/state/queue/j/1.md") == {}


def test_a_relative_state_home_gives_the_queue_an_absolute_hand_off(
        tmp_path, monkeypatch):
    stop = pytest.importorskip("moxi_usage.stop", reason="usage is not installed")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("MOXI_LAUNCHER_STATE_HOME", "state")
    path = tick.clear_handoff(SimpleNamespace(job_id="j"), {"n": 1})
    stamps = common.option_stamps(QUEUED, queue_stop=str(path))
    assert path == tmp_path / "state" / "launcher" / "queue" / "j" / "1.md"
    assert path.is_absolute() and path.parent.is_dir()
    assert stop.handoff_roots(stamps) == (str(path.parent),)


def test_a_marked_round_brief_stamps_its_confirmed_existing_dir(
        brief, tmp_path, monkeypatch):
    write_rotation(("a1", HARNESS_A, 1))
    round_name = "p/from-brief"
    round_dir = tmp_path / "rounds" / "p" / "from-brief"
    round_dir.mkdir(parents=True)
    brief.write_text(
        '```toml rounds\nstage = "B3"\n```\n\n'
        f"Brief for round {round_name}, stage B3, role build; lead lead-a; "
        f"round folder {round_dir}.\n")
    asked = []

    def round_data(name):
        asked.append(name)
        return {tick._ROUND_DIR_FIELD: str(round_dir)}

    monkeypatch.setattr(round_step, "rounds_api",
                        lambda: SimpleNamespace(round_data=round_data))
    job = add(brief, tmp_path, "--id", "j")
    request = tick.launch_request(job, entry(HARNESS_A), "r", first=True)
    assert request.stamps["MOXI_USAGE_STOP_ROOT"] == str(round_dir)
    assert asked == ["p/from-brief"]


def test_a_tick_reads_a_rounds_dir_once_and_asks_again_only_after_a_failed_read(
        brief, tmp_path, monkeypatch):
    write_rotation(("a1", HARNESS_A, 1))
    round_name = "p/from-brief"
    round_dir = tmp_path / "rounds" / "p" / "from-brief"
    round_dir.mkdir(parents=True)
    brief.write_text(
        '```toml rounds\nstage = "B3"\n```\n\n'
        f"Brief for round {round_name}, stage B3, role build; lead lead-a; "
        f"round folder {round_dir}.\n")
    asked, fails = [], [True]

    def round_data(name):
        asked.append(name)
        if fails and fails.pop():
            raise OSError("the read failed")
        return {tick._ROUND_DIR_FIELD: str(round_dir)}

    monkeypatch.setattr(round_step, "rounds_api",
                        lambda: SimpleNamespace(round_data=round_data))
    job, item, stamped = add(brief, tmp_path, "--id", "j"), entry(HARNESS_A), []

    def run(self):
        for _ in range(4):
            request = tick.launch_request(job, item, "r", first=True)
            stamped.append(request.stamps.get("MOXI_USAGE_STOP_ROOT"))
        return tick.Ticked((), {"outcome": "ok"})

    monkeypatch.setattr(tick._Tick, "run", run)
    tick.tick()
    assert stamped == [None, str(round_dir), str(round_dir), str(round_dir)]
    assert asked == [round_name] * 2, "the failed read, then one that counts for the tick"
    tick.tick()
    assert asked == [round_name] * 3, "the next tick reads again"
    tick.launch_request(job, item, "r", first=True)
    tick.launch_request(job, item, "r", first=True)
    assert asked == [round_name] * 5, "outside a tick nothing is kept"


def test_an_explicit_round_decides_over_the_brief_line(brief, tmp_path, monkeypatch):
    write_rotation(("a1", HARNESS_A, 1))
    round_name = "p/brief"
    brief_dir = tmp_path / "rounds" / "brief"
    explicit_dir = tmp_path / "rounds" / "explicit"
    brief_dir.mkdir(parents=True)
    explicit_dir.mkdir()
    brief.write_text(
        f"Brief for round {round_name}, stage B3, role build; lead lead-a; "
        f"round folder {brief_dir}.\n")
    asked = []

    def round_data(name):
        asked.append(name)
        return {tick._ROUND_DIR_FIELD: str(explicit_dir)}

    monkeypatch.setattr(round_step, "rounds_api",
                        lambda: SimpleNamespace(round_data=round_data))
    job = add(brief, tmp_path, "--id", "j")
    job = dataclasses.replace(job, settings={
        **job.settings,
        round_step.ROUND_STEP: {"round": "p/explicit", "stage": "B3",
                                "step": "build", "role": "builder"},
    })
    request = tick.launch_request(job, entry(HARNESS_A), "r", first=True)
    assert request.stamps["MOXI_USAGE_STOP_ROOT"] == str(explicit_dir)
    assert asked == ["p/explicit"]


@pytest.mark.parametrize("case", ["gone", "relative", "file"])
def test_an_explicit_round_is_not_stamped_when_its_confirmed_dir_is_not_a_dir(
        case, brief, tmp_path, monkeypatch):
    write_rotation(("a1", HARNESS_A, 1))
    if case == "gone":
        confirmed = tmp_path / "rounds" / "gone"
    elif case == "relative":
        confirmed = Path("rounds") / "relative-confirmed"
    else:
        confirmed = tmp_path / "rounds" / "confirmed-file"
        confirmed.parent.mkdir(parents=True)
        confirmed.write_text("not a dir\n")
    asked = []

    def round_data(name):
        asked.append(name)
        return {tick._ROUND_DIR_FIELD: str(confirmed)}

    monkeypatch.setattr(round_step, "rounds_api",
                        lambda: SimpleNamespace(round_data=round_data))
    job = add(brief, tmp_path, "--id", "j")
    job = dataclasses.replace(job, settings={
        **job.settings,
        round_step.ROUND_STEP: {"round": "p/explicit", "stage": "B3",
                                "step": "build", "role": "builder"},
    })
    request = tick.launch_request(job, entry(HARNESS_A), "r", first=True)
    assert "MOXI_USAGE_STOP_ROOT" not in request.stamps, case
    assert asked == ["p/explicit"]


@pytest.mark.parametrize("case", ["gone", "relative", "file"])
def test_a_brief_round_is_not_stamped_when_its_matching_confirmed_dir_is_not_a_dir(
        case, brief, tmp_path, monkeypatch):
    write_rotation(("a1", HARNESS_A, 1))
    round_name = "p/r"
    if case == "gone":
        confirmed = tmp_path / "rounds" / "gone"
    elif case == "relative":
        confirmed = Path("rounds") / "relative-confirmed"
    else:
        confirmed = tmp_path / "rounds" / "confirmed-file"
        confirmed.parent.mkdir(parents=True)
        confirmed.write_text("not a dir\n")
    brief.write_text(
        f"Brief for round {round_name}, stage B3, role build; lead lead-a; "
        f"round folder {confirmed}.\n")
    asked = []

    def round_data(name):
        asked.append(name)
        return {tick._ROUND_DIR_FIELD: str(confirmed)}

    monkeypatch.setattr(round_step, "rounds_api",
                        lambda: SimpleNamespace(round_data=round_data))
    job = add(brief, tmp_path, "--id", "j")
    request = tick.launch_request(job, entry(HARNESS_A), "r", first=True)
    assert "MOXI_USAGE_STOP_ROOT" not in request.stamps, case
    assert asked == [round_name]


@pytest.mark.parametrize("case", ["unmarked", "old-usage", "missing", "mismatch"])
def test_a_round_dir_is_not_stamped_without_every_condition(
        case, brief, tmp_path, monkeypatch):
    write_rotation(("a1", HARNESS_A, 1), ("x1", "codex", 1))
    round_name = "p/r"
    round_dir = tmp_path / "rounds" / "confirmed"
    round_dir.mkdir(parents=True)
    named_dir = round_dir if case != "mismatch" else tmp_path / "rounds" / "other"
    if case == "mismatch":
        named_dir.mkdir()
    brief.write_text(
        f"Brief for round {round_name}, stage B3, role build; lead lead-a; "
        f"round folder {named_dir}.\n")
    monkeypatch.setattr(round_step, "rounds_api", lambda: SimpleNamespace(
        round_data=lambda name: {tick._ROUND_DIR_FIELD: str(
            tmp_path / "rounds" / "gone" if case == "missing" else round_dir)}))
    if case == "old-usage":
        real = modules.load

        def load(name, *, interface=None):
            if name == "usage" and interface == tick.STOP_ROOT_USAGE_INTERFACE:
                return SimpleNamespace(ok=False, state=modules.BROKEN, api=None)
            return real(name, interface=interface)

        monkeypatch.setattr(modules, "load", load)
    if case == "unmarked":
        job = add(brief, tmp_path, "--id", "j", "--harness", "codex", "--work", "check")
        item = entry("codex")
    else:
        job = add(brief, tmp_path, "--id", "j")
        item = entry(HARNESS_A)
    request = tick.launch_request(job, item, "r", first=True)
    assert "MOXI_USAGE_STOP_ROOT" not in request.stamps


def build_job(tmp_path, role: str = "build", **asked) -> queue_store.Job:
    """A job whose rounds brief names `role`, carrying the build rows in `asked`."""
    work = tmp_path / "work" / "j"
    work.mkdir(parents=True, exist_ok=True)
    said = queue.add(queue.Asked(brief_file=str(fix_brief(tmp_path, role)), job_id="j",
                                 cwd=str(work), caller_cwd=str(tmp_path), **asked))
    return find(said.data["job"]["job_id"])


@pytest.mark.parametrize("role", ["build", "fix"])
def test_a_build_or_fix_job_carries_its_build_rows_to_the_launch(role, tmp_path):
    write_rotation(("a1", HARNESS_A, 1))
    root = tmp_path / "hand-in"
    root.mkdir()
    job = build_job(tmp_path, role, hand_in_root="hand-in", stop_at_commit=True)
    assert (job.settings["hand_in_root"], job.settings["stop_at_commit"]) == (str(root), True)
    typed = tick.launch_request(job, entry(HARNESS_A), "r", first=True).typed
    assert (typed["hand_in_root"], typed["stop_at_commit"]) == (str(root), True)


@pytest.mark.parametrize("asked", [{"hand_in_root": "."}, {"stop_at_commit": True}])
@pytest.mark.parametrize("role", ["check", "merge", None])
def test_a_build_row_on_another_job_is_refused_naming_the_role_read(
        role, asked, brief, tmp_path):
    write_rotation(("a1", HARNESS_A, 1))
    path = brief if role is None else fix_brief(tmp_path, role)
    with pytest.raises(queue.QueueRefused) as refused:
        queue.add(queue.Asked(brief_file=str(path), caller_cwd=str(tmp_path), **asked))
    assert (refused.value.code, refused.value.row) == ("not-a-build-job", next(iter(asked)))
    assert ("no rounds line" if role is None else f"names role {role}") in str(refused.value)


def test_a_hand_in_root_that_does_not_exist_is_refused_at_add(tmp_path):
    write_rotation(("a1", HARNESS_A, 1))
    with pytest.raises(catalog.HandInRoot):
        build_job(tmp_path, hand_in_root="gone")


def test_a_harness_that_offers_no_build_row_runs_the_job_without_them(usage, tmp_path):
    write_rotation(("a1", "muse", 1))
    build_job(tmp_path, harness="muse", hand_in_root=".", stop_at_commit=True)
    launcher = Launcher()
    run_tick(usage, launcher)
    assert find("j").state == "running"
    [request] = launcher.requests
    assert not set(queue.BUILD_ROWS) & set(request.typed)


def test_a_jobs_own_hand_in_root_decides_over_its_rounds_confirmed_dir(
        tmp_path, monkeypatch):
    write_rotation(("a1", HARNESS_A, 1))
    (tmp_path / "round").mkdir()
    monkeypatch.setattr(round_step, "rounds_api", lambda: SimpleNamespace(
        round_data=lambda name: {tick._ROUND_DIR_FIELD: str(tmp_path / "round")}))
    job = build_job(tmp_path)
    request = tick.launch_request(job, entry(HARNESS_A), "r", first=True)
    assert request.stamps["MOXI_USAGE_STOP_ROOT"] == str(tmp_path / "round")
    own = tmp_path / "own"
    own.mkdir()
    job = dataclasses.replace(job, settings={**job.settings, "hand_in_root": str(own)})
    request = tick.launch_request(job, entry(HARNESS_A), "r", first=True)
    assert "MOXI_USAGE_STOP_ROOT" not in request.stamps
    assert request.typed["hand_in_root"] == str(own)


def test_the_slice_words_ask_for_the_whole_slice_or_nothing():
    words = tick.CONTEXT_HANDOFF
    assert "the current unit is the whole slice" in words
    assert "if the slice cannot be finished before the queue stop, commit nothing" in words
    assert "1.5x" not in words
    assert "Commit once means once in this run" in words
    assert "make a new commit on top of it" in words
    assert "or amend that commit" in words
    assert ("Never amend, rebase or drop a commit that was on the branch before the job "
            "began") in words
    assert "If this job's own brief is carried out, write `state: done` and return" in words
    assert "a check is done once its report is written, whatever it found" in words
    assert "with work this job's own brief still asks of it left, write `state: left`" in words
    assert "only for work that remains" in words
    assert "relaunch" not in words


# -- settlement by the marks that fired --------------------------------------------------------


@pytest.mark.parametrize(("case", "notice", "stop", "expected"), [
    ("neither", None, None, ("done", 1, "done")),
    ("notice-only", 1.0, None, ("done", 1, "done")),
    # A continuing job is launched again in the same tick.
    ("stop-only", None, 1.0, ("running", 2, "context-stop")),
    ("both", 1.0, 2.0, ("running", 2, "context-stop")),
])
def test_a_run_with_no_hand_off_continues_only_after_its_queue_stop(
        usage, brief, tmp_path, monkeypatch, case, notice, stop, expected):
    job = started(usage, brief, tmp_path)
    fire(monkeypatch, notice=notice, stop=stop)
    end_row(job.request_id, 0)
    run_tick(usage)
    job = find("j")
    first = job.runs[0]
    assert (job.state, len(job.runs), first["end"]["outcome"]) == expected, case
    if stop is None:
        # A finished run whose notice fired spends nothing.
        assert "context_handoff" not in first and tick._context_handoffs(job.runs) == 0
    else:
        assert first["wrap_asked"] is True
        assert first["context_handoff"] == tick.MarksFired(notice, stop).as_json()
        assert tick._context_handoffs(job.runs) == 1


@pytest.mark.parametrize(("harness", "record_marks", "words"), [
    ("codex", True, "its 2.5x context mark"),
    ("claude", True, "its 1.5x context mark"),
    ("claude", False, "its queue stop"),
])
def test_a_context_stop_names_the_run_stop(
        usage, brief, tmp_path, monkeypatch, harness, record_marks, words):
    job = started(usage, brief, tmp_path, harness=harness)
    if not record_marks:
        runs = [dict(run) for run in job.runs]
        runs[-1].pop("marks")
        conn = store.connect()
        try:
            queue_store.update(conn, job.seq, runs=runs)
        finally:
            conn.close()
        job = find("j")
    fire(monkeypatch, stop=2.0)
    end_row(job.request_id, 0)
    comms = Comms()
    run_tick(usage, comms=comms)
    assert any(words in text for text in notice_texts(job.seq))


@pytest.mark.parametrize(("first_line", "expected"), [
    ("state: done", ("done", "done")),
    ("state: left", ("running", "left")),
    ("state: blocked: no access", ("failed", "blocked")),
])
def test_a_hand_off_settles_before_the_marks(usage, brief, tmp_path, monkeypatch,
                                             first_line, expected):
    job = started(usage, brief, tmp_path)
    fire(monkeypatch, notice=1.0, stop=2.0)
    write_handoff(job, first_line)
    end_row(job.request_id, 0)
    run_tick(usage)
    job = find("j")
    assert (job.state, job.runs[0]["end"]["outcome"]) == expected
    spent = tick._context_handoffs(job.runs)
    assert spent == (1 if expected[1] == "left" else 0)


def test_a_done_hand_off_settles_done_whatever_the_exit(usage, brief, tmp_path,
                                                         monkeypatch):
    job = started(usage, brief, tmp_path)
    fire(monkeypatch, stop=2.0)
    write_handoff(job, "state: done")
    end_row(job.request_id, 1)
    run_tick(usage)
    assert (find("j").state, find("j").reason) == ("done", None)


def test_a_lost_run_stays_lost_when_its_stop_fired(usage, brief, tmp_path, monkeypatch):
    job = started(usage, brief, tmp_path)
    fire(monkeypatch, stop=2.0)
    end_row(job.request_id, lost=True)
    run_tick(usage)
    job = find("j")
    assert (len(job.runs), job.runs[0]["end"]["outcome"]) == (2, "lost")
    assert "context_handoff" not in job.runs[0]


def test_a_rate_limited_run_stays_rate_limited_when_its_stop_fired(
        usage, brief, tmp_path, monkeypatch):
    job = started(usage, brief, tmp_path)
    fire(monkeypatch, stop=2.0)
    write_brief_result(job.request_id, "error", "429 Too Many Requests")
    end_row(job.request_id, 0)
    run_tick(usage)
    job = find("j")
    assert job.runs[0]["end"]["outcome"] == "rate-limited"
    assert "context_handoff" not in job.runs[0]


@pytest.mark.parametrize("between", [None, {"end": {"outcome": "cut-off"}}])
def test_a_stop_spends_the_same_total_cap_as_a_hand_off(
        usage, brief, tmp_path, monkeypatch, between):
    monkeypatch.setattr(tick, "_settings", lambda: {
        "queue.enabled": True, "queue.context_handoffs": 2})
    job = started(usage, brief, tmp_path)
    earlier = [{"n": 1, "request_id": "old-1", "end": {"outcome": "left"},
                "context_handoff": {"notice_at": 1.0}}]
    if between is not None:
        # Another reason in between does not reset the count.
        earlier.append({"n": 2, "request_id": "old-2", **between})
    conn = store.connect()
    try:
        queue_store.update(conn, job.seq, runs=[
            *earlier, {**job.last_run, "n": len(earlier) + 1}])
    finally:
        conn.close()
    fire(monkeypatch, stop=2.0)
    end_row(job.request_id, 0)
    comms = Comms()
    run_tick(usage, comms=comms)
    job = find("j")
    assert (job.state, job.reason) == ("failed", "context-handoff-loop")
    assert any("context-handoff-loop" in text for _, _, text in comms.sent)


def fix_brief(tmp_path, role: str = "fix") -> Path:
    """A rounds brief whose fixed line names `role`."""
    path = tmp_path / f"{role}.md"
    round_dir = tmp_path / "round"
    round_name = "proj/fix"
    path.write_text(
        f"Brief for round {round_name}, stage B1, role {role}; lead planner; "
        f"round folder {round_dir}.\n\nDo the work.\n", encoding="utf-8")
    return path


@pytest.mark.parametrize("role", ["fix", "build"])
def test_a_fix_or_build_job_that_commits_hands_off_without_spending(
        usage, tmp_path, monkeypatch, role):
    brief = fix_brief(tmp_path, role)
    job = started(usage, brief, tmp_path, git_dir=True)
    for n in range(4):
        job = find("j")
        commit(Path(job.cwd), f"finding {n}")
        write_handoff(job, "state: left")
        fire(monkeypatch, notice=1.0)
        end_row(job.request_id, 0)
        comms = Comms()
        run_tick(usage, comms=comms)
        job = find("j")
        assert job.state == "running", n
        settled = job.runs[-2]
        assert settled["context_handoff"]["spent"] is False
        assert len(settled["commits"]) == 1
        assert tick._context_handoffs(job.runs) == 0
        if n == 0:
            assert any("handed off after its context notice with 1 commit; "
                       "context_handoffs not spent, 0 used, 3 left." in text
                       for text in notice_texts(job.seq))
    shown = "\n".join(queue.show("j").lines)
    assert "spent False" in shown


def test_a_fix_job_fails_the_cap_on_no_commit_ends_across_the_job(
        usage, tmp_path, monkeypatch):
    monkeypatch.setattr(tick, "_settings", lambda: {
        "queue.enabled": True, "queue.context_handoffs": 3})
    brief = fix_brief(tmp_path)
    started(usage, brief, tmp_path, git_dir=True)
    for n in range(1, 6):
        job = find("j")
        if n in (2, 4):
            commit(Path(job.cwd), f"finding {n}")
        write_handoff(job, "state: left")
        fire(monkeypatch, notice=float(n))
        end_row(job.request_id, 0)
        run_tick(usage)
        job = find("j")
        if n < 5:
            assert job.state == "running", n
            assert tick._context_handoffs(job.runs) == (n + 1) // 2
        else:
            assert (job.state, job.reason) == ("failed", "context-handoff-loop")
            assert len(job.runs) == 5
            assert tick._context_handoffs(job.runs) == 3
            assert "spent" not in job.runs[-1]["context_handoff"]


def test_a_build_job_spends_only_for_a_run_with_no_commit(usage, tmp_path, monkeypatch):
    started(usage, fix_brief(tmp_path, "build"), tmp_path, git_dir=True)
    for commits, spent in ((1, 0), (0, 1)):
        job = find("j")
        for n in range(commits):
            commit(Path(job.cwd), f"slice {n}")
        write_handoff(job, "state: left")
        fire(monkeypatch, notice=1.0)
        end_row(job.request_id, 0)
        run_tick(usage)
        job = find("j")
        assert job.state == "running"
        assert tick._context_handoffs(job.runs) == spent
    assert [run.get("context_handoff", {}).get("spent") for run in job.runs[:2]] == [
        False, None]


def test_a_fix_job_outside_git_spends_on_a_context_hand_off(usage, tmp_path, monkeypatch):
    brief = fix_brief(tmp_path)
    job = started(usage, brief, tmp_path)
    write_handoff(job, "state: left")
    fire(monkeypatch, notice=1.0)
    end_row(job.request_id, 0)
    run_tick(usage)
    job = find("j")
    assert job.state == "running"
    assert "spent" not in job.runs[0]["context_handoff"]
    assert "commits" not in job.runs[0]
    assert tick._context_handoffs(job.runs) == 1


def test_a_fix_job_spends_when_its_commits_cannot_be_read(
        usage, tmp_path, monkeypatch):
    brief = fix_brief(tmp_path)
    job = started(usage, brief, tmp_path, git_dir=True)
    monkeypatch.setattr(tick, "run_commits", lambda run, began=None, **kwargs: {"end_head": "abc"})
    write_handoff(job, "state: left")
    fire(monkeypatch, notice=1.0)
    end_row(job.request_id, 0)
    run_tick(usage)
    job = find("j")
    assert job.state == "running"
    assert "spent" not in job.runs[0]["context_handoff"]
    assert tick._context_handoffs(job.runs) == 1


def test_a_fix_context_stop_spends_only_without_commits(usage, tmp_path, monkeypatch):
    brief = fix_brief(tmp_path)
    job = started(usage, brief, tmp_path, git_dir=True)
    commit(Path(job.cwd), "one")
    fire(monkeypatch, stop=2.0)
    end_row(job.request_id, 0)
    comms = Comms()
    run_tick(usage, comms=comms)
    job = find("j")
    assert job.state == "running"
    assert job.runs[0]["end"]["outcome"] == "context-stop"
    assert job.runs[0]["context_handoff"]["spent"] is False
    assert tick._context_handoffs(job.runs) == 0
    assert any("with 1 commit; context_handoffs not spent" in text
               for text in notice_texts(job.seq))
    fire(monkeypatch, stop=3.0)
    end_row(job.request_id, 0)
    run_tick(usage)
    job = find("j")
    assert job.state == "running"
    assert "spent" not in job.runs[1]["context_handoff"]
    assert tick._context_handoffs(job.runs) == 1


@pytest.mark.parametrize("role", [None, "merge"])
def test_a_job_that_is_neither_a_fix_nor_a_build_spends_even_when_it_committed(
        usage, tmp_path, monkeypatch, role):
    if role is None:
        brief = tmp_path / "plain.md"
        brief.write_text("Do the work.\n", encoding="utf-8")
    else:
        brief = fix_brief(tmp_path, role=role)
    job = started(usage, brief, tmp_path, git_dir=True)
    commit(Path(job.cwd), "one")
    write_handoff(job, "state: left")
    fire(monkeypatch, notice=1.0)
    end_row(job.request_id, 0)
    comms = Comms()
    run_tick(usage, comms=comms)
    job = find("j")
    assert job.state == "running"
    assert job.runs[0]["context_handoff"] == {"notice_at": 1.0}
    assert tick._context_handoffs(job.runs) == 1
    assert any("context_handoffs 1 used" in text for text in notice_texts(job.seq))


def on_run(usage, tmp_path, role: str, n: int) -> queue_store.Job:
    """A job of `role` whose run `n` is running, every run before it ended with a
    hand-off that spent nothing."""
    job = started(usage, fix_brief(tmp_path, role), tmp_path, git_dir=True)
    earlier = [{"n": k, "request_id": f"old-{k}", "end": {"outcome": "left"},
                "commits": [f"c{k}"],
                "context_handoff": {"notice_at": 1.0, "spent": False}}
               for k in range(1, n)]
    conn = store.connect()
    try:
        queue_store.update(conn, job.seq, runs=[*earlier, {**job.last_run, "n": n}])
    finally:
        conn.close()
    return find("j")


def hand_off(job: queue_store.Job) -> None:
    """The running run commits once, writes `state: left` and ends."""
    commit(Path(job.cwd), "one more")
    write_handoff(job, "state: left")
    end_row(job.request_id, 0)


def test_a_fix_job_fails_the_session_cap_where_its_tenth_run_would_continue(
        usage, tmp_path, monkeypatch):
    fire(monkeypatch, notice=1.0)
    hand_off(on_run(usage, tmp_path, "fix", 9))
    run_tick(usage)
    job = find("j")
    assert (job.state, len(job.runs)) == ("running", 10)
    add(fix_brief(tmp_path, "build"), tmp_path, "--id", "k", "--after", "j")
    path = tick.handoff_path(job, job.last_run)
    hand_off(job)
    comms = Comms()
    run_tick(usage, comms=comms)
    job = find("j")
    assert (job.state, job.reason, len(job.runs)) == ("failed", "session-cap", 10)
    [told] = [text for _, _, text in comms.sent if "session-cap" in text]
    assert ("j failed (session-cap: 10 sessions in total, the last one ended left); "
            f"its hand-off is {path}.") in told
    assert "Held behind it: 1 job(s), first k." in told
    assert find("k").reason == "after-failed j"


def test_a_fix_jobs_unasked_hand_off_with_commits_meets_the_session_cap(usage, tmp_path):
    hand_off(on_run(usage, tmp_path, "fix", 10))
    run_tick(usage)
    job = find("j")
    assert (job.state, job.reason) == ("failed", "session-cap")
    assert "context_handoff" not in job.last_run


def test_a_fix_jobs_tenth_run_cut_off_at_its_wall_clock_meets_the_session_cap(
        usage, tmp_path):
    job = on_run(usage, tmp_path, "fix", 10)
    end_at_wall_clock(job.request_id)
    end_row_dead(job.request_id)
    comms = Comms()
    run_tick(usage, comms=comms)
    job = find("j")
    assert (job.state, job.reason) == ("failed", "session-cap")
    [told] = [text for _, _, text in comms.sent if "session-cap" in text]
    assert "the last one ended cut-off (wall-clock))." in told
    assert "its hand-off is" not in told


def test_a_fix_jobs_tenth_run_that_is_rate_limited_meets_the_session_cap(usage, tmp_path):
    """A rate-limited run is tried again as a new run, which would be the 11th."""
    job = on_run(usage, tmp_path, "fix", 10)
    write_brief_result(job.request_id, "error", "429 Too Many Requests")
    end_row(job.request_id, 0)
    comms = Comms()
    run_tick(usage, comms=comms)
    job = find("j")
    assert (job.state, job.reason, len(job.runs)) == ("failed", "session-cap", 10)
    assert job.last_run["end"]["outcome"] == "rate-limited"
    [told] = [text for _, _, text in comms.sent if "session-cap" in text]
    assert "the last one ended rate-limited)." in told
    conn = store.connect()
    try:
        kinds = [event.kind for event in queue_store.events(conn, job.seq)]
    finally:
        conn.close()
    assert "lane-backoff" in kinds and "retry" not in kinds


def test_a_fix_jobs_ninth_run_that_is_rate_limited_waits_to_be_tried_again(usage, tmp_path):
    job = on_run(usage, tmp_path, "fix", 9)
    write_brief_result(job.request_id, "error", "429 Too Many Requests")
    end_row(job.request_id, 0)
    run_tick(usage)
    job = find("j")
    assert (job.state, len(job.runs)) == ("waiting", 9)
    assert job.last_run["end"]["outcome"] == "rate-limited"


def test_a_fix_jobs_tenth_run_that_says_done_is_done(usage, tmp_path, monkeypatch):
    job = on_run(usage, tmp_path, "fix", 10)
    fire(monkeypatch, notice=1.0)
    write_handoff(job, "state: done")
    end_row(job.request_id, 0)
    run_tick(usage)
    assert (find("j").state, find("j").reason) == ("done", None)


@pytest.mark.parametrize("role", ["build", "merge"])
def test_only_a_fix_job_has_a_session_cap(usage, tmp_path, monkeypatch, role):
    job = on_run(usage, tmp_path, role, 10)
    fire(monkeypatch, notice=1.0)
    hand_off(job)
    run_tick(usage)
    job = find("j")
    assert (job.state, len(job.runs)) == ("running", 11)


def test_a_context_record_with_no_spent_key_counts_as_spent():
    runs = [
        {"context_handoff": {"notice_at": 1.0}},
        {"context_handoff": {"notice_at": 2.0, "spent": False}},
    ]
    assert tick._context_handoffs(runs) == 1


def test_a_stopped_run_continues_fresh_never_resuming_its_child(
        usage, brief, tmp_path, monkeypatch):
    job = started(usage, brief, tmp_path)
    fire(monkeypatch, stop=2.0)
    end_row(job.request_id, 0)
    launcher = Launcher()
    run_tick(usage, launcher)
    job = find("j")
    assert job.state == "running" and len(job.runs) == 2
    [request] = launcher.requests
    assert request.reuse is None and request.request_id != job.runs[0]["request_id"]
    assert "handoff" not in request.typed, "no hand-off was written to carry"
    assert {row: request.typed[row] for row in MARKS} == MARKS


# -- commits, recorded once and reported ---------------------------------------------------------


@pytest.mark.parametrize(("made", "told"), [(0, 1), (1, 0), (2, 1)])
def test_a_done_job_is_told_its_commit_count_only_when_it_is_not_one(
        usage, brief, tmp_path, made, told):
    job = started(usage, brief, tmp_path, git_dir=True)
    work = Path(job.cwd)
    oids = [commit(work, f"change {n}") for n in range(made)]
    end_row(job.request_id, 0)
    comms = Comms()
    run_tick(usage, comms=comms)
    job = find("j")
    assert job.state == "done" and job.runs[0]["commits"] == oids
    assert job.runs[0]["end_head"] == git(work, "rev-parse", "HEAD")
    notices = commit_notices(comms)
    assert len(notices) == told
    if told:
        assert f"ended done with {made} commits, where one is expected" in notices[0]
        assert all(oid[:12] in notices[0] for oid in oids)
    shown = queue.show("j")
    assert f"  commits: {made}" + (
        f" ({', '.join(oid[:12] for oid in oids)})" if oids else "") in shown.lines
    assert shown.data["commits"] == oids


@pytest.mark.parametrize("role", ["build", "fix"])
@pytest.mark.parametrize(("made", "told"), [(0, 1), (1, 0), (3, 0)])
def test_a_build_or_fix_job_is_told_its_commit_count_only_when_it_made_none(
        usage, tmp_path, role, made, told):
    """Their briefs ask for a commit for each slice, so several are as expected."""
    job = started(usage, fix_brief(tmp_path, role), tmp_path, git_dir=True)
    for n in range(made):
        commit(Path(job.cwd), f"slice {n}")
    end_row(job.request_id, 0)
    comms = Comms()
    run_tick(usage, comms=comms)
    assert find("j").state == "done"
    assert len(commit_notices(comms)) == told


#: rounds' `BRIEF_ROLES`, each a role of the fixed line a brief may carry.
BRIEF_ROLES = ("build", "fix", "merge", "check")


def test_the_roles_are_rounds_brief_roles():
    rounds_settings = pytest.importorskip("moxi_rounds.settings")
    assert rounds_settings.BRIEF_ROLES == BRIEF_ROLES


@pytest.mark.parametrize("role", [*BRIEF_ROLES, None])
@pytest.mark.parametrize("made", [0, 1, 2])
def test_each_role_is_told_the_commits_it_was_not_to_make(usage, tmp_path, role, made):
    """A check never commits; a build or fix commits once for each slice; a merge and a
    job with no role commit once."""
    if role is None:
        plain = tmp_path / "plain.md"
        plain.write_text("Do the work.\n", encoding="utf-8")
    job = started(usage, plain if role is None else fix_brief(tmp_path, role), tmp_path,
                  git_dir=True)
    oids = [commit(Path(job.cwd), f"change {n}") for n in range(made)]
    end_row(job.request_id, 0)
    comms = Comms()
    run_tick(usage, comms=comms)
    assert find("j").state == "done"
    told = {"check": made > 0, "build": made == 0, "fix": made == 0}.get(role, made != 1)
    notices = commit_notices(comms)
    assert len(notices) == int(told)
    if told:
        expected = "none" if role == "check" else "one"
        assert f"ended done with {made} commits, where {expected} is expected" in notices[0]
        assert all(oid[:12] in notices[0] for oid in oids)


@pytest.mark.parametrize(("step_role", "checks"), [
    ("checker", True), ("check", True), ("judge", True), ("builder", False), ("lead", False),
    (None, False)])
def test_a_brief_with_no_fixed_line_is_read_by_its_round_steps_role(
        usage, brief, tmp_path, step_role, checks):
    job = started(usage, brief, tmp_path, git_dir=True)
    step = {"round": "proj/r", "stage": "B1", "step": "verify-build", "role": step_role}
    assert tick._checks(dataclasses.replace(
        job, settings={**job.settings, round_step.ROUND_STEP: step})) is checks
    fixed = fix_brief(tmp_path, "build").read_text(encoding="utf-8")
    assert tick._checks(dataclasses.replace(
        job, brief=fixed, settings={**job.settings, round_step.ROUND_STEP: step})) is False


@pytest.mark.parametrize("by", ["brief", "round step"])
@pytest.mark.parametrize(("made", "told"), [(0, False), (1, True)])
def test_a_judge_is_told_only_a_commit_it_was_not_to_make(usage, brief, tmp_path, by, made,
                                                          told):
    """A judge writes a report and commits nothing, whether its brief's rounds line or its
    round step's role names it: none is as expected, and any commit is told."""
    job = started(usage, fix_brief(tmp_path, "judge") if by == "brief" else brief, tmp_path,
                  git_dir=True)
    if by == "round step":
        step = {"round": "proj/r", "stage": "B1", "step": "judge-pictures", "role": "judge"}
        conn = store.connect()
        try:
            queue_store.update(conn, job.seq,
                               settings={**job.settings, round_step.ROUND_STEP: step})
        finally:
            conn.close()
    oids = [commit(Path(job.cwd), f"change {n}") for n in range(made)]
    end_row(job.request_id, 0)
    run_tick(usage, comms=Comms())
    assert find("j").state == "done"
    conn = store.connect()
    try:
        notices = [event.detail["text"] for event in queue_store.events(conn, job.seq)
                   if event.kind == "notice" and "commits, where" in event.detail["text"]]
    finally:
        conn.close()
    assert len(notices) == int(told)
    if told:
        assert "ended done with 1 commits, where none is expected" in notices[0]
        assert oids[0][:12] in notices[0]


def test_commits_across_continuations_are_counted_once(usage, brief, tmp_path):
    job = started(usage, brief, tmp_path, git_dir=True)
    work = Path(job.cwd)
    first = commit(work, "first half")
    write_handoff(job, "state: left")
    end_row(job.request_id, 0)
    run_tick(usage)
    job = find("j")
    assert job.state == "running" and len(job.runs) == 2
    assert job.runs[1]["head"] == first
    second = commit(work, "second half")
    end_row(job.request_id, 0)
    comms = Comms()
    run_tick(usage, comms=comms)
    job = find("j")
    assert [run["commits"] for run in job.runs] == [[first], [second]]
    assert tick.job_commits(job.runs) == [first, second]
    [told] = commit_notices(comms)
    assert "with 2 commits" in told


def test_a_repeated_settle_tells_the_count_no_more(usage, brief, tmp_path):
    job = started(usage, brief, tmp_path, git_dir=True)
    end_row(job.request_id, 0)
    run_tick(usage)
    conn = store.connect()
    try:
        row = store.get(conn, job.request_id)
        again = tick.settle(conn, job, row, {"status": 0, "signal": None,
                                             "at": store.now()}, room_api=usage)
        told = [event for event in queue_store.events(conn, job.seq)
                if event.kind == "notice"
                and "commits, where one is expected" in event.detail["text"]]
    finally:
        conn.close()
    assert again is None and len(told) == 1


@pytest.mark.parametrize("first_line", ["state: blocked: no access", "state: left"])
def test_a_job_not_done_is_told_no_count(usage, brief, tmp_path, first_line):
    job = started(usage, brief, tmp_path, git_dir=True)
    write_handoff(job, first_line)
    end_row(job.request_id, 0)
    comms = Comms()
    run_tick(usage, comms=comms)
    assert find("j").state in ("failed", "running")
    assert commit_notices(comms) == []


def test_a_job_outside_a_repository_counts_no_commits(usage, brief, tmp_path):
    job = started(usage, brief, tmp_path)
    end_row(job.request_id, 0)
    comms = Comms()
    run_tick(usage, comms=comms)
    job = find("j")
    assert job.state == "done" and "commits" not in job.runs[0]
    assert commit_notices(comms) == []
    assert not any(line.startswith("  commits:") for line in queue.show("j").lines)


# -- a build whose harness stopped its background work ---------------------------------------------

#: What Muse writes to its run log when it ends with background work still running.
STOP_LINE = "muse: stopping 1 background process still running after the run ended"


def write_log(request_id: str, *lines: str, end: str = "\n") -> None:
    """A run log written as bytes, so each line ends with `end` on every system."""
    path = targets.run_log(request_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes("".join(line + end for line in lines).encode())


@pytest.mark.parametrize("line_end", ["\n", "\r\n"])
def test_a_build_whose_harness_stopped_its_background_work_with_no_commit_fails(
        usage, brief, tmp_path, line_end):
    job = started(usage, brief, tmp_path, harness="muse", git_dir=True)
    add(brief, tmp_path, "--id", "k", "--after", "j", "--harness", "muse")
    (Path(job.cwd) / "half.py").write_text("half\n")
    write_log(job.request_id, "Running the suite.", STOP_LINE, "bye", end=line_end)
    end_row(job.request_id, 0)
    comms = Comms()
    run_tick(usage, comms=comms)
    job = find("j")
    assert (job.state, job.reason) == ("failed", "background-stopped")
    assert job.runs[0]["end"]["outcome"] == "background-stopped"
    [told] = [text for _, _, text in comms.sent if "failed (" in text]
    assert f'which muse stopped ("{STOP_LINE}"), and the job made no commit' in told
    assert f"1 uncommitted paths left in {job.cwd}" in told
    assert "Held behind it: 1 job(s), first k" in told
    assert commit_notices(comms) == []
    assert find("k").reason == "after-failed j"


def test_a_fork_base_whose_harness_stopped_its_background_work_with_no_commit_fails(
        tmp_path, monkeypatch):
    monkeypatch.setattr(forkbase, "reuse_unavailable", lambda: None)
    monkeypatch.setattr(forkbase, "cache_clock", reads("warm"))
    # Only Claude is forked, and its catalog names no stop line: give it one.
    named = dataclasses.replace(catalog.load("claude"),
                                background_stop_line=re.compile("^claude: stopping"))
    load = catalog.load
    monkeypatch.setattr(catalog, "load",
                        lambda harness: named if harness == "claude" else load(harness))
    world = World(tmp_path, monkeypatch)
    world.write(table=world.table(work="build"))
    world.add("first", work="build")
    run_bases()
    base = base_job()
    assert base is not None and (base.state, base.work) == ("running", "build")
    write_log(base.request_id, "claude: stopping 1 background process")
    finish(base)
    run_bases()
    base = find(base.job_id)
    assert (base.state, base.reason) == ("failed", "background-stopped")
    assert builds()[0].state == "failed" and "background-stopped" in builds()[0].why


@pytest.mark.parametrize("case", ["committed", "no-stop-line", "check", "no-catalog-line"])
def test_a_job_the_stop_rule_does_not_reach_ends_done(usage, brief, tmp_path, case):
    harness = HARNESS_A if case == "no-catalog-line" else "muse"
    work = "check" if case == "check" else "build"
    job = started(usage, brief, tmp_path, "--work", work, harness=harness, git_dir=True)
    if case == "committed":
        commit(Path(job.cwd), "the change")
    write_log(job.request_id, "All done." if case == "no-stop-line" else STOP_LINE)
    end_row(job.request_id, 0)
    run_tick(usage)
    assert find("j").state == "done"


def test_a_catalog_names_its_stop_line_or_none():
    assert catalog.load("muse").background_stop_line.search(STOP_LINE)
    assert [h for h in catalog.HARNESSES
            if catalog.load(h).background_stop_line is not None] == ["muse"]
    write_log("r", STOP_LINE)
    assert tick.background_stopped("muse", "r") == STOP_LINE
    assert tick.background_stopped("kilo", "r") is None
