"""An off row follows the copy that the harness can read."""

from __future__ import annotations

import json
from pathlib import Path

import loadout_kit as kit
import pytest
from moxi_dev.testing import toml_string

from moxi import paths

from moxi_loadout import doctor, harness, install, ledger


@pytest.fixture
def loadout(loadout_dir, monkeypatch):
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    kit.use_grok()
    kit.use_pi()
    return kit.configure(loadout_dir)


def _row(out, kind, name, harness_name="grok"):
    return next(row for row in out.rows if (row.kind, row.name, row.harness, row.state)
                == (kind, name, harness_name, "off"))


def test_raw_agent_still_runs_after_disable(loadout):
    kit.agent(loadout / "agents" / "denier.md", "denier", "disallowedTools: Bash, Write\n")
    item = '[agent.denier]\nharnesses = ["claude", "grok"]\n'
    kit.manifest(loadout, '[user]\nagents = ["denier"]\n' + item)
    assert install.install().code == 0
    kit.manifest(loadout, '[user]\nagents = ["denier"]\ndisabled = ["agent:denier@grok"]\n'
                          + item)
    out = install.install()
    assert out.code == 0
    status = install.status()
    reason = _row(out, "agent", "denier").reason
    assert reason == _row(status, "agent", "denier").reason
    assert str(paths.home() / ".claude" / "agents" / "denier.md") in reason
    assert "every tool" in reason
    assert '"denier" = false under [subagents.toggle]' in reason
    assert not _row(status, "agent", "denier").needs_you
    assert any(r.state == "off" and reason in r.detail for r in doctor.rows())
    assert reason in {r["reason"] for r in status.as_json()["rows"]}

    config = harness.home("grok") / "config.toml"
    config.write_text("[compat.claude]\nagents = false\n", encoding="utf-8")
    assert _row(install.status(), "agent", "denier").reason == reason
    config.write_text("[subagents.toggle]\ndenier = false\n", encoding="utf-8")
    assert _row(install.status(), "agent", "denier").reason == "disabled"
    config.write_text("[bad", encoding="utf-8")
    assert _row(install.status(), "agent", "denier").reason == "disabled"
    config.unlink()
    kit.manifest(loadout, '[user]\nagents = ["denier"]\ndisabled = ["agent:denier@*"]\n' + item)
    assert _row(install.install(), "agent", "denier").reason == "disabled"
    kit.manifest(loadout, '[user]\nagents = ["denier"]\n' + item)
    assert all(r.state == "ok" for r in install.install().rows)


@pytest.mark.parametrize(("harness_name", "hint"), [
    ("codex", "[[skills.config]]"),
    ("grok", 'disabled = ["review"] under [skills]'),
    ("opencode", "OPENCODE_DISABLE_EXTERNAL_SKILLS=1"),
    ("pi", "--no-skills"),
])
def test_project_shared_skill_off_row(loadout, harness_name, hint, tmp_path, monkeypatch):
    root = tmp_path / "app"
    skill = kit.skill(root / ".agents" / "skills", "review") / "SKILL.md"
    kit.manifest(loadout, f'[project.{toml_string(root)}]\nskills = ["review"]\n'
                          f'disabled = ["skill:review@{harness_name}"]\n'
                          f'[skill.review]\nharnesses = ["{harness_name}"]\n')
    out = install.status()
    reason = _row(out, "skill", "review", harness_name).reason
    assert out.code == 0
    assert str(skill) in reason and hint in reason
    if harness_name == "grok":
        config = harness.home("grok") / "config.toml"
        config.write_text('[skills]\ndisabled = ["review"]\n', encoding="utf-8")
    elif harness_name == "opencode":
        monkeypatch.setenv("OPENCODE_DISABLE_EXTERNAL_SKILLS", "true")
    elif harness_name == "codex":
        config = root / ".codex" / "config.toml"
        config.parent.mkdir()
        config.write_text(f"[[skills.config]]\npath = {toml_string(skill)}\nenabled = false\n",
                          encoding="utf-8")
    else:
        skill.unlink()
    assert _row(install.status(), "skill", "review", harness_name).reason == "disabled"


def test_a_user_skill_is_reported_whether_loadout_or_you_placed_it(loadout, tmp_path, monkeypatch):
    kit.skill(loadout / "skills", "review")
    kit.manifest(loadout, '[user]\nskills = ["review"]\ndisabled = ["skill:review@grok"]\n'
                          '[skill.review]\nharnesses = ["claude", "grok"]\n')
    out = install.install()
    assert out.code == 0
    reason = _row(out, "skill", "review").reason
    assert 'disabled = ["review"] under [skills]' in reason
    monkeypatch.setenv("GROK_CLAUDE_SKILLS_ENABLED", "false")
    assert _row(install.status(), "skill", "review").reason == "disabled"
    monkeypatch.delenv("GROK_CLAUDE_SKILLS_ENABLED")
    config = harness.home("grok") / "config.toml"
    config.write_text("[compat.claude]\nskills = false\n", encoding="utf-8")
    assert _row(install.status(), "skill", "review").reason == "disabled"
    config.unlink()
    kit.manifest(loadout, '[user]\nskills = ["review"]\ndisabled = ["skill:review@grok", '
                          '"skill:review@claude"]\n[skill.review]\nharnesses = ["claude", "grok"]\n')
    install.install()
    hand = kit.skill(paths.home() / ".claude" / "skills", "review")
    assert str(hand / "SKILL.md") in _row(install.status(), "skill", "review").reason
    (hand / "SKILL.md").unlink()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "elsewhere"))
    kit.manifest(loadout, '[user]\nskills = ["review"]\ndisabled = ["skill:review@grok"]\n'
                          '[skill.review]\nharnesses = ["claude", "grok"]\n')
    assert _row(install.install(), "skill", "review").reason == "disabled"


@pytest.mark.parametrize("project", [False, True], ids=["user", "project"])
def test_grok_reads_only_the_first_skill_copy_and_disables_every_copy(loadout, tmp_path, project):
    root = tmp_path / "app" if project else paths.home()
    grok_dir = root / ".grok" if project else harness.home("grok")
    scope = f"project.{toml_string(root)}" if project else "user"
    kit.skill(loadout / "skills", "review")
    kit.manifest(loadout, f'[{scope}]\nskills = ["review"]\ndisabled = ["skill:review@grok"]\n'
                          '[skill.review]\nharnesses = ["grok"]\n')
    config = harness.home("grok") / "config.toml"
    files = [kit.skill(parent / "skills", "review") / "SKILL.md"
             for parent in (root / ".claude", root / ".agents", grok_dir)]
    custom_dir = files[-1].parent.rename(grok_dir / "skills" / "custom")
    files[-1] = custom_dir / "SKILL.md"
    for file in reversed(files):
        reason = _row(install.status(), "skill", "review").reason
        when = " in a trusted project" if project else ""
        assert reason == (
            f"disabled. Grok still reads a skill of this name at {file}{when}. "
            'To hide this skill, set disabled = ["review"] under [skills] in Grok\'s config.toml.'
        )
        config.write_text('[skills]\ndisabled = ["review"]\n', encoding="utf-8")
        assert _row(install.status(), "skill", "review").reason == "disabled"
        config.unlink()
        file.unlink()
    assert _row(install.status(), "skill", "review").reason == "disabled"


@pytest.mark.parametrize(("harness_name", "places"), [
    ("codex", (".agents",)),
    ("opencode", (".agents", ".claude")),
    ("pi", (".agents",)),
])
def test_other_harnesses_report_each_shared_user_skill_of_that_name(loadout, harness_name, places):
    kit.skill(loadout / "skills", "review")
    kit.manifest(loadout, '[user]\nskills = ["review"]\n'
                          f'disabled = ["skill:review@{harness_name}"]\n'
                          f'[skill.review]\nharnesses = ["{harness_name}"]\n')
    files = [kit.skill(paths.home() / part / "skills", "review") / "SKILL.md" for part in places]
    own = kit.skill(harness.home(harness_name) / "skills", "review") / "SKILL.md"
    reason = _row(install.status(), "skill", "review", harness_name).reason
    assert all(reason.count(str(file)) == 1 for file in files)
    assert str(own) not in reason


@pytest.mark.parametrize("link_skill_dir", [False, True], ids=["file-link", "folder-link"])
def test_grok_skill_ignore_resolves_skill_dir_and_keeps_file_name(loadout, tmp_path, link_skill_dir):
    root = tmp_path / "app"
    kit.skill(loadout / "skills", "review")
    kit.manifest(loadout, f'[project.{toml_string(root)}]\nskills = ["review"]\n'
                          'disabled = ["skill:review@grok"]\n'
                          '[skill.review]\nharnesses = ["grok"]\n')
    file = kit.skill(tmp_path / "file-source", "review") / "SKILL.md"
    seen_dir = root / ".claude" / "skills" / "review"
    skill_dir = tmp_path / "folder-source" if link_skill_dir else seen_dir
    skill_dir.mkdir(parents=True)
    try:
        (skill_dir / "SKILL.md").symlink_to(file)
        if link_skill_dir:
            seen_dir.parent.mkdir(parents=True)
            seen_dir.symlink_to(skill_dir, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"cannot make a skill link: {exc}")

    config = harness.home("grok") / "config.toml"
    for ignored in (file.parent, file):
        config.write_text(f"[skills]\nignore = [{toml_string(ignored)}]\n", encoding="utf-8")
        assert str(seen_dir / "SKILL.md") in _row(install.status(), "skill", "review").reason
    for ignored in (seen_dir, seen_dir / "SKILL.md", skill_dir):
        config.write_text(f"[skills]\nignore = [{toml_string(ignored)}]\n", encoding="utf-8")
        assert _row(install.status(), "skill", "review").reason == "disabled"


def test_borrowed_permission_decisions_follow_import_switch_and_actual_entries(loadout):
    kit.manifest(loadout, """
        [user]
        permissions = ["git"]
        disabled = ["permissions:git@grok"]
        [permissions.git]
        harnesses = ["claude", "grok"]
        allow = [{ shell = ["git", "status"] }]
        deny = [{ shell = ["git", "push"] }]
    """)
    assert install.install().code == 0
    reason = _row(install.status(), "permissions", "git").reason
    assert "allow and deny rules" in reason
    assert "no switch for Claude's deny or ask rules" in reason
    assert "imported = true" in reason
    (harness.home("grok") / "config.toml").write_text(
        "[claude_compat]\nimported = true\n", encoding="utf-8")
    reason = _row(install.status(), "permissions", "git").reason
    assert "deny rules" in reason
    assert "allow rules" not in reason
    harness.settings_file("claude").write_text('{"permissions": {"deny": ["Bash(other:*)"]}}',
                                              encoding="utf-8")
    assert _row(install.status(), "permissions", "git").reason == "disabled"


def test_borrowed_server_requires_the_matching_entry_on_disk(loadout, monkeypatch):
    kit.manifest(loadout, """
        [user]
        mcp = ["docs"]
        disabled = ["mcp:docs@grok"]
        [mcp.docs]
        harnesses = ["claude", "grok"]
        command = "docs-mcp"
    """)
    server = {"type": "stdio", "command": "docs-mcp", "args": [], "env": {}}
    card = Path(harness.claude_json())
    card.write_text(json.dumps({"mcpServers": {"docs": server}}), encoding="utf-8")
    data = ledger.read()
    data["entries"] = [{"item": "mcp:docs", "harness": "claude", "file": str(card),
                        "kind": "mcp", "key": ["mcpServers", "docs"],
                        "written": server, "sent": server, "prior": False}]
    ledger.write(data)
    status = install.status()
    assert status.code == 0, status.text()
    assert "GROK_CLAUDE_MCPS_ENABLED=false" in _row(status, "mcp", "docs").reason
    monkeypatch.setenv("GROK_CLAUDE_MCPS_ENABLED", "false")
    assert _row(install.status(), "mcp", "docs").reason == "disabled"
    monkeypatch.setenv("GROK_CLAUDE_MCPS_ENABLED", "true")
    config = harness.home("grok") / "config.toml"
    config.write_text("[claude_compat]\nimported = true\n", encoding="utf-8")
    assert _row(install.status(), "mcp", "docs").reason == "disabled"
    config.unlink()
    card.write_text(json.dumps({"mcpServers": {"docs": {"command": "other"}}}), encoding="utf-8")
    assert _row(install.status(), "mcp", "docs").reason == "disabled"
