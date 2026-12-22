"""The event types as data, and the check an append runs on an event."""

from __future__ import annotations

import pytest

from moxi_rounds import events

OPENED = {"description": "a placeholder round", "flow": "fix",
          "steps": [{"step": "build", "by": "builder"}]}


def test_the_types_are_the_ones_a_log_holds():
    assert sorted(events.TYPES) == sorted([
        "round.opened", "flow.changed", "lead.changed", "design.frozen", "verdict.recorded",
        "question.asked", "question.changed", "question.answered", "question.replied",
        "question.put", "stage.declared", "stage.changed", "stage.start_set",
        "hold.marked",
        "fix.added",
        "fix.back",
        "fix.grouped",
        "fix.off",
        "ruling.recorded", "ruling.shown", "ruling.tagged", "build.commissioned",
        "build.claimed",
        "step.claimed", "step.worker",
        "act.agent", "check.ran", "check.requested", "check.unfinished", "ci.read",
        "precheck.ran",
        "precheck.started",
        "systems.read",
        "finding.marked", "wait.marked", "wait.misfiled", "brief.sized", "finish.action",
        "finish.done",
        "finish.kept",
        "queue.join", "queue.urgent", "queue.left", "queue.batch", "queue.landed", "queue.ejected",
        "queue.requeued", "queue.held", "queue.released",
        "lock.cleared", "build.dropped", "round.dropped", "thread.decided", "render.ran",
        "repair",
        "round.closed", "decision.settled", "decision.raised",
        "switch.answered",
        "switch.changed",
        "switch.marked",
        "switch.recorded"])


@pytest.mark.parametrize("name", sorted(events.TYPES))
def test_a_type_is_filed_under_its_name_and_lists_its_fields_once(name):
    kind = events.TYPES[name]
    assert kind.name == name
    assert kind.fields
    assert len(set(kind.fields)) == len(kind.fields)
    assert set(kind.required) <= set(kind.fields)


@pytest.mark.parametrize("name", sorted(events.TYPES))
def test_no_type_has_a_field_named_like_an_envelope_key(name):
    assert not set(events.TYPES[name].fields) & set(events.ENVELOPE)


def test_an_opening_with_its_required_fields_passes():
    events.check("round.opened", OPENED)
    events.check("round.opened", {**OPENED, "parent": "proj-a/program",
                                  "inherits": ["S1"], "record": "comms:12"})


def test_an_unknown_type_is_refused():
    with pytest.raises(ValueError, match="'round.started' is not an event type"):
        events.check("round.started", {})


def test_a_field_the_type_does_not_list_is_refused():
    with pytest.raises(ValueError, match="round.opened holds no field named colour"):
        events.check("round.opened", {**OPENED, "colour": "red"})


@pytest.mark.parametrize("key", events.ENVELOPE)
def test_a_field_named_like_an_envelope_key_is_refused(key):
    with pytest.raises(ValueError, match=f"{key} is set by the log"):
        events.check("round.opened", {**OPENED, key: 1})


@pytest.mark.parametrize("key", ["description", "flow", "steps"])
def test_an_opening_without_a_required_field_is_refused(key):
    fields = {name: value for name, value in OPENED.items() if name != key}
    with pytest.raises(ValueError, match=f"round.opened needs {key}"):
        events.check("round.opened", fields)


def test_an_opening_may_name_its_lead():
    events.check("round.opened", {**OPENED, "lead": "atlas"})


def test_an_opening_may_hold_its_round_to_the_ruling_search():
    events.check("round.opened", {**OPENED, "ruling_search": True})


def test_a_freezing_may_hold_the_searches_it_ran():
    events.check("design.frozen", {"version": 1, "digest": "0" * 64, "searches": [
        {"words": "quiet hours", "tags": [], "passed": [], "hits": ["S1"]}]})


def test_a_change_of_lead_needs_the_new_lead_and_may_name_the_one_before():
    events.check("lead.changed", {"lead": "atlas", "was": None})
    events.check("lead.changed", {"lead": "atlas"})
    with pytest.raises(ValueError, match="lead.changed needs lead"):
        events.check("lead.changed", {"was": "kestrel"})


def test_a_commission_records_its_render_settings_and_a_stage_its_pages():
    render = {"enabled": True, "paths": ["*.css"], "widths": [390], "dark_widths": [],
              "pages": [], "max_pages": 6, "command_set": False}
    events.check("build.commissioned", {"stage": "B1", "render": render})
    events.check("stage.declared", {"id": "B1", "render_pages": ["rounds"]})


def test_a_stage_declared_may_name_the_systems_its_fix_targets():
    events.check("stage.declared", {"id": "B1", "systems": ["macos", "windows"]})
