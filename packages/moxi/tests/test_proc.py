"""moxi.proc: run with a deadline, children on a lifeline, detached children, identities.

Every child here is this interpreter running a small script, so the tests that need no
POSIX call hold on Windows too.
"""

from __future__ import annotations

import json
import os
import signal
import stat
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

from moxi import _mark, _watch, proc
from moxi_dev.testing import PROC_WAIT_S

POSIX = pytest.mark.skipif(sys.platform == "win32", reason="POSIX sessions and groups")
PY = sys.executable
#: The interpreter a test starts when it reads the child's own process: the base one,
#: since a virtual environment's `python.exe` on Windows is a launcher that keeps the
#: real interpreter as its child.
BASE_PY = getattr(sys, "_base_executable", None) or PY


def script(tmp_path: Path, name: str, text: str) -> str:
    path = tmp_path / name
    path.write_text(textwrap.dedent(text))
    return str(path)


def wait_for(check, timeout: float = PROC_WAIT_S, step: float = 0.05):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = check()
        if value:
            return value
        time.sleep(step)
    return check()


def read_line(child: subprocess.Popen) -> bytes:
    """The child's next stdout line, its end as `\n` (a child's print ends `\r\n` on
    Windows)."""
    line = child.stdout.readline()
    return line[:-2] + b"\n" if line.endswith(b"\r\n") else line


def gone(ident: proc.ProcId, timeout: float = PROC_WAIT_S) -> bool:
    return wait_for(lambda: not proc.alive(ident), timeout)


def child_env(**extra: str) -> dict[str, str]:
    """A small whole environment for a child: what Python needs to start, and `extra`."""
    keep = ("PATH", "SYSTEMROOT", "PYTHONPATH")
    return {**{k: os.environ[k] for k in keep if k in os.environ}, **extra}


# -- run ---------------------------------------------------------------------------------

def test_run_captures_bytes_by_default_and_text_for_text_input():
    done = proc.run([PY, "-c", "import sys; print('out'); print('err', file=sys.stderr)"],
                    timeout_s=30)
    assert (done.returncode, done.stdout.strip(), done.stderr.strip()) == (0, b"out", b"err")
    # The child reads and writes UTF-8 bytes, as the run sends and reads text (a child's
    # own stdio on Windows takes the locale's code page).
    upper = ("import sys; sys.stdout.buffer.write("
             "sys.stdin.buffer.read().decode('utf-8').upper().encode('utf-8'))")
    fed = proc.run([PY, "-c", upper], timeout_s=30, stdin_data="sécret")
    assert fed.stdout == "SÉCRET"


def test_run_feeds_bytes_input():
    fed = proc.run([PY, "-c", "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())"],
                   timeout_s=30, stdin_data=b"\x00\x01")
    assert fed.stdout == b"\x00\x01"


def test_run_feeds_text_with_the_newlines_it_was_given():
    """A str on stdin comes back as that UTF-8, newlines included.

    The second child prints ``repr`` of the bytes it read. Text-mode output would turn
    ``\\r\\n`` back into ``\\n`` and hide a translation."""
    echo = "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())"
    fed = proc.run([PY, "-c", echo], timeout_s=10, stdin_data="a\nb\n")
    assert fed.stdout == "a\nb\n"
    show = ("import sys; sys.stdout.buffer.write("
            "repr(sys.stdin.buffer.read()).encode('ascii'))")
    proof = proc.run([PY, "-c", show], timeout_s=10, stdin_data="a\nb\n")
    assert proof.stdout == repr(b"a\nb\n")


def test_run_closes_stdin_without_input():
    done = proc.run([PY, "-c", "import sys; print(repr(sys.stdin.read()))"], timeout_s=30)
    assert done.stdout.strip() == b"''"


def test_run_does_not_check_the_exit_status():
    assert proc.run([PY, "-c", "raise SystemExit(4)"], timeout_s=30).returncode == 4


def test_run_uses_env_as_given_and_cwd(tmp_path):
    code = "import os; print(os.environ.get('ONLY'), os.environ.get('XDG_CONFIG_HOME'), os.getcwd())"
    done = proc.run([PY, "-c", code], timeout_s=30, env=child_env(ONLY="yes"), cwd=tmp_path)
    only, home, cwd = done.stdout.decode().split()
    assert (only, home) == ("yes", "None")
    assert Path(cwd).resolve() == tmp_path.resolve()


@pytest.mark.parametrize("stale", ["inherited", "env-given"])
def test_a_run_child_sees_no_lifeline_variable(monkeypatch, stale):
    code = "import os; print(os.environ.get(%r))" % proc.LIFELINE_ENV
    env = None
    if stale == "inherited":
        monkeypatch.setenv(proc.LIFELINE_ENV, "7")
    else:
        monkeypatch.delenv(proc.LIFELINE_ENV, raising=False)
        env = child_env(**{proc.LIFELINE_ENV: "7"})
    assert proc.run([PY, "-c", code], timeout_s=30, env=env).stdout.strip() == b"None"


def test_run_without_capture_leaves_output_alone(tmp_path):
    done = proc.run([PY, "-c", "pass"], timeout_s=30, capture=False)
    assert (done.stdout, done.stderr) == (None, None)


def test_run_with_output_writes_both_streams_to_the_file_and_keeps_none(tmp_path):
    out = tmp_path / "logs" / "run.log"
    code = "import sys; print('out', flush=True); print('err', file=sys.stderr)"

    done = proc.run([PY, "-c", code], timeout_s=30, output=out)

    assert (done.stdout, done.stderr) == (None, None)
    assert sorted(out.read_text().split()) == ["err", "out"]
    if sys.platform != "win32":
        assert stat.S_IMODE(out.stat().st_mode) == 0o600


def test_run_with_output_appends_to_a_file_that_is_there(tmp_path):
    out = tmp_path / "run.log"
    out.write_text("before\n")

    proc.run([PY, "-c", "print('after')"], timeout_s=30, output=out)

    assert out.read_text().split() == ["before", "after"]


def test_a_timed_out_run_with_output_kills_the_tree_and_keeps_the_file(tmp_path):
    out = tmp_path / "run.log"
    with pytest.raises(subprocess.TimeoutExpired) as caught:
        proc.run([PY, script(tmp_path, "tree.py", TREE)], timeout_s=3, output=out)
    assert caught.value.output is None
    word, pid = out.read_text().split()
    assert word == "ready"
    assert wait_for(lambda: (ident := proc.identity(int(pid))) is None
                    or not proc.alive(ident), PROC_WAIT_S)


def test_run_refuses_a_single_string():
    with pytest.raises(TypeError):
        proc.run("echo hi", timeout_s=5)


@POSIX
def test_run_starts_the_child_in_a_new_session():
    done = proc.run([PY, "-c", "import os; print(os.getpid(), os.getsid(0), os.getpgrp())"],
                    timeout_s=30)
    pid, sid, pgrp = map(int, done.stdout.split())
    assert pid == sid == pgrp
    assert sid != os.getsid(0)


TREE = """
    import subprocess, sys, time
    grandchild = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    print("ready", grandchild.pid, flush=True)
    time.sleep(60)
"""


def test_a_timed_out_run_kills_the_whole_tree_and_keeps_its_output(tmp_path):
    with pytest.raises(subprocess.TimeoutExpired) as caught:
        proc.run([PY, script(tmp_path, "tree.py", TREE)], timeout_s=3)
    word, pid = caught.value.output.split()
    assert word == b"ready"
    assert caught.value.timeout == 3
    assert wait_for(lambda: (ident := proc.identity(int(pid))) is None
                    or not proc.alive(ident), PROC_WAIT_S)


@POSIX
def test_a_child_that_ignores_sigterm_is_killed_after_the_grace(tmp_path, monkeypatch):
    monkeypatch.setattr(proc, "KILL_GRACE", 0.5)
    stubborn = """
        import signal, time
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        print("ready", flush=True)
        time.sleep(60)
    """
    start = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired) as caught:
        proc.run([PY, script(tmp_path, "stubborn.py", stubborn)], timeout_s=2)
    took = time.monotonic() - start
    assert caught.value.output == b"ready\n"
    assert 2.4 <= took < 10


STUBBORN_GRANDCHILD = """
    import os, signal, sys, time
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    with open(sys.argv[1] + ".tmp", "w") as f:
        f.write(str(os.getpid()))
    os.replace(sys.argv[1] + ".tmp", sys.argv[1])
    time.sleep(60)
"""

STARTS_A_STUBBORN_GRANDCHILD = """
    import os, subprocess, sys, time
    grandchild, marker = sys.argv[1:]
    subprocess.Popen([sys.executable, grandchild, marker], stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    while not os.path.exists(marker):
        time.sleep(0.02)
    print("ready", flush=True)
    time.sleep(60)
"""


@POSIX
@pytest.mark.parametrize("capture", [True, False])
def test_a_grandchild_that_ignores_sigterm_and_holds_no_pipe_is_killed(
        tmp_path, monkeypatch, capture):
    """The first child ends on SIGTERM and closes its pipes at once; the grandchild
    ignores SIGTERM and holds none of them, and still gets SIGKILL after the grace."""
    monkeypatch.setattr(proc, "KILL_GRACE", 0.5)
    marker = tmp_path / "grandchild.pid"
    start = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired) as caught:
        proc.run([PY, script(tmp_path, "tree.py", STARTS_A_STUBBORN_GRANDCHILD),
                  script(tmp_path, "grandchild.py", STUBBORN_GRANDCHILD), str(marker)],
                 timeout_s=2, capture=capture)
    took = time.monotonic() - start
    grandchild = int(marker.read_text())
    try:
        assert caught.value.output == (b"ready\n" if capture else None)
        ident = proc.identity(grandchild)
        assert ident is None or gone(ident, PROC_WAIT_S), "the grandchild outlived the run"
        assert took >= 2.4                  # it had the grace before SIGKILL
    finally:
        try:
            os.kill(grandchild, 9)
        except ProcessLookupError:
            pass


LEAVES_A_GRANDCHILD = """
    import subprocess, sys, time
    grandchild = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"],
                                  stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL)
    print(grandchild.pid, flush=True)
"""


@pytest.mark.parametrize("end_tree", [True, False])
def test_a_run_ends_what_its_child_left_running_only_when_asked(tmp_path, end_tree):
    """The child exits at once and leaves a grandchild that holds none of its pipes."""
    done = proc.run([PY, script(tmp_path, "leaves.py", LEAVES_A_GRANDCHILD)], timeout_s=30,
                    end_tree=end_tree)
    assert done.returncode == 0
    grandchild = int(done.stdout)
    ident = proc.identity(grandchild)
    try:
        if end_tree:
            assert ident is None or gone(ident), "the grandchild outlived the run"
        else:
            assert ident is not None and proc.alive(ident)
    finally:
        if ident is not None and proc.alive(ident):
            os.kill(grandchild, signal.SIGTERM)


ON_WINDOWS = pytest.mark.skipif(sys.platform != "win32", reason="Job Objects are Windows's")


@pytest.fixture
def slow_job(monkeypatch):
    """Putting a process in a Job Object takes a second, longer than a child takes to
    start a process of its own: a child that ran before it was in its job would have
    started that one outside it."""
    from moxi import _win

    assign = _win.Job.assign

    def slow(self, pid):
        time.sleep(1.0)
        assign(self, pid)
    monkeypatch.setattr(_win.Job, "assign", slow)


@ON_WINDOWS
def test_a_run_child_is_in_its_job_before_it_runs(tmp_path, slow_job):
    """The grandchild holds the child's stdout; one outside the job would keep it open
    for its 60 s after the job was terminated."""
    start = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired) as caught:
        proc.run([PY, script(tmp_path, "tree.py", TREE)], timeout_s=5)
    took = time.monotonic() - start
    word, pid = caught.value.output.split()
    grandchild = proc.identity(int(pid))
    try:
        assert word == b"ready"
        assert grandchild is None or gone(grandchild), "the grandchild outlived the run"
        assert took < 30
    finally:
        if grandchild is not None and proc.alive(grandchild):
            os.kill(grandchild.pid, signal.SIGTERM)


@ON_WINDOWS
def test_a_watched_child_is_in_its_job_before_it_runs(tmp_path, slow_job):
    child = proc.spawn([PY, script(tmp_path, "tree.py", TREE)], lifeline="watch",
                       stdout=subprocess.PIPE)
    word, pid = child.stdout.readline().split()
    grandchild = proc.identity(int(pid))
    try:
        child.lifeline.close()
        child.wait(timeout=30)
        assert grandchild is None or gone(grandchild), "the grandchild outlived the lifeline"
    finally:
        child.stdout.close()
        if grandchild is not None and proc.alive(grandchild):
            os.kill(grandchild.pid, signal.SIGTERM)


@ON_WINDOWS
def test_a_watched_child_whose_job_cant_be_made_is_killed_not_left_suspended(tmp_path,
                                                                             monkeypatch):
    from moxi import _win

    started = []
    real_popen = subprocess.Popen

    def recorded(*args, **kwargs):
        child = real_popen(*args, **kwargs)
        started.append(child)
        return child

    def no_job(*_args, **_kwargs):
        raise OSError("no job here")

    monkeypatch.setattr(subprocess, "Popen", recorded)
    monkeypatch.setattr(_win, "Job", no_job)
    with pytest.raises(OSError, match="no job here"):
        proc.spawn([PY, "-c", "import time; time.sleep(60)"], lifeline="watch")
    assert len(started) == 1 and started[0].returncode is not None


def test_a_tree_that_ends_on_sigterm_does_not_wait_out_the_grace(tmp_path, monkeypatch):
    monkeypatch.setattr(proc, "KILL_GRACE", 5)
    start = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired):
        proc.run([PY, script(tmp_path, "tree.py", TREE)], timeout_s=1)
    assert time.monotonic() - start < 4


@POSIX
def test_a_timed_out_run_can_send_sigint_first_and_wait_its_own_grace(tmp_path):
    """A child that stops cleanly on SIGINT gets it first; one that ignores it gets
    SIGKILL once the run's own grace is out."""
    caught = tmp_path / "caught"
    clean = f"""
        import signal, sys, time
        def stop(signum, frame):
            open({str(caught)!r}, "w").write(signal.Signals(signum).name)
            sys.exit(0)
        signal.signal(signal.SIGINT, stop)
        print("ready", flush=True)
        time.sleep(60)
    """
    with pytest.raises(subprocess.TimeoutExpired):
        proc.run([PY, script(tmp_path, "clean.py", clean)], timeout_s=1,
                 first_signal="SIGINT", grace_s=10)
    assert caught.read_text() == "SIGINT"

    deaf = """
        import signal, time
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        time.sleep(60)
    """
    start = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired):
        proc.run([PY, script(tmp_path, "deaf.py", deaf)], timeout_s=1,
                 first_signal="SIGINT", grace_s=1.5)
    assert 2.4 <= time.monotonic() - start < 6


# -- spawn with a lifeline -----------------------------------------------------------------

def test_a_stdin_child_sees_eof_when_the_lifeline_closes(tmp_path):
    marker = tmp_path / "eof"
    reader = f"""
        import sys
        sys.stdin.buffer.read()
        open({str(marker)!r}, "w").close()
    """
    child = proc.spawn([PY, script(tmp_path, "reader.py", reader)])
    assert child.lifeline is child.stdin
    time.sleep(0.2)
    assert child.poll() is None
    child.lifeline.close()
    assert child.wait(timeout=30) == 0
    assert marker.exists()


FD_CHILD = """
    import os, threading
    from moxi import proc
    closed = threading.Event()
    proc.lifeline(on_close=closed.set)
    print("env", proc.LIFELINE_ENV in os.environ, flush=True)
    closed.wait(30)
    print("closed", closed.is_set(), flush=True)
"""


def test_an_fd_child_keeps_stdin_free_and_hears_the_close(tmp_path):
    child = proc.spawn([PY, script(tmp_path, "fd.py", FD_CHILD)], lifeline="fd",
                       stdout=subprocess.PIPE)
    assert child.stdin is None
    assert read_line(child) == b"env False\n"
    time.sleep(0.2)
    assert child.poll() is None
    child.lifeline.close()
    assert read_line(child) == b"closed True\n"
    assert child.wait(timeout=30) == 0
    child.stdout.close()


# A parent that forks a holder of the lifeline's write end and then execs into the child
# with `exec_env`, as a wrapper that becomes its harness does. It prints the holder's pid.
EXECS = """
    import os, signal, sys, time
    from moxi import proc
    read_end, write_end = os.pipe()
    holder = os.fork()
    if holder == 0:
        os.close(read_end)
        while True:
            time.sleep(60)
    os.close(write_end)
    print(holder, flush=True)
    env = proc.exec_env(read_end, {**os.environ, "ONLY": "yes"})
    os.execve(sys.executable, [sys.executable, sys.argv[1]], env)
"""

EXECED = """
    import os, threading
    from moxi import proc
    closed = threading.Event()
    kind = proc.lifeline_kind()
    proc.lifeline(on_close=closed.set)
    print(kind, os.environ.get("ONLY"), proc.LIFELINE_ENV in os.environ, flush=True)
    print("closed", closed.wait(30), flush=True)
"""


@POSIX
def test_an_execd_child_holds_the_lifeline_and_ends_when_its_holder_is_killed(tmp_path):
    import signal

    child = subprocess.Popen([PY, script(tmp_path, "execs.py", EXECS),
                              script(tmp_path, "execed.py", EXECED)],
                             stdout=subprocess.PIPE)
    holder = int(child.stdout.readline())
    try:
        assert read_line(child) == b"fd yes False\n"
        time.sleep(0.2)
        assert child.poll() is None
        os.kill(holder, signal.SIGKILL)
        assert read_line(child) == b"closed True\n"
        assert child.wait(timeout=30) == 0
    finally:
        try:
            os.kill(holder, signal.SIGKILL)
        except ProcessLookupError:
            pass
        child.stdout.close()


@POSIX
def test_exec_env_names_the_fd_and_leaves_the_given_env_alone(monkeypatch):
    monkeypatch.setenv(proc.LIFELINE_ENV, "0")
    read_end, write_end = os.pipe()
    try:
        assert not os.get_inheritable(read_end)
        given = {"PATH": "p", proc.LIFELINE_ENV: "9"}
        env = proc.exec_env(read_end, given)
        assert os.get_inheritable(read_end)
        assert env[proc.LIFELINE_ENV] == str(read_end)
        assert env["PATH"] == "p" and _mark.STARTED_BY_ENV in env
        assert given == {"PATH": "p", proc.LIFELINE_ENV: "9"}
        assert proc.exec_env(read_end)[proc.LIFELINE_ENV] == str(read_end)
        assert os.environ[proc.LIFELINE_ENV] == "0"
    finally:
        os.close(read_end)
        os.close(write_end)


def test_exec_env_refuses_on_windows(monkeypatch):
    monkeypatch.setattr(proc, "_WINDOWS", True)
    with pytest.raises(OSError):
        proc.exec_env(5)


def test_the_default_close_interrupts_the_main_thread(tmp_path):
    interrupted = """
        import signal, sys, time
        from moxi import proc
        signal.signal(signal.SIGINT, signal.default_int_handler)  # even if inherited ignored
        proc.lifeline()
        try:
            # Inside the try: the interrupt can come as soon as the parent reads this.
            print("ready", flush=True)
            time.sleep(60)
        except KeyboardInterrupt:
            sys.exit(7)
    """
    child = proc.spawn([PY, script(tmp_path, "int.py", interrupted)], lifeline="fd",
                       stdout=subprocess.PIPE)
    assert read_line(child) == b"ready\n"
    child.lifeline.close()
    assert child.wait(timeout=30) == 7
    child.stdout.close()


def test_the_default_close_ends_a_process_that_ignores_the_interrupt(tmp_path):
    deaf = """
        import signal, time
        from moxi import proc
        signal.signal(signal.SIGINT, signal.default_int_handler)
        proc.EXIT_GRACE = 0.5
        proc.lifeline()
        ready = False
        while True:
            try:
                if not ready:
                    ready = True
                    print("ready", flush=True)
                time.sleep(60)
            except KeyboardInterrupt:
                pass
    """
    child = proc.spawn([PY, script(tmp_path, "deaf.py", deaf)], lifeline="fd",
                       stdout=subprocess.PIPE)
    assert read_line(child) == b"ready\n"
    child.lifeline.close()
    assert child.wait(timeout=30) == 1
    child.stdout.close()


def test_a_child_on_stdin_calls_lifeline_without_the_variable(tmp_path):
    on_stdin = """
        import threading
        from moxi import proc
        closed = threading.Event()
        proc.lifeline(on_close=closed.set)
        print("ready", flush=True)
        raise SystemExit(0 if closed.wait(30) else 1)
    """
    child = proc.spawn([PY, script(tmp_path, "stdin.py", on_stdin)], stdout=subprocess.PIPE)
    assert read_line(child) == b"ready\n"
    child.lifeline.close()
    assert child.wait(timeout=30) == 0
    child.stdout.close()


MIDDLE = """
    import subprocess, sys, time
    from moxi import proc
    kind, argv = sys.argv[1], sys.argv[2:]
    child = proc.spawn(argv, lifeline=kind, stdout=subprocess.DEVNULL)
    print(child.pid, flush=True)
    time.sleep(60)
"""

COOPERATIVE = """
    import time
    from moxi import proc
    proc.lifeline()
    time.sleep(60)
"""


@pytest.mark.parametrize("kind", ["stdin", "fd", "watch"])
def test_the_child_ends_when_its_parent_is_killed(tmp_path, kind):
    if kind == "watch":
        argv = [PY, script(tmp_path, "tree.py", TREE)]
    else:
        argv = [PY, script(tmp_path, "coop.py", COOPERATIVE)]
    middle = subprocess.Popen([PY, script(tmp_path, "middle.py", MIDDLE), kind, *argv],
                              stdout=subprocess.PIPE)
    try:
        pid = int(middle.stdout.readline())
        child = wait_for(lambda: proc.identity(pid))
        assert child is not None
        time.sleep(0.3)
        assert proc.alive(child)
        middle.kill()
        middle.wait(timeout=30)
        assert gone(child, PROC_WAIT_S)
    finally:
        middle.stdout.close()
        if middle.poll() is None:
            middle.kill()
            middle.wait()


@POSIX
def test_a_watched_child_stays_in_this_group_and_its_tree_is_killed(tmp_path):
    child = proc.spawn([PY, script(tmp_path, "tree.py", TREE)], lifeline="watch",
                       stdout=subprocess.PIPE)
    word, pid = child.stdout.readline().split()
    grandchild = proc.identity(int(pid))
    assert os.getpgid(child.pid) == os.getpgrp()
    assert os.getsid(child.pid) == os.getsid(0)
    assert os.getsid(child.watchdog.pid) == child.watchdog.pid
    child.lifeline.close()
    assert child.wait(timeout=30) == -15
    assert gone(grandchild)
    assert child.watchdog.wait(timeout=30) == 0
    child.stdout.close()


@POSIX
def test_the_watchdog_kills_a_child_that_ignores_sigterm(tmp_path):
    stubborn = """
        import signal, time
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        print("ready", flush=True)
        time.sleep(60)
    """
    child = proc.spawn([PY, script(tmp_path, "stubborn.py", stubborn)], lifeline="watch",
                       stdout=subprocess.PIPE)
    assert read_line(child) == b"ready\n"
    start = time.monotonic()
    child.lifeline.close()
    assert child.wait(timeout=30) == -9
    assert time.monotonic() - start >= _watch.GRACE - 0.5
    child.stdout.close()


@POSIX
def test_the_watchdog_leaves_when_the_child_ends_by_itself(tmp_path):
    child = proc.spawn([PY, "-c", "pass"], lifeline="watch")
    assert child.wait(timeout=30) == 0
    assert child.watchdog.wait(timeout=30) == 0
    child.lifeline.close()


# -- tie -----------------------------------------------------------------------------------

TIE_MIDDLE = """
    import subprocess, sys, time
    from moxi import proc
    child = proc.tie([sys.executable, sys.argv[1]], stdout=subprocess.PIPE)
    word, grandchild = child.stdout.readline().split()
    print(child.pid, int(grandchild), flush=True)
    time.sleep(60)
"""


def test_tie_close_ends_a_child_and_its_grandchild(tmp_path):
    # On Windows the test's interpreter is usually a launcher that starts the real one
    # at once, so the grandchild here is two or three processes down.
    child = proc.tie([PY, script(tmp_path, "tree.py", TREE)], stdout=subprocess.PIPE)
    word, pid = child.stdout.readline().split()
    grandchild = proc.identity(int(pid))
    child.lifeline.close()
    code = child.wait(timeout=30)
    if sys.platform != "win32":
        assert code == -15
    assert gone(grandchild)
    child.stdout.close()


@POSIX
def test_tie_leaves_a_child_in_its_own_session_and_group(tmp_path):
    child = proc.tie([PY, script(tmp_path, "tree.py", TREE)], stdout=subprocess.PIPE,
                     start_new_session=True)
    assert os.getsid(child.pid) == child.pid
    assert os.getpgid(child.pid) == child.pid
    word, pid = child.stdout.readline().split()
    grandchild = proc.identity(int(pid))
    child.lifeline.close()
    child.wait(timeout=30)
    assert gone(grandchild)
    child.stdout.close()


def test_tie_returns_its_started_child_with_the_options_given(tmp_path):
    code = ("import os, sys; print(os.environ['ONLY'], os.getcwd(), flush=True); "
            "sys.stdin.read()")
    child = proc.tie([PY, "-c", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                     env=child_env(ONLY="given"), cwd=tmp_path, text=True)
    assert isinstance(child, subprocess.Popen)
    only, cwd = child.stdout.readline().split()
    assert (only, Path(cwd).resolve()) == ("given", tmp_path.resolve())
    child.stdin.close()
    child.wait(timeout=30)
    child.stdout.close()
    child.lifeline.close()


class _FakeWindowsChild:
    def __init__(self, events, args, **options):
        self.pid = 4242
        self.args = args
        self.options = options
        self.events = events
        events.append(("start", args, options.get("creationflags")))

    def kill(self):
        self.events.append(("kill", self.pid))

    def wait(self, timeout=None):
        self.events.append(("wait", self.pid))
        return 1


def _fake_windows(monkeypatch, *, resume_fails=False):
    """Windows' `Job` and Win32 calls faked, keeping `Job.start` as it is."""
    from moxi import _win

    events = []
    job_start = _win.Job.start

    class FakeJob:
        def __init__(self, *, kill_on_close=False, breakaway=False):
            events.append(("job", kill_on_close))

        def start(self, args, **options):
            events.append(("job start", args))
            return job_start(self, args, **options)

        def assign(self, pid):
            events.append(("assign", pid))

        def close(self):
            events.append(("close job",))

    def resume(pid):
        events.append(("resume", pid))
        if resume_fails:
            raise PermissionError("resuming refused")

    monkeypatch.setattr(proc, "_WINDOWS", True)
    monkeypatch.setattr(_win, "Job", FakeJob)
    monkeypatch.setattr(_win, "_resume", resume)
    monkeypatch.setattr(subprocess, "Popen",
                        lambda args, **options: _FakeWindowsChild(events, args, **options))
    return events, FakeJob


def test_tie_on_windows_starts_the_child_through_its_job_and_lets_it_run_once_in_it(
        monkeypatch):
    from moxi import _win

    events, fake_job = _fake_windows(monkeypatch)
    group = subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0x200
    child = proc.tie(["server", "--port", "0"], creationflags=group, cwd="somewhere")
    assert events == [
        ("job", True),
        ("job start", ["server", "--port", "0"]),
        ("start", ["server", "--port", "0"], group | _win._CREATE_SUSPENDED),
        ("assign", 4242),
        ("resume", 4242),
    ]
    assert child.options["cwd"] == "somewhere"
    assert isinstance(child.lifeline, fake_job)


@pytest.mark.parametrize("given", [{}, {"env": None}])
def test_tie_with_no_env_gives_the_child_a_copy_of_this_process_s(monkeypatch, given):
    _fake_windows(monkeypatch)
    monkeypatch.setenv("MOXI_TIE_NOTE", "from-this-process")
    child = proc.tie(["server"], **given)
    assert child.options["env"] == dict(os.environ)
    assert child.options["env"] is not os.environ
    assert proc.tie(["server"], env={"ONLY": "given"}).options["env"] == {"ONLY": "given"}


def test_tie_on_windows_ends_a_child_it_could_not_let_run(monkeypatch):
    events, _ = _fake_windows(monkeypatch, resume_fails=True)
    with pytest.raises(PermissionError):
        proc.tie(["server"])
    assert events[-3:] == [("kill", 4242), ("wait", 4242), ("close job",)]


def test_tie_ends_its_child_when_the_caller_is_killed(tmp_path):
    middle = subprocess.Popen(
        [PY, script(tmp_path, "tie_middle.py", TIE_MIDDLE),
         script(tmp_path, "tree.py", TREE)], stdout=subprocess.PIPE)
    try:
        pid, grandchild_pid = map(int, middle.stdout.readline().split())
        child = wait_for(lambda: proc.identity(pid))
        grandchild = wait_for(lambda: proc.identity(grandchild_pid))
        assert child is not None and grandchild is not None
        middle.kill()
        middle.wait(timeout=30)
        assert gone(child)
        assert gone(grandchild)
    finally:
        middle.stdout.close()
        if middle.poll() is None:
            middle.kill()
            middle.wait()


# -- Handle ----------------------------------------------------------------------------------

def test_handle_waits_and_reports_the_end_of_a_real_child(tmp_path):
    child = subprocess.Popen([PY, "-c", "import time; time.sleep(60)"])
    try:
        ident = proc.identity(child.pid)
        with proc.Handle.open(child.pid, ident.started) as handle:  # noqa: MX3 -- a process handle, not an open file
            if sys.platform == "darwin" or _has_pidfds():
                assert handle.fileno() >= 0
            assert not handle.ended()
            assert not handle.wait(0.2)
            child.terminate()
            assert handle.wait(30)
            assert handle.ended()
        child.wait(timeout=30)
    finally:
        if child.poll() is None:
            child.kill()
            child.wait()


@POSIX
def test_handle_end_kills_a_child_that_ignores_sigterm_after_the_grace(tmp_path):
    stubborn = """
        import signal, time
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        print("ready", flush=True)
        time.sleep(60)
    """
    child = subprocess.Popen([PY, script(tmp_path, "stubborn.py", stubborn)],
                             stdout=subprocess.PIPE)
    assert child.stdout.readline() == b"ready\n"
    handle = proc.Handle.open(child.pid, proc.identity(child.pid).started)
    start = time.monotonic()
    handle.end(grace_s=0.5)
    assert child.wait(timeout=30) == -9
    assert time.monotonic() - start >= 0.4
    assert handle.ended()
    handle.close()
    child.stdout.close()


def test_handle_refuses_a_wrong_start_time_and_a_missing_pid():
    child = subprocess.Popen([PY, "-c", "import time; time.sleep(60)"])
    try:
        ident = proc.identity(child.pid)
        with pytest.raises(ProcessLookupError):
            proc.Handle.open(child.pid, ident.started - 10)
        with pytest.raises(ProcessLookupError):
            proc.Handle.open(2 ** 22 + 12345, 0.0)
    finally:
        child.kill()
        child.wait()


def _has_pidfds() -> bool:
    import signal

    return (sys.platform.startswith("linux") and hasattr(os, "pidfd_open")
            and hasattr(signal, "pidfd_send_signal"))


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux only")
@pytest.mark.parametrize("missing", ["python", "kernel"])
def test_handle_without_pidfds_polls_its_process_and_ends_it_by_pid(
        tmp_path, monkeypatch, missing):
    import errno

    if missing == "python":
        monkeypatch.delattr(os, "pidfd_open", raising=False)
    else:
        def no_syscall(pid, flags=0):
            raise OSError(errno.ENOSYS, "Function not implemented")

        monkeypatch.setattr(os, "pidfd_open", no_syscall, raising=False)
    stubborn = """
        import signal, time
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        print("ready", flush=True)
        time.sleep(60)
    """
    child = subprocess.Popen([PY, script(tmp_path, "stubborn.py", stubborn)],
                             stdout=subprocess.PIPE)
    try:
        assert child.stdout.readline() == b"ready\n"
        ident = proc.identity(child.pid)
        with pytest.raises(ProcessLookupError):
            proc.Handle.open(child.pid, ident.started - 10)
        # A handle whose start time no longer matches the pid's reads as ended and
        # sends the pid nothing.
        stale = proc.Handle(child.pid, ident.started - 10)
        assert stale.ended()
        stale.end(grace_s=0.1)
        assert child.poll() is None
        stale.close()

        with proc.Handle.open(child.pid, ident.started) as handle:  # noqa: MX3 -- a process handle, not an open file
            with pytest.raises(OSError):
                handle.fileno()
            assert not handle.ended()
            assert not handle.wait(0.2)
            start = time.monotonic()
            handle.end(grace_s=0.5)
            assert time.monotonic() - start >= 0.4
            assert handle.ended()
            assert handle.wait(0)
        assert child.wait(timeout=30) == -9
    finally:
        if child.poll() is None:
            child.kill()
            child.wait()
        child.stdout.close()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_handle_on_windows_waits_ends_and_has_no_fileno():
    child = subprocess.Popen([PY, "-c", "import time; time.sleep(60)"])
    handle = proc.Handle.open(child.pid, proc.identity(child.pid).started)
    assert not handle.ended()
    with pytest.raises(OSError):
        handle.fileno()
    handle.end(grace_s=0.1)
    child.wait(timeout=30)
    assert handle.ended()
    handle.close()


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS kqueue is not inherited across fork")
def test_handle_taken_after_fork_on_macos_waits_on_the_process():
    child = subprocess.Popen([PY, "-c", "import time; time.sleep(60)"])
    ident = proc.identity(child.pid)
    read_end, write_end = os.pipe()
    forked = os.fork()
    if forked == 0:  # the waiting process: the handle is taken here, after the fork
        try:
            os.close(read_end)
            with proc.Handle.open(child.pid, ident.started) as handle:  # noqa: MX3 -- a process handle, not an open file
                os.write(write_end, b"ready")
                os.close(write_end)
                os._exit(0 if handle.wait(30) and handle.ended() else 1)
        except BaseException:
            os._exit(2)
    os.close(write_end)
    try:
        assert os.read(read_end, 5) == b"ready"
        child.terminate()
        _, status = os.waitpid(forked, 0)
        assert os.waitstatus_to_exitcode(status) == 0
        child.wait(timeout=30)
    finally:
        os.close(read_end)
        if child.poll() is None:
            child.kill()
            child.wait()


@pytest.mark.parametrize("ended_meanwhile", [True, False])
def test_handle_end_on_windows_answers_a_refused_terminate_by_whether_it_ended(
        monkeypatch, ended_meanwhile):
    from moxi import _win

    def refuse(handle):
        raise PermissionError("access denied")

    monkeypatch.setattr(_win, "terminate_process", refuse)
    monkeypatch.setattr(_win, "close_handle", lambda handle: None)
    handle = proc.Handle(1, 0.0, win_handle=7)
    monkeypatch.setattr(handle, "ended", lambda: False)
    monkeypatch.setattr(_win, "wait_process", lambda handle, timeout_ms: ended_meanwhile)
    if ended_meanwhile:
        handle.end()
        assert handle._ended
    else:
        with pytest.raises(PermissionError):
            handle.end()
    handle.close()


@POSIX
def test_the_watchdog_refuses_bad_arguments(capsys):
    assert _watch.main([]) == 2
    assert _watch.main(["x"]) == 2
    assert _watch.main(["123"]) == 2
    assert _watch.main(["1", "100.5"]) == 2
    assert _watch.main(["123", "soon"]) == 2
    assert _watch.main(["123", "nan"]) == 2
    assert "usage" in capsys.readouterr().err


def test_spawn_refuses_a_windows_command_off_windows():
    if sys.platform == "win32":
        return
    with pytest.raises(ValueError, match="windows_command is a Windows command line"):
        proc.spawn([PY, "-c", "pass"], windows_command='cmd.exe /d /s /c "x"')


def test_spawn_refuses_what_does_not_fit():
    with pytest.raises(ValueError, match="one of stdin, fd, watch"):
        proc.spawn([PY, "-c", "pass"], lifeline="pipe")
    with pytest.raises(ValueError, match="no lifeline"):
        proc.spawn([PY, "-c", "pass"], detached=True, lifeline="stdin")
    with pytest.raises(ValueError, match="output="):
        proc.spawn([PY, "-c", "pass"], detached=True, stdout=subprocess.PIPE)
    with pytest.raises(ValueError, match="for a detached child"):
        proc.spawn([PY, "-c", "pass"], output="x.log")


def test_spawn_passes_env_as_given_and_cwd(tmp_path):
    code = "import os; print(os.environ.get('ONLY'), os.environ.get('XDG_CONFIG_HOME'), os.getcwd())"
    child = proc.spawn([PY, "-c", code], env=child_env(ONLY="yes"), cwd=tmp_path,
                       stdout=subprocess.PIPE)
    out, _ = child.communicate(timeout=30)
    only, home, cwd = out.decode().split()
    assert (only, home) == ("yes", "None")
    assert Path(cwd).resolve() == tmp_path.resolve()


# -- what a child knows of its lifeline ----------------------------------------------------

KIND = """
    import os
    from moxi import proc
    print(proc.lifeline_kind(), os.environ.get(proc.LIFELINE_ENV), flush=True)
"""


@pytest.fixture
def unread(monkeypatch):
    """This process as a child that has not called `lifeline()`, whose parent set no
    `MOXI_LIFELINE_FD`, with the lifeline's thread never started."""
    monkeypatch.setattr(proc, "_lifeline_value", proc._UNREAD)
    monkeypatch.delenv(proc.LIFELINE_ENV, raising=False)
    held = []
    monkeypatch.setattr(proc, "_hold", lambda fd, on_close: held.append(fd))
    return held


def _said(child: subprocess.Popen) -> str:
    out, _ = child.communicate(timeout=30)
    return out.decode().strip()


@pytest.mark.parametrize("given", [False, True], ids=["inherited", "env-given"])
def test_a_stdin_child_sees_the_variable_at_0_and_reads_stdin(tmp_path, monkeypatch, given):
    monkeypatch.delenv(proc.LIFELINE_ENV, raising=False)
    env = child_env(ONLY="yes") if given else None
    child = proc.spawn([PY, script(tmp_path, "kind.py", KIND)], env=env,
                       stdout=subprocess.PIPE)
    assert _said(child) == "stdin 0"


def test_a_stdin_child_of_a_child_sees_0_not_its_parents_value(tmp_path, monkeypatch):
    monkeypatch.setenv(proc.LIFELINE_ENV, "7")
    child = proc.spawn([PY, script(tmp_path, "kind.py", KIND)],
                       env=child_env(**{proc.LIFELINE_ENV: "9"}), stdout=subprocess.PIPE)
    assert _said(child) == "stdin 0"


def test_a_stdin_child_of_a_parent_that_sets_no_variable_reads_none(tmp_path, monkeypatch):
    # A parent built before stdin lifelines named themselves: stdin is a pipe it holds,
    # and the environment says nothing, so the child can't know of the lifeline.
    monkeypatch.delenv(proc.LIFELINE_ENV, raising=False)
    child = subprocess.Popen([PY, script(tmp_path, "kind.py", KIND)], env=child_env(),
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        assert _said(child) == "None None"
    finally:
        child.stdin.close()


def test_an_fd_child_reads_fd(tmp_path, monkeypatch):
    monkeypatch.setenv(proc.LIFELINE_ENV, "7")
    child = proc.spawn([PY, script(tmp_path, "kind.py", KIND)], lifeline="fd",
                       stdout=subprocess.PIPE)
    kind, value = _said(child).split()
    assert kind == "fd"
    assert value not in ("0", "7")
    child.lifeline.close()


@POSIX
@pytest.mark.parametrize("stale", ["none", "inherited", "env-given"])
def test_a_watched_child_reads_none(tmp_path, monkeypatch, stale):
    monkeypatch.delenv(proc.LIFELINE_ENV, raising=False)
    env = None
    if stale == "inherited":
        monkeypatch.setenv(proc.LIFELINE_ENV, "7")
    elif stale == "env-given":
        env = child_env(**{proc.LIFELINE_ENV: "7"})
    child = proc.spawn([PY, script(tmp_path, "kind.py", KIND)], lifeline="watch", env=env,
                       stdout=subprocess.PIPE)
    assert _said(child) == "None None"
    child.lifeline.close()
    assert child.watchdog.wait(timeout=30) == 0


@pytest.mark.parametrize("stale", ["none", "inherited", "env-given"])
def test_a_detached_child_reads_none(tables, tmp_path, monkeypatch, stale):
    monkeypatch.delenv(proc.LIFELINE_ENV, raising=False)
    env = None
    if stale == "inherited":
        monkeypatch.setenv(proc.LIFELINE_ENV, "7")
    elif stale == "env-given":
        env = child_env(**{proc.LIFELINE_ENV: "7"})
    log = tmp_path / "kind.log"
    pid = proc.spawn([PY, script(tmp_path, "kind.py", KIND)], detached=True, output=log,
                     env=env)
    assert _until_ended(pid) == 0
    assert log.read_text().strip() == "None None"


def test_a_plain_child_reads_none(tmp_path, monkeypatch):
    monkeypatch.delenv(proc.LIFELINE_ENV, raising=False)
    child = subprocess.Popen([PY, script(tmp_path, "kind.py", KIND)], stdout=subprocess.PIPE)
    assert _said(child) == "None None"


@pytest.mark.parametrize("value, kind", [
    ("0", "stdin"), ("00", "stdin"), ("3", "fd"), ("1234", "fd"), ("-1", None), ("x", None),
    ("", None), (" 3", None), ("3.0", None), ("٣", None), ("+3", None)])
def test_lifeline_kind_reads_the_variable_and_nothing_else(unread, monkeypatch, value, kind):
    monkeypatch.setenv(proc.LIFELINE_ENV, value)
    assert proc.lifeline_kind() == kind


def test_lifeline_kind_with_the_variable_unset_is_none(unread):
    assert proc.lifeline_kind() is None


def test_lifeline_kind_checks_no_descriptor_is_open(unread, monkeypatch):
    read_end, write_end = os.pipe()
    os.close(read_end)
    os.close(write_end)
    monkeypatch.setenv(proc.LIFELINE_ENV, str(read_end))
    assert proc.lifeline_kind() == "fd"


@pytest.mark.parametrize("value, kind", [("0", "stdin"), ("5", "fd"), (None, None)])
def test_lifeline_kind_after_lifeline_answers_what_it_read(unread, monkeypatch, value, kind):
    if value is not None:
        monkeypatch.setenv(proc.LIFELINE_ENV, value)
    assert proc.lifeline_kind() == kind
    proc.lifeline(on_close=lambda: None)
    assert proc.LIFELINE_ENV not in os.environ
    assert proc.lifeline_kind() == kind
    proc.lifeline(on_close=lambda: None)
    assert proc.lifeline_kind() == kind
    monkeypatch.setenv(proc.LIFELINE_ENV, "9")  # set again after: the first read stands
    assert proc.lifeline_kind() == kind


def test_a_second_lifeline_holds_what_the_first_read(unread, monkeypatch):
    monkeypatch.setenv(proc.LIFELINE_ENV, "5")
    msvcrt = _FakeMsvcrt()
    monkeypatch.setitem(sys.modules, "msvcrt", msvcrt)  # on Windows 5 names a handle
    proc.lifeline(on_close=lambda: None)
    proc.lifeline(on_close=lambda: None)
    if sys.platform == "win32":
        assert (msvcrt.opened, unread) == ([5, 5], [99, 99])
    else:
        assert unread == [5, 5]


@pytest.mark.parametrize("value", [None, "", "0"], ids=["unset", "empty", "zero"])
def test_lifeline_holds_stdin_when_the_variable_is_unset_empty_or_0(unread, monkeypatch,
                                                                     value):
    if value is not None:
        monkeypatch.setenv(proc.LIFELINE_ENV, value)
    proc.lifeline(on_close=lambda: None)
    assert unread == [0]


@pytest.mark.parametrize("value", ["-1", "x", " 3"])
def test_lifeline_refuses_a_malformed_value_and_kind_stays_none(unread, monkeypatch, value):
    monkeypatch.setenv(proc.LIFELINE_ENV, value)
    with pytest.raises(ValueError, match=proc.LIFELINE_ENV):
        proc.lifeline(on_close=lambda: None)
    assert unread == []
    assert proc.LIFELINE_ENV not in os.environ
    assert proc.lifeline_kind() is None


class _FakeMsvcrt:
    def __init__(self):
        self.opened = []

    def open_osfhandle(self, handle, flags):
        self.opened.append(handle)
        return 99


@pytest.mark.parametrize("value, opened, held", [("0", [], [0]), ("1234", [1234], [99])],
                         ids=["stdin", "handle"])
def test_on_windows_0_is_stdin_and_never_a_handle(unread, monkeypatch, value, opened, held):
    msvcrt = _FakeMsvcrt()
    monkeypatch.setitem(sys.modules, "msvcrt", msvcrt)
    monkeypatch.setattr(proc, "_WINDOWS", True)
    monkeypatch.setenv(proc.LIFELINE_ENV, value)
    proc.lifeline(on_close=lambda: None)
    assert msvcrt.opened == opened
    assert unread == held


def test_on_windows_every_spelling_of_the_variable_is_taken_out(monkeypatch):
    monkeypatch.setattr(proc, "_WINDOWS", True)
    given = {"PATH": "p", "moxi_lifeline_fd": "7", "Moxi_Lifeline_Fd": "8",
             proc.LIFELINE_ENV: "9"}
    mark = {_mark.STARTED_BY_ENV: _mark.program}
    assert proc._lifeline_env(given, None) == {"PATH": "p", **mark}
    assert proc._lifeline_env(given, "0") == {"PATH": "p", proc.LIFELINE_ENV: "0", **mark}
    assert given["moxi_lifeline_fd"] == "7"  # the caller's mapping is left alone


AFTER = """
    import os, subprocess, sys, threading
    from moxi import proc
    value = os.environ.get(proc.LIFELINE_ENV)
    before = proc.lifeline_kind()
    closed = threading.Event()
    proc.lifeline(on_close=closed.set)
    after = proc.lifeline_kind()
    plain = subprocess.run(
        [sys.executable, "-c", "import os; print(os.environ.get(%r))" % proc.LIFELINE_ENV],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, text=True).stdout.strip()
    print(value != "0", before, after, plain, flush=True)
    print("closed", closed.wait(30), flush=True)
"""


@pytest.mark.parametrize("kind", ["stdin", "fd"])
def test_in_a_child_lifeline_keeps_the_kind_and_passes_no_variable_on(tmp_path, kind):
    child = proc.spawn([PY, script(tmp_path, "after.py", AFTER)], lifeline=kind,
                       stdout=subprocess.PIPE)
    named, before, after, plain = child.stdout.readline().decode().split()
    assert named == str(kind == "fd")  # stdin's value is 0, fd's another number
    assert (before, after, plain) == (kind, kind, "None")
    time.sleep(0.2)
    assert child.poll() is None
    child.lifeline.close()
    assert read_line(child) == b"closed True\n"
    assert child.wait(timeout=30) == 0
    child.stdout.close()


# -- spawn detached ------------------------------------------------------------------------

DETACHED = """
    import os, sys
    print("out", os.environ.get("ONLY"), repr(sys.stdin.read()), flush=True)
    print("err", file=sys.stderr, flush=True)
    if hasattr(os, "getsid"):
        print("session", os.getsid(0) == os.getpid(), flush=True)
    print("done", flush=True)
"""


def test_a_detached_child_appends_to_its_output_and_returns_its_pid(tmp_path):
    log = tmp_path / "logs" / "child.log"
    log.parent.mkdir()
    log.write_text("old\n")
    pid = proc.spawn([PY, script(tmp_path, "d.py", DETACHED)], detached=True, output=log,
                     env=child_env(ONLY="yes"), cwd=tmp_path)
    assert isinstance(pid, int)
    assert wait_for(lambda: "done" in log.read_text(), 30)
    lines = log.read_text().splitlines()
    assert lines[0] == "old"
    assert "out yes ''" in lines
    assert "err" in lines
    if sys.platform != "win32":
        assert "session True" in lines


@POSIX
def test_a_detached_output_file_is_created_0600(tmp_path):
    log = tmp_path / "new" / "child.log"
    proc.spawn([PY, "-c", "print('done', flush=True)"], detached=True, output=log)
    assert wait_for(lambda: log.exists() and "done" in log.read_text(), 30)
    assert stat.S_IMODE(log.stat().st_mode) == 0o600


@POSIX
def test_each_dir_a_detached_output_file_needs_is_made_0700(tmp_path):
    log = tmp_path / "a" / "b" / "child.log"
    before = stat.S_IMODE(tmp_path.stat().st_mode)
    old = os.umask(0)
    try:
        proc.spawn([PY, "-c", "print('done', flush=True)"], detached=True, output=log)
    finally:
        os.umask(old)
    assert wait_for(lambda: log.exists() and "done" in log.read_text(), 30)
    for level in (tmp_path / "a", tmp_path / "a" / "b"):
        assert stat.S_IMODE(level.stat().st_mode) == 0o700
    assert stat.S_IMODE(tmp_path.stat().st_mode) == before


def test_a_detached_child_without_output_writes_nowhere(work):
    pid = proc.spawn([PY, "-c", "print('lost')"], detached=True, cwd=work)
    ident = proc.identity(pid)
    assert ident is None or gone(ident)
    assert list(work.iterdir()) == []


@POSIX
def test_an_ended_detached_child_is_reaped_by_the_next_spawn(tmp_path):
    import psutil

    first = proc.spawn([PY, "-c", "pass"], detached=True)
    assert wait_for(lambda: psutil.Process(first).status() == psutil.STATUS_ZOMBIE)
    proc.spawn([PY, "-c", "pass"], detached=True)
    assert not psutil.pid_exists(first) or psutil.Process(first).ppid() != os.getpid()


# -- status --------------------------------------------------------------------------------

@pytest.fixture
def tables(monkeypatch):
    """Fresh tables of kept detached children and unread codes, so what other tests left
    in them neither answers here nor counts toward the bound."""
    from collections import deque

    monkeypatch.setattr(proc, "_detached", [])
    monkeypatch.setattr(proc, "_codes", deque())


def _ended_unreaped(pid: int) -> bool:
    """Whether `pid` has ended and is still waiting to be reaped (Linux: a zombie)."""
    if not sys.platform.startswith("linux"):
        import psutil

        try:
            return psutil.Process(pid).status() == psutil.STATUS_ZOMBIE
        except psutil.Error:
            return False
    try:
        with open(f"/proc/{pid}/stat") as fh:
            return fh.read().rpartition(")")[2].split()[0] == "Z"
    except OSError:
        return False


def _until_ended(pid: int, timeout: float = 30.0) -> int:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        code = proc.status(pid)
        if code is not None:
            return code
        time.sleep(0.02)
    raise AssertionError(f"detached child {pid} did not end in {timeout} s")


def test_status_reads_a_running_child_as_none_then_its_code_once(tables, tmp_path):
    gate = tmp_path / "go"
    pid = proc.spawn([PY, "-c", textwrap.dedent(f"""
        import os, sys, time
        while not os.path.exists({str(gate)!r}):
            time.sleep(0.02)
        sys.exit(3)
        """)], detached=True)
    assert proc.status(pid) is None
    assert proc.status(pid) is None  # a running child is answered as often as asked
    gate.touch()
    assert _until_ended(pid) == 3
    with pytest.raises(LookupError):
        proc.status(pid)


@POSIX
def test_status_of_a_killed_child_is_minus_its_signal(tables):
    import signal

    pid = proc.spawn([PY, "-c", "import time; time.sleep(60)"], detached=True)
    assert proc.status(pid) is None
    os.kill(pid, signal.SIGKILL)
    assert _until_ended(pid) == -signal.SIGKILL


@pytest.mark.parametrize("pid", [0, -1, True, "1", None])
def test_status_of_what_is_not_a_pid_raises_lookup_error(tables, pid):
    with pytest.raises(LookupError):
        proc.status(pid)


def test_status_of_a_process_not_started_detached_raises_lookup_error(tables):
    with pytest.raises(LookupError):
        proc.status(os.getpid())
    child = subprocess.Popen([PY, "-c", "import sys; sys.stdin.read()"],
                             stdin=subprocess.PIPE)
    try:
        with pytest.raises(LookupError):
            proc.status(child.pid)
    finally:
        child.stdin.close()
        child.wait(timeout=PROC_WAIT_S)


@POSIX
def test_an_ended_childs_code_is_kept_across_the_next_spawn_that_reaps_it(tables):
    first = proc.spawn([PY, "-c", "import sys; sys.exit(3)"], detached=True)
    assert wait_for(lambda: _ended_unreaped(first), 30)
    second = proc.spawn([PY, "-c", "import time; time.sleep(60)"], detached=True)
    try:
        # Reaped by the spawn: no zombie is left, whatever has the pid now is not ours.
        assert not _ended_unreaped(first)
        import psutil

        assert not psutil.pid_exists(first) or psutil.Process(first).ppid() != os.getpid()
        assert proc.status(first) == 3
        with pytest.raises(LookupError):
            proc.status(first)
    finally:
        os.kill(second, 9)
        _until_ended(second)


@POSIX
def test_past_the_bound_the_oldest_unread_code_is_dropped(tables, monkeypatch):
    monkeypatch.setattr(proc, "CODES_KEPT", 2)
    pids = []
    for code in (1, 2, 3):
        pids.append(proc.spawn([PY, "-c", f"import sys; sys.exit({code})"], detached=True))
        assert wait_for(lambda: _ended_unreaped(pids[-1]), 30)
    proc.spawn([PY, "-c", "pass"], detached=True)  # reaps the three into a table of two
    with pytest.raises(LookupError):
        proc.status(pids[0])
    assert [proc.status(pids[1]), proc.status(pids[2])] == [2, 3]


@POSIX
def test_two_threads_reading_one_ended_child_get_its_code_once(tables):
    import threading

    pid = proc.spawn([PY, "-c", "import sys; sys.exit(3)"], detached=True)
    assert wait_for(lambda: _ended_unreaped(pid), 30)
    start = threading.Barrier(2)
    got: list = []

    def read() -> None:
        start.wait()
        try:
            got.append(proc.status(pid))
        except LookupError:
            got.append("LookupError")

    threads = [threading.Thread(target=read) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    assert sorted(got, key=str) == [3, "LookupError"]


class _FakePopen:
    """A kept detached child whose `poll` answers in turn from `answers`."""

    def __init__(self, pid: int, answers: list):
        self.pid = pid
        self.answers = answers

    def poll(self):
        return self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]


def test_a_reused_pids_children_are_answered_oldest_first(tables):
    # An earlier child with pid 4321 ended with 5 and was reaped, its code unread; a
    # later detached child got the same pid and is running, then ends with 7.
    with proc._detached_guard:
        proc._keep_code(4321, 5)
    proc._detached.append(_FakePopen(4321, [None, 7]))
    assert proc.status(4321) == 5
    assert proc.status(4321) is None
    assert proc.status(4321) == 7
    with pytest.raises(LookupError):
        proc.status(4321)


def test_a_reused_pids_oldest_kept_popen_is_polled_first(tables):
    # With SIGCHLD ignored a pid can come back while its earlier Popen is still kept.
    proc._detached.extend([_FakePopen(4321, [0]), _FakePopen(4321, [None])])
    assert proc.status(4321) == 0
    assert proc.status(4321) is None


def test_a_dropped_code_is_answered_by_the_pids_later_child(tables, monkeypatch):
    monkeypatch.setattr(proc, "CODES_KEPT", 1)
    with proc._detached_guard:
        proc._keep_code(4321, 5)
        proc._keep_code(4322, 6)  # drops 4321's code
    proc._detached.append(_FakePopen(4321, [None]))
    assert proc.status(4321) is None
    assert proc.status(4322) == 6


# -- identity ------------------------------------------------------------------------------

def test_identity_names_this_process_by_its_start_time():
    import psutil

    me = proc.identity(os.getpid())
    assert me == proc.ProcId(os.getpid(), psutil.Process().create_time())
    assert proc.alive(me)


def test_a_different_start_time_is_not_alive():
    me = proc.identity(os.getpid())
    assert not proc.alive(proc.ProcId(me.pid, me.started - 10))


@pytest.mark.parametrize("shift, expected", [(0.5, True), (-0.5, True), (1.5, False),
                                             (-1.5, False)])
def test_a_start_time_moved_by_a_clock_adjustment_is_still_alive(monkeypatch, shift,
                                                                  expected):
    """The start time psutil reads moves when the wall clock is adjusted; under a second
    of difference is still the same process."""
    import psutil

    me = proc.identity(os.getpid())
    monkeypatch.setattr(psutil.Process, "create_time", lambda self: me.started + shift)
    assert proc.alive(me) is expected


def test_an_ended_process_is_not_alive_and_off_windows_has_no_identity():
    child = subprocess.Popen([PY, "-c", "pass"])
    ident = proc.identity(child.pid)
    child.wait()
    found = proc.identity(child.pid)
    if sys.platform == "win32":
        assert found in (None, ident)
    else:
        assert found is None or found != ident
    assert not proc.alive(ident)


class _Listed:
    """psutil's reading of a process it still lists as running, started at `started`."""

    def __init__(self, started: float):
        self.started = started

    def create_time(self) -> float:
        return self.started

    def status(self) -> str:
        import psutil

        return psutil.STATUS_RUNNING


@pytest.mark.parametrize("handle, expected", [("ended", False), ("running", True),
                                              ("denied", True), ("gone", False)])
def test_on_windows_a_process_its_own_handle_reads_ended_is_not_alive(monkeypatch, handle,
                                                                      expected):
    """psutil lists the process as running; `alive` takes the end its handle reads, a pid
    that names no process, and psutil's reading where the process can't be opened."""
    import psutil

    from moxi import _win

    me = proc.identity(os.getpid())
    closed: list[int] = []

    def wait_handle(pid):
        assert pid == me.pid
        if handle == "gone":
            raise ProcessLookupError(pid)
        return None if handle == "denied" else 7

    monkeypatch.setattr(proc, "_WINDOWS", True)
    monkeypatch.setattr(psutil, "Process", lambda pid: _Listed(me.started))
    monkeypatch.setattr(_win, "wait_handle", wait_handle)
    monkeypatch.setattr(_win, "wait_process", lambda found, timeout_ms: (
        found == 7 and timeout_ms == 0 and handle == "ended"))
    monkeypatch.setattr(_win, "close_handle", closed.append)
    assert proc.alive(me) is expected
    assert closed == ([7] if handle in ("ended", "running") else [])


@pytest.mark.skipif(sys.platform != "win32", reason="a process handle is Windows's")
def test_on_windows_an_exited_child_psutil_still_lists_is_not_alive(monkeypatch):
    """A child that exited while its `Popen` still holds a handle on it, read through a
    psutil that lists it as running, is not alive."""
    import psutil

    child = subprocess.Popen([PY, "-c", "pass"])
    ident = proc.identity(child.pid)
    assert child.wait(timeout=PROC_WAIT_S) == 0
    monkeypatch.setattr(psutil, "Process", lambda pid: _Listed(ident.started))
    assert proc.identity(child.pid) == ident
    assert not proc.alive(ident)
    assert child.returncode == 0  # the Popen, and its handle, outlive the read


def test_identity_of_no_pid_is_none():
    assert proc.identity(0) is None
    assert proc.identity(-5) is None


def _tree(tmp_path: Path) -> tuple[subprocess.Popen, int]:
    """A child in a session of its own that starts a grandchild and writes its pid."""
    pid_file = tmp_path / "grandchild.pid"
    script = textwrap.dedent(f"""
        import subprocess, sys, time
        g = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        open({str(pid_file)!r}, "w").write(str(g.pid))
        time.sleep(60)
    """)
    options = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
               if sys.platform == "win32" else {"start_new_session": True})
    child = subprocess.Popen([PY, "-c", script], **options)
    deadline = time.monotonic() + PROC_WAIT_S
    while not (pid_file.exists() and pid_file.read_text()):
        assert time.monotonic() < deadline, "the grandchild never started"
        time.sleep(0.05)
    return child, int(pid_file.read_text())


def test_end_tree_ends_a_process_and_its_grandchild(tmp_path):
    child, grandchild = _tree(tmp_path)
    below = proc.identity(grandchild)
    proc.end_tree(proc.identity(child.pid), grace_s=1.0, reap=False)
    child.wait(timeout=PROC_WAIT_S)
    deadline = time.monotonic() + PROC_WAIT_S
    while below is not None and proc.alive(below):
        assert time.monotonic() < deadline, "the grandchild still runs"
        time.sleep(0.05)


def test_end_tree_leaves_a_pid_whose_start_time_no_longer_matches(tmp_path):
    child, grandchild = _tree(tmp_path)
    try:
        ident = proc.identity(child.pid)
        proc.end_tree(proc.ProcId(ident.pid, ident.started - 1000))
        time.sleep(0.2)
        assert child.poll() is None and proc.identity(grandchild) is not None
    finally:
        proc.end_tree(proc.identity(child.pid), reap=False)
        child.wait(timeout=PROC_WAIT_S)


# -- children ------------------------------------------------------------------------------

WAITS = "import sys; print('up', flush=True); sys.stdin.read()"
#: A child that starts a grandchild, says its pid, and ends it once its own stdin closes.
STARTS_A_GRANDCHILD = textwrap.dedent("""
    import subprocess, sys
    below = subprocess.Popen([sys.executable, "-c", "import sys; sys.stdin.read()"],
                             stdin=subprocess.PIPE)
    print(below.pid, flush=True)
    sys.stdin.read()
    below.stdin.close()
    below.wait()
""")


def _started(code: str) -> tuple[subprocess.Popen, str]:
    """A child of this process running `code` with the base interpreter, and the first
    line it printed."""
    child = subprocess.Popen([BASE_PY, "-c", code], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE)
    return child, child.stdout.readline().decode().strip()


def test_children_lists_a_child_by_its_identity():
    child, line = _started(WAITS)
    try:
        assert line == "up"
        listed = proc.children(proc.identity(os.getpid()))
        assert listed is not None and proc.identity(child.pid) in listed
        assert listed == sorted(listed, key=lambda item: (item.started, item.pid))
    finally:
        _end(child)


def test_children_lists_a_grandchild_under_the_child_and_not_this_process():
    child, line = _started(STARTS_A_GRANDCHILD)
    try:
        below = int(line)
        assert proc.children(proc.identity(child.pid)) == [proc.identity(below)]
        mine = proc.children(proc.identity(os.getpid()))
        assert mine is not None and below not in [item.pid for item in mine]
    finally:
        _end(child)


def test_an_ended_child_is_not_listed_and_a_child_with_none_lists_none():
    ended = subprocess.Popen([BASE_PY, "-c", "pass"])
    ended.wait(timeout=PROC_WAIT_S)
    child, line = _started(WAITS)
    try:
        assert line == "up"
        mine = proc.children(proc.identity(os.getpid()))
        assert mine is not None and ended.pid not in [item.pid for item in mine]
        assert proc.children(proc.identity(child.pid)) == []
    finally:
        _end(child)


def test_children_of_a_wrong_start_time_or_a_gone_pid_is_none():
    me = proc.identity(os.getpid())
    assert proc.children(proc.ProcId(me.pid, me.started - 10)) is None
    gone_child = subprocess.Popen([BASE_PY, "-c", "pass"])
    ident = proc.identity(gone_child.pid)
    gone_child.wait(timeout=PROC_WAIT_S)
    assert ident is None or proc.children(ident) is None


@pytest.mark.parametrize("pid", [0, -1, True])
def test_children_of_what_is_not_a_pid_is_none(pid):
    assert proc.children(proc.ProcId(pid, 0.0)) is None


@POSIX
def test_a_child_that_ended_and_is_not_reaped_is_not_listed():
    import psutil

    child = subprocess.Popen([BASE_PY, "-c", "pass"])
    try:
        assert wait_for(lambda: _quiet_status(child.pid) == psutil.STATUS_ZOMBIE)
        mine = proc.children(proc.identity(os.getpid()))
        assert mine is not None and child.pid not in [item.pid for item in mine]
    finally:
        child.wait(timeout=PROC_WAIT_S)


def _quiet_status(pid: int) -> str | None:
    import psutil

    try:
        return psutil.Process(pid).status()
    except psutil.Error:
        return None


class _Kid:
    """A stand-in for one `psutil.Process` that `Process.children()` gives."""

    def __init__(self, pid: int, started: float, *, status: str = "running",
                 refused: Exception | None = None):
        self.pid, self._started, self._status, self._refused = pid, started, status, refused

    def status(self) -> str:
        if self._refused is not None:
            raise self._refused
        return self._status

    def create_time(self) -> float:
        return self._started


def _walk(monkeypatch, listed) -> list[bool]:
    """Make psutil's `Process.children()` give `listed` (or raise it), and return a
    list that gets one `recursive` value per call."""
    import psutil

    calls: list[bool] = []

    def walk(self, *, recursive=False):
        calls.append(recursive)
        if isinstance(listed, Exception):
            raise listed
        return listed

    monkeypatch.setattr(psutil.Process, "children", walk)
    return calls


def test_children_reads_through_psutils_walk_in_start_order(monkeypatch):
    """psutil's `Process.children()` is the walk, and it leaves out a child older than
    the parent (its pid reused), so `children` keeps what it gives, in start order."""
    me = proc.identity(os.getpid())
    calls = _walk(monkeypatch, [_Kid(30, me.started + 2), _Kid(20, me.started + 1),
                                _Kid(10, me.started + 2)])
    assert proc.children(me) == [proc.ProcId(20, me.started + 1),
                                 proc.ProcId(10, me.started + 2),
                                 proc.ProcId(30, me.started + 2)]
    assert calls == [False]


def test_children_leaves_out_a_zombie_and_a_child_gone_meanwhile(monkeypatch):
    import psutil

    me = proc.identity(os.getpid())
    _walk(monkeypatch, [_Kid(10, me.started + 1, status=psutil.STATUS_ZOMBIE),
                        _Kid(11, me.started + 1, refused=psutil.NoSuchProcess(11)),
                        _Kid(12, me.started + 1, refused=psutil.ZombieProcess(12)),
                        _Kid(13, me.started + 1)])
    assert proc.children(me) == [proc.ProcId(13, me.started + 1)]


def test_a_refused_walk_or_child_gives_none(monkeypatch):
    import psutil

    me = proc.identity(os.getpid())
    _walk(monkeypatch, psutil.AccessDenied(me.pid))
    assert proc.children(me) is None
    _walk(monkeypatch, [_Kid(13, me.started + 1),
                        _Kid(14, me.started + 1, refused=psutil.AccessDenied(14))])
    assert proc.children(me) is None


def test_a_parent_whose_pid_is_reused_during_the_walk_gives_none(monkeypatch):
    """`alive` is read again after the walk, so the children of a process that took the
    pid meanwhile are never given."""
    me = proc.identity(os.getpid())
    _walk(monkeypatch, [_Kid(13, me.started + 1)])
    answers = iter([True, False])
    monkeypatch.setattr(proc, "alive", lambda ident: next(answers))
    assert proc.children(me) is None


def test_procid_is_frozen():
    ident = proc.ProcId(1, 2.0)
    with pytest.raises(AttributeError):
        ident.pid = 3  # type: ignore[misc]


# -- environ -------------------------------------------------------------------------------

LINUX = pytest.mark.skipif(not sys.platform.startswith("linux"),
                           reason="reads /proc, which only Linux has")
MACOS = pytest.mark.skipif(sys.platform != "darwin",
                           reason="sysctl KERN_PROCARGS2 is macOS's; owed to a Mac")
WINDOWS = pytest.mark.skipif(sys.platform != "win32", reason="Windows only; owed to Windows")


def _child_with(env: dict[str, str], argv0: str = PY) -> subprocess.Popen:
    """A child started with `env` as its whole environment, which waits on its stdin. It
    has said it is running, so its environment is its own and not this process's."""
    child = subprocess.Popen([argv0, "-c", "import sys; print('up', flush=True); sys.stdin.read()"],
                             executable=PY, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             env=env)
    assert child.stdout.readline().strip() == b"up"
    return child


def _end(child: subprocess.Popen) -> None:
    child.stdin.close()
    child.wait(timeout=PROC_WAIT_S)
    child.stdout.close()


def _named(env: dict[str, str], name: str) -> str | None:
    """`env[name]`, the name compared without case on Windows, as Windows compares it."""
    if sys.platform != "win32":
        return env.get(name)
    return {key.upper(): value for key, value in env.items()}.get(name.upper())


def test_env_reads_a_child_as_it_was_started():
    env = child_env(MOXI_TEST_A="1", MOXI_TEST_B="x=y", MOXI_TEST_C="",
                    MOXI_TEST_D="caf\u00e9")
    if sys.platform == "darwin":
        env["HOME"] = os.environ.get("HOME", "/")
    child = _child_with(env)
    try:
        read = proc.process_env(child.pid)
    finally:
        _end(child)
    assert read is not None
    for key in ("MOXI_TEST_A", "MOXI_TEST_B", "MOXI_TEST_C", "MOXI_TEST_D"):
        assert _named(read, key) == env[key]


def test_env_of_this_process_reads_its_path():
    read = proc.process_env(os.getpid())
    assert read is not None and _named(read, "PATH") == os.environ.get("PATH")


def test_env_of_a_gone_process_is_none():
    child = subprocess.Popen([PY, "-c", "pass"])
    child.wait()
    assert proc.process_env(child.pid) is None


@LINUX
def test_env_of_a_zombie_is_none():
    # This kernel may refuse the read or return nothing; either way the answer is None.
    child = subprocess.Popen([PY, "-c", "pass"])
    try:
        deadline = time.monotonic() + PROC_WAIT_S
        while _state(child.pid) != "Z" and time.monotonic() < deadline:
            time.sleep(0.01)
        assert _state(child.pid) == "Z"
        assert proc.process_env(child.pid) is None
    finally:
        child.wait()


def _state(pid: int) -> str:
    with open(f"/proc/{pid}/stat") as fh:
        return fh.read().rpartition(")")[2].split()[0]


@LINUX
def test_the_linux_reader_reads_an_empty_env_of_a_running_process_as_empty():
    # The test kit adds its own keys to an environment handed to a child, so the empty
    # one is made by `env -i`, which the child execs into in place.
    child = subprocess.Popen(["env", "-i", PY, "-c",
                              "import sys; print('up', flush=True); sys.stdin.read()"],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    assert child.stdout.readline().strip() == b"up"
    try:
        assert proc.process_env(child.pid) == {}
    finally:
        _end(child)


@pytest.mark.parametrize("pid", [0, -1, True])
def test_env_of_no_pid_is_none(pid):
    assert proc.process_env(pid) is None


@LINUX
def test_env_of_another_users_process_is_none():
    if os.geteuid() == 0:
        pytest.skip("root reads every process")
    if not os.path.exists("/proc/1/environ"):
        pytest.skip("no pid 1 under /proc")
    assert proc.process_env(1) is None


@LINUX
def test_the_linux_reader_splits_entries_and_skips_what_is_not_one(tmp_path):
    fake = tmp_path / "12"
    fake.mkdir()
    (fake / "environ").write_bytes(b"A=1\0B=x=y\0junk\0C=\0=nokey\0D=\xff\0")
    assert proc._linux_read_env(12, str(tmp_path)) == {
        "A": "1", "B": "x=y", "C": "", "D": "\ufffd"}
    with pytest.raises(ProcessLookupError):
        proc._linux_read_env(13, str(tmp_path))


@LINUX
@pytest.mark.parametrize("stat, read", [
    (b"12 (a) b) Z 1 12", ProcessLookupError),  # a zombie: some kernels read it as empty
    (b"12 (a) b) X 1 12", ProcessLookupError),  # dead
    (b"12 (a) Z) S 1 12", {}),              # asleep, its name holding ") Z"
    (None, ProcessLookupError),             # gone before its state was read
])
def test_the_linux_reader_reads_an_empty_env_by_the_process_state(tmp_path, stat,
                                                                          read):
    fake = tmp_path / "12"
    fake.mkdir()
    (fake / "environ").write_bytes(b"")
    if stat is not None:
        (fake / "stat").write_bytes(stat)
    if isinstance(read, dict):
        assert proc._linux_read_env(12, str(tmp_path)) == read
    else:
        with pytest.raises(read):
            proc._linux_read_env(12, str(tmp_path))


def _procargs(argc: int, path: bytes, argv: list[bytes], env: list[bytes],
              apple: list[bytes], pad: int | None = None) -> bytes:
    """A `KERN_PROCARGS2` answer; the path is padded to 8 bytes unless `pad` says how."""
    if pad is None:
        pad = -(len(path) + 1) % 8
    out = argc.to_bytes(4, sys.byteorder, signed=True) + path + b"\0" * (1 + pad)
    out += b"".join(a + b"\0" for a in argv)
    out += b"".join(e + b"\0" for e in env) + b"\0"
    out += b"".join(a + b"\0" for a in apple)
    return out


def _procargs_env(raw: bytes) -> dict[str, str]:
    """The environment in the `KERN_PROCARGS2` answer `raw`, as `proc._env` reads it."""
    return proc._pairs(proc._procargs2_parts(raw)[1])


def test_a_procargs2_answer_gives_the_env_and_not_the_system_strings():
    raw = _procargs(2, b"/usr/bin/python3", [b"python3", b"-c"],
                    [b"A=1", b"B=x=y", b"junk", b"C="],
                    [b"executable_path=/usr/bin/python3", b"ptr_munge="])
    assert _procargs_env(raw) == {"A": "1", "B": "x=y", "C": ""}


def test_a_procargs2_answer_with_no_env_is_empty():
    assert _procargs_env(_procargs(1, b"/bin/x", [b"x"], [], [b"apple=1"])) == {}
    raw = 1 .to_bytes(4, sys.byteorder) + b"/bin/x\0\0x\0"
    assert _procargs_env(raw) == {}


@pytest.mark.parametrize("path", [b"/bin/x", b"/usr/bin/python"], ids=["padded", "unpadded"])
def test_a_procargs2_answer_keeps_an_empty_first_argument(path):
    # "/usr/bin/python" and its NUL fill 16 bytes; "/bin/x" and its NUL need one more.
    raw = _procargs(2, path, [b"", b"-c"], [b"A=1"], [b"apple=1"])
    assert _procargs_env(raw) == {"A": "1"}
    raw = _procargs(1, b"/usr/bin/python3", [b""], [b"A=1"], [b"apple=1"])
    assert _procargs_env(raw) == {"A": "1"}


def test_a_procargs2_answer_padded_short_of_a_pointer_skips_every_nul():
    raw = _procargs(1, b"/usr/bin/python3", [b"python3"], [b"A=1"], [], pad=3)
    assert _procargs_env(raw) == {"A": "1"}


@pytest.mark.parametrize("raw", [
    b"\x01",
    2 .to_bytes(4, sys.byteorder) + b"/bin/x",
    3 .to_bytes(4, sys.byteorder) + b"/bin/x\0\0a\0b",
    (-1).to_bytes(4, sys.byteorder, signed=True) + b"/x\0",
], ids=["count", "path", "arguments", "negative"])
def test_a_procargs2_answer_cut_short_is_refused(raw):
    with pytest.raises(OSError, match="cut short"):
        proc._procargs2_parts(raw)


@MACOS
def test_env_on_macos_reads_a_same_user_process_through_the_kernel():
    child = _child_with({"PATH": "/usr/bin:/bin", "MOXI_TEST_MAC": "here"})
    try:
        read = proc.process_env(child.pid)
    finally:
        _end(child)
    assert read is not None and read["MOXI_TEST_MAC"] == "here"


@MACOS
def test_env_on_macos_reads_a_process_whose_first_argument_is_empty():
    child = _child_with({"PATH": "/usr/bin:/bin", "MOXI_TEST_MAC": "here"}, argv0="")
    try:
        read = proc.process_env(child.pid)
    finally:
        _end(child)
    # Read one argument short, PATH (the first entry) would be taken for an argument.
    assert read is not None
    assert read.get("PATH") == "/usr/bin:/bin" and read.get("MOXI_TEST_MAC") == "here"
    assert "executable_path" not in read  # the system's own strings are not the environment


@MACOS
def test_env_on_macos_of_another_users_process_is_none():
    if os.geteuid() == 0:
        pytest.skip("root reads every process")
    assert proc.process_env(1) is None  # launchd, root's


@WINDOWS
def test_env_on_windows_reads_a_child_as_it_was_started():
    env = child_env(MOXI_TEST_W="here")
    child = _child_with(env)
    try:
        read = proc.process_env(child.pid)
        line = proc.cmdline(child.pid)
    finally:
        _end(child)
    assert read is not None and _named(read, "MOXI_TEST_W") == "here"
    assert line is not None and line[1:3] == ["-c", line[2]] and "sys.stdin" in line[2]


@WINDOWS
def test_env_on_windows_reads_what_the_child_set_and_removed_since():
    """Windows shows a process's current environment, not the one it started with."""
    code = ("import os, sys; os.environ['MOXI_TEST_LATER'] = 'now'; "
            "del os.environ['MOXI_TEST_GONE']; print('up', flush=True); sys.stdin.read()")
    child = subprocess.Popen([BASE_PY, "-c", code], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, env=child_env(MOXI_TEST_GONE="was"))
    assert child.stdout.readline().strip() == b"up"
    try:
        read = proc.process_env(child.pid)
    finally:
        _end(child)
    assert read is not None
    assert _named(read, "MOXI_TEST_LATER") == "now"
    assert _named(read, "MOXI_TEST_GONE") is None


# -- the start mark ------------------------------------------------------------------------

def test_a_child_of_a_process_that_started_without_the_mark_notes_it_absent():
    env = {k: v for k, v in os.environ.items() if k.upper() != _mark.STARTED_BY_ENV}
    code = ("import json, os, moxi._mark as m; "
            "print(json.dumps([m.started_by, os.environ[m.STARTED_BY_ENV], m.program]))")
    # The mark proc.run hands on: one already in this environment, else this program's
    # name (`pytest` in a serial run, `python` in an xdist worker).
    ours = _mark.marked()[_mark.STARTED_BY_ENV]
    done = proc.run([PY, "-c", code], timeout_s=30, env=None, capture=True)
    assert done.returncode == 0
    # proc.run marks a child it starts, so this child started with the mark, and keeps
    # it as it came, the parent's value, not its own program's name.
    started_by, kept, _ = json.loads(done.stdout)
    assert started_by == ours and kept == ours
    plain = subprocess.run([PY, "-c", code], env=env, capture_output=True, text=True,
                           timeout=30)
    assert plain.returncode == 0, plain.stderr
    started_by, kept, program = json.loads(plain.stdout)
    # Started without the mark: it notes that, and sets the mark to its own name.
    assert started_by is None and kept == program


@pytest.mark.parametrize("start", ["run", "spawn", "detached"])
def test_run_and_spawn_add_the_mark_to_an_env_they_are_given(tmp_path, start):
    code = "import os; print(os.environ.get(%r))" % _mark.STARTED_BY_ENV
    env = child_env()
    assert _mark.STARTED_BY_ENV not in env
    if start == "run":
        out = proc.run([PY, "-c", code], timeout_s=30, env=env).stdout.decode()
    elif start == "spawn":
        child = proc.spawn([PY, "-c", code], env=env, stdout=subprocess.PIPE)
        out = child.stdout.read().decode()
        child.lifeline.close()
        child.wait(timeout=PROC_WAIT_S)
        child.stdout.close()
    else:
        log = tmp_path / "out.log"
        pid = proc.spawn([PY, "-c", code], env=env, detached=True, output=log)
        assert wait_for(lambda: proc.status(pid) is not None, 30)
        out = log.read_text()
    assert out.strip() == _mark.program


def test_a_mark_already_in_the_env_is_kept():
    env = child_env(**{_mark.STARTED_BY_ENV: "by hand"})
    assert proc._lifeline_env(env, None)[_mark.STARTED_BY_ENV] == "by hand"
    assert _mark.marked(env)[_mark.STARTED_BY_ENV] == "by hand"
    assert env[_mark.STARTED_BY_ENV] == "by hand" and _mark.STARTED_BY_ENV in _mark.marked({})


def test_on_windows_any_spelling_of_the_mark_counts(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    assert _mark.marked({"moxi_started_by": "x"}) == {"moxi_started_by": "x"}
    assert _mark.marked({}) == {_mark.STARTED_BY_ENV: _mark.program}


@pytest.mark.parametrize("argv, orig, name", [
    (["/venv/bin/moxi", "modules"], [], "moxi"),
    (["-m"], ["python3", "-I", "-m", "moxi_repo.run"], "python -m moxi_repo.run"),
    (["-c"], ["python3", "-c", "pass"], "python3"),
    (["/lib/pytest/__main__.py"], ["python3", "-m", "pytest"], "python -m pytest"),
    (["/lib/x/__main__.py"], ["python3", "-Im", "x"], "python -m x"),
    (["-c"], ["python3", "-c", "pass", "-m", "x"], "python3"),
    # An -X or -W option, as a test kit adds to an isolated child, is read past.
    (["/lib/x/__main__.py"], ["python3", "-X", "pycache_prefix=/t/pc", "-I", "-m", "x"],
     "python -m x"),
    (["/lib/x/__main__.py"], ["python3", "-Xpycache_prefix=/t/pcm", "-Im", "x"],
     "python -m x"),
    (["/lib/x/__main__.py"], ["python3", "-W", "ignore", "-m", "x"], "python -m x"),
])
def test_the_mark_names_the_program(monkeypatch, argv, orig, name):
    monkeypatch.setattr(sys, "argv", argv)
    monkeypatch.setattr(sys, "orig_argv", orig)
    monkeypatch.setattr(sys, "executable", "/usr/bin/python3")
    assert _mark._program() == name


# -- cmdline -------------------------------------------------------------------------------

def test_cmdline_reads_a_child():
    child = _child_with(child_env())
    try:
        line = proc.cmdline(child.pid)
    finally:
        _end(child)
    assert line is not None and line[1] == "-c" and "print('up'" in line[2]


def test_cmdline_of_a_gone_process_is_none_and_its_read_says_gone():
    child = subprocess.Popen([PY, "-c", "pass"])
    child.wait()
    assert proc.cmdline(child.pid) is None
    with pytest.raises(ProcessLookupError):
        proc._cmdline(child.pid)


@pytest.mark.parametrize("pid", [0, -1, True])
def test_cmdline_of_no_pid_is_none(pid):
    assert proc.cmdline(pid) is None


@LINUX
def test_cmdline_of_another_users_process_is_shown_on_linux():
    if not os.path.exists("/proc/1/cmdline"):
        pytest.skip("no pid 1 under /proc")
    assert proc.cmdline(1)


@LINUX
@pytest.mark.parametrize("raw, stat, read", [
    (b"python3\0-c\0pass\0", None, ["python3", "-c", "pass"]),
    (b"tmux: server (/tmp/tmux-1000/default)\0\0\0", None,
     ["tmux: server (/tmp/tmux-1000/default)"]),
    (b"claude", None, ["claude"]),
    (b"", b"12 (x) S 1 12", []),            # a kernel thread
    (b"", b"12 (x) Z 1 12", ProcessLookupError),
])
def test_the_linux_command_line_reader(tmp_path, raw, stat, read):
    fake = tmp_path / "12"
    fake.mkdir()
    (fake / "cmdline").write_bytes(raw)
    if stat is not None:
        (fake / "stat").write_bytes(stat)
    else:
        (fake / "stat").write_bytes(b"12 (x) S 1 12")
    if isinstance(read, list):
        assert proc._linux_cmdline(12, str(tmp_path)) == read
    else:
        with pytest.raises(read):
            proc._linux_cmdline(12, str(tmp_path))
    with pytest.raises(ProcessLookupError):
        proc._linux_cmdline(13, str(tmp_path))


@LINUX
def test_the_linux_readers_raise_a_refusal_as_a_permission_error(tmp_path, monkeypatch):
    def refuse(*args, **kwargs):
        raise PermissionError(13, "refused")

    monkeypatch.setattr("builtins.open", refuse)
    with pytest.raises(PermissionError):
        proc._linux_read_env(12, str(tmp_path))
    with pytest.raises(PermissionError):
        proc._linux_cmdline(12, str(tmp_path))


def test_a_procargs2_answer_gives_the_arguments():
    raw = _procargs(2, b"/usr/bin/python3", [b"python3", b"-c"], [b"A=1"], [b"x=1"])
    assert proc._procargs2_parts(raw) == (["python3", "-c"], [b"A=1"])
    raw = _procargs(1, b"/bin/x", [b""], [], [])
    assert proc._procargs2_parts(raw)[0] == [""]
    with pytest.raises(OSError):
        proc._procargs2_parts(3 .to_bytes(4, sys.byteorder) + b"/bin/x\0\0a\0b")


@pytest.mark.parametrize("error, raised", [
    ("NoSuchProcess", ProcessLookupError), ("ZombieProcess", ProcessLookupError),
    ("AccessDenied", PermissionError), ("Error", OSError)])
def test_the_psutil_reader_names_each_failure(monkeypatch, error, raised):
    import psutil

    class Refusing:
        def __init__(self, pid):
            self.pid = pid

        def env(self):
            raise getattr(psutil, error)(self.pid) if error != "Error" else psutil.Error()

    monkeypatch.setattr(psutil, "Process", Refusing)
    with pytest.raises(raised) as caught:
        proc._psutil_read(12, "env")
    if raised is OSError:
        assert type(caught.value) is OSError


@MACOS
def test_cmdline_on_macos_reads_a_same_user_process_through_the_kernel():
    child = _child_with({"PATH": "/usr/bin:/bin"})
    try:
        line = proc.cmdline(child.pid)
    finally:
        _end(child)
    assert line is not None and line[1] == "-c"


# -- parent --------------------------------------------------------------------------------

def test_parent_of_this_process_is_its_parent():
    assert proc.parent(os.getpid()) == os.getppid()


def test_parent_of_a_child_is_this_process():
    child = subprocess.Popen([PY, "-c", "import sys; sys.stdin.read()"],
                             stdin=subprocess.PIPE)
    try:
        assert proc.parent(child.pid) == os.getpid()
    finally:
        child.stdin.close()
        child.wait(timeout=PROC_WAIT_S)


@pytest.mark.parametrize("pid", [0, -1, True, 2.0, "1"])
def test_parent_of_what_is_not_a_pid_is_none(pid):
    assert proc.parent(pid) is None


def test_parent_of_a_gone_process_is_none():
    child = subprocess.Popen([PY, "-c", "pass"])
    child.wait()
    assert proc.parent(child.pid) is None


@POSIX
def test_parent_of_pid_1_is_zero():
    assert proc.parent(1) == 0


def _stat(root: Path, pid: int, text: bytes) -> None:
    (root / str(pid)).mkdir(parents=True)
    (root / str(pid) / "stat").write_bytes(text)


@pytest.mark.parametrize("name", [b"python3", b"a b", b"x) (y", b") S 99 (", b"(", b""])
def test_the_linux_reader_counts_fields_from_the_last_parenthesis(tmp_path, name):
    _stat(tmp_path, 42, b"42 (" + name + b") S 7 42 42 0 -1 4194560 100 0 0 0\n")
    assert proc._linux_parent(42, str(tmp_path)) == 7


def test_the_linux_reader_of_a_short_or_unreadable_stat_is_none(tmp_path):
    _stat(tmp_path, 42, b"42 (x) S")
    _stat(tmp_path, 43, b"43 (x) S q 1")
    assert proc._linux_parent(42, str(tmp_path)) is None
    assert proc._linux_parent(43, str(tmp_path)) is None
    assert proc._linux_parent(44, str(tmp_path)) is None


def _kinfo(pid: int, ppid: int, size: int = 648) -> bytes:
    raw = bytearray(size)
    for at, value in ((40, pid), (560, ppid)):
        if at + 4 <= size:
            raw[at:at + 4] = value.to_bytes(4, sys.byteorder, signed=True)
    return bytes(raw)


def test_a_kinfo_proc_answer_gives_the_parent_at_its_offset():
    assert proc._kinfo_parent(_kinfo(42, 7), 42) == 7
    assert proc._kinfo_parent(_kinfo(1, 0), 1) == 0


@pytest.mark.parametrize("raw", [b"", _kinfo(42, 7, 492), _kinfo(42, 7, 656),
                                 _kinfo(43, 7)], ids=["gone", "short", "long", "other pid"])
def test_a_kinfo_proc_answer_of_another_size_or_pid_is_none(raw):
    assert proc._kinfo_parent(raw, 42) is None


@MACOS
def test_parent_on_macos_matches_ps():
    child = subprocess.Popen([PY, "-c", "import sys; sys.stdin.read()"],
                             stdin=subprocess.PIPE)
    try:
        for pid in (os.getpid(), child.pid, 1):
            ps = subprocess.run(["ps", "-o", "ppid=", "-p", str(pid)], capture_output=True,
                                text=True, check=True)
            assert proc.parent(pid) == int(ps.stdout)
        assert proc.parent(child.pid) == os.getpid()
    finally:
        child.stdin.close()
        child.wait(timeout=PROC_WAIT_S)


@MACOS
def test_parent_on_macos_reads_another_users_process():
    ps = subprocess.run(["ps", "-A", "-o", "pid=,uid=,ppid="], capture_output=True,
                        text=True, check=True)
    for line in ps.stdout.splitlines():
        pid, uid, ppid = map(int, line.split())
        if uid != os.getuid() and pid != 1:
            assert proc.parent(pid) == ppid
            return
    pytest.skip("no other user's process to read")


@WINDOWS
def test_parent_on_windows_names_a_dead_parent_whose_pid_identity_may_not_match(tmp_path):
    # A middle process starts a grandchild and exits: Windows does not reparent, so the
    # grandchild still names the middle's pid, and whatever holds that pid now (if any)
    # started after the grandchild.
    out = tmp_path / "pid"
    middle = subprocess.run([PY, "-c", textwrap.dedent(f"""
        import subprocess, sys
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        open({str(out)!r}, "w").write(str(child.pid))
        """)], timeout=30)
    assert middle.returncode == 0
    grandchild = int(out.read_text())
    try:
        named = proc.parent(grandchild)
        assert named is not None and named != os.getpid()
        holder = proc.identity(named)
        mine = proc.identity(grandchild)
        assert holder is None or holder.started > mine.started
    finally:
        subprocess.run(["taskkill", "/F", "/PID", str(grandchild)], capture_output=True)


# -- import weight -------------------------------------------------------------------------

def test_importing_the_module_loads_no_psutil_or_ctypes():
    code = "import sys, moxi.proc; print('psutil' in sys.modules, 'ctypes' in sys.modules)"
    done = subprocess.run([PY, "-I", "-c", code], capture_output=True, text=True, check=True)
    assert done.stdout.split() == ["False", "False"]


def test_an_interrupted_run_records_it_and_raises_it_on(monkeypatch):
    """A `KeyboardInterrupt` in the wait kills the child, is kept by
    `last_interrupt()` for the caller to read, and is raised on: a real user
    interrupt is never swallowed."""
    real_popen = subprocess.Popen

    class Interrupted(real_popen):
        def communicate(self, *args, **kwargs):
            raise KeyboardInterrupt

    monkeypatch.setattr(subprocess, "Popen", Interrupted)
    with pytest.raises(KeyboardInterrupt):
        proc.run([PY, "-c", "pass"], timeout_s=30)
    record = proc.last_interrupt()
    assert record is not None and record["argv"][0] == PY and record["pid"] > 0


# -- a lower priority --------------------------------------------------------------------------

#: Starts a thread, takes a priority of its own when given one, lowers itself, starts a
#: child, says what the call returned, its own pid and the child's, and waits for stdin to
#: close. Its own pid, since a Windows venv's `python.exe` starts the interpreter as a child.
LOWERED = """\
import os, subprocess, sys, threading
from moxi import proc

done = threading.Event()
threading.Thread(target=done.wait).start()
if sys.argv[1] == "lowest" and os.name != "nt":
    os.setpriority(os.PRIO_PROCESS, 0, 19)
lowered = proc.lower_priority()
child = subprocess.Popen([sys.executable, "-c", "import sys; sys.stdin.read()"])
print(lowered, os.getpid(), child.pid, flush=True)
sys.stdin.read()
child.wait()
done.set()
"""


def _lowered(first: str) -> tuple[str, list, list]:
    """What `lower_priority` returned in a process that started at priority `first`
    ("normal" or "lowest"), and the priorities the system gives that process, each of its
    threads on Linux, and a child it started afterwards."""
    import psutil

    flags = {}
    if sys.platform == "win32":
        flags["creationflags"] = (subprocess.IDLE_PRIORITY_CLASS if first == "lowest"
                                  else subprocess.NORMAL_PRIORITY_CLASS)
    child = subprocess.Popen([sys.executable, "-c", LOWERED, first], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, text=True, **flags)
    try:
        lowered, pid, grandchild = child.stdout.readline().split()
        own = [psutil.Process(int(pid)).nice()]
        if sys.platform == "linux":
            own = [os.getpriority(os.PRIO_PROCESS, int(name))
                   for name in os.listdir(f"/proc/{pid}/task")]
            assert len(own) == 2
        return lowered, own, [psutil.Process(int(grandchild)).nice()]
    finally:
        child.communicate(timeout=PROC_WAIT_S)


def test_lower_priority_lowers_the_whole_process_and_what_it_starts():
    lowered, own, started = _lowered("normal")
    want = (subprocess.BELOW_NORMAL_PRIORITY_CLASS if sys.platform == "win32"
            else max(10, os.getpriority(os.PRIO_PROCESS, 0)))
    assert lowered == "True"
    assert set(own) == {want} and started == [want]


def test_lower_priority_never_raises_a_lower_one():
    lowered, own, started = _lowered("lowest")
    want = subprocess.IDLE_PRIORITY_CLASS if sys.platform == "win32" else 19
    assert lowered == "True"
    # On Linux the script's other thread, which had no priority of its own, is at 10.
    assert max(own) == want and started == [want]


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no nice value")
def test_a_refused_lower_priority_returns_false_and_changes_nothing(monkeypatch):
    def refuse(which, who, priority):
        raise PermissionError(1, "Operation not permitted")

    before = os.getpriority(os.PRIO_PROCESS, 0)
    with monkeypatch.context() as patch:
        patch.setattr(os, "getpriority", lambda which, who: 0)
        patch.setattr(os, "setpriority", refuse)
        assert proc.lower_priority() is False
    assert os.getpriority(os.PRIO_PROCESS, 0) == before


def test_a_refused_lower_priority_returns_false_on_windows(monkeypatch):
    from moxi import _win

    def refuse():
        raise OSError(5, "SetPriorityClass: access is denied")

    monkeypatch.setattr(proc, "_WINDOWS", True)
    monkeypatch.setattr(_win, "lower_priority", refuse)
    assert proc.lower_priority() is False
