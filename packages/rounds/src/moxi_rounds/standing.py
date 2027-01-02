"""Read where a round stands without recording work or sending a notice."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from fnmatch import fnmatchcase
from pathlib import Path

from moxi import modules, times

from . import going, log, queue_read, settings as own, state as states, step_workers, steps
from .errors import UnfencedTest

# Rounds writes these itself. Their timestamps say nothing about the worker.
_ROUNDS_FILES = (
    ".*",
    "base-*.md",
    "brief-*.md",
    "questions.md",
    "retro.md",
    "round-note.md",
    "round.jsonl",
    "rulings.md",
    "shots-*.json",
)


@dataclass(frozen=True)
class Claim:
    event: Mapping
    alive: bool | None
    last_sign: str | None = None
    quiet: bool = False

    @property
    def counts(self) -> bool:
        return self.alive is True or (self.alive is None and not self.quiet)


def _last_sign(state, round_dir: Path, now: datetime) -> datetime:
    found = max(datetime.fromisoformat(event["at"]) for event in state.history
                if event["type"] not in {"go.told", "go.tried", "step.worker"})
    try:
        files = list(round_dir.iterdir())
    except OSError:
        return found
    for path in files:
        if any(fnmatchcase(path.name, pattern) for pattern in _ROUNDS_FILES):
            continue
        try:
            if path.is_file():
                at = datetime.fromtimestamp(path.stat().st_mtime, tz=now.tzinfo)
                if at <= now:
                    found = max(found, at)
        except OSError:
            continue
    return found


def _alive(event: Mapping, name: str, read: queue_read.Read) -> bool | None:
    launch, session = event.get("launch"), event["session"]
    if launch:
        for row in read.launches:
            if queue_read.field(row, "request_id") == launch:
                return (queue_read.field(row, "live") is True
                        and queue_read.field(row, "session_id") == session)
        if any(queue_read.tied(job, name=name, stage=None, step=event["step"])
               and launch in (queue_read.field(job, "run_ids") or ()) for job in read.jobs):
            return False
    found = modules.load("launcher", interface=5)
    try:
        if found.ok:
            return found.api.alive(session)
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 -- an unread launcher cannot vouch for the claim
        pass
    return None


def claim_of(state, name: str, round_dir: Path, step: str, read: queue_read.Read, *,
             settings, now: str) -> Claim | None:
    """The latest claim after the go, with the launcher's answer or its last sign."""
    event = next((row for row in reversed(state.history)
                  if row["type"] == "step.claimed" and row["step"] == step), None)
    asked = going.last_try(state, step)
    if (event is None or event["n"] <= max(state.started["n"], asked.get("n", 0))
            or not event.get("session")):
        return None
    alive = _alive(event, name, read)
    if alive is not None:
        return Claim(event, alive)
    now_at = datetime.fromisoformat(now)
    last_sign = _last_sign(state, round_dir, now_at)
    quiet = now_at - last_sign >= timedelta(minutes=3 * settings["go.look_minutes"])
    return Claim(event, alive, log.stamp(last_sign.timestamp()), quiet=quiet)


def holder_of(state, name: str, round_dir: Path, step: str, read: queue_read.Read, *,
              settings, now: str) -> str | None:
    """Who or what holds `step` of the round, in words, or None for nobody: a claim
    that counts (`claim_of`), an open queue job (`going.open_job`), a mark a person
    set by hand naming its worker, or a queued mark whose job has not ended. A queued
    mark whose job ended, or that a claim, a fold or a verdict has since taken up,
    holds nothing: a mark never outlives its job."""
    claim = claim_of(state, name, round_dir, step, read, settings=settings, now=now)
    result_n = max([*(one.n or 0 for one in state.verdicts),
                    *(one.event or 0 for one in state.versions)], default=0)
    if claim is not None and (claim.event.get("n") or 0) < result_n:
        claim = None
    if claim is not None and claim.counts:
        return f"session {claim.event['session']} is on it"
    jobs = going.jobs_of(read, name, step)
    job = going.open_job(jobs)
    if job is not None:
        return f"job {queue_read.field(job, 'job_id')} carries it"
    mark = next((one for one in step_workers.of_round(state)
                 if one.stage is None and one.step == step), None)
    if mark is None:
        return None
    if mark.worker:
        return f"it is marked for {mark.worker}"
    if not mark.queued:
        return None
    since = mark.at or (state.started["at"] if state.started else None)
    if since and going.ended_job(jobs, since,
                                  previous=going.last_try(state, step).get("job")):
        return None
    if mark.n is not None:
        if any(event.get("type") == "step.claimed" and event.get("step") == step
               and (event.get("n") or 0) > mark.n for event in state.history):
            return None
        if any((one.event or 0) > mark.n for one in state.versions):
            return None
        if any((one.n or 0) > mark.n for one in state.verdicts):
            return None
    return "it is marked for the queue"


def follows(state) -> bool:
    """Whether the go's design still needs a result."""
    return (state is not None and state.status == states.OPEN and bool(state.started)
            and steps.one(state, steps.DESIGN) is not None
            and not steps.is_settled(state, steps.DESIGN))


@dataclass(frozen=True)
class Work:
    kind: str
    line: str
    claim: Claim | None = None
    job: object = None
    since: str | None = None


def request_number(state) -> int:
    asked = going.last_try(state, steps.DESIGN)
    return asked["number"] if asked.get("how") in {"queue", "here"} else 0


def request_event(state) -> int:
    return going.last_try(state, steps.DESIGN).get("n", state.started["n"])


def notices(state):
    """The notices since the latest request for a designer."""
    after = request_event(state)
    return [one for one in state.history if one["n"] > after and one["type"] == "go.told"]


def stuck(state, name: str, round_dir: Path, *, settings, now: str) -> dict | None:
    """The newest notice owed to the person while the design has no live claim."""
    if not follows(state):
        return None
    entry = next((one for one in reversed(notices(state))
                  if one["what"] == "stuck" and one.get("to") == []), None)
    if entry is None:
        return None
    read = queue_read.read(state.started["at"], launches=True)
    claim = claim_of(state, name, round_dir, steps.DESIGN, read, settings=settings, now=now)
    if claim is not None and claim.counts:
        return None
    return {"round": name, "text": entry["message"], "at": entry["at"]}


def _claim_line(claim: Claim, now: str) -> str:
    if claim.last_sign:
        elapsed = datetime.fromisoformat(now) - datetime.fromisoformat(claim.last_sign)
        minutes = max(0, int(elapsed.total_seconds() // 60))
        unit = "minute" if minutes == 1 else "minutes"
        return f"started, last sign {minutes} {unit} ago"
    return (f"started, session {claim.event['session']} on it since "
            f"{times.moment(claim.event['at'])}")


def _running_since(job, read: queue_read.Read) -> str | None:
    runs = queue_read.field(job, "run_ids") or ()
    if not runs:
        return None
    return next((queue_read.field(row, "created_at") for row in read.launches
                 if queue_read.field(row, "request_id") == runs[-1]), None)


def work_of(state, name: str, round_dir: Path, read: queue_read.Read, *,
            settings, now: str, access: going.Queue | None = None) -> Work:
    """Read the holder, or why the design still needs one."""
    claim = claim_of(state, name, round_dir, steps.DESIGN, read, settings=settings, now=now)
    if claim is not None and claim.counts:
        return Work("started", _claim_line(claim, now), claim=claim)
    if claim is not None and claim.quiet and claim.last_sign:
        return Work("quiet", "go given, nobody on it "
                    f"(last sign {times.moment(claim.last_sign)})", claim=claim)

    jobs = going.jobs_of(read, name, steps.DESIGN)
    opened = going.open_job(jobs)
    job_id = queue_read.field(opened, "job_id")
    job_state = queue_read.field(opened, "state")
    if job_state in going.RUNNING:
        return Work("running", f"not started yet, job {job_id} runs and has yet to claim "
                    "the design", job=opened, since=_running_since(opened, read))
    if job_state == "held":
        return Work("held", going.held_line(opened, job_id)
                    + f" To lift the hold: moxi launcher queue release {job_id}", job=opened)

    access = going.queue_access() if access is None else access
    if read.how == queue_read.UNREADABLE:
        return Work("unreadable", f"go given, {read.reason}")
    if access.reason:
        return Work("unavailable", f"not started yet, {access.reason}. "
                    f"Take it here: moxi rounds go {name} --here", job=opened, claim=claim)

    mark = going.mark_of(state, steps.DESIGN)
    asked = going.last_try(state, steps.DESIGN)
    since = (mark.at if mark else None) or asked.get("at") or state.started["at"]
    if opened is not None:
        return Work("waiting", "not started yet, every lane is busy", job=opened, since=since)

    ended = going.ended_job(jobs, since, previous=asked.get("job"))
    if ended is not None:
        job_id = queue_read.field(ended, "job_id")
        job_state = queue_read.field(ended, "state")
        reason = queue_read.field(ended, "reason")
        line = f"job {job_id} {job_state} without a design"
        return Work("ended", line + (f" ({reason})" if reason else ""), job=ended, claim=claim)
    if claim is not None:
        return Work("dead", "go given, nobody on it (the design session ended)", claim=claim)
    if mark is not None:
        return Work("queued", "not started yet, the design is marked for the queue",
                    since=since)
    return Work("unasked", "go given, nobody on it")


def of(state, name: str, round_dir: Path, *, settings=None, now: str | None = None,
       read: queue_read.Read | None = None) -> list[str]:
    """The lines about the go that show and the list read in common: who is on the
    design while it is being designed, and, once a design stands, whether it is
    to be checked, was sent back, or stands checked."""
    answers: list[str] = []
    if state is None or state.status != states.OPEN or not state.started:
        return answers
    if follows(state):
        settings = own.load() if settings is None else settings
        now = log.stamp() if now is None else now
        read = queue_read.read(state.started["at"], launches=True) if read is None else read
        answers.append(work_of(state, name, round_dir, read, settings=settings, now=now).line)
        return answers
    from . import report_block

    verdicts = [one for one in state.verdicts if one.kind == report_block.DESIGN]
    current = state.versions[-1].n if state.versions else None
    newest = verdicts[-1] if verdicts else None
    settings = own.load() if settings is None else settings
    now = log.stamp() if now is None else now
    if read is None:
        read = queue_read.read(state.started["at"], launches=True)
    if (newest is not None and newest.verdict == report_block.FOLD_FIRST
            and newest.design == current):
        held = holder_of(state, name, round_dir, steps.DESIGN, read,
                         settings=settings, now=now)
        answers.append("the check sent the design back"
                       if held is None else f"the check sent the design back, {held}")
        return answers
    verify = steps.one(state, steps.VERIFIES)
    if verify is not None and verify.state == steps.READY:
        held = holder_of(state, name, round_dir, steps.VERIFIES, read,
                         settings=settings, now=now)
        answers.append("design to be checked, nobody on it"
                       if held is None else f"design to be checked, {held}")
    elif verify is not None and verify.settled:
        answers.append("design checked")
    return answers
