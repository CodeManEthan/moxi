"""A queued job whose run failed for a reason that is not its work's fault goes back into
the queue by itself, as the same job: same row, id, place and chain, its `--after`
waiters waiting on it again.

`settle` asks `decide` once, in the write that ends the run, after a fix job's session
cap and a build job's run bound, and never for a base job. The causes (`CAUSES`), read
from what `settle` made of the run:

- `quota-card`: the run met a quota card; the entry's quota hold times the next run, and
  it is not counted;
- `rate-limited`: the turn failed rate-limited after its retries;
- `outage`: the harness's own error line names a server or connection failure
  (`brief.is_outage`);
- `lost`: an agent job's second lost run, or a command job's lost run, its waiter gone
  included;
- `tempfail`: a command job carrying a round step that exits `TEMPFAIL` (75).

A run the memory cap ended is none of them. A counted cause re-queues the job at most
`queue.requeue_max` times (`REQUEUES` counts them); after that it fails as before, its
notice saying how many times it was re-queued. A re-queued job waits `REQUEUED_UNTIL`
until `REQUEUE_AT`: the end plus `queue.requeue_wait_s`, doubled for each earlier counted
re-queue, at most `WAIT_MAX_S`. `queue release` lets it go at once. The re-queued run's
end records `requeued` with its cause, so its rate-limit retries start afresh.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from moxi import exit as codes
from moxi import times

from . import jobcap, notice_needs, queue_store, quota, store

#: The causes, as the job's reason (`requeued <cause>`) and its event name them.
LOST, OUTAGE, RATE_LIMITED, TEMPFAIL = "lost", "outage", "rate-limited", "tempfail"
CAUSES = (LOST, OUTAGE, quota.REASON, RATE_LIMITED, TEMPFAIL)
#: The causes that don't count toward `queue.requeue_max`.
UNCOUNTED = (quota.REASON,)
#: The event a re-queue writes, the job's hold until it may run again, and the key a
#: re-queued run's end records its cause under.
EVENT = "requeued"
REQUEUED_UNTIL = "requeued-until"
RUN_MARK = queue_store.RUN_MARK
#: The job's settings: its counted re-queues and the earliest next start, UTC.
REQUEUES = queue_store.REQUEUES
REQUEUE_AT = queue_store.REQUEUE_AT
#: The bounds and defaults of `queue.requeue_max` and `queue.requeue_wait_s`.
REQUEUE_MAX = (0, 20)
REQUEUE_MAX_DEFAULT = 3
REQUEUE_WAIT_S = (60, 3600)
REQUEUE_WAIT_S_DEFAULT = 300
#: The longest wait before a re-queued job runs again.
WAIT_MAX_S = 3600


@dataclass(frozen=True)
class Decision:
    """What `decide` found: `cause` (None: no re-queue cause), whether the job goes back
    (`requeued`), its counted re-queues after this end (`n`), the bound (`top`), and the
    earliest next start (`not_before`, None for a quota card)."""

    cause: str | None
    requeued: bool = False
    n: int = 0
    top: int = 0
    not_before: datetime | None = None

    @property
    def spent(self) -> bool:
        """Whether a counted cause found its re-queues spent."""
        return self.cause is not None and not self.requeued and self.n > 0


def _bounded(found: Mapping[str, Any], key: str, bounds: tuple[int, int],
             default: int) -> int:
    try:
        value = found[key]
        number = int(default if value is None else value)
    except (KeyError, TypeError, ValueError):
        return default
    return max(bounds[0], min(bounds[1], number))


def requeue_max(found: Mapping[str, Any]) -> int:
    """`queue.requeue_max` from settings `found`: 0 to 20, 0 re-queues nothing; a value
    outside reads as the nearer end, an unreadable one as the default."""
    return _bounded(found, "queue.requeue_max", REQUEUE_MAX, REQUEUE_MAX_DEFAULT)


def requeue_wait_s(found: Mapping[str, Any]) -> int:
    """`queue.requeue_wait_s` from settings `found`: 60 to 3600 seconds, read as
    `requeue_max` is."""
    return _bounded(found, "queue.requeue_wait_s", REQUEUE_WAIT_S, REQUEUE_WAIT_S_DEFAULT)


def count(job: queue_store.Job) -> int:
    """`job`'s counted re-queues so far; a job with none recorded has 0."""
    value = job.settings.get(REQUEUES)
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def since_last(runs: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """The runs of `runs` after the last one whose end re-queued its job."""
    for index in range(len(runs) - 1, -1, -1):
        if (runs[index].get("end") or {}).get(RUN_MARK):
            return list(runs[index + 1:])
    return list(runs)


def cause_of(job: queue_store.Job, reason: str, end: Mapping[str, Any], *,
             turn_result: Any, status: object) -> str | None:
    """The re-queue cause of `job`'s run that `settle` failed for `reason`, or None when
    it is the work's fault."""
    if end.get("cause") == jobcap.MEMORY:
        return None
    if reason == quota.REASON:
        return quota.REASON
    if reason == LOST:
        return LOST
    if reason in ("brief-failed", "turn-failed") and turn_result is not None:
        if turn_result.rate_limited:
            return RATE_LIMITED
        if getattr(turn_result, "outage", False):
            return OUTAGE
    if job.is_command and status == codes.TEMPFAIL and reason == f"exit {status}" \
            and notice_needs.step_of(job) is not None:
        return TEMPFAIL
    return None


def decide(job: queue_store.Job, cause: str | None, found: Mapping[str, Any], *,
           at: datetime) -> Decision:
    """Whether `job`, failed for `cause` at `at`, goes back into the queue under settings
    `found`."""
    if cause is None:
        return Decision(None)
    top, so_far = requeue_max(found), count(job)
    if not top:
        return Decision(cause, top=top)
    if cause in UNCOUNTED:
        return Decision(cause, requeued=True, n=so_far, top=top)
    if so_far >= top:
        return Decision(cause, n=so_far, top=top)
    wait_s = min(requeue_wait_s(found) * 2 ** so_far, WAIT_MAX_S)
    return Decision(cause, requeued=True, n=so_far + 1, top=top,
                    not_before=at + timedelta(seconds=wait_s))


def settings_of(job: queue_store.Job, kept: Mapping[str, Any],
                decision: Decision) -> dict[str, Any]:
    """`kept`, the settings `job` keeps as it waits, with the re-queue's count and time."""
    out = {k: v for k, v in kept.items() if k != REQUEUE_AT}
    if decision.cause not in UNCOUNTED:
        out[REQUEUES] = decision.n
    if decision.not_before is not None:
        out[REQUEUE_AT] = store.stamp(decision.not_before)
    return out


def event(decision: Decision, at: datetime) -> queue_store.NewEvent:
    """The `requeued` event of `decision`, made at `at`."""
    return queue_store.NewEvent(EVENT, {
        "cause": decision.cause, "n": decision.n, "max": decision.top,
        "at": store.stamp(at),
        "not_before": (store.stamp(decision.not_before)
                       if decision.not_before is not None else None)})


def words(decision: Decision, failed: str) -> str:
    """The re-queue's notice words, after the job's id: what the run `failed` with, which
    re-queue it is and when the job may run again."""
    if decision.cause in UNCOUNTED:
        return (f"was re-queued ({failed}; not counted): it runs again when an entry "
                "has room.")
    return (f"was re-queued ({failed}; re-queue {decision.n} of {decision.top}): it runs "
            f"again from {times.moment(store.stamp(decision.not_before))}.")


def spent_words(decision: Decision) -> str:
    """The words a failure notice adds once its re-queues are spent."""
    return f"(re-queued {decision.n} times)"


def held_until(job: queue_store.Job, at: datetime) -> str | None:
    """`job`'s hold while it waits re-queued before its `REQUEUE_AT`, or None."""
    if job.state != "waiting":
        return None
    stamp = job.settings.get(REQUEUE_AT)
    if not isinstance(stamp, str) or not stamp:
        return None
    try:
        until = store.parse_time(stamp)
    except (TypeError, ValueError):
        return None
    return f"{REQUEUED_UNTIL} {times.moment(stamp)}" if until > at else None


__all__ = [
    # keep-sorted start
    "CAUSES",
    "Decision",
    "EVENT",
    "LOST",
    "OUTAGE",
    "RATE_LIMITED",
    "REQUEUED_UNTIL",
    "REQUEUES",
    "REQUEUE_AT",
    "REQUEUE_MAX",
    "REQUEUE_MAX_DEFAULT",
    "REQUEUE_WAIT_S",
    "REQUEUE_WAIT_S_DEFAULT",
    "RUN_MARK",
    "TEMPFAIL",
    "UNCOUNTED",
    "WAIT_MAX_S",
    "cause_of",
    "count",
    "decide",
    "event",
    "held_until",
    "requeue_max",
    "requeue_wait_s",
    "settings_of",
    "since_last",
    "spent_words",
    "words",
    # keep-sorted end
]
