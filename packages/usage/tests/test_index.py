"""The pass: lanes, reuse, reads, holds, gone sources, the import skip, project keys,
the lock, rebuilds and cancellation. After every pass a test makes, the stored claims
agree with the `claimed` view."""

import json
import os
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest
from moxi_dev.testing import toml_string

import moxi.files
import moxi.store
from moxi_sessions import api as sessions
from moxi_usage import cli, index, keys, store
from moxi_usage import readings as readings_store

from conftest import stored, write_config

ClaudeTranscript = sessions.testing.ClaudeTranscript
CodexRollout = sessions.testing.CodexRollout
GrokSession = sessions.testing.GrokSession
OpenCode2Db = sessions.testing.OpenCode2Db
OpenCodeDb = sessions.testing.OpenCodeDb
grok_usage = sessions.testing.grok_usage
usage = sessions.testing.usage
token_usage = sessions.testing.token_usage
write_imports = sessions.testing.write_imports

NOW = 1793400000.0


class Readings:
    """Stands for the readings store: keeps what the pass hands it."""

    def __init__(self):
        self.added: list = []
        self.pruned: list[float] = []

    def add_codex(self, records, *, now, env=None, source_root=None,
                  usage_account_id=None):
        records = list(records)
        self.added.extend(records)
        return len(records)

    def prune(self, *, now, env=None):
        self.pruned.append(now)
        return 0


class Projects:
    """Stands for projects' API: `for_path` answers from a table of roots, and every
    path it is asked about is kept."""

    class Unreadable(Exception):
        pass

    class Project:
        def __init__(self, key):
            self.key = key

    def __init__(self, roots):
        self.roots = dict(roots)
        self.asked: list[str] = []

    def for_path(self, path):
        self.asked.append(path)
        for root, key in self.roots.items():
            if path == root or path.startswith(root.rstrip(os.sep) + os.sep):
                return self.Project(key)
        return None


@pytest.fixture
def readings():
    return Readings()


@pytest.fixture
def roots():
    return {name: Path(sessions.root(name)) for name in ("claude", "codex", "opencode")}


def run(readings, **kw):
    kw.setdefault("projects", None)
    kw.setdefault("now", NOW)
    kw.setdefault("workers", 1)
    result = index.pass_(readings=readings, **kw)
    conn = store.connect()
    try:
        assert store.check(conn) == []
    finally:
        conn.close()
    return result


def rows(sql, *args):
    conn = store.connect()
    try:
        return [dict(row) for row in conn.execute(sql, args)]
    finally:
        conn.close()


def files(lane=None):
    if lane is None:
        return rows("SELECT * FROM files ORDER BY lane, path, part")
    return rows("SELECT * FROM files WHERE lane = ? ORDER BY path, part", lane)


def requests(path=None):
    sql = ("SELECT f.lane, f.path, f.part, r.key, r.seq, r.ts, r.model, r.input, "
           "r.cache_read, r.cache_write, r.output, r.won FROM requests r "
           "JOIN files f ON f.id = r.file_id")
    if path is not None:
        return rows(sql + " WHERE f.path = ? ORDER BY r.seq, r.key", stored(path))
    return rows(sql + " ORDER BY f.lane, f.path, f.part, r.seq, r.key")


def won():
    return rows("SELECT key, output FROM requests WHERE won = 1 ORDER BY key")


def transcript(root, session, **kw):
    t = ClaudeTranscript(root, session_id=session, **kw)
    t.user("go")
    t.assistant("one", usage=usage(output=11))
    t.user("more")
    t.assistant("two", usage=usage(output=22))
    return t


SESSION_A = "0190b000-0000-7000-8000-0000000000a1"
SESSION_B = "0190b000-0000-7000-8000-0000000000b2"
THREAD_A = "0190c000-0000-7000-8000-00000000c0a1"
THREAD_B = "0190c000-0000-7000-8000-00000000c0b2"


# --- the claude lane --------------------------------------------------------------------

def test_a_claude_session_its_subagent_and_workflow_agent_are_indexed(readings, roots):
    t = transcript(roots["claude"], SESSION_A)
    agent = t.subagent("a01")
    agent.user("look")
    agent.assistant("found", usage=usage(output=5), request_id="req_agent_1")
    flow = t.subagent("a02", workflow="wf_one")
    flow.user("step")
    flow.assistant("did", usage=usage(output=6), request_id="req_flow_1")
    t.title("the title")
    t.write()

    result = run(readings)

    assert result.read == 3 and result.reused == 0
    by_kind = {row["kind"]: row for row in files("claude")}
    assert set(by_kind) == {"main", "subagent", "workflow"}
    main = by_kind["main"]
    assert main["session_id"] == SESSION_A and main["agent_id"] is None
    assert main["origin"] == "cli" and main["cwd"] == "/work/project"
    assert main["title"] == "the title" and main["rank"] == 0
    assert main["first_ts"] is not None and main["last_ts"] >= main["first_ts"]
    assert by_kind["subagent"]["agent_id"] == "a01"
    assert by_kind["subagent"]["parent_session"] == SESSION_A
    assert sorted(r["output"] for r in won()) == [5, 6, 11, 22]
    assert readings.pruned == [NOW]


def test_a_configured_account_lane_stamps_its_source_root_and_owner(readings, tmp_path):
    home = tmp_path / "alternate"
    root = home / "projects"
    write_config(f'[[usage_account]]\nid = "max"\nname = "Max"\n'
                 f'harness = "claude"\nhome = {toml_string(home)}\ndefault = true\n')
    transcript(root, SESSION_A).write()
    run(readings, lanes=["account:max"])
    [row] = files("account:max")
    assert row["source_root"] == stored(root) and row["usage_account_id"] == "max"
    conn = store.connect()
    try:
        inherited = conn.execute(
            "SELECT DISTINCT source_root, usage_account_id FROM claimed").fetchall()
        assert [tuple(item) for item in inherited] == [(stored(root), "max")]
    finally:
        conn.close()


def test_an_unchanged_file_is_reused_and_a_grown_one_is_read_from_its_cursor(readings,
                                                                             roots):
    t = transcript(roots["claude"], SESSION_A)
    t.write()
    run(readings)
    again = run(readings)
    assert (again.read, again.reused) == (0, 1)

    t.user("and more")
    t.assistant("three", usage=usage(output=33))
    t.flush()
    grown = run(readings)
    assert (grown.read, grown.reused) == (1, 0)
    assert sorted(r["output"] for r in won()) == [11, 22, 33]


def test_a_file_id_past_sqlites_signed_range_is_kept_and_reused(readings, roots,
                                                                 monkeypatch):
    import dataclasses

    # On Windows a file's st_ino is its 64-bit file id, which may pass 2**63 - 1.
    listed = index._list

    def wide(sessions, lane):
        found = listed(sessions, lane)
        return dataclasses.replace(found, entries=tuple(
            dataclasses.replace(e, ino=e.ino | 1 << 63) if e.ino is not None else e
            for e in found.entries))

    monkeypatch.setattr(index, "_list", wide)
    transcript(roots["claude"], SESSION_A).write()
    first = run(readings)
    assert first.read == 1 and not first.unreadable
    again = run(readings)
    assert (again.read, again.reused) == (0, 1)


def test_a_record_that_comes_twice_leaves_the_index_as_one_copy_would(readings, roots):
    t = ClaudeTranscript(roots["claude"], session_id=SESSION_A)
    t.user("go")
    request = t.request(usage_block=usage(output=7))
    request.thinking("hmm")
    t.flush(terminated=True)
    run(readings)                         # the request so far: one line of it
    request.text("done")                  # the same request, a later line of it
    t.user("next")
    t.assistant("ok", usage=usage(output=9))
    t.flush()
    run(readings)
    incremental = requests()

    run(readings, rebuild=True)
    assert requests() == incremental
    assert len({r["key"] for r in incremental}) == len(incremental) == 2


def test_grok_replaces_a_repeated_prompt_and_adds_a_distinct_prompt(readings):
    session = GrokSession(sessions.root("grok"))
    session.turn_end("p1", usage=grok_usage(output=11))
    session.turn_end("p1", usage=grok_usage(output=22))
    session.turn_end("p2", usage=grok_usage(output=33))
    path = session.write()

    run(readings)

    assert sorted(row["output"] for row in requests(path)) == [22, 33]


def test_a_rewritten_file_drops_its_old_rows_first(readings, roots):
    t = transcript(roots["claude"], SESSION_A)
    t.write()
    run(readings)
    t.lines = t.lines[:2]                 # the session rewritten shorter
    t.write()
    run(readings)
    assert [r["output"] for r in won()] == [11]


def test_a_deleted_live_file_loses_its_row_and_its_keys_go_to_the_other_copy(readings,
                                                                             roots):
    one = transcript(roots["claude"], SESSION_A)
    one.write()
    two = transcript(roots["claude"], SESSION_B, project="-work-other")
    two.lines = list(one.lines)           # a copy holding the same requests
    two.write()
    run(readings)
    assert len(won()) == 2 and len(requests()) == 4
    first = rows("SELECT f.path FROM requests r JOIN files f ON f.id = r.file_id "
                 "WHERE r.won = 1")[0]["path"]
    os.remove(first)
    result = run(readings)
    assert result.deleted == 1
    assert len(won()) == 2 and {r["path"] for r in requests()} != {first}


# --- the zero-entry guard and held rows -------------------------------------------------

def test_a_live_lane_that_lists_clean_and_empty_keeps_its_rows_held(readings, roots):
    t = transcript(roots["claude"], SESSION_A)
    t.write()
    run(readings)
    shutil.move(roots["claude"], roots["claude"].with_name("projects.away"))
    roots["claude"].mkdir()                       # remounted empty

    result = run(readings)

    [row] = files("claude")
    assert "listed no sources" in row["held"]
    assert result.lanes["claude"]["state"] == "held" and result.held == 1
    assert sorted(r["output"] for r in won()) == [11, 22]


def test_a_lane_whose_root_is_gone_keeps_its_rows_held_and_they_clear_when_it_returns(
        readings, roots):
    t = transcript(roots["claude"], SESSION_A)
    t.write()
    run(readings)
    away = roots["claude"].with_name("projects.away")
    shutil.move(roots["claude"], away)

    result = run(readings)
    [row] = files("claude")
    assert "could not be listed" in row["held"]
    assert result.lanes["claude"]["state"] == "offline"
    assert len(won()) == 2

    shutil.move(away, roots["claude"])            # back, every file as it was
    result = run(readings)
    assert (result.read, result.reused) == (0, 1)
    [row] = files("claude")
    assert row["held"] is None


def test_an_archive_lane_that_lists_empty_or_goes_offline_keeps_its_rows(readings,
                                                                         tmp_path):
    archive = tmp_path / "old-machine"
    transcript(archive / "projects", SESSION_A).write()
    write_config(f'[[claude.archive_roots]]\npath = {toml_string(archive)}\nid = "old"\n')
    result = run(readings)
    [row] = files("archive:old")
    assert row["rank"] == index.ARCHIVE_RANK and row["held"] is None and result.read == 1

    shutil.move(archive / "projects", tmp_path / "away")
    (archive / "projects").mkdir()
    run(readings)
    [row] = files("archive:old")
    assert "listed no sources" in row["held"]

    shutil.rmtree(archive)
    result = run(readings)
    [row] = files("archive:old")
    assert "could not be listed" in row["held"]
    assert result.lanes["archive:old"]["state"] == "offline"
    assert sorted(r["output"] for r in won()) == [11, 22]


@pytest.mark.skipif(os.name != "posix" or os.geteuid() == 0,
                    reason="POSIX directory modes; root reads every directory")
def test_a_source_under_an_unreadable_dir_keeps_its_row(readings, roots):
    t = transcript(roots["claude"], SESSION_A)
    t.write()
    transcript(roots["claude"], SESSION_B, project="-work-other").write()
    run(readings)
    os.chmod(t.path.parent, 0)
    try:
        result = run(readings)
    finally:
        os.chmod(t.path.parent, 0o755)
    held = {row["session_id"]: row["held"] for row in files("claude")}
    assert held[SESSION_B] is None
    assert "under an unreadable directory" in held[SESSION_A]
    assert result.unreadable and len(won()) == 2

    result = run(readings)                        # readable again, unchanged
    assert {row["held"] for row in files("claude")} == {None}


@pytest.mark.skipif(os.name != "posix" or os.geteuid() == 0,
                    reason="POSIX file modes; root reads every file")
def test_a_source_that_cannot_be_read_keeps_its_rows_and_its_cursor(readings, roots):
    t = transcript(roots["claude"], SESSION_A)
    t.write()
    run(readings)
    [before] = files("claude")
    t.user("more")
    t.assistant("three", usage=usage(output=33))
    t.flush()
    os.chmod(t.path, 0)
    try:
        run(readings)
    finally:
        os.chmod(t.path, 0o644)
    [row] = files("claude")
    assert row["held"].startswith("unreadable:") and row["cursor"] == before["cursor"]
    assert sorted(r["output"] for r in won()) == [11, 22]

    run(readings)
    [row] = files("claude")
    assert row["held"] is None
    assert sorted(r["output"] for r in won()) == [11, 22, 33]


def test_a_rollout_replaced_by_a_compressed_copy_keeps_its_row(readings, roots):
    r = CodexRollout(roots["codex"], thread_id=THREAD_A)
    r.turn()
    r.request(token_usage(output=40))
    path = r.write()
    run(readings)
    os.rename(path, str(path) + ".zst")

    result = run(readings)

    [row] = files("codex")
    assert row["path"] == stored(path) and "which sessions cannot read" in row["held"]
    assert result.lanes["codex"]["compressed"] == 1
    assert [r["output"] for r in won()] == [40]


# --- archive lanes ----------------------------------------------------------------------

def test_an_archive_copy_of_a_live_session_is_not_read_and_its_row_goes(readings, roots,
                                                                        tmp_path):
    archive = tmp_path / "old-machine"
    transcript(archive / "projects", SESSION_A).write()
    transcript(archive / "projects", SESSION_B).write()
    write_config(f'[[claude.archive_roots]]\npath = {toml_string(archive)}\nid = "old"\n')
    run(readings)
    assert len(files("archive:old")) == 2

    transcript(roots["claude"], SESSION_A).write()
    result = run(readings)
    assert [row["session_id"] for row in files("archive:old")] == [SESSION_B]
    assert result.deleted == 1


def test_the_pass_that_sees_a_live_transcript_gone_reads_its_archive_copy(readings, roots,
                                                                         tmp_path):
    archive = tmp_path / "old-machine"
    transcript(archive / "projects", SESSION_A).write()
    live = transcript(roots["claude"], SESSION_A).write()
    other = ClaudeTranscript(roots["claude"], session_id=SESSION_B)
    other.user("go")
    other.assistant("b", usage=usage(output=33), request_id="req_b", message_id="msg_b")
    other.write()
    write_config(f'[[claude.archive_roots]]\npath = {toml_string(archive)}\nid = "old"\n')
    run(readings)
    assert files("archive:old") == []

    os.unlink(live)
    run(readings)
    [row] = files("archive:old")
    assert row["session_id"] == SESSION_A
    assert {r["lane"] for r in requests() if r["won"]} == {"claude", "archive:old"}
    assert sorted(r["output"] for r in won()) == [11, 22, 33]


def test_a_live_row_held_on_an_empty_listing_still_keeps_its_archive_copy_unread(
        readings, roots, tmp_path):
    archive = tmp_path / "old-machine"
    transcript(archive / "projects", SESSION_A).write()
    live = transcript(roots["claude"], SESSION_A).write()
    write_config(f'[[claude.archive_roots]]\npath = {toml_string(archive)}\nid = "old"\n')
    run(readings)
    os.unlink(live)
    result = run(readings)
    assert result.lanes["claude"]["state"] == "held"
    assert files("archive:old") == []
    assert {r["lane"] for r in requests() if r["won"]} == {"claude"}


def test_archive_ranks_follow_the_config_and_a_reorder_moves_the_claim(readings,
                                                                       tmp_path):
    one, two = tmp_path / "one", tmp_path / "two"
    for archive in (one, two):
        transcript(archive / "projects", SESSION_A).write()
    write_config(f'[[claude.archive_roots]]\npath = {toml_string(one)}\nid = "one"\n'
                 f'[[claude.archive_roots]]\npath = {toml_string(two)}\nid = "two"\n')
    run(readings)
    assert {r["lane"] for r in requests() if r["won"]} == {"archive:one"}

    write_config(f'[[claude.archive_roots]]\npath = {toml_string(two)}\nid = "two"\n'
                 f'[[claude.archive_roots]]\npath = {toml_string(one)}\nid = "one"\n')
    result = run(readings)
    assert result.read == 0 and result.reused == 2
    assert {row["lane"]: row["rank"] for row in files()} == {
        "archive:two": index.ARCHIVE_RANK, "archive:one": index.ARCHIVE_RANK + 1}
    assert {r["lane"] for r in requests() if r["won"]} == {"archive:two"}


def test_an_archive_lane_whose_id_left_the_config_is_dropped(readings, tmp_path):
    archive = tmp_path / "old-machine"
    transcript(archive / "projects", SESSION_A).write()
    write_config(f'[[claude.archive_roots]]\npath = {toml_string(archive)}\nid = "old"\n')
    run(readings)
    write_config("")
    result = run(readings)
    assert result.dropped_lanes == ["archive:old"] and files() == []


def test_an_archive_id_pointed_at_a_new_path_drops_the_old_paths_rows(readings, tmp_path):
    old, new = tmp_path / "old-machine", tmp_path / "new-machine"
    transcript(old / "projects", SESSION_A).write()
    transcript(new / "projects", SESSION_B).write()
    write_config(f'[[claude.archive_roots]]\npath = {toml_string(old)}\nid = "old"\n')
    run(readings)
    write_config(f'[[claude.archive_roots]]\npath = {toml_string(new)}\nid = "old"\n')
    result = run(readings)
    assert [row["session_id"] for row in files("archive:old")] == [SESSION_B]
    assert result.deleted == 1 and result.lanes["archive:old"]["other_root"] == 0


# --- the antigravity lane ---------------------------------------------------------------

def antigravity_conversation(root, name, children=(), *, step=1, entries=((100, 11),)):
    session_dir = root / "brain" / name / ".system_generated"
    path = session_dir / "logs" / "transcript.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [{"type": "USER_INPUT", "created_at": "2026-12-01T01:02:03Z",
              "step_index": 0, "content": "go"}]
    for offset, (fresh, output) in enumerate(entries):
        lines.append({"type": "PLANNER_RESPONSE", "created_at": "2026-12-01T01:02:04Z",
                      "step_index": step + offset, "model": "model-a",
                      "input_tokens": fresh, "output_tokens": output,
                      "status": "DONE", "source": "MODEL"})
    path.write_text("".join(json.dumps(line) + "\n" for line in lines),
                    encoding="utf-8")
    for child in children:
        tracking = session_dir / "subagents" / f"{child}.json"
        tracking.parent.mkdir(parents=True, exist_ok=True)
        tracking.write_text("", encoding="utf-8")
    return path


def antigravity_request(path, *, step, fresh, output):
    line = {"type": "PLANNER_RESPONSE", "created_at": "2026-12-01T01:03:04Z",
            "step_index": step, "model": "model-a", "input_tokens": fresh,
            "output_tokens": output, "status": "DONE", "source": "MODEL"}
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(line) + "\n")


def index_totals():
    [total] = rows("SELECT COUNT(*) AS requests, COALESCE(SUM(input), 0) AS input, "
                   "COALESCE(SUM(output), 0) AS output FROM requests WHERE won = 1")
    return (total["requests"], total["input"], total["output"])


def test_an_antigravity_child_is_filed_under_its_parent_from_the_listing(readings):
    root = Path(sessions.root("antigravity"))
    antigravity_conversation(root, "parent", ("child",), step=1, entries=((100, 11),))
    antigravity_conversation(root, "child", step=11, entries=((200, 22),))

    result = run(readings, lanes=["antigravity"])

    assert result.read == 2
    by_session = {row["session_id"]: row for row in files("antigravity")}
    assert by_session["parent"]["kind"] == "main"
    assert by_session["parent"]["parent_session"] is None
    child = by_session["child"]
    assert child["kind"] == "subagent" and child["agent_id"] == "child"
    assert child["parent_session"] == "parent"
    assert index_totals() == (2, 300, 33)


def test_a_listing_entry_without_a_parent_id_behaves_as_before():
    class OldEntry:
        pass

    assert index._listed_parent(OldEntry()) is None


def test_an_old_antigravity_child_row_takes_the_new_kind_without_a_reread(readings):
    root = Path(sessions.root("antigravity"))
    antigravity_conversation(root, "parent", ("done", "grows"), step=1,
                             entries=((100, 11),))
    antigravity_conversation(root, "done", step=11, entries=((200, 22),))
    grows_path = antigravity_conversation(root, "grows", step=21, entries=((300, 33),))
    run(readings, lanes=["antigravity"])
    conn = store.connect()
    try:
        conn.execute("UPDATE files SET kind = 'main', agent_id = NULL, "
                     "parent_session = NULL WHERE session_id IN ('done', 'grows')")
        conn.commit()
    finally:
        conn.close()
    before = index_totals()
    assert before == (3, 600, 66)

    result = run(readings, lanes=["antigravity"])

    assert result.read == 0 and result.reused == 3
    by_session = {row["session_id"]: row for row in files("antigravity")}
    for name in ("done", "grows"):
        assert by_session[name]["kind"] == "subagent"
        assert by_session[name]["agent_id"] == name
        assert by_session[name]["parent_session"] == "parent"
    assert index_totals() == before

    antigravity_request(grows_path, step=22, fresh=400, output=44)
    antigravity_conversation(root, "new", step=31, entries=((500, 55),))
    tracking = (root / "brain" / "parent" / ".system_generated" / "subagents"
                / "new.json")
    tracking.write_text("", encoding="utf-8")
    result = run(readings, lanes=["antigravity"])

    by_session = {row["session_id"]: row for row in files("antigravity")}
    for name in ("done", "grows", "new"):
        assert by_session[name]["kind"] == "subagent"
        assert by_session[name]["agent_id"] == name
        assert by_session[name]["parent_session"] == "parent"
    assert index_totals() == (5, 1500, 165)


def test_two_antigravity_conversations_at_one_step_and_line_both_count(readings):
    root = Path(sessions.root("antigravity"))
    antigravity_conversation(root, "one", step=3, entries=((100, 11),))
    antigravity_conversation(root, "two", step=3, entries=((200, 22),))

    run(readings, lanes=["antigravity"])

    assert index_totals() == (2, 300, 33)


def test_one_antigravity_conversation_in_two_lanes_counts_once(readings, tmp_path):
    root = Path(sessions.root("antigravity"))
    antigravity_conversation(root, "same", step=3, entries=((100, 11),))
    run(readings, lanes=["antigravity"])
    other = tmp_path / "other-home"
    antigravity_conversation(other, "same", step=3, entries=((100, 11),))
    write_config('[[usage_account]]\nid = "antigravity"\nname = "Antigravity"\n'
                 'harness = "antigravity"\n'
                 f'home = {toml_string(other)}\n')

    run(readings, lanes=["account:antigravity"])

    assert index_totals() == (1, 100, 11)
    assert {row["lane"] for row in files()} == {"antigravity", "account:antigravity"}


def antigravity_without_step(root, name, *, fresh, output):
    """One conversation whose planner response names no step, so its request id uses
    the line and the stored row's `turn_id` is NULL."""
    path = root / "brain" / name / ".system_generated" / "logs" / "transcript.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [{"type": "USER_INPUT", "created_at": "2026-12-01T01:02:03Z", "content": "go"},
             {"type": "PLANNER_RESPONSE", "created_at": "2026-12-01T01:02:04Z",
              "model": "model-a", "input_tokens": fresh, "output_tokens": output,
              "status": "DONE", "source": "MODEL"}]
    path.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
    return path


def antigravity_responses(root, name, responses):
    """One conversation whose planner responses are `responses`.

    Each response has `input_tokens` and `output_tokens`. `step_index`, when the
    response has one, is written as given, null and a boolean included. A response
    with no `step_index` names none.
    """
    path = root / "brain" / name / ".system_generated" / "logs" / "transcript.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [{"type": "USER_INPUT", "created_at": "2026-12-01T01:02:03Z", "content": "go"}]
    for response in responses:
        entry = {"type": "PLANNER_RESPONSE", "created_at": "2026-12-01T01:02:04Z",
                 "model": "model-a", "input_tokens": response["input_tokens"],
                 "output_tokens": response["output_tokens"], "status": "DONE",
                 "source": "MODEL"}
        if "step_index" in response:
            entry["step_index"] = response["step_index"]
        lines.append(entry)
    path.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
    return path


def old_antigravity_key(turn_id, seq):
    """The key a version 6 index stored: the request id alone, with no conversation."""
    step = turn_id if turn_id is not None else seq
    return keys.digest(f"antigravity:planner:{step}:{seq}")


def rewind_antigravity_keys_to_version_6():
    """Put the indexed Antigravity rows back on version 6's keys and version."""
    import moxi.store as core_store

    conn = store.connect()
    try:
        found = list(conn.execute(
            "SELECT r.file_id, r.key, r.seq, r.turn_id FROM requests r "
            "JOIN files f ON f.id = r.file_id WHERE f.harness = 'antigravity'"))
        touched = set()
        with core_store.transaction(conn):
            for file_id, key, seq, turn_id in found:
                old = old_antigravity_key(turn_id, seq)
                touched.add(key)
                touched.add(old)
                if old != key:
                    conn.execute("UPDATE requests SET key = ? WHERE file_id = ? AND key = ?",
                                 (old, file_id, key))
            store.claim(conn, touched)
        conn.execute("UPDATE meta SET value = '6' WHERE key = 'index_version'")
        conn.execute("PRAGMA user_version = 6")
        conn.commit()
    finally:
        conn.close()


def request_snapshot(harness):
    return rows(
        "SELECT f.lane, f.path, r.key, r.seq, r.turn_id, r.input, r.output, r.won "
        "FROM requests r JOIN files f ON f.id = r.file_id "
        "WHERE f.harness = ? ORDER BY f.lane, f.path, r.seq, r.key", harness)


def counted(harness):
    [row] = rows("SELECT count(*) AS n, COALESCE(sum(r.input), 0) AS input, "
                 "COALESCE(sum(r.output), 0) AS output FROM requests r "
                 "JOIN files f ON f.id = r.file_id WHERE r.won = 1 AND f.harness = ?",
                 harness)
    return (row["n"], row["input"], row["output"])


def test_the_rekey_step_counts_stored_antigravity_rows(readings, tmp_path, monkeypatch):
    root = Path(sessions.root("antigravity"))
    antigravity_conversation(root, "shared", step=3, entries=((100, 11),))
    antigravity_conversation(root, "other", step=3, entries=((200, 22),))
    antigravity_without_step(root, "plain", fresh=50, output=7)
    run(readings, lanes=["antigravity"])
    other = tmp_path / "other-home"
    antigravity_conversation(other, "shared", step=3, entries=((100, 11),))
    write_config('[[usage_account]]\nid = "antigravity"\nname = "Antigravity"\n'
                 'harness = "antigravity"\n'
                 f'home = {toml_string(other)}\n')
    run(readings, lanes=["account:antigravity"])
    rewind_antigravity_keys_to_version_6()
    assert counted("antigravity")[0] == 2
    conn = store.connect()
    try:
        conn.execute("UPDATE files SET held = ? WHERE lane = ?",
                     ("kept", "account:antigravity"))
        conn.commit()
    finally:
        conn.close()
    write_config("")
    calls = []
    real = sessions.records_since

    def spy(source, cursor, **kw):
        calls.append((source, cursor))
        return real(source, cursor, **kw)

    monkeypatch.setattr(sessions, "records_since", spy)
    result = run(readings, lanes=["antigravity"])

    assert result.migrated == (6, store.INDEX_VERSION) and result.read == 0
    assert calls == []
    assert counted("antigravity") == (3, 350, 40)
    shared = rows("SELECT r.key, r.won, f.lane, f.held FROM requests r "
                  "JOIN files f ON f.id = r.file_id WHERE f.session_id = 'shared' "
                  "ORDER BY f.lane")
    assert [row["lane"] for row in shared] == ["account:antigravity", "antigravity"]
    assert shared[0]["key"] == shared[1]["key"] and shared[0]["held"] == "kept"
    assert sum(row["won"] for row in shared) == 1
    [plain] = [row for row in files("antigravity") if row["session_id"] == "plain"]
    [plain_request] = rows(
        "SELECT r.key, r.seq, r.turn_id FROM requests r JOIN files f ON f.id = r.file_id "
        "WHERE f.path = ?", plain["path"])
    assert plain_request["turn_id"] is None
    assert plain_request["key"] == keys.request_key(
        "antigravity", f"planner:{plain_request['seq']}:{plain_request['seq']}",
        lane="antigravity", path=plain["path"], session="plain")
    total = index_totals()
    calls.clear()
    again = run(readings, lanes=["antigravity"])
    assert again.read == 0 and again.migrated is None and calls == []
    assert index_totals() == total


def test_the_rekey_step_gives_the_keys_a_read_gives(readings):
    root = Path(sessions.root("antigravity"))
    antigravity_conversation(root, "one", step=4, entries=((10, 1), (20, 2)))
    antigravity_conversation(root, "two", step=4, entries=((30, 3),))
    run(readings, lanes=["antigravity"])
    rewind_antigravity_keys_to_version_6()

    result = run(readings, lanes=["antigravity"])

    assert result.migrated == (6, store.INDEX_VERSION) and result.read == 0
    before = request_snapshot("antigravity")
    rebuilt = run(readings, lanes=["antigravity"], rebuild=True)
    assert rebuilt.read == 2
    assert request_snapshot("antigravity") == before


def test_the_rekey_step_keeps_a_null_or_boolean_step(readings, tmp_path):
    """A null or boolean step is not stored in `turn_id`, but sessions' id spells it
    `None`, `False` or `True`. The step keeps that spelling, so a second copy of the
    conversation read afterwards shares the row's key."""
    responses = (
        {"step_index": None, "input_tokens": 10, "output_tokens": 1},
        {"step_index": True, "input_tokens": 20, "output_tokens": 2},
        {"step_index": False, "input_tokens": 30, "output_tokens": 3},
        {"input_tokens": 40, "output_tokens": 4},
        {"step_index": 8, "input_tokens": 50, "output_tokens": 5},
    )
    root = Path(sessions.root("antigravity"))
    antigravity_responses(root, "odd", responses)
    run(readings, lanes=["antigravity"])

    stored_rows = rows(
        "SELECT r.file_id, r.key, r.seq, r.turn_id, r.input, f.lane, f.path, "
        "f.session_id FROM requests r JOIN files f ON f.id = r.file_id "
        "WHERE f.session_id = ? ORDER BY r.seq", "odd")
    assert [row["input"] for row in stored_rows] == [10, 20, 30, 40, 50]
    assert [row["turn_id"] for row in stored_rows] == [None, None, None, None, "8"]
    by_input = {response["input_tokens"]: response for response in responses}
    fresh = {}
    request_ids = {}
    for row in stored_rows:
        step = by_input[row["input"]].get("step_index", row["seq"])
        request_id = f"planner:{step}:{row['seq']}"
        request_ids[row["input"]] = request_id
        fresh[row["input"]] = keys.request_key(
            "antigravity", request_id, lane=row["lane"], path=row["path"],
            session=row["session_id"])
        assert row["key"] == fresh[row["input"]]

    import moxi.store as core_store

    conn = store.connect()
    try:
        touched = set()
        with core_store.transaction(conn):
            for row in stored_rows:
                old = keys.digest(f"antigravity:{request_ids[row['input']]}")
                touched.add(row["key"])
                touched.add(old)
                conn.execute("UPDATE requests SET key = ? WHERE file_id = ? AND key = ?",
                             (old, row["file_id"], row["key"]))
            store.claim(conn, touched)
        conn.execute("UPDATE meta SET value = '6' WHERE key = 'index_version'")
        conn.execute("PRAGMA user_version = 6")
        conn.commit()
    finally:
        conn.close()

    result = run(readings, lanes=["antigravity"])

    assert result.migrated == (6, store.INDEX_VERSION) and result.read == 0
    moved = rows(
        "SELECT r.key, r.turn_id, r.input FROM requests r JOIN files f ON f.id = r.file_id "
        "WHERE f.session_id = ? ORDER BY r.seq", "odd")
    assert [row["turn_id"] for row in moved] == [None, None, None, None, "8"]
    assert [row["key"] for row in moved] == [fresh[row["input"]] for row in moved]
    assert counted("antigravity") == (5, 150, 15)

    other = tmp_path / "other-home"
    antigravity_responses(other, "odd", responses)
    write_config('[[usage_account]]\nid = "antigravity"\nname = "Antigravity"\n'
                 'harness = "antigravity"\n'
                 f'home = {toml_string(other)}\n')
    run(readings, lanes=["account:antigravity"])

    assert counted("antigravity") == (5, 150, 15)
    copies = rows(
        "SELECT r.key, r.won FROM requests r JOIN files f ON f.id = r.file_id "
        "WHERE f.session_id = ?", "odd")
    assert len(copies) == 10
    won_by_key = {}
    for row in copies:
        won_by_key[row["key"]] = won_by_key.get(row["key"], 0) + row["won"]
    assert len(won_by_key) == 5
    assert set(won_by_key.values()) == {1}


def test_the_rekey_step_leaves_other_harnesses_alone(readings, roots):
    transcript(roots["claude"], SESSION_A).write()
    rollout(roots["codex"], THREAD_A)
    antigravity_conversation(Path(sessions.root("antigravity")), "one", step=1,
                             entries=((9, 1),))
    run(readings)
    rewind_antigravity_keys_to_version_6()
    before = {name: request_snapshot(name) for name in ("claude", "codex")}
    agy_before = request_snapshot("antigravity")

    result = run(readings, lanes=["antigravity"])

    assert result.migrated == (6, store.INDEX_VERSION)
    assert request_snapshot("claude") == before["claude"]
    assert request_snapshot("codex") == before["codex"]
    assert request_snapshot("antigravity") != agy_before


# --- the codex lane ---------------------------------------------------------------------

def rollout(root, thread, *, output=40, **kw):
    r = CodexRollout(root, thread_id=thread, **kw)
    r.turn()
    r.user("go")
    r.request(token_usage(output=output), response_id=f"resp_{thread[-4:]}")
    r.turn_end()
    r.write()
    return r


def test_a_rollout_is_indexed_with_its_origin_and_its_limits_go_to_the_readings(
        readings, roots):
    rollout(roots["codex"], THREAD_A)
    result = run(readings)
    [row] = files("codex")
    assert row["rank"] == 1 and row["origin"] == "exec" and row["originator"] == "codex_exec"
    assert row["excluded"] is None and row["session_id"] == THREAD_A
    assert [r["output"] for r in won()] == [40]
    assert readings.added and {r.kind for r in readings.added} == {"limits"}
    assert result.readings_added == len(readings.added)
    assert result.lanes["codex"]["imports_reason"] == "imports file not found"


def test_an_imported_rollout_is_skipped_and_a_mark_that_flips_later_moves_its_claim(
        readings, roots):
    rollout(roots["codex"], THREAD_A, output=40)
    rollout(roots["codex"], THREAD_B, output=50, start=1793358000.0)
    run(readings)
    assert sorted(r["output"] for r in won()) == [40, 50]

    write_imports(roots["codex"], [THREAD_B])          # listed after it was counted
    result = run(readings)
    assert result.read == 0
    row = {r["session_id"]: r for r in files("codex")}[THREAD_B]
    assert row["excluded"] == "imported" and row["cursor"] is None
    assert requests(row["path"]) == []
    assert [r["output"] for r in won()] == [40]
    assert result.lanes["codex"]["imported"] == 1

    write_imports(roots["codex"], [])                  # and no longer listed
    result = run(readings)
    assert result.read == 1
    assert {r["session_id"]: r["excluded"] for r in files("codex")} == {
        THREAD_A: None, THREAD_B: None}
    assert sorted(r["output"] for r in won()) == [40, 50]


def test_a_rollout_with_an_imported_turn_id_is_skipped(readings, roots):
    r = CodexRollout(roots["codex"], thread_id=THREAD_A, imported=True)
    r.turn()
    r.request(token_usage(output=40))
    r.write()
    run(readings)
    [row] = files("codex")
    assert row["excluded"] == "imported" and won() == []
    assert row["originator"] == "Codex Desktop"


def test_the_desktop_originator_alone_counts_the_rollout_and_is_kept_for_the_doctor(
        readings, roots):
    rollout(roots["codex"], THREAD_A, originator="Codex Desktop")
    write_imports(roots["codex"], [])
    result = run(readings)
    [row] = files("codex")
    assert row["excluded"] is None and row["originator"] == "Codex Desktop"
    assert [r["output"] for r in won()] == [40]
    assert result.lanes["codex"]["originator_only"] == 1
    assert result.lanes["codex"]["imports_reason"] is None


def test_an_unreadable_imports_file_counts_the_rollout_and_says_why(readings, roots):
    rollout(roots["codex"], THREAD_A)
    write_imports(roots["codex"], text="not json")
    result = run(readings)
    assert [r["output"] for r in won()] == [40]
    assert result.lanes["codex"]["imports_reason"].startswith("imports file unreadable")
    stored = index.json.loads(rows("SELECT value FROM meta WHERE key = 'lanes'")[0]["value"])
    assert stored["codex"]["imports_reason"].startswith("imports file unreadable")


# --- the opencode lane ------------------------------------------------------------------

def opencode(roots):
    return OpenCodeDb(roots["opencode"].parent, name=roots["opencode"].name)


def test_opencode_requests_are_filed_under_one_row_per_session(readings, roots):
    db = opencode(roots)
    parent = db.session(title="fix it", work_dir="/work/project")
    parent.user("go")
    reply = parent.assistant()
    reply.step(input_tokens=900, output=40, cache_read=100)
    reply.complete()
    child = parent.child(title="look", work_dir="/work/project")
    child.user("look")
    answer = child.assistant()
    answer.step(input_tokens=100, output=7)
    answer.complete()
    db.write()

    run(readings)

    by_part = {row["part"]: row for row in files("opencode")}
    assert set(by_part) == {parent.id, child.id}
    assert by_part[parent.id]["kind"] == "main" and by_part[parent.id]["title"] == "fix it"
    assert by_part[child.id]["kind"] == "subagent"
    assert by_part[child.id]["parent_session"] == parent.id
    assert {row["path"] for row in by_part.values()} == {stored(roots["opencode"])}
    assert {row["cursor"] for row in by_part.values()} == {None}
    cursor = rows("SELECT value FROM meta WHERE key LIKE 'cursor:opencode:%'")
    assert len(cursor) == 1
    assert sorted(r["output"] for r in won()) == [7, 40]

    again = run(readings)
    assert again.read == 0 and sorted(r["output"] for r in won()) == [7, 40]


def test_opencode_messages_deleted_since_the_last_read_leave_the_index(readings, roots):
    db = opencode(roots)
    session = db.session()
    session.user("go")
    first = session.assistant()
    first.step(output=40)
    first.complete()
    session.user("more")
    second = session.assistant()
    second.step(output=50)
    second.complete()
    db.write()
    run(readings)
    assert sorted(r["output"] for r in won()) == [40, 50]

    db.delete(second.id)                              # a revert
    db.write()
    run(readings)
    assert [r["output"] for r in won()] == [40]

    db.delete_session(session.id)
    other = db.session()
    other.user("hi")
    db.write()
    result = run(readings)
    assert [row["part"] for row in files("opencode")] == [other.id]
    assert won() == [] and result.deleted == 1


def test_an_opencode_database_with_no_sessions_left_keeps_its_rows_held(readings, roots):
    db = opencode(roots)
    session = db.session()
    session.user("go")
    reply = session.assistant()
    reply.step(output=40)
    reply.complete()
    db.write()
    run(readings)
    db.delete_session(session.id)
    db.write()
    result = run(readings)
    [row] = files("opencode")
    assert "listed no sessions" in row["held"] and result.lanes["opencode"]["state"] == "held"
    assert [r["output"] for r in won()] == [40]


# --- project keys -----------------------------------------------------------------------

def test_a_key_recorded_while_a_worktree_exists_survives_its_removal_and_a_rebuild(
        readings, roots, tmp_path):
    worktree = tmp_path / "wt" / "build-1"
    (worktree / "src").mkdir(parents=True)
    projects = Projects({str(worktree): "moxi"})
    transcript(roots["claude"], SESSION_A, cwd=str(worktree / "src")).write()
    result = run(readings, projects=projects)
    assert result.projects_recorded == 1
    assert [row["project"] for row in files("claude")] == ["moxi"]

    shutil.rmtree(worktree)
    run(readings, projects=projects)
    run(readings, projects=projects, rebuild=True)
    assert [row["project"] for row in files("claude")] == ["moxi"]
    assert projects.asked == [str(worktree / "src")]


def test_a_cwd_that_no_longer_exists_is_never_looked_up_and_stays_without_a_key(
        readings, roots, tmp_path):
    projects = Projects({str(tmp_path / "gone"): "moxi"})
    transcript(roots["claude"], SESSION_A, cwd=str(tmp_path / "gone" / "src")).write()
    run(readings, projects=projects)
    assert [row["project"] for row in files("claude")] == [None]
    assert projects.asked == []


def test_a_session_whose_worktree_went_takes_its_key_from_the_sessions_start(
        readings, roots, tmp_path):
    worktree = tmp_path / "wt"
    worktree.mkdir()
    projects = Projects({str(worktree): "moxi"})
    t = transcript(roots["claude"], SESSION_A, cwd=str(worktree))
    t.write()
    run(readings, projects=projects)

    shutil.rmtree(worktree)
    agent = t.subagent("a01")                       # written after the worktree went
    agent.user("look")
    agent.assistant("found", usage=usage(output=5), request_id="req_agent_1")
    t.write()
    transcript(roots["claude"], SESSION_B, project="-work-other",
               cwd=str(worktree)).write()           # another session, same dead path
    result = run(readings, projects=projects)

    keys = {(row["session_id"], row["kind"]): row["project"] for row in files("claude")}
    assert keys == {(SESSION_A, "main"): "moxi", (SESSION_A, "subagent"): "moxi",
                    (SESSION_B, "main"): None}
    assert result.projects_recorded == 1 and projects.asked == [str(worktree)]


def test_without_projects_no_key_is_recorded(readings, roots, tmp_path, monkeypatch):
    import moxi.modules

    monkeypatch.setattr(moxi.modules, "available", lambda name: False)
    transcript(roots["claude"], SESSION_A, cwd=str(tmp_path)).write()
    result = index.pass_(readings=readings, now=NOW, workers=1)
    assert result.projects_recorded == 0
    assert [row["project"] for row in files("claude")] == [None]


def test_a_lookup_that_fails_leaves_the_row_for_a_later_pass(readings, roots, tmp_path):
    class Busy(Projects):
        def for_path(self, path):
            self.asked.append(path)
            raise self.Unreadable("locked")

    busy = Busy({})
    transcript(roots["claude"], SESSION_A, cwd=str(tmp_path)).write()
    run(readings, projects=busy)
    assert [row["project"] for row in files("claude")] == [None]
    projects = Projects({str(tmp_path): "moxi"})
    run(readings, projects=projects)
    assert [row["project"] for row in files("claude")] == ["moxi"]


# --- the lock ---------------------------------------------------------------------------

HOLD = textwrap.dedent("""
    import sys
    import moxi.files
    with moxi.files.lock(sys.argv[1]):
        print("held", flush=True)
        sys.stdin.readline()
""")


@pytest.fixture
def held_lock():
    """Another process holding the index's lock until the test ends."""
    path = store.lock_path()
    proc = subprocess.Popen([sys.executable, "-c", HOLD, str(path)], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, text=True)
    try:
        assert proc.stdout.readline().strip() == "held"
        yield proc
    finally:
        proc.stdin.close()
        proc.wait(timeout=30)


def test_a_held_lock_makes_no_wait_exit_75(readings, roots, held_lock, capsys):
    assert cli.main(["index", "--no-wait"]) == 75
    assert "another pass holds the index" in capsys.readouterr().err
    with pytest.raises(moxi.files.LockTimeout):
        index.pass_(readings=readings, wait=0, projects=None)


def test_the_wait_for_the_lock_runs_on_the_injected_clock(readings, held_lock):
    ticks = []
    clock = iter(range(1000)).__next__

    def sleep(seconds):
        ticks.append(seconds)

    with pytest.raises(moxi.files.LockTimeout):
        index.pass_(readings=readings, wait=5, clock=lambda: float(clock()), sleep=sleep,
                    projects=None)
    assert len(ticks) == 4 and set(ticks) == {index.POLL}     # the fifth look is at 5


CONCURRENT = textwrap.dedent("""
    from moxi_usage import cli
    raise SystemExit(cli.main(["index", "--no-wait", "--json"]))
""")


def test_two_passes_at_once_never_both_write_and_leave_the_index_whole(readings, roots,
                                                                       tmp_path):
    for n in range(12):
        session = f"0190b000-0000-7000-8000-0000000001{n:02d}"
        t = ClaudeTranscript(roots["claude"], session_id=session, project=f"-p{n}")
        for m in range(20):
            t.user("go")
            t.assistant("ok", usage=usage(output=m + 1), request_id=f"req_{n}_{m}")
        t.write()
    # Each child's output goes to a file: a pipe nobody reads fills (4 KiB on Windows) and
    # stops the child that writes past it.
    outs = [open(tmp_path / f"pass-{n}.out", "wb") for n in range(2)]
    try:
        procs = [subprocess.Popen([sys.executable, "-c", CONCURRENT], stdout=out,
                                  stderr=subprocess.STDOUT) for out in outs]
        codes = sorted(proc.wait(timeout=120) for proc in procs)
    finally:
        for out in outs:
            out.close()
    said = [(tmp_path / f"pass-{n}.out").read_text(errors="replace") for n in range(2)]
    assert codes in ([0, 0], [0, 75]), said
    conn = store.connect()
    try:
        assert store.check(conn) == []
        assert conn.execute("SELECT count(*) FROM requests WHERE won = 1").fetchone()[0] \
            == 240
    finally:
        conn.close()
    assert run(readings).read == 0                  # the index was whole: nothing left


# --- rebuilds, workers, cancellation ----------------------------------------------------

def corpus(roots, sessions_count=6):
    for n in range(sessions_count):
        session = f"0190b000-0000-7000-8000-0000000002{n:02d}"
        t = ClaudeTranscript(roots["claude"], session_id=session, project=f"-p{n}")
        for m in range(5):
            t.user("go")
            t.assistant("ok", usage=usage(output=10 * n + m), request_id=f"req_{n}_{m}")
        t.write()
    for n in range(3):
        thread = f"0190c000-0000-7000-8000-0000000003{n:02d}"
        rollout(roots["codex"], thread, output=500 + n)


def test_a_rebuild_in_worker_processes_gives_the_index_a_pass_gave(readings, roots):
    corpus(roots)
    run(readings)
    before = requests()
    result = run(readings, rebuild=True, workers=2)
    assert result.workers == 2 and result.read == 9
    assert requests() == before


def test_many_fresh_sources_are_read_in_workers(readings, roots, monkeypatch):
    corpus(roots)
    monkeypatch.setattr(index, "POOL_ABOVE", 2)
    result = run(readings, workers=2)
    assert result.workers == 2 and result.read == 9 and len(won()) == 33
    assert len(readings.added) >= 3


class PlainFlags:
    """`sys.flags` as a parent started without `-P` has them, the rest as they are."""

    def __init__(self, real, *, safe_path=False):
        self._real = real
        self.safe_path = safe_path

    def __getattr__(self, name):
        return getattr(self._real, name)


SAFE_PATH = "__import__('sys').flags.safe_path"


def test_the_pool_s_workers_start_with_safe_path_under_a_parent_without_it(monkeypatch):
    monkeypatch.delenv("PYTHONSAFEPATH", raising=False)
    monkeypatch.setattr(sys, "flags", PlainFlags(sys.flags))
    with index._spawn_pool(2) as pool:
        flags = [pool.submit(eval, SAFE_PATH) for _ in range(4)]
        assert [one.result() for one in flags] == [True] * 4
    assert "PYTHONSAFEPATH" not in os.environ


def test_the_pool_leaves_the_env_alone_under_a_parent_with_safe_path(monkeypatch):
    monkeypatch.delenv("PYTHONSAFEPATH", raising=False)
    monkeypatch.setattr(sys, "flags", PlainFlags(sys.flags, safe_path=True))
    with index._spawn_pool(2):
        assert "PYTHONSAFEPATH" not in os.environ


@pytest.mark.parametrize("before", [None, "", "1"])
@pytest.mark.parametrize("cut", [RuntimeError, KeyboardInterrupt])
def test_the_pool_puts_back_what_the_env_held_after_an_error(monkeypatch, before, cut):
    monkeypatch.setattr(sys, "flags", PlainFlags(sys.flags))
    if before is None:
        monkeypatch.delenv("PYTHONSAFEPATH", raising=False)
    else:
        monkeypatch.setenv("PYTHONSAFEPATH", before)
    with pytest.raises(cut), index._spawn_pool(2):
        assert os.environ["PYTHONSAFEPATH"] == "1"
        raise cut
    assert os.environ.get("PYTHONSAFEPATH") == before


def test_a_read_that_fails_in_the_pool_leaves_the_env_as_it_was(readings, roots, monkeypatch):
    corpus(roots)
    monkeypatch.delenv("PYTHONSAFEPATH", raising=False)
    monkeypatch.setattr(sys, "flags", PlainFlags(sys.flags))
    seen = []

    def write(*_args):
        seen.append(os.environ.get("PYTHONSAFEPATH"))
        raise RuntimeError("a made-up failure")

    monkeypatch.setattr(index, "_write_read", write)
    with pytest.raises(RuntimeError, match="made-up"):
        run(readings, rebuild=True, workers=2)
    assert seen == ["1"]
    assert "PYTHONSAFEPATH" not in os.environ


def test_a_cancelled_pass_keeps_what_it_read(readings, roots):
    corpus(roots)
    asked = []

    def cancel():
        asked.append(1)
        return len(asked) > 10        # the lanes, the reads, then two sources

    result = run(readings, cancel=cancel)
    assert result.cancelled and 0 < result.read < 9
    assert rows("SELECT value FROM meta WHERE key = 'last_pass'") == []
    assert run(readings).read == 9 - result.read


def test_a_readings_store_that_fails_does_not_stop_the_index(roots):
    class Broken(Readings):
        def add_codex(self, records, *, now, env=None, source_root=None,
                      usage_account_id=None):
            raise OSError("disk full")

    rollout(roots["codex"], THREAD_A)
    result = run(Broken())
    assert "disk full" in result.readings_error and len(won()) == 1


def test_a_harness_this_machine_does_not_have_is_absent_not_offline(readings, tmp_path):
    archive = tmp_path / "unplugged"
    write_config(f'[[claude.archive_roots]]\npath = {toml_string(archive)}\nid = "usb"\n')
    result = run(readings)
    assert {lane: state["state"] for lane, state in result.lanes.items()} == {
        "claude": "absent", "codex": "absent", "opencode": "absent",
        "muse": "absent", "grok": "absent", "antigravity": "absent", "pi": "absent",
        "copilot": "absent", "archive:usb": "offline"}


def test_an_unknown_lane_is_refused(readings):
    with pytest.raises(ValueError, match="no such lane"):
        index.pass_(readings=readings, lanes=["nowhere"], projects=None)


def test_one_lane_runs_alone(readings, roots):
    transcript(roots["claude"], SESSION_A).write()
    rollout(roots["codex"], THREAD_A)
    result = run(readings, lanes=["codex"])
    assert set(result.lanes) == {"codex"} and [r["lane"] for r in requests()] == ["codex"]


# --- the verb ---------------------------------------------------------------------------

def test_the_index_verb_runs_the_pass_and_checks_the_claims(roots, capsys):
    transcript(roots["claude"], SESSION_A).write()
    assert cli.main(["index", "--check"]) == 0
    out = capsys.readouterr().out
    assert "1 read" in out and "agree" in out
    assert "claude           online   1 files, 2 requests" in out
    assert "index: 1 files, 2 requests, 0 duplicates" in out
    assert f"version {store.INDEX_VERSION}" in out

    conn = store.connect()
    try:
        conn.execute("UPDATE requests SET won = 0")          # by hand, past the claim
    finally:
        conn.close()
    assert cli.main(["index", "--check", "--json"]) == 1
    doc = index.json.loads(capsys.readouterr().out)
    assert doc["check"]["agree"] is False and len(doc["check"]["keys"]) == 2
    assert doc["pass"]["reused"] == 1 and doc["status"]["kind"] == "status"
    assert doc["status"]["total"]["files"] == 1 and doc["status"]["index"]["passed"]


def test_status_shows_each_lane_its_holds_duplicates_and_imports(readings, roots,
                                                                 tmp_path):
    from moxi_usage import api, reports

    one, two = tmp_path / "one", tmp_path / "two"
    for archive in (one, two):
        transcript(archive / "projects", SESSION_A).write()
    write_config(f'[[claude.archive_roots]]\npath = {toml_string(one)}\nid = "one"\n'
                 f'[[claude.archive_roots]]\npath = {toml_string(two)}\nid = "two"\n')
    rollout(roots["codex"], THREAD_A)
    imported = CodexRollout(roots["codex"], thread_id=THREAD_B, imported=True)
    imported.turn()
    imported.request(token_usage(output=7))
    imported.write()
    run(readings)
    shutil.rmtree(two)                                     # the second drive unplugged
    run(readings)

    found = api.report("status", fresh=False)
    lanes = {row["lane"]: row for row in found.rows}
    assert [row["lane"] for row in found.rows] == [
        "claude", "codex", "opencode", "muse", "grok", "antigravity", "pi", "copilot",
        "archive:one", "archive:two"]
    assert (lanes["codex"]["files"], lanes["codex"]["excluded"],
            lanes["codex"]["requests"]) == (2, 1, 1)
    assert lanes["codex"]["imports_reason"] == "imports file not found"
    assert lanes["archive:one"]["duplicates"] == 0
    two_row = lanes["archive:two"]
    assert (two_row["state"], two_row["held"], two_row["duplicates"]) == ("offline", 1, 2)
    [(reason, count)] = two_row["held_reasons"].items()
    assert "could not be listed" in reason and count == 1
    total = found.total
    assert (total["files"], total["requests"], total["duplicates"], total["held"],
            total["excluded"]) == (4, 5, 2, 1, 1)
    assert [row["lane"] for row in total["held_rows"]] == ["archive:two"]
    assert total["held_rows"][0]["reason"] == reason
    assert total["duplicate_files"] == 1
    [dup] = total["duplicate_rows"]
    assert (dup["lane"], dup["of_lane"], dup["requests"]) == ("archive:two", "archive:one", 2)
    assert dup["path"].startswith(str(two)) and dup["of_path"].startswith(str(one))
    assert total["index_version"] == store.INDEX_VERSION
    assert total["last_pass"] == NOW == found.index["last_pass"]
    assert [row["lane"] for row in api.report("status", harness="codex",
                                              fresh=False).rows] == ["codex"]
    with pytest.raises(reports.ReportError, match="takes no since"):
        api.report("status", since="2026-10-01", fresh=False)


def test_the_index_verb_names_a_file_that_wholly_repeats_another(roots, capsys):
    first = transcript(roots["claude"], SESSION_A).write()
    again = transcript(roots["claude"], SESSION_B).write()      # the same two requests
    own = ClaudeTranscript(roots["claude"], session_id=THREAD_A)
    own.user("go")
    own.assistant("one", usage=usage(output=11))                # repeats one request
    own.assistant("own", usage=usage(output=5), request_id="req_own", message_id="msg_own")
    own.write()
    assert cli.main(["index"]) == 0
    out = capsys.readouterr().out
    assert "index: 3 files, 6 requests, 3 duplicates" in out
    [line] = [line for line in out.splitlines() if "duplicate:" in line]
    assert line == f"  duplicate: claude {stored(again)} repeats claude {stored(first)}"
    assert cli.main(["index", "--json"]) == 0
    total = index.json.loads(capsys.readouterr().out)["status"]["total"]
    assert total["duplicate_files"] == 1
    assert [(d["path"], d["of_path"], d["requests"]) for d in total["duplicate_rows"]] == [
        (stored(again), stored(first), 2)]


def test_status_with_no_index_yet_is_empty_and_says_so():
    from moxi_usage import api

    found = api.report("status", fresh=False)
    assert found.rows == [] and found.total["files"] == 0
    assert found.total["last_pass"] is None and "no index yet" in found.index["note"]


def test_a_pass_with_no_readings_given_stores_codex_limits_in_the_readings_store(roots):
    from moxi_usage import readings

    rollout(roots["codex"], THREAD_A, start=NOW - 600)
    result = index.pass_(now=NOW, projects=None, workers=1)
    assert result.readings_error is None and result.readings_added > 0
    conn = readings.open_store()
    try:
        stored = conn.execute("SELECT harness, source, session_id FROM readings").fetchall()
    finally:
        conn.close()
    assert len(stored) == result.readings_added
    assert {tuple(row) for row in stored} == {("codex", "rollout", THREAD_A)}


def test_the_index_verb_maps_a_refused_schema_to_3(readings, monkeypatch, capsys):
    def refuse(**kw):
        raise store.MigrationRefused(["archive:old"], 1, 2)

    monkeypatch.setattr(index, "pass_", refuse)
    assert cli.main(["index"]) == 3
    assert "archive:old" in capsys.readouterr().err


# --- the archive roots in the config ----------------------------------------------------

def test_archive_roots_are_read_in_config_order(tmp_path):
    from moxi_usage import settings

    write_config('[[claude.archive_roots]]\npath = "~/old"\nid = "b"\n'
                 '[[claude.archive_roots]]\npath = "/mnt/usb/"\nid = "a"\n')
    roots = settings.archive_roots(settings.current())
    assert [(r.id, r.lane, r.number) for r in roots] == [("b", "archive:b", 1),
                                                         ("a", "archive:a", 2)]
    assert roots[0].path == os.path.normpath(os.path.expanduser("~/old"))
    assert roots[1].path == os.path.normpath("/mnt/usb")
    assert [lane.id for lane in index.configured_lanes()] == [
        "claude", "codex", "opencode", "muse", "grok", "antigravity", "pi", "copilot",
        "archive:b", "archive:a"]


@pytest.mark.parametrize("rows, problem", [
    ('[claude]\narchive_roots = ["/mnt/old"]\n', "not a table"),
    ('[[claude.archive_roots]]\nid = "a"\n', "has no path"),
    ('[[claude.archive_roots]]\npath = "/x"\n', "has id None"),
    ('[[claude.archive_roots]]\npath = "/x"\nid = "a b"\n', "has id 'a b'"),
    ('[[claude.archive_roots]]\npath = "x"\nid = "a"\n', "relative path"),
    ('[[claude.archive_roots]]\npath = "/x"\nid = "a"\nwhere = 1\n', "unknown keys"),
    ('[[claude.archive_roots]]\npath = "/x"\nid = "a"\n'
     '[[claude.archive_roots]]\npath = "/y"\nid = "a"\n', "repeats the id"),
])
def test_the_config_check_refuses_an_archive_root_usage_could_not_read(rows, problem):
    from moxi.config import ConfigError
    from moxi_usage import settings

    with pytest.raises(ConfigError, match=problem):
        settings.check(rows)


# --- index version 2: compactions and windows -------------------------------------------

def to_version_1():
    """Take the index back to version 1, as usage 0.1.0 left it."""
    to_version_2()
    conn = store.connect()
    try:
        conn.execute("DROP TABLE marks")
        conn.execute("ALTER TABLE files DROP COLUMN marks_read")
        conn.execute("ALTER TABLE requests DROP COLUMN context_window")
        conn.execute("UPDATE meta SET value = '1' WHERE key = 'index_version'")
        conn.execute("PRAGMA user_version = 1")
        conn.commit()
    finally:
        conn.close()


def marks(path=None):
    sql = ("SELECT f.lane, f.path, f.part, m.seq, m.ts, m.trigger, m.pre_tokens FROM marks m"
           " JOIN files f ON f.id = m.file_id")
    if path is not None:
        return rows(sql + " WHERE f.path = ? ORDER BY m.seq", stored(path))
    return rows(sql + " ORDER BY f.lane, f.path, f.part, m.seq")


def harness_of(source):
    """The harness of what a read hands sessions: a listing entry or a source."""
    return getattr(source, "harness", None) or source.source.harness


def flags(lane):
    return {(row["path"], row["part"]): row["marks_read"] for row in files(lane)}


def three_lanes(roots):
    """A Claude transcript with a compaction, a Codex rollout with one, an imported
    rollout, and an OpenCode session whose compaction message has its own request."""
    t = transcript(roots["claude"], SESSION_A)
    t.compaction(trigger="manual", pre_tokens=167_412)
    t.user("after")
    t.assistant("three", usage=usage(output=33))
    t.write()
    r = CodexRollout(roots["codex"], thread_id=THREAD_A)
    r.turn()
    r.user("go")
    r.request(token_usage(output=40), response_id="resp_c1")
    r.compaction("compacted")
    r.compaction("context_compacted")
    r.request(token_usage(output=41), response_id="resp_c2")
    r.turn_end()
    r.write()
    skipped = CodexRollout(roots["codex"], thread_id=THREAD_B, imported=True)
    skipped.turn()
    skipped.request(token_usage(output=9))
    skipped.write()
    db = opencode(roots)
    session = db.session()
    session.user("go")
    reply = session.assistant()
    reply.step(output=40)
    reply.complete()
    summary = session.assistant(agent="compaction", summary=True)
    summary.step(output=50)
    summary.complete()
    db.write()
    return t, r, db, session


def test_a_version_1_index_migrates_in_a_pass_that_runs_as_a_rebuild(readings, roots,
                                                                      monkeypatch):
    three_lanes(roots)
    run(readings)
    before = (files(), requests())
    to_version_1()
    conn = store.connect()
    try:
        assert store.migrate(conn).after == store.INDEX_VERSION   # no row lost
        assert flags("codex") == {(path, ""): int(row["excluded"] is not None)
                                  for path, row in ((r["path"], r) for r in files("codex"))}
        assert set(flags("claude").values()) == {0} and marks() == []
    finally:
        conn.close()
    to_version_1()
    reads = []
    real = sessions.records_since
    monkeypatch.setattr(sessions, "records_since", lambda source, cursor, **kw: (
        reads.append((harness_of(source), cursor)), real(source, cursor, **kw))[1])
    result = run(readings)
    assert result.migrated == (1, store.INDEX_VERSION) and result.rebuild
    assert [f["path"] for f in files()] == [f["path"] for f in before[0]]
    assert requests() == before[1]
    assert {lane: set(flags(lane).values()) for lane in ("claude", "codex", "opencode")} == {
        "claude": {1}, "codex": {1}, "opencode": {1}}
    assert {harness for harness, cursor in reads if cursor is not None} == set()
    assert result.read == 3                       # the transcript, the rollout, the session

    # a second pass reads nothing on any lane, and the imported rollout is reused
    reads.clear()
    again = run(readings)
    assert again.read == 0 and again.reused == 3 and not again.rebuild
    assert [h for h, cursor in reads if cursor is None] == []


def test_each_harness_compaction_gives_one_mark_placed_after_its_requests(readings,
                                                                          roots):
    from moxi_usage import reports

    t, r, db, session = three_lanes(roots)
    run(readings)
    (claude,) = marks(t.path)
    assert (claude["trigger"], claude["pre_tokens"]) == ("manual", 167_412)
    assert len(marks(r.path)) == 2                # two lines, merged by the report
    (oc,) = marks(roots["opencode"])
    own = max(req["seq"] for req in requests(roots["opencode"]))
    assert oc["seq"] == own                       # its own compaction request's place
    conn = store.connect()
    try:
        found = reports.requests(conn, session=session.id)
        assert found.total["marks"][0]["after"] == 2 and found.total["marks_known"]
        found = reports.requests(conn, session=THREAD_A)
        assert len(found.total["marks"]) == 1 and found.total["marks"][0]["after"] == 1
        found = reports.requests(conn, session=SESSION_A)
        assert found.total["marks"][0]["after"] == 2 and found.total["turns"] == 3
    finally:
        conn.close()


def test_an_opencode_compaction_keeps_its_place_on_a_read_from_the_cursor(readings, roots):
    db = opencode(roots)
    session = db.session()
    session.user("go")
    reply = session.assistant()
    reply.step(output=40)
    reply.complete()
    db.write()
    run(readings)
    summary = session.assistant(agent="compaction", summary=True)   # no request of its own
    db.write()
    run(readings)
    (first,) = marks(roots["opencode"])
    summary.update({"summary": True})              # the message is read again, by cursor
    db.write()
    run(readings)
    assert marks(roots["opencode"]) == [first]
    run(readings, rebuild=True)                    # and a whole read gives the same seq
    assert marks(roots["opencode"]) == [first]


def test_a_lanes_pass_migrates_and_the_next_full_pass_reads_the_rest_from_no_cursor(
        readings, roots, monkeypatch):
    three_lanes(roots)
    run(readings)
    to_version_1()
    result = run(readings, lanes=["claude"])
    assert result.rebuild and set(flags("claude").values()) == {1}
    codex = {row["excluded"]: row["marks_read"] for row in files("codex")}
    assert codex == {None: 0, "imported": 1}
    reads = []
    real = sessions.records_since
    monkeypatch.setattr(sessions, "records_since", lambda source, cursor, **kw: (
        reads.append((harness_of(source), cursor)), real(source, cursor, **kw))[1])
    after = run(readings)
    assert not after.rebuild and ("codex", None) in reads and ("opencode", None) in reads
    assert len(marks()) == 4 and {row["marks_read"] for row in files()} == {1}


def test_a_new_opencode_session_read_from_the_cursor_is_settled(readings, roots):
    db = opencode(roots)
    first = db.session()
    first.user("go")
    first.assistant().step(output=40)
    db.write()
    run(readings)
    later = db.session()
    later.user("hi")
    later.assistant().step(output=7)
    db.write()
    run(readings)
    assert set(flags("opencode").values()) == {1}
    assert run(readings).read == 0


def test_an_opencode_gone_message_takes_its_mark_with_its_requests(readings, roots):
    db = opencode(roots)
    session = db.session()
    session.user("go")
    session.assistant().step(output=40)
    summary = session.assistant(agent="compaction", summary=True)
    summary.step(output=50)
    db.write()
    run(readings)
    assert len(marks()) == 1
    db.delete(summary.id)
    db.write()
    run(readings)
    assert marks() == [] and [r["output"] for r in won()] == [40]


def opencode_sums():
    return rows("SELECT count(*) AS requests, sum(input) AS input, sum(output) AS output,"
                " sum(cache_read) AS cache_read, sum(harness_cost) AS cost"
                " FROM requests WHERE won = 1")[0]


def test_an_opencode_1x_history_opencode_2_copied_is_counted_once(readings, roots):
    db = opencode(roots)
    session = db.session(title="from one")
    session.user("go")
    reply = session.assistant()
    reply.step(input_tokens=900, output=40, cache_read=100, cost=0.5)
    reply.tool("bash", {"command": "ls"}, output="a b")
    reply.step(input_tokens=950, output=12, cache_read=200, cost=0.25)
    reply.complete()
    db.write()
    run(readings)
    before = (won(), opencode_sums())
    assert before[1]["requests"] == 2
    written_before = rows("SELECT key, value FROM meta WHERE key LIKE 'cursor:opencode:%'")

    second = OpenCode2Db(roots["opencode"].parent, name=roots["opencode"].name,
                         start=sessions.testing.opencode.START + 600)
    copy = second.copy_of(db, session.id)
    second.write()
    run(readings)                                   # from the cursor written before
    assert (won(), opencode_sums()) == before
    run(readings, rebuild=True)                     # and from no cursor
    assert (won(), opencode_sums()) == before
    conn = store.connect()
    try:
        with conn:
            for row in written_before:
                conn.execute("UPDATE meta SET value = ? WHERE key = ?",
                             (row["value"], row["key"]))
    finally:
        conn.close()
    run(readings)                                   # the old cursor again, after the copy
    assert (won(), opencode_sums()) == before

    copy.user("and now in two")
    turn = copy.assistant()
    turn.text("two's own")
    turn.complete(input_tokens=30, output=7, cache_read=5, cost=0.125)
    second.write()
    run(readings)
    after = opencode_sums()
    assert after["requests"] == before[1]["requests"] + 1
    assert after["input"] == before[1]["input"] + 35
    assert after["output"] == before[1]["output"] + 7
    assert after["cost"] == before[1]["cost"] + 0.125


def test_an_opencode_2_compaction_is_dated_by_its_row(readings, roots):
    db = OpenCode2Db(roots["opencode"].parent, name=roots["opencode"].name)
    session = db.session()
    session.user("go")
    done = session.compaction(status="completed", used={"input": 100, "output": 5,
                                                        "reasoning": 2,
                                                        "cache": {"read": 20,
                                                                  "write": 0}})
    row = dict(done.row)
    row["time_updated"] = row["time_created"] + 49
    db.put("session_message", row)
    db.write()
    run(readings)
    [request] = requests()
    assert request["ts"] == row["time_updated"] / 1000
    assert request["input"] == 120 and request["output"] == 7


def test_a_reset_drops_a_files_marks_and_a_reset_batch_drops_those_read_before_it(
        readings, roots, monkeypatch):
    t = transcript(roots["claude"], SESSION_A)
    t.compaction()
    t.user("after")
    t.assistant("three", usage=usage(output=33))
    t.write()
    run(readings)
    assert len(marks()) == 1
    t.lines = t.lines[:2]                         # rewritten shorter, without it
    t.write()
    run(readings)
    assert marks() == []

    class Batch:
        def __init__(self, records, *, reset, complete):
            self.records, self.reset, self.complete = records, reset, complete
            self.header, self.cursor, self.prompt_ids = None, "c", ()

    def marker(line):
        return sessions.Marker(harness="claude", at={"line": line}, time=1.0,
                               marker="compaction", fields={"trigger": "auto"})

    batches = iter([Batch([marker(3)], reset=False, complete=False),
                    Batch([marker(9)], reset=True, complete=True)])
    monkeypatch.setattr(sessions, "records_since", lambda *a, **kw: next(batches))
    got = index.read_source(index.Task("claude", "/p", None, None))
    assert list(got.marks) == [(9, "compaction")] and got.reset


def test_a_rollout_that_flips_to_imported_loses_its_marks_and_is_settled(readings, roots):
    three_lanes(roots)
    run(readings)
    write_imports(roots["codex"], [THREAD_A])
    run(readings)
    row = {r["session_id"]: r for r in files("codex")}[THREAD_A]
    assert row["excluded"] == "imported" and row["marks_read"] == 1
    assert marks(row["path"]) == []
    assert run(readings).read == 0


def test_a_held_archive_file_keeps_0_and_its_marks_are_not_known(readings, tmp_path):
    from moxi_usage import reports

    archive = tmp_path / "old-machine"
    transcript(archive / "projects", SESSION_A).write()
    write_config(f'[[claude.archive_roots]]\npath = {toml_string(archive)}\nid = "old"\n')
    run(readings)
    to_version_1()
    shutil.move(archive / "projects", tmp_path / "away")
    (archive / "projects").mkdir()                # the archive lists empty: held
    result = run(readings)
    assert result.rebuild
    [row] = files("archive:old")
    assert row["held"] and row["marks_read"] == 0
    conn = store.connect()
    try:
        found = reports.requests(conn, session=SESSION_A)
        assert found.total["requests"] == 2 and found.total["marks_known"] is False
    finally:
        conn.close()
    assert cli.main(["index", "--check", "--no-wait"]) == 0


# --- index version 3: prompts -------------------------------------------------------------

def to_version_5():
    """Take the index back to version 5, before source-root ownership (version 6)."""
    conn = store.connect()
    try:
        conn.execute("DROP VIEW claimed")
        conn.execute("DROP INDEX files_source_root")
        conn.execute("DROP INDEX files_usage_account")
        conn.execute("ALTER TABLE files DROP COLUMN source_root")
        conn.execute("ALTER TABLE files DROP COLUMN usage_account_id")
        conn.executescript(store.SCHEMA_1[store.SCHEMA_1.index("CREATE VIEW claimed"):])
        conn.execute("UPDATE meta SET value = '5' WHERE key = 'index_version'")
        conn.execute("PRAGMA user_version = 5")
        conn.commit()
    finally:
        conn.close()


def to_version_3():
    """Take the index back to version 3, before it kept carried-parent facts (version 4),
    skill loads (version 5) and source-root ownership (version 6)."""
    to_version_5()
    conn = store.connect()
    try:
        conn.execute("DROP VIEW claimed_loads")
        conn.execute("DROP TABLE loads")
        conn.execute("ALTER TABLE files DROP COLUMN loads_read")
        conn.execute("ALTER TABLE files DROP COLUMN carried_read")
        conn.execute("ALTER TABLE requests DROP COLUMN carried")
        conn.execute("UPDATE meta SET value = '3' WHERE key = 'index_version'")
        conn.execute("PRAGMA user_version = 3")
        conn.commit()
    finally:
        conn.close()


def test_a_version_3_index_rereads_claude_files_for_carried_parent_facts(
        readings, roots, monkeypatch):
    t = transcript(roots["claude"], SESSION_A)
    t.user("copied")
    t.request(usage_block=usage(input_tokens=40_000, cache_read=30_000)).text(
        "parent", forkedFrom={"sessionId": "parent", "messageUuid": "message"})
    t.write()
    run(readings)
    to_version_3()
    cursors = []
    real = sessions.records_since
    monkeypatch.setattr(sessions, "records_since", lambda source, cursor, **kw: (
        cursors.append(cursor), real(source, cursor, **kw))[1])
    result = run(readings)
    assert result.migrated == (3, store.INDEX_VERSION) and result.read == 1
    assert cursors == [None]
    assert rows("SELECT sum(carried) AS carried FROM requests")[0]["carried"] == 1
    assert rows("SELECT carried_read FROM files")[0]["carried_read"] == 1

def to_version_2():
    """Take the index back to version 2, before it kept prompts."""
    to_version_3()
    conn = store.connect()
    try:
        conn.execute("DROP TABLE prompts")
        conn.execute("ALTER TABLE files DROP COLUMN prompts_read")
        conn.execute("UPDATE meta SET value = '2' WHERE key = 'index_version'")
        conn.execute("PRAGMA user_version = 2")
        conn.commit()
    finally:
        conn.close()


def prompts(path):
    return [row["turn_id"] for row in rows(
        "SELECT p.turn_id FROM prompts p JOIN files f ON f.id = p.file_id"
        " WHERE f.path = ? ORDER BY p.turn_id", stored(path))]


def session_turns(session):
    from moxi_usage import reports

    conn = store.connect()
    try:
        report = reports.sessions(conn)
    finally:
        conn.close()
    return {row["session_id"]: row["turns"] for row in report.rows}.get(session)


def test_a_last_prompt_that_drew_no_request_is_a_turn(readings, roots):
    t = transcript(roots["claude"], SESSION_A)     # two prompts, each with a request
    t.user("/exit")                                # a local command: no request
    t.write()
    run(readings)
    assert len(prompts(t.path)) == 3 and session_turns(SESSION_A) == 3
    r = rollout(roots["codex"], THREAD_A)          # Codex counts its requests' turn ids
    r.turn()
    r.user("idle")
    r.write()
    run(readings)
    assert prompts(r.path) == [] and session_turns(THREAD_A) == 1


def test_a_prompt_split_across_two_reads_is_one_turn(readings, roots, monkeypatch):
    t = transcript(roots["claude"], SESSION_A)
    t.write()
    run(readings)
    first = prompts(t.path)
    t.tool_result("toolu_late", "more of the last prompt")
    t.assistant("three", usage=usage(output=33))
    t.flush()
    reads = []
    real = sessions.records_since
    monkeypatch.setattr(sessions, "records_since", lambda source, cursor, **kw: (
        reads.append(cursor), real(source, cursor, **kw))[1])
    run(readings)
    assert reads and all(cursor is not None for cursor in reads)   # read from its cursor
    assert prompts(t.path) == first and session_turns(SESSION_A) == 2


def test_a_version_2_index_migrates_and_reads_each_claude_file_once_more(readings, roots,
                                                                         monkeypatch):
    t, r, db, session = three_lanes(roots)
    t.user("/clear")                               # drew no request
    t.write()
    run(readings)
    before = (files(), requests(), marks())
    to_version_2()
    reads = []
    real = sessions.records_since
    monkeypatch.setattr(sessions, "records_since", lambda source, cursor, **kw: (
        reads.append((harness_of(source), cursor)), real(source, cursor, **kw))[1])
    result = run(readings)
    assert result.migrated == (2, store.INDEX_VERSION) and not result.rebuild
    # every source from no cursor, for its loads (the transcript for its carried-parent
    # facts too); the imported rollout reused
    assert sorted((harness, cursor is None) for harness, cursor in reads) == [
        ("claude", True), ("codex", True), ("opencode", True)]
    assert result.reused == 1
    assert requests() == before[1] and marks() == before[2]
    assert [f["path"] for f in files()] == [f["path"] for f in before[0]]
    assert {row["prompts_read"] for row in files()} == {1}
    wrote = sorted({line["promptId"] for line in map(json.loads, t.text().splitlines())
                    if line.get("promptId")})
    assert prompts(t.path) == wrote and session_turns(SESSION_A) == len(wrote)
    reads.clear()
    assert run(readings).read == 0
    assert [(harness, cursor is None) for harness, cursor in reads] == [("opencode", False)]


# --- rows read from another root ------------------------------------------------------

def other_claude_root(tmp_path, monkeypatch, name="backup"):
    """Point the implicit claude lane at another config dir, and return its projects
    root."""
    config_dir = tmp_path / name
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(config_dir))
    return config_dir / "projects"


def without_won(found):
    """Request rows without `won`, which the claim moves when another copy of a key
    comes."""
    return [{name: value for name, value in row.items() if name != "won"} for row in found]


def keep_columns(row):
    return {name: row[name] for name in ("id", "path", "cursor", "held", "size",
                                         "source_root", "first_ts", "last_ts")}


def test_a_pass_from_another_claude_root_keeps_the_rows_of_the_first(readings, roots,
                                                                     tmp_path, monkeypatch):
    transcript(roots["claude"], SESSION_A).write()
    run(readings)
    before = [keep_columns(row) for row in files("claude")]
    first_requests = without_won(row for row in requests()
                                 if row["path"] == before[0]["path"])

    other = other_claude_root(tmp_path, monkeypatch)
    transcript(other, SESSION_B).write()
    result = run(readings)

    assert result.deleted == 0 and result.held == 0 and result.read == 1
    kept = [keep_columns(row) for row in files("claude")
            if row["path"] == before[0]["path"]]
    assert kept == before
    assert without_won(row for row in requests()
                       if row["path"] == before[0]["path"]) == first_requests
    added = [row for row in files("claude") if row["path"] != before[0]["path"]]
    assert [row["session_id"] for row in added] == [SESSION_B]
    assert added[0]["source_root"] == stored(other)


def test_a_row_with_null_source_root_under_another_root_is_not_deleted(readings, roots,
                                                                       tmp_path,
                                                                       monkeypatch):
    transcript(roots["claude"], SESSION_A).write()
    run(readings)
    conn = store.connect()
    try:
        conn.execute("UPDATE files SET source_root = NULL")
    finally:
        conn.close()

    other = other_claude_root(tmp_path, monkeypatch)
    transcript(other, SESSION_B).write()
    result = run(readings)

    assert result.deleted == 0
    by_session = {row["session_id"]: row for row in files("claude")}
    assert set(by_session) == {SESSION_A, SESSION_B}
    assert by_session[SESSION_A]["source_root"] is None
    assert by_session[SESSION_A]["held"] is None
    assert len(requests(by_session[SESSION_A]["path"])) == 2


def test_a_gone_file_under_the_listed_root_is_still_deleted(readings, roots, tmp_path,
                                                            monkeypatch):
    other = other_claude_root(tmp_path, monkeypatch)
    transcript(other, SESSION_B).write()
    run(readings)
    monkeypatch.delenv("CLAUDE_CONFIG_DIR")
    transcript(roots["claude"], SESSION_A).write()
    gone = transcript(roots["claude"], "0190b000-0000-7000-8000-0000000000c3")
    gone.write()
    run(readings)
    [gone_row] = [row for row in files("claude")
                  if row["session_id"] == "0190b000-0000-7000-8000-0000000000c3"]
    os.remove(gone_row["path"])

    result = run(readings)

    assert result.deleted == 1
    assert {row["session_id"] for row in files("claude")} == {SESSION_A, SESSION_B}
    assert result.lanes["claude"]["other_root"] == 1


def test_foreign_rows_are_counted_as_other_root_in_the_lane_state(readings, roots,
                                                                  tmp_path, monkeypatch,
                                                                  capsys):
    from moxi_usage import reports

    transcript(roots["claude"], SESSION_A).write()
    run(readings)
    assert run(readings).lanes["claude"]["other_root"] == 0

    other = other_claude_root(tmp_path, monkeypatch)
    transcript(other, SESSION_B).write()
    result = run(readings)

    assert result.lanes["claude"]["other_root"] == 1
    assert json.loads(rows("SELECT value FROM meta WHERE key = 'lanes'")[0]["value"])[
        "claude"]["other_root"] == 1
    found = reports.read("status")
    [lane] = [row for row in found.rows if row["lane"] == "claude"]
    assert lane["other_root"] == 1
    cli._print_status(found)
    assert "1 from another root, left as they are" in capsys.readouterr().out


def test_an_opencode_pass_on_another_database_keeps_the_first_databases_sessions(
        readings, roots, tmp_path, monkeypatch):
    first = opencode(roots)
    session = first.session(title="first", work_dir="/work/project")
    session.user("go")
    reply = session.assistant()
    reply.step(input_tokens=900, output=40)
    reply.complete()
    first.write()
    run(readings)
    before = [keep_columns(row) for row in files("opencode")]

    data = tmp_path / "otherdata"
    monkeypatch.setenv("XDG_DATA_HOME", str(data))
    second = OpenCodeDb(data / "opencode", name="opencode.db")
    other = second.session(title="second", work_dir="/work/project")
    other.user("go")
    answer = other.assistant()
    answer.step(input_tokens=100, output=7)
    answer.complete()
    second.write()
    result = run(readings)

    assert result.deleted == 0
    assert result.lanes["opencode"]["other_root"] == 1
    kept = [keep_columns(row) for row in files("opencode")
            if row["path"] == stored(roots["opencode"])]
    assert kept == before
    assert len(requests(roots["opencode"])) == 1
    assert {row["part"] for row in files("opencode")} == {session.id, other.id}
    assert sorted(r["output"] for r in requests()) == [7, 40]


# --- a store an earlier build numbered differently ------------------------------------

def to_branch_version(version):
    """Take the index to the shape a build that numbered source-root ownership as its
    step 4 left: version 3's tables with `source_root` and `usage_account_id`, no carried
    columns, at `version` (5 adds the loads table, as main's step 5 does)."""
    to_version_3()
    conn = store.connect()
    try:
        conn.execute("DROP VIEW claimed")
        conn.execute("ALTER TABLE files ADD COLUMN source_root TEXT")
        conn.execute("ALTER TABLE files ADD COLUMN usage_account_id TEXT")
        conn.execute("CREATE INDEX files_source_root ON files(harness, source_root)")
        conn.execute("CREATE INDEX files_usage_account "
                     "ON files(usage_account_id, harness, session_id)")
        conn.execute(store.CLAIMED_6)
        if version == 5:
            conn.executescript(store.SCHEMA_5)
        conn.execute(f"UPDATE meta SET value = '{version}' WHERE key = 'index_version'")
        conn.execute(f"PRAGMA user_version = {version}")
        conn.commit()
    finally:
        conn.close()


def columns(table):
    return {row["name"] for row in rows(f"PRAGMA table_info({table})")}


SIX_COLUMNS = {"marks_read", "prompts_read", "carried_read", "loads_read", "source_root",
               "usage_account_id"}


@pytest.mark.parametrize("version", [4, 5])
def test_a_branch_v4_store_with_source_root_migrates_to_6(readings, roots, version):
    transcript(roots["claude"], SESSION_A).write()
    run(readings)
    to_branch_version(version)
    assert "carried_read" not in columns("files")

    conn = store.connect()
    try:
        migration = store.migrate(conn)
    finally:
        conn.close()

    assert (migration.before, migration.after) == (version, store.INDEX_VERSION)
    assert SIX_COLUMNS <= columns("files") and "carried" in columns("requests")
    assert {row["name"] for row in rows("SELECT name FROM sqlite_master WHERE type = 'index'")
            } >= {"files_source_root", "files_usage_account", "loads_key"}
    assert rows("SELECT value FROM meta WHERE key = 'index_version'") == [
        {"value": str(store.INDEX_VERSION)}]
    assert [row["carried_read"] for row in files("claude")] == [0]
    result = run(readings)
    assert result.read == 1 and result.deleted == 0
    assert [row["carried_read"] for row in files("claude")] == [1]
    assert sorted(r["output"] for r in won()) == [11, 22]
    assert len(rows("SELECT * FROM claimed")) == 2


def test_a_main_v4_store_still_migrates_to_6(readings, roots):
    transcript(roots["claude"], SESSION_A).write()
    run(readings)
    to_version_3()
    conn = store.connect()
    try:
        conn.executescript(store.SCHEMA_4)
        conn.execute("UPDATE meta SET value = '4' WHERE key = 'index_version'")
        conn.execute("PRAGMA user_version = 4")
        conn.commit()
        assert store.repair_carried(conn) is False
        migration = store.migrate(conn)
    finally:
        conn.close()

    assert (migration.before, migration.after) == (4, store.INDEX_VERSION)
    assert SIX_COLUMNS <= columns("files") and "carried" in columns("requests")
    result = run(readings)
    assert result.deleted == 0 and sorted(r["output"] for r in won()) == [11, 22]


# --- a file's account and the sign-in spans ----------------------------------------------

SPAN = sessions.testing.claude.START + 1000
SESSION_C = "0190b000-0000-7000-8000-0000000000c3"
SESSION_D = "0190b000-0000-7000-8000-0000000000d4"


def put_span(account, started_at, ended_at=None, *, harness="claude"):
    """A sign-in span in the real readings store, as `signin` keeps one."""
    conn = readings_store.open_store()
    try:
        with moxi.store.transaction(conn):
            conn.execute("INSERT INTO signin_spans (usage_account_id, harness, started_at, "
                         "ended_at) VALUES (?, ?, ?, ?)",
                         (account, harness, started_at, ended_at))
    finally:
        conn.close()


def begun(root, session, start, *, requests=2):
    t = ClaudeTranscript(root, session_id=session, start=start)
    t.user("go")
    for n in range(requests):
        t.assistant(f"step {n}", usage=usage(output=10 + n))
    t.write()
    return t


def owners():
    return {row["session_id"] or row["path"]: row["usage_account_id"] for row in files()}


def test_a_file_is_filed_whole_by_its_first_request(readings, roots):
    put_span("claude", SPAN)
    begun(roots["claude"], SESSION_A, SPAN + 100)
    before = begun(roots["claude"], SESSION_B, SPAN - 10)
    begun(roots["claude"], SESSION_C, SPAN + 100, requests=0)
    run(readings)
    assert owners() == {SESSION_A: None, SESSION_B: "claude", SESSION_C: "claude"}

    before.clock = SPAN + 500
    before.user("more")
    before.assistant("later", usage=usage(output=30))
    before.flush()
    grown = run(readings)
    assert (grown.read, grown.reused) == (1, 2)
    [row] = [row for row in files("claude") if row["session_id"] == SESSION_B]
    assert row["first_ts"] < SPAN < row["last_ts"] and row["usage_account_id"] == "claude"

    run(readings, rebuild=True)
    assert owners() == {SESSION_A: None, SESSION_B: "claude", SESSION_C: "claude"}


def test_a_file_indexed_before_the_change_was_seen_is_put_right_without_a_read(
        readings, roots, monkeypatch):
    begun(roots["claude"], SESSION_A, SPAN + 100)
    run(readings)
    assert owners() == {SESSION_A: "claude"}
    read = index.read_source
    calls = []
    monkeypatch.setattr(index, "read_source", lambda task: calls.append(task) or read(task))

    put_span("claude", SPAN)
    again = run(readings)
    assert (again.read, again.reused, calls) == (0, 1, [])
    assert owners() == {SESSION_A: None}

    conn = readings_store.open_store()
    try:
        with moxi.store.transaction(conn):
            conn.execute("UPDATE signin_spans SET ended_at = ?", (SPAN + 50,))
    finally:
        conn.close()
    after = run(readings)
    assert (after.read, after.reused, calls) == (0, 1, [])
    assert owners() == {SESSION_A: "claude"}


def test_a_rebuild_files_every_file_as_the_pass_did_here_and_in_workers(readings, roots):
    put_span("claude", SPAN, SPAN + 2000)
    begun(roots["claude"], SESSION_A, SPAN - 500)          # before the span
    begun(roots["claude"], SESSION_B, SPAN - 1)            # its first request at the start
    begun(roots["claude"], SESSION_C, SPAN + 100)          # inside
    begun(roots["claude"], SESSION_D, SPAN + 2000)         # its first request after the end
    run(readings)
    first = owners()
    assert first == {SESSION_A: "claude", SESSION_B: "claude", SESSION_C: None,
                     SESSION_D: "claude"}
    run(readings, rebuild=True, workers=1)
    assert owners() == first
    pooled = run(readings, rebuild=True, workers=2)
    assert pooled.workers == 2 and owners() == first


def test_a_readings_store_that_cant_be_read_keeps_stored_accounts_and_gives_new_files_none(
        readings, roots):
    put_span("claude", SPAN)
    begun(roots["claude"], SESSION_A, SPAN - 500)
    begun(roots["claude"], SESSION_B, SPAN + 100)
    run(readings)
    assert owners() == {SESSION_A: "claude", SESSION_B: None}
    conn = readings_store.open_store()
    try:
        conn.execute(f"PRAGMA user_version = {len(readings_store.STEPS) + 1}")
    finally:
        conn.close()

    begun(roots["claude"], SESSION_C, SPAN - 500)
    rollout(roots["codex"], THREAD_A)
    result = run(readings)
    assert result.readings_error is not None
    assert result.readings_error.startswith("sign-in spans: ")
    assert owners() == {SESSION_A: "claude", SESSION_B: None, SESSION_C: None,
                        THREAD_A: "codex"}


def test_a_pass_with_no_readings_store_creates_none_and_files_by_its_lane(readings, roots):
    begun(roots["claude"], SESSION_A, SPAN + 100)
    result = run(readings)
    assert result.readings_error is None and owners() == {SESSION_A: "claude"}
    assert not readings_store.path().exists()


def test_a_span_of_a_harness_with_no_sign_in_command_changes_none_of_its_files(
        readings, roots):
    rollout(roots["codex"], THREAD_A)
    put_span("codex", 0.0, harness="codex")
    put_span("claude", 0.0)
    begun(roots["claude"], SESSION_A, SPAN)
    run(readings)
    assert owners() == {THREAD_A: "codex", SESSION_A: None}
