"""`mark ROUND B<n> --kind/--level/--rank --reason TEXT`: a lead or the operator changes a
build's kind, level or rank with a reason, after the guards a commission runs; the build's
own builder and an ended build are refused; a member waiting in the merge queue moves at
once; `finish --urgent` is refused for a build with a level on record; and the level set
is the one the joins, the check line and the lander's order act on."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from test_queue_join import (  # noqa: F401 -- fixtures
    FULL, ROUND, SCOPED, configure, events, no_lander_process, read_state, ready, repo, round_log)

from moxi import files
from moxi_rounds import (batching, checking, commissioning, dropping, joining, levels, log,
                         marking, queue_file, queue_log, ruling, write)
from moxi_rounds.cli import main
from moxi_rounds.errors import BadArgument, Refused

#: The shipped levels, with `unanswered` left for the test to give.
LEVELS = """
[levels.critical]
order = 1
runs = "alone"
lands_while_paused = true
asks = true
unanswered = "{unanswered}"
[levels.priority]
order = 2
runs = "batched"
[levels.normal]
order = 3
runs = "batched"
plain = true
[levels.low]
order = 4
runs = "batched"
[levels.parked]
order = 5
runs = "never"
"""


def mark(stage: str = "B1", **given) -> marking.LevelSet:
    given.setdefault("reason", "a reason")
    return marking.set_level(ROUND, stage, by=given.pop("by", "lead"), **given)


def lines(path) -> list[dict]:
    return events(path, levels.LEVEL)


def member(stage: str = "B1") -> queue_file.Member:
    return queue_file.read("proj-a").member(ROUND, stage)


@pytest.fixture
def second_stage(round_log, _git_template, tmp_path):
    """`second_stage()`: B2 of the round declared and commissioned beside B1, in a
    second project's repo, since a round of the flow `fix` builds one stage in a repo."""
    from moxi import cli

    def make() -> None:
        root = tmp_path / "repo-b"
        shutil.copytree(_git_template, root, symlinks=True)
        assert cli.main(["projects", "add", "proj-b", "--root", str(root)]) == 0
        log.append(round_log, "stage.declared",
                   {"id": "B2", "repo": "proj-b", "branch": "work-2", "after": []},
                   by="planner")
        commissioning.commission(ROUND, "B2", builder="coder", by="planner")

    return make


def refused(**given) -> list[str]:
    with pytest.raises(Refused) as caught:
        mark(**given)
    return [one.reason for one in caught.value.unmet]


# -- the change and its refusals -------------------------------------------------------------

def test_a_level_and_a_rank_are_set_with_a_reason_and_kept_with_who_set_them(
        ready, round_log):
    ready()
    done = mark(level="low", rank="3", record="comms:12")
    assert done.level == "low" and done.question is None
    line = lines(round_log)[-1]
    assert {key: line[key] for key in ("stage", "level", "rank", "reason", "record", "by")} == {
        "stage": "B1", "level": "low", "rank": 3, "reason": "a reason",
        "record": "comms:12", "by": "lead"}
    assert line["as_set"] == {"runs": "batched", "lands_while_paused": False,
                              "side": "after"}
    mark(rank="5")
    assert lines(round_log)[-1]["level"] == "low" and lines(round_log)[-1]["rank"] == 5


@pytest.mark.parametrize("reason", [None, "  "])
def test_a_change_with_no_reason_is_refused_with_nothing_written(ready, round_log, reason):
    ready()
    assert refused(level="low", reason=reason) == [
        "a change of kind, level or rank needs --reason TEXT"]
    assert lines(round_log) == []


def test_the_builds_own_builder_is_refused(ready, round_log):
    ready()
    assert refused(level="low", by="coder") == [
        "B1's builder can't change its level; a lead or the operator does"]


def test_an_ended_build_is_refused(ready, round_log):
    ready()
    dropping.drop_build(ROUND, "B1", by="operator", record="comms:7654321",
                        run_by="planner")
    assert refused(level="low") == ["B1 ended; nothing carries its level any more"]


def test_an_unknown_level_and_a_bad_rank_are_refused(ready, round_log):
    ready()
    found = refused(level="hotfix", rank="200")
    assert found[0].startswith("rank must be a whole number")
    assert found[1].startswith("no level hotfix; the levels are: critical")


def test_kind_and_level_together_and_unblocks_without_a_kind_are_refused(ready):
    ready()
    with pytest.raises(BadArgument, match="give --kind, or --level"):
        mark(kind="work", level="low")
    with pytest.raises(BadArgument, match="give it with --kind"):
        mark(level="low", unblocks="B2")


def test_a_kind_runs_its_guards_and_gives_its_level(ready, round_log, second_stage):
    ready()
    second_stage()
    assert refused(kind="unblocks") == ["kind unblocks names what it unblocks"]
    assert refused(kind="unblocks", unblocks="B9")[0] == f"{ROUND} has no stage B9 to unblock"
    assert refused(kind="ruled")[0] == (
        f"kind ruled needs the operator's ruling that makes {ROUND} a ruled round")
    assert refused(kind="red-main")[0].startswith("kind red-main needs proj-a's target red")
    assert refused(kind="unblocks", unblocks="B1") == ["B1 can't unblock itself"]
    assert refused(kind="work", unblocks="B2")[0].startswith(
        "kind work names nothing it unblocks")
    assert refused(kind="unblocks", unblocks="B2")[0] == (
        f"kind unblocks needs what it unblocks at priority or higher, and {ROUND} B2 "
        "stands at normal")
    assert lines(round_log) == []
    mark("B2", level="priority")
    done = mark(kind="unblocks", unblocks="B2")
    assert done.level == "priority"
    assert lines(round_log)[-1]["kind"] == "unblocks"
    assert lines(round_log)[-1]["unblocks"] == "B2"
    mark(level="low")
    assert lines(round_log)[-1]["kind"] == "unblocks"


def test_a_kind_ruled_opens_and_a_taking_back_closes_it_unless_another_stands(
        ready, round_log):
    ready()
    first = ruling.rule(ROUND, item="kind:ruled", record="comms:21", by="lead")
    second = ruling.rule(ROUND, item="kind:ruled", record="comms:22", by="lead")
    ruling.rule(ROUND, item=f"revoke:{first.id}", record="comms:23", by="lead")
    assert mark(kind="ruled").level == "priority"
    ruling.rule(ROUND, item=f"revoke:{second.id}", record="comms:24", by="lead")
    assert refused(kind="ruled")[0].startswith("kind ruled needs the operator's ruling")
    with pytest.raises(BadArgument, match="needs no ruling"):
        ruling.rule(ROUND, item="kind:work", record="comms:25", by="lead")
    with pytest.raises(BadArgument, match="no kind wip"):
        ruling.rule(ROUND, item="kind:wip", record="comms:26", by="lead")


def test_the_verb_prints_the_level_and_refuses_another_mark_beside_it(ready, capsys):
    ready()
    assert main(["mark", ROUND, "B1", "--level", "low", "--rank", "2", "--reason",
                 "set by mistake", "--as", "lead"]) == 0
    assert capsys.readouterr().out.splitlines()[0] == f"{ROUND} B1: level low (rank 2)"
    assert main(["mark", ROUND, "B1", "--level", "low", "--park", "--reason", "x"]) != 0
    assert "--park and --release are a mark of their own" in capsys.readouterr().err


# -- the merge queue, the joins and the check line ---------------------------------------------

def test_a_waiting_member_moves_at_once_and_its_next_join_carries_the_level(
        ready, round_log, capsys):
    ready()
    assert main(["finish", ROUND, "B1"]) == 0
    done = mark(level="priority")
    assert done.queue == "merge queue: moved at once to priority"
    found = member()
    assert (found.level, found.rank, found.old_urgent) == ("priority", 0, False)
    joining.leave(ROUND, "B1", by="lead")
    assert main(["finish", ROUND, "B1"]) == 0
    assert events(round_log, joining.JOINED)[-1]["level"] == "priority"


def test_a_member_in_a_running_batch_is_told_the_level_the_batch_was_built_with(
        ready, round_log, capsys):
    ready()
    assert main(["finish", ROUND, "B1"]) == 0
    assert mark(level="priority").queue == "merge queue: moved at once to priority"
    tip = member().tip
    queue_file.append("proj-a", {
        "event": queue_file.BATCH, "state": queue_file.BUILT, "id": "abc-1", "n": 1,
        "main": "m" * 40, "branch": "queue-abc-1",
        "members": [{write.ROUND: ROUND, "stage": "B1", "tip": tip}], "candidate": "c" * 40})
    assert member().state == queue_file.IN_BATCH
    assert mark(level="low").queue == "merge queue: in batch abc-1 at priority until it ends"
    assert mark(level="normal").queue == (
        "merge queue: in batch abc-1 at priority until it ends")


def test_a_rank_alone_on_a_build_finished_urgent_keeps_its_urgent_place(
        ready, round_log, capsys):
    ready()
    ready("proj-a/b-round", branch="other", file="other.txt")
    assert main(["finish", "proj-a/b-round", "B1"]) == 0
    joining.join(ROUND, "B1", by="fixer", urgent=True)
    assert [one.name for one in queue_file.read("proj-a").waiting()] == [
        ROUND, "proj-a/b-round"]
    for rank in ("-5", "-6"):
        assert main(["mark", ROUND, "B1", "--rank", rank, "--reason", "behind its kin",
                     "--as", "lead"]) == 0
        line = lines(round_log)[-1]
        assert line["level"] == "normal" and line["as_set"]["keeps_urgent_place"] is True
        queue = queue_file.read("proj-a")
        assert queue.member(ROUND, "B1").band == queue_file.URGENT_BAND
        assert [one.name for one in queue.waiting()] == [ROUND, "proj-a/b-round"]
    mark(level="normal")
    assert "keeps_urgent_place" not in lines(round_log)[-1]["as_set"]
    assert [one.name for one in queue_file.read("proj-a").waiting()] == [
        "proj-a/b-round", ROUND]


def test_a_build_finished_urgent_and_set_normal_stands_among_the_normal_at_its_line(
        ready, round_log, capsys):
    ready()
    ready("proj-a/b-round", branch="other", file="other.txt")
    joining.join(ROUND, "B1", by="fixer", urgent=True)
    assert main(["finish", "proj-a/b-round", "B1"]) == 0
    queue = queue_file.read("proj-a")
    assert [one.name for one in queue.waiting()] == [ROUND, "proj-a/b-round"]
    assert main(["mark", ROUND, "B1", "--level", "normal", "--reason", "set by mistake",
                 "--as", "lead"]) == 0
    queue = queue_file.read("proj-a")
    assert [one.name for one in queue.waiting()] == [ROUND, "proj-a/b-round"]
    assert not queue.member(ROUND, "B1").old_urgent
    assert queue_log.urgent_by(read_state(round_log), "B1") is None
    assert main(["mark", "proj-a/b-round", "B1", "--level", "priority", "--reason", "x",
                 "--as", "lead"]) == 0
    queue = queue_file.read("proj-a")
    assert [one.name for one in queue.waiting()] == ["proj-a/b-round", ROUND]


def test_finish_urgent_on_a_build_with_a_level_is_refused_naming_mark(
        ready, round_log, capsys):
    ready()
    assert main(["finish", ROUND, "B1"]) == 0
    mark(level="parked")
    capsys.readouterr()
    assert main(["finish", ROUND, "B1", "--urgent"]) != 0
    err = capsys.readouterr().err
    assert "B1 has a level on record (parked); a level changes by mark" in err
    assert f"moxi rounds mark {ROUND} B1 --level LEVEL --reason TEXT" in err
    assert member().level == "parked" and not member().urgent
    assert events(round_log, queue_log.URGENT) == []


def test_a_parked_build_runs_no_check_and_another_level_releases_it(ready, round_log):
    tree = ready()
    tree.commit("more.txt", "more work")
    mark(level="parked")
    with pytest.raises(Refused, match=f"{ROUND} B1 is parked, so it runs no check"):
        checking.check(ROUND, "B1", by="coder")
    mark(level="normal")
    checking.check(ROUND, "B1", by="coder")


# -- a level that asks -------------------------------------------------------------------------

@pytest.mark.parametrize("unanswered, level, by_kind", [
    ("below", "priority", "priority"), ("reason", "critical", "critical"),
    ("target-red", "priority", "critical"), ("wait", None, None)])
def test_a_level_that_asks_puts_one_question_and_does_what_unanswered_says(
        ready, round_log, configure, unanswered, level, by_kind):
    configure(LEVELS.format(unanswered=unanswered))
    ready()
    done = mark(level="critical")
    assert done.question == "Q1" and done.asked and done.level == level
    asked = [one for one in events(round_log, "question.asked") if one["id"] == "Q1"][0]
    assert asked["tags"] == ["urgency", "level-ask", "kind:permission"]
    assert asked["about"] == "level:critical" and asked["blocks"] == "none"
    assert "no recommendation: only you can weigh" in asked["text"]
    assert asked["options"] == {
        "a": "Yes: run it critical; every other batch's CI waits for it",
        "b": "No: give it priority"}
    if level is None:
        assert lines(round_log) == []
    else:
        assert lines(round_log)[-1]["asked"] == "Q1"
    mark(level="low")
    queue_file.append("proj-a", {"event": queue_file.RED, "head": "c" * 40})
    again = mark(kind="red-main")
    assert again.question == "Q1" and not again.asked and again.level == by_kind
    assert len(events(round_log, "question.asked")) == 1


@pytest.mark.parametrize("unanswered", ["below", "reason", "target-red", "wait"])
def test_a_yes_sets_the_level_with_the_ruling_and_a_later_mark_asks_nothing(
        ready, round_log, configure, unanswered):
    configure(LEVELS.format(unanswered=unanswered))
    ready()
    mark(level="critical", record="comms:31")
    answer = ruling.rule(ROUND, item="Q1", chose="a", record="comms:32", by="operator")
    if unanswered == "wait":
        assert lines(round_log) == []
    else:
        line = lines(round_log)[-1]
        assert (line["level"], line["agreed"], line["by"]) == ("critical", answer.id,
                                                               "operator")
    mark(level="low")
    done = mark(level="critical")
    assert done.question is None and done.level == "critical"
    assert lines(round_log)[-1]["agreed"] == answer.id


def test_a_second_stage_marked_names_the_open_question_and_the_yes_sets_both(
        ready, round_log, second_stage, capsys):
    ready()
    second_stage()
    capsys.readouterr()
    first = mark(level="critical")
    assert (first.question, first.asked, first.level) == ("Q1", True, "priority")
    assert main(["mark", ROUND, "B2", "--level", "critical", "--reason", "x",
                 "--as", "lead"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[:2] == [f"{ROUND} B2: level priority (rank 0)",
                       "the operator's question is open: Q1; until the operator answers "
                       "it goes in at priority"]
    assert len(events(round_log, "question.asked")) == 1
    assert [(one["stage"], one["asked"]) for one in lines(round_log)] == [
        ("B1", "Q1"), ("B2", "Q1")]
    answer = ruling.rule(ROUND, item="Q1", chose="a", record="comms:34", by="operator")
    assert [(one["stage"], one["level"], one["agreed"]) for one in lines(round_log)[2:]] == [
        ("B1", "critical", answer.id), ("B2", "critical", answer.id)]


def test_wait_says_to_mark_again_after_a_yes(ready, round_log, configure, capsys):
    configure(LEVELS.format(unanswered="wait"))
    ready()
    assert main(["mark", ROUND, "B1", "--level", "critical", "--reason", "x",
                 "--as", "lead"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        f"{ROUND} B1: level unchanged",
        "asked the operator as Q1; it waits for the answer; after a yes, mark it again"]


def test_a_no_gives_the_level_option_b_names(ready, round_log, configure):
    configure(LEVELS.format(unanswered="reason"))
    ready()
    assert mark(level="critical").level == "critical"
    ruling.rule(ROUND, item="Q1", chose="b", record="comms:33", by="operator")
    assert lines(round_log)[-1]["level"] == "priority"


def test_the_record_is_never_the_operators_yes(ready, round_log):
    ready()
    done = mark(level="critical", record="comms:41")
    assert done.question == "Q1" and done.level == "priority"
    assert [one["from"] for one in events(round_log, "question.asked")] == ["comms:41"]


def test_an_old_urgent_build_raised_under_below_keeps_its_urgent_place(ready, round_log):
    ready()
    joining.join(ROUND, "B1", by="fixer", urgent=True)
    done = mark(level="critical")
    assert done.level == "priority"
    assert lines(round_log)[-1]["as_set"]["keeps_urgent_place"] is True
    found = member()
    assert found.band == queue_file.URGENT_BAND and found.level == "priority"
    ruling.rule(ROUND, item="Q1", chose="a", record="comms:51", by="operator")
    assert "keeps_urgent_place" not in lines(round_log)[-1]["as_set"]
    assert member().level == "critical" and member().runs == queue_file.ALONE


# -- parked: --park and --release on an open build ------------------------------------------

def park(stage: str = "B1", *, held: bool = True, by: str = "lead", **given):
    return marking.set_hold(ROUND, stage, held=held, by=by, **given)


def parked_marks(path) -> list[tuple]:
    return [(one.get("stage"), one["state"], one.get("record"), one.get("reason"))
            for one in events(path, "stage.parked")]


@pytest.mark.parametrize("why", [{"record": "comms:61"}, {"reason": "backlog for now"}])
def test_park_sets_the_never_level_and_release_puts_back_the_level_it_had(
        ready, round_log, why):
    ready()
    mark(level="low", rank="4")
    done = park(**why)
    line = lines(round_log)[-1]
    assert done.level.level == "parked" and line["as_set"]["runs"] == "never"
    assert (line["rank"], line.get("record"), line.get("reason")) == (
        4, why.get("record"), why.get("reason", "a reason") if "reason" in why else None)
    assert parked_marks(round_log) == []
    again = park(**why)
    assert again.level.event is None and len(lines(round_log)) == 2
    released = park(held=False, **why)
    line = lines(round_log)[-1]
    assert (line["level"], line["rank"], released.level.level) == ("low", 4, "low")
    assert line["as_set"] == {"runs": "batched", "lands_while_paused": False,
                              "side": "after"}
    assert parked_marks(round_log) == [
        ("B1", "released", why.get("record"), why.get("reason"))]


def test_a_park_with_neither_pointer_nor_reason_and_the_builders_own_are_refused(
        ready, round_log):
    ready()
    with pytest.raises(Refused, match="need a pointer to where it was said, or --reason"):
        park()
    with pytest.raises(Refused, match="B1's builder can't change its level"):
        park(by="coder", reason="mine")
    assert lines(round_log) == []


def test_a_release_with_no_level_before_gives_the_plain_level_and_an_urgent_place(
        ready, round_log, capsys):
    ready()
    joining.join(ROUND, "B1", by="fixer", urgent=True)
    park(reason="later")
    assert member().level == "parked"
    park(held=False, reason="now")
    line = lines(round_log)[-1]
    assert line["level"] == "normal" and line["as_set"]["keeps_urgent_place"] is True
    assert member().band == queue_file.URGENT_BAND


def test_a_build_with_a_kind_is_released_to_its_kinds_level_and_one_that_gives_parked_is_not(
        ready, round_log):
    ready()
    mark(kind="low")
    mark(level="priority")
    park(reason="later")
    park(held=False, reason="now")
    assert (lines(round_log)[-1]["level"], lines(round_log)[-1]["kind"]) == ("low", "low")
    mark(kind="backlog")
    with pytest.raises(Refused, match="kind backlog gives parked; release it with --kind "
                                      "KIND or --level LEVEL"):
        park(held=False, reason="now")


def test_a_level_that_runs_on_a_stage_its_mark_covers_writes_its_released_mark(
        ready, round_log):
    ready()
    marking.set_hold(ROUND, "B1", held=True, record="comms:62", by="lead")
    # The stage had a build already, so the park went to its level.
    assert parked_marks(round_log) == []
    log.append(round_log, "stage.parked", {"stage": "B1", "state": "parked",
                                           "record": "comms:63"}, by="lead")
    mark(level="low")
    assert parked_marks(round_log)[-1] == ("B1", "released", None, "a reason")


def hold_of(round_log, stage: str = "B1"):
    """What `on_hold.of` reads for `stage`, from the round's log and its project's."""
    from moxi_rounds import on_hold, state

    project = log.project_log(round_log.parent.parent)
    return on_hold.of(read_state(round_log),
                      state.fold(log.read(project)) if project.exists() else None, stage)


@pytest.mark.parametrize("whose", ["project", "stage"])
def test_a_rank_alone_on_a_stage_a_park_mark_covers_leaves_the_mark(
        ready, round_log, whose):
    ready()
    if whose == "project":
        marking.set_hold("proj-a", held=True, record="comms:66", by="lead")
    else:
        log.append(round_log, "stage.parked", {"stage": "B1", "state": "parked",
                                               "record": "comms:66"}, by="lead")
    before = parked_marks(round_log)
    mark(rank="3")
    assert lines(round_log)[-1]["rank"] == 3
    assert parked_marks(round_log) == before
    found = hold_of(round_log)
    assert (found.whose, found.record) == (whose, "comms:66")
    mark(rank="2", level="low")
    assert parked_marks(round_log)[-1] == ("B1", "released", None, "a reason")
    assert hold_of(round_log) is None


def test_a_mark_out_of_the_never_level_starts_the_lander_and_one_in_a_batch_names_leave(
        ready, round_log, capsys, monkeypatch):
    from moxi_rounds import lander

    started = []
    monkeypatch.setattr(lander, "ensure", lambda repo, *, env=None, spawn=None: (
        started.append(repo) or lander.Started("session", lander.log_file(repo))))
    ready()
    assert main(["finish", ROUND, "B1"]) == 0
    capsys.readouterr()
    assert park(reason="later").level.lander is None and started == []
    assert mark(level="low").lander == "proj-a" and started == ["proj-a"]
    tip = member().tip
    queue_file.append("proj-a", {
        "event": queue_file.BATCH, "state": queue_file.BUILT, "id": "abc-2", "n": 1,
        "main": "m" * 40, "branch": "queue-abc-2",
        "members": [{write.ROUND: ROUND, "stage": "B1", "tip": tip}], "candidate": "c" * 40})
    assert main(["mark", ROUND, "B1", "--park", "--reason", "hold it", "--as",
                 "lead"]) == 0
    said = capsys.readouterr().out
    assert "merge queue: in batch abc-2 at low until it ends" in said
    assert (f"it lands with that batch if the batch reads green; to take it out now: "
            f"moxi rounds finish {ROUND} B1 --leave") in said


def test_an_answer_given_while_parked_releases_nothing_and_counts_at_the_release(
        ready, round_log, configure):
    configure(LEVELS.format(unanswered="below"))
    ready()
    mark(level="critical")
    assert lines(round_log)[-1]["asked"] == "Q1"
    park(reason="later")
    assert "asked" not in lines(round_log)[-1]
    answer = ruling.rule(ROUND, item="Q1", chose="a", record="comms:64", by="operator")
    assert lines(round_log)[-1]["level"] == "parked"
    park(held=False, reason="now")
    line = lines(round_log)[-1]
    assert (line["level"], line["agreed"], "asked" in line) == ("critical", answer.id,
                                                                False)


def test_an_open_question_goes_back_on_the_line_at_the_release(
        ready, round_log, configure):
    configure(LEVELS.format(unanswered="below"))
    ready()
    mark(level="critical")
    park(reason="later")
    park(held=False, reason="now")
    line = lines(round_log)[-1]
    assert (line["level"], line["asked"]) == ("priority", "Q1")


def project_mark(flag, *, record="comms:70"):
    return main(["mark", "proj-a", flag, "--record", record, "--as", "coder"])


def test_project_park_moves_two_rounds_and_release_restores_their_queue_levels(
        ready, round_log, capsys):
    ready()
    other = "proj-a/b-round"
    ready(other, branch="other", file="other.txt")
    other_log = log.round_log(round_log.parent.parent / "b-round")
    mark(kind="low")
    mark(level="priority", rank=3)
    before = lines(round_log)[-1]
    assert main(["finish", ROUND, "B1"]) == 0
    joining.join(other, "B1", by="fixer", urgent=True)

    assert project_mark("--park") == 0
    assert [lines(path)[-1]["parked_by"] for path in (round_log, other_log)] == [
        "project", "project"]
    assert [one.runs for one in queue_file.read("proj-a").waiting()] == ["never", "never"]
    said = capsys.readouterr().out
    assert said.index("proj-a   parked") < said.index(f"{ROUND} B1: level parked")
    assert said.index(f"{ROUND} B1: level parked") < said.index(f"{other} B1: level parked")
    mark(rank=5)
    assert lines(round_log)[-1]["parked_by"] == "project"

    assert project_mark("--release") == 0
    restored = lines(round_log)[-1]
    assert {key: restored[key] for key in ("kind", "level", "as_set")} == {
        key: before[key] for key in ("kind", "level", "as_set")}
    assert restored["rank"] == 5 and "parked_by" not in restored
    assert lines(other_log)[-1]["as_set"]["keeps_urgent_place"] is True
    queue = queue_file.read("proj-a")
    assert [one.name for one in queue.waiting()] == [other, ROUND]
    assert queue.member(ROUND, "B1").rank == 5
    assert queue.member(other, "B1").band == queue_file.URGENT_BAND
    assert parked_marks(round_log) == parked_marks(other_log) == []

    assert project_mark("--park") == 0
    assert member().runs == "never"


@pytest.mark.parametrize("how", ["--park", "--release", "--level", "--kind"])
@pytest.mark.parametrize("interrupted", [False, True])
def test_a_named_mark_takes_over_a_projects_park(ready, round_log, how, interrupted):
    ready()
    mark(kind="backlog")
    mark(level="priority", rank=2)
    assert project_mark("--park") == 0
    if interrupted:
        log.append(log.project_log(round_log.parent.parent), "stage.parked",
                   {"state": "released", "record": "comms:71"}, by="coder")

    value = {"--level": ["low"], "--kind": ["work"]}.get(how, [])
    assert main(["mark", ROUND, "B1", how, *value,
                 "--reason", "decided separately", "--as", "lead"]) == 0
    line = lines(round_log)[-1]
    assert "parked_by" not in line
    assert line["level"] == {
        "--park": "parked", "--release": "priority", "--level": "low", "--kind": "normal"}[how]
    if how == "--release":
        assert parked_marks(round_log)[-1][1] == "released"
        assert line["rank"] == 2 and line["kind"] == "backlog"

    assert project_mark("--release", record="comms:71") == 0
    assert lines(round_log)[-1] == line


@pytest.mark.parametrize("asked", ["level", "hurry"])
@pytest.mark.parametrize("answer", [None, "a", "b"])
def test_project_release_restores_a_waiting_question_or_its_answer(
        ready, round_log, configure, capsys, asked, answer):
    configure(LEVELS.format(unanswered="below"))
    if asked == "level":
        ready()
        mark(level="critical")
        expected = {None: "priority", "a": "critical", "b": "priority"}
    else:
        ruling.rule(ROUND, text="Do the export asap.", record="https://example.com/said/1",
                    said='Asked: "Should the export go in?" Said: "Yes, do it."',
                    build_kind="work", by="lead")
        log.append(round_log, "stage.declared",
                   {"id": "B1", "repo": "proj-a", "branch": "work", "after": []}, by="lead")
        commissioning.commission(ROUND, "B1", builder="coder", by="lead", kind="work")
        expected = {None: "normal", "a": "normal", "b": "priority"}
    waiting = lines(round_log)[-1]["asked"]
    assert project_mark("--park") == 0
    parked = lines(round_log)[-1]
    assert "asked" not in parked
    agreed = (None if answer is None else ruling.rule(
        ROUND, item=waiting, chose=answer, record="comms:73", by="operator").id)
    assert lines(round_log)[-1] == parked

    assert project_mark("--release") == 0
    restored = lines(round_log)[-1]
    assert restored["level"] == expected[answer]
    assert restored.get("agreed") == agreed
    assert restored.get("asked") == (waiting if answer is None else None)
    if answer is None:
        assert f"the operator's question is open: {waiting}\n" in capsys.readouterr().out
    else:
        assert project_mark("--park") == project_mark("--release") == 0
        assert lines(round_log)[-1]["agreed"] == agreed


@pytest.mark.parametrize("flag", ["--park", "--release"])
@pytest.mark.parametrize("failure", ["directory", "read", "write", "queue lock"])
def test_a_project_mark_retries_a_failed_round_and_keeps_the_other_rounds(
        ready, round_log, capsys, monkeypatch, flag, failure):
    ready()
    other = "proj-a/b-round"
    ready(other, branch="other", file="other.txt")
    other_log = log.round_log(round_log.parent.parent / "b-round")
    if failure == "queue lock":
        joining.join(ROUND, "B1", by="fixer")
        joining.join(other, "B1", by="fixer")
    if flag == "--release":
        assert project_mark("--park") == 0
    capsys.readouterr()
    before = round_log.read_bytes()
    append = log.append
    stat = Path.stat
    lock = files.lock
    queue_path = queue_file.queue_file("proj-a")
    queue_lock = queue_path.with_name(queue_path.name + ".lock")

    def refuse_append(path, name, fields, **kwargs):
        if path == round_log and name == levels.LEVEL:
            raise OSError("cannot append the level")
        return append(path, name, fields, **kwargs)

    def refuse_stat(path, **kwargs):
        if path == round_log:
            raise PermissionError("cannot search the round directory")
        return stat(path, **kwargs)

    if failure == "read":
        round_log.write_bytes(b"unreadable\n")
    with monkeypatch.context() as patch:
        def time_out_once(path, **kwargs):
            if path == queue_lock:
                patch.setattr(files, "lock", lock)
                raise files.LockTimeout(path, None)
            return lock(path, **kwargs)

        if failure == "directory":
            # Inject the filesystem error so the test also works on Windows and as root.
            patch.setattr(Path, "stat", refuse_stat)
        if failure == "write":
            patch.setattr(log, "append", refuse_append)
        if failure == "queue lock":
            patch.setattr(files, "lock", time_out_once)
        assert project_mark(flag, record="comms:74") == 1
    error = capsys.readouterr().err
    assert f"{ROUND}:" in error
    assert "Run the same mark command again" in error
    assert round_log.read_bytes() == (b"unreadable\n" if failure == "read" else before)
    round_log.write_bytes(before)
    other_before = other_log.read_bytes()
    wanted = "parked" if flag == "--park" else "normal"
    assert lines(other_log)[-1]["level"] == wanted

    assert project_mark(flag, record="comms:74") == 0
    assert lines(round_log)[-1]["level"] == wanted
    assert other_log.read_bytes() == other_before


@pytest.mark.parametrize("interrupted", ["--park", "--release"])
@pytest.mark.parametrize("legacy_urgent", [False, True])
def test_reversing_an_interrupted_project_mark_repairs_the_queue(
        ready, round_log, configure, monkeypatch, interrupted, legacy_urgent):
    configure(LEVELS.format(unanswered="below").replace("[levels.parked]", "[levels.later]")
              .replace("[levels.priority]", "[levels.sooner]")
              + '[kinds.expedited]\nlevel = "sooner"\n')
    ready()
    other = "proj-a/b-round"
    ready(other, branch="named", file="named.txt")
    other_log = log.round_log(round_log.parent.parent / "b-round")
    if not legacy_urgent:
        mark(kind="expedited", rank=3)
    joining.join(ROUND, "B1", by="fixer", urgent=legacy_urgent)
    joining.join(other, "B1", by="fixer")
    marking.set_hold(other, "B1", held=True, reason="by name", by="lead")
    if interrupted == "--release":
        assert project_mark("--park") == 0
    named = lines(other_log)[-1]
    before = lines(round_log)
    expected = member()
    append = log.append

    def refuse_level(path, name, fields, **kwargs):
        if path == round_log and name == levels.LEVEL:
            raise OSError("cannot append the level")
        return append(path, name, fields, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(log, "append", refuse_level)
        assert project_mark(interrupted) == 1
    assert lines(round_log) == before
    cut_queue = queue_file.read("proj-a")
    cut = cut_queue.member(ROUND, "B1")
    assert (cut.level, cut in batching.take(cut_queue)) == (
        ("later", False) if interrupted == "--park"
        else ("normal" if legacy_urgent else "sooner", True))

    opposite = "--release" if interrupted == "--park" else "--park"
    for _ in range(2):
        assert project_mark(opposite) == 0
        queue = queue_file.read("proj-a")
        repaired = queue.member(ROUND, "B1")
        assert (repaired.level, repaired.as_set, repaired.rank) == (
            expected.level, expected.as_set, expected.rank)
        assert (repaired in batching.take(queue)) is (opposite == "--release")
        assert repaired.old_urgent is expected.old_urgent
        assert lines(round_log) == before
        named_member = queue.member(other, "B1")
        assert (named_member.level, named_member.as_set, named_member.rank) == (
            named["level"], named["as_set"], named["rank"])
        assert lines(other_log)[-1] == named


def test_the_project_leaves_exempt_and_already_parked_builds_alone(ready, round_log):
    ready()
    ready("proj-a/b-round", branch="two", file="two.txt")
    ready("proj-a/c-round", branch="three", file="three.txt")
    ready("proj-a/d-round", branch="four", file="four.txt")
    others = [log.round_log(round_log.parent.parent / slug)
              for slug in ("b-round", "c-round", "d-round")]
    park(held=False, reason="always runs")
    marking.set_level("proj-a/b-round", "B1", kind="backlog", reason="backlog", by="lead")
    marking.set_hold("proj-a/c-round", "B1", held=True, reason="by name", by="lead")
    log.append(others[-1], "queue.landed", {"stage": "B1", "batch": "first"}, by="lead")
    before = [lines(path) for path in (round_log, *others)]

    assert project_mark("--park") == project_mark("--release") == 0
    assert [lines(path) for path in (round_log, *others)] == before


def test_a_project_release_starts_waiting_landers_even_when_run_again(
        ready, round_log, second_stage, configure, monkeypatch, capsys):
    configure(f'[projects.proj-b]\nland = "queue"\ncheck = {{ command = {json.dumps(FULL)}, '
              f'scoped = {json.dumps(SCOPED)} }}\n')
    ready()
    second_stage()
    assert main(["finish", ROUND, "B1"]) == 0
    queue_file.append("proj-b", {"event": queue_file.JOIN, "round": ROUND, "stage": "B2",
                                "tip": "t" * 40, "main": "m" * 40, "by": "lead"})
    tip = member().tip
    queue_file.append("proj-a", {
        "event": queue_file.BATCH, "state": queue_file.BUILT, "id": "park-1", "n": 1,
        "main": "m" * 40, "branch": "queue-park",
        "members": [{write.ROUND: ROUND, "stage": "B1", "tip": tip}], "candidate": "c" * 40})
    assert project_mark("--park") == 0
    assert f"moxi rounds finish {ROUND} B1 --leave" in capsys.readouterr().out
    after_park = lines(round_log)
    assert project_mark("--park") == 0
    assert member().state == queue_file.IN_BATCH and lines(round_log) == after_park
    assert f"moxi rounds finish {ROUND} B1 --leave" in capsys.readouterr().out

    from moxi_rounds import lander

    started = []
    monkeypatch.setattr(lander, "ensure", lambda repo, *, env=None: (
        started.append(repo) or lander.Started("session", lander.log_file(repo))))
    assert project_mark("--release") == 0
    after = lines(round_log)
    assert started == ["proj-a", "proj-b"]
    started.clear()
    assert project_mark("--release") == 0
    assert started == ["proj-a", "proj-b"] and lines(round_log) == after


def test_hold_is_refused_naming_park(ready, capsys):
    ready()
    assert main(["mark", ROUND, "B1", "--hold", "--record", "comms:65", "--as",
                 "lead"]) == 2
    err = capsys.readouterr().err
    assert "the mark is now --park" in err
    assert f"moxi rounds mark {ROUND} B1 --park --record PTR" in err
