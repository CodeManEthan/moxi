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


def count_kind():
    """The kind of the project's count of cloud build places (`cloud_place.SendKind`): a
    build's own send (`cloud_build.kind`), with a file of its own (`SESSIONS_DIR`), never
    the checks'."""
    from . import cloud_build

    return cloud_build.kind()


def count(repo: str, env=None):
    """The count of the cloud build places of the project `repo` on this machine
    (`cloud_send.Sessions` of `count_kind`)."""
    from . import cloud_send

    return cloud_send.Sessions(repo, env, kind=count_kind())


def branch_of(table: Mapping, *, name: str, stage: str) -> str:
    """The base branch name for `stage` of the round `name`, by `table`'s template."""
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
        return _taken(fields, table, state, stage, name=name, fit=fit, settings=settings,
                      env=env)
    except UnfencedTest:
        raise
    except Exception as exc:  # noqa: BLE001 -- a placing that fails places here
        return {**fields, "why": f"the placing failed ({type(exc).__name__}: {exc})"}


def _taken(fields: dict, table: Mapping, state, stage, *, name: str, fit: Fit, settings,
           env) -> dict:
    """`fields` with the place the count gave the build of `stage`: one add."""
    from .cloud_send import NoResult

    template_branch = branch_of(table, name=name, stage=stage.id)
    places = count(stage.repo, env)
    # A sent branch stays on the remote. Give a new placing its own branch while
    # keeping the same booking key for a placing interrupted before it was recorded.
    sent = {str(one.get("branch")) for one in state.history
            if one["type"] == places.kind.sending}
    branch, number = template_branch, 1
    while branch in sent:
        number += 1
        branch = f"{template_branch}-{number}"
    shut = shut_of(stage.repo, env)
    if shut is not None:
        return {**fields, "why": f"{NO_PLACE}: the cloud takes nothing now ({shut['why']})"}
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


# -- the cloud shut by a person's word ---------------------------------------------------

def shut_file(repo: str, env=None) -> Path:
    """The file of the project `repo`'s note that its cloud takes no build until a person
    opens it, beside its count of cloud build places. Match project keys ignoring case."""
    from . import paths

    return paths.state_dir(env) / SESSIONS_DIR / f"{repo.casefold()}.shut.json"


def shut_of(repo: str, env=None) -> dict | None:
    """The note that the project `repo`'s cloud takes no build (`why`, `at`), with no end
    time; None for none. A note that can't be read is no note."""
    import json

    try:
        found = json.loads(shut_file(repo, env).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return found if isinstance(found, dict) and found.get("why") else None


def shut(repo: str, why: str, *, env=None) -> None:
    """Note that the project `repo`'s cloud takes no build, for `why`, until a person opens
    it (`open_cloud`): every placing then places a build here, with no cloud place free.
    Raises `OSError` where the note can't be written."""
    import json

    from moxi import files

    from . import log

    file = shut_file(repo, env)
    file.parent.mkdir(parents=True, exist_ok=True)
    files.atomic_write(file, json.dumps({"why": why, "at": log.stamp()}))


def open_cloud(project: str, *, record: str, env=None) -> dict | None:
    """Open the cloud of `project` to its builds again: its note that the cloud takes no
    build is taken away and returned; None where none stood. `record` is the pointer to
    why, refused where it has no known shape."""
    from . import folders, pointers
    from .errors import Refused

    repo, _root = folders.root(project)
    unmet = pointers.unmet(record, f"moxi rounds place {repo} --cloud-open "
                                   "--record PTR", names="why the cloud is opened again")
    if unmet is not None:
        raise Refused([unmet])
    found = shut_of(repo, env)
    file = shut_file(repo, env)
    if file.exists():
        file.unlink()
    return found


# -- moving a placing ------------------------------------------------------------------

#: The command the launcher is given for the build step of a stage placed in the cloud,
#: with the round's name and the stage filled in.
SEND_COMMAND = ("moxi", "rounds", "build", "{name}", "{stage}", "--cloud", "--wait")
#: The words of a placing made by `place ROUND B<n> --here`.
MARKED_HERE = "it was marked to build here"


def send_command(name: str, stage: str) -> list[str]:
    """The words of `SEND_COMMAND` for the build of `stage` of the round `name`, as a
    queued finish's `command` gives its words."""
    return [one.format(name=name, stage=stage) for one in SEND_COMMAND]


def placed_words(standing: Mapping | None) -> str | None:
    """A placing in words, `cloud: <why>` or `here: <why>`; None for none."""
    if standing is None:
        return None
    return f"{standing.get('place')}: {standing.get('why')}"


def let_go(state, stage_id: str, *, env=None) -> str | None:
    """Drop the untimed row of the cloud placing that stands for `stage_id` in `state`,
    as read before its mark was taken off or its build dropped, and return its branch;
    None where none stood. A row given an end stays. Never raises but for the test
    fence: a row that stays is swept."""
    from . import stages

    try:
        standing = placed_of(state, stage_id)
        if standing is None or standing.get("place") != CLOUD or not standing.get("branch"):
            return None
        stage = stages.find(state, stage_id)
        if stage is None or stage.repo is None:
            return None
        count(stage.repo, env).remove(str(standing["branch"]), untimed_only=True)
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 -- a row that stays is swept by a later add
        return None
    return str(standing["branch"])


def claimed(state, build) -> str | None:
    """Who holds a claim on `build`, as the driver reads one (`driving.holds`), None for
    none."""
    from . import driving

    for one in state.history:
        if (one.get("type") == "build.claimed" and one.get("stage") == build.stage
                and one.get("n", 0) > build.n and driving.holds(state, one)):
            return str(one.get("actor") or "a person")
    return None


def move(target: str, stage_id: str, *, here: bool, record: str, by: str, settings=None,
         now: float | None = None) -> dict:
    """Record a new placing of the build of `stage_id` of the round `target` and return
    its fields: with `here`, here, marked to build here (fit line 5); else in the cloud by
    the placing's own steps, that mark taken off, here where it does not fit, the week
    stops it or no place is free. A cloud placing it replaces gives its row back first.
    `record` is the pointer to why.

    Refused while the build step is marked for the queue or a claim holds the build,
    naming the way on. Raises as `of_stage` does for a round or stage that can't be one."""
    from . import builds, ending, folders, log, needs, pointers, questions, stages, write
    from . import settings as own
    from . import step_workers as workers
    from .errors import BadArgument, NoLog, NoRound, Unmet

    if not isinstance(target, str) or "/" not in target:
        raise BadArgument(f"{target!r} is not a round",
                          "name the round as <project>/<slug>: place ROUND B<n>")
    if not questions.STAGE.fullmatch(stage_id or ""):
        raise BadArgument(f"{stage_id!r} is not a stage's id",
                          "name the stage as B<n>: place ROUND B<n>")
    flag = "--here" if here else "--cloud"
    project, slug = folders.split(target)
    settings = own.load() if settings is None else settings
    home = needs.home(project, settings)
    name = f"{home.project}/{slug}"
    round_dir = home.round_dir(slug)
    read = None
    if not here:
        try:
            state = needs.round_state(log.round_log(round_dir))
        except NoLog:
            raise NoRound(name) from None
        stage = stages.find(state, stage_id)
        if stage is not None and stage.repo is not None:
            table = own.cloud_build(settings, stage.repo)
            found = None
            try:
                found = where_now(table, stage, pull=True, now=now)
            except UnfencedTest:
                raise
            except Exception as exc:  # noqa: BLE001 -- placed here, for that reason
                read = Ahead(table=table, brief=None, answer=None,
                             failed=f"where it goes could not be read "
                                    f"({type(exc).__name__}: {exc})")
            if read is None:
                read = Ahead(table=table, brief=None, answer=found)
    let = {}

    def movable(view):
        stage = stages.find(view.state, stage_id)
        if stage is None:
            return Unmet(f"{name} declares no stage {stage_id}", f"moxi rounds show {name}")
        if stage.repo is None:
            return Unmet(f"{stage_id} of {name} is the round {stage.round}, which builds "
                         "nothing of its own to place", f"moxi rounds place {stage.round} B<n>")
        build = builds.current(view.state, stage_id)
        if build is None or build.ended is not None:
            return Unmet(f"{stage_id} of {name} has no open build to place",
                         f"moxi rounds next {name}")
        if workers.build_worker(view.state, build).queued:
            return Unmet(f"{stage_id}'s build step is marked for the queue, and a build "
                         "is placed only before its mark",
                         f"take the mark off first: moxi rounds mark {name} {stage_id} "
                         f"--step build --worker NAME, then place {name} {stage_id} "
                         f"{flag} --record PTR")
        who = claimed(view.state, build)
        if who is not None:
            return Unmet(f"{who} claimed {stage_id}'s build, and a claimed build is not "
                         "moved", f"moxi rounds show {name}")
        return None

    def placing(view, _result):
        stage = stages.find(view.state, stage_id)
        let["state"] = view.state
        if here:
            table = own.cloud_build(settings, stage.repo)
            fields = {"stage": stage_id, "place": HERE, "why": MARKED_HERE, "line": 5,
                      "brief": None, "week": None, "branch": None,
                      "at_once": int(table.get("at_once") or 0), "here_marked": True}
        else:
            standing = placed_of(view.state, stage_id)
            if standing is not None and standing.get("place") == CLOUD:
                let["kept"] = standing.get("branch")
            fields = place(view.state, stage, name=name, read=read or Ahead(
                table=own.cloud_build(settings, stage.repo), brief=None, answer=None,
                failed="where it goes could not be read before it was placed"),
                settings=settings, here_marked=False)
        return write.Entry(PLACED, {**fields, "record": record})

    try:
        written = write.record(
            write.Where(home.project, home.rounds_dir, slug), by=by,
            gates=[ending.takes_new_work(name, "a placing"),
                   lambda _view: pointers.unmet(record, f"moxi rounds place {name} "
                                                        f"{stage_id} {flag} --record PTR",
                                                names="why the build is placed so"),
                   movable],
            event=placing)
    except NoLog:
        raise NoRound(name) from None
    one = written.events[-1]
    if "state" in let and (here or let.get("kept") != one.get("branch")):
        let_go(let["state"], stage_id)
    return {**{key: one.get(key) for key in events_fields()}, "round": name}


def events_fields() -> tuple[str, ...]:
    """The fields of a `PLACED` record."""
    from . import events

    return events.TYPES[PLACED].fields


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
    "open_cloud",
    "place",
    "placed_of",
    "read_brief",
    "shut",
    "shut_file",
    "shut_of",
    "slices_in",
    "unknown_line",
    "week_of",
    "where_now",
    # keep-sorted end
]
