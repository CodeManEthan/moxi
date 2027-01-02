"""`proc.run(no_window=True)`: no console window on Windows, no change elsewhere."""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap

import pytest

from moxi import paths, proc

WINDOWS = pytest.mark.skipif(sys.platform != "win32", reason="Windows consoles")
PY = getattr(sys, "_base_executable", None) or sys.executable

#: Run by a process with no console: starts a child with and without `no_window`, and
#: writes for each whether its console has a window.
PARENT = """
import ctypes, sys
from moxi import proc
child = "import ctypes; print(bool(ctypes.windll.kernel32.GetConsoleWindow()))"
said = [str(bool(ctypes.windll.kernel32.GetConsoleCP()))]
for no_window in (False, True):
    done = proc.run([sys.executable, "-c", child], timeout_s=30, no_window=no_window)
    said.append(done.stdout.decode().strip())
with open(sys.argv[1], "w") as fh:
    fh.write(" ".join(said))
"""


@WINDOWS
def test_on_windows_a_child_of_a_process_without_a_console_opens_no_window(tmp_path):
    result = tmp_path / "said.txt"
    parent = tmp_path / "parent.py"
    parent.write_text(PARENT)
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)}

    done = subprocess.run([PY, str(parent), str(result)], stdin=subprocess.DEVNULL,
                          capture_output=True, timeout=90, env=env, check=False,
                          creationflags=subprocess.DETACHED_PROCESS)

    assert done.returncode == 0, done.stderr.decode(errors="replace")
    assert result.read_text() == "False True False"


@pytest.mark.parametrize("no_window", [False, True])
def test_a_run_gives_the_same_result_with_and_without_a_window(no_window):
    code = "import sys; print(sys.stdin.read()); print('err', file=sys.stderr); sys.exit(3)"
    done = proc.run([sys.executable, "-c", code], timeout_s=30, stdin_data="fed",
                    no_window=no_window)
    assert (done.returncode, done.stdout.split(), done.stderr.split()) == (
        3, ["fed"], ["err"])


@WINDOWS
@pytest.mark.parametrize("use_log", [False, True])
def test_a_detached_console_script_and_its_unit_open_no_window(tmp_path, use_log):
    # Read the console as soon as the real script launcher starts its Python, before
    # the gate applies its own flags to the unit it starts.
    (tmp_path / "sitecustomize.py").write_text(textwrap.dedent("""
        import ctypes
        import os
        from pathlib import Path

        marker = os.environ.pop("TEST_GATE_CONSOLE", None)
        if marker:
            kernel = ctypes.windll.kernel32
            Path(marker).write_text(
                f"{bool(kernel.GetConsoleCP())} {bool(kernel.GetConsoleWindow())}")
    """))
    child = tmp_path / "unit.py"
    child.write_text("import ctypes\nprint(bool(ctypes.windll.kernel32.GetConsoleWindow()))\n")
    parent = textwrap.dedent("""
        import os
        import sys
        import time
        from moxi import proc

        env = {**os.environ, "TEST_GATE_CONSOLE": sys.argv[1]}
        pid = proc.spawn(sys.argv[3:], detached=True, output=sys.argv[2], env=env)
        deadline = time.monotonic() + 30
        while (code := proc.status(pid)) is None:
            if time.monotonic() >= deadline:
                raise TimeoutError("the detached gate did not exit")
            time.sleep(0.02)
        sys.exit(code)
    """)
    marker = tmp_path / "gate-console.txt"
    output = tmp_path / "gate.log"
    unit_log = tmp_path / "unit.log" if use_log else output
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(tmp_path), *sys.path])}
    log_args = ["--log", str(unit_log)] if use_log else []
    completed = subprocess.run(
        [PY, "-c", parent, str(marker), str(output), str(paths.script("moxi.exe")), "run",
         "--record", "moxi/probe", *log_args, "--", PY, str(child)],
        env=env, capture_output=True, creationflags=subprocess.DETACHED_PROCESS,
        timeout=40, check=False)

    assert completed.returncode == 0, completed.stderr.decode(errors="replace")
    assert unit_log.read_text().strip() == "False"
    assert marker.read_text() == "True False"
