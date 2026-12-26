"""A queued run of a rounds step that records its own result: the job is done once
rounds holds that result from one of its runs, and a run that ends without it is no pass.

A run claims its step in rounds with its launch's request id (`MOXI_LAUNCHER_REQUEST`),
and rounds stamps the verdict it records from inside that launch with the same id. rounds'
read API (interface 10, `launch_results(launches, since, steps)`) answers, for each asked
id whose launch claimed a step that records its own result, or whose job was queued with
`--step` for one, the claim and the first such verdict (`result`), or `result` None while
there is none. A builder's claim, a claim of a step that records no report, and a job
queued by hand that never claimed get no answer.

Once a tick (`follow`), after the reap and before the pull and the pick, one call asks
for every run of every agent job not ended (`running`, `continuing`, `waiting`, `held`;
no command job, no fork-base job) that has a run, `since` the oldest such job's
`created_at`; none when there is no such job. A job with an answer whose `result` is set
on any of its runs:

- `running`: its last run is marked `result` (the answer and the request id it came
  from), with a `result-recorded` event, and its session is ended through
  `queue.end_launch`, the path `queue remove --end` takes. A job that set `--keep-open`
  is marked and not ended. At a later tick, a marked run whose harness still lives has
  its tree ended by `queue.end_tree`, with one `result-tree-ended` event. `settle` reads
  the mark first and settles the job `done`, outcome `result-recorded`, whatever its end.
- `continuing`, `waiting` or `held`: ended `done` at once, outcome `result-recorded`, and
  told, so it is never launched again; a job of a stage's step the check is read after
  (`queued_check.read_step`) owes that reading, as one settled `done` does.

Without rounds at the interface nothing changes; a call that raises changes nothing and
says so in one line.

At an end `settle` would read `done` (`read_end`), for an agent job, no fork base, whose
runs carry no `result`, one call asks for every run, `steps` naming the last run's id
with the job's `round_step` mark when it has one. An answer with a result is `done`,
`result-recorded`. An answer without one is `failed`, reason and outcome `no-result`
(`NO_RESULT`): the job's waiters stay held and it is queued again only by hand. A read
that raises is `no-result` as well, with `result_unread`. No answer, or no
`launch_results` at the interface, is `done` as before.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from moxi import times

from . import live, notice_needs, queue, queue_store, queued_check, round_step, store

#: rounds' read API interface that offers `launch_results`.
ROUNDS_INTERFACE = 10
#: The key a run that has its step's result recorded carries.
RESULT = "result"
#: The outcome, reason and event kind of a recorded result.
RECORDED = "result-recorded"
#: The event of a marked run's tree ended at a later tick.
TREE_ENDED = "result-tree-ended"
#: The reason, outcome and event kind of a run that ended without its result.
NO_RESULT = "no-result"
#: The key on a run's `end` that holds rounds' words when its result could not be read.
UNREAD = "result_unread"
#: The job states a tick reads.
FOLLOWED = ("running", "continuing", "waiting", "held")


def rounds_api() -> Any | None:
    """rounds' read API at `ROUNDS_INTERFACE`, or None: rounds not installed, or loading
    without that interface."""
    from moxi import modules

    if not modules.available("rounds"):
        return None
    found = modules.load("rounds", interface=ROUNDS_INTERFACE)
    return found.api if found.ok else None


def readable(job: queue_store.Job) -> bool:
    """Whether `job` is one this module reads: an agent job, not a fork base, with a run."""
    return not job.is_command and not job.settings.get("base") and bool(_ids(job))


def has_result(job: queue_store.Job) -> bool:
    """Whether any run of `job` carries a recorded result."""
    return any(isinstance(run.get(RESULT), Mapping) for run in job.runs)


def _ids(job: queue_store.Job) -> list[str]:
    out: list[str] = []
    for run in job.runs:
        rid = run.get("request_id")
        if isinstance(rid, str) and rid and rid not in out:
            out.append(rid)
    return out


def _recorded(job: queue_store.Job,
              answers: Mapping[str, Any]) -> tuple[str, Mapping[str, Any]] | None:
    """The first run's request id of `job` whose answer has its result set, and the
    answer."""
    for rid in _ids(job):
        answer = answers.get(rid)
        if isinstance(answer, Mapping) and isinstance(answer.get("result"), Mapping):
            return rid, answer
    return None


def mark(rid: str, answer: Mapping[str, Any], *, end_asked: bool) -> dict[str, Any]:
    """The `result` a run carries: the answer, the request id it came from, and whether
    the queue asked its session to end."""
    return {**dict(answer), "request_id": rid, "end_asked": end_asked}


def recorded_event(job: queue_store.Job, rid: str,
                   answer: Mapping[str, Any]) -> queue_store.NewEvent:
    result = answer.get("result") or {}
    return queue_store.NewEvent(RECORDED, {
        "round": answer.get("round"), "step": answer.get("step"),
        "stage": answer.get("stage"), "verdict": result.get("verdict"),
        "n": result.get("n"), "at": result.get("at"), "request_id": rid},
        once_key=f"{RECORDED}-event:{job.seq}:{rid}")


def done_words(answer: Mapping[str, Any], *, ended: bool) -> str:
    """The tell of a job ended done by its recorded result."""
    result = answer.get("result") or {}
    tail = ", and the queue ended its session." if ended else "."
    return (f"ended done: its run recorded {answer.get('round')}'s {answer.get('step')} "
            f"result ({result.get('verdict')}) at {times.moment(result.get('at'))}{tail}")


# -- the tick's read ---------------------------------------------------------------------


def follow(conn, api: Any, *, at: datetime,
           env: Mapping[str, str] | None = None) -> list[str]:
    """Read once whether the runs of the jobs not ended have their step's result
    recorded, and act on each that has; the tick's lines."""
    jobs = [job for job in queue_store.jobs(conn, FOLLOWED) if readable(job)]
    if not jobs:
        return []
    lines: list[str] = []
    marked = [job for job in jobs if job.state == "running"
              and isinstance((job.last_run or {}).get(RESULT), Mapping)]
    for job in marked:
        line = _grace(conn, job, at=at)
        if line:
            lines.append(line)
    asked = [job for job in jobs if not has_result(job)]
    reader = getattr(api, "launch_results", None) if api is not None else None
    if not asked or reader is None:
        return lines
    ids = [rid for job in asked for rid in _ids(job)]
    since = min(job.created_at for job in asked)
    try:
        answers = dict(reader(ids, since=since) or {})
    except Exception as exc:  # noqa: BLE001 -- rounds' fault, in its own words
        words, _fix = round_step._refusal_words(exc)
        return [*lines, f"rounds could not say which queued runs recorded their step's "
                        f"result: {words}"]
    for job in asked:
        found = _recorded(job, answers)
        if found is None:
            continue
        rid, answer = found
        if job.state == "running":
            line = _end_running(conn, job, rid, answer, at=at, env=env)
        else:
            line = _end_waiting(conn, job, rid, answer, at=at)
        if line:
            lines.append(line)
    return lines


def _end_running(conn, job: queue_store.Job, rid: str, answer: Mapping[str, Any], *,
                 at: datetime, env: Mapping[str, str] | None) -> str | None:
    keep = job.settings.get("keep_open") is True
    runs = [dict(run) for run in job.runs]
    runs[-1][RESULT] = mark(rid, answer, end_asked=not keep)
    new = queue_store.update(conn, job.seq, expect=("running",), runs=runs,
                             events=[recorded_event(job, rid, answer)],
                             at=store.stamp(at))
    if new is None:
        return None
    result = answer.get("result") or {}
    head = (f"{job.job_id}: its run recorded {answer.get('round')} {answer.get('step')} "
            f"({result.get('verdict')}); its session: ")
    if keep:
        return head + "kept open (--keep-open)"
    last = runs[-1].get("request_id") or job.request_id
    row = store.get(conn, last) if last else None
    if row is None:
        return head + "its launch is not recorded"
    return head + queue.end_launch(row, env=env)


def _grace(conn, job: queue_store.Job, *, at: datetime) -> str | None:
    """End the tree of a run marked at an earlier tick whose harness still lives."""
    run = job.last_run or {}
    if not (run.get(RESULT) or {}).get("end_asked"):
        return None
    rid = run.get("request_id") or job.request_id
    row = store.get(conn, rid) if rid else None
    if row is None or not live.alive(row):
        return None
    how = queue.end_tree(row)
    queue_store.add_event(conn, job, TREE_ENDED, {"request_id": rid, "how": how},
                          once_key=f"{TREE_ENDED}:{rid}", at=store.stamp(at))
    return (f"{job.job_id}: its run still lived a tick after its recorded result; its "
            f"tree: {how}")


def _end_waiting(conn, job: queue_store.Job, rid: str, answer: Mapping[str, Any], *,
                 at: datetime) -> str | None:
    from . import tick

    runs = [dict(run) for run in job.runs]
    runs[-1][RESULT] = mark(rid, answer, end_asked=False)
    text = f"queue: {job.chain}: {job.job_id} {done_words(answer, ended=False)}"
    # Classed as a settle's done end: a round job's again at its release.
    classed = (notice_needs.site(job, "done", RECORDED) if notice_needs.step_of(job)
               else notice_needs.ended(job, "done", RECORDED))
    events = [queue_store.NewEvent("ended", {"state": "done", "cause": RECORDED,
                                             "request_id": rid}),
              recorded_event(job, rid, answer),
              *tick.notices(conn, job, classed.text(text), f"{RECORDED}:{job.seq}",
                            needs=classed.needs, extra=classed.extra())]
    # As at a settle: the next tick reads whether the stage's check follows it.
    owed = ({"settings": queued_check.owing(job.settings)}
            if queued_check.read_step(job.settings) is not None else {})
    new = queue_store.update(conn, job.seq, expect=(job.state,), state="done",
                             reason=RECORDED, runs=runs, events=events,
                             at=store.stamp(at), **owed)
    if new is None:
        return None
    return f"{job.job_id}: done ({RECORDED}, {job.state} before)"


# -- the read at an end ------------------------------------------------------------------


@dataclass(frozen=True)
class EndRead:
    """What rounds said of a job's runs at an end `settle` would read `done`: the answer
    it acts on and its request id, the ids read, and rounds' words when the read
    raised."""

    answer: Mapping[str, Any] | None
    request_id: str | None
    read: tuple[str, ...]
    error: str | None = None

    @property
    def recorded(self) -> bool:
        return self.answer is not None and isinstance(self.answer.get("result"), Mapping)


def read_end(job: queue_store.Job, api: Any) -> EndRead | None:
    """One `launch_results` call for every run of `job`; None when it settles `done` as
    before (no `launch_results`, or no answer)."""
    reader = getattr(api, "launch_results", None) if api is not None else None
    ids = _ids(job)
    if reader is None or not ids:
        return None
    step = job.settings.get(round_step.ROUND_STEP)
    steps = ({ids[-1]: {key: step.get(key) for key in ("round", "stage", "step")}}
             if isinstance(step, Mapping) else None)
    try:
        answers = dict(reader(ids, since=job.created_at, steps=steps) or {})
    except Exception as exc:  # noqa: BLE001 -- rounds' fault: the run is no pass
        words, _fix = round_step._refusal_words(exc)
        return EndRead(None, None, tuple(ids), error=words)
    found = _recorded(job, answers)
    if found is not None:
        return EndRead(found[1], found[0], tuple(ids))
    for rid in reversed(ids):
        answer = answers.get(rid)
        if isinstance(answer, Mapping):
            return EndRead(answer, rid, tuple(ids))
    return None


def no_result_words(job: queue_store.Job, read: EndRead) -> str:
    """The tell of a job ended no-result."""
    after = (", so it is not counted as passed and is not run again; queue it again with "
             f"--again {job.job_id}.")
    if read.answer is None:
        step = job.settings.get(round_step.ROUND_STEP)
        what = (f"{step.get('round')}'s {step.get('step')} result"
                if isinstance(step, Mapping) and step.get("step") else "a step result")
        return (f"ended no-result: rounds could not say whether its run recorded {what} "
                f"({read.error}){after}")
    answer = read.answer
    stage = f" {answer['stage']}" if answer.get("stage") else ""
    named = f"{answer.get('round')}'s {answer.get('step')}{stage}"
    if answer.get("claimed") is None:
        return (f"ended no-result: its run never claimed {named}, the step it was queued "
                f"for, and rounds holds no result from it{after}")
    return f"ended no-result: its run claimed {named} and rounds holds no result from it{after}"


def no_result_event(read: EndRead) -> queue_store.NewEvent:
    answer = read.answer or {}
    return queue_store.NewEvent(NO_RESULT, {
        "round": answer.get("round"), "step": answer.get("step"),
        "stage": answer.get("stage"), "claimed": answer.get("claimed"),
        "request_ids": list(read.read),
        **({"error": read.error} if read.error is not None else {})})


__all__ = [
    "FOLLOWED",
    "NO_RESULT",
    "RECORDED",
    "RESULT",
    "ROUNDS_INTERFACE",
    "TREE_ENDED",
    "UNREAD",
    "EndRead",
    "done_words",
    "follow",
    "has_result",
    "mark",
    "no_result_event",
    "no_result_words",
    "read_end",
    "readable",
    "recorded_event",
    "rounds_api",
]
