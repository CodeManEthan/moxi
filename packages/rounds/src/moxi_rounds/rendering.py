"""The generated files: what the logs say, written out as markdown for people and
agents to read beside the logs.

    <rounds folder>/<slug>/round-note.md   one round: its lead, the flow it follows
                                           now, the skips that stand, its design's newest
                                           version and standing, the lead's
                                           decisions on threads, its stages, its
                                           builds with their state, its waiting
                                           items and switches, its decisions, its
                                           questions by state, its rulings, the
                                           verdicts of its design and its history
    <rounds folder>/<slug>/retro.md        one round that has ended: its numbers, as
                                           the event that ended it holds them
    <rounds folder>/rulings.md             the project's register: its standing rulings
    <rounds folder>/questions.md           the questions on the project's own list

Each file is made whole after every write to the log it is made from (`on_append`,
after the append lock is released): the note, and once the round has ended its
numbers, after a write to its round, the two project files after a write to the
project's log. It is written, in one step, only when its text differs from the file on
disk: a file that holds it already is left as it is, untouched. Nothing else reads one
back. One render reads each repo's branch heads once (`gitreads.Snapshots`), however
many open builds the note shows.

A file is made from its logs alone, and a note also from its project's lead as the
projects record names it then, so a hand edit is lost at the next write, and the same
logs give the same bytes: the only date in a file is that of the log's newest event. Someone's own notes on a round go in any other file of its folder, which nothing
here touches.

A file that can't be written leaves the record as it is; the next write to the log
writes the file again.

A render reads its logs without their append locks, so it can meet a last line another
writer is still writing. It reads the log again, a few times a lock's poll apart; while
the line stays unfinished and a writer holds the log's lock, the note is made from the
lines before it, and that writer renders again once its line is whole. A log cut short
with no writer at work is unreadable, and said so as any other.

What a file lists is what `showing` gives for the same state: the questions each with
who asked it and when, the rulings each with its pointer, the operator's words kept
with it, the question or decision it answers with the option it chose, what it
replaces or takes back, and its tags. A finished stage with an open install step is
read in the flow as landed, not installed yet, with the step's id and how, the same line
`showing.stage_line` gives `show`. A finished stage with any other open switch stays
landed, still off.

**The register.** `rulings.md` holds the rulings of substance: the ones that say what is
built. An act on the process (a parking, a withdrawal, a move or a taking back)
changes a record and is no entry; an entry that was taken back names the
ruling that did it. An entry that was replaced or taken back stays, marked.

**A later kind of record** (a stage, a build, a waiting item) joins the note as a row
of `PARTS`: its heading and the lines it gives from the round as `showing.data` has it,
so the record is first a row of `showing.SECTIONS`. What a round is doing now, its
current step, is among the lines of `_flow`.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from moxi import files

from . import questions as asked
from . import answering, closing, folders, leads, log, ruling, showing
from . import numbers as counted
from . import state as states
from .errors import NoLog, RoundsError, UnfencedTest
from .gitreads import Snapshots

#: The names of the four files.
NOTE_FILE = "round-note.md"
RETRO_FILE = "retro.md"
RULINGS_FILE = "rulings.md"
QUESTIONS_FILE = "questions.md"

#: The order the states of a question are listed in.
_STATES = (asked.OPEN, asked.PARKED, asked.LEFT, asked.RULED, asked.WITHDRAWN,
           asked.MOVED)

#: A header value that reads as itself with no quotes around it.
_PLAIN = re.compile(r"[A-Za-z][A-Za-z0-9._-]*")
_NOT_TEXT = frozenset({"true", "false", "null", "yes", "no", "on", "off", "y", "n"})

Closed = Callable[[str], bool]


@dataclass(frozen=True)
class Part:
    """One part of a round's note: its heading, and the lines under it, made from the
    round as `showing.data` gives it."""

    title: str
    lines: Callable[[dict], list[str]]


# -- the write path's callback -----------------------------------------------------------

def on_append(written, *, wait_s: float | None = None, env=None) -> None:
    """Write the generated files of the logs a write just touched. Each group reads
    its logs after taking its render lock. It appends to no log.

    Each file and group is tried whatever became of the one before it; the first
    failure is raised once all were tried."""
    # Imported here: the write path imports this module only when it renders.
    from . import write

    where = written.where
    rounds_dir = Path(where.rounds_dir)
    wrote_project = len(written.project_events) > len(written.view.project_events)
    if wait_s is None:
        wait_s = write.WAIT_S
    failed = []

    heads = Snapshots()

    def put(path: Path, text: Callable[[], str]) -> Callable[[], None]:
        return lambda: _put(path, text())

    def run(work: Iterable[Callable[[], None]]) -> None:
        for step in work:
            try:
                step()
            except UnfencedTest:
                raise
            except Exception as exc:
                failed.append(exc)

    if where.slug is not None:
        try:
            with write._render_lock(
                    write.round_render_lock(where.project, where.slug, env), wait_s):
                round_log = log.round_log(rounds_dir / where.slug)
                try:
                    round_events = _read_log(
                        round_log, log.parse_round,
                        write.round_lock(where.project, where.slug, env))
                except NoLog:
                    round_events = None
                if round_events is not None:
                    try:
                        project_events = _read_log(
                            where.project_log, log.parse,
                            write.project_lock(where.project, env))
                    except NoLog:
                        project_events = []
                    work = [put(rounds_dir / where.slug / NOTE_FILE, lambda: note(
                        where.project, where.slug, round_events, project_events,
                        heads=heads, **_project_lead(where.project)))]
                    if any(one.get("type") in _ENDINGS for one in round_events):
                        work.append(lambda: _put_retro(
                            rounds_dir / where.slug, where.project, where.slug,
                            round_events))
                    run(work)
        except UnfencedTest:
            raise
        except Exception as exc:
            failed.append(exc)

    # A round's verb that only read the project's log leaves its files for whoever
    # writes that log. A project with no log has no files.
    if where.slug is None or wrote_project:
        try:
            with write._render_lock(write.project_render_lock(where.project, env), wait_s):
                try:
                    project_events = _read_log(where.project_log, log.parse,
                                               write.project_lock(where.project, env))
                except NoLog:
                    project_events = []
                if project_events:
                    run([
                        put(rounds_dir / RULINGS_FILE, lambda: rulings(
                            where.project, project_events)),
                        put(rounds_dir / QUESTIONS_FILE, lambda: questions(
                            where.project, project_events)),
                    ])
        except UnfencedTest:
            raise
        except Exception as exc:
            failed.append(exc)
    if failed:
        raise failed[0]


#: How many times a render reads a log whose last line is unfinished, `files.POLL`
#: apart, before it asks whether a writer holds the log's lock.
_TRIES = 5


def _put(path: Path, text: str) -> None:
    """Write `text` to the generated file `path`, in one step, unless the file holds it
    already: then it is left as it is, its time and inode with it."""
    data = text.encode("utf-8")
    try:
        if path.read_bytes() == data:
            return
    except OSError:
        pass
    # For people and agents to read, so not private as a log is.
    files.atomic_write(path, data, mode=0o644)


def _read_log(path: Path, parse: Callable[[Path, bytes], list[dict]],
              lock: Path) -> list[dict]:
    """The events of the log `path` as `parse` gives them, read without its append lock
    `lock`. Raises `NoLog` when no file is there.

    A last line with no newline is an append in progress, or one a writer left cut
    short when it died. It is read again `_TRIES` times. While it stays unfinished and
    a writer holds `lock`, the lines before it are the log: that writer renders again
    once its line is whole. With `lock` free, the log is read once more under it, and
    a line still cut short raises `Unreadable` as `parse` says it."""
    for _ in range(_TRIES):
        data = _log_bytes(path)
        if not _cut_short(data):
            return parse(path, data)
        time.sleep(files.POLL)
    probe = files.lock(lock, timeout_s=0)
    try:
        probe.__enter__()
    except (files.LockTimeout, RuntimeError):
        # A writer holds it: another process, or another thread of this one, which the
        # lock refuses outright.
        data = _log_bytes(path)
        whole = data[:data.rfind(b"\n") + 1]
        if not whole:
            raise NoLog(path) from None
        return parse(path, whole)
    try:
        return parse(path, _log_bytes(path))
    finally:
        probe.__exit__(None, None, None)


def _log_bytes(path: Path) -> bytes:
    try:
        return Path(path).read_bytes()
    except FileNotFoundError:
        raise NoLog(path) from None


def _cut_short(data: bytes) -> bool:
    return bool(data) and not data.endswith(b"\n")


# -- a round's note ----------------------------------------------------------------------

def note(project: str, slug: str, events: Iterable[dict],
         project_events: Iterable[dict] = (), *, on_closed: Closed | None = None,
         project_lead: str | None = None, lead_unknown: str | None = None,
         heads: Snapshots | None = None) -> str:
    """The note of the round `<project>/<slug>`, as text: `events` is its whole log and
    `project_events` its project's.
    `on_closed` answers whether a round, by name, is closed, for a parked question that
    waits for one; the logs answer when it is left out. `project_lead` is the lead the
    project's record names, which a round with no lead of its own reads, and
    `lead_unknown` why that can't be read, when it can't. `heads` gives each repo's
    branch heads to the reads of its open builds, read once per repo here when left
    out."""
    found = _read(project, events, project_events, on_closed, slug=slug,
                  project_lead=project_lead, heads=Snapshots() if heads is None else heads)
    shown_as = showing.data(found)
    lines = [*_header("round-note", project, shown_as["description"],
                      ["round", slug], shown_as["history"],
                      round=slug, status=shown_as["status"]),
             f"Generated by moxi rounds from the log of the round {found.name}, and "
             "written again whole after every write to the round. Edits to this file "
             "are lost: write your own notes on the round in another file of this "
             "folder.",
             "", f"# {found.name}", "", *_lines(shown_as["description"]), "",
             f"- status: {shown_as['status']}", _lead(shown_as["lead"], lead_unknown)]
    if shown_as["parent"] is not None:
        lines.append(f"- parent: {shown_as['parent']}")
    if shown_as["ended"] is not None:
        lines.append(f"- ended: {showing.ended_line(shown_as['ended'])}")
    for part in PARTS:
        lines += ["", f"## {part.title}", "", *part.lines(shown_as)]
    return "\n".join(lines) + "\n"


def _project_lead(project: str) -> dict:
    """What `note` is given of the lead the record of `project` names: the lead, or
    why the projects list can't say. A note is written either way."""
    try:
        return {"project_lead": folders.lead(project)}
    except RoundsError as exc:
        return {"lead_unknown": exc.reason}


def _lead(lead: dict | None, unknown: str | None = None) -> str:
    """The note's line of the round's lead: its own, or its project's, said so, or
    with neither why the project's is not known when it is not."""
    if lead is None:
        return "- lead: none" if unknown is None else f"- lead: not known ({unknown})"
    if lead["from"] == leads.PROJECT:
        return f"- lead: {lead['name']} (the project's)"
    return f"- lead: {lead['name']}"


def _flow(shown_as: dict) -> list[str]:
    steps = ", ".join(str(step.get("step")) for step in shown_as["steps"]) or "no steps"
    lines = [f"{shown_as['flow']}: {steps}"]
    at = showing.step_lines(shown_as["step"])
    if at:
        lines.append("")
    for line in at:
        lines += _item(line.strip())
    if shown_as["close"] is not None:
        lines += [*([] if at else [""]), *_item(closing.said(shown_as["close"]["waits"]))]
    if shown_as["inherits"]:
        lines += ["", *_item("starts from the standing rulings "
                             f"{', '.join(shown_as['inherits'])}")]
    if shown_as["checklist"] is not None:
        lines += ["", *_item("checklist marks: "
                             f"{showing.marks_line(shown_as['checklist'])}")]
    if shown_as["skips"]:
        lines.append("")
    for one in shown_as["skips"]:
        lines += _item(f"skipped: {showing.skip_line(one)}")
    planned = [*showing.version_lines(shown_as["versions"], shown_as["standing"],
                                     shown_as["threads"], shown_as["trace"]),
               *(f"stage {showing.stage_line(one)}" for one in shown_as["stages"]),
               *(f"step worker {showing.step_worker_line(one)}"
                 for one in shown_as.get("step_workers", ())),
               *(f"step claim {showing.step_claim_line(one)}"
                 for one in shown_as.get("step_claims", ()))]
    if planned:
        lines.append("")
    for line in planned:
        lines += _item(line)
    return lines


def _questions(shown_as: dict) -> list[str]:
    return _questions_by_state(shown_as["questions"], "###")


def _questions_by_state(listed: list, heading: str) -> list[str]:
    """Questions as `showing` gives them, under a heading for each state that has
    one."""
    found = [*_STATES, *dict.fromkeys(
        one["state"] for one in listed if one["state"] not in _STATES)]
    groups = {state: [one for one in listed if one["state"] == state]
              for state in found}
    lines = [", ".join(f"{len(group)} {asked.called(state)}"
                       for state, group in groups.items() if group) or "No question."]
    for state, group in groups.items():
        if not group:
            continue
        lines += ["", f"{heading} {asked.called(state).capitalize()}", ""]
        for one in group:
            lines += _item(f"{one['id']}: {one['text']}")
            said = [f"from: {one['from']}", f"blocks: {_listed(one['blocks'])}",
                    f"by: {asked.asker(one['by'], one.get('builder'))}",
                    f"at: {one['at']}"]  # noqa: MX7 -- a stamp in a generated record file, kept UTC ISO, ruled
            if "left_as" in one:
                said.append(f"reads as {one['left_as']}, and the round has ended")
            if "recorded" in one:
                said.append(f"recorded as {one['recorded']} until {one.get('until')}, "  # noqa: MX7 -- a stamp in a generated record file, kept UTC ISO, ruled
                            "which has come")
            elif "until" in one:
                said.append(f"until: {one['until']}")  # noqa: MX7 -- a stamp in a generated record file, kept UTC ISO, ruled
            said += [f"{called}: {one[key]}" for key, called in (
                ("ruling", "ruling"), ("chose", "chose"), ("record", "record"),
                ("moved_from", "moved from"), ("moved_to", "moved to")) if key in one]
            if "held" in one:
                said.append(f"held up there: {_listed(one['held'])}")
            said += [f"option {option['key']}: {option['text']}"
                     for option in one.get("options", ())]
            if "retired" in one:
                said.append(f"retired: {', '.join(one['retired'])}")
            if "tags" in one:
                said.append(f"tags: {', '.join(one['tags'])}")
            for line in said:
                lines += _item(line, indent="  ")
    return lines


def _rulings(shown_as: dict) -> list[str]:
    listed = shown_as["rulings"]
    if not listed:
        return ["No ruling."]
    lines = []
    for one in listed:
        said = one["rules"] if one["text"] is None else one["text"]
        lines += _item(f"{one['id']}: {said}")
        for line in [*answering.lines(one["said"], one["answers"],
                                      said_from=one.get("said_from"),
                                      widens=one.get("widens", ())),
                     *_ruling_facts(one, kind=True)]:
            lines += _item(line, indent="  ")
    return lines


def _ruling_facts(one: dict, *, kind: bool) -> list[str]:
    """What is said of one ruling under its sentence: its pointer, who recorded it and
    when, what it rules, replaces and takes back, what replaced it or took it back,
    why, and its tags when it carries some."""
    said = [f"record: {one['record']}"]
    if kind:
        said.append(f"kind: {one['kind']}")
    said += [f"by: {one['by']}", f"at: {one['at']}"]  # noqa: MX7 -- a stamp in a generated record file, kept UTC ISO, ruled
    said += [f"{called}: {_listed(one[key])}" for key, called in (
        ("rules", "rules"), ("chose", "chose"), ("stages", "stages"),
        ("scope", "scope"), ("supersedes", "replaces"), ("revokes", "takes back"),
        ("replaced_by", "replaced by"), ("revoked_by", "taken back by"))
        if one.get(key) is not None]
    if one["reason"] is not None:
        said.append(f"reason: {one['reason']}")
    if one.get("tags"):
        said.append(f"tags: {', '.join(one['tags'])}")
    return said


def _verdicts(shown_as: dict) -> list[str]:
    listed = shown_as["verdicts"]
    if not listed:
        return ["No verdict."]
    lines = []
    for one in listed:
        lines += _item(f"{one['verdict']} for v{one['version']}: {one['pass']} pass "
                       f"by {one['by']}, model {one['model']}")
        said = [f"report: {one['report']}", f"sha256: {one['sha256']}",
                f"recorded: {one['at']} by {one['recorded_by']}"]  # noqa: MX7 -- a stamp in a generated record file, kept UTC ISO, ruled
        if one["flags"]:
            said.append(f"flags: {', '.join(one['flags'])}")
        said += [f"finding {finding.get('id')}: {finding.get('severity')}, "
                 f"{finding.get('state')}: {finding.get('text')}"
                 for finding in one["findings"]]
        said += [f"applied: {taken['said']}" for taken in one["applied"]]
        said += [f"not applied: {taken['said']}: {taken['why']}"
                 for taken in one["not_applied"]]
        for line in said:
            lines += _item(line, indent="  ")
    return lines


def _history(shown_as: dict) -> list[str]:
    events = shown_as["history"]
    lines = [f"{len(events)} event{'' if len(events) == 1 else 's'}, oldest first.", ""]
    for event in events:
        of = showing.history_of(event)
        named = f" {of}" if of else ""
        lines.append(f"{event.get('n')}. {event.get('at')} {event.get('actor')} "  # noqa: MX7 -- a stamp in a generated record file, kept UTC ISO, ruled
                     f"{event.get('type')}{named}")
    return lines


def _repairs(shown_as: dict) -> list[str]:
    listed = shown_as["repairs"]
    if not listed:
        return ["No repair."]
    lines = []
    for one in listed:
        lines += _item(f"{showing.repair_line(one)}, {one['at']} by {one['actor']}")  # noqa: MX7 -- a stamp in a generated record file, kept UTC ISO, ruled
    return lines


def _builds(shown_as: dict) -> list[str]:
    # A build's folders and host are this machine's, and a file names no machine.
    listed = shown_as["builds"]
    if not listed:
        return ["No build."]
    lines = []
    for one in listed:
        lines += _item(showing.build_line(one))
        said = [f"commissioned: {one['at']}"]  # noqa: MX7 -- a stamp in a generated record file, kept UTC ISO, ruled
        if one.get("queued"):
            said.append(showing.queued_line(one))
        if one["record"] is not None:
            said.append(f"go: {one['record']}")
        said += [showing.check_line(run) for run in [one.get("check"),
                                                     *one.get("step_runs", ())]
                 if run is not None]
        if one.get("ci") is not None:
            said.append(showing.ci_line(one["ci"]))
        if one.get("verdict") is not None:
            said.append(showing.build_verdict_line(one["verdict"]))
        if one.get("drift") is not None:
            said.append(showing.drift_line(one["stage"], one["drift"]))
        said += [showing.finish_action_line(action) for action in one.get("finish", ())]
        said += [showing.finding_line(finding) for finding in one.get("findings", ())]
        if one["ended"] is None:
            said += showing.briefs_lines(one)
        for line in said:
            lines += _item(line, indent="  ")
    return lines


def _waits(shown_as: dict) -> list[str]:
    listed = shown_as["waits"]
    if not listed:
        return ["No waiting item."]
    lines = []
    for one in listed:
        lines += _item(showing.wait_line(one))
        for line in showing.wait_facts(one):
            lines += _item(line, indent="  ")
    return lines


def _switches(shown_as: dict) -> list[str]:
    listed = shown_as["switches"]
    if not listed:
        return ["No switch."]
    lines = []
    for one in listed:
        lines += _item(showing.switch_line(one))
        for line in showing.switch_facts(one):
            lines += _item(line, indent="  ")
    return lines


def _decisions(shown_as: dict) -> list[str]:
    listed = shown_as["decisions"]
    if not listed:
        return ["No decision."]
    lines = []
    for one in listed:
        lines += _item(showing.decision_line(one))
        for line in showing.decision_facts(one):
            lines += _item(line, indent="  ")
    return lines


#: The parts of a round's note, in the order they are written.
PARTS: tuple[Part, ...] = (
    Part("Flow", _flow),
    Part("Builds", _builds),
    Part("Waiting items", _waits),
    Part("Switches", _switches),
    Part("Decisions", _decisions),
    Part("Questions", _questions),
    Part("Rulings", _rulings),
    Part("Verdicts", _verdicts),
    Part("Repairs", _repairs),
    Part("History", _history))


# -- a round's numbers -------------------------------------------------------------------

#: The events that can end a round, so hold its numbers.
_ENDINGS = ("round.closed", "round.dropped")


def retro(project: str, slug: str, events: Iterable[dict]) -> str | None:
    """The numbers of the round `<project>/<slug>` as text, as the event that ended it
    holds them; `events` is its whole log. None while the round is open, and for an
    ending event that holds no numbers."""
    folded = states.fold(events)
    end = folded.ended
    if end is None or end.numbers is None:
        return None
    name = f"{project}/{slug}"
    ended = {"how": end.how, "by": end.by, "record": end.record, "at": end.at,
             "questions": dict(end.questions)}
    lines = [*_header("retro", project, folded.description, ["retro", slug],
                      folded.history, round=slug, status=folded.status),
             f"Generated by moxi rounds from the event that ended the round {name}, "
             "and written again whole after every write to the round. Edits to this "
             "file are lost: write the retrospective in a report of its own.",
             "", f"# Numbers of {name}", "", *_lines(folded.description), "",
             *_item(f"ended: {showing.ended_line(ended)}"), "", "## Numbers", ""]
    for line in counted.lines(end.numbers):
        lines += _item(line)
    return "\n".join(lines) + "\n"


def _put_retro(round_dir: Path, project: str, slug: str, events: Iterable[dict]) -> None:
    text = retro(project, slug, events)
    if text is not None:
        _put(round_dir / RETRO_FILE, text)


# -- a project's two files ---------------------------------------------------------------

def rulings(project: str, project_events: Iterable[dict]) -> str:
    """The register of `project`, as text: every ruling of substance its log holds,
    oldest first, one that was replaced or taken back marked with the ruling that did
    it."""
    found = _read(project, project_events, project_events, None)
    shown_as = showing.data(found)
    entries = []
    for one, recorded in zip(shown_as["rulings"], found.state.rulings, strict=True):
        if one["kind"] == ruling.SUBSTANCE:
            entries.append({**one, "scope": _scope(recorded.scope)})
    stand = [one for one in entries
             if one["replaced_by"] is None and one["revoked_by"] is None]
    count = (f"{len(entries)} entr{'y' if len(entries) == 1 else 'ies'}, "
             f"{len(stand)} standing" if entries else "No entry.")
    lines = [*_header("rulings", project, f"The standing rulings of {project}",
                      ["rulings"], shown_as["history"]),
             f"Generated by moxi rounds from the log of the project {project}, and "
             "written again whole after every write to it. Edits to this file are "
             "lost.",
             "", f"# Rulings of {project}", "", count]
    for one in entries:
        marks = [f"{called} {one[key]}" for key, called in (
            ("replaced_by", "replaced by"), ("revoked_by", "taken back by"))
            if one[key] is not None]
        lines += ["", f"## {one['id']}{f' ({marks[0]})' if marks else ''}", "",
                  *_lines(one["rules"] if one["text"] is None else one["text"]), ""]
        for line in answering.lines(one["said"], one["answers"],
                                    said_from=one.get("said_from"),
                                    widens=one.get("widens", ())):
            lines += _item(line)
        if one["answers"] is not None:
            # The question it answers is named on its own line.
            one = {**one, "rules": None}
        # What replaced it or took it back is in its heading.
        for line in _ruling_facts({**one, "replaced_by": None, "revoked_by": None},
                                  kind=False):
            lines += _item(line)
    return "\n".join(lines) + "\n"


def questions(project: str, project_events: Iterable[dict], *,
              on_closed: Closed | None = None) -> str:
    """The questions on the list of `project`, as text, by state, each with who asked
    it and when. `on_closed` is as `note` takes it."""
    found = _read(project, project_events, project_events, on_closed)
    shown_as = showing.data(found)
    lines = [*_header("questions", project,
                      f"The questions on the list of {project}, by state",
                      ["questions"], shown_as["history"]),
             f"Generated by moxi rounds from the log of the project {project}, and "
             "written again whole after every write to it. Edits to this file are "
             "lost.",
             "", f"# Questions of {project}", "",
             *_questions_by_state(shown_as["questions"], "##")]
    return "\n".join(lines) + "\n"


# -- shared ------------------------------------------------------------------------------

def _read(project: str, events: Iterable[dict], project_events: Iterable[dict],
          on_closed: Closed | None, *, slug: str | None = None,
          project_lead: str | None = None,
          heads: Snapshots | None = None) -> showing.Shown:
    """The logs as `showing` reads a round, so a file lists what `show` shows. A
    project's own log is read as a round with no slug. No folder is named: a file
    says nothing of the machine it was written on."""
    return showing.Shown(
        name=project if slug is None else f"{project}/{slug}", project=project,
        slug=slug or "", round_dir=Path(),
        state=states.fold(events), register=states.fold(project_events),
        on_closed=asked.is_closed if on_closed is None else on_closed,
        project_lead=project_lead, heads=heads)


def _header(kind: str, project: str, description: str | None, tags: list[str],
            history: list[dict], **more: str | None) -> list[str]:
    """The file's header block and the empty line after it. `updated` is the date of
    the log's newest event, so the same log gives the same header."""
    newest = str(history[-1].get("at") or "") if history else ""
    fields = {"type": kind, "project": _plain(project),
              **{key: _plain(str(value)) for key, value in more.items()},
              "description": json.dumps(description or "", ensure_ascii=False),
              "tags": f"[{', '.join(_plain(tag) for tag in tags)}]",
              "updated": newest[:10]}
    return ["---", *(f"{key}: {value}" for key, value in fields.items()), "---", ""]


def _plain(value: str) -> str:
    if _PLAIN.fullmatch(value) and value.lower() not in _NOT_TEXT:
        return value
    return json.dumps(value, ensure_ascii=False)


def _lines(text: str | None) -> list[str]:
    return str(text).splitlines() or [""]


def _item(text: str, indent: str = "") -> list[str]:
    """`text` as one item of a list; a line break in it stays inside the item."""
    first, *rest = _lines(text)
    return [f"{indent}- {first}", *(f"{indent}  {line}" for line in rest)]


def _listed(value) -> str:
    return ",".join(str(one) for one in value) if isinstance(value, list) else str(value)


def _scope(scope: Iterable[dict]) -> list[str] | None:
    """A register entry's scope as it is typed: each repo, with its path when it has
    one. None for an entry that names none."""
    return [f"{one.get('repo')}:{one['path']}" if one.get("path")
            else str(one.get("repo")) for one in scope] or None


__all__ = ["NOTE_FILE", "RETRO_FILE", "RULINGS_FILE", "QUESTIONS_FILE", "Part", "PARTS",
           "on_append", "note", "retro", "rulings", "questions"]
