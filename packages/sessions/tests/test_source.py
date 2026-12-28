"""`Source`, `Header`, the head scans and the three roots."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import paths as core_paths
from moxi_dev.testing import toml_string

from conftest import write_config
from moxi_sessions.opencode import Snapshot
from moxi_sessions.shape import UNKNOWN
from moxi_sessions import retention
from moxi_sessions.source import (
    ARCHIVE, HEAD_LINES, LIVE, Header, Source, claude_head_name, claude_header,
    claude_named_head, codex_head, codex_header,
    codex_root, file_header, opencode_header, opencode_root, root,
    root_origin, roots, sidecar_labels, unpack)
from moxi_sessions.testing import ClaudeTranscript, CodexRollout, OpenCodeDb
from moxi_sessions.testing.claude import START
from moxi_sessions.testing.codex import write_imports


def header_of(source: Source) -> Header:
    path = Path(source.path)
    with path.open("rb") as fh:
        return file_header(source, fh, path.stat().st_size)


# --- Source and unpack -----------------------------------------------------------------

def test_a_source_names_one_store_unit_and_says_it_has_no_listed_bound():
    src = Source("claude", "/x.jsonl", "s")
    assert src.agent_id is None and tuple(src) == ("claude", "/x.jsonl", "s", None)
    assert "no listed-size bound" in Source.__doc__


def test_unpack_takes_a_source_or_a_listing_entry_and_nothing_else():
    src = Source("codex", "/r.jsonl", "t")
    assert unpack(src) == (src, None)
    assert unpack(SimpleNamespace(source=src, size=120)) == (src, 120)
    with pytest.raises(ValueError):
        unpack(("codex", "/r.jsonl", "t"))
    with pytest.raises(ValueError):
        unpack(Source("gemini", "/x", "s"))


# --- Claude headers ----------------------------------------------------------------------

def test_a_claude_header_takes_the_first_facts_its_head_writes(tmp_path):
    t = ClaudeTranscript(tmp_path, cwd="/work/a", version="2.1.314", entrypoint="sdk-cli")
    t.other("file-history-snapshot", messageId="m0", snapshot={})
    t.user()
    t.write()
    header = header_of(Source("claude", str(t.path), None))
    assert (header.cwd, header.version, header.entrypoint) == ("/work/a", "2.1.314",
                                                               "sdk-cli")
    assert header.session_id == t.session_id      # from the file when the source names none
    assert header.parent is None and header.labels is None
    assert header.title is UNKNOWN
    data = header.as_dict()
    assert data["cwd"] == "/work/a" and "title" in data["unknown"]


def test_a_fact_past_the_heads_lines_is_unknown(tmp_path):
    t = ClaudeTranscript(tmp_path)
    for _ in range(HEAD_LINES):
        t.other("attachment")
    t.user()
    t.write()
    header = header_of(Source("claude", str(t.path), t.session_id))
    assert header.cwd is UNKNOWN and header.session_id == t.session_id


def test_a_subagents_header_carries_its_parent_and_sidecar_labels(tmp_path):
    t = ClaudeTranscript(tmp_path)
    sub = t.subagent("a01", agent_type="Explore", tool_use_id="toolu_1", spawn_depth=2,
                     parent_agent_id="a00")
    sub.user()
    wf = t.subagent("a02", workflow="wf_abc", sidecar="{broken")
    wf.user()
    bare = t.subagent("a03", sidecar=False)
    bare.user()
    t.user()
    t.write()
    header = header_of(Source("claude", str(sub.path), t.session_id, "a01"))
    assert header.parent == t.session_id and header.agent_id == "a01"
    assert header.labels == {"agent_type": "Explore", "description": "Look into it",
                             "tool_use_id": "toolu_1", "spawn_depth": 2,
                             "parent_agent_id": "a00", "workflow_id": None,
                             "plugin_steered": None}
    # A sidecar that cannot be read costs its labels, not the header.
    broken = header_of(Source("claude", str(wf.path), t.session_id, "a02")).labels
    assert broken["agent_type"] is None and broken["workflow_id"] == "wf_abc"
    assert sidecar_labels(bare.path)["description"] is None


@pytest.mark.parametrize("said,steered", [
    (True, True), (False, False), ("true", None), (1, None), (None, None), ({}, None)])
def test_a_sidecars_plugin_mark_is_read_as_a_boolean_alone(tmp_path, said, steered):
    t = ClaudeTranscript(tmp_path)
    sub = t.subagent("a01")
    sub.sidecar["pluginSteered"] = said
    sub.user()
    t.user()
    t.write()
    assert sidecar_labels(sub.path)["plugin_steered"] is steered
    header = header_of(Source("claude", str(sub.path), t.session_id, "a01"))
    assert header.labels["plugin_steered"] is steered


def test_a_sidecar_that_does_not_say_leaves_the_plugin_mark_unknown(tmp_path):
    t = ClaudeTranscript(tmp_path)
    unsaid = t.subagent("a01")
    unsaid.user()
    bare = t.subagent("a02", sidecar=False)
    bare.user()
    broken = t.subagent("a03", sidecar='{"pluginSteered": true')
    broken.user()
    listed = t.subagent("a04", sidecar="[true]")
    listed.user()
    t.write()
    for sub in (unsaid, bare, broken, listed):
        assert sidecar_labels(sub.path)["plugin_steered"] is None
    assert sidecar_labels(tmp_path / "nowhere" / "agent-a05.jsonl")["plugin_steered"] is None


# --- Codex headers -----------------------------------------------------------------------

def test_a_claude_header_starts_at_the_first_line_that_has_a_time(tmp_path):
    t = ClaudeTranscript(tmp_path, start=START + 30)
    t.title("named at launch")                    # a line with no time
    t.user()
    t.assistant()
    t.write()
    header = header_of(Source("claude", str(t.path), t.session_id))
    assert header.started == START + 30
    assert header.as_dict()["started"] == START + 30

    bare = ClaudeTranscript(tmp_path, session_id="0190b000-0000-7000-8000-00000000c1a1")
    bare.other("mode", mode="default")
    bare.write()
    header = header_of(Source("claude", str(bare.path), bare.session_id))
    assert header.started is UNKNOWN and "started" in header.as_dict()["unknown"]


def head_name(t: ClaudeTranscript) -> str | None:
    with t.path.open("rb") as fh:
        return claude_head_name(fh, t.path.stat().st_size)


def test_a_claude_head_name_is_the_newest_typed_title_among_the_first_lines(tmp_path):
    t = ClaudeTranscript(tmp_path)
    t.title("first name")
    t.user()
    t.title("made up by the harness", ai=True)
    t.title("second name")
    t.title("made up again", ai=True)
    t.write()
    assert head_name(t) == "second name"


def test_a_claude_head_with_no_typed_title_has_no_name(tmp_path):
    t = ClaudeTranscript(tmp_path)
    t.title("made up by the harness", ai=True)
    t.user("the words custom-title in a prompt are not a title")
    for _ in range(HEAD_LINES):
        t.other("attachment")
    t.title("named past the head")
    t.write()
    assert head_name(t) is None


def test_a_head_is_complete_once_the_file_has_outgrown_it(tmp_path):
    t = ClaudeTranscript(tmp_path)
    for _ in range(HEAD_LINES - 2):
        t.other("attachment")
    t.title("named in the head")
    t.write()
    with t.path.open("rb") as fh:
        assert claude_named_head(fh, t.path.stat().st_size) == (
            "named in the head", False)
    t.other("attachment")
    t.title("named past the head")
    t.flush()
    with t.path.open("rb") as fh:
        assert claude_named_head(fh, t.path.stat().st_size) == (
            "named in the head", True)


def test_a_codex_header_holds_line_ones_facts_and_the_import_marks(tmp_path):
    root = tmp_path / "codex" / "sessions"
    r = CodexRollout(root, source="vscode", provider="openai",
                     meta_fields={"forked_from_id": "parent-thread", "new_key": 1})
    r.turn()
    r.write()
    write_imports(root, [r.thread_id])
    header = header_of(Source("codex", str(r.path), r.thread_id))
    assert header.codex_source == "vscode" and header.version == "0.153.0"
    assert header.cwd == "/work/project" and header.parent == "parent-thread"
    assert header.meta["model_provider"] == "openai"
    assert header.meta["unlisted_keys"] == ("forked_from_id", "new_key")
    assert header.started == START and header.meta["timestamp"].startswith("2026-10-30T")
    marks = header.import_marks
    assert (marks.originator, marks.turn_id, marks.listed) == (False, False, True)
    assert header.as_dict()["import_marks"]["listed"] is True


def test_an_imported_codex_thread_shows_its_marks_and_a_missing_file_is_unknown(tmp_path):
    root = tmp_path / "codex" / "sessions"
    r = CodexRollout(root, imported=True)
    r.turn()
    r.write()
    with r.path.open("rb") as fh:
        head = codex_head(fh, r.path.stat().st_size)
    assert head.first_turn_id.startswith("external-import-turn-")
    marks = codex_header(Source("codex", str(r.path), None), head).import_marks
    assert marks.originator is True and marks.turn_id is True
    assert marks.listed is UNKNOWN and marks.listed_reason == "imports file not found"


def test_a_codex_header_without_line_one_knows_nothing_of_it(tmp_path):
    r = CodexRollout(tmp_path / "s", meta=False)
    r.turn()
    r.write()
    header = header_of(Source("codex", str(r.path), r.thread_id))
    assert header.meta is None and header.codex_source is UNKNOWN
    assert header.session_id == r.thread_id and header.started is UNKNOWN


# --- OpenCode headers --------------------------------------------------------------------

def test_an_opencode_header_is_its_session_row(tmp_path):
    db = OpenCodeDb(tmp_path)
    s = db.session(title="parent")
    child = s.child(title="child")
    path = db.write()
    with Snapshot(path) as snap:
        row, child_row = snap.session(s.id), snap.session(child.id)
    header = opencode_header(Source("opencode", str(path), s.id), row)
    assert header.title == "parent" and header.parent is None and header.agent_id is None
    assert header.session_row is row and header.started == row.time_created == START
    child_header = opencode_header(Source("opencode", str(path), child.id), child_row)
    assert child_header.parent == s.id and child_header.agent_id == child.id
    whole = opencode_header(Source("opencode", str(path), None), None)
    assert whole.session_id is None and whole.session_row is None
    assert whole.started is UNKNOWN
    assert json.dumps(header.as_dict())


# --- roots -------------------------------------------------------------------------------

def test_the_codex_and_opencode_roots_follow_the_env_handed_in(monkeypatch):
    monkeypatch.setattr(core_paths, "_WINDOWS", False)
    assert codex_root({"HOME": "/h"}) == Path("/h/.codex/sessions")
    assert codex_root({"HOME": "/h", "CODEX_HOME": "~/cx"}) == Path("/h/cx/sessions")
    assert opencode_root({"HOME": "/h"}) == Path("/h/.local/share/opencode/opencode.db")
    assert opencode_root({"HOME": "/h", "XDG_DATA_HOME": "/d"}) == \
        Path("/d/opencode/opencode.db")
    assert root("codex", {"HOME": "/h"}) == Path("/h/.codex/sessions")
    with pytest.raises(ValueError):
        root("gemini", {})


def test_the_antigravity_root_is_under_the_env_s_home_whatever_else_it_names(monkeypatch):
    monkeypatch.setattr(core_paths, "_WINDOWS", False)
    env = {"HOME": "/h", "XDG_CONFIG_HOME": "/c", "XDG_DATA_HOME": "/d"}
    assert root("antigravity", env) == Path("/h/.gemini/antigravity-cli")
    monkeypatch.setenv("HOME", "/h")
    origin = root_origin("antigravity")
    assert (origin.source, origin.path) == ("default", Path("/h/.gemini/antigravity-cli"))


def test_a_configured_root_wins_and_says_where_it_came_from(own_config, tmp_path,
                                                            monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.delenv("CODEX_HOME", raising=False)
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    assert root_origin("codex").source == "default"
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    origin = root_origin("opencode")
    assert origin.source == "environment"
    assert origin.path == tmp_path / "data" / "opencode" / "opencode.db"
    write_config(own_config, f'[codex]\nsessions = {toml_string(tmp_path / "rollouts")}\n')
    origin = root_origin("codex")
    assert origin.configured and origin.path == tmp_path / "rollouts"
    assert root("codex") == tmp_path / "rollouts"
    assert origin.as_dict()["source"] == "config"


# --- the default folder beside the one the shell names -----------------------------------

#: A harness, its home variable, its default folder and its root under a folder.
DEFAULTS = [("claude", "CLAUDE_CONFIG_DIR", ".claude", "projects"),
            ("codex", "CODEX_HOME", ".codex", "sessions")]


@pytest.fixture
def shell_home(tmp_path, monkeypatch, own_config):
    """A home of the test's own, no harness variable set, and sessions' config empty."""
    from moxi_sessions import archives

    home = tmp_path / "shell-home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    for name in ("CLAUDE_CONFIG_DIR", "CODEX_HOME"):
        monkeypatch.delenv(name, raising=False)
    archives.forget()
    yield home
    archives.forget()


def kinds(harness: str) -> list[tuple[Path, str]]:
    return [(found.path, found.held_in) for found in roots(harness)]


@pytest.mark.parametrize("harness, variable, default, part", DEFAULTS)
def test_the_live_folders_are_the_same_with_the_variable_set_and_unset(
        shell_home, monkeypatch, harness, variable, default, part):
    from moxi import config as core_config

    default_root = shell_home / default / part
    default_root.mkdir(parents=True)
    listed = shell_home / "listed-account"
    core_config.set_value("moxi", "accounts", [
        {"id": "listed", "harness": harness, "name": "Listed", "home": str(listed),
         "default": True}], by="test")
    unset = kinds(harness)
    assert unset == [(default_root, LIVE), (listed / part, LIVE)]
    monkeypatch.setenv(variable, str(listed))
    assert kinds(harness) == [(listed / part, LIVE), (default_root, LIVE)]
    elsewhere = shell_home / "named-by-the-shell-alone"
    monkeypatch.setenv(variable, str(elsewhere))
    assert kinds(harness) == [(elsewhere / part, LIVE), (listed / part, LIVE),
                              (default_root, LIVE)]


@pytest.mark.parametrize("harness, variable, default, part", DEFAULTS)
def test_the_default_folder_named_as_an_archive_stays_live_with_the_variable_set(
        shell_home, own_config, monkeypatch, harness, variable, default, part):
    default_root = shell_home / default / part
    default_root.mkdir(parents=True)
    drive = shell_home / "drive" / part
    write_config(own_config, f"[{harness}]\narchives = "
                             f"[{toml_string(drive)}, {toml_string(default_root)}]\n")
    unset = kinds(harness)
    assert unset == [(default_root, LIVE), (drive, ARCHIVE)]
    other = shell_home / "other-account"
    monkeypatch.setenv(variable, str(other))
    assert kinds(harness) == [(other / part, LIVE), (default_root, LIVE), (drive, ARCHIVE)]


@pytest.mark.parametrize("harness, variable, default, part", DEFAULTS)
def test_a_root_the_config_names_adds_no_default_folder(
        shell_home, own_config, monkeypatch, harness, variable, default, part):
    (shell_home / default / part).mkdir(parents=True)
    named = shell_home / "named" / part
    write_config(own_config, f"[{harness}]\n{part} = {toml_string(named)}\n")
    monkeypatch.setenv(variable, str(shell_home / "other-account"))
    assert kinds(harness) == [(named, LIVE)]


@pytest.mark.parametrize("harness, variable, default, part", DEFAULTS)
def test_a_default_folder_that_does_not_exist_is_no_root_beside_the_variables(
        shell_home, monkeypatch, harness, variable, default, part):
    other = shell_home / "other-account"
    monkeypatch.setenv(variable, str(other))
    assert kinds(harness) == [(other / part, LIVE)]
    env = {"HOME": str(shell_home), "USERPROFILE": str(shell_home), variable: str(other)}
    assert [found for found, _ in retention.account_envs(harness, env)] == [other]


@pytest.mark.parametrize("harness, variable, default, part", DEFAULTS)
def test_retention_reads_the_default_folder_beside_the_one_the_variable_names(
        shell_home, own_config, harness, variable, default, part):
    env = {"HOME": str(shell_home), "USERPROFILE": str(shell_home)}
    other = shell_home / "other-account"
    other.mkdir()
    assert [found for found, _ in retention.account_envs(harness, env)] == [
        shell_home / default]
    named = {**env, variable: str(other)}
    (shell_home / default).mkdir()
    found = retention.account_envs(harness, named)
    assert [config_dir for config_dir, _ in found] == [other, shell_home / default]
    assert variable not in found[1][1] and found[0][1][variable] == str(other)
    answers = [item for item in retention.retention(named) if item.harness == harness]
    assert len(answers) == 2 and not answers[1].warn
    assert f"({shell_home / default})" in answers[1].brief
    write_config(own_config, f"[{harness}]\n{part} = {toml_string(shell_home / 'named')}\n")
    assert [config_dir for config_dir, _ in retention.account_envs(harness, named)] == [other]
