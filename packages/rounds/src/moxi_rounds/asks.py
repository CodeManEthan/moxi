"""Questions a comms send puts to the user: rounds' member of comms' `moxi.comms.asks`.

comms never imports rounds. It reads the entry point `moxi.comms.asks` and calls the
three functions of `PROVIDER`, and its optional `completed`, each taking plain dicts
(comms' own `asks` module holds the contract):

- `prepare(request)`, before the post: finds the target, checks every ref and every new
  sentence, runs `rounds ask`'s own gates on a read with nothing appended, and renders
  the block comms adds after the sender's text. Nothing is written.
- `record(plan, message_id)`, after the post: records each new question asked by the
  sender, from `comms:<message id>`, holding no stage, with no options and with the
  send's references; and writes a `question.put` event on each question put by ref,
  with the same pointer. When the request named the send's recipients (`to`), each
  put carries them, and a new question gets a put of its own beside its `question.asked`,
  with the same pointer and `to`, so who it was put to is kept (`app_holds`).
- `completed(call)`, after each completed call of comms' connector, in a thread of its
  own: lets go of what the chat app holds past `asking.held_max` and sends the messages
  owed (`app_holds`). A put whose request named its recipients lets go the same way,
  and sends nothing.
- `replied(reply)`, after a person's reply posts: finds the open questions the message
  it replies to put, and with none answers nothing and asks comms nothing. Else it asks
  comms about the reply, the person mark first (`attributed`) and the operator's words
  second (`operator_words`), and marks the questions (`answering`) when either holds. A
  question that was moved counts once, as the record it is now.

**A reply that marks nothing.** A reply with neither the person mark nor words that
count marks no question and messages nobody. Its sender gets one line: the open
questions' ids, newest first, at most `SHOWN` and then how many more, the cause once and
its cure, worded by `heard.unmarked` for the door in the reply's `cures`. A comms or a
daemon that keeps no person mark gives none, and the words decide. When comms can't be
asked (not installed or older than `heard.INTERFACE`, its daemon offline or failing, its
config unreadable, no such message), nothing is marked: the answer fails with the
reason and gives the `rule` command for each question, at most `SHOWN` of them.

**The target** is `on` when given, a round `<project>/<slug>` or a project's key, and a
target that doesn't exist refuses the send. Else the sender's own folder, resolved to the
project it is in. A target keeps questions when it is a round, or a project with a
rounds folder; with none, nothing is checked or recorded, and comms posts each sentence
as a plain line.

**A question asked again.** Each new sentence is matched against every question
recorded in the target's project, in every round's log (open, closed or dropped) and
the project's own list: the same after casefolding, each run of characters that are not
letters or digits made one space, and trimming (`folded`). A match that is closed (ruled,
parked, withdrawn, or marked answered) refuses the send, naming what closed it; an open
match refuses it, naming the ref to send it by. A moved question is matched where it now
lives. A log that can't be read is left out, and the send says how many were.

**A ref** (`<project>/<slug>:Q<n>` or `<project>:P<n>`) must name a question that reads
open and is not marked answered, or the send is refused.

**References.** The request's `see` are references for every new question of the send:
checked as `rounds ask --see` checks them (each a pointer, at most `questions.SEE_MOST`),
listed once after the new sentences in the block, and recorded with each question. The
answer says `see: true` once they are read, so comms can tell a member that reads them
from one that would drop them. A question put by ref shows the references it has under
its line.
"""

from __future__ import annotations

import logging
import re
import shlex
import sys
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

from . import (answering, app_holds, asking, corrections, ending, folders, heard, log,
               pointers, questions, write)
from . import settings as own
from . import state as states
from .errors import NoLog, RoundsError, UnfencedTest

#: The event that says a message put a question to the user.
PUT = "question.put"

_logger = logging.getLogger("rounds.asks")

#: The block's headings.
KEPT = "Questions kept in rounds (answer by id):"
NEW = "New, recorded as this message is sent:"
#: What starts the line of the new questions' references in the block.
SEE = "See:"

#: A ref: a round's question or a project's.
REF = re.compile(r"(?P<holder>[^\s:]+):(?P<id>[QP][1-9][0-9]*)")

_NOT_WORD = re.compile(r"[\W_]+")

#: The most questions a reply that marks nothing names, and the most `rule` commands a
#: reply comms can't be asked about gives.
SHOWN = 5


def folded(sentence: str) -> str:
    """`sentence` as two questions are matched: casefolded, each run of characters that
    are not letters or digits made one space, trimmed."""
    return _NOT_WORD.sub(" ", sentence.casefold()).strip()


@dataclass
class _Log:
    """One log of a project as read for matching: its holder's name and its state."""

    holder: str
    state: states.State


def _logs(home: folders.Home) -> tuple[list[_Log], int]:
    """Every log of the project `home`, its own and each round's, read whole and folded
    with no lock, and how many couldn't be read."""
    found: list[_Log] = []
    unreadable = 0
    places = [(home.project, log.project_log(home.rounds_dir))]
    places += [(f"{home.project}/{slug}", log.round_log(home.round_dir(slug)))
               for slug in folders.slugs(home.rounds_dir)]
    for holder, path in places:
        try:
            events = log.read(path)
        except NoLog:
            continue
        except UnfencedTest:
            raise
        except (OSError, RoundsError, ValueError):
            unreadable += 1
            continue
        found.append(_Log(holder, states.fold(events)))
    return found, unreadable


def _closed_by(entry: _Log, question: states.Question) -> str | None:
    """What closed `question`, in words, or None while it reads open and unmarked."""
    reads = questions.current(question, entry.state)
    if reads == questions.RULED:
        ruled = corrections.find(entry.state, question.ruling or "")
        said = f": {ruled.text}" if ruled is not None and ruled.text else ""
        return f"is ruled as {question.ruling}{said}"
    if reads == questions.PARKED:
        return "is parked" + (f" until {question.until}" if question.until else "")  # noqa: MX7 -- until is a stage
    if reads == questions.WITHDRAWN:
        return "was withdrawn"
    if question.answered is not None:
        told = question.answered.told
        return (f"the user answered it ({question.answered.record}); "
                f"{told or 'a lead'} is recording it")
    return None


def _ref(holder: str, question_id: str) -> str:
    return f"{holder}:{question_id}"


def _said(holder: str, question_id: str) -> str:
    return f"{holder} {question_id}"


def _matched(sentence: str, found: Iterable[_Log]) -> str | None:
    """Why `sentence` can't be asked anew, from the questions `found` holds: the refusal
    naming its match, or None when nothing matches."""
    wanted = folded(sentence)
    for entry in found:
        for question in entry.state.questions:
            if question.id is None or question.state == questions.MOVED:
                continue
            if folded(question.text or "") != wanted:
                continue
            closed = _closed_by(entry, question)
            name = _said(entry.holder, question.id)
            if closed is None:
                ref = _ref(entry.holder, question.id)
                return f"already open as {name}; send it with --asks {ref}"
            if question.answered is not None and questions.current(
                    question, entry.state) == questions.OPEN:
                return f"{name} asked this already, and {closed}"
            return f"{name} asked this already and {closed}; leave it out"
    return None


def _target(on: str | None, sender_dir: str | None, settings) -> tuple[str | None,
                                                                      str | None]:
    """The target and a refusal: `(name, None)` for a target that keeps questions,
    `(None, None)` for none, `(None, why)` for an `on` that can't be used."""
    if on:
        try:
            if "/" in on:
                project, slug = folders.split(on)
                home = folders.home(project, settings)
                if not log.exists(log.round_log(home.round_dir(slug))):
                    return None, f"{on} is not a round rounds has"
                return f"{home.project}/{slug}", None
            home = folders.home(on, settings)
        except UnfencedTest:
            raise
        except RoundsError as exc:
            return None, f"{on} can't take questions: {exc.reason}"
        if not Path(home.rounds_dir).is_dir():
            return None, f"{home.project} has no rounds folder, so it keeps no questions"
        return home.project, None
    if not sender_dir:
        return None, None
    try:
        project = folders.project_at(sender_dir)
        if project is None:
            return None, None
        home = folders.home(project, settings)
    except UnfencedTest:
        raise
    except RoundsError:
        return None, None
    return (home.project, None) if Path(home.rounds_dir).is_dir() else (None, None)


def _options(question: states.Question) -> str | None:
    if not question.options:
        return None
    line = "   ".join(f"{key}) {text}" for key, text in question.options)
    now = questions.prepared_now(question)
    if now is not None and now.current and now.prepared.recommend:
        line += f"   lean: {now.prepared.recommend}"
    return f"  {line}"


def _block(kept: list[tuple[str, states.Question]], new: list[str],
           see: Iterable[str] = ()) -> str:
    lines: list[str] = []
    if kept:
        lines.append(KEPT)
        for holder, question in kept:
            lines.append(f"{_said(holder, question.id)}: {question.text}")
            options = _options(question)
            if options:
                lines.append(options)
            if question.see:
                lines.append(f"  see: {' '.join(question.see)}")
    if new:
        lines.append(NEW)
        lines += [f"- {sentence}" for sentence in new]
        see = tuple(see)
        if see:
            lines.append(f"{SEE} {' '.join(see)}")
    return "\n".join(lines)


def _refused(why: Iterable[str]) -> dict:
    return {"refusal": "; ".join(why), "uses_rounds": True, "block": "", "notes": [],
            "plan": None}


def prepare(request: Mapping) -> dict:
    """Check a send's questions before it posts, and render its block. See the module's
    docstring."""
    settings = own.load()
    ask = [str(one) for one in request.get("ask") or ()]
    refs = [str(one) for one in request.get("asks") or ()]
    see = [str(one) for one in request.get("see") or ()]
    # Said on every answer that is no refusal, so comms knows the references were read.
    read = {"see": True} if see else {}
    target, refusal = _target(request.get("on"), request.get("folder"), settings)
    if refusal is not None:
        return _refused([refusal])
    if target is None:
        return {"refusal": None, "uses_rounds": False, "block": "", "notes": [],
                "plan": None, **read}
    if not ask and not refs:
        return {"refusal": None, "uses_rounds": True, "block": "", "notes": [],
                "plan": None, **read}
    why: list[str] = []
    notes: list[str] = []
    kept: list[tuple[str, states.Question]] = []
    for ref in refs:
        found = REF.fullmatch(ref.strip())
        if found is None:
            why.append(f"{ref} is not a question's ref: <project>/<slug>:Q<n> or "
                       "<project>:P<n>")
            continue
        holder, question_id = found["holder"], found["id"]
        if ("/" in holder) != question_id.startswith("Q"):
            why.append(f"{ref}: a round's question is Q<n>, a project's list's P<n>")
            continue
        try:
            name, held, _lead = answering.read(holder, settings)
        except UnfencedTest:
            raise
        except RoundsError as exc:
            why.append(f"{ref}: {exc.reason}")
            continue
        question = questions.find(held, question_id)
        if question is None:
            why.append(f"{name} has no question {question_id}")
            continue
        if question.state == questions.MOVED:
            why.append(f"{_said(name, question_id)} moved and is now "
                       f"{question.moved_to}; send that ref")
            continue
        closed = _closed_by(_Log(name, held), question)
        if closed is not None:
            why.append(f"{_said(name, question_id)} {closed}; leave it out")
            continue
        kept.append((name, question))
    project = target.partition("/")[0]
    if ask:
        home = folders.home(project, settings)
        found_logs, unreadable = _logs(home)
        if unreadable:
            notes.append(f"not checked against {unreadable} round "
                         f"log{'s' if unreadable != 1 else ''} that couldn't be read")
        seen: set[str] = set()
        for sentence in ask:
            unfit = _sentence(sentence, target)
            if unfit is not None:
                why.append(unfit)
                continue
            if folded(sentence) in seen:
                why.append(f"{sentence!r} is asked twice in this message")
                continue
            seen.add(folded(sentence))
            matched = _matched(sentence, found_logs)
            if matched is not None:
                why.append(matched)
        why += _gates(target, settings)
    if see:
        why += [unmet.reason for unmet in questions.references_unmet(
            see, (), f"moxi rounds ask {target} Q<n> --see PTR")]
    if why:
        return _refused(why)
    see = list(pointers.added(see))
    plan = {"target": target, "sender": str(request.get("sender") or ""), "ask": ask,
            "asks": [[name, question.id] for name, question in kept], "see": see}
    to = request.get("to")
    if isinstance(to, (list, tuple)):
        plan["to"] = [str(one) for one in dict.fromkeys(to) if isinstance(one, str)]
    return {"refusal": None, "uses_rounds": True, "block": _block(kept, ask, see),
            "notes": notes, "plan": plan, **read}


def _sentence(sentence: str, target: str) -> str | None:
    """Why `sentence` is not a question the post would record, or None when it is one.

    The same checks `asking.ask` makes of the sentence, so a refusal happens before
    anything is sent and the later record is not the first to find it."""
    if not sentence.strip():
        return "a question needs its sentence"
    if "\n" in sentence or "\r" in sentence:
        return ("a question is one sentence on one line, and this one has a line break")
    try:
        asking.not_a_decision(sentence, target)
    except RoundsError as exc:
        return exc.reason
    return None


def _gates(target: str, settings) -> list[str]:
    """`rounds ask`'s own gates on `target`, on a read with nothing appended: the round
    takes new work and its log reads."""
    project, slug = folders.split(target) if "/" in target else (target, None)
    try:
        home = folders.home(project, settings)
        view = write.look(write.Where(home.project, home.rounds_dir, slug))
    except UnfencedTest:
        raise
    except NoLog:
        return [f"{target} is not a round rounds has"]
    except RoundsError as exc:
        return [f"{target}: {exc.reason}"]
    unmet = ending.takes_new_work(target, "a new question")(view)
    return [] if unmet is None else [unmet.reason]


def _put_command(holder: str, question_id: str, pointer: str) -> str:
    """The command that records a message's put after the send posted and the put
    could not be written. It asks no new question."""
    return f"moxi rounds mark {holder} {question_id} --put --record {pointer}"


def _quote(text: str, *, shell: str | None = None) -> str:
    """Quote `text` for the shell the command is shown in, so it stays one argument.

    POSIX uses its own single quotes. PowerShell, on Windows, does not: an apostrophe
    inside a single-quoted string is doubled, and the POSIX `'"'"'` form splits the
    argument."""
    which = sys.platform if shell is None else shell
    if which == "win32":
        return "'" + text.replace("'", "''") + "'"
    return shlex.quote(text)


def _ask_command(target: str, sentence: str, pointer: str, *, see: Iterable[str] = (),
                 shell: str | None = None) -> str:
    blocks = " --blocks none" if "/" in target else ""
    given = "".join(f" --see {_quote(one, shell=shell)}" for one in see)
    return (f"moxi rounds ask {target} {_quote(sentence, shell=shell)} --from {pointer}"
            f"{blocks}{given}")


def record(plan, message_id) -> dict:
    """Record what `prepare` planned, now that the message is `message_id`."""
    if not isinstance(plan, Mapping):
        return {"lines": [], "failed": "the plan from prepare can't be read",
                "commands": []}
    pointer = f"{pointers.COMMS}:{message_id}"
    target, sender = plan["target"], plan.get("sender") or "comms"
    lines: list[str] = []
    failed: list[str] = []
    commands: list[str] = []
    settings = own.load()
    see = [str(one) for one in plan.get("see") or ()]
    to = plan.get("to")
    to = [str(one) for one in to] if isinstance(to, list) else None
    puts: list[tuple[str, str]] = []
    for sentence in plan.get("ask") or ():
        again = _asked_from(target, sentence, pointer, settings)
        if again is not None:
            name, question_id, already_put = again
            lines.append(f"recorded as {name} {question_id}")
            if to is not None and not already_put:
                puts.append((name, question_id))
            continue
        try:
            asked = asking.ask(target, sentence, by=sender, origin=pointer,
                               blocks=questions.NONE if "/" in target else None,
                               see=see, settings=settings)
        except UnfencedTest:
            raise
        except RoundsError as exc:
            failed.append(exc.reason)
            commands.append(_ask_command(target, sentence, pointer, see=see))
            continue
        lines.append(f"recorded as {asked.name} {asked.id}")
        if to is not None:
            puts.append((asked.name, asked.id))
    for holder, question_id in puts:
        # Who the new question was put to; the question is recorded and on the list
        # whether or not this is written.
        try:
            put(holder, question_id, record=pointer, by=sender, to=to, settings=settings)
        except UnfencedTest:
            raise
        except (RoundsError, OSError) as exc:
            _logger.warning("%s %s: who it was put to is not recorded: %s", holder,
                            question_id, getattr(exc, "reason", exc))
    for holder, question_id in plan.get("asks") or ():
        try:
            put(holder, question_id, record=pointer, by=sender, to=to, settings=settings)
        except UnfencedTest:
            raise
        except RoundsError as exc:
            failed.append(f"{_said(holder, question_id)} not marked as put: {exc.reason}")
            commands.append(_put_command(holder, question_id, pointer))
            continue
        lines.append(f"{_said(holder, question_id)} put by this message")
    if to is not None:
        _released(app_holds.AT_PUT, settings)
    return {"lines": lines, "failed": "; ".join(failed) or None, "commands": commands}


def _released(at: str, settings) -> None:
    """Let go of what a chat app holds past the count (`app_holds.release`), here at a
    put or after a completed call. Its failure changes no answer: it is logged, and the
    next put, call or notice pass looks again."""
    try:
        app_holds.release(at=at, settings=settings)
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 - a release that fails changes no send
        _logger.exception("the questions a chat app holds were not looked at")


def completed(call: Mapping) -> None:
    """After a completed call of comms' connector: let go of what the chat app holds past
    the count (`app_holds.release`), then send the messages owed from outside every
    session (`app_holds.send_owed`). Short, and never raises."""
    try:
        settings = own.load()
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 - an unreadable config changes no answer
        _logger.exception("rounds' config can't be read after a chat's call")
        return
    _released(app_holds.AT_CALL, settings)
    try:
        app_holds.send_owed(settings=settings)
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 - the notice pass sends what is still owed
        _logger.exception("the messages owed for a chat app's questions were not sent")


def put(holder: str, question_id: str, *, record: str, by: str, to=None, settings=None,
        wait_s: float = write.WAIT_S) -> dict:
    """Write one `question.put` event on `question_id` of `holder`: the message `record`
    put it to the user, sent to the names `to` when they are known (None: unknown). The
    event written."""
    project, slug = folders.split(holder) if "/" in holder else (holder, None)
    settings = own.load() if settings is None else settings
    home = folders.home(project, settings)

    def event(view, result):
        fields = {"id": question_id, "record": record}
        if to is not None:
            fields["to"] = [str(one) for one in to]
        return write.Entry(PUT, fields,
                           log=write.ROUND if slug is not None else write.PROJECT)

    written = write.record(write.Where(home.project, home.rounds_dir, slug), by=by,
                           event=event, wait_s=wait_s)
    return written.events[0]


def _asked_from(target: str, sentence: str, pointer: str, settings
                ) -> tuple[str, str, bool] | None:
    """The question `target`'s log already holds as `sentence` asked from `pointer`, as
    its holder, its id and whether a put from that pointer names its recipients; None
    when there is none. A record that runs again after a post reuses it."""
    project, slug = folders.split(target) if "/" in target else (target, None)
    try:
        home = folders.home(project, settings)
        path = (log.round_log(home.round_dir(slug)) if slug is not None
                else log.project_log(home.rounds_dir))
        if f'"{pointer}"'.encode() not in Path(path).read_bytes():
            return None
        events = log.read(path)
    except UnfencedTest:
        raise
    except (OSError, RoundsError, ValueError):
        return None
    wanted = folded(sentence)
    for question in states.fold(events).questions:
        if question.id is not None and question.origin == pointer and folded(
                question.text or "") == wanted:
            already = any(event.get("type") == PUT and event.get("id") == question.id
                          and event.get("record") == pointer and "to" in event
                          for event in events)
            name = f"{home.project}/{slug}" if slug is not None else home.project
            return name, question.id, already
    return None


def _put_by(pointer: str, settings) -> list[tuple[str, states.Question, states.State,
                                                  str | None]]:
    """Each question the message `pointer` put: asked in it, or put by ref. Only logs
    whose text names the pointer are folded."""
    found = []
    homes, _errors = folders.homes(settings)
    needle = f'"{pointer}"'.encode()
    for home in homes:
        places = [(home.project, log.project_log(home.rounds_dir))]
        places += [(f"{home.project}/{slug}", log.round_log(home.round_dir(slug)))
                   for slug in folders.slugs(home.rounds_dir)]
        for holder, path in places:
            try:
                if needle not in Path(path).read_bytes():
                    continue
                held = states.fold(log.read(path))
            except UnfencedTest:
                raise
            except (OSError, RoundsError, ValueError):
                continue
            for question in held.questions:
                if question.origin == pointer or pointer in question.put:
                    found.append((holder, question, held, home.lead))
    return found


def _record_key(holder: str, question_id: str) -> str:
    """One key for a question in the logs a move joins."""
    return f"{holder}:{question_id}"


def _other_record(holder: str, question: states.Question) -> str | None:
    """The other log's record of a moved question, or None when this one has not moved.

    A round's question is `<project>/<slug>:Q<n>`. A project's question is named `P<n>`
    on the move, and keyed here as `<project>:P<n>`."""
    other = question.moved_to or question.moved_from
    if not isinstance(other, str) or not other:
        return None
    if "/" in other and ":" in other:
        return other
    return f"{holder.partition('/')[0]}:{other}"


def _canonical(listed: list[tuple[str, states.Question, states.State, str | None]]):
    """The questions `listed` names, a moved question counted once.

    The arrival counts when both records are in the list. A record whose other half is
    not in the list still counts, so a question is not dropped. Distinct questions stay
    distinct when only one of them is still open."""
    present = {_record_key(holder, question.id)
               for holder, question, _held, _lead in listed if question.id is not None}
    kept = []
    for holder, question, held, lead in listed:
        other = _other_record(holder, question)
        left = question.moved_to is not None or question.state == questions.MOVED
        if left and other in present:
            continue
        kept.append((holder, question, held, lead))
    return kept


class _Unasked(Exception):
    """comms can't be asked about a reply: `reason` says why."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def _unmarked(reply_id, *, cures) -> heard.Unmarked | None:
    """None when comms marks the reply `reply_id` as the person's own or it carries
    words that count; else why it marks nothing, with its cure for the door `cures`.
    The person mark is asked first, and the words only without it. Raises `_Unasked`
    when comms can't be asked."""
    from moxi.config import ConfigError

    number = pointers.number(f"{pointers.COMMS}:{reply_id}")
    api, missing = heard.comms_api()
    if api is None:
        raise _Unasked(missing)
    try:
        message = api.attributed(number)
        if message is None:
            raise _Unasked(f"comms holds no message {number}")
        if message.get("person") is True:
            return None
        got = api.operator_words(number)
    except (api.DaemonOffline, api.DaemonError) as exc:
        raise _Unasked(str(exc)) from exc
    except ConfigError as exc:
        raise _Unasked(f"comms' config can't be read ({exc})") from exc
    if not got.found:
        raise _Unasked(f"comms holds no message {number}")
    if got.said is not None:
        return None
    return heard.unmarked(got, cures=cures)


def _newest(listed):
    """The questions `listed` names, newest first: by when each was asked, then by its
    number."""
    def key(entry):
        question = entry[1]
        return (question.at or "", int(question.id[1:]))

    return sorted(listed, key=key, reverse=True)


def _still_open(listed) -> str:
    """The ids of the questions `listed`, newest first, at most `SHOWN`, then how many
    more."""
    ids = ", ".join(_ref(holder, question.id) for holder, question, *_rest in listed[:SHOWN])
    more = len(listed) - SHOWN
    return ids + (f" and {more} more" if more > 0 else "")


def replied(reply: Mapping) -> dict:
    """Mark the questions the message a person's reply answers put, when comms marks the
    reply as the person's own or it carries words that count: answered when the message
    put one question, replied to when it put several. See `answering`, and the module's
    text for a reply that marks nothing."""
    from . import telling

    reply_id, referent = reply.get("reply_id"), reply.get("referent_id")
    if not reply_id or not referent:
        return {"lines": [], "failed": None, "commands": []}
    settings = own.load()
    pointer = f"{pointers.COMMS}:{reply_id}"
    listed = _put_by(f"{pointers.COMMS}:{referent}", settings)
    open_ones = [(holder, question, held, lead) for holder, question, held, lead in listed
                 if answering.unmarkable(question, held, question.id, holder,
                                         answered=True) is None]
    if not open_ones:
        return {"lines": [], "failed": None, "commands": []}
    shown = _newest(_canonical(open_ones))
    cures = reply.get("cures")
    try:
        unmarked = _unmarked(reply_id, cures=cures if isinstance(cures, str) else None)
    except _Unasked as exc:
        return {"lines": [], "failed": f"rounds can't ask comms about this reply: "
                                       f"{exc.reason}",
                "commands": [answering.wording(holder, question.id, pointer)
                             for holder, question, *_rest in shown[:SHOWN]]}
    if unmarked is not None:
        return {"lines": [f"Still open: {_still_open(shown)}. This reply marked nothing: "
                          f"{unmarked.cause}. {unmarked.cure}."],
                "failed": None, "commands": []}
    comms = telling.comms_api()
    by = str(reply.get("by") or "comms")
    keyed = {f"{holder} {question.id}": (holder, question, held, lead)
             for holder, question, held, lead in open_ones}
    chains = {key: answering.chain(question, held, lead)
              for key, (_holder, question, held, lead) in keyed.items()}
    # A message that put one question is paired with the reply; one that put several
    # is not, since nothing says which of them the reply answers. A question moved to
    # another log is that one question.
    one = len(_canonical(listed)) == 1

    def text(_name: str, keys: list[str]) -> str:
        if one:
            holder, question, _held, _lead = keyed[keys[0]]
            return answering.answer_text(holder, question, pointer, None)
        return answering.replied_text(pointer, [keyed[key][:2] for key in keys])

    told, _tries = answering.tell_each(comms, chains, text)
    marks: dict[str, list[dict]] = {}
    for key, (holder, question, _held, _lead) in keyed.items():
        marks.setdefault(holder, []).append({"id": question.id, "record": pointer,
                                             "told": told[key]})
    return _written(marks, answered=one, by=by, settings=settings, pointer=pointer)


def _written(marks: Mapping[str, list[dict]], *, answered: bool, by: str, settings,
             pointer: str) -> dict:
    lines: list[str] = []
    failed: list[str] = []
    commands: list[str] = []
    for holder, listed in marks.items():
        try:
            done = answering.write_marks(holder, listed, answered=answered, by=by,
                                         settings=settings)
        except UnfencedTest:
            raise
        except RoundsError as exc:
            failed.append(f"{holder}: {exc.reason}{answering.about_said(pointer)}")
            commands += [answering.wording(holder, one["id"], pointer) for one in listed]
            continue
        for event in done.events:
            told = event.get("told")
            what = "marked answered" if answered else "marked replied to"
            lines.append(f"{holder} {event['id']} {what}; "
                         + (f"{told} told" if told else "recorded; nobody to tell"))
    return {"lines": lines, "failed": "; ".join(failed) or None, "commands": commands}


class _Provider:
    """The object comms' entry point names: the three functions above, and the optional
    `completed`."""

    completed = staticmethod(completed)
    prepare = staticmethod(prepare)
    record = staticmethod(record)
    replied = staticmethod(replied)


#: What comms' `moxi.comms.asks` group loads.
PROVIDER = _Provider()

__all__ = ["PUT", "KEPT", "NEW", "REF", "SHOWN", "completed", "folded", "prepare", "record",
           "put", "replied", "PROVIDER"]
