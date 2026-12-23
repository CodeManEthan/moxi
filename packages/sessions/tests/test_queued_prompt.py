"""A prompt the person typed while the agent worked, and when a user message was sent.

The lines are copied from a live Claude Code 2.1.357 record with their words and ids
changed. A prompt typed mid-turn is an `attachment` line of type `queued_command`, its
origin inside the attachment and its `timestamp` the typing; one that waited for the
turn's end is a `user` line with `promptSource` `queued`, its `timestamp` the joining and
`sentAtMs` the typing. The rule the tests carry: such a prompt whose own origin says
`human` is a user message whose writer is `person`, for every read; `sent` is when it was
typed, or None where the record doesn't say; a queued notification reads as before.
"""

from __future__ import annotations

import pytest

from moxi_sessions import api, claude
from moxi_sessions.read import records, records_back
from moxi_sessions.shape import UNKNOWN, Message, Other, from_json, to_json
from moxi_sessions.source import Source
from moxi_sessions.testing import ClaudeTranscript

TYPED_AT = "2026-12-23T05:11:33.945Z"
JOINED_AT = "2026-12-23T05:11:35.042Z"
TYPED_MS = 1798002743813
TYPED = claude.parse_timestamp(TYPED_AT)


@pytest.fixture
def transcript(projects) -> ClaudeTranscript:
    return ClaudeTranscript(projects)


def source(t: ClaudeTranscript) -> Source:
    return Source("claude", str(t.write()), t.session_id, t.agent_id)


def enqueue(t: ClaudeTranscript, text: str, at: str = TYPED_AT) -> int:
    return t.add({"type": "queue-operation", "operation": "enqueue", "timestamp": at,
                  "sessionId": t.session_id, "content": text})


def removed(t: ClaudeTranscript, text: str) -> int:
    return t.add({"type": "queue-operation", "operation": "remove", "timestamp": JOINED_AT,
                  "sessionId": t.session_id, "content": text, "reason": "absorbed_mid_turn",
                  "commandUuid": "11111111-2222-4333-8444-555555555555",
                  "deliveryId": "66666666-7777-4888-8999-000000000000"})


def dequeued(t: ClaudeTranscript) -> int:
    return t.add({"type": "queue-operation", "operation": "dequeue", "timestamp": JOINED_AT,
                  "sessionId": t.session_id})


def queued_command(t: ClaudeTranscript, prompt=" a word typed mid-turn", *,
                   origin: object = {"kind": "human"}, typed: str | None = TYPED_AT,
                   **fields) -> int:
    """The live attachment, its words changed. `origin` None leaves it out."""
    attachment: dict = {"type": "queued_command", "prompt": prompt,
                        "source_uuid": "11111111-2222-4333-8444-555555555555",
                        "delivery_id": "66666666-7777-4888-8999-000000000000",
                        "commandMode": "prompt", "humanTurn": True}
    if origin is not None:
        attachment["origin"] = origin
    if typed is not None:
        attachment["timestamp"] = typed
    line = {"parentUuid": "aaaaaaaa-0000-4000-8000-000000000001", "isSidechain": t.sidechain,
            "attachment": attachment, "type": "attachment",
            "uuid": "aaaaaaaa-0000-4000-8000-000000000002", "timestamp": typed or TYPED_AT,
            "rendered": [{"content": "<system-reminder>\nThe user sent a new message while "
                                     "you were working:\nwords\n</system-reminder>"}],
            "renderedRole": "system", "session_id": t.session_id, "userType": "external",
            "dataFlowOn": True}
    if t.agent_id is not None:
        line["agentId"] = t.agent_id
    line.update(fields)
    return t.add(line)


def prompt_line(t: ClaudeTranscript, text="words of a prompt", *, source: str | None,
                at: str = JOINED_AT, origin: str | None = "human", **fields) -> int:
    """A live user prompt line, its words changed; `source` None leaves out
    `promptSource`."""
    line = {"parentUuid": "aaaaaaaa-0000-4000-8000-000000000003", "isSidechain": False,
            "promptId": "bbbbbbbb-0000-4000-8000-000000000001", "type": "user",
            "message": {"role": "user", "content": text},
            "uuid": "aaaaaaaa-0000-4000-8000-000000000004", "timestamp": at,
            "permissionMode": "auto", "turnOrigin": "human",
            "turnPromptId": "bbbbbbbb-0000-4000-8000-000000000001",
            "turnPosition": {"promptIndex": 3, "turnIndex": 4}, "userType": "external",
            "dataFlowOn": True, "sessionId": t.session_id}
    if origin is not None:
        line["origin"] = {"kind": origin}
    if source is not None:
        line["promptSource"] = source
    line.update(fields)
    return t.add(line)


def user_messages(recs) -> list[Message]:
    return [r for r in recs if isinstance(r, Message) and r.role == "user"]


def only(t: ClaudeTranscript) -> Message:
    [message] = user_messages(records(source(t)))
    return message


# --- when it was sent ---------------------------------------------------------------------

def test_a_prompt_that_did_not_wait_was_sent_at_its_line(transcript):
    prompt_line(transcript, source="typed", at=TYPED_AT)
    message = only(transcript)
    assert message.sent == message.time == TYPED


@pytest.mark.parametrize("queue", ["none", "its own", "two that fit"])
def test_a_prompt_that_waited_mid_turn_was_sent_when_it_was_typed(transcript, queue):
    if queue != "none":
        enqueue(transcript, " a word typed mid-turn")
    if queue == "two that fit":
        enqueue(transcript, " a word typed mid-turn", "2026-12-23T05:11:34.100Z")
    if queue != "none":
        removed(transcript, " a word typed mid-turn")
    transcript.tool_result(transcript.request().tool_use("Bash", {"command": "sleep 40"}),
                           "")
    queued_command(transcript)
    message = only(transcript)
    assert message.sent == TYPED
    assert message.time == TYPED            # its line's own time, the typing as well


@pytest.mark.parametrize("queue", ["none", "its own", "two that fit"])
def test_a_prompt_that_waited_for_the_turns_end_was_sent_at_its_sent_at_ms(
        transcript, queue):
    if queue != "none":
        enqueue(transcript, "words of a prompt", "2026-12-23T05:12:23.814Z")
    if queue == "two that fit":
        enqueue(transcript, "words of a prompt", "2026-12-23T05:12:24.000Z")
    if queue != "none":
        dequeued(transcript)
    prompt_line(transcript, source="queued", sentAtMs=TYPED_MS)
    message = only(transcript)
    assert message.sent == TYPED_MS / 1000
    assert message.time == claude.parse_timestamp(JOINED_AT)


@pytest.mark.parametrize("queue", ["none", "its own", "two that fit"])
def test_a_waited_prompt_whose_own_line_has_no_typing_time_has_none(transcript, queue):
    if queue != "none":
        enqueue(transcript, "words of a prompt")
    if queue == "two that fit":
        enqueue(transcript, "words of a prompt")
    if queue != "none":
        dequeued(transcript)
    prompt_line(transcript, source="queued")
    assert only(transcript).sent is None


@pytest.mark.parametrize("millis", ["1798002743813", True, None, float("nan")])
def test_a_sent_at_ms_that_is_no_number_gives_none(transcript, millis):
    prompt_line(transcript, source="queued", sentAtMs=millis)
    assert only(transcript).sent is None


def test_a_mid_turn_prompt_with_no_typing_time_has_none(transcript):
    queued_command(transcript, typed=None)
    message = only(transcript)
    assert message.sent is None and api.writer(message) == "person"


@pytest.mark.parametrize("prompt_source", [None, "system", "elsewhere"])
def test_a_line_that_does_not_say_it_was_sent_as_typed_or_queued_has_none(
        transcript, prompt_source):
    prompt_line(transcript, source=prompt_source, sentAtMs=TYPED_MS)
    assert only(transcript).sent is None


def test_other_roles_and_harnesses_say_nothing_of_it(transcript):
    transcript.request().text("an answer")
    [answer] = [r for r in records(source(transcript)) if isinstance(r, Message)]
    assert answer.sent is UNKNOWN
    assert Message(harness="codex").sent is UNKNOWN


def test_sent_goes_through_the_json_form(transcript):
    prompt_line(transcript, source="queued", sentAtMs=TYPED_MS)
    prompt_line(transcript, source=None)
    first, second = user_messages(records(source(transcript)))
    assert from_json(to_json(first)).sent == TYPED_MS / 1000
    assert from_json(to_json(second)).sent is None


# --- a prompt typed mid-turn is the person's message --------------------------------------

def test_a_human_queued_command_is_the_persons_message(transcript):
    line = queued_command(transcript)
    message = only(transcript)
    assert (message.role, message.text, message.content_kinds) == \
        ("user", " a word typed mid-turn", ("text",))
    assert message.injected is False and message.origin_kind == "human"
    assert api.writer(message) == "person"
    assert (message.raw_kind, message.at["line"]) == ("attachment", line)
    assert message.time == message.sent == TYPED


def test_its_text_as_blocks_is_joined(transcript):
    queued_command(transcript, [{"type": "text", "text": "first"},
                                {"type": "image", "source": {"type": "base64", "data": ""}},
                                {"type": "text", "text": "second"}, "not a block"])
    message = only(transcript)
    assert message.text == "first\nsecond"
    assert message.content_kinds == ("text", "image", "text")
    assert api.writer(message) == "person"


@pytest.mark.parametrize("origin", [
    {"kind": "task-notification"},             # a task's notification, as the page shows it
    {"kind": "peer"},                          # another kind
    {"kind": "a kind not known"},
    {"kind": None},
    "human",                                   # not an object
    None,                                      # no origin
])
def test_a_queued_command_of_another_origin_or_none_reads_as_before(transcript, origin):
    line = queued_command(transcript, "<task-notification>\n<task-id>b1</task-id>",
                          origin=origin)
    [record] = list(records(source(transcript)))
    assert isinstance(record, Other) and record.recognised is True
    assert record.at["line"] == line
    assert user_messages(records(source(transcript), kinds={"message"})) == []


def test_a_queued_command_with_no_prompt_reads_as_before(transcript):
    queued_command(transcript, prompt=None)
    [record] = list(records(source(transcript)))
    assert isinstance(record, Other)


def test_another_attachment_reads_as_before(transcript):
    transcript.attachment({"type": "prompt_snapshot", "origin": {"kind": "human"}})
    [record] = list(records(source(transcript)))
    assert isinstance(record, Other)


def test_a_meta_queued_command_is_the_harnesss(transcript):
    queued_command(transcript, isMeta=True)
    assert api.writer(only(transcript)) == "harness"


def test_the_bytes_test_lets_the_live_form_through(transcript):
    queued_command(transcript)
    assert claude.may_be_typed(transcript.lines[-1].encode())
    _request, recs, _turn = claude.line_records(transcript.lines[-1].encode(),
                                                position={"line": 1, "offset": 0})
    assert [api.writer(r) for r in recs] == ["person"]


# --- every read gives it ------------------------------------------------------------------

def mixed(t: ClaudeTranscript) -> None:
    prompt_line(t, "run the sleep", source="typed", at="2026-12-23T05:11:19.236Z")
    call = t.request().tool_use("Bash", {"command": "sleep 40"})
    enqueue(t, " a word typed mid-turn")
    removed(t, " a word typed mid-turn")
    t.tool_result(call, "")
    queued_command(t)
    queued_command(t, "<task-notification>", origin={"kind": "task-notification"})
    t.request().text("DONE")
    t.turn_duration()
    enqueue(t, "words of a prompt", "2026-12-23T05:12:23.814Z")
    dequeued(t)
    prompt_line(t, source="queued", sentAtMs=TYPED_MS)
    t.request().text("Received.")


def said(recs) -> list[tuple]:
    # A back read numbers no line it needn't, so the place is the line's offset.
    return [(m.at["offset"], m.text, m.time, m.sent, api.writer(m))
            for m in user_messages(recs)]


@pytest.mark.parametrize("kinds", [None, {"message"}, {"message", "request"},
                                   {"message", "hook"}, {"message", "marker"},
                                   {"message", "skill_load"}])
def test_each_read_that_asks_for_messages_gives_the_same_prompts(transcript, kinds):
    mixed(transcript)
    src = source(transcript)
    forward = said(records(src, kinds=kinds))
    assert [(text, writer) for _line, text, _time, _sent, writer in forward] == [
        ("run the sleep", "person"), (" a word typed mid-turn", "person"),
        ("words of a prompt", "person")]
    assert [sent for *_rest, sent, _writer in forward] == [
        claude.parse_timestamp("2026-12-23T05:11:19.236Z"), TYPED, TYPED_MS / 1000]
    assert said(records_back(src, kinds=kinds)) == forward[::-1]
    assert said(claude.read_records(src.path, kinds=kinds)) == forward
    assert said(records(src)) == forward


def test_a_read_that_asks_for_no_message_gets_no_other_in_its_place(transcript):
    mixed(transcript)
    src = source(transcript)
    whole = [r for r in records(src) if r.kind == "other"]
    assert [r for r in records(src, kinds={"other"})] == whole
    assert not any(r.raw_kind == "attachment" and r.at["line"] == 6 for r in whole)


def test_a_subagents_record_gives_it_too(transcript):
    transcript.user("start")
    sub = transcript.subagent()
    sub.user("the task")
    queued_command(sub)
    transcript.write()
    src = Source("claude", str(sub.write()), transcript.session_id, sub.agent_id)
    message = user_messages(records(src))[-1]
    assert (message.agent_id, api.writer(message), message.sent) == \
        (sub.agent_id, "person", TYPED)
    assert said(records_back(src, kinds={"message"}))[0] == said([message])[0]
