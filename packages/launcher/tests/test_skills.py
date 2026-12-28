"""The `skills` row: the skills a launch keeps. Claude gets one settings file named by the
SHA-256 of its bytes that switches every other skill off by name, Codex a `skills.config`
override that switches them off by path, OpenCode a `permission.skill` table, and a plain
harness refuses the row."""

from __future__ import annotations

import json
import tomllib
from pathlib import Path

import pytest

import launcher_fake_turns as fake_turns
from moxi import place
from moxi_launcher import catalog, compose, presets, skills
from moxi_launcher.compose import claude, codex, plain

SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"

pytestmark = pytest.mark.touches("packages/launcher/src/moxi_launcher/skills.py",
                                 "packages/launcher/src/moxi_launcher/compose/claude.py",
                                 "packages/launcher/src/moxi_launcher/compose/codex.py")


@pytest.fixture(autouse=True)
def no_turns(monkeypatch):
    fake_turns.hide(monkeypatch)


def skill(root: Path, leaf: str, name: str | None = None) -> Path:
    """A skill folder in `root` holding a `SKILL.md`, its front matter naming `name`."""
    path = root / leaf
    path.mkdir(parents=True, exist_ok=True)
    head = f"name: {name}\n" if name else ""
    (path / skills.SKILL_FILE).write_text(f"---\n{head}description: d\n---\nbody\n",
                                          encoding="utf-8")
    return path / skills.SKILL_FILE


@pytest.fixture
def homes(tmp_path) -> dict[str, Path]:
    """A person's home with a Claude and a Codex home in it, and a project two folders
    deep."""
    home = tmp_path / "home"
    project = tmp_path / "work" / "repo"
    project.mkdir(parents=True)
    return {"home": home, "claude": home / ".claude", "codex": home / ".codex",
            "work": tmp_path / "work", "project": project}


def env_of(homes) -> dict[str, str]:
    return {"HOME": str(homes["home"]), "USERPROFILE": str(homes["home"]),
            "CLAUDE_CONFIG_DIR": str(homes["claude"]), "CODEX_HOME": str(homes["codex"])}


def claude_skills(homes) -> None:
    """Two account skills, one project skill a folder up, and a plugin's skill."""
    skill(homes["claude"] / "skills", "alpha")
    skill(homes["claude"] / "skills", "beta", name="not-its-name")
    skill(homes["work"] / ".claude" / "skills", "gamma")
    plugin = homes["claude"] / "plugins" / "cache" / "mkt" / "toolkit" / "1.0.0"
    (plugin / ".claude-plugin").mkdir(parents=True)
    (plugin / ".claude-plugin" / "plugin.json").write_text('{"name": "toolkit"}',
                                                           encoding="utf-8")
    skill(plugin / "skills", "delta")
    (homes["claude"] / "plugins" / "installed_plugins.json").write_text(json.dumps(
        {"version": 2, "plugins": {"toolkit@mkt": [{"installPath": str(plugin)}]}}),
        encoding="utf-8")
    synced = homes["claude"] / "plugins" / "synced" / "bucket" / "shared"
    skill(synced / "skills", "eps")


def codex_skills(homes) -> None:
    """A Codex home skill and a `.system` one, a `~/.agents` one, and a project one
    whose file names it."""
    skill(homes["codex"] / "skills", "one")
    skill(homes["codex"] / "skills" / ".system", "imagegen")
    skill(homes["home"] / ".agents" / "skills", "three")
    skill(homes["project"] / ".agents" / "skills", "four-folder", name="four")


def claude_values(homes, **more) -> dict[str, object]:
    return {"harness": "claude", "cwd": str(homes["project"]), "target": "headless",
            "brief": "go", **more}


def compose_claude(homes, **more):
    values = claude_values(homes, **more)
    ctx = compose.context(values, request_id="r1", session_id=SID, modules=frozenset(),
                          env=env_of(homes))
    return claude.compose(values, ctx)


def own(found, homes) -> dict[str, str]:
    """`found`, a skill's name or path to what goes with it, kept only where the name or
    path is one of this test's: the walk up from the project also reaches the folders
    above the test's own."""
    root = str(homes["home"].parent)
    return {key: value for key, value in found.items()
            if key in LISTED or str(key).startswith(root)}


#: The names this file's skills are listed by.
LISTED = {"alpha", "beta", "gamma", "toolkit:delta", "shared:eps", "zeta", "theta",
          "iota", "kappa"}


def settings_args(argv) -> list[str]:
    argv = list(argv)
    return [argv[i + 1] for i, token in enumerate(argv) if token == catalog.SETTINGS_FLAG]


# -- the listing --------------------------------------------------------------------------------


def test_claude_lists_the_account_project_and_plugin_skills_by_their_leaf_names(homes):
    claude_skills(homes)
    got = {item.name: item.source for item in skills.installed(
        "claude", str(homes["project"]), env_of(homes))
        if item.path.startswith(str(homes["home"].parent))}
    assert got == {"alpha": skills.ACCOUNT, "beta": skills.ACCOUNT,
                   "gamma": skills.PROJECT, "toolkit:delta": skills.PLUGIN,
                   "shared:eps": skills.PLUGIN}


def test_a_claude_launchs_added_dirs_come_from_its_row_and_its_passed_on_flag():
    values = {"add_dir": ["/a"], catalog.EXTRA: ["--add-dir", "/b", "c", "--add-dir=/d"]}
    assert skills.added_dirs(values) == ("/a", "/b", "c", "/d")
    assert skills.added_dirs({}) == ()


def test_claude_lists_the_skills_of_each_added_dir(homes, tmp_path):
    claude_skills(homes)
    skill(tmp_path / "extra" / ".claude" / "skills", "theta")
    skill(homes["project"] / "near" / ".claude" / "skills", "iota")
    # A folder added below the launch's own is not walked up from: only its own folder.
    skill(tmp_path / "other" / "deep" / ".claude" / "skills", "kappa")
    got = {item.name: item.source for item in skills.installed(
        "claude", str(homes["project"]), env_of(homes),
        (str(tmp_path / "extra"), "near"))}
    assert got["theta"] == got["iota"] == skills.PROJECT
    assert "kappa" not in got


def test_a_claude_launch_switches_off_the_skills_of_its_added_dirs(homes, tmp_path):
    claude_skills(homes)
    skill(tmp_path / "extra" / ".claude" / "skills", "theta")
    skill(tmp_path / "passed" / ".claude" / "skills", "iota")
    got = compose_claude(homes, skills=["alpha"], add_dir=[str(tmp_path / "extra")],
                         extra_flags=[f"--add-dir={tmp_path / 'passed'}"])
    off = own(json.loads(got.settings_file.text)[skills.OVERRIDES], homes)
    assert off == {"beta": "off", "gamma": "off", "theta": "off", "iota": "off"}


def test_codex_lists_its_roots_and_names_a_skill_by_its_file(homes):
    codex_skills(homes)
    (homes["project"] / ".git").mkdir()
    got = skills.installed("codex", str(homes["project"]), env_of(homes))
    assert sorted(item.name for item in got) == ["four", "imagegen", "one", "three"]
    four = next(item for item in got if item.name == "four")
    assert four.alias == "four-folder" and four.kept(["four-folder"])
    assert four.path == str(homes["project"] / ".agents" / "skills" / "four-folder"
                            / skills.SKILL_FILE)


def test_a_harness_without_the_row_lists_nothing(homes):
    claude_skills(homes)
    assert skills.installed("grok", str(homes["project"]), env_of(homes)) == ()


# -- Claude ---------------------------------------------------------------------------------------


def test_claude_switches_off_every_skill_not_kept_in_a_hash_named_file(homes):
    claude_skills(homes)
    got = compose_claude(homes, skills=["alpha"])
    text = got.settings_file.text
    digest = skills.digest(text)
    assert Path(got.settings_file.path).name == f"{digest}.json"
    assert Path(got.settings_file.path).parent.name == skills.SETTINGS_DIR
    assert settings_args(got.argv) == [got.settings_file.path]
    assert own(json.loads(text)[skills.OVERRIDES], homes) == {"beta": "off", "gamma": "off"}
    assert got.skills_hash == digest and got.values[skills.DIGEST] == digest
    assert got.env[skills.BUNDLED_ENV] == "1"
    assert json.loads(text)[skills.BUNDLED_KEY] is True
    assert any("toolkit:delta" in line and "shared:eps" in line for line in got.warnings)


def test_the_same_skill_set_gives_the_same_bytes_and_hash(homes):
    claude_skills(homes)
    first = compose_claude(homes, skills=["alpha", "bundled"])
    again = compose.context(claude_values(homes, skills=["bundled", "alpha"]),
                            request_id="r2", session_id=SID, modules=frozenset(),
                            env=env_of(homes))
    second = claude.compose(claude_values(homes, skills=["bundled", "alpha"]), again)
    assert first.settings_file == second.settings_file
    assert first.skills_hash == second.skills_hash
    assert skills.BUNDLED_ENV not in first.env
    assert skills.BUNDLED_KEY not in json.loads(first.settings_file.text)
    # Keeping the bundled skills or not is part of the set, so of the digest.
    assert compose_claude(homes, skills=["alpha"]).skills_hash != first.skills_hash


def test_a_skill_installed_later_changes_the_hash_and_is_off(homes):
    claude_skills(homes)
    before = compose_claude(homes, skills=["alpha"])
    skill(homes["claude"] / "skills", "zeta")
    after = compose_claude(homes, skills=["alpha"])
    assert after.skills_hash != before.skills_hash
    assert json.loads(after.settings_file.text)[skills.OVERRIDES]["zeta"] == "off"


def test_the_settings_row_is_merged_into_the_same_file(homes, tmp_path):
    claude_skills(homes)
    role = tmp_path / "role.json"
    role.write_text(json.dumps({"env": {"ROLE": "builder"},
                               "skillOverrides": {"alpha": "name-only"}}), encoding="utf-8")
    got = compose_claude(homes, skills=["alpha"], settings=str(role))
    assert str(role) not in got.argv
    assert settings_args(got.argv) == [got.settings_file.path]
    held = json.loads(got.settings_file.text)
    assert held["env"] == {"ROLE": "builder"}
    assert own(held[skills.OVERRIDES], homes) == {"alpha": "name-only", "beta": "off",
                                                  "gamma": "off"}


def test_a_claude_launch_without_the_row_composes_as_before(homes):
    claude_skills(homes)
    got = compose_claude(homes)
    assert got.skills_hash is None and skills.DIGEST not in got.values
    assert skills.BUNDLED_ENV not in got.env
    if got.settings_file is not None:
        assert skills.OVERRIDES not in json.loads(got.settings_file.text)


# -- Codex ----------------------------------------------------------------------------------------


def codex_values(homes, **more) -> dict[str, object]:
    return {"harness": "codex", "cwd": str(homes["project"]), "target": "terminal", **more}


def compose_codex(homes, modules=frozenset(), **more):
    values = codex_values(homes, **more)
    ctx = compose.context(values, request_id="r1", modules=modules, env=env_of(homes))
    return codex.compose(values, ctx)


def override_of(argv, flag: str) -> list[dict]:
    argv = list(argv)
    found = [argv[i + 1] for i, token in enumerate(argv)
             if token == flag and argv[i + 1].startswith("skills.config=")]
    assert len(found) == 1
    return tomllib.loads(found[0].replace("skills.config=", "value = ", 1))["value"]


def test_codex_switches_off_every_skill_not_kept_by_its_path(homes):
    codex_skills(homes)
    (homes["work"] / ".git").mkdir()
    got = compose_codex(homes, skills=["one", "four"])
    entries = override_of(got.argv, "-c")
    assert entries == [
        {"path": str(homes["home"] / ".agents" / "skills" / "three" / "SKILL.md"),
         "enabled": False},
        {"path": str(homes["codex"] / "skills" / ".system" / "imagegen" / "SKILL.md"),
         "enabled": False}]
    assert got.skills_hash is not None and got.values[skills.DIGEST] == got.skills_hash


def test_codex_under_the_host_passes_the_override_as_an_option(homes, monkeypatch):
    codex_skills(homes)
    (homes["project"] / ".git").mkdir()
    monkeypatch.setattr(compose, "host_script", lambda: "/bin/host")
    got = compose_codex(homes, modules=frozenset({"turns"}), skills=["one"])
    assert got.mode == "host"
    assert len(override_of(got.argv, "--option")) == 3


def test_codex_gives_the_same_hash_for_the_same_skill_set(homes):
    codex_skills(homes)
    first = compose_codex(homes, skills=["one"])
    second = compose_codex(homes, skills=["one"])
    assert first.skills_hash == second.skills_hash
    skill(homes["codex"] / "skills", "two")
    assert compose_codex(homes, skills=["one"]).skills_hash != first.skills_hash


# -- a harness that can't carry it ----------------------------------------------------------------


@pytest.mark.parametrize("harness", ["grok", "muse"])
def test_a_plain_harness_refuses_the_row(harness):
    why = plain.not_carried(harness, "skills")
    assert why is not None and why[0].startswith(f"{harness} launches take no skills")
    assert "Claude, Codex and OpenCode sessions" in why[0]
    with pytest.raises(plain.NotCarried) as caught:
        plain.refuse_not_carried(harness, {"skills": ["alpha"]})
    assert caught.value.row == "skills"


def test_writing_skill_uses_the_tools_listing_then_its_account_first(homes, monkeypatch):
    project = skill(homes["project"] / ".agents" / "skills", "rules", "write-as-anna")
    own_dir = homes["home"] / "other"
    own = skill(own_dir, "own", "write-as-anna")
    other_dir = homes["home"] / "another"
    skill(other_dir, "other", "write-as-anna")
    monkeypatch.setattr(place, "harnesses", lambda **_: ({
        "claude": place.Harness("claude", other_dir, None),
        "codex": place.Harness("codex", own_dir, None),
    }, []))
    cwd = str(homes["project"])
    env = env_of(homes)
    assert skills.writing_main("write-as-anna", "codex", cwd, env) == project
    assert skills.writing_main("write-as-anna", "pi", cwd, env) == other_dir / "other" / "SKILL.md"
    assert skills.writing_main("write-as-anna", "codex", str(homes["work"]), env) == own
    assert skills.writing_main("./.agents/skills/rules", "pi", cwd, env) == project


def test_writing_pages_report_bad_places_and_skip_files_without_one(tmp_path):
    for leaf, text in (
        ("SKILL.md", "---\nplace: drafts\n---\nMain page"),
        ("applications.md", "---\nplace: drafts, code pull-request\n---\nDraft rules"),
        ("notes.md", "place: drafts"),
        ("bad.md", "---\nplace: drafts, typo\n---\n"),
        ("empty.md", "---\nplace:\n---\n"),
        ("other/reviews.md", "---\nplace: \"tool CodeHost, site *, app example\"\n---\n"),
        ("other/deep/extra.md", "---\nplace: drafts\n---\n"),
    ):
        path = tmp_path / leaf
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    pages, invalid = skills.writing_pages(tmp_path)
    assert [(page.name, page.places) for page in pages] == [
        ("applications", ("drafts", "code pull-request")),
        ("reviews", ("tool CodeHost", "site *", "app example")),
    ]
    assert invalid == (tmp_path / "bad.md", tmp_path / "empty.md")


def test_writing_skill_is_a_choice_for_one_agent():
    assert "writing_skill" in presets.PER_SEAT
    assert catalog.launcher()["writing_skill"].default == ""


def test_launch_refuses_a_missing_or_unreadable_writing_skill(homes):
    def context(name):
        return compose.context(claude_values(homes, writing_skill=name), request_id="r1",
                               modules=frozenset(), env=env_of(homes))

    with pytest.raises(compose.Unreadable, match="can't be found"):
        context("write-as-anna")
    main = skill(homes["claude"] / "skills", "write-as-anna")
    assert context("write-as-anna").writing_main == main
    main.write_bytes(b"\xff")
    with pytest.raises(compose.Unreadable, match="can't be read"):
        context(str(main.parent))


@pytest.mark.parametrize(("harness", "target", "identity"), [
    ("antigravity", "terminal", ""),
    ("copilot", "terminal", ""),
    ("grok", "terminal", ""),
    ("muse", "headless", "writer"),
])
def test_launch_refuses_writing_skill_where_neither_part_can_reach(homes, harness, target,
                                                                  identity):
    values = {"harness": harness, "target": target, "identity": identity,
              "writing_skill": "write-as-anna"}
    with pytest.raises(plain.NotCarried) as caught:
        compose.context(values, request_id="r1", modules=frozenset(), env=env_of(homes))
    assert caught.value.row == "writing_skill"
    assert "neither writing rules nor a stop" in caught.value.problem
    assert "--target acp" in caught.value.hint
