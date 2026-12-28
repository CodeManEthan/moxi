"""The capped start's planning and reading: `Cap`, `cap_plan`, `capped_argv`, `run(cap=)`
with a stand-in backend, `capped_here` on a made-up cgroup tree and on a watch marker,
and `cap_policy`. Nothing here makes a real scope."""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

from moxi import _bind, _cap, config, proc

POSIX = sys.platform != "win32"
LINUX = sys.platform.startswith("linux")


# -- a made-up host ----------------------------------------------------------------------

def fake_system(tmp_path: Path, *, platform: str = "linux", manager: str = "259",
                client: str = "systemd 259 (259.1)", delegated: bool = True,
                stat_lines: bool = True, tools: bool = True, answers: bool = True
                ) -> _cap.System:
    """A host whose systemctl and systemd-run answer as told, with the user manager's
    cgroup under `tmp_path`."""
    root = tmp_path / "cgroup"
    manager_dir = root / "user.slice/user-1000.slice/user@1000.service"
    manager_dir.mkdir(parents=True, exist_ok=True)
    (manager_dir / "cgroup.subtree_control").write_text(
        "cpu memory pids\n" if delegated else "cpu pids\n")
    (manager_dir / "memory.stat").write_text(
        "anon 1\nshmem 2\nkernel 3\nslab_reclaimable 1\nfile 9\n" if stat_lines else "anon 1\n")

    def output(argv):
        if argv[:2] == ["systemctl", "--user"]:
            if not answers:
                return 1, ""
            if "--property=Version" in argv:
                return 0, f"{manager}\n"
            if "--property=ControlGroup" in argv:
                return 0, "/user.slice/user-1000.slice/user@1000.service\n"
            return 0, ""
        if argv == ["systemd-run", "--version"]:
            return 0, f"{client}\n+PAM\n"
        return 127, ""

    return _cap.System(env={"PATH": "/usr/bin"}, platform=platform, output=output,
                       which=(lambda name: f"/usr/bin/{name}") if tools else (lambda name: None),
                       cgroup_root=root, proc_cgroup=tmp_path / "self-cgroup")


RUN = _cap.Cap(128)
JOB = _cap.Cap(None, swap_max_mib=2560, group="jobs", kind="job", name="job")


# -- Cap ---------------------------------------------------------------------------------

@pytest.mark.parametrize("kwargs, words", [
    ({"max_mib": None}, "a run cap has a MemoryMax"),
    ({"max_mib": 0}, "max_mib is a whole number"),
    ({"max_mib": True}, "max_mib is a whole number"),
    ({"max_mib": 128, "swap_max_mib": -1}, "swap_max_mib"),
    ({"max_mib": 128, "high_mib": 128}, "below its max_mib"),
    ({"max_mib": 128, "high_mib": 64, "kind": "job"}, "only a run cap keeps a MemoryHigh"),
    ({"max_mib": 128, "group": "all"}, "group is one of"),
    ({"max_mib": 128, "kind": "pane"}, "kind is one of"),
    ({"max_mib": 128, "name": "Bad Name"}, "lower-case words"),
    ({"max_mib": 128, "line": True}, "only a run cap with a high_mib declares a line"),
    ({"max_mib": 128, "swap_max_mib": 64, "kind": "job", "line": True},
     "only a run cap with a high_mib declares a line"),
])
def test_a_cap_refuses_figures_it_cannot_hold(kwargs, words):
    with pytest.raises(ValueError, match=words):
        _cap.Cap(**kwargs)


def test_a_job_cap_may_have_no_max():
    assert JOB.max_mib is None and JOB.swap_max_mib == 2560


def test_a_caps_name_is_its_kinds_when_not_given():
    assert _cap.Cap(64).name == "run"
    assert _cap.Cap(None, kind="job", group="jobs").name == "job"


# -- the backend -----------------------------------------------------------------------

def test_a_linux_host_with_a_delegating_user_manager_gets_a_scope(tmp_path):
    plan = _cap.cap_plan(RUN, system=fake_system(tmp_path))
    assert plan.backend == "scope"
    assert plan.unit.startswith("moxi-run-") and plan.unit.endswith(".scope")
    assert len(plan.unit) == len("moxi-run-") + 12 + len(".scope")
    assert plan.slice_name == "moxi-tests.slice"
    assert plan.host == _cap.Host(client=259, manager=259, line_figures=True)


@pytest.mark.parametrize("change, reason", [
    ({"tools": False}, "no systemd-run"),
    ({"answers": False}, "no systemd user manager"),
    ({"client": "nothing"}, "systemd version unreadable"),
    ({"delegated": False}, "the user manager has no memory controller"),
    ({"platform": "darwin"}, "not Linux"),
])
def test_each_fallback_to_the_watch_names_its_reason(tmp_path, change, reason):
    plan = _cap.cap_plan(RUN, system=fake_system(tmp_path, **change))
    assert plan.backend == "watch"
    assert reason in plan.why
    assert plan.unit == ""


def test_windows_gets_a_job(tmp_path):
    for cap in (RUN, JOB):
        plan = _cap.cap_plan(cap, system=fake_system(tmp_path, platform="win32"))
        assert (plan.backend, plan.why) == ("job", "Windows: a job object")


def test_a_job_cap_where_neither_scope_nor_job_holds_has_no_backend(tmp_path):
    plan = _cap.cap_plan(JOB, system=fake_system(tmp_path, platform="darwin"))
    assert plan.backend is None
    assert "no job-scope backend" in plan.why and "not Linux" in plan.why
    with pytest.raises(_cap.CapError, match="no job-scope backend"):
        plan.refuse()
    with pytest.raises(_cap.CapError):
        _cap.capped_argv(plan, ["true"])


@pytest.mark.parametrize("cap, middle", [
    (_cap.Cap(None, kind="job", group="jobs"), "moxi-job-"),
    (_cap.Cap(None, kind="job", group="jobs", name="run"), "moxi-job-run-"),
    (_cap.Cap(None, kind="job", group="sessions", name="pane"), "moxi-pane-"),
    (_cap.Cap(64, name="pytest"), "moxi-run-pytest-"),
    (_cap.Cap(64, name="test-x"), "moxi-test-x-"),
])
def test_a_scopes_unit_reads_as_its_caps_kind_inside(tmp_path, cap, middle):
    plan = _cap.cap_plan(cap, system=fake_system(tmp_path))
    assert plan.unit.startswith(middle)
    assert len(plan.unit) == len(middle) + 12 + len(".scope")
    system = tree(tmp_path, {plan.unit: {"memory.max": str(64 << 20)}}, unit=plan.unit)
    assert _cap.capped_here(system=system).kind == cap.kind


def test_a_user_manager_without_the_stat_lines_still_gets_a_scope(tmp_path):
    plan = _cap.cap_plan(RUN, system=fake_system(tmp_path, stat_lines=False))
    assert plan.backend == "scope" and plan.host.line_figures is False


# -- the scope's command line ------------------------------------------------------------

def scope_plan(cap: _cap.Cap, *, client: int = 259, manager: int = 259,
               line_figures: bool = True) -> _cap.CapPlan:
    return _cap.CapPlan(cap, "scope", "test", unit=f"moxi-{cap.name}-0123456789ab.scope",
                        slice_name=_cap.slice_name(cap.group),
                        host=_cap.Host(client=client, manager=manager,
                                       line_figures=line_figures))


def props(argv: list[str]) -> list[str]:
    head = argv[:argv.index("--")]
    return [head[i + 1] for i, part in enumerate(head) if part == "-p"]


@pytest.mark.skipif(not LINUX, reason="the binder names its waiter by Linux start ticks")
def test_a_run_scope_carries_its_figures_its_waiter_and_the_binder_before_argv():
    cap = _cap.Cap(7232, high_mib=5696, name="test")
    argv = _cap.capped_argv(scope_plan(cap), ["pytest", "-q"], started_fd=9,
                            python="/py")
    assert argv[:4] == ["systemd-run", "--user", "--scope", "--quiet"]
    assert "--expand-environment=no" in argv
    assert "--unit=moxi-test-0123456789ab.scope" in argv
    assert "--slice=moxi-tests.slice" in argv
    ticks = _bind.start_ticks(os.getpid())
    assert f"--description=moxi cap; waiter {os.getpid()}:{ticks}" in argv
    assert props(argv) == ["MemoryMax=7232M", "MemoryHigh=5696M", "MemorySwapMax=0M",
                           "OOMPolicy=kill"]
    tail = argv[argv.index("--") + 1:]
    assert tail == ["/py", "-I", "-c", _bind.BIND, "9", str(os.getpid()), ticks,
                    "moxi-test-0123456789ab.scope", "-", "--", "pytest", "-q"]


@pytest.mark.skipif(not LINUX, reason="the binder names its waiter by Linux start ticks")
def test_a_job_scope_has_no_max_unless_set_and_its_oom_policy_continues():
    argv = _cap.capped_argv(scope_plan(JOB), ["claude"])
    assert props(argv) == ["MemorySwapMax=2560M", "OOMPolicy=continue"]
    assert "--slice=moxi-jobs.slice" in argv
    with_max = _cap.Cap(4608, swap_max_mib=2560, group="jobs", kind="job", name="job")
    assert props(_cap.capped_argv(scope_plan(with_max), ["claude"])) == [
        "MemoryMax=4608M", "MemorySwapMax=2560M", "OOMPolicy=continue"]


@pytest.mark.skipif(not LINUX, reason="the binder names its waiter by Linux start ticks")
def test_the_host_decides_the_high_the_oom_policy_and_the_expansion_flag():
    cap = _cap.Cap(512, high_mib=448)
    old = _cap.capped_argv(scope_plan(cap, client=253, manager=252, line_figures=False),
                           ["x"])
    assert props(old) == ["MemoryMax=512M", "MemorySwapMax=0M"]
    assert "--expand-environment=no" not in old
    edge = _cap.capped_argv(scope_plan(cap, client=254, manager=253), ["x"])
    assert "--expand-environment=no" in edge
    assert props(edge)[-1] == "OOMPolicy=kill"


def binder_whole(argv: list[str]) -> str:
    """The binder's WHOLE argument in a scope's command line."""
    tail = argv[argv.index("--") + 1:]
    return tail[tail.index("--") - 1]


@pytest.mark.skipif(not LINUX, reason="the binder names its waiter by Linux start ticks")
def test_below_253_the_binder_ends_a_run_whole_and_leaves_a_job_scope_alone():
    old_run = _cap.capped_argv(scope_plan(_cap.Cap(512), manager=252), ["x"])
    assert binder_whole(old_run) == "1"
    old_job = _cap.capped_argv(scope_plan(JOB, manager=252), ["x"])
    assert binder_whole(old_job) == "-"
    new_run = _cap.capped_argv(scope_plan(_cap.Cap(512), manager=253), ["x"])
    assert binder_whole(new_run) == "-"


@pytest.mark.skipif(not LINUX, reason="the binder names its waiter by Linux start ticks")
def test_a_lined_scope_puts_its_line_field_before_its_waiter_field():
    cap = _cap.Cap(9536, high_mib=8000, name="check", line=True)
    argv = _cap.capped_argv(scope_plan(cap), ["pytest"])
    ticks = _bind.start_ticks(os.getpid())
    [description] = [part for part in argv if part.startswith("--description=")]
    assert description == f"--description=moxi cap; line; waiter {os.getpid()}:{ticks}"
    unbound = _cap.Cap(9536, high_mib=8000, name="check", line=True, waiter=False)
    assert "--description=moxi cap; line; no waiter" in _cap.capped_argv(
        scope_plan(unbound), ["pytest"])
    no_high = _cap.capped_argv(scope_plan(cap, line_figures=False), ["pytest"])
    assert f"--description=moxi cap; waiter {os.getpid()}:{ticks}" in no_high
    assert "MemoryHigh=8000M" not in props(no_high)


def test_a_scope_with_no_waiter_has_no_waiter_in_its_description_or_binder():
    cap = _cap.Cap(None, swap_max_mib=64, group="sessions", kind="job", name="pane",
                   waiter=False)
    argv = _cap.capped_argv(scope_plan(cap), ["sh"], python="/py")
    assert "--description=moxi cap; no waiter" in argv
    tail = argv[argv.index("--") + 1:]
    assert tail[4:] == ["-", "-", "-", "moxi-pane-0123456789ab.scope", "-", "--", "sh"]


def test_a_watch_plan_runs_capwatch_and_a_job_plan_has_no_command_line():
    watch = _cap.CapPlan(RUN, "watch", "test")
    argv = _cap.capped_argv(watch, ["pytest"], started_fd=7, python="/py")
    me = proc.identity(os.getpid())
    assert argv == ["/py", "-P", "-m", "moxi.capwatch", "7", f"{me.pid}:{me.started!r}",
                    "128", "--", "pytest"]
    with pytest.raises(ValueError, match="run or spawn starts it"):
        _cap.capped_argv(_cap.CapPlan(RUN, "job", "test"), ["pytest"])


# -- run(cap=) with a stand-in backend ----------------------------------------------------

#: A stand-in for the binder: writes the started byte and execs the command, or, given
#: `fail` first, says why on stderr and exits 1 without starting it.
STAND_IN = textwrap.dedent("""\
    import os, sys
    if sys.argv[1] == "fail":
        print("no scope for you", file=sys.stderr)
        sys.exit(1)
    os.write(int(sys.argv[1]), b"x")
    os.close(int(sys.argv[1]))
    os.execvp(sys.argv[2], sys.argv[2:])
    """)


@pytest.fixture
def stand_in(monkeypatch):
    """`capped_argv` replaced by the stand-in, on a watch plan; `calls` holds each plan."""
    calls = []
    mode = {"fail": False}

    def fake(plan, argv, *, started_fd=None, python=None):
        calls.append(plan)
        first = "fail" if mode["fail"] else str(started_fd)
        return [sys.executable, "-c", STAND_IN, first, *map(os.fspath, argv)]

    monkeypatch.setattr(_cap, "capped_argv", fake)
    return calls, mode


WATCH = _cap.CapPlan(RUN, "watch", "test")


@pytest.mark.skipif(not POSIX, reason="Windows caps a run with a job, not a command line")
def test_run_with_a_cap_keeps_on_start_tag_and_output(stand_in):
    calls, _ = stand_in
    heard = []
    done = proc.run(["sh", "-c", 'echo "$$ $MOXI_RUN_TAG"'], timeout_s=30, cap=WATCH,
                    tag="t-1", on_start=heard.append)
    assert done.returncode == 0
    pid, tag = done.stdout.decode().split()
    assert (int(pid), tag) == (heard[0].pid, "t-1")
    assert calls == [WATCH]


@pytest.mark.skipif(not POSIX, reason="Windows caps a run with a job, not a command line")
def test_run_with_a_cap_keeps_its_timeout_and_end_leftovers(stand_in, tmp_path):
    started = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired):
        proc.run(["sleep", "30"], timeout_s=1, cap=WATCH)
    assert time.monotonic() - started < 10
    marker = tmp_path / "left"
    done = proc.run(["sh", "-c", f"(sleep 3; touch {marker}) >/dev/null 2>&1 & echo $!"], timeout_s=30,
                    cap=WATCH, end_leftovers=True)
    left = int(done.stdout.split()[0])
    time.sleep(0.2)
    assert (ident := proc.identity(left)) is None or not proc.alive(ident)
    time.sleep(3.2)
    assert not marker.exists()


@pytest.mark.skipif(not POSIX, reason="Windows caps a run with a job, not a command line")
def test_a_cap_that_fails_to_start_refuses_the_run_with_its_words(stand_in, tmp_path):
    _, mode = stand_in
    mode["fail"] = True
    marker = tmp_path / "ran"
    with pytest.raises(_cap.CapError, match="no scope for you") as caught:
        proc.run(["touch", str(marker)], timeout_s=30, cap=WATCH)
    assert "exit 1" in str(caught.value)
    assert not marker.exists()
    with pytest.raises(_cap.CapError, match="its message is above"):
        proc.run(["true"], timeout_s=30, cap=WATCH, capture=False)


@pytest.mark.skipif(not POSIX, reason="Windows caps a spawn with a job, not a command line")
def test_spawn_with_a_cap_returns_once_its_command_started(stand_in, tmp_path):
    _, mode = stand_in
    child = proc.spawn(["sleep", "30"], cap=WATCH)
    try:
        assert child.poll() is None
    finally:
        child.lifeline.close()
        child.kill()
        child.wait()
    mode["fail"] = True
    with pytest.raises(_cap.CapError, match="could not be made"):
        proc.spawn(["sleep", "30"], cap=WATCH, detached=True, output=tmp_path / "out")


def test_a_plan_with_no_backend_starts_nothing(monkeypatch):
    def popen(*args, **kwargs):
        raise AssertionError("nothing may start")

    monkeypatch.setattr(proc.subprocess, "Popen", popen)
    none = _cap.CapPlan(JOB, None, "no job-scope backend (test)")
    with pytest.raises(_cap.CapError, match="no job-scope backend"):
        proc.run(["true"], timeout_s=5, cap=none)
    with pytest.raises(_cap.CapError, match="no job-scope backend"):
        proc.spawn(["true"], cap=none, detached=True)


def test_run_without_a_cap_starts_argv_as_given(monkeypatch):
    seen = []
    real = subprocess.Popen

    def popen(args, **kwargs):
        seen.append((list(args), "pass_fds" in kwargs))
        return real(args, **kwargs)

    monkeypatch.setattr(proc.subprocess, "Popen", popen)
    argv = [sys.executable, "-c", "pass"]
    assert proc.run(argv, timeout_s=30).returncode == 0
    assert seen == [(argv, False)]


# -- capped_here on a cgroup tree ------------------------------------------------------

SCOPE_PATH = ("user.slice/user-1000.slice/user@1000.service/moxi.slice/moxi-tests.slice/"
              "moxi-test-0123456789ab.scope")


def tree(tmp_path: Path, figures: dict[str, dict[str, str]],
         unit: str = "moxi-test-0123456789ab.scope") -> _cap.System:
    """A cgroup tree down to the scope `unit`, each level's files `max` unless `figures`
    sets them (by the level's name)."""
    system = fake_system(tmp_path)
    place = system.cgroup_root
    path = SCOPE_PATH.rpartition("/")[0] + "/" + unit
    for part in path.split("/"):
        place = place / part
        place.mkdir(exist_ok=True)
        for name in ("memory.max", "memory.high", "memory.swap.max"):
            (place / name).write_text(figures.get(part, {}).get(name, "max") + "\n")
    system.proc_cgroup.write_text(f"0::/{path}\n")
    return system


def test_max_everywhere_is_no_cap(tmp_path):
    assert _cap.capped_here(system=tree(tmp_path, {})) is None


def test_a_high_alone_is_no_cap(tmp_path):
    system = tree(tmp_path, {"moxi-test-0123456789ab.scope": {"memory.high": "1048576"}})
    assert _cap.capped_here(system=system) is None


def test_a_max_two_levels_up_is_a_job_cap_named_by_its_path(tmp_path):
    held = _cap.capped_here(system=tree(tmp_path, {"moxi.slice": {"memory.max": "1073741824"}}))
    assert held.backend == "scope" and held.kind == "job"
    assert held.where == "/user.slice/user-1000.slice/user@1000.service/moxi.slice"
    assert (held.max_mib, held.unit, held.group, held.above) == (1024, "moxi.slice", None,
                                                                 None)


def test_the_nearest_cap_is_a_run_in_its_group_with_the_next_above(tmp_path):
    system = tree(tmp_path, {
        "moxi-test-0123456789ab.scope": {"memory.max": str(512 << 20),
                                         "memory.high": str(448 << 20),
                                         "memory.swap.max": "0"},
        "moxi-tests.slice": {"memory.max": str(12608 << 20)}})
    held = _cap.capped_here(system=system)
    assert (held.kind, held.group, held.unit) == ("run", "tests", "moxi-test-0123456789ab.scope")
    assert (held.max_mib, held.high_mib, held.swap_max_mib) == (512, 448, 0)
    assert (held.above.unit, held.above.max_mib, held.above.kind) == ("moxi-tests.slice",
                                                                      12608, "job")


# -- the watch marker ------------------------------------------------------------------

@pytest.fixture
def sleeper():
    started = []

    def start():
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        started.append(child)
        deadline = time.monotonic() + 10
        while proc.identity(child.pid) is None and time.monotonic() < deadline:
            time.sleep(0.01)
        return child, proc.identity(child.pid)

    yield start
    for child in started:
        child.kill()
        child.wait()


def marker(watcher: proc.ProcId, root: proc.ProcId, max_mib: int = 256) -> dict:
    return {_cap.CAP_WATCH_ENV: f"{watcher.pid}:{watcher.started!r}:{root.pid}:"
                                f"{root.started!r}:{max_mib}"}


def watch_here(env: dict, tmp_path: Path):
    system = _cap.System(env=env, platform="none", proc_cgroup=tmp_path / "none")
    return _cap.capped_here(system=system)


@pytest.mark.skipif(not POSIX, reason="a watch is made only where a job can't be")
def test_a_live_watcher_of_this_process_or_an_ancestor_counts(sleeper, tmp_path):
    _, watcher = sleeper()
    me = proc.identity(os.getpid())
    held = watch_here(marker(watcher, me), tmp_path)
    assert (held.backend, held.kind, held.max_mib) == ("watch", "run", 256)
    assert held.where == f"watch {watcher.pid}"
    up = proc.identity(os.getppid())
    assert watch_here(marker(watcher, up), tmp_path) is not None


@pytest.mark.skipif(not POSIX, reason="a watch is made only where a job can't be")
def test_a_watch_marker_counts_only_while_true(sleeper, tmp_path):
    child, watcher = sleeper()
    _, other = sleeper()
    me = proc.identity(os.getpid())
    assert watch_here(marker(watcher, other), tmp_path) is None  # not an ancestor
    wrong = proc.ProcId(watcher.pid, watcher.started - 100)
    assert watch_here(marker(wrong, me), tmp_path) is None
    assert watch_here({_cap.CAP_WATCH_ENV: "1:2:3"}, tmp_path) is None
    child.kill()
    child.wait()
    assert watch_here(marker(watcher, me), tmp_path) is None


# -- the policy ------------------------------------------------------------------------

def test_the_policy_ships_off_and_reads_a_change_at_the_next_call():
    assert _cap.cap_policy() == _cap.Policy()
    assert _cap.cap_policy().on() == []
    config.set_value("moxi", "memory_cap.tests", value=True, by="test")
    config.set_value("moxi", "memory_cap.tests_max_mib", 12608, by="test")
    policy = _cap.cap_policy()
    assert (policy.tests, policy.tests_max_mib) == (True, 12608)
    assert policy.on() == ["memory_cap.tests", "memory_cap.tests_max_mib"]


def test_the_policy_refuses_a_figure_below_zero():
    config.set_value("moxi", "memory_cap.static_max_mib", -1, by="test")
    with pytest.raises(config.ConfigError) as caught:
        _cap.cap_policy()
    assert caught.value.key == "memory_cap.static_max_mib"
    assert "below 0" in caught.value.problem


# -- the tests group's figure ---------------------------------------------------------------

def test_the_tests_group_figure_is_set_only_where_it_differs():
    calls = []
    shown = {"value": "infinity"}

    def output(argv):
        calls.append(argv[2:])
        if "show" in argv:
            return 0, shown["value"] + "\n"
        return 0, ""

    system = _cap.System(env={}, output=output, which=lambda name: name)
    plan = scope_plan(_cap.Cap(512, name="test"))
    _cap.set_group_figure(plan, _cap.Policy(tests_max_mib=12608), system)
    assert calls[-1] == ["set-property", "--runtime", "moxi-tests.slice", "MemoryMax=12608M"]
    calls.clear()
    shown["value"] = str(12608 << 20)
    _cap.set_group_figure(plan, _cap.Policy(tests_max_mib=12608), system)
    assert [call[0] for call in calls] == ["show"]
    calls.clear()
    _cap.set_group_figure(plan, _cap.Policy(), system)
    _cap.set_group_figure(scope_plan(_cap.Cap(512, group="checks")),
                          _cap.Policy(tests_max_mib=12608), system)
    assert calls == []


def test_a_tests_group_figure_that_cannot_be_set_refuses():
    def output(argv):
        return (1, "") if "set-property" in argv else (0, "infinity\n")

    system = _cap.System(env={}, output=output, which=lambda name: name)
    with pytest.raises(_cap.CapError, match="could not be set"):
        _cap.set_group_figure(scope_plan(_cap.Cap(512)), _cap.Policy(tests_max_mib=256),
                              system)


# -- the names moxi.proc carries --------------------------------------------------------------

def test_proc_carries_the_cap_names_and_loads_them_at_first_use():
    code = ("import sys, moxi.proc as p; a = 'moxi._cap' in sys.modules; "
            "p.Cap; print(a, 'moxi._cap' in sys.modules)")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          check=True)
    assert done.stdout.split() == ["False", "True"]
    for name in ("Cap", "CapError", "CapPlan", "HeldCap", "KillLog", "MemoryKill",
                 "MemoryKills", "Policy", "Reaped", "SuggestedCap", "cap_plan",
                 "cap_policy", "capped_argv", "capped_here", "memory_kills", "reap",
                 "suggested_cap"):
        assert name in proc.__all__ and getattr(proc, name) is not None
    with pytest.raises(AttributeError):
        proc.no_such_name  # noqa: B018 -- the attribute read is the test


FSTAT_ARGV = [sys.executable, "-c", "import os, sys; os.fstat(int(sys.argv[1]))"]


@pytest.mark.skipif(not POSIX, reason="Windows caps a spawn with a job and hands on no descriptor")
@pytest.mark.parametrize("handed", [True, False])
def test_a_watch_capped_spawn_hands_on_its_pass_fds_at_their_numbers(tmp_path, handed):
    fd = os.open(tmp_path / "held", os.O_RDWR | os.O_CREAT, 0o644)
    try:
        child = proc.spawn([*FSTAT_ARGV, str(fd)], cap=WATCH,
                           pass_fds=(fd,) if handed else (), stderr=subprocess.DEVNULL)
        assert child.wait(timeout=30) == (0 if handed else 1)
    finally:
        os.close(fd)


def test_pass_fds_on_windows_is_refused(monkeypatch):
    monkeypatch.setattr(proc, "_WINDOWS", True)
    with pytest.raises(ValueError, match="POSIX only"):
        proc.spawn(["true"], pass_fds=(5,))


# -- the figure to suggest ---------------------------------------------------------------

@pytest.mark.parametrize(("total_mib", "max_mib", "swap_max_mib"), [
    (31744, 5632, 3072),        # 32 GB as the system counts it
    (32768, 5632, 3072),
    (16384, 4096, 2048),
    (7821, 4096, 2048),         # 8 GB
    (2048, 4096, 2048),         # the least, whatever the machine
    (24576, 4096, 2048),        # a sixth is the least exactly
    (24577, 4608, 2560),
    (65536, 11264, 5632),
    (131072, 22016, 11264),
])
def test_the_suggested_figure_is_a_sixth_at_least_4_gib_in_steps_of_512(
        tmp_path, total_mib, max_mib, swap_max_mib):
    found = proc.suggested_cap(total_mib=total_mib, system=fake_system(tmp_path))
    assert found == proc.SuggestedCap(max_mib, swap_max_mib, total_mib)
    assert max_mib % 512 == 0 and swap_max_mib % 512 == 0


def test_windows_is_suggested_the_same_figure(tmp_path):
    system = fake_system(tmp_path, platform="win32", tools=False)
    assert proc.suggested_cap(total_mib=31744, system=system) == proc.SuggestedCap(
        5632, 3072, 31744)


@pytest.mark.parametrize("platform", ["darwin", "linux"])
def test_where_no_job_cap_can_be_made_nothing_is_suggested_and_it_says_why(
        tmp_path, platform):
    system = fake_system(tmp_path, platform=platform, tools=False)
    found = proc.suggested_cap(total_mib=31744, system=system)
    assert (found.max_mib, found.swap_max_mib, found.total_mib) == (None, None, 31744)
    assert found.why == _cap.cap_plan(JOB, system=system).why
    assert found.why.startswith("no job-scope backend (no scope: ")


def test_the_machines_memory_is_read_where_none_is_given(tmp_path, monkeypatch):
    meminfo = tmp_path / "meminfo"
    meminfo.write_text("MemTotal:       32506268 kB\nMemFree:  1 kB\n")
    system = fake_system(tmp_path)
    assert _cap._total_mib(system, meminfo) == 31744
    meminfo.write_text("MemFree:  1 kB\n")
    with pytest.raises(OSError, match="has no MemTotal line"):
        _cap._total_mib(system, meminfo)
    with pytest.raises(OSError):
        _cap._total_mib(system, tmp_path / "none")
    # This machine's own figure, read for real on each system.
    found = proc.suggested_cap()
    assert found.total_mib > 0
    if found.max_mib is not None:
        assert found.max_mib >= 4096 and found.max_mib >= found.total_mib // 6
        assert found.swap_max_mib * 2 >= found.max_mib
    else:
        assert found.swap_max_mib is None and found.why

