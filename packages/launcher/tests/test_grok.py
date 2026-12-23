"""Grok's entry: its catalog file, read by the general composer; the one
`permission_mode` it shares with Claude; the flags that stand in for that row; and what
the doctor runs and says of it."""

from __future__ import annotations

import os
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


# -- turns' Grok hook: the launch's warnings -----------------------------------------------


NO_HOOK = {"pre": False, "after": False, "reason": "turns' Grok hook is not in /g/hooks"}
MISSED = {"pre": True, "after": False, "reason": "turns.removal"}
IN_PLACE = {"pre": True, "after": False, "reason": ""}
NO_GUARDS_LINE = ("No Moxi guards run in this Grok launch: turns' Grok hook is not in "
                  "/g/hooks. Run moxi install turns.")
MISSED_LINE = ("The turns.removal guard doesn't run in this Grok launch: turns' Grok hook "
               "doesn't name its tools. Run moxi install turns.")


def fake_turns(monkeypatch, answer=None, *, asked=None, attr=True):
    """turns' API as the launcher reads it for Grok: `grok_points` answering `answer`,
    each environment it is asked with kept in `asked`; no `grok_points` with `attr`
    false; no turns at all with `answer` None and `attr` true."""
    from moxi_launcher import first

    def points(env):
        if asked is not None:
            asked.append(dict(env))
        return dict(answer)

    api = None if answer is None and attr else (
        SimpleNamespace(grok_points=points) if attr else SimpleNamespace())
    monkeypatch.setattr(first, "turns_api", lambda quiet=False: api)


def slots_here(monkeypatch):
    monkeypatch.setattr("moxi_launcher.slots.links", lambda module: True)
    monkeypatch.setattr("moxi_launcher.catalog.slots_here", lambda: True)


def guard_lines(got) -> tuple[str, ...]:
    """The launch's warnings but the compaction one, which is last when there is one."""
    rest = tuple(w for w in got.warnings if not w.startswith("compaction stays on"))
    assert got.warnings[:len(rest)] == rest
    return rest


def previewed(work, target, *, env=None):
    from moxi_launcher import api

    request = api.LaunchRequest(typed={"harness": "grok", "target": target, "brief": "hi"},
                                cwd=str(work), request_id="r1", actor="ann")
    return api.preview(request, env=env)


@pytest.mark.parametrize("target", ["terminal", "slot", "headless"])
@pytest.mark.parametrize(("answer", "line"), [
    (NO_HOOK, NO_GUARDS_LINE), (MISSED, MISSED_LINE), (IN_PLACE, None)])
def test_a_grok_launch_warns_when_its_guards_dont_all_run(monkeypatch, work, target,
                                                          answer, line):
    slots_here(monkeypatch)
    fake_turns(monkeypatch, answer)
    got = previewed(work, target)
    assert guard_lines(got) == (() if line is None else (line,))


@pytest.mark.parametrize("target", ["terminal", "slot", "headless"])
def test_without_turns_or_with_an_older_one_the_launch_says_why_and_composes(
        monkeypatch, work, target):
    slots_here(monkeypatch)
    fake_turns(monkeypatch, None)
    got = previewed(work, target)
    assert guard_lines(got) == ("No Moxi guards run in this Grok launch: turns is not "
                            "installed here, or can't be used. Run moxi install turns.",)
    assert got.argv[0] == "grok"
    fake_turns(monkeypatch, attr=False)
    got = previewed(work, target)
    assert guard_lines(got) == ("No Moxi guards run in this Grok launch: this turns is too old "
                            "to say whether its Grok hook is in place. Run moxi install "
                            "turns.",)


def test_a_turns_that_fails_to_answer_never_refuses_the_launch(monkeypatch, work):
    from moxi_launcher import first

    def broken(env):
        raise RuntimeError("no")

    monkeypatch.setattr(first, "turns_api",
                        lambda quiet=False: SimpleNamespace(grok_points=broken))
    got = previewed(work, "terminal")
    assert guard_lines(got) == ("No Moxi guards run in this Grok launch: turns couldn't say "
                            "whether its Grok hook is in place (no). Run moxi install "
                            "turns.",)


def test_turns_is_asked_with_the_env_the_launch_gives_grok(monkeypatch, work):
    asked: list = []
    grok_home = str(work / "other-grok")   # a full path on every system
    fake_turns(monkeypatch, IN_PLACE, asked=asked)
    previewed(work, "headless", env={**os.environ, "GROK_HOME": grok_home})
    assert [env.get("GROK_HOME") for env in asked] == [grok_home]


def test_the_preview_prints_the_warning(monkeypatch, work, capsys):
    from moxi_launcher import cli

    fake_turns(monkeypatch, NO_HOOK)
    code = cli.main(["preview", "--harness", "grok", "--target", "headless", "--cwd",
                     str(work), "--brief", "hi"])
    assert code == 0
    assert NO_GUARDS_LINE in capsys.readouterr().err


def test_an_acp_launch_is_never_asked_and_never_warns(monkeypatch, work):
    asked: list = []
    fake_turns(monkeypatch, NO_HOOK, asked=asked)
    monkeypatch.setattr(presets, "acp_command", lambda harness, env: None)
    monkeypatch.setattr(presets, "check_posture_files", lambda *args: None)
    monkeypatch.setattr(presets, "check_acp_guards", lambda *args: ())
    monkeypatch.setattr(presets, "acp_host", lambda: "/fake/acp-host")
    values = {"harness": "grok", "target": acp.TARGET, "cwd": str(work)}
    ctx = compose.context(values, request_id="r1", modules=frozenset())
    assert ctx.grok_points is None and asked == []
    got = compose.compose(values, Context(request_id="r1", grok_points=NO_HOOK,
                                          acp_host="/fake/acp-host"))
    assert not [w for w in got.warnings if "Moxi guards" in w]


def test_the_compaction_warning_stays_last(work):
    resolved = resolve(typed={"harness": "grok", "target": "terminal"}, cwd=str(work))
    got = compose.compose(resolved.values, Context(
        request_id="r1", actor="ann", runs_dir="/state/runs", mode=resolved.mode,
        chosen=frozenset(resolved.chosen), grok_points=NO_HOOK, compaction_enabled=False))
    assert got.warnings == (NO_GUARDS_LINE,
                            "compaction stays on: grok has no per-run control Moxi knows")


# -- folder trust in a slot ----------------------------------------------------------------


def test_only_a_slot_launch_trusts_its_work_dir_for_that_launch(monkeypatch, work):
    slots_here(monkeypatch)
    fake_turns(monkeypatch, IN_PLACE)
    slot = previewed(work, "slot")
    assert slot.env["GROK_FOLDER_TRUST"] == "0"
    trust = slot.values["trust"]
    assert trust["env"] == {"GROK_FOLDER_TRUST": "0"}
    assert "for this launch" in trust["line"] and "nothing is written" in trust["line"]
    assert "inherits it" in trust["line"] and "project hooks and MCP servers" in trust["line"]
    child = common.child_env({"GROK_FOLDER_TRUST": "1", "PATH": "/bin"}, slot,
                             is_windows=False)
    assert child["GROK_FOLDER_TRUST"] == "0"
    for target in ("terminal", "headless"):
        got = previewed(work, target)
        assert "GROK_FOLDER_TRUST" not in got.env and "trust" not in got.values
        child = common.child_env({"PATH": "/bin"}, got, is_windows=False)
        assert "GROK_FOLDER_TRUST" not in child


def test_the_preview_prints_a_slots_trust_line(monkeypatch, work, capsys):
    from moxi_launcher import cli

    slots_here(monkeypatch)
    fake_turns(monkeypatch, IN_PLACE)
    code = cli.main(["preview", "--harness", "grok", "--target", "slot", "--cwd",
                     str(work), "--brief", "hi"])
    assert code == 0
    out = capsys.readouterr().out
    line = next(line for line in out.splitlines() if line.startswith("folder trust:"))
    assert "GROK_FOLDER_TRUST=0 for this launch" in line


def test_trust_env_is_a_table_of_names_and_values_for_a_plain_harness():
    import launcher_plain_kit as kit

    cat = kit.parse(meta='trust_env = { TOY_TRUST = "0" }')
    assert dict(cat.trust_env) == {"TOY_TRUST": "0"}
    assert dict(catalog.load("grok").trust_env) == {"GROK_FOLDER_TRUST": "0"}
    assert dict(catalog.load("claude").trust_env) == {}
    for meta in ('trust_env = ["TOY_TRUST"]', 'trust_env = { "NOT-A-NAME" = "0" }',
                 'trust_env = { TOY_TRUST = 0 }'):
        with pytest.raises(catalog.CatalogError, match="trust_env is not a table"):
            kit.parse(meta=meta)


def test_the_launch_carries_the_warning_its_preview_shows(monkeypatch, work, tmp_path):
    from moxi_launcher import api

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    grok = bin_dir / "grok"
    grok.write_text("#!/bin/sh\nexit 0\n")
    grok.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")
    fake_turns(monkeypatch, NO_HOOK)
    monkeypatch.setattr("moxi_launcher.targets._spawn", lambda argv, **kw: 99)
    request = api.LaunchRequest(typed={"harness": "grok", "target": "headless",
                                       "brief": "hi"},
                                cwd=str(work), request_id="r1", actor="ann")
    shown = api.preview(request)
    launched = api.launch(request)
    assert NO_GUARDS_LINE in shown.warnings
    assert launched.warnings == shown.warnings
