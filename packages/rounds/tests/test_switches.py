"""Switches: the record a round keeps of each step that must be done after landing, read
from the log alone, and what a mark writes from a read of the core."""

from __future__ import annotations

import json

import pytest

from moxi_rounds import state, switches, write
from moxi_rounds.errors import Unmet
from moxi_rounds.switches import Reading

NAME = "proj-a/a-round"
AT = "2026-12-08T10:00:00Z"
PTR = "https://example.test/turned-on"


def events(*more: dict) -> list[dict]:
    """A round in a flow with a build step, its stages B1 and B2, then `more`, each
    numbered in turn."""
    made = [{"type": "round.opened", "description": "a round", "flow": "full",
             "steps": [{"step": "build"}]},
            {"type": "stage.declared", "id": "B1", "repo": "proj-a", "branch": "b1",
             "after": []},
            {"type": "stage.declared", "id": "B2", "repo": "proj-a", "branch": "b2",
             "after": []},
            *more]
    return [{"v": 1, "n": n, "at": AT, "actor": "lead", **one}
            for n, one in enumerate(made, start=1)]


def folded(*more: dict) -> state.State:
    return state.fold(events(*more))


def recorded(switch_id="N1", **fields) -> dict:
    return {"type": switches.RECORDED, "id": switch_id, "how": "moxi config set x y",
            "needs": "lead", **fields}


def verdict(stage, *rows, report="report.md") -> dict:
    return {"type": "verdict.recorded", "kind": "build", "stage": stage,
            "verdict": "publishable", "by": "critic", "report": report,
            "switches": list(rows)}


def ruled(ruling_id, rules, **more) -> dict:
    return {"type": "ruling.recorded", "id": ruling_id, "record": PTR,
            "kind": "substance", "rules": rules, "chose": rules.partition("=")[2],
            "stages": "none", **more}


def finished(stage) -> dict:
    return {"type": "finish.done", "stage": stage, "tip": "abc"}


def marked(switch_id="N1", turn="on", **more) -> dict:
    return {"type": switches.MARKED, "id": switch_id, "state": "done", "turn": turn,
            **more}


def one(view: state.State, switch_id="N1") -> switches.Switch:
    found = switches.find(view, switch_id)
    assert found is not None
    return found


# -- the fold ------------------------------------------------------------------------------

def test_a_recorded_switch_is_open_with_its_fields_and_a_step_that_turns_it_on():
    view = folded(recorded(key="rounds:notices.timer", stage="B1"))

    found = one(view)
    assert (found.key, found.module, found.name, found.stage, found.needs) == (
        "rounds:notices.timer", "rounds", "notices.timer", "B1", "lead")
    assert (found.state, found.step, found.by) == ("open", "on", "lead")
    assert switches.open_of(view) == (found,)


def test_a_change_attaches_a_stage_and_restates_how_and_needs():
    view = folded(recorded(what="fill the projects row"),
                  {"type": switches.CHANGED, "id": "N1", "stage": "B2",
                   "how": "edit the row", "needs": "operator"})

    found = one(view)
    assert (found.stage, found.how, found.needs, found.what) == (
        "B2", "edit the row", "operator", "fill the projects row")


def test_a_report_row_with_a_new_id_is_a_new_switch_of_its_stage():
    view = folded(verdict("B1", {"id": "N1", "key": "", "what": "ci.retest in the row",
                                 "how": "set it", "needs": "lead"}))

    found = one(view)
    assert (found.key, found.what, found.stage, found.report, found.by) == (
        None, "ci.retest in the row", "B1", "report.md", "critic")


def test_a_report_row_restates_a_switch_and_attaches_its_stage_only_when_it_had_none():
    view = folded(recorded(what="a step"), recorded("N2", what="another", stage="B2"),
                  verdict("B1", {"id": "N1", "how": "the new how"},
                          {"id": "N2", "how": "said again"}))

    assert (one(view).stage, one(view).how) == ("B1", "the new how")
    assert (one(view, "N2").stage, one(view, "N2").how) == ("B2", "said again")


def test_a_row_with_a_new_id_and_the_key_of_an_open_switch_restates_that_switch():
    view = folded(recorded(key="rounds:x.limit"),
                  verdict("B1", {"id": "N4", "key": "rounds:x.limit", "how": "again",
                                 "needs": "lead"}))

    assert [(found.id, found.stage, found.how) for found in switches.of_round(view)] == [
        ("N1", "B1", "again")]
    assert switches.next_id(view) == "N5"


def test_a_row_with_needs_none_closes_a_switch_as_not_a_switch_with_its_reason():
    view = folded(recorded(key="rounds:x.limit", stage="B1"),
                  verdict("B1", {"id": "N1", "key": "rounds:x.limit",
                                 "what": "0 means no limit", "needs": "none"}))

    found = one(view)
    assert (found.state, found.step, found.what) == ("not a switch", None,
                                                    "0 means no limit")
    assert switches.open_of(view) == ()


def test_a_mark_that_turns_it_on_closes_it_as_done():
    view = folded(recorded(), marked())

    assert (one(view).state, one(view).step, one(view).turned) == ("done", None, "on")


def test_an_off_ruling_closes_a_switch_never_turned_on():
    view = folded(recorded(), ruled("C1", "N1=off"))

    assert (one(view).state, one(view).answer, one(view).answered_by) == (
        "off", "off", "C1")


def test_an_off_ruling_after_it_was_turned_on_reopens_it_as_a_turn_off_step():
    view = folded(recorded(), marked(), ruled("C1", "N1=off"))

    assert (one(view).state, one(view).step) == ("open", "off")
    view = folded(recorded(), marked(), ruled("C1", "N1=off"), marked(turn="off"))
    assert one(view).state == "off"


def test_an_off_for_an_install_question_stays_open_until_a_mark_reads_it_answered():
    view = folded(recorded(key="rounds:notices.timer", install=True),
                  ruled("C1", "N1=off"))

    assert (one(view).state, one(view).step) == ("open", "off")
    view = folded(recorded(key="rounds:notices.timer", install=True),
                  ruled("C1", "N1=off"), marked(turn="off"))
    assert one(view).state == "off"


def test_an_off_for_a_key_no_read_found_declared_stays_open_as_an_install_question():
    view = folded(recorded(key="rounds:notices.timer", stage="B1"),
                  ruled("C1", "N1=off"), finished("B1"))

    assert (one(view).install, one(view).state, one(view).step) == (None, "open", "off")
    assert switches.open_of(view) == (one(view),)


def test_an_off_for_a_key_a_read_found_no_install_question_closes_it_at_once():
    view = folded(recorded(key="rounds:x.limit", install=False), ruled("C1", "N1=off"))
    assert (one(view).install, one(view).state) == (False, "off")

    found_later = folded(recorded(key="rounds:x.limit"), ruled("C1", "N1=off"),
                         {"type": switches.CHANGED, "id": "N1", "install": False})
    assert one(found_later).state == "off"
    once_one = folded(recorded(key="rounds:x.limit", install=True),
                      {"type": switches.CHANGED, "id": "N1", "install": False})
    assert one(once_one).install is True


def test_a_row_with_the_key_of_a_switch_ruled_off_is_a_new_switch_as_the_verb_records():
    view = folded(recorded(key="rounds:x.limit", install=False, stage="B1"),
                  ruled("C1", "N1=off"),
                  verdict("B2", {"id": "N2", "key": "rounds:x.limit", "how": "again",
                                 "needs": "lead"}))

    assert [(found.id, found.stage, found.state) for found in switches.of_round(view)] == [
        ("N1", "B1", "off"), ("N2", "B2", "open")]


def test_a_row_restates_a_switch_whose_off_came_after_it_as_the_log_stood_then():
    view = folded(recorded(key="rounds:x.limit", install=False),
                  verdict("B1", {"id": "N2", "key": "rounds:x.limit", "how": "again",
                                 "needs": "lead"}),
                  ruled("C1", "N1=off"))

    assert [(found.id, found.stage, found.state) for found in switches.of_round(view)] == [
        ("N1", "B1", "off")]


def test_a_row_reads_a_switch_ruled_off_for_a_key_that_may_be_a_question_as_open():
    view = folded(recorded(key="rounds:notices.timer"), ruled("C1", "N1=off"),
                  verdict("B2", {"id": "N2", "key": "rounds:notices.timer",
                                 "how": "again", "needs": "lead"}))

    assert [(found.id, found.stage, found.state) for found in switches.of_round(view)] == [
        ("N1", "B2", "open")]


def test_a_ruling_taken_back_leaves_no_answer_and_a_later_one_replaces_it():
    taken = folded(recorded(), ruled("C1", "N1=on"),
                   {"type": "ruling.recorded", "id": "C2", "record": PTR,
                    "kind": "process", "rules": "revoke:C1", "revokes": "C1"})
    assert one(taken).answer is None

    replaced = folded(recorded(), ruled("C1", "N1=on"),
                      ruled("C2", "N1=off", supersedes="C1"))
    assert (one(replaced).answer, one(replaced).answered_by) == ("off", "C2")


def test_an_answer_at_the_install_is_the_later_word_until_a_newer_ruling():
    view = folded(recorded(key="rounds:notices.timer"), ruled("C1", "N1=on"),
                  {"type": switches.ANSWERED, "id": "N1", "chose": "off",
                   "value": False, "host": "box"})
    assert (one(view).answer, one(view).answered_by, one(view).state) == (
        "off", "install", "off")

    later = folded(recorded(key="rounds:notices.timer"), ruled("C1", "N1=on"),
                   {"type": switches.ANSWERED, "id": "N1", "chose": "off"},
                   ruled("C2", "N1=on", supersedes="C1"))
    assert (one(later).answer, one(later).state) == ("on", "open")


def test_a_switch_whose_stage_left_the_plan_leaves_with_it():
    view = folded(recorded(stage="B2"),
                  {"type": "ruling.recorded", "id": "C1", "record": PTR,
                   "kind": "process", "rules": "unstage:B2"})

    assert (one(view).state, switches.open_of(view)) == ("left", ())


# -- due -----------------------------------------------------------------------------------

def test_a_switch_with_a_stage_is_due_once_that_stage_is_finished():
    view = folded(recorded(stage="B1"))
    assert switches.steps_of(view) == ()

    view = folded(recorded(stage="B1"), finished("B1"))
    assert [found.id for found in switches.steps_of(view)] == ["N1"]
    assert [found.id for found in switches.steps_of(view, "B1")] == ["N1"]
    assert switches.steps_of(view, "B2") == ()


def test_a_stage_less_switch_is_due_only_once_every_stage_of_the_plan_is_finished():
    assert switches.steps_of(folded(recorded())) == ()
    assert switches.steps_of(folded(recorded(), finished("B1"))) == ()

    view = folded(recorded(), finished("B1"), finished("B2"))
    assert [found.id for found in switches.steps_of(view)] == ["N1"]


def test_a_stage_less_switch_of_a_round_with_no_stage_is_never_due():
    bare = state.fold([{"v": 1, "n": 1, "at": AT, "actor": "lead",
                        "type": "round.opened", "description": "a round",
                        "flow": "full", "steps": []},
                       {"v": 1, "n": 2, "at": AT, "actor": "lead", **recorded()}])

    assert switches.open_of(bare) != () and switches.steps_of(bare) == ()


# -- who owes it ---------------------------------------------------------------------------

def test_a_lead_switch_with_no_answer_is_the_operator_s_until_answered():
    view = folded(recorded())
    assert switches.owner(one(view), fenced=False) == "operator"
    assert switches.asks(one(view))

    view = folded(recorded(), ruled("C1", "N1=on"))
    assert switches.owner(one(view), fenced=False) == "lead"
    assert not switches.asks(one(view))


def test_a_key_the_core_keeps_for_the_operator_is_the_operator_s_whatever_needs_says():
    view = folded(recorded(key="rounds:notices.timer"), ruled("C1", "N1=on"))

    assert switches.owner(one(view), fenced=True) == "operator"
    core = switches.Core(read=lambda module, key: Reading(declared=False),
                         timers=lambda module, key: ["notice"])
    assert switches.is_fenced(one(view), core)


def test_a_turn_off_step_is_the_lead_s_unless_only_the_operator_can_do_it():
    view = folded(recorded(), marked(), ruled("C1", "N1=off"))
    assert switches.owner(one(view), fenced=True) == "lead"

    view = folded(recorded(needs="operator"), marked(), ruled("C1", "N1=off"))
    assert switches.owner(one(view), fenced=False) == "operator"


def test_an_install_question_the_core_reads_answered_asks_nothing_more():
    view = folded(recorded(key="rounds:notices.timer"))
    answered = Reading(declared=True, value=True, default=False,
                       install={"question": "q", "answered": True})

    assert not switches.asks(one(view), answered)
    assert switches.answer_of(one(view), answered) == "on"
    assert switches.owner(one(view), fenced=False, reading=answered) == "lead"


# -- reading the core ----------------------------------------------------------------------

def test_parse_show_reads_a_key_and_an_entry_of_a_switch_table():
    text = json.dumps([
        {"name": "notices.timer", "value": True, "default": False, "source": "file",
         "install": {"question": "q", "answered": True, "suggested": False}},
        {"name": "timers", "value": {}, "default": {}, "source": "default",
         "install": None, "switch_table": True,
         "entries": [{"name": "sweep", "value": True, "source": "file",
                      "install": None}]}])

    key = switches.parse_show(text, "notices.timer")
    assert (key.declared, key.reads_on, key.is_question, key.answered) == (
        True, True, True, True)
    entry = switches.parse_show(text, "timers.sweep")
    assert (entry.declared, entry.reads_on, entry.source) == (True, True, "file")
    missing = switches.parse_show(text, "timers.other")
    assert (missing.declared, missing.problem) == (
        False, "the installed module declares no timers.other")


def test_parse_show_says_why_a_read_shows_nothing():
    assert switches.parse_show('{"error": "bad file", "fix": "f"}', "k").problem == (
        "bad file")
    assert not switches.parse_show("not json", "k").declared


# -- what a mark writes --------------------------------------------------------------------

def entry(view, reading, record=None, switch_id="N1"):
    return switches.marked_entry(one(view, switch_id), reading, record=record,
                                 host="box", name=NAME)


def test_a_key_that_reads_on_here_is_marked_with_its_value_and_host_and_no_pointer():
    view = folded(recorded(key="rounds:x.limit"))

    made = entry(view, Reading(declared=True, value=5, default=0, source="file"))
    assert isinstance(made, write.Entry)
    assert (made.type, made.fields) == (switches.MARKED, {
        "id": "N1", "state": "done", "turn": "on", "value": 5, "host": "box",
        "read": True})


def test_a_key_the_read_can_t_show_needs_a_pointer_and_is_marked_not_read():
    view = folded(recorded(key="rounds:x.limit"))
    default = Reading(declared=True, value=0, default=0, source="default")

    refused = entry(view, default)
    assert isinstance(refused, Unmet)
    assert "rounds:x.limit reads its default here" in refused.reason
    made = entry(view, default, record=PTR)
    assert made.fields == {"id": "N1", "state": "done", "turn": "on", "record": PTR,
                           "read": False, "host": "box"}


def test_a_keyless_switch_is_marked_with_a_pointer_of_a_known_shape():
    view = folded(recorded(what="fill the row"))

    assert isinstance(entry(view, None), Unmet)
    assert isinstance(entry(view, None, record="no shape at all"), Unmet)
    assert entry(view, None, record=PTR).fields["read"] is False


def test_a_closed_switch_writes_nothing_and_one_with_no_step_is_refused():
    assert entry(folded(recorded(), marked()), None, record=PTR) is None
    assert entry(folded(recorded(), ruled("C1", "N1=off")), None, record=PTR) is None
    refused = entry(folded(recorded(needs="none")), None, record=PTR)
    assert isinstance(refused, Unmet) and "not a switch" in refused.reason


def test_an_install_question_is_marked_once_the_core_reads_it_answered():
    view = folded(recorded(key="rounds:notices.timer"), ruled("C1", "N1=on"))
    unanswered = Reading(declared=True, value=False, default=False,
                         install={"answered": False})
    on = Reading(declared=True, value=True, default=False, install={"answered": True})

    refused = entry(view, unanswered)
    assert isinstance(refused, Unmet)
    assert refused.fix == "moxi config answer rounds notices.timer on"
    assert entry(view, on).fields["install"] is True


def test_an_off_answered_at_the_install_after_an_on_ruling_is_recorded_as_his_answer():
    view = folded(recorded(key="rounds:notices.timer"), ruled("C1", "N1=on"))
    off = Reading(declared=True, value=False, default=False, install={"answered": True})

    made = entry(view, off)
    assert (made.type, made.fields) == (switches.ANSWERED, {
        "id": "N1", "chose": "off", "value": False, "host": "box"})


def test_the_off_of_a_key_read_as_an_unanswered_install_question_is_written_first():
    view = folded(recorded(key="rounds:notices.timer"), ruled("C1", "N1=off"))
    unanswered = Reading(declared=True, value=False, default=False,
                         install={"answered": False})
    answered = Reading(declared=True, value=False, default=False,
                       install={"answered": True})

    refused = entry(view, unanswered, record=PTR)
    assert isinstance(refused, Unmet)
    assert refused.fix == "moxi config answer rounds notices.timer off"
    made = entry(view, answered)
    assert (made.type, made.fields) == (switches.MARKED, {
        "id": "N1", "state": "done", "turn": "off", "install": True, "value": False,
        "host": "box", "read": True})
    assert one(folded(recorded(key="rounds:notices.timer"), ruled("C1", "N1=off"),
                      marked(turn="off", install=True))).state == "off"


def test_the_off_of_a_key_read_as_no_install_question_is_marked_at_its_default():
    view = folded(recorded(key="rounds:x.limit"), ruled("C1", "N1=off"))

    made = entry(view, Reading(declared=True, value=0, default=0))
    assert (made.type, made.fields["turn"], made.fields["read"]) == (
        switches.MARKED, "off", True)


def test_a_turn_off_step_is_marked_once_the_key_reads_its_default_again():
    view = folded(recorded(key="rounds:x.limit"), marked(), ruled("C1", "N1=off"))

    assert entry(view, Reading(declared=True, value=0, default=0)).fields["turn"] == (
        "off")
    assert isinstance(entry(view, Reading(declared=True, value=5, default=0)), Unmet)


@pytest.mark.parametrize("given", ["N1", "N12"])
def test_ids_and_ruling_items(given):
    assert switches.ID.fullmatch(given)
    assert switches.item(f"{given}=on") == given
    assert switches.item("B1.M1=accept") is None
