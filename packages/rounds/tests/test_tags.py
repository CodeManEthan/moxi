"""Tags: what a tag may be, `rule --tags` on every form, the tags an answer or a pick
takes from its question, `ask --tags`, `mark --tags` on a round's ruling and on the
register, and where tags are printed."""

from __future__ import annotations

import json

import pytest

from moxi_rounds import (asking, log, marking, moving, opening, rendering, ruling, state,
                         tagging)
from moxi_rounds.cli import main
from moxi_rounds.errors import BadArgument, Refused

ROUND = "proj-a/a-round"
SAID = "the operator's words"
ASKED = "Do agent-read times follow the settings?"


@pytest.fixture
def rounds(tmp_path, add_project, capsys):
    """The rounds folder of the project `proj-a`, with the round `a-round` opened in
    it."""
    add_project("proj-a", notes_root=tmp_path / "notes")
    opening.open_round(ROUND, description="a placeholder round", by="planner",
                       flow="fix")
    capsys.readouterr()
    return tmp_path / "notes" / "rounds"


def round_log(rounds):
    return log.round_log(rounds / "a-round")


def held(path):
    return state.fold(log.read(path))


def rule(*argv, target=ROUND):
    return main(["rule", target, *argv, "--record", "comms:12"])


def worded(*argv, target=ROUND, text="Show it there."):
    return rule("--text", text, "--said", SAID, *argv, target=target)


def ask(target=ROUND, **more):
    return asking.ask(target, ASKED, origin="comms:11", by="scout",
                      options=("a=yes", "b=no"), **more).id


# -- what a tag is -----------------------------------------------------------------------

def test_tags_are_read_in_the_order_given_with_space_around_them_dropped():
    assert tagging.parse("comms, page-acts,2fa") == ("comms", "page-acts", "2fa")
    assert tagging.parse("") == tagging.parse("  ") == ()
    assert tagging.parse("a" * 32) == ("a" * 32,)


@pytest.mark.parametrize(("given", "said"), [
    ("Comms", "'Comms' is not a tag: lower-case letters, digits and -, starting with a "
              "letter or digit; write it 'comms'"),
    ("-comms", "'-comms' is not a tag"),
    ("page_acts", "'page_acts' is not a tag"),
    ("two words", "'two words' is not a tag"),
    ("a" * 33, f"'{'a' * 33}' is 33 characters, past the 32 a tag has"),
    ("comms,,page", "a tag is empty"),
    ("comms,", "a tag is empty"),
    ("comms,page,comms", "'comms' is given twice"),
    ("a,b,c,d,e,f,g,h,i", "9 tags are given, past the 8 one carries"),
])
def test_a_tag_that_cant_be_carried_is_refused_with_the_fix(given, said):
    with pytest.raises(BadArgument) as caught:
        tagging.parse(given)
    assert said in caught.value.reason
    assert caught.value.fix == tagging.FIX


def test_lists_merge_in_order_each_tag_once():
    assert tagging.merged(("a", "b"), ("c", "a"), ()) == ("a", "b", "c")
    assert tagging.shown(()) == "none"
    assert tagging.shown(("a", "b")) == "a, b"
    assert tagging.of({"tags": ["a", 3, "b"]}) == ("a", "b")
    assert tagging.of({"tags": "a"}) == tagging.of({}) == tagging.of(None) == ()


# -- rule --tags -------------------------------------------------------------------------

def test_a_ruling_given_tags_stores_and_prints_them(rounds, capsys):
    assert worded("--tags", "comms,page-acts") == 0

    [*_, event] = log.read(round_log(rounds))
    assert event["tags"] == ["comms", "page-acts"]
    assert held(round_log(rounds)).rulings[0].tags == ("comms", "page-acts")
    assert capsys.readouterr().out == (
        f"Recorded as C1: Show it there.\nsaid: {SAID}\ntags: comms, page-acts\n")


def test_a_ruling_of_substance_given_no_tags_is_taken_and_says_so(rounds, capsys):
    assert worded() == 0

    [*_, event] = log.read(round_log(rounds))
    assert "tags" not in event
    assert held(round_log(rounds)).rulings[0].tags == ()
    assert capsys.readouterr().out.endswith("tags: none\n")


def test_an_act_on_the_process_takes_tags_and_prints_no_line_without_them(rounds, capsys):
    ask()
    assert rule("park:Q1") == 0
    assert "tags:" not in capsys.readouterr().out
    assert rule("revoke:C1", "--tags", "parking") == 0

    assert capsys.readouterr().out.endswith("tags: parking\n")
    assert held(round_log(rounds)).rulings[1].tags == ("parking",)


def test_a_standing_ruling_takes_tags_on_a_project_and_from_a_round(rounds):
    assert worded("--tags", "register", target="proj-a") == 0
    assert worded("--standing", "--tags", "kept") == 0

    assert [one.tags for one in held(log.project_log(rounds)).rulings] == [
        ("register",), ("kept",)]


def test_a_ruling_given_tags_that_cant_be_carried_is_refused_with_nothing_written(
        rounds, capsys):
    before = round_log(rounds).read_bytes()

    assert worded("--tags", "Comms") == 2

    assert "write it 'comms'" in capsys.readouterr().err
    assert round_log(rounds).read_bytes() == before


# -- the tags an answer or a pick takes --------------------------------------------------

def test_an_answer_takes_its_questions_tags_and_then_the_ones_given(rounds, capsys):
    ask(tags="search,settings")

    assert rule("Q1", "--text", "Yes, they do.", "--said", SAID,
                "--tags", "settings,times") == 0

    assert held(round_log(rounds)).rulings[0].tags == ("search", "settings", "times")
    assert "tags: search, settings, times\n" in capsys.readouterr().out


def test_a_pick_takes_its_questions_tags(rounds, capsys):
    ask(tags="search")

    assert rule("Q1", "--chose", "a") == 0

    assert held(round_log(rounds)).rulings[0].tags == ("search",)
    assert capsys.readouterr().out.endswith("tags: search\n")


def test_a_pick_through_the_api_takes_its_questions_tags_as_the_pages_acts_do(rounds):
    ask(tags="search")

    ruling.rule(ROUND, item="Q1", chose="b", record="comms:12", by="operator")

    assert held(round_log(rounds)).rulings[0].tags == ("search",)


def test_an_answer_to_a_question_with_no_tags_carries_only_the_ones_given(rounds):
    ask()

    assert rule("Q1", "--chose", "a") == 0
    assert held(round_log(rounds)).rulings[0].tags == ()


def test_a_parking_takes_no_tags_from_its_question(rounds):
    ask(tags="search")

    assert rule("park:Q1") == 0
    assert held(round_log(rounds)).rulings[0].tags == ()


def test_an_answer_that_would_carry_more_than_eight_tags_is_refused(rounds, capsys):
    ask(tags="a,b,c,d,e,f")
    before = round_log(rounds).read_bytes()

    assert rule("Q1", "--chose", "a", "--tags", "g,h,i") == 3

    err = capsys.readouterr().err
    assert "the ruling would carry 9 with the ones given" in err
    assert round_log(rounds).read_bytes() == before


# -- ask --tags --------------------------------------------------------------------------

def test_a_question_asked_with_tags_keeps_and_prints_them(rounds, capsys):
    assert main(["ask", ROUND, ASKED, "--from", "comms:11", "--tags", "search,times"]) == 0

    [*_, event] = log.read(round_log(rounds))
    assert event["tags"] == ["search", "times"]
    assert held(round_log(rounds)).questions[0].tags == ("search", "times")
    assert "tags: search, times\n" in capsys.readouterr().out


def test_a_question_asked_with_no_tags_writes_none(rounds):
    ask()

    [*_, event] = log.read(round_log(rounds))
    assert "tags" not in event


def test_a_question_moved_or_adopted_keeps_its_tags(rounds):
    asking.ask("proj-a", ASKED, origin="comms:11", by="scout", tags="search")
    moving.adopt(ROUND, "P1", by="scout")
    ask(tags="times")
    moving.move("proj-a", f"{ROUND}:Q2", by="scout", record="comms:13")

    assert held(round_log(rounds)).questions[0].tags == ("search",)
    assert held(log.project_log(rounds)).questions[-1].tags == ("times",)


# -- mark --tags -------------------------------------------------------------------------

def test_mark_sets_a_rulings_tags_with_one_event_and_no_pointer(rounds, capsys):
    worded("--tags", "comms")
    capsys.readouterr()

    assert main(["mark", ROUND, "C1", "--tags", "page-acts,comms", "--as", "lead"]) == 0

    [*_, event] = log.read(round_log(rounds))
    assert {key: event[key] for key in ("type", "actor", "id", "tags")} == {
        "type": "ruling.tagged", "actor": "lead", "id": "C1",
        "tags": ["page-acts", "comms"]}
    assert "record" not in event
    found = held(round_log(rounds)).rulings[0]
    assert found.tags == ("page-acts", "comms")
    assert found.text == "Show it there."
    assert capsys.readouterr().out == (
        "C1 of proj-a/a-round   tags: page-acts, comms   was: comms\n")


def test_mark_with_empty_tags_takes_them_away(rounds, capsys):
    worded("--tags", "comms")
    capsys.readouterr()

    assert main(["mark", ROUND, "C1", "--tags", ""]) == 0

    assert held(round_log(rounds)).rulings[0].tags == ()
    assert capsys.readouterr().out.endswith("tags: none   was: comms\n")


def test_mark_with_the_tags_a_ruling_carries_writes_nothing(rounds, capsys):
    worded("--tags", "comms")
    before = round_log(rounds).read_bytes()
    capsys.readouterr()

    assert main(["mark", ROUND, "C1", "--tags", "comms"]) == 0

    assert round_log(rounds).read_bytes() == before
    assert "carries tags: comms already; nothing was written" in capsys.readouterr().out


def test_mark_tags_a_ruling_of_the_register(rounds):
    worded(target="proj-a")

    assert main(["mark", "proj-a", "S1", "--tags", "register"]) == 0

    [*_, event] = log.read(log.project_log(rounds))
    assert event["type"] == "ruling.tagged"
    assert held(log.project_log(rounds)).rulings[0].tags == ("register",)


@pytest.mark.parametrize("how", [state.CLOSED, state.DROPPED])
def test_mark_tags_a_ruling_of_a_round_that_has_ended(rounds, how):
    worded()
    log.append(round_log(rounds), f"round.{how}", {}, by="planner")

    assert main(["mark", ROUND, "C1", "--tags", "history"]) == 0

    found = held(round_log(rounds))
    assert found.rulings[0].tags == ("history",)
    assert found.status == how


def test_mark_tags_a_ruling_that_was_replaced_or_taken_back(rounds):
    worded(text="One.")
    worded("--supersedes", "C1", text="Two.")
    rule("revoke:C2")

    assert main(["mark", ROUND, "C1", "--tags", "old"]) == 0
    assert main(["mark", ROUND, "C2", "--tags", "older"]) == 0

    first, second, _revoke = held(round_log(rounds)).rulings
    assert (first.tags, first.replaced_by) == (("old",), "C2")
    assert (second.tags, second.revoked_by) == (("older",), "C3")


def test_mark_tags_through_the_api_returns_the_ruling_and_what_it_carried(rounds):
    worded("--tags", "comms")

    tagged = marking.tag(ROUND, "C1", ["search"], by="lead")

    assert (tagged.name, tagged.ruling.tags, tagged.was) == (ROUND, ("search",),
                                                            ("comms",))
    assert tagged.event["type"] == "ruling.tagged"


@pytest.mark.parametrize(("target", "ruling_id", "said"), [
    (ROUND, "S1", "S1 is a ruling of the project's register, and proj-a/a-round is a "
                  "round"),
    ("proj-a", "C1", "C1 is a round's ruling, and proj-a is a project"),
    (ROUND, "Q1", "'Q1' is not a ruling's id"),
])
def test_mark_refuses_a_ruling_of_the_other_log_or_no_ruling(rounds, target, ruling_id,
                                                              said):
    with pytest.raises(BadArgument, match=said):
        marking.tag(target, ruling_id, "comms", by="lead")


def test_mark_refuses_a_ruling_the_log_does_not_hold(rounds):
    before = round_log(rounds).read_bytes()

    with pytest.raises(Refused, match="proj-a/a-round has no ruling C4"):
        marking.tag(ROUND, "C4", "comms", by="lead")
    assert round_log(rounds).read_bytes() == before


def test_mark_tags_takes_no_pointer_and_needs_a_ruling(rounds, capsys):
    worded()

    assert main(["mark", ROUND, "C1", "--tags", "comms", "--record", "comms:13"]) == 2
    assert "carry none" in capsys.readouterr().err
    assert main(["mark", ROUND, "--tags", "comms"]) == 2
    assert "nothing says which ruling is tagged" in capsys.readouterr().err


# -- where tags show ---------------------------------------------------------------------

def test_show_the_round_note_and_the_register_print_tags(rounds, capsys):
    ask(tags="search")
    worded("--tags", "comms,page-acts")
    worded("--standing", "--tags", "kept")
    capsys.readouterr()

    assert main(["show", ROUND]) == 0
    out = capsys.readouterr().out
    assert "    tags: comms, page-acts\n" in out
    assert "    tags: search\n" in out
    assert main(["show", ROUND, "--json"]) == 0
    shown = json.loads(capsys.readouterr().out)
    assert [one["tags"] for one in shown["rulings"]] == [["comms", "page-acts"]]
    assert shown["questions"][0]["tags"] == ["search"]

    note = (rounds / "a-round" / rendering.NOTE_FILE).read_text(encoding="utf-8")
    assert "tags: comms, page-acts" in note
    assert "tags: search" in note
    register = (rounds / rendering.RULINGS_FILE).read_text(encoding="utf-8")
    assert "tags: kept" in register


def test_a_mark_is_printed_in_the_round_note_at_once(rounds):
    worded()

    marking.tag(ROUND, "C1", "later", by="lead")

    note = (rounds / "a-round" / rendering.NOTE_FILE).read_text(encoding="utf-8")
    assert "tags: later" in note
