"""Harness folders sessions reads from the core table."""

from pathlib import Path

from moxi import paths as core_paths
from moxi_sessions import claude, retention
from moxi_sessions.source import codex_root


def test_harness_dirs_use_a_windows_profile_without_home(monkeypatch):
    monkeypatch.setattr(core_paths, "_WINDOWS", True)
    env = {"USERPROFILE": "C:/Users/moxi"}

    assert claude.projects_root(env) == Path("C:/Users/moxi/.claude/projects")
    assert codex_root(env) == Path("C:/Users/moxi/.codex/sessions")
    assert retention.claude_settings(env) == Path(
        "C:/Users/moxi/.claude/settings.json")
    assert retention.codex_home(env) == Path("C:/Users/moxi/.codex")
