"""Claude Code's skill loads (`skill_load`): each mechanism, outcomes and folders that come
in a later batch, what is not a load, and every path that writes a load's lines more than
once. The transcripts are written by hand in the shapes Claude Code 2.1.332 writes; every
id, name and path in them is made up."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from moxi_sessions import claude
from moxi_sessions.read import records, records_back, records_since
from moxi_sessions.shape import UNKNOWN, SkillLoad, to_json
from moxi_sessions.source import Source

SESSION = "00000000-0000-4000-8000-00000000aaaa"
FORK = "00000000-0000-4000-8000-00000000bbbb"
AGENT = "a0123456789abcdef"
TURN = "11111111-1111-4111-8111-111111111111"
TURN2 = "22222222-2222-4222-8222-222222222222"
SKILL_DIR = "/work/skills/review"
STAMP = "2026-11-20T10:00:00.000Z"
LOADS = {"skill_load"}


# --- the lines, in the shapes Claude Code writes ---------------------------------------------

def uid(n: int) -> str:
    return f"{n:08x}-0000-4000-8000-{n:012x}"


def prompt(text: str, *, uuid: str, turn: str = TURN, **extra) -> dict:
    return {"type": "user", "promptId": turn, "uuid": uuid, "timestamp": STAMP,
            "sessionId": SESSION, "message": {"role": "user", "content": text}, **extra}


def assistant(*blocks: dict, uuid: str, msg: str = "msg_01", **extra) -> dict:
    return {"type": "assistant", "uuid": uuid, "timestamp": STAMP, "sessionId": SESSION,
            "requestId": "req_" + msg, "message": {
                "id": msg, "role": "assistant", "model": "claude-model", "content": list(blocks),
                "usage": {"input_tokens": 1, "output_tokens": 1}}, **extra}


def skill_use(call_id: str, skill: str) -> dict:
    return {"type": "tool_use", "id": call_id, "name": "Skill", "input": {"skill": skill}}


def tool_use(call_id: str, name: str, tool_input: dict) -> dict:
    return {"type": "tool_use", "id": call_id, "name": name, "input": tool_input}


def result(call_id: str, skill: str, *, uuid: str, turn: str = TURN, **extra) -> dict:
    return {"type": "user", "promptId": turn, "uuid": uuid, "timestamp": STAMP,
            "sessionId": SESSION,
            "message": {"role": "user", "content": [{
                "type": "tool_result", "tool_use_id": call_id,
                "content": f"Launching skill: {skill}"}]},
            "toolUseResult": {"success": True, "commandName": skill}, **extra}


def failed(call_id: str, skill: str, *, uuid: str, turn: str = TURN) -> dict:
    return {"type": "user", "promptId": turn, "uuid": uuid, "timestamp": STAMP,
            "sessionId": SESSION,
            "message": {"role": "user", "content": [{
                "type": "tool_result", "tool_use_id": call_id, "is_error": True,
                "content": f"<tool_use_error>Unknown skill: {skill}</tool_use_error>"}]},
            "toolUseResult": f"Error: Unknown skill: {skill}"}


def placeholder(*call_ids: str, uuid: str, turn: str = TURN) -> dict:
    """A fork's directive line: every call of the rebuilt spawn line answered with a
    fixed placeholder, then the directive."""
    blocks = [{"type": "tool_result", "tool_use_id": c, "content": "Forked."}
              for c in call_ids]
    return {"type": "user", "promptId": turn, "uuid": uuid, "timestamp": STAMP,
            "sessionId": SESSION, "message": {"role": "user", "content": [
                *blocks, {"type": "text", "text": "Continue the work as the fork."}]}}


def meta(text: str, *, uuid: str, turn: str = TURN, source: str | None = None,
         **extra) -> dict:
    line = {"type": "user", "promptId": turn, "uuid": uuid, "timestamp": STAMP,
            "sessionId": SESSION, "isMeta": True, "turnCompanion": True,
            "message": {"role": "user", "content": [{"type": "text", "text": text}]}}
    if source is not None:
        line["sourceToolUseID"] = source
    return {**line, **extra}


def skill_text(skill_dir: str | None = SKILL_DIR) -> str:
    body = "# Review\n\nRead the diff first."
    return f"Base directory for this skill: {skill_dir}\n\n{body}" if skill_dir else body


def typed(name: str, *, uuid: str, turn: str = TURN, **extra) -> dict:
    return prompt(f"<command-message>{name}</command-message>\n"
                  f"<command-name>/{name}</command-name>", uuid=uuid, turn=turn, **extra)


def preload(name: str, *, uuid: str, skill_dir: str | None = SKILL_DIR,
            turn: str = TURN) -> dict:
    head = (f"<command-message>{name}</command-message>\n<command-name>{name}</command-name>\n"
            "<skill-format>true</skill-format>")
    line = meta(head, uuid=uuid, turn=turn, agentId=AGENT, isSidechain=True)
    line["message"]["content"].append({"type": "text", "text": skill_text(skill_dir)})
    return line


def attachment(kind: str, **fields) -> dict:
    return {"type": "attachment", "uuid": uid(900), "timestamp": STAMP, "sessionId": SESSION,
            "attachment": {"type": kind, **fields}}


def one_call(n: int = 1, *, skill: str = "review", skill_dir: str | None = SKILL_DIR,
             turn: str = TURN) -> list[dict]:
    """A whole `Skill` call: the prompt, the call, its result and its meta line."""
    call = f"toolu_{n:04d}"
    return [prompt("review this", uuid=uid(n * 10), turn=turn),
            assistant(skill_use(call, skill), uuid=uid(n * 10 + 1), msg=f"msg_{n:04d}"),
            result(call, skill, uuid=uid(n * 10 + 2), turn=turn),
            meta(skill_text(skill_dir), uuid=uid(n * 10 + 3), turn=turn, source=call)]


def write(path: Path, lines: list[dict]) -> Path:
    path.write_text("".join(json.dumps(line, separators=(",", ":")) + "\n" for line in lines))
    return path


def source(path: Path, *, session: str = SESSION, agent: str | None = None) -> Source:
    return Source("claude", str(path), session, agent)


def loads(path: Path, **kw) -> list[SkillLoad]:
    with records(source(path, **kw), kinds=LOADS) as read:
        return list(read)


def by_id(recs) -> dict:
    return {r.id: r for r in recs}


def cut_reads(tmp_path: Path, lines: list[dict], **kw) -> None:
    """Read the transcript in two batches cut at every line, and in one: each cut gives,
    taking the newest record of each load, what the whole read gives, and a load the
    whole read gives `final` comes `final` from the cut read too."""
    whole_path = write(tmp_path / "whole.jsonl", lines)
    whole = [to_json(r) for r in loads(whole_path, **kw)]
    for cut in range(len(lines) + 1):
        path = write(tmp_path / f"cut{cut}.jsonl", lines[:cut])
        first = records_since(source(path, **kw), kinds=LOADS)
        write(path, lines)
        second = records_since(source(path, **kw), first.cursor, kinds=LOADS)
        assert not second.reset
        newest: dict = {}
        for record in (*first.records, *second.records):
            newest[(record.id, record.at["offset"])] = to_json(record)
        assert sorted(newest.values(), key=json.dumps) == sorted(whole, key=json.dumps), cut


# --- each mechanism ----------------------------------------------------------------------------

def test_a_skill_call_is_a_load_with_its_dir_and_outcome(tmp_path):
    path = write(tmp_path / "s.jsonl", one_call())
    [load] = loads(path)
    assert (load.harness, load.via, load.id, load.name, load.dir) == (
        "claude", "skill", "toolu_0001", "review", SKILL_DIR)
    assert (load.ok, load.final, load.copy, load.why) == (True, True, False, None)
    assert (load.turn_id, load.agent_id, load.session_id) == (TURN, None, SESSION)
    assert load.at == {"line": 2, "offset": len(path.read_bytes().split(b"\n")[0]) + 1}
    assert load.time == claude.parse_timestamp(STAMP)


def test_a_plugin_skill_keeps_its_prefix_and_a_leading_slash_is_dropped(tmp_path):
    lines = one_call(1, skill="/kit:review") + one_call(2, skill="kit:audit", turn=TURN2)
    assert [(r.name, r.id) for r in loads(write(tmp_path / "s.jsonl", lines))] == [
        ("kit:review", "toolu_0001"), ("kit:audit", "toolu_0002")]


def test_a_skill_with_no_files_has_no_dir(tmp_path):
    [load] = loads(write(tmp_path / "s.jsonl", one_call(skill_dir=None)))
    assert (load.dir, load.ok, load.final) == (None, True, True)


def test_a_failed_call_is_handed_failed_and_final(tmp_path):
    lines = [prompt("go", uuid=uid(1)),
             assistant(skill_use("toolu_x", "nosuch"), uuid=uid(2)),
             failed("toolu_x", "nosuch", uuid=uid(3))]
    [load] = loads(write(tmp_path / "s.jsonl", lines))
    assert (load.ok, load.final, load.dir, load.name) == (False, True, None, "nosuch")


def test_a_call_with_no_result_yet_comes_unfinished(tmp_path):
    [load] = loads(write(tmp_path / "s.jsonl", one_call()[:2]))
    assert (load.ok, load.final, load.dir) == (None, False, None)


def test_outcome_and_dir_come_in_a_later_batch(tmp_path):
    lines = one_call()
    path = write(tmp_path / "s.jsonl", lines[:2])
    first = records_since(source(path), kinds=LOADS)
    assert [(r.final, r.ok, r.dir) for r in first.records] == [(False, None, None)]
    write(path, lines[:3])
    second = records_since(source(path), first.cursor, kinds=LOADS)
    assert second.records == ()                    # the result alone settles a success not
    write(path, lines)
    third = records_since(source(path), second.cursor, kinds=LOADS)
    assert [(r.id, r.final, r.ok, r.dir) for r in third.records] == [
        ("toolu_0001", True, True, SKILL_DIR)]
    assert third.records[0].at == first.records[0].at


def test_every_cut_of_a_call_gives_what_the_whole_read_gives(tmp_path):
    lines = (one_call(1) + one_call(2, turn=TURN2, skill_dir=None)
             + [assistant(skill_use("toolu_f", "gone"), uuid=uid(70)),
                failed("toolu_f", "gone", uuid=uid(71), turn=TURN2)])
    cut_reads(tmp_path, lines)


def test_a_typed_skill_is_a_load_identified_by_its_meta_lineage(tmp_path):
    meta_uuid = uid(3)
    lines = [typed("review", uuid=uid(2)), meta(skill_text(), uuid=meta_uuid)]
    [load] = loads(write(tmp_path / "s.jsonl", lines))
    assert (load.via, load.name, load.dir, load.id) == (
        "typed", "review", SKILL_DIR, meta_uuid[:24])
    assert (load.ok, load.final, load.turn_id) == (True, True, TURN)
    cut_reads(tmp_path, lines)


def test_a_typed_command_that_runs_here_is_no_load(tmp_path):
    lines = [typed("model", uuid=uid(2)),
             prompt("<local-command-stdout>Set model</local-command-stdout>", uuid=uid(3)),
             meta("<local-command-caveat>Caveat: the messages below were made by "
                  "local commands.</local-command-caveat>", uuid=uid(4))]
    assert loads(write(tmp_path / "s.jsonl", lines)) == []


def test_a_typed_meta_line_in_another_turn_is_no_load(tmp_path):
    lines = [typed("review", uuid=uid(2)),
             meta(skill_text(), uuid=uid(3), turn=TURN2)]
    assert loads(write(tmp_path / "s.jsonl", lines)) == []


def test_a_preload_is_a_load_of_the_subagent(tmp_path):
    lines = [preload("review", uuid=uid(5)),
             prompt("do the review", uuid=uid(6), agentId=AGENT, isSidechain=True)]
    path = write(tmp_path / "agent-a0123456789abcdef.jsonl", lines)
    [load] = loads(path, agent=AGENT)
    assert (load.via, load.name, load.dir, load.id, load.agent_id) == (
        "preload", "review", SKILL_DIR, uid(5)[:24], AGENT)
    assert (load.ok, load.final) == (True, True)
    cut_reads(tmp_path, lines, agent=AGENT)


# --- what is not a load ------------------------------------------------------------------------

def test_what_is_not_a_load(tmp_path):
    lines = [
        prompt("look at the skill", uuid=uid(1)),
        # a plain read of a placed SKILL.md, outside every skill mechanism
        assistant(tool_use("toolu_r", "Read", {"file_path": SKILL_DIR + "/SKILL.md"}),
                  uuid=uid(2)),
        {**result("toolu_r", "x", uuid=uid(3)), "toolUseResult": {"type": "text"}},
        # the listing of skills, skills found in a folder, and skills restored after a
        # compaction
        attachment("skill_listing", content="- review: Read the diff first."),
        attachment("dynamic_skill", skillDir=SKILL_DIR, skillNames=["review"]),
        attachment("invoked_skills", skills=[{"name": "review", "path": SKILL_DIR,
                                              "content": skill_text()}]),
        # a meta line no mechanism wrote
        meta(skill_text(), uuid=uid(4)),
        # a meta line answering a call that is not a Skill call
        meta(skill_text(), uuid=uid(5), source="toolu_r"),
    ]
    assert loads(write(tmp_path / "s.jsonl", lines)) == []


def test_only_a_caller_that_names_the_kind_gets_loads(tmp_path):
    path = write(tmp_path / "s.jsonl", one_call())
    with records(source(path)) as read:
        assert not [r for r in read if r.kind == "skill_load"]
    with records(source(path), kinds={"request", "skill_load"}) as read:
        assert sorted(r.kind for r in read) == ["request", "skill_load"]
    batch = records_since(source(path))
    assert not [r for r in batch.records if r.kind == "skill_load"]
    with records_back(source(path)) as back:
        assert not [r for r in back if r.kind == "skill_load"]


def test_the_byte_filter_skips_no_line_a_load_needs(tmp_path):
    """The filtered read gives the loads a read that decodes every line gives."""
    lines = (one_call(1) + [typed("review", uuid=uid(40), turn=TURN2),
                            meta(skill_text(None), uuid=uid(41), turn=TURN2)]
             + [prompt("x", uuid=uid(50)), {"type": "fork-context-ref", "agentId": AGENT}])
    path = write(tmp_path / "s.jsonl", lines)
    mapper = claude.Mapper(session_id=SESSION, kinds=LOADS)
    every = []
    offset = 0
    for number, raw in enumerate(path.read_bytes().splitlines(keepends=True), start=1):
        every.extend(mapper.feed(raw, line=number, offset=offset))
        offset += len(raw)
    every.extend(mapper.finish())
    assert [to_json(r) for r in loads(path)] == [
        to_json(r) for r in every if r.kind == "skill_load"]
    assert len([r for r in every if r.kind == "skill_load"]) == 2


def test_a_cursor_read_without_loads_starts_over_for_them(tmp_path):
    path = write(tmp_path / "s.jsonl", one_call()[:2])
    plain = records_since(source(path), kinds={"request"})
    write(path, one_call())
    batch = records_since(source(path), plain.cursor, kinds={"request", "skill_load"})
    assert batch.reset
    assert [r.id for r in batch.records if r.kind == "skill_load"] == ["toolu_0001"]


def test_the_backward_read_gives_the_forward_loads_newest_first(tmp_path):
    lines = one_call(1) + one_call(2, turn=TURN2)
    path = write(tmp_path / "s.jsonl", lines)
    forward = loads(path)
    with records_back(source(path), kinds=LOADS) as back:
        assert [to_json(r) for r in back] == [to_json(r) for r in reversed(forward)]
    with records_back(source(path), kinds={"request", "skill_load"}) as back:
        got = [(r.kind, r.at["offset"]) for r in back]
    assert [k for k, _ in got] == ["skill_load", "request", "skill_load", "request"]
    assert [o for _, o in got] == sorted((o for _, o in got), reverse=True)


# --- copies ------------------------------------------------------------------------------------

def test_a_forked_resume_keeps_every_id_and_marks_no_copy(tmp_path):
    lines = one_call(1) + [typed("audit", uuid=uid(40), turn=TURN2),
                           meta(skill_text(), uuid=uid(41), turn=TURN2)]
    original = loads(write(tmp_path / "a.jsonl", lines))
    # The copy takes the new session and the new run's prompt id; nothing else changes.
    copied = [{**line, "sessionId": FORK,
               **({"promptId": "33333333-3333-4333-8333-333333333333"}
                  if "promptId" in line else {})} for line in lines]
    forked = loads(write(tmp_path / "b.jsonl", copied), session=FORK)
    assert [r.id for r in forked] == [r.id for r in original] == ["toolu_0001", uid(41)[:24]]
    assert [r.copy for r in forked] == [False, False]
    assert {r.session_id for r in forked} == {FORK}


def test_a_teleport_keeps_every_id_and_marks_no_copy(tmp_path):
    lines = one_call(1)
    head = {"type": "derived-from", "via": "teleport", "sessionIds": [SESSION],
            "timestamp": STAMP}
    teleported = [head, *({**line, "sessionId": FORK} for line in lines)]
    [load] = loads(write(tmp_path / "t.jsonl", teleported), session=FORK)
    assert (load.id, load.copy, load.final, load.dir) == ("toolu_0001", False, True, SKILL_DIR)


def test_a_branch_keeps_every_id_and_marks_each_copy(tmp_path):
    lines = one_call(1) + [typed("audit", uuid=uid(40), turn=TURN2),
                           meta(skill_text(), uuid=uid(41), turn=TURN2)]
    original = loads(write(tmp_path / "a.jsonl", lines))
    branched = [{**line, "sessionId": FORK, "sessionKind": "branch",
                 "forkedFrom": {"sessionId": SESSION, "messageUuid": line["uuid"]}}
                for line in lines]
    branch = branched + one_call(5, skill="audit", turn=TURN2)
    copied = loads(write(tmp_path / "b.jsonl", branch), session=FORK)
    assert [(r.id, r.copy) for r in copied] == [
        ("toolu_0001", True), (uid(41)[:24], True), ("toolu_0005", False)]
    assert [r.id for r in copied[:2]] == [r.id for r in original]
    cut_reads(tmp_path, branch, session=FORK)


def test_a_fork_subagents_rebuilt_spawn_line_gives_no_load(tmp_path):
    """A fork of the main agent: its file opens with a pointer to the parent's history,
    then the parent's spawning line rebuilt under a new uuid (a Skill call beside the
    Agent call), then the directive answering both with a placeholder."""
    lines = [
        {"type": "fork-context-ref", "agentId": AGENT, "parentSessionId": SESSION,
         "parentLastUuid": uid(1), "contextLength": 12},
        assistant(skill_use("toolu_parent", "review"),
                  tool_use("toolu_agent", "Agent", {"prompt": "fork"}),
                  uuid=uid(2), msg="msg_parent", agentId=AGENT, isSidechain=True),
        {**placeholder("toolu_parent", "toolu_agent", uuid=uid(3)), "agentId": AGENT},
        assistant(skill_use("toolu_own", "audit"), uuid=uid(4), msg="msg_own",
                  agentId=AGENT, isSidechain=True),
        {**result("toolu_own", "audit", uuid=uid(5)), "agentId": AGENT},
        {**meta(skill_text(), uuid=uid(6), source="toolu_own"), "agentId": AGENT},
    ]
    got = loads(write(tmp_path / "agent-a0123456789abcdef.jsonl", lines), agent=AGENT)
    assert [(r.id, r.agent_id, r.final) for r in got] == [("toolu_own", AGENT, True)]
    cut_reads(tmp_path, lines, agent=AGENT)


def test_a_fork_made_inside_a_subagent(tmp_path):
    """No pointer: the context copied whole, ids kept, under the new agent id. A Skill
    call on the copied spawning line never gets its outcome here (the placeholder
    settles nothing), so it stays unfinished; the rebuilt line repeats its ids and is
    skipped."""
    copied = [
        *({**line, "agentId": AGENT, "isSidechain": True} for line in one_call(1)),
        assistant(skill_use("toolu_spawn", "audit"),
                  tool_use("toolu_agent", "Agent", {"prompt": "fork"}),
                  uuid=uid(30), msg="msg_spawn", agentId=AGENT, isSidechain=True),
    ]
    rebuilt = [
        assistant(skill_use("toolu_spawn", "audit"),
                  tool_use("toolu_agent", "Agent", {"prompt": "fork"}),
                  uuid=uid(31), msg="msg_spawn", agentId=AGENT, isSidechain=True),
        {**placeholder("toolu_spawn", "toolu_agent", uuid=uid(32)), "agentId": AGENT},
    ]
    lines = copied + rebuilt
    got = loads(write(tmp_path / "agent-a0123456789abcdef.jsonl", lines), agent=AGENT)
    assert [(r.id, r.final, r.ok, r.dir, r.agent_id, r.copy) for r in got] == [
        ("toolu_0001", True, True, SKILL_DIR, AGENT, False),
        ("toolu_spawn", False, None, None, AGENT, False)]
    assert got[1].at["line"] == len(copied)            # the copied line, not the rebuilt
    cut_reads(tmp_path, lines, agent=AGENT)


def restored(line: dict, n: int) -> dict:
    """A row stored again after a rewind: a new uuid built from its lineage id plus 12
    random hex characters, `sentAsUuid` dropped; content, turn and time kept."""
    out = {k: v for k, v in line.items() if k != "sentAsUuid"}
    out["uuid"] = claude.lineage_id(line) + f"{n:012x}"
    return out


BOUNDARY = {"type": "system", "subtype": "compact_boundary", "uuid": uid(800),
            "timestamp": STAMP, "compactMetadata": {"trigger": "auto", "preTokens": 9}}


def test_a_turn_restore_of_a_typed_load_keeps_its_lineage(tmp_path):
    turn = [typed("review", uuid=uid(2)), meta(skill_text(), uuid=uid(3))]
    lines = [*turn, BOUNDARY, *(restored(line, 0xabc + i) for i, line in enumerate(turn))]
    got = loads(write(tmp_path / "s.jsonl", lines))
    assert [r.id for r in got] == [uid(3)[:24]] * 2      # one load, written twice
    assert got[0].at != got[1].at
    cut_reads(tmp_path, lines)


def test_a_prompt_restore_and_a_turn_restore_of_it_keep_the_lineage(tmp_path):
    first = meta(skill_text(), uuid=uid(3))
    anew = {**first, "uuid": uid(77), "sentAsUuid": uid(3)}   # stored anew, old in sentAsUuid
    again = restored(anew, 0xdef)                             # then a turn re-store of it
    assert "sentAsUuid" not in again and again["uuid"].startswith(uid(3)[:24])
    lines = [typed("review", uuid=uid(2)), first, BOUNDARY,
             typed("review", uuid=uid(76)), anew, BOUNDARY,
             typed("review", uuid=uid(78)), again]
    got = loads(write(tmp_path / "s.jsonl", lines))
    assert [r.id for r in got] == [uid(3)[:24]] * 3
    cut_reads(tmp_path, lines)


def test_a_restored_skill_call_counts_once(tmp_path):
    """A rewind can store again rows holding an earlier turn's Skill call, its result and
    its meta line. The call repeats a tool_use id the file already holds, so it is
    skipped; the repeated result and meta line settle nothing."""
    turn = one_call(1)
    lines = [*turn, BOUNDARY, *(restored(line, 0x100 + i) for i, line in enumerate(turn))]
    got = loads(write(tmp_path / "s.jsonl", lines))
    assert [(r.id, r.final, r.dir, r.at["line"]) for r in got] == [
        ("toolu_0001", True, SKILL_DIR, 2)]
    cut_reads(tmp_path, lines)


def test_unknown_fields_stay_unknown(tmp_path):
    line = assistant(skill_use("toolu_1", "review"), uuid=uid(1))
    del line["timestamp"], line["sessionId"]
    [load] = loads(write(tmp_path / "s.jsonl", [line]), session=None)
    assert load.time is UNKNOWN and load.session_id is UNKNOWN and load.turn_id is UNKNOWN


@pytest.mark.parametrize("skill_dir", ["C:\\work\\skills\\review", "/work/skills/review/"])
def test_the_dir_is_served_as_written(tmp_path, skill_dir):
    [load] = loads(write(tmp_path / "s.jsonl", one_call(skill_dir=skill_dir)))
    assert load.dir == skill_dir
