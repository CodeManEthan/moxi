"""`proc.run`'s `stop`: a stop from outside that the run alone acts on. It decides once,
under the stop's lock, whether its command had finished or is stopped; only it sends a
signal, and only while its first process is not reaped; and it says what of the run
still lives. Real processes, in the test's own folder."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import textwrap
import threading
import time
import uuid
from pathlib import Path

import pytest

from moxi import proc
from moxi_dev.testing import PROC_WAIT_S

POSIX = pytest.mark.skipif(sys.platform == "win32", reason="POSIX sessions and groups")
PY = sys.executable


def script(tmp_path: Path, name: str, text: str) -> str:
    path = tmp_path / name
    path.write_text(textwrap.dedent(text))
    return str(path)


def wait_for(check, timeout: float = PROC_WAIT_S, step: float = 0.02):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = check()
        if value:
            return value
        time.sleep(step)
    raise AssertionError(f"not true within {timeout} s")


class Running:
    """`proc.run(argv, **options)` in a thread of its own: what it returned or raised."""

    def __init__(self, argv, **options):
        self.result = None
        self.raised: BaseException | None = None
        self.started = threading.Event()

        def on_start(_first):
            self.started.set()

        def go():
            try:
                self.result = proc.run(argv, on_start=on_start, **options)
            except BaseException as exc:  # noqa: BLE001 -- the test reads it
                self.raised = exc

        self.thread = threading.Thread(target=go, daemon=True)
        self.thread.start()
        assert self.started.wait(PROC_WAIT_S)

    def join(self) -> None:
        self.thread.join(PROC_WAIT_S)
        assert not self.thread.is_alive()


def test_a_stop_ends_a_command_that_ignores_the_first_signal(tmp_path):
    stubborn = script(tmp_path, "stubborn.py", """
        import signal, time
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        time.sleep(600)
    """)
    stop = proc.Stop()
    run = Running([PY, stubborn], timeout_s=120, first_signal="SIGINT", grace_s=1.0,
                  tag=uuid.uuid4().hex, end_leftovers=True, stop=stop)
    began = time.monotonic()
    stop.ask()
    run.join()

    assert isinstance(run.raised, proc.Stopped)
    assert stop.stopped
    assert time.monotonic() - began < 8
    assert stop.left() == []
    stop.close()


def test_a_command_that_ends_by_itself_as_the_stop_is_decided_has_finished(tmp_path):
    """The run is held where it decides, by an event, while its command ends by itself:
    the end that came first is the result, and nothing is stopped."""
    server = socket.create_server(("127.0.0.1", 0))
    port = server.getsockname()[1]
    waits = script(tmp_path, "waits.py", f"""
        import socket, sys
        with socket.create_connection(("127.0.0.1", {port})) as conn:
            conn.recv(1)
        sys.exit(7)
    """)
    stop = proc.Stop()
    held = threading.Event()

    def deciding(first):
        conn.sendall(b"x")  # the command ends by itself now
        first.wait()
        held.set()

    stop._deciding = deciding
    run = Running([PY, waits], timeout_s=120, first_signal="SIGINT", grace_s=1.0,
                  tag=uuid.uuid4().hex, end_leftovers=True, stop=stop)
    conn, _ = server.accept()
    with conn:
        stop.ask()
        run.join()
    server.close()

    assert held.is_set()
    assert run.raised is None
    assert run.result.returncode == 7
    assert not stop.stopped
    stop.ask()  # after the run's end an ask changes nothing
    assert not stop.stopped
    assert stop.left() == []
    stop.close()


def test_a_run_never_asked_ends_as_without_a_stop(tmp_path):
    stop = proc.Stop()
    done = proc.run([PY, "-c", "raise SystemExit(3)"], timeout_s=120, stop=stop)

    assert done.returncode == 3
    assert not stop.stopped
    assert stop.left() == []
    stop.close()


@POSIX
def test_a_tagged_child_that_left_the_group_gets_the_first_stop_at_once(tmp_path):
    """A child that left the group and ignores the first signal gets it with the first
    stop, not after the grace, and the run ends it after the grace."""
    got = tmp_path / "got"
    child = script(tmp_path, "child.py", f"""
        import pathlib, signal, time
        def heard(*_):
            pathlib.Path({str(got)!r}).write_text("SIGINT")
        signal.signal(signal.SIGINT, heard)
        pathlib.Path({str(tmp_path / 'ready')!r}).write_text("ready")
        while True:
            time.sleep(0.05)
    """)
    leader = script(tmp_path, "leader.py", f"""
        import subprocess, sys, time
        subprocess.Popen([sys.executable, {child!r}], start_new_session=True)
        time.sleep(600)
    """)
    stop = proc.Stop()
    grace_s = 5.0
    run = Running([PY, leader], timeout_s=120, first_signal="SIGINT", grace_s=grace_s,
                  tag=uuid.uuid4().hex, end_leftovers=True, stop=stop)
    wait_for((tmp_path / "ready").exists)
    asked = time.monotonic()
    stop.ask()
    wait_for(got.exists)
    heard_s = time.monotonic() - asked
    run.join()

    assert heard_s < grace_s / 2
    assert isinstance(run.raised, proc.Stopped)
    assert stop.left() == []
    stop.close()


@POSIX
def test_a_child_that_lives_on_is_named_until_it_is_seen_to_end(tmp_path, monkeypatch):
    """Without `end_leftovers` a stop ends the group alone, as a timeout does: a tagged
    child that left it lives on, and `left` names it, also once a look can read its tag
    no more, until it has ended."""
    pid_file = tmp_path / "pid"
    child = script(tmp_path, "child.py", f"""
        import os, pathlib, time
        pathlib.Path({str(pid_file)!r}).write_text(str(os.getpid()))
        time.sleep(600)
    """)
    leader = script(tmp_path, "leader.py", f"""
        import subprocess, sys, time
        subprocess.Popen([sys.executable, {child!r}], start_new_session=True)
        time.sleep(600)
    """)
    stop = proc.Stop()
    run = Running([PY, leader], timeout_s=120, first_signal="SIGINT", grace_s=1.0,
                  tag=uuid.uuid4().hex, stop=stop)
    pid = int(wait_for(lambda: pid_file.exists() and pid_file.read_text()))
    stop.ask()
    run.join()
    try:
        assert isinstance(run.raised, proc.Stopped)
        assert any(str(pid) in one for one in stop.left())
        # A look that can read its tag no more still names a process seen before.
        monkeypatch.setattr(proc, "process_env", lambda _pid: None)
        assert any(str(pid) in one for one in stop.left())
    finally:
        os.kill(pid, 9)
    wait_for(lambda: stop.left() == [])
    stop.close()


class _Job:
    def __init__(self, running):
        self._running = running
        self.closed = False

    def running(self):
        if isinstance(self._running, Exception):
            raise self._running
        return self._running

    def close(self):
        self.closed = True


def test_a_job_whose_count_cannot_be_read_or_still_runs_is_not_empty():
    stop = proc.Stop()
    stop._job = _Job(OSError("access denied"))
    assert stop.left() and "can't be read" in stop.left()[0]
    stop._job = _Job(2)
    assert stop.left() == ["2 running process(es) of its job"]
    job = stop._job = _Job(0)
    assert stop.left() == []
    stop.close()
    assert job.closed


def test_stop_takes_no_terminal_or_leave_tree():
    with pytest.raises(ValueError):
        proc.run([PY, "-c", "pass"], timeout_s=5, leave_tree=True, stop=proc.Stop())


def test_without_a_stop_nothing_changes(tmp_path):
    done = proc.run([PY, "-c", "print('ok')"], timeout_s=120)
    assert done.returncode == 0 and done.stdout.strip() == b"ok"
    with pytest.raises(subprocess.TimeoutExpired):
        proc.run([PY, "-c", "import time; time.sleep(30)"], timeout_s=0.5)


# A run given a `stop` ends what it started by identity alone, on every way out: no
# signal goes to a bare group number. A stand-in for `os.killpg` records every call that
# signals, and the test fails on one.


def _no_bare_group(monkeypatch) -> list:
    sent: list = []
    real = os.killpg

    def killpg(pgid, signum):
        if signum != 0:
            sent.append((pgid, signum))
        return real(pgid, signum)

    monkeypatch.setattr(os, "killpg", killpg)
    return sent


def _leader_and_child(tmp_path: Path) -> tuple[list[str], Path]:
    """A leader that ends at the first SIGINT and a child of its group that lives on
    through it, its pid written once it ignores the signal."""
    pid_file = tmp_path / "child-pid"
    child = script(tmp_path, "child.py", f"""
        import os, pathlib, signal, time
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        pathlib.Path({str(pid_file)!r}).write_text(str(os.getpid()))
        while True:
            time.sleep(0.05)
    """)
    leader = script(tmp_path, "leader.py", f"""
        import subprocess, sys, time
        subprocess.Popen([sys.executable, {child!r}])
        time.sleep(600)
    """)
    return [PY, leader], pid_file


def _child(pid_file: Path) -> proc.ProcId:
    pid = int(wait_for(lambda: pid_file.exists() and pid_file.read_text()))
    found = proc.identity(pid)
    assert found is not None
    return found


@POSIX
@pytest.mark.parametrize("ending", [
    {},
    {"leader_grace_s": 0.2},
    {"end_tree": True},
], ids=["plain", "leader-grace", "end-tree"])
def test_a_stop_without_end_leftovers_ends_a_child_that_lives_on_by_identity(
        tmp_path, monkeypatch, ending):
    """`end_leftovers=False` ends what a timeout ends, the group: its leader, then its
    child that lives on through the first signal, after the grace; each by identity."""
    sent = _no_bare_group(monkeypatch)
    argv, pid_file = _leader_and_child(tmp_path)
    stop = proc.Stop()
    run = Running(argv, timeout_s=120, first_signal="SIGINT", grace_s=0.5, stop=stop,
                  **ending)
    child = _child(pid_file)
    stop.ask()
    run.join()

    assert isinstance(run.raised, proc.Stopped)
    wait_for(lambda: not proc.alive(child))
    assert sent == []
    assert stop.left() == []
    stop.close()


class _Fails(Exception):
    pass


@POSIX
@pytest.mark.parametrize("end_leftovers", [True, False], ids=["leftovers", "group"])
def test_an_error_while_a_stopped_run_ends_still_ends_it_by_identity(
        tmp_path, monkeypatch, end_leftovers):
    """An error raised while the run ends what it stopped (a second interrupt, say) is
    the one raised; the run's fallback kills what it started, by identity too."""
    from moxi import _watch

    sent = _no_bare_group(monkeypatch)

    def fails(*_args, **_kwargs):
        raise _Fails("while it ends")

    if end_leftovers:
        monkeypatch.setattr(_watch, "end", fails)
    else:
        monkeypatch.setattr(proc, "_said_within", fails)
    argv, pid_file = _leader_and_child(tmp_path)
    stop = proc.Stop()
    run = Running(argv, timeout_s=120, first_signal="SIGINT", grace_s=0.5, stop=stop,
                  tag=uuid.uuid4().hex, end_leftovers=end_leftovers)
    child = _child(pid_file)
    stop.ask()
    run.join()

    assert isinstance(run.raised, _Fails)
    wait_for(lambda: not proc.alive(child))
    assert sent == []
    stop.close()


@pytest.mark.parametrize("given", [
    {},
    {"end_leftovers": True},
    {"stop": True},
    {"stop": True, "end_leftovers": True},
], ids=["plain", "leftovers", "stop", "stop-leftovers"])
def test_an_error_between_the_start_and_the_wait_reaches_the_caller_unchanged(
        tmp_path, monkeypatch, given):
    """What fails after the child started and before the wait (here `on_start`) is the
    error the caller gets, and the child is ended; a run given a `stop` names no bare
    group for it."""
    sent = _no_bare_group(monkeypatch) if hasattr(os, "killpg") else []
    options = dict(given)
    stop = proc.Stop() if options.pop("stop", False) else None
    raised = _Fails("on start")
    started: list[proc.ProcId] = []

    def on_start(first):
        started.append(first)
        raise raised

    with pytest.raises(_Fails) as caught:
        proc.run([PY, "-c", "import time; time.sleep(600)"], timeout_s=120,
                 on_start=on_start, stop=stop, **options)

    assert caught.value is raised
    assert started and not proc.alive(started[0])
    if stop is not None:
        assert sent == []
        stop.close()


@POSIX
def test_a_run_that_finishes_with_leftovers_ends_them_by_identity(tmp_path, monkeypatch):
    """With `end_tree`, what a finished command left in its group is ended by identity
    too, never asked or not."""
    sent = _no_bare_group(monkeypatch)
    pid_file = tmp_path / "child-pid"
    child = script(tmp_path, "child.py", f"""
        import os, pathlib, time
        pathlib.Path({str(pid_file)!r}).write_text(str(os.getpid()))
        time.sleep(600)
    """)
    leader = script(tmp_path, "leader.py", f"""
        import pathlib, subprocess, sys, time
        subprocess.Popen([sys.executable, {child!r}], stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
        while not pathlib.Path({str(pid_file)!r}).exists():
            time.sleep(0.02)
    """)
    stop = proc.Stop()
    done = proc.run([PY, leader], timeout_s=30, end_tree=True, stop=stop)
    child_pid = int(pid_file.read_text())

    assert done.returncode == 0 and not stop.stopped
    def gone() -> bool:
        found = proc.identity(child_pid)
        return found is None or not proc.alive(found)

    wait_for(gone)
    assert sent == []
    stop.close()
