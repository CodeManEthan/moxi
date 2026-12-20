"""Grok's entry: its catalog file, read by the general composer; the one
`permission_mode` it shares with Claude; the flags that stand in for that row; and what
the doctor runs and says of it."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from moxi_launcher import catalog, compose, doctor, presets, store
from moxi_launcher.compose import acp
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
             off_posture: bool = False, **typed):
    resolved = resolve(text, typed={"harness": "grok", **typed}, cwd=str(work),
                       off_posture=off_posture)
    ctx = Context(request_id="r1", actor="ann", runs_dir="/state/runs", brief=brief,
                  mode=resolved.mode, chosen=frozenset(resolved.chosen))
    return compose.compose(resolved.values, ctx)


def test_grok_is_in_the_three_harness_lists():
    assert "grok" in catalog.HARNESSES and "grok" in store.HARNESSES
    assert "grok" in catalog.launcher()["harness"].values
    cat = catalog.load("grok")
    assert catalog.plain("grok") and cat.command == "grok"
    assert cat.links == ("slots", "projects") and cat.passthrough


def test_a_slot_launch_puts_the_first_turn_after_the_command(work):
    got = composed(work, brief="hi", target="slot", model="grok-4.7")
    text = common.first_turn("ann", brief="hi")
    assert list(got.argv) == ["grok", text, "--cwd", str(work), "-m", "grok-4.7",
                              "--permission-mode", "default"]
    assert got.mode == "interactive" and got.unset_env == ("GROK_SANDBOX",)


def test_a_headless_launch_reads_its_first_turn_from_the_brief_run_file(work):
    got = composed(work, brief="hi", target="headless", effort="high", subagents=False,
                   output_format="streaming-messages-json")
    path = str(Path("/state/runs") / "r1.brief.md")
    assert got.mode == "single"
    assert list(got.argv) == ["grok", "--prompt-file", path, "--cwd", str(work),
                              "--reasoning-effort", "high", "--permission-mode", "default",
                              "--no-subagents", "--output-format",
                              "streaming-messages-json"]


def test_each_first_turn_form_is_prepared_before_handover(work):
    named = work / "notes.md"
    named.write_text("private")
    brief = f"read @{named}"

    terminal = composed(work, brief=brief, target="terminal")
    assert terminal.brief == brief
    assert terminal.prompt.endswith(f"read `@{named}`")

    headless = composed(work, brief=brief, target="headless")
    assert headless.brief == brief
    assert headless.brief_file.text.endswith(f"read `@{named}`")

    values = {"harness": "grok", "cwd": str(work), "target": "acp"}
    first = acp.compose(
        values,
        Context(request_id="r1", actor="ann", acp_host="moxi-turns-acp-host",
                brief=brief, runs_dir="/state/runs"),
    ).first
    assert first.endswith(f"read `@{named}`")


def test_subagents_on_composes_nothing_and_off_composes_no_subagents(work):
    row = catalog.load("grok")["subagents"]
    assert row.default is True and catalog.unset(row) is True
    assert [row.sets(value) for value in (False, True, None)] == [True, False, False]
    for typed in ({}, {"subagents": True}):
        assert "--no-subagents" not in composed(work, target="terminal", **typed).argv
    assert composed(work, target="terminal", subagents=False).argv[-1] == "--no-subagents"


@pytest.mark.parametrize("argv, value", [
    (["--no-subagents"], False), (["--subagents"], True), ([], None)])
def test_the_launcher_parses_subagents_both_ways(argv, value):
    parsed = catalog.parse(argv, "grok")
    assert parsed.values.get("subagents") is value and parsed.extra == ()


def test_max_turns_zero_composes_no_flag(work):
    assert "--max-turns" not in composed(work, target="terminal").argv
    assert "--max-turns" not in composed(work, target="terminal", max_turns=0).argv
    assert composed(work, target="terminal", max_turns=3).argv[-2:] == ("--max-turns", "3")


def test_output_format_is_not_taken_in_a_terminal(work):
    with pytest.raises(catalog.NotTaken):
        composed(work, target="terminal", output_format="json")


@pytest.mark.parametrize("flag", ["--always-approve", "--yolo", "--allow",
                                  "--allowedTools", "--allowed-tools"])
def test_a_passed_on_flag_that_approves_tools_is_refused(flag):
    with pytest.raises(catalog.PostureFlag) as caught:
        catalog.refuse_passthrough("grok", [flag, "Bash"])
    assert caught.value.row == "permission_mode"


def test_grok_resume_flags_pass_on():
    catalog.refuse_passthrough("grok", ["--resume=abc", "--continue"])


# -- one permission_mode for Claude and Grok -------------------------------------------


BYPASS = '[defaults]\npermission_mode = "bypassPermissions"\n'


def test_a_bypass_default_composes_into_a_grok_launch(work):
    got = composed(work, BYPASS, target="terminal")
    assert got.argv[-2:] == ("--permission-mode", "bypassPermissions")


def test_grok_own_default_mode_under_that_default_needs_off_posture(work):
    with pytest.raises(presets.OffPosture):
        composed(work, BYPASS, target="terminal", permission_mode="default")
    got = composed(work, BYPASS, target="terminal", permission_mode="default",
                   off_posture=True)
    assert got.argv[-2:] == ("--permission-mode", "default")


def test_a_manual_default_refuses_claude_and_grok_launches_alike():
    # A [defaults] value one harness's row refuses is an error in [defaults], which
    # refuses every launch until it is fixed; manual is Claude's alone.
    text = '[defaults]\npermission_mode = "manual"\n'
    assert any(p.key == "permission_mode" and p.level == presets.ERROR
               for p in presets.check(write(text), available=NONE))
    for harness in ("claude", "grok"):
        with pytest.raises(presets.BadPreset):
            resolve(text, typed={"harness": harness})
    # A typed manual still launches Claude.
    got = resolve(typed={"harness": "claude", "permission_mode": "manual"},
                  off_posture=True)
    assert got.values["permission_mode"] == "manual"


def test_a_callers_grok_sandbox_never_reaches_the_child(work):
    got = composed(work, brief="hi", target="headless")
    assert got.unset_env == ("GROK_SANDBOX",)
    env = common.child_env({"GROK_SANDBOX": "open", "PATH": "/bin"}, got, is_windows=False)
    assert "GROK_SANDBOX" not in env and env["PATH"] == "/bin"


# -- the doctor ----------------------------------------------------------------------------


def test_the_off_line_names_the_command(monkeypatch):
    real = catalog.load
    cat = real("grok")
    monkeypatch.setattr(catalog, "load", lambda h: SimpleNamespace(
        **{**cat.__dict__, "command": "grok-cli"}) if h == "grok" else real(h))
    row = doctor.catalog_row(SimpleNamespace(harness="grok", missing=True, helps=()))
    assert row.state == "off" and row.detail == "grok-cli is not on PATH"


def test_the_help_runs_without_the_catalogs_env_remove_names(monkeypatch):
    seen = {}

    def run(argv, *, timeout_s, env=None):
        seen["env"] = env
        return SimpleNamespace(returncode=0, stdout=b"Options:\n  --x  y\n", stderr=b"")

    from moxi import proc

    monkeypatch.setattr(proc, "run", run)
    monkeypatch.setattr("shutil.which", lambda name: f"/bin/{name}")
    monkeypatch.setenv("TOY_SECRET", "s")
    catalog._run_help(["grok", "--help"], remove=("TOY_SECRET",))
    assert "TOY_SECRET" not in seen["env"] and "PATH" in seen["env"]
    catalog._run_help(["grok", "--help"])
    assert seen["env"] is None
