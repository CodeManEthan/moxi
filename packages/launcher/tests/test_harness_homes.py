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
    assert recycle.codex_sessions(row, env) == str(Path(
        "C:/Users/moxi/.codex/sessions"))
    assert recycle.claude_projects(cache, row) is None


def test_launch_record_homes_expand_under_the_recorded_home():
    row = SimpleNamespace(
        base_env={"HOME": "/launch", "CLAUDE_CONFIG_DIR": "~/claude",
                  "CODEX_HOME": "~/codex"}, env={})
    cache = SimpleNamespace(projects_root=lambda given: given)

    assert recycle.claude_projects(cache, row) == "/launch/claude/projects"
    assert recycle.codex_sessions(row, {}) == "/launch/codex/sessions"


def test_every_shipped_catalog_has_an_agent_test_row():
    rows = doctor.harness_table.built_in()
    assert all(name in rows and (rows[name].programs or rows[name].tool_marks)
               for name in catalog.HARNESSES)


def test_a_catalog_without_an_agent_test_row_warns(monkeypatch):
    rows = doctor.harness_table.built_in()
    rows.pop("grok")
    monkeypatch.setattr(doctor.harness_table, "known", lambda: rows)

    row = doctor.catalog_row(catalog.Diff("grok", ()))

    assert row.state == "warn"
    assert "catalog grok has no harnesses row naming its programs" in row.detail
