"""Harness folders loadout reads from the core table."""

from pathlib import Path

from moxi import paths as core_paths
from moxi_loadout import harness


def test_harness_dirs_use_a_windows_profile_without_home(monkeypatch):
    monkeypatch.setattr(core_paths, "_WINDOWS", True)
    env = {"USERPROFILE": "C:/Users/moxi"}

    assert harness.claude_json(env) == Path("C:/Users/moxi/.claude.json")
    assert harness.codex_home(env) == Path("C:/Users/moxi/.codex")
    assert harness.opencode_home(env) == Path("C:/Users/moxi/.config/opencode")


def test_configured_harness_dirs_expand_under_the_supplied_home(tmp_path):
    home = tmp_path / "supplied"
    env = {"USERPROFILE" if core_paths._WINDOWS else "HOME": str(home),
           "CLAUDE_CONFIG_DIR": "~/claude",
           "CODEX_HOME": "~/codex", "OPENCODE_CONFIG_DIR": "~/opencode"}

    assert harness.claude_json(env) == home / "claude" / ".claude.json"
    assert harness.codex_home(env) == home / "codex"
    assert harness.opencode_home(env) == home / "opencode"
