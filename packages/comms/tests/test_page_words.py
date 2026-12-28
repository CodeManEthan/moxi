"""The comms page's read routes show the prose and any separate operator quotes."""

import json

import pytest

from moxi_comms import message_file, words

from test_page import run
from test_page_acts import send
from test_page_messages import (  # noqa: F401 -- fixtures, found by pytest by name
    MAIN, backend, get_with_query, post, today)


def read(path):
    status, body = run(get_with_query(path))
    assert status == 200 and body["state"] == "up", body
    return body


def assert_body(entry, text, said, asked):
    assert entry["text"] == text
    assert entry["said"] == said
    assert entry["asked"] == asked


def assert_page_reads(mid, text, said=None, asked=None, *, owed):
    for path in ("/api/messages", f"/api/queue?name={MAIN}", f"/api/thread?a={MAIN}"):
        (entry,) = read(path)["messages"]
        assert entry["message_id"] == mid
        assert_body(entry, text, said, asked)
    entries = read("/api/mail-state")["owed"]
    if owed:
        (entry,) = entries
        assert entry["message_id"] == mid
        assert_body(entry, text, said, asked)
    else:
        assert entries == []


@pytest.mark.parametrize(("text", "carries_words"), [
    pytest.param("B first.", True, id="one-line"),
    pytest.param("B first.\nThen A.", True, id="several-lines"),
    pytest.param("  B first.\n\n \nThen A.  \n", True, id="blank-lines"),
    pytest.param("\n".join(f"Line {number}" for number in range(1, 10)), False, id="nine-lines"),
])
def test_page_send_reads_as_its_prose(rig, today, text, carries_words):
    answer = send(text=text)
    assert answer["outcome"] == "sent", answer
    mid = answer["message_id"]
    assert (words.parse(rig.record.get_message(mid).content) is not None) == carries_words
    rig.daemon.books.add(MAIN, mid)
    assert_page_reads(mid, text, owed=False)


RELAY = '::words {"said": ["B first.", "Then A."]}'
QUESTION = "Which lands first?"
ASKED = '::words {"said": ["B first."], "asked": "Which lands first?"}'
LOOKALIKE = '::words {"said": ["B first."], "extra": true}'


@pytest.mark.parametrize(("body", "text", "said", "asked"), [
    pytest.param(f"Release order.\n{ASKED}", "Release order.", ["B first."], QUESTION, id="ask"),
    pytest.param(f"Release order.\n{RELAY}", "Release order.", ["B first.", "Then A."], None, id="relay"),
    pytest.param(f"Look here.\n{LOOKALIKE}", f"Look here.\n{LOOKALIKE}", None, None, id="lookalike"),
    pytest.param(f"{RELAY}\nLook here.", f"{RELAY}\nLook here.", None, None, id="middle"),
    pytest.param(f"  Release order.\r\n\r\nMore.  \r\n{RELAY}", "  Release order.\r\n\r\nMore.  ",
                 ["B first.", "Then A."], None, id="crlf"),
    pytest.param(f"Release order.\n{RELAY}\r\n \r\n", "Release order.\n \r\n",
                 ["B first.", "Then A."], None, id="trailing-blank-line"),
    pytest.param(RELAY, "", ["B first.", "Then A."], None, id="words-only"),
])
def test_agent_message_reads_as_prose_and_separate_words(rig, today, body, text, said, asked):
    sent = post(rig, rig.clock(), body, to=(MAIN, "operator"), posture="once")
    rig.daemon.books.add(MAIN, sent.id)
    assert_page_reads(sent.id, text, said, asked, owed=True)


def test_message_file_can_carry_words_beside_its_prose(rig, today, tmp_path):
    path = tmp_path / "message.json"
    path.write_text(json.dumps({"mark": message_file.MARK, "text": "Release order.",
                                "said": ["B first."]}), encoding="utf-8")
    code, out = rig.cli(["send", "--posture", "none", MAIN, "--message-file", str(path)],
                        env={"MOXI_COMMS_OPERATOR": rig.prov.operator_user_id})
    assert code == 0, out
    sent = rig.record.history(rig.names_channel)[-1]
    rig.daemon.books.add(MAIN, sent.id)
    assert_page_reads(sent.id, "Release order.", ["B first."], owed=False)
