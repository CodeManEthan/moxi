"""`mark ROUND B<n> --kind/--level/--rank --reason TEXT`: a lead or the operator changes a
build's kind, level or rank with a reason, after the guards a commission runs; the build's
own builder and an ended build are refused; a member waiting in the merge queue moves at
once; `finish --urgent` is refused for a build with a level on record; and the level set
is the one the joins, the check line and the lander's order act on."""

from __future__ import annotations

import shutil

import pytest
from test_queue_join import (  # noqa: F401 -- fixtures
    ROUND, configure, events, no_lander_process, read_state, ready, repo, round_log)

from moxi_rounds import (checking, commissioning, dropping, joining, levels, log, marking,
                         queue_file, queue_log, ruling, write)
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


def test_a_kind_runs_its_guards_and_gives_its_level(ready, round_log):
    ready()
    assert refused(kind="unblocks") == ["kind unblocks names what it unblocks"]
    assert refused(kind="unblocks", unblocks="B9")[0] == f"{ROUND} has no stage B9 to unblock"
    assert refused(kind="ruled")[0] == (
        f"kind ruled needs the operator's ruling that makes {ROUND} a ruled round")
    assert refused(kind="red-main")[0].startswith("kind red-main needs proj-a's target red")
    assert refused(kind="unblocks", unblocks="B1")[0] == (
        f"kind unblocks needs what it unblocks at priority or higher, and {ROUND} B1 "
        "stands at normal")
    assert lines(round_log) == []
    mark(level="priority")
    done = mark(kind="unblocks", unblocks="B1")
    assert done.level == "priority"
    assert lines(round_log)[-1]["kind"] == "unblocks"
    assert lines(round_log)[-1]["unblocks"] == "B1"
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
    assert main(["mark", ROUND, "B1", "--level", "low", "--hold", "--reason", "x"]) != 0
    assert "a mark of their own, and --hold is another" in capsys.readouterr().err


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
    assert main(["finish", ROUND, "B1", "--urgent"]) == 0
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
    assert main(["finish", ROUND, "B1", "--urgent"]) == 0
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
    assert main(["finish", ROUND, "B1", "--urgent"]) == 0
    done = mark(level="critical")
    assert done.level == "priority"
    assert lines(round_log)[-1]["as_set"]["keeps_urgent_place"] is True
    found = member()
    assert found.band == queue_file.URGENT_BAND and found.level == "priority"
    ruling.rule(ROUND, item="Q1", chose="a", record="comms:51", by="operator")
    assert "keeps_urgent_place" not in lines(round_log)[-1]["as_set"]
    assert member().level == "critical" and member().runs == queue_file.ALONE
