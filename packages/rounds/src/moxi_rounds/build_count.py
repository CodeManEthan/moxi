"""How many builds of a repo aren't completed, in how many rounds, and how many are new,
landed and dropped since a time: what `moxi rounds queue` prints under each queue
project's queue.

**A build** is one commission of one stage (`build.commissioned`), in the repo its
commission names (`repo`), whichever project's round holds it. A stage commissioned
again after its build was dropped is a new build; a fix pass or a merge commissions
nothing and is none.

**Its end.** A build ends once, at the first of: `finish.done` or `queue.landed`
(landed); `build.dropped` (dropped); its round's `round.closed` or `round.dropped`
while it is open (dropped, at that event's time); a new commission of its stage while it
is open (dropped, at the new commission's time). What comes after the end changes
nothing: a second landing, or a landing recorded after the round's drop.

**Not completed** is every stage, in a round that is open, that is one of:

- **started**: it has an open build;
- **not started**: the round's newest frozen design declares it in this repo, no build of
  it is open or landed, and no ruling took it out of the plan (`unstage:`). A stage that
  is a round of its own has no repo and is counted by that round's own stages.
  A stage a commission declared, with no design that carries it, counts by its builds
  alone.

A `Span` is one stretch of a stage's time as not completed. It begins at the event that
first made the stage one of the two, and ends when it lands, or when it is neither any
longer (dropped): its build is dropped and no design plans it, a newer design leaves it
out or a ruling takes it out before it starts, or its round ends. A planned stage whose
build is dropped is not started again, in the same span: nothing left the count. The
number not completed is the spans with no end, by the order of the logs.

**The steps.** Each started build is in one step, the first that fits (`step_of`, which
`count` files each build by, and which the session facts of rounds' page say too):

1. `waiting to land`: a member of the repo's queue (`Queue.queued`);
2. `quiet`: nothing was recorded for it in the last `QUIET_HOURS` hours or more;
3. `being fixed`: its newest build verdict is `fold-first`;
4. `in checks`: its newest build verdict is `publishable`;
5. `building`: it has no build verdict.

What is recorded for a build is every event of its round's log whose `stage` is its
stage, of any type, from its commission on; an event of the whole round or of another
stage is not. Quiet says only that nothing was recorded. A build set aside by a
presence hold is not a member, so it goes by its verdict, or is quiet.

**Since a time.** At or before it is before; after it is since, with no upper bound.
The bridge is worked out from the events' times (`at`) alone: the spans begun at or
before the time and not ended by it, plus the new ones (begun since), less those landed
since and those dropped since. It equals the number not completed unless a span's end is
stamped before its beginning with the time between them; `Count.adds_up` says whether
it does, and neither figure is corrected from the other. A build commissioned since is
`started_since`, landed or not; it is new only when its stage was not planned before.

**By whom** a build was started: its round's lead now (the last `lead.changed`, else the
one it was opened with), else its round's project's lead, else the commission's
`actor`. A round only fixes when its flow now has no design step (`flows.has`).

**A build's level.** On the open build of a stage the pass keeps its newest
`build.level` line (`Build.level`) and who marked it urgent, the first `queue.urgent`
(`Build.urgent_by`, None once a level is on record), as `levels.recorded` and
`queue_log.urgent_by` read them of the folded round; an ended build keeps neither.
`level_of` makes of them what `queue_view.lines` asks of a member's round, so
`moxi rounds queue` reads no log a second time.

`read` reads every round of every project once, each log by
`throughput.round_events`, with every project's rounds folder worked out once
(`folders.homes`); a log that can't be read, and a project whose rounds folder can't be
worked out, are kept in `Logs.unread` and nothing of them is counted. `count` is pure:
it works the figures of one repo out of what `read` gave, the repo's queue members and
the two times. Neither asks git or GitHub anything, and nothing is written.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from . import (ci_times, finishing, flows, folders, leads, levels, questions, queue_log,
               throughput, write)
from .errors import BadArgument, RoundsError, Unreadable

#: How long nothing is recorded for a build before it is quiet.
QUIET_HOURS = 12
#: How far back the figures look when `--since` is left out.
SINCE_HOURS = 6

#: How a build, or a span, ended.
LANDED = "landed"
DROPPED = "dropped"

#: The steps of a started build, in the order they are printed.
BUILDING = "building"
BEING_FIXED = "being fixed"
IN_CHECKS = "in checks"
WAITING = "waiting to land"
QUIET = "quiet"
STEPS = (BUILDING, BEING_FIXED, IN_CHECKS, WAITING, QUIET)

#: The two words of a build verdict, as a report's block writes them.
FOLD_FIRST = "fold-first"
PUBLISHABLE = "publishable"

#: A length given to `--since`: a whole number and its unit.
LENGTH = re.compile(r"([1-9][0-9]*)([mhd])", re.IGNORECASE)
_UNITS = {"m": "minutes", "h": "hours", "d": "days"}

_LANDINGS = (finishing.DONE, queue_log.LANDED)
_ROUND_ENDS = ("round.closed", "round.dropped")


@dataclass(frozen=True)
class Build:
    """One build: its round's name (`round_name`), its `stage`, the `repo` its
    commission names, its commission's line (`n`) and time, who added it (`added_by`),
    its round's flow now (`flow`) and whether that only fixes (`in_fix_round`), how and
    when it ended (`ended`, `ended_at`, both None for an open one), the time of the
    newest event recorded for it (`last_at`) and its newest build verdict (`verdict`,
    None with none); for an open build its newest level line (`level`) and who marked
    it urgent while that mark counts (`urgent_by`), both None otherwise."""

    round_name: str
    stage: str
    repo: str | None
    n: int
    commissioned_at: datetime
    added_by: str | None
    flow: str | None
    in_fix_round: bool
    ended: str | None
    ended_at: datetime | None
    last_at: datetime
    verdict: str | None
    level: Mapping | None = None
    urgent_by: str | None = None

    @property
    def order(self) -> tuple:
        """The key builds are listed in: commission time, then round, then stage."""
        return (self.commissioned_at, self.round_name, self.stage)


@dataclass(frozen=True)
class Span:
    """One stretch of a stage's time as not completed: its round's name, the stage, its
    repo, its round's flow now, who added it (`added_by`, None for a stage never
    commissioned in a round and a project with no lead), when it began (`began_at`), the
    commission time of its open build, or of its last one once it has ended
    (`commissioned_at`, None with none), and how and when it ended (`ended`, `ended_at`,
    both None while the stage is not completed)."""

    round_name: str
    stage: str
    repo: str | None
    flow: str | None
    added_by: str | None
    began_at: datetime
    commissioned_at: datetime | None
    ended: str | None
    ended_at: datetime | None

    @property
    def order(self) -> tuple:
        """The key spans are listed in: when they began, then round, then stage."""
        return (self.began_at, self.round_name, self.stage)

    @property
    def is_started(self) -> bool:
        """Whether a build of a span with no end is open."""
        return self.commissioned_at is not None


@dataclass(frozen=True)
class Unread:
    """A round whose log can't be read, or a project whose rounds folder can't be
    worked out (`name` its key, `is_project` true), and why (`reason`)."""

    name: str
    reason: str
    is_project: bool = False

    def line(self) -> str:
        what = ("its rounds folder can't be worked out" if self.is_project
                else "its log can't be read")
        return f"not counted: {self.name}, {what}: {self.reason}"


@dataclass(frozen=True)
class Logs:
    """Every build and every span of every round read, and what could not be read."""

    builds: tuple[Build, ...]
    spans: tuple[Span, ...]
    unread: tuple[Unread, ...]


@dataclass(frozen=True)
class Count:
    """The figures of one repo at `now`, since `since`: the started builds in each step
    (`steps`, by `STEPS`), the stages not started, the number not completed at `since`
    by the events' times (`not_completed_at_since`), the spans new, landed and dropped
    since, the builds commissioned since (`started_since`), and what could not be read
    (`unread`). Builds are in `Build.order`, spans in `Span.order`."""

    repo: str
    since: datetime
    now: datetime
    steps: Mapping[str, tuple[Build, ...]]
    not_started: tuple[Span, ...]
    not_completed_at_since: int
    new: tuple[Span, ...]
    landed: tuple[Span, ...]
    dropped: tuple[Span, ...]
    started_since: tuple[Build, ...]
    unread: tuple[Unread, ...]

    @property
    def started(self) -> int:
        return sum(len(found) for found in self.steps.values())

    @property
    def not_completed(self) -> int:
        return self.started + len(self.not_started)

    @property
    def rounds_started(self) -> int:
        """How many rounds have a build started."""
        return len(self._started_rounds())

    @property
    def rounds(self) -> int:
        """How many rounds the builds not completed belong to."""
        return len(self._started_rounds() | {one.round_name for one in self.not_started})

    def _started_rounds(self) -> set[str]:
        return {one.round_name for found in self.steps.values() for one in found}

    @property
    def adds_up(self) -> bool:
        """Whether the number not completed at `since`, plus the new ones, less landed
        and dropped, is the number not completed."""
        return (self.not_completed_at_since + len(self.new) - len(self.landed)
                - len(self.dropped)) == self.not_completed

    def started_by(self) -> list[tuple[str, int]]:
        """Whose the builds started since are, with how many: by count, highest first,
        then by name."""
        found: dict[str, int] = {}
        for one in self.started_since:
            name = one.added_by or "nobody"
            found[name] = found.get(name, 0) + 1
        return sorted(found.items(), key=lambda pair: (-pair[1], pair[0]))

    @property
    def started_in_fix_rounds(self) -> int:
        return sum(1 for one in self.started_since if one.in_fix_round)


def utc_now() -> datetime:
    """The time `moxi rounds queue` reads as now, UTC: read once for the command."""
    return datetime.now(timezone.utc)


def since_of(text: str | None, now: datetime) -> datetime:
    """The time `--since` names, at `now`: an ISO time, UTC when it names no zone, or a
    length (a whole number, 1 or more, and `m`, `h` or `d`, in any case) counted back
    from `now` in elapsed time; left out (None), `SINCE_HOURS` hours back. Raises
    `BadArgument` for anything else, a standing ruling's id, a time after `now`, and a
    length too long to count back."""
    if text is None:
        return now - timedelta(hours=SINCE_HOURS)
    fix = "give an ISO time, as 2026-12-01T12:00Z, or a length back from now, as 6h"
    found = LENGTH.fullmatch(text)
    if found is not None:
        try:
            return now - timedelta(**{_UNITS[found[2].lower()]: int(found[1])})
        except OverflowError:
            raise BadArgument(f"--since {text} reaches back past the calendar",
                              fix) from None
    try:
        at = throughput.since_of(text)
    except BadArgument:
        at = None
        refused = f"--since {text!r} is neither an ISO time nor a length"
    else:
        refused = f"--since {text} is a standing ruling's id, not a time"
    if at is None:
        raise BadArgument(refused, fix)
    if at > now:
        raise BadArgument(f"--since {text} is after now", fix)
    return at


def read(settings=None) -> Logs:
    """Every build and span of every round of every project, each log read once, and what could
    not be read. Raises `RoundsError` when the projects list can't be read."""
    homes, failed = folders.homes(settings)
    unread = [Unread(exc.project, exc.problem, is_project=True) for exc in failed]
    builds: list[Build] = []
    spans: list[Span] = []
    for home in homes:
        for slug in folders.slugs(home.rounds_dir):
            name = f"{home.project}/{slug}"
            errors: list[RoundsError] = []
            events = throughput.round_events(name, settings, home=home, unread=errors)
            if errors:
                unread.append(Unread(name, _reason(errors[0])))
                continue
            try:
                made, stood = builds_of(name, events, project_lead=home.lead)
            except _BadTime as exc:
                unread.append(Unread(name, str(exc)))
                continue
            builds.extend(made)
            spans.extend(stood)
    return Logs(tuple(builds), tuple(spans), tuple(unread))


def _reason(exc: RoundsError) -> str:
    if isinstance(exc, Unreadable):
        return f"line {exc.line} {exc.problem}"
    return exc.reason


class _BadTime(ValueError):
    """An event's `at` that does not read as a time."""


def _when(event: Mapping) -> datetime:
    try:
        return ci_times.when(event["at"])
    except (KeyError, TypeError, ValueError):
        raise _BadTime(f"line {event.get('n')} has a time that does not read: "
                       f"{event.get('at')!r}") from None


def builds_of(name: str, events: Sequence[Mapping], *,
              project_lead: str | None = None) -> tuple[list[Build], list[Span]]:
    """Every build and every span of the round `name` whose log holds `events`, each
    oldest first, in one pass over them. `project_lead` is the lead of the round's own
    project.

    `builds._builds` makes builds of the same events too, for a build's state in git, and
    ends one at fewer of them: at its `finish.done`, its `build.dropped` or its round's
    `round.dropped`. Here `queue.landed`, `round.closed` and a new commission of the stage
    end a build as well, and nothing begins once the round has ended. The lead and the
    flow are read as `state` reads `lead.changed` and `flow.changed`. A change to what
    ends a build, or to how those two are read, is made in both places."""
    lead: str | None = None
    flow: str | None = None
    steps: object = None
    is_open = True
    made: list[dict] = []
    open_by_stage: dict[str, dict] = {}
    # The newest design's stages with their repos, the stages ruled out of the plan and
    # those with a landed build; then every span, and the one with no end of each stage.
    planned: dict[str, str] = {}
    ruled_out: set[str] = set()
    landed: set[str] = set()
    spans: list[dict] = []
    standing: dict[str, dict] = {}

    def end(one: dict, how: str, at: datetime) -> None:
        one["ended"], one["ended_at"] = how, at
        del open_by_stage[one["stage"]]

    def settle(at: datetime, *, landed_stage: str | None = None) -> None:
        """Begin and end the spans that the event at `at` begins and ends."""
        due = {stage: repo for stage, repo in planned.items()
               if is_open and stage not in ruled_out and stage not in landed}
        due.update((stage, one["repo"]) for stage, one in open_by_stage.items())
        for stage in [stage for stage in standing if stage not in due]:
            gone = standing.pop(stage)
            gone["ended"] = LANDED if stage == landed_stage else DROPPED
            gone["ended_at"] = at
        for stage, repo in due.items():
            if stage not in standing:
                standing[stage] = {"stage": stage, "began_at": at, "build": None,
                                   "ended": None, "ended_at": None}
                spans.append(standing[stage])
            standing[stage]["repo"] = repo
            if stage in open_by_stage:
                standing[stage]["build"] = open_by_stage[stage]

    for event in events:
        kind = event.get("type")
        if kind == "round.opened":
            lead = event["lead"] if isinstance(event.get("lead"), str) else None
            flow, steps = _text(event.get("flow")), event.get("steps")
            continue
        # As the round's state reads them: a change that names nobody, or that holds
        # no flow or no steps, changes nothing.
        if kind == "lead.changed":
            if isinstance(event.get("lead"), str) and event["lead"]:
                lead = event["lead"]
            continue
        if kind == "flow.changed":
            if isinstance(event.get("flow"), str) and isinstance(event.get("steps"), list):
                flow, steps = event["flow"], event["steps"]
            continue
        if not is_open:
            continue
        if kind in _ROUND_ENDS:
            at = _when(event)
            for one in list(open_by_stage.values()):
                end(one, DROPPED, at)
            is_open = False
            settle(at)
            continue
        if kind == "design.frozen":
            stages = _declared(event)
            if stages is not None:
                planned = stages
                settle(_when(event))
            continue
        if kind == "ruling.recorded":
            rules = event.get("rules")
            if isinstance(rules, str) and rules.startswith(questions.UNSTAGE):
                ruled_out.add(rules[len(questions.UNSTAGE):])
                settle(_when(event))
            continue
        stage = event.get("stage")
        if not isinstance(stage, str):
            continue
        if kind == "build.commissioned":
            at = _when(event)
            if stage in open_by_stage:
                end(open_by_stage[stage], DROPPED, at)
            repo = event.get("repo")
            one = {"stage": stage, "repo": repo if isinstance(repo, str) else None,
                   "n": event.get("n"), "at": at, "actor": event.get("actor"),
                   "ended": None, "ended_at": None, "last_at": at, "verdict": None,
                   "level": None, "urgent_by": None}
            made.append(one)
            open_by_stage[stage] = one
            settle(at)
            continue
        one = open_by_stage.get(stage)
        if one is None:
            continue
        at = _when(event)
        one["last_at"] = max(one["last_at"], at)
        if (kind == "verdict.recorded" and event.get("kind") == "build"
                and event.get("verdict") in (FOLD_FIRST, PUBLISHABLE)):
            one["verdict"] = event["verdict"]
        elif kind == queue_log.LEVEL:
            one["level"] = dict(event)
        elif kind == queue_log.URGENT:
            if one["urgent_by"] is None:
                one["urgent_by"] = str(event.get("by"))
        elif kind in _LANDINGS:
            end(one, LANDED, at)
            landed.add(stage)
            settle(at, landed_stage=stage)
        elif kind == "build.dropped":
            end(one, DROPPED, at)
            settle(at)
    chosen = leads.chosen(lead, project_lead)
    in_fix_round = _only_fixes(steps)

    def by(one: dict | None) -> str | None:
        if chosen:
            return chosen["name"]
        return None if one is None else _text(one["actor"])

    def shown(span: dict) -> datetime | None:
        """The commission time a span shows: none while its last build is dropped."""
        one = span["build"]
        if one is None or (span["ended"] is None and one["ended"] is not None):
            return None
        return one["at"]

    return ([Build(round_name=name, stage=one["stage"], repo=one["repo"], n=one["n"],
                   commissioned_at=one["at"], added_by=by(one), flow=flow,
                   in_fix_round=in_fix_round, ended=one["ended"],
                   ended_at=one["ended_at"], last_at=one["last_at"],
                   verdict=one["verdict"],
                   level=None if one["ended"] is not None else one["level"],
                   urgent_by=(None if one["ended"] is not None or one["level"] is not None
                              else one["urgent_by"])) for one in made],
            [Span(round_name=name, stage=one["stage"], repo=one["repo"], flow=flow,
                  added_by=by(one["build"]), began_at=one["began_at"],
                  commissioned_at=shown(one), ended=one["ended"],
                  ended_at=one["ended_at"]) for one in spans])


def level_of(logs: Logs | None) -> Callable[[str, str], dict | None]:
    """What `queue_view.lines` reads of a member's round, from `logs` alone: for the
    round `name`'s `stage`, None when the round was not read (its log can't be, or
    `logs` is None); else whether the stage has an open build (`open`) with the facts
    `levels.reading` gives of its newest level line and its urgent mark."""
    known: set[str] = set()
    opened: dict[tuple[str, str], Build] = {}
    for one in () if logs is None else logs.builds:
        known.add(one.round_name)
        if one.ended is None:
            opened[(one.round_name, one.stage)] = one

    def of(name: str, stage: str) -> dict | None:
        if name not in known:
            return None
        build = opened.get((name, stage))
        if build is None:
            return {"open": False, **levels.reading(None, None)}
        return {"open": True, **levels.reading(build.level, build.urgent_by)}

    return of


def _declared(event: Mapping) -> dict[str, str] | None:
    """The stages the version of the design that `event` froze declares in a repo, each
    with the repo; None for an event that numbers no version, which froze none."""
    version = event.get("version")
    if not isinstance(version, int) or isinstance(version, bool):
        return None
    declared = event.get("declared")
    stages = declared.get("stage") if isinstance(declared, dict) else None
    return {one["id"]: one["repo"] for one in stages or ()
            if isinstance(one, dict) and isinstance(one.get("id"), str)
            and isinstance(one.get("repo"), str) and not one.get(write.ROUND)}


def _text(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _only_fixes(steps: object) -> bool:
    """Whether a flow of the entries `steps` has no design step; False for entries that
    are not a flow's."""
    if not isinstance(steps, list) or not all(isinstance(one, dict) for one in steps):
        return False
    return not flows.has(steps, "design")


def count(logs: Logs, repo: str, *, members: Iterable[tuple[str, str]],
          since: datetime, now: datetime) -> Count:
    """The figures of `repo` at `now` since `since`, from every build and span `logs` holds;
    `members` are the `(round, stage)` of each member of the repo's queue."""
    queued = set(members)
    quiet_after = timedelta(hours=QUIET_HOURS)
    mine = sorted((one for one in logs.builds if one.repo == repo),
                  key=lambda one: one.order)
    steps: dict[str, list[Build]] = {step: [] for step in STEPS}
    for one in mine:
        if one.ended is None:
            steps[step_of(one, queued, now, quiet_after)].append(one)
    spans = sorted((one for one in logs.spans if one.repo == repo),
                   key=lambda one: one.order)
    return Count(
        repo=repo, since=since, now=now,
        steps={step: tuple(found) for step, found in steps.items()},
        not_started=tuple(one for one in spans
                          if one.ended is None and not one.is_started),
        not_completed_at_since=sum(1 for one in spans if one.began_at <= since
                                   and (one.ended_at is None or one.ended_at > since)),
        new=tuple(one for one in spans if one.began_at > since),
        landed=tuple(one for one in spans
                     if one.ended == LANDED and one.ended_at > since),
        dropped=tuple(one for one in spans
                      if one.ended == DROPPED and one.ended_at > since),
        started_since=tuple(one for one in mine if one.commissioned_at > since),
        unread=logs.unread)


def step_of(one: Build, queued: set[tuple[str, str]], now: datetime,
            quiet_after: timedelta) -> str:
    """The step of `STEPS` the started build `one` is in at `now`, the first that fits:
    `queued` holds the `(round, stage)` of each member of its repo's queue, and
    `quiet_after` is how long nothing is recorded for a build before it is quiet
    (`QUIET_HOURS`, as `count` gives it)."""
    if (one.round_name, one.stage) in queued:
        return WAITING
    if now - one.last_at >= quiet_after:
        return QUIET
    if one.verdict == FOLD_FIRST:
        return BEING_FIXED
    if one.verdict == PUBLISHABLE:
        return IN_CHECKS
    return BUILDING


def build_json(one: Build | Span) -> dict:
    """A build, or a span, as data; a stage not started has no `commissioned_at`."""
    return {write.ROUND: one.round_name, "stage": one.stage, "flow": one.flow,
            "commissioned_at": (None if one.commissioned_at is None
                                else ci_times.iso(one.commissioned_at)),
            "ended_at": None if one.ended_at is None else ci_times.iso(one.ended_at),
            "added_by": one.added_by}


def as_json(found: Sequence[Count], now: datetime) -> dict:
    """The figures as data: `computed` (now) and one object per repo, every time UTC."""
    return {"computed": ci_times.iso(now), "repos": [{
        "repo": one.repo, "since": ci_times.iso(one.since),
        "not_completed": one.not_completed, "rounds": one.rounds,
        "rounds_started": one.rounds_started, "started": one.started,
        "not_completed_at_since": one.not_completed_at_since, "adds_up": one.adds_up,
        "steps": {step.replace(" ", "_"): [build_json(each) for each in one.steps[step]]
                  for step in STEPS},
        "not_started": [build_json(each) for each in one.not_started],
        "new": [build_json(each) for each in one.new],
        "landed": [build_json(each) for each in one.landed],
        "dropped": [build_json(each) for each in one.dropped],
        "started_since": [build_json(each) for each in one.started_since],
        "started_by": dict(one.started_by()),
        "started_in_fix_rounds": one.started_in_fix_rounds,
        "unread": [{"name": each.name, "reason": each.reason} for each in one.unread],
    } for one in found]}


__all__ = [
    # keep-sorted start
    "BEING_FIXED",
    "BUILDING",
    "Build",
    "Count",
    "DROPPED",
    "FOLD_FIRST",
    "IN_CHECKS",
    "LANDED",
    "LENGTH",
    "Logs",
    "PUBLISHABLE",
    "QUIET",
    "QUIET_HOURS",
    "SINCE_HOURS",
    "STEPS",
    "Span",
    "Unread",
    "WAITING",
    "as_json",
    "build_json",
    "builds_of",
    "count",
    "level_of",
    "read",
    "since_of",
    "step_of",
    "utc_now",
    # keep-sorted end
]
