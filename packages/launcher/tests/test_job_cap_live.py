"""Live (`MOXI_TEST_LIVE=1`), on Linux with a systemd user manager that delegates
memory: a job scope whose
child passes its MemoryMax loses that child while its root goes on and a sibling's
scope lives, and a waiter's SIGKILL ends its scope. Each test's scopes go in a slice of
its own, and the reaper is kept off the machine's other scopes."""

from __future__ import annotations

import json
import os
import secrets
import signal
import subprocess
import sys
import threading
from pathlib import Path

import pytest
from moxi import proc
from moxi_dev.testing import wait_for

from moxi_launcher import jobcap, store, waiter


pytestmark = [pytest.mark.live,
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="Linux job scopes")]

# Read when the module loads, before the fence empties the environment.
REAL_ENV = {name: os.environ[name] for name in ("XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS")
            if name in os.environ}

FIGURES = {"memory.job_max_mib": 128, "memory.job_swap_mib": 16,
           "memory.session_max_mib": 128, "memory.session_swap_mib": 16}
ALLOCATE = ("import time\nheld = []\nfor _ in range(64):\n"
            "    held.append(bytearray(16 << 20))\n    time.sleep(0.02)\n")
ROOT = ("import subprocess, sys\n"
        f"child = subprocess.run([sys.executable, '-c', {ALLOCATE!r}])\n"
        "print('child ended', child.returncode, flush=True)\n")


@pytest.fixture
def own_slice(monkeypatch):
    for name, value in REAL_ENV.items():
        monkeypatch.setenv(name, value)
    if proc.cap_plan(proc.Cap(64)).backend != "scope":
        pytest.skip("needs a systemd user manager that delegates memory")
    mark = f"t{secrets.token_hex(4)}"
    monkeypatch.setattr("moxi._cap._SLICE_ROOT", f"moxi-{mark}")
    monkeypatch.setattr("moxi._reap.reap", lambda system=None: [])
    from moxi_launcher import settings

    monkeypatch.setattr(settings, "current", lambda: FIGURES)
    yield mark
    subprocess.run(["systemctl", "--user", "stop", f"moxi-{mark}.slice"],
                   capture_output=True, check=False, timeout=30,
                   env={**os.environ, **REAL_ENV})


def row_for(tmp_path: Path, request_id: str):
    conn = store.connect(tmp_path / "launcher.db")
    store.insert(conn, request_id=request_id, by="ann", harness="command",
                 target="headless", cwd=str(tmp_path), values={}, argv=["x"], env={},
                 posture="")
    return conn


def test_a_job_scope_past_its_figure_loses_only_the_child(tmp_path, own_slice):
    for rid in ("big", "sibling"):
        row_for(tmp_path, rid).close()
    db, ran = str(tmp_path / "launcher.db"), {}

    def run(rid, command):
        ran[rid] = waiter.run(rid, db=db, log=str(tmp_path / f"{rid}.log"),
                              cwd=str(tmp_path), command=command)

    sibling = threading.Thread(target=run, args=(
        "sibling", [sys.executable, "-c", "import time; time.sleep(4)"]))
    sibling.start()
    run("big", [sys.executable, "-c", ROOT])
    sibling.join(30)
    conn = store.connect(db)
    try:
        big = waiter.ended_event(conn, "big").detail
        other = waiter.ended_event(conn, "sibling").detail
        cap = jobcap.cap_of(store.get(conn, "big"))
    finally:
        conn.close()
    assert ran == {"big": 0, "sibling": 0}
    assert cap["group"] == "sessions"
    assert cap["max_mib"] == 128 and cap["unit"].startswith("moxi-session-")
    assert (big["status"], big.get("cause")) == (0, None)
    assert big.get("oom_kills", 0) >= 1, ((tmp_path / "big.log").read_text(), big)
    assert "child ended -9" in (tmp_path / "big.log").read_text()
    assert (other["status"], other.get("oom_kills")) == (0, None)


WAITER = """
import sys
from moxi_launcher import settings, waiter
import moxi._cap, moxi._reap
moxi._cap._SLICE_ROOT = sys.argv[1]
moxi._reap.reap = lambda system=None: []
settings.current = lambda: {figures}
sys.exit(waiter.run("held", db=sys.argv[2], log=sys.argv[3], cwd=sys.argv[4],
                    command=["sleep", "60"]))
"""


def test_a_sigkilled_waiter_takes_its_scope_with_it(tmp_path, own_slice):
    conn = row_for(tmp_path, "held")
    try:
        script = WAITER.format(figures=json.dumps(FIGURES))
        held = subprocess.Popen([sys.executable, "-c", script, f"moxi-{own_slice}",
                                 str(tmp_path / "launcher.db"), str(tmp_path / "held.log"),
                                 str(tmp_path)])
        try:
            row = wait_for(lambda: (found := store.get(conn, "held")) is not None
                           and found.pid and jobcap.cap_of(found)
                           and jobcap.cap_of(found).get("cgroup") and found, timeout=30)
            cgroup = jobcap.cap_of(row)["cgroup"]
            assert jobcap.lives(cgroup)
            # The binder writes the start just before it execs the command.
            wait_for(lambda: proc.cmdline(row.pid)[:1] == ["sleep"], timeout=2)
            os.kill(held.pid, signal.SIGKILL)
            held.wait(10)
            wait_for(lambda: not jobcap.lives(cgroup), timeout=2)
            wait_for(lambda: proc.identity(row.pid) is None, timeout=2)
        finally:
            if held.poll() is None:
                held.kill()
                held.wait(10)
    finally:
        conn.close()
