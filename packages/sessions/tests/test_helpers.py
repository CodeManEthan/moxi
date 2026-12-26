"""Grok Build's and Muse Code's helpers: listed under their session, and the size a
source gives (`last_context`, `first_context`)."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from moxi_sessions import api, muse
from moxi_sessions.catalog import Catalog
from moxi_sessions.errors import Unreadable
from moxi_sessions.shape import UNKNOWN

PARENT = "01a2a776-87bc-7553-be4e-e39f96807a03"
CHILD = "01a2a776-8c6e-7a11-937c-14210ddc86b4"
GRAND = "01a2a776-9123-7232-9b0c-93434913ae71"
GROUP = "%2Fwork%2Fproj"


def _posix(path: str) -> str:
    """`path` with forward slashes, so a suffix check reads the same on Windows."""
    return Path(path).as_posix()


def _grok_line(kind: str, *, total: int | None = None, at: int = 1, **update) -> str:
    meta = {"promptId": "p1"}
    if total is not None:
        meta["totalTokens"] = total
    return json.dumps({"timestamp_us": at * 1_000_000,
                       "params": {"update": {"sessionUpdate": kind, **update},
                                  "_meta": meta}})


def _grok_session(root: Path, session_id: str, lines: list[str],
                  group: str = GROUP) -> Path:
    session_dir = root / group / session_id
    session_dir.mkdir(parents=True)
    (session_dir / "updates.jsonl").write_text("".join(f"{line}\n" for line in lines))
    return session_dir


def _calls(*sizes: int | None) -> list[str]:
    return [_grok_line("tool_call", total=size, at=n + 1, toolCallId=f"c{n}",
                       rawInput={"command": "echo"}, title="run_terminal_command")
            for n, size in enumerate(sizes)]


def _tie(parent: Path, child: str, **meta) -> None:
    helper_dir = parent / "subagents" / child
    helper_dir.mkdir(parents=True)
    (helper_dir / "meta.json").write_text(json.dumps(
        {"subagent_id": child, "parent_session_id": parent.name, "child_session_id": child,
         "subagent_type": "general-purpose", "description": "a child", "status": "running",
         **meta}))


@pytest.fixture
def grok_root(tmp_path: Path) -> Path:
    root = tmp_path / "grok" / "sessions"
    parent = _grok_session(root, PARENT, _calls(2007))
    _grok_session(root, CHILD, _calls(2007, 4007, 6007))
    _grok_session(root, GRAND, _calls(2007))
    _tie(parent, CHILD)
    _tie(parent, GRAND, description="a grandchild")
    return root


def test_grok_listing_names_every_helper_of_the_tree(grok_root: Path) -> None:
    parent = api.Source("grok", str(grok_root / GROUP / PARENT / "updates.jsonl"), PARENT)
    listing = api.subagents(parent)
    assert listing.state == "listed"
    by_id = {entry.agent_id: entry for entry in listing}
    assert set(by_id) == {CHILD, GRAND}
    child = by_id[CHILD]
    assert child.source == api.Source("grok", str(grok_root / GROUP / CHILD / "updates.jsonl"),
                                      CHILD, CHILD)
    assert (child.agent_type, child.description) == ("general-purpose", "a child")
    assert child.parent_agent_id is UNKNOWN
    assert api.subagents(child.source).state == "none"


def test_grok_helper_in_another_project_dir_and_a_missing_one(grok_root: Path) -> None:
    parent_dir = grok_root / GROUP / PARENT
    elsewhere = "01a2a776-aaaa-7232-9b0c-93434913ae71"
    missing = "01a2a776-bbbb-7232-9b0c-93434913ae71"
    _grok_session(grok_root, elsewhere, _calls(10), group="%2Fwork%2Fwt")
    _tie(parent_dir, elsewhere)
    _tie(parent_dir, missing)
    (parent_dir / "subagents" / "broken").mkdir()
    (parent_dir / "subagents" / "broken" / "meta.json").write_text("{not json")
    listing = api.subagents(api.Source("grok", str(parent_dir / "updates.jsonl"), PARENT))
    assert listing.state == "listed"
    assert {e.agent_id for e in listing} == {CHILD, GRAND, elsewhere}
    assert dict(listing.unreadable_parts)[missing] == "its updates file is not there"
    assert any(_posix(path).endswith("broken/meta.json") for path, _ in listing.unreadable_parts)


def test_grok_with_no_subagents_dir_is_none(tmp_path: Path) -> None:
    session_dir = _grok_session(tmp_path, PARENT, _calls(5))
    listing = api.subagents(api.Source("grok", str(session_dir / "updates.jsonl"), PARENT))
    assert listing.state == "none"


def test_grok_sources_give_helpers_as_subagents_with_their_parent(grok_root: Path) -> None:
    listing = api.sources("grok", root=grok_root, heads=False)
    kinds = {e.source.session_id: (e.kind, e.parent_id, e.source.agent_id) for e in listing}
    assert kinds == {PARENT: ("main", None, None), CHILD: ("subagent", PARENT, CHILD),
                     GRAND: ("subagent", PARENT, GRAND)}
    since = api.sources("grok", root=grok_root, heads=False, modified_since=0.0)
    assert {e.source.session_id: e.kind for e in since} == {
        PARENT: "main", CHILD: "subagent", GRAND: "subagent"}


def test_a_grok_child_whose_parent_has_no_transcript_is_a_main_session(tmp_path: Path) -> None:
    root = tmp_path / "grok" / "sessions"
    parent = root / GROUP / PARENT
    parent.mkdir(parents=True)
    _tie(parent, CHILD)
    _grok_session(root, CHILD, _calls(2007))
    listing = api.sources("grok", root=root, heads=False)
    assert {e.source.session_id: (e.kind, e.parent_id, e.source.agent_id) for e in listing} == {
        CHILD: ("main", None, None)}
    assert listing.unreadable == ()
    gathered = Catalog({"grok": root}).gather()
    assert [(e.session, e.subagents) for e in gathered.entries if e.harness == "grok"] == [
        (CHILD, 0)]


def test_a_grok_child_whose_parent_transcript_cannot_be_read_is_a_main_session(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "grok" / "sessions"
    parent = _grok_session(root, PARENT, _calls(5))
    _grok_session(root, CHILD, _calls(5))
    _tie(parent, CHILD)
    blocked = str(parent / "updates.jsonl")
    real = os.stat

    def blocked_stat(path, *args, **kwargs):
        if os.fspath(path) == blocked:
            raise OSError(13, "Permission denied", blocked)
        return real(path, *args, **kwargs)

    monkeypatch.setattr(os, "stat", blocked_stat)
    listing = api.sources("grok", root=root, heads=False)
    assert {e.source.session_id: (e.kind, e.parent_id) for e in listing} == {
        CHILD: ("main", None)}
    assert any(_posix(path).endswith(f"{PARENT}/updates.jsonl") for path, _ in listing.unreadable)


def test_a_grok_child_stays_a_subagent_when_its_parent_is_older_than_asked(
        tmp_path: Path) -> None:
    root = tmp_path / "grok" / "sessions"
    parent = _grok_session(root, PARENT, _calls(5))
    _grok_session(root, CHILD, _calls(5))
    _tie(parent, CHILD)
    os.utime(parent / "updates.jsonl", (1_000, 1_000))
    os.utime(root / GROUP / CHILD / "updates.jsonl", (3_000, 3_000))
    listing = api.sources("grok", root=root, heads=False, modified_since=2_000)
    assert {e.source.session_id: (e.kind, e.parent_id) for e in listing} == {
        CHILD: ("subagent", PARENT)}


def test_a_grok_child_stays_a_subagent_when_its_parent_is_held_by_an_earlier_root(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    live = tmp_path / "live"
    later = tmp_path / "later"
    parent = _grok_session(live, PARENT, _calls(5))
    _tie(parent, CHILD)
    later_parent = _grok_session(later, PARENT, _calls(5))
    _tie(later_parent, CHILD)
    _grok_session(later, CHILD, _calls(5))
    os.utime(later_parent / "updates.jsonl", (1_000, 1_000))
    os.utime(later / GROUP / CHILD / "updates.jsonl", (3_000, 3_000))
    from moxi_sessions.source import LIVE, HarnessRoot

    monkeypatch.setattr(
        "moxi_sessions.find.harness_roots",
        lambda harness: (HarnessRoot(live, LIVE), HarnessRoot(later, LIVE)))
    listings = api.corpus("grok", since={str(later): 2_000}, heads=False)
    assert {e.source.session_id: e.kind for e in listings[0]} == {PARENT: "main"}
    assert {e.source.session_id: (e.kind, e.parent_id) for e in listings[1]} == {
        CHILD: ("subagent", PARENT)}


def test_catalog_lists_grok_helpers_under_their_session(grok_root: Path,
                                                         tmp_path: Path) -> None:
    gathered = Catalog({"grok": grok_root}).gather()
    rows = [(e.session, e.subagents) for e in gathered.entries if e.harness == "grok"]
    assert rows == [(PARENT, 2)]


def test_grok_tool_call_carries_its_size_and_no_request(grok_root: Path) -> None:
    child = api.Source("grok", str(grok_root / GROUP / CHILD / "updates.jsonl"), CHILD, CHILD)
    with api.records(child) as read:
        got = list(read)
    assert [r.context_tokens for r in got if r.kind == "tool_call"] == [2007, 4007, 6007]
    assert not [r for r in got if r.kind == "request"]


def test_grok_context_is_the_tool_calls_size(grok_root: Path) -> None:
    child = api.Source("grok", str(grok_root / GROUP / CHILD / "updates.jsonl"), CHILD, CHILD)
    last, first = api.last_context(child), api.first_context(child)
    assert (last.tokens, last.holds_output, last.ended, last.time) == (6007, True, None, 3.0)
    assert (first.tokens, first.holds_output) == (2007, True)


def test_grok_tool_calls_with_no_size_raise(tmp_path: Path) -> None:
    session_dir = _grok_session(tmp_path, PARENT, _calls(None, None))
    source = api.Source("grok", str(session_dir / "updates.jsonl"), PARENT)
    with pytest.raises(Unreadable):
        api.last_context(source)
    with pytest.raises(Unreadable):
        api.first_context(source)


def test_grok_with_no_tool_call_gives_no_size(tmp_path: Path) -> None:
    session_dir = _grok_session(tmp_path, PARENT, [_grok_line("agent_message_chunk",
                                                         content={"text": "hi"})])
    source = api.Source("grok", str(session_dir / "updates.jsonl"), PARENT)
    assert api.last_context(source).tokens is None
    assert api.first_context(source).tokens is None


# --- Muse ----------------------------------------------------------------------------------

M_PARENT = "01a2a6e1-cd34-7cf3-b5ae-a1f0df7a3197"
M_CHILD = "f49b9091-d2a9-7f5c-8674-cb2a97e23ba4"
M_AGENT = "01a2a6e1-ce5d-7210-a7ad-c62e5ffb7fc6"
M_OBSERVER = "01a2a6e1-cf0c-7b73-8d40-74059aee2e01"


def _muse_line(n: int, payload_type: str, payload: dict) -> str:
    return json.dumps({"schema_version": 1, "id": f"rec-{n}", "sequence": n,
                       "recorded_at": n * 1_000_000, "payload_type": payload_type,
                       "payload": payload})


def _completed(n: int, tokens: int) -> str:
    return _muse_line(n, "runtime.session", {"kind": "run", "run_id": "run-1", "event": {
        "kind": "model_completed", "model": "muse-wonder-1.0",
        "usage": {"input_tokens": tokens, "output_tokens": 7}}})


def _bound(n: int, child: str, agent: str, layout: str = "nested_session_v1") -> str:
    return _muse_line(n, "subagent.control.child_session_bound", {
        "kind": "subagent_control", "record": {"kind": "child_session_bound",
                                               "subagent_id": agent,
                                               "child_session_id": child,
                                               "storage_layout": layout}})


def _observer(n: int) -> str:
    return _muse_line(n, "runtime.session", {"kind": "run", "run_id": "run-1", "event": {
        "kind": "memory_reminder_child_session_linked", "child_session_id": M_OBSERVER,
        "reminder_agent_id": "goal-reminder"}})


@pytest.fixture
def muse_root(tmp_path: Path) -> Path:
    root = tmp_path / "muse" / "sessions"
    session_dir = root / "2026" / "12" / "24" / M_PARENT
    session_dir.mkdir(parents=True)
    (session_dir / "session.jsonl").write_text("\n".join(
        [_completed(1, 2000), _bound(2, M_CHILD, M_AGENT), _observer(3), _completed(4, 4000)])
        + "\n")
    child = session_dir / "subagent" / M_CHILD
    child.mkdir(parents=True)
    (child / "session.jsonl").write_text(
        "\n".join([_completed(1, 2000), _completed(2, 4000), _completed(3, 6000)]) + "\n")
    return root


def _muse_parent(root: Path) -> api.Source:
    return api.Source("muse", str(root / "2026" / "12" / "24" / M_PARENT / "session.jsonl"),
                      M_PARENT)


def test_muse_listing_names_the_bound_helper_by_its_subagent_id(muse_root: Path) -> None:
    listing = api.subagents(_muse_parent(muse_root))
    assert listing.state == "listed"
    (entry,) = listing.entries
    assert entry.agent_id == M_AGENT
    assert _posix(entry.source.path).endswith(f"subagent/{M_CHILD}/session.jsonl")
    assert (entry.source.session_id, entry.source.agent_id) == (M_PARENT, M_AGENT)
    assert listing.unreadable_parts == ()
    assert api.subagents(entry.source).state == "none"


def test_muse_subagent_dir_no_line_binds_is_unreadable_never_guessed(muse_root: Path) -> None:
    stray = muse_root / "2026" / "12" / "24" / M_PARENT / "subagent" / "stray"
    stray.mkdir()
    (stray / "session.jsonl").write_text(_completed(1, 10) + "\n")
    listing = api.subagents(_muse_parent(muse_root))
    assert [e.agent_id for e in listing] == [M_AGENT]
    assert listing.unreadable_parts == ((str(stray), "no line of the session binds it"),)
    sources = api.sources("muse", root=muse_root, heads=False)
    assert any(_posix(path).endswith("subagent/stray") for path, _ in sources.unreadable)
    assert len([e for e in sources if e.kind == "subagent"]) == 1


def test_muse_bound_child_with_no_file_and_a_session_with_none(muse_root: Path,
                                                               tmp_path: Path) -> None:
    parent = _muse_parent(muse_root)
    Path(parent.path).write_text(_bound(1, "gone", "agent-gone") + "\n")
    (Path(parent.path).parent / "subagent" / M_CHILD / "session.jsonl").unlink()
    (Path(parent.path).parent / "subagent" / M_CHILD).rmdir()
    listing = api.subagents(parent)
    assert listing.state == "unreadable"
    assert [where for where, _ in listing.unreadable_parts] == ["agent-gone"]
    lone = tmp_path / "lone" / "session.jsonl"
    lone.parent.mkdir()
    lone.write_text(_completed(1, 5) + "\n")
    assert api.subagents(api.Source("muse", str(lone), "lone")).state == "none"


def test_muse_sources_and_catalog_count_the_helper(muse_root: Path) -> None:
    listing = api.sources("muse", root=muse_root, heads=False)
    rows = sorted((e.kind, e.source.session_id, e.source.agent_id, e.parent_id)
                  for e in listing)
    assert rows == [("main", M_PARENT, None, None),
                    ("subagent", M_PARENT, M_AGENT, M_PARENT)]
    gathered = Catalog({"muse": muse_root}).gather()
    assert [(e.session, e.subagents) for e in gathered.entries] == [(M_PARENT, 1)]


def test_muse_context_is_the_requests_input(muse_root: Path) -> None:
    (entry,) = api.subagents(_muse_parent(muse_root)).entries
    last, first = api.last_context(entry), api.first_context(entry.source)
    assert (last.tokens, last.holds_output, last.ended) == (6000, False, None)
    assert first.tokens == 2000


def _muse_at(root: Path, session_id: str,
             children: tuple[tuple[str, str], ...] = (),
             stray: str | None = None) -> Path:
    """One Muse session under `root`, and return its session file."""
    session_dir = root / "2026" / "12" / "24" / session_id
    session_dir.mkdir(parents=True)
    lines = [_completed(1, 2000)]
    for n, (child, agent) in enumerate(children, start=2):
        lines.append(_bound(n, child, agent))
        child_file = session_dir / "subagent" / child / "session.jsonl"
        child_file.parent.mkdir(parents=True)
        child_file.write_text(_completed(1, 1000) + "\n")
    if stray is not None:
        (session_dir / "subagent" / stray).mkdir(parents=True)
    path = session_dir / "session.jsonl"
    path.write_text("\n".join(lines) + "\n")
    return path


def _count_bound(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The session files `bound_helpers` reads while this test lists."""
    seen: list[str] = []
    real = muse.bound_helpers

    def counting(path, end=None):
        seen.append(str(path))
        return real(path, end)

    monkeypatch.setattr(muse, "bound_helpers", counting)
    return seen


def test_a_newer_muse_helper_of_an_older_parent_is_listed(tmp_path: Path) -> None:
    root = tmp_path / "sessions"
    parent = _muse_at(root, M_PARENT, ((M_CHILD, M_AGENT),))
    os.utime(parent, (1_000, 1_000))
    os.utime(parent.parent / "subagent" / M_CHILD / "session.jsonl", (3_000, 3_000))
    listing = api.sources("muse", root=root, heads=False, modified_since=2_000)
    assert [(e.kind, e.source.session_id, e.source.agent_id, e.parent_id) for e in listing] == [
        ("subagent", M_PARENT, M_AGENT, M_PARENT)]
    assert listing.unreadable == ()


def test_an_older_muse_helper_of_a_newer_parent_is_left_out(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "sessions"
    parent = _muse_at(root, M_PARENT, ((M_CHILD, M_AGENT),))
    os.utime(parent, (3_000, 3_000))
    os.utime(parent.parent / "subagent" / M_CHILD / "session.jsonl", (1_000, 1_000))
    seen = _count_bound(monkeypatch)
    listing = api.sources("muse", root=root, heads=False, modified_since=2_000)
    assert [(e.kind, e.parent_id) for e in listing] == [("main", None)]
    assert seen == []


def test_an_old_muse_parent_whose_helpers_are_all_old_is_not_read(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "sessions"
    parent = _muse_at(root, M_PARENT, ((M_CHILD, M_AGENT),))
    os.utime(parent, (1_000, 1_000))
    os.utime(parent.parent / "subagent" / M_CHILD / "session.jsonl", (1_000, 1_000))
    seen = _count_bound(monkeypatch)
    listing = api.sources("muse", root=root, heads=False, modified_since=2_000)
    assert list(listing) == []
    assert listing.unreadable == ()
    assert seen == []


def test_an_unbound_muse_child_dir_is_named_when_its_file_passes_the_filter(
        tmp_path: Path) -> None:
    root = tmp_path / "sessions"
    parent = _muse_at(root, M_PARENT, ((M_CHILD, M_AGENT),), stray="stray")
    stray = parent.parent / "subagent" / "stray"
    (stray / "session.jsonl").write_text(_completed(1, 10) + "\n")
    empty = parent.parent / "subagent" / "empty"
    empty.mkdir()
    whole = api.sources("muse", root=root, heads=False)
    named = [_posix(path) for path, _why in whole.unreadable]
    assert any(path.endswith("subagent/stray") for path in named)
    assert any(path.endswith("subagent/empty") for path in named)
    os.utime(parent, (1_000, 1_000))
    os.utime(parent.parent / "subagent" / M_CHILD / "session.jsonl", (1_000, 1_000))
    os.utime(stray / "session.jsonl", (3_000, 3_000))
    filtered = api.sources("muse", root=root, heads=False, modified_since=2_000)
    assert [e.kind for e in filtered] == []
    filtered_paths = [_posix(path) for path, _why in filtered.unreadable]
    assert any(path.endswith("subagent/stray") for path in filtered_paths)
    assert not any(path.endswith("subagent/empty") for path in filtered_paths)


def test_a_listed_helper_of_an_old_muse_parent_is_held_for_a_later_root(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    live = tmp_path / "live"
    later = tmp_path / "later"
    parent = _muse_at(live, M_PARENT, ((M_CHILD, M_AGENT),))
    os.utime(parent, (1_000, 1_000))
    os.utime(parent.parent / "subagent" / M_CHILD / "session.jsonl", (3_000, 3_000))
    other = "01a2a6e1-dd00-7cf3-b5ae-a1f0df7a3198"
    other_child = "01a2a6e1-dd01-7f5c-8674-cb2a97e23ba5"
    other_agent = "01a2a6e1-dd02-7210-a7ad-c62e5ffb7fc7"
    other_file = _muse_at(live, other)
    os.utime(other_file, (3_000, 3_000))
    later_parent = _muse_at(later, M_PARENT, ((M_CHILD, M_AGENT),))
    os.utime(later_parent, (4_000, 4_000))
    os.utime(later_parent.parent / "subagent" / M_CHILD / "session.jsonl", (4_000, 4_000))
    other_copy = _muse_at(later, other, ((other_child, other_agent),))
    os.utime(other_copy, (1_000, 1_000))
    os.utime(other_copy.parent / "subagent" / other_child / "session.jsonl", (4_000, 4_000))
    from moxi_sessions.source import LIVE, HarnessRoot

    monkeypatch.setattr(
        "moxi_sessions.find.harness_roots",
        lambda harness: (HarnessRoot(live, LIVE), HarnessRoot(later, LIVE)))
    listings = api.corpus("muse", since={str(live): 2_000, str(later): 2_000}, heads=False)
    live_rows = sorted((e.kind, e.source.session_id, e.source.agent_id) for e in listings[0])
    assert live_rows == [("main", other, None), ("subagent", M_PARENT, M_AGENT)]
    assert [(e.kind, e.source.session_id) for e in listings[1]] == []
    assert listings[1].shadowed == 2


# --- the page ------------------------------------------------------------------------------

def test_page_opens_a_muse_helper_under_its_session(muse_root: Path,
                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    from test_page import listing, window

    monkeypatch.setenv("MUSE_SESSIONS_DIR", str(muse_root))
    (entry,) = listing("muse", M_PARENT)["entries"]
    assert (entry["session"], entry["agent"]) == (M_PARENT, M_AGENT)
    assert entry["route"] == f"muse/{M_PARENT}/{M_AGENT}"
    opened = window("muse", M_PARENT, f"&agent={M_AGENT}")
    assert opened["agent"] == M_AGENT
    assert _posix(opened["path"]).endswith(f"subagent/{M_CHILD}/session.jsonl")


def test_page_opens_a_grok_helper_at_its_own_id(grok_root: Path,
                                                monkeypatch: pytest.MonkeyPatch) -> None:
    from test_page import listing, refused

    monkeypatch.setenv("GROK_HOME", str(grok_root.parent))
    rows = {row["agent_id"]: row for row in listing("grok", PARENT)["entries"]}
    assert (rows[CHILD]["session"], rows[CHILD]["agent"]) == (CHILD, None)
    assert rows[CHILD]["route"] == f"grok/{CHILD}"
    said = refused("/api/window", f"harness=grok&session={PARENT}&agent={CHILD}")
    assert "a session of its own" in said
