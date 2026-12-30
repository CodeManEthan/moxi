"""Where a build would be placed: here, on this computer, or in a Claude cloud session.

**Whether a build fits.** A build does not fit a cloud session when any of these lines
holds, and the first that holds is the reason (`fit_of`):

1. its project sets no `cloud_build.start`, or cloud is not installed (or offers no
   interface `CLOUD_INTERFACE`);
2. its stage declares `systems`, a Windows or macOS proof its builder makes itself;
3. its stage's `touches` holds a word of `cloud_build.not_touches`;
4. its brief holds more slices than `cloud_build.slices_max`, where that is above 0;
5. it was marked to build here;
6. its brief, with the stage's base brief, is longer than `BRIEF_CHARS_MAX` characters.

Lines 4 and 6 read the brief (`read_brief`). With no brief given they can't be told,
and the answer names them as not known until its brief is given; nothing else of the
answer waits on them.

**The week.** Where `cloud_build.week_stop` is above 0, a build that fits is placed here
once the week of usage of `cloud_build.account` reads that percent or more (`week_of`).
rounds asks usage, an optional neighbour reached only through
`moxi.modules.load("usage", interface=USAGE_INTERFACE)`, whether Claude has room under a
mark at `week_stop` percent of the 7-day window. Without usage, with one that offers no
such interface, with no reading of the account's week, or with an answer usage can't
give, the build is placed here and the reason says so; nothing in rounds fails.

`where_now` puts both together for one build and writes nothing to its round; `of_stage`
reads it for a stage of a round on record, as `moxi rounds place ROUND B<n>` prints it.
Where the week is read, usage's own store of readings is opened as at any read of it;
whether usage may also refresh the account's reading is `pull`, which each caller gives:
`of_stage`, the preview, gives it off. What a
build that fits and is under the week's stop gets then depends on whether one of the
project's `cloud_build.at_once` places is free at its placing, which this module does not
read.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from moxi import modules

from .errors import UnfencedTest

#: The places a build may be given.
HERE = "here"
CLOUD = "cloud"
#: The most characters a build's brief and its base brief may hold together for the
#: build to go to the cloud: the brief rides in the text that starts the session.
BRIEF_CHARS_MAX = 60_000
#: The cloud module's interface a cloud build is started through, the check's own.
CLOUD_INTERFACE = 3
#: The usage module's interface rounds reads the week at: `room` with `usage_account`.
USAGE_INTERFACE = 12
#: The harness a cloud session spends, and the usage window its week is.
HARNESS = "claude"
WEEK_WINDOW = "7d"
#: The lines that read the brief, said as not known while no brief is given.
BRIEF_LINES = (4, 6)
#: The heading of a build brief's numbered slice list.
SLICES_HEADING = "## Slices"

_NUMBERED = re.compile(r"[0-9]+\. \S")
_BRIEF_NAME = re.compile(r"brief-(?P<stage>[a-z0-9]+)-build-(?P<number>[0-9]+)\.md\Z")


@dataclass(frozen=True, kw_only=True, slots=True)
class Brief:
    """What the fit reads of a build's brief: how many slices it holds, and how many
    characters it and its stage's base brief hold together."""

    slices: int
    chars: int


@dataclass(frozen=True, kw_only=True, slots=True)
class Fit:
    """Whether a build fits a cloud session: `fits`, with the number of the first line
    that holds in `line` and its words in `why` when it does not; `unknown` holds the
    lines that read a brief none was given for."""

    fits: bool
    line: int | None
    why: str
    unknown: tuple[int, ...] = ()


@dataclass(frozen=True, kw_only=True, slots=True)
class Week:
    """What the week's stop says: `stops` true places a build here, for `why`. `read`
    is false where `week_stop` is 0 and usage was not asked."""

    stops: bool
    why: str
    read: bool = True


@dataclass(frozen=True, kw_only=True, slots=True)
class Answer:
    """Where a build would be placed now, `HERE` or `CLOUD`, and why, in words. A
    `CLOUD` answer still waits on a free place among `at_once`, and on the lines of
    `unknown`."""

    place: str
    why: str
    fit: Fit
    week: Week | None
    at_once: int


def read_brief(path: Path | str) -> Brief:
    """What `fit_of` reads of the build brief at `path`: the numbered lines of its
    slice list (one where it has none), and its characters with those of the stage's
    base brief beside it, `base-<b>-<n>.md` for `brief-<b>-build-<n>.md`, where there is
    one. Raises `OSError` where the brief can't be read."""
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    chars = len(text)
    base = base_brief(path)
    if base is not None and base.is_file():
        chars += len(base.read_text(encoding="utf-8"))
    return Brief(slices=slices_in(text), chars=chars)


def base_brief(path: Path | str) -> Path | None:
    """The stage's base brief beside the build brief `path`, by its name; None for a
    brief not named as `moxi rounds brief` names a build's."""
    path = Path(path)
    named = _BRIEF_NAME.match(path.name)
    if named is None:
        return None
    return path.with_name(f"base-{named['stage']}-{named['number']}.md")


def slices_in(text: str) -> int:
    """How many slices the brief `text` holds: the numbered lines of its slice list, or
    1 where it has no list, a brief being one piece of work then."""
    lines = text.splitlines()
    try:
        start = lines.index(SLICES_HEADING) + 1
    except ValueError:
        return 1
    count = 0
    for line in lines[start:]:
        if line.startswith("## "):
            break
        if _NUMBERED.match(line):
            count += 1
    return max(count, 1)


def fit_of(table: Mapping, stage, *, brief: Brief | None = None,
           marked_here: bool = False) -> Fit:
    """Whether the build of `stage` fits a cloud session under its project's
    `cloud_build` table `table` (`settings.cloud_build`), by the lines this module's
    docstring numbers. `stage` gives `systems` and `touches`; `brief` is what
    `read_brief` read, None where no brief is given yet; `marked_here` that the build
    was marked to build here. Reads whether cloud loads where `start` names a task."""
    if not str(table.get("start") or ""):
        return Fit(fits=False, line=1, why="its project sets no cloud_build.start, so no "
                                            "build goes to the cloud by itself")
    found = modules.load("cloud", interface=CLOUD_INTERFACE)
    if not found.ok:
        return Fit(fits=False, line=1,
                   why=f"cloud, which starts a cloud session, can't be used here "
                       f"({found.reason or found.state})")
    systems = tuple(getattr(stage, "systems", ()) or ())
    if systems:
        return Fit(fits=False, line=2,
                   why=f"its stage targets {' and '.join(systems)}, and its builder makes "
                       "that proof on the system itself")
    kept = [one for one in getattr(stage, "touches", ()) or ()
            if one in tuple(table.get("not_touches") or ())]
    if kept:
        return Fit(fits=False, line=3,
                   why=f"its stage touches {kept[0]}, which cloud_build.not_touches keeps "
                       "here")
    unknown: list[int] = []
    slices_max = int(table.get("slices_max") or 0)
    if slices_max > 0:
        if brief is None:
            unknown.append(4)
        elif brief.slices > slices_max:
            return Fit(fits=False, line=4,
                       why=f"its brief holds {brief.slices} slices, more than "
                           f"cloud_build.slices_max ({slices_max})")
    if marked_here:
        return Fit(fits=False, line=5, why="it was marked to build here",
                   unknown=tuple(unknown))
    if brief is None:
        unknown.append(6)
    elif brief.chars > BRIEF_CHARS_MAX:
        return Fit(fits=False, line=6,
                   why=f"its brief and its base brief hold {brief.chars:,} characters, "
                       f"more than {BRIEF_CHARS_MAX:,}")
    return Fit(fits=True, line=None, why="it fits a cloud session",
               unknown=tuple(unknown))


def week_of(table: Mapping, *, pull: bool, now: float | None = None) -> Week:
    """What `table`'s `week_stop` says of a build placed now: not read where it is 0;
    else usage's answer for `account`'s 7-day window, a stop wherever usage can't be
    used or has no reading, a reading too old included. Never raises. `pull` is usage's
    own: true lets usage refresh the account's reading, which may start its reader; a
    preview passes false, and only a caller that places a build passes true. `now` is
    passed to usage, None being the clock."""
    stop = table.get("week_stop") or 0
    if not stop:
        return Week(stops=False, why="cloud_build.week_stop is 0, so the week is not "
                                     "read", read=False)
    account = str(table.get("account") or "")
    found = modules.load("usage", interface=USAGE_INTERFACE)
    if not found.ok:
        return Week(stops=True,
                    why=f"cloud_build.week_stop is {_percent(stop)}, and usage, which reads "
                        f"the week, can't be used here ({found.reason or found.state})")
    rule = {"marks": [{"window": WEEK_WINDOW, "percent": stop}]}
    try:
        room = found.api.room(HARNESS, rule, usage_account=account or None, now=now,
                               pull=pull)
    except UnfencedTest:
        raise
    except Exception as exc:  # noqa: BLE001 -- usage is a neighbour: its failure places here
        return Week(stops=True, why=f"usage can't read the week of {account or 'the account'}"
                                    f" ({type(exc).__name__}: {exc})")
    used = getattr(room, "used_percent", None)
    reading = (f"reads {_percent(used)}" if isinstance(used, int | float)
               and not isinstance(used, bool) else "")
    if room.has_room:
        return Week(stops=False, why=f"the week of {account} {reading or 'is'} under "
                                     f"cloud_build.week_stop ({_percent(stop)})")
    if room.reason == "at-mark":
        return Week(stops=True, why=f"the week of {account} {reading or 'is'} at or past "
                                    f"cloud_build.week_stop ({_percent(stop)})")
    return Week(stops=True, why=f"usage gives no reading of the week of {account} "
                                f"({room.reason})")


def where_now(table: Mapping, stage, *, pull: bool, brief: Brief | None = None,
              marked_here: bool = False, now: float | None = None) -> Answer:
    """Where the build of `stage` would be placed now, and why, by `fit_of` and then
    `week_of` (given `pull`), under the project's `cloud_build` table `table`. Writes
    nothing to the round."""
    at_once = int(table.get("at_once") or 0)
    fit = fit_of(table, stage, brief=brief, marked_here=marked_here)
    if not fit.fits:
        return Answer(place=HERE, why=fit.why, fit=fit, week=None, at_once=at_once)
    week = week_of(table, pull=pull, now=now)
    if week.stops:
        return Answer(place=HERE, why=week.why, fit=fit, week=week, at_once=at_once)
    return Answer(place=CLOUD, why=fit.why if not week.read else f"{fit.why}, and {week.why}",
                  fit=fit, week=week, at_once=at_once)


@dataclass(frozen=True, kw_only=True, slots=True)
class Placing:
    """Where the build of `stage` of the round `name` would be placed now: `answer`."""

    name: str
    stage: str
    answer: Answer
    unknown: str | None

    def as_dict(self) -> dict:
        """The placing as `--json` prints it."""
        answer = self.answer
        return {"round": self.name, "stage": self.stage, "place": answer.place,
                "why": answer.why, "line": answer.fit.line,
                "unknown": list(answer.fit.unknown), "unknown_why": self.unknown,
                "at_once": answer.at_once, "recorded": False}

    def lines(self) -> list[str]:
        """The placing in words, as `moxi rounds place` prints it."""
        answer = self.answer
        if answer.place == HERE:
            where = "would be placed here, on this computer"
        else:
            where = (f"would be placed in a cloud session if one of the project's "
                     f"{answer.at_once} cloud build places on this computer is free when "
                     "it is placed, and here if none is")
        said = [f"{self.name} {self.stage}: {where}", f"why: {answer.why}"]
        if self.unknown is not None:
            said.append(f"brief: {self.unknown}")
        said.append("Nothing is written to the round.")
        if answer.week is not None and answer.week.read:
            said.append("usage's own store of readings is opened as at any read of it.")
        return said


def of_stage(target: str, stage_id: str, *, settings=None,
             now: float | None = None) -> Placing:
    """Where the build of `stage_id` of the round `target` would be placed now, read from
    its round's log, its project's `cloud_build` and the neighbours `where_now` asks. No
    brief is given, so the lines that read one are not known; nothing marks a build to
    build here, so line 5 holds for none. Asks usage with `pull` off, so no account is
    refreshed and no reader started: a reading too old or missing places the build here
    for that reason. Writes nothing to the round.

    Raises `BadArgument` for a round or stage that can't be one; `UnknownProject`,
    `NoFolder` or `NoRound` for a round that can't be found; and `Refused` for a stage
    the round never declared or one built as a round of its own."""
    from . import folders, log, needs, questions, stages
    from . import settings as own
    from .errors import BadArgument, NoLog, NoRound, Refused, Unmet

    if not isinstance(target, str) or "/" not in target:
        raise BadArgument(f"{target!r} is not a round",
                          "name the round as <project>/<slug>: place ROUND B<n>")
    if not questions.STAGE.fullmatch(stage_id or ""):
        raise BadArgument(f"{stage_id!r} is not a stage's id",
                          "name the stage as B<n>: place ROUND B<n>")
    project, slug = folders.split(target)
    settings = own.load() if settings is None else settings
    home = needs.home(project, settings)
    name = f"{home.project}/{slug}"
    try:
        state = needs.round_state(log.round_log(home.round_dir(slug)))
    except NoLog:
        raise NoRound(name) from None
    stage = stages.find(state, stage_id)
    if stage is None:
        raise Refused([Unmet(f"{name} declares no stage {stage_id}",
                             f"moxi rounds show {name}")])
    if stage.repo is None:
        raise Refused([Unmet(f"{stage_id} of {name} is the round {stage.round}, which "
                             "builds nothing of its own to place",
                             f"moxi rounds place {stage.round} B<n>")])
    table = own.cloud_build(settings, stage.repo)
    answer = where_now(table, stage, pull=False, now=now)
    return Placing(name=name, stage=stage_id, answer=answer,
                   unknown=unknown_line(answer.fit.unknown, table))


def unknown_line(lines: Sequence[int], table: Mapping) -> str | None:
    """The words for the lines of `lines` no brief was given for, None for none."""
    said = []
    if 4 in lines:
        said.append(f"whether its brief holds more slices than cloud_build.slices_max "
                    f"({table.get('slices_max')})")
    if 6 in lines:
        said.append(f"whether its brief and its base brief are longer than "
                    f"{BRIEF_CHARS_MAX:,} characters")
    if not said:
        return None
    return f"{' and '.join(said)} is not known until its brief is given"


def _percent(value) -> str:
    return f"{value:g}%"


__all__ = [
    # keep-sorted start
    "Answer",
    "BRIEF_CHARS_MAX",
    "BRIEF_LINES",
    "Brief",
    "CLOUD",
    "CLOUD_INTERFACE",
    "Fit",
    "HARNESS",
    "HERE",
    "Placing",
    "SLICES_HEADING",
    "USAGE_INTERFACE",
    "WEEK_WINDOW",
    "Week",
    "base_brief",
    "fit_of",
    "of_stage",
    "read_brief",
    "slices_in",
    "unknown_line",
    "week_of",
    "where_now",
    # keep-sorted end
]
