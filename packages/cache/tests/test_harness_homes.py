"""Harness folders cache reads from the core table."""

from pathlib import Path

from moxi import paths as core_paths
from moxi_cache import watch


def test_sessions_dir_uses_the_core_rule(monkeypatch):
    assert watch.sessions_dir({"HOME": "/h"}) == Path("/h/.claude/sessions")
    assert watch.sessions_dir(
        {"HOME": "/h", "CLAUDE_CONFIG_DIR": "~/alt"}) == Path(
            "/h/alt/sessions")

    monkeypatch.setattr(core_paths, "_WINDOWS", True)
    assert watch.sessions_dir({"USERPROFILE": "C:/Users/moxi"}) == Path(
        "C:/Users/moxi/.claude/sessions")
