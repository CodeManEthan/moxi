"""A question's references: given when it is asked or added to it on record, each place
once and at most eight, kept by the fold, carried by adopt and move, and shown after its
origin wherever a question is listed."""

from __future__ import annotations

import json

import pytest

from moxi_rounds import (api, asking, export, index, log, moving, opening, options,
                         questions, ruling, showing, state)
from moxi_rounds.cli import main
from moxi_rounds.errors import BadArgument, Refused

A = "proj-a/a-round"
SAID = "Should search read archived notes too?"
SECTION = "file:design.md#rule"
FINDING = "file:b1-check.md#f2"
MESSAGE = "comms:4611686018427406018"
SESSION = "0a1b2c3d@2026-01-02T03:04Z"


@pytest.fixture
def rounds(tmp_path, add_project, capsys):
    """The rounds folder of the project `proj-a`, with the round `a-round` opened in it
    and its stage B1 declared."""
    add_project("proj-a", notes_root=tmp_path / "notes")
    opening.open_round(A, description="a placeholder round", by="planner", flow="fix")
    rounds_dir = tmp_path / "notes" / "rounds"
    log.append(log.round_log(rounds_dir / "a-round"), "stage.declared",
               {"id": "B1", "repo": "proj-a", "branch": "branch-b1"}, by="planner")
    capsys.readouterr()
    return rounds_dir


def ask(target=A, see=(), text=SAID, **more):
    more.setdefault("origin", "comms:11")
    return asking.ask(target, text, by="scout", see=see, **more)


def path_of(rounds, target=A):
    return (log.round_log(rounds / target.partition("/")[2]) if "/" in target
            else log.project_log(rounds))


def question(rounds, question_id="Q1", target=A):
    found = questions.find(state.fold(log.read(path_of(rounds, target))), question_id)
    assert found is not None
    return found


def logs(rounds):
    return {str(path.relative_to(rounds)): path.read_bytes()
            for path in sorted(rounds.rglob("*.jsonl"))}


# -- asking with references --------------------------------------------------------------

def test_a_question_is_asked_with_its_references_in_order(rounds, capsys):
    assert main(["ask", A, SAID, "--from", "comms:11", "--see", SECTION, "--see",
                 MESSAGE, "--see", SESSION]) == 0

    out = capsys.readouterr().out
    assert out.splitlines()[-3:] == [f"see: {SECTION}", f"see: {MESSAGE}",
                                     f"see: {SESSION}"]
    event = log.read(path_of(rounds))[-1]
    assert event["see"] == [SECTION, MESSAGE, SESSION]
    assert question(rounds).see == (SECTION, MESSAGE, SESSION)


def test_a_question_asked_with_none_has_no_see_in_its_record(rounds):
    ask()

    assert "see" not in log.read(path_of(rounds))[-1]
    assert question(rounds).see == ()


def test_two_references_to_one_place_count_once(rounds):
    asked = ask(see=[MESSAGE, SECTION, "comms:04611686018427406018", SECTION])

    assert asked.see == (MESSAGE, SECTION)
    assert log.read(path_of(rounds))[-1]["see"] == [MESSAGE, SECTION]


def test_a_reference_of_no_pointer_shape_is_refused_by_name(rounds, capsys):
    before = logs(rounds)

    assert main(["ask", A, SAID, "--from", "comms:11", "--see", "design.md",
                 "--see", "/abs/design.md#x"]) == 3
    err = capsys.readouterr().err
    assert "--see 'design.md' is not a pointer" in err
    assert "--see '/abs/design.md#x' is not a pointer" in err
    assert "file:<path in the round's folder>#<anchor>" in err
    assert logs(rounds) == before


def test_more_than_eight_references_are_refused_and_eight_are_kept(rounds):
    nine = [f"comms:{n}" for n in range(1, 10)]
    before = logs(rounds)

    with pytest.raises(Refused) as refused:
        ask(see=nine)
    assert "at most 8 references, and this would give it 9" in str(refused.value)
    assert logs(rounds) == before
    assert len(ask(see=[*nine[:8], "comms:01"]).see) == questions.SEE_MOST == 8


def test_a_projects_question_takes_references(rounds):
    asked = ask("proj-a", see=[MESSAGE])

    assert asked.id == "P1" and question(rounds, "P1", "proj-a").see == (MESSAGE,)


# -- adding references to a question on record -------------------------------------------

def test_references_are_added_to_a_question_on_record_only_where_new(rounds, capsys):
    ask(see=[SECTION])

    assert main(["ask", A, "Q1", "--see", "comms:11", "--see", SECTION, "--see",
                 FINDING]) == 0
    out = capsys.readouterr().out
    assert out.splitlines()[-3:] == [f"see: {SECTION}", "see: comms:11", f"see: {FINDING}"]
    event = log.read(path_of(rounds))[-1]
    assert (event["type"], event["id"], event["see"]) == (
        "question.changed", "Q1", ["comms:11", FINDING])
    found = question(rounds)
    assert found.see == (SECTION, "comms:11", FINDING)
    assert found.changes[-1].see == ("comms:11", FINDING)
    assert (found.state, found.blocks, found.options) == ("open", "all", ())


def test_references_every_one_of_which_is_there_write_nothing(rounds):
    ask(see=[SECTION, MESSAGE])
    before = logs(rounds)

    filled = options.fill(A, "Q1", see=["comms:04611686018427406018", SECTION],
                          by="helper")

    assert filled.event is None and logs(rounds) == before


def test_references_and_options_are_added_in_one_call(rounds):
    ask()

    options.fill(A, "Q1", options=["a=yes", "b=no"], see=[SECTION], by="helper")

    event = log.read(path_of(rounds))[-1]
    assert (event["options"], event["see"]) == ({"a": "yes", "b": "no"}, [SECTION])


def test_the_count_counts_the_references_a_question_has(rounds):
    ask(see=[f"comms:{n}" for n in range(1, 7)])
    before = logs(rounds)

    with pytest.raises(Refused) as refused:
        options.fill(A, "Q1", see=["comms:6", "comms:7", "comms:8", "comms:9"],
                     by="helper")
    assert "this would give it 9" in str(refused.value)
    assert logs(rounds) == before
    options.fill(A, "Q1", see=["comms:7", "comms:8"], by="helper")
    assert len(question(rounds).see) == 8


def test_a_parked_question_gains_references_and_a_ruled_one_is_refused(rounds, capsys):
    ask()
    ask(text="A second question?")
    ruling.rule(A, item="park:Q1", record="comms:12", by="planner")
    options.fill(A, "Q1", see=[SECTION], by="helper")
    assert question(rounds).see == (SECTION,)

    ruling.rule(A, item="Q2", text="No.", said="no", record="comms:13", by="planner")
    before = logs(rounds)
    assert main(["ask", A, "Q2", "--see", SECTION]) == 3
    assert "Q2 is ruled" in capsys.readouterr().err
    assert logs(rounds) == before


def test_a_bad_reference_to_a_question_on_record_is_refused(rounds, capsys):
    ask()

    assert main(["ask", A, "Q1", "--see", "B1"]) == 3
    assert "--see 'B1' is not a pointer" in capsys.readouterr().err


def test_see_is_refused_with_prepared_adopt_and_move(rounds, capsys, tmp_path):
    ask()
    ask("proj-a")
    for argv, said in (
            (["ask", A, "Q1", "--prepared", str(tmp_path / "a.md"), "--see", SECTION],
             "--see is not given with --prepared"),
            (["ask", A, "--adopt", "P1", "--see", SECTION],
             "--adopt carries a question as it is on record, and --see is not for it"),
            (["ask", "proj-a", "--move", f"{A}:Q1", "--see", SECTION],
             "--move carries a question as it is on record, and --see is not for it")):
        assert main(argv) == 2
        assert said in capsys.readouterr().err


def test_nothing_to_change_names_see(rounds):
    ask()

    with pytest.raises(BadArgument) as refused:
        options.fill(A, "Q1", by="helper")
    assert "--see PTR" in refused.value.fix


def test_help_says_how_references_are_given(capsys):
    assert main(["ask", "--help"]) == 0

    out = " ".join(capsys.readouterr().out.split())
    assert "--see PTR" in out
    assert f"at most {questions.SEE_MOST} in all" in out


# -- what keeps them ---------------------------------------------------------------------

def test_a_fold_reads_only_strings_and_each_place_once():
    held = state.fold([
        {"v": 1, "n": 1, "type": "question.asked", "actor": "scout",
         "at": "2026-01-02T03:04:05Z", "id": "Q1", "text": SAID, "from": "comms:11",
         "blocks": "all", "state": "open",
         "see": [SECTION, 7, None, SECTION, "comms:5"]},
        {"v": 1, "n": 2, "type": "question.changed", "actor": "helper",
         "at": "2026-01-02T03:04:06Z", "id": "Q1",
         "see": ["comms:05", MESSAGE, {"x": 1}]}])

    found = questions.find(held, "Q1")
    assert found.see == (SECTION, "comms:5", MESSAGE)
    assert found.changes[-1].see == (MESSAGE,)


def test_adopt_and_move_carry_the_references(rounds):
    ask("proj-a", see=[SECTION, MESSAGE])

    moving.adopt(A, "P1", by="curator")
    assert question(rounds, "Q1").see == (SECTION, MESSAGE)

    moving.move("proj-a", f"{A}:Q1", record="comms:20", by="planner")
    assert question(rounds, "P2", "proj-a").see == (SECTION, MESSAGE)


def test_the_index_body_lists_them_and_rows_are_derived_again():
    assert index.DERIVED == 34
    held = state.fold([
        {"v": 1, "n": 1, "type": "question.asked", "actor": "scout",
         "at": "2026-01-02T03:04:05Z", "id": "Q1", "text": SAID, "from": "comms:11",
         "blocks": "all", "state": "open", "see": [SECTION]},
        {"v": 1, "n": 2, "type": "question.asked", "actor": "scout",
         "at": "2026-01-02T03:04:05Z", "id": "Q2", "text": SAID, "from": "comms:11",
         "blocks": "all", "state": "open"}])

    bodies = dict(questions.waiting(held))
    assert bodies["Q1"]["see"] == [SECTION] and "see" not in bodies["Q2"]


# -- where they are shown ----------------------------------------------------------------

def test_show_gives_them_after_the_options(rounds, capsys):
    ask(see=[SECTION, MESSAGE], options=["a=yes", "b=no"])
    ask(text="A bare question?")

    assert main(["show", A]) == 0
    lines = capsys.readouterr().out.splitlines()
    at = lines.index("    option b: no")
    assert lines[at + 1:at + 3] == [f"    see: {SECTION}", f"    see: {MESSAGE}"]
    assert main(["show", A, "--json"]) == 0
    listed = json.loads(capsys.readouterr().out)["questions"]
    assert listed[0]["see"] == [SECTION, MESSAGE] and "see" not in listed[1]
    assert showing.show(A).state.questions[0].see == (SECTION, MESSAGE)


def test_the_export_gives_them_in_markdown_and_data(rounds, capsys):
    ask(see=[SECTION, MESSAGE])
    ask(text="A bare question?")

    entries = [entry.data() for entry in export.questions_of(A).entries]
    assert entries[0]["see"] == [SECTION, MESSAGE] and "see" not in entries[1]
    assert main(["list", A, "--questions"]) == 0
    lines = capsys.readouterr().out.splitlines()
    at = lines.index("- from: comms:11")
    assert lines[at + 1:at + 4] == ["- see:", f"  - {SECTION}", f"  - {MESSAGE}"]
    assert main(["list", A, "--questions", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["entries"][0]["see"] == [SECTION, MESSAGE]


def test_the_waiting_list_and_the_read_api_carry_them(rounds, capsys):
    ask(see=[SECTION])
    ask(text="A bare question?")

    assert main(["list", "--waiting", "--json"]) == 0
    listed = json.loads(capsys.readouterr().out)
    found = {one["id"]: one for one in listed["open"]}
    assert found["Q1"]["see"] == [SECTION] and "see" not in found["Q2"]
    assert [one.get("see") for one in api.questions(A)["entries"]] == [[SECTION], None]
    items = {one["id"]: one for one in api.operator_items()["open"]}
    assert (items["Q1"]["see"], items["Q2"]["see"]) == ([SECTION], [])
