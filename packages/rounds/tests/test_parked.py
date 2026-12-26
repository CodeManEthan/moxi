"""Parked: the mark that a stage, or every stage of a project, waits on purpose; whose
mark wins, what ends a park, and the pointer every one of them carries."""

from __future__ import annotations

import json
import re
import shlex

import design_kit
import pytest

from moxi_rounds import (commissioning, freezing, index, listing, log, marking, notices,
                         on_hold, opening, parked, ruling, state)
from moxi_rounds.cli import main

ROUND = "proj-a/a-round"
LATER = "proj-a/b-round"
OTHER = "proj-b/c-round"
PTR = "comms:12"
NEXT = "comms:13"
PROJECT_PTR = "comms:40"


@pytest.fixture
def rounds(tmp_path, add_project, capsys):
    """The rounds folder of the project `proj-a`, with `a-round` opened in it and its
    stages B1 and B2 declared; `proj-b` has a round of its own."""
    add_project("proj-a", notes_root=tmp_path / "notes")
    add_project("proj-b", notes_root=tmp_path / "notes-b")
    rounds_dir = tmp_path / "notes" / "rounds"
    opened(ROUND)
    for stage in ("B1", "B2"):
        declare(rounds_dir / "a-round", stage)
    opened(OTHER)
    declare(tmp_path / "notes-b" / "rounds" / "c-round", "B1")
    capsys.readouterr()
    return rounds_dir


def opened(name):
    opening.open_round(name, description="a placeholder round", by="planner", flow="fix")


def declare(round_dir, stage):
    log.append(log.round_log(round_dir), "stage.declared",
               {"id": stage, "repo": "proj-a", "branch": f"branch-{stage.lower()}"},
               by="planner")


def mark(*argv, record=PTR, code=0):
    assert main(["mark", *argv, *([] if record is None else ["--record", record]),
                 "--as", "planner"]) == code


def folded(path):
    return state.fold(log.read(path)) if path.exists() else state.State()


def held(rounds_dir, stage, slug="a-round"):
    """The hold `stage` is under as `(whose, record)`, or None, read from the two logs;
    the index has to say the same."""
    found = parked.of(folded(log.round_log(rounds_dir / slug)),
                       folded(log.project_log(rounds_dir)), stage)
    project = rounds_dir.parent.name.replace("notes-b", "proj-b").replace("notes", "proj-a")
    listed = {one["stage"]: one for one in parked.listed(
        index.read(project, rounds_dir, slug), index.read(project, rounds_dir))}
    if found is None:
        assert stage not in listed
        return None
    assert listed[stage] == {"stage": stage, **found.data()}
    return found.whose, found.record


# -- whose mark wins ---------------------------------------------------------------------

def test_a_stage_is_parked_and_released_with_the_pointer_each_names(rounds, capsys):
    mark(ROUND, "B1", "--park")

    assert held(rounds, "B1") == ("stage", PTR)
    assert held(rounds, "B2") is None
    assert capsys.readouterr().out == f"{ROUND} B1   parked   record: {PTR}\n"
    event = log.read(log.round_log(rounds / "a-round"))[-1]
    assert {key: event[key] for key in event if key not in ("v", "n", "at")} == {
        "actor": "planner", "type": "stage.parked", "stage": "B1", "state": "parked",
        "record": PTR}

    mark(ROUND, "B1", "--release", record=NEXT)

    assert held(rounds, "B1") is None
    assert capsys.readouterr().out == f"{ROUND} B1   released   record: {NEXT}\n"


def test_a_projects_hold_covers_every_stage_of_it_the_ones_added_later_too(
        rounds, tmp_path, capsys):
    mark("proj-a", "--park", record=PROJECT_PTR)
    assert capsys.readouterr().out == (
        "proj-a   parked, every stage with no mark of its own   "
        f"record: {PROJECT_PTR}\n")

    declare(rounds / "a-round", "B3")
    opened(LATER)
    declare(rounds / "b-round", "B1")

    for stage in ("B1", "B2", "B3"):
        assert held(rounds, stage) == ("project", PROJECT_PTR)
    assert held(rounds, "B1", "b-round") == ("project", PROJECT_PTR)
    # Another project's stages are not under it.
    assert held(tmp_path / "notes-b" / "rounds", "B1", "c-round") is None
    event = log.read(log.project_log(rounds))[-1]
    assert (event["type"], event["state"], event["record"]) == (
        "stage.parked", "parked", PROJECT_PTR)
    assert "stage" not in event


def test_a_stage_released_by_name_is_out_and_stays_out_when_the_project_is_held_again(
        rounds):
    mark("proj-a", "--park", record=PROJECT_PTR)
    mark(ROUND, "B1", "--release")
    assert held(rounds, "B1") is None
    assert held(rounds, "B2") == ("project", PROJECT_PTR)

    mark("proj-a", "--release", record=NEXT)
    mark("proj-a", "--park", record="comms:41")

    assert held(rounds, "B1") is None
    assert held(rounds, "B2") == ("project", "comms:41")


@pytest.mark.parametrize("project_first", [True, False])
@pytest.mark.parametrize(("own", "project", "expected"), [
    ("--park", "--park", ("stage", PTR)), ("--park", "--release", ("stage", PTR)),
    ("--release", "--park", None), ("--release", "--release", None)])
def test_a_stages_own_mark_wins_over_its_projects_whichever_came_first(
        rounds, project_first, own, project, expected):
    marks = [((ROUND, "B1", own), PTR), (("proj-a", project), PROJECT_PTR)]
    for argv, record in reversed(marks) if project_first else marks:
        mark(*argv, record=record)

    assert held(rounds, "B1") == expected
    assert held(rounds, "B2") == (("project", PROJECT_PTR) if project == "--park"
                                  else None)


def test_a_project_is_parked_by_its_own_mark_alone_also_with_no_stage_to_cover(
        rounds, tmp_path, capsys):
    def said():
        listed = {one.name: one.is_project_parked for one in listing.rounds().rounds}
        for name, project, rounds_dir in (
                (ROUND, "proj-a", rounds),
                (OTHER, "proj-b", tmp_path / "notes-b" / "rounds")):
            assert parked.is_project_parked(index.read(project, rounds_dir)) == listed[name]
        return listed

    assert said() == {ROUND: False, OTHER: False}
    mark(ROUND, "B1", "--park")
    mark(ROUND, "B2", "--park")
    assert said() == {ROUND: False, OTHER: False}

    mark("proj-a", "--park", record=PROJECT_PTR)
    opened(LATER)
    assert said() == {ROUND: True, LATER: True, OTHER: False}
    # The round with no stage has nothing listed as parked, and no field says it.
    [later] = [one for one in listing.rounds().rounds if one.name == LATER]
    assert later.on_hold == () and "is_project_parked" not in later.data()

    mark("proj-a", "--release", record=NEXT)
    assert said() == {ROUND: False, LATER: False, OTHER: False}


def test_a_release_of_the_project_ends_its_hold(rounds):
    mark("proj-a", "--park", record=PROJECT_PTR)
    mark("proj-a", "--release", record=NEXT)

    assert held(rounds, "B1") is None and held(rounds, "B2") is None


def test_a_mark_that_stands_already_writes_nothing_and_a_new_pointer_is_kept(
        rounds, capsys):
    mark(ROUND, "B1", "--park")
    before = log.round_log(rounds / "a-round").read_bytes()
    capsys.readouterr()

    mark(ROUND, "B1", "--park")

    assert log.round_log(rounds / "a-round").read_bytes() == before
    assert capsys.readouterr().out.endswith("(marked so already: nothing was written)\n")
    mark(ROUND, "B1", "--park", record=NEXT)
    assert held(rounds, "B1") == ("stage", NEXT)


# -- a commission ------------------------------------------------------------------------

@pytest.fixture
def built(git_repo, tmp_path, capsys):
    """The round's folder, its project a real git repo and its stages B1 and B2 planned,
    so a stage can be commissioned."""
    from moxi import cli

    assert cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--notes-root",
                     str(tmp_path / "notes")]) == 0
    opening.open_round(ROUND, description="a placeholder round", by="planner",
                       flow="full")
    round_dir = tmp_path / "notes" / "rounds" / "a-round"
    rows = "\n".join(f'[[stage]]\nid = "{stage}"\nrepo = "proj-a"\nbranch = "{branch}"\n'
                     'done_when = "tests"\nafter = []\nwhy = "it lands on its own"'
                     for stage, branch in (("B1", "work"), ("B2", "other")))
    (round_dir / "design.md").write_text(
        design_kit.with_rows(design_kit.with_round_line(f"# A design\n\n```toml rounds\n{rows}\n```\n")),
        encoding="utf-8")
    freezing.freeze(ROUND, by="scout")
    ruling.rule(ROUND, item="skip:verify-design", record=PTR, by="planner")
    capsys.readouterr()
    return round_dir


def commission(stage, **more):
    return commissioning.commission(ROUND, stage, builder="coder", by="planner", **more)


def test_a_parked_stage_is_commissioned_as_any_other_and_that_releases_it(built):
    mark(ROUND, "B1", "--park")

    made = commission("B1")

    assert made.stage == "B1" and "project_hold" not in made.event
    assert held(built.parent, "B1") is None
    # Its build open, it is parked again by its level.
    mark(ROUND, "B1", "--park", record=NEXT)
    assert held(built.parent, "B1") == ("level", NEXT)


def test_a_commission_under_the_projects_hold_takes_the_stage_out_for_good(built):
    mark("proj-a", "--park", record=PROJECT_PTR)

    made = commission("B1")

    assert made.event["project_hold"] == PROJECT_PTR
    assert held(built.parent, "B1") is None
    assert held(built.parent, "B2") == ("project", PROJECT_PTR)
    mark("proj-a", "--release", record=NEXT)
    mark("proj-a", "--park", record="comms:41")
    assert held(built.parent, "B1") is None
    assert held(built.parent, "B2") == ("project", "comms:41")


def test_a_build_open_before_the_project_is_held_is_covered_by_the_hold(built):
    made = commission("B1")
    mark("proj-a", "--park", record=PROJECT_PTR)

    assert "project_hold" not in made.event
    assert held(built.parent, "B1") == ("project", PROJECT_PTR)


# -- what is refused ---------------------------------------------------------------------

@pytest.mark.parametrize("flag", ["--park", "--release"])
@pytest.mark.parametrize("target", [(ROUND, "B1"), ("proj-a",)])
@pytest.mark.parametrize("record", [None, "the operator said so"])
def test_a_hold_and_a_release_need_a_pointer(rounds, capsys, flag, target, record):
    mark(*target, flag, record=record, code=3)

    said = capsys.readouterr().err
    assert "comms:<digits>" in said
    assert f"moxi rounds mark {' '.join(target)} {flag} --record PTR" in said
    assert not log.project_log(rounds).exists()
    assert held(rounds, "B1") is None


def test_a_stage_the_round_has_not_and_a_round_that_ended_are_refused(rounds, capsys):
    mark(ROUND, "B9", "--park", code=3)
    assert f"B9 is not a stage of the plan of {ROUND}" in capsys.readouterr().err
    log.append(log.round_log(rounds / "a-round"), "round.dropped",
               {"by": "lead", "record": PTR}, by="planner")
    mark(ROUND, "B1", "--park", code=3)
    assert "was dropped" in capsys.readouterr().err


@pytest.mark.parametrize(("argv", "said"), [
    ((ROUND, "--park"), "a park is of one stage or of a project"),
    ((ROUND, "Q1", "--park"), "'Q1' is not a stage's id"),
    (("proj-a", "B1", "--park"), "a park of it is of every stage"),
    ((ROUND, "B1", "--park", "--brief", "brief.md"), "a mark of their own"),
    ((ROUND, "B1", "--release", "--start-queued"), "a mark of their own")])
def test_a_mark_that_names_the_wrong_thing_is_a_usage_error(rounds, capsys, argv, said):
    mark(*argv, code=2)
    assert said in capsys.readouterr().err


def test_hold_and_release_together_are_a_usage_error(rounds):
    mark(ROUND, "B1", "--park", "--release", code=2)


# -- logs --------------------------------------------------------------------------------

def test_a_log_with_no_hold_reads_as_it_did(rounds):
    found = folded(log.round_log(rounds / "a-round"))

    assert found.hold_marks == {}
    assert parked.of(found, state.State(), "B1") is None
    assert parked.of_project(state.State()) is None and parked.of_project(None) is None
    assert index.read("proj-a", rounds, "a-round").of(index.HOLD) == ()


def test_a_project_log_that_cannot_be_read_leaves_the_stages_own_mark(rounds):
    marking.set_hold(ROUND, "B1", held=True, record=PTR, by="planner")
    marking.set_hold("proj-a", held=True, record=PROJECT_PTR, by="planner")
    found = folded(log.round_log(rounds / "a-round"))

    assert parked.of(found, None, "B1").record == PTR
    assert parked.of(found, None, "B2") is None
    assert parked.of_project(folded(log.project_log(rounds))).record == PROJECT_PTR


def test_a_state_of_a_later_version_changes_nothing(rounds):
    log.append(log.round_log(rounds / "a-round"), "hold.marked",
               {"stage": "B1", "state": "paused", "record": PTR}, by="planner")

    assert held(rounds, "B1") is None


def test_show_names_the_stage_the_state_and_the_pointer_in_its_history(rounds, capsys):
    mark(ROUND, "B1", "--park")
    capsys.readouterr()

    assert main(["show", ROUND]) == 0

    assert f"stage.parked  B1: parked, record {PTR}" in capsys.readouterr().out
    assert main(["show", ROUND, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)


# -- where it shows ----------------------------------------------------------------------

def shown(capsys, *argv):
    assert main(list(argv)) == 0
    return capsys.readouterr().out


def queued_aside(round_dir):
    """Record that the merge queue set B2's member aside, and a job queued for its
    build."""
    log.append(log.round_log(round_dir), "step.worker",
               {"step": "build", "stage": "B2", "queued": True, "brief": "brief.md"},
               by="planner")
    log.append(log.round_log(round_dir), "queue.held",
               {"stage": "B2", "batch": "abc-1", "reason": "not compared"}, by="rounds")


def test_next_shows_whose_mark_holds_each_stage_and_its_pointer(built, capsys):
    mark("proj-a", "--park", record=PROJECT_PTR)
    mark(ROUND, "B1", "--park")
    capsys.readouterr()

    said = shown(capsys, "next", ROUND).splitlines()

    assert [line for line in said if line.startswith("parked:")] == [
        f"parked: own mark, record {PTR}",
        f"parked: project's mark, record {PROJECT_PTR}"]
    groups = json.loads(shown(capsys, "next", ROUND, "--json"))["groups"]
    assert {one["stage"]: (one["on_hold"]["whose"], one["on_hold"]["record"])
            for one in groups if "on_hold" in one} == {
        "B1": ("stage", PTR), "B2": ("project", PROJECT_PTR)}
    # A hold is no wait: the commission is as ready as it was.
    assert {one["state"] for one in groups if one["step"] == "commission"} == {"ready"}

    mark("proj-a", "--release", record=NEXT)
    mark(ROUND, "B1", "--release", record=NEXT)
    capsys.readouterr()
    assert "parked:" not in shown(capsys, "next", ROUND)


def test_the_list_shows_a_held_job_and_a_hold_side_by_side(built, capsys):
    notices.append({"event": notices.JOB_HELD, "id": "held-b1", "name": ROUND,
                    "scope": "B1"}, now=0)
    mark(ROUND, "B1", "--park")
    capsys.readouterr()

    said = shown(capsys, "list")
    assert re.search(r"   B1 job held since [^,;]+   parked: B1 \(own mark, record "
                     + re.escape(PTR) + r"\)   ", said), said
    [one] = json.loads(shown(capsys, "list", "--json"))["rounds"]
    assert [row["scope"] for row in one["held_jobs"]] == ["B1"]
    assert [row["stage"] for row in one["on_hold"]] == ["B1"]


def test_the_list_shows_each_mark_once_with_the_stages_it_holds(built, capsys):
    commission("B2")
    queued_aside(built)
    mark("proj-a", "--park", record=PROJECT_PTR)
    capsys.readouterr()
    assert (f"   parked: B1, B2 (project's mark, record {PROJECT_PTR})   "
            in shown(capsys, "list"))

    mark(ROUND, "B1", "--park")
    capsys.readouterr()

    assert (f"   parked: B1 (own mark, record {PTR}); "
            f"B2 (project's mark, record {PROJECT_PTR})   " in shown(capsys, "list"))
    [one] = json.loads(shown(capsys, "list", "--json"))["rounds"]
    assert [(held["stage"], held["whose"], held["record"]) for held in one["on_hold"]] == [
        ("B1", "stage", PTR), ("B2", "project", PROJECT_PTR)]
    # A stage whose build finished waits for nothing.
    log.append(log.round_log(built), "finish.done", {"stage": "B2", "tip": "0" * 40},
               by="coder")
    assert "B2 (project" not in shown(capsys, "list")


def test_the_page_shows_the_hold_beside_a_member_the_queue_holds(built, capsys):
    ph = pytest.importorskip("moxi_rounds.pagehandlers")
    commission("B2")
    mark("proj-a", "--park", record=PROJECT_PTR)
    mark(ROUND, "B1", "--park")
    queued_aside(built)

    value = ph.Board().current()

    [one] = value["rounds"]
    assert [(held["stage"], held["whose"], held["record"], held["said"])
            for held in one["on_hold"]] == [
        ("B1", "stage", PTR, f"own mark, record {PTR}"),
        ("B2", "project", PROJECT_PTR, f"project's mark, record {PROJECT_PTR}")]
    assert value["recent"][0]["act"] == "held aside by the queue"


def test_show_says_each_hold_whose_mark_it_is_and_its_pointer(built, capsys):
    assert "parked:" not in shown(capsys, "show", ROUND)
    assert json.loads(shown(capsys, "show", ROUND, "--json"))["on_hold"] == []
    commission("B2")
    mark("proj-a", "--park", record=PROJECT_PTR)
    mark(ROUND, "B1", "--park")
    capsys.readouterr()

    said = shown(capsys, "show", ROUND).splitlines()

    assert (f"parked: B1 (own mark, record {PTR}); "
            f"B2 (project's mark, record {PROJECT_PTR})") in said
    # The round's own mark stays in its history as well.
    assert any(f"stage.parked  B1: parked, record {PTR}" in line for line in said)
    found = json.loads(shown(capsys, "show", ROUND, "--json"))["on_hold"]
    assert [(one["stage"], one["whose"], one["record"]) for one in found] == [
        ("B1", "stage", PTR), ("B2", "project", PROJECT_PTR)]
    # Its words are the list's.
    assert found == json.loads(shown(capsys, "list", "--json"))["rounds"][0]["on_hold"]

    # A stage released by name is out while its project is held.
    mark(ROUND, "B1", "--release", record=NEXT)
    capsys.readouterr()
    assert (f"parked: B2 (project's mark, record {PROJECT_PTR})"
            in shown(capsys, "show", ROUND).splitlines())
    # A stage whose build finished waits for nothing.
    log.append(log.round_log(built), "finish.done", {"stage": "B2", "tip": "0" * 40},
               by="coder")
    assert "parked:" not in shown(capsys, "show", ROUND)


def test_show_with_the_projects_log_unreadable_says_only_the_stages_own_mark(
        rounds, capsys):
    mark("proj-a", "--park", record=PROJECT_PTR)
    mark(ROUND, "B1", "--park")
    with log.project_log(rounds).open("ab") as fh:
        fh.write(b"not an event\n")
    capsys.readouterr()

    said = shown(capsys, "show", ROUND)

    assert f"parked: B1 (own mark, record {PTR})\n" in said
    assert "the project's log cannot be read" in said
    assert [one["stage"] for one in json.loads(
        shown(capsys, "show", ROUND, "--json"))["on_hold"]] == ["B1"]


def test_show_says_no_hold_of_a_round_that_ended(rounds, capsys):
    mark("proj-a", "--park", record=PROJECT_PTR)
    mark(ROUND, "B1", "--park")
    log.append(log.round_log(rounds / "a-round"), "round.dropped",
               {"by": "operator", "record": "comms:30", "numbers": {"folds": 0}},
               by="planner")
    capsys.readouterr()

    assert "parked:" not in shown(capsys, "show", ROUND)
    assert json.loads(shown(capsys, "show", ROUND, "--json"))["on_hold"] == []


# -- parked: a reason, the old event and a build's level ---------------------------------

def test_a_park_with_a_reason_alone_says_the_reason_and_never_record_none(rounds, capsys):
    assert main(["mark", ROUND, "B1", "--park", "--reason", "backlog for now", "--as",
                 "planner"]) == 0
    assert capsys.readouterr().out == f"{ROUND} B1   parked   reason: backlog for now\n"
    found = parked.of(folded(log.round_log(rounds / "a-round")), None, "B1")
    assert (found.whose, found.record, found.reason) == ("stage", None, "backlog for now")
    assert parked.said(found.data()) == "own mark, reason backlog for now"
    assert held(rounds, "B1") == ("stage", None)
    said = shown(capsys, "show", ROUND)
    assert "record None" not in said
    assert "stage.parked  B1: parked, reason backlog for now" in said


def test_a_log_with_the_old_hold_event_reads_as_the_new_one(rounds):
    path = log.round_log(rounds / "a-round")
    log.append(path, "hold.marked", {"stage": "B1", "state": "held", "record": PTR},
               by="planner")
    log.append(log.project_log(rounds), "hold.marked", {"state": "held",
                                                        "record": PROJECT_PTR},
               by="planner")
    assert held(rounds, "B1") == ("stage", PTR)
    assert held(rounds, "B2") == ("project", PROJECT_PTR)
    log.append(path, "hold.marked", {"stage": "B1", "state": "released", "record": NEXT},
               by="planner")
    assert held(rounds, "B1") is None
    mark(ROUND, "B1", "--park")
    assert held(rounds, "B1") == ("stage", PTR)


def test_hold_is_refused_naming_park(rounds, capsys):
    mark(ROUND, "B1", "--hold", code=2)
    err = capsys.readouterr().err
    assert "the mark is now --park" in err
    assert f"moxi rounds mark {ROUND} B1 --park --record PTR" in err
    mark(ROUND, "--hold", code=2)
    assert f"moxi rounds mark {ROUND} B<n> --park --record PTR" in capsys.readouterr().err
    mark("proj-a", "--hold", code=2)
    assert not log.project_log(rounds).exists()

    # The line printed for a project is one the verb takes as it is.
    err = capsys.readouterr().err
    fix = re.search(r"moxi rounds mark (.*) --park --record PTR", err)
    assert fix is not None and fix.group(1) == "proj-a"
    mark(*fix.group(1).split(), "--park")
    assert held(rounds, "B1") == ("project", PTR)


def test_a_stage_parked_by_its_level_reads_so_in_next_the_list_and_show(built, capsys):
    commission("B1")
    mark(ROUND, "B1", "--park")
    capsys.readouterr()

    assert held(built.parent, "B1") == ("level", PTR)
    words = f"level parked, record {PTR}"
    assert f"parked: {words}" in shown(capsys, "next", ROUND).splitlines()
    assert f"   parked: B1 ({words})   " in shown(capsys, "list")
    assert f"parked: B1 ({words})" in shown(capsys, "show", ROUND).splitlines()
    found = json.loads(shown(capsys, "show", ROUND, "--json"))["on_hold"]
    assert [(one["stage"], one["whose"], one["level"]) for one in found] == [
        ("B1", "level", "parked")]
    assert found == json.loads(shown(capsys, "list", "--json"))["rounds"][0]["on_hold"]

    mark(ROUND, "B1", "--release", record=NEXT)
    capsys.readouterr()
    assert held(built.parent, "B1") is None
    assert "parked:" not in shown(capsys, "show", ROUND)


# -- the module's older name ---------------------------------------------------------------

def test_the_older_module_name_gives_the_same_objects():
    assert on_hold.__all__ == parked.__all__
    for name in parked.__all__:
        assert getattr(on_hold, name) is getattr(parked, name), name


# -- a parked stage whose build still runs -------------------------------------------------

def listed_round(capsys):
    """The round's line of the list and its JSON row."""
    line = next(one for one in shown(capsys, "list").splitlines()
                if one.startswith(ROUND + " "))
    return line, json.loads(shown(capsys, "list", "--json"))["rounds"][0]


def still_runs(stage):
    command = f"moxi rounds mark {ROUND} {stage} --park --reason TEXT"
    return command, {"stage": stage, "command": command}


def run_printed(command):
    argv = ["parked with the rest" if word == "TEXT" else word
            for word in shlex.split(command)[2:]]
    assert main([*argv, "--as", "planner"]) == 0


@pytest.mark.parametrize(("why", "args"), [
    ({"record": PROJECT_PTR}, f"--record {PROJECT_PTR}"),
    ({"reason": "- waiting for the other work"}, "'--reason=- waiting for the other work'"),
    ({"record": PROJECT_PTR, "reason": "waiting for the other work"},
     f"--record {PROJECT_PTR} --reason 'waiting for the other work'"),
])
def test_a_projects_mark_over_an_open_build_names_the_mark_that_parks_it(
        built, capsys, why, args):
    commission("B1")
    project_log = log.project_log(built.parent)
    log.append(project_log, "stage.parked", {"state": "parked", **why}, by="planner")
    before = project_log.read_bytes()
    command = f"moxi rounds mark proj-a --park {args}"

    line, data = listed_round(capsys)

    assert f"   parked, but its build still runs: B1 ({command})   " in line
    assert data["parked_running"] == [{"stage": "B1", "command": command}]
    assert [one["stage"] for one in data["on_hold"]] == ["B1", "B2"]

    run_printed(data["parked_running"][0]["command"])

    line, data = listed_round(capsys)
    assert project_log.read_bytes() == before
    assert "still runs" not in line and data["parked_running"] == []
    mark("proj-a", "--release", record=NEXT)
    assert held(built.parent, "B1") is None


def test_an_interrupted_project_release_lists_only_the_build_the_project_still_owns(
        built, capsys):
    commission("B1")
    commission("B2")
    mark("proj-a", "--park", record=PROJECT_PTR)
    assert "parked_release_pending" not in listed_round(capsys)[1]
    mark(ROUND, "B2", "--park")
    capsys.readouterr()
    project_log = log.project_log(built.parent)
    log.append(project_log, "stage.parked",
               {"state": "released", "record": NEXT}, by="planner")
    before = project_log.read_bytes()
    command = f"moxi rounds mark proj-a --release --record {NEXT}"

    line, data = listed_round(capsys)

    assert f"   project release pending: B1 ({command})   " in line
    assert data["parked_release_pending"] == [{"stage": "B1", "command": command}]
    run_printed(data["parked_release_pending"][0]["command"])

    line, data = listed_round(capsys)
    assert project_log.read_bytes() == before
    assert "project release pending" not in line and "parked_release_pending" not in data
    assert held(built.parent, "B1") is None
    assert held(built.parent, "B2") == ("level", PTR)


def test_an_old_stage_mark_over_an_open_build_names_the_mark_that_parks_it(built, capsys):
    commission("B1")
    log.append(log.round_log(built), "hold.marked",
               {"stage": "B1", "state": "held", "record": PTR}, by="planner")
    command, row = still_runs("B1")

    line, data = listed_round(capsys)
    assert f"   parked: B1 (own mark, record {PTR})   " in line
    assert f"   parked, but its build still runs: B1 ({command})   " in line
    assert data["parked_running"] == [row]

    run_printed(command)

    line, data = listed_round(capsys)
    assert "still runs" not in line and data["parked_running"] == []


def test_a_stage_parked_by_its_level_or_with_no_build_is_not_named_running(built, capsys):
    commission("B1")
    mark(ROUND, "B1", "--park")
    mark(ROUND, "B2", "--park")

    line, data = listed_round(capsys)

    assert "still runs" not in line and data["parked_running"] == []
