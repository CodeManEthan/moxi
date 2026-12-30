"""The lander's merges in a repo with `settled_files`: the project's own command settles
the files both sides changed before the merge is committed, in the candidate and in a
carry onto a moved target alike; a command that fails blames no build until the same
commands settled another build's file; and with nothing to settle git makes every merge."""

from __future__ import annotations

import json

import generated_kit
import settled_kit as kit
import pytest
from test_queue_batch import (OTHER, ROUND, configure, events, fake,  # noqa: F401 -- fixtures
                              lander_pass, queue, ready, repo)
from test_queue_merge_faults import (carry_runs, merge_events, step,  # noqa: F401 -- fixture
                                     tip_of)

from moxi_rounds import batching, leads, queue_file, rebuilding, settings

CI = 'ci = { workflows = ["ci.yml"], local = "none" }'
THIRD = "proj-a/c-round"


@pytest.fixture
def news(repo, configure):
    """`news(mode)`: the repo with its settling command, set for the project."""
    kit.start(repo)

    def write(mode: str = "sort", *more: str) -> None:
        configure("\n".join([CI, kit.table(mode), *more]))

    write()
    return write


def shown(repo, commit: str, path: str = "news.txt") -> str:
    return repo.git("show", f"{commit}:{path}") + "\n"


def parents(repo, commit: str) -> list[str]:
    return repo.git("rev-list", "--parents", "-n", "1", commit).split()[1:]


def place_is_clean() -> bool:
    return generated_kit.place_status(batching.place_of(settings.load(), "proj-a")) == ""


def test_a_file_both_sides_changed_is_settled_in_the_candidate_and_lands(
        repo, news, ready, fake, lander_pass, tmp_path):
    first = ready(file="news.txt", text=kit.news("zebra")).rev()
    second = ready(OTHER, branch="other", file="news.txt", text=kit.news("ant")).rev()
    lander_pass()
    candidate = queue().running().candidate
    # The first merge changed the news on one side alone, so git made it.
    assert shown(repo, f"{candidate}^1") == kit.news("zebra")
    assert parents(repo, f"{candidate}^1")[1] == first
    assert shown(repo, candidate) == "# zebra | ant\nant\nold\nzebra\n"
    assert parents(repo, candidate)[1] == second
    assert repo.git("log", "-1", "--format=%s", candidate) == "Merge branch 'other'"
    assert "rebuilt" not in events(tmp_path, ROUND, "queue.batch")[-1]
    assert events(tmp_path, OTHER, "queue.batch")[-1]["rebuilt"] == ["news.txt"]
    lander_pass()
    assert queue().member(OTHER, "B1").state == queue_file.LANDED
    assert repo.rev("main") == candidate and place_is_clean()


def test_a_green_batch_is_settled_onto_a_target_that_moved_and_lands(
        repo, news, ready, fake, lander_pass):
    news("sort", 'bookkeeping = { paths = ["news.txt"] }')
    tip = ready(file="news.txt", text=kit.news("zebra")).rev()
    lander_pass()
    repo.commit("news.txt", kit.news("ant"))
    head = repo.rev("main")
    lander_pass()
    lander_pass()
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert parents(repo, "main") == [head, tip]
    assert shown(repo, "main") == "# ant | zebra\nant\nold\nzebra\n"
    [carried] = [one for one in queue().batches[0].runs
                 if one.get("kind") == batching.CARRY]
    assert carried["carried"] is True
    assert carried["rebuilt"] == {f"{ROUND} B1": ["news.txt"]}
    assert len(queue().batches) == 1


@pytest.mark.parametrize("has_table", [False, True], ids=["unset", "nothing to settle"])
def test_git_makes_every_merge_with_no_settled_files_to_settle(
        repo, news, configure, ready, fake, lander_pass, monkeypatch, has_table):
    if not has_table:
        configure()

    def never(self, tip):
        raise AssertionError("a merge was stopped before its commit")

    monkeypatch.setattr(batching.QueueGit, "start_merge", never)
    ready(file="news.txt" if has_table else "one.txt", text=kit.news("zebra"))
    ready(OTHER, branch="other", file="two.txt")
    lander_pass()
    lander_pass()
    assert queue().member(OTHER, "B1").state == queue_file.LANDED


def test_a_command_that_writes_nothing_leaves_gits_own_merge(repo, news, ready, fake,
                                                             lander_pass, tmp_path):
    news("nothing")
    first = ready(file="news.txt", text=kit.news("zebra")).rev()
    second = ready(OTHER, branch="other", file="news.txt", text=kit.news("ant")).rev()
    lander_pass()
    candidate = queue().running().candidate
    tree = repo.git("merge-tree", "--write-tree", first, second).splitlines()[0]
    assert repo.git("rev-parse", f"{candidate}^{{tree}}") == tree
    assert "rebuilt" not in events(tmp_path, OTHER, "queue.batch")[-1]


def test_a_settling_cut_off_with_the_lander_is_cleared_away_by_the_next_pass(
        repo, news, ready, fake, lander_pass, monkeypatch):
    ready(file="news.txt", text=kit.news("zebra"))
    repo.commit("news.txt", kit.news("ant"))

    class Killed(BaseException):
        pass

    def killed(place, table):
        (place / "news.txt").write_text("half written\n", encoding="utf-8")
        raise Killed

    with monkeypatch.context() as patched:
        patched.setattr(rebuilding, "run_commands", killed)
        with pytest.raises(Killed):
            lander_pass()
    lander_pass()
    assert shown(repo, queue().running().candidate) == "# ant | zebra\nant\nold\nzebra\n"


@pytest.mark.parametrize("mode, why", [
    ("fail", "exited 3: the news can't be sorted"),
    ("other", "a command wrote a path outside settled_files.paths: extra.txt"),
])
def test_a_command_that_fails_for_every_build_stops_the_pass_and_blames_none(
        repo, news, ready, step, mode, why):
    news(mode)
    ready(file="news.txt", text=kit.news("zebra"))
    repo.commit("news.txt", kit.news("ant"))
    done = step()
    assert done.failed[0] == batching.SETTLE_STEP
    assert "the commands of settled_files failed: " in done.failed[1]
    assert why in done.failed[1]
    assert queue().member(ROUND, "B1").state == queue_file.QUEUED
    assert place_is_clean()
    # Once the command works, the same build lands as it is.
    news("sort")
    step()
    step()
    assert queue().member(ROUND, "B1").state == queue_file.LANDED


def test_a_command_broken_for_all_counts_against_nobody_while_other_builds_land(
        repo, news, ready, step):
    news("fail")
    ready(file="news.txt", text=kit.news("zebra"))
    leads.mark(ROUND, "lead-a", by="planner")
    repo.commit("news.txt", kit.news("ant"))
    for index in range(batching.MERGE_FAILS_MAX + 1):
        name = f"proj-a/r{index}-round"
        ready(name, branch=f"r{index}", file=f"r{index}.txt")
        done = step()
        assert done.failed[0] == batching.SETTLE_STEP
        assert "exited 3: the news can't be sorted" in done.failed[1]
        assert "No build is blamed yet" in done.failed[1]
        assert done.also == ("lead-a",) and not done.at_once
        assert batching.SETTLE_STEP not in done.through
        assert batching.MERGE_STEP in done.through
        step()
        assert queue().member(name, "B1").state == queue_file.LANDED
    assert queue().member(ROUND, "B1").state == queue_file.QUEUED
    assert not merge_events(queue_file.MERGE_FAILED) and not merge_events(queue_file.HOLD)
    news("sort")
    done = step()
    assert done.failed is None and batching.SETTLE_STEP in done.through


def take_only(monkeypatch, *names: str) -> None:
    """The lander takes only `names` into a batch; the others wait, free for a trial."""
    monkeypatch.setattr(batching, "take",
                        lambda queue: [one for one in queue.waiting() if one.name in names])


@pytest.mark.parametrize("batched", [True, False], ids=["in the batch", "in a trial"])
@pytest.mark.parametrize("mode, file, proves", [
    ("fail-on-bad", "news.txt", True),
    ("nothing-or-bad", "news.txt", False),
    ("fail-on-bad", "two.txt", False),
], ids=["a file changed", "nothing changed", "nothing to settle"])
def test_only_a_run_that_changed_a_file_shows_that_the_commands_work(
        repo, news, ready, step, monkeypatch, batched, mode, file, proves):
    news(mode)
    ready(file="news.txt", text=kit.news("bad"))
    ready(OTHER, branch="other", file=file, text=kit.news("zebra"))
    repo.commit("news.txt", kit.news("ant"))
    take_only(monkeypatch, ROUND, *([OTHER] if batched else []))
    done = step()
    assert len(merge_events(queue_file.MERGE_FAILED)) == proves
    assert (done.failed is None) == proves
    if not proves:
        assert done.failed[0] == batching.SETTLE_STEP
    # Only a build whose merge has files to settle is worth a trial.
    assert done.tried == (() if batched or file != "news.txt" else (
        f"{OTHER} B1 {tip_of(OTHER)}",))
    assert queue().member(ROUND, "B1").state == queue_file.QUEUED
    assert place_is_clean()


def green_batch_and_moved(repo, ready, step, *, bad: str) -> None:
    """A green batch of `ROUND` with the news `bad` and `OTHER`, and a target whose own
    news moved past it."""
    ready(file="news.txt", text=kit.news(bad))
    ready(OTHER, branch="other", file="news.txt", text=kit.news("zebra"))
    step()
    assert len(queue().running().members) == 2
    repo.commit("news.txt", kit.news("ant"))


def test_a_command_broken_for_all_leaves_a_green_batch_as_it_is(repo, news, ready, step):
    paths = 'bookkeeping = { paths = ["news.txt"] }'
    news("sort", paths)
    green_batch_and_moved(repo, ready, step, bad="yak")
    batch = queue().running().id
    news("fail", paths)
    for _ in range(batching.MERGE_FAILS_MAX + 1):
        done = step()
        assert done.failed[0] == batching.SETTLE_STEP
        assert "moxi rounds finish ROUND STAGE --leave" in done.failed[1]
    assert not carry_runs(batching.CARRY_MERGE_FAILED) and not merge_events(queue_file.HOLD)
    assert queue().running().id == batch and place_is_clean()
    news("sort", paths)
    step()
    step()
    assert [queue().member(one, "B1").state for one in (ROUND, OTHER)] == [
        queue_file.LANDED] * 2
    assert len(queue().batches) == 1


def test_a_build_alone_in_failing_to_settle_is_held_out_of_a_carry_at_the_third(
        repo, news, ready, step):
    news("fail-on-bad", 'bookkeeping = { paths = ["news.txt"] }')
    # Its merge comes first in the batch, onto a target whose news hadn't moved, so nothing
    # had to be settled for it there.
    green_batch_and_moved(repo, ready, step, bad="bad")
    for count in range(1, batching.MERGE_FAILS_MAX + 1):
        done = step()
        assert done.failed is None
        failed = carry_runs(batching.CARRY_MERGE_FAILED)
        assert len(failed) == count and failed[-1]["round"] == ROUND
    assert queue().member(ROUND, "B1").state == queue_file.HELD
    [held] = merge_events(queue_file.HOLD)
    assert "the commands of settled_files failed in its merge 3 times" in held["reason"]


def test_a_build_whose_files_alone_cant_be_settled_is_held_and_the_rest_land(
        repo, news, ready, step, fake):
    news("fail-on-bad")
    ready(file="news.txt", text=kit.news("bad"))
    for index in range(batching.MERGE_FAILS_MAX):
        name = f"proj-a/r{index}-round"
        ready(name, branch=f"r{index}", file="news.txt", text=kit.news(f"r{index}"))
        repo.commit("news.txt", kit.news(f"main{index}"))
        step()
        step()
        assert queue().member(name, "B1").state == queue_file.LANDED
    assert queue().member(ROUND, "B1").state == queue_file.HELD
    [held] = [one for one in queue().events if one.get("event") == queue_file.HOLD]
    assert held["cause"] == queue_file.MERGE_CAUSE
    assert "the news can't be sorted" in held["output"]


def test_generated_and_settled_files_of_one_merge_are_both_made(
        repo, news, ready, fake, lander_pass, tmp_path):
    table = generated_kit.generated_files()
    news("sort", f"generated_files = {{ paths = {json.dumps(table['paths'])}, "
                 f"commands = {json.dumps(table['commands'])} }}")
    generated_kit.start(repo)
    main = repo.rev()
    tips = []
    for name in ("a", "b"):
        repo.switch(f"pre-{name}", new_from=main)
        (repo.root / "news.txt").write_bytes(kit.news(name).encode())
        tips.append(generated_kit.edit(repo, f"{name}.txt", f"round {name}"))
    repo.switch("main")
    ready(base=tips[0], file=None)
    ready(OTHER, branch="other", base=tips[1], file=None)
    lander_pass()
    candidate = queue().running().candidate
    assert shown(repo, candidate) == "# a | b\na\nb\nold\n"
    assert shown(repo, candidate, "out/b.gen") == "ROUND B\n"
    assert events(tmp_path, OTHER, "queue.batch")[-1]["rebuilt"] == [generated_kit.STAMP,
                                                                     "news.txt"]


def test_a_command_that_stages_its_own_write_settles_and_shows_that_it_works(
        repo, news, ready, step, tmp_path):
    news("stage-fail-on-bad")
    ready(file="news.txt", text=kit.news("bad"))
    ready(OTHER, branch="other", file="news.txt", text=kit.news("zebra"))
    repo.commit("news.txt", kit.news("ant"))
    done = step()
    assert done.failed is None and batching.SETTLE_STEP in done.through
    assert shown(repo, queue().running().candidate) == "# ant | zebra\nant\nold\nzebra\n"
    assert events(tmp_path, OTHER, "queue.batch")[-1]["rebuilt"] == ["news.txt"]
    [failed] = merge_events(queue_file.MERGE_FAILED)
    assert failed["round"] == ROUND and "the news can't be sorted" in failed["output"]


def test_a_commit_a_command_made_for_one_build_stays_under_no_other_merge(
        repo, news, ready, step):
    news("commit-on-stray")
    ready(file="news.txt", text=kit.news("stray"))
    ready(OTHER, branch="other", file="news.txt", text=kit.news("zebra"))
    main = repo.commit("news.txt", kit.news("ant"))
    done = step()
    assert done.failed is None
    candidate = queue().running().candidate
    assert parents(repo, candidate) == [main, tip_of(OTHER)]
    assert "stray.txt" not in repo.git("ls-tree", "--name-only", candidate).splitlines()
    assert [one[0] for one in queue().running().members] == [OTHER]
    [failed] = merge_events(queue_file.MERGE_FAILED)
    assert failed["round"] == ROUND
    assert "a command committed or ended the merge: HEAD was " in failed["output"]
    assert queue().member(ROUND, "B1").state == queue_file.QUEUED and place_is_clean()
    step()
    assert queue().member(OTHER, "B1").state == queue_file.LANDED
    assert repo.rev("main") == candidate


def test_each_retry_at_the_base_is_made_there_after_one_that_went_through(
        repo, news, ready, step):
    news("fail-on-top")
    ready(OTHER, branch="other", file="news.txt", text=kit.news("top-a"))
    ready(file="news.txt", text=kit.news("top-b"))
    ready(THIRD, branch="third", file="news.txt", text=kit.news("top-c"))
    repo.commit("news.txt", kit.news("ant"))
    done = step()
    assert done.failed is None
    assert [one[0] for one in queue().running().members] == [OTHER]
    # Both fail on top of the other build's news, and both go through alone at the base.
    assert sum("merges at the base" in one for one in step.said) == 2
    assert not merge_events(queue_file.MERGE_FAILED)
    assert [queue().member(one, "B1").state for one in (ROUND, THIRD)] == [
        queue_file.QUEUED] * 2
    assert place_is_clean()


def test_each_trial_is_made_at_the_base_after_one_that_went_through(
        repo, news, ready, step, monkeypatch):
    news("keep-or-bad")
    ready(file="news.txt", text=kit.news("bad"))
    ready(OTHER, branch="other", file="news.txt", text=kit.news("keep"))
    ready(THIRD, branch="third", file="news.txt", text=kit.news("zebra"))
    repo.commit("news.txt", kit.news("ant"))
    take_only(monkeypatch, ROUND)
    done = step()
    # The first trial goes through with nothing changed, so the trials go on; the
    # second fails on top of the first and is settled at the base.
    assert done.tried == (f"{OTHER} B1 {tip_of(OTHER)}", f"{THIRD} B1 {tip_of(THIRD)}")
    assert done.failed is None
    [failed] = merge_events(queue_file.MERGE_FAILED)
    assert failed["round"] == ROUND
    assert place_is_clean()


@pytest.mark.parametrize("settled_beside", [False, True],
                         ids=["nothing else settled", "a third build settled"])
def test_a_build_that_fails_to_settle_on_top_and_merges_alone_with_nothing_to_settle(
        repo, news, ready, step, settled_beside):
    ready(OTHER, branch="other", file="news.txt", text=kit.news("zebra"))
    ready(file="news.txt", text=kit.news("bad"))
    if settled_beside:
        ready(THIRD, branch="third", file="news.txt", text=kit.news("yak"))
    step()
    batch = queue().running()
    assert len(batch.members) == 2 + settled_beside
    repo.commit("elsewhere.txt", "the target moved\n")
    news("fail-on-bad")
    done = step()
    # In the carry the other builds' merges come first, and alone at the moved head the
    # build has nothing to settle: that shows nothing of the commands.
    failed = carry_runs(batching.CARRY_MERGE_FAILED)
    if not settled_beside:
        assert done.failed[0] == batching.SETTLE_STEP
        assert not failed and not merge_events(queue_file.HOLD)
        assert queue().running().id == batch.id and place_is_clean()
        return
    assert done.failed is None or done.failed[0] != batching.SETTLE_STEP
    [counted] = failed
    assert counted["round"] == ROUND and counted["only_on_top"] is True
