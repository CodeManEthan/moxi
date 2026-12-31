"""The lead's pick on a switch: given when a switch is recorded or said again, carried
by a build report's row and the event it becomes, needed by the typed command for a new
switch an agent can turn on, and shown beside the question in `list --waiting`, the
read API, `open_questions` and the switch views. A switch with no pick, an older log or
report among them, reads as before and says that the lead's pick is still pending."""

from __future__ import annotations

import json

import pytest
from moxi import modules
from test_switch_landing import core
from test_switch_report import TOP, write
from test_switch_surfaces import cut, plain
from test_switch_shown import finished, folded, recorded, ruled, shown, verdict

from moxi_rounds import (api, connector, index, listing, log, opening, report_block,
                         ruling, showing, switches, verdicts)
from moxi_rounds.cli import main
from moxi_rounds.errors import Refused
from connector_kit import call

API = modules.load("connector", interface=2).api
A = "proj-a/a-round"
PTR = "https://example.test/said-on"
NOW = "2026-12-09T10:00:00Z"
T1 = "2026-12-08T10:00:00Z"
KEY = "rounds:a.b"
HOW = "moxi config set rounds a.b true"


@pytest.fixture(autouse=True)
def no_core(monkeypatch):
    """Every key reads as undeclared and switches no timer."""
    monkeypatch.setattr(switches, "CORE", core())


@pytest.fixture
def rounds(tmp_path, add_project, capsys):
    """`proj-a` with the round `a-round`, stages B1 and B2. Returns its folder."""
    add_project("proj-a", notes_root=tmp_path / "notes")
    opening.open_round(A, description="a round", by="planner", flow="fix", at=T1)
    round_dir = tmp_path / "notes" / "rounds" / "a-round"
    for stage in ("B1", "B2"):
        log.append(log.round_log(round_dir), "stage.declared",
                   {"id": stage, "repo": "proj-a", "branch": f"b-{stage.lower()}",
                    "after": []}, by="planner")
    capsys.readouterr()
    return round_dir


def logged(round_dir) -> list[dict]:
    return log.read(log.round_log(round_dir))


def land(round_dir, stage="B1") -> None:
    log.append(log.round_log(round_dir), "finish.done", {"stage": stage, "tip": "0" * 40},
               by="lead")


def switch(*argv) -> int:
    return main(["switch", A, *argv, "--as", "lead"])


# -- the typed command -------------------------------------------------------------------

def test_a_new_switch_an_agent_can_turn_on_needs_a_pick_and_the_refusal_adds_it(
        rounds, capsys):
    before = logged(rounds)

    assert switch("--key", KEY, "--how", HOW, "--needs", "lead", "--stage", "B1") != 0

    err = capsys.readouterr().err
    assert "carries the lead's pick" in err
    assert (f"moxi rounds switch {A} --key {KEY} --how '{HOW}' --needs lead --stage B1 "
            "--pick on|off") in err
    assert logged(rounds) == before


def test_the_printed_command_with_its_pick_records_the_switch(rounds, capsys):
    assert switch("--key", KEY, "--how", HOW, "--needs", "lead", "--stage", "B1",
                  "--pick", "on") == 0

    out = capsys.readouterr().out
    assert "  the lead's pick: on" in out
    last = logged(rounds)[-1]
    assert (last["type"], last["id"], last["pick"]) == (switches.RECORDED, "N1", "on")
    assert switches.find(listing_state(rounds), "N1").pick == "on"


def listing_state(round_dir):
    from moxi_rounds import state

    return state.fold(logged(round_dir))


@pytest.mark.parametrize("argv", [
    # A step only the operator does holds no choice for an agent.
    ("--what", "install the unit", "--how", "moxi install rounds", "--needs",
     "operator"),
])
def test_a_step_only_the_operator_does_needs_no_pick(rounds, capsys, argv):
    assert switch(*argv) == 0

    assert "pick" not in logged(rounds)[-1]
    assert "the lead's pick" not in capsys.readouterr().out


def test_a_switch_whose_answer_was_given_before_it_was_recorded_needs_no_pick(
        rounds, capsys):
    # A log that holds the answer first, as one moved or mended by hand may.
    log.append(log.round_log(rounds), "ruling.recorded", {
        "id": "C1", "record": PTR, "kind": "substance", "rules": "N1=on",
        "chose": "on", "stages": "none"}, by="lead")

    assert switch("--key", KEY, "--how", HOW, "--needs", "lead") == 0

    one = switches.find(listing_state(rounds), "N1")
    assert (one.answer, one.pick, one.pick_pending) == ("on", None, False)


def test_the_api_records_without_a_pick_as_an_older_caller_does(rounds):
    written = switches.record(A, key=KEY, how=HOW, needs="lead", by="lead")

    assert (written.switch.pick, written.switch.pick_pending) == (None, True)
    with pytest.raises(Refused):
        switches.record(A, key="rounds:c.d", how=HOW, needs="lead", by="lead",
                        require_pick=True)


def test_a_pick_is_said_again_and_changes_no_answer_owner_or_state(rounds, capsys):
    switches.record(A, key=KEY, how=HOW, needs="lead", by="lead", stage="B1")
    land(rounds)
    view = listing_state(rounds)
    was = switches.find(view, "N1")
    owed = switches.obligation(was, due=True, reading=None)

    assert switch("N1", "--pick", "off") == 0

    assert "  the lead's pick: off" in capsys.readouterr().out
    last = logged(rounds)[-1]
    assert (last["type"], last["pick"]) == (switches.CHANGED, "off")
    now = switches.find(listing_state(rounds), "N1")
    assert now.pick == "off"
    assert (now.answer, now.state, now.step, now.needs) == (
        was.answer, was.state, was.step, was.needs)
    assert switches.obligation(now, due=True, reading=None) == owed


def test_a_pick_that_is_neither_on_nor_off_is_refused(rounds, capsys):
    switches.record(A, key=KEY, how=HOW, needs="lead", by="lead", pick="on")

    with pytest.raises(Exception, match="neither on nor off"):
        switches.restate(A, "N1", by="lead", pick="maybe")
    assert switch("N1", "--pick", "maybe") != 0


def test_an_answer_stands_whatever_the_pick_says():
    view = folded(recorded("N1", key=KEY, stage="B1", pick="on"), ruled("C1", "N1=off"),
                  {"type": switches.CHANGED, "id": "N1", "pick": "on"}, finished("B1"))

    one = switches.find(view, "N1")

    assert (one.answer, one.answered_by, one.pick, one.step) == ("off", "C1", "on", "off")


# -- older logs and reports ----------------------------------------------------------------

def test_an_older_log_folds_to_the_same_switches_with_no_pick():
    older = folded(recorded("N1", key=KEY, stage="B1"), recorded("N2", what="a row"),
                   ruled("C1", "N2=on"), finished("B1"))
    newer = folded(recorded("N1", key=KEY, stage="B1", pick="off"),
                   recorded("N2", what="a row", pick="on"), ruled("C1", "N2=on"),
                   finished("B1"))

    for old, new in zip(switches.of_round(older), switches.of_round(newer), strict=True):
        assert old.pick is None
        assert {**old.data(), "pick": new.pick} == new.data()
        assert switches.obligation(old, reading=None) == switches.obligation(
            new, reading=None)


def test_a_report_row_carries_the_pick_into_its_event_and_the_switch(tmp_path):
    path = write(tmp_path, TOP + 'switches = "listed"\n',
                 '[[switch]]\nid = "N1"\nkey = "rounds:a.b"\nwhat = ""\n'
                 'how = "set it"\nneeds = "lead"\npick = "on"\n',
                 '[[switch]]\nid = "N2"\nkey = ""\nwhat = "a row"\nhow = "fill it"\n'
                 'needs = "lead"\n')

    read = report_block.read(path)
    rows = verdicts.lists(read)["switches"]

    assert [one.pick for one in read.switch_rows] == ["on", None]
    assert rows[0]["pick"] == "on" and "pick" not in rows[1]
    view = folded(verdict("B1", *rows))
    assert [(one.id, one.pick, one.pick_pending) for one in switches.of_round(view)] == [
        ("N1", "on", False), ("N2", None, True)]


def test_a_report_row_with_no_pick_keeps_the_pick_on_record():
    view = folded(recorded("N1", key=KEY, stage="B1", pick="off"),
                  verdict("B1", {"id": "N1", "key": KEY, "how": "set it",
                                 "needs": "lead"}))

    assert switches.find(view, "N1").pick == "off"


def test_a_report_row_with_a_pick_that_is_neither_is_refused(tmp_path):
    from moxi_rounds.errors import BadBlock

    path = write(tmp_path, TOP + 'switches = "listed"\n',
                 '[[switch]]\nid = "N1"\nkey = "rounds:a.b"\nwhat = ""\n'
                 'how = "set it"\nneeds = "lead"\npick = "yes"\n')

    with pytest.raises(BadBlock):
        report_block.read(path)


# -- where the operator looks ------------------------------------------------------------

def test_the_waiting_list_gives_the_lead_s_pick_for_an_unanswered_landed_switch(
        rounds, capsys):
    switches.record(A, key=KEY, how=HOW, needs="lead", by="lead", stage="B1",
                    pick="on")
    switches.record(A, what="an older row", how="fill it", needs="lead", by="lead",
                    stage="B1")
    land(rounds)

    assert main(["list", "--waiting"]) == 0
    out = capsys.readouterr().out
    yours = out.split(f"{listing.AGENTS}:")[0]
    first, second = yours.split(f"  {A} N2: ")
    assert f"  {A} N1: {KEY}" in first
    assert "    the lead's pick: on" in first
    assert "    the lead's pick: still pending" in second
    assert main(["list", "--waiting", "--json"]) == 0
    listed = json.loads(capsys.readouterr().out)["switches"]
    assert [(one["id"], one["pick"], one["asks"]) for one in listed] == [
        ("N1", "on", "answer"), ("N2", None, "answer")]


def test_an_answer_before_landing_and_a_person_only_step_carry_no_pick_line(
        rounds, capsys):
    switches.record(A, key=KEY, how=HOW, needs="lead", by="lead", stage="B1",
                    pick="on")
    ruling.rule(A, item="N1=on", record=PTR, by="lead")
    switches.record(A, what="install the unit", how="moxi install rounds",
                    needs="operator", by="lead", stage="B1")
    land(rounds)

    assert main(["list", "--waiting"]) == 0
    out = capsys.readouterr().out
    yours, agents = out.split(f"{listing.AGENTS}:")
    # Approved and still off: the lead's step, not the operator's.
    assert f"{A} N1" not in yours
    assert f"  {A} N2: install the unit" in yours
    assert "the lead's pick" not in yours
    shown_one = showing._switch_data(shown(listing_state(rounds)),
                                     switches.find(listing_state(rounds), "N1"))
    assert (shown_one["pick"], shown_one["answered"], shown_one["owed_by"]) == (
        "on", "on", "lead")


def test_the_index_body_and_the_api_carry_the_pick(rounds):
    switches.record(A, key=KEY, how=HOW, needs="lead", by="lead", stage="B1",
                    pick="off")

    [(_id, body)] = index.ITEMS[index.SWITCH](listing_state(rounds))
    assert body["pick"] == "off"
    [item] = api.operator_items()["switches"]
    assert (item["id"], item["pick"], item["asks"]) == ("N1", "off", "answer")


def test_the_switch_view_says_the_pick_or_that_it_is_pending():
    view = folded(recorded("N1", key=KEY, stage="B1", pick="on"),
                  recorded("N2", what="a row"),
                  recorded("N3", what="a unit", needs="operator"))
    found = {one["id"]: one for one in showing._switches(shown(view))}

    assert "the lead's pick: on" in showing.switch_facts(found["N1"])
    assert "the lead's pick: still pending" in showing.switch_facts(found["N2"])
    assert not any("pick" in line for line in showing.switch_facts(found["N3"]))
    assert found["N1"]["pick"] == "on" and found["N2"]["pick"] is None


def item(key="N1", pick=None):
    return {"project": "proj-a", "round": A, "id": key, "text": f"{KEY}: set it",
            "at": T1, "key": KEY, "what": None, "how": "set it", "needs": "lead",
            "stage": "B1", "answer": None, "pick": pick, "step": "on", "due": True,
            "by": "lead", "asks": "answer", "once_done": "x"}


def test_open_questions_gives_the_pick_beside_the_question():
    found = {"open": [], "decisions": [], "jobs": [], "answered": [], "owed": 0,
             "waits": 0, "unreadable": 0,
             "switches": [item("N1", "on"), item("N2")]}
    _state, provider = connector.build(
        API, items=lambda: found, now=lambda: NOW, secrets=lambda: plain,
        sessions=lambda: cut, notes=lambda: None)

    result = call(provider, connector.TOOL)[0]

    assert [one["pick"] for one in result.structured["items"]] == ["on", None]
    assert "  the lead's pick: on\n  your answer: on or off" in result.text
    assert "  the lead's pick: still pending\n  your answer: on or off" in result.text
