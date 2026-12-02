"""Harness folders cache reads from the core table."""

from pathlib import Path

from moxi import paths as core_paths
from moxi_cache import watch


def test_sessions_dir_uses_the_core_rule(monkeypatch, tmp_path):
    home = tmp_path / "home"
    env = {"USERPROFILE" if core_paths._WINDOWS else "HOME": str(home)}
    assert watch.sessions_dir(env) == home / ".claude" / "sessions"
    assert watch.sessions_dir({**env, "CLAUDE_CONFIG_DIR": "~/alt"}) == (
        home / "alt" / "sessions")

    monkeypatch.setattr(core_paths, "_WINDOWS", True)
    assert watch.sessions_dir({"USERPROFILE": "C:/Users/moxi"}) == Path(
        "C:/Users/moxi/.claude/sessions")
