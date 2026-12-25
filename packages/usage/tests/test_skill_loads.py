"""Skill loads in the token index and the `skills` report: the pass keeps sessions'
`skill_load` records beside the requests, counts each load id once, reads every source
again when the version sessions serves rises, and the report counts one load per skill
per turn per agent and says what it did not read. After every pass a test makes, the
stored claims agree with the claimed views. Every id, name and path is made up."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest

import moxi.store
from moxi_sessions import api as sessions
from moxi_usage import api, cli, index, reports, skills, store

from conftest import stored

ClaudeTranscript = sessions.testing.ClaudeTranscript

SESSION_A = "0190b000-0000-7000-8000-0000000000aa"
SESSION_B = "0190b000-0000-7000-8000-0000000000bb"
FORK = "0190b000-0000-7000-8000-0000000000cc"
SKILL_DIR = "/work/skills/review"
OTHER_DIR = "/work/skills/notes"
#: 2026-10-30T10:00:00Z, the transcripts' clock; the pass runs an hour later.
START = 1793354400.0
NOW = START + 3600
#: When a report runs: a minute after the pass.
LATER = NOW + 60


class Readings:
    def add_codex(self, records, *, now, env=None):
        return len(list(records))

    def prune(self, *, now, env=None):
        return 0


@pytest.fixture
def roots():
    return {name: Path(sessions.root(name)) for name in ("claude", "codex", "opencode")}


def run(**kw):
    kw.setdefault("projects", None)
    kw.setdefault("now", NOW)
    kw.setdefault("workers", 1)
    result = index.pass_(readings=Readings(), **kw)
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


def loads(path=None):
    sql = ("SELECT f.path, l.id, l.name, l.dir, l.via, l.copy, l.final, l.ok, l.turn,"
           " l.agent, l.won FROM loads l JOIN files f ON f.id = l.file_id")
    if path is not None:
        return rows(sql + " WHERE f.path = ? ORDER BY l.at, l.id", stored(path))
    return rows(sql + " ORDER BY f.path, l.at, l.id")


def report(*, now=LATER, tz="UTC", env=None):
    conn = store.connect()
    try:
        return reports.skills_report(conn, tz=tz, now=now, env=env)
    finally:
        conn.close()


def codes(found):
    return [(item["code"], item["harness"]) for item in found.total["missing"]]


# --- transcripts ---------------------------------------------------------------------------

def transcript(root, session_id=SESSION_A, **kw):
    kw.setdefault("start", START)
    return ClaudeTranscript(root, session_id=session_id, **kw)


def skill_call(t, name="review", skill_dir=SKILL_DIR, *, settled=True, ok=True,
               call_id=None):
    """A `Skill` call in the current prompt; with `settled`, its result and, when it
    worked, the meta line that names the skill's folder."""
    call = t.request().tool_use("Skill", {"skill": name}, call_id=call_id)
    if settled:
        settle(t, call, name, skill_dir, ok=ok)
    return call


def settle(t, call, name="review", skill_dir=SKILL_DIR, *, ok=True):
    if not ok:
        t.tool_result(call, f"<tool_use_error>Unknown skill: {name}</tool_use_error>",
                      is_error=True, toolUseResult=f"Error: Unknown skill: {name}")
        return
    t.tool_result(call, f"Launching skill: {name}",
                  toolUseResult={"success": True, "commandName": name})
    t.user([{"type": "text", "text": f"Base directory for this skill: {skill_dir}\n\n"
                                     f"# {name}"}],
           new_prompt=False, isMeta=True, sourceToolUseID=call)


def typed(t, name="review", skill_dir=SKILL_DIR, *, uuid=None):
    """A typed `/NAME` that starts a prompt, and its meta line."""
    t.user(f"<command-message>{name}</command-message>\n<command-name>/{name}</command-name>")
    extra = {"uuid": uuid} if uuid is not None else {}
    t.user([{"type": "text", "text": f"Base directory for this skill: {skill_dir}\n\n"
                                     f"# {name}"}],
           new_prompt=False, isMeta=True, **extra)


def one_load(roots, session_id=SESSION_A, **kw):
    t = transcript(roots["claude"], session_id)
    t.user("review this")
    skill_call(t, **kw)
    t.assistant("done")
    t.write()
    return t


# --- the pass ------------------------------------------------------------------------------

def test_a_load_is_stored_claimed_and_counted(roots):
    t = one_load(roots)
    run()
    [load] = loads(t.path)
    assert load["name"] == "review" and load["dir"] == SKILL_DIR and load["via"] == "skill"
    assert (load["ok"], load["final"], load["copy"], load["won"]) == (1, 1, 0, 1)
    assert rows("SELECT loads_read FROM files")[0]["loads_read"] == \
        sessions.SKILL_LOAD_VERSION
    found = report()
    [row] = found.rows
    assert (row["harness"], row["name"], row["dir"], row["via"], row["loads"]) == (
        "claude", "review", SKILL_DIR, "skill", 1)
    assert row["counts"][-1] == 1 and sum(row["counts"]) == 1 and len(row["counts"]) == 30
    assert found.total["sessions"] == [{"harness": "claude", "session": SESSION_A}]
    assert row["in"] == [0] and row["last_at"] is not None
    assert found.total["complete"] and found.total["missing"] == []
    assert found.total["days"][-1] == "2026-10-30" and len(found.total["days"]) == 30
    # a second pass reuses the file and changes nothing
    assert run().reused == 1 and loads(t.path) == [load]


def test_a_failed_load_handed_again_takes_its_outcome_and_is_not_counted(roots):
    t = transcript(roots["claude"])
    t.user("review this")
    call = skill_call(t, settled=False)
    t.write()
    run()
    [load] = loads(t.path)
    assert (load["final"], load["ok"]) == (0, None)
    assert [row["loads"] for row in report().rows] == [1]     # an outcome not yet known
    settle(t, call, ok=False)
    t.flush()
    run()
    [load] = loads(t.path)
    assert (load["final"], load["ok"]) == (1, 0)
    assert report().rows == []


def test_a_dir_that_comes_in_a_later_read_replaces_the_row(roots):
    t = transcript(roots["claude"])
    t.user("review this")
    call = skill_call(t, settled=False)
    t.write()
    run()
    assert loads(t.path)[0]["dir"] is None
    settle(t, call)
    t.flush()
    run()
    [load] = loads(t.path)
    assert load["dir"] == SKILL_DIR and load["final"] == 1
    assert [row["dir"] for row in report().rows] == [SKILL_DIR]


def branch_of(t, fork_id, project="-work-branch"):
    """A branch of `t`: every line copied from line 1 into a new session's file, each
    marked with `forkedFrom`, and one line of the branch's own after them, so the file is
    larger and starts at the same time."""
    copied = []
    for text in t.lines:
        line = json.loads(text)
        line["sessionId"] = fork_id
        line["forkedFrom"] = {"sessionId": t.session_id, "messageUuid": line.get("uuid")}
        copied.append(json.dumps(line))
    b = transcript(t.root, fork_id, project=project)
    b.lines = copied
    b.user("and now the branch")
    b.assistant("ok")
    return b


def test_a_branch_copied_from_line_1_is_counted_once_in_its_source(roots):
    t = one_load(roots)
    b = branch_of(t, FORK)
    b.write()
    run()
    held = {row["path"]: row for row in loads()}
    assert held[stored(b.path)]["copy"] == 1 and held[stored(t.path)]["copy"] == 0
    assert held[stored(t.path)]["id"] == held[stored(b.path)]["id"]
    # the copy is larger and ties on its first request, yet the source holds the claim
    assert (held[stored(t.path)]["won"], held[stored(b.path)]["won"]) == (1, 0)
    [row] = report().rows
    assert row["loads"] == 1
    assert report().total["sessions"] == [{"harness": "claude", "session": SESSION_A}]


def test_an_unmarked_copy_with_no_outcome_is_listed_after_the_finished_row(roots):
    t = one_load(roots)
    call = json.loads(next(line for line in t.lines if '"Skill"' in line))
    call_id = call["message"]["content"][0]["id"]
    c = transcript(roots["claude"], SESSION_B, project="-work-copy")
    c.user("copied context")
    c.add(call)                                # the spawning line, copied, its id kept
    c.user("more of the copy's own")
    c.assistant("ok")
    c.assistant("and more")
    c.write()
    run()
    held = {row["path"]: row for row in loads()}
    assert held[stored(c.path)]["id"] == call_id == held[stored(t.path)]["id"]
    assert held[stored(c.path)]["final"] == 0 and held[stored(c.path)]["copy"] == 0
    assert (held[stored(t.path)]["won"], held[stored(c.path)]["won"]) == (1, 0)
    [row] = report().rows
    assert row["dir"] == SKILL_DIR and row["loads"] == 1


def test_two_writings_of_one_load_in_one_file_are_one_row(roots):
    t = transcript(roots["claude"])
    typed(t, uuid="00000000-0000-4000-8000-0000000000a1")
    t.assistant("reviewed")
    # the turn re-store: the same prompt's rows again, under the same 24-character lineage
    typed(t, uuid="00000000-0000-4000-8000-" + "0123456789ab")
    t.write()
    run()
    assert len(loads(t.path)) == 1
    assert [row["loads"] for row in report().rows] == [1]


def test_a_gone_source_loses_its_loads(roots):
    t = one_load(roots)
    other = transcript(roots["claude"], SESSION_B, project="-work-other")
    other.user("hello")
    other.assistant("hi")
    other.write()
    run()
    assert len(loads()) == 1
    t.path.unlink()
    run()
    assert loads() == [] and report().rows == []


def test_a_held_row_keeps_its_loads_and_the_count_names_it(roots):
    if os.name == "nt" or os.geteuid() == 0:
        pytest.skip("a file mode that refuses a read needs a POSIX user who is not root")
    t = one_load(roots)
    run()
    t.user("more")
    t.assistant("more")
    t.write()
    os.chmod(t.path, 0)
    try:
        run()
    finally:
        os.chmod(t.path, 0o644)
    assert rows("SELECT held FROM files")[0]["held"].startswith("unreadable:")
    found = report()
    assert [row["loads"] for row in found.rows] == [1]
    assert ("held", "claude") in codes(found) and not found.total["complete"]
    assert [item["count"] for item in found.total["missing"] if item["code"] == "held"] == [1]


def test_a_raised_version_reads_every_source_again(roots, monkeypatch):
    t = one_load(roots)
    run()
    raised = sessions.SKILL_LOAD_VERSION + 1
    monkeypatch.setattr(sessions, "SKILL_LOAD_VERSION", raised)
    found = report()
    assert ("unread", "claude") in codes(found) and not found.total["complete"]
    reads = []
    real = sessions.records_since
    monkeypatch.setattr(sessions, "records_since", lambda source, cursor, **kw: (
        reads.append(cursor), real(source, cursor, **kw))[1])
    result = run()
    assert result.read == 1 and result.reused == 0 and reads == [None]
    assert rows("SELECT loads_read FROM files")[0]["loads_read"] == raised
    assert len(loads(t.path)) == 1 and report().total["complete"]


def test_an_opencode_skill_part_is_kept_under_its_session_and_the_lane_settles(roots,
                                                                               monkeypatch):
    db = sessions.testing.OpenCodeDb(roots["opencode"].parent, name=roots["opencode"].name,
                                     start=START)
    session = db.session()
    session.user("review this")
    reply = session.assistant()
    reply.step(output=10)
    reply.tool("skill", {"name": "review"}, output=f"Base directory for this skill: "
               f"{SKILL_DIR}\n\n# review", metadata={"name": "review", "dir": SKILL_DIR})
    reply.complete()
    db.write()
    run()
    [load] = loads()
    assert (load["name"], load["dir"], load["via"], load["ok"]) == (
        "review", SKILL_DIR, "skill", 1)
    assert {row["loads_read"] for row in rows("SELECT loads_read FROM files")} == {
        sessions.SKILL_LOAD_VERSION}
    [row] = report().rows
    assert (row["harness"], row["loads"]) == ("opencode", 1)
    # a raised version reads the database again from no cursor and keeps one row
    monkeypatch.setattr(sessions, "SKILL_LOAD_VERSION", sessions.SKILL_LOAD_VERSION + 1)
    reads = []
    real = sessions.records_since
    monkeypatch.setattr(sessions, "records_since", lambda source, cursor, **kw: (
        reads.append(cursor), real(source, cursor, **kw))[1])
    run()
    assert reads == [None] and len(loads()) == 1
    assert {row["loads_read"] for row in rows("SELECT loads_read FROM files")} == {
        sessions.SKILL_LOAD_VERSION}


# --- one load per skill per turn per agent --------------------------------------------------

def put(conn, path, found, *, session_id=SESSION_A, kind="main", parent=None,
        harness="claude", lane="claude", first_ts=START, size=100):
    """One file and its loads, written as a pass writes them, then claimed."""
    touched: set[int] = set()
    with moxi.store.transaction(conn):
        file_id = store.upsert_file(
            conn, lane=lane, path=path, touched=touched, harness=harness, rank=0,
            kind=kind, session_id=session_id, parent_session=parent, read_at=NOW,
            first_ts=first_ts, size=size, marks_read=1, prompts_read=1,
            loads_read=sessions.SKILL_LOAD_VERSION)
        store.upsert_loads(conn, file_id, found, touched=touched)
        store.claim(conn, touched)
    return file_id


def load(load_id, *, name="review", skill_dir=SKILL_DIR, via="skill", turn="t1",
         agent=None, at=START + 10, harness="claude", ok=1, copy=0, final=1, why=None):
    return store.LoadRow(key=store.load_key(harness, load_id, lane="claude", path="/x")
                         if via != "unsure" else store.unsure_key(
                             harness, load_id, str(at), lane="claude", path="/x"),
                         load_id=load_id, harness=harness, name=name, skill_dir=skill_dir,
                         via=via, why=why, copy=copy, final=final, turn=turn, agent=agent,
                         at=at, ok=ok)


@pytest.fixture
def conn():
    found = store.open_index()
    try:
        with moxi.store.transaction(found):
            store.set_meta(found, store.META_LAST_PASS, str(NOW))
        yield found
    finally:
        found.close()


def counted(conn, **kw):
    return reports.skills_report(conn, tz="UTC", now=LATER, **kw)


def test_two_skill_calls_in_one_turn_are_one_load(conn):
    put(conn, "/p/a.jsonl", [load("toolu_1"), load("toolu_2", at=START + 20)])
    [row] = counted(conn).rows
    assert row["loads"] == 1 and row["last_at"] == START + 10


def test_a_typed_load_and_a_skill_call_in_one_turn_are_one_under_the_first(conn):
    put(conn, "/p/a.jsonl", [load("toolu_1", at=START + 20),
                             load("lineage-1", via="typed", skill_dir=None, at=START + 10)])
    [row] = counted(conn).rows
    # the typed load came first and gives its mechanism; its folder comes from the call
    assert (row["via"], row["loads"], row["dir"]) == ("typed", 1, SKILL_DIR)


def test_one_skill_in_two_subagents_of_a_turn_is_two_loads(conn):
    put(conn, "/p/a/subagents/agent-1.jsonl", [load("toolu_1", agent="a1")],
        kind="subagent")
    put(conn, "/p/a/subagents/agent-2.jsonl", [load("toolu_2", agent="a2")],
        kind="subagent")
    [row] = counted(conn).rows
    assert row["loads"] == 2 and row["in"] == [0]
    assert counted(conn).total["sessions"] == [{"harness": "claude", "session": SESSION_A}]


def test_a_load_with_no_turn_is_a_load_of_its_own(conn):
    put(conn, "/p/a.jsonl", [load("toolu_1", turn=None), load("toolu_2", turn=None)])
    assert [row["loads"] for row in counted(conn).rows] == [2]


def test_a_key_whose_first_load_falls_before_the_window_is_not_counted(conn):
    before = LATER - 31 * 86_400
    put(conn, "/p/a.jsonl", [load("toolu_1", at=before), load("toolu_2", at=START)])
    assert counted(conn).rows == []


def test_a_spawned_thread_counts_toward_the_session_it_descends_from(conn):
    put(conn, "/c/main.jsonl", [], session_id="thread-main", harness="codex", lane="codex")
    put(conn, "/c/child.jsonl", [load("call_1", harness="codex", agent="child")],
        session_id="thread-child", parent="thread-main", harness="codex", lane="codex")
    put(conn, "/c/orphan.jsonl", [load("call_2", harness="codex")],
        session_id="thread-orphan", parent="thread-gone", harness="codex", lane="codex")
    found = counted(conn)
    assert found.total["sessions"] == [{"harness": "codex", "session": "thread-main"},
                                       {"harness": "codex", "session": "thread-orphan"}]


def test_rows_split_by_dir_and_mechanism_and_come_most_loaded_first(conn):
    put(conn, "/p/a.jsonl", [load("toolu_1"), load("toolu_2", turn="t2"),
                             load("toolu_3", turn="t3", skill_dir=OTHER_DIR, name="notes"),
                             load("C:\\tool", turn="t4", skill_dir="C:\\Work\\Skills\\X\\",
                                  name="x")])
    found = counted(conn)
    assert [(row["name"], row["dir"], row["loads"]) for row in found.rows] == [
        ("review", SKILL_DIR, 2), ("notes", OTHER_DIR, 1), ("x", "c:/work/skills/x", 1)]


def test_a_failed_or_unsure_record_is_not_counted_and_unsure_is_named(conn):
    put(conn, "/p/a.jsonl", [load("toolu_1", ok=0),
                             load("item_1", via="unsure", why="unparsed", turn="t2",
                                  skill_dir="/work/skills/review/")])
    found = counted(conn)
    assert found.rows == []
    assert found.total["missing"] == [skills.entry("unsure", harness="claude", count=1,
                                                   name="review", skill_dir=SKILL_DIR)]
    assert found.total["complete"]                 # unsure alone leaves it complete


def test_a_load_with_no_time_is_not_counted_and_is_named_unsure(conn):
    put(conn, "/p/a.jsonl", [load("toolu_1", at=None), load("toolu_2", at=None, ok=0,
                                                         turn="t2", name="notes")])
    found = counted(conn)
    assert found.rows == []
    # the failed one is no load, so only the other is named
    assert found.total["missing"] == [skills.entry("unsure", harness="claude", count=1,
                                                   name="review", skill_dir=SKILL_DIR)]
    assert found.total["complete"]


def test_a_file_that_names_no_session_counts_under_an_id_from_its_place(conn):
    put(conn, "/p/first.jsonl", [], session_id=SESSION_B)
    put(conn, "/p/loose.jsonl", [load("toolu_1")], session_id=None)
    digest = hashlib.blake2b(b"claude\0/p/loose.jsonl\0", digest_size=8).hexdigest()
    found = counted(conn)
    assert found.total["sessions"] == [{"harness": "claude", "session": f"file:{digest}"}]
    assert found.rows[0]["in"] == [0]


def test_spell_dir_reads_backslashes_trailing_slashes_and_drive_letters():
    assert skills.spell_dir("/a/b/") == "/a/b"
    assert skills.spell_dir("/") == "/"
    assert skills.spell_dir("C:\\Users\\You\\Skills\\") == "c:/users/you/skills"
    assert skills.spell_dir("C:\\") == "c:/"
    assert skills.spell_dir("/Mixed/Case") == "/Mixed/Case"
    assert skills.spell_dir(None) is None and skills.spell_dir("") is None


def test_the_report_refuses_filters():
    with pytest.raises(reports.ReportError, match="takes no since, harness"):
        api.report("skills", since="2026-10-01", harness="claude", fresh=False)


# --- what was not read ----------------------------------------------------------------------

def test_no_index_is_an_empty_report_that_names_it():
    found = api.report("skills", fresh=False, tz="UTC")
    answer = reports.skills_answer(found)
    assert answer["rows"] == [] and answer["sessions"] == [] and not answer["complete"]
    assert answer["last_pass"] is None and len(answer["days"]) == 30
    assert answer["harnesses"] == ["claude", "codex", "opencode"]
    [item] = answer["missing"]
    assert item["code"] == "index" and "moxi usage index" in item["note"]


def test_an_index_at_an_older_version_is_named_the_same_way(roots):
    one_load(roots)
    run()
    conn = store.connect()
    try:
        conn.execute("PRAGMA user_version = 3")
        conn.commit()
    finally:
        conn.close()
    [item] = api.report("skills", fresh=False).total["missing"]
    assert item["code"] == "index" and "version 3" in item["note"]


def test_old_and_unread_when_no_pass_has_run_to_its_end(conn):
    with moxi.store.transaction(conn):
        store.set_meta(conn, store.META_LAST_PASS, None)
    assert [item["code"] for item in counted(conn).total["missing"]] == ["unread", "old"]
    with moxi.store.transaction(conn):
        store.set_meta(conn, store.META_LAST_PASS, str(LATER - skills.OLD_AFTER_S - 1))
    assert [item["code"] for item in counted(conn).total["missing"]] == ["old"]


def test_a_cancelled_pass_leaves_the_count_unread(roots):
    one_load(roots)
    run()
    one_load(roots, SESSION_B)
    run(cancel=lambda: True, now=NOW + 30)
    found = report()
    assert ("unread", None) in codes(found) and not found.total["complete"]


def lanes(conn, **states):
    with moxi.store.transaction(conn):
        store.set_meta(conn, store.META_LANES, json.dumps(states))


def test_a_lane_not_listed_whole_is_root_and_an_absent_one_is_nothing(conn):
    lanes(conn, claude={"state": "offline", "checked_at": NOW, "unreadable": []},
          codex={"state": "online", "checked_at": NOW,
                 "unreadable": [["sessions/2026", "denied"]], "compressed_unread": []},
          opencode={"state": "absent", "checked_at": NOW})
    found = counted(conn)
    assert [(item["code"], item["harness"], item["count"])
            for item in found.total["missing"] if item["code"] == "root"] == [
        ("root", "claude", 0), ("root", "codex", 1)]
    assert not found.total["complete"]


def test_compressed_rollouts_in_the_window_with_no_row_are_named(conn):
    lanes(conn, codex={"state": "online", "checked_at": NOW, "unreadable": [],
                       "compressed_unread": [START, START - 40 * 86_400, None]})
    found = counted(conn)
    assert [(item["code"], item["count"]) for item in found.total["missing"]
            if item["code"] == "compressed"] == [("compressed", 2)]


def test_a_compressed_rollout_is_recorded_only_while_its_session_has_no_row(roots):
    rollouts = roots["codex"] / "2026" / "10" / "30"
    rollouts.mkdir(parents=True)
    zst = rollouts / "rollout-2026-10-30T10-00-00-0190b000-0000-7000-8000-00000000dddd.jsonl.zst"
    zst.write_bytes(b"\x28\xb5\x2f\xfd")
    os.utime(zst, (START, START))
    result = run()
    assert result.lanes["codex"]["compressed_unread"] == [START]
    assert ("compressed", "codex") in codes(report())


def test_kept_names_a_claude_code_retention_shorter_than_the_window(conn, roots):
    settings = roots["claude"].parent / "settings.json"
    settings.parent.mkdir(parents=True, exist_ok=True)
    settings.write_text(json.dumps({"cleanupPeriodDays": 14}))
    lanes(conn, claude={"state": "online", "checked_at": NOW, "unreadable": []})
    [item] = [item for item in counted(conn).total["missing"] if item["code"] == "kept"]
    assert (item["harness"], item["count"], item["date"]) == ("claude", 14, "2026-10-16")
    settings.write_text(json.dumps({"cleanupPeriodDays": 45}))
    assert "kept" not in [item["code"] for item in counted(conn).total["missing"]]
    settings.write_text(json.dumps({"cleanupPeriodDays": "soon"}))
    [item] = [item for item in counted(conn).total["missing"] if item["code"] == "kept"]
    assert (item["count"], item["date"]) == (None, None)


def test_kept_reads_the_environments_account_when_several_are_listed(conn, roots, tmp_path):
    import moxi.config

    settings = roots["claude"].parent / "settings.json"
    settings.parent.mkdir(parents=True, exist_ok=True)
    settings.write_text(json.dumps({"cleanupPeriodDays": 14}))
    other = tmp_path / "claude-other"
    other.mkdir()
    (other / "settings.json").write_text(json.dumps({"cleanupPeriodDays": 45}))
    moxi.config.set_value("moxi", "accounts", [{
        "id": "other", "harness": "claude", "name": "Other", "home": str(other),
        "default": False}], by="test")
    assert [item.value for item in sessions.retention()
            if item.harness == "claude"] == [14, 45]
    lanes(conn, claude={"state": "online", "checked_at": NOW, "unreadable": []})
    [item] = [item for item in counted(conn).total["missing"] if item["code"] == "kept"]
    assert item["count"] == 14


def test_archived_counts_codex_rollouts_archived_in_the_window(conn, roots):
    archive = roots["codex"].parent / "archived_sessions"
    archive.mkdir(parents=True)
    for n, when in enumerate((START, START - 40 * 86_400)):
        path = archive / f"rollout-{n}.jsonl"
        path.write_text("{}\n")
        os.utime(path, (when, when))
    lanes(conn, codex={"state": "online", "checked_at": NOW, "unreadable": [],
                       "compressed_unread": []})
    found = counted(conn)
    assert [(item["code"], item["harness"], item["count"])
            for item in found.total["missing"] if item["code"] == "archived"] == [
        ("archived", "codex", 1)]
    lanes(conn, codex={"state": "absent", "checked_at": NOW})
    assert "archived" not in [item["code"] for item in counted(conn).total["missing"]]


# --- the command and the route ---------------------------------------------------------------

def test_the_command_prints_one_line_per_skill_and_its_json(roots, capsys):
    import time

    hour_ago = time.time() - 3600
    t = transcript(roots["claude"], start=hour_ago)
    t.user("review this")
    skill_call(t)
    t.write()
    t2 = transcript(roots["claude"], SESSION_B, project="-work-other", start=hour_ago)
    t2.user("review again")
    skill_call(t2, call_id="toolu_b1")
    t2.user("notes")
    skill_call(t2, "notes", OTHER_DIR, call_id="toolu_b2")
    t2.write()
    assert cli.main(["skills", "--utc"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0].split() == ["skill", "loads", "sessions", "last", "load"]
    assert out[1].split()[:3] == ["review", "2", "2"] and out[2].split()[:3] == [
        "notes", "1", "1"]
    assert "days in UTC" in out
    assert "every transcript in the last 30 days was read" in out
    assert cli.main(["skills", "--no-pass", "--json"]) == 0
    answer = json.loads(capsys.readouterr().out)
    assert set(answer) == {"tz", "days", "rows", "sessions", "harnesses", "complete",
                           "missing", "last_pass"}
    assert sorted((row["name"], row["loads"]) for row in answer["rows"]) == [
        ("notes", 1), ("review", 2)]
    assert answer["complete"] and answer["missing"] == []


def test_the_command_runs_the_pass_and_exits_75_when_it_cannot_wait(roots, monkeypatch,
                                                                     capsys):
    from moxi.files import LockTimeout

    def held(**_kw):
        raise LockTimeout(Path("index.lock"), 4242)

    monkeypatch.setattr(reports, "run_pass", held)
    assert cli.main(["skills"]) == 75
    assert "pid 4242" in capsys.readouterr().err


def test_the_command_names_what_was_not_read(capsys):
    assert cli.main(["skills", "--no-pass"]) == 0
    out = capsys.readouterr().out
    assert "no skill loads in the last 30 days" in out
    assert "not read: there is no index yet" in out
