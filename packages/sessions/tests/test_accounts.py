"""Core account roots: order, reads, misses, environment placement and deduplication."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest
from conftest import write_config
from moxi import accounts as core_accounts
from moxi import archives as core_archives
from moxi import config as core_config
from moxi_dev.testing import need_symlinks

from moxi_sessions import api, catalog, cli, readguard
from moxi_sessions.shape import CLAUDE, CODEX, OPENCODE, PI
from moxi_sessions.source import HarnessRoot, LIVE, roots
from moxi_sessions.testing import ClaudeTranscript

SID = "0190b000-0000-7000-8000-000000009001"
OTHER_SID = "0190b000-0000-7000-8000-000000009002"
MISSING_SID = "0190b000-0000-7000-8000-000000009099"


@pytest.fixture
def accounts(tmp_path, monkeypatch, own_config):
    home = tmp_path / "home"
    own = home / ".claude"
    other = home / ".claude-other"
    third = home / ".claude-third"
    for account_dir in (own, other, third):
        (account_dir / "projects").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.delenv("CODEX_HOME", raising=False)
    catalog.reset()
    yield {"home": home, "own": own, "other": other, "third": third,
           "config": own_config}
    catalog.reset()


def account(account_id: str, home: str | Path, *, harness: str = CLAUDE,
            default: bool = False) -> dict:
    return {"id": account_id, "harness": harness, "name": account_id.title(),
            "home": str(home), "default": default}


def configure(*rows: dict) -> None:
    core_config.set_value("moxi", "accounts", list(rows), by="test")


def transcript(account_dir: Path, session_id: str, text: str) -> ClaudeTranscript:
    made = ClaudeTranscript(account_dir / "projects", session_id=session_id)
    made.user(text, origin="human")
    made.assistant(f"answer to {text}")
    made.write()
    return made


def run(capsys, *argv) -> tuple[int, str, str]:
    code = cli.main(list(argv), prog="moxi sessions")
    out, err = capsys.readouterr()
    return code, out, err


def test_a_session_only_in_the_second_account_is_found_and_listed(accounts, capsys):
    configure(account("own", "default", default=True),
              account("other", accounts["other"]))
    own_session = transcript(accounts["own"], OTHER_SID, "own account")
    other_session = transcript(accounts["other"], SID, "other account")

    code, out, err = run(capsys, "read", SID, "--harness", "claude", "--turns", "1")
    assert code == 0 and err == ""
    assert f"read from: {other_session.path}" in out and "other account" in out

    listings = api.corpus(CLAUDE)
    assert [listing.root for listing in listings] == [
        str(accounts["own"] / "projects"), str(accounts["other"] / "projects")]
    assert [{entry.source.session_id for entry in listing} for listing in listings] == [
        {own_session.session_id}, {other_session.session_id}]
    catalog.reset()
    listed = api.sessions_newest(harness=CLAUDE, limit=10)
    assert {row["session"] for row in listed["rows"]} == {
        own_session.session_id, other_session.session_id}


def test_the_reading_processs_own_account_wins_a_tie(accounts, capsys):
    configure(account("other", accounts["other"]),
              account("own", "default", default=True))
    own_session = transcript(accounts["own"], SID, "copy from own account")
    transcript(accounts["other"], SID, "copy from other account")

    code, out, err = run(capsys, "read", SID, "--harness", "claude", "--turns", "1")
    assert code == 0 and err == ""
    assert f"read from: {own_session.path}" in out
    assert "copy from own account" in out and "copy from other account" not in out


def test_a_miss_names_every_account_dir_probed(accounts, capsys):
    configure(account("own", "default", default=True),
              account("other", accounts["other"]),
              account("third", accounts["third"]))

    code, out, err = run(capsys, "read", MISSING_SID, "--harness", "claude")
    assert code == 1 and out == ""
    for account_dir in (accounts["own"], accounts["other"], accounts["third"]):
        assert f"{account_dir / 'projects'}: miss" in err


def test_no_configured_rows_keep_only_the_reading_processs_root(accounts, tmp_path):
    assert roots(CLAUDE) == (HarnessRoot(accounts["own"] / "projects", LIVE),)
    stated = tmp_path / "stated-projects"
    stated.mkdir()
    write_config(accounts["config"], f"[claude]\nprojects = '{stated}'\n")
    assert roots(CLAUDE) == (HarnessRoot(stated, LIVE),)


def test_account_homes_expand_tilde_from_the_handed_env(accounts):
    configure(account("other", "~/.claude-other"))
    env = {**os.environ, "HOME": str(accounts["home"]),
           "USERPROFILE": str(accounts["home"]),
           "CLAUDE_CONFIG_DIR": "~/.claude-third"}
    assert roots(CLAUDE, env) == (
        HarnessRoot(accounts["third"] / "projects", LIVE),
        HarnessRoot(accounts["other"] / "projects", LIVE),
        HarnessRoot(accounts["own"] / "projects", LIVE),
    )
    assert (CLAUDE, str(accounts["other"] / "projects")) in readguard.transcript_roots(env)


def test_codex_reads_every_configured_account_root(accounts):
    own = accounts["home"] / ".codex"
    other = accounts["home"] / ".codex-other"
    for account_dir in (own, other):
        (account_dir / "sessions").mkdir(parents=True)
    configure(account("codex-own", "default", harness=CODEX, default=True),
              account("codex-other", other, harness=CODEX))
    assert roots(CODEX) == (
        HarnessRoot(own / "sessions", LIVE),
        HarnessRoot(other / "sessions", LIVE),
    )


def test_an_archive_naming_the_live_root_through_a_link_is_dropped(accounts):
    need_symlinks()
    real = accounts["home"] / ".claude-real"
    (real / "projects").mkdir(parents=True)
    shutil.rmtree(accounts["own"])
    os.symlink(real, accounts["own"], target_is_directory=True)
    live = accounts["own"] / "projects"
    archive = real / "projects"
    write_config(accounts["config"], f"[claude]\narchives = ['{archive}']\n")
    assert roots(CLAUDE) == (HarnessRoot(live, LIVE),)


def test_an_archive_naming_the_live_root_with_other_case_is_dropped(accounts, monkeypatch):
    monkeypatch.setattr(core_accounts, "_CASELESS", True)
    monkeypatch.setattr(core_archives.sys, "platform", "darwin")
    live = accounts["own"] / "projects"
    archive = str(live).upper()
    write_config(accounts["config"], f"[claude]\narchives = ['{archive}']\n")
    assert roots(CLAUDE) == (HarnessRoot(live, LIVE),)


def test_archive_paths_are_not_resolved_while_roots_are_collected(accounts, monkeypatch):
    archive = accounts["home"] / "archive" / "projects"
    write_config(accounts["config"], f"[claude]\narchives = ['{archive}']\n")
    real_path_key = core_accounts.path_key
    real_realpath = os.path.realpath
    keyed: list[str] = []
    resolved: list[str] = []

    def unrelated(path) -> bool:
        return not core_archives.archive_related(os.fspath(path), str(archive))

    def path_key(path, env=None):
        keyed.append(os.fspath(path))
        assert unrelated(path)
        return real_path_key(path, env)

    def realpath(path, *args, **kwargs):
        resolved.append(os.fspath(path))
        assert unrelated(path)
        return real_realpath(path, *args, **kwargs)

    monkeypatch.setattr(core_accounts, "path_key", path_key)
    monkeypatch.setattr(os.path, "realpath", realpath)

    assert roots(CLAUDE)[-1] == HarnessRoot(archive, "archive")
    assert api.corpus(CLAUDE)[-1].root == str(archive)
    assert not api.find(CLAUDE, MISSING_SID).found
    assert keyed and resolved


def test_a_refused_accounts_setting_reads_as_implicit_only(accounts):
    configure(account("a", accounts["own"]), account("b", accounts["other"]))
    assert roots(CLAUDE) == (HarnessRoot(accounts["own"] / "projects", LIVE),)
    for harness in (OPENCODE, PI):
        found = roots(harness)
        assert len(found) == 1 and found[0].held_in == LIVE


def test_an_account_root_reached_through_a_link_is_read_once(accounts, monkeypatch):
    need_symlinks()
    linked = accounts["home"] / "claude-linked"
    os.symlink(accounts["own"], linked, target_is_directory=True)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(linked))
    configure(account("own", accounts["own"]))
    assert roots(CLAUDE) == (HarnessRoot(linked / "projects", LIVE),)
