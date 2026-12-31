"""The one reader in rounds of the launcher's queue, and the rule that ties a queue job
to a round's work.

`read(ended_since)` asks the launcher's `stage_jobs` (interface 7) for every job that is
open or ended after `ended_since`, and with `launches` its running launches too. It
asks `moxi.modules.available("launcher")` before it loads the launcher, and imports
nothing of the launcher otherwise. What it gives says which of three things it found:

- `NOT_INSTALLED`: the launcher is not installed, so there is no queue to read;
- `UNREADABLE`: the launcher is there and can't be read: it is older than interface 7,
  its store is busy or too new, or the read raised; `detail` says which;
- `READ`: the read worked, and `jobs` holds what it gave, in the queue's order.

A launcher from interface 16 adds `reason` and `requeues` to each row, and from 17
`requeued` and `requeue_at`; rounds still loads it at interface 7 and reads these where a
row has them (`entry`), never from `reason`'s words.

`tied(job, ...)` says whether a job is of a round's work: by the round and stage the
job records, or, where it records neither, by its folder being the work's place (a
build's worktree; for a round's own step, the round's folder). Folders are the same
place by the core's path rule (`same_place`).

The notice pass and `moxi rounds next` both read the queue here and nowhere else, and a
build's close in usage asks `stage_jobs` here too (`stage_jobs_of`).
"""

from __future__ import annotations

import os
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime

from moxi import accounts, modules

from .errors import UnfencedTest

#: The launcher's interface that offers `stage_jobs`.
INTERFACE = 7

#: What a read found.
NOT_INSTALLED = "not-installed"
UNREADABLE = "unreadable"
READ = "read"

#: A job's end states, as the launcher's queue writes them.
ENDED = frozenset({"done", "failed", "removed"})
#: The end state of a job whose run failed.
FAILED = "failed"

#: Why a queue is not read where the launcher is not installed.
NOT_INSTALLED_WORDS = "the launcher is not installed"


@dataclass(frozen=True)
class Read:
    """One read of the launcher's queue: `how` is `NOT_INSTALLED`, `UNREADABLE` or
    `READ`; `jobs` and `launches` hold what a read that worked gave (empty otherwise),
    and `detail` why the launcher can't be read (None otherwise)."""

    how: str
    jobs: tuple = ()
    launches: tuple = ()
    detail: str | None = None

    @property
    def ok(self) -> bool:
        """Whether the read worked."""
        return self.how == READ

    @property
    def reason(self) -> str | None:
        """Why the queue was not read, in words; None for a read that worked."""
        if self.how == NOT_INSTALLED:
            return NOT_INSTALLED_WORDS
        if self.how == UNREADABLE:
            return f"the launcher can't be read: {self.detail}"
        return None


def read(ended_since: str, *, launches: bool = False) -> Read:
    """Every queue job that is open or ended after `ended_since` (ISO 8601 text with
    `Z` or an offset), one call of the launcher's `stage_jobs`, and with `launches` its
    running launches (`running`). Never raises but the test fence's refusal: a launcher
    that can't be read is a `Read` that says so."""
    if not modules.available("launcher"):
        return Read(NOT_INSTALLED)
    found = modules.load("launcher", interface=INTERFACE)
    if not getattr(found, "ok", False):
        reason = getattr(found, "reason", "") or f"it is older than interface {INTERFACE}"
        return Read(UNREADABLE, detail=str(reason))
    try:
        api = found.api
        jobs = tuple(api.stage_jobs(ended_since))
        running = tuple(api.running()) if launches else ()
    except UnfencedTest:
        raise
    except Exception as exc:  # a busy, too new or failing store: the read says so
        return Read(UNREADABLE, detail=str(exc) or type(exc).__name__)
    return Read(READ, jobs, running)


def stage_jobs_of(api, ended_since: str) -> tuple:
    """Every queue job the launcher's API `api` gives as open or ended after
    `ended_since`, one call of its `stage_jobs`, for a caller that loaded it at an
    interface of its own (`build_usage` at 19, for each job's run ids). Raises what the
    read raises."""
    return tuple(api.stage_jobs(ended_since))


def field(row, key: str):
    """`key` of a job or launch, a mapping or an object."""
    if isinstance(row, Mapping):
        return row.get(key)
    return getattr(row, key, None)


def is_open(job) -> bool:
    """Whether `job` has not ended."""
    return str(field(job, "state") or "") not in ENDED


def same_place(left, right) -> bool:
    """Whether two paths are the same place by the core's path rule
    (`moxi.accounts.path_key`): symlinks resolved, and case folded where the file
    system folds it, macOS and Windows."""
    if not left or not right:
        return False
    try:
        return accounts.path_key(str(left)) == accounts.path_key(str(right))
    except OSError:
        return (os.path.normcase(os.path.abspath(str(left)))
                == os.path.normcase(os.path.abspath(str(right))))


def tied(job, *, name: str, stage: str | None, step: str | None = None,
         places: Iterable = ()) -> bool:
    """Whether `job` is a queue job of the round `name`'s `stage`, or with `stage` None
    of its own step `step`: by the round and stage the job records (for a round's own
    step, no stage and that step or none), or, where it records neither, by its folder
    being one of `places`."""
    recorded_round = field(job, "round")
    recorded_stage = field(job, "stage")
    if recorded_round or recorded_stage:
        if recorded_round and recorded_round != name:
            return False
        if stage is None:
            recorded_step = field(job, "step")
            return recorded_stage in (None, "") and recorded_step in (None, "", step)
        return recorded_stage == stage
    work_dir = field(job, "work_dir")
    return any(same_place(work_dir, one) for one in places)


def _instant(text) -> datetime | None:
    """A stored time as a moment, None where it is not one."""
    if not isinstance(text, str) or not text:
        return None
    try:
        found = datetime.fromisoformat(text)
    except ValueError:
        return None
    return found if found.tzinfo is not None else None


def ended_after(job, since: str | None) -> bool:
    """Whether `job` ended after `since`, a stored time. A time that can't be read is
    not after."""
    then, start = _instant(field(job, "ended_at")), _instant(since)
    return then is not None and start is not None and then > start


def entry(job) -> dict:
    """A job as `next` gives it: `{"job", "state", "step", "ended", "requeued"}`.
    `requeued` is None unless the row says the job waits because the queue re-queued it
    (`requeued`, launcher interface 17); then `{"count", "at"}`, its counted re-queues
    (`requeues`, 0 where the row has none) and the earliest time it may run again
    (`requeue_at`), None where its wait has no time."""
    requeued = None
    if field(job, "requeued") is True:
        count, at = field(job, "requeues"), field(job, "requeue_at")
        requeued = {"count": count if type(count) is int else 0,
                    "at": at if isinstance(at, str) and at else None}
    return {"job": str(field(job, "job_id") or ""), "state": str(field(job, "state") or ""),
            "step": field(job, "step"), "ended": field(job, "ended_at"),
            "requeued": requeued}


def due(text, now: datetime) -> bool:
    """Whether a stored time `text` is at or before `now`, a moment with its zone; a
    time that can't be read is not due."""
    then = _instant(text)
    return then is not None and then <= now


__all__ = [
    "ENDED",
    "FAILED",
    "INTERFACE",
    "NOT_INSTALLED",
    "NOT_INSTALLED_WORDS",
    "READ",
    "Read",
    "UNREADABLE",
    "due",
    "ended_after",
    "entry",
    "field",
    "is_open",
    "read",
    "same_place",
    "stage_jobs_of",
    "tied",
]
