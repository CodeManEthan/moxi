"""Ideas: a round opened as an idea, its status and its notes in the log, the opening
that asks for less, the write gate that takes only an idea's writes, and the index's
item of one."""

from __future__ import annotations

import pytest

from moxi_rounds import (asking, events, freezing, ideas, index, leads, log, opening,
                         ruling, state, write)
from moxi_rounds.errors import BadArgument, Refused

NAME = "proj-a/voice-package"
SAID = "I want the talk plugin as a package of its own."
CHECKLIST = ('[projects.proj-a]\nchecklist = [\n  { id = "public-surface", '
             'text = "Adds a public command.", skills = ["layout-review"] },\n]\n')
POINTER = "page:rounds/a1b2c3d4e5@2026-01-02T03:04:05Z"
GROUPED = '[projects.proj-a]\nsmall_fixes = "grouped"\n'


@pytest.fixture
def rounds(tmp_path, add_project):
    """The rounds folder of the scratch project `proj-a`."""
    add_project("proj-a", notes_root=tmp_path / "notes")
    return tmp_path / "notes" / "rounds"


def noted(said=SAID, **more):
    return lambda view: [write.Entry("idea.noted", {"said": said,
                                                    "record": POINTER,
                                                    "typed": True, **more})]


def open_idea(name=NAME, *, flow=None, whose="person", **more):
    return opening.open_round(name, description="the talk plugin as a package",
                              by="an-agent", idea=whose, flow=flow,
                              entries=noted(**more))


def folded(rounds, slug="voice-package"):
    return state.fold(log.read(log.round_log(rounds / slug)))


# -- the status and its helper ------------------------------------------------------------

@pytest.mark.parametrize(("status", "over"), [
    (state.OPEN, False), (state.IDEA, False), (None, False),
    (state.CLOSED, True), (state.DROPPED, True)])
def test_only_a_closed_or_dropped_round_has_ended(status, over):
    assert state.ended(status) is over


def test_an_idea_folds_to_its_status_with_its_notes_and_its_go_opens_it():
    opened = {"v": 1, "n": 1, "at": "2026-01-02T03:04:05Z", "actor": "an-agent",
              "type": "round.opened", "description": "one line", "flow": "full",
              "steps": [{"step": "design", "by": "planner"}], "idea": True,
              "whose": "agent"}
    note = {"v": 1, "n": 2, "at": "2026-01-02T03:05:05Z", "actor": "an-agent",
            "type": "idea.noted", "said": SAID, "record": "comms:7", "next": "a page?"}
    started = {"v": 1, "n": 3, "at": "2026-01-02T03:06:05Z", "actor": "an-agent",
               "type": "round.started", "said": "go", "record": "comms:8",
               "flow": "small", "steps": [{"step": "build", "by": "builder"}]}
    idea = state.fold([opened, note])
    assert idea.status == state.IDEA and idea.idea == "agent"
    assert idea.notes == [note] and idea.started is None
    assert not state.ended(idea.status)

    went = state.fold([opened, note, started])
    assert went.status == state.OPEN and went.started == started
    assert went.flow == "small" and went.steps == started["steps"]
    # A second go, and a go on a round that is no idea, change nothing.
    again = state.fold([opened, note, started, {**started, "n": 4, "flow": "fix"}])
    assert again.flow == "small"
    plain = state.fold([{**opened, "idea": None}, {**started, "n": 2}])
    assert plain.status == state.OPEN and plain.started is None and plain.flow == "full"


# -- the opening ----------------------------------------------------------------------------

def test_an_idea_opens_with_its_first_note_in_the_same_append(rounds):
    opened = open_idea()

    events = log.read(log.round_log(rounds / "voice-package"))
    assert [one["type"] for one in events] == ["round.opened", "idea.noted"]
    assert events[0]["idea"] is True and events[0]["whose"] == "person"
    assert events[0]["flow"] == opened.flow
    assert events[1]["said"] == SAID
    assert folded(rounds).status == state.IDEA


@pytest.mark.parametrize("config", [CHECKLIST, GROUPED])
def test_an_idea_opens_past_the_gates_of_starting_work(rounds, write_config, config):
    write_config(config)
    # A round of a flow with no design step is refused at an ordinary opening here.
    with pytest.raises(Refused):
        opening.open_round("proj-a/plain", description="a fix", by="an-agent",
                           flow="fix")

    open_idea(flow="fix")

    assert folded(rounds).status == state.IDEA


@pytest.mark.parametrize(("flag", "value"), [
    ("checklist", ["public-surface"]), ("broken", "use"), ("asked", "comms:3")])
def test_an_idea_takes_the_gates_flags_only_at_its_go(rounds, flag, value):
    more = {flag: value, **({"proof": "comms:4"} if flag == "broken" else {})}
    with pytest.raises(BadArgument, match="only at its go") as refused:
        opening.open_round(NAME, description="one line", by="an-agent", idea="person",
                           **more)
    assert f"moxi rounds go {NAME}" in refused.value.fix
    assert not (rounds / "voice-package").exists()


def test_an_idea_is_not_opened_again_and_the_refusal_names_the_go(rounds):
    open_idea()
    with pytest.raises(Refused) as refused:
        opening.open_round(NAME, description="again", by="an-agent")
    assert [one.fix for one in refused.value.unmet] == [
        f"moxi rounds go {NAME} --said TEXT"]
    assert "open" not in refused.value.unmet[0].fix


def test_whose_is_a_person_or_an_agent(rounds):
    with pytest.raises(BadArgument, match="person's or an agent's"):
        opening.open_round(NAME, description="one line", by="an-agent",
                           idea="lead")


# -- the write gate, by event type ----------------------------------------------------------

def test_a_write_an_idea_takes_goes_in(rounds):
    open_idea()
    leads.mark(NAME, "a-lead", by="an-agent")
    ruling.rule(NAME, by="an-agent", text="It has a page of its own.",
                said="give it a page", record=POINTER)

    after = folded(rounds)
    assert after.status == state.IDEA and after.lead == "a-lead"
    assert [one.id for one in after.rulings] == ["C1"]


def test_every_other_write_on_an_idea_is_refused_naming_the_go(rounds):
    open_idea()
    where = write.Where("proj-a", rounds, "voice-package")
    with pytest.raises(Refused) as refused:
        write.record(where, by="an-agent", event=lambda view, result: write.Entry(
            "stage.declared", {"id": "B1", "repo": "moxi"}))
    assert [one.fix for one in refused.value.unmet] == [
        f"moxi rounds go {NAME} --said TEXT"]
    assert f"say go first: moxi rounds go {NAME}" in refused.value.unmet[0].reason
    assert [one["type"] for one in log.read(where.round_log)] == [
        "round.opened", "idea.noted"]


def test_a_verb_whose_act_runs_first_is_refused_before_its_act(rounds):
    open_idea()
    round_dir = rounds / "voice-package"
    (round_dir / "design.md").write_text("# a design\n", encoding="utf-8")
    acted = []
    where = write.Where("proj-a", rounds, "voice-package")
    with pytest.raises(Refused):
        write.record(where, by="an-agent", act=lambda view: acted.append(view),
                     event=lambda view, result: None)
    assert acted == []

    # The freeze writes its version file before its event: on an idea nothing is
    # written at all.
    with pytest.raises(Refused) as refused:
        freezing.freeze(NAME, by="an-agent")
    assert f"moxi rounds go {NAME} --said TEXT" in [one.fix
                                                    for one in refused.value.unmet]
    assert not (round_dir / "versions").exists()
    assert len(log.read(where.round_log)) == 2


def test_a_verb_that_names_its_types_runs_its_act_when_they_are_an_ideas(rounds):
    open_idea()
    acted = []
    where = write.Where("proj-a", rounds, "voice-package")
    write.record(where, by="an-agent", act=lambda view: acted.append(1),
                 writes=("lead.changed",),
                 event=lambda view, result: write.Entry("lead.changed",
                                                        {"lead": "a-lead"}))
    assert acted == [1]
    # A verb that said it writes an idea's types and then writes another is refused
    # before the append.
    with pytest.raises(Refused):
        write.record(where, by="an-agent", writes=("lead.changed",),
                     event=lambda view, result: write.Entry("stage.declared",
                                                            {"id": "B1"}))
    assert [one["type"] for one in log.read(where.round_log)][-1] == "lead.changed"


def test_a_question_on_an_idea_is_refused_with_its_own_words(rounds):
    open_idea()
    with pytest.raises(Refused) as refused:
        asking.ask(NAME, "Does it need a page of its own?", by="an-agent",
                   origin=POINTER)
    reasons = [one.reason for one in refused.value.unmet]
    assert any("put it in the idea's next thing to settle, or say go first" in one
               for one in reasons)
    assert len(log.read(log.round_log(rounds / "voice-package"))) == 2


def test_an_idea_never_closes_itself(rounds):
    open_idea()
    leads.mark(NAME, "a-lead", by="an-agent")
    assert folded(rounds).status == state.IDEA
    assert "round.closed" not in [one["type"] for one in folded(rounds).history]


# -- the index ------------------------------------------------------------------------------

def test_the_index_keeps_an_ideas_entry_and_status_and_no_step(rounds):
    open_idea(next="does it need a page?")

    found = index.read("proj-a", rounds, "voice-package")
    assert found.status == state.IDEA
    assert found.of(index.STEP) == ()
    (entry,) = found.of(index.IDEA)
    assert entry.id == ideas.ENTRY
    assert entry.body["said"] == SAID and entry.body["next"] == "does it need a page?"
    assert entry.body["whose"] == "person" and entry.body["notes"] == 1
    assert entry.body["typed"] is True


def test_a_round_that_is_no_idea_has_no_ideas_item():
    assert list(ideas.item(state.State(status=state.OPEN))) == []


def test_the_types_of_asking_for_a_worker_and_telling_are_declared_with_their_fields():
    events.check("go.tried", {"step": "design", "number": 1, "how": "queue",
                              "job": "j-1", "said": "try again"})
    events.check("go.told", {"what": "stuck", "to": "a-lead", "message": "why"})
    events.check("idea.later", {"until": "2027-01-04", "said": "after the break",
                                "record": POINTER, "typed": True})
    for name, fields in (("go.tried", {"step": "design"}), ("go.told", {}),
                         ("idea.noted", {"said": SAID}),
                         ("round.started", {"said": "go", "record": POINTER})):
        with pytest.raises(ValueError, match="needs"):
            events.check(name, fields)
