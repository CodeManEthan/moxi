"""`moxi-dev timed`, its record, `take` and `show`.

The verb runs on tiny workspaces in git repositories under tmp with the step runner
replaced: a stand-in answers `uv` and writes each pytest session's `durations.json`, so
no environment is synced and no test is timed.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import types
from pathlib import Path

import pytest
from moxi import _win, proc

from moxi_dev import (check, gitcalls, schedule, scope, tick, timed, timed_record,
                      timed_show)
from moxi_dev.testing import (DURATIONS_ENV, IDLE_ENV, TIERS_ENV, TIMED_ENV, TIMED_JOB_ENV,
                              TIMED_LOCK_FD_ENV, TIMED_LOCK_TOKEN_ENV, TIMED_SLACK_ENV)
from moxi_dev.durations import fcntl, msvcrt
from test_check import LAYOUT, git, silent, write_workspace  # noqa: F401 -- a fixture
from test_scope import LineRig

SUMMARY = (r"moxi-dev timed: commit [0-9a-f]{12}(\+dirty)? on [A-Za-z0-9._-]+ \| "
           r"(passed \d+, failed \d+, skipped \d+, not measured \d+( \(.*\))?|already measured)"
           r" \| total \d+\.\d s \| exit \d")



@pytest.fixture(autouse=True)
def trash_emptied(monkeypatch):
    """Each environment `schedule.empty_trash` was called with; no run here reaches the
    machine's own trash."""
    calls = []
    monkeypatch.setattr(schedule, "empty_trash", lambda env: calls.append(dict(env)))
    return calls


def hold_lock(fd: int) -> None:
    """Lock `fd` as the run lock is locked on this system (`moxi_dev.timed.lock_run`)."""
    if fcntl is not None:
        fcntl.flock(fd, fcntl.LOCK_EX)
    else:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)


def entry(outcome="passed", *, other=0.1, reading=1.0, budget=2.0, failure=None,
          reason=None):
    return {"outcome": outcome, "clock": "wall", "gauge": "stat", "other": other,
            "line": 2.0, "reading": reading, "budget": budget, "unit": "ms",
            "failure": failure, "reason": reason, "waited_s": 0.0}


class Stand:
    """The step runner's stand-in: answers `uv`, and for each pytest session writes the
    planned tests' `durations.json` and answers with the planned code."""

    def __init__(self, plan=None, *, lock=0, sync=0, gate=None):
        self.plan = plan or {}
        self.lock, self.sync = lock, sync
        self.gate = gate or {"gauge": "stat", "line": 2.0, "deadline": 0,
                             "first_sample": 0.2, "waited_s": 0.0}
        self.calls = []

    def __call__(self, cmd, cwd, env):
        self.calls.append((list(cmd), Path(cwd), dict(env)))
        if cmd[:2] == ["uv", "lock"]:
            return self.lock
        if cmd[:2] == ["uv", "sync"]:
            return self.sync
        code, tests = self.plan.get(Path(cwd).name, (5, {}))
        body = {"format": 1, "gate": self.gate,
                "tests": {nodeid: {"call": 0.1, "outcome": one["outcome"], "timed": one}
                          for nodeid, one in tests.items()}}
        Path(env[DURATIONS_ENV]).write_text(json.dumps(body))
        return code

    def sessions(self):
        return [(cwd.name, cmd, env) for cmd, cwd, env in self.calls if "pytest" in cmd]


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "r"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    write_workspace(root, LAYOUT)
    (root / ".gitignore").write_text(".moxi-dev/\n")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "start")
    return root


def head(root):
    return git(root, "rev-parse", "HEAD").strip()


def record_dir(root):
    return root / ".git" / "moxi-dev" / "timed"


def opts(**kw):
    return timed.Options(**{"machine": "box", **kw})


def go(root, stand, env=None, **kw):
    return timed.run_timed(root, opts(**kw), env={"PATH": os.environ["PATH"], **(env or {})},
                           run=stand, probe=lambda *_: None)


def kept(root, machine="box", commit=None):
    path = record_dir(root) / machine / f"{commit or head(root)}.json"
    return json.loads(path.read_text())


PLAN = {"moxi": (0, {"tests/test_a.py::test_a": entry()}),
        "comms": (0, {"tests/test_b.py::test_b": entry(),
                      "tests/test_c.py::test_c": entry("skipped")})}


@pytest.fixture(autouse=True)
def stand_in_windows_jobs(monkeypatch):
    """Unit rows use `Stand`; real Windows jobs run in `test_timed_windows.py`."""
    if os.name == "nt":
        monkeypatch.setattr(timed, "WINDOWS", False)


# --- the verb --------------------------------------------------------------------------

def test_every_test_passing_or_skipping_exits_0_and_keeps_the_record(repo):
    result = go(repo, Stand(PLAN))
    assert result.code == 0
    assert re.fullmatch(SUMMARY, result.line()), result.line()
    assert f"commit {head(repo)[:12]} on box | passed 2, failed 0, skipped 1, not measured 0" \
        in result.line()
    data = kept(repo)
    assert data["machine"] == "box" and data["commit"] == head(repo)
    assert data["collected"] == sorted(["tests/test_a.py::test_a", "tests/test_b.py::test_b",
                                        "tests/test_c.py::test_c"])
    run = data["runs"][0]
    assert {key: run[key] for key in ("slack", "exit", "kind", "complete", "gauge", "line",
                                      "first_sample", "measured")} == {
        "slack": 1.0, "exit": 0, "kind": "hand", "complete": True, "gauge": "stat",
        "line": 2.0, "first_sample": 0.2, "measured": 2}
    assert run["system"] and run["cpu_model"] and run["cpus"] and run["python"]
    assert data["tests"]["tests/test_b.py::test_b"]["1"]["package"] == "comms"


def test_the_record_keeps_a_skip_s_reason(repo):
    plan = {**PLAN, "comms": (0, {
        "tests/test_b.py::test_b": entry(),
        "tests/test_c.py::test_c": entry("skipped", reason="not on this platform")})}
    assert go(repo, Stand(plan)).code == 0
    result = kept(repo)["tests"]["tests/test_c.py::test_c"]["1"]
    assert result["reason"] == "not on this platform"


def test_the_verb_restarts_its_whole_run_in_one_test_scope(monkeypatch):
    calls = []
    monkeypatch.setattr(timed.proc, "cap_policy", lambda env=None: proc.Policy(tests=True))
    monkeypatch.setattr(timed.proc, "capped_here", lambda: None)

    monkeypatch.setattr(timed.proc, "cap_plan",
                        lambda cap, env=None: proc.CapPlan(cap, "watch", "test"))

    class Child:
        def wait(self, timeout=None):
            return 7

    monkeypatch.setattr(timed.proc, "spawn",
                        lambda command, **kwargs: calls.append((command, kwargs)) or Child())
    assert timed._timed_outer(["--no-record"]) == 7
    command, kwargs = calls[0]
    assert command == [sys.executable, "-P", "-m", "moxi_dev", "timed", "--no-record"]
    cap = kwargs["cap"].cap
    assert (cap.high_mib, cap.max_mib, cap.group, cap.name) == (5312, 6848, "tests", "run")


def test_git_starts_with_a_copy_of_this_process_s_env(monkeypatch, tmp_path):
    calls = []

    def run(command, **kwargs):
        calls.append(kwargs)
        return subprocess.CompletedProcess(command, 0, stdout=b"", stderr=b"")

    monkeypatch.setattr(proc, "run", run)
    monkeypatch.setenv("MADE_UP_SETTING", "one")
    timed._git(tmp_path, "status", "--porcelain", "-z")
    env = calls[0]["env"]
    assert env == dict(os.environ) and env is not os.environ
    assert env["MADE_UP_SETTING"] == "one"


@pytest.mark.parametrize("held_s, rising, code", [(scope.LINE_HOLD_S, True, 1),
                                                  (scope.LINE_HOLD_S - 1, True, 7),
                                                  (scope.LINE_HOLD_S + 3, False, 7)])
def test_a_timed_run_held_at_its_line_is_ended_there_as_the_outer_ends_one(
        monkeypatch, tmp_path, capsys, held_s, rising, code):
    rig = LineRig(tmp_path)
    rig.child.code = 7
    rig.child.steps = rig.at_the_line(held_s, rising=rising)
    monkeypatch.setenv(scope.MEMORY_HIGH_ENV, "8000")
    monkeypatch.setenv(scope.MEMORY_MAX_ENV, "9536")
    monkeypatch.setattr(timed.proc, "cap_policy", lambda env=None: proc.Policy(tests=True))
    monkeypatch.setattr(timed.proc, "capped_here", lambda: None)
    monkeypatch.setattr(timed.proc, "cap_plan", lambda cap, env=None: rig.plan(cap))
    monkeypatch.setattr(timed.proc, "spawn", lambda command, **kwargs: rig.child)
    monkeypatch.setattr(scope, "System", lambda env: rig.system)
    assert timed._timed_outer(["--no-record"]) == code
    ended = [line for line in capsys.readouterr().err.splitlines()
             if line.startswith("moxi-dev timed: ended for memory: u.scope held 7.4G")]
    assert len(ended) == (code == 1)
    assert len(rig.killed()) == (code == 1)


def test_an_unreadable_core_config_measures_in_place_with_the_caps_off(
        monkeypatch, capsys):
    from moxi.paths import _layout

    path = _layout("moxi").config_file(os.environ)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("[memory_cap]\nstatic_max_mib = -1\ntests = true\n")
    monkeypatch.setattr(timed.proc, "capped_here", lambda: None)
    monkeypatch.setattr(timed.proc, "spawn", lambda *args, **kwargs: pytest.fail("no cap"))
    assert timed._timed_outer(["--no-record"]) is None
    assert "memory_cap settings can't be read, so every one counts as off" in \
        capsys.readouterr().err


def test_a_failure_exits_1_and_a_not_measured_test_exits_3(repo):
    failing = {"moxi": (1, {"t::a": entry("failed", failure="assert 3 < 2")})}
    assert go(repo, Stand(failing)).code == 1
    busy = {"moxi": (0, {"t::a": entry("not measured", other=3.0), "t::b": entry()})}
    stand = Stand(busy, gate={"gauge": "stat", "line": 2.0, "deadline": 0,
                              "first_sample": 3.5, "waited_s": 12.0})
    result = go(repo, stand)
    assert result.code == 3
    assert ("not measured 1 (machine busy, other work 3.00 CPUs over 2, waited 12 s)"
            in result.line())


def test_a_session_that_broke_exits_1(repo):
    assert go(repo, Stand({"moxi": (2, {})})).code == 1


@pytest.mark.parametrize("stand", [Stand(PLAN, lock=1), Stand(PLAN, sync=1)])
def test_a_stale_lock_or_a_failed_sync_exits_2_before_any_session(repo, stand):
    assert go(repo, stand).code == 2
    assert stand.sessions() == []


def test_the_verb_syncs_its_own_env_and_runs_each_package_alone(repo):
    stand = Stand(PLAN)
    go(repo, stand, wait_s=60, line=1.5)
    sync = [(cmd, env) for cmd, _, env in stand.calls if cmd[:2] == ["uv", "sync"]]
    assert sync[0][1]["UV_PROJECT_ENVIRONMENT"] == str(repo / ".moxi-dev/timed-env-3.12")
    sessions = stand.sessions()
    assert [name for name, _, _ in sessions] == list(LAYOUT)
    for name, cmd, env in sessions:
        assert cmd[-2:] == ["-n", "0"]
        assert env[TIMED_ENV] == "only" and env[TIERS_ENV] == "all"
        assert Path(env[DURATIONS_ENV]).parent == repo / ".moxi-dev/timed-run"
        line, deadline = env[IDLE_ENV].split("@")
        assert line == "1.5" and abs(float(deadline) - time.time() - 60) < 30
        assert ".moxi-dev/env-3.12" not in env["VIRTUAL_ENV"]
    assert not (repo / ".moxi-dev/run").exists()


@pytest.mark.parametrize("copies", [False, True])
def test_the_verbs_sync_passes_copy_link_mode_on_windows_alone(repo, monkeypatch, copies):
    monkeypatch.setattr(timed, "_copies_links", lambda: copies)
    stand = Stand(PLAN)
    go(repo, stand)
    sync = [cmd for cmd, _, _ in stand.calls if cmd[:2] == ["uv", "sync"]]
    assert sync == [["uv", "sync", "--locked", "--all-packages", "--all-extras",
                     "--all-groups", *(["--link-mode", "copy"] if copies else []),
                     "--python", check.PYTHON]]


@pytest.mark.parametrize("windows", [False, True])
def test_copy_link_mode_follows_the_windows_seam(monkeypatch, windows):
    monkeypatch.setattr(timed, "WINDOWS", windows)
    assert timed._copies_links() is windows


def test_a_run_no_tick_started_leaves_the_trash(repo, trash_emptied):
    assert go(repo, Stand(PLAN)).code == 0
    assert trash_emptied == []


def test_a_dirty_tree_keeps_no_record(repo):
    (repo / "README.md").write_text("changed\n")
    result = go(repo, Stand(PLAN))
    assert result.code == 0 and "+dirty" in result.line()
    assert not (record_dir(repo) / "box").exists()


def test_no_record_keeps_none(repo):
    go(repo, Stand(PLAN), keep_record=False)
    assert not (record_dir(repo) / "box").exists()


def test_the_run_lock_comes_first_and_a_second_run_exits_2_without_syncing(repo, capsys):
    lock = record_dir(repo) / ".run-lock"
    lock.parent.mkdir(parents=True)
    fd = os.open(lock, os.O_RDWR | os.O_CREAT)
    hold_lock(fd)
    try:
        stand = Stand(PLAN)
        assert go(repo, stand).code == 2
        assert stand.calls == []
        assert "another timed run is measuring in this clone" in capsys.readouterr().err
    finally:
        os.close(fd)


@pytest.mark.skipif(fcntl is None, reason="Windows has no flock: no tick runs there to "
                    "hand its run a held descriptor")
def test_a_descriptor_handed_on_the_lock_file_runs_and_one_on_another_file_exits_2(
        repo, tmp_path, trash_emptied):
    lock = record_dir(repo) / ".run-lock"
    lock.parent.mkdir(parents=True)
    fd = os.open(lock, os.O_RDWR | os.O_CREAT)
    hold_lock(fd)
    other = os.open(tmp_path / "other", os.O_RDWR | os.O_CREAT)
    try:
        assert go(repo, Stand(PLAN), env={TIMED_LOCK_FD_ENV: str(fd)}).code == 0
        assert len(trash_emptied) == 1
        stand = Stand(PLAN)
        assert go(repo, stand, env={TIMED_LOCK_FD_ENV: str(other)}).code == 2
        assert stand.calls == []
        assert go(repo, Stand(PLAN), env={TIMED_LOCK_FD_ENV: "9999"}).code == 2
    finally:
        os.close(fd)
        os.close(other)


class Jobs:
    """Stand-in Job Objects for Windows, made by `timed.session_job`'s stand-in: each keeps
    its name, its starts and whether it was closed, and its `start` runs the step runner's
    stand-in. The session at place `refuse` gets no job (its name is in use); the one at
    `fail` gets a job whose `start` raises. A stand-in job has no `assign`, so a session
    put in its job after it started would break the run."""

    def __init__(self, stand, *, refuse=None, fail=None):
        self.stand, self.refuse, self.fail = stand, refuse, fail
        self.made = []

    def __call__(self, name, memory_mib=None):
        place = int(name.rsplit("-", 1)[1])
        if place == self.refuse:
            raise FileExistsError(17, "a job with this name exists", name)
        job = StandJob(self, name, place, memory_mib)
        self.made.append(job)
        return job


class StandJob:
    def __init__(self, jobs, name, place, memory_mib):
        self.jobs, self.name, self.place = jobs, name, place
        self.memory_mib = memory_mib
        self.starts, self.closed = [], False

    def start(self, args, **popen_kwargs):
        self.starts.append((list(args), popen_kwargs))
        if self.place == self.jobs.fail:
            raise OSError("resuming process 7: access denied")
        code = self.jobs.stand(args, popen_kwargs["cwd"], popen_kwargs["env"])
        return types.SimpleNamespace(wait=lambda: code)

    def close(self):
        self.closed = True


@pytest.fixture
def windows(monkeypatch):
    """The verb as on Windows, with stand-in jobs: `windows(stand, **jobs_kw)` gives the
    `Jobs` that make them."""
    monkeypatch.setattr(timed, "WINDOWS", True)

    def use(stand, **kw):
        jobs = Jobs(stand, **kw)
        monkeypatch.setattr(timed, "session_job", jobs)
        return jobs

    return use


def test_on_windows_each_session_starts_inside_its_own_named_job(repo, windows):
    stand = Stand(PLAN)
    jobs = windows(stand)
    assert go(repo, stand).code == 0
    places = range(1, len(LAYOUT) + 1)
    assert [job.name for job in jobs.made] == [
        f"Local\\moxi-dev-timed-{os.getpid()}-{place}" for place in places]
    for job, package in zip(jobs.made, LAYOUT, strict=True):
        (args, popen_kwargs), = job.starts
        assert args[1:] == ["-m", "pytest", "-n", "0"]
        assert Path(popen_kwargs["cwd"]).name == package
        assert popen_kwargs["env"][TIMED_JOB_ENV] == job.name
        assert job.closed
    # Every session went through a job's start; uv alone through the step runner.
    assert len(stand.sessions()) == len(LAYOUT)
    assert kept(repo)["runs"][0]["exit"] == 0


@pytest.mark.parametrize("kw", [{"refuse": 2}, {"fail": 2}])
def test_on_windows_a_session_that_can_t_be_put_in_its_job_exits_2_and_starts_no_more(
        repo, windows, capsys, kw):
    stand = Stand(PLAN)
    jobs = windows(stand, **kw)
    assert go(repo, stand).code == 2
    second = list(LAYOUT)[1]
    err = capsys.readouterr().err
    assert f"moxi-dev timed: the pytest session of {second} couldn't be put in its job: " in err
    assert [name for name, _, _ in stand.sessions()] == [list(LAYOUT)[0]]
    assert [job.place for job in jobs.made] == ([1] if "refuse" in kw else [1, 2])
    assert all(job.closed for job in jobs.made)
    assert not (record_dir(repo) / "box").exists()


def test_on_windows_the_timed_cap_limits_each_session_job(repo, windows, monkeypatch):
    stand = Stand(PLAN)
    jobs = windows(stand)
    monkeypatch.setattr(timed.proc, "cap_policy", lambda env=None: proc.Policy(tests=True))
    assert go(repo, stand).code == 0
    assert {job.memory_mib for job in jobs.made} == {scope.default_max_mib(1)}


def test_a_session_job_is_named_and_ends_its_processes_when_closed(monkeypatch):
    made = []
    monkeypatch.setattr(_win, "Job", lambda **kw: made.append(kw) or "job")
    assert timed.session_job("Local\\moxi-dev-timed-9-1") == "job"
    assert made == [{"name": "Local\\moxi-dev-timed-9-1", "kill_on_close": True}]


def test_a_session_job_with_a_cap_has_a_completion_port_limit(monkeypatch):
    made = []
    monkeypatch.setattr(_win, "Job", lambda **kw: made.append(kw) or "job")
    assert timed.session_job("Local\\moxi-dev-timed-9-1", 6848) == "job"
    assert made == [{"name": "Local\\moxi-dev-timed-9-1", "kill_on_close": True,
                     "memory_mib": 6848}]


def test_off_windows_the_sessions_get_no_job_name(repo):
    stand = Stand(PLAN)
    go(repo, stand, env={TIMED_JOB_ENV: "Local\\outer"})
    assert stand.sessions()
    assert all(TIMED_JOB_ENV not in env for _, _, env in stand.sessions())


def test_the_record_names_the_systimes_gauge(repo):
    gate = {"gauge": "systimes", "line": 2.0, "deadline": 0, "first_sample": 0.2,
            "waited_s": 0.0}
    assert go(repo, Stand(PLAN, gate=gate)).code == 0
    assert kept(repo)["runs"][0]["gauge"] == "systimes"


def test_the_records_write_goes_through_the_cores_replace(repo, monkeypatch):
    replaced = []
    real = timed_record.files.replace
    monkeypatch.setattr(timed_record.files, "replace",
                        lambda src, dst: (replaced.append(Path(dst)), real(src, dst))[1])
    assert go(repo, Stand(PLAN)).code == 0
    assert replaced == [record_dir(repo) / "box" / f"{head(repo)}.json"]


TOKEN = "0123456789abcdef0123456789abcdef"


@pytest.fixture
def tick_lock(repo):
    """The run lock as a Windows tick holds it: locked, its holder line at offset 1.
    `tick_lock(token)` takes it on a descriptor of its own (flock here, as `_try_lock`
    reads it on this system) and returns the descriptor; `tick_lock(None)` writes the line
    and leaves the lock free."""
    opened = []

    def hold(token, line=TOKEN):
        lock = record_dir(repo) / ".run-lock"
        lock.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(lock, os.O_RDWR | os.O_CREAT)
        opened.append(fd)
        os.lseek(fd, 0, os.SEEK_SET)
        os.write(fd, b"\0" + f"{line}\n".encode())
        if token is not None:
            hold_lock(fd)
        return fd

    yield hold
    for fd in opened:
        os.close(fd)


def lock_is_free(repo):
    fd = os.open(record_dir(repo) / ".run-lock", os.O_RDWR)
    try:
        if fcntl is not None:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        else:
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        return True
    except OSError:
        return False
    finally:
        if fcntl is None:
            try:
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
            except OSError:
                pass
        os.close(fd)


def test_a_token_naming_the_held_lock_s_holder_runs_without_a_lock_of_its_own(
        repo, tick_lock, trash_emptied):
    tick_lock(TOKEN)
    stand = Stand(PLAN)
    assert go(repo, stand, env={TIMED_LOCK_TOKEN_ENV: TOKEN}).code == 0
    assert len(trash_emptied) == 1
    assert not lock_is_free(repo)                       # still the tick's
    # The hand-off reaches the verb alone: no session sees the token or a descriptor.
    assert stand.sessions()
    assert all(TIMED_LOCK_TOKEN_ENV not in env and TIMED_LOCK_FD_ENV not in env
               for _, _, env in stand.sessions())


def test_a_token_naming_a_holder_line_with_a_carriage_return_runs(repo, tick_lock):
    tick_lock(TOKEN, line=f"{TOKEN}\r")
    stand = Stand(PLAN)
    assert go(repo, stand, env={TIMED_LOCK_TOKEN_ENV: TOKEN}).code == 0


def test_a_token_with_the_lock_free_exits_2_and_leaves_it_free(repo, tick_lock, capsys):
    tick_lock(None)
    stand = Stand(PLAN)
    assert go(repo, stand, env={TIMED_LOCK_TOKEN_ENV: TOKEN}).code == 2
    assert stand.calls == []
    assert (f"moxi-dev timed: {TIMED_LOCK_TOKEN_ENV} is set, but no tick holds the run lock"
            in capsys.readouterr().err)
    assert lock_is_free(repo)


def test_a_token_that_isn_t_the_holder_s_exits_2(repo, tick_lock, capsys):
    tick_lock(TOKEN, line="f" * 32)
    stand = Stand(PLAN)
    assert go(repo, stand, env={TIMED_LOCK_TOKEN_ENV: TOKEN}).code == 2
    assert stand.calls == []
    assert ("the run lock is held, but not by the tick that started this run"
            in capsys.readouterr().err)


def test_a_descriptor_handed_on_windows_exits_2_naming_the_token(repo, tick_lock,
                                                                monkeypatch, capsys):
    fd = tick_lock(TOKEN)
    monkeypatch.setattr(timed, "WINDOWS", True)
    stand = Stand(PLAN)
    assert go(repo, stand, env={TIMED_LOCK_FD_ENV: str(fd)}).code == 2
    assert stand.calls == []
    err = capsys.readouterr().err
    assert TIMED_LOCK_FD_ENV in err and TIMED_LOCK_TOKEN_ENV in err


class Msvcrt:
    """`msvcrt`'s byte-range lock, standing in: byte 0 of the lock file is held by
    another process while `held`; every call is kept."""

    LK_NBLCK, LK_UNLCK = 2, 0

    def __init__(self, *, held):
        self.held, self.calls = held, []

    def locking(self, fd, mode, nbytes):
        self.calls.append((mode, nbytes, os.lseek(fd, 0, os.SEEK_CUR)))
        if mode == self.LK_NBLCK and self.held:
            raise PermissionError(13, "Permission denied")


@pytest.mark.parametrize(("held", "line", "code"), [(True, TOKEN, 0), (False, TOKEN, 2),
                                                    (True, "f" * 32, 2)])
def test_on_windows_the_token_is_checked_with_msvcrt_s_lock(repo, tick_lock, monkeypatch,
                                                           held, line, code):
    tick_lock(None, line=line)
    fake = Msvcrt(held=held)
    monkeypatch.setattr(timed, "fcntl", None)
    monkeypatch.setattr(timed, "msvcrt", fake)
    monkeypatch.setattr(timed, "WINDOWS", True)
    lock, env = record_dir(repo) / ".run-lock", {TIMED_LOCK_TOKEN_ENV: TOKEN}
    if code == 0:
        assert timed.lock_run(lock, env) is None
    else:
        with pytest.raises(timed.TimedError):
            timed.lock_run(lock, env)
    # Byte 0 only; a free lock is let go at once.
    assert fake.calls[0] == (Msvcrt.LK_NBLCK, 1, 0)
    if not held:
        assert fake.calls[1] == (Msvcrt.LK_UNLCK, 1, 0)


@pytest.fixture
def synced(tmp_path):
    """A run tree with no git: the workspace and a `commit.json` a tick wrote."""
    root = tmp_path / "tree"
    root.mkdir()
    write_workspace(root, LAYOUT)
    where = root / ".moxi-dev" / "timed"
    where.mkdir(parents=True)
    (where / "commit.json").write_text(json.dumps({"format": 1, "commit": "a" * 40}))
    return root


def test_outside_git_the_commit_file_and_record_dir_place_the_record(synced, tmp_path):
    results = tmp_path / "moxi-timed"
    assert go(synced, Stand(PLAN), record_dir=results).code == 0
    assert json.loads((results / "box" / f"{'a' * 40}.json").read_text())["commit"] == "a" * 40
    fd = os.open(synced / ".moxi-dev/timed/.run-lock", os.O_RDWR)
    hold_lock(fd)
    try:
        assert go(synced, Stand(PLAN), record_dir=results).code == 2
    finally:
        os.close(fd)


def test_outside_git_no_commit_file_or_no_record_dir_exits_2_before_measuring(synced,
                                                                             tmp_path):
    stand = Stand(PLAN)
    assert go(synced, stand).code == 2
    (synced / ".moxi-dev/timed/commit.json").unlink()
    assert go(synced, stand, record_dir=tmp_path / "x").code == 2
    assert stand.calls == []


def test_machine_files_the_record_defaults_to_the_short_host_name_and_refuses_odd_names(
        repo, monkeypatch):
    go(repo, Stand(PLAN), machine="host-b")
    assert (record_dir(repo) / "host-b" / f"{head(repo)}.json").is_file()
    stand = Stand(PLAN)
    assert go(repo, stand, machine="a/b").code == 2 and stand.calls == []
    monkeypatch.setattr(timed_record.platform, "node", lambda: "alpha.lan")
    assert timed_record.default_machine() == "alpha"
    seen = []
    monkeypatch.setattr(timed, "run_timed", lambda start, o: seen.append(o) or timed.Result())
    timed.main([])
    assert seen[0].machine == "alpha"


def test_a_slack_the_kit_would_refuse_exits_2_and_a_set_one_is_recorded(repo):
    assert go(repo, Stand(PLAN), env={TIMED_SLACK_ENV: "0.5"}).code == 2
    assert go(repo, Stand(PLAN), env={TIMED_SLACK_ENV: "3.1"}).code == 0
    data = kept(repo)
    assert data["runs"][0]["slack"] == 3.1
    assert "3.1" in data["tests"]["tests/test_a.py::test_a"]


def test_the_merge_rule_within_a_factor_and_factors_kept_apart():
    def merged(*outcomes):
        kept_one = None
        for outcome in outcomes:
            kept_one = timed_record.merge_result(kept_one, {"outcome": outcome})
        return kept_one["outcome"]
    assert merged("passed", "failed") == "failed"
    assert merged("failed", "passed") == "passed"
    assert merged("passed", "skipped") == "passed"
    assert merged("not measured", "skipped") == "skipped"
    assert merged("skipped", "skipped") == "skipped"
    assert merged("passed", "not measured") == "passed"
    assert merged("skipped", "not measured") == "skipped"
    assert merged("not measured", "not measured") == "not measured"
    data = timed_record.empty("c" * 40, "box")
    for started, slack, outcome in [("1", 1.0, "passed"), ("2", 2.0, "failed"),
                                    ("3", 1.0, "not measured")]:
        data = timed_record.add_run(data, {"started": started, "slack": slack},
                                    {"t": {"outcome": outcome}}, None)
    assert data["tests"]["t"]["1"]["outcome"] == "passed"
    assert data["tests"]["t"]["2"]["outcome"] == "failed"


def test_collected_comes_only_from_a_complete_run(repo):
    go(repo, Stand(PLAN), packages=["moxi"])
    assert "collected" not in kept(repo)
    assert not kept(repo)["runs"][0]["complete"]
    go(repo, Stand(PLAN))
    whole = kept(repo)["collected"]
    go(repo, Stand({"moxi": (0, {"t::new": entry()})}), packages=["moxi"])
    go(repo, Stand({"moxi": (0, {"t::found": entry()})}), findings=["L1"])
    data = kept(repo)
    assert data["collected"] == whole
    assert "t::new" in data["tests"] and "t::found" in data["tests"]


def test_scheduled_refuses_a_package_or_finding(repo):
    for kw in ({"packages": ["moxi"]}, {"findings": ["L1"]}):
        stand = Stand(PLAN)
        assert go(repo, stand, scheduled=True, **kw).code == 2 and stand.calls == []


def test_scheduled_skips_a_settled_tip_and_measures_an_unsettled_one(repo):
    stand = Stand(PLAN)
    assert go(repo, stand, scheduled=True).code == 0
    assert stand.sessions()
    again = Stand(PLAN)
    result = go(repo, again, scheduled=True)
    assert result.code == 0 and "| already measured |" in result.line()
    assert again.calls == []
    # a pass taken only over this run's factor doesn't settle it at 1
    path = record_dir(repo) / "box" / f"{head(repo)}.json"
    data = json.loads(path.read_text())
    data["tests"]["tests/test_a.py::test_a"] = {"2": {"outcome": "passed", "run": "x"}}
    path.write_text(json.dumps(data))
    stand = Stand(PLAN)
    go(repo, stand, scheduled=True)
    assert stand.sessions()
    # a failure taken over this run's factor does
    data["tests"]["tests/test_a.py::test_a"] = {"2": {"outcome": "failed", "run": "x"}}
    path.write_text(json.dumps(data))
    stand = Stand(PLAN)
    go(repo, stand, scheduled=True)
    assert stand.calls == []


def test_scheduled_measures_a_tip_whose_record_has_no_collected_list(repo):
    go(repo, Stand(PLAN), packages=["moxi", "comms"])
    stand = Stand(PLAN)
    go(repo, stand, scheduled=True)
    assert stand.sessions()
    assert kept(repo)["runs"][-1]["kind"] == "scheduled"


# --- take ------------------------------------------------------------------------------

SHA1, SHA2, SHA3 = "1" * 40, "2" * 40, "3" * 40


def commit_file(machine, sha, runs, tests, collected=None, collected_run=None):
    data = {"format": 1, "commit": sha, "machine": machine, "runs": runs, "tests": tests}
    if collected is not None:
        data.update(collected=collected, collected_run=collected_run)
    return data


def put(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data) if not isinstance(data, str) else data)


def tick_file(machine="host-b", **kw):
    return {"format": 1, "machine": machine, "started": "2026-11-18T14:00:00Z",
            "tick_version": 1, "commit": None, "steps": {}, "failure": None,
            "not_settled": None, "summary": None, "exit": 0, "invocation": None, **kw}


@pytest.fixture
def host(tmp_path):
    return tmp_path / "moxi-timed-host-b" / "host-b"


@pytest.fixture
def rec(tmp_path):
    return tmp_path / "record"


def run(started):
    return {"started": started, "slack": 3.1, "kind": "scheduled"}


def test_take_adds_merges_and_keeps(host, rec):
    put(host / f"{SHA1}.json", commit_file("host-b", SHA1, [run("a")],
                                           {"t": {"3.1": {"outcome": "passed", "run": "a"}}},
                                           ["t"], "a"))
    put(host / f"{SHA2}.json", commit_file("host-b", SHA2, [run("a"), run("b")],
                                           {"t": {"3.1": {"outcome": "failed", "run": "b"}}},
                                           ["t"], "b"))
    put(rec / "host-b" / f"{SHA2}.json", commit_file(
        "host-b", SHA2, [run("a")], {"t": {"3.1": {"outcome": "passed", "run": "a"}}},
        ["t"], "a"))
    put(rec / "host-b" / f"{SHA3}.json", commit_file("host-b", SHA3, [run("z")], {}))
    put(host / f"{SHA1}.json.part", "half")
    put(host / f".syncthing.{SHA1}.json.tmp", "half")
    code, _ = timed_record.take(host, rec, "host-b", own="alpha")
    assert code == 0
    assert json.loads((rec / "host-b" / f"{SHA1}.json").read_text())["runs"] == [run("a")]
    two = json.loads((rec / "host-b" / f"{SHA2}.json").read_text())
    assert [one["started"] for one in two["runs"]] == ["a", "b"]
    assert two["tests"]["t"]["3.1"]["outcome"] == "failed"
    assert (rec / "host-b" / f"{SHA3}.json").is_file()
    assert not list((rec / "host-b").glob("*.part")) and \
        not list((rec / "host-b").glob(".syncthing*"))


def test_an_older_host_file_with_fewer_runs_loses_none_of_the_record(host, rec):
    put(rec / "host-b" / f"{SHA1}.json", commit_file(
        "host-b", SHA1, [run("a"), run("b")],
        {"t": {"3.1": {"outcome": "failed", "run": "b"}}}, ["t", "u"], "b"))
    put(host / f"{SHA1}.json", commit_file(
        "host-b", SHA1, [run("a")], {"t": {"3.1": {"outcome": "passed", "run": "a"}}},
        ["t"], "a"))
    assert timed_record.take(host, rec, "host-b", own="alpha")[0] == 0
    data = json.loads((rec / "host-b" / f"{SHA1}.json").read_text())
    assert [one["started"] for one in data["runs"]] == ["a", "b"]
    assert data["tests"]["t"]["3.1"]["outcome"] == "failed"
    assert data["collected"] == ["t", "u"]


@pytest.mark.skipif(os.name == "nt", reason="a tick file's name holds ':', which Windows "
                    "refuses in a file name; ticks run on Linux")
def test_take_adds_a_tick_file_once_and_reads_only_the_name_form(host, rec):
    put(host / "ticks" / "20261118T140000Z.json", tick_file(exit=2))
    put(host / "ticks" / "2026-11-18T14:00:00Z.json", tick_file())
    put(rec / "host-b" / "ticks" / "20261118T150000Z.json", tick_file(exit=0))
    put(host / "ticks" / "20261118T150000Z.json", tick_file(exit=1))
    assert timed_record.take(host, rec, "host-b", own="alpha")[0] == 0
    ticks = sorted(path.name for path in (rec / "host-b" / "ticks").iterdir())
    assert ticks == ["20261118T140000Z.json", "20261118T150000Z.json"]
    assert json.loads((rec / "host-b/ticks/20261118T150000Z.json").read_text())["exit"] == 0


def test_take_refuses_another_machine_an_unknown_format_and_its_own_name(host, rec):
    put(host / f"{SHA1}.json", commit_file("host-c", SHA1, [], {}))
    put(host / f"{SHA2}.json", {**commit_file("host-b", SHA2, [], {}), "format": 9})
    put(host / f"{SHA3}.json", commit_file("host-b", SHA3, [run("a")], {}))
    put(host / "ticks" / "20261118T140000Z.json", tick_file(format=9))
    code, said = timed_record.take(host, rec, "host-b", own="alpha")
    assert code == 2
    assert sum("not taken" in line for line in said) == 3
    assert (rec / "host-b" / f"{SHA3}.json").is_file()
    assert timed_record.take(host, rec, "alpha", own="alpha")[0] == 2


def test_take_with_nothing_to_take_exits_0_and_with_its_results_dir_gone_exits_2(host, rec):
    assert timed_record.take(host, rec, "host-b", own="alpha") == (2, [
        f"the results folder {host.parent} is gone"])
    host.parent.mkdir()
    code, said = timed_record.take(host, rec, "host-b", own="alpha")
    assert code == 0 and said[0].startswith("nothing to take")
    host.mkdir()
    assert timed_record.take(host, rec, "host-b", own="alpha")[0] == 0


def test_collected_comes_from_the_file_whose_complete_run_is_later():
    mine = commit_file("m", SHA1, [run("c")], {}, ["old"], "a")
    theirs = commit_file("m", SHA1, [run("b")], {}, ["new"], "b")
    assert timed_record.merge_files(mine, theirs)["collected"] == ["new"]
    assert timed_record.merge_files(theirs, mine)["collected"] == ["new"]


def test_take_merges_while_its_parent_holds_the_run_lock(repo, host):
    put(host / f"{SHA1}.json", commit_file("host-b", SHA1, [run("a")], {}))
    lock = record_dir(repo) / ".run-lock"
    lock.parent.mkdir(parents=True)
    fd = os.open(lock, os.O_RDWR | os.O_CREAT)
    hold_lock(fd)
    try:
        code, _ = timed_record.take(host, record_dir(repo), "host-b", own="alpha")
    finally:
        os.close(fd)
    assert code == 0 and (record_dir(repo) / "host-b" / f"{SHA1}.json").is_file()


def test_the_record_and_the_tick_agree_on_the_tick_files_format():
    assert timed_record.TICK_FORMAT == tick.TICK_FORMAT


# --- show ------------------------------------------------------------------------------

def commits(root, n, *, days_ago=0):
    out = []
    when = int(time.time()) - days_ago * 86400
    for index in range(n):
        env = {**os.environ, "GIT_COMMITTER_DATE": f"{when + index} +0000",
               "GIT_AUTHOR_DATE": f"{when + index} +0000"}
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com",
                        "commit", "-q", "--allow-empty", "-m", f"c{index}"],
                       cwd=root, env=env, check=True)
        out.append(head(root))
    return out[::-1]


def result(outcome, started="r1", **kw):
    return {"outcome": outcome, "run": started, "reading": 1.0, "budget": 2.0,
            "unit": "ms", **kw}


def machine_file(rec, machine, sha, tests, *, runs=None, collected=None):
    runs = runs or [{"started": "r1", "slack": 1.0, "kind": "hand"}]
    put(rec / machine / f"{sha}.json",
        commit_file(machine, sha, runs, tests, collected, runs[-1]["started"]))


def shown(repo, rec, **kw):
    code, reports, _ = timed_show.show(repo, rec, "main", own="alpha", **kw)
    return code, {report["machine"]: report for report in reports}, reports


def test_each_machine_on_its_own_its_own_first_and_machine_picks_one(repo, rec):
    tip = commits(repo, 1)[0]
    machine_file(rec, "alpha", tip, {"t": {"1": result("passed")}}, collected=["t"])
    machine_file(rec, "host-b", tip, {"t": {"1": result("failed")}}, collected=["t"])
    code, by, reports = shown(repo, rec)
    assert [report["machine"] for report in reports] == ["alpha", "host-b"]
    assert by["alpha"]["verdict"] == 0 and by["host-b"]["verdict"] == 1 and code == 1
    assert shown(repo, rec, machine="alpha")[0] == 0


def test_no_complete_run_stays_out_of_the_exit_unless_a_counted_failure(repo, rec):
    tip = commits(repo, 1)[0]
    machine_file(rec, "alpha", tip, {"t": {"1": result("passed")}}, collected=["t"])
    machine_file(rec, "host-b", tip, {"t": {"1": result("not measured")}})
    code, by, _ = shown(repo, rec)
    assert by["host-b"]["verdict"] is None and code == 0
    lines = timed_show.render(list(by.values()), "main", tip, 7, "alpha")
    assert any("no complete run" in line for line in lines)
    machine_file(rec, "alpha", tip, {"t": {"1": result("failed")}})
    assert shown(repo, rec)[0] == 1
    machine_file(rec, "alpha", tip, {"t": {"1": result("passed")}})
    assert shown(repo, rec)[0] == 3


SCHED = [{"started": "r0", "slack": 3.1, "kind": "scheduled"}]


@pytest.mark.parametrize("factor, outcome, code", [
    ("3.1", "passed", 0), ("1", "passed", 0), ("4", "passed", 3),
    ("3.1", "failed", 1), ("4", "failed", 1), ("1", "failed", 3)])
def test_a_result_counts_against_the_machines_set_factor(repo, rec, factor, outcome, code):
    tip = commits(repo, 1)[0]
    machine_file(rec, "host-b", tip, {"t": {factor: result(outcome)}},
                 runs=[*SCHED, {"started": "r1", "slack": float(factor), "kind": "hand"}],
                 collected=["t"])
    got, by, _ = shown(repo, rec)
    assert by["host-b"]["set_factor"] == 3.1
    assert got == code


def test_with_no_scheduled_run_a_pass_at_2_is_marked_and_an_older_pass_at_1_counts(repo,
                                                                                   rec):
    old, tip = commits(repo, 2)[::-1]
    machine_file(rec, "alpha", old, {"t": {"1": result("passed", "r0")}}, collected=["t"])
    machine_file(rec, "alpha", tip, {"t": {"2": result("passed")}}, collected=["t"])
    code, by, _ = shown(repo, rec)
    row = by["alpha"]["tests"][0]
    assert by["alpha"]["set_factor"] == 1.0 and code == 0
    assert row["commit"] == old
    machine_file(rec, "alpha", old, {}, collected=["t"])
    code, by, _ = shown(repo, rec)
    assert code == 3 and by["alpha"]["tests"][0]["kept"] == [
        {"outcome": "passed", "slack": 2.0}]
    lines = timed_show.render(list(by.values()), "main", tip, 7, "alpha")
    assert any("passed at slack 2" in line for line in lines)


def test_the_walk_its_window_the_test_set_and_the_failure_range(repo, rec):
    gone = commits(repo, 1, days_ago=10)[0]
    first, passed, failed1, failed2 = commits(repo, 4)[::-1]
    machine_file(rec, "alpha", gone, {"t": {"1": result("failed")}}, collected=["t"])
    machine_file(rec, "alpha", passed, {"t": {"1": result("passed")},
                                         "old": {"1": result("passed")}},
                 collected=["t", "old"])
    machine_file(rec, "alpha", failed1, {"t": {"1": result("failed")}})
    machine_file(rec, "alpha", failed2, {"t": {"1": result("failed")}}, collected=["t"])
    assert gone not in timed_show.walk(repo, "main", 7)
    code, by, _ = shown(repo, rec)
    report = by["alpha"]
    assert code == 1 and [row["test"] for row in report["tests"]] == ["t"]
    row = report["tests"][0]
    assert (row["first_failed"], row["last_passed"]) == (failed1, passed)
    assert report["newest_commit"] == failed2 and report["behind"] == 0
    assert first


def test_show_prints_the_cause_after_no_reading(repo, rec, monkeypatch, capsys):
    tip = commits(repo, 1)[0]
    failure = ("the call failed\n"
               "E   AttributeError: module 'os' has no attribute 'getloadavg'\n"
               "tests\\test_page_ceilings.py:157: AttributeError")
    machine_file(rec, "alpha", tip, {
        "failed": {"1": result("failed", reading=None, budget=None, unit=None,
                                  failure=failure)},
        "plain": {"1": result("passed", reading=None, budget=None, unit=None)},
        "skipped": {"1": result("skipped", reading=None, budget=None, unit=None,
                                   reason="not on this platform")}},
        collected=["failed", "plain", "skipped"])
    _, by, _ = shown(repo, rec)
    rows = {row["test"]: row for row in by["alpha"]["tests"]}
    assert rows["failed"]["cause"] == (
        "AttributeError: module 'os' has no attribute 'getloadavg', "
        "tests\\test_page_ceilings.py:157")
    assert rows["skipped"]["cause"] == "not on this platform"
    assert rows["plain"]["cause"] is None
    text = "\n".join(timed_show.render(list(by.values()), "main", tip, 7, "alpha"))
    assert ("failed: failed, no reading (AttributeError: module 'os' has no attribute "
            "'getloadavg', tests\\test_page_ceilings.py:157), at") in text
    assert "skipped: skipped, no reading (not on this platform), at" in text
    assert "passed: plain, no reading, at" in text
    monkeypatch.setattr(timed_record.platform, "node", lambda: "alpha")
    monkeypatch.chdir(repo)
    assert timed_show.main(["--record-dir", str(rec), "--json"]) == 1
    body = json.loads(capsys.readouterr().out)
    json_rows = {row["test"]: row for row in body["machines"][0]["tests"]}
    assert json_rows["failed"]["cause"] == rows["failed"]["cause"]


#: A chained failure's text as pytest writes it (`report.longreprtext`), with the
#: separator line Python writes for each form of a chain.
CHAINED = """def test_chain():
        try:
>           helper()

test_chain.py:7: 
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 

    def helper():
>       raise KeyError("inner")
E       KeyError: 'inner'

test_chain.py:2: KeyError

{separator}

    def test_chain():
        try:
            helper()
        except KeyError as exc:
>           raise ValueError("outer") from exc
E           ValueError: outer

test_chain.py:9: ValueError"""


@pytest.mark.parametrize("separator", [
    "The above exception was the direct cause of the following exception:",
    "During handling of the above exception, another exception occurred:"])
def test_show_names_the_error_and_the_line_of_the_last_exception_of_a_chain(
        repo, rec, separator):
    tip = commits(repo, 1)[0]
    machine_file(rec, "alpha", tip, {
        "chained": {"1": result("failed", reading=None, budget=None, unit=None,
                                   failure=CHAINED.format(separator=separator))}},
        collected=["chained"])
    _, by, _ = shown(repo, rec)
    [row] = by["alpha"]["tests"]
    assert row["cause"] == "ValueError: outer, test_chain.py:9"


def test_each_machines_newest_tick_and_an_older_tick_version(repo, rec, monkeypatch):
    tip = commits(repo, 1)[0]
    machine_file(rec, "host-b", tip, {"t": {"1": result("passed")}}, collected=["t"])
    put(rec / "host-b" / "ticks" / "20261118T140000Z.json",
        tick_file(exit=2, failure="moxi-dev timed tick: host-b: lock failed: held"))
    put(rec / "host-b" / "ticks" / "20261118T150000Z.json",
        tick_file(exit=3, not_settled="differs README.md"))
    monkeypatch.setattr(tick, "TICK_VERSION", 2)
    _, by, _ = shown(repo, rec)
    lines = timed_show.render(list(by.values()), "main", tip, 7, "alpha")
    text = "\n".join(lines)
    assert "exit 3; not measured: tree not settled: differs README.md" in text
    assert "tick 1, this moxi-dev's 2; run schedule again on host-b" in text


def test_a_tick_of_version_5_is_marked_run_schedule_again(repo, rec):
    tip = commits(repo, 1)[0]
    machine_file(rec, "host-b", tip, {"t": {"1": result("passed")}}, collected=["t"])
    put(rec / "host-b" / "ticks" / "20261118T150000Z.json",
        tick_file(exit=3, not_settled="differs README.md", tick_version=5))
    _, by, _ = shown(repo, rec)
    text = "\n".join(timed_show.render(list(by.values()), "main", tip, 7, "alpha"))
    assert f"tick 5, this moxi-dev's {tick.TICK_VERSION}; run schedule again on host-b" in text


def test_the_strict_line_states_coverage(repo, rec):
    tip = commits(repo, 1)[0]
    machine_file(rec, "host-b", tip, {name: {"3.1": result("passed")} for name in "abc"},
                 runs=SCHED, collected=["a", "b", "c"])
    _, _, reports = shown(repo, rec)
    assert timed_show.strict_line("alpha", reports, tip).startswith(
        "no strict reading: alpha measured no timed test")
    machine_file(rec, "alpha", tip, {"a": {"1": result("passed")},
                                      "b": {"1": result("not measured")}},
                 collected=["a", "b", "c"])
    _, _, reports = shown(repo, rec)
    assert timed_show.strict_line("alpha", reports, tip) == (
        f"alpha's strict reading covers 1 of 3 tests on the walk to {tip[:12]}; "
        f"the other 2 are read only at the hosts' factors")


def test_the_strict_line_is_left_out_when_machine_names_another(repo, rec, monkeypatch,
                                                                capsys):
    tip = commits(repo, 1)[0]
    for name in ("alpha", "host-b"):
        machine_file(rec, name, tip, {"a": {"1": result("passed")}}, collected=["a"])
    monkeypatch.setattr(timed_record.platform, "node", lambda: "alpha")
    monkeypatch.chdir(repo)
    strict = f"alpha's strict reading covers 1 of 1 tests on the walk to {tip[:12]}"

    def read(*argv):
        assert timed_show.main(["--record-dir", str(rec), *argv]) == 0
        return capsys.readouterr().out

    assert strict not in read("--machine", "host-b")
    assert "no strict reading" not in read("--machine", "host-b")
    assert json.loads(read("--machine", "host-b", "--json"))["strict"] is None
    assert strict in read("--machine", "alpha")
    assert strict in read()
    assert json.loads(read("--json"))["strict"].startswith(strict)


def test_no_record_on_the_walk_exits_3(repo, rec):
    commits(repo, 1)
    assert shown(repo, rec)[0] == 3


# --- show --package --------------------------------------------------------------------

def two_packages(rec, tip):
    """alpha with a complete run, host-b with none; each holds a comms test that passed
    and a sessions test that failed."""
    machine_file(rec, "alpha", tip, {"c1": {"1": result("passed", package="comms")},
                                      "s1": {"1": result("failed", package="sessions")}},
                 collected=["c1", "s1"])
    machine_file(rec, "host-b", tip, {"c2": {"1": result("passed", package="comms")},
                                       "s2": {"1": result("failed", package="sessions")}})


def test_package_reads_only_its_own_tests_on_every_machine(repo, rec):
    tip = commits(repo, 1)[0]
    two_packages(rec, tip)
    assert shown(repo, rec)[0] == 1
    code, by, _ = shown(repo, rec, package="comms")
    assert [row["test"] for row in by["alpha"]["tests"]] == ["c1"]
    assert [row["test"] for row in by["host-b"]["tests"]] == ["c2"]
    # Another package's counted failure, on the machine with a complete run and on the
    # one without, leaves this package's exit 0.
    assert by["alpha"]["verdict"] == 0 and by["host-b"]["verdict"] is None and code == 0
    code, by, _ = shown(repo, rec, package="sessions")
    assert [row["test"] for row in by["alpha"]["tests"]] == ["s1"]
    assert by["alpha"]["verdict"] == 1 and by["host-b"]["verdict"] == 1 and code == 1


def test_package_reads_the_same_by_either_of_its_names(repo, rec):
    tip = commits(repo, 1)[0]
    two_packages(rec, tip)
    assert shown(repo, rec, package="moxi-comms") == shown(repo, rec, package="comms")


def test_a_package_name_naming_no_workspace_package_exits_2(repo, rec, monkeypatch, capsys):
    tip = commits(repo, 1)[0]
    two_packages(rec, tip)
    with pytest.raises(timed_show.ShowError, match="names no workspace package: nope"):
        shown(repo, rec, package="nope")
    monkeypatch.chdir(repo)
    assert timed_show.main(["--record-dir", str(rec), "--package", "nope"]) == 2
    assert capsys.readouterr().err == (
        "moxi-dev timed show: --package names no workspace package: nope\n")


def test_the_strict_line_counts_the_package_s_tests_alone(repo, rec):
    tip = commits(repo, 1)[0]
    machine_file(rec, "alpha", tip, {"c1": {"1": result("passed", package="comms")},
                                      "c2": {"1": result("not measured", package="comms")},
                                      "s1": {"1": result("passed", package="sessions")},
                                      "s2": {"1": result("passed", package="sessions")}},
                 collected=["c1", "c2", "s1", "s2"])
    _, _, reports = shown(repo, rec, package="comms")
    assert timed_show.strict_line("alpha", reports, tip, "comms") == (
        f"alpha's strict reading covers 1 of 2 tests on the walk to {tip[:12]}; "
        f"the other 1 are read only at the hosts' factors")


def test_a_package_with_no_collected_test_has_nothing_to_read(repo, rec):
    tip = commits(repo, 1)[0]
    two_packages(rec, tip)
    nothing = (f"turns has no timed test collected by a complete run on the walk to "
               f"{tip[:12]}; nothing to read")
    code, by, reports = shown(repo, rec, package="turns")
    assert code == 0 and all(not report["tests"] for report in reports)
    lines = timed_show.render(reports, "main", tip, 7, "alpha", package="turns")
    assert lines[1] == nothing
    assert not any(line.startswith("  passed") or line.startswith("  failed")
                   for line in lines)
    # With no complete run on any machine the record can't tell a package with no timed
    # test from one never measured.
    machine_file(rec, "alpha", tip, {"c1": {"1": result("passed", package="comms")}})
    code, _, reports = shown(repo, rec, package="turns")
    assert code == 3
    assert timed_show.strict_line("alpha", reports, tip, "turns") == nothing


def test_a_machine_s_newest_measured_commit_is_its_package_s_newest(repo, rec):
    old, tip = commits(repo, 2)[::-1]
    machine_file(rec, "alpha", old, {"c1": {"1": result("passed", package="comms")},
                                      "s1": {"1": result("passed", package="sessions")}},
                 collected=["c1", "s1"])
    # A hand run of another package alone at the tip.
    machine_file(rec, "alpha", tip, {"s1": {"1": result("passed", package="sessions")}})
    machine_file(rec, "host-b", tip, {"s2": {"1": result("passed", package="sessions")}},
                 collected=["s2"])
    _, by, _ = shown(repo, rec)
    assert (by["alpha"]["newest_commit"], by["alpha"]["behind"]) == (tip, 0)
    _, by, reports = shown(repo, rec, package="comms")
    assert (by["alpha"]["newest_commit"], by["alpha"]["behind"]) == (old, 1)
    assert (by["host-b"]["newest_commit"], by["host-b"]["behind"]) == (None, None)
    lines = timed_show.render(reports, "main", tip, 7, "alpha", package="comms")
    assert (f"alpha: set factor 1 | newest measured commit {old[:12]}, 1 commits behind"
            in lines)
    assert "host-b: set factor 1 | no result of comms on the walk" in lines
    # A package no machine has a result of, read from a machine with no record: the strict
    # line still picks a set among machines with no newest commit.
    _, _, reports = shown(repo, rec, package="turns")
    assert all(report["newest_commit"] is None for report in reports)
    assert timed_show.strict_line("gamma", reports, tip, "turns").startswith(
        "turns has no timed test collected by a complete run")

def test_json_carries_the_package(repo, rec, monkeypatch, capsys):
    tip = commits(repo, 1)[0]
    two_packages(rec, tip)
    monkeypatch.setattr(timed_record.platform, "node", lambda: "alpha")
    monkeypatch.chdir(repo)
    assert timed_show.main(["--record-dir", str(rec), "--package", "comms", "--json"]) == 0
    body = json.loads(capsys.readouterr().out)
    assert body["package"] == "comms"
    assert [row["test"] for row in body["machines"][0]["tests"]] == ["c1"]
    assert timed_show.main(["--record-dir", str(rec), "--json"]) == 1
    assert json.loads(capsys.readouterr().out)["package"] is None


def test_a_timed_run_keeps_its_temp_on_disk(repo, monkeypatch, capsys):
    """Its record is what checks, which keep their temp on disk, are held to."""
    from moxi_dev import temp

    linux = temp.Places(platform="linux", mountinfo=str(repo / "no-mountinfo"))
    monkeypatch.setattr(temp, "_PLACES", linux)
    stand = Stand(PLAN)
    assert go(repo, stand, env={"MOXI_TEST_TEMP": "ram"}).code == 0
    assert stand.sessions() and all(env["MOXI_TEST_TEMP"] == "disk"
                                    for _, _, env in stand.sessions())
    assert "moxi-dev timed: temp disk (ram asked; a check keeps its temp on disk)" \
        in capsys.readouterr().out
    bad = go(repo, Stand(PLAN), env={"MOXI_TEST_TEMP": "RAM"})
    assert bad.code == 2
    assert "MOXI_TEST_TEMP must be disk or ram" in capsys.readouterr().err


# --- a git that gives no answer ----------------------------------------------------------

@pytest.mark.parametrize("start", [
    ("rev-parse", "--show-toplevel"), ("rev-parse", "--path-format=absolute"),
    ("rev-parse", "HEAD"), ("status",)], ids=" ".join)
def test_a_tree_git_gives_no_answer_about_is_not_measured(repo, silent, capsys, start):
    silent(*start)
    stand = Stand(PLAN)
    assert go(repo, stand).code == 2 and stand.sessions() == []
    err = capsys.readouterr().err
    assert f"moxi-dev timed: git {' '.join(start)}" in err
    assert "git gave no answer in 600 seconds" in err


def test_a_tree_whose_changes_git_cannot_list_is_not_read_as_clean(repo):
    assert timed.find_tree(repo).dirty is False
    (repo / "new.txt").write_text("x\n")
    assert timed.find_tree(repo).dirty is True
    (repo / ".git" / "index").write_bytes(b"no index")
    with pytest.raises(timed.TimedError, match="^git status --porcelain -z: "):
        timed.find_tree(repo)


def test_only_git_s_word_makes_a_tree_one_outside_git(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    root = tmp_path / "synced"
    root.mkdir()
    write_workspace(root, LAYOUT)
    put(root / timed.TREE_TIMED_DIR / timed.COMMIT_JSON, {"commit": SHA1})
    tree = timed.find_tree(root)
    assert (tree.has_git, tree.commit) == (False, SHA1)
    assert timed.common_record_dir(root) is None
    monkeypatch.setattr(gitcalls, "TIMEOUT_S", 0)
    with pytest.raises(timed.TimedError, match="git gave no answer"):
        timed.find_tree(root)


def test_a_repository_git_refuses_to_read_is_not_a_tree_outside_git(repo):
    put(repo / timed.TREE_TIMED_DIR / timed.COMMIT_JSON, {"commit": SHA1})
    git(repo, "config", "core.repositoryformatversion", "99")
    with pytest.raises(timed.TimedError, match="^git rev-parse --show-toplevel: "):
        timed.find_tree(repo)
    with pytest.raises(timed.TimedError, match="^git rev-parse --path-format=absolute "):
        timed.common_record_dir(repo)


def test_the_record_s_verbs_say_a_silent_git_and_need_none_with_record_dir(
        repo, host, rec, monkeypatch, capsys):
    monkeypatch.chdir(repo)
    put(host / f"{SHA1}.json", commit_file("host-b", SHA1, [run("a")], {}))
    monkeypatch.setattr(gitcalls, "TIMEOUT_S", 0)
    assert timed.main(["show"]) == 2
    assert timed.main(["take", str(host), "--machine", "host-b"]) == 2
    err = capsys.readouterr().err
    assert err.count("git gave no answer in 0 seconds") == 2
    assert "moxi-dev timed show: git rev-parse" in err
    assert "moxi-dev timed take: git rev-parse" in err and "not in a git checkout" not in err
    assert timed.main(["take", str(host), "--machine", "host-b", "--record-dir",
                       str(rec)]) == 0
    assert (rec / "host-b" / f"{SHA1}.json").is_file()
    with pytest.raises(schedule.ScheduleError, match="git gave no answer"):
        schedule._lock(repo, repo, has_git=True)


def test_a_walk_git_cannot_read_says_why(repo, silent):
    with pytest.raises(timed_show.ShowError, match="^git log nosuch: fatal: "):
        timed_show.walk(repo, "nosuch", 7)
    silent("log")
    with pytest.raises(timed_show.ShowError,
                       match="^git log main: git gave no answer in 600 seconds$"):
        timed_show.walk(repo, "main", 7)
