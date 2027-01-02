"""The event types as data, and the check an append runs on an event."""

from __future__ import annotations

import pytest

from moxi_rounds import events

OPENED = {"description": "a placeholder round", "flow": "fix",
          "steps": [{"step": "build", "by": "builder"}]}


def test_the_types_are_the_ones_a_log_holds():
    assert sorted(events.TYPES) == sorted([
        "round.opened", "flow.changed", "lead.changed", "design.frozen", "verdict.recorded",
        "round.broken",
        "question.asked", "question.changed", "question.answered", "question.replied",
        "question.put", "stage.declared", "stage.changed", "stage.start_set",
        "hold.marked",
        "stage.parked",
        "fix.added",
        "fix.back",
        "fix.grouped",
        "fix.off",
        "later.added",
        "later.due",
        "later.ended",
        "later.taken",
        "later.telling",
        "later.told",
        "later.unread",
        "later.waits",
        "ruling.recorded", "ruling.shown", "ruling.tagged", "build.commissioned",
        "build.claimed",
        "build.handed_in",
        "build.level",
        "drive.did", "drive.ended",
        "step.claimed", "step.worker",
        "build.placed",
        "build.sending", "build.sent", "build.taken_in",
        "act.agent", "check.ran", "check.requested",
        "check.sending", "check.sent", "check.split-requested", "check.unfinished",
        "ci.read",
        "precheck.ran",
        "precheck.started",
        "systems.read",
        "done_when.answered",
        "finding.marked", "wait.marked", "wait.misfiled", "brief.sized", "finish.action",
        "finish.done",
        "finish.kept",
        "finished.asked",
        "finished.began",
        "finished.line",
        "install.checked",
        "queue.join", "queue.urgent", "queue.left", "queue.batch", "queue.landed", "queue.ejected",
        "queue.requeued", "queue.held", "queue.released",
        "idea.later", "idea.noted", "idea.taken_in", "round.started", "go.told", "go.tried",
        "lock.cleared", "build.dropped", "round.dropped", "thread.decided", "render.ran",
        "owned.branch",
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
    with pytest.raises(ValueError, match="'round.begun' is not an event type"):
        events.check("round.begun", {})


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


LEVEL_SET = {"stage": "B1", "level": "Plain",
             "as_set": {"runs": "batched", "lands_while_paused": False, "side": "plain"},
             "rank": 0, "by": "atlas"}
LEVEL_ALL = {**LEVEL_SET, "build": "a1b2c3", "kind": "fix", "unblocks": "B2",
             "reason": "the next stage waits on it", "record": "comms:12", "agreed": "R3",
             "asked": "Q2"}


def test_a_level_set_passes_with_all_its_fields_and_with_the_required_ones_alone():
    events.check("build.level", LEVEL_ALL)
    events.check("build.level", LEVEL_SET)
    events.check("build.level", {**LEVEL_SET, "parked_by": "project"})
    events.check("build.level", {**LEVEL_SET, "as_set": {
        "runs": "alone", "lands_while_paused": True, "side": "before",
        "keeps_urgent_place": True}})


def test_a_level_set_refuses_a_field_it_does_not_list():
    with pytest.raises(ValueError, match="build.level holds no field named colour"):
        events.check("build.level", {**LEVEL_SET, "colour": "red"})


@pytest.mark.parametrize("key", ["stage", "level", "as_set", "rank", "by"])
def test_a_level_set_without_a_required_field_is_refused(key):
    fields = {name: value for name, value in LEVEL_ALL.items() if name != key}
    with pytest.raises(ValueError, match=f"build.level needs {key}"):
        events.check("build.level", fields)


def test_a_ruling_may_name_the_kind_of_its_rounds_work():
    events.check("ruling.recorded", {"id": "C1", "record": "comms:1",
                                     "kind": "substance", "build_kind": "work"})


def test_a_self_start_may_name_a_kind_and_passes_without_one():
    events.check("stage.start_set", {"stage": "B1", "kind": "fix"})
    events.check("stage.start_set", {"stage": "B1", "kind": "fix", "unblocks": "B2",
                                     "reason": "it frees B2", "record": "comms:1"})
    events.check("stage.start_set", {"stage": "B1", "builder": "kestrel"})
    with pytest.raises(ValueError, match="stage.start_set holds no field named colour"):
        events.check("stage.start_set", {"stage": "B1", "kind": "fix", "colour": "red"})


def test_a_join_may_name_its_level_and_passes_without_one():
    join = {"stage": "B1", "tip": "0" * 40, "main": "1" * 40, "urgent": False}
    events.check("queue.join", {**join, "level": "Plain", "as_set": LEVEL_SET["as_set"],
                                "rank": 3})
    events.check("queue.join", join)
    with pytest.raises(ValueError, match="queue.join holds no field named colour"):
        events.check("queue.join", {**join, "level": "Plain", "colour": "red"})


def test_a_commission_records_its_render_settings_and_a_stage_its_pages():
    render = {"enabled": True, "paths": ["*.css"], "widths": [390], "dark_widths": [],
              "pages": [], "max_pages": 6, "command_set": False}
    events.check("build.commissioned", {"stage": "B1", "render": render})
    events.check("stage.declared", {"id": "B1", "render_pages": ["rounds"]})


def test_a_stage_declared_may_name_the_systems_its_fix_targets():
    events.check("stage.declared", {"id": "B1", "systems": ["macos", "windows"]})


def test_a_commission_may_name_its_kind_level_and_rank_and_passes_without_them():
    events.check("build.commissioned", {
        "stage": "B1", "kind": "work", "level": "normal", "rank": 0, "unblocks": "B2",
        "reason": "plain work", "as_set": LEVEL_SET["as_set"]})
    events.check("build.commissioned", {
        "stage": "B1", "self_start": True, "kind": "work", "kind_from": "config",
        "passed_over": [{"kind": "red-main", "from": "stage", "why": "its target is green"}]})
    events.check("build.commissioned", {"stage": "B1", "self_start": True,
                                        "passed_over": [{"kind": "work", "from": "config",
                                                         "why": "it is not configured"}]})
    events.check("build.commissioned", {"stage": "B1"})
    with pytest.raises(ValueError, match="build.commissioned holds no field named colour"):
        events.check("build.commissioned", {"stage": "B1", "kind": "work", "colour": "red"})


def test_a_record_of_an_owned_branch_needs_its_stage_act_name_and_entry():
    fields = {"stage": "B1", "act": "named", "name": "moxi/work-a1b2c3",
              "entry": "gadget=ada-example/gadget:private@ada-example"}
    events.check("owned.branch", fields)
    events.check("owned.branch", {**fields, "build": 4, "commit": "1" * 40,
                                   "was": None, "said": "x"})
    for key in fields:
        with pytest.raises(ValueError, match=f"needs {key}"):
            events.check("owned.branch", {k: v for k, v in fields.items() if k != key})
    with pytest.raises(ValueError, match="no field named remote"):
        events.check("owned.branch", {**fields, "remote": "origin"})


def test_a_later_mark_of_a_fix_for_something_broken_needs_the_reason_and_the_proof():
    events.check("round.broken", {"broken": "use", "proof": "comms:77"})
    for fields in ({"broken": "use"}, {"proof": "comms:77"}):
        with pytest.raises(ValueError):
            events.check("round.broken", fields)
    with pytest.raises(ValueError):
        events.check("round.broken", {"broken": "use", "proof": "comms:77", "by": "x"})
