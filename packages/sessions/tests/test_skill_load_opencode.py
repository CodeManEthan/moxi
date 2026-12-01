"""OpenCode 1.18.34 skill loads from `skill` tool parts, including changed parts and
the identity a fork keeps while replacing its message and part ids."""

from __future__ import annotations

import json

from moxi_sessions.read import records, records_back, records_since
from moxi_sessions.source import Source
from moxi_sessions.testing import OpenCodeDb

SKILL_DIR = "/work/skills/review"
LOADS = {"skill_load"}


def source(db: OpenCodeDb, session_id: str) -> Source:
    return Source("opencode", str(db.path), session_id)


def skill(db: OpenCodeDb, *, status: str = "completed", metadata: dict | None = None,
          output: str | None = "loaded", call_id: str = "call-skill",
          parent: str | None = None, message_at: float | None = None,
          part_at: float | None = None):
    session = db.session(parent=parent)
    prompt = session.user()
    answer = session.assistant(parent=prompt.id, at=message_at)
    part = answer.tool("skill", {"name": "review"}, output=output, status=status,
                       metadata=metadata, call_id=call_id, at=part_at)
    return session, answer, part


def loads(db: OpenCodeDb, session_id: str):
    with records(source(db, session_id), kinds=LOADS) as read:
        return list(read)


def test_a_completed_skill_tool_is_a_load_with_its_metadata_dir(tmp_path):
    db = OpenCodeDb(tmp_path)
    session, answer, part = skill(db, metadata={"name": "review", "dir": SKILL_DIR})
    db.write()
    [load] = loads(db, session.id)
    created = db.rows["message"][answer.id]["time_created"]
    assert (load.via, load.name, load.dir, load.id) == (
        "skill", "review", SKILL_DIR, f"call-skill:{created}")
    assert (load.ok, load.final, load.copy, load.why) == (True, True, False, None)
    assert (load.turn_id, load.session_id, load.agent_id) == (
        answer.data["parentID"], session.id, None)
    assert load.at == {"table": "part", "id": part}


def test_an_error_is_failed_and_a_running_part_is_unfinished_then_replaced(tmp_path):
    db = OpenCodeDb(tmp_path)
    failed, _, _ = skill(db, status="error", output=None)
    running, running_answer, part = skill(
        db, status="running", output=None, call_id="call-running")
    db.write()
    [failure] = loads(db, failed.id)
    assert (failure.ok, failure.final) == (False, True)

    first = records_since(source(db, running.id), kinds=LOADS)
    assert [(load.id, load.ok, load.final) for load in first.records] == [
        (first.records[0].id, None, False)]
    pdata = json.loads(db.rows["part"][part]["data"])
    state = {**pdata["state"], "status": "completed", "output": "loaded",
             "metadata": {"dir": SKILL_DIR}}
    running_answer.update_part(part, {"state": state})
    db.write()
    second = records_since(source(db, running.id), first.cursor, kinds=LOADS)
    assert [(load.id, load.ok, load.final, load.dir) for load in second.records] == [
        (first.records[0].id, True, True, SKILL_DIR)]


def test_directory_fallbacks_and_relative_directories(tmp_path):
    db = OpenCodeDb(tmp_path)
    output_session, _, _ = skill(
        db, metadata={}, output=f"Base directory for this skill: {SKILL_DIR}\n\n# Review")
    relative_session, _, _ = skill(
        db, metadata={"dir": "skills/review"}, call_id="call-relative")
    db.write()
    assert loads(db, output_session.id)[0].dir == SKILL_DIR
    assert loads(db, relative_session.id)[0].dir is None


def test_a_child_session_names_its_agent(tmp_path):
    db = OpenCodeDb(tmp_path)
    parent = db.session()
    child, _, _ = skill(db, parent=parent.id, metadata={"dir": SKILL_DIR})
    db.write()
    [load] = loads(db, child.id)
    assert (load.agent_id, load.session_id) == (child.id, child.id)


def test_a_fork_copy_keeps_the_load_id_with_new_message_and_part_ids(tmp_path):
    db = OpenCodeDb(tmp_path)
    original, original_message, original_part = skill(
        db, metadata={"dir": SKILL_DIR}, message_at=1_800_000_000,
        part_at=1_800_000_001)
    copied, copied_message, copied_part = skill(
        db, metadata={"dir": SKILL_DIR}, message_at=1_800_000_000,
        part_at=1_800_000_002)
    db.write()
    first, second = loads(db, original.id)[0], loads(db, copied.id)[0]
    assert original_message.id != copied_message.id and original_part != copied_part
    assert first.id == second.id
    assert not first.copy and not second.copy


def test_only_the_skill_tool_and_a_caller_naming_the_kind_get_loads(tmp_path):
    db = OpenCodeDb(tmp_path)
    session, answer, _ = skill(db, metadata={"dir": SKILL_DIR})
    answer.tool("read", {"filePath": "/work/skills/other/SKILL.md"})
    db.write()
    with records(source(db, session.id)) as read:
        assert not [record for record in read if record.kind == "skill_load"]
    assert len(loads(db, session.id)) == 1
    with records_back(source(db, session.id), kinds=LOADS) as back:
        assert [record.name for record in back] == ["review"]
