"""Listings of many rounds: the rounds there are, and what waits on the operator.

Both are computed when they are asked for and record nothing. Each brings the index up
to the logs first, when it can, and then reads from it; where it can't, the logs
themselves answer. A caller that must write nothing at all says `refresh=False`: the
index is then left as it is, and the answer is the same.

**The rounds** (`rounds`): the open rounds of every project, or of one, each with its
flow, its lead (as data only: its own, else its project's, `leads.of`), the step it is
at and its counts; or, when the ended ones are asked for, the
rounds that are open no longer, each with how it ended and when, and for a dropped
one by whom and on what pointer; or, when the ideas are asked for, the rounds that are
ideas, each with whose it is and its newest note (`index.IDEA`). An idea is in neither
the open nor the ended listing: it is not under way and it has not ended. An open
round also has the stages that have read
ready with nobody on them for its project's `ready_notice_days`, from the record of
the notice pass's last pass, less any its index summary knows to be parked or to
have a build open or finished; each open build that is not plain, with its level in
`levels.words` (one at the level that never runs is in the data and left out of the
line, which says it parked); each parked stage, and among them each one a mark parks
whose open build stands at a level that runs, with the mark that parks its build too;
each build still parked by a released project, with the command to finish its release;
and each kind a standing ruling of the round opens. They are read from the index
(`index.HOLD`, `index.BUILD`, `index.LEVEL`), so no log is read for them. A round whose
log can't be read is listed as unreadable, in either listing,
since nothing says which it belongs in.

**What waits on the operator** (`waiting`): across every project, or in one, each open
question with its options, whether it has a current prepared answer, the rulings made
since it was asked (`since`) and a reply of the operator's not yet paired with it; each
open question marked answered, an agent's to word; each parked question with what it
waits for; each open waiting item of an open round (one the lead marked misfiled listed
apart); each major decision of one not yet ruled (the operator's to rule only where it
is put to the operator, `decisions.not_put`) and each minor one that is the operator's;
each open build of its rounds that is idle, gone, empty or unclear, that shares
commits with another, or that git could not read; and each switch of an open round that
is the operator's (`switch_asks`); and due put-off work that needs an answer. The
question rows are the ones a project's questions
export holds, from the same function, so the two never differ. A waiting item is no
question, and is in no export.

Its lines list the operator's own items first, under "Waiting on you": open questions
not marked answered, decisions put to the operator, jobs (waiting items `B<n>.W<k>`
not marked misfiled), switches and put-off work. Everything else is agents' work, under "Owed by
agents, not you".
**The summary** (`summary`) counts only the operator's items, by kind and by project,
in one line.

**The numbers** (`numbers`): the numbers of every closed round, or of one project's,
summed key by key, read from what each round's closing event holds as the index keeps
it. A dropped round's numbers stay in its drop and its `retro.md`, and are not summed.
A closed round whose closing holds no numbers is named and not summed, and so is a
round whose log can't be read.

**One reading for several listings.** A caller that lists both, or that read the open
builds or a round's git state already, passes what it read (`projects`, the open builds,
each round's `seen`), and it is not read again.

**A later kind of record** joins a listing in one place. A count of the rounds listing
is a row of `COUNTS`. A kind of row that waits on the operator is a row of `WAITING`:
what one project gives, how the rows read as data, and how they read as lines; where
its lines are listed is a part of `SECTIONS`, and a kind of the operator's own that is
counted is a row of `COUNTED`.
"""

from __future__ import annotations

import dataclasses
import json
import sqlite3
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from moxi import store, times
from moxi.terminal import pasted_line

from . import (builds, checking, decisions, export, flows, folders, index, later, leads, levels,
               log, notices, open_builds, parked, questions, small_fixes, standing, steps,
               switches, waits)
from . import numbers as counted
from . import settings as own
from . import state as states
from .errors import BadArgument, Refused, RoundsError, Unmet, Unreadable


@dataclass(frozen=True)
class Project:
    """What one project gives a listing, read once: its rounds folder, its own log and
    its rounds as the index answers for them and its question rows. The rows are None
    when the project's own log can't be read, and `unreadable` then holds its error."""

    home: folders.Home
    rounds: tuple[index.Summary, ...] = ()
    rows: export.Rows | None = None
    unreadable: Unreadable | None = None
    settings: object = None
    builds: tuple = ()
    put_off: tuple[PutOff, ...] = ()


# -- the rounds --------------------------------------------------------------------------

def _open(summary: index.Summary, project: Project) -> int:
    return sum(entry.state == questions.OPEN
               for entry in export.of_log(summary, settings=project.settings))


def _parked(summary: index.Summary, project: Project) -> int:
    return sum(entry.state == questions.PARKED
               for entry in export.of_log(summary, settings=project.settings))


#: What is counted for each round of the rounds listing: the key of the count as
#: data, what it is called in a line, and the function that counts it from the round's
#: summary and its project. A count that can't be known is None.
COUNTS: tuple[tuple[str, str, Callable[[index.Summary, Project], int | None]], ...] = (
    ("open", "open questions", _open),
    ("parked", "parked questions", _parked))


def _step(summary: index.Summary, project: Project,
          opened: Callable[[], open_builds.OpenBuilds], *,
          seen: Mapping | None = None,
          on_closed: Callable[[str], bool] | None = None,
          read_git: bool = True) -> dict | None:
    """The step the round is at, as `{"step", "stage", "state"}`, or None for a round
    at no step. The index keeps it as the round's own log gives it. The log is read
    again where that is not the answer: where the step is one whose state git says,
    which is read then with the open builds `opened` gives, or with `seen` where the
    caller read them already; and where a question of the round is parked until
    another round closes and that round has, since the question reads as open from
    then on and may hold the round at an earlier step. `on_closed` answers whether a
    round is closed, `questions.is_closed` when left out.

    With `read_git` false no open build is read: the step is read again with the
    settings alone (`checking.seen_of` with `read_git` false), and a step git decides
    is given as `{"step": None, "stage", "state": None, "read": False}`, its stage the
    one whose build is open."""
    kept = next((item.body for item in summary.of(index.STEP)), None)
    if kept is None:
        return None

    if on_closed is None:
        def on_closed(name: str) -> bool:
            return questions.is_closed(name, project.settings)

    if kept.get("git") or any(on_closed(name) for name in kept.get("until", ())):
        try:
            folded = states.fold(log.read_round(log.round_log(summary.log_dir)))
        except RoundsError:
            return None
        if seen is None and not read_git:
            seen = checking.seen_of(folded, summary.name, settings=project.settings,
                                    read_git=False)
        elif seen is None:
            read = {one.build.stage: one for one in opened().builds
                    if one.round == summary.name}
            seen = checking.seen_of(folded, summary.name, settings=project.settings,
                                    read=read)
        at = steps.current(folded, name=summary.name, on_closed=on_closed, seen=seen)
        if at is not None and at.unread and not read_git:
            return {"step": None, "stage": at.stage, "state": None, "read": False}
        kept = {} if at is None else {"step": at.step, "stage": at.stage,
                                      "state": at.state}
    if kept.get("step") is None:
        return None
    return {key: kept[key] for key in ("step", "stage", "state")}


@dataclass(frozen=True)
class Round:
    """One round of the rounds listing. One that can't be read has its error in
    `unreadable` and no status, flow or counts."""

    name: str
    project: str
    round_dir: str
    status: str | None = None
    flow: str | None = None
    #: The step it is at, as `{"step", "stage", "state"}`: the first of its flow that
    #: is neither done nor skipped. None for a round at no step, and one that ended.
    #: Listed with git not read, a step git decides is `{"step": None, "stage",
    #: "state": None, "read": False}`; listed with no step asked for, None.
    step: Mapping | None = None
    counts: tuple[tuple[str, int | None], ...] = ()
    #: What the verification of its design stands at, for a round whose design was
    #: frozen; None for one with no version.
    standing: str | None = None
    unreadable: Unreadable | None = None
    #: How a round that is open no longer ended, as the index keeps it: the status it
    #: has since (`how`), whose act it was (`by`), the pointer it carried (`record`)
    #: and when (`at`). None for an open round.
    ended: Mapping | None = None
    #: Its lead, as `leads.of` gives it: `{"name", "from"}`, or None with neither its
    #: own nor its project's.
    lead: Mapping | None = None
    #: Each stall that was told and has not ended.
    stalls: tuple[Mapping, ...] = ()
    #: Stages whose only open jobs have been held long enough to mark, each
    #: `{"name", "scope", "since"}`.
    held_jobs: tuple[Mapping, ...] = ()
    #: Stages that have read ready with nobody on them for the set days, each
    #: `{"name", "scope", "since"}`.
    ready_stages: tuple[Mapping, ...] = ()
    #: Each parked stage of it whose build has not finished, as `parked.listed` gives
    #: them.
    on_hold: tuple[Mapping, ...] = ()
    #: Each of those a mark parks whose open build stands at a level that runs, so the
    #: lander and the launcher still take it, as `{"stage", "command"}`: the mark that
    #: parks the build too.
    parked_running: tuple[Mapping, ...] = ()
    #: Whether its project is parked, also while the round has no stage for that to
    #: cover; not in its data.
    is_project_parked: bool = False
    #: What its opening said is broken now, `{"broken", "proof"}`, for a round opened
    #: past the small fixes' list; None for any other.
    broken: Mapping | None = None
    #: The pointer to where the person asked to have it now, for a round opened past
    #: the small fixes' list with `--asked`; None for any other.
    asked: str | None = None
    #: Each open build of it that is not plain (`levels.is_plain`), in the plan's
    #: order, as `{"stage", "level", "kind", "rank", "old_urgent"}`, with `runs` as its
    #: level's `as_set` says.
    levels: tuple[Mapping, ...] = ()
    #: Each kind a standing ruling of the round opens.
    kinds_ruled: tuple[str, ...] = ()
    #: Builds still parked by the project after its mark was released, each as
    #: `{"stage", "command"}` with the command that finishes the release.
    parked_release_pending: tuple[Mapping, ...] = ()
    #: For an idea, its entry as the index keeps it (`ideas.item`): whose it is, its
    #: newest note's words, how far it got and what's next; None for any other round.
    idea: Mapping | None = None
    #: Its line, for an idea; None for any other round.
    description: str | None = None
    #: Names of other ideas in the same project that the double look calls the same.
    doubles: tuple[str, ...] = ()
    go_standing: tuple[str, ...] = ()

    def data(self) -> dict:
        if self.unreadable is not None:
            return {"name": self.name, "project": self.project, "folder": self.round_dir,
                    "unreadable": _error(self.unreadable)}
        if self.idea is not None:
            return {"name": self.name, "project": self.project,
                    "folder": self.round_dir, "status": self.status,
                    "lead": None if self.lead is None else dict(self.lead),
                    "description": self.description, "idea": dict(self.idea),
                    "doubles": list(self.doubles)}
        return {"name": self.name, "project": self.project, "folder": self.round_dir,
                "status": self.status, "flow": self.flow,
                "lead": None if self.lead is None else dict(self.lead),
                "step": None if self.step is None else dict(self.step),
                "counts": dict(self.counts),
                "standing": self.standing,
                **({"go_standing": list(self.go_standing)} if self.go_standing else {}),
                "stalls": [dict(one) for one in self.stalls],
                "held_jobs": [dict(one) for one in self.held_jobs],
                "ready_stages": [dict(one) for one in self.ready_stages],
                "on_hold": [dict(one) for one in self.on_hold],
                **({"parked_release_pending": [dict(one) for one in self.parked_release_pending]}
                   if self.parked_release_pending else {}),
                "parked_running": [dict(one) for one in self.parked_running],
                "broken": None if self.broken is None else dict(self.broken),
                "asked": self.asked,
                "levels": [{key: one[key] for key in
                            ("stage", "level", "kind", "rank", "old_urgent")}
                           for one in self.levels],
                "kinds_ruled": list(self.kinds_ruled),
                "ended": None if self.ended is None else dict(self.ended)}


@dataclass(frozen=True)
class Rounds:
    """The rounds listing: `project` is the one it was kept to, or None; `ended` says
    it lists the rounds that are open no longer, and `ideas` the ideas. `unreadable` holds a line for each
    project whose own log can't be read, and `unplaced` one for each project whose
    rounds folder can't be worked out, whose rounds are therefore not listed."""

    computed: str
    project: str | None
    ended: bool
    rounds: tuple[Round, ...]
    unreadable: tuple[str, ...] = ()
    unplaced: tuple[str, ...] = ()
    ideas: bool = False

    def data(self) -> dict:
        return {"computed": self.computed, "project": self.project,
                "ended": self.ended, **({"ideas": True} if self.ideas else {}),
                "rounds": [one.data() for one in self.rounds],
                "unreadable": list(self.unreadable), "no_folder": list(self.unplaced)}


def rounds(project: str | None = None, *, ended: bool = False, settings=None,
           now: str | None = None, refresh: bool = True, given: Projects | None = None,
           read: open_builds.OpenBuilds | None = None,
           seen: Mapping[str, Mapping] | None = None,
           on_closed: Callable[[str], bool] | None = None,
           read_git: bool = True, read_step: bool = True,
           ideas: bool = False) -> Rounds:
    """The open rounds of every project, or of `project`, each with its flow and its
    counts; with `ended`, the rounds that are open no longer. `settings` is what
    `settings.load()` gives, read now when left out, and `now` the second the listing
    is computed in. With `refresh` false the index is left as it is, and a round it
    is behind on is read from its log.

    A caller that read some of it already passes it in, and it is not read again:
    `given`, the projects as `projects` read them (`project`, `settings` and `refresh`
    are then not used); `read`, the open builds as `open_builds.read` read them; `seen`,
    by round name, what `checking.seen_of` read of a round's open builds; `on_closed`,
    whether a round, by name, is closed (`questions.is_closed` when left out).

    With `read_git` false git is not read and no process starts: a round whose step git
    decides has its step as `{"step": None, "stage", "state": None, "read": False}`,
    `stage` the one whose build is open; a step the settings decide is read with them.
    With `read_step` false no round's step is worked out, and no log is read for one:
    every round's `step` is None and its go standing is omitted.

    With `ideas`, the ideas, each with its entry and no step or counts; an idea is in
    neither of the other two listings. Not with `ended`.

    Raises `BadArgument` for `ideas` with `ended`, `Refused` when `project` names a
    round, and `UnknownProject` or `NoFolder`
    for a project with no rounds folder."""
    if ideas and ended:
        raise BadArgument("an idea has not ended, so the ideas are no listing of the "
                          "rounds that have", "list the ideas, or the --closed rounds")
    now = log.stamp() if now is None else now
    if given is None:
        given = projects(project, settings=settings, now=now, refresh=refresh)
    found, unplaced = list(given.found), given.unplaced
    looked: list[open_builds.OpenBuilds] = [] if read is None else [read]
    seen = {} if seen is None else seen

    def opened() -> open_builds.OpenBuilds:
        # Read once, the first time a round's step is one git says.
        if not looked:
            looked.append(open_builds.read(
                settings=found[0].settings if found else settings, now=now))
        return looked[0]

    record: list[notices.Book] = []

    def stall_record() -> notices.Book:
        # Fold the stall record once for the whole list, the first time it is asked.
        if not record:
            record.append(notices.book())
        return record[0]

    listed = []
    for one in found:
        stalls_on = one.settings is None or bool(one.settings["notices.tell_stalls"])
        own_log = index.read(one.home.project, one.home.rounds_dir)
        double_map = _idea_doubles(one) if ideas else {}
        for summary in one.rounds:
            if summary.unreadable is not None:
                listed.append(Round(summary.name, summary.project, str(summary.log_dir),
                                    unreadable=summary.unreadable))
            elif summary.status == states.IDEA or ideas:
                if summary.status == states.IDEA and ideas:
                    listed.append(_idea(summary, one, now=now,
                                        doubles=double_map.get(summary.name, ())))
            elif states.ended(summary.status) == ended:
                on_hold = () if ended else parked.listed(summary, own_log)
                level_rows = () if ended else _levels(summary)
                listed.append(Round(
                    summary.name, summary.project, str(summary.log_dir),
                    status=summary.status, flow=summary.flow, ended=summary.ended,
                    lead=leads.chosen(summary.lead, one.home.lead),
                    stalls=tuple(notices.stalled_rows(
                        summary.name, settings=one.settings,
                        folded=stall_record() if stalls_on else None)),
                    held_jobs=tuple(notices.held_job_rows(
                        summary.name, now=now, settings=one.settings,
                        folded=stall_record() if stalls_on else None)),
                    ready_stages=() if ended else _not_started(
                        summary, own_log, notices.ready_stage_rows(
                            summary.name, now=now, settings=one.settings,
                            folded=stall_record() if stalls_on else None)),
                    on_hold=on_hold,
                    parked_release_pending=_parked_release_pending(summary, own_log, level_rows),
                    parked_running=_parked_running(summary, on_hold, level_rows),
                    is_project_parked=not ended and parked.is_project_parked(own_log),
                    levels=level_rows,
                    kinds_ruled=() if ended else _kinds_ruled(summary),
                    broken=next((dict(item.body) for item in summary.of(index.BROKEN)
                                 if item.id != small_fixes.OPENED_ASKED), None),
                    asked=next((item.body.get(small_fixes.OPENED_ASKED)
                                for item in summary.of(index.BROKEN)
                                if item.id == small_fixes.OPENED_ASKED), None),
                    step=_step(summary, one, opened, seen=seen.get(summary.name),
                               on_closed=on_closed, read_git=read_git)
                    if read_step else None,
                    go_standing=_go_standing(summary, one.settings, now)
                    if read_step and not ended else (),
                    standing=next((item.body.get("standing")
                                   for item in summary.of(index.VERSION)), None),
                    counts=tuple((key, count(summary, one))
                                 for key, _called, count in COUNTS)))
    return Rounds(computed=now, project=given.project,
                  ended=ended, ideas=ideas, rounds=tuple(listed),
                  unreadable=tuple(one.unreadable.reason for one in found
                                   if one.unreadable is not None),
                  unplaced=unplaced)


def _idea_doubles(project: Project) -> dict[str, tuple[str, ...]]:
    """Pairs of ideas in `project` that `finding.idea_doubles` calls the same."""
    from . import finding

    entries = []
    for summary in project.rounds:
        if summary.unreadable is None and summary.status == states.IDEA:
            entry = next((item.body for item in summary.of(index.IDEA)), {})
            desc = entry.get("description") or summary.description or ""
            entries.append((summary.name, f"{summary.slug or ''} {desc}"))
    if len(entries) < 2:
        return {}
    return finding.idea_doubles(project.home.project, entries, settings=project.settings,
                                refresh=False)


def _go_standing(summary: index.Summary, settings, now: str) -> tuple[str, ...]:
    state = _go_state(summary)
    if state is None:
        return ()
    return tuple(standing.of(state, summary.name, summary.log_dir, settings=settings, now=now))


def _go_state(summary: index.Summary):
    if summary.status != states.OPEN or not any(
            item.body.get("go") and item.body.get("step") == steps.DESIGN
            for item in summary.of(index.STEP)):
        return None
    try:
        state = states.fold(log.read_round(log.round_log(summary.log_dir)))
    except RoundsError:
        return None
    return state if standing.follows(state) else None


def _idea(summary: index.Summary, project: Project, *, now: str | None = None,
          doubles: tuple[str, ...] = ()) -> Round:
    """The row of an idea, from its entry in the index. A put-off date that has passed
    at `now` is cleared so the idea reads as active again by itself."""
    entry = next((dict(item.body) for item in summary.of(index.IDEA)), {})
    until = entry.get("later_until")
    if isinstance(until, str):
        now_s = times.read_local(now) if now is not None else None
        if now_s is not None and now_s >= times.read_local(until):
            entry.pop("later_until", None)
            entry.pop("later_said", None)
    description = entry.get("description")
    return Round(summary.name, summary.project, str(summary.log_dir),
                 status=summary.status, lead=leads.chosen(summary.lead,
                                                          project.home.lead),
                 idea=entry, description=description, doubles=doubles)


def idea_line(one: Round) -> str:
    """An idea's line in the listing: its name, whose it is and its line, then any
    put-off date or `--for` round, the person's newest words, how far it got and what's
    next, and any double found."""
    entry = one.idea or {}
    until = entry.get("later_until")
    label = (f"later until {times.moment(until)}"
             if isinstance(until, str) else f"idea, {entry.get('whose') or 'person'}'s")
    parts = [f"{one.name}   {label}"]
    if entry.get("for_round"):
        parts.append(f"for: {entry['for_round']}")
    if one.description:
        parts.append(one.description)
    said = entry.get("said")
    if said:
        parts.append(f"said{' (typed)' if entry.get('typed') else ''}: \"{said}\"")
    if entry.get("so_far"):
        parts.append(f"so far: {entry['so_far']}")
    if entry.get("next"):
        parts.append(f"next: {entry['next']}")
    if one.doubles:
        parts.append(f"looks like: {', '.join(one.doubles)}")
    return "   ".join(parts)


def _levels(summary: index.Summary) -> tuple[dict, ...]:
    """The round's open builds that are not plain, from its index summary, in the plan's
    order, each as `{"stage", "level", "kind", "rank", "old_urgent", "runs"}` with
    `parked_by` when the project's park owns the line."""
    found = {item.id: item.body for item in summary.of(index.LEVEL)
             if not item.id.startswith(levels.KIND_RULED)}
    order = [*(item.id for item in summary.of(index.STAGE) if item.id in found),
             *found]
    return tuple({"stage": stage, **found[stage]} for stage in dict.fromkeys(order))


def _kinds_ruled(summary: index.Summary) -> tuple[str, ...]:
    """Each kind a standing ruling of the round opens, from its index summary."""
    return tuple(item.id[len(levels.KIND_RULED):] for item in summary.of(index.LEVEL)
                 if item.id.startswith(levels.KIND_RULED))


def levels_said(one: Round) -> str:
    """The levels and the kinds ruled of a round's line: `   levels: B2 critical (kind
    red-main), B3 urgent (marked before levels)` with each open build that is not plain,
    less those at the level that never runs, then `   kind ruled: ruled`; nothing with
    neither."""
    named = [f"{row['stage']} " + levels.words(row["level"], row["kind"], row["rank"],
                                               old_urgent=row["old_urgent"])
             for row in one.levels if row.get("runs") != parked.NEVER]
    said = "" if not named else f"   levels: {', '.join(named)}"
    if one.kinds_ruled:
        said += f"   kind ruled: {', '.join(one.kinds_ruled)}"
    return said


def led_by(listed: Rounds, lead: str) -> Rounds:
    """`listed` kept to the rounds `lead` leads (`Round.lead`), names compared with any
    `@scope` left off. A round that can't be read names no lead and is left out."""
    key = lead.split("@", 1)[0]
    return dataclasses.replace(listed, rounds=tuple(
        one for one in listed.rounds
        if isinstance((one.lead or {}).get("name"), str)
        and one.lead["name"].split("@", 1)[0] == key))


def _project_mark_command(project: str, flag: str, mark: Mapping, *, reason: str) -> str:
    """A command to repeat the project's mark with its pointer and reason. Use
    `reason` when the index has neither."""
    words = ["moxi", "rounds", "mark", project, flag]
    if record := mark.get("record"):
        words.extend(["--record", record])
    if marked_reason := mark.get("reason"):
        if marked_reason.startswith("-"):
            words.append(f"--reason={marked_reason}")
        else:
            words.extend(["--reason", marked_reason])
    elif not record:
        words.extend(["--reason", reason])
    return pasted_line(words)


def _parked_release_pending(summary: index.Summary, project: index.Summary,
                            level_rows: Sequence[Mapping]) -> tuple[dict, ...]:
    """The builds the project still owns after its park no longer stands."""
    owned = [row["stage"] for row in level_rows if row.get("parked_by") == parked.PROJECT]
    if not owned or project.unreadable is not None:
        return ()
    mark = next((item.body for item in project.of(index.HOLD) if not item.id), {})
    if mark.get("state") == states.HELD:
        return ()
    command = _project_mark_command(summary.project, "--release", mark,
                                    reason="finish the project release")
    return tuple({"stage": stage, "command": command} for stage in owned)


def _parked_running(summary: index.Summary, on_hold: Sequence[Mapping],
                    level_rows: Sequence[Mapping]) -> tuple[dict, ...]:
    """Each stage of the round whose index summary is `summary` that a mark parks, its
    own or its project's, while its open build stands at a level that runs. Each row
    has `stage` and the `command` that parks its build. From the index alone, in the
    plan's order."""
    if not on_hold:
        return ()
    building = {item.id for item in summary.of(index.BUILD)}
    runs = {row["stage"]: row.get("runs") for row in level_rows}
    found = []
    for one in on_hold:
        stage = one["stage"]
        if one["whose"] == parked.LEVEL or stage not in building or runs.get(stage) == parked.NEVER:
            continue
        command = (_project_mark_command(summary.project, "--park", one,
                                         reason="finish the project park")
                   if one["whose"] == parked.PROJECT
                   else f"moxi rounds mark {summary.name} {stage} --park --reason TEXT")
        found.append({"stage": stage, "command": command})
    return tuple(found)


def _not_started(summary, project, rows: list[dict]) -> tuple[dict, ...]:
    """`rows`, the ready rows of the round whose index summary is `summary`, less each
    stage the summary does not hold in its plan, or knows to be parked (`project` the
    summary of its project's log) or to have a build open or finished, so that one
    commissioned since the last pass is not shown."""
    if not rows:
        return ()
    planned = {item.id: item.body for item in summary.of(index.STAGE)}
    building = {item.id for item in summary.of(index.BUILD)}
    held = {one["stage"] for one in parked.listed(summary, project)}
    return tuple(row for row in rows if row["scope"] in planned
                 and not planned[row["scope"]].get("finished")
                 and row["scope"] not in building and row["scope"] not in held)


def _ready_said(row: Mapping, now: str) -> str:
    """One ready stage as a round's line of the list says it; `now` is when the list
    was computed, an event stamp."""
    days = int(notices.elapsed(row["since"], notices._instant(now) or 0) // 86400)
    waited = f"{days} {'day' if days == 1 else 'days'}"
    return f"{row['scope']} ready since {times.moment(row['since'])} ({waited}), not started"


def rounds_as_text(listing: Rounds) -> str:
    """The rounds listing as lines, ending in a line break."""
    called = {key: name for key, name, _count in COUNTS}
    lines = []
    for one in listing.rounds:
        if one.unreadable is not None:
            lines.append(f"{one.name}   unreadable: {one.unreadable.reason}")
            continue
        if one.idea is not None:
            lines.append(idea_line(one))
            continue
        counts = "   ".join(f"{called[key]}: {'not known' if count is None else count}"
                            for key, count in one.counts)
        how = one.status
        if one.ended is not None and one.status == states.CLOSED:
            # Closing is nobody's act and carries no pointer.
            how = f"{one.status} at {times.moment(one.ended.get('at'))}"
        elif one.ended is not None:
            how = (f"{one.status} by {one.ended.get('by')} at {times.moment(one.ended.get('at'))}, "
                   f"record {one.ended.get('record')}")
        design = "" if one.standing is None else f"   design: {one.standing}"
        design += "".join(f"   {line}" for line in one.go_standing)
        step = "" if one.ended is not None else f"   step {steps.said(one.step)}"
        stalled = "" if not one.stalls else f"   stalled: {len(one.stalls)}"
        held = ""
        if one.held_jobs:
            held = "   " + ", ".join(
                f"{row['scope']} job held since {times.moment(row['since'])}"
                for row in one.held_jobs)
        if one.ready_stages:
            held += "   " + ", ".join(_ready_said(row, listing.computed)
                                      for row in one.ready_stages)
        held += levels_said(one)
        waits = ("" if not one.on_hold
                 else f"   {parked.WORDS}: {parked.listed_said(one.on_hold)}")
        if one.parked_running:
            waits += f"   {parked.WORDS}, but its build still runs: " + ", ".join(
                f"{row['stage']} ({row['command']})" for row in one.parked_running)
        if one.parked_release_pending:
            waits += "   project release pending: " + ", ".join(
                f"{row['stage']} ({row['command']})" for row in one.parked_release_pending)
        broken = small_fixes.broken_line(one.broken)
        waits += "" if broken is None else f"   {broken}"
        asked = small_fixes.asked_line(one.asked)
        waits += "" if asked is None else f"   {asked}"
        lines.append(f"{one.name}   {how}   flow {one.flow}{step}{design}{stalled}{held}"
                     f"{waits}   {counts}")
    if not listing.rounds:
        where = "" if listing.project is None else f" of {listing.project}"
        if listing.ideas:
            lines.append(f"no idea{where} is written down")
        else:
            kind = "has ended" if listing.ended else "is open"
            lines.append(f"no round{where} {kind}")
    lines += _trouble(listing.unreadable, listing.unplaced)
    return "\n".join(lines) + "\n"


# -- what waits on the operator ----------------------------------------------------------

@dataclass(frozen=True)
class Kind:
    """One kind of row that waits on the operator: the `key` its rows have as data,
    what one project gives (`rows`), the rows as data (`data`), and the rows as lines,
    given the second the listing is computed in (`lines`)."""

    key: str
    rows: Callable[[Project], Sequence]
    data: Callable[[Sequence], list]
    lines: Callable[[Sequence, str], list[str]]


def _questions_in(state: str) -> Callable[[Project], Sequence]:
    return lambda project: [entry for entry in project.rows.entries
                            if entry.state == state and not entry.decision
                            and not entry.is_answered]


def _answered(project: Project) -> Sequence:
    return [entry for entry in project.rows.entries
            if entry.state == questions.OPEN and entry.is_answered]


def _decisions(project: Project) -> Sequence:
    return [entry for entry in project.rows.entries if entry.decision]


def _decision_lines(entries: Sequence, now: str) -> list[str]:
    lines = []
    for entry in entries:
        weight = entry.weight + (", forecloses" if entry.forecloses else "")
        lines += [f"  {entry.holder} {entry.id}: {entry.text}",
                  f"    from: {entry.origin}   {weight}   by: {entry.by}   at: "
                  f"{times.moment(entry.at)}   age: {age(entry.at, now)}",
                  "    " + decisions.open_line(entry.holder, entry.id,
                                                 weight=entry.weight, why=entry.not_put,
                                                 ended=False)]
    return lines


def _entries_data(entries: Sequence) -> list:
    return [entry.data() for entry in entries]


def _question_lines(entries: Sequence, now: str) -> list[str]:
    lines = []
    for entry in entries:
        said = [f"from: {entry.origin}", f"blocks: {questions.said(entry.blocks)}",
                f"state: {entry.state}",
                f"by: {questions.asker(entry.by, entry.builder)}", f"at: {times.moment(entry.at)}"]
        if entry.state == questions.PARKED:
            said.append(f"until: {entry.until or 'nothing named'}")  # noqa: MX7 -- a named condition, not a time
        else:
            keys = ", ".join(option.key for option in entry.options)
            said += [f"age: {age(entry.at, now)}", f"options: {keys or 'none'}",
                     f"prepared: {_prepared(entry.prepared)}"]
        if entry.moved_from is not None:
            was = ("" if entry.held is None
                   else f", where it held up {questions.said(entry.held)}")
            said.append(f"moved from: {entry.moved_from}{was}")
        lines += [f"  {entry.holder} {entry.id}: {entry.text}",
                  f"    {'   '.join(said)}",
                  *(f"    {line}" for line in export.mark_lines(entry))]
    return lines


def _prepared(data) -> str:
    """Whether an open question has a current prepared answer, in a word or three."""
    if not data:
        return "none"
    return "current" if data.get("current") else questions.OTHER_OPTIONS


@dataclass(frozen=True)
class WaitRow:
    """An open waiting item of an open round, as the index keeps it: the `round` that
    holds it, its key and the item's body."""

    round: str
    id: str
    body: Mapping

    def data(self) -> dict:
        return {"round": self.round, "id": self.id, **dict(self.body)}


def _wait_rows(project: Project) -> list[WaitRow]:
    return [WaitRow(summary.name, item.id, item.body) for summary in project.rounds
            if summary.unreadable is None and summary.status == states.OPEN
            for item in summary.of(index.WAIT)]


def _waits(project: Project) -> Sequence:
    return [row for row in _wait_rows(project) if not waits.is_misfiled(row.body)]


def _misfiled(project: Project) -> Sequence:
    return [row for row in _wait_rows(project) if waits.is_misfiled(row.body)]


def _wait_lines(rows: Sequence, now: str) -> list[str]:
    lines = []
    for row in rows:
        body = row.body
        lines += [f"  {row.round} {row.id}: {body.get('text')}",
                  f"    {waits.origin_line(body, format_times=True)}   "
                  f"age: {age(body.get('at'), now)}"]
        if waits.is_misfiled(body):
            lines.append(f"    {waits.AGENTS_WORK}   record: {body['misfiled']}")
        lines.append(f"    once done: {waits.mark_line(row.round, row.id)}")
    return lines


#: What a switch of the operator's waits on: the operator's answer, on or off, or a
#: due step only the operator does.
ASKS_ANSWER = "answer"
ASKS_MARK = "mark"
ASKS_STEP = "step"


def switch_asks(body: Mapping, core: switches.Core | None = None) -> str | None:
    """What the open switch whose index body is `body` waits on of the operator, or None
    when it is not the operator's: `ASKS_ANSWER`, `ASKS_STEP` or `ASKS_MARK` from
    `switches.obligation`, the shared actionable state. The body carries the log's
    `turned` and `install` fields, so a keyless turn-off step stays a step and a keyed
    switch the core reads answered off becomes a mark even when an off answer is on
    record."""
    owed = operator_owes(body, core)
    return None if owed is None else _asks(owed)


def operator_owes(body: Mapping, core: switches.Core | None = None
                  ) -> switches.Obligation | None:
    """What the open switch whose index body is `body` owes as `switches.obligation`
    says, when it is the operator's; None when it is not."""
    one = switches.from_body("", body)
    owed = switches.obligation(one, core, due=bool(body.get("due")))
    return owed if owed is not None and owed.by == switches.OPERATOR else None


def _asks(owed: switches.Obligation) -> str:
    return {switches.ANSWER_OWED: ASKS_ANSWER,
            switches.MARK_OWED: ASKS_MARK}.get(owed.what, ASKS_STEP)


@dataclass(frozen=True)
class SwitchRow:
    """An open switch of an open round that is the operator's, as the index keeps it:
    the `round` that holds it, its id, its body, what it waits on (`asks`) and `how`
    its step is done (`switches.step_how`): the turn-on how, the turn-off how, or
    None for a mark."""

    round: str
    id: str
    body: Mapping
    asks: str
    how: str | None

    @property
    def once_done(self) -> str:
        """The command that answers it: the operator's ruling, or the step's mark."""
        if self.asks in (ASKS_MARK, ASKS_STEP):
            return switches.mark_line(self.round, self.id)
        return switches.rule_line(self.round, self.id)

    def data(self) -> dict:
        """The row as the page reads it, in its fixed shape; the listing's own data
        adds the lead's pick (`_switches_data`)."""
        body = dict(self.body)
        for field in ("answered_by", "install", "landed", "pick", "turned"):
            body.pop(field, None)
        body["how"] = self.how
        if self.asks == ASKS_MARK:
            body.update(answer=switches.OFF, step=None)
        return {flows.ROUND: self.round, "id": self.id, **body, "asks": self.asks,
                "once_done": self.once_done}


def _settles(summary, body: Mapping) -> bool:
    """Whether the open switch whose index body is `body`, of the round `summary`, is
    listed: its round is open, or it is a switch of an ended round's landed work, which
    that round still takes an answer and a mark for (`switches.takes_settling`)."""
    return summary.status == states.OPEN or bool(body.get("landed"))


def _switches(project: Project) -> Sequence:
    found = []
    for summary in project.rounds:
        if summary.unreadable is not None:
            continue
        for item in summary.of(index.SWITCH):
            if not _settles(summary, item.body):
                continue
            owed = operator_owes(item.body)
            if owed is not None:
                found.append(SwitchRow(summary.name, item.id, item.body, _asks(owed),
                                       owed.how))
    return found


def _shown_modules(readable: Sequence[Project]) -> list[str]:
    """The module of each open switch `_switches` reads the core for, in order: a keyed
    one with an open step, of an open round that can be read."""
    found = []
    for project in readable:
        for summary in project.rounds:
            if summary.unreadable is not None:
                continue
            for item in summary.of(index.SWITCH):
                one = switches.from_body("", item.body)
                if (_settles(summary, item.body) and one.step is not None
                        and one.key is not None):
                    found.append(one.module)
    return found


def _switches_data(rows: Sequence) -> list[dict]:
    """The rows as the listing gives them: each with the lead's pick, None while none is
    on record."""
    return [{**row.data(), "pick": row.body.get("pick")} for row in rows]


def _switch_lines(rows: Sequence, now: str) -> list[str]:
    lines = []
    for row in rows:
        body = row.body
        said = body.get("key") or body.get("what")
        due = "due" if body.get("due") else "not due"
        stage = body.get("stage") or "none"
        waits_on = ("your on or off" if row.asks == ASKS_ANSWER else
                    "yours to mark off" if row.asks == ASKS_MARK else "yours to do")
        lines += [f"  {row.round} {row.id}: {said}",
                  *([] if row.asks == ASKS_MARK else
                    [f"    how: {row.how or 'not said'}"]),
                  *([f"    {switches.pick_said(body)}"] if row.asks == ASKS_ANSWER
                    else []),
                  f"    {waits_on}   stage: {stage}, {due}   by: {body.get('by')}   "
                  f"at: {times.moment(body.get('at'))}   age: {age(body.get('at'), now)}",
                  f"    {'answer' if row.asks == ASKS_ANSWER else 'once done'}: "
                  f"{row.once_done}"]
    return lines


def _builds_to_look_at(project: Project) -> Sequence:
    return project.builds


def _builds_data(listed: Sequence) -> list:
    return [one.data() for one in listed]


def _build_lines(listed: Sequence, now: str) -> list[str]:
    lines = []
    for one in listed:
        said = one.data()
        if one.problem is not None:
            what = f"not read: {one.problem.reason}"
        else:
            what = [said["state"]] + (["idle"] if one.idle else [])
            what = ", ".join(what)
            if one.shares:
                what += ", " + builds.share_words(
                    ((other.round, other.stage, other.relation) for other in one.shares),
                    merged=one.status.state == builds.MERGED)
            what += f"; the {said['drop_by']}'s to drop"
        lines.append(f"  {one.round} {one.build.stage}: {one.build.repo} on "
                     f"{one.build.branch}; {what}")
    return lines


#: The states of an open build that a person looks at: what is there may not be
#: what the build was for.
LOOK_AT = (builds.GONE, builds.EMPTY, builds.UNCLEAR)


def _to_look_at(one) -> bool:
    return (one.problem is not None or one.idle or bool(one.shares)
            or one.status.state in LOOK_AT)


@dataclass(frozen=True)
class PutOff:
    holder: str
    id: str
    text: str

    def actions(self) -> list[str]:
        item = f"{self.holder} {self.id}"
        return [f"moxi rounds later done {item} --record PTR",
                f"moxi rounds later wait {item} --until WAIT",
                f"moxi rounds later remove {item} --reason TEXT"]

    def data(self) -> dict:
        return {**dataclasses.asdict(self), "actions": self.actions()}


def _put_off(project: Project, now_s: float) -> tuple[PutOff, ...]:
    home = project.home
    summary = index.read(home.project, home.rounds_dir)
    if not any(one.body.get("state") == later.DUE_STATE for one in summary.of(later.KIND)):
        return ()
    _, listed = later.read(home.project, settings=project.settings)
    return tuple(PutOff(home.project, item.id, item.text) for item in listed.open()
                 if later.waits_on_operator(item, home, settings=project.settings, now_s=now_s))


def _put_off_lines(entries: Sequence[PutOff], _now: str) -> list[str]:
    return [line for one in entries for line in (
        f"  {one.holder} {one.id}: {one.text}", *(f"    {action}" for action in one.actions()))]


#: The kinds of row that wait on the operator, as data. The three kinds of question
#: are the rows a project's questions export holds: `open` the ones put to the
#: operator, `answered` the ones marked answered, an agent's to word.
WAITING: tuple[Kind, ...] = (
    Kind("open", _questions_in(questions.OPEN), _entries_data, _question_lines),
    Kind("answered", _answered, _entries_data, _question_lines),
    Kind("parked", _questions_in(questions.PARKED), _entries_data, _question_lines),
    Kind("later", lambda project: project.put_off, _builds_data, _put_off_lines),
    Kind("waits", _waits, _builds_data, _wait_lines),
    Kind("misfiled", _misfiled, _builds_data, _wait_lines),
    Kind("decisions", _decisions, _entries_data, _decision_lines),
    Kind("builds", _builds_to_look_at, _builds_data, _build_lines),
    Kind("switches", _switches, _switches_data, _switch_lines))


def _job(row) -> bool:
    return waits.is_job(row.id)


def _fix(row) -> bool:
    return not waits.is_job(row.id)


def _put(entry) -> bool:
    return entry.not_put is None


def _not_put(entry) -> bool:
    return entry.not_put is not None


#: How the lines list them: the operator's items first, under `YOURS`, then agents'
#: work under `AGENTS`. Each part is `(key, title, keep)`: the kind's key, what its rows
#: are listed under, and which of its rows go there (all when None).
YOURS = "Waiting on you"
AGENTS = "Owed by agents, not you"
SECTIONS: tuple[tuple[str, tuple[tuple[str, str, Callable | None], ...]], ...] = (
    (YOURS, (
        ("open", "open questions", None),
        ("decisions", "decisions to rule", _put),
        ("waits", "jobs: waiting items only you can do", _job),
        ("later", "put-off work that needs an answer", None),
        ("switches", "switches: your on or off, and steps only you can do", None))),
    (AGENTS, (
        ("answered", "questions you answered, to word and record", None),
        ("waits", "fixes a rejected decision owes", _fix),
        ("misfiled", "waiting items marked misfiled: agents' work", None),
        ("decisions", "decisions not put to you", _not_put),
        ("parked", "parked questions, not put to you", None),
        ("builds", "builds idle, gone, empty, unclear, sharing or not read", None))))


@dataclass(frozen=True)
class Waiting:
    """What waits on the operator: `found` holds the rows of each kind of `WAITING`,
    under the kind's key; `project` is the one the listing was kept to, or None.
    `unreadable` holds a line for each log that can't be read, whose rows are not
    here, and `unplaced` one for each project whose rounds folder can't be worked
    out."""

    computed: str
    project: str | None
    found: tuple[tuple[str, tuple], ...]
    unreadable: tuple[str, ...] = ()
    unplaced: tuple[str, ...] = ()
    stuck: tuple[dict, ...] = ()

    def data(self) -> dict:
        kinds = {kind.key: kind for kind in WAITING}
        return {"computed": self.computed, "project": self.project,
                **{key: kinds[key].data(rows) for key, rows in self.found},
                "stuck": list(self.stuck), "unreadable": list(self.unreadable),
                "no_folder": list(self.unplaced)}


def _stuck(readable: Sequence[Project], now: str) -> tuple[dict, ...]:
    found = []
    for project in readable:
        for summary in project.rounds:
            state = _go_state(summary)
            if state is None:
                continue
            row = standing.stuck(state, summary.name, summary.log_dir,
                                 settings=project.settings, now=now)
            if row is not None:
                found.append(row)
    return tuple(found)


def waiting(project: str | None = None, *, settings=None,
            now: str | None = None, refresh: bool = True, given: Projects | None = None,
            read_git: bool = True) -> Waiting:
    """What waits on the operator across every project, or in `project`. `settings` is
    what `settings.load()` gives, read now when left out, and `now` the second the
    listing is computed in. With `refresh` false the index is left as it is, and a log
    it is behind on is read itself. `given` is the projects as `projects` read them, for a
    caller that read them already (`project`, `settings` and `refresh` are then not
    used). With `read_git` false git is not read, and no build is listed.

    Raises `Refused` when `project` names a round, and `UnknownProject` or `NoFolder`
    for a project with no rounds folder.

    One listing reads each module once: every open keyed switch of a module shares
    one `moxi config <module> show --json`, and the shows of the modules its rows read
    run first, at most `at_once.AT_MOST` at a time (`switches.read_shows`)."""
    now = log.stamp() if now is None else now
    if given is None:
        given = projects(project, settings=settings, now=now, refresh=refresh)
    found, unplaced = list(given.found), given.unplaced
    readable = []
    unreadable = [one.unreadable.reason for one in found if one.unreadable is not None]
    now_s = times.read_local(now)
    for one in found:
        if one.unreadable is not None:
            continue
        try:
            one = dataclasses.replace(one, put_off=_put_off(one, now_s))
        except Unreadable as exc:
            unreadable.append(exc.reason)
        readable.append(one)
    if read_git:
        looked = open_builds.read(settings=settings, now=now)
        readable = [dataclasses.replace(one, builds=tuple(
            build for build in looked.builds
            if build.round.partition("/")[0] == one.home.project and _to_look_at(build)))
            for one in readable]
    for one in readable:
        unreadable += [error.reason for error in one.rows.unreadable]
    with switches.one_show_per_module():
        switches.read_shows(_shown_modules(readable))
        rows = tuple((kind.key, tuple(row for one in readable for row in kind.rows(one)))
                     for kind in WAITING)
    return Waiting(
        computed=now, project=given.project, found=rows, stuck=_stuck(readable, now),
        # One line for a log, whichever reading could not read it.
        unreadable=tuple(dict.fromkeys(unreadable)), unplaced=unplaced)


def waiting_as_text(listing: Waiting) -> str:
    """What waits on the operator as lines, ending in a line break: the operator's items
    under `YOURS`, then agents' work under `AGENTS`, as `SECTIONS` lays them out."""
    kinds = {kind.key: kind for kind in WAITING}
    found = dict(listing.found)
    where = "" if listing.project is None else f" in {listing.project}"
    lines = [f"waiting on the operator{where}, computed {times.moment(listing.computed)}"]
    for heading, parts in SECTIONS:
        lines += ["", f"{heading}:"]
        for key, title, keep in parts:
            rows = [row for row in found[key] if keep is None or keep(row)]
            lines += ["", f"{title}:"]
            lines += kinds[key].lines(rows, listing.computed) if rows else ["  none"]
        if heading == YOURS and listing.stuck:
            lines += ["", "stuck after a go:"]
            lines.extend(f"  {row['round']}: {row['text']}" for row in listing.stuck)
    trouble = _trouble(listing.unreadable, listing.unplaced)
    return "\n".join([*lines, *([""] if trouble else []), *trouble]) + "\n"


# -- the summary of what waits on the operator ---------------------------------------------

#: The operator's kinds of item a summary counts, in order: the key of its count, the
#: kind of row it counts, which of those rows (all when None), and its word for one and
#: for many.
COUNTED: tuple[tuple[str, str, Callable | None, str, str], ...] = (
    ("questions", "open", None, "question", "questions"),
    ("decisions", "decisions", _put, "decision", "decisions"),
    ("jobs", "waits", _job, "job", "jobs"),
    ("later", "later", None, "put-off item", "put-off items"),
    ("switches", "switches", None, "switch", "switches"))


def _project_of(key: str, row) -> str:
    holder = row.round if key in ("waits", "switches") else row.holder
    return holder.partition("/")[0]


@dataclass(frozen=True)
class Summary:
    """What waits on the operator, counted: `counts` by kind of `COUNTED`, `projects`
    the count of each project that has any, most first, and what `Waiting` says could
    not be read."""

    computed: str
    project: str | None
    counts: tuple[tuple[str, int], ...]
    projects: tuple[tuple[str, int], ...]
    unreadable: tuple[str, ...] = ()
    unplaced: tuple[str, ...] = ()

    @property
    def total(self) -> int:
        return sum(count for _key, count in self.counts)

    def data(self) -> dict:
        return {"computed": self.computed, "project": self.project,
                "counts": dict(self.counts), "total": self.total,
                "projects": dict(self.projects), "unreadable": list(self.unreadable),
                "no_folder": list(self.unplaced)}


def counted_rows(listing: Waiting) -> tuple[tuple[str, tuple], ...]:
    """The rows `summary` counts in `listing`, by kind of `COUNTED`, in its order: each
    `(key, rows)`, the rows of the kind's row kind that it keeps, in the listing's order."""
    found = dict(listing.found)
    return tuple((key, tuple(row for row in found[kind] if keep is None or keep(row)))
                 for key, kind, keep, _one, _many in COUNTED)


def summary(listing: Waiting) -> Summary:
    """What waits on the operator in `listing`, counted: only the operator's own items,
    questions not marked answered, decisions put to the operator, jobs, put-off work and switches
    (`counted_rows`). Agents' work is not counted."""
    kinds = {key: kind for key, kind, _keep, _one, _many in COUNTED}
    counts, by_project = [], {}
    for key, rows in counted_rows(listing):
        counts.append((key, len(rows)))
        for row in rows:
            name = _project_of(kinds[key], row)
            by_project[name] = by_project.get(name, 0) + 1
    projects = sorted(by_project.items(), key=lambda one: (-one[1], one[0]))
    return Summary(listing.computed, listing.project, tuple(counts), tuple(projects),
                   listing.unreadable, listing.unplaced)


def summary_as_text(counted: Summary) -> str:
    """The summary as one line, ending in a line break, and a line more when logs or
    rounds folders could not be read: `Waiting on you: 5 questions, 2 decisions, 1 job,
    1 switch (moxi 7, cloud-x 2).`, or `Nothing waits on you.`"""
    if counted.total == 0:
        lines = ["Nothing waits on you."]
    else:
        words = {key: (one, many) for key, _kind, _keep, one, many in COUNTED}
        said = ", ".join(f"{count} {words[key][0] if count == 1 else words[key][1]}"
                         for key, count in counted.counts if count)
        where = ", ".join(f"{name} {count}" for name, count in counted.projects)
        lines = [f"{YOURS}: {said} ({where})."]
    if counted.unreadable:
        many = len(counted.unreadable)
        lines.append(f"{many} round log{'' if many == 1 else 's'} couldn't be read, so "
                     "this may be short.")
    if counted.unplaced:
        many = len(counted.unplaced)
        whose = ("1 project's rounds folder" if many == 1
                 else f"{many} projects' rounds folders")
        lines.append(f"{whose} couldn't be worked out, so this may be short.")
    return "\n".join(lines) + "\n"


def age(at: str | None, now: str) -> str:
    """How long ago `at` was, as of `now`, both as a log writes a time: in whole days,
    hours or minutes, whichever is the largest that is not none."""
    try:
        passed_s = (_time(now) - _time(at)).total_seconds()
    except (TypeError, ValueError):
        return "not known"
    for unit, length_s in (("day", 86400), ("hour", 3600), ("minute", 60)):
        count = int(passed_s // length_s)
        if count >= 1:
            return f"{count} {unit}{'' if count == 1 else 's'}"
    return "under a minute"


def _time(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ")


# -- the numbers -------------------------------------------------------------------------

@dataclass(frozen=True)
class Numbers:
    """The numbers of the closed rounds summed: `project` is the one the listing was
    kept to, or None; `rounds` the closed rounds summed, by name; `uncounted` the
    closed rounds whose closing holds no numbers; `timed` the rounds of `rounds`
    whose closing holds the round's time open, the ones `round_time_s` sums;
    `unreadable` a line for each log that can't be read, and `unplaced` one for each
    project whose rounds folder can't be worked out, whose rounds are therefore not
    summed."""

    computed: str
    project: str | None
    rounds: tuple[str, ...]
    numbers: Mapping
    uncounted: tuple[str, ...] = ()
    unreadable: tuple[str, ...] = ()
    unplaced: tuple[str, ...] = ()
    timed: tuple[str, ...] = ()

    def data(self) -> dict:
        return {"computed": self.computed, "project": self.project,
                "rounds": list(self.rounds), "numbers": dict(self.numbers),
                "timed": list(self.timed), "uncounted": list(self.uncounted), "unreadable": list(self.unreadable),
                "no_folder": list(self.unplaced)}


def numbers(project: str | None = None, *, settings=None, now: str | None = None,
            refresh: bool = True) -> Numbers:
    """The numbers of the closed rounds of every project, or of `project`, summed.
    `settings`, `now` and `refresh` are as `rounds` takes them, and so are its
    refusals."""
    now = log.stamp() if now is None else now
    homes, unplaced, _settings = _homes(project, settings, refresh=refresh)
    summed, uncounted, unreadable = [], [], []
    for home in homes:
        for summary in index.rounds(home.project, home.rounds_dir):
            if summary.unreadable is not None:
                unreadable.append(summary.unreadable.reason)
            elif summary.status == states.CLOSED:
                held = (summary.ended or {}).get("numbers")
                if isinstance(held, Mapping):
                    summed.append((summary.name, held))
                else:
                    uncounted.append(summary.name)
    return Numbers(computed=now, project=None if project is None else homes[0].project,
                   rounds=tuple(name for name, _held in summed),
                   numbers=counted.summed(held for _name, held in summed),
                   timed=tuple(name for name, held in summed
                               if isinstance(held.get("round_time_s"), int)),
                   uncounted=tuple(uncounted), unreadable=tuple(unreadable),
                   unplaced=unplaced)


def numbers_as_text(listing: Numbers) -> str:
    """The numbers listing as lines, ending in a line break."""
    where = "" if listing.project is None else f" of {listing.project}"
    if listing.rounds:
        count = len(listing.rounds)
        lines = [f"numbers of {count} closed round{'' if count == 1 else 's'}{where}",
                 *(f"  {line}" for line in counted.lines(listing.numbers))]
        if len(listing.timed) < count:
            lines.append(f"  time open sums {len(listing.timed)} of the {count} rounds: "
                         "the others closed before their closing held it")
    else:
        lines = [f"no round{where} has closed with its numbers"]
    if listing.uncounted:
        lines.append("closed with no numbers, not summed: "
                     f"{', '.join(listing.uncounted)}")
    lines += _trouble(listing.unreadable, listing.unplaced)
    return "\n".join(lines) + "\n"


# -- both listings -----------------------------------------------------------------------

def as_json(listing: Rounds | Waiting | Summary | Numbers) -> str:
    """A listing as JSON text, ending in a line break."""
    return json.dumps(listing.data(), indent=2, ensure_ascii=False) + "\n"


@dataclass(frozen=True)
class Projects:
    """What each project of a listing gives (`found`), a line for each project whose
    rounds folder can't be worked out (`unplaced`), and `project`, the one the listing
    is kept to, as the projects list stores its key, or None."""

    found: tuple[Project, ...]
    unplaced: tuple[str, ...] = ()
    project: str | None = None


def projects(project: str | None = None, *, settings=None, now: str | None = None,
             refresh: bool = True) -> Projects:
    """What each project of a listing gives, read once, so one reading serves several
    listings (`rounds` and `waiting` take it as `given`). With `project`, that one
    alone. `settings`, `now` and `refresh` are as `rounds` takes them, and so are its
    refusals. The index is brought up to every project's logs first, unless `refresh`
    is false: the reads then answer the same from an index that is behind, and write
    nothing."""
    now = log.stamp() if now is None else now
    found, unplaced = _projects(project, settings, now, refresh=refresh)
    return Projects(tuple(found), unplaced,
                    None if project is None else found[0].home.project)


def _projects(project: str | None, settings, now: str, *,
              refresh: bool = True) -> tuple[list[Project], tuple[str, ...]]:
    """What each project of a listing gives, and a line for each project whose rounds
    folder can't be worked out. With `project`, that one alone. The index is brought
    up to every project's logs first, unless `refresh` is false: the reads below
    answer the same from an index that is behind, and write nothing."""
    homes, unplaced, settings = _homes(project, settings, refresh=refresh)
    return [_project(home, settings, now) for home in homes], unplaced


def _homes(project: str | None, settings, *,
           refresh: bool = True) -> tuple[list[folders.Home], tuple[str, ...], object]:
    """The rounds folder of each project of a listing, or of `project` alone, a line
    for each project whose rounds folder can't be worked out, and the settings read.
    The index is brought up to every project's logs first, unless `refresh` is
    false."""
    if project is not None and (not isinstance(project, str) or not project.strip()):
        raise BadArgument("the project to keep the listing to has no name",
                          "name a project by its key, or leave it out")
    if project is not None and "/" in project:
        raise Refused([Unmet(
            f"{project} is a round, and this lists the rounds of every project or of "
            "one: a round is shown on its own, and only its questions are listed",
            f"moxi rounds show {project}")])
    settings = own.load() if settings is None else settings
    homes, unresolved = folders.homes(settings)
    if refresh:
        try:
            index.rebuild(homes)
        except (sqlite3.Error, OSError, store.StoreError):
            # The index is a cache: what can't be brought up to date is read from the
            # logs.
            pass
    if project is not None:
        homes, unresolved = [folders.home(project, settings)], []
    return homes, tuple(error.reason for error in unresolved), settings


def _project(home: folders.Home, settings, now: str) -> Project:
    found = tuple(index.rounds(home.project, home.rounds_dir))
    try:
        return Project(home, found, export.waiting(home, settings=settings),
                       settings=settings)
    except Unreadable as exc:
        return Project(home, found, unreadable=exc, settings=settings)


def _trouble(unreadable: Sequence[str], unplaced: Sequence[str]) -> list[str]:
    lines = []
    if unreadable:
        lines += ["logs that can't be read, whose records are not listed:",
                  *(f"  {reason}" for reason in unreadable)]
    if unplaced:
        lines += ["projects whose rounds folder can't be worked out:",
                  *(f"  {reason}" for reason in unplaced)]
    return lines


def _error(error: RoundsError) -> dict:
    return {"reason": error.reason, "fix": error.fix}


__all__ = ["Project", "Projects", "projects", "COUNTS", "Round", "Rounds", "rounds",
           "led_by", "levels_said", "idea_line", "rounds_as_text", "Kind", "ASKS_ANSWER", "ASKS_MARK", "ASKS_STEP", "SwitchRow", "switch_asks",
           "operator_owes",
           "WAITING", "YOURS", "AGENTS", "SECTIONS", "Waiting", "waiting",
           "waiting_as_text", "COUNTED", "counted_rows", "Summary", "summary", "summary_as_text",
           "Numbers", "numbers",
           "numbers_as_text", "age", "as_json"]
