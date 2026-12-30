"""A queue project's build throughput: five figures, computed each time from the records
the project already keeps, the rule that says one has worsened, and who is told.

**The figures** (`figures`), over a window of time, UTC:

- `landed`: the queue file's `landed` events in the window, one per stage landed.
- check-to-land: for each landing, its `at` less the `at` of the newest passing check of
  the landed tip in its round's log (a `check.ran` of step `check`, exit 0, at that
  commit, at or before the landing); the median. A landing with no such check is counted
  `no check` and left out. In the alert's window each member still waiting at the
  window's end counts too, at its age so far (`waiting`).
- red rate: of the batches whose `ended` event is in the window and that were judged (a
  CI reading of green or red, or a local run with an exit code), the share that read red
  or whose local run failed. Each red batch has one cause (`cause_of`), the first of
  `own`, `flake`, `main`, `flake`, `open`, `unknown` that holds, following the batch's
  line through `built` events' `source`.
- runner wait: for each job of each attempt created in the window, its start less its
  creation; the median (`ci_times`).
- run length: for each attempt placed in the window by its first job's creation, its last
  job's end less that creation, once all its own jobs ended; the median.

**The rule** (`verdict`): a metric is compared only when the baseline holds at least
`BASE_LEAST` and the window `WINDOW_LEAST` (and, for the two CI timings, at least
`READ_SHARE` of the runs each names were read); else it is too few to compare. It is
worse when the window is at least `FACTOR` times the baseline and past it by the
metric's floor (`FLOORS`); for landed, when the window's landings a day are at most the
baseline's over `FACTOR` and short of it by `LANDED_FLOOR`, and, in the alert, a member
waits now. Better is the mirror image. These are constants: nothing sets them.

**The alert** (`Watcher`) runs in the lander, on its first pass and then at most once
every `WATCH_S`. It compares the 24 hours to now with the 7 days before them and tells
the project's director, through the lander's `telling.Teller`, about `ABOUT`, of the
metrics worse now that no message has named the same UTC day, naming the standing
rulings and the landings of the 48 hours before. Seven days after a round whose design
names `[[expect]]` rows lands (within the last `EXPECT_DAYS` days), it sends the director
that round's before/after lines once. It never raises into the lander.

`moxi rounds throughput` prints the same figures per UTC day, the two 7-day rows, the
comparison, and the expected effects due or under way (`report`, `as_text`, `as_json`).
"""

from __future__ import annotations

import os
import re
import statistics
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import (batching, ci_times, design_block, folders, gitreads, log, queue_file,
               telling, versions, write)
from . import settings as own
from .errors import BadArgument, RoundsError, UnfencedTest

#: How often the watcher checks, in seconds.
WATCH_S = 3600.0
#: How many runs one watcher check reads from GitHub that the cache does not hold.
WATCH_READS = 24
#: What the director's messages are about, in their `told` records.
ABOUT = "throughput"
#: The metrics, in the order they are printed.
METRICS = design_block.METRICS
#: The causes of a red batch, in the order they are printed.
CAUSES = ("own", "flake", "main", "open", "unknown")
#: How far a figure must move to count: a factor, and a floor for each metric.
FACTOR = 1.5
LANDED_FLOOR = 3.0
FLOORS = {"check-to-land": 1800.0, "red-rate": 0.15, "runner-wait": 300.0,
          "run-length": 600.0}
#: The least a baseline and a window hold to be compared.
BASE_LEAST = 10
WINDOW_LEAST = 5
#: The least share of the runs a window names that must be read for the CI timings.
READ_SHARE = 0.9
#: The daily rows printed when no number is given.
DAYS = 14
#: How recent a round's landing is for its expected effects to show and be told.
EXPECT_DAYS = 14
#: How many standing rulings and landings the message names before `and N more`.
RULINGS_SHOWN = 10
LANDINGS_SHOWN = 12
#: How many characters of a ruling's text are shown.
RULING_CHARS = 80
#: How long one git read may run, in seconds.
GIT_TIMEOUT_S = 60.0
#: The words of a comparison.
WORSE, BETTER, SAME, TOO_FEW = "worse", "better", "no change", "too few to compare"

DAY = timedelta(days=1)
WEEK = timedelta(days=7)
TIE = timedelta(hours=48)
STANDING = re.compile(r"S[1-9][0-9]*")


def _when(text) -> datetime:
    return ci_times.when(text)


def _shown(at: datetime) -> str:
    return at.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M")  # noqa: MX7 -- throughput windows are UTC


def _median(values: Sequence[float]) -> float | None:
    return statistics.median(values) if values else None


# -- the records -------------------------------------------------------------------------

@dataclass(frozen=True)
class Ruling:
    """A standing ruling of the project: its id, when it was recorded, its text."""

    id: str
    at: datetime
    text: str


@dataclass
class Records:
    """What the figures are made from: the queue file's `events`, each passing check's
    time by commit (`checks`), the project's standing rulings, the CI timings read, the
    time each run was first named (`named`), and `now`."""

    repo: str
    now: datetime
    events: list[dict]
    checks: dict[str, list[datetime]] = field(default_factory=dict)
    rulings: list[Ruling] = field(default_factory=list)
    timings: ci_times.Timings = field(default_factory=ci_times.Timings)
    named: dict[str, datetime] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.events = [one for one in self.events if one.get("at")
                       and _when(one["at"]) <= self.now]
        self.by_batch: dict[str, list[dict]] = {}
        self.children: dict[str, list[str]] = {}
        self.members_of: dict[str, list[tuple[str, str, str]]] = {}
        self.landed_at: dict[tuple[str, str, str], datetime] = {}
        self.ejected_red = [one for one in self.events
                            if one.get("event") == queue_file.EJECTED
                            and str(one.get("reason") or "").startswith("CI red")]
        for event in self.events:
            kind = event.get("event")
            batch = event.get("id") if kind == queue_file.BATCH else event.get("batch")
            if batch and kind in (queue_file.BATCH, queue_file.RUN, queue_file.EJECTED,
                                  "flaky"):
                self.by_batch.setdefault(str(batch), []).append(event)
            if kind == queue_file.BATCH and event.get("state") == queue_file.BUILT:
                self.members_of[str(event.get("id"))] = [
                    (str(one.get(write.ROUND)), str(one.get("stage")), str(one.get("tip")))
                    for one in event.get("members") or ()]
                if event.get("source"):
                    self.children.setdefault(str(event["source"][0]), []).append(
                        str(event.get("id")))
            if kind == queue_file.LANDED:
                self.landed_at[_member(event)] = _when(event["at"])

    @property
    def first_at(self) -> datetime | None:
        """When the queue file's first event was written, None for an empty file."""
        return _when(self.events[0]["at"]) if self.events else None

    def landings(self, lo: datetime, hi: datetime) -> list[dict]:
        return [one for one in self.events if one.get("event") == queue_file.LANDED
                and lo <= _when(one["at"]) < hi]

    def check_before(self, tip: str, at: datetime) -> datetime | None:
        """The newest passing check of `tip` at or before `at` (`check_before`)."""
        return check_before(self.checks, tip, at)

    def waiting_at(self, at: datetime) -> list[tuple[str, str, str]]:
        """The members joined by `at` with no `landed`, `ejected` or `left` for the same
        round, stage and tip by then."""
        state: dict[tuple[str, str, str], bool] = {}
        for event in self.events:
            if _when(event["at"]) > at:
                break
            key = _member(event)
            if event.get("event") == queue_file.JOIN:
                state[key] = True
            elif event.get("event") in (queue_file.LANDED, queue_file.EJECTED,
                                        queue_file.LEFT) and key in state:
                state[key] = False
        return [key for key, waits in state.items() if waits]


def is_passing_check(event: Mapping) -> bool:
    """Whether the record is a passing run of the project's check at a commit."""
    return (event.get("type") == "check.ran" and event.get("step") == "check"
            and event.get("exit_code") == 0 and bool(event.get("commit")))


def passing_checks(events: Iterable[Mapping], *,
                   into: dict[str, list[datetime]] | None = None) -> dict[str, list[datetime]]:
    """When each commit's check passed, by commit, from a round's `events`: each
    readable time of a run that `is_passing_check` accepts, added to `into` where given."""
    found: dict[str, list[datetime]] = {} if into is None else into
    for event in events:
        if not is_passing_check(event):
            continue
        try:
            at = _when(event.get("at")).astimezone(timezone.utc)
        except (ValueError, OverflowError):
            continue
        found.setdefault(str(event["commit"]), []).append(at)
    return found


def check_before(checks: Mapping[str, Sequence[datetime]], tip: object,
                 at: datetime) -> datetime | None:
    """The newest passing check of `tip` at or before `at`, of the passing checks
    `checks` (`passing_checks`): where waiting to be merged starts, for a landing at
    `at` of the tip `tip`."""
    found = [one for one in checks.get(str(tip), ()) if one <= at]
    return max(found) if found else None


def _member(event: Mapping) -> tuple[str, str, str]:
    return (str(event.get(write.ROUND)), str(event.get("stage")), str(event.get("tip")))


def _runs_of(event: Mapping) -> list[str]:
    """The CI runs a queue event names: a read's `runs`, a full run's `run`."""
    if event.get("event") == queue_file.RUN and event.get("kind") == queue_file.READ_KIND:
        found = event.get("runs") or ()
    elif event.get("event") in (queue_file.GREEN, queue_file.RED):
        found = event.get("run") or ()
    else:
        return []
    if isinstance(found, (str, int)):
        found = (found,)
    return [str(one) for one in found if one not in (None, "")]


def round_events(name: str, settings=None, *, home: folders.Home | None = None,
                 unread: list[RoundsError] | None = None) -> list[dict]:
    """The events of the round `name`'s log, empty when it can't be read.

    `home` is the round's project as `folders.home` or `folders.homes` gave it, for a
    caller that has worked it out already; left out, it is worked out here. With
    `unread`, a list, the log is read as a round's log (`log.read_round`), so a log that
    holds no event, or that does not start with the round's opening, can't be read
    either, and the error of a log that can't be read is appended to `unread` beside the
    empty list given back."""
    try:
        project, slug = folders.split(name)
        where = folders.home(project, settings) if home is None else home
        path = log.round_log(where.round_dir(slug))
        return log.read(path) if unread is None else log.read_round(path)
    except RoundsError as exc:
        if unread is not None:
            unread.append(exc)
        return []


def rulings_of(repo: str, settings=None) -> list[Ruling]:
    """The project's standing rulings, `S<n>`, oldest first; empty when its log can't be
    read."""
    try:
        found = log.read(log.project_log(folders.home(repo, settings).rounds_dir))
    except RoundsError:
        return []
    return [Ruling(str(one["id"]), _when(one["at"]), str(one.get("text") or ""))
            for one in found if one.get("type") == "ruling.recorded"
            and STANDING.fullmatch(str(one.get("id") or ""))]


def place(settings, repo: str) -> Path:
    """Where git and gh run for the repo: the lander's worktree, else the repo's root."""
    found = batching.place_of(settings, repo)
    if found.is_dir():
        return found
    return folders.root(repo)[1]


def load(repo: str, *, now: datetime, since: datetime, settings=None, env=None,
         most: int | None = None, fetch=None,
         on_reading: Callable[[int], None] | None = None) -> Records:
    """The records of `repo` at `now`, with the CI timings of the runs named since
    `since`, newest-named first, at most `most` of them read from GitHub."""
    settings = own.load() if settings is None else settings
    events = queue_file.read(repo, env).events
    found = Records(repo=repo, now=now, events=events)
    for name in dict.fromkeys(str(one.get(write.ROUND)) for one in found.events
                              if one.get("event") in (queue_file.JOIN, queue_file.LANDED)):
        passing_checks(round_events(name, settings), into=found.checks)
    found.rulings = rulings_of(repo, settings)
    for event in found.events:
        for run in _runs_of(event):
            found.named.setdefault(run, _when(event["at"]))
    wanted = sorted((run for run, at in found.named.items() if at >= since),
                    key=lambda run: found.named[run], reverse=True)
    if wanted:
        try:
            where = place(settings, repo)
        except RoundsError:
            where = None
        found.timings = ci_times.read(
            repo, wanted, cwd=where, slug=ci_times.slug_of(settings, repo),
            events=found.events, most=most, env=env, fetch=fetch, on_reading=on_reading)
    return found


# -- the figures -------------------------------------------------------------------------

@dataclass
class Figures:
    """The five figures over one window, `lo` to `hi`, of `days` days."""

    lo: datetime
    hi: datetime
    landed: int = 0
    no_check: int = 0
    to_land_s: list[float] = field(default_factory=list)
    waiting_s: list[float] = field(default_factory=list)
    red: int = 0
    judged: int = 0
    causes: dict[str, int] = field(default_factory=dict)
    waits_s: list[float] = field(default_factory=list)
    lengths_s: list[float] = field(default_factory=list)
    runs_named: int = 0
    runs_unread: int = 0

    @property
    def days(self) -> float:
        return (self.hi - self.lo) / DAY

    @property
    def check_to_land_s(self) -> float | None:
        return _median(self.to_land_s + self.waiting_s)

    @property
    def red_rate(self) -> float | None:
        return self.red / self.judged if self.judged else None

    @property
    def read_whole(self) -> bool:
        """Whether enough of the runs the window names were read for its CI timings."""
        return (not self.runs_named
                or (self.runs_named - self.runs_unread) / self.runs_named >= READ_SHARE)


def cause_of(records: Records, batch: str) -> str:
    """The cause of the red batch `batch`, the first that holds of: `own` (a member
    ejected as CI red from the batch's line), `flake` (a `flaky` event), `main` (its
    failures excused as the target's own), `flake` (a green read after its red one, or
    every member it was built with landed at its tip), `open` (not ended), `unknown`."""
    line, todo = set(), [batch]
    while todo:
        one = todo.pop()
        if one not in line:
            line.add(one)
            todo += records.children.get(one, [])
    events = records.by_batch.get(batch, [])
    for event in records.ejected_red:
        named = (event.get("batch"), (event.get("initial") or [None])[0],
                 event.get("confirmation"))
        if {str(one) for one in named if one is not None} & line:
            return "own"
    if any(one.get("event") == "flaky" for one in events):
        return "flake"
    if any(one.get("kind") == batching.EXCUSED for one in events):
        return "main"
    seen_red = False
    for one in events:
        if one.get("event") == queue_file.RUN and one.get("kind") == queue_file.READ_KIND:
            if one.get("reading") == "red":
                seen_red = True
            elif one.get("reading") == "green" and seen_red:
                return "flake"
    members = records.members_of.get(batch, [])
    if members and all(one in records.landed_at for one in members):
        return "flake"
    if not any(one.get("event") == queue_file.BATCH and one.get("state") == queue_file.ENDED
               for one in events):
        return "open"
    return "unknown"


def figures(records: Records, lo: datetime, hi: datetime, *,
            waiting: bool = False) -> Figures:
    """The figures from `lo` to `hi`; with `waiting`, each member waiting at `hi` counts
    in check-to-land at its age so far."""
    found = Figures(lo=lo, hi=hi)
    for event in records.landings(lo, hi):
        at = _when(event["at"])
        checked = records.check_before(str(event.get("tip")), at)
        found.landed += 1
        if checked is None:
            found.no_check += 1
        else:
            found.to_land_s.append((at - checked).total_seconds())
    if waiting:
        for _name, _stage, tip in records.waiting_at(hi):
            checked = records.check_before(tip, hi)
            if checked is not None:
                found.waiting_s.append((hi - checked).total_seconds())
    for batch, events in records.by_batch.items():
        end = next((one for one in events if one.get("event") == queue_file.BATCH
                    and one.get("state") == queue_file.ENDED), None)
        if end is None or not lo <= _when(end["at"]) < hi:
            continue
        reads = [one.get("reading") for one in events
                 if one.get("event") == queue_file.RUN
                 and one.get("kind") == queue_file.READ_KIND
                 and one.get("reading") in ("green", "red")]
        local_codes = [one.get("exit_code") for one in events
                   if one.get("event") == queue_file.RUN and one.get("kind") == batching.LOCAL
                   and one.get("exit_code") is not None]
        if not reads and not local_codes:
            continue
        found.judged += 1
        if "red" in reads or any(code != 0 for code in local_codes):
            found.red += 1
            cause = cause_of(records, batch)
            found.causes[cause] = found.causes.get(cause, 0) + 1
    for one in records.timings.every_attempt():
        if lo <= one.created < hi:
            found.waits_s += list(one.waits_s)
            if one.length_s is not None:
                found.lengths_s.append(one.length_s)
    named = [run for run, at in records.named.items() if lo <= at < hi]
    found.runs_named = len(named)
    found.runs_unread = sum(1 for run in named if run in records.timings.unread)
    return found


# -- the rule ----------------------------------------------------------------------------

@dataclass(frozen=True)
class Measure:
    """One metric of one window: its value (landed is a day's landings), how many it is
    made from, and whether enough of its runs were read."""

    value: float | None
    count: int
    whole: bool = True


def measure(found: Figures, metric: str) -> Measure:
    if metric == "landed":
        return Measure(found.landed / found.days if found.days else 0.0, found.landed)
    if metric == "check-to-land":
        return Measure(found.check_to_land_s, len(found.to_land_s) + len(found.waiting_s))
    if metric == "red-rate":
        return Measure(found.red_rate, found.judged)
    if metric == "runner-wait":
        return Measure(_median(found.waits_s), len(found.waits_s), found.read_whole)
    return Measure(_median(found.lengths_s), len(found.lengths_s), found.read_whole)


#: How near an edge a value may fall short and still be on it.
_EDGE = 1e-9


def _moved(high: float, low: float, floor: float) -> bool:
    """Whether `high` is at least `FACTOR` times `low` and past it by `floor`; a value on
    the edge counts, whatever the float arithmetic makes of it."""
    return high >= FACTOR * low - _EDGE and high - low >= floor - _EDGE


def verdict(metric: str, window: Measure, base: Measure) -> str:
    """`WORSE`, `BETTER` or `SAME` for the window against the baseline, or `TOO_FEW`."""
    if base.count < BASE_LEAST or base.value is None or window.value is None:
        return TOO_FEW
    if metric == "landed":
        if _moved(base.value, window.value, LANDED_FLOOR):
            return WORSE
        if _moved(window.value, base.value, LANDED_FLOOR):
            return BETTER
        return SAME
    if window.count < WINDOW_LEAST or not (window.whole and base.whole):
        return TOO_FEW
    floor = FLOORS[metric]
    if _moved(window.value, base.value, floor):
        return WORSE
    if _moved(base.value, window.value, floor):
        return BETTER
    return SAME


def way_of(metric: str, said: str) -> str | None:
    """Which way a metric moved by its verdict: `up`, `down`, or None for no change."""
    if said not in (WORSE, BETTER):
        return None
    up = (said == BETTER) == (metric == "landed")
    return "up" if up else "down"


@dataclass
class Comparison:
    """The window (the 24 hours to `at`) against the baseline (the 7 days before), each
    metric's verdict, and the members waiting at `at`."""

    at: datetime
    window: Figures
    base: Figures
    verdicts: dict[str, str]
    waiting: int

    @property
    def worse(self) -> list[str]:
        return [one for one in METRICS if self.verdicts[one] == WORSE]


def compare(records: Records) -> Comparison:
    """The alert's comparison at `records.now`."""
    at = records.now
    window = figures(records, at - DAY, at, waiting=True)
    base = figures(records, at - DAY - WEEK, at - DAY)
    waiting = len(records.waiting_at(at))
    verdicts = {metric: verdict(metric, measure(window, metric), measure(base, metric))
                for metric in METRICS}
    if verdicts["landed"] == WORSE and not waiting:
        verdicts["landed"] = SAME
    return Comparison(at, window, base, verdicts, waiting)


# -- showing -----------------------------------------------------------------------------

def _minutes(seconds: float | None) -> str:
    return "-" if seconds is None else f"{seconds / 60:.0f} min"


def _seconds(seconds: float | None) -> str:
    return "-" if seconds is None else f"{seconds:.0f} s"


def _percent(share: float | None) -> str:
    return "-" if share is None else f"{share * 100:.0f} %"


def value_of(metric: str, one: Measure) -> str:
    """A metric's value as printed."""
    if metric == "landed":
        return f"{one.value:.1f} a day"
    if metric == "red-rate":
        return _percent(one.value)
    if metric == "runner-wait":
        return _seconds(one.value)
    return _minutes(one.value)


def causes_of(found: Figures) -> str:
    return "/".join(str(found.causes.get(one, 0)) for one in CAUSES)


def worse_line(metric: str, comparison: Comparison) -> str:
    """One worsened metric, as the message and the command say it."""
    window, base = comparison.window, comparison.base
    if metric == "landed":
        return (f"landed: {window.landed}, against {base.landed / base.days:.1f} a day; "
                f"{comparison.waiting} builds wait now")
    if metric == "check-to-land":
        return (f"check-to-land: {_minutes(window.check_to_land_s)} ({len(window.to_land_s)} "
                f"landed, {len(window.waiting_s)} waiting), against "
                f"{_minutes(base.check_to_land_s)}")
    if metric == "red-rate":
        split = ", ".join(f"{one} {window.causes[one]}" for one in CAUSES
                          if window.causes.get(one))
        return (f"red rate: {_percent(window.red_rate)} ({window.red} of {window.judged}"
                f"{': ' + split if split else ''}), against {_percent(base.red_rate)}")
    if metric == "runner-wait":
        return (f"runner wait: {_seconds(_median(window.waits_s))} ({len(window.waits_s)} "
                f"jobs), against {_seconds(_median(base.waits_s))}")
    return (f"run length: {_minutes(_median(window.lengths_s))} ({len(window.lengths_s)} "
            f"runs), against {_minutes(_median(base.lengths_s))}")


@dataclass(frozen=True)
class Landing:
    """A first-parent commit of the target: its id, time, and how it is named."""

    commit: str
    at: datetime
    name: str


def landings_on(records: Records, settings, lo: datetime, hi: datetime) -> tuple[
        str | None, list[Landing], str | None]:
    """The target's name, its first-parent commits from `lo` to `hi` newest first, each
    named by round and stage where a `landed` event's `landing` is it, else by its
    subject; and why they could not be read, None when they were."""
    target = next((one.get("target") for one in reversed(records.events)
                   if one.get("event") == queue_file.BATCH and one.get("target")), None)
    target = target or own.build_setting(settings, records.repo, "into")
    if not target:
        return None, [], "the queue names no target"
    try:
        where = place(settings, records.repo)
    except (RoundsError, OSError) as exc:
        return target, [], str(exc) or type(exc).__name__
    answer = gitreads.Git(where).answer(
        "log", "--first-parent", "--format=%H %cI %s", f"--since={lo.isoformat()}",
        str(target), "--", timeout_s=GIT_TIMEOUT_S)
    if not answer.answered:
        return target, [], answer.said
    if not answer.ok:
        try:
            os.scandir(where).close()
        except OSError as exc:  # git could not enter the folder
            return target, [], str(exc)
        said = answer.err.decode("utf-8", "replace").strip().splitlines()
        return target, [], f"git log exited {answer.code}" + (f": {said[-1]}" if said else "")
    named = {}
    for one in records.events:
        if one.get("event") == queue_file.LANDED and one.get("landing"):
            named[str(one["landing"])] = f"{one.get(write.ROUND)} {one.get('stage')}"
    found = []
    for line in answer.shown.splitlines():
        commit, _space, rest = line.partition(" ")
        stamp, _space, subject = rest.partition(" ")
        try:
            at = _when(stamp)
        except ValueError:
            continue
        if not lo <= at <= hi:
            continue
        name = next((value for key, value in named.items()
                     if commit.startswith(key) or key.startswith(commit)), subject)
        found.append(Landing(commit, at, name))
    return target, found, None


def _clock_of(at: datetime, now: datetime) -> str:
    """A time in the tie window: its hour and minute, with the day when it is not today."""
    at, now = at.astimezone(timezone.utc), now.astimezone(timezone.utc)
    return at.strftime("%H:%M") if at.date() == now.date() else at.strftime("%m-%d %H:%M")  # noqa: MX7 -- throughput windows are UTC


def ruling_words(one: Ruling, now: datetime) -> str:
    text = " ".join(one.text.split())
    if len(text) > RULING_CHARS:
        text = text[:RULING_CHARS].rstrip() + " ..."
    return f'{one.id} {_clock_of(one.at, now)} "{text}"'


def landing_words(one: Landing, now: datetime) -> str:
    return f"{one.commit[:7]} {_clock_of(one.at, now)} {one.name}"


def _capped(words: list[str], most: int | None) -> str:
    if most is None or len(words) <= most:
        return "; ".join(words)
    return "; ".join(words[:most]) + f"; and {len(words) - most} more"


@dataclass
class Tie:
    """What came before a worsening: the standing rulings and the landings of the 48
    hours to `at`, newest first."""

    rulings: list[Ruling]
    target: str | None
    landings: list[Landing]
    unread: str | None


def tie(records: Records, settings) -> Tie:
    lo, hi = records.now - TIE, records.now
    rulings = sorted((one for one in records.rulings if lo <= one.at <= hi),
                     key=lambda one: one.at, reverse=True)
    target, landings, unread = landings_on(records, settings, lo, hi)
    return Tie(rulings, target, landings, unread)


def tie_lines(found: Tie, now: datetime, *, most_rulings: int | None = None,
              most_landings: int | None = None) -> tuple[str, str]:
    rulings = _capped([ruling_words(one, now) for one in found.rulings], most_rulings)
    if found.unread is not None:
        landings = f"not read ({found.unread})"
    else:
        landings = _capped([landing_words(one, now) for one in found.landings],
                           most_landings) or "none"
    return rulings or "none", landings


def message(records: Records, comparison: Comparison, metrics: Sequence[str],
            found: Tie) -> str:
    """The director's message about the metrics worse now."""
    rulings, landings = tie_lines(found, records.now, most_rulings=RULINGS_SHOWN,
                                  most_landings=LANDINGS_SHOWN)
    return "\n".join([
        f"For the director of {records.repo}: build throughput worsened in the 24 hours "
        f"to {_shown(records.now)} UTC, against the 7 days before.",
        *(f"- {worse_line(one, comparison)}" for one in metrics),
        f"Standing rulings recorded in the 48 hours before, newest first: {rulings}",
        f"Landed on {found.target or 'the target'} in the 48 hours before, newest first: "
        f"{landings}",
        f"Every figure and the full lists: moxi rounds throughput --repo {records.repo}",
    ])


# -- expected effects --------------------------------------------------------------------

@dataclass(frozen=True)
class Effect:
    """One metric before and after a time `at`: the expected way (None for none), how
    many days of the 7 after have passed, the two measures, and the verdict."""

    label: str
    metric: str
    way: str | None
    at: datetime
    days_after: float
    before: Measure
    after: Measure
    said: str

    @property
    def too_soon(self) -> bool:
        return self.days_after < 7

    @property
    def held(self) -> bool:
        """Whether a CI timing's runs are not all read yet, so the line may change."""
        return not (self.before.whole and self.after.whole)

    def line(self) -> str:
        head = (f"{self.label}: {self.metric}"
                + (f" expected {self.way}" if self.way else ""))
        if self.too_soon:
            return (f"{head}: {int(self.days_after)} days of 7, too soon "
                    f"({value_of(self.metric, self.before)} before, "
                    f"{value_of(self.metric, self.after)} so far)")
        unit = " judged" if self.metric == "red-rate" else ""
        shown = (f"{value_of(self.metric, self.before)} ({self.before.count}{unit}) before, "
                 f"{value_of(self.metric, self.after)} ({self.after.count}) after")
        if self.said == TOO_FEW:
            return f"{head}: {shown}: {TOO_FEW}"
        moved = way_of(self.metric, self.said)
        if moved is None:
            return f"{head}: {shown}: {SAME}"
        words = f"{moved}, {self.said}"
        if self.way:
            words += ", as expected" if moved == self.way else ", not as expected"
        return f"{head}: {shown}: {words}"


def effects(records: Records, label: str, at: datetime,
            expected: Sequence[tuple[str, str | None]]) -> list[Effect]:
    """Each `(metric, way)` of `expected`, the 7 days before `at` against the 7 days
    after (or the days so far)."""
    end = min(at + WEEK, records.now)
    before = figures(records, at - WEEK, at)
    after = figures(records, at, end) if end > at else Figures(lo=at, hi=at + DAY)
    found = []
    for metric, way in expected:
        then, since = measure(before, metric), measure(after, metric)
        found.append(Effect(label, metric, way, at, max(0.0, (end - at) / DAY), then, since,
                            verdict(metric, since, then)))
    return found


def design_file(name: str, settings=None) -> Path:
    project, slug = folders.split(name)
    return folders.home(project, settings).round_dir(slug) / versions.DESIGN_FILE


def expected_of(name: str, settings=None) -> list[tuple[str, str]]:
    """The `[[expect]]` rows of the round's design, empty when it has none or can't be
    read."""
    try:
        found = design_block.read(design_file(name, settings))
    except (RoundsError, OSError):
        return []
    return [(one.metric, one.way) for one in found.expects]


def landed_rounds(records: Records) -> dict[str, datetime]:
    """Each round with a stage landed through the queue, with its newest landing."""
    found: dict[str, datetime] = {}
    for event in records.events:
        if event.get("event") == queue_file.LANDED:
            at = _when(event["at"])
            name = str(event.get(write.ROUND))
            if name not in found or at > found[name]:
                found[name] = at
    return found


def recent_effects(records: Records, settings) -> list[Effect]:
    """The expected effects of every round whose newest landing is in the last
    `EXPECT_DAYS` days."""
    found = []
    for name, at in sorted(landed_rounds(records).items(), key=lambda one: one[1]):
        if records.now - at > timedelta(days=EXPECT_DAYS):
            continue
        rows = expected_of(name, settings)
        if rows:
            found += effects(records, name, at, rows)
    return found


# -- the watcher -------------------------------------------------------------------------

def utc_now() -> datetime:
    """The time `moxi rounds throughput` reads as now, UTC."""
    return datetime.now(timezone.utc)


def told_today(queue: queue_file.Queue, now: datetime) -> set[str]:
    """The metrics a throughput message has named on the UTC day of `now`: the `day` its
    record holds, the UTC day of the check that sent it, or for a record without one the
    UTC day of its `at`."""
    day = now.astimezone(timezone.utc).date().isoformat()
    found: set[str] = set()
    for one in queue.told:
        if one.get("about") != ABOUT:
            continue
        told_day = one.get("day") or (
            _when(one["at"]).astimezone(timezone.utc).date().isoformat()
            if one.get("at") else None)
        if told_day == day:
            found.update(one.get("metrics") or ())
    return found


class Watcher:
    """The lander's throughput check for `repo`: `tell_if_due` does its work on the
    first call and then at most once every `WATCH_S`, by `clock`. `fetch` stands in for
    the GitHub read, `comms` for comms' API."""

    def __init__(self, repo: str, *, settings=None, env=None, comms=telling.LOAD,
                 clock: Callable[[], float] = time.time,
                 say: Callable[[str], None] = print, fetch=None):
        self.repo, self.settings, self.env = repo, settings, env
        self.comms, self.clock, self.say, self.fetch = comms, clock, say, fetch
        self.next_s: float | None = None
        self.teller: telling.Teller | None = None

    def tell_if_due(self) -> None:
        now_s = self.clock()
        if self.next_s is not None and now_s < self.next_s:
            return
        self.next_s = now_s + WATCH_S
        try:
            self.check(datetime.fromtimestamp(now_s, timezone.utc))
        except UnfencedTest:
            raise
        except Exception as exc:  # noqa: BLE001  (a failed check is said; the pass goes on)
            self.say(f"lander of {self.repo}: throughput: {exc}")

    def check(self, now: datetime) -> None:
        """Compare now, and tell the director what is worse and what is due."""
        settings = own.load() if self.settings is None else self.settings
        if self.teller is None:
            self.teller = telling.Teller(self.repo, env=self.env, comms=self.comms,
                                         clock=self.clock, say=self.say)
        records = load(self.repo, now=now, since=now - timedelta(days=EXPECT_DAYS) - WEEK,
                       settings=settings, env=self.env, most=WATCH_READS, fetch=self.fetch)
        to = own.build_setting(settings, self.repo, "director") or None
        comparison = compare(records)
        queue = queue_file.read(self.repo, self.env)
        metrics = [one for one in comparison.worse if one not in told_today(queue, now)]
        if metrics:
            day = now.astimezone(timezone.utc).date().isoformat()
            key = f"{ABOUT}:{self.repo}:{day}:{'+'.join(metrics)}:{to}"
            self.teller.tell(to, ABOUT, key,
                             message(records, comparison, metrics, tie(records, settings)),
                             why_nobody="no director set", metrics=metrics, day=day)
        self.tell_effects(records, settings, queue, to)

    def tell_effects(self, records: Records, settings, queue: queue_file.Queue,
                     to: str | None) -> None:
        """Tell the director, once, the before/after lines of each round landed 7 to
        `EXPECT_DAYS` days ago whose design names expected effects."""
        told = {str(one.get("source_key") or one.get("key")) for one in queue.told}
        for name, at in landed_rounds(records).items():
            age = records.now - at
            if age < WEEK or age > timedelta(days=EXPECT_DAYS):
                continue
            key = f"expect:{name}:{ci_times.iso(at)}:{to}"
            if key in told:
                continue
            rows = expected_of(name, settings)
            if not rows:
                continue
            found = effects(records, name, at, rows)
            if any(one.held for one in found):
                continue
            text = "\n".join([
                f"For the director of {self.repo}: {name} landed {_shown(at)} UTC. Seven "
                "days on, its expected effects:",
                *(f"- {one.line()}" for one in found),
                f"Every figure: moxi rounds throughput --repo {self.repo} --round {name}"])
            self.teller.tell(to, ABOUT, key, text, why_nobody="no director set")


# -- the command -------------------------------------------------------------------------

@dataclass
class Report:
    """What `moxi rounds throughput` prints for one repo."""

    repo: str
    records: Records
    days: list[tuple[datetime, Figures | None]]
    seven: Figures
    seven_before: Figures
    comparison: Comparison
    tied: Tie | None
    effects: list[Effect]


def since_for(now: datetime, days: int) -> datetime:
    """How far back the command reads runs: its daily rows, the two 7-day rows, and the
    7 days before a landing of the last `EXPECT_DAYS` days."""
    first = _day_start(now) - (days - 1) * DAY
    return min(first, now - 2 * WEEK, now - timedelta(days=EXPECT_DAYS) - WEEK)


def _day_start(at: datetime) -> datetime:
    at = at.astimezone(timezone.utc)
    return datetime(at.year, at.month, at.day, tzinfo=timezone.utc)


def report(records: Records, settings, *, days: int = DAYS) -> Report:
    now = records.now
    start = records.first_at
    rows = []
    for back in range(days - 1, -1, -1):
        lo = _day_start(now) - back * DAY
        hi = min(lo + DAY, now)
        if start is None or lo + DAY <= start:
            rows.append((lo, None))
        else:
            rows.append((lo, figures(records, lo, hi)))
    comparison = compare(records)
    return Report(
        repo=records.repo, records=records, days=rows,
        seven=figures(records, now - WEEK, now),
        seven_before=figures(records, now - 2 * WEEK, now - WEEK),
        comparison=comparison,
        tied=tie(records, settings) if comparison.worse else None,
        effects=recent_effects(records, settings))


def _cells(found: Figures, *, per_day: bool = False) -> list[str]:
    to_land = _minutes(_median(found.to_land_s))
    to_land += f" ({len(found.to_land_s)})" if found.to_land_s else ""
    if found.no_check:
        to_land += f" {found.no_check} no check"
    landed = (f"{found.landed} ({found.landed / found.days:.1f} a day)" if per_day
              else str(found.landed))
    waits = _seconds(_median(found.waits_s))
    waits += f" ({len(found.waits_s)})" if found.waits_s else ""
    lengths = _minutes(_median(found.lengths_s))
    lengths += f" ({len(found.lengths_s)})" if found.lengths_s else ""
    return [landed, to_land, f"{found.red}/{found.judged}", causes_of(found), waits,
            lengths]


def _table(rows: list[list[str]]) -> list[str]:
    widths = [max(len(row[index]) for row in rows if len(row) > index)
              for index in range(max(len(row) for row in rows))]
    return ["  ".join(cell.ljust(widths[index]) if index < len(row) - 1 else cell
                      for index, cell in enumerate(row)).rstrip() for row in rows]


def unread_line(records: Records) -> str | None:
    unread = records.timings.unread
    if not unread:
        return None
    named = len(records.timings.attempts) + len(unread)
    whys = sorted(set(unread.values()))
    return (f"not read from GitHub: {len(unread)} run{'s' if len(unread) != 1 else ''} of "
            f"{named} ({'; '.join(whys)}); runner wait and run length over the reads "
            "that came back")


def as_text(found: Report) -> list[str]:
    comparison = found.comparison
    rows = [["day", "landed", "check-to-land", "red/judged",
             "causes " + "/".join(CAUSES), "runner wait", "run length"]]
    for lo, one in found.days:
        rows.append([lo.strftime("%Y-%m-%d"), "no queue record"] if one is None  # noqa: MX7 -- throughput rows are UTC days
                    else [lo.strftime("%Y-%m-%d"), *_cells(one)])  # noqa: MX7 -- throughput rows are UTC days
    rows.append(["7 days to now", *_cells(found.seven, per_day=True)])
    rows.append(["7 days before", *_cells(found.seven_before, per_day=True)])
    lines = [f"{found.repo}: throughput, UTC days, medians with counts", *_table(rows)]
    head = "last 24 hours against the 7 days before"
    if comparison.worse:
        lines.append(f"{head}: worse: "
                     + "; ".join(worse_line(one, comparison) for one in comparison.worse))
    else:
        few = [one for one in METRICS if comparison.verdicts[one] == TOO_FEW]
        lines.append(f"{head}: nothing worse"
                     + (f" ({TOO_FEW}: {', '.join(few)})" if few else ""))
    if found.tied is not None:
        rulings, landings = tie_lines(found.tied, found.records.now)
        lines.append(f"  standing rulings in the 48 hours before: {rulings}")
        lines.append(f"  landed on {found.tied.target or 'the target'} in the 48 hours "
                     f"before, newest first: {landings}")
    if found.effects:
        lines.append("expected effects due or under way:")
        lines += [f"  {one.line()}" for one in found.effects]
    unread = unread_line(found.records)
    if unread:
        lines.append(unread)
    return lines


def figures_json(found: Figures) -> dict:
    return {"from": ci_times.iso(found.lo), "to": ci_times.iso(found.hi),
            "landed": found.landed, "no_check": found.no_check,
            "check_to_land_s": _median(found.to_land_s), "red": found.red,
            "judged": found.judged, "causes": {one: found.causes.get(one, 0) for one in CAUSES},
            "runner_wait_s": _median(found.waits_s), "jobs": len(found.waits_s),
            "run_length_s": _median(found.lengths_s), "runs": len(found.lengths_s),
            "runs_unread": found.runs_unread}


def effect_json(one: Effect) -> dict:
    return {"label": one.label, "metric": one.metric, "way": one.way,
            "at": ci_times.iso(one.at), "days_after": round(one.days_after, 2),
            "before": {"value": one.before.value, "count": one.before.count},
            "after": {"value": one.after.value, "count": one.after.count},
            "said": TOO_FEW if one.too_soon else one.said,
            "too_soon": one.too_soon, "line": one.line()}


def as_json(found: Report) -> dict:
    comparison = found.comparison
    window = figures_json(comparison.window)
    window["check_to_land_s"] = comparison.window.check_to_land_s
    window["waiting"] = len(comparison.window.waiting_s)
    out = {"repo": found.repo,
           "days": [{"day": lo.strftime("%Y-%m-%d"), "queue_record": one is not None,  # noqa: MX7 -- structured UTC day
                     **(figures_json(one) if one is not None else {})}
                    for lo, one in found.days],
           "seven_days": figures_json(found.seven),
           "seven_days_before": figures_json(found.seven_before),
           "last_24_hours": window, "verdicts": comparison.verdicts,
           "worse": comparison.worse,
           "effects": [effect_json(one) for one in found.effects],
           "not_read": dict(sorted(found.records.timings.unread.items()))}
    if found.tied is not None:
        out["rulings"] = [{"id": one.id, "at": ci_times.iso(one.at), "text": one.text}
                          for one in found.tied.rulings]
        out["target"] = found.tied.target
        out["landings"] = [{"commit": one.commit, "at": ci_times.iso(one.at),
                            "name": one.name} for one in found.tied.landings]
        out["landings_unread"] = found.tied.unread
    return out


def ruling_at(repo: str, ruling: str, settings=None) -> datetime:
    """When the project's standing ruling `ruling` was recorded. Raises `BadArgument`."""
    found = next((one for one in rulings_of(repo, settings) if one.id == ruling), None)
    if found is None:
        raise BadArgument(f"{repo} has no standing ruling {ruling}",
                          f"give an ISO time, or a standing ruling of {repo}")
    return found.at


def since_of(text: str) -> datetime | None:
    """An ISO time given to `--since`, UTC when it names no zone; None for a ruling's id."""
    if STANDING.fullmatch(text):
        return None
    try:
        return ci_times.when(text)
    except ValueError:
        raise BadArgument(f"--since {text} is neither an ISO time nor a standing ruling's "
                          "id", "give a time as 2026-12-01T12:00Z, or S<n>") from None


def round_landing(name: str, repos: Iterable[str], *, env=None) -> tuple[str, datetime] | None:
    """The queue repo and time of the round's newest landing, None when it has none."""
    found = None
    for repo in repos:
        for event in queue_file.read(repo, env).events:
            if event.get("event") == queue_file.LANDED and event.get(write.ROUND) == name:
                at = _when(event["at"])
                if found is None or at > found[1]:
                    found = (repo, at)
    return found


def as_words(found: Sequence[Effect]) -> list[str]:
    return [one.line() for one in found]


__all__ = ["WATCH_S", "WATCH_READS", "ABOUT", "METRICS", "CAUSES", "FACTOR",
           "LANDED_FLOOR", "FLOORS", "BASE_LEAST", "WINDOW_LEAST", "READ_SHARE", "DAYS",
           "EXPECT_DAYS", "RULINGS_SHOWN", "LANDINGS_SHOWN", "WORSE", "BETTER", "SAME",
           "TOO_FEW", "Ruling", "Records", "check_before", "passing_checks", "Figures",
           "Measure", "Comparison", "Landing",
           "Tie", "Effect", "Report", "Watcher", "load", "figures", "cause_of", "measure",
           "verdict", "way_of", "compare", "worse_line", "message", "tie", "effects",
           "expected_of", "recent_effects", "told_today", "utc_now", "report", "as_text", "as_json",
           "since_for", "since_of", "ruling_at", "round_landing", "as_words",
           "rulings_of", "round_events", "landings_on", "landed_rounds", "design_file",
           "place", "unread_line", "figures_json", "effect_json", "value_of"]
