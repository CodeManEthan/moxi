"""Switches wherever the operator looks: the one list of the operator's switch items
(waiting on an on or off, or a due step only the operator does), its rows in the index,
the read API, `moxi rounds list --waiting`, the connector's section and its
`open_questions`, and the board's group, finish and close cells."""

from __future__ import annotations

import json
import sqlite3
import sys

import pytest
from moxi import modules, proc
from test_switch_landing import core
from test_switch_shown import finished, folded, marked, recorded, ruled, verdict

from moxi_rounds import (api, board, connector, index, landed, listing, log, next_step,
                         opening, paths, ruling, showing, switches)
from moxi_rounds.cli import main
from connector_kit import call

API = modules.load("connector", interface=2).api
A = "proj-a/a-round"
B = "proj-a/b-round"
PTR = "https://example.test/turned-on"
NOW = "2026-12-09T10:00:00Z"
T1, T2 = "2026-12-08T10:00:00Z", "2026-12-08T11:00:00Z"
TIMER = "rounds:notices.timer"


@pytest.fixture(autouse=True)
def no_core(monkeypatch):
    """No test here reads the real core: every key reads as undeclared and switches no
    timer, unless a test gives a core of its own."""
    monkeypatch.setattr(switches, "CORE", core())


def asks_of(view, given_core=None) -> dict[str, str | None]:
    """Each open switch of `view` as the index keeps it, with what it asks of the
    operator."""
    return {key: listing.switch_asks(body, given_core)
            for key, body in index.ITEMS[index.SWITCH](view)}


# -- the list ----------------------------------------------------------------------------

def test_the_list_holds_what_waits_on_the_operator_and_nothing_the_lead_owes():
    view = folded(
        # Not due, no answer: the operator's on or off.
        recorded("N1", key="rounds:a.b", stage="B2"),
        # Due, only the operator can do it: the operator's step.
        recorded("N2", what="install the unit", how="moxi install rounds",
                 needs="operator", stage="B1"),
        # Due, the lead's with an `on`.
        recorded("N3", key="rounds:c.d", stage="B1"), ruled("C1", "N3=on"),
        # Turned on, then ruled off: the lead's turn-off step.
        recorded("N4", what="a row", stage="B1"), marked("N4"), ruled("C2", "N4=off"),
        # Closed: done, ruled off, not a switch, left.
        recorded("N5", what="a unit", stage="B1"), marked("N5"),
        recorded("N6", what="a table row", stage="B1"), ruled("C3", "N6=off"),
        verdict("B1", {"id": "N7", "key": "rounds:e.f", "needs": "none",
                       "what": "0 means no limit"}),
        {"type": "stage.declared", "id": "B3", "repo": "proj-a", "branch": "b3",
         "after": []},
        recorded("N8", what="a later row", stage="B3"),
        {"type": "ruling.recorded", "id": "C4", "record": PTR, "kind": "process",
         "rules": "unstage:B3"},
        finished("B1"))

    found = asks_of(view)

    assert {key: asks for key, asks in found.items() if asks} == {
        "N1": listing.ASKS_ANSWER, "N2": listing.ASKS_STEP}
    # Only open switches are in the index; the lead's steps are not the operator's.
    assert set(found) == {"N1", "N2", "N3", "N4"}


def test_a_due_step_the_operator_answered_on_is_listed_once_as_the_operator_s_step():
    view = folded(recorded("N1", what="install it", needs="operator", stage="B1"),
                  finished("B1"))
    assert asks_of(view) == {"N1": listing.ASKS_STEP}

    view = folded(recorded("N1", what="install it", needs="operator", stage="B1"),
                  ruled("C1", "N1=on"), finished("B1"))
    assert asks_of(view) == {"N1": listing.ASKS_STEP}


def test_a_lead_key_the_core_fences_is_the_operator_s_step_once_due():
    fenced = core(timers=("notice",))
    answered = folded(recorded("N1", key=TIMER, stage="B1"), ruled("C1", "N1=on"),
                      finished("B1"))
    assert asks_of(answered, fenced) == {"N1": listing.ASKS_STEP}
    assert asks_of(answered, core()) == {"N1": None}
    # With no answer it waits on the operator's on or off, fenced or not.
    unanswered = folded(recorded("N1", key=TIMER, stage="B1"), finished("B1"))
    assert asks_of(unanswered, fenced) == {"N1": listing.ASKS_STEP}
    assert asks_of(unanswered, core()) == {"N1": listing.ASKS_ANSWER}


def test_the_list_reads_unanswered_keys_and_asks_the_fence_only_for_a_due_lead_turn_on(
        monkeypatch):
    keys = []
    timers_asked = []

    def read(module, name):
        keys.append(f"{module}:{name}")
        return switches.Reading(declared=False)

    def timers(module, name):
        timers_asked.append(f"{module}:{name}")
        return []

    monkeypatch.setattr(switches, "CORE", switches.Core(read=read, timers=timers))
    view = folded(recorded("N1", key="rounds:a.b", stage="B2"),
                  recorded("N2", key="rounds:c.d", stage="B1"),
                  recorded("N3", key="rounds:g.h", needs="operator", stage="B1"),
                  finished("B1"))

    assert asks_of(view) == {"N1": listing.ASKS_ANSWER, "N2": listing.ASKS_ANSWER,
                             "N3": listing.ASKS_STEP}
    assert keys == ["rounds:a.b", "rounds:c.d", "rounds:g.h"]
    assert timers_asked == ["rounds:c.d"]


# -- through the write path --------------------------------------------------------------

@pytest.fixture
def rounds(tmp_path, add_project, capsys):
    """`proj-a` with the rounds `a-round` (stages B1 and B2) and `b-round`. Returns
    `a-round`'s folder."""
    add_project("proj-a", notes_root=tmp_path / "notes")
    for name in (A, B):
        opening.open_round(name, description="a round", by="planner", flow="fix", at=T1)
    round_dir = tmp_path / "notes" / "rounds" / "a-round"
    for stage in ("B1", "B2"):
        log.append(log.round_log(round_dir), "stage.declared",
                   {"id": stage, "repo": "proj-a", "branch": f"b-{stage.lower()}",
                    "after": []}, by="planner")
    capsys.readouterr()
    return round_dir


def stored_switches() -> list[tuple[str, dict]]:
    """The switch rows the index holds, as the last write left them."""
    conn = sqlite3.connect(paths.index_file())
    try:
        found = conn.execute("SELECT id, body FROM items WHERE kind = ? "
                             "ORDER BY slug, position", (index.SWITCH,)).fetchall()
    finally:
        conn.close()
    return [(key, json.loads(body)) for key, body in found]


def record(what="a row", how="fill it", **more):
    return switches.record(A, what=what, how=how, by="lead",
                           needs=more.pop("needs", "lead"), core=core(), **more)


def test_a_listing_reads_each_module_once_however_many_keys_it_holds(rounds, monkeypatch):
    for key in ("rounds:a.one", "rounds:a.two", "rounds:a.three",
                "sessions:b.one", "sessions:b.two"):
        record(key=key, what=None)
    shows = []

    def show(module):
        shows.append(module)
        return "[]"

    monkeypatch.setattr(switches, "_show_module", show)
    monkeypatch.setattr(switches, "CORE", switches.Core(
        read=switches.read_key, timers=lambda module, name: []))

    found = api.operator_items()["switches"]

    assert {one["id"] for one in found} == {"N1", "N2", "N3", "N4", "N5"}
    assert shows.count("rounds") == 1
    assert shows.count("sessions") == 1
    assert len(shows) == 2


def test_a_module_s_settings_are_read_by_a_helper_started_with_p(monkeypatch):
    ran = []

    def run(argv, **_how):
        ran.append(argv)
        return type("Ran", (), {"stdout": b"[]"})()

    monkeypatch.setattr(proc, "run", run)
    assert switches._show_module("rounds") == "[]"
    assert ran == [[sys.executable, "-P", "-m", "moxi", "config", "rounds", "show",
                    "--json"]]


def test_a_failed_settings_read_names_the_command_it_ran(monkeypatch):
    def run(argv, **_how):
        raise OSError("made up")

    monkeypatch.setattr(proc, "run", run)
    said = json.loads(switches._show_module("rounds"))
    assert said == {"error": "moxi config rounds show --json: made up"}


def test_recording_answering_and_marking_each_update_the_switch_row(rounds):
    record(stage="B1")
    [(key, body)] = stored_switches()
    assert key == "N1"
    assert {name: body[name] for name in ("what", "how", "needs", "stage", "answer",
                                          "step", "due")} == {
        "what": "a row", "how": "fill it", "needs": "lead", "stage": "B1",
        "answer": None, "step": "on", "due": False}
    assert [one["id"] for one in api.waiting()["switches"]] == ["N1"]

    ruling.rule(A, item="N1=on", record=PTR, by="lead")
    [(key, body)] = stored_switches()
    assert body["answer"] == "on"
    # Answered `on`, a lead's switch is the lead's: no longer the operator's.
    assert api.waiting()["switches"] == []

    switches.mark(A, "N1", by="lead", record=PTR, core=core())
    assert stored_switches() == []


def test_a_key_the_core_reads_answered_is_not_in_the_operator_s_lists(
        rounds, monkeypatch):
    record(key="rounds:a.b", what=None, stage="B2")
    answered_off = switches.Reading(
        declared=True, value=False, default=False,
        install={"question": "Turn it on?", "answered": True})
    monkeypatch.setattr(switches, "CORE", core(answered_off))

    assert api.waiting()["switches"] == []
    assert api.operator_items()["switches"] == []


def test_a_row_made_before_switches_were_kept_is_made_again(rounds):
    record(stage="B1")
    conn = sqlite3.connect(paths.index_file())
    with conn:
        conn.execute("DELETE FROM items WHERE kind = ?", (index.SWITCH,))
        conn.execute("UPDATE logs SET derived = ?", (index.DERIVED - 1,))
    conn.close()

    found = index.read("proj-a", rounds.parent, "a-round")

    assert [one.id for one in found.of(index.SWITCH)] == ["N1"]
    index.refresh("proj-a", rounds.parent, "a-round")
    assert [key for key, _body in stored_switches()] == ["N1"]


def test_the_api_carries_the_operator_s_switches_with_their_fields(rounds):
    record(stage="B2", at=T1)
    log.append(log.round_log(rounds), "finish.done", {"stage": "B1", "tip": "0" * 40},
               by="planner")
    record(what="install the unit", how="moxi install rounds", needs="operator",
           stage="B1", at=T2)
    record(what="a third row", stage="B1", at=T2)
    ruling.rule(A, item="N3=on", record=PTR, by="lead")

    waits = api.waiting()["switches"]
    items = api.operator_items()["switches"]

    assert [(one["round"], one["id"], one["asks"], one["due"]) for one in waits] == [
        (A, "N1", "answer", False), (A, "N2", "step", True)]
    assert waits[1]["once_done"] == switches.mark_line(A, "N2")
    assert waits[0]["once_done"] == switches.rule_line(A, "N1")
    assert items[1] == {
        "project": "proj-a", "round": A, "id": "N2",
        "text": "install the unit: moxi install rounds", "at": T2,
        "key": None, "what": "install the unit", "how": "moxi install rounds",
        "needs": "operator", "stage": "B1", "answer": None, "pick": None, "step": "on",
        "due": True, "by": "lead", "asks": "step",
        "once_done": switches.mark_line(A, "N2")}
    counted = listing.summary(listing.waiting(refresh=False, read_git=False, now=NOW))
    assert dict(counted.counts)["switches"] == 2
    assert dict(counted.projects) == {"proj-a": 2}
    assert listing.summary_as_text(counted) == "Waiting on you: 2 switches (proj-a 2).\n"


def test_list_waiting_shows_switches_under_the_operator_s_section(rounds, capsys):
    record(key="rounds:a.b", what=None, how="moxi config set rounds a.b true",
           stage="B2", at=T1)

    assert main(["list", "--waiting"]) == 0
    out = capsys.readouterr().out

    yours, agents = out.split(f"{listing.AGENTS}:")
    assert "switches: your on or off, and steps only you can do:" in yours
    assert f"  {A} N1: rounds:a.b" in yours
    assert "    how: moxi config set rounds a.b true" in yours
    assert f"    answer: {switches.rule_line(A, 'N1')}" in yours
    assert "N1" not in agents
    assert main(["list", "--waiting", "--json"]) == 0
    assert [one["id"] for one in json.loads(capsys.readouterr().out)["switches"]] == [
        "N1"]


# -- the connector -----------------------------------------------------------------------

def plain(text: str, *, between=None) -> str:
    return text if between is None else between(text)


def cut(text: str, env=None) -> str:
    return text


def switch_item(holder=A, key="N1", *, asks="answer", at=T1, text="rounds:a.b: set it"):
    return {"project": holder.partition("/")[0], "round": holder, "id": key,
            "text": text, "at": at, "key": "rounds:a.b", "what": None, "how": "set it",
            "needs": "lead", "stage": "B1", "answer": None, "step": "on",
            "due": asks == "step", "by": "lead", "asks": asks, "once_done": "x"}


def question(holder=A, key="Q1", at=T1):
    return {"project": holder.partition("/")[0], "round": holder, "id": key,
            "text": "Which base?", "at": at, "blocks": "none", "options": [],
            "by": "scout", "from": "comms:11", "put": [], "see": [],
            "since": {"count": 0, "newest": []}, "replied": None}


def found(open_=(), switched=(), *, decisions=(), unreadable=0):
    return {"open": list(open_), "decisions": list(decisions), "jobs": [],
            "answered": [], "owed": 0, "waits": 0, "unreadable": unreadable,
            "switches": list(switched)}


def test_the_section_counts_switches_and_lists_them_within_its_lines():
    many = [switch_item(key=f"N{n}", at=f"2026-12-08T1{n}:00:00Z") for n in range(1, 9)]

    lines, unscanned = connector.section_lines(
        found([question()], many, unreadable=1), NOW, plain)

    assert unscanned == 0 and len(lines) <= connector.SECTION_MAX_LINES
    assert lines[0] == "1 question, no decisions and 8 switches wait on you."
    assert any(line.startswith("a-round N8, ") for line in lines)
    nothing, _ = connector.section_lines(found(), NOW, plain)
    assert nothing == ["No questions or decisions wait on you in rounds."]


def built(items):
    return connector.build(API, items=lambda: items, now=lambda: NOW,
                           secrets=lambda: plain, sessions=lambda: cut,
                           notes=lambda: None)


def answer(items, args=None):
    _state, provider = built(items)
    return call(provider, connector.TOOL, args)[0]


def test_open_questions_lists_switches_with_their_count_and_filters():
    items = found([question()], [switch_item(), switch_item(B, "N1", asks="step"),
                                 switch_item("proj-b/c-round", "N4")])

    result = answer(items)

    listed = [(one["kind"], one["holder"], one["id"]) for one in result.structured["items"]]
    assert listed == [("question", A, "Q1"), ("switch", A, "N1"), ("switch", B, "N1"),
                      ("switch", "proj-b/c-round", "N4")]
    assert result.structured["counts"] == {"questions": 1, "decisions": 0, "jobs": 0,
                                           "switches": 3}
    assert result.structured["items"][1]["asks"] == "answer"
    assert result.structured["items"][1]["text"] == "rounds:a.b: set it"
    assert "your answer: on or off" in result.text
    assert "1 question, 3 switches" in result.text
    by_project = answer(items, {"project": "proj-b"}).structured
    assert by_project["counts"]["switches"] == 1
    by_round = answer(items, {"round": B}).structured
    assert [(one["kind"], one["id"]) for one in by_round["items"]] == [("switch", "N1")]
    assert "yours to do" in answer(items, {"round": B}).text


def test_the_tools_name_switches_and_take_on_and_off():
    kinds = connector.ANSWER_INPUT["properties"]["answers"]["items"]["properties"]["kind"]
    assert {"on", "off"} <= set(kinds["enum"])
    assert "on and off for a switch" in connector.ANSWER_DESCRIPTION
    assert "switches" in connector.DESCRIPTION
    assert "switch" in connector._ITEM["properties"]["kind"]["enum"]
    assert "switches" in connector.TOOL_OUTPUT["properties"]["counts"]["required"]


# -- the board ---------------------------------------------------------------------------

def test_items_of_takes_the_round_s_switches_and_makes_it_the_operator_s():
    waiting = {"switches": [{"round": A, "id": "N1"}, {"round": B, "id": "N2"}]}

    items = board.items_of(waiting, A)

    assert (items.switches, items.count) == (("N1",), 1)
    assert board.answer_line(board.SWITCH, A, {"id": "N1", "asks": "answer"}) == \
        switches.rule_line(A, "N1")
    assert board.answer_line(board.SWITCH, A, {"id": "N1", "asks": "step"}) == \
        switches.mark_line(A, "N1")


def finished_part(round_dir, *more: dict) -> board.Part:
    """`a-round` with B1 commissioned, passed and finished, then `more` appended."""
    append = log.append
    path = log.round_log(round_dir)
    append(path, "build.commissioned", {
        "stage": "B1", "repo": "proj-a", "branch": "b-b1", "base": "0" * 40,
        "target": "main", "builder": "builder-1", "build": "0123456789abcdef"},
        by="lead")
    append(path, "verdict.recorded", {
        "kind": "build", "verdict": "publishable", "stage": "B1", "head": "1" * 40,
        "by": "checker", "model": "m", "report": "report.md", "findings": [],
        "decisions": []}, by="lead")
    append(path, "finish.done", {"stage": "B1", "tip": "1" * 40}, by="lead")
    for one in more:
        append(path, one["type"], {key: value for key, value in one.items()
                                   if key != "type"}, by="lead")
    return board.part(showing.show(A, refresh=False), {})


def test_a_finished_stage_with_an_open_switch_reads_still_off_until_the_mark(rounds):
    open_switch = recorded("N1", what="a row", stage="B1")

    made = finished_part(rounds, open_switch)
    finish = board.cells(made, board.Items())[("finish", "B1")]
    assert (finish["state"], finish["word"]) == ("done", "still off")
    facts = board.record(made, "finish", "B1", board.Items())["facts"]
    assert {"key": "still off", "value": "N1"} in facts

    log.append(log.round_log(rounds), switches.MARKED,
               {"id": "N1", "state": "done", "turn": "on", "record": PTR}, by="lead")
    made = board.part(showing.show(A, refresh=False), {})
    finish = board.cells(made, board.Items())[("finish", "B1")]
    assert (finish["state"], finish["word"]) == ("done", "landed")


def test_the_close_is_the_operator_s_with_switches_else_owed_for_a_lead_step(rounds):
    made = finished_part(rounds, recorded("N1", what="a row", stage="B1"),
                         recorded("N2", what="a unit", stage="B1"))
    items = board.Items(switches=("N1", "N2"))

    close = board.close_cell(made, items)
    assert (close["state"], close["count"], close["by"]) == ("yours", 2, "operator")
    assert board.group(made, board.cells(made, items), items) == "yours"
    assert "2N" in [one["code"] for one in board.phrase(made, board.cells(made, items),
                                                        items)]
    # Answered on, both are the lead's to turn on: the close is owed by the lead.
    for ruling_id, switch_id in (("C1", "N1"), ("C2", "N2")):
        fields = ruled(ruling_id, f"{switch_id}=on")
        del fields["type"]
        log.append(log.round_log(rounds), "ruling.recorded", fields, by="lead")
    made = board.part(showing.show(A, refresh=False), {})
    lead = board.close_cell(made, board.Items())
    assert (lead["state"], lead["word"], lead["by"]) == ("owed", "switch", "lead")


@pytest.mark.parametrize(("case", "needs", "timers", "by"), [
    ("lead", "lead", (), "lead"),
    ("needs-operator", "operator", (), "operator"),
    ("fenced", "lead", ("notice",), "operator"),
    ("fenced-needs-operator", "operator", ("notice",), "operator"),
])
def test_a_key_the_core_reads_answered_off_is_a_mark_on_every_surface(
        rounds, monkeypatch, case, needs, timers, by):
    record(key="rounds:a.b", what=None, how="set it", needs=needs, stage="B1")
    made = finished_part(rounds)
    view = made.state
    answered_off = switches.Reading(
        declared=True, value=False, default=False,
        install={"question": "Turn it on?", "answered": True})
    given = core(answered_off, timers=timers)
    monkeypatch.setattr(switches, "CORE", given)

    owed = switches.obligation(switches.find(view, "N1"), given)
    assert (owed.by, owed.what) == (by, switches.MARK_OWED), case
    off = landed.off_of(view, "B1", core=given)
    expected_marks = ("N1 rounds:a.b",)
    assert off.your_marks == (expected_marks if by == "operator" else ()), case
    assert off.lead_marks == (expected_marks if by == "lead" else ()), case
    assert not (off.yours or off.leads or off.answer or off.ruled_off), case
    switch_groups = [group for group in next_step._groups(made.found, {}, {})
                     if group["step"] == "switch N1"]
    # next names the lead's marks; the operator's are on the Landed line and the lists.
    assert len(switch_groups) == (1 if by == "lead" else 0), case
    for group in switch_groups:
        assert group["by"] == by and group["then"] == [switches.mark_line(A, "N1")]
        assert group["switch"] == {
            "id": "N1", "line": "rounds:a.b", "mark": "off"}, case
        lines = next_step._group_lines({board.ROUND_PART: A, "flow": "full"}, group)
        assert any("answered off; mark it" in line for line in lines), case
        assert not any(line.startswith("how:") or "turns it on" in line
                       for line in lines), case
    waiting = api.waiting()
    if by == "operator":
        assert [(one["id"], one["asks"], one["answer"], one["how"], one["step"])
                for one in waiting["switches"]] == [("N1", "mark", "off", None, None)], case
        assert api.operator_items()["switches"][0]["text"] == "rounds:a.b", case
    else:
        assert waiting["switches"] == [] and api.operator_items()["switches"] == [], case
    items = board.items_of(waiting, A)
    assert board.switch_steps_owed(view, items) == (() if by == "operator" else ("N1",)), case
    close = board.close_cell(made, items)
    expected_state = "yours" if by == "operator" else "owed"
    assert (close["state"], close["word"], close["by"]) == \
        (expected_state, "mark", by), case


@pytest.mark.parametrize(
    ("case", "key", "needs", "answer_on_record", "turned", "core_answered",
     "by", "what"), [
        ("lead-key-core-off", "rounds:a.b", "lead", None, None, "off", "lead",
         switches.MARK_OWED),
        ("operator-key-core-off", "rounds:a.b", "operator", None, None, "off",
         "operator", switches.MARK_OWED),
        ("operator-key-ruled-off-core-off", "rounds:a.b", "operator", "off", None,
         "off", "operator", switches.MARK_OWED),
        ("operator-keyless-turned-on-ruled-off", None, "operator", "off", "on",
         None, "operator", switches.STEP_OWED),
    ])
def test_switch_state_is_rendered_consistently_on_every_surface(
        rounds, monkeypatch, case, key, needs, answer_on_record, turned,
        core_answered, by, what):
    record(key=key, what="a thing" if key is None else None, how="set it",
           needs=needs, stage="B1")
    if turned is not None:
        switches.mark(A, "N1", by="lead", record=PTR, core=core())
    if answer_on_record is not None:
        ruling.rule(A, item=f"N1={answer_on_record}", record=PTR, by="lead")
    made = finished_part(rounds)
    reading = switches.Reading(
        declared=key is not None, value=False, default=False,
        install=(None if core_answered is None else
                 {"question": "Turn it on?", "answered": True}))
    given = core(reading)
    monkeypatch.setattr(switches, "CORE", given)
    one = switches.find(made.state, "N1")

    owed = switches.obligation(one, given)
    assert (owed.by, owed.what) == (by, what), case

    off = landed.off_of(made.state, "B1", core=given)
    if what == switches.MARK_OWED:
        expected = (f"N1 {one.line()}",)
        assert off.your_marks == (expected if by == "operator" else ()), case
        assert off.lead_marks == (expected if by == "lead" else ()), case
        assert not (off.yours or off.leads or off.answer), case
    else:
        assert off.yours == ("N1 turn off a thing",), case
        assert not (off.your_marks or off.lead_marks or off.leads or off.answer), case

    groups = [group for group in next_step._groups(made.found, {}, {})
              if group["step"] == "switch N1"]
    if by == "lead":
        assert len(groups) == 1 and groups[0]["by"] == by, case
        lines = next_step._group_lines({board.ROUND_PART: A, "flow": "full"}, groups[0])
        if what == switches.MARK_OWED:
            assert any("answered off; mark it" in line for line in lines), case
            assert not any(line.startswith("how:") or "turns it on" in line
                           for line in lines), case
    else:
        assert groups == [], case

    waiting = api.waiting()
    rows = waiting["switches"]
    if by == "operator":
        assert len(rows) == 1, case
        expected_asks = (listing.ASKS_MARK if what == switches.MARK_OWED
                         else listing.ASKS_STEP)
        assert rows[0]["asks"] == expected_asks, case
        if what == switches.MARK_OWED:
            assert (rows[0]["answer"], rows[0]["how"], rows[0]["step"]) == \
                ("off", None, None), case
        else:
            assert (rows[0]["answer"], rows[0]["how"], rows[0]["step"]) == \
                ("off", None, "off"), case
        rendered = answer(api.operator_items()).text
        expected_line = ("yours to mark off" if what == switches.MARK_OWED
                         else "yours to do; mark it once done")
        assert expected_line in rendered and "once it is on" not in rendered, case
    else:
        assert rows == [], case

    items = board.items_of(waiting, A)
    close = board.close_cell(made, items)
    expected_state = "yours" if by == "operator" else "owed"
    expected_word = "mark" if what == switches.MARK_OWED else None
    assert (close["state"], close["word"], close["by"]) == \
        (expected_state, expected_word, by), case
