"""The target's full runs: the lander pushes a head to its `ci` ref only when a red
candidate, still red after its rerun, needs the target's own failures at its `M`, or when
main is known red and the head is a landing never pushed; a green landing pushes
nothing. One push helper never pushes while an older owed head's run still goes; an
owed head whose push shows no run is pushed again only while its run is still wanted,
else given up quietly, and given up with the director told after a second push; a
given-up head is still read. The lander stays only while a head it pushed is owed a
read. The head is read each pass with no push, so a run there starts or ends a red
spell: a red run, after its one rerun, starts a spell owned by the lead of the earliest
landing it covers that has a lead (told every covered landing and its lead), or goes to
the director; the owner is reached by what comms reads of its session; a green run ends
the spell, and the spell line says the commit last read and the landings after it."""

from __future__ import annotations

import pytest
from test_queue_batch import (  # noqa: F401 -- fixtures
    IN_LINUX, IN_SCOPED, OTHER, ROUND, STEP_S, attempt, beside_ids, configure, fake,
    halve_four, join_round, queue, read_through_queue_ci, ready, repo, running_in)
from test_queue_telling import (  # noqa: F401 -- fixtures
    comms, config_text, lander_pass, no_lander_process, told)

from moxi_rounds import (batching, ci, lander, leads, notice_timer, queue_ci,
                         queue_file, queue_view, settings, telling)
from moxi_rounds.cli import main

ONE_FAILS = {"job": "linux", "test": "tests/test_a.py::test_one"}
TWO_FAILS = {"job": "linux", "test": "tests/test_b.py::test_two"}


@pytest.fixture
def with_ref(write_config):
    """The project's `ci` names `ref = "ci/{branch}"`, and `director` names `dir-a`."""
    write_config(config_text(ref=True, table='director = "dir-a"'))


def hand_commit(repo, name: str) -> str:
    repo.git("checkout", "--quiet", "main")
    return repo.commit(name, f"a commit made by hand: {name}")


def landed(lander_pass, name: str = ROUND) -> None:
    lander_pass()
    lander_pass()
    assert queue().member(name, "B1").state == queue_file.LANDED


def read_at(head: str, unread: int = 0) -> str:
    """How the spell line names a spell since `head`, read last there."""
    return (f"{head[:12]} (last read at {head[:12]}, {unread} landing"
            f"{'' if unread == 1 else 's'} after it unread)")


def main_pushes(fake) -> list[str]:
    return [commit for commit, ref in fake.pushes if ref == "ci/main"]


# -- the push and the read ---------------------------------------------------------------

def test_a_candidates_full_run_at_the_landed_head_is_mains_full_run(
        repo, ready, fake, lander_pass, with_ref):
    ready()
    landed(lander_pass)
    head = repo.rev("main")
    # The candidate ran the full workflows at this very commit: no second run is owed.
    assert (queue().main_at(head)["event"], queue().main_at(head)["run"]) == (
        queue_file.GREEN, ["101"])
    assert main_pushes(fake) == []
    assert lander.settled("proj-a", queue())
    ref = next(ref for commit, ref in fake.pushes if commit == head)
    assert (f"main's last full run: green at {head[:12]}, run ['101'], the candidate's "
            f"run on {ref}") in queue_view.lines(queue(), lander_runs=False)


def test_an_old_green_naming_a_candidates_run_counts_as_mains_and_says_so():
    old, kept = "o" * 40, "k" * 40
    events = [
        {"event": queue_file.GREEN, "head": kept, "run": ["7"]},
        {"event": queue_file.BATCH, "state": queue_file.BUILT, "id": "kkk-1", "n": 1,
         "main": kept, "branch": "queue-kkk-1", "candidate": old,
         "members": [{"round": ROUND, "stage": "B1", "tip": "t" * 40}]},
        {"event": queue_file.RUN, "batch": "kkk-1", "kind": batching.PUSHED,
         "ref": "ci/queue-kkk-1"},
        {"event": queue_file.RUN, "batch": "kkk-1", "kind": batching.READ,
         "reading": ci.GREEN, "runs": ["9"]},
        {"event": queue_file.GREEN, "head": old, "run": ["9"]},
    ]
    found = queue_file.fold("proj-a", events)
    assert [one["head"] for one in found.mains] == [kept, old]
    assert found.main_at(old)["run"] == ["9"]
    assert (f"main's last full run: green at {old[:12]}, run ['9'], the candidate's run "
            "on ci/queue-kkk-1") in queue_view.lines(found, lander_runs=False)
    found = queue_file.fold("proj-a", events[:1])
    assert f"main's last full run: green at {kept[:12]}, run ['7']" in queue_view.lines(
        found, lander_runs=False)


def red_listed(lander_pass, fake, now: float) -> None:
    """Take each running batch, pushed and not yet read, red through its one rerun until
    its failures are listed, over the passes at `now`, `now + 1` and `now + 2`: read red
    and rerun, the rerun going, red again."""
    fake.word = ci.RED
    lander_pass(now)
    fake.word = ci.PENDING
    lander_pass(now + 1)
    fake.word = ci.RED
    lander_pass(now + 2)


def a_red_batch_on(repo, ready, fake, lander_pass, *, word: str = ci.ABSENT,
                   others: bool = False) -> str:
    """One batch built on the target's head `M` (and a second member with `others`),
    `M`'s full run reading `word`, its candidate red through its rerun with a failure
    of its own by the pass at 3.0. Returns `M`."""
    head = repo.rev("main")
    ready()
    if others:
        ready(OTHER, branch="other", file="other.txt")
    fake.failed, fake.failed_at[head] = [IN_SCOPED], [IN_LINUX]
    fake.words[head] = word
    lander_pass(0.0)
    red_listed(lander_pass, fake, 1.0)
    return head


def gave_up() -> list[tuple[str, str | None]]:
    return [(one["head"], one.get("why")) for one in queue().head_runs
            if one.get("kind") == batching.GAVE_UP]


def test_a_green_landing_pushes_nothing_and_the_lander_settles(
        repo, ready, fake, lander_pass, with_ref):
    ready()
    lander_pass()
    fake.full_word = ci.ABSENT
    lander_pass()
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    head = repo.rev("main")
    # The candidate read green at this very commit; only a full run counts for main.
    assert head in fake.full_reads and queue().main_at(head) is None
    assert main_pushes(fake) == [] and lander.settled("proj-a", queue())
    lander_pass(batching.ABSENT_S + 1)
    assert main_pushes(fake) == [] and gave_up() == []
    # a full run there all the same (pushed by hand) is read, with no push
    fake.full_word = ci.GREEN
    lander_pass(batching.ABSENT_S + 2)
    assert queue().main_at(head)["event"] == queue_file.GREEN


@pytest.mark.parametrize("word, others, end", [
    (ci.RED, False, queue_file.LANDED),
    (ci.GREEN, False, batching.CONFIRM_WHY),
    (ci.GREEN, True, batching.HALVED_WHY),
], ids=["lands", "confirms", "halves"])
def test_a_red_candidate_pushes_m_only_after_its_rerun_and_goes_on_once_ms_run_is_read(
        repo, ready, fake, lander_pass, with_ref, word, others, end):
    head = repo.rev("main")
    ready()
    if others:
        ready(OTHER, branch="other", file="other.txt")
    fake.failed, fake.failed_at[head] = [IN_SCOPED], [IN_LINUX]
    fake.words[head] = ci.ABSENT
    lander_pass(0.0)
    fake.word = ci.RED
    lander_pass(1.0)
    # read red: rerun, and M is not pushed yet
    assert ("101",) in [runs for runs, _failed in fake.reruns] and main_pushes(fake) == []
    fake.word = ci.PENDING
    lander_pass(2.0)
    assert main_pushes(fake) == []
    fake.word = ci.RED
    lander_pass(3.0)
    assert main_pushes(fake) == [head]
    if others:
        assert queue().batches[0].why == batching.HALVED_WHY
        halves = queue().running_batches()
        assert [one.role for one in halves] == [batching.HALF] * 2
        assert {one.comparison for one in halves} == {head}
    else:
        assert queue().waiting_on["reason"] == f"the full run of main at {head[:12]}"
    fake.words[head] = word
    lander_pass(4.0)
    lander_pass(4.0 + batching.ABSENT_S)
    assert main_pushes(fake) == [head]
    if end in (batching.CONFIRM_WHY, batching.HALVED_WHY):
        assert queue().batches[0].why == end
        roles = {one.role for one in queue().running_batches()}
        expected = {batching.CONFIRMATION}
        assert roles == expected
    else:
        assert queue().member(ROUND, "B1").state == end
        # the landing's own run, read red at the target's head, is read to its end
        landing = repo.rev("main")
        assert batching.owed_heads(queue()) == [landing]
        assert not lander.settled("proj-a", queue())
        fake.word = ci.PENDING
        lander_pass(5.0 + batching.ABSENT_S)
        fake.word = ci.RED
        lander_pass(6.0 + batching.ABSENT_S)
        assert queue().main_at(landing)["event"] == queue_file.RED
        assert lander.settled("proj-a", queue())


def test_a_target_moved_before_ms_push_pushes_nothing_and_ends_the_batch(
        repo, ready, fake, lander_pass, with_ref):
    head = repo.rev("main")
    ready()
    fake.failed, fake.words[head] = [IN_SCOPED], ci.ABSENT
    lander_pass(0.0)
    fake.word = ci.RED
    lander_pass(1.0)
    fake.word = ci.PENDING
    lander_pass(2.0)
    hand_commit(repo, "hand.txt")
    fake.word = ci.RED
    lander_pass(3.0)
    assert main_pushes(fake) == []
    assert queue().batches[0].why == batching.MOVED_WHY
    assert queue().member(ROUND, "B1").state == queue_file.QUEUED


def test_a_red_batch_whose_m_was_read_compares_with_it_though_the_target_moved(
        repo, ready, fake, lander_pass, with_ref):
    head = repo.rev("main")
    ready()
    fake.failed, fake.words[head] = [IN_SCOPED], ci.GREEN
    lander_pass(0.0)
    assert queue().main_at(head)["event"] == queue_file.GREEN
    fake.word = ci.RED
    lander_pass(1.0)
    fake.word = ci.PENDING
    lander_pass(2.0)
    hand_commit(repo, "hand.txt")
    fake.word = ci.RED
    lander_pass(3.0)
    assert queue().member(ROUND, "B1").state == queue_file.IN_BATCH
    assert queue().batches[0].why == batching.CONFIRM_WHY
    assert main_pushes(fake) == []


@pytest.mark.parametrize("older", [ci.PENDING, ci.RED, ci.ABSENT],
                         ids=["going", "red-awaiting-its-rerun", "no-run"])
def test_a_requested_head_stays_wanted_after_the_target_moves(
        repo, ready, fake, lander_pass, with_ref, older):
    first = a_red_batch_on(repo, ready, fake, lander_pass)
    assert main_pushes(fake) == [first]
    fake.words[first] = older
    second = hand_commit(repo, "hand.txt")
    fake.words[second] = ci.ABSENT
    lander_pass(4.0)
    assert queue().batches[0].why is None
    assert queue().running().main == first
    assert first[:12] in queue().waiting_on["reason"]
    assert main_pushes(fake) == [first]


def test_with_no_ref_an_absent_requested_head_is_given_up_though_the_target_moved_first(
        repo, ready, fake, lander_pass, write_config):
    write_config(config_text(table='director = "dir-a"'))
    head = a_red_batch_on(repo, ready, fake, lander_pass, word=ci.ABSENT)
    assert gave_up() == []
    hand_commit(repo, "hand.txt")
    lander_pass(batching.ABSENT_S)
    assert gave_up() == [(head, batching.NO_REF_WHY)]
    assert queue().member(ROUND, "B1").state == queue_file.HELD
    assert queue().running() is None


def test_a_requested_head_held_back_by_an_older_run_is_pushed_after_the_target_moves(
        repo, ready, fake, lander_pass, with_ref):
    older = repo.rev("main")
    hand_commit(repo, "older.txt")
    queue_file.append("proj-a", {"event": queue_file.RUN, "head": older,
                                 "kind": batching.PUSHED, "ref": "ci/main",
                                 "pushed_s": 0.0, "code": 0, "said": ""})
    fake.words[older] = ci.PENDING
    head = a_red_batch_on(repo, ready, fake, lander_pass)
    assert main_pushes(fake) == []
    hand_commit(repo, "hand.txt")
    fake.words[older] = ci.GREEN
    lander_pass(4.0)
    assert main_pushes(fake) == [head]
    assert queue().running().main == head


def test_two_batches_red_on_the_same_m_push_it_once(
        repo, ready, fake, lander_pass, with_ref):
    head = a_red_batch_on(repo, ready, fake, lander_pass, others=True)
    assert main_pushes(fake) == [head]
    fake.words[head] = ci.PENDING
    batch = queue().running()
    queue_file.append("proj-a", {
        "event": queue_file.BATCH, "state": queue_file.ENDED, "id": batch.id,
        "why": batching.SPLIT_WHY, "regroups": [[list(one)] for one in batch.members]})
    lander_pass(4.0)
    halves = queue().running_batches()
    assert len(halves) == 2 and {one.main for one in halves} == {head}
    red_listed(lander_pass, fake, 5.0)
    for one in queue().running_batches():
        assert any(run.get("kind") == batching.FAILURES for run in one.runs)
    lander_pass(5.0 + batching.ABSENT_S)
    assert main_pushes(fake) == [head]


def test_an_owed_head_no_batch_needs_is_given_up_quietly_and_the_lander_settles(
        repo, ready, fake, lander_pass, with_ref, comms):
    head = a_red_batch_on(repo, ready, fake, lander_pass)
    assert main_pushes(fake) == [head]
    hand_commit(repo, "hand.txt")
    fake.word = ci.GREEN
    lander_pass(4.0)
    lander_pass(4.0)
    lander_pass(5.0)
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert batching.owed_heads(queue()) == [head]
    assert not lander.settled("proj-a", queue())
    lander_pass(3.0 + batching.ABSENT_S)
    assert gave_up() == [(head, batching.UNNEEDED_WHY)]
    assert main_pushes(fake) == [head] and lander.settled("proj-a", queue())
    assert not any("never" in text for text in comms.to("dir-a"))
    assert not any("never" in line for line in queue_view.lines(queue(),
                                                               lander_runs=False))


def test_a_head_given_up_quietly_is_pushed_again_by_a_batch_that_needs_it(
        repo, ready, fake, lander_pass, with_ref):
    head = a_red_batch_on(repo, ready, fake, lander_pass)
    batch = queue().running()
    queue_file.append("proj-a", {"event": queue_file.BATCH, "state": queue_file.ENDED,
                                 "id": batch.id, "why": "ended by hand"})
    later = 3.0 + batching.ABSENT_S
    lander_pass(later)
    assert queue().running().main == head
    assert gave_up() == [(head, batching.UNNEEDED_WHY)]
    red_listed(lander_pass, fake, later + 1)
    assert main_pushes(fake) == [head, head]
    assert batching.owed_heads(queue()) == [head]


def test_a_given_up_m_is_still_read_and_a_run_pushed_by_hand_lets_its_batch_go_on(
        repo, ready, fake, lander_pass, with_ref, comms):
    head = a_red_batch_on(repo, ready, fake, lander_pass)
    lander_pass(3.0 + batching.ABSENT_S)
    assert main_pushes(fake) == [head, head]
    lander_pass(3.0 + 2 * batching.ABSENT_S)
    assert gave_up() == [(head, None)]
    notice = comms.to("dir-a")[-1]
    for words in ("never started", "ci/main was pushed twice",
                  f"push {head[:12]} to ci/main by hand and the lander reads that run",
                  "a red batch waiting on it goes on"):
        assert words in notice, words
    assert queue().member(ROUND, "B1").state == queue_file.HELD
    assert any("comparison did not prove" in line for line in
               queue_view.lines(queue(), lander_runs=False))
    assert lander.settled("proj-a", queue())
    lander_pass(4.0 + 3 * batching.ABSENT_S)
    assert main_pushes(fake) == [head, head] and len(comms.to("dir-a")) == 1
    fake.words[head] = ci.GREEN
    lander_pass(5.0 + 3 * batching.ABSENT_S)
    assert queue().member(ROUND, "B1").state == queue_file.IN_BATCH
    assert queue().running().role == batching.CONFIRMATION


REFUSED = "the push word is missing\nask the operator for it"


def refuse_main(commit: str, ref: str) -> str | None:
    """Every push to `ci/main` is refused; a candidate's own ref goes out."""
    return REFUSED if ref == "ci/main" else None


def test_a_head_whose_pushes_were_refused_is_given_up_with_the_refusal_quoted(
        repo, ready, fake, lander_pass, with_ref, comms):
    fake.refuse_push = refuse_main
    head = a_red_batch_on(repo, ready, fake, lander_pass)
    lander_pass(3.0 + batching.ABSENT_S)
    assert main_pushes(fake) == [head, head]
    assert all(one["code"] == 1 for one in queue().head_runs
               if one.get("kind") == batching.PUSHED and one.get("head") == head)
    lander_pass(3.0 + 2 * batching.ABSENT_S)
    assert gave_up() == [(head, None)]
    notice = comms.to("dir-a")[-1]
    for words in ("never started", "ci/main refused the push (the push word is missing)",
                  "once what refused it is cleared, "
                  f"push {head[:12]} to ci/main by hand and the lander reads that run",
                  "a red batch waiting on it goes on"):
        assert words in notice, words
    assert "ask the operator" not in notice and "pushed twice" not in notice
    assert queue().member(ROUND, "B1").state == queue_file.HELD


def test_a_refused_head_main_moved_past_is_given_up_naming_no_push_by_hand(
        repo, ready, fake, lander_pass, with_ref, comms):
    fake.refuse_push = refuse_main
    _full, _first = a_spell_open(repo, ready, fake, lander_pass)
    later = 2 * batching.ABSENT_S
    fix = land(repo, ready, lander_pass, OTHER, later)
    assert main_pushes(fake) == [fix]
    hand_commit(repo, "hand.txt")
    lander_pass(later + batching.ABSENT_S)
    assert main_pushes(fake).count(fix) == 2
    lander_pass(later + 2 * batching.ABSENT_S)
    assert (fix, None) in gave_up()
    notice = next(text for text in comms.to("dir-a") if fix[:12] in text
                  and "never started" in text)
    assert "ci/main refused the push (the push word is missing)" in notice
    assert "by hand" not in notice
    assert "main has moved past it" in notice


def test_with_no_ref_a_red_batchs_absent_m_is_given_up_and_still_read(
        repo, ready, fake, lander_pass, write_config, comms):
    write_config(config_text(table='director = "dir-a"'))
    head = a_red_batch_on(repo, ready, fake, lander_pass, word=ci.ABSENT)
    assert main_pushes(fake) == [] and gave_up() == []
    lander_pass(batching.ABSENT_S)
    assert gave_up() == [(head, batching.NO_REF_WHY)]
    lander_pass(2 * batching.ABSENT_S)
    told_dir = comms.to("dir-a")
    assert len(told_dir) == 1 and "names no ref" in told_dir[0]
    assert f"main's full run at {head[:12]} never showed" in told_dir[0]
    assert "run the full workflows there by hand and the lander reads that run" in (
        told_dir[0])
    assert (f"main's full run at {head[:12]} never showed, and the ci setting names no "
            "ref to push it to") in queue_view.lines(queue(), lander_runs=False)
    assert queue().member(ROUND, "B1").state == queue_file.HELD
    fake.words[head] = ci.GREEN
    lander_pass(3 * batching.ABSENT_S)
    assert queue().member(ROUND, "B1").state == queue_file.IN_BATCH
    assert queue().running().role == batching.CONFIRMATION


def test_mains_run_still_running_is_not_rerun_or_read(
        repo, ready, fake, lander_pass, with_ref, monkeypatch):
    ready()
    landed(lander_pass)
    head = hand_commit(repo, "one.txt")
    runs = read_through_queue_ci(fake, monkeypatch, main=True)
    lander_pass(0.0)
    lander_pass(batching.ABSENT_S)
    assert queue().main_at(head) is None
    assert fake.reruns == [] and fake.failure_reads == [] and main_pushes(fake) == []
    read = [one for one in queue().head_runs if one.get("head") == head]
    assert [(one["kind"], one["reading"], one["running"]) for one in read] == [
        (batching.READ, ci.PENDING, ["101"])]
    # the lander pushed nothing, but a run read going keeps it until the run ends
    assert batching.owed_heads(queue()) == [head]
    assert not lander.settled("proj-a", queue())
    runs.finish()
    lander_pass(2 * batching.ABSENT_S)
    assert fake.reruns == [(("101",), True)] and fake.failure_reads == []


def a_run_read_going_then_moved_past(repo, ready, lander_pass, fake) -> str:
    """A full run at the target's head that the lander did not push (a nightly one),
    read going at the pass at 0.0; then the target moves to a commit with no full run.
    Returns the head read going."""
    ready()
    landed(lander_pass)
    head = hand_commit(repo, "one.txt")
    fake.words[head] = ci.PENDING
    lander_pass(0.0)
    assert batching.owed_heads(queue()) == [head]
    assert not lander.settled("proj-a", queue())
    fake.words[hand_commit(repo, "two.txt")] = ci.ABSENT
    return head


@pytest.mark.parametrize("end", [ci.GREEN, ci.RED])
def test_a_full_run_read_going_is_read_to_its_end_after_the_target_moves(
        repo, ready, fake, lander_pass, with_ref, end):
    head = a_run_read_going_then_moved_past(repo, ready, lander_pass, fake)
    lander_pass(1.0)
    assert batching.owed_heads(queue()) == [head]
    assert not lander.settled("proj-a", queue())
    if end == ci.RED:
        fake.words[head] = ci.RED
        lander_pass(2.0)
        assert fake.reruns == [(("201",), True)]
        fake.words[head] = ci.PENDING
        lander_pass(3.0)
    fake.words[head] = end
    lander_pass(4.0)
    assert queue().main_at(head)["event"] == end
    assert batching.owed_heads(queue()) == [] and lander.settled("proj-a", queue())
    assert main_pushes(fake) == []


def test_a_run_read_going_whose_read_says_no_run_is_owed_no_more(
        repo, ready, fake, lander_pass, with_ref):
    head = a_run_read_going_then_moved_past(repo, ready, lander_pass, fake)
    fake.words[head] = ci.ABSENT
    lander_pass(1.0)
    assert batching.owed_heads(queue()) == [] and lander.settled("proj-a", queue())
    lander_pass(1.0 + 3 * batching.ABSENT_S)
    assert main_pushes(fake) == [] and gave_up() == []
    assert queue().main_at(head) is None


def test_a_run_read_going_is_owed_no_more_once_a_newer_full_run_is_read(
        repo, ready, fake, lander_pass, with_ref):
    head = a_run_read_going_then_moved_past(repo, ready, lander_pass, fake)
    newer = repo.rev("main")
    fake.words[newer] = ci.GREEN
    lander_pass(1.0)
    assert queue().main_at(newer)["event"] == queue_file.GREEN
    assert batching.owed_heads(queue()) == [] and lander.settled("proj-a", queue())
    # its red, read after the newer green, would turn the target red: it is not read
    fake.words[head] = ci.RED
    lander_pass(2.0)
    assert queue().main_at(head) is None and not queue().is_target_red()
    assert fake.reruns == []


def test_mains_run_green_on_the_jobs_it_is_read_by_stands_while_other_jobs_go(
        repo, ready, fake, lander_pass, with_ref, monkeypatch):
    ready()
    landed(lander_pass)
    head = hand_commit(repo, "one.txt")
    runs = read_through_queue_ci(fake, monkeypatch, main=True)
    runs.green_going()
    runs.id = 301
    lander_pass(0.0)
    assert queue().main_at(head)["event"] == queue_file.GREEN
    read = [one for one in queue().head_runs if one.get("head") == head]
    assert [(one["kind"], one["reading"], one.get("running")) for one in read] == [
        (batching.READ, ci.GREEN, None)]


@pytest.mark.parametrize("stands_for, said", [
    ({"scoped": "linux", "web": "browser"},
     " (.github/workflows/queue.yml; scoped stands for linux, web stands for browser)"),
    (None, " (.github/workflows/queue.yml)"),
], ids=["stands-for", "paths-alone"])
def test_the_queue_names_the_candidates_run_of_the_last_landing(stands_for, said):
    flow = {"path": ".github/workflows/queue.yml", "reading": ci.GREEN}
    if stands_for:
        flow["stands_for"] = stands_for
    landing = "l" * 40
    events = [
        {"event": queue_file.BATCH, "state": queue_file.BUILT, "id": "mmm-1", "n": 1,
         "main": "m" * 40, "branch": "queue-mmm-1", "candidate": landing,
         "members": [{"round": ROUND, "stage": "B1", "tip": "t" * 40}]},
        {"event": queue_file.RUN, "batch": "mmm-1", "kind": batching.READ,
         "reading": ci.RED, "runs": ["8"], "workflows": [flow]},
        {"event": queue_file.RUN, "batch": "mmm-1", "kind": batching.READ,
         "reading": ci.GREEN, "runs": ["9"], "workflows": [flow]},
        {"event": queue_file.RUN, "batch": "mmm-1", "kind": batching.READ,
         "reading": ci.PENDING, "runs": ["10"], "workflows": [flow]},
        {"event": queue_file.LANDED, "round": ROUND, "stage": "B1", "tip": "t" * 40,
         "batch": "mmm-1", "landing": landing},
    ]
    assert (f"last landing: {ROUND} B1 at {landing[:12]}, on its candidate's run 9"
            + said) in queue_view.lines(queue_file.fold("proj-a", events),
                                        lander_runs=False)
    # a landing past the target's own failures names its newest read
    events[2]["reading"] = ci.RED
    assert (f"last landing: {ROUND} B1 at {landing[:12]}, on its candidate's run 10"
            + said) in queue_view.lines(queue_file.fold("proj-a", events),
                                        lander_runs=False)


# -- a run the lander cancelled, run again by hand ---------------------------------------

def with_attempts(runs, monkeypatch, attempt: int | None) -> dict:
    """The rows `runs` prints carry `attempt`, the holder's number, as gh's `attempt`
    field; none while it is None, as a status command of the project's own prints."""
    held = {"attempt": attempt}
    read_runs = runs.read_runs

    def attempted(found, **kwargs):
        reading, rows = read_runs(found, **kwargs)
        if held["attempt"] is None:
            return reading, rows
        return reading, tuple({**row, "attempt": held["attempt"]} for row in rows)

    monkeypatch.setattr(ci, "read_runs", attempted)
    return held


def cancels_of(batch: str) -> list[dict]:
    return [one for one in queue().events
            if one.get("event") == queue_file.CANCEL and one.get("batch") == batch]


def past_the_bound(batch: str) -> float:
    """A time past the bound of the last cancel asked for for `batch`."""
    asked = cancels_of(batch)[-1]
    return float(asked["asked_s"]) + float(asked["bound_s"]) + 1.0


def a_cancelled_batch(ready, fake, lander_pass, monkeypatch, attempt: int | None):
    """A red candidate with a job still going and the run attempt visible to CI."""
    ready()
    lander_pass()
    batch = queue().running().id
    runs = read_through_queue_ci(fake, monkeypatch)
    held = with_attempts(runs, monkeypatch, attempt)
    runs.red_going()
    lander_pass(0.0)
    assert fake.cancels == [("101",)]
    return batch, runs, held


def all_green(runs) -> None:
    runs.status, runs.conclusion = "completed", "success"
    runs.jobs = [{"name": name, "status": "completed", "conclusion": "success"}
                 for name in ("linux", "web")]


def test_a_missing_full_workflow_does_not_push_over_one_that_is_still_running(
        repo, fake, with_ref):
    head = repo.rev("main")
    fake.full_word = ci.ABSENT
    fake.going = lambda: True
    work = batching._Pass(
        "proj-a", settings=settings.load(), candidate_ci=fake, env=None, comms=None,
        say=lambda _line: None, clock=lambda: 1.0, lock_wait_s=0)

    assert work.head_state(head, push=True) == (None, True)
    assert main_pushes(fake) == []
    assert queue().head_runs[-1]["reading"] == ci.PENDING


def test_a_cancelled_run_rerun_by_hand_is_not_cancelled_again_and_its_result_counts(
        repo, ready, fake, lander_pass, with_ref, monkeypatch):
    batch, runs, held = a_cancelled_batch(ready, fake, lander_pass, monkeypatch, 1)
    assert cancels_of(batch)[-1]["attempts"] == {"101": 1}
    held["attempt"] = 2
    runs.restart()

    lander_pass(past_the_bound(batch))

    assert fake.cancels == [("101",)]
    read = queue().batch(batch).run
    assert (read["reading"], read.get("cancelling")) == (ci.PENDING, None)
    all_green(runs)
    lander_pass(past_the_bound(batch) + 1.0)
    assert queue().batch(batch).why == batching.LANDED_WHY
    assert fake.cancels == [("101",)] and fake.reruns == []


def test_a_cancelled_run_still_going_at_its_attempt_is_asked_again_past_the_bound(
        repo, ready, fake, lander_pass, with_ref, monkeypatch):
    batch, _runs, _held = a_cancelled_batch(ready, fake, lander_pass, monkeypatch, 1)

    lander_pass(past_the_bound(batch))

    assert fake.cancels == [("101",), ("101",)]
    assert [one["attempts"] for one in cancels_of(batch)] == [{"101": 1}, {"101": 1}]


@pytest.mark.parametrize("cancelled, rerun", [(None, None), (None, 2), (1, None)],
                         ids=["no-attempt", "none-recorded", "none-read"])
def test_with_no_attempt_on_either_side_a_rerun_is_asked_again_as_any(
        repo, ready, fake, lander_pass, with_ref, monkeypatch, cancelled, rerun):
    batch, runs, held = a_cancelled_batch(ready, fake, lander_pass, monkeypatch,
                                        cancelled)
    assert ("attempts" in cancels_of(batch)[-1]) is (cancelled is not None)
    held["attempt"] = rerun
    runs.red_going()

    lander_pass(past_the_bound(batch))

    assert fake.cancels == [("101",), ("101",)]


def test_the_landers_own_rerun_of_a_cancelled_run_is_cancelled_once_in_its_turn(
        repo, ready, fake, lander_pass, with_ref, monkeypatch):
    batch, runs, held = a_cancelled_batch(ready, fake, lander_pass, monkeypatch, 1)
    runs.finish()
    lander_pass(1.0)
    assert cancels_of(batch)[-1]["state"] == "done"
    lander_pass(2.0)
    assert fake.reruns == [(("101",), True)]

    held["attempt"] = 2
    runs.red_going()
    lander_pass(3.0)
    assert fake.cancels == [("101",), ("101",)]
    assert cancels_of(batch)[-1]["attempts"] == {"101": 2}
    lander_pass(4.0)
    assert fake.cancels == [("101",), ("101",)]


# -- red spells --------------------------------------------------------------------------

def test_a_red_run_is_rerun_once_and_green_after_the_rerun_is_green(
        repo, ready, fake, lander_pass, with_ref):
    ready()
    lander_pass()
    fake.main_of = lambda: repo.rev("main")
    fake.landed_word = ci.RED
    lander_pass()
    head = repo.rev("main")
    assert queue().member(ROUND, "B1").state == queue_file.LANDED
    assert fake.reruns == [(("202",), True)]
    assert queue().main_at(head) is None and main_pushes(fake) == []
    fake.landed_word = ci.PENDING
    lander_pass(60.0)
    fake.landed_word = ci.GREEN
    lander_pass(120.0)
    assert queue().main_at(head)["event"] == queue_file.GREEN
    assert queue_view.spell_line(queue()) is None


def untried_head(repo, fake) -> tuple[batching._Pass, str]:
    """A lander that reads the target's full run at its head: its first attempt had
    `linux` failed and `macos` cancelled, its one rerun was read going, and it reads
    red again with `linux` green and `macos` failed. The lander and the head."""
    head = repo.rev("main")
    fake.full_word = ci.RED
    fake.failed = [ONE_FAILS]
    fake.jobs = [attempt("linux", "failure", 1, run="303"),
                 attempt("macos", "cancelled", 2, run="303")]
    lander = batching._Pass(
        "proj-a", settings=settings.load(), candidate_ci=fake, env=None, comms=None,
        say=lambda _line: None, clock=lambda: 1.0, lock_wait_s=0)
    assert lander.head_state(head) == (None, True)
    assert fake.reruns == [(("303",), True)]
    fake.full_word = ci.PENDING
    fake.jobs = [attempt("linux", "", 3, run="303"), attempt("macos", "", 4, run="303")]
    assert lander.head_state(head) == (None, True)
    fake.full_word = ci.RED
    fake.jobs = [attempt("linux", "success", 3, run="303"),
                 attempt("macos", "failure", 4, run="303")]
    return lander, head


def head_reds(head: str) -> list[dict]:
    return [one for one in queue().mains
            if one["event"] == queue_file.RED and one.get("head") == head]


def test_the_targets_untried_job_is_rerun_alone_and_its_green_read_stands(repo, fake):
    lander, head = untried_head(repo, fake)
    assert lander.head_state(head) == (None, True)
    assert fake.job_reruns == [("303", "4")] and fake.reruns == [(("303",), True)]
    untried = [one for one in queue().head_runs
               if one.get("why") == batching.UNTRIED_WHY]
    assert [(one["state"], one["head"], one["name"]) for one in untried] == [
        ("asked", head, "macos")]
    assert lander.head_state(head) == (None, True)
    assert fake.job_reruns == [("303", "4")] and queue().main_at(head) is None

    fake.full_word = ci.GREEN
    fake.jobs[1] = attempt("macos", "success", 5, run="303")
    known, going = lander.head_state(head)
    assert going is False and known["event"] == queue_file.GREEN
    assert head_reds(head) == [] and fake.job_reruns == [("303", "4")]


def test_the_targets_untried_job_red_again_is_read_red_once(repo, fake):
    lander, head = untried_head(repo, fake)
    assert lander.head_state(head) == (None, True)
    fake.jobs[1] = attempt("macos", "failure", 5, run="303")
    known, going = lander.head_state(head)
    assert going is False and known["event"] == queue_file.RED
    assert lander.head_state(head) == (known, False)
    assert len(head_reds(head)) == 1
    assert fake.job_reruns == [("303", "4")] and fake.reruns == [(("303",), True)]


def test_a_red_run_starts_a_spell_its_earliest_landings_lead_owns(
        repo, ready, fake, lander_pass, with_ref, comms, capsys):
    ready()
    leads.mark(ROUND, "lead-a", by="planner")
    fake.main_of = lambda: repo.rev("main")
    fake.landed_word, fake.failed = ci.RED, [ONE_FAILS]
    landed(lander_pass)
    head = repo.rev("main")
    lander_pass(batching.ABSENT_S)
    red = queue().main_at(head)
    assert (red["event"], red["owner"], red["owning"], red["since"], red["starts"]) == (
        queue_file.RED, "lead-a", [ROUND, "B1"], head, True)
    assert [one["round"] for one in red["covers"]] == [ROUND]
    assert "lead-a likely owns the fix" in comms.to("lead-a")[-1]
    assert f"The run covers: {ROUND} B1 at {head[:12]} (lead lead-a)." in comms.to(
        "lead-a")[-1]
    assert ("Commission the fix with --kind red-main (critical), or give it to a build "
            "that is open: moxi rounds mark ROUND B<n> --kind red-main --reason TEXT."
            in comms.to("lead-a")[-1])
    assert comms.to("dir-a") == []
    assert queue_view.spell_line(queue()) == (
        f"main red since {read_at(head)}: lead-a owns the fix")

    # a build that adds no new failure lands past it, and the owner is told
    ready(OTHER, branch="other", file="other.txt")
    assert main(["next", OTHER]) == 0
    assert f"main red since {read_at(head)}: lead-a owns the fix" in capsys.readouterr().out
    fake.word, fake.failed = ci.RED, [ONE_FAILS]
    fake.landed_word = None
    fake.words[head] = ci.RED
    for now in (2 * batching.ABSENT_S, 2 * batching.ABSENT_S, 3 * batching.ABSENT_S):
        lander_pass(now)
    assert queue().member(OTHER, "B1").state == queue_file.LANDED
    assert any("past failures main has too" in text for text in comms.to("lead-a"))

    # a green run ends the spell, and the owner is told
    after = hand_commit(repo, "fix.txt")
    fake.words[after] = ci.GREEN
    lander_pass(4 * batching.ABSENT_S)
    assert queue().mains[-1]["event"] == queue_file.GREEN
    assert "is over" in comms.to("lead-a")[-1]
    assert queue_view.spell_line(queue()) is None


def test_a_landing_with_no_lead_passes_ownership_to_the_next_with_one(
        repo, ready, fake, lander_pass, with_ref, comms):
    ready()
    ready(OTHER, branch="other", file="other.txt")
    leads.mark(OTHER, "lead-b", by="planner")
    fake.main_of = lambda: repo.rev("main")
    fake.landed_word, fake.failed = ci.RED, [ONE_FAILS]
    lander_pass()
    lander_pass()
    lander_pass(batching.ABSENT_S)
    red = queue().mains[-1]
    assert [one["round"] for one in red["covers"]] == [ROUND, OTHER]
    # the likely owner hears every landing the run covers, with its lead
    landings = [str(one["landing"])[:12] for one in red["covers"]]
    assert (f"The run covers: {ROUND} B1 at {landings[0]} (lead none); {OTHER} B1 at "
            f"{landings[1]} (lead lead-b).") in comms.to("lead-b")[-1]
    assert (red["owner"], red["owning"]) == ("lead-b", [OTHER, "B1"])


def test_the_spell_line_names_the_commit_last_read_and_the_landings_after_it():
    since, read, landing = "s" * 40, "r" * 40, "l" * 40

    def landed(name: str) -> dict:
        return {"event": queue_file.LANDED, "round": name, "stage": "B1",
                "tip": "t" * 40, "landing": landing}

    events = [landed(ROUND),
              {"event": queue_file.RED, "head": read, "since": since, "owner": "lead-a",
               "failures": [ONE_FAILS]},
              landed(OTHER)]
    assert queue_view.spell_line(queue_file.fold("proj-a", events)) == (
        f"main red since {since[:12]} (last read at {read[:12]}, 1 landing after it "
        "unread): lead-a owns the fix")
    events.append(landed("proj-a/c-round"))
    assert "2 landings after it unread" in queue_view.spell_line(
        queue_file.fold("proj-a", events))


def test_an_owner_with_no_running_session_is_still_told_and_the_director_gets_the_notice(
        repo, ready, fake, lander_pass, with_ref, comms):
    ready()
    leads.mark(ROUND, "lead-a", by="planner")
    comms.states.update({"lead-a": "standing", "dir-a": "free"})
    comms.delivery.update({"lead-a": "unbound", "dir-a": "unbound"})
    fake.main_of = lambda: repo.rev("main")
    fake.landed_word, fake.failed = ci.RED, [ONE_FAILS]
    landed(lander_pass)
    head = repo.rev("main")
    lander_pass(batching.ABSENT_S)
    assert "lead-a likely owns the fix" in comms.to("lead-a")[-1]
    notice = comms.to("dir-a")[-1]
    assert "lead-a owns the fix" not in notice.replace("lead-a likely owns", "")
    for words in ("main is red at", f"{ROUND} B1 at",
                  "lead-a likely owns the fix, and comms reads no running session",
                  "moxi launcher resume SESSION_ID --brief-file FILE",
                  "Commission the fix with --kind red-main (critical)"):
        assert words in notice, words
    record = told("director")[-1]
    assert (record["owner_state"], record["director_state"], record["delivery"]) == (
        "standing", "free", "unbound")
    assert queue_view.spell_line(queue()) == (
        f"main red since {read_at(head)}; lead-a and dir-a have no running session; the "
        "notice waits")


#: What a director's notice of main green again never says: the red spell's advice.
RED_ADVICE = ("likely owns the fix", "Bring lead-a back", "moxi launcher resume",
              "--kind red-main", "give it to a lead", "keeps landing")


def red_then_green(repo, fake, lander_pass) -> str:
    """A red spell owned by lead-a, then a hand commit that reads green; its head."""
    leads.mark(ROUND, "lead-a", by="planner")
    fake.main_of = lambda: repo.rev("main")
    fake.landed_word, fake.failed = ci.RED, [ONE_FAILS]
    landed(lander_pass)
    lander_pass(batching.ABSENT_S)
    assert queue().mains[-1]["event"] == queue_file.RED
    after = hand_commit(repo, "fix.txt")
    fake.words[after] = ci.GREEN
    return after


def assert_green_notice(notice: str, after: str) -> None:
    assert f"main is green again at {after[:12]}" in notice and "is over" in notice
    assert "Nothing is owed" in notice
    for words in RED_ADVICE:
        assert words not in notice, words


def test_a_director_told_main_is_green_again_is_owed_nothing(
        repo, ready, fake, lander_pass, with_ref, comms):
    ready()
    comms.states.update({"lead-a": "standing", "dir-a": "free"})
    after = red_then_green(repo, fake, lander_pass)

    lander_pass(2 * batching.ABSENT_S)

    assert queue().mains[-1]["event"] == queue_file.GREEN
    assert "is over" in comms.to("lead-a")[-1]
    [record] = [one for one in told("director") if str(one["key"]).startswith("green:")]
    assert_green_notice(comms.to("dir-a")[-1], after)
    assert_green_notice(str(record.get("summary") or record["text"]), after)


def test_a_retry_of_main_green_again_tells_the_director_nothing_is_owed(
        repo, ready, fake, lander_pass, with_ref, comms):
    ready()
    after = red_then_green(repo, fake, lander_pass)
    comms.outcome["lead-a"] = "offline"
    lander_pass(2 * batching.ABSENT_S)
    assert not [one for one in told("director") if str(one["key"]).startswith("green:")]

    comms.states["lead-a"] = "standing"
    comms.outcome.clear()
    notice_timer._lander_retries(comms=comms)

    [record] = [one for one in told("director") if str(one["key"]).startswith("green:")]
    assert_green_notice(str(record["text"]), after)


def test_a_shared_teller_retry_keeps_the_resolved_recipient_set(
        repo, ready, fake, lander_pass, with_ref, comms):
    ready()
    leads.mark(ROUND, "lead-a", by="planner")
    comms.states.update({"lead-a": "offline", "dir-a": "offline"})
    comms.outcome.update({"lead-a": "offline", "dir-a": "offline"})
    fake.main_of = lambda: repo.rev("main")
    fake.landed_word, fake.failed = ci.RED, [ONE_FAILS]
    landed(lander_pass)
    head = repo.rev("main")
    lander_pass(batching.ABSENT_S)
    assert told("director")[-1]["delivery"] == "offline"
    assert "could not be reached" in told("director")[-1]["text"]

    comms.states.update({"lead-a": "standing", "dir-a": "free"})
    comms.outcome.clear()
    comms.delivery.update({"lead-a": "unbound", "dir-a": "unbound"})
    lander_pass(batching.ABSENT_S + 60)
    lander_pass(batching.ABSENT_S + 120)
    delivered = [one for one in told("director") if one["delivery"] == "unbound"]
    assert len(delivered) == 1
    assert (delivered[0]["owner_state"], delivered[0]["director_state"]) == (
        "standing", "free")
    assert told("red")[-1]["owner_state"] == "standing"
    assert queue_view.spell_line(queue()) == (
        f"main red since {read_at(head)}; lead-a and dir-a have no running session; the "
        "notice waits")


def test_a_directors_pending_copy_ends_when_the_spell_owner_returns(
        repo, ready, fake, lander_pass, with_ref, comms):
    ready()
    leads.mark(ROUND, "lead-a", by="planner")
    comms.states["lead-a"] = "offline"
    comms.outcome.update({"lead-a": "offline", "dir-a": "offline"})
    fake.main_of = lambda: repo.rev("main")
    fake.landed_word, fake.failed = ci.RED, [ONE_FAILS]
    landed(lander_pass)
    lander_pass(batching.ABSENT_S)
    comms.states["lead-a"] = "held"
    comms.outcome.clear()
    lander_pass(batching.ABSENT_S + 60)
    assert told("director")[-1]["delivery"] == telling.UNSENT
    assert told("director")[-1]["why"] == "lead-a has a running session now"
    assert told("red")[-1]["delivery"] == "live"
    assert not telling.trying(queue())


def test_a_retry_adds_the_director_when_the_spell_owner_loses_its_session(
        repo, ready, fake, lander_pass, with_ref, comms):
    ready()
    leads.mark(ROUND, "lead-a", by="planner")
    comms.outcome["lead-a"] = "offline"
    fake.main_of = lambda: repo.rev("main")
    fake.landed_word, fake.failed = ci.RED, [ONE_FAILS]
    landed(lander_pass)
    lander_pass(batching.ABSENT_S)
    assert told("director") == []
    comms.states["lead-a"] = "standing"
    comms.outcome.clear()
    lander_pass(batching.ABSENT_S + 60)
    assert len(told("director")) == 1
    assert told("director")[-1]["owner_state"] == "standing"
    assert told("red")[-1]["delivery"] == "live"


def test_a_timer_retry_ends_a_directors_pending_copy_when_the_owner_returns(
        repo, ready, fake, lander_pass, with_ref, comms):
    ready()
    leads.mark(ROUND, "lead-a", by="planner")
    comms.states["lead-a"] = "offline"
    comms.outcome.update({"lead-a": "offline", "dir-a": "offline"})
    fake.main_of = lambda: repo.rev("main")
    fake.landed_word, fake.failed = ci.RED, [ONE_FAILS]
    landed(lander_pass)
    lander_pass(batching.ABSENT_S)
    comms.states["lead-a"] = "held"
    comms.outcome.clear()
    notice_timer._lander_retries(comms=comms)
    assert told("director")[-1]["delivery"] == telling.UNSENT
    assert told("director")[-1]["why"] == "lead-a has a running session now"
    lander_pass(batching.ABSENT_S + 60)
    assert told("director")[-1]["delivery"] == telling.UNSENT
    assert told("red")[-1]["delivery"] == "live"
    assert not telling.trying(queue())


def test_a_timer_retry_adds_the_director_when_the_spell_owner_loses_its_session(
        repo, ready, fake, lander_pass, with_ref, comms):
    ready()
    leads.mark(ROUND, "lead-a", by="planner")
    comms.outcome["lead-a"] = "offline"
    fake.main_of = lambda: repo.rev("main")
    fake.landed_word, fake.failed = ci.RED, [ONE_FAILS]
    landed(lander_pass)
    lander_pass(batching.ABSENT_S)
    assert told("director") == []
    comms.states["lead-a"] = "standing"
    comms.outcome.clear()
    notice_timer._lander_retries(comms=comms)
    assert len(told("director")) == 1
    assert told("director")[-1]["owner_state"] == "standing"
    lander_pass(batching.ABSENT_S + 60)
    assert len(told("director")) == 1
    assert told("red")[-1]["delivery"] == "live"


def test_an_identity_read_that_raises_reads_as_no_session(
        repo, ready, fake, lander_pass, with_ref, comms):
    ready()
    leads.mark(ROUND, "lead-a", by="planner")
    comms.states["lead-a"] = "raises"
    fake.main_of = lambda: repo.rev("main")
    fake.landed_word, fake.failed = ci.RED, [ONE_FAILS]
    landed(lander_pass)
    lander_pass(batching.ABSENT_S)
    assert told("director")[-1]["owner_state"] == "error"
    assert comms.to("dir-a")


def test_a_red_run_covering_no_landing_goes_to_the_director(
        repo, ready, fake, lander_pass, with_ref, comms):
    ready()
    leads.mark(ROUND, "lead-a", by="planner")
    landed(lander_pass)
    head = hand_commit(repo, "broken.txt")
    fake.words[head], fake.failed_at[head] = ci.RED, [TWO_FAILS]
    lander_pass(0.0)
    lander_pass(batching.ABSENT_S)
    red = queue().main_at(head)
    assert (red["covers"], red["owner"]) == ([], None)
    assert "covers no landing" in comms.to("dir-a")[-1]
    assert not any("red" in text for text in comms.to("lead-a"))
    assert "no landing with a lead owns it" in queue_view.spell_line(queue())


THIRD = "proj-a/c-round"


def a_spell_open(repo, ready, fake, lander_pass) -> tuple[dict[str, str], str]:
    """A landing of `ROUND`, led by `lead-a`, whose head's full run (there with no
    push) reads red with `ONE_FAILS`, so a spell is open from that head. The full run
    of every commit reads as the returned map says, absent where it is silent."""
    full: dict[str, str] = {}
    fake.read_full = lambda place, commit: queue_ci.Read(full.get(commit, ci.ABSENT),
                                                         ("303",))
    ready()
    leads.mark(ROUND, "lead-a", by="planner")
    fake.failed = [ONE_FAILS]
    landed(lander_pass)
    head = repo.rev("main")
    full[head] = ci.RED
    lander_pass(1.0)
    lander_pass(1.0 + batching.ABSENT_S)
    assert queue().main_at(head)["starts"] and main_pushes(fake) == []
    return full, head


def land(repo, ready, lander_pass, name: str, now: float) -> str:
    """Join `name` and land it at `now`; the target's head after."""
    slug = name.split("/")[1]
    ready(name, branch=slug, file=f"{slug}.txt")
    lander_pass(now)
    lander_pass(now)
    assert queue().member(name, "B1").state == queue_file.LANDED
    return repo.rev("main")


def test_while_a_spell_is_open_a_landing_pushes_its_head_once_and_green_ends_it(
        repo, ready, fake, lander_pass, with_ref, comms):
    full, first = a_spell_open(repo, ready, fake, lander_pass)
    later = 2 * batching.ABSENT_S
    fix = land(repo, ready, lander_pass, OTHER, later)
    assert main_pushes(fake) == [fix]
    assert not lander.settled("proj-a", queue())
    lander_pass(later + 60)
    assert main_pushes(fake) == [fix]
    full[fix] = ci.GREEN
    lander_pass(later + 120)
    green = queue().main_at(fix)
    assert green["event"] == queue_file.GREEN
    assert [one["round"] for one in green["covers"]] == [OTHER]
    assert "is over" in comms.to("lead-a")[-1] and first[:12] in comms.to("lead-a")[-1]
    assert queue_view.spell_line(queue()) is None and lander.settled("proj-a", queue())
    # main green again: a landing pushes nothing
    after = land(repo, ready, lander_pass, THIRD, later + 180)
    lander_pass(later + 240)
    assert main_pushes(fake) == [fix] and queue().main_at(after) is None
    assert lander.settled("proj-a", queue())


def test_several_landings_during_a_run_push_only_the_newest_head_after_it(
        repo, ready, fake, lander_pass, with_ref):
    full, _first = a_spell_open(repo, ready, fake, lander_pass)
    later = 2 * batching.ABSENT_S
    second = land(repo, ready, lander_pass, OTHER, later)
    full[second] = ci.PENDING
    third = land(repo, ready, lander_pass, THIRD, later + 60)
    lander_pass(later + 120)
    assert main_pushes(fake) == [second]
    full[second] = ci.RED
    lander_pass(later + 180)
    # red, awaiting its rerun: still going
    assert main_pushes(fake) == [second]
    lander_pass(later + 180 + batching.ABSENT_S)
    assert queue().main_at(second)["event"] == queue_file.RED
    assert main_pushes(fake) == [second, third]
    full[third] = ci.GREEN
    lander_pass(later + 240 + batching.ABSENT_S)
    assert [one["round"] for one in queue().main_at(third)["covers"]] == [THIRD]


def test_a_landings_run_red_again_carries_the_spell_and_tells_the_owner_only_of_a_change(
        repo, ready, fake, lander_pass, with_ref, comms):
    full, first = a_spell_open(repo, ready, fake, lander_pass)
    told_before = len(told("red"))
    later = 2 * batching.ABSENT_S
    same = land(repo, ready, lander_pass, OTHER, later)
    full[same] = ci.RED
    lander_pass(later + 60)
    lander_pass(later + 60 + batching.ABSENT_S)
    red = queue().main_at(same)
    assert (red["event"], red["since"], red["owner"]) == (queue_file.RED, first, "lead-a")
    assert "starts" not in red and len(told("red")) == told_before
    later += 2 * batching.ABSENT_S
    other = land(repo, ready, lander_pass, THIRD, later)
    assert main_pushes(fake) == [same, other]
    full[other], fake.failed_at[other] = ci.RED, [TWO_FAILS]
    lander_pass(later + 60)
    lander_pass(later + 60 + batching.ABSENT_S)
    assert queue().main_at(other)["owner"] == "lead-a"
    assert "differ from the run before" in comms.to("lead-a")[-1]


def test_a_red_run_after_red_tells_the_owner_only_when_its_failures_differ(
        repo, ready, fake, lander_pass, with_ref, comms):
    ready()
    leads.mark(ROUND, "lead-a", by="planner")
    fake.main_of = lambda: repo.rev("main")
    fake.landed_word, fake.failed = ci.RED, [ONE_FAILS]
    landed(lander_pass)
    lander_pass(batching.ABSENT_S)
    told_before = len(comms.to("lead-a"))
    fake.landed_word = None
    same = hand_commit(repo, "same.txt")
    fake.words[same], fake.failed_at[same] = ci.RED, [ONE_FAILS]
    lander_pass(2 * batching.ABSENT_S)
    lander_pass(3 * batching.ABSENT_S)
    assert queue().main_at(same)["owner"] == "lead-a"
    assert len(comms.to("lead-a")) == told_before
    other = hand_commit(repo, "other.txt")
    fake.words[other], fake.failed_at[other] = ci.RED, [TWO_FAILS]
    lander_pass(4 * batching.ABSENT_S)
    lander_pass(5 * batching.ABSENT_S)
    assert "differ from the run before" in comms.to("lead-a")[-1]


@pytest.mark.parametrize("beside", [False, True], ids=["alone", "beside"])
def test_a_hunts_red_path_keeps_its_passes_while_a_red_beside_batch_waits_on_its_comparison(
        repo, ready, fake, lander_pass, beside):
    parent, _names, (first, second), _said = halve_four(repo, ready, fake, lander_pass,
                                                        [IN_SCOPED])
    fake.words[str(first.candidate)] = ci.GREEN
    fake.full_word = ci.PENDING
    lander_pass(2 * STEP_S)
    if beside:
        join_round(ready, 5)
    lander_pass(3 * STEP_S)
    if beside:
        (beside_id,) = beside_ids()
        fake.words[str(queue().batch(beside_id).candidate)] = ci.RED
    fake.words[str(second.candidate)] = ci.RED
    seen: dict[str, int] = {}
    for turn in range(1, 9):
        lander_pass((3 + turn) * STEP_S)
        if queue().batch(second.id).ended:
            seen.setdefault("halved", turn)
        for one in running_in(parent):
            fake.words.setdefault(str(one.candidate), ci.GREEN)
        if any(one.why == batching.LANDED_WHY and one.source
               and one.source[0] == second.id for one in queue().batches):
            seen.setdefault("landed", turn)
    assert queue().batch(second.id).why == batching.HALVED_WHY
    assert seen == {"halved": 2, "landed": 3}
    if beside:
        assert not queue().batch(beside_id).ended
        assert queue().waiting_on["batch"] == beside_id
        assert any(one.get("kind") == batching.RERUN
                   for one in queue().batch(beside_id).runs)
