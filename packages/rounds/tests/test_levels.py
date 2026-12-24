"""The urgency levels as configured, the level a stage's open build is at, and the note
`moxi config rounds check` prints of an open build whose recorded level the config has
changed under it."""

from __future__ import annotations

import json

import pytest
from moxi import cli, config

from moxi_rounds import events, levels, log, opening, settings

ROUND = "proj-a/a-round"
T1 = "2026-01-01T00:00:00Z"
BASE = "0" * 40


def _levels_toml(table: dict) -> str:
    lines = []
    for name, entry in table.items():
        lines.append(f"[levels.{name}]")
        lines += [f"{key} = {json.dumps(value)}" for key, value in entry.items()]
    return "\n".join(lines) + "\n[kinds.any]\nlevel = \"normal\"\n"


#: A config whose levels moved since a build's level was set: `hotfix` is gone and
#: `low` now runs alone before `normal`.
MOVED = {"critical": {"order": 1, "runs": "alone"},
         "low": {"order": 2, "runs": "alone"},
         "priority": {"order": 3, "runs": "batched"},
         "normal": {"order": 4, "runs": "batched", "plain": True},
         "parked": {"order": 5, "runs": "never"}}


@pytest.fixture
def a_round(tmp_path, add_project, capsys):
    """One open round of `proj-a` with stages B1 to B4 declared; returns its log."""
    add_project("proj-a", notes_root=tmp_path / "notes")
    opening.open_round(ROUND, description="a placeholder round", by="planner",
                       flow="fix", at=T1)
    path = log.round_log(tmp_path / "notes" / "rounds" / "a-round")
    for stage in ("B1", "B2", "B3", "B4"):
        log.append(path, "stage.declared",
                   {"id": stage, "repo": "proj-a", "branch": f"branch-{stage.lower()}"},
                   by="planner")
    capsys.readouterr()
    return path


def commission(path, stage):
    log.append(path, "build.commissioned",
               {"stage": stage, "repo": "proj-a", "branch": f"branch-{stage.lower()}",
                "base": BASE, "target": "main", "builder": "builder-1",
                "build": "0123456789abcdef", "worktree": "/w/" + stage}, by="lead")


def urgent(path, stage):
    log.append(path, "queue.urgent", {"stage": stage, "by": "lead"}, by="lead")


def by_hand(path, event_type, **fields):
    """Write a line of `kind` by hand, as a later rounds would: no check of its type."""
    lines = path.read_text(encoding="utf-8").splitlines()
    line = {"v": events.VERSION, "n": len(lines) + 1, "at": T1, "actor": "lead",
            "type": event_type, **fields}
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(line) + "\n")


def level_line(path, stage, level, *, runs="batched", side="before", rank=0, **more):
    by_hand(path, "build.level", stage=stage, kind="ruled", level=level,
            as_set={"runs": runs, "lands_while_paused": False, "side": side, **more},
            rank=rank, reason="it unblocks B3", by="lead")


# -- the levels as configured ------------------------------------------------------------

def test_levels_gives_the_shipped_levels_in_order_each_saying_whether_it_asks(fenced):
    rows = [one.row() for one in levels.configured()]
    assert [(row["name"], row["order"], row["runs"], row["plain"], row["asks"])
            for row in rows] == [
        ("critical", 1, "alone", False, True), ("priority", 2, "batched", False, False),
        ("normal", 3, "batched", True, False), ("low", 4, "batched", False, False),
        ("parked", 5, "never", False, False)]
    assert all(row["doc"] for row in rows)


def test_below_is_the_highest_batched_level_that_does_not_ask(fenced, write_config):
    assert levels.below(levels.configured()).name == "priority"
    write_config(_levels_toml({
        "critical": {"order": 1, "runs": "alone", "asks": True},
        "priority": {"order": 2, "runs": "batched", "asks": True},
        "normal": {"order": 3, "runs": "batched", "plain": True},
        "parked": {"order": 4, "runs": "never"}}))
    found = levels.configured()
    assert levels.below(found).name == "normal"
    assert [one.unanswered for one in found] == ["below", "below", None, None]


def test_side_places_a_level_against_the_plain_one(fenced):
    found = levels.configured()
    assert [levels.side(found, name) for name in ("critical", "normal", "parked", "gone")
            ] == ["before", "plain", "after", None]


# -- the level of a stage's open build ---------------------------------------------------

def test_a_recorded_level_is_all_that_is_read_whatever_urgent_mark_stands_beside_it(
        a_round):
    commission(a_round, "B1")
    urgent(a_round, "B1")
    level_line(a_round, "B1", "priority", rank=5)
    commission(a_round, "B2")
    level_line(a_round, "B2", "low", side="after")
    urgent(a_round, "B2")
    one, two = levels.build_levels([(ROUND, "B1"), (ROUND, "B2")])
    assert one == {"level": "priority", "order": 2, "rank": 5, "configured": True,
                   "old_urgent": False,
                   "as_set": {"runs": "batched", "lands_while_paused": False,
                              "side": "before"}}
    assert (two["level"], two["order"], two["rank"], two["old_urgent"]) == (
        "low", 4, 0, False)


def test_the_newest_level_line_of_the_open_build_is_read(a_round):
    commission(a_round, "B1")
    level_line(a_round, "B1", "low", side="after")
    level_line(a_round, "B1", "priority")
    level_line(a_round, "B2", "critical", runs="alone")
    assert levels.build_levels([(ROUND, "B1")])[0]["level"] == "priority"


def test_a_level_appended_through_the_log_is_read_as_one_written_by_hand(a_round):
    commission(a_round, "B1")
    level_line(a_round, "B1", "priority", rank=5)
    commission(a_round, "B2")
    log.append(a_round, levels.LEVEL,
               {"stage": "B2", "build": "0123456789abcdef", "kind": "ruled",
                "level": "priority",
                "as_set": {"runs": "batched", "lands_while_paused": False,
                           "side": "before"},
                "rank": 5, "reason": "it unblocks B3", "by": "lead"}, by="lead")
    by_hand_read, appended = levels.build_levels([(ROUND, "B1"), (ROUND, "B2")])
    assert appended == by_hand_read and appended["level"] == "priority"


def test_an_urgent_mark_and_no_level_reads_old_urgent_at_the_plain_level(a_round):
    commission(a_round, "B1")
    urgent(a_round, "B1")
    assert levels.build_levels([(ROUND, "B1")]) == [{
        "level": "normal", "order": 3, "rank": 0, "configured": True, "old_urgent": True,
        "as_set": {"runs": "batched", "lands_while_paused": False, "side": "plain"}}]


def test_a_stage_with_neither_or_no_open_build_or_a_mark_of_no_known_state_gives_none(
        a_round):
    commission(a_round, "B1")
    by_hand(a_round, "hold.marked", stage="B3", by="lead", reason="backlog")
    commission(a_round, "B4")
    level_line(a_round, "B4", "priority")
    log.append(a_round, "build.dropped", {"stage": "B4"}, by="lead")
    assert levels.build_levels([(ROUND, stage) for stage in ("B1", "B2", "B3", "B4")]
                               ) == [None, None, None, None]


def test_a_build_that_landed_gives_none_for_a_level_as_for_an_urgent_mark(a_round):
    commission(a_round, "B1")
    level_line(a_round, "B1", "priority")
    commission(a_round, "B2")
    urgent(a_round, "B2")
    for stage in ("B1", "B2"):
        by_hand(a_round, "queue.landed", stage=stage, by="lander")
    assert levels.build_levels([(ROUND, "B1"), (ROUND, "B2")]) == [None, None]


@pytest.mark.parametrize("ending", ["round.closed", "round.dropped"])
def test_a_round_that_ended_gives_none_for_an_urgent_mark_as_for_a_level(a_round, ending):
    commission(a_round, "B1")
    urgent(a_round, "B1")
    commission(a_round, "B2")
    level_line(a_round, "B2", "priority")
    by_hand(a_round, ending, by="lead")
    assert levels.build_levels([(ROUND, "B1"), (ROUND, "B2")]) == [None, None]


def test_a_level_line_from_before_the_commission_is_not_the_builds(a_round):
    level_line(a_round, "B1", "priority")
    commission(a_round, "B1")
    assert levels.build_levels([(ROUND, "B1")]) == [None]


def test_a_level_gone_or_now_on_the_other_side_stands_at_the_edge_of_its_side(
        a_round, write_config):
    for stage in ("B1", "B2", "B3"):
        commission(a_round, stage)
    level_line(a_round, "B1", "hotfix")
    level_line(a_round, "B2", "low", side="after")
    level_line(a_round, "B3", "priority")
    write_config(_levels_toml(MOVED))
    hotfix, low, priority = levels.build_levels([(ROUND, s) for s in ("B1", "B2", "B3")])
    assert (hotfix["order"], hotfix["configured"]) == (3.5, False)
    assert (low["order"], low["configured"]) == (4.5, False)
    assert low["as_set"]["side"] == "after"
    assert (priority["order"], priority["configured"]) == (3, True)


def test_build_levels_raises_for_a_round_it_cannot_read(a_round):
    from moxi_rounds.errors import RoundsError

    with pytest.raises(RoundsError):
        levels.build_levels([("proj-a/no-such-round", "B1")])


# -- the note of an open build whose level the config changed ----------------------------

def _moved_builds(a_round, write_config):
    for stage in ("B1", "B2", "B3"):
        commission(a_round, stage)
    level_line(a_round, "B1", "hotfix")
    level_line(a_round, "B2", "low", side="after")
    level_line(a_round, "B3", "priority")
    return write_config(_levels_toml(MOVED))


def test_config_rounds_check_names_each_open_build_whose_level_moved_and_passes(
        a_round, write_config, capsys):
    _moved_builds(a_round, write_config)
    assert cli.main(["config", "rounds", "check"]) == 0
    notes = [line for line in capsys.readouterr().err.splitlines()
             if "is at level" in line]
    assert notes == [
        f"note: {ROUND} B1 is at level hotfix, which is no longer configured; kept as "
        "set: batched, before normal",
        f"note: {ROUND} B2 is at level low, which now declares other values; kept as "
        "set: batched, after normal"]


def test_the_note_leaves_out_a_round_whose_log_cannot_be_read(
        a_round, write_config, capsys):
    _moved_builds(a_round, write_config)
    by_hand(a_round, "build.level", stage="B1")
    with a_round.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"v": events.VERSION + 1, "n": 99, "at": T1, "actor": "x",
                             "type": "build.level"}) + "\n")
    assert cli.main(["config", "rounds", "check"]) == 0
    assert "is at level" not in capsys.readouterr().err


def test_the_note_is_not_printed_by_config_set_or_the_doctor(
        a_round, write_config, capsys):
    _moved_builds(a_round, write_config)
    config.set_value("rounds", "defaults.flow", "small", by="test")
    assert "is at level" not in capsys.readouterr().err
    doctor: dict = {"__name__": "moxi.doctor._run"}
    exec("def run(config, schema, check):\n"
         "    return config._check_config('rounds', schema, check)\n", doctor)
    doctor["run"](config, settings.schema(), "moxi_rounds.settings:check_text")
    assert "is at level" not in capsys.readouterr().err


def test_the_core_still_names_the_check_the_note_is_printed_under():
    import inspect

    assert inspect.isfunction(config._check_config)
    assert config._check_config.__module__ == "moxi.config"


PARKED = {"level": "parked", "order": 5, "rank": 0, "configured": True,
          "old_urgent": False,
          "as_set": {"runs": "never", "lands_while_paused": False, "side": "after"}}


def test_a_stage_with_no_open_build_that_a_park_mark_covers_is_at_the_never_level(
        a_round):
    project_log = log.project_log(a_round.parent.parent)
    by_hand(a_round, "stage.parked", stage="B1", state="parked", reason="backlog")
    by_hand(a_round, "hold.marked", stage="B2", state="held", record="comms:1")
    log.append(project_log, "stage.parked", {"state": "parked", "record": "comms:2"},
               by="lead")
    by_hand(a_round, "stage.parked", stage="B4", state="released", record="comms:3")
    assert levels.build_levels([(ROUND, stage) for stage in ("B1", "B2", "B3", "B4")]
                               ) == [PARKED, PARKED, PARKED, None]


def test_an_open_build_is_read_by_its_level_whatever_mark_covers_it(a_round):
    commission(a_round, "B1")
    level_line(a_round, "B1", "low", side="after")
    by_hand(a_round, "stage.parked", stage="B1", state="parked", reason="backlog")
    assert levels.build_levels([(ROUND, "B1")])[0]["level"] == "low"


def test_a_projects_log_unread_is_raised_only_where_the_answer_needs_it(a_round):
    from moxi_rounds.errors import Unreadable

    commission(a_round, "B1")
    by_hand(a_round, "stage.parked", stage="B2", state="parked", reason="backlog")
    with log.project_log(a_round.parent.parent).open("ab") as fh:
        fh.write(b"not an event\n")
    assert levels.build_levels([(ROUND, "B1"), (ROUND, "B2")]) == [None, PARKED]
    with pytest.raises(Unreadable):
        levels.build_levels([(ROUND, "B3")])



def landed(path, stage):
    """The stage's build, landed by the queue and finished, as the lander leaves it."""
    by_hand(path, "queue.landed", stage=stage, by="lander")
    by_hand(path, "finish.done", stage=stage, tip=BASE, by="lander")


def test_a_finished_stage_under_its_own_old_mark_is_at_no_level(a_round):
    # Each mark is made while the build is open, so its commission doesn't release it.
    for stage in ("B1", "B2"):
        commission(a_round, stage)
    by_hand(a_round, "hold.marked", stage="B1", state="held", record="comms:1")
    by_hand(a_round, "stage.parked", stage="B2", state="parked", reason="backlog")
    for stage in ("B1", "B2"):
        landed(a_round, stage)
    assert levels.build_levels([(ROUND, "B1"), (ROUND, "B2")]) == [None, None]


def test_a_finished_stage_under_its_projects_mark_is_at_no_level_even_unread(a_round):
    log.append(log.project_log(a_round.parent.parent), "stage.parked",
               {"state": "parked", "record": "comms:2"}, by="lead")
    commission(a_round, "B1")
    landed(a_round, "B1")
    assert levels.build_levels([(ROUND, "B1"), (ROUND, "B2")]) == [None, PARKED]
    with log.project_log(a_round.parent.parent).open("ab") as fh:
        fh.write(b"not an event\n")
    assert levels.build_levels([(ROUND, "B1")]) == [None]


def test_a_held_stage_with_no_build_or_a_dropped_one_is_at_the_never_level(a_round):
    by_hand(a_round, "stage.parked", stage="B1", state="parked", reason="backlog")
    commission(a_round, "B2")
    by_hand(a_round, "stage.parked", stage="B2", state="parked", reason="backlog")
    log.append(a_round, "build.dropped", {"stage": "B2"}, by="lead")
    assert levels.build_levels([(ROUND, "B1"), (ROUND, "B2")]) == [PARKED, PARKED]
