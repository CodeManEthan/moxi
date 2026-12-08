"""memory with sessions' store of pulled cloud copies: the store walked as one more Claude
Code folder, the session table's `is_cloud` and no project label, `is_cloud` and `cloud`
on search hits, the `moxi.sessions.cloud` entry point, a rewritten copy read again, an
emptied store that still answers, and a line a hand copy shares with a stored copy kept
as one row."""

from __future__ import annotations

import itertools
import json
import os
import sys
import tomllib
from importlib import metadata
from pathlib import Path

import pytest
from moxi_sessions import api
from test_ingest import TOKEN, claude, config, run

from moxi_memory import cli, index, roots, search, start, state, table

pytestmark = pytest.mark.skipif(sys.platform == "win32",
                                reason="Windows: memory's index locks with fcntl, so memory doesn't run there")

T = api.testing
cloud = api.cloud
LIVE_SID = "0190b000-0000-7000-8000-00000000e001"
HAND_SID = "0190b000-0000-7000-8000-00000000e002"
STORE_ID = cloud.store_id("session_0123456789abcdefABCD")
OTHER_STORE_ID = cloud.store_id("session_fedcba9876543210ZYXW")
CLAUDE_ONLY = config(harnesses=["claude"])
_serials = itertools.count(1000, 100)


def walk():
    return run(config=CLAUDE_ONLY)


def rebuild():
    return run("rebuild", config=CLAUDE_ONLY)


def stored_copy(sid: str, *turns: tuple[str, str],
                serial: int | None = None) -> T.ClaudeTranscript:
    """A stored copy as sessions writes it: the cloud's lines under the store id, in the
    store's one project folder, with no `cwd`. Its line uuids start after `serial`, by
    default after every other transcript's."""
    t = T.ClaudeTranscript(cloud.store_root(), session_id=sid, project=cloud.STORE_PROJECT)
    t._count = next(_serials) if serial is None else serial
    for prompt, answer in turns:
        t.user(prompt, origin="human")
        t.assistant(answer)
    write_stored(t)
    return t


def write_stored(t: T.ClaudeTranscript) -> Path:
    lines = []
    for text in t.lines:
        line = json.loads(text)
        line.pop("cwd", None)
        lines.append(json.dumps(line))
    t.lines = lines
    return t.write()


def hits(words: str) -> dict[str, search.Hit]:
    return {h.session_id: h for h in search.search(words, limit=20).hits}


def by_key() -> dict[str, tuple[str, str, str]]:
    with index.open_read() as reader:
        return {key: (sid, held, text) for key, sid, held, text in reader.conn.execute(
            "SELECT key, session_id, held_in, text FROM rows")}


def test_a_walk_indexes_a_stored_copy_marked_cloud_and_with_no_label(tmp_path, capsys):
    repo = tmp_path / "alpha"
    (repo / ".git").mkdir(parents=True)
    live = claude(LIVE_SID, cwd=str(repo))
    live.user("the lantern on this machine", origin="human")
    live.assistant("a live answer")
    live.write()
    stored_copy(STORE_ID, (f"the lantern in the cloud {TOKEN}", "a cloud answer"))

    report = walk()

    assert report.unreadable == 0
    with index.open_read() as reader:
        recs = {r.path: r for r in roots.read(reader.conn, "claude")}
    store = recs[str(cloud.store_root())]
    assert store.held_in == "cloud" and store.answered and not store.is_archive

    found = hits("lantern")
    assert set(found) == {LIVE_SID, STORE_ID}
    assert found[STORE_ID].held_in == "cloud" and found[STORE_ID].is_cloud
    assert found[STORE_ID].project is None
    assert "ghp_" not in found[STORE_ID].snippet            # redacted as any session
    assert not found[LIVE_SID].is_cloud and found[LIVE_SID].project == "alpha"

    sc = state.connect()
    try:
        copy = table.row(sc, "claude", STORE_ID)
        assert copy.is_cloud and copy.label is None
        assert copy.cwd is None and copy.main_cwd is None
        assert not table.row(sc, "claude", LIVE_SID).is_cloud
    finally:
        sc.close()

    assert cli.main(["search", "lantern"]) == 0
    out = capsys.readouterr().out
    line = next(x for x in out.splitlines() if STORE_ID in x)
    assert line.split("  ")[0].endswith("claude cloud")
    assert "claude cloud" not in next(x for x in out.splitlines() if LIVE_SID in x)

    assert cli.main(["search", "lantern", "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    marks = {h["session_id"]: (h["held_in"], h["is_cloud"]) for h in doc["hits"]}
    assert marks == {LIVE_SID: ("live", False), STORE_ID: ("cloud", True)}
    cloud_hit = next(h for h in doc["hits"] if h["session_id"] == STORE_ID)
    assert cloud_hit["read_command"].startswith(f"moxi sessions read {STORE_ID} --around ")


def test_a_cloud_copy_appears_in_no_start_list():
    stored_copy(STORE_ID, ("a cloud prompt", "a cloud answer"))
    walk()
    sc = state.connect()
    try:
        row = table.row(sc, "claude", STORE_ID)
        assert row.settled and row.label is None and row.identity is None
        # Not even under the name of the store's project folder.
        assert table.project_sessions(sc, cloud.STORE_PROJECT, ("claude", "me")) == []
        assert [r.session_id for r in table.every_row(sc) if r.is_cloud] == [STORE_ID]
    finally:
        sc.close()


def test_a_rewritten_copy_is_read_again_from_its_start():
    t = stored_copy(STORE_ID, ("first prompt about otters", "first answer"),
                    ("second prompt", "second answer"))
    walk()
    assert any("otters" in text for _, _, text in by_key().values())

    # The merge rewrites the copy whole: its first line's text changes and a line is
    # added, written to a new file put in place.
    first = json.loads(t.lines[0])
    first["message"]["content"] = "first prompt about beavers"
    t.lines[0] = json.dumps(first)
    t.user("third prompt about herons", origin="human")
    t.assistant("third answer")
    tmp = t.path.with_suffix(".tmp")
    tmp.write_text("".join(line + "\n" for line in t.lines), encoding="utf-8")
    os.replace(tmp, t.path)

    walk()

    texts = [text for _, _, text in by_key().values()]
    assert any("beavers" in text for text in texts)
    assert not any("otters" in text for text in texts)
    assert any("herons" in text for text in texts)
    assert hits("beavers")[STORE_ID].is_cloud


def test_a_store_with_every_copy_removed_answers_and_a_rebuild_drops_their_rows():
    one = stored_copy(STORE_ID, ("a copy about walruses", "an answer"))
    two = stored_copy(OTHER_STORE_ID, ("a copy about narwhals", "an answer"))
    walk()
    assert set(hits("walruses")) == {STORE_ID} and set(hits("narwhals")) == {OTHER_STORE_ID}

    one.path.unlink()
    two.path.unlink()
    assert cloud.store_dir().is_dir()             # sessions keeps the store's folder

    walk()
    # Removing a copy leaves its rows until a rebuild.
    assert set(hits("walruses")) == {STORE_ID}
    with index.open_read() as reader:
        store = {r.path: r for r in roots.read(reader.conn, "claude")}[str(cloud.store_root())]
    assert store.answered

    report = rebuild()

    assert report.dropped == 2
    assert hits("walruses") == {} and hits("narwhals") == {}
    with index.open_read() as reader:
        store = {r.path: r for r in roots.read(reader.conn, "claude")}[str(cloud.store_root())]
    assert store.answered
    sc = state.connect()
    try:
        assert table.row(sc, "claude", STORE_ID) is None
        assert table.row(sc, "claude", OTHER_STORE_ID) is None
    finally:
        sc.close()


@pytest.mark.parametrize("stored_first", [False, True])
def test_a_hand_copy_and_a_stored_copy_give_one_row_per_shared_line(tmp_path, stored_first):
    repo = tmp_path / "alpha"
    (repo / ".git").mkdir(parents=True)

    def hand_copy():
        # A teleport by hand: the same cloud lines (the same uuids) under a local id,
        # with a turn the user added after it.
        t = claude(HAND_SID, cwd=str(repo))
        t.user("the shared prompt about quokkas", origin="human")
        t.assistant("the shared answer about quokkas")
        t.user("a turn only the hand copy holds", origin="human")
        t.write()

    if stored_first:
        stored_copy(STORE_ID, ("the shared prompt about quokkas",
                               "the shared answer about quokkas"), serial=0)
        walk()
        hand_copy()
        walk()
        first = STORE_ID
    else:
        hand_copy()
        stored_copy(STORE_ID, ("the shared prompt about quokkas",
                               "the shared answer about quokkas"), serial=0)
        walk()
        first = HAND_SID

    shared = [v for v in by_key().values() if "quokkas" in v[2]]
    assert len(shared) == 2
    assert {sid for sid, _, _ in shared} == {first}
    assert [v[0] for v in by_key().values() if "only the hand copy" in v[2]] == [HAND_SID]

    # A rebuild reads the live root first, so the shared lines go to the hand copy.
    rebuild()
    shared = [v for v in by_key().values() if "quokkas" in v[2]]
    assert len(shared) == 2
    assert {(sid, held) for sid, held, _ in shared} == {(HAND_SID, "live")}
    found = hits("quokkas")
    assert set(found) == {HAND_SID}
    assert not found[HAND_SID].is_cloud and found[HAND_SID].project == "alpha"


# -- the entry point --------------------------------------------------------------------

def test_memory_declares_its_cloud_stored_entry_point():
    pyproject = tomllib.loads(
        (Path(__file__).parents[1] / "pyproject.toml").read_text(encoding="utf-8"))
    points = pyproject["project"]["entry-points"]["moxi.sessions.cloud"]
    assert points == {"memory": "moxi_memory.start:on_cloud_stored"}
    installed = [e for e in metadata.entry_points(group="moxi.sessions.cloud")
                 if e.name == "memory"]
    assert [e.value for e in installed] == ["moxi_memory.start:on_cloud_stored"]
    assert installed[0].load() is start.on_cloud_stored


def test_the_entry_point_starts_one_asked_walk_and_returns(monkeypatch):
    started = []
    monkeypatch.setattr(start, "spawn", lambda args: started.append(args) or 4242)
    assert start.on_cloud_stored((STORE_ID, OTHER_STORE_ID)) == 4242
    assert started == [["--walk", "--asked"]]


def test_a_start_that_fails_never_fails_the_pull(monkeypatch):
    def broken(args):
        raise OSError("no such script")

    monkeypatch.setattr(start, "spawn", broken)
    assert start.on_cloud_stored((STORE_ID,)) is None


def test_sessions_tells_memory_after_a_pull_stores_lines(monkeypatch):
    # sessions calls each entry point of its group with the store ids a pull run stored.
    hearers = [ep for ep in metadata.entry_points(group="moxi.sessions.cloud")
               if ep.name == "memory"]
    assert len(hearers) == 1
    started = []
    monkeypatch.setattr(start, "spawn", lambda args: started.append(args) or 1)
    hearers[0].load()((STORE_ID,))
    assert started == [["--walk", "--asked"]]
