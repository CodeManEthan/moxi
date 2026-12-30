"""The tick's drive of rounds: each round job's end handed to rounds, and its notices
released once rounds has it.

A write that ends a job carrying a round step marks it `queue_store.DRIVE_OWED`, with
what ended, and holds that write's notices. Each tick, after its checks and results and
before the pull:

1. `drive` hands rounds every marked job's end through `drive_due` (rounds' read API at
   `DRIVE_INTERFACE`): a row `{round, stage, step, job, state, run, launch, handoff,
   started, tip}`, `handoff` the run's hand-off file where it is there, `tip` the tip a
   command job the pull made was queued for (the fifth part of its key, `queue.PULLED`;
   None for any other job), and a `continuing` row
   with no hand-off and no start for each earlier run of the job, so that no earlier run's
   claim holds its round. It is called each tick, with no ends too: that is the sweep.
   Rounds answers each job `driven` or `put back` with why. A put-back keeps the mark and
   the notices for the next tick; one for a lock or an error counts a try, at most one each
   `TRY_EVERY_S`, and one for `per-tick` counts none. A call that raises puts back every
   job, counting a try.
2. After the pull, `release` records each driven job's drive (`queue_store.release_drive`):
   its mark dropped and its held notices classed again by rounds' `next_line`, read once
   for the job (`notice_needs.released`). A release that a lock or an error stops is a
   put-back that counts.

At `TRIES` tries, or with rounds not installed or not offering `drive_due`, a job's held
notices are released at once, each a lead's, with the reason. The release comes before
the tick tells its notices, the queue on or off.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from . import notice_needs, queue_store, round_step

#: rounds' read API interface that offers `drive_due`.
DRIVE_INTERFACE = 14
#: The tries after which a job's held notices go to its lead without the drive.
TRIES = 10
#: The least time between two counted tries of one job's drive, in seconds.
TRY_EVERY_S = 60.0
#: rounds' answer for a job whose round's drive ran to its end.
DRIVEN = "driven"
#: rounds' reason for a round not driven because this call reached `drive.per_tick`.
PER_TICK = "per-tick"


@dataclass(frozen=True)
class Owed:
    """A job whose end the tick releases: its `job`, the `mark` handed over, and why it
    goes to its lead without the drive (`why`; None for a driven one)."""

    job: queue_store.Job
    mark: Mapping[str, Any]
    why: str | None = None


def rounds_api() -> tuple[Any | None, str | None]:
    """rounds' read API at `DRIVE_INTERFACE`, or None with why: rounds not installed, or
    loading without that interface."""
    from moxi import modules

    if not modules.available("rounds"):
        return None, "rounds is not installed"
    found = modules.load("rounds", interface=DRIVE_INTERFACE)
    if found.ok:
        return found.api, None
    said = getattr(found, "reason", "") or getattr(found, "state", "")
    return None, f"rounds does not offer drive_due (interface {DRIVE_INTERFACE}): {said}"


def rows(job: queue_store.Job, mark: Mapping[str, Any], *,
         env: Mapping[str, str] | None = None) -> list[dict[str, Any]]:
    """The rows `drive_due` is given for `job`'s end `mark`: one `continuing` row for each
    earlier run, then the end's own."""
    from . import tick

    step = job.settings.get(round_step.ROUND_STEP) or {}
    base = {"round": step.get("round"), "stage": step.get("stage"), "step": step.get("step"),
            "job": job.job_id, "tip": _queued_tip(job)}
    runs = list(job.runs)
    number = int(mark.get("run") or 1)
    found: list[dict[str, Any]] = []
    for n, run in enumerate(runs[:number - 1], start=1):
        found.append({**base, "state": "continuing", "run": n,
                      "launch": run.get("request_id"), "handoff": None, "started": None})
    handoff = None
    if mark.get("started") and 0 < number <= len(runs):
        path = tick.handoff_path(job, runs[number - 1], env)
        handoff = str(path) if path.is_file() else None
    found.append({**base, "state": mark.get("state"), "run": number,
                  "launch": mark.get("launch"), "handoff": handoff,
                  "started": mark.get("started")})
    return found


def _queued_tip(job: queue_store.Job) -> str | None:
    """The tip `job` was queued for: the fifth part of the key the pull keeps on a command
    job it made (`queue.PULLED`, `round_pull.step_key`); None for any other job."""
    from . import queue

    kept = job.settings.get(queue.PULLED)
    if isinstance(kept, list) and len(kept) == 5 and isinstance(kept[4], str) and kept[4]:
        return kept[4]
    return None


def drive(conn, api: Any, why: str | None = None, *,
          env: Mapping[str, str] | None = None, at: str | None = None) -> list[Owed]:
    """Hand rounds' read API `api` (None: none, for `why`) every owed drive, and the
    sweep: the jobs to release after the pull. A job put back is not among them."""
    owed = [(job, dict(job.settings[queue_store.DRIVE_OWED]))
            for job in queue_store.owed_drives(conn)]
    if api is None or not callable(getattr(api, "drive_due", None)):
        why = why or f"rounds does not offer drive_due (interface {DRIVE_INTERFACE})"
        return [Owed(job, mark, why) for job, mark in owed]
    given = [row for job, mark in owed for row in rows(job, mark, env=env)]
    try:
        answers = list(api.drive_due(ended=given))
    except Exception as exc:  # noqa: BLE001 -- every job put back, counting a try
        words = str(exc).strip() or type(exc).__name__
        answers = [{"job": job.job_id, "run": mark.get("run"), "answer": "put back",
                    "reason": f"rounds' drive_due failed: {words}"} for job, mark in owed]
    said = {(str(one.get("job")), one.get("run")): one for one in answers
            if isinstance(one, Mapping)}
    out: list[Owed] = []
    for job, mark in owed:
        one = said.get((job.job_id, mark.get("run"))) or {
            "answer": "put back", "reason": "rounds gave no answer for it"}
        if one.get("answer") == DRIVEN:
            out.append(Owed(job, mark))
            continue
        reason = str(one.get("reason") or "put back")
        gone = put_back(conn, job, mark, counts=reason != PER_TICK, why=reason, at=at)
        if gone is not None:
            out.append(gone)
    return out


def put_back(conn, job: queue_store.Job, mark: Mapping[str, Any], *, counts: bool,
             why: str, at: str | None = None) -> Owed | None:
    """Keep `job`'s end for a later tick, counting a try with `counts`; the job to release
    to its lead at once when its tries reach `TRIES`, else None."""
    tries = queue_store.drive_put_back(conn, job.seq, mark, counts=counts,
                                       every_s=TRY_EVERY_S, at=at)
    if tries is None or tries < TRIES:
        return None
    return Owed(job, mark, f"rounds' drive was put back {tries} times, the last: {why}")


def release(conn, owed: Sequence[Owed], api: Any, *, at: str | None = None) -> list[str]:
    """Record the drive of each job in `owed` and release its held notices, classed by
    `next_line` from `api` (rounds' read API; None: none) read once for the job; the
    tick's lines. A release a lock or an error stops is put back, counting a try; one
    that reaches `TRIES` so is released to its lead at once, and one of those stopped
    again keeps its mark for the next tick."""
    from . import tick

    lines: list[str] = []
    for one in owed:
        job = queue_store.get(conn, one.job.seq) or one.job
        if one.why is not None:
            laid = notice_needs.given_up(one.why)

            def classify(_job, _event, laid=laid):
                return laid
        else:
            said = notice_needs.next_said(job, api)
            behind = [other.notify for other in tick._held_behind(conn, job) if other.notify]

            def classify(_job, event, said=said, behind=behind):
                return notice_needs.released(event, said, behind)
        try:
            done = queue_store.release_drive(conn, job.seq, one.mark, classify, at=at)
        except Exception as exc:  # noqa: BLE001 -- the next tick tries again
            words = str(exc).strip() or type(exc).__name__
            try:
                late = put_back(conn, job, one.mark, counts=True, why=words, at=at)
            except Exception:  # noqa: BLE001 -- the mark stays: the next tick tries again
                late = None
            lines.append(f"{job.job_id}: its end's drive is not recorded yet: {words}")
            if late is not None and one.why is None:
                lines += release(conn, [late], api, at=at)
            continue
        if done is not None and one.why is not None:
            lines.append(f"{job.job_id}: its end's notices go to its lead: {one.why}")
    return lines


__all__ = ["DRIVEN", "DRIVE_INTERFACE", "Owed", "PER_TICK", "TRIES", "TRY_EVERY_S", "drive",
           "put_back", "release", "rounds_api", "rows"]
