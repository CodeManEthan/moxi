"""A launch's scratch folder: made last, just before the harness or command starts, under
the launcher's own scratch root; one per launch (`launch-<request id>`) and one per queue
job (`job-<seq>-<digits>`) shared by every run of the job; never made by a refusal,
`preview`, `check`, `prepare` or `child_env`; refused `scratch-taken` or `no-scratch`
leaving what was there as it was."""

from __future__ import annotations

import dataclasses
import json
import os
import stat
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import exit as exits
from moxi import modules
from moxi_dev.testing import wait_for

import launcher_fake_slots as fake
import launcher_fake_turns as fake_turns
import launcher_starts as starts
from launcher_fake_harness import Harness
from launcher_remote_kit import Machines, write_harness
from moxi_launcher import (api, catalog, cli, key_helper, presets, queue, queue_store,
                           scratch, skills, slots, store, targets, tick, waiter)
from moxi_launcher.api import LaunchRequest, ReplayRequest
from moxi_launcher.compose import common

TESTS = Path(__file__).resolve().parent
SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"
BRIEF = "Read the design and start the build."
CREATED = "2035-06-15T12:00:00.000001Z"


@pytest.fixture(autouse=True)
def no_turns(monkeypatch):
    fake_turns.hide(monkeypatch)


@pytest.fixture
def harness(tmp_path, monkeypatch) -> Harness:
    return Harness.on_path(tmp_path, monkeypatch)


@pytest.fixture
def work(tmp_path) -> Path:
    path = tmp_path / "work"
    path.mkdir()
    return path


@pytest.fixture
def no_exec(monkeypatch):
    """The terminal's start stood in for: records what it was handed."""
    seen = []
    starts.stand_in(monkeypatch, lambda command, argv, env, cwd: seen.append(
        {"command": command, "argv": argv, "env": env, "cwd": cwd}))
    here = os.getcwd()
    yield seen
    os.chdir(here)


@pytest.fixture
def spawned(monkeypatch):
    """A headless launch's spawn stood in for: records what it was handed."""
    seen = []
    monkeypatch.setattr(targets, "_spawn",
                        lambda argv, **kw: seen.append({"argv": argv, **kw}) or os.getpid())
    return seen


@pytest.fixture
def made(monkeypatch):
    """Every call of `scratch.make`, still made for real."""
    calls = []
    real = scratch.make

    def make(request_id, job=None, *, env=None):
        calls.append((request_id, job))
        return real(request_id, job, env=env)

    monkeypatch.setattr(scratch, "make", make)
    return calls


def request(work: Path, *, rid: str = "r1", sid: str | None = SID, **typed) -> LaunchRequest:
    return LaunchRequest(typed=typed, cwd=str(work), request_id=rid, session_id=sid,
                         actor="ann")


def row(rid: str = "r1") -> store.LaunchRow | None:
    conn = store.connect()
    try:
        return store.get(conn, rid)
    finally:
        conn.close()


def no_root() -> bool:
    """Nothing at the scratch root: no folder and no root were made."""
    return not os.path.lexists(scratch.scratch_root())


def tree(top: Path) -> dict[str, object]:
    """Everything at and under `top` as it is: each entry's kind, mode and bytes, or a
    link's target, never following a link."""
    out: dict[str, object] = {}
    left = [top]
    while left:
        at = left.pop()
        found = os.lstat(at)
        key = str(at.relative_to(top.parent))
        if stat.S_ISLNK(found.st_mode):
            out[key] = ("link", os.readlink(at))
        elif stat.S_ISDIR(found.st_mode):
            out[key] = ("dir", stat.S_IMODE(found.st_mode))
            left += sorted(at.iterdir())
        else:
            out[key] = ("file", stat.S_IMODE(found.st_mode), at.read_bytes())
    return out


def assert_scratch_dir(place: Path, *, kind: str, owner: dict[str, object]) -> scratch.Marker:
    """`place` is a real directory, private on POSIX, whose marker the sweep accepts."""
    found = os.lstat(place)
    assert stat.S_ISDIR(found.st_mode) and not stat.S_ISLNK(found.st_mode)
    if os.name == "posix":
        assert stat.S_IMODE(found.st_mode) == 0o700
    marker = scratch.read_marker(place)
    assert isinstance(marker, scratch.Marker), marker
    assert (marker.kind, marker.name, marker.host) == (kind, place.name, scratch.host())
    for name, value in owner.items():
        assert getattr(marker, name) == value
    return marker


def symlinks_work(tmp_path: Path) -> bool:
    try:
        (tmp_path / "probe-link").symlink_to(tmp_path)
    except (OSError, NotImplementedError):
        return False
    (tmp_path / "probe-link").unlink()
    return True


# -- making --------------------------------------------------------------------------------


def test_a_launch_scratch_dir_is_made_private_with_a_marker_the_sweep_lists():
    conn = store.connect()
    conn.close()
    place = scratch.make("r1")
    assert place == scratch.scratch_root() / "launch-r1"
    assert_scratch_dir(place, kind=scratch.KIND_LAUNCH, owner={"request_id": "r1"})
    [entry] = scratch.inspect().entries
    assert entry.name == "launch-r1" and entry.marker is not None
    assert entry.marker.owner_label() == "launch r1"
    assert entry.owner_state == scratch.STATE_OWNER_GONE


def test_a_job_scratch_dir_is_named_by_its_seq_and_creation_and_lists_its_job():
    conn = store.connect()
    try:
        job = queue_store.add(conn, job_id="j1", by="ann", work="build", harness="codex",
                              chain="j1", notify=None, cwd="/work", brief="b", settings={},
                              at=CREATED)
    finally:
        conn.close()
    owner = scratch.JobOwner(job.seq, job.job_id, job.created_at)
    place = scratch.make("r1", owner)
    assert place.name == scratch.job_dir_name(job.seq, job.created_at)
    assert_scratch_dir(place, kind=scratch.KIND_JOB,
                  owner={"seq": job.seq, "job_id": "j1", "created_at": job.created_at})
    [entry] = scratch.inspect().entries
    assert entry.marker.owner_label() == f"job j1 (seq {job.seq})"
    assert entry.owner_state == scratch.STATE_RUNNING


def test_two_jobs_with_one_seq_and_other_creation_times_get_two_scratch_dirs():
    one = scratch.make("r1", scratch.JobOwner(7, "a", CREATED))
    two = scratch.make("r2", scratch.JobOwner(7, "a", "2035-06-15T12:00:00.000002Z"))
    assert one != two and one.is_dir() and two.is_dir()


def test_every_run_of_a_job_reuses_its_scratch_dir_and_remakes_it_once_gone():
    owner = scratch.JobOwner(3, "j", CREATED)
    first = scratch.make("r1", owner)
    (first / "probe.log").write_text("kept")
    marker = scratch.read_marker(first)
    again = scratch.make("r2", owner)
    assert again == first and (first / "probe.log").read_text() == "kept"
    assert scratch.read_marker(first) == marker
    (first / "probe.log").unlink()
    (first / scratch.MARKER_NAME).unlink()
    first.rmdir()
    remade = scratch.make("r3", owner)
    assert remade == first
    assert_scratch_dir(remade, kind=scratch.KIND_JOB, owner={"seq": 3, "job_id": "j"})


# -- scratch-taken: what is at the place is left as it was ---------------------------------


def test_anything_at_a_launchs_place_is_taken_and_left_alone():
    place = scratch.place_of("r1")
    place.mkdir(parents=True)
    (place / "theirs.txt").write_text("not ours")
    before = tree(place)
    with pytest.raises(scratch.NotMade) as raised:
        scratch.make("r1")
    assert raised.value.code == scratch.SCRATCH_TAKEN and str(place) in raised.value.problem
    assert tree(place) == before


def _marker(place: Path, **changed) -> None:
    data = {"kind": "job", "name": place.name, "host": scratch.host(),
            "made_at": "2035-06-15T12:00:00.000000Z", "seq": 3, "job_id": "j",
            "created_at": CREATED, **changed}
    (place / scratch.MARKER_NAME).write_text(json.dumps(data))


@pytest.mark.parametrize("what", ["other-job", "other-host", "no-marker", "unparsed"])
def test_a_job_place_not_this_jobs_own_is_taken_and_left_alone(what):
    owner = scratch.JobOwner(3, "j", CREATED)
    place = scratch.place_of("r1", owner)
    place.mkdir(parents=True)
    if what == "other-job":
        _marker(place, job_id="k")
    elif what == "other-host":
        _marker(place, host="another-host")
    elif what == "unparsed":
        (place / scratch.MARKER_NAME).write_text("{not json")
    before = tree(place)
    with pytest.raises(scratch.NotMade) as raised:
        scratch.make("r1", owner)
    assert raised.value.code == scratch.SCRATCH_TAKEN
    assert tree(place) == before


@pytest.mark.skipif(os.name != "posix" or os.geteuid() == 0,
                    reason="an unreadable file needs POSIX modes and a user other than root")
def test_a_job_place_whose_marker_cant_be_read_is_taken_and_left_alone():
    owner = scratch.JobOwner(3, "j", CREATED)
    place = scratch.place_of("r1", owner)
    place.mkdir(parents=True)
    _marker(place)
    text = (place / scratch.MARKER_NAME).read_bytes()
    (place / scratch.MARKER_NAME).chmod(0o000)
    try:
        with pytest.raises(scratch.NotMade) as raised:
            scratch.make("r1", owner)
        assert raised.value.code == scratch.SCRATCH_TAKEN
        assert stat.S_IMODE(os.lstat(place / scratch.MARKER_NAME).st_mode) == 0
        assert sorted(path.name for path in place.iterdir()) == [scratch.MARKER_NAME]
    finally:
        (place / scratch.MARKER_NAME).chmod(0o600)
    assert (place / scratch.MARKER_NAME).read_bytes() == text


def test_a_link_in_a_job_scratch_dirs_place_is_taken_and_left_alone(tmp_path):
    if not symlinks_work(tmp_path):
        pytest.skip("this system can't make symbolic links")
    owner = scratch.JobOwner(3, "j", CREATED)
    real = tmp_path / "elsewhere" / scratch.job_dir_name(3, CREATED)
    real.mkdir(parents=True)
    _marker(real)
    place = scratch.place_of("r1", owner)
    place.parent.mkdir(parents=True)
    place.symlink_to(real, target_is_directory=True)
    before, inside = tree(place), tree(real)
    with pytest.raises(scratch.NotMade) as raised:
        scratch.make("r1", owner)
    assert raised.value.code == scratch.SCRATCH_TAKEN
    assert tree(place) == before and tree(real) == inside


# -- no-scratch ----------------------------------------------------------------------------


@pytest.mark.skipif(os.name != "posix" or os.geteuid() == 0,
                    reason="a root that can't be written needs POSIX modes and not root")
def test_a_root_that_cant_be_written_is_no_scratch():
    root = scratch.scratch_root()
    root.mkdir(parents=True, mode=0o700)
    root.chmod(0o500)
    try:
        with pytest.raises(scratch.NotMade) as raised:
            scratch.make("r1")
    finally:
        root.chmod(0o700)
    assert raised.value.code == scratch.NO_SCRATCH
    assert str(scratch.place_of("r1")) in raised.value.problem
    assert list(root.iterdir()) == []


def test_a_root_that_is_a_link_is_no_scratch(tmp_path):
    if not symlinks_work(tmp_path):
        pytest.skip("this system can't make symbolic links")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    root = scratch.scratch_root()
    root.parent.mkdir(parents=True, exist_ok=True)
    root.symlink_to(elsewhere, target_is_directory=True)
    with pytest.raises(scratch.NotMade) as raised:
        scratch.make("r1")
    assert raised.value.code == scratch.NO_SCRATCH
    assert list(elsewhere.iterdir()) == [] and os.path.islink(root)


def test_a_marker_that_cant_be_written_leaves_nothing_behind(monkeypatch):
    def fail(path, data, *, mode=0o600):
        Path(path).write_text("half")
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(scratch.files, "atomic_write", fail)
    with pytest.raises(scratch.NotMade) as raised:
        scratch.make("r1")
    assert raised.value.code == scratch.NO_SCRATCH
    assert "No space left on device" in raised.value.problem
    assert not os.path.lexists(scratch.place_of("r1"))
    assert list(scratch.scratch_root().iterdir()) == []


class Crash(BaseException):
    """The process dying at that step: no cleanup of `make`'s runs."""


def _crashing(monkeypatch, step: str) -> None:
    def crash(*args, **kw):
        raise Crash

    target = scratch.files if step == "atomic_write" else scratch
    monkeypatch.setattr(target, step, crash)


@pytest.mark.parametrize("step", ["atomic_write", "_rename_new"])
def test_a_crash_while_making_leaves_nothing_under_the_jobs_name(monkeypatch, step):
    store.connect().close()
    owner = scratch.JobOwner(3, "j", CREATED)
    place = scratch.place_of("r1", owner)
    with monkeypatch.context() as patched:
        _crashing(patched, step)
        with pytest.raises(Crash):
            scratch.make("r1", owner)
    assert not os.path.lexists(place)
    [left] = list(scratch.scratch_root().iterdir())
    assert scratch.making_of(left.name) == place.name
    assert scratch.make("r2", owner) == place
    assert_scratch_dir(place, kind=scratch.KIND_JOB, owner={"seq": 3, "job_id": "j"})
    settings = scratch.Settings()
    listed = {entry.name: entry for entry in scratch.inspect(current=settings).entries}
    assert listed[left.name].owner_state == scratch.STATE_UNFINISHED
    assert not listed[left.name].not_ours and listed[left.name].fate == scratch.KEPT
    assert "the making of " + place.name in listed[left.name].line()
    soon = time.time() + 2 * 3600.0
    assert not scratch.sweep(current=settings, now=soon).removed
    later = time.time() + (settings.keep_days + 1) * 86400.0
    swept = scratch.sweep(current=settings, now=later)
    assert [entry.name for entry in swept.removed] == [left.name]
    assert not os.path.lexists(left) and place.is_dir()
    assert list(scratch.trash_dir().iterdir()) == []


@pytest.mark.parametrize("what", ["their-file", "other-host"])
def test_an_unfinished_place_holding_what_isnt_ours_is_never_removed(what):
    store.connect().close()
    root = scratch.scratch_root()
    place = root / f"making-{scratch.job_dir_name(3, CREATED)}-0123abcd"
    place.mkdir(parents=True)
    if what == "their-file":
        (place / "notes.txt").write_text("theirs")
    else:
        (place / scratch.MARKER_NAME).write_text(json.dumps(
            {"kind": "job", "name": scratch.job_dir_name(3, CREATED), "host": "elsewhere",
             "made_at": "2035-06-15T12:00:00.000000Z", "seq": 3, "job_id": "j",
             "created_at": CREATED}))
    before = tree(place)
    later = time.time() + 40 * 86400.0
    swept = scratch.sweep(current=scratch.Settings(), now=later)
    [entry] = swept.entries
    assert entry.not_ours and entry.fate == scratch.KEPT
    assert tree(place) == before


def test_the_rename_into_place_never_replaces_what_is_there(tmp_path):
    src, dst = tmp_path / "src", tmp_path / "dst"
    src.mkdir()
    (src / "a").write_text("ours")
    dst.mkdir()
    with pytest.raises(FileExistsError):
        scratch._rename_new(src, dst)
    assert (src / "a").read_text() == "ours" and list(dst.iterdir()) == []


@pytest.mark.parametrize("job", [None, scratch.JobOwner(3, "j", CREATED)])
def test_a_place_taken_while_making_is_left_and_the_unfinished_one_taken_back(
        monkeypatch, job):
    real = scratch._rename_new
    place = scratch.place_of("r1", job)

    def taken_first(src, dst):
        place.mkdir()
        real(src, dst)

    monkeypatch.setattr(scratch, "_rename_new", taken_first)
    with pytest.raises(scratch.NotMade) as raised:
        scratch.make("r1", job)
    assert raised.value.code == scratch.SCRATCH_TAKEN
    assert list(scratch.scratch_root().iterdir()) == [place]
    assert list(place.iterdir()) == []


# -- each launch path makes or reuses its folder -------------------------------------------


def test_a_terminal_launch_gets_its_own_scratch_dir_in_its_env_and_add_dir(
        work, harness, no_exec, monkeypatch):
    for name, value in (("TMPDIR", str(work / "t1")), ("TEMP", str(work / "t2")),
                        ("TMP", str(work / "t3"))):
        monkeypatch.setenv(name, value)
    monkeypatch.setenv(scratch.SCRATCH_ENV, "/outer/session/folder")
    result = api.launch(request(work, brief=BRIEF))
    place = scratch.place_of("r1")
    assert result.state == "started"
    assert_scratch_dir(place, kind=scratch.KIND_LAUNCH, owner={"request_id": "r1"})
    [seen] = no_exec
    assert seen["env"][scratch.SCRATCH_ENV] == str(place)
    for name, given in (("TMPDIR", "t1"), ("TEMP", "t2"), ("TMP", "t3")):
        assert seen["env"][name] == str(work / given)
    at = seen["argv"].index("--add-dir")
    assert seen["argv"][at:at + 2] == ["--add-dir", str(place)]
    got = row()
    assert str(place) not in json.dumps(got.values)
    assert got.env[scratch.SCRATCH_ENV] == str(place)


def test_a_launchs_add_dir_comes_after_the_requests_own(work, harness, no_exec):
    api.launch(request(work, brief=BRIEF, add_dir=[str(work)]))
    argv = no_exec[0]["argv"]
    found = [argv[i + 1] for i, word in enumerate(argv) if word == "--add-dir"]
    assert found == [str(work), str(scratch.place_of("r1"))]
    assert row().values["add_dir"] == [str(work)]


def test_a_headless_launch_makes_its_scratch_dir_before_its_spawn(work, harness, monkeypatch):
    seen = []

    def spawn(argv, **kw):
        seen.append((os.path.isdir(scratch.place_of("r1")), kw["env"][scratch.SCRATCH_ENV]))
        return os.getpid()

    monkeypatch.setattr(targets, "_spawn", spawn)
    api.launch(request(work, target="headless", brief=BRIEF))
    assert seen == [(True, str(scratch.place_of("r1")))]


@pytest.fixture
def rig(tmp_path, monkeypatch):
    slots_dir = tmp_path / "fake-slots"
    slots_dir.mkdir()
    monkeypatch.setenv(slots.SLOTS_ENV, "launcher_fake_slots")
    monkeypatch.setenv(fake.DIR, str(slots_dir))
    monkeypatch.syspath_prepend(str(TESTS))
    fake.reset()
    script = slots_dir / "script.json"

    def plan(**keys):
        now = json.loads(script.read_text()) if script.exists() else {}
        script.write_text(json.dumps({**now, **keys}))

    return SimpleNamespace(dir=slots_dir, plan=plan,
                           calls=lambda name=None: fake.calls(slots_dir, name))


@pytest.mark.slot_target
def test_a_slot_launch_gets_its_own_scratch_dir(work, harness, rig):
    rig.plan(slots={"3": {"state": "free", "launchable": True}})
    api.launch(LaunchRequest(typed={"target": "slot", "slot": "3"}, cwd=str(work),
                             request_id="r1", session_id=SID, actor="ann"))
    [start] = rig.calls("start")
    place = scratch.place_of("r1")
    assert start["env"][scratch.SCRATCH_ENV] == str(place) and place.is_dir()


def _ended(rid: str = "r1") -> None:
    conn = store.connect()
    try:
        conn.execute("UPDATE launches SET pid_started = 1.0 WHERE request_id = ?", (rid,))
        conn.commit()
    finally:
        conn.close()


@pytest.mark.parametrize("how", ["relaunch", "resume", "fork"])
def test_a_replay_gets_a_scratch_dir_of_its_own_and_its_values_hold_none(work, harness, no_exec,
                                                                     how):
    api.launch(request(work, brief=BRIEF))
    _ended()
    old = row()
    asked = {"relaunch": {"relaunch_of": "r1"}, "resume": {"resume_of": "r1"},
             "fork": {"fork_of": SID}}[how]
    result = api.launch(ReplayRequest(old, request_id="r2", actor="ann", **asked))
    assert result.state == "started", result.line
    first, second = scratch.place_of("r1"), scratch.place_of("r2")
    assert first.is_dir() and second.is_dir()
    env = no_exec[-1]["env"]
    assert env[scratch.SCRATCH_ENV] == str(second)
    assert str(first) not in json.dumps(no_exec[-1]["argv"])
    assert str(second) in no_exec[-1]["argv"]
    recorded = json.dumps(row("r2").values)
    assert str(first) not in recorded and str(second) not in recorded


@pytest.mark.parametrize("how", ["relaunch", "fork"])
def test_a_replay_keeps_the_writing_skill_and_checks_the_current_page(work, harness, no_exec, how):
    skill_dir = work / "write-as-anna"
    skill_dir.mkdir()
    main = skill_dir / skills.SKILL_FILE
    main.write_text("Use short sentences.", encoding="utf-8")
    api.launch(request(work, brief=BRIEF, writing_skill=str(skill_dir)))
    _ended()
    old = row()
    assert old.values[skills.WRITING_GIVEN] is True
    main.write_text("x" * (skills.WRITING_MAIN_CHARS + 1), encoding="utf-8")
    asked = {"relaunch_of": "r1"} if how == "relaunch" else {"fork_of": SID}
    result = api.launch(ReplayRequest(old, request_id="r2", actor="ann", **asked))
    assert result.state == "started", result.line
    new = row("r2")
    assert new.values[skills.WRITING_ROW] == str(skill_dir)
    assert new.values[skills.WRITING_GIVEN] is False
    assert json.loads(new.env[skills.WRITING_SKILL_ENV])["skill_dir"] == str(skill_dir)
    argv = no_exec[-1]["argv"]
    prompt = Path(argv[argv.index("--append-system-prompt-file") + 1]).read_text(encoding="utf-8")
    assert str(main) in prompt and "Use short sentences." not in prompt


def test_a_replay_takes_the_root_from_the_launchers_env_not_the_rows(work, harness, no_exec,
                                                                     tmp_path):
    api.launch(request(work, brief=BRIEF))
    _ended()
    other = tmp_path / "other-cache"
    conn = store.connect()
    try:
        base = dict(store.get(conn, "r1").base_env or {})
        base["MOXI_LAUNCHER_CACHE_HOME"] = str(other)
        conn.execute("UPDATE launches SET base_env_json = ? WHERE request_id = ?",
                     (json.dumps(base), "r1"))
        conn.commit()
        old = store.get(conn, "r1")
    finally:
        conn.close()
    assert old.base_env["MOXI_LAUNCHER_CACHE_HOME"] == str(other)
    api.launch(ReplayRequest(old, relaunch_of="r1", request_id="r2", actor="ann"))
    assert no_exec[-1]["env"]["MOXI_LAUNCHER_CACHE_HOME"] == str(other)
    assert no_exec[-1]["env"][scratch.SCRATCH_ENV] == str(scratch.place_of("r2"))
    assert scratch.place_of("r2").is_dir() and not other.exists()


def test_a_harness_that_fails_to_start_keeps_its_scratch_dir_until_the_sweep_takes_it(
        work, harness, monkeypatch):
    def spawn(argv, **kw):
        raise OSError("boom")

    monkeypatch.setattr(targets, "_spawn", spawn)
    result = api.launch(request(work, target="headless", brief=BRIEF))
    assert (result.state, result.reason) == ("failed", targets.SPAWN_FAILED)
    place = scratch.place_of("r1")
    assert place.is_dir()
    settings = scratch.Settings()
    kept = scratch.sweep(current=settings)
    assert place.is_dir() and not kept.removed
    later = time.time() + (settings.keep_days + 1) * 86400.0
    swept = scratch.sweep(current=settings, now=later)
    assert [entry.name for entry in swept.removed] == ["launch-r1"]
    assert not os.path.lexists(place)


def test_a_launch_that_finds_something_at_its_place_fails_scratch_taken(work, harness,
                                                                         spawned):
    place = scratch.place_of("r1")
    place.mkdir(parents=True)
    before = tree(place)
    result = api.launch(request(work, target="headless", brief=BRIEF))
    assert (result.state, result.reason, result.exit_code) == (
        "failed", scratch.SCRATCH_TAKEN, exits.REFUSED)
    assert spawned == [] and tree(place) == before
    assert row().state == "failed"


def test_a_scratch_dir_that_cant_be_made_fails_the_launch_no_scratch(work, harness, spawned,
                                                                 monkeypatch):
    real = scratch.files.atomic_write

    def fail(path, data, *, mode=0o600):
        if Path(path).name != scratch.MARKER_NAME:
            return real(path, data, mode=mode)
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(scratch.files, "atomic_write", fail)
    result = api.launch(request(work, target="headless", brief=BRIEF))
    assert (result.state, result.reason, result.exit_code) == (
        "failed", scratch.NO_SCRATCH, exits.REFUSED)
    assert spawned == [] and not os.path.lexists(scratch.place_of("r1"))


# -- refusals make nothing ------------------------------------------------------------------


class DaemonError(Exception):
    """Stands in for comms' DaemonError."""


def _identity_held(monkeypatch):
    if not modules.available("comms"):
        pytest.skip("comms is not installed")
    monkeypatch.setattr(api, "_comms_api", lambda: SimpleNamespace(
        identity_state=lambda name, scope=None: SimpleNamespace(
            qualified=name, state="held", holder="claude session 1", module=None,
            reason=None),
        DaemonError=DaemonError))


def _key_refused(monkeypatch):
    monkeypatch.setattr(key_helper, "refusal", lambda composition, env: catalog.Refused(
        "settings", "a credential is set above the key helper", "unset it"))


def _no_harness(monkeypatch, work):
    monkeypatch.setenv("PATH", str(work))


REFUSALS = {
    "check: no folder": (lambda w: request(w / "missing", brief=BRIEF), None),
    "check: identity taken": (lambda w: request(w, brief=BRIEF, identity="planner"),
                              _identity_held),
    "check: slot named wrongly": (lambda w: request(w, brief=BRIEF, slot="3"), None),
    "composer: no brief": (lambda w: request(w, target="headless"), None),
    "not-found": (lambda w: request(w, brief=BRIEF), "no-harness"),
    "declaration": (lambda w: dataclasses.replace(request(w, brief=BRIEF),
                                                  declaration="d-none"), None),
    "bad request id": (lambda w: request(w, rid="../r1", brief=BRIEF), None),
    "key helper": (lambda w: request(w, brief=BRIEF), _key_refused),
    "remote": (lambda w: dataclasses.replace(request(w, brief=BRIEF),
                                             remote=api.Remote("far")), None),
}


@pytest.mark.parametrize("name", list(REFUSALS))
def test_a_refused_launch_makes_no_scratch_dir_and_no_root(work, harness, no_exec, monkeypatch,
                                                       made, name):
    make, arrange = REFUSALS[name]
    if arrange == "no-harness":
        _no_harness(monkeypatch, work)
    elif arrange is not None:
        arrange(monkeypatch)
    with pytest.raises(Exception) as raised:  # noqa: PT011 -- each refusal its own kind
        api.launch(make(work))
    assert api.exit_code(raised.value) in (exits.USAGE, exits.REFUSED, exits.ERROR)
    assert made == [] and no_root() and no_exec == []


def test_a_duplicate_request_makes_nothing_and_gives_the_stored_answer(work, harness,
                                                                        spawned, made):
    first = api.launch(request(work, target="headless", brief=BRIEF))
    marker = scratch.read_marker(scratch.place_of("r1"))
    again = api.launch(request(work, target="headless", brief=BRIEF))
    assert again.duplicate and (again.state, again.pid) == (first.state, first.pid)
    assert made == [("r1", None)] and len(spawned) == 1
    assert scratch.read_marker(scratch.place_of("r1")) == marker


def test_an_insert_that_finds_the_row_there_makes_nothing(work, harness, spawned, made,
                                                          monkeypatch):
    api.launch(request(work, target="headless", brief=BRIEF))
    monkeypatch.setattr(api, "_known", lambda request_id, env: None)
    again = api.launch(request(work, target="headless", brief=BRIEF))
    assert again.state == "started" and made == [("r1", None)] and len(spawned) == 1


def test_the_launchs_files_failing_makes_no_scratch_dir(work, harness, spawned, made,
                                                   monkeypatch):
    def fail(composition, env, key):
        raise OSError("the runs folder is gone")

    monkeypatch.setattr(api, "_make_files", fail)
    result = api.launch(request(work, target="headless", brief=BRIEF))
    assert result.state == "failed" and made == [] and no_root() and spawned == []


def test_preview_check_prepare_and_child_env_make_nothing(work, harness):
    asked = request(work, brief=BRIEF)
    shown = api.preview(asked)
    assert shown.env[scratch.SCRATCH_ENV] == str(scratch.place_of("r1"))
    assert api.check(asked) == []
    api.prepare(asked, shown)
    assert api.child_env(asked, shown)[scratch.SCRATCH_ENV] == str(scratch.place_of("r1"))
    assert no_root() and row() is None


# -- serve ---------------------------------------------------------------------------------


@pytest.mark.skipif(sys.platform == "win32", reason="the far headless run starts the "
                    "stand-in harness through its waiter, whose .cmd shim this test "
                    "doesn't follow on Windows")
def test_a_launch_asked_from_another_machine_gets_its_scratch_dir_there_and_none_here(
        tmp_path, monkeypatch, capsys):
    machines = Machines(tmp_path)
    bin_dir = tmp_path / "bin"
    write_harness(bin_dir, "codex")
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")
    monkeypatch.setenv("FAKE_HARNESS_RUNS", str(tmp_path / "runs-seen"))
    there = machines.add("box-a")
    far_work = there / "work"
    far_work.mkdir(parents=True)
    code = cli.main(["run", "--machine", "box-a", "--harness", "codex", "--target",
                     "headless", "--cwd", str(far_work), "--brief", "go",
                     "--request-id", "r-far"])
    out, err = capsys.readouterr()
    assert code == 0, err
    [far] = [path for path in there.rglob("launch-r-far") if path.parent.name == "scratch"]
    assert_scratch_dir(far, kind=scratch.KIND_LAUNCH, owner={"request_id": "r-far"})
    assert no_root()


# -- the queue -----------------------------------------------------------------------------


RULE = '\n[rotation.{name}.limit]\nmarks = [{{ window = "5h", percent = 90 }}]\n'


class Room:
    """usage's room interface: room for every harness."""

    def room(self, harness, rule, *, usage_account=None):
        if any(m.get("percent") == 100 for m in rule.get("marks", [])):
            return {"reason": "below"}
        return {"has_room": True, "wrap": False, "reason": "room", "why": "room"}

    def check_rule(self, harness, rule):
        return []

    def windows(self, harness):
        return ("5h",)


@pytest.fixture
def queue_on(monkeypatch):
    monkeypatch.setattr(queue, "_comms_installed", lambda comms: False)
    monkeypatch.setattr(tick, "_settings", lambda: {
        "queue.enabled": True, "queue.commands_max": 4,
        "queue.command_wall_clock_s": 14400})
    monkeypatch.setattr(tick, "claude_stable_prefix_supported", lambda: False)


def _find(job_id: str) -> queue_store.Job:
    conn = store.connect()
    try:
        return queue_store.find(conn, job_id)
    finally:
        conn.close()


def _agent_job(tmp_path: Path) -> queue_store.Job:
    file = presets.path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text('[rotation.c]\nharness = "codex"\nmax_running = 1\n'
                    + RULE.format(name="c"))
    brief = tmp_path / "job.md"
    brief.write_text("Do the work.\n")
    work_dir = tmp_path / "job-work"
    work_dir.mkdir()
    said = queue.add(queue.Asked(brief_file=str(brief), cwd=str(work_dir),
                                 caller_cwd=str(tmp_path), job_id="agent",
                                 harness="codex"))
    return _find(said.data["job"]["job_id"])


def test_a_queued_agent_run_works_in_its_jobs_scratch_dir_and_every_run_shares_it(
        tmp_path, harness, spawned, queue_on):
    job = _agent_job(tmp_path)
    requests = []

    def launch(asked, *, env=None):
        requests.append(asked)
        return api.launch(asked, env=env)

    tick.tick(room_api=Room(), teller=None, launch=launch)
    [asked] = requests
    owner = scratch.JobOwner(job.seq, job.job_id, job.created_at)
    assert asked.scratch_job == owner
    place = scratch.place_of(asked.request_id, owner)
    assert place.name == scratch.job_dir_name(job.seq, job.created_at)
    marker = assert_scratch_dir(place, kind=scratch.KIND_JOB,
                           owner={"seq": job.seq, "job_id": "agent"})
    [handed] = spawned
    assert handed["env"][scratch.SCRATCH_ENV] == str(place)
    assert not (scratch.scratch_root() / f"launch-{asked.request_id}").exists()
    # A later run of the job: another request id, the same folder.
    (place / "probe.log").write_text("from run 1")
    later = api.launch(dataclasses.replace(asked, request_id="r-later"))
    assert later.state == "started"
    assert spawned[-1]["env"][scratch.SCRATCH_ENV] == str(place)
    assert (place / "probe.log").read_text() == "from run 1"
    # The same run launched again once its row was lost: the same folder still.
    conn = store.connect()
    try:
        conn.execute("DELETE FROM launches WHERE request_id = ?", ("r-later",))
        conn.commit()
    finally:
        conn.close()
    again = api.launch(dataclasses.replace(asked, request_id="r-later"))
    assert again.state == "started" and not again.duplicate
    assert spawned[-1]["env"][scratch.SCRATCH_ENV] == str(place)
    assert scratch.read_marker(place) == marker
    assert [p.name for p in scratch.scratch_root().iterdir()] == [place.name]


def _command_job(tmp_path: Path, job_id: str, argv: tuple[str, ...]) -> queue_store.Job:
    work_dir = tmp_path / job_id
    work_dir.mkdir()
    said = queue.add(queue.Asked(command=True, argv=argv, job_id=job_id,
                                 cwd=str(work_dir), caller_cwd=str(tmp_path),
                                 notify="lead"))
    return _find(said.data["job"]["job_id"])


def _run_tick():
    def available():
        done = tick.tick(room_api=None, teller=None)
        return done if done.data["outcome"] != "busy" else None

    return wait_for(available, timeout=30)


def test_a_command_job_gets_its_jobs_scratch_dir_over_the_ticks_own_value(
        tmp_path, queue_on, monkeypatch):
    monkeypatch.setenv(scratch.SCRATCH_ENV, "/outer/session/folder")
    for name in ("TMPDIR", "TEMP", "TMP"):
        monkeypatch.setenv(name, str(tmp_path / name.lower()))
    job = _command_job(tmp_path, "cmd", (sys.executable, "-c", "pass"))
    seen = []

    def start(launch, command, output):
        seen.append(dict(launch.env))
        store.set_state(launch.conn, launch.request_id, "started",
                        leaving=("spawning",), pid=os.getpid(), pid_started=1.0)
        return os.getpid()

    monkeypatch.setattr(waiter, "start", start)
    _run_tick()
    place = scratch.place_of("x", scratch.JobOwner(job.seq, job.job_id, job.created_at))
    [env] = seen
    assert env[scratch.SCRATCH_ENV] == str(place)
    for name in ("TMPDIR", "TEMP", "TMP"):
        assert env[name] == str(tmp_path / name.lower())
    assert_scratch_dir(place, kind=scratch.KIND_JOB, owner={"job_id": "cmd"})


def test_a_command_job_whose_place_is_taken_fails_and_starts_nothing(
        tmp_path, queue_on, monkeypatch):
    job = _command_job(tmp_path, "cmd", (sys.executable, "-c", "pass"))
    place = scratch.place_of("x", scratch.JobOwner(job.seq, job.job_id, job.created_at))
    place.mkdir(parents=True)
    before = tree(place)

    def must_not_start(*args, **kwargs):
        raise AssertionError("a command whose folder was taken was started")

    monkeypatch.setattr(waiter, "start", must_not_start)
    _run_tick()
    ended = _find("cmd")
    assert (ended.state, ended.reason) == ("failed", scratch.SCRATCH_TAKEN)
    assert row(ended.request_id).state == "failed"
    assert tree(place) == before


@pytest.mark.parametrize("what", ["not-found", "batch-argv", "too-large"])
def test_a_refused_command_job_makes_no_scratch_dir(tmp_path, queue_on, monkeypatch, made, what):
    if what == "not-found":
        argv: tuple[str, ...] = ("./nope",)
    elif what == "batch-argv":
        argv = ("unsafe", "left&right")
        monkeypatch.setattr(targets, "find",
                            lambda command, env, *, cwd=None: str(tmp_path / "unsafe.bat"))
    else:
        argv = (sys.executable, "-c", "pass", "x" * store.CAP)
    _command_job(tmp_path, "cmd", argv)
    tick.tick(room_api=None, teller=None)
    ended = _find("cmd")
    assert (ended.state, ended.reason) == ("failed", what)
    assert made == [] and no_root()
