"""Pi's session files: their names, the head, the leaf's branch, requests and forks."""

from __future__ import annotations

import io
import json
import os
from pathlib import Path

import pytest
from moxi_dev.testing import toml_string

from conftest import write_config
from moxi_sessions import find, pi, readguard, source
from moxi_sessions.find import Listed
from moxi_sessions.shape import (Malformed, Marker, Message, Other, Request, ToolCall,
                                 ToolResult, UNKNOWN)
from moxi_sessions.source import Header, Source, pi_header, pi_root, pi_session_dir
from moxi_sessions.testing import PiSession, fork, pi_usage, research_pair
from moxi_sessions.testing.pi import FORK_OWN_COST, PARENT_COST, START


def mapped(path, session_id=None):
    """Every line of a file through one mapper, as a read in file order maps it."""
    mapper = pi.Mapper(session_id=session_id or pi.session_id_of(path))
    out = []
    offset = 0
    with open(path, "rb") as fh:
        for number, line in enumerate(fh, start=1):
            out.extend(mapper.feed(line.rstrip(b"\n"), line=number, offset=offset))
            offset += len(line)
    return out + mapper.finish()


def requests(records):
    return [record for record in records if isinstance(record, Request)]


def cost(records):
    return sum(record.cost_usd for record in requests(records))


# --- the research pair -----------------------------------------------------------------------

def test_the_research_parent_spent_what_pi_recorded(tmp_path):
    parent, _ = research_pair(tmp_path)
    records = mapped(parent.path)
    assert [r.request_id for r in requests(records)] == [
        "msg_011ChsDBKsz2bJQsbZ2UBYWN", "msg_011ChsDBsrLvTSJ4WobZoS4N"]
    assert cost(records) == pytest.approx(0.005519, abs=5e-7)
    assert not any(pi.is_carried(record) for record in records)
    assert not any(isinstance(r, Marker) and r.marker == "fork" for r in records)


def test_a_fork_carries_its_parents_requests_and_counts_its_own(tmp_path):
    _, child = research_pair(tmp_path)
    records = mapped(child.path)
    assert cost(records) == pytest.approx(0.005930, abs=5e-7)
    carried = [r for r in requests(records) if pi.is_carried(r)]
    own = [r for r in requests(records) if not pi.is_carried(r)]
    assert cost(carried) == pytest.approx(PARENT_COST)
    assert cost(carried) == pytest.approx(0.005519, abs=5e-7)
    assert [r.request_id for r in own] == ["msg_011ChsDCmvgF24ngHU6mEw6x"]
    assert cost(own) == pytest.approx(FORK_OWN_COST)
    assert carried[0].extra["carried"] == {"parentSession": str(tmp_path / (
        "--home-you-work--/2026-12-10T01-53-44-506Z_parent1.jsonl"))}


def test_a_forks_copies_keep_their_keys(tmp_path):
    parent, child = research_pair(tmp_path)
    parent_keys = [r.request_id for r in requests(mapped(parent.path))]
    child_keys = [r.request_id for r in requests(mapped(child.path))]
    assert child_keys[:2] == parent_keys


def test_the_fork_marker_stands_before_the_forks_first_own_entry(tmp_path):
    _, child = research_pair(tmp_path)
    records = mapped(child.path)
    [at] = [n for n, r in enumerate(records) if isinstance(r, Marker) and r.marker == "fork"]
    marker, after = records[at], records[at + 1]
    assert marker.parent == "parent1"
    assert marker.parent_session.endswith("_parent1.jsonl")
    assert isinstance(after, Message) and after.text == "Reply with only the word FORK."
    assert all(pi.is_carried(r) for r in records[1:at])
    assert not any(pi.is_carried(r) for r in records[at:])


def test_the_research_pairs_heads(tmp_path):
    parent, child = research_pair(tmp_path)
    with open(parent.path, "rb") as fh:
        found = pi.head(fh)
    assert (found.version, found.session_id, found.cwd) == (3, "parent1", "/home/you/work")
    assert found.started == pytest.approx(1796867624.506)
    assert found.parent is None and not found.is_fork and found.unreadable is None
    with open(child.path, "rb") as fh:
        forked = pi.head(fh)
    assert forked.is_fork and forked.parent == "parent1"
    assert forked.parent_session == str(parent.path)
    assert forked.started == pytest.approx(1796867644.315)


# --- requests --------------------------------------------------------------------------------

def test_a_request_names_its_provider_model_api_and_usage(tmp_path):
    parent, _ = research_pair(tmp_path)
    first = requests(mapped(parent.path))[0]
    assert first.harness == "pi" and first.session_id == "parent1"
    assert (first.provider, first.model) == ("anthropic", "claude-haiku-5-5")
    assert first.response_model is UNKNOWN
    assert pi.request_api(first) == "anthropic-messages"
    assert first.input_tokens == 4 + 0 + 40425
    assert (first.cache_read_input_tokens, first.cache_creation_input_tokens) == (0, 40425)
    assert first.cache_creation_1h_input_tokens == 0
    assert first.cache_creation_5m_input_tokens == 40425
    assert (first.output_tokens, first.reasoning_output_tokens) == (92, 0)
    assert first.cost_usd == pytest.approx(0.005099525)
    assert first.start_time == pytest.approx(1796867624.716)
    assert first.time == pytest.approx(1796867632.409)


def test_a_request_with_no_response_id_is_keyed_by_entry_and_time(tmp_path):
    session = PiSession(tmp_path)
    session.user("Hi.")
    entry = session.assistant("Hello.", api="openai-responses", provider="openai",
                              model="gpt-5")
    session.write()
    [request] = requests(mapped(session.path))
    stamp = session.entries[-1]["timestamp"]
    assert request.request_id == f"{entry}@{stamp}"
    assert pi.request_api(request) == "openai-responses"
    assert request.provider == "openai"


def test_a_usage_entry_is_a_request_of_the_sessions_own(tmp_path):
    session = PiSession(tmp_path)
    session.usage_entry(pi_usage(fresh=0, output=0, cache_read=50000, cost_total=0.015))
    session.write()
    [request] = requests(mapped(session.path))
    assert request.raw_kind == "usage" and request.extra["kind"] == "cache_warm"
    assert request.cache_read_input_tokens == 50000 and request.cost_usd == 0.015
    assert pi.request_api(request) is UNKNOWN


def test_reasoning_text_tool_calls_and_results(tmp_path):
    session = PiSession(tmp_path)
    prompt = session.user("Read it.")
    session.assistant("Reading.", thinking="plan", stop_reason="toolUse",
                      tool_calls=[{"id": "call-1", "name": "read",
                                   "arguments": {"path": "a.txt"}}])
    session.tool_result("call-1", "contents", is_error=True)
    session.write()
    _, user, thought, text, call, request, result = mapped(session.path)
    assert user.role == "user" and user.injected is False and user.turn_id == prompt
    assert thought.reasoning is True and thought.text == "plan"
    assert text.text == "Reading." and text.turn_id == prompt
    assert isinstance(call, ToolCall) and call.name == "read"
    assert call.input == {"path": "a.txt"} and call.call_id == "call-1"
    assert isinstance(request, Request) and request.extra["stopReason"] == "toolUse"
    assert isinstance(result, ToolResult) and result.output == "contents"
    assert result.is_error is True and result.call_id == "call-1"


def test_a_custom_message_is_injected_text(tmp_path):
    session = PiSession(tmp_path)
    entry = session.custom_message("A report arrived.", custom_type="moxi-turns",
                                   display=False)
    session.write()
    _, message = mapped(session.path)
    assert isinstance(message, Message) and message.role == "user"
    assert message.injected is True and message.origin == "moxi-turns"
    assert message.text == "A report arrived." and message.flags == {"display": False}
    assert message.turn_id == entry


def test_model_change_and_session_info_are_markers(tmp_path):
    session = PiSession(tmp_path)
    session.model_change("gpt-5", provider="openai")
    session.add("session_info", {"name": "Auth work"})
    session.add("label", {"targetId": "x", "label": "cp"})
    session.add("from_a_later_pi", {})
    session.write()
    header, settings, title, label, later = mapped(session.path)
    assert isinstance(header, Other) and header.recognised is True
    assert settings.marker == "settings" and settings.model == "gpt-5"
    assert settings.provider == "openai"
    assert title.marker == "title" and title.title == "Auth work"
    assert isinstance(label, Other) and label.recognised is True
    assert isinstance(later, Other) and later.recognised is False


def test_bad_lines_are_malformed(tmp_path):
    session = PiSession(tmp_path)
    session.raw("{not json")
    session.raw("[1]")
    session.add("message", {"message": "no role"})
    session.write()
    _, undecodable, not_object, bad = mapped(session.path)
    assert [r.why for r in (undecodable, not_object, bad)] == [
        "undecodable", "not_object", "bad_structure"]
    assert all(isinstance(r, Malformed) for r in (undecodable, not_object, bad))


# --- the leaf's branch ------------------------------------------------------------------------

def test_the_conversation_follows_the_leafs_branch(tmp_path):
    session = PiSession(tmp_path)
    first = session.user("First question.")
    answer = session.assistant("First answer.")
    session.user("Abandoned question.")
    session.assistant("Abandoned answer.")
    session.user("Second question.", parent=answer)
    session.assistant("Second answer.")
    session.write()
    found, records = pi.conversation(session.path)
    assert found.session_id == pi.session_id_of(session.path)
    texts = [r.text for r in records if isinstance(r, Message)]
    assert texts == ["First question.", "First answer.", "Second question.",
                     "Second answer."]
    assert records[0].turn_id == first
    assert [r.at["line"] for r in records if isinstance(r, Message)] == [2, 3, 6, 7]
    every = [r.text for r in mapped(session.path) if isinstance(r, Message)]
    assert "Abandoned answer." in every


def test_branch_stops_at_a_missing_parent_or_a_loop():
    entries = [{"id": "a", "parentId": None}, {"id": "b", "parentId": "gone"},
               {"id": "c", "parentId": "b"}]
    assert [e["id"] for e in pi.branch(entries)] == ["b", "c"]
    looped = [{"id": "a", "parentId": "b"}, {"id": "b", "parentId": "a"}]
    assert [e["id"] for e in pi.branch(looped)] == ["a", "b"]
    assert pi.branch([]) == []


def test_a_forks_conversation_holds_the_parents_entries_carried(tmp_path):
    _, child = research_pair(tmp_path)
    found, records = pi.conversation(child.path)
    assert found.parent == "parent1"
    assert cost([r for r in records if pi.is_carried(r)]) == pytest.approx(PARENT_COST)
    assert cost([r for r in records if not pi.is_carried(r)]) == pytest.approx(
        FORK_OWN_COST)


def test_a_fork_made_later_from_a_fork_carries_both_parents_entries(tmp_path):
    _, child = research_pair(tmp_path)
    grandchild = fork(child, session_id="fork2", at=1796867700.0)
    grandchild.user("Again.")
    grandchild.assistant("Again.", usage=pi_usage(cost_total=0.0002))
    grandchild.write()
    records = mapped(grandchild.path)
    own = [r for r in requests(records) if not pi.is_carried(r)]
    assert cost(own) == pytest.approx(0.0002)
    assert len([r for r in requests(records) if pi.is_carried(r)]) == 3


# --- older versions and unreadable files ------------------------------------------------------

def test_a_version_1_file_is_read_as_one_branch(tmp_path):
    session = PiSession(tmp_path, version=None)
    session.user("One.")
    session.assistant("Two.")
    session.add("message", {"message": {"role": "user", "content": "Three.",
                                        "timestamp": 1}}, parent=False)
    for entry in session.entries:
        del entry["id"], entry["parentId"]
    session.write()
    found, records = pi.conversation(session.path)
    assert found.version == 1 and found.unreadable is None
    assert [r.text for r in records if isinstance(r, Message)] == ["One.", "Two.",
                                                                    "Three."]
    keyed = requests(mapped(session.path))
    assert keyed[0].request_id.startswith("v1-2@")


def test_a_version_2_hook_message_is_a_custom_message(tmp_path):
    session = PiSession(tmp_path, version=2)
    session.message({"role": "hookMessage", "customType": "old-hook",
                     "content": "Hooked.", "display": True})
    session.write()
    _, message = mapped(session.path)
    assert message.injected is True and message.origin == "old-hook"
    found, records = pi.conversation(session.path)
    assert found.version == 2 and [r.origin for r in records] == ["old-hook"]


def test_a_newer_version_or_no_header_is_unreadable(tmp_path):
    session = PiSession(tmp_path, version=4)
    session.user("From the future.")
    session.write()
    found, records = pi.conversation(session.path)
    assert found.unreadable == pi.NEWER_VERSION and records == []
    every = mapped(session.path)
    assert [r.at["line"] for r in every] == [1, 2]
    assert all(isinstance(r, Malformed) and r.why == "bad_structure" for r in every)
    resumed = pi.Mapper(session_id=session.session_id, path=session.path)
    [(number, offset, line)] = numbered_lines(session.path)[1:]
    [entry] = resumed.feed(line, line=number, offset=offset)
    assert isinstance(entry, Malformed) and entry.why == "bad_structure"
    assert resumed.head.unreadable == pi.NEWER_VERSION
    assert pi.head(io.BytesIO(b'{"type":"message"}\n')).unreadable == pi.NO_HEADER
    assert pi.head(io.BytesIO(b"")).unreadable == pi.NO_HEADER
    assert pi.head(io.BytesIO(b"not json\n")).unreadable == pi.NO_HEADER


def test_a_mapper_handed_the_head_marks_carried_lines_past_line_1(tmp_path):
    _, child = research_pair(tmp_path)
    with open(child.path, "rb") as fh:
        found = pi.head(fh)
        lines = fh.read().splitlines()
    mapper = pi.Mapper(session_id="fork1", head=found)
    out = []
    for number, line in enumerate(lines[3:], start=5):
        out.extend(mapper.feed(line, line=number, offset=0))
    assert cost([r for r in out if pi.is_carried(r)]) == pytest.approx(PARENT_COST)


def numbered_lines(path):
    """A file's lines, each with its line number and byte offset."""
    out = []
    offset = 0
    with open(path, "rb") as fh:
        for number, line in enumerate(fh, start=1):
            out.append((number, offset, line.rstrip(b"\n")))
            offset += len(line)
    return out


def resumed(file, first_line, **how):
    """A file's lines from `first_line` on through one mapper made with `how`."""
    mapper = pi.Mapper(session_id=pi.session_id_of(file), **how)
    out = []
    for number, offset, line in numbered_lines(file):
        if number >= first_line:
            out.extend(mapper.feed(line, line=number, offset=offset))
    return out + mapper.finish()


def first_own_line(session):
    """The line of a fork's first entry written at or after its header's time."""
    with open(session.path, "rb") as fh:
        found = pi.head(fh)
    for number, _, line in numbered_lines(session.path)[1:]:
        stamp = pi.parse_time(json.loads(line).get("timestamp"))
        if stamp is not None and stamp >= found.started:
            return number
    raise AssertionError("no entry of the fork's own")


def fork_markers(records):
    return [n for n, r in enumerate(records) if isinstance(r, Marker) and r.marker == "fork"]


def test_a_mapper_given_the_path_reads_the_head_for_lines_past_line_1(tmp_path):
    _, child = research_pair(tmp_path)
    out = resumed(child.path, 5, path=child.path)
    assert cost([r for r in out if pi.is_carried(r)]) == pytest.approx(PARENT_COST)
    own = [r for r in out if not pi.is_carried(r) and not isinstance(r, Marker)]
    assert {r.at["line"] for r in own} == {first_own_line(child), first_own_line(child) + 1}
    assert all(pi.is_carried(r) for r in out if r.at["line"] < first_own_line(child))
    assert cost(own) == pytest.approx(FORK_OWN_COST)


def test_a_read_resumed_past_the_copy_shows_no_fork_marker(tmp_path):
    _, child = research_pair(tmp_path)
    out = resumed(child.path, first_own_line(child), path=str(child.path))
    assert out and fork_markers(out) == []
    assert not any(pi.is_carried(r) for r in out)
    assert cost(out) == pytest.approx(FORK_OWN_COST)


def test_a_read_that_starts_inside_the_copy_shows_one_fork_marker(tmp_path):
    _, child = research_pair(tmp_path)
    own = first_own_line(child)
    out = resumed(child.path, own - 2, path=child.path)
    [at] = fork_markers(out)
    assert out[at].parent == "parent1"
    assert all(pi.is_carried(r) for r in out[:at])
    assert out[at + 1].at["line"] == own and not pi.is_carried(out[at + 1])


def test_a_fork_of_a_fork_shows_one_marker_before_its_own_entries(tmp_path):
    _, child = research_pair(tmp_path)
    grandchild = fork(child, session_id="fork2", at=1796867700.0)
    grandchild.user("Again.")
    grandchild.assistant("Again.", usage=pi_usage(cost_total=0.0002))
    grandchild.write()
    records = mapped(grandchild.path)
    [at] = fork_markers(records)
    assert records[at].parent == "fork1"
    assert records[at + 1].at["line"] == first_own_line(grandchild)
    assert isinstance(records[at + 1], Message) and records[at + 1].text == "Again."
    assert all(pi.is_carried(r) for r in records[1:at])
    assert not any(pi.is_carried(r) for r in records[at:])


def test_a_mapper_given_a_missing_path_reads_on_without_a_head(tmp_path):
    _, child = research_pair(tmp_path)
    mapper = pi.Mapper(session_id="fork1", path=tmp_path / "gone.jsonl")
    out = []
    for number, offset, line in numbered_lines(child.path)[1:]:
        out.extend(mapper.feed(line, line=number, offset=offset))
    assert mapper.head.unreadable == pi.NO_HEADER
    assert len(requests(out)) == 3
    assert not any(pi.is_carried(r) for r in out) and fork_markers(out) == []


def test_a_session_that_is_no_fork_read_from_its_path_has_no_marker(tmp_path):
    parent, _ = research_pair(tmp_path)
    out = resumed(parent.path, 3, path=parent.path)
    assert len(requests(out)) == 2
    assert not any(pi.is_carried(r) for r in out) and fork_markers(out) == []


def test_an_entry_without_a_time_in_the_copy_does_not_move_the_fork_marker(tmp_path):
    parent = PiSession(tmp_path, session_id="parent2")
    parent.user("One.")
    parent.assistant("Two.")
    parent.user("Three.")
    parent.assistant("Four.")
    parent.write()
    child = fork(parent, session_id="fork3", at=parent.clock + 60)
    del child.entries[1]["timestamp"]
    child.entries[2]["timestamp"] = "not a time"
    child.user("Own.")
    child.write()
    records = mapped(child.path)
    [at] = fork_markers(records)
    assert isinstance(records[at + 1], Message) and records[at + 1].text == "Own."
    assert records[at + 1].at["line"] == first_own_line(child)
    assert {r.at["line"] for r in records[1:at] if not pi.is_carried(r)} == {3, 4}


# --- names ------------------------------------------------------------------------------------

@pytest.mark.parametrize(("cwd", "cwd_dir"), [
    ("/home/you/work", "--home-you-work--"),
    ("C:\\Users\\you\\work", "--C--Users-you-work--"),
    ("\\\\server\\share", "---server-share--"),
])
def test_the_name_pi_gives_a_working_directorys_sessions(cwd, cwd_dir):
    assert pi.cwd_dir_name(cwd) == cwd_dir


def test_session_ids_come_from_pis_file_names():
    assert pi.session_id_of("x/2026-12-10T01-53-44-506Z_parent1.jsonl") == "parent1"
    assert pi.session_id_of("2026-12-10T01-53-44-506Z_a.b-c_d.jsonl") == "a.b-c_d"
    assert pi.session_id_of("parent1.jsonl") is None
    assert pi.session_id_of("2026-12-10T01-53-44-506Z_-bad.jsonl") is None


def test_a_file_flat_in_a_set_session_dir_reads_as_in_a_cwd_dir(tmp_path):
    session = PiSession(tmp_path / "agent" / "sessions")
    session.user("Question.")
    session.assistant("Answer.")
    session.write()
    assert session.path.parent.name == pi.cwd_dir_name(session.cwd)
    flat = tmp_path / "set" / session.path.name
    flat.parent.mkdir()
    flat.write_bytes(session.path.read_bytes())
    assert pi.session_id_of(flat) == session.session_id
    found, records = pi.conversation(flat)
    assert (found, records) == pi.conversation(session.path)
    assert found.session_id == session.session_id and found.cwd == session.cwd
    assert [r.text for r in records if isinstance(r, Message)] == ["Question.", "Answer."]
    assert mapped(flat) == mapped(session.path)


def test_the_reader_keeps_no_listing_of_its_own():
    # Sessions' walker lists Pi's files, as it does every harness's.
    assert not {"files", "SessionFile"} & set(pi.__all__)
    assert not hasattr(pi, "files") and not hasattr(pi, "SessionFile")


def test_the_kit_writes_pis_own_shapes(tmp_path):
    parent, _ = research_pair(tmp_path)
    header = json.loads(parent.path.read_text().splitlines()[0])
    assert header == {"type": "session", "version": 3, "id": "parent1",
                      "timestamp": "2026-12-10T01:53:44.506Z", "cwd": "/home/you/work"}


# --- the root ---------------------------------------------------------------------------------

def pi_settings(agent_dir: Path, text: str) -> None:
    agent_dir.mkdir(parents=True, exist_ok=True)
    (agent_dir / "settings.json").write_text(text, encoding="utf-8")


def os_rules(monkeypatch, *, windows: bool) -> None:
    """Pi's root found by Windows' rules, or by Linux's, on every system: the core places
    every folder by the rule given; the platform patch only picks `root_origin`'s default
    text and Grok's home."""
    monkeypatch.setattr("moxi.paths._WINDOWS", windows)
    monkeypatch.setattr("moxi_sessions.source.sys.platform", "win32" if windows else "linux")


def test_the_root_is_the_agent_dirs_sessions_by_default(monkeypatch, tmp_path):
    os_rules(monkeypatch, windows=False)
    assert pi_root({"HOME": "/home/you"}) == Path("/home/you/.pi/agent/sessions")
    agent = tmp_path / "agent"
    assert pi_root({"HOME": "/home/you", "PI_CODING_AGENT_DIR": str(agent)}) == \
        agent / "sessions"
    assert pi_root({"HOME": "/home/you", "PI_CODING_AGENT_DIR": ""}) == \
        Path("/home/you/.pi/agent/sessions")


def test_the_variable_wins_over_pis_settings_and_an_empty_one_reads_as_unset(
        monkeypatch, tmp_path):
    os_rules(monkeypatch, windows=False)
    agent = tmp_path / "agent"
    pi_settings(agent, json.dumps({"sessionDir": str(tmp_path / "from-settings")}))
    env = {"HOME": "/home/you", "PI_CODING_AGENT_DIR": str(agent)}
    assert pi_root({**env, "PI_CODING_AGENT_SESSION_DIR": str(tmp_path / "from-env")}) == \
        tmp_path / "from-env"
    assert pi_root({**env, "PI_CODING_AGENT_SESSION_DIR": ""}) == tmp_path / "from-settings"
    assert pi_root({**env, "PI_CODING_AGENT_SESSION_DIR": "~/pi-sessions"}) == \
        Path("/home/you/pi-sessions")
    # A bare `~` is Pi's home itself, as the core's reader gives it.
    assert pi_root({**env, "PI_CODING_AGENT_SESSION_DIR": "~"}) == Path("/home/you")


def test_a_session_dir_in_pis_settings_wins_over_the_default(monkeypatch, tmp_path):
    os_rules(monkeypatch, windows=False)
    agent = tmp_path / "agent"
    env = {"HOME": "/home/you", "PI_CODING_AGENT_DIR": str(agent)}
    pi_settings(agent, json.dumps({"theme": "dark", "sessionDir": "/srv/pi"}))
    assert pi_root(env) == Path("/srv/pi")
    pi_settings(agent, json.dumps({"sessionDir": "~/kept"}))
    assert pi_root(env) == Path("/home/you/kept")
    pi_settings(agent, json.dumps({"sessionDir": "relative/kept"}))
    assert pi_root(env) == Path("relative/kept")


def test_pi_looks_for_an_id_in_its_session_dir_else_under_the_work_dirs_name(
        monkeypatch, tmp_path):
    os_rules(monkeypatch, windows=False)
    agent = tmp_path / "agent"
    env = {"HOME": "/home/you", "PI_CODING_AGENT_DIR": str(agent)}
    assert pi_session_dir("/work/site", env) == agent / "sessions" / "--work-site--"
    pi_settings(agent, json.dumps({"sessionDir": str(tmp_path / "from-settings")}))
    assert pi_session_dir("/work/site", env) == tmp_path / "from-settings"
    named = {**env, "PI_CODING_AGENT_SESSION_DIR": str(tmp_path / "from-env")}
    assert pi_session_dir("/work/site", named) == tmp_path / "from-env"


@pytest.mark.parametrize("text", [
    "{not json", "[1, 2]", '"a string"', json.dumps({"sessionDir": ""}),
    json.dumps({"sessionDir": 7}), json.dumps({"sessionDir": None}),
    json.dumps({"sessionDir": ["/srv/pi"]}), json.dumps({"other": "/srv/pi"}),
])
def test_a_bad_settings_file_falls_through_to_the_default(monkeypatch, tmp_path, text):
    os_rules(monkeypatch, windows=False)
    agent = tmp_path / "agent"
    pi_settings(agent, text)
    assert pi_root({"HOME": "/home/you", "PI_CODING_AGENT_DIR": str(agent)}) == \
        agent / "sessions"


def test_a_missing_or_unreadable_settings_file_falls_through(monkeypatch, tmp_path):
    os_rules(monkeypatch, windows=False)
    agent = tmp_path / "agent"
    env = {"HOME": "/home/you", "PI_CODING_AGENT_DIR": str(agent)}
    assert pi_root(env) == agent / "sessions"
    agent.mkdir()
    (agent / "settings.json").write_bytes(b'{"sessionDir": "\xff"}')  # not UTF-8
    assert pi_root(env) == agent / "sessions"
    (agent / "settings.json").unlink()
    (agent / "settings.json").mkdir()  # a folder where the file would be
    assert pi_root(env) == agent / "sessions"


def test_a_projects_own_pi_settings_are_not_read(monkeypatch, tmp_path):
    os_rules(monkeypatch, windows=False)
    project = tmp_path / "project"
    pi_settings(project / ".pi", json.dumps({"sessionDir": str(tmp_path / "project-set")}))
    monkeypatch.chdir(project)
    agent = tmp_path / "agent"
    assert pi_root({"HOME": "/home/you", "PI_CODING_AGENT_DIR": str(agent)}) == \
        agent / "sessions"


def test_the_configured_root_wins_over_the_variable(own_config, monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.delenv("PI_CODING_AGENT_DIR", raising=False)
    monkeypatch.setenv("PI_CODING_AGENT_SESSION_DIR", str(tmp_path / "from-env"))
    assert pi_root() == tmp_path / "from-env"
    write_config(own_config, f'[pi]\nroot = {toml_string(tmp_path / "configured")}\n')
    assert pi_root() == tmp_path / "configured"
    # An env handed in is read by the rule alone.
    assert pi_root({"HOME": "/home/you", "PI_CODING_AGENT_SESSION_DIR": "/srv/pi"}) == \
        Path("/srv/pi")


def test_the_root_on_windows(monkeypatch, tmp_path):
    os_rules(monkeypatch, windows=True)
    profile = r"C:\Users\you"
    env = {"HOME": "/home/wrong", "USERPROFILE": profile}
    # The core's reader joins the default `~/.pi/agent` under the profile as Node does on
    # Windows, with backslashes (sessions' own placing kept the `/`s as written).
    assert pi_root(env) == Path(profile + "\\.pi\\agent") / "sessions"
    assert pi_root({**env, "PI_CODING_AGENT_SESSION_DIR": "~\\pi"}) == \
        Path(r"C:\Users\you\pi")
    for given in (r"D:\pi\sessions", r"\\server\share\pi"):
        assert pi_root({**env, "PI_CODING_AGENT_SESSION_DIR": given}) == Path(given)
    agent = tmp_path / "agent"
    agent_env = {**env, "PI_CODING_AGENT_DIR": str(agent)}
    for given in (r"D:\pi\sessions", r"\\server\share\pi"):
        pi_settings(agent, json.dumps({"sessionDir": given}))
        assert pi_root(agent_env) == Path(given)
    pi_settings(agent, json.dumps({"sessionDir": "~\\kept"}))
    assert pi_root(agent_env) == Path(r"C:\Users\you\kept")


def test_a_settings_file_with_a_byte_order_mark_is_read_as_pi_reads_it(monkeypatch,
                                                                       tmp_path):
    os_rules(monkeypatch, windows=False)
    agent = tmp_path / "agent"
    agent.mkdir()
    (agent / "settings.json").write_bytes(
        b"\xef\xbb\xbf" + json.dumps({"sessionDir": "/srv/pi"}).encode())
    assert pi_root({"HOME": "/home/you", "PI_CODING_AGENT_DIR": str(agent)}) == \
        Path("/srv/pi")


@pytest.mark.parametrize("given, placed", [
    ("file:///srv/pi", "/srv/pi"), ("file://localhost/srv/pi", "/srv/pi"),
    ("file:///srv/a%20b", "/srv/a b"),
    ("/c/pi", "/c/pi"),  # a drive path only on Windows
])
def test_a_url_in_the_variable_or_pis_settings_is_placed_as_pi_does(monkeypatch, tmp_path,
                                                                     given, placed):
    os_rules(monkeypatch, windows=False)
    agent = tmp_path / "agent"
    env = {"HOME": "/home/you", "PI_CODING_AGENT_DIR": str(agent)}
    assert pi_root({**env, "PI_CODING_AGENT_SESSION_DIR": given}) == Path(placed)
    pi_settings(agent, json.dumps({"sessionDir": given}))
    assert pi_root(env) == Path(placed)


@pytest.mark.parametrize("given, placed", [
    ("/c/Users/you/pi", r"C:\Users\you\pi"), ("/D/pi", "D:\\pi"),
    ("/mnt/d/pi/sessions", r"D:\pi\sessions"), ("/cygdrive/e/pi", r"E:\pi"),
    ("file:///C:/Users/you/pi", r"C:\Users\you\pi"),
    ("file://server/share/pi", r"\\server\share\pi"),
])
def test_a_shell_drive_path_or_url_is_placed_as_pi_does_on_windows(monkeypatch, tmp_path,
                                                                    given, placed):
    os_rules(monkeypatch, windows=True)
    agent = tmp_path / "agent"
    env = {"USERPROFILE": r"C:\Users\you", "PI_CODING_AGENT_DIR": str(agent)}
    assert pi_root({**env, "PI_CODING_AGENT_SESSION_DIR": given}) == Path(placed)
    pi_settings(agent, json.dumps({"sessionDir": given}))
    assert pi_root(env) == Path(placed)


def test_the_root_under_a_file_url_agent_dir_is_the_dir_it_names(monkeypatch, tmp_path):
    # The URL is this system's own (file:///C:/... on Windows), so it is read by this
    # system's rule: under the other rule it names another folder.
    os_rules(monkeypatch, windows=os.name == "nt")
    agent = tmp_path / "agent"
    env = {"HOME": str(tmp_path), "USERPROFILE": str(tmp_path),
           "PI_CODING_AGENT_DIR": agent.as_uri()}
    assert pi_root(env) == agent / "sessions"
    # Pi's settings are read in the folder the URL names.
    pi_settings(agent, json.dumps({"sessionDir": str(tmp_path / "from-settings")}))
    assert pi_root(env) == tmp_path / "from-settings"


@pytest.mark.parametrize("given, placed", [
    ("/c/Users/you/agent", r"C:\Users\you\agent"),
    ("/mnt/d/pi/agent", r"D:\pi\agent"),
    ("file:///C:/Users/you/agent", r"C:\Users\you\agent"),
])
def test_the_root_under_a_drive_form_agent_dir_on_windows(monkeypatch, given, placed):
    os_rules(monkeypatch, windows=True)
    env = {"USERPROFILE": r"C:\Users\you", "PI_CODING_AGENT_DIR": given}
    assert pi_root(env) == Path(placed) / "sessions"
    assert pi_session_dir("C:\\work", env) == \
        Path(placed) / "sessions" / pi.cwd_dir_name("C:\\work")


@pytest.mark.parametrize("variable", ["PI_CODING_AGENT_SESSION_DIR", "sessionDir",
                                      "PI_CODING_AGENT_DIR"])
def test_a_dir_the_core_reader_can_t_place_is_said_and_taken_as_given(
        own_config, monkeypatch, tmp_path, variable):
    # The core's reader raises for a URL Pi refuses; sessions' own placing took it as
    # given and said nothing. pi_root still takes it as given, so the listing goes on
    # and finds nothing there, and the root's origin says it can't be placed.
    os_rules(monkeypatch, windows=False)
    agent = tmp_path / "agent"
    monkeypatch.delenv("PI_CODING_AGENT_SESSION_DIR", raising=False)
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(agent))
    given = "file://elsewhere/srv/pi"
    if variable == "sessionDir":
        pi_settings(agent, json.dumps({"sessionDir": given}))
        expected, named = Path(given), f"sessionDir in {agent / 'settings.json'}"
    elif variable == "PI_CODING_AGENT_DIR":
        monkeypatch.setenv("PI_CODING_AGENT_DIR", given)
        expected, named = Path(given) / "sessions", "PI_CODING_AGENT_DIR"
    else:
        monkeypatch.setenv("PI_CODING_AGENT_SESSION_DIR", given)
        expected, named = Path(given), "PI_CODING_AGENT_SESSION_DIR"
    assert pi_root() == expected
    assert pi_session_dir("/work/site") in (expected, expected / "--work-site--")
    origin = source.root_origin(pi.PI)
    assert origin.path == expected
    assert origin.detail.startswith(named)
    assert "can't be placed" in origin.detail and "file://elsewhere/srv/pi" in origin.detail
    assert f"so {named} is read as given" in origin.detail


# The file URL table this file held for sessions' own copy of Pi's path reader moved to the
# core's tests (`moxi.paths.pi_path`), which hold every row it had; sessions reads Pi's
# paths through the core's reader now.


def test_the_readers_names_hold_no_root_helper():
    assert not hasattr(pi, "home_placed")
    assert "home_placed" not in pi.__all__


# --- the header -------------------------------------------------------------------------------

def header_of(path, session_id=None) -> Header:
    source = Source(pi.PI, str(path), session_id or pi.session_id_of(path))
    with open(path, "rb") as fh:
        return pi_header(source, fh, path.stat().st_size)


def test_the_research_pairs_headers(tmp_path):
    parent, child = research_pair(tmp_path)
    parent_header = header_of(parent.path)
    assert parent_header.harness == "pi" and parent_header.session_id == "parent1"
    assert parent_header.cwd == parent.cwd and parent_header.started == parent.start
    assert parent_header.parent is None and parent_header.agent_id is None
    assert parent_header.version is UNKNOWN
    assert parent_header.extra == {"format_version": 3}
    child_header = header_of(child.path)
    assert child_header.session_id == "fork1" and child_header.parent == "parent1"
    assert child_header.started == child.start and child_header.cwd == child.cwd
    assert child_header.extra == {"format_version": 3,
                                  "parent_session": str(parent.path)}
    out = child_header.as_dict()
    assert json.loads(json.dumps(out)) == out
    assert out["parent"] == "parent1" and "version" in out["unknown"]


def test_a_header_takes_the_session_id_from_the_head_when_the_source_names_none(tmp_path):
    parent, _ = research_pair(tmp_path)
    with open(parent.path, "rb") as fh:
        header = pi_header(Source(pi.PI, str(parent.path), None), fh,
                           parent.path.stat().st_size)
    assert header.session_id == "parent1"


@pytest.mark.parametrize("first_line", [
    "not json", json.dumps({"type": "message"}),
    json.dumps({"type": "session", "version": pi.SESSION_VERSION + 1, "id": "x",
                "cwd": "/home/you/work", "timestamp": "2026-12-10T01:53:44.506Z"}),
])
def test_an_unreadable_head_names_the_harness_and_ids_alone(tmp_path, first_line):
    path = tmp_path / "2026-12-10T01-53-44-506Z_odd1.jsonl"
    path.write_text(first_line + "\n", encoding="utf-8")
    header = header_of(path)
    assert header == Header(harness="pi", session_id="odd1", agent_id=None)
    out = header.as_dict()
    assert json.loads(json.dumps(out)) == out
    assert {"cwd", "started", "version"} <= set(out["unknown"])


# --- the listing ------------------------------------------------------------------------------

def flat(session: PiSession) -> PiSession:
    """`session` kept flat in its root, as Pi keeps it under a set session folder."""
    session.path = session.root / session.path.name
    return session


def listed(root) -> dict[str, Listed]:
    listing = find.sources(pi.PI, root=root)
    assert listing.ok and not listing.unreadable
    return {entry.source.session_id: entry for entry in listing}


def test_the_listing_reads_both_layouts_alike(tmp_path):
    root = tmp_path / "sessions"
    foldered = PiSession(root, session_id="foldered1").write()
    flat_file = flat(PiSession(root, session_id="flat1", start=START + 60)).write()
    drive = PiSession(root, session_id="drive1", cwd="C:\\work").write()
    entries = listed(root)
    assert set(entries) == {"foldered1", "flat1", "drive1"}
    assert entries["foldered1"].rel_path == f"--home-you-work--/{foldered.name}"
    assert entries["flat1"].rel_path == flat_file.name
    assert entries["drive1"].rel_path == f"--C--work--/{drive.name}"
    assert all(entry.kind == "main" and entry.source.harness == "pi"
               for entry in entries.values())
    assert entries["drive1"].header.cwd == "C:\\work"
    assert entries["flat1"].header.cwd == "/home/you/work"


def test_the_listing_leaves_out_a_name_that_is_not_pis(tmp_path):
    root = tmp_path / "sessions"
    session = PiSession(root, session_id="kept1").write()
    name = session.name
    (root / "notes.jsonl").write_text("{}\n", encoding="utf-8")
    (root / "kept1.jsonl").write_text("{}\n", encoding="utf-8")
    (session.parent / name.replace(".jsonl", ".json")).write_text("{}\n", encoding="utf-8")
    (root / name.replace("kept1", "dir1")).mkdir()
    (root / "other").mkdir()
    (root / "other" / name.replace("kept1", "elsewhere1")).write_text(
        session.read_text(encoding="utf-8"), encoding="utf-8")
    assert set(listed(root)) == {"kept1"}


def test_the_listing_names_a_fork_and_its_parent(tmp_path):
    parent, child = research_pair(tmp_path)
    entries = listed(tmp_path)
    assert set(entries) == {"parent1", "fork1"}
    assert entries["parent1"].header.parent is None
    assert entries["fork1"].header.parent == "parent1"
    assert entries["fork1"].header.extra["parent_session"] == str(parent.path)
    assert entries["fork1"].source.path == str(child.path)


def test_find_finds_a_session_in_either_layout(tmp_path):
    root = tmp_path / "sessions"
    foldered = PiSession(root, session_id="foldered1").write()
    flat_file = flat(PiSession(root, session_id="flat1")).write()
    for session_id, path in (("foldered1", foldered), ("flat1", flat_file)):
        found = find.find(pi.PI, session_id, root=root)
        assert found.found
        assert [hit.source for hit in found.hits] == [Source(pi.PI, str(path), session_id)]


def test_find_misses_a_name_that_only_partly_matches(tmp_path):
    root = tmp_path / "sessions"
    PiSession(root, session_id="abc_wanted1").write()
    flat(PiSession(root, session_id="x-wanted1")).write()
    found = find.find(pi.PI, "wanted1", root=root)
    assert [probe.outcome for probe in found.probes] == ["miss"]


def test_the_guard_knows_pis_root(tmp_path):
    named = tmp_path / "pi-sessions"
    roots = readguard.transcript_roots({"HOME": str(tmp_path),
                                        "USERPROFILE": str(tmp_path),
                                        "PI_CODING_AGENT_SESSION_DIR": str(named)})
    assert ("pi", str(named)) in roots
