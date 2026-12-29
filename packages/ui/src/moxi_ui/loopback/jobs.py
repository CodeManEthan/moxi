"""A page's slow acts as jobs: one thread that runs them, and the record of each.

An act may wait on a file lock, a supervisor or the network for longer than the browser
shell gives a page server's answer to start. Such an act never runs inside its request:
the page's handler checks the request, `submit`s the act here and answers 202 at once,
and the page reads the job's record through its status route until it ends.

    JOBS = lb.jobs.Jobs(lb.busy, name="moxi.usage.page")

    def stop(call):
        try:
            JOBS.submit(call.key, "stop", call.body["name"], lambda report: _stop(report))
        except lb.jobs.JobReused:
            raise lb.Refused("this press was already used for another act") from None
        return lb.Accepted(f"/api/status?job={call.key}")

    def status(call):
        found = JOBS.get(call.query["job"])
        return found.as_dict() if found else {"job": call.query["job"], "state": "unknown"}

- **One thread** runs the jobs, one at a time, in the order they came. It starts with the
  first job and stays for the process's life; a slow act never holds the page server's
  own threads.
- **A record** is kept per job id, in memory, for the page server's life: `running` from
  `submit`, then `done`, `failed` or `refused` with the act's own `value`. The last `keep`
  jobs that ended are kept, and every running one; after the server stops, none is, and
  a job it was running is abandoned.
- **A job id is submitted once.** A second `submit` of an id held here for the same act
  and `ident` gives its record and queues nothing; for another act or `ident` it raises
  `JobReused`.
- **The idle exit.** Each job holds the server's idle exit (the hold the page passes in,
  the base's `busy`) from `submit` until it ends, so a job waiting behind another holds
  it too, and the server never stops between a 202 and the act.

The work decides how its act ended: it returns `Ended(state, value)`, and while it runs
it may replace the record's value with `report(value)`, so the page can show each step as
it is taken. This module imports only the standard library: the page's handlers give it
the hold.
"""

from __future__ import annotations

import contextlib
import logging
import queue
import threading
from collections import OrderedDict
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from typing import Any

#: How many ended jobs are kept, the same count the base keeps of finished keys.
KEEP = 1024
#: The states a job ends in.
ENDED = ("done", "failed", "refused")
#: The states a job has.
STATES = ("running", *ENDED)
#: How long `close` waits for the jobs queued before it to end.
CLOSE_WAIT_S = 10.0
#: The busy hold's name.
HOLD = "act"

Report = Callable[[Mapping[str, Any]], None]


class JobReused(Exception):
    """A job id held here was submitted again for another act or another `ident`."""


def _copied(value: Any) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise TypeError(f"a job's value is a mapping, not {type(value).__name__}")
    return dict(value)


@dataclass(frozen=True)
class Ended:
    """How a job's work ended: `state` is `done`, `failed` or `refused` (nothing was
    changed), and `value` a mapping of the act's own, which the record then holds."""

    state: str
    value: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.state not in ENDED:
            raise ValueError(f"a job ends {', '.join(ENDED[:-1])} or {ENDED[-1]}, "
                             f"not {self.state!r}")
        object.__setattr__(self, "value", _copied(self.value))


@dataclass(frozen=True)
class Job:
    """One job's record: its `job` id, the `act`, the `ident` of what it acts on, its
    `state`, the `value` its work reported last or ended with, and `raised`, the class
    name of the exception that ended its work, else None."""

    job: str
    act: str
    ident: str | None
    state: str = "running"
    value: Mapping[str, Any] = field(default_factory=dict)
    raised: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {"job": self.job, "act": self.act, "ident": self.ident, "state": self.state,
                "value": dict(self.value), "raised": self.raised}


_STOP = object()


class Jobs:
    """The job thread and the records. `hold(name)` gives the context manager that holds
    the idle exit; `name` names the thread and the logger that gets an exception a job's
    work raised; `keep` is how many ended jobs are kept."""

    def __init__(self, hold: Callable[[str], contextlib.AbstractContextManager[Any]],
                 *, name: str, keep: int = KEEP):
        self._hold = hold
        self.name = name
        self.keep = keep
        self._log = logging.getLogger(name)
        self._lock = threading.Lock()
        self._jobs: OrderedDict[str, Job] = OrderedDict()
        self._queue: queue.SimpleQueue = queue.SimpleQueue()
        self._thread: threading.Thread | None = None

    def get(self, job: str) -> Job | None:
        """The record of `job`, or None when there is none here."""
        with self._lock:
            return self._jobs.get(job)

    def submit(self, job: str, act: str, ident: str | None,
               work: Callable[[Report], Ended], *, single: bool = False
               ) -> tuple[Job, bool]:
        """Record `job` as running and queue `work`; returns the record and True.

        When `job` is held here already for the same `act` and `ident`, returns its
        record and False and queues nothing; held for another act or `ident`, raises
        `JobReused`. With `single`, when a job of the same `act` still waits or runs,
        returns that job's record and False and queues nothing.

        `work(report)` runs on the job thread and returns `Ended(state, value)`.
        `report(value)` replaces the record's value while the work runs. Work that
        raises, or returns anything but an `Ended`, ends `failed` with the exception's
        class name in `raised`; the exception itself goes to the log only."""
        with self._lock:
            held = self._jobs.get(job)
            if held is not None:
                if held.act != act or held.ident != ident:
                    raise JobReused(job)
                return held, False
            if single:
                for other in self._jobs.values():
                    if other.act == act and other.state == "running":
                        return other, False
            record = Job(job, act, ident)
            hold = contextlib.ExitStack()
            hold.enter_context(self._hold(HOLD))
            self._jobs[job] = record
            self._queue.put((job, work, hold))
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, daemon=True,
                                                name=self.name)
                self._thread.start()
            self._trim()
        return record, True

    def close(self, wait_s: float = CLOSE_WAIT_S) -> None:
        """End the thread once the jobs queued before it have run, and wait for it to
        end. For tests, so that no job runs on into the next test: a page server's thread
        lasts its life, and nothing submitted after this runs. Raises `TimeoutError` when
        a job still runs after `wait_s`."""
        self._queue.put(_STOP)
        with self._lock:
            thread = self._thread
        if thread is None:
            return
        thread.join(wait_s)
        if thread.is_alive():
            raise TimeoutError(f"the jobs thread still runs a job {wait_s} s after close; "
                               "the job a test started never ended")

    def _trim(self) -> None:
        ended = [j for j, r in self._jobs.items() if r.state != "running"]
        for job in ended[:max(0, len(ended) - self.keep)]:
            del self._jobs[job]

    def _report(self, job: str, value: Mapping[str, Any]) -> None:
        copied = _copied(value)
        with self._lock:
            record = self._jobs.get(job)
            if record is not None and record.state == "running":
                self._jobs[job] = replace(record, value=copied)

    def _run(self) -> None:
        while True:
            item = self._queue.get()
            if item is _STOP:
                return
            job, work, hold = item
            try:
                ended = self._ended(job, work)
                with self._lock:
                    self._jobs[job] = replace(self._jobs[job], **ended)
                    self._trim()
            finally:
                hold.close()

    def _ended(self, job: str, work: Callable[[Report], Ended]) -> dict[str, Any]:
        try:
            ended = work(lambda value: self._report(job, value))
            if not isinstance(ended, Ended):
                raise TypeError(f"a job's work returns an Ended, not {type(ended).__name__}")
        except Exception as exc:  # noqa: BLE001 - the job's record says so, never the thread
            self._log.error("a page job raised (%s)", type(exc).__name__, exc_info=exc)
            return {"state": "failed", "raised": type(exc).__name__}
        return {"state": ended.state, "value": ended.value}


__all__ = [
    "CLOSE_WAIT_S",
    "ENDED",
    "Ended",
    "HOLD",
    "Job",
    "JobReused",
    "Jobs",
    "KEEP",
    "STATES",
]
