"""History's page: the newest messages from or to one name, however busy the room was
after them. The verb and the session's tool read the same page, `skip` counts the
name's own messages, and the record is read back in steps, never whole. A message that
can't be the name's is passed over unparsed and with no author lookup, and only the
steps the page spans are kept."""

from __future__ import annotations

import threading

import pytest

from conftest import same_history_lines

from moxi_comms import attribution, directory, history_page, machine_line
from moxi_comms.mcp import tools as mcp_tools
from moxi_comms.paths import comms_db
from moxi_comms.record import Message
from moxi_comms.scoping import tag_matches

QUIET = "quiet@proj-a"
BUSY = "busy@proj-a"


@pytest.fixture
def steps(monkeypatch, rig):
    """A small read step, and every step's size as the record was asked for it by the
    test's own thread: the rig's daemon reads the same record in threads of its own."""
    monkeypatch.setattr(history_page, "READ_STEP", 3)
    asked = []
    real = rig.record.history
    reader = threading.get_ident()

    def history(channel_id, **kw):
        if threading.get_ident() == reader:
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


def full_row(db, m, identity, window):
    """`history_page._row` with no quick test: line zero parsed and the author looked up
    for every message."""
    ml = machine_line.parse(m.content)
    if ml is None or (window is not None and not history_page.in_window(m, window)):
        return None
    author = attribution.from_record(db, m)
    if author.qualified == identity:
        return (m, ml, author, "from")
    if any(tag_matches(t, identity) for t in ml.recipients):
        return (m, ml, author, "to")
    return None


#: Every kind of author a row can carry: `(author_kind, author_id, author_display)`.
AUTHORS = (
    ("identity", "busy@proj-a", "busy@proj-a"),
    ("identity", "helper", "helper"),
    ("identity", "helper@global", "helper@global"),
    ("identity", "agent-7", "agent-7"),
    ("identity", "agent-7@proj-a", "agent-7@proj-a"),
    ("identity", "Helper", "Helper"),
    ("reserved", "console", "console"),
    ("reserved", "herald@proj-a", "herald@proj-a"),
    ("operator", "900001", "operator"),
    ("user", "900001", "operator"),
    ("operator", "999999", "someone"),
    ("webhook", "w-1", "helper@proj-b"),
    ("webhook", "w-2", ""),
    ("unknown", "", ""),
    ("a-later-kind", "helper", "helper"),
)

#: Every kind of line zero: a qualified and a bare tag, `@global`, an agent-N in a
#: scope, several names, another case, a name inside a longer one, marks, the audience
#: mark, prose, the name only in the body, and no text at all.
CONTENTS = (
    "::to main@proj-a\nhi",
    "::to helper\nhi",
    "::to helper@global\nhi",
    "::to Helper\nhi",
    "::TO helper, busy@proj-a re:12 [audience:Operator] [no reply]\nhi",
    "   ::to  busy@proj-a ,helper@proj-b  [held]\nhi",
    "::to agent-7@proj-b\nhi",
    "::to agent-7, helper2\nhi",
    "::to operator\nhi",
    "::to unknown\nhi",
    "::to someone [audience:helper]\nhi",
    "::to main@proj-b\nthe body names helper and busy@proj-a",
    "a word for helper, not a machine line\n::to helper",
    "::to helper",
    "",
)

IDENTITIES = ("busy@proj-a", "helper", "helper@proj-b", "Helper", "helper2", "agent-7",
              "agent-7@proj-a", "console", "herald@proj-a", "operator", "someone",
              "unknown", "main@proj-a", "main@proj-b", "nobody@proj-a", "")


def test_the_quick_test_passes_over_only_what_the_full_reading_would(rig):
    """Over every kind of author and line zero, the page's reading picks the rows the
    full reading picks, for every name either names."""
    msgs = [Message(id=str(n), channel_id="names", author_id=author_id,
                    author_kind=kind, author_display=display, content=content,
                    timestamp="2026-12-24T00:00:00Z")
            for n, ((kind, author_id, display), content)
            in enumerate((a, c) for a in AUTHORS for c in CONTENTS)]
    with directory.connect(comms_db(), read_only=True) as db:
        picked = {}
        for identity in IDENTITIES:
            want = [full_row(db, m, identity, None) for m in msgs]
            assert [history_page._row(db, m, identity, None) for m in msgs] == want, identity
            picked[identity] = {row[3] for row in want if row is not None}
    # The full reading finds some of each name's rows, so the agreement is not one of
    # empty pages.
    for identity in ("busy@proj-a", "helper", "agent-7", "operator", "unknown",
                     "herald@proj-a"):
        assert picked[identity], identity
    assert picked["helper"] == {"from", "to"}


def test_a_message_that_cant_be_the_names_is_neither_parsed_nor_attributed(
        rig, steps, monkeypatch):
    """Only the test's own thread is counted: the rig's daemon routes the busy room's
    posts in threads of its own, and its routing parses and attributes them."""
    calls = {"parse": 0, "author": 0}
    parse, from_record = machine_line.parse, attribution.from_record
    reader = threading.get_ident()

    def counted_parse(body):
        if threading.get_ident() == reader:
            calls["parse"] += 1
        return parse(body)

    def counted_from_record(db, m):
        if threading.get_ident() == reader:
            calls["author"] += 1
        return from_record(db, m)

    busy_room(rig, 12)
    monkeypatch.setattr(machine_line, "parse", counted_parse)
    monkeypatch.setattr(attribution, "from_record", counted_from_record)
    got = tool_page(rig, QUIET, limit=2)
    assert texts(got) == []
    assert calls == {"parse": 0, "author": 0}
    assert len(steps) >= 12 // 3, "the record was read back to its start"
    assert texts(tool_page(rig, BUSY, limit=2)) == ["chatter 10", "chatter 11"]
    assert calls["author"] >= 2


def test_only_the_steps_from_the_pages_newest_row_back_are_kept(rig, steps, monkeypatch):
    """A step newer than the page's newest row is read and let go: the inherited
    audience reads only the steps the page spans."""
    kept = []
    effective = history_page._effective

    def keeping(read_steps, rows):
        kept.extend(read_steps)
        return effective(read_steps, rows)

    monkeypatch.setattr(history_page, "_effective", keeping)
    rig.post_as(QUIET, ["main@proj-a"], "the only word")
    busy_room(rig, 12)
    assert texts(tool_page(rig, QUIET, limit=1)) == ["the only word"]
    assert len(steps) >= 12 // 3
    assert len(kept) == 1
    assert "the only word" in kept[0][0].content
    kept.clear()
    rig.post_as(QUIET, ["main@proj-a"], "a later word")
    assert texts(tool_page(rig, QUIET, limit=1, skip=1)) == ["the only word"]
    assert len(kept) == 1
