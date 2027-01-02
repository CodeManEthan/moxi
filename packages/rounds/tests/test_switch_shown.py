"""Switches in what a round says of itself: the close waits for every open one, `show`
lists each, a finished stage with an open install step reads as landed, not installed
yet, a finished stage with any other open switch reads as landed, still off, and the
round's note carries the same lines."""

from __future__ import annotations

from pathlib import Path

import pytest

from moxi_rounds import (closing, log, opening, rendering, settings, showing, state,
                        switches)
from moxi_rounds.switches import Reading

NAME = "proj-a/a-round"
AT = "2026-12-08T10:00:00Z"
PTR = "https://example.test/turned-on"
KEY = "rounds:notices.timer"
HOW = "update this environment from /opt/app"
OTHER_HOW = "update this environment once its source record can be read"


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


def install(switch_id="N1", stage="B1", how=HOW) -> dict:
    """An install step as finish records one: no key, owed by the director."""
    return {"type": switches.RECORDED, "id": switch_id, "how": how, "needs": "director",
            "kind": "install", "stage": stage,
            "what": "the install at /opt/app on build-host carries abcdef123456",
            "landing": "abcdef1234567890abcdef1234567890abcdef12", "repo": "proj-a",
            "prefix": "/opt/app", "host": "build-host"}


def finished(stage) -> dict:
    return {"type": "finish.done", "stage": stage, "tip": "abc"}


def marked(switch_id="N1", turn="on", **more) -> dict:
    return {"type": switches.MARKED, "id": switch_id, "state": "done", "turn": turn,
            **more}


def ruled(ruling_id, rules) -> dict:
    return {"type": "ruling.recorded", "id": ruling_id, "record": PTR,
            "kind": "substance", "rules": rules, "chose": rules.partition("=")[2],
            "stages": "none"}


def verdict(stage, *rows) -> dict:
    return {"type": "verdict.recorded", "kind": "build", "stage": stage,
            "verdict": "publishable", "by": "critic", "report": "report.md",
            "switches": list(rows)}


def shown(view: state.State) -> showing.Shown:
    return showing.Shown(name=NAME, project="proj-a", slug="a-round",
                         round_dir=Path("a-round"), state=view)


def listed(view: state.State) -> dict[str, dict]:
    return {one["id"]: one for one in showing._switches(shown(view))}


def stage_lines(view: state.State) -> dict[str, str]:
    return {one["id"]: showing.stage_line(one) for one in showing._stages(view)}


# -- the close ---------------------------------------------------------------------------

def test_the_close_waits_for_every_open_switch_due_or_not_with_a_stage_or_without():
    view = folded(recorded("N1", key=KEY, stage="B1"), recorded("N2", what="a row"),
                  recorded("N3", what="a unit", stage="B2"), marked("N3"))

    waited = closing.waits(view)

    assert "switch N1, open" in waited and "switch N2, open" in waited
    assert "switch N3, open" not in waited
    assert not switches.is_due(view, switches.find(view, "N1"))


def test_an_off_ruling_or_a_row_that_finds_no_switch_frees_the_close():
    view = folded(recorded("N1", what="a row"), recorded("N2", key=KEY),
                  ruled("R1", "N1=off"),
                  verdict("B1", {"id": "N2", "key": KEY, "needs": "none",
                                 "what": "its default is how it runs"}))

    assert not [line for line in closing.waits(view) if line.startswith("switch ")]


def test_an_off_for_a_key_that_may_be_an_install_question_holds_the_close():
    view = folded(recorded("N1", key=KEY, stage="B1"), ruled("R1", "N1=off"),
                  finished("B1"))

    assert "switch N1, open" in closing.waits(view)
    assert stage_lines(view)["B1"].endswith("landed, still off: N1")


def test_a_turn_off_step_holds_the_close_again():
    view = folded(recorded("N1", key=KEY), marked("N1"), ruled("R1", "N1=off"))

    assert "switch N1, open" in closing.waits(view)


# -- show --------------------------------------------------------------------------------

def test_a_finished_stage_with_an_open_switch_reads_landed_still_off_with_its_ids():
    view = folded(recorded("N1", key=KEY, stage="B1"),
                  recorded("N2", what="a row", stage="B1"),
                  recorded("N3", what="a unit", stage="B2"), finished("B1"))

    lines = stage_lines(view)

    assert lines["B1"].endswith("; landed, still off: N1, N2")
    assert lines["B2"] == "B2: proj-a on b2"


def test_a_finished_stage_with_an_open_install_step_reads_not_installed_yet():
    view = folded(install("N2"), recorded("N1", key=KEY, stage="B1"), finished("B1"))

    line = stage_lines(view)["B1"]
    stage = showing._stages(view)[0]

    assert line.endswith(f"; landed, not installed yet: N2 (how: {HOW}); "
                         "landed, still off: N1")
    assert stage["install_steps"] == [{"id": "N2", "how": HOW}]
    assert stage["still_off"] == ["N2", "N1"]
    assert "landed" not in stage_lines(folded(install("N2")))["B1"]


def test_two_open_install_steps_are_named_with_each_how():
    view = folded(install("N1", how=HOW), install("N2", stage="B1", how=OTHER_HOW),
                  finished("B1"))

    assert stage_lines(view)["B1"].endswith(
        f"landed, not installed yet: N1 (how: {HOW}), N2 (how: {OTHER_HOW})")
    assert "still off" not in stage_lines(view)["B1"]


def test_a_closed_install_step_leaves_the_stage_finished():
    view = folded(install("N1"), finished("B1"),
                  marked("N1", read=True, value="abcdef123456", host="build-host"))

    assert stage_lines(view)["B1"].endswith("; finished")
    assert showing._stages(view)[0]["install_steps"] == []


def test_the_note_reads_the_same_install_line_as_show():
    more = (install("N1"), finished("B1"))
    view = folded(*more)

    text = rendering.note("proj-a", "a-round", events(*more))

    assert f"- stage {stage_lines(view)['B1']}" in text
    assert f"landed, not installed yet: N1 (how: {HOW})" in text


def test_the_director_setting_owes_an_open_install_step_or_the_round_lead():
    key = settings.schema().keys["defaults.director"]

    assert ("An open install step is owed by this name, or by the round's lead "
            "when the name is empty.") in key.doc
    assert "install step" in key.line and "round's lead" in key.line


def test_a_finished_stage_reads_finished_once_its_switches_are_closed():
    view = folded(recorded("N1", key=KEY, stage="B1"),
                  recorded("N2", what="a row", stage="B1"), finished("B1"),
                  marked("N1", record=PTR), ruled("R1", "N2=off"))

    assert stage_lines(view)["B1"].endswith("; finished")
    assert [one["still_off"] for one in showing._stages(view)] == [[], []]


def test_an_open_switch_not_due_says_when_and_how_to_answer_it():
    view = folded(recorded("N1", key=KEY, stage="B1"), recorded("N2", what="a row"))
    one, two = listed(view)["N1"], listed(view)["N2"]

    assert showing.switch_line(one) == f"switch N1, open: {KEY}"
    assert (one["due"], one["once_done"], one["answer_with"]) == (
        False, switches.mark_line(NAME, "N1"), switches.rule_line(NAME, "N1"))
    facts = showing.switch_facts(one)
    assert facts[1:] == ["needs: lead   stage: B1", "how: moxi config set x y",
                         f"answer: none yet: {switches.rule_line(NAME, 'N1')}",
                         "the lead's pick: still pending",
                         "step due once B1 is finished"]
    assert showing.switch_facts(two)[-1] == (
        "step due once every stage of the plan is finished")


def test_a_due_switch_names_its_step_and_the_command_that_marks_it():
    view = folded(recorded("N1", key=KEY, stage="B1"), ruled("R1", "N1=on"),
                  finished("B1"))
    one = listed(view)["N1"]

    facts = showing.switch_facts(one)
    assert "answer: on by ruling R1" in facts
    assert facts[-1] == f"step due, turns it on: {switches.mark_line(NAME, 'N1')}"
    assert one["answer_with"] is None


def test_a_done_switch_shows_its_mark_and_no_step():
    view = folded(recorded("N1", key=KEY, stage="B1"), finished("B1"),
                  marked("N1", read=True, value="true", host="box"),
                  recorded("N2", what="a row"), marked("N2", record=PTR))
    one, two = listed(view)["N1"], listed(view)["N2"]

    assert showing.switch_line(one) == f"switch N1, done: {KEY}"
    assert showing.switch_facts(one)[-1] == (
        f"turned on: read {KEY} = true on box   by: lead   at: {AT}")
    assert showing.switch_facts(two)[-1] == (
        f"turned on: record: {PTR}   by: lead   at: {AT}")
    assert (one["once_done"], one["answer_with"], one["due"]) == (None, None, False)


def test_a_row_that_finds_no_switch_is_shown_with_its_reason():
    view = folded(verdict("B1", {"id": "N1", "key": KEY, "needs": "none",
                                 "what": "0 means no limit"}))
    one = listed(view)["N1"]

    assert showing.switch_line(one) == f"switch N1, not a switch: {KEY}"
    assert showing.switch_facts(one) == ["from: report.md   by: critic   at: " + AT,
                                         "why: 0 means no limit"]


def test_an_off_answered_at_the_install_is_shown_so():
    view = folded(recorded("N1", key=KEY), ruled("R1", "N1=on"),
                  {"type": switches.ANSWERED, "id": "N1", "chose": "off"})

    assert "answer: off at the install" in showing.switch_facts(listed(view)["N1"])


# -- through the write path: show and the round's note -----------------------------------

@pytest.fixture
def round_dir(add_project, tmp_path):
    """`proj-a`'s round in the `fix` flow with the stage B1 in its plan."""
    add_project("proj-a", tmp_path / "notes")
    opening.open_round(NAME, description="a placeholder round", by="planner",
                       flow="fix")
    made = tmp_path / "notes" / "rounds" / "a-round"
    log.append(log.round_log(made), "stage.declared",
               {"id": "B1", "repo": "proj-a", "branch": "work", "after": []},
               by="planner")
    return made


def core() -> switches.Core:
    return switches.Core(read=lambda module, name: Reading(declared=False),
                         timers=lambda module, name: [])


def test_show_and_the_note_list_a_recorded_switch_and_the_close_waits_for_it(round_dir):
    switches.record(NAME, how="moxi config set rounds notices.timer true",
                    needs="lead", by="lead", key=KEY, stage="B1", core=core())

    found = showing.show(NAME, refresh=False)
    text = showing.as_text(found)
    note = (round_dir / "round-note.md").read_text(encoding="utf-8")

    assert f"switches: 1\n  switch N1, open: {KEY}\n" in text
    assert "switch N1, open" in closing.said(showing.data(found)["close"]["waits"])
    assert f"## Switches\n\n- switch N1, open: {KEY}\n" in note
    assert "  - step due once B1 is finished" in note
    assert rendering.PARTS[3].title == "Switches"
