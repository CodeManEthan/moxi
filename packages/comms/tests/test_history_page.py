"""History's page: the newest messages from or to one name, however busy the room was
after them. The verb and the session's tool read the same page, `skip` counts the
name's own messages, and the record is read back in steps, never whole."""

from __future__ import annotations

import pytest

from conftest import same_history_lines

from moxi_comms import history_page
from moxi_comms.mcp import tools as mcp_tools

QUIET = "quiet@proj-a"
BUSY = "busy@proj-a"


@pytest.fixture
def steps(monkeypatch, rig):
    """A small read step, and every step's size as the record was asked for it."""
    monkeypatch.setattr(history_page, "READ_STEP", 3)
    asked = []
    real = rig.record.history

    def history(channel_id, **kw):
        asked.append(kw.get("limit"))
        return real(channel_id, **kw)

    monkeypatch.setattr(rig.record, "history", history)
    return asked


def tool_page(rig, identity, **params):
    got = mcp_tools.Tools(rig.daemon).history(identity, "no-claim",
                                             {"identity": identity, **params})
    assert not got.is_error, got.content[0].text
    return got


def texts(got):
    return [m["text"] for m in got.structured_content["messages"]]


def busy_room(rig, count):
    for n in range(count):
        rig.post_as(BUSY, ["main@proj-a"], f"chatter {n}")


def test_a_name_that_wrote_before_a_busy_hour_has_its_history(rig, steps):
    rig.post_as(QUIET, ["main@proj-a"], "the quiet one's word")
    rig.post_as("main@proj-a", [QUIET], "to the quiet one")
    busy_room(rig, 20)
    code, out = rig.cli(["history", QUIET, "--limit", "2"])
    assert code == 0, out
    assert "the quiet one's word" in out and "to the quiet one" in out
    assert "chatter" not in out and "no #names history" not in out
    got = tool_page(rig, QUIET, limit=2)
    assert texts(got) == ["the quiet one's word", "to the quiet one"]
    assert same_history_lines(got.content[0].text, out)


def test_the_limit_counts_the_names_messages_newest_last(rig, steps):
    for n in range(4):
        rig.post_as(QUIET, ["main@proj-a"], f"word {n}")
        busy_room(rig, 2)
    assert texts(tool_page(rig, QUIET, limit=3)) == ["word 1", "word 2", "word 3"]
    code, out = rig.cli(["history", QUIET, "--limit", "3"])
    assert code == 0 and "word 0" not in out and "word 1" in out, out


def test_skip_passes_over_the_names_newest_messages_not_the_rooms(rig, steps):
    for n in range(5):
        rig.post_as(QUIET, ["main@proj-a"], f"word {n}")
        busy_room(rig, 3)
    assert texts(tool_page(rig, QUIET, limit=2)) == ["word 3", "word 4"]
    assert texts(tool_page(rig, QUIET, limit=2, skip=2)) == ["word 1", "word 2"]
    assert texts(tool_page(rig, QUIET, limit=2, skip=4)) == ["word 0"]
    assert texts(tool_page(rig, QUIET, limit=2, skip=5)) == []


def test_a_name_with_no_message_in_a_long_record_reads_it_back_in_steps(rig, steps):
    busy_room(rig, 20)
    code, out = rig.cli(["history", QUIET, "--limit", "2"])
    assert code == 0 and "no #names history for quiet@proj-a." in out, out
    assert steps and set(steps) == {3}, "every read is one step, never the whole record"
    assert len(steps) >= 20 // 3, "the steps went back to the record's start"
    got = tool_page(rig, QUIET, limit=2)
    assert texts(got) == []
    assert same_history_lines(got.content[0].text, out)


def test_the_reading_stops_once_the_page_is_found(rig, steps):
    busy_room(rig, 20)
    rig.post_as(QUIET, ["main@proj-a"], "late word")
    assert texts(tool_page(rig, QUIET, limit=1)) == ["late word"]
    assert len(steps) == 1


def test_a_reply_inherits_an_audience_from_a_referent_the_page_spans(rig, steps):
    """A referent between the page's rows counts though it is another name's; one older
    than the page's oldest row is not fetched."""
    rig.post_as(QUIET, ["main@proj-a"], "early")
    ask = rig.post_as(BUSY, ["main@proj-a"], "for the operator", audience="operator")
    busy_room(rig, 4)
    reply = rig.post_as(QUIET, ["main@proj-a"], "re", reply_to=ask.id)

    def row(*limit):
        code, out = rig.cli(["history", QUIET, *limit])
        assert code == 0, out
        return next(ln for ln in out.splitlines() if ln.startswith(f"{reply.id} "))

    assert row().endswith(f"re:{ask.id} audience: operator (inherited)")
    assert row("--limit", "1").endswith(f"re:{ask.id}")
