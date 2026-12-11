"""Antigravity's bare catalog, which every launcher path and agent may start, and its
plain-composer refusals."""

from __future__ import annotations

import importlib
from collections.abc import Sequence
from pathlib import Path

import pytest

from moxi_launcher import catalog, compose, presets, store
from moxi_launcher.compose import Context
from moxi_launcher.presets import Request

from test_presets import NONE, write


@pytest.fixture
def work(tmp_path) -> Path:
    path = tmp_path / "work"
    path.mkdir()
    return path


def resolve(text: str = "", **request):
    found = presets.read(write(text))
    request.setdefault("cwd", "/work")
    return presets.resolve(Request(**request), presets=found, available=NONE)


def composed(work: Path, text: str = "", brief: str | None = None, *,
             off_posture: bool = False, extra: Sequence[str] = (), **typed):
    resolved = resolve(text, typed={"harness": "antigravity", **typed}, cwd=str(work),
                       off_posture=off_posture, extra=extra)
    ctx = Context(request_id="r1", actor="ann", runs_dir="/state/runs", brief=brief,
                  mode=resolved.mode, chosen=frozenset(resolved.chosen))
    return compose.compose(resolved.values, ctx)


def test_antigravity_is_a_plain_harness_anyone_may_start_in_the_three_lists():
    assert catalog.HARNESSES == store.HARNESSES
    assert catalog.HARNESSES == tuple(catalog.launcher()["harness"].values)
    assert "antigravity" in catalog.HARNESSES
    cat = catalog.load("antigravity")
    assert catalog.plain("antigravity") and cat.command == "agy"
    assert not hasattr(cat, "launched_by") and cat.links == ("slots",)
    assert not cat.passthrough and cat.reads == ("~/.agents", "~/.gemini", ".agents")
    assert list(cat.modes) == ["interactive"]
    mode = cat.modes["interactive"]
    assert mode.args == () and mode.targets == ("terminal", "slot")
    assert mode.prompt is None
    assert [help_.name for help_ in cat.helps] == ["agy"]


@pytest.mark.parametrize("target", ["terminal", "slot"])
def test_a_launch_runs_bare_agy_with_only_set_rows_in_file_order(work, target):
    other = work / "other"
    other.mkdir()
    got = composed(work, target=target, off_posture=True, model="gemini-3-pro",
                   effort="high", mode="plan", terminal_sandbox=True,
                   skip_permissions=True, add_dir=[str(work), str(other)])
    assert got.mode == "interactive" and got.target == target
    assert got.prompt is None and got.brief_file is None
    assert list(got.argv) == [
        "agy", "--model", "gemini-3-pro", "--effort", "high", "--mode", "plan",
        "--sandbox", "--dangerously-skip-permissions", "--add-dir", str(work),
        "--add-dir", str(other),
    ]
    assert not any(row.danger for row in catalog.load("antigravity"))


def test_an_unset_launch_runs_agy_alone(work):
    got = composed(work, target="terminal")
    assert list(got.argv) == ["agy"]
    assert got.prompt is None and got.brief_file is None


@pytest.mark.parametrize(("kind", "code"), [
    ("brief", "no-first-turn"),
    ("handoff", "no-first-turn"),
    ("instructions", "not-carried"),
])
def test_a_launch_refuses_a_first_turn_or_standing_instructions(work, kind, code):
    brief = "do it" if kind == "brief" else None
    typed = {"instructions": "stay quiet"} if kind == "instructions" else {}
    if kind == "handoff":
        handoff = work / "handoff.md"
        handoff.write_text("continue")
        typed["handoff"] = str(handoff)
    with pytest.raises(catalog.Refused) as caught:
        composed(work, brief=brief, target="terminal", **typed)
    assert caught.value.code == code


@pytest.mark.parametrize("extra", [
    ["--prompt", "do it"], ["--settings", "settings.json"], ["--new-flag"],
])
def test_every_extra_flag_is_refused_no_passthrough(work, extra):
    with pytest.raises(catalog.NoPassthrough) as caught:
        composed(work, target="terminal", extra=extra)
    assert caught.value.code == "no-passthrough" and caught.value.exit_code == 3


@pytest.mark.parametrize(("row", "value"), [
    ("mode", "plan"), ("terminal_sandbox", True), ("skip_permissions", True),
])
def test_a_posture_row_off_its_default_needs_off_posture(work, row, value):
    with pytest.raises(presets.OffPosture):
        composed(work, target="terminal", **{row: value})
    composed(work, target="terminal", off_posture=True, **{row: value})


@pytest.mark.parametrize("harness,tool", [
    ("claude", "Bash"), ("claude", "PowerShell"), ("codex", "Bash"), ("opencode", "bash"),
])
@pytest.mark.parametrize("command", [
    "agy", "agy -p 'review the diff'", "tmux new-window agy", "open -a Antigravity",
    "moxi launcher run --harness antigravity --target slot --declaration d1",
])
def test_an_agent_s_call_that_starts_agy_passes_every_launcher_guard(harness, tool,
                                                                     command):
    from moxi_launcher.guards import GUARDS

    turns_guards = importlib.import_module("moxi_turns.guards")
    run = importlib.import_module("moxi_turns.guards.run")
    ids = [f"launcher.{guard.name}" for guard in GUARDS]
    loaded = turns_guards.load(on=ids, sessions=lambda target: (False, None))
    runner = run.GuardRunner(harness, settings=lambda: ([], 3000), load=lambda on: loaded,
                             record=lambda *args: None, clear=lambda key: None)
    try:
        runner.reload()
        made = turns_guards.ToolCall(harness=harness, session_id="s", agent_id=None,
                                     tool=tool, input={"command": command}, env={})
        assert runner.ask(made, ids).deny is None
    finally:
        runner.close()
    assert {guard.name for guard in GUARDS} == {"declare", "queue-foreground",
                                                "scope-leave", "wake"}
