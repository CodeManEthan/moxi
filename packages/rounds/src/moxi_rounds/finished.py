"""A round's finished line: the one sentence that tells the operator what they can use
once the round's work has landed and is installed.

**The sentence.** One line of at most `MOST` characters saying what the operator can do
and where, or the single word `QUIET` for a round that changes nothing they use
(`problem`). It comes from the first of three sources that is there: `--finished-line`
on `moxi rounds commission`; the line recorded for the round with `moxi rounds finished
ROUND --line TEXT`, from the round's opening on and also after it ended; and
`finished_line` in the data block of the newest frozen design version (`designed`). A
design frozen without the field stays valid.

**The record.** Each sentence that counts is one `finished.line` event of the round's
log: the `line`, who gave it (`by`), and where it came from (`source`, one of
`SOURCES`); the event's own time is when. The newest such event with a line is the
round's sentence (`recorded`). A sentence given later replaces it. A round's first
commission records what counted then: the option, the design's field, or, with none of
the three there, `missing` (`at_commission`).

**Who is refused.** Only the typed first commission: `typed_unmet` is what the
`commission` command runs before it calls `commissioning.commission`, and it refuses a
round's first commission when none of the three is there, printing the same command
with `--finished-line TEXT` added. A program that calls `commissioning.commission`
without a sentence (the self-start, any later caller) goes ahead, and its missing
sentence is recorded. A round whose first commission is already on record is refused
nowhere. Finish, the queue and the lander never read it.

**When it is due** (`ready`). A round is ready once it has a landing of its own (a
`finish.done` after a merge that put the build on its target, or the lander's
`queue.landed` with its landing), the current build of every build stage still in its
plan has landed, no install step is open and no queue landing waits for its install
check. A dropped round's unlanded work is withdrawn: its landed work counts once its
installs are done. A stage that left the plan owes no landing; a child round's stage is
that round's to tell. A waiting item, a retro or a close holds nothing.

**The list** (`listed`, `moxi rounds finished [PROJECT]`). Each ready round that is not
`quiet`, oldest first, with its sentence, or where none came its description, labelled
as the description and, for a dropped round, as `Landed part of`; and each switch still
open, as rounds reads it now. It reads the index, ended rounds included, and consumes
nothing.

**Historical rounds.** The first time a project's list is read, or its request sweep
runs, the rounds already ready then are recorded as historical (`began`, one
`finished.began` event in the project's own log). They are not listed and not asked for
a sentence, until the lead admits one with `finished ROUND --backfill --line TEXT
--record PTR` (`backfill`), which lists it under `Also available`.

**The one request.** A round that went ahead without a sentence (a program's first
commission, the self-start's) asks its lead and the queue keeper for one once, at that
commission; a round commissioned before the upgrade, with no `finished.line` at all,
asks once when it becomes ready (`ask`). One send under one key for the round, through
comms, to each name once, and a `finished.asked` event once it went; without comms the
list keeps the request.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from . import state as states
from . import write
from .errors import BadArgument, RoundsError, UnfencedTest, Unmet

#: The event of a sentence, and the design's key for it.
EVENT = "finished.line"
KEY = "finished_line"
#: The word of a round that changes nothing the operator can use.
QUIET = "quiet"
#: The most characters a sentence holds.
MOST = 320
#: The option of `commission` that gives it, and the word for the text in a retry.
OPTION = "--finished-line"
TEXT_WORD = "TEXT"

#: Where a recorded sentence came from: the commission's option, `finished --line`, the
#: design's field, a backfill's admission; `missing` records that none was there.
COMMISSION = "commission"
FINISHED = "finished"
DESIGN = "design"
BACKFILL = "backfill"
SOURCES = (BACKFILL, COMMISSION, DESIGN, FINISHED)
#: The event of the one request for a missing sentence, in the round's log, and the
#: event of a project's first use, in its own log, with the rounds ready then.
ASKED = "finished.asked"
BEGAN = "finished.began"
#: The first segment of the request's teller key.
ASK_KEY = "finished line"
#: The words a list puts before a round's description, where no sentence came, and
#: before it for a dropped round.
DESCRIPTION = "the round's description"
PART_OF = "Landed part of"
#: What starts a round's notice ID (`notice_id`).
NOTICE_PREFIX = "fin-"


def problem(text: object) -> str | None:
    """What is wrong with `text` as a sentence, or None for a good one."""
    if not isinstance(text, str) or not text.strip():
        return "the finished line says nothing"
    if "\n" in text or "\r" in text:
        return "the finished line has a line break, and it is one line"
    if len(text.strip()) > MOST:
        return (f"the finished line has {len(text.strip())} characters, and it holds "
                f"at most {MOST}")
    return None


def checked(text: str, fix: str) -> str:
    """`text` as it is recorded, stripped; raises `BadArgument` with `fix` for one that
    is not a sentence."""
    found = problem(text)
    if found is not None:
        raise BadArgument(found, fix)
    return text.strip()


def recorded(state: states.State) -> dict | None:
    """The round's recorded sentence, `{"line", "by", "source", "at"}` from the newest
    `finished.line` that holds a line, or None."""
    for event in reversed(state.history):
        if event["type"] == EVENT and event.get("line"):
            return {"line": event["line"], "by": event.get("by") or event.get("actor"),
                    "source": event.get("source"), "at": event.get("at")}
    return None


def missing_recorded(state: states.State) -> bool:
    """Whether the round's first commission went ahead without a sentence and none has
    been given since."""
    for event in reversed(state.history):
        if event["type"] == EVENT:
            return bool(event.get("missing")) and not event.get("line")
    return False


def designed(state: states.State) -> tuple[str, states.Version] | None:
    """The `finished_line` of the newest frozen design version, with that version, or
    None where it gives none."""
    if not state.versions:
        return None
    newest = state.versions[-1]
    line = (newest.declared or {}).get(KEY)
    if isinstance(line, str) and line.strip():
        return line, newest
    return None


def first_commission(state: states.State) -> bool:
    """Whether no build of the round has been commissioned yet."""
    return not any(event["type"] == "build.commissioned" for event in state.history)


def typed_unmet(state: states.State, given: str | None, again: str) -> Unmet | None:
    """Why a typed `commission` of the round `state` is of is refused for want of a
    sentence, or None: it is not the round's first commission, or one of the three
    sources is there. `again` is the command as typed; the fix is it with the option
    added."""
    if given is not None or not first_commission(state):
        return None
    if recorded(state) is not None or designed(state) is not None:
        return None
    return Unmet(
        "the round's first commission needs its finished line: one sentence, at most "
        f"{MOST} characters, on what the operator can use once it lands and where, or "
        f"{QUIET} for a round that changes nothing they use",
        f"{again} {OPTION} {TEXT_WORD}")


def typed_option(state: states.State) -> str:
    """The finished line's option as a commission printed for a person to type carries
    it: ` --finished-line TEXT` while the typed command would refuse the round
    `state` is of without it (`typed_unmet`), else nothing."""
    return "" if typed_unmet(state, None, "") is None else f" {OPTION} {TEXT_WORD}"


def at_commission(state: states.State, *, given: str | None, by: str,
                  self_start: bool = False) -> list[write.Entry]:
    """The `finished.line` a commission of the round `state` is of appends: the option
    `given` whenever there is one; at the first commission, else the design's field
    where no sentence is recorded, else `missing`. Nothing at a later commission
    without the option."""
    if given is not None:
        return [write.Entry(EVENT, {"line": given, "by": by, "source": COMMISSION})]
    if not first_commission(state) or recorded(state) is not None:
        return []
    found = designed(state)
    if found is not None:
        line, version = found
        return [write.Entry(EVENT, {"line": line.strip(), "by": version.actor,
                                    "source": DESIGN, "version": version.n})]
    fields: dict = {"by": by, "missing": True}
    if self_start:
        fields["self_start"] = True
    return [write.Entry(EVENT, fields)]


def write_line(name: str, text: str, *, by: str, settings=None,
               wait_s: float = write.WAIT_S, at: str | None = None) -> dict:
    """Record `text` as the sentence of the round `name`, `<project>/<slug>`, by `by`:
    open, closed or dropped. Returns the event written. Raises `BadArgument` for a
    sentence that is not one and what `write.record` raises."""
    from . import folders
    from . import settings as own

    line = checked(text, f"moxi rounds finished {name} --line {TEXT_WORD}")
    settings = own.load() if settings is None else settings
    project, slug = folders.split(name)
    home = folders.home(project, settings)
    where = write.Where(home.project, home.rounds_dir, slug)
    written = write.record(
        where, by=by, gates=[lambda view: _told_unmet(name, view.state)],
        event=lambda view, result: write.Entry(
            EVENT, {"line": line, "by": by, "source": FINISHED}),
        wait_s=wait_s, at=at)
    return written.events[-1]


def _told_unmet(name: str, state: states.State) -> Unmet | None:
    """The refusal of a new line for a round whose line was told: a told line does not
    change. A told store that can't be read refuses nothing: the line is pending as far
    as this machine can tell."""
    from . import finished_talk

    try:
        told = finished_talk.told_of(finished_talk.read(), notice_id(state))
    except finished_talk.StoreError:
        return None
    if told is None:
        return None
    from moxi import times

    try:
        when = times.moment(str(told.get("at")))
    except (ValueError, OSError, OverflowError):
        when = "a time not known"
    return Unmet(f"the line of {name} was told {when} ({told.get('by')}), and a told "
                 "line does not change", "moxi rounds finished --told")


# -- when the line is due ----------------------------------------------------------------

@dataclass(frozen=True)
class Ready:
    """A round whose line is due: when it became so (`at`, the newest landing or
    install record it waited for), its `landings` and whether it was `dropped`."""

    at: str
    landings: int
    dropped: bool


def _landed(state: states.State) -> dict[int, str]:
    """The line of each build of the round with a landing of its own on record, and the
    time of the first: a `finish.done` after a merge action that put it on its target,
    or the lander's `queue.landed` with its landing."""
    from . import builds
    from .gitreads import is_id

    latest: dict[str, int] = {}
    merged: set[int] = set()
    found: dict[int, str] = {}
    for event in state.history:
        kind, stage = event["type"], event.get("stage")
        if not isinstance(stage, str):
            continue
        if kind == "build.commissioned" and isinstance(event.get("n"), int):
            latest[stage] = event["n"]
            continue
        n = latest.get(stage)
        if n is None:
            continue
        if (kind == "finish.action" and event.get("kind") == builds.MERGE
                and event.get("state") in builds.LANDED and is_id(event.get("landing"))):
            merged.add(n)
        elif (kind == "finish.done" and n in merged) or (
                kind == "queue.landed" and is_id(event.get("landing"))):
            found.setdefault(n, event["at"])
    return found


def landed_stages(state: states.State) -> frozenset[str]:
    """The stages of the round with a build that has a landing of its own on record,
    as `_landed` reads one."""
    from . import builds

    landed = _landed(state)
    return frozenset(one.stage for one in builds.builds(state) if one.n in landed)


def ready(state: states.State) -> Ready | None:
    """The round's readiness, or None while its line is not due (see the module's
    docstring)."""
    from . import builds, ending, install_steps, switches
    from . import stages as planned

    landed = _landed(state)
    if not landed:
        return None
    dropped = ending.how(state) == "dropped"
    if not dropped:
        current = {one.stage: one for one in builds.builds(state)}
        for stage in planned.in_plan(state):
            if stage.round is not None or not stage.repo:
                continue
            build = current.get(stage.id)
            if build is None or build.n not in landed:
                return None
    if any(one.kind == switches.INSTALL for one in switches.open_of(state)):
        return None
    if install_steps.unchecked(state):
        return None
    installs = {one.id for one in switches.of_round(state) if one.kind == switches.INSTALL}
    at = max(landed.values())
    for event in state.history:
        if (event["type"] == install_steps.CHECKED
                or (event["type"].startswith("switch.") and event.get("id") in installs)):
            at = max(at, event["at"])
    return Ready(at=at, landings=len(landed), dropped=dropped)


def pre_upgrade(state: states.State) -> bool:
    """Whether the round's first commission is on record with no `finished.line`: it
    was commissioned before the sentence was asked for."""
    return not first_commission(state) and not any(
        event["type"] == EVENT for event in state.history)


def asked(state: states.State) -> bool:
    """Whether the request for the round's sentence went out."""
    return any(event["type"] == ASKED for event in state.history)


def needs_line(state: states.State) -> bool:
    """Whether the round went ahead without a sentence, by a program's commission or
    before the upgrade, and none is recorded since."""
    return recorded(state) is None and (missing_recorded(state) or pre_upgrade(state))


def owes_ask(state: states.State) -> bool:
    """Whether the round is to ask for its sentence now: none is recorded, none was
    asked, and it went ahead without one (`missing_recorded`), or it was commissioned
    before the upgrade and is ready. A historical round is the caller's to leave
    out."""
    if recorded(state) is not None or asked(state):
        return False
    if missing_recorded(state):
        return True
    return pre_upgrade(state) and ready(state) is not None


def item(state: states.State):
    """The index's item of the round's line, `("line", body)`, for a round that is
    ready or is to ask for its sentence; nothing for any other. The body holds when it
    became ready (`ready_at`, None while not ready), `dropped`, the sentence and its
    source, the description, whether it still needs its sentence and asks for it now
    or since (`ask`), and whether the request went (`asked`)."""
    found = ready(state)
    asks = needs_line(state) and (found is not None or missing_recorded(state))
    if found is None and not asks:
        return
    said = recorded(state)
    yield "line", {  # noqa: MX7 -- the index stores the stamp; the list formats it
        "ready_at": None if found is None else found.at,
        "dropped": False if found is None else found.dropped,
        "line": None if said is None else said["line"],
        "source": None if said is None else said["source"],
        "by": None if said is None else said["by"],
        "description": state.description, "ask": asks, "asked": asked(state),
        "notice": notice_id(state), "off": chosen_off(state)}


def notice_id(state: states.State) -> str | None:
    """The round's notice ID: `fin-` and 10 hex digits of the SHA-256 of its log's first
    event, which a move of the round keeps and a new round that reuses its slug does
    not share. A line recorded before IDs were given gets the same ID from the same
    log, with nothing written. None for a log with no event."""
    import hashlib
    import json

    if not state.history:
        return None
    first = json.dumps(state.history[0], sort_keys=True, ensure_ascii=True,
                       separators=(",", ":"), default=str)
    return NOTICE_PREFIX + hashlib.sha256(first.encode("utf-8")).hexdigest()[:10]


def chosen_off(state: states.State) -> list[dict]:
    """The round's switches the operator chose off, closed so: each `{"id", "what",
    "key"}`. Install steps are none of them."""
    from . import switches

    return [{"id": one.id, "what": one.what, "key": one.key}
            for one in switches.of_round(state)
            if one.kind is None and one.state == switches.RULED_OFF]


def began_item(state: states.State):
    """The index's item of a project's own log once its first use is on record:
    `("began", {"at", "historical"})`."""
    for event in state.history:
        if event["type"] == BEGAN:
            yield "began", {"at": event["at"],  # noqa: MX7 -- a stored stamp
                            "historical": list(event.get("historical") or ())}
            return


# -- historical rounds -------------------------------------------------------------------

def _home_index(home):
    """The index's summaries of the project `home`: its own log's, and its rounds'."""
    from . import index
    return (index.read(home.project, home.rounds_dir),
            index.rounds(home.project, home.rounds_dir))


def historical_of(own) -> tuple[str, ...] | None:
    """The slugs of the rounds recorded as historical in the project whose own log's
    summary is `own`, or None while the project's first use is not on record."""
    from . import index
    for one in own.of(index.FINISHED):
        return tuple(one.body.get("historical") or ())
    return None


def began(home, *, by: str) -> tuple[str, ...]:
    """The slugs of the project `home`'s historical rounds, recording them first at its
    first use: each round ready then, in one `finished.began` event of the project's
    own log. A second first use that lost the race records nothing. What makes a round
    ready runs it first (a finish, the install sweep), so that round is not taken for
    historical."""

    if not home.rounds_dir.is_dir():
        # A project with no rounds folder has no round ready, and its first use is left
        # for one that has: no log is made for it here.
        return ()
    from . import index

    held = historical_of(index.read(home.project, home.rounds_dir))
    if held is not None:
        return held
    found = index.rounds(home.project, home.rounds_dir)
    ready_now = sorted(summary.slug for summary in found
                       if summary.slug is not None and summary.unreadable is None
                       and any(one.body.get("ready_at") for one in
                               summary.of(index.FINISHED)))

    def event(view, _result):
        if any(one["type"] == BEGAN for one in view.project_events):
            return None
        return write.Entry(BEGAN, {"historical": ready_now}, log=write.PROJECT)

    written = write.record(write.Where(home.project, home.rounds_dir), by=by,
                           event=event)
    if written.events:
        return tuple(ready_now)
    for one in written.project_events:
        if one["type"] == BEGAN:
            return tuple(one.get("historical") or ())
    return tuple(ready_now)


def first_use(home, *, by: str) -> None:
    """`began` for a caller that may make a round ready, before it does: what can't be
    read or written is left for the next use, and stops nothing."""
    try:
        began(home, by=by)
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 -- the first use is taken again by the next caller
        pass


def first_use_by_act(home, slug: str, *, by: str, state: states.State | None = None,
                     wait_s: float = write.WAIT_S) -> None:
    """`first_use` for an act that may leave the round `slug` of the project `home`
    ready (a hand mark of an install step, a drop of the round or of a build, a stage
    leaving the plan), taken before the act writes, so the round is not filed with
    those that were ready before it. A round with no landing of its own is made ready
    by no such act, and its project's first use is left for a later one. `state` is
    the round's log as the act read it already; else it is read here. A log that
    can't be read is left to the act's own refusal."""
    if state is None:
        try:
            state = write.look(write.Where(home.project, home.rounds_dir, slug),
                               wait_s=wait_s).state
        except UnfencedTest:
            raise
        except Exception:  # noqa: BLE001 -- the act itself refuses what can't be read
            return
    if _landed(state):
        first_use(home, by=by)


# -- the list ----------------------------------------------------------------------------

@dataclass(frozen=True)
class Line:
    """One round's line as the list gives it: the round's `name`, the `text` shown, the
    sentence or the description (`description`: no sentence came, so the round's own
    description stands for it), its `source` and author (`by`), when it became `ready`,
    whether it was `dropped`, whether it is a historical round the lead admitted
    (`also`), and each switch still open, `N<n>: <what> (<state>)`."""

    name: str
    text: str
    ready: str
    description: bool = False
    source: str | None = None
    by: str | None = None
    dropped: bool = False
    also: bool = False
    switches: tuple[str, ...] = ()
    #: The round's notice ID (`notice_id`), None from an index row made before it.
    notice: str | None = None
    #: Each switch still open as the index holds it, `(id, body)`, and each the
    #: operator chose off, `{"id", "what", "key"}`: what a bullet's switch words read.
    open: tuple = field(default=(), compare=False, repr=False)
    off: tuple = field(default=(), compare=False, repr=False)
    #: Its told receipt from the told store (`finished_talk`), `{"at", "by",
    #: "route"}`, None while it is pending or the store was not read.
    told: dict | None = field(default=None, compare=False)

    def data(self) -> dict:
        return {"round": self.name, "text": self.text, "ready": self.ready,
                "description": self.description, "source": self.source, "by": self.by,
                "dropped": self.dropped, "also": self.also,
                "switches": list(self.switches), "notice": self.notice,
                "told": None if self.told is None else dict(self.told)}


@dataclass(frozen=True)
class Listed:
    """What `moxi rounds finished` lists: the ready `lines`, oldest first, then those
    admitted from the historical ones; the rounds still to `ask` for a sentence, each
    `(name, asked)`; the historical rounds not admitted (`historical`), shown on
    request; how many ready rounds are `quiet`; and a line for each log or project
    that can't be read."""

    project: str | None
    lines: tuple[Line, ...] = ()
    ask: tuple[tuple[str, bool], ...] = ()
    historical: tuple[str, ...] = ()
    quiet: int = 0
    unreadable: tuple[str, ...] = ()

    def data(self) -> dict:
        return {"project": self.project, "lines": [one.data() for one in self.lines],
                "ask": [{"round": name, "asked": was} for name, was in self.ask],
                "historical": list(self.historical), "quiet": self.quiet,
                "unreadable": list(self.unreadable)}


def _switch_said(body) -> str:
    """An open switch as the list gives it: its id, what it is and its state."""
    state = "waits for its answer" if body.get("needs") == "operator" and not body.get(
        "answer") else f"off, its step owed by the {body.get('needs')}"
    return f"{body.get('what') or body.get('key') or 'a switch'} ({state})"


def _text(body, *, dropped: bool) -> tuple[str, bool]:
    """The text a ready round's line shows, and whether it is the description."""
    if body.get("line"):
        return str(body["line"]), False
    description = str(body.get("description") or "").strip() or "no description"
    if dropped:
        return f"{PART_OF}: {description}", True
    return f"{DESCRIPTION}: {description}", True


def of_summaries(own, found, *, historical: tuple[str, ...] | None = None
                 ) -> tuple[list[Line], list[tuple[str, bool]], list[str], int]:
    """The lines, the requests, the historical rounds not admitted and the count of
    quiet ones among the index's summaries `found` of one project whose own log's
    summary is `own`. `historical` overrides what `own` records."""
    from . import index

    held = set(historical_of(own) or () if historical is None else historical)
    lines: list[Line] = []
    asks: list[tuple[str, bool]] = []
    left: list[str] = []
    quiet = 0
    for summary in found:
        if summary.slug is None or summary.unreadable is not None:
            continue
        for one in summary.of(index.FINISHED):
            body = one.body
            old = summary.slug in held
            admitted = body.get("source") == BACKFILL
            if body.get("ask") and not old:
                asks.append((summary.name, bool(body.get("asked"))))
            if not body.get("ready_at"):
                continue
            if old and not admitted:
                left.append(summary.name)
                continue
            if body.get("line") == QUIET:
                quiet += 1
                continue
            text, from_description = _text(body, dropped=bool(body.get("dropped")))
            opened = [item for item in summary.of(index.SWITCH)
                      if item.body.get("kind") != "install"]
            lines.append(Line(
                name=summary.name, text=text, ready=str(body["ready_at"]),
                description=from_description, source=body.get("source"),
                by=body.get("by"), dropped=bool(body.get("dropped")), also=old,
                switches=tuple(f"{item.id}: {_switch_said(item.body)}"
                               for item in opened),
                notice=body.get("notice"),
                open=tuple((item.id, dict(item.body)) for item in opened),
                off=tuple(dict(one) for one in body.get("off") or ()
                          if isinstance(one, dict))))
    return lines, asks, left, quiet


def listed(project: str | None = None, *, settings=None, by: str = "rounds",
           refresh: bool = True) -> Listed:
    """The ready lines of every project, or of `project` alone, recording each
    project's historical rounds at its first use (`began`). Reads the index, ended
    rounds included, and records nothing else. Raises what `listing` raises for a
    project that can't be listed."""
    from . import listing

    homes, unplaced, settings = listing._homes(project, settings, refresh=refresh)
    lines: list[Line] = []
    asks: list[tuple[str, bool]] = []
    left: list[str] = []
    quiet = 0
    unreadable = list(unplaced)
    for home in homes:
        try:
            held = began(home, by=by)
            own, found = _home_index(home)
        except UnfencedTest:
            raise
        except RoundsError as exc:
            unreadable.append(f"{home.project}: {exc.reason}")
            continue
        unreadable += [summary.unreadable.reason for summary in found
                       if summary.unreadable is not None]
        more, asking, old, quiet_here = of_summaries(own, found, historical=held)
        lines += more
        asks += asking
        left += old
        quiet += quiet_here
    lines.sort(key=lambda one: (one.also, one.ready, one.name))
    return Listed(project=None if project is None else homes[0].project,
                  lines=tuple(lines), ask=tuple(asks), historical=tuple(left),
                  quiet=quiet, unreadable=tuple(unreadable))


def listed_as_text(found: Listed, *, historical: bool = False,
                   title: str = "finished, ready to use") -> str:
    """The list as lines, ending in a line break."""
    from moxi import times

    where = "" if found.project is None else f" in {found.project}"
    current = [one for one in found.lines if not one.also]
    also = [one for one in found.lines if one.also]
    out = [f"{title}{where}:"]
    out += _lines_said(current, times) if current else ["  none"]
    if also:
        out += ["", "Also available:", *_lines_said(also, times)]
    if found.quiet:
        out += ["", f"quiet, not listed: {found.quiet}"]
    if found.ask:
        out += ["", "rounds that need their finished line:"]
        out += [f"  {name}{' (asked)' if was else ''}: moxi rounds finished {name} "
                f"--line {TEXT_WORD}" for name, was in found.ask]
    if historical:
        out += ["", "ready before the list was first read, not listed (admit one with "
                    f"moxi rounds finished ROUND --backfill --line {TEXT_WORD} "
                    "--record PTR):"]
        out += [f"  {name}" for name in found.historical] or ["  none"]
    if found.unreadable:
        out += ["", "logs that can't be read, whose rounds are not listed:",
                *(f"  {one}" for one in found.unreadable)]
    return "\n".join(out) + "\n"


def _lines_said(lines: list[Line], times) -> list[str]:
    out = []
    for one in lines:
        out.append(f"  {one.name}: {one.text}")
        notice = "" if one.notice is None else f", notice {one.notice}"
        out.append(f"    ready since {times.moment(one.ready)}{notice}")
        if one.told is not None:
            out.append(f"    told {times.moment(str(one.told.get('at')))} by "
                       f"{one.told.get('route')}: {one.told.get('by')}")
        for switch in one.switches:
            out.append(f"    still open: {switch}; moxi rounds list --waiting gives "
                       "its step")
    return out


def pending(found) -> int:
    """How many lines the projects `found` (each a listing's `Project`) list now and
    are not told, from the index and the told store alone and recording nothing; a
    project whose first use is not on record counts none."""
    from . import finished_talk, index

    try:
        told = {notice for notice, record in finished_talk.read().items()
                if finished_talk.told_of({notice: record}, notice) is not None}
    except finished_talk.StoreError:
        told = set()
    count = 0
    for project in found:
        try:
            own = index.read(project.home.project, project.home.rounds_dir)
        except UnfencedTest:
            raise
        except RoundsError:
            continue
        held = historical_of(own)
        if held is None:
            continue
        lines, _asks, _left, _quiet = of_summaries(own, project.rounds, historical=held)
        count += sum(1 for one in lines if one.notice not in told)
    return count


# -- the request for a missing sentence --------------------------------------------------

def request_text(name: str, *, ready_now: bool) -> str:
    """The request for the round `name`'s sentence."""
    why = ("is ready, landed and installed, and has no finished line: until one comes, "
           "the operator's list shows its description" if ready_now else
           "was commissioned without its finished line")
    return (f"{name} {why}. Write the one sentence on what the operator can use once it "
            f"lands and where, at most {MOST} characters, or {QUIET} for a round that "
            f"changes nothing they use: moxi rounds finished {name} --line {TEXT_WORD}")


def ask(name: str, *, by: str, settings=None, comms: Any = None,
        say: Callable[[str], None] = lambda _line: None) -> bool:
    """Ask the lead of the round `name` and the queue keeper, each once, for the
    round's sentence, when it owes the request (`owes_ask`) and is not historical.
    One send under the key `(ASK_KEY, name)`, then `finished.asked`. `comms` is comms'
    API, `telling.LOAD` to load it; without comms, or with nobody to tell, nothing is
    sent or recorded, and the list keeps the request. Returns whether it went. Raises
    `UnfencedTest`; anything else is said through `say` and sends nothing."""
    from . import folders, telling
    from . import settings as own

    try:
        settings = own.load() if settings is None else settings
        project, slug = folders.split(name)
        home = folders.home(project, settings)
        where = write.Where(home.project, home.rounds_dir, slug)
        state = write.look(where).state
        if not owes_ask(state):
            return False
        api = telling.comms_api() if comms is telling.LOAD else comms
        if api is None:
            return False
        from . import leads
        lead = leads.of(state, home.lead)
        names = [str(lead["name"])] if lead is not None else []
        try:
            names.append(str(api.queue_owner() or ""))
        except UnfencedTest:
            raise
        except Exception:  # noqa: BLE001 -- an unreadable owner reads as none
            pass
        names = list(dict.fromkeys(one for one in names if one))
        if not names or slug in began(home, by=by):
            return False
        api.tell(telling.MODULE, telling.SENDER, (ASK_KEY, name), names,
                 request_text(name, ready_now=ready(state) is not None), split=True,
                 retry_reserved=True, fields={"round_name": name})

        def event(view, _result):
            if asked(view.state):
                return None
            return write.Entry(ASKED, {"to": names})

        write.record(where, by=by, event=event)
        return True
    except UnfencedTest:
        raise
    except Exception as exc:  # noqa: BLE001 -- the request never stops what asked it
        say(f"the request for {name}'s finished line was not sent: {exc}")
        return False


def ask_owed(*, by: str, settings=None, comms: Any = None,
             say: Callable[[str], None] = lambda _line: None) -> list[str]:
    """Send each request the index says is owed (`ask`), in every project, and return
    the rounds asked. A project's historical rounds are passed over without a read of
    their logs."""
    from . import folders, index
    from . import settings as own

    settings = own.load() if settings is None else settings
    homes, _failed = folders.homes(settings)
    sent = []
    for home in homes:
        try:
            found = index.rounds(home.project, home.rounds_dir)
            held = set(historical_of(index.read(home.project, home.rounds_dir)) or ())
        except UnfencedTest:
            raise
        except RoundsError:
            continue
        for summary in found:
            if (summary.slug is None or summary.unreadable is not None
                    or summary.slug in held):
                continue
            if any(one.body.get("ask") and not one.body.get("asked")
                   for one in summary.of(index.FINISHED)):
                if ask(summary.name, by=by, settings=settings, comms=comms, say=say):
                    sent.append(summary.name)
    return sent


# -- the admission of a historical round --------------------------------------------------

def backfill(name: str, text: str, *, record: str, by: str, settings=None,
             wait_s: float = write.WAIT_S, at: str | None = None) -> dict:
    """Admit the historical round `name` to the list with the sentence `text` and the
    pointer `record` that says why a line is owed. Refused unless the pointer has one
    of the pointers' shapes, the round is ready, its landings and installs on record,
    and it was recorded historical. Returns the event written."""
    from . import folders
    from . import settings as own

    line = checked(text, f"moxi rounds finished {name} --backfill --line {TEXT_WORD} "
                         "--record PTR")
    if not isinstance(record, str) or not record.strip():
        raise BadArgument("a backfill needs the pointer that says why its line is owed",
                          f"moxi rounds finished {name} --backfill --line {TEXT_WORD} "
                          "--record PTR")
    settings = own.load() if settings is None else settings
    project, slug = folders.split(name)
    home = folders.home(project, settings)
    held = began(home, by=by)

    def gate(view):
        from . import pointers

        bad = pointers.unmet(record.strip(), f"moxi rounds finished {name} --backfill "
                             f"--line {TEXT_WORD} --record PTR",
                             names="why the round's line is owed")
        if bad is not None:
            return bad
        if ready(view.state) is None:
            return Unmet(f"{name} is not ready: a backfill needs its landing and every "
                         "install it owes on record",
                         f"moxi rounds show {name}")
        if slug not in held:
            return Unmet(f"{name} was not ready when the list was first read, so it is "
                         "listed when ready and needs no backfill",
                         f"moxi rounds finished {name} --line {TEXT_WORD}")
        return None

    written = write.record(
        write.Where(home.project, home.rounds_dir, slug), by=by, gates=[gate],
        event=lambda view, result: write.Entry(
            EVENT, {"line": line, "by": by, "source": BACKFILL,
                    "record": record.strip()}),
        wait_s=wait_s, at=at)
    return written.events[-1]


__all__ = ["EVENT", "KEY", "QUIET", "MOST", "OPTION", "TEXT_WORD", "SOURCES",
           "COMMISSION", "FINISHED", "DESIGN", "BACKFILL", "problem", "checked",
           "recorded", "missing_recorded", "designed", "first_commission",
           "typed_unmet", "typed_option", "at_commission", "write_line", "ASKED",
           "BEGAN", "ASK_KEY",
           "DESCRIPTION", "PART_OF", "NOTICE_PREFIX", "notice_id", "chosen_off", "Ready", "ready", "pre_upgrade", "asked", "needs_line", "owes_ask",
           "item", "began_item", "historical_of", "began", "first_use",
           "first_use_by_act", "Line", "Listed",
           "of_summaries", "listed", "listed_as_text", "pending", "request_text", "ask",
           "ask_owed", "backfill"]
