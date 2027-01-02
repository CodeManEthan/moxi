"""Ideas: a round opened as an idea, its status and its notes in the log, the opening
that asks for less, the write gate that takes only an idea's writes, and the index's
item of one."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

import page_kit
from moxi_rounds import (acts, asking, board, errors, events, folders, freezing, going, heard,
                         ideas, index, leads, listing, log, next_step, opening, pointers,
                         queue_read, ruling, showing, small_fixes, state, write)
from moxi_rounds import settings as own
from moxi_rounds.cli import main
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


def test_a_question_on_an_idea_is_accepted_and_stands_on_the_persons_list(
        rounds, capsys):
    from moxi_rounds import export, later, needs, reaching

    open_idea()
    asked = asking.ask(NAME, "Does it need a page of its own?", by="an-agent",
                       origin=POINTER)
    assert asked.id == "Q1"

    # Stands on the person's list via export.waiting and list --waiting.
    waiting = export.waiting(folders.home("proj-a"))
    assert [(one.holder, one.id, one.state) for one in waiting.entries] == [
        (NAME, "Q1", "open")]
    capsys.readouterr()
    assert run_cli("list", "--waiting", "--json") == 0
    listed = json.loads(capsys.readouterr().out)
    assert any(one["holder"] == NAME and one["id"] == "Q1" for one in listed["open"])

    # reaching.read: wait on the idea, its build, its installed build, and its question
    # are all WAITING, never NEVER or "ended without ruling".
    round_reach = reaching.read(f"round:{NAME}")
    assert round_reach.answer == reaching.WAITING
    assert round_reach.reason == f"{NAME} is an idea, not begun"

    stage_reach = reaching.read(f"{NAME}:B1")
    assert stage_reach.answer == reaching.WAITING
    assert stage_reach.reason == f"{NAME} is an idea, not begun"

    installed_reach = reaching.read(f"installed:{NAME}:B1")
    assert installed_reach.answer == reaching.WAITING
    assert installed_reach.reason == f"{NAME} is an idea, not begun"

    question_reach = reaching.read(f"{NAME}:Q1")
    assert question_reach.answer == reaching.WAITING
    assert "ended without ruling" not in question_reach.reason

    # needs.read: a need on an idea's stage is WAITING, never GONE.
    assert needs.read(f"{NAME}:B1") == needs.WAITING

    # later.add naming a stage of an idea refuses with "is an idea; say go first",
    # never "has ended".
    with pytest.raises(Refused) as refused:
        later.add("proj-a", f"{NAME}:B1", until=["2028-01-15"], by="planner")
    reasons = [one.reason for one in refused.value.unmet]
    assert any(f"{NAME} is an idea; say go first" in one for one in reasons)
    assert not any("has ended" in one for one in reasons)

    # Once the idea is dropped, waits on it and its stage read as ended/gone again.
    ideas.drop(NAME, words_=ideas.Words("drop it", POINTER, typed=True), by="an-agent")
    assert reaching.read(f"round:{NAME}").answer == reaching.NEVER
    assert reaching.read(f"{NAME}:B1").answer == reaching.NEVER
    assert needs.read(f"{NAME}:B1") == needs.GONE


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


# -- the person's words and their pointer -----------------------------------------------------

HEX = "1a2b3c4d5e6f7a8b"
UUID = "1a2b3c4d-5e6f-7a8b-9c0d-1e2f3a4b5c6d"


@pytest.fixture
def session(monkeypatch):
    """`session(id)`: the session found above the command from then on; None for
    none, as at the person's own terminal."""
    def found(session_id):
        monkeypatch.setattr(acts, "caller", lambda *a, **k: (
            acts.NO_SESSION if session_id is None
            else acts.Caller("claude", session_id, sole=True)))
    monkeypatch.setattr(acts, "launch_id", lambda *a, **k: None)
    found(None)
    return found


def run_cli(*argv):
    return main(list(argv))


def events_of(rounds, slug="voice-package"):
    return log.read(log.round_log(rounds / slug))


@pytest.mark.parametrize(("session_id", "shape"), [
    (HEX, pointers.SESSION), (None, pointers.PAGE), (UUID, pointers.PAGE)])
def test_the_words_alone_are_enough_in_a_session_at_a_terminal_and_with_any_id(
        rounds, session, session_id, shape, capsys):
    session(session_id)
    assert run_cli("idea", NAME, "--description", "the talk plugin", "--said",
                   SAID) == 0
    assert run_cli("go", NAME, "--said", "yes, go") == 0

    note, = [one for one in events_of(rounds) if one["type"] == "idea.noted"]
    went = [one for one in events_of(rounds) if one["type"] == "round.started"][0]
    for event in (note, went):
        assert pointers.shape(event["record"]) == shape
        assert event["typed"] is True
    if shape == pointers.SESSION:
        assert note["record"].startswith(f"{HEX}@")
    else:
        assert note["record"].startswith(f"page:{ideas.DOOR}/")
    assert folded(rounds).status == state.OPEN


def test_a_pointer_given_stands_beside_the_words():
    assert ideas.words(said=SAID, record=POINTER, again="x") == ideas.Words(
        said=SAID, record=POINTER, typed=True)
    assert ideas.pointer(door="connector", act="a1b2c3d4e5",
                         at="2026-01-02T03:04:05Z") == (
        "page:connector/a1b2c3d4e5@2026-01-02T03:04:05Z")


def test_the_words_are_required_and_nothing_is_written_without_them(rounds, session,
                                                                    capsys):
    assert run_cli("idea", NAME, "--description", "the talk plugin") == 2
    assert "the person's words are required" in capsys.readouterr().err
    assert not (rounds / "voice-package").exists()
    assert run_cli("idea", NAME, "--description", "the talk plugin", "--said",
                   "  ") == 2
    assert not (rounds / "voice-package").exists()


def test_words_read_from_a_message_are_not_typed(monkeypatch):
    monkeypatch.setattr(heard, "of_message",
                        lambda record: heard.Heard(message=5, said="Said: \"go\""))
    got = ideas.words(said=None, record="comms:5", again="x")
    assert got == ideas.Words(said="Said: \"go\"", record="comms:5", typed=False)


def test_a_message_that_cant_be_read_keeps_the_words_given_typed(monkeypatch):
    def unread(record):
        raise Refused([errors.Unmet("comms is not installed", "install comms")])
    monkeypatch.setattr(heard, "of_message", unread)
    assert ideas.words(said=SAID, record="comms:5", again="x").typed is True
    with pytest.raises(Refused):
        ideas.words(said=None, record="comms:5", again="x")


def test_a_pointer_of_no_shape_is_refused(rounds, session):
    assert run_cli("idea", NAME, "--description", "one line", "--said", SAID,
                   "--record", "somewhere") == 3
    assert not (rounds / "voice-package").exists()


# -- moxi rounds idea ------------------------------------------------------------------------

def test_an_idea_is_written_with_the_persons_words(rounds, session, capsys):
    assert run_cli("idea", NAME, "--description", "the talk plugin", "--said", SAID,
                   "--so-far", "a package of its own", "--next", "a page?") == 0

    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith(f"idea written: {NAME}   record: page:rounds/")
    assert out[1] == f"when the person says go: moxi rounds go {NAME} --said TEXT"
    opened, note = events_of(rounds)
    assert opened["idea"] is True and opened["whose"] == "person"
    assert opened["description"] == "the talk plugin"
    assert {key: note[key] for key in ("said", "so_far", "next")} == {
        "said": SAID, "so_far": "a package of its own", "next": "a page?"}


def test_an_agents_own_idea_needs_what_it_asked_and_the_persons_answer(rounds,
                                                                       session):
    assert run_cli("idea", NAME, "--description", "one line", "--asked",
                   "Should the talk plugin be a package?") == 2
    assert not (rounds / "voice-package").exists()

    assert run_cli("idea", NAME, "--description", "one line", "--asked",
                   "Should the talk plugin be a package?", "--said", "yes") == 0
    opened, note = events_of(rounds)
    assert opened["whose"] == "agent"
    assert note["asked"] == "Should the talk plugin be a package?"
    assert note["said"] == "yes"


def test_a_second_mention_adds_a_note_and_the_newest_stands(rounds, session, capsys):
    assert run_cli("idea", NAME, "--description", "one line", "--said", SAID) == 0
    assert run_cli("idea", NAME, "--said", "and a page too") == 0
    assert run_cli("idea", NAME, "--said", "and a page too", "--next", "which page") == 0
    assert "note added: " in capsys.readouterr().out

    idea = folded(rounds)
    assert [one["said"] for one in idea.notes] == [SAID, "and a page too",
                                                    "and a page too"]
    assert ideas.newest(idea)["next"] == "which page"
    assert run_cli("idea", NAME, "--description", "again", "--said", SAID) == 2


def test_an_idea_without_its_line_at_its_first_mention_is_refused(rounds, session):
    assert run_cli("idea", NAME, "--said", SAID) == 2
    assert not (rounds / "voice-package").exists()


def test_a_round_that_is_no_idea_takes_no_note(rounds, session):
    opening.open_round("proj-a/plain", description="a round", by="an-agent")
    assert run_cli("idea", "proj-a/plain", "--said", SAID) == 3
    assert len(events_of(rounds, "plain")) == 1


# -- the drop of an idea ----------------------------------------------------------------------

def test_an_idea_is_dropped_with_the_persons_words(rounds, session, capsys):
    open_idea()
    assert run_cli("drop", NAME, "--said", "leave it") == 0

    after = folded(rounds)
    assert after.status == state.DROPPED and after.ended.by == "operator"
    assert ideas.newest(after)["said"] == "leave it"
    assert after.ended.record == ideas.newest(after)["record"]
    assert "dropped proj-a/voice-package   by: operator" in capsys.readouterr().out


def test_said_drops_only_an_idea(rounds, session):
    opening.open_round("proj-a/plain", description="a round", by="an-agent")
    assert run_cli("drop", "proj-a/plain", "--said", "leave it") == 3
    assert run_cli("drop", NAME, "B1", "--said", "leave it") == 2
    assert folded(rounds, "plain").status == state.OPEN


# -- the bare go ------------------------------------------------------------------------------

def test_the_go_is_recorded_as_a_ruling_and_round_started(rounds, session, capsys,
                                                         monkeypatch):
    monkeypatch.setattr(going, "queue_access", lambda: going.Queue("the queue is off",
                                                                  enabled=False))
    open_idea()
    capsys.readouterr()
    assert run_cli("go", NAME, "--said", "yes, build it") == 0

    out = capsys.readouterr().out
    assert "nothing on this computer can start it by itself (the queue is off)" in out
    assert f"moxi rounds go {NAME} --here" in out
    *_, ruled, went, request = [event for event in events_of(rounds)
                               if event["type"] != "go.told"]
    assert request["type"] == "go.tried" and request["how"] == "none"
    assert ruled["type"] == "ruling.recorded" and ruled["id"] == "C1"
    assert ruled["said"] == "yes, build it" and ruled["said_from"] == "typed"
    assert ruled["kind"] == "substance" and ruled["record"] == went["record"]
    assert went["type"] == "round.started" and went["ruling"] == "C1"
    assert went["flow"] == "full"
    after = folded(rounds)
    assert after.status == state.OPEN and [one.id for one in after.rulings] == ["C1"]


def test_go_takes_said_with_record_and_explains_it(rounds, session, capsys, monkeypatch):
    monkeypatch.setattr(going, "queue_access", lambda: going.Queue("the queue is off",
                                                                  enabled=False))
    open_idea()
    assert run_cli("go", "--help") == 0
    assert "(--said TEXT [--record PTR] | --record PTR)" in " ".join(
        capsys.readouterr().out.split())
    assert run_cli("go", NAME) == 2
    assert f"moxi rounds go {NAME} --said TEXT [--record PTR]" in capsys.readouterr().err
    assert run_cli("go", NAME, "--said", "Yes, start.", "--record", POINTER) == 0
    went = folded(rounds).started
    assert (went["said"], went["record"], went["typed"]) == ("Yes, start.", POINTER, True)


def test_a_second_go_without_a_worker_keeps_the_new_words(rounds, session, capsys,
                                                          monkeypatch):
    monkeypatch.setattr(going, "queue_access", lambda: going.Queue("the queue is off",
                                                                  enabled=False))
    open_idea()
    assert run_cli("go", NAME, "--said", "yes") == 0
    first = capsys.readouterr().out
    count = len(events_of(rounds))

    assert run_cli("go", NAME, "--said", "yes, really") == 0
    assert capsys.readouterr().out == first
    assert len(events_of(rounds)) == count + 1
    assert events_of(rounds)[-1]["said"] == "yes, really"


def test_a_go_takes_what_the_projects_checklist_asks_and_names_the_go(
        rounds, session, write_config, capsys):
    write_config(CHECKLIST + 'flow = "fix"\n')
    open_idea()
    capsys.readouterr()
    assert run_cli("go", NAME, "--said", "yes") == 3
    err = capsys.readouterr().err
    assert f"moxi rounds go {NAME} {ideas.GO_WORDS} --checklist LIST|none" in err
    assert "moxi rounds open" not in err
    assert folded(rounds).status == state.IDEA

    assert run_cli("go", NAME, "--said", "yes", "--checklist", "none") == 0
    went = events_of(rounds)[-1]
    assert went["type"] == "round.started" and went["marked"] == []
    assert went["flow"] == "fix"


def test_a_project_that_keeps_small_fixes_on_its_list_never_refuses_the_go(
        rounds, session, write_config, capsys):
    write_config(GROUPED + 'flow = "fix"\n')
    open_idea()
    assert run_cli("go", NAME, "--said", "yes, fix it") == 0

    went = events_of(rounds)[-1]
    assert went["asked"] == went["record"]
    assert went["small_fixes"] == ["proj-a"]
    out = capsys.readouterr().out
    assert f"Go is recorded: {NAME}. Next: moxi rounds next {NAME}" in out


def test_a_go_with_broken_takes_its_proof(rounds, session, write_config):
    write_config(GROUPED + 'flow = "fix"\n')
    open_idea()
    assert run_cli("go", NAME, "--said", "yes", "--broken", "use") == 2
    assert run_cli("go", NAME, "--said", "yes", "--broken", "use", "--proof",
                   "comms:12") == 0
    went = events_of(rounds)[-1]
    assert went["broken"] == "use" and went["proof"] == "comms:12"
    assert "asked" not in went


def test_a_go_on_a_round_that_is_no_idea_is_refused(rounds, session, capsys):
    opening.open_round("proj-a/plain", description="a round", by="an-agent")
    assert run_cli("go", "proj-a/plain", "--said", "yes") == 3
    assert "is no idea and takes no go" in capsys.readouterr().err
    assert len(events_of(rounds, "plain")) == 1


def test_after_the_go_the_round_takes_every_write(rounds, session):
    open_idea()
    assert run_cli("go", NAME, "--said", "yes") == 0
    asking.ask(NAME, "Does it need a page of its own?", by="an-agent",
               origin=POINTER)
    assert [one.id for one in folded(rounds).questions] == ["Q1"]


# -- the readers ------------------------------------------------------------------------------

def test_list_ideas_shows_an_idea_and_the_open_and_ended_lists_do_not(rounds, session,
                                                                     capsys):
    assert run_cli("idea", NAME, "--description", "the talk plugin", "--said", SAID,
                   "--next", "a page?") == 0
    opening.open_round("proj-a/plain", description="a round", by="an-agent")
    capsys.readouterr()

    assert run_cli("list", "--ideas") == 0
    assert capsys.readouterr().out.splitlines() == [
        f"{NAME}   idea, person's   the talk plugin   said (typed): \"{SAID}\"   "
        "next: a page?"]
    assert run_cli("list") == 0
    out = capsys.readouterr().out
    assert NAME not in out and "proj-a/plain" in out
    assert run_cli("list", "--closed") == 0
    assert NAME not in capsys.readouterr().out

    found = listing.rounds(ideas=True)
    (one,) = found.rounds
    data = one.data()
    assert data["status"] == state.IDEA and data["description"] == "the talk plugin"
    assert data["idea"]["said"] == SAID and data["idea"]["whose"] == "person"
    assert found.data()["ideas"] is True
    assert [one.name for one in listing.rounds().rounds] == ["proj-a/plain"]
    assert listing.rounds(ended=True).rounds == ()


def test_list_ideas_says_when_there_is_none_and_takes_no_closed(rounds, capsys):
    assert run_cli("list", "--ideas") == 0
    assert capsys.readouterr().out == "no idea is written down\n"
    assert run_cli("list", "--ideas", "--closed") == 2


def test_an_idea_that_had_its_go_is_an_open_round(rounds, session, capsys):
    open_idea()
    assert run_cli("go", NAME, "--said", "yes") == 0
    assert [one.name for one in listing.rounds().rounds] == [NAME]
    assert listing.rounds(ideas=True).rounds == ()


def test_show_prints_the_entry_and_no_step(rounds, session, capsys):
    open_idea(so_far="a package of its own", next="does it need a page?")
    ideas.note(NAME, words_=ideas.Words("and a page", POINTER, typed=True),
               by="an-agent", next_="which page")
    capsys.readouterr()
    assert run_cli("show", NAME) == 0
    out = capsys.readouterr().out
    lines = out.splitlines()
    assert lines[0] == f"round {NAME}   idea"
    assert "idea: person's, not started" in lines
    assert any(line.startswith(f"said: and a page   (record {POINTER}, typed, by an-agent")
               for line in lines)
    assert "next to settle: which page" in lines
    assert "earlier notes: 1" in lines
    assert f"when the person says go: moxi rounds go {NAME} --said TEXT" in lines
    assert not any(line.startswith(("step ", "close waits")) for line in lines)

    data = showing.data(showing.show(NAME))
    assert data["step"] is None and data["close"] is None
    assert [one["said"] for one in data["idea"]["notes"]] == [SAID, "and a page"]


def test_the_history_prints_the_go_as_go_recorded(rounds, session, capsys):
    open_idea()
    assert run_cli("go", NAME, "--said", "yes") == 0
    capsys.readouterr()
    assert run_cli("show", NAME) == 0
    out = capsys.readouterr().out
    assert "go recorded" in out
    assert "round.started" not in out and "round started" not in out
    assert board.act_words({"type": "round.started"}) == "go recorded"
    assert showing.data(showing.show(NAME))["idea"] is None


def test_next_says_an_idea_has_nobody_on_it_and_names_the_go(rounds, session, capsys):
    open_idea(next="does it need a page?")
    capsys.readouterr()
    assert run_cli("next", NAME) == 0
    assert capsys.readouterr().out.splitlines()[0] == (
        f"round {NAME}   an idea, nobody works on it. Next to settle: does it need a "
        f"page? When the person says build it: moxi rounds go {NAME}")
    assert next_step.next_line(NAME)["line"] == (
        f"next: an idea, nobody works on it. Next to settle: does it need a page? When "
        f"the person says build it: moxi rounds go {NAME}")


def test_the_board_makes_no_card_of_an_idea_and_the_page_no_closed_round(
        tmp_path, monkeypatch, capsys):
    shown = pytest.importorskip("test_page")
    ph = shown.ph
    monkeypatch.setattr(ph, "BOARD", ph.Board())
    monkeypatch.setattr(ph, "ANSWER_WITHIN_S", 60.0)
    monkeypatch.setattr(ph, "FIRST_ROWS_AFTER_S", 60.0)
    monkeypatch.setattr(ph, "_logged", set())
    monkeypatch.setattr(ph, "_current", None)
    page_kit.seed(tmp_path / "notes")
    opening.open_round("kestrel/an-idea", description="one line", by="an-agent",
                       idea="person", entries=noted())
    capsys.readouterr()

    value = shown.board_value(None)
    assert "kestrel/an-idea" not in [one["name"] for one in value["closed"]]
    assert "kestrel/an-idea" not in [one["name"] for one in value["rounds"]]
    assert [one["name"] for one in value["closed"]] == [page_kit.SHUT]


# -- who may write an idea -------------------------------------------------------------------

RUN = "5f0c7b2e9a1d4c3b"


def queue(monkeypatch, *jobs, how=queue_read.READ):
    """The launcher's queue holds `jobs`, and this session's launch is the run `RUN`."""
    monkeypatch.setattr(acts, "launch_id", lambda *a, **k: RUN)
    monkeypatch.setattr(queue_read, "read", lambda *a, **k: queue_read.Read(how, jobs))


def busy(monkeypatch, *, sole=False, is_busy=True):
    monkeypatch.setattr(acts, "caller", lambda *a, **k: acts.Caller(
        "claude", UUID, sole=sole, busy=is_busy))


def test_a_queue_job_writes_no_idea_and_no_second_note(rounds, session, monkeypatch,
                                                       capsys):
    assert run_cli("idea", NAME, "--description", "the talk plugin", "--said",
                   SAID) == 0
    count = len(events_of(rounds))
    queue(monkeypatch, {"job_id": "j1", "state": "running", "run_ids": [RUN]})
    capsys.readouterr()

    assert run_cli("idea", NAME, "--said", "and a page") == 3
    err = capsys.readouterr().err
    assert "a queue job can't write an idea" in err
    assert "put it in your report as a finding" in err
    assert len(events_of(rounds)) == count
    assert run_cli("idea", "proj-a/other", "--description", "x", "--said", SAID) == 3
    assert not (rounds / "other").exists()


def test_a_subagent_writes_no_idea(rounds, session, monkeypatch, capsys):
    busy(monkeypatch)

    assert run_cli("idea", NAME, "--description", "the talk plugin", "--said",
                   SAID) == 3
    err = capsys.readouterr().err
    assert "a subagent can't write an idea" in err
    assert "put it in your report as a finding" in err
    assert not (rounds / "voice-package").exists()


@pytest.mark.parametrize("where", ["terminal", "unread", "launched", "ended", "no-queue",
                                   "unreadable"])
def test_where_nothing_says_a_queue_job_or_a_subagent_calls_the_idea_is_written(
        rounds, session, monkeypatch, where):
    if where == "unread":
        # turns can't read the session's agents, or found none: sole is false, and
        # nothing says a subagent calls.
        busy(monkeypatch, is_busy=False)
    elif where == "launched":
        # a launched session the person talks in: its launch is no run of a queue job.
        queue(monkeypatch, {"job_id": "j1", "state": "running", "run_ids": ["other"]})
    elif where == "ended":
        queue(monkeypatch, {"job_id": "j1", "state": "done", "run_ids": [RUN]})
    elif where == "no-queue":
        queue(monkeypatch, how=queue_read.NOT_INSTALLED)
    elif where == "unreadable":
        queue(monkeypatch, how=queue_read.UNREADABLE)

    assert run_cli("idea", NAME, "--description", "the talk plugin", "--said",
                   SAID) == 0
    assert folded(rounds).status == state.IDEA


def test_a_drop_and_a_go_keep_the_persons_words_alone(rounds, session, monkeypatch):
    open_idea()
    queue(monkeypatch, {"job_id": "j1", "state": "running", "run_ids": [RUN]})
    assert run_cli("go", NAME, "--said", "yes, go") == 0


@pytest.mark.parametrize(("entries", "complete", "is_busy"), [
    ((), True, False),
    ((SimpleNamespace(busy=True, kind="shell"),), True, False),
    ((SimpleNamespace(busy=True, kind="subagent"),), True, True),
    ((SimpleNamespace(busy=True, kind="subagent"),), False, False),
])
def test_busy_is_a_complete_list_with_an_agent_other_than_a_shell_busy(
        entries, complete, is_busy):
    assert acts.is_busy(SimpleNamespace(entries=entries, complete=complete)) is is_busy


# -- a go's refusals name the go ---------------------------------------------------------------

STEPS_NOWHERE = 'tiers = ["full", "small", "fix"]\n'


@pytest.mark.parametrize(("config", "flags", "fix"), [
    (CHECKLIST + 'flow = "fix"\n', (), "--checklist LIST|none"),
    (CHECKLIST + 'flow = "fix"\n', ("--broken", "use", "--proof", "comms:12"),
     "--checklist LIST|none --broken use --proof PTR"),
    (STEPS_NOWHERE + CHECKLIST + 'flow = "fix"\n', ("--checklist", "public-surface"),
     "--checklist LIST|none, with only items that step no round up, or none"),
    ('flow = "full"\n', ("--broken", "use", "--proof", "comms:12"),
     "--broken use --proof PTR"),
    (GROUPED + CHECKLIST.replace("[projects.proj-a]\n", "") + 'flow = "fix"\n',
     ("--checklist", "public-surface", "--broken", "use", "--proof", "comms:12"),
     "--broken use --proof PTR --checklist none"),
    (GROUPED + 'flow = "fix"\n', ("--broken", "use", "--proof", "nowhere"),
     "--broken use --proof PTR"),
])
def test_every_refusal_of_a_go_names_the_go_and_no_flag_it_lacks(
        rounds, session, write_config, capsys, config, flags, fix):
    write_config('[projects.proj-a]\n' + config if config.startswith("flow") else config)
    open_idea()
    capsys.readouterr()

    assert run_cli("go", NAME, "--said", "yes", *flags) == 3
    err = capsys.readouterr().err
    assert f"moxi rounds go {NAME} {ideas.GO_WORDS} {fix}".rstrip() in err
    assert f"moxi rounds open {NAME}" not in err
    assert "--flow" not in err and "--asked" not in err
    assert folded(rounds).status == state.IDEA


def test_a_go_whose_marks_step_it_up_in_a_grouped_project_goes_in(
        rounds, session, write_config):
    write_config(GROUPED + CHECKLIST.replace("[projects.proj-a]\n", "") + 'flow = "fix"\n')
    open_idea()

    assert run_cli("go", NAME, "--said", "yes", "--checklist", "public-surface") == 0
    went = [one for one in events_of(rounds) if one["type"] == "round.started"][0]
    assert "asked" not in went
    assert folded(rounds).flow == "full"


@pytest.mark.parametrize(("flow", "code"), [("small", 0), ("full", 3)])
def test_a_go_with_a_design_step_takes_broken_below_the_top_level(
        rounds, session, write_config, capsys, flow, code):
    write_config(GROUPED + f'flow = "{flow}"\n')
    open_idea()
    capsys.readouterr()

    assert run_cli("go", NAME, "--said", "yes", "--broken", "use", "--proof",
                   "comms:12") == code
    current = folded(rounds)
    if flow == "small":
        assert current.status == state.OPEN and current.flow == "small"
        assert small_fixes.broken_of(current) == {"broken": "use", "proof": "comms:12"}
        assert "asked" not in current.started
    else:
        err = capsys.readouterr().err
        assert "no level above it in the tiers" in err
        assert f"run: moxi rounds go {NAME} (--said TEXT" in err
        assert f"moxi rounds open {NAME}" not in err and "--flow" not in err
        assert current.status == state.IDEA and current.started is None


# -- the go is the opening of the small fixes' fields ------------------------------------------

def stepped_down(name):
    """The round `name` moves to a flow with no design step."""
    ruling.rule(name, item="flow:fix", record="comms:3", by="lead")


def commission_of(rounds, slug):
    return small_fixes.commission_unmet(
        folded(rounds, slug), name=f"proj-a/{slug}", project="proj-a", repo="proj-a",
        stage_id=None, settings=own.load())


def test_a_commission_in_a_round_begun_as_an_idea_answers_as_in_one_opened(
        rounds, session, write_config):
    write_config(GROUPED + 'flow = "full"\n')
    opening.open_round("proj-a/plain", description="a round", by="an-agent")
    open_idea()
    assert run_cli("go", NAME, "--said", "yes") == 0
    for slug in ("plain", "voice-package"):
        stepped_down(f"proj-a/{slug}")

    plain, went = commission_of(rounds, "plain"), commission_of(rounds, "voice-package")
    assert plain is not None and went == plain


def test_show_and_the_index_show_a_gos_broken_and_asked(rounds, session, write_config,
                                                        capsys):
    write_config(GROUPED + 'flow = "fix"\n')
    open_idea()
    open_idea("proj-a/asked-for")
    assert run_cli("go", NAME, "--said", "yes", "--broken", "data", "--proof",
                   "comms:12") == 0
    assert run_cli("go", "proj-a/asked-for", "--said", "yes, now") == 0
    asked = events_of(rounds, "asked-for")[-1]["record"]
    capsys.readouterr()

    assert run_cli("show", NAME, "--json") == 0
    assert json.loads(capsys.readouterr().out)["broken"] == {"broken": "data",
                                                              "proof": "comms:12"}
    assert run_cli("show", "proj-a/asked-for", "--json") == 0
    assert json.loads(capsys.readouterr().out)["asked"] == asked
    assert run_cli("list", "proj-a", "--json") == 0
    listed = {one["name"]: one for one in json.loads(capsys.readouterr().out)["rounds"]}
    assert listed[NAME]["broken"] == {"broken": "data", "proof": "comms:12"}
    assert listed["proj-a/asked-for"]["asked"] == asked


# -- --for ROUND, --taken-into, and --later --------------------------------------------------

def test_for_round_tells_lead_once_and_go_makes_it_the_parent(
        rounds, session, monkeypatch, capsys):
    opening.open_round("proj-a/main-work", description="Main work stream",
                       by="planner", lead="atlas-lead")
    sent = []

    class FakeComms:
        def tell(self, module, sender, key, recipients, text, **more):
            sent.append((module, sender, key, recipients, text))

    monkeypatch.setattr("moxi_rounds.telling.comms_api", lambda: FakeComms())
    capsys.readouterr()

    assert run_cli("idea", "proj-a/sub-piece", "--description", "A sub-piece for main",
                   "--said", "add this piece", "--for", "proj-a/main-work") == 0
    out = capsys.readouterr().out
    assert "the round's lead was told" in out
    assert len(sent) == 1
    assert sent[0][2] == (ideas.TELL_FOR, "proj-a/sub-piece", "proj-a/main-work")
    assert sent[0][3] == ["atlas-lead"]

    sub = folded(rounds, "sub-piece")
    assert sub.status == state.IDEA and sub.for_round == "proj-a/main-work"
    assert sub.parent is None

    # Adding a second note does not tell again; go makes main-work the parent.
    assert run_cli("idea", "proj-a/sub-piece", "--said", "still want it") == 0
    assert len(sent) == 1
    assert run_cli("go", "proj-a/sub-piece", "--said", "build it now") == 0
    after = folded(rounds, "sub-piece")
    assert after.status == state.OPEN and after.parent == "proj-a/main-work"
    assert showing.data(showing.show("proj-a/sub-piece"))["parent"] == "proj-a/main-work"


def test_for_round_refuses_non_open_target(rounds, session, capsys):
    open_idea()
    assert run_cli("idea", "proj-a/child", "--description", "Child piece",
                   "--said", "yes", "--for", NAME) == 3
    assert "is an idea, not an open round" in capsys.readouterr().err


def test_taken_into_an_open_round_ends_idea_readable_and_lists_it_not_built(
        rounds, session, capsys):
    opening.open_round("proj-a/target-round", description="Target work", by="planner")
    open_idea()
    capsys.readouterr()

    assert run_cli("idea", NAME, "--taken-into", "proj-a/target-round",
                   "--record", "comms:55") == 0
    assert "idea taken in: proj-a/voice-package -> proj-a/target-round" in capsys.readouterr().out

    # Source idea is dropped with taken_into and stays readable.
    src = folded(rounds)
    assert src.status == state.DROPPED
    assert src.ended is not None and src.ended.taken_into == "proj-a/target-round"
    assert run_cli("show", NAME) == 0
    src_out = capsys.readouterr().out
    assert "taken into proj-a/target-round" in src_out

    # Target round lists it as taken in, not as built.
    dst = folded(rounds, "target-round")
    assert [one["idea"] for one in dst.taken_in] == [NAME]
    assert dst.stages == []
    assert run_cli("show", "proj-a/target-round") == 0
    dst_out = capsys.readouterr().out
    assert "taken in (not built):" in dst_out
    assert f"  {NAME}   record comms:55" in dst_out


def test_taken_into_another_idea_merges_doubles_and_keeps_source_readable(
        rounds, session, capsys):
    open_idea("proj-a/idea-a")
    open_idea("proj-a/idea-b")
    capsys.readouterr()

    assert run_cli("idea", "proj-a/idea-b", "--taken-into", "proj-a/idea-a",
                   "--record", "comms:56") == 0
    assert folded(rounds, "idea-b").status == state.DROPPED
    assert folded(rounds, "idea-b").ended.taken_into == "proj-a/idea-a"
    assert [one["idea"] for one in folded(rounds, "idea-a").taken_in] == ["proj-a/idea-b"]
    # Source stays readable and is no longer listed in list --ideas.
    assert [one.name for one in listing.rounds(ideas=True).rounds] == ["proj-a/idea-a"]
    assert showing.data(showing.show("proj-a/idea-b"))["ended"]["taken_into"] == "proj-a/idea-a"


def test_put_off_idea_comes_back_on_its_date_with_injected_clock(
        rounds, session, capsys):
    from moxi import times as moxi_times
    from moxi_rounds import finding, later_look

    open_idea()
    t_now = moxi_times.read_local("2027-01-10T12:00:00Z")
    t_before = moxi_times.read_local("2027-01-14T23:59:00Z")
    t_after = moxi_times.read_local("2027-01-16T00:00:00Z")

    put = ideas.put_off(NAME, until="2027-01-15T00:00:00Z",
                        words_=ideas.Words("after the release", POINTER, typed=True),
                        by="an-agent", now_s=t_now)
    assert put.until == "2027-01-15T00:00:00Z"

    # wait_rounds in the index includes status idea with a later_until date.
    assert ("proj-a", "voice-package") in (index.wait_rounds() or [])

    # Before the date: later_until is active, find and list --ideas say later,
    # and later_look does not mark it back yet.
    st = folded(rounds)
    assert ideas.later_until(st, now_s=t_before) == "2027-01-15T00:00:00Z"
    before_find = finding.find("talk", now_s=t_before)
    assert before_find.hits[0].standing.startswith("later, until ")
    before_list = listing.rounds(ideas=True, now="2027-01-14T23:59:00Z")
    assert listing.idea_line(before_list.rounds[0]).startswith(f"{NAME}   later until ")
    said_before = []
    later_look.look(comms=None, say=said_before.append, now_s=t_before)
    assert not any("voice-package" in line for line in said_before)

    # On/after the date: it comes back as an idea by itself, and later_look sees it.
    assert ideas.later_until(st, now_s=t_after) is None
    after_find = finding.find("talk", now_s=t_after)
    assert after_find.hits[0].standing.startswith("idea:")
    after_list = listing.rounds(ideas=True, now="2027-01-16T00:00:00Z")
    assert listing.idea_line(after_list.rounds[0]).startswith(f"{NAME}   idea, person's")
    said_after = []
    later_look.look(comms=None, say=said_after.append, now_s=t_after)
    assert any(f"idea {NAME} is back" in line for line in said_after)


def test_a_note_on_a_put_off_idea_keeps_its_date(rounds, session, capsys):
    from moxi import times as moxi_times
    from moxi_rounds import finding

    open_idea()
    t_now = moxi_times.read_local("2027-01-10T12:00:00Z")
    t_before = moxi_times.read_local("2027-01-14T23:59:00Z")

    ideas.put_off(NAME, until="2027-01-15T00:00:00Z",
                  words_=ideas.Words("after the release", POINTER, typed=True),
                  by="an-agent", now_s=t_now)
    ideas.note(NAME, words_=ideas.Words("one more note", POINTER, typed=True),
               by="an-agent")

    st = folded(rounds)
    assert st.later is not None
    assert st.later.get("until") == "2027-01-15T00:00:00Z"
    assert ideas.later_until(st, now_s=t_before) == "2027-01-15T00:00:00Z"

    entries = dict(ideas.item(st))
    assert entries[ideas.ENTRY]["later_until"] == "2027-01-15T00:00:00Z"

    before_find = finding.find("talk", now_s=t_before)
    assert before_find.hits[0].standing.startswith("later, until ")
    before_list = listing.rounds(ideas=True, now="2027-01-14T23:59:00Z")
    assert listing.idea_line(before_list.rounds[0]).startswith(
        f"{NAME}   later until ")
