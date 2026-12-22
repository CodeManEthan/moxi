"""`moxi rounds rule` with a comms pointer: the operator's words are copied from the
message, a typed `--said` beside it is refused, a worded ruling whose message carries
none is refused with the cure for its cause, and a ruling with any other pointer keeps
its typed words, marked as typed. Every quote and name is invented."""

from __future__ import annotations

import pytest
from conftest import operator_words
from moxi import files

from moxi_rounds import asking, heard, log, opening, ruling, state, write
from moxi_rounds.cli import main

SENTENCE = "The status line shows the week's usage."
ASKED = "Should the status line show the week's usage?"
OPTIONS = ("a=Show it.", "b=Leave it out.")


@pytest.fixture
def rounds(tmp_path, add_project, capsys):
    """The rounds folder of the project `proj-a`, with the round `a-round` opened."""
    add_project("proj-a", notes_root=tmp_path / "notes")
    opening.open_round("proj-a/a-round", description="a placeholder round", by="planner",
                       flow="fix")
    capsys.readouterr()
    return tmp_path / "notes" / "rounds"


def round_log(rounds):
    return log.round_log(rounds / "a-round")


def last(path):
    return log.read(path)[-1]


def logs(rounds):
    return {str(path.relative_to(rounds)): path.read_bytes()
            for path in sorted(rounds.rglob("*.jsonl"))}


def offer():
    return asking.ask("proj-a/a-round", ASKED, origin="comms:11", by="scout",
                      options=OPTIONS).id


# -- words copied from the message ------------------------------------------------------

def test_the_messages_words_are_copied_as_said_from_the_message(rounds, real_heard,
                                                                 capsys):
    real_heard.answers[12] = operator_words(12, ("yes, the week's",), ASKED)

    ruled = ruling.rule("proj-a/a-round", text=SENTENCE, record="comms:12", by="planner")

    said = f'Asked: "{ASKED}" Said: "yes, the week\'s"'
    assert (ruled.said, ruled.said_from, ruled.note) == (said, heard.MESSAGE, None)
    event = last(round_log(rounds))
    assert (event["said"], event["said_from"]) == (said, "message")
    [held] = state.fold(log.read(round_log(rounds))).rulings
    assert (held.said, held.said_from) == (said, "message")
    assert real_heard.read == [12]


def test_the_command_records_the_messages_words_and_prints_them(rounds, real_heard,
                                                                capsys):
    real_heard.answers[12] = operator_words(12, ("yes",))

    assert main(["rule", "proj-a/a-round", "--text", SENTENCE, "--record",
                 "comms:12"]) == 0

    out, err = capsys.readouterr()
    assert out == f"Recorded as C1: {SENTENCE}\nsaid: yes\ntags: none\n" and err == ""


def test_a_crlf_message_with_quotes_of_any_script_is_recorded_unchanged(rounds,
                                                                        real_heard):
    words = pytest.importorskip("moxi_comms.words")
    quotes = ('say "när" ✓', "🌱 ł ok")
    body = ("The operator answered.\n" + words.compose(words.validate(quotes, ASKED))
            ).replace("\n", "\r\n")
    parsed = words.parse(body)
    real_heard.answers[12] = operator_words(12, parsed.said, parsed.asked)

    ruled = ruling.rule("proj-a/a-round", text=SENTENCE, record="comms:12", by="planner")

    assert ruled.said == f'Asked: "{ASKED}" Said: "say "när" ✓" "🌱 ł ok"'
    assert last(round_log(rounds))["said"] == ruled.said


def test_the_message_is_read_before_the_rounds_lock_is_taken(rounds, real_heard):
    real_heard.answers[12] = operator_words(12, ("yes",))
    free = []

    def lock_is_free(number):
        with files.lock(write.round_lock("proj-a", "a-round"), timeout_s=0):
            free.append(number)

    real_heard.on_read = lock_is_free

    ruling.rule("proj-a/a-round", text=SENTENCE, record="comms:12", by="planner")

    assert free == [12]


# -- a typed --said beside a comms pointer --------------------------------------------

@pytest.mark.parametrize("carries", [("yes",), None])
def test_said_beside_a_comms_pointer_is_refused_whatever_the_message_carries(
        rounds, real_heard, capsys, carries):
    if carries is not None:
        real_heard.answers[12] = operator_words(12, carries)
    before = logs(rounds)

    assert main(["rule", "proj-a/a-round", "--text", SENTENCE, "--said", "yes",
                 "--record", "comms:12"]) == 2

    err = capsys.readouterr().err
    assert "said comes from comms message 12" in err
    assert "leave --said out (your own account goes in --reason)" in err
    assert logs(rounds) == before
    assert real_heard.read == []


# -- a worded ruling whose message carries no words that count -------------------------

@pytest.mark.parametrize("answer, cure", [
    (dict(), "ask relay-app to send the operator's words again in its message tool's "
             "words field"),
    (dict(author="stranger", why="stranger sent it."),
     "point --record at a message of relay-app or helper-relay that relays them"),
    (dict(author="helper-relay", tier="chosen", why="it was chosen."),
     "helper-relay must be provisioned as a standing identity"),
    (dict(author="operator", tier="operator"),
     "have the operator say it from the comms page's send box"),
])
def test_a_worded_ruling_with_no_words_in_its_message_is_refused_with_its_cure(
        rounds, real_heard, capsys, answer, cure):
    real_heard.answers[12] = operator_words(12, **answer)
    before = logs(rounds)

    assert main(["rule", "proj-a/a-round", "--text", SENTENCE, "--record",
                 "comms:12"]) == 2

    err = " ".join(capsys.readouterr().err.split())
    assert ("a ruling given with --text is worded by whoever records it, and needs the "
            "operator's words with it; comms message 12 carries none that count") in err
    assert cure in err
    assert logs(rounds) == before


def test_the_refusal_names_only_the_senders_comms_gives(rounds, real_heard, capsys):
    real_heard.answers[12] = operator_words(12, author="stranger",
                                            senders=("relay-one", "relay-two"))

    assert main(["rule", "proj-a/a-round", "--text", SENTENCE, "--record",
                 "comms:12"]) == 2

    err = " ".join(capsys.readouterr().err.split())
    assert "a message of relay-one or relay-two that relays them" in err
    assert "relay-app" not in err and "helper-relay" not in err


def test_a_message_rounds_cant_read_refuses_even_a_pick(rounds, real_heard, capsys):
    offer()
    real_heard.raises = real_heard.DaemonOffline("comms offline: no socket")
    before = logs(rounds)

    assert main(["rule", "proj-a/a-round", "Q1", "--chose", "a", "--record",
                 "comms:12"]) == 3

    err = capsys.readouterr().err
    assert "rounds can't read the operator's words from comms message 12" in err
    assert "start comms' daemon" in err
    assert logs(rounds) == before


# -- recorded with no words, and a note -------------------------------------------------

def test_a_pick_with_no_words_is_recorded_with_a_note(rounds, real_heard, capsys):
    offer()

    assert main(["rule", "proj-a/a-round", "Q1", "--chose", "a", "--record",
                 "comms:12"]) == 0

    event = last(round_log(rounds))
    assert "said" not in event and "said_from" not in event
    err = capsys.readouterr().err
    assert ("note: no words of the operator's were copied from comms message 12: it "
            "doesn't end in a ::words line.") in err


def test_an_act_on_the_process_with_no_words_is_recorded_with_a_note(rounds, real_heard,
                                                                     capsys):
    offer()

    ruled = ruling.rule("proj-a/a-round", item="park:Q1", record="comms:12", by="planner")

    assert ruled.said is None and ruled.said_from is None
    assert ruled.note.startswith("no words of the operator's were copied from comms "
                                 "message 12")


def test_an_act_on_the_process_keeps_the_words_its_message_carries(rounds, real_heard):
    offer()
    real_heard.answers[12] = operator_words(12, ("later",))

    ruled = ruling.rule("proj-a/a-round", item="park:Q1", record="comms:12", by="planner")

    assert (ruled.said, ruled.said_from, ruled.note) == ("later", "message", None)


# -- other pointers keep typed words -----------------------------------------------------

@pytest.mark.parametrize("record", ["0a1b2c3d@2026-01-02T03:04Z",
                                    "https://example.com/pages/7"])
def test_a_ruling_with_another_pointer_keeps_its_typed_words_as_typed(rounds, real_heard,
                                                                       record):
    ruled = ruling.rule("proj-a/a-round", text=SENTENCE, said="yes", record=record,
                        by="planner")

    event = last(round_log(rounds))
    assert (event["said"], event["said_from"]) == ("yes", "typed")
    assert ruled.said_from == heard.TYPED
    assert real_heard.read == []


def test_a_ruling_with_another_pointer_and_no_words_records_no_said_from(rounds,
                                                                         real_heard):
    offer()

    ruling.rule("proj-a/a-round", item="park:Q1", record="0a1b2c3d@2026-01-02T03:04Z",
                by="planner")

    assert "said_from" not in last(round_log(rounds))


# -- standing rulings, corrections and answers by an earlier ruling --------------------

def test_a_standing_ruling_copies_its_messages_words(rounds, real_heard):
    real_heard.answers[12] = operator_words(12, ("every time",))

    ruled = ruling.rule("proj-a/a-round", text=SENTENCE, record="comms:12", by="planner",
                        standing=True)

    event = last(log.project_log(rounds))
    assert (ruled.id, event["said"], event["said_from"]) == ("S1", "every time", "message")


def test_a_correction_copies_the_words_of_its_own_message(rounds, real_heard):
    real_heard.answers[12] = operator_words(12, ("first",))
    real_heard.answers[13] = operator_words(13, ("second",))
    ruling.rule("proj-a/a-round", text=SENTENCE, record="comms:12", by="planner")

    ruled = ruling.rule("proj-a/a-round", text="Said better.", record="comms:13",
                        supersedes="C1", by="planner")

    assert (ruled.said, ruled.said_from) == ("second", "message")
    assert real_heard.read == [12, 13]


def test_an_answer_by_an_earlier_ruling_carries_its_words_and_their_source(rounds,
                                                                           real_heard):
    real_heard.answers[12] = operator_words(12, ("yes",), ASKED)
    ruling.rule("proj-a/a-round", text=SENTENCE, record="comms:12", by="planner")
    offer()
    real_heard.read.clear()

    ruled = ruling.rule("proj-a/a-round", item="Q1", answered_by="C1", by="planner")

    event = last(round_log(rounds))
    assert (event["said"], event["said_from"], event["record"]) == (
        f'Asked: "{ASKED}" Said: "yes"', "message", "comms:12")
    assert ruled.said_from == heard.MESSAGE
    assert real_heard.read == []


def test_an_answer_by_a_ruling_recorded_before_said_from_carries_its_words_only(
        rounds, real_heard):
    log.append(round_log(rounds), "ruling.recorded",
               {"id": "C1", "text": SENTENCE, "record": "comms:12", "kind": "substance",
                "stages": "all", "said": "old words"}, by="planner")
    offer()

    ruling.rule("proj-a/a-round", item="Q1", answered_by="C1", by="planner")

    event = last(round_log(rounds))
    assert event["said"] == "old words" and "said_from" not in event


def test_a_log_written_before_said_from_reads_as_it_did(rounds):
    log.append(round_log(rounds), "ruling.recorded",
               {"id": "C1", "text": SENTENCE, "record": "comms:12", "kind": "substance",
                "stages": "all", "said": "old words"}, by="planner")

    [held] = state.fold(log.read(round_log(rounds))).rulings

    assert (held.said, held.said_from) == ("old words", None)
