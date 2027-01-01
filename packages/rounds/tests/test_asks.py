"""rounds' member of comms' `moxi.comms.asks`: the target a send's questions go to, the
refs and sentences checked before the post, the block, what is recorded after it, and the
marks a reply leaves, one a person sent or one that carries a words line."""

from __future__ import annotations

import shlex

import pytest
from test_page_acts import (  # noqa: F401 -- the kit is a fixture
    ENDED, PROJECT, ROUND, kit)
from test_page_answers import OTHER, Comms, rounds  # noqa: F401 -- the fixtures
from conftest import RELAY, SENDERS, operator_words
from test_references import SESSION

from moxi_rounds import (answering, api, asking, asks, folders, heard, index, log, moving,
                         questions, ruling, telling)
from moxi_rounds.cli import main

SENDER = "asker-1"


def request(**more) -> dict:
    return {"sender": SENDER, "ask": [], "asks": [], "on": None, "folder": None, **more}


def question(holder, item):
    _name, held, _lead = answering.read(holder, None)
    return questions.find(held, item)


@pytest.fixture
def told(monkeypatch):
    comms = Comms()
    monkeypatch.setattr(telling, "comms_api", lambda: comms)
    return comms


@pytest.fixture
def fake(heard_stand_in):
    """comms as a reply's test reads it: the person mark and the operator's words."""
    return heard_stand_in.fake


# -- the target ------------------------------------------------------------------------------

def test_a_send_that_names_no_question_says_whether_the_target_keeps_them(rounds):
    answer = asks.prepare(request(on=ROUND))

    assert answer["refusal"] is None and answer["uses_rounds"] is True
    assert answer["block"] == ""


def test_a_round_on_names_that_rounds_lacks_refuses_the_send(rounds):
    answer = asks.prepare(request(on=f"{PROJECT}/no-such-round", ask=["Is it?"]))

    assert "no-such-round is not a round rounds has" in answer["refusal"]


def test_the_senders_own_dir_finds_its_project(rounds, git_repo):
    answer = asks.prepare(request(folder=str(git_repo.root), ask=["Is the export signed?"]))

    assert answer["refusal"] is None and answer["plan"]["target"] == PROJECT


def test_a_sender_dir_in_no_project_keeps_no_questions(rounds, tmp_path):
    answer = asks.prepare(request(folder=str(tmp_path / "elsewhere"), ask=["Is it?"]))

    assert answer == {"refusal": None, "uses_rounds": False, "block": "", "notes": [],
                      "plan": None}


def test_no_on_and_no_sender_dir_keeps_no_questions(rounds):
    assert asks.prepare(request(ask=["Is it?"]))["uses_rounds"] is False


# -- refs ------------------------------------------------------------------------------------

def test_an_open_ref_is_put_in_the_block_with_its_options(rounds):
    answer = asks.prepare(request(on=ROUND, asks=[f"{ROUND}:Q1"]))

    assert answer["refusal"] is None
    lines = answer["block"].splitlines()
    assert lines[0] == asks.KEPT
    assert lines[1] == f"{ROUND} Q1: When does the export run?"
    assert lines[2].startswith("  a) ")
    assert answer["plan"]["asks"] == [[ROUND, "Q1"]]


def test_a_ruled_ref_refuses_the_send(rounds):
    ruling.rule(ROUND, item="Q2", text="A year.", said="the operator's words",
                record="comms:55", by="atlas-lead")

    answer = asks.prepare(request(on=ROUND, asks=[f"{ROUND}:Q2"]))

    assert f"{ROUND} Q2 is ruled as C2: A year.; leave it out" in answer["refusal"]


def test_a_ref_marked_answered_refuses_the_send(rounds):
    answering.mark_answered(ROUND, "Q2", record="comms:55", by="comms", comms=None)

    answer = asks.prepare(request(on=ROUND, asks=[f"{ROUND}:Q2"]))

    assert "the user answered it (comms:55)" in answer["refusal"]


@pytest.mark.parametrize("ref", ["Q1", f"{ROUND}:P1", f"{PROJECT}:Q1", f"{ROUND}:Q9"])
def test_a_ref_that_names_no_question_refuses_the_send(rounds, ref):
    assert asks.prepare(request(on=ROUND, asks=[ref]))["refusal"]


# -- a question asked again ------------------------------------------------------------------

def test_a_sentence_open_elsewhere_in_the_project_refuses_naming_its_ref(rounds):
    answer = asks.prepare(request(on=OTHER, ask=["when does the export run"]))

    assert answer["refusal"] == (f"already open as {ROUND} Q1; send it with --asks "
                                 f"{ROUND}:Q1")


def test_a_sentence_closed_in_a_dropped_round_refuses_naming_what_closed_it(rounds):
    answer = asks.prepare(request(on=PROJECT, ask=["Is the ledger closed  monthly ?"]))

    assert answer["refusal"] == (f"{ENDED} Q1 asked this already and was withdrawn; "
                                 "leave it out")


def test_a_sentence_reworded_passes(rounds):
    answer = asks.prepare(request(on=PROJECT, ask=["Is the ledger closed each month?"]))

    assert answer["refusal"] is None
    assert answer["block"].splitlines() == [asks.NEW, "- Is the ledger closed each month?"]


def test_a_log_that_cant_be_read_is_left_out_and_said(rounds):
    round_log = log.round_log(folders.home(PROJECT).round_dir(ENDED.partition("/")[2]))
    round_log.write_text("not a log\n", encoding="utf-8")

    answer = asks.prepare(request(on=ROUND, ask=["Is the ledger closed monthly?"]))

    assert answer["refusal"] is None
    assert answer["notes"] == ["not checked against 1 round log that couldn't be read"]


def test_prepare_refuses_a_line_break_before_anything_is_recorded(rounds):
    answer = asks.prepare(request(on=PROJECT, ask=["First line\rSecond line"]))

    assert answer["plan"] is None
    assert "line break" in answer["refusal"]
    _name, held, _lead = answering.read(PROJECT, None)
    assert all(one.text != "First line\rSecond line" for one in held.questions)


def test_prepare_refuses_a_decision_id_before_anything_is_recorded(rounds):
    answer = asks.prepare(request(on=ROUND, ask=["B1.M1"]))

    assert answer["plan"] is None
    assert "B1.M1 is a decision" in answer["refusal"]
    _name, held, _lead = answering.read(ROUND, None)
    assert all(one.text != "B1.M1" for one in held.questions)


def test_a_round_that_takes_no_new_work_refuses_before_the_post(rounds):
    answer = asks.prepare(request(on=ENDED, ask=["Is a new ledger opened?"]))

    assert answer["refusal"]


# -- after the post --------------------------------------------------------------------------

def test_record_asks_each_new_question_from_the_message_holding_no_stage(rounds):
    plan = asks.prepare(request(on=ROUND, ask=["Is the export signed?"]))["plan"]

    answer = asks.record(plan, "4242")

    assert answer["failed"] is None
    assert answer["lines"] == [f"recorded as {ROUND} Q4"]
    found = question(ROUND, "Q4")
    assert (found.origin, found.by, found.blocks) == ("comms:4242", SENDER, questions.NONE)


def test_record_puts_each_ref_with_the_message(rounds):
    plan = asks.prepare(request(on=ROUND, asks=[f"{ROUND}:Q1"]))["plan"]

    asks.record(plan, "4243")

    assert question(ROUND, "Q1").put == ("comms:4243",)
    home = folders.home(PROJECT)
    kept = index.read(home.project, home.rounds_dir, ROUND.partition("/")[2])
    assert next(one.body["put"] for one in kept.of(index.QUESTION)
                if one.id == "Q1") == ["comms:4243"]
    exported = next(one for one in api.questions(ROUND)["entries"]
                    if one["id"] == "Q1")
    assert exported["put"] == ["comms:4243"]


def test_a_put_that_fails_after_the_post_gives_the_command_that_records_it(
        rounds, monkeypatch, told, fake):
    plan = asks.prepare(request(on=ROUND, asks=[f"{ROUND}:Q1"]))["plan"]
    from moxi_rounds.errors import Locked

    real = asks.put

    def busy(*_args, **_kwargs):
        raise Locked("the round's lock", "another act", 5.0)

    monkeypatch.setattr(asks, "put", busy)
    answer = asks.record(plan, "4245")
    monkeypatch.setattr(asks, "put", real)

    command = f"moxi rounds mark {ROUND} Q1 --put --record comms:4245"
    assert answer["commands"] == [command]
    assert "Q1 not marked as put" in answer["failed"]
    assert question(ROUND, "Q1").put == ()

    assert main(["mark", ROUND, "Q1", "--put", "--record", "comms:4245"]) == 0
    assert question(ROUND, "Q1").put == ("comms:4245",)

    fake.persons.add(4246)
    reply = asks.replied({"reply_id": "4246", "referent_id": "4245", "by": "you"})
    found = question(ROUND, "Q1")
    assert found.answered.record == "comms:4246" and found.replied is None
    assert reply["lines"] == [f"{ROUND} Q1 marked answered; atlas-lead told"]


def _powershell_single(quoted: str) -> str:
    """The text a PowerShell single-quoted argument holds."""
    assert quoted.startswith("'") and quoted.endswith("'")
    return quoted[1:-1].replace("''", "'")


def test_the_recovery_command_quotes_an_apostrophe_for_the_shell_it_is_shown_in():
    sentence = "Should Alice's report be signed?"
    posix = asks._ask_command("moxi", sentence, "comms:9", shell="linux")
    windows = asks._ask_command("moxi", sentence, "comms:9", shell="win32")

    assert shlex.split(posix) == ["moxi", "rounds", "ask", "moxi", sentence,
                                  "--from", "comms:9"]
    quoted = "'Should Alice''s report be signed?'"
    assert windows == f"moxi rounds ask moxi {quoted} --from comms:9"
    assert _powershell_single(quoted) == sentence


def test_a_record_that_fails_gives_the_command(rounds, monkeypatch):
    plan = asks.prepare(request(on=PROJECT, ask=["Is the export signed?"]))["plan"]
    from moxi_rounds import asking
    from moxi_rounds.errors import Locked

    def busy(*_args, **_kwargs):
        raise Locked("the round's lock", "another act", 5.0)

    monkeypatch.setattr(asking, "ask", busy)

    answer = asks.record(plan, "4244")

    assert answer["failed"]
    assert answer["commands"] == [f"moxi rounds ask {PROJECT} 'Is the export signed?' "
                                  "--from comms:4244"]


# -- references ------------------------------------------------------------------------------

def test_references_are_checked_listed_once_and_said_read(rounds):
    answer = asks.prepare(request(on=ROUND, ask=["Is the export signed?", "Is it daily?"],
                                  see=["file:design.md#export", "comms:41", "comms:041"]))

    assert answer["refusal"] is None and answer["see"] is True
    lines = answer["block"].splitlines()
    assert lines[-3:] == ["- Is the export signed?", "- Is it daily?",
                          "See: file:design.md#export comms:41"]
    assert answer["plan"]["see"] == ["file:design.md#export", "comms:41"]


def test_a_reference_of_no_pointer_shape_or_too_many_refuse_before_the_post(rounds):
    bad = asks.prepare(request(on=ROUND, ask=["Is the export signed?"], see=["design.md"]))
    many = asks.prepare(request(on=ROUND, ask=["Is the export signed?"],
                                see=[f"comms:{n}" for n in range(1, 10)]))

    assert "--see 'design.md' is not a pointer" in bad["refusal"]
    assert "at most 8 references" in many["refusal"]


def test_a_target_that_keeps_no_questions_still_says_the_references_were_read(
        rounds, tmp_path):
    answer = asks.prepare(request(folder=str(tmp_path / "elsewhere"), ask=["Is it?"],
                                  see=["comms:41"]))

    assert (answer["uses_rounds"], answer["see"]) == (False, True)


def test_a_send_with_no_references_answers_no_see_key(rounds):
    assert "see" not in asks.prepare(request(on=ROUND, ask=["Is the export signed?"]))


def test_record_gives_each_new_question_the_references(rounds):
    plan = asks.prepare(request(on=ROUND, ask=["Is the export signed?", "Is it daily?"],
                                see=["file:design.md#export", "comms:41"]))["plan"]

    answer = asks.record(plan, "4250")

    assert answer["failed"] is None
    for line in answer["lines"]:
        found = question(ROUND, line.rpartition(" ")[2])
        assert found.see == ("file:design.md#export", "comms:41")


def test_a_ref_shows_its_references_under_its_line(rounds):
    from moxi_rounds import options

    options.fill(ROUND, "Q1", see=["file:design.md#export"], by="helper")
    answer = asks.prepare(request(on=ROUND, asks=[f"{ROUND}:Q1"]))

    lines = answer["block"].splitlines()
    assert lines[2].startswith("  a) ")
    assert lines[3] == "  see: file:design.md#export"


def test_the_recovery_command_carries_each_reference_quoted_for_its_shell():
    sentence = "Should Alice's report be signed?"
    see = ["file:design.md#export", "file:notes/it's.md#a"]
    posix = asks._ask_command("moxi", sentence, "comms:9", see=see, shell="linux")
    windows = asks._ask_command("moxi", sentence, "comms:9", see=see, shell="win32")

    assert shlex.split(posix) == ["moxi", "rounds", "ask", "moxi", sentence, "--from",
                                  "comms:9", "--see", see[0], "--see", see[1]]
    assert windows == ("moxi rounds ask moxi 'Should Alice''s report be signed?' --from "
                       "comms:9 --see 'file:design.md#export' --see "
                       "'file:notes/it''s.md#a'")


def test_a_record_that_fails_gives_the_command_with_the_references(rounds, monkeypatch):
    plan = asks.prepare(request(on=PROJECT, ask=["Is the export signed?"],
                                see=["comms:41"]))["plan"]
    from moxi_rounds.errors import Locked

    def busy(*_args, **_kwargs):
        raise Locked("the round's lock", "another act", 5.0)

    monkeypatch.setattr(asking, "ask", busy)

    answer = asks.record(plan, "4251")

    assert answer["commands"] == [f"moxi rounds ask {PROJECT} "
                                  f"{asks._quote('Is the export signed?')} "
                                  f"--from comms:4251 --see {asks._quote('comms:41')}"]


# -- a person's reply, or one with a words line ----------------------------------------------

def test_a_reply_to_a_message_that_put_one_question_marks_it_answered(rounds, told, fake):
    asks.record(asks.prepare(request(on=ROUND, ask=["Is the export signed?"]))["plan"],
                "5001")

    fake.persons.add(5002)
    answer = asks.replied({"reply_id": "5002", "referent_id": "5001", "by": "you"})

    found = question(ROUND, "Q4")
    assert found.answered.record == "comms:5002" and found.answered.told == SENDER
    assert answer["lines"] == [f"{ROUND} Q4 marked answered; {SENDER} told"]
    [message] = told.to(SENDER)
    assert f"moxi rounds rule {ROUND} Q4 --text TEXT --record comms:5002" in message
    # rule copies the operator's words from the reply, so nothing asks for SAID.
    assert "--said" not in message and answering.COPIED not in message
    assert f"TEXT being your wording; {answering.FROM_MESSAGE}:" in message


def test_a_reply_to_a_message_that_put_several_marks_each_replied(rounds, told, fake):
    asks.record(asks.prepare(request(on=ROUND, ask=["Is the export signed?"],
                                     asks=[f"{ROUND}:Q1"]))["plan"], "5003")

    fake.persons.add(5004)
    asks.replied({"reply_id": "5004", "referent_id": "5003", "by": "you"})

    for item in ("Q1", "Q4"):
        found = question(ROUND, item)
        assert found.answered is None and found.replied.record == "comms:5004"
    # Q1 was asked by atlas-lead and Q4 by the sender: one message each.
    assert len(told.to(SENDER)) == 1 and len(told.to("atlas-lead")) == 1
    for name in (SENDER, "atlas-lead"):
        [message] = told.to(name)
        assert "--text TEXT --record comms:5004" in message
        assert "--said" not in message and answering.COPIED not in message
        assert f"TEXT being your wording; {answering.FROM_MESSAGE}:" in message


def test_a_reply_to_one_question_moved_into_a_round_marks_the_arrival_answered(
        rounds, told, fake):
    asked = asking.ask(PROJECT, "Is the export signed?", by=SENDER, origin="comms:6101")
    arrived = moving.adopt(ROUND, asked.id, by="curator")
    fake.persons.add(6102)

    answer = asks.replied({"reply_id": "6102", "referent_id": "6101", "by": "you"})

    found = question(ROUND, arrived.id)
    assert found.answered.record == "comms:6102" and found.replied is None
    assert question(PROJECT, asked.id).state == questions.MOVED
    assert answer["lines"] == [f"{ROUND} {arrived.id} marked answered; {SENDER} told"]


def test_a_reply_that_meets_one_open_question_of_several_marks_it_replied(rounds, told, fake):
    plan = asks.prepare(request(on=ROUND, ask=["Is the export signed?",
                                               "Is the ledger named?"]))["plan"]
    asks.record(plan, "6201")
    answering.mark_answered(ROUND, "Q4", record="comms:6202", by="comms", comms=None)

    fake.persons.add(6203)
    answer = asks.replied({"reply_id": "6203", "referent_id": "6201", "by": "you"})

    found = question(ROUND, "Q5")
    assert found.answered is None and found.replied.record == "comms:6203"
    assert answer["lines"] == [f"{ROUND} Q5 marked replied to; {SENDER} told"]


def busy(*_args, **_kwargs):
    from moxi_rounds.errors import Locked

    raise Locked("the round's lock", "another act", 5.0)


def test_a_mark_that_fails_gives_the_command_that_copies_the_reply(rounds, monkeypatch,
                                                                   told, fake):
    asks.record(asks.prepare(request(on=ROUND, ask=["Is the export signed?"]))["plan"],
                "5001")
    fake.persons.add(5002)
    monkeypatch.setattr(answering, "write_marks", busy)

    answer = asks.replied({"reply_id": "5002", "referent_id": "5001", "by": "you"})

    assert answer["failed"].endswith(f"; {answering.FROM_MESSAGE}")
    assert "copied unchanged" not in answer["failed"]
    assert answer["commands"] == [
        f"moxi rounds rule {ROUND} Q4 --text TEXT --record comms:5002"]


@pytest.mark.parametrize("pointer", [
    "page:rounds/k3J9xQ2aZf1T@2026-11-21T04:18:05Z", SESSION,
    "https://example.com/notes#answer"])
def test_a_mark_that_fails_at_any_other_pointer_names_said_copied_unchanged(
        rounds, monkeypatch, pointer):
    monkeypatch.setattr(answering, "write_marks", busy)

    answer = asks._written({ROUND: [{"id": "Q1", "record": pointer, "told": None}]},
                           answered=True, by="you", settings=None, pointer=pointer)

    assert answer["failed"].endswith(f". {answering.COPIED}")
    assert answer["commands"] == [
        f"moxi rounds rule {ROUND} Q1 --text TEXT --said SAID --record {pointer}"]


def test_a_reply_to_a_message_that_put_nothing_marks_nothing(rounds, told):
    answer = asks.replied({"reply_id": "5006", "referent_id": "5005", "by": "you"})

    assert answer == {"lines": [], "failed": None, "commands": []}
    assert told.sent == []


# -- a reply marks only with the person mark or the operator's words ----------------------

def put_one(message="7001", sentence="Is the export signed?"):
    asks.record(asks.prepare(request(on=ROUND, ask=[sentence]))["plan"], message)


def reply(number, **more):
    return asks.replied({"reply_id": str(number), "referent_id": "7001", "by": "you",
                         **more})


def unmarked_line(ids, cause):
    got = heard.unmarked(cause, cures="connector")
    return f"Still open: {ids}. This reply marked nothing: {got.cause}. {got.cure}."


@pytest.mark.parametrize("why", [
    "it doesn't end in a ::words line.",
    "it doesn't end in a ::words line: the operator's message is longer than one "
    "carries."], ids=["short", "long"])
def test_the_operators_reply_with_the_person_mark_and_no_words_marks_answered(
        rounds, told, fake, why):
    put_one()
    fake.answers[7002] = operator_words(7002, author="operator", tier="operator",
                                        why=why)
    fake.persons.add(7002)
    fake.calls.clear()

    answer = reply(7002)

    assert question(ROUND, "Q4").answered.record == "comms:7002"
    assert answer["lines"] == [f"{ROUND} Q4 marked answered; {SENDER} told"]
    # The mark is enough: the words are never asked.
    assert fake.calls == [("attributed", 7002)]


def test_the_operators_lane_with_neither_mark_nor_words_marks_nothing(rounds, told, fake):
    put_one()
    fake.answers[7002] = operator_words(7002, author="operator", tier="operator")
    fake.calls.clear()

    answer = reply(7002, cures="cli")

    assert question(ROUND, "Q4").answered is None
    assert answer["failed"] is None and answer["commands"] == []
    [line] = answer["lines"]
    assert line == (f"Still open: {ROUND}:Q4. This reply marked nothing: it came from "
                    "the operator's own lane with neither the person mark nor the "
                    "operator's words. Reply again from your own terminal, or more "
                    "briefly from the comms page.")
    assert told.sent == []
    # The person mark first, the words second.
    assert fake.calls == [("attributed", 7002), ("operator_words", 7002)]


def test_the_chats_reply_with_no_words_line_marks_nothing_and_gives_the_line(
        rounds, told, fake):
    put_one()

    answer = reply(7002, by=RELAY, cures="connector")

    assert question(ROUND, "Q4").answered is None
    assert answer == {"lines": [unmarked_line(f"{ROUND}:Q4", operator_words(7002))],
                      "failed": None, "commands": []}
    assert answer["lines"][0].endswith(
        "Reply again with the operator's exact words: in the words field.")
    assert told.sent == []


def test_a_reply_with_a_words_line_from_the_connectors_name_marks_answered(
        rounds, told, fake):
    put_one()
    fake.answers[7002] = operator_words(7002, ("ship it",), "Is the export signed?")

    answer = reply(7002, by=RELAY, cures="connector")

    assert question(ROUND, "Q4").answered.record == "comms:7002"
    assert answer["lines"] == [f"{ROUND} Q4 marked answered; {SENDER} told"]
    [message] = told.to(SENDER)
    # The asker's message points at the reply and does not quote the words.
    assert "comms:7002" in message and "ship it" not in message


def test_a_reply_with_words_to_a_message_that_put_two_marks_both_replied_to(
        rounds, told, fake):
    asks.record(asks.prepare(request(on=ROUND, ask=["Is the export signed?"],
                                     asks=[f"{ROUND}:Q1"]))["plan"], "7001")
    fake.answers[7002] = operator_words(7002, ("both: yes",))

    reply(7002, by=RELAY, cures="connector")

    for item in ("Q1", "Q4"):
        found = question(ROUND, item)
        assert found.answered is None and found.replied.record == "comms:7002"


def test_a_reply_that_doesnt_count_to_two_questions_marks_neither(rounds, told, fake):
    asks.record(asks.prepare(request(on=ROUND, ask=["Is the export signed?"],
                                     asks=[f"{ROUND}:Q1"]))["plan"], "7001")

    answer = reply(7002, by=RELAY, cures="tool")

    for item in ("Q1", "Q4"):
        found = question(ROUND, item)
        assert found.answered is None and found.replied is None
    [line] = answer["lines"]
    assert line.startswith(f"Still open: {ROUND}:Q4, {ROUND}:Q1. This reply marked "
                           "nothing: ")
    assert told.sent == []


@pytest.mark.parametrize("cause, got, cure", [
    (heard.OWN_LANE, operator_words(7002, author="operator", tier="operator"),
     "Reply again from your own terminal, or more briefly from the comms page."),
    (heard.NOT_COUNTED, operator_words(7002, author="someone-else",
                                       why="someone-else sent it."),
     "Nothing to send: it stays open until the operator answers, or a name that may "
     f"carry their words does ({RELAY} or {SENDERS[1]})."),
    (heard.NOT_STANDING, operator_words(7002, author=SENDERS[1], tier="chosen",
                                        why="it was chosen."),
     f"Have {SENDERS[1]} provisioned as a standing identity, then reply again with the "
     "operator's words."),
    (heard.NO_WORDS, operator_words(7002),
     "Reply again with the operator's exact words: in a message file (--message-file)."),
])
def test_each_cause_gives_its_own_cure_and_only_the_last_two_ask_for_words(
        rounds, told, fake, cause, got, cure):
    put_one()
    fake.answers[7002] = got

    [line] = reply(7002, cures="cli")["lines"]

    assert heard.case(got) == cause
    assert line.endswith(f". {cure}")
    asks_words = "with the operator's" in cure
    assert asks_words == (cause in (heard.NOT_STANDING, heard.NO_WORDS))


def test_a_hand_over_with_no_cures_names_no_field(rounds, told, fake):
    put_one()

    [line] = reply(7002)["lines"]

    assert line.endswith("Reply again with the operator's exact words.")
    assert "field" not in line and "--message-file" not in line


def test_seven_open_questions_give_five_ids_newest_first_and_two_more(rounds, told, fake):
    sentences = [f"Is part {name} signed?" for name in
                 ("alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf")]
    asks.record(asks.prepare(request(on=ROUND, ask=sentences))["plan"], "7001")

    [line] = reply(7002, by=RELAY, cures="connector")["lines"]

    ids = ", ".join(f"{ROUND}:Q{number}" for number in (10, 9, 8, 7, 6))
    assert line == unmarked_line(f"{ids} and 2 more", operator_words(7002))
    assert line.count("This reply marked nothing") == 1
    assert len(line.split(". This reply")[1].split()) <= 30


def test_a_reply_to_a_message_that_put_none_never_asks_comms(rounds, told, fake):
    fake.raises = fake.DaemonOffline("comms offline: the socket is gone")
    fake.calls.clear()

    answer = asks.replied({"reply_id": "7102", "referent_id": "7101", "by": "you"})

    assert answer == {"lines": [], "failed": None, "commands": []}
    assert fake.calls == []


def test_comms_offline_with_an_open_question_fails_with_the_rule_command(
        rounds, told, fake):
    put_one()
    fake.raises = fake.DaemonOffline("comms offline: the socket is gone")

    answer = reply(7002)

    assert question(ROUND, "Q4").answered is None
    assert answer == {
        "lines": [],
        "failed": "rounds can't ask comms about this reply: comms offline: the socket "
                  "is gone",
        "commands": [f"moxi rounds rule {ROUND} Q4 --text TEXT --record comms:7002"]}
    assert "record the ruling again" not in answer["failed"]
    assert told.sent == []


@pytest.mark.parametrize("raised", ["error", "missing", "installed"])
def test_any_comms_that_cant_be_asked_fails_with_the_reason_alone(
        rounds, told, fake, monkeypatch, raised):
    put_one()
    if raised == "error":
        fake.raises = fake.DaemonError("the daemon refused the read")
    elif raised == "missing":
        fake.answers[7002] = operator_words(7002, found=False)
    else:
        monkeypatch.setattr(heard, "comms_api", lambda: (None, "comms is not installed"))

    answer = reply(7002)

    assert answer["failed"] == "rounds can't ask comms about this reply: " + {
        "error": "the daemon refused the read", "missing": "comms holds no message 7002",
        "installed": "comms is not installed"}[raised]
    assert answer["commands"] == [
        f"moxi rounds rule {ROUND} Q4 --text TEXT --record comms:7002"]
    assert question(ROUND, "Q4").answered is None


def test_comms_offline_gives_at_most_five_rule_commands_newest_first(rounds, told, fake):
    sentences = [f"Is part {name} signed?" for name in
                 ("alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf")]
    asks.record(asks.prepare(request(on=ROUND, ask=sentences))["plan"], "7001")
    fake.raises = fake.DaemonOffline("comms offline")

    answer = reply(7002)

    assert answer["commands"] == [
        f"moxi rounds rule {ROUND} Q{number} --text TEXT --record comms:7002"
        for number in (10, 9, 8, 7, 6)]


def test_a_daemon_that_keeps_no_person_mark_lets_the_words_decide(rounds, told, fake):
    put_one()
    fake.keeps_mark = False
    fake.persons.add(7002)

    assert reply(7002, cures="tool")["lines"][0].startswith("Still open: ")
    assert question(ROUND, "Q4").answered is None

    fake.answers[7003] = operator_words(7003, ("yes",))
    assert reply(7003, cures="tool")["lines"] == [
        f"{ROUND} Q4 marked answered; {SENDER} told"]


def test_a_chat_that_replies_it_has_not_put_the_question_yet_marks_nothing(
        rounds, told, fake):
    # A lead puts a question through the chat; seconds later the chat replies, with no
    # words line, that it has not put it to the operator yet.
    asks.record(asks.prepare(request(on=ROUND, sender="a-lead",
                                     ask=["Should the release wait for the docs?"]))
                ["plan"], "7001")
    fake.answers[7002] = operator_words(7002, author=RELAY)

    answer = reply(7002, by=RELAY, cures="connector")

    found = question(ROUND, "Q4")
    assert found.answered is None and found.replied is None
    assert found.state == questions.OPEN
    assert answer["lines"] == [unmarked_line(f"{ROUND}:Q4", operator_words(7002))]
    assert answer["failed"] is None
    assert told.sent == []


def test_the_provider_has_the_three_functions():
    assert all(callable(getattr(asks.PROVIDER, name))
               for name in ("prepare", "record", "replied"))
