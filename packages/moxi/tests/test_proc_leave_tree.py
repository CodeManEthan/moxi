"""`proc.run(leave_tree=True)`: wait for and end only the process it starts."""

from __future__ import annotations

import os
import re
import signal
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

from moxi import proc
from moxi_dev.testing import PROC_WAIT_S

POSIX = pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
PY = getattr(sys, "_base_executable", None) or sys.executable


def script(tmp_path: Path, name: str, text: str) -> str:
    path = tmp_path / name
    path.write_text(textwrap.dedent(text))
    return str(path)


def wait_for(check, timeout_s: float = PROC_WAIT_S) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if check():
            return True
        time.sleep(0.05)
    return bool(check())


def read_identity(marker: Path) -> proc.ProcId:
    assert wait_for(marker.exists), f"{marker} was never written"
    ident = proc.identity(int(marker.read_text()))
    assert ident is not None
    return ident


def stop(ident: proc.ProcId) -> None:
    """End one process this test started, after confirming what holds its pid."""
    if not proc.alive(ident):
        return
    command = proc.cmdline(ident.pid)
    assert command is not None and command[0]
    os.kill(ident.pid, signal.SIGTERM)
    assert wait_for(lambda: not proc.alive(ident))


LEAVES_AN_OUTPUT_HOLDER = """
    import os, subprocess, sys, time
    marker = sys.argv[1]
    grandchild = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(120)"],
        stdin=subprocess.DEVNULL)
    with open(marker + ".tmp", "w") as fh:
        fh.write(str(grandchild.pid))
    os.replace(marker + ".tmp", marker)
    print(os.environ.get("MOXI_RUN_TAG"), repr(sys.stdin.read()), flush=True)
    print("error", file=sys.stderr, flush=True)
"""


def test_a_normal_exit_returns_without_ending_an_output_holder(tmp_path):
    marker = tmp_path / "grandchild.pid"
    started = []
    begun = time.monotonic()
    done = proc.run([PY, script(tmp_path, "leaves.py", LEAVES_AN_OUTPUT_HOLDER), marker],
                    timeout_s=30, leave_tree=True, tag="kept",
                    on_start=started.append)
    took = time.monotonic() - begun
    grandchild = read_identity(marker)
    try:
        assert done.returncode == 0
        assert done.stdout.splitlines() == [b"kept ''"]
        assert done.stderr.splitlines() == [b"error"]
        assert len(started) == 1 and not proc.alive(started[0])
        assert took < 10
        assert proc.alive(grandchild)
    finally:
        stop(grandchild)


SLEEPS_WITH_A_GRANDCHILD = """
    import os, subprocess, sys, time
    marker = sys.argv[1]
    grandchild = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(120)"],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    with open(marker + ".tmp", "w") as fh:
        fh.write(str(grandchild.pid))
    os.replace(marker + ".tmp", marker)
    print("ready", flush=True)
    time.sleep(120)
"""


def test_a_timeout_ends_only_the_process_run_started(tmp_path):
    marker = tmp_path / "grandchild.pid"
    started = []
    with pytest.raises(subprocess.TimeoutExpired) as caught:
        proc.run([PY, script(tmp_path, "sleeps.py", SLEEPS_WITH_A_GRANDCHILD), marker],
                 timeout_s=1, leave_tree=True, on_start=started.append)
    grandchild = read_identity(marker)
    try:
        assert caught.value.output.splitlines() == [b"ready"]
        assert caught.value.stderr == b""
        assert len(started) == 1 and not proc.alive(started[0])
        assert proc.alive(grandchild)
    finally:
        stop(grandchild)


@POSIX
def test_a_timeout_uses_its_signal_and_grace_on_only_the_first_process(tmp_path):
    caught = tmp_path / "caught"
    stubborn = f"""
        import signal, time
        def heard(signum, frame):
            open({str(caught)!r}, "w").write(signal.Signals(signum).name)
        signal.signal(signal.SIGINT, heard)
        print("ready", flush=True)
        while True:
            time.sleep(1)
    """
    begun = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired) as timed_out:
        proc.run([PY, script(tmp_path, "stubborn.py", stubborn)], timeout_s=0.5,
                 leave_tree=True, first_signal="SIGINT", grace_s=0.5)
    took = time.monotonic() - begun
    assert timed_out.value.output == b"ready\n"
    assert caught.read_text() == "SIGINT"
    assert 0.9 <= took < 10


def test_an_interrupt_ends_only_the_process_run_started(tmp_path):
    marker = tmp_path / "grandchild.pid"
    started = []

    def interrupt(ident: proc.ProcId) -> None:
        started.append(ident)
        assert wait_for(marker.exists)
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        proc.run([PY, script(tmp_path, "interrupted.py", SLEEPS_WITH_A_GRANDCHILD), marker],
                 timeout_s=30, leave_tree=True, on_start=interrupt)
    grandchild = read_identity(marker)
    try:
        assert len(started) == 1 and not proc.alive(started[0])
        assert proc.alive(grandchild)
        record = proc.last_interrupt()
        assert record is not None and record["pid"] == started[0].pid
    finally:
        stop(grandchild)


def test_output_is_bounded_to_the_first_mib_of_each_stream():
    amount = (1 << 20) + 1024
    code = ("import os, sys; amount=int(sys.argv[1]); "
            "os.write(sys.stdout.fileno(), b'o' * amount); "
            "os.write(sys.stderr.fileno(), b'e' * amount)")
    done = proc.run([PY, "-c", code, str(amount)], timeout_s=30, leave_tree=True)
    assert done.stdout == b"o" * (1 << 20)
    assert done.stderr == b"e" * (1 << 20)


@pytest.mark.parametrize(("option", "value", "named"), [
    ("cap", object(), "cap"),
    ("capture", False, "capture=False"),
    ("end_leftovers", True, "end_leftovers"),
    ("end_tree", True, "end_tree"),
    ("output", "unused", "output"),
    ("stdin_data", b"unused", "stdin_data"),
    ("terminal", True, "terminal"),
])
def test_leave_tree_refuses_options_that_change_its_process_or_files(option, value, named):
    with pytest.raises(ValueError, match=rf"leave_tree=True.*{re.escape(named)}"):
        proc.run([PY, "-c", "pass"], timeout_s=30, leave_tree=True, **{option: value})
