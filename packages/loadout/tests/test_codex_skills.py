"""The skills Codex brings itself: each folder holding `SKILL.md` under `skills/.system` in
Codex's home, read as it is laid out and never faked when it isn't."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from moxi_dev.testing import toml_string

from moxi_loadout import codex_skills


def system_dir() -> Path:
    return Path(os.environ["CODEX_HOME"]) / "skills" / ".system"


def codex_skill(name: str, head: str | None = None, *, data: bytes | None = None) -> Path:
    """A skill folder under Codex's `skills/.system`, its `SKILL.md` written from `head`
    (the frontmatter's lines) or `data` as bytes."""
    skill_dir = system_dir() / name
    skill_dir.mkdir(parents=True)
    md = skill_dir / "SKILL.md"
    if data is not None:
        md.write_bytes(data)
    else:
        md.write_text(f"---\n{head if head is not None else f'name: {name}'}\n---\n"
                      f"# {name}\n", encoding="utf-8")
    return skill_dir


def found() -> list[dict]:
    return [s.as_json() for s in codex_skills.find()]


def test_each_skill_dir_holding_skill_md_is_read_with_its_name_path_and_description():
    atlas = codex_skill("atlas", 'name: "atlas"\ndescription: "Draw maps. Use for maps."')
    kestrel = codex_skill("kestrel", "name: kestrel\ndescription: Watch the sky.\n"
                                     "metadata:\n  short-description: Watch")
    (system_dir() / ".codex-system-skills.marker").write_text("0123abcd\n")
    assert found() == [
        {"name": "atlas", "path": os.fspath(atlas), "description": "Draw maps. Use for maps."},
        {"name": "kestrel", "path": os.fspath(kestrel), "description": "Watch the sky."}]


def test_codex_home_is_dot_codex_in_the_home_without_codex_home(tmp_path):
    home = tmp_path / "elsewhere"
    skill_dir = home / ".codex" / "skills" / ".system" / "atlas"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text("---\nname: atlas\ndescription: Maps.\n---\n")
    env = {"HOME": os.fspath(home), "USERPROFILE": os.fspath(home)}
    assert [s.as_json() for s in codex_skills.find(env)] == [
        {"name": "atlas", "path": os.fspath(skill_dir), "description": "Maps."}]
    env["CODEX_HOME"] = os.fspath(tmp_path / "codex-home")
    assert codex_skills.find(env) == []


def test_nothing_is_served_when_system_dir_is_absent_empty_or_a_file():
    assert found() == []
    system_dir().parent.mkdir(parents=True)
    assert found() == []
    system_dir().write_text("not a folder\n")
    assert found() == []
    system_dir().unlink()
    system_dir().mkdir()
    assert found() == []


def test_nothing_is_served_when_nothing_places_a_home(monkeypatch):
    from moxi_loadout import harness

    def nowhere(env=None):
        raise LookupError("nothing places the home folder")

    monkeypatch.setattr(harness, "codex_home", nowhere)
    assert found() == []


def test_an_entry_laid_out_differently_is_left_out_and_the_rest_still_read():
    atlas = codex_skill("atlas", "name: atlas\ndescription: Maps.")
    (system_dir() / "no-skill-file").mkdir()
    (system_dir() / "no-skill-file" / "README.md").write_text("# not a skill\n")
    (system_dir() / "a-file.md").write_text("---\nname: a-file\n---\n")
    (system_dir() / "skill-md-is-a-folder" / "SKILL.md").mkdir(parents=True)
    hidden = system_dir() / ".hidden"
    hidden.mkdir()
    (hidden / "SKILL.md").write_text("---\nname: hidden\n---\n")
    (system_dir() / "nested" / "inner").mkdir(parents=True)
    (system_dir() / "nested" / "inner" / "SKILL.md").write_text("---\nname: inner\n---\n")
    assert found() == [{"name": "atlas", "path": os.fspath(atlas), "description": "Maps."}]


@pytest.mark.parametrize("data", [
    b"# no frontmatter\n",
    b"---\nname: atlas\ndescription: unclosed\n",
    b"---\nname: [atlas\n---\n",
    b"---\n- a list\n---\n",
    b"---\nname: atlas\n---\n",
    b"---\nname: atlas\ndescription: [a, list]\n---\n",
    b"---\nname: atlas\ndescription: \xff\xfe\n---\n",
    b"---\nname: atlas\ndescription: " + b"[" * 5000 + b"]" * 5000 + b"\n---\n",
], ids=["none", "unclosed", "not-yaml", "not-a-mapping", "no-description",
        "not-text", "not-utf8", "nested-too-deep"])
def test_a_skill_whose_description_cant_be_read_is_listed_without_one(data):
    atlas = codex_skill("atlas", data=data)
    assert found() == [{"name": "atlas", "path": os.fspath(atlas), "description": None}]


def test_a_skill_md_with_windows_line_ends_reads_its_description():
    codex_skill("atlas", data=b"---\r\nname: atlas\r\ndescription: Maps.\r\n---\r\nBody\r\n")
    assert found()[0]["description"] == "Maps."


@pytest.mark.skipif(sys.platform == "win32" or os.geteuid() == 0,
                    reason="the folder's mode bars reading only on POSIX, and not for root")
def test_an_unreadable_system_dir_serves_nothing():
    codex_skill("atlas", "name: atlas\ndescription: Maps.")
    system_dir().chmod(0)
    try:
        assert found() == []
    finally:
        system_dir().chmod(0o755)


@pytest.mark.skipif(sys.platform == "win32", reason="a link needs a privilege on Windows")
def test_a_link_to_a_skill_dir_reads_and_a_dangling_one_is_left_out(tmp_path):
    target = tmp_path / "kept" / "atlas"
    target.mkdir(parents=True)
    (target / "SKILL.md").write_text("---\nname: atlas\ndescription: Maps.\n---\n")
    system_dir().mkdir(parents=True)
    (system_dir() / "atlas").symlink_to(target, target_is_directory=True)
    (system_dir() / "gone").symlink_to(tmp_path / "missing", target_is_directory=True)
    assert found() == [{"name": "atlas", "path": os.fspath(system_dir() / "atlas"),
                        "description": "Maps."}]


# -- served by status ----------------------------------------------------------------------

@pytest.fixture
def lo(loadout_dir):
    import loadout_kit as kit

    from moxi_loadout import install

    kit.configure(loadout_dir)
    kit.skill(loadout_dir / "skills", "review")
    kit.manifest(loadout_dir, '[user]\nskills = ["review"]\n')
    out = install.install()
    assert out.code == 0, out.text()
    assert out.as_json()["codex_skills"] == []
    return loadout_dir


def test_status_json_gives_codex_skills_and_its_text_and_code_leave_them_out(lo, capsys):
    import json

    from moxi_loadout import cli, install

    system_dir().mkdir(parents=True)
    before = install.status()
    assert before.as_json()["codex_skills"] == []
    atlas = codex_skill("atlas", "name: atlas\ndescription: Maps.")
    out = install.status()
    assert out.as_json()["codex_skills"] == [
        {"name": "atlas", "path": os.fspath(atlas), "description": "Maps."}]
    assert out.code == before.code
    assert out.text() == before.text()
    assert out.as_json()["strays"] == before.as_json()["strays"]
    assert cli.main(["status", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["codex_skills"] == out.as_json()["codex_skills"]


def test_a_scoped_status_gives_them_with_the_user_section_only(lo, tmp_path):
    import loadout_kit as kit

    from moxi_loadout import install
    from moxi_loadout.planner import Scope

    root = tmp_path / "app"
    root.mkdir()
    kit.manifest(lo, f'[user]\nskills = ["review"]\n[project.{toml_string(root)}]\nskills = []\n')
    codex_skill("atlas", "name: atlas\ndescription: Maps.")

    def names(scope):
        return [s["name"] for s in install.status(scope).as_json()["codex_skills"]]

    assert names(Scope(user=True)) == ["atlas"]
    assert names(Scope(user=True, projects=(str(root),))) == ["atlas"]
    assert names(Scope(projects=(str(root),))) == []
    assert names(Scope(item=("skill", "review"))) == []
