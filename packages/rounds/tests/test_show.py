"""`moxi rounds show ROUND`: one round, its state and its records, as lines and as
data; a round that can't be read, one changed outside this machine, and a project."""

from __future__ import annotations

import json

import pytest
from moxi import cli, times as moxi_times

from moxi_rounds import (asking, dropping, index, leads, log, moving, numbers, opening,
                         options, paths, preparing, ruling, showing, state)
from moxi_rounds.cli import main
from moxi_rounds.errors import BadName, NoRound, Refused

A = "proj-a/a-round"
B = "proj-a/b-round"
SAID = "Do agent-read times follow the settings?"
OTHER = "Is the status line the place for usage?"
THIRD = "Does a parsed row keep its own format?"
ANSWER = "Prose follows the settings; parsed rows do not."
RULED = "Usage is not calculated in the status line; it may be shown there."

#: Times a second apart.
T1, T2, T3, T4, T5, T6, T7, T8 = (f"2026-01-02T03:04:0{second}Z"
                                  for second in range(1, 9))


def shown(at, *, seconds=False):
    return moxi_times.moment(at, show_seconds=seconds)


@pytest.fixture
def rounds(tmp_path, add_project, capsys):
    """The rounds folder of the project `proj-a`, with the rounds `a-round` and
    `b-round` opened in it at `T1`."""
    add_project("proj-a", notes_root=tmp_path / "notes")
    for name in (A, B):
        opening.open_round(name, description="a placeholder round", by="planner",
                           flow="fix", at=T1)
    capsys.readouterr()
    return tmp_path / "notes" / "rounds"

#: What the close of a `fix` round just opened waits for: each step, and a stage.
NONE = "a finished stage: the plan holds none"
OPENED_WAITS = ("step commission, ready", "step build, not-due", "step check, not-due",
                "step render, not-due", "step verify-build, not-due",
                "step fix, not-due", "step finish, not-due", NONE)


def ask(target=A, text=SAID, *, at=T2, by="scout", origin="comms:11", **more):
    return asking.ask(target, text, by=by, origin=origin, at=at, **more)


def rule(target=A, *, at, record="comms:12", **more):
    return ruling.rule(target, record=record, by="planner", at=at, **more)


def stage(rounds, stage_id, slug="a-round"):
    log.append(log.round_log(rounds / slug), "stage.declared",
               {"id": stage_id, "repo": "proj-a", "branch": f"branch-{stage_id.lower()}"},
               by="planner")


def printed(capsys, *argv):
    """What `moxi rounds show` prints for the arguments, having exited 0."""
    assert main(["show", *argv]) == 0
    return capsys.readouterr().out


def data(capsys, name=A):
    return json.loads(printed(capsys, name, "--json"))


def logs(rounds):
    """Every log under the rounds folder, with its bytes and the time it was last
    written."""
    return {str(path): (path.read_bytes(), path.stat().st_mtime_ns)
            for path in sorted(rounds.rglob("*.jsonl"))}


# -- a round and its records -------------------------------------------------------------

def test_a_round_just_opened_is_shown_with_what_it_is_for_and_its_flow(rounds, capsys):
    steps = showing.show(B).state.steps
    names = ", ".join(step["step"] for step in steps)

    assert printed(capsys, B) == f"""\
round {B}   open   flow fix ({names})
description: a placeholder round
lead: none
folder: {rounds / "b-round"}
step: commission, ready
close waits for: {'; '.join(OPENED_WAITS)}

builds: 0

waiting items: none

switches: none

decisions: none

questions: none

rulings: none

verdicts: none

repairs: none

history: 1 event
  1  {shown(T1, seconds=True)}  planner  round.opened
"""
    found = data(capsys, B)
    assert list(found) == ["name", "project", "slug", "folder", "notice", "status", "idea",
                           "ended", "description", "lead", "parent", "inherits",
                           "flow",
                           "steps", "checklist", "broken", "asked", "step", "close", "done_when",
                           "skips",
                           "stages", "on_hold", "step_workers", "step_claims",
                           "versions",
                           "standing", "trace", "threads",
                           "register_unreadable", "builder_queue_unread", "builds",
                           "waits", "later", "taken_in", "switches",
                           "decisions",
                           "questions",
                           "rulings", "verdicts", "repairs", "history"]
    assert {key: found[key] for key in list(found)[:30]} == {
        "name": B, "project": "proj-a", "slug": "b-round",
        "folder": str(rounds / "b-round"), "notice": None, "status": "open",
        "idea": None, "ended": None, "description": "a placeholder round", "lead": None,
        "parent": None,
        "inherits": [], "flow": "fix",
        "steps": steps, "checklist": None,
        "broken": None, "asked": None,
        "step": {"step": "commission", "stage": None, "state": "ready",
                 "waits": [], "questions": []},
        "close": {"waits": [*OPENED_WAITS]}, "done_when": None,
        "skips": [], "stages": [], "on_hold": [], "step_workers": [], "step_claims": [],
        "versions": [],
        "standing": "none", "trace": None, "threads": [],
        "register_unreadable": None}
    assert found["questions"] == found["rulings"] == []
    assert found["history"] == log.read(log.round_log(rounds / "b-round"))


def test_the_step_the_round_is_at_is_shown_with_what_it_waits_for(rounds, capsys):
    stage(rounds, "B1")
    ask(blocks="B1")
    held = {"reason": f"Q1 holds B1: {SAID}",
            "fix": f"moxi rounds rule {A} Q1 --text TEXT [--said SAID unless PTR is comms:<digits>] --record PTR"}
    assert data(capsys)["step"] == {
        "step": "commission", "stage": "B1", "state": "waiting", "waits": [held],
        "questions": []}
    assert printed(capsys, A).splitlines()[4:7] == [
        "step: commission of B1, waiting", f"  waits for: {held['reason']}",
        f"    fix: {held['fix']}"]


def test_a_round_that_has_ended_is_shown_at_no_step(rounds, capsys):
    dropping.drop(A, by="operator", record="comms:30", run_by="planner")
    assert data(capsys)["step"] is None
    assert not any(line.startswith("step:") for line in printed(capsys, A).splitlines())


def test_a_round_that_ended_before_its_clocks_were_kept_shows_them_from_its_log(
        rounds, capsys):
    path = log.round_log(rounds / "a-round")
    log.append(path, "round.dropped", {"by": "operator", "record": "comms:30",
                                       "numbers": {"folds": 0}}, by="planner", at=T3)
    before = logs(rounds)

    held = data(capsys)["ended"]["numbers"]

    assert held["folds"] == 0
    assert held["round_time_s"] == numbers._seconds(T3) - numbers._seconds(T1)
    assert held["longest_gap"]["since"] == T1 and held["longest_gap"]["until"] == T3
    assert "\n  time open: 2s, open to close" in printed(capsys, A)
    assert logs(rounds) == before


def test_questions_are_shown_by_state_each_with_who_asked_it_and_when(rounds, capsys):
    stage(rounds, "B1")
    ask(options=["a=prose yes, parsed rows no", "b=both follow the settings"])
    ask(text=OTHER, at=T3, by="critic", blocks="B1")
    ask(text=THIRD, at=T4, by="helper", origin="https://example.test/q")
    ask(text="Is a fourth one needed?", at=T5)
    rule(item="Q1", chose="a", at=T6)
    rule(item="park:Q2", until="B1", at=T6)
    rule(item="withdraw:Q4", at=T7)

    out = printed(capsys, A)

    assert f"""\
questions: 1 open, 1 parked, 1 ruled, 1 withdrawn
  Q3: {THIRD}
    from: https://example.test/q   blocks: all   state: open   by: helper   at: {shown(T4)}
  Q2: {OTHER}
    from: comms:11   blocks: B1   state: parked   by: critic   at: {shown(T3)}   \
until: B1   ruling: C2
  Q1: {SAID}
    from: comms:11   blocks: all   state: ruled   by: scout   at: {shown(T2)}   \
ruling: C1   chose: a
    option a: prose yes, parsed rows no
    option b: both follow the settings
  Q4: Is a fourth one needed?
    from: comms:11   blocks: all   state: withdrawn   by: scout   at: {shown(T5)}   \
ruling: C3
""" in out
    found = data(capsys)["questions"]
    assert [(one["id"], one["state"], one["by"], one["at"]) for one in found] == [
        ("Q1", "ruled", "scout", T2), ("Q2", "parked", "critic", T3),
        ("Q3", "open", "helper", T4), ("Q4", "withdrawn", "scout", T5)]
    assert found[0] == {
        "id": "Q1", "text": SAID, "from": "comms:11", "blocks": "all", "state": "ruled",
        "by": "scout", "at": T2,
        "options": [{"key": "a", "text": "prose yes, parsed rows no"},
                    {"key": "b", "text": "both follow the settings"}],
        "chose": "a", "ruling": "C1"}
    assert found[1]["until"] == "B1" and found[1]["blocks"] == ["B1"]
    # A bare question is shown bare.
    assert found[2] == {"id": "Q3", "text": THIRD, "from": "https://example.test/q",
                        "blocks": "all", "state": "open", "by": "helper", "at": T4}


def prepare(tmp_path, *keys, recommend="a", name="answer.md"):
    """Record an answer prepared for Q1 of A, with an option under each key."""
    lines = ['kind = "answer"', 'question = "Q1"', 'by = "builder-1"',
             'model = "a-model"', f'recommend = "{recommend}"', 'sure = "high"',
             'why = "prose is what a person reads."', 'flips = "a parsed row read aloud"',
             'read = ["comms:4611686018427394085"]']
    for key in keys:
        lines += ["[[option]]", f'key = "{key}"', f'costs = "the cost of {key}"',
                  'forecloses = "nothing"']
    path = tmp_path / name
    path.write_text("```toml rounds\n" + "\n".join(lines) + "\n```\n", encoding="utf-8")
    return preparing.prepare(A, "Q1", path, by="helper", at=T3)


def test_a_questions_newest_prepared_answer_is_shown_under_it(rounds, tmp_path, capsys):
    ask(options=["a=prose yes, parsed rows no", "b=both follow the settings"])
    prepare(tmp_path, "b", "a", recommend="b")

    out = printed(capsys, A)

    assert f"""\
  Q1: {SAID}
    from: comms:11   blocks: all   state: open   by: scout   at: {shown(T2)}
    option a: prose yes, parsed rows no
    option b: both follow the settings
    prepared by builder-1 (a-model, sure: high): recommends b. prose is what a person \
reads. Flips if: a parsed row read aloud.
      b: costs the cost of b; forecloses nothing
      a: costs the cost of a; forecloses nothing
""" in out
    [found] = data(capsys)["questions"]
    assert found["prepared"]["recommend"] == "b"
    assert found["prepared"]["current"] is True
    assert (found["prepared"]["actor"], found["prepared"]["at"]) == ("helper", T3)

    options.fill(A, "Q1", by="helper", retire=["b"], options=["c=neither does"])

    out = printed(capsys, A)
    assert "recommends b. prose is what a person reads. Flips if: a parsed row read " \
           "aloud.\n    prepared for other options\n" in out
    assert data(capsys)["questions"][0]["prepared"]["current"] is False


def test_a_parked_question_whose_wait_is_over_is_shown_open_with_its_parking(
        rounds, capsys):
    stage(rounds, "B1")
    ask()
    rule(item="park:Q1", until="B1", at=T3)
    log.append(log.round_log(rounds / "a-round"), "finish.done",
               {"stage": "B1", "tip": "1" * 40}, by="pilot")

    [found] = data(capsys)["questions"]
    assert (found["state"], found["recorded"], found["until"]) == (
        "open", "parked", "B1")
    out = printed(capsys, A)
    assert "questions: 1 open\n" in out
    assert "state: open   by: scout" in out
    assert "recorded as parked until B1, which has come" in out


def test_a_question_moved_away_is_shown_as_moved_with_where_it_went(rounds, capsys):
    ask()
    moving.move("proj-a", f"{A}:Q1", record="comms:20", by="planner")
    moving.adopt(B, "P1", by="curator")

    [left] = data(capsys)["questions"]
    assert (left["state"], left["moved_to"]) == ("moved", "P1")
    assert "state: moved   by: scout" in printed(capsys, A)
    [arrived] = data(capsys, B)["questions"]
    assert (arrived["state"], arrived["moved_from"], arrived["by"], arrived["at"]) == (
        "open", "P1", "scout", T2)
    assert "moved from: P1" in printed(capsys, B)


def test_rulings_are_shown_with_their_pointers_and_words(rounds, capsys):
    rule(text=RULED, said="the operator's words", at=T2, reason="it is only a display")
    rule(text=RULED + " Again.", said="the operator's words", at=T3, record="https://example.test/said")
    rule(text=RULED + " Thrice.", said="the operator's words", at=T5)

    assert f"""\
rulings: 3
  C1: {RULED}
    said: the operator's words
    record: comms:12   kind: substance   by: planner   at: {shown(T2)}   stages: all
    reason: it is only a display
  C2: {RULED} Again.
    said (typed): the operator's words
    record: https://example.test/said   kind: substance   by: planner   at: {shown(T3)}   stages: all
  C3: {RULED} Thrice.
    said: the operator's words
    record: comms:12   kind: substance   by: planner   at: {shown(T5)}   stages: all
""" in printed(capsys, A)
    found = data(capsys)["rulings"]
    assert [(one["id"], one["record"], one["said_from"]) for one in found] == [
        ("C1", "comms:12", "message"), ("C2", "https://example.test/said", "typed"),
        ("C3", "comms:12", "message")]
    assert found[0] == {
        "id": "C1", "text": RULED, "record": "comms:12",
        "reason": "it is only a display", "kind": "substance", "rules": None,
        "stages": "all", "chose": None, "by": "planner", "at": T2,
        "said": "the operator's words", "said_from": "message", "widens": [],
        "answers": None, "supersedes": None,
        "revokes": None, "replaced_by": None, "revoked_by": None, "tags": []}


def test_a_ruling_is_shown_with_the_operators_words_and_the_question_it_answers(
        rounds, capsys):
    ask(options=["a=prose yes, parsed rows no", "b=both follow the settings"])
    ask(text=OTHER, at=T3)
    rule(item="Q1", chose="a", at=T4)
    rule(item="Q2", text=ANSWER, said="Asked: Q2. Said: \"yes, and\nkeep it short\"",
         at=T5)

    assert f"""\
  C1: prose yes, parsed rows no
    answers Q1: {SAID}
    chose a: prose yes, parsed rows no
    record: comms:12   kind: substance   by: planner   at: {shown(T4)}   rules: Q1   chose: a   stages: all
  C2: {ANSWER}
    said: Asked: Q2. Said: "yes, and
      keep it short"
    answers Q2: {OTHER}
    record: comms:12""" in printed(capsys, A)
    found = data(capsys)["rulings"]
    assert [(one["said"], one["answers"]) for one in found] == [
        (None, {"id": "Q1", "text": SAID, "chose": "a",
                "line": "prose yes, parsed rows no"}),
        ('Asked: Q2. Said: "yes, and\nkeep it short"',
         {"id": "Q2", "text": OTHER, "chose": None, "line": None})]


def test_a_ruling_replaced_or_taken_back_says_by_which(rounds, capsys):
    rule(text=RULED, said="the operator's words", at=T2)
    rule(text=RULED + " Again.", said="the operator's words", at=T3, supersedes="C1")
    rule(item="revoke:C2", at=T4)

    found = data(capsys)["rulings"]
    assert [(one["id"], one["supersedes"], one["revokes"], one["replaced_by"],
             one["revoked_by"]) for one in found] == [
        ("C1", None, None, "C2", None), ("C2", "C1", None, None, "C3"),
        ("C3", None, "C2", None, None)]
    out = printed(capsys, A)
    assert "replaced by: C2" in out and "replaces: C1   taken back by: C3" in out
    assert "  C3: revoke:C2\n" in out and "takes back: C2" in out


def test_old_showing_records_stay_in_the_history_and_take_ids(rounds, capsys):
    ask()
    rule(item="Q1", text=ANSWER, said="the operator's words", at=T3)
    path = log.round_log(rounds / "a-round")
    log.append(path, "ruling.shown", {"ids": ["C1"], "record": "comms:20"},
               by="curator", at=T4)
    log.append(path, "ruling.recorded",
               {"id": "C2", "record": "comms:90", "kind": "process",
                "rules": f"readback={T3}"}, by="planner", at=T5)

    folded = state.fold(log.read(path))
    assert [one.rules for one in folded.rulings] == ["Q1", f"readback={T3}"]
    assert ruling.next_id("C", folded.rulings) == "C3"
    output = printed(capsys, A)
    assert f"C2: readback={T3}" in output
    assert "shown:" not in output and "not shown" not in output

    assert output.endswith(f"""\
history: 5 events
  1  {shown(T1, seconds=True)}  planner  round.opened
  2  {shown(T2, seconds=True)}  scout  question.asked  Q1
  3  {shown(T3, seconds=True)}  planner  ruling.recorded  C1
  4  {shown(T4, seconds=True)}  curator  ruling.shown  C1
  5  {shown(T5, seconds=True)}  planner  ruling.recorded  C2
""")
    assert data(capsys)["history"] == log.read(path)


def test_a_round_is_shown_alone(rounds, capsys):
    ask()
    ask(B, text=OTHER, at=T3)
    rule("proj-a", text=RULED, said="the operator's words", at=T4)

    found = data(capsys, B)
    assert [one["text"] for one in found["questions"]] == [OTHER]
    assert found["rulings"] == []


# -- what show leaves alone, and the index -----------------------------------------------

def test_showing_changes_no_byte_of_a_log(rounds, capsys):
    ask()
    rule(text=RULED, said="the operator's words", at=T3)
    before = logs(rounds)

    for argv in ([A], [A, "--json"], [B]):
        assert main(["show", *argv]) == 0

    assert logs(rounds) == before


def test_showing_brings_the_rounds_row_of_the_index_up_to_its_log(rounds, capsys):
    ask()
    log.append(log.round_log(rounds / "a-round"), "question.asked",
               {"id": "Q2", "text": OTHER, "from": "comms:13", "blocks": "all",
                "state": "open", "asked_by": "helper", "asked_at": T3}, by="helper")
    from moxi_rounds import folders
    home = folders.home("proj-a")
    assert index.disagreements([home]) != []

    assert [one["id"] for one in data(capsys)["questions"]] == ["Q1", "Q2"]

    assert index.disagreements([home]) == []


def test_a_round_is_shown_when_the_index_cant_be_written(rounds, capsys, monkeypatch):
    import sqlite3

    ask()
    expected = data(capsys)
    paths.index_file().unlink()

    def fails(*args, **more):
        raise sqlite3.OperationalError("the index can't be written")

    monkeypatch.setattr(index, "refresh", fails)

    assert data(capsys) == expected


# -- a round that can't be read, and one changed outside ---------------------------------

def test_a_round_that_cant_be_read_is_shown_as_unreadable_with_file_and_line(
        rounds, capsys):
    ask()
    rule(text=RULED, said="the operator's words", at=T3)
    file = log.round_log(rounds / "a-round")
    with file.open("ab") as fh:
        fh.write(b"not an event\n")

    out = printed(capsys, A)
    assert out.startswith(f"round {A}   unreadable\nfolder: {rounds / 'a-round'}\n"
                          f"{file} line 4 ")
    assert "  fix: " in out
    # Not as an empty round, and not as it was before.
    assert "questions" not in out and "history" not in out and SAID not in out

    found = data(capsys)
    assert set(found) == {"name", "project", "slug", "folder", "notice", "unreadable"}
    assert (found["unreadable"]["file"], found["unreadable"]["line"]) == (str(file), 4)
    assert found["unreadable"]["reason"] and found["unreadable"]["fix"]


#: What a round's log may hold in place of the event that opened it: nothing, and an
#: event of another kind.
NOT_OPENED = [b"", b'{"v":1,"n":1,"at":"2026-01-02T03:04:05Z","actor":"pilot",'
                   b'"type":"finish.done","stage":"B1","tip":"' + b"1" * 40 + b'"}\n']


def unopened(rounds, content, slug="c-round"):
    """A round's folder whose log holds `content` and opened no round. Returns the
    log."""
    (rounds / slug).mkdir(parents=True)
    file = log.round_log(rounds / slug)
    file.write_bytes(content)
    return file


@pytest.mark.parametrize("content", NOT_OPENED)
def test_a_log_that_opened_no_round_is_shown_as_unreadable_and_not_as_a_round(
        rounds, capsys, content):
    file = unopened(rounds, content)
    name = "proj-a/c-round"

    out = printed(capsys, name)
    assert out.startswith(f"round {name}   unreadable\nfolder: {rounds / 'c-round'}\n"
                          f"{file} line 1 ")
    assert "None" not in out and "description" not in out
    assert "remove the file" in out and "restore this file" in out
    found = data(capsys, name)
    assert set(found) == {"name", "project", "slug", "folder", "notice", "unreadable"}
    assert (found["unreadable"]["file"], found["unreadable"]["line"]) == (str(file), 1)


@pytest.mark.parametrize("content", NOT_OPENED)
def test_no_verb_writes_to_a_log_that_opened_no_round(rounds, capsys, content):
    file = unopened(rounds, content)

    assert main(["ask", "proj-a/c-round", SAID, "--from", "comms:11",
                 "--as", "scout"]) == 3
    assert f"{file} line 1 " in capsys.readouterr().err
    assert main(["open", "proj-a/c-round", "--description", "a placeholder round",
                 "--as", "planner"]) == 3
    assert "already there" in capsys.readouterr().err
    assert file.read_bytes() == content
    assert sorted(path.name for path in file.parent.iterdir()) == ["round.jsonl"]


def test_a_round_whose_numbers_skip_one_is_shown_as_unreadable(rounds, capsys):
    file = log.round_log(rounds / "a-round")
    first = file.read_bytes()
    file.write_bytes(first + first.replace(b'"n":1', b'"n":3'))

    assert f"round {A}   unreadable\n" in printed(capsys, A)
    assert data(capsys)["unreadable"]["line"] == 2


def test_a_log_changed_outside_this_machine_is_shown_with_the_notice(rounds, capsys):
    ask()
    assert data(capsys)["notice"] is None
    file = log.round_log(rounds / "a-round")
    seen = index.read("proj-a", rounds, "a-round")
    assert seen.notice is None
    file.write_bytes(file.read_bytes().replace(b"a placeholder round",
                                               b"another placeholder"))

    found = data(capsys)
    notice = found["notice"]
    assert notice.startswith("log changed outside this machine since ")
    assert found["description"] == "another placeholder"
    assert notice in printed(capsys, A).splitlines()
    # It stays through every showing, until the next write here.
    assert data(capsys)["notice"] == notice
    ask(text=OTHER, at=T3)
    assert data(capsys)["notice"] is None


def test_with_the_projects_log_unreadable_the_error_is_said_without_showing(
        rounds, capsys):
    rule(text=RULED, said="the operator's words", at=T2)
    rule(text=RULED + " Again.", said="the operator's words", at=T3)
    with log.project_log(rounds).open("ab") as fh:
        fh.write(b"not an event\n")

    found = data(capsys)
    assert str(log.project_log(rounds)) in found["register_unreadable"]
    out = printed(capsys, A)
    assert "the project's log cannot be read, so its standing rulings and " in out
    assert "shown:" not in out and "not shown" not in out


# -- what is not shown -------------------------------------------------------------------

def test_a_project_is_not_shown_and_the_refusal_names_the_listing(rounds, capsys):
    assert main(["show", "proj-a"]) == 3
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "run: moxi rounds list proj-a" in captured.err
    with pytest.raises(Refused):
        showing.show("proj-a")


def test_a_round_never_opened_and_a_project_not_known_are_refused(rounds, capsys):
    assert main(["show", "proj-a/no-round"]) == 3
    assert "moxi rounds open proj-a/no-round" in capsys.readouterr().err
    assert main(["show", "proj-z/a-round"]) == 3
    assert "proj-z" in capsys.readouterr().err
    with pytest.raises(NoRound):
        showing.show("proj-a/no-round")


@pytest.mark.parametrize("argv", [
    [], ["proj-a/A-Round"], ["proj-a/a-round/more"], [""], [A, B], [A, "--waiting"],
    [A, "--questions"]])
def test_a_showing_that_cant_be_read_is_a_usage_error(rounds, capsys, argv):
    assert main(["show", *argv]) == 2
    assert capsys.readouterr().out == ""


def test_a_name_that_is_no_rounds_is_a_bad_name(rounds):
    with pytest.raises(BadName):
        showing.show("proj-a/A-Round")


def test_the_core_command_runs_show(rounds, capsys):
    assert cli.main(["rounds", "show", A, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["name"] == A


def test_help_says_what_show_does(capsys):
    assert main(["show", "--help"]) == 0

    said = " ".join(capsys.readouterr().out.split())
    for part in ("ROUND", "--json", "Show one round", "listed with list"):
        assert part in said


# -- the lead ----------------------------------------------------------------------------

def set_project_lead(name):
    assert cli.main(["projects", "set", "proj-a", "--lead", name]) == 0


def test_a_round_with_a_lead_of_its_own_is_shown_with_it(rounds, capsys):
    leads.mark(A, "atlas-lead", by="planner")

    assert data(capsys)["lead"] == {"name": "atlas-lead", "from": "round"}
    lines = printed(capsys, A).splitlines()
    assert lines[1:3] == ["description: a placeholder round", "lead: atlas-lead"]
    assert lines[-1].startswith("  2  ")
    assert lines[-1].endswith("  planner  lead.changed  none to atlas-lead")


def test_a_round_with_none_of_its_own_is_shown_with_its_projects(rounds, capsys):
    set_project_lead("kestrel")
    capsys.readouterr()

    assert data(capsys)["lead"] == {"name": "kestrel", "from": "project"}
    assert printed(capsys, A).splitlines()[2] == (
        f"lead: kestrel (the project's; moxi rounds mark {A} --lead NAME records the "
        "round's own)")


def test_a_round_with_neither_is_shown_with_no_lead(rounds, capsys):
    assert data(capsys)["lead"] is None
    assert printed(capsys, A).splitlines()[2] == "lead: none"


def test_a_change_of_lead_names_the_one_before_in_the_history(rounds, capsys):
    leads.mark(A, "atlas-lead", by="planner")
    leads.mark(A, "kestrel", by="planner")

    assert printed(capsys, A).splitlines()[-1].endswith(
        "planner  lead.changed  atlas-lead to kestrel")


# -- a build's level ---------------------------------------------------------------------

#: Each shipped level's `as_set`, and those of a few others, as a level line records it.
AS_SET = {
    "critical": {"runs": "alone", "lands_while_paused": True, "side": "before"},
    "priority": {"runs": "batched", "lands_while_paused": False, "side": "before"},
    "normal": {"runs": "batched", "lands_while_paused": False, "side": "plain"},
    "low": {"runs": "batched", "lands_while_paused": False, "side": "after"},
    "parked": {"runs": "never", "lands_while_paused": False, "side": "after"},
    "hotfix": {"runs": "batched", "lands_while_paused": False, "side": "before"},
    "now": {"runs": "alone", "lands_while_paused": True, "side": "before"},
    "usual": {"runs": "batched", "lands_while_paused": False, "side": "plain"},
    "shelved": {"runs": "never", "lands_while_paused": False, "side": "after"},
}
#: Levels of other names: `now` runs alone, `usual` is plain, `shelved` never runs.
RENAMED = """
[levels.now]
order = 1
runs = "alone"
lands_while_paused = true
[levels.soon]
order = 2
runs = "batched"
[levels.usual]
order = 3
runs = "batched"
plain = true
[levels.shelved]
order = 4
runs = "never"
[kinds.any]
level = "usual"
"""
LEVEL_PTR = "comms:31"
STAGES = ("B1", "B2", "B3", "B4", "B5", "B6")


@pytest.fixture
def leveled(git_repo, tmp_path, capsys):
    """`leveled(*kinds)`: the round A, of flow full, in a project that is a real git repo,
    its design planning B1 to B6, each commissioned; a stage named in `kinds` with the
    kind given. Returns the round's folder."""
    import design_kit

    from moxi_rounds import commissioning, freezing

    assert cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--notes-root",
                     str(tmp_path / "notes")]) == 0

    def make(**kinds: str):
        opening.open_round(A, description="a placeholder round", by="planner",
                           flow="full")
        round_dir = tmp_path / "notes" / "rounds" / "a-round"
        rows = "\n".join(f'[[stage]]\nid = "{one}"\nrepo = "proj-a"\nbranch = "w-{one}"\n'
                         'done_when = "tests"\nafter = []\nwhy = "it lands on its own"'
                         for one in STAGES)
        (round_dir / "design.md").write_text(design_kit.with_rows(
            design_kit.with_round_line(f"# A design\n\n```toml rounds\n{rows}\n```\n")),
            encoding="utf-8")
        freezing.freeze(A, by="scout")
        ruling.rule(A, item="skip:verify-design", record="comms:1", by="planner")
        for one in STAGES:
            commissioning.commission(A, one, builder="coder", by="planner",
                                     **({"kind": kinds[one]} if one in kinds else {}))
        capsys.readouterr()
        return round_dir

    return make


def set_level(round_dir, stage_id, name, *, kind=None, rank=0, by="lead", **more):
    """A `build.level` line of the stage's open build, as a mark writes it."""
    fields = {"stage": stage_id, "level": name, "as_set": dict(AS_SET[name]), "rank": rank,
              "by": by, **({} if kind is None else {"kind": kind}), **more}
    log.append(log.round_log(round_dir), "build.level", fields, by=by)


def block_of(text: str, stage_id: str) -> list[str]:
    """The lines of the stage's build in `show`'s text, its own line first."""
    lines = text.splitlines()
    start = next(n for n, line in enumerate(lines) if line.startswith(f"  {stage_id}: "))
    end = next((n for n, line in enumerate(lines[start + 1:], start + 1)
                if not line.startswith("    ")), len(lines))
    return lines[start:end]


def no_launcher(monkeypatch):
    from test_queue_read import stand_in

    return stand_in(monkeypatch, installed=False)


NEW = ("    level:", "    release:", "      changed by", "    merge queue:",
       "    builder queue:")


def test_a_plain_build_and_one_of_kind_work_at_the_plain_level_show_as_before(
        leveled, capsys, monkeypatch):
    no_launcher(monkeypatch)
    round_dir = leveled(B2="work")
    before = {one: block_of(printed(capsys, A), one) for one in ("B1", "B2")}
    set_level(round_dir, "B3", "critical", kind="red-main", rank=2)
    text = printed(capsys, A)
    for one in ("B1", "B2"):
        assert block_of(text, one) == before[one]
        assert not any(line.startswith(NEW) for line in block_of(text, one))
    found = {one["stage"]: one for one in data(capsys)["builds"]}
    assert found["B1"]["level"] is None
    assert found["B2"]["level"]["level"] == "normal" and found["B2"]["level"]["plain"]
    assert found["B2"]["level_changes"] == []


def test_each_level_shows_its_words_its_agreement_and_what_releases_it(
        leveled, capsys, monkeypatch):
    no_launcher(monkeypatch)
    round_dir = leveled()
    set_level(round_dir, "B1", "critical", kind="red-main", rank=2, agreed="C7")
    log.append(log.round_log(round_dir), "question.asked", {
        "id": "Q1", "text": "Should it run critical work?", "from": "comms:2",
        "blocks": "none", "state": "open", "asked_by": "lead", "asked_at": T2,
        "options": {"a": "Yes", "b": "No"}, "tags": ["urgency"],
        "about": "level:critical"}, by="lead")
    set_level(round_dir, "B2", "priority", kind="ruled", asked="Q1")
    set_level(round_dir, "B3", "hotfix", kind="red-main")
    set_level(round_dir, "B4", "parked", kind="backlog")
    log.append(log.round_log(round_dir), "queue.urgent", {"stage": "B5", "by": "coder"},
               by="coder")
    log.append(log.round_log(round_dir), "queue.join",
               {"stage": "B5", "tip": "a" * 40, "urgent": True}, by="coder")
    log.append(log.round_log(round_dir), "build.level", {
        "stage": "B6", "level": "low", "rank": 0, "by": "lead",
        "as_set": {"runs": "alone", "lands_while_paused": False, "side": "before"}},
        by="lead")
    text = printed(capsys, A)
    assert block_of(text, "B1")[3] == "    level: critical (kind red-main, rank 2), agreed: C7"
    assert "    level: priority (kind ruled), asked the user as Q1" in block_of(text, "B2")
    assert ("    level: hotfix (kind red-main), no longer configured; kept as set: "
            "batched, before normal") in block_of(text, "B3")
    assert ("    level: low, now declares other values; kept as set: alone, before "
            "normal") in block_of(text, "B6")
    four = block_of(text, "B4")
    at = four.index("    level: parked (kind backlog)")
    assert four[at + 1] == f"    release: moxi rounds mark {A} B4 --level LEVEL --reason TEXT"
    five = block_of(text, "B5")
    assert "    level: urgent (marked before levels)" in five
    assert any(line.startswith("    queue: ") and line.endswith("(marked urgent by coder)")
               for line in five)
    found = {one["stage"]: one for one in data(capsys)["builds"]}
    assert found["B1"]["level"] == {
        "level": "critical", "kind": "red-main", "rank": 2,
        "as_set": AS_SET["critical"], "configured": True, "agreed": "C7", "asked": None,
        "old_urgent": False, "kept": None, "plain": False, "release": None}
    assert found["B2"]["level"]["asked"] == "Q1"
    assert found["B3"]["level"]["configured"] is False
    assert (found["B5"]["level"]["level"], found["B5"]["level"]["old_urgent"]) == (None, True)
    # The history says each level line.
    assert any(line.endswith("build.level  B1: critical (kind red-main, rank 2)")
               for line in text.splitlines())


def test_each_change_shows_oldest_first_and_a_build_lowered_to_plain_says_why(
        leveled, capsys, monkeypatch):
    no_launcher(monkeypatch)
    round_dir = leveled(B1="work")
    set_level(round_dir, "B1", "priority", kind="ruled", reason="the operator ruled it",
              record=LEVEL_PTR)
    set_level(round_dir, "B1", "normal", kind="work", reason="the hurry passed",
              agreed="C9")
    events = [one for one in log.read(log.round_log(round_dir))
              if one["type"] == "build.level"]
    block = block_of(printed(capsys, A), "B1")
    at = block.index("    level: normal (kind work), agreed: C9")
    assert block[at + 1:at + 3] == [
        f"      changed by lead at {shown(events[1]['at'])} to priority (kind ruled): "
        f"the operator ruled it, record {LEVEL_PTR}",
        f"      changed by lead at {shown(events[2]['at'])} to normal (kind work): the "
        "hurry passed, agreed: C9"]
    history = [line for line in printed(capsys, A).splitlines()
               if "  build.level  " in line]
    # A plain line keeps the history's words from before levels: the stage alone.
    assert history[0].endswith("build.level  B1")
    assert history[1].endswith(
        f"build.level  B1: priority (kind ruled), reason the operator ruled it, record "
        f"{LEVEL_PTR}")
    assert history[2].endswith("build.level  B1")
    found = {one["stage"]: one for one in data(capsys)["builds"]}["B1"]
    assert [(one["level"], one["reason"]) for one in found["level_changes"]] == [
        ("priority", "the operator ruled it"), ("normal", "the hurry passed")]


def test_levels_of_other_names_and_a_plain_build_with_a_rank(
        leveled, capsys, monkeypatch, write_config):
    no_launcher(monkeypatch)
    write_config(RENAMED)
    round_dir = leveled()
    set_level(round_dir, "B1", "now", kind="red-main")
    set_level(round_dir, "B2", "usual", rank=2)
    set_level(round_dir, "B3", "usual")
    set_level(round_dir, "B4", "shelved")
    text = printed(capsys, A)
    assert "    level: now (kind red-main)" in block_of(text, "B1")
    assert "    level: usual (rank 2)" in block_of(text, "B2")
    # Set to the plain level from none: a change, so it says why.
    assert "    level: usual" in block_of(text, "B3")
    four = block_of(text, "B4")
    assert four[four.index("    level: shelved") + 1].startswith("    release: ")


def queued(*events: dict) -> None:
    from moxi_rounds import queue_file

    for event in events:
        queue_file.append("proj-a", event)


def member(stage_id, level=None, *, rank=0, urgent=False, **as_set) -> dict:
    from moxi_rounds import queue_file

    event = {"event": queue_file.JOIN, "round": A, "stage": stage_id, "tip": "a" * 40,
             "urgent": urgent}
    if level is not None:
        event.update(level=level, as_set={**AS_SET[level], **as_set}, rank=rank)
    return event


def test_the_merge_queue_line_says_the_reading_the_queue_acts_on_where_it_differs(
        leveled, capsys, monkeypatch):
    from moxi_rounds import queue_file

    no_launcher(monkeypatch)
    round_dir = leveled()
    for one in ("B1", "B2", "B3", "B4", "B5"):
        set_level(round_dir, one, "priority", kind="ruled", rank=1 if one == "B4" else 0)
    set_level(round_dir, "B6", "low")
    queued(member("B1"),
           {"event": queue_file.BATCH, "state": queue_file.BUILT, "id": "abc-7", "n": 7,
            "main": "m" * 40, "branch": "q", "candidate": "c" * 40,
            "members": [{"round": A, "stage": "B1", "tip": "a" * 40}]},
           {"event": queue_file.LEVEL, "round": A, "stage": "B1", "level": "priority",
            "as_set": AS_SET["priority"], "rank": 0},
           member("B2", urgent=True), member("B3", "priority", keeps_urgent_place=True),
           member("B4"), member("B5", "priority"), member("B6", "low"))
    text = printed(capsys, A)
    said = {one: [line for line in block_of(text, one) if line.startswith("    merge queue")]
            for one in STAGES}
    assert said == {
        "B1": ["    merge queue: in batch abc-7 at normal until it ends"],
        "B2": ["    merge queue: takes it as urgent, marked before levels"],
        "B3": ["    merge queue: keeps the urgent place it had before levels"],
        "B4": ["    merge queue: takes it at normal"],
        "B5": [], "B6": []}


def test_a_plain_build_says_the_merge_queue_line_where_the_queue_holds_it_otherwise(
        leveled, capsys, monkeypatch):
    no_launcher(monkeypatch)
    leveled()
    queued(member("B1", urgent=True), member("B2", "priority"), member("B3"))
    text = printed(capsys, A)
    said = {one: [line for line in block_of(text, one)
                  if line.startswith(("    level:", "    merge queue"))]
            for one in ("B1", "B2", "B3", "B4")}
    assert said == {
        "B1": ["    merge queue: takes it as urgent, marked before levels"],
        "B2": ["    merge queue: takes it at priority"],
        "B3": [], "B4": []}


def test_a_queue_file_that_cant_be_read_is_said_on_its_builds_and_the_rest_shows(
        leveled, capsys, monkeypatch):
    from moxi_rounds import queue_file

    no_launcher(monkeypatch)
    round_dir = leveled()
    set_level(round_dir, "B1", "priority")
    path = queue_file.queue_file("proj-a")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("not json\n", encoding="utf-8")
    text = printed(capsys, A)
    (line,) = [one for one in block_of(text, "B1") if one.startswith("    merge queue")]
    assert line.startswith("    merge queue: not read (")
    assert not any(one.startswith("    merge queue") for one in block_of(text, "B2"))
    assert [one for one in text.splitlines()
            if not one.startswith("usual usage ")][-1].startswith("  ")


def test_each_tied_launcher_job_says_the_level_the_launcher_walks_it_at(
        leveled, capsys, monkeypatch):
    from test_queue_read import Launcher, job, stand_in

    round_dir = leveled()
    for one in ("B1", "B2", "B3"):
        set_level(round_dir, one, "critical", kind="red-main")
    stand_in(monkeypatch, Launcher([
        job("j-1", name=A, stage="B1", level="critical"),
        job("j-2", name=A, stage="B2"),
        job("j-3", name=A, stage="B3", level=None),
        job("j-4", name=A, stage="B4", level="normal"),
        job("j-5", name=A, stage="B5", level="priority"),
        job("j-6", name=A, stage="B6", state="done", ended_at=T2, level="critical")]))
    text = printed(capsys, A)
    said = {one: [line for line in block_of(text, one) if "builder queue" in line]
            for one in STAGES}
    assert said == {
        "B1": ["    builder queue: job j-1 (build) running, at critical"],
        "B2": ["    builder queue: job j-2 (build) running; walks it without levels"],
        "B3": ["    builder queue: job j-3 (build) running; the launcher gives it no level"],
        "B4": ["    builder queue: job j-4 (build) running"],
        "B5": ["    builder queue: job j-5 (build) running, at priority"],
        "B6": []}
    assert "builder queue: not read" not in text


@pytest.mark.parametrize(("how", "line"), [
    ("none", None),
    ("old", "builder queue: not read (the launcher can't be read: it is older than "
            "interface 7)"),
    ("busy", "builder queue: not read (the launcher can't be read: the launch log is "
             "busy)")])
def test_a_launcher_that_cant_be_read_is_one_line_after_the_builds(
        leveled, capsys, monkeypatch, how, line):
    from test_queue_read import Busy, Launcher, stand_in

    leveled()
    if how == "none":
        stand_in(monkeypatch, installed=False)
    elif how == "old":
        stand_in(monkeypatch, old="")
    else:
        stand_in(monkeypatch, Launcher(fails=Busy("the launch log is busy")))
    lines = printed(capsys, A).splitlines()
    found = [one for one in lines if "builder queue" in one]
    assert found == ([] if line is None else [line])
    if line is not None:
        at = lines.index(line)
        assert lines[at - 1].startswith("    ") and lines[at + 1] == ""
    unread = data(capsys)["builder_queue_unread"]
    assert unread == ("the launcher is not installed" if how == "none"
                      else line[len("builder queue: not read ("):-1])


def test_data_without_the_flag_reads_neither_queue(leveled, monkeypatch):
    from moxi_rounds import queue_file, queue_read

    round_dir = leveled()
    set_level(round_dir, "B1", "critical")

    def refused(*_args, **_kwargs):
        raise AssertionError("a queue was read")

    monkeypatch.setattr(queue_file, "read", refused)
    monkeypatch.setattr(queue_read, "read", refused)
    found = showing.data(showing.show(A))
    assert found["builder_queue_unread"] is None
    assert all(one["merge_queue"] is None and one["jobs"] is None
               for one in found["builds"])
    assert found["builds"][0]["level"]["level"] == "critical"
    assert "builder queue" not in showing.as_text(showing.show(A))


def test_one_read_of_each_queue_and_none_for_a_round_with_no_open_build(
        leveled, capsys, monkeypatch):
    from moxi_rounds import queue_file, queue_read
    from test_queue_read import stand_in

    stand_in(monkeypatch)
    leveled()
    opening.open_round(B, description="a placeholder round", by="planner", flow="fix")
    reads = {"queue": 0, "launcher": 0}
    real_queue, real_launcher = queue_file.read, queue_read.read

    def queue_read_counted(*args, **kwargs):
        reads["queue"] += 1
        return real_queue(*args, **kwargs)

    def launcher_counted(*args, **kwargs):
        reads["launcher"] += 1
        return real_launcher(*args, **kwargs)

    monkeypatch.setattr(queue_file, "read", queue_read_counted)
    monkeypatch.setattr(queue_read, "read", launcher_counted)
    printed(capsys, A)
    assert reads == {"queue": 1, "launcher": 1}
    reads.update(queue=0, launcher=0)
    printed(capsys, B)
    assert reads == {"queue": 0, "launcher": 0}

