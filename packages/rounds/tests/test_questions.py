"""What a question record says: what it holds up, widening and narrowing, the stages a
log names, and the state a parked question reads as now."""

from __future__ import annotations

import pytest

from moxi_rounds import index, log, opening, questions, state
from moxi_rounds.errors import BadArgument

AT = "2026-01-02T03:04:05Z"


def event(n, name, **fields):
    return {"v": 1, "n": n, "at": AT, "actor": "planner", "type": name, **fields}


def asked(n, **more):
    fields = {"id": "Q1", "text": "Is it so?", "from": "comms:12", "blocks": "all",
              "state": "open", "asked_by": "planner", "asked_at": AT, **more}
    return event(n, "question.asked", **fields)


def parked(n, **more):
    return event(n, "ruling.recorded", id="C1", record="comms:13", kind="process",
                 rules="park:Q1", question="Q1", state="parked", **more)


# -- what it holds up --------------------------------------------------------------------

@pytest.mark.parametrize("text, found", [
    ("all", "all"), ("none", "none"), ("B2", ("B2",)), ("B2,B3", ("B2", "B3")),
    ("B10, B2", ("B10", "B2"))])
def test_what_a_question_holds_up_is_every_stage_none_or_a_list(text, found):
    assert questions.parse_blocks(text) == found
    assert questions.parse_blocks(questions.said(found)) == found


@pytest.mark.parametrize("text", ["", "B", "b2", "B0", "B02", "2", "B2,,B3", "B2;B3",
                                  "B2,B2", "All", "NONE", "all,B2", "B2,none"])
def test_a_list_that_cant_be_read_is_refused_as_an_argument(text):
    with pytest.raises(BadArgument, match="--blocks"):
        questions.parse_blocks(text)


def test_a_list_is_stored_as_a_list_and_a_word_as_the_word():
    assert questions.stored(("B2", "B3")) == ["B2", "B3"]
    assert questions.stored("all") == "all" and questions.stored("none") == "none"


@pytest.mark.parametrize("new, old, holds", [
    ("all", "all", True), ("all", ("B1",), True), ("all", "none", True),
    (("B1", "B2"), ("B1",), True), (("B2", "B1"), ("B1", "B2"), True),
    (("B1",), "none", True), ("none", "none", True),
    (("B1",), "all", False), (("B1", "B2", "B3"), "all", False),
    (("B1",), ("B1", "B2"), False), (("B3",), ("B1",), False),
    ("none", "all", False), ("none", ("B1",), False)])
def test_a_value_holds_every_stage_another_does_or_it_does_not(new, old, holds):
    assert questions.holds_every(new, old) is holds


# -- reading a state ---------------------------------------------------------------------

def test_a_question_is_found_by_its_id():
    found = state.fold([asked(1), asked(2, id="Q2", text="And this?")])

    assert questions.find(found, "Q2").text == "And this?"
    assert questions.find(found, "Q3") is None


def test_the_next_id_is_one_past_the_highest_of_its_letter():
    found = state.fold([asked(1, id="Q4"), asked(2, id="P9"), asked(3, id="Q2")])

    assert questions.next_id("Q", found) == "Q5"
    assert questions.next_id("P", found) == "P10"
    assert questions.next_id("Q", state.State()) == "Q1"


def test_a_rounds_stages_are_the_ones_its_log_declared():
    found = state.fold([event(1, "stage.declared", id="B2", repo="proj-a"),
                        event(2, "stage.declared", id="B1", repo="proj-b"),
                        event(3, "finish.done", stage="B1", tip="0" * 40)])

    assert questions.recorded_stages(found) == ("B2", "B1")
    assert questions.finished_stages(found) == {"B1"}
    assert questions.unrecorded(("B1", "B7", "B2", "B9"), found) == ("B7", "B9")
    assert questions.unrecorded("all", found) == ()
    assert questions.unrecorded("none", found) == ()
    assert questions.recorded_stages(state.State()) == ()


# -- the state as it reads now -----------------------------------------------------------

def test_a_question_reads_as_recorded_when_it_waits_for_nothing():
    for change in ([], [parked(2)],
                   [event(2, "question.changed", id="Q1", state="ruled")],
                   [event(2, "question.changed", id="Q1", state="withdrawn")]):
        found = state.fold([asked(1), *change])
        [question] = found.questions

        assert questions.current(question, found) == question.state
        assert not questions.reached(question, found)


def test_a_question_parked_until_a_stage_reads_open_once_the_stage_is_finished():
    waiting = [asked(1), event(2, "stage.declared", id="B1"),
               event(3, "stage.declared", id="B2"), parked(4, until="B2")]
    other = state.fold([*waiting, event(5, "finish.done", stage="B1", tip="0" * 40)])
    done = state.fold([*waiting, event(5, "finish.done", stage="B2", tip="0" * 40)])

    assert questions.current(other.questions[0], other) == "parked"
    assert questions.current(done.questions[0], done) == "open"
    # Nothing was written for it: the record still says parked, and until what.
    assert (done.questions[0].state, done.questions[0].until) == ("parked", "B2")


def test_a_question_parked_until_a_round_reads_open_once_that_round_is_closed():
    found = state.fold([asked(1), parked(2, until="round:proj-a/b-round")])
    [question] = found.questions
    seen = []

    def on_closed(name):
        seen.append(name)
        return name == "proj-a/b-round"

    assert questions.current(question, found, on_closed=on_closed) == "open"
    assert questions.current(question, found, on_closed=lambda name: False) == "parked"
    assert seen == ["proj-a/b-round"]


def test_a_round_is_closed_once_its_log_holds_its_closing(tmp_path, add_project):
    add_project("proj-a", notes_root=tmp_path / "notes")
    opening.open_round("proj-a/b-round", description="a placeholder round",
                       by="planner", flow="fix")
    found = state.fold([asked(1), parked(2, until="round:proj-a/b-round")])
    [question] = found.questions

    assert not questions.is_closed("proj-a/b-round")
    assert questions.current(question, found) == "parked"

    log.append(log.round_log(tmp_path / "notes" / "rounds" / "b-round"), "round.closed",
               {"numbers": {}}, by="planner")

    assert questions.is_closed("proj-a/b-round")
    assert questions.current(question, found) == "open"


def test_a_question_parked_until_a_stage_that_left_the_plan_reads_and_lists_open():
    waiting = [asked(1), event(2, "stage.declared", id="B1"),
               event(3, "stage.declared", id="B2"), parked(4, until="B2")]
    left = state.fold([*waiting, event(5, "ruling.recorded", id="C9", text="B2 goes",
                                       record="comms:1", rules="unstage:B2")])

    assert questions.left_stages(left) == {"B2"}
    assert questions.current(left.questions[0], left) == "open"
    [(_id, body)] = list(questions.waiting(left))
    assert body["reached"] is True and questions.listed(body) == "open"


def test_a_question_parked_until_a_dropped_round_reads_and_lists_open(tmp_path,
                                                                      add_project):
    add_project("proj-a", notes_root=tmp_path / "notes")
    opening.open_round("proj-a/b-round", description="a placeholder round",
                       by="planner", flow="fix")
    found = state.fold([asked(1), parked(2, until="round:proj-a/b-round")])
    [(_id, body)] = list(questions.waiting(found))
    assert questions.listed(body) == "parked"

    log.append(log.round_log(tmp_path / "notes" / "rounds" / "b-round"), "round.dropped",
               {"record": "comms:1"}, by="planner")

    assert questions.is_closed("proj-a/b-round")
    assert questions.current(found.questions[0], found) == "open"
    assert questions.listed(body) == "open"


@pytest.mark.parametrize("name", ["proj-a/never-opened", "proj-b/b-round", "not a name"])
def test_a_round_that_cant_be_found_is_not_closed(tmp_path, add_project, name):
    add_project("proj-a", notes_root=tmp_path / "notes")

    assert not questions.is_closed(name)


# -- what the index keeps ----------------------------------------------------------------

def test_the_index_keeps_the_questions_recorded_as_open_or_parked():
    found = state.fold([
        asked(1), asked(2, id="Q2", blocks=["B1", "B2"]), asked(3, id="Q3"),
        asked(4, id="Q4"),
        event(5, "ruling.recorded", id="C1", question="Q2", state="parked", until="B2"),
        event(6, "ruling.recorded", id="C2", question="Q3", state="ruled"),
        event(7, "ruling.recorded", id="C3", question="Q4", state="withdrawn")])

    assert index.ITEMS["question"] is questions.waiting
    assert list(questions.waiting(found)) == [
        ("Q1", {"text": "Is it so?", "from": "comms:12", "blocks": "all",
                "state": "open", "by": "planner", "at": AT, "order": 0}),
        ("Q2", {"text": "Is it so?", "from": "comms:12", "blocks": ["B1", "B2"],
                "state": "parked", "by": "planner", "at": AT, "order": 1,
                "until": "B2"})]


def test_a_stage_left_the_plan_when_a_verdict_or_a_ruling_took_it_out():
    found = state.fold([
        event(1, "stage.declared", id="B1"), event(2, "stage.declared", id="B2"),
        event(3, "stage.declared", id="B3"), event(4, "stage.declared", id="B4"),
        event(5, "verdict.recorded", kind="design", verdict="publishable", design=1,
              applied=[{"what": "stage", "id": "B1"},
                       {"what": "after", "id": "B2", "gone": ["B4"]}],
              not_applied=[{"what": "stage", "id": "B4", "why": "it has a build"}]),
        # A change to a stage takes none out, whatever else the event holds.
        event(6, "stage.changed", id="B2", after=[], removed=True, gone=["B1"]),
        event(7, "ruling.recorded", id="C1", kind="process", rules="unstage:B3"),
        event(8, "ruling.recorded", id="C2", kind="process", rules="skip:docket:B4"),
        event(9, "ruling.recorded", id="C3", kind="substance", text="a ruling")])

    assert questions.left_stages(found) == {"B1", "B3"}
    assert questions.left_stages(state.State()) == frozenset()
    assert questions.recorded_stages(found) == ("B1", "B2", "B3", "B4")


@pytest.mark.parametrize("reads, ended, shown", [
    ("open", False, "open"), ("parked", False, "parked"),
    ("open", True, "left"), ("parked", True, "left"),
    ("ruled", True, "ruled"), ("withdrawn", True, "withdrawn"), ("moved", True, "moved")])
def test_a_question_that_waits_is_shown_as_left_once_its_round_has_ended(
        reads, ended, shown):
    assert questions.shown_as(reads, ended=ended) == shown


def test_a_left_question_is_called_waiting_for_a_new_round():
    assert questions.called("left") == "waiting for a new round"
    assert questions.called("open") == "open"
