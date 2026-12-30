"""What a ruling answers, and how an operator's answer reaches a question.

A ruling keeps the operator's words and the ask they answered in one of two ways. A
pick, an answer by an option's key or a decision's `accept` or `reject`, keeps them in
its record: the ask is the question's or the decision's sentence, and the answer is the
option it chose. Any ruling may also keep `said`, the operator's words: copied from the
comms message a ruling points at, or as whoever heard them wrote them down for any other
pointer (`ruling`). `of(ruling, state)` gives the first as data, and `lines` gives both
as the lines printed under a ruling's sentence, marking words typed by whoever recorded
them (`said (typed): ...`) apart from words copied from a message (`said: ...`). A pick's
ask and answer are read from its record, never stored as words.

An answer the operator gives outside rounds (a reply in comms, words on the page) is in
the operator's words, which an agent words and records with `rule`. A reply in comms
reaches a question only when comms marks it as the person's own or it carries the
operator's words that count (`asks.replied`); any other reply marks nothing. Until the
answer is recorded the question carries a mark, and both marks leave the question open,
holding what it held:

- **answered** (`ANSWERED`, one `question.answered` event): the answer is paired with
  this question. It holds the pointer to the operator's words, the words themselves when
  no message carries them, and who was told. The question leaves the operator's count
  and is listed as agents' work. `rule` with the pointer closes it; `mark --reopen`
  takes the mark back when the answer missed it.
- **replied** (`REPLIED`, one `question.replied` event): the operator replied to a
  message that put several questions, so the reply may answer this one. It holds the
  pointer to the reply and who was told. The question stays in the operator's count.

Any later change of the question's state ends both marks, and an answered mark ends a
replied one (`state`).

**Who is told** (`chain`): the question's asker; when it can't be told (no comms name,
a send-only name, or comms refuses the send), the round's own lead, then the project's
lead. A send comms takes counts as told, even one comms keeps for the name's next
session. Each message goes under rounds' send-only name, posture none, one message per
name (`tell_each`). With nobody to tell, the mark is written with nobody told and the
operator's words stay on the record.

**Order.** What is marked is read first; then the messages go; then the marks are
written, each gate read again under the lock, with who was told. A question that moved
on between the two reads (ruled, say) is left unmarked and its message already said
only what the operator's words were. `tell_asker` tells the asker of a question a
ruling answers, when that asker is someone else.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from . import (decisions, folders, heard, leads, log, pointers, questions, switches,
               telling, write)
from . import settings as own
from . import state as states
from .errors import NoLog, NoRound, Refused, UnfencedTest, Unmet

_QUESTION = re.compile(r"[QP][1-9][0-9]*")


@dataclass(frozen=True)
class Cited:
    """What a round that cites rulings of another reads of that round, without the rest
    of its log: its `rulings`, oldest first, and what each answers (`answers`, by the
    item it `rules` and the option it `chose`, as `of_item` gives it)."""

    rulings: tuple[states.Ruling, ...]
    answers: Mapping[tuple[str | None, str | None], dict | None]


def cited(state: states.State) -> Cited:
    """What a citation reads of the round whose state is `state`."""
    return Cited(tuple(state.rulings), {
        (one.rules, one.chose): of_item(one.rules, one.chose, state)
        for one in state.rulings})


def of(ruling: states.Ruling, state: states.State | Cited) -> dict | None:
    """What `ruling` answers, read from `state`, the state of the log that holds it or
    what is kept of it for a citation, as `of_item` gives it."""
    if isinstance(state, Cited):
        return state.answers.get((ruling.rules, ruling.chose))
    return of_item(ruling.rules, ruling.chose, state)


def of_item(rules: str | None, chose: str | None, state: states.State) -> dict | None:
    """What a ruling of the item `rules`, that chose `chose`, answers, read from
    `state`:
    `{"id", "text", "chose", "line"}`, the question's, decision's or switch's id and
    sentence, the key, `accept` or `reject`, or `on` or `off` it chose (None when it
    chose none), and the line of the option it chose (None for a decision or a switch,
    or when the question offers that key no longer). None for a ruling that answers no
    question, decision or switch on record."""
    rules = rules or ""
    if _QUESTION.fullmatch(rules):
        question = questions.find(state, rules)
        if question is None:
            return None
        return {"id": question.id, "text": question.text, "chose": chose,
                "line": None if chose is None else dict(question.options).get(chose)}
    key = decisions.item(rules)
    if key is not None:
        decision = decisions.find(state, key)
        if decision is None:
            return None
        return {"id": decision.key, "text": decision.text, "chose": chose,
                "line": None}
    switch_id = switches.item(rules)
    if switch_id is not None:
        switch = switches.find(state, switch_id)
        if switch is None:
            return None
        return {"id": switch.id, "text": switch.line(), "chose": chose, "line": None}
    return None


def lines(said: str | None, answers: Mapping | None, *,
          said_from: str | None = None, widens: Sequence[str] = ()) -> list[str]:
    """The lines printed under a ruling's sentence: the operator's words when it keeps
    them, as `said (typed): ...` when `said_from` is `heard.TYPED` (written down by
    whoever recorded the ruling) and as `said: ...` otherwise (copied from a comms
    message, or recorded before rulings kept where their words came from); then, for a
    ruling that answers a question or decision, its sentence, and the option it chose by
    key and line; then, when its event lists `widens`, the line that names them,
    `widens: <entries> (not in the operator's words or the ask)`."""
    label = "said (typed)" if said_from == heard.TYPED else "said"
    printed = [] if said is None else [f"{label}: {said}"]
    if answers is not None:
        printed.append(f"answers {answers['id']}: {answers['text']}")
        chose = answers.get("chose")
        if chose is not None:
            line = answers.get("line")
            printed.append(f"chose {chose}" + ("" if line is None else f": {line}"))
    if widens:
        printed.append(f"widens: {', '.join(widens)} (not in the operator's words or "
                       "the ask)")
    return printed


#: The event that marks a question answered, and the one that marks it replied to.
ANSWERED = "question.answered"
REPLIED = "question.replied"
#: What a ruling command tells the agent about the operator's words.
COPIED = "SAID is the operator's words, copied unchanged"
#: What the text around a command whose pointer is a comms message says instead: `rule`
#: copies the words from that message, so the command takes no SAID.
FROM_MESSAGE = "rule copies the operator's words from the message"
#: The pointer of a command that names the message it is in, before that message has an
#: id.
THIS_MESSAGE = "comms:<this message>"
#: The pointer of a command that leaves it to whoever runs it.
PTR = "PTR"
#: Where a command at `PTR` takes the operator's words: only when `PTR` is no message.
SAID_UNLESS_MESSAGE = " [--said SAID unless PTR is comms:<digits>]"


def from_message(record: str) -> bool:
    """Whether a command recorded at `record` takes the operator's words from a comms
    message: `record` has the shape `pointers.COMMS`, or is `THIS_MESSAGE`."""
    return record == THIS_MESSAGE or pointers.shape(record) == pointers.COMMS


def said_flag(record: str) -> str:
    """What a ruling command at `record` gives after `--text TEXT` for the operator's
    words: nothing when they come from a comms message (`from_message`), the note of
    `SAID_UNLESS_MESSAGE` at `PTR`, and ` --said SAID` at any other pointer."""
    if from_message(record):
        return ""
    return SAID_UNLESS_MESSAGE if record == PTR else " --said SAID"


def about_said(record: str) -> str:
    """What the text around a ruling command at `record` says of the operator's words,
    as the end of a clause: `; ` and `FROM_MESSAGE` when they come from a comms message,
    else `. ` and `COPIED`."""
    return f"; {FROM_MESSAGE}" if from_message(record) else f". {COPIED}"


def wording(holder: str, item: str, record: str) -> str:
    """The command that records an agent's wording of the operator's words at `record`.

    TEXT is the agent's wording. With a comms message as `record`, `rule` copies the
    operator's words from it and the command holds no `--said`; with any other pointer,
    SAID is the operator's words, copied unchanged. Neither is ever filled in, so the
    command reads the same in any shell."""
    return (f"moxi rounds rule {holder} {item} --text TEXT{said_flag(record)} --record "
            f"{record}")


#: What a listing says of a question marked answered with nobody told.
NOBODY_TOLD = "answered, nobody told"
#: What it says of one marked answered and told.
TO_WORD = "answered, to word"


def chain(question: states.Question, held: states.State, project_lead: str | None,
          ) -> list[str]:
    """Whom to tell about `question`, in order: its asker, the round's own lead, the
    project's lead, each once, rounds' send-only name and empty names left out. `held`
    is the state of the log that holds it."""
    names = [question.by, held.lead, project_lead]
    return [name for name in dict.fromkeys(names)
            if isinstance(name, str) and name.strip() and name != telling.SENDER]


def unmarkable(question: states.Question | None, held: states.State, item: str,
               holder: str, *, answered: bool) -> Unmet | None:
    """Why `item` of `holder` takes no mark now, or None when it takes one: it must be
    asked there and read open, and for either mark not be marked answered already."""
    show = (f"moxi rounds show {holder}" if "/" in holder
            else f"moxi rounds list {holder} --questions")
    if question is None:
        return Unmet(f"{holder} has no question {item}", show)
    reads = questions.current(question, held)
    if reads != questions.OPEN:
        return Unmet(f"{item} of {holder} is {questions.called(reads)}, and only an open "
                     "question is marked answered" if answered else
                     f"{item} of {holder} is {questions.called(reads)}, and only an open "
                     "question is marked replied to", show)
    if question.answered is not None:
        record = question.answered.record
        how = ("rule, which copies the operator's words from the message"
               if from_message(record) else f"rule, {COPIED}")
        return Unmet(f"{item} of {holder} is marked answered already ({record}); it is "
                     f"worded and recorded with {how}, or the mark taken back with mark "
                     "--reopen", wording(holder, item, record))
    return None


def _send(comms: Any, to: str, text: str) -> str | None:
    """Send `text` to `to` under rounds' send-only name, posture none: None when comms
    took it, else comms' words of why not."""
    try:
        result = comms.send_as(telling.MODULE, telling.SENDER, [to], text)
    except UnfencedTest:
        raise
    except Exception as exc:  # noqa: BLE001 - a send that raises is a name not told
        return str(exc) or type(exc).__name__
    if getattr(result, "outcome", None) == "sent":
        return None
    refusal = getattr(result, "refusal", None)
    return (getattr(refusal, "text", None) or getattr(refusal, "code", None)
            or str(getattr(result, "outcome", None)))


def tell_each(comms: Any, chains: Mapping[str, Sequence[str]],
              text: Callable[[str, list[str]], str], *,
              can_send: Callable[[], bool] | None = None) -> tuple[dict[str, str | None],
                                                                   list[dict]]:
    """Tell each key of `chains` to the first name of its chain that comms takes, one
    message per name: `text(name, keys)` is the message to `name` about `keys`. A name
    that refuses is not tried again, and each key it held moves on to the next name of
    its own chain. When `can_send` turns false, no later name is tried. Returns who was
    told of each key (None for nobody) and each refused try, as
    `{"to", "refused"}`. With no comms nobody is told."""
    told: dict[str, str | None] = {key: None for key in chains}
    tries: list[dict] = []
    if comms is None:
        return told, tries
    place = {key: 0 for key in chains}
    refused: set[str] = set()
    while True:
        by_name: dict[str, list[str]] = {}
        for key, names in chains.items():
            if told[key] is not None:
                continue
            while place[key] < len(names) and names[place[key]] in refused:
                place[key] += 1
            if place[key] < len(names):
                by_name.setdefault(names[place[key]], []).append(key)
        if not by_name:
            return told, tries
        for name, keys in by_name.items():
            if can_send is not None and not can_send():
                tries.append({"to": name, "refused": "time ran out before telling it"})
                return told, tries
            why = _send(comms, name, text(name, keys))
            if why is None:
                for key in keys:
                    told[key] = name
            else:
                refused.add(name)
                tries.append({"to": name, "refused": why})


@dataclass(frozen=True)
class Marked:
    """The marks written on one log: the `holder`, the `events` written, and each item
    the second read found unmarkable, with why (`left`)."""

    holder: str
    events: tuple[dict, ...] = ()
    left: tuple[tuple[str, Unmet], ...] = ()
    failed: tuple = ()


def write_marks(holder: str, marks: Iterable[Mapping], *, answered: bool, by: str,
                settings=None, wait_s: float = write.WAIT_S,
                at: str | None = None) -> Marked:
    """Write one mark per entry of `marks` on `holder` (a round, or a project's key for
    its list), each `{"id", "record", "words", "told"}`, under the lock, after reading
    each question again: one that takes no mark now is left out, with why. Raises
    `NoRound` for a round never opened, and what finding the project raises."""
    marks = [dict(one) for one in marks]
    project, slug = folders.split(holder) if "/" in holder else (holder, None)
    settings = own.load() if settings is None else settings
    home = folders.home(project, settings)
    name = home.project if slug is None else f"{home.project}/{slug}"
    left: list[tuple[str, Unmet]] = []

    def entries(view, result):
        held = view.state if slug is not None else view.project_state
        made = []
        for one in marks:
            item = one["id"]
            why = unmarkable(questions.find(held, item), held, item, name,
                             answered=answered)
            if why is not None:
                left.append((item, why))
                continue
            fields = {"id": item, "record": one["record"], "told": one.get("told")}
            if answered and one.get("words"):
                fields["words"] = one["words"]
            made.append(write.Entry(ANSWERED if answered else REPLIED, fields,
                                    log=write.ROUND if slug is not None
                                    else write.PROJECT))
        return made

    try:
        written = write.record(write.Where(home.project, home.rounds_dir, slug), by=by,
                               event=entries, wait_s=wait_s, at=at)
    except NoLog:
        raise NoRound(name) from None
    return Marked(holder=name, events=written.events, left=tuple(left),
                  failed=written.failed)


def answer_text(holder: str, question: states.Question, record: str,
                words: str | None) -> str:
    """The message to the one told that the operator answered `question`: the question,
    where the operator's words are (and the words, quoted, when no message carries
    them), the command that records the wording, and how to take the mark back."""
    from .pageacts import quoted

    item = f"{holder} {question.id}"
    lines = [f"The operator answered {item}: {question.text}"]
    if words:
        lines += ["In the operator's words:", quoted(words)]
    else:
        lines.append(f"The answer is the operator's message {record}.")
    lines += [f"Word it and record it, TEXT being your wording{about_said(record)}:",
              f"  {wording(holder, question.id, record)}",
              "If it doesn't answer the question, take the mark back:",
              f"  moxi rounds mark {holder} {question.id} --reopen"]
    return "\n".join(lines)


def replied_text(record: str, listed: Sequence[tuple[str, states.Question]]) -> str:
    """The message to the one told that the operator's reply `record` may answer each
    question of `listed`, `(holder, question)`: pair each answer it gives, and leave the
    rest as they are."""
    lines = [f"The operator replied ({record}) to a message that put several questions, "
             "so nothing says which the reply answers:"]
    lines += [f"- {holder} {question.id}: {question.text}" for holder, question in listed]
    lines += ["Pair each answer the reply gives with its question, TEXT being your "
              f"wording{about_said(record)}:"]
    lines += [f"  {wording(holder, question.id, record)}"
              for holder, question in listed]
    lines.append("Leave a question the reply doesn't answer as it is.")
    return "\n".join(lines)


@dataclass(frozen=True)
class Answer:
    """What became of marking one question answered: the `holder` and `item`, who was
    `told` (None for nobody), the refused `tries`, and the event written, or the reason
    nothing was (`unmet`)."""

    holder: str
    item: str
    told: str | None = None
    tries: tuple[dict, ...] = ()
    event: dict | None = None
    unmet: Unmet | None = None
    failed: tuple = field(default=())


def mark_answered(holder: str, item: str, *, record: str, by: str, comms: Any,
                  words: str | None = None, to: str | None = None, settings=None,
                  wait_s: float = write.WAIT_S, at: str | None = None) -> Answer:
    """Mark `item` of `holder` answered by the operator's words at `record` (and the
    `words` themselves when no message carries them), and tell the one who words it:
    `to` when given, else the first of `chain` comms takes. Raises `Refused` when the
    question takes no mark, before anything is sent, and what reading `holder` raises.
    """
    if pointers.shape(record) is None:
        raise Refused([Unmet(f"{record!r} is not a pointer to the operator's words",
                             pointers.SHAPES)])
    settings = own.load() if settings is None else settings
    name, held, project_lead = read(holder, settings)
    question = questions.find(held, item)
    why = unmarkable(question, held, item, name, answered=True)
    if why is not None:
        raise Refused([why])
    names = [to] if to else chain(question, held, project_lead)
    told, tries = tell_each(comms, {item: names},
                            lambda _name, _keys: answer_text(name, question, record, words))
    marked = write_marks(name, [{"id": item, "record": record, "words": words,
                                 "told": told[item]}],
                         answered=True, by=by, settings=settings, wait_s=wait_s, at=at)
    if marked.left:
        return Answer(name, item, told=told[item], tries=tuple(tries),
                      unmet=marked.left[0][1], failed=marked.failed)
    return Answer(name, item, told=told[item], tries=tuple(tries),
                  event=marked.events[0], failed=marked.failed)


def read(holder: str, settings) -> tuple[str, states.State, str | None]:
    """`holder`'s name as rounds writes it, its log's state and its project's lead.
    Raises `NoRound` for a round never opened, and what finding the project raises."""
    project, slug = folders.split(holder) if "/" in holder else (holder, None)
    home = folders.home(project, settings)
    if slug is None:
        try:
            events = log.read(log.project_log(home.rounds_dir))
        except NoLog:
            events = []
        return home.project, states.fold(events), home.lead
    name = f"{home.project}/{slug}"
    try:
        events = log.read(log.round_log(home.round_dir(slug)))
    except NoLog:
        raise NoRound(name) from None
    return name, states.fold(events), home.lead


def listed_as(mark: states.Mark) -> str:
    """How a listing says an answered mark: to word, or nobody told."""
    return TO_WORD if mark.told else NOBODY_TOLD


def ruled_text(holder: str, ruled_id: str, question: states.Question, sentence: str | None,
               by: str) -> str:
    """The message that tells a question's asker it was ruled."""
    return (f"{holder} {question.id}, which you asked, is ruled as {ruled_id}, recorded "
            f"by {by}:\n  {question.text}\n  {sentence or ''}\nNothing for you to record.")


def tell_asker(ruled, *, by: str, comms: Any) -> str | None:
    """Tell the asker of the question `ruled` answers (a `ruling.Ruled`) that it is ruled,
    when the asker is a name other than `by`: the name told, else None."""
    if comms is None or ruled.answers is None or not ruled.asked_by:
        return None
    asker = ruled.asked_by
    if asker in (by, telling.SENDER):
        return None
    question = states.Question(id=ruled.answers["id"], text=ruled.answers.get("text"),
                               origin=None, blocks=None, state=None, by=asker, at="")
    told, _tries = tell_each(comms, {question.id: [asker]},
                             lambda _name, _keys: ruled_text(ruled.holder, ruled.id,
                                                             question, ruled.text, by))
    return told[question.id]

__all__ = ["of", "of_item", "lines", "ANSWERED", "REPLIED", "COPIED", "FROM_MESSAGE",
           "THIS_MESSAGE", "PTR", "SAID_UNLESS_MESSAGE", "from_message", "said_flag",
           "about_said", "wording", "NOBODY_TOLD", "TO_WORD", "chain", "unmarkable",
           "tell_each", "Marked", "write_marks", "answer_text",
           "replied_text", "Answer", "mark_answered", "read", "listed_as", "ruled_text",
           "tell_asker"]
