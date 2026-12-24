"""The driver: rounds does by itself the steps of a round that are decided from records
alone, through the verbs that own them, and leaves every judgment to a person.

**The rows.** For each group `moxi rounds next` gives a round, the first row whose step
matches and whose conditions all hold acts; none matching does nothing.

| Row | Step in `next` | Act | Switch |
|---|---|---|---|
| 1 | `commission` ready | the self-start (`starting`): commission, queue the brief given ahead, tell the lead | `start_when_ready` |
| 3 | `verify-build` ready, no build verdict | with the newest hand-in at the tip reading `state: done`: `brief --role check`, then `mark --step verify-build --queued` | `drive` |
| 4 | `fix` ready | below `drive_fix_passes` fix passes, on a stage that declared no slices: `brief --role fix --report R --goes fix`, then `mark --step fix --queued` | `drive` |
| 5 | `verify-build` ready with a build verdict | `brief --role check --report R` (the newest verdict's report), then `mark --step verify-build --queued` | `drive` |
| 6 | `finish` ready | the repo's merge queue not paused: `mark --step finish --queued`, with no brief: the queue runs `land_command` | `land_command` |

Rows 3 to 6 also need the stage in the plan and not on hold, the queue read (a launcher
that is not installed, too old, busy or in error leaves them all declined), and the
step free: no open queue job carries it, its newest worker record is nobody's or the
driver's, and no claim of the build since its commission holds it. The driver writes no build
brief, records no verdict, ruling, switch, skip or drop, and gives no harness, level or
place: the queue's config routes the jobs it adds.

**Which claims hold.** A claim holds the driver off until the queue run that made it has
ended: a `build.claimed` stops holding once a `drive.ended` of its stage, written after
it, carries the same `launch` (the launcher's request id of the run). A claim or an end
with no `launch` matches nothing, so every other claim holds: a person's, a lead's, one
from a queue job that carries no step of the stage, and one whose run has not ended. A
claim stops holding a step once a `--worker none` mark of that step, by anyone but the
driver, is written after it; the other steps it still holds.

**The tip guard.** Each act is keyed `(stage, step, tip)`, the tip as `next` reads it,
with the target's head the drift was read against added for a drift re-check of a
`publishable` verdict. A key is spent, since the newest freeing mark of that stage and
step, by the driver's own `drive.did` that queued at it, by a `drive.ended` at it in
state `done`, `failed` or `removed`, or, for `verify-build`, by a build verdict at that
tip. A spent key declines and tells nothing. The freeing mark is `moxi rounds mark
ROUND B<n> --step STEP --worker none`, written by anyone but the driver.

**What it writes.** Each act through its own verb, then one `drive.did` `{row, stage,
step, act, brief, key, result, code}`; every event under the actor `driver`. A refused
verb is recorded with `result` `refused` and its code, and the lead is told once, keyed
`("drive", round, stage, step, code)`; so are row 4's `slices` and `fix-passes` and a
queue with no launcher installed.

**How it is woken.** After a finish (`after_finish`, row 1 as the self-start did, then
the rows for each round it touched), after a verb that records a verdict, a hand-in, a
ruling, a skip or a drop (`after_writes`), at each pass of the round notice timer
(`notices_pass`, which runs the self-start as before and then the sweep), by the
launcher's `drive_due` with the queue jobs that ended, and by hand with `moxi rounds
drive`. The sweep adds every open round of a project with a switch on to the due set,
`drive-due.json` in rounds' state folder, at most every `drive.sweep_minutes`; each call
drives up to `drive.per_tick` rounds from it. A round another process drives (its lock,
`drive-<project>-<slug>.lock`, tried without waiting) is put back in the set.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path

from moxi import files

from . import (briefing, builds, checking, findings, fix_step, folders, hand_in, leads,
               log, next_step, paths, queue_file, queue_read, report_block, showing,
               stages, starting, step_workers, steps, telling, write)
from . import settings as own
from . import state as states
from .errors import BadArgument, NoRound, Refused, RoundsError, UnfencedTest, Unmet

#: The actor of every act and event the driver writes.
ACTOR = "driver"
#: The project's switch of rows 3 to 5.
SETTING = "drive"
#: How many fix passes a build gets from the driver before the lead is told.
FIX_PASSES = "drive_fix_passes"
#: Row 6's command, argv words; empty, the driver never lands.
LAND_COMMAND = "land_command"
#: The words `land_command` may hold, each filled for the build.
LAND_FIELDS = ("round", "slug", "stage", "worktree")

#: The events the driver writes.
DID = "drive.did"
ENDED = "drive.ended"

#: What one decision did.
QUEUED = "queued"
WOULD_QUEUE = "would-queue"
TOLD = "told"
DECLINED = "declined"
REFUSED = "refused"
STARTED = "started"

#: A `drive.did`'s result.
MARKED = "marked"

#: The end states that spend a key.
SPENDS = frozenset({"done", "failed", "removed"})

#: The tell codes of the driver's own.
SLICES = "slices"
PASSES = "fix-passes"
NO_LAUNCHER = "no-launcher"

#: `drive_due`'s answer for a job.
DRIVEN = "driven"
PUT_BACK = "put back"
#: Why a round was put back.
LOCK = "lock"
PER_TICK = "per-tick"

#: The due set's file in rounds' state folder.
DUE_FILE = "drive-due.json"


@dataclass(frozen=True)
class Decision:
    """What the driver decided for one group: its `row` (None where no row matched),
    `act` (`QUEUED`, `WOULD_QUEUE`, `TOLD`, `DECLINED`, `REFUSED` or `STARTED`), `why`
    in words, the tip guard's `key`, the refusal's or tell's `code`, the brief
    written, and the refusal's `fix`."""

    stage: str | None
    step: str
    row: int | None
    act: str
    why: str
    key: tuple | None = None
    code: str | None = None
    brief: str | None = None
    fix: str | None = None


@dataclass(frozen=True)
class Driven:
    """One drive of the round `name`: each decision, and `put_back` with why where the
    round was not driven (`LOCK`)."""

    name: str
    decisions: tuple[Decision, ...] = ()
    put_back: str | None = None

    @property
    def refused(self) -> tuple[Decision, ...]:
        return tuple(one for one in self.decisions if one.act == REFUSED)

    def data(self) -> dict:
        return {"round": self.name, "put_back": self.put_back,
                "decisions": [{**asdict(one), "key": None if one.key is None
                               else list(one.key)} for one in self.decisions]}


# -- the switches -------------------------------------------------------------------------

def is_on(settings, project: str) -> bool:
    """Whether rows 3 to 5 run for the rounds whose home is `project`."""
    return own.round_setting(settings, project, SETTING) is True


def land_command(settings, project: str) -> list[str]:
    """Row 6's command for `project`, as set: empty where the driver never lands."""
    found = own.round_setting(settings, project, LAND_COMMAND)
    return [str(one) for one in found] if isinstance(found, list) else []


def any_on(settings, project: str) -> bool:
    """Whether any of the driver's switches is on for `project`."""
    return (is_on(settings, project) or starting.is_on(settings, project)
            or bool(land_command(settings, project)))


def filled_command(words: Sequence[str], *, name: str, stage: str,
                   worktree: str | None) -> list[str]:
    """`land_command`'s words with `{round}`, `{slug}`, `{stage}` and `{worktree}` filled."""
    _project, _sep, slug = name.partition("/")
    given = {"round": name, "slug": slug, "stage": stage, "worktree": worktree or ""}
    filled = []
    for word in words:
        for key in LAND_FIELDS:
            word = word.replace("{" + key + "}", given[key])
        filled.append(word)
    return filled


def _switches_line(name: str) -> str:
    project = name.partition("/")[0]
    return (f"turn one on: moxi config set rounds projects.{project}.{SETTING} true, "
            f"projects.{project}.{starting.SETTING} true, or projects.{project}."
            f"{LAND_COMMAND} '[\"moxi\", \"rounds\", \"finish\", \"{{round}}\", "
            "\"{stage}\"]'")


# -- one round ----------------------------------------------------------------------------

def drive(name: str, *, settings=None, dry_run: bool = False, start: bool = True,
          comms=telling.LOAD, say: Callable[[str], None] | None = None,
          jobs_read: queue_read.Read | None = None) -> Driven:
    """Drive the round `name`: row 1 (with `start`), then rows 3 to 6, each where its
    switch is on. With `dry_run` nothing is written or told, and each decision says what
    would be done. `comms` is comms' teller (`telling.LOAD` loads it, None sends
    nothing), `say` a callback given each line told, and `jobs_read` the queue as read
    once for several rounds.

    Raises `BadArgument` for a name that is no round, what `showing.show` raises for a
    round that can't be found, and `Refused` where the round's project has none of the
    driver's switches on. A round another process drives is given `put_back` `LOCK`."""
    if not isinstance(name, str) or "/" not in name:
        raise BadArgument(f"{name!r} is not a round", "name the round as <project>/<slug>")
    settings = own.load() if settings is None else settings
    project, slug = folders.split(name)
    home = folders.home(project, settings)
    name = f"{home.project}/{slug}"
    if not any_on(settings, home.project):
        raise Refused([Unmet(f"{home.project} has none of the driver's switches on "
                             f"({SETTING}, {starting.SETTING}, {LAND_COMMAND})",
                             _switches_line(name))])
    if dry_run:
        return Driven(name, tuple(_decide(name, settings=settings, dry_run=True,
                                          start=start, api=None, say=None,
                                          jobs_read=jobs_read)))
    api = telling.comms_api() if comms is telling.LOAD else comms
    try:
        with files.lock(drive_lock(home.project, slug), timeout_s=0):
            return Driven(name, tuple(_decide(name, settings=settings, dry_run=False,
                                              start=start, api=api, say=say,
                                              jobs_read=jobs_read)))
    except files.LockTimeout:
        return Driven(name, put_back=LOCK)


def drive_lock(project: str, slug: str, env=None) -> Path:
    """The lock one drive of a round holds, tried without waiting."""
    return paths.locks_dir(env) / f"drive-{project}-{slug}.lock"


@dataclass
class _Round:
    """What one drive read of its round."""

    name: str
    found: showing.Shown
    settings: object
    dry_run: bool
    api: object
    say: Callable[[str], None] | None
    seen: dict = field(default_factory=dict)
    lead: str | None = None


def _decide(name: str, *, settings, dry_run: bool, start: bool, api, say,
            jobs_read) -> list[Decision]:
    made: list[Decision] = []
    project = name.partition("/")[0]
    if start and starting.is_on(settings, project):
        made += _row_one(name, settings=settings, dry_run=dry_run, api=api, say=say)
    drive_on = is_on(settings, project)
    lands = land_command(settings, project)
    if not drive_on and not lands:
        return made
    found = showing.show(name, settings=settings, refresh=False)
    if found.unreadable is not None:
        raise found.unreadable
    if found.state is None or found.state.status != states.OPEN:
        return made
    if not any(one.ended is None for one in builds.builds(found.state)):
        return made
    lead = leads.of(found.state, found.project_lead)
    ctx = _Round(name, found, settings, dry_run, api, say,
                 lead=None if lead is None else str(lead["name"]))
    ctx.seen = checking.seen_of(found.state, name, settings=settings, run_trial=False)
    if jobs_read is None:
        jobs_read = queue_read.read(log.stamp(time.time() - 30 * 86400))
    said = next_step.read(name, settings=settings, run_trial=False, jobs_read=jobs_read,
                          seen=ctx.seen)
    groups = [one for one in said.get("groups", ())
              if one.get("stage") is not None and not str(one["step"]).startswith("switch ")
              and one.get("built")]
    unread = said.get("queue_unread")
    for group in groups:
        row = _row_of(group, ctx, drive_on=drive_on, lands=bool(lands))
        if row is None:
            continue
        if unread is not None:
            made.append(_unread(ctx, group, row, unread, jobs_read))
            continue
        made.append(_one(ctx, group, row))
    return made


def _row_one(name, *, settings, dry_run, api, say) -> list[Decision]:
    """Row 1, the self-start for this round alone."""
    if dry_run:
        found = showing.show(name, settings=settings, refresh=False)
        if found.state is None or found.state.status != states.OPEN:
            return []
        every = steps.of(found.state, name=found.name, on_closed=found.on_closed,
                         register=found.register)
        return [Decision(one.stage, one.step, 1, WOULD_QUEUE,
                         "commission reads ready: the self-start would commission it")
                for one in every
                if one.step == steps.COMMISSION and one.stage is not None
                and one.state == steps.READY]
    started = starting.start_round(name, by=ACTOR, settings=settings, comms=api, say=say)
    return [Decision(one.stage, steps.COMMISSION, 1, STARTED, one.line,
                     code=getattr(one, "code", None)) for one in started]


def _row_of(group: Mapping, ctx: _Round, *, drive_on: bool, lands: bool) -> int | None:
    """The row of `group`'s step, where its switch is on, else None."""
    step = group["step"]
    if step == steps.VERIFY_BUILD and drive_on:
        build = builds.current(ctx.found.state, group["stage"])
        verdict = None if build is None else _newest(ctx.found.state, build)
        return 3 if verdict is None else 5
    if step == steps.FIX and drive_on:
        return 4
    if step == steps.FINISH and lands:
        return 6
    return None


def _newest(state, build) -> states.Verdict | None:
    listed = [one for one in findings.verdicts_of(state, build)
              if findings.step_of(one) == steps.VERIFY_BUILD]
    return listed[-1] if listed else None


def _unread(ctx: _Round, group, row: int, unread: str, jobs_read) -> Decision:
    """A row declined for a queue that was not read; with no launcher installed the lead
    is told once for the round."""
    why = f"the queue was not read ({unread})"
    if jobs_read is not None and jobs_read.how == queue_read.NOT_INSTALLED:
        line = (f"{ctx.name} {group['stage']} {group['step']} is ready for the driver, "
                "but no launcher is installed to run a queue: run the steps by hand")
        if not ctx.dry_run:
            _tell(ctx, (ctx.name, "", "", NO_LAUNCHER), line)
        return Decision(group["stage"], group["step"], row, TOLD, why, code=NO_LAUNCHER)
    return Decision(group["stage"], group["step"], row, DECLINED, why)


def _one(ctx: _Round, group: Mapping, row: int) -> Decision:
    """Row `row` for `group`: its conditions, the step free, the tip guard, then its act."""
    stage, step = group["stage"], group["step"]
    state = ctx.found.state

    def declined(why: str, key=None) -> Decision:
        return Decision(stage, step, row, DECLINED, why, key=key)

    if group["state"] != steps.READY or group.get("waits"):
        return declined(f"{step} reads {group['state']}")
    if group.get("on_hold") is not None:
        return declined(f"{stage} is on hold")
    build = builds.current(state, stage)
    if build is None or build.ended is not None:
        return declined(f"{stage} has no open build")
    busy = held_by(state, build, step, group)
    if busy is not None:
        return declined(busy)
    key = key_of(state, ctx.seen, build, step)
    if key is None:
        return declined("the build's tip can't be read")
    spent = spent_by(state, build, key)
    if spent is not None:
        return declined(f"spent at {key[2][:7]}: {spent}", key)
    verdict = _newest(state, build)
    if row == 3:
        record = (group.get("hand_in") or {}).get("record") or {}
        if not (group.get("hand_in") or {}).get("at_tip") or record.get("state") != "done":
            return declined("no hand-in reading state: done is at the build's tip", key)
        return _queue(ctx, group, row, key, role=briefing.CHECK)
    if row == 5:
        return _queue(ctx, group, row, key, role=briefing.CHECK,
                      report=_report_of(ctx, verdict))
    if row == 4:
        planned = stages.find(state, stage)
        if planned is not None and planned.slices:
            line = (f"{ctx.name} {stage} has a fix ready, but it declared its slices at its "
                    "commission, so the driver writes no fix brief: write each slice's "
                    "brief and mark it")
            return _told(ctx, group, row, key, SLICES, line)
        passes = fix_passes(state, build)
        bound = own.round_setting(ctx.settings, ctx.found.project, FIX_PASSES)
        if isinstance(bound, int) and passes >= bound:
            line = (f"{ctx.name} {stage} is still fold-first after {passes} fix passes from "
                    "the driver: route the next pass yourself (a fix chain that failed "
                    "twice goes to Opus on the backup account) and mark it with "
                    f"moxi rounds mark {ctx.name} {stage} --step fix --queued --brief F "
                    "--harness H")
            return _told(ctx, group, row, key, PASSES, line)
        return _queue(ctx, group, row, key, role=briefing.FIX,
                      report=_report_of(ctx, verdict), goes=fix_step.FIX)
    if _paused(ctx, build):
        return declined(f"{build.repo}'s merge queue is paused", key)
    return _queue(ctx, group, row, key, role=None)


def _report_of(ctx: _Round, verdict) -> str | None:
    if verdict is None or not verdict.report:
        return None
    return fix_step.report_path(verdict, ctx.found.round_dir)


def _paused(ctx: _Round, build) -> bool:
    if not checking.queued(ctx.settings, build.repo):
        return False
    try:
        return bool(queue_file.read(build.repo).paused)
    except (RoundsError, OSError):
        return True


def held_by(state, build, step: str, group: Mapping) -> str | None:
    """Why `step` of `build` is not free, None where it is: an open queue job carries it,
    a person's record holds it, or a claim since the commission holds it (`holds`)."""
    for job in group.get("jobs", ()):
        if job.get("step") == step and job.get("state") not in queue_read.ENDED:
            return f"job {job['job']} carries {step} ({job['state']})"
    for one in step_workers.of_round(state):
        if one.stage == build.stage and one.step == step and one.actor != ACTOR:
            who = "the queue" if one.queued else one.worker
            return f"{one.actor or 'a person'} marked {step} for {who}"
    freed = _freed_at(state, build, step)
    for event in state.history:
        if (event.get("type") == "build.claimed" and event.get("stage") == build.stage
                and event.get("n", 0) > freed and holds(state, event)):
            return f"{event.get('actor') or 'a person'} claimed {build.stage}"
    return None


def holds(state, claim: Mapping) -> bool:
    """Whether the `build.claimed` event `claim` still holds the driver off: it does
    until a `drive.ended` of its stage written after it carries its `launch`, the queue
    run that made it having ended. A claim with no `launch` always holds."""
    launch = claim.get("launch")
    if not isinstance(launch, str) or not launch:
        return True
    after = claim.get("n", 0)
    return not any(one.get("type") == ENDED and one.get("stage") == claim.get("stage")
                   and one.get("launch") == launch and one.get("n", 0) > after
                   for one in state.history)


def key_of(state, seen: Mapping, build, step: str) -> tuple | None:
    """The tip guard's key of `step` of `build` as `seen` reads it now: `(stage, step,
    tip)`, with the target's head the drift was read at for a re-check the drift owes
    against a `publishable` verdict. None where the tip can't be read."""
    now = seen.get(build.stage)
    tip = None if now is None else getattr(now, "tip", None)
    if not tip:
        return None
    if step == steps.VERIFY_BUILD:
        moved = getattr(now, "drift", None)
        verdict = _newest(state, build)
        if (moved is not None and getattr(moved, "owed", False) and verdict is not None
                and verdict.verdict == report_block.PUBLISHABLE and verdict.head == tip):
            return (build.stage, step, tip, moved.target_before)
    return (build.stage, step, tip)


def _freed_at(state, build, step: str) -> int:
    """The number of the newest event that frees `step` of `build`: a withdrawal by
    anyone but the driver, else the build's commission."""
    freed = build.n
    for event in state.history:
        if (event.get("type") == step_workers.EVENT and event.get("stage") == build.stage
                and event.get("step") == step and event.get("queued") is not True
                and event.get("worker") is None and event.get("actor") != ACTOR
                and event.get("n", 0) > freed):
            freed = event["n"]
    return freed


def spent_by(state, build, key: tuple) -> str | None:
    """What spent `key` since its step was last freed, in words, None where it is not."""
    step = key[1]
    since = _freed_at(state, build, step)
    for event in reversed(state.history):
        n = event.get("n", 0)
        if n <= since:
            break
        kind = event.get("type")
        written = tuple(event.get("key") or ())
        if (kind == DID and event.get("act") == QUEUED and event.get("result") != REFUSED
                and written == key):
            return "the driver queued it"
        if kind == ENDED and written == key and event.get("state") in SPENDS:
            return f"job {event.get('job')} ended {event.get('state')}"
    if step == steps.VERIFY_BUILD and len(key) == 3:
        for verdict in findings.verdicts_of(state, build):
            if (findings.step_of(verdict) == steps.VERIFY_BUILD and verdict.head == key[2]
                    and (verdict.n or 0) > since):
                return f"a {verdict.verdict} verdict was recorded at it"
    return None


def fix_passes(state, build) -> int:
    """The fix passes `build` had since its last `publishable` verdict: the fix tips the
    driver queued at, and those a fix job ended at."""
    since = build.n
    for verdict in findings.verdicts_of(state, build):
        if verdict.verdict == report_block.PUBLISHABLE and (verdict.n or 0) > since:
            since = verdict.n
    tips = set()
    for event in state.history:
        if event.get("n", 0) <= since or event.get("stage") != build.stage:
            continue
        written = tuple(event.get("key") or ())
        if len(written) < 3 or written[1] != steps.FIX:
            continue
        if ((event.get("type") == DID and event.get("act") == QUEUED
             and event.get("result") != REFUSED)
                or (event.get("type") == ENDED and event.get("state") in SPENDS)):
            tips.add(written[2])
    return len(tips)


def _queue(ctx: _Round, group: Mapping, row: int, key: tuple, *, role: str | None,
           report: str | None = None, goes: str | None = None) -> Decision:
    """Write the row's brief (none for row 6) and mark its step for the queue."""
    stage, step = group["stage"], group["step"]
    if ctx.dry_run:
        what = "mark finish for the queue" if role is None else f"write a {role} brief and queue it"
        return Decision(stage, step, row, WOULD_QUEUE, what, key=key)
    brief = None
    try:
        if role is not None:
            written = briefing.write(ctx.name, stage, role=role, by=ACTOR, report=report,
                                     settings=ctx.settings, goes=goes)
            brief = written.briefs[0]
        step_workers.mark(ctx.name, step, stage=stage, queued=True, brief=brief,
                          by=ACTOR, settings=ctx.settings)
    except UnfencedTest:
        raise
    except Refused as exc:
        reasons = [one.reason for one in exc.unmet]
        fix = next((one.fix for one in exc.unmet if one.fix), None)
        return _refused(ctx, group, row, key, reasons, fix, brief)
    except RoundsError as exc:
        return _refused(ctx, group, row, key, [exc.reason], getattr(exc, "fix", None),
                        brief)
    shown = None if brief is None else str(brief)
    _did(ctx, row=row, stage=stage, step=step, act=QUEUED, brief=shown, key=key,
         result=MARKED)
    return Decision(stage, step, row, QUEUED, f"marked {step} for the queue", key=key,
                    brief=shown)


def _refused(ctx: _Round, group, row, key, reasons: list[str], fix, brief) -> Decision:
    stage, step = group["stage"], group["step"]
    code = starting.code_of(reasons)
    shown = None if brief is None else str(brief)
    _did(ctx, row=row, stage=stage, step=step, act=QUEUED, brief=shown, key=key,
         result=REFUSED, code=code)
    line = (f"{ctx.name} {stage}: the driver could not queue {step}: {'; '.join(reasons)}"
            + (f". {fix}" if fix else "") + f". Read it with: moxi rounds next {ctx.name}")
    _tell(ctx, (ctx.name, stage, step, code), line)
    return Decision(stage, step, row, REFUSED, "; ".join(reasons), key=key, code=code,
                    brief=shown, fix=fix)


def _told(ctx: _Round, group, row, key, code: str, line: str) -> Decision:
    if not ctx.dry_run:
        _tell(ctx, (ctx.name, group["stage"], group["step"], code), line)
    return Decision(group["stage"], group["step"], row, TOLD, line, key=key, code=code)


def _did(ctx: _Round, **fields) -> None:
    """Append one `drive.did`."""
    fields["key"] = list(fields["key"])
    fields.setdefault("code", None)
    project, slug = folders.split(ctx.name)
    home = folders.home(project, ctx.settings)
    write.record(write.Where(home.project, home.rounds_dir, slug), by=ACTOR,
                 event=lambda _view, _result: write.Entry(DID, fields))


def _tell(ctx: _Round, key: tuple[str, ...], text: str) -> None:
    """Tell the round's lead once under `("drive", *key)`, and say the line."""
    if ctx.say is not None:
        ctx.say(text)
    if ctx.api is None or ctx.lead is None:
        return
    try:
        ctx.api.tell(telling.MODULE, telling.SENDER, ("drive", *key), [ctx.lead], text,
                     retry_reserved=True)
    except UnfencedTest:
        raise
    except Exception:  # comms' teller retries its own keys
        return


# -- the wakes ----------------------------------------------------------------------------

def _rows_on(settings, project: str) -> bool:
    """Whether a switch of rows 3 to 6 is on for `project`."""
    return is_on(settings, project) or bool(land_command(settings, project))


def _quiet(name: str, *, settings, comms, start: bool = False) -> Driven | None:
    """Drive `name` where a switch of rows 3 to 6 is on, standing whatever fails: the
    sweep takes up what this does not."""
    try:
        if not _rows_on(settings, folders.split(name)[0]):
            return None
        return drive(name, settings=settings, start=start, comms=comms)
    except UnfencedTest:
        raise
    except Exception:  # the sweep drives what this wake could not
        return None


def after_finish(name: str, stage: str, *, by: str, settings=None, comms=telling.LOAD,
                 env=None, say: Callable[[str], None] | None = None) -> list:
    """After a finish of `stage` of `name`: row 1 as the self-start does
    (`starting.after_finish`, under `by`), then rows 3 to 6 of each round it read.
    Gives the self-start's `Start`s."""
    settings = own.load() if settings is None else settings
    started = starting.after_finish(name, stage, by=by, settings=settings, comms=comms,
                                    env=env, say=say)
    for one in dict.fromkeys([name, *(getattr(start, "name", None) for start in started)]):
        if one:
            _quiet(one, settings=settings, comms=comms)
    return started


def after_writes(written: Iterable[write.Written], *, settings=None,
                 comms=telling.LOAD) -> None:
    """After a verb that can make a row ready (a verdict, a hand-in, a ruling, a skip, a
    drop): drive each round its writes touched whose project has a switch of rows 3 to 6
    on, with row 1. Where only `start_when_ready` is on, nothing is driven here: the
    self-start runs at a finish and at the notices pass, as it does with the driver off."""
    names = []
    for one in written:
        where = getattr(one, "where", None)
        slug = getattr(where, "slug", None)
        if where is not None and slug:
            names.append(f"{where.project}/{slug}")
    if not names:
        return
    settings = own.load() if settings is None else settings
    for name in dict.fromkeys(names):
        try:
            if _rows_on(settings, folders.split(name)[0]):
                drive(name, settings=settings, comms=comms)
        except UnfencedTest:
            raise
        except Exception:  # the sweep drives what this wake could not
            continue


def notices_pass(*, by: str, settings, comms, env=None) -> None:
    """The round notice timer's part: the self-start for every project where it is on,
    as each pass has run it, then the sweep for rows 3 to 6."""
    try:
        starting.start_ready(by=by, settings=settings, comms=comms, env=env)
    except UnfencedTest:
        raise
    except Exception:  # one failed start cannot stop the sweep
        pass
    try:
        _drive_due((), settings=settings, comms=comms, start=False, env=env)
    except UnfencedTest:
        raise
    except Exception:  # the next pass sweeps again
        pass


# -- the due set and drive_due ----------------------------------------------------------

def due_file(env=None):
    """The due set's file."""
    return paths.state_dir(env) / DUE_FILE


def _read_due(data: bytes | None) -> dict:
    try:
        found = json.loads(data or b"{}")
    except (ValueError, UnicodeDecodeError):
        found = {}
    if not isinstance(found, dict):
        found = {}
    rounds = found.get("rounds")
    return {"rounds": dict(rounds) if isinstance(rounds, dict) else {},
            "sweep_at": found.get("sweep_at") if isinstance(found.get("sweep_at"),
                                                             (int, float)) else None}


def _update_due(fn: Callable[[dict], dict], env=None) -> dict:
    kept: dict = {}

    def change(data):
        nonlocal kept
        kept = fn(_read_due(data))
        return json.dumps(kept, sort_keys=True).encode("utf-8")

    files.update(due_file(env), change)
    return kept


def open_rounds(settings=None, *, start: bool = True) -> list[str]:
    """Every open round of every project with a switch of the driver's on; without
    `start`, of every project with a switch of rows 3 to 6 on."""
    settings = own.load() if settings is None else settings
    found = []
    homes, _unresolved = folders.homes(settings)
    for home in homes:
        if not _wanted(settings, home.project, start=start):
            continue
        for slug in folders.slugs(home.rounds_dir):
            name = f"{home.project}/{slug}"
            try:
                shown = showing.show(name, settings=settings, refresh=False)
            except RoundsError:
                continue
            if shown.state is not None and shown.state.status == states.OPEN:
                found.append(name)
    return found


def _ended_key(state, seen, ended: Mapping) -> list | None:
    build = builds.current(state, str(ended.get("stage") or ""))
    if build is None:
        return None
    key = key_of(state, seen, build, str(ended.get("step") or ""))
    return None if key is None else list(key)


def record_ended(ended: Mapping, *, settings) -> bool:
    """Write the `drive.ended` of one queue job's end, once per job and run, with the
    tip read now and the run's `launch` where given. Gives whether one was written."""
    name = str(ended["round"])
    project, slug = folders.split(name)
    home = folders.home(project, settings)
    job, run = str(ended.get("job") or ""), int(ended.get("run") or 1)
    shown = showing.show(f"{home.project}/{slug}", settings=settings, refresh=False)
    if shown.state is None:
        return False
    seen = checking.seen_of(shown.state, shown.name, settings=settings, run_trial=False)
    key = _ended_key(shown.state, seen, ended)
    fields = {"stage": ended.get("stage"), "step": ended.get("step"), "job": job,
              "run": run, "state": ended.get("state"), "key": key}
    launch = ended.get("launch")
    if isinstance(launch, str) and launch.strip():
        fields["launch"] = launch.strip()

    def event(view, _result):
        for one in view.state.history:
            if one.get("type") == ENDED and one.get("job") == job and one.get("run") == run:
                return None
        return write.Entry(ENDED, fields)

    written = write.record(write.Where(home.project, home.rounds_dir, slug), by=ACTOR,
                           event=event)
    return bool(written.events)


def _hand_in(ended: Mapping, *, settings) -> None:
    """The hand-in of a build or fix job that ran, the first of: its run's hand-off
    file, when it can be read and holds a block; the round's build report when it holds
    a `## Hand-in` section and was written after the run started; else the end's own
    state (`done`, `failed`, `left` for `continuing`) with no block. A removed job made
    no pass, and hands in nothing."""
    if ended.get("step") not in (steps.BUILD, steps.FIX) or not ended.get("started") \
            or ended.get("state") == "removed":
        return
    name, stage = str(ended["round"]), str(ended["stage"])
    file = _handoff_with_block(ended.get("handoff"))
    state = None
    if file is None:
        file = _report_after(name, stage, ended.get("started"), settings=settings)
    if file is None:
        state = {"continuing": "left"}.get(str(ended.get("state")), ended.get("state"))
        if state not in ("done", "failed", "left"):
            return
    try:
        hand_in.hand_in(name, stage, file, by=ACTOR, job=str(ended.get("job")),
                        run=int(ended.get("run") or 1), settings=settings, state=state)
    except UnfencedTest:
        raise
    except RoundsError:
        return


def _handoff_with_block(handoff: object) -> str | None:
    """The run's hand-off file `handoff`, when it can be read and holds a block; else
    None."""
    if not handoff:
        return None
    try:
        text = Path(str(handoff)).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    return str(handoff) if hand_in.parse(text) is not None else None


def _report_after(name: str, stage: str, started: object, *, settings) -> str | None:
    """The round's build report for `stage`, when it holds a `## Hand-in` section and
    was written after `started` (an ISO time or epoch seconds); else None."""
    project, slug = folders.split(name)
    path = Path(folders.home(project, settings).rounds_dir) / slug / briefing.report_name(stage)
    try:
        written = path.stat().st_mtime
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    since = _epoch(started)
    if since is None or written <= since:
        return None
    block = hand_in.parse(text)
    if block is None or block.where != hand_in.REPORT:
        return None
    return str(path)


def _epoch(value: object) -> float | None:
    """`value`, an ISO time or epoch seconds, as epoch seconds; None when it is neither."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.timestamp()


def drive_due(ended: Sequence[Mapping] = (), *, settings=None,
              comms=telling.LOAD) -> list[dict]:
    """Take the queue jobs that `ended`, each `{round, stage, step, job, state, run,
    launch, handoff, started}`, `launch` the launcher's request id of the run that
    ended: write each one's `drive.ended`, hand in a build or fix job that ran, and drive
    its round, a claim that run made no longer holding it; then drive the other due
    rounds, the sweep's included, up to `drive.per_tick` rounds. Gives, for each job, `{job, run, round, answer, reason}`:
    `answer` `driven` where its round's drive ran to its end in this call, else `put
    back` with the reason (`lock`, `per-tick`, or the error)."""
    settings = own.load() if settings is None else settings
    return _drive_due(ended, settings=settings, comms=comms, start=True)[0]


def drive_rounds(*, settings=None, comms=telling.LOAD) -> list[Driven]:
    """Drive the rounds due, the sweep's included, up to `drive.per_tick`, as
    `drive_due` does with no job ended: one `Driven` for each round it took up, with
    `put_back` and why for each it left due."""
    settings = own.load() if settings is None else settings
    return _drive_due((), settings=settings, comms=comms, start=True)[1]


def _drive_due(ended: Sequence[Mapping], *, settings, comms, start: bool,
               env=None) -> tuple[list[dict], list[Driven]]:
    first: list[str] = []
    errors: dict[str, str] = {}
    for one in ended:
        name = str(one.get("round") or "")
        try:
            record_ended(one, settings=settings)
            _hand_in(one, settings=settings)
        except UnfencedTest:
            raise
        except (RoundsError, OSError, ValueError, KeyError) as exc:
            errors[name] = getattr(exc, "reason", None) or str(exc) or type(exc).__name__
        if name and name not in first:
            first.append(name)
    if not first and not _any_wanted(settings, start=start):
        return [], []
    now = time.time()
    minutes = settings["drive.sweep_minutes"]
    swept = (open_rounds(settings, start=start)
             if _sweep_due(_peek_due(env), now, minutes) else None)

    def add(due):
        sweep = swept is not None and _sweep_due(due, now, minutes)
        for name in (*first, *(swept if sweep else ())):
            due["rounds"].setdefault(name, now)
        if sweep:
            due["sweep_at"] = now
        return due

    due = _update_due(add, env)
    order = [*first, *sorted((name for name in due["rounds"] if name not in first),
                             key=lambda name: due["rounds"][name])]
    per_tick = max(int(settings["drive.per_tick"]), 1)
    answers: dict[str, str | None] = {}
    driven: list[Driven] = []
    for count, name in enumerate(order):
        if count >= per_tick:
            answers[name] = PER_TICK
            continue
        if name in errors:
            answers[name] = errors[name]
            driven.append(Driven(name, put_back=errors[name]))
            continue
        try:
            if _wanted(settings, folders.split(name)[0], start=start):
                one = drive(name, settings=settings, start=start, comms=comms)
                answers[name] = one.put_back
                driven.append(one)
            else:
                answers[name] = None
        except UnfencedTest:
            raise
        except NoRound:
            answers[name] = None
        except Exception as exc:  # the round stays due and is driven again
            answers[name] = getattr(exc, "reason", None) or str(exc) or type(exc).__name__
            driven.append(Driven(name, put_back=answers[name]))

    def settle(due):
        for name, why in answers.items():
            if why is None:
                due["rounds"].pop(name, None)
            else:
                due["rounds"].setdefault(name, now)
        return due

    _update_due(settle, env)
    return ([{"job": one.get("job"), "run": one.get("run"), "round": one.get("round"),
              "answer": DRIVEN if answers.get(str(one.get("round"))) is None else PUT_BACK,
              "reason": answers.get(str(one.get("round")))} for one in ended], driven)


def _wanted(settings, project: str, *, start: bool) -> bool:
    """Whether a drive with or without row 1 (`start`) has anything to do in `project`."""
    return any_on(settings, project) if start else _rows_on(settings, project)


def _any_wanted(settings, *, start: bool) -> bool:
    homes, _unresolved = folders.homes(settings)
    return any(_wanted(settings, home.project, start=start) for home in homes)


def _sweep_due(due: Mapping, now: float, minutes) -> bool:
    """Whether the sweep is due at `now` by the due set `due`."""
    at = due["sweep_at"]
    return bool(minutes) and (at is None or now - at >= minutes * 60)


def _peek_due(env=None) -> dict:
    """The due set as its file holds it now, read without its lock."""
    try:
        return _read_due(due_file(env).read_bytes())
    except OSError:
        return _read_due(None)


def lines(driven: Driven) -> list[str]:
    """`moxi rounds drive`'s lines for one drive."""
    if driven.put_back == LOCK:
        return [f"{driven.name}: put back: another drive holds it"]
    if driven.put_back is not None:
        return [f"{driven.name}: put back: {driven.put_back}"]
    if not driven.decisions:
        return [f"{driven.name}: nothing for the driver"]
    said = []
    for one in driven.decisions:
        row = "" if one.row is None else f"row {one.row} "
        stage = "" if one.stage is None else f"{one.stage} "
        said.append(f"{driven.name} {stage}{one.step}: {row}{one.act}: {one.why}")
        if one.fix:
            said.append(f"  fix: {one.fix}")
    return said


def queued_line(state, stage: str, step: str, tip: str | None) -> dict | None:
    """What `next_line` says of the driver for `step` of `stage` at `tip`: `{"driver":
    True}` where the driver's newest `drive.did` queued it at that tip, `{"spent": text}`
    where the key is spent by an end, else None."""
    build = builds.current(state, stage)
    if build is None or build.ended is not None or not tip:
        return None
    since = _freed_at(state, build, step)
    for event in reversed(state.history):
        if event.get("n", 0) <= since:
            break
        written = tuple(event.get("key") or ())
        if len(written) < 3 or written[:3] != (stage, step, tip):
            continue
        if event.get("type") == ENDED and event.get("state") in SPENDS:
            return {"spent": (f"spent at {tip[:7]} by job {event.get('job')} "
                              f"({event.get('state')})")}
        if (event.get("type") == DID and event.get("act") == QUEUED
                and event.get("result") != REFUSED):
            return {"driver": True}
    return None


__all__ = [
    "ACTOR",
    "DECLINED",
    "DID",
    "DRIVEN",
    "DUE_FILE",
    "Decision",
    "Driven",
    "ENDED",
    "FIX_PASSES",
    "LAND_COMMAND",
    "LAND_FIELDS",
    "LOCK",
    "MARKED",
    "NO_LAUNCHER",
    "PASSES",
    "PER_TICK",
    "PUT_BACK",
    "QUEUED",
    "REFUSED",
    "SETTING",
    "SLICES",
    "SPENDS",
    "STARTED",
    "TOLD",
    "WOULD_QUEUE",
    "after_finish",
    "after_writes",
    "any_on",
    "drive",
    "drive_due",
    "drive_lock",
    "drive_rounds",
    "due_file",
    "filled_command",
    "fix_passes",
    "held_by",
    "holds",
    "is_on",
    "key_of",
    "land_command",
    "lines",
    "notices_pass",
    "open_rounds",
    "queued_line",
    "record_ended",
    "spent_by",
]
