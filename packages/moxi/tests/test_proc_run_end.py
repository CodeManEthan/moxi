"""`proc.run`'s options that name a run and end all of it: `tag`, `on_start` and
`end_leftovers`. Real processes, in the test's own folder."""

from __future__ import annotations

import os
import signal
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
WINDOWS = pytest.mark.skipif(sys.platform != "win32", reason="Windows only; owed to Windows")
PY = sys.executable
#: The interpreter itself: on Windows a venv's python.exe is a launcher that runs it as a
#: child, so a script it runs reads another pid than the process started.
BASE_PY = getattr(sys, "_base_executable", None) or sys.executable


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


def read_pid(marker: Path) -> int:
    pid = wait_for(lambda: written(marker))
    assert pid, f"{marker} was never written"
    return pid


def written(path: Path) -> int | None:
    """The pid `path` holds, or None while it holds none yet. A write_text makes the
    file before it writes, so it can read empty or half-written; and on Windows a read
    while the child still writes or renames it is refused with PermissionError."""
    try:
        text = path.read_text().strip()
    except (FileNotFoundError, PermissionError):
        return None
    return int(text) if text.isdigit() else None


def running(pid: int) -> proc.ProcId:
    """The process `pid`, read while it runs: an identity taken after its end could name
    a process given the pid since."""
    ident = proc.identity(pid)
    assert ident is not None, f"{pid} had ended before its end was asked"
    return ident


def ended(pid: int) -> bool:
    ident = proc.identity(pid)
    return ident is None or not proc.alive(ident)


def kill(pid: int) -> None:
    try:
        os.kill(pid, signal.SIGKILL if hasattr(signal, "SIGKILL") else signal.SIGTERM)
    except OSError:
        pass


def a_tag() -> str:
    return uuid.uuid4().hex


# A process that writes its pid to argv[1] and sleeps; with `ignore`, it ignores SIGTERM
# and SIGINT first.
SLEEPER = """
    import os, signal, sys, time
    if len(sys.argv) > 2 and sys.argv[2] == "ignore":
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        signal.signal(signal.SIGINT, signal.SIG_IGN)
    with open(sys.argv[1] + ".tmp", "w") as fh:
        fh.write(str(os.getpid()))
    os.replace(sys.argv[1] + ".tmp", sys.argv[1])
    time.sleep(120)
"""

# Starts SLEEPER (in the same group, or in a session of its own with "setsid") and exits
# once its pid is written.
LEAVES_ONE = """
    import os, subprocess, sys, time
    sleeper, marker, how = sys.argv[1:4]
    subprocess.Popen([sys.executable, sleeper, marker, *sys.argv[4:]],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=how == "setsid")
    while not os.path.exists(marker):
        time.sleep(0.02)
"""

# Prints its own MOXI_RUN_TAG and its child's.
TAGS = """
    import os, subprocess, sys
    below = subprocess.run([sys.executable, "-c",
                            "import os; print(os.environ.get('MOXI_RUN_TAG'))"],
                           capture_output=True, text=True).stdout.strip()
    print(os.environ.get("MOXI_RUN_TAG"), below)
"""


def test_the_tag_reaches_the_child_and_its_child(tmp_path):
    tag = a_tag()
    done = proc.run([PY, script(tmp_path, "tags.py", TAGS)], timeout_s=60, tag=tag)
    assert done.stdout.decode().split() == [tag, tag]


def test_the_tag_replaces_one_the_env_holds(tmp_path):
    tag = a_tag()
    done = proc.run([PY, script(tmp_path, "tags.py", TAGS)], timeout_s=60, tag=tag,
                    env={**os.environ, proc.RUN_TAG_ENV: "an older one"})
    assert done.stdout.decode().split() == [tag, tag]


def test_without_a_tag_the_env_is_left_as_it_is(tmp_path):
    done = proc.run([PY, script(tmp_path, "tags.py", TAGS)], timeout_s=60,
                    env={**os.environ, proc.RUN_TAG_ENV: "kept"})
    assert done.stdout.decode().split() == ["kept", "kept"]


def test_on_start_gets_the_first_process_before_the_run_ends(tmp_path):
    seen = []
    done = proc.run([BASE_PY, "-c", "import os, time; print(os.getpid()); time.sleep(0.5)"],
                    timeout_s=60,
                    on_start=lambda ident: seen.append((ident, proc.alive(ident))))
    [(ident, was_alive)] = seen
    assert isinstance(ident, proc.ProcId)
    assert ident.pid == int(done.stdout)
    assert was_alive  # proc.alive accepts the start time it carries
    assert not proc.alive(ident)


def test_an_on_start_that_raises_ends_the_run_and_is_raised(tmp_path):
    marker = tmp_path / "sleeper.pid"
    began = []

    def on_start(ident):
        began.append(ident)
        wait_for(marker.exists)
        raise RuntimeError("no record could be written")

    with pytest.raises(RuntimeError, match="no record"):
        proc.run([PY, script(tmp_path, "sleeper.py", SLEEPER), str(marker)], timeout_s=60,
                 on_start=on_start, end_leftovers=True)
    assert wait_for(lambda: ended(began[0].pid))


@POSIX
@pytest.mark.parametrize("how", ["group", "setsid"])
def test_a_normal_end_ends_what_the_run_left(tmp_path, how):
    """A group member is ended by the group, a child in a session of its own by its
    tag; both are gone when `run` returns."""
    marker = tmp_path / "left.pid"
    done = proc.run([PY, script(tmp_path, "leaves.py", LEAVES_ONE),
                     script(tmp_path, "sleeper.py", SLEEPER), str(marker), how],
                    timeout_s=60, tag=a_tag(), end_leftovers=True)
    left = read_pid(marker)
    try:
        assert done.returncode == 0
        assert ended(left), "the leftover outlived the run"
    finally:
        kill(left)


@POSIX
def test_a_leftover_that_ignores_the_first_signal_is_killed_after_the_grace(tmp_path):
    marker = tmp_path / "left.pid"
    began = time.monotonic()
    proc.run([PY, script(tmp_path, "leaves.py", LEAVES_ONE),
              script(tmp_path, "sleeper.py", SLEEPER), str(marker), "setsid", "ignore"],
             timeout_s=60, tag=a_tag(), end_leftovers=True, grace_s=1.0)
    took = time.monotonic() - began
    left = read_pid(marker)
    try:
        assert ended(left)
        assert took >= 1.0
    finally:
        kill(left)


@POSIX
def test_without_end_leftovers_a_normal_end_leaves_the_group_as_today(tmp_path):
    marker = tmp_path / "left.pid"
    proc.run([PY, script(tmp_path, "leaves.py", LEAVES_ONE),
              script(tmp_path, "sleeper.py", SLEEPER), str(marker), "group"],
             timeout_s=60, tag=a_tag())
    left = read_pid(marker)
    try:
        assert not ended(left)
    finally:
        kill(left)


@POSIX
def test_a_process_with_another_tag_is_left_alone(tmp_path):
    marker = tmp_path / "other.pid"
    other = subprocess.Popen([PY, script(tmp_path, "sleeper.py", SLEEPER), str(marker)],
                             env={**os.environ, proc.RUN_TAG_ENV: a_tag()},
                             start_new_session=True)
    try:
        read_pid(marker)
        proc.run([PY, "-c", "pass"], timeout_s=60, tag=a_tag(), end_leftovers=True)
        assert other.poll() is None
    finally:
        other.kill()
        other.wait()


@POSIX
def test_a_timeout_ends_the_tagged_child_too(tmp_path):
    marker = tmp_path / "left.pid"
    keeps_on = """
        import os, subprocess, sys, time
        sleeper, marker = sys.argv[1:3]
        subprocess.Popen([sys.executable, sleeper, marker], start_new_session=True)
        time.sleep(120)
    """
    with pytest.raises(subprocess.TimeoutExpired):
        proc.run([PY, script(tmp_path, "keeps.py", keeps_on),
                  script(tmp_path, "sleeper.py", SLEEPER), str(marker)],
                 timeout_s=3, tag=a_tag(), end_leftovers=True, grace_s=1.0)
    left = read_pid(marker)
    try:
        assert ended(left)
    finally:
        kill(left)


@POSIX
def test_an_interrupt_sends_the_first_signal_and_kills_only_after_the_grace(tmp_path):
    marker = tmp_path / "sleeper.pid"
    caught = tmp_path / "caught"
    deaf = f"""
        import os, signal, sys, time
        def heard(signum, frame):
            open({str(caught)!r}, "w").write(signal.Signals(signum).name)
        signal.signal(signal.SIGINT, heard)
        with open({str(marker)!r} + ".tmp", "w") as fh:
            fh.write(str(os.getpid()))
        os.replace({str(marker)!r} + ".tmp", {str(marker)!r})
        while True:
            time.sleep(1)
    """
    began = []

    def on_start(ident):
        wait_for(marker.exists)
        began.append(time.monotonic())
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        proc.run([PY, script(tmp_path, "deaf.py", deaf)], timeout_s=60, tag=a_tag(),
                 on_start=on_start, end_leftovers=True, first_signal="SIGINT", grace_s=1.5)
    took = time.monotonic() - began[0]
    pid = int(marker.read_text())
    try:
        assert caught.read_text() == "SIGINT"
        assert took >= 1.5
        assert ended(pid)
    finally:
        kill(pid)


@POSIX
def test_a_second_interrupt_during_the_grace_kills_at_once(tmp_path):
    marker = tmp_path / "sleeper.pid"
    caught = tmp_path / "caught"
    deaf = f"""
        import os, signal, sys, time
        def heard(signum, frame):
            open({str(caught)!r}, "w").write("yes")
        signal.signal(signal.SIGINT, heard)
        with open({str(marker)!r} + ".tmp", "w") as fh:
            fh.write(str(os.getpid()))
        os.replace({str(marker)!r} + ".tmp", {str(marker)!r})
        while True:
            time.sleep(1)
    """

    def on_start(ident):
        wait_for(marker.exists)

        def again():
            wait_for(caught.exists)
            proc._interrupt_main()

        threading.Thread(target=again, daemon=True).start()
        raise RuntimeError("the first interrupt")

    began = time.monotonic()
    with pytest.raises(KeyboardInterrupt):
        proc.run([PY, script(tmp_path, "deaf.py", deaf)], timeout_s=60, tag=a_tag(),
                 on_start=on_start, end_leftovers=True, first_signal="SIGINT", grace_s=60)
    pid = int(marker.read_text())
    try:
        assert time.monotonic() - began < 30
        assert wait_for(lambda: ended(pid))
    finally:
        kill(pid)


def test_proc_public_names_are_these():
    assert proc.__all__ == ["LIFELINE_ENV", "RUN_TAG_ENV", "CODES_KEPT", "CAP_START_S",
                            "ENDED_EXIT", "ENDED_WATCH", "ENDED_DEADLINE", "TerminalRun",
                            "NoTerminal", "terminal_here", "plain_text", "ProcId", "run", "spawn", "tie", "Handle", "exec_env", "lifeline",
                            "lifeline_kind", "last_interrupt", "identity", "alive", "children",
                            "end_tree",
                            "process_env",
                             "cmdline", "status", "parent", "Cap", "CapError", "CapPlan",
                             "HeldCap", "Policy", "Reaped", "cap_plan", "cap_policy",
                             "capped_argv", "capped_here", "reap"]
    assert proc.RUN_TAG_ENV == "MOXI_RUN_TAG"


# -- Windows -----------------------------------------------------------------------------

class StandInJob:
    """A terminated job whose count of running processes reads `counts` in turn, the last
    one for ever after; `fails` makes each read raise, `interrupts` each read raise
    `KeyboardInterrupt`."""

    def __init__(self, *counts: int, fails: bool = False, interrupts: bool = False):
        self.counts = list(counts)
        self.fails = fails
        self.interrupts = interrupts
        self.terminated = 0
        self.looks = 0

    def terminate(self) -> None:
        self.terminated += 1

    def close(self) -> None:
        pass

    def running(self) -> int:
        self.looks += 1
        if self.interrupts:
            raise KeyboardInterrupt
        if self.fails:
            raise OSError("no reading")
        return self.counts.pop(0) if len(self.counts) > 1 else self.counts[0]


class Exited:
    """A first process that has exited and been reaped."""

    returncode = 0


@pytest.fixture
def on_windows(monkeypatch):
    monkeypatch.setattr(proc, "_WINDOWS", True)


def test_on_windows_the_end_waits_for_the_terminated_job_to_empty(on_windows):
    job = StandInJob(2, 1, 0)

    assert proc._end_run(Exited(), job, None, first_signal="SIGTERM",
                         grace_s=PROC_WAIT_S) == (None, None)

    assert job.terminated == 1
    assert job.looks == 3


def test_on_windows_an_empty_job_costs_one_look(on_windows):
    job = StandInJob(0)

    proc._end_run(Exited(), job, None, first_signal="SIGTERM", grace_s=PROC_WAIT_S)

    assert job.looks == 1


def test_on_windows_a_job_still_full_at_the_grace_is_logged_with_its_count(on_windows,
                                                                            caplog):
    job = StandInJob(3)
    began = time.monotonic()

    with caplog.at_level("WARNING", logger="moxi.proc"):
        assert proc._end_run(Exited(), job, None, first_signal="SIGTERM",
                             grace_s=0.3) == (None, None)

    assert time.monotonic() - began >= 0.3
    [record] = caplog.records
    assert "3 running process" in record.getMessage()


def test_on_windows_a_count_that_cannot_be_read_is_logged_and_not_waited_on(on_windows,
                                                                            caplog):
    job = StandInJob(fails=True)

    with caplog.at_level("WARNING", logger="moxi.proc"):
        proc._end_run(Exited(), job, None, first_signal="SIGTERM", grace_s=PROC_WAIT_S)

    assert job.looks == 1
    [record] = caplog.records
    assert "no reading" in record.getMessage()


class StandInConsole:
    """A pseudo-console whose process has exited, having written nothing."""

    closed = False

    def start(self, command_line, *, env, cwd, job) -> int:
        return 4242

    def read(self) -> bytes:
        return b""

    def exit_code(self) -> int:
        return 0

    def wait(self, timeout_ms: int) -> bool:
        return True

    def terminate(self) -> None:
        pass

    def close_console(self) -> None:
        pass

    def close(self) -> None:
        self.closed = True


def terminal_run_on_windows(monkeypatch, job, *, end_leftovers: bool,
                            grace_s: float = PROC_WAIT_S, console=None):
    from moxi import _pty, _win

    console = console or StandInConsole()
    monkeypatch.setattr(_win, "pseudo_console_here", lambda: True)
    monkeypatch.setattr(_win, "Job", lambda kill_on_close: job)
    monkeypatch.setattr(_win, "PseudoConsole", lambda columns, rows: console)
    return _pty._run_windows(["cmd"], deadline=time.monotonic() + PROC_WAIT_S, watch=None,
                             env=None, cwd=None, first_signal="SIGTERM",
                             grace_s=grace_s, tag=None, on_start=None,
                             end_leftovers=end_leftovers, screen=_pty.Screen())


def test_on_windows_a_terminal_end_waits_for_the_terminated_job_to_empty(monkeypatch):
    job = StandInJob(2, 1, 0)

    assert terminal_run_on_windows(monkeypatch, job, end_leftovers=True) == (
        proc.ENDED_EXIT, 0)

    assert job.counts == [0]
    assert job.looks == 3
    assert job.terminated >= 1


def test_on_windows_a_terminal_end_waits_once_for_a_job_that_stays_full(monkeypatch,
                                                                        caplog):
    job = StandInJob(3)

    with caplog.at_level("WARNING", logger="moxi.proc"):
        assert terminal_run_on_windows(monkeypatch, job, end_leftovers=True,
                                       grace_s=0.3) == (proc.ENDED_EXIT, 0)

    [record] = caplog.records
    assert "3 running process" in record.getMessage()


def test_on_windows_an_interrupt_in_a_terminal_end_wait_is_raised_without_another(
        monkeypatch):
    job = StandInJob(interrupts=True)
    console = StandInConsole()

    with pytest.raises(KeyboardInterrupt):
        terminal_run_on_windows(monkeypatch, job, end_leftovers=True, console=console)

    assert job.looks == 1
    assert console.closed


def test_on_windows_a_terminal_end_without_end_leftovers_reads_no_count(monkeypatch):
    job = StandInJob(2)

    terminal_run_on_windows(monkeypatch, job, end_leftovers=False)

    assert job.looks == 0


@WINDOWS
def test_on_windows_a_normal_end_returns_with_the_leftover_gone(tmp_path):
    marker = tmp_path / "left.pid"
    seen = []

    def on_start(_ident):
        seen.append(running(read_pid(marker)))

    proc.run([PY, script(tmp_path, "leaves.py", LEAVES_ONE),
              script(tmp_path, "sleeper.py", SLEEPER), str(marker), "group"],
             timeout_s=60, on_start=on_start, end_leftovers=True)
    [left] = seen
    try:
        # Windows signals an ended process's object in its own time after its exit; the
        # wait on the job's count is proved by the stand-in rows above.
        assert wait_for(lambda: not proc.alive(left)), f"{left.pid} still runs"
    finally:
        if proc.alive(left):
            kill(left.pid)


@WINDOWS
def test_on_windows_a_forced_end_returns_with_the_child_and_its_child_gone(tmp_path):
    marker = tmp_path / "left.pid"
    child = tmp_path / "child.pid"
    keeps_on = f"""
        import os, pathlib, subprocess, sys, time
        sleeper, marker = sys.argv[1:3]
        subprocess.Popen([sys.executable, sleeper, marker])
        pathlib.Path({str(child)!r}).write_text(str(os.getpid()))
        time.sleep(120)
    """
    began = []

    def on_start(ident):
        began.extend([ident, running(read_pid(child)), running(read_pid(marker))])
        raise RuntimeError("ended from outside")

    with pytest.raises(RuntimeError, match="ended from outside"):
        proc.run([PY, script(tmp_path, "keeps.py", keeps_on),
                  script(tmp_path, "sleeper.py", SLEEPER), str(marker)],
                 timeout_s=60, on_start=on_start, end_leftovers=True)
    try:
        # Windows signals an ended process's object in its own time after its exit; the
        # wait on the job's count is proved by the stand-in rows above.
        assert wait_for(lambda: not any(proc.alive(ident) for ident in began)), \
            [ident.pid for ident in began if proc.alive(ident)]
    finally:
        for ident in began:
            if proc.alive(ident):
                kill(ident.pid)


@WINDOWS
def test_on_windows_a_run_that_leaves_nothing_looks_at_its_job_once(monkeypatch):
    from moxi import _win

    looks = []
    real_running = _win.Job.running

    def counted(job):
        looks.append(real_running(job))
        return looks[-1]

    monkeypatch.setattr(_win.Job, "running", counted)

    proc.run([PY, "-c", "pass"], timeout_s=60, end_leftovers=True)

    assert looks == [0]


@WINDOWS
def test_on_windows_the_run_ends_when_its_caller_dies(tmp_path):
    marker = tmp_path / "sleeper.pid"
    caller = f"""
        import sys
        from moxi import proc
        proc.run([sys.executable, {script(tmp_path, "sleeper.py", SLEEPER)!r},
                  {str(marker)!r}], timeout_s=120, end_leftovers=True)
    """
    holder = subprocess.Popen([PY, script(tmp_path, "caller.py", caller)])
    try:
        pid = read_pid(marker)
        holder.kill()
        holder.wait()
        assert wait_for(lambda: ended(pid))
    finally:
        if holder.poll() is None:
            holder.kill()
            holder.wait()


@pytest.mark.skipif(sys.platform != "win32",
                    reason="Job Objects and suspended starts are Windows's")
@pytest.mark.parametrize("fails", ["job", "assign"])
def test_on_windows_a_run_whose_job_fails_kills_the_suspended_child(tmp_path, monkeypatch,
                                                                     fails):
    """The child starts suspended and runs only once it is in its job; when making the job
    or putting the child in it fails, the child is killed and the failure raised, not left
    suspended for ever."""
    from moxi import _win

    started: list[subprocess.Popen] = []
    real_popen = subprocess.Popen

    def recorded(*args, **kwargs):
        child = real_popen(*args, **kwargs)
        started.append(child)
        return child

    def refuse(*_args, **_kwargs):
        raise OSError("no job here")

    monkeypatch.setattr(subprocess, "Popen", recorded)
    if fails == "job":
        monkeypatch.setattr(_win, "Job", refuse)
    else:
        monkeypatch.setattr(_win.Job, "assign", refuse)
    raised: list[BaseException] = []

    def go():
        try:
            proc.run([PY, "-c", "import time; time.sleep(60)"], timeout_s=60,
                     end_leftovers=True)
        except BaseException as exc:  # noqa: BLE001
            raised.append(exc)

    runner = threading.Thread(target=go, daemon=True)
    runner.start()
    runner.join(timeout=PROC_WAIT_S)
    hung = runner.is_alive()
    if hung:
        for child in started:
            child.kill()
        runner.join(timeout=PROC_WAIT_S)
    assert not hung, "run waited on its suspended child"
    assert len(raised) == 1 and isinstance(raised[0], OSError), raised
    assert len(started) == 1 and started[0].returncode is not None
