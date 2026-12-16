"""The binder and the reaper: a scope ends with the process that holds its place.

The binder is run by hand here, outside any scope, where it ends its command's group
(Linux). The reaper's choice is read from made-up listings. The `live` tests, only with
`MOXI_TEST_LIVE=1` on Linux with a systemd user manager that delegates memory, make real
scopes in a slice of their own and stop it when they end.
"""

from __future__ import annotations

import os
import secrets
import shutil
import signal
import subprocess
import sys
import time

import pytest

from moxi import _bind, _cap, _reap

LINUX = sys.platform.startswith("linux")
linux_only = pytest.mark.skipif(not LINUX, reason="the binder is the scope backend's: Linux")

# Read when the module loads, before the fence empties the environment.
REAL_ENV = {name: os.environ[name] for name in ("XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS")
            if name in os.environ}


def waiter() -> tuple[subprocess.Popen, str]:
    """A stand-in waiter and its start ticks."""
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    deadline = time.monotonic() + 10
    while (ticks := _bind.start_ticks(child.pid)) is None and time.monotonic() < deadline:
        time.sleep(0.01)
    return child, ticks


def bound(waiter_pid: int, ticks: str, *command: str, unit: str = "moxi-test-none.scope",
          **kwargs) -> subprocess.Popen:
    return subprocess.Popen([sys.executable, "-I", "-c", _bind.BIND, "-", str(waiter_pid),
                             ticks, unit, "-", "--", *command], start_new_session=True,
                            **kwargs)


def gone(pid: int, seconds: float) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if _bind.start_ticks(pid) is None:
            return True
        time.sleep(0.02)
    return False


# -- the binder ------------------------------------------------------------------------

@linux_only
def test_the_run_ends_within_two_seconds_of_its_waiters_kill():
    held, ticks = waiter()
    run = bound(held.pid, ticks, "sh", "-c", "sleep 60 & echo $! ; wait",
                stdout=subprocess.PIPE, text=True)
    try:
        sleeper = int(run.stdout.readline())
        held.kill()
        held.wait()
        killed = time.monotonic()
        run.wait(5)
        assert time.monotonic() - killed < 2.0
        assert gone(sleeper, 2.0)
    finally:
        held.kill()
        run.kill()
        run.wait()


@linux_only
def test_the_shells_wait_returns_when_its_own_child_ends():
    held, ticks = waiter()
    try:
        run = bound(held.pid, ticks, "sh", "-c", "sleep 0.5 & wait; echo done",
                    stdout=subprocess.PIPE, text=True)
        out, _ = run.communicate(timeout=10)
        assert (run.returncode, out.strip()) == (0, "done")
    finally:
        held.kill()
        held.wait()


@linux_only
def test_the_command_keeps_the_binders_pid():
    held, ticks = waiter()
    try:
        run = bound(held.pid, ticks, "sh", "-c", "echo $$", stdout=subprocess.PIPE, text=True)
        out, _ = run.communicate(timeout=10)
        assert int(out) == run.pid
    finally:
        held.kill()
        held.wait()


@linux_only
def test_a_binder_given_a_gone_waiter_exits_3_and_runs_nothing(tmp_path):
    held, ticks = waiter()
    held.kill()
    held.wait()
    marker = tmp_path / "ran"
    run = bound(held.pid, ticks, "touch", str(marker))
    assert run.wait(10) == _bind.WAITER_GONE
    assert not marker.exists()
    alive, alive_ticks = waiter()
    try:
        other = bound(alive.pid, str(int(alive_ticks) + 1), "touch", str(marker))
        assert other.wait(10) == _bind.WAITER_GONE
        assert not marker.exists()
    finally:
        alive.kill()
        alive.wait()


@linux_only
def test_the_started_byte_comes_before_the_command():
    read_end, write_end = os.pipe()
    try:
        run = subprocess.Popen([sys.executable, "-I", "-c", _bind.BIND, str(write_end), "-",
                                "-", "moxi-test-none.scope", "-", "--", "true"],
                               pass_fds=(write_end,))
        os.close(write_end)
        write_end = -1
        assert os.read(read_end, 1) == b"x"
        assert run.wait(10) == 0
    finally:
        os.close(read_end)
        if write_end >= 0:
            os.close(write_end)


#: Run in a user and mount namespace of its own: puts a tmpfs over the cgroup tree, makes
#: this process's cgroup there with `memory.oom.group` a file (`$1` = file) or a
#: directory that can't be written (`$1` = dir), and execs the binder with WHOLE `1` and
#: the cgroup's name as its unit. The command prints what the file holds.
IN_SCOPE = """\
mount -t tmpfs none /sys/fs/cgroup || exit 77
cg=$(sed -n 's/^0:://p' /proc/self/cgroup)
mkdir -p "/sys/fs/cgroup$cg"
if [ "$1" = dir ]; then mkdir "/sys/fs/cgroup$cg/memory.oom.group"
else : > "/sys/fs/cgroup$cg/memory.oom.group"; fi
exec "$2" -I -c "$3" "$4" - - "${cg##*/}" 1 -- cat "/sys/fs/cgroup$cg/memory.oom.group"
"""


def whole_in_scope(oom_group: str) -> tuple[subprocess.CompletedProcess, bytes]:
    """The binder in a faked scope of its own, and the started byte it wrote."""
    if shutil.which("unshare") is None:
        pytest.skip("needs unshare")
    read_end, write_end = os.pipe()
    try:
        done = subprocess.run(["unshare", "--user", "--map-root-user", "--mount", "sh", "-c",
                               IN_SCOPE, "sh", oom_group, sys.executable, _bind.BIND,
                               str(write_end)], pass_fds=(write_end,), capture_output=True,
                              text=True, timeout=30)
        os.close(write_end)
        write_end = -1
        started = os.read(read_end, 1)
    finally:
        os.close(read_end)
        if write_end >= 0:
            os.close(write_end)
    if done.returncode == 77 or "unshare:" in done.stderr:
        pytest.skip(f"no user and mount namespace here: {done.stderr.strip()}")
    return done, started


@linux_only
def test_a_binder_that_sets_its_scopes_oom_group_runs_the_command():
    done, started = whole_in_scope("file")
    assert (done.returncode, done.stdout, started) == (0, "1", b"x"), done.stderr


@linux_only
def test_a_binder_that_cant_set_its_scopes_oom_group_runs_nothing_and_says_why():
    done, started = whole_in_scope("dir")
    assert done.returncode == _bind.NOT_WHOLE
    assert (done.stdout, started) == ("", b"")
    assert "memory.oom.group can't be written" in done.stderr


def test_start_ticks_names_a_live_process_and_nothing_else():
    if not LINUX:
        assert _bind.start_ticks(os.getpid()) is None
        return
    assert _bind.start_ticks(os.getpid()).isdigit()
    assert _bind.start_ticks(2 ** 22 + 1) is None


# -- the Description's form -------------------------------------------------------------

def older_reaper_waiter(words: str) -> str | None:
    """The waiter a reaper from before the line field reads from a Description, in its
    own words: None for a scope it takes as no waiter scope and leaves alone."""
    if not words.startswith("moxi cap; waiter "):
        return None
    return words[len("moxi cap; waiter "):].strip()


def test_an_older_reaper_reads_a_lined_description_as_no_waiter_scope():
    assert older_reaper_waiter("moxi cap; waiter 12:345") == "12:345"
    assert older_reaper_waiter("moxi cap; line; waiter 12:345") is None
    assert older_reaper_waiter("moxi cap; line; no waiter") is None
    assert older_reaper_waiter("moxi cap; no waiter") is None


@pytest.mark.parametrize("words, waiter, line", [
    ("moxi cap; waiter 12:345", "12:345", False),
    ("moxi cap; line; waiter 12:345", "12:345", True),
    ("moxi cap; no waiter", None, False),
    ("moxi cap; line; no waiter", None, True),
    ("moxi cap; later; line; waiter 12:345", "12:345", True),
    ("moxi cap; waiter x:1", "x:1", False),
    ("moxi cap; waiter ", "", False),
])
def test_the_parser_reads_the_waiter_last_and_the_line_before_it(words, waiter, line):
    assert _cap.described(words) == _cap.Described(waiter=waiter, line=line)


def test_the_parser_reads_no_description_moxi_did_not_write():
    assert _cap.described("moxi-dev check in /x") is None
    assert _cap.described("") is None


# -- the reaper's choice, on made-up listings --------------------------------------------------

def listing(units: dict[str, tuple[str, str]], calls: list) -> _cap.System:
    """A user manager that lists `units` (name: (description, ActiveState))."""

    def output(argv):
        calls.append(argv[2:])
        if "list-units" in argv:
            return 0, "".join(f"{name} loaded {state} running x\n"
                              for name, (_, state) in units.items())
        if "show" in argv:
            blocks = [f"Id={name}\nDescription={words}\nControlGroup=\nActiveState={state}"
                      for name, (words, state) in units.items() if name in argv]
            return 0, "\n\n".join(blocks) + "\n"
        return 0, ""

    return _cap.System(env={}, platform="linux", output=output, which=lambda name: name)


@linux_only
def test_the_reaper_takes_only_moxi_scopes_whose_waiter_is_gone():
    held, ticks = waiter()
    dead, dead_ticks = waiter()
    dead.kill()
    dead.wait()
    try:
        calls: list = []
        system = listing({
            "moxi-test-aaaaaaaaaaaa.scope": (f"moxi cap; waiter {dead.pid}:{dead_ticks}",
                                             "active"),
            "moxi-test-bbbbbbbbbbbb.scope": (f"moxi cap; waiter {held.pid}:{ticks}",
                                             "active"),
            "moxi-pane-cccccccccccc.scope": ("moxi cap; no waiter", "active"),
            "moxi-dev-check-dddddddddddd.scope": ("moxi-dev check in /x", "active"),
            "moxi-job-eeeeeeeeeeee.scope": (f"moxi cap; waiter {held.pid}:{int(ticks) + 1}",
                                            "active"),
            "moxi-run-ffffffffffff.scope": (f"moxi cap; waiter {dead.pid}:{dead_ticks}",
                                            "failed"),
            "moxi-check-111111111111.scope": (
                f"moxi cap; line; waiter {dead.pid}:{dead_ticks}", "active"),
            "moxi-check-222222222222.scope": (f"moxi cap; line; waiter {held.pid}:{ticks}",
                                              "active"),
            "moxi-check-333333333333.scope": ("moxi cap; line; no waiter", "active"),
        }, calls)
        assert [(one.unit, one.waiter) for one in _reap.orphans(system)] == [
            ("moxi-test-aaaaaaaaaaaa.scope", f"{dead.pid}:{dead_ticks}"),
            ("moxi-job-eeeeeeeeeeee.scope", f"{held.pid}:{int(ticks) + 1}"),
            ("moxi-check-111111111111.scope", f"{dead.pid}:{dead_ticks}")]
        assert not [call for call in calls if call[0] in ("kill", "stop", "reset-failed")]
        calls.clear()
        ended = _reap.reap(system)
        assert [one.unit for one in ended] == ["moxi-test-aaaaaaaaaaaa.scope",
                                               "moxi-job-eeeeeeeeeeee.scope",
                                               "moxi-check-111111111111.scope"]
        acts = [call for call in calls if call[0] in ("kill", "stop", "reset-failed")]
        assert acts == [["reset-failed", "moxi-run-ffffffffffff.scope"],
                        ["kill", "--signal=SIGKILL", "moxi-test-aaaaaaaaaaaa.scope"],
                        ["stop", "moxi-test-aaaaaaaaaaaa.scope"],
                        ["kill", "--signal=SIGKILL", "moxi-job-eeeeeeeeeeee.scope"],
                        ["stop", "moxi-job-eeeeeeeeeeee.scope"],
                        ["kill", "--signal=SIGKILL", "moxi-check-111111111111.scope"],
                        ["stop", "moxi-check-111111111111.scope"]]
    finally:
        held.kill()
        held.wait()


def test_the_reaper_lists_nothing_off_linux_or_without_a_manager():
    assert _reap.orphans(_cap.System(env={}, platform="darwin")) == []
    down = _cap.System(env={}, platform="linux", output=lambda argv: (1, ""),
                       which=lambda name: name)
    assert _reap.orphans(down) == [] and _reap.reap(down) == []


# -- live: real scopes ----------------------------------------------------------------------

def _host() -> _cap.Host | str:
    return _cap.find_host(_cap.System(env={**REAL_ENV, "PATH": os.environ.get("PATH", "")}))


@pytest.fixture
def user_manager(monkeypatch):
    """A slice and unit names of this test's own, in the real user manager; the slice is
    stopped at the end, which ends anything left in it."""
    found = _host()
    if not isinstance(found, _cap.Host):
        pytest.skip(f"needs a systemd user manager with the memory controller ({found})")
    for name, value in REAL_ENV.items():
        monkeypatch.setenv(name, value)
    mark = f"t{secrets.token_hex(4)}"
    monkeypatch.setattr(_cap, "_SLICE_ROOT", f"moxi-{mark}")
    monkeypatch.setattr(_reap, "_PATTERN", f"moxi-test-{mark}-*.scope")
    yield f"test-{mark}"
    subprocess.run(["systemctl", "--user", "stop", f"moxi-{mark}.slice"],
                   capture_output=True, timeout=30)
    subprocess.run(["systemctl", "--user", "reset-failed", f"moxi-test-{mark}-*.scope"],
                   capture_output=True, timeout=30)


def scope_state(unit: str) -> str:
    return subprocess.run(["systemctl", "--user", "show", "--property=ActiveState", "--value",
                           unit], capture_output=True, text=True, timeout=30).stdout.strip()


def start_bound(name: str, waiter_pid: int, monkeypatch) -> tuple[subprocess.Popen, str]:
    """A real scope running `sleep 60`, bound to `waiter_pid`."""
    monkeypatch.setattr(_cap, "_own_pid", lambda: waiter_pid)
    plan = _cap.cap_plan(_cap.Cap(64, name=name))
    assert plan.backend == "scope"
    run = subprocess.Popen(_cap.capped_argv(plan, ["sleep", "60"]), start_new_session=True)
    deadline = time.monotonic() + 10
    while scope_state(plan.unit) != "active":
        assert time.monotonic() < deadline, "the scope did not start"
        time.sleep(0.05)
    return run, plan.unit


def scope_pids(unit: str) -> list[int]:
    group = subprocess.run(["systemctl", "--user", "show", "--property=ControlGroup",
                            "--value", unit], capture_output=True, text=True,
                           timeout=30).stdout.strip()
    procs = _cap.CGROUP_ROOT / group.lstrip("/") / "cgroup.procs"
    return [int(pid) for pid in procs.read_text().split()]


@pytest.mark.live
@linux_only
def test_a_real_scope_ends_within_two_seconds_of_its_waiters_kill(user_manager, monkeypatch):
    held, _ = waiter()
    run, unit = start_bound(user_manager, held.pid, monkeypatch)
    try:
        held.kill()
        held.wait()
        killed = time.monotonic()
        run.wait(5)
        assert time.monotonic() - killed < 2.0
        deadline = time.monotonic() + 2
        while scope_state(unit) in ("active", "deactivating"):
            assert time.monotonic() < deadline, f"{unit} outlived its waiter"
            time.sleep(0.05)
    finally:
        held.kill()
        run.kill()
        run.wait()


@pytest.mark.live
@linux_only
def test_the_reaper_stops_a_scope_whose_waiter_and_binder_were_killed(user_manager,
                                                                     monkeypatch):
    held, _ = waiter()
    kept, _ = waiter()
    orphan, orphan_unit = start_bound(user_manager, held.pid, monkeypatch)
    live_run, live_unit = start_bound(user_manager, kept.pid, monkeypatch)
    tmux = f"tmux-spawn-{user_manager}.scope"
    other = subprocess.Popen(["systemd-run", "--user", "--scope", "--quiet",
                              f"--unit={tmux}", f"--slice={_cap.slice_name('tests')}",
                              "--", "sleep", "60"], start_new_session=True)
    try:
        for pid in scope_pids(orphan_unit):
            if pid != orphan.pid:
                os.kill(pid, signal.SIGKILL)  # the binder's guard
        time.sleep(0.5)
        assert scope_state(orphan_unit) == "active"  # its waiter still lives
        held.kill()
        held.wait()
        time.sleep(0.5)
        # Any capped start on this machine reaps too, so another process may take the
        # orphan first; this reaper lists and ends it, or finds it already gone.
        listed = [one.unit for one in _reap.orphans()]
        ended = [one.unit for one in _reap.reap()]
        assert listed in ([orphan_unit], []) and ended in ([orphan_unit], [])
        orphan.wait(5)
        assert scope_state(orphan_unit) not in ("active", "deactivating")
        assert scope_state(live_unit) == "active"
        assert scope_state(tmux) == "active"
    finally:
        for child in (held, kept, orphan, live_run, other):
            child.kill()
            child.wait()
