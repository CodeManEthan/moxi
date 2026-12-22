"""How many builds of a repo are started and not landed, and how many were added since
a time and by whom: what `moxi rounds queue` prints under each queue project's queue.

**A build** is one commission of one stage (`build.commissioned`), in the repo its
commission names (`repo`), whichever project's round holds it. A stage commissioned
again after its build was dropped is a new build; a fix pass or a merge commissions
nothing and is none.

**Its end.** A build ends once, at the first of: `finish.done` or `queue.landed`
(landed); `build.dropped` (dropped); its round's `round.closed` or `round.dropped`
while it is open (dropped, at that event's time); a new commission of its stage while it
is open (dropped, at the new commission's time). What comes after the end changes
nothing: a second landing, or a landing recorded after the round's drop.

**Left** is every build with no end, in a round that is open, by the order of the logs.
Each is in one step, the first that fits:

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
The bridge is worked out from the events' times (`at`) alone: the builds commissioned
at or before the time and not ended by it, plus those commissioned since, less those
landed since and those dropped since. It equals the number left unless a build's end is
stamped before its commission with the time between them; `Count.adds_up` says whether
it does, and neither figure is corrected from the other.

**By whom** a build was added: its round's lead now (the last `lead.changed`, else the
one it was opened with), else its round's project's lead, else the commission's
`actor`. A round only fixes when its flow now has no design step (`flows.has`).

`read` reads every round of every project once, each log by
`throughput.round_events`, with every project's rounds folder worked out once
(`folders.homes`); a log that can't be read, and a project whose rounds folder can't be
worked out, are kept in `Logs.unread` and nothing of them is counted. `count` is pure:
it works the figures of one repo out of what `read` gave, the repo's queue members and
the two times. Neither asks git or GitHub anything, and nothing is written.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from . import ci_times, flows, folders, leads, throughput, write
from .errors import BadArgument, RoundsError, Unreadable

#: How long nothing is recorded for a build before it is quiet.
QUIET_HOURS = 12
#: How far back the figures look when `--since` is left out.
SINCE_HOURS = 6

#: How a build ended.
LANDED = "landed"
DROPPED = "dropped"

#: The steps of a build that is left, in the order they are printed.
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

_LANDINGS = ("finish.done", "queue.landed")
_ROUND_ENDS = ("round.closed", "round.dropped")


@dataclass(frozen=True)
class Build:
    """One build: its round's name (`round_name`), its `stage`, the `repo` its
    commission names, its commission's line (`n`) and time, who added it (`added_by`),
    whether its round only fixes (`in_fix_round`), how and when it ended (`ended`, `ended_at`, both None for an
    open one), the time of the newest event recorded for it (`last_at`) and its newest
    build verdict (`verdict`, None with none)."""

    round_name: str
    stage: str
    repo: str | None
    n: int
    commissioned_at: datetime
    added_by: str | None
    in_fix_round: bool
    ended: str | None
    ended_at: datetime | None
    last_at: datetime
    verdict: str | None

    @property
    def order(self) -> tuple:
        """The key builds are listed in: commission time, then round, then stage."""
        return (self.commissioned_at, self.round_name, self.stage)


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
    """Every build of every round read, and what could not be read."""

    builds: tuple[Build, ...]
    unread: tuple[Unread, ...]


@dataclass(frozen=True)
class Count:
    """The figures of one repo at `now`, since `since`: the builds left in each step
    (`steps`, by `STEPS`), the number left at `since` by the events' times
    (`left_at_since`), the builds added, landed and dropped since, and what could not
    be read (`unread`). Each list is in `Build.order`."""

    repo: str
    since: datetime
    now: datetime
    steps: Mapping[str, tuple[Build, ...]]
    left_at_since: int
    added: tuple[Build, ...]
    landed: tuple[Build, ...]
    dropped: tuple[Build, ...]
    unread: tuple[Unread, ...]

    @property
    def left(self) -> int:
        return sum(len(found) for found in self.steps.values())

    @property
    def adds_up(self) -> bool:
        """Whether the number left at `since`, plus added, less landed and dropped, is
        the number left."""
        return (self.left_at_since + len(self.added) - len(self.landed)
                - len(self.dropped)) == self.left

    def added_by(self) -> list[tuple[str, int]]:
        """Who added the builds added since, with how many: by count, highest first,
        then by name."""
        found: dict[str, int] = {}
        for one in self.added:
            name = one.added_by or "nobody"
            found[name] = found.get(name, 0) + 1
        return sorted(found.items(), key=lambda pair: (-pair[1], pair[0]))

    @property
    def added_in_fix_rounds(self) -> int:
        return sum(1 for one in self.added if one.in_fix_round)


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
    """Every build of every round of every project, each log read once, and what could
    not be read. Raises `RoundsError` when the projects list can't be read."""
    homes, failed = folders.homes(settings)
    unread = [Unread(exc.project, exc.problem, is_project=True) for exc in failed]
    found: list[Build] = []
    for home in homes:
        for slug in folders.slugs(home.rounds_dir):
            name = f"{home.project}/{slug}"
            errors: list[RoundsError] = []
            events = throughput.round_events(name, settings, home=home, unread=errors)
            if errors:
                unread.append(Unread(name, _reason(errors[0])))
                continue
            try:
                found.extend(builds_of(name, events, project_lead=home.lead))
            except _BadTime as exc:
                unread.append(Unread(name, str(exc)))
    return Logs(tuple(found), tuple(unread))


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
              project_lead: str | None = None) -> list[Build]:
    """Every build of the round `name` whose log holds `events`, oldest first, in one
    pass over them. `project_lead` is the lead of the round's own project."""
    lead: str | None = None
    steps: object = None
    is_open = True
    made: list[dict] = []
    open_by_stage: dict[str, dict] = {}

    def end(one: dict, how: str, at: datetime) -> None:
        one["ended"], one["ended_at"] = how, at
        del open_by_stage[one["stage"]]

    for event in events:
        kind = event.get("type")
        if kind == "round.opened":
            lead = event["lead"] if isinstance(event.get("lead"), str) else None
            steps = event.get("steps")
            continue
        # As the round's state reads them: a change that names nobody, or that holds
        # no flow or no steps, changes nothing.
        if kind == "lead.changed":
            if isinstance(event.get("lead"), str) and event["lead"]:
                lead = event["lead"]
            continue
        if kind == "flow.changed":
            if isinstance(event.get("flow"), str) and isinstance(event.get("steps"), list):
                steps = event["steps"]
            continue
        if not is_open:
            continue
        if kind in _ROUND_ENDS:
            at = _when(event)
            for one in list(open_by_stage.values()):
                end(one, DROPPED, at)
            is_open = False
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
                   "ended": None, "ended_at": None, "last_at": at, "verdict": None}
            made.append(one)
            open_by_stage[stage] = one
            continue
        one = open_by_stage.get(stage)
        if one is None:
            continue
        at = _when(event)
        one["last_at"] = max(one["last_at"], at)
        if (kind == "verdict.recorded" and event.get("kind") == "build"
                and event.get("verdict") in (FOLD_FIRST, PUBLISHABLE)):
            one["verdict"] = event["verdict"]
        elif kind in _LANDINGS:
            end(one, LANDED, at)
        elif kind == "build.dropped":
            end(one, DROPPED, at)
    chosen = leads.chosen(lead, project_lead)
    in_fix_round = _only_fixes(steps)
    return [Build(round_name=name, stage=one["stage"], repo=one["repo"], n=one["n"],
                  commissioned_at=one["at"],
                  added_by=chosen["name"] if chosen else _text(one["actor"]),
                  in_fix_round=in_fix_round, ended=one["ended"],
                  ended_at=one["ended_at"], last_at=one["last_at"],
                  verdict=one["verdict"]) for one in made]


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
    """The figures of `repo` at `now` since `since`, from every build `logs` holds;
    `members` are the `(round, stage)` of each member of the repo's queue."""
    queued = set(members)
    quiet_after = timedelta(hours=QUIET_HOURS)
    mine = sorted((one for one in logs.builds if one.repo == repo),
                  key=lambda one: one.order)
    steps: dict[str, list[Build]] = {step: [] for step in STEPS}
    for one in mine:
        if one.ended is None:
            steps[_step(one, queued, now, quiet_after)].append(one)
    return Count(
        repo=repo, since=since, now=now,
        steps={step: tuple(found) for step, found in steps.items()},
        left_at_since=sum(1 for one in mine if one.commissioned_at <= since
                          and (one.ended_at is None or one.ended_at > since)),
        added=tuple(one for one in mine if one.commissioned_at > since),
        landed=tuple(one for one in mine
                     if one.ended == LANDED and one.ended_at > since),
        dropped=tuple(one for one in mine
                      if one.ended == DROPPED and one.ended_at > since),
        unread=logs.unread)


def _step(one: Build, queued: set[tuple[str, str]], now: datetime,
          quiet_after: timedelta) -> str:
    if (one.round_name, one.stage) in queued:
        return WAITING
    if now - one.last_at >= quiet_after:
        return QUIET
    if one.verdict == FOLD_FIRST:
        return BEING_FIXED
    if one.verdict == PUBLISHABLE:
        return IN_CHECKS
    return BUILDING


def build_json(one: Build) -> dict:
    return {write.ROUND: one.round_name, "stage": one.stage,
            "commissioned_at": ci_times.iso(one.commissioned_at),
            "ended_at": None if one.ended_at is None else ci_times.iso(one.ended_at),
            "added_by": one.added_by}


def as_json(found: Sequence[Count], now: datetime) -> dict:
    """The figures as data: `computed` (now) and one object per repo, every time UTC."""
    return {"computed": ci_times.iso(now), "repos": [{
        "repo": one.repo, "since": ci_times.iso(one.since), "left": one.left,
        "left_at_since": one.left_at_since, "adds_up": one.adds_up,
        "steps": {step.replace(" ", "_"): [build_json(each) for each in one.steps[step]]
                  for step in STEPS},
        "added": [build_json(each) for each in one.added],
        "added_by": dict(one.added_by()),
        "added_in_fix_rounds": one.added_in_fix_rounds,
        "landed": [build_json(each) for each in one.landed],
        "dropped": [build_json(each) for each in one.dropped],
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
    "Unread",
    "WAITING",
    "as_json",
    "build_json",
    "builds_of",
    "count",
    "read",
    "since_of",
    "utc_now",
    # keep-sorted end
]
