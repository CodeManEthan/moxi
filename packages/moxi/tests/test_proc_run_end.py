"""`proc.run`'s options that name a run and end all of it, `tag`, `on_start` and
`end_leftovers`, and the one that has a timeout ask the first process to end before the
rest, `leader_grace_s`. Real processes, in the test's own folder."""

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
def test_a_leftover_whose_env_stops_reading_is_still_ended(tmp_path, monkeypatch):
    """A process found by its tag stays in the set until it has ended. One being killed
    reads an empty environment once it has let go of its memory, while it still runs;
    here every read after the first reads so."""
    marker = tmp_path / "left.pid"
    reads: dict[int, int] = {}
    real = proc.process_env

    def env_once(pid):
        reads[pid] = reads.get(pid, 0) + 1
        return real(pid) if reads[pid] == 1 else {}

    monkeypatch.setattr(proc, "process_env", env_once)
    proc.run([PY, script(tmp_path, "leaves.py", LEAVES_ONE),
              script(tmp_path, "sleeper.py", SLEEPER), str(marker), "setsid", "ignore"],
             timeout_s=60, tag=a_tag(), end_leftovers=True, grace_s=0.2)
    left = read_pid(marker)
    try:
        assert reads.get(left), "the leftover's environment was never read"
        assert ended(left), "the run returned while the leftover still ran"
    finally:
        kill(left)


def group_unread(monkeypatch, *pids: int) -> None:
    """From here on `os.getpgid` fails for `pids`, as macOS has it for a killed process
    that the process list still shows."""
    real = os.getpgid

    def getpgid(pid):
        if pid in pids:
            raise ProcessLookupError(pid)
        return real(pid)

    monkeypatch.setattr(os, "getpgid", getpgid)


@POSIX
@pytest.mark.parametrize("how", ["group", "tag"])
def test_a_process_found_stays_in_the_set_while_its_group_cannot_be_read(monkeypatch, how):
    """A leftover that still runs is not taken as gone because its group stops reading;
    its end, which the process list shows, takes it out."""
    tag = a_tag() if how == "tag" else None
    left = subprocess.Popen([PY, "-c", "import time; time.sleep(120)"],
                            env={**os.environ, **({proc.RUN_TAG_ENV: tag} if tag else {})},
                            start_new_session=True)
    try:
        # A tagged one is looked for under another group than its own.
        members = proc._run_members(os.getpgid(0) if tag else left.pid, tag)

        def found():
            return left.pid in [process.pid for process in members()]

        assert wait_for(found), "the leftover was never found"
        group_unread(monkeypatch, left.pid)
        monkeypatch.setattr(proc, "process_env", lambda pid: None)
        assert found(), "a process that still runs was taken as gone"
        left.kill()
        assert wait_for(lambda: not found()), "a process that ended stayed in the set"
    finally:
        left.kill()
        left.wait()


@POSIX
def test_a_process_whose_group_never_read_is_not_taken_into_the_set(monkeypatch):
    other = subprocess.Popen([PY, "-c", "import time; time.sleep(120)"],
                             start_new_session=True)
    try:
        group_unread(monkeypatch, other.pid)
        members = proc._run_members(other.pid, a_tag())
        assert other.pid not in [process.pid for process in members()]
    finally:
        other.kill()
        other.wait()


@POSIX
def test_a_process_whose_status_cannot_be_read_leaves_the_set(monkeypatch):
    import psutil

    left = subprocess.Popen([PY, "-c", "import time; time.sleep(120)"],
                            start_new_session=True)
    try:
        members = proc._run_members(left.pid, None)
        assert left.pid in [process.pid for process in members()]
        group_unread(monkeypatch, left.pid)

        def unread(process):
            raise psutil.AccessDenied(process.pid)

        monkeypatch.setattr(psutil.Process, "status", unread)
        assert members() == []
    finally:
        left.kill()
        left.wait()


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


# -- leader_grace_s ----------------------------------------------------------------------

# An ssh and the jump it goes through, in one group. Each appends the time it got SIGTERM
# to its mark. The jump (argv: pid file, mark, seconds) ends that many seconds after the
# ssh has, or at SIGTERM. The ssh (argv: jump script, pid file, mark, the jump's three,
# "ends" or "deaf", "own" or "shared") starts the jump, the stderr its own or the ssh's,
# and ends at SIGTERM unless it is deaf.
JUMP = """
    import os, signal, sys, time
    pid_file, mark, after_s = sys.argv[1:4]
    def heard(signum, frame):
        with open(mark, "a") as fh:
            fh.write(f"{time.monotonic()}\\n")
        os._exit(0)
    signal.signal(signal.SIGTERM, heard)
    ssh = os.getppid()
    with open(pid_file + ".tmp", "w") as fh:
        fh.write(str(os.getpid()))
    os.replace(pid_file + ".tmp", pid_file)
    while os.getppid() == ssh:
        time.sleep(0.02)
    time.sleep(float(after_s))
"""
SSH = """
    import os, signal, subprocess, sys, time
    jump, pid_file, mark, jump_pid_file, jump_mark, after_s, ear, stderr = sys.argv[1:9]
    def heard(signum, frame):
        with open(mark, "a") as fh:
            fh.write(f"{time.monotonic()}\\n")
        if ear == "ends":
            os._exit(0)
    signal.signal(signal.SIGTERM, heard)
    subprocess.Popen([sys.executable, jump, jump_pid_file, jump_mark, after_s],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=None if stderr == "shared" else subprocess.DEVNULL)
    while not os.path.exists(jump_pid_file):
        time.sleep(0.02)
    with open(pid_file + ".tmp", "w") as fh:
        fh.write(str(os.getpid()))
    os.replace(pid_file + ".tmp", pid_file)
    while True:
        time.sleep(1)
"""


class SshRun:
    """One run of the stand-in ssh to its timeout: `due`, the earliest the timeout can
    have come, `returned`, when `run` raised, each one's marks, and the two pids."""

    TIMEOUT_S = 0.3

    def __init__(self, tmp_path: Path, *, after_s: float, ear: str = "ends",
                 stderr: str = "own", raises=subprocess.TimeoutExpired, **options):
        self.pid_file, self.mark = tmp_path / "ssh.pid", tmp_path / "ssh.mark"
        self.jump_pid_file, self.jump_mark = tmp_path / "jump.pid", tmp_path / "jump.mark"
        self.due = 0.0
        argv = [PY, script(tmp_path, "ssh.py", SSH), script(tmp_path, "jump.py", JUMP),
                str(self.pid_file), str(self.mark), str(self.jump_pid_file),
                str(self.jump_mark), str(after_s), ear, stderr]
        with pytest.raises(raises):
            proc.run(argv, timeout_s=self.TIMEOUT_S, on_start=self.started, **options)
        self.returned = time.monotonic()

    def started(self, _ident) -> None:
        # Both run and hear signals before the run's time starts.
        self.pid, self.jump_pid = read_pid(self.pid_file), read_pid(self.jump_pid_file)
        self.due = time.monotonic() + self.TIMEOUT_S

    @staticmethod
    def marks(path: Path) -> list[float]:
        return [float(line) for line in path.read_text().split()] if path.exists() else []

    @property
    def ssh_heard(self) -> list[float]:
        return self.marks(self.mark)

    @property
    def jump_heard(self) -> list[float]:
        return self.marks(self.jump_mark)

    def all_ended(self) -> bool:
        return ended(self.pid) and ended(self.jump_pid)


@POSIX
@pytest.mark.parametrize("stderr", ["own", "shared"])
def test_a_jump_that_ends_by_itself_after_its_ssh_is_never_signalled(tmp_path, stderr):
    done = SshRun(tmp_path, after_s=0.3, stderr=stderr, leader_grace_s=PROC_WAIT_S)
    assert len(done.ssh_heard) == 1
    assert done.jump_heard == []
    assert done.all_ended()
    assert done.returned - done.due < PROC_WAIT_S  # not held for the whole grace


@POSIX
@pytest.mark.parametrize("stderr", ["own", "shared"])
def test_a_jump_that_outlives_the_grace_is_signalled_after_it(tmp_path, stderr):
    done = SshRun(tmp_path, after_s=120, stderr=stderr, leader_grace_s=1)
    assert len(done.ssh_heard) == 1
    [heard] = done.jump_heard
    assert heard >= done.due + 1
    assert wait_for(done.all_ended)


@POSIX
def test_an_ssh_that_ignores_the_signal_is_killed_after_both_graces(tmp_path):
    done = SshRun(tmp_path, after_s=120, ear="deaf", leader_grace_s=1, grace_s=1)
    first, second = done.ssh_heard  # alone, then with its group
    assert first >= done.due and second >= done.due + 1
    [heard] = done.jump_heard
    assert heard >= done.due + 1
    assert 2 <= done.returned - done.due < 2 + PROC_WAIT_S
    assert wait_for(done.all_ended)


@POSIX
def test_without_leader_grace_s_the_group_is_signalled_at_once(tmp_path):
    done = SshRun(tmp_path, after_s=120)
    [ssh], [jump] = done.ssh_heard, done.jump_heard
    assert abs(jump - ssh) < proc.KILL_GRACE
    assert wait_for(done.all_ended)


@POSIX
@pytest.mark.parametrize("stderr", ["own", "shared"])
def test_an_interrupt_while_the_jump_is_waited_for_ends_it_at_once(tmp_path, stderr):
    """With the ssh's stderr held by the jump the interrupt lands in `communicate`, which
    reaps the ended ssh on its way out; without it, in the wait for the group."""
    def interrupt():
        pid = read_pid(tmp_path / "ssh.pid")
        wait_for(lambda: ended(pid))
        proc._interrupt_main()

    threading.Thread(target=interrupt, daemon=True).start()
    done = SshRun(tmp_path, after_s=120, stderr=stderr, raises=KeyboardInterrupt,
                  leader_grace_s=100)
    assert done.returned - done.due < 100
    assert done.jump_heard == []
    assert wait_for(done.all_ended)


@pytest.mark.parametrize("option", ["terminal", "leave_tree", "end_leftovers"])
def test_leader_grace_s_is_refused_where_a_run_ends_by_other_rules(option):
    began = []
    with pytest.raises(ValueError, match=f"leader_grace_s.*takes no {option}=True"):
        proc.run([PY, "-c", "pass"], timeout_s=60, leader_grace_s=1,
                 on_start=began.append, **{option: True})
    assert began == []


def test_proc_public_names_are_these():
    assert proc.__all__ == ["LIFELINE_ENV", "RUN_TAG_ENV", "CODES_KEPT", "CAP_START_S",
                            "ENDED_EXIT", "ENDED_WATCH", "ENDED_DEADLINE", "TerminalRun",
                            "NoTerminal", "terminal_here", "plain_text", "ProcId", "run", "spawn", "tie", "Handle", "exec_env", "lifeline",
                            "lifeline_kind", "last_interrupt", "identity", "alive", "children",
                            "end_tree",
                            "process_env",
                             "cmdline", "lower_priority",
                             "status", "parent", "Cap", "CapError", "CapPlan",
                             "HeldCap", "KillLog", "MemoryKill", "MemoryKills", "Policy",
                             "Reaped", "SuggestedCap", "cap_plan", "cap_policy",
                             "capped_argv", "capped_here", "memory_kills", "reap",
                             "suggested_cap"]
    assert proc.RUN_TAG_ENV == "MOXI_RUN_TAG"


# -- Windows -----------------------------------------------------------------------------

class StandInJob:
    """A Windows job that holds the processes `pids`, ended by the core's own decisions
    (`moxi._win._end_listed`) through stand-in calls: those in `stays` are never gone,
    `fails` makes each read of the list raise, `interrupts` makes each wait raise
    `KeyboardInterrupt`. Every handle it hands out is written down, and every close."""

    def __init__(self, *pids: int, stays=(), fails: bool = False,
                 interrupts: bool = False):
        self.held = list(pids)
        self.stays = set(stays)
        self.fails = fails
        self.interrupts = interrupts
        self.terminated = 0
        self.looks = 0
        self.waited: list[int] = []
        self.opened: list[int] = []
        self.closed: list[int] = []

    def end(self, timeout_s: float, exit_code: int = 1):
        from moxi import _win

        return _win._end_listed(self, timeout_s, exit_code)

    def pids(self) -> list[int]:
        self.looks += 1
        if self.fails:
            raise OSError("no reading")
        return [] if self.terminated else list(self.held)

    def open(self, pid: int) -> int:
        self.opened.append(pid)
        return pid

    def terminate(self, exit_code: int = 1) -> None:
        self.terminated += 1

    def wait(self, handle: int, timeout_ms: int) -> bool:
        assert self.terminated
        self.waited.append(handle)
        if self.interrupts:
            raise KeyboardInterrupt
        return handle not in self.stays

    def close(self, handle: int | None = None) -> None:
        if handle is not None:
            self.closed.append(handle)


class Exited:
    """A first process that has exited and been reaped."""

    returncode = 0


@pytest.fixture
def on_windows(monkeypatch):
    monkeypatch.setattr(proc, "_WINDOWS", True)


def test_on_windows_the_end_waits_for_each_process_the_terminated_job_held(on_windows):
    job = StandInJob(5, 6)

    assert proc._end_run(Exited(), job, None, first_signal="SIGTERM",
                         grace_s=PROC_WAIT_S) == (None, None)

    assert job.terminated == 1
    assert job.waited == [5, 6]
    assert job.closed == [5, 6]


def test_on_windows_an_empty_job_is_waited_on_not_at_all(on_windows):
    job = StandInJob()

    proc._end_run(Exited(), job, None, first_signal="SIGTERM", grace_s=PROC_WAIT_S)

    assert job.terminated == 1
    assert job.waited == []


def test_on_windows_processes_not_gone_at_the_grace_are_logged_with_their_count(on_windows,
                                                                               caplog):
    job = StandInJob(5, 6, 7, 8, stays={5, 6, 8})

    with caplog.at_level("WARNING", logger="moxi.proc"):
        assert proc._end_run(Exited(), job, None, first_signal="SIGTERM",
                             grace_s=0.3) == (None, None)

    [record] = caplog.records
    assert "3 running process" in record.getMessage()
    assert job.closed == [5, 6, 7, 8]


def test_on_windows_a_list_that_cannot_be_read_is_logged_and_not_waited_on(on_windows,
                                                                          caplog):
    job = StandInJob(5, fails=True)

    with caplog.at_level("WARNING", logger="moxi.proc"):
        proc._end_run(Exited(), job, None, first_signal="SIGTERM", grace_s=PROC_WAIT_S)

    assert job.looks == 1
    assert job.terminated == 1
    [record] = caplog.records
    assert "no reading" in record.getMessage()


def test_on_windows_a_process_that_may_not_be_opened_is_logged(on_windows, caplog):
    job = StandInJob(5, 6)
    job.open = lambda pid: None if pid == 6 else pid

    with caplog.at_level("WARNING", logger="moxi.proc"):
        proc._end_run(Exited(), job, None, first_signal="SIGTERM", grace_s=PROC_WAIT_S)

    [record] = caplog.records
    assert "1 process(es) this account may not open" in record.getMessage()
    assert job.waited == [5]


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


def test_on_windows_a_terminal_end_waits_for_each_process_the_job_held(monkeypatch):
    job = StandInJob(5, 6)

    assert terminal_run_on_windows(monkeypatch, job, end_leftovers=True) == (
        proc.ENDED_EXIT, 0)

    assert job.waited == [5, 6]
    assert job.closed == [5, 6]
    assert job.terminated == 1


def test_on_windows_a_terminal_end_waits_once_for_a_process_that_stays(monkeypatch,
                                                                       caplog):
    job = StandInJob(5, 6, 7, stays={5, 6, 7})

    with caplog.at_level("WARNING", logger="moxi.proc"):
        assert terminal_run_on_windows(monkeypatch, job, end_leftovers=True,
                                       grace_s=0.3) == (proc.ENDED_EXIT, 0)

    [record] = caplog.records
    assert "3 running process" in record.getMessage()
    assert job.waited == [5, 6, 7]


def test_on_windows_an_interrupt_in_a_terminal_end_wait_is_raised_without_another(
        monkeypatch):
    job = StandInJob(5, interrupts=True)
    console = StandInConsole()

    with pytest.raises(KeyboardInterrupt):
        terminal_run_on_windows(monkeypatch, job, end_leftovers=True, console=console)

    assert job.waited == [5]
    assert job.closed == [5]
    assert console.closed


def test_on_windows_a_terminal_end_without_end_leftovers_waits_on_nothing(monkeypatch):
    job = StandInJob(5)

    terminal_run_on_windows(monkeypatch, job, end_leftovers=False)

    assert job.looks == 0
    assert job.waited == []
    assert job.terminated >= 1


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
def test_on_windows_leader_grace_s_still_ends_the_whole_job_at_once(tmp_path):
    marker = tmp_path / "left.pid"
    seen = []

    def on_start(_ident):
        seen.append(running(read_pid(marker)))

    keeps_on = """
        import subprocess, sys, time
        subprocess.Popen([sys.executable, *sys.argv[1:3]])
        time.sleep(120)
    """
    began = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired):
        proc.run([PY, script(tmp_path, "keeps.py", keeps_on),
                  script(tmp_path, "sleeper.py", SLEEPER), str(marker)],
                 timeout_s=0.3, on_start=on_start, leader_grace_s=100)
    took = time.monotonic() - began
    [left] = seen
    try:
        assert took < 100
        assert wait_for(lambda: not proc.alive(left)), f"{left.pid} still runs"
    finally:
        if proc.alive(left):
            kill(left.pid)


@WINDOWS
def test_on_windows_a_run_that_leaves_nothing_waits_on_nothing(monkeypatch):
    """The job may still list a process of the run that has ended: it is stood in here,
    the run's own process, in every list read before the job is terminated. `Job.end`
    takes a handle on it, and the handle says it has ended before any wait, so nothing
    holds the run up; the list read after the terminate is empty, and every process the
    end held is gone."""
    from moxi import _win

    started, lists, ended_before, ends = [], [], [], []
    terminated = []
    real_pids, real_wait = _win.Job.pids, _win.wait_process
    real_terminate, real_end = _win.Job.terminate, _win.Job.end

    def listed(job):
        now = real_pids(job)
        if not terminated and started[0] not in now:
            now = [started[0], *now]  # ended, and still listed
        lists.append(now)
        return now

    def waited(handle, timeout_ms):
        ended_before.append(real_wait(handle, 0))
        return real_wait(handle, timeout_ms)

    def terminate(job, exit_code=1):
        terminated.append(exit_code)
        return real_terminate(job, exit_code)

    def end(job, timeout_s, exit_code=1):
        ends.append(real_end(job, timeout_s, exit_code))
        return ends[-1]

    monkeypatch.setattr(_win.Job, "pids", listed)
    monkeypatch.setattr(_win.Job, "terminate", terminate)
    monkeypatch.setattr(_win.Job, "end", end)
    monkeypatch.setattr(_win, "wait_process", waited)

    proc.run([PY, "-c", "pass"], timeout_s=60, end_leftovers=True,
             on_start=lambda ident: started.append(ident.pid))

    assert started[0] in lists[0], lists
    assert terminated and lists[-1] == [], lists
    assert all(ended_before), f"waited on a process that still ran: {lists}"
    assert len(ends) == 1 and ends[0].gone, ends


class Held:
    """Wait handles on processes, taken while they run and closed on every path."""

    def __init__(self):
        self.handles: dict[int, int] = {}

    def take(self, pid: int) -> None:
        from moxi import _win

        handle = _win.wait_handle(pid)
        assert handle is not None, f"{pid} may not be opened"
        self.handles[pid] = handle

    def still_running(self) -> list[int]:
        """The pids whose process has not ended, read at once."""
        from moxi import _win

        return [pid for pid, handle in self.handles.items()
                if not _win.wait_process(handle, 0)]

    def close(self) -> None:
        from moxi import _win

        for pid, handle in self.handles.items():
            if not _win.wait_process(handle, 0):
                kill(pid)
            _win.close_handle(handle)
        self.handles.clear()


@WINDOWS
def test_on_windows_end_leftovers_returns_only_once_the_leftover_is_gone(tmp_path):
    marker = tmp_path / "left.pid"
    held = Held()
    try:
        proc.run([PY, script(tmp_path, "leaves.py", LEAVES_ONE),
                  script(tmp_path, "sleeper.py", SLEEPER), str(marker), "group"],
                 timeout_s=60, on_start=lambda _ident: held.take(read_pid(marker)),
                 end_leftovers=True)
        # Looked at at once: a terminated process lives on for some milliseconds.
        assert held.still_running() == []
        assert len(held.handles) == 1
    finally:
        held.close()


# Writes its pid to argv[1], then holds argv[2] MiB and sleeps.
HOLDS_MEMORY = """
    import os, sys, time
    held = bytearray(int(sys.argv[2]) << 20)
    for at in range(0, len(held), 4096):
        held[at] = 1
    with open(sys.argv[1] + ".tmp", "w") as fh:
        fh.write(str(os.getpid()))
    os.replace(sys.argv[1] + ".tmp", sys.argv[1])
    time.sleep(120)
"""


@WINDOWS
def test_on_windows_a_leftover_not_gone_within_the_grace_is_logged(tmp_path, caplog):
    """With no grace, a leftover holding much memory is either gone when `run` returns
    or named in its warning: the bound ends the wait, and it is not hidden."""
    marker = tmp_path / "left.pid"
    leaves = """
        import os, subprocess, sys, time
        holder, marker = sys.argv[1:3]
        # Off the run's pipes: on them it would hold `run` to its deadline.
        subprocess.Popen([sys.executable, holder, marker, "600"], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        while not os.path.exists(marker):
            time.sleep(0.02)
    """
    held = Held()
    try:
        with caplog.at_level("WARNING", logger="moxi.proc"):
            proc.run([PY, script(tmp_path, "leaves.py", leaves),
                      script(tmp_path, "holder.py", HOLDS_MEMORY), str(marker)],
                     timeout_s=60, on_start=lambda _ident: held.take(read_pid(marker)),
                     end_leftovers=True, grace_s=0)
            running_at_return = held.still_running()
        said = [record.getMessage() for record in caplog.records]
        if running_at_return:
            # Two where the interpreter is a venv's: its launcher and the python it starts.
            assert any("running process" in line for line in said), said
        assert len(held.handles) == 1
    finally:
        held.close()


@WINDOWS
def test_on_windows_a_process_started_as_the_run_ends_is_gone_when_it_returns(tmp_path):
    """The first process starts children without pause until the run's deadline; each
    one the job held is gone when `run` returns, the last ones started included."""
    pids_file = tmp_path / "started.txt"
    starts = f"""
        import subprocess, sys
        with open({str(pids_file)!r}, "a") as fh:
            while True:
                child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
                fh.write(f"{{child.pid}}\\n")
                fh.flush()
    """
    with pytest.raises(subprocess.TimeoutExpired):
        proc.run([PY, script(tmp_path, "starts.py", starts)], timeout_s=3,
                 end_leftovers=True)
    returned = time.time()
    started = [int(line) for line in pids_file.read_text().split()]
    still = []
    for pid in started:
        ident = proc.identity(pid)
        # A pid given again since the run returned names another process.
        if ident is not None and ident.started <= returned and proc.alive(ident):
            still.append(pid)
    try:
        assert started
        assert still == []
    finally:
        for pid in still:
            kill(pid)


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
