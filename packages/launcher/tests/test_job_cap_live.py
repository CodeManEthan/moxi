"""Live (`MOXI_TEST_LIVE=1`), on Linux with a systemd user manager that delegates
memory: a job scope whose
child passes its MemoryMax loses that child while its root goes on and a sibling's
scope lives, and a waiter's SIGKILL ends its scope. Through the queue: a command job
that loses its child ends done and the next queued job starts; a unit standing in for
the queue service, SIGKILLed whole, takes every scope bound to it; and a lost job whose
scope outlived its binder launches again only once the reaper has ended that scope.
Each test's scopes go in a slice of its own, and the reaper is kept off the machine's
other scopes."""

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

from moxi_launcher import jobcap, queue, queue_store, store, tick, waiter


pytestmark = [pytest.mark.live,
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="Linux job scopes")]

# Read when the module loads, before the fence empties the environment.
REAL_ENV = {name: os.environ[name] for name in ("XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS")
            if name in os.environ}

# The reaper itself, before a test keeps it off the machine's other scopes.
REAL_REAP = proc.reap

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


# -- through the queue ---------------------------------------------------------------------

@pytest.fixture
def queue_here(own_slice, monkeypatch):
    """The queue on, at most two command jobs at once, each run's waiter a thread of
    this process standing in for the queue service. Yields the waiters' threads."""
    monkeypatch.setattr(queue, "_comms_installed", lambda comms: False)
    monkeypatch.setattr(tick, "_settings", lambda: {
        "queue.enabled": True, "queue.commands_max": 2,
        "queue.command_wall_clock_s": 600})
    threads: list[threading.Thread] = []

    def start(launch, command, output, **kwargs):
        db = str(store.path(launch.deliverer_env))
        thread = threading.Thread(target=waiter.run, args=(launch.request_id,), kwargs={
            "db": db, "log": str(output), "cwd": launch.cwd, "command": list(command)})
        thread.start()
        threads.append(thread)
        row = wait_for(lambda: (found := store.get(launch.conn, launch.request_id))
                       is not None and found.state != "spawning" and found, timeout=30)
        return row.pid if row.state != "failed" else None

    monkeypatch.setattr(waiter, "start", start)
    yield threads
    for thread in threads:
        thread.join(60)


def add_command(tmp_path: Path, job_id: str, argv) -> None:
    work = tmp_path / job_id
    work.mkdir()
    queue.add(queue.Asked(command=True, argv=tuple(argv), job_id=job_id, cwd=str(work),
                          caller_cwd=str(tmp_path)))


def job(job_id: str) -> queue_store.Job:
    conn = store.connect()
    try:
        return queue_store.find(conn, job_id)
    finally:
        conn.close()


def ticked_until(predicate, timeout: float = 30):
    def once():
        tick.tick(room_api=None, teller=None)
        return predicate()

    return wait_for(once, timeout=timeout, interval=0.2)


def test_a_job_that_loses_its_child_ends_done_and_the_next_job_starts(tmp_path,
                                                                      queue_here):
    add_command(tmp_path, "big", [sys.executable, "-c", ROOT])
    add_command(tmp_path, "sibling", [sys.executable, "-c", "import time; time.sleep(4)"])
    add_command(tmp_path, "next", [sys.executable, "-c", "pass"])
    tick.tick(room_api=None, teller=None)
    assert job("next").reason == "commands-full"
    ticked_until(lambda: job("big").ended)
    ticked_until(lambda: job("next").state in ("launching", "running", "done"))
    ticked_until(lambda: job("sibling").ended and job("next").ended)
    conn = store.connect()
    try:
        big_run = job("big").runs[-1]["request_id"]
        big = waiter.ended_event(conn, big_run).detail
        cap = jobcap.cap_of(store.get(conn, big_run))
        other = waiter.ended_event(conn, job("sibling").runs[-1]["request_id"]).detail
    finally:
        conn.close()
    assert [job(name).state for name in ("big", "sibling", "next")] == ["done"] * 3
    assert cap["group"] == "jobs" and cap["unit"].startswith("moxi-job-")
    assert big["status"] == 0 and big.get("oom_kills", 0) >= 1, big
    assert (other["status"], other.get("oom_kills")) == (0, None)


SERVICE = """
import sys, threading
from moxi_launcher import settings, waiter
import moxi._cap, moxi._reap
moxi._cap._SLICE_ROOT = sys.argv[1]
moxi._reap.reap = lambda system=None: []
settings.current = lambda: {figures}
for rid in sys.argv[3:]:
    threading.Thread(target=waiter.run, args=(rid,), kwargs=dict(
        db=sys.argv[2], log=sys.argv[2] + "." + rid + ".log", cwd="/",
        command=["sleep", "60"])).start()
"""


def test_sigkill_of_a_whole_service_unit_ends_every_scope_bound_to_it(tmp_path, own_slice):
    db = tmp_path / "launcher.db"
    for rid in ("one", "two"):
        row_for(tmp_path, rid).close()
    unit = f"moxi-{own_slice}-service.service"
    passed = [f"--setenv={name}={value}" for name, value in os.environ.items()
              if name in ("HOME", "MOXI_HOME", "PATH") or name.startswith("XDG_")]
    script = SERVICE.format(figures=json.dumps(FIGURES))
    subprocess.run(["systemd-run", "--user", "--quiet", "--collect", f"--unit={unit}",
                    f"--slice=moxi-{own_slice}.slice", *passed, sys.executable, "-c",
                    script, f"moxi-{own_slice}", str(db), "one", "two"],
                   check=True, timeout=30, env={**os.environ, **REAL_ENV})
    conn = store.connect(db)
    try:
        def scoped(rid):
            row = store.get(conn, rid)
            cap = jobcap.cap_of(row) if row is not None else None
            return row if cap and cap.get("cgroup") and row.pid else None

        rows = [wait_for(lambda rid=rid: scoped(rid), timeout=30) for rid in ("one", "two")]
        cgroups = [jobcap.cap_of(row)["cgroup"] for row in rows]
        assert all(jobcap.lives(cgroup) for cgroup in cgroups)
        for row in rows:
            wait_for(lambda row=row: proc.cmdline(row.pid)[:1] == ["sleep"], timeout=2)
        subprocess.run(["systemctl", "--user", "kill", "--signal=SIGKILL", unit],
                       check=True, timeout=30, env={**os.environ, **REAL_ENV})
        for cgroup in cgroups:
            wait_for(lambda cgroup=cgroup: not jobcap.lives(cgroup), timeout=2)
        for row in rows:
            wait_for(lambda row=row: proc.identity(row.pid) is None, timeout=2)
    finally:
        conn.close()


def test_a_lost_job_launches_again_only_once_the_reaper_ends_its_scope(
        tmp_path, own_slice, queue_here, monkeypatch):
    db = store.path()
    conn = store.connect()
    store.insert(conn, request_id="held", by="ann", harness="command", target="headless",
                 cwd=str(tmp_path), values={}, argv=["x"], env={}, posture="")
    try:
        script = WAITER.format(figures=json.dumps(FIGURES))
        held = subprocess.Popen([sys.executable, "-c", script, f"moxi-{own_slice}",
                                 str(db), str(tmp_path / "held.log"), str(tmp_path)])
        try:
            row = wait_for(lambda: (found := store.get(conn, "held")) is not None
                           and found.pid and jobcap.cap_of(found)
                           and jobcap.cap_of(found).get("cgroup") and found, timeout=30)
            cap = jobcap.cap_of(row)
            wait_for(lambda: proc.cmdline(row.pid)[:1] == ["sleep"], timeout=2)
            procs = Path(f"/sys/fs/cgroup{cap['cgroup']}/cgroup.procs")
            # The binder first, then its waiter: the scope outlives both.
            for pid in procs.read_text().split():
                if int(pid) != row.pid:
                    os.kill(int(pid), signal.SIGKILL)
            os.kill(held.pid, signal.SIGKILL)
            held.wait(10)
        finally:
            if held.poll() is None:
                held.kill()
                held.wait(10)
        assert jobcap.lives(cap["cgroup"])
        add_command(tmp_path, "again", [sys.executable, "-c", "pass"])
        found = queue_store.find(conn, "again")
        queue_store.update(conn, found.seq, state="waiting", runs=[
            {"n": 1, "request_id": "held", "end": {"outcome": "lost"}}])
        tick.tick(room_api=None, teller=None)
        assert job("again").reason == f"scope-lives {cap['unit']}"
        assert jobcap.lives(cap["cgroup"])
        monkeypatch.setattr("moxi._reap._PATTERN", cap["unit"])
        monkeypatch.setattr(proc, "reap", REAL_REAP)
        ticked_until(lambda: job("again").state in ("launching", "running", "done"))
        assert not jobcap.lives(cap["cgroup"])
    finally:
        conn.close()
