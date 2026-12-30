"""The board: each step's cell, the lines, groups and phrases, the strip, the records
and a question's passage, read from rounds kept in the test's own home, with what git
says of each build given as `steps.Seen`."""

from __future__ import annotations

import dataclasses
import os
import types

import design_kit
import pytest
from test_switch_shown import finished as switch_stage_finished
from test_switch_shown import folded as switch_state
from test_switch_shown import install as install_switch
from test_switch_shown import shown as switch_shown

from moxi_rounds import (board, checking, closing, commissioning, drift, events, freezing,
                         index, listing, log, next_step, opening, parked, render_step,
                         ruling, showing, steps, step_workers, switches, verdicts, workers)
from moxi_rounds import settings as own
from moxi_rounds import state as states
from moxi_rounds.errors import Unmet

ROUND = "kestrel/billing-export"
PTR = "comms:1234567"
BASE, TIP = "0" * 40, "1" * 40
ASKED = "Does the export keep the old column names?"

FLOWS = """\
[flows.staged]
steps = [ { step = "design", by = "lead" },
          { step = "verify-design", by = "checker" },
          { step = "build", by = "builder" },
          { step = "staging", does = "command", before = "finish", by = "builder", argv = ["true"] },
          { step = "verify-build", by = "checker" },
          { step = "finish", by = "builder" },
          { step = "retro", by = "worker" } ]
"""


@pytest.fixture
def kit(tmp_path, add_project, write_config, capsys):
    """`kit(flow="full")`: open the round on that flow and return its folder."""
    add_project("kestrel", notes_root=tmp_path / "notes")
    write_config(FLOWS)

    def open_on(flow: str = "full"):
        opening.open_round(ROUND, description="billing export", by="planner", flow=flow)
        capsys.readouterr()
        return tmp_path / "notes" / "rounds" / "billing-export"

    return open_on


_drafts = iter(range(1, 1000))


def stage(id_: str, *, after=(), round_=None) -> str:
    if round_ is not None:
        return "\n".join(["[[stage]]", f'id = "{id_}"', f'round = "{round_}"',
                          "after = []"])
    return "\n".join(["[[stage]]", f'id = "{id_}"', 'repo = "kestrel"',
                      f'branch = "branch-{id_.lower()}"', 'done_when = "tests"',
                      f"after = [{', '.join(repr(one) for one in after)}]"])


def question(id_: str, blocks: str | None = None) -> str:
    lines = ["[[question]]", f'id = "{id_}"', f'text = "{ASKED}"']
    return "\n".join(lines if blocks is None else [*lines, f"blocks = {blocks}"])


def fold(round_dir, *entries, prose: str = "") -> None:
    text = (f"# A design\n\nDraft {next(_drafts)}.\n\n{prose}```toml rounds\n"
            + "\n\n".join(entries) + "\n```\n")
    (round_dir / "design.md").write_text(design_kit.with_rows(design_kit.with_round_line(text)), encoding="utf-8")
    freezing.freeze(ROUND, by="lead")


_reports = iter(range(1, 1000))


def verdict(round_dir, word: str = "publishable", **keys) -> None:
    count = next(_reports)
    lines = [f'verdict = "{word}"', 'pass = "full"', 'by = "checker"', 'model = "m"']
    lines += [f"{key} = {value}" for key, value in keys.items()]
    if keys.get("kind") == '"design"':
        lines.append('exists = "searched"')
    path = round_dir / f"report-{count}.md"
    path.write_text(f"# Report {count}\n\n```toml rounds\n" + "\n".join(lines) + "\n```\n",
                    encoding="utf-8")
    verdicts.record(ROUND, path, by="checker")


def verified(round_dir, *entries, prose: str = "") -> None:
    fold(round_dir, *entries, prose=prose)
    verdict(round_dir, kind='"design"', design=1)


def append(round_dir, event_type: str, **fields) -> None:
    log.append(log.round_log(round_dir), event_type, fields, by="lead")


def commission(round_dir, stage_id: str = "B1") -> None:
    append(round_dir, "build.commissioned", stage=stage_id, repo="kestrel",
           branch=f"branch-{stage_id.lower()}", base=BASE, target="main",
           builder="builder-1", build="0123456789abcdef")


def build_verdict(round_dir, word: str, stage_id: str = "B1") -> None:
    append(round_dir, "verdict.recorded", kind="build", verdict=word, stage=stage_id,
           head=TIP, by="checker", model="m", report="report.md", findings=[],
           decisions=[])


def ran(round_dir, stage_id: str = "B1", *, step: str = "check", code: int = 0) -> None:
    append(round_dir, "check.ran", stage=stage_id, step=step, commit=TIP,
           argv=["true"], exit_code=code, duration_s=1.0, output="check-1.log")


def seen_of(*stages_, check=("true",), **more) -> dict:
    """Each stage read from git as building at `TIP`, owing no render step."""
    more.setdefault("render", render_step.Owed(owed=False, why="no page changed"))
    return {one: steps.Seen(state="building", tip=TIP, clean=True, check=check, head=TIP,
                            since=(), values={}, **more) for one in stages_}


def part(*, seen=None) -> board.Part:
    found = showing.show(ROUND, refresh=False)
    return board.part(found, seen or {}, models=own.load()["models"])


def cell_of(made: board.Part, column: str, stage_id=None, items=board.Items()) -> dict:
    return board.cells(made, items)[(column, stage_id)]


def kinds(made: board.Part, items=board.Items()) -> dict:
    return {key: one["state"] for key, one in board.cells(made, items).items()}


# -- the columns -------------------------------------------------------------------------

def test_columns_hold_the_round_s_own_then_each_stage_s_then_the_end_steps():
    flow = [{"step": "build"}, {"step": "staging", "does": "command"},
            {"step": "finish"}]
    found = board.columns([flow, flow])
    assert [one["id"] for one in found] == [
        "design", "verify-design", "docket", "commission", "build", "check", "render",
        "staging", "verify-build", "finish", "ratify", "retro", "close"]
    assert [one["label"] for one in found][:2] == ["design", "verify"]
    assert {one["id"]: one["part"] for one in found}["staging"] == "stage"


def test_a_user_step_gets_no_column_while_no_flow_has_it():
    assert "staging" not in [one["id"] for one in board.columns([[{"step": "build"}]])]


# -- each state of a cell ----------------------------------------------------------------

def test_a_fresh_round_has_the_design_owed_and_the_rest_to_come(kit):
    kit()
    found = kinds(part())
    assert found[("design", None)] == "owed"
    assert found[("verify-design", None)] == "waiting"
    assert found[("docket", None)] == "none"
    assert found[("close", None)] == "todo"


def test_a_frozen_design_is_done_with_its_version(kit):
    round_dir = kit()
    fold(round_dir, stage("B1"))
    made = cell_of(part(), "design")
    assert (made["state"], made["word"], made["settled"]) == ("done", "v1", True)


def test_a_design_sent_back_at_its_version_is_failed(kit):
    round_dir = kit()
    fold(round_dir, stage("B1"))
    verdict(round_dir, "fold-first", kind='"design"', design=1)
    made = cell_of(part(), "verify-design")
    assert (made["state"], made["word"]) == ("failed", "back")


def test_a_docket_with_an_open_question_is_the_operators_with_its_count(kit):
    round_dir = kit()
    verified(round_dir, question("Q1"), question("Q2"), stage("B1"))
    items = board.Items(questions=("Q1", "Q2"))
    made = cell_of(part(), "docket", items=items)
    assert (made["state"], made["count"], made["by"]) == ("yours", 2, "operator")


def test_a_skipped_step_is_none_with_its_word(kit):
    round_dir = kit()
    verified(round_dir, stage("B1"))
    ruling.rule(ROUND, item="skip:retro", record=PTR, by="lead")
    made = cell_of(part(), "retro")
    assert (made["state"], made["word"], made["settled"]) == ("none", "skipped", True)


def test_a_commission_ready_is_owed_and_one_a_question_holds_is_held(kit):
    round_dir = kit()
    verified(round_dir, question("Q1", '["B2"]'), stage("B1"), stage("B2"))
    made = part()
    assert (cell_of(made, "commission", "B1")["state"],
            cell_of(made, "commission", "B1")["word"]) == ("owed", "ready")
    assert (cell_of(made, "commission", "B2")["state"],
            cell_of(made, "commission", "B2")["word"]) == ("waiting", "held")
    assert cell_of(made, "commission", "B1")["by"] == "lead"


def test_a_commission_waiting_on_its_after_stage_waits(kit):
    round_dir = kit()
    verified(round_dir, stage("B1"), stage("B2", after=("B1",)))
    made = cell_of(part(), "commission", "B2")
    assert (made["state"], made["word"]) == ("waiting", "waits")


def test_a_child_round_s_stage_is_child_and_a_step_not_built_is_todo(kit):
    round_dir = kit()
    verified(round_dir, stage("B1", round_="kestrel/a-child"))
    made = cell_of(part(), "commission", "B1")
    assert (made["state"], made["word"]) == ("child", "child")


def test_a_build_with_its_check_owed_and_its_drift_owed(kit):
    round_dir = kit()
    verified(round_dir, stage("B1"))
    commission(round_dir)

    moved = drift.Drift(rule=drift.OWED, owed=True, head=TIP, merge_base=BASE, tip=TIP,
                        target_before=BASE, why="the target moved")
    made = part(seen=seen_of("B1", drift=moved))
    assert (cell_of(made, "build", "B1")["state"], cell_of(made, "build", "B1")["word"]) \
        == ("done", None)
    assert cell_of(made, "check", "B1")["word"] == "owed"
    assert cell_of(made, "check", "B1")["by"] == "builder"
    assert cell_of(made, "check", "B1")["who"] is None
    assert cell_of(made, "build", "B1")["who"] == "builder-1"
    assert cell_of(made, "verify-build", "B1")["word"] == "drift"


def test_the_verify_build_record_carries_the_drift_with_its_ignored_paths(kit):
    round_dir = kit()
    verified(round_dir, stage("B1"))
    commission(round_dir)

    moved = drift.Drift(rule=drift.OWED, owed=True, head=TIP, merge_base=BASE, tip=TIP,
                        target_before=BASE, moved=2, meeting=("README",),
                        ignored=("docs/ledger.tsv",), why="the target moved")
    found = board.record(part(seen=seen_of("B1", drift=moved)), "verify-build", "B1",
                         board.Items())

    assert found["drift"] == {"why": "the target moved", "owed": True, "moved": 2,
                              "meeting": ["README"], "shared": [],
                              "ignored": ["docs/ledger.tsv"]}


def test_a_build_not_yet_with_work_is_building(kit):
    round_dir = kit()
    verified(round_dir, stage("B1"))
    commission(round_dir)
    made = part(seen={"B1": steps.Seen(state="empty", tip=TIP, clean=True, check=("true",),
                                       head=TIP, since=(), values={})})
    assert (cell_of(made, "build", "B1")["state"], cell_of(made, "build", "B1")["word"]) \
        == ("owed", "building")


def test_a_check_whose_newest_run_at_the_tip_failed_is_failed(kit):
    round_dir = kit()
    verified(round_dir, stage("B1"))
    commission(round_dir)
    ran(round_dir, code=1)
    made = cell_of(part(seen=seen_of("B1")), "check", "B1")
    assert (made["state"], made["word"], made["step_state"]) == ("failed", "failed",
                                                                 "ready")


def test_a_check_whose_newest_ci_read_at_the_tip_is_red_is_failed(kit):
    round_dir = kit()
    verified(round_dir, stage("B1"))
    commission(round_dir)
    append(round_dir, "ci.read", stage="B1", commit=TIP, reading="red",
           workflows=[{"path": ".github/workflows/ci.yml", "reading": "red",
                       "jobs": [{"name": "linux", "reading": "red"}]}])
    made = part(seen=seen_of("B1"))
    assert cell_of(made, "check", "B1")["word"] == "red"
    phrase = board.phrase(made, board.cells(made, board.Items()), board.Items())
    assert ("CI linux red on B1", "B1 CI red") in [
        (one["text"], one["code"]) for one in phrase]
    assert "CI red" in [one["code"] for one in board.phrase(
        made, board.cells(made, board.Items()), board.Items(), stage="B1")]


def test_a_build_sent_back_is_failed_at_its_verification(kit):
    round_dir = kit()
    verified(round_dir, stage("B1"))
    commission(round_dir)
    build_verdict(round_dir, "fold-first")
    made = part(seen=seen_of("B1"))
    failed = cell_of(made, "verify-build", "B1")
    assert (failed["state"], failed["word"]) == ("failed", "back")
    found = board.cells(made, board.Items())
    assert "B1 back" in [one["code"] for one in board.phrase(made, found, board.Items())]
    assert "back" in [one["code"] for one in board.phrase(
        made, found, board.Items(), stage="B1")]


def test_a_command_step_whose_run_failed_is_failed_and_says_who_does_it(kit):
    round_dir = kit("staged")
    verified(round_dir, stage("B1"))
    commission(round_dir)
    ran(round_dir, step="staging", code=2)
    made = cell_of(part(seen=seen_of("B1")), "staging", "B1")
    assert (made["state"], made["word"], made["by"]) == ("failed", "failed", "builder")


def test_a_stage_whose_repo_declares_no_check_has_no_check_cell(kit):
    round_dir = kit()
    verified(round_dir, stage("B1"))
    commission(round_dir)
    made = part(seen=seen_of("B1", check=None))
    columns = board.columns([made.state.steps])
    first = board.lines(made, columns, board.Items())[0][0]
    position = [one["id"] for one in columns].index("check")
    assert first["cells"][position] is None
    assert ("check", "B1") not in board.cells(made, board.Items())


def test_a_cell_carries_when_its_step_became_due_and_was_settled(kit):
    round_dir = kit()
    verified(round_dir, stage("B1"))
    commission(round_dir)
    history = log.read(log.round_log(round_dir))
    verified_at = next(one["at"] for one in history if one["type"] == "verdict.recorded")
    commissioned = next(one["at"] for one in history
                        if one["type"] == "build.commissioned")
    made = part(seen=seen_of("B1", first_commit_at=None))

    found = cell_of(made, "commission", "B1")
    assert (found["from_at"], found["done_at"]) == (verified_at, commissioned)
    building = cell_of(made, "build", "B1")
    assert (building["from_at"], building["done_at"]) == (commissioned, None)
    assert cell_of(made, "retro")["from_at"] is None
    closed = board.close_cell(made, board.Items())
    assert (closed["from_at"], closed["done_at"]) == (None, None)


def test_close_holds_the_operators_jobs_then_a_fix_owed(kit):
    kit()
    made = part()
    assert board.close_cell(made, board.Items(jobs=("B1.W1",)))["state"] == "yours"
    assert board.close_cell(made, board.Items())["state"] == "todo"


def test_ratify_with_majors_not_ruled_is_the_operators(kit):
    kit()
    made = cell_of(part(), "ratify", items=board.Items(decisions=("B1.M1",)))
    assert (made["state"], made["count"], made["by"]) == ("yours", 1, "operator")


def test_a_decision_not_put_to_the_operator_is_not_the_operators(kit):
    kit()
    waiting = {"decisions": [
        {"holder": ROUND, "id": "B1.M1", "not_put": None},
        {"holder": ROUND, "id": "B1.M2", "not_put": "ratify is off for this project"},
        {"holder": ROUND, "id": "B1.M3", "not_put": "stage B1 is not finished"}]}
    items = board.items_of(waiting, ROUND)
    assert items.decisions == ("B1.M1",)
    only_not_put = board.items_of({"decisions": waiting["decisions"][1:]}, ROUND)
    assert (only_not_put.decisions, only_not_put.count) == ((), 0)
    made = part()
    assert board.group(made, board.cells(made, only_not_put), only_not_put) != "yours"
    assert cell_of(made, "ratify", items=only_not_put)["state"] != "yours"


# -- lines, here and the lead stage ------------------------------------------------------

def test_a_round_at_docket_with_a_build_open_is_here_twice(kit):
    round_dir = kit()
    verified(round_dir, stage("B1"), stage("B2"))
    commission(round_dir)
    append(round_dir, "question.asked", id="Q9", text=ASKED, **{"from": PTR},
           blocks="none", state="open", asked_by="lead", asked_at="2026-01-01T00:00:00Z")
    made = part(seen=seen_of("B1"))
    columns = board.columns([made.state.steps])
    first = board.lines(made, columns, board.Items(questions=("Q9",)))[0][0]
    here = [column["id"] for column, one in zip(columns, first["cells"], strict=True)
            if one and one["here"]]
    assert first["stage"] == "B1"
    assert here == ["docket", "check"]


def test_a_round_at_its_lead_stage_s_step_is_here_once(kit):
    round_dir = kit()
    verified(round_dir, stage("B1"))
    made = part()
    columns = board.columns([made.state.steps])
    first = board.lines(made, columns, board.Items())[0][0]
    assert sum(bool(one and one["here"]) for one in first["cells"]) == 1


@pytest.mark.parametrize(("plan", "built", "expected"), [
    ([], [], None),
    (["B1"], [], "B1"),
    (["B1", "B2"], ["B2"], "B1"),
    (["B1", "B2"], [], "B1"),
])
def test_the_lead_stage_is_the_first_that_fits(kit, plan, built, expected):
    round_dir = kit()
    if plan:
        verified(round_dir, *(stage(one) for one in plan))
    for one in built:
        commission(round_dir, one)
    assert board.lead_stage(part(seen=seen_of(*built))) == expected


@pytest.mark.parametrize(("count", "folds"), [(5, {"more": 4}), (6, {"more": 0})])
def test_four_other_stages_unfold_as_one_and_five_fold_by_how_far(kit, count, folds):
    round_dir = kit()
    ids = [f"B{n}" for n in range(1, count + 1)]
    verified(round_dir, *(stage(one) for one in ids))
    made = part()
    found, counted = board.lines(made, board.columns([made.state.steps]), board.Items())
    assert counted["more"] == folds["more"]
    if count == 6:
        assert counted["not_started"]["n"] == 5
        assert counted["not_started"]["ready"] == 5
        assert {one["fold"] for one in found[1:]} == {"not-started"}
    else:
        assert {one["fold"] for one in found[1:]} == {"more"}


def test_a_stage_with_an_open_build_has_its_own_line(kit):
    round_dir = kit()
    verified(round_dir, stage("B1"), stage("B2"))
    commission(round_dir, "B1")
    commission(round_dir, "B2")
    made = part(seen=seen_of("B1", "B2"))
    found, _folds = board.lines(made, board.columns([made.state.steps]), board.Items())
    assert [(one["kind"], one["stage"]) for one in found] == [("round", "B1"),
                                                              ("build", "B2")]
    assert found[1]["branch"] == "branch-b2"


SESSION = "5f0c7b2e-0000-4000-8000-00000000c1a1"
STARTED = {"harness": "claude", "session": SESSION, "act": "c" * 16, "sole": False}


def test_a_line_and_its_step_s_record_carry_the_build_s_workers_and_start(kit):
    round_dir = kit()
    verified(round_dir, stage("B1"), stage("B2"))
    append(round_dir, "build.commissioned", stage="B1", repo="kestrel", branch="branch-b1",
           base=BASE, target="main", builder="builder-1", build="0123456789abcdef",
           started_in=STARTED)
    append(round_dir, "build.claimed", stage="B1", build="0123456789abcdef",
           role="builder", harness="claude", session="other", act="1" * 16, sole=False)
    append(round_dir, "act.agent", act="1" * 16, agent="sub-1")
    made = part(seen=seen_of("B1"))
    columns = board.columns([made.state.steps])
    value = board.round_value(made, columns, board.Items(), step=None, counts={})
    first = next(one for one in value["lines"] if one["stage"] == "B1")
    assert [(one["role"], one["session"], one["agent"], one["known"], one["ended"])
            for one in first["workers"]] == [("builder", "other", "sub-1", True, None)]
    assert first["started_in"]["session"] == SESSION
    assert first["started_in"]["known"] is False
    assert value["started_in"] == first["started_in"]
    other = next(one for one in value["lines"] if one["stage"] == "B2")
    assert other["workers"] == [] and other["started_in"] is None
    assert "1" * 16 not in repr(value) and "c" * 16 not in repr(value)
    found = board.record(made, "check", "B1", board.Items())
    assert found["workers"] == first["workers"]
    assert found["started_in"] == first["started_in"]
    assert board.record(made, "design", None, board.Items())["workers"] == []


def test_a_claim_in_another_round_moves_a_worker_on_the_board(kit):
    round_dir = kit()
    verified(round_dir, stage("B1"))
    commission(round_dir, "B1")
    append(round_dir, "build.claimed", stage="B1", build="0123456789abcdef",
           role="builder", harness="claude", session="other", act="1" * 16, sole=False)
    append(round_dir, "act.agent", act="1" * 16, agent="sub-1")
    made = part(seen=seen_of("B1"))
    elsewhere = [{"v": 1, "n": 1, "at": "2999-01-01T00:00:00Z", "actor": "lead",
                  "type": "build.commissioned", "stage": "B1", "build": "f" * 16},
                 {"v": 1, "n": 2, "at": "2999-01-01T00:00:01Z", "actor": "lead",
                  "type": "build.claimed", "stage": "B1", "build": "f" * 16,
                  "role": "builder", "harness": "claude", "session": "other",
                  "act": "2" * 16, "sole": False},
                 {"v": 1, "n": 3, "at": "2999-01-01T00:00:02Z", "actor": "lead",
                  "type": "act.agent", "act": "2" * 16, "agent": "sub-1"}]
    from moxi_rounds import workers

    known = workers.read({made.name: made.state.history, "kestrel/other": elsewhere})
    found, _folds = board.lines(made, board.columns([made.state.steps]), board.Items(),
                                known=known)
    assert found[0]["workers"][0]["ended"] == {"why": "moved",
                                               "at": "2999-01-01T00:00:01Z"}


# -- groups ------------------------------------------------------------------------------

def group_of(made, items=board.Items()):
    return board.group(made, board.cells(made, items), items)


def test_a_round_holding_the_operators_items_is_yours_before_stuck(kit):
    round_dir = kit()
    fold(round_dir, stage("B1"))
    verdict(round_dir, "fold-first", kind='"design"', design=1)
    assert group_of(part()) == "stuck"
    assert group_of(part(), board.Items(questions=("Q1",))) == "yours"


def test_a_fresh_build_with_no_failure_is_moving(kit):
    round_dir = kit()
    verified(round_dir, stage("B1"))
    commission(round_dir)
    assert group_of(part(seen=seen_of("B1"))) == "moving"


def test_a_build_with_its_check_owed_and_finish_waiting_is_moving(kit):
    round_dir = kit()
    verified(round_dir, stage("B1"))
    commission(round_dir)
    made = part(seen=seen_of("B1"))
    assert made.step("finish", "B1").state == steps.WAITING
    assert group_of(made) == "moving"


def test_a_commission_waiting_on_its_after_stage_is_moving(kit):
    round_dir = kit()
    verified(round_dir, stage("B1"), stage("B2", after=("B1",)))
    commission(round_dir, "B1")
    assert group_of(part(seen=seen_of("B1"))) == "moving"


def test_a_build_checked_and_verified_whose_finish_waits_is_stuck(kit):
    round_dir = kit()
    verified(round_dir, stage("B1"))
    commission(round_dir)
    ran(round_dir)
    build_verdict(round_dir, "publishable")
    made = part(seen=seen_of("B1"))
    first = [one for one in made.every if one.stage == "B1" and not one.settled][0]
    assert (first.step, first.state) == ("finish", "waiting")
    assert group_of(made) == "stuck"
    found = board.cells(made, board.Items())
    phrase = board.phrase(made, found, board.Items())
    assert any(one["text"].startswith("finish of B1 waits: ") for one in phrase)
    assert "B1 waits" in [one["code"] for one in phrase]
    assert "waits" in [one["code"] for one in board.phrase(
        made, found, board.Items(), stage="B1")]


def test_a_failed_cell_is_stuck(kit):
    round_dir = kit()
    verified(round_dir, stage("B1"))
    commission(round_dir)
    ran(round_dir, code=1)
    assert group_of(part(seen=seen_of("B1"))) == "stuck"


def test_a_design_changed_since_its_version_was_frozen_is_stuck(kit):
    round_dir = kit()
    verified(round_dir, stage("B1"))
    (round_dir / "design.md").write_text("# changed\n", encoding="utf-8")
    found = showing.show(ROUND, refresh=False)
    seen = checking.seen_of(found.state, ROUND, settings=own.load())
    made = board.part(found, seen)
    assert board.design_moved(made) is not None
    # B1's commission is still to come, and the moved design holds it.
    assert board.design_holds(made)
    assert group_of(made) == "stuck"
    phrase = board.phrase(made, board.cells(made, board.Items()), board.Items())
    assert "design changed" in [one["code"] for one in phrase]


def test_a_design_changed_after_every_stage_was_commissioned_is_not_stuck_for_it(kit):
    round_dir = kit()
    verified(round_dir, stage("B1"))
    commission(round_dir)
    (round_dir / "design.md").write_text("# changed\n", encoding="utf-8")
    found = showing.show(ROUND, refresh=False)
    moved = checking.seen_of(found.state, ROUND, settings=own.load())[None]
    made = board.part(found, {**seen_of("B1"), None: moved})
    assert board.design_moved(made) is not None
    assert made.step("commission", "B1").settled
    assert not board.design_holds(made)
    assert group_of(made) == "moving"


def test_a_round_whose_retro_is_ready_is_wrapping(kit):
    round_dir = kit()
    verified(round_dir, stage("B1"))
    commission(round_dir)
    build_verdict(round_dir, "publishable")
    append(round_dir, "finish.done", stage="B1", tip=TIP)
    made = part(seen={None: steps.Seen()})
    assert made.step("retro", None).state == steps.READY
    assert group_of(made) == "wrapping"


def test_the_board_orders_the_operators_rounds_by_the_operators_items_then_the_oldest_first():
    rows = [{"name": "a", "group": "moving", "mine": 0, "last_at": "2026-01-03"},
            {"name": "b", "group": "yours", "mine": 1, "last_at": "2026-01-01"},
            {"name": "c", "group": "yours", "mine": 3, "last_at": "2026-01-02"},
            {"name": "d", "group": "stuck", "mine": 0, "last_at": "2026-01-02"},
            {"name": "e", "group": "moving", "mine": 0, "last_at": "2026-01-01"}]
    assert [one["name"] for one in board.ordered(rows)] == ["c", "b", "d", "e", "a"]


# -- the phrase --------------------------------------------------------------------------

def test_the_phrase_puts_the_operators_items_then_what_went_wrong_then_what_moves(kit):
    round_dir = kit()
    verified(round_dir, stage("B1"), stage("B2"))
    commission(round_dir, "B1")
    ran(round_dir, code=1)
    made = part(seen=seen_of("B1"))
    items = board.Items(questions=("Q1", "Q2"), jobs=("B1.W1",))
    found = board.phrase(made, board.cells(made, items), items)
    assert [(one["text"], one["code"], one["weight"]) for one in found] == [
        ("2 questions", "2Q", "yours"), ("1 job for you", "1J", "yours"),
        ("check failed on B1", "B1 check failed", "bad"),
        ("B2 ready to start (lead)", "B2 start L", "moves")]


def test_a_design_sent_back_has_its_short_code(kit):
    round_dir = kit()
    fold(round_dir, stage("B1"))
    verdict(round_dir, "fold-first", kind='"design"', design=1)
    made = part()
    phrase = board.phrase(made, board.cells(made, board.Items()), board.Items())
    assert "design back" in [one["code"] for one in phrase]


def test_stage_lines_leave_the_stage_out_of_start_and_check_codes(kit):
    round_dir = kit()
    verified(round_dir, stage("B1"), stage("B2"))
    made = part()
    found = board.cells(made, board.Items())
    assert [one["code"] for one in board.phrase(
        made, found, board.Items(), stage="B1")] == ["start L"]
    commission(round_dir, "B1")
    made = part(seen=seen_of("B1"))
    found = board.cells(made, board.Items())
    assert [one["code"] for one in board.phrase(
        made, found, board.Items(), stage="B1")] == ["check B"]


def test_several_stages_ready_or_owing_checks_have_count_codes(kit):
    round_dir = kit()
    verified(round_dir, stage("B1"), stage("B2"), stage("B3"))
    made = part()
    assert "3 start L" in [one["code"] for one in board.phrase(
        made, board.cells(made, board.Items()), board.Items())]
    for stage_id in ("B1", "B2", "B3"):
        commission(round_dir, stage_id)
    made = part(seen=seen_of("B1", "B2", "B3"))
    assert "3 check" in [one["code"] for one in board.phrase(
        made, board.cells(made, board.Items()), board.Items())]


def test_a_build_verification_owed_uses_the_checker_letter(kit):
    round_dir = kit()
    verified(round_dir, stage("B1"))
    commission(round_dir)
    ran(round_dir)
    made = part(seen=seen_of("B1"))
    found = board.cells(made, board.Items())
    assert [one["code"] for one in board.phrase(
        made, found, board.Items())] == ["B1 verify C"]
    assert [one["code"] for one in board.phrase(
        made, found, board.Items(), stage="B1")] == ["verify C"]


def test_every_operator_item_in_the_phrase_has_its_short_code(kit):
    round_dir = kit()
    verified(round_dir, stage("B1", round_="kestrel/a-child"))
    made = part()
    items = board.Items(questions=tuple(f"Q{n}" for n in range(21)),
                        decisions=("B1.M1", "B1.M2"),
                        jobs=tuple(f"B1.W{n}" for n in range(9)))
    found = board.phrase(made, board.cells(made, items), items)
    assert [(one["text"], one["code"]) for one in found] == [
        ("21 questions", "21Q"), ("2 decisions", "2D"),
        ("9 jobs for you", "9J")]


@pytest.mark.parametrize(("role", "code"), [
    ("lead", "L"), ("builder", "B"), ("checker", "C"), ("worker", "worker"),
])
def test_phrase_role_codes_use_letters_only_for_the_three_named_roles(role, code):
    assert board._role_code(role) == code


def test_a_round_with_nothing_owed_says_so(kit):
    round_dir = kit()
    verified(round_dir, stage("B1", round_="kestrel/a-child"))
    made = part()
    found = board.phrase(made, board.cells(made, board.Items()), board.Items())
    assert found == [{"text": "nothing owed", "code": "-", "weight": "quiet"}]


# -- records -----------------------------------------------------------------------------

def test_a_record_fills_its_step_s_lines_on_demand(kit):
    round_dir = kit()
    verified(round_dir, stage("B1"))
    made = part()
    assert all(one["then"] == [] for one in made.groups)
    found = board.record(made, "commission", "B1", board.Items())
    told = commissioning.printed_kind(states.State(), settings=own.load())
    # The kit's round has no finished line, so its first commission takes one.
    expected = [f"moxi rounds commission {ROUND} B1 --builder NAME {told.words} "
                "--finished-line TEXT"]
    if told.kinds:
        expected.append(told.kinds)
    assert found["next"]["then"] == expected
    assert found["next"]["by"] == "lead"
    assert found["state"] == "owed"


def test_a_commission_record_names_a_builder_set_by_a_later_mark(kit):
    round_dir = kit()
    verified(round_dir, stage("B1"))
    commission(round_dir)
    step_workers.mark(ROUND, "build", stage="B1", worker="builder-2", by="lead")

    found = board.record(part(), "commission", "B1", board.Items())
    facts = {one["key"]: one["value"] for one in found["facts"]}

    assert facts["builder"] == "builder-2"


def test_a_retro_s_record_has_no_numbers(kit, monkeypatch):
    from moxi_rounds import numbers as counted

    round_dir = kit()
    verified(round_dir, stage("B1"))
    commission(round_dir)
    append(round_dir, "finish.done", stage="B1", tip=TIP)
    made = part()
    monkeypatch.setattr(counted, "of", lambda *_a, **_k: pytest.fail("counted"))
    found = board.record(made, "retro", None, board.Items())
    assert found["next"]["then"] == [f"moxi rounds verdict {ROUND} <your report>"]
    assert "numbers" not in found["next"]


def test_a_check_s_record_has_its_runs_and_ci_red_first(kit):
    round_dir = kit()
    verified(round_dir, stage("B1"))
    commission(round_dir)
    ran(round_dir, code=1)
    append(round_dir, "ci.read", stage="B1", commit=TIP, reading="red",
           workflows=[{"path": "ci.yml", "reading": "red",
                       "jobs": [{"name": "mac", "reading": "green"},
                                {"name": "linux", "reading": "red"}]}])
    found = board.record(part(seen=seen_of("B1")), "check", "B1", board.Items())
    assert [one["name"] for one in found["ci"]["jobs"]] == ["linux", "mac"]
    assert [(one["exit_code"], one["output"]) for one in found["runs"]] == [
        (1, "check-1.log")]
    assert [one["type"] for one in found["events"]] == ["check.ran", "ci.read"]
    # Each says its type in words, as the strip does.
    assert [one["words"] for one in found["events"]] == ["check ran", "CI read"]
    assert [one["of"] for one in found["events"]] == ["B1", "B1"]


def test_a_closed_round_s_card_is_read_from_its_log_alone(kit):
    round_dir = kit("fix")
    append(round_dir, "stage.declared", id="B1", repo="kestrel", branch="branch-b1",
           after=[])
    commission(round_dir)
    append(round_dir, "finish.done", stage="B1", tip=TIP)
    append(round_dir, "round.closed")
    found = showing.show(ROUND, refresh=False)
    assert found.state.status == "closed"
    made = board.card(board.part(found, {}), board.Items())
    assert made["ended"]["how"] == "closed"
    assert made["ends"] == [{"stage": "B1", "how": "landed"}]
    assert made["stages"] == {"finished": 1, "building": 0, "not_started": 0}
    assert made["kept"] == 0


def test_a_card_counts_what_the_finishes_left_and_the_strip_still_says_landed(kit):
    round_dir = kit("fix")
    append(round_dir, "stage.declared", id="B1", repo="kestrel", branch="branch-b1",
           after=[])
    commission(round_dir)
    append(round_dir, "finish.action", stage="B1", tip=TIP, id="merge", kind="merge",
           state="ok", landing="2" * 40, target_before=BASE,
           kept={"where": "~/w/.finish-main", "why": "B3: it holds work"})
    append(round_dir, "finish.done", stage="B1", tip=TIP)
    append(round_dir, "finish.kept", stage="B1", tip=TIP, what="worktree",
           where="~/w/branch-b1", why="B3: it holds work")
    append(round_dir, "finish.kept", stage="B1", tip=TIP, what="branch",
           where="branch-b1", why="its worktree was kept")
    made = board.part(showing.show(ROUND, refresh=False), {})
    assert board.card(made, board.Items())["kept"] == 3
    assert [(one["act"], one["on"]) for one in board.strip([made])] == [
        ("landed", {"step": "landed", "state": "done"})]


def test_the_page_s_events_give_a_kept_worktree_as_the_place_it_names_here(
        kit, monkeypatch, tmp_path):
    home = tmp_path / "ann"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    round_dir = kit("fix")
    append(round_dir, "stage.declared", id="B1", repo="kestrel", branch="branch-b1",
           after=[])
    commission(round_dir)
    append(round_dir, "finish.action", stage="B1", tip=TIP, id="merge", kind="merge",
           state="ok", landing="2" * 40, target_before=BASE,
           kept={"where": "~" + os.sep + "checkout", "why": "B3: it holds work"})
    append(round_dir, "finish.done", stage="B1", tip=TIP)
    append(round_dir, "finish.kept", stage="B1", tip=TIP, what="worktree",
           where="~" + os.sep + "worktree", why="B3: it holds work")
    append(round_dir, "finish.kept", stage="B1", tip=TIP, what="branch",
           where="branch-b1", why="its worktree was kept")
    made = board.part(showing.show(ROUND, refresh=False), {})
    found = [one["of"] for one in board.events_of(made, None, None)
             if one["type"] in ("finish.action", "finish.kept")]
    assert found == [
        f"B1 merge: ok, landing {'2' * 12}, kept {home / 'checkout'}: B3: it holds work",
        f"B1 worktree {home / 'worktree'}: B3: it holds work",
        "B1 branch branch-b1: its worktree was kept"]


# -- which step an event belongs to ------------------------------------------------------

def test_every_type_of_event_rounds_writes_has_a_place_in_the_table():
    assert set(board.EVENT_STEPS) == set(events.TYPES)


@pytest.mark.parametrize(("event", "expected"), [
    ({"type": "build.dropped", "stage": "B2"}, ("commission", "B2")),
    ({"type": "build.handed_in", "stage": "B2", "state": "done"}, ("verify-build", "B2")),
    ({"type": "build.level", "stage": "B2", "level": "Plain"}, ("commission", "B2")),
    ({"type": "drive.did", "stage": "B2", "step": "fix"}, ("fix", "B2")),
    ({"type": "drive.ended", "stage": "B2", "step": "verify-build"}, ("verify-build", "B2")),
    ({"type": "ruling.recorded", "rules": "B1.M2"}, ("ratify", None)),
    ({"type": "decision.settled", "id": "B1.M2"}, ("ratify", None)),
    ({"type": "decision.raised", "id": "B1.M2"}, ("ratify", None)),
    ({"type": "ruling.recorded", "rules": "Q1"}, ("docket", None)),
    ({"type": "question.asked", "id": "Q1"}, ("docket", None)),
    ({"type": "verdict.recorded", "kind": "build", "stage": "B1"},
     ("verify-build", "B1")),
    ({"type": "verdict.recorded", "kind": "design", "design": 2}, ("verify-design", None)),
    ({"type": "check.ran", "stage": "B1", "step": "check.local"}, ("check", "B1")),
    ({"type": "check.ran", "stage": "B1", "step": "staging"}, ("staging", "B1")),
    ({"type": "finding.marked", "id": "B3.L2"}, ("verify-build", "B3")),
    ({"type": "wait.marked", "id": "B1.W1"}, ("close", None)),
    ({"type": "finish.done", "stage": "B1"}, ("finish", "B1")),
    ({"type": "finish.kept", "stage": "B1"}, ("finish", "B1")),
    ({"type": "step.claimed", "step": "verify-design"}, ("verify-design", None)),
    ({"type": "step.worker", "step": "build", "stage": "B1"}, ("build", "B1")),
    ({"type": "step.worker", "step": "verify-design", "stage": None},
     ("verify-design", None)),
    ({"type": "repair"}, (None, None)),
])
def test_an_event_belongs_to_the_step_its_fields_say(event, expected):
    assert board.event_step(event) == expected


# -- the strip ---------------------------------------------------------------------------

@pytest.mark.parametrize(("event", "words"), [
    ({"type": "finish.done"}, "landed"),
    ({"type": "ci.read", "reading": "red"}, "CI red"),
    ({"type": "check.ran", "step": "check.local", "exit_code": 0}, "local check passed"),
    ({"type": "verdict.recorded", "stage": "B1", "verdict": "publishable",
      "pass": "re-check"}, "re-check passed"),
    ({"type": "verdict.recorded", "stage": "B1", "verdict": "publishable",
      "pass": "drift"}, "drift re-check passed"),
    ({"type": "verdict.recorded", "stage": "B1", "verdict": "fold-first"}, "sent back"),
    ({"type": "build.commissioned"}, "commissioned"),
    ({"type": "build.handed_in", "stage": "B1", "state": "done"}, "handed in"),
    ({"type": "build.level", "stage": "B1", "level": "Plain"}, "level set"),
    ({"type": "stage.parked", "stage": "B1", "state": "parked"}, "park marked"),
    # A log from before the park mark keeps its hold marks, said the same way.
    ({"type": "hold.marked", "stage": "B1", "state": "held"}, "park marked"),
    ({"type": "drive.did", "stage": "B1", "step": "fix"}, "driver acted"),
    ({"type": "drive.ended", "stage": "B1", "step": "fix"}, "queue job ended"),
    ({"type": "finding.marked", "id": "B1.L2", "state": "fixed"}, "B1.L2 marked fixed"),
    ({"type": "build.dropped"}, "dropped"),
    ({"type": "verdict.recorded", "stage": "B1", "verdict": "publishable",
      "pass": "full"}, "verify passed"),
    ({"type": "brief.sized", "stage": "B1", "slice": 2}, "brief sized"),
    ({"type": "ruling.recorded", "id": "B1.M2", "rules": "B1.M2"}, "ruling recorded"),
    ({"type": "ci.read", "reading": "green"}, "CI green"),
    ({"type": "check.sending"}, "check being sent to a cloud session"),
    ({"type": "check.sent"}, "send to a cloud session ended"),
    ({"type": "check.unfinished"}, "check in a cloud session not finished"),
    ({"type": "wait.marked", "id": "B1.W1", "state": "done"}, "job marked done"),
    ({"type": "finish.action", "stage": "B1", "id": "merge", "kind": "merge",
      "state": "ok"}, "finish: merge ok"),
    ({"type": "later.type_of_event", "stage": "B1"}, "later type of event"),
])
def test_an_act_is_said_in_words(event, words):
    assert board.act_words(event) == words


@pytest.mark.parametrize("kind", sorted(events.TYPES))
def test_no_type_of_event_is_said_by_its_name(kind):
    words = board.act_words({"type": kind, "stage": "B1"})
    assert words and words != kind and "." not in words and "_" not in words


def test_the_strip_holds_the_newest_acts_and_the_stage_as_it_reads_now(kit):
    round_dir = kit()
    verified(round_dir, stage("B1"), stage("B2"))
    commission(round_dir, "B1")
    commission(round_dir, "B2")
    ran(round_dir, "B1")
    made = part(seen=seen_of("B1", "B2"))
    found = board.strip([made], size=1)
    assert [(one["stage"], one["act"]) for one in found] == [("B1", "check passed")]
    assert found[0]["on"] == {"step": "verify-build", "state": "ready"}
    assert found[0]["builder"] == "builder-1"
    assert found[0]["workers"] == []
    assert [one["step_state"] for one in found[0]["cells"]][:2] == ["done", "done"]
    assert found[0]["steps"][:3] == ["commission", "build", "check"]
    assert len(found[0]["steps"]) == len(found[0]["cells"])
    assert [one["stage"] for one in board.strip([made])] == ["B1", "B2"]
    commissions = [event["n"] for event in made.state.history
                   if event["type"] == "build.commissioned"]
    assert [one["build"] for one in board.strip([made])] == commissions


def test_the_strip_carries_the_exact_builds_workers(kit):
    round_dir = kit()
    verified(round_dir, stage("B1"))
    commission(round_dir)
    commissioned = next(one for one in board.acts(part())
                        if one["build"].stage == "B1")["build"]
    build = workers.build_id(showing.show(ROUND, refresh=False).state, commissioned)
    append(round_dir, "build.claimed", stage="B1", build=build, role="builder",
           harness="codex", session="session-1", act="a" * 16, sole=True)
    append(round_dir, "act.agent", act="a" * 16, agent="thread-1")
    [found] = board.strip([part()])
    assert [(one["role"], one["harness"], one["session"], one["agent"],
             one["known"], one["ended"]) for one in found["workers"]] == [
        ("builder", "codex", "session-1", "thread-1", True, None)]


def _day_part(history: list[dict]) -> board.Part:
    """A part of `ROUND` whose log is `history`, for the day's acts alone."""
    found = types.SimpleNamespace(state=types.SimpleNamespace(history=history),
                                  name=ROUND, project="kestrel")
    return board.Part(found=found, seen={}, every=(), groups=())


def _event(n: int, at: str, kind: str, **fields) -> dict:
    return {"n": n, "at": at, "type": kind, **fields}


def test_the_days_acts_are_the_build_events_since_the_cutoff_newest_first(kit):
    round_dir = kit()
    verified(round_dir, stage("B1"))
    commission(round_dir)
    ran(round_dir, code=1)
    build_verdict(round_dir, "fold-first")
    append(round_dir, "build.handed_in", stage="B1", state="done", block="state: done")
    acts = board.day_acts(part(), board.day_since())
    assert [(one["stage"], one["kind"], one["act"]) for one in acts] == [
        ("B1", "build", "handed in"), ("B1", "build", "sent back"),
        ("B1", "build", "check failed"), ("B1", "build", "commissioned")]
    assert {one["round"] for one in acts} == {ROUND}
    assert {one["project"] for one in acts} == {"kestrel"}
    assert [one["n"] for one in acts] == sorted((one["n"] for one in acts), reverse=True)
    # The design's verdict names no stage, and the round's opening is no build's event.
    assert board.day_acts(part(), "9999-01-01T00:00:00Z") == ()


def test_the_days_acts_stop_at_the_first_event_before_the_cutoff():
    history = [_event(1, "2026-12-25T01:00:00Z", "build.commissioned", stage="B1"),
               _event(2, "2026-12-24T07:00:00Z", "build.handed_in", stage="B1"),
               _event(3, "2026-12-25T09:00:00Z", "check.ran", stage="B1", exit_code=0,
                      step="check"),
               _event(4, "2026-12-25T10:00:00Z", "queue.join", stage="B1"),
               _event(5, "2026-12-25T10:30:00Z", "question.asked", id="Q1")]
    acts = board.day_acts(_day_part(history), "2026-12-25T00:00:00Z")
    # Event 2 is older than the cutoff, so the reading stops there: event 1 isn't read.
    assert [(one["n"], one["kind"], one["act"]) for one in acts] == [
        (4, "landing", "joined the queue"), (3, "build", "check passed")]
    assert board.day_since("2026-12-25T10:00:00Z") == "2026-12-24T10:00:00Z"


def test_a_build_the_queue_landed_reads_as_one_landing():
    history = [_event(1, "2026-12-25T08:00:00Z", "build.commissioned", stage="B1"),
               _event(2, "2026-12-25T09:00:00Z", "queue.join", stage="B1"),
               _event(3, "2026-12-25T09:10:00Z", "queue.batch", stage="B1"),
               _event(4, "2026-12-25T09:30:00Z", "finish.action", stage="B1"),
               _event(5, "2026-12-25T09:30:00Z", "finish.done", stage="B1"),
               _event(6, "2026-12-25T09:30:00Z", "queue.landed", stage="B1"),
               # A later build of the stage, landed by its own finish.
               _event(7, "2026-12-25T10:00:00Z", "build.commissioned", stage="B1"),
               _event(8, "2026-12-25T10:30:00Z", "finish.done", stage="B1"),
               _event(9, "2026-12-25T10:40:00Z", "build.dropped", stage="B2")]
    acts = board.day_acts(_day_part(history), "2026-12-25T00:00:00Z")
    assert [(one["n"], one["kind"], one["act"]) for one in acts] == [
        (9, "build", "dropped"), (8, "build", "landed"), (7, "build", "commissioned"),
        (6, "landing", "landed by the queue"), (3, "landing", "batched"),
        (2, "landing", "joined the queue"), (1, "build", "commissioned")]


def test_the_days_list_is_every_rounds_acts_newest_first_cut_at_its_size():
    one = [{"round": "a", "n": n, "at": f"2026-12-25T0{n}:00:00Z"} for n in (1, 5, 7)]
    other = [{"round": "b", "n": n, "at": f"2026-12-25T0{n}:00:00Z"} for n in (2, 3)]
    old = [{"round": "c", "n": 1, "at": "2026-12-23T00:00:00Z"}]
    made = board.day_of([one, other, old], "2026-12-24T00:00:00Z")
    assert [(act["round"], act["n"]) for act in made] == [
        ("a", 7), ("a", 5), ("b", 3), ("b", 2), ("a", 1)]
    assert len(board.day_of([one, other], "2026-12-24T00:00:00Z", size=2)) == 2
    assert board.DAY_MAX == 100


def test_a_dropped_build_has_a_done_dropped_terminal_step_in_the_strip(kit):
    round_dir = kit()
    verified(round_dir, stage("B1"))
    commission(round_dir)
    append(round_dir, "build.dropped", stage="B1")
    made = part()
    assert board.strip([made])[0]["on"] == {"step": "dropped", "state": "done"}


# -- the passage -------------------------------------------------------------------------

PROSE = ("Some words first.\n\n"
         "Q1 is the question of the columns: " + ASKED + "\n\n"
         "Nothing about it here.\n\n"
         "Another paragraph that names Q1 again.\n\n"
         "And Q10, which is another question.\n\n")


def test_the_passage_is_the_paragraphs_naming_the_question_quoting_it_first(kit):
    round_dir = kit()
    fold(round_dir, question("Q1"), stage("B1"), prose=PROSE)
    pointer = "file:versions/design-v1.md#Q1"
    found = board.passage(round_dir, pointer, "Q1", text=ASKED, max_chars=2000)
    assert found.split("\n\n") == [f"Q1 is the question of the columns: {ASKED}",
                                   "Another paragraph that names Q1 again."]


def test_the_passage_is_cut_to_its_size(kit):
    round_dir = kit()
    fold(round_dir, question("Q1"), stage("B1"), prose=PROSE)
    found = board.passage(round_dir, "file:versions/design-v1.md#Q1", "Q1", max_chars=20)
    assert len(found) == 20 and found.endswith("…")


@pytest.mark.parametrize("pointer", ["file:versions/design-v9.md#Q1", PTR, None,
                                     "file:../../outside.md#Q1"])
def test_no_passage_where_the_pointer_names_no_file_of_the_round(kit, pointer):
    round_dir = kit()
    assert board.passage(round_dir, pointer, "Q1", max_chars=200) is None


def test_no_passage_where_no_paragraph_names_the_question(kit):
    round_dir = kit()
    fold(round_dir, question("Q2"), stage("B1"), prose="Nothing named.\n\n")
    assert board.passage(round_dir, "file:versions/design-v1.md#Q2", "Q7",
                         max_chars=200) is None


# -- parity with rounds' own reads -------------------------------------------------------

def _kit_rounds(kit) -> None:
    round_dir = kit()
    verified(round_dir, question("Q1", '["B2"]'), stage("B1"), stage("B2"))
    commission(round_dir, "B1")


def test_each_cell_says_the_state_steps_gives_and_none_where_it_gives_none(kit):
    _kit_rounds(kit)
    made = part(seen=seen_of("B1"))
    columns = board.columns([made.state.steps])
    found, _folds = board.lines(made, columns, board.Items())
    for line in found:
        for column, one in zip(columns, line["cells"], strict=True):
            stage_id = line["stage"] if column["part"] == "stage" else None
            if column["id"] == "close" or (column["part"] != "stage"
                                           and line["kind"] != "round"):
                continue
            step = made.step(column["id"], stage_id)
            assert (one is None) == (step is None)
            if step is not None:
                assert one["step_state"] == step.state


def test_each_group_next_gives_has_its_state_and_by_on_its_cell(kit):
    _kit_rounds(kit)
    found = showing.show(ROUND, refresh=False)
    seen = checking.seen_of(found.state, ROUND, settings=own.load())
    made = board.part(found, seen)
    cells = board.cells(made, board.Items())
    for one in next_step.read(ROUND)["groups"]:
        got = cells[(one["step"], one["stage"])]
        assert got["step_state"] == one["state"]
        if one["by"] is not None:
            assert got["by"] == one["by"]


def test_the_round_line_is_here_at_the_step_the_listing_gives(kit):
    _kit_rounds(kit)
    found = showing.show(ROUND, refresh=False)
    seen = checking.seen_of(found.state, ROUND, settings=own.load())
    made = board.part(found, seen)
    [row] = listing.rounds(refresh=False).rounds
    columns = board.columns([made.state.steps])
    first = board.lines(made, columns, board.Items())[0][0]
    here = [(column["id"], first["stage"] if column["part"] == "stage" else None)
            for column, one in zip(columns, first["cells"], strict=True)
            if one and one["here"]]
    assert (row.step["step"], row.step["stage"]) in here


def test_the_close_record_gives_what_the_close_waits_for_as_the_close_reads_it(kit):
    _kit_rounds(kit)
    found = showing.show(ROUND, refresh=False)
    settings = own.load()
    seen = checking.seen_of(found.state, ROUND, settings=settings)
    made = board.part(found, seen)
    got = board.record(made, "close", None, board.Items(), settings=settings)["close"]
    assert got
    assert got == list(closing.waits(found.state, on_closed=found.on_closed, seen=seen,
                                     ratify=closing.ratify_of(settings, ROUND)))


def test_the_operators_cells_count_what_waits_on_the_operator_for_the_round(kit):
    _kit_rounds(kit)
    waited = listing.waiting(refresh=False).data()
    value = {"questions": waited["open"], "decisions": waited["decisions"],
             "waits": waited["waits"]}
    items = board.items_of(value, ROUND)
    made = part(seen=seen_of("B1"))
    yours = sum(one["count"] for one in board.cells(made, items).values()
                if one["state"] == "yours")
    assert yours == items.count == len(items.questions)
    assert items.questions == ("Q1",)


def test_an_install_step_is_the_directors_switch_and_not_the_operators(kit):
    kit()
    view = switch_state(install_switch(), switch_stage_finished("B1"))
    body = dict(index._switches(view))["N1"]
    restored = switches.from_body("N1", body)
    found = dataclasses.replace(switch_shown(view), settings=own.load(),
                                project_lead="round-lead")
    made = board.part(found, {}, models={})

    assert restored.kind == switches.INSTALL
    assert switches.obligation(restored).by == switches.DIRECTOR
    assert listing.operator_owes(body) is None
    close = board.close_cell(made, board.Items())
    assert (close["state"], close["word"], close["by"]) == (
        "owed", "switch", "round-lead")


# -- each stage's facts and the round's versions -----------------------------------------

def line_of(made: board.Part, stage_id: str, reader=None) -> dict:
    found, _folds = board.lines(made, board.columns([made.state.steps]), board.Items(),
                                reader=reader)
    return next(one for one in found if one["stage"] == stage_id)


def test_a_line_serves_its_stage_s_after_repo_and_commission_waits_by_kind(kit):
    round_dir = kit()
    verified(round_dir, question("Q1", '["B2"]'), stage("B1"), stage("B2", after=("B1",)))
    made = part()
    first = line_of(made, "B1")
    assert first["kind"] == board.ROUND_LINE
    assert first == {**first, **dict(repo="kestrel", round=None, after=[], needs=[],
                                     waits=[])}
    held = line_of(made, "B2")
    assert held["after"] == ["B1"]
    assert [(one["kind"], one["subject"]) for one in held["waits"]] == [
        ("question", "Q1"), ("after", "B1")]
    assert held["waits"][1]["reason"] == "B2 waits for B1, which is not finished"
    assert held["waits"][1]["fix"] == f"moxi rounds next {ROUND}"


def test_a_stage_with_a_build_waits_on_nothing(kit):
    round_dir = kit()
    verified(round_dir, stage("B1"), stage("B2"))
    commission(round_dir, "B1")
    assert line_of(part(seen=seen_of("B1")), "B1")["waits"] == []


def test_a_child_round_s_stage_names_the_round_and_what_holds_it(kit):
    round_dir = kit()
    verified(round_dir, question("Q1", '["B1"]'), stage("B1", round_="kestrel/a-child"),
             stage("B2"))
    found = line_of(part(), "B1")
    assert found == {**found, **dict(round="kestrel/a-child", repo=None)}
    assert [(one["kind"], one["subject"]) for one in found["waits"]] == [("question", "Q1")]


@pytest.mark.parametrize("reads", ["finished", "waiting", "gone"])
def test_each_need_is_served_with_how_its_round_s_log_reads_it(kit, reads):
    round_dir = kit()
    need = "kestrel/other-round:B3"
    verified(round_dir, stage("B1") + f'\nneeds = ["{need}"]', stage("B2"))
    asked = []

    def reader(one):
        asked.append(one)
        return reads

    found = line_of(part(), "B1", reader=reader)
    assert found["needs"] == [{"need": need, "state": reads}]
    assert asked == [need]


def test_a_need_on_a_round_that_cannot_be_found_reads_waiting(kit):
    round_dir = kit()
    need = "kestrel/no-such-round:B3"
    verified(round_dir, stage("B1") + f'\nneeds = ["{need}"]', stage("B2"))
    found = line_of(part(), "B1")
    assert found["needs"] == [{"need": need, "state": "waiting"}]
    assert [(one["kind"], one["subject"]) for one in found["waits"]] == [("need", need)]


def test_a_round_serves_when_it_opened_and_each_frozen_version(kit):
    round_dir = kit()
    fold(round_dir, stage("B1"))
    fold(round_dir, stage("B1"))
    made = part()
    value = board.round_value(made, board.columns([made.state.steps]), board.Items(),
                              step=None, counts={})
    opened = next(one["at"] for one in made.state.history
                  if one["type"] == "round.opened")
    assert value["opened_at"] == opened
    assert [one["n"] for one in value["versions"]] == [1, 2]
    assert value["versions"] == [{"n": one.n, "at": one.at} for one in made.state.versions]
    assert all(one["at"] for one in value["versions"])


def test_a_round_serves_its_parked_stages_with_what_parks_each(kit):
    round_dir = kit()
    verified(round_dir, stage("B1"), stage("B2"))
    # B1 under an old hold mark, from a log written before the park mark.
    append(round_dir, "hold.marked", stage="B1", state="held", record="comms:9")
    commission(round_dir, "B2")
    append(round_dir, "build.level", stage="B2", kind="backlog", level="parked",
           as_set={"runs": "never", "lands_while_paused": False, "side": "after"},
           rank=0, reason="later work", by="operator")
    made = part()
    held = [{"stage": one, **parked.of(made.state, None, one).data()}
            for one in ("B1", "B2")]

    value = board.round_value(made, board.columns([made.state.steps]), board.Items(),
                              step=None, counts={}, on_hold=held)

    assert [(one["stage"], one["whose"], one["said"]) for one in value["on_hold"]] == [
        ("B1", "stage", "own mark, record comms:9"),
        ("B2", "level", "level parked, kind backlog, reason later work")]


def test_a_round_s_value_is_handed_what_needs_every_round_without_its_log(kit):
    """`handed` lays other columns, workers, counts, stalls and holds over a value as
    `round_value` makes it with them, and gives the value itself when nothing differs."""
    round_dir = kit()
    verified(round_dir, stage("B1"), stage("B2"))
    commission(round_dir, "B1")
    append(round_dir, "hold.marked", stage="B2", state="held", record="comms:9")
    append(round_dir, "build.claimed", stage="B1", build="0123456789abcdef", role="build",
           harness="claude", session="s-1", act="a-1")
    made = part()
    own = board.columns([made.state.steps])
    wide = board.columns([made.state.steps,
                          [{"step": "their-own-step", "kind": "user", "command": "x"}]])
    known = workers.read({made.name: made.state.history})
    listed = {"counts": {"open": 2}, "stalls": [{"stage": "B1", "days": 3}],
              "on_hold": [{"stage": "B2", **parked.of(made.state, None, "B2").data()}]}
    bare = board.round_value(made, own, board.Items(), step=None, counts={},
                             known=workers.read({}))
    builds_ = board.line_builds(made, bare)
    assert "0123456789abcdef" in builds_ and None in builds_

    given = board.handed(bare, own, builds_, wide, known=known, **listed)
    assert given == board.round_value(made, wide, board.Items(), step=None, known=known,
                                      **listed)
    assert any(line["workers"] for line in given["lines"])
    again = board.handed(given, wide, builds_, wide, known=known, **listed)
    assert again is given
    # Back under its own columns with nothing handed it is the value it was made as.
    assert board.handed(given, wide, builds_, own, known=workers.read({}), counts={},
                        stalls=(), on_hold=()) == bare


def test_a_fix_round_with_no_design_serves_when_it_opened_and_no_versions(kit):
    kit("fix")
    made = part()
    value = board.round_value(made, board.columns([made.state.steps]), board.Items(),
                              step=None, counts={})
    assert value["opened_at"] is not None
    assert (value["versions"], value["version"]) == ([], None)
    assert value["lines"][0]["waits"] == []


def test_the_fix_step_has_no_column_and_its_worker_record_breaks_nothing(kit):
    round_dir = kit()
    verified(round_dir, stage("B1"))
    commission(round_dir)
    append(round_dir, "verdict.recorded", kind="build", verdict="fold-first", stage="B1",
           head=TIP, by="checker", model="m", report="report.md", findings=[
               {"id": "L2", "severity": "major", "state": "open", "text": "a slip",
                "goes": "fix"}], decisions=[])
    append(round_dir, step_workers.EVENT, step="fix", stage="B1", worker="fixer-1",
           role="builder")
    made = part(seen=seen_of("B1"))
    columns = board.columns([made.state.steps])

    assert "fix" not in [one["id"] for one in columns]
    assert cell_of(made, "fix", "B1")["state"] == "owed"
    value = board.round_value(made, columns, board.Items(), step=None, counts={})
    assert "fix" not in [one["column"] for line in value["lines"]
                         for one in line["cells"] if "column" in one]
    found = board.record(made, "verify-build", "B1", board.Items())
    assert [one["id"] for one in found["findings"]["open"]] == ["B1.L2"]
    assert "goes" not in found["findings"]["open"][0]
