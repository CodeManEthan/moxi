"""A build's usage: the guess saved at its commission and the close at its end, in usage.

rounds reaches usage only through `moxi.modules.load("usage", interface=24)`, asking
`moxi.modules.available("usage")` first, and imports nothing of it otherwise. Without
usage, or with an older one, nothing here writes or prints anything, and every rounds
write goes through as it does without it.

**The group** of a build is `<round>:<stage>` (`group`): the round's full name, which
holds its project, and the stage. A round's own steps, with no stage, have no group. A
stage commissioned again opens its group again: each commission is one opening, which
starts at the commission's time, so a dropped build's runs stay with its own opening.

**The part names** (`BUILDING`): the label names a build's building runs carry, the
round step's `builder/build` and a brief line's `build`. They are the part of every guess
saved here and of every range read here. A fix (`builder/fix`, `fix`) is not building.

**At a commission** (`after_write`, given the events a write appended and the whole log
after it): the ended builds of the stage are closed first where usage has no close of
them, then the repo's usual ranges as they stand are saved as the new opening's guess
(usage's `guess_group`).

**At an end** (`after_write` for a finish or a drop, `after_landing` for a landing the
merge queue's lander recorded, once it has let go of the finish lock): a dropped build's
opening is closed as dropped. A landed build's is closed with every agent run made for
it (`gather`): the launch of each session that claimed the build, gave a verdict on it
or ended a driven step of it, from the round's log; and each agent run of each queue job
the launcher ties to the build by its round step or by rounds' brief line (the launcher's
`stage_jobs` at interface 19). A run with no label gets the build's, under the part its
step gives (`<role>/<step>`, as the launcher labels a round step's run), read first from
the step it ran (a `drive.ended`, its queue job's round step) and only then from a
verdict's step or a claim's role; a claim in the builder's role, which builds, fixes and
merges, gives the role alone, so a fix or a merge run is never labelled building. Then its result is saved, with the number of
cloud checks rounds sent for it (`check.sent` that started a session or may have). The
close and the result are two calls; `close` makes whichever is not on record, so a call
that failed is made again the next time it runs.

A build is saved incomplete (`missing_runs`) once where its builder's run is no counted
queue run: none of its runs holds a building label afterwards (built in the cloud or by
hand, its build job removed, or only runs in the builder's role whose step the log can't
tell). It is also saved incomplete for each claim in its log by a session that was not
a queue run (one with no launch id), each run usage has no record of, and
once more when the queue's jobs can't be read: the launcher is not installed or is
older, or the build was commissioned longer ago than the queue keeps ended jobs (its
`queue.keep_days`, `KEEP_DAYS` where it can't be read). A queue job that runs a command
has no agent run and makes nothing incomplete. A launcher whose read fails makes no
close: it is made again later.

**The one pass** (`first_pass`) closes, from the same sources, every build of every
project's rounds that landed in the `PASS_DAYS` days before it runs, each with a result
and no guess, so a project with a history has usual ranges from its first day. The
notice timer's pass runs it while it reads rounds (`notices.tell_stalls`), once: when
every build it read is closed it writes its mark (`pass_mark`) and from then on reads
nothing. A build already closed is left as it is, so
a pass that is stopped or fails part way is taken up again by the next one and closes
nothing twice.

**The line in `moxi rounds show`** (`show_lines`), for people only: one line per open
build with the range saved as its guess, in points of each account's week the repo's
builds ran on, "if it all ran there", "cloud checks not counted"; "usual usage not known
yet" while the range rests on too few builds, "<account>: rate not steady yet" where usage
gives no figure, and "no guess was saved" for a build with none. It is printed only to a
reader with no launch stamp, usage's `CLI_ENV` or the launcher's request id: a person at
the terminal or a session a person opened by hand. No launched agent gets it, whatever its
usage level, and it is in no data rounds gives: not in the round's JSON, its read API,
the connector, a brief, a commission block, a start text or a queue message. Reading the
lines also closes the round's landed builds of the last `PASS_DAYS` days that usage has
no result of, as a close that failed is made again.

**The words of a landed build** (`landed_words`), for the Rounds page alone: how its
result stood against the guess saved at its commission, as usage's `held` says it
(inside, above or below its usual range; "not known" with "at least" for an incomplete
one under the range's high end), with its figure and the saved range in points of each
account's week its runs ran on, "if it had all run there"; its figure and `NO_GUESS`
or `NO_RANGE_YET` where it was not judged; `NOT_COUNTED` where rounds sent a cloud
check for it; none with no result on record.

The calls are made after the round's write, outside its lock, and never raise but the
test fence's refusal: a usage that is missing, older or failing leaves the round's own
write as it is, and at a commission no guess is saved.
"""

from __future__ import annotations

import math
import os
import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime

from moxi import modules

from . import flows, log, queue_read, usual_time
from . import state as states
from .errors import UnfencedTest

#: usage's interface that saves a guess and a result for each opening of a group.
INTERFACE = 24
#: The label names of a build's building part: a round step's and a brief line's.
BUILDING = ("builder/build", "build")
#: The launcher's interface whose `stage_jobs` gives each job's agent run ids.
LAUNCHER_INTERFACE = 19
#: How many days the launcher's queue keeps ended jobs where its setting can't be read.
KEEP_DAYS = 90
#: The part of a run tied to the build with no step or role of its own.
OTHER = "other"
#: How many days back the one pass closes landed builds.
PASS_DAYS = 90
#: The mark the one pass writes once every build it read is closed, in rounds' state.
PASS_MARK = "usage-first-pass"
#: How a build ended, as its opening is closed.
FINISHED = "finished"
DROPPED = "dropped"

_COMMISSION = "build.commissioned"
_ENDS = {"finish.done": FINISHED, "build.dropped": DROPPED}
_ROUND_DROPPED = "round.dropped"
#: The records whose `launch` names a run made for the build.
_LAUNCHES = ("build.claimed", "verdict.recorded", "drive.ended")
_CLAIM = "build.claimed"
_DRIVEN = "drive.ended"
#: How sure a source is of a run's part, surest first: the step it ran (a driven step's
#: end or its queue job's round step), a verdict's step, a claim's role, a brief line.
_BY_STEP, _BY_VERDICT, _BY_ROLE, _BY_LINE = range(4)
#: The outcomes of a cloud check's send that started a session or may have.
_SENT = ("started", "unclear")
_KEEP_KEY = "queue.keep_days"
_DAY_S = 24 * 60 * 60


@dataclass(frozen=True)
class Span:
    """One build of a round's log: its `stage`, the `repo` it was made in, `n` the line
    of its commission and `opened_at` its time (seconds since the epoch), the `events`
    of its stage written while it was open, its end, `FINISHED` or `DROPPED` (None while
    it is open), and `closed_at`, the end's time."""

    stage: str
    repo: str
    n: int
    opened_at: float
    events: tuple[dict, ...] = field(default=(), repr=False)
    ended: str | None = None
    closed_at: float | None = None


def group(name: str, stage: str) -> str:
    """The usage group of the build of the round `name`'s `stage`."""
    return f"{name}:{stage}"


def usage_api():
    """usage's API at `INTERFACE`, or None where usage is not installed, is older or
    can't be loaded."""
    try:
        if not modules.available("usage"):
            return None
        found = modules.load("usage", interface=INTERFACE)
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 -- a usage that won't load saves nothing
        return None
    return found.api if getattr(found, "ok", False) else None


def epoch(text) -> float | None:
    """A log's `at` as seconds since the epoch; None where it is not a time with a zone."""
    if not isinstance(text, str) or not text:
        return None
    try:
        found = datetime.fromisoformat(text)
    except ValueError:
        return None
    return found.timestamp() if found.tzinfo is not None else None


def spans(history: Iterable[Mapping]) -> tuple[Span, ...]:
    """Every build of the events `history` with a commission time, in the order
    commissioned, each ended by its `finish.done`, its `build.dropped` or its round's
    `round.dropped`; after a new commission of a stage its records go to the new build,
    as `builds.builds` reads them."""
    found: list[dict] = []
    open_by_stage: dict[str, dict] = {}

    def end(one: dict, how: str, event: Mapping) -> None:
        one["ended"], one["closed_at"] = how, epoch(event.get("at"))

    for event in history:
        kind = event.get("type")
        if kind == _ROUND_DROPPED:
            for one in open_by_stage.values():
                end(one, DROPPED, event)
            open_by_stage.clear()
            continue
        stage = event.get("stage")
        if not isinstance(stage, str):
            continue
        if kind == _COMMISSION:
            at = epoch(event.get("at"))
            repo = event.get("repo")
            if at is None or not isinstance(repo, str) or not repo:
                open_by_stage.pop(stage, None)
                continue
            one = {"stage": stage, "repo": repo, "n": event.get("n"), "opened_at": at,
                   "events": [], "ended": None, "closed_at": None}
            found.append(one)
            open_by_stage[stage] = one
            continue
        one = open_by_stage.get(stage)
        if one is None:
            continue
        one["events"].append(dict(event))
        if kind in _ENDS:
            end(one, _ENDS[kind], event)
            del open_by_stage[stage]
    return tuple(Span(stage=one["stage"], repo=one["repo"], n=one["n"],
                      opened_at=one["opened_at"], events=tuple(one["events"]),
                      ended=one["ended"], closed_at=one["closed_at"])
                 for one in found)


def guess(name: str, span: Span, *, usage) -> bool:
    """Save the usual ranges of `span`'s repo as they stand as the guess of its opening,
    the building part made of `BUILDING`. Whether a guess is on record afterwards."""
    try:
        usage.guess_group(group(name, span.stage), span.repo, opened_at=span.opened_at,
                          parts=BUILDING)
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 -- a guess that can't be saved is not saved
        return False
    return True


def close_dropped(name: str, span: Span, *, usage) -> bool:
    """Close the opening of the dropped build `span` as dropped where usage has it open
    or has none (a whole opening from its commission to its drop). Whether it is closed
    afterwards."""
    if span.ended != DROPPED or span.closed_at is None:
        return False
    try:
        held = _record(usage, name, span)
        if held is not None and not held.opening.is_open:
            return True
        usage.close_group(group(name, span.stage), max(span.closed_at, span.opened_at),
                          opened_at=span.opened_at, outcome=usage.GROUP_DROPPED)
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 -- a close that failed is made again later
        return False
    return True


def _record(usage, name: str, span: Span):
    """usage's record of `span`'s opening, None where it has none."""
    label = group(name, span.stage)
    return record_at(usage.group_records(label), label, span.opened_at)


def record_at(records: Iterable, label: str, opened_at: float | None):
    """The record among usage's `records` of the opening of the group `label` made at
    `opened_at`, its build's commission time as `spans` reads it; None where none is, or
    with no time."""
    if opened_at is None:
        return None
    return next((one for one in records if one.opening.group == label
                 and one.opening.opened_at == opened_at), None)


def launcher_api():
    """The launcher's API at `LAUNCHER_INTERFACE`, or None where it is not installed, is
    older or can't be loaded."""
    try:
        if not modules.available("launcher"):
            return None
        found = modules.load("launcher", interface=LAUNCHER_INTERFACE)
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 -- a launcher that won't load reads no jobs
        return None
    return found.api if getattr(found, "ok", False) else None


def keep_days() -> int:
    """How many days the launcher's queue keeps ended jobs: its `queue.keep_days`, 1 to
    365, else `KEEP_DAYS`."""
    try:
        from moxi import config

        found = modules.announced("launcher")
        schema = config.schema_for(found) if getattr(found, "ok", False) else None
        if schema is None:
            return KEEP_DAYS
        value = config.load("launcher", schema)[_KEEP_KEY]
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 -- the launcher's default stands
        return KEEP_DAYS
    if isinstance(value, bool) or not isinstance(value, int):
        return KEEP_DAYS
    return min(365, max(1, value))


def flow_steps(history: Iterable[Mapping]) -> list[dict]:
    """The step entries of the flow the round of the events `history` follows; none
    where its log can't be folded."""
    try:
        return list(states.fold(list(history)).steps)
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 -- a run's part falls back to its step alone
        return []


def step_part(step, steps) -> str:
    """The part of a run of `step` in a flow whose entries are `steps`: `<role>/<step>`
    with the role the flow's entry names, the step alone where it names none."""
    if not isinstance(step, str) or not step:
        return OTHER
    entry = flows.entry_of(steps, step)
    by = None if entry is None else entry.get("by")
    return f"{by}/{step}" if isinstance(by, str) and by else step


def _role_part(role, steps) -> str:
    """The part of a claim in `role`: the first step of the flow the role works; the
    role alone for the builder's role (`usual_time.builder_role`), whose runs build, fix
    and merge, since a claim does not say which of them its run did."""
    if not isinstance(role, str) or not role:
        return OTHER
    if role == usual_time.builder_role(steps):
        return role
    for one in steps:
        if one.get("by") == role and isinstance(one.get("step"), str):
            return f"{role}/{one['step']}"
    return role


def _held_part(held) -> str | None:
    """The part of the label `label_run` answered, None where it gave none."""
    part = getattr(held, "part", None)
    if part is None and isinstance(held, tuple) and len(held) == 2:
        part = held[1]
    return part if isinstance(part, str) else None


def _launch(event: Mapping) -> str | None:
    found = event.get("launch")
    return found.strip() or None if isinstance(found, str) else None


def cloud_checks(span: Span) -> int:
    """How many cloud checks rounds sent for the build: each send that started a cloud
    session or may have."""
    return sum(1 for event in span.events
               if event.get("type") == "check.sent" and event.get("outcome") in _SENT)


def jobs_of(name: str, span: Span, *, launcher) -> tuple[dict, ...] | None:
    """The launcher's queue jobs tied to `span`'s build, by their round step or by
    rounds' brief line, open or ended since its commission; None where the queue can't
    be read for it: no launcher, or the build older than the queue keeps its jobs.
    Raises where the read fails."""
    if launcher is None:
        return None
    rows = queue_read.stage_jobs_of(launcher, log.stamp(span.opened_at))
    found = []
    for row in rows:
        row = dict(row) if isinstance(row, Mapping) else dict(vars(row))
        by_step = row.get("round") == name and row.get("stage") == span.stage
        by_brief = (not row.get("round") and row.get("brief_round") == name
                    and row.get("brief_stage") == span.stage)
        if by_step or by_brief:
            found.append(row)
    return tuple(found)


def gather(name: str, span: Span, steps, *, usage, launcher,
           now: float | None = None) -> int:
    """Label each agent run made for `span`'s build that has no label, and return how
    many of its runs make it incomplete (`missing_runs`).

    A run's part comes from the step it ran, a `drive.ended` or its queue job's round
    step, before what a claim or a verdict says of it: a fix or a merge run that claims
    in the builder's role keeps its own part. The build counts its builder's run only
    where one of its runs holds a building label (`BUILDING`) afterwards: the launcher's
    at the run's start, or one given here from a `build` step. Where none does (built in
    the cloud or by hand, its build job removed, or a run in the builder's role whose
    step the log can't tell), the builder's run is one run missing."""
    runs: dict[str, tuple[int, str]] = {}
    missing = 0

    def add(run: str, rank: int, part: str) -> None:
        held = runs.get(run)
        if held is None or rank < held[0]:
            runs[run] = (rank, part)

    for event in span.events:
        kind = event.get("type")
        if kind not in _LAUNCHES:
            continue
        launch = _launch(event)
        if launch is None:
            missing += kind == _CLAIM
            continue
        if kind == _CLAIM:
            add(launch, _BY_ROLE, _role_part(event.get("role"), steps))
        else:
            add(launch, _BY_STEP if kind == _DRIVEN else _BY_VERDICT,
                step_part(event.get("step"), steps))
    at = time.time() if now is None else now
    jobs = jobs_of(name, span, launcher=launcher)
    if jobs is None or span.opened_at < at - keep_days() * _DAY_S:
        missing += 1
    for job in jobs or ():
        step = job.get("step")
        rank, part = (_BY_STEP, step_part(step, steps)) if step else (_BY_LINE, OTHER)
        for run in job.get("run_ids") or ():
            if isinstance(run, str) and run.strip():
                add(run.strip(), rank, part)
    label = group(name, span.stage)
    built = False
    for run, (_rank, part) in runs.items():
        held = usage.label_run(run, label, part)
        missing += held is None
        # A building run usage has no record of is missing already, and once only.
        built = built or (part if held is None else _held_part(held)) in BUILDING
    return missing + (not built)


def close(name: str, span: Span, steps, *, usage, launcher=None,
          now: float | None = None) -> bool:
    """Close `span`'s opening as its build ended and, for a landed build, save its
    result, each where usage has none on record. Whether both are on record afterwards.
    Never raises but the test fence's refusal."""
    if span.ended == DROPPED:
        return close_dropped(name, span, usage=usage)
    if span.ended != FINISHED or span.closed_at is None:
        return False
    label = group(name, span.stage)
    try:
        held = _record(usage, name, span)
        if held is not None and held.result is not None:
            return True
        if held is None or held.opening.is_open:
            missing = gather(name, span, steps, usage=usage, launcher=launcher, now=now)
            usage.close_group(label, max(span.closed_at, span.opened_at),
                              opened_at=span.opened_at, outcome=usage.GROUP_FINISHED,
                              missing_runs=missing)
        usage.save_result(label, opened_at=span.opened_at, repo=span.repo,
                          cloud_checks=cloud_checks(span))
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 -- a close that failed is made again later
        return False
    return True


def after_landing(name: str, stage: str, *, settings=None, usage=None,
                  launcher=None) -> None:
    """Close the ended builds of the round `name`'s `stage` in usage as its log stands
    now, read without a lock: for a landing written by the merge queue's lander, once it
    has let go of the finish lock. Never raises but the test fence's refusal."""
    try:
        usage = usage_api() if usage is None else usage
        if usage is None:
            return
        from . import folders, needs
        from . import settings as own

        project, slug = folders.split(name)
        home = needs.home(project, own.load() if settings is None else settings)
        history = log.read(log.round_log(home.round_dir(slug)))
        steps = flow_steps(history)
        launcher = launcher_api() if launcher is None else launcher
        for one in spans(history):
            if one.stage == stage and one.ended is not None:
                close(name, one, steps, usage=usage, launcher=launcher)
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 -- usage never stops the lander
        return


#: The words of the line, as the page says them.
NOT_KNOWN = "usual usage not known yet"
NO_GUESS = "no guess was saved"
NOT_COUNTED = "cloud checks not counted"
NOT_STEADY = "rate not steady yet"
NO_RATE = "no account its builds ran on has a weekly rate yet"
OUTSIDE = "builds made outside the queue are not counted"


def is_person(env: Mapping[str, str] | None = None, *, usage) -> bool:
    """Whether the reader of `env` (this process's when None) has no launch stamp: no
    usage level (`CLI_ENV`) and no launcher request id."""
    from . import acts

    source = os.environ if env is None else env
    stamp = getattr(usage, "CLI_ENV", None)
    if not isinstance(stamp, str) or not stamp or stamp in source:
        return False
    return acts.launch_id(source) is None


def _point(value: float) -> str:
    return "under 0.1" if value < 0.1 else f"{value:.1f}"


def _points(low: float, high: float) -> str:
    """A range of points as words: `0.1 to 0.5`, `under 0.1 to 0.3`, one figure where
    its ends read alike, and `under 0.1` where both ends are under 0.1."""
    if high < 0.1 or _point(low) == _point(high):
        return _point(high)
    return f"{_point(low)} to {_point(high)}"


def range_words(whole, ranges, rates, *, usage, landed: int = 0) -> str:
    """The words of the usual usage range `whole`, in points of the week of each
    account its repo's builds ran on (`ranges`, as `usual_ranges` gives them) at the
    accounts' weekly `rates`: one part per account, never added across accounts;
    `NOT_KNOWN` while it rests on too few builds, with `OUTSIDE` where none of the
    `landed` builds it was made from had every run counted."""
    if whole is None or not whole.is_known:
        if whole is not None and landed > 0 and whole.builds == 0:
            return f"{NOT_KNOWN}: {OUTSIDE}"
        return NOT_KNOWN
    said = []
    for one in usage.range_figures(replace(ranges, whole=whole), rates):
        if one.low is None or one.high is None:
            said.append(f"{one.account_name}: {one.reason or NOT_STEADY}")
        else:
            said.append(f"usually {_points(one.low, one.high)} of the 100 points of "
                        f"{one.account_name}'s week, if it all ran there")
    if not said:
        said.append(NO_RATE)
    return "; ".join([*said, NOT_COUNTED])


def usual_words(record, ranges, rates, *, usage) -> str:
    """The words of one open build's usual usage, from its saved guess (`record`), the
    accounts its repo's builds ran on (`ranges`) and the accounts' weekly rates."""
    if record is None or record.guess is None:
        return NO_GUESS
    return range_words(record.guess.whole, ranges, rates, usage=usage,
                       landed=getattr(record.guess, "landed", 0))


def rests_on(whole, landed: int) -> str:
    """What the usual usage range `whole` rests on, the longer form of its words: how
    many of the last `landed` builds it was made from, how many were left out and why,
    and that cloud checks are not counted; empty without a range."""
    if whole is None:
        return ""
    builds = whole.builds
    if not whole.is_known and landed <= 0:
        return (f"A usual usage is shown from {whole.needed} landed builds with every run "
                f"counted; none is on record yet. {NOT_COUNTED.capitalize()}: rounds sends "
                "them where no run record is kept.")
    if whole.is_known:
        said = f"Usual usage from {builds} of the last {landed} landed builds"
    else:
        said = (f"A usual usage is shown from {whole.needed} landed builds with every run "
                f"counted; {builds} of the last {landed} have it")
    left = landed - builds
    if left > 0:
        said += (f"; {left} left out, as not every run of theirs was counted: "
                 f"{OUTSIDE}, nor are runs with no token count")
    return f"{said}. {NOT_COUNTED.capitalize()}: rounds sends them where no run record is kept."


#: How a landed build's result stood against its guess, as usage's `held` says it.
_JUDGED = ("inside", "above", "below")
_HELD_NOT_KNOWN, _HELD_NO_GUESS, _HELD_NO_RANGE = "not known", "no guess", "no range"
#: The words of a landed build whose guess was saved with no range.
NO_RANGE_YET = "no usual range was known yet"
#: A lower bound under a tenth of a point.
_UNDER_COUNTED = "under 0.1 counted"


def _used(value: float, *, is_lower_bound: bool) -> str:
    """A landed build's figure in points: `about 0.3`, `under 0.1`; a lower bound reads
    `at least 0.3`, rounded down, and `under 0.1 counted` below a tenth."""
    if is_lower_bound:
        low = math.floor(round(value * 10, 6)) / 10
        return _UNDER_COUNTED if low < 0.1 else f"at least {low:.1f}"
    return _point(value) if value < 0.1 else f"about {value:.1f}"


def landed_words(record, rates, *, usage) -> tuple[str, str] | None:
    """The words of a landed build's usage and their longer form, from usage's record of
    its opening (`record`) and the accounts' weekly `rates`: how it held against its
    saved guess, as usage's `held` says it, with its figure and the saved range in points
    of the week of each account its counted runs ran on, at today's typical rate, as if
    it had all run there, one part per account and never added; `NOT_STEADY` in place of
    an account's figures where its rate is not steady, and `NOT_COUNTED` where rounds
    sent a cloud check for it. None with no result on record, or none to show."""
    if record is None or getattr(record, "result", None) is None:
        return None
    state = usage.held(record).state
    if state not in (*_JUDGED, _HELD_NOT_KNOWN, _HELD_NO_GUESS, _HELD_NO_RANGE):
        return None
    result = record.result
    lower = not result.is_complete or result.total is None
    figures, reasons = [], []
    for one in usage.week_figures(record, rates):
        if one.used is None:
            if one.reason:
                reasons.append(f"{one.account_name}: {one.reason}")
            continue
        said = (f"{_used(one.used, is_lower_bound=lower)} of the 100 points of "
                f"{one.account_name}'s week, if it had all run there")
        if one.low is not None and one.high is not None:
            said += f" (usual: {_points(one.low, one.high)})"
        figures.append(said)
    head = {_HELD_NOT_KNOWN: "not known", _HELD_NO_GUESS: "",
            _HELD_NO_RANGE: ""}.get(state, f"{state} its usual range")
    if head:
        said = [f"{head}: {'; '.join(figures)}" if figures else head, *reasons]
    else:
        said = [*figures, *reasons, NO_GUESS if state == _HELD_NO_GUESS else NO_RANGE_YET]
    cloud = getattr(result, "cloud_checks", 0) or 0
    if cloud > 0:
        said.append(NOT_COUNTED)
    return "; ".join(said), _landed_title(
        record, state, cloud=cloud, lower=lower, shown=bool(figures),
        is_under_a_tenth=any(_UNDER_COUNTED in one for one in figures))


def _landed_title(record, state: str, *, cloud: int, lower: bool, shown: bool,
                  is_under_a_tenth: bool) -> str:
    """The longer form of a landed build's words (`landed_words`)."""
    result, guess = record.result, record.guess
    said = []
    saved = (None if guess is None else f"the usual range saved at its commission, from "
             f"{guess.whole.builds} of the last {guess.landed} landed builds")
    if state in _JUDGED and saved is not None and not lower:
        said.append(f"Judged by its size against {saved}.")
    elif state in _JUDGED and saved is not None:
        said.append(f"What was counted is already over the high end of {saved}.")
    elif state == _HELD_NOT_KNOWN and saved is not None:
        said.append(f"Not judged against {saved}.")
    elif state == _HELD_NO_GUESS:
        said.append("No usual range was saved at its commission, so it is not judged.")
    elif state == _HELD_NO_RANGE and guess is not None:
        said.append(f"The usual range saved at its commission needed {guess.whole.needed} "
                    f"landed builds with every run counted and had {guess.whole.builds}, "
                    "so it is not judged.")
    if lower:
        missing = ((getattr(result, "uncounted_runs", 0) or 0)
                   + (getattr(record.opening, "missing_runs", 0) or 0))
        runs = result.counted_runs + missing
        counted = (f"{missing} of its {runs} {'run' if runs == 1 else 'runs'} "
                   f"{'was' if missing == 1 else 'were'} not counted" if missing
                   else "some of its runs were not counted")
        if result.total is None:
            said.append(f"A lower bound: {counted}, and no total is on record for the "
                        "rest, so the build's total is not known.")
        elif not shown:
            said.append(f"A lower bound: {counted}, so the build's total is at least its "
                        "counted part, of which no figure is shown.")
        elif is_under_a_tenth:
            said.append(f"A lower bound: {counted}, so the build's total is not known: it "
                        "is at least its counted part, and where a figure says under 0.1 "
                        "counted, that part is under a tenth of a point.")
        else:
            said.append(f"A lower bound: {counted}, so the build's total is at least its "
                        "counted part, which is what each figure shows.")
    if shown:
        said.append("Each figure is in points of that account's week at today's typical "
                    "rate, the range saved for it too, as if the whole build had run "
                    "there; a build that ran on several accounts used part of each, and "
                    "the parts are never added.")
    if cloud > 0:
        said.append(f"{NOT_COUNTED.capitalize()}: rounds sent "
                    f"{cloud} {'check' if cloud == 1 else 'checks'} to the cloud, where "
                    "no run record is kept.")
    return " ".join(said)


def show_lines(name: str, history, *, usage=None, launcher=None,
               env: Mapping[str, str] | None = None, now: float | None = None) -> list[str]:
    """The usual usage lines of the round `name`'s open builds, its log being `history`,
    for a reader with no launch stamp; none for a launched agent and without usage.
    Never raises but the test fence's refusal."""
    try:
        usage = usage_api() if usage is None else usage
        if usage is None or not is_person(env, usage=usage):
            return []
        history = list(history)
        found = spans(history)
        at = time.time() if now is None else now
        late = [one for one in found if one.ended == FINISHED and one.closed_at is not None
                and one.closed_at >= at - PASS_DAYS * _DAY_S]
        if late:
            steps = flow_steps(history)
            launcher = launcher_api() if launcher is None else launcher
            for one in late:
                close(name, one, steps, usage=usage, launcher=launcher, now=at)
        lines, rates = [], None
        for one in found:
            if one.ended is not None:
                continue
            if rates is None:
                rates = usage.week_rates()
            ranges = usage.usual_ranges(one.repo, parts=BUILDING)
            words = usual_words(_record(usage, name, one), ranges, rates, usage=usage)
            lines.append(f"usual usage {one.stage}: {words}")
        return lines
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 -- a usage that fails prints nothing
        return []


@dataclass(frozen=True)
class Passed:
    """What one run of the one pass did: whether it ran (`ran`, false once its mark is
    written or without usage), the builds it `closed` or found closed, the ones it could
    not (`failed`), the logs it could not read (`unread`), and whether it wrote its
    mark (`marked`)."""

    ran: bool = False
    closed: int = 0
    failed: int = 0
    unread: int = 0
    marked: bool = False


def pass_mark(env=None):
    """Where the one pass's mark is kept."""
    from . import paths

    return paths.state_dir(env) / PASS_MARK


def first_pass(*, settings=None, usage=None, launcher=None, now: float | None = None,
               env=None) -> Passed:
    """Close in usage every build landed in the `PASS_DAYS` days before `now` that it has
    no result of, each with a result and no guess; and once every one is, write the
    mark that ends the pass for good. Nothing is done once the mark is written, nor
    without usage. Raises nothing but the test fence's refusal."""
    try:
        mark = pass_mark(env)
        if mark.exists():
            return Passed()
        usage = usage_api() if usage is None else usage
        if usage is None:
            return Passed()
        from . import folders

        at = time.time() if now is None else now
        since = at - PASS_DAYS * _DAY_S
        homes, _unresolved = folders.homes(settings)
        launcher = launcher_api() if launcher is None else launcher
        closed = failed = unread = 0
        for home in homes:
            for slug in folders.slugs(home.rounds_dir):
                try:
                    history = log.read_round(log.round_log(home.round_dir(slug)))
                except UnfencedTest:
                    raise
                except Exception:  # noqa: BLE001 -- the log is read again next pass
                    unread += 1
                    continue
                steps = None
                for one in spans(history):
                    if (one.ended != FINISHED or one.closed_at is None
                            or one.closed_at < since):
                        continue
                    steps = flow_steps(history) if steps is None else steps
                    if close(f"{home.project}/{slug}", one, steps, usage=usage,
                             launcher=launcher, now=at):
                        closed += 1
                    else:
                        failed += 1
        marked = not failed and not unread
        if marked:
            from moxi import files

            mark.parent.mkdir(parents=True, exist_ok=True)
            files.atomic_write(mark, log.stamp(at) + "\n", mode=0o644)
        return Passed(ran=True, closed=closed, failed=failed, unread=unread,
                      marked=marked)
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 -- the next pass takes it up again
        return Passed(ran=True, failed=1)


def after_write(name: str, appended: Iterable[Mapping], history: Iterable[Mapping], *,
                usage=None, launcher=None) -> None:
    """Tell usage what the events `appended` to the round `name`'s log did, `history`
    being the whole log after them: a commission's guess, after the stage's ended builds
    are closed, and the close of each build a finish or a drop ended. `usage` and
    `launcher` stand in for their APIs (None: loaded here). Never raises but the test
    fence's refusal."""
    try:
        appended, history = list(appended), list(history)
        lines = {event.get("n") for event in appended}
        commissioned = {(event.get("stage"), event.get("n")) for event in appended
                        if event.get("type") == _COMMISSION}
        if not commissioned and not any(event.get("type") in (*_ENDS, _ROUND_DROPPED)
                                        for event in appended):
            return
        usage = usage_api() if usage is None else usage
        if usage is None:
            return
        found = spans(history)
        steps = flow_steps(history)
        loaded = []

        def queue():
            if not loaded:
                loaded.append(launcher_api() if launcher is None else launcher)
            return loaded[0]

        for one in found:
            ends_here = one.ended is not None and one.events and (
                one.events[-1].get("n") in lines)
            dropped_here = one.ended == DROPPED and any(
                event.get("type") == _ROUND_DROPPED for event in appended)
            if ends_here or dropped_here:
                close(name, one, steps, usage=usage, launcher=queue())
            if (one.stage, one.n) in commissioned and one.ended is None:
                for earlier in found:
                    if (earlier.stage == one.stage and earlier.ended is not None
                            and earlier.opened_at < one.opened_at):
                        close(name, earlier, steps, usage=usage, launcher=queue())
                guess(name, one, usage=usage)
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 -- usage never stops a round's write
        return


__all__ = [
    # keep-sorted start
    "BUILDING",
    "DROPPED",
    "FINISHED",
    "INTERFACE",
    "KEEP_DAYS",
    "LAUNCHER_INTERFACE",
    "NOT_COUNTED",
    "NOT_KNOWN",
    "NOT_STEADY",
    "NO_GUESS",
    "NO_RANGE_YET",
    "NO_RATE",
    "OTHER",
    "OUTSIDE",
    "PASS_DAYS",
    "PASS_MARK",
    "Passed",
    "Span",
    "after_landing",
    "after_write",
    "close",
    "close_dropped",
    "cloud_checks",
    "epoch",
    "first_pass",
    "flow_steps",
    "gather",
    "group",
    "guess",
    "is_person",
    "jobs_of",
    "keep_days",
    "landed_words",
    "launcher_api",
    "pass_mark",
    "range_words",
    "record_at",
    "rests_on",
    "show_lines",
    "spans",
    "step_part",
    "usage_api",
    "usual_words",
    # keep-sorted end
]
