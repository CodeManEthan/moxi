"""The guards a build's kind runs, each called with what a kind declares: the target
red, what a build unblocks and the level it stands at, the operator's ruling, an unknown
kind, a change's reason and actor, and a rank's range."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from moxi_rounds import events, kind_guards, log, opening, queue_file, showing
from moxi_rounds.errors import Refused

ROUND = "proj-a/a-round"
OTHER = "proj-a/other-round"
T1 = "2026-01-01T00:00:00Z"
BASE = "0" * 40
HEAD = "abc1234def5678" + "0" * 26


def _open(tmp_path, slug: str) -> object:
    opening.open_round(f"proj-a/{slug}", description="a placeholder round", by="planner",
                       flow="fix", at=T1)
    path = log.round_log(tmp_path / "notes" / "rounds" / slug)
    for stage in ("B1", "B2", "B3", "B4"):
        log.append(path, "stage.declared",
                   {"id": stage, "repo": "proj-a", "branch": f"{slug}-{stage.lower()}"},
                   by="planner")
    return path


@pytest.fixture
def rounds(tmp_path, add_project, capsys):
    """Two open rounds of `proj-a`, each with stages B1 to B4 declared; their logs."""
    add_project("proj-a", notes_root=tmp_path / "notes")
    logs = (_open(tmp_path, "a-round"), _open(tmp_path, "other-round"))
    capsys.readouterr()
    return logs


@pytest.fixture
def a_round(rounds):
    return rounds[0]


def commission(path, stage, builder="builder-1"):
    log.append(path, "build.commissioned",
               {"stage": stage, "repo": "proj-a", "branch": f"branch-{stage.lower()}",
                "base": BASE, "target": "main", "builder": builder,
                "build": "0123456789abcdef", "worktree": "/w/" + stage}, by="lead")


def by_hand(path, event_type, **fields):
    """Write a line of `event_type` by hand, as a later rounds would."""
    lines = path.read_text(encoding="utf-8").splitlines()
    line = {"v": events.VERSION, "n": len(lines) + 1, "at": T1, "actor": "lead",
            "type": event_type, **fields}
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(line) + "\n")


def level_line(path, stage, level, *, runs="batched", side="before"):
    by_hand(path, "build.level", stage=stage, kind="ruled", level=level,
            as_set={"runs": runs, "lands_while_paused": False, "side": side}, rank=0,
            reason="it unblocks B3", by="lead")


def ruling(path, ruling_id, rules, **more):
    by_hand(path, "ruling.recorded", id=ruling_id, record="comms:1", kind="process",
            rules=rules, **more)


def question(path, question_id, *, blocks, state="open"):
    by_hand(path, "question.asked", id=question_id, text="Which way?", blocks=blocks,
            state=state, asked_by="lead", asked_at=T1, **{"from": "comms:2"})


def state_of(name=ROUND):
    return showing.show(name, refresh=False).state


def refusals(kind, stage="B1", name=ROUND, **more):
    return [one.reason for one in kind_guards.refusals(kind, name=name,
                                                       state=state_of(name),
                                                       stage=stage, **more)]


def main_read(word, head=HEAD):
    queue_file.append("proj-a", {"event": word, "head": head})


#: A project that lands through its queue, with the scoped check that asks for.
QUEUED = ('[projects.proj-a]\nland = "queue"\n'
          'check = { command = "true", scoped = "true --base {base}" }\n')


@pytest.fixture
def queued(write_config):
    write_config(QUEUED)


# -- the kinds as configured -------------------------------------------------------------

def test_the_shipped_kinds_carry_their_declarations(fenced):
    kinds = kind_guards.configured()
    assert list(kinds) == ["red-main", "lander", "ruled", "unblocks", "work", "low",
                           "backlog"]
    assert kinds["red-main"].needs_target_red and kinds["red-main"].level == "critical"
    assert kinds["ruled"].needs_ruling
    assert kinds["unblocks"].names_unblocked
    assert kinds["unblocks"].unblocks_level == "priority"
    assert not any((kinds["lander"].needs_target_red, kinds["lander"].needs_ruling,
                    kinds["lander"].names_unblocked))
    assert kinds["work"].rank == 0


def test_an_unknown_kind_lists_the_kinds_and_is_the_only_refusal(a_round):
    found = kind_guards.refusals("wip", name=ROUND, state=state_of(), stage="B1",
                                 rank_value=500, is_change=True)
    assert len(found) == 1
    assert found[0].reason.startswith("no kind wip; the kinds are: red-main (critical): "
                                      "a fix to a red target, lander (critical)")
    assert "backlog (parked)" in found[0].reason


def test_a_kind_declaring_no_guard_passes(a_round):
    assert refusals("work") == []
    assert refusals("lander") == []
    assert kind_guards.run("work", name=ROUND, state=state_of(), stage="B1").level == (
        "normal")


def test_guards_attach_to_declarations_not_names(a_round, write_config):
    write_config('[kinds.red-main]\nlevel = "normal"\n'
                 '[kinds.hotfix]\nlevel = "critical"\nneeds_target_red = true\n')
    assert refusals("red-main") == []
    assert refusals("hotfix") == ["kind hotfix needs proj-a's target red, and proj-a lands "
                                  "each build by its own finish, with no lander to read "
                                  "its target"]


# -- needs_target_red --------------------------------------------------------------------

def test_target_red_passes_when_the_newest_read_of_the_target_is_red(a_round, queued):
    main_read("green")
    main_read("red")
    assert refusals("red-main") == []


def test_target_red_refuses_a_target_read_green(a_round, queued):
    main_read("red")
    main_read("green")
    found = kind_guards.refusals("red-main", name=ROUND, state=state_of(), stage="B1")
    assert [one.reason for one in found] == [
        "kind red-main needs proj-a's target red, and the lander's newest read of its "
        "target is green at commit abc1234"]
    assert found[0].fix == "give another kind"


def test_target_red_refuses_a_target_never_read(a_round, queued):
    assert refusals("red-main") == ["kind red-main needs proj-a's target red, and the "
                                    "lander has read no full run of its target yet"]


def test_target_red_refuses_a_repo_that_lands_by_finish(a_round):
    main_read("red")
    assert refusals("red-main") == ["kind red-main needs proj-a's target red, and proj-a "
                                    "lands each build by its own finish, with no lander to "
                                    "read its target"]


def test_target_red_names_the_configured_target(a_round, write_config):
    write_config(QUEUED + 'into = "trunk"\n')
    main_read("green")
    assert refusals("red-main") == ["kind red-main needs proj-a's target red, and the "
                                    "lander's newest read of trunk is green at commit abc1234"]


def test_target_red_is_not_read_for_a_kind_given_to_the_round(a_round):
    assert kind_guards.refusals("red-main", name=ROUND, state=state_of()) == []


# -- names_unblocked and unblocks_level --------------------------------------------------

def test_unblocks_needs_a_ref_of_the_forms(a_round):
    assert refusals("unblocks") == ["kind unblocks names what it unblocks"]
    assert refusals("unblocks", unblocks="  ") == ["kind unblocks names what it unblocks"]
    found = kind_guards.refusals("unblocks", name=ROUND, state=state_of(), stage="B1",
                                 unblocks="stage 3")
    assert found[0].reason == "'stage 3' names nothing kind unblocks can unblock"
    assert found[0].fix == "--unblocks B<n>, Q<n>, <round>:B<n> or <round>:Q<n>"


def test_unblocks_refuses_a_normal_build_and_passes_a_priority_one(a_round):
    commission(a_round, "B2")
    commission(a_round, "B3")
    level_line(a_round, "B3", "priority")
    assert refusals("unblocks", unblocks="B2") == [
        f"kind unblocks needs what it unblocks at priority or higher, and {ROUND} B2 "
        "stands at normal"]
    assert refusals("unblocks", unblocks="B3") == []
    level_line(a_round, "B3", "critical", runs="alone")
    assert refusals("unblocks", unblocks="B3") == []


def test_unblocks_reads_a_build_marked_urgent_before_levels_at_the_plain_level(a_round):
    commission(a_round, "B2")
    log.append(a_round, "queue.urgent", {"stage": "B2", "by": "lead"}, by="lead")
    assert refusals("unblocks", unblocks="B2") == [
        f"kind unblocks needs what it unblocks at priority or higher, and {ROUND} B2 "
        "stands at normal"]


def test_unblocks_refuses_a_stage_that_is_not_there_or_has_no_build(a_round):
    assert refusals("unblocks", unblocks="B9") == [f"{ROUND} has no stage B9 to unblock"]
    assert refusals("unblocks", unblocks="B2") == [
        f"kind unblocks needs what it unblocks at priority or higher, and {ROUND} B2 has "
        "no build"]


def test_unblocks_refuses_a_build_dropped_or_landed(a_round):
    commission(a_round, "B2")
    level_line(a_round, "B2", "priority")
    log.append(a_round, "build.dropped", {"stage": "B2", "by": "lead"}, by="lead")
    commission(a_round, "B3")
    level_line(a_round, "B3", "priority")
    by_hand(a_round, "queue.landed", stage="B3", tip=HEAD, landing=HEAD)
    for stage in ("B2", "B3"):
        assert refusals("unblocks", unblocks=stage) == [
            f"{ROUND} {stage}'s build has ended, so there is nothing to unblock"]


def test_names_unblocked_alone_takes_a_stage_with_no_build(a_round, write_config):
    write_config('[kinds.helps]\nlevel = "normal"\nnames_unblocked = true\n')
    assert refusals("helps", unblocks="B2") == []
    assert refusals("helps", unblocks="B9") == [f"{ROUND} has no stage B9 to unblock"]


def test_unblocks_a_question_holding_a_priority_build(a_round):
    commission(a_round, "B2")
    commission(a_round, "B3")
    question(a_round, "Q1", blocks=["B2"])
    question(a_round, "Q2", blocks=["B2", "B3"])
    question(a_round, "Q3", blocks="none")
    level_line(a_round, "B3", "priority")
    holds_none = ("kind unblocks needs what it unblocks at priority or higher, and "
                  f"{ROUND} {{}} holds no build at that level")
    assert refusals("unblocks", unblocks="Q1") == [holds_none.format("Q1")]
    assert refusals("unblocks", unblocks="Q2") == []
    assert refusals("unblocks", unblocks="Q3") == [holds_none.format("Q3")]
    question(a_round, "Q4", blocks="all")
    assert refusals("unblocks", unblocks="Q4") == []


def test_unblocks_refuses_a_question_not_there_ruled_withdrawn_or_moved(a_round):
    assert refusals("unblocks", unblocks="Q7") == [f"{ROUND} has no question Q7 to unblock"]
    question(a_round, "Q1", blocks="all", state="ruled")
    question(a_round, "Q2", blocks="all", state="withdrawn")
    question(a_round, "Q3", blocks="all", state="moved")
    assert refusals("unblocks", unblocks="Q1") == [
        f"{ROUND} Q1 is ruled, so there is nothing to unblock"]
    assert refusals("unblocks", unblocks="Q3") == [
        f"{ROUND} Q3 is moved, so there is nothing to unblock"]
    assert refusals("unblocks", unblocks="Q2") == [
        f"{ROUND} Q2 is withdrawn, so there is nothing to unblock"]


def test_unblocks_reads_another_round(rounds):
    here, other = rounds
    commission(other, "B2")
    level_line(other, "B2", "priority")
    commission(other, "B3")
    assert refusals("unblocks", unblocks=f"{OTHER}:B2") == []
    assert refusals("unblocks", unblocks=f"{OTHER}:B3") == [
        f"kind unblocks needs what it unblocks at priority or higher, and {OTHER} B3 "
        "stands at normal"]
    assert refusals("unblocks", unblocks=f"{OTHER}:Q1") == [
        f"{OTHER} has no question Q1 to unblock"]
    found = refusals("unblocks", unblocks="proj-a/no-such-round:B2")
    assert len(found) == 1
    assert found[0].startswith("proj-a/no-such-round can't be found to unblock: ")


# -- needs_ruling ------------------------------------------------------------------------

RULED = (f"kind ruled needs the operator's ruling that makes {ROUND} a ruled round")


def test_ruled_needs_the_kind_ruling_in_the_rounds_log(a_round):
    found = kind_guards.refusals("ruled", name=ROUND, state=state_of(), stage="B1")
    assert [one.reason for one in found] == [RULED]
    assert found[0].fix == f"moxi rounds rule {ROUND} kind:ruled --record PTR"
    ruling(a_round, "C1", "kind:ruled")
    assert refusals("ruled") == []
    assert kind_guards.refusals("ruled", name=ROUND, state=state_of()) == []


def test_ruled_reads_only_a_ruling_that_stands(a_round):
    ruling(a_round, "C1", "kind:ruled")
    ruling(a_round, "C2", "revoke:C1", revokes="C1")
    assert refusals("ruled") == [RULED]
    ruling(a_round, "C3", "kind:ruled")
    ruling(a_round, "C4", "kind:ruled")
    ruling(a_round, "C5", "revoke:C3", revokes="C3")
    assert refusals("ruled") == []


def test_ruled_reads_its_own_kind_and_this_round_only(rounds):
    here, other = rounds
    ruling(here, "C1", "kind:unblocks")
    ruling(other, "C1", "kind:ruled")
    assert refusals("ruled") == [RULED]


# -- a change, and a rank ----------------------------------------------------------------

def test_a_change_needs_a_reason(a_round):
    for reason in (None, "", "   "):
        assert refusals("work", is_change=True, reason=reason, by="lead") == [
            "a change of kind, level or rank needs --reason TEXT"]
    assert refusals("work", is_change=True, reason="it unblocks B3", by="lead") == []


def test_a_change_by_the_builds_own_builder_is_refused(a_round):
    commission(a_round, "B1", builder="builder-1")
    assert refusals("work", is_change=True, reason="faster", by="builder-1") == [
        "B1's builder can't change its level; a lead or the operator does"]
    assert refusals("work", is_change=True, reason="faster", by="lead") == []
    assert refusals("work", is_change=True, by="builder-1") == [
        "a change of kind, level or rank needs --reason TEXT",
        "B1's builder can't change its level; a lead or the operator does"]


def test_a_change_with_no_open_build_reads_no_builder(a_round):
    commission(a_round, "B1", builder="builder-1")
    log.append(a_round, "build.dropped", {"stage": "B1", "by": "lead"}, by="lead")
    assert refusals("work", is_change=True, reason="faster", by="builder-1") == []


@pytest.mark.parametrize("value", [-99, 0, 99, "5", " -3 "])
def test_a_rank_in_range_passes(value):
    assert kind_guards.rank(value) is None


@pytest.mark.parametrize("value", [-100, 100, 1.5, "five", "", True, [1]])
def test_a_rank_out_of_range_is_refused(value):
    found = kind_guards.rank(value)
    assert found.reason == "rank must be a whole number from -99 to 99"


def test_run_raises_every_refusal_at_once(a_round, queued):
    with pytest.raises(Refused) as caught:
        kind_guards.run("red-main", name=ROUND, state=state_of(), stage="B1",
                        rank_value=120, is_change=True)
    assert [one.reason for one in caught.value.unmet] == [
        "kind red-main needs proj-a's target red, and the lander has read no full run of "
        "its target yet",
        "rank must be a whole number from -99 to 99",
        "a change of kind, level or rank needs --reason TEXT"]


# -- who reads the guards ----------------------------------------------------------------

def test_only_the_commands_that_set_a_kind_import_the_guards():
    """Commands that set a kind or level run its guards. The CLI lists kinds for a
    commission that omits one. The lander reads the words of a red target's fix."""
    source_dir = Path(kind_guards.__file__).parent
    naming = sorted(path.name for path in source_dir.rglob("*.py")
                    if path.name != "kind_guards.py"
                    and "kind_guards" in path.read_text(encoding="utf-8"))
    assert naming == [
        "batching.py",
        "cli.py",
        "commissioning.py",
        "level_asks.py",
        "marking.py",
        "ruling.py",
        "start_kinds.py",
        "starting.py",
    ]
    cli = (source_dir / "cli.py").read_text(encoding="utf-8")
    assert set(re.findall(r"kind_guards\.(\w+)", cli)) == {"configured", "listed"}
    lander = (source_dir / "batching.py").read_text(encoding="utf-8")
    assert set(re.findall(r"kind_guards\.(\w+)", lander)) == {"red_target_fix"}
