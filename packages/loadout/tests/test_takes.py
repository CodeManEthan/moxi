"""The one table of what each harness takes (`moxi_loadout.takes`)."""

from __future__ import annotations

import pytest

from moxi import harnesses

from moxi_loadout import harness, takes


def test_every_row_is_a_harness_the_core_knows():
    assert set(takes.ROWS) <= set(harnesses.built_in())
    assert all(name == row.name for name, row in takes.ROWS.items())


def test_a_run_goes_through_the_cores_table_then_loadouts_own_rows():
    assert takes.names(["claude", "codex"]) == ["claude", "codex", "pi"]
    assert takes.names(["pi", "claude", "sample"]) == ["pi", "claude", "sample"]


@pytest.mark.parametrize("name", list(takes.ROWS))
def test_a_harnesss_files_are_in_its_home(name, tmp_path, monkeypatch):
    env = harnesses.built_in()[name].own_dir_env
    monkeypatch.setenv(env, str(tmp_path / "elsewhere"))
    row = takes.ROWS[name]
    assert harness.settings_file(name) == tmp_path / "elsewhere" / row.settings_name
    assert harness.global_file(name) == tmp_path / "elsewhere" / row.global_name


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
