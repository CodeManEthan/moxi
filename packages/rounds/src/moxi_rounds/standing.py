"""Read where a round stands without recording work or sending a notice."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from fnmatch import fnmatchcase
from pathlib import Path

from moxi import modules, times

from . import log, queue_read, settings as own, state as states, steps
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
    if event is None or event["n"] <= state.started["n"] or not event.get("session"):
        return None
    alive = _alive(event, name, read)
    if alive is not None:
        return Claim(event, alive)
    now_at = datetime.fromisoformat(now)
    last_sign = _last_sign(state, round_dir, now_at)
    quiet = now_at - last_sign >= timedelta(minutes=3 * settings["go.look_minutes"])
    return Claim(event, alive, log.stamp(last_sign.timestamp()), quiet=quiet)


def of(state, name: str, round_dir: Path, *, settings=None, now: str | None = None,
       read: queue_read.Read | None = None) -> list[str]:
    """The lines about the go that show and the list read in common."""
    answers: list[str] = []
    if (state is None or state.status != states.OPEN or not state.started
            or steps.is_settled(state, steps.DESIGN)):
        return answers
    settings = own.load() if settings is None else settings
    now = log.stamp() if now is None else now
    read = queue_read.read(state.started["at"], launches=True) if read is None else read
    claim = claim_of(state, name, round_dir, steps.DESIGN, read, settings=settings, now=now)
    if claim is None or not claim.counts:
        words = "go given, nobody on it"
        if claim is not None and claim.last_sign:
            words += f" (last sign {times.moment(claim.last_sign)})"
        answers.append(words)
    elif claim.last_sign:
        at = datetime.fromisoformat(now) - datetime.fromisoformat(claim.last_sign)
        minutes = max(0, int(at.total_seconds() // 60))
        unit = "minute" if minutes == 1 else "minutes"
        answers.append(f"started, last sign {minutes} {unit} ago")
    else:
        answers.append(f"started, session {claim.event['session']} on it since "
                       f"{times.moment(claim.event['at'])}")
    return answers
