"""Strays: what stands in a harness folder loadout places into that no placement holds,
listed by status, taken in by `take` and moved aside by `move-aside`."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import loadout_kit as kit
import pytest
from moxi import paths
from moxi_dev.testing import toml_string

from moxi_loadout import cli, displaced, install, strays
from moxi_loadout.planner import Scope


@pytest.fixture
def lo(loadout_dir):
    kit.configure(loadout_dir)
    kit.skill(loadout_dir / "skills", "review")
    kit.manifest(loadout_dir, '[user]\nskills = ["review"]\n')
    out = install.install()
    assert out.code == 0, out.text()
    return loadout_dir


def hand_skill(skills_dir, name="mine", body="mine\n"):
    target = skills_dir / name
    target.mkdir(parents=True)
    (target / "SKILL.md").write_text(f"---\nname: {name}\ndescription: Mine.\n---\n{body}")
    (target / "notes.txt").write_text("my notes\n")
    return target


def paths_of(outcome) -> list[str]:
    return [s["path"] for s in outcome.as_json()["strays"]]


def test_hand_placed_entries_are_strays_and_placements_are_not(lo, tmp_path):
    from moxi import place

    skill_dir = hand_skill(kit.claude())
    agent = kit.agent(kit.claude("agents") / "helper.md", "helper")
    (kit.claude() / ".hidden").mkdir()
    src = kit.skill(tmp_path / "module-src", "comms-send")
    place.apply(place.plan("comms", [place.Item(src, "codex", "comms-send")]),
                say=lambda line: None)
    out = install.status()
    assert out.code == 0
    found = out.as_json()["strays"]
    assert {"path": os.fspath(skill_dir), "harness": "claude", "kind": "skill"} in found
    assert {"path": os.fspath(agent), "harness": "claude", "kind": "agent"} in found
    assert len(found) == 2, found
    text = out.text()
    at = text.index(install.STRAYS_HEADING)
    assert text[at + 1:at + 3] == [f"  {skill_dir}", f"  {agent}"]


def test_a_scoped_status_lists_its_sections_strays_only(lo, tmp_path):
    root = tmp_path / "app"
    root.mkdir()
    kit.manifest(lo, f'[user]\nskills = ["review"]\n[project.{toml_string(root)}]\nskills = []\n')
    hand_skill(kit.claude())
    theirs = hand_skill(root / ".claude" / "skills", "theirs")
    assert paths_of(install.status(Scope(projects=(str(root),)))) == [os.fspath(theirs)]
    assert os.fspath(theirs) not in paths_of(install.status(Scope(user=True)))
    assert paths_of(install.status(Scope(item=("skill", "review")))) == []


@pytest.mark.slow
def test_an_entry_git_tracks_is_no_stray(lo, tmp_path):
    root = tmp_path / "app"
    root.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")
           or k in ("GIT_CONFIG_GLOBAL", "GIT_CONFIG_NOSYSTEM")}
    subprocess.run(["git", "-C", str(root), "init", "-q"], check=True, env=env)
    kit.manifest(lo, f'[user]\nskills = ["review"]\n[project.{toml_string(root)}]\nskills = []\n')
    hand_skill(root / ".claude" / "skills", "committed")
    loose = hand_skill(root / ".claude" / "skills", "loose")
    subprocess.run(["git", "-C", str(root), "add", ".claude/skills/committed"], check=True,
                   env=env)
    subprocess.run(["git", "-C", str(root), "commit", "-q", "-m", "a skill"], check=True,
                   env=env)
    assert paths_of(install.status(Scope(projects=(str(root),)))) == [os.fspath(loose)]


def test_take_lists_and_places_it_keeping_the_original(lo):
    target = hand_skill(kit.claude())
    out = strays.take(target)
    assert out.code == 0, out.text()
    assert out.lines[0] == f"copied {target} to {lo / 'skills' / 'mine'}"
    assert (lo / "skills" / "mine" / "notes.txt").read_text() == "my notes\n"
    assert '"mine"' in (lo / "loadout.toml").read_text()
    assert kit.owner_of(target) == "loadout"
    assert (target / "notes.txt").read_text() == "my notes\n"
    [kept] = [k for k in out.kept if k["target"] == os.fspath(target)]
    assert kept["how"] == "replaced"
    assert open(os.path.join(kept["copy"], "notes.txt")).read() == "my notes\n"
    assert os.fspath(target) not in paths_of(install.status())


def test_take_an_agent_file(lo):
    target = kit.agent(kit.claude("agents") / "helper.md", "helper")
    out = strays.take(target)
    assert out.code == 0, out.text()
    assert (lo / "agents" / "helper.md").read_text() == target.read_text()
    assert kit.owner_of(target) == "loadout"


def test_take_a_codex_toml_agent(lo):
    target = kit.codex_agent(kit.codex_agents() / "coder.toml", "coder")
    assert {"path": os.fspath(target), "harness": "codex", "kind": "agent"} in [
        s.as_json() for s in strays.find(install.status_plan().plan)]
    text = target.read_text()
    out = strays.take(target)
    assert out.code == 0, out.text()
    assert (lo / "agents" / "coder.toml").read_text() == text
    assert target.read_text() == text and kit.owner_of(target) == "loadout"
    assert not any(os.path.lexists(kit.claude("agents") / f"coder{s}")
                   for s in (".md", ".toml"))
    assert os.fspath(target) not in paths_of(install.status())


def test_take_refuses_a_toml_agent_outside_codex_and_a_name_in_the_other_form(lo):
    stray = kit.codex_agent(kit.claude("agents") / "coder.toml", "coder")
    with pytest.raises(strays.Refused, match="only codex reads"):
        strays.take(stray)
    assert not os.path.lexists(lo / "agents" / "coder.toml")
    target = kit.codex_agent(kit.codex_agents() / "helper.toml", "helper")
    kit.agent(lo / "agents" / "helper.md", "helper")
    with pytest.raises(strays.Refused, match="holds agent helper already"):
        strays.take(target)
    assert not os.path.lexists(lo / "agents" / "helper.toml")


def other_agent(harness: str) -> Path:
    """An agent file that stands in `harness`'s agents folder and loadout didn't place."""
    if harness == "opencode":
        from moxi import config

        config.add_item("moxi", "harnesses", {"name": "opencode",
                                              "skills": "~/.config/opencode/skills",
                                              "agents": "~/.config/opencode/agents"}, by="test")
        return kit.agent(paths.home() / ".config" / "opencode" / "agents" / "mine.md", "mine")
    if harness == "grok":
        return kit.agent(kit.use_grok().parent / "agents" / "mine.md", "mine")
    return kit.agent(kit.codex_agents() / "mine.md", "mine")


@pytest.mark.parametrize("harness", ["codex", "grok", "opencode"])
def test_take_refuses_another_harnesss_agent_which_stays_a_stray(lo, capsys, harness):
    target = other_agent(harness)
    text = target.read_text()
    assert {"path": os.fspath(target), "harness": harness, "kind": "agent"} in (
        install.status().as_json()["strays"])
    manifest = (lo / "loadout.toml").read_text()
    assert cli.main(["take", os.fspath(target)]) == 3
    said = capsys.readouterr().err
    assert f"it is an agent of {harness}'s" in said and "its limits would be lost" in said
    assert target.read_text() == text and (lo / "loadout.toml").read_text() == manifest
    assert not os.path.lexists(lo / "agents" / "mine.md")
    kept = strays.move_aside(target)
    assert not target.exists() and Path(kept["copy"]).read_text() == text


def test_groks_project_strays_are_scoped_and_its_placements_are_excluded(lo, tmp_path):
    kit.use_grok()
    root = tmp_path / "app"
    skill = hand_skill(root / ".grok" / "skills")
    agent = kit.agent(root / ".grok" / "agents" / "helper.md", "helper")
    kit.manifest(lo, f'[project.{toml_string(root)}]\nskills = ["review"]\n')
    assert install.install().code == 0
    assert kit.placed(root / ".grok" / "skills" / "review", lo / "skills" / "review")
    assert install.status(Scope(projects=(str(root),))).as_json()["strays"] == [
        {"path": os.fspath(skill), "harness": "grok", "kind": "skill"},
        {"path": os.fspath(agent), "harness": "grok", "kind": "agent"},
    ]
    assert not paths_of(install.status(Scope(user=True)))


def test_stray_scan_uses_the_custom_grok_skills_dir(lo, tmp_path):
    from moxi import config

    default_dir = kit.use_grok().parent / "skills"
    hand_skill(default_dir, "in-default")
    custom_dir = tmp_path / "custom-skills"
    skill = hand_skill(custom_dir, "in-custom")
    config.add_item("moxi", "harnesses", {"name": "grok", "skills": str(custom_dir)}, by="test")

    found = install.status(Scope(user=True)).as_json()["strays"]
    assert [stray for stray in found if stray["harness"] == "grok"] == [
        {"path": os.fspath(skill), "harness": "grok", "kind": "skill"},
    ]


def test_take_refuses_a_path_that_is_no_stray_and_a_name_loadout_holds(lo, tmp_path):
    with pytest.raises(strays.Refused, match="no stray"):
        strays.take(kit.claude() / "review")
    elsewhere = hand_skill(tmp_path / "elsewhere")
    with pytest.raises(strays.Refused, match="no stray"):
        strays.take(elsewhere)
    target = hand_skill(kit.claude())
    kit.skill(lo / "skills", "mine")
    with pytest.raises(strays.Refused, match="holds skill mine already"):
        strays.take(target)
    assert not os.path.islink(target) and (target / "notes.txt").exists()


def test_move_aside_empties_the_target_and_its_back_command_restores_it(lo):
    target = hand_skill(kit.claude())
    kept = strays.move_aside(target)
    assert not os.path.lexists(target)
    assert kept["how"] == "moved" and kept["target"] == os.fspath(target)
    assert kept["copy"].startswith(os.fspath(displaced.root()))
    assert kept["back"] == displaced.back("moved", kept["copy"], target)
    if os.name == "nt":
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                        kept["back"]], check=True)
    else:
        subprocess.run(kept["back"], shell=True, check=True)
    assert (target / "notes.txt").read_text() == "my notes\n"


def test_the_cli_verbs(lo, capsys):
    target = hand_skill(kit.claude())
    assert cli.main(["status", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["strays"] == [
        {"path": os.fspath(target), "harness": "claude", "kind": "skill"}]
    assert cli.main(["move-aside", str(target)]) == 0
    printed = capsys.readouterr().out.splitlines()
    assert printed[0].startswith(f"moved {target} to ")
    assert printed[1].startswith("to put it back: ")
    assert cli.main(["move-aside", str(target)]) == 3
    assert "is not there" in capsys.readouterr().err
    target = hand_skill(kit.claude(), "other")
    assert cli.main(["take", str(target), "--json"]) == 0
    assert kit.owner_of(target) == "loadout"


def test_move_aside_says_a_partly_removed_stray_is_not_where_it_was(lo, capsys,
                                                                     monkeypatch):
    from moxi import place

    target = hand_skill(kit.claude())

    def partly(path, *, harness):
        raise place.PartlyMoved(os.fspath(path), "/kept/copy", PermissionError(13, "in use"))
    monkeypatch.setattr(place, "move_aside", partly)
    assert cli.main(["move-aside", str(target)]) == 1
    err = capsys.readouterr().err
    assert "may be only part of it" in err and "the whole of it is at /kept/copy" in err
    assert "it is where it was" not in err
