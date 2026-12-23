"""`rule` with a sentence that says more than the operator's words: the words found are
stored as `widens`, one warning is printed and the ruling stands; an answer by an earlier
ruling carries them and names it; and the line shows under the ruling wherever rounds
prints one. Every sentence, quote and ask here is made up."""

from __future__ import annotations

import json

import pytest
from conftest import operator_words

from moxi_rounds import answering, asking, log, opening, rendering, ruling, state
from moxi_rounds.cli import main

ROUND = "proj-a/a-round"
URL = "https://example.test/said"
SENTENCE = "The sidebar stays collapsed from now on."
SAID = 'Asked: "Collapse the sidebar?" Said: "Yes, collapse it."'
LINE = "widens: from now on (not in the operator's words or the ask)"


@pytest.fixture
def rounds(tmp_path, add_project, capsys):
    """The rounds folder of `proj-a`, with the round `a-round` opened in it."""
    add_project("proj-a", notes_root=tmp_path / "notes")
    opening.open_round(ROUND, description="a placeholder round", by="planner", flow="fix")
    capsys.readouterr()
    return tmp_path / "notes" / "rounds"


def recorded(rounds):
    return [event for event in log.read(log.round_log(rounds / "a-round"))
            if event["type"] == "ruling.recorded"]


def test_the_words_are_stored_and_warned_of_and_the_ruling_stands(rounds, capsys):
    assert main(["rule", ROUND, "--text", SENTENCE, "--said", SAID, "--record", URL]) == 0
    out, err = capsys.readouterr()

    assert recorded(rounds)[0]["widens"] == ["from now on"]
    assert recorded(rounds)[0]["text"] == SENTENCE
    assert out.splitlines()[:3] == [f"Recorded as C1: {SENTENCE}",
                                    f"said (typed): {SAID}", LINE]
    warned = [line for line in err.splitlines() if ": warning: " in line]
    assert warned == [
        'moxi rounds rule: warning: C1\'s sentence says "from now on", which neither '
        "the operator's words nor the ask say. If the operator did not say it, correct "
        "the ruling (--supersedes); if the operator's answer reads two ways, ask which "
        "one is meant."]


def test_a_sentence_with_nothing_more_stores_no_field_and_warns_of_nothing(rounds,
                                                                           capsys):
    assert main(["rule", ROUND, "--text", "Collapse the sidebar.", "--said", SAID,
                 "--record", URL]) == 0
    _out, err = capsys.readouterr()

    assert "widens" not in recorded(rounds)[0]
    assert ": warning: " not in err


def test_the_ask_of_a_question_on_record_counts_as_said(rounds):
    asking.ask(ROUND, "Should the sidebar stay collapsed from now on?", by="planner",
               origin=URL)
    made = ruling.rule(ROUND, item="Q1", text=SENTENCE, said="Yes.", record=URL,
                       by="planner")

    assert "widens" not in made.event
    assert made.warning is None


def test_a_decisions_and_a_switchs_sentence_count_as_the_ask(rounds, capsys):
    path = log.round_log(rounds / "a-round")
    log.append(path, "stage.declared", {"id": "B1", "repo": "proj-a", "branch": "work",
                                        "after": []}, by="planner")
    log.append(path, "verdict.recorded", {
        "kind": "build", "pass": "full", "verdict": "publishable", "stage": "B1",
        "head": "a" * 40, "decisions": [
            {"id": "M1", "text": "The sidebar collapses from now on.", "weight": "major",
             "forecloses": False}]}, by="critic")
    assert main(["switch", ROUND, "--stage", "B1", "--what",
                 "the sidebar collapses from now on", "--how", "press the switch",
                 "--needs", "operator", "--as", "builder"]) == 0
    capsys.readouterr()

    for item in ("B1.M1=accept", "N1=on"):
        made = ruling.rule(ROUND, item=item, text=f"{SENTENCE} It never opens by itself.",
                           said="Yes.", record=URL, by="planner")
        assert made.event["widens"] == ["never"], item


def test_words_copied_from_the_message_are_what_the_sentence_is_held_against(rounds,
                                                                             real_heard):
    real_heard.answers[12] = operator_words(12, ("collapse it from now on",))
    real_heard.answers[13] = operator_words(13, ("collapse it",))

    held = ruling.rule(ROUND, text=SENTENCE, record="comms:12", by="planner")
    more = ruling.rule(ROUND, text=SENTENCE, record="comms:13", by="planner")

    assert (held.said_from, more.said_from) == ("message", "message")
    assert "widens" not in held.event
    assert more.event["widens"] == ["from now on"]


def test_an_empty_list_records_without_the_check(rounds, write_config):
    write_config("""
        [defaults]
        widening_words = []
        """)
    made = ruling.rule(ROUND, text=SENTENCE, said=SAID, record=URL, by="planner")

    assert "widens" not in made.event


def test_a_pick_by_its_key_alone_is_not_checked(rounds):
    asking.ask(ROUND, "How is the sidebar kept?", by="planner", origin=URL,
               options=["a=Collapsed from now on", "b=Open"])
    made = ruling.rule(ROUND, item="Q1", chose="a", record=URL, by="planner")

    assert "widens" not in made.event


def test_an_answer_by_an_earlier_ruling_carries_its_words_and_names_it(rounds, capsys):
    ruling.rule(ROUND, text=SENTENCE, said=SAID, record=URL, by="planner")
    asking.ask(ROUND, "Is the sidebar collapsed?", by="planner", origin=URL)
    capsys.readouterr()

    assert main(["rule", ROUND, "Q1", "--answered-by", "C1"]) == 0
    out, err = capsys.readouterr()

    assert recorded(rounds)[1]["widens"] == ["from now on"]
    assert LINE in out.splitlines()
    warned = [line for line in err.splitlines() if ": warning: " in line]
    assert len(warned) == 1
    assert warned[0].startswith("moxi rounds rule: warning: C2 carries C1's flag: C1's "
                                'sentence says "from now on"')
    assert "correct C1 (--supersedes)" in warned[0]


def test_show_the_note_and_the_register_print_the_line(rounds, capsys):
    ruling.rule(ROUND, text=SENTENCE, said=SAID, record=URL, by="planner")
    ruling.rule("proj-a", text="Builds always run on the quiet lane.",
                said='Asked: "Quiet lane?" Said: "Yes."', record=URL, by="planner")
    capsys.readouterr()

    assert main(["show", ROUND]) == 0
    assert f"    {LINE}" in capsys.readouterr().out.splitlines()
    assert main(["show", ROUND, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["rulings"][0]["widens"] == ["from now on"]
    note = (rounds / "a-round" / rendering.NOTE_FILE).read_text(encoding="utf-8")
    assert LINE in note
    register = (rounds / "rulings.md").read_text(encoding="utf-8")
    assert "widens: always (not in the operator's words or the ask)" in register


def test_an_event_written_before_widens_was_kept_reads_as_before():
    event = {"v": 1, "n": 1, "at": "2026-01-02T03:04:05Z", "actor": "planner",
             "type": "ruling.recorded", "id": "C1", "text": SENTENCE, "record": URL,
             "kind": ruling.SUBSTANCE, "stages": "all", "said": SAID,
             "said_from": "typed"}
    folded = state.fold([event]).rulings[0]
    assert folded.widens == ()
    assert answering.lines(folded.said, None, said_from=folded.said_from,
                            widens=folded.widens) == [f"said (typed): {SAID}"]
