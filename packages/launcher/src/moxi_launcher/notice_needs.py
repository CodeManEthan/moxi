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

A round job's end notice is held from its end write until the tick records the drive of
its round (`queue_store.DRIVE_OWED`). It is written with its site's class and no rounds
read (`site`), and classed again at its release (`released`), once the job reads ended to
rounds: a `done` end by `next_line` alone (`none` is nobody, anything else a lead); a
`failed` end a lead's where its site's class is, where `next_line` needs a lead or the
operator, or where it can't be read, else its site's class; any other end, and a notice
that keeps its site's class (`queue_store.KEEPS_CLASS`), keeps it. The run's end notice
gets `next_line`'s line. A release that can't wait for the drive (`given_up`) makes every
held notice a lead's, with the reason.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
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


def site(job: queue_store.Job, state: str, cause: str, *, rate_limited: bool = False,
         outage: bool = False, status: int | None = None) -> RoundDone:
    """The class a round job's end notice is written with as it settles to `state` for
    `cause`, read from the job alone and held until its release (`released`): `failed`
    by rules 1 and 4 without rounds, `done` a lead until the release says, any other end
    nobody."""
    if state == "failed":
        return RoundDone(failed(job, cause, rate_limited=rate_limited, outage=outage,
                                status=status))
    if state == "done":
        return RoundDone(queue_store.NEEDS_LEAD)
    return RoundDone(queue_store.NEEDS_NOTHING)


@dataclass(frozen=True)
class Said:
    """What rounds' `next_line` said for a round job's stage at its release: `needs` and
    `line` (None: none), or why it could not be read (`why`)."""

    needs: str | None = None
    line: str | None = None
    why: str | None = None


def next_said(job: queue_store.Job, api: Any, why: str | None = None) -> Said:
    """`next_line` for `job`'s stage from rounds' read API `api` (None: none, for `why`)."""
    mark = step_of(job) or {}
    if api is None:
        return Said(why=why or "rounds is not installed")
    try:
        said = api.next_line(str(mark["round"]), mark.get("stage"))
        return Said(said.get("needs"), str(said.get("line") or "") or None)
    except Exception as exc:  # noqa: BLE001 -- unread, the lead hears of it
        words = str(exc).strip() or type(exc).__name__
        return Said(why=f"rounds' next_line failed: {words}")


def released(event: Any, said: Said, behind: Sequence[str] = ()) -> dict[str, Any]:
    """What a held notice `event` of a round job's end is laid over with at its release,
    by `said` (`next_said`): the run's end notice (`queue_store.DRIVE_END`) classed again
    with the line added; any other keeps its site's class. A failed end made a lead's
    adds `behind`, the notify names of the chains held behind the job."""
    end = event.detail.get(queue_store.DRIVE_END)
    if end is None:
        return {}
    site_needs = event.detail.get(queue_store.NEEDS)
    needs = site_needs
    if end == "done":
        needs = queue_store.NEEDS_NOTHING if said.needs == "none" else queue_store.NEEDS_LEAD
    elif end == "failed" and (site_needs == queue_store.NEEDS_LEAD or said.why
                              or said.needs in ("lead", "operator")):
        needs = queue_store.NEEDS_LEAD
    laid: dict[str, Any] = {queue_store.NEEDS: needs}
    text = str(event.detail.get("text") or "")
    if said.line:
        laid["text"] = f"{text}\n{said.line}" if text else said.line
    if said.why and needs == queue_store.NEEDS_LEAD:
        laid[NEEDS_WHY] = said.why
    if end == "failed" and needs == queue_store.NEEDS_LEAD \
            and site_needs != queue_store.NEEDS_LEAD:
        to = [str(name) for name in event.detail.get("to") or []]
        laid["to"] = [*to, *(name for name in dict.fromkeys(behind) if name not in to)]
    return laid


def given_up(why: str) -> dict[str, Any]:
    """What every held notice is laid over with at a release that can't wait for the
    drive: a lead's, with `why`."""
    return {queue_store.NEEDS: queue_store.NEEDS_LEAD, NEEDS_WHY: why}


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
    "Said",
    "done",
    "ended",
    "failed",
    "given_up",
    "named_itself",
    "next_said",
    "refused",
    "released",
    "round_done",
    "round_failed",
    "rounds_api",
    "site",
    "step_of",
]
