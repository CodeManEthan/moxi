"""Harness folders launcher reads from the core table."""

from pathlib import Path
from types import SimpleNamespace

from moxi import paths as core_paths, place as core_place
from moxi_launcher import catalog, codex_trust, doctor, presets, recycle, seed


def test_launcher_sites_use_a_windows_profile_without_home(monkeypatch, tmp_path):
    monkeypatch.setattr(core_paths, "_WINDOWS", True)
    monkeypatch.setattr(core_place.os.path, "abspath", lambda path: str(path))
    env = {"USERPROFILE": "C:/Users/moxi",
           "MOXI_HOME": str(tmp_path / "moxi")}
    row = SimpleNamespace(base_env={}, env={})
    cache = SimpleNamespace(projects_root=lambda given: given)

    assert codex_trust.config_file(env) == Path("C:/Users/moxi/.codex/config.toml")
    assert presets._agents_dir("codex", env) == Path("C:/Users/moxi/.codex/agents")
    assert seed.config_file(env) == Path("C:/Users/moxi/.claude.json")
    assert seed.settings_file(env) == Path("C:/Users/moxi/.claude/settings.json")
    assert Path(recycle.codex_sessions(row, env)) == Path(
        "C:/Users/moxi/.codex/sessions")
    assert recycle.claude_projects(cache, row) is None


def test_launch_record_homes_expand_under_the_recorded_home(tmp_path):
    home = tmp_path / "launch"
    home_name = "USERPROFILE" if core_paths._WINDOWS else "HOME"
    row = SimpleNamespace(
        base_env={home_name: str(home), "CLAUDE_CONFIG_DIR": "~/claude",
                  "CODEX_HOME": "~/codex"}, env={})
    cache = SimpleNamespace(projects_root=lambda given: given)

    assert Path(recycle.claude_projects(cache, row)) == home / "claude" / "projects"
    assert Path(recycle.codex_sessions(row, {})) == home / "codex" / "sessions"


def _recorded(home: Path, **names) -> dict:
    """A recorded base environment that names `home` as the home on any system."""
    return {"HOME": str(home), "USERPROFILE": str(home), **names}


def test_a_record_without_claude_config_dir_is_under_its_own_home(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "now-claude"))
    home = tmp_path / "launch"
    cache = SimpleNamespace(projects_root=lambda given: given)
    for base in (_recorded(home), _recorded(home, CLAUDE_CONFIG_DIR=""),
                 _recorded(home, ANTHROPIC_API_KEY=None)):
        row = SimpleNamespace(harness="claude", base_env=base, env={})
        assert Path(recycle.claude_projects(cache, row)) == home / ".claude" / "projects"


def test_a_record_that_proves_no_claude_home_keeps_the_configured_root(tmp_path):
    home = tmp_path / "launch"
    cache = SimpleNamespace(projects_root=lambda given: given)
    for harness, base in (("claude", None), ("claude", {}),
                          ("claude", {"PATH": str(tmp_path / "bin")}),
                          ("claude", _recorded(home, CLAUDE_CONFIG_DIR=None)),
                          ("codex", _recorded(home))):
        row = SimpleNamespace(harness=harness, base_env=base, env={})
        assert recycle.claude_projects(cache, row) is None
    row = SimpleNamespace(harness="claude", base_env=_recorded(home), env={})
    assert recycle.claude_projects(SimpleNamespace(), row) is None


def test_a_recorded_claude_config_dir_still_wins(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "now-claude"))
    home = tmp_path / "launch"
    row = SimpleNamespace(
        harness="claude", env={},
        base_env=_recorded(home, CLAUDE_CONFIG_DIR=str(tmp_path / "launch-claude")))
    cache = SimpleNamespace(projects_root=lambda given: given)
    assert Path(recycle.claude_projects(cache, row)) == (
        tmp_path / "launch-claude" / "projects")


def test_an_empty_recorded_codex_home_falls_through_to_the_launch(tmp_path):
    launch_home = tmp_path / "launch-codex"
    row = SimpleNamespace(base_env={"CODEX_HOME": ""},
                          env={"CODEX_HOME": str(launch_home)})

    assert Path(recycle.codex_sessions(row, {})) == launch_home / "sessions"


def test_an_empty_launch_codex_home_falls_through_to_the_process(tmp_path):
    process_home = tmp_path / "process-codex"
    row = SimpleNamespace(base_env={}, env={"CODEX_HOME": ""})

    assert Path(recycle.codex_sessions(row, {"CODEX_HOME": str(process_home)})) == (
        process_home / "sessions")


def test_every_shipped_catalog_has_an_agent_test_row():
    rows = doctor.harness_table.built_in()
    assert all(name in rows and (rows[name].programs or rows[name].tool_marks)
               for name in catalog.HARNESSES)


def test_a_catalog_without_an_agent_test_row_warns_beside_a_removed_flag(monkeypatch):
    rows = doctor.harness_table.built_in()
    rows.pop("grok")
    monkeypatch.setattr(doctor.harness_table, "known", lambda env=None: rows)
    changed = SimpleNamespace(command="grok --help", removed=("--needed",), error=None,
                              version=None)

    found = list(doctor.catalog_rows(SimpleNamespace(
        harness="grok", missing=False, helps=(changed,))))

    assert [(row.name, row.state) for row in found] == [
        ("catalog.grok", "fail"), ("catalog.grok.table", "warn")]
    assert "grok --help no longer lists --needed" in found[0].detail
    assert "catalog grok has no harnesses row naming its programs" in found[1].detail
    # With no row in the table the harness goes by its own name.
    assert found[0].problem == ("grok no longer has a flag the launcher sets, so a launch "
                                "that sets it would be refused")
    assert found[0].fix_words == ("Update moxi-launcher, or install the harness version "
                                  "its catalog was checked against")
    assert found[0].fix_command is None
    assert found[1].problem == ("No harnesses row names this harness's programs, so its "
                                "shells can't be told from yours")
    assert found[1].fix_words == (
        "Add a row that names its programs: moxi config set moxi harnesses --add "
        "'{name = \"grok\", programs = [...]}'")
    # The programs are the person's to fill in, so no command stands beside the words.
    assert found[1].fix == found[1].fix_words and found[1].fix_command is None


def test_an_uninstalled_catalog_keeps_its_table_warning(monkeypatch):
    rows = doctor.harness_table.built_in()
    rows.pop("grok")
    monkeypatch.setattr(doctor.harness_table, "known", lambda env=None: rows)
    help_ = catalog.load("grok").helps[0]
    diff = catalog.Diff("grok", (catalog.HelpDiff(help_, missing=True),))

    found = list(doctor.catalog_rows(diff))

    assert diff.missing is True
    assert [(row.name, row.state) for row in found] == [
        ("catalog.grok", "off"), ("catalog.grok.table", "warn")]
