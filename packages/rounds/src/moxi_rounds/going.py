"""Give a round its go and ask for the worker for its design."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from moxi import config, files, modules, times
from moxi.paths import Layout

from . import acts, folders, ideas, log, queue_read, step_workers, steps, write
from . import settings as own
from .errors import BadArgument, Refused, RoundsError, UnfencedTest, Unmet

DESIGN = steps.DESIGN
TRY = "go.tried"
RUNNING = frozenset({
    "continuing",
    "launching",
    "running",
})
BRIEF = "brief-design.md"


@dataclass(frozen=True)
class Queue:
    """The launcher's queue switch and whether a draft lane takes work."""

    reason: str | None = None
    enabled: bool = True


def _launcher_command(*args):
    return subprocess.run(
        [sys.executable, "-P", "-m", "moxi", "launcher", *args, "--json"],
        capture_output=True, text=True, timeout=10, check=True)


def queue_access() -> Queue:
    """Read the launcher's switch and the draft lanes from its preset listing."""
    if not modules.available("launcher"):
        return Queue(queue_read.NOT_INSTALLED_WORDS, enabled=False)
    try:
        found = modules.load("launcher")
        schema = config.schema_for(found)
        if schema is None:
            return Queue("the queue's settings can't be read", enabled=False)
        if not config.load("launcher", schema)["queue.enabled"]:
            return Queue("the queue is off", enabled=False)
        found = json.loads(_launcher_command("presets", "list").stdout)
        lanes = found["rotation"]
        if any(row["in_rotation"] and (row["accepts"] is None or "draft" in row["accepts"])
               for row in lanes):
            return Queue()
        return Queue("no queue lane takes design work")
    except (OSError, ValueError, KeyError, TypeError, config.ConfigError,
            subprocess.SubprocessError):
        return Queue("the queue's lanes can't be read")


@contextmanager
def _take_here(name: str, *, here: bool, wait_s: float):
    """Keep the launcher tick from taking the queued mark during a handover."""
    if not here or not modules.available("launcher"):
        yield
        return
    tick_lock = Layout("launcher").state_dir() / "queue.lock"
    try:
        with files.lock(tick_lock, timeout_s=wait_s):
            yield
    except files.LockTimeout:
        raise Refused([Unmet("the launcher is taking queued work now",
                             f"run moxi rounds go {name} --here again")]) from None


def _remove_waiting(name: str, job: str) -> None:
    try:
        _launcher_command("queue", "remove", job)
    except (OSError, subprocess.SubprocessError):
        raise Refused([Unmet(f"the waiting job {job} could not be taken out of the queue",
                             f"moxi launcher queue show {job}, then run moxi rounds go "
                             f"{name} --here")]) from None


def jobs_of(read: queue_read.Read, name: str, step: str) -> tuple:
    """The jobs the launcher tied to this round's step, in added order."""
    return tuple(job for job in read.jobs
                 if queue_read.field(job, "round") == name
                 and not queue_read.field(job, "stage")
                 and queue_read.field(job, "step") == step)


def last_try(state, step: str) -> Mapping:
    return next((event for event in reversed(state.history)
                 if event["type"] == TRY and event["step"] == step), {})


def mark_of(state, step: str):
    return next((mark for mark in step_workers.of_round(state)
                 if mark.stage is None and mark.step == step and mark.queued), None)


def tried(step: str, how: str, *, number: int, said: str | None = None,
          job: str | None = None) -> write.Entry:
    fields = {"step": step, "number": number, "how": how}
    if said is not None:
        fields["said"] = said
    if job is not None:
        fields["job"] = job
    return write.Entry(TRY, fields)


def worker_mark(state, step: str, *, brief: Path | None = None) -> write.Entry:
    """The round-step mark consumed by launcher pull and cleared at a handover."""
    return write.Entry(step_workers.EVENT, {
        "step": step, "stage": None, "role": step_workers.role_of(state.steps, step),
        "worker": None, "queued": brief is not None,
        "brief": None if brief is None else brief.name,
        "brief_sha256": None if brief is None else hashlib.sha256(brief.read_bytes()).hexdigest(),
        "harness": None})


def brief_for(state, name: str, round_dir: Path, step: str, *, fresh: bool,
              register=None, previous: str | None = None) -> Path:
    """Write the designer's brief from the round record, with a fresh path on a retry."""
    path = round_dir / (f"brief-design-{acts.new_act()}.md" if fresh else BRIEF)
    first = f"First command: `moxi rounds claim {name} --step {step}`."
    lines = [first, "", f"# {state.description}", "",
             "## Go", "", str(state.started["said"]), "",
             f"Record: {state.started['record']}", ""]
    if previous:
        lines.extend(["## Previous try", "", previous, ""])
    if state.notes:
        lines.extend(["## Notes", ""])
        for note in state.notes:
            lines.extend([str(note["said"]), "", f"Record: {note['record']}", ""])
            for key, label in (("asked", "Asked"), ("so_far", "So far"), ("next", "Next")):
                if note.get(key):
                    lines.extend([f"{label}: {note[key]}", ""])
    inherited = (() if register is None else
                 tuple(one for one in register.rulings if one.id in state.inherits))
    rulings = (*inherited, *state.rulings)
    if rulings:
        lines.extend(["## Rulings", ""])
        for ruling in rulings:
            lines.append(f"- {ruling.id}: {ruling.text} ({ruling.record})")
        lines.append("")
    open_questions = [one for one in state.questions if one.state == "open"]
    if open_questions:
        lines.extend(["## Open questions", ""])
        for question in open_questions:
            lines.append(f"- {question.id}: {question.text}")
        lines.append("")
    lines.extend([
        "## Design", "",
        f"Read what the step requires with `moxi rounds next {name}`.",
        f"Read the design schema with `moxi rounds next {name} --schema design`.",
        "Write the design in the round's folder. Cover the rulings, the decisions that",
        "still need the person's answer, and the builds that deliver the work.",
        f"Fold your design with `moxi rounds fold {name}`.", "",
    ])
    files.atomic_write(path, "\n".join(lines))
    return path


def claim_of(state, step: str, read: queue_read.Read):
    """The newest claim of the step, if made since the go and still live."""
    claim = next((event for event in reversed(state.history)
                  if event["type"] == "step.claimed" and event["step"] == step), None)
    if (claim is None or claim["n"] <= state.started["n"] or not claim.get("session")):
        return None
    launch = claim.get("launch")
    if launch and any(queue_read.field(row, "request_id") == launch
                      for row in read.launches):
        return claim
    api = modules.load("launcher", interface=5)
    try:
        if api.ok and api.api.alive(claim["session"]) is True:
            return claim
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 -- an unread launcher cannot vouch for the claim
        pass
    return None


def _origin(caller: acts.Caller, chat: str | None) -> dict:
    found = modules.load("comms", interface=8)
    identity = None
    if caller.session and not chat and found.ok:
        identity = found.api.caller_identity()
    return {key: value for key, value in (
        ("session", caller.session), ("identity", identity), ("chat", chat)) if value}


def queued_line(name: str) -> str:
    return ("Go is recorded, not started yet. I look every minute; ask again with "
            f"moxi rounds show {name}.")


def _no_queue(name: str, reason: str) -> str:
    return ("Go is recorded, and nothing on this computer can start it by itself "
            f"({reason}). Take it here: moxi rounds go {name} --here")


def held_line(job, job_id: str) -> str:
    reason = queue_read.field(job, "reason") or "no reason recorded"
    by = queue_read.field(job, "held_by")
    return f"Job {job_id} is held {f'by {by}' if by else 'in the queue'}. Reason: {reason}."


@dataclass(frozen=True)
class Result:
    lines: tuple[str, ...]
    failed: tuple = ()


def go(name: str, *, words_: ideas.Words | None, by: str, here: bool = False,
       description: str | None = None, checklist=None, broken: str | None = None,
       proof: str | None = None, caller: acts.Caller | None = None,
       chat: str | None = None, settings=None, wait_s: float = write.WAIT_S,
       at: str | None = None) -> Result:
    """Record the go and ask the queue or claim from the calling session."""
    if caller is None:
        caller = acts.caller()
    if here and not caller.has_session:
        raise BadArgument("--here needs a session above this command",
                          f"run moxi rounds go {name} --here from the session that takes it")
    project, slug = folders.split(name)
    settings = own.load() if settings is None else settings
    home = folders.home(project, settings)
    name = f"{home.project}/{slug}"
    round_dir = home.round_dir(slug)
    origin = _origin(caller, chat)
    lines: list[str] = []
    claimed: str | None = None

    def request(view):
        nonlocal claimed
        state = view.state
        current = steps.current(state, name=name, register=view.project_state)
        if current is None or current.step != DESIGN:
            lines.append(f"Go is recorded: {name}. Next: moxi rounds next {name}")
            return []
        read = queue_read.read(state.started["at"], launches=True)
        claim = claim_of(state, DESIGN, read)
        if claim is not None:
            if here and claim["session"] == caller.session:
                lines.append(f"Started: {state.description}. A session is on it.")
            else:
                lines.append(f"Started: {state.description}. Session {claim['session']} is "
                             f"on it since {times.moment(claim['at'])}.")
            return []

        jobs = jobs_of(read, name, DESIGN)
        live_jobs = [row for row in reversed(jobs) if queue_read.is_open(row)]
        job = next((row for row in live_jobs if queue_read.field(row, "state") in RUNNING),
                   live_jobs[0] if live_jobs else None)
        job_id = queue_read.field(job, "job_id")
        job_state = queue_read.field(job, "state")
        mark = mark_of(state, DESIGN)
        access = queue_access() if not here else None
        if job_state in RUNNING:
            line = f"Queue job {job_id} is running. Its session has yet to claim the design."
            if here:
                raise Refused([Unmet(line, f"moxi launcher queue show {job_id}")])
            lines.append(line)
            return []
        if job_state == "held":
            line = held_line(job, job_id)
            fix = f"moxi launcher queue release {job_id}"
            if here:
                raise Refused([Unmet(line, fix)])
            lines.append(f"{line} To lift the hold: {fix}")
            return []
        if job_state == "waiting" and not here:
            reason = access.reason if not access.enabled else queue_read.field(job, "reason")
            line = f"Queue job {job_id} waits for a free place or its usage limit."
            if reason:
                line = f"Queue job {job_id} is waiting. {reason}."
            if not access.enabled:
                line += f" Take it here: moxi rounds go {name} --here"
            lines.append(line)
            return []
        if not here and mark and not jobs and access.reason is None:
            lines.append(queued_line(name))
            return []
        if read.how == queue_read.UNREADABLE:
            if here:
                raise Refused([Unmet(read.reason, f"moxi rounds show {name}")])
            lines.append(_no_queue(name, read.reason))
            return []
        prior = last_try(state, DESIGN)
        again = bool(view.events and any(e["type"] == "round.started" for e in view.events))
        brief = brief_for(state, name, round_dir, DESIGN, register=view.project_state,
                          fresh=bool(again and ((round_dir / BRIEF).exists() or prior)))
        said = words_.said if again and words_ is not None else None
        if here:
            if job_state == "waiting":
                _remove_waiting(name, job_id)
            claimed = acts.new_act()
            fields = {"step": DESIGN, "role": step_workers.role_of(state.steps, DESIGN),
                      "session": caller.session, "harness": caller.harness,
                      "sole": caller.sole, "act": claimed}
            launch = acts.launch_id()
            if launch is not None:
                fields["launch"] = launch
            lines.append(f"Started: {state.description}. A session is on it.")
            return [worker_mark(state, DESIGN), tried(DESIGN, "here", number=1, said=said,
                                                       job=job_id),
                    write.Entry("step.claimed", fields)]
        if access.reason is not None:
            lines.append(_no_queue(name, access.reason))
            return [tried(DESIGN, "none", number=1, said=said)]
        lines.append(queued_line(name))
        return [worker_mark(state, DESIGN, brief=brief),
                tried(DESIGN, "queue", number=1, said=said)]

    try:
        with _take_here(name, here=here, wait_s=wait_s):
            result = ideas.go(name, words_=words_, by=by, checklist=checklist,
                              broken=broken, proof=proof, description=description,
                              request=request, origin=origin, settings=settings,
                              wait_s=wait_s, at=at)
    except OSError as exc:
        raise RoundsError(str(exc), f"moxi rounds show {name}") from exc
    if claimed is not None:
        acts.start_settler(name=name, stage=None, build=None, step=DESIGN,
                           act=claimed, verb="go", caller_=caller)
        lines.append(acts.act_line("Claim recorded", claimed))
    return Result(tuple(lines), result.failed)
