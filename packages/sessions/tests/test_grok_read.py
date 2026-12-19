"""Forward, backward, cursor, and window reads of Grok sessions."""

from __future__ import annotations

from moxi_sessions import api
from moxi_sessions import read as read_module
from moxi_sessions.read import records, records_back, records_since, window
from moxi_sessions.reader import LIMIT
from moxi_sessions.shape import GROK, UNKNOWN
from moxi_sessions.source import Source
from moxi_sessions.testing import GrokSession


def made(tmp_path):
    session = GrokSession(tmp_path)
    session.user("first")
    session.other("background_tasks")
    session.assistant("answer", turn_id="p1")
    session.turn_end("p1")
    session.user("second")
    session.assistant("again", turn_id="p2")
    session.turn_end("p2")
    return session, Source(GROK, str(session.write()), session.session_id)


def test_forward_and_backward_reads_agree(tmp_path):
    session, source = made(tmp_path)
    with records(source) as read:
        forward = list(read)
    with records_back(source) as read:
        backward = list(read)
    assert backward == list(reversed(forward))
    assert [record.turn_id for record in forward[:5]] == ["p1", UNKNOWN, "p1", "p1", "p1"]
    assert [record.turn_id for record in forward[5:]] == ["p2", "p2", "p2", "p2"]


def test_backward_read_honours_its_byte_limit(tmp_path, monkeypatch):
    _, source = made(tmp_path)

    def forward_read_would_be_a_bug(*args, **kwargs):
        raise AssertionError("a backward Grok read used the forward file reader")

    monkeypatch.setattr(read_module, "_file_records", forward_read_would_be_a_bug)
    with records_back(source, block=1024, limit=1024) as read:
        assert list(read)
        assert read.ended == LIMIT


def test_a_cursor_does_not_pass_a_held_prompt(tmp_path):
    session = GrokSession(tmp_path)
    session.user("waiting")
    session.write()
    source = Source(GROK, str(session.path), session.session_id)

    first = records_since(source)
    assert first.records == () and first.complete is True
    session.assistant("now named", turn_id="p1")
    session.flush()
    second = records_since(source, first.cursor)
    assert [record.turn_id for record in second.records] == ["p1", "p1"]
    assert second.complete is True


def test_a_read_until_complete_ends_on_a_prompt_with_no_turn(tmp_path):
    """The calls usage's index makes: from no cursor, then from each cursor handed back,
    until a batch is complete."""
    session, source = made(tmp_path)
    session.user("cancelled before its turn")
    session.other("background_tasks")
    session.flush()
    read, cursor = [], None
    for _ in range(len(session.lines)):
        batch = records_since(source, cursor, kinds=("request", "marker", "limits"))
        read.extend(batch.records)
        cursor = batch.cursor
        if batch.complete:
            break
    else:
        raise AssertionError("the read never said complete")
    assert [record.turn_id for record in read if record.kind == "marker"] == ["p1", "p2"]

    again = records_since(source, cursor)
    assert again.complete is True and again.records == () and again.cursor == cursor


def test_bounded_reads_of_a_held_prompt_always_move_on_and_end(tmp_path):
    session, source = made(tmp_path)
    session.user("replaced")
    session.user("waiting")
    for _ in range(5):
        session.other("background_tasks")
    session.flush()
    with records(source) as whole:
        expected = list(whole)[:-6]
    for bound in (1, len(session.lines[0]) + 1, 400, 900):
        read, cursor, seen = [], None, set()
        while True:
            batch = records_since(source, cursor, max_bytes=bound)
            read.extend(batch.records)
            assert batch.cursor not in seen
            seen.add(batch.cursor)
            cursor = batch.cursor
            if batch.complete:
                break
        assert read == expected


def test_a_bounded_read_stops_once_its_prompt_is_released(tmp_path):
    session = GrokSession(tmp_path)
    session.user("waiting")
    session.other("background_tasks")
    session.assistant("named", turn_id="p1")
    session.assistant("left for the next call", turn_id="p1")
    source = Source(GROK, str(session.write()), session.session_id)
    first = records_since(source, max_bytes=1)
    assert [record.turn_id for record in first.records] == ["p1", UNKNOWN, "p1"]
    assert first.complete is False
    second = records_since(source, first.cursor, max_bytes=1)
    assert [record.text for record in second.records] == ["left for the next call"]
    assert second.complete is True


def test_each_end_between_prompt_and_turn_replays_the_hold(tmp_path):
    session = GrokSession(tmp_path)
    session.user("waiting")
    source = Source(GROK, str(session.write()), session.session_id)
    first = records_since(source)
    assert first.records == () and first.complete is True
    session.other("background_tasks")
    session.flush()
    second = records_since(source, first.cursor)
    assert second.records == () and second.complete is True
    session.assistant("named", turn_id="p1")
    session.flush()
    final = records_since(source, second.cursor)
    assert [record.turn_id for record in final.records] == ["p1", UNKNOWN, "p1"]
    assert [record.at["line"] for record in final.records] == [1, 2, 3]


def test_cursor_growth_and_rewrite(tmp_path):
    session, source = made(tmp_path)
    first = records_since(source)
    session.user("third")
    session.assistant("last", turn_id="p3")
    session.flush()
    grown = records_since(source, first.cursor)
    assert grown.reset is False and [r.turn_id for r in grown.records] == ["p3", "p3"]

    session.lines = session.lines[-2:]
    session.write()
    rewritten = records_since(source, grown.cursor)
    assert rewritten.reset is True and [r.turn_id for r in rewritten.records] == ["p3", "p3"]


def test_the_model_writes_its_answers_and_thoughts_and_a_prompt_has_no_known_writer(tmp_path):
    session = GrokSession(tmp_path)
    session.user("asked")
    session.thought("thinking", turn_id="p1")
    session.assistant("answered", turn_id="p1")
    source = Source(GROK, str(session.write()), session.session_id)
    with records(source, kinds=("message",)) as read:
        said = [(record.text, record.injected, api.writer(record)) for record in read]
    assert said == [("asked", UNKNOWN, "unknown"), ("thinking", False, "model"),
                    ("answered", False, "model")]


def test_window_counts_turns_from_prompts(tmp_path):
    _, source = made(tmp_path)
    shown = window(source, turns=1)
    assert [record.turn_id for record in shown.records] == ["p2", "p2", "p2", "p2"]
    assert shown.has_earlier is True
