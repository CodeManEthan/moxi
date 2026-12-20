"""The check that follows a stage's build: what the tick queues when a build job ends.

A job whose round step (`round_step`, from `queue add --round/--stage/--step` or the
pull) is a stage's `build` step and that ends `done` owes a reading: `settle` marks it
(`queue_store.CHECK_OWED`), and the next tick reads it here, until it is decided, once. A
job without a round step is never read as a build.

The tick queues the stage's check only if no check of the stage's tip has run, is running
or is arranged by anyone else. rounds answers the first part (its read API, interface 4,
`check_due(round, stage)`): the check step ready, no run of any result at the tip, no
ticket in the check line naming the stage, no worker record on the step, and no pre-check
owed at the tip. The queue answers the last from its own jobs, read in the same
transaction as the write: no job not ended waits on the build job through `--after`,
directly or through other jobs, or carries the round step `{round, stage, step: "check"}`.

**The wait for the pre-check.** Where the only thing left is the pre-check
(`precheck-owed`), nothing is decided: the build keeps owing its reading, and rounds is
asked again no sooner than `WAIT_READ_S` after it was last asked (`READ_AT`). Once per
tip the build gets a `check-waits` event and the round's lead is told. The first answer
that is anything else is decided as below.

What it queues is one command job, `moxi rounds check ROUND B<n> --if-due`, in the
stage's worktree, with that round step, telling the round's lead with `notify_on =
"failed"`, holding its folder alone, in a chain of its own. The ended job's chain ends
and is told as it would be without this.

The decision writes one event on the ended job: `check-queued`, naming the job it added,
or `check-not-queued`, naming the first reason none was. A build that ended `done` with a
failed run already at its tip is told to the lead once per tip
(`check-failed-at-tip`). Without rounds at interface 4 nothing is queued, and the event
says so.

A check queued here (`is_tick_check`) holds no other job: the tick lets a job `--after` it
go on once it ended, whatever its end.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from . import queue, queue_store, round_step, store

#: rounds' read API interface that offers `check_due`.
ROUNDS_INTERFACE = 4
#: The event kinds a reading writes.
QUEUED = "check-queued"
NOT_QUEUED = "check-not-queued"
FAILED_AT_TIP = "check-failed-at-tip"
WAITS = "check-waits"
#: rounds' reason that leaves the reading to wait: the build's pre-check has not said
#: nothing is owed at its tip.
PRECHECK_OWED = "precheck-owed"
#: The settings key of a build job whose reading waits: when rounds was last asked.
READ_AT = "check_read_at"
#: How long after that rounds is asked again, in seconds.
WAIT_READ_S = 300
#: The round steps read here.
BUILD, CHECK = "build", "check"
#: Who adds the check job.
BY = "launcher"
#: The reasons of the queue's own: no rounds, rounds raised, no folder, and the two
#: jobs that arrange the check already.
NO_ROUNDS = "no-rounds"
ROUNDS_REFUSED = "rounds-refused"
NO_WORKTREE = "no-worktree"
JOB_AFTER = "job-after-build"
JOB_CHECKS = "job-checks-stage"


def rounds_api() -> Any | None:
    """rounds' read API at `ROUNDS_INTERFACE`, or None: rounds not installed, or loading
    without that interface."""
    from moxi import modules

    if not modules.available("rounds"):
        return None
    found = modules.load("rounds", interface=ROUNDS_INTERFACE)
    return found.api if found.ok else None


def build_step(settings: Mapping[str, Any]) -> Mapping[str, Any] | None:
    """The job's round step when it is a stage's build step, else None."""
    mark = settings.get(round_step.ROUND_STEP)
    if not isinstance(mark, Mapping) or mark.get("step") != BUILD:
        return None
    if not mark.get("round") or not mark.get("stage"):
        return None
    return mark


def follow(conn, job: queue_store.Job, api: Any, *, at: datetime) -> str | None:
    """Read and write whether the stage's check follows the ended build `job`; the
    tick's line for it, or None when another reading has already written it or rounds
    said less than `WAIT_READ_S` ago that its pre-check is owed."""
    if _read_lately(job, at):
        return None
    mark = build_step(job.settings) or {}
    round_name, stage = str(mark.get("round") or ""), str(mark.get("stage") or "")
    due = _due(api, round_name, stage)
    if due_reason(due) == PRECHECK_OWED:
        return _wait(conn, job, due, round_name, stage, at=at)

    def decide(ended: queue_store.Job, open_jobs: list[queue_store.Job]):
        return _decide(conn, ended, open_jobs, due, round_name, stage)

    try:
        written = queue_store.check_decision(conn, job.seq, decide, at=store.stamp(at))
    except queue_store.IdInUse:
        return (f"{job.job_id}: the check of {round_name} {stage} waits for its id: read "
                "again at the next tick")
    if written is None:
        return None
    _ended, added = written
    if added is not None:
        return f"{job.job_id}: queued {added.job_id}, the check of {round_name} {stage}"
    return f"{job.job_id}: no check of {round_name} {stage} queued ({due_reason(due)})"


def is_tick_check(job: queue_store.Job) -> bool:
    """Whether `job` is a check the tick queued after a build. An `--again` copy of one is
    its copier's, and is not."""
    mark = job.settings.get(round_step.ROUND_STEP)
    return (job.is_command and job.actor == BY and isinstance(mark, Mapping)
            and mark.get("step") == CHECK)


def _read_lately(job: queue_store.Job, at: datetime) -> bool:
    """Whether rounds was asked about `job`'s waiting reading within `WAIT_READ_S`."""
    read_at = job.settings.get(READ_AT)
    if not isinstance(read_at, str):
        return False
    try:
        since_s = (at - store.parse_time(read_at)).total_seconds()
    except ValueError:
        return False
    return 0 <= since_s < WAIT_READ_S


def _wait(conn, job: queue_store.Job, due: Mapping[str, Any], round_name: str, stage: str,
          *, at: datetime) -> str | None:
    """Leave the reading of `job` owed until its pre-check is done: keep when rounds was
    asked and, once per tip, an event and its notice to the round's lead."""
    now = queue_store.get(conn, job.seq)
    if now is None or now.settings.get(queue_store.CHECK_OWED) is not True:
        return None
    tip, lead = str(due.get("tip") or ""), due.get("lead")
    key = f"{WAITS}:{job.seq}:{tip}"
    text = (f"{round_name} {stage}: its build ended; the queue's check waits for a "
            f"pre-check pass at its tip {tip[:12]}: run moxi rounds precheck {round_name} "
            f"{stage} until it says nothing is owed. A chain of your own stands it aside "
            f"when its first job is --after {job.job_id}.")
    stamp = store.stamp(at)
    written = queue_store.update(
        conn, job.seq, expect=("done",), at=stamp,
        settings={**now.settings, READ_AT: stamp},
        events=[queue_store.NewEvent(WAITS, {"round": round_name, "stage": stage,
                                             "tip": due.get("tip"),
                                             "detail": due.get("detail")}, once_key=key),
                queue_store.NewEvent("notice", {"to": [lead] if lead else [],
                                                "text": text},
                                     once_key=f"notice:{key}")])
    if written is None:
        return None
    return f"{job.job_id}: the check of {round_name} {stage} waits for its pre-check"


def due_reason(due: Mapping[str, Any]) -> str:
    return str(due.get("reason") or "")


def _due(api: Any, round_name: str, stage: str) -> dict[str, Any]:
    reader = getattr(api, "check_due", None) if api is not None else None
    if reader is None:
        return {"due": False, "reason": NO_ROUNDS,
                "detail": f"rounds with its read API interface {ROUNDS_INTERFACE} is not "
                          "installed"}
    try:
        found = dict(reader(round_name, stage))
    except Exception as exc:  # noqa: BLE001 -- rounds' refusal, in its own words
        reason, _fix = round_step._refusal_words(exc)
        return {"due": False, "reason": ROUNDS_REFUSED, "detail": reason}
    if found.get("due") is True and not found.get("reason"):
        return found
    return {**found, "due": False, "reason": str(found.get("reason") or ROUNDS_REFUSED)}


def _decide(conn, ended: queue_store.Job, open_jobs: Sequence[queue_store.Job],
            due: Mapping[str, Any], round_name: str, stage: str):
    base = {"round": round_name, "stage": stage, "tip": due.get("tip")}
    if not due.get("due"):
        detail = {**base, "reason": due_reason(due), "detail": due.get("detail"),
                  "run": due.get("run")}
        notices = (_failed_at_tip(due, round_name, stage)
                   if due.get("reason") == FAILED_AT_TIP else [])
        return None, queue_store.NewEvent(NOT_QUEUED, detail), notices
    arranged = _arranged(conn, ended, open_jobs, round_name, stage)
    if arranged is not None:
        reason, words = arranged
        return None, queue_store.NewEvent(NOT_QUEUED, {**base, "reason": reason,
                                                        "detail": words}), []
    cwd = str(due.get("cwd") or "")
    if not cwd or not Path(cwd).is_dir():
        return None, queue_store.NewEvent(NOT_QUEUED, {
            **base, "reason": NO_WORKTREE,
            "detail": f"the stage's worktree, {cwd or 'none'}, is gone"}), []
    return _check_job(conn, round_name, stage, cwd, due.get("lead")), \
        queue_store.NewEvent(QUEUED, base), []


def _arranged(conn, ended: queue_store.Job, open_jobs: Sequence[queue_store.Job],
              round_name: str, stage: str) -> tuple[str, str] | None:
    """The first job not ended that arranges the check already, as a reason and its
    words: one that waits on the build job through `--after`, directly or through other
    jobs, or one carrying the stage's check step."""
    for other in open_jobs:
        through = _links_to(conn, other, ended)
        if through is not None:
            by_way = f", through {', '.join(through)}," if through else ""
            return JOB_AFTER, f"{other.job_id} waits{by_way} --after {ended.job_id}"
    for other in open_jobs:
        mark = other.settings.get(round_step.ROUND_STEP)
        if isinstance(mark, Mapping) and mark.get("round") == round_name \
                and mark.get("stage") == stage and mark.get("step") == CHECK:
            return JOB_CHECKS, f"{other.job_id} carries the check step of {stage}"
    return None


def _links_to(conn, job: queue_store.Job, ended: queue_store.Job) -> list[str] | None:
    """The ids of the jobs between `job` and `ended` on the shortest way its `after`
    bindings lead there, through jobs in any state, in order from `job`: empty when `job`
    itself is `--after` it, None when no way leads there."""
    if job.seq == ended.seq:
        return None
    seen = {job.seq}
    reached: list[tuple[queue_store.Job, list[str]]] = [(job, [])]
    for here, through in reached:
        for binding in here.settings.get("after") or ():
            seq, dep_id = binding.get("seq"), str(binding.get("id") or "")
            if seq == ended.seq or (seq is None
                                    and dep_id.lower() == ended.job_id.lower()):
                return through
            if seq is not None:
                dep = queue_store.get(conn, seq)
            else:
                # Added before the job it names, and bound at the next pick; a binding
                # that keeps an `end` names a job swept since.
                dep = None if binding.get("end") else queue_store.find(conn, dep_id)
            if dep is not None and dep.seq not in seen:
                seen.add(dep.seq)
                reached.append((dep, [*through, dep.job_id]))
    return None


def _check_job(conn, round_name: str, stage: str, cwd: str,
               lead: str | None) -> queue_store.NewJob:
    from .compose import moxi_command

    argv = [moxi_command(), "rounds", "check", round_name, stage, "--if-due"]
    stem = "-".join((round_name.rpartition("/")[2], stage, CHECK))
    job_id = queue.pulled_id(conn, stem)
    settings = {
        "command": True, "argv": argv, "harness": ["command"], "target": "headless",
        "one_per": queue.ONE_PER[1], "cwd": cwd, "caller_cwd": cwd, "after": [],
        queue.NOTIFY_ON: "failed",
        round_step.ROUND_STEP: {"round": round_name, "stage": stage, "step": CHECK,
                                "role": None},
    }
    return queue_store.NewJob(job_id=job_id, by=BY, work="command", harness="command",
                              chain=job_id, notify=lead or None, cwd=cwd,
                              settings=settings)


def _failed_at_tip(due: Mapping[str, Any], round_name: str,
                   stage: str) -> list[queue_store.NewEvent]:
    """The failed run at the tip, kept once per tip, and its notice to the lead."""
    run = due.get("run") or {}
    tip = str(due.get("tip") or "")
    key = f"{FAILED_AT_TIP}:{round_name}:{stage}:{tip}"
    code = run.get("exit")
    how = "was ended at its time limit" if code is None else f"failed (exit {code})"
    text = (f"{round_name} {stage}: its build ended, but the check at its tip {tip[:12]} "
            f"{how}: {run.get('log') or 'no log kept'}")
    lead = due.get("lead")
    return [
        queue_store.NewEvent(FAILED_AT_TIP, {"round": round_name, "stage": stage,
                                             "tip": tip, "run": run}, once_key=key),
        queue_store.NewEvent("notice", {"to": [lead] if lead else [], "text": text},
                             once_key=f"notice:{key}"),
    ]


__all__ = [
    "BUILD",
    "BY",
    "CHECK",
    "FAILED_AT_TIP",
    "JOB_AFTER",
    "JOB_CHECKS",
    "NOT_QUEUED",
    "NO_ROUNDS",
    "NO_WORKTREE",
    "PRECHECK_OWED",
    "QUEUED",
    "READ_AT",
    "ROUNDS_INTERFACE",
    "ROUNDS_REFUSED",
    "WAITS",
    "WAIT_READ_S",
    "build_step",
    "due_reason",
    "follow",
    "is_tick_check",
    "rounds_api",
]
