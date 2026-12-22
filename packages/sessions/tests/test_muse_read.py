"""Finding, listing, and reading Muse Code sessions end to end."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from moxi_sessions import api
from moxi_sessions.find import find, session_of, sources
from moxi_sessions.read import records, records_back, records_since, window
from moxi_sessions.resume import resume
from moxi_sessions.retention import retention
from moxi_sessions.shape import MUSE, UNKNOWN
from moxi_sessions.source import Source, root
from moxi_sessions.testing import MuseSession


def made(tmp_path):
    session = MuseSession(tmp_path)
    session.head()
    session.user("first")
    session.started("run-1")
    session.assistant("answer", run_id="run-1")
    session.terminal(run_id="run-1")
    session.user("second")
    session.started("run-2")
    session.assistant("again", run_id="run-2")
    session.terminal(run_id="run-2")
    return session, Source(MUSE, str(session.write()), session.session_id)


def test_find_hit_miss_and_refused_id(tmp_path):
    session, _ = made(tmp_path)
    found = find(MUSE, session.session_id, root=tmp_path)
    assert found.found and found.hits[0].source.path == str(session.path)
    assert not find(MUSE, "0190e000-0000-7000-8000-00000000ffff", root=tmp_path).found
    refused = find(MUSE, "../escape", root=tmp_path)
    assert not refused.found
    assert refused.probes[0].outcome.startswith("refused")


def test_session_of_names_the_session_dir_and_nothing_above_it(tmp_path):
    session, source = made(tmp_path)
    session_dir = Path(source.path).parent
    for path in (session_dir, source.path, session_dir / "tool-outputs",
                 session_dir / "a" / "b.txt"):
        assert session_of(MUSE, tmp_path, path) == session.session_id
    day = session_dir.parent
    for path in (tmp_path, day.parent.parent, day.parent, day, tmp_path.parent,
                 day / ".hidden" / "session.jsonl", day / "a b" / "session.jsonl",
                 tmp_path / "session-index.db",
                 tmp_path / "tool-outputs" / "a" / "b" / "c" / "d.txt"):
        assert session_of(MUSE, tmp_path, path) is None


def test_sources_and_header(tmp_path):
    session, _ = made(tmp_path)
    listing = sources(MUSE, root=tmp_path)
    [entry] = list(listing)
    assert entry.source.session_id == session.session_id
    header = entry.header
    assert header is not None
    assert header.cwd == "/work/project" and header.version == "1.4.25"
    assert header.extra["model_id"] == "muse-model-x"
    assert header.extra["provider_id"] == "meta"
    assert header.started is not UNKNOWN


@pytest.mark.parametrize("route_cwd, workspace_root, expected", [
    ("/work/here", "/work/root", "/work/here"),
    (None, "/work/root", "/work/root"),
    (None, None, UNKNOWN),
    (None, "", UNKNOWN),
    (None, 7, UNKNOWN),
])
def test_the_header_cwd_is_the_route_facts_or_else_the_workspace_root(
        tmp_path, route_cwd, workspace_root, expected):
    session = MuseSession(tmp_path)
    session.head()
    opened, metadata, route = (json.loads(line) for line in session.lines)
    if workspace_root is None:
        del metadata["payload"]["record"]["workspace_root"]
    else:
        metadata["payload"]["record"]["workspace_root"] = workspace_root
    if route_cwd is None:
        del route["payload"]["record"]["cwd"]
    else:
        route["payload"]["record"]["cwd"] = route_cwd
    session.lines = [json.dumps(entry) for entry in (opened, metadata, route)]
    session.write()
    [entry] = list(sources(MUSE, root=tmp_path))
    assert entry.header is not None and entry.header.cwd == expected
    assert entry.header.extra.get("workspace_root") == workspace_root


def test_automatic_name_is_the_header_title(tmp_path):
    session = MuseSession(tmp_path)
    session.head()
    session.name_changed("named by muse")
    session.write()
    listing = sources(MUSE, root=tmp_path)
    [entry] = list(listing)
    assert entry.header is not None and entry.header.title == "named by muse"


def test_forward_and_backward_reads_agree(tmp_path):
    _, source = made(tmp_path)
    with records(source) as read:
        forward = list(read)
    with records_back(source) as read:
        backward = list(read)
    assert backward == list(reversed(forward))


def test_a_cursor_does_not_pass_a_held_prompt(tmp_path):
    session = MuseSession(tmp_path)
    session.head()
    session.user("waiting")
    session.write()
    source = Source(MUSE, str(session.path), session.session_id)
    first = records_since(source)
    assert first.complete is True
    assert len(first.records) == 3 and all(r.kind != "message" for r in first.records)
    again = records_since(source, first.cursor)
    assert again.records == () and again.complete is True
    session.started("run-1")
    session.assistant("now named", run_id="run-1")
    session.flush()
    second = records_since(source, first.cursor)
    assert [r.turn_id for r in second.records][-2:] == ["run-1", "run-1"]


def test_a_bound_between_prompt_and_run_gives_what_a_whole_read_gives(tmp_path):
    session = MuseSession(tmp_path)
    session.head()
    session.user("waiting")
    session.other()
    session.started("run-1")
    source = Source(MUSE, str(session.write()), session.session_id)
    session.assistant("left for the next call", run_id="run-1")
    session.flush()
    with records(source) as read:
        whole = list(read)
    for lines in range(1, len(session.lines) + 1):
        got, cursor, seen = [], None, set()
        while True:
            batch = records_since(source, cursor, max_bytes=session.offset(lines + 1))
            got.extend(batch.records)
            assert batch.cursor not in seen
            seen.add(batch.cursor)
            cursor = batch.cursor
            if batch.complete:
                break
        assert got == whole
    assert [r.turn_id for r in whole if r.kind == "message"] == ["run-1", "run-1"]


def test_a_bounded_read_until_complete_ends_on_a_prompt_with_no_run(tmp_path):
    session, source = made(tmp_path)
    session.user("cancelled before its run")
    session.other()
    session.flush()
    with records(source) as read:
        expected = list(read)[:-2]
    got, cursor, seen = [], None, set()
    while True:
        batch = records_since(source, cursor, max_bytes=1)
        got.extend(batch.records)
        assert batch.cursor not in seen
        seen.add(batch.cursor)
        cursor = batch.cursor
        if batch.complete:
            break
    assert got == expected


def test_a_resumed_batch_keeps_the_sessions_provider(tmp_path):
    session = MuseSession(tmp_path)
    session.head()
    session.user("first")
    session.started("run-1")
    session.model_completed(run_id="run-1")
    session.write()
    source = Source(MUSE, str(session.path), session.session_id)
    first = records_since(source)
    assert [r.provider for r in first.records if r.kind == "request"] == ["meta"]
    session.user("second")
    session.started("run-2")
    session.model_completed(run_id="run-2")
    session.flush()
    second = records_since(source, first.cursor)
    assert [r.provider for r in second.records if r.kind == "request"] == ["meta"]
    with records(source) as read:
        whole = list(read)
    assert [r.provider for r in whole if r.kind == "request"] == ["meta", "meta"]


def test_a_bounded_backward_read_keeps_the_sessions_provider(tmp_path):
    session = MuseSession(tmp_path)
    session.head()
    session.user("first")
    session.started("run-1")
    session.model_completed(run_id="run-1")
    session.user("padding " * 200)
    session.started("run-2")
    session.model_completed(run_id="run-2")
    session.write()
    source = Source(MUSE, str(session.path), session.session_id)
    with records(source) as read:
        whole = list(read)
    assert [r.provider for r in whole if r.kind == "request"] == ["meta", "meta"]
    with records_back(source, limit=700, block=64) as read:
        back = list(read)
    assert [r.provider for r in back if r.kind == "request"] == ["meta"]


def test_a_bounded_backward_read_keeps_a_configured_provider(tmp_path):
    session = MuseSession(tmp_path)
    session.head()
    session.model_configured(provider="other")
    session.user("first")
    session.started("run-1")
    session.model_completed(run_id="run-1")
    session.user("padding " * 200)
    session.started("run-2")
    session.model_completed(run_id="run-2")
    session.write()
    source = Source(MUSE, str(session.path), session.session_id)
    with records(source) as read:
        whole = list(read)
    assert [r.provider for r in whole if r.kind == "request"] == ["other", "other"]
    with records_back(source, limit=700, block=64) as read:
        back = list(read)
    assert [r.provider for r in back if r.kind == "request"] == ["other"]


def test_the_model_writes_its_answers_and_thoughts_and_a_prompt_has_no_known_writer(tmp_path):
    session = MuseSession(tmp_path)
    session.head()
    session.user("asked")
    session.started("run-1")
    session.reasoning("thinking", run_id="run-1")
    session._run("reasoning_summary_committed", {"text": "summed up"}, run_id="run-1")
    session.assistant("answered", run_id="run-1")
    source = Source(MUSE, str(session.write()), session.session_id)
    with records(source, kinds=("message",)) as read:
        said = [(record.text, record.injected, api.writer(record)) for record in read]
    assert said == [("asked", UNKNOWN, "unknown"), ("thinking", False, "model"),
                    ("summed up", False, "model"), ("answered", False, "model")]


def test_window_counts_turns_from_prompts(tmp_path):
    _, source = made(tmp_path)
    shown = window(source, turns=1)
    assert shown.records and all(
        r.turn_id in ("run-2", UNKNOWN) for r in shown.records)
    assert shown.has_earlier is True


def test_root_follows_muse_sessions_dir_and_xdg(tmp_path):
    named = tmp_path / "elsewhere"
    env = {"HOME": str(tmp_path), "MUSE_SESSIONS_DIR": str(named)}
    assert root(MUSE, env) == named
    env = {"HOME": str(tmp_path), "XDG_DATA_HOME": str(tmp_path / "data")}
    assert root(MUSE, env) == tmp_path / "data" / "muse" / "sessions"
    env = {"HOME": str(tmp_path)}
    assert root(MUSE, env) == tmp_path / ".local" / "share" / "muse" / "sessions"


def test_resume_line(tmp_path):
    answer = resume(MUSE, "session-1", "/work/project")
    assert answer is not None
    assert list(answer.values()) == ["muse resume session-1", "/work/project"]
    assert resume(MUSE, "session-1") is None


def test_retention_on_windows_applies_no_setting(tmp_path, monkeypatch):
    settings = tmp_path / "cfg" / "muse" / "settings.json"
    settings.parent.mkdir(parents=True)
    settings.write_text(json.dumps({"session_retention_days": 45}))
    env = {"HOME": str(tmp_path), "XDG_CONFIG_HOME": str(tmp_path / "cfg")}
    monkeypatch.setattr("moxi_sessions.retention.sys.platform", "win32")
    muse_item = next(item for item in retention(env) if item.harness == MUSE)
    assert muse_item.file is None and muse_item.key is None
    assert muse_item.value is None and not muse_item.warn
    assert "Unix only" in muse_item.lines[0] and "Windows" in muse_item.lines[0]


@pytest.mark.skipif(sys.platform == "win32", reason="Muse Code applies "
                    "session_retention_days on Unix only; the Windows test below covers it")
def test_retention_reads_session_retention_days(tmp_path):
    settings = tmp_path / "cfg" / "muse" / "settings.json"
    settings.parent.mkdir(parents=True)
    settings.write_text(json.dumps({"session_retention_days": 45}))
    env = {"HOME": str(tmp_path), "XDG_CONFIG_HOME": str(tmp_path / "cfg")}
    muse_item = next(item for item in retention(env) if item.harness == MUSE)
    assert muse_item.value == 45 and muse_item.key == "session_retention_days"
    env = {"HOME": str(tmp_path), "XDG_CONFIG_HOME": str(tmp_path / "none")}
    muse_item = next(item for item in retention(env) if item.harness == MUSE)
    assert muse_item.value is None and not muse_item.warn


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only; the Unix test above "
                    "reads session_retention_days")
def test_retention_on_windows_answers_no_retention_with_the_setting_written(tmp_path):
    settings = tmp_path / "cfg" / "muse" / "settings.json"
    settings.parent.mkdir(parents=True)
    settings.write_text(json.dumps({"session_retention_days": 45}))
    env = {"HOME": str(tmp_path), "XDG_CONFIG_HOME": str(tmp_path / "cfg")}
    muse_item = next(item for item in retention(env) if item.harness == MUSE)
    assert muse_item.brief == "Muse Code: no retention on Windows"
    assert muse_item.value is None and muse_item.key is None and not muse_item.warn
