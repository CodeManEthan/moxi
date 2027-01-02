"""The one table of what each harness takes (`moxi_loadout.takes`)."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from moxi import harnesses, paths

from moxi_loadout import borrowed, convert, entries, harness, settings, takes


def test_every_row_is_a_harness_the_core_knows():
    assert set(takes.ROWS) <= set(harnesses.built_in())
    assert all(name == row.name for name, row in takes.ROWS.items())


@pytest.mark.parametrize("name", ("codex", "grok", "muse", "opencode", "pi"))
def test_shared_skills_have_both_scopes(name):
    for prefix, project in (("~/", False), ("", True)):
        paths = {rule.path for rule in borrowed.sources(name, "skill", project=project)}
        assert f"{prefix}.agents/skills" in paths


def test_opencode_skill_switches_match_launcher():
    packages = Path(__file__).resolve().parents[2]
    preview = packages / "launcher" / "src" / "moxi_launcher" / "start_preview.py"
    if not preview.is_file():
        pytest.skip("launcher's source isn't in this checkout")
    tree = ast.parse(preview.read_text(encoding="utf-8"))
    assignments = {stmt.targets[0].id: stmt.value for stmt in tree.body
                   if isinstance(stmt, ast.Assign) and isinstance(stmt.targets[0], ast.Name)}
    switches = tuple(ast.literal_eval(assignments[name]) for name in (
        "OPENCODE_DISABLE_CLAUDE_CODE_ENV",
        "OPENCODE_DISABLE_CLAUDE_CODE_SKILLS_ENV",
        "OPENCODE_DISABLE_EXTERNAL_SKILLS_ENV",
    ))
    on = ast.literal_eval(assignments["_SWITCHED"].args[0])
    for project in (False, True):
        rules = borrowed.sources("opencode", "skill", project=project, env={})
        claude = next(rule for rule in rules if rule.owner == "claude")
        assert claude.env_switches == switches
        for switch in switches:
            for value in on:
                remaining = borrowed.sources("opencode", "skill", project=project,
                                             env={switch: value})
                assert claude not in remaining
                assert bool(remaining) is (switch != switches[-1])


def test_a_run_goes_through_the_cores_table_then_loadouts_own_rows():
    assert takes.names(["claude", "codex"]) == ["claude", "codex", "pi", "grok", "muse",
                                                "antigravity"]
    assert takes.names(["pi", "claude", "sample"]) == ["pi", "claude", "sample", "grok", "muse",
                                                       "antigravity"]


def test_every_harness_has_a_place_in_a_project_for_what_it_takes():
    """One left out of the setting's default would read `blocked` in every project."""
    dirs = settings.read().project_dirs
    for row in takes.ROWS.values():
        assert "skills" in dirs[row.name], row.name
        assert "agents" in dirs[row.name] or row.agent.form is None, row.name


@pytest.mark.parametrize("name", list(takes.ROWS))
def test_a_harnesss_files_are_in_its_home(name, tmp_path, monkeypatch):
    env = harnesses.built_in()[name].own_dir_env
    if env:
        monkeypatch.setenv(env, str(tmp_path / "elsewhere"))
        expected = tmp_path / "elsewhere"
    elif harnesses.built_in()[name].config_dir.startswith("~/"):
        # No variable moves it: its folder is under the home, whatever XDG_CONFIG_HOME says.
        monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "elsewhere"))
        expected = paths.home() / harnesses.built_in()[name].config_dir.removeprefix("~/")
    else:
        monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "elsewhere"))
        expected = tmp_path / "elsewhere" / name
    row = takes.ROWS[name]
    assert harness.settings_file(name) == expected / row.settings_name
    assert harness.global_file(name) == expected / row.global_name


def test_opencode_places_under_the_config_home_whatever_its_variable_says(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    assert harness.home("opencode") == tmp_path / "config" / "opencode"
    monkeypatch.setenv("OPENCODE_CONFIG_DIR", str(tmp_path / "elsewhere"))
    assert harness.home("opencode") == tmp_path / "elsewhere"
    assert harness.opencode_xdg_home() == tmp_path / "config" / "opencode"


def test_loadout_names_a_place_only_where_the_cores_table_has_none(tmp_path, monkeypatch):
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(tmp_path / "pi-agent"))
    assert harness.place_dir("pi", "skill") == tmp_path / "pi-agent" / "skills"
    assert harness.place_dir("pi", "agent") is None
    assert harness.place_dir("claude", "skill") is None
    assert harness.place_dir("sample", "skill") is None


def test_a_harness_without_a_row_has_no_files():
    assert harness.settings_file("sample") is None
    with pytest.raises(KeyError):
        harness.home("sample")


def test_every_form_has_what_makes_it():
    made = {row.agent.form for row in takes.ROWS.values()} - {None, "as-is"}
    assert made == set(convert.CONVERTERS)
    written = {row.kind(kind).form for row in takes.ROWS.values()
               for kind in ("hook", "permissions", "mcp")} - {None}
    assert written == set(entries.WRITERS)


def test_a_kind_a_harness_does_not_take_says_so():
    for row in takes.ROWS.values():
        for kind in ("agent", "hook", "permissions", "mcp"):
            assert (row.kind(kind).form is None) == bool(row.kind(kind).off), (row.name, kind)


def test_a_harness_that_gets_a_made_agent_file_names_its_tools():
    for row in takes.ROWS.values():
        assert bool(row.tools) == (row.agent.form in convert.CONVERTERS), row.name
        own = [name for tool in row.tools if not tool.part for name in tool.names]
        assert len(own) == len(set(own)), row.name


def test_a_tools_names_in_claude_are_the_ones_the_table_uses():
    for row in takes.ROWS.values():
        for tool in row.tools:
            assert not set(tool.claude) & (
                set(takes.CLAUDE_ALIASES) | takes.CLAUDE_ONLY), tool
            # Only a call that reaches a hook can arrive otherwise than in Claude.
            assert tool.hook_names or not tool.hook_gap, tool


#: Where a harness's name stands in a tuple, list, set or dict outside the table, by file
#: and name, and why: each is one harness's own mechanism, not what a harness takes.
NAMED_OUTSIDE = {
    ("borrowed.py", "codex"): "Codex's own skill switches in config.toml",
    ("borrowed.py", "grok"): "Grok's own config.toml switches and folder trust",
    ("borrowed.py", "muse"): "Muse's own settings.json switches",
    ("entries.py", "antigravity"): "Antigravity's own hook file and runner table",
    ("entries.py", "claude"): "the Claude group that shares its command with Grok",
    ("entries.py", "grok"): "the Grok hook file and its shared Claude group",
    ("entries.py", "muse"): "Muse's own hook file and runner table",
    ("entries.py", "pi"): "Pi's own extension data file and runner table",
    ("grok_calls.py", "codex"): "Grok's codex tool set",
    ("hook_files.py", "antigravity"): "the harness argument of the Antigravity hook runner",
    ("hook_files.py", "claude"): "the Claude command Grok reads",
    ("hook_files.py", "grok"): "the harness argument of the Grok hook runner",
    ("hook_files.py", "muse"): "the harness argument of the Muse hook runner",
    ("hook_files.py", "pi"): "the harness argument of the Pi hook runner",
    ("install.py", "opencode"): "the row that says OpenCode's rules are out of order",
    ("view.py", "codex"): "the note of Codex's own switch for agents, in its config.toml",
}


def test_no_other_list_names_a_harness():
    """A list of harnesses written out anywhere else would miss the next row."""
    known = set(harnesses.built_in())
    found = set()
    for path in sorted(Path(takes.__file__).parent.glob("*.py")):
        if path.name == "takes.py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        # `__all__` names functions, and a converter may go by its harness's name.
        tree.body = [node for node in tree.body if not (
            isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == "__all__")]
        for node in ast.walk(tree):
            if isinstance(node, ast.Tuple | ast.List | ast.Set):
                parts = node.elts
            elif isinstance(node, ast.Dict):
                parts = [*node.keys, *node.values]
            else:
                continue
            found |= {(path.name, part.value) for part in parts
                      if isinstance(part, ast.Constant) and part.value in known}
    assert found == set(NAMED_OUTSIDE)
