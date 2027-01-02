"""Ideas: rounds that are open and not started.

An idea is a round from its first mention: its own folder, name and log. Its log
begins with `round.opened` marked `idea`, and its notes, `idea.noted`, follow. Its go,
`round.started`, makes it an ordinary round, with nothing copied.

**The person's words are enough.** Every note, drop and go carries the person's words
and a pointer to where they were said, and none is refused for want of a pointer:
`words` finds or makes one, the first of these that holds (`pointer`):
1. the pointer given (`--record`), which may stand beside the words;
2. through a module's door that has an act of its own, `page:<door>/<act id>@<time>`;
3. in an agent's session, `<session>@<time>`, where the id of the session found above
   the command fits that shape;
4. everywhere else, such as the person's own terminal or a session whose id has
   another shape, `page:rounds/<act id>@<time>`, with an act id minted here.
The words are read from the message a `comms:` pointer names, and are marked `typed`
when they were not.

**A note.** `note` opens the idea with its first note in one append, or adds a note to
an idea there already. An agent's own idea carries what the agent asked (`asked`) as
well as the person's answer. A round that is no idea takes no note.

**Who writes one.** A queue job or a subagent writes no idea, since nobody talks to it:
`idea` refuses where a sign says it is one (`unheard`), and writes the idea where
nothing tells, as at a person's own terminal or in a session turns can't read.

**A drop.** `drop` keeps the person's words as a note, then drops the idea as the
operator's drop (`dropping.drop`).

**The go.** `go` records the go as a ruling of the round with the person's words and
`round.started` in one append under the round's lock, with the flow and its steps as
the project has them then. The gates left out at the idea are run here
(`opening.starting_unmet`), and a refusal names `moxi rounds go NAME` with the flag
that is missing. Where the flow has no design step and the project keeps small fixes on
its list, the go's own pointer is where the person asked to have it now, so the
person's go is never refused for that. It asks for no worker: its answer says so, and
what comes next, from the first step of the round's flow (`went_lines`). The command
adds its worker request in this same write through `going.go`.

`item(state)` is what the index keeps of an idea: whose it is, its line, its newest
note and how many notes it has. A round that is no idea has none.
"""

from __future__ import annotations

import time
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, replace

from moxi import times

from . import (acts, dropping, ending, finding, flows, folders, heard, leads, log,
               opening, pointers, queue_read, reaching, ruling, small_fixes, stepping,
               telling, write)
from . import settings as own
from . import state as states
from .errors import BadArgument, NoLog, NoRound, Refused, Unmet
from .freezing import DESIGN

#: The id of an idea's item in the index.
ENTRY = "entry"
#: The door a pointer minted here names.
DOOR = "rounds"
#: Whose idea it is: the person's own, or an agent's that the person answered.
PERSON = "person"
AGENT = "agent"
#: Who calls `idea` that nobody talks to (`unheard`).
QUEUE_JOB = "a queue job"
SUBAGENT = "a subagent"
GO_WORDS = "(--said TEXT [--record PTR] | --record PTR)"


@dataclass(frozen=True)
class Words:
    """The person's words and the pointer to where they were said; `typed` when they
    were not read from a message."""

    said: str
    record: str
    typed: bool

    def fields(self) -> dict:
        """The words as an event holds them."""
        return {"said": self.said, "record": self.record,
                **({"typed": True} if self.typed else {})}


def pointer(*, record: str | None = None, door: str | None = None,
            caller_: acts.Caller | None = None, act: str | None = None,
            at: str | None = None) -> str:
    """The pointer for the person's words: `record` when given; else one act through
    `door`; else the moment in the session above the command (`caller_`, found when
    left out) where its id fits a pointer's shape; else one act through rounds' own
    door. `act` is the act id (a new one when left out), `at` the time (now)."""
    if record is not None:
        return record
    when = log.stamp() if at is None else at
    act = acts.new_act() if act is None else act
    if door is not None:
        return f"page:{door}/{act}@{when}"  # noqa: MX7 -- a stored pointer, no shown time
    caller_ = acts.caller() if caller_ is None else caller_
    if caller_.session:
        moment = f"{caller_.session}@{when}"  # noqa: MX7 -- a stored pointer, no shown time
        if pointers.shape(moment) == pointers.SESSION:
            return moment
    return f"page:{DOOR}/{act}@{when}"  # noqa: MX7 -- a stored pointer, no shown time


def words(*, said: str | None, record: str | None, again: str,
          door: str | None = None, caller_: acts.Caller | None = None,
          at: str | None = None) -> Words:
    """The person's words for a note, a drop or a go, with their pointer (`pointer`).
    `again` is the command, with its round, that a refusal names.

    The words of a `comms:` pointer are read from its message, and those given are
    kept, marked typed, when it carries none or can't be read. Raises `BadArgument`
    when there are no words, and `Refused` for a pointer of no known shape, or for a
    message that can't be read when no words were given."""
    if said is not None and not said.strip():
        raise BadArgument("--said is empty", f"give the person's words: {again} "
                                             "--said TEXT")
    if record is not None:
        unmet = pointers.unmet(record, f"{again} --said TEXT --record PTR")
        if unmet is not None:
            raise Refused([unmet])
    typed = True
    if record is not None and pointers.shape(record) == pointers.COMMS:
        try:
            got = heard.of_message(record)
        except Refused:
            if said is None:
                raise
            got = None
        if got is not None and got.said is not None:
            said, typed = got.said, False
    if said is None:
        raise BadArgument("the person's words are required, and nothing is written "
                          "without them",
                          f"{again} --said TEXT [--record PTR], or use --record "
                          "comms:ID for a message that carries the words")
    return Words(said=said, record=pointer(record=record, door=door, caller_=caller_,
                                           at=at), typed=typed)


def newest(state: states.State) -> Mapping:
    """The idea's newest note, the one that stands, or an empty mapping for none."""
    return state.notes[-1] if state.notes else {}


def later_until(state: states.State, *, now_s: float | None = None) -> str | None:
    """The UTC stamp an idea is put off until, while that moment is still in the
    future at `now_s` (now when left out); None once the date has come or for an idea
    not put off."""
    if state.status != states.IDEA or state.later is None:
        return None
    until = state.later.get("until")
    if not isinstance(until, str):
        return None
    now_s = time.time() if now_s is None else now_s
    reach = reaching.read(until, now_s=now_s)
    return until if reach.answer == reaching.WAITING else None


def item(state: states.State) -> Iterator[tuple[str, Mapping]]:
    """The index's item of the round `state` is of while it is an idea: `entry`, with
    whose it is, its line, its newest note's words, how far it got and what's next, when and by
    whom that note was written, how many notes it has, any open round it is `--for`,
    and any put-off date (`later_until`)."""
    if state.status != states.IDEA:
        return
    note = newest(state)
    body: dict[str, object] = {
        "whose": state.idea, "description": state.description,
        "notes": len(state.notes),
        "said": note.get("said"), "so_far": note.get("so_far"),
        "next": note.get("next"), "typed": note.get("typed") is True,
        "at": note.get("at"), "by": note.get("actor")}
    if state.for_round is not None:
        body["for_round"] = state.for_round
    if state.later is not None and isinstance(state.later.get("until"), str):
        body["later_until"] = state.later["until"]
        if state.later.get("said"):
            body["later_said"] = state.later["said"]
    yield ENTRY, body


# -- who may write one -------------------------------------------------------------------

def unheard(*, launch: str | None = None, caller_: acts.Caller | None = None,
            jobs=None) -> str | None:
    """Who calls, where a sign says it is a caller nobody talks to, which writes no idea:
    `QUEUE_JOB` where this session's launch (`launch`, the launcher's request stamp,
    read when left out) is an agent run of a queue job that has not ended (`jobs`, the
    queue's jobs, read when left out); else `SUBAGENT` where the session's agents list
    is complete and shows an agent other than a shell busy (`caller_`'s `busy`, found
    when left out). None where nothing tells: a person's own terminal, a session turns
    can't read, a launch the queue didn't make, or no launcher."""
    launch = acts.launch_id() if launch is None else launch
    if launch is not None:
        if jobs is None:
            read = queue_read.read(log.stamp())
            jobs = read.jobs if read.ok else ()
        for job in jobs:
            runs = queue_read.field(job, "run_ids") or ()
            if queue_read.is_open(job) and launch in runs:
                return QUEUE_JOB
    caller_ = acts.caller() if caller_ is None else caller_
    return SUBAGENT if caller_.busy else None


def heard_unmet(name: str, *, launch: str | None = None,
                caller_: acts.Caller | None = None, jobs=None) -> Unmet | None:
    """Why `moxi rounds idea` writes nothing for its caller (`unheard`): a queue job or
    a subagent, which nobody talks to; None for every other caller."""
    who = unheard(launch=launch, caller_=caller_, jobs=jobs)
    if who is None:
        return None
    fix = "put it in your report as a finding"
    if who == SUBAGENT:
        fix += (f"; the main loop of a session the person talks to runs moxi rounds idea "
                f"{name} again once no agent of its session is busy")
    return Unmet(f"{who} can't write an idea: nobody talks to it, so it has no person's "
                 "words to write", fix)


# -- a note ---------------------------------------------------------------------------------

@dataclass(frozen=True)
class Noted:
    """A note written: the round's name, whether it opened the idea, the note's
    event, and why a `--for` round's lead was not told (None when told or no `--for`)."""

    name: str
    opened: bool
    event: dict
    untold: str | None = None


@dataclass(frozen=True)
class PutOff:
    """An idea put off until a date: its name, the UTC stamp it comes back at, the
    `idea.later` event written, and any failed after-append callbacks."""

    name: str
    until: str
    event: dict
    failed: tuple = ()


@dataclass(frozen=True)
class TakenIn:
    """An idea taken into an open round or another idea: its `name`, the target `into`,
    the `idea.taken_in` event on the target, and the `dropping.Dropped` of the idea."""

    name: str
    into: str
    event: dict
    dropped: dropping.Dropped


#: The first segment of the teller key when telling a `--for` round's lead.
TELL_FOR = "idea-for"


def _double_unmet(hit: finding.Hit, new_name: str) -> Unmet:
    """The refusal when a new idea shares most of its words with a standing entry."""
    if hit.kind == finding.IDEA:
        instead = f"Add to it with moxi rounds idea {hit.name} --said TEXT"
        fix = f"moxi rounds idea {hit.name} --said TEXT, or add --new to write {new_name}"
    elif hit.kind == finding.ROUND:
        instead = (f"See it with moxi rounds show {hit.name}, or write an idea for it "
                   f"with --for {hit.name}")
        fix = (f"moxi rounds show {hit.name}, or add --for {hit.name} or --new to "
               f"write {new_name}")
    elif hit.kind == finding.LATER:
        instead = f"See it with moxi rounds later list {hit.project}"
        fix = f"moxi rounds later list {hit.project}, or add --new to write {new_name}"
    else:
        instead = f"See it with moxi rounds fix list {hit.project}"
        fix = f"moxi rounds fix list {hit.project}, or add --new to write {new_name}"
    return Unmet(f"This looks like {hit.name}, {hit.standing}. {instead}, or say --new.",
                 fix)


def _check_for_round(for_round: str, *, own_name: str,
                     settings) -> tuple[str, folders.Home, states.State]:
    """Validate `--for ROUND`: an existing open round, not `own_name`."""
    if not isinstance(for_round, str) or "/" not in for_round:
        raise BadArgument(f"--for {for_round!r} is not a round",
                          "name an open round as <project>/<slug>")
    proj, slug = folders.split(for_round)
    home = folders.home(proj, settings)
    target = f"{home.project}/{slug}"
    if target == own_name:
        raise BadArgument(f"an idea can't be --for itself ({target})",
                          "name another open round, or leave --for out")
    try:
        target_state = states.fold(log.read_round(log.round_log(home.round_dir(slug))))
    except NoLog:
        raise NoRound(target) from None
    if target_state.status != states.OPEN:
        why = ("is an idea, not an open round" if target_state.status == states.IDEA
               else f"has ended ({target_state.status})")
        raise Refused([Unmet(f"{target} {why}, so --for {target} can't target it",
                             f"moxi rounds show {target}")])
    return target, home, target_state


def _tell_for_lead(name: str, target: str, *, description: str,
                   lead: str | None, comms) -> str | None:
    """Tell `target`'s lead once that idea `name` was written `--for` their round."""
    api = telling.comms_api() if comms is telling.LOAD else comms
    text = (f"Idea {name} was written for your round {target}: {description}. "
            f"Read it with: moxi rounds show {name}. Take it in with: "
            f"moxi rounds idea {name} --taken-into {target} --record PTR")
    return small_fixes.tell(api, lead, (TELL_FOR, name, target), text)


def note(name: str, *, words_: Words, by: str, description: str | None = None,
         asked: str | None = None, so_far: str | None = None,
         next_: str | None = None, new: bool = False,
         for_round: str | None = None, comms=telling.LOAD, settings=None,
         wait_s: float = write.WAIT_S, at: str | None = None) -> Noted:
    """Write a note of the idea `name`, `<project>/<slug>`: at its first mention, open
    it with `description`, its line, and the note in one append; after that, add the
    note to it.

    - `words_`: the person's words with their pointer (`words`).
    - `asked`: what the agent asked, for an agent's own idea; the person's words are its
      answer.
    - `so_far`, `next_`: how far the talk got, and the next thing to settle.
    - `new`: skip the double check when opening a new idea.
    - `for_round`: an open round this idea belongs inside; tells its lead once and
      becomes `parent` at `go`.

    Raises `BadArgument` for a first mention with no description, a description,
    `--new` or `--for` given for an idea there already, or an empty field, and `Refused`
    for a new idea that looks like a standing entry of the same project (without `new`),
    a `--for` target that is not an open round, or a round that is no idea, with nothing
    written."""
    for flag, value in (("--asked", asked), ("--so-far", so_far), ("--next", next_)):
        if value is not None and not value.strip():
            raise BadArgument(f"{flag} is empty", f"give it words, or leave {flag} out")
    project, slug = folders.split(name)
    settings = own.load() if settings is None else settings
    home = folders.home(project, settings)
    name = f"{home.project}/{slug}"
    fields = {**words_.fields(),
              **{key: value for key, value in (("asked", asked), ("so_far", so_far),
                                               ("next", next_)) if value is not None}}
    entry = write.Entry("idea.noted", fields)
    there = log.exists(log.round_log(home.round_dir(slug)))
    if not there:
        if description is None or not description.strip():
            raise BadArgument(f"{name} is a new idea, and an idea's first mention says "
                              "what it is in one line",
                              f"moxi rounds idea {name} --description TEXT --said TEXT")
        for_target: tuple[str, folders.Home, states.State] | None = None
        if for_round is not None:
            for_target = _check_for_round(for_round, own_name=name, settings=settings)
        if not new:
            exclude = name if for_target is None else None
            found = [hit for hit in finding.doubles(
                home.project, f"{slug} {description}", exclude=exclude,
                settings=settings)
                if hit.name != name
                and (for_target is None or hit.name != for_target[0])]
            if found:
                raise Refused([_double_unmet(found[0], name)])
        opened = opening.open_round(
            name, description=description, by=by,
            settings=settings, wait_s=wait_s, at=at,
            idea=AGENT if asked is not None else PERSON,
            for_round=None if for_target is None else for_target[0],
            entries=lambda view: [entry])
        written = log.read(log.round_log(opened.round_dir))
        untold = None
        if for_target is not None:
            target_name, target_home, target_state = for_target
            lead_info = leads.of(target_state, target_home.lead)
            lead_name = None if lead_info is None else lead_info["name"]
            untold = _tell_for_lead(opened.name, target_name, description=description,
                                    lead=lead_name, comms=comms)
        return Noted(name=opened.name, opened=True, event=written[1], untold=untold)
    if description is not None:
        raise BadArgument(f"{name} is there already, and its line was given at its "
                          "first mention",
                          f"moxi rounds idea {name} --said TEXT, with no --description")
    if new:
        raise BadArgument(f"{name} is there already, so --new does not apply",
                          f"moxi rounds idea {name} --said TEXT, with no --new")
    if for_round is not None:
        raise BadArgument(f"{name} is there already, and --for is given at its first "
                          "mention",
                          f"moxi rounds idea {name} --said TEXT, with no --for")

    def is_an_idea(view):
        return _not_an_idea(view.state, name, "takes no note")

    try:
        written = write.record(write.Where(home.project, home.rounds_dir, slug), by=by,
                               gates=[is_an_idea], event=lambda view, result: entry,
                               wait_s=wait_s, at=at)
    except NoLog:
        raise NoRound(name) from None
    return Noted(name=name, opened=False, event=written.events[0])


def put_off(name: str, *, until: str, words_: Words, by: str, settings=None,
            wait_s: float = write.WAIT_S, at: str | None = None,
            now_s: float | None = None) -> PutOff:
    """Put the idea `name` off until the date `until`, with the person's words. It
    stands as `later` until that moment and comes back as `idea` by itself when the
    date arrives."""
    now_s = time.time() if now_s is None else now_s
    parsed = reaching.parse(until, now_s=now_s)
    if reaching.kind_of(parsed) != reaching.DATE:
        raise BadArgument(
            f"--later {until!r} is not a date",
            "give a date such as 2027-01-15, 2027-01-15T09:00, 3d or 12h")
    reach = reaching.read(parsed, now_s=now_s)
    if reach.answer == reaching.COME:
        raise Refused([Unmet(
            f"--later {until!r} ({times.moment(parsed)}) has already passed",
            f"give a future date: moxi rounds idea {name} --later DATE --said TEXT")])
    project, slug = folders.split(name)
    settings = own.load() if settings is None else settings
    home = folders.home(project, settings)
    name = f"{home.project}/{slug}"

    def is_an_idea(view):
        return _not_an_idea(view.state, name, "cannot be put off as an idea")

    entry = write.Entry("idea.later", {"until": parsed, **words_.fields()})
    try:
        written = write.record(write.Where(home.project, home.rounds_dir, slug), by=by,
                               gates=[is_an_idea], event=lambda view, result: entry,
                               wait_s=wait_s, at=at)
    except NoLog:
        raise NoRound(name) from None
    return PutOff(name=name, until=parsed, event=written.events[0],
                  failed=written.failed)


def take_in(name: str, *, into: str, record: str, by: str,
            words_: Words | None = None, settings=None,
            wait_s: float = write.WAIT_S, at: str | None = None) -> TakenIn:
    """Take the idea `name` into `into` (an open round or another idea): `into`
    records it as taken in (not as built), and `name` ends there as dropped while
    staying readable."""
    if not isinstance(into, str) or "/" not in into:
        raise BadArgument(f"--taken-into {into!r} is not a round or idea",
                          "name an open round or another idea as <project>/<slug>")
    src_proj, src_slug = folders.split(name)
    dst_proj, dst_slug = folders.split(into)
    settings = own.load() if settings is None else settings
    src_home = folders.home(src_proj, settings)
    dst_home = folders.home(dst_proj, settings)
    src_name = f"{src_home.project}/{src_slug}"
    dst_name = f"{dst_home.project}/{dst_slug}"
    if src_name == dst_name:
        raise BadArgument(f"an idea can't be taken into itself ({src_name})",
                          "name another open round or another idea with --taken-into")
    unmet = pointers.unmet(
        record, f"moxi rounds idea {src_name} --taken-into {dst_name} --record PTR")
    if unmet is not None:
        raise Refused([unmet])

    src_where = write.Where(src_home.project, src_home.rounds_dir, src_slug)
    try:
        src_view = write.look(src_where, wait_s=wait_s)
    except NoLog:
        raise NoRound(src_name) from None
    src_err = _not_an_idea(src_view.state, src_name, "cannot be taken into another entry")
    if src_err is not None:
        raise Refused([src_err])

    dst_where = write.Where(dst_home.project, dst_home.rounds_dir, dst_slug)

    def target_takes_idea(view):
        if view.state.status in (states.OPEN, states.IDEA):
            return None
        return Unmet(
            f"{dst_name} has ended ({view.state.status}) and cannot take in {src_name}",
            f"moxi rounds show {dst_name}")

    fields: dict[str, object] = {"idea": src_name, "record": record}
    if src_view.state.description:
        fields["description"] = src_view.state.description
    if words_ is not None:
        fields["said"] = words_.said
        if words_.typed:
            fields["typed"] = True

    def take_entry(view, _result):
        if any(one.get("idea") == src_name for one in view.state.taken_in):
            return None
        return write.Entry("idea.taken_in", fields)

    try:
        written = write.record(dst_where, by=by, gates=[target_takes_idea],
                               event=take_entry, wait_s=wait_s, at=at)
    except NoLog:
        raise NoRound(dst_name) from None
    taken_event = (written.events[0] if written.events else next(
        one for one in written.view.state.taken_in if one.get("idea") == src_name))
    dropped = dropping.drop(src_name, by=dropping.LEAD, record=record, run_by=by,
                            taken_into=dst_name, settings=settings,
                            wait_s=wait_s, at=at)
    return TakenIn(name=src_name, into=dst_name, event=taken_event, dropped=dropped)


def _not_an_idea(state: states.State, name: str, what: str) -> Unmet | None:
    """Why the round `name` of `state` is no idea, for a verb that only an idea takes;
    None for an idea."""
    if state.status == states.IDEA:
        return None
    if states.ended(state.status):
        return Unmet(f"{name} was {ending.how(state)}, so it is no idea and {what}",
                     f"moxi rounds show {name}")
    since = "has had its go" if state.started is not None else "was opened as a round"
    return Unmet(f"{name} {since}, so it is no idea and {what}",
                 f"moxi rounds show {name}")


# -- a drop ---------------------------------------------------------------------------------

def drop(name: str, *, words_: Words, by: str, settings=None,
         wait_s: float = write.WAIT_S, at: str | None = None) -> dropping.Dropped:
    """Drop the idea `name` with the person's words: they are kept as a note, and the
    idea is dropped as the operator's drop, with their pointer. Raises `Refused` for a
    round that is no idea."""
    project, slug = folders.split(name)
    settings = own.load() if settings is None else settings
    home = folders.home(project, settings)
    name = f"{home.project}/{slug}"

    def is_an_idea(view):
        return _not_an_idea(view.state, name, "is dropped with moxi rounds drop "
                                              f"{name} --by lead|operator --record PTR")

    try:
        write.record(write.Where(home.project, home.rounds_dir, slug), by=by,
                     gates=[is_an_idea],
                     event=lambda view, result: write.Entry("idea.noted",
                                                            words_.fields()),
                     wait_s=wait_s, at=at)
    except NoLog:
        raise NoRound(name) from None
    return dropping.drop(name, by=dropping.OPERATOR, record=words_.record, run_by=by,
                         settings=settings, wait_s=wait_s, at=at)


# -- the go ---------------------------------------------------------------------------------

@dataclass(frozen=True)
class Went:
    """The round's name and first step, the events written and any after-write failures."""

    name: str
    step: str | None
    events: tuple[dict, ...] = ()
    failed: tuple = ()

    @property
    def again(self) -> bool:
        """Whether the go was given before."""
        return all(event["type"] != "round.started" for event in self.events)


def go(name: str, *, words_: Words | None, by: str, checklist=None, broken: str | None = None,
       proof: str | None = None, description: str | None = None, origin=None,
       request=None, settings=None, wait_s: float = write.WAIT_S,
       at: str | None = None) -> Went:
    """Record a go and, if supplied, append the worker entries from `request`.

    The request sees the round under lock with the go's entries already folded.
    `description` opens a new round, and `origin` records where the go came from.
    The gates take the same checklist and proof as a go on an existing idea.
    """
    project, slug = folders.split(name)
    small_fixes.check_broken(broken, proof, None)
    settings = own.load() if settings is None else settings
    home = folders.home(project, settings)
    name = f"{home.project}/{slug}"
    where = write.Where(home.project, home.rounds_dir, slug)
    round_dir = home.round_dir(slug)
    again = f"moxi rounds go {name} {GO_WORDS}"
    if description is not None and not description.strip():
        raise BadArgument("--description is empty", f"{again} --description TEXT")
    flow = own.new_round_flow(settings, home.project)
    steps = flows.read(settings).get(flow)
    marked = None if checklist is None else tuple(dict.fromkeys(checklist))
    asked = (words_.record if words_ is not None and steps is not None
             and not flows.has(steps, DESIGN)
             and broken is None and not marked
             and small_fixes.is_grouped(settings, home.project) else None)
    at = log.stamp() if at is None else at

    def gates(view):
        if description is not None:
            if view.events:
                return Unmet(f"{name} already has a description", again)
            if (round_dir / opening.NOTE_FILE).exists():
                return Unmet(f"{round_dir} already holds a round note",
                             f"pick another slug and run {again}")
        elif view.state.started is not None and not states.ended(view.state.status):
            return None
        elif (unmet := _not_an_idea(view.state, name, "takes no go")) is not None:
            return unmet
        if words_ is None:
            raise BadArgument("the person's words are required for the first go", again)
        if steps is None:
            return Unmet(f"the flow setting of {home.project} names {flow!r}, "
                         f"which is no flow; the config's flows are "
                         f"{', '.join(flows.read(settings))}",
                         f"name one in rounds' config as the flow of {home.project}, "
                         f"then {again}")
        return opening.starting_unmet(name=name, project=home.project, flow=flow,
                                      steps=steps, marked=marked, broken=broken,
                                      proof=proof, asked=asked, group=None,
                                      settings=settings, again=again, go=True)

    def started(view, _result):
        if view.state.started is not None:
            return request(view) if request else None
        entries = []
        recorded_steps = flows.recorded(steps)
        if description is not None:
            round_dir.mkdir(parents=True, exist_ok=True)
            entries.append(write.Entry("round.opened", {
                "description": description, "flow": flow, "steps": recorded_steps,
                "ruling_search": True, "idea": True, "whose": PERSON}))
        ruling_id = ruling.next_id("C", view.state.rulings)
        entries.append(write.Entry("ruling.recorded", {
            "id": ruling_id, "text": f"Go: {description or view.state.description}",
            "record": words_.record, "kind": ruling.SUBSTANCE,
            "stages": ruling.EVERY_STAGE, "said": words_.said,
            "said_from": heard.TYPED if words_.typed else heard.MESSAGE}))
        fields = {**words_.fields(), **(origin or {}), "ruling": ruling_id,
                  "flow": flow, "steps": recorded_steps}
        if view.state.for_round is not None:
            fields["parent"] = view.state.for_round
        if marked is not None:
            fields["marked"] = list(marked)
        fields.update(small_fixes.opened_fields(settings=settings, group=None,
                                                broken=broken, proof=proof,
                                                asked=asked))
        entries.append(write.Entry("round.started", fields))
        if marked and not flows.has(steps, DESIGN):
            move = stepping.judge_from(flow, recorded_steps, stepping.FULL, settings)
            entries.append(write.Entry("flow.changed", {
                "was": flow, "flow": move.flow, "steps": flows.recorded(move.steps),
                "by": stepping.LEAD, "marked": list(marked)}))
        if request:
            pending = [*view.events, *(
                {**entry.fields, "type": entry.type, "at": at, "actor": by,
                 "n": len(view.events) + number}
                for number, entry in enumerate(entries, 1))]
            entries.extend(request(replace(view, state=states.fold(pending))))
        return entries

    try:
        written = write.record(where, by=by, gates=[gates], event=started,
                               opens=description is not None, wait_s=wait_s, at=at)
    except NoLog:
        raise NoRound(name) from None
    after = states.fold(list(written.round_events))
    return Went(name=name, step=first_step(after.steps), events=written.events,
                failed=written.failed)


def first_step(steps) -> str | None:
    """The first step of the flow `steps` hold, or None for none."""
    for entry in steps or ():
        if isinstance(entry, Mapping) and isinstance(entry.get("step"), str):
            return entry["step"]
    return None


def went_lines(went: Went) -> list[str]:
    """What the go answers: that it is recorded and that nobody is on it yet, then what
    comes next, from the round's first step."""
    name, step = went.name, went.step
    lines = [f"Go is recorded: {name}. Nobody is on it yet."]
    if step is None:
        lines.append(f"Next: its flow has no step; see it with moxi rounds show {name}")
    elif flows.STEPS.get(step) == flows.ROUND:
        lines += [f"Next: take the {step} in this session: moxi rounds claim {name} "
                  f"--step {step}",
                  f"What the {step} needs: moxi rounds next {name}"]
    else:
        lines.append(f"Next: its first step, {step}, is a stage's: what it needs: "
                     f"moxi rounds next {name}")
    return lines


__all__ = ["ENTRY", "DOOR", "PERSON", "AGENT", "QUEUE_JOB", "SUBAGENT", "TELL_FOR",
           "Words", "pointer", "words", "newest", "later_until", "item", "unheard",
           "heard_unmet", "Noted", "PutOff", "TakenIn", "note", "put_off", "take_in",
           "drop", "Went", "go", "first_step", "went_lines"]
