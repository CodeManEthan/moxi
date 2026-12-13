"""Stop checks use injected manager, multiplexer, process, and environment facts."""

from __future__ import annotations

import re
import subprocess
from collections.abc import Mapping, Sequence

import pytest

from moxi_turns.guards import KILL_MATCH, ToolCall
from moxi_turns.guards.kill import (
    RUNTIME_STOP,
    KillAction,
    KillTarget,
    classify,
    decide,
)
from moxi_turns.guards.kill_process import Process, ProcessChecker, ProcessView, SessionProcess
from moxi_turns.guards.kill_stop import (
    LOOKUP_FAILED,
    REACHES_PROTECTED,
    ScreenSession,
    StopChecker,
    StopLookupError,
    StopView,
    TmuxPane,
    TmuxState,
    UnitInfo,
)


class ProcessTable(ProcessView):
    def __init__(
        self,
        processes: Sequence[Process],
        *,
        envs: Mapping[int, Mapping[str, str] | None] | None = None,
        cgroups: Mapping[int, str] | None = None,
        pty: Sequence[int] = (),
    ):
        self.processes = tuple(processes)
        self.envs = dict(envs or {})
        self.cgroups = dict(cgroups or {})
        self.pty = frozenset(pty)

    def all(self):
        return self.processes

    def stat(self, pid):
        found = next((proc for proc in self.processes if proc.pid == pid), None)
        return None if found is None or found.ppid is None else (found.ppid, found.started)

    def env(self, pid):
        return self.envs.get(pid)

    def cgroup(self, pid):
        return self.cgroups.get(pid)

    def holds_pty(self, pid):
        return pid in self.pty

    def graphical_groups(self):
        return frozenset()

    def user_manager_pid(self, uid):
        return None


class ManagerTable(StopView):
    def __init__(
        self,
        *,
        units: Mapping[str, UnitInfo] | None = None,
        globs: Mapping[str, Sequence[str]] | None = None,
        tmux: TmuxState | None = None,
        screens: Sequence[ScreenSession] = (),
        launchd: Mapping[tuple[str, str], int | None] | None = None,
        fail: str | None = None,
    ):
        self.units = dict(units or {})
        self.globs = {key: tuple(value) for key, value in (globs or {}).items()}
        self.tmux_state = tmux
        self.screens = tuple(screens)
        self.launchd = dict(launchd or {})
        self.fail = fail

    def _maybe_fail(self, name):
        if self.fail == name:
            lookup = {
                "launchd": "launchd job",
                "screen": "screen",
                "systemd": "systemd unit",
                "tmux": "tmux",
            }[name]
            raise StopLookupError(f"the {lookup} lookup could not finish")

    def systemd_units(self, pattern):
        self._maybe_fail("systemd")
        return self.globs.get(pattern, ())

    def systemd_unit(self, name):
        self._maybe_fail("systemd")
        return self.units.get(name)

    def tmux(self, socket_kind, socket):
        self._maybe_fail("tmux")
        return self.tmux_state

    def screen(self):
        self._maybe_fail("screen")
        return self.screens

    def launchd_pid(self, target, verb):
        self._maybe_fail("launchd")
        return self.launchd.get((verb, target))


def proc(pid, ppid, started, name="", *, user="me"):
    return Process(pid, ppid, started, name=name, user=user)


def process_checker(*, root_env=None, cgroups=None, pty=()):
    processes = (
        proc(1, 0, 1, "init", user="root"),
        proc(10, 1, 2, "terminal"),
        proc(100, 10, 3, "claude"),
        proc(110, 100, 4, "moxi-turns-endpoint"),
        proc(120, 100, 5, "own-service"),
        proc(130, 120, 6, "own-pane"),
        proc(131, 130, 7, "own-pane-child"),
        proc(200, 1, 8, "foreign-service"),
        proc(210, 1, 9, "unreadable-service"),
        proc(300, 10, 10, "codex"),
        proc(305, 300, 11, "moxi-turns-endpoint"),
        proc(310, 300, 12, "other-pane"),
        proc(400, 1, 13, "tmux: server"),
    )
    envs = {
        100: root_env,
        120: {"CLAUDE_CODE_SESSION_ID": "s1", "CLAUDE_PID": "100"},
        130: {"CLAUDE_CODE_SESSION_ID": "s1", "CLAUDE_PID": "100"},
        131: {"CLAUDE_CODE_SESSION_ID": "s1", "CLAUDE_PID": "100"},
        200: {"PATH": "/bin"},
        210: None,
        300: {"CODEX_SESSION_ID": "s2"},
        305: {"CODEX_SESSION_ID": "s2"},
        310: {"CODEX_SESSION_ID": "s2"},
        400: {"PATH": "/bin"},
    }
    table = ProcessTable(processes, envs=envs, cgroups=cgroups, pty=pty)
    return ProcessChecker(
        view=table,
        sessions=(
            SessionProcess("claude", 100, 110, "s1"),
            SessionProcess("codex", 300, 305, "s2"),
        ),
        current_pid=110,
        session_id="s1",
        env={"CLAUDE_CODE_SESSION_ID": "s1", "CLAUDE_PID": "100"},
        system="linux",
        current_user="me",
        current_uid=1000,
    )


def actions(text):
    found = classify(text, system="linux")
    if found:
        assert re.search(KILL_MATCH, text, re.IGNORECASE), text
    return found


def check(text, manager, **process_values):
    [action] = actions(text)
    return StopChecker(process_checker(**process_values), view=manager).check(action)


def shell_call(command):
    return ToolCall(
        "claude", "s1", None, "Bash", input={"command": command},
        env={"CLAUDE_CODE_SESSION_ID": "s1", "CLAUDE_PID": "100"},
    )


@pytest.mark.parametrize("verb", [
    "stop",
    "restart",
    "try-restart",
    "reload-or-restart",
    "try-reload-or-restart",
    "kill",
])
def test_systemd_stop_verbs_are_classified(verb):
    assert actions(f"systemctl --user {verb} worker.service") == (
        KillAction("systemctl", (KillTarget("stop-systemd", "worker.service", (verb,)),)),
    )


@pytest.mark.parametrize("verb", ["disable", "mask"])
def test_systemd_disable_and_mask_only_stop_with_now(verb):
    assert actions(f"systemctl --user --now {verb} worker.service") == (
        KillAction("systemctl", (KillTarget("stop-systemd", "worker.service", (verb,)),)),
    )
    assert actions(f"systemctl --user {verb} worker.service") == ()


def test_systemd_options_targets_and_dynamic_targets_are_read():
    assert actions(
        "systemctl --user restart --no-block --job-mode=replace a.service b.service"
    )[0].targets == (
        KillTarget("stop-systemd", "a.service", ("restart",)),
        KillTarget("stop-systemd", "b.service", ("restart",)),
    )
    assert actions('systemctl --user restart "$unit"') == (
        KillAction("systemctl", refusal=RUNTIME_STOP),
    )
    assert actions("systemctl --user status worker.service") == ()


@pytest.mark.parametrize("text, verb, target, all_text", [
    ("tmux kill-session -t work", "kill-session", "work", "one"),
    ("tmux kill-window -a -t work:1", "kill-window", "work:1", "all"),
    ("tmux kill-pane", "kill-pane", "", "one"),
    ("tmux respawn-pane -k -t %1", "respawn-pane", "%1", "one"),
    ("tmux respawn-window -k -t @1", "respawn-window", "@1", "one"),
    ("tmux -L guard kill-server", "kill-server", "", "one"),
])
def test_tmux_stop_forms_are_classified(text, verb, target, all_text):
    [action] = actions(text)
    assert action.targets[0] == KillTarget(
        "stop-tmux", target,
        (verb, "-L" if "-L" in text else "", "guard" if "-L" in text else "", all_text),
    )


def test_tmux_non_stops_and_dynamic_targets_are_not_resolved():
    assert actions("tmux respawn-pane -t %1") == ()
    assert actions("tmux list-panes") == ()
    assert actions('tmux kill-pane -t "$pane"') == (
        KillAction("tmux", refusal=RUNTIME_STOP),
    )


def test_screen_and_launchd_stop_forms_are_classified():
    assert actions("screen -S work -X quit") == (
        KillAction("screen", (KillTarget("stop-screen", "work", ("quit",)),)),
    )
    assert actions("screen -X kill") == (
        KillAction("screen", (KillTarget("stop-screen", "", ("kill",)),)),
    )
    assert actions("launchctl kickstart -k gui/501/com.example.worker") == (
        KillAction("launchctl", (KillTarget(
            "stop-launchd", "gui/501/com.example.worker", ("kickstart",),
        ),)),
    )
    assert actions("launchctl unload ~/Library/LaunchAgents/com.example.worker.plist") == (
        KillAction("launchctl", (KillTarget(
            "stop-launchd", "~/Library/LaunchAgents/com.example.worker.plist", ("unload",),
        ),)),
    )


@pytest.mark.parametrize("text, verb, target", [
    ("launchctl kill SIGTERM gui/501/com.example.worker", "kill",
     "gui/501/com.example.worker"),
    ("launchctl stop com.example.worker", "stop", "com.example.worker"),
    ("launchctl bootout gui/501/com.example.worker", "bootout",
     "gui/501/com.example.worker"),
    ("launchctl kickstart -k gui/501/com.example.worker", "kickstart",
     "gui/501/com.example.worker"),
    ("launchctl remove com.example.worker", "remove", "com.example.worker"),
    ("launchctl unload com.example.worker.plist", "unload", "com.example.worker.plist"),
])
def test_each_launchd_stop_verb_is_classified(text, verb, target):
    assert actions(text) == (
        KillAction("launchctl", (KillTarget("stop-launchd", target, (verb,)),)),
    )


def test_launchd_kickstart_without_k_does_not_stop_a_job():
    assert actions("launchctl kickstart gui/501/com.example.worker") == ()


def test_dynamic_screen_and_launchd_targets_are_refused():
    assert actions('screen -S "$slot" -X quit') == (
        KillAction("screen", refusal=RUNTIME_STOP),
    )
    assert actions("launchctl stop $label") == (
        KillAction("launchctl", refusal=RUNTIME_STOP),
    )


def test_systemd_own_foreign_and_unreadable_processes_pass_for_a_stop():
    groups = {120: "/own", 200: "/foreign", 210: "/unknown"}
    units = {
        "own.service": UnitInfo("own.service", "/own"),
        "foreign.service": UnitInfo("foreign.service", "/foreign"),
        "unknown.service": UnitInfo("unknown.service", "/unknown"),
    }
    manager = ManagerTable(units=units)
    for name in units:
        decision = check(
            f"systemctl --user stop {name}", manager, cgroups=groups,
        )
        assert not decision.refused


def test_systemd_graphical_unit_and_foreign_moxi_scope_are_refused():
    groups = {200: "/foreign"}
    manager = ManagerTable(units={
        "desktop.service": UnitInfo("desktop.service", graphical=True),
        "moxi-other.scope": UnitInfo("moxi-other.scope", "/foreign"),
    })
    assert check("systemctl --user stop desktop.service", manager).refusal \
        == REACHES_PROTECTED
    assert check(
        "systemctl --user stop moxi-other.scope", manager, cgroups=groups,
    ).refusal == REACHES_PROTECTED


def test_systemd_own_moxi_scope_passes():
    manager = ManagerTable(units={
        "moxi-own.scope": UnitInfo("moxi-own.scope", "/own"),
    })
    decision = check(
        "systemctl --user stop moxi-own.scope", manager, cgroups={120: "/own"},
    )
    assert not decision.refused


def test_systemd_stop_follows_the_unit_closure_but_kill_does_not():
    manager = ManagerTable(units={
        "dbus.socket": UnitInfo("dbus.socket", stops_with=("plasma.service",)),
        "plasma.service": UnitInfo("plasma.service", graphical=True),
    })
    assert check("systemctl --user stop dbus.socket", manager).refused
    assert not check("systemctl --user kill dbus.socket", manager).refused


def test_systemd_globs_expand_and_missing_units_pass():
    manager = ManagerTable(
        globs={"worker@*.service": ("worker@1.service", "worker@2.service")},
        units={"worker@1.service": UnitInfo("worker@1.service", graphical=True)},
    )
    assert check("systemctl --user stop 'worker@*.service'", manager).refused
    assert not check("systemctl --user stop missing.service", manager).refused


def tmux_state():
    return TmuxState(400, (
        TmuxPane("$1", "own", "@1", "0", "shell", "%1", 130, 10, 10, active=True),
        TmuxPane("$1", "own", "@1", "0", "shell", "%2", 131, 10, 10),
        TmuxPane("$2", "other", "@2", "0", "shell", "%3", 300, 20, 20, active=True),
    ))


def test_tmux_own_target_passes_and_another_harness_target_refuses():
    manager = ManagerTable(tmux=tmux_state())
    assert not check("tmux kill-pane -t %1", manager).refused
    assert check("tmux kill-pane -t %3", manager).refused


def test_tmux_server_is_checked_when_the_stop_ends_it():
    state = TmuxState(400, (
        TmuxPane("$1", "own", "@1", "0", "shell", "%1", 130, active=True),
    ))
    manager = ManagerTable(tmux=state)
    decision = check("tmux -L guard kill-pane -t %1", manager, pty=(400,))
    assert decision.refused
    assert {proc.pid for proc in decision.processes} == {130, 131, 400}


def test_named_tmux_kill_server_checks_panes_and_server():
    decision = check(
        "tmux -S /run/user/1000/guard kill-server",
        ManagerTable(tmux=tmux_state()),
        pty=(400,),
    )
    assert decision.refused
    assert 400 in {proc.pid for proc in decision.processes}


def test_tmux_all_others_uses_the_selected_scope():
    manager = ManagerTable(tmux=tmux_state())
    assert check("tmux kill-session -a -t own", manager).refused
    assert not check("tmux kill-pane -a -t %2", manager).refused


@pytest.mark.parametrize("root_env, expected", [
    ({"TMUX_PANE": "%1"}, False),
    ({"TMUX": "/sock,400,$2"}, True),
    ({"TMUX": "/sock,400,2"}, True),
    ({}, True),
])
def test_tmux_default_target_uses_pane_then_session_then_most_recent(root_env, expected):
    decision = check("tmux kill-pane", ManagerTable(tmux=tmux_state()), root_env=root_env)
    assert decision.refused is expected


def test_unresolvable_tmux_default_refuses_but_literal_missing_target_passes():
    manager = ManagerTable(tmux=tmux_state())
    assert check("tmux kill-pane", manager, root_env={"TMUX_PANE": "%99"}).refused
    assert not check("tmux kill-pane -t %99", manager).refused


def test_screen_explicit_and_default_targets_follow_screen_selection():
    manager = ManagerTable(screens=(
        ScreenSession("111.own", 130),
        ScreenSession("222.other", 300),
    ))
    assert not check("screen -S own -X quit", manager).refused
    assert check("screen -S other -X kill", manager).refused
    assert check("screen -X quit", manager, root_env={"STY": "222.other"}).refused
    assert not check("screen -X quit", manager).refused


def test_screen_only_session_is_the_default_and_bad_sty_refuses():
    manager = ManagerTable(screens=(ScreenSession("111.own", 130),))
    assert not check("screen -X quit", manager).refused
    assert check("screen -X quit", manager, root_env={"STY": "missing"}).refused


def test_launchd_checks_the_job_tree_and_idle_or_foreign_jobs_pass():
    manager = ManagerTable(launchd={
        ("stop", "own"): 120,
        ("stop", "other"): 300,
        ("stop", "foreign"): 200,
        ("stop", "idle"): None,
    })
    assert not check("launchctl stop own", manager).refused
    assert check("launchctl stop other", manager).refused
    assert not check("launchctl stop foreign", manager).refused
    assert not check("launchctl stop idle", manager).refused


@pytest.mark.parametrize("family, text", [
    ("systemd", "systemctl --user restart own.service"),
    ("tmux", "tmux kill-pane -t %1"),
    ("screen", "screen -S own -X quit"),
    ("launchd", "launchctl stop own"),
])
def test_lookup_errors_refuse_every_stop_family(family, text):
    decision = check(text, ManagerTable(fail=family))
    lookup = {
        "launchd": "launchd job",
        "screen": "screen",
        "systemd": "systemd unit",
        "tmux": "tmux",
    }[family]
    assert decision.refusal == f"{LOOKUP_FAILED}: the {lookup} lookup could not finish"


def test_stop_manager_lookups_use_the_measured_timeout(monkeypatch):
    seen = {}

    def timeout(*args, **kwargs):
        seen.update(kwargs)
        raise subprocess.TimeoutExpired(args[0], kwargs["timeout"])

    monkeypatch.setattr(subprocess, "run", timeout)
    with pytest.raises(StopLookupError, match="systemd unit lookup"):
        StopView()._run(("systemctl", "--user", "show", "worker.service"))
    assert seen["timeout"] == 1.5


def test_missing_manager_targets_pass():
    assert not check("tmux kill-pane -t %1", ManagerTable()).refused
    assert not check("screen -S absent -X quit", ManagerTable()).refused
    assert not check("launchctl stop absent", ManagerTable()).refused


def test_systemd_show_parser_keeps_every_stop_relation_and_graphical_binding(monkeypatch):
    output = "\n".join((
        "Id=dbus.socket",
        "ControlGroup=/user.slice/dbus.socket",
        "BoundBy=graphical-session.target bound.service",
        "ConsistsOf=child.service",
        "PropagatesStopTo=propagated.service",
        "RequiredBy=required.service",
        "RequisiteOf=requisite.service",
        "PartOf=graphical-session.target",
    ))
    ran = subprocess.CompletedProcess(("systemctl",), 0, output, "")
    view = StopView()
    monkeypatch.setattr(view, "_run", lambda argv: ran)
    unit = view.systemd_unit("dbus.socket")
    assert unit == UnitInfo(
        "dbus.socket",
        "/user.slice/dbus.socket",
        (
            "graphical-session.target",
            "bound.service",
            "child.service",
            "propagated.service",
            "required.service",
            "requisite.service",
        ),
        graphical=True,
    )


def test_the_composed_guard_allows_an_own_stop_and_names_a_protected_one():
    processes = process_checker(cgroups={120: "/own", 300: "/other"})
    manager = ManagerTable(units={
        "own.service": UnitInfo("own.service", "/own"),
        "other.service": UnitInfo("other.service", "/other"),
    })
    stops = StopChecker(processes, view=manager)
    assert decide(
        shell_call("systemctl --user stop own.service"), processes=processes,
        stops=stops, system="linux",
    ) is None
    refused = decide(
        shell_call("systemctl --user stop other.service"), processes=processes,
        stops=stops, system="linux",
    )
    assert "would stop unit other.service, which reaches another agent's session" in refused
    assert "Stop only your own units and slots" in refused


def test_the_composed_guard_names_a_failed_and_a_runtime_stop_lookup():
    processes = process_checker()
    failed = decide(
        shell_call("systemctl --user stop own.service"), processes=processes,
        stops=StopChecker(processes, view=ManagerTable(fail="systemd")), system="linux",
    )
    assert "the systemd unit lookup could not finish" in failed
    assert "Try it again; if it is refused again" in failed
    runtime = decide(shell_call('tmux kill-pane -t "$pane"'), system="linux")
    assert "a stop target fed at run time, which can't be checked" in runtime
    assert "Name the unit, session or job by itself" in runtime
