"""Reading the cloud store: the store as a Claude Code root after the live roots and Cowork
and before the archive folders, a pull's copy that no reader shows, a stored copy's row
(`is_cloud`, `link`, no resume command), `find`, `read` and `read_session` by its store
id, and the transcript-read guard over the store."""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

import pytest
from conftest import write_config

from moxi_sessions import api, catalog, cli, cloud, find, readguard
from moxi_sessions.shape import CLAUDE
from moxi_sessions.source import ARCHIVE, CLOUD, COWORK, LIVE, HarnessRoot, roots
from moxi_sessions.testing import ClaudeTranscript

LIVE_SID = "0190b000-0000-7000-8000-000000002001"
COPY_SID = "0190b000-0000-7000-8000-000000002002"
ARCHIVED_COPY_SID = "0190b000-0000-7000-8000-000000002003"
KEY = "session_0123456789abcdefABCD"


@pytest.fixture
def home(tmp_path, short_base_dir, monkeypatch, own_config):
    home = short_base_dir / "h"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    if sys.platform == "win32":
        monkeypatch.setenv("USERPROFILE", str(home))
        monkeypatch.setenv("WIN_PD_OVERRIDE_APPDATA", str(home / ".config"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    for name in ("CLAUDE_CONFIG_DIR", "CODEX_HOME"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("OPENCODE_DATA_DIR", str(tmp_path / "no-opencode"))
    catalog.reset()
    yield home
    catalog.reset()


def _projects(home: Path) -> Path:
    return home / ".claude" / "projects"


def _project_of(cwd: str) -> str:
    """The project folder Claude Code writes a session run in `cwd` into."""
    return re.sub(r"[^A-Za-z0-9]", "-", cwd)


def _rows(answer: dict) -> list[dict]:
    return [row for group in answer["groups"] for row in group.get("rows", ())]


def _live_session(home: Path) -> Path:
    t = ClaudeTranscript(_projects(home), session_id=LIVE_SID, cwd="/work/live")
    t.user("a session of this machine", origin="human")
    t.assistant("done")
    return t.write()


def _pull_copy(root: Path, session_id: str, cwd: str) -> Path:
    """A pull's copy as Claude Code leaves it: bookkeeping lines with no `cwd` first, then
    the session's lines, which name the pull folder, and a subagent's file, whose id is
    short because its path is the longest here (see `short_base_dir`)."""
    t = ClaudeTranscript(root, session_id=session_id, cwd=cwd, project=_project_of(cwd))
    t.add({"type": "derived-from", "sessionId": session_id, "via": "subprocess"})
    t.add({"type": "file-history-snapshot", "messageId": "m1", "snapshot": {}})
    t.user("Reply with the word done.", origin="human")
    t.assistant("done")
    t.subagent("a1").write()
    return t.write()


def _stored_copy(sid: str) -> Path:
    """A stored copy: the cloud's lines with `sessionId` the store id and no `cwd`."""
    t = ClaudeTranscript(cloud.store_root(), session_id=sid, project=cloud.STORE_PROJECT)
    t.user("fix the flaky test", origin="human")
    t.assistant("fixed it")
    for index, text in enumerate(t.lines):
        line = json.loads(text)
        line.pop("cwd", None)
        t.lines[index] = json.dumps(line)
    return t.write()


def _connector_call(name: str, args: dict):
    """Call one of sessions' connector tools over the real reads, as the connector does."""
    pytest.importorskip("moxi_connector")
    from connector_kit import call

    from moxi_sessions import connector

    return call(connector.build()[1], name, args)


def _listed(entry: dict) -> None:
    def put(doc: dict) -> None:
        doc["sessions"][cloud.HARNESS][entry["key"]] = entry
    cloud.change(put)


# --- the roots ---------------------------------------------------------------------------

def test_the_store_is_a_root_after_cowork_and_before_the_archives_once_it_exists(
        home, own_config, tmp_path):
    archive = tmp_path / "archive"
    archive.mkdir()
    write_config(own_config, f"[claude]\narchives = [{json.dumps(str(archive))}]\n"
                             "[cowork]\nenabled = true\n")
    cowork_root = (home / "Library" / "Application Support" / "Claude"
                   if sys.platform == "darwin" else home / ".config" / "Claude")
    cowork_root = cowork_root / "local-agent-mode-sessions"
    cowork_root.mkdir(parents=True)
    live = _projects(home)
    assert [hr.held_in for hr in roots(CLAUDE)] == [LIVE, COWORK, ARCHIVE]
    cloud.store_dir(make=True)
    assert roots(CLAUDE) == (HarnessRoot(live, LIVE), HarnessRoot(cowork_root, COWORK),
                             HarnessRoot(cloud.store_root(), CLOUD),
                             HarnessRoot(archive, ARCHIVE))
    listings = find.corpus(CLAUDE, heads=False)
    assert [listing.held_in for listing in listings] == [LIVE, COWORK, CLOUD, ARCHIVE]
    assert [listing.is_archive for listing in listings] == [False, False, False, True]
    assert [probe.held_in for probe in find.find(CLAUDE, LIVE_SID).probes] == [
        LIVE, COWORK, CLOUD]


def test_the_guard_counts_the_store_whether_or_not_it_exists(home):
    env = {"HOME": str(home)}
    if os.name == "nt":
        env["USERPROFILE"] = str(home)
    store = cloud.store_root(env)
    assert not store.exists()
    assert (CLAUDE, str(store)) in readguard.transcript_roots(env)
    copy = store / cloud.STORE_PROJECT / f"{cloud.store_id(KEY)}.jsonl"
    reason = readguard.decide(_guard_call("Read", {"file_path": str(copy)}, env))
    assert reason is not None and "moxi sessions read" in reason
    assert readguard.decide(_guard_call("Read", {"file_path": str(home / "notes.md")},
                                        env)) is None


def _guard_call(tool: str, tool_input: dict, env: dict):
    from moxi import modules

    turns = modules.load("turns").api
    return turns.ToolCall(harness="claude", session_id=LIVE_SID, agent_id=None, tool=tool,
                          tool_use_id="toolu_1", input=tool_input, cwd="/work/project",
                          env=env)


# --- a pull's copy -----------------------------------------------------------------------

def _spellings() -> list:
    out = ["as-is", "through-a-link"]
    out.append(pytest.param("in-another-case", marks=pytest.mark.skipif(
        sys.platform != "win32", reason="only Windows folds a path's case")))
    return out


@pytest.mark.parametrize("spelling", _spellings())
def test_a_pull_s_copy_is_no_session_in_the_live_root_or_an_archive(
        home, own_config, short_base_dir, spelling, capsys):
    pull = cloud.pull_dir()
    pull.mkdir(parents=True)
    if spelling == "through-a-link":
        link = short_base_dir / "linked"
        try:
            link.symlink_to(pull.parent, target_is_directory=True)
        except OSError as exc:
            pytest.skip(f"no symbolic link here: {exc}")
        cwd = str(link / pull.name)
    elif spelling == "in-another-case":
        cwd = str(pull).upper()
    else:
        cwd = str(pull)
    archive = short_base_dir / "archive"
    archive.mkdir()
    write_config(own_config, f"[claude]\narchives = [{json.dumps(str(archive))}]\n")
    _live_session(home)
    _pull_copy(_projects(home), COPY_SID, cwd)
    _pull_copy(archive, ARCHIVED_COPY_SID, cwd)

    for sid in (COPY_SID, ARCHIVED_COPY_SID):
        found = find.find(CLAUDE, sid, include_archives=True)
        assert not found.found and not found.unknown, found
        assert cli.main(["read", sid]) != 0
    capsys.readouterr()

    for heads in (True, False):
        listings = find.corpus(CLAUDE, heads=heads)
        held = {e.source.session_id for listing in listings for e in listing}
        assert held == {LIVE_SID}, (heads, held)
    assert {e.source.session_id for e in find.sources(CLAUDE, root=archive)} == set()

    rows = _rows(api.sessions_list())
    assert [row["session"] for row in rows] == [LIVE_SID]
    assert api.session_opened(harness=CLAUDE, session=COPY_SID) is None
    assert api.session_facts([(CLAUDE, COPY_SID)])["sessions"] == []
    result, _ = _connector_call("read_session", {"session": COPY_SID})
    assert result.is_error or not result.structured.get("rows"), result.text


def test_a_transcript_in_the_pull_project_that_names_another_cwd_lists(home):
    pull = cloud.pull_dir()
    pull.mkdir(parents=True)
    t = ClaudeTranscript(_projects(home), session_id=COPY_SID, cwd="/work/elsewhere",
                         project=_project_of(str(pull)))
    t.user("not a pull", origin="human")
    t.write()
    assert [row["session"] for row in _rows(api.sessions_list())] == [COPY_SID]
    assert find.find(CLAUDE, COPY_SID).found


# --- a stored copy -----------------------------------------------------------------------

@pytest.fixture
def stored(home) -> str:
    sid = cloud.store_id(KEY)
    entry = cloud.new_entry(KEY, "session", "hand", 1793354400.0)
    entry.update(newest_line_at="2026-10-30T10:05:00Z", state=cloud.LIVE, lines_stored=4)
    _listed(entry)
    _stored_copy(sid)
    _live_session(home)
    return sid


def test_a_stored_copy_lists_among_claude_code_s_sessions_with_its_link(stored, home):
    rows = {row["session"]: row for row in _rows(api.sessions_list(recent_s=0.0))}
    assert set(rows) == {stored, LIVE_SID}
    row = rows[stored]
    assert (row["harness"], row["held_in"], row["is_cloud"]) == (CLAUDE, CLOUD, True)
    assert row["link"] == cloud.link(KEY) == f"https://claude.ai/code/{KEY}"
    assert row["folder"] is None
    assert row["changed"] == cloud.stamp_seconds("2026-10-30T10:05:00Z")
    assert (rows[LIVE_SID]["is_cloud"], rows[LIVE_SID]["link"]) == (False, None)
    opened = api.session_opened(harness=CLAUDE, session=stored)
    assert opened["resume"] is None and opened["is_cloud"] and opened["link"] == cloud.link(KEY)
    assert api.session_opened(harness=CLAUDE, session=LIVE_SID)["resume"] is not None


def test_a_copy_the_list_does_not_name_has_no_link_and_lists_by_its_mtime(home):
    sid = cloud.store_id(KEY)
    path = _stored_copy(sid)
    os.utime(path, (1793354400.0, 1793354400.0))
    row = next(row for row in _rows(api.sessions_list()) if row["session"] == sid)
    assert (row["is_cloud"], row["link"], row["changed"]) == (True, None, 1793354400.0)


def test_list_json_text_and_list_sessions_carry_the_cloud_mark(stored, capsys):
    assert cli.main(["list", "--json"]) == 0
    rows = {row["session"]: row for row in json.loads(capsys.readouterr().out)["rows"]}
    assert (rows[stored]["is_cloud"], rows[stored]["link"]) == (True, cloud.link(KEY))
    assert rows[LIVE_SID]["is_cloud"] is False
    assert cli.main(["list"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert any(stored in line and "· cloud" in line for line in lines), lines
    assert not any(LIVE_SID in line and "cloud" in line for line in lines), lines
    result, _ = _connector_call("list_sessions", {"limit": 5})
    sessions = {row["session"]: row for row in result.structured["sessions"]}
    assert (sessions[stored]["held_in"], sessions[stored]["is_cloud"],
            sessions[stored]["link"]) == (CLOUD, True, cloud.link(KEY))
    assert (sessions[LIVE_SID]["is_cloud"], sessions[LIVE_SID]["link"]) == (False, None)
    assert "· cloud" in result.text


def test_find_read_and_read_session_open_a_stored_copy_by_its_store_id(stored, capsys):
    found = find.find(CLAUDE, stored)
    assert found.found and found.held_in == CLOUD
    assert found.hits[0].source.path == str(cloud.store_path(stored))
    assert cli.main(["read", stored, "--json"]) == 0
    out = capsys.readouterr().out
    doc = json.loads(out)
    assert doc["header"]["held_in"] == CLOUD
    assert "fix the flaky test" in out and "fixed it" in out
    result, _ = _connector_call("read_session", {"session": stored})
    assert not result.is_error, result.text
    assert "fix the flaky test" in result.text


# --- what a copy lacks ------------------------------------------------------------------

@pytest.fixture
def with_gap(stored) -> str:
    """The stored copy, with one gap in the list."""
    def add(doc):
        doc["sessions"][cloud.HARNESS][KEY]["gaps"].append(
            {"since": "2026-10-30T09:00:00Z", "until": "2026-10-30T10:00:00Z",
             "found_at": "2026-10-30T10:06:00Z"})
    cloud.change(add)
    return stored


def test_a_row_carries_the_gaps_of_its_copy(with_gap):
    rows = {row["session"]: row for row in _rows(api.sessions_list(recent_s=0.0))}
    assert rows[with_gap]["gaps"] == [{"since": "2026-10-30T09:00:00Z",
                                       "until": "2026-10-30T10:00:00Z",
                                       "found_at": "2026-10-30T10:06:00Z"}]
    assert rows[LIVE_SID]["gaps"] == []


def test_every_reader_says_what_a_copy_lacks_above_it(with_gap, capsys):
    from types import SimpleNamespace

    from moxi_sessions import pagehandlers

    gap, subagents = cloud.lacks_of(with_gap)
    assert "are missing" in gap and cloud.link(KEY) in gap and "subagent" in subagents
    assert cli.main(["read", with_gap, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["lacks"] == [gap, subagents]
    assert cli.main(["read", with_gap]) == 0
    text = capsys.readouterr().out
    assert text.index(gap) < text.index(subagents) < text.index("fix the flaky test")
    result, _ = _connector_call("read_session", {"session": with_gap})
    assert result.structured["lacks"] == [gap, subagents]
    assert result.text.index(gap) < result.text.index("fix the flaky test")
    call = SimpleNamespace(query={"harness": CLAUDE, "session": with_gap})
    assert pagehandlers.window(call)["lacks"] == [gap, subagents]


def test_no_other_session_says_it_lacks_anything(with_gap, capsys):
    assert cli.main(["read", LIVE_SID, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["lacks"] == []
    assert cli.main(["read", LIVE_SID]) == 0
    assert "cloud" not in capsys.readouterr().out
