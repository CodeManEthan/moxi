"""Antigravity's catalog, which every launcher path and agent may start, its first turn,
and its plain-composer refusals."""

from __future__ import annotations

import importlib
import json
from collections.abc import Sequence
from pathlib import Path

import pytest

from moxi_launcher import catalog, compose, presets, store
from moxi_launcher.compose import Context, common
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
    assert not cat.passthrough
    assert cat.trust == catalog.Trust(
        "--settings", "trustedWorkspaces",
        "~/.gemini/antigravity-cli/settings.json")
    assert list(cat.modes) == ["interactive"]
    mode = cat.modes["interactive"]
    assert mode.args == () and mode.targets == ("terminal", "slot")
    assert (mode.prompt, mode.prompt_flag) == ("flag", "--prompt-interactive")
    assert cat.checked == "1.5.28"
    assert [help_.name for help_ in cat.helps] == ["agy"]
    assert "--prompt-interactive" not in cat.helps[0].others
    assert "-i" in cat.helps[0].others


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


def trust_context(work: Path, *, brief: str | None = None,
                  user_settings=None) -> Context:
    record, forms = compose.folder_trust.settle(
        str(work), dict(HOME=str(work / "home"), USERPROFILE=str(work / "home")),
        catalog.load("antigravity").trust)
    return Context(request_id="r1", actor="ann", runs_dir=str(work / "runs"),
                   brief=brief, mode="interactive", plain_trust=record,
                   trusted_workspaces=forms, user_settings=user_settings)


@pytest.mark.parametrize("brief", [None, "do it"])
def test_a_slot_launch_puts_one_private_settings_word_after_its_first_turn(
        work, brief):
    resolved = resolve(typed={"harness": "antigravity", "target": "slot"},
                       cwd=str(work))
    got = compose.compose(resolved.values, trust_context(work, brief=brief))
    assert got.settings_file is not None
    settings_at = got.argv.index("--settings")
    assert got.argv.count("--settings") == 1
    assert got.argv[settings_at + 1] == got.settings_file.path
    if brief is None:
        assert settings_at == 1
    else:
        assert got.argv[1] == "--prompt-interactive" and settings_at == 3
    assert json.loads(got.settings_file.text)["trustedWorkspaces"] == [str(work)]
    assert got.values["trust"]["case"] == "no-entry"


def test_a_slot_launch_merges_the_settings_row_without_recording_the_merge(work):
    own = work / "own.json"
    own.write_text(json.dumps({"theme": "dark", "trustedWorkspaces": ["/kept"]}))
    before = own.read_bytes()
    resolved = resolve(typed={"harness": "antigravity", "target": "slot",
                              "settings": str(own)}, cwd=str(work), off_posture=True)
    user = common.read_settings(str(own), str(work))
    got = compose.compose(resolved.values, trust_context(work, user_settings=user))
    assert got.argv.count("--settings") == 1
    assert got.argv[got.argv.index("--settings") + 1] == got.settings_file.path
    assert json.loads(got.settings_file.text) == {
        "theme": "dark", "trustedWorkspaces": ["/kept", str(work)]}
    assert got.values["settings"] == str(own)
    assert own.read_bytes() == before


def test_a_non_list_trusted_workspaces_row_value_is_refused(work):
    resolved = resolve(typed={"harness": "antigravity", "target": "slot",
                              "settings": '{"trustedWorkspaces": {}}'},
                       cwd=str(work), off_posture=True)
    with pytest.raises(catalog.Refused) as caught:
        compose.compose(resolved.values, trust_context(
            work, user_settings={"trustedWorkspaces": {}}))
    assert caught.value.code == "trust-unsettled" and caught.value.row == "settings"


def test_context_settles_a_slot_and_reads_its_settings_row(work, monkeypatch):
    own = work / "own.json"
    own.write_text('{"theme": "dark"}')
    resolved = resolve(typed={"harness": "antigravity", "target": "slot",
                              "settings": str(own)}, cwd=str(work), off_posture=True)
    monkeypatch.setattr(compose.settings, "current",
                        lambda: {"compaction.enabled": True})
    context = compose.context(
        resolved.values, request_id="r1", by="ann", modules=frozenset(),
        env=dict(HOME=str(work / "home"), USERPROFILE=str(work / "home"),
                 MOXI_HOME=str(work / "moxi")))
    assert context.plain_trust is not None
    assert context.plain_trust.case == "no-entry"
    assert context.trusted_workspaces == (str(work),)
    assert context.user_settings == {"theme": "dark"}


def test_context_maps_an_unreadable_slot_settings_row_to_trust_unsettled(
        work, monkeypatch):
    resolved = resolve(typed={"harness": "antigravity", "target": "slot",
                              "settings": "{not json"}, cwd=str(work),
                       off_posture=True)
    monkeypatch.setattr(compose.settings, "current",
                        lambda: {"compaction.enabled": True})
    with pytest.raises(catalog.Refused) as caught:
        compose.context(
            resolved.values, request_id="r1", by="ann", modules=frozenset(),
            env=dict(HOME=str(work / "home"), USERPROFILE=str(work / "home"),
                     MOXI_HOME=str(work / "moxi")))
    assert caught.value.code == "trust-unsettled" and caught.value.row == "settings"
    assert caught.value.hint == "fix the value, or launch agy in a terminal"


def test_a_terminal_settings_row_stays_as_given_without_launcher_trust(work):
    settings = '{"trustedWorkspaces": ["/mine"]}'
    got = composed(work, target="terminal", off_posture=True, settings=settings)
    assert got.argv[-2:] == ("--settings", settings)
    assert got.settings_file is None and "trust" not in got.values


@pytest.mark.parametrize("target", ["terminal", "slot"])
def test_a_launch_takes_its_brief_as_the_prompt_interactive_value(work, target):
    got = composed(work, brief="do it", target=target)
    text = common.first_turn("ann", brief="do it")
    assert got.argv[:3] == ("agy", "--prompt-interactive", text)
    assert got.prompt == text and got.brief_file is None


@pytest.mark.parametrize("kind", ["brief", "handoff"])
def test_a_launch_takes_a_brief_or_handoff_as_its_first_turn(work, kind):
    brief = "do it" if kind == "brief" else None
    typed = {}
    if kind == "handoff":
        handoff = work / "handoff.md"
        handoff.write_text("continue")
        typed["handoff"] = str(handoff)
    got = composed(work, brief=brief, target="terminal", **typed)
    assert got.argv[:2] == ("agy", "--prompt-interactive")
    assert got.argv[2] == got.prompt and got.brief_file is None
    expected = "do it" if kind == "brief" else "Handoff from launcher"
    assert expected in got.prompt


def test_a_launch_refuses_standing_instructions(work):
    with pytest.raises(catalog.Refused) as caught:
        composed(work, target="terminal", instructions="stay quiet")
    assert caught.value.code == "not-carried"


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
