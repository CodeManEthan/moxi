"""Harness folders turns reads from the core table."""

from pathlib import Path

from moxi import paths as core_paths
from moxi_turns import additions, codex_user


def test_codex_dir_uses_a_windows_profile_without_home(monkeypatch):
    monkeypatch.setattr(core_paths, "_WINDOWS", True)

    assert codex_user.codex_dir({"USERPROFILE": "C:/Users/moxi"}) == Path(
        "C:/Users/moxi/.codex")


def test_codex_dir_expands_tilde_then_keeps_realpath(tmp_path):
    target = tmp_path / "target"
    target.mkdir()
    link = tmp_path / "link"
    link.symlink_to(target, target_is_directory=True)
    env = {"USERPROFILE" if core_paths._WINDOWS else "HOME": str(tmp_path),
           "CODEX_HOME": "~/link"}

    assert codex_user.codex_dir(env) == target.resolve()


def test_codex_policy_reads_the_core_resolved_dir(tmp_path):
    config = tmp_path / "codex" / "config.toml"
    config.parent.mkdir()
    config.write_text("[shell_environment_policy]\nexclude = ['TOKEN']\n",
                      encoding="utf-8")

    assert additions.codex_legacy_policy({"CODEX_HOME": str(config.parent)}) == (
        "exclude",)
