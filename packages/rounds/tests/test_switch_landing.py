"""Switches where a stage lands: what the Landed line says of them (`Landed, still off`
and its groups), the Still off line of a switch recorded after its stage landed, the On
line when a mark closes a landed stage's last open step, and a switch cause of a stall
clock as the operator's or not."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from test_finish import ROUND, configure, ready, repo  # noqa: F401 -- fixtures
from test_landed import FakeComms

from moxi_rounds import finishing, landed, notices, state, switches, telling
from moxi_rounds.switches import Reading, Switch

PTR = "https://example.test/turned-on"


def core(reading: Reading | None = None, timers=()) -> switches.Core:
    """A core that reads every key as `reading` (undeclared when None) and says it
    switches `timers`."""
    return switches.Core(read=lambda module, name: reading or Reading(declared=False),
                         timers=lambda module, name: list(timers))


def switch(switch_id: str, **more) -> Switch:
    given = {"key": None, "what": None, "how": "do it", "needs": "lead", "stage": "B1",
             "by": "lead", "at": None, "raised": 1, **more}
    return Switch(id=switch_id, **given)


@pytest.fixture
def comms(monkeypatch):
    found = FakeComms()
    monkeypatch.setattr(telling, "comms_api", lambda: found)
    return found


# -- the groups --------------------------------------------------------------------------

def test_each_open_switch_is_named_in_the_group_of_who_owes_it():
    listed = (
        switch("N1", key="rounds:a.b"),
        switch("N2", key="rounds:c.d", answer="on", answered_by="R1"),
        switch("N3", what="install the notice timer", how="moxi install rounds",
               needs="operator"),
        switch("N4", key="rounds:e.f", answer="off", answered_by="R2", install=False),
        switch("N5", key="rounds:g.h", what="0 means no limit", needs="none"),
        switch("N6", what="a row", turned="on"),
        switch("N7", key="rounds:i.j", answer="off", answered_by="R3", turned="on"),
    )

    off = landed.off_from(listed, core=core())

    assert off == landed.Off(
        yours=("N3 install the notice timer: moxi install rounds",),
        leads=("N2 rounds:c.d", "N7 turn off rounds:i.j"),
        answer=("N1 rounds:a.b",), ruled_off=("N4",),
        not_switches=("N5 rounds:g.h (0 means no limit)",))
    assert off.is_open
    assert off.said() == (
        "Yours: N3 install the notice timer: moxi install rounds. "
        "Lead's: N2 rounds:c.d; N7 turn off rounds:i.j. "
        "Your answer, on or off: N1 rounds:a.b. Off by your ruling: N4. "
        "Not switches: N5 rounds:g.h (0 means no limit).")


def test_a_key_the_core_keeps_for_the_operator_is_theirs_whatever_the_answer():
    fenced = core(timers=["notice"])
    one = switch("N1", key="rounds:notices.timer", answer="on", answered_by="R1")

    assert switches.owed_by(one, fenced) == switches.OPERATOR
    assert landed.off_from((one,), core=fenced).yours == ("N1 rounds:notices.timer: do it",)


def test_a_key_the_core_reads_answered_is_the_leads_to_mark():
    answered = Reading(declared=True, value=True, default=False,
                       install={"question": "?", "answered": True})

    assert switches.owed_by(switch("N1", key="rounds:a.b"), core(answered)) == \
        switches.LEAD


def test_a_key_the_core_reads_answered_off_is_owed_as_owner_says():
    answered_off = Reading(declared=True, value=False, default=False,
                           install={"question": "?", "answered": True})
    one = switch("N1", key="rounds:a.b")

    owed = switches.owed_by(one, core(answered_off))
    off = landed.off_from((one,), core=core(answered_off))

    assert owed == switches.owner(one, fenced=False, reading=answered_off)
    assert owed == switches.LEAD
    assert off.lead_marks == ("N1 rounds:a.b",)
    assert off.yours == () and off.leads == () and off.answer == ()


def test_the_landed_line_says_still_off_only_while_a_step_is_open():
    still = landed.Off(answer=("N1 rounds:a.b",))
    settled = landed.Off(ruled_off=("N2",))

    assert landed.text(ROUND, "B1", target="main", commit="a" * 40, off=still) == (
        f"Landed, still off: {ROUND} B1 is on main ({'a' * 12}). "
        "Your answer, on or off: N1 rounds:a.b.")
    assert landed.text(ROUND, "B1", target="main", commit="a" * 40, off=settled) == (
        f"Landed: {ROUND} B1 is on main ({'a' * 12}). Off by your ruling: N2.")
    assert landed.text(ROUND, "B1", target="main", commit="a" * 40,
                       off=landed.Off()) == f"Landed: {ROUND} B1 is on main ({'a' * 12})."


# -- through the finish ------------------------------------------------------------------

def test_a_finish_with_an_open_switch_sends_landed_still_off(ready, configure, comms):
    configure('landed_to = ["claude-app"]')
    switches.record(ROUND, key="rounds:a.b", how="moxi config set rounds a.b true",
                    needs="lead", stage="B1", by="lead", core=core())

    done = finishing.finish(ROUND, "B1", by="coder")

    (line,) = comms.to("claude-app")
    assert line.startswith(f"Landed, still off: {ROUND} B1 is on main (")
    assert line.endswith("Your answer, on or off: N1 rounds:a.b.")
    assert done.landed == ("claude-app",)


def test_a_switch_recorded_after_its_stage_landed_sends_still_off_once(
        ready, configure, comms):
    configure('landed_to = ["claude-app", "fleet-a"]')
    # An open switch holds the round's close, so the round takes another after landing.
    switches.record(ROUND, what="a row", how="fill it", needs="lead", stage="B1",
                    by="lead", core=core())
    finishing.finish(ROUND, "B1", by="coder")
    before = len(comms.calls)

    made = switches.record(ROUND, what="ci.retest in the proj-a row", how="set it",
                           needs="operator", stage="B1", by="lead", core=core())
    switches.restate(ROUND, made.switch.id, stage="B1", by="lead", core=core())

    sent = comms.calls[before:]
    line = f"Still off: {ROUND} B1. Yours: N2 ci.retest in the proj-a row: set it."
    assert [call["text"] for call in sent] == [line, line]
    assert {call["key"] for call in sent} == {("landed", "still off", ROUND, "N2", "B1")}
    assert comms.to("claude-app")[1:] == [line] and comms.to("fleet-a")[1:] == [line]


def test_a_switch_given_a_landed_stage_later_sends_still_off(ready, configure, comms):
    configure('landed_to = ["claude-app"]')
    made = switches.record(ROUND, what="a row", how="fill it", needs="lead",
                           by="lead", core=core())
    finishing.finish(ROUND, "B1", by="coder")
    # The landing that left no stage unfinished named the switch with no stage.
    assert comms.to("claude-app")[0].endswith("Your answer, on or off: N1 a row.")

    switches.restate(ROUND, made.switch.id, stage="B1", by="lead", core=core())

    assert comms.to("claude-app")[1] == (
        f"Still off: {ROUND} B1. Your answer, on or off: N1 a row.")


def test_the_mark_that_closes_the_last_open_step_sends_the_on_line(
        ready, configure, comms):
    configure('landed_to = ["claude-app"]')
    for what in ("a row", "a unit"):
        switches.record(ROUND, what=what, how="do it", needs="lead", stage="B1",
                        by="lead", core=core())
    finishing.finish(ROUND, "B1", by="coder")

    switches.mark(ROUND, "N1", by="lead", record=PTR, core=core())
    assert not any(text.startswith("On: ") for text in comms.to("claude-app"))
    # The mark of the last open switch closes the round too.
    switches.mark(ROUND, "N2", by="lead", record=PTR, core=core())

    assert [text for text in comms.to("claude-app") if text.startswith("On: ")] == [
        f"On: {ROUND} B1, N1 N2 done."]


def test_a_mark_before_landing_sends_no_on_line(ready, configure, comms):
    configure('landed_to = ["claude-app"]')
    switches.record(ROUND, what="a row", how="do it", needs="lead", stage="B1",
                    by="lead", core=core())

    switches.mark(ROUND, "N1", by="lead", record=PTR, core=core())

    assert comms.calls == []


def test_with_landed_to_empty_no_switch_line_loads_comms(ready, monkeypatch):
    def refuse():
        raise AssertionError("comms is loaded with nobody to tell")

    monkeypatch.setattr(telling, "comms_api", refuse)
    for what in ("a row", "a unit"):
        switches.record(ROUND, what=what, how="do it", needs="lead", stage="B1",
                        by="lead", core=core())
    finishing.finish(ROUND, "B1", by="coder")

    switches.restate(ROUND, "N1", stage="B1", by="lead", core=core())
    switches.mark(ROUND, "N1", by="lead", record=PTR, core=core())
    switches.mark(ROUND, "N2", by="lead", record=PTR, core=core())


# -- the stall clock ---------------------------------------------------------------------

def test_a_switch_cause_waits_on_the_operator_only_when_theirs_or_unanswered():
    folded = state.State()
    group = {"causes": [{"kind": "switch", "id": "N1"}]}
    cases = {
        "N1": (switch("N1", what="a row"), True),
        "N2": (switch("N2", what="a row", answer="on", answered_by="R1"), False),
        "N3": (switch("N3", what="a unit", needs="operator", answer="on",
                      answered_by="R1"), True),
    }
    for switch_id, (one, theirs) in cases.items():
        found = SimpleNamespace(find=lambda _state, _id, one=one: one)
        with pytest.MonkeyPatch.context() as patched:
            patched.setattr(notices.switches, "find", found.find)
            cause = {"causes": [{"kind": "switch", "id": switch_id}]}
            assert notices.operator_wait(cause, folded, core=core()) is theirs
    assert not notices.operator_wait(group, folded, core=core())
