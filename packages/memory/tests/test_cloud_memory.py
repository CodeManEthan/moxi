"""memory with sessions' store of pulled cloud copies: the store walked as one more Claude
Code folder, the session table's `is_cloud`, a copy's project label from the folder its
lines carry (none without one) and following that folder, `is_cloud` and `cloud` on search
hits, the walk a pull starts, a rewritten copy read again, an emptied store that still
answers, and a line a hand copy shares with a stored copy kept as one row."""

from __future__ import annotations

import importlib
import itertools
import json
import os
import sys
from pathlib import Path

import pytest
from moxi_sessions import api
from test_ingest import TOKEN, claude, config, run

from moxi_memory import cli, export, index, roots, search, start, state, table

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


def stored_copy(sid: str, *turns: tuple[str, str], serial: int | None = None,
                cwd: str | os.PathLike | None = None, tool: str | None = None
                ) -> T.ClaudeTranscript:
    """A stored copy as sessions writes it: the cloud's lines under the store id, in the
    store's one project folder, with `cwd` the folder sessions placed it in (none by
    default). Its line uuids start after `serial`, by default after every other
    transcript's. With `tool`, a tool call whose result is `tool` follows the turns."""
    t = T.ClaudeTranscript(cloud.store_root(), session_id=sid, project=cloud.STORE_PROJECT)
    t._count = next(_serials) if serial is None else serial
    for prompt, answer in turns:
        t.user(prompt, origin="human")
        t.assistant(answer)
    if tool is not None:
        call = t.request().tool_use("Read", {"file_path": "made-up.txt"})
        t.tool_result(call, tool)
    write_stored(t, cwd)
    return t


def write_stored(t: T.ClaudeTranscript, cwd: str | os.PathLike | None = None) -> Path:
    """Write `t` with every line's `cwd` set to `cwd` as its last key, or taken off."""
    lines = []
    for text in t.lines:
        line = json.loads(text)
        line.pop("cwd", None)
        line.pop("entrypoint", None)
        if cwd is not None:
            line["cwd"] = str(cwd)
        lines.append(json.dumps(line))
    t.lines = lines
    return t.write()


def place_again(t: T.ClaudeTranscript, cwd: str | os.PathLike | None) -> None:
    """Write the copy again whole in another folder, as sessions does: to a new file put in
    its place."""
    tmp = t.path.with_suffix(".tmp")
    lines = []
    for text in t.lines:
        line = json.loads(text)
        line.pop("cwd", None)
        if cwd is not None:
            line["cwd"] = str(cwd)
        lines.append(json.dumps(line))
    t.lines = lines
    tmp.write_text("".join(line + "\n" for line in lines), encoding="utf-8")
    os.replace(tmp, t.path)


def labels_of(table_name: str) -> dict[str, set]:
    """The labels of a table's rows (`rows` or `tails`), by session."""
    out: dict[str, set] = {}
    with index.open_read() as reader:
        for sid, label in reader.conn.execute(f"SELECT session_id, label FROM {table_name}"):
            out.setdefault(sid, set()).add(label)
    return out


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


# -- the walk a pull starts ------------------------------------------------------------

def test_sessions_tells_memory_after_a_pull_stores_lines(monkeypatch):
    started = []
    monkeypatch.setattr(start, "spawn", lambda args: started.append(args) or 1)
    cloudpull = importlib.import_module("moxi_sessions.cloudpull")
    cloudpull.tell_stored([STORE_ID, OTHER_STORE_ID])
    assert started == [["--walk"]]


# -- a copy placed in a folder ---------------------------------------------------------

def test_a_placed_copy_has_its_projects_label_search_start_list_and_export(tmp_path,
                                                                          capsys):
    repo = tmp_path / "alpha"
    (repo / ".git").mkdir(parents=True)
    stored_copy(STORE_ID, ("the placed prompt about ibises", "the placed answer"), cwd=repo)
    stored_copy(OTHER_STORE_ID, ("the unplaced prompt about ibises", "an answer"))

    walk()

    sc = state.connect()
    try:
        row = table.row(sc, "claude", STORE_ID)
        assert row.is_cloud and row.label == "alpha" and row.cwd == str(repo)
        assert [r.session_id for r in table.project_sessions(sc, "alpha", ("claude", "me"))
                ] == [STORE_ID]
        unplaced = table.row(sc, "claude", OTHER_STORE_ID)
        assert unplaced.label is None and unplaced.cwd is None
    finally:
        sc.close()
    found = hits("ibises")
    assert found[STORE_ID].project == "alpha" and found[OTHER_STORE_ID].project is None
    assert cli.main(["search", "ibises", "--project", "alpha", "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert [h["session_id"] for h in doc["hits"]] == [STORE_ID]

    out = tmp_path / "out"
    out.mkdir()
    done = export.export(repo, to=out, push=False)
    assert done.ok and done.sessions == 1
    assert sorted(p.name for p in (out / "sessions").iterdir()) == [f"{STORE_ID}.jsonl"]


def test_a_copy_stored_without_a_label_gets_one_once_it_is_placed(tmp_path):
    repo = tmp_path / "alpha"
    (repo / ".git").mkdir(parents=True)
    t = stored_copy(STORE_ID, ("a prompt about egrets", "an answer"), tool="a tool's output")
    walk()
    assert labels_of("rows")[STORE_ID] == {None} and labels_of("tails")[STORE_ID] == {None}

    place_again(t, repo)
    walk()

    assert labels_of("rows")[STORE_ID] == {"alpha"}
    assert labels_of("tails")[STORE_ID] == {"alpha"}
    sc = state.connect()
    try:
        assert table.row(sc, "claude", STORE_ID).label == "alpha"
    finally:
        sc.close()


def test_a_copys_label_follows_its_dir_and_nothing_else_moves(tmp_path):
    alpha, beta, hand_dir = tmp_path / "alpha", tmp_path / "beta", tmp_path / "delta"
    for repo in (alpha, beta, hand_dir):
        (repo / ".git").mkdir(parents=True)
    local_dir = tmp_path / "gamma" / "sub"
    local_dir.mkdir(parents=True)
    # A teleport by hand of the same cloud lines (the same uuids), read first.
    hand = claude(HAND_SID, cwd=str(hand_dir))
    hand.user("the shared prompt about storks", origin="human")
    hand.assistant("the shared answer about storks")
    hand.write()
    local = claude(LIVE_SID, serial=5000, cwd=str(local_dir))
    local.user("a local prompt about cranes", origin="human")
    local.assistant("a local answer")
    local.write()
    walk()
    t = stored_copy(STORE_ID, ("the shared prompt about storks",
                               "the shared answer about storks"), serial=0, cwd=alpha)
    t.user("a turn only the copy holds", origin="human")
    t.assistant("its answer")
    call = t.request().tool_use("Read", {"file_path": "made-up.txt"})
    t.tool_result(call, "the copy's tool output")
    write_stored(t, alpha)
    walk()
    assert labels_of("rows")[STORE_ID] == {"alpha"}
    assert labels_of("tails")[STORE_ID] == {"alpha"}

    place_again(t, beta)
    (tmp_path / "gamma" / ".git").mkdir()          # the local folder now gives `gamma`
    local.user("a second local prompt", origin="human")
    local.assistant("a second local answer")
    local.write()
    walk()

    sc = state.connect()
    try:
        assert table.row(sc, "claude", STORE_ID).label == "beta"
        assert table.row(sc, "claude", LIVE_SID).label == "sub"
        written = table.row(sc, "claude", STORE_ID).written
    finally:
        sc.close()
    assert labels_of("rows")[STORE_ID] == {"beta"}
    assert labels_of("tails")[STORE_ID] == {"beta"}
    assert labels_of("rows")[LIVE_SID] == {"sub"}
    shared = [(sid, held) for sid, held, text in by_key().values() if "storks" in text]
    assert shared == [(HAND_SID, "live")] * 2
    assert labels_of("rows")[HAND_SID] == {"delta"}
    assert set(hits("storks")) == {HAND_SID}

    walk()

    sc = state.connect()
    try:
        assert table.row(sc, "claude", STORE_ID).written == written
    finally:
        sc.close()


# -- a copy's name ---------------------------------------------------------------------

KEY = "session_0123456789abcdefABCD"
OTHER_KEY = "session_fedcba9876543210ZYXW"
ME = ("claude", "me")


def name_entry(key: str, identity: str | None) -> None:
    """Give `key`'s entry in sessions' list the identity a chat's `startup` named, or take
    it off (an entry added by hand)."""
    cloud.cloud_add(key, source="hand")

    def apply(doc):
        entry = doc["sessions"][cloud.HARNESS][key]
        if identity is None:
            entry.pop("identity", None)
        else:
            entry["identity"] = identity

    cloud.change(apply)


def rows_now() -> dict[str, table.Row]:
    sc = state.connect()
    try:
        return {r.session_id: r for r in table.every_row(sc)}
    finally:
        sc.close()


def listed(identity: str) -> list[str]:
    sc = state.connect()
    try:
        return [r.session_id for r in table.agent_sessions(sc, identity, ME)]
    finally:
        sc.close()


def test_a_named_copy_is_in_its_agents_start_list_placed_or_not(tmp_path):
    repo = tmp_path / "alpha"
    (repo / ".git").mkdir(parents=True)
    stored_copy(STORE_ID, ("a placed prompt about plovers", "an answer"), cwd=repo)
    stored_copy(OTHER_STORE_ID, ("an unplaced prompt about plovers", "an answer"))
    name_entry(KEY, "scout")
    name_entry(OTHER_KEY, "scout")

    walk()

    rows = rows_now()
    assert (rows[STORE_ID].identity, rows[OTHER_STORE_ID].identity) == ("scout", "scout")
    assert sorted(listed("scout")) == sorted([STORE_ID, OTHER_STORE_ID])
    assert listed("ranger") == []
    sc = state.connect()
    try:
        [line] = table.project_sessions(sc, "alpha", ME)
        assert (line.session_id, line.identity) == (STORE_ID, "scout")
    finally:
        sc.close()


def test_a_copy_read_already_and_named_afterwards_is_named_by_the_next_walk():
    stored_copy(STORE_ID, ("a prompt about godwits", "an answer"))
    walk()
    assert rows_now()[STORE_ID].identity is None
    name_entry(KEY, "scout")

    report = walk()

    assert report.sources == 0                    # the copy wasn't read again
    assert rows_now()[STORE_ID].identity == "scout"
    assert listed("scout") == [STORE_ID]


def test_a_changed_name_replaces_the_old_and_nothing_unchanged_is_written(tmp_path):
    local = claude(LIVE_SID, cwd=str(tmp_path))
    local.user("a local prompt about curlews", origin="human")
    local.assistant("a local answer")
    local.write()
    stored_copy(STORE_ID, ("a prompt about curlews", "an answer"))
    stored_copy(OTHER_STORE_ID, ("another prompt about curlews", "an answer"))
    name_entry(KEY, "scout")
    name_entry(OTHER_KEY, None)
    walk()
    sc = state.connect()
    try:
        # The local session's identity, as its start listener writes it, and a name the
        # copy without one in the list holds from before.
        assert table.write_identity(sc, "claude", LIVE_SID, "comms-name")
        assert table.write_identity(sc, "claude", OTHER_STORE_ID, "kept")
    finally:
        sc.close()
    name_entry(KEY, "ranger")

    walk()

    rows = rows_now()
    assert rows[STORE_ID].identity == "ranger"
    assert (rows[LIVE_SID].identity, rows[OTHER_STORE_ID].identity) == ("comms-name", "kept")
    assert listed("ranger") == [STORE_ID] and listed("scout") == []
    written = {sid: row.written for sid, row in rows.items()}

    walk()

    rows = rows_now()
    assert {sid: row.written for sid, row in rows.items()} == written
    assert {sid: row.identity for sid, row in rows.items()} == {
        LIVE_SID: "comms-name", STORE_ID: "ranger", OTHER_STORE_ID: "kept"}


def test_an_entry_without_a_row_makes_none():
    name_entry(KEY, "scout")
    stored_copy(OTHER_STORE_ID, ("a prompt about knots", "an answer"))
    name_entry(OTHER_KEY, "scout")
    walk()
    assert set(rows_now()) == {OTHER_STORE_ID}
    assert listed("scout") == [OTHER_STORE_ID]


@pytest.mark.parametrize("why", ["older", "unreadable"])
def test_without_the_list_the_walk_reads_the_copies_all_the_same(monkeypatch, caplog, why):
    from moxi import modules

    stored_copy(STORE_ID, ("a prompt about stints", "an answer"))
    name_entry(KEY, "scout")
    if why == "older":
        real = modules.load
        monkeypatch.setattr(modules, "load", lambda name, interface=None: (
            real(name, interface=99) if name == "sessions" and interface == 18
            else real(name, interface=interface)))
    else:
        def unreadable():
            raise OSError("made-up: the list can't be read")

        monkeypatch.setattr(api, "cloud_sessions", unreadable)

    with caplog.at_level("WARNING", logger="moxi.memory"):
        report = walk()

    assert report.unreadable == 0
    assert set(hits("stints")) == {STORE_ID}
    assert rows_now()[STORE_ID].identity is None
    warned = [r for r in caplog.records if "list of cloud sessions" in r.getMessage()]
    assert len(warned) == (1 if why == "unreadable" else 0)
    monkeypatch.undo()
    walk()
    assert rows_now()[STORE_ID].identity == "scout"


def test_the_list_is_read_once_in_a_run_and_only_when_it_reads_claude(monkeypatch):
    stored_copy(STORE_ID, ("a prompt about dunlins", "an answer"))
    stored_copy(OTHER_STORE_ID, ("another prompt about dunlins", "an answer"))
    name_entry(KEY, "scout")
    name_entry(OTHER_KEY, "ranger")
    real = api.cloud_sessions
    reads = []
    monkeypatch.setattr(api, "cloud_sessions", lambda: reads.append(1) or real())

    walk()
    assert len(reads) == 1
    assert {sid: r.identity for sid, r in rows_now().items()} == {
        STORE_ID: "scout", OTHER_STORE_ID: "ranger"}
    run(config=config(harnesses=["codex"]))
    assert len(reads) == 1


def test_a_rebuild_keeps_the_names():
    stored_copy(STORE_ID, ("a prompt about sanderlings", "an answer"))
    stored_copy(OTHER_STORE_ID, ("another prompt about sanderlings", "an answer"))
    name_entry(KEY, "scout")
    walk()
    name_entry(OTHER_KEY, "ranger")

    report = rebuild()

    assert report.dropped == 0
    assert {sid: r.identity for sid, r in rows_now().items()} == {
        STORE_ID: "scout", OTHER_STORE_ID: "ranger"}
    assert listed("scout") == [STORE_ID] and listed("ranger") == [OTHER_STORE_ID]
