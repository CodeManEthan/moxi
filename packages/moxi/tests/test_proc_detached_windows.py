"""Windows process lifetime and job membership for a detached spawn."""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
import threading
import time

import pytest

from moxi import _win, proc
from moxi_dev.testing import PROC_WAIT_S

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows consoles and jobs")
PY = getattr(sys, "_base_executable", None) or sys.executable

WORKER = """
    import ctypes
    import os
    import sys
    import time
    from pathlib import Path

    role, root = sys.argv[1:]
    root = Path(root)
    if role != "child":
        from moxi import proc

        if role == "console":
            assert ctypes.windll.kernel32.GetConsoleCP()
        proc.spawn([sys.executable, __file__, "child", str(root)], detached=True)
        if role != "console":
            sys.exit(0)
    else:
        (root / "pid.tmp").write_text(str(os.getpid()))
        (root / "pid.tmp").replace(root / "pid")

    deadline = time.monotonic() + 60
    while not (root / "release").exists():
        if time.monotonic() >= deadline:
            sys.exit(1)
        time.sleep(0.02)
"""


@pytest.fixture
def worker(tmp_path):
    script = tmp_path / "worker.py"
    script.write_text(textwrap.dedent(WORKER))
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)}
    try:
        yield [PY, str(script)], env
    finally:
        # Let every worker leave on failure too, including one that has yet to write its pid.
        (tmp_path / "release").touch()


def detached_handle(tmp_path):
    pid_file = tmp_path / "pid"
    deadline = time.monotonic() + PROC_WAIT_S
    while not pid_file.exists():
        assert time.monotonic() < deadline, "the detached child did not start"
        time.sleep(0.02)
    pid = int(pid_file.read_text())
    ident = proc.identity(pid)
    assert ident is not None
    return proc.Handle.open(pid, ident)


def test_detached_child_outlives_its_parent(tmp_path, worker):
    argv, env = worker
    completed = subprocess.run(
        [*argv, "parent", str(tmp_path)], creationflags=subprocess.CREATE_NO_WINDOW,
        env=env, capture_output=True, timeout=PROC_WAIT_S, check=False)
    assert completed.returncode == 0, completed.stderr.decode(errors="replace")
    with detached_handle(tmp_path) as child:
        assert not child.ended()
        (tmp_path / "release").touch()
        assert child.wait(PROC_WAIT_S)


def test_detached_child_outlives_its_parents_console(tmp_path, worker):
    argv, env = worker
    # Close a real console without needing a visible desktop or posting to a foreign window.
    with _win.Job(kill_on_close=True, breakaway=True) as job:
        console = _win.PseudoConsole(80, 25)

        def drain():
            while console.read():
                pass

        reader = threading.Thread(target=drain, daemon=True)
        reader.start()
        try:
            console.start(subprocess.list2cmdline([*argv, "console", str(tmp_path)]),
                          env=env, cwd=None, job=job)
            with detached_handle(tmp_path) as child:
                assert console.exit_code() is None
                console.close_console()
                assert console.wait(int(PROC_WAIT_S * 1000))
                assert not child.ended()
                (tmp_path / "release").touch()
                assert child.wait(PROC_WAIT_S)
        finally:
            console.terminate()
            console.close_console()
            reader.join(PROC_WAIT_S)
            console.close()
            assert not reader.is_alive()


@pytest.mark.parametrize("breakaway", [True, False])
def test_detached_child_leaves_its_parents_job_when_allowed(tmp_path, worker, breakaway):
    argv, env = worker
    with _win.Job(kill_on_close=True, breakaway=breakaway) as job:
        parent = job.start([*argv, "parent", str(tmp_path)],
                           creationflags=subprocess.CREATE_NO_WINDOW, env=env,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            _, stderr = parent.communicate(timeout=PROC_WAIT_S)
        finally:
            if parent.poll() is None:
                parent.kill()
                parent.communicate(timeout=PROC_WAIT_S)
        assert parent.returncode == 0, stderr.decode(errors="replace")
        with detached_handle(tmp_path) as child:
            api = _win._bind()
            inside = api.w.BOOL()
            assert api.IsProcessInJob(child._win_handle, job._handle, api.ctypes.byref(inside))
            assert bool(inside.value) is not breakaway
            assert not child.ended()
            job.close()
            if breakaway:
                assert not child.ended()
                (tmp_path / "release").touch()
            assert child.wait(PROC_WAIT_S)
