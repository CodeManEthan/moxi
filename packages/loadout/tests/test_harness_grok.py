"""Grok's part of loadout: its folder, who gets what there, and what it reads of Claude's."""

from __future__ import annotations

from pathlib import Path

import loadout_kit as kit
import pytest
from moxi_dev.testing import toml_string

from moxi_loadout import borrowed, harness, install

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


def _guard_reason(loadout: Path, extra: str = "") -> str:
    kit.use_grok()
    kit.manifest(loadout, f'[user]\nhooks = ["guard"]\n{extra}{GUARD}')
    first = _rows(install.install())["hook", "guard", "user"]
    again = _rows(install.status())["hook", "guard", "user"]
    assert first.state == again.state == "off"
    assert first.reason == again.reason
    return again.reason


def test_a_hook_says_that_grok_runs_claudes_copy(loadout):
    assert _guard_reason(loadout).endswith(
        "but grok runs the copy in claude's settings.json by itself")


def test_a_hook_claude_doesnt_have_is_only_off(loadout):
    assert "by itself" not in _guard_reason(loadout, 'disabled = ["hook:guard@claude"]\n')


def test_a_claude_home_elsewhere_isnt_groks_to_read(loadout, tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude-elsewhere"))
    assert "by itself" not in _guard_reason(loadout)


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
