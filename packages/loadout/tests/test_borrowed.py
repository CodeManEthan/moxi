"""An off row follows the copy that the harness can read."""

from __future__ import annotations

import json
import tomllib
from collections import Counter
from pathlib import Path

import loadout_kit as kit
import pytest
from moxi_dev.testing import toml_string

from moxi import paths

from moxi_loadout import convert, doctor, harness, install, ledger


@pytest.fixture
def loadout(loadout_dir, monkeypatch):
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.delenv("GROK_SUBAGENTS", raising=False)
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


@pytest.mark.parametrize("placed", [False, True], ids=["project-owned", "loadout-placed"])
def test_grok_reads_the_project_claude_agent_until_the_agent_is_toggled(loadout, tmp_path, placed):
    root = tmp_path / "app"
    root.mkdir()
    target = root / ".claude" / "agents" / "denier.md"
    if placed:
        kit.agent(loadout / "agents" / "denier.md", "denier", "disallowedTools: Bash, Write\n")
    else:
        target = kit.agent(target.with_name("local.md"), "denier", "disallowedTools: Bash, Write\n")
    user = kit.agent(harness.home("grok") / "agents" / "denier.md", "denier",
                     "tools: [read_file]\n")
    kit.manifest(loadout, f'[project.{toml_string(root)}]\nagents = ["denier"]\n'
                          'disabled = ["agent:denier@grok"]\n'
                          '[agent.denier]\nharnesses = ["claude", "grok"]\n')
    out = install.install() if placed else install.status()
    reason = _row(out, "agent", "denier").reason
    assert target.is_file()
    assert user.is_file()
    assert f"Grok still reads the raw Claude agent at {target}." in reason
    assert str(user) not in reason
    assert "every tool" in reason
    assert "trusted" not in reason
    assert '"denier" = false under [subagents.toggle]' in reason
    config = harness.home("grok") / "config.toml"
    config.write_text("[subagents.toggle]\ndenier = false\n", encoding="utf-8")
    assert _row(install.status(), "agent", "denier").reason == "disabled"


@pytest.mark.parametrize("project", [False, True], ids=["user", "project"])
def test_grok_names_its_own_agent_when_it_takes_precedence(loadout, tmp_path, project):
    root = tmp_path / "app" if project else paths.home()
    own_dir = root / ".grok" if project else harness.home("grok")
    scope = f"project.{toml_string(root)}" if project else "user"
    kit.agent(loadout / "agents" / "denier.md", "denier", "disallowedTools: Bash\n")
    kit.manifest(loadout, f'[{scope}]\nagents = ["denier"]\ndisabled = ["agent:denier@grok"]\n'
                          '[agent.denier]\nharnesses = ["claude", "grok"]\n')
    assert install.install().code == 0
    claude = root / ".claude" / "agents" / "denier.md"
    own = kit.agent(own_dir / "agents" / "different.md", "denier", "tools: [read_file]\n")
    reason = _row(install.status(), "agent", "denier").reason
    assert f"Grok still reads an agent of this name at {own}." in reason
    assert str(claude) not in reason
    assert "every tool" not in reason
    assert '"denier" = false under [subagents.toggle]' in reason
    config = harness.home("grok") / "config.toml"
    config.write_text("[subagents.toggle]\ndenier = false\n", encoding="utf-8")
    assert _row(install.status(), "agent", "denier").reason == "disabled"


def test_grok_prefers_project_agents_to_user_agents(loadout, tmp_path, monkeypatch):
    root = tmp_path / "app"
    home = paths.home()
    grok_dir = tmp_path / "grok-home"
    monkeypatch.setenv("GROK_HOME", str(grok_dir))
    kit.use_grok()
    kit.manifest(loadout, f'[project.{toml_string(root)}]\nagents = ["denier"]\n'
                          'disabled = ["agent:denier@grok"]\n'
                          '[agent.denier]\nharnesses = ["grok"]\n')
    for base in (root, home):
        kit.agent(base / ".agents" / "agents" / "shared.md", "denier")
    places = (
        (root / ".grok", "project-native", "tools: [read_file]\n", False),
        (root / ".claude", "project-raw", "disallowedTools: Bash\n", True),
        (grok_dir, "grok-home", "tools: [glob]\n", False),
        (home / ".grok", "user-native", "tools: [search]\n", False),
        (home / ".claude", "user-raw", "disallowedTools: Write\n", True),
    )
    files = [kit.agent(base / "agents" / f"{label}.md", "denier", fields)
             for base, label, fields, _ in places]
    for file, (*_, raw) in zip(files, places, strict=True):
        reason = _row(install.status(), "agent", "denier").reason
        copy = "the raw Claude agent" if raw else "an agent of this name"
        assert reason.startswith(f"disabled. Grok still reads {copy} at {file}.")
        assert ("every tool" in reason) is raw
        assert file.is_file()
        file.unlink()
    assert _row(install.status(), "agent", "denier").reason == "disabled"


def test_grok_prefers_project_skills_to_user_skills(loadout, tmp_path):
    root = tmp_path / "app"
    home = paths.home()
    kit.manifest(loadout, f'[project.{toml_string(root)}]\nskills = ["review"]\n'
                          'disabled = ["skill:review@grok"]\n'
                          '[skill.review]\nharnesses = ["grok"]\n')
    places = (root / ".grok", root / ".agents", root / ".claude",
              harness.home("grok"), home / ".agents", home / ".claude")
    files = [kit.skill(base / "skills", "review", body=f"Read from {base}.\n") / "SKILL.md"
             for base in places]
    for i, file in enumerate(files):
        reason = _row(install.status(), "skill", "review").reason
        when = " in a trusted project" if i < 3 else ""
        assert reason.startswith(f"disabled. Grok still reads a skill of this name at {file}{when}.")
        assert file.is_file()
        file.unlink()
    assert _row(install.status(), "skill", "review").reason == "disabled"


@pytest.mark.parametrize(("kind", "base"), [
    ("agent", ".grok"),
    ("agent", ".claude"),
    ("skill", ".grok"),
    ("skill", ".agents"),
    ("skill", ".claude"),
])
def test_grok_project_row_finds_a_user_copy_and_its_switch(loadout, tmp_path, kind, base):
    root = tmp_path / "app"
    root.mkdir()
    user_dir = harness.home("grok") if base == ".grok" else paths.home() / base
    kit.manifest(loadout, f'[project.{toml_string(root)}]\n{kind}s = ["review"]\n'
                          f'disabled = ["{kind}:review@grok"]\n'
                          f'[{kind}.review]\nharnesses = ["grok"]\n')
    if kind == "agent":
        file = kit.agent(user_dir / "agents" / "review.md", "review", "disallowedTools: Bash\n")
        advice = '"review" = false under [subagents.toggle]'
        setting = '[subagents.toggle]\n"review" = false\n'
    else:
        file = kit.skill(user_dir / "skills", "review") / "SKILL.md"
        advice = 'add "review" to disabled under [skills]'
        setting = '[skills]\ndisabled = ["review"]\n'
    assert file.is_file()
    reason = _row(install.status(), kind, "review").reason
    assert str(file) in reason
    assert "trusted" not in reason
    assert advice in reason
    config = harness.home("grok") / "config.toml"
    config.write_text(setting, encoding="utf-8")
    assert _row(install.status(), kind, "review").reason == "disabled"
    assert file.is_file()


@pytest.mark.parametrize("kind", ["agent", "skill"])
def test_grok_project_advice_mentions_the_user_copy_it_also_hides(loadout, tmp_path, kind):
    root = tmp_path / "app"
    home = paths.home()
    kit.manifest(loadout, f'[user]\n{kind}s = ["review"]\ndisabled = ["{kind}:review@grok"]\n'
                          f'[project.{toml_string(root)}]\n{kind}s = ["review"]\n'
                          f'disabled = ["{kind}:review@grok"]\n'
                          f'[{kind}.review]\nharnesses = ["grok"]\n')
    if kind == "agent":
        user = kit.agent(home / ".claude" / "agents" / "user.md", "review")
        project = kit.agent(root / ".grok" / "agents" / "project.md", "review")
    else:
        user = kit.skill(home / ".agents" / "skills", "review") / "SKILL.md"
        project = kit.skill(root / ".claude" / "skills", "review") / "SKILL.md"
    project_scope = install.Scope(projects=(str(root),))
    user_scope = install.Scope(user=True)
    warning = f"That also hides your own {kind} of this name in every project."
    reason = _row(install.status(project_scope), kind, "review").reason
    assert str(project) in reason
    assert reason.endswith(f"in Grok's config.toml. {warning}")
    reason = _row(install.status(user_scope), kind, "review").reason
    assert str(user) in reason
    assert warning not in reason

    text = project.read_text(encoding="utf-8")
    project.unlink()
    reason = _row(install.status(project_scope), kind, "review").reason
    assert str(user) in reason
    assert reason.endswith(f"in Grok's config.toml. {warning}")

    user.unlink()
    project.write_text(text, encoding="utf-8")
    reason = _row(install.status(project_scope), kind, "review").reason
    assert str(project) in reason
    assert warning not in reason


@pytest.mark.parametrize("enabled", [False, True], ids=["env-off", "env-on"])
def test_grok_subagents_env_overrides_config(loadout, monkeypatch, enabled):
    kit.agent(loadout / "agents" / "denier.md", "denier", "disallowedTools: Bash\n")
    kit.manifest(loadout, '[user]\nagents = ["denier"]\ndisabled = ["agent:denier@grok"]\n'
                          '[agent.denier]\nharnesses = ["claude", "grok"]\n')
    assert install.install().code == 0
    config = harness.home("grok") / "config.toml"
    config.write_text(f"[subagents]\nenabled = {str(not enabled).lower()}\n", encoding="utf-8")
    monkeypatch.setenv("GROK_SUBAGENTS", "unrecognized")
    reason = _row(install.status(), "agent", "denier").reason
    assert (reason == "disabled") is enabled
    assert ("every tool" in reason) is not enabled
    for value in ("1", "true", " yes ", "ON") if enabled else ("0", "false", " no ", "OFF"):
        monkeypatch.setenv("GROK_SUBAGENTS", value)
        reason = _row(install.status(), "agent", "denier").reason
        assert (reason == "disabled") is not enabled
        assert ("every tool" in reason) is enabled


@pytest.mark.parametrize(("extra", "warning"), [
    ("", ""),
    ("tools: []\n", "every tool"),
    ('tools: ""\n', "every tool"),
    ("tools:\n", "every tool"),
    ("tools: Read, Grep, Glob, Edit, Write, Bash\n", ""),
    ("tools: Read, WebFetch, WebSearch, TodoWrite, Skill, ToolSearch, PowerShell\n", ""),
    ("tools: Read, mcp__own-stdio__x\n", ""),
    ("tools: Read, Agent(lister)\n", ""),
    ("disallowedTools: Write, Bash\n", "every tool"),
    ("permissionMode: plan\n", "every tool"),
    ("permissionMode: dontAsk\n", "every tool"),
    ("tools: Read, Bash(git:*)\n", "every tool"),
    ("tools: Read, SendMessage\n", "every tool"),
    ("tools: Read, Monitor\n", "every tool"),
    ("tools: Read, UntriedTool\n", "every tool"),
    ("tools: NotebookEdit\n", "can edit any file and gets no shell tool"),
    ("tools: Read, NotebookEdit\n", "can edit any file and gets no shell tool"),
    ("tools: NotebookEdit, Bash\n", "can edit any file"),
    ("tools: Read\ndisallowedTools: Read\n", "tools the raw file rules out"),
])
def test_grok_warns_when_the_raw_agent_can_lose_its_limits(loadout, extra, warning):
    kit.agent(loadout / "agents" / "reviewer.md", "reviewer", extra)
    kit.manifest(loadout, '[user]\nagents = ["reviewer"]\ndisabled = ["agent:reviewer@grok"]\n'
                          '[agent.reviewer]\nharnesses = ["claude", "grok"]\n')
    reason = _row(install.install(), "agent", "reviewer").reason
    path = paths.home() / ".claude" / "agents" / "reviewer.md"
    prefix = f"disabled. Grok still reads the raw Claude agent at {path}."
    assert reason.startswith(prefix)
    warning_text, _, _ = reason.removeprefix(prefix).partition(
        " Grok has no switch for all Claude agent files."
    )
    if warning:
        assert warning in warning_text
    else:
        assert warning_text == ""


@pytest.mark.parametrize(("harness_name", "hint"), [
    ("codex", "[[skills.config]]"),
    ("grok", 'add "review" to disabled under [skills]'),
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
    assert 'add "review" to disabled under [skills]' in reason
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
            'To hide this skill, add "review" to disabled under [skills] in Grok\'s config.toml.'
        )
        config.write_text('[skills]\ndisabled = ["review"]\n', encoding="utf-8")
        assert _row(install.status(), "skill", "review").reason == "disabled"
        config.unlink()
        file.unlink()
    assert _row(install.status(), "skill", "review").reason == "disabled"


def test_grok_skill_advice_keeps_the_names_already_disabled(loadout):
    kit.manifest(loadout, '[user]\nskills = ["review", "other"]\n'
                          'disabled = ["skill:review@grok", "skill:other@grok"]\n')
    for name in ("review", "other"):
        kit.skill(paths.home() / ".claude" / "skills", name)
    config = harness.home("grok") / "config.toml"
    config.write_text('[skills]\ndisabled = ["other"]\n', encoding="utf-8")
    out = install.status()
    assert _row(out, "skill", "other").reason == "disabled"
    assert 'add "review" to disabled under [skills]' in _row(out, "skill", "review").reason
    config.write_text('[skills]\ndisabled = ["other", "review"]\n', encoding="utf-8")
    assert tomllib.loads(config.read_text(encoding="utf-8"))["skills"]["disabled"] == [
        "other", "review",
    ]
    out = install.status()
    assert _row(out, "skill", "other").reason == "disabled"
    assert _row(out, "skill", "review").reason == "disabled"


def test_grok_status_reads_the_good_skill_beside_deeply_nested_yaml(loadout):
    kit.manifest(loadout, '[user]\nskills = ["review"]\ndisabled = ["skill:review@grok"]\n'
                          '[skill.review]\nharnesses = ["grok"]\n')
    skills_dir = paths.home() / ".claude" / "skills"
    bad = kit.skill(skills_dir, "nested") / "SKILL.md"
    bad.write_text(f"---\nname: nested\ndescription: {'[' * 5000}x{']' * 5000}\n---\n",
                   encoding="utf-8")
    good = kit.skill(skills_dir, "review") / "SKILL.md"
    assert str(good) in _row(install.status(), "skill", "review").reason


@pytest.mark.parametrize("kind", ["agent", "skill"])
def test_grok_status_reads_each_file_once_and_sees_the_next_edit(loadout, monkeypatch, kind):
    names = ("alpha", "beta", "gamma")
    kit.manifest(loadout, f'[user]\n{kind}s = {json.dumps(names)}\n'
                          f'disabled = {json.dumps([f"{kind}:{name}@grok" for name in names])}\n')
    base = paths.home() / ".claude"
    if kind == "agent":
        files = [kit.agent(base / "agents" / f"{name}.md", name) for name in names]
    else:
        files = [kit.skill(base / "skills", name) / "SKILL.md" for name in names]
    reads = Counter()
    read = convert.read

    def count(file):
        if file in files:
            reads[file] += 1
        return read(file)

    monkeypatch.setattr(convert, "read", count)
    out = install.status()
    for name, file in zip(names, files, strict=True):
        assert str(file) in _row(out, kind, name).reason
    assert reads == dict.fromkeys(files, 1)

    changed = files[0]
    changed.write_text(changed.read_text(encoding="utf-8").replace("name: alpha", "name: other"),
                       encoding="utf-8")
    reads.clear()
    out = install.status()
    assert _row(out, kind, "alpha").reason == "disabled"
    assert str(files[1]) in _row(out, kind, "beta").reason
    assert reads == dict.fromkeys(files, 1)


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


def _ok(out, kind, name, scope="user"):
    return next(row for row in out.rows if (row.scope, row.kind, row.name, row.harness, row.state)
                == (scope, kind, name, "grok", "ok"))


@pytest.mark.parametrize(("kind", "setting", "line"), [
    ("agent", '[subagents.toggle]\n"review" = false\n',
     '"review" = false under [subagents.toggle] in Grok\'s config.toml'),
    ("skill", '[skills]\ndisabled = ["other", "review"]\n',
     '"review" is in disabled under [skills] in Grok\'s config.toml'),
], ids=["agent", "skill"])
@pytest.mark.parametrize("project", [False, True], ids=["user", "project"])
def test_grok_ok_row_names_the_line_of_groks_that_hides_it(loadout, tmp_path, kind, setting,
                                                          line, project):
    root = tmp_path / "app"
    root.mkdir()
    section = f"project.{toml_string(root)}" if project else "user"
    if kind == "agent":
        kit.agent(loadout / "agents" / "review.md", "review")
        kit.agent(loadout / "agents" / "other.md", "other")
    else:
        kit.skill(loadout / "skills", "review")
        kit.skill(loadout / "skills", "other")
    kit.manifest(loadout, f'[{section}]\n{kind}s = ["review", "other"]\n'
                          f'[{kind}.review]\nharnesses = ["grok"]\n'
                          f'[{kind}.other]\nharnesses = ["claude"]\n')
    out = install.install()
    assert out.code == 0, out.text()
    scope = next(r.scope for r in out.rows if r.name == "review")
    assert _ok(out, kind, "review", scope).reason == ""

    config = harness.home("grok") / "config.toml"
    config.write_text(setting, encoding="utf-8")
    status = install.status()
    reason = _ok(status, kind, "review", scope).reason
    assert reason.startswith(f"Grok's own switch hides this {kind}: {line}.")
    assert status.code == 0
    assert all(r.reason == "" for r in status.rows if r.name == "other")
    assert _ok(install.install(), kind, "review", scope).reason == reason
    assert reason in {r["reason"] for r in status.as_json()["rows"]}
    assert config.read_text(encoding="utf-8") == setting

    config.write_text(setting.replace("review", "another"), encoding="utf-8")
    assert _ok(install.status(), kind, "review", scope).reason == ""
    config.write_text("[bad", encoding="utf-8")
    assert _ok(install.status(), kind, "review", scope).reason == ""


@pytest.mark.parametrize(("harness_name", "places", "hint"), [
    ("codex", (".agents",), "[[skills.config]]"),
    ("opencode", (".agents", ".claude"), "OPENCODE_DISABLE_EXTERNAL_SKILLS=1"),
    ("pi", (".agents",), "--no-skills"),
])
def test_project_off_row_names_the_users_shared_copy(loadout, tmp_path, harness_name, places, hint):
    root = tmp_path / "app"
    root.mkdir()
    kit.manifest(loadout, f'[project.{toml_string(root)}]\nskills = ["review"]\n'
                          f'disabled = ["skill:review@{harness_name}"]\n'
                          f'[skill.review]\nharnesses = ["{harness_name}"]\n')
    assert _row(install.status(), "skill", "review", harness_name).reason == "disabled"
    files = [kit.skill(paths.home() / part / "skills", "review") / "SKILL.md" for part in places]
    kit.skill(paths.home() / places[0] / "skills", "other")
    kit.skill(harness.home(harness_name) / "skills", "review")
    out = install.status()
    reason = _row(out, "skill", "review", harness_name).reason
    assert out.code == 0
    assert reason.startswith(f"disabled. {harness_name} still reads a copy at {files[0]}. ")
    assert all(reason.count(str(file)) == 1 for file in files)
    assert reason.count("still reads a copy") == len(files)
    assert hint in reason
    assert "trusted" not in reason

    project = kit.skill(root / ".agents" / "skills", "review") / "SKILL.md"
    reason = _row(install.status(), "skill", "review", harness_name).reason
    when = " in a trusted project" if harness_name == "pi" else ""
    assert reason.startswith(f"disabled. {harness_name} still reads a copy at {project}{when}. ")
    assert all(reason.count(str(file)) == 1 for file in files)
    project.unlink()

    if harness_name == "codex":
        config = root / ".codex" / "config.toml"
        config.parent.mkdir()
        config.write_text(f"[[skills.config]]\npath = {toml_string(files[0])}\nenabled = false\n",
                          encoding="utf-8")
        assert _row(install.status(), "skill", "review", harness_name).reason == "disabled"
        config.unlink()
        assert str(files[0]) in _row(install.status(), "skill", "review", harness_name).reason
    for file in files:
        assert str(file) in _row(install.status(), "skill", "review", harness_name).reason
        file.unlink()
    assert _row(install.status(), "skill", "review", harness_name).reason == "disabled"


def test_users_ok_agent_row_names_the_projects_raw_file_grok_runs(loadout, tmp_path):
    root = tmp_path / "app"
    other = tmp_path / "other"
    other.mkdir()
    kit.agent(loadout / "agents" / "denier.md", "denier", "disallowedTools: Bash, Write\n")
    kit.agent(loadout / "agents" / "plain.md", "plain")
    sections = (f'[project.{toml_string(root)}]\nagents = ["plain"]\n'
                f'[project.{toml_string(other)}]\nagents = ["plain"]\n'
                '[agent.denier]\nharnesses = ["claude", "grok"]\n'
                '[agent.plain]\nharnesses = ["claude", "grok"]\n')
    kit.manifest(loadout, '[user]\nagents = ["denier"]\n' + sections)
    out = install.install()
    assert out.code == 0, out.text()
    assert _ok(out, "agent", "denier").reason == ""
    project = next(r.scope for r in out.rows if r.name == "plain" and str(root) in str(r.target))

    raw = kit.agent(root / ".claude" / "agents" / "local.md", "denier",
                    "disallowedTools: Bash, Write\n")
    status = install.status()
    reason = _ok(status, "agent", "denier").reason
    assert reason == (f"In project {project}, Grok runs the raw Claude agent at {raw} instead of "
                      "this one. Grok can give this agent every tool because the raw file's "
                      "tool limits do not carry over.")
    assert status.code == 0
    assert all(r.reason == "" for r in status.rows if r.name == "plain")
    assert _ok(install.install(), "agent", "denier").reason == reason
    raw.write_text(raw.read_text(encoding="utf-8").replace(
        "disallowedTools: Bash, Write", "tools: Read, Grep"), encoding="utf-8")
    assert _ok(install.status(), "agent", "denier").reason == (
        f"In project {project}, Grok runs the raw Claude agent at {raw} instead of this one.")

    second = kit.agent(other / ".claude" / "agents" / "denier.md", "denier")
    reason = _ok(install.status(), "agent", "denier").reason
    assert str(raw) in reason and str(second) in reason
    second.unlink()

    config = harness.home("grok") / "config.toml"
    for setting in ("[subagents]\nenabled = false\n", "[bad"):
        config.write_text(setting, encoding="utf-8")
        assert _ok(install.status(), "agent", "denier").reason == ""
    config.write_text("[subagents.toggle]\ndenier = false\n", encoding="utf-8")
    reason = _ok(install.status(), "agent", "denier").reason
    assert "[subagents.toggle]" in reason and str(raw) not in reason
    config.unlink()

    native = kit.agent(root / ".grok" / "agents" / "mine.md", "denier", "tools: [read_file]\n")
    assert _ok(install.status(), "agent", "denier").reason == ""
    native.unlink()
    assert str(raw) in _ok(install.status(), "agent", "denier").reason
    raw.unlink()
    assert _ok(install.status(), "agent", "denier").reason == ""


@pytest.mark.parametrize("base", [".agents", ".claude"])
def test_users_ok_skill_row_names_the_projects_copy_grok_reads(loadout, tmp_path, base):
    root = tmp_path / "app"
    kit.skill(loadout / "skills", "review")
    kit.skill(loadout / "skills", "plain")
    sections = (f'[project.{toml_string(root)}]\nskills = ["plain"]\n'
                '[skill.review]\nharnesses = ["claude", "grok"]\n'
                '[skill.plain]\nharnesses = ["grok"]\n')
    kit.manifest(loadout, '[user]\nskills = ["review"]\n' + sections)
    out = install.install()
    assert out.code == 0, out.text()
    assert _ok(out, "skill", "review").reason == ""
    project = next(r.scope for r in out.rows if r.name == "plain")

    file = kit.skill(root / base / "skills", "review", body="Another text.\n") / "SKILL.md"
    reason = _ok(install.status(), "skill", "review").reason
    assert reason == (f"In project {project}, Grok reads the skill of this name at {file} "
                      "instead of this one when the project is trusted.")
    assert all(r.reason == "" for r in install.status().rows if r.name == "plain")

    config = harness.home("grok") / "config.toml"
    config.write_text(f"[skills]\nignore = [{toml_string(file.parent)}]\n", encoding="utf-8")
    assert _ok(install.status(), "skill", "review").reason == ""
    config.unlink()
    native = kit.skill(root / ".grok" / "skills", "review") / "SKILL.md"
    assert _ok(install.status(), "skill", "review").reason == ""
    native.unlink()
    assert str(file) in _ok(install.status(), "skill", "review").reason
    file.unlink()
    assert _ok(install.status(), "skill", "review").reason == ""


def test_users_ok_skill_row_is_silent_when_the_project_holds_the_same_skill(loadout, tmp_path):
    root = tmp_path / "app"
    kit.skill(loadout / "skills", "review")
    item = '[skill.review]\nharnesses = ["claude", "grok"]\n'
    kit.manifest(loadout, f'[user]\nskills = ["review"]\n'
                          f'[project.{toml_string(root)}]\nskills = ["review"]\n'
                          'disabled = ["skill:review@grok"]\n' + item)
    out = install.install()
    assert out.code == 0, out.text()
    placed = root / ".claude" / "skills" / "review"
    assert (placed / "SKILL.md").is_file()
    user = _ok(out, "skill", "review")
    same = (placed / "SKILL.md").resolve() == (Path(user.target) / "SKILL.md").resolve()
    assert (user.reason == "") is same
    assert str(placed / "SKILL.md") in _row(out, "skill", "review").reason
