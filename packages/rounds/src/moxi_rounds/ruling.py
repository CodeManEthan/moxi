"""Recording a ruling: what the operator decided, in a sentence, with where it was said.

`rule("<project>/<slug>", text=..., record=..., by=...)` appends one `ruling.recorded`
event through the write path and returns the ruling as recorded.

**Where it goes.** A round's ruling is `C<n>` in the round's log. A standing ruling, one
meant to last past a round, is `S<n>` in the project's log, the project's register: it is
recorded with `standing=True` on a round, or by naming a project and no round. Each log
numbers its own rulings from 1. A standing ruling recorded from a round takes the round's
lock and then the project's, and appends to the project's log only.

**The pointer.** Every ruling is the operator's, so every one carries a pointer to where
the operator said it, one token of a shape `pointers` knows. A ruling with no pointer, or
one of no known shape, is refused with nothing written.

**The two kinds.** A ruling of substance (`SUBSTANCE`) says what is built. An act on the
process (`PROCESS`) changes a record: a skip, a park, a withdrawal and the like. The kind
is a field of the event. A plain ruling, a sentence that rules no item, is of substance.

**What it applies to.** A round's plain ruling applies to every stage of the round
(`EVERY_STAGE`), or to the stages it names, each a stage the round has. A standing ruling may name a scope: repos, as
project keys, each with a path glob or without.

**Forms.** What is ruled is a `Form`: the kind, the item, the form's own event fields and
its own gates. `_plain` builds the form of a plain
ruling. A ruling of an item is built by the first function of `_ITEM_FORMS` that knows
the item.

**Questions.** Four items are a question of the round, `Q<n>`, or of the project,
`P<n>`. The question's id alone is its answer, a ruling of substance whose sentence is
the answer and which applies to the stages the question held up. An answer may name,
with `chose`, the key of the option the operator chose, one the question offers when it is
answered; it then needs no sentence of its own, and the option's line is the sentence
recorded. `park:Q<n>` sets it
aside, until a stage is finished or a round is closed when `until` says so;
`narrow:Q<n>=LIST` makes it hold up fewer stages, or `none`; `withdraw:Q<n>` takes it
back. Those three are acts on the process. A question that is already ruled or
withdrawn takes none of the four.

**Skips and the flow.** `skip:<step>`, or `skip:<step>:<stage>` for a step of one
stage, says the step is not done; `skips` has what may be skipped and what a skip of
the questions step lets its stage past. `skip-action:<stage>=<id>` says one finish
action is not run for one stage and counts as done. `skip-precheck:<stage>` lets one
stage's check run without the pre-check's gate. `skip-ci-wait:<stage>` lets one stage
land without waiting for its project's CI, and covers nothing else. `credit:<stage>` is
the operator's word that what the target gained under the head of the stage's open build
is the build's work, taken only for a build `unclear` because its target was
fast-forwarded with no reading of the build's (`builds.credit_refusal`); it records the
head it credits, and the build reads `merged` from then on, owing all a merged build
owes. It is taken back with `revoke:`, never replaced. `flow:<name>` moves the round to
another flow, with that flow's steps as the config has them then; `stepping` has the
rules. A change of flow is corrected by another change of flow, and is neither replaced
nor taken back. Both are acts on the process, of a round.

**One write.** A ruling is one `ruling.recorded` event, whatever it changes. A ruling
of a question names the question and holds what it becomes (its state, what a parked
one waits for, what it holds up), and the fold changes the question from that event
alone. An answer to a level question (`level_asks`) that chose an option also sets the
level of every build the question was put for, and so does an answer to a hurry question,
at the level its option names, with a `build.level` line each in the
same append, and moves those waiting in the merge queue. So a verb stopped right after
its append has recorded the whole ruling, and run again it is refused as already ruled.

**Kinds.** `kind:KIND` opens a kind that needs the operator's ruling to the round's
builds (`kind_guards.ruled`): an act on the process, of a round, for a configured kind
that declares `needs_ruling`. It may be ruled again; `revoke:` takes one back.

**The round's kind.** A round's own ruling of substance, a plain one or an answer to a
question, may give the kind the round's work goes in at (`build_kind`), which goes in
its event beside its `kind`. The kind's guards that read no stage run first
(`kind_guards.refusals`), and what the kind asks goes in the same append
(`level_asks.round_asks`): the level question when its level asks and no yes is on
record, and the hurry question when the ruling's words (`said`, the ask included, or
its sentence) hold a hurry word (`hurry_words`) and the kind's level is the plain one or
a lower one. It is refused, with nothing written, on a project, beside `standing`, on
an act on the process, a decision or a switch, on an answer to a level or hurry question
(whose answer sets the level itself), and on a round that has ended, a replacement
included. The returned ruling says what the round's kind is once it is written
(`level_asks.round_kind`), whenever the ruling gives a kind, replaces or takes back one
that gave one, or answers a level or hurry question. A caller that asks for a kind
(`asks_kind`, which the command line passes) is refused a plain ruling of the round, with
nothing written and the kinds configured listed, that gives none while the round owes one
(`level_asks.owes_kind`: a stage not yet commissioned and no ruling that names a kind
standing); an answer, a replacement, a ruling of an item and a standing ruling are never
refused for want of one, and once a kind stands no ruling needs it again. A plain ruling
of the round, a replacement included, and an answer to one of its questions return, while
the round has a kind and a stage not yet commissioned, the line that says the level the
round's work goes in at (`level_asks.goes_in_at`), read from the log as written.

**Corrections.** A ruling may replace an earlier one, or take one back; `corrections`
has the rules. To replace, the same thing is ruled again with `supersedes`, the id of
the ruling it replaces: a question's answer, parking, narrowing or withdrawal, or a
ruling that stands on its own, which any other such ruling may replace. A second ruling
of a thing that does not name the first is refused. `revoke:C<n>` (`revoke:S<n>` on a
project) takes a ruling back and puts nothing in its place: an answered question is
open again, and a parked, narrowed or withdrawn one reads as its other changes leave
it. Both rulings stay in the log. A correction recorded on a round that was closed or
dropped is recorded and reopens nothing. Any other ruling of such a round's own is
refused: it would be new work, and that is for a new round.

**Decisions.** `B2.M1=accept` or `B2.M1=reject` rules a decision a report declared
(`decisions`): of substance, applying to no stage, with or without a sentence. A
second ruling of it replaces the first and names it, and one taken back leaves the
decision open. A ruling of a decision the lead settled replaces the settlement and
names its line (`settlement`).

**Switches.** `N3=on` or `N3=off` is the operator's answer for a switch (`switches`):
`on` pre-approves it, `off` keeps it off. It is of substance, applies to no stage, and
takes a sentence or none. A second ruling of it replaces the first and names it, and
one taken back leaves the switch with no answer.

**The operator's words.** `said` holds what the operator said, and the ask it answered,
up to `SAID_MAX_CHARS` characters. On a ruling whose pointer is a comms message it is
that message's words, copied by rounds (`heard`): the message is read before any lock is
taken, a `said` given beside such a pointer is refused, and a message rounds can't read
refuses the ruling. On a ruling with any other pointer it is what whoever heard the
operator wrote down, stored as given. The event's `said_from` says which, `message` or
`typed` (`heard.MESSAGE`, `heard.TYPED`); an event written before it has none. A ruling
given with a sentence (`text`) is worded by whoever records it, so it is refused without
the operator's words, with the cure for why the message carries none. A pick (an answer by
`chose` alone, or a decision's `accept` or `reject`), a switch's answer and an act on the
process are recorded without them, with a note saying why none were copied. A pick keeps
its ask and answer in its record: the question's or the decision's sentence and the
option. An answer by an earlier ruling (`answered_by`) carries that ruling's words and
where they came from, read from its log, not from the message again.

**Words that widen it.** A ruling given with a sentence (`text`) is checked for the
entries of the `widening_words` setting of its project that the sentence holds and
neither its `said` nor the ask holds: the question's, decision's or switch's sentence
it answers, and the option it chose (`widening`). It is recorded all the same, with
the entries found in the event as `widens`, and the returned ruling's `warning` says
what to do. An answer by an earlier ruling carries that ruling's `widens`, and its
warning names that ruling. A pick by `chose` alone is not checked: its sentence is the
option chosen.

**Tags.** Any ruling takes tags (`tagging`), short index words stored in the event as
`tags`; none is needed, and a ruling carrying none is recorded all the same. An answer
to a question, by a sentence, a key it chose or an earlier ruling, takes the
question's tags and then any given, each once; a ruling of a decision takes only those
given. What is carried is refused past `tagging.MAX_TAGS`. A ruling's tags are changed
later by `mark --tags` (`marking.tag`), which writes no ruling.

The returned ruling holds the sentence as the appended event has it, the operator's
words kept with it, and the sentence of the question or decision it answers with the
option it chose.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field

from . import (answering, builds, corrections, decisions, ending, folders, heard,
               kind_guards, level_asks, levels, open_builds, pointers, questions, skips,
               stages, stepping, switches, tagging, widening, write)
from . import options as choices
from . import settings as own
from . import state as states
from .errors import BadArgument, NoLog, NoRound, Refused, RoundsError, Unmet
from .gitreads import Git

#: The kind of a ruling that says what is built.
SUBSTANCE = "substance"
#: The kind of a ruling that changes a record of the process.
PROCESS = "process"

#: What `stages` holds for a ruling that applies to every stage of its round.
EVERY_STAGE = "all"

#: The length, in characters, past which a ruling gets a note that it is long.
LONG = 400

#: The most characters `said` holds: the ask and what the operator said to it, a quote
#: and not a transcript.
SAID_MAX_CHARS = 2000

#: How a command line asks for a sentence: with the operator's words beside it, which
#: a ruling given with a sentence needs, from the comms message `PTR` names or else
#: given with `--said`.
TEXT_AND_SAID = corrections.TEXT_AND_SAID

#: A stage's id.
STAGE = questions.STAGE

# Where a printed command takes the kind of the round's work, which the round owes.
_KIND_FLAG = " --build-kind KIND"

# What `PTR` is, for a fix that names it in a sentence and shows no `--record PTR`.
_PTR_IS = ", where PTR is the pointer given to --record"

# A project's key, as the projects list writes one.
_KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_ID = corrections.ID


@dataclass(frozen=True)
class Asked:
    """What a call to `rule` gave, as a form's builder reads it: the round's or the
    project's `name`, whether the ruling is `standing`, the `text` as given (None when
    there was none), and the `stages` named, parsed (None when none were). `slug` is the
    round's, None for a ruling on a project. `record` is the pointer as given, `until`
    what a parking waits for, `scoped` whether a scope was given, `chose` the key
    of the option an answer names, and `supersedes` the id of the ruling this one
    replaces. `at` is the time the ruling is recorded at, when the call fixed one
    before taking the lock; None when the append stamps it. `settings` are rounds'
    settings as the call read them. `build_kind` is the kind given for the round's work,
    and `asks_kind` whether the caller asks for one where the round owes it
    (`_owes_kind`)."""

    name: str
    standing: bool
    text: str | None
    stages: tuple[str, ...] | None
    slug: str | None = None
    record: str | None = None
    until: str | None = None
    scoped: bool = False
    chose: str | None = None
    supersedes: str | None = None
    at: str | None = None
    settings: object = None
    build_kind: str | None = None
    asks_kind: bool = False


@dataclass(frozen=True)
class Form:
    """One thing that is ruled: its `kind` (`SUBSTANCE` or `PROCESS`), the item it
    `rules` (None for a ruling that stands on its own), the event `fields` that are the
    form's own, and the `gates` it adds, each as the write path calls one. `found`
    gives the fields that depend on what the logs hold: it is called with what was read
    under the lock, once every gate holds. Whatever the ruling changes is said in its
    own fields, which the fold reads: a form makes no other event."""

    kind: str
    rules: str | None = None
    fields: Mapping[str, object] = field(default_factory=dict)
    gates: tuple[write.Gate, ...] = ()
    found: Callable[[write.View], Mapping[str, object]] | None = None


@dataclass(frozen=True)
class Ruled:
    """A ruling as recorded: its `id`, the `name` of the round or project it was
    recorded on, whether it is `standing`, its `text` read back from the event, and the
    `event` itself. `long` says the text is past `LONG` characters. `ended` is how the
    round had ended, `closed` or `dropped`, when the ruling corrects one of its own:
    the correction is recorded and the round stays as it ended. `answers` is the
    question or decision it answers and the option it chose, as `answering.of_item`
    gives them, None for a ruling that answers none, and `asked_by` who asked the
    question. `failed` pairs each after-append callback that raised with what it raised.
    `note` says why no words were copied from the comms message the ruling points at,
    None when they were or it points at none. `goes_in_at` is read from the log as
    written, never from the kind the call gave."""

    id: str
    name: str
    standing: bool
    text: str | None
    event: dict
    long: bool = False
    ended: str | None = None
    answers: dict | None = None
    failed: tuple[tuple[Callable, Exception], ...] = ()
    #: Who asked the question an answer is to, None when it answers none or a decision.
    asked_by: str | None = None
    note: str | None = None
    #: Whether the ruling bears on its round's kind, and that kind once it is written.
    kind_bears: bool = False
    round_kind: level_asks.RoundKind | None = None
    #: The questions its kind put, and the open ones it named instead of putting more.
    kind_put: tuple[str, ...] = ()
    kind_named: tuple[str, ...] = ()
    #: Why an option it chose set no level, None when it did or chose none.
    kind_note: str | None = None
    #: The line that says the level the round's work goes in at
    #: (`level_asks.goes_in_at`), for a plain ruling of the round or an answer to one
    #: of its questions while it has a stage not yet commissioned and a kind; else None.
    goes_in_at: str | None = None

    @property
    def holder(self) -> str:
        """The round or project whose log holds the ruling, which with its id names
        it: the project for a standing ruling, wherever it was recorded from."""
        return self.name.partition("/")[0] if self.standing else self.name

    @property
    def said(self) -> str | None:
        """The operator's words kept with the ruling, as the event holds them; None
        when none were given."""
        return self.event.get("said")

    @property
    def said_from(self) -> str | None:
        """Where `said` came from, `heard.MESSAGE` or `heard.TYPED`; None when the
        ruling keeps no words, or keeps them from before rounds said where from."""
        return self.event.get("said_from")

    @property
    def widens(self) -> tuple[str, ...]:
        """The words its sentence says that neither the operator's words nor the ask
        say, as the event's `widens` lists them; empty when it lists none."""
        return tuple(self.event.get("widens") or ())

    @property
    def warning(self) -> str | None:
        """What `rule` warns of a ruling whose event lists `widens`, naming the earlier
        ruling an answer by `answered_by` carries them from; None when it lists none."""
        return widening.warning(self.id, self.widens,
                                carried_from=self.event.get("answered_by"))


def rule(target: str, *, by: str, record: str | None = None, text: str | None = None,
         reason: str | None = None, standing: bool = False, scope: str | None = None,
         stages: str | None = None, item: str | None = None,
         until: str | None = None, chose: str | None = None,
         supersedes: str | None = None, said: str | None = None,
         answered_by: str | None = None, tags: str | Iterable[str] | None = None,
         build_kind: str | None = None, asks_kind: bool = False, settings=None,
         wait_s: float = write.WAIT_S, at: str | None = None) -> Ruled:
    """Record one ruling on `target`, a round `<project>/<slug>` or a project's key, and
    return it as recorded.

    - `by`: who records it, the event's actor.
    - `record`: the pointer to where the operator said it.
    - `text`: the sentence. A plain ruling needs one.
    - `reason`: why, in short.
    - `standing`: on a round, record it in the project's register. A ruling on a project
      is always standing.
    - `scope`: a standing ruling's repos and paths, `KEY` or `KEY:GLOB`, several
      separated by commas.
    - `stages`: the stages of the round a round's ruling applies to, `B2,B3`; every stage
      when left out.
    - `item`: what is ruled, or None for a plain ruling: a question's id for its
      answer; `park:`, `narrow:` or `withdraw:` and the question; or `revoke:` and
      the id of a ruling, to take that ruling back; `skip:` and a step, with `:` and
      a stage for a step of one stage; `flow:` and a flow's name, to move the round
      to that flow; `unstage:` and a stage, to take it out of the plan; `unafter:`,
      a stage, `=` and a stage it waits for, to take that wait off.
    - `until`: with `park:`, what the question waits for: a stage of the round, `B2`,
      or another round, `round:<project>/<slug>`.
    - `chose`: with a question's id, the key of the option the operator chose. With no
      `text`
      the option's line is the sentence recorded.
    - `supersedes`: the id of the earlier ruling of the same thing that this one
      replaces, `C<n>` for a round's own and `S<n>` for one in the register.
    - `said`: the operator's words, and the ask they answered where no question on
      record holds it, as whoever heard them wrote them; up to `SAID_MAX_CHARS`
      characters. Refused beside a comms pointer, whose message gives them. A ruling
      given with `text` needs the words, unless `answered_by` names the earlier ruling
      whose sentence and pointer are the answer.
    - `answered_by`: with a question's id, the earlier ruling whose sentence answers
      it: `C<n>` of the same round, `S<n>` of the project's register, or
      `<project>/<slug>:C<n>` of another round. The answer recorded is `Answered by
      <REF>: <its sentence>`, with that ruling's own pointer as its record and its
      `said` and `said_from`, so no `text`, `chose`, `record` or `said` goes with it.
    - `tags`: the ruling's tags, `a,b` as `--tags` takes them or a list; none when left
      out or empty. An answer to a question takes the question's tags before them.
    - `build_kind`: the kind the round's work goes in at, a configured kind, on a
      round's own plain ruling or answer to a question.
    - `asks_kind`: refuse a plain ruling of the round, one with no item, not standing
      and replacing none, that gives no `build_kind` while the round owes a kind
      (`level_asks.owes_kind`) and `settings` configure kinds; and print
      `--build-kind KIND` in the commands its other refusals print. The command line
      asks it; every other caller is refused nothing for want of a kind.
    - `settings`: rounds' settings as `settings.load()` gives them, read now when left
      out.
    - `wait_s`: how long to wait for each lock; `at`: the event's time.

    Raises `BadName` or `BadArgument` for a value that can't be used, a ruling given with
    `text` and none of the operator's words and a `said` beside a comms pointer among
    them, `UnknownProject` or
    `NoFolder` for a project with no rounds folder, `NoRound` for a round that was never
    opened, and `Refused` when a gate does not hold, the pointer's among them: a stage named that
    the round does not have, an item
    that names no question, a comms message that can't be read (`heard.of_message`), a
    question already ruled or withdrawn, a skip of a step
    that is never skipped or that the round's flow does not have, a flow the config
    does not have or that the round follows already, a stage to take out that has
    an open or finished build or that left already, a wait a stage does not have, a
    credit of a build that is not unclear by a fast-forward with no reading, a
    key the
    question does not offer, a second ruling of a thing that does not name the first,
    a correction of a ruling that is of the other log, that the log does not hold,
    that no longer stands, or that rules another thing, and an answer that would carry
    more than `tagging.MAX_TAGS` tags with its question's, and with `asks_kind` a
    plain ruling that gives no kind in a round that owes one, which lists the kinds
    configured. A refusal leaves both logs as they were.
    """
    if not isinstance(target, str) or not target.strip():
        raise BadArgument("nothing says what the ruling is on",
                          "name a round as <project>/<slug>, or a project by its key")
    project, slug = folders.split(target) if "/" in target else (target, None)
    standing = standing or slug is None
    if reason is not None and not reason.strip():
        raise BadArgument("--reason says nothing", "give the reason, or leave --reason "
                                                   "out")
    if scope is not None and not standing:
        raise BadArgument("--scope is for a standing ruling, and this one is the "
                          "round's own", "add --standing, or leave --scope out")
    if stages is not None and standing:
        raise BadArgument("--stages names stages of a round, and a standing ruling is "
                          "the project's", "leave --stages out, or record the ruling on "
                                           "the round without --standing")
    if said is not None and not said.strip():
        raise BadArgument("--said says nothing",
                          "give the operator's words as whoever heard them wrote them, "
                          "or leave --said out")
    if said is not None and len(said) > SAID_MAX_CHARS:
        raise BadArgument(f"--said is {len(said)} characters, past the "
                          f"{SAID_MAX_CHARS} a ruling keeps",
                          "quote only the ask and what the operator said to it: it is "
                          "a quote, not a transcript")
    from_message = answered_by is None and pointers.shape(record) == pointers.COMMS
    if said is not None and from_message:
        raise BadArgument(f"said comes from comms message {pointers.number(record)}",
                          "leave --said out (your own account goes in --reason)")
    if until is not None and not (item or "").startswith(_PARK):
        raise BadArgument("--until says what a parked question waits for",
                          f"give it with {_PARK}Q<n>, or leave --until out")
    if chose is not None and not _QUESTION.fullmatch(item or ""):
        raise BadArgument("--chose names the option the operator chose in answer to a "
                          "question",
                          "give it with the question's id, Q<n>, or leave --chose out")
    if build_kind is not None:
        _gives_a_kind(build_kind, slug=slug, standing=standing, item=item)
    if supersedes is not None:
        if not _ID.fullmatch(supersedes):
            raise BadArgument(f"--supersedes {supersedes!r} is not a ruling's id",
                              "name the ruling this one replaces: C<n> for a round's "
                              "own, S<n> for one in the project's register")
        if supersedes.startswith("S") != standing:
            # The id is a ruling's, of the other log: a refusal, as it is for a mark
            # that names a ruling by the wrong holder.
            where = (f"{project}/<slug>" if slug is None
                     else target if standing else project)
            raise Refused([Unmet(
                f"{supersedes} is {_whose(supersedes)}, and this ruling is "
                f"{_whose('S' if standing else 'C')}: a ruling replaces one in its "
                "own log",
                f"moxi rounds rule {where}{TEXT_AND_SAID} --supersedes {supersedes} "
                "--record PTR")])
    scoped = None if scope is None else parse_scope(scope)
    staged = None if stages is None else parse_stages(stages)
    given_tags = (() if tags is None else tagging.parse(tags) if isinstance(tags, str)
                  else tagging.checked(tags))
    settings = own.load() if settings is None else settings
    said_from = None if said is None else heard.TYPED
    # The sentence as given, which the widening check reads; an answer by an earlier
    # ruling takes none and carries that ruling's `widens`.
    worded = text
    carried: tuple[str, ...] = ()
    if answered_by is not None:
        text, record, said, said_from, carried = _answered_by(
            target, item, answered_by, text=text, chose=chose, record=record, said=said,
            settings=settings)
    home = folders.home(project, settings)
    flags = (() if worded is None
             else tuple(own.round_setting(settings, home.project, "widening_words")))
    name = home.project if slug is None else f"{home.project}/{slug}"
    asked = Asked(name=name, standing=standing, text=text, stages=staged, slug=slug,
                  record=record, until=until, scoped=scope is not None, chose=chose,
                  supersedes=supersedes, at=at, settings=settings, build_kind=build_kind,
                  asks_kind=asks_kind)
    form = _form(item, asked)
    note = None
    if from_message:
        # Read before any lock is taken: no comms call is made under the round's.
        got = heard.of_message(record)
        if got.said is not None:
            said, said_from = got.said, heard.MESSAGE
        elif text is not None:
            raise BadArgument(
                "a ruling given with --text is worded by whoever records it, and needs "
                f"the operator's words with it; comms message {got.message} carries "
                f"none that count: {got.why}",
                f"{got.fix}; an answer that is one of the question's options is "
                "--chose K with no --text")
        else:
            note = (f"no words of the operator's were copied from comms message "
                    f"{got.message}: {got.why}")
    if text is not None and said is None and answered_by is None:
        # The sentence is the recorder's wording, so the operator's own words go with it.
        # An answer by an earlier ruling copies that ruling's sentence and pointer.
        raise BadArgument(
            "a ruling given with --text is worded by whoever records it, and needs the "
            "operator's words with it",
            "add --said SAID: what the operator said, and the ask it answered where no "
            "question on record holds it, copied as whoever heard the operator wrote "
            "them; an answer that is one of the question's options is --chose K with "
            "no --text")
    # The command that records it, with the sentence only where the form has one.
    kind_given = "" if build_kind is None else f" --build-kind {build_kind}"

    def command(kind_flag: str) -> str:
        if answered_by is not None:
            return (f"moxi rounds rule {name} {item} --answered-by {answered_by.strip()}"
                    f"{kind_flag}"
                    f"{' --standing' if standing and slug is not None else ''}")
        return (f"moxi rounds rule {name}{'' if item is None else ' ' + item}"
                f"{'' if chose is None else ' --chose ' + chose}"
                f"{TEXT_AND_SAID if 'text' in form.fields else ''}{kind_flag} "
                f"--record PTR{' --standing' if standing and slug is not None else ''}")

    again = command(kind_given)

    def owed(view) -> bool:
        # Only a plain ruling of the round, from a caller that asks, owes a kind.
        return item is None and _owes_kind(view, asked)

    corrects = supersedes is not None or (item or "").startswith(corrections.REVOKE)
    gates = [*form.gates]
    if (not corrects or build_kind is not None) and not standing:
        # A correction changes what is read and reopens nothing, so an ended round
        # takes it; so does the answer for an open switch of its landed work. Any
        # other ruling of the round's own is new work, and so is a kind given to its
        # work.
        answers_a_switch = None if build_kind is not None else switches.item(item)
        gates.insert(0, ending.takes_new_work(name, "a new ruling")
                     if answers_a_switch is None
                     else switches.takes_settling(name, answers_a_switch, "a new ruling"))
    if build_kind is not None:
        gates += _kind_gates(build_kind, form, name=name, settings=settings,
                             again=again)

    def gives_a_kind(view):
        if not owed(view):
            return None
        return Unmet(f"{name} has stages not yet commissioned and no kind for its work; "
                     "the kinds are: "
                     f"{kind_guards.listed(kind_guards.configured(settings))}",
                     command(_KIND_FLAG))

    gates.append(gives_a_kind)
    hurry_words = (() if build_kind is None
                   else tuple(own.round_setting(settings, home.project, "hurry_words")))
    asks: list[level_asks.Asks] = [level_asks.Asks()]
    if supersedes is not None:
        gates.append(corrections.replaces(
            supersedes, form.rules, name=name, again=again,
            held=lambda view: view.project_state if standing else view.state))
    ended: list[str | None] = [None]
    answers: list[dict | None] = [None]
    asked_by: list[str | None] = [None]

    def has_a_pointer(view):
        fix = command(_KIND_FLAG) if owed(view) else again
        if record is None:
            return Unmet(
                "a ruling is the operator's and needs a pointer to where the operator "
                "said it; "
                f"PTR below is one token: {pointers.SHAPES}", fix)
        return pointers.unmet(record, fix)

    def carried_tags(view) -> tuple[str, ...]:
        # An answer to a question takes the question's tags, then the ones given.
        held = view.project_state if standing else view.state
        asked_as = (questions.find(held, form.rules)
                    if form.kind == SUBSTANCE and _QUESTION.fullmatch(form.rules or "")
                    else None)
        return tagging.merged(() if asked_as is None else asked_as.tags, given_tags)

    def tags_fit(view):
        carried = carried_tags(view)
        if len(carried) <= tagging.MAX_TAGS:
            return None
        return Unmet(f"{form.rules} carries tags and the ruling would carry "
                     f"{len(carried)} with the ones given ({tagging.shown(carried)}), past "
                     f"the {tagging.MAX_TAGS} a ruling carries",
                     f"{again} --tags LIST, LIST naming only tags the question does not "
                     "carry, or fewer")

    def recorded(view, result):
        held = view.project_state if standing else view.state
        fields = {"id": next_id("S" if standing else "C", held.rulings),
                  **form.fields, **(form.found(view) if form.found else {}),
                  "record": record, "kind": form.kind}
        if form.rules is not None:
            fields["rules"] = form.rules
        if reason is not None:
            fields["reason"] = reason
        if scoped is not None:
            fields["scope"] = scoped
        if supersedes is not None:
            fields["supersedes"] = supersedes
        if said is not None:
            fields["said"] = said
        if said_from is not None:
            fields["said_from"] = said_from
        if answered_by is not None:
            fields["answered_by"] = answered_by.strip()
        index_tags = carried_tags(view)
        if index_tags:
            fields["tags"] = list(index_tags)
        # The question or decision as the operator was asked it, and the option
        # chosen, go with the ruling to whoever recorded it.
        answers[0] = answering.of_item(form.rules, fields.get("chose"), held)
        asked = (() if answers[0] is None
                 else (answers[0]["text"], answers[0].get("line")))
        widens = (carried if answered_by is not None
                  else widening.widens(worded, flags, said=said, asked=asked))
        if widens:
            fields["widens"] = list(widens)
        if _QUESTION.fullmatch(form.rules or ""):
            asked_as = questions.find(held, form.rules)
            asked_by[0] = None if asked_as is None else asked_as.by
        if (corrects or switches.item(form.rules) is not None) and not standing:
            # Recorded all the same: it changes what is read, and reopens nothing.
            ended[0] = corrections.ended(view.state)
        if build_kind is not None:
            fields["build_kind"] = build_kind
            asks[0] = level_asks.round_asks(
                view.state, name=name, kind=kind_guards.configured(settings)[build_kind],
                configured=levels.configured(settings), said=said, text=text,
                hurry_words=hurry_words, origin=record, by=by, at=at)
        # One append is the whole ruling, so a stopped verb never leaves half of one:
        # the questions its kind asks go in it too.
        entry = write.Entry("ruling.recorded", fields,
                            log=write.PROJECT if standing else write.ROUND)
        return [entry, *asks[0].entries,
                *(write.Entry(levels.LEVEL, line, log=write.ROUND)
                  for line in (result or ()))]

    def levels_set(view):
        # An answer to a level or hurry question sets the level of every build it was
        # put for.
        if standing or chose is None or not _QUESTION.fullmatch(form.rules or ""):
            return []
        question = questions.find(view.state, form.rules)
        if not (level_asks.is_level_question(question)
                or level_asks.is_hurry_question(question)):
            return []
        loaded = own.load() if settings is None else settings
        configured = levels.configured(loaded)
        lines = level_asks.answered(view.state, question, chose,
                                    ruling_id=next_id("C", view.state.rulings),
                                    record=record, by=by, configured=configured)
        for line in lines:
            build = builds.current(view.state, line["stage"])
            level_asks.move_waiting(name, line, repo=build.repo, by=by, settings=loaded,
                                    configured=configured)
        return lines

    if slug is not None and (form.rules or "").startswith(questions.UNSTAGE):
        # A stage that leaves the plan may leave the round ready: the project's first
        # use of finished lines is taken first, so the round is not filed with those
        # that were ready before it.
        from . import finished
        finished.first_use_by_act(home, slug, by=by, wait_s=wait_s)
    try:
        written = write.record(write.Where(home.project, home.rounds_dir, slug), by=by,
                               gates=[has_a_pointer, *gates, tags_fit], act=levels_set,
                               event=recorded, with_project=standing, wait_s=wait_s,
                               at=at, writes=("ruling.recorded",))
    except NoLog:
        # Only a round's log can be missing here: a project's reads as empty.
        raise NoRound(name) from None
    event = written.events[0]
    sentence = event.get("text")
    after = None if standing else states.fold(list(written.round_events))
    bears, now, kind_note = (False, None, None) if after is None else _kind_after(
        event, after, settings)
    goes = None if after is None else _goes_in_at(event, after, settings)
    return Ruled(id=event["id"], name=name, standing=standing, text=sentence, event=event,
                 long=sentence is not None and len(sentence) > LONG, ended=ended[0],
                 answers=answers[0], failed=written.failed, asked_by=asked_by[0],
                 note=note, kind_bears=bears, round_kind=now,
                 kind_put=tuple(str(one.fields["id"]) for one in asks[0].entries),
                 kind_named=asks[0].named, kind_note=kind_note, goes_in_at=goes)


def _gives_a_kind(build_kind: str, *, slug: str | None, standing: bool,
                  item: str | None) -> None:
    """Refuse a kind for the round's work where the ruling can't give one: on a project,
    beside --standing, and with an item that is not a question's answer."""
    if not build_kind.strip():
        raise BadArgument("--build-kind says nothing", "name a configured kind, or leave "
                                                       "--build-kind out")
    if slug is None or standing:
        raise BadArgument("--build-kind gives the kind of a round's work, and a standing "
                          "ruling is the project's",
                          "record it on the round without --standing, or leave "
                          "--build-kind out")
    if item is not None and not _QUESTION.fullmatch(item):
        raise BadArgument(f"--build-kind goes with a plain ruling or an answer to a "
                          f"question, and {item} is an act on the process, a decision "
                          "or a switch",
                          "record the kind with its own ruling, or leave --build-kind "
                          "out")


def _kind_gates(build_kind: str, form: Form, *, name: str, settings,
                again: str) -> list[write.Gate]:
    """The gates of a ruling that gives the round's work a kind: the kind's guards that
    read no stage, and no answer to a level or hurry question, whose answer sets the
    level itself."""
    def guards(view):
        return kind_guards.refusals(build_kind, name=name, state=view.state,
                                    settings=settings)

    def answers_no_level_question(view):
        question = questions.find(view.state, form.rules) if form.rules else None
        if not (level_asks.is_level_question(question)
                or level_asks.is_hurry_question(question)):
            return None
        return Unmet(f"{form.rules} asks the operator how urgent {name}'s work is, and "
                     "its answer sets the level itself",
                     again.replace(f" --build-kind {build_kind}", ""))

    return [guards, answers_no_level_question]


def _kind_after(event: dict, after: states.State, settings
                ) -> tuple[bool, level_asks.RoundKind | None, str | None]:
    """Whether the ruling just written bears on its round's kind (it gives one, replaces
    or takes back one that gave one, or answers a level or hurry question), the round's
    kind as the log `after` it was written gives it, and a note when the option it chose
    gives a level no longer configured."""
    corrected = event.get("supersedes") or event.get("revokes")
    was = None if corrected is None else corrections.find(after, corrected)
    question = questions.find(after, event.get("rules") or "") if event.get("rules") else None
    hurried = level_asks.is_hurry_question(question)
    bears = (bool(event.get("build_kind")) or (was is not None and bool(was.build_kind))
             or hurried or level_asks.is_level_question(question))
    if not bears:
        return False, None, None
    configured = levels.configured(settings)
    now = level_asks.round_kind(after, configured=configured,
                                kinds=kind_guards.configured(settings))
    note = None
    chose = event.get("chose")
    if hurried and chose is not None:
        gives = level_asks.hurry_levels(question).get(chose)
        if gives is not None and all(one.name != gives for one in configured):
            note = (f"{question.id}'s option {chose} gives the level {gives}, which is no "
                    "longer configured, so it sets nothing")
    return True, now, note


def _goes_in_at(event: dict, after: states.State, settings) -> str | None:
    """The line that says the level the round's work goes in at, read from the log
    `after` the ruling was written, for a plain ruling of the round (a replacement
    included) or an answer to one of its questions, while the round has a stage not yet
    commissioned and a kind; None otherwise. The settings are read only then."""
    rules = event.get("rules")
    if rules is not None and not _QUESTION.fullmatch(rules):
        return None
    if level_asks.kind_ruling(after) is None or not level_asks.has_uncommissioned(after):
        return None
    return level_asks.goes_in_at(after, configured=levels.configured(settings),
                                 kinds=kind_guards.configured(settings))


def kinds_owed(state: states.State, settings=None) -> str | None:
    """The kinds `settings` (read now when left out) configure, listed as the refusal
    for want of a kind lists them, when the round `state` owes a kind for its work
    (`level_asks.owes_kind`); None when it owes none or the settings configure none."""
    if not level_asks.owes_kind(state):
        return None
    settings = own.load() if settings is None else settings
    if not _configures_kinds(settings):
        return None
    return kind_guards.listed(kind_guards.configured(settings))


def _owes_kind(view: write.View, asked: Asked) -> bool:
    """Whether a ruling given as `asked`, of no item, must name a kind for its round's
    work: its caller asks (`asks_kind`), it gives none, it is the round's own and
    replaces none, its settings configure kinds, and the round owes one
    (`level_asks.owes_kind`)."""
    return (asked.asks_kind and asked.build_kind is None and not asked.standing
            and asked.supersedes is None and _configures_kinds(asked.settings)
            and level_asks.owes_kind(view.state))


def _configures_kinds(settings) -> bool:
    """Whether `settings` hold a table of kinds with any in it; a few callers pass
    settings that hold none."""
    try:
        return bool(settings["kinds"])
    except (KeyError, TypeError):
        return False


def _kind_flag(view: write.View, asked: Asked) -> str:
    """The `--build-kind` a printed command of a plain ruling carries: the kind given,
    `KIND` where the round owes one (`_owes_kind`), else nothing."""
    if asked.build_kind is not None:
        return f" --build-kind {asked.build_kind}"
    return _KIND_FLAG if _owes_kind(view, asked) else ""


#: A ruling an answer names as the one that answers it: `C<n>`, `S<n>`, or
#: `<project>/<slug>:C<n>`.
_ANSWERED_BY = re.compile(r"(?:(?P<elsewhere>[^\s:]+/[^\s:]+):)?(?P<id>[CS][1-9][0-9]*)")


def _answered_by(target: str, item: str | None, ref: str, *, text, chose, record, said,
                 settings) -> tuple[str, str, str | None, str | None, tuple[str, ...]]:
    """The sentence, the pointer and the operator's words of an answer that the earlier
    ruling `ref` gives: `Answered by <ref>: <its sentence>`, its own pointer, its
    `said` and `said_from` as its log holds them (None for what it keeps none of), and
    its `widens` (empty when it lists none). Raises
    `BadArgument` for what can't go with it and `Refused` for a ruling not on record, or
    replaced or taken back."""
    if not _QUESTION.fullmatch(item or ""):
        raise BadArgument("--answered-by closes a question with an earlier ruling",
                          "give it with the question's id, Q<n> or P<n>")
    for given, flag in ((text, "--text"), (chose, "--chose"), (record, "--record"),
                        (said, "--said")):
        if given is not None:
            raise BadArgument(f"{flag} goes with an answer of the operator's own; "
                              "--answered-by takes the earlier ruling's sentence and "
                              "pointer", f"leave {flag} out")
    found = _ANSWERED_BY.fullmatch(ref.strip())
    if found is None:
        raise BadArgument(f"--answered-by {ref!r} is not a ruling",
                          "name it as C<n> of the same round, S<n> of the project's "
                          "register, or <project>/<slug>:C<n> of another round")
    other, ruling_id = found["elsewhere"], found["id"]
    project, slug = folders.split(target) if "/" in target else (target, None)
    if other is not None:
        if ruling_id.startswith("S"):
            raise BadArgument(f"{ref} names a round, and S<n> is the project's register's",
                              f"name it as {ruling_id} alone")
        where = other
    elif ruling_id.startswith("S"):
        where = project
    elif slug is None:
        raise BadArgument(f"{ruling_id} is a round's ruling, and {target} is a project",
                          f"name the round: <project>/<slug>:{ruling_id}")
    else:
        where = target
    name, held, _lead = answering.read(where, settings)
    ruled = corrections.find(held, ruling_id)
    fix = corrections._listing(name, f"moxi rounds rule {target} {item} --answered-by "
                                     "<REF>")
    if ruled is None:
        raise Refused([Unmet(f"{name} has no ruling {ruling_id}", fix)])
    if not corrections.stands(ruled):
        newer = corrections.newest_replacing(held, ruling_id)
        how = (f"was replaced by {newer.id}" if newer is not None
               else f"was taken back by {ruled.revoked_by}")
        again = (ref.replace(ruling_id, newer.id) if newer is not None else None)
        raise Refused([Unmet(f"{ref} {how}, so it answers nothing now",
                             f"moxi rounds rule {target} {item} --answered-by {again}"
                             if again else fix)])
    if not ruled.text:
        raise Refused([Unmet(f"{ref} has no sentence to answer {item} with", fix)])
    return (f"Answered by {ref.strip()}: {ruled.text}", ruled.record, ruled.said,
            ruled.said_from, ruled.widens)


def _whose(ruling_id: str) -> str:
    return "the project's register's" if ruling_id.startswith("S") else "a round's own"


# -- the forms ---------------------------------------------------------------------------

def _plain(asked: Asked) -> Form:
    """A plain ruling: a sentence of substance that rules no item."""
    if asked.text is None or not asked.text.strip():
        raise BadArgument("a ruling needs its sentence",
                          f"say what was ruled with{TEXT_AND_SAID}{_PTR_IS}")
    fields: dict[str, object] = {"text": asked.text}
    if not asked.standing:
        fields["stages"] = EVERY_STAGE if asked.stages is None else list(asked.stages)

    def names_stages_of_the_round(view):
        missing = questions.unrecorded(asked.stages, view.state)
        if not missing:
            return None
        return Unmet(f"{', '.join(missing)} is not a stage of {asked.name}: "
                     f"{questions.stages_said(view.state)}",
                     f"moxi rounds rule {asked.name}{TEXT_AND_SAID}"
                     f"{_kind_flag(view, asked)} --record PTR [--stages LIST]")

    return Form(kind=SUBSTANCE, fields=fields, gates=(names_stages_of_the_round,))


# -- the forms that rule a question ------------------------------------------------------

_PARK = corrections.PARK
_NARROW = corrections.NARROW
_WITHDRAW = corrections.WITHDRAW
_QUESTION = re.compile(r"[QP][1-9][0-9]*")


def _held(view: write.View, asked: Asked):
    """The state of the log the ruling goes to, which is the one that holds the
    question."""
    return view.project_state if asked.standing else view.state


def _of_a_question(asked: Asked, *, act: bool) -> None:
    """Refuse what a ruling of a question can't be given. `act` says the ruling is an
    act on the process, not an answer."""
    if asked.stages is not None:
        raise BadArgument("--stages is for a plain ruling; a ruling of a question "
                          "applies to the stages the question holds up",
                          "leave --stages out")
    if asked.standing and asked.slug is not None:
        raise BadArgument("--standing is for a plain ruling; a ruling of a round's "
                          "question is the round's", "leave --standing out")
    if act and asked.scoped:
        raise BadArgument("--scope is for a ruling that says what is built",
                          "leave --scope out")
    if act and asked.text is not None and not asked.text.strip():
        raise BadArgument("--text says nothing", "give the sentence, or leave --text "
                                                 "out")


def _can_be_ruled(question_id: str, asked: Asked, *, item: str | None = None,
                  puts: str | None = None) -> write.Gate:
    """The gate every ruling of a question has: the log holds the question, and it is
    not ruled or withdrawn already, nor moved to another log. `item` is what the ruling
    is on and `puts` the state it puts the question in, for a ruling that ends the
    question: one that is in that state already takes the ruling only as the
    replacement of the ruling that put it there, which it names."""
    def gate(view):
        question = questions.find(_held(view, asked), question_id)
        listing = (f"moxi rounds show {asked.name}" if asked.slug is not None else
                   f"moxi rounds list {asked.name} --questions")
        if question is None:
            return Unmet(f"{asked.name} has no question {question_id}", listing)
        if question.state == questions.MOVED:
            return Unmet(f"{question_id} was moved out of {asked.name} and is now "
                         f"{question.moved_to}, which is the record a ruling is on",
                         listing)
        if question.state not in (questions.RULED, questions.WITHDRAWN):
            return None
        by = (corrections.put_by(question) or question.ruling
              or ("S<n>" if asked.standing else "C<n>"))
        if question.state == puts:
            if asked.supersedes == by:
                return None
            answer = puts == questions.RULED
            return Unmet(
                f"{question_id} is already {question.state}, by {by}; a second "
                f"{'answer' if answer else 'withdrawal'} replaces the first and names "
                "it",
                f"moxi rounds rule {asked.name} {item}{TEXT_AND_SAID if answer else ''}"
                f" --record PTR --supersedes {by}")
        return Unmet(f"{question_id} is already {question.state}, by {by}; it takes "
                     f"another ruling only once {by} is taken back, which makes it "
                     "open again",
                     f"moxi rounds rule {asked.name} {corrections.REVOKE}{by} "
                     "--record PTR")
    return gate


def _becomes(question_id: str, **change: object) -> dict[str, object]:
    """The fields that say which question a ruling changes and what it becomes."""
    return {"question": question_id, **change}


def _sentence(asked: Asked) -> dict[str, object]:
    return {} if asked.text is None else {"text": asked.text}


def _answer(item: str, asked: Asked) -> Form | None:
    """The answer to a question: a ruling of substance that applies to the stages the
    question held up when it was answered."""
    if not _QUESTION.fullmatch(item):
        return None
    _of_a_question(asked, act=False)
    chose = asked.chose
    if asked.text is None and chose is None:
        raise BadArgument("an answer needs its sentence",
                          f"say what the operator answered with{TEXT_AND_SAID}{_PTR_IS}, "
                          "or name the option the operator chose with --chose K")
    if asked.text is not None and not asked.text.strip():
        raise BadArgument("--text says nothing",
                          "give the sentence" + ("" if chose is None else
                                                 ", or leave --text out"))

    def offers_the_key_chosen(view):
        question = questions.find(_held(view, asked), item)
        if question is None or choices.text_of(question, chose) is not None:
            return None
        answer = f"moxi rounds rule {asked.name} {item}"
        if not question.options:
            return Unmet(f"{item} has no options, so there is no {chose!r} to choose",
                         f"{answer}{TEXT_AND_SAID} --record PTR")
        gone = ("was retired and is offered no longer" if chose in question.retired
                else "is not one of its options")
        return Unmet(f"{chose!r} {gone}; {item}: {choices.said(question)}",
                     f"{answer} --chose K --record PTR")

    def found(view):
        question = questions.find(_held(view, asked), item)
        fields = {}
        if asked.text is None:
            # The operator chose a line and said no more: the line is what was
            # answered.
            fields["text"] = choices.text_of(question, chose)
        if not asked.standing:
            fields["stages"] = questions.stored(question.blocks)
        return fields

    fields = _sentence(asked)
    gates = [_can_be_ruled(item, asked, item=item, puts=questions.RULED)]
    if chose is not None:
        fields["chose"] = chose
        gates.append(offers_the_key_chosen)
    fields.update(_becomes(item, state=questions.RULED))
    return Form(kind=SUBSTANCE, rules=item, fields=fields, gates=tuple(gates),
                found=found)


def _park(item: str, asked: Asked) -> Form | None:
    """Setting a question aside, until a stage is finished or a round is closed when
    the ruling says so."""
    question_id = item[len(_PARK):]
    if not item.startswith(_PARK) or not _QUESTION.fullmatch(question_id):
        return None
    _of_a_question(asked, act=True)
    until = asked.until
    change: dict[str, object] = {"state": questions.PARKED}

    def is_not_parked_already(view):
        question = questions.find(_held(view, asked), question_id)
        by = None if question is None else corrections.put_by(question)
        if (question is None or question.state != questions.PARKED or by is None
                or by == asked.supersedes):
            return None
        return Unmet(f"{question_id} is already parked, by {by}; a second parking "
                     "replaces the first and names it",
                     f"moxi rounds rule {asked.name} {item} --record PTR "
                     f"[--until B<n>|round:<project>/<slug>] --supersedes {by}")

    gates = [_can_be_ruled(question_id, asked), is_not_parked_already]
    if until is not None:
        change["until"] = until
        if until.startswith(questions.UNTIL_ROUND):
            folders.split(until[len(questions.UNTIL_ROUND):])
        elif not questions.STAGE.fullmatch(until):
            raise BadArgument(f"--until {until!r} is neither a stage nor a round",
                              "name a stage of the round as B<n>, or another round as "
                              "round:<project>/<slug>")
        elif asked.slug is None:
            raise BadArgument("a project has no stage for its question to wait for",
                              "name a round as --until round:<project>/<slug>, or "
                              "leave --until out")
        else:
            def waits_for_a_stage_of_the_round(view):
                if not questions.unrecorded((until,), view.state):
                    return None
                return Unmet(f"{until} is not a stage of {asked.name}: "  # noqa: MX7 -- until is a stage
                             f"{questions.stages_said(view.state)}",
                             f"moxi rounds rule {asked.name} {item} --record PTR "
                             "[--until B<n>|round:<project>/<slug>]")
            gates.append(waits_for_a_stage_of_the_round)
    return Form(kind=PROCESS, rules=item,
                fields={**_sentence(asked), **_becomes(question_id, **change)},
                gates=tuple(gates))


def _narrow(item: str, asked: Asked) -> Form | None:
    """Making a round's question hold up fewer stages, or none."""
    question_id, equals, value = item[len(_NARROW):].partition("=")
    if not item.startswith(_NARROW) or not _QUESTION.fullmatch(question_id):
        return None
    if asked.slug is None:
        raise BadArgument("a project's question holds up no stage, so there is "
                          "nothing to narrow", "rule it, park it or withdraw it")
    if not equals:
        raise BadArgument(f"{item!r} does not say what the question is to hold up",
                          f"say {_NARROW}{question_id}=B2,B3, or "
                          f"{_NARROW}{question_id}={questions.NONE}")
    _of_a_question(asked, act=True)
    wanted = questions.parse_blocks(value, _NARROW + question_id + "=")

    def names_stages_of_the_round(view):
        missing = questions.unrecorded(wanted, view.state)
        if not missing:
            return None
        return Unmet(f"{', '.join(missing)} is not a stage of {asked.name}: "
                     f"{questions.stages_said(view.state)}",
                     f"moxi rounds show {asked.name}")

    def is_not_narrowed_already(view):
        first = corrections.standing(view.state, _NARROW + question_id)
        if first is None or first.id == asked.supersedes:
            return None
        return Unmet(f"{question_id} was narrowed already, by {first.id}; a second "
                     "narrowing replaces the first and names it",
                     f"moxi rounds rule {asked.name} {item} --record PTR "
                     f"--supersedes {first.id}")

    def narrows(view):
        question = questions.find(view.state, question_id)
        if question is not None and asked.supersedes is not None:
            # What it replaces narrowed the question too: the new list is held to
            # what the question holds up with that narrowing left out.
            question = states.without(view.state, question, (asked.supersedes,))
        if question is None or questions.holds_every(question.blocks, wanted):
            return None
        return Unmet(
            f"{question_id} holds up {questions.said(question.blocks)}, and "
            f"{questions.said(wanted)} would hold up a stage that does not; a ruling "
            "narrows what a question holds up, and anyone may widen it",
            f"moxi rounds mark {asked.name} {question_id} --blocks "
            f"{questions.said(wanted)}")

    return Form(kind=PROCESS, rules=item,
                fields={**_sentence(asked),
                        **_becomes(question_id, blocks=questions.stored(wanted))},
                gates=(_can_be_ruled(question_id, asked), is_not_narrowed_already,
                       names_stages_of_the_round, narrows))


def _withdraw(item: str, asked: Asked) -> Form | None:
    """Taking a question back: it is no longer asked."""
    question_id = item[len(_WITHDRAW):]
    if not item.startswith(_WITHDRAW) or not _QUESTION.fullmatch(question_id):
        return None
    _of_a_question(asked, act=True)
    return Form(kind=PROCESS, rules=item,
                fields={**_sentence(asked),
                        **_becomes(question_id, state=questions.WITHDRAWN)},
                gates=(_can_be_ruled(question_id, asked, item=item,
                                     puts=questions.WITHDRAWN),))


# -- taking a ruling back ----------------------------------------------------------------

def _revoke(item: str, asked: Asked) -> Form | None:
    """Taking a ruling back, with nothing put in its place: an act on the process,
    whose event names the ruling and holds what its kind says the taking back changes."""
    ruling_id = item[len(corrections.REVOKE):]
    if not item.startswith(corrections.REVOKE) or not _ID.fullmatch(ruling_id):
        return None
    for flag, given in (("--stages", asked.stages is not None),
                        ("--scope", asked.scoped),
                        ("--standing", asked.standing and asked.slug is not None),
                        ("--supersedes", asked.supersedes is not None)):
        if given:
            raise BadArgument(f"{flag} is for a ruling that says something new, and "
                              f"{item} only takes {ruling_id} back",
                              f"leave {flag} out")
    if asked.text is not None and not asked.text.strip():
        raise BadArgument("--text says nothing", "give the sentence, or leave --text "
                                                 "out")
    if ruling_id.startswith("S") != asked.standing:
        project = asked.name.partition("/")[0]
        # The id is a ruling's, of the other log: a refusal, not a slip in the typing.
        where = f"{project}/<slug>" if asked.standing else project
        raise Refused([Unmet(
            f"{ruling_id} is {_whose(ruling_id)}, and {asked.name} is "
            f"{'a project' if asked.standing else 'a round'}: a ruling is taken back "
            "in the log that holds it",
            f"moxi rounds rule {where} {corrections.REVOKE}{ruling_id} --record PTR")])
    return Form(kind=PROCESS, rules=item, fields=_sentence(asked),
                gates=(corrections.can_be_taken_back(
                    ruling_id, name=asked.name, held=lambda view: _held(view, asked)),),
                found=lambda view: corrections.taking_back(_held(view, asked),
                                                           ruling_id))


# -- a decision --------------------------------------------------------------------------

def _decide(item: str, asked: Asked) -> Form | None:
    """The operator's ruling of a decision: `accept` or `reject`, of substance, applying to no
    stage, since a decision holds none. Its sentence is optional."""
    matched = decisions.ITEM.fullmatch(item)
    if matched is None:
        return None
    key, chose = matched.groups()
    if chose not in (decisions.ACCEPT, decisions.REJECT):
        raise BadArgument(f"{chose!r} is not what is ruled of a decision",
                          f"rule {key}={decisions.ACCEPT} or {key}={decisions.REJECT}")
    _of_the_round(asked, "a ruling of a decision")
    for flag, given in (("--stages", asked.stages is not None),
                        ("--scope", asked.scoped),
                        ("--standing", asked.standing)):
        if given:
            raise BadArgument(f"{flag} is for a plain ruling; a ruling of a decision "
                              "is the round's and applies to no stage",
                              f"leave {flag} out")
    if asked.text is not None and not asked.text.strip():
        raise BadArgument("--text says nothing", "give the sentence, or leave --text "
                                                 "out")

    def is_on_record(view):
        held = decisions.find(view.state, key)
        if held is None:
            return Unmet(f"{asked.name} has no decision {key}",
                         f"moxi rounds show {asked.name}")
        if held.ruling is None or held.ruling == asked.supersedes:
            return None
        return Unmet(f"{key} is already ruled, {held.chose}, by {held.ruling}; a second "
                     "ruling replaces the first and names it",
                     f"moxi rounds rule {asked.name} {item} --record PTR --supersedes "
                     f"{held.ruling}")

    def replaced(view):
        # A ruling of a decision the lead settled replaces the settlement, and names
        # its line.
        held = decisions.find(view.state, key)
        if held is None or held.state != decisions.SETTLED:
            return {}
        return {"settlement": held.ruled}

    return Form(kind=SUBSTANCE, rules=item,
                fields={**_sentence(asked), "chose": chose, "stages": decisions.BLOCKS},
                gates=(is_on_record,), found=replaced)


# -- a switch ---------------------------------------------------------------------------

def _switch(item: str, asked: Asked) -> Form | None:
    """The operator's answer for a switch: `on` or `off`, of substance, applying to no
    stage, since a switch holds none up. Its sentence is optional."""
    matched = switches.ITEM.fullmatch(item)
    if matched is None:
        return None
    switch_id, chose = matched.groups()
    if chose not in switches.ANSWERS:
        raise BadArgument(f"{chose!r} is not what is ruled of a switch",
                          f"rule {switch_id}={switches.ON} or {switch_id}={switches.OFF}")
    _of_the_round(asked, "a ruling of a switch")
    if asked.scoped:
        raise BadArgument("--scope is for a standing ruling; a ruling of a switch is "
                          "the round's and applies to no stage", "leave --scope out")

    def is_on_record(view):
        held = switches.find(view.state, switch_id)
        if held is None:
            return Unmet(f"{asked.name} has no switch {switch_id}",
                         f"moxi rounds show {asked.name}")
        ruling = held.answered_by
        if ruling is None or not corrections.ID.fullmatch(ruling) \
                or ruling == asked.supersedes:
            return None
        return Unmet(f"{switch_id} is already answered, {held.answer}, by {ruling}; a "
                     "second ruling replaces the first and names it",
                     f"moxi rounds rule {asked.name} {item} --record PTR --supersedes "
                     f"{ruling}")

    return Form(kind=SUBSTANCE, rules=item,
                fields={**_sentence(asked), "chose": chose, "stages": switches.BLOCKS},
                gates=(is_on_record,))


# -- skips, and the flow -----------------------------------------------------------------

def _of_the_round(asked: Asked, what: str) -> None:
    """Refuse what a ruling on a round's own process can't be given; `what` names the
    ruling, with its article."""
    if asked.slug is None:
        raise BadArgument(f"{what} is of a round, and {asked.name} is a project",
                          "name the round, as <project>/<slug>")
    if asked.stages is not None:
        raise BadArgument("--stages is for a plain ruling", "leave --stages out")
    if asked.standing:
        raise BadArgument(f"--standing is for a plain ruling; {what} is the round's "
                          "own", "leave --standing out")
    if asked.text is not None and not asked.text.strip():
        raise BadArgument("--text says nothing", "give the sentence, or leave --text "
                                                 "out")


def _skip(item: str, asked: Asked) -> Form | None:
    """A skip: the step is not done, for the round or for one stage. A skip of the
    questions step lists, in its own event, the questions it lets its stage past."""
    parsed = skips.parse(item)
    if parsed is None:
        return None
    step, stage = parsed
    _of_the_round(asked, "a skip")
    return Form(kind=PROCESS, rules=item, fields=_sentence(asked),
                gates=tuple(skips.gates(step, stage, name=asked.name,
                                        supersedes=asked.supersedes)),
                found=lambda view: skips.fields(step, stage, view, asked.supersedes))


def _skip_action(item: str, asked: Asked) -> Form | None:
    """A skip of one finish action for one stage: `finish` does not run it and treats
    it as done. The ruling's event is the whole of it."""
    parsed = skips.parse_action(item)
    if parsed is None:
        return None
    stage, action = parsed
    _of_the_round(asked, "a skip of a finish action")
    settings = own.load() if asked.settings is None else asked.settings
    return Form(kind=PROCESS, rules=item, fields=_sentence(asked),
                gates=tuple(skips.action_gates(stage, action, name=asked.name,
                                               settings=settings,
                                               supersedes=asked.supersedes)))


def _skip_precheck(item: str, asked: Asked) -> Form | None:
    """A skip of the pre-check's gate for one stage: its check runs without the gate.
    The ruling's event is the whole of it."""
    stage = skips.parse_precheck(item)
    if stage is None:
        return None
    _of_the_round(asked, "a skip of the pre-check")
    return Form(kind=PROCESS, rules=item, fields=_sentence(asked),
                gates=tuple(skips.precheck_gates(stage, name=asked.name,
                                                 supersedes=asked.supersedes)))


def _skip_ci_wait(item: str, asked: Asked) -> Form | None:
    """A skip of the CI wait for one stage: it lands without waiting for its project's
    CI. The ruling's event is the whole of it."""
    stage = skips.parse_ci_wait(item)
    if stage is None:
        return None
    _of_the_round(asked, "a skip of the CI wait")
    return Form(kind=PROCESS, rules=item, fields=_sentence(asked),
                gates=tuple(skips.ci_wait_gates(stage, name=asked.name,
                                                supersedes=asked.supersedes)))


def _flow(item: str, asked: Asked) -> Form | None:
    """A move of the round to another flow, any the config has: the event holds the
    new name and its steps, and is the whole of the move."""
    if not item.startswith(stepping.FLOW):
        return None
    flow = item[len(stepping.FLOW):]
    if not flow.strip():
        raise BadArgument(f"{item!r} names no flow",
                          f"say {stepping.FLOW}NAME, the flow the round is to follow")
    _of_the_round(asked, "a change of flow")
    if asked.supersedes is not None:
        raise BadArgument("a change of flow replaces none before it: the round "
                          "follows the flow it was moved to last",
                          "leave --supersedes out")
    return Form(kind=PROCESS, rules=item, fields=_sentence(asked),
                gates=tuple(stepping.gates(
                    flow, name=asked.name, settings=asked.settings,
                    again=f"moxi rounds rule {asked.name} {stepping.FLOW}NAME "
                          "--record PTR")),
                found=lambda view: stepping.fields(flow, view, asked.settings))


# -- the operator's credit of a fast-forward --------------------------------------------

def _credit(item: str, asked: Asked) -> Form | None:
    """The operator's credit of a fast-forward to the open build of a stage: the build is read
    from git under the lock, and the event holds the build's line and the head it
    credits, which is the whole of it."""
    if not item.startswith(corrections.CREDIT):
        return None
    stage_id = item[len(corrections.CREDIT):]
    if not STAGE.fullmatch(stage_id):
        raise BadArgument(f"{item!r} names no stage",
                          f"say {corrections.CREDIT}B<n>, the stage whose build the "
                          "operator credits")
    _of_the_round(asked, "a credit of a fast-forward")
    if asked.supersedes is not None:
        raise BadArgument("a credit is taken back with revoke:, and no ruling replaces "
                          "it", "leave --supersedes out")
    settings = own.load() if asked.settings is None else asked.settings
    looked: dict[int, tuple[builds.Build, builds.Status] | Unmet] = {}
    show = f"moxi rounds show {asked.name}"

    def look(view):
        if id(view) not in looked:
            looked[id(view)] = _credited(view.state, asked.name, stage_id, settings,
                                         show)
        return looked[id(view)]

    def credits_a_fast_forward(view):
        found = look(view)
        return found if isinstance(found, Unmet) else None

    def fields(view):
        build, status = look(view)
        return {"build": build.n, "head": status.head}

    return Form(kind=PROCESS, rules=item, fields=_sentence(asked),
                gates=(credits_a_fast_forward,), found=fields)


def _credited(state: states.State, name: str, stage_id: str, settings,
              show: str) -> tuple[builds.Build, builds.Status] | Unmet:
    """The open build of the stage and its state as read now, when the credit is
    taken for it; else why not."""
    build = builds.current(state, stage_id)
    if build is None or build.ended is not None:
        if questions.unrecorded((stage_id,), state):
            return Unmet(f"{stage_id} is not a stage of {name}: "
                         f"{questions.stages_said(state)}", show)
        return Unmet(f"{stage_id} has no open build to credit", show)
    found = open_builds.of_round(name, [build.repo], settings=settings).get(stage_id)
    if found is None or found.build.n != build.n or found.problem is not None:
        said = "" if found is None or found.problem is None else f": {found.problem.reason}"
        return Unmet(f"{stage_id}'s build can't be read from git{said}", show)
    try:
        why = builds.credit_refusal(Git(folders.root(build.repo)[1]), build, found.status)
    except RoundsError as exc:
        return Unmet(f"{stage_id}'s build can't be read from git: {exc.reason}", show)
    if why is not None:
        return Unmet(f"{stage_id}'s build is not credited: {why}", show)
    return build, found.status


# -- a stage out of the plan, and a wait off a stage -------------------------------------

def _unstage(item: str, asked: Asked) -> Form | None:
    """A stage taken out of the plan, which only a stage with no open or finished
    build leaves. The ruling's event is the whole of it."""
    stage_id = stages.parse_unstage(item)
    if stage_id is None:
        return None
    _of_the_round(asked, "a stage taken out of the plan")
    if asked.supersedes is not None:
        raise BadArgument("a stage leaves the plan once, and no ruling replaces the "
                          "one that took it out", "leave --supersedes out")
    return Form(kind=PROCESS, rules=item, fields=_sentence(asked),
                gates=tuple(stages.unstage_gates(stage_id, name=asked.name)))


def _unafter(item: str, asked: Asked) -> Form | None:
    """One stage taken off what another waits for. The ruling's event is the whole of
    it."""
    parsed = stages.parse_unafter(item)
    if parsed is None:
        return None
    _of_the_round(asked, "a wait taken off a stage")
    if asked.supersedes is not None:
        raise BadArgument("a wait is taken off once, and no ruling replaces the one "
                          "that took it off; anyone adds it again with mark --after",
                          "leave --supersedes out")
    return Form(kind=PROCESS, rules=item, fields=_sentence(asked),
                gates=tuple(stages.unafter_gates(*parsed, name=asked.name)))


def _kind_opened(item: str, asked: Asked) -> Form | None:
    """A kind opened to the round's builds: a configured kind that needs the operator's
    ruling. The ruling's event is the whole of it."""
    if not item.startswith(corrections.KIND):
        return None
    _of_the_round(asked, "a kind opened")
    wanted = item[len(corrections.KIND):]
    settings = own.load() if asked.settings is None else asked.settings
    kinds = kind_guards.configured(settings)
    missing = kind_guards.unknown(wanted, kinds)
    if missing is not None:
        raise BadArgument(missing.reason, f"moxi rounds rule {asked.name} "
                                          f"{corrections.KIND}KIND --record PTR")
    if not kinds[wanted].needs_ruling:
        raise BadArgument(f"kind {wanted} needs no ruling to be given to a build",
                          "leave the ruling out: any lead gives the kind")
    return Form(kind=PROCESS, rules=item, fields=_sentence(asked))


#: The builders of the forms that rule an item, each `fn(item, asked) -> Form | None`,
#: None when the item is not its own. The first that knows the item builds the form.
_ITEM_FORMS: tuple[Callable[[str, Asked], Form | None], ...] = (
    _answer, _park, _narrow, _withdraw, _revoke, _skip, _skip_action, _skip_precheck,
    _skip_ci_wait, _flow, _credit, _unstage, _unafter, _kind_opened, _switch, _decide)


def _form(item: str | None, asked: Asked) -> Form:
    if item is None:
        return _plain(asked)
    for build in _ITEM_FORMS:
        form = build(item, asked)
        if form is not None:
            return form
    raise BadArgument(f"{item!r} is nothing a ruling can be on",
                      f"leave it out for a plain ruling:{TEXT_AND_SAID} --record PTR")


def next_id(letter: str, rulings: Iterable) -> str:
    """The next id of a log's rulings: one past the highest it holds, so an id is never
    given twice even when a line was taken out by hand."""
    numbers = [int(found.group(1)) for found in
               (_ID.fullmatch(ruling.id or "") for ruling in rulings) if found]
    return f"{letter}{max(numbers, default=0) + 1}"


# -- what a ruling applies to ------------------------------------------------------------

def parse_stages(text: str) -> tuple[str, ...]:
    """The stage ids of `B2,B3`, in the order given. Raises `BadArgument` for an empty
    list, an id that is not `B<n>`, or one named twice."""
    ids = tuple(part.strip() for part in text.split(","))
    wrong = [one for one in ids if not STAGE.fullmatch(one)]
    if wrong or len(set(ids)) != len(ids):
        problem = (f"{wrong[0]!r} is not a stage's id" if wrong else
                   "a stage is named twice")
        raise BadArgument(f"--stages {text!r} can't be read: {problem}",
                          "name stages as B<n>, separated by commas: --stages B2,B3")
    return ids


def parse_scope(text: str) -> list[dict]:
    """The entries of a scope, in the order given: `{"repo": key}` for a repo named
    alone and `{"repo": key, "path": glob}` for `KEY:GLOB`. Raises `BadArgument` for an
    empty entry, a repo that can't be a project's key, a path that is empty, absolute or
    steps up out of the repo, or an entry given twice."""
    entries = []
    for part in text.split(","):
        repo, colon, path = part.strip().partition(":")
        problem = None
        if not _KEY.fullmatch(repo):
            problem = f"{repo!r} can't be a project's key"
        elif colon and (not path or path.startswith(("/", "~"))
                        or any(step in ("", "..") for step in path.split("/"))):
            problem = f"{path!r} is not a path inside the repo {repo}"
        entry = {"repo": repo, "path": path} if colon else {"repo": repo}
        if problem is None and entry in entries:
            problem = f"{part.strip()!r} is given twice"
        if problem is not None:
            raise BadArgument(f"--scope {text!r} can't be read: {problem}",
                              "name each repo by its project key, alone or with a path "
                              "glob, separated by commas: --scope KEY:GLOB,KEY")
        entries.append(entry)
    return entries


__all__ = ["SUBSTANCE", "PROCESS", "EVERY_STAGE", "LONG", "SAID_MAX_CHARS",
           "TEXT_AND_SAID", "STAGE", "Asked", "Form",
           "Ruled", "rule", "kinds_owed", "next_id", "parse_stages", "parse_scope"]
