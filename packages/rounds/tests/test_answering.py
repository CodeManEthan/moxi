"""Closing a question: an earlier ruling that answers it (`rule --answered-by`), the
operator's answer marked on it until an agent words it, who is told, taking the mark
back, telling a question's asker of its ruling, and the page's acts that do these."""

from __future__ import annotations

import json
import shlex
import sqlite3

import pytest
from conftest import operator_words
from test_page_acts import (  # noqa: F401 -- the kit is a fixture
    PROJECT, ROUND, SAID, kit)
from test_page_answers import (  # noqa: F401 -- the fixtures
    OTHER, Comms, comms, draft, events_of, rounds, send)
from test_references import SESSION

from moxi_rounds import (answering, asking, cli, folders, index, marking, pageacts, paths,
                         questions, ruling)
from moxi_rounds.errors import BadArgument, Refused
from moxi_rounds.pageacts import ANSWERED_BY, EACH, RECORDED, WORDS

OPERATOR_SAID = "comms:7654321"


def question(holder, item):
    name, held, _lead = answering.read(holder, None)
    return questions.find(held, item)


@pytest.fixture
def asked(rounds):
    """Q4 of the kit's round, asked by `asker-1`; P2 of the project, asked by the same."""
    asking.ask(ROUND, "Is the export signed?", by="asker-1", origin=SAID, blocks="B2")
    asking.ask(PROJECT, "Is the export zipped?", by="asker-1", origin=SAID)
    return rounds


# -- rule --answered-by ----------------------------------------------------------------------

def test_answered_by_a_ruling_of_the_same_round_takes_its_sentence_and_pointer(rounds):
    made = ruling.rule(ROUND, item="Q2", answered_by="C1", by="atlas-lead")

    assert made.text == "Answered by C1: The export is a CSV file."
    assert made.event["record"] == SAID
    assert made.event["answered_by"] == "C1"
    assert question(ROUND, "Q2").state == questions.RULED


def test_answered_by_a_standing_ruling_closes_a_question_of_the_list(rounds):
    made = ruling.rule(PROJECT, item="P1", answered_by="S1", by="atlas-lead")

    assert made.text == "Answered by S1: Times are shown in the reader's zone."
    assert question(PROJECT, "P1").state == questions.RULED


def test_answered_by_a_ruling_of_another_round(rounds):
    ruling.rule(OTHER, text="Each year is reported on its own.", said="the operator's words",
                record=SAID, by="tax-lead")

    made = ruling.rule(ROUND, item="Q2", answered_by=f"{OTHER}:C1", by="atlas-lead")

    assert made.text == f"Answered by {OTHER}:C1: Each year is reported on its own."


def test_answered_by_a_ruling_replaced_is_refused_naming_the_one_in_its_place(rounds):
    ruling.rule(ROUND, text="The export is a TSV file.", said="the operator's words",
                supersedes="C1", record=SAID, by="atlas-lead")

    with pytest.raises(Refused) as refused:
        ruling.rule(ROUND, item="Q2", answered_by="C1", by="atlas-lead")

    assert "was replaced by C2" in refused.value.unmet[0].reason
    assert "--answered-by C2" in refused.value.unmet[0].fix


def test_answered_by_a_ruling_taken_back_is_refused(rounds):
    ruling.rule(ROUND, item="revoke:C1", record=SAID, by="atlas-lead")

    with pytest.raises(Refused) as refused:
        ruling.rule(ROUND, item="Q2", answered_by="C1", by="atlas-lead")

    assert "was taken back by C2" in refused.value.unmet[0].reason


@pytest.mark.parametrize(("item", "more", "says"), [
    (None, {}, "Q<n> or P<n>"),
    ("Q2", {"text": "yes"}, "--text"),
    ("Q2", {"record": SAID}, "--record"),
])
def test_answered_by_takes_no_sentence_or_pointer_of_its_own(rounds, item, more, says):
    with pytest.raises(BadArgument) as bad:
        ruling.rule(ROUND, item=item, answered_by="C1", by="atlas-lead", **more)

    assert says in str(bad.value.reason) + str(bad.value.fix)


def test_a_rounds_ruling_named_alone_on_a_project_is_refused(rounds):
    with pytest.raises(BadArgument):
        ruling.rule(PROJECT, item="P1", answered_by="C1", by="atlas-lead")


# -- the answered mark and who is told -------------------------------------------------------

def test_an_answer_marks_the_question_and_tells_its_asker(asked, comms):
    done = answering.mark_answered(ROUND, "Q4", record=OPERATOR_SAID, by="comms",
                                   comms=comms)

    assert done.told == "asker-1"
    found = question(ROUND, "Q4")
    assert found.state == questions.OPEN
    assert found.answered.record == OPERATOR_SAID and found.answered.told == "asker-1"
    [message] = comms.to("asker-1")
    # rule copies the words from the message, so the command holds no --said.
    assert f"moxi rounds rule {ROUND} Q4 --text TEXT --record {OPERATOR_SAID}" in message
    assert "--said" not in message and answering.COPIED not in message
    assert ("Word it and record it, TEXT being your wording; rule copies the operator's "
            "words from the message:") in message
    assert f"moxi rounds mark {ROUND} Q4 --reopen" in message


def test_a_question_marked_answered_already_is_worded_with_the_operators_words(asked):
    answering.mark_answered(ROUND, "Q4", record=OPERATOR_SAID, by="comms", comms=None)
    _name, held, _lead = answering.read(ROUND, None)

    why = answering.unmarkable(question(ROUND, "Q4"), held, "Q4", ROUND, answered=True)

    assert why is not None
    assert why.fix == f"moxi rounds rule {ROUND} Q4 --text TEXT --record {OPERATOR_SAID}"
    assert "worded and recorded with rule, which copies the operator's words from the " \
           "message, or the mark taken back" in why.reason
    assert "copied unchanged" not in why.reason


#: A pointer of each shape whose words no message carries, so rule takes them in --said.
TYPED_POINTERS = ("page:rounds/k3J9xQ2aZf1T@2026-11-21T04:18:05Z",
                  SESSION, "https://example.com/notes#answer",
                  "file:design.md#answer")


@pytest.mark.parametrize("record", [OPERATOR_SAID, "comms:12", pageacts.THIS_MESSAGE])
def test_a_command_at_a_message_leaves_said_out(record):
    command = answering.wording(ROUND, "Q4", record)

    assert command == f"moxi rounds rule {ROUND} Q4 --text TEXT --record {record}"
    assert answering.from_message(record)
    assert answering.about_said(record) == f"; {answering.FROM_MESSAGE}"


@pytest.mark.parametrize("record", TYPED_POINTERS)
def test_a_command_at_any_other_pointer_keeps_said(record):
    command = answering.wording(ROUND, "Q4", record)

    assert command == f"moxi rounds rule {ROUND} Q4 --text TEXT --said SAID --record {record}"
    assert not answering.from_message(record)
    assert answering.about_said(record) == f". {answering.COPIED}"


def test_the_placeholder_pointer_says_when_said_goes_in():
    assert answering.wording(ROUND, "Q4", "PTR") == (
        f"moxi rounds rule {ROUND} Q4 --text TEXT [--said SAID unless PTR is "
        "comms:<digits>] --record PTR")


@pytest.mark.parametrize("record", TYPED_POINTERS)
def test_an_answer_at_any_other_pointer_tells_the_agent_said_and_copied(asked, comms,
                                                                       record):
    answering.mark_answered(ROUND, "Q4", record=record, by="comms", comms=comms,
                            words="yes, signed")
    _name, held, _lead = answering.read(ROUND, None)

    [message] = comms.to("asker-1")
    assert f"moxi rounds rule {ROUND} Q4 --text TEXT --said SAID --record {record}" in message
    assert f"TEXT being your wording. {answering.COPIED}:" in message
    why = answering.unmarkable(question(ROUND, "Q4"), held, "Q4", ROUND, answered=True)
    assert why.fix == f"moxi rounds rule {ROUND} Q4 --text TEXT --said SAID --record {record}"
    assert f"worded and recorded with rule, {answering.COPIED}, or the mark" in why.reason


def test_a_reply_that_may_answer_several_questions_leaves_said_out(asked):
    listed = [(ROUND, question(ROUND, "Q4")), (PROJECT, question(PROJECT, "P2"))]

    text = answering.replied_text(OPERATOR_SAID, listed)

    assert "--said" not in text and answering.COPIED not in text
    assert ("TEXT being your wording; rule copies the operator's words from the "
            "message:") in text
    assert f"moxi rounds rule {PROJECT} P2 --text TEXT --record {OPERATOR_SAID}" in text


def test_the_printed_command_records_the_messages_words(asked, comms, real_heard,
                                                        monkeypatch):
    from moxi_rounds import telling

    monkeypatch.setattr(telling, "comms_api", lambda: comms)
    number = 7654321
    real_heard.answers[number] = operator_words(number, ("yes, signed",),
                                                "Is the export signed?")
    answering.mark_answered(ROUND, "Q4", record=OPERATOR_SAID, by="comms", comms=comms)
    [message] = comms.to("asker-1")
    [printed] = [line.strip() for line in message.splitlines()
                 if line.strip().startswith("moxi rounds rule")]
    argv = ["It is signed." if word == "TEXT" else word for word in shlex.split(printed)]

    assert cli.main([*argv[2:], "--as", "atlas-lead"]) == 0

    _name, held, _lead = answering.read(ROUND, None)
    made = held.rulings[-1]
    assert (made.rules, made.text, made.record) == ("Q4", "It is signed.", OPERATOR_SAID)
    assert (made.said, made.said_from) == ('Asked: "Is the export signed?" Said: '
                                           '"yes, signed"', "message")
    assert questions.find(held, "Q4").state != questions.OPEN


def test_an_asker_comms_refuses_falls_back_to_the_rounds_lead(asked, comms):
    comms.refuse["asker-1"] = "never-bound"

    done = answering.mark_answered(ROUND, "Q4", record=OPERATOR_SAID, by="comms",
                                   comms=comms)

    assert done.told == "atlas-lead"
    assert done.tries == ({"to": "asker-1", "refused": "never-bound"},)


def test_a_question_of_the_list_falls_back_to_the_projects_lead(asked, comms, monkeypatch):
    comms.refuse["asker-1"] = "never-bound"
    monkeypatch.setattr(answering, "read", _with_lead(answering.read, "atlas-chief"))

    done = answering.mark_answered(PROJECT, "P2", record=OPERATOR_SAID, by="comms",
                                   comms=comms)

    assert done.told == "atlas-chief"


def _with_lead(read, lead):
    def reading(holder, settings):
        name, held, _lead = read(holder, settings)
        return name, held, lead
    return reading


def test_with_nobody_to_tell_the_mark_stands_with_the_words(asked):
    done = answering.mark_answered(ROUND, "Q4", record=OPERATOR_SAID, by="comms",
                                   comms=None, words="yes, signed")

    assert done.told is None
    found = question(ROUND, "Q4")
    assert found.answered.words == "yes, signed" and found.answered.told is None
    assert answering.listed_as(found.answered) == answering.NOBODY_TOLD


def test_a_question_marked_answered_already_takes_no_second_mark(asked, comms):
    answering.mark_answered(ROUND, "Q4", record=OPERATOR_SAID, by="comms", comms=comms)

    with pytest.raises(Refused):
        answering.mark_answered(ROUND, "Q4", record="comms:7654322", by="comms",
                                comms=comms)
    assert len(comms.sent) == 1


def test_a_ruling_ends_the_mark(asked, comms):
    answering.mark_answered(ROUND, "Q4", record=OPERATOR_SAID, by="comms", comms=comms)

    ruling.rule(ROUND, item="Q4", text="It is signed.", said="the operator's words",
                record=OPERATOR_SAID, by="asker-1")

    found = question(ROUND, "Q4")
    assert found.state == questions.RULED and found.answered is None


def test_a_replied_mark_ends_with_an_answered_one(asked):
    answering.write_marks(ROUND, [{"id": "Q4", "record": OPERATOR_SAID, "told": None}],
                          answered=False, by="comms")
    assert question(ROUND, "Q4").replied.record == OPERATOR_SAID

    answering.write_marks(ROUND, [{"id": "Q4", "record": OPERATOR_SAID, "told": None}],
                          answered=True, by="comms")

    found = question(ROUND, "Q4")
    assert found.replied is None and found.answered is not None


def test_one_message_per_name_for_several_questions():
    sent = Comms()

    told, _tries = answering.tell_each(sent, {"a": ["x", "y"], "b": ["x"], "c": ["y"]},
                                       lambda name, keys: ",".join(keys))

    assert told == {"a": "x", "b": "x", "c": "y"}
    assert [text for _m, _n, _to, text in sent.sent] == ["a,b", "c"]


def _indexed(holder, item):
    """The body the index keeps for `item` of `holder`."""
    project, _sep, slug = holder.partition("/")
    home = folders.home(project)
    summary = index.read(home.project, home.rounds_dir, slug or None)
    return next(one.body for one in summary.of(index.QUESTION) if one.id == item)


def test_the_index_keeps_the_answered_mark_of_a_rounds_question(asked, comms):
    answering.mark_answered(ROUND, "Q4", record=OPERATOR_SAID, by="comms", comms=comms,
                            words="yes, signed")

    kept = _indexed(ROUND, "Q4")["answered"]
    assert (kept["record"], kept["words"], kept["told"], kept["by"]) == (
        OPERATOR_SAID, "yes, signed", "asker-1", "comms")


def test_the_index_keeps_the_replied_mark_of_a_lists_question(asked):
    answering.write_marks(PROJECT, [{"id": "P2", "record": OPERATOR_SAID, "told": None}],
                          answered=False, by="comms")

    body = _indexed(PROJECT, "P2")
    assert (body["replied"]["record"], body["replied"]["told"]) == (OPERATOR_SAID, None)
    assert "answered" not in body


def test_a_question_with_no_mark_has_none_in_the_index(asked):
    assert not {"answered", "replied", "put"} & set(_indexed(ROUND, "Q4"))


def test_a_ruling_takes_the_mark_out_of_the_index(asked, comms):
    answering.mark_answered(ROUND, "Q4", record=OPERATOR_SAID, by="comms", comms=comms)

    marking.reopen(ROUND, "Q4", by="asker-1")

    assert "answered" not in _indexed(ROUND, "Q4")


def test_a_row_made_before_the_marks_were_kept_reads_them_from_the_log(asked, comms):
    answering.mark_answered(ROUND, "Q4", record=OPERATOR_SAID, by="comms", comms=comms)
    conn = sqlite3.connect(paths.index_file())
    with conn:
        for item_id, body in conn.execute(
                "SELECT id, body FROM items WHERE kind = 'question'").fetchall():
            body = json.loads(body)
            body.pop("answered", None)
            conn.execute("UPDATE items SET body = ? WHERE id = ?",
                         (json.dumps(body), item_id))
        conn.execute("UPDATE logs SET derived = ?", (index.DERIVED - 1,))
    conn.close()

    assert _indexed(ROUND, "Q4")["answered"]["record"] == OPERATOR_SAID


# -- taking the mark back --------------------------------------------------------------------

def test_reopen_takes_back_the_answered_mark_of_a_rounds_question(asked, comms):
    answering.mark_answered(ROUND, "Q4", record=OPERATOR_SAID, by="comms", comms=comms)

    marked = marking.reopen(ROUND, "Q4", by="asker-1")

    assert marked.question.state == questions.OPEN and marked.question.answered is None


def test_reopen_takes_back_the_answered_mark_of_a_lists_question(asked, comms):
    answering.mark_answered(PROJECT, "P2", record=OPERATOR_SAID, by="comms", comms=comms)

    assert cli.main(["mark", PROJECT, "P2", "--reopen", "--as", "asker-1"]) == 0

    assert question(PROJECT, "P2").answered is None


def test_reopen_of_a_lists_question_not_marked_is_refused(asked):
    with pytest.raises(Refused):
        marking.reopen(PROJECT, "P2", by="asker-1")


# -- telling the asker of a ruling -----------------------------------------------------------

def test_a_ruling_recorded_by_another_tells_the_asker(asked, comms):
    made = ruling.rule(ROUND, item="Q4", text="It is signed.", said="the operator's words",
                       record=OPERATOR_SAID, by="atlas-lead")

    assert answering.tell_asker(made, by="atlas-lead", comms=comms) == "asker-1"
    [message] = comms.to("asker-1")
    assert "is ruled as C2" in message and "It is signed." in message


def test_the_asker_recording_it_is_not_told(asked, comms):
    made = ruling.rule(ROUND, item="Q4", text="It is signed.", said="the operator's words",
                       record=OPERATOR_SAID, by="asker-1")

    assert answering.tell_asker(made, by="asker-1", comms=comms) is None
    assert comms.sent == []


def test_rule_on_the_command_line_tells_the_asker(asked, comms, monkeypatch, capsys):
    from moxi_rounds import telling

    monkeypatch.setattr(telling, "comms_api", lambda: comms)

    assert cli.main(["rule", ROUND, "Q4", "--text", "It is signed.",
                     "--said", "the operator's words", "--record", OPERATOR_SAID,
                     "--as", "atlas-lead"]) == 0

    assert "told asker-1, who asked Q4, that it is ruled" in capsys.readouterr().out
    assert len(comms.to("asker-1")) == 1


# -- the page --------------------------------------------------------------------------------

def test_words_on_the_page_mark_the_question_answered_and_go_to_its_asker(asked, comms):
    one = draft(WORDS, item="Q4", text="yes, signed")

    [receipt] = send([one], comms=comms)["receipts"]

    assert receipt["state"] == RECORDED and receipt["to"] == "asker-1"
    found = question(ROUND, "Q4")
    assert found.answered.record == pageacts.pointer(one.act, receipt["at"])
    assert found.answered.words == "yes, signed"
    [message] = comms.to("asker-1")
    assert "    > yes, signed" in message
    assert f"--record {found.answered.record}" in message


def test_words_are_quoted_as_written_and_never_put_in_a_command(asked, comms):
    words = 'costs $5 and `date` too\nline two'

    send([draft(WORDS, item="Q4", text=words)], comms=comms)

    [message] = comms.to("asker-1")
    assert "    > costs $5 and `date` too\n    > line two" in message
    commands = [line for line in message.splitlines() if "moxi rounds" in line]
    assert commands and not any("$" in line or "`" in line for line in commands)


def test_words_go_to_the_agent_picked(asked, comms):
    [receipt] = send([draft(WORDS, item="Q4", text="yes")], comms=comms,
                     to="kestrel")["receipts"]

    assert receipt["to"] == "kestrel" and question(ROUND, "Q4").answered.told == "kestrel"


def test_a_picked_agent_that_refuses_falls_back_to_the_asker(asked, comms):
    comms.refuse["kestrel"] = "the daemon is down"

    [receipt] = send([draft(WORDS, item="Q4", text="yes")], comms=comms,
                     to="kestrel")["receipts"]

    assert receipt["state"] == RECORDED and receipt["to"] == "asker-1"
    found = question(ROUND, "Q4")
    assert found.answered.words == "yes" and found.answered.told == "asker-1"
    assert comms.to("kestrel") == []
    assert len(comms.to("asker-1")) == 1


def test_words_every_name_refuses_are_marked_with_nobody_told(asked, comms):
    comms.refuse["kestrel"] = "the daemon is down"
    comms.refuse["asker-1"] = "never bound"
    comms.refuse["atlas-lead"] = "the daemon is down"

    [receipt] = send([draft(WORDS, item="Q4", text="yes")], comms=comms,
                     to="kestrel")["receipts"]

    assert receipt["state"] == RECORDED and receipt["to"] is None
    assert receipt["nobody"] == "recorded; nobody to tell"
    found = question(ROUND, "Q4")
    assert found.answered.words == "yes" and found.answered.told is None


def test_words_with_no_comms_are_marked_with_nobody_told(asked):
    [receipt] = send([draft(WORDS, item="Q4", text="yes")], comms=None)["receipts"]

    assert receipt["state"] == RECORDED and receipt["to"] is None
    assert receipt["nobody"] == "recorded; nobody to tell"
    assert question(ROUND, "Q4").answered.words == "yes"


def test_words_sent_again_after_a_restart_record_once(asked, comms):
    one = draft(WORDS, item="Q4", text="yes")
    send([one], comms=comms)

    [receipt] = send([one], comms=comms)["receipts"]

    assert receipt["again"] is True
    assert sum(event["type"] == answering.ANSWERED for event in events_of(ROUND)) == 1


def test_answered_by_on_the_page_records_the_earlier_ruling(asked, comms):
    [receipt] = send([draft(ANSWERED_BY, item="Q2", ruling="C1")],
                     comms=comms)["receipts"]

    assert receipt["state"] == RECORDED
    assert receipt["ruling"]["text"] == "Answered by C1: The export is a CSV file."
    assert receipt["record"] == SAID


def test_the_page_name_is_a_parameter_of_the_pointer(asked, comms):
    one = draft(WORDS, item="Q4", text="yes")

    [receipt] = pageacts.send([one], EACH, receipts=pageacts.Receipts(), comms=comms,
                              page="connector")["receipts"]

    assert receipt["record"].startswith(f"page:connector/{one.act}@")


def test_a_drafts_ruling_is_read_from_the_post():
    [made] = pageacts.drafts_of({"act": ["a" * 43], "holder": [ROUND], "item": ["Q2"],
                                 "kind": [ANSWERED_BY], "ruling": ["C1"]})

    assert made.ruling == "C1"
