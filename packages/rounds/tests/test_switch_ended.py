"""Switches of an ended round's landed work: a closed or dropped round takes the
operator's answer, by `moxi rounds rule` and the connector's `answer` tool, and the
step's mark, by `moxi rounds mark`, for an open switch whose stage landed, recorded
without reopening the round and without admitting another switch; such a switch stays
in `list --waiting` and `open_questions` until it is settled. A switch whose stage
never landed, or that left the plan, stays as it was."""

from __future__ import annotations

import json

import pytest
from moxi import modules
from test_connector_answer import Comms
from test_switch_landing import core
from test_switch_surfaces import cut, plain

from moxi_rounds import (api, connector, ending, listing, log, opening, ruling, state,
                         switches)
from moxi_rounds.cli import main
from moxi_rounds.errors import Refused
from connector_kit import call

API = modules.load("connector", interface=2).api
A = "proj-a/a-round"
PTR = "https://example.test/said-on"
DONE_PTR = "https://example.test/turned-on"
T1 = "2026-12-08T10:00:00Z"
NOW = "2026-12-09T10:00:00Z"
LANDING = "a" * 40


@pytest.fixture(autouse=True)
def no_core(monkeypatch):
    """Every key reads as undeclared and switches no timer."""
    monkeypatch.setattr(switches, "CORE", core())


def path_of(round_dir):
    return log.round_log(round_dir)


def logged(round_dir) -> list[dict]:
    return log.read(path_of(round_dir))


def land(round_dir, stage: str) -> None:
    """`stage`'s build commissioned, merged onto its target and finished."""
    path = path_of(round_dir)
    log.append(path, "build.commissioned", {
        "stage": stage, "repo": "proj-a", "branch": f"b-{stage.lower()}",
        "base": "0" * 40, "target": "main", "builder": "builder-1",
        "build": "0123456789abcdef"}, by="lead")
    log.append(path, "finish.action", {"stage": stage, "tip": "1" * 40, "kind": "merge",
                                       "state": "ok", "landing": LANDING}, by="lead")
    log.append(path, "finish.done", {"stage": stage, "tip": "1" * 40}, by="lead")


def end(round_dir, how: str) -> None:
    if how == "dropped":
        log.append(path_of(round_dir), "round.dropped", {"by": "operator",
                                                         "record": PTR}, by="lead")
    else:
        log.append(path_of(round_dir), "round.closed", {}, by="lead")


@pytest.fixture(params=["dropped", "closed"])
def ended(request, tmp_path, add_project, capsys):
    """`proj-a` with the round `a-round`, stages B1 and B2: B1 landed with its switches
    N1 (a keyed one, the lead's pick `on`) and N2 (a keyless one, no pick), N3 of B2,
    which never landed, then the round ended the fixture's way. Returns its folder."""
    add_project("proj-a", notes_root=tmp_path / "notes")
    opening.open_round(A, description="a round", by="planner", flow="fix", at=T1,
                       lead="a-lead")
    round_dir = tmp_path / "notes" / "rounds" / "a-round"
    for stage in ("B1", "B2"):
        log.append(path_of(round_dir), "stage.declared",
                   {"id": stage, "repo": "proj-a", "branch": f"b-{stage.lower()}",
                    "after": []}, by="planner")
    switches.record(A, key="rounds:a.b", how="moxi config set rounds a.b true",
                    needs="lead", by="lead", stage="B1", pick="on")
    switches.record(A, what="fill the export row", how="moxi config edit rounds",
                    needs="lead", by="lead", stage="B1")
    switches.record(A, what="a later row", how="fill it", needs="lead", by="lead",
                    stage="B2", pick="off")
    land(round_dir, "B1")
    end(round_dir, request.param)
    capsys.readouterr()
    return round_dir, request.param


def folded(round_dir) -> state.State:
    return state.fold(logged(round_dir))


def waiting_ids(capsys) -> list[tuple[str, str | None, str]]:
    assert main(["list", "--waiting", "--json"]) == 0
    return [(one["id"], one["pick"], one["asks"])
            for one in json.loads(capsys.readouterr().out)["switches"]]


def test_the_landed_switches_of_an_ended_round_stay_in_the_waiting_list(ended, capsys):
    round_dir, _how = ended

    assert waiting_ids(capsys) == [("N1", "on", "answer"), ("N2", None, "answer")]
    assert main(["list", "--waiting"]) == 0
    out = capsys.readouterr().out
    assert f"  {A} N1: rounds:a.b" in out and "    the lead's pick: on" in out
    assert f"  {A} N2: fill the export row" in out
    assert "    the lead's pick: still pending" in out
    assert f"{A} N3" not in out
    view = folded(round_dir)
    assert [switches.of_landed_work(view, one) for one in switches.of_round(view)] == [
        True, True, False]


def test_an_answer_in_an_ended_round_is_recorded_and_reopens_nothing(ended, capsys):
    round_dir, how = ended
    before = logged(round_dir)

    assert main(["rule", A, "N1=on", "--record", PTR, "--as", "lead"]) == 0

    err = capsys.readouterr().err
    assert f"{A} was {how} and stays as it ended" in err
    after = logged(round_dir)
    assert after[:len(before)] == before
    assert [one["type"] for one in after[len(before):]] == ["ruling.recorded"]
    view = folded(round_dir)
    assert ending.how(view) == how and view.status != state.OPEN
    one = switches.find(view, "N1")
    assert (one.answer, one.pick, one.is_open) == ("on", "on", True)
    # Answered on, its step is the lead's now, not the operator's question.
    assert [row[0] for row in waiting_ids(capsys)] == ["N2"]


def test_an_answer_off_settles_a_keyless_switch_and_it_leaves_the_list(ended, capsys):
    round_dir, how = ended

    ruling.rule(A, item="N2=off", record=PTR, by="lead")

    view = folded(round_dir)
    assert switches.find(view, "N2").state == switches.RULED_OFF
    assert ending.how(view) == how
    assert [row[0] for row in waiting_ids(capsys)] == ["N1"]


def test_a_mark_in_an_ended_round_is_recorded_and_reopens_nothing(ended, capsys):
    round_dir, how = ended
    ruling.rule(A, item="N2=on", record=PTR, by="lead")
    before = logged(round_dir)

    assert main(["mark", A, "N2", "--done", "--record", DONE_PTR, "--as", "lead"]) == 0

    after = logged(round_dir)
    assert [one["type"] for one in after[len(before):]] == [switches.MARKED]
    view = folded(round_dir)
    assert switches.find(view, "N2").state == switches.DONE
    assert ending.how(view) == how


def test_the_connector_s_answer_is_recorded_in_an_ended_round(ended, capsys):
    round_dir, how = ended
    comms = Comms()
    _state, provider = connector.build(API, comms=comms, now=lambda: NOW,
                                       secrets=lambda: plain, sessions=lambda: cut)

    result = call(provider, connector.ANSWER_TOOL, {"answers": [
        {"item": f"{A} N1", "kind": "off", "said": "keep it off"}]})[0]

    [receipt] = result.structured["receipts"]
    assert receipt["state"] == "recorded"
    event = logged(round_dir)[-1]
    assert (event["type"], event["rules"]) == ("ruling.recorded", "N1=off")
    assert ending.how(folded(round_dir)) == how
    assert switches.find(folded(round_dir), "N1").answer == "off"
    assert "keep it off" in comms.to("a-lead")[0]


def test_open_questions_lists_the_landed_switch_of_an_ended_round(ended):
    found = api.operator_items()
    _state, provider = connector.build(API, items=lambda: found, now=lambda: NOW,
                                       secrets=lambda: plain, sessions=lambda: cut,
                                       notes=lambda: None)

    result = call(provider, connector.TOOL)[0]

    assert [(one["id"], one["pick"]) for one in result.structured["items"]] == [
        ("N1", "on"), ("N2", None)]
    assert "  the lead's pick: on" in result.text


def test_a_switch_whose_stage_never_landed_takes_no_answer_or_mark(ended):
    round_dir, how = ended
    before = logged(round_dir)

    with pytest.raises(Refused, match=f"was {how} and stays as it ended"):
        ruling.rule(A, item="N3=on", record=PTR, by="lead")
    with pytest.raises(Refused, match=f"was {how} and stays as it ended"):
        switches.mark(A, "N3", by="lead", record=DONE_PTR)
    assert logged(round_dir) == before


def test_an_ended_round_admits_no_other_switch_or_ruling_on_the_way(ended):
    round_dir, how = ended
    before = logged(round_dir)

    with pytest.raises(Refused, match=f"was {how}"):
        switches.record(A, what="another row", how="fill it", needs="lead", by="lead",
                        stage="B1", pick="on")
    with pytest.raises(Refused, match=f"was {how}"):
        switches.restate(A, "N1", by="lead", pick="off")
    with pytest.raises(Refused, match=f"was {how}"):
        ruling.rule(A, text="Something new.", said="the operator's words",
                    record=PTR, by="lead")
    assert logged(round_dir) == before


def test_a_switch_settled_already_takes_no_second_answer_there(ended):
    round_dir, _how = ended
    ruling.rule(A, item="N2=off", record=PTR, by="lead")
    before = logged(round_dir)

    with pytest.raises(Refused):
        ruling.rule(A, item="N2=on", record=PTR, by="lead")
    with pytest.raises(Refused):
        switches.mark(A, "N2", by="lead", record=DONE_PTR)
    assert logged(round_dir) == before


def test_a_switch_that_left_the_plan_stays_as_it_was(tmp_path, add_project):
    add_project("proj-a", notes_root=tmp_path / "notes")
    opening.open_round(A, description="a round", by="planner", flow="fix", at=T1)
    round_dir = tmp_path / "notes" / "rounds" / "a-round"
    for stage in ("B1", "B2"):
        log.append(path_of(round_dir), "stage.declared",
                   {"id": stage, "repo": "proj-a", "branch": f"b-{stage.lower()}",
                    "after": []}, by="planner")
    switches.record(A, what="a later row", how="fill it", needs="lead", by="lead",
                    stage="B2", pick="on")
    land(round_dir, "B1")
    ruling.rule(A, item="unstage:B2", record=PTR, by="lead")
    end(round_dir, "dropped")
    before = logged(round_dir)

    with pytest.raises(Refused):
        ruling.rule(A, item="N1=on", record=PTR, by="lead")
    assert switches.find(folded(round_dir), "N1").state == switches.LEFT
    assert logged(round_dir) == before
    assert listing.waiting(refresh=True, read_git=False).data()["switches"] == []
