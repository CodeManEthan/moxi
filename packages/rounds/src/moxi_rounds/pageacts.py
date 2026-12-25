"""What the operator does on rounds' page, run in process by its page server: the
answers sent from the page's tray (`send`), the drop of one build (`drop`) and what the
drop's confirm says (`drop_facts`), and the receipts each act is answered with.

**Who records an answer.** An answer that needs no wording is recorded by the page when
the operator sends it, through rounds' own calls, each under the round's lock with a
wait of `WAIT_S`, `actors.default()` as who recorded it and a page pointer of its own,
`page:<page>/<act id>@<UTC second>`, `<page>` being the module whose page or door the
act came through (`PAGE_NAME` for rounds' own page): an option picked (`PICK`), a
decision accepted or rejected (`ACCEPT`, `REJECT`), a switch answered on or off (`ON`,
`OFF`, the ruling `N<n>=on|off`), a job marked done (`DONE`), a
question parked with nothing to wait for (`PARK`), a parking taken back (`UNPARK`, a
ruling of `revoke:` the parking that stands), and a question closed by an earlier
ruling that answers it (`ANSWERED_BY`, recorded with that ruling's own pointer). An
answer in the operator's own words (`WORDS`) to a question is marked answered by the
page (`answering`), with the act's pointer and the words, and goes, quoted, to the
agent told, who words and records it with that pointer. A correction of a ruling
(`CORRECT`) is recorded by nobody here either: it goes, quoted, to the agent, with the
command that records the agent's wording of it at the act's own pointer, the same in the
message and the receipt. Own words on an item that is no question (a decision, a job, a
switch) go the same way, with the command for a plain ruling, which names no item, so
its `TEXT` names the item and the item stays open (`PLAIN`, `STAGES`). From rounds' own
page such a command goes only with a request that carries ui's person mark (`send`'s
`person`); the message about any other request quotes the words and says, in place of a
command, how they can still count (`UNMARKED`), and its receipt tells the sender the same
(`UNMARKED_RECEIPT`). The connector door has no mark, and its message says what its
sign-in shows (`THROUGH_CONNECTOR`). rounds prints such a command only in a form `rule`
takes (`_way`): words on an item of a round that has ended get none, and a correction of
a ruling that no second ruling replaces (`corrections.KINDS`) gets none, the message and
the receipt giving the reason and the way on in its place; for a taking back, that is
to rule again at the act's pointer what the ruling taken back ruled. A request to
explain (`EXPLAIN`) is recorded by nobody: it goes, quoted, in the message to the
agent. The operator's words are quoted once, line by line, and never put in a command:
the command the agent runs takes its own wording in place of `TEXT`. With a message as
its pointer it holds no `--said`, since `rule` copies the words from that message; with
an act's pointer, the quoted words, copied unchanged, go in place of `SAID`. So no shell
it is pasted into reads the words. A door that gives its own wording beside the exact
quote (`Draft.wording`) has it shown below the quote, offered for `TEXT`.

**Who is told.** One message per recipient, sent under rounds' send-only name with
comms' `send_as`. A draft's recipient is its round's lead (its own, else its project's),
a project's item its project's lead, or the one agent the operator picked. A draft with
no recipient goes through nothing: nothing is recorded for it and no message names it,
and it is answered `KEPT`. An own-words answer on a question is the exception: it is
marked answered whether or not a recipient is known. With comms not installed nothing
is sent, so no recipient is needed: the page records its own kinds and an own-words
answer on a question, and a correction, words on any other item or an explain request
is kept with the command a lead would run, where there is one.

Words on a question go to the agent picked, then to the question's asker, else its
round's lead, else its project's lead, the first comms takes (`answering.chain`).
With `EACH` they start at the asker. With nobody to tell, or comms not installed, the
question is still marked answered with the words, nobody told. They go after the
page's other messages, in messages of their own, one per name.

**In this order:** the page records its drafts, in the order given; then it sends the
messages. A record refused leaves that draft out of its message and answered `REFUSED`
with rounds' reason and fix; the drafts after it go on. A record whose message comms
refused is answered `NOT_TOLD`, and sent again (a draft carrying its `tell` id) it
records nothing: its record is read from the log by its act id and named in the new
message. An agent's draft whose message comms refused is answered `REFUSED` with comms'
words, and stays a draft.

**An act posted twice runs once.** `Receipts` keeps the receipt of every act that did
something (`RECORDED`, `NOT_TOLD` or `SENT`) by its act id, or its `tell` id for one sent
again, for the life of the process, and answers a repeat with it, recording nothing and
sending nothing again; a repeat that comes while the first runs waits for it. A
`REFUSED` or `KEPT` act changed nothing and is not kept, so it runs again. After a
restart the store is empty, and the log is the guard: before each call, the page looks
in the item's log for an event whose pointer holds the draft's act id, and one found is
that draft's success, recorded once. Its message may go again; a message names each act
by id, so a second message about one act is noise and never a second act.

Nothing here imports loopback: the page server's handlers (`pagehandlers`) call these
functions, and the tests call them with a stand-in for comms.
"""

from __future__ import annotations

import contextlib
import re
import threading
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from . import (actors, answering, builds, checking, ci_refs, corrections, decisions,
               dropping, ending, folders, leads, log, pointers, questions, removal, ruling,
               step_workers, switches, telling, waits, write)
from . import settings as own
from . import state as states
from .errors import BadName, Locked, NoLog, NoRound, Refused, RoundsError, UnfencedTest, Unmet
from .gitreads import Git

#: How long a page act waits for a round's lock, in seconds; a lock held longer is a
#: refusal that says the round is busy.
WAIT_S = 5.0
#: The page a pointer names when the act came through rounds' own page.
PAGE_NAME = "rounds"
#: The page a pointer names when the act came through the connector's `answer` tool.
CONNECTOR = "connector"
#: An act id: what the browser mints per draft (43 characters), within what a page
#: pointer takes.
ACT_ID = re.compile(r"[A-Za-z0-9_-]{8,64}")
#: The To choice that sends each draft to its own round's lead.
EACH = "each"

# The kinds of draft.
PICK, ACCEPT, REJECT, DONE, PARK, UNPARK, ANSWERED_BY = (
    "pick", "accept", "reject", "done", "park", "unpark", "answered-by")
ON, OFF = switches.ON, switches.OFF
WORDS, CORRECT, EXPLAIN = "words", "correct", "explain"
#: The kinds the page records on Send.
PAGE_KINDS = (PICK, ACCEPT, REJECT, ON, OFF, DONE, PARK, UNPARK, ANSWERED_BY)
#: The kinds the connector door records itself; the rest it runs as agent kinds.
CONNECTOR_KINDS = (PICK, ACCEPT, REJECT, ON, OFF, DONE, PARK, UNPARK)
#: The kinds the chosen agent words and records, or that need no record.
AGENT_KINDS = (WORDS, CORRECT, EXPLAIN)
KINDS = PAGE_KINDS + AGENT_KINDS
#: The kinds each door records itself, by the page name its pointers carry.
RECORDED_BY_PAGE = {PAGE_NAME: PAGE_KINDS, CONNECTOR: CONNECTOR_KINDS}

# What became of a draft.
RECORDED, NOT_TOLD, SENT, REFUSED, KEPT, NOT_RUN = (
    "recorded", "recorded-not-told", "sent", "refused", "kept", "not-run")
#: The answers after which something happened: only these are kept for a repeat.
_KEPT_ANSWERS = (RECORDED, NOT_TOLD, SENT)

#: Where the command an agent runs names its message, before the message has an id.
THIS_MESSAGE = answering.THIS_MESSAGE
#: Where the command an agent runs takes the agent's wording of the operator's words.
TEXT = "TEXT"
#: Where the command an agent runs takes the operator's words themselves, as quoted, when
#: its pointer is no comms message.
SAID = "SAID"
#: Where the command for a plain ruling takes the kind of build the round's work is,
#: when the round owes one (`ruling.kinds_owed`).
KIND = "KIND"
#: The lines a message ends with when it holds nothing for the agent to record.
NOTHING_TO_RECORD = "Nothing for you to record."
#: What the message says, in place of a command, of a correction sent from rounds' own
#: page by a request without ui's person mark.
UNMARKED = ("The page it came from wasn't signed in at the operator's own terminal, so "
            "there is no command to record it. It can still count: the operator says it "
            "through the Claude app, or sends it again from a page opened at their own "
            "terminal.")
#: What the receipt of that correction, or of such words on an item that is no
#: question, says to the one who sent it.
UNMARKED_RECEIPT = ("This page wasn't signed in at your own terminal, so the lead has no "
                    "command to record these words. They can still count: say them through "
                    "the Claude app, or send them again from a page opened at your own "
                    "terminal.")
#: What the message says of a correction that came through the connector.
THROUGH_CONNECTOR = ("These words came through the connector, whose sign-in shows that the "
                     "operator's app was connected and not who was speaking, and the Claude "
                     "app wrote them down.")
#: What the message says above a door's own wording of the operator's words.
WORDING = "The app's own wording of it, which you may use for TEXT:"
#: What the message says under the command for words on an item that is no question,
#: filled with the item and what closes it.
PLAIN = ("TEXT names {item}, since the ruling is a plain one and names no item; "
         "{item} stays open until it is {until}.")
#: What the message says under each such command that takes `KIND`, filled with the
#: kinds configured.
OWED_KIND = (f"{KIND} is the kind of build the round's work is, since the round has stages "
             "not yet commissioned and no kind; leave --build-kind out once it has one. "
             "The kinds are: {kinds}.")
#: What the message says once of such a plain ruling of a round.
STAGES = ("A plain ruling applies to every stage unless --stages LIST narrows it, so in a "
          "round with a design it holds up commissions until a fold cites it.")


@dataclass(frozen=True)
class Draft:
    """One answer from the tray: its `act` id, the `holder` (`<project>/<slug>`, or a
    project's key), the `item` it answers (`Q<n>`, `P<n>`, `C<n>`, `S<n>`, `B<n>.M<k>`,
    `B<n>.W<k>`, a switch's `N<n>`), its `kind`, the option it `chose`, the operator's
    `text` (own words, a correction, a done job's note, or what to explain), for a
    draft sent again its
    `tell` id, for `ANSWERED_BY` the earlier `ruling` that answers the question
    (`C<n>`, `S<n>` or `<project>/<slug>:C<n>`), a separate `said` quotation when
    the door supplied both text fields, and the door's own `wording` of the operator's
    words when `text` is the exact quote and the door's wording differs from it."""

    act: str
    holder: str
    item: str
    kind: str
    chose: str | None = None
    text: str | None = None
    tell: str | None = None
    ruling: str | None = None
    said: str | None = None
    wording: str | None = None

    @property
    def key(self) -> str:
        """What its receipt is kept under: the `tell` id of a draft sent again, else
        its act id."""
        return self.tell or self.act


class Receipts:
    """The receipts of the acts that did something, by act id, kept in memory for the
    life of the process and never written; and one lock per id while its act runs."""

    def __init__(self):
        self._lock = threading.Lock()
        self._kept: dict[str, dict] = {}
        self._running: dict[str, threading.Lock] = {}

    def get(self, key: str) -> dict | None:
        with self._lock:
            return self._kept.get(key)

    def keep(self, key: str, receipt: Mapping) -> None:
        """Keep `receipt` under `key` when the act did something. A draft sent again
        whose message was refused again did nothing, so it is not kept and its next
        try runs."""
        if receipt.get("state") == NOT_TOLD and receipt.get("tell"):
            return
        if receipt.get("state") in _KEPT_ANSWERS:
            with self._lock:
                self._kept[key] = dict(receipt)

    def clear(self) -> None:
        """Forget every receipt, as a restart of the server does."""
        with self._lock:
            self._kept.clear()

    @contextlib.contextmanager
    def holding(self, keys: Sequence[str]) -> Iterator[None]:
        """Run the block while no other act with one of `keys` runs: a repeat that
        comes while its first post runs waits for it."""
        with self._lock:
            locks = [self._running.setdefault(key, threading.Lock())
                     for key in sorted(set(keys))]
        for one in locks:
            one.acquire()
        try:
            yield
        finally:
            for one in reversed(locks):
                one.release()


@dataclass
class _Held:
    """A draft's holder as read now: its log's state, the project's log's state, its
    rounds folder and the lead to tell. `kinds` lists the kinds configured when the
    holder is a round that owes a kind for its work (`ruling.kinds_owed`), so a plain
    ruling of it takes `--build-kind`; None otherwise."""

    state: states.State
    register: states.State | None
    lead: str | None
    kinds: str | None = None


@dataclass
class _Done:
    """What happened to one draft as the send goes."""

    draft: Draft
    receipt: dict = field(default_factory=dict)
    to: str | None = None
    recorded: bool = False
    line: str | None = None
    chain: list[str] = field(default_factory=list)
    tries: list[str] = field(default_factory=list)
    #: For a correction or words on an item that is no question, the act's pointer
    #: its command, or the ruling `why` names, records at; None for one that gets
    #: neither.
    pointer: str | None = None
    #: Why such a draft gets no command in a form `rule` takes, and what the agent does
    #: instead; None for one that gets a command, or `UNMARKED`.
    why: str | None = None
    #: The page or door the draft came through.
    page: str = PAGE_NAME


# -- reading what a draft names ------------------------------------------------------------

def _holder(holder: str) -> tuple[str, str]:
    """The project and the slug of `holder`, a round's name (`<project>/<slug>`), or a
    project's key with an empty slug. Raises `BadName` for a name that is neither, so no
    read goes outside the project's rounds folder."""
    if "/" in holder:
        return folders.split(holder)
    if not holder or holder in (".", ".."):
        raise BadName(holder)
    return holder, ""


def _logs(holder: str, settings) -> tuple[Any, Any]:
    """The path of `holder`'s log and of its project's log. Raises `BadName` for a holder
    that is not a round's name or a project's key."""
    project, slug = _holder(holder)
    home = folders.home(project, settings)
    if slug:
        return log.round_log(home.round_dir(slug)), log.project_log(home.rounds_dir)
    return log.project_log(home.rounds_dir), log.project_log(home.rounds_dir)


def _read(holder: str, settings) -> _Held:
    """`holder`'s log and its project's, as they read now, with the lead to tell.
    Raises what finding them raises."""
    project, slug = _holder(holder)
    home = folders.home(project, settings)
    own_log, project_log = _logs(holder, settings)
    try:
        events = log.read(own_log)
    except NoLog:
        raise NoRound(holder) from None
    state = states.fold(events)
    register = state if not slug else _fold(project_log)
    if slug:
        lead = leads.of(state, home.lead)
        return _Held(state, register, None if lead is None else lead["name"],
                     ruling.kinds_owed(state, settings))
    return _Held(state, register, home.lead)


def _fold(path) -> states.State | None:
    try:
        return states.fold(log.read(path))
    except (OSError, RoundsError, ValueError):
        return None


def on_record(holder: str, act: str, settings) -> dict | None:
    """The newest event of `holder`'s log, or its project's, whose page pointer holds
    the act id `act`: the record that act made, or None."""
    for path in dict.fromkeys(_logs(holder, settings)):
        try:
            events = log.read(path)
        except (OSError, RoundsError, ValueError):
            continue
        for event in reversed(events):
            if pointers.page_act(event.get("record")) == act:
                return event
    return None


def _open_left(state: states.State) -> tuple[int, set[str] | None]:
    """How many questions read open, and the stages they hold (None: every stage)."""
    held: set[str] | None = set()
    n = 0
    for question in state.questions:
        if questions.current(question, state) != questions.OPEN:
            continue
        n += 1
        if question.blocks == "all":
            held = None
        elif held is not None and isinstance(question.blocks, (list, tuple)):
            held.update(question.blocks)
    return n, held


def _parking(state: states.State, item: str, holder: str) -> str:
    """The ruling that parks `item`, the parking `UNPARK` takes back. Raises `Refused`
    when the question is not parked by a ruling."""
    question = questions.find(state, item)
    if question is None:
        raise Refused([_unmet(f"{holder} holds no question {item}",
                              f"moxi rounds show {holder}")])
    put = corrections.put_by(question)
    if question.state != questions.PARKED or put is None:
        raise Refused([_unmet(f"{item} of {holder} is not parked by a ruling, so there is "
                              "no parking to take back", f"moxi rounds show {holder}")])
    return put


def _unmet(reason: str, fix: str) -> Unmet:
    return Unmet(reason, fix)


# -- recording one draft -------------------------------------------------------------------

def pointer(act: str, at: str, page: str = PAGE_NAME) -> str:
    """The pointer of one act through the page or door `page`, at the handler's UTC
    second."""
    return f"page:{page}/{act}@{at}"  # noqa: MX7 -- at is part of a record pointer


def _facts(event: Mapping, draft: Draft) -> dict:
    """What a record says, as a receipt carries it, from the event it wrote."""
    made: dict[str, Any] = {"record": event.get("record"), "at": event.get("at")}
    kind = event.get("type")
    if kind == "ruling.recorded":
        made["ruling"] = {"id": event.get("id"), "text": event.get("text") or event.get("rules")}
    elif kind == "wait.marked":
        made["done"] = draft.item
    elif kind == "build.dropped":
        made["dropped"] = event.get("stage")
    elif kind == answering.ANSWERED:
        made["answered"] = draft.item
        made["to"] = event.get("told")
    return made


def _record(draft: Draft, held: _Held, at: str, *, by: str, settings,
            page: str = PAGE_NAME) -> dict:
    """Record one draft of the page's kinds, or find the record its act id made; its
    receipt's facts. Raises a `RoundsError` for a refusal."""
    _fits_switch(draft)
    found = on_record(draft.holder, draft.act, settings)
    if found is not None:
        return {**_facts(found, draft), "again": True}
    ptr = pointer(draft.act, at, page)
    common = {"record": ptr, "by": by, "wait_s": WAIT_S, "settings": settings}
    if draft.kind == ANSWERED_BY:
        if not draft.ruling:
            raise Refused([_unmet(f"answered-by of {draft.item} names no ruling",
                                  "name the earlier ruling that answers it")])
        ruled = ruling.rule(draft.holder, item=draft.item, answered_by=draft.ruling,
                            by=by, wait_s=WAIT_S, settings=settings)
        return {"record": ruled.event.get("record"), "at": ruled.event.get("at"),
                "ruling": {"id": ruled.id, "text": ruled.text}}
    if draft.kind in (PICK, ACCEPT, REJECT, ON, OFF, PARK, UNPARK):
        if draft.kind == PICK:
            if not draft.chose:
                raise Refused([_unmet(f"a pick of {draft.item} names no option",
                                      "pick one of the question's options")])
            ruled = ruling.rule(draft.holder, item=draft.item, chose=draft.chose, **common)
        elif draft.kind in (ACCEPT, REJECT, ON, OFF):
            ruled = ruling.rule(draft.holder, item=f"{draft.item}={draft.kind}", **common)
        elif draft.kind == PARK:
            ruled = ruling.rule(draft.holder, item=f"park:{draft.item}", **common)
        else:
            parking = _parking(held.state, draft.item, draft.holder)
            ruled = ruling.rule(draft.holder, item=f"revoke:{parking}", **common)
        return {"record": ptr, "at": ruled.event.get("at"),
                "ruling": {"id": ruled.id, "text": ruled.text or ruled.event.get("rules")}}
    with write.watching() as writes:
        done = waits.done(draft.holder, draft.item, **common)
    return {"record": ptr, "at": at, "done": draft.item,
            "closed": any(one.closed is not None for one in writes),
            "already": done.found}


def _fits_switch(draft: Draft) -> None:
    """Refuse `on` or `off` on an item that is no switch, and `accept` or `reject` on a
    switch, each with the answer that item takes."""
    is_switch = switches.ID.fullmatch(draft.item or "") is not None
    if draft.kind in (ON, OFF) and not is_switch:
        raise Refused([_unmet(f"{draft.kind} answers a switch (N<n>), and {draft.item} "
                              "is none",
                              "accept or reject a decision, pick an option of a "
                              "question, or mark a job done")])
    if draft.kind in (ACCEPT, REJECT) and is_switch:
        raise Refused([_unmet(f"{draft.kind} answers a decision, and {draft.item} is a "
                              "switch",
                              f"answer {draft.item} {ON} or {OFF}")])


def _freed(draft: Draft, before: _Held, settings) -> dict:
    """What a question's answer freed: the stages it held that no open question holds
    now, and how many questions are left open in its log."""
    if draft.kind not in (PICK, PARK, UNPARK):
        return {}
    try:
        after = _read(draft.holder, settings)
    except RoundsError:
        return {}
    left, held = _open_left(after.state)
    question = questions.find(before.state, draft.item)
    blocks = question.blocks if question is not None else None
    freed = ([one for one in blocks if held is not None and one not in held]
             if isinstance(blocks, (list, tuple)) and draft.kind != UNPARK else [])
    return {"left": left, "freed": freed}


def _refusal(exc: RoundsError) -> dict:
    """A refusal as a receipt carries it: rounds' reasons and fixes, and whether the
    round was busy."""
    if isinstance(exc, Refused):
        reason = "; ".join(one.reason for one in exc.unmet)
        fix = next((one.fix for one in exc.unmet if one.fix), None)
    else:
        reason, fix = exc.reason, exc.fix
    busy = isinstance(exc, Locked)
    if busy:
        reason = f"the round is busy: another act holds its lock ({exc.reason})"
    return {"state": REFUSED, "reason": reason, "fix": fix, "busy": busy}


# -- the message ---------------------------------------------------------------------------

def quoted(text: str | None, indent: str = "    ") -> str:
    """The operator's `text` quoted as written, each of its lines on a line of its own
    after `indent` and `> `, for a message to read, never for a command line."""
    return "\n".join(f"{indent}> {line}" for line in (text or "").splitlines() or [""])


def command(draft: Draft, held: _Held | None, record: str) -> str | None:
    """The command that records an own-words answer or a correction, with `record` the
    pointer and `TEXT` where the agent's wording of the operator's words goes; None for
    any other kind, and for one `rule` takes in no form (`_way`). Words on a question
    are its answer; words on any other item are a plain ruling, which names no item,
    and takes `--build-kind KIND` before `--record` where the round owes a kind
    (`_Held.kinds`).
    The words themselves go as `answering.said_flag` gives them: copied by `rule` from
    a comms message (`THIS_MESSAGE` included), `SAID` at any other pointer, and either
    at `answering.PTR`. It holds only names and ids rounds checks, so it reads the same
    in every shell."""
    said = answering.said_flag(record)
    if draft.kind in (WORDS, CORRECT) and _way(draft, held, record)[1] is not None:
        return None
    if draft.kind == WORDS:
        item = f" {draft.item}" if _QUESTION.fullmatch(draft.item or "") else ""
        kind = (f" --build-kind {KIND}" if not item and held is not None and held.kinds
                else "")
        return (f"moxi rounds rule {draft.holder}{item} --text {TEXT}{said}{kind} "
                f"--record {record}")
    if draft.kind == CORRECT:
        ruled = None if held is None else corrections.find(held.state, draft.item)
        rules = f" {ruled.rules}" if ruled is not None and ruled.rules else ""
        return (f"moxi rounds rule {draft.holder}{rules} --text {TEXT}{said} "
                f"--supersedes {draft.item} --record {record}")
    if draft.kind == ANSWERED_BY and draft.ruling:
        return f"moxi rounds rule {draft.holder} {draft.item} --answered-by {draft.ruling}"
    return None


def _way(draft: Draft, held: _Held | None,
         pointer: str | None) -> tuple[str | None, str | None]:
    """For a correction or words on an item that is no question, with `pointer` the
    act's pointer (None for a request that gets no command, `UNMARKED`): `(pointer, why)`,
    the pointer kept and why there is no command, None where there is one.

    - Words on an item of a round that has ended: no command, since such a round takes
      no plain ruling (`ending`), and no pointer.
    - A correction of a ruling no second ruling replaces (its kind's `again` in
      `corrections.KINDS` is False, or no kind knows it): no command, and the reason
      with the way on, in words. For a taking back the way on is to rule again what the
      ruling it took back ruled, at `pointer`, which is kept; with no pointer it is
      `UNMARKED`'s case. A round that has ended takes no such ruling, so there a taking
      back gets the reason words get. Any other such kind keeps no pointer.
    """
    if held is None or draft.kind not in (WORDS, CORRECT):
        return pointer, None
    if draft.kind == WORDS:
        if _QUESTION.fullmatch(draft.item or "") or "/" not in draft.holder:
            return pointer, None
        how = ending.how(held.state)
        if how is None:
            return pointer, None
        return None, _ended(draft.holder, how, "these words")
    ruled = corrections.find(held.state, draft.item)
    kind = None if ruled is None else corrections.kind_of(ruled.rules)
    if ruled is None or (kind is not None and kind.again):
        return pointer, None
    named = "of no kind rounds knows" if kind is None else kind.name
    why = (f"{ruled.id} is {named}, which no second ruling replaces, so there is no "
           "command to record this correction.")
    how = None if ruled.revokes is None else ending.how(held.state)
    if how is not None:
        return None, _ended(draft.holder, how, f"this correction of {ruled.id}")
    if kind is not None and kind.instead is not None:
        way = kind.instead(ruled, held.state, draft.holder).reason
        why += f" {way[:1].upper()}{way[1:]}."
    elif kind is not None and kind.undo is not None:
        why += f" It can be taken back instead, with revoke:{ruled.id}."
    if ruled.revokes is None:
        return None, why
    if pointer is None:
        return None, None
    first = corrections.find(held.state, ruled.revokes)
    if first is not None and first.text:
        why += f" {ruled.revokes} said: {first.text.rstrip('.')}."
    if first is not None and first.rules is None and held.kinds:
        # A plain ruling, ruled again in a round that owes a kind, names one.
        return pointer, (f"{why} Record that ruling with --record {pointer} and "
                         f"--build-kind {KIND}, {TEXT} your wording, {SAID} the words "
                         f"quoted above and {KIND} the kind of build the round's work "
                         f"is; the kinds are: {held.kinds}.")
    return pointer, (f"{why} Record that ruling with --record {pointer}, {TEXT} your "
                     f"wording and {SAID} the words quoted above.")


def _ended(holder: str, how: str, what: str) -> str:
    """Why `what`, given on the round `holder` that was `how` (`ending.how`), gets no
    command."""
    return (f"{holder} was {how}, and a round that has ended takes no new ruling, so there "
            f"is no command to record {what}. What follows is new work, in a new round.")


def _until(item: str) -> str:
    """What closes `item`, an item that is no question, in words."""
    if decisions.KEY.fullmatch(item):
        return "accepted or rejected"
    if switches.ID.fullmatch(item):
        return "answered on or off"
    if waits.is_job(item):
        return "marked done"
    return "accepted or rejected, answered, or marked done"


def _recorded_line(done: _Done) -> str:
    draft, receipt = done.draft, done.receipt
    where = f"{draft.holder} {draft.item}"
    own_words = (f"\n  In the operator's words:\n{quoted(draft.text)}"
                 if draft.text else "")
    if draft.said and draft.said != draft.text:
        own_words += ("\n  The operator also supplied this quotation:\n"
                      f"{quoted(draft.said)}")
    if draft.kind in (PICK, ACCEPT, REJECT, ON, OFF, ANSWERED_BY):
        ruled = receipt.get("ruling") or {}
        said = f"recorded as {ruled.get('id')}: {ruled.get('text')}"
        return f"- {where}: {draft.kind}, {said} ({receipt.get('record')}){own_words}"
    if draft.kind == PARK:
        return (f"- {where}: parked, as {(receipt.get('ruling') or {}).get('id')} "
                f"({receipt.get('record')}){own_words}")
    if draft.kind == UNPARK:
        return (f"- {where}: unparked, open again, as {(receipt.get('ruling') or {}).get('id')} "
                f"({receipt.get('record')}){own_words}")
    note = f"\n  The operator's note:\n{quoted(draft.text)}" if draft.text else ""
    closed = " The round closed." if receipt.get("closed") else ""
    return f"- {where}: marked done ({receipt.get('record')}).{closed}{note}"


def message_text(done: Sequence[_Done], helds: Mapping[str, _Held], *,
                 heading: str = "The operator answered on the rounds page.") -> str:
    """The one message to a recipient: what the page recorded, each by id; the
    operator's own words on each item that is no question, quoted line by line, with
    the command that records the agent's wording of them as a plain ruling at the act's
    own pointer and `SAID`, or why there is none; each correction, quoted the same way,
    with the command that records it the same way, or why there is none; then each
    request to explain, with the operator's words quoted the same way."""
    recorded = [one for one in done if one.recorded]
    words = [one for one in done if not one.recorded and one.draft.kind == WORDS]
    corrected = [one for one in done if not one.recorded and one.draft.kind == CORRECT]
    answered_by = [one for one in done
                   if not one.recorded and one.draft.kind == ANSWERED_BY]
    explain = [one for one in done if one.draft.kind == EXPLAIN]
    lines = [heading]
    if recorded:
        lines += ["", "Recorded by the page:"] + [_recorded_line(one) for one in recorded]
    if words:
        lines += ["", "In the operator's own words on items that are no question, for you "
                      "to word and record as a plain ruling where a command follows; "
                      f"{TEXT} in it is your wording of the words quoted above it, {SAID} "
                      "those words, copied unchanged, and its pointer the act that brought "
                      "them:"]
        for one in words:
            lines += _words_lines(one, helds.get(one.draft.holder))
        if any(one.pointer is not None and one.why is None and "/" in one.draft.holder
               for one in words):
            lines.append(f"  {STAGES}")
    if corrected:
        lines += ["", "Corrections in the operator's own words, for you to word and record "
                      f"where a command follows; {TEXT} in it is your wording of the words "
                      f"quoted above it, {SAID} those words, copied unchanged, and its "
                      "pointer the act that brought them:"]
        for one in corrected:
            lines += _correction_lines(one, helds.get(one.draft.holder))
    if answered_by:
        lines += ["", "In the operator's own words, for you to close as answered by the "
                      "named ruling:"]
        for one in answered_by:
            draft = one.draft
            lines.append(f"- {draft.holder} {draft.item}:")
            lines.append(quoted(draft.text))
            if draft.said and draft.said != draft.text:
                lines += ["  The operator also supplied this quotation:",
                          quoted(draft.said)]
            lines.append(f"  {command(draft, helds.get(draft.holder), THIS_MESSAGE)}")
    if explain:
        lines += ["", "The operator asks you to explain:"]
        for one in explain:
            draft = one.draft
            question = None
            held = helds.get(draft.holder)
            if held is not None:
                question = questions.find(held.state, draft.item)
            asked = f": {question.text}" if question is not None and question.text else ""
            lines.append(f"- {draft.holder} {draft.item}{asked}")
            if draft.text:
                lines += ["  The operator adds:", quoted(draft.text)]
            if draft.said and draft.said != draft.text:
                lines += ["  The operator also supplied this quotation:",
                          quoted(draft.said)]
    if not words and not answered_by and not corrected:
        lines += ["", NOTHING_TO_RECORD]
    return "\n".join(lines)


def _correction_lines(one: _Done, held: _Held | None) -> list[str]:
    """A correction in a message: the words it quotes, the door's own wording, what the
    door's sign-in shows, and its command, or why it gets none."""
    draft = one.draft
    lines = [f"- {draft.holder} {draft.item} is not what the operator said, who said:",
             quoted(draft.text)]
    if draft.said and draft.said != draft.text:
        lines += ["  The operator also supplied this quotation:", quoted(draft.said)]
    return lines + _wording_lines(draft) + _way_lines(one, held)


def _words_lines(one: _Done, held: _Held | None) -> list[str]:
    """Words on an item that is no question in a message: the words it quotes, the
    door's own wording, what the door's sign-in shows, and the command for a plain
    ruling with what it leaves open and, where the round owes a kind, what `KIND` is
    (`OWED_KIND`), or why it gets none."""
    draft = one.draft
    lines = [f"- {draft.holder} {draft.item}, in the operator's words:", quoted(draft.text)]
    if draft.said and draft.said != draft.text:
        lines += ["  The operator also supplied this quotation:", quoted(draft.said)]
    lines += _wording_lines(draft) + _way_lines(one, held)
    if one.pointer is not None and one.why is None:
        lines.append("  " + PLAIN.format(item=draft.item, until=_until(draft.item)))
        if held is not None and held.kinds:
            lines.append("  " + OWED_KIND.format(kinds=held.kinds))
    return lines


def _way_lines(one: _Done, held: _Held | None) -> list[str]:
    """What follows the words of a correction or of words on an item that is no
    question: why there is no command, `UNMARKED`, or what the door's sign-in shows and
    the command."""
    through = [f"  {THROUGH_CONNECTOR}"] if one.page == CONNECTOR else []
    if one.why is not None:
        return [*(through if one.pointer is not None else []), f"  {one.why}"]
    if one.pointer is None:
        return [f"  {UNMARKED}"]
    return [*through, f"  {command(one.draft, held, one.pointer)}"]


def _wording_lines(draft: Draft) -> list[str]:
    """The door's own wording of the operator's words, under `WORDING`, when it gave
    one beside the exact quote."""
    if not draft.wording or draft.wording == draft.text:
        return []
    return [f"  {WORDING}", quoted(draft.wording)]


def _act_pointer(draft: Draft, at: str, page: str, *, person: bool) -> str | None:
    """The pointer the command of a correction, or of words on an item that is no
    question, records at: the act that brought it, at the send's second. None for one
    from rounds' own page whose request carries no person mark, which gets no command;
    the connector has no mark and needs none."""
    if page == PAGE_NAME and not person:
        return None
    return pointer(draft.act, at, page)


def tell(comms: Any, to: str, text: str, at: str) -> dict:
    """Send `text` to `to` under rounds' send-only name: `{"to", "at", "id", "delivery"}`
    when comms took it, else `{"to", "at", "refused"}` with comms' words."""
    try:
        result = comms.send_as(telling.MODULE, telling.SENDER, [to], text)
    except UnfencedTest:
        raise
    except Exception as exc:  # noqa: BLE001 - a send that raises is said, not raised
        return {"to": to, "at": at, "refused": str(exc) or type(exc).__name__}
    if getattr(result, "outcome", None) == "sent":
        recipients = getattr(result, "recipients", ()) or ()
        delivery = getattr(recipients[0], "delivery", None) if recipients else None
        return {"to": to, "at": at, "id": getattr(result, "message_id", None),
                "delivery": delivery}
    refusal = getattr(result, "refusal", None)
    code = getattr(refusal, "code", None)
    words = getattr(refusal, "text", None) or code or str(getattr(result, "outcome", None))
    return {"to": to, "at": at,
            "refused": f"{code}: {words}" if code and words != code else words}


# -- the send ------------------------------------------------------------------------------

def _no_lead(holder: str) -> dict:
    return {"state": KEPT, "reason": f"No lead for {holder}: pick an agent to send it to",
            "fix": None}


def _base(draft: Draft) -> dict:
    return {"act": draft.act, "tell": draft.tell, "holder": draft.holder, "item": draft.item,
            "kind": draft.kind}


def send(drafts: Sequence[Draft], to: str, *, receipts: Receipts, comms: Any,
         settings=None, at: str | None = None, by: str | None = None,
         page: str = PAGE_NAME, recorded_kinds: Sequence[str] | None = None,
         recipient_chains: Mapping[str, Sequence[str]] | None = None,
         can_start: Callable[[], bool] | None = None,
         message_heading: str = "The operator answered on the rounds page.",
         person: bool = False) -> dict:
    """Send the tray's `drafts` to `to` (`EACH`, or one agent's name), with `comms`
    comms' API or None for none installed: record the page's drafts, then send one
    message per recipient. `page` is the page or door the acts came through, which
    their pointers name; `recorded_kinds` is the kinds that door records itself
    (by default the kinds for `page` in `RECORDED_BY_PAGE`), and every other kind
    runs as an agent kind. `recipient_chains`, when given, supplies each draft's ordered
    recipients and groups a fallback with entries already headed to that recipient.
    `can_start` is checked before each draft and message attempt. `person` says whether
    the request carries ui's person mark, without which a correction from rounds' own
    page gets no command (`UNMARKED`). Returns
    `{"receipts": [...], "messages": [...]}`, a receipt per draft in the order given
    and each message sent or refused."""
    recorded = PAGE_KINDS if recorded_kinds is None else tuple(recorded_kinds)
    if recorded_kinds is None:
        recorded = RECORDED_BY_PAGE.get(page, PAGE_KINDS)
    settings = own.load() if settings is None else settings
    at = log.stamp() if at is None else at
    with receipts.holding([one.key for one in drafts]):
        done = [_Done(one) for one in drafts]
        helds: dict[str, _Held] = {}
        for one in done:
            kept = receipts.get(one.draft.key)
            if kept is not None:
                one.receipt = {**kept, "repeat": True}
        fresh = [one for one in done if not one.receipt]
        actor = None
        answered: list[_Done] = []
        for one in fresh:
            draft = one.draft
            if can_start is not None and not can_start():
                one.receipt = {**_base(draft), "state": NOT_RUN,
                               "reason": "time ran out"}
                continue
            try:
                held = helds.get(draft.holder) or _read(draft.holder, settings)
            except RoundsError as exc:
                one.receipt = {**_base(draft), **_refusal(exc)}
                continue
            helds[draft.holder] = held
            if draft.kind == WORDS and _QUESTION.fullmatch(draft.item or ""):
                answered.append(one)
                continue
            if comms is None:
                if draft.kind not in recorded:
                    why = _way(draft, held, answering.PTR)[1]
                    one.receipt = {**_base(draft), "state": KEPT,
                                   "reason": "comms is not installed, so nothing sends the "
                                             "operator's words: a lead records them"
                                             + ("" if why is None else f". {why}"),
                                   "fix": command(draft, held, answering.PTR)}
                    continue
            else:
                if recipient_chains is not None:
                    one.chain = list(dict.fromkeys(recipient_chains.get(draft.key, ())))
                else:
                    one.chain = [held.lead if to == EACH else to]
                one.chain = [name for name in one.chain if name]
                one.to = one.chain[0] if one.chain else None
                if not one.chain:
                    one.receipt = {**_base(draft), **_no_lead(draft.holder)}
                    continue
            if draft.kind not in recorded:
                one.page = page
                if draft.kind in (WORDS, CORRECT):
                    one.pointer, one.why = _way(
                        draft, held, _act_pointer(draft, at, page, person=person))
                continue
            if draft.tell:
                found = on_record(draft.holder, draft.act, settings)
                if found is None:
                    one.receipt = {**_base(draft), "state": REFUSED,
                                   "reason": f"{draft.item} of {draft.holder} holds no record "
                                             "made by this act: not on record",
                                   "fix": None}
                    continue
                one.receipt = {**_base(draft), **_facts(found, draft)}
                one.recorded = True
                continue
            if actor is None:
                actor = by or actors.default()
            try:
                facts = _record(draft, held, at, by=actor, settings=settings, page=page)
            except UnfencedTest:
                raise
            except RoundsError as exc:
                one.receipt = {**_base(draft), **_refusal(exc)}
                continue
            one.receipt = {**_base(draft), **facts, **_freed(draft, held, settings)}
            one.recorded = True
        messages = []
        if comms is not None:
            pending = [one for one in fresh
                       if one.chain and (one.recorded or (not one.receipt
                                                         and one.draft.kind not in recorded))]
            accepted: set[str] = set()
            while pending:
                by_recipient: dict[str, list[_Done]] = {}
                later = {recipient for one in pending for recipient in one.chain[1:]}
                for one in pending:
                    if one.chain[0] not in later:
                        by_recipient.setdefault(one.chain[0], []).append(one)
                if not by_recipient:
                    first = pending[0].chain[0]
                    by_recipient[first] = [one for one in pending
                                           if one.chain[0] == first]
                for recipient, listed in by_recipient.items():
                    if recipient in accepted:
                        for one in listed:
                            one.tries.append(
                                f"{recipient}: already accepted another message in this call")
                            one.chain.pop(0)
                            if not one.chain:
                                why = f"comms did not take it ({'; '.join(one.tries)})"
                                if one.recorded:
                                    one.receipt.update(state=NOT_TOLD, not_told=why)
                                else:
                                    one.receipt = {**_base(one.draft), "state": REFUSED,
                                                   "reason": why, "fix": None}
                        continue
                    if can_start is not None and not can_start():
                        for one in listed:
                            if one.recorded:
                                one.receipt.update(state=NOT_TOLD,
                                                   not_told="time ran out before telling the lead")
                            else:
                                one.receipt = {**_base(one.draft), "state": NOT_RUN,
                                               "reason": "time ran out"}
                            one.chain.clear()
                        continue
                    sent = tell(comms, recipient,
                                message_text(listed, helds, heading=message_heading), at)
                    messages.append(sent)
                    if sent.get("refused") is None:
                        accepted.add(recipient)
                        for one in listed:
                            _answered(one, sent, helds.get(one.draft.holder))
                            one.chain.clear()
                        continue
                    for one in listed:
                        one.tries.append(f"{recipient}: {sent['refused']}")
                        one.chain.pop(0)
                        if one.chain:
                            one.to = one.chain[0]
                            continue
                        why = f"comms did not take it ({'; '.join(one.tries)})"
                        if one.recorded:
                            one.receipt.update(state=NOT_TOLD, not_told=why)
                        else:
                            one.receipt = {**_base(one.draft), "state": REFUSED,
                                           "reason": why, "fix": None}
                pending = [one for one in pending if one.chain]
        if answered:
            _words_answered(answered, to, comms=comms, at=at, by=by or actors.default(),
                            settings=settings, page=page, can_start=can_start)
        for one in fresh:
            if not one.receipt:
                one.receipt = {**_base(one.draft), "state": RECORDED}
            elif "state" not in one.receipt:
                one.receipt["state"] = RECORDED
            receipts.keep(one.draft.key, one.receipt)
        return {"receipts": [one.receipt for one in done], "messages": messages}


_QUESTION = re.compile(r"[QP][1-9][0-9]*")


def _words_answered(listed: Sequence[_Done], to: str, *, comms: Any, at: str, by: str,
                    settings, page: str,
                    can_start: Callable[[], bool] | None = None) -> None:
    """Mark each question of `listed`, words drafts, answered with the act's pointer and
    the operator's words, and tell one name for each: the agent picked, then the first
    of the question's chain comms takes, one message per name. With `EACH` the chain
    starts at the asker. Each receipt is set: `RECORDED` with who was told (None for
    nobody), `REFUSED` when the question takes no mark."""
    chains: dict[str, list[str]] = {}
    asked: dict[str, tuple[str, states.Question, str]] = {}
    for one in listed:
        draft = one.draft
        found = on_record(draft.holder, draft.act, settings)
        if found is not None:
            one.receipt = {**_base(draft), **_facts(found, draft), "again": True,
                           "state": RECORDED}
            continue
        try:
            name, state, project_lead = answering.read(draft.holder, settings)
        except RoundsError as exc:
            one.receipt = {**_base(draft), **_refusal(exc)}
            continue
        question = questions.find(state, draft.item)
        why = answering.unmarkable(question, state, draft.item, name, answered=True)
        if why is not None:
            one.receipt = {**_base(draft), "state": REFUSED, "reason": why.reason,
                           "fix": why.fix}
            continue
        if not (draft.text or "").strip():
            one.receipt = {**_base(draft), "state": REFUSED,
                           "reason": f"words for {draft.item} say nothing",
                           "fix": "write the answer, or pick an option"}
            continue
        asked[draft.key] = (name, question, pointer(draft.act, at, page))
        names = answering.chain(question, state, project_lead)
        if to and to != EACH:
            names = [to, *names]
        chains[draft.key] = list(dict.fromkeys(names))
    by_key = {one.draft.key: one for one in listed}

    def text(_name: str, keys: list[str]) -> str:
        messages = []
        for key in keys:
            draft = by_key[key].draft
            message = answering.answer_text(
                asked[key][0], asked[key][1], asked[key][2], draft.text)
            if draft.said and draft.said != draft.text:
                message += ("\n\nThe operator also supplied this quotation:\n"
                            f"{quoted(draft.said)}")
            if _wording_lines(draft):
                message += f"\n\n{WORDING}\n{quoted(draft.wording)}"
            messages.append(message)
        return "\n\n".join(messages)

    told, _tries = answering.tell_each(comms, chains, text, can_send=can_start)
    for key, (name, _question, ptr) in asked.items():
        one = by_key[key]
        draft = one.draft
        if can_start is not None and not can_start():
            one.receipt = {**_base(draft), "state": NOT_RUN,
                           "reason": "time ran out before marking it answered",
                           "to": told[key]}
            continue
        try:
            marked = answering.write_marks(
                name, [{"id": draft.item, "record": ptr, "words": draft.text,
                        "told": told[key]}],
                answered=True, by=by, settings=settings, wait_s=WAIT_S, at=at)
        except UnfencedTest:
            raise
        except RoundsError as exc:
            one.receipt = {**_base(draft), **_refusal(exc)}
            continue
        if marked.left:
            why = marked.left[0][1]
            one.receipt = {**_base(draft), "state": REFUSED, "reason": why.reason,
                           "fix": why.fix}
            continue
        one.receipt = {**_base(draft), "state": RECORDED, "record": ptr, "at": at,
                       "answered": draft.item, "to": told[key]}
        if told[key] is None:
            one.receipt["nobody"] = "recorded; nobody to tell"


def _answered(one: _Done, sent: Mapping, held: _Held | None) -> None:
    """Set a draft's receipt from what became of its message."""
    draft = one.draft
    told = {"to": sent["to"], "at": sent["at"], "id": sent.get("id"),
            "delivery": sent.get("delivery")}
    refused = sent.get("refused")
    if one.recorded:
        one.receipt["to"] = sent["to"]
        if refused is None:
            one.receipt.update(state=RECORDED, message=told)
        else:
            one.receipt.update(state=NOT_TOLD, not_told=refused)
        return
    if refused is not None:
        one.receipt = {**_base(draft), "state": REFUSED, "to": sent["to"],
                       "reason": f"comms did not send it: {refused}", "fix": None}
        return
    one.receipt = {**_base(draft), "state": SENT, "to": sent["to"], "message": told}
    if draft.kind in (WORDS, CORRECT):
        if one.pointer is not None:
            one.receipt["record"] = one.pointer
        if one.why is not None:
            one.receipt["reason"] = one.why
        elif one.pointer is None:
            one.receipt["reason"] = UNMARKED_RECEIPT
        else:
            one.receipt["command"] = command(draft, held, one.pointer)
        return
    record = f"comms:{told['id']}" if told["id"] else THIS_MESSAGE
    one.receipt["command"] = command(draft, held, record)


# -- dropping a build ----------------------------------------------------------------------

def kept_why(kept: removal.Kept) -> str:
    """Why the removal rule keeps a folder, in words, with the paths that are work: what
    the drop's confirm, its receipt and the lead's message each say beside the path."""
    listed = ", ".join(kept.work[:10]) + (", ..." if len(kept.work) > 10 else "")
    return f"{kept.why} ({listed})" if kept.work else kept.why


def _judged(name: str, commissioned: Mapping, kind: str, settings) -> dict | None:
    """What the removal rule says now of one folder of a build: `{"kind", "path",
    "goes", "why"}`, or None when the build records none or nothing is at its place."""
    if not commissioned.get(kind):
        return None
    try:
        found = removal.judge(name, commissioned, kind, settings=settings)
    except RoundsError as exc:
        return {"kind": kind, "path": str(commissioned[kind]), "goes": False,
                "why": exc.reason}
    if found is None:
        return {"kind": kind, "path": str(commissioned[kind]), "goes": False,
                "why": "nothing is there"}
    if isinstance(found, removal.Kept):
        return {"kind": kind, "path": str(found.place), "goes": False,
                "why": kept_why(found)}
    return {"kind": kind, "path": str(found.place), "goes": True, "why": None}


def drop_facts(name: str, stage: str, *, settings=None) -> dict:
    """What the drop's confirm says of the open build of `stage` of the round `name`,
    read now, writing nothing: the build (branch, builder, when it was commissioned and
    the branch's tip), each of its folders with what the removal rule says of it now,
    and CI's own refs the drop removes. `open` is False, with `reason`, when the stage
    has no open build."""
    settings = own.load() if settings is None else settings
    made: dict[str, Any] = {"round": name, "stage": stage, "open": False, "reason": None,
                            "branch": None, "builder": None, "at": None, "tip": None,
                            "folders": [], "refs": []}
    try:
        held = _read(name, settings)
        build = builds.current(held.state, stage)
    except UnfencedTest:
        raise
    except RoundsError as exc:
        made["reason"] = exc.reason
        return made
    if build is None or build.ended is not None:
        made["reason"] = (f"{stage} has no open build" if build is None else
                          f"{stage} has no open build: its last was {build.ended}")
        return made
    commissioned = checking.commission_of(held.state, build)
    try:
        _key, root = folders.root(build.repo)
        tip = Git(root).branch(build.branch)
    except RoundsError:
        tip = None
    made.update(open=True, branch=build.branch,
                builder=step_workers.build_worker(held.state, build).builder,
                at=commissioned.get("at"), tip=tip,
                folders=[one for one in (_judged(name, commissioned, kind, settings)
                                         for kind in (removal.WORKTREE, removal.SCRATCH))
                         if one is not None],
                refs=[f"{remote} {ref}" for remote, ref in
                      ci_refs.of_build(held.state, build, settings)])
    return made


def _drop_text(name: str, stage: str, receipt: Mapping) -> str:
    lines = [f"The operator dropped the open build of {stage} of {name} on the rounds page "
             f"({receipt.get('record')}). The stage stays in the plan, owed."]
    if receipt.get("again"):
        lines.append("The drop was recorded earlier; the round's log holds it.")
    for path in receipt.get("removed") or ():
        lines.append(f"- removed {path}")
    for one in receipt.get("kept") or ():
        lines.append(f"- kept {one['path']}: {one['why']}")
    for one in receipt.get("refs") or ():
        lines.append(f"- {one}")
    if receipt.get("branch"):
        lines.append(f"The branch {receipt['branch']} stays, with every commit on it.")
    lines += ["", NOTHING_TO_RECORD]
    return "\n".join(lines)


def drop(name: str, stage: str, act: str, *, receipts: Receipts, comms: Any,
         settings=None, at: str | None = None, run_by: str | None = None) -> dict:
    """Drop the open build of `stage` of the round `name` as the operator's drop, with
    the page pointer of `act`, then tell the round's lead with comms and a lead. A drop
    posted again with one act id runs once; after a restart, a drop its act id already
    made reads as recorded and the lead is told."""
    settings = own.load() if settings is None else settings
    at = log.stamp() if at is None else at
    base = {"act": act, "holder": name, "item": stage, "kind": "drop"}
    with receipts.holding([act]):
        kept = receipts.get(act)
        if kept is not None:
            return {**kept, "repeat": True}
        try:
            held = _read(name, settings)
            found = on_record(name, act, settings)
            if found is not None:
                receipt = {**base, **_facts(found, Draft(act, name, stage, "drop")),
                           "again": True, "state": RECORDED, "removed": [], "kept": [],
                           "refs": [], "unscanned": []}
            else:
                dropped = dropping.drop_build(
                    name, stage, by=dropping.OPERATOR, record=pointer(act, at),
                    run_by=run_by or actors.default(), wait_s=WAIT_S, settings=settings)
                tips = dropped.event.get("tips") or [{}]
                receipt = {**base, "state": RECORDED, "record": dropped.record,
                           "at": dropped.event.get("at"), "dropped": stage,
                           "branch": tips[0].get("branch"), "tip": tips[0].get("tip"),
                           "removed": [str(one) for one in dropped.removed],
                           "kept": [{"path": str(one.place), "why": kept_why(one)}
                                    for one in dropped.kept],
                           "refs": [one.line() for one in dropped.refs],
                           "unscanned": list(dropped.unscanned)}
        except UnfencedTest:
            raise
        except RoundsError as exc:
            return {**base, **_refusal(exc)}
        if comms is None:
            receipt["not_told"] = "comms is not installed, so no one is told"
        elif not held.lead:
            receipt["not_told"] = f"no lead for {name}, so no one is told"
        else:
            sent = tell(comms, held.lead, _drop_text(name, stage, receipt), at)
            receipt["to"] = held.lead
            if sent.get("refused") is None:
                receipt["message"] = {key: sent.get(key) for key in ("to", "at", "id",
                                                                      "delivery")}
            else:
                receipt["not_told"] = sent["refused"]
        receipts.keep(act, receipt)
        return receipt


def drafts_of(body: Mapping) -> list[Draft]:
    """The drafts of a post's body, whose keys are lists of one length, a draft per
    place: `act`, `holder`, `item`, `kind`, `chose`, `text`, `tell` and `ruling`, an empty string
    standing for none. Raises `ValueError` naming the key that is wrong."""
    listed = {key: list(body.get(key) or ()) for key in
              ("act", "holder", "item", "kind", "chose", "text", "tell", "ruling")}
    n = len(listed["act"])
    for key, values in listed.items():
        if key in ("chose", "text", "tell", "ruling") and not values:
            listed[key] = [""] * n
        elif len(values) != n:
            raise ValueError(key)
    made = []
    for place in range(n):
        one = {key: values[place] for key, values in listed.items()}
        if not ACT_ID.fullmatch(one["act"]) or (one["tell"] and not ACT_ID.fullmatch(one["tell"])):
            raise ValueError("act" if not ACT_ID.fullmatch(one["act"]) else "tell")
        if one["kind"] not in KINDS:
            raise ValueError("kind")
        made.append(Draft(act=one["act"], holder=one["holder"], item=one["item"],
                          kind=one["kind"], chose=one["chose"] or None,
                          text=one["text"] or None, tell=one["tell"] or None,
                          ruling=one["ruling"] or None))
    return made


def comms_loaded() -> Any | None:
    """comms' API, None when comms is not installed."""
    return telling.comms_api()


def agents(comms: Any) -> dict:
    """The names comms' roster gives as bound, for the To picker: `{"agents", "reason",
    "comms"}`, an empty list with comms' reason when comms is not installed or its daemon
    can't be read; `comms` says whether comms is installed, as the answers route finds it,
    so the page words the tray as the route records it."""
    if comms is None:
        return {"agents": [], "reason": "comms is not installed", "comms": False}
    try:
        roster = comms.roster()
    except UnfencedTest:
        raise
    except Exception as exc:  # noqa: BLE001 - the picker says why it is empty
        return {"agents": [], "reason": str(exc) or type(exc).__name__, "comms": True}
    names = sorted({str(getattr(one, "qualified", "")) for one in roster.bound} - {""})
    return {"agents": names, "reason": None, "comms": True}


__all__ = ["WAIT_S", "PAGE_NAME", "CONNECTOR", "ACT_ID", "EACH", "PICK", "ACCEPT", "REJECT",
           "ON", "OFF", "DONE", "PARK", "UNPARK", "ANSWERED_BY", "WORDS", "CORRECT",
           "EXPLAIN", "PAGE_KINDS",
           "CONNECTOR_KINDS", "RECORDED_BY_PAGE",
           "AGENT_KINDS", "KINDS", "RECORDED", "NOT_TOLD", "SENT", "REFUSED", "KEPT",
           "THIS_MESSAGE", "TEXT", "SAID", "NOTHING_TO_RECORD", "UNMARKED",
           "UNMARKED_RECEIPT", "THROUGH_CONNECTOR", "WORDING", "PLAIN", "STAGES", "Draft",
           "Receipts", "on_record",
           "pointer", "quoted", "command", "message_text", "tell", "send", "drop_facts",
           "kept_why", "drop",
           "drafts_of", "comms_loaded", "agents"]
