"""The launcher's allow list: which agents an agent may launch without asking the user,
and the request that asks for any other.

**The list** is three settings behind their own switch: `allow.enabled` (off as shipped),
`allow.agents` (the standing agents, `name` or `name@scope`, compared as comms qualifies
a name: a bare name is global) and `allow.door` (where a request goes). `allow.wait_hours`
says how long a request waits. Off, nothing here is read for a launch: no process read,
no comms call, no new output, `allow` NULL on the row.

**Whose process** (`whose`): an agent's when the core's terminal walk names a harness
above it (`moxi.terminal.agent`) or it carries the stamp the queue puts on a command
job's run (`counting.QUEUE_RUN_ENV`); every other process is the user's, also when the
walk can't go on. It is read once per process.

**At declare** (`state_at_declare`, `ask`): with the list on, from an agent's process, a
listed name is recorded `listed`; any other is recorded `asked` and the request goes out
by the first door that can tell the user: as the declarer, under its own comms name
(`caller_identity`), to the door's identity, which a verified reply then answers; else a
notice the user answers at a terminal, under the declarer's own name when it has one,
else under the launcher's send-only name through comms' teller (`tell_operator`, or
`tell` to a named door). A notice counts once comms took it: a message id, or the
teller's record reading `sent` within `NOTICE_HOLD_S`. With no door the row is `untold`
with the reason, and `declare` refuses `no-door`.

**The answer** (`answer_of`) is read where the launch waits and at the queue's tick. A
reply counts only when comms attributes it `verified`, its author is the door recorded
on the row or of tier `operator` and never the agent that asked, it answers the request's
message, was sent to the name the request was sent as, and was posted after the request
and before its wait ran out. Its first word, case and punctuation folded, says yes or no
(`verdict`); any other is no answer, and so is a yes with a word that says no or wait
anywhere after it ("Yeah, no, don't launch it"): the door is told so once per reply, and
the request goes on waiting. The first counting reply decides, in one guarded write, at
the reply's own time (`_answered_at`). Expiry is decided after the replies were read.
comms absent, down, too old or raising is "not read now".

**A reply a chat wrote** (`_relayed`): comms knows that the connector's chat sent a
message, never whether the person or the chat's model worded it. So a reply by a name
comms lists as one that carries the operator's words (`operator_words`' `senders`, the
connector's names among them) counts only with the person's words: on comms' words line,
or in quotation marks after the yes or no. Words that say the opposite don't count, nor
does a yes in a reply that says no or wait anywhere. A bare yes or no is no answer, and
the chat is told once per request how to answer. The record and every line printed say
`relayed`, never that the user said it. A chat that makes up a quote is not caught.

**A yes the user gave the agent in its session** (`quote`) is recorded from `--said`,
for words that start with a yes, as a reply does.
Where the harness writes who wrote a message (`QUOTE_HARNESSES`), the words must be in a
message a person wrote in this session after the request (`found`); else the command
refuses `not-said`. Elsewhere the quote is recorded `unchecked` with the reason. A quoted
yes is the agent's word; `found` adds only that a person wrote those words here after the
request, never that the yes was about this request.

**Changing the list** (`check_change`, `change`, `make_request`): `allow.enabled`,
`allow.agents` and `allow.door` change in an agent's process only by a change the user
approved: a `declarations` row of kind `change`, whose yes `moxi launcher allow
--request ID` makes once, in one `moxi.config.set_many`.

**A module's request** (`approvals`) is a `declarations` row of kind `request`: it goes
out by the same doors, its answer is read by the same reader, at the tick whether the
list is on or off, and the user answers it at a terminal, or an agent quotes the user's
yes with `moxi launcher answer ID yes --said WORDS`. No launch takes it.

**A request no agent asks** (`ask_unattended`, interface 14) goes, with the module's words
alone, under the launcher's send-only name through comms' teller, to the chat (the
connector identity), or to the operator's lane where `allow.door` names it; a door set to
`terminal` or to an agent takes none. The message is marked as taking replies until the
request's end (comms' `replies_until`), so the chat's or the user's reply is read as any
door's; the mark comes off when the request is answered, used, ended or expired
(`unmark`). Nobody is told of its answer or its end (`asker_of`), and a yes typed to an
agent counts only from when that agent's session was shown it (`shown_since`): with no
agent behind it, none does.

**Words in parts** (`in_parts`): a request's words longer than `PART_CAP` go out first,
cut from the row's own words in parts of `PART_CAP`, each between a first and a last line
of the launcher's own, by whoever sends the question: as the agent, taking no reply, or
through the teller under the send-only name with a key per part and door, so no part
goes twice to one door. The question follows in a message of its own (`question_head`):
what is asked, the first line of the words cut at `SUBJECT_CAP`, how many parts there
are, to read them in order and put them to the user, and that a yes to it is to all of
them; none of the words is in it, and it alone takes the answer. `allow_parts` keeps the
door, the count and each part's message id as soon as comms took it; the first part not
taken leaves the row `untold` naming it, a request ended, answered or out of time
meanwhile gets no question (`RequestOver`), and parts taken by another door all go
again.

These checks guide agents that follow their rules; they are not a security boundary.
"""

from __future__ import annotations

import json
import os
import re
import socket
import string
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from moxi import exit as exits
from moxi import times
from moxi.config import ConfigError

from . import catalog, queue_store, store
from .listeners import REQUEST_ENV

#: The settings.
ENABLED, AGENTS, DOOR, WAIT = "allow.enabled", "allow.agents", "allow.door", "allow.wait_hours"
#: The three keys a change of the list covers, and their shipped values.
LIST_KEYS = (ENABLED, AGENTS, DOOR)
SHIPPED: Mapping[str, Any] = {ENABLED: False, AGENTS: (), DOOR: "connector"}
#: The two doors that are no comms identity of their own.
CONNECTOR, TERMINAL = "connector", "terminal"
#: The bounds of `allow.wait_hours`; a value outside is read as the nearer end.
WAIT_HOURS = (1, 24)
#: The request's states (`store.ALLOW_STATES`).
LISTED, ASKED, UNTOLD, ALLOWED, REFUSED, EXPIRED = store.ALLOW_STATES
#: The comms interface this reads, with `replies_to`, and the sessions interface, with
#: `writer`.
COMMS_INTERFACE = 9
#: The comms interface a request no agent asks needs: a send-only name's message that
#: takes replies (`replies_until`, `keeps_marked_replies`, `end_replies`).
MARKS_INTERFACE = 13
#: The most tries of one request no agent asks, each under a key of its own.
TRIES_CAP = 100
SESSIONS_INTERFACE = 7
#: The user's own comms name, and the attribution and tier a counting reply has.
OPERATOR = "operator"
VERIFIED = "verified"
#: The first words that say yes and no.
YES_WORDS = frozenset({"yes", "y", "yeah", "yep", "yup", "allow", "ok", "okay"})
NO_WORDS = frozenset({"no", "n", "nope", "nah", "deny", "refuse"})
#: The phrases that hold a no word and mean none: taken out of a reply, as whole words,
#: case and the mark for the apostrophe folded, before anything in it is judged. Matched
#: longest first; one alone leaves nothing to read, so it is asked again.
HARMLESS = (
    "no problem", "no problem at all", "not a problem", "no worries",
    "no worries at all",
    "no objection", "no objections", "no concerns", "no need to wait", "don't wait", "why not",
    "i don't mind", "don't see why not")
#: The opening words that say nothing, passed over before the first word is read.
OPENERS = ("um", "uh", "oh", "well", "hey", "alright", "right", "so", "i mean", "please")
#: The words and phrases past the first words of `YES_WORDS` that open a yes, each only
#: whole: "go" or "do" alone opens none.
MORE_YES = (
    "sure", "absolutely", "definitely", "certainly", "approved", "agreed", "fine",
    "go ahead", "go for it", "do it", "launch it", "start it", "of course", "sounds good",
    "sounds good to me",
    "looks good",
    "looks good to me",
    "i agree", "i approve", "i'm fine with", "that's fine", "that works",
    "please do")
#: The words beside the yes words, the opening words and the harmless phrases that a yes
#: may hold where the reading of the eight words alone would have been no answer: a yes
#: opened by one of `MORE_YES` or an opening word, or one a phrase of `HARMLESS` was taken
#: out of. Any other word in it, or a question mark anywhere, and it is asked again: naming
#: what is safe can't miss a refusal ("sure, if the tests pass", "launch it tomorrow").
SAFE_WORDS = (
    "it", "this", "that", "this one", "that one", "them", "the", "a", "launch", "start",
    "run", "go", "ahead", "proceed", "now", "and", "you", "can", "with", "by", "for", "me",
    "is", "good", "great", "perfect", "thanks", "thank you", "agent", "session",
    "launcher")
#: The words that make a person's quoted words a no wherever they stand, unless the words
#: start with a yes of `YES_WORDS`.
NEGATIONS = NO_WORDS | {"not", "don't", "dont", "never"}
#: The words that say no or wait: with one anywhere, and with any word in "n't", what
#: starts with a yes is no yes, once the phrases of `HARMLESS` are out ("yes, no problem"
#: is a yes). A yes nobody gave must not count.
HOLD_WORDS = NEGATIONS | {
    "abort", "cancel", "cannot", "cant", "couldnt", "decline", "didnt", "doesnt", "hang",
    "hold", "isnt", "later", "minute", "moment", "nevermind", "reject", "sec", "second",
    "shouldnt", "stop", "wait", "waiting", "wont", "wouldnt",
    # The words that put off or drop, in all their forms.
    "defer", "deferred", "deferring", "defers", "delay", "delayed", "delaying", "delays",
    "drop", "dropped", "dropping", "drops", "forget", "forgets", "forgetting", "forgot",
    "forgotten", "held", "holding", "holds", "leave", "leaves", "leaving", "left", "pause",
    "paused", "pauses", "pausing", "postpone", "postponed", "postponement", "postpones",
    "postponing", "skip", "skipped", "skipping", "skips"}
#: The forms of "put" that say wait with an "off" after them, at most two words on: "put
#: off", "put it off".
PUT_WORDS = frozenset({"put", "puts", "putting"})
#: The teller's record, the send-only name, and the first segment of this module's keys.
MODULE, SENDER, KEY_SEGMENT = "launcher", "console", "allow"
#: How long a notice's send is held for its record to read `sent`, in seconds.
NOTICE_HOLD_S = 10.0
#: The most replies `replies_to` gives for one read.
REPLY_LIMIT = 8
#: The name a `change` row carries: no launch takes a name with a space and brackets.
CHANGE_NAME = "<allow list>"
#: The start of a request's pointer when it has no comms message: the user answers at a
#: terminal.
TERMINAL_POINTER = "terminal:"
#: The `events` kind that keeps, once per reply (for a chat, once per request), that the
#: door was told it is no answer.
UNREAD = "allow-unread"
#: The posture of a request (the user may reply more than once: a first reply may be
#: neither yes nor no) and of a notice.
POSTURE_OPEN, POSTURE_NONE = "open", "none"
#: How a door answers: the words of a request's answer line.
CLEAR_YES = ("a clear yes, such as yes, no problem or sure, go ahead, or a no, then anything "
             "you want kept (a yes that also says no, wait or put it off, asks something or "
             "sets a condition or a time isn't counted).")
#: The words a reply that is neither yes nor no gets.
NOT_READ = ("not read as yes or no: reply with a clear yes, such as yes, no problem or sure, "
            "go ahead, or with a no; a yes that asks something or sets a condition or a time "
            "is asked again")
#: The words a reply that starts with a yes and also says no or wait gets.
NOT_PLAIN = ("not read as a yes, because it also says no or wait: reply with a clear yes, "
             "such as yes, no problem, or with a plain no")
#: What a chat's reply without the person's words gets, and how a chat answers.
NOT_QUOTED = ("not counted as an answer: a chat's yes or no counts only with the user's own "
              "words in quotes, saying the same, and a yes only when nothing in the reply "
              "says no or wait")
QUOTE_THEM = ('ask the user, then reply with yes or no and their exact words in quotes, '
              'like yes: "Yeah, launch it."')
#: How a chat's answer is known, in the record and in what is printed.
RELAYED = "relayed by {relay} as the user's words"
#: The ring's line, with no data in it.
RING_LAUNCH = "a request to launch an agent waits for your answer"
RING_CHANGE = "a request to change the launcher's allow list waits for your answer"
RING_REQUEST = "a Moxi module's request waits for your answer"
#: The harnesses whose session records say who wrote a message, so a quoted yes is looked
#: for there. Claude Code writes on each user message where it came from (`origin`), so
#: sessions' `writer` tells a person's message from one Moxi delivered. Codex, OpenCode,
#: Grok, Muse and Antigravity write no sender; for Pi and Cowork's audit log sessions
#: gives `person` for every plain user message, mail included, so it proves nothing
#: there; Copilot isn't read.
QUOTE_HARNESSES = frozenset({
    "claude",
})
#: Why a quoted yes is recorded unchecked.
NOT_TOLD_APART = "this harness doesn't tell a person's message from one Moxi delivered"
NO_SESSIONS = f"sessions is not installed or is older than interface {SESSIONS_INTERFACE}"
NO_SESSION_ID = "there is no session id"
UNREAD_RECORDS = "the session's records can't be read"
NO_TIMES = "its messages carry no time"
#: The start of `allow_why` on a module's request its asker ended (`approvals.end_approval`):
#: the row is `expired`, and no answer is read after it.
ENDED_WHY = "ended: "
#: The sessions interface a module's request reads a typed yes at: it gives each user
#: message `sent`, when the person sent it.
SENT_INTERFACE = 20
#: Why a typed yes to a module's request is not counted (`NotCounted`).
NOT_HELD = "no message they sent here since the request holds those words"
SENT_BEFORE = "they sent that message before the request"
NOT_TIMED = "the record doesn't say when that message was sent"
NOT_PLAIN_YES = "the message those words are in doesn't say a plain yes: {text}"
NO_WRITER = "this harness doesn't say who wrote a message"
OLD_SESSIONS = "sessions isn't installed, or is too old to read this session"
NO_RECORD = "this session has no id here, or its record can't be read"
NO_WINDOW = "nobody can type in this session"
NO_AGENT = "no agent asked this here: show it to them first with {text}, then ask"
#: The reasons after which a new answer in the session can count.
ASK_AGAIN = frozenset({NOT_HELD, SENT_BEFORE, NOT_TIMED, NOT_PLAIN_YES})
#: How much of the message that says no plain yes a refusal quotes.
SHOWN_CHARS = 200
#: The most characters of a module's words one message takes (comms takes 16,000 with
#: the launcher's lines and its own), the most parts its words go out in, and the most
#: characters of their first line that a question and the log name.
PART_CAP, PARTS_CAP, SUBJECT_CAP = 14000, 10, 200
#: Why an operator's reply to a module's request is not counted without comms' mark.
NO_MARK = ("not counted: a reply on the user's own lane counts only when comms marks it as "
           "sent by the person at their own terminal or page")
OLD_MARK = ("not counted: the comms here keeps no person mark, so a reply on the user's "
            "own lane can't count")
#: What a reply by a door that isn't the user's own lane, to a module's request, gets
#: without the person's words.
NOT_QUOTED_DOOR = ("not counted as an answer: a reply that isn't the user's own counts only "
                   "with the user's own words in quotes, saying the same, and a yes only "
                   "when nothing in the reply says no or wait")
#: The quote marks a quoted yes is folded without.
_QUOTES = "\"'`\u2018\u2019\u201a\u201b\u201c\u201d\u201e\u201f\u00ab\u00bb\u2039\u203a"
_FOLD = str.maketrans({mark: " " for mark in _QUOTES})
#: Words in quotation marks; an apostrophe opens none.
_QUOTED = re.compile("\"([^\"]+)\"|\u201c([^\u201d]+)\u201d|\u201e([^\u201c\u201d]+)"
                     "[\u201c\u201d]|\u00ab([^\u00bb]+)\u00bb")
#: The marks written for an apostrophe.
_APOSTROPHES = str.maketrans(dict.fromkeys("`\u00b4\u2018\u2019\u02bc", "'"))
_WORD = re.compile(r"[^\W_]+(?:'[^\W_]+)*")
#: What opens a yes (`_opened`): a word of `YES_WORDS`, or one of `MORE_YES`.
_PLAIN, _MORE = "plain", "more"
#: The phrases of `HARMLESS` as whole words, longest first, the yes phrases and the
#: opening words as words, longest first.
_HARMLESS = re.compile(r"(?<![\w'])(?:" + "|".join(
    r"\s+".join(map(re.escape, phrase.split()))
    for phrase in sorted(HARMLESS, key=len, reverse=True)) + r")(?![\w])(?!'\w)")
_MORE_YES = tuple(sorted((tuple(phrase.split()) for phrase in MORE_YES), key=len,
                         reverse=True))
_OPENERS = tuple(sorted((tuple(word.split()) for word in OPENERS), key=len, reverse=True))
#: Everything a yes may hold where every word has to be a known one (`_known`), longest
#: first.
_KNOWN = tuple(sorted({tuple(phrase.split()) for phrase in (
    *YES_WORDS, *MORE_YES, *OPENERS, *SAFE_WORDS)}, key=len, reverse=True))


# -- refusals ------------------------------------------------------------------------------


class NoDoor(catalog.Refused):
    """No door could tell the user of a request; the row is `untold`."""

    code = "no-door"


class NotAtTerminal(catalog.Refused):
    """`answer` from an agent's process."""

    code = "not-at-terminal"

    def __init__(self, *, request: bool = False):
        if request:
            super().__init__("answer", "moxi launcher answer records the user's own answer "
                                       "to a module's request only at their own terminal, "
                                       "and this run is no person's at a terminal",
                             "the user answers at their own terminal; an agent that was "
                             "given a yes in its session quotes it with --said")
            return
        super().__init__("answer", "moxi launcher answer records the user's own answer, "
                                   "and this is an agent's process",
                         "the user answers at their own terminal; an agent that was given "
                         "a yes in its session quotes it with --said")


class NotCounted(catalog.Refused):
    """A typed yes to a module's request that the launcher can't count: nothing is
    recorded and the request goes on waiting. `reason` is one of the reasons above (the
    template, for `NOT_PLAIN_YES`) and `said` it filled in."""

    code = "not-counted"

    def __init__(self, reason: str, shown: str = ""):
        self.reason = reason
        self.said = (reason.format(text=shown) if reason in (NOT_PLAIN_YES, NO_AGENT)
                     else reason)
        super().__init__("said", f"not counted: {self.said}",
                         "ask the user again here" if reason in ASK_AGAIN
                         else "the user answers at their own terminal")


class RequestUnknown(catalog.Refused):
    """No request has the id."""

    code = "request-unknown"

    def __init__(self, request: str):
        super().__init__("request", f"no request has the id {request}",
                         "moxi launcher log --table declarations lists them")


class AlreadyAnswered(catalog.Refused):
    """A request that is no longer asked: answered, expired or used."""

    code = "already-answered"

    def __init__(self, row: store.Declaration):
        super().__init__("request", f"request {row.declaration_id} is {state_words(row)}",
                         "the first answer decides; a later one changes nothing")


class SaidByUser(catalog.Refused):
    """`--said` from the user's own process: there is nobody to quote."""

    code = "no-one-to-quote"
    exit_code = exits.USAGE

    def __init__(self, request: str):
        super().__init__("said", "--said quotes a yes the user gave an agent, and this is "
                                 "the user's own process",
                         f"answer it yourself: moxi launcher answer {request} yes (or no)")


class NotASession(catalog.Refused):
    """`--said` from a queued command job, which runs in no session."""

    code = "not-a-session"

    def __init__(self):
        super().__init__("said", "a queued command job runs in no session, so it has no "
                                 "user's words to quote",
                         "ask the user to answer the request")


class SaidEmpty(catalog.Refused):
    """`--said` with no words."""

    code = "said-empty"

    def __init__(self):
        super().__init__("said", "--said holds no words", 'quote the user exactly: '
                                                         '--said "THEIR WORDS"')


class SaidNo(catalog.Refused):
    """`--said` words that say no."""

    code = "said-no"

    def __init__(self, words: str):
        super().__init__("said", f"the words quoted say no: {words}",
                         "a no is not a yes; do not launch it")


class SaidNotYes(catalog.Refused):
    """`--said` words that are no yes and no plain no: they don't start with a yes, they
    do and also say no or wait, or the yes holds a word that isn't a known one."""

    code = "said-not-yes"

    def __init__(self, words: str):
        if says_both(words):
            super().__init__("said", "the words quoted start with a yes but also say no or "
                                     f"wait: {words}",
                             "ask the user for a plain yes or a plain no to this request, "
                             "and quote the whole answer; don't leave a part out")
            return
        super().__init__("said", f"the words quoted are no clear yes: {words}",
                         "ask the user for a clear yes, such as yes, no problem or sure, "
                         "go ahead, or a no to this request, and quote their answer from "
                         "its yes on; a yes that asks something or sets a condition or a "
                         "time is none")


class NotSaid(catalog.Refused):
    """No message a person wrote in this session since the request holds the words."""

    code = "not-said"

    def __init__(self):
        super().__init__("said", "no message a person wrote in this session since the "
                                 "request holds these words",
                         "quote them exactly, or ask the user to say it again as a "
                         "message of its own, or to answer the request")


class ListChangeRefused(ConfigError):
    """A change of `allow.enabled`, `allow.agents` or `allow.door` in an agent's process
    with no approved change making it."""

    exit_code = exits.REFUSED

    def __init__(self, where: object, key: str):
        asks = {ENABLED: "--on (or --off)", AGENTS: "--add NAME",
                DOOR: "--door DOOR"}[key]
        super().__init__(where, key, f"{key} changes only with the user's approval",
                         f"ask for it with moxi launcher allow {asks}")


class ChangeUnknown(catalog.Refused):
    """No change has the id."""

    code = "change-unknown"

    def __init__(self, request: str):
        super().__init__("request", f"no change of the allow list has the id {request}",
                         "moxi launcher log --table declarations lists them")


class ChangeHeld(catalog.Refused):
    """A change not answered yet, with what the read of its answer said (a reply that
    didn't count, and why)."""

    code = "change-held"
    exit_code = exits.TEMPFAIL

    def __init__(self, row: store.Declaration, lines: Sequence[str] = ()):
        why = "".join(f"; {line}" for line in lines)
        super().__init__("request", f"change {row.declaration_id} waits for the user's "
                                    f"answer: {where_words(row)}{why}",
                         f"run moxi launcher allow --request {row.declaration_id} again "
                         "once the answer is yes")


class ChangeRefused(catalog.Refused):
    """A change the user refused."""

    code = "change-refused"

    def __init__(self, row: store.Declaration):
        super().__init__("request", f"{refuser(row)} refused change {row.declaration_id}, "
                                    f"{words_known(row)}",
                         "the list stays as it is")


class ChangeExpired(catalog.Refused):
    """A change not answered in time, or whose yes is older than `allow.wait_hours`."""

    code = "change-expired"

    def __init__(self, row: store.Declaration, *, stale_yes: bool = False):
        problem = (f"the user's yes to change {row.declaration_id} is older than "
                   "allow.wait_hours" if stale_yes else
                   f"change {row.declaration_id} was not answered within allow.wait_hours")
        super().__init__("request", problem, "ask again with moxi launcher allow")


class ChangeUsed(catalog.Refused):
    """A change already made."""

    code = "change-used"

    def __init__(self, row: store.Declaration):
        super().__init__("request", f"change {row.declaration_id} was made already; one "
                                    "approval makes one change",
                         "ask again with moxi launcher allow")


# -- whose process -------------------------------------------------------------------------


@dataclass(frozen=True)
class Who:
    """Whose process this is: the harness the terminal walk named above it, and whether
    it carries the queue's stamp on a command job's run."""

    harness: str | None = None
    queued: bool = False

    @property
    def agent(self) -> bool:
        return self.harness is not None or self.queued


_WHO: Who | None = None


def whose() -> Who:
    """Whose process this is, read once per process (module doc)."""
    global _WHO
    if _WHO is None:
        _WHO = read_process()
    return _WHO


def read_process(env: Mapping[str, str] | None = None) -> Who:
    """The process test itself, with no cache."""
    from . import counting

    env = os.environ if env is None else env
    queued = bool(env.get(counting.QUEUE_RUN_ENV))
    try:
        from moxi import terminal

        harness = terminal.agent()
    except Exception:  # noqa: BLE001 -- a walk that can't go on: the user's
        harness = None
    return Who(harness, queued)


# -- the settings --------------------------------------------------------------------------


def current() -> Mapping[str, Any]:
    """The launcher's settings now (`settings.current`)."""
    from . import settings

    return settings.current()


def _value(found: Mapping[str, Any], key: str) -> Any:
    try:
        return found[key]
    except (KeyError, TypeError):
        return SHIPPED.get(key)


def is_on(found: Mapping[str, Any] | None = None) -> bool:
    """Whether `allow.enabled` is on in `found` (the settings now when None)."""
    return _value(current() if found is None else found, ENABLED) is True


def wait_hours(found: Mapping[str, Any]) -> int:
    """`allow.wait_hours`, read as the nearer end when outside its bounds."""
    value = _value(found, WAIT)
    if not isinstance(value, int) or isinstance(value, bool):
        return WAIT_HOURS[1]
    return max(WAIT_HOURS[0], min(WAIT_HOURS[1], value))


def qualified(name: str) -> str:
    """`name` as comms qualifies it: a bare name and `name@global` are the global name,
    written bare."""
    bare, sep, scope = str(name).partition("@")
    return bare if not sep or scope in ("", "global") else f"{bare}@{scope}"


def is_listed(name: str, agents: Sequence[str]) -> bool:
    """Whether `name` is on the list `agents`."""
    want = qualified(name)
    return any(qualified(str(item)) == want for item in agents or ())


def until_of(row: store.Declaration, found: Mapping[str, Any]) -> datetime:
    """When the request `row` stops waiting."""
    return store.parse_time(row.created_at) + timedelta(hours=wait_hours(found))


# -- comms ---------------------------------------------------------------------------------


def comms_api(interface: int = COMMS_INTERFACE) -> tuple[Any | None, str]:
    """comms' API at `interface` (`COMMS_INTERFACE` by default), or None with why."""
    from moxi import modules

    if not modules.available("comms"):
        return None, "comms is not installed"
    found = modules.load("comms", interface=interface)
    if not found.ok:
        return None, (f"comms does not offer interface {interface} "
                      f"({found.reason}); upgrade comms")
    return found.api, ""


def _own_name(api: Any) -> str | None:
    try:
        name = api.caller_identity()
    except Exception:  # noqa: BLE001 -- no name proven
        return None
    return name if isinstance(name, str) and name else None


def _connector(api: Any) -> tuple[str | None, str]:
    """comms' connector identity, or None with why."""
    try:
        identity = api.chat_link().identity
    except Exception as exc:  # noqa: BLE001 -- comms' config unreadable
        return None, f"comms' connector identity can't be read ({_line(exc)})"
    if not isinstance(identity, str) or not identity:
        return None, "no connector identity is set ([connector] identity)"
    return identity, ""


def _line(exc: BaseException) -> str:
    text = str(exc).strip()
    return text.splitlines()[0] if text else type(exc).__name__


def _refusal(result: Any) -> str:
    refusal = getattr(result, "refusal", None)
    code = getattr(refusal, "code", None) or getattr(result, "outcome", None) or "refused"
    text = getattr(refusal, "text", None)
    return f"{code}: {text}" if text else str(code)


def _ring(api: Any, what: str) -> str:
    """Ring the connector identity's chat once, and say how it went in one line."""
    try:
        ringing = api.ring_chat(by=MODULE, what=what)
    except Exception as exc:  # noqa: BLE001 -- a ring never decides whether one was told
        return f"the chat was not rung: {_line(exc)}"
    state = str(getattr(ringing, "state", "") or "unknown")
    if state == "rung":
        return "the chat was rung"
    why = getattr(ringing, "why", None) or ""
    wait = getattr(ringing, "wait_s", None)
    if state == "too-soon" and isinstance(wait, (int, float)):
        why = f"try again in {wait:.0f} s"
    return f"the chat was not rung ({state}{': ' + why if why else ''}); it is not tried again"


# -- the request's words -------------------------------------------------------------------


def _host() -> str:
    return socket.gethostname() or "this machine"


def _stamp_now() -> str:
    return _stamp_of(datetime.now(timezone.utc))


def _stamp_of(moment: datetime) -> str:
    """`moment` as a pointer's UTC time, to the second."""
    return moment.astimezone(timezone.utc).strftime(  # noqa: MX7 -- a stored UTC stamp
        "%Y-%m-%dT%H:%M:%SZ")


def request_words(row: store.Declaration, until: datetime, work_dir: str) -> str:
    """What a request says, before its answer line."""
    asked = (f"by {asker_of(row) or row.actor} in {work_dir} on {_host()} at {times.moment(row.created_at)}. "
             f"Request {row.declaration_id}. It waits until "
             f"{times.moment(store.stamp(until))}.")
    if row.kind == store.CHANGE_KIND:
        steps = "\n".join(step_words(step) for step in steps_of(row))
        return f"Change the launcher's allow list?\n{steps}\nAsked {asked}"
    if row.kind == store.REQUEST_KIND and in_parts(row):
        return f"{question_head(row)}\nAsked {asked}"
    if row.kind == store.REQUEST_KIND:
        return f"{row.allow_module} asks: {row.allow_question}\nAsked {asked}"
    return f"Launch {row.name}? Kind {row.kind}, owner {row.owner}, asked {asked}"


def in_parts(row: store.Declaration) -> bool:
    """Whether module request `row`'s words are longer than one message takes, so they go
    out in parts before the question."""
    return row.kind == store.REQUEST_KIND and len(row.allow_question or "") > PART_CAP


def parts_of(row: store.Declaration) -> list[str]:
    """The words of request `row`, as recorded, in parts of `PART_CAP` characters."""
    words = str(row.allow_question or "")
    return [words[at:at + PART_CAP] for at in range(0, len(words), PART_CAP)]


def subject_of(row: store.Declaration) -> str:
    """What request `row` is about: the first line of its words, cut at `SUBJECT_CAP`
    characters with a word that the whole is in part 1."""
    lines = str(row.allow_question or "").splitlines()
    first = lines[0].rstrip() if lines else ""
    if len(first) <= SUBJECT_CAP:
        return first
    return f"{first[:SUBJECT_CAP]}... (cut here; the whole is in part 1)"


def part_text(row: store.Declaration, number: int, count: int, words: str) -> str:
    """Part `number` of `count` of request `row`'s words: a line of the launcher's own,
    the words, and a last line of its own, so a cut on a space or a line break stays as
    it is and no part ends in comms' words line."""
    rid = row.declaration_id
    return (f"Part {number} of {count} of request {rid}, {row.allow_module}'s, about: "
            f"{subject_of(row)}. The question comes in a message of its own, after part "
            f"{count}; a reply to a part is not read.\n{words}\n"
            f"End of part {number} of {count} of request {rid}.")


def question_head(row: store.Declaration) -> str:
    """The start of the question of a request whose words went out in parts: what it asks
    and about what, where the words are, and the order to read them; none of the words."""
    count, rid = len(parts_of(row)), row.declaration_id
    return (f"{row.allow_module} asks: {subject_of(row)}\nThe whole text is in the {count} "
            f"parts before this one, request {rid}, parts 1 to {count}. Read all of them, "
            "in order, and put them to the user before you ask; don't clear older mail "
            "before you have read them all, since a cleared part is not shown again. A yes "
            "is to all of it. "
            'Where the text says to answer "this message", answer this question as its '
            "last line says: a reply to a part is not read.")


def reply_line(row: store.Declaration, by: str, *, to_chat: bool = False) -> str:
    """The answer line of a request the door's reply answers; a chat is told that only the
    person can answer and to quote them."""
    if to_chat:
        return (f"Only the user can answer this, so don't answer it yourself: {QUOTE_THEM} "
                f"Reply to this message (your reply goes to {by}); a reply without their "
                f"words is no answer. Or the user answers at a terminal on {_host()}: moxi "
                f"launcher answer {row.declaration_id} yes (or no).")
    return (f"Reply to this message (your reply goes to {by}): {CLEAR_YES} Or, at a "
            f"terminal on {_host()}: moxi launcher answer "
            f"{row.declaration_id} yes (or no).")


def terminal_line(row: store.Declaration, until: datetime) -> str:
    """The answer line of a notice answered at a terminal."""
    return (f"It can't take a reply. To answer, at a terminal on {_host()}: moxi launcher "
            f"answer {row.declaration_id} yes (or no) [--words TEXT], before "
            f"{times.moment(store.stamp(until))}.")


# -- asking --------------------------------------------------------------------------------


@dataclass(frozen=True)
class Asked:
    """A request that reached the user: the row as recorded, the door it went to (an
    identity, or `terminal`), the message that told the user, whether the door's reply
    answers it, and the ring's line, if one was rung."""

    row: store.Declaration
    door: str
    message: str
    replies: bool
    ring: str | None = None

    def held_line(self) -> str:
        """The `held:` line `declare` prints."""
        row = self.row
        if self.replies:
            told = f"the request went to {self.door} as comms:{self.message}"
        else:
            told = f"you were told through comms:{self.message} and answer at a terminal"
        return (f"held: {row.name} is not on the allow list; {told}; launch with this mark "
                "once the answer is yes")

    def data(self) -> dict[str, Any]:
        return {"allow": self.row.allow, "door": self.door, "message": self.message,
                "replies": self.replies, "ring": self.ring}


def state_at_declare(name: str, found: Mapping[str, Any] | None = None) -> str | None:
    """The `allow` a declaration of `name` is recorded with: None while the list is off
    or the process is the user's, `listed` for a name on the list, `asked` otherwise."""
    found = current() if found is None else found
    if not is_on(found) or not whose().agent:
        return None
    return LISTED if is_listed(name, _value(found, AGENTS) or ()) else ASKED


def ask(row: store.Declaration, *, found: Mapping[str, Any], api: Any = ...,
        work_dir: str | None = None) -> Asked:
    """Send the request `row` (recorded `asked`) by the first door that can tell the user,
    record how, and return it; with no door, record the row `untold` with the reason and
    raise `NoDoor` (module doc)."""
    work_dir = os.getcwd() if work_dir is None else work_dir
    why = ""
    if api is ...:
        api, why = comms_api()
    if api is None:
        _untold(row, why or "comms is not installed")
    until = until_of(row, found)
    words = request_words(row, until, work_dir)
    ring_what = {store.CHANGE_KIND: RING_CHANGE,
                 store.REQUEST_KIND: RING_REQUEST}.get(row.kind, RING_LAUNCH)
    door = str(_value(found, DOOR) or CONNECTOR)
    connector, no_connector = _connector(api)
    if door in (CONNECTOR, TERMINAL):
        if connector is None:
            _untold(row, no_connector)
        door_identity = connector
    else:
        door_identity = door
    door_identity = qualified(door_identity)
    own = _own_name(api)
    if own is not None and qualified(own) == door_identity:
        _untold(row, f"requests go to {door_identity}, which is the agent that asks, and it "
                     "can't answer its own request")
    if in_parts(row):
        row = _parts_out(row, api, door, door_identity, own, until)
    refused = ""
    if own is not None and door != TERMINAL:
        to_chat = ((connector is not None and door_identity == qualified(connector))
                   or (row.kind == store.REQUEST_KIND and door_identity != OPERATOR))
        text = f"{words}\n{reply_line(row, own, to_chat=to_chat)}"
        try:
            sent = api.send(api.Sender.session(), door_identity, text, posture=POSTURE_OPEN,
                            no_cap=True)
        except Exception as exc:  # noqa: BLE001 -- the notice is tried next
            sent, refused = None, _line(exc)
        message = getattr(sent, "message_id", None)
        if message:
            ring = _ring(api, ring_what) if door == CONNECTOR else None
            return _recorded(row, Asked(row, door_identity, str(message), replies=True, ring=ring),
                             allow_door=door_identity, allow_ask=str(message), allow_to=own)
        if sent is not None:
            refused = _refusal(sent)
    notice = f"{words}\n{terminal_line(row, until)}"
    if own is not None:
        return _notice_as(row, api, own, door_identity, notice, ring_what, refused)
    return _notice_teller(row, api, door, door_identity, notice, ring_what)


def _recorded(row: store.Declaration, asked: Asked, **values: Any) -> Asked:
    """Record how request `row` was asked. A request whose words went out in parts reads
    `untold` until its question went, and `asked` from then."""
    states: tuple[str, ...] = (ASKED,)
    if in_parts(row):
        states, values = (ASKED, UNTOLD), {"allow": ASKED, "allow_why": None, **values}
    conn = store.connect()
    try:
        store.set_allow(conn, row.declaration_id, states=states, **values)
        now = store.get_declaration(conn, row.declaration_id) or row
    finally:
        conn.close()
    return Asked(now, asked.door, asked.message, replies=asked.replies,
                 ring=asked.ring)


def _notice_as(row: store.Declaration, api: Any, own: str, door_identity: str,
               notice: str, ring_what: str, refused: str) -> Asked:
    """The notice under the declarer's own comms name, answered at a terminal."""
    try:
        sent = api.send(api.Sender.session(), door_identity, notice, posture=POSTURE_NONE)
    except Exception as exc:  # noqa: BLE001 -- no door left
        sent, why = None, _line(exc)
    else:
        why = _refusal(sent)
    message = getattr(sent, "message_id", None)
    if not message:
        before = f"the request was refused ({refused}), and " if refused else ""
        _untold(row, f"{before}comms refused the notice to {door_identity} sent as {own} "
                     f"({why})")
    ring = _ring(api, ring_what)
    return _recorded(row, Asked(row, TERMINAL, str(message), replies=False, ring=ring),
                     allow_door=TERMINAL, allow_ask=TERMINAL_POINTER + row.declaration_id,
                     allow_told=str(message))


def _notice_teller(row: store.Declaration, api: Any, door: str, door_identity: str,
                   notice: str, ring_what: str) -> Asked:
    """The notice under the launcher's send-only name, through comms' teller."""
    key = (KEY_SEGMENT, row.declaration_id, "notice")
    start = time.monotonic()
    ring = None
    try:
        if door in (CONNECTOR, TERMINAL):
            tell = api.tell_operator(MODULE, SENDER, key, notice, ring_what, ring=False)
            told = getattr(tell, "told", None)
            if told is None:
                _untold(row, getattr(tell, "why", "") or "comms sent no copy")
            if not getattr(told, "already_told", False):
                ring = _ring(api, ring_what)
        else:
            told = api.tell(MODULE, SENDER, key, [door_identity], notice,
                            hold_s=NOTICE_HOLD_S)
        told = _sent_within(api, key, told, start)
    except NoDoor:
        raise
    except Exception as exc:  # noqa: BLE001 -- comms could not take it
        _untold(row, f"comms could not take the notice ({_line(exc)})")
    state = str(getattr(told, "state", "") or "unknown")
    message = next((str(send.message_id) for send in getattr(told, "sends", ()) or ()
                    if getattr(send, "message_id", None)), None)
    if state != "sent" or message is None:
        why = getattr(told, "why", "") or ""
        _untold(row, f"the notice to {door_identity} reads {state} after "
                     f"{NOTICE_HOLD_S:.0f} s{': ' + why if why else ''}")
    return _recorded(row, Asked(row, TERMINAL, message, replies=False, ring=ring),
                     allow_door=TERMINAL, allow_ask=TERMINAL_POINTER + row.declaration_id,
                     allow_told=message)


def _sent_within(api: Any, key: tuple[str, ...], told: Any, start: float) -> Any:
    """The teller's record `told` of `key`, waited on until it reads `sent` or
    `NOTICE_HOLD_S` from `start` has run out."""
    while getattr(told, "state", None) != "sent":
        left = NOTICE_HOLD_S - (time.monotonic() - start)
        if left <= 0:
            break
        again = [t for t in api.retry_told(MODULE, prefix=key, hold_s=left)
                 if tuple(getattr(t, "key", ())) == key]
        if not again:
            break
        told = again[-1]
    return told


# -- words in parts ------------------------------------------------------------------------


def parts_held(row: store.Declaration) -> dict[str, Any]:
    """What `allow_parts` of request `row` holds: the door its parts went to (`door`),
    how many there are (`n`) and the message id of each part comms took there (`taken`,
    by part number); empty for none, and for a value that can't be read."""
    try:
        held = json.loads(row.allow_parts or "{}")
    except ValueError:
        return {}
    return held if isinstance(held, dict) else {}


def _note_parts(row: store.Declaration, door: str, count: int,
                taken: Mapping[str, str]) -> bool:
    conn = store.connect()
    try:
        return store.set_allow(conn, row.declaration_id, states=(UNTOLD,),
                               allow_parts=json.dumps({"door": door, "n": count,
                                                       "taken": dict(taken)},
                                                      sort_keys=True))
    finally:
        conn.close()


def _over(row: store.Declaration) -> None:
    conn = store.connect()
    try:
        now = store.get_declaration(conn, row.declaration_id) or row
    finally:
        conn.close()
    state = "out of time" if now.allow == UNTOLD else state_words(now)
    raise RequestOver("request", f"request {row.declaration_id} is {state} now, so its "
                                 "question was not sent",
                      "nothing more is sent for it")


def _send_parts(row: store.Declaration, door: str,
                send: Callable[[int, str], tuple[str | None, str]],
                untold: Callable[[store.Declaration, str], None],
                until: datetime) -> store.Declaration:
    """Send the parts of request `row`'s words (`in_parts`, recorded `untold`) to `door`
    that comms has not taken there yet, in order, with `send(number, text)`, which gives
    the message id or None with why. Parts taken by another door all go again. Each part
    is noted as soon as comms took it; at the first one not taken `untold` records why
    and raises. Raises `RequestOver` when the request was ended, answered or ran out of
    time meanwhile; else gives the row as it is now, for its question to follow."""
    parts = parts_of(row)
    count = len(parts)
    held = parts_held(row)
    taken: dict[str, str] = ({str(k): str(v) for k, v in (held.get("taken") or {}).items()}
                             if (held.get("door"), held.get("n")) == (door, count) else {})
    for number, words in enumerate(parts, 1):
        if taken.get(str(number)):
            continue
        try:
            message, why = send(number, part_text(row, number, count, words))
        except NoDoor:
            raise
        except Exception as exc:  # noqa: BLE001 -- comms could not take it
            message, why = None, _line(exc)
        if not message:
            untold(row, f"part {number} of {count} was not taken by {door} ({why}), so the "
                        "question was not sent; asking again sends the parts not taken, "
                        "then the question")
        taken[str(number)] = str(message)
        if not _note_parts(row, door, count, taken):
            _over(row)
    conn = store.connect()
    try:
        now = store.get_declaration(conn, row.declaration_id) or row
    finally:
        conn.close()
    if now.allow != UNTOLD or now.request_id is not None or datetime.now(timezone.utc) >= until:
        _over(now)
    return now


def _tell_part(api: Any, row: store.Declaration, door: str, number: int, text: str, *,
               operator: bool) -> tuple[str | None, str]:
    """Part `number` of request `row` under the launcher's send-only name through comms'
    teller, taking no reply: to the user's chat (`tell_operator`, unrung) with
    `operator`, else to `door`. Each try has a key of its own, `("allow", ID, "part",
    DOOR, NUMBER, N)`: a key the teller ended with nothing posted is passed for the next,
    and one it holds gives its message back, so a part is never sent twice to one door."""
    start = time.monotonic()
    told: Any = None
    key: tuple[str, ...] = ()
    for n in range(1, TRIES_CAP + 1):
        key = (KEY_SEGMENT, row.declaration_id, "part", door, str(number), str(n))
        if operator:
            tell = api.tell_operator(MODULE, SENDER, key, text, RING_REQUEST, ring=False)
            told = getattr(tell, "told", None)
            if told is None:
                return None, getattr(tell, "why", "") or "comms sent no copy"
        else:
            told = api.tell(MODULE, SENDER, key, [door], text, hold_s=NOTICE_HOLD_S)
        if not (getattr(told, "already_told", False) and _ended_empty(told)):
            break
    else:
        return None, f"{TRIES_CAP} tries reached no door"
    told = _sent_within(api, key, told, start)
    state = str(getattr(told, "state", "") or "unknown")
    message = next((str(send.message_id) for send in getattr(told, "sends", ()) or ()
                    if getattr(send, "message_id", None)), None)
    if state != "sent" or message is None:
        why = getattr(told, "why", "") or ""
        return None, f"it reads {state} after {NOTICE_HOLD_S:.0f} s{': ' + why if why else ''}"
    return message, ""


def _parts_out(row: store.Declaration, api: Any, door: str, door_identity: str,
               own: str | None, until: datetime) -> store.Declaration:
    """Send request `row`'s parts as `ask` sends its question: as the agent `own`, taking
    no reply, else through comms' teller."""
    def as_agent(number: int, text: str) -> tuple[str | None, str]:
        sent = api.send(api.Sender.session(), door_identity, text, posture=POSTURE_NONE)
        message = getattr(sent, "message_id", None)
        return (str(message), "") if message else (None, _refusal(sent))

    def by_teller(number: int, text: str) -> tuple[str | None, str]:
        return _tell_part(api, row, door_identity, number, text,
                          operator=door in (CONNECTOR, TERMINAL))

    return _send_parts(row, door_identity, as_agent if own is not None else by_teller,
                       _untold, until)


def _untold(row: store.Declaration, why: str) -> None:
    """Record `row` `untold` with `why` and raise `NoDoor`."""
    conn = store.connect()
    try:
        store.set_allow(conn, row.declaration_id, states=(ASKED, UNTOLD), allow=UNTOLD,
                        allow_why=why)
    finally:
        conn.close()
    rid = row.declaration_id
    if row.kind == store.CHANGE_KIND:
        raise NoDoor("request", f"no request could reach the user: {why}; the change "
                                f"waits as request {rid}, untold, and nothing has changed",
                     f"if the user is in this session, ask them here, and on a yes run "
                     f'moxi launcher allow --request {rid} --said "THEIR WORDS"; or the '
                     "user makes the change at their own terminal; or ask again once "
                     "comms answers")
    if row.kind == store.REQUEST_KIND:
        raise NoDoor("request", f"no request could reach the user: {why}; {row.allow_module}'s "
                                f"request waits as {rid}, untold",
                     f"if the user is in this session, ask them here, and on a yes run moxi "
                     f'launcher answer {rid} yes --said "THEIR WORDS"; or the user runs moxi '
                     f"launcher answer {rid} yes at their own terminal; or ask again once "
                     "comms answers")
    raise NoDoor("name", f"{row.name} is not on the allow list and no request could "
                         f"reach the user: {why}",
                 f"if the user is in this session, ask them here, and on a yes run moxi "
                 f'launcher run --declaration {rid} --said "THEIR WORDS". Or the user '
                 f"launches it, or adds {row.name} to the list, at their own terminal; or "
                 "declare again once comms answers")


# -- who asks, and the request no agent asks ---------------------------------------------


def shown_of(row: store.Declaration) -> dict[str, str] | None:
    """The sessions request `row` was shown to, `session:ID` and `by:NAME` to the time,
    or None for a row recorded before they were kept (and one that can't be read)."""
    if row.allow_shown is None:
        return None
    try:
        shown = json.loads(row.allow_shown)
    except ValueError:
        return {}
    return ({str(k): str(v) for k, v in shown.items()} if isinstance(shown, dict) else {})


def asker_of(row: store.Declaration) -> str | None:
    """Who is told of request `row`'s answer and end: its declarer on a row recorded
    before `allow_asker` was kept, else `allow_asker`, None while no agent asks it."""
    if shown_of(row) is None:
        return row.actor
    return row.allow_asker or None


def shown_keys(session_id: str | None, name: str | None) -> list[str]:
    """The keys of `allow_shown` an agent is known by: its session's id and its comms
    name (`first.comms_name`), never the OS user's name, which every session of that user
    shares; none with neither."""
    keys = [f"session:{session_id}"] if session_id else []
    return [*keys, f"by:{name}"] if name else keys


def with_shown(shown: Mapping[str, str] | None, keys: Sequence[str], at: datetime) -> str:
    """`shown` (`shown_of`'s) with each of `keys` added at `at`, as JSON; a key there
    already keeps its first time."""
    shown = dict(shown or {})
    for key in keys:
        shown.setdefault(key, store.stamp(at))
    return json.dumps(shown, sort_keys=True)


def shown_since(row: store.Declaration, session_id: str | None,
                name: str | None) -> datetime | None:
    """From when a yes typed to the agent in session `session_id`, with comms name
    `name`, counts for request `row`: when the request was asked, on a row recorded
    before the sessions shown were kept; else when that session (or name) was first shown
    it; None when it never was."""
    shown = shown_of(row)
    if shown is None:
        return store.parse_time(row.created_at)
    times_ = [store.parse_time(shown[key]) for key in shown_keys(session_id, name)
              if key in shown]
    return min(times_) if times_ else None


def own_command(row: store.Declaration) -> str:
    """The module's own command request `row` holds, quoted for this system's shell."""
    from .api import _shell_command

    try:
        argv = [str(word) for word in json.loads(row.allow_command or "[]")]
    except ValueError:
        argv = []
    return _shell_command(argv) if argv else f"moxi launcher answer {row.declaration_id}"


def unmark(row: store.Declaration, api: Any = ...) -> bool:
    """Take the reply mark off the message of request `row` that no agent asked, once it
    is answered, used, ended or expired; say whether comms took it off. A failure breaks
    nothing: comms lets the mark run out at the request's own end."""
    if row.allow_to != SENDER or not str(row.allow_ask or "").isdigit():
        return False
    return _end_reply_mark(int(str(row.allow_ask)), api)


def _end_reply_mark(message_id: int, api: Any) -> bool:
    if api is ...:
        api, _ = comms_api(MARKS_INTERFACE)
    end = getattr(api, "end_replies", None)
    if not callable(end):
        return False
    try:
        return bool(end(MODULE, SENDER, message_id))
    except Exception:  # noqa: BLE001 -- the mark runs out by itself
        return False


class NoDoorForGood(NoDoor):
    """A request no agent asks that can't be sent from here, now or later: no comms that
    keeps a reply to such a message, or no door for it."""


class RequestOver(NoDoorForGood):
    """A request ended, answered or out of time while its parts were sent: its question
    is not sent."""


def unattended_door(found: Mapping[str, Any], api: Any = ...) -> tuple[Any, str, bool]:
    """comms' API, the door a request no agent asks goes to, and whether that door is the
    chat (rung after the send). Raises `NoDoorForGood` where it can't go, and `NoDoor`
    where it can't go now (comms' daemon down)."""
    why = ""
    if api is ...:
        api, why = comms_api(MARKS_INTERFACE)
    if api is None:
        raise NoDoorForGood("request", why or "comms is not installed",
                            "the module tells the user its own way")
    keeps = getattr(api, "keeps_marked_replies", None)
    if not callable(keeps):
        raise NoDoorForGood("request", "this comms keeps no reply to a send-only name's "
                                       "message; upgrade comms",
                            "the module tells the user its own way")
    try:
        kept = keeps()
    except Exception as exc:  # noqa: BLE001 -- comms down: for now
        raise NoDoor("request", f"comms can't be read now ({_line(exc)})",
                     "ask again once comms answers") from None
    if kept is not True:
        raise NoDoorForGood("request", "comms' daemon keeps no reply to a send-only name's "
                                       "message; restart it on the comms installed",
                            "the module tells the user its own way")
    door = str(_value(found, DOOR) or CONNECTOR)
    if door == TERMINAL:
        raise NoDoorForGood("request", "allow.door is terminal, so requests take no reply",
                            "the module tells the user its own way")
    if qualified(door) == qualified(OPERATOR):
        return api, qualified(OPERATOR), False
    connector, no_connector = _connector(api)
    if connector is None:
        raise NoDoorForGood("request", no_connector, "the module tells the user its own way")
    return api, qualified(connector), True


def _ask_key(row: store.Declaration, n: int) -> tuple[str, ...]:
    return (KEY_SEGMENT, row.declaration_id, "ask", str(n))


def _ended_empty(told: Any) -> bool:
    """Whether the teller's record `told` ended with nothing posted, and none may have."""
    sends = getattr(told, "sends", ()) or ()
    return (getattr(told, "state", None) in ("incomplete", "nobody")
            and not any(getattr(send, "state", None) == "unknown"
                        or getattr(send, "message_id", None) for send in sends))


def ask_unattended(row: store.Declaration, *, found: Mapping[str, Any],
                   api: Any = ...) -> Asked:
    """Send request `row`, which no agent asks, with the module's words alone (module
    doc), record how and return it. Each try has a key of its own, `("allow", ID, "ask",
    N)`: a key the teller ended with nothing posted is passed for the next, and a key it
    holds is never sent again. With no door the row is recorded `untold` and `NoDoor`
    raised (`NoDoorForGood` where no later try can do better)."""
    try:
        api, door, chat = unattended_door(found, api)
    except NoDoor as exc:
        _untold_only(row, exc.problem)
        raise
    until = until_of(row, found)
    long = in_parts(row)
    text = unattended_question(row, until, chat=chat) if long else str(row.allow_question or "")
    told: Any = None
    try:
        if long:
            parted = row
            row = _send_parts(row, door, lambda number, part: _tell_part(
                api, parted, door, number, part, operator=False), _untold_now, until)
        for n in range(1, TRIES_CAP + 1):
            key = _ask_key(row, n)
            told = api.tell(MODULE, SENDER, key, [door], text, hold_s=NOTICE_HOLD_S,
                            replies_until=until.timestamp())
            if getattr(told, "already_told", False) and _ended_empty(told):
                continue
            if getattr(told, "state", None) == "trying" and getattr(told, "already_told",
                                                                       False):
                again = [t for t in api.retry_told(MODULE, prefix=key, hold_s=NOTICE_HOLD_S)
                         if tuple(getattr(t, "key", ())) == key]
                told = again[-1] if again else told
            break
        else:
            _untold_for_good(row, f"{TRIES_CAP} tries reached no door")
    except NoDoor:
        raise
    except Exception as exc:  # noqa: BLE001 -- comms could not take it now
        _untold_now(row, f"comms could not take the request ({_line(exc)})")
    send = next((one for one in getattr(told, "sends", ()) or ()
                 if getattr(one, "message_id", None)), None)
    state = str(getattr(told, "state", "") or "unknown")
    if state != "sent" or send is None:
        why = getattr(told, "why", "") or ""
        _untold_now(row, f"the request to {door} reads {state}{': ' + why if why else ''}")
    message = str(send.message_id)
    ring = _ring(api, RING_REQUEST) if chat else None
    if getattr(send, "replies_until", None) is None:
        asked = _recorded(row, Asked(row, TERMINAL, message, replies=False, ring=ring),
                          allow_door=TERMINAL,
                          allow_ask=TERMINAL_POINTER + row.declaration_id,
                          allow_told=message,
                          allow_why=f"comms posted comms:{message} to {door} without the "
                                    "mark that lets it take a reply, so no reply to it is "
                                    "read")
        return asked
    return _recorded(row, Asked(row, door, message, replies=True, ring=ring),
                     allow_door=door, allow_ask=message, allow_to=SENDER)


def unattended_question(row: store.Declaration, until: datetime, *, chat: bool) -> str:
    """The question of a request no agent asks whose words went out in parts: what it
    asks, where the words are, and how to answer it, which for the chat says that only
    the user's own quoted words count."""
    if chat:
        answer = (f"Only the user can answer this, so don't answer it yourself: {QUOTE_THEM} "
                  "Reply to this message; a reply without their words is no answer.")
    else:
        answer = f"Reply to this message: {CLEAR_YES}"
    return (f"{question_head(row)}\nIt waits until {times.moment(store.stamp(until))}. "
            f"{answer}")


def _untold_only(row: store.Declaration, why: str) -> None:
    conn = store.connect()
    try:
        store.set_allow(conn, row.declaration_id, states=(ASKED, UNTOLD), allow=UNTOLD,
                        allow_why=why)
    finally:
        conn.close()


def _untold_now(row: store.Declaration, why: str) -> None:
    _untold_only(row, why)
    raise NoDoor("request", why, "ask again once comms answers")


def _untold_for_good(row: store.Declaration, why: str) -> None:
    _untold_only(row, why)
    raise NoDoorForGood("request", why, "the module tells the user its own way")


# -- reading the answer --------------------------------------------------------------------


class CommsFailed(Exception):
    """comms could not be read now (`answer_of(strict=True)`)."""


@dataclass(frozen=True)
class Answer:
    """What one read of a request's answer found: the row after it, whether this read
    wrote the answer (or the expiry), and what the reader says (why a reply did not
    count, that comms was not read now)."""

    row: store.Declaration
    decided: bool = False
    lines: tuple[str, ...] = ()

    @property
    def state(self) -> str | None:
        return self.row.allow


def first_word(text: object) -> str:
    """The first word of `text` once the phrases of `HARMLESS` are out and the opening
    words of `OPENERS` passed over, case, punctuation and the mark for the apostrophe
    folded; where a yes phrase of `MORE_YES` starts, its first word ("please" of "please
    do")."""
    words, _ = _opened(text)
    return words[0] if words else ""


def _cleared(text: str) -> str:
    """`text` folded, with each phrase of `HARMLESS` in it taken out."""
    return _HARMLESS.sub(" ", text.translate(_APOSTROPHES).casefold())


def _opened(text: object) -> tuple[list[str], str | None]:
    """The words of `text` from its first word on (`first_word`), and the yes they open
    with: `_PLAIN` for a word of `YES_WORDS`, `_MORE` for one of `MORE_YES`, None for
    none."""
    if not isinstance(text, str):
        return [], None
    words = [word for word in (part.strip(string.punctuation + _QUOTES)
                               for part in _cleared(text).split()) if word]
    while words:
        if words[0] in YES_WORDS:
            return words, _PLAIN
        if any(tuple(words[:len(phrase)]) == phrase for phrase in _MORE_YES):
            return words, _MORE
        opener = next((one for one in _OPENERS if tuple(words[:len(one)]) == one), None)
        if opener is None:
            break
        words = words[len(opener):]
    return words, None


def _as_before(text: str) -> bool:
    """Whether `text` reads as the eight words alone read it: its first word is one of
    `YES_WORDS` and it holds no phrase of `HARMLESS`."""
    first = next((folded for folded in (word.strip(string.punctuation + _QUOTES).casefold()
                                        for word in text.split()) if folded), "")
    return first in YES_WORDS and _HARMLESS.search(
        text.translate(_APOSTROPHES).casefold()) is None


def _known(text: str) -> bool:
    """Whether every word of the yes `text` is a known one: a yes word or phrase, an
    opening word, a phrase of `HARMLESS` or one of `SAFE_WORDS`, with no question mark
    anywhere."""
    if "?" in text:
        return False
    words, _ = _opened(text)
    while words:
        found = next((one for one in _KNOWN if tuple(words[:len(one)]) == one), None)
        if found is None:
            return False
        words = words[len(found):]
    return True


def _unsafe(text: str) -> bool:
    """Whether the yes `text` is asked again for what it holds: where the eight words
    alone would have read no answer (`_as_before`), a word that isn't a known one."""
    return not _as_before(text) and not _known(text)


def _counts(reply: object, row: store.Declaration) -> tuple[bool, str]:
    """Whether `reply` counts as the user's answer to `row`, else why not (module doc)."""
    if not isinstance(reply, Mapping):
        return False, "a reply comms gave in a shape the launcher can't read was not counted"
    author = reply.get("author")
    if not isinstance(author, Mapping):
        return False, "a reply with no author was not counted"
    name = author.get("name")
    shown = name if isinstance(name, str) and name else "an unnamed author"
    if author.get("attribution") != VERIFIED:
        return False, (f"a reply by {shown} was not counted: comms does not attribute it "
                       "as verified")
    if not isinstance(name, str) or not name:
        return False, "a reply with no author's name was not counted"
    door = row.allow_door or ""
    if qualified(name) == qualified(row.allow_to or ""):
        return False, f"a reply by {name} was not counted: it is the agent that asked"
    if qualified(name) != qualified(door) and author.get("tier") != OPERATOR:
        return False, (f"a reply by {name} was not counted: it is neither the door "
                       f"{door} nor the user")
    rid = str(reply.get("message_id") or "")
    ask_id = str(row.allow_ask or "")
    if not rid.isdigit() or not ask_id.isdigit():
        return False, f"a reply by {name} was not counted: it carries no message id"
    if str(reply.get("reply_to") or "") != ask_id:
        return False, f"a reply by {name} was not counted: it answers another message"
    if int(rid) <= int(ask_id):
        return False, f"a reply by {name} was not counted: it is not after the request"
    if not isinstance(reply.get("text"), str):
        return False, f"a reply by {name} was not counted: it carries no text"
    return True, ""


def _posted(reply: Mapping[str, Any]) -> datetime | None:
    """When comms says `reply` was posted, or None where it gives no readable time."""
    try:
        return store.parse_time(str(reply.get("timestamp")))
    except (ValueError, TypeError, OverflowError):
        return None


def _in_time(reply: Mapping[str, Any], until: datetime, at: datetime) -> bool:
    """Whether `reply`, read at `at`, was posted before `until`. Read by then it was;
    read later, comms' own time says so, and one with no readable time was not."""
    if at < until:
        return True
    posted = _posted(reply)
    return posted is not None and posted < until


def _answered_at(reply: Mapping[str, Any], row: store.Declaration, at: datetime
                 ) -> str | None:
    """The `allow_at` of the answer `reply` gives, read at `at`: the reply's own time, kept
    between the request and the read where clocks differ. None with no readable time; a
    change's yes then lapses by the request's time (`make_request`), the earliest it can
    have been given."""
    posted = _posted(reply)
    if posted is None:
        return None
    return store.stamp(min(max(posted, store.parse_time(row.created_at)), at))


def _replies(api: Any, row: store.Declaration) -> tuple[list[Any], list[str]]:
    """The replies of both reads, and each author whose read gave as many as comms gives,
    so that no later reply of theirs can be read."""
    got: list[Any] = []
    full: list[str] = []
    for author in dict.fromkeys((qualified(row.allow_door or ""), OPERATOR)):
        found = list(api.replies_to(row.allow_to, row.allow_ask, author) or ())
        if len(found) >= REPLY_LIMIT:
            full.append(author)
        got += found
    return got, full


def _words_of(text: str) -> set[str]:
    """The words of `text`, case folded, whatever mark stands for an apostrophe."""
    return set(_WORD.findall(text.translate(_APOSTROPHES).casefold()))


def says_wait(text: object) -> bool:
    """Whether `text` holds, anywhere but in a phrase of `HARMLESS`, a word that says no or
    wait (`HOLD_WORDS`), or puts off ("put it off", `PUT_WORDS`)."""
    if not isinstance(text, str):
        return False
    words = _WORD.findall(_cleared(text))
    return any(word in HOLD_WORDS or word.endswith("n't") for word in words) or any(
        word in PUT_WORDS and "off" in words[at + 1:at + 4] for at, word in enumerate(words))


def says_both(text: object) -> bool:
    """Whether `text` starts with a yes and also says no or wait."""
    return _opened(text)[1] is not None and says_wait(text)


def verdict(words: object) -> str | None:
    """What `words` say: `allowed`, `refused`, or None for neither (module doc). Once the
    phrases of `HARMLESS` are out and the words of `OPENERS` passed over, a yes is what
    starts with a word of `YES_WORDS` or one of `MORE_YES`, and nothing else in it says no
    or wait (`says_both`); where the eight words alone would have read no answer, a yes
    with a word that isn't a known one (`_unsafe`) is none either. What starts with a word
    of `NO_WORDS` is a no. Every yes read from words, a door's, a chat's, a quoted one or
    one typed in the session, is read here."""
    rest, opened = _opened(words)
    if opened is not None:
        if says_wait(words) or _unsafe(str(words)):
            return None
        return ALLOWED
    return REFUSED if rest and rest[0] in NO_WORDS else None


def quoted_verdict(words: str) -> str | None:
    """What a person's quoted `words` say: as `verdict` reads them, and a no too when they
    don't start with a yes of `YES_WORDS` and hold one of `NEGATIONS`."""
    said = verdict(words)
    if (said is None and _opened(words)[1] != _PLAIN
            and NEGATIONS & _words_of(_cleared(words))):
        return REFUSED
    return said


def _unclear(words: object) -> bool:
    """Whether `words` are asked again by what they hold, not for want of a yes or a no:
    a phrase of `HARMLESS` or a word of `OPENERS` and nothing more, or a yes with a word
    that isn't a known one where the eight words alone would have read no answer
    (`_unsafe`)."""
    if not isinstance(words, str):
        return False
    rest, opened = _opened(words)
    if opened is not None:
        return _unsafe(words)
    return opened is None and not rest and _WORD.search(words) is not None


def _relayed(text: str, said: Sequence[str] | None) -> tuple[str, str] | None:
    """The answer a chat's reply `text` relays and the person's words it gives: `said`,
    those on comms' words line, else the ones in quotation marks. None when it gives no
    words, says neither yes nor no, gives words that say the opposite, or says yes and
    anywhere, quoted or not, also no or wait."""
    head, on_line = text, bool(said)
    if not said:
        found = [match for match in _QUOTED.finditer(text) if _WORD.search(match.group())]
        if not found:
            return None
        said = [next(filter(None, match.groups())).strip() for match in found]
        head = text[:found[0].start()]
    says = {quoted_verdict(words) for words in said} - {None}
    state = verdict(head)
    if state is None and on_line and len(says) == 1:
        [state] = says
    if state is None or says - {state}:
        return None
    if state == ALLOWED and (any(says_wait(part) for part in (text, *said))
                             or any(_unclear(words) for words in said)):
        return None
    return state, " / ".join(said)


@dataclass(frozen=True)
class _Read:
    """One counting reply as read: what it says (None for no answer), the words to keep,
    how they are known (None for the author's own), whether a chat wrote it, and why it is
    no answer where that is none of the usual reasons."""

    state: str | None
    words: str
    known: str | None = None
    by_chat: bool = False
    why: str | None = None


def _read_reply(reply: Mapping[str, Any], api: Any, row: store.Declaration) -> _Read:
    """What the counting `reply` says. Raises `CommsFailed` when comms can't say whether
    its author relays a person's words, or for a module's request whether the user's
    own reply carries comms' person mark. For a module's request, the user's own reply
    counts only with that mark, and every other author's only with the person's words
    quoted."""
    text, name = str(reply["text"]), str(reply["author"]["name"])
    request = row.kind == store.REQUEST_KIND
    if reply["author"].get("tier") == OPERATOR:
        if request:
            why = _unmarked(reply, api)
            if why is not None:
                return _Read(None, text, why=why)
        return _Read(verdict(text), text)
    try:
        carried = api.operator_words(str(reply["message_id"]))
        relays = {qualified(str(sender)) for sender in carried.senders}
    except Exception as exc:  # noqa: BLE001 -- not read now, never an answer
        raise CommsFailed(_line(exc)) from exc
    relay = qualified(name) in relays
    if not relay and not request:
        return _Read(verdict(text), text)
    found = _relayed(text, carried.said if relay else None)
    if found is None:
        return _Read(None, text, by_chat=True)
    connector, _ = _connector(api)
    chat = connector is not None and qualified(connector) == qualified(name)
    known = RELAYED.format(relay="the chat" if chat else name)
    return _Read(*found, known=known, by_chat=True)


def _unmarked(reply: Mapping[str, Any], api: Any) -> str | None:
    """Why the user's own `reply` carries no person mark of comms', or None when it does
    (`attributed`'s `person`, from comms' interface 11). Raises `CommsFailed` when comms
    can't be read now."""
    if not callable(getattr(api, "attributed", None)) \
            or not callable(getattr(api, "keeps_person_mark", None)):
        return OLD_MARK
    try:
        message = api.attributed(str(reply["message_id"]))
        if isinstance(message, Mapping) and message.get("person") is True:
            return None
        keeps = api.keeps_person_mark()
    except Exception as exc:  # noqa: BLE001 -- not read now, never an answer
        raise CommsFailed(_line(exc)) from exc
    return NO_MARK if keeps is True else OLD_MARK


def _reply_order(reply: Mapping[str, Any]) -> int:
    return int(str(reply.get("message_id")))


def answer_of(row: store.Declaration, *, found: Mapping[str, Any] | None = None,
              api: Any = ..., at: datetime | None = None,
              tell: Callable[[store.Declaration, Mapping[str, Any], str], bool] | None = None,
              strict: bool = False, queue_conn: Any = None) -> Answer:
    """Read the answer to request `row` and record it (module doc). `found` is the
    settings (read when None), `api` comms' (read here when left out; None for none), `at`
    the time now, `tell(row, reply, words)` tells a reply's door it is no answer and says
    whether it did (the command's own way when None). With `strict`, comms that can't be
    read raises `CommsFailed` instead of reading "not read now". With `queue_conn`,
    keep replies and reply-mark removals for the queue's delivery pass."""
    if row.allow not in (ASKED, UNTOLD) or row.request_id is not None:
        return Answer(row)
    found = current() if found is None else found
    at = at or datetime.now(timezone.utc)
    lines: list[str] = []
    decision: tuple[_Read, Mapping[str, Any]] | None = None
    if row.allow == ASKED and str(row.allow_ask or "").isdigit():
        why = ""
        if api is ...:
            api, why = comms_api()
        if api is None:
            why = why or "comms is not installed"
            if strict:
                raise CommsFailed(why)
            lines.append(f"the door was not read now: {why}")
        else:
            try:
                replies, full = _replies(api, row)
            except Exception as exc:  # noqa: BLE001 -- not read now, never an answer
                if strict:
                    raise CommsFailed(_line(exc)) from exc
                lines.append(f"the door was not read now: {_line(exc)}")
            else:
                try:
                    decision = _decide(row, replies, lines, api, tell, full=full,
                                       until=until_of(row, found), at=at,
                                       queue_conn=queue_conn)
                except CommsFailed as exc:
                    if strict:
                        raise
                    lines.append(f"the door was not read now: {exc}")
    conn = store.connect() if queue_conn is None else queue_conn
    try:
        with store.writing(conn):
            decided = False
            if decision is not None:
                read, reply = decision
                decided = store.set_allow(
                    conn, row.declaration_id, states=(ASKED, UNTOLD), allow=read.state,
                    allow_reply=str(reply["message_id"]), allow_words=read.words,
                    allow_quote_check=read.known,
                    allow_by=str(reply["author"]["name"]),
                    allow_at=_answered_at(reply, row, at))
            elif at >= until_of(row, found):
                decided = store.set_allow(conn, row.declaration_id, states=(ASKED, UNTOLD),
                                          allow=EXPIRED, allow_at=store.stamp(at))
            now = store.get_declaration(conn, row.declaration_id) or row
            if decided and queue_conn is not None:
                _keep_answer(conn, now)
    finally:
        if queue_conn is None:
            conn.close()
    if decided and queue_conn is None:
        unmark(now, api)
    if decided and now.allow in (ALLOWED, REFUSED):
        answer = "yes" if now.allow == ALLOWED else "no"
        lines.append(f"the answer is {answer}, through {now.allow_by} "
                     f"(comms:{now.allow_reply}), {words_known(now)}")
    return Answer(now, decided, tuple(lines))


def _decide(row: store.Declaration, replies: Sequence[Any], lines: list[str], api: Any,
            tell: Callable[[store.Declaration, Mapping[str, Any], str], bool] | None, *,
            full: Sequence[str], until: datetime, at: datetime, queue_conn: Any
            ) -> tuple[_Read, Mapping[str, Any]] | None:
    """The first counting reply that says yes or no, of `replies`, and what it says; the
    reasons the others did not count go to `lines`, and each counting reply before it that
    is no answer is told so once (a chat once per request)."""
    counting: dict[str, Mapping[str, Any]] = {}
    for reply in replies:
        ok, why = _counts(reply, row)
        if ok:
            counting.setdefault(str(reply["message_id"]), reply)
        elif why not in lines:
            lines.append(why)
    for reply in sorted(counting.values(), key=_reply_order):
        named = f"a reply by {reply['author']['name']} (comms:{reply['message_id']})"
        if not _in_time(reply, until, at):
            lines.append(f"{named} was not counted: it came after the request stopped "
                         "waiting")
            continue
        read = _read_reply(reply, api, row)
        if read.state is not None:
            return read, reply
        quoted = NOT_QUOTED_DOOR if row.kind == store.REQUEST_KIND else NOT_QUOTED
        why = read.why or (quoted if read.by_chat else NOT_PLAIN if says_both(read.words)
                           else NOT_READ)
        lines.append(f"{named} was {why}")
        _tell_once(row, reply, api, tell, why, by_chat=read.by_chat, queue_conn=queue_conn)
    if full:
        lines.append(f"{REPLY_LIMIT} replies by {' and by '.join(full)} came and none is an "
                     "answer, so no later reply of theirs can be read: the user answers at a "
                     f"terminal with moxi launcher answer {row.declaration_id} yes (or no), "
                     "or gives the agent a yes in its session to quote with --said")
    return None


def _tell_once(row: store.Declaration, reply: Mapping[str, Any], api: Any,
               tell: Callable[[store.Declaration, Mapping[str, Any], str], bool] | None,
               why: str, *, by_chat: bool, queue_conn: Any) -> None:
    """Tell `reply`'s door it is no answer, by `why`, and how to give one, across every reader once
    per reply, and once per request to a chat, whose model answers what it is sent. The
    words name the request's message: only a reply to it is read. The queue's read tells
    the agent that asked as well (a command's reader prints it in its lines)."""
    key = f"{row.declaration_id}:{'chat' if by_chat else reply['message_id']}"
    words = f"{why}; {QUOTE_THEM}" if by_chat else f"{why}."
    words = f"{words} Reply to message {row.allow_ask}, not to this one."
    if queue_conn is not None:
        with store.writing(queue_conn):
            if store.note_once(queue_conn, UNREAD, key):
                sender = str(reply["author"]["name"])
                _keep_tell(queue_conn, row, ("unread", str(reply["message_id"])),
                           sender, words)
                asker = asker_of(row)
                if asker is not None and qualified(asker) != qualified(sender):
                    _keep_tell(queue_conn, row, ("unread-asker", str(reply["message_id"])),
                               asker, asker_words(row, reply, why))
        return
    conn = store.connect()
    try:
        if not store.note_once(conn, UNREAD, key):
            return
        try:
            told = (tell or _session_tell(api))(row, reply, words)
        except Exception:  # noqa: BLE001 -- not told: the next reader tries
            told = False
        if not told:
            store.drop_note(conn, UNREAD, key)
    finally:
        conn.close()


def asker_words(row: store.Declaration, reply: Mapping[str, Any], why: str) -> str:
    """What the agent that asked is told of `reply`, which is no answer to its request
    `row`, by `why`."""
    return (f"request {row.declaration_id}: a reply by {reply['author']['name']} "
            f"(comms:{reply['message_id']}) was {why}; the request goes on waiting for a "
            "counted answer")


def _session_tell(api: Any) -> Callable[[store.Declaration, Mapping[str, Any], str], bool]:
    """A command's way to tell a door: a reply under the session's own name, with no
    posture of its own, so it takes the thread's and leaves it open for the answer (one
    sent `none` would close it), else through the teller."""

    def tell(row: store.Declaration, reply: Mapping[str, Any], words: str) -> bool:
        if _own_name(api) is not None:
            sent = api.send(api.Sender.session(), None, words, posture=None,
                            reply_to=str(reply["message_id"]))
            return bool(getattr(sent, "message_id", None))
        return teller_tell(api)(row, reply, words)

    return tell


def teller_tell(teller: Any
                ) -> Callable[[store.Declaration, Mapping[str, Any], str], bool]:
    """Tell a reply's door through comms' teller under the launcher's send-only name."""

    def tell(row: store.Declaration, reply: Mapping[str, Any], words: str) -> bool:
        if teller is None:
            return False
        told = teller.tell(MODULE, SENDER, (KEY_SEGMENT, row.declaration_id, "unread",
                                            str(reply["message_id"])),
                           [str(reply["author"]["name"])], words)
        return getattr(told, "state", None) not in (None, "nobody")

    return tell


# -- the queue's tick ----------------------------------------------------------------------


def declarer_words(row: store.Declaration) -> str | None:
    """What the declarer is told of its request's answer, or None while it waits."""
    rid = row.declaration_id
    if row.kind == store.CHANGE_KIND:
        steps = "; ".join(step_words(step) for step in steps_of(row))
        if row.allow == ALLOWED:
            return f"approved: make the change with moxi launcher allow --request {rid}"
        if row.allow == REFUSED:
            return f"refused: {steps}, {words_known(row)}"
        if row.allow == EXPIRED:
            return f"expired: change {rid} ({steps}) was not answered in time"
        return None
    if row.kind == store.REQUEST_KIND:
        from . import approvals

        return approvals.told_words(row)
    if row.allow == ALLOWED:
        return f"allowed: launch {row.name} with moxi launcher run --declaration {rid}"
    if row.allow == REFUSED:
        return f"refused: {row.name}, {words_known(row)}"
    if row.allow == EXPIRED:
        return (f"expired: the request to launch {row.name} ({rid}) was not answered in "
                "time; run moxi launcher declare again")
    return None


def _keep_tell(conn: Any, row: store.Declaration, tail: tuple[str, ...],
               to: str, text: str) -> None:
    key = (KEY_SEGMENT, row.declaration_id, *tail)
    queue_store.add_event(conn, None, queue_store.ALLOW_NOTICE,
                          {"key": key, "to": to, "text": text}, once_key=":".join(key))


def _keep_answer(conn: Any, row: store.Declaration) -> None:
    if row.allow_to == SENDER and str(row.allow_ask or "").isdigit():
        queue_store.add_event(conn, None, queue_store.ALLOW_NOTICE,
                              {"unmark": int(str(row.allow_ask))},
                              once_key=f"allow:{row.declaration_id}:unmark")
    words, asker = declarer_words(row), asker_of(row)
    if words is not None and asker is not None:
        _keep_tell(conn, row, (str(row.allow),), asker, words)


def tell_at_tick(conn: Any, teller: Any, *, api: Any = ...) -> list[str]:
    """Send the allow list's kept notices and remove its ended reply marks."""
    lines: list[str] = []
    for event in queue_store.untold_allow(conn):
        detail = event.detail
        if "unmark" in detail:
            _end_reply_mark(int(detail["unmark"]), api)
            queue_store.set_told(conn, event.id, {"state": "tried"})
        elif teller is not None:
            key, to = tuple(detail["key"]), str(detail["to"])
            try:
                if retry := getattr(teller, "retry_told", None):
                    retry(MODULE, prefix=key)
                told = teller.tell(MODULE, SENDER, key, [to], str(detail["text"]))
            except Exception:  # noqa: BLE001 -- leave the notice for the next tick
                lines.append(f"allow list: {to} could not be told of request {key[1]}")
                continue
            state = getattr(told, "state", None) or "sent"
            if state != "trying":
                queue_store.set_told(conn, event.id, {"state": state})
    return lines


def read_at_tick(conn: Any, *, found: Mapping[str, Any],
                 at: datetime | None = None, api: Any = ...) -> list[str]:
    """The tick's read of every asked request: a launch's only while the list is on, a
    change's and a module's request's always. Writes what the answer owes for the
    delivery pass. The first comms read failure ends the step."""
    lines: list[str] = []
    try:
        rows = store.declarations_asked(conn)
        on = None
        for row in rows:
            if row.kind not in (store.CHANGE_KIND, store.REQUEST_KIND):
                on = is_on(found) if on is None else on
                if not on:
                    continue
            if api is ... and str(row.allow_ask or "").isdigit():
                api, _ = comms_api()
            try:
                answer = answer_of(row, found=found, api=None if api is ... else api,
                                   at=at, strict=True, queue_conn=conn)
            except CommsFailed as exc:
                lines.append(f"allow list: comms was not read now ({exc}); requests are "
                             "read at the next tick")
                break
            if not answer.decided:
                continue
            lines.append(f"allow list: request {row.declaration_id} {answer.row.allow}")
    except Exception as exc:  # noqa: BLE001 -- never stops the tick
        lines.append(f"allow list: requests were not read ({_line(exc)})")
    return lines


# -- the quoted yes ------------------------------------------------------------------------


def fold(text: str) -> str:
    """`text` with case, white space and quote marks folded."""
    return " ".join(str(text).translate(_FOLD).casefold().split())


def holds(text: object, words: str) -> bool:
    """Whether `text` holds `words` as whole words, folded."""
    if not isinstance(text, str):
        return False
    want = fold(words)
    if not want:
        return False
    return re.search(r"(?<!\w)" + re.escape(want) + r"(?!\w)", fold(text)) is not None


@dataclass(frozen=True)
class Session:
    """The session a command runs in: its harness, its id, its launch row, if the
    launcher started it, and whether a person can type in it (`window`): turns' own
    `Session.window` where turns finds it, else true for a launch the launcher started in
    a terminal or a slot; None where neither says."""

    harness: str | None
    session_id: str | None
    row: Any = None
    window: bool | None = None


def session_here(env: Mapping[str, str] | None = None) -> Session:
    """The session that runs this command, by the id it has now: the session turns finds
    above this process, with its launch's row where the launcher started it
    (`MOXI_LAUNCHER_REQUEST`). Where turns finds none, the newest id that launch is known
    by, which a `/clear` changes; with no launch either, the harness the process test
    names and no id."""
    env = os.environ if env is None else env
    live = _live_session()
    rid = env.get(REQUEST_ENV)
    if rid:
        try:
            conn = store.connect(create=False)
            try:
                row = store.get(conn, rid)
                known = store.session_ids(conn, rid) if row is not None else []
            finally:
                conn.close()
        except Exception:  # noqa: BLE001 -- no row: the harness's own session
            row = None
        if row is not None:
            if live is not None and live.session_id and live.harness == row.harness:
                return Session(row.harness, live.session_id, row, live.window)
            started = getattr(row, "target", None) in ("slot", "terminal")
            return Session(row.harness, known[-1][0] if known else row.session_id, row,
                           True if started else None)
    return live if live is not None else Session(whose().harness, None)


def _live_session() -> Session | None:
    """The session turns finds above this process, or None."""
    try:
        from . import first

        turns = first.turns_api(quiet=True)
        found = turns.find(pid=os.getpid()) if turns is not None else None
    except Exception:  # noqa: BLE001 -- no session found
        found = None
    if found is None:
        return None
    try:
        window = getattr(found, "window", None)
        return Session(getattr(found, "harness", None), getattr(found, "session_id", None),
                       window=window if isinstance(window, bool) else None)
    finally:
        close = getattr(found, "close", None)
        if callable(close):
            close()


def sessions_api(interface: int = SESSIONS_INTERFACE) -> Any | None:
    """sessions' API at `interface` (`SESSIONS_INTERFACE` unless named), or None."""
    from moxi import modules

    if not modules.available("sessions"):
        return None
    found = modules.load("sessions", interface=interface)
    return found.api if found.ok else None


def check_quote(words: str, since: datetime, session: Session, *, sessions: Any = ...,
                env: Mapping[str, str] | None = None) -> tuple[str, float | None]:
    """`found` with the time of the message a person wrote in `session` at or after
    `since` that holds `words`, or `unchecked: REASON` with None. Raises `NotSaid`."""
    if session.harness not in QUOTE_HARNESSES:
        return f"unchecked: {NOT_TOLD_APART}", None
    sessions = sessions_api() if sessions is ... else sessions
    if sessions is None or getattr(sessions, "writer", None) is None:
        return f"unchecked: {NO_SESSIONS}", None
    if not session.session_id:
        return f"unchecked: {NO_SESSION_ID}", None
    floor = since.timestamp()
    timed = untimed = 0
    try:
        hits = _hits(sessions, session, env)
        if not hits:
            return f"unchecked: {UNREAD_RECORDS}", None
        for hit in hits:
            back = sessions.records_back(hit.source, kinds=("message",))
            try:
                for record in back:
                    if getattr(record, "agent_id", None) is not None:
                        continue
                    when = getattr(record, "time", None)
                    if not isinstance(when, (int, float)) or isinstance(when, bool):
                        untimed += 1
                        continue
                    timed += 1
                    if when < floor:
                        break
                    if (sessions.writer(record) == "person"
                            and holds(getattr(record, "text", None), words)):
                        return "found", float(when)
            finally:
                close = getattr(back, "close", None)
                if callable(close):
                    close()
    except Exception:  # noqa: BLE001 -- records that can't be read
        return f"unchecked: {UNREAD_RECORDS}", None
    if untimed and not timed:
        return f"unchecked: {NO_TIMES}", None
    raise NotSaid()


def _hits(sessions: Any, session: Session, env: Mapping[str, str] | None) -> list[Any]:
    """The main records of `session` that sessions finds, not compressed, no subagent's."""
    root = None
    if session.row is not None:
        from . import joiner

        root = joiner.transcripts_root(sessions, session.row,
                                       os.environ if env is None else env,
                                       session_id=session.session_id)
    return [hit for hit in sessions.find(session.harness, session.session_id,
                                         root=root).hits
            if not hit.compressed and getattr(hit.source, "agent_id", None) is None]


def _sent_of(record: Any) -> float | None:
    sent = getattr(record, "sent", None)
    if isinstance(sent, (int, float)) and not isinstance(sent, bool):
        return float(sent)
    return None


def typed_reader(session: Session, *, sessions: Any = ...,
                 env: Mapping[str, str] | None = None) -> tuple[Any, list[Any]]:
    """sessions' API at `SENT_INTERFACE` and the records of `session` it finds, for a
    module's request. Raises `NotCounted` with the first reason that stops a typed yes
    being read here: a harness that doesn't say who wrote a message, sessions missing or
    too old, no id or no record."""
    if session.harness not in QUOTE_HARNESSES:
        raise NotCounted(NO_WRITER)
    sessions = sessions_api(SENT_INTERFACE) if sessions is ... else sessions
    if sessions is None or getattr(sessions, "writer", None) is None:
        raise NotCounted(OLD_SESSIONS)
    if not session.session_id:
        raise NotCounted(NO_RECORD)
    try:
        hits = _hits(sessions, session, env)
    except Exception:  # noqa: BLE001 -- a record that can't be read
        hits = []
    if not hits:
        raise NotCounted(NO_RECORD)
    return sessions, hits


def check_typed(words: str, since: datetime, session: Session, *, sessions: Any = ...,
                env: Mapping[str, str] | None = None) -> float:
    """The time a person sent the message in `session` that answers a module's request
    with `words`, or `NotCounted` with the reason (module doc of `approvals`).

    The record is read back by its lines' times. A person's message never ends the
    reading: Claude Code writes a prompt that waited where it joined the turn, so one
    typed before the request may stand after the yes. Only a line that is no person's,
    older than the request, ends it. Among the person's messages the newest that holds
    the words, sent at or after the request, is the one judged, whole; a holder sent
    before it, or with no time, is passed over, and its reason kept. A session nobody
    can type in (`Session.window` not true) is refused first."""
    sessions, hits = typed_reader(session, sessions=sessions, env=env)
    if session.window is not True:
        raise NotCounted(NO_WINDOW)
    floor = since.timestamp()
    passed: str | None = None
    try:
        for hit in hits:
            back = sessions.records_back(hit.source, kinds=("message",))
            try:
                for record in back:
                    if getattr(record, "agent_id", None) is not None:
                        continue
                    if sessions.writer(record) != "person":
                        when = getattr(record, "time", None)
                        if (isinstance(when, (int, float)) and not isinstance(when, bool)
                                and when < floor):
                            break
                        continue
                    text = getattr(record, "text", None)
                    if not holds(text, words):
                        continue
                    sent = _sent_of(record)
                    if sent is None:
                        passed = passed or NOT_TIMED
                        continue
                    if sent < floor:
                        passed = passed or SENT_BEFORE
                        continue
                    if verdict(text) != ALLOWED:
                        raise NotCounted(NOT_PLAIN_YES, str(text)[:SHOWN_CHARS])
                    return sent
            finally:
                close = getattr(back, "close", None)
                if callable(close):
                    close()
    except NotCounted:
        raise
    except Exception:  # noqa: BLE001 -- a record that can't be read
        raise NotCounted(NO_RECORD) from None
    raise NotCounted(passed or NOT_HELD)


@dataclass(frozen=True)
class TypedYes:
    """Whether a yes typed in this session, from here, can be found for a module's
    request (`found`), whether a person can type in it (`window`), and why not."""

    found: bool
    window: bool
    why: str = ""


def typed_yes(*, env: Mapping[str, str] | None = None, sessions: Any = ...) -> TypedYes:
    """Whether a yes typed in the session that runs this, from here, can be found (module
    doc of `approvals`). It writes nothing; a read that raises is a no."""
    try:
        session = session_here(env)
        window = session.window is True
        try:
            typed_reader(session, sessions=sessions, env=env)
        except NotCounted as exc:
            return TypedYes(found=False, window=window, why=exc.said)
        return TypedYes(found=True, window=window, why="" if window else NO_WINDOW)
    except Exception as exc:  # noqa: BLE001 -- a read that raises is a no
        return TypedYes(found=False, window=False,
                        why=f"the session can't be read here ({_line(exc)})")


def quote(row: store.Declaration, words: str, *, found: Mapping[str, Any] | None = None,
          api: Any = ..., sessions: Any = ..., env: Mapping[str, str] | None = None,
          at: datetime | None = None) -> tuple[store.Declaration, list[str]]:
    """Record the yes the user gave this agent in its session, quoted as `words`, for
    request `row`, and return the row with what to print. The door is read first: a no
    there wins. A row no longer `asked` or `untold` is returned as it is, for the
    command's own check of its state. Raises the `--said` refusals, recording nothing.
    For a module's request the words must find a message the person sent here after the
    request that says a plain yes (`check_typed`); else `NotCounted`."""
    who = whose()
    if who.queued:
        raise NotASession()
    if not who.agent:
        raise SaidByUser(row.declaration_id)
    if not fold(words):
        raise SaidEmpty()
    says = quoted_verdict(words)
    if says == REFUSED:
        raise SaidNo(words)
    if says is None:
        raise SaidNotYes(words)
    found = current() if found is None else found
    at = at or datetime.now(timezone.utc)
    answer = answer_of(row, found=found, api=api, at=at)
    lines = list(answer.lines)
    row = answer.row
    if row.allow not in (ASKED, UNTOLD) or row.request_id is not None:
        return row, lines
    from . import first

    env = os.environ if env is None else env
    by = first.actor(env)
    session = session_here(env)
    since = shown_since(row, session.session_id, first.comms_name(env))
    if since is None:
        raise NotCounted(NO_AGENT, own_command(row))
    if row.kind == store.REQUEST_KIND:
        check, when = "found", check_typed(words, since, session, sessions=sessions,
                                           env=env)
    else:
        check, when = check_quote(words, since, session, sessions=sessions, env=env)
    moment = (datetime.fromtimestamp(when, timezone.utc) if when is not None else at)
    pointer = f"{session.session_id or 'no-session'}@{_stamp_of(moment)}"
    conn = store.connect()
    try:
        store.set_allow(conn, row.declaration_id, states=(ASKED, UNTOLD), allow=ALLOWED,
                        allow_words=words, allow_quoted_by=by, allow_quote_check=check,
                        allow_reply=pointer, allow_at=store.stamp(at))
        row = store.get_declaration(conn, row.declaration_id) or row
    finally:
        conn.close()
    if row.allow_quoted_by == by and row.allow_quote_check == check:
        if check == "found":
            lines.append(f"recorded as quoted by {by}; found: a person wrote these words "
                         "in this session after the request")
        else:
            lines.append(f"recorded as quoted by {by}, {check}; nothing is claimed about "
                         "who wrote these words")
    return row, lines


# -- run --------------------------------------------------------------------------------


def before_run(declaration: str | None, *, said: str | None = None, api: Any = ...,
               env: Mapping[str, str] | None = None) -> list[str]:
    """What `moxi launcher run` does first with the list on, from an agent's process:
    refuse a run with no declaration (`declare.Undeclared`), read the answer to the
    declaration's request where it waits, and record a quoted yes (`--said`). Returns what
    the reader says. With the list off it reads nothing more and returns nothing; from
    the user's process it refuses only `--said`. The launch's own check of the state is
    `api`'s."""
    found = current()
    if not is_on(found):
        return []
    if not whose().agent:
        if said is not None:
            raise SaidByUser(declaration or "ID")
        return []
    if declaration is None:
        from . import declare

        raise declare.Undeclared()
    from moxi import store as core_store

    try:
        conn = store.connect(create=False)
    except core_store.StoreError as exc:
        if isinstance(exc, core_store.StoreTooNew):
            raise
        return []
    try:
        row = store.get_declaration(conn, declaration)
    finally:
        conn.close()
    if (row is None or row.kind not in store.DECLARE_KINDS or row.request_id is not None
            or row.allow not in (ASKED, UNTOLD)):
        return []
    if said is not None:
        return quote(row, said, found=found, api=api, env=env)[1]
    return list(answer_of(row, found=found, api=api).lines)


def held_state(row: store.Declaration) -> str | None:
    """The state that holds a launch of `row` (`asked`, `untold`, `refused`, `expired`),
    or None when the launch goes as before: no request, a listed name, a yes. With the
    list off, and in the user's process, nothing holds it. An `asked` row with neither a
    posted request nor a sent notice on record reads `untold`."""
    if row.allow in (None, LISTED, ALLOWED):
        return None
    if not is_on() or not whose().agent:
        return None
    if row.allow == ASKED and not (str(row.allow_ask or "").isdigit() or row.allow_told):
        return UNTOLD
    return row.allow


# -- the user's answer at a terminal --------------------------------------------------------


def person() -> bool:
    """The core's person test (`moxi.terminal.person`); a test that raises is no."""
    try:
        from moxi import terminal

        return terminal.person() is True
    except Exception:  # noqa: BLE001 -- a test that can't be made is no person
        return False


@dataclass(frozen=True)
class Said:
    """A verb's result: its lines, its data and its exit code."""

    lines: tuple[str, ...]
    data: Mapping[str, Any] = field(default_factory=dict)
    exit_code: int = exits.OK


def answer_at_terminal(request: str, word: str, *, words: str | None = None,
                       found: Mapping[str, Any] | None = None, api: Any = ...) -> Said:
    """`moxi launcher answer ID yes|no`: record the user's own answer to request
    `request`, a launch's, a change's or a module's, asked or untold, whatever its door.
    The door is read first: an answer there decides. A module's request takes it only
    where the core's person test holds (`person`); a launch's and a change's wherever
    the process is no agent's (`whose`)."""
    from moxi import store as core_store

    try:
        conn = store.connect(create=False)
    except core_store.StoreError as exc:
        if isinstance(exc, core_store.StoreTooNew) or not whose().agent:
            raise
        raise NotAtTerminal() from None
    try:
        row = store.get_declaration(conn, request)
    finally:
        conn.close()
    if row is not None and row.kind == store.REQUEST_KIND:
        if not person():
            raise NotAtTerminal(request=True)
    elif whose().agent:
        raise NotAtTerminal()
    if word not in ("yes", "no"):
        raise catalog.BadValue("answer", f"{word!r} is no answer", "answer yes or no")
    if row is None or row.allow in (None, LISTED):
        raise RequestUnknown(request)
    found = current() if found is None else found
    answer = answer_of(row, found=found, api=api)
    row = answer.row
    if row.allow not in (ASKED, UNTOLD) or row.request_id is not None:
        raise AlreadyAnswered(row)
    from . import first

    state = ALLOWED if word == "yes" else REFUSED
    conn = store.connect()
    try:
        wrote = store.set_allow(
            conn, row.declaration_id, states=(ASKED, UNTOLD), allow=state,
            allow_words=words or word, allow_by=first.actor(),
            allow_reply=f"{TERMINAL_POINTER}{_host()}@{_stamp_now()}",
            allow_at=store.now())
        now = store.get_declaration(conn, row.declaration_id) or row
    finally:
        conn.close()
    if not wrote:
        raise AlreadyAnswered(now)
    lines = [*answer.lines, f"request {now.declaration_id}: {state_words(now)}"]
    if state == ALLOWED and now.kind == store.CHANGE_KIND:
        lines.append(f"make it with moxi launcher allow --request {now.declaration_id}")
    if state == ALLOWED and now.kind == store.REQUEST_KIND:
        from . import approvals

        lines.append(f"the asker runs: {approvals.command_of(now)}")
    return Said(tuple(lines), {"outcome": "answered", "request": now.declaration_id,
                               "allow": now.allow, "words": now.allow_words,
                               "pointer": now.allow_reply})


# -- what a row says -----------------------------------------------------------------------


def steps_of(row: store.Declaration) -> list[list[str]]:
    """A change row's steps."""
    try:
        steps = json.loads(row.allow_change or "[]")
    except ValueError:
        return []
    return [list(map(str, step)) for step in steps if isinstance(step, list) and step]


def step_words(step: Sequence[str]) -> str:
    """One step in words."""
    op = step[0]
    if op == "add":
        return f"add {step[1]}"
    if op == "remove":
        return f"remove {step[1]}"
    if op == "on":
        return "turn the list on"
    if op == "off":
        return "turn it off"
    return f"send requests to {step[1]}"


def where_words(row: store.Declaration) -> str:
    """Where a request went and where its answer comes from."""
    if row.allow == UNTOLD:
        return f"no request reached the user ({row.allow_why})"
    if str(row.allow_ask or "").startswith(TERMINAL_POINTER):
        return (f"the user was told through comms:{row.allow_told} and answers at a "
                f"terminal with moxi launcher answer {row.declaration_id} yes (or no)")
    return (f"request comms:{row.allow_ask} went to {row.allow_door}, and a reply there "
            f"goes to {row.allow_to}")


def words_known(row: store.Declaration) -> str:
    """The words of `row`'s answer, after how they are known: a chat's are `relayed`."""
    if row.allow_quote_check and not row.allow_quoted_by:
        return f"{row.allow_quote_check}: {row.allow_words}"
    return f"in their words: {row.allow_words}"


def refuser(row: store.Declaration) -> str:
    """Who refused `row`, as far as it is known."""
    relayed = row.allow_quote_check and not row.allow_quoted_by
    return f"{row.allow_by} says the user" if relayed else "the user"


def state_words(row: store.Declaration) -> str:
    """A request's state in words, with the answer, who gave it and how."""
    if row.allow == ALLOWED and row.allow_quoted_by:
        return (f"allowed: a yes quoted by {row.allow_quoted_by} "
                f"({row.allow_quote_check}), in their words: {row.allow_words}")
    if row.allow in (ALLOWED, REFUSED):
        answer = "allowed" if row.allow == ALLOWED else "refused"
        return f"{answer} by {row.allow_by} ({row.allow_reply}), {words_known(row)}"
    if row.allow == EXPIRED and str(row.allow_why or "").startswith(ENDED_WHY):
        return f"ended by {row.allow_module}: {row.allow_why[len(ENDED_WHY):]}"
    if row.allow == EXPIRED:
        return "expired: not answered in time"
    if row.allow == UNTOLD:
        return f"untold: {row.allow_why}"
    if row.allow == ASKED:
        return f"asked: {where_words(row)}"
    return str(row.allow)


def row_words(row: store.Declaration) -> str:
    """What `log --table declarations` adds for a row the allow list made: the state and
    the answer, or, for a change, the change and its state, or, for a module's request,
    the module, its words (the first line and their length, where they hold more) and the
    state."""
    if row.kind == store.REQUEST_KIND:
        words = str(row.allow_question or "")
        lines = words.splitlines()
        first = lines[0].rstrip()[:SUBJECT_CAP] if lines else ""
        shown = first if first == words else f"{first} ({len(words)} characters)"
        return f"request of {row.allow_module}: {shown}  {state_words(row)}"
    if row.kind == store.CHANGE_KIND:
        steps = "; ".join(step_words(step) for step in steps_of(row))
        return f"change: {steps}  {state_words(row)}"
    return f"allow {state_words(row)}"


# -- changing the list ---------------------------------------------------------------------

#: The values a change being made lets through, by key, while `make_request` writes them.
_MAKING: dict[str, Any] | None = None


def _norm(key: str, value: Any) -> Any:
    if key == AGENTS and (value is None or isinstance(value, (list, tuple))):
        return tuple(str(item) for item in value or ())
    return value


def file_values() -> dict[str, Any]:
    """The three keys as the launcher's config file holds them now, whatever else in it is
    invalid; a missing key, and a file that is missing or no TOML, hold the shipped
    values."""
    import tomllib

    from moxi.config import check_text
    from moxi.paths import Layout

    from . import settings

    try:
        text = Layout(settings.MODULE).config_file().read_text(encoding="utf-8")
        data = tomllib.loads(text)
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return {key: _norm(key, value) for key, value in SHIPPED.items()}
    try:
        found: Mapping[str, Any] = check_text(settings.MODULE, settings.schema(), text)
    except ConfigError:
        table = data.get("allow")
        table = table if isinstance(table, dict) else {}
        found = {key: table.get(key.partition(".")[2], SHIPPED[key]) for key in LIST_KEYS}
    return {key: _norm(key, found[key]) for key in LIST_KEYS}


def check_change(new: Mapping[str, Any], where: object) -> None:
    """Refuse, in an agent's process, a config text `new` whose allow-list keys differ
    from the file's, unless the change `make_request` makes now gives exactly them. The
    process is read only when one differs."""
    old = file_values()
    differ = [key for key in LIST_KEYS if _norm(key, new[key]) != old[key]]
    if not differ:
        return
    making = _MAKING
    if making is not None and all(key in making and _norm(key, new[key]) == making[key]
                                  for key in differ):
        return
    if whose().agent:
        raise ListChangeRefused(where, differ[0])


def steps_asked(*, on: bool = False, off: bool = False, add: Sequence[str] = (),
                remove: Sequence[str] = (), door: str | None = None) -> list[list[str]]:
    """A change's steps as the flags name them."""
    steps = [["add", str(name)] for name in add] + [["remove", str(name)] for name in remove]
    if on:
        steps.append(["on"])
    if off:
        steps.append(["off"])
    if door is not None:
        steps.append(["door", str(door)])
    return steps


def applied(values: Mapping[str, Any], steps: Sequence[Sequence[str]]) -> dict[str, Any]:
    """The values of the three keys after `steps`, from `values`."""
    out = {key: _norm(key, values[key]) for key in LIST_KEYS}
    agents = list(out[AGENTS])
    for step in steps:
        op = step[0]
        if op == "add" and not is_listed(step[1], agents):
            agents.append(step[1])
        elif op == "remove":
            agents = [name for name in agents if qualified(name) != qualified(step[1])]
        elif op == "on":
            out[ENABLED] = True
        elif op == "off":
            out[ENABLED] = False
        elif op == "door":
            out[DOOR] = step[1]
    out[AGENTS] = tuple(agents)
    return out


def pending(values: Mapping[str, Any], steps: Sequence[Sequence[str]]) -> list[list[str]]:
    """The steps of `steps` that change something from `values`."""
    left = []
    now = {key: _norm(key, values[key]) for key in LIST_KEYS}
    for step in steps:
        after = applied(now, [step])
        if after != now:
            left.append(list(step))
            now = after
    return left


def _write(new: Mapping[str, Any], *, by: str, base: str | None) -> None:
    from moxi import config

    from . import settings

    changes = [(key, list(value) if key == AGENTS else value) for key, value in new.items()]
    config.set_many(settings.MODULE, changes, by=by, base=base)


def _file_now() -> tuple[dict[str, Any], str]:
    """The three keys of the config file as it is, and its stamp."""
    from moxi import config
    from moxi.config import check_text

    from . import settings

    text, stamp = config.draft_text(settings.MODULE, [])
    found = check_text(settings.MODULE, settings.schema(), text)
    return {key: _norm(key, found[key]) for key in LIST_KEYS}, stamp


def change(steps: Sequence[Sequence[str]], *, found: Mapping[str, Any] | None = None,
           api: Any = ..., env: Mapping[str, str] | None = None) -> Said:
    """`moxi launcher allow` with a change: made at once in the user's own process; in an
    agent's, recorded as a request of kind `change` and sent through the doors set now,
    changing nothing (exit 75), or refused `no-door` with the row kept `untold`. A change
    that is already so asks nothing."""
    from . import first

    values, stamp = _file_now()
    left = pending(values, steps)
    if not left:
        return Said(("the allow list is already so: nothing to change",),
                    {"outcome": "already-so"})
    if not whose().agent:
        new = applied(values, left)
        changed = {key: value for key, value in new.items() if value != values[key]}
        _write(changed, by=first.actor(env), base=stamp)
        return Said(tuple(f"changed: {step_words(step)}" for step in left),
                    {"outcome": "changed", "steps": left})
    found = current() if found is None else found
    conn = store.connect()
    try:
        row = store.add_declaration(
            conn, name=CHANGE_NAME, by=first.actor(env), owner="none",
            kind=store.CHANGE_KIND, seat=False, new=False,
            actor_request_id=(os.environ if env is None else env).get(REQUEST_ENV) or None,
            allow={"allow": ASKED, "allow_change": json.dumps(left)})
    finally:
        conn.close()
    asked = ask(row, found=found, api=api)
    rid = row.declaration_id
    lines = [f"request {rid}: {'; '.join(step_words(step) for step in left)}",
             "nothing has changed yet",
             f"held: {where_words(asked.row)}"]
    if asked.ring:
        lines.append(asked.ring)
    lines += [f"once the answer is yes: moxi launcher allow --request {rid}",
              f"a yes the user gave you in this session: moxi launcher allow --request {rid} "
              '--said "THEIR WORDS"']
    return Said(tuple(lines), {"outcome": "asked", "request": rid, "steps": left,
                               **asked.data()}, exits.TEMPFAIL)


def make_request(request: str, *, said: str | None = None,
                 found: Mapping[str, Any] | None = None, api: Any = ...,
                 env: Mapping[str, str] | None = None,
                 at: datetime | None = None) -> Said:
    """`moxi launcher allow --request ID`: read the answer, then make the change the row
    holds, once: the row marked used, the new values worked out from the file as it is
    now and written in one `moxi.config.set_many` against its stamp. A write refused, or a
    file that moved, frees the row."""
    global _MAKING
    from . import first

    conn = store.connect(create=False)
    try:
        row = store.get_declaration(conn, request)
    finally:
        conn.close()
    if row is None or row.kind != store.CHANGE_KIND:
        raise ChangeUnknown(request)
    if row.request_id is not None:
        raise ChangeUsed(row)
    found = current() if found is None else found
    at = at or datetime.now(timezone.utc)
    lines: list[str] = []
    if said is not None:
        row, lines = quote(row, said, found=found, api=api, env=env, at=at)
    else:
        answer = answer_of(row, found=found, api=api, at=at)
        row, lines = answer.row, list(answer.lines)
    if row.request_id is not None:
        raise ChangeUsed(row)
    if row.allow in (ASKED, UNTOLD):
        raise ChangeHeld(row, lines)
    if row.allow == REFUSED:
        raise ChangeRefused(row)
    if row.allow != ALLOWED:
        raise ChangeExpired(row)
    given = store.parse_time(row.allow_at) if row.allow_at else store.parse_time(row.created_at)
    if at - given > timedelta(hours=wait_hours(found)):
        raise ChangeExpired(row, stale_yes=True)
    conn = store.connect()
    try:
        if not store.use_declaration(conn, row.declaration_id, row.declaration_id):
            raise ChangeUsed(store.get_declaration(conn, row.declaration_id) or row)
    finally:
        conn.close()
    steps = steps_of(row)
    try:
        values, stamp = _file_now()
        new = applied(values, steps)
        changed = {key: value for key, value in new.items() if value != values[key]}
        _MAKING = changed
        try:
            if changed:
                _write(changed, by=first.actor(env), base=stamp)
        finally:
            _MAKING = None
    except BaseException:
        conn = store.connect()
        try:
            store.release_declaration(conn, row.declaration_id, row.declaration_id)
        finally:
            conn.close()
        raise
    lines += [f"changed: {step_words(step)}" for step in steps if pending(values, [step])]
    if not changed:
        lines.append("the allow list was already so: nothing changed")
    return Said(tuple(lines), {"outcome": "changed", "request": row.declaration_id,
                               "steps": steps})


__all__ = [
    # keep-sorted start
    "AGENTS",
    "ALLOWED",
    "ASKED",
    "AlreadyAnswered",
    "Answer",
    "Asked",
    "CHANGE_NAME",
    "CLEAR_YES",
    "COMMS_INTERFACE",
    "CONNECTOR",
    "ChangeExpired",
    "ChangeHeld",
    "ChangeRefused",
    "ChangeUnknown",
    "ChangeUsed",
    "CommsFailed",
    "DOOR",
    "ENABLED",
    "ENDED_WHY",
    "EXPIRED",
    "HARMLESS",
    "HOLD_WORDS",
    "LISTED",
    "LIST_KEYS",
    "ListChangeRefused",
    "MORE_YES",
    "NEGATIONS",
    "NO_WORDS",
    "NoDoor",
    "NotASession",
    "NotAtTerminal",
    "NotCounted",
    "NotSaid",
    "OPENERS",
    "PARTS_CAP",
    "PART_CAP",
    "PUT_WORDS",
    "QUOTE_HARNESSES",
    "REFUSED",
    "RequestOver",
    "RequestUnknown",
    "SAFE_WORDS",
    "SENT_INTERFACE",
    "SESSIONS_INTERFACE",
    "Said",
    "SaidByUser",
    "SaidEmpty",
    "SaidNo",
    "SaidNotYes",
    "Session",
    "TERMINAL",
    "TypedYes",
    "UNTOLD",
    "WAIT",
    "Who",
    "YES_WORDS",
    "answer_at_terminal",
    "answer_of",
    "applied",
    "ask",
    "asker_words",
    "before_run",
    "change",
    "check_change",
    "check_quote",
    "check_typed",
    "comms_api",
    "current",
    "declarer_words",
    "file_values",
    "first_word",
    "fold",
    "held_state",
    "holds",
    "in_parts",
    "is_listed",
    "is_on",
    "make_request",
    "pending",
    "person",
    "qualified",
    "quote",
    "quoted_verdict",
    "read_at_tick",
    "read_process",
    "refuser",
    "request_words",
    "row_words",
    "session_here",
    "sessions_api",
    "state_at_declare",
    "state_words",
    "steps_asked",
    "steps_of",
    "teller_tell",
    "typed_reader",
    "typed_yes",
    "until_of",
    "verdict",
    "wait_hours",
    "whose",
    "words_known",
    # keep-sorted end
]
