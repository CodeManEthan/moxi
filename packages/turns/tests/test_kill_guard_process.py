"""Process checks for the kill guard, including its live entry point."""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Mapping, Sequence
from types import SimpleNamespace

import pytest
import psutil

from moxi_turns.guards import ToolCall, kill_process
from moxi_turns.guards.kill import KillAction, KillTarget, decide
from moxi_turns.guards.kill_process import (
    FOREIGN,
    NO_ROOT,
    OWN,
    PROTECTED,
    UNKNOWN,
    Process,
    ProcessChecker,
    ProcessView,
    ProtectedLookupError,
    SessionProcess,
)


class Table(ProcessView):
    def __init__(
        self,
        processes: Sequence[Process],
        *,
        envs: Mapping[int, Mapping[str, str] | None] | None = None,
        cgroups: Mapping[int, str] | None = None,
        pty: Sequence[int] = (),
        graphical_groups: Sequence[str] = (),
        manager: int | None = None,
        shells: Sequence[str] = ("explorer.exe", "sihost.exe"),
    ):
        self.processes = tuple(processes)
        self.envs = dict(envs or {})
        self.cgroups = dict(cgroups or {})
        self.pty = frozenset(pty)
        self.groups = frozenset(graphical_groups)
        self.manager = manager
        self.shells = frozenset(shells)
        self.cgroup_reads = []
        self.graphical_reads = 0
        self.manager_reads = 0
        self.pty_reads = []

    def all(self):
        return self.processes

    def stat(self, pid):
        found = next((proc for proc in self.processes if proc.pid == pid), None)
        return None if found is None or found.ppid is None else (found.ppid, found.started)

    def env(self, pid):
        return self.envs.get(pid)

    def cgroup(self, pid):
        self.cgroup_reads.append(pid)
        return self.cgroups.get(pid)

    def holds_pty(self, pid):
        self.pty_reads.append(pid)
        return pid in self.pty

    def graphical_groups(self):
        self.graphical_reads += 1
        return self.groups

    def windows_shell_names(self):
        return self.shells

    def user_manager_pid(self, uid):
        self.manager_reads += 1
        return self.manager


def proc(pid, ppid, started, name="", *, user="me", uid=1000, pgid=None, sid=None,
         cmdline=()):
    return Process(pid, ppid, started, name, tuple(cmdline), user, uid, pgid, sid)


def base_table(**values):
    processes = [
        proc(1, 0, 1, "init", user="root", uid=0, pgid=1, sid=1),
        proc(50, 1, 10, "terminal", pgid=50, sid=50),
        proc(100, 50, 20, "claude", pgid=100, sid=100),
        proc(110, 100, 21, "moxi-turns-endpoint", pgid=100, sid=100),
        proc(120, 100, 22, "bash", pgid=120, sid=120),
        proc(130, 120, 23, "worker", pgid=120, sid=120,
             cmdline=("/opt/bin/worker", "--serve")),
        proc(140, 1, 24, "orphan", pgid=120, sid=120),
        proc(150, 1, 25, "foreign", pgid=150, sid=150),
        proc(160, 100, 19, "stale-parent", pgid=160, sid=160),
    ]
    processes.extend(values.pop("extra", ()))
    envs = {
        130: {"CLAUDE_CODE_SESSION_ID": "s1", "CLAUDE_PID": "100"},
        140: {"CLAUDE_CODE_SESSION_ID": "s1", "CLAUDE_PID": "100"},
        150: {"PATH": "/bin"},
        160: None,
    }
    envs.update(values.pop("envs", {}))
    return Table(processes, envs=envs, **values)


def checker(table=None, **values):
    return ProcessChecker(
        view=table or base_table(),
        sessions=(SessionProcess("claude", 100, 110, "s1"),),
        current_pid=110,
        session_id="s1",
        env={"CLAUDE_CODE_SESSION_ID": "s1", "CLAUDE_PID": "100"},
        system="linux",
        current_user="me",
        current_uid=1000,
        **values,
    )


def test_tree_marker_foreign_and_unreadable_processes_follow_the_ownership_rule():
    found = checker()
    assert found.read(130).state == OWN
    assert found.read(140).state == OWN
    assert found.read(150).state == FOREIGN
    assert found.read(160).state == UNKNOWN


def test_an_owned_child_reads_no_unneeded_protected_process_facts():
    table = base_table()
    assert checker(table).read(130).state == OWN
    assert table.cgroup_reads == []
    assert table.graphical_reads == 0
    assert table.manager_reads == 0
    assert table.pty_reads == []


def test_a_readable_empty_env_is_foreign():
    table = base_table(envs={150: {}})
    assert checker(table).read(150).state == FOREIGN


def test_a_later_started_parent_ends_the_ancestry_walk():
    table = base_table(envs={160: {"PATH": "/bin"}})
    assert checker(table).read(160).state == FOREIGN


@pytest.mark.parametrize("pid, reason", [
    (1, "pid 1"),
    (50, "this session's ancestry"),
    (100, "this session's ancestry"),
    (110, "this session's endpoint"),
])
def test_session_ancestry_and_endpoint_are_always_protected(pid, reason):
    decision = checker().read(pid)
    assert decision.state == PROTECTED
    assert decision.reason == reason


def test_user_manager_login_cgroup_graphical_unit_and_pty_holder_are_protected():
    extra = [
        proc(30, 1, 5, "systemd"),
        proc(31, 30, 6, "sd-pam"),
        proc(70, 1, 7, "login-leader"),
        proc(71, 70, 8, "desktop"),
        proc(72, 30, 9, "compositor"),
        proc(73, 30, 9, "tmux"),
    ]
    cgroups = {
        30: "/user.slice/user-1000.slice/user@1000.service/init.scope",
        31: "/user.slice/user-1000.slice/user@1000.service/init.scope",
        70: "/user.slice/user-1000.slice/session-3.scope",
        71: "/user.slice/user-1000.slice/session-3.scope/app.scope",
        72: "/user.slice/user-1000.slice/app.slice/compositor.service",
    }
    table = base_table(
        extra=extra, cgroups=cgroups,
        graphical_groups=("/user.slice/user-1000.slice/app.slice/compositor.service",),
        pty=(73,), manager=30,
    )
    found = ProcessChecker(
        view=table,
        sessions=(SessionProcess("claude", 100, 110, "s1"),),
        current_pid=110,
        session_id="s1",
        env={"XDG_SESSION_ID": "3", "CLAUDE_CODE_SESSION_ID": "s1"},
        system="linux",
        current_user="me",
        current_uid=1000,
    )
    assert {pid: found.read(pid).state for pid in (30, 31, 70, 71, 72, 73)} == {
        pid: PROTECTED for pid in (30, 31, 70, 71, 72, 73)
    }
    assert table.graphical_reads == 1


def test_a_graphical_lookup_timeout_fails_closed_and_names_the_lookup(monkeypatch):
    # The lookup is Linux's alone: the view looks it up only where it sees Linux.
    monkeypatch.setattr(kill_process, "sys", SimpleNamespace(platform="linux"))
    view = ProcessView()
    seen = {}

    def timeout(*args, **kwargs):
        seen.update(kwargs)
        raise subprocess.TimeoutExpired(args[0], kwargs["timeout"])

    monkeypatch.setattr(subprocess, "run", timeout)
    with pytest.raises(ProtectedLookupError, match="graphical-session unit lookup"):
        view.graphical_groups()
    assert seen["timeout"] == 1.5


def test_an_owned_login_ender_is_allowed_but_the_session_ancestry_is_not():
    table = base_table(pty=(130, 100))
    found = checker(table)
    assert found.read(130).state == OWN
    assert found.read(100).state == PROTECTED


def test_another_session_harness_endpoint_path_and_marker_are_protected():
    extra = [
        proc(200, 50, 30, "codex"),
        proc(205, 200, 31, "host-helper"),
        proc(210, 205, 32, "moxi-turns-endpoint"),
        proc(206, 200, 31, "node"),
        proc(207, 206, 32, "bash"),
        proc(208, 207, 33, "tool-child"),
        proc(220, 1, 33, "orphan"),
    ]
    table = base_table(extra=extra, envs={
        220: {"CLAUDE_CODE_SESSION_ID": "s2", "CLAUDE_PID": "200"},
    })
    found = ProcessChecker(
        view=table,
        sessions=(
            SessionProcess("claude", 100, 110, "s1"),
            SessionProcess("codex", 200, 210, "s2"),
        ),
        current_pid=110,
        session_id="s1",
        env={"CLAUDE_CODE_SESSION_ID": "s1", "CLAUDE_PID": "100"},
        system="linux",
        current_user="me",
        current_uid=1000,
    )
    assert all(found.read(pid).state == PROTECTED
               for pid in (200, 205, 206, 207, 210, 220))
    assert found.read(208).state == UNKNOWN


@pytest.mark.parametrize("harness", ["claude", "pi", "codex", "opencode"])
def test_a_live_session_supplies_each_hosted_harness_root(harness):
    found = ProcessChecker(
        view=base_table(),
        sessions=(SessionProcess(harness, 100, 110, "s1"),),
        current_pid=110,
        session_id="s1",
        env={},
        system="linux",
        current_user="me",
        current_uid=1000,
    )
    assert found.root is not None and found.root.pid == 100


def test_unhosted_opencode_uses_its_pid_marker_and_unhosted_codex_uses_ancestry():
    opencode = ProcessChecker(
        view=base_table(), sessions=(), current_pid=110,
        env={"OPENCODE_PID": "100"}, system="linux", current_user="me", current_uid=1000,
    )
    assert opencode.root is not None and opencode.root.pid == 100
    codex_table = base_table()
    codex_table.processes = tuple(
        proc(item.pid, item.ppid, item.started, "codex" if item.pid == 100 else item.name,
             user=item.user, uid=item.uid, pgid=item.pgid, sid=item.sid, cmdline=item.cmdline)
        for item in codex_table.processes
    )
    codex = ProcessChecker(
        view=codex_table, sessions=(), current_pid=110, env={}, system="linux",
        current_user="me", current_uid=1000,
    )
    assert codex.root is not None and codex.root.pid == 100


def test_a_literal_pid_is_refused_when_no_session_root_can_be_found():
    table = Table((proc(1, 0, 1, "init", user="root"), proc(9, 1, 2, "ping")))
    found = ProcessChecker(
        view=table, sessions=(), current_pid=9, env={}, system="linux",
        current_user="me", current_uid=1000,
    )
    decision = found.check(KillAction("kill", (KillTarget("pid", 9),)))
    assert decision.refusal == NO_ROOT


def test_groups_and_posix_patterns_resolve_against_one_frozen_table():
    found = checker()
    assert found.resolve(KillTarget("group", 120)) == (120, 130, 140)
    assert found.resolve(KillTarget("group", 0)) == (100, 110)
    assert found.resolve(KillTarget("pgrep", args=("-f", "worker --serve"))) == (130,)
    assert found.resolve(KillTarget("pkill", args=("-P", "1", "orphan"))) == (140,)
    assert found.resolve(KillTarget("pidof", args=("worker",))) == (130,)
    assert found.resolve(KillTarget("killall", args=("-I", "WORKER"))) == (130,)
    assert found.resolve(KillTarget("pgrep", args=("-n", ".*"))) == (150,)
    assert 130 not in found.resolve(KillTarget("pgrep", args=("-v", "worker")))


def test_a_pattern_selector_the_reader_cannot_reproduce_refuses_the_action():
    action = KillAction("pkill", (KillTarget("pkill", args=("-F", "worker.pid")),))
    assert checker().check(action).refused


def test_windows_name_filter_and_query_forms_resolve():
    found = checker()
    assert found.resolve(KillTarget("taskkill-im", "work*.exe")) == ()
    assert found.resolve(KillTarget("stop-process-name", "work*")) == (130,)
    assert found.resolve(KillTarget("get-process", args=("worker",))) == (130,)
    assert found.resolve(KillTarget(
        "get-process", args=("worker", "-ErrorAction", "Stop"),
    )) == (130,)
    assert found.resolve(KillTarget("get-process")) == tuple(proc.pid for proc in found.processes)
    assert found.resolve(KillTarget("wmic", args=("process", "where", "name='worker'",
                                                   "delete"))) == (130,)
    assert found.resolve(KillTarget("win32-process", args=("Win32_Process",))) == tuple(
        proc.pid for proc in found.processes
    )
    unsupported = KillAction(
        "taskkill", (KillTarget("taskkill-fi", "STATUS eq RUNNING",
                                ("/FI", "STATUS eq RUNNING")),),
    )
    assert found.check(unsupported).refused


def test_macos_and_windows_login_processes_use_their_injected_platform_facts():
    extra = [
        proc(300, 1, 30, "Dock"),
        proc(301, 1, 31, "Finder"),
        proc(302, 1, 32, "SystemUIServer"),
        proc(303, 1, 33, "explorer.exe", user="WORKSTATION\\ME"),
        proc(304, 1, 34, "sihost.exe", user="workstation\\me"),
    ]
    table = base_table(extra=extra, pty=(73,))
    mac = ProcessChecker(
        view=table, sessions=(SessionProcess("claude", 100, 110, "s1"),),
        current_pid=110, session_id="s1", env={}, system="darwin",
        current_user="me", current_uid=1000,
    )
    windows = ProcessChecker(
        view=table, sessions=(SessionProcess("claude", 100, 110, "s1"),),
        current_pid=110, session_id="s1", env={}, system="win32",
        current_user="me", current_uid=None,
    )
    assert all(mac.read(pid).state == PROTECTED for pid in (300, 301, 302))
    assert all(windows.read(pid).state == PROTECTED for pid in (303, 304))


def test_one_refused_process_refuses_the_whole_action_and_missing_pids_pass():
    found = checker()
    action = KillAction("kill", (KillTarget("pid", 999), KillTarget("pid", 150)))
    decision = found.check(action)
    assert [item.state for item in decision.processes] == ["missing", FOREIGN]
    assert decision.refused


def shell_call(command, *, harness="claude", tool="Bash"):
    return ToolCall(
        harness, "s1", None, tool, input={"command": command},
        env={"CLAUDE_CODE_SESSION_ID": "s1", "CLAUDE_PID": "100"},
    )


def test_the_composed_guard_allows_own_and_missing_processes():
    found = checker()
    assert decide(shell_call("kill 130"), processes=found, system="linux") is None
    assert decide(shell_call("kill 999"), processes=found, system="linux") is None


def test_the_composed_guard_names_foreign_protected_and_pattern_fixes():
    found = checker()
    foreign = decide(shell_call("kill 150"), processes=found, system="linux")
    assert foreign == (
        "Refused before it ran (turns kill guard): `kill` would end pid 150 (foreign), "
        "which is not this session's (foreign). Kill only a process you started: by its "
        "number after reading it again, or by `$!` in the same command. If you can't tell "
        "whether a process is yours, leave it and report it."
    )
    protected = decide(shell_call("kill 100"), processes=found, system="linux")
    assert "which is this session's own ancestry" in protected
    assert "Never a parent pid" in protected
    patterned = decide(shell_call("pkill foreign"), processes=found, system="linux")
    assert "would end pid 150 (foreign)" in patterned
    assert "Narrow the pattern, or kill by number." in patterned


def test_the_composed_guard_names_shape_only_refusals_without_a_process_read():
    ending = decide(shell_call("systemctl --user exit"), system="linux")
    assert "`systemctl` is a session-ending verb" in ending
    runtime = decide(shell_call("kill $pid"), system="linux")
    assert "a pid fed at run time, which can't be checked" in runtime
    assert "Print the pid, then kill it by number in the next command." in runtime
    git_bash = decide(shell_call("kill 150"), system="win32")
    assert "a Git Bash pid on Windows" in git_bash
    assert "Use taskkill /PID or Stop-Process -Id with the Windows pid." in git_bash


def test_the_composed_guard_reads_each_windows_harness_dialect():
    found = checker()
    codex = shell_call("Stop-Process -Id 150", harness="codex", tool="Bash")
    assert "would end pid 150 (foreign)" in decide(
        codex, processes=found, system="win32",
    )
    opencode = shell_call("taskkill /PID 150", harness="opencode", tool="shell")
    assert "would end pid 150 (foreign)" in decide(
        opencode, processes=found, system="win32",
    )


def test_the_composed_guard_refuses_a_literal_pid_without_a_session_root():
    table = Table((proc(1, 0, 1, "init", user="root"), proc(9, 1, 2, "ping")))
    found = ProcessChecker(
        view=table, sessions=(), current_pid=9, env={}, system="linux",
        current_user="me", current_uid=1000,
    )
    reason = decide(shell_call("kill 9"), processes=found, system="linux")
    assert "the session couldn't be identified" in reason


def test_the_windows_pid_view_reads_only_the_named_process_paths(monkeypatch):
    table = base_table()
    stat_reads = []
    process_reads = []

    def read_stat(self, pid):
        stat_reads.append(pid)
        return table.stat(pid)

    def read_process(pid):
        process_reads.append(pid)
        item = next(item for item in table.processes if item.pid == pid)
        facts = {"name": item.name, "username": item.user}
        return SimpleNamespace(
            as_dict=lambda *, attrs: {name: facts[name] for name in attrs},
            create_time=lambda: item.started,
        )

    monkeypatch.setattr(ProcessView, "stat", read_stat)
    monkeypatch.setattr(psutil, "Process", read_process)
    view = kill_process._WindowsPidView({130, 150}, current_pid=110)
    assert {item.pid for item in view.all()} == {1, 50, 100, 110, 120, 130, 150}
    assert set(process_reads) == set(stat_reads)
    assert len(stat_reads) == len(set(stat_reads))


def test_the_live_guard_reads_its_user_without_login_names_in_its_env(monkeypatch):
    for name in ("LNAME", "LOGNAME", "USER", "USERNAME"):
        monkeypatch.delenv(name, raising=False)
    # A test run started from Codex would find that Codex among its own parents.
    monkeypatch.setattr(kill_process, "_root_for", lambda *_args: None)
    assert kill_process._current_user()
    command = "taskkill /PID 4242 /F" if sys.platform == "win32" else "kill 4242"
    call = ToolCall("claude", "s1", None, "Bash", input={"command": command}, env={})
    assert "the session couldn't be identified" in decide(call)
