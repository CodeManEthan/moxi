"""GitHub Copilot CLI's event lines map into sessions' shared shape, one agent at a time
or the whole file, and its header reads `session.start` and `workspace.yaml`."""

from __future__ import annotations

import json

from moxi_sessions import copilot
from moxi_sessions.shape import (BAD_STRUCTURE, UNDECODABLE, UNKNOWN, Malformed, Marker,
                                 Message, Other, Request, ToolCall, ToolResult, Unmapped)
from moxi_sessions.source import Source, copilot_header
from moxi_sessions.testing import CopilotSession, helper_run


def mapped(session: CopilotSession, **kwargs):
    mapper = copilot.Mapper(session_id=session.session_id, **kwargs)
    out, offset = [], 0
    for number, line in enumerate(session.lines, start=1):
        out.extend(mapper.feed(line.encode(), line=number, offset=offset))
        offset += len(line.encode()) + 1
    out.extend(mapper.finish())
    return out


def requests(records):
    return [record for record in records if isinstance(record, Request)]


def test_a_run_with_a_helper_and_its_helper_gives_one_request_per_model_call(tmp_path):
    session, wrote = helper_run(tmp_path)
    kid, grand = wrote["agents"]["kid"], wrote["agents"]["grand"]

    whole = mapped(session, helpers=True)
    found = requests(whole)
    assert len(found) == 10 == sum(map(len, wrote["requests"].values()))
    for agent in (None, kid, grand):
        mine = [request for request in found if request.agent_id == agent]
        assert [request.input_tokens for request in mine] == wrote["requests"][agent]
        assert [request.request_id for request in mine] == wrote["usage_ids"][agent]
    assert len({request.request_id for request in found}) == 10
    assert not [record for record in whole if isinstance(record, (Malformed, Unmapped))]


def test_a_read_gives_the_lines_of_the_agent_it_names_only(tmp_path):
    session, wrote = helper_run(tmp_path)
    kid, grand = wrote["agents"]["kid"], wrote["agents"]["grand"]

    main = mapped(session)
    assert {record.agent_id for record in main} == {None}
    assert [r.input_tokens for r in requests(main)] == [2000, 4000, 6000]
    assert not [r for r in main if isinstance(r, Message) and r.text == "kid done"]

    for agent, answer in ((kid, "kid done"), (grand, "grand done")):
        own = mapped(session, agent_id=agent)
        assert {record.agent_id for record in own} == {agent}
        assert [r.request_id for r in requests(own)] == wrote["usage_ids"][agent]
        assert [r.text for r in own if isinstance(r, Message)
                and r.role == "assistant"] == [answer]


def test_the_sums_at_a_helpers_end_and_the_sessions_end_are_never_requests(tmp_path):
    session, _ = helper_run(tmp_path)
    whole = mapped(session, helpers=True)
    ends = [r for r in whole if r.raw_kind in ("subagent.completed", "session.shutdown")]
    assert len(ends) == 3
    assert all(isinstance(record, Other) and record.recognised for record in ends)


def test_a_prompt_copilot_sent_is_injected_and_the_persons_is_unknown(tmp_path):
    session, wrote = helper_run(tmp_path)
    prompts = [r for r in mapped(session, helpers=True)
               if isinstance(r, Message) and r.role == "user"]
    assert [(p.agent_id, p.injected) for p in prompts] == [
        (None, UNKNOWN), (wrote["agents"]["kid"], True), (wrote["agents"]["grand"], True)]


def test_each_record_carries_its_prompts_interaction_as_its_turn(tmp_path):
    session = CopilotSession(tmp_path)
    session.start()
    first = session.user("One.")
    session.model_call(input_tokens=2000)
    second = session.user("Two.")
    call_id = session.model_call(input_tokens=4000, tool=("bash", {"command": "ls"}))
    session.tool_result(call_id, "a\nb")

    records = mapped(session)
    assert records[0].turn_id is UNKNOWN
    turns = [r.turn_id for r in records[1:]]
    assert turns == [first] * 5 + [second] * 6
    request = requests(records)[1]
    assert request.turn_id == second


def test_every_agents_lines_carry_the_main_prompts_interaction(tmp_path):
    session, wrote = helper_run(tmp_path)
    [prompt] = [r for r in mapped(session) if isinstance(r, Message) and r.role == "user"]
    interaction = prompt.turn_id
    assert isinstance(interaction, str) and interaction

    for agent in wrote["agents"].values():
        own = mapped(session, agent_id=agent)
        assert own and {record.turn_id for record in own} == {interaction}
    whole = mapped(session, helpers=True)
    after = whole[whole.index(prompt):]
    assert {record.turn_id for record in after} == {interaction}


def test_tools_markers_and_settings_map_as_the_table_says(tmp_path):
    session = CopilotSession(tmp_path)
    session.start()
    session.model_change("gpt-model-y")
    session.user("Go.")
    call_id = session.model_call(input_tokens=2000, tool=("bash", {"command": "ls"}))
    session.tool_result(call_id, "denied", failed=True)
    session.turn_end()
    session.compaction(pre_tokens=90000)
    session.abort()

    records = mapped(session)
    settings = next(r for r in records if r.raw_kind == "session.model_change")
    assert isinstance(settings, Marker) and settings.marker == "settings"
    assert settings.model == "gpt-model-y" and settings.provider is UNKNOWN
    [call] = [r for r in records if isinstance(r, ToolCall)]
    assert (call.call_id, call.name, call.input) == (call_id, "bash", {"command": "ls"})
    [result] = [r for r in records if isinstance(r, ToolResult)]
    assert (result.call_id, result.output, result.is_error) == (call_id, "denied", True)
    markers = [(r.marker, r.raw_kind) for r in records if isinstance(r, Marker)]
    assert markers == [("settings", "session.model_change"),
                       ("turn_start", "assistant.turn_start"),
                       ("turn_end", "assistant.turn_end"),
                       ("compaction", "session.compaction_complete"),
                       ("turn_aborted", "abort")]
    compaction = next(r for r in records if r.raw_kind == "session.compaction_complete")
    assert compaction.pre_tokens == 90000 and compaction.trigger == "threshold"
    [request] = requests(records)
    assert (request.model, request.cache_read_input_tokens, request.output_tokens) == (
        "gpt-model-x", 0, 7)
    # The assistant line that only asks for the tool holds no text: no message.
    assert not [r for r in records if isinstance(r, Message) and r.role == "assistant"]


def test_a_type_the_schema_names_is_other_and_one_it_doesnt_is_unmapped(tmp_path):
    session = CopilotSession(tmp_path)
    session.event("session.tool_baseline", {"tools": []})
    session.event("assistant.usage", {"model": "gpt-model-x", "inputTokens": 5})
    session.event("future.event", {"content": "secret text", "count": 3})

    baseline, usage, future = mapped(session)
    assert isinstance(baseline, Other) and baseline.recognised
    assert isinstance(usage, Other) and usage.recognised
    assert isinstance(future, Unmapped) and future.raw_kind == "future.event"
    assert "data.content" in future.keys
    assert "secret text" not in json.dumps(future.meta)


def test_a_bad_line_is_the_main_agents_and_the_whole_files_alone(tmp_path):
    session = CopilotSession(tmp_path)
    session.add_raw("{not json")
    session.add_raw(json.dumps({"type": "user.message", "data": [], "agentId": "agent-1"}))
    session.event("session.usage_record", {"usage": {"inputTokens": 5}})

    main = mapped(session)
    assert [(r.kind, r.why) for r in main] == [("malformed", UNDECODABLE),
                                               ("malformed", BAD_STRUCTURE)]
    helper = mapped(session, agent_id="agent-1")
    assert [(r.kind, r.why, r.agent_id) for r in helper] == [
        ("malformed", BAD_STRUCTURE, "agent-1")]
    assert len(mapped(session, helpers=True)) == 3


def test_a_usage_record_without_a_model_keeps_its_bytes_and_its_unterminated_flag():
    line = json.dumps({"type": "session.usage_record", "id": "ev-1",
                       "data": {"usage": {"inputTokens": 5}}}).encode()
    for unterminated in (False, True):
        mapper = copilot.Mapper(session_id="copilot-test")
        [record] = mapper.feed(line, line=1, offset=0, unterminated=unterminated)
        assert isinstance(record, Malformed) and record.why == BAD_STRUCTURE
        assert (record.raw, record.unterminated) == (line, unterminated)
        assert record.raw_kind == "session.usage_record"


def test_a_usage_record_without_its_id_keeps_a_line_key_per_agent(tmp_path):
    session = CopilotSession(tmp_path)
    for agent in (None, "agent-1"):
        session.event("session.usage_record", {"usage": {"model": "m", "inputTokens": 9}},
                      agent=agent)
    main, helper = requests(mapped(session, helpers=True))
    assert (main.request_id, helper.request_id) == ("line:1", "agent-1:line:2")


def header(session: CopilotSession, agent_id: str | None = None):
    path = session.path
    source = Source("copilot", str(path), session.session_id, agent_id)
    with open(path, "rb") as fh:
        return copilot_header(source, fh, path.stat().st_size)


def test_the_header_reads_session_start_and_the_workspace_name(tmp_path):
    session, wrote = helper_run(tmp_path)
    found = header(session)
    assert (found.harness, found.session_id, found.cwd, found.version) == (
        "copilot", session.session_id, "/work/project", "1.0.129")
    assert found.title == "Start the helpers."
    assert found.started == session.start_time and found.parent is None
    assert found.extra == {"format_version": 1}
    helper = header(session, wrote["agents"]["kid"])
    assert (helper.agent_id, helper.parent) == (wrote["agents"]["kid"], session.session_id)


def test_a_name_that_isnt_one_plain_line_gives_no_title(tmp_path):
    session = CopilotSession(tmp_path)
    session.start()
    for workspace in ('name: "quoted"\n', "name: |\n  folded\n", "name:\n",
                      "name: a: b\n", "name: two\n  lines\n", "name: null\n",
                      "id: x\n", "  name: nested\n", "name: x # note\n"):
        session.write(workspace=workspace)
        assert header(session).title is UNKNOWN, workspace
    session.write(workspace="id: x\nname: Fix the build, then test it\nuser_named: true\n")
    assert header(session).title == "Fix the build, then test it"


def test_no_workspace_file_or_start_line_leaves_those_facts_unknown(tmp_path):
    session = CopilotSession(tmp_path)
    session.user("Hi.")
    session.write()
    session.path.with_name("workspace.yaml").unlink()
    found = header(session)
    assert found.title is UNKNOWN and found.cwd is UNKNOWN and found.version is UNKNOWN
    assert found.session_id == session.session_id
