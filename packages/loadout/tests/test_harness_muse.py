"""Muse's own files and the copies it reads from other harnesses."""

from __future__ import annotations

import json

import loadout_kit as kit
import pytest

from moxi import paths

from moxi_loadout import borrowed, harness, install


@pytest.fixture
def loadout(loadout_dir):
    kit.configure(loadout_dir)
    kit.skill(loadout_dir / "skills", "review")
    kit.skill(loadout_dir / "skills", "deploy")
    return loadout_dir


def _settings(data):
    path = harness.home("muse") / "settings.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"schema_version": 1, **data}), encoding="utf-8")
    return path


def _rows(outcome):
    return {(r.kind, r.name): r for r in outcome.rows if r.harness == "muse"}


def test_muse_is_present_only_with_files_it_uses_or_already_has(loadout):
    kit.manifest(loadout, '[user]\nskills = ["review", "deploy"]\n'
                          '[skill.review]\nharnesses = ["muse"]\n')
    target = harness.home("muse") / "skills" / "review"
    first = install.install()
    assert set(_rows(first)) == {("skill", "review")}
    assert kit.placed(target, loadout / "skills" / "review")
    assert not harness.present(["muse"])
    _settings({})
    assert harness.present(["muse"]) == ["muse"]
    assert _rows(install.install())["skill", "deploy"].state == "ok"


def test_without_muse_loadout_leaves_its_home_absent(loadout):
    kit.manifest(loadout, '[user]\nskills = ["review"]\n')
    assert not _rows(install.install())
    assert not harness.home("muse").exists()


def test_muse_keeps_its_own_skill_even_when_claude_has_a_copy(loadout):
    _settings({})
    kit.manifest(loadout, '[user]\nskills = ["review"]\n')
    assert _rows(install.install())["skill", "review"].state == "ok"
    for name in ("claude", "muse"):
        assert kit.placed(harness.home(name) / "skills" / "review", loadout / "skills" / "review")


def test_muse_blocks_a_skill_without_description(loadout):
    source = loadout / "skills" / "review" / "SKILL.md"
    source.write_text("---\nname: review\n---\nBody\n", encoding="utf-8")
    kit.manifest(loadout, '[user]\nskills = ["review"]\n[skill.review]\nharnesses = ["muse"]\n')
    row = _rows(install.install())["skill", "review"]
    assert row.state == "blocked"
    assert "Add one" in row.reason and str(source) in row.reason
    assert not (harness.home("muse") / "skills" / "review").exists()


def test_muse_hides_a_native_skill_by_the_vendor_key_and_keeps_its_placement(loadout):
    key = "$CONFIG_DIR/skills/review/SKILL.md"
    settings = _settings({"skills": {"activation": {"user": {key: "off"}}}})
    before = settings.read_bytes()
    kit.manifest(loadout, '[user]\nskills = ["review"]\n[skill.review]\nharnesses = ["muse"]\n')
    for result in (install.install(), install.status()):
        row = _rows(result)["skill", "review"]
        assert row.state == "off"
        assert key in row.reason
    assert settings.read_bytes() == before
    assert kit.placed(harness.home("muse") / "skills" / "review", loadout / "skills" / "review")


def test_muse_names_only_the_selected_borrowed_skill(loadout, monkeypatch, tmp_path):
    kit.manifest(loadout, '[user]\nskills = ["review"]\ndisabled = ["skill:review@muse"]\n'
                          '[skill.review]\nharnesses = ["muse"]\n')
    default_claude = paths.home() / ".claude"
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex"))
    claude = kit.skill(default_claude / "skills", "review") / "SKILL.md"
    codex = kit.skill(harness.codex_home() / "skills", "review") / "SKILL.md"
    shared = kit.skill(paths.home() / ".agents" / "skills", "review") / "SKILL.md"
    key = "$HOME/.agents/skills/review/SKILL.md"
    _settings({"skills": {"activation": {"user": {
        str(shared): "off", "~/.agents/skills/review/SKILL.md": "off",
        "$HOME/.claude/skills/review/SKILL.md": "off",
    }}}})
    reason = _rows(install.status())["skill", "review"].reason
    assert str(shared) in reason and key in reason and "other copies" in reason
    assert str(claude) not in reason and str(codex) not in reason

    _settings({"skills": {"activation": {"user": {key: "off"}}}})
    assert _rows(install.status())["skill", "review"].reason == "disabled"

    shared.unlink()
    assert str(claude) in _rows(install.status())["skill", "review"].reason
    claude.unlink()
    reason = _rows(install.status())["skill", "review"].reason
    assert str(codex) in reason and "$CODEX_HOME/skills/review/SKILL.md" in reason

    _settings({"context": {"foreign_personal_skills": False}})
    assert _rows(install.status())["skill", "review"].reason == "disabled"
    assert {rule.path for rule in borrowed.sources("muse", "skill", project=True)} == {
        ".agents/skills", ".claude/skills", ".codex/skills",
    }
    assert {rule.path for rule in borrowed.sources("muse", "skill")} == {"~/.agents/skills"}
    assert borrowed.sources("muse", "global")
    _settings({"context": {"foreign_personal_rules": False}})
    assert not borrowed.sources("muse", "global")
