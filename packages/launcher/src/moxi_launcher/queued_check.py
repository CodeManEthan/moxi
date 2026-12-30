"""The check that follows a stage's build: what the tick queues when a job of a stage's
build, verification or check ends.

A job whose round step (`round_step`, from `queue add --round/--stage/--step` or the
pull) is a stage's `build`, `verify-build` or `check` step and that ends `done` owes a
reading: `settle` marks it (`queue_store.CHECK_OWED`), as `step_result` does for one it
ends `done` without a settle, and a tick reads it here. The two jobs the tick adds
itself, the early job and the check job, are added already marked, so they are read at
any end, `done`, `failed` or `removed`. A job without a round step is never read.

One reading asks rounds (its read API, interface 12, `check_due(round, stage)`) once
whether the stage's check is due, and writes, in one transaction
(`queue_store.check_decision`), one of:

- the check job, `moxi rounds check ROUND B<n> --if-due`, when the check is due, no job
  not ended arranges it (below), and none was queued at
  the tip before (`check-queued-at-tip`, kept by the once key
  `check-queued:ROUND:STAGE:TIP`);
- the early job, the same with `--early`, when the ended job is a `build`-step job and
  rounds answers `check-waits-verdict` with `early` true (the project's
  `precheck_before_verdict` names parts to run before the verdict): no job not ended
  carries the stage's check step, and none was queued at the tip before (once key
  `early-queued:ROUND:STAGE:TIP`). It runs only those parts, never the check;
- nothing yet, held, while another whole check of the stage at its tip runs or waits
  (`HOLDS`): rounds says one is in the machine's check line, placed on a lane, in a cloud
  session or driving the build (its `ELSEWHERE_REASONS`), or a job not ended carries the
  stage's check step (`job-checks-stage`) or runs `moxi rounds check ROUND B<n>` without
  `--early` (`job-runs-check`). The mark and its tries stay, a `check-held` event says why
  once for each reason, and the job is read again no sooner than `READ_EVERY_S` later.
  So once that check ends with no result (cut, given up, unfinished, its job ended or
  removed), the next reading finds the check due and queues it; once it ends with a
  result, rounds' answer says so and nothing is queued;
- nothing, with one reason on the `check-not-queued` event: rounds' own or `no-worktree`;
- nothing yet: a reading that failed to read (`no-rounds`, `rounds-refused`, or `no-tip`
  where the tip's key is needed) keeps the mark and counts a try on the job; the job is
  read again no sooner than `READ_EVERY_S` later, and at the `READ_TRIES`th failed read
  the reading gives up, with `check-not-queued` and a notice.

Either job is queued in the stage's worktree, carrying the round step `{round, stage,
step: "check"}`, telling the round's lead with `notify_on = "failed"`, holding its folder
alone, in a chain of its own, and, after an urgent job's end, urgent too, with `--first`.
The ended job's chain ends and is told as it would be without this. Each reading that
queues one also writes a `check-key` event under its once key.

A failed run at the tip is told to the lead once per tip (`check-failed-at-tip`). A check
job that ends `done` and reads `check-waits-verdict` or `check-not-ready` found no
counting verdict at the tip: the lead is told once per tip.

The check job (`is_tick_check`) holds no other job: the tick lets a job `--after` it go
on once it ended, whatever its end. The early job holds those after it as any job does.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from . import jobcap, queue, queue_store, round_step, store

#: rounds' read API interface that offers `check_due` with `check-waits-verdict`.
ROUNDS_INTERFACE = 12
#: The event kinds a reading writes.
QUEUED = "check-queued"
NOT_QUEUED = "check-not-queued"
HELD = queue_store.CHECK_HELD
FAILED_AT_TIP = "check-failed-at-tip"
CHECK_KEY = queue_store.CHECK_KEY
#: The round steps read here.
BUILD, CHECK, VERIFY = "build", "check", "verify-build"
#: Who adds the check job and the early job.
BY = "launcher"
#: The flag that makes a check run only the parts before the verdict.
EARLY = "--early"
#: rounds' reasons read here: the check waits for the verdict, or its step is not ready.
WAITS_VERDICT = "check-waits-verdict"
NOT_READY = "check-not-ready"
#: The reasons of the queue's own: no rounds, rounds raised, no tip read, no folder, a
#: job that arranges the check already, and a check job queued at the tip before.
NO_ROUNDS = "no-rounds"
ROUNDS_REFUSED = "rounds-refused"
NO_TIP = "no-tip"
NO_WORKTREE = "no-worktree"
JOB_CHECKS = "job-checks-stage"
JOB_RUNS = "job-runs-check"
QUEUED_AT_TIP = "check-queued-at-tip"
#: rounds' reasons that say a whole check of the stage at its tip runs or waits somewhere
#: (its `ELSEWHERE_REASONS`): in the machine's check line, on a lane, in a cloud session,
#: or driving the build.
ELSEWHERE = ("check-in-line", "check-on-lane", "check-in-cloud", "check-driven")
#: The reasons that hold a reading until that check ends.
HOLDS = (*ELSEWHERE, JOB_CHECKS, JOB_RUNS)
#: The reasons of a reading that failed to read.
UNREAD = (NO_ROUNDS, ROUNDS_REFUSED, NO_TIP)
#: The seconds between two tries of a reading that failed, and the tries before it gives
#: up.
READ_EVERY_S = 60
READ_TRIES = 10


def rounds_api() -> Any | None:
    """rounds' read API at `ROUNDS_INTERFACE`, or None: rounds not installed, or loading
    without that interface."""
    from moxi import modules

    if not modules.available("rounds"):
        return None
    found = modules.load("rounds", interface=ROUNDS_INTERFACE)
    return found.api if found.ok else None


def read_step(settings: Mapping[str, Any]) -> Mapping[str, Any] | None:
    """The job's round step when it is a stage's build, verification or check step, else
    None."""
    mark = settings.get(round_step.ROUND_STEP)
    if not isinstance(mark, Mapping) or mark.get("step") not in (BUILD, VERIFY, CHECK):
        return None
    if not mark.get("round") or not mark.get("stage"):
        return None
    return mark


def owing(settings: Mapping[str, Any]) -> dict[str, Any]:
    """`settings` with the mark of a job that owes its reading, from no tries."""
    return {**{k: v for k, v in settings.items() if k not in queue_store.CHECK_OWED_KEYS},
            queue_store.CHECK_OWED: True}


def _nothing() -> None:
    return None


def follow(conn, job: queue_store.Job, api: Any, *, at: datetime,
           on_written: Callable[[], None] = _nothing) -> str | None:
    """Read and write whether the stage's check follows the ended `job`; the tick's line
    for it, or None when another reading has already written it or the job was tried
    less than `READ_EVERY_S` ago. `on_written()` is called once this reading has written
    its decision, so a caller can tell a job that wrote none (read lately, written by
    another reading, or a check that waits for its id)."""
    if _read_lately(job, at):
        return None
    mark = read_step(job.settings) or {}
    round_name, stage = str(mark.get("round") or ""), str(mark.get("stage") or "")
    due = _due(api, round_name, stage)
    said: dict[str, Any] = {}

    def decide(ended: queue_store.Job, open_jobs: list[queue_store.Job]):
        if _read_lately(ended, at):
            return None
        decided = _decide(conn, ended, open_jobs, due, round_name, stage)
        event = decided[1]
        said["reason"] = event.detail.get("reason") if event is not None else None
        said["held"] = event is not None and event.kind == HELD
        said["detail"] = event.detail.get("detail") if event is not None else None
        return decided

    try:
        written = queue_store.check_decision(conn, job.seq, decide, at=store.stamp(at))
    except queue_store.IdInUse:
        return (f"{job.job_id}: the check of {round_name} {stage} waits for its id: "
                "read again at the next tick")
    if written is None:
        return None
    on_written()
    ended, added = written
    if added is not None:
        what = "the early job" if EARLY in added.command else "the check"
        return f"{job.job_id}: queued {added.job_id}, {what} of {round_name} {stage}"
    if said.get("held"):
        return (f"{job.job_id}: the check of {round_name} {stage} waits: "
                f"{said.get('reason')}: {said.get('detail')}; read again in "
                f"{READ_EVERY_S} s")
    if ended.settings.get(queue_store.CHECK_OWED) is True:
        tries = ended.settings.get(queue_store.CHECK_OWED_TRIES)
        why = due_reason(due) if due_reason(due) in UNREAD else NO_TIP
        return (f"{job.job_id}: the check of {round_name} {stage} could not be read "
                f"({why}): try {tries} of {READ_TRIES}, read again in {READ_EVERY_S} s")
    return (f"{job.job_id}: no check of {round_name} {stage} queued "
            f"({said.get('reason') or due_reason(due)})")


def is_tick_check(job: queue_store.Job) -> bool:
    """Whether `job` is the check job the tick queued; the early job is not. An `--again`
    copy of one is its copier's, and is not."""
    mark = job.settings.get(round_step.ROUND_STEP)
    return (job.is_command and job.actor == BY and isinstance(mark, Mapping)
            and mark.get("step") == CHECK and EARLY not in job.command)


def is_early(job: queue_store.Job) -> bool:
    """Whether `job` is the early job the tick queued."""
    mark = job.settings.get(round_step.ROUND_STEP)
    return (job.is_command and job.actor == BY and isinstance(mark, Mapping)
            and mark.get("step") == CHECK and EARLY in job.command)


def due_reason(due: Mapping[str, Any]) -> str:
    return str(due.get("reason") or "")


def _read_lately(job: queue_store.Job, at: datetime) -> bool:
    """Whether a failed reading of `job` was tried less than `READ_EVERY_S` before `at`;
    a try stamped after `at` (the clock set back) holds nothing."""
    tried = job.settings.get(queue_store.CHECK_OWED_TRIED_AT)
    if not isinstance(tried, str) or not tried:
        return False
    try:
        since_s = (at - store.parse_time(tried)).total_seconds()
    except ValueError:
        return False
    return 0 <= since_s < READ_EVERY_S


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
    """The reading's decision: the job to add, the decision event and the notices; or,
    for a reading that failed to read and has tries left, `(None, None, ())`."""
    tip = str(due.get("tip") or "")
    base = {"round": round_name, "stage": stage, "tip": due.get("tip")}
    reason = due_reason(due)
    step = (read_step(ended.settings) or {}).get("step")

    def not_queued(why: str, words: Any, notices: Sequence[queue_store.NewEvent] = ()):
        return None, queue_store.NewEvent(NOT_QUEUED, {**base, "reason": why,
                                                       "detail": words}), list(notices)

    def unread(why: str, words: Any):
        tries = int(ended.settings.get(queue_store.CHECK_OWED_TRIES) or 0) + 1
        if tries < READ_TRIES:
            return None, None, ()
        return not_queued(why, words, [_unread_notice(ended, due, round_name, stage,
                                                      why, words)])

    def held(why: str, words: Any):
        return None, queue_store.NewEvent(
            HELD, {**base, "reason": why, "detail": words},
            once_key=f"{HELD}:{ended.seq}:{why}"), []

    if reason in (NO_ROUNDS, ROUNDS_REFUSED):
        return unread(reason, due.get("detail"))
    checking, how = _checking(open_jobs, round_name, stage)
    if not due.get("due") and reason in ELSEWHERE:
        return held(reason, due.get("detail"))
    if not due.get("due"):
        rounds_words = {**base, "reason": reason, "detail": due.get("detail"),
                        "run": due.get("run")}
        decision = queue_store.NewEvent(NOT_QUEUED, rounds_words)
        if reason == FAILED_AT_TIP:
            return None, decision, _failed_at_tip(ended, due, round_name, stage)
        if reason == WAITS_VERDICT and due.get("early") is True and step == BUILD \
                and checking is None:
            if not tip:
                return unread(NO_TIP, "rounds read no tip of the stage's branch")
            key = f"early-queued:{round_name}:{stage}:{tip}"
            if queue_store.has_once(conn, key):
                return None, decision, []
            return _queue(conn, ended, due, round_name, stage, key, early=True)
        if reason in (WAITS_VERDICT, NOT_READY) and step == CHECK \
                and ended.state == "done" and not is_early(ended):
            if not tip:
                return unread(NO_TIP, "rounds read no tip of the stage's branch")
            return None, decision, [_moved_notice(ended, due, round_name, stage)]
        return None, decision, []
    if checking is not None:
        return held(how, (f"{checking.job_id} carries the check step of {stage}"
                          if how == JOB_CHECKS else
                          f"{checking.job_id} runs the check of {round_name} {stage}"))
    if not tip:
        return unread(NO_TIP, "rounds read no tip of the stage's branch")
    key = f"check-queued:{round_name}:{stage}:{tip}"
    if queue_store.has_once(conn, key):
        return not_queued(QUEUED_AT_TIP,
                          f"a check of {stage} was queued at its tip {tip[:12]} before")
    return _queue(conn, ended, due, round_name, stage, key, early=False)


def _checking(open_jobs: Sequence[queue_store.Job], round_name: str, stage: str
              ) -> tuple[queue_store.Job | None, str | None]:
    """The first job not ended that arranges the stage's check already, with how: it
    carries the stage's check step (`JOB_CHECKS`), or it runs the whole check of the
    stage, `moxi rounds check ROUND B<n>` without `--early` (`JOB_RUNS`); `(None, None)`
    when none does."""
    for other in open_jobs:
        mark = other.settings.get(round_step.ROUND_STEP)
        if isinstance(mark, Mapping) and mark.get("round") == round_name \
                and mark.get("stage") == stage and mark.get("step") == CHECK:
            return other, JOB_CHECKS
    for other in open_jobs:
        if runs_check(other.command, round_name, stage):
            return other, JOB_RUNS
    return None, None


def runs_check(command: Sequence[str], round_name: str, stage: str) -> bool:
    """Whether the argv `command` runs the whole check of `stage` in the round
    `round_name`: `moxi rounds check ROUND B<n>` (`jobcap.short_verb`), whatever options
    follow, but `--early`, which runs only the parts before the verdict."""
    if jobcap.short_verb(command) != "check" or len(command) < 5:
        return False
    return (command[3] == round_name and command[4] == stage
            and EARLY not in command[5:])


def _queue(conn, ended: queue_store.Job, due: Mapping[str, Any], round_name: str,
           stage: str, key: str, *, early: bool):
    """The early job or the check job, its `check-queued` event under the tip's `key`;
    `not_queued` `no-worktree` when the stage's worktree is gone."""
    base = {"round": round_name, "stage": stage, "tip": due.get("tip")}
    cwd = str(due.get("cwd") or "")
    if not cwd or not Path(cwd).is_dir():
        return None, queue_store.NewEvent(NOT_QUEUED, {
            **base, "reason": NO_WORKTREE,
            "detail": f"the stage's worktree, {cwd or 'none'}, is gone"}), []
    added = _check_job(conn, round_name, stage, cwd, due.get("lead"), early=early,
                       urgent=ended.urgent)
    detail = {**base, "early": True} if early else base
    return added, queue_store.NewEvent(QUEUED, detail, once_key=key), []


def _check_job(conn, round_name: str, stage: str, cwd: str, lead: str | None, *,
               early: bool, urgent: bool) -> queue_store.NewJob:
    from .compose import moxi_command

    argv = [moxi_command(), "rounds", "check", round_name, stage, "--if-due"]
    if early:
        argv.append(EARLY)
    if urgent:
        argv.append("--first")
    stem = "-".join((round_name.rpartition("/")[2], stage, "early" if early else CHECK))
    job_id = queue.pulled_id(conn, stem)
    settings = {
        "command": True, "argv": argv, "harness": ["command"], "target": "headless",
        "one_per": queue.ONE_PER[1], "cwd": cwd, "caller_cwd": cwd, "after": [],
        queue.NOTIFY_ON: "failed",
        round_step.ROUND_STEP: {"round": round_name, "stage": stage, "step": CHECK,
                                "role": None},
        queue_store.CHECK_OWED: True,
    }
    if urgent:
        settings[queue_store.URGENT] = True
    return queue_store.NewJob(job_id=job_id, by=BY, work="command", harness="command",
                              chain=job_id, notify=lead or None, cwd=cwd,
                              settings=settings)


def _failed_at_tip(ended: queue_store.Job, due: Mapping[str, Any], round_name: str,
                   stage: str) -> list[queue_store.NewEvent]:
    """The failed run at the tip, kept once per tip, and its notice to the lead."""
    run = due.get("run") or {}
    tip = str(due.get("tip") or "")
    key = f"{FAILED_AT_TIP}:{round_name}:{stage}:{tip}"
    code = run.get("exit")
    how = "was ended at its time limit" if code is None else f"failed (exit {code})"
    who = ("its build" if (read_step(ended.settings) or {}).get("step") == BUILD
           else ended.job_id)
    text = (f"{round_name} {stage}: {who} ended, but the check at its tip {tip[:12]} "
            f"{how}: {run.get('log') or 'no log kept'}")
    lead = due.get("lead")
    return [
        queue_store.NewEvent(FAILED_AT_TIP, {"round": round_name, "stage": stage,
                                             "tip": tip, "run": run}, once_key=key),
        queue_store.notice([lead] if lead else [], text, f"notice:{key}",
                           needs=queue_store.NEEDS_LEAD),
    ]


def _moved_notice(ended: queue_store.Job, due: Mapping[str, Any], round_name: str,
                  stage: str) -> queue_store.NewEvent:
    """The notice to the lead that a check job found no counting verdict at the tip,
    once per tip."""
    tip = str(due.get("tip") or "")
    lead = due.get("lead")
    text = (f"{round_name} {stage}: its check job {ended.job_id} found no counting "
            f"verdict at {tip[:12]} ({due_reason(due)}); the verification at this tip "
            "comes first: moxi rounds next")
    return queue_store.notice([lead] if lead else [], text,
                              f"notice:check-moved:{round_name}:{stage}:{tip}",
                              needs=queue_store.NEEDS_LEAD)


def _unread_notice(ended: queue_store.Job, due: Mapping[str, Any], round_name: str,
                   stage: str, reason: str, words: Any) -> queue_store.NewEvent:
    """The notice that the ended job's check could not be read after `READ_TRIES` tries:
    to the lead the reading named, else to the job's notify name."""
    to = due.get("lead") or ended.notify
    text = (f"{round_name} {stage}: {ended.job_id} ended, but its check could not be read "
            f"after {READ_TRIES} tries ({reason}: {words}); moxi rounds next names the "
            "step")
    return queue_store.notice([to] if to else [], text, f"notice:check-unread:{ended.seq}",
                              needs=queue_store.NEEDS_LEAD)


__all__ = [
    "BUILD",
    "BY",
    "CHECK",
    "CHECK_KEY",
    "EARLY",
    "ELSEWHERE",
    "FAILED_AT_TIP",
    "HELD",
    "HOLDS",
    "JOB_CHECKS",
    "JOB_RUNS",
    "NOT_QUEUED",
    "NOT_READY",
    "NO_ROUNDS",
    "NO_TIP",
    "NO_WORKTREE",
    "QUEUED",
    "QUEUED_AT_TIP",
    "READ_EVERY_S",
    "READ_TRIES",
    "ROUNDS_INTERFACE",
    "ROUNDS_REFUSED",
    "UNREAD",
    "VERIFY",
    "WAITS_VERDICT",
    "due_reason",
    "follow",
    "is_early",
    "is_tick_check",
    "owing",
    "read_step",
    "rounds_api",
    "runs_check",
]
