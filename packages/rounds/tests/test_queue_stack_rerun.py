"""A stack on a batch whose one rerun goes on its red jobs, and on a survivors group:
when the next batch stands on it, what keeps one off (the rerun not started, a job
open that had no verdict, a rerun read red, a red local run, another source group, the
cap), how both land, how the batch on top ends with the batch below, and a lander
restarted between the two."""

from __future__ import annotations

import pytest
from test_queue_batch import (  # noqa: F401 -- fixtures
    IN_SCOPED, OTHER, ROUND, Killed, configure, depart, fake, lander_pass, queue, ready,
    repo)
from test_queue_stack import _built, _ended, _join, _run, configure_cap, pass_obj

from moxi_rounds import batching, ci, queue_file

THIRD = "proj-a/c-round"
FOURTH = "proj-a/d-round"
FIFTH = "proj-a/e-round"


def job(job_id: str, name: str, status: str, conclusion: str) -> dict:
    return {"run": "101", "job": job_id, "name": name, "status": status,
            "conclusion": conclusion, "started_at": job_id}


#: The jobs of run 101 before its rerun: `linux` failed, `web` passed, `deploy`, which
#: needs `linux`, was skipped.
BEFORE = [job("1", "linux", "completed", "failure"), job("2", "web", "completed", "success"),
          job("3", "deploy", "completed", "skipped")]
#: The rerun's new attempt with only the job that failed open.
RED_OPEN = [job("4", "linux", "in_progress", ""), job("2", "web", "completed", "success"),
            job("3", "deploy", "completed", "skipped")]


def restart() -> None:
    """Forget what a lander process holds, as a new lander starts with."""
    batching._CARRYING.clear()
    batching._KNOWN_TAGS.clear()
    batching._LOCAL_CHECKS.clear()
    batching._IN_LINE.clear()


def stack_asked(fake, events: list[dict]) -> list[tuple[str | None, list[str]]]:
    """The batches `stack` asks `build` for on the queue `events` fold to: each one's
    `on` and its members' rounds."""
    lander = pass_obj(fake)
    asked: list[tuple[str | None, list[str]]] = []

    def build(_queue, members, **fields):
        asked.append((fields.get("on"), [one.name for one in members]))

    lander.build = build
    queue = queue_file.fold("proj-a", events)
    lander.stack(queue, queue.running_batches())
    return asked


def rerun_events(n: int = 1, *, before=BEFORE, after=(ci.PENDING,), **rerun) -> list[dict]:
    """Batch `n` built, pushed and read red, its one rerun asked, then read `after`."""
    fields = {"why": batching.RED_WHY, "runs": ["101"], "before_jobs": before,
              "code": 0, "local": False, **rerun}
    return [_built(n, target="main"), _run(n, batching.PUSHED),
            _run(n, batching.READ, reading=ci.RED, runs=["101"]),
            _run(n, batching.RERUN, **fields),
            *(_run(n, batching.READ, reading=one, runs=["101"]) for one in after)]


def test_a_rerun_going_on_its_red_jobs_alone_takes_a_stack(repo, fake, configure):
    configure_cap(configure, 2)
    fake.jobs = RED_OPEN
    assert stack_asked(fake, [*rerun_events(), _join("p/waits", urgent=False)]) == [
        ("b-1", ["p/waits"])]


def test_a_rerun_going_on_a_job_cancelled_before_takes_a_stack(repo, fake, configure):
    configure_cap(configure, 2)
    before = [job("1", "linux", "completed", "cancelled"),
              job("2", "web", "completed", "success")]
    fake.jobs = [job("4", "linux", "queued", ""), job("2", "web", "completed", "success")]
    assert stack_asked(fake, [*rerun_events(before=before),
                              _join("p/waits", urgent=False)]) == [("b-1", ["p/waits"])]


@pytest.mark.parametrize(("events", "jobs"), [
    (rerun_events(after=()), RED_OPEN),
    (rerun_events(), BEFORE),
    (rerun_events(), [job("4", "linux", "in_progress", ""),
                      job("5", "deploy", "queued", ""),
                      job("2", "web", "completed", "success")]),
    (rerun_events(), [job("4", "linux", "in_progress", ""),
                      job("5", "web", "in_progress", ""),
                      job("3", "deploy", "completed", "skipped")]),
    (rerun_events(), [*RED_OPEN, job("6", "new", "queued", "")]),
    (rerun_events(after=(ci.PENDING, ci.RED)), RED_OPEN),
    (rerun_events(after=(ci.PENDING, ci.ABSENT)), RED_OPEN),
    (rerun_events(before=[]), RED_OPEN),
    (rerun_events(code=1), RED_OPEN),
    (rerun_events(runs=[]), RED_OPEN),
    (rerun_events(local=True), RED_OPEN),
    ([*rerun_events(), _run(1, batching.LOCAL, exit_code=1)], RED_OPEN),
    ([_built(1, target="main"), _run(1, batching.PUSHED),
      _run(1, batching.READ, reading=ci.RED, runs=["101"]),
      _run(1, batching.READ, reading=ci.PENDING, runs=["101"])], RED_OPEN),
], ids=["rerun not started", "new attempt not shown", "skipped before",
        "green before", "not listed before", "rerun read red", "rerun read absent",
        "no jobs before", "rerun refused", "nothing rerun", "local red rerun",
        "red local run", "no rerun"])
def test_no_stack_stands_on_a_red_batch_until_its_rerun_goes_on_red_jobs_alone(
        repo, fake, configure, events, jobs):
    configure_cap(configure, 2)
    fake.jobs = jobs
    assert stack_asked(fake, [*events, _join("p/waits", urgent=False)]) == []


def test_a_failed_read_of_the_rerun_s_jobs_takes_no_stack(repo, fake, configure):
    configure_cap(configure, 2)

    def fails(_place, _commit, _runs):
        raise ci.ReadFailed(["gh", "run", "view"], "exited 1")

    fake.latest_jobs = fails
    assert stack_asked(fake, [*rerun_events(), _join("p/waits", urgent=False)]) == []


def survivors_events(**fields) -> list[dict]:
    return [_built(1, target="main"), _ended(1, "a member left"),
            _built(2, source=["b-1", 0], target="main", **fields),
            _run(2, batching.PUSHED)]


def test_a_survivors_group_takes_a_stack_as_any_batch(repo, fake, configure):
    configure_cap(configure, 2)
    events = [*survivors_events(role=batching.SURVIVORS), _join("p/waits", urgent=False)]
    assert stack_asked(fake, events) == [("b-2", ["p/waits"])]


@pytest.mark.parametrize("events", [
    survivors_events(role=batching.HALF),
    survivors_events(role=batching.SUSPECT),
    survivors_events(role=batching.CONFIRMATION),
    survivors_events(role=batching.REST),
    survivors_events(),
    [_built(1, target="main"), _ended(1, batching.HALVED_WHY),
     _built(2, source=["b-1", 0], role=batching.HALF, target="main"),
     _run(2, batching.PUSHED), _ended(2, "a member left"),
     _built(3, source=["b-2", 0], role=batching.SURVIVORS, target="main"),
     _run(3, batching.PUSHED)],
    [*survivors_events(role=batching.SURVIVORS),
     _built(3, source=["b-1", 1], role=batching.HALF, target="main"),
     _run(3, batching.PUSHED)],
    [*survivors_events(role=batching.SURVIVORS), _run(2, batching.READ, reading=ci.RED)],
], ids=["half", "suspect", "confirmation", "rest", "role-less survivors",
        "survivors of a hunt", "beside a half", "red survivors"])
def test_no_stack_stands_on_any_other_source_group_or_while_one_runs(
        repo, fake, configure, events):
    configure_cap(configure, 3)
    assert stack_asked(fake, [*events, _join("p/waits", urgent=False)]) == []


@pytest.mark.parametrize("cap", [1, 2])
def test_at_the_bound_neither_a_going_rerun_nor_a_survivors_group_takes_a_stack(
        repo, fake, configure, cap):
    configure_cap(configure, cap)
    fake.jobs = RED_OPEN
    rerun = rerun_events()
    survivors = survivors_events(role=batching.SURVIVORS)
    if cap == 2:
        rerun = [_built(9, target="main"), _run(9, batching.PUSHED),
                 {**rerun[0], "on": "b-9"}, *rerun[1:]]
        survivors = [*survivors, _built(3, on="b-2", target="main"),
                     _run(3, batching.PUSHED)]
    for events in (rerun, survivors):
        assert stack_asked(fake, [*events, _join("p/waits", urgent=False)]) == []


# -- through the lander's passes ------------------------------------------------------


def red_with_rerun_going(repo, ready, fake, lander_pass, configure, *, kill: bool = False,
                         before=BEFORE, red_open=RED_OPEN):
    """Cap 2: a batch of two members read red and rerun, its rerun read going on its red
    job alone, and two members joined meanwhile; the lower batch and the one built on it.
    With `kill`, the lander dies as it builds the stack and a new one builds it."""
    configure_cap(configure, 2)
    ready()
    ready(OTHER, branch="other", file="other.txt")
    fake.word, fake.failed, fake.jobs = ci.RED, [IN_SCOPED], before
    fake.words[repo.rev("main")] = ci.GREEN
    lander_pass(0.0)
    lander_pass(1.0)
    lower = queue().running()
    assert fake.reruns == [(("101",), True)]
    ready(THIRD, branch="third", file="third.txt")
    ready(FOURTH, branch="fourth", file="fourth.txt")
    lander_pass(2.0)
    assert [one.id for one in queue().running_batches()] == [lower.id]

    fake.word, fake.jobs = ci.PENDING, red_open
    if kill:
        lander = pass_obj(fake)

        def killed(*_args, **_fields):
            raise Killed

        lander.build = killed
        with pytest.raises(Killed):
            lander.batches(queue())
        assert [one.id for one in queue().running_batches()] == [lower.id]
        restart()
        lander_pass(4.0)
    else:
        lander_pass(3.0)
    running = queue().running_batches()
    assert [one.id for one in running[:1]] == [lower.id] and len(running) == 2
    upper = running[1]
    assert upper.on == lower.id and upper.main == lower.candidate
    assert [one[0] for one in upper.members] == [THIRD, FOURTH]
    return lower, upper


@pytest.mark.parametrize("kill", [False, True], ids=["one lander", "killed at the stack"])
def test_a_batch_stacked_on_a_going_rerun_lands_after_it_when_the_rerun_is_green(
        repo, ready, fake, lander_pass, configure, kill):
    lower, upper = red_with_rerun_going(repo, ready, fake, lander_pass, configure,
                                        kill=kill)
    restart()
    fake.word = ci.GREEN

    lander_pass(5.0)

    for name in (ROUND, OTHER, THIRD, FOURTH):
        assert queue().member(name, "B1").state == queue_file.LANDED
    assert queue().batch(lower.id).why == batching.LANDED_WHY
    assert queue().batch(upper.id).why == batching.LANDED_WHY
    assert repo.rev("main") == upper.candidate
    assert repo.git("merge-base", "--is-ancestor", str(lower.candidate),
                    str(upper.candidate)) == ""


@pytest.mark.parametrize("restarted", [False, True], ids=["one lander", "restarted"])
def test_a_batch_stacked_on_a_going_rerun_ends_with_it_when_the_rerun_is_red(
        repo, ready, fake, lander_pass, configure, restarted):
    main = repo.rev("main")
    lower, upper = red_with_rerun_going(repo, ready, fake, lander_pass, configure)
    if restarted:
        restart()
    fake.word = ci.RED
    fake.words[str(upper.candidate)] = ci.PENDING

    lander_pass(batching.ABSENT_S)

    assert queue().batch(lower.id).why == batching.HALVED_WHY
    ended = queue().batch(upper.id)
    assert ended.ended and ended.why == \
        f"the batch below, {lower.id}, ended: {batching.HALVED_WHY}"
    assert [one.key for one in queue().waiting()][:2] == [(THIRD, "B1"), (FOURTH, "B1")]
    assert not any(one.state == queue_file.LANDED for one in queue().members.values())
    assert repo.rev("main") == main
    assert all(one.source is not None for one in queue().running_batches())


def test_a_stack_stays_while_a_job_cut_at_its_limit_gets_its_extra_try(
        repo, ready, fake, lander_pass, configure):
    """GitHub's rerun of the failed jobs leaves a job cancelled at its limit as it was; the
    lander runs that job once more, and the batch below isn't over until it ends."""
    linux, cut = job("1", "linux", "completed", "failure"), job(
        "2", "macos", "completed", "cancelled")
    lower, upper = red_with_rerun_going(
        repo, ready, fake, lander_pass, configure, before=[linux, cut],
        red_open=[job("4", "linux", "in_progress", ""), {**cut, "job": "5"}])

    fake.word = ci.CANCELLED
    fake.words[str(upper.candidate)] = ci.PENDING
    fake.jobs = [job("4", "linux", "completed", "success"), {**cut, "job": "5"}]
    lander_pass(5.0)
    assert fake.job_reruns == [("101", "5")]
    assert [one.id for one in queue().running_batches()] == [lower.id, upper.id]

    fake.word = ci.PENDING
    fake.jobs = [job("4", "linux", "completed", "success"),
                 job("6", "macos", "in_progress", "")]
    lander_pass(6.0)
    assert [one.id for one in queue().running_batches()] == [lower.id, upper.id]

    fake.word = fake.words[str(upper.candidate)] = ci.GREEN
    fake.jobs = [job("4", "linux", "completed", "success"),
                 job("6", "macos", "completed", "success")]
    lander_pass(7.0)
    for name in (ROUND, OTHER, THIRD, FOURTH):
        assert queue().member(name, "B1").state == queue_file.LANDED
    assert fake.job_reruns == [("101", "5")]


def survivors_running(ready, fake, lander_pass, configure, cap: int):
    """A batch of three members, pending, one of which leaves: the survivors group
    built of the other two; then two members joined."""
    configure_cap(configure, cap)
    fake.word = ci.PENDING
    ready()
    other = ready(OTHER, branch="other", file="other.txt")
    ready(THIRD, branch="third", file="third.txt")
    lander_pass(0.0)
    parent = queue().running()
    depart("leave", other)
    lander_pass(1.0)
    assert queue().batch(parent.id).why == "a member left"
    (survivors,) = queue().running_batches()
    assert survivors.role == batching.SURVIVORS
    assert [one[0] for one in survivors.members] == [ROUND, THIRD]
    ready(FOURTH, branch="fourth", file="fourth.txt")
    ready(FIFTH, branch="fifth", file="fifth.txt")
    return survivors


def test_a_batch_stacks_on_a_survivors_group_and_ends_when_the_group_does_not_land(
        repo, ready, fake, lander_pass, configure):
    main = repo.rev("main")
    survivors = survivors_running(ready, fake, lander_pass, configure, 2)
    lander_pass(2.0)
    upper = queue().running_batches()[-1]
    assert upper.on == survivors.id and upper.main == survivors.candidate
    assert [one[0] for one in upper.members] == [FOURTH, FIFTH]

    fake.failed = [IN_SCOPED]
    fake.words[main] = ci.GREEN
    fake.words[str(survivors.candidate)] = ci.RED
    lander_pass(3.0)
    lander_pass(3.0 + batching.ABSENT_S)

    assert queue().batch(survivors.id).why == batching.HALVED_WHY
    assert queue().batch(upper.id).why == \
        f"the batch below, {survivors.id}, ended: {batching.HALVED_WHY}"
    assert [one.key for one in queue().waiting()][:2] == [(FOURTH, "B1"), (FIFTH, "B1")]
    assert not any(one.state == queue_file.LANDED for one in queue().members.values())


def test_with_the_default_cap_nothing_stacks_on_a_survivors_group(
        repo, ready, fake, lander_pass, configure):
    survivors = survivors_running(ready, fake, lander_pass, configure, 1)
    lander_pass(2.0)
    assert [one.id for one in queue().running_batches()] == [survivors.id]
    assert queue().member(FOURTH, "B1").state == queue_file.QUEUED
