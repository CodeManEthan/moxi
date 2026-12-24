"""`proc.run(no_window=True)`: no console window on Windows, no change elsewhere."""

from __future__ import annotations

import os
import subprocess
import sys

import pytest

from moxi import proc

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
