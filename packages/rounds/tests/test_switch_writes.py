"""Switches through the write path: what `record`, `restate` and `mark` append to a
round's log, and the operator's answer for a switch, `N<n>=on|off`, as a ruling."""

from __future__ import annotations

import pytest

from moxi_rounds import answering, corrections, log, opening, ruling, state, switches
from moxi_rounds.errors import BadArgument, Refused
from moxi_rounds.switches import Reading

ROUND = "proj-a/a-round"
SAID = "comms:1234567"
PTR = "https://example.test/turned-on"
KEY = "rounds:notices.timer"


def core(reading: Reading | None = None, timers=()) -> switches.Core:
    """A core that reads every key as `reading` (undeclared when None) and says it
    switches `timers`."""
    return switches.Core(read=lambda module, name: reading or Reading(declared=False),
                         timers=lambda module, name: list(timers))


@pytest.fixture
def round_dir(add_project, tmp_path):
    """`proj-a`'s round in the `fix` flow with the stage B1 in its plan."""
    add_project("proj-a", tmp_path / "notes")
    opening.open_round(ROUND, description="a placeholder round", by="planner",
                       flow="fix")
    made = tmp_path / "notes" / "rounds" / "a-round"
    log.append(log.round_log(made), "stage.declared",
               {"id": "B1", "repo": "proj-a", "branch": "work", "after": []},
               by="planner")
    return made


def logged(round_dir) -> list[dict]:
    return log.read(log.round_log(round_dir))


def folded(round_dir) -> state.State:
    return state.fold(logged(round_dir))


def refused(call, *args, **more) -> str:
    with pytest.raises(Refused) as caught:
        call(*args, **more)
    return str(caught.value)


def record(**more) -> switches.Written:
    given = {"how": "moxi config set rounds notices.timer true", "needs": "lead",
             "by": "lead", "key": KEY, "core": core(), **more}
    return switches.record(ROUND, **given)


def rule(item, **more):
    return ruling.rule(ROUND, item=item, record=SAID, by="planner", **more)


# -- record, restate, mark ---------------------------------------------------------------

def test_record_appends_one_switch_and_names_its_id(round_dir):
    written = record(stage="B1")

    assert written.switch.id == "N1" and written.switch.state == "open"
    last = logged(round_dir)[-1]
    assert (last["type"], last["id"], last["key"], last["needs"], last["stage"]) == (
        "switch.recorded", "N1", KEY, "lead", "B1")
    assert "install" not in last
    assert record(key=None, what="fill the retest row").switch.id == "N2"


def test_record_refuses_a_second_open_switch_for_a_key_and_names_the_first(round_dir):
    record()
    before = logged(round_dir)

    said = refused(record)

    assert "N1 is an open switch of proj-a/a-round for rounds:notices.timer" in said
    assert logged(round_dir) == before


def test_record_refuses_a_lead_for_a_key_the_core_keeps_and_a_stage_not_planned(
        round_dir):
    assert "only the operator turns on" in refused(
        record, core=core(timers=["moxi-notices.timer"]))
    assert "has no stage B7" in refused(record, stage="B7")
    assert record(needs="operator", core=core(timers=["moxi-notices.timer"])).switch


def test_record_marks_a_key_the_core_reads_as_an_install_question(round_dir):
    record(core=core(Reading(declared=True, value=False, default=False,
                             install={"answered": False})))

    assert logged(round_dir)[-1]["install"] is True
    assert switches.find(folded(round_dir), "N1").install


def test_record_marks_a_key_the_core_reads_declared_as_no_install_question(round_dir):
    record(core=core(Reading(declared=True, value=False, default=False)))
    rule("N1=off")

    assert logged(round_dir)[-2]["install"] is False
    assert switches.find(folded(round_dir), "N1").state == "off"


def test_an_off_for_a_key_landed_as_an_install_question_waits_for_its_answer(round_dir):
    record(stage="B1")
    rule("N1=off")
    unanswered = core(Reading(declared=True, value=False, default=False,
                              install={"question": True, "answered": False}))
    assert switches.find(folded(round_dir), "N1").state == "open"

    said = refused(switches.mark, ROUND, "N1", by="lead", core=unanswered)

    assert "moxi config answer rounds notices.timer off" in said
    answered = core(Reading(declared=True, value=False, default=False,
                            install={"question": True, "answered": True}))
    written = switches.mark(ROUND, "N1", by="lead", core=answered)
    assert (written.event["turn"], written.switch.state) == ("off", "off")


def test_a_second_record_for_a_key_ruled_off_goes_by_the_same_test_as_a_row(round_dir):
    declared = core(Reading(declared=True, value=False, default=False))
    record(core=declared)
    rule("N1=off")

    assert record(core=declared).switch.id == "N2"


def test_restate_attaches_a_stage_and_refuses_a_switch_the_round_lacks(round_dir):
    record()

    written = switches.restate(ROUND, "N1", stage="B1", by="lead", core=core())

    assert written.switch.stage == "B1"
    assert logged(round_dir)[-1] == {**logged(round_dir)[-1], "type": "switch.changed",
                                     "id": "N1", "stage": "B1"}
    assert "holds no switch N9" in refused(switches.restate, ROUND, "N9", stage="B1",
                                           by="lead", core=core())


def test_mark_reads_the_key_on_and_a_second_mark_writes_nothing(round_dir):
    record()
    on = core(Reading(declared=True, value=True, default=False, source="file"))

    written = switches.mark(ROUND, "N1", by="lead", core=on)

    assert (written.switch.state, written.event["read"], written.event["value"]) == (
        "done", True, True)
    count = len(logged(round_dir))
    again = switches.mark(ROUND, "N1", by="lead", core=on)
    assert again.found and again.event is None and len(logged(round_dir)) == count


def test_mark_of_a_key_at_its_default_needs_a_pointer(round_dir):
    record()
    default = core(Reading(declared=True, value=False, default=False))

    assert "reads its default here" in refused(switches.mark, ROUND, "N1", by="lead",
                                               core=default)
    written = switches.mark(ROUND, "N1", by="lead", record=PTR, core=default)
    assert (written.event["read"], written.event["record"]) == (False, PTR)


def test_an_off_answered_at_the_install_after_an_on_ruling_closes_the_step(round_dir):
    record(needs="operator")
    rule("N1=on")
    off = core(Reading(declared=True, value=False, default=False,
                       install={"answered": True}))

    written = switches.mark(ROUND, "N1", by="lead", core=off)

    assert written.event["type"] == "switch.answered"
    assert (written.switch.state, written.switch.answered_by) == ("off", "install")


# -- the operator's answer ---------------------------------------------------------------

def test_an_answer_is_one_ruling_of_substance_on_no_stage(round_dir):
    record()

    ruled = rule("N1=on")

    event = logged(round_dir)[-1]
    assert (event["type"], event["kind"], event["rules"], event["chose"],
            event["stages"]) == ("ruling.recorded", "substance", "N1=on", "on", "none")
    assert ruled.answers == {"id": "N1", "text": KEY, "chose": "on", "line": None}
    assert answering.lines(None, ruled.answers) == [f"answers N1: {KEY}", "chose on"]
    found = switches.find(folded(round_dir), "N1")
    assert (found.answer, found.answered_by) == ("on", "C1")


def test_a_second_answer_names_the_first_and_one_taken_back_leaves_none(round_dir):
    record()
    rule("N1=on")

    said = refused(rule, "N1=off")
    assert "N1 is already answered, on, by C1" in said
    assert "--supersedes C1" in said

    rule("N1=off", supersedes="C1")
    assert switches.find(folded(round_dir), "N1").answer == "off"
    rule("revoke:C2")
    found = switches.find(folded(round_dir), "N1")
    assert (found.answer, found.state) == (None, "open")


def test_an_answer_refuses_a_switch_the_round_lacks_and_a_word_not_on_or_off(round_dir):
    record()

    assert "has no switch N9" in refused(rule, "N9=on")
    with pytest.raises(BadArgument, match="not what is ruled of a switch"):
        rule("N1=yes")
    with pytest.raises(BadArgument, match="--stages is for a plain ruling"):
        rule("N1=on", stages="B1")


def test_an_answer_is_corrected_as_a_ruling_of_a_switch():
    kind = corrections.kind_of("N3=off")

    assert kind is not None and kind.name == "a ruling of a switch"
    assert corrections.item_of("N3=off") == corrections.item_of("N3=on") == "N3"
    assert corrections.kind_of("N3") is None
