"""moxi._win: private directories by access list, and Job Objects (Windows only).

Off Windows the import is checked, and `Job.start`'s order with the Win32 calls faked.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time

import pytest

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


@WINDOWS
def test_a_process_started_suspended_runs_only_once_resumed(tmp_path):
    marker = tmp_path / "ran"
    code = f"open({str(marker)!r}, 'w').close()"
    child = subprocess.Popen([sys.executable, "-c", code],
                             creationflags=_win.CREATE_SUSPENDED)
    try:
        time.sleep(1.0)
        assert not marker.exists()
        assert child.poll() is None
        _win.resume_process(child.pid)
        assert child.wait(timeout=30) == 0
        assert marker.exists()
    finally:
        if child.poll() is None:
            child.kill()
            child.wait()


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
