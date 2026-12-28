"""Grok's saved folder trust is read only, using the key for this launch."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from moxi_launcher import grok_trust


@pytest.fixture
def launch(tmp_path):
    home = tmp_path / "home"
    work = home / "work"
    work.mkdir(parents=True)
    record = home / ".grok" / grok_trust.TRUST_FILE
    record.parent.mkdir()
    return home, work, record


def home_env(home: Path) -> dict[str, str]:
    return {"HOME": str(home), "USERPROFILE": str(home)}


def entry(key: Path | str, *, trusted: str = "false") -> str:
    return f"[folders.{json.dumps(str(key), ensure_ascii=False)}]\ntrusted = {trusted}\n"


def read_record(record: Path, text: str, cwd: Path, env: dict[str, str]) -> str | None:
    data = text.encode("utf-8")
    record.write_bytes(data)
    line = grok_trust.hold_line(str(cwd), env)
    assert record.read_bytes() == data
    return line


def test_no_record_is_created(launch):
    home, work, record = launch
    assert grok_trust.hold_line(str(work), home_env(home)) is None
    assert not record.exists()


@pytest.mark.parametrize("text", ["", "version = 1\n", "[folders]\n",
                                  "[folders]\nrelative = 0\n"])
def test_missing_entry(launch, text):
    home, work, record = launch
    assert read_record(record, text, work, home_env(home)) is None


def test_saved_yes(launch):
    home, work, record = launch
    assert read_record(record, entry(work, trusted="true"), work, home_env(home)) is None


def test_saved_no_names_the_record(launch):
    home, work, record = launch
    line = read_record(record, entry(work), work, home_env(home))
    assert "holds this folder as untrusted" in line
    assert str(record) in line
    assert "Grok decides" in line


@pytest.mark.parametrize("text", ["[bad", 'folders = "bad"', "[folders]\n{key} = 1",
                                  "[folders.{key}]", '[folders.{key}]\ntrusted = "false"',
                                  "[folders.{key}]\ntrusted = 0"])
def test_malformed_record_names_the_file(launch, text):
    home, work, record = launch
    text = text.format(key=json.dumps(str(work)))
    line = read_record(record, text, work, home_env(home))
    assert "trust record can't be read" in line
    assert str(record) in line
    assert "Grok decides" in line


def test_non_file_record_is_unreadable(launch):
    home, work, record = launch
    record.mkdir()
    assert "trust record can't be read" in grok_trust.hold_line(str(work), home_env(home))
    assert record.is_dir()


def test_uses_the_launch_grok_home(launch):
    home, work, default_record = launch
    grok_dir = work / "another-grok"
    grok_dir.mkdir()
    env = {**home_env(home), "GROK_HOME": str(grok_dir)}
    assert "untrusted" in read_record(grok_dir / default_record.name, entry(work), work, env)
    assert not default_record.exists()


def test_relative_grok_home_cannot_place_the_trust_store(launch):
    home, work, default_record = launch
    grok_dir = work / "another-grok"
    grok_dir.mkdir()
    env = {**home_env(home), "GROK_HOME": grok_dir.name}
    line = read_record(grok_dir / default_record.name, entry(work, trusted="true"), work, env)
    assert "trust record can't be read" in line
    assert "Grok needs an absolute home" in line


def test_only_the_project_key_counts(launch):
    home, work, record = launch
    (work / ".git").mkdir()
    sub = work / "sub"
    sub.mkdir()
    obsolete = json.dumps(str(work / "removed"))
    other_entries = f"[folders]\n{obsolete} = 42\n" + entry(home) + entry(sub)
    assert read_record(record, other_entries + entry(work, trusted="true"),
                       sub, home_env(home)) is None
    assert "untrusted" in read_record(record, entry(sub, trusted="true") + entry(work),
                                       sub, home_env(home))


def test_plain_subdirectory_has_its_own_key(launch):
    home, work, record = launch
    sub = work / "sub"
    sub.mkdir()
    assert read_record(record, entry(work), sub, home_env(home)) is None


def test_home_repository_uses_the_work_dir(launch):
    home, work, record = launch
    (home / ".git").mkdir()
    assert read_record(record, entry(home), work, home_env(home)) is None
    assert "untrusted" in read_record(record, entry(work), work, home_env(home))


@pytest.mark.parametrize("layout", ["nested", "submodule", "linked", "bare", "separate"])
def test_git_layouts(launch, layout):
    home, work, record = launch
    (work / ".git").mkdir()
    checkout = work / "checkout"
    sub = checkout / "sub"
    sub.mkdir(parents=True)
    key = checkout
    if layout == "nested":
        (checkout / ".git").mkdir()
    else:
        git_dirs = {
            "submodule": work / ".git" / "modules" / "checkout",
            "linked": work / ".git" / "worktrees" / "checkout",
            "bare": home / "bare.git" / "worktrees" / "checkout",
            "separate": home / "separate",
        }
        git_dir = git_dirs[layout]
        git_dir.mkdir(parents=True)
        (checkout / ".git").write_text(f"gitdir: {git_dir}\n", encoding="utf-8")
        if layout in ("linked", "bare"):
            (git_dir / "commondir").write_text("../..\n", encoding="utf-8")
        if layout == "linked":
            key = work

    assert "untrusted" in read_record(record, entry(key), sub, home_env(home))
    other = checkout if key == work else work
    assert read_record(record, entry(other), sub, home_env(home)) is None


def test_symlink_finds_the_repository_decision(launch):
    home, work, record = launch
    (work / ".git").mkdir()
    sub = work / "sub"
    sub.mkdir()
    link = home / "alias"
    try:
        link.symlink_to(sub, target_is_directory=True)
    except OSError as exc:
        if os.name != "nt" or exc.winerror != 1314:
            raise
        pytest.skip("Windows account cannot make directory symlinks")
    assert "untrusted" in read_record(record, entry(work), link, home_env(home))


@pytest.mark.skipif(os.name != "nt", reason="Windows drive letters and TOML literal paths")
def test_windows_key_can_use_a_lowercase_drive_letter(launch):
    home, work, record = launch
    key = str(work)[0].lower() + str(work)[1:]
    assert "untrusted" in read_record(record, f"[folders.'{key}']\ntrusted = false\n",
                                       work, home_env(home))
