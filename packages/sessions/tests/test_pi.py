"""Pi's session files: the listing, the head, the leaf's branch, requests and forks."""

from __future__ import annotations

import io
import json

import pytest

from moxi_sessions import pi
from moxi_sessions.shape import (Malformed, Marker, Message, Other, Request, ToolCall,
                                 ToolResult, UNKNOWN)
from moxi_sessions.testing import PiSession, fork, pi_usage, research_pair
from moxi_sessions.testing.pi import FORK_OWN_COST, PARENT_COST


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
    header = mapped(session.path)[0]
    assert isinstance(header, Malformed) and header.why == "bad_structure"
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


# --- names and the listing --------------------------------------------------------------------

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


def test_files_lists_pis_session_files_only(tmp_path):
    parent, child = research_pair(tmp_path)
    other = PiSession(tmp_path, session_id="elsewhere", cwd="C:\\work")
    other.user()
    other.write()
    (tmp_path / "not-a-cwd").mkdir()
    (tmp_path / "not-a-cwd" / "2026-12-10T01-53-44-506Z_x.jsonl").write_text("{}\n")
    (parent.path.parent / "notes.txt").write_text("x")
    (tmp_path / "--loose--").write_text("x")
    listed = list(pi.files(tmp_path))
    assert [(f.session_id, f.cwd_dir) for f in listed] == [
        ("elsewhere", "--C--work--"), ("parent1", "--home-you-work--"),
        ("fork1", "--home-you-work--")]
    assert listed[1].path == parent.path and listed[2].path == child.path


def test_the_kit_writes_pis_own_shapes(tmp_path):
    parent, _ = research_pair(tmp_path)
    header = json.loads(parent.path.read_text().splitlines()[0])
    assert header == {"type": "session", "version": 3, "id": "parent1",
                      "timestamp": "2026-12-10T01:53:44.506Z", "cwd": "/home/you/work"}
