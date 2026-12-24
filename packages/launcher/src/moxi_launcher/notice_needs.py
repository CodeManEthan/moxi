"""Who a job's end notice needs: a lead, the queue's tender, or nobody.

Every notice the queue writes is classed when it is made (`queue_store.notice`). Most
sites have one class of their own; a job's end is classed here, by what the job settled
to, the first of these that matches:

1. a job carrying the round step `check` that ended `failed`: a lead;
2. `continuing`, `waiting` or `removed`: nobody;
3. `failed`, or refused before it ran, with no round step and a submitter that named
   itself (`queue.NOTIFY_GIVEN`): a lead, that name;
4. any other `failed` or refused job: the tender for a cause that isn't the work's
   (`NOT_THE_WORKS`, a command job carrying a round step that exits `TEMPFAIL`, a
   rate-limited turn or an outage), its re-queues spent, or a refusal before the run;
   for the work's fault, a lead when the job carries a round step, else the tender. A
   round job's failed end for a cause not its work's is a lead's too when rounds'
   `next_line` for its stage needs a lead or the operator, or names the ending job's own
   step (`round_failed`);
5. `done` with no round step: the tender with `--notify-on failed`, a lead when the
   submitter named itself, else nobody;
6. `done` with a round step: rounds' `next_line` for the job's stage says (`round_done`).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from moxi import exit as codes

from . import queue, queue_store, quota, round_step

#: rounds' read API interface that offers `next_line`.
NEXT_LINE_INTERFACE = 13
#: A notice's detail key: why it has its class where rounds could not say.
NEEDS_WHY = "needs_why"
#: The round step whose failed job always needs a lead.
CHECK = "check"
#: The end causes that are not the work's fault.
NOT_THE_WORKS = ("lost", quota.REASON)


@dataclass(frozen=True)
class RoundDone:
    """The class of a round job's `done` end: `needs`, the line rounds gave (None: none),
    and why it is a lead's where rounds could not say (None: rounds said)."""

    needs: str | None
    line: str | None = None
    why: str | None = None

    def extra(self) -> dict[str, Any]:
        """The notice detail this class adds."""
        return {NEEDS_WHY: self.why} if self.why else {}

    def text(self, text: str) -> str:
        """`text` with rounds' line as its last line."""
        return f"{text}\n{self.line}" if self.line else text


def step_of(job: queue_store.Job) -> Mapping[str, Any] | None:
    """`job`'s round step mark, or None when it carries none."""
    mark = job.settings.get(round_step.ROUND_STEP)
    return mark if isinstance(mark, Mapping) and mark.get("round") else None


def named_itself(job: queue_store.Job) -> bool:
    """Whether `job`'s submitter named itself to hear of its end (`--notify` given)."""
    return bool(job.settings.get(queue.NOTIFY_GIVEN)) and bool(job.notify)


def refused(job: queue_store.Job) -> str | None:
    """The class of `job`'s launch refused before it ran (rules 1, 3 and 4)."""
    return failed(job, "", refused=True)


def failed(job: queue_store.Job, cause: str, *, refused: bool = False,
           rate_limited: bool = False, outage: bool = False,
           status: int | None = None) -> str | None:
    """The class of `job` ended `failed` for `cause` (rules 1, 3 and 4); `refused` for a
    launch refused before it ran, `rate_limited` for a turn that failed rate-limited,
    `outage` for one that failed on an outage, and `status` a command's exit code."""
    mark = step_of(job)
    if mark is not None and mark.get("step") == CHECK:
        return queue_store.NEEDS_LEAD
    if mark is None and named_itself(job):
        return queue_store.NEEDS_LEAD
    not_works = (refused or rate_limited or outage or cause in NOT_THE_WORKS
                 or (job.is_command and mark is not None and status == codes.TEMPFAIL))
    if mark is not None and not not_works:
        return queue_store.NEEDS_LEAD
    return queue_store.NEEDS_TENDER


def done(job: queue_store.Job) -> str | None:
    """The class of `job` ended `done` with no round step (rule 5)."""
    if job.settings.get(queue.NOTIFY_ON) in queue.NOTIFY_ON_VALUES:
        return queue_store.NEEDS_TENDER
    return queue_store.NEEDS_LEAD if named_itself(job) else queue_store.NEEDS_NOTHING


def ended(job: queue_store.Job, state: str, cause: str, *, rate_limited: bool = False,
          outage: bool = False, status: int | None = None, api: Any = ...) -> RoundDone:
    """The class of `job`'s end notice as it settles to `state` for `cause`, with
    rounds' line for a round job's `done` end, and for its `failed` end for a cause not
    its work's; `api` is rounds' read API at `NEXT_LINE_INTERFACE` (None: none), found
    as installed when left out."""
    if state == "failed":
        needs = failed(job, cause, rate_limited=rate_limited, outage=outage, status=status)
        if needs == queue_store.NEEDS_TENDER and step_of(job) is not None:
            return round_failed(job, api)
        return RoundDone(needs)
    if state != "done":
        return RoundDone(queue_store.NEEDS_NOTHING)
    if step_of(job) is None:
        return RoundDone(done(job))
    return round_done(job, api)


def round_done(job: queue_store.Job, api: Any = ...) -> RoundDone:
    """The class of the round job `job`'s `done` end, by `next_line` for its stage (rule
    6): `none` is nobody, anything else a lead, with the line. Rounds not installed, not
    offering `next_line`, or raising is a lead with the reason and no line. A `none` for
    the ending job's own step is a lead: the job still reads open as it settles, so its
    own run would carry the step."""
    mark = step_of(job) or {}
    if api is ...:
        api, why = rounds_api()
    else:
        why = "rounds is not installed" if api is None else None
    if api is None:
        return RoundDone(queue_store.NEEDS_LEAD, why=why)
    try:
        said = api.next_line(str(mark["round"]), mark.get("stage"))
        needs, line = said.get("needs"), str(said.get("line") or "") or None
    except Exception as exc:  # noqa: BLE001 -- unread, the lead hears of it
        words = str(exc).strip() or type(exc).__name__
        return RoundDone(queue_store.NEEDS_LEAD, why=f"rounds' next_line failed: {words}")
    if needs == "none" and said.get("step") == mark.get("step"):
        return RoundDone(queue_store.NEEDS_LEAD, line,
                         why="its own step reads carried while it ends")
    if needs == "none":
        return RoundDone(queue_store.NEEDS_NOTHING, line)
    return RoundDone(queue_store.NEEDS_LEAD, line)


def round_failed(job: queue_store.Job, api: Any = ...) -> RoundDone:
    """The class of the round job `job`'s `failed` end for a cause not its work's (rule
    4): the tender, made a lead's, with rounds' line, when `next_line` for its stage
    needs a lead or the operator, or names the ending job's own step, which nothing
    carries once it has failed. Rounds not installed, not offering `next_line`, or
    raising leaves the tender's, with the reason."""
    mark = step_of(job) or {}
    if api is ...:
        api, why = rounds_api()
    else:
        why = "rounds is not installed" if api is None else None
    if api is None:
        return RoundDone(queue_store.NEEDS_TENDER, why=why)
    try:
        said = api.next_line(str(mark["round"]), mark.get("stage"))
        needs, line = said.get("needs"), str(said.get("line") or "") or None
    except Exception as exc:  # noqa: BLE001 -- unread, the tender hears of it
        words = str(exc).strip() or type(exc).__name__
        return RoundDone(queue_store.NEEDS_TENDER, why=f"rounds' next_line failed: {words}")
    if needs in ("lead", "operator") or (needs == "none"
                                         and said.get("step") == mark.get("step")):
        return RoundDone(queue_store.NEEDS_LEAD, line)
    return RoundDone(queue_store.NEEDS_TENDER, line)


def rounds_api() -> tuple[Any | None, str | None]:
    """rounds' read API at `NEXT_LINE_INTERFACE`, or None with why: rounds not
    installed, or loading without that interface."""
    from moxi import modules

    if not modules.available("rounds"):
        return None, "rounds is not installed"
    found = modules.load("rounds", interface=NEXT_LINE_INTERFACE)
    if found.ok:
        return found.api, None
    said = getattr(found, "reason", "") or getattr(found, "state", "")
    return None, f"rounds does not offer next_line (interface {NEXT_LINE_INTERFACE}): {said}"


__all__ = [
    "CHECK",
    "NEEDS_WHY",
    "NEXT_LINE_INTERFACE",
    "NOT_THE_WORKS",
    "RoundDone",
    "done",
    "ended",
    "failed",
    "named_itself",
    "refused",
    "round_done",
    "round_failed",
    "rounds_api",
    "step_of",
]
