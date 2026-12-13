"""Claude Code account folders: ordered reads, misses, lists and the empty default."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from conftest import write_config

from moxi_sessions import api, catalog, cli, readguard
from moxi_sessions.shape import CLAUDE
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
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    catalog.reset()
    yield {"home": home, "own": own, "other": other, "third": third,
           "config": own_config}
    catalog.reset()


def configure(accounts, *account_dirs: Path) -> None:
    value = json.dumps([str(path) for path in account_dirs])
    write_config(accounts["config"], f"[claude]\naccount_dirs = {value}\n")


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
    configure(accounts, accounts["own"], accounts["other"])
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
    configure(accounts, accounts["other"], accounts["own"])
    own_session = transcript(accounts["own"], SID, "copy from own account")
    transcript(accounts["other"], SID, "copy from other account")

    code, out, err = run(capsys, "read", SID, "--harness", "claude", "--turns", "1")
    assert code == 0 and err == ""
    assert f"read from: {own_session.path}" in out
    assert "copy from own account" in out and "copy from other account" not in out


def test_a_miss_names_every_account_dir_probed(accounts, capsys):
    configure(accounts, accounts["own"], accounts["other"], accounts["third"])

    code, out, err = run(capsys, "read", MISSING_SID, "--harness", "claude")
    assert code == 1 and out == ""
    for account_dir in (accounts["own"], accounts["other"], accounts["third"]):
        assert f"{account_dir / 'projects'}: miss" in err


def test_unset_keeps_only_the_reading_processs_account(accounts):
    assert roots(CLAUDE) == (HarnessRoot(accounts["own"] / "projects", LIVE),)


def test_account_dirs_expand_tilde_from_the_handed_env(accounts):
    write_config(accounts["config"], '[claude]\naccount_dirs = ["~/.claude-other"]\n')
    env = {"HOME": str(accounts["home"]), "USERPROFILE": str(accounts["home"]),
           "CLAUDE_CONFIG_DIR": "~/.claude-third"}
    assert roots(CLAUDE, env) == (
        HarnessRoot(accounts["third"] / "projects", LIVE),
        HarnessRoot(accounts["other"] / "projects", LIVE),
    )
    assert (CLAUDE, str(accounts["other"] / "projects")) in readguard.transcript_roots(env)
