"""Codex 0.153.0 skill loads: injected skills, listed file reads, `skills.read`,
fork history, carried spawn history, and compacted replacement history."""

from __future__ import annotations

import json

from moxi_sessions import codex
from moxi_sessions.read import _decode, records, records_back, records_since
from moxi_sessions.shape import SkillLoad
from moxi_sessions.source import Source
from moxi_sessions.testing import CodexRollout

THREAD = "00000000-0000-4000-8000-00000000aaa1"
SOURCE_THREAD = "00000000-0000-4000-8000-00000000aaa2"
FORK_THREAD = "00000000-0000-4000-8000-00000000aaa3"
SKILL_FILE = "/work/skills/review/SKILL.md"
SKILL_DIR = "/work/skills/review"
LOADS = {"skill_load"}


def source(rollout: CodexRollout) -> Source:
    return Source("codex", str(rollout.path), rollout.thread_id)


def skill_list() -> str:
    return """<skills_instructions>
## Skills

### Skill roots
- `r0` = `/work/skills`

### Available skills
- review: Read a change carefully. (file: r0/review/SKILL.md)
</skills_instructions>"""


def listed(rollout: CodexRollout) -> int:
    return rollout.user(skill_list(), role="developer", kinds=["host_skills.instructions"])


def command(rollout: CodexRollout, *, item_id: str | None = "exec-read",
            path: str = SKILL_FILE, parsed: str = "read",
            status: str = "completed", cwd: str = "file:///work/project") -> int:
    item = {"type": "CommandExecution", "command": f"sed -n 1,40p {path}",
            "cwd": cwd, "status": status,
            "parsed_cmd": [{"type": parsed, "cmd": f"sed -n 1,40p {path}",
                            "name": "sed", "path": path}]}
    if item_id is not None:
        item["id"] = item_id
    return rollout.event("item_completed", thread_id=rollout.thread_id,
                         turn_id=rollout.turn_id, item=item)


def loads(rollout: CodexRollout) -> list[SkillLoad]:
    with records(source(rollout), kinds=LOADS) as read:
        return list(read)


def test_a_listed_read_is_a_load_and_an_unlisted_read_is_not(tmp_path):
    rollout = CodexRollout(tmp_path, thread_id=THREAD)
    rollout.turn()
    listed(rollout)
    command(rollout)
    command(rollout, item_id="exec-other", path="/work/skills/other/SKILL.md")
    [load] = loads_after_write(rollout)
    assert (load.via, load.id, load.name, load.dir) == (
        "listed_read", "exec-read", "review", SKILL_DIR)
    assert (load.ok, load.final, load.copy, load.why) == (True, True, False, None)
    assert (load.turn_id, load.session_id, load.agent_id) == (
        rollout.turn_id, THREAD, None)


def test_relative_reads_are_joined_to_the_command_cwd_and_failures_are_kept(tmp_path):
    rollout = CodexRollout(tmp_path, thread_id=THREAD)
    rollout.turn()
    listed(rollout)
    command(rollout, path="../skills/review/SKILL.md", status="failed")
    [load] = loads_after_write(rollout)
    assert (load.name, load.dir, load.ok, load.final) == (
        "review", SKILL_DIR, False, True)


def test_two_reads_in_one_command_get_stable_distinct_ids(tmp_path):
    rollout = CodexRollout(tmp_path, thread_id=THREAD)
    rollout.turn()
    text = skill_list().replace(
        "</skills_instructions>",
        "- audit: Check the result. (file: r0/audit/SKILL.md)\n"
        "</skills_instructions>")
    rollout.user(text, role="developer", kinds=["host_skills.instructions"])
    item = {"type": "CommandExecution", "id": "exec-both", "command": "read both",
            "cwd": "file:///work/project", "status": "completed",
            "parsed_cmd": [
                {"type": "read", "cmd": "read review", "name": "sed",
                 "path": SKILL_FILE},
                {"type": "read", "cmd": "read audit", "name": "sed",
                 "path": "/work/skills/audit/SKILL.md"}]}
    rollout.event("item_completed", thread_id=rollout.thread_id,
                  turn_id=rollout.turn_id, item=item)
    assert [(load.name, load.id) for load in loads_after_write(rollout)] == [
        ("review", "exec-both"), ("audit", "exec-both:2")]


def test_the_skill_list_is_carried_across_a_cursor(tmp_path):
    rollout = CodexRollout(tmp_path, thread_id=THREAD)
    rollout.turn()
    listed(rollout)
    rollout.write()
    first = records_since(source(rollout), kinds=LOADS)
    assert first.records == ()
    command(rollout)
    rollout.flush()
    second = records_since(source(rollout), first.cursor, kinds=LOADS)
    assert not second.reset
    assert [(load.name, load.id) for load in second.records] == [
        ("review", "exec-read")]


def test_an_unparsed_named_read_and_a_read_without_a_list_are_unsure(tmp_path):
    rollout = CodexRollout(tmp_path, thread_id=THREAD)
    rollout.turn()
    listed(rollout)
    command(rollout, parsed="unknown")
    first = loads_after_write(rollout)
    assert [(load.via, load.name, load.dir, load.why) for load in first] == [
        ("unsure", "review", SKILL_DIR, "unparsed")]

    no_list = CodexRollout(tmp_path, thread_id=SOURCE_THREAD)
    no_list.turn()
    command(no_list)
    second = loads_after_write(no_list)
    assert [(load.via, load.name, load.dir, load.why) for load in second] == [
        ("unsure", None, SKILL_DIR, "no_list")]


def test_an_injected_skill_uses_the_message_id_and_fragment_path(tmp_path):
    rollout = CodexRollout(tmp_path, thread_id=THREAD)
    rollout.turn()
    rollout.user(
        f"<skill>\n<name>review</name>\n<path>{SKILL_FILE}</path>\n"
        "<resource_access>local</resource_access>\n</skill>",
        kinds=["skills.selected_skill_instructions"])
    [load] = loads_after_write(rollout)
    assert (load.via, load.name, load.dir, load.id, load.ok) == (
        "injected", "review", SKILL_DIR, "msg_0002", True)


def test_skills_read_is_unfinished_then_settled_by_its_output(tmp_path):
    rollout = CodexRollout(tmp_path, thread_id=THREAD)
    rollout.turn()
    call_id = rollout.tool_call("skills.read", {"package": "cloud-review"},
                                kind="function_call", call_id="call-skill")
    rollout.write()
    first = records_since(source(rollout), kinds=LOADS)
    assert [(load.via, load.id, load.name, load.ok, load.final)
            for load in first.records] == [
                ("skills_read", "call-skill", "cloud-review", None, False)]

    rollout.tool_output(call_id, {"success": True})
    rollout.flush()
    second = records_since(source(rollout), first.cursor, kinds=LOADS)
    assert not second.reset
    assert [(load.id, load.ok, load.final) for load in second.records] == [
        ("call-skill", True, True)]


def test_spawned_history_gives_no_load_but_its_list_is_state(tmp_path):
    rollout = CodexRollout(
        tmp_path, thread_id=THREAD,
        meta_fields={"subagent_history_start_ordinal": 5})
    rollout.turn()
    listed(rollout)                  # ordinal 3, carried state
    command(rollout, item_id="exec-carried")
    command(rollout, item_id="exec-own")
    assert [load.id for load in loads_after_write(rollout)] == ["exec-own"]


def test_a_paginated_fork_uses_the_source_threads_list(tmp_path):
    original = CodexRollout(tmp_path, thread_id=SOURCE_THREAD)
    original.turn()
    listed(original)
    original.write()
    end = len(original.lines)

    fork = CodexRollout(
        tmp_path, thread_id=FORK_THREAD,
        meta_fields={
            "forked_from_id": SOURCE_THREAD,
            "forked_from_ordinal_exclusive": end,
            "history_base": {"thread_id": SOURCE_THREAD,
                             "end_ordinal_exclusive": end,
                             "end_byte_offset": original.path.stat().st_size},
        })
    fork.turn()
    command(fork)
    [load] = loads_after_write(fork)
    assert (load.name, load.dir, load.id) == ("review", SKILL_DIR, "exec-read")


def test_a_legacy_fork_keeps_ids_and_leaves_an_idless_copy_unsure(tmp_path):
    rollout = CodexRollout(
        tmp_path, thread_id=THREAD, history_mode="legacy",
        meta_fields={"forked_from_id": SOURCE_THREAD})
    rollout.turn()
    listed(rollout)
    command(rollout, item_id="exec-kept")
    command(rollout, item_id=None)
    found = loads_after_write(rollout)
    assert [(load.id, load.via, load.why) for load in found] == [
        ("exec-kept", "listed_read", None), ("line:6", "unsure", "no_id")]


def test_compacted_replacement_history_is_not_read_again(tmp_path):
    rollout = CodexRollout(tmp_path, thread_id=THREAD)
    rollout.turn()
    text = (f"<skill><name>review</name><path>{SKILL_FILE}</path>"
            "<resource_access>local</resource_access></skill>")
    rollout.user(text, kinds=["skills.selected_skill_instructions"])
    repeated = {
        "type": "response_item",
        "payload": {"type": "message", "id": "msg_0002", "role": "user",
                    "content": [{"type": "input_text", "text": text}],
                    "internal_chat_message_metadata_passthrough": {
                        "content_item_kinds": ["skills.selected_skill_instructions"]}}}
    rollout.line("compacted", {"message": "summary",
                               "replacement_history": [repeated], "window_number": 1})
    assert [load.id for load in loads_after_write(rollout)] == ["msg_0002"]


def test_loads_require_the_named_kind_and_work_in_backward_reads(tmp_path):
    rollout = CodexRollout(tmp_path, thread_id=THREAD)
    rollout.turn()
    listed(rollout)
    command(rollout)
    rollout.write()
    with records(source(rollout)) as read:
        assert not [record for record in read if record.kind == "skill_load"]
    assert not [record for record in records_since(source(rollout)).records
                if record.kind == "skill_load"]
    with records_back(source(rollout), kinds=LOADS) as back:
        assert [record.id for record in back] == ["exec-read"]


def test_plugin_skill_names_with_colons_are_parsed_and_matched(tmp_path):
    rollout = CodexRollout(tmp_path, thread_id=THREAD)
    rollout.turn()
    text = """<skills_instructions>
### Skill roots
- `r0` = `/work/skills`

### Available skills
- review: Read a change carefully. (file: r0/review/SKILL.md)
- pages:write-page: Write a page: draft and check. (file: r0/write-page/SKILL.md)
</skills_instructions>"""
    rollout.user(text, role="developer", kinds=["host_skills.instructions"])
    command(rollout, item_id="exec-review", path="/work/skills/review/SKILL.md")
    command(rollout, item_id="exec-plugin", path="/work/skills/write-page/SKILL.md")
    found = loads_after_write(rollout)
    assert [(load.via, load.id, load.name, load.dir) for load in found] == [
        ("listed_read", "exec-review", "review", "/work/skills/review"),
        ("listed_read", "exec-plugin", "pages:write-page", "/work/skills/write-page"),
    ]


def test_skill_names_with_spaces_are_parsed_and_matched(tmp_path):
    rollout = CodexRollout(tmp_path, thread_id=THREAD)
    rollout.turn()
    text = """<skills_instructions>
### Skill roots
- `r0` = `/work/skills`

### Available skills
- review: Read a change carefully. (file: r0/review/SKILL.md)
- pages:write-page: Write a page: draft and check. (file: r0/write-page/SKILL.md)
- my spaced skill: A skill with a space in its name: still one entry. (file: r0/spaced/SKILL.md)
</skills_instructions>"""
    rollout.user(text, role="developer", kinds=["host_skills.instructions"])
    command(rollout, item_id="exec-plugin", path="/work/skills/write-page/SKILL.md")
    command(rollout, item_id="exec-spaced", path="/work/skills/spaced/SKILL.md")
    found = loads_after_write(rollout)
    assert [(load.via, load.id, load.name, load.dir) for load in found] == [
        ("listed_read", "exec-plugin", "pages:write-page", "/work/skills/write-page"),
        ("listed_read", "exec-spaced", "my spaced skill", "/work/skills/spaced"),
    ]


def test_namespaced_skills_read_is_matched_through_the_byte_filter(tmp_path):
    rollout = CodexRollout(tmp_path, thread_id=THREAD)
    rollout.turn()
    call_line = rollout.item(
        "function_call", id="fc_call-ns", name="read", namespace="skills",
        arguments=json.dumps({"package": "cloud-review"}), call_id="call-ns")
    assert codex.needs_decode((rollout.lines[call_line - 1] + "\n").encode(), LOADS)
    rollout.write()

    first = records_since(source(rollout), kinds=LOADS)
    assert [(load.via, load.id, load.name, load.ok, load.final)
            for load in first.records] == [
                ("skills_read", "call-ns", "cloud-review", None, False)]

    rollout.tool_output("call-ns", {"success": True}, kind="function_call_output")
    rollout.flush()
    second = records_since(source(rollout), first.cursor, kinds=LOADS)
    assert not second.reset
    assert [(load.id, load.ok, load.final) for load in second.records] == [
        ("call-ns", True, True)]


def test_reads_without_skill_loads_skip_list_tracking_and_double_decode(
        tmp_path, monkeypatch):
    rollout = CodexRollout(tmp_path, thread_id=THREAD)
    rollout.turn()
    list_line = listed(rollout)
    command(rollout)
    rollout.request()
    rollout.write()

    list_raw = (rollout.lines[list_line - 1] + "\n").encode()
    assert not codex.needs_decode(list_raw, {"request"})

    without_loads = records_since(source(rollout), kinds={"request"})
    cursor_state = _decode(without_loads.cursor)["state"]
    assert "skills" not in cursor_state and "skills_known" not in cursor_state
    assert "loads_tracked" not in cursor_state

    with_loads = records_since(source(rollout), without_loads.cursor, kinds=LOADS)
    assert with_loads.reset
    assert [(load.name, load.id) for load in with_loads.records] == [
        ("review", "exec-read")]

    real_decode = codex.decode
    calls = 0

    def counted_decode(raw):
        nonlocal calls
        calls += 1
        return real_decode(raw)

    monkeypatch.setattr(codex, "decode", counted_decode)
    with records(source(rollout), kinds=None) as read:
        list(read)
    assert calls == len(rollout.lines)

    calls = 0
    with records(source(rollout), kinds=LOADS) as read:
        found = list(read)
    assert [(load.name, load.id) for load in found] == [("review", "exec-read")]
    decoded_by_filter = sum(
        1 for line in rollout.lines
        if codex.needs_decode((line + "\n").encode(), LOADS))
    assert calls == decoded_by_filter


def test_a_fork_without_history_mode_leaves_an_idless_copy_unsure(tmp_path):
    fork = CodexRollout(
        tmp_path, thread_id=THREAD,
        meta_fields={"forked_from_id": SOURCE_THREAD, "history_mode": None})
    fork.turn()
    listed(fork)
    command(fork, item_id="exec-kept")
    command(fork, item_id=None)
    assert [(load.id, load.via, load.why) for load in loads_after_write(fork)] == [
        ("exec-kept", "listed_read", None), ("line:6", "unsure", "no_id")]

    plain = CodexRollout(
        tmp_path, thread_id=SOURCE_THREAD, meta_fields={"history_mode": None})
    plain.turn()
    listed(plain)
    command(plain, item_id=None)
    assert [(load.id, load.via, load.why) for load in loads_after_write(plain)] == [
        ("line:5", "listed_read", None)]


def test_skills_list_is_not_a_load(tmp_path):
    rollout = CodexRollout(tmp_path, thread_id=THREAD)
    rollout.turn()
    joined = rollout.tool_call("skills.list", {"authority": {"kind": "orchestrator"}},
                               kind="function_call", call_id="call-list-joined")
    rollout.tool_output(joined, {"success": True}, kind="function_call_output")
    rollout.item(
        "function_call", id="fc_call-list-ns", name="list", namespace="skills",
        arguments=json.dumps({"authority": {"kind": "orchestrator"}}),
        call_id="call-list-ns")
    rollout.tool_output("call-list-ns", {"success": True}, kind="function_call_output")
    assert loads_after_write(rollout) == []
    assert records_since(source(rollout), kinds=LOADS).records == ()


def test_windows_paths_and_backslash_commands_match_listed_skills(tmp_path):
    rollout = CodexRollout(tmp_path, thread_id=THREAD)
    rollout.turn()
    text = """<skills_instructions>
### Skill roots
- `r0` = `C:/work/skills`

### Available skills
- review: Read a change carefully. (file: r0/review/SKILL.md)
</skills_instructions>"""
    rollout.user(text, role="developer", kinds=["host_skills.instructions"])
    command(rollout, item_id="exec-abs", path=r"C:\work\skills\review\SKILL.md",
            cwd="file:///C:/work/project")
    command(rollout, item_id="exec-rel", path=r"..\skills\review\SKILL.md",
            cwd="file:///C:/work/my%20project")
    rollout.event(
        "item_completed", thread_id=rollout.thread_id, turn_id=rollout.turn_id,
        item={"type": "CommandExecution", "id": "exec-raw",
              "command": r"type C:\work\skills\review\SKILL.md",
              "cwd": "file:///C:/work/project", "status": "completed",
              "parsed_cmd": [{"type": "unknown",
                              "cmd": r"type C:\work\skills\review\SKILL.md"}]})
    found = loads_after_write(rollout)
    assert [(load.via, load.id, load.name, load.dir, load.why) for load in found] == [
        ("listed_read", "exec-abs", "review", "C:/work/skills/review", None),
        ("listed_read", "exec-rel", "review", "C:/work/skills/review", None),
        ("unsure", "exec-raw", "review", "C:/work/skills/review", "unparsed"),
    ]


def loads_after_write(rollout: CodexRollout) -> list[SkillLoad]:
    rollout.write()
    return loads(rollout)
