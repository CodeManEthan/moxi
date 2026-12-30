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
| 7 | `render` ready, the verb to run | with the newest hand-in at the tip reading `state: done`, no set serving the tip and the build's worktree on this machine: `mark --step render --queued`, with no brief: the queue runs `moxi rounds render ROUND B<n>` | the build repo's `render.start_at_hand_in`, where it sets `render.command` |

Where `drive_rounds` names rounds, rows 3 to 5 run only for those, by slug or by whole
name, and every other round of the project is driven as with `drive` off.

**Row 7, the pictures.** Its switch is the render table's `start_at_hand_in` of the
build's repo, on unless set false, and it acts only where that repo sets
`render.command`: a project with none sees no change. It runs with `drive` off, as rows
1 and 6 do. It acts only when `next`'s render step says the verb is to run
(`render_step.move`) and no set serves the tip (`render_step.serving`, the one question
`next` and the verb ask). A worktree made on another machine marks nothing: the row
declines with code `NOT_HERE` and `next` names the command and the machine. With no
launcher installed nothing is marked and no one is told: the hand-in prints the command
(`pictures_line`). A job of the row that was refused or that ended `failed` or `removed`
spends its key, so it is not started again at that tip by itself, and `next` says why
with the same command (`pictures_said`).

Rows 3 to 7 also need the stage in the plan and not parked, the queue read (a launcher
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

**Its briefs** carry `drive_load_line`, the load line of the machine its queue jobs run
on (which tests a worker runs and with how many workers), in a section of their own
after the repo's lines for the role; where it is empty they carry no such line.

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
drives up to `drive.per_tick` rounds from it, oldest first. A round another process
drives (its lock, `drive-<project>-<slug>.lock`, tried without waiting) is put back in the
set with its time, and so is one past `drive.per_tick`.

**A round it can't drive.** A drive that raises, or a job's end that can't be recorded or
handed in, puts its round back in the due set at the time of this call, behind the rounds
that wait, so a few broken rounds never take every call's turn. The due file's key
`failed` counts, for each round, the calls in a row that put it back so (`count`, `since`,
the streak's `id`, the newest `words`, and `told`, the names told). A round is counted only when another
round's drive ran to its end in the same call, or in a call since the round was last put
back (the due file's `through_at`, the time of the newest call with a drive that ran to
its end), or once it is counted already; until then the fault is the call's own, and the
notice timer's pass counts it at its step `sweep`, in words that name the round. At the
`TELL_AT`th in a row its lead is told once for the streak, under
`(FAILED_KEY, round, since, id)`, with the error's words. A round put back past
`drive.per_tick` or for the lock, and one whose drive met a refusal it told (a verb's or
the self-start's, or a `Refused` raised), neither counts nor clears. The notice timer's
sweep leaves a round of a project with only the self-start on where it is in the due set,
for a call that drives it. A count goes when its round's drive runs to its end, when a
call finds the round gone or no longer wanted, and at a sweep that lists the round no
more once it is no longer due; never while it is still due. An older rounds that writes
the file drops `failed` and `through_at`, and the count starts again.

**What it says.** Each error the driver stands is one line: through the timer's log in
its pass, else on stderr as `rounds driver: ...`. No verb's stdout, `--json` output or
exit code changes for it.
"""

from __future__ import annotations

import json
import secrets
import sys
import time
from datetime import datetime, timezone
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path

from moxi import files, times

from . import (briefing, builds, checking, commissioning, findings, fix_step, flows,
               folders, hand_in, later_look, leads, log, next_step, parked, paths, places,
               queue_file, queue_read, render_step, report_block, showing, stages,
               starting, step_workers, steps, telling, write)
from . import settings as own
from . import state as states
from .errors import BadArgument, NoRound, Refused, RoundsError, UnfencedTest, Unmet

#: The actor of every act and event the driver writes.
ACTOR = "driver"
#: The project's switch of rows 3 to 5.
SETTING = "drive"
#: How many fix passes a build gets from the driver before the lead is told.
FIX_PASSES = "drive_fix_passes"
#: The rounds rows 3 to 5 are kept to; empty, every round of the project.
KEPT_TO = "drive_rounds"
#: The load line of the machine the driver's jobs run on, which its briefs carry.
LOAD_LINE = "drive_load_line"
#: Row 6's command, argv words; empty, the driver never lands.
LAND_COMMAND = "land_command"
#: Row 7's switch, a key of a repo's render table (`render.start_at_hand_in`).
START_AT_HAND_IN = "start_at_hand_in"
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
#: Row 7's code where the build's worktree was made on another machine.
NOT_HERE = "not-here"

#: `drive_due`'s answer for a job.
DRIVEN = "driven"
PUT_BACK = "put back"
#: Why a round was put back.
LOCK = "lock"
PER_TICK = "per-tick"

#: The due set's file in rounds' state folder.
DUE_FILE = "drive-due.json"
#: The due file's key of the rounds put back with an error, and the calls in a row at
#: which a round's lead is told.
FAILED = "failed"
TELL_AT = 3
#: The due file's key of the time of the newest call in which a drive ran to its end.
THROUGH_AT = "through_at"
#: The first segment of the shared teller's key of a round the driver can't drive.
FAILED_KEY = "drive-failed"
#: The steps of the notice timer's pass that `notices_pass` runs.
SELF_START_STEP = "self-start"
SWEEP_STEP = "sweep"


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


def is_kept_from(settings, name: str) -> bool:
    """Whether `drive_rounds` keeps rows 3 to 5 from the round `name`,
    `<project>/<slug>`: it names rounds, by slug or by whole name, and none is this
    one."""
    project, _sep, slug = name.partition("/")
    kept = own.round_setting(settings, project, KEPT_TO)
    named = {str(one) for one in kept} if isinstance(kept, list) else set()
    return bool(named) and not named & {slug, name}


def load_line(settings, project: str) -> str | None:
    """The load line the driver's briefs carry for `project`'s rounds, as set: None
    where it is empty."""
    found = own.round_setting(settings, project, LOAD_LINE)
    return (found.strip() or None) if isinstance(found, str) else None


def land_command(settings, project: str) -> list[str]:
    """Row 6's command for `project`, as set: empty where the driver never lands."""
    found = own.round_setting(settings, project, LAND_COMMAND)
    return [str(one) for one in found] if isinstance(found, list) else []


def starts_pictures(settings, repo: str) -> bool:
    """Whether row 7 acts for a build of `repo`: its render table's `start_at_hand_in`
    is on and it sets `render.command`."""
    return (own.render_settings(settings, repo).get(START_AT_HAND_IN) is True
            and own.has_render_command(settings, repo))


def pictures_on(settings) -> bool:
    """Whether row 7 acts for a build of any project table: a build's repo need not be
    its round's project, so every round is read where one does."""
    return any(starts_pictures(settings, key) for key in settings["projects"])


def any_on(settings, project: str) -> bool:
    """Whether any of the driver's switches is on for `project`."""
    return (is_on(settings, project) or starting.is_on(settings, project)
            or bool(land_command(settings, project)) or pictures_on(settings))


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
          jobs_read: queue_read.Read | None = None,
          say_fault: Callable[[str], None] | None = None) -> Driven:
    """Drive the round `name`: row 1 (with `start`), then rows 3 to 6, each where its
    switch is on. With `dry_run` nothing is written or told, and each decision says what
    would be done. `comms` is comms' teller (`telling.LOAD` loads it, None sends
    nothing), `say` a callback given each line told, `jobs_read` the queue as read
    once for several rounds, and `say_fault` the callback given the line of each error
    the drive stands (stderr, as the driver, when left out).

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
    fault = say_fault or _say
    if dry_run:
        return Driven(name, tuple(_decide(name, settings=settings, dry_run=True,
                                          start=start, api=None, say=None,
                                          jobs_read=jobs_read, say_fault=fault)))
    api = telling.comms_api() if comms is telling.LOAD else comms
    try:
        with files.lock(drive_lock(home.project, slug), timeout_s=0):
            return Driven(name, tuple(_decide(name, settings=settings, dry_run=False,
                                              start=start, api=api, say=say,
                                              jobs_read=jobs_read, say_fault=fault)))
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
    say_fault: Callable[[str], None] = field(default=lambda line: _say(line))


def _say(line: str) -> None:
    """Say one line of an error the driver stands, on stderr, as the driver."""
    print(f"rounds driver: {line}", file=sys.stderr)


def _words(exc: BaseException) -> str:
    """An error's words: its reason where it has one, else its text or its type."""
    return getattr(exc, "reason", None) or str(exc) or type(exc).__name__


def _decide(name: str, *, settings, dry_run: bool, start: bool, api, say,
            jobs_read, say_fault) -> list[Decision]:
    made: list[Decision] = []
    project = name.partition("/")[0]
    if start and starting.is_on(settings, project):
        made += _row_one(name, settings=settings, dry_run=dry_run, api=api, say=say)
    drive_on = is_on(settings, project) and not is_kept_from(settings, name)
    lands = land_command(settings, project)
    pictures = pictures_on(settings)
    if not drive_on and not lands and not pictures:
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
                 lead=None if lead is None else str(lead["name"]), say_fault=say_fault)
    ctx.seen = checking.seen_of(found.state, name, settings=settings, run_trial=False)
    if jobs_read is None:
        jobs_read = queue_read.read(log.stamp(time.time() - 30 * 86400))
    said = next_step.read(name, settings=settings, run_trial=False, jobs_read=jobs_read,
                          seen=ctx.seen)
    groups = [one for one in said.get("groups", ())
              if one.get("stage") is not None and not str(one["step"]).startswith("switch ")
              and one.get("built")]
    unread = said.get("queue_unread")
    if pictures:
        listed = {one["stage"] for one in groups if one["step"] == render_step.RENDER}
        groups += [one for one in render_groups(ctx.found, ctx.seen, jobs_read,
                                                settings=settings)
                   if one["stage"] not in listed]
    for group in groups:
        row = _row_of(group, ctx, drive_on=drive_on, lands=bool(lands))
        if row is None:
            continue
        if unread is not None and row == 7:
            made.append(_pictures_unread(ctx, group, unread, jobs_read))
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
        if (found.state is None or found.state.status != states.OPEN
                or not flows.has(found.state.steps, commissioning.BUILD)):
            return []
        would = (_would_start(found, stage) for stage in stages.in_plan(found.state))
        return [one for one in would if one is not None]
    started = starting.start_round(name, by=ACTOR, settings=settings, comms=api, say=say)
    return [Decision(one.stage, steps.COMMISSION, 1, STARTED, one.line,
                     code=getattr(one, "code", None)) for one in started]


def _would_start(found: showing.Shown, stage: states.Stage) -> Decision | None:
    """Row 1 of a dry run for one stage of the plan, read as the self-start's pass reads
    it (`starting.start_round`): None for a stage of another round, one built already
    and one whose commission does not read ready; a parked stage passed over, with its
    hold; a stage left unstarted where the project's log could not be read, since a
    park may be there unseen; else one the self-start would commission."""
    state = found.state
    if stage.round is not None or stages.build_of(state, stage.id) is not None:
        return None
    hold = parked.of(state, found.register, stage.id)
    if hold is not None:
        return Decision(stage.id, steps.COMMISSION, 1, DECLINED,
                        f"{stage.id} is {parked.WORDS}: {parked.said(hold.data())}; the "
                        "self-start passes it over")
    step = steps.one(state, steps.COMMISSION, stage.id, name=found.name,
                     register=found.register)
    if step is None or step.state != steps.READY:
        return None
    unread = found.register_unreadable
    if unread is not None:
        return Decision(stage.id, steps.COMMISSION, 1, DECLINED,
                        f"commission reads ready, but {starting.PROJECT_LOG} could not be "
                        f"read ({unread.file} line {unread.line} {unread.problem}), so the "
                        "self-start would not start it")
    return Decision(stage.id, steps.COMMISSION, 1, WOULD_QUEUE,
                    "commission reads ready: the self-start would commission it")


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
    if step == render_step.RENDER:
        build = builds.current(ctx.found.state, group["stage"])
        if build is not None and starts_pictures(ctx.settings, build.repo):
            return 7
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
        return declined(f"{stage} is {parked.WORDS}")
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
    if row == 7:
        return _pictures(ctx, group, build, key)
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


def render_groups(found: showing.Shown, seen: Mapping, jobs_read, *,
                  settings) -> list[dict]:
    """The render step's group of each open build whose repo starts its pictures at a
    hand-in (`starts_pictures`), read alone, since `next` lists it only once the steps
    before it in the flow are done and the pictures run beside them: its head as `next`
    gives it, `on_hold` where its stage is parked, and the open queue jobs of its stage
    that carry it."""
    made = []
    for build in builds.builds(found.state):
        if build.ended is not None or not starts_pictures(settings, build.repo):
            continue
        step = steps.one(found.state, render_step.RENDER, build.stage, name=found.name,
                         on_closed=found.on_closed, register=found.register, seen=seen)
        if step is None or step.state != steps.READY:
            continue
        group = next_step.group(found, step, settings["models"], seen, fill=False)
        hold = parked.of(found.state, found.register, build.stage)
        if hold is not None:
            group["on_hold"] = hold.data()
        worktree = checking.commission_of(found.state, build).get("worktree")
        place = ((places.expand_home(worktree),)
                 if isinstance(worktree, str) and worktree else ())
        group["jobs"] = [] if jobs_read is None or not jobs_read.ok else [
            queue_read.entry(job) for job in jobs_read.jobs
            if queue_read.field(job, "step") == render_step.RENDER
            and queue_read.is_open(job)
            and queue_read.tied(job, name=found.name, stage=build.stage, places=place)]
        made.append(group)
    return made


def render_command(name: str, stage: str, tip: str | None = None) -> list[str]:
    """The command row 7's queue job runs, in the build's worktree: with `tip`, bound to
    that tip (`--tip`), so it shoots nothing once the branch has moved; without it, the
    command a person runs."""
    return ["moxi", "rounds", "render", name, stage, *(() if tip is None else ("--tip", tip))]


def done_at_tip(state, stage: str, tip: str) -> bool:
    """Whether the newest hand-in of `stage`'s build was counted at `tip` and reads
    `state: done`."""
    record = hand_in.newest(state, stage) or {}
    return record.get("tip") == tip and record.get("state") == "done"


def pictures_due(state, build, seen: Mapping) -> str | None:
    """Why row 7 does not start the pictures of `build` at its tip as `seen` reads it,
    None where it does: the verb is to run (`render_step.move`) and no set serves the
    tip (`render_step.serving`)."""
    now = seen.get(build.stage)
    owed = None if now is None else getattr(now, "render", None)
    tip = None if now is None else (getattr(now, "tip", None) or getattr(now, "head", None))
    if owed is None or not owed.owed:
        return "no pictures are owed at the tip"
    serves = render_step.serving(owed)
    if serves is not None:
        return (f"the set at {str(serves.get('tip'))[:12]} serves the tip, so nothing is "
                "shot")
    move = render_step.move(state, build, owed, tip)
    if move.what != render_step.RUN:
        return f"the render step waits for its {move.what}, not for a run"
    return None


def _pictures(ctx: _Round, group: Mapping, build, key: tuple) -> Decision:
    """Row 7: a hand-in reading `state: done` at the tip, a run due with no set serving
    the tip, the worktree made here; then the step marked for the queue, with no brief."""
    stage, step = group["stage"], group["step"]
    state = ctx.found.state
    if not done_at_tip(state, stage, key[2]):
        return Decision(stage, step, 7, DECLINED,
                        "no hand-in reading state: done is at the build's tip", key=key)
    why = pictures_due(state, build, ctx.seen)
    if why is not None:
        return Decision(stage, step, 7, DECLINED, why, key=key)
    if _refused_at(state, build, key):
        return Decision(stage, step, 7, DECLINED,
                        f"refused at {key[2][:7]}: the driver does not try again at one "
                        "tip", key=key)
    commissioned = checking.commission_of(state, build)
    if not places.made_here(commissioned, unrecorded_is_here=True):
        return Decision(stage, step, 7, DECLINED,
                        f"the worktree of {stage} was made on {commissioned.get('host')}: "
                        f"run there: {' '.join(render_command(ctx.name, stage))}",
                        key=key, code=NOT_HERE)
    return _queue(ctx, group, 7, key, role=None)


def _refused_at(state, build, key: tuple) -> bool:
    """Whether the driver's mark of `key` was refused since its step was last freed."""
    since = _freed_at(state, build, key[1])
    return any(event.get("type") == DID and event.get("result") == REFUSED
               and tuple(event.get("key") or ()) == key and event.get("n", 0) > since
               for event in state.history)


def _pictures_unread(ctx: _Round, group: Mapping, unread: str, jobs_read) -> Decision:
    """Row 7 with the queue not read: declined, and no one told; with no launcher
    installed the hand-in prints the command (`pictures_line`)."""
    stage, step = group["stage"], group["step"]
    if jobs_read is not None and jobs_read.how == queue_read.NOT_INSTALLED:
        return Decision(stage, step, 7, DECLINED,
                        f"no launcher is installed to run a queue: run "
                        f"{' '.join(render_command(ctx.name, stage))}", code=NO_LAUNCHER)
    return Decision(stage, step, 7, DECLINED, f"the queue was not read ({unread})")


def pictures_line(name: str, stage: str, *, settings=None) -> str | None:
    """The line the hand-in prints where row 7 would start the pictures of `stage` and
    no launcher is installed to run them, else None. Writes nothing."""
    settings = own.load() if settings is None else settings
    try:
        return _pictures_line(name, stage, settings=settings)
    except UnfencedTest:
        raise
    except (RoundsError, OSError) as exc:
        _say(f"{name} {stage}: whether the pictures start can't be read ({_words(exc)})")
        return None


def _pictures_line(name: str, stage: str, *, settings) -> str | None:
    found = showing.show(name, settings=settings, refresh=False)
    state = found.state
    if found.unreadable is not None or state is None or state.status != states.OPEN:
        return None
    build = builds.current(state, stage)
    if build is None or build.ended is not None or not starts_pictures(settings,
                                                                        build.repo):
        return None
    if queue_read.read(log.stamp()).how != queue_read.NOT_INSTALLED:
        return None
    seen = checking.seen_of(state, found.name, settings=settings, run_trial=False)
    tip = getattr(seen.get(stage), "tip", None)
    if not tip or not done_at_tip(state, stage, tip) or pictures_due(state, build, seen):
        return None
    return (f"pictures: no launcher is installed to run the queue, so nothing is marked; "
            f"run: {' '.join(render_command(found.name, stage))}")


def pictures_said(state, build, tip: str | None, name: str) -> list[str]:
    """What `next` says of row 7 at `tip` for `build`'s owed run: a job of the row that
    ended `failed` or `removed`, or a refused mark, with the same command, since the row
    does not start it again at that tip; and the machine to run it on where the worktree
    was made on another."""
    said: list[str] = []
    command = " ".join(render_command(name, build.stage))
    commissioned = checking.commission_of(state, build)
    if not places.made_here(commissioned, unrecorded_is_here=True):
        said.append(f"the worktree of {build.stage} was made on "
                    f"{commissioned.get('host')}, so the pictures are not started here: "
                    f"run on {commissioned.get('host')}: {command}")
    if not tip:
        return said
    since = _freed_at(state, build, render_step.RENDER)
    for event in reversed(state.history):
        if event.get("n", 0) <= since:
            break
        written = tuple(event.get("key") or ())
        if written[:3] != (build.stage, render_step.RENDER, tip):
            continue
        if event.get("type") == ENDED and event.get("state") in ("failed", "removed"):
            reason = event.get("reason")
            why = f" ({reason})" if isinstance(reason, str) and reason else ""
            said.append(f"the picture job {event.get('job')} at {tip[:7]} ended "
                        f"{event.get('state')}{why}, and is not started again at this tip "
                        f"by itself: {command}")
            break
        if event.get("type") == DID and event.get("result") == REFUSED:
            why = event.get("why")
            words = f": {why}" if isinstance(why, str) and why else ""
            said.append(f"the driver could not queue the pictures at {tip[:7]} "
                        f"({event.get('code') or 'refused'}{words}), and does not try again "
                        f"at this tip: {command}")
            break
        if event.get("type") in (ENDED, DID):
            break
    return said


def _report_of(ctx: _Round, verdict) -> str | None:
    if verdict is None or not verdict.report:
        return None
    return fix_step.report_path(verdict, ctx.found.round_dir)


def _paused(ctx: _Round, build) -> bool:
    if not checking.queued(ctx.settings, build.repo):
        return False
    try:
        return bool(queue_file.read(build.repo).paused)
    except (RoundsError, OSError) as exc:
        ctx.say_fault(f"{ctx.name} {build.stage}: {build.repo}'s merge queue can't be "
                      f"read ({_words(exc)}), so finish is not queued")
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
        what = f"mark {step} for the queue" if role is None else f"write a {role} brief and queue it"
        return Decision(stage, step, row, WOULD_QUEUE, what, key=key)
    brief = None
    try:
        if role is not None:
            written = briefing.write(ctx.name, stage, role=role, by=ACTOR, report=report,
                                     settings=ctx.settings, goes=goes,
                                     load_line=load_line(ctx.settings, ctx.found.project))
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
         result=REFUSED, code=code, why="; ".join(reasons))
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
    except Exception as exc:  # comms' teller retries its own keys
        ctx.say_fault(f"{ctx.name}: {ctx.lead} can't be told yet ({_words(exc)}): "
                      f"{text}")
        return


# -- the wakes ----------------------------------------------------------------------------

def _rows_on(settings, project: str) -> bool:
    """Whether a switch of rows 3 to 7 is on for `project`."""
    return (is_on(settings, project) or bool(land_command(settings, project))
            or pictures_on(settings))


def _quiet(name: str, *, settings, comms, start: bool = False) -> Driven | None:
    """Drive `name` where a switch of rows 3 to 6 is on, standing whatever fails: the
    sweep takes up what this does not."""
    try:
        if not _rows_on(settings, folders.split(name)[0]):
            return None
        return drive(name, settings=settings, start=start, comms=comms)
    except UnfencedTest:
        raise
    except Exception as exc:  # the sweep drives what this wake could not
        _say(f"{name}: it can't be driven now ({_words(exc)}); the sweep takes it up")
        return None


def after_finish(name: str, stage: str, *, by: str, settings=None, comms=telling.LOAD,
                 env=None, say: Callable[[str], None] | None = None) -> list:
    """After a finish of `stage` of `name`: row 1 as the self-start does
    (`starting.after_finish`, under `by`), then rows 3 to 6 of each round it read.
    Gives the self-start's `Start`s."""
    settings = own.load() if settings is None else settings
    # The merge queue holds the finish lock here: the look's mark alone, for the
    # landing's own look when it ends.
    later_look.mark(env)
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
        except Exception as exc:  # the sweep drives what this wake could not
            _say(f"{name}: it can't be driven now ({_words(exc)}); the sweep takes it up")
            continue


def notices_pass(*, by: str, settings, comms, env=None,
                 say: Callable[[str], None] | None = None) -> list[tuple[str, str | None]]:
    """The round notice timer's part: the self-start for every project where it is on,
    as each pass has run it, then the sweep for rows 3 to 6. Gives each of its steps,
    `SELF_START_STEP` and `SWEEP_STEP`, with None where it went through, else the words
    of its fault, for the timer's record to count and say: an error it raised, or for
    the sweep the round's name and the error of a round no other round's drive went
    through beside (`_drive_due`). `say` is given the line of each error the sweep stands for one
    round (stderr, as the driver, when left out); one step's fault stops neither."""
    found: list[tuple[str, str | None]] = []
    try:
        starting.start_ready(by=by, settings=settings, comms=comms, env=env)
    except UnfencedTest:
        raise
    except Exception as exc:  # one failed start cannot stop the sweep
        found.append((SELF_START_STEP, f"{type(exc).__name__}: {_words(exc)}"))
    else:
        found.append((SELF_START_STEP, None))
    try:
        _answers, _driven, fault = _drive_due((), settings=settings, comms=comms,
                                              start=False, env=env, say=say)
    except UnfencedTest:
        raise
    except Exception as exc:  # the next pass sweeps again
        found.append((SWEEP_STEP, f"{type(exc).__name__}: {_words(exc)}"))
    else:
        found.append((SWEEP_STEP, fault))
    return found


# -- the due set and drive_due ----------------------------------------------------------

def due_file(env=None):
    """The due set's file."""
    return paths.state_dir(env) / DUE_FILE


def _read_due(data: bytes | None, say: Callable[[str], None] | None = None) -> dict:
    """The due set from its file's bytes: `rounds` (each round's time, a bare number),
    `sweep_at` and `failed`. A file that can't be read is said through `say` and starts
    the set empty."""
    try:
        found = json.loads(data or b"{}")
    except (ValueError, UnicodeDecodeError) as exc:
        if say is not None:
            say(f"the due set's file can't be read ({exc}); it starts again empty")
        found = {}
    if not isinstance(found, dict):
        found = {}
    rounds = found.get("rounds")
    return {"rounds": dict(rounds) if isinstance(rounds, dict) else {},
            "sweep_at": found.get("sweep_at") if isinstance(found.get("sweep_at"),
                                                             (int, float)) else None,
            THROUGH_AT: _number(found.get(THROUGH_AT)),
            FAILED: _read_failed(found.get(FAILED))}


def _number(value) -> float | None:
    """`value` when it is a number of seconds, else None."""
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) \
        else None


def _read_failed(raw) -> dict[str, dict]:
    """The due file's `failed`, each entry `{count, since, id, words, told}`; an entry
    that can't be read is left out."""
    found: dict[str, dict] = {}
    if not isinstance(raw, dict):
        return found
    for name, entry in raw.items():
        if not isinstance(entry, dict):
            continue
        count = entry.get("count")
        if not isinstance(count, int) or isinstance(count, bool) or count < 1:
            continue
        told = entry.get("told")
        found[str(name)] = {
            "count": count,
            "since": entry.get("since") if isinstance(entry.get("since"), str) else None,
            "id": entry.get("id") if isinstance(entry.get("id"), str) else None,
            "words": str(entry.get("words") or ""),
            "told": ([str(one) for one in told if one] if isinstance(told, list)
                     else None)}
    return found


def _update_due(fn: Callable[[dict], dict], env=None,
                say: Callable[[str], None] | None = None) -> dict:
    kept: dict = {}

    def change(data):
        nonlocal kept
        kept = fn(_read_due(data, say))
        return json.dumps(kept, sort_keys=True).encode("utf-8")

    files.update(due_file(env), change)
    return kept


def open_rounds(settings=None, *, start: bool = True,
                say: Callable[[str], None] | None = None,
                leads_seen: dict[str, str | None] | None = None) -> list[str]:
    """Every open round of every project with a switch of the driver's on; without
    `start`, of every project with a switch of rows 3 to 6 on. A round that can't be
    read is passed over, its line given to `say` (stderr, as the driver, when left
    out); the doctor's row of its log names it. `leads_seen`, when given, gets the lead
    of each open round as read here, so a tell of the same call reads no round again."""
    settings = own.load() if settings is None else settings
    say = say or _say
    found = []
    homes, _unresolved = folders.homes(settings)
    for home in homes:
        if not _wanted(settings, home.project, start=start):
            continue
        for slug in folders.slugs(home.rounds_dir):
            name = f"{home.project}/{slug}"
            try:
                shown = showing.show(name, settings=settings, refresh=False)
            except RoundsError as exc:
                say(f"{name}: the sweep passes over it, as it can't be read "
                    f"({_words(exc)})")
                continue
            if shown.unreadable is not None:
                say(f"{name}: the sweep passes over it, as it can't be read "
                    f"({_words(shown.unreadable)})")
                continue
            if shown.state is not None and shown.state.status == states.OPEN:
                found.append(name)
                if leads_seen is not None:
                    lead = leads.of(shown.state, shown.project_lead)
                    leads_seen[name] = None if lead is None else str(lead["name"])
    return found


#: Why the end of a render the driver queued is recorded against no key.
_UNTOLD = "the tip the job was queued for is not told, so its end spends none"


def _ended_key(state, seen, ended: Mapping) -> tuple[list | None, str | None]:
    """The key a queue job's end is recorded against, and why there is none where the
    job's own tip can't be told. For a render the driver queued, the key at the tip the
    job itself was queued for, which its row gives (`tip`, the tip of the command the
    pull queued), where the driver's act queued the step at exactly that key; a row
    that gives no tip has no key, so the end spends no tip. A person's mark, and every
    other step, take the key as `seen` reads it now."""
    build = builds.current(state, str(ended.get("stage") or ""))
    if build is None:
        return None, None
    step = str(ended.get("step") or "")
    if step == render_step.RENDER:
        tip = ended.get("tip")
        own = (build.stage, step, tip) if isinstance(tip, str) and tip else None
        if own is not None and _driver_queued_at(state, build, own):
            return list(own), None
        if own is None and _drivers_mark(state, build, step):
            return None, _UNTOLD
    key = key_of(state, seen, build, step)
    return (None if key is None else list(key)), None


def _driver_queued_at(state, build, key: tuple) -> bool:
    """Whether a `drive.did` of the driver queued `key` since its step was last freed."""
    since = _freed_at(state, build, key[1])
    return any(event.get("type") == DID and event.get("act") == QUEUED
               and event.get("result") != REFUSED and tuple(event.get("key") or ()) == key
               and event.get("n", 0) > since for event in state.history)


def _drivers_mark(state, build, step: str) -> bool:
    """Whether the driver's act, not a person's mark, queued `step` of `build` last since
    the step was freed."""
    since = _freed_at(state, build, step)
    for event in reversed(state.history):
        if event.get("n", 0) <= since:
            break
        if (event.get("type") == step_workers.EVENT and event.get("stage") == build.stage
                and event.get("step") == step and event.get("actor") != ACTOR):
            return False
        if (event.get("type") == DID and event.get("stage") == build.stage
                and event.get("step") == step and event.get("act") == QUEUED
                and event.get("result") != REFUSED):
            return True
    return False


def record_ended(ended: Mapping, *, settings) -> bool:
    """Write the `drive.ended` of one queue job's end, once per job and run, with its
    key (`_ended_key`: a render the driver queued at the tip its row gives, else the tip
    read now) and the run's `launch` where given. Gives whether one was written."""
    name = str(ended["round"])
    project, slug = folders.split(name)
    home = folders.home(project, settings)
    job, run = str(ended.get("job") or ""), int(ended.get("run") or 1)
    shown = showing.show(f"{home.project}/{slug}", settings=settings, refresh=False)
    if shown.state is None:
        return False
    seen = checking.seen_of(shown.state, shown.name, settings=settings, run_trial=False)
    key, untold = _ended_key(shown.state, seen, ended)
    fields = {"stage": ended.get("stage"), "step": ended.get("step"), "job": job,
              "run": run, "state": ended.get("state"), "key": key}
    if untold is not None:
        fields["why"] = untold
    if ended.get("step") == render_step.RENDER and ended.get("state") in ("failed",
                                                                          "removed"):
        reason = _job_reason(job)
        if reason is not None:
            fields["reason"] = reason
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


def _job_reason(job: str) -> str | None:
    """The launcher's reason for how the queue job `job` ended, as its job rows carry
    it (launcher interface 16), None where the queue can't be read or names none."""
    read = queue_read.read(log.stamp(time.time() - 30 * 86400))
    if not read.ok:
        return None
    for one in read.jobs:
        if str(queue_read.field(one, "job_id") or "") == job:
            reason = queue_read.field(one, "reason")
            return reason.strip() if isinstance(reason, str) and reason.strip() else None
    return None


def _hand_in(ended: Mapping, *, settings, say: Callable[[str], None] = _say) -> None:
    """The hand-in of a build or fix job that ran, the first of: its run's hand-off
    file, when it can be read and holds a block; the round's build report when it holds
    a `## Hand-in` section and was written after the run started; else the end's own
    state (`done`, `failed`, `left` for `continuing`) with no block. A removed job made
    no pass, and hands in nothing."""
    if ended.get("step") not in (steps.BUILD, steps.FIX) or not ended.get("started") \
            or ended.get("state") == "removed":
        return
    name, stage = str(ended["round"]), str(ended["stage"])
    file = _handoff_with_block(ended.get("handoff"), say=say)
    state = None
    if file is None:
        file = _report_after(name, stage, ended.get("started"), settings=settings,
                             say=say)
    if file is None:
        state = {"continuing": "left"}.get(str(ended.get("state")), ended.get("state"))
        if state not in ("done", "failed", "left"):
            return
    try:
        hand_in.hand_in(name, stage, file, by=ACTOR, job=str(ended.get("job")),
                        run=int(ended.get("run") or 1), settings=settings, state=state)
    except UnfencedTest:
        raise
    except RoundsError as exc:
        say(f"{name} {stage}: job {ended.get('job')} was not handed in ({_words(exc)})")
        return


def _handoff_with_block(handoff: object, *,
                        say: Callable[[str], None] = _say) -> str | None:
    """The run's hand-off file `handoff`, when it can be read and holds a block; else
    None. A file that is there and can't be read is said."""
    if not handoff:
        return None
    try:
        text = Path(str(handoff)).read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return None
    except OSError as exc:
        say(f"the hand-off file {handoff} can't be read ({exc})")
        return None
    return str(handoff) if hand_in.parse(text) is not None else None


def _report_after(name: str, stage: str, started: object, *, settings,
                  say: Callable[[str], None] = _say) -> str | None:
    """The round's build report for `stage`, when it holds a `## Hand-in` section and
    was written after `started` (an ISO time or epoch seconds); else None. A report
    that is there and can't be read is said."""
    project, slug = folders.split(name)
    path = Path(folders.home(project, settings).rounds_dir) / slug / briefing.report_name(stage)
    try:
        written = path.stat().st_mtime
        text = path.read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return None
    except OSError as exc:
        say(f"{name} {stage}: its build report {path} can't be read ({exc})")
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
    back` with the reason (`lock`, `per-tick`, or the error). This call is the queue's
    tick: its look alone starts the builds put-off items name."""
    settings = own.load() if settings is None else settings
    return _drive_due(ended, settings=settings, comms=comms, start=True, tick=True)[0]


def drive_rounds(*, settings=None, comms=telling.LOAD) -> list[Driven]:
    """Drive the rounds due, the sweep's included, up to `drive.per_tick`, as
    `drive_due` does with no job ended: one `Driven` for each round it took up, with
    `put_back` and why for each it left due."""
    settings = own.load() if settings is None else settings
    return _drive_due((), settings=settings, comms=comms, start=True)[1]


def _drive_due(ended: Sequence[Mapping], *, settings, comms, start: bool, env=None,
               say: Callable[[str], None] | None = None, tick: bool = False
               ) -> tuple[list[dict], list[Driven], str | None]:
    """`drive_due`'s work: the answers, each round taken up, and the call's own fault:
    for a round put back with an error that no other round's drive went through beside,
    nor since it was last put back, and that has no count yet, its name and the error's
    words, else None. `say` is given the line of each error (stderr, as the driver, when
    left out)."""
    say = say or _say
    first: list[str] = []
    errors: dict[str, str] = {}
    for one in ended:
        name = str(one.get("round") or "")
        try:
            record_ended(one, settings=settings)
            _hand_in(one, settings=settings, say=say)
        except UnfencedTest:
            raise
        except (RoundsError, OSError, ValueError, KeyError) as exc:
            errors[name] = _words(exc)
            say(f"{name}: the end of job {one.get('job')} can't be recorded or handed "
                f"in ({errors[name]})")
        if name and name not in first:
            first.append(name)
    # The look runs at every tick and pass, before any switch is read; only the queue's
    # tick (`tick`) lets it start a build an item names.
    later_look.look(settings=settings, comms=comms, env=env, say=say, tick=tick)
    if not first and not _any_wanted(settings, start=start):
        return [], [], None
    now = time.time()
    minutes = settings["drive.sweep_minutes"]
    seen: dict[str, str | None] = {}
    swept = (open_rounds(settings, start=start, say=say, leads_seen=seen)
             if _sweep_due(_peek_due(env, say), now, minutes) else None)

    def add(due):
        sweep = swept is not None and _sweep_due(due, now, minutes)
        for name in (*first, *(swept if sweep else ())):
            due["rounds"].setdefault(name, now)
        if sweep:
            due["sweep_at"] = now
            listed = {*first, *swept}
            for name in [one for one in due[FAILED]
                         if one not in listed and one not in due["rounds"]]:
                due[FAILED].pop(name)
        return due

    due = _update_due(add, env, say)
    order = [*first, *sorted((name for name in due["rounds"] if name not in first
                              and not _start_alone(settings, name, start=start)),
                             key=lambda name: due["rounds"][name])]
    per_tick = max(int(settings["drive.per_tick"]), 1)
    answers: dict[str, str | None] = {}
    driven: list[Driven] = []
    faulted: dict[str, str] = {}
    neither: set[str] = set()
    through = False
    for count, name in enumerate(order):
        if count >= per_tick:
            answers[name] = PER_TICK
            continue
        if name in errors:
            answers[name] = faulted[name] = errors[name]
            driven.append(Driven(name, put_back=errors[name]))
            continue
        try:
            if _wanted(settings, folders.split(name)[0], start=start):
                one = drive(name, settings=settings, start=start, comms=comms,
                            say_fault=say)
                answers[name] = one.put_back
                driven.append(one)
                if one.put_back is None:
                    through = True
                    if _refused_in(one):
                        neither.add(name)
                else:
                    neither.add(name)
            else:
                answers[name] = None
        except UnfencedTest:
            raise
        except NoRound:
            answers[name] = None
        except Refused as exc:  # a gate's refusal: told where it is a verb's
            answers[name] = faulted[name] = _words(exc)
            neither.add(name)
            driven.append(Driven(name, put_back=answers[name]))
            say(f"{name}: its drive was refused ({answers[name]}); it stays due")
        except Exception as exc:  # the round stays due and is driven again
            answers[name] = faulted[name] = _words(exc)
            driven.append(Driven(name, put_back=answers[name]))
            say(f"{name}: its drive failed ({type(exc).__name__}: {answers[name]}); it "
                "stays due, behind the rounds that wait")
    counted: set[str] = set()
    owed: list[str] = []

    def settle(due):
        counted.clear()
        owed.clear()
        later = max(time.time(), now)
        stamp = log.stamp(now)
        failed = due[FAILED]
        since = due[THROUGH_AT]
        put_back = dict(due["rounds"])
        for name, why in answers.items():
            if why is None:
                due["rounds"].pop(name, None)
                if name not in neither:
                    failed.pop(name, None)
            elif name in faulted:
                due["rounds"][name] = later
            else:
                due["rounds"].setdefault(name, now)
        for name, words in faulted.items():
            entry = failed.get(name)
            if name in neither or not (through or entry or _through_since(
                    since, put_back.get(name))):
                continue
            entry = dict(entry or {"count": 0, "since": stamp, "id": secrets.token_hex(6),
                                   "told": None})
            entry["count"] += 1
            entry["words"] = words
            failed[name] = entry
            counted.add(name)
            if entry["count"] >= TELL_AT and entry.get("told") is None:
                owed.append(name)
        if through:
            due[THROUGH_AT] = now
        return due

    settled = _update_due(settle, env, say)
    if owed:
        _tell_failed(owed, settled[FAILED], settings=settings, comms=comms, env=env,
                     say=say, seen=seen)
    fault = next((f"{name}: {words}" for name, words in faulted.items()
                  if name not in neither and name not in counted), None)
    return ([{"job": one.get("job"), "run": one.get("run"), "round": one.get("round"),
              "answer": DRIVEN if answers.get(str(one.get("round"))) is None else PUT_BACK,
              "reason": answers.get(str(one.get("round")))} for one in ended], driven,
            fault)


def _through_since(through_at: float | None, put_back: object) -> bool:
    """Whether a drive ran to its end at `through_at` in a call after the round was put
    back, or made due, at `put_back`."""
    return through_at is not None and isinstance(put_back, (int, float)) \
        and through_at > put_back


def _refused_in(driven: Driven) -> bool:
    """Whether a drive that ran to its end met a refusal it told: a verb's (`REFUSED`)
    or the self-start's (a start with a code)."""
    return any(one.act == REFUSED or (one.act == STARTED and one.code)
               for one in driven.decisions)


def _tell_failed(names: Sequence[str], failed: Mapping[str, dict], *, settings, comms,
                 env, say: Callable[[str], None],
                 seen: Mapping[str, str | None]) -> None:
    """Tell the lead of each of `names` once for its streak in `failed`, and mark it
    told in the due file; a round with no lead is marked told to nobody. `seen` holds
    the leads the call's sweep read, so their rounds are not read again. Without comms
    nothing is sent or marked: the doctor shows the count."""
    try:
        api = telling.comms_api() if comms is telling.LOAD else comms
    except UnfencedTest:
        raise
    except Exception as exc:  # noqa: BLE001 -- the doctor shows the count
        say(f"comms can't be loaded, so no round the driver can't drive is told: "
            f"{_words(exc)}")
        return
    if api is None:
        return
    marks: dict[str, tuple[str | None, list[str]]] = {}
    for name in names:
        entry = failed.get(name) or {}
        lead = seen[name] if name in seen else lead_of(name, settings=settings)
        if lead is None:
            say(f"{name}: nobody is named to hear that the driver can't drive it: its "
                "round names no lead, nor does its project")
            marks[name] = (entry.get("id"), [])
            continue
        key = (FAILED_KEY, name, str(entry.get("since") or ""), str(entry.get("id") or ""))
        try:
            api.tell(telling.MODULE, telling.SENDER, key, [lead], _failed_text(name, entry),
                     retry_reserved=True, fields={"round_name": name})
        except UnfencedTest:
            raise
        except Exception as exc:  # noqa: BLE001 -- not marked, so the next call tells it
            say(f"{name}: {lead} can't be told yet that the driver can't drive it "
                f"({_words(exc)})")
            continue
        marks[name] = (entry.get("id"), [lead])
    if not marks:
        return

    def mark(due):
        for name, (streak, told) in marks.items():
            entry = due[FAILED].get(name)
            if entry is not None and entry.get("id") == streak:
                entry["told"] = told
        return due

    _update_due(mark, env, say)


def _failed_text(name: str, entry: Mapping) -> str:
    when = (times.near(entry["since"]) if isinstance(entry.get("since"), str)
            else "an unknown time")
    return (f"{name}: the driver could not drive it {entry.get('count')} times in a row, "
            f"since {when}: {entry.get('words')}. It stays due and is tried again at each "
            "call, behind the rounds that wait; this is said once until a drive of it "
            f"goes through. Mend what the words name; moxi doctor's row notice timer "
            f"names it, and moxi rounds drive {name} tries it now.")


def lead_of(name: str, *, settings) -> str | None:
    """The lead of the round `name` to tell (`leads.of`), read once; the project's lead
    when the round can't be read, None when neither names one."""
    try:
        shown = showing.show(name, settings=settings, refresh=False)
        if shown.state is not None:
            found = leads.of(shown.state, shown.project_lead)
            return None if found is None else str(found["name"])
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 -- the project's lead stands in
        pass
    try:
        return folders.home(name.partition("/")[0], settings).lead
    except UnfencedTest:
        raise
    except RoundsError:
        return None


def due_leads(*, settings, env=None) -> list[str]:
    """The lead of each round in the due set, each once, oldest first: whom the notice
    timer's failed passes are told to when no queue owner is set."""
    due = _peek_due(env)
    found = []
    for name in sorted(due["rounds"], key=lambda one: due["rounds"][one]):
        lead = lead_of(name, settings=settings)
        if lead:
            found.append(lead)
    return list(dict.fromkeys(found))


def failed_rounds(env=None) -> dict[str, dict]:
    """The rounds the driver put back with an error, as the due file counts them, each
    `{count, since, id, words, told}`; read without the file's lock."""
    return _peek_due(env)[FAILED]


def _wanted(settings, project: str, *, start: bool) -> bool:
    """Whether a drive with or without row 1 (`start`) has anything to do in `project`."""
    return any_on(settings, project) if start else _rows_on(settings, project)


def _start_alone(settings, name: str, *, start: bool) -> bool:
    """Whether the round `name` is one only a call with row 1 drives, and this is a call
    without it: the call then leaves the round in the due set as it is, its count with
    it, for a call that drives it."""
    project = name.partition("/")[0]
    return not start and any_on(settings, project) and not _rows_on(settings, project)


def _any_wanted(settings, *, start: bool) -> bool:
    homes, _unresolved = folders.homes(settings)
    return any(_wanted(settings, home.project, start=start) for home in homes)


def _sweep_due(due: Mapping, now: float, minutes) -> bool:
    """Whether the sweep is due at `now` by the due set `due`."""
    at = due["sweep_at"]
    return bool(minutes) and (at is None or now - at >= minutes * 60)


def _peek_due(env=None, say: Callable[[str], None] | None = None) -> dict:
    """The due set as its file holds it now, read without its lock. A file that is
    there and can't be read is said through `say`."""
    try:
        return _read_due(due_file(env).read_bytes(), say)
    except FileNotFoundError:
        return _read_due(None)
    except OSError as exc:
        if say is not None:
            say(f"the due set's file can't be read ({exc})")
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
    "FAILED",
    "FAILED_KEY",
    "FIX_PASSES",
    "LAND_COMMAND",
    "LAND_FIELDS",
    "LOCK",
    "MARKED",
    "NO_LAUNCHER",
    "NOT_HERE",
    "PASSES",
    "PER_TICK",
    "PUT_BACK",
    "QUEUED",
    "REFUSED",
    "SELF_START_STEP",
    "SETTING",
    "SLICES",
    "SPENDS",
    "START_AT_HAND_IN",
    "STARTED",
    "SWEEP_STEP",
    "TELL_AT",
    "THROUGH_AT",
    "TOLD",
    "WOULD_QUEUE",
    "after_finish",
    "after_writes",
    "any_on",
    "done_at_tip",
    "drive",
    "drive_due",
    "drive_lock",
    "drive_rounds",
    "due_file",
    "due_leads",
    "failed_rounds",
    "filled_command",
    "fix_passes",
    "held_by",
    "holds",
    "is_on",
    "key_of",
    "land_command",
    "lead_of",
    "lines",
    "notices_pass",
    "open_rounds",
    "pictures_due",
    "pictures_line",
    "pictures_on",
    "pictures_said",
    "queued_line",
    "record_ended",
    "render_command",
    "spent_by",
    "starts_pictures",
]
