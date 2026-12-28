"""The pane cap: its figures, the argv a pane runs under each backend, the refusals, what
caps a server's panes, `start` and `run_job` writing the capped argv, and
`moxi-slots-shell` running the user's default command."""

from __future__ import annotations

import os
import sys
from types import SimpleNamespace

import pytest

from moxi import config, paths, proc
from moxi_slots import jobs, launch, launchfile, panes, places, shell, slots, tmux
from moxi_slots.errors import PaneCapError

from slots_kit import kill, record, start_server, wait_answer, wait_for, write_tool

pytestmark = pytest.mark.touches("packages/slots/src/moxi_slots/shell.py",
                                 "packages/slots/src/moxi_slots/launch.py",
                                 "packages/slots/src/moxi_slots/tmux_backend.py",
                                 "packages/slots/src/moxi_slots/jobs.py",
                                 "packages/slots/src/moxi_slots/slots.py",
                                 "packages/slots/src/moxi_slots/server.py")

UNIT = "moxi-pane-0123456789ab.scope"
SLICE = "moxi-sessions.slice"


def figures(max_mib: int, swap_mib: int) -> None:
    record("memory.pane_max_mib", max_mib)
    record("memory.pane_swap_mib", swap_mib)


def required() -> None:
    config.set_value("moxi", "memory_cap.required", value=True, by="test")


@pytest.fixture
def plans(monkeypatch):
    """`cap_plan` replaced: each call is kept, and the plan's backend is `plans.backend`
    (`scope` by default; None with `plans.why`, as on macOS)."""
    seen = SimpleNamespace(backend="scope", why="no job-scope backend (no scope: not "
                                               "Linux; not Windows)", calls=[])

    def plan(cap, env=None):
        seen.calls.append((cap, env))
        if seen.backend != "scope":
            return proc.CapPlan(cap, seen.backend, seen.why)
        host = SimpleNamespace(expands=True, oom_policy=True, line_figures=True)
        return proc.CapPlan(cap, "scope", "a user manager", unit=UNIT, slice_name=SLICE,
                            host=host)

    monkeypatch.setattr(proc, "cap_plan", plan)
    return seen


#: The stand-in `systemd-run`'s file name: on Windows a program is found on PATH only
#: under an extension that PATHEXT names.
SYSTEMD_RUN = "systemd-run.cmd" if sys.platform == "win32" else "systemd-run"


@pytest.fixture
def systemd_run(fence) -> dict[str, str]:
    """A launch env whose PATH holds a `systemd-run`; returns the env."""
    tool = write_tool(fence.short / "sbin" / SYSTEMD_RUN, "exit 0\n")
    return {"PATH": os.pathsep.join([str(tool.parent), "/usr/bin", "/bin"])}


def is_systemd_run(program: str, env: dict[str, str]) -> bool:
    """Whether `program` names the `systemd-run` of `systemd_run`'s env by its path, as
    the system spells it (Windows takes PATHEXT's case for the extension)."""
    tool = os.path.join(env["PATH"].split(os.pathsep)[0], SYSTEMD_RUN)
    return os.path.normcase(program) == os.path.normcase(tool)


def never():
    raise AssertionError("the cap above was read though it isn't needed")


# -- the figures -----------------------------------------------------------------------

def test_the_figures_at_0_give_no_cap_and_the_argv_runs_as_given(plans):
    assert shell.pane_cap() is None
    assert shell.pane_argv(["claude", "-p"], {}, above=never) == ["claude", "-p"]
    assert plans.calls == []


def test_the_swap_figure_turns_on_a_job_scope_in_sessions_with_no_waiter():
    figures(4608, 2560)
    assert shell.pane_cap() == proc.Cap(4608, 2560, group="sessions", kind="job",
                                        name="pane", waiter=False)
    figures(0, 2560)
    assert shell.pane_cap().max_mib is None
    figures(4608, 0)
    assert shell.pane_cap() is None


def test_a_figure_below_0_is_refused_naming_the_key():
    figures(-1, 64)
    with pytest.raises(PaneCapError, match="memory.pane_max_mib is -1, below 0"):
        shell.pane_cap()


def write_config(layout: paths.Layout, text: str) -> None:
    """`text` before what `layout`'s config file holds: a key the reader refuses, which
    `config.set_value` would never write."""
    file = layout.config_file()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text + (file.read_text() if file.exists() else ""))


def test_a_bad_key_the_pane_doesnt_read_leaves_its_figures_read():
    figures(4608, 2560)
    write_config(paths.Layout(places.MODULE), 'max_slots = "many"\n')
    assert shell.pane_cap() == proc.Cap(4608, 2560, group="sessions", kind="job",
                                        name="pane", waiter=False)


def test_a_bad_core_key_the_pane_doesnt_read_leaves_required_read():
    write_config(paths.core(), "[memory_cap]\nrequired = true\nstatic_max_mib = -1\n"
                               "tests_max_mib = 'x'\n")
    assert shell.pane_argv(["claude"], {}, above=lambda: "/app.slice") == ["claude"]
    with pytest.raises(PaneCapError, match="memory_cap.required"):
        shell.pane_argv(["claude"], {}, above=lambda: None)


def test_a_bad_pane_figure_or_required_key_is_still_refused():
    write_config(paths.Layout(places.MODULE), "[memory]\npane_swap_mib = 'lots'\n")
    with pytest.raises(PaneCapError, match="pane_swap_mib"):
        shell.pane_cap()
    paths.Layout(places.MODULE).config_file().unlink()
    write_config(paths.core(), "[memory_cap]\nrequired = 'yes'\n")
    with pytest.raises(PaneCapError, match="the core's memory cap settings can't be "
                                           "read: .*memory_cap.required"):
        shell.pane_argv(["claude"], {}, above=never)


# -- the argv under each backend -------------------------------------------------------

def test_a_scope_plan_gives_systemd_runs_argv_by_its_path(plans, systemd_run):
    figures(4608, 2560)
    argv = shell.pane_argv(["claude", "--x"], systemd_run, above=never)
    assert is_systemd_run(argv[0], systemd_run)
    assert argv[1:argv.index("--")] == [
        "--user", "--scope", "--quiet", "--expand-environment=no",
        f"--unit={UNIT}", f"--slice={SLICE}", "--description=moxi cap; no waiter",
        "-p", "MemoryMax=4608M", "-p", "MemorySwapMax=2560M", "-p", "OOMPolicy=continue"]
    binder = argv[argv.index("--") + 1:]
    assert binder[0] == str(paths.python()) and binder[1:3] == ["-I", "-c"]
    assert binder[4:] == ["-", "-", "-", UNIT, "-", "--", "claude", "--x"]
    assert plans.calls[0][1] is systemd_run


def test_a_scope_with_no_max_figure_carries_only_its_swap(plans, systemd_run):
    figures(0, 2560)
    argv = shell.pane_argv(["claude"], systemd_run, above=never)
    assert "MemorySwapMax=2560M" in argv
    assert not any(word.startswith("MemoryMax=") for word in argv)


def test_no_job_scope_backend_refuses_with_the_reason(plans):
    figures(4608, 2560)
    plans.backend = None
    with pytest.raises(PaneCapError) as caught:
        shell.pane_argv(["claude"], {}, above=never)
    assert str(caught.value) == (
        "slots' pane cap is on (memory.pane_swap_mib), and this machine has no job-scope "
        "backend (no scope: not Linux; not Windows)")
    required()
    with pytest.raises(PaneCapError) as caught:
        shell.pane_argv(["claude"], {}, above=never)
    assert str(caught.value) == (
        "this machine requires a memory cap (memory_cap.required) and has no job-scope "
        "backend (no scope: not Linux; not Windows)")


def test_a_job_object_plan_is_refused(plans):
    figures(4608, 2560)
    plans.backend, plans.why = "job", "Windows: a job object"
    with pytest.raises(PaneCapError, match="its job backend makes no pane cap"):
        shell.pane_argv(["claude"], {}, above=never)


# -- required --------------------------------------------------------------------------

def test_required_with_the_figures_at_0_needs_a_cap_above(plans):
    required()
    with pytest.raises(PaneCapError) as caught:
        shell.pane_argv(["claude"], {}, above=lambda: None)
    assert "this machine requires a memory cap (memory_cap.required)" in str(caught.value)
    assert "set memory.pane_swap_mib and memory.pane_max_mib" in str(caught.value)
    assert shell.pane_argv(["claude"], {}, above=lambda: "/app.slice") == ["claude"]
    assert plans.calls == []


def test_required_refuses_a_pane_scope_with_no_max_figure(plans):
    required()
    figures(0, 2560)
    with pytest.raises(PaneCapError, match="no MemoryMax can't end what runs in it: set "
                                           "memory.pane_max_mib"):
        shell.pane_argv(["claude"], {}, above=never)
    assert plans.calls == []


# -- what caps a server's panes --------------------------------------------------------

def tree(fence, monkeypatch, own: str, figures_at: dict[str, str]) -> int:
    root, procs = fence.short / "cg", fence.short / "proc"
    monkeypatch.setattr(shell, "CGROUP_ROOT", root)
    monkeypatch.setattr(shell, "PROC", procs)
    (procs / "123").mkdir(parents=True)
    (procs / "123" / "cgroup").write_text(f"0::{own}\n")
    (root / own.lstrip("/")).mkdir(parents=True)
    for place, figure in figures_at.items():
        (root / place.lstrip("/") / "memory.max").write_text(f"{figure}\n")
    return 123


def test_the_servers_panes_are_capped_by_an_ancestor_not_its_own_cgroup(fence,
                                                                        monkeypatch):
    own = "/user.slice/user@1000.service/moxi.slice/moxi-sessions.slice/server.service"
    pid = tree(fence, monkeypatch, own, {own: "1048576", "/user.slice": "max",
                                         "/user.slice/user@1000.service": "max"})
    assert shell.server_cap(pid) is None
    (fence.short / "cg" / "user.slice" / "user@1000.service" / "memory.max").write_text(
        "8589934592\n")
    assert shell.server_cap(pid) == "/user.slice/user@1000.service"
    assert shell.server_cap(None) is None
    assert shell.server_cap(99999999) is None


def test_a_launch_whose_program_is_not_found_is_left_for_the_trampoline(plans, fence):
    figures(4608, 2560)
    env = {"PATH": str(fence.short / "empty")}
    assert shell.launch_argv(["no-such-harness"], env, "/", server_pid=None) == [
        "no-such-harness"]
    assert shell.launch_argv(["./tool"], env, str(fence.short), server_pid=None) == [
        "./tool"]
    write_tool(fence.short / "tool", "exit 0\n")
    plans.backend = None
    with pytest.raises(PaneCapError):
        shell.launch_argv(["./tool"], env, str(fence.short), server_pid=None)


# -- start and run_job -----------------------------------------------------------------

@pytest.fixture
def written(monkeypatch):
    """`launchfile.write` replaced: the argv it is given is kept and the launch stops."""
    seen = []

    def write(argv, env, cwd):
        seen.append(argv)
        raise KeyboardInterrupt

    monkeypatch.setattr(launchfile, "write", write)
    return seen


def test_start_and_run_job_write_the_capped_argv(server, plans, systemd_run, written):
    slots.create([1])
    figures(4608, 2560)
    for start in (lambda: launch.start(1, ["sh"], env=systemd_run, cwd="/", label="t"),
                  lambda: jobs.run_job("j", ["sh"], env=systemd_run, cwd="/")):
        with pytest.raises(KeyboardInterrupt):
            start()
    assert len(written) == 2
    for argv in written:
        assert is_systemd_run(argv[0], systemd_run) and f"--unit={UNIT}" in argv
        assert argv[-2:] == ["--", "sh"]


def test_start_and_run_job_write_the_plain_argv_with_the_figures_at_0(server, plans,
                                                                      written):
    slots.create([1])
    for start in (lambda: launch.start(1, ["sh"], env={}, cwd="/", label="t"),
                  lambda: jobs.run_job("j", ["sh"], env={}, cwd="/")):
        with pytest.raises(KeyboardInterrupt):
            start()
    assert written == [["sh"], ["sh"]] and plans.calls == []


def test_start_and_respawn_store_each_panes_scope(server, plans, systemd_run, monkeypatch):
    from moxi_slots import registry, runs

    cgroup = f"/user.slice/moxi.slice/moxi-sessions.slice/{UNIT}"
    monkeypatch.setattr(runs, "planned_cgroup", lambda plan, env: cgroup)
    slots.create([1])
    figures(4608, 2560)
    argv = ["sh", "-c", "exit 0"]
    first = launch.start(1, argv, env=systemd_run, cwd="/", label="first")
    first_scope = registry.read().rows[1].last.scope
    assert first_scope.unit == UNIT and first_scope.cgroup == cgroup
    assert (first_scope.max_mib, first_scope.swap_mib) == (4608, 2560)
    wait_for(lambda: slots.show(1).state == "ended", what="the capped pane to end")
    second = launch.respawn(1, argv, env=systemd_run, cwd="/", label="second")
    second_scope = registry.read().rows[1].last.scope
    assert first.pane_id == second.pane_id
    assert second_scope.unit == UNIT and second_scope.cgroup == cgroup
    assert second_scope.pid != first_scope.pid


def test_a_cap_that_cant_be_made_refuses_before_any_pane(server, plans, systemd_run):
    slots.create([1])
    before = [p.pane_id for p in panes.read()]
    figures(4608, 2560)
    plans.backend = None
    with pytest.raises(PaneCapError, match="no job-scope backend"):
        launch.start(1, ["sh"], env=systemd_run, cwd="/", label="t")
    with pytest.raises(PaneCapError, match="no job-scope backend"):
        jobs.run_job("j", ["sh"], env=systemd_run, cwd="/")
    assert [p.pane_id for p in panes.read()] == before
    assert slots.show(1).state == "free"


def test_required_with_the_figures_at_0_and_no_cap_above_refuses_the_start(
        server, plans, monkeypatch):
    slots.create([1])
    required()
    monkeypatch.setattr(shell, "server_cap", lambda pid: None)
    with pytest.raises(PaneCapError, match="memory_cap.required"):
        launch.start(1, ["sh"], env={}, cwd="/", label="t")
    monkeypatch.setattr(shell, "server_cap", lambda pid: "/user.slice")
    placed = launch.start(1, ["sh", "-c", "exit 0"], env={}, cwd="/", label="t")
    assert placed.exec == "started"


# -- moxi-slots-shell ------------------------------------------------------------------

@pytest.fixture
def execs(monkeypatch):
    """`os.execvp` in `moxi-slots-shell` replaced: the argv is kept, nothing runs."""
    seen = []
    monkeypatch.setattr(shell.os, "execvp", lambda path, argv: seen.append(argv))
    monkeypatch.setenv("SHELL", "/bin/zsh")
    monkeypatch.delenv("TMUX", raising=False)
    return seen


def test_the_shell_runs_the_users_shell_as_a_login_shell_with_the_figures_at_0(execs):
    assert shell.main([]) == 127
    assert execs == [["/bin/zsh", "-l"]]


def test_a_bad_key_the_pane_doesnt_read_still_starts_the_shell(execs):
    write_config(paths.Layout(places.MODULE), 'max_slots = "many"\n')
    write_config(paths.core(), "[memory_cap]\nstatic_max_mib = -1\n")
    assert shell.main([]) == 127
    assert execs == [["/bin/zsh", "-l"]]


def test_the_shell_runs_the_users_default_command_through_their_shell(execs,
                                                                      monkeypatch):
    monkeypatch.setattr(shell, "user_command", lambda read_env, pane_env: "exec fish -i")
    shell.main([])
    assert execs == [["/bin/zsh", "-c", "exec fish -i"]]


def test_the_shell_runs_under_the_cap_when_it_is_on(execs, plans, systemd_run,
                                                    monkeypatch):
    monkeypatch.setenv("PATH", systemd_run["PATH"])
    figures(4608, 2560)
    shell.main([])
    (argv,) = execs
    assert is_systemd_run(argv[0], systemd_run)
    assert argv[-3:] == ["--", "/bin/zsh", "-l"]


def test_the_shell_reads_the_config_its_server_placed(execs, plans, systemd_run, home,
                                                      monkeypatch):
    monkeypatch.setenv("PATH", systemd_run["PATH"])
    figures(4608, 2560)
    placed = paths.Layout(places.MODULE).config_dir()
    name = next(n for n in shell.read_names() if os.environ.get(n) and
                str(placed).startswith(os.environ[n]))
    where = os.environ[name]
    monkeypatch.setenv(name, str(home.parent / "elsewhere"))
    shell.main([])
    assert execs[-1] == ["/bin/zsh", "-l"]
    shell.main([f"{name}={where}"])
    assert is_systemd_run(execs[-1][0], systemd_run)
    assert name not in str(execs[-1])


def test_a_shell_whose_cap_cant_be_made_says_why_and_starts_nothing(execs, plans,
                                                                    capsys):
    figures(4608, 2560)
    plans.backend = None
    assert shell.main([]) == 1
    assert execs == []
    assert capsys.readouterr().err == (
        "moxi-slots-shell: nothing started: slots' pane cap is on (memory.pane_swap_mib), "
        "and this machine has no job-scope backend (no scope: not Linux; not Windows)\n")


def test_the_shell_takes_only_name_value_pairs(execs, capsys):
    assert shell.main(["oops"]) == 2
    assert execs == [] and "usage: moxi-slots-shell" in capsys.readouterr().err


def test_the_users_command_is_read_from_the_server_and_never_slots_own(server):
    pane_env = {"TMUX": f"{server.socket},1,0"}
    assert shell.user_command(os.environ, pane_env) == ""
    tmux.call("set-option", "-g", shell.USER_COMMAND, "exec fish -i")
    assert shell.user_command(os.environ, pane_env) == "exec fish -i"
    tmux.call("set-option", "-g", shell.USER_COMMAND, "exec /env/bin/moxi-slots-shell HOME=/h")
    assert shell.user_command(os.environ, pane_env) == ""
    assert shell.user_command(os.environ, {}) == ""


def test_the_users_command_is_read_past_a_bad_key_it_doesnt_need(server):
    tmux.call("set-option", "-g", shell.USER_COMMAND, "exec fish -i")
    write_config(paths.Layout(places.MODULE), 'max_slots = "many"\n')
    assert shell.user_command(os.environ, {"TMUX": f"{server.socket},1,0"}) == (
        "exec fish -i")


# -- create waits for its home panes ---------------------------------------------------

def home_pane(command: str, *, session: str = "slot-1", dead: bool = False) -> panes.Pane:
    return panes.Pane(session=session, session_id="$1", attached=0, window_id="@1",
                      window_index=0, home=True, run=False, pane_id="%1", pane_index=0,
                      dead=dead, dead_status=None, pid=100, shell="/bin/zsh",
                      command=command)


SHELL_SCRIPT = "/env/bin/moxi-slots-shell"
LOGIN = ["/bin/zsh", "-l"]


@pytest.fixture
def words(monkeypatch):
    """`words(*answers)`: what `proc.cmdline` gives for the home pane, read by read."""
    def give(*answers):
        left = iter(answers)
        monkeypatch.setattr(proc, "cmdline", lambda pid: next(left))
    return give


@pytest.mark.parametrize("command", ["python3.12", "Python", "-Python", "systemd-run",
                                     "tmux", "tmux: server", "moxi-slots-shell"])
def test_a_home_pane_is_starting_under_a_start_steps_name_in_any_case(command, words):
    words()
    assert slots._starting(home_pane(command)) is True
    assert slots._starting(home_pane(command, dead=True)) is False


@pytest.mark.parametrize(("line", "starting"), [
    (["zsh", "-c", f"exec {SHELL_SCRIPT} MOXI_HOME=/m"], True),
    (["/bin/sh", SHELL_SCRIPT, "MOXI_HOME=/m"], True),
    (["/env/bin/python", SHELL_SCRIPT], True),
    (["/usr/bin/systemd-run", "--user", "--scope", "--", "/env/bin/python", *LOGIN], True),
    (["/env/bin/python", "-P", "/env/_bind.py", "--", *LOGIN], True),
    ([], True),
    (None, None),
    (LOGIN, False),
    (["-zsh"], False),
    (["/bin/zsh", "-c", "exec fish -i"], False)])
def test_a_home_pane_under_its_shells_name_is_judged_by_its_command_line(line, starting,
                                                                         words):
    words(line)
    assert slots._starting(home_pane("zsh")) is starting


@pytest.mark.parametrize(("line", "starting"), [
    (["sleep", "60"], False), (None, False), ([], True)])
def test_a_home_pane_running_another_program_is_past_its_start(line, starting, words):
    words(line)
    assert slots._starting(home_pane("sleep")) is starting


def test_await_shells_returns_once_each_home_pane_is_past_its_start(monkeypatch, words):
    reads = iter([
        [home_pane("zsh"), home_pane("python3", session="slot-2")],
        [home_pane("systemd-run"), home_pane("zsh", session="slot-2")],
        [home_pane("zsh"), home_pane("Python", session="slot-3")]])
    words(["zsh", "-c", f"exec {SHELL_SCRIPT}"], LOGIN, LOGIN)
    seen = []
    monkeypatch.setattr(panes, "read", lambda: seen.append(1) or next(reads))
    monkeypatch.setattr(slots.time, "sleep", lambda s: None)
    slots.await_shells([1, 2], wait=60.0)
    assert len(seen) == 3


def test_await_shells_does_not_wait_long_for_a_command_line_nobody_can_read(
        monkeypatch, words):
    seen = []
    words(None, None, ["zsh", "-c", f"exec {SHELL_SCRIPT}"], *[None] * 20)
    monkeypatch.setattr(panes, "read", lambda: seen.append(1) or [home_pane("zsh")])
    monkeypatch.setattr(slots.time, "sleep", lambda s: None)
    slots.await_shells([1], wait=60.0)
    assert len(seen) == 3 + slots.UNREAD_LOOKS


def test_await_shells_gives_up_at_its_wait(monkeypatch):
    seen = []
    monkeypatch.setattr(panes, "read", lambda: seen.append(1) or [home_pane("Python")])
    monkeypatch.setattr(slots.time, "sleep", lambda s: None)
    slots.await_shells([1], wait=0.0)
    assert len(seen) == 1


def test_a_new_slots_home_pane_runs_the_default_command_its_users_config_set(tmux_path,
                                                                            fence):
    conf = fence.short / "user.conf"
    conf.write_text("set -g default-command 'exec sleep 60'\n")
    record("tmux_conf", str(conf))
    proc_ = start_server()
    try:
        wait_answer()
        option = tmux.call("show-options", "-gv", "default-command").out.strip()
        assert shell.is_command(option, str(paths.script(shell.SCRIPT)))
        assert tmux.call("show-options", "-gv", shell.USER_COMMAND).out.strip() == (
            "exec sleep 60")
        slots.create([1])
        wait_for(lambda: tmux.call("display-message", "-p", "-t", "=slot-1:",
                                   "#{pane_current_command}").out.strip() == "sleep",
                 what="the user's default command in the home pane")
    finally:
        kill(tmux_path, places.socket(), proc_)
