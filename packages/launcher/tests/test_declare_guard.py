"""The declare guard: which launches it refuses and how it says so, what it lets through,
its declaration and switch, and comms absent read as the launch's own identity check
reads it."""

from __future__ import annotations

import importlib
import re
from types import SimpleNamespace

import pytest
from moxi import modules
from moxi.paths import Layout

from moxi_launcher import declare_guard, identity

#: turns is optional: its names are read through the core's module loader.
ToolCall = modules.load("turns").api.ToolCall

LINUX, WINDOWS = "linux", "win32"
PS = "PowerShell"
#: A comms that can be asked about a name.
COMMS = SimpleNamespace(identity_state=lambda name, scope=None: None)


def call(command: str, *, tool: str = "Bash", harness: str = "claude") -> ToolCall:
    return ToolCall(harness, "mine-0001", None, tool, input={"command": command}, env={})


def decided(command: str, *, comms=COMMS, system: str = LINUX, **kw) -> str | None:
    return declare_guard.decide(call(command, **kw), comms=comms, system=system)


# -- what it refuses ---------------------------------------------------------------------

@pytest.mark.parametrize("command", [
    "moxi launcher run --seat planner",
    "moxi launcher run",
    "/home/you/.local/bin/moxi launcher run --identity ops-helper",
    "launcher run --seat planner",
    "MOXI_LAUNCHER_X=1 moxi launcher run --seat planner",
    "cd ~/work && moxi launcher run --seat planner",
    "env FOO=1 moxi launcher run --seat planner",
    "moxi launcher run --seat planner -- --declaration abc",
    "echo $(moxi launcher run --seat planner)",
    "bash -c 'moxi launcher run --seat planner'",
    "moxi launcher run --declaration",
    "moxi launcher run --declaration=",
    "moxi launcher queue add --brief-file b.md",
    "launcher queue add --brief-file b.md",
    "moxi launcher queue add --brief-file b.md -- --command",
    "moxi launcher run --command --seat planner",
    "moxi launcher run --machine box-a --harness codex --target headless --brief x",
])
def test_a_launch_with_no_declaration_is_refused(command):
    assert decided(command) == declare_guard.REFUSAL


def test_the_refusal_names_the_step_and_the_flag():
    reason = decided("moxi launcher run --seat planner")
    assert "moxi launcher declare NAME --owner OWNER --kind lead|one-off" in reason
    assert "--declaration ID" in reason
    assert reason.startswith("This launch has no --declaration, so it did not run.")


@pytest.mark.parametrize("command", [
    "moxi launcher run --seat planner",
    "moxi.exe launcher run --seat planner",
    "& moxi launcher run --seat planner",
    "launcher.cmd run --seat planner",
    r"C:\Users\you\.local\bin\Moxi.EXE launcher run",
])
def test_a_powershell_command_is_read_and_refused(command):
    assert decided(command, tool=PS) == declare_guard.REFUSAL


def test_codex_bash_on_windows_is_read_as_powershell():
    assert decided("& moxi launcher run", harness="codex", system=WINDOWS) \
        == declare_guard.REFUSAL
    assert decided("moxi launcher run", harness="codex") == declare_guard.REFUSAL


# -- what it lets through ----------------------------------------------------------------

@pytest.mark.parametrize("command", [
    "moxi launcher run --seat planner --declaration 4be1a07c93d2",
    "moxi launcher run --declaration=4be1a07c93d2 --seat planner",
    "launcher run --declaration 4be1a07c93d2",
    "moxi launcher run --machine box-a --declaration 4be1a07c93d2 --target headless",
    "moxi launcher run --help",
    "moxi launcher run --seat planner -h",
    "moxi launcher relaunch planner --handoff h.md",
    "moxi launcher resume 5f0c3a1e --plain",
    "moxi launcher fork 5f0c3a1e",
    "moxi launcher restore",
    "moxi launcher unpark 3",
    "moxi launcher declare ops-helper --owner none --kind one-off",
    "moxi launcher preview --seat planner",
    "grep -rn 'moxi launcher run' docs",
    "echo moxi launcher run",
    "cat launcher/README.md",
])
def test_a_declared_launch_and_every_other_call_pass(command):
    assert decided(command) is None


@pytest.mark.parametrize("command", [
    "moxi launcher queue add --command -- make docs",
    "moxi launcher queue add --id build-docs --notify ops-lead --command -- make docs",
    "launcher queue add --command -- moxi launcher run --seat planner",
    "moxi launcher queue add --command -- ./build.sh && echo queued",
])
def test_a_command_job_needs_no_declaration(command):
    assert decided(command) is None
    assert decided(command, tool=PS) is None


@pytest.mark.parametrize("tool, harness", [("Read", "claude"), ("Bash", "opencode"),
                                           ("apply_patch", "codex")])
def test_other_tools_are_not_judged(tool, harness):
    assert decided("moxi launcher run", tool=tool, harness=harness) is None


def test_comms_is_read_only_for_a_call_it_would_refuse(monkeypatch):
    from moxi_launcher import presets

    asked = []
    monkeypatch.setattr(presets, "comms_api", lambda: asked.append(1) or COMMS)
    assert declare_guard.decide(call("moxi launcher run --declaration x")) is None
    assert asked == []
    assert declare_guard.decide(call("moxi launcher run")) == declare_guard.REFUSAL
    assert asked == [1]


@pytest.mark.parametrize("api", [None, SimpleNamespace()],
                         ids=["comms-absent", "comms-without-identity-state"])
def test_comms_that_cant_be_asked_passes_the_launch_and_its_identity_check(api):
    """One reading of comms absent: a launch's identity check asks nothing of a comms it
    can't ask, and the guard lets every launch through there."""
    assert not identity.asks(api)
    assert identity.check("ops-helper", None, api) is None
    assert decided("moxi launcher run --seat planner", comms=api) is None


def test_the_pre_filter_passes_every_launch_form():
    for command in ("moxi launcher run", "LAUNCHER run", "Moxi.exe Launcher run"):
        assert re.search(declare_guard.MATCH["command"], command, re.IGNORECASE)


# -- the declaration and the switch ------------------------------------------------------

def test_the_guard_is_declared_as_turns_reads_it():
    from moxi_launcher.guards import GUARDS

    (g,) = [g for g in GUARDS if g.name == "declare"]
    assert (g.who, g.judge, g.sessions, g.on_error, g.switch) == (
        "any", "moxi_launcher.declare_guard:judge", None, "allow", "declare_guard.enabled")
    assert g.calls == {"claude": ("Bash", "PowerShell"), "codex": ("Bash",)}
    assert (g.match_flags, g.deadline_ms) == ("i", 2000)
    assert g.problems() == []


def load_guards():
    guards = importlib.import_module("moxi_turns.guards")
    return guards.load(on=[], sessions=lambda target: (False, None))


def test_it_ships_off():
    got = load_guards()
    assert got.get("launcher.declare") is None
    assert "launcher.declare" in {f.id for f in got.off}
    assert not [p for p in got.problems if p.id.startswith("launcher")]


def test_the_setting_turns_it_on_through_its_switch():
    path = Layout("launcher").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("[declare_guard]\nenabled = true\n", encoding="utf-8")
    got = load_guards()
    on = got.get("launcher.declare")
    assert on is not None and on.by == ("switch",)
    assert not [p for p in got.problems if p.id.startswith("launcher")]


def test_turns_refuses_the_call_through_the_judge(monkeypatch):
    from moxi_launcher import presets

    monkeypatch.setattr(presets, "comms_api", lambda: COMMS)
    guards = importlib.import_module("moxi_turns.guards")
    loaded = guards.load(on=["launcher.declare"], sessions=lambda target: (False, None))
    run = importlib.import_module("moxi_turns.guards.run")
    runner = run.GuardRunner("claude", settings=lambda: ([], 3000), load=lambda on: loaded,
                             record=lambda *a: None, clear=lambda key: None)
    try:
        runner.reload()
        answer = runner.ask(call("moxi launcher run --seat planner"), ["launcher.declare"])
        assert answer.deny is not None and "moxi launcher declare" in str(answer.deny)
        assert runner.ask(call("moxi launcher run --declaration x"),
                          ["launcher.declare"]).deny is None
    finally:
        runner.close()
