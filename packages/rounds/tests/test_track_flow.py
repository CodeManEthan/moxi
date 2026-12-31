"""The flow `track`: a build and its finish with no page judge and no decisions put to
the operator; a round on it from its opening to its close; what still holds such a
close, each named by `next` with the command that ends it; and a step up."""

from __future__ import annotations

import json
import shlex
import sys

import pytest

from moxi_rounds import (asking, checking, closing, commissioning, decisions, finishing,
                         flows, log, next_step, opening, stepping, steps, switches)
from moxi_rounds import settings as own
from moxi_rounds import state as states
from moxi_rounds import waits as waiting_items

ROUND = "proj-a/a-round"
CHECK = shlex.join([sys.executable, "-c", "print('the check passed')"])
SHOTS = [sys.executable, "-c", "raise SystemExit('no page is shot in this flow')"]
BASE = "0" * 40
TIP = "1" * 40
ASKED = "Does the list keep its order?"

OWN = """\
[flows.mine]
steps = [ { step = "build", by = "builder" },
          { step = "finish", by = "builder" } ]
"""


@pytest.fixture
def repo(git_repo, tmp_path):
    """The project `proj-a`, its root the test's git repo, its rounds under a notes
    folder of its own."""
    from moxi import cli

    assert cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--notes-root",
                     str(tmp_path / "notes")]) == 0
    # The merge commit finish makes is the user's own, so the repo names who they are.
    git_repo.git("config", "user.name", "coder")
    git_repo.git("config", "user.email", "coder@example.test")
    return git_repo


def open_round(tmp_path, flow="track"):
    """Open the round on `flow` with B1 declared through the log; gives its log."""
    opening.open_round(ROUND, description="a placeholder round", by="planner", flow=flow)
    path = log.round_log(tmp_path / "notes" / "rounds" / "a-round")
    log.append(path, "stage.declared",
               {"id": "B1", "repo": "proj-a", "branch": "work", "after": []},
               by="planner")
    return path


@pytest.fixture
def path(tmp_path, add_project, write_config, capsys):
    """The log of `a-round` of `proj-a`, opened on the flow `track`, with no git."""
    add_project("proj-a", notes_root=tmp_path / "notes")
    write_config("")
    made = open_round(tmp_path)
    capsys.readouterr()
    return made


def built(path, *, minor=(), waits=()):
    """B1 commissioned and finished through the log; with `minor` decisions or `waits`,
    a build report recorded before the finish declares them."""
    log.append(path, "build.commissioned",
               {"stage": "B1", "repo": "proj-a", "branch": "work", "base": BASE,
                "target": "main", "builder": "coder", "build": "0123456789abcdef"},
               by="planner")
    if minor or waits:
        log.append(path, "verdict.recorded",
                   {"kind": "build", "verdict": "publishable", "pass": "full",
                    "stage": "B1", "head": TIP, "by": "critic",
                    "decisions": [{"id": one, "text": "a choice", "weight": "minor",
                                   "forecloses": False} for one in minor],
                    "waits": [{"id": one, "text": "a later step"} for one in waits]},
                   by="critic")
    log.append(path, "finish.done", {"stage": "B1", "tip": TIP}, by="coder")


def folded(path) -> states.State:
    return states.fold(log.read(path))


def said() -> tuple[dict, str]:
    """What `next` reads of the round, and its lines."""
    read = next_step.read(ROUND)
    return read, next_step.as_text(read)


# -- the flow ----------------------------------------------------------------------------

def test_track_is_a_build_and_its_finish_without_the_judge_and_the_ratifying():
    track = flows.BUILT_IN["track"]

    assert list(flows.BUILT_IN)[0] == "track"
    assert track == [
        {"step": "build", "by": "builder", "model": "second",
         "without": ["render", "ratify"]},
        {"step": "finish", "by": "builder"}]
    assert [step for step in flows.STEPS if flows.has(track, step)] == [
        "commission", "build", "check", "finish"]
    assert flows.left_out(track) == ("render", "ratify")
    assert flows.entry_of(track, "render") is None


def test_track_is_the_lightest_tier():
    assert own.load()["tiers"] == ["track", "fix", "small", "full"]


def test_a_round_records_without_at_its_opening_and_keeps_it(path, write_config):
    # A later edit of the config's flow of that name does not reach the round.
    write_config('[flows.track]\nsteps = [ { step = "build", by = "builder" },\n'
                 '          { step = "finish", by = "builder" } ]\n')

    found = folded(path)

    assert found.flow == "track"
    assert found.steps[0]["without"] == ["render", "ratify"]
    assert [name for name, _entry in steps.order(found.steps)] == [
        "commission", "build", "check", "finish"]
    assert decisions.not_ratified(found) == "the flow has no ratify step"


# -- from the opening to the close -------------------------------------------------------

def _work(repo, tmp_path, *, file="page.html"):
    """The round on `track` with B1 commissioned and one commit of `file` on it."""
    path = open_round(tmp_path)
    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    tree = type(repo)(made.worktree)
    tree.commit(file, "the work")
    return path, tree


def _project_questions(tmp_path) -> list[dict]:
    project = log.project_log(tmp_path / "notes" / "rounds")
    return ([one for one in log.read(project) if one["type"] == "question.asked"]
            if log.exists(project) else [])


def test_a_round_at_track_closes_at_its_finish_where_the_project_has_a_page_judge(
        repo, write_config, tmp_path, capsys):
    # The project shoots its pages for a judge, and the build changes a page: at track
    # no set is taken and no verdict is waited for.
    write_config(f"[projects.proj-a]\ncheck = {{ command = {json.dumps(CHECK)} }}\n"
                 f"render = {{ command = {json.dumps(SHOTS)} }}\n")
    path, tree = _work(repo, tmp_path)
    read, text = said()
    assert [group["step"] for group in read["groups"]] == ["check"]
    assert "render" not in text
    checking.check(ROUND, "B1", by="coder")

    finishing.finish(ROUND, "B1", by="coder")

    found = folded(path)
    kinds = [event["type"] for event in log.read(path)]
    assert found.status == states.CLOSED and kinds[-1] == closing.CLOSED
    assert kinds[-2] == "finish.done"
    assert not [kind for kind in kinds if kind.startswith(("render.", "verdict."))]
    assert repo.git("log", "-1", "--format=%s", "main") == "Merge branch 'work'"
    assert _project_questions(tmp_path) == []
    assert "step none: the round is closed" in said()[1]


def test_a_round_at_track_closes_at_its_finish_where_the_project_has_no_test_command(
        repo, write_config, tmp_path, capsys):
    # No check and no render command, and the build changes a page: nothing is run,
    # and nobody is asked whether the project should get a render command.
    write_config("")
    path, tree = _work(repo, tmp_path)
    tip = tree.rev()

    finishing.finish(ROUND, "B1", by="coder")

    found = folded(path)
    kinds = [event["type"] for event in log.read(path)]
    assert found.status == states.CLOSED and kinds[-1] == closing.CLOSED
    assert not [kind for kind in kinds if kind.startswith(("check.", "render."))]
    assert repo.git("rev-list", "--parents", "-n", "1", "main").split()[2] == tip
    assert _project_questions(tmp_path) == []
    assert next_step.read(ROUND)["warnings"] == []


def test_an_open_build_at_track_that_changes_a_page_owes_no_page_look(
        repo, write_config, tmp_path, capsys):
    # Track has no reviewer, so nobody is asked to open the page in a browser.
    write_config("")
    path, _tree = _work(repo, tmp_path)

    look = checking.seen_of(folded(path), ROUND, settings=own.load())["B1"].look

    assert look is not None and not look.owed
    assert look.why.startswith("no page look owed: the flow has no ")


def test_an_open_build_at_track_that_changes_a_page_gets_no_warning_of_the_judge(
        repo, write_config, tmp_path, capsys):
    write_config("")
    _work(repo, tmp_path)

    assert [one for one in next_step.read(ROUND)["warnings"]
            if one["what"] == next_step.RENDER_UNJUDGED] == []


# -- what still holds the close ----------------------------------------------------------

def test_a_finished_round_at_track_waits_for_nothing(path):
    # The log is written here without the write path, whose next write closes it.
    built(path)

    found = folded(path)

    assert closing.waits(found) == () and closing.is_due(found)
    assert next_step.read(ROUND)["close"] == {"waits": [], "ends": []}


def test_a_flow_of_ones_own_without_the_key_waits_for_the_report_and_next_names_it(
        tmp_path, add_project, write_config, capsys):
    add_project("proj-a", notes_root=tmp_path / "notes")
    write_config(OWN)
    path = open_round(tmp_path, flow="mine")
    built(path)

    read, text = said()

    line = ("a report that declares the decisions of B1's build: a build report, or a "
            "majors report naming B1")
    command = (f"moxi rounds verdict {ROUND} <your report>, a report with the block "
               "from: moxi rounds next --schema build")
    assert not closing.is_due(folded(path))
    assert read["groups"] == []
    assert read["close"] == {"waits": [line], "ends": [command]}
    assert text.splitlines()[:3] == [
        f"round {ROUND}   flow mine   step none: every step of the flow is done or "
        "skipped",
        f"close waits for: {line}",
        f"  fix: {command}"]


def test_an_open_question_holds_the_close_and_next_names_its_ruling(path):
    asking.ask(ROUND, ASKED, by="planner", origin="comms:1234567", blocks="none")
    built(path)

    read, text = said()

    assert not closing.is_due(folded(path))
    assert read["close"]["waits"] == ["question Q1, open"]
    assert read["close"]["ends"] == [steps.answer(ROUND, folded(path).questions[0])]
    assert read["close"]["ends"][0].startswith(f"moxi rounds rule {ROUND} Q1 ")
    assert read["close"]["ends"][0].endswith(" --record PTR")
    assert f"close waits for: question Q1, open\n  fix: {read['close']['ends'][0]}\n" \
        in text


def test_a_waiting_item_holds_the_close_and_next_names_its_mark(path):
    built(path, waits=("W1",))

    read, text = said()

    assert not closing.is_due(folded(path))
    assert read["close"] == {
        "waits": ["waiting item B1.W1, open"],
        "ends": [f"moxi rounds mark {ROUND} B1.W1 --done --record PTR"]}
    assert read["close"]["ends"] == [waiting_items.mark_line(ROUND, "B1.W1")]
    assert ("close waits for: waiting item B1.W1, open\n"
            f"  fix: moxi rounds mark {ROUND} B1.W1 --done --record PTR\n") in text


def test_a_switch_holds_the_close_and_next_names_its_mark(path):
    switches.record(ROUND, what="the nightly job", how="turn the nightly job on",
                    needs=switches.OPERATOR, by="planner", comms=None)
    built(path)

    read, text = said()

    assert not closing.is_due(folded(path))
    assert "switch N1, open" in read["close"]["waits"]
    at = read["close"]["waits"].index("switch N1, open")
    assert read["close"]["ends"][at] == switches.mark_line(ROUND, "N1")
    assert closing.ends(folded(path), ROUND)["switch N1, open"] == (
        f"moxi rounds mark {ROUND} N1 --done [--record PTR]")


def test_a_minor_decision_not_settled_holds_the_close_and_next_names_its_mark(path):
    built(path, minor=("M1",))

    read, text = said()

    line = "decision B1.M1, minor, not yet settled by the lead"
    assert not closing.is_due(folded(path))
    assert read["groups"] == []
    assert read["close"] == {"waits": [line],
                             "ends": [decisions.settle_line(ROUND, "B1.M1")]}
    assert (f"close waits for: {line}\n  fix: moxi rounds mark {ROUND} B1.M1 --accept, "
            "--reject or --major --record PTR\n") in text


def test_each_thing_waited_for_is_on_a_line_of_its_own_with_its_command(path):
    asking.ask(ROUND, ASKED, by="planner", origin="comms:1234567", blocks="none")
    built(path, minor=("M1",), waits=("W1",))

    read, text = said()

    assert read["close"]["waits"] == [
        "question Q1, open", "waiting item B1.W1, open",
        "decision B1.M1, minor, not yet settled by the lead"]
    assert all(read["close"]["ends"])
    lines = text.splitlines()
    assert [line for line in lines if line.startswith("close waits for: ")] == [
        f"close waits for: {line}" for line in read["close"]["waits"]]
    assert [line[len("  fix: "):] for line in lines if line.startswith("  fix: ")] == (
        read["close"]["ends"])


def test_a_line_of_a_step_has_no_command_of_the_close(path):
    # The step's own group names its command, so the close names none beside its line.
    read = next_step.read(ROUND)

    assert read["groups"] and read["close"]["waits"]
    assert read["close"]["ends"] == [None] * len(read["close"]["waits"])
    assert closing.ends(folded(path), ROUND) == {}


def test_a_close_that_waits_for_nothing_says_so_in_one_line():
    assert next_step._close_lines({"waits": [], "ends": []}) == [closing.said(())]


# -- a step up ---------------------------------------------------------------------------

def test_a_step_up_from_track_brings_the_judge_and_the_ratifying_back(path):
    assert not stepping.has_step(folded(path), "render")
    assert not stepping.has_step(folded(path), "ratify")
    assert stepping.judge(folded(path), "fix", own.load()).up

    stepping.step_up(ROUND, "fix", by="planner")

    found = folded(path)
    assert found.flow == "fix" and flows.left_out(found.steps) == ()
    assert stepping.has_step(found, "render") and stepping.has_step(found, "ratify")
    assert [name for name, _entry in steps.order(found.steps)] == [
        "commission", "build", "check", "render", "verify-build", "fix", "finish",
        "ratify"]
    assert decisions.not_ratified(found) is None


def test_a_move_down_to_track_is_the_operators(path):
    stepping.step_up(ROUND, "fix", by="planner")

    move = stepping.judge(folded(path), "track", own.load())

    assert not move.up and "verify-build" in move.lost
