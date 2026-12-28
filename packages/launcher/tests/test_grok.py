"""Grok's entry: its catalog file, read by the general composer; the one
`permission_mode` it shares with Claude; the flags that stand in for that row; and what
the doctor runs and says of it."""

from __future__ import annotations

import dataclasses
import json
import os
import sys
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest

from moxi_launcher import (catalog, compose, doctor, grok_config, named_terminal, presets, store,
                           targets)
from moxi_launcher.compose import acp, plain
from moxi_launcher.compose import Context, common
from moxi_launcher.presets import Request

from test_presets import NONE, write


@pytest.fixture
def work(tmp_path) -> Path:
    path = tmp_path / "work"
    path.mkdir()
    return path


@pytest.fixture(autouse=True)
def isolated_grok_config(monkeypatch, tmp_path):
    monkeypatch.setattr(grok_config, "SYSTEM_GROK_DIR", tmp_path / "system-grok")
    for name in ("GROK_CONFIG", "GROK_CONFIG_PATH"):
        monkeypatch.delenv(name, raising=False)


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
    assert list(got.argv) == ["grok", text, "--no-leader", "--cwd", str(work), "-m", "grok-4.7",
                              "--permission-mode", "default"]
    assert got.mode == "interactive"
    assert got.unset_env == ("GROK_SANDBOX", "GROK_LEADER_SOCKET")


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
    """Guard and trust warnings, with compaction last when it is present."""
    rest = tuple(w for w in got.warnings if not w.startswith("compaction stays on"))
    assert got.warnings[:len(rest)] == rest
    return tuple(w for w in rest if w != grok_config.KEPT)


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


def test_an_acp_launch_leaves_trust_to_grok_without_asking_turns(monkeypatch, work):
    asked: list = []
    fake_turns(monkeypatch, NO_HOOK, asked=asked)
    monkeypatch.setattr(presets, "acp_command", lambda harness, env: None)
    monkeypatch.setattr(presets, "check_posture_files", lambda *args: None)
    monkeypatch.setattr(presets, "check_acp_guards", lambda *args: ())
    monkeypatch.setattr(presets, "acp_host", lambda: "/fake/acp-host")
    values = {"harness": "grok", "target": acp.TARGET, "cwd": str(work)}
    record = work / "trusted_folders.toml"
    record.write_text("folders = 17")
    env = {**os.environ, "GROK_HOME": str(work), "GROK_FOLDER_TRUST": "0"}
    ctx = compose.context(values, request_id="r1", modules=frozenset(), env=env)
    assert ctx.grok_points is None and asked == []
    assert ctx.grok_trust_hold is None
    assert ctx.grok_overlay is None
    got = compose.compose(values, ctx)
    assert not [w for w in got.warnings if "Moxi guards" in w]
    assert "trust" not in got.values and "GROK_FOLDER_TRUST" not in got.env
    assert "GROK_FOLDER_TRUST" in got.unset_env
    assert "GROK_FOLDER_TRUST" not in common.child_env(env, got)
    assert "GROK_CONFIG" not in common.child_env(env, got)
    assert "--no-leader" not in got.argv


def test_the_compaction_warning_stays_last(work):
    resolved = resolve(typed={"harness": "grok", "target": "terminal"}, cwd=str(work))
    got = compose.compose(resolved.values, Context(
        request_id="r1", actor="ann", runs_dir="/state/runs", mode=resolved.mode,
        chosen=frozenset(resolved.chosen), grok_points=NO_HOOK, compaction_enabled=False))
    assert got.warnings == (NO_GUARDS_LINE,
                            "compaction stays on: grok has no per-run control Moxi knows")


# -- folder trust for one launch ----------------------------------------------------------


@pytest.mark.parametrize("target", ["terminal", "slot", "headless"])
def test_a_plain_launch_trusts_its_work_dir_for_that_launch(monkeypatch, work, target):
    slots_here(monkeypatch)
    fake_turns(monkeypatch, IN_PLACE)
    caller = {**os.environ, "GROK_FOLDER_TRUST": "1", "GROK_HOME": str(work)}
    got = previewed(work, target, env=caller)
    assert got.env["GROK_FOLDER_TRUST"] == "0"
    trust = got.values["trust"]
    assert trust["env"] == {"GROK_FOLDER_TRUST": "0"}
    assert "for this launch" in trust["line"] and "nothing is written" in trust["line"]
    assert grok_config.KEPT in trust["line"]
    assert "GROK_CONFIG" not in got.env
    child = common.child_env(caller, got)
    assert child["GROK_FOLDER_TRUST"] == "0"
    assert json.loads(child["GROK_CONFIG"]) == {
        "shell_environment_policy": {"exclude": ["GROK_FOLDER_TRUST", "GROK_CONFIG"]}}
    windows_child = common.child_env({"grok_folder_trust": "1", "grok_config": "{}"},
                                     got, is_windows=True)
    assert windows_child["GROK_FOLDER_TRUST"] == "0"
    assert "grok_folder_trust" not in windows_child
    assert windows_child["GROK_CONFIG"] == child["GROK_CONFIG"]
    assert "grok_config" not in windows_child
    inner = previewed(work, target, env=child)
    assert common.child_env(child, inner)["GROK_CONFIG"] == child["GROK_CONFIG"]


@pytest.mark.parametrize("target", ["terminal", "slot", "headless"])
def test_the_preview_prints_the_trust_line(monkeypatch, work, capsys, target):
    from moxi_launcher import cli

    slots_here(monkeypatch)
    fake_turns(monkeypatch, IN_PLACE)
    monkeypatch.setenv("GROK_HOME", str(work))
    code = cli.main(["preview", "--harness", "grok", "--target", target, "--cwd",
                     str(work), "--brief", "hi"])
    assert code == 0
    out = capsys.readouterr().out
    line = next(line for line in out.splitlines() if line.startswith("folder trust:"))
    assert "GROK_FOLDER_TRUST=0 for this launch" in line
    assert grok_config.KEPT in line


@pytest.mark.parametrize("target", ["terminal", "slot", "headless"])
@pytest.mark.parametrize("readable", [True, False])
def test_the_launch_leaves_saved_no_or_unreadable_trust_to_grok(
        monkeypatch, work, capsys, target, readable):
    from moxi_launcher import cli

    slots_here(monkeypatch)
    fake_turns(monkeypatch, IN_PLACE)
    monkeypatch.setenv("GROK_HOME", str(work))
    monkeypatch.setenv("GROK_FOLDER_TRUST", "0")
    record = work / "trusted_folders.toml"
    saved = f"[folders.'{work}']\ntrusted = false\n" if readable else "folders = ["
    record.write_text(saved, encoding="utf-8", newline="")

    got = previewed(work, target)
    expected = ("Grok holds this folder as untrusted" if readable
                else "Grok's trust record can't be read")
    line = f"{expected} ({record}). Grok decides folder trust."
    assert got.values["trust"] == {"line": line}
    assert guard_lines(got) == (line,)
    assert "GROK_FOLDER_TRUST" not in got.env
    assert "GROK_FOLDER_TRUST" in got.unset_env
    assert "GROK_FOLDER_TRUST" not in common.child_env(os.environ, got)
    assert "GROK_CONFIG" not in common.child_env(os.environ, got)
    assert "grok_folder_trust" not in common.child_env(
        {"grok_folder_trust": "0"}, got, is_windows=True)

    code = cli.main(["preview", "--harness", "grok", "--target", target, "--cwd",
                     str(work), "--brief", "hi"])
    assert code == 0
    shown = capsys.readouterr()
    assert f"folder trust: {line}" in shown.out
    assert line in shown.err
    assert record.read_bytes() == saved.encode("utf-8")


@pytest.mark.parametrize("own", ['{"env":{"GROK_FOLDER_TRUST":"private-value"}}', None])
def test_a_held_overlay_passes_the_callers_settings_through(monkeypatch, work, own):
    fake_turns(monkeypatch, IN_PLACE)
    caller = {**os.environ, "GROK_HOME": str(work)}
    if own is not None:
        caller["GROK_CONFIG"] = own
        reason = "GROK_CONFIG names GROK_FOLDER_TRUST in env"
    else:
        path = work / "separate.json"
        path.write_text('{"model":"private-value"}', encoding="utf-8")
        caller["GROK_CONFIG_PATH"] = str(path)
        reason = "GROK_CONFIG_PATH is set without GROK_CONFIG"
    got = previewed(work, "terminal", env=caller)
    child = common.child_env(caller, got)
    assert child["GROK_FOLDER_TRUST"] == "0"
    assert child.get("GROK_CONFIG") == own
    assert child.get("GROK_CONFIG_PATH") == caller.get("GROK_CONFIG_PATH")
    warning, = guard_lines(got)
    assert warning == f"A Grok started from inside this session will trust its folder: {reason}."
    assert warning in got.values["trust"]["line"]
    assert "private-value" not in repr(got)


def test_the_grok_overlay_reaches_only_the_child(monkeypatch, work, capsys, caplog):
    from moxi_launcher import api, cli, pagehandlers

    caplog.set_level("DEBUG", logger="moxi_launcher")
    fake_turns(monkeypatch, IN_PLACE)
    monkeypatch.setattr(pagehandlers, "_available", lambda: lambda _: True)
    monkeypatch.setenv("GROK_HOME", str(work))
    marker = "private-inline-setting"
    monkeypatch.setenv("GROK_CONFIG", json.dumps({"model": marker}))
    args = ["preview", "--harness", "grok", "--target", "terminal", "--cwd", str(work),
            "--brief", "hi"]
    for flags in ([], ["--json"]):
        assert cli.main([*args, *flags]) == 0
        captured = capsys.readouterr()
        assert grok_config.KEPT in captured.out
        assert marker not in captured.out + captured.err
        assert "GROK_CONFIG" not in captured.out + captured.err
    page = pagehandlers.previewed({"values": {"harness": "grok", "target": "terminal",
                                             "cwd": str(work), "brief": "hi"}})
    assert grok_config.KEPT in page["warnings"]
    assert marker not in json.dumps(page)
    assert "GROK_CONFIG" not in json.dumps(page)

    # Use a command already on PATH and record the environment the target gets.
    monkeypatch.setattr(targets, "find", lambda *args, **kwargs: sys.executable)
    child = {}

    def spawn(argv, *, env, **kwargs):
        child.update(env)
        return 99

    monkeypatch.setattr(targets, "_spawn", spawn)
    request = api.LaunchRequest(typed={"harness": "grok", "target": "headless", "brief": "hi"},
                                cwd=str(work), request_id="r1", actor="ann")
    launched = api.launch(request)
    assert grok_config.KEPT in launched.warnings
    assert json.loads(child["GROK_CONFIG"]) == {
        "model": marker, "shell_environment_policy": {"exclude": ["GROK_FOLDER_TRUST"]}}
    with closing(store.connect(create=False)) as conn:
        row = store.get(conn, "r1")
    assert grok_config.KEPT in row.values["trust"]["line"]
    assert "GROK_CONFIG" not in row.env and "GROK_CONFIG" not in row.base_env_json
    assert marker not in repr(row)
    assert marker not in caplog.text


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


@pytest.mark.parametrize("target", ["terminal", "slot", "headless"])
def test_only_grok_windows_with_no_comms_name_add_no_leader(monkeypatch, work, target):
    slots_here(monkeypatch)
    fake_turns(monkeypatch, IN_PLACE)
    got = previewed(work, target)
    assert got.argv.count("--no-leader") == (0 if target == "headless" else 1)
    child = common.child_env({"GROK_LEADER_SOCKET": "caller.sock"}, got)
    if target == "headless":
        assert child["GROK_LEADER_SOCKET"] == "caller.sock"
    else:
        assert "GROK_LEADER_SOCKET" not in child
        assert "grok_leader_socket" not in common.child_env(
            {"grok_leader_socket": "caller.sock"}, got, is_windows=True)


@pytest.mark.parametrize("target", ["terminal", "slot"])
@pytest.mark.parametrize("extra", [
    ["--leader"], ["--leader-socket", "caller.sock"], ["--leader-socket=caller.sock"],
])
@pytest.mark.parametrize("off_posture", [False, True])
def test_the_cli_refuses_shared_leader_flags(monkeypatch, work, capsys, target, extra,
                                             off_posture):
    from moxi_launcher import cli

    slots_here(monkeypatch)
    fake_turns(monkeypatch, IN_PLACE)
    flags = ["--off-posture"] if off_posture else []
    code = cli.main(["preview", *flags, "--harness", "grok", "--target", target,
                     "--cwd", str(work), "--", *extra])
    assert code != 0
    err = capsys.readouterr().err
    assert ("a Grok that Moxi starts runs outside Grok's shared leader, where it could "
            "lose its hooks and turns' guards") in err
    assert "give the launch a comms name for a leader of its own, or leave the flag out" in err


@pytest.mark.parametrize("target", ["terminal", "slot"])
def test_the_cli_accepts_a_passed_no_leader_once(monkeypatch, work, capsys, target):
    from moxi_launcher import cli

    slots_here(monkeypatch)
    fake_turns(monkeypatch, IN_PLACE)
    code = cli.main(["preview", "--harness", "grok", "--target", target, "--cwd",
                     str(work), "--", "--no-leader"])
    shown = capsys.readouterr()
    assert code == 0, shown.err
    assert shown.out.count("--no-leader") == 1


def test_the_launch_carries_the_warning_its_preview_shows(monkeypatch, work, tmp_path):
    from moxi_launcher import api

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    if os.name == "nt":
        (bin_dir / "grok.cmd").write_text("@exit /b 0\r\n", newline="")
    else:
        grok = bin_dir / "grok"
        grok.write_text("#!/bin/sh\nexit 0\n")
        grok.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    fake_turns(monkeypatch, NO_HOOK)
    monkeypatch.setattr("moxi_launcher.targets._spawn", lambda argv, **kw: 99)
    request = api.LaunchRequest(typed={"harness": "grok", "target": "headless",
                                       "brief": "hi"},
                                cwd=str(work), request_id="r1", actor="ann")
    shown = api.preview(request)
    launched = api.launch(request)
    assert NO_GUARDS_LINE in shown.warnings
    assert launched.warnings == shown.warnings


# -- a named Grok or Muse launch in its own terminal ------------------------------------

LINKED = frozenset({"comms", "projects", "slots"})


def unnamed_as_before(monkeypatch, harness):
    """The catalog as it was before the interactive mode linked comms: no `links` of its
    own."""
    real = catalog.load
    cat = real(harness)
    old = dataclasses.replace(cat, modes={
        **cat.modes, "interactive": dataclasses.replace(cat.modes["interactive"],
                                                        links=None)})
    monkeypatch.setattr(catalog, "load", lambda name: old if name == harness else real(name))


def through_context(work, harness, target, **typed):
    values = {"harness": harness, "target": target, "cwd": str(work), **typed}
    ctx = compose.context(values, request_id="r1", modules=LINKED, env={}, by="ann")
    ctx = dataclasses.replace(ctx, runs_dir="/state/runs", brief="hi" if target else None)
    return compose.compose(values, ctx)


@pytest.mark.parametrize("harness", ["grok", "muse"])
@pytest.mark.parametrize("target", ["terminal", "slot", "headless"])
def test_an_unnamed_launch_has_the_words_and_env_it_had_before(monkeypatch, work,
                                                               harness, target):
    monkeypatch.setattr(compose, "grok_points", lambda env: None)
    now = through_context(work, harness, target)
    unnamed_as_before(monkeypatch, harness)
    before = through_context(work, harness, target)
    assert now.argv == before.argv and now.env == before.env, target
    assert now.values == before.values and now.unset_env == before.unset_env
    assert now.instructions_file is None and not targets._wrapped(now)


def named_ctx(**given):
    base = dict(request_id="r1", actor="ann", runs_dir="/state/runs", brief="hi",
                modules=LINKED, comms_wrapper=True, comms_has_policy=True,
                moxi="/bin/moxi", project_key="moxi")
    return Context(**{**base, **given})


@pytest.mark.parametrize("target", ["terminal", "slot"])
@pytest.mark.parametrize("flag", ["--leader", "--no-leader"])
@pytest.mark.parametrize("off_posture", [False, True])
def test_a_named_grok_launch_refuses_leader_switches(work, target, flag, off_posture):
    values = {"harness": "grok", "target": target, "cwd": str(work), "identity": "x",
              "off_posture": off_posture, catalog.EXTRA: [flag]}
    with pytest.raises(catalog.Refused, match=flag):
        plain.compose(values, named_ctx())


@pytest.mark.parametrize("harness", ["grok", "muse"])
@pytest.mark.parametrize("target", ["terminal", "slot"])
def test_a_named_launch_is_its_command_line_behind_comms_terminal_wrapper(work, harness,
                                                                         target):
    values = {"harness": harness, "target": target, "cwd": str(work), "model": "m1"}
    plain_argv = list(plain.compose(values, named_ctx()).argv)
    if harness == "grok":
        plain_argv.remove("--no-leader")
    named = {**values, "identity": "ann-grok", "scope": "moxi", "director": ["lead"],
             "takes_policy_directors": False, "posture": "go"}
    got = plain.compose(named, named_ctx(instructions="Mind the tests."))
    seat = common.instructions_path("/state/runs", "r1")
    assert list(got.argv) == [
        "/bin/moxi", "comms", "terminal", "--harness", harness, "--name", "ann-grok",
        "--scope", "moxi", "--director", "lead", "--no-policy-directors",
        "--cwd", str(work), "--instructions-file", seat, "--", *plain_argv]
    assert plain_argv[0] == harness and common.first_turn("ann", brief="hi") in plain_argv
    assert "-m" in plain_argv or "--model" in plain_argv
    text = got.instructions_file.text
    assert got.instructions_file.path == seat
    assert "Mind the tests." in text and text.endswith("start posture: go")
    assert "project cwd:" in text and "moxi" in text
    assert targets._wrapped(got)
    assert "--no-leader" not in got.argv
    child = common.child_env({"GROK_LEADER_SOCKET": "caller.sock"}, got)
    if harness == "grok":
        assert "GROK_LEADER_SOCKET" not in child
    else:
        assert child["GROK_LEADER_SOCKET"] == "caller.sock"


@pytest.mark.parametrize("harness", ["grok", "muse"])
@pytest.mark.parametrize("row,value", [("scope", "moxi"), ("director", ["lead"]),
                                       ("posture", "go"), ("instructions", "x")])
def test_comms_rows_without_a_name_are_refused_as_before(work, harness, row, value):
    values = {"harness": harness, "target": "terminal", "cwd": str(work), row: value}
    with pytest.raises(plain.NotCarried) as caught:
        plain.compose(values, named_ctx())
    assert (caught.value.problem, caught.value.hint) == plain.not_carried(harness, row)


@pytest.mark.parametrize("harness", ["grok", "muse"])
def test_a_named_headless_launch_is_refused_as_before(work, harness):
    values = {"harness": harness, "target": "headless", "cwd": str(work),
              "identity": "x"}
    with pytest.raises(plain.NotCarried) as caught:
        plain.compose(values, named_ctx())
    assert caught.value.problem.startswith(f"{harness} launches take no comms name")


def test_a_named_copilot_terminal_launch_is_refused_as_before(work):
    values = {"harness": "copilot", "target": "terminal", "cwd": str(work),
              "identity": "x"}
    with pytest.raises(compose.NotYet) as caught:
        compose.compose(values, named_ctx())
    assert "runs over ACP only" in caught.value.problem


@pytest.mark.parametrize("harness", ["grok", "muse"])
def test_a_named_launch_without_the_wrapper_is_refused(work, harness):
    values = {"harness": harness, "target": "terminal", "cwd": str(work),
              "identity": "x"}
    with pytest.raises(compose.NotYet):
        plain.compose(values, named_ctx(comms_wrapper=False))


TERMINAL_COMMS = SimpleNamespace(TERMINAL_WRAPPER=True,
                                 ENDS_ON_BIND_TIMEOUT=frozenset({"codex"}))


def test_both_targets_watch_the_bind_of_the_terminal_wrapper():
    assert presets.comms_wrapper("grok", TERMINAL_COMMS)
    assert presets.comms_wrapper("muse", TERMINAL_COMMS)
    assert not presets.comms_wrapper("grok", SimpleNamespace(WRAPPERS=frozenset({"grok"})))
    assert targets.ends_on_bind_timeout(TERMINAL_COMMS) == {"codex", "grok", "muse"}
    older = SimpleNamespace(ENDS_ON_BIND_TIMEOUT=frozenset({"codex"}))
    assert targets.ends_on_bind_timeout(older) == {"codex"}


def refused(harness, values=None, **given):
    base = dict(comms=TERMINAL_COMMS, has_comms=True, platform="linux",
                turns=lambda: None, run=lambda argv, env: (0, f"{harness} 9.9.9"))
    named_terminal.refuse(harness, values or {}, {}, **{**base, **given})


def words_of(call):
    with pytest.raises(catalog.Refused) as caught:
        call()
    return caught.value.problem


def test_each_grok_refusal_comes_in_its_own_words():
    assert refused("grok") is None
    assert words_of(lambda: refused("grok", platform="darwin")) == (
        "A named Grok session in its own terminal hasn't been tried on macOS, so Moxi "
        "doesn't start one there. Leave the name out, or start it with --target acp.")
    assert words_of(lambda: refused("grok", {"sandbox_profile": "strict"})) == (
        "Grok takes no messages in its terminal with a sandbox profile on. Leave "
        "sandbox_profile out, or leave the name out, or start it with --target acp.")
    assert words_of(lambda: refused("grok", run=lambda argv, env: (0, "grok 1.0.91"))) == (
        "Grok 1.0.91 can't take agents' messages in its terminal: 1.0.92 or newer is "
        "needed. Update Grok, or leave the name out, or start it with --target acp.")
    assert "version can't be read" in words_of(
        lambda: refused("grok", run=lambda argv, env: (1, "")))


def test_a_missing_or_older_comms_or_turns_is_refused():
    assert "needs moxi-comms" in words_of(lambda: refused("grok", comms=None))
    assert "does not offer" in words_of(lambda: refused("grok", comms=SimpleNamespace()))
    assert "interface 12" in words_of(lambda: refused("muse", turns=lambda: "too old"))
    assert "needs moxi-comms" in words_of(lambda: refused("muse", has_comms=False))


def test_the_version_is_asked_of_the_command_the_launch_runs():
    asked = []
    refused("grok", run=lambda argv, env: asked.append(argv) or (0, "1.0.92"))
    assert asked == [["grok", "--version"]]


def test_the_refusal_comes_from_the_context_before_anything_starts(monkeypatch, work):
    monkeypatch.setattr(named_terminal, "run_version", lambda argv, env: (0, "grok 1.0.1"))
    monkeypatch.setattr(named_terminal, "turns_reason", lambda: None)
    monkeypatch.setattr(named_terminal.sys, "platform", "linux")
    monkeypatch.setattr(presets, "comms_api", lambda: TERMINAL_COMMS)
    values = {"harness": "grok", "target": "slot", "cwd": str(work), "identity": "x"}
    with pytest.raises(named_terminal.TooOld):
        compose.context(values, request_id="r1", modules=LINKED, env={})
    values["target"] = "headless"
    compose.context(values, request_id="r1", modules=LINKED, env={})
