"""Harness folders comms reads from the core table."""

from pathlib import Path
from types import SimpleNamespace

from moxi import paths as core_paths
from moxi_comms.adapters.codex import CodexAdapter


def cache_source(env: dict[str, str]) -> str:
    adapter = object.__new__(CodexAdapter)
    adapter.agent = SimpleNamespace(env=lambda: env)
    return adapter.cache_source()


def test_codex_cache_source_uses_the_agents_env(monkeypatch, tmp_path):
    home = tmp_path / "agent"
    home_env = {"USERPROFILE" if core_paths._WINDOWS else "HOME": str(home)}
    assert Path(cache_source({**home_env, "CODEX_HOME": "~/alt"})) == (
        home / "alt" / "sessions")

    monkeypatch.setattr(core_paths, "_WINDOWS", True)
    assert Path(cache_source({"USERPROFILE": "C:/Users/moxi"})) == Path(
        "C:/Users/moxi/.codex/sessions")
