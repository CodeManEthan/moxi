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

**The placing.** `place` records where a queued build goes (`PLACED`), called under the
round's lock by the one step that marks a build for the queue (`step_workers.mark`),
before the mark, from what `ahead` read with no lock held: the fit, and the week with
usage's pull on, read once. A placing that stands is left as it is. A build that fits,
by the log and its brief as they are under the lock, and that the week does not stop,
takes one of its project's `cloud_build.at_once` places by one add to the project's
count of cloud build places (`count`), a file of its own: an untimed row of its branch
(`branch_of`). That add drops first each row whose stage holds nothing any more
(`holds_nothing`). A full count, a note that the cloud takes nothing now, or a count that
can't be written places it here, as any failure of the placing does.

`where_now` puts both together for one build and writes nothing to its round; `of_stage`
reads it for a stage of a round on record, as `moxi rounds place ROUND B<n>` prints it.
Where the week is read, usage's own store of readings is opened as at any read of it;
whether usage may also refresh the account's reading is `pull`, which each caller gives:
`of_stage`, the preview, gives it off, and `ahead`, which places, gives it on.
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


# -- the placing -----------------------------------------------------------------------

#: The record of a build's placing.
PLACED = "build.placed"
#: The folder, in rounds' state folder, of each project's count of its cloud build places.
SESSIONS_DIR = "cloud-builds"
#: The words of a placing refused by the count.
NO_PLACE = "no cloud place free"


def _no_result(_state, _stage: str, _request: Mapping) -> dict | None:
    """No send of a build is on record here: its place is held until its row is dropped."""
    return None


def _no_read(*_args, **_options):
    """A build's branch is not read by the placing."""
    from .cloud_check import ReadFailed

    raise ReadFailed("a build's placing reads no branch")


def count_kind():
    """The kind of the project's count of cloud build places (`cloud_place.SendKind`): a
    file of its own (`SESSIONS_DIR`), never the checks'."""
    from . import cloud_place
    from . import settings as own

    return cloud_place.SendKind(
        word="build", requested=PLACED, sending="build.sending", sent="build.sent",
        table="cloud_build", sessions_dir=SESSIONS_DIR,
        command="moxi rounds place {name} {stage}", settings_of=own.cloud_build,
        result_of=_no_result, read=_no_read)


def count(repo: str, env=None):
    """The count of the cloud build places of the project `repo` on this machine
    (`cloud_send.Sessions` of `count_kind`)."""
    from . import cloud_send

    return cloud_send.Sessions(repo, env, kind=count_kind())


def branch_of(table: Mapping, *, name: str, stage: str) -> str:
    """The branch the build of `stage` of the round `name` pushes, by `table`'s `branch`
    template: its row's key in the count."""
    project, _, slug = name.partition("/")
    return str(table.get("branch") or "").format(project=project, slug=slug,
                                                 stage=stage.lower())


def _since_open(state, stage_id: str) -> list[dict]:
    """The events of the open build of `stage_id` since its commission, oldest first;
    none where the stage has no open build."""
    from . import builds

    build = builds.current(state, stage_id)
    if build is None or build.ended is not None:
        return []
    return [one for one in state.history if one["n"] > build.n
            and one.get("stage") == stage_id]


def placed_of(state, stage_id: str) -> dict | None:
    """The placing that stands for the open build of `stage_id`: its newest `PLACED`
    since its commission, unless its build step was taken off the queue after it. None
    for none."""
    from . import step_workers, steps

    standing = None
    for one in _since_open(state, stage_id):
        if one["type"] == PLACED:
            standing = one
        elif (one["type"] == step_workers.EVENT and one.get("step") == steps.BUILD
                and one.get("queued") is not True):
            standing = None
    return standing


def marked_here(state, stage_id: str) -> bool:
    """Whether the open build of `stage_id` was marked to build here: its newest placing
    made by hand says so (`here_marked`)."""
    hand = [one for one in _since_open(state, stage_id)
            if one["type"] == PLACED and one.get("here_marked") is not None]
    return bool(hand) and hand[-1].get("here_marked") is True


def holds_nothing(row: Mapping, *, settings=None, env=None) -> bool:
    """Whether the untimed row `row` of a count holds nothing now: its round's log, read
    now, gives its stage no open build placed in the cloud with its build step marked for
    the queue. Raises where the log can't be read, which keeps the row."""
    from . import builds, folders, log, needs, step_workers
    from . import settings as own

    settings = own.load(env) if settings is None else settings
    project, slug = folders.split(str(row["round"]))
    home = needs.home(project, settings)
    state = needs.round_state(log.round_log(home.round_dir(slug)))
    stage_id = str(row["stage"])
    build = builds.current(state, stage_id)
    if build is None or build.ended is not None:
        return True
    standing = placed_of(state, stage_id)
    if standing is None or standing.get("place") != CLOUD:
        return True
    return not step_workers.build_worker(state, build).queued


@dataclass(frozen=True, kw_only=True, slots=True)
class Ahead:
    """What a placing read before the round's lock: the project's `table`, the `brief`
    (None where none could be read) and `answer`, where the build would go by them, its
    week read once; or `failed`, why nothing could be read."""

    table: Mapping
    brief: Brief | None
    answer: Answer | None
    failed: str | None = None


def ahead(state, stage, *, table: Mapping, brief: Path | str | None,
          now: float | None = None) -> Ahead:
    """Read, with no lock held, where the build of `stage` of the round folded in `state`
    would go: its fit by `brief` and by `marked_here`, and the week with usage's pull on,
    which may refresh the account's reading. Never raises but for the test fence."""
    found = None
    try:
        if brief is not None:
            found = read_brief(brief)
        answer = where_now(table, stage, pull=True, brief=found,
                           marked_here=marked_here(state, stage.id), now=now)
    except UnfencedTest:
        raise
    except Exception as exc:  # noqa: BLE001 -- a placing that can't be read places here
        return Ahead(table=table, brief=found, answer=None,
                     failed=f"where it goes could not be read ({type(exc).__name__}: {exc})")
    return Ahead(table=table, brief=found, answer=answer)


def place(state, stage, *, name: str, read: Ahead, settings=None, env=None,
          here_marked: bool | None = None) -> dict | None:
    """The fields of the `PLACED` of the build of `stage` of the round `name`, folded in
    `state` under the round's lock, from what `read` read ahead; None where a placing
    stands. A build that fits now, by the log and its brief, and whose week did not stop
    it, takes a place in its project's count (`count`) by one add, which also sweeps the
    rows that hold nothing (`holds_nothing`); a count that is full, takes nothing now or
    can't be written places it here. `here_marked` is a placing made by hand: true marks
    the build to build here. Never raises but for the test fence."""
    if placed_of(state, stage.id) is not None and here_marked is None:
        return None
    table = read.table
    fields = {"stage": stage.id, "place": HERE, "why": "", "line": None,
              "brief": None if read.brief is None else {
                  "slices": read.brief.slices, "chars": read.brief.chars},
              "week": None, "branch": None, "at_once": int(table.get("at_once") or 0),
              "here_marked": here_marked}
    if read.failed is not None:
        return {**fields, "why": read.failed}
    try:
        marked = here_marked if here_marked is not None else marked_here(state, stage.id)
        fit = fit_of(table, stage, brief=read.brief, marked_here=marked)
        if not fit.fits:
            return {**fields, "why": fit.why, "line": fit.line}
        week = read.answer.week if read.answer is not None else None
        if week is None and table.get("week_stop"):
            return {**fields, "why": "it came to fit while it was placed, and the week "
                                     "was not read"}
        if week is not None and week.read:
            fields["week"] = week.why
            if week.stops:
                return {**fields, "why": week.why}
        return _taken(fields, table, stage, name=name, fit=fit, settings=settings, env=env)
    except UnfencedTest:
        raise
    except Exception as exc:  # noqa: BLE001 -- a placing that fails places here
        return {**fields, "why": f"the placing failed ({type(exc).__name__}: {exc})"}


def _taken(fields: dict, table: Mapping, stage, *, name: str, fit: Fit, settings,
           env) -> dict:
    """`fields` with the place the count gave the build of `stage`: one add."""
    from .cloud_send import NoResult

    branch = branch_of(table, name=name, stage=stage.id)
    places = count(stage.repo, env)
    try:
        added = places.add(branch, wait_s=float(table.get("wait_s") or 0),
                           at_once=int(table.get("at_once") or 0),
                           placed={"round": name, "stage": stage.id},
                           gone=lambda row: holds_nothing(row, settings=settings, env=env))
    except NoResult as exc:
        return {**fields, "why": exc.reason}
    if not added:
        noted = places.nothing_taken(wait_s=float(table.get("wait_s") or 0))
        why = NO_PLACE if noted is None else f"{NO_PLACE}: the cloud takes nothing now " \
                                             f"({noted.why})"
        return {**fields, "why": why}
    said = fit.why if fields["week"] is None else f"{fit.why}, and {fields['week']}"
    return {**fields, "place": CLOUD, "why": said, "branch": branch}


def _percent(value) -> str:
    return f"{value:g}%"


__all__ = [
    # keep-sorted start
    "Ahead",
    "Answer",
    "BRIEF_CHARS_MAX",
    "BRIEF_LINES",
    "Brief",
    "CLOUD",
    "CLOUD_INTERFACE",
    "Fit",
    "HARNESS",
    "HERE",
    "NO_PLACE",
    "PLACED",
    "Placing",
    "SESSIONS_DIR",
    "SLICES_HEADING",
    "USAGE_INTERFACE",
    "WEEK_WINDOW",
    "Week",
    "ahead",
    "base_brief",
    "branch_of",
    "count",
    "count_kind",
    "fit_of",
    "holds_nothing",
    "marked_here",
    "of_stage",
    "place",
    "placed_of",
    "read_brief",
    "slices_in",
    "unknown_line",
    "week_of",
    "where_now",
    # keep-sorted end
]
