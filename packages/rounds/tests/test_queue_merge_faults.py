"""A merge that fails with no conflict in the lander's candidate build: a build is blamed
only once another build's merge went through at the same head in the same pass; with
none through, the pass fails at the step `merge` and nobody leaves."""

from __future__ import annotations

import os
import sys
import time

import pytest
from test_pass_record import Comms, telling
from test_queue_batch import (OTHER, ROUND, configure, events, fake,  # noqa: F401 -- fixtures
                              lander_pass, queue, ready, repo, round_log_of)

from moxi_rounds import (batching, ci, finishing, joining, lander, leads, pass_record,
                         places, queue_file, queue_view)
from moxi_rounds import settings as own
from moxi_rounds.gitreads import GitError

POSIX_ONLY = pytest.mark.skipif(sys.platform == "win32",
                                reason="the test's hook or signer is a script git runs "
                                       "by its #! line")


@pytest.fixture
def step(fake):
    """`step()`: one lander pass; its `batching.Outcome`, the lines it said in `said`."""
    said: list[str] = []

    def run(now: float = 0.0) -> batching.Outcome:
        done = batching.step("proj-a", candidate_ci=fake, comms=None, say=said.append,
                             clock=lambda: now, lock_wait_s=0)
        run.said = said
        return done

    return run


def script(path, body: str):
    path.write_text(f"#!{sys.executable}\n{body}\n", encoding="utf-8")
    os.chmod(path, 0o755)
    return path


def hook(repo, body: str) -> None:
    hooks = repo.root / ".git" / "hooks"
    hooks.mkdir(exist_ok=True)
    script(hooks / "pre-merge-commit", body)


REFUSES = ("import os, sys\nif os.path.exists('refused.txt'):\n"
           "    print('refused.txt is not taken'); sys.exit(1)")


def merges_failing(monkeypatch, tips: dict[str, tuple[int, str]]) -> None:
    """Make the merge of each tip of `tips` give its code and words, git untouched."""
    real = batching.QueueGit.merge

    def merge(self, tip, message):
        if tip in tips:
            return tips[tip]
        return real(self, tip, message)

    monkeypatch.setattr(batching.QueueGit, "merge", merge)


def tip_of(name: str) -> str:
    return queue().member(name, "B1").tip


def merge_events(kind: str) -> list[dict]:
    return [one for one in queue().events if one.get("event") == kind]


@POSIX_ONLY
def test_a_signer_that_fails_ejects_nobody_and_fails_the_pass_at_merge(
        repo, ready, step, tmp_path):
    signer = script(tmp_path / "signer", "import sys\nprint('no secret key', "
                    "file=sys.stderr)\nsys.exit(2)")
    ready()
    ready(OTHER, branch="other", file="other.txt")
    leads.mark(ROUND, "lead-a", by="planner")
    repo.git("config", "commit.gpgsign", "true")
    repo.git("config", "gpg.program", str(signer))
    done = step()
    assert done.failed[0] == batching.MERGE_STEP
    assert "no build's merge went through" in done.failed[1]
    assert "No build is blamed yet" in done.failed[1]
    assert batching.MERGE_STEP not in done.through
    assert done.also == ("lead-a",) and not done.at_once
    assert queue().running() is None
    assert [one.state for one in (queue().member(ROUND, "B1"), queue().member(OTHER, "B1"))
            ] == [queue_file.QUEUED] * 2
    assert not merge_events(queue_file.MERGE_FAILED) and not merge_events(queue_file.HOLD)
    assert not events(tmp_path, OTHER, "queue.ejected")


@POSIX_ONLY
def test_the_stop_is_told_once_at_the_third_and_once_when_merging_works_again(
        repo, ready, step, tmp_path):
    signer = script(tmp_path / "signer", "import sys\nsys.exit(2)")
    ready()
    leads.mark(ROUND, "lead-a", by="planner")
    repo.git("config", "commit.gpgsign", "true")
    repo.git("config", "gpg.program", str(signer))
    comms = Comms(owner="fleet-helper")
    teller = telling(comms, named=(), leads=())
    loop = pass_record.lander_loop("proj-a")
    for _ in range(3):
        pass_record.begin(loop, telling=teller)
        done = step()
        pass_record.end(loop, failed=done.failed, through=done.through, also=done.also,
                        at_once=done.at_once, tried=done.tried, telling=teller)
    assert len(comms.told) == 1
    assert comms.told[0].key[0] == pass_record.FAILS_KEY
    assert comms.told[0].to == ["lead-a"]
    assert comms.told[0].options["to_queue_owner"] is True
    repo.git("config", "--unset", "commit.gpgsign")
    pass_record.begin(loop, telling=teller)
    done = step()
    assert done.failed is None and batching.MERGE_STEP in done.through
    pass_record.end(loop, failed=done.failed, through=done.through, telling=teller)
    assert [one.key[0] for one in comms.told] == [pass_record.FAILS_KEY,
                                                  pass_record.RUNS_KEY]
    assert queue().running().members[0][:2] == (ROUND, "B1")


@POSIX_ONLY
def test_a_build_a_hook_refuses_alone_waits_until_another_merge_goes_through(
        repo, ready, step, tmp_path):
    hook(repo, REFUSES)
    ready(file="refused.txt")
    done = step()
    assert done.failed[0] == batching.MERGE_STEP
    assert "refused.txt is not taken" in done.failed[1]
    assert queue().member(ROUND, "B1").state == queue_file.QUEUED
    ready(OTHER, branch="other", file="other.txt")
    done = step()
    assert done.failed is None and batching.MERGE_STEP in done.through
    ejected = events(tmp_path, ROUND, "queue.ejected")[-1]
    assert ejected["reason"] == "a commit hook refused its merge"
    assert "refused.txt is not taken" in ejected["output"]
    assert [one[:2] for one in queue().running().members] == [(OTHER, "B1")]


@POSIX_ONLY
def test_a_member_refused_only_on_top_of_another_waits_uncounted(
        repo, ready, step, tmp_path):
    hook(repo, "import os, sys\nif os.path.exists('work.txt') and "
               "os.path.exists('refused.txt'):\n    sys.exit(1)")
    ready()
    ready(OTHER, branch="other", file="refused.txt")
    candidate = None
    done = step()
    assert done.failed is None
    batch = queue().running()
    candidate = batch.candidate
    assert [one[:2] for one in batch.members] == [(ROUND, "B1")]
    assert repo.git("rev-parse", f"{batch.branch}") == candidate
    assert queue().member(OTHER, "B1").state == queue_file.QUEUED
    assert queue().member(OTHER, "B1").merge_failures == 0
    assert not events(tmp_path, OTHER, "queue.ejected")
    assert any("merges at the base" in line for line in step.said)


def test_any_other_failure_while_another_merges_is_counted_and_held_at_the_third(
        repo, ready, step, monkeypatch, tmp_path):
    ready()
    ready(OTHER, branch="other", file="other.txt")
    merges_failing(monkeypatch, {tip_of(ROUND): (128, "fatal: a fault of this build")})
    for _ in range(2):
        queue_file.append("proj-a", {"event": queue_file.MERGE_FAILED, "round": ROUND,
                                     "stage": "B1", "tip": tip_of(ROUND), "head": "x"})
    assert queue().member(ROUND, "B1").merge_failures == 2
    done = step()
    assert done.failed is None
    member = queue().member(ROUND, "B1")
    assert member.state == queue_file.HELD and member.cause == queue_file.MERGE_CAUSE
    assert "failed 3 times in a row" in member.reason
    hold = merge_events(queue_file.HOLD)[-1]
    assert hold["output"] == "fatal: a fault of this build" and hold["code"] == 128
    told = [one for one in queue().events if one.get("event") == queue_file.TOLD
            and one.get("about") == "held"]
    assert told and "git said: fatal: a fault of this build" in told[-1]["text"]
    assert f"moxi rounds finish {ROUND} B1 --leave" in told[-1]["text"]
    assert [one[:2] for one in queue().running().members] == [(OTHER, "B1")]
    step()
    assert queue().member(ROUND, "B1").state == queue_file.HELD
    joining.join(ROUND, "B1", by="coder")
    again = queue().member(ROUND, "B1")
    assert again.state == queue_file.QUEUED and again.merge_failures == 0


def test_the_queue_says_why_a_member_is_held_aside():
    events_ = [{"event": queue_file.JOIN, "round": ROUND, "stage": "B1", "tip": "t1"},
               {"event": queue_file.HOLD, "round": ROUND, "stage": "B1", "tip": "t1",
                "cause": queue_file.MERGE_CAUSE,
                "reason": "its merge failed 3 times in a row while other builds' "
                          "merges went through"},
               {"event": queue_file.JOIN, "round": OTHER, "stage": "B1", "tip": "t2"},
               {"event": queue_file.HOLD, "round": OTHER, "stage": "B1", "tip": "t2"}]
    said = queue_view.lines(queue_file.fold("proj-a", events_), lander_runs=False)
    assert (f"  {ROUND} B1 at t1: its merge failed 3 times in a row while other builds' "
            "merges went through; other builds keep landing") in said
    assert (f"  {OTHER} B1 at t2: comparison did not prove the failure new; other "
            "builds keep landing") in said


def test_one_failure_while_another_merges_is_a_merge_failed_and_stays(
        repo, ready, step, monkeypatch):
    ready()
    ready(OTHER, branch="other", file="other.txt")
    merges_failing(monkeypatch, {tip_of(ROUND): (128, "fatal: once")})
    step()
    member = queue().member(ROUND, "B1")
    assert member.state == queue_file.QUEUED and member.merge_failures == 1
    failed = merge_events(queue_file.MERGE_FAILED)[-1]
    assert failed["head"] == queue().running().main and failed["code"] == 128


def test_a_batch_that_takes_the_member_clears_its_count():
    events_ = [{"event": queue_file.JOIN, "round": ROUND, "stage": "B1", "tip": "t1"},
               {"event": queue_file.MERGE_FAILED, "round": ROUND, "stage": "B1",
                "tip": "t1"},
               {"event": queue_file.MERGE_FAILED, "round": ROUND, "stage": "B1",
                "tip": "old"}]
    assert queue_file.fold("proj-a", events_).member(ROUND, "B1").merge_failures == 1
    events_.append({"event": queue_file.BATCH, "state": queue_file.BUILT, "id": "b-1",
                    "n": 1, "main": "m", "branch": "queue-b-1",
                    "members": [{"round": ROUND, "stage": "B1", "tip": "t1"}]})
    assert queue_file.fold("proj-a", events_).member(ROUND, "B1").merge_failures == 0
    older = [{"event": "a kind from a newer lander", "round": ROUND, "stage": "B1"},
             *events_[:1]]
    assert queue_file.fold("proj-a", older).member(ROUND, "B1").state == queue_file.QUEUED


def test_a_merge_past_its_time_limit_is_held_at_once_when_another_merges(
        repo, ready, step, monkeypatch):
    ready()
    ready(OTHER, branch="other", file="other.txt")
    words = f"the merge gave no answer in {finishing.MERGE_TIMEOUT_S:g} seconds"
    merges_failing(monkeypatch, {tip_of(ROUND): (124, words)})
    done = step()
    assert done.failed is None
    member = queue().member(ROUND, "B1")
    assert member.state == queue_file.HELD and "gave no answer" in member.reason
    assert not merge_events(queue_file.MERGE_FAILED)


def test_a_merge_past_its_time_limit_with_none_through_is_told_at_once(
        repo, ready, step, monkeypatch):
    ready()
    merges_failing(monkeypatch, {tip_of(ROUND): (124, "no answer")})
    done = step()
    assert done.failed[0] == batching.MERGE_STEP and done.at_once
    assert queue().member(ROUND, "B1").state == queue_file.QUEUED


def test_a_merge_past_its_time_limit_with_none_through_makes_no_trials(
        repo, ready, step, monkeypatch):
    ready()
    ready(OTHER, branch="other", file="other.txt")
    monkeypatch.setattr(batching, "take",
                        lambda waiting: [one for one in waiting.waiting()
                                         if one.name == ROUND])
    limited = tip_of(ROUND)
    seen: list[str] = []
    real = batching.QueueGit.merge

    def merge(self, tip, message):
        seen.append(tip)
        if tip == limited:
            return 124, "no answer"
        return real(self, tip, message)

    monkeypatch.setattr(batching.QueueGit, "merge", merge)
    done = step()
    assert seen == [limited]
    assert done.failed[0] == batching.MERGE_STEP and done.at_once
    assert [one.state for one in (queue().member(ROUND, "B1"),
                                  queue().member(OTHER, "B1"))] == [queue_file.QUEUED] * 2
    assert not merge_events(queue_file.HOLD)


def test_a_timed_out_merge_is_held_before_its_lock_stops_the_cleanup(
        repo, ready, step, monkeypatch):
    ready(OTHER, branch="other", file="other.txt")
    ready()
    place = batching.place_of(own.load(), "proj-a")
    real = batching.QueueGit.merge
    tip = tip_of(ROUND)

    def merge(self, merged_tip, message):
        if merged_tip != tip:
            return real(self, merged_tip, message)
        (places.worktree_git_dir(place) / "index.lock").write_text("", encoding="utf-8")
        return 124, "no answer"

    monkeypatch.setattr(batching.QueueGit, "merge", merge)
    done = step()
    assert done.failed[0] == batching.WORKTREE_STEP
    assert queue().member(ROUND, "B1").state == queue_file.HELD
    assert queue().running() is None
    lock = places.worktree_git_dir(place) / "index.lock"
    old = time.time() - 600
    os.utime(lock, (old, old))
    with lander.holding("proj-a") as taken:
        assert taken
        done = step()
    assert done.failed is None and not lock.exists()
    assert [one[:2] for one in queue().running().members] == [(OTHER, "B1")]


@POSIX_ONLY
def test_a_trial_of_another_waiting_build_proves_the_merge_and_is_dropped(
        repo, ready, step, monkeypatch, tmp_path):
    hook(repo, REFUSES)
    ready(file="refused.txt")
    ready(OTHER, branch="other", file="other.txt")
    monkeypatch.setattr(batching, "take",
                        lambda queue: [one for one in queue.waiting() if one.name == ROUND])
    done = step()
    assert done.failed is None and batching.MERGE_STEP in done.through
    assert done.tried == (f"{OTHER} B1 {tip_of(OTHER)}",)
    assert events(tmp_path, ROUND, "queue.ejected")[-1]["reason"] == (
        "a commit hook refused its merge")
    assert queue().member(OTHER, "B1").state == queue_file.QUEUED
    assert queue().running() is None
    assert not [one for one in queue().events if one.get("event") == queue_file.TOLD
                and OTHER in str(one.get("member"))]


def test_trials_go_to_builds_not_tried_in_this_streak_first(
        repo, ready, step, monkeypatch):
    ready()
    ready(OTHER, branch="other", file="other.txt")
    third = "proj-a/c-round"
    ready(third, branch="third", file="third.txt")
    failing = {tip_of(name): (128, "fatal: no merge here")
               for name in (ROUND, OTHER, third)}
    merges_failing(monkeypatch, failing)
    monkeypatch.setattr(batching, "take",
                        lambda queue: [one for one in queue.waiting() if one.name == ROUND])
    loop = pass_record.lander_loop("proj-a")
    pass_record.end(loop, failed=("merge", "x"), tried=(f"{OTHER} B1 {tip_of(OTHER)}",))
    order: list[str] = []
    real_merge = batching.QueueGit.merge

    def merge(self, tip, message):
        order.append(tip)
        return real_merge(self, tip, message)

    monkeypatch.setattr(batching.QueueGit, "merge", merge)
    done = step()
    assert done.failed[0] == batching.MERGE_STEP
    assert order == [tip_of(ROUND), tip_of(third), tip_of(OTHER)]


# -- a batch merged onto a moved target (the carry) ----------------------------------------

def carry_runs(kind: str) -> list[dict]:
    return [one for one in queue().batches[0].runs if one.get("kind") == kind]


def built_and_moved(repo, ready, step, *names: str) -> str:
    """A green batch of `names` built, then main moved by a hand commit; main's head."""
    for index, name in enumerate(names):
        if name == ROUND:
            ready()
        else:
            ready(name, branch=f"b{index}", file=f"m{index}.txt")
    assert step().failed is None
    assert [one[:2] for one in queue().running().members] == [(one, "B1") for one in names]
    repo.commit("hand.txt", "a hand commit on main")
    return repo.rev("main")


def test_a_carry_whose_only_merge_fails_keeps_the_batch_and_fails_the_pass_at_merge(
        repo, ready, step, monkeypatch, tmp_path):
    built_and_moved(repo, ready, step, ROUND)
    batch = queue().running()
    leads.mark(ROUND, "lead-a", by="planner")
    merges_failing(monkeypatch, {tip_of(ROUND): (128, "fatal: no secret key")})
    for _ in range(2):
        done = step()
        assert done.failed[0] == batching.MERGE_STEP
        assert "fatal: no secret key" in done.failed[1]
        assert done.also == ("lead-a",)
        assert queue().running().id == batch.id
    assert not carry_runs(batching.CARRY) and not carry_runs(batching.CARRY_MERGE_FAILED)
    assert queue().member(ROUND, "B1").state == queue_file.IN_BATCH
    assert not events(tmp_path, ROUND, "queue.ejected")


def test_a_carry_merge_that_fails_while_another_merges_is_counted_then_held(
        repo, ready, step, monkeypatch):
    head = built_and_moved(repo, ready, step, ROUND, OTHER)
    batch = queue().running()
    merges_failing(monkeypatch, {tip_of(OTHER): (128, "fatal: a fault of this build")})
    for count in (1, 2):
        done = step()
        assert done.failed is None and batching.MERGE_STEP in done.through
        assert queue().running().id == batch.id
        failed = carry_runs(batching.CARRY_MERGE_FAILED)
        assert len(failed) == count
        assert failed[-1]["head"] == head and failed[-1]["round"] == OTHER
        assert failed[-1]["code"] == 128
    assert not carry_runs(batching.CARRY)
    step()
    (carried,) = carry_runs(batching.CARRY)
    assert carried["carried"] is False and "held aside for its merge" in carried["why"]
    assert queue().batches[0].why == batching.MOVED_WHY
    held = queue().member(OTHER, "B1")
    assert held.state == queue_file.HELD and held.cause == queue_file.MERGE_CAUSE
    assert "failed 3 times in a row" in held.reason
    assert queue().member(ROUND, "B1").state == queue_file.QUEUED


def test_a_carry_merge_past_its_time_limit_on_top_of_another_is_held_and_ends_it(
        repo, ready, step, monkeypatch):
    built_and_moved(repo, ready, step, ROUND, OTHER)
    merges_failing(monkeypatch, {tip_of(OTHER): (124, "no answer")})
    done = step()
    assert done.failed is None
    (carried,) = carry_runs(batching.CARRY)
    assert carried["carried"] is False and "commit" not in carried
    assert queue().member(OTHER, "B1").state == queue_file.HELD
    assert not carry_runs(batching.CARRY_MERGE_FAILED)


def _fail_on_top(monkeypatch, tip: str, head: str):
    """Fail `tip`'s merge with no conflict while the worktree is not at `head`."""
    real = batching.QueueGit.merge

    def merge(self, merged_tip, message):
        if merged_tip == tip and self.head() != head:
            return 128, "fatal: only on top"
        return real(self, merged_tip, message)

    monkeypatch.setattr(batching.QueueGit, "merge", merge)


def test_a_carry_merge_that_fails_once_only_on_top_keeps_the_green_run(
        repo, ready, step, monkeypatch, fake):
    ready()
    ready(OTHER, branch="b1", file="m1.txt")
    assert step().failed is None
    batch = queue().running()
    candidate = str(batch.candidate)
    repo.git("commit", "--allow-empty", "-q", "-m", "main moves with no change")
    head = repo.rev("main")
    _fail_on_top(monkeypatch, tip_of(OTHER), head)
    done = step()
    assert done.failed is None and queue().running().id == batch.id
    (failed,) = carry_runs(batching.CARRY_MERGE_FAILED)
    assert failed["only_on_top"] is True and failed["head"] == head
    assert failed["round"] == OTHER
    assert queue().member(OTHER, "B1").state == queue_file.IN_BATCH
    read = next(one for one in queue().running().runs if one.get("kind") == batching.READ)
    assert read["reading"] == ci.GREEN
    assert not carry_runs(batching.CARRY)
    monkeypatch.undo()
    done = step()
    assert done.failed is None
    (carried,) = carry_runs(batching.CARRY)
    assert carried["carried"] is True
    assert carried["check"] == {"kind": "none", "same_tree": candidate}
    assert fake.checks == []


def test_a_carry_merge_that_fails_only_on_top_three_times_ends_and_holds_nobody(
        repo, ready, step, monkeypatch):
    head = built_and_moved(repo, ready, step, ROUND, OTHER)
    _fail_on_top(monkeypatch, tip_of(OTHER), head)
    batch = queue().running()
    for count in (1, 2):
        done = step()
        assert done.failed is None and queue().running().id == batch.id
        failed = carry_runs(batching.CARRY_MERGE_FAILED)
        assert len(failed) == count and failed[-1]["only_on_top"] is True
        assert queue().member(OTHER, "B1").state == queue_file.IN_BATCH
    step()
    (carried,) = carry_runs(batching.CARRY)
    assert carried["carried"] is False and "fails only on top" in carried["why"]
    failed = carry_runs(batching.CARRY_MERGE_FAILED)
    assert len(failed) == 3 and all(one["only_on_top"] is True for one in failed)
    assert queue().batches[0].why == batching.MOVED_WHY
    assert queue().member(OTHER, "B1").state == queue_file.QUEUED
    assert queue().member(ROUND, "B1").state == queue_file.QUEUED
    assert not merge_events(queue_file.HOLD)


def test_two_failures_only_on_top_then_one_of_its_own_holds_nobody(
        repo, ready, step, monkeypatch):
    head = built_and_moved(repo, ready, step, ROUND, OTHER)
    real = batching.QueueGit.merge
    tip = tip_of(OTHER)
    mode = {"on_top": True}

    def merge(self, merged_tip, message):
        on_top = mode["on_top"] and self.head() != head
        if merged_tip == tip and (on_top or not mode["on_top"]):
            return 128, "fatal: only on top" if mode["on_top"] else "fatal: its own"
        return real(self, merged_tip, message)

    monkeypatch.setattr(batching.QueueGit, "merge", merge)
    batch = queue().running().id
    for _ in range(2):
        done = step()
        assert done.failed is None and queue().running().id == batch
    mode["on_top"] = False
    done = step()
    assert done.failed is None and queue().running().id == batch
    failed = carry_runs(batching.CARRY_MERGE_FAILED)
    assert [one["only_on_top"] for one in failed] == [True, True, False]
    assert queue().member(OTHER, "B1").state == queue_file.IN_BATCH
    assert not merge_events(queue_file.HOLD)
    assert not carry_runs(batching.CARRY)


def test_the_count_of_failed_reads_passes_over_a_failed_carry_merge():
    runs = [{"kind": batching.READ_FAILED}, {"kind": batching.CARRY_MERGE_FAILED},
            {"kind": batching.READ_FAILED}]
    assert len(batching._failed_reads(runs)) == 2


# -- a round that can't be read ----------------------------------------------------------

def unreadable(tmp_path, name: str = ROUND):
    """Break `name`'s round log with a line that is no event; a call that mends it."""
    path = round_log_of(tmp_path, name)
    kept = path.read_bytes()
    with path.open("a", encoding="utf-8") as log_fh:
        log_fh.write("not an event\n")
    return lambda: path.write_bytes(kept)


def unread_counted(name: str, times_: int) -> None:
    for _ in range(times_):
        queue_file.append("proj-a", {"event": queue_file.MERGE_FAILED, "round": name,
                                     "stage": "B1", "tip": tip_of(name),
                                     "unread": "earlier"})


def test_a_round_that_cant_be_read_alone_stays_and_fails_the_pass_at_round(
        repo, ready, step, tmp_path):
    ready()
    mend = unreadable(tmp_path)
    for _ in range(2):
        done = step()
        assert done.failed[0] == batching.ROUND_STEP
        assert "can't be read" in done.failed[1] and "No build is blamed yet" in done.failed[1]
        assert batching.ROUND_STEP not in done.through
        assert queue().member(ROUND, "B1").state == queue_file.QUEUED
    assert queue().running() is None
    assert not merge_events(queue_file.MERGE_FAILED) and not merge_events(queue_file.LEFT)
    mend()
    done = step()
    assert done.failed is None and batching.ROUND_STEP in done.through
    assert queue().running().members[0][:2] == (ROUND, "B1")


def test_a_git_error_on_the_branch_is_a_round_that_cant_be_read(
        repo, ready, step, monkeypatch):
    ready()
    real = batching.QueueGit.branch

    def branch(self, name):
        if name == "work":
            raise GitError(["git", "rev-parse"], "said: fatal: bad object")
        return real(self, name)

    monkeypatch.setattr(batching.QueueGit, "branch", branch)
    done = step()
    assert done.failed[0] == batching.ROUND_STEP and "bad object" in done.failed[1]
    assert queue().member(ROUND, "B1").state == queue_file.QUEUED


def test_a_round_that_cant_be_read_beside_one_read_is_counted_and_the_rest_build(
        repo, ready, step, tmp_path):
    ready()
    ready(OTHER, branch="other", file="other.txt")
    unreadable(tmp_path)
    done = step()
    assert done.failed is None and batching.ROUND_STEP in done.through
    assert [one[:2] for one in queue().running().members] == [(OTHER, "B1")]
    member = queue().member(ROUND, "B1")
    assert member.state == queue_file.QUEUED and member.merge_failures == 1
    (failed,) = merge_events(queue_file.MERGE_FAILED)
    assert failed["unread"] and "head" not in failed
    assert not merge_events(queue_file.LEFT)


def test_a_round_that_cant_be_read_is_held_at_the_third_and_told(
        repo, ready, step, tmp_path):
    ready()
    ready(OTHER, branch="other", file="other.txt")
    unread_counted(ROUND, 2)
    unreadable(tmp_path)
    done = step()
    assert done.failed is None
    member = queue().member(ROUND, "B1")
    assert member.state == queue_file.HELD and member.cause == queue_file.MERGE_CAUSE
    assert "couldn't be read 3 times in a row" in member.reason
    told = [one for one in queue().events if one.get("event") == queue_file.TOLD
            and one.get("about") == "held"]
    assert told and f"moxi rounds finish {ROUND} B1 --leave" in told[-1]["text"]
    done = step()
    assert done.failed is None
    assert queue().member(ROUND, "B1").state == queue_file.HELD
    assert any("its hold stays" in line for line in step.said)


def test_a_member_of_a_running_batch_whose_round_cant_be_read_keeps_it_from_landing(
        repo, ready, step, tmp_path):
    ready()
    ready(OTHER, branch="other", file="other.txt")
    assert step().failed is None
    batch = queue().running()
    main = repo.rev("main")
    mend = unreadable(tmp_path, OTHER)
    done = step()
    assert done.failed is None
    assert repo.rev("main") == main and queue().running().id == batch.id
    member = queue().member(OTHER, "B1")
    assert member.state == queue_file.IN_BATCH and member.merge_failures == 1
    mend()
    step()
    assert repo.rev("main") != main and queue().member(OTHER, "B1").state == queue_file.LANDED


def test_a_member_held_out_of_a_running_batch_leaves_the_rest_as_survivors(
        repo, ready, step, tmp_path):
    ready()
    ready(OTHER, branch="other", file="other.txt")
    assert step().failed is None
    batch = queue().running()
    unreadable(tmp_path, OTHER)
    unread_counted(OTHER, 2)
    assert step().failed is None
    assert queue().member(OTHER, "B1").state == queue_file.HELD
    step()
    assert queue().batch(batch.id).why == "a member left"
    assert queue().member(ROUND, "B1").state in (queue_file.IN_BATCH, queue_file.LANDED)
    assert queue().member(OTHER, "B1").state == queue_file.HELD
