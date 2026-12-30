"""The background-shell reminder through turns' guard and listener registrations."""

from __future__ import annotations

import os
import sys
from dataclasses import replace
from importlib import import_module
from types import SimpleNamespace

import pytest

from moxi import cli, modules
from moxi.paths import Layout

from moxi_services import background_shell

turns = modules.load("turns", interface=15).api
guard_runner = import_module("moxi_turns.guards.run")
listeners = import_module("moxi_turns.listeners")
GUARD = "services.background-shell"
LINE = (
    "If this should keep running after your session ends, register it: "
    "moxi services add NAME{project} -- <command>. "
    "The person approves it before it is turned on."
)


@pytest.fixture
def background_call():
    return turns.ToolCall(harness="claude", session_id="session-1", agent_id=None,
                          tool="Bash", env=dict(os.environ),
                          input={"command": "echo hello", "run_in_background": True})


@pytest.fixture
def after_tool():
    rows = {key: row for key, row in listeners.after_rows(listeners.load(order=())).items()
            if row.module == "services"}
    after_tool = listeners.AfterTool(rows, wait_s=2)
    try:
        yield after_tool
    finally:
        after_tool.close()


def completion(call):
    return turns.SessionEvent(event="after-tool", harness=call.harness, env=call.env,
                              session_id=call.session_id, agent_id=call.agent_id,
                              tool=call.tool, tool_input=call.input, point="after")


@pytest.mark.parametrize("tool", ["Bash", "PowerShell"])
def test_claude_allows_the_call_and_reports_once_by_default(background_call, after_tool, tool):
    runner = guard_runner.GuardRunner("claude", warms=False)
    try:
        runner.reload()
        call = replace(background_call, tool=tool)
        decision = guard_runner.decide(runner.entries, tool, call.agent_id, call.input)
        assert decision.deny is None and GUARD in decision.ask
        first = runner.ask(call, decision.ask)
        assert first.deny is None
        assert first.lines == (LINE.format(project=""),)
        in_flight = runner.ask(call, decision.ask)
        assert in_flight.deny is None and in_flight.lines == first.lines
        after_tool.ask(completion(call))
        again = runner.ask(call, decision.ask)
        assert again.deny is None and again.lines == ()
    finally:
        runner.close()


def test_a_refused_background_call_leaves_the_reminder_for_the_next_call(
    background_call, after_tool,
):
    runner = guard_runner.GuardRunner(
        "claude", settings=lambda: (["services.schedule"], 2000), warms=False,
    )
    try:
        runner.reload()
        refused = replace(background_call, input={
            "command": "systemctl --user enable --now nightly.timer",
            "run_in_background": True,
        })
        decision = guard_runner.decide(runner.entries, refused.tool, None, refused.input)
        assert {"services.schedule", GUARD} <= set(decision.ask)
        assert runner.ask(refused, decision.ask).deny is not None

        decision = guard_runner.decide(
            runner.entries, background_call.tool, None, background_call.input,
        )
        answer = runner.ask(background_call, decision.ask)
        assert answer.deny is None
        assert answer.lines == (LINE.format(project=""),)
        after_tool.ask(completion(background_call))
        assert runner.ask(background_call, decision.ask).lines == ()
    finally:
        runner.close()


def test_foreground_calls_and_other_tools_do_not_use_the_reminder(background_call, after_tool):
    for value in (None, False, " FALSE ", 1, "yes"):
        call = replace(background_call, input={"command": "echo hello &",
                                               "run_in_background": value})
        assert background_shell.judge(call) is None
        after_tool.ask(completion(call))
    assert background_shell.judge(replace(background_call, tool="Monitor")) is None
    assert background_shell.judge(replace(background_call, session_id=None)) is None
    call = replace(background_call, input={"run_in_background": " TrUe "})
    assert background_shell.judge(call).line == LINE.format(project="")


def test_a_plain_after_tool_event_does_not_load_background_shell(background_call, monkeypatch):
    [row] = [row for row in listeners.load(order=()).listeners
             if row.module == "services" and "after-tool" in row.events]
    monkeypatch.setitem(sys.modules, background_shell.__name__, None)
    foreground = replace(background_call, input={"command": "echo hello"})
    assert row.function()(completion(foreground)) is None
    codex = replace(background_call, harness="codex")
    assert row.function()(completion(codex)) is None


def test_the_row_is_not_carried_and_an_older_turns_loads_the_other_three(monkeypatch):
    import importlib

    from moxi_services import guards as services_guards

    rows = {g.name: g for g in services_guards.GUARDS}
    assert rows["background-shell"].cloud_carried is False
    assert all(g.cloud_carried for name, g in rows.items() if name != "background-shell")

    load = modules.load

    def older_turns(name, *, interface=None):
        if name == "turns" and interface == 19:
            return SimpleNamespace(ok=False, api=None)
        return load(name, interface=interface)

    monkeypatch.setattr(modules, "load", older_turns)
    try:
        reloaded = importlib.reload(services_guards)
        assert [g.name for g in reloaded.GUARDS] == [
            "schedule", "schedule-scripts", "prompt-approval"]
    finally:
        monkeypatch.undo()
        importlib.reload(services_guards)


def test_codex_has_no_guard_entry(background_call):
    runner = guard_runner.GuardRunner("codex", warms=False)
    try:
        runner.reload()
        assert GUARD not in {entry.id for entry in runner.entries}
        assert background_shell.judge(replace(background_call, harness="codex")) is None
    finally:
        runner.close()


def test_services_off_silences_the_reminder_without_marking_a_session(
    background_call, after_tool,
):
    call = replace(background_call, env={**background_call.env,
                                         turns.START_TEXT_OFF_ENV: '["services"]'})
    assert background_shell.judge(call) is None
    after_tool.ask(completion(call))
    assert background_shell.judge(background_call).line == LINE.format(project="")


def test_a_subagent_shares_its_sessions_mark(background_call, after_tool):
    child_call = replace(background_call, agent_id="subagent")
    assert background_shell.judge(child_call).line
    after_tool.ask(completion(child_call))
    assert background_shell.judge(background_call) is None
    assert background_shell.judge(replace(background_call, session_id="another")).line


def test_a_deep_state_dir_keeps_the_marks_path_under_windows_limit(
    background_call, after_tool, tmp_path,
):
    # A state folder 200 characters deep, as under a long work folder on Windows,
    # where a path of 260 characters or more can't be written.
    layout = Layout("services")
    state_home = tmp_path / "deep"
    env = {**background_call.env, f"{layout.prefix}STATE_HOME": str(state_home)}
    # One more folder, its separator included, brings the state folder to 200.
    state_home = state_home / ("d" * (199 - len(str(layout.state_dir(env)))))
    env[f"{layout.prefix}STATE_HOME"] = str(state_home)
    state_dir = layout.state_dir(env)
    assert len(str(state_dir)) == 200
    call = replace(background_call, env=env)

    assert background_shell.judge(call).line == LINE.format(project="")
    after_tool.ask(completion(call))
    [mark] = (state_dir / background_shell.MARKS).iterdir()
    assert len(str(mark)) < 260
    assert background_shell.judge(call) is None


def test_the_listener_resets_the_mark_on_compaction_clear_and_end(background_call, after_tool):
    [(row, fn)] = [(row, row.function()) for row in listeners.load(order=()).listeners
                   if row.module == "services" and "ready" in row.events]
    assert row.events == {"ready", "gone"}
    event = turns.SessionEvent(event="ready", harness="claude",
                               env=dict(background_call.env),
                               session_id=background_call.session_id, source="resume")

    assert background_shell.judge(background_call).line
    after_tool.ask(completion(background_call))
    fn(event)
    assert background_shell.judge(background_call) is None
    for source in ("compact", "clear"):
        fn(replace(event, source=source))
        assert background_shell.judge(background_call).line
        after_tool.ask(completion(background_call))
        assert background_shell.judge(background_call) is None
    fn(replace(event, event="gone", source=None))
    assert background_shell.judge(background_call).line


def test_project_is_resolved_from_the_call_cwd(background_call, tmp_path, capsys):
    root = tmp_path / "project"
    cwd = root / "work"
    cwd.mkdir(parents=True)
    assert cli.main(["projects", "add", "portfolio", "--root", str(root)]) == 0, (
        capsys.readouterr())
    in_project = replace(background_call, cwd=str(cwd))
    assert background_shell.judge(in_project).line == LINE.format(project=" --project portfolio")
    outside = replace(background_call, session_id="outside", cwd=str(tmp_path))
    assert background_shell.judge(outside).line == LINE.format(project="")


def test_the_project_flag_is_omitted_without_the_projects_package(
    background_call, monkeypatch, tmp_path,
):
    load = modules.load

    def without_projects(name, *, interface=None):
        if name == "projects":
            return SimpleNamespace(ok=False, api=None)
        return load(name, interface=interface)

    monkeypatch.setattr(modules, "load", without_projects)
    call = replace(background_call, cwd=str(tmp_path))
    assert background_shell.judge(call).line == LINE.format(project="")
