"""One switch on every surface, for every switch kind, answer on record, mark, core
reading and due state: each surface renders it from `switches.obligation`, a step that
turns it off or an off the core reads never shows the turn-on how, and `next` reads
no key whose step the operator owes whatever it reads."""

from __future__ import annotations

import dataclasses
import itertools

import pytest
from test_switch_shown import NAME, finished, folded, marked, recorded, ruled, shown

from moxi_rounds import board, index, landed, listing, next_step, showing, switches
from moxi_rounds.cli import _switch_lines
from moxi_rounds.switches import Reading

KEY = "rounds:a.b"
TURN_ON = "set it"
ANSWER_OFF = "moxi config answer rounds a.b off"

#: The switch kinds: its key, who it needs, and the timers the core says it switches.
KINDS = {
    "keyless-lead": (None, "lead", ()),
    "keyless-operator": (None, "operator", ()),
    "key-lead": (KEY, "lead", ()),
    "key-operator": (KEY, "operator", ()),
    "key-fenced": (KEY, "lead", ("a-timer",)),
}
#: What the core reads of the key.
READINGS = {
    "undeclared": Reading(declared=False, problem="the installed module declares no a.b"),
    "unanswered": Reading(declared=True, value=False, default=False,
                          install={"question": "Turn it on?", "answered": False}),
    "answered-off": Reading(declared=True, value=False, default=False,
                            install={"question": "Turn it on?", "answered": True}),
    "answered-on": Reading(declared=True, value=True, default=False,
                           install={"question": "Turn it on?", "answered": True}),
}
CASES = [
    (kind, answer, turned, read, due)
    for kind, answer, turned, read, due in itertools.product(
        KINDS, (None, "on", "off"), (None, "on"), READINGS, (True, False))
    if KINDS[kind][0] is not None or read == "undeclared"
]


class CountingCore:
    """A core that reads every key as `reading`, says it switches `timers`, and counts
    the reads."""

    def __init__(self, reading: Reading, timers=()):
        self.reads = 0
        self.reading = reading
        self.core = switches.Core(read=self.read, timers=lambda module, name: list(timers))

    def read(self, module, name):
        self.reads += 1
        return self.reading


def view_of(kind, answer, turned, due):
    key, needs, _timers = KINDS[kind]
    made = [recorded("N1", **({"key": key} if key else {"what": "a thing"}),
                     how=TURN_ON, needs=needs, stage="B1" if due else "B2")]
    if turned is not None:
        made.append(marked("N1", record="https://example.test/turned-on"))
    if answer is not None:
        made.append(ruled("C1", f"N1={answer}"))
    made.append(finished("B1"))
    return folded(*made)


def no_turn_on(lines, case):
    """No line offers the turn-on how or a step that turns it on."""
    assert not any(TURN_ON in line or "turns it on" in line for line in lines), case


@pytest.mark.parametrize(("kind", "answer", "turned", "read", "due"), CASES,
                         ids=["-".join(str(part) for part in one) for one in CASES])
def test_every_surface_renders_a_switch_from_its_obligation(
        monkeypatch, kind, answer, turned, read, due):
    case = (kind, answer, turned, read, due)
    counting = CountingCore(READINGS[read], timers=KINDS[kind][2])
    given = counting.core
    monkeypatch.setattr(switches, "CORE", given)
    view = view_of(kind, answer, turned, due)
    one = switches.find(view, "N1")
    reading = switches.reading_of(one, given)
    owed = switches.obligation(one, given, due=due)
    core_off = one.is_open and reading is not None and reading.answered \
        and switches.answer_of(one, reading) == switches.OFF
    expected_how = None if owed is None else owed.how

    # The obligation's own how: none for a mark, the turn-on how only for a turn-on
    # step, and never it for a turn-off step or an off the core reads.
    if owed is not None and owed.what == switches.MARK_OWED:
        assert owed.how is None, case
    if one.step == switches.OFF or core_off:
        assert expected_how != TURN_ON, case
    if one.step == switches.OFF and read == "unanswered":
        assert switches.step_how(one, reading) == ANSWER_OFF, case

    # The Landed line names a landed stage's switch as its obligation says.
    if due:
        off = landed.off_from([one], core=given)
        groups = {field: getattr(off, field) for field, _words in landed.GROUPS}
        named = {field: items for field, items in groups.items() if items}
        if owed is None:
            assert not off.is_open, case
        elif owed.what == switches.MARK_OWED:
            field = "your_marks" if owed.by == switches.OPERATOR else "lead_marks"
            assert named == {field: (f"N1 {one.line()}",)}, case
        elif owed.what == switches.ANSWER_OWED:
            assert set(named) == {"answer"}, case
        elif owed.by == switches.OPERATOR:
            turn = "turn off " if one.step == switches.OFF else ""
            said = f"N1 {turn}{one.line()}"
            assert named == {"yours": (f"{said}: {expected_how}" if expected_how
                                       else said,)}, case
        else:
            assert set(named) == {"leads"}, case
        no_turn_on(off.said().split(". ") if core_off or one.step == switches.OFF
                   else [], case)

    # next names the lead's obligations only, and reads no key the operator owes
    # whatever it reads.
    counting.reads = 0
    named_next = next_step.switch_steps(view, core=given)
    if switches.operator_owned(one, given):
        assert counting.reads == 0, case
    lead_owes = due and owed is not None and owed.by == switches.LEAD
    assert [found.id for found, _owed in named_next] == (["N1"] if lead_owes else []), case
    if lead_owes:
        found, found_owed = named_next[0]
        assert found_owed == owed, case
        group = next_step.switch_group(NAME, found, found_owed)
        lines = next_step._group_lines({board.ROUND_PART: NAME, "flow": "full"}, group)
        how_lines = [line for line in lines if line.startswith("how:")]
        assert how_lines == ([f"how:   {expected_how}"] if expected_how else []), case
        assert any("answered off; mark it" in line for line in lines) == \
            (owed.what == switches.MARK_OWED), case
        if core_off or one.step == switches.OFF:
            no_turn_on(lines, case)

    # The lists hold the operator's obligation, with its how.
    bodies = dict(_index_bodies(view))
    row = None
    if "N1" in bodies:
        assert bodies["N1"]["due"] == due, case
        owes = listing.operator_owes(bodies["N1"], given)
        assert owes == (owed if owed is not None and owed.by == switches.OPERATOR
                        else None), case
        if owes is not None:
            asks = listing.switch_asks(bodies["N1"], given)
            switch_row = listing.SwitchRow(NAME, "N1", bodies["N1"], asks, owes.how)
            row = switch_row.data()
            assert row["how"] == expected_how, case
            # The waiting text prints the same how as the row's data.
            text = listing._switch_lines([switch_row], "2026-12-12T00:00:00+00:00")
            how_text = [line.strip() for line in text if line.strip().startswith("how:")]
            assert how_text == ([] if asks == listing.ASKS_MARK
                                else [f"how: {expected_how or 'not said'}"]), case
            assert row["asks"] == {switches.ANSWER_OWED: listing.ASKS_ANSWER,
                                   switches.MARK_OWED: listing.ASKS_MARK}.get(
                owed.what, listing.ASKS_STEP), case
            if owed.what == switches.MARK_OWED:
                assert (row["answer"], row["step"]) == ("off", None), case
    else:
        assert not one.is_open, case
    assert (row is not None) == (owed is not None and owed.by == switches.OPERATOR), case

    # The board's close: the operator's with a row, else the lead's due step.
    items = board.items_of({"switches": [row] if row is not None else []}, NAME)
    close = board.close_cell(board.part(shown(view), {}), items)
    if row is not None:
        assert (close["state"], close["by"]) == ("yours", "operator"), case
        assert (close["word"] == "mark") == (owed.what == switches.MARK_OWED), case
    elif lead_owes:
        assert (close["state"], close["by"], close["word"]) == (
            "owed", "lead", "mark" if owed.what == switches.MARK_OWED else "switch"), case
    else:
        assert close["state"] != "owed" or close["word"] not in ("mark", "switch"), case

    # show, reading the core as the verb does.
    listed = {data["id"]: data for data in showing._switches(
        dataclasses.replace(shown(view), reads_core=True))}
    data = listed["N1"]
    facts = showing.switch_facts(data)
    if one.is_open:
        assert (data["owed_by"], data["owes"]) == (
            (None, None) if owed is None else (owed.by, owed.what)), case
        how_facts = [line for line in facts if line.startswith("how:")]
        step_how = switches.step_how(one, reading)
        assert how_facts == ([f"how: {step_how}"] if step_how else []), case
        assert any(line.startswith("answer: none yet") for line in facts) == (
            switches.answer_of(one, reading) is None), case
        marks = any("answered off; mark it" in line for line in facts)
        assert marks == (due and owed is not None and owed.what == switches.MARK_OWED), case
        if core_off or one.step == switches.OFF:
            no_turn_on(facts, case)

    # The lines a verb prints after it writes the switch.
    written = switches.Written(name=NAME, switch=one, event=None, due=due and one.is_open)
    verb_lines = _switch_lines(written)
    if one.is_open:
        assert any("the operator's answer, on or off" in line for line in verb_lines) == (
            switches.answer_of(one, reading) is None), case
        assert any("answered off; mark it" in line for line in verb_lines) == (
            due and owed is not None and owed.what == switches.MARK_OWED), case
        if core_off or one.step == switches.OFF:
            no_turn_on(verb_lines, case)


def _index_bodies(view):
    return index.ITEMS[index.SWITCH](view)


def test_a_ruled_off_install_question_not_yet_recorded_shows_the_turn_off_how(
        monkeypatch):
    given = CountingCore(READINGS["unanswered"]).core
    monkeypatch.setattr(switches, "CORE", given)
    operator = switches.find(view_of("key-operator", "off", None, due=True), "N1")
    lead_view = view_of("key-lead", "off", None, due=True)

    assert landed.off_from([operator], core=given).said() == \
        f"Yours: N1 turn off {KEY}: {ANSWER_OFF}."
    (found, owed), = next_step.switch_steps(lead_view, core=given)
    lines = next_step._group_lines({board.ROUND_PART: NAME, "flow": "full"},
                                   next_step.switch_group(NAME, found, owed))
    assert f"switch: N1 {KEY}, a step that turns it off" in lines
    assert f"how:   {ANSWER_OFF}" in lines
    keyless = switches.find(view_of("keyless-operator", "off", "on", due=True), "N1")
    assert landed.off_from([keyless], core=given).said() == "Yours: N1 turn off a thing."
