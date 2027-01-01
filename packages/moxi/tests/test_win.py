"""moxi._win: private directories by access list, and Job Objects, a memory limit's among
them (Windows only).

Off Windows the import is checked, and `Job.start`'s order with the Win32 calls faked.
"""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import time

import pytest
from moxi_dev.testing import PROC_WAIT_S, timed_slack

from moxi import _win, files, proc

WINDOWS = pytest.mark.skipif(sys.platform != "win32", reason="Windows access lists and jobs")


def test_importing_the_module_loads_no_ctypes():
    code = "import sys, moxi._win; print('ctypes' in sys.modules)"
    done = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True,
                          check=True)
    assert done.stdout.strip() == "False"


def user():
    return _win._token_sid(_win._TOKEN_USER)


def icacls(path) -> str:
    return subprocess.run(["icacls", str(path)], capture_output=True, text=True,
                          check=True).stdout


@WINDOWS
def test_private_dir_makes_a_dir_only_this_user_can_use(tmp_path):
    target = tmp_path / "a" / "b"
    assert _win.private_dir(target) is None
    assert target.is_dir()
    assert _win._only_user(target, user())
    # One entry in the list, and nothing inherited from tmp_path's.
    entries = [line for line in icacls(target).splitlines()[:-1] if line.strip()]
    assert len(entries) == 1, entries
    assert "(I)" not in entries[0]


@WINDOWS
def test_each_missing_parent_of_a_private_dir_is_private_too(tmp_path):
    before = icacls(tmp_path)
    target = tmp_path / "a" / "b" / "c"
    _win.private_dir(target)
    for each in (tmp_path / "a", tmp_path / "a" / "b", target):
        assert _win._only_user(each, user()), each
    assert icacls(tmp_path) == before


@WINDOWS
def test_the_dirs_made_on_the_way_to_a_file_are_private(tmp_path):
    before = icacls(tmp_path)
    files.atomic_write(tmp_path / "a" / "b" / "f", "x")
    for each in (tmp_path / "a", tmp_path / "a" / "b"):
        assert _win._only_user(each, user()), each
    assert icacls(tmp_path) == before


@WINDOWS
def test_what_is_made_inside_a_private_dir_is_private_too(tmp_path):
    target = tmp_path / "p"
    _win.private_dir(target)
    (target / "inner").mkdir()
    (target / "f.txt").write_text("x")
    for inside in (target / "inner", target / "f.txt"):
        entries = [line for line in icacls(inside).splitlines()[:-1] if line.strip()]
        assert len(entries) == 1, entries


@WINDOWS
def test_an_existing_open_dir_of_ours_is_made_private(tmp_path):
    target = tmp_path / "open"
    target.mkdir()
    assert not _win._only_user(target, user())
    _win.private_dir(target)
    assert _win._only_user(target, user())


@WINDOWS
def test_a_second_call_on_a_private_dir_changes_nothing(tmp_path):
    target = tmp_path / "p"
    _win.private_dir(target)
    before = icacls(target)
    _win.private_dir(target)
    assert icacls(target) == before


@WINDOWS
def test_private_dir_refuses_a_file(tmp_path):
    target = tmp_path / "f"
    target.write_text("x")
    with pytest.raises(NotADirectoryError):
        _win.private_dir(target)


@WINDOWS
def test_files_private_dir_goes_through_the_access_list(tmp_path):
    made = files.private_dir(tmp_path / "d")
    assert _win._only_user(made, user())


# -- is_private's access-list reading (the judge runs anywhere) -------------------------

_ALLOWED, _DENIED, _UNKNOWN = 0, 1, 2
_INHERITED, _INHERIT_ONLY = 0x10, 0x08


@pytest.mark.parametrize("owner_ours, entries, expected", [
    (True, [(_ALLOWED, 0, 0x1F, True)], True),
    (True, [(_ALLOWED, _INHERITED, 0x1F, True)], True),
    (True, [(_ALLOWED, _INHERITED, 0x1F, False)], False),
    (True, [(_ALLOWED, _INHERIT_ONLY, 0x1F, False)], True),
    (True, [(_DENIED, 0, 0x1F, False)], True),
    (True, [(_ALLOWED, 0, 0, False)], True),
    (True, [], True),
    (True, None, False),
    (True, [(_UNKNOWN, 0, 0x1F, True)], False),
    (False, [(_ALLOWED, 0, 0x1F, True)], False),
    (True, [(_ALLOWED, 0, 0x1F, True), (_DENIED, 0, 0x1F, False)], True),
])
def test_is_private_judges_the_owner_and_each_granting_entry(owner_ours, entries, expected):
    assert _win._grants_only_user(owner_ours=owner_ours, entries=entries) is expected


@WINDOWS
def test_is_private_reads_a_private_dir_and_a_file_inside_it(tmp_path):
    target = tmp_path / "p"
    _win.private_dir(target)
    (target / "f.txt").write_text("x")
    assert _win.is_private(target)
    assert _win.is_private(target / "f.txt")
    assert files.is_private(target)


@WINDOWS
def test_is_private_refuses_a_list_widened_to_everyone(tmp_path):
    target = tmp_path / "p"
    _win.private_dir(target)
    subprocess.run(["icacls", str(target), "/grant", "*S-1-1-0:F"],
                   capture_output=True, text=True, check=True)
    assert not _win.is_private(target)


SLEEPER = [sys.executable, "-c", "import time; time.sleep(60)"]


@WINDOWS
def test_terminating_a_job_ends_its_processes():
    child = subprocess.Popen(SLEEPER)
    with _win.Job() as job:
        job.assign(child.pid)
        job.terminate(9)
        assert child.wait(timeout=30) == 9


@WINDOWS
def test_a_kill_on_close_job_ends_its_processes_when_closed():
    child = subprocess.Popen(SLEEPER)
    job = _win.Job(kill_on_close=True)
    job.assign(child.pid)
    time.sleep(0.2)
    assert child.poll() is None
    job.close()
    child.wait(timeout=30)


@WINDOWS
def test_a_plain_job_lets_its_processes_run_when_closed():
    child = subprocess.Popen(SLEEPER)
    try:
        job = _win.Job()
        job.assign(child.pid)
        job.close()
        time.sleep(0.5)
        assert child.poll() is None
    finally:
        child.kill()
        child.wait()


@WINDOWS
def test_a_watched_child_on_windows_ends_when_its_lifeline_closes():
    child = proc.spawn(SLEEPER, lifeline="watch")
    assert isinstance(child.lifeline, _win.Job)
    time.sleep(0.2)
    child.lifeline.close()
    child.wait(timeout=30)


# Starts a grandchild that sleeps, prints its pid and sleeps too. The interpreter itself,
# not a venv's launcher, so the job holds no other process.
_PARENT = [getattr(sys, "_base_executable", None) or sys.executable, "-c",
           "import subprocess, sys, time\n"
           "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
           "print(child.pid, flush=True)\n"
           "time.sleep(60)\n"]


@WINDOWS
def test_pids_lists_the_processes_the_job_holds():
    with _win.Job(kill_on_close=True) as job:
        child = job.start(_PARENT, stdout=subprocess.PIPE, text=True)
        try:
            grandchild = int(child.stdout.readline())
            assert {child.pid, grandchild} <= set(job.pids())
        finally:
            job.terminate()
            child.wait(timeout=PROC_WAIT_S)
            child.stdout.close()


@WINDOWS
def test_end_returns_once_every_process_of_the_job_is_gone():
    handles = []
    with _win.Job(kill_on_close=True) as job:
        child = job.start(_PARENT, stdout=subprocess.PIPE, text=True)
        try:
            grandchild = int(child.stdout.readline())
            handles = [_win.wait_handle(child.pid), _win.wait_handle(grandchild)]
            assert None not in handles

            ended = job.end(PROC_WAIT_S, 7)

            # Looked at at once: a terminated process lives on for some milliseconds.
            assert [_win.wait_process(handle, 0) for handle in handles] == [True, True]
            assert ended.gone and ended == ((), (), None)
            assert child.wait(timeout=PROC_WAIT_S) == 7
        finally:
            job.terminate()
            child.wait(timeout=PROC_WAIT_S)
            child.stdout.close()
            for handle in handles:
                if handle is not None:
                    _win.close_handle(handle)


@WINDOWS
def test_end_on_an_empty_job_returns_gone():
    with _win.Job() as job:
        assert job.end(PROC_WAIT_S).gone


# -- named jobs, their accounting, a suspended start and the priority class ---------------

def _job_unbound():
    """A `Job` made without the Win32 calls, for the parts that run on every system."""
    job = object.__new__(_win.Job)
    job._handle = None
    return job


class _FakeChild:
    def __init__(self, args, **kwargs):
        self.args, self.kwargs = args, kwargs
        self.pid = 4242
        self.killed = self.waited = False

    def kill(self):
        self.killed = True

    def wait(self, timeout=None):
        self.waited = True
        return 1


def test_start_creates_the_process_suspended_and_places_it_before_resuming(monkeypatch):
    made, order = [], []
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: made.append(_FakeChild(*a, **k))
                        or made[-1])
    job = _job_unbound()
    monkeypatch.setattr(job, "assign", lambda pid: order.append(("assign", pid)))
    monkeypatch.setattr(_win, "_resume", lambda pid: order.append(("resume", pid)))
    child = job.start(["prog", "arg"], creationflags=0x08000000, cwd="here")
    assert child is made[0]
    assert child.kwargs == {"creationflags": 0x08000000 | 0x4, "cwd": "here"}
    assert order == [("assign", 4242), ("resume", 4242)]
    assert not child.killed


@pytest.mark.parametrize("failing", ["assign", "resume"])
def test_a_start_that_cannot_place_or_resume_ends_the_process_and_raises(monkeypatch,
                                                                         failing):
    made = []
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: made.append(_FakeChild(*a, **k))
                        or made[-1])
    job = _job_unbound()

    def refuse(pid):
        raise OSError(f"{failing} refused")

    monkeypatch.setattr(job, "assign", refuse if failing == "assign" else lambda pid: None)
    monkeypatch.setattr(_win, "_resume", refuse if failing == "resume" else lambda pid: None)
    with pytest.raises(OSError, match=f"{failing} refused"):
        job.start(["prog"])
    assert made[0].killed and made[0].waited


BURN = "import time\nend = time.process_time() + {s}\nwhile time.process_time() < end: pass\n"


@WINDOWS
def test_a_named_job_is_read_by_name_from_a_child_inside_it():
    name = f"Local\\moxi-test-{os.getpid()}-read"
    code = (BURN.format(s=0.3)
            + f"from moxi import _win\nprint(_win.job_cpu_s({name!r}))\n")
    with _win.Job(name=name, kill_on_close=True) as job:
        child = job.start([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
        out, _ = child.communicate(timeout=60)
    assert child.returncode == 0
    assert float(out) >= 0.25


@WINDOWS
def test_job_cpu_s_refuses_a_job_this_process_is_not_in():
    name = f"Local\\moxi-test-{os.getpid()}-outside"
    with _win.Job(name=name), pytest.raises(OSError, match="not in the job"):
        _win.job_cpu_s(name)


@WINDOWS
def test_job_cpu_s_refuses_a_name_no_job_has():
    with pytest.raises(OSError):
        _win.job_cpu_s(f"Local\\moxi-test-{os.getpid()}-none")


@WINDOWS
def test_cpu_s_counts_a_grandchild_that_ended_and_one_still_running():
    burn = BURN.format(s=0.5)
    code = ("import subprocess, sys, time\n"
            f"subprocess.run([sys.executable, '-c', {burn!r}], check=True)\n"
            f"running = subprocess.Popen([sys.executable, '-c', {burn + 'time.sleep(60)'!r}])\n"
            "print('ready', flush=True)\n"
            "running.wait()\n")
    with _win.Job(kill_on_close=True) as job:
        child = job.start([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
        assert child.stdout.readline().strip() == "ready"
        deadline = time.monotonic() + 30
        while job.cpu_s() < 0.9 and time.monotonic() < deadline:
            time.sleep(0.1)
        assert job.cpu_s() >= 0.9
        job.terminate()
        child.wait(timeout=30)


@WINDOWS
def test_a_second_job_with_a_name_in_use_raises():
    name = f"Local\\moxi-test-{os.getpid()}-twice"
    with _win.Job(name=name), pytest.raises(FileExistsError):
        _win.Job(name=name)


@WINDOWS
def test_start_gives_a_process_inside_the_job_that_runs_to_its_end():
    name = f"Local\\moxi-test-{os.getpid()}-start"
    code = f"from moxi import _win\n_win.job_cpu_s({name!r})\nprint('in')\n"
    with _win.Job(name=name, kill_on_close=True) as job:
        child = job.start([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
        out, _ = child.communicate(timeout=60)
    assert (child.returncode, out.strip()) == (0, "in")


@WINDOWS
@pytest.mark.parametrize(("priority", "said"), [
    ("NORMAL_PRIORITY_CLASS", "False"),
    ("BELOW_NORMAL_PRIORITY_CLASS", "True"),
])
def test_is_below_normal_reads_this_process_priority_class(priority, said):
    code = "from moxi import _win\nprint(_win.is_below_normal())"
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          check=True, creationflags=getattr(subprocess, priority))
    assert done.stdout.strip() == said


# -- a job with a memory limit ---------------------------------------------------------------

#: Starts a child that allocates in 16 MiB steps until a commit fails, catches the failure,
#: touches `caught`, and sleeps holding what it has; the root sleeps too.
CATCHER = """\
import subprocess, sys, time
caught = sys.argv[1]
if len(sys.argv) == 2:
    subprocess.Popen([sys.executable, __file__, caught, "child"])
    time.sleep(60)
held = []
try:
    while True:
        held.append(bytearray(16 << 20))
except MemoryError:
    open(caught, "w").close()
time.sleep(60)
"""


def job_plan():
    from moxi import _cap

    return _cap.CapPlan(_cap.Cap(128), "job", "Windows: a job object")


def wait_for(path, seconds: float) -> None:
    deadline = time.monotonic() + seconds
    while not path.exists():
        assert time.monotonic() < deadline, f"{path.name} did not appear"
        time.sleep(0.02)


#: Seconds from the refused commit to the job's end.
END_AT_LIMIT_S = 2.0


def commit_past_the_limit(tmp_path) -> float:
    """Run the catcher under a capped `spawn`: the job ends whole at its limit, by its
    memory limit, and leaves a process outside it running. Returns the seconds from the
    refused commit to the end."""
    script = tmp_path / "catcher.py"
    script.write_text(CATCHER)
    caught = tmp_path / "caught"
    outside = subprocess.Popen(SLEEPER)
    try:
        child = proc.spawn([sys.executable, str(script), str(caught)], cap=job_plan())
        assert child.cap_job is not None
        wait_for(caught, 60)
        hit = time.monotonic()
        assert child.wait(timeout=5 * END_AT_LIMIT_S) == _win.MEMORY_EXIT
        took = time.monotonic() - hit
        assert child.cap_job.memory_ended
        assert outside.poll() is None
    finally:
        outside.kill()
        outside.wait()
    return took


@WINDOWS
def test_a_run_job_ends_whole_when_a_child_commits_past_its_limit(tmp_path):
    took = commit_past_the_limit(tmp_path)
    assert took < 5 * END_AT_LIMIT_S, took


@WINDOWS
@pytest.mark.timed
def test_a_run_job_ends_whole_when_a_child_commits_past_its_limit_in_time(
        tmp_path, timed_reading):
    took = commit_past_the_limit(tmp_path)
    timed_reading(took, END_AT_LIMIT_S, "s")
    assert took < END_AT_LIMIT_S * timed_slack(), took


#: Starts a child at once, as a venv's `python.exe` starts the real interpreter, and
#: waits for it; the child writes what `capped_here` reads in it to the file argv[1].
LAUNCHER = """\
import subprocess, sys
subprocess.run([sys.executable, "-c",
                "import sys; from moxi import proc; held = proc.capped_here(); "
                "open(sys.argv[1], 'w').write(f'{held.backend} {held.kind} {held.max_mib}')",
                sys.argv[1]], check=True)
"""


@WINDOWS
@pytest.mark.parametrize("lifeline", ["stdin", "fd", "watch", "detached"])
def test_a_capped_spawns_child_runs_only_once_it_is_in_its_jobs(tmp_path, monkeypatch,
                                                              lifeline):
    """A capped `spawn` puts its child in each job while it is still suspended, so what it
    starts at once is inside the cap's job too."""
    import psutil

    def status(pid: int) -> str:
        # A thread created suspended reads running until it is first scheduled and takes
        # its suspend in the kernel, before it runs any of its own code.
        deadline = time.monotonic() + PROC_WAIT_S
        while True:
            try:
                now = psutil.Process(pid).status()
            except psutil.NoSuchProcess:
                return "ended"
            if now != psutil.STATUS_RUNNING or time.monotonic() > deadline:
                return now
            time.sleep(0.01)

    put = []
    assign = _win.Job.assign

    def watched_assign(job, pid):
        put.append((pid, status(pid)))
        assign(job, pid)

    monkeypatch.setattr(_win.Job, "assign", watched_assign)
    read = tmp_path / "read"
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)}
    argv = [sys._base_executable, "-c", LAUNCHER, str(read)]
    if lifeline == "detached":
        pid = proc.spawn(argv, detached=True, env=env, cap=job_plan())
        deadline = time.monotonic() + PROC_WAIT_S
        while (code := proc.status(pid)) is None:
            assert time.monotonic() < deadline, "the capped child did not end"
            time.sleep(0.02)
    else:
        child = proc.spawn(argv, lifeline=lifeline, env=env, cap=job_plan())
        pid = child.pid
        code = child.wait(timeout=PROC_WAIT_S)
    assert put, "the child was put in no job"
    assert put == [(pid, psutil.STATUS_STOPPED)] * len(put)
    assert code == 0
    assert read.read_text() == "job run 128"


@WINDOWS
def test_a_capped_runs_job_reads_its_limit_inside():
    code = ("from moxi import proc; held = proc.capped_here(); "
            "print(held.backend, held.kind, held.max_mib)")
    done = proc.run([sys.executable, "-c", code], timeout_s=60, cap=job_plan())
    assert done.stdout.decode().split() == ["job", "run", "128"], done.stderr.decode()


class _JobApi:
    """The Win32 calls `cap_job_limit` makes, faked: the caller is in every job but those
    `outside` holds, `named` maps the job names that open to their handles, and `cells`
    the cell names that open to the pid each holds."""

    ctypes = ctypes

    class w:  # noqa: N801 -- stands in for ctypes.wintypes
        BOOL = ctypes.c_int

    def __init__(self, named: dict[str, int], cells: dict[str, int] | None = None,
                 outside: tuple[int, ...] = ()):
        self.named = named
        self.cells = {name: ctypes.c_uint32(pid) for name, pid in (cells or {}).items()}
        self.outside = outside
        self.cell_handles: dict[int, str] = {}

    def GetCurrentProcess(self):  # noqa: N802 -- the Win32 name
        return -1

    def IsProcessInJob(self, process, handle, out):  # noqa: N802 -- the Win32 name
        out._obj.value = 0 if handle in self.outside else 1
        return 1

    def OpenJobObjectW(self, access, inherit, name):  # noqa: N802 -- the Win32 name
        return self.named.get(name, 0)

    def OpenFileMappingW(self, access, inherit, name):  # noqa: N802 -- the Win32 name
        if name not in self.cells:
            return 0
        handle = 1000 + len(self.cell_handles)
        self.cell_handles[handle] = name
        return handle

    def MapViewOfFile(self, cell, access, high, low, size):  # noqa: N802 -- the Win32 name
        return ctypes.addressof(self.cells[self.cell_handles[cell]])

    def UnmapViewOfFile(self, view):  # noqa: N802 -- the Win32 name
        return 1

    def CloseHandle(self, handle):  # noqa: N802 -- the Win32 name
        return 1


def test_a_process_a_run_cap_put_straight_in_its_job_reads_a_run(monkeypatch):
    # No launcher between: the process's own job is the run cap's job named for it.
    run_job = 11
    api = _JobApi({_win.cap_job_name("run", os.getpid()): run_job})
    monkeypatch.setattr(_win, "_bind", lambda: api)
    limits = {None: 128 << 20, run_job: 128 << 20}
    monkeypatch.setattr(_win, "_job_limit", lambda handle: limits.get(handle))
    assert _win.cap_job_limit([]) == ("run", 128 << 20)


def test_a_process_under_a_launcher_reads_its_ancestors_cap_job(monkeypatch):
    # A launcher's own job, with no limit, sits inside the cap's job named for the launcher.
    job = 12
    api = _JobApi({_win.cap_job_name("job", 4242): job})
    monkeypatch.setattr(_win, "_bind", lambda: api)
    monkeypatch.setattr(_win, "_job_limit", lambda handle: {job: 256 << 20}.get(handle))
    assert _win.cap_job_limit([4242]) == ("job", 256 << 20)
    monkeypatch.setattr(_win, "_job_limit", lambda handle: 64 << 20 if handle is None else None)
    assert _win.cap_job_limit([4242]) == ("", 64 << 20)


def test_a_child_of_a_capped_runs_root_in_the_same_job_reads_a_run(monkeypatch):
    # The root, 4242, started this process with no launcher between: its own job is the
    # run cap's job, which is named for the root.
    run_job = 13
    api = _JobApi({_win.cap_job_name("run", 4242): run_job})
    monkeypatch.setattr(_win, "_bind", lambda: api)
    limits = {None: 128 << 20, run_job: 128 << 20}
    monkeypatch.setattr(_win, "_job_limit", lambda handle: limits.get(handle))
    assert _win.cap_job_limit([4242, 99]) == ("run", 128 << 20)


def test_a_job_with_a_limit_of_its_own_inside_a_cap_job_is_the_nearer(monkeypatch):
    run_job = 14
    api = _JobApi({_win.cap_job_name("run", 4242): run_job})
    monkeypatch.setattr(_win, "_bind", lambda: api)
    limits = {None: 64 << 20, run_job: 128 << 20}
    monkeypatch.setattr(_win, "_job_limit", lambda handle: limits.get(handle))
    assert _win.cap_job_limit([4242]) == ("", 64 << 20)


def test_a_process_whose_parent_has_ended_reads_its_runs_job_through_the_cell(monkeypatch):
    # The root, 4242, started 99, which started this process and ended, so the walk of
    # parents stops at 99; the root's cell, named in the environment, holds 4242.
    from moxi import _cap

    run_job, cell = 15, "Local\\moxi-cap-root-1-ab"
    api = _JobApi({_win.cap_job_name("run", 4242): run_job}, cells={cell: 4242})
    monkeypatch.setattr(_win, "_bind", lambda: api)
    limits = {None: 128 << 20, run_job: 128 << 20}
    monkeypatch.setattr(_win, "_job_limit", lambda handle: limits.get(handle))
    monkeypatch.setattr(proc, "_windows_parents", lambda: {os.getpid(): 99})
    system = _cap.System(env={_cap.CAP_JOB_ENV: cell}, platform="win32")
    held = _cap.capped_here(system=system)
    assert (held.backend, held.kind, held.max_mib) == ("job", "run", 128)


def test_a_cell_whose_job_does_not_hold_the_process_is_passed_over(monkeypatch):
    # The cell names a root whose job this process left; the walk still finds the
    # ancestor's job, and with neither, the own job answers.
    root_job, ancestor_job, cell = 16, 17, "Local\\moxi-cap-root-1-cd"
    api = _JobApi({_win.cap_job_name("run", 4242): root_job,
                   _win.cap_job_name("job", 77): ancestor_job},
                  cells={cell: 4242}, outside=(root_job,))
    monkeypatch.setattr(_win, "_bind", lambda: api)
    limits = {None: 256 << 20, root_job: 128 << 20, ancestor_job: 256 << 20}
    monkeypatch.setattr(_win, "_job_limit", lambda handle: limits.get(handle))
    assert _win.cap_job_limit([77], cell) == ("job", 256 << 20)
    assert _win.cap_job_limit([], cell) == ("", 256 << 20)
    assert _win.cap_job_limit([77], "Local\\moxi-cap-root-no-such") == ("job", 256 << 20)


def test_a_cap_roots_cell_name_is_new_each_time():
    first, second = _win.cap_root_name(), _win.cap_root_name()
    assert first.startswith(f"Local\\moxi-cap-root-{os.getpid()}-")
    assert first != second


#: Prints what `capped_here` reads here, then the same from a child this process starts
#: with no launcher between.
READ_KIND = """\
import subprocess, sys
from moxi import proc
held = proc.capped_here()
print(held.backend, held.kind, held.max_mib, flush=True)
subprocess.run([sys.executable, "-c", "from moxi import proc; held = proc.capped_here(); "
                "print(held.backend, held.kind, held.max_mib)"], check=True)
"""


@WINDOWS
def test_a_capped_runs_root_and_its_child_both_read_a_run_inside():
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)}
    done = proc.run([sys._base_executable, "-c", READ_KIND], timeout_s=60, cap=job_plan(),
                    env=env)
    assert done.stdout.decode().split() == ["job", "run", "128"] * 2, done.stderr.decode()


@WINDOWS
def test_a_capped_run_started_without_a_launcher_reads_its_kind_inside():
    code = ("from moxi import proc; held = proc.capped_here(); "
            "print(held.backend, held.kind, held.max_mib)")
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)}
    done = proc.run([sys._base_executable, "-c", code], timeout_s=60, cap=job_plan(),
                    env=env)
    assert done.stdout.decode().split() == ["job", "run", "128"], done.stderr.decode()


#: The root prints what `capped_here` reads in it, starts a child that starts a grandchild
#: and ends, and waits for the grandchild's `done` file; the grandchild waits for its
#: parent to end, then prints its own read. Each runs with no launcher between.
ORPHAN = """\
import os, subprocess, sys, time
from pathlib import Path
from moxi import proc

def read():
    held = proc.capped_here()
    return f"{held.backend} {held.kind} {held.max_mib}"

step, done = sys.argv[1], Path(sys.argv[2])
if step == "root":
    print(read(), flush=True)
    subprocess.run([sys.executable, __file__, "child", str(done)], check=True)
    deadline = time.monotonic() + 30
    while not done.exists() and time.monotonic() < deadline:
        time.sleep(0.05)
elif step == "child":
    subprocess.Popen([sys.executable, __file__, "grandchild", str(done), str(os.getpid())])
else:
    parent = int(sys.argv[3])
    while proc.identity(parent) is not None:
        time.sleep(0.05)
    print(read(), flush=True)
    done.touch()
"""


@WINDOWS
def test_a_grandchild_whose_parent_has_ended_reads_its_runs_kind_inside(tmp_path):
    script = tmp_path / "orphan.py"
    script.write_text(ORPHAN)
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)}
    done = proc.run([sys._base_executable, str(script), "root", str(tmp_path / "done")],
                    timeout_s=60, cap=job_plan(), env=env)
    assert done.stdout.decode().split() == ["job", "run", "128"] * 2, done.stderr.decode()


def test_a_cap_jobs_name_carries_its_kind_and_pid():
    assert _win.cap_job_name("run", 42) == "Local\\moxi-cap-run-42"
    assert _win.cap_job_name("job", 7) == "Local\\moxi-cap-job-7"
    with pytest.raises(ValueError):
        _win.cap_job_name("pane", 7)


#: Spawns a capped sleeper, prints its pid, and sleeps holding its job.
MAKER = """\
import sys
from moxi import _cap, proc
plan = _cap.CapPlan(_cap.Cap(128), "job", "Windows: a job object")
child = proc.spawn([sys.executable, "-c", "import time; time.sleep(60)"], cap=plan)
print(child.pid, flush=True)
import time
time.sleep(60)
"""


@WINDOWS
def test_a_capped_jobs_processes_end_with_its_maker():
    maker = subprocess.Popen([sys.executable, "-c", MAKER], stdout=subprocess.PIPE, text=True)
    try:
        held = proc.identity(int(maker.stdout.readline()))
        assert held is not None and proc.alive(held)
        maker.kill()  # TerminateProcess
        maker.wait(timeout=10)
        ended = time.monotonic()
        while proc.alive(held):
            assert time.monotonic() - ended < 2.0, "the capped child outlived its maker"
            time.sleep(0.02)
    finally:
        maker.kill()
        maker.wait()
