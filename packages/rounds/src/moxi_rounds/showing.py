"""Showing one round: its state and its records, as its log gives them now.

`show(name)` reads the round's log and its project's, and records nothing; it brings
the round's row of the index up to its log when it can, unless it is told to leave
the index as it is. What it gives is printed as
lines (`as_text`) or as data (`as_json`), both from the same reading.

A round is shown with what it is for, its status, its lead (its own, else its
project's, `leads.of`), the name of the flow it follows now and the steps recorded for
it, the checklist marks it made and where they come from (the opening or a frozen
version, `checklist.marks_of`) when it marked any or a project it is weighed against has
a checklist (`checklist.is_said`), the skips that stand, the newest frozen version of its
design with what that version took away, and its stages, with each one parked
(`parked.of`: whose mark parks it and its pointer, the stage's own or its project's;
none of a finished stage, and none at all once the round has ended); then its records,
a section for each kind: its questions by state, each with who asked it and when; its
own rulings, each with its pointer, the operator's words kept with it, the question or
decision it answers with the option it chose, and its tags; and its history, every
event, oldest first.

An idea is shown as its entry in place of a step: whose it is, the person's newest
words with their pointer, how far it got and what's next, its older notes, and the
command that gives its go. Its go is in the history as "go recorded".

A round that is open is shown with what its close waits for, since no verb closes a
round: it closes on the write that leaves nothing waited for. A round that has ended
is shown with how it ended, each decision of a finished build it left open, and the
numbers its ending event holds. A decision not yet ruled is labelled the operator's to
rule only where it is put to the operator (`decisions.why_not`). A question whose record still reads
as open or parked there (a correction made after the end can leave one so) is shown as
waiting for a new round, apart from the open and the parked ones: it is put to nobody
on a round that has ended.

A round whose log can't be read is shown as that, with the file and the line, and with
nothing else: not as an empty round, and not as it was when last read. While the log
is known to have changed outside this machine, the round is shown with a line that
says so.

A project is not shown: its rounds are listed.

Its builds are shown each with what its commission recorded, where it was started and
its workers, each with its role, its agent or that it is not known and, when its record
ended, why (`workers`; another open round's claim can move a worker, so those rounds'
logs are read when one of this round's claims has a known agent), the newest run of its
repo's check, of each command step of the user's own and of the local part of a check by
CI, its newest read of CI, its open request for a check in a cloud session
(`check_request`) or its check there that didn't finish (`check_unfinished`), in a project
that names its check places what cut the check at the tip and which places it has left
(`check_places`), and, while
it is open, its state as read from git now (`open_builds`): whether it is idle, the builds it shares commits with, or what kept it from being read;
and, once a report of it is recorded, how far the target moved under it since and
whether that owes a re-check (`drift`). Each build lists what its finish left behind
(`finish_actions.kept_of`): its worktree, scratch folder or branch, and a checkout of
the target its merge added and kept, each with where it is and why. Each build carries
its stage's slices, each with the sized brief that counts for it, and the verifications
a brief was sized for (`sizing`); the lines say which slices of an open build have a
sized brief and which have none. Each build lists its open findings the checker left
for later (`later`, under "left for later"): they stay on its record, open and tagged,
and nothing files them anywhere. Each of the lead's repairs is shown with what
it derived again and the old and new value of each field it changed.

Its switches are shown each with its state, who needs it, its stage, how it is turned
on, the operator's answer or the command that records one, its newest mark, and, while
it is open, when its step is due and the command that marks it. An open switch whose
`how` a report changed carries the earlier text and the report (`how_replaced`), shown
in one line, until `how` is stated again (`switches.Switch.replaced`). A finished stage with
an open install step reads as landed, not installed yet, with that step's id and how.
A finished stage with any other open switch reads as landed, still off, with those
ids. Nothing here reads the config, so who owes a step is not shown.

Each open build is shown with its level, as `levels.words` says it, unless it is plain
(`levels.is_plain`) and its level was never changed: the ruling that agreed to it or the
question the operator's answer to it waits on, what a level gone from the config or
declaring other values now keeps (`levels.kept_words`), the mark that releases a build
at the level that never runs, and each later level line of the build, oldest first, who
changed it, when, to what and why; the first line of a build commissioned with a kind is
its commission's and no change. With `reads_queues` (`moxi rounds show` asks for it, and
nothing else does), the repo's merge queue and the launcher's queue are read too, once
each for the round and not at all for a round with no open build: a line where the
member in the queue file holds another reading of the build's level than the round's
log, the one the queue acts on, and one for each open launcher job tied to the build
(`queue_read.tied`), with the level the launcher walks it at.

**A later kind of record** (a stage, a build, a waiting item) is a row of `SECTIONS`:
its key, what it reads from a `Shown`, and how that reads as lines. What a round is
doing now, its current step, is in the head as `steps.current` gives it, with each open
build read from git for the steps whose state git says.
"""

from __future__ import annotations

import json
import time
import sqlite3
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from moxi import store, times

from . import (answering, build_place, builds, checking, checklist, ci, closing, decisions,
               done_when, drift, findings, finish_actions, folders, hand_in,
               index, later, leads, levels, log, needs, numbers,
               open_builds, parked, places, queue_file, queue_log, queue_read, questions, sizing,
               skips, small_fixes, step_workers,
               steps, switches, tracing, versions, waits, workers)
from . import settings as own
from . import state as states
from .errors import (BadArgument, NoLog, NoRound, Refused, RoundsError, Unmet,
                     Unreadable)
from .gitreads import Git, Snapshots

#: The order the states of a question are shown in.
_STATES = (questions.OPEN, questions.PARKED, questions.LEFT, questions.RULED,
           questions.WITHDRAWN, questions.MOVED)


@dataclass(frozen=True)
class Shown:
    """One round as read: its name and folder, the state of its log, and the state of
    its project's log. `notice` is the
    line to show while the log is known to have changed outside this machine.

    A round whose log can't be read has its error in `unreadable` and no `state`. When
    only the project's log can't be read, `register` is None and its error is in
    `register_unreadable`. `on_closed` answers whether a round, by name, is closed, and
    `settings` are rounds' settings, read when a build's state is (None: read then).
    `project_lead` is the lead the project's record names, which a round with no lead
    of its own reads. `heads` gives each repo's branch heads to every read of git the
    round's builds make, so one read of a round reads each repo's heads once (None:
    read as each is asked). `others` reads the other rounds of the project a trace row
    cites (`tracing.rounds_of`), None where none are read. `reads_core` says its
    switches are shown as the core reads their keys on this machine; without it they
    are shown from the log alone. `reads_queues` says its open builds are shown with
    what the repo's merge queue and the launcher's queue hold of them; without it
    neither is read."""

    name: str
    project: str
    slug: str
    round_dir: Path
    state: states.State | None = None
    register: states.State | None = None
    notice: str | None = None
    unreadable: Unreadable | None = None
    register_unreadable: Unreadable | None = None
    on_closed: Callable[[str], bool] | None = None
    settings: object = None
    project_lead: str | None = None
    heads: Snapshots | None = None
    others: Callable[[str], states.State | None] | None = None
    reads_core: bool = False
    reads_queues: bool = False


def show(name: str, *, settings=None, refresh: bool = True,
         reads_core: bool = False, reads_queues: bool = False) -> Shown:
    """The round `name`, `<project>/<slug>`, as its log gives it now. `settings` is
    what `settings.load()` gives, read now when left out. With `refresh` false the
    index is left as it is, and nothing at all is written. With `reads_core` its
    switches are shown as the core reads their keys (`Shown.reads_core`), and with
    `reads_queues` its open builds with what the merge queue and the launcher's queue
    hold of them (`Shown.reads_queues`). Inside `needs.reading()` the round's log and its
    project's are each folded once while unchanged, and the project's fold is shared by
    its rounds (`needs.round_state`, `needs.project_state`).

    Raises `Refused` for a project's key, `BadName` or `BadArgument` for a name that
    is neither, `UnknownProject` or `NoFolder` for a project with no rounds folder,
    and `NoRound` for a round that was never opened. A log that can't be read raises
    nothing: the round is given as unreadable."""
    if not isinstance(name, str) or not name.strip():
        raise BadArgument("nothing says which round to show",
                          "name a round as <project>/<slug>")
    if "/" not in name:
        raise Refused([Unmet(
            f"{name} is a project, and one round is shown at a time: a project's "
            "rounds are listed", f"moxi rounds list {name}")])
    project, slug = folders.split(name)
    settings = own.load() if settings is None else settings
    home = needs.home(project, settings)
    found = {"name": f"{home.project}/{slug}", "project": home.project, "slug": slug,
             "round_dir": home.round_dir(slug)}
    try:
        summary = (_refreshed(home, slug) if refresh
                   else index.read(home.project, home.rounds_dir, slug))
        found["notice"] = summary.notice
        if summary.unreadable is not None:
            return Shown(**found, unreadable=summary.unreadable)
        # The whole state is the log's; the index answers only the summary of it.
        # Inside `needs.reading()` the fold is the block's while the log is unchanged.
        state = needs.round_state(log.round_log(home.round_dir(slug)))
    except NoLog:
        raise NoRound(found["name"]) from None
    except Unreadable as exc:
        return Shown(**found, unreadable=exc)
    register, register_unreadable = None, None
    try:
        register = needs.project_state(log.project_log(home.rounds_dir))
    except NoLog:
        register = states.State()
    except Unreadable as exc:
        register_unreadable = exc
    return Shown(**found, state=state, register=register,
                 register_unreadable=register_unreadable,
                 on_closed=lambda round_name: questions.is_closed(round_name, settings),
                 settings=settings, project_lead=home.lead,
                 others=tracing.rounds_of(home.project, home.rounds_dir),
                 reads_core=reads_core, reads_queues=reads_queues)


def _refreshed(home: folders.Home, slug: str) -> index.Summary:
    try:
        return index.refresh(home.project, home.rounds_dir, slug)
    except (sqlite3.Error, OSError, store.StoreError):
        # The index is a cache: when it can't be brought up to date, the log answers.
        return index.read(home.project, home.rounds_dir, slug)


# -- the sections ------------------------------------------------------------------------

@dataclass(frozen=True)
class Section:
    """One kind of record a round is shown with: the `key` it has as data, what it
    reads from a round (`data`), and that as lines (`lines`)."""

    key: str
    data: Callable[[Shown], list]
    lines: Callable[[list], list[str]]


def _questions(found: Shown) -> list:
    listed = []
    for question in found.state.questions:
        reads = questions.current(question, found.state, on_closed=found.on_closed)
        state = questions.shown_as(reads, ended=found.state.ended is not None)
        data = {"id": question.id, "text": question.text, "from": question.origin,
                "blocks": (None if question.blocks is None
                           else questions.stored(question.blocks)),
                "state": state, "by": question.by, "at": question.at}
        if question.builder is not None:
            data["builder"] = question.builder
        if state != reads:
            # What its record reads as, in a round that has ended.
            data["left_as"] = reads
        if reads != question.state:
            # A parked question whose wait is over reads as open; what the log
            # recorded is kept beside it.
            data["recorded"] = question.state
        more = {"until": question.until,
                "options": [{"key": key, "text": line}
                            for key, line in question.options],
                "retired": list(question.retired), "see": list(question.see),
                "chose": question.chose,
                "ruling": question.ruling, "record": question.record,
                "moved_from": question.moved_from,
                "held": None if question.held is None else questions.stored(question.held),
                "moved_to": question.moved_to,
                "prepared": questions.prepared_data(question),
                "tags": list(question.tags)}
        data.update({key: value for key, value in more.items() if value})
        listed.append(data)
    return listed


def _question_lines(listed: list) -> list[str]:
    states_found = [*_STATES, *dict.fromkeys(
        one["state"] for one in listed if one["state"] not in _STATES)]
    count = {state: sum(one["state"] == state for one in listed)
             for state in states_found}
    lines = ["questions: " + (", ".join(f"{number} {questions.called(state)}"
                                        for state, number in count.items() if number)
                              or "none")]
    for state in states_found:
        for one in (one for one in listed if one["state"] == state):
            said = [f"from: {one['from']}", f"blocks: {_blocks(one['blocks'])}",
                    f"state: {questions.called(state)}",
                    f"by: {questions.asker(one['by'], one.get('builder'))}",
                    f"at: {times.moment(one['at'])}"]
            if "left_as" in one:
                said.append(f"reads as {one['left_as']}, and the round has ended")
            if "recorded" in one:
                said.append(f"recorded as {one['recorded']} until {one.get('until')}, "  # noqa: MX7 -- until is a stage
                            "which has come")
            elif "until" in one:
                said.append(f"until: {one['until']}")  # noqa: MX7 -- until is a stage
            said += [f"{called}: {one[key]}" for key, called in (
                ("ruling", "ruling"), ("chose", "chose"), ("record", "record"),
                ("moved_from", "moved from"), ("moved_to", "moved to")) if key in one]
            if "held" in one:
                said.append(f"held up there: {_blocks(one['held'])}")
            lines += [f"  {one['id']}: {one['text']}", f"    {'   '.join(said)}"]
            lines += [f"    option {option['key']}: {option['text']}"
                      for option in one.get("options", ())]
            if "retired" in one:
                lines.append(f"    retired: {', '.join(one['retired'])}")
            lines += [f"    see: {pointer}" for pointer in one.get("see", ())]
            if "tags" in one:
                lines.append(f"    tags: {', '.join(one['tags'])}")
            lines += [f"    {line}" for line in questions.prepared_lines(
                one.get("prepared"))]
    return lines


def _blocks(value) -> str:
    return ",".join(value) if isinstance(value, list) else str(value)


def _rulings(found: Shown) -> list:
    return [{
            "id": ruling.id, "text": ruling.text, "record": ruling.record,
            "reason": ruling.reason, "kind": ruling.kind, "rules": ruling.rules,
            "stages": (list(ruling.stages) if isinstance(ruling.stages, tuple)
                       else ruling.stages),
            "chose": ruling.chose, "by": ruling.actor, "at": ruling.at,
            "said": ruling.said, "said_from": ruling.said_from,
            "widens": list(ruling.widens),
            "answers": answering.of(ruling, found.state),
            "supersedes": ruling.supersedes, "revokes": ruling.revokes,
            "replaced_by": ruling.replaced_by, "revoked_by": ruling.revoked_by,
            "tags": list(ruling.tags)}
            for ruling in found.state.rulings]


def _ruling_lines(listed: list) -> list[str]:
    lines = [f"rulings: {len(listed) or 'none'}"]
    for one in listed:
        said = [f"record: {one['record']}", f"kind: {one['kind']}",
                f"by: {one['by']}", f"at: {times.moment(one['at'])}"]
        said += [f"{called}: {_blocks(one[key])}" for key, called in (
            ("rules", "rules"), ("chose", "chose"), ("stages", "stages"),
            ("supersedes", "replaces"), ("revokes", "takes back"),
            ("replaced_by", "replaced by"), ("revoked_by", "taken back by"))
            if one[key] is not None]
        lines += [f"  {one['id']}: {one['rules'] if one['text'] is None else one['text']}",
                  *(f"    {line}".replace("\n", "\n      ")
                    for line in answering.lines(one["said"], one["answers"],
                                                said_from=one.get("said_from"),
                                                widens=one.get("widens", ()))),
                  f"    {'   '.join(said)}"]
        if one["reason"] is not None:
            lines.append(f"    reason: {one['reason']}")
        if one["tags"]:
            lines.append(f"    tags: {', '.join(one['tags'])}")
    return lines


def _history(found: Shown) -> list:
    def without_act(value):
        if isinstance(value, Mapping):
            return {key: without_act(item) for key, item in value.items() if key != "act"}
        if isinstance(value, list):
            return [without_act(item) for item in value]
        return value

    return [without_act(event) for event in found.state.history]


def history_of(event: dict, *, here: bool = False) -> str | None:
    """What an event of the history is of, in a word or a few: the id it gave or
    names, its stage, for a change of flow the flow left and the one taken up, for a
    change of lead the lead before and the new one, or for a change to a stage what
    changed. A folder a finish left is given as the record holds it (`~` for the home
    folder), or with `here` as the place it names on this machine, as the build's own
    lines give it."""

    def place(where: object) -> object:
        return places.expand_home(where) if here and isinstance(where, str) else where

    of = event.get("id") or ",".join(event.get("ids") or ()) or event.get("stage")
    if event.get("type") == "flow.changed":
        of = f"{event.get('was')} to {event.get('flow')}, by {event.get('by')}"
        if isinstance(event.get("marked"), list):
            of = (f"flow {event.get('was')} -> {event.get('flow')}, by the "
                  f"{event.get('by')} at its opening, for the checklist marks "
                  f"{', '.join(map(str, event['marked']))}")
    if event.get("type") == leads.CHANGED:
        of = f"{event.get('was') or 'none'} to {event.get('lead')}"
    if event.get("type") == "stage.changed" and isinstance(of, str):
        more = event.get("after")
        if isinstance(more, list) and more:
            of += f", also after {', '.join(map(str, more))}"
        needed = event.get("needs")
        if isinstance(needed, list) and needed:
            of += f", also needs {', '.join(map(str, needed))}"
    if event.get("type") == "hold.marked":
        of = f"{event.get('stage')}: {event.get('state')}, record {event.get('record')}"
    if event.get("type") == "stage.parked":
        of = ", ".join([f"{event.get('stage')}: {event.get('state')}",
                        *([f"record {event['record']}"] if event.get("record") else []),
                        *([f"reason {event['reason']}"] if event.get("reason") else [])])
    if event.get("type") == levels.LEVEL and not levels.is_plain(
            event.get("level"), event.get("as_set") or {}, _rank(event)):
        of = ", ".join([f"{event.get('stage')}: " + levels.words(
            event.get("level"), event.get("kind"), _rank(event)),
            *([f"reason {event['reason']}"] if event.get("reason") else []),
            *([f"record {event['record']}"] if event.get("record") else [])])
    if event.get("type") == "design.frozen":
        of = f"v{event.get('version')}"
    if event.get("type") == "thread.decided":
        of = f"{event.get('thread')}, {event.get('decision')}"
    if event.get("type") == "repair":
        of = repair_of(event)
    if event.get("type") == finish_actions.ACTION:
        landed = ("" if event.get("landing") is None
                  else f", landing {str(event.get('landing'))[:12]}")
        kept = event.get("kept")
        kept = (f", kept {place(kept.get('where'))}: {kept.get('why')}"
                if isinstance(kept, Mapping) else "")
        of = (f"{event.get('stage')} {event.get('id')}: {event.get('state')}{landed}"
              f"{kept}")
    if event.get("type") == finish_actions.KEPT:
        where = (event.get("where") if event.get("what") == finish_actions.BRANCH
                 else place(event.get("where")))
        of = f"{event.get('stage')} {event.get('what')} {where}: {event.get('why')}"
    if event.get("type") == "lock.cleared":
        of = f"{event.get('ref')}, held by {event.get('holder')}"
    if event.get("type") == sizing.SIZED:
        piece = sizing.piece_of(event.get("slice"), event.get("verify"))
        of = f"{event.get('stage')} {piece}, {event.get('brief')}"
    if event.get("type") == step_workers.EVENT:
        prefix = (f"{event['stage']} {event.get('step')}" if event.get("stage")
                  else str(event.get("step")))
        if event.get("queued"):
            harness = f", harness {event['harness']}" if event.get("harness") else ""
            of = f"{prefix}: queued, brief {event.get('brief')}{harness}"
        elif event.get("worker"):
            of = f"{prefix}: worker {event['worker']}"
        else:
            of = f"{prefix}: none"
    if event.get("type") == "step.claimed":
        launch = f", launch {event['launch']}" if event.get("launch") else ""
        of = f"{event.get('step')} as {event.get('role')}{launch}"
    if event.get("type") == "verdict.recorded" and event.get("design") is not None:
        of = f"{event.get('verdict')} for v{event.get('design')}"
    if event.get("type") == "verdict.recorded" and event.get("stage") is not None:
        of = (f"{event.get('verdict')} for {event.get('stage')} at "
              f"{str(event.get('head'))[:7]}")
    return of if isinstance(of, str) and of else None


#: The words the history prints for an event type in place of its name.
HISTORY_WORDS = {"round.started": "go recorded"}


def _history_lines(events: list) -> list[str]:
    lines = [f"history: {len(events)} event{'' if len(events) == 1 else 's'}"]
    for event in events:
        of = history_of(event, here=True)
        kind = HISTORY_WORDS.get(str(event.get("type")), event.get("type"))
        lines.append(f"  {event.get('n')}  {times.moment(event.get('at'), show_seconds=True)}  {event.get('actor')}  "
                     f"{kind}{f'  {of}' if of else ''}")
    return lines


def _verdicts(found: Shown) -> list:
    """The verdicts recorded of the design, oldest first: the version each read, its
    word, what the pass was, who wrote the report and with which model, the report's
    file and digest, its findings, what is noted of it, and what it took out of the
    record or left there."""
    return [{"n": one.n, "version": one.design, "verdict": one.verdict,
             "pass": one.pass_, "by": one.by, "model": one.model,
             "report": one.report, "sha256": one.sha256,
             "findings": [dict(finding) for finding in one.findings],
             "flags": list(one.flags),
             "applied": [_taken_away(taken) for taken in one.applied],
             "not_applied": [{**_taken_away(taken), "why": why}
                             for taken, why in one.not_applied],
             "recorded_by": one.actor, "at": one.at}
            for one in versions.design_verdicts(found.state)]


def verdict_lines(listed: list) -> list[str]:
    """The design's verdicts in lines, each with its findings and what it applied."""
    count = len(listed)
    lines = [f"verdicts: {count or 'none'}"]
    for one in listed:
        flags = f"   flags: {', '.join(one['flags'])}" if one["flags"] else ""
        lines += [f"  {one['verdict']} for v{one['version']}: {one['pass']} pass by "
                  f"{one['by']}, model {one['model']}{flags}",
                  f"    report: {one['report']}   sha256: {one['sha256']}   "
                  f"recorded: {times.moment(one['at'])} by {one['recorded_by']}"]
        lines += [f"    finding {finding.get('id')}: {finding.get('severity')}, "
                  f"{finding.get('state')}: {finding.get('text')}"
                  for finding in one["findings"]]
        lines += [f"    applied: {taken['said']}" for taken in one["applied"]]
        lines += [f"    not applied: {taken['said']}: {taken['why']}"
                  for taken in one["not_applied"]]
    return lines


def repair_of(event: dict) -> str:
    """What a repair derived again, in a few words: `base of B2`, or `verdict on line
    12`."""
    if event.get("what") == states.BASE:
        return f"base of {event.get('stage')}"
    return f"verdict on line {event.get('verdict')}"


def _repairs(found: Shown) -> list:
    """Each repair of the round, oldest first: what it derived again, each field's
    old and new value, what it read, and who made it and when."""
    return [{"n": event.get("n"), "at": event.get("at"), "actor": event.get("actor"),
             "what": event.get("what"), "stage": event.get("stage"),
             "verdict": event.get("verdict"), "version": event.get("version"),
             "fields": event.get("fields"), "read": event.get("read"),
             "record": event.get("record")}
            for event in found.state.history if event.get("type") == "repair"]


def repair_line(one: dict) -> str:
    """A repair in words: `base of B2: 1a2b3c4d5e6f to 0f9e8d7c6b5a`, `digest of v8:
    1a2b3c4d5e6f to 0f9e8d7c6b5a, record comms:1234`, or `verdict on line 12
    (designs/r.md): added finding L<n>, waiting item W<n>`."""
    fields = one["fields"] if isinstance(one.get("fields"), dict) else {}
    if one.get("what") == states.BASE:
        change = fields.get("base") or {}
        return (f"base of {one.get('stage')}: {str(change.get('was'))[:12]} to "
                f"{str(change.get('now'))[:12]}")
    if one.get("what") == states.DIGEST:
        change = fields.get("digest") or {}
        return (f"digest of v{one.get('version')}: {str(change.get('was'))[:12]} to "
                f"{str(change.get('now'))[:12]}, record {one.get('record')}")
    added = []
    for key, called in (("findings", "finding"), ("waits", "waiting item"),
                        ("decisions", "decision")):
        change = fields.get(key) or {}
        had = {entry.get("id") for entry in change.get("was") or ()
               if isinstance(entry, dict)}
        ids = [str(entry.get("id")) for entry in change.get("now") or ()
               if isinstance(entry, dict) and entry.get("id") not in had]
        if ids:
            added.append(f"{called}{'' if len(ids) == 1 else 's'} {', '.join(ids)}")
    read = one["read"] if isinstance(one.get("read"), dict) else {}
    return (f"verdict on line {one.get('verdict')} ({read.get('report')}): added "
            f"{'; '.join(added) or 'nothing'}")


def _repair_lines(listed: list) -> list[str]:
    lines = [f"repairs: {len(listed) or 'none'}"]
    lines += [f"  {one['n']}  {times.moment(one['at'])}  {one['actor']}  {repair_line(one)}"
              for one in listed]
    return lines


#: The kinds of record a round is shown with, in the order they are shown.
def _other_logs(found: Shown) -> dict[str, list[dict]]:
    """The history of every other open round of every project, by name, for the
    claims that move a worker off one of this round's builds. Read only when one of
    this round's claims has a known agent, since only such a claim's agent can move;
    a round that can't be read is left out."""
    if not any(one.known for one in workers.claims(found.name, found.state.history)):
        return {}
    made: dict[str, list[dict]] = {}
    try:
        homes, _failed = folders.homes(found.settings)
    except (RoundsError, OSError, ValueError):
        return made
    for home in homes:
        try:
            summaries = index.rounds(home.project, home.rounds_dir)
        except (RoundsError, OSError, sqlite3.Error):
            continue
        for summary in summaries:
            if (summary.name == found.name or summary.unreadable is not None
                    or summary.status != states.OPEN):
                continue
            try:
                made[summary.name] = log.read(log.round_log(summary.log_dir))
            except (RoundsError, OSError):
                continue
    return made


def _builds(found: Shown) -> list:
    """Each build of the round in the order commissioned: what its commission
    recorded, where it was started and its workers (`workers`), how it ended when it
    did, and for an open build its state as read from git now, whether it is idle and
    the builds it shares commits with, or the problem that kept it from being read; its
    newest hand-in (`hand_in`, None for none); for the stage's current build, its
    standing in its queue (`queue`) and who marked it urgent while the mark holds
    (`urgent_by`); for an open build its level (`level`, `_level_of`) and its later
    level lines (`level_changes`). `merge_queue` and `jobs` are None here: `data` fills
    them in where the round is read with `reads_queues`."""
    every = builds.builds(found.state)
    if not every:
        return []
    table: list[tuple] = []

    def configured() -> tuple:
        # The levels are read once, for the first open build.
        if not table:
            table.append(levels.configured(own.load() if found.settings is None
                                           else found.settings))
        return table[0]

    known = workers.read({found.name: found.state.history, **_other_logs(found)})
    events = {event["n"]: event for event in found.state.history}
    read = open_builds.of_round(found.name, [one.repo for one in every if one.ended is None],
                                settings=found.settings, heads=found.heads)
    listed = []
    for one in every:
        event = events.get(one.n, {})
        bw = step_workers.build_worker(found.state, one)
        row = {"stage": one.stage, "repo": one.repo, "branch": one.branch,
               "base": one.base, "target": one.target, "n": one.n,
               **{key: event.get(key) for key in ("record", "worktree",
                                                  "scratch", "host", "build", "at")},
               "builder": bw.builder, "queued": bw.queued,
               **({"brief": bw.brief, "brief_sha256": bw.brief_sha256,
                   "harness": bw.harness} if bw.queued else {}),
               "placed": _placed(found.state, one),
               "ended": one.ended, "state": one.ended, "by": None, "why": None,
               "head": None, "idle": False, "shares": [], "problem": None,
               "drop_by": None, "drop": None, "credit": None,
               "check": check_run(found.state, one),
               "step_runs": [run for run in (
                   check_run(found.state, one, step)
                   for step in [*command_steps(found.state), ci.LOCAL])
                   if run is not None],
               "ci": ci_read(found.state, one),
               "check_request": None,
               "check_unfinished": None, "check_places": None,
               "verdict": build_verdict(found.state, one),
               "findings": [finding.data()
                            for finding in findings.of_build(found.state, one)],
               "later": [finding.data()
                         for finding in findings.of_build(found.state, one)
                         if finding.open and finding.goes == findings.LATER],
               "slices": sizing.slices_of(found.state, one),
               "briefs": sizing.verifications_of(found.state, one),
               "drift": None, "finish": [], "kept": kept_of(found.state, one),
               "queue": None, "urgent_by": None,
               "level": None, "level_changes": [], "merge_queue": None, "jobs": None,
               "hand_in": (hand_in.of_build(found.state, one) or [None])[-1]}
        if builds.current(found.state, one.stage) == one:
            standing = queue_log.standing(found.state, one.stage)
            row["queue"] = None if standing is None else standing.line()
            row["urgent_by"] = queue_log.urgent_by(found.state, one.stage)
            row["check_request"] = check_request(found.state, one.stage)
            row["check_unfinished"] = check_unfinished(found.state, one.stage)
            if levels.open_build(found.state, one.stage) == one:
                row["level"], row["level_changes"] = _level_of(found, one, configured())
        build_id = workers.build_id(found.state, one)
        row["started_in"] = known.started_in(found.name, build_id)
        row["workers"] = known.of(found.name, build_id)
        # A folder is shown as the place it names here, whichever form the record has.
        row.update({key: places.expand_home(row[key]) for key in ("worktree", "scratch")
                    if isinstance(row[key], str)})
        now = read.get(one.stage) if one.ended is None else None
        if now is not None and now.build.n == one.n:
            data = now.data()
            row.update({key: data[key] for key in ("state", "by", "why", "head", "idle",
                                                   "shares", "problem", "drop_by")})
            row["drop"] = (f"moxi rounds drop {found.name} {one.stage} --by "
                           f"{data['drop_by']} --record PTR")
            if data["state"] == builds.UNCLEAR and data["by"] == builds.FAST_FORWARD:
                row["credit"] = (f"moxi rounds rule {found.name} {builds.CREDIT}"
                                 f"{one.stage} --record PTR")
            row["drift"] = _drift(found, one, now.status)
            row["finish"] = finish_actions_of(found.state, one, data["head"])
            row["check_places"] = check_places_left(
                found.state, one.stage, name=found.name, tip=data["head"],
                settings=found.settings)
        elif one.ended is None:
            row["problem"] = {"reason": f"the repo {one.repo} could not be read",
                              "fix": "moxi projects list"}
        listed.append(row)
    return listed


def _rank(line: Mapping) -> int:
    rank = line.get("rank", 0)
    return rank if isinstance(rank, int) and not isinstance(rank, bool) else 0


def _level_of(found: Shown, build: builds.Build,
              configured: tuple) -> tuple[dict | None, list[dict]]:
    """The level of an open build and its later level lines. The level is None for a
    build with none on record and no urgent mark from before levels; else `{"level",
    "kind", "rank", "as_set", "configured", "agreed", "asked", "old_urgent", "kept",
    "plain", "release"}`: `configured` whether the config still declares the level as it
    was set, `kept` what the level keeps where it does not (`levels.kept_words`),
    `asked` the question its line names while that is open, `plain` whether the build is
    plain (`levels.is_plain`), and `release` the mark that releases a build at the level
    that never runs. Each later line is `{"by", "at", "level", "kind", "rank", "reason",
    "record", "agreed"}`, oldest first; a commission with a kind writes the first line,
    which is no change."""
    facts = levels.of_build(found.state, build.stage)
    lines = [event for event in found.state.history
             if event.get("type") == levels.LEVEL and event.get("stage") == build.stage
             and event["n"] > build.n]
    commissioned = next((event for event in found.state.history
                         if event["n"] == build.n), {})
    if lines and commissioned.get("kind"):
        lines = lines[1:]
    changes = [{"by": line.get("by") or line.get("actor"), "at": line.get("at"),
                "level": line.get("level"), "kind": line.get("kind"), "rank": _rank(line),
                "reason": line.get("reason"), "record": line.get("record"),
                "agreed": line.get("agreed")} for line in lines]
    if facts is None or (facts["level"] is None and not facts["old_urgent"]):
        return None, changes
    record = facts["record"] or {}
    asked = record.get("asked")
    question = next((one for one in found.state.questions if one.id == asked), None)
    open_now = (question is not None and questions.current(
        question, found.state, on_closed=found.on_closed) == questions.OPEN)
    kept = None if facts["record"] is None else levels.kept_words(configured, record)
    never = facts["level"] is not None and facts["as_set"].get("runs") == parked.NEVER
    return {"level": facts["level"], "kind": facts["kind"], "rank": facts["rank"],
            "as_set": facts["as_set"], "configured": kept is None,
            "agreed": record.get("agreed"), "asked": asked if open_now else None,
            "old_urgent": facts["old_urgent"], "kept": kept,
            "plain": levels.plain_facts(facts),
            "release": (f"moxi rounds mark {found.name} {build.stage} --level LEVEL "
                        "--reason TEXT") if never else None}, changes


def level_shown(one: Mapping) -> bool:
    """Whether a build's lines say its level: it is not plain, or its level was
    changed."""
    level = one.get("level")
    return level is not None and (not level["plain"] or bool(one.get("level_changes")))


def level_lines(one: Mapping) -> list[str]:
    """What a build's lines say of its level (`level_shown`), each without its indent:
    the level line, the release of a build at the level that never runs, and each
    change, oldest first, indented two more."""
    level = one["level"]
    said = "level: " + levels.words(level["level"], level["kind"], level["rank"],
                                    old_urgent=level["old_urgent"])
    if level.get("agreed"):
        said += f", agreed: {level['agreed']}"
    if level.get("asked"):
        said += f", asked the user as {level['asked']}"
    if level.get("kept"):
        said += f", {level['kept']}"
    lines = [said]
    if level.get("release"):
        lines.append(f"release: {level['release']}")
    for change in one.get("level_changes", ()):
        line = (f"  changed by {change['by']} at {times.moment(change['at'])} to "
                + levels.words(change["level"], change["kind"], change["rank"]))
        if change.get("reason"):
            line += f": {change['reason']}"
        if change.get("record"):
            line += f", record {change['record']}"
        if change.get("agreed"):
            line += f", agreed: {change['agreed']}"
        lines.append(line)
    return lines


def _with_queues(found: Shown, shown_as: dict) -> None:
    """Fill in each open build's `merge_queue` and `jobs`, and the round's
    `builder_queue_unread`, from one read of the queue file of each repo with an open
    build and one read of the launcher's queue for the round; nothing for a round with
    no open build."""
    opened = {build.n for build in (levels.open_build(found.state, stage)
                                    for stage in dict.fromkeys(
                                        one.stage for one in builds.builds(found.state)))
              if build is not None}
    rows = [one for one in shown_as["builds"] if one["n"] in opened]
    if not rows:
        return
    middle: list[str] = []

    def plain_name() -> str:
        if not middle:
            middle.append(levels.plain(levels.configured(
                own.load() if found.settings is None else found.settings)).name)
        return middle[0]

    queues: dict[str, object] = {}
    for one in rows:
        if one["repo"] not in queues:
            try:
                queues[one["repo"]] = queue_file.read(one["repo"])
            except (OSError, ValueError) as exc:
                queues[one["repo"]] = str(exc) or type(exc).__name__
        one["merge_queue"] = _merge_queue(queues[one["repo"]], found.name, one,
                                          plain_name)
    since = min((str(checking.commission_of(found.state, build).get("at") or "")
                 for build in builds.builds(found.state) if build.n in opened),
                default="")
    jobs_read = queue_read.read(since or log.stamp())
    shown_as["builder_queue_unread"] = jobs_read.reason
    for one in rows:
        one["jobs"] = [] if not jobs_read.ok else [
            _job(job, plain_name) for job in jobs_read.jobs
            if queue_read.is_open(job) and queue_read.tied(
                job, name=found.name, stage=one["stage"],
                places=(one["worktree"],) if isinstance(one["worktree"], str)
                and one["worktree"] else ())]


def _job(job, plain_name: Callable[[], str]) -> dict:
    """A launcher job tied to a build as `show` gives it: `queue_read.entry`'s, with its
    `level` (`levels_read`: whether the row has the key at all, `level_plain` whether
    the level it names is the plain one)."""
    has_level = (("level" in job) if isinstance(job, Mapping)
                 else hasattr(job, "level"))
    level = queue_read.field(job, "level")
    return {**queue_read.entry(job), "level": level, "levels_read": has_level,
            "level_plain": level is None or level == plain_name()}


def _merge_queue(queue, name: str, one: dict, plain_name: Callable[[], str]) -> dict:
    """What the repo's merge queue holds of the build `one`: `unread`, why the queue
    file can't be read (None when it was read), the `member` waiting in it (None with
    none), and `said`, the one reading the queue acts on where it holds another than
    the round's log, first that fits (None where they agree)."""
    if isinstance(queue, str):
        return {"unread": queue, "member": None, "said": None}
    member = queue.member(name, one["stage"])
    if member is None or not member.waiting:
        return {"unread": None, "member": None, "said": None}
    level = one.get("level") or {}
    round_level = level.get("level")
    round_rank = level.get("rank", 0)
    round_urgent = bool(level.get("old_urgent"))
    now = round_level or plain_name()
    keeps = (member.level is not None
             and member.as_set.get("keeps_urgent_place") is True)
    differs = ((member.level or plain_name(), member.rank, member.old_urgent, keeps)
               != (now, round_rank, round_urgent,
                   round_level is not None
                   and (level.get("as_set") or {}).get("keeps_urgent_place") is True))
    said = None
    if (member.state == queue_file.IN_BATCH
            and (member.batch_level or plain_name()) != now):
        said = (f"in batch {member.batch} at {member.batch_level or plain_name()} "
                "until it ends")
    elif member.old_urgent and not round_urgent:
        said = "takes it as urgent, marked before levels"
    elif differs and keeps:
        said = "keeps the urgent place it had before levels"
    elif differs:
        kind = level.get("kind") if member.level == round_level else None
        said = "takes it at " + levels.words(member.level or plain_name(), kind,
                                             member.rank)
    return {"unread": None, "said": said,
            "member": {"state": member.state, "batch": member.batch,
                       "level": member.level, "rank": member.rank,
                       "old_urgent": member.old_urgent,
                       "batch_level": member.batch_level}}


def merge_queue_line(one: Mapping) -> str | None:
    """The build's `merge queue:` line, without its indent; None where nothing is said."""
    found = one.get("merge_queue")
    if not found:
        return None
    if found.get("unread"):
        return f"merge queue: not read ({found['unread']})"
    return None if found.get("said") is None else f"merge queue: {found['said']}"


def job_line(one: Mapping, job: Mapping) -> str:
    """One launcher job tied to the build, as `builder queue: job ID (STEP) STATE`, then
    the level the launcher walks it at where that is not the plain one, or, on a build
    that is not plain, that the launcher gives it none."""
    said = f"builder queue: job {job['job']} ({job['step']}) {job['state']}"
    plain_build = (one.get("level") or {}).get("plain", True)
    if job.get("level") is not None and not job.get("level_plain"):
        said += f", at {job['level']}"
    elif not plain_build and not job.get("levels_read"):
        said += "; walks it without levels"
    elif not plain_build and job.get("level") is None:
        said += "; the launcher gives it no level"
    return said


def finish_actions_of(state: states.State, build: builds.Build,
                    head: str | None) -> list[dict]:
    """For a build not finished, the newest record of each of its finish actions at
    its head, as `{"id", "kind", "state", "landing", "n", "at"}`: what a finish did so
    far, and a failed action, which the build's state from git does not show."""
    if build.ended is not None or head is None:
        return []
    return [{"id": event["id"], "kind": event.get("kind"), "state": event.get("state"),
             "landing": event.get("landing"), "n": event["n"], "at": event.get("at")}
            for event in finish_actions.records(state, build, head).values()]


def kept_of(state: states.State, build: builds.Build) -> list[dict]:
    """What the finishes of `build` left behind (`finish_actions.kept_of`), each folder
    shown as the place it names here."""
    return [{**one, "where": (one["where"] if one["what"] == finish_actions.BRANCH
                              or not isinstance(one["where"], str)
                              else places.expand_home(one["where"]))}
            for one in finish_actions.kept_of(state, build)]


def kept_line(one: dict) -> str:
    """A thing a finish left behind in words: `kept worktree /home/you/w: B3: it holds
    work that is not committed (line 14)`; the checkout of the target a merge added is
    `kept merge checkout`."""
    what = ("merge checkout" if one["what"] == finish_actions.CHECKOUT
            else str(one["what"]))
    return f"kept {what} {one['where']}: {one['why']} (line {one['n']})"


def finish_action_line(one: dict) -> str:
    """A finish action's newest record in words: `finish: merge ok, landing 1a2b3c4d5e6f
    (line 12)`."""
    landed = "" if one["landing"] is None else f", landing {str(one['landing'])[:12]}"
    return f"finish: {one['id']} {one['state']}{landed} (line {one['n']})"


def _drift(found: Shown, build: builds.Build, status: builds.Status | None) -> dict | None:
    """The drift of an open build at its head now, against its newest build verdict,
    as data; None with no such verdict or nothing read from git; `{"problem": ...}`
    when git could not answer."""
    if status is None or drift.newest_verdict(found.state, build) is None:
        return None
    try:
        _key, root = folders.root(build.repo)
        settings = own.load() if found.settings is None else found.settings
        read = drift.of_build(found.state, build, status, Git(root), settings=settings)
    except RoundsError as exc:
        return {"problem": {"reason": exc.reason, "fix": exc.fix}}
    return None if read is None else read.data()


def drift_line(stage: str, one: dict, *, format_times: bool = False) -> str:
    """A build's drift in words, or what kept it from being read; its trial's time stays
    UTC ISO unless format_times."""
    if "problem" in one:
        return f"drift not read: {one['problem']['reason']}"
    return drift.line(stage, one, format_times=format_times)


def build_verdict(state: states.State, build: builds.Build) -> dict | None:
    """The newest verdict recorded for `build`, as data: its word, the pass, the head
    it read and that head's merge-base with the target, who wrote the report with
    which model, the report's file and digest, what is noted of it, and when it was
    recorded; None with none."""
    one = drift.newest_verdict(state, build)
    if one is None:
        return None
    return {"n": one.n, "verdict": one.verdict, "pass": one.pass_, "head": one.head,
            "merge_base": one.merge_base, "by": one.by, "model": one.model,
            "report": one.report, "sha256": one.sha256, "flags": list(one.flags),
            "at": one.at}


def build_verdict_line(one: dict) -> str:
    """A build's newest verdict in words: `verdict fold-first at 81c7f5b, full pass by
    critic, model opus`."""
    flags = f", flags: {', '.join(one['flags'])}" if one["flags"] else ""
    return (f"verdict {one['verdict']} at {str(one['head'])[:7]}, {one['pass']} pass by "
            f"{one['by']}, model {one['model']}{flags}")


def finding_line(one: dict) -> str:
    """A finding in words: `finding B<n>.L<n>: major, open: the text`."""
    return f"finding {one['id']}: {one['severity']}, {one['state']}: {one['text']}"


def ci_read(state: states.State, build: builds.Build) -> dict | None:
    """The newest read of CI recorded for `build`, as data: its commit, the whole
    reading, each workflow with its reading and url, and when it was recorded; None
    with no read."""
    found = None
    for event in state.history:
        if (event["n"] > build.n and event.get("stage") == build.stage
                and event["type"] == "build.commissioned"):
            break
        if (event["n"] > build.n and event["type"] == ci.READ
                and event.get("stage") == build.stage):
            found = event
    if found is None:
        return None
    return {key: found.get(key) for key in ("commit", "reading", "workflows", "at")}


def check_request(state: states.State, stage: str) -> dict | None:
    """The stage's open request for a check in a cloud session
    (`cloud_check.open_request`), as data: its line in the log, the tip (`commit`), its
    merge-base, the branch and when it was asked; None with none open."""
    from . import cloud_check

    found = cloud_check.open_request(state, stage)
    if found is None:
        return None
    return {key: found.get(key) for key in ("n", "commit", "merge_base", "branch", "at")}


def check_unfinished(state: states.State, stage: str) -> dict | None:
    """The stage's check in a cloud session that didn't run to its end
    (`cloud_check.unfinished`), as data: its line in the log, the tip (`commit`), the
    branch, the result's commit and own exit code, why and when it was recorded; None
    when the newest request ended otherwise or a run of the check is newer."""
    from . import cloud_check

    found = cloud_check.unfinished(state, stage)
    run = checking.newest(state, stage, checking.CHECK)
    if found is None or (run is not None and run["n"] > found["n"]):
        return None
    return {key: found.get(key) for key in ("n", "commit", "branch", "result_commit",
                                            "result_exit", "why", "at")}


def check_unfinished_line(one: dict) -> str:
    """A check in the cloud that didn't finish, in words: `check in a cloud session
    didn't run to its end at 81c7f5b on claude/cloud-check-a-b1-81c7f5b2: the check
    exited 124`."""
    return (f"check in a cloud session didn't run to its end at {str(one['commit'])[:7]} "
            f"on {one['branch']}: {one['why']}")


def check_places_left(state: states.State, stage: str, *, name: str, tip: str | None,
                      settings=None) -> dict | None:
    """What the check of the stage's build has left at `tip` of the places its project
    names (`check_places.places_left`), as data, with `why` and what goes on from there
    (`way_on`) in words; None where no place cut it there or a whole check counts."""
    from . import check_places

    left = check_places.places_left(state, stage, name=name, tip=tip,
                                    settings=own.load() if settings is None else settings)
    return None if left is None else {
        **left.data(), "why": left.why,
        "way_on": left.way_on(f"moxi rounds check {name} {stage}")}


def check_request_line(asked: dict) -> str:
    """An open request in words: `check asked of a cloud session at 81c7f5b on
    claude/cloud-check-a-b1-81c7f5b2, its result not read yet`."""
    return (f"check asked of a cloud session at {str(asked['commit'])[:7]} on "
            f"{asked['branch']}, its result not read yet")


def ci_line(read: dict) -> str:
    """The newest read of CI for a build in words: `ci green at 81c7f5b`."""
    return f"ci {read['reading']} at {str(read['commit'])[:7]}"


def command_steps(state: states.State) -> list[str]:
    """The command steps of the user's own the round's flow lists, in its order, and
    `done-when` where a stage names `done_run` (`checking.command_steps`)."""
    return list(checking.command_steps(state))


def check_run(state: states.State, build: builds.Build,
               step: str = checking.CHECK) -> dict | None:
    """The newest run of `step` (the repo's check unless named) recorded for `build`, as
    data: the step, its commit, exit code, duration, output file, when it was recorded,
    its `place` (`checking.place_of`) and the lane it ran on (None for a run on this
    machine); for a run read elsewhere, `by` (`ci` or `cloud`), and for one in a cloud
    session its `branch` and `result_commit`; None with no run. Of the repo's check it is
    the run that decides at the newest run's commit (`checking.decides`), so a cut hides
    no green or red before it there."""
    ran = []
    for event in state.history:
        if (event["n"] > build.n and event["type"] == checking.RAN
                and event.get("stage") == build.stage
                and event.get("step") == step):
            ran.append(event)
        if (event["n"] > build.n and event.get("stage") == build.stage
                and event["type"] == "build.commissioned"):
            break
    if not ran:
        return None
    found = ran[-1]
    if step == checking.CHECK:
        found = checking.decides(ran, tip=found.get("commit")) or found
    run = {key: found.get(key) for key in ("step", "commit", "exit_code", "duration_s",
                                           "output", "at", "lane", "by")}
    run["place"] = checking.place_of(found)
    if found.get("by") == checking.BY_CLOUD:
        run.update(branch=found.get("branch"), result_commit=found.get("result_commit"))
    if isinstance(run["output"], str):
        run["output"] = places.expand_home(run["output"])
    return run


def check_line(run: dict) -> str:
    """The newest run of a step for a build in words: `check passed at 81c7f5b`,
    `staging failed (exit 1) at 81c7f5b`, or for a run on a lane `check passed at
    81c7f5b on lane far`."""
    code = run["exit_code"]
    how = ("passed" if code == 0 else "ended at its time limit" if code is None
           else f"failed (exit {code})")
    on = f" on lane {run['lane']}" if run.get("lane") else ""
    return f"{run.get('step') or checking.CHECK} {how} at {str(run['commit'])[:7]}{on}"


def _run_source(run: dict) -> str:
    """Where a run's account is, after its `check_line`: `output FILE` for a run here or
    on a lane, `read from CI` for one by CI, and `result 1a2b3c4d5e6f on BRANCH` for one
    in a cloud session, or `result 1a2b3c4d5e6f on BRANCH-p1 (part 1/2 of BRANCH)` for a
    pair's, by the part whose result it is (`cloud_split.result_place`)."""
    if run.get("by") == checking.BY_CLOUD:
        from . import cloud_split

        _file, branch, part = cloud_split.result_place(run)
        of = "" if part is None else f" (part {part} of {run.get('branch')})"
        return (f"result {str(run.get('result_commit'))[:12]} on {branch}{of} in a "
                "cloud session")
    if run.get("by") == checking.BY_CI and run.get("output") is None:
        return "read from CI"
    return f"output {run['output']}"


def build_line(one: dict) -> str:
    """A build in a line: `B1: proj-a on work, base 81c7f5b, target main, builder
    coder; building, idle, inside proj-a/b-round B2 (finishes first)`, each build it
    shares commits with worded by its relation (`builds.share_words`). A build marked
    for the queue says `queued` in place of `builder NAME`."""
    who = "queued" if one.get("queued") else f"builder {one['builder']}"
    line = (f"{one['stage']}: {one['repo']} on {one['branch']}, base "
            f"{(one['base'] or '')[:7]}, target {one['target']}, {who}; ")
    if one["problem"] is not None:
        return line + f"not read: {one['problem']['reason']}"
    line += str(one["state"])
    if one["idle"]:
        line += ", idle"
    if one["shares"]:
        line += ", " + builds.share_words(
            ((other["round"], other["stage"], other.get("relation", builds.OVERLAPS))
             for other in one["shares"]),
            merged=one["state"] == builds.MERGED)
    return line


def _placed(state: states.State, build: builds.Build) -> dict | None:
    """The placing that stands for the open `build`, as the show gives it: where, why and
    when; None for none."""
    if build.ended is not None:
        return None
    standing = build_place.placed_of(state, build.stage)
    if standing is None:
        return None
    return {key: standing.get(key) for key in ("place", "why", "line", "branch",
                                               "here_marked", "record", "at")}


def placed_line(one: Mapping) -> str | None:
    """Where a build is placed, and why, in words; None for a build not placed."""
    placed = one.get("placed")
    if not placed:
        return None
    where = ("in a cloud session" if placed.get("place") == build_place.CLOUD
             else "here, on this computer")
    return f"placed {where}: {placed.get('why')}"


def queued_line(one: Mapping) -> str:
    """A queued build's brief and optional harness list in words."""
    harness = f", harness {one['harness']}" if one.get("harness") else ""
    return f"queued: brief {one.get('brief')}{harness}"


def step_worker_line(one: Mapping) -> str:
    """A non-build step's worker record in words."""
    prefix = (f"{one['stage']} {one['step']}" if one.get("stage")
              else str(one["step"]))
    if one.get("queued"):
        harness = f", harness {one['harness']}" if one.get("harness") else ""
        return f"{prefix}: queued, brief {one.get('brief')}{harness}"
    return f"{prefix}: {one.get('worker')}"


def _build_lines(listed: list) -> list[str]:
    lines = [f"builds: {len(listed)}"]
    for one in listed:
        lines.append(f"  {build_line(one)}")
        if one.get("queued"):
            lines.append(f"    {queued_line(one)}")
        placed = placed_line(one)
        if placed is not None:
            lines.append(f"    {placed}")
        lines += [f"    {key}: {one[key]}" for key in ("worktree", "scratch")
                  if one[key] is not None]
        if level_shown(one):
            lines += [f"    {line}" for line in level_lines(one)]
        merged = merge_queue_line(one)
        if merged is not None and (level_shown(one) or one["merge_queue"]["said"]):
            lines.append(f"    {merged}")
        lines += [f"    {job_line(one, job)}" for job in one.get("jobs") or ()]
        for run in [one.get("check"), *one.get("step_runs", ())]:
            if run is not None:
                lines.append(f"    {check_line(run)}, {_run_source(run)}")
        if one.get("check_request") is not None:
            lines.append(f"    {check_request_line(one['check_request'])}")
        if one.get("check_places") is not None:
            lines.append(f"    {one['check_places']['why']}; {one['check_places']['way_on']}")
        elif one.get("check_unfinished") is not None:
            lines.append(f"    {check_unfinished_line(one['check_unfinished'])}")
        if one.get("ci") is not None:
            lines.append(f"    {ci_line(one['ci'])}")
            lines += [f"      {flow['path']}: {flow['reading']}"
                      + ("" if flow.get("url") is None else f"   {flow['url']}")
                      for flow in one["ci"]["workflows"] or ()]
        if one.get("hand_in") is not None:
            lines.append(f"    hand-in: {hand_in.line(one['hand_in'])}")
            owed = hand_in.owed_lines(one["hand_in"])
            lines += [f"      owed: {item}" for item in (owed if len(owed) > 1 else ())]
        if one.get("verdict") is not None:
            lines.append(f"    {build_verdict_line(one['verdict'])}")
            lines.append(f"      report: {one['verdict']['report']}")
        if one.get("drift") is not None:
            lines.append(f"    {drift_line(one['stage'], one['drift'], format_times=True)}")
        if one.get("queue") is not None:
            urgent = (f" (marked urgent by {one['urgent_by']})"
                      if one.get("urgent_by") else "")
            lines.append(f"    queue: {one['queue']}{urgent}")
        lines += [f"    {finish_action_line(action)}" for action in one.get("finish", ())]
        lines += [f"    {kept_line(kept)}" for kept in one.get("kept", ())]
        lines += [f"    {finding_line(finding)}" for finding in one.get("findings", ())]
        if one.get("later"):
            lines.append("    left for later:")
            lines += [f"      {finding_line(finding)}" for finding in one["later"]]
        if one["ended"] is None:
            lines += [f"    {line}" for line in worker_lines(one)]
            lines += [f"    {line}" for line in briefs_lines(one)]
        lines += [f"    {line}" for line in drop_lines(one)]
        if one["record"] is not None:
            lines.append(f"    go: {one['record']}")
    return lines


def agent_words(one: Mapping) -> str:
    """Who a worker or a start is, as a line names it: `claude 4f1c..., agent a7a1`,
    `..., main loop`, `..., agent not known`, or `no session`."""
    if one.get("session") is None:
        return "no session"
    agent = ("agent not known" if not one.get("known")
             else "main loop" if one.get("agent") is None else f"agent {one['agent']}")
    return f"{one.get('harness')} {one['session']}, {agent}"


def worker_lines(one: dict) -> list[str]:
    """Where an open build was started and its workers, newest first:
    `started in: claude 4f1c..., main loop, at ...` and `worker builder: claude 4f1c...,
    agent a7a1, claimed at ...; ended: superseded at ...`."""
    lines = []
    if one.get("started_in") is not None:
        start = one["started_in"]
        lines.append(f"started in: {agent_words(start)}, at {times.moment(start['at'])}")
    for worker in one.get("workers") or ():
        launch = f", launch {worker['launch']}" if worker.get("launch") else ""
        line = (f"worker {worker['role']}: {agent_words(worker)}, claimed at "
                f"{times.moment(worker['at'])}{launch}")
        if worker["ended"] is not None:
            line += f"; ended: {worker['ended']['why']} at {times.moment(worker['ended']['at'])}"
        lines.append(line)
    return lines


def step_claim_line(one: Mapping, *, format_times: bool = False) -> str:
    """One round-step claim in words; its time stays UTC ISO unless format_times."""
    launch = f", launch {one['launch']}" if one.get("launch") else ""
    at = times.moment(one["at"]) if format_times else one["at"]
    return f"{one['step']} ({one['role']}): {agent_words(one)}, claimed at {at}{launch}"  # noqa: MX7 -- at is formatted or retained record text


def drop_lines(one: dict) -> list[str]:
    """For an open build that is looked at (gone, empty, unclear, idle, sharing or
    not read), why, and who may drop it with the command; for one unclear by a
    fast-forward with no reading, also the operator's credit."""
    if one.get("drop") is None or not (
            one["state"] in (builds.GONE, builds.EMPTY, builds.UNCLEAR)
            or one["idle"] or one["shares"] or one["problem"] is not None):
        return []
    lines = []
    if one.get("why"):
        lines.append(f"why: {one['why']}")
    if one.get("credit") is not None:
        lines.append(f"the operator credits it: {one['credit']}")
    lines.append(f"the {one['drop_by']} drops it: {one['drop']}")
    return lines


def briefs_lines(one: dict) -> list[str]:
    """Which slices of a build have a sized brief, and which verifications:
    `slices: 2a sized, 2b not sized` (`slices: one slice sized` for a stage that
    declares none) and `verification briefs sized: build`."""
    lines = []
    if one.get("slices"):
        lines.append("slices: " + ", ".join(
            f"{sizing.ONE_SLICE if piece['id'] is None else piece['id']} "
            f"{'not sized' if piece['sized'] is None else 'sized'}"
            for piece in one["slices"]))
    if one.get("briefs"):
        lines.append("verification briefs sized: "
                     + ", ".join(str(brief["verify"]) for brief in one["briefs"]))
    return lines


def _waits(found: Shown) -> list:
    """Every waiting item of the round, in the order declared, open or done; an open
    one with `once_done`, the command that marks it done."""
    return [{**one.data(),
             "once_done": waits.mark_line(found.name, one.key) if one.open else None}
            for one in waits.of_round(found.state)]


def wait_line(one: dict) -> str:
    """A waiting item in words: `waiting item B1.W1, open: the text`."""
    return f"waiting item {one['id']}, {one['state']}: {one['text']}"


def wait_facts(one: dict, *, format_times: bool = False) -> list[str]:
    """What is known of a waiting item beyond its line: the report that declared it,
    the lead's mark that it is agents' work, if any, and how it was marked done or the
    command that marks it."""
    shown = times.moment if format_times else str
    said = [waits.origin_line(one, format_times=format_times)]
    if waits.is_misfiled(one):
        said.append(f"{waits.AGENTS_WORK}   record: {one['misfiled']}   by: "
                    f"{one['misfiled_by']}   at: {shown(one['misfiled_at'])}")
    if one["state"] == waits.DONE:
        said.append(f"done: {shown(one['done_at'])} by {one['done_by']}   record: "
                    f"{one['record']}")
    else:
        said.append(f"once done: {one['once_done']}")
    return said


def _wait_lines(listed: list) -> list[str]:
    lines = [f"waiting items: {len(listed) or 'none'}"]
    for one in listed:
        lines.append(f"  {wait_line(one)}")
        lines += [f"    {line}" for line in wait_facts(one, format_times=True)]
    return lines


def _switches(found: Shown) -> list:
    """Every switch of the round, in the order recorded, open or closed; an open one
    with whether its step is `due`, the command that marks the step done (`once_done`)
    and what `switches.obligation` says of it: who owes it (`owed_by`), what
    (`owes`: `answer`, `step` or `mark`), the answer that stands (`answered`, an
    install answer the core reads included), how its step is done (`step_how`),
    while no answer stands, the command that records one (`answer_with`), and the
    change of its `how` a report made that stands (`how_replaced`: the text `before`
    it, the text `now`, the `report` and its verdict's line `n`; None when there is
    none, and on a closed switch). The core is read, once per module, only when
    `found.reads_core` says so."""
    state = found.state
    with switches.one_show_per_module():
        return [_switch_data(found, one) for one in switches.of_round(state)]


def _switch_data(found: Shown, one: switches.Switch) -> dict:
    if not one.is_open:
        return {**one.data(), "due": False, "once_done": None, "answer_with": None,
                "owed_by": None, "owes": None, "answered": one.answer,
                "step_how": None, "how_replaced": None}
    reading = switches.reading_of(one) if found.reads_core else None
    due = switches.is_due(found.state, one)
    owed = switches.obligation(one, due=due, reading=reading)
    answered = switches.answer_of(one, reading)
    return {**one.data(), "due": due,
            "once_done": switches.mark_line(found.name, one.id),
            "answer_with": (switches.rule_line(found.name, one.id)
                            if answered is None else None),
            "owed_by": None if owed is None else owed.by,
            "owes": None if owed is None else owed.what,
            "answered": answered, "step_how": switches.step_how(one, reading),
            "how_replaced": None if one.replaced is None else one.replaced.data()}


def switch_line(one: dict) -> str:
    """A switch in words: `switch N1, open: rounds:notices.timer`."""
    what = one["key"] if one["key"] is not None else one["what"]
    return f"switch {one['id']}, {one['state']}: {what}"


def _turned_line(one: dict, *, format_times: bool) -> str:
    mark = one["mark"]
    shown = times.moment if format_times else str
    how = (f"read {one['key']} = {mark.get('value')} on {mark.get('host')}"
           if mark.get("read") else f"record: {mark.get('record')}")
    return (f"turned {mark.get('turn')}: {how}   by: {mark.get('actor')}   at: "
            f"{shown(mark.get('at'))}")


def switch_facts(one: dict, *, format_times: bool = False) -> list[str]:
    """What is known of a switch beyond its line: where it was recorded, who needs
    it, its stage, how it is turned on (closed) or how its open step is done
    (`step_how`, none for a mark), the operator's answer or the command that records
    one, its newest mark, and, while it is open, when its step is due and the command
    that marks it: an off the core reads answered is only marked."""
    said = [waits.origin_line(one, format_times=format_times)]
    if one["state"] == switches.NOT_SWITCH:
        if one["key"] is not None and one["what"]:
            said.append(f"why: {one['what']}")
        return said
    is_open = one["state"] == switches.OPEN
    said.append(f"needs: {one['needs']}   stage: {one['stage'] or 'none'}")
    how = one.get("step_how") if is_open else one["how"]
    if how:
        said.append(f"how: {how}")
    if one["answer"] is not None and one.get("answered", one["answer"]) == one["answer"]:
        said.append(f"answer: {one['answer']} at the install"
                    if one["answered_by"] == "install"
                    else f"answer: {one['answer']} by ruling {one['answered_by']}")
    elif one.get("answered") is not None:
        said.append(f"answer: {one['answered']}, read from the core at the install")
    elif one["answer_with"] is not None:
        said.append(f"answer: none yet: {one['answer_with']}")
        if one.get("pick") is not None or one.get("needs") == switches.LEAD:
            said.append(switches.pick_said(one))
    if one["mark"] is not None:
        said.append(_turned_line(one, format_times=format_times))
    if not is_open:
        return said
    if one["due"] and one.get("owes") == switches.MARK_OWED:
        said.append(f"step due, answered {switches.OFF}; mark it: {one['once_done']}")
    elif one["due"]:
        said.append(f"step due, turns it {one['step']}: {one['once_done']}")
    elif one["stage"] is not None:
        said.append(f"step due once {one['stage']} is finished")
    else:
        said.append("step due once every stage of the plan is finished")
    return said


def replaced_line(one: dict) -> str | None:
    """The line under an open switch whose `how` a report changed: the earlier text
    and the report whose text stands; None for any other switch."""
    replaced = one.get("how_replaced")
    if not replaced:
        return None
    return f"how before: {replaced['before']}   replaced by: {replaced['report']}"


def _switch_lines(listed: list) -> list[str]:
    lines = [f"switches: {len(listed) or 'none'}"]
    for one in listed:
        lines.append(f"  {switch_line(one)}")
        lines += [f"    {line}" for line in switch_facts(one, format_times=True)]
        replaced = replaced_line(one)
        if replaced is not None:
            lines.append(f"    {replaced}")
    return lines


def _decisions(found: Shown) -> list:
    """Every decision of the round, in the order declared, open or ruled. An open one
    has `put`, whether it is put to the operator (`decisions.why_not`), `not_put`, why
    not, `open_as`, the line said under it (`decisions.open_line`), and `to_rule`, the
    command that records the operator's ruling, None once the round has ended and takes no
    ruling."""
    state = found.state
    held = decisions.of_round(state)
    why = {}
    if any(one.state == decisions.OPEN for one in held):
        # Read only here: a project's log, shown for its register, holds no decision.
        settings = own.load() if found.settings is None else found.settings
        why = decisions.why_not(state, str(own.round_setting(settings, found.project,
                                                             closing.RATIFY)))
    ended = state.ended is not None
    listed = []
    for one in held:
        more = {"to_rule": None}
        if one.state == decisions.OPEN:
            more = {"put": why[one.key] is None, "not_put": why[one.key],
                    "open_as": decisions.open_line(found.name, one.key,
                                                   weight=one.weight, why=why[one.key],
                                                   ended=ended),
                    "to_rule": None if ended else decisions.rule_line(found.name,
                                                                      one.key)}
        listed.append({**one.data(), **more})
    return listed


def decision_line(one: dict) -> str:
    """A decision in words: `decision B1.M1: major, forecloses, open: the text`."""
    weight = one["weight"] + (", forecloses" if one["forecloses"] else "")
    return f"decision {one['id']}: {weight}, {one['state']}: {one['text']}"


def decision_facts(one: dict, *, format_times: bool = False) -> list[str]:
    """What is known of a decision beyond its line: where it came from, and the
    operator's ruling, the lead's settlement, or whose it is and the command that
    records that."""
    at = times.moment(one["at"]) if format_times else one["at"]
    said = [f"from: {one['from']}   by: {one['by']}   at: {at}"]  # noqa: MX7 -- generated notes keep UTC ISO
    if one["ruling"] is not None:
        said.append(f"ruled: {one['chose']} by {one['ruling']}   record: "
                    f"{one['record']}")
    elif one["state"] == decisions.SETTLED:
        said.append(decisions.settled_line(one))
    else:
        said.append(one["open_as"])
    return said


def _decision_lines(listed: list) -> list[str]:
    lines = [f"decisions: {len(listed) or 'none'}"]
    for one in listed:
        lines.append(f"  {decision_line(one)}")
        lines += [f"    {line}" for line in decision_facts(one, format_times=True)]
    return lines


def _later(found: Shown) -> list[dict]:
    if found.register is None:
        return []
    now_s = time.time()
    return [{**later.data(one, found.project, now_s), "line": later.line(one, now_s)}
            for one in later.listing_of(found.register).of_round(found.name)]


def _later_lines(listed: list) -> list[str]:
    return ["put-off work:", *(f"  {one['line']}" for one in listed)] if listed else []


def _taken_in(found: Shown) -> list[dict]:
    """Ideas taken into this round or idea, listed as taken in rather than built."""
    return [{"idea": one.get("idea"), "record": one.get("record"),
             "description": one.get("description"), "said": one.get("said"),
             "by": one.get("actor"), "at": one.get("at")}
            for one in found.state.taken_in]


def _taken_in_lines(listed: list) -> list[str]:
    if not listed:
        return []
    lines = ["taken in (not built):"]
    for one in listed:
        desc = f"   {one['description']}" if one.get("description") else ""
        lines.append(f"  {one['idea']}   record {one['record']}{desc}")
    return lines


SECTIONS: tuple[Section, ...] = (
    Section("builds", _builds, _build_lines),
    Section("waits", _waits, _wait_lines),
    Section("later", _later, _later_lines),
    Section("taken_in", _taken_in, _taken_in_lines),
    Section("switches", _switches, _switch_lines),
    Section("decisions", _decisions, _decision_lines),
    Section("questions", _questions, _question_lines),
    Section("rulings", _rulings, _ruling_lines),
    Section("verdicts", _verdicts, verdict_lines),
    Section("repairs", _repairs, _repair_lines),
    Section("history", _history, _history_lines))


# -- the two forms -----------------------------------------------------------------------

def _head(found: Shown) -> dict:
    head = {"name": found.name, "project": found.project, "slug": found.slug,
            "folder": str(found.round_dir), "notice": found.notice}
    if found.unreadable is not None:
        error = found.unreadable
        return {**head, "unreadable": {"file": str(error.file), "line": error.line,
                                       "problem": error.problem, "reason": error.reason,
                                       "fix": error.fix}}
    state = found.state
    settings = own.load() if found.settings is None else found.settings
    seen = checking.seen_of(state, found.name, settings=settings, heads=found.heads)
    at = (None if state.status == states.IDEA else
          steps.current(state, name=found.name, on_closed=found.on_closed,
                        register=found.register, seen=seen))
    return {**head, "status": state.status, "idea": _idea(state),
            "ended": _ended(state, ratify=lambda: closing.ratify_of(settings,
                                                                     found.name)),
            "description": state.description,
            "lead": leads.of(state, found.project_lead),
            "parent": state.parent, "inherits": list(state.inherits),
            "flow": state.flow, "steps": state.steps,
            "checklist": _marks(state, found.project, settings),
            "broken": small_fixes.broken_of(state),
            "asked": small_fixes.asked_of(state),
            "step": None if at is None else at.data(),
            "close": (None if state.status != states.OPEN
                      else {"waits": list(closing.waits(
                          state, on_closed=found.on_closed,
                          ratify=closing.ratify_of(settings, found.name), seen=seen))}),
            "done_when": done_when.round_shown(state),
            "skips": _skips(state), "stages": _stages(state),
            "on_hold": _on_hold(found),
            "step_workers": [one.data() for one in step_workers.of_round(state)],
            "step_claims": workers.step_claims(state.history),
            "versions": _versions(state), "standing": str(versions.standing(state)),
            "trace": tracing.shown(state, found.register, others=found.others),
            "threads": _threads(state),
            "register_unreadable": (None if found.register_unreadable is None
                                    else found.register_unreadable.reason)}


def _idea(state: states.State) -> dict | None:
    """An idea's entry: whose it is, any `--for` round, any active put-off date, and
    its notes, oldest first; None for a round that is no idea."""
    if state.status != states.IDEA:
        return None
    put_off = None
    if state.later is not None and isinstance(state.later.get("until"), str):
        if time.time() < times.read_local(state.later["until"]):
            put_off = {"until": state.later["until"], "said": state.later.get("said"),
                       "record": state.later.get("record"),
                       "typed": state.later.get("typed") is True,
                       "by": state.later.get("actor"), "at": state.later.get("at")}
    return {"whose": state.idea,
            "for_round": state.for_round,
            "later": put_off,
            "notes": [{"said": one.get("said"), "record": one.get("record"),
                       "typed": one.get("typed") is True, "asked": one.get("asked"),
                       "so_far": one.get("so_far"), "next": one.get("next"),
                       "by": one.get("actor"), "at": one.get("at")}
                      for one in state.notes]}


def idea_lines(name: str, idea: Mapping) -> list[str]:
    """An idea's entry as lines: its newest note, how many came before, and its go."""
    notes = list(idea.get("notes") or ())
    lines = [f"idea: {idea.get('whose') or 'person'}'s, not started"]
    if idea.get("for_round"):
        lines.append(f"for round: {idea['for_round']}")
    put_off = idea.get("later")
    if isinstance(put_off, Mapping) and put_off.get("until"):
        lines.append(f"later: until {times.moment(put_off['until'])} "
                     f"(said: {put_off.get('said')})")
    if notes:
        newest = notes[-1]
        if newest.get("asked"):
            lines.append(f"asked: {newest['asked']}")
        typed = ", typed" if newest.get("typed") else ""
        lines.append(f"said: {newest.get('said')}   (record {newest.get('record')}"
                     f"{typed}, by {newest.get('by')} at "
                     f"{times.moment(newest.get('at'))})")
        if newest.get("so_far"):
            lines.append(f"so far: {newest['so_far']}")
        if newest.get("next"):
            lines.append(f"next to settle: {newest['next']}")
        if len(notes) > 1:
            lines.append(f"earlier notes: {len(notes) - 1}")
    lines.append(f"when the person says go: moxi rounds go {name} --said TEXT")
    return lines


def _marks(state: states.State, home: str, settings) -> dict | None:
    """The round's checklist marks and where they come from (`checklist.marks_of`);
    None when it made none, or when it has no marks and no project it is weighed
    against, a stage's repo included, has a checklist (`checklist.is_said`), as `next`
    says nothing then."""
    marks = checklist.marks_of(state)
    repos = [stage.repo for stage in state.stages if stage.repo is not None]
    if marks.source is None or not checklist.is_said(state, home, settings, repos=repos):
        return None
    return {"marked": list(marks.marked), "from": marks.source}


def marks_line(marks: dict) -> str:
    """The round's checklist marks as a line, with where they come from."""
    source = "the opening" if marks["from"] == "opening" else marks["from"]
    return f"{', '.join(marks['marked']) or 'none marked'} (from {source})"


def step_lines(step: dict | None) -> list[str]:
    """The step a round is at, in lines: the step with its state and the questions
    that make it due, then each thing it waits for with the command that meets it.
    Nothing for a round at no step."""
    if step is None:
        return []
    asked = f"   questions: {', '.join(step['questions'])}" if step["questions"] else ""
    lines = [f"step: {steps.said(step)}{asked}"]
    for wait in step["waits"]:
        lines += [f"  waits for: {wait['reason']}", f"    fix: {wait['fix']}"]
    return lines


def _stages(state: states.State) -> list[dict]:
    """The stages the round declared: what each builds on or the round it stands for,
    what it waits for, its slices, the design version that first carried it, and
    whether it is finished or left the plan, with the ids of its open switches
    (`still_off`) and each open install step (`install_steps`: its id and how)."""
    finished, left = questions.finished_stages(state), questions.left_stages(state)
    open_switches = switches.open_of(state)
    rows = []
    for stage in state.stages:
        of_stage = [one for one in open_switches if one.stage == stage.id]
        rows.append({"id": stage.id, "repo": stage.repo, "branch": stage.branch,
                     "round": stage.round, "after": list(stage.after),
                     "slices": [dict(piece) for piece in stage.slices], "why": stage.why,
                     "version": stage.version, "by": stage.actor, "at": stage.at,
                     "finished": stage.id in finished, "left": stage.id in left,
                     "still_off": [one.id for one in of_stage],
                     "install_steps": [{"id": one.id, "how": one.how}
                                       for one in of_stage
                                       if one.kind == switches.INSTALL]})
    return rows


def _on_hold(found: Shown) -> list[dict]:
    """Each parked stage, in the plan's order, as `Hold.data` with its `stage`, as the
    list gives them: a stage whose build finished waits for nothing and is left out,
    and a round that has ended shows none. With the project's log unreadable only a
    stage's own mark is known."""
    state = found.state
    if state.status != states.OPEN:
        return []
    rows = []
    for stage_id, _ in versions.stages(state):
        if parked.finished(state, stage_id):
            continue
        hold = parked.of(state, found.register, stage_id)
        if hold is not None:
            rows.append({"stage": stage_id, **hold.data()})
    return rows


def _install_phrase(steps: list) -> str:
    """The open install steps of a finished stage: `landed, not installed yet: N3
    (how: ...)`."""
    shown = ", ".join(f"{item['id']} (how: {item['how']})" if item.get("how")
                      else item["id"] for item in steps)
    return f"landed, not installed yet: {shown}"


def _finished_tail(one: dict) -> str:
    """What a finished stage adds: the install steps, then any other open switch,
    or `finished` when nothing is open."""
    steps = list(one.get("install_steps") or [])
    install_ids = {step["id"] for step in steps}
    parts = []
    if steps:
        parts.append(_install_phrase(steps))
    others = [switch_id for switch_id in one.get("still_off") or []
              if switch_id not in install_ids]
    if others:
        parts.append(f"landed, still off: {', '.join(others)}")
    if not parts:
        return "; finished"
    return "; " + "; ".join(parts)


def stage_line(one: dict) -> str:
    """A stage in a line: `B1: proj-a on rounds-core, after B2; 3 slices`. A finished
    stage with an open install step reads `landed, not installed yet: N3 (how: ...)`,
    with that step's id and how, until it closes. Any other open switch of a finished
    stage reads `landed, still off: N1, N2` until each is closed."""
    what = (f"the round {one['round']}" if one["round"] is not None else
            f"{one['repo']} on {one['branch']}")
    line = f"{one['id']}: {what}"
    if one["after"]:
        line += f", after {', '.join(one['after'])}"
    if one["slices"]:
        count = len(one["slices"])
        line += f"; {count} slice{'' if count == 1 else 's'}"
    if one["left"]:
        line += "; left the plan"
    elif one["finished"]:
        line += _finished_tail(one)
    return line


def _versions(state: states.State) -> list[dict]:
    """The design's frozen versions, oldest first: each one's number and digest (and
    the digest it was re-stamped with, None for none), who
    froze it and when, whether as a change of records only, what its trace check
    found, the ruling searches its block declared with the hits the freezing found
    (`searches`), and what it took away, which waits."""
    return [{"version": version.n, "digest": version.digest,
             "restamped": version.restamped, "by": version.actor,
             "at": version.at, "records_only": version.records_only,
             "record": version.record, "trace": version.trace,
             "searches": [dict(one) for one in version.searches],
             "pending": [_taken_away(one) for one in version.pending],
             # What of it would still change the record: the rest was applied by a
             # verdict or a ruling, or was overtaken.
             "outstanding": [_taken_away(one)
                             for one in versions.outstanding(state, version.n)]}
            for version in state.versions]


def _taken_away(one: states.Pending) -> dict:
    return {"what": one.what, "id": one.id, "gone": list(one.gone),
            "blocks": one.blocks if one.blocks is None else questions.stored(one.blocks),
            "said": versions.said(one)}


def _threads(state: states.State) -> list[dict]:
    """The lead's decisions on threads of the design's verification, oldest first:
    the thread, what was decided of it, the version of the design it was decided at,
    the pointer to why, and who recorded it and when."""
    return [{"n": one.n, "thread": one.thread, "decision": one.decision,
             "version": one.version, "record": one.record, "by": one.actor,
             "at": one.at} for one in state.threads]


def thread_line(one: dict, *, format_times: bool = False) -> str:
    """A decision on a thread in a line."""
    at = times.moment(one["at"]) if format_times else one["at"]
    return (f"thread {one['thread']}: {one['decision']} at v{one['version']}, "
            f"{at} by {one['by']}   record: {one['record']}")  # noqa: MX7 -- generated notes keep UTC ISO


def version_lines(listed: list[dict], standing: str | None = None,
                  threads: Sequence[dict] = (), trace: dict | None = None, *,
                  format_times: bool = False) -> list[str]:
    """The design's versions in lines: the newest with its digest, each version
    frozen as a change of records only with its pointer, the design's `standing`
    when one is given, what the check of the newest version's trace rows found
    (`trace`, as `tracing.shown` gives it) with the rows that are stale, the lead's
    decisions on `threads`, and what the newest version took away and still waits."""
    if not listed:
        return []
    shown = times.moment if format_times else str
    newest = listed[-1]
    restamped = newest.get("restamped")
    lines = [f"design: v{newest['version']}, frozen {shown(newest['at'])} by {newest['by']}, "
             + (f"sha256 {newest['digest']}" if restamped is None else
                f"sha256 {restamped} (re-stamped from {str(newest['digest'])[:12]})")]
    lines += [f"records only: v{one['version']}, {shown(one['at'])} by {one['by']}   "
              f"record: {one['record']}" for one in listed if one["records_only"]]
    if standing is not None:
        lines.append(f"standing: {standing}")
    lines += tracing.lines(trace)
    lines += [thread_line(one, format_times=format_times) for one in threads]
    lines += [f"pending in v{newest['version']}: {one['said']}"
              for one in newest["outstanding"]]
    return lines


def _skips(state: states.State) -> list[dict]:
    """The skips that stand, oldest first: the ruling, the step, its stage for a step
    of one stage, the pointer and when; a skip of the questions step with the
    questions it lets its stage past now, and the ones it listed and lets past no
    longer. A skip of a finish action is one of `finish` for its stage, with the
    `action`'s id; it skips that action, not the step."""
    listed = []
    for skip in skips.live(state):
        one = {"id": skip.id, "step": skip.step, "stage": skip.stage,
               "record": skip.record, "at": skip.at}
        if skip.step == skips.QUESTIONS:
            one.update(covers=list(skip.covers), let_go=list(skip.let_go))
        listed.append(one)
    for skip in skips.action_live(state):
        listed.append({"id": skip.id, "step": findings.FINISH, "stage": skip.stage,
                       "action": skip.action, "record": skip.record, "at": skip.at})
    return sorted(listed, key=lambda one: one["at"])


def skip_line(one: dict) -> str:
    """A skip that stands, in a line: `check for B2, by C3 (record comms:12)`, and
    for the questions step what it lets its stage past."""
    if "action" in one:
        return (f"the finish action {one['action']} for {one['stage']}, by {one['id']} "
                f"(record {one['record']})")
    line = f"{skips.said(one['step'], one['stage'])}, by {one['id']}"
    if "covers" in one:
        line += f", past {', '.join(one['covers']) or 'no question'}"
        if one["let_go"]:
            line += f" and no longer past {', '.join(one['let_go'])}"
    return f"{line} (record {one['record']})"


def _ended(state: states.State, *,
           ratify: Callable[[], str | None] = lambda: None) -> dict | None:
    """How the round ended, or None while it is open: the status it has since, whose
    act it was and the pointer it carried, who recorded it and when, where each
    question that was open or parked went, and the round's numbers as the event that
    ended it holds them, with the round's time and longest stretch with nothing
    logged computed from its log where the event holds neither, the steps due read
    under the setting `ratify` gives (`numbers.with_clocks`). `left_open` is each
    decision of a finished build it left open, with whether that setting puts it to
    the operator (`decisions.left_open`)."""
    end = state.ended
    if end is None:
        return None
    held = end.numbers
    setting = None
    if isinstance(held, Mapping) and not {"round_time_s", "longest_gap"} <= set(held):
        setting = ratify()
        held = numbers.with_clocks(state, held, ratify=setting)
    left = ()
    if any(one.state == decisions.OPEN for one in decisions.reached(state)):
        left = decisions.left_open(state, ratify() if setting is None else setting)
    data = {"how": end.how, "by": end.by, "record": end.record, "actor": end.actor,
            "at": end.at, "questions": dict(end.questions), "numbers": held,
            "left_open": list(left)}
    if end.taken_into is not None:
        data["taken_into"] = end.taken_into
    return data


def ended_line(ended: dict, *, format_times: bool = False) -> str:
    """How a round ended, in a line: `closed at <time>`, or `dropped by operator at
    <time>, record <pointer>` and where its questions went."""
    at = times.moment(ended["at"]) if format_times else ended["at"]
    if ended["how"] == states.CLOSED:
        # Closing is nobody's act and carries no pointer.
        return f"{ended['how']} at {at}"  # noqa: MX7 -- generated notes keep UTC ISO
    went = ", ".join(f"{one} {'withdrawn' if where == 'withdrawn' else 'to ' + where}"
                     for one, where in ended["questions"].items())
    into = f", taken into {ended['taken_into']}" if ended.get("taken_into") else ""
    return (f"{ended['how']} by {ended['by']} at {at}, record "  # noqa: MX7 -- generated notes keep UTC ISO
            f"{ended['record']}{into}{f'; questions: {went}' if went else ''}")


def lead_line(lead: dict | None, name: str) -> str:
    """A round's lead, as `leads.of` gives it, in a line: `lead: NAME`; for a round
    that reads its project's lead, `lead: NAME (the project's; ...)` with the command
    that records the round's own; `lead: none` with neither."""
    if lead is None:
        return "lead: none"
    if lead["from"] == leads.PROJECT:
        return (f"lead: {lead['name']} (the project's; moxi rounds mark {name} --lead "
                "NAME records the round's own)")
    return f"lead: {lead['name']}"


def data(found: Shown) -> dict:
    """The round as data: what `as_text` writes, for a program to read."""
    if found.unreadable is not None:
        return _head(found)
    shown_as = {**_head(found), "builder_queue_unread": None,
                **{section.key: section.data(found) for section in SECTIONS}}
    if found.reads_queues:
        _with_queues(found, shown_as)
    return shown_as


def as_json(found: Shown) -> str:
    """The round as JSON text, ending in a line break."""
    return json.dumps(data(found), indent=2, ensure_ascii=False) + "\n"


def as_text(found: Shown) -> str:
    """The round as lines, ending in a line break."""
    shown_as = data(found)
    if found.unreadable is not None:
        lines = [f"round {found.name}   unreadable", f"folder: {found.round_dir}",
                 found.unreadable.reason]
        if found.unreadable.fix:
            lines.append(f"  fix: {found.unreadable.fix}")
        if found.notice is not None:
            lines.append(found.notice)
        return "\n".join(lines) + "\n"
    steps = ", ".join(str(step.get("step")) for step in shown_as["steps"]) or "no steps"
    if shown_as["idea"] is not None:
        lines = [f"round {found.name}   {shown_as['status']}",
                 f"description: {shown_as['description']}",
                 lead_line(shown_as["lead"], found.name), f"folder: {found.round_dir}",
                 *idea_lines(found.name, shown_as["idea"])]
    else:
        lines = [f"round {found.name}   {shown_as['status']}   flow {shown_as['flow']} "
                 f"({steps})",
                 f"description: {shown_as['description']}",
                 lead_line(shown_as["lead"], found.name), f"folder: {found.round_dir}"]
    lines += step_lines(shown_as["step"])
    if shown_as["close"] is not None:
        lines.append(closing.said(shown_as["close"]["waits"]))
    if shown_as["done_when"] is not None:
        lines.append(done_when.shown_line(shown_as["done_when"]))
    lines += [f"skipped: {skip_line(one)}" for one in shown_as["skips"]]
    lines += version_lines(shown_as["versions"], shown_as["standing"],
                           shown_as["threads"], shown_as["trace"], format_times=True)
    lines += [f"stage {stage_line(one)}" for one in shown_as["stages"]]
    if shown_as["on_hold"]:
        lines.append(f"{parked.WORDS}: {parked.listed_said(shown_as['on_hold'])}")
    lines += [f"step worker {step_worker_line(one)}"
              for one in shown_as["step_workers"]]
    lines += [f"step claim {step_claim_line(one, format_times=True)}"
              for one in shown_as["step_claims"]]
    if shown_as["parent"] is not None:
        lines.append(f"parent: {shown_as['parent']}")
    if shown_as["inherits"]:
        lines.append(f"inherits: {', '.join(shown_as['inherits'])}")
    if shown_as["checklist"] is not None:
        lines.append(f"checklist: {marks_line(shown_as['checklist'])}")
    if shown_as["broken"] is not None:
        lines.append(small_fixes.broken_line(shown_as["broken"]))
    if shown_as["asked"] is not None:
        lines.append(small_fixes.asked_line(shown_as["asked"]))
    if shown_as["ended"] is not None:
        lines.append(f"ended: {ended_line(shown_as['ended'], format_times=True)}")
        lines += [f"  {decisions.left_open_line(one)}"
                  for one in shown_as["ended"]["left_open"]]
        if shown_as["ended"]["numbers"] is not None:
            lines += ["numbers:", *(f"  {line}" for line in
                                    numbers.lines(shown_as["ended"]["numbers"]))]
    if found.notice is not None:
        lines.append(found.notice)
    if found.register_unreadable is not None:
        lines.append("the project's log cannot be read, so its standing rulings and "
                     f"the round's trace cannot be checked: "
                     f"{found.register_unreadable.reason}")
    for section in SECTIONS:
        body = section.lines(shown_as[section.key])
        if body:
            lines += ["", *body]
        unread = shown_as["builder_queue_unread"]
        if (section.key == "builds" and unread is not None
                and unread != queue_read.NOT_INSTALLED_WORDS):
            lines.append(f"builder queue: not read ({unread})")
    return "\n".join(lines) + "\n"


__all__ = ["ci_line", "HISTORY_WORDS", "idea_lines", "Shown", "Section", "SECTIONS", "show", "data", "as_json", "as_text",
           "ended_line", "lead_line", "agent_words", "worker_lines", "step_claim_line", "skip_line", "marks_line", "stage_line", "build_line", "placed_line", "queued_line", "step_worker_line", "build_verdict_line",
           "finding_line", "drift_line", "step_lines", "version_lines", "thread_line",
           "verdict_lines", "history_of", "repair_of", "repair_line", "check_run",
           "check_request", "check_request_line",
           "check_places_left", "check_unfinished", "check_unfinished_line",
           "ci_read", "build_verdict", "command_steps", "finish_actions_of", "kept_of",
           "kept_line", "job_line", "level_lines", "level_shown", "merge_queue_line"]
