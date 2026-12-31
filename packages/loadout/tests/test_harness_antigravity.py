"""Antigravity's own files: its two folders, its skills and its global text."""

from __future__ import annotations

import json

import loadout_kit as kit
import pytest

from moxi import harnesses, paths

from moxi_loadout import globalfile, harness, install, ledger, planner, presence, takes


@pytest.fixture
def loadout(loadout_dir):
    kit.configure(loadout_dir)
    kit.skill(loadout_dir / "skills", "review")
    kit.manifest(loadout_dir, '[user]\nskills = ["review"]\n')
    return loadout_dir


def _rows(outcome):
    return {(r.kind, r.name): r for r in outcome.rows if r.harness == "antigravity"}


def _cli_dir():
    return harnesses.own_dir("antigravity")


def use_antigravity():
    """agy's own settings file, as its first start leaves it, so Antigravity is present."""
    path = _cli_dir() / "settings.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"modelProvider": "gemini"}), encoding="utf-8")
    return path


def test_antigravitys_files_are_in_its_config_and_cli_dirs():
    config = paths.home() / ".gemini" / "config"
    assert harness.home("antigravity") == config
    assert harness.global_file("antigravity") == config / "AGENTS.md"
    assert harness.kind_file("antigravity", "hook") == config / "hooks.json"
    assert harness.kind_file("antigravity", "mcp") == config / "mcp_config.json"
    assert harness.kind_file("antigravity", "permissions") == _cli_dir() / "settings.json"
    assert _cli_dir() == paths.home() / ".gemini" / "antigravity-cli"
    assert set(harness.entry_files("antigravity")) == {
        config / "AGENTS.md", config / "hooks.json", config / "mcp_config.json",
        _cli_dir() / "settings.json"}
    # Every other harness keeps each kind in its settings file, as before.
    for name in takes.ROWS:
        if name != "antigravity":
            for kind in ("hook", "permissions", "mcp"):
                assert harness.kind_file(name, kind) == harness.settings_file(name)


def test_antigravity_without_its_dirs_gets_nothing(loadout):
    for outcome in (install.install(), install.status()):
        assert outcome.code == 0, outcome.text()
        assert not _rows(outcome)
    assert not (paths.home() / ".gemini").exists()
    assert not planner._antigravity_present()


@pytest.mark.parametrize("which", ["config", "cli"])
def test_either_dir_holding_a_file_of_its_own_makes_antigravity_present(loadout, which):
    if which == "cli":
        use_antigravity()
    else:
        (harness.home("antigravity") / "GEMINI.md").parent.mkdir(parents=True)
        (harness.home("antigravity") / "GEMINI.md").write_text("Mine\n", encoding="utf-8")
    assert presence.is_present("antigravity") and planner._antigravity_present()
    installed = install.install()
    assert installed.code == 0, installed.text()
    row = _rows(installed)["skill", "review"]
    target = harness.home("antigravity") / "skills" / "review"
    assert row.state == "ok" and row.target == str(target)
    assert (target / "SKILL.md").is_file()
    assert _rows(install.status())["skill", "review"].state == "ok"


def test_places_holding_only_loadouts_things_say_nothing(loadout):
    settings = use_antigravity()
    target = _global(loadout, "Be kind.\n")
    assert install.install().code == 0
    assert (harness.home("antigravity") / "skills" / "review").exists() and target.is_file()
    settings.unlink()
    assert not presence.is_present("antigravity")
    # What the ledger holds there stands while the harness is away.
    assert install.install().code == 0
    assert (harness.home("antigravity") / "skills" / "review").exists()


def test_the_kinds_not_built_read_off(loadout):
    use_antigravity()
    kit.agent(loadout / "agents" / "helper.md", "helper")
    kit.manifest(loadout, '[user]\nskills = ["review"]\nagents = ["helper"]\n')
    rows = _rows(install.install())
    assert rows["agent", "helper"].state == "off"
    assert not (harness.home("antigravity") / "agents").exists()
    for kind in ("agent", "hook", "permissions", "mcp"):
        assert takes.ROWS["antigravity"].kind(kind).form is None


@pytest.mark.parametrize("place_at", [f"{takes.OWN_DIR}skills", "~/.gemini/skills"])
@pytest.mark.parametrize("named", [True, False])
def test_a_skill_antigravity_reads_first_makes_loadouts_partly(loadout, place_at, named):
    use_antigravity()
    first = (harness.where("antigravity", place_at) if place_at.startswith(takes.OWN_DIR)
             else paths.home() / place_at.removeprefix("~/"))
    skill_dir = first / ("other-folder" if named else "review")
    skill_dir.mkdir(parents=True)
    name_line = "name: review\n" if named else ""
    (skill_dir / "SKILL.md").write_text(f"---\n{name_line}description: Theirs.\n---\nx\n",
                                     encoding="utf-8")
    for outcome in (install.install(), install.status()):
        row = _rows(outcome)["skill", "review"]
        assert row.state == "partly", row.reason
        assert str(skill_dir / "SKILL.md") in row.reason and row.mendable
        assert outcome.code == 0
    (skill_dir / "SKILL.md").unlink()
    assert _rows(install.status())["skill", "review"].state == "ok"


@pytest.mark.parametrize("where", ["~/.agents/skills", "no-frontmatter"])
def test_a_skill_antigravity_reads_later_or_not_at_all_leaves_loadouts_ok(loadout, where):
    use_antigravity()
    if where == "no-frontmatter":
        skill_dir = _cli_dir() / "skills" / "review"
        text = "x\n"
    else:
        skill_dir = paths.home() / ".agents" / "skills" / "review"
        text = "---\nname: review\ndescription: Theirs.\n---\nx\n"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(text, encoding="utf-8")
    assert _rows(install.install())["skill", "review"].state == "ok"


def test_antigravity_borrows_nothing_of_claudes_or_codexs():
    for kind, rules in takes.ROWS["antigravity"].borrows.items():
        for rule in rules:
            assert ".claude" not in rule.path and ".codex" not in rule.path, (kind, rule)
    assert [r.path for r in takes.ROWS["antigravity"].borrows["skill"]] == [
        "~/.gemini/skills", takes.PROJECT_SHARED_SKILLS, "~/.agents/skills"]


def _global(loadout, text):
    kit.manifest(loadout, '[global]\nmode = "managed"\n[user]\nskills = ["review"]\n')
    (loadout / "global.md").write_bytes(text.encode("utf-8"))
    return harness.global_file("antigravity")


def test_antigravity_gets_the_global_block_in_its_agents_file(loadout):
    use_antigravity()
    target = _global(loadout, "Be kind.\n")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("Mine\n", encoding="utf-8")
    for outcome in (install.install(), install.status()):
        row = _rows(outcome)["global", "global"]
        assert row.state == "ok", row.reason
        assert row.target == str(target)
    text = target.read_text(encoding="utf-8")
    assert text.startswith("Mine\n") and "Be kind." in text and globalfile.END in text
    records = [r for r in ledger.read()["entries"] if r.get("harness") == "antigravity"]
    assert [r["kind"] for r in records] == ["global-block"]


@pytest.mark.parametrize("mine_bytes, state", [(0, "ok"), (23_000, "ok"), (24_100, "partly")])
def test_antigravity_reads_24000_bytes_of_the_global_file(loadout, mine_bytes, state):
    use_antigravity()
    target = _global(loadout, "Be kind.\n")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("m" * mine_bytes, encoding="utf-8")
    install.install()
    row = _rows(install.status())["global", "global"]
    assert row.state == state, row.reason
    if state == "partly":
        size = len(target.read_bytes())
        assert f"{size:,} bytes" in row.reason and "24,000 bytes" in row.reason
    else:
        assert "24,000" not in row.reason


def test_install_twice_writes_nothing(loadout):
    use_antigravity()
    _global(loadout, "Be kind.\n")
    assert install.install().code == 0
    before = {p: p.read_bytes() for p in (paths.home() / ".gemini").rglob("*") if p.is_file()}
    data = ledger.read()
    assert install.install().code == 0
    after = {p: p.read_bytes() for p in (paths.home() / ".gemini").rglob("*") if p.is_file()}
    assert after == before and ledger.read() == data
