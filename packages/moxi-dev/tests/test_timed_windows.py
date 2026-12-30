"""The timed mode on Windows, with real Job Objects, locks and processes (Windows only).

Each test here runs only on Windows; the same mechanisms are tested with stand-ins on
every system in `test_timed_gate.py`, `test_timed.py` and `test_timed_tick.py`.
"""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import psutil
import pytest

from moxi import _win
from moxi_dev import schedule, testing, tick, timed

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows jobs and locks")

#: Loads the core's `_win.py` by path, as the tick loads its copy, in an interpreter that
#: may have no `moxi` installed.
LOAD_WIN = (
    "import importlib.util, sys\n"
    "spec = importlib.util.spec_from_file_location('tick_win', sys.argv[1])\n"
    "win = importlib.util.module_from_spec(spec)\n"
    "spec.loader.exec_module(win)\n"
)


def job_name(tag):
    return f"Local\\moxi-dev-test-{os.getpid()}-{tag}-{time.monotonic_ns()}"


def is_running(pid):
    """Whether the process `pid` still runs (`GetExitCodeProcess` reads 259, still
    active)."""
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel32.OpenProcess(0x1000, False, pid)  # noqa: FBT003 -- Win32 API arguments are positional
    if not handle:
        return False
    try:
        code = wintypes.DWORD()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return False
        return code.value == 259
    finally:
        kernel32.CloseHandle(handle)


def test_a_session_through_a_venv_launcher_is_in_its_job_ten_runs_of_ten(tmp_path):
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(tmp_path / "venv")],
                   check=True, timeout=120)
    python = tmp_path / "venv" / "Scripts" / "python.exe"
    code = LOAD_WIN + "print(win.job_cpu_s(sys.argv[2]) >= 0)\n"
    for n in range(10):
        name = job_name(f"launcher-{n}")
        with _win.Job(name=name, kill_on_close=True) as job:
            child = job.start([str(python), "-c", code, _win.__file__, name],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            out, err = child.communicate(timeout=60)
        assert child.returncode == 0 and out.strip() == "True", (n, err)


BURN = ("import time\n"
        "end = time.process_time() + 1.0\n"
        "while time.process_time() < end:\n"
        "    pass\n")

GAUGE = (
    "import json, subprocess, sys\n"
    "from moxi_dev.testing import Gauge\n"
    "gauge = Gauge('systimes', job=sys.argv[1])\n"
    "start = gauge.read()\n"
    "subprocess.run([sys.executable, '-c', sys.argv[2]], check=True)\n"
    "end = gauge.read()\n"
    "print(json.dumps({'start': [start.busy, start.total, start.own_s],\n"
    "                  'end': [end.busy, end.total, end.own_s], 'cpus': end.cpus,\n"
    "                  'other': gauge.other(start, end)}))\n"
)


def test_the_gauge_end_to_end_counts_a_burning_child_in_the_job_as_its_own():
    name = job_name("gauge")
    with _win.Job(name=name, kill_on_close=True) as job:
        child = job.start([sys.executable, "-c", GAUGE, name, BURN],
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        out, err = child.communicate(timeout=120)
    assert child.returncode == 0, err
    seen = json.loads(out)
    (busy0, total0, own0), (busy1, total1, own1) = seen["start"], seen["end"]
    assert own1 - own0 >= 0.8
    per_cpu = (total1 - total0) / seen["cpus"]
    assert seen["other"] == pytest.approx(max(0.0, busy1 - busy0 - (own1 - own0)) / per_cpu)
    assert seen["other"] <= (busy1 - busy0) / per_cpu - 0.8 / per_cpu + 1e-9


def test_get_system_times_rises_with_one_busy_child():
    child = subprocess.Popen([sys.executable, "-c", "while True:\n    pass\n"])
    try:
        time.sleep(0.3)
        idle0, kernel0, user0 = testing._system_times()
        time.sleep(1.0)
        idle1, kernel1, user1 = testing._system_times()
    finally:
        child.kill()
        child.wait()
    busy = (kernel1 - idle1 + user1) - (kernel0 - idle0 + user0)
    per_cpu = ((kernel1 + user1) - (kernel0 + user0)) / (os.cpu_count() or 1)
    assert busy / per_cpu >= 0.5


#: Runs `timed.lock_run` on the lock `sys.argv[1]` with the token `sys.argv[2]`.
HAND_OFF = (
    "import sys\n"
    "from pathlib import Path\n"
    "from moxi_dev import timed\n"
    "try:\n"
    "    timed.lock_run(Path(sys.argv[1]), {timed.TIMED_LOCK_TOKEN_ENV: sys.argv[2]})\n"
    "except timed.TimedError as exc:\n"
    "    print(f'refused: {exc}')\n"
    "    sys.exit(2)\n"
    "print('goes on')\n"
)


def hand_off(lock, token):
    return subprocess.run([sys.executable, "-c", HAND_OFF, str(lock), token],
                          capture_output=True, text=True, timeout=60, check=False)


def test_the_hand_off_between_two_real_processes(tmp_path):
    lock = tmp_path / ".run-lock"
    fd = os.open(lock, os.O_RDWR | os.O_CREAT)
    try:
        token = tick._lock_with_token(fd)
        held = hand_off(lock, token)
        assert held.returncode == 0 and held.stdout.strip() == "goes on", held.stderr
        other = hand_off(lock, "f" * 32)
        assert other.returncode == 2
        assert "the run lock is held, but not by the tick that started this run" in other.stdout
        tick._unlock(fd)
        free = hand_off(lock, token)
        assert free.returncode == 2
        assert "no tick holds the run lock" in free.stdout
    finally:
        os.close(fd)


HOLDER = (
    "import os, sys\n"
    "from moxi_dev import tick\n"
    "fd = os.open(sys.argv[1], os.O_RDWR | os.O_CREAT)\n"
    "print(tick._lock_with_token(fd), flush=True)\n"
    "sys.stdin.readline()\n"
)


def test_the_run_lock_is_free_once_its_holder_exits(tmp_path):
    import msvcrt

    lock = tmp_path / ".run-lock"
    holder = subprocess.Popen([sys.executable, "-c", HOLDER, str(lock)], text=True,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    token = holder.stdout.readline().strip()
    assert hand_off(lock, token).returncode == 0
    holder.communicate("\n", timeout=60)
    fd = os.open(lock, os.O_RDWR)
    try:
        deadline = time.monotonic() + 10
        while True:
            try:
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                break
            except OSError:
                assert time.monotonic() < deadline, "the lock outlived its holder"
                time.sleep(0.1)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    finally:
        os.close(fd)
    assert hand_off(lock, token).returncode == 2


@contextlib.contextmanager
def normal_priority():
    """This process at the normal priority class for the block, as a scheduled tick starts.
    A CI runner may start the tests below normal, which the tick refuses to run under."""
    me = psutil.Process()
    before = me.nice()
    if _win.is_below_normal():
        me.nice(psutil.NORMAL_PRIORITY_CLASS)
    try:
        assert not _win.is_below_normal(), "Windows kept this process below normal priority"
        yield
    finally:
        me.nice(before)


#: The run a cut tick starts: it starts a grandchild that sleeps, writes both pids, and
#: sleeps itself past the bound.
SLEEPER = (
    "import json, subprocess, sys, time\n"
    "grandchild = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)'])\n"
    "with open(sys.argv[1], 'w') as fh:\n"
    "    json.dump({'run': __import__('os').getpid(), 'grandchild': grandchild.pid}, fh)\n"
    "time.sleep(600)\n"
)


def test_a_real_tick_ends_its_run_and_the_runs_grandchild_at_the_bound(tmp_path,
                                                                       monkeypatch):
    run_dir = tmp_path / "run"
    (run_dir / "tree").mkdir(parents=True)
    shutil.copy2(_win.__file__, run_dir / tick.TICK_WIN)
    settings = tick.Settings(run_dir, {
        "format": tick.SCHEDULE_FORMAT, "machine": "host-a", "source": str(tmp_path),
        "has_git": False, "record_dir": str(tmp_path / "rec"), "uv": sys.executable,
        "git": None, "python": sys.executable})
    pids = tmp_path / "pids.json"
    monkeypatch.setattr(tick, "RUN_BOUND_S", 5.0)
    monkeypatch.setattr(tick.Tick, "run_cmd",
                        lambda self: [sys.executable, "-c", SLEEPER, str(pids)])
    run = tick.Tick(settings, by_hand=True, slack=1)
    run.token = "0" * 32
    began = time.monotonic()
    with normal_priority():
        run.run()
    assert time.monotonic() - began < 30
    assert run.cut and run.run_exit == 1
    started = json.loads(pids.read_text())
    deadline = time.monotonic() + 10
    while any(is_running(pid) for pid in started.values()):
        assert time.monotonic() < deadline, started
        time.sleep(0.1)


def test_a_real_scheduled_tick_whose_run_exits_3_exits_0_and_keeps_the_3(
        tmp_path, monkeypatch):
    run_dir = tmp_path / "run"
    (run_dir / "tree").mkdir(parents=True)
    shutil.copy2(_win.__file__, run_dir / tick.TICK_WIN)
    record_dir = tmp_path / "rec"
    settings = tick.Settings(run_dir, {
        "format": tick.SCHEDULE_FORMAT, "machine": "host-a", "source": str(tmp_path),
        "has_git": False, "record_dir": str(record_dir), "uv": sys.executable,
        "git": None, "python": sys.executable})
    summary = ("moxi-dev timed: commit 0123456789ab on host-a | passed 1, failed 0, "
               "skipped 0, not measured 7 | total 1.0 s | exit 3")
    monkeypatch.setattr(tick.Tick, "run_cmd",
                        lambda self: [sys.executable, "-c",
                                      f"print({summary!r}, flush=True); raise SystemExit(3)"])
    run = tick.Tick(settings, by_hand=False, slack=1)
    run.token = "0" * 32
    with normal_priority():
        run.run()
    code = run.finish()
    [where] = (record_dir / "host-a" / "ticks").iterdir()
    data = json.loads(where.read_text())
    assert run.run_exit == 3 and code == 0
    assert (data["exit"], data["run_exit"], data["not_measured"]) == (0, 3, 7)


def test_the_session_job_name_is_one_windows_takes():
    name = f"{timed.SESSION_JOB}{os.getpid()}-0-{time.monotonic_ns()}"
    with timed.session_job(name) as job:
        child = job.start([sys.executable, "-c", "pass"])
        assert child.wait(timeout=60) == 0


def load_image(path):
    """Load `path` into this process as an import loads a `.pyd`; its module handle."""
    import ctypes
    return ctypes.WinDLL(str(path))._handle


def free_image(handle):
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.FreeLibrary.argtypes = [wintypes.HMODULE]
    assert kernel32.FreeLibrary(handle)


@pytest.mark.parametrize("held", ["a loaded copy", "a link to a loaded image"])
def test_a_run_tree_holding_a_loaded_image_is_removed_and_a_later_call_empties_the_trash(
        tmp_path, monkeypatch, held):
    import _ctypes
    monkeypatch.setattr(schedule, "_local_app_data", lambda: tmp_path / "local")
    run_dir = schedule.timed_root({}) / "0123456789ab"
    site = run_dir / "tree" / ".venv" / "Lib" / "site-packages" / "psutil"
    site.mkdir(parents=True)
    (site / "__init__.py").write_text("")
    image = site / "_psutil_windows.pyd"
    if held == "a loaded copy":
        shutil.copyfile(_ctypes.__file__, image)
        loaded = image
    else:
        # As uv installs it: a hard link to one file in its cache, which another
        # environment has loaded.
        loaded = tmp_path / "cache" / "held.pyd"
        loaded.parent.mkdir()
        shutil.copyfile(_ctypes.__file__, loaded)
        os.link(loaded, image)
    handle = load_image(loaded)
    trash = run_dir.parent / schedule.TRASH
    try:
        if held == "a loaded copy":
            with pytest.raises(PermissionError):
                os.unlink(image)
            refused = True
        else:
            # Whether this system refuses to unlink a link to a loaded image (Windows
            # Server 2025 allows it), read on a second link so the run tree is untouched.
            probe = loaded.with_name("probe.pyd")
            os.link(loaded, probe)
            try:
                os.unlink(probe)
                refused = False
            except PermissionError:
                refused = True
        assert schedule.remove_run_dir(tmp_path, run_dir, has_git=False, git=None,
                                       env={}) is None
        assert not run_dir.exists()
        # What Windows refuses to unlink goes to the trash; what it allows is removed
        # in place.
        moved = list(trash.iterdir()) if trash.exists() else []
        assert len(moved) == (1 if refused else 0)
        schedule.empty_trash({})                # still loaded: it stays, and nothing fails
        assert all(path.exists() for path in moved)
    finally:
        free_image(handle)
    schedule.empty_trash({})
    assert not trash.exists()
