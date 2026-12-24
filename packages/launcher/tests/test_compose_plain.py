"""The general composer: a plain harness's launch from its catalog file alone, the
environment names it takes out, its first-turn run file, the modes it takes, the
batch-file refusal, and what npm's shim runs run in its place for Claude and Codex."""

from __future__ import annotations

import dataclasses
import json
import os
import stat
import sys
from pathlib import Path
from types import SimpleNamespace

import launcher_plain_kit as kit
import pytest
from moxi import exit as exits
from moxi_dev.testing import console_script, wait_for

import launcher_fake_turns as fake_turns
from launcher_fake_harness import FAKE_HARNESS, Harness
from moxi_launcher import api, catalog, cli, compose, presets, store, targets
from moxi_launcher.api import LaunchRequest
from moxi_launcher.codex_trust import NO_ENTRY, TRUSTED, Trust
from moxi_launcher.compose import Composition, Context, common, plain

from test_presets import NONE, write

POSIX = pytest.mark.skipif(sys.platform == "win32",
                           reason="the fake harness is a script run by its #! line")


@pytest.fixture(autouse=True)
def toy(monkeypatch):
    fake_turns.hide(monkeypatch)
    return kit.install(monkeypatch, meta='env_remove = ["TOY_KEY"]\n')


@pytest.fixture
def work(tmp_path) -> Path:
    path = tmp_path / "work"
    path.mkdir()
    return path


def ctx(**fields) -> Context:
    base = {"request_id": "r1", "actor": "ann", "runs_dir": "/state/runs"}
    return Context(**{**base, **fields})


def values(work: Path, **more) -> dict:
    return {"harness": "toy", "cwd": str(work), **more}


REACH_ROW = """
[add_dir]
type = "list"
default = []
items = "path"
repeatable = true
doc = "Another workspace folder."
fork = "copy"
flag = "--add-dir"
modes = ["interactive"]
"""


def install_reach(monkeypatch):
    return kit.install(monkeypatch, meta='reach = "add_dir"', rows=REACH_ROW)


# -- the composer ---------------------------------------------------------------------


def test_compose_picks_the_general_composer_for_a_plain_harness(work):
    got = compose.compose(values(work, target="terminal"), ctx())
    assert (got.harness, got.mode, got.target) == ("toy", "interactive", "terminal")
    # The rows in file order.
    assert list(got.argv) == ["toy", "--permission-mode", "default", "--cwd", str(work)]
    assert got.first is None and got.prompt is None and got.brief_file is None
    assert got.unset_env == ("TOY_KEY",)
    assert got.env == {"MOXI_USAGE_CLI": "off", "MOXI_LAUNCHER_REQUEST": "r1"}


def test_an_argv_first_turn_follows_the_command_and_its_args(work):
    got = compose.compose(values(work, target="slot", model="m1"), ctx(brief="do it"))
    text = common.first_turn("ann", brief="do it")
    assert list(got.argv[:2]) == ["toy", text] and got.prompt == text
    assert got.argv[2:] == ("-m", "m1", "--permission-mode", "default", "--cwd", str(work))
    assert got.argv[1].startswith("Brief from launcher")


def test_a_flag_first_turn_follows_its_flag_and_sets_the_composition_prompt(
        monkeypatch, work, toy):
    modes = dict(toy.modes)
    modes["interactive"] = dataclasses.replace(
        modes["interactive"], prompt="flag", prompt_flag="--prompt-interactive")
    patched = dataclasses.replace(toy, modes=modes)
    real = catalog.load
    monkeypatch.setattr(catalog, "load", lambda h: patched if h == "toy" else real(h))
    got = plain.compose(values(work, target="terminal"), ctx(brief="do it"))
    text = common.first_turn("ann", brief="do it")
    assert list(got.argv[:3]) == ["toy", "--prompt-interactive", text]
    assert got.prompt == text and got.brief_file is None


def test_workspace_trust_precedes_rows_and_merges_one_inline_settings_object(
        monkeypatch, work):
    trust_row = """
[settings]
type = "string"
default = ""
posture = true
doc = "Session settings."
fork = "copy"
flag = "--settings"
modes = ["interactive"]
"""
    kit.install(
        monkeypatch,
        meta='[catalog.trust]\nflag = "--settings"\nkey = "trustedWorkspaces"\n'
             'saved = "~/.toy/settings.json"',
        rows=trust_row)
    record = Trust(NO_ENTRY, TRUSTED, "trusted for this launch")
    got = compose.compose(
        values(work, target="slot", settings='{"theme":"dark"}'),
        ctx(plain_trust=record, trusted_workspaces=(str(work),),
            user_settings={"theme": "dark"}))
    assert list(got.argv[:2]) == ["toy", "--settings"]
    assert list(got.argv[3:]) == ["--permission-mode", "default", "--cwd", str(work)]
    assert json.loads(got.argv[2]) == {
        "theme": "dark", "trustedWorkspaces": [str(work)]}
    assert got.settings_file is None
    assert got.values["settings"] == '{"theme":"dark"}'
    assert got.values["trust"] == record.recorded()


def test_a_handoff_destination_adds_its_parent_dir_to_the_reach_row_once(
        monkeypatch, work):
    install_reach(monkeypatch)
    own = work / "own"
    handoff_dir = work.parent / "queue" / "job"
    got = compose.compose(
        values(work, target="terminal", add_dir=[str(own), str(handoff_dir)],
               handoff_to=str(handoff_dir / "1.md")),
        ctx())
    assert list(got.argv[-4:]) == [
        "--add-dir", str(own), "--add-dir", str(handoff_dir)]
    assert got.argv.count(str(handoff_dir)) == 1
    assert got.values["reach"] == {
        "dirs": [str(handoff_dir)],
        "line": f"adds {handoff_dir} to add_dir for this launch",
    }


def test_reach_adds_nothing_without_a_handoff_destination(monkeypatch, work):
    install_reach(monkeypatch)
    own = work / "own"
    got = compose.compose(values(work, target="terminal", add_dir=[str(own)]), ctx())
    assert got.argv[-2:] == ("--add-dir", str(own))
    assert "reach" not in got.values


def test_a_harness_without_reach_composes_a_handoff_as_before(work):
    handoff = work.parent / "queue" / "job" / "1.md"
    got = compose.compose(
        values(work, target="terminal", handoff_to=str(handoff)), ctx())
    assert "--add-dir" not in got.argv and "reach" not in got.values


def test_queue_dirs_are_added_after_the_handoff_parent_dir_once(monkeypatch, work):
    install_reach(monkeypatch)
    handoff_dir = work.parent / "queue" / "job"
    scratch_dir = work.parent / "scratch"
    got = compose.compose(
        values(work, target="terminal", handoff_to=str(handoff_dir / "1.md")),
        ctx(queue_dirs=(str(scratch_dir), str(handoff_dir))))
    assert got.values["reach"] == {
        "dirs": [str(handoff_dir), str(scratch_dir)],
        "line": f"adds {handoff_dir}, {scratch_dir} to add_dir for this launch",
    }
    assert got.argv.count(str(scratch_dir)) == 1
    assert got.argv.count(str(handoff_dir)) == 1


def test_queue_dirs_without_a_handoff_are_added_to_the_reach_row(monkeypatch, work):
    install_reach(monkeypatch)
    scratch_dir = work.parent / "scratch"
    got = compose.compose(values(work, target="terminal"),
                          ctx(queue_dirs=(str(scratch_dir),)))
    assert got.values["reach"]["dirs"] == [str(scratch_dir)]
    assert got.argv.count(str(scratch_dir)) == 1


def test_a_queue_dirs_line_with_no_queue_dir_is_the_reach_line(monkeypatch, work):
    install_reach(monkeypatch)
    line = "no scratch folder for p/r B3: its build is finished"
    got = compose.compose(values(work, target="terminal"), ctx(queue_dirs_line=line))
    assert got.values["reach"] == {"dirs": [], "line": line}
    assert "--add-dir" not in got.argv


def test_a_queue_dirs_line_follows_a_handoff_only_reach_line(monkeypatch, work):
    install_reach(monkeypatch)
    handoff_dir = work.parent / "queue" / "job"
    line = "no scratch folder for p/r B3: its build is finished"
    got = compose.compose(
        values(work, target="terminal", handoff_to=str(handoff_dir / "1.md")),
        ctx(queue_dirs_line=line))
    assert got.values["reach"] == {
        "dirs": [str(handoff_dir)],
        "line": f"adds {handoff_dir} to add_dir for this launch; {line}",
    }


def test_a_mode_that_does_not_take_the_reach_row_records_why(monkeypatch, work):
    install_reach(monkeypatch)
    handoff = work.parent / "queue" / "job" / "1.md"
    got = compose.compose(
        values(work, target="headless", handoff_to=str(handoff)), ctx(brief="do it"))
    assert "--add-dir" not in got.argv
    assert got.values["reach"] == {
        "dirs": [], "line": "add_dir is not taken by toy --prompt-file"}


def test_a_file_first_turn_goes_in_the_brief_run_file(work):
    got = compose.compose(values(work, target="headless", output_format="json"),
                          ctx(brief="do it"))
    path = str(Path("/state/runs") / "r1.brief.md")
    assert got.mode == "single" and got.prompt is None
    assert list(got.argv[:4]) == ["toy", "--quiet", "--prompt-file", path]
    assert got.argv[4:] == ("--permission-mode", "default", "--output-format", "json",
                            "--cwd", str(work))
    assert got.brief_file == common.PromptFile(path, common.first_turn("ann", brief="do it"))


def test_a_headless_launch_without_a_first_turn_is_refused(work):
    with pytest.raises(common.NoBrief):
        compose.compose(values(work, target="headless"), ctx())


def test_a_mode_with_no_prompt_refuses_a_first_turn(monkeypatch, work, toy):
    modes = dict(toy.modes)
    modes["interactive"] = catalog.Mode("interactive", "toy", targets=("terminal", "slot"))
    patched = dataclasses.replace(toy, modes=modes)
    real = catalog.load
    monkeypatch.setattr(catalog, "load", lambda h: patched if h == "toy" else real(h))
    with pytest.raises(plain.NoFirstTurn) as caught:
        plain.compose(values(work, target="terminal"), ctx(brief="hi"))
    assert caught.value.code == "no-first-turn"


@pytest.mark.parametrize("row, value", [("identity", "ann"), ("posture", "planner"),
                                        ("instructions", "be good"), ("scope", "x")])
def test_rows_a_plain_launch_cant_carry_are_refused(work, row, value):
    with pytest.raises(plain.NotCarried) as caught:
        compose.compose(values(work, target="terminal", **{row: value}), ctx())
    assert caught.value.code == "not-carried" and caught.value.row == row
    assert caught.value.problem.startswith("toy launches take no ")


def test_a_target_no_mode_takes_is_refused_naming_the_targets():
    with pytest.raises(plain.NoMode) as caught:
        plain.mode_of("toy", "acp")
    assert caught.value.code == "no-mode"
    assert "--target headless" in caught.value.hint and "--target slot" in caught.value.hint


def test_a_resume_or_fork_replay_is_refused_as_a_plain_harness(work):
    for fields, act in (({"resume": True}, "resume"), ({"fork_of": "s1"}, "fork")):
        with pytest.raises(catalog.PlainHarness) as caught:
            compose.compose(values(work, target="terminal"), ctx(**fields))
        assert caught.value.code == "plain-harness"
        assert caught.value.problem == f"the launcher doesn't {act} toy sessions"
        assert "toy" in caught.value.hint


def test_rows_needing_a_module_outside_links_are_left_out(work):
    got = plain.launch_values("toy", {"harness": "toy", "warn_at": "1x"})
    assert "warn_at" not in got and "director" not in got


def test_passed_on_flags_follow_the_rows(work):
    got = compose.compose(values(work, target="terminal",
                                 extra_flags=["--verbose"], off_posture=True), ctx())
    assert got.argv[-1] == "--verbose"


# -- the mode, the context and the session id ------------------------------------------


def test_mode_of_reads_a_plain_harness_first_without_turns():
    assert presets.mode_of("toy", "headless", identity="ann") == ("single", False, [])
    assert presets.mode_of("toy", "slot") == ("interactive", False, [])


def test_the_context_cuts_modules_to_the_harness_links(work):
    got = compose.context(values(work), request_id="r1",
                          modules=frozenset({"turns", "comms", "slots", "projects"}))
    assert got.modules == frozenset({"slots", "projects"})
    assert got.additions is None and got.host is None


def test_with_ids_carries_queue_dirs_and_its_line():
    request = LaunchRequest(typed={"harness": "toy"}, queue_dirs=("/s",),
                            queue_dirs_line="no scratch folder for p/r B3: x")
    got = api._with_ids(request, "toy")
    assert got.queue_dirs == ("/s",)
    assert got.queue_dirs_line == "no scratch folder for p/r B3: x"


def test_build_carries_queue_dirs_to_the_reach_row(monkeypatch, work):
    install_reach(monkeypatch)
    scratch_dir = work.parent / "scratch"
    resolved = SimpleNamespace(values=values(work, target="terminal"), mode=None)
    request = SimpleNamespace(request_id="r1", queue_dirs=(str(scratch_dir),),
                              queue_dirs_line=None)
    got = compose.build(request, resolved, modules=frozenset())
    assert got.values["reach"]["dirs"] == [str(scratch_dir)]


def test_build_mints_no_session_id_for_a_plain_launch(work):
    resolved = SimpleNamespace(values=values(work, target="terminal"), mode=None)
    got = compose.build(SimpleNamespace(request_id="r1"), resolved,
                        modules=frozenset({"turns"}))
    assert got.harness == "toy" and "--session-id" not in got.argv


# -- the environment ----------------------------------------------------------------------


def test_child_env_takes_the_catalog_names_out_after_the_scrub():
    comp = Composition("toy", "interactive", "terminal", ("toy",), {"A": "1"}, {},
                       unset_env=("TOY_KEY",))
    got = common.child_env({"TOY_KEY": "secret", "PATH": "/bin"}, comp, is_windows=False)
    assert got == {"PATH": "/bin", "A": "1"}
    # Case-blind on Windows, as the scrub compares; exact elsewhere.
    assert "toy_key" not in common.child_env({"toy_key": "s"}, comp, is_windows=True)
    assert "toy_key" in common.child_env({"toy_key": "s"}, comp, is_windows=False)


def test_a_relaunch_pass_env_name_is_taken_out_too():
    comp = Composition("toy", "interactive", "terminal", ("toy",), {}, {},
                       unset_env=("TOY_KEY",))
    base = common.replay_env({"PATH": "/bin"}, {"TOY_KEY": "s"}, ["TOY_KEY"])
    assert base["TOY_KEY"] == "s"
    assert "TOY_KEY" not in common.child_env(base, comp, is_windows=False)


def test_preview_prints_a_removes_line(monkeypatch, capsys):
    comp = Composition("toy", "interactive", "terminal", ("toy",), {}, {},
                       unset_env=("TOY_KEY", "TOY_OTHER"))
    monkeypatch.setattr(api, "preview", lambda request: comp)
    assert cli.main(["preview", "--harness", "toy"]) == exits.OK
    assert "removes: TOY_KEY, TOY_OTHER" in capsys.readouterr().out.splitlines()
    assert cli.preview_json(comp)["removes"] == ["TOY_KEY", "TOY_OTHER"]


def test_a_claude_preview_prints_no_removes_line():
    comp = Composition("claude", "interactive", "terminal", ("claude",), {}, {})
    assert cli.preview_json(comp)["removes"] == []


# -- the run file -------------------------------------------------------------------------


def test_the_brief_run_file_is_a_run_file_the_sweep_knows():
    assert plain.BRIEF_SUFFIX in targets.RUN_FILES
    assert targets._request_of("r1.brief.md") == "r1"


@POSIX
def test_make_files_writes_the_brief_file_private(tmp_path):
    path = tmp_path / "runs" / "r1.brief.md"
    comp = Composition("toy", "single", "headless", ("toy",), {}, {"cwd": str(tmp_path)},
                       brief_file=common.PromptFile(str(path), "hello"))
    api._make_files(comp)
    assert path.read_text() == "hello"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700


@POSIX
def test_a_headless_plain_launch_end_to_end(tmp_path, work, monkeypatch):
    rig = Harness.on_path(tmp_path, monkeypatch)
    console_script(rig.bin, "toy", FAKE_HARNESS)
    monkeypatch.setenv("TOY_KEY", "secret")
    req = LaunchRequest(typed={"harness": "toy", "target": "headless", "brief": "do it"},
                        cwd=str(work), request_id="r1", actor="ann")
    result = api.launch(req)
    assert result.state == "started" and result.exit_code == exits.OK
    run = rig.one()
    brief = targets.runs_dir() / "r1.brief.md"
    assert run["argv"][1:4] == ["--quiet", "--prompt-file", str(brief)]
    assert brief.read_text().startswith("Brief from launcher")
    assert stat.S_IMODE(brief.stat().st_mode) == 0o600
    assert "TOY_KEY" not in run["env"] and run["env"]["MOXI_LAUNCHER_REQUEST"] == "r1"
    conn = store.connect(create=False)
    try:
        got = store.get(conn, "r1")
    finally:
        conn.close()
    assert got.harness == "toy" and got.session_id is None
    log = targets.run_log("r1")
    wait_for(lambda: log.exists() and "the fake harness ran" in log.read_text(), timeout=30)
    assert str(log) in result.line


# -- the batch-file refusal ---------------------------------------------------------------


@pytest.mark.parametrize("ending", [".cmd", ".BAT"])
def test_an_argv_first_turn_to_a_batch_file_is_refused(monkeypatch, ending):
    found = f"C:\\tools\\toy{ending}"
    monkeypatch.setattr(targets.shutil, "which", lambda command, path=None: found)
    comp = Composition("toy", "interactive", "terminal", ("toy", "hi"), {}, {},
                       prompt="hi")
    for target in ("terminal", "headless"):
        with pytest.raises(targets.BatchPrompt) as caught:
            targets.get(target).prepare(comp, {"PATH": ""})
        assert caught.value.code == "batch-prompt"
        assert "--target headless" in caught.value.hint


def test_a_batch_file_without_an_argv_first_turn_is_taken(monkeypatch):
    monkeypatch.setattr(targets.shutil, "which", lambda command, path=None: "C:\\t\\toy.cmd")
    comp = Composition("toy", "single", "headless", ("toy", "--prompt-file", "f"), {}, {})
    assert targets.get("headless").prepare(comp, {"PATH": ""}) == "C:\\t\\toy.cmd"


def test_a_flag_first_turn_to_a_batch_file_names_the_non_batch_remedy(monkeypatch):
    monkeypatch.setattr(targets.shutil, "which",
                        lambda command, path=None: "C:\\tools\\agy.cmd")
    comp = Composition(
        "antigravity", "interactive", "terminal",
        ("agy", "--prompt-interactive", "hi"), {}, {}, prompt="hi")
    with pytest.raises(targets.BatchPrompt) as caught:
        targets.command_of(comp, {"PATH": ""})
    assert caught.value.hint == (
        "install a non-batch agy command to pass the first turn safely")
    assert "without a brief" not in caught.value.hint


#: npm's cmd-shim as npm writes it today, for the script `{script}` under its folder.
NPM_SHIM = (
    '@ECHO off\r\nGOTO start\r\n:find_dp0\r\nSET dp0=%~dp0\r\nEXIT /b\r\n:start\r\n'
    'SETLOCAL\r\nCALL :find_dp0\r\n\r\nIF EXIST "%dp0%\\node.exe" (\r\n'
    '  SET "_prog=%dp0%\\node.exe"\r\n) ELSE (\r\n  SET "_prog=node"\r\n'
    '  SET PATHEXT=%PATHEXT:;.JS;=;%\r\n)\r\n\r\n'
    'endLocal & goto #_undefined_# 2>NUL || title %COMSPEC% & "%_prog%"  '
    '"%dp0%\\{script}" %*\r\n')
#: The shim an older npm wrote: node beside it, else `node` on PATH, named in place.
OLD_NPM_SHIM = (
    '@IF EXIST "%~dp0\\node.exe" (\r\n  "%~dp0\\node.exe"  "%~dp0\\{script}" %*\r\n'
    ') ELSE (\r\n  @SETLOCAL\r\n  @SET PATHEXT=%PATHEXT:;.JS;=;%\r\n'
    '  node  "%~dp0\\{script}" %*\r\n)\r\n')
#: npm's cmd-shim for a package whose command is a Windows program, as Claude Code's is.
NATIVE_NPM_SHIM = (
    '@ECHO off\r\nGOTO start\r\n:find_dp0\r\nSET dp0=%~dp0\r\nEXIT /b\r\n:start\r\n'
    'SETLOCAL\r\nCALL :find_dp0\r\n"%dp0%\\{script}"   %*\r\n')
NATIVE_CLAUDE = "node_modules\\@anthropic-ai\\claude-code\\bin\\claude.exe"
SCRIPTS = {"claude": "node_modules\\@anthropic-ai\\claude-code\\cli.js",
           "codex": "node_modules\\@openai\\codex\\bin\\codex.js"}
CUT = "Brief from launcher.\nThe second line, which cmd.exe cuts."


def executable(path: Path) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("", encoding="utf-8")
    path.chmod(0o755)
    return str(path)


def made_shim(npm_dir: Path, harness: str, text: str = NPM_SHIM, *,
              node_beside: bool = True) -> SimpleNamespace:
    """`harness`'s npm shim in `npm_dir`, with its script and, with `node_beside`, the
    `node.exe` the shim takes first."""
    script = npm_dir.joinpath(*SCRIPTS[harness].split("\\"))
    executable(script)
    node = executable(npm_dir / "node.exe") if node_beside else None
    shim = npm_dir / f"{harness}.cmd"
    shim.write_text(text.format(script=SCRIPTS[harness]), encoding="utf-8")
    return SimpleNamespace(shim=str(shim), script=str(script), node=node)


def found_as(monkeypatch, command: str, found: str | None) -> None:
    """`command` found as `found`; every other command as the system finds it."""
    which = targets.shutil.which

    def finding(name, mode=os.F_OK | os.X_OK, path=None):
        return found if name == command else which(name, mode, path)

    monkeypatch.setattr(targets.shutil, "which", finding)


@pytest.mark.parametrize("harness", ["claude", "codex"])
def test_claude_or_codex_found_as_npm_s_shim_runs_its_node_and_script(tmp_path,
                                                                      monkeypatch, harness):
    made = made_shim(tmp_path / "npm", harness)
    found_as(monkeypatch, harness, made.shim)
    comp = Composition(harness, "interactive", "terminal",
                       (harness, CUT, "--model", "m"), {}, {}, prompt=CUT)
    ran = targets.runnable(comp, {"PATH": ""})
    assert ran.argv == (made.node, made.script, CUT, "--model", "m")
    assert targets.command_of(ran, {"PATH": ""}) == made.node
    # Asked before the argv is made what runs, the shim is not refused either.
    assert targets.command_of(comp, {"PATH": ""}) == made.shim


@pytest.mark.parametrize("text", [NATIVE_NPM_SHIM, '@"%~dp0\\{script}"   %*\r\n'])
def test_an_npm_shim_for_a_windows_program_runs_the_program(tmp_path, monkeypatch, text):
    npm_dir = tmp_path / "npm"
    program = npm_dir.joinpath(*NATIVE_CLAUDE.split("\\"))
    executable(program)
    shim = npm_dir / "claude.cmd"
    shim.write_text(text.format(script=NATIVE_CLAUDE), encoding="utf-8")
    found_as(monkeypatch, "claude", str(shim))
    comp = Composition("claude", "interactive", "terminal",
                       ("claude", CUT, "--model", "m"), {}, {}, prompt=CUT)
    ran = targets.runnable(comp, {"PATH": ""})
    assert ran.argv == (str(program), CUT, "--model", "m")
    assert targets.command_of(ran, {"PATH": ""}) == str(program)
    program.unlink()
    assert targets.npm_shim(str(shim), {"PATH": ""}) is None


def test_an_older_npm_shim_runs_the_node_on_path(tmp_path, monkeypatch):
    made = made_shim(tmp_path / "npm", "codex", OLD_NPM_SHIM, node_beside=False)
    bin_dir = tmp_path / "bin"
    executable(bin_dir / "node")
    executable(bin_dir / "node.exe")
    found_as(monkeypatch, "codex", made.shim)
    comp = Composition("codex", "exec", "headless", ("codex", "exec", CUT), {}, {},
                       prompt=CUT)
    ran = targets.runnable(comp, {"PATH": str(bin_dir)})
    assert Path(ran.argv[0]).parent == bin_dir and Path(ran.argv[0]).stem == "node"
    assert ran.argv[1:] == (made.script, "exec", CUT)


def test_a_shim_whose_node_or_script_is_missing_is_not_run(tmp_path, monkeypatch):
    made = made_shim(tmp_path / "npm", "codex", node_beside=False)
    found_as(monkeypatch, "codex", made.shim)
    assert targets.npm_shim(made.shim, {"PATH": str(tmp_path / "empty")}) is None
    executable(tmp_path / "npm" / "node.exe")
    Path(made.script).unlink()
    assert targets.npm_shim(made.shim, {"PATH": ""}) is None


@pytest.mark.parametrize("text", [
    '@echo off\r\n"C:\\tools\\real.exe" %*\r\n',
    NPM_SHIM.replace('SET "_prog=node"', 'SET "_prog=sh"'),
])
def test_another_batch_file_carrying_the_first_turn_is_refused(tmp_path, monkeypatch,
                                                               text):
    made = made_shim(tmp_path / "npm", "codex", text)
    found_as(monkeypatch, "codex", made.shim)
    comp = Composition("codex", "exec", "headless", ("codex", "exec", CUT), {}, {},
                       prompt=CUT)
    assert targets.runnable(comp, {"PATH": ""}) is comp
    with pytest.raises(targets.BatchPrompt) as caught:
        targets.get("headless").prepare(comp, {"PATH": ""})
    assert caught.value.code == "batch-prompt"
    assert "not an npm shim" in caught.value.problem
    assert caught.value.hint == ("install codex with npm, or put a non-batch codex "
                                 "first on PATH")


def test_another_batch_file_takes_a_line_with_no_first_turn_or_line_break(tmp_path,
                                                                          monkeypatch):
    made = made_shim(tmp_path / "npm", "claude", '@echo off\r\nreal.exe %*\r\n')
    found_as(monkeypatch, "claude", made.shim)
    plain_line = Composition("claude", "interactive", "terminal",
                             ("claude", "--model", "m"), {}, {})
    assert targets.runnable(plain_line, {"PATH": ""}) is plain_line
    assert targets.command_of(plain_line, {"PATH": ""}) == made.shim
    broken = dataclasses.replace(plain_line, argv=("claude", "--append", "a\nb"))
    with pytest.raises(targets.BatchPrompt):
        targets.command_of(broken, {"PATH": ""})


def test_a_plain_harness_found_as_an_npm_shim_is_still_refused(tmp_path, monkeypatch):
    made = made_shim(tmp_path / "npm", "codex")
    found_as(monkeypatch, "toy", made.shim)
    comp = Composition("toy", "interactive", "terminal", ("toy", "hi"), {}, {},
                       prompt="hi")
    assert targets.runnable(comp, {"PATH": ""}) is comp
    with pytest.raises(targets.BatchPrompt):
        targets.command_of(comp, {"PATH": ""})


def test_a_command_not_found_or_not_a_batch_file_is_left_as_composed(tmp_path,
                                                                     monkeypatch):
    comp = Composition("codex", "exec", "headless", ("codex", "exec", CUT), {}, {},
                       prompt=CUT)
    found_as(monkeypatch, "codex", None)
    assert targets.runnable(comp, {"PATH": ""}) is comp
    found_as(monkeypatch, "codex", executable(tmp_path / "bin" / "codex.exe"))
    assert targets.runnable(comp, {"PATH": ""}) is comp


def test_a_headless_codex_launch_through_npm_s_shim_runs_and_records_node(
        tmp_path, work, monkeypatch):
    made = made_shim(tmp_path / "npm", "codex")
    found_as(monkeypatch, "codex", made.shim)
    handed = []
    monkeypatch.setattr(targets, "_spawn",
                        lambda argv, **kw: handed.append(list(argv)) or os.getpid())
    req = LaunchRequest(typed={"harness": "codex", "target": "headless",
                               "brief": "Line one.\nLine two.", "model": "m"},
                        cwd=str(work), request_id="r1", actor="ann")
    shown = api.preview(req)
    result = api.launch(req)
    assert shown.argv[:3] == (made.node, made.script, "exec")
    # The prompt is whole, and the flags after it are there: model, folder, sandbox.
    assert shown.argv[3].endswith("Line one.\nLine two.")
    tail = list(shown.argv[4:])
    assert {"-m", "-C", "-s"} <= set(tail) and tail[tail.index("-C") + 1] == str(work)
    assert result.argv == shown.argv and result.state == "started"
    [argv] = handed
    assert Path(argv[0]) == Path(made.node) and argv[1:] == list(shown.argv[1:])
    conn = store.connect(create=False)
    try:
        assert tuple(store.get(conn, "r1").argv) == shown.argv
    finally:
        conn.close()


# -- a row's unset value ----------------------------------------------------------------

TURNS_ROW = """
[max_turns]
type = "int"
default = 0
unset = 0
doc = "The most turns."
fork = "copy"
flag = "--max-turns"
modes = ["interactive", "single"]
"""


def test_an_int_row_composes_nothing_at_the_value_its_file_names_unset(monkeypatch, work):
    kit.install(monkeypatch, rows=TURNS_ROW)
    row = catalog.load("toy")["max_turns"]
    assert row.unset == 0 and catalog.unset(row) == 0
    for chosen in ((), ("max_turns",)):
        got = compose.compose(values(work, target="terminal", max_turns=0),
                              ctx(chosen=frozenset(chosen)))
        assert "--max-turns" not in got.argv
    got = compose.compose(values(work, target="terminal", max_turns=5), ctx())
    assert got.argv[-2:] == ("--max-turns", "5")


@pytest.mark.parametrize("change, problem", [
    ('type = "int"\ndefault = 0\nunset = 0', None),
    ('type = "string"\ndefault = ""\nunset = 0', "only an int, a float or a bool row"),
    ('type = "bool"\ndefault = true\nunset = 1', "unset value that does not fit"),
    ('type = "int"\ndefault = 0\nunset = "none"', "unset value that does not fit")])
def test_the_unset_field_is_checked(change, problem):
    rows = TURNS_ROW.replace('type = "int"\ndefault = 0\nunset = 0', change)
    if problem is None:
        assert kit.parse(rows=rows)["max_turns"].unset == 0
        return
    with pytest.raises(catalog.CatalogError, match=problem):
        kit.parse(rows=rows)


# -- the per-launch rows of Muse, Grok and Antigravity --------------------------------

CONFIG_ROW = """
[config]
type = "list"
default = []
repeatable = true
doc = "A setting for this run, key=value."
fork = "copy"
flag = "-c"
modes = ["interactive", "single"]
"""


def resolved_launch(work: Path, harness: str, *, off_posture: bool = False,
                    brief: str | None = None, compaction: bool = True,
                    extra: tuple[str, ...] = (), **typed) -> Composition:
    found = presets.read(write(""))
    resolved = presets.resolve(
        presets.Request(typed={"harness": harness, **typed}, cwd=str(work),
                        off_posture=off_posture),
        presets=found, available=NONE)
    launch = {**resolved.values, catalog.EXTRA: extra} if extra else resolved.values
    return compose.compose(launch, ctx(mode=resolved.mode, brief=brief,
                                       chosen=frozenset(resolved.chosen),
                                       compaction_enabled=compaction))


def test_a_config_rows_items_compose_and_its_held_and_posture_keys_are_refused(
        monkeypatch, work):
    kit.install(monkeypatch, rows=CONFIG_ROW)
    monkeypatch.setitem(catalog.POSTURE_KEYS, "toy",
                        (("-c",), {"perm*": "permission_mode"}))
    monkeypatch.setitem(catalog.HELD_KEYS, "toy", (("-c",), ("keep*",)))
    monkeypatch.setitem(catalog.HELD_WORDS, "toy", ("held", "leave it out"))
    got = compose.compose(values(work, target="terminal", config=["a=1", 'b="x"']), ctx())
    assert got.argv[-4:] == ("-c", "a=1", "-c", 'b="x"')
    with pytest.raises(catalog.PostureKey) as caught:
        compose.compose(values(work, target="terminal", config=["a=1", "Perm.x=2"]), ctx())
    assert caught.value.row == "permission_mode" and caught.value.code == "owned"
    with pytest.raises(catalog.HeldValue):
        compose.compose(values(work, target="headless", config=["keep_it=0"]),
                        ctx(brief="go"))


def test_a_muse_config_row_composes_in_both_modes(work):
    got = resolved_launch(work, "muse", target="terminal", config=["model_verbosity=1"])
    assert got.argv[-2:] == ("-c", "model_verbosity=1")
    got = resolved_launch(work, "muse", target="headless", brief="go",
                          config=["a=1", 'b="x"'])
    assert got.mode == "exec" and got.argv[-4:] == ("-c", "a=1", "-c", 'b="x"')


def test_muse_takes_its_long_config_flag_as_the_row_and_passes_short_c_on():
    # As on Codex: the launcher's parser reads the long spelling, and -c passes on,
    # checked by the passed-on fence.
    parsed = catalog.parse(["--config", "a=1", "--config=b=2"], "muse")
    assert list(parsed.values["config"]) == ["a=1", "b=2"] and parsed.extra == ()
    parsed = catalog.parse(["-c", "a=1"], "muse")
    assert parsed.values.get("config") is None and parsed.extra == ("-c", "a=1")


@pytest.mark.parametrize(("items", "error", "row"), [
    (["permissions.x=1"], catalog.PostureKey, "permission_profile"),
    (["a=1", "Sandbox.x=1"], catalog.PostureKey, "disable_sandbox"),
    (["contributor_mode=false"], catalog.HeldValue, None),
])
def test_a_muse_config_item_is_fenced_as_a_passed_on_one(work, items, error, row):
    with pytest.raises(error) as caught:
        resolved_launch(work, "muse", target="terminal", config=items)
    assert caught.value.code == "owned"
    if row is not None:
        assert caught.value.row == row


def test_grok_takes_disallowed_tools_memory_and_minimal(work):
    got = resolved_launch(work, "grok", target="terminal",
                          disallowed_tools=["bash", "edit"], memory=False, minimal=True)
    argv = list(got.argv)
    assert argv[argv.index("--disallowed-tools") + 1] == "bash,edit"
    assert "--no-memory" in argv and "--minimal" in argv
    # File order: the tools rows, then the rendering row.
    assert argv.index("--disallowed-tools") < argv.index("--no-memory") < argv.index(
        "--minimal")
    headless = resolved_launch(work, "grok", target="headless", brief="go",
                               disallowed_tools=["bash"], memory=False)
    assert "--disallowed-tools" in headless.argv and "--no-memory" in headless.argv
    unset = resolved_launch(work, "grok", target="terminal")
    assert not {"--disallowed-tools", "--no-memory", "--minimal"} & set(unset.argv)


@pytest.mark.parametrize(("argv", "value"), [
    (["--no-memory"], False), (["--memory"], True), ([], None)])
def test_the_launcher_parses_grok_memory_both_ways(argv, value):
    parsed = catalog.parse(argv, "grok")
    assert parsed.values.get("memory") is value and parsed.extra == ()


def test_grok_takes_disallowed_tools_and_minimal_as_rows_not_passed_on_flags():
    parsed = catalog.parse(["--disallowed-tools", "bash", "--minimal"], "grok")
    assert list(parsed.values["disallowed_tools"]) == ["bash"]
    assert parsed.values["minimal"] is True and parsed.extra == ()


def test_an_antigravity_settings_row_is_posture_and_composes_with_off_posture(work):
    settings = '{"theme": "dark"}'
    with pytest.raises(presets.OffPosture):
        resolved_launch(work, "antigravity", target="terminal", settings=settings)
    got = resolved_launch(work, "antigravity", target="terminal", off_posture=True,
                          settings=settings)
    assert got.argv[-2:] == ("--settings", settings)
    unset = resolved_launch(work, "antigravity", target="terminal")
    assert "--settings" not in unset.argv


# -- the compaction control -------------------------------------------------------------

#: The words every Muse launch adds while compaction is off.
MUSE_CONTROL = ("-c", "context_compaction.soft_threshold=0.99",
                "-c", "context_compaction.hard_threshold=1.0")
TOY_CONTROL = catalog.CompactionControl(args=("--compact", "never"),
                                        env={"TOY_COMPACT": "100"})


def with_control(monkeypatch, cat: catalog.Catalog, **controls) -> None:
    """The toy catalog `cat` with a compaction control on the modes named in
    `controls`."""
    modes = {name: dataclasses.replace(mode, compaction_off=controls.get(name))
             for name, mode in cat.modes.items()}
    patched = dataclasses.replace(cat, modes=modes)
    real = catalog.load
    monkeypatch.setattr(catalog, "load",
                        lambda harness: patched if harness == "toy" else real(harness))


def test_compaction_off_composes_a_modes_control_and_drops_the_warning(
        monkeypatch, work, toy):
    with_control(monkeypatch, toy, interactive=TOY_CONTROL)
    got = compose.compose(values(work, target="terminal",
                                 off_posture=True, **{catalog.EXTRA: ["--verbose"]}),
                          ctx(compaction_enabled=False))
    # The control's words follow the rows and come before the flags passed on.
    assert list(got.argv) == ["toy", "--permission-mode", "default", "--cwd", str(work),
                              "--compact", "never", "--verbose"]
    assert got.env == {"MOXI_USAGE_CLI": "off", "MOXI_LAUNCHER_REQUEST": "r1",
                       "TOY_COMPACT": "100"}
    assert got.compaction_controlled and got.warnings == ()


def test_a_mode_without_a_control_keeps_the_warning(monkeypatch, work, toy):
    with_control(monkeypatch, toy, interactive=TOY_CONTROL)
    got = compose.compose(values(work, target="headless"),
                          ctx(brief="go", compaction_enabled=False))
    assert got.mode == "single" and not got.compaction_controlled
    assert "--compact" not in got.argv and "TOY_COMPACT" not in got.env
    assert got.warnings == ("compaction stays on: toy has no per-run control Moxi knows",)


def test_compaction_on_composes_a_controlled_mode_as_before(monkeypatch, work, toy):
    before = compose.compose(values(work, target="slot"), ctx(brief="go"))
    with_control(monkeypatch, toy, interactive=TOY_CONTROL)
    after = compose.compose(values(work, target="slot"), ctx(brief="go"))
    assert after == before and not after.compaction_controlled


@pytest.mark.parametrize(("target", "mode_name", "brief"), [
    ("terminal", "interactive", None), ("headless", "exec", "go")])
def test_compaction_off_moves_muses_thresholds_to_the_windows_edge(
        work, target, mode_name, brief):
    got = resolved_launch(work, "muse", target=target, brief=brief, compaction=False)
    assert got.mode == mode_name and got.compaction_controlled
    assert got.argv[-4:] == MUSE_CONTROL
    assert not [warning for warning in got.warnings if "compaction" in warning]
    on = resolved_launch(work, "muse", target=target, brief=brief)
    assert not on.compaction_controlled
    assert not [word for word in on.argv if "context_compaction" in word]
    assert got.argv[:-4] == on.argv


@pytest.mark.parametrize("harness", ["antigravity", "grok"])
def test_a_harness_with_no_proven_control_keeps_the_warning(work, harness):
    got = resolved_launch(work, harness, target="terminal", compaction=False)
    assert not got.compaction_controlled
    assert got.warnings[-1] == (
        f"compaction stays on: {harness} has no per-run control Moxi knows")
    assert got.argv == resolved_launch(work, harness, target="terminal").argv


@pytest.mark.parametrize(("config", "extra"), [
    (["context_compaction.hard_threshold=0.5"], ()),
    (["a=1", " context_compaction.soft_threshold =0.5"], ()),
    ([], ("-c", "context_compaction.soft_threshold=0.5")),
    ([], ("--config=context_compaction.hard_threshold=0.5",)),
])
def test_a_key_the_control_sets_is_refused_while_compaction_is_off(work, config, extra):
    with pytest.raises(plain.CompactionKey) as caught:
        resolved_launch(work, "muse", target="terminal", config=config, extra=extra,
                        compaction=False)
    assert caught.value.code == "compaction-off" and caught.value.row == "config"
    assert "compaction.enabled true" in caught.value.hint
    # With compaction on, the setting is the user's to make.
    got = resolved_launch(work, "muse", target="terminal", config=config, extra=extra)
    assert not got.compaction_controlled


@pytest.mark.parametrize("extra", [
    ("--context-compaction-hard-threshold", "0.5"),
    ("--context-compaction-hard-threshold=0.5",),
    ("--context-compaction-soft-threshold", "0.5"),
    ("--context-compaction-soft-threshold=0.5",),
])
def test_a_dedicated_flag_for_a_controlled_key_is_refused(work, extra):
    with pytest.raises(plain.CompactionKey) as caught:
        resolved_launch(work, "muse", target="headless", brief="go", extra=extra,
                        compaction=False)
    assert caught.value.code == "compaction-off" and caught.value.row == "config"
    assert "compaction.enabled true" in caught.value.hint
    # With compaction on, the setting is the user's to make.
    got = resolved_launch(work, "muse", target="headless", brief="go", extra=extra)
    assert not got.compaction_controlled


def test_other_muse_settings_pass_beside_the_control(work):
    strategy = 'context_compaction.strategy="summary-preserved-suffix/v1"'
    got = resolved_launch(work, "muse", target="terminal", compaction=False,
                          config=[strategy])
    assert got.compaction_controlled and got.argv[-4:] == MUSE_CONTROL
    assert ("-c", strategy) == got.argv[-6:-4]


def test_config_items_reads_both_spellings():
    words = ["-c", "a=1", "--config=b=2", "--config", "c=3", "-x", "d=4", "-c"]
    assert plain.config_items(("-c", "--config"), words) == ["a=1", "b=2", "c=3"]
