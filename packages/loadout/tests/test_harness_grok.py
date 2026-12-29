"""Grok's part of loadout: its folder, who gets what there, and what it reads of Claude's."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import loadout_kit as kit
import pytest
from moxi_dev.testing import toml_string

from moxi_loadout import borrowed, harness, hook_files, install, stores

GUARD = '[hook.guard]\nevent = "PreToolUse"\nmatcher = "Bash"\ncommand = "guard"\n'


@pytest.fixture
def loadout(loadout_dir):
    kit.configure(loadout_dir)
    kit.skill(loadout_dir / "skills", "review")
    kit.skill(loadout_dir / "skills", "deploy")
    return loadout_dir


def _rows(outcome, name: str = "grok") -> dict:
    return {(r.kind, r.name, r.scope): r for r in outcome.rows if r.harness == name}


def _config(text: str) -> None:
    path = harness.home("grok") / "config.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_grok_gets_skills_in_its_home_and_in_a_project(loadout, tmp_path, monkeypatch):
    home, project = tmp_path / "grok", tmp_path / "app"
    project.mkdir()
    monkeypatch.setenv("GROK_HOME", str(home))
    kit.use_grok()
    kit.manifest(loadout, f'[user]\nskills = ["review"]\n'
                          f'[project.{toml_string(project)}]\nskills = ["deploy"]\n')
    outcome = install.install()
    assert outcome.code == 0, outcome.text()
    assert kit.placed(home / "skills" / "review", loadout / "skills" / "review")
    assert kit.placed(project / ".grok" / "skills" / "deploy", loadout / "skills" / "deploy")
    assert {r.state for r in _rows(outcome).values()} == {"ok"}


def test_without_grok_nothing_is_made_for_it(loadout):
    kit.manifest(loadout, '[user]\nskills = ["review"]\n')
    outcome = install.install()
    assert not _rows(outcome)
    assert not harness.home("grok").exists()


def test_loadouts_own_things_are_no_sign_of_grok(loadout):
    kit.manifest(loadout, '[user]\nskills = ["review", "deploy"]\n'
                          '[skill.review]\nharnesses = ["grok"]\n')
    outcome = install.install()
    assert set(_rows(outcome)) == {("skill", "review", "user")}
    assert not _rows(install.status()).get(("skill", "deploy", "user"))


def test_a_hook_of_turns_shows_grok(loadout):
    hooks = harness.home("grok") / "hooks"
    hooks.mkdir(parents=True)
    (hooks / "moxi-turns.json").write_text("{}\n", encoding="utf-8")
    kit.manifest(loadout, '[user]\nskills = ["review"]\n')
    assert _rows(install.install())["skill", "review", "user"].state == "ok"


def test_the_users_own_row_wins(loadout, tmp_path):
    from moxi import config

    elsewhere = tmp_path / "elsewhere"
    config.add_item("moxi", "harnesses", {"name": "grok", "skills": str(elsewhere)}, by="test")
    kit.use_grok()
    kit.manifest(loadout, '[user]\nskills = ["review"]\n')
    outcome = install.install()
    assert outcome.code == 0, outcome.text()
    assert kit.placed(elsewhere / "review", loadout / "skills" / "review")
    assert not (harness.home("grok") / "skills").exists()


def _guard(loadout: Path, extra: str = "") -> None:
    kit.manifest(loadout, f'[user]\nhooks = ["guard"]\n{extra}{GUARD}')


def _json(path: Path) -> dict:
    return json.loads(path.read_bytes())


def _group(path: Path, event: str = "PreToolUse") -> dict:
    group, = _json(path)["hooks"][event]
    return group


@pytest.mark.parametrize("separate", ["switch", "home", "disabled"])
def test_grok_gets_the_runner_when_it_cannot_run_claudes_group(loadout, tmp_path, monkeypatch,
                                                              separate):
    kit.use_grok()
    if separate == "switch":
        _config("[compat.claude]\nhooks = false\n")
    if separate == "home":
        monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude-elsewhere"))
    _guard(loadout, 'disabled = ["hook:guard@claude"]\n' if separate == "disabled" else "")
    outcome = install.install()
    assert outcome.code == 0, outcome.text()
    grok = _group(harness.home("grok") / hook_files.GROK_FILE)
    runner, *args = hook_files.invocation("guard")
    assert grok == {"hooks": [{"type": "command", "command": runner, "args": args,
                               "timeout": 601}]}
    assert _json(stores.hooks_path()) == {"hooks": {"guard": {
        "command": "guard", "event": "PreToolUse", "matcher": "Bash", "timeout": 600}},
        "rules": {}}
    claude = harness.settings_file("claude")
    if separate == "disabled":
        assert not claude.exists()
    else:
        assert _group(claude)["hooks"] == [{"type": "command", "command": "guard"}]


def test_a_borrowed_claude_hook_is_replaced_where_it_stands(loadout):
    _guard(loadout)
    assert install.install().code == 0
    claude = harness.settings_file("claude")
    codex = harness.settings_file("codex")
    before = claude.read_bytes()
    codex_before = codex.read_bytes()
    assert not harness.home("grok").exists()
    assert not stores.hooks_path().exists()
    other = {"matcher": "Read", "hooks": [{"type": "command", "command": "other"}]}
    settings = _json(claude)
    settings["hooks"]["PreToolUse"].insert(0, other)
    claude.write_text(json.dumps(settings), encoding="utf-8")
    hooks = kit.use_grok().parent / "hooks"
    hooks.mkdir()
    turns = hooks / "moxi-turns.json"
    turns.write_bytes(b"{}\n")
    outcome = install.install()
    assert outcome.code == 0, outcome.text()
    actual = _json(claude)["hooks"]["PreToolUse"]
    assert len(actual) == 2 and actual[0] == other
    assert actual[1]["matcher"] == "Bash"
    handler, = actual[1]["hooks"]
    grok = _group(hooks / "moxi-loadout.json")
    assert handler["command"] == grok["hooks"][0]["command"]
    assert "timeout" not in handler
    assert codex.read_bytes() == codex_before
    assert turns.read_bytes() == b"{}\n"
    if sys.platform == "win32":
        assert handler["command"] == "guard" and grok["matcher"] == "Bash"
        assert not stores.hooks_path().exists()
        assert _rows(install.status())["hook", "guard", "user"].state == "partly"
    else:
        assert handler["command"] == hook_files.shared_command("guard", hook_files.invocation("guard"))
        assert hook_files.plain_command(handler["command"]) == "guard"
        assert _rows(install.status())["hook", "guard", "user"].state == "ok"
        assert stores.hooks_path().is_file()
    assert b'"command": "guard"' in before
    files = [claude, codex, turns, hooks / "moxi-loadout.json"]
    if stores.hooks_path().exists():
        files.append(stores.hooks_path())
    existing = [(p.read_bytes(), p.stat().st_mtime_ns) for p in files]
    assert install.install().code == 0
    assert [(p.read_bytes(), p.stat().st_mtime_ns) for p in files] == existing


@pytest.mark.parametrize("changed", [False, True])
def test_grok_respects_a_claude_group_loadout_cannot_wrap(loadout, changed):
    _guard(loadout)
    claude = harness.settings_file("claude")
    if changed:
        assert install.install().code == 0
        edited = _json(claude)
        edited["hooks"]["PreToolUse"][0]["hooks"][0]["statusMessage"] = "Wait"
    else:
        claude.parent.mkdir(parents=True, exist_ok=True)
        edited = {"hooks": {"PreToolUse": [
            {"matcher": "Bash", "hooks": [{"type": "command", "command": "guard"}]},
        ]}}
    claude.write_text(json.dumps(edited), encoding="utf-8")
    before = claude.read_bytes()
    kit.use_grok()
    install.install()
    assert claude.read_bytes() == before
    status = install.status()
    assert _rows(status)["hook", "guard", "user"].state == "partly"
    if changed:
        assert not (harness.home("grok") / hook_files.GROK_FILE).exists()
    else:
        assert _group(harness.home("grok") / hook_files.GROK_FILE)["hooks"][0]["command"] == "guard"
    assert not stores.hooks_path().exists()


def test_bad_claude_settings_block_the_grok_copy(loadout):
    _guard(loadout)
    kit.use_grok()
    claude = harness.settings_file("claude")
    claude.parent.mkdir(parents=True)
    claude.write_bytes(b'{"hooks": 1}\n')
    install.install()
    row = _rows(install.status())["hook", "guard", "user"]
    assert row.state == "blocked" and "Claude's settings" in row.reason
    assert not (harness.home("grok") / hook_files.GROK_FILE).exists()
    assert claude.read_bytes() == b'{"hooks": 1}\n'


@pytest.mark.parametrize(("event", "matcher", "native", "timeout_s"), [
    ("PreToolUse", "Edit|Write", None, 600),
    ("PreToolUse", "mcp__srv__.*", None, 600),
    ("SessionStart", "startup|resume", "load|new", 600),
    ("SessionEnd", "", None, 1.5),
    ("Stop", "Bash", None, 600),
])
def test_grok_matchers_and_timeouts(loadout, event, matcher, native, timeout_s):
    kit.use_grok()
    kit.manifest(loadout, f'[user]\nhooks = ["guard"]\n[hook.guard]\nevent = "{event}"\n'
                          f'matcher = "{matcher}"\ncommand = "guard"\nharnesses = ["grok"]\n')
    assert install.install().code == 0
    group = _group(harness.home("grok") / hook_files.GROK_FILE, event)
    assert group.get("matcher") == native
    assert group["hooks"][0]["timeout"] > timeout_s
    assert _json(stores.hooks_path())["hooks"]["guard"]["timeout"] == timeout_s


@pytest.mark.skipif(sys.platform == "win32", reason="only POSIX shells use the shared command")
@pytest.mark.parametrize("shell", [name for name in ("sh", "bash", "zsh") if shutil.which(name)])
@pytest.mark.parametrize("executable", [True, False])
def test_claudes_shell_keeps_stdio_and_exit_with_the_shared_command(tmp_path, shell, executable):
    runner = tmp_path / "rún 'guard; here"
    if executable:
        runner.write_text("#!/bin/sh\nexit 37\n", encoding="utf-8")
        runner.chmod(0o755)
    command = 'read -r word; printf "%s\\n" "$word"; printf error >&2\nexit 2 # a comment'
    wrapped = hook_files.shared_command(command, [
        str(runner), "grok", str(tmp_path / "tablè ' ; file"), "guard",
    ])
    assert hook_files.plain_command(wrapped) == command
    env = {key: value for key, value in os.environ.items() if key != "GROK_HOOK_NAME"}
    for text in (command, wrapped):
        result = subprocess.run([shell, "-c", text], input="héllo\n".encode(), env=env,
                                capture_output=True, check=False)
        assert (result.returncode, result.stdout, result.stderr) == (
            2, "héllo\n".encode(), b"error")


@pytest.mark.parametrize(("config", "variable", "reads"), [
    ("", None, True),
    ("[compat.claude]\nhooks = false\n", None, False),
    ("[compat.claude]\nhooks = false\n", "1", True),
    ("[compat.claude]\nhooks = false\n", "maybe", False),
    ("", "FALSE", False),
    ("", "off", False),
    ("", "maybe", True),
    ("[claude_compat]\nimported = true\n", "1", False),
    ("not toml", None, True),
])
def test_groks_switch_for_claudes_hooks(config, variable, reads, monkeypatch):
    _config(config)
    if variable is not None:
        monkeypatch.setenv("GROK_CLAUDE_HOOKS_ENABLED", variable)
    assert bool(borrowed.read_by("grok", "hook")) is reads


def test_only_what_the_table_names_is_borrowed():
    assert borrowed.read_by("codex", "hook") is None
    assert borrowed.read_by("sample", "hook") is None
