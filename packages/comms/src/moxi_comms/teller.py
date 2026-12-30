"""comms' teller: a module's message sent under the send-only name reserved for that
module, once per key the caller gives, each try recorded, tried again while comms can't
be reached or the sender raises (`api.tell`, `api.retry_told`, `api.told_records`).

**Keys.** A key is a tuple of one or more segments (a bare string is a key of one
segment). Each segment is a non-empty string with no control characters, and the
segments together hold at most `KEY_MAX_CHARS` characters. A selection (`prefix`) names
whole leading segments, so `("moxi",)` selects `("moxi", "red", "a1b2")` and never
`("moxi-notes", "red", "a1b2")`. No separator is parsed anywhere; `key_words` joins the
segments with ` / ` for reading only.

**The record.** One file per module, `told_dir()/<module>.jsonl`, written under its lock,
`<module>.lock` (`moxi.files.lock`, after an in-process gate per file, so a process's
threads queue for it). Every line is a JSON object `{"v": 1, "kind", "key": [segments],
"at": <UTC>}` plus the fields of its kind:

| kind | fields |
|---|---|
| `key` | `name`, `text`, `named`, `to_queue_owner`, `to_live_agents`, `to_directors`, `split`, `expires`, `interrupt`, `bound_s`, `keep_days`, `retry_reserved`, `fields`, `why_nobody`; `heads_up` (the alert's subject) when the caller gave one; `heads_up_of` (the recipient it is about) on a heads-up's own key; `held` (true) on a key told `held` |
| `resolved` | `sends`: a list of name lists, one per send; `owner_sends`: their owner-copy indexes |
| `try` | `send` (its index; null for the recipients' own read), `n`, `pid`, `fields` when a recheck changed them, `text` when a recheck gave new text (`Fresh`) |
| `outcome` | `send`, `n`, `outcome`, `code`, `why`, `message_id`, `deliveries`; `replies_until` when the message that posted takes replies |
| `ended` | `send`, `state` (`unsent`), `why` |

A key's lines from its newest `key` line on fold into one `Told`. A torn last line and a
line that is not a JSON object are skipped (the next write first ends a torn line, so it
never joins the line after it), and a line of an unknown `v` or `kind` is
left out of the fold. A key is kept for its `keep_days` after its last line; after that it
reads as never told. A line other than `key` whose `at` is at or past the keep end of its
key's lines before it is left out too, so a key past its keep never comes back.

**Reads.** Each process keeps one index per record file (`_Index`): the `moxi.files.Mark`
of its last read and, per key, a summary made of numbers (the offset of each line, its
keep and bound ends, whether it is settled), never a line's text. Every read refreshes it
through `files.open_onward`: when the file is the one the mark was kept for, only the
lines after it are parsed, else the whole file. A call then parses the lines of the keys
it answers about, by offset, from the handle its refresh checked. With a `.1` beside the
record, every call reads both files whole.

**The rewrite.** Before a hold's first write, the record is rewritten when its dead bytes
(lines no kept key's newest generation holds) are above zero and at least a quarter of
its kept bytes: the kept lines stay, raw and in order. A rewrite that raises leaves the
file to the next write.

**The heads-up.** A key told with `heads_up` (a one-line subject) owes one heads-up per
named recipient (a name in `to`) whose delivery, in a send that posted, reads
`held-cold`, `unbound` or `waiting` (`HEADS_UP_DELIVERIES`): the recipient hasn't read
the alert. It goes to the heads-up name, comms' `[policy] heads_up_to`, else the queue
owner, under the key's own segments plus `("heads-up", <recipient>)` (`HEADS_UP`), as a
key of its own, so it is sent once and tried again as any key is. It names the
recipient, the module, the subject, when the alert was sent and why comms holds it,
never the alert's text (`heads_up_text`). None is sent while no heads-up name is set, to
the recipient itself, or to a name one of the alert's sends went to. `tell` sends what
its key owes after its tries; `retry_told` sends what each key it selects owes, while
that key is within its bound, so a heads-up a pass died before is sent by the next.

**Held mail.** A key told `held` sends `[held]` mail (`send_as`'s `held`): it waits for its
recipient's next turn and never steers. Before each of its tries the teller asks where
this process stands (`reserved.session_place`): inside a live session, or where that
can't be told, it tries nothing and leaves the send owed for a later `retry_told`. Its
`recheck` runs before every one of its tries, the first included, not once a pass.

**Fresh text.** A `recheck` may answer `Fresh(text)`: the send is still owed, and goes
with `text`, which the try's line keeps; the key's later tries and its `Told` read the
newest text. A `Fresh` whose text is blank ends the send `unsent`.

**The write rule.** Every line written for a key that already has lines, except the
outcome of the writer's own try, is written under the lock and only if the key's newest
line is still the line the writer read (`_Held.write`); otherwise the writer writes
nothing, reads again and decides again. A key's first line, its `key` line, is written
only after a read under the same lock finds no lines for it.
"""

from __future__ import annotations

import heapq
import json
import math
import os
import re
import threading
import time
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from moxi import files

from . import paths
from .scoping import NAME_RE, identity_of
from .secrets import KEYRING_CODES, keyring_pass

#: How long a send comms couldn't take is tried again, seconds.
TELL_BOUND_S = 3600.0
#: How long a key is remembered after its last line, in days.
TELL_KEEP_DAYS = 30
#: How long a try with no outcome reads `sending` before it reads `unknown`, seconds.
SENDING_S = 120.0
#: How long a call waits for another process's hold of a module's record, seconds.
LOCK_WAIT_S = 10.0
#: The most characters a key's segments hold together.
KEY_MAX_CHARS = 512
#: comms' outcomes after which nothing was posted and a later try may go.
RETRIED = ("offline", "cache-unread")
#: The refusal tried again only when the caller asks (`retry_reserved`).
NAME_RESERVED = "name-reserved"
#: What a told key came to: `trying` (something will still be tried, or is being sent),
#: `sent` (every send posted), `incomplete` (at least one send ended without a post),
#: `nobody` (no recipient resolved), `would-send` (a dry run).
TOLD_STATES = ("trying", "sent", "incomplete", "nobody", "would-send")
#: What one send came to: `sent`; `trying` (tried again, or not yet tried); `sending` (a
#: try with no outcome yet, younger than `SENDING_S`); `unknown` (it may have posted);
#: `unsent` (past its bound, or no longer owed); `refused`; `error`; `would-send`.
SEND_STATES = ("sent", "trying", "sending", "unknown", "unsent", "refused", "error",
               "would-send")

#: The deliveries a recipient hasn't read an alert under, which owe a heads-up: its
#: session's cache is cold, no session holds its name, or its session has no endpoint
#: yet.
HEADS_UP_DELIVERIES = ("held-cold", "unbound", "waiting")
#: The segment a heads-up's key adds to its alert's key, before the recipient's name.
HEADS_UP = "heads-up"
#: The most characters a heads-up's subject holds.
SUBJECT_MAX_CHARS = 200

#: The version of the record's lines this comms writes and reads.
LINE_VERSION = 1
_KINDS = ("key", "resolved", "try", "outcome", "ended")
_DAY_S = 86400.0
_REFUSED_OUTCOMES = ("refused", "blocked")

# The control characters (Unicode's `Cc`, a set the standard never changes), which no key
# segment or heads-up subject holds.
_CONTROL = re.compile("[\x00-\x1f\x7f-\x9f]")

# The clock and the wait every call reads, here so a test can move them.
_clock = time.time
_sleep = time.sleep


@dataclass(frozen=True)
class Fresh:
    """A `recheck`'s answer that the send is still owed, with the text it goes with now."""

    text: str


# --------------------------------------------------------------------------- keys

def as_key(key) -> tuple[str, ...]:
    """`key` as the tuple of segments the record keeps; raises `ValueError` for anything
    the key rule refuses. A bare string is a key of one segment."""
    return _segments(key, what="key")


def as_prefix(prefix) -> tuple[str, ...]:
    """`prefix` as whole leading segments; the key rule's form, as for `as_key`."""
    return _segments(prefix, what="prefix")


def _segments(value, *, what: str) -> tuple[str, ...]:
    if isinstance(value, str):
        value = (value,)
    if not isinstance(value, tuple) or not value:
        raise ValueError(f"a {what} is a tuple of one or more strings (or one string), "
                         f"not {value!r}")
    for segment in value:
        if not isinstance(segment, str) or not segment:
            raise ValueError(f"each segment of a {what} is a non-empty string, not "
                             f"{segment!r}")
        if _CONTROL.search(segment):
            raise ValueError(f"a {what} segment holds no control characters: {segment!r}")
    if sum(len(segment) for segment in value) > KEY_MAX_CHARS:
        raise ValueError(f"a {what}'s segments hold at most {KEY_MAX_CHARS} characters "
                         "together")
    return value


def selects(prefix: tuple[str, ...], key: tuple[str, ...]) -> bool:
    """Whether `prefix` selects `key`: its segments equal `key`'s leading segments."""
    return len(key) >= len(prefix) and key[:len(prefix)] == prefix


def key_words(key: tuple[str, ...]) -> str:
    """A key for reading: its segments joined by ` / `."""
    return " / ".join(key)


def check_module(module) -> str:
    """`module` when it is a comms name (it names the record file), else `ValueError`."""
    if not isinstance(module, str) or not NAME_RE.match(module) or module.startswith("."):
        raise ValueError(f"module must be a comms name, not {module!r}")
    return module


# --------------------------------------------------------------------------- records

@dataclass(frozen=True)
class Try:
    """One try of a send (or of the recipients' read): its number from 1, when it was
    written (UTC), comms' outcome word (`error` when the send raised; None while no
    outcome is recorded), the refusal's code and words, and the message id it posted."""

    n: int
    at: datetime
    outcome: str | None = None
    code: str | None = None
    why: str = ""
    message_id: str | None = None


@dataclass(frozen=True)
class Send:
    """One send of a told key: its names, its state (one of `SEND_STATES`), its tries,
    the message id and deliveries (name to comms' delivery word) of the try that posted,
    the last try's refusal code (kept when the send ends `unsent`), why, and until when
    the posted message takes replies (`SendResult.replies_until`; None for not at all)."""

    to: tuple[str, ...]
    state: str
    tries: tuple[Try, ...] = ()
    message_id: str | None = None
    deliveries: dict = field(default_factory=dict)
    code: str | None = None
    why: str = ""
    replies_until: float | None = None


@dataclass(frozen=True)
class Told:
    """One key's record: what was told, under which name, from when (`first_at`, UTC),
    its bound and keep, the caller's `fields`, one `Send` per send (empty before the
    recipients resolve, and when none did), its state (one of `TOLD_STATES`) and why, the
    names a post reached, and `already_told` when a `tell` found the key kept."""

    key: tuple[str, ...]
    module: str
    name: str
    text: str
    first_at: datetime
    bound_s: float
    keep_days: float
    fields: dict = field(default_factory=dict)
    sends: tuple[Send, ...] = ()
    state: str = "trying"
    why: str = ""
    reached: tuple[str, ...] = ()
    already_told: bool = False

    def lines(self) -> tuple[str, ...]:
        """The record in words: a dry run's sends one per line, or one line for a key
        told (`already told` when a `tell` found it kept)."""
        return _told_lines(self)


# --------------------------------------------------------------------------- lines

def _stamp(when: float) -> str:
    """`when` (epoch seconds) as the record's UTC time."""
    return datetime.fromtimestamp(when, UTC).isoformat(timespec="microseconds")


def _epoch(stamp) -> float | None:
    """A record's UTC time as epoch seconds; None for one that doesn't read."""
    if not isinstance(stamp, str):
        return None
    try:
        when = datetime.fromisoformat(stamp)
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return when.timestamp()


def _line_key(line) -> tuple[str, ...] | None:
    """The key a line is for, or None when it names none the key rule allows."""
    raw = line.get("key") if isinstance(line, dict) else None
    if not isinstance(raw, list):
        return None
    try:
        return as_key(tuple(raw))
    except ValueError:
        return None


def _reads(line, key) -> bool:
    """Whether the fold reads `line`, whose key is `key` (`_line_key`): this version, a
    known kind, a key, a time."""
    return (key is not None and line.get("v") == LINE_VERSION
            and line.get("kind") in _KINDS and _epoch(line.get("at")) is not None)


@dataclass
class _Gen:
    """A key's newest generation while a read folds it: one entry per line it keeps (the
    caller says what an entry is), its keep and its last line's time."""

    keep_days: float
    last_at: float
    entries: list
    kept_bytes: int = 0
    started: bool = True        # its `key` line is in this read
    serial: int = 0
    counted_dead: bool = False

    @property
    def keep_end(self) -> float:
        return self.last_at + self.keep_days * _DAY_S


def _fold_in(gens: dict, line: dict, key: tuple, entry) -> bool:
    """The fold's one step: a line the fold reads, of `key`, into `gens` (key -> `_Gen`),
    kept as `entry`. A `key` line starts the key again; any other line joins the key's
    generation unless its `at` is at or past the keep end of the lines before it (a late
    line, left out). Whether the line joined."""
    at = _epoch(line["at"])
    if line["kind"] == "key":
        gens.pop(key, None)
        gens[key] = _Gen(_number(line.get("keep_days"), TELL_KEEP_DAYS), at, [entry])
        return True
    gen = gens.get(key)
    if gen is None or at >= gen.keep_end:
        return False
    gen.entries.append(entry)
    gen.last_at = max(gen.last_at, at)
    return True


def _generations(records: list) -> dict:
    """key -> its lines from its newest readable `key` line on, ordered by that line's
    place in the file (newest key last). Lines before a key's first `key` line, lines the
    fold doesn't read and late lines (`_fold_in`) are left out. Each line's key is checked
    once."""
    gens: dict = {}
    for line in records:
        key = _line_key(line)
        if _reads(line, key):
            _fold_in(gens, line, key, line)
    return {key: gen.entries for key, gen in gens.items()}


def _last_at(gen: list) -> float:
    return max(_epoch(line["at"]) for line in gen)


def _kept(gen: list, now: float) -> bool:
    """Whether a key's lines are still kept at `now`: within `keep_days` of its last."""
    keep_days = _number(gen[0].get("keep_days"), TELL_KEEP_DAYS)
    return now < _last_at(gen) + keep_days * _DAY_S


def _number(value, default: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    return value


# --------------------------------------------------------------------------- the fold

@dataclass
class _SendFold:
    """One send as its lines left it: what the deciding reads."""

    to: tuple
    tries: list = field(default_factory=list)      # dicts: n, at, pid, outcome line
    ended: dict | None = None
    newest: dict | None = None                     # the newest line about this send


@dataclass
class _Fold:
    """A key's lines, read: the head, the recipients' tries, the sends."""

    head: dict
    first: float
    bound_s: float
    retry_reserved: bool
    fields: dict
    recipient_tries: list = field(default_factory=list)
    recipient_end: dict | None = None
    recipients_newest: dict | None = None
    sends: list | None = None                      # None before `resolved`
    owner_sends: set = field(default_factory=set)
    resolved: dict | None = None
    text: str = ""                                 # the newest text a try kept, or the key's
    held: bool = False


def _fold_lines(gen: list) -> _Fold:
    head = gen[0]
    fields = head.get("fields") if isinstance(head.get("fields"), dict) else {}
    fold = _Fold(head=head, first=_epoch(head["at"]),
                 bound_s=_number(head.get("bound_s"), TELL_BOUND_S),
                 retry_reserved=head.get("retry_reserved") is True, fields=dict(fields),
                 recipients_newest=head, text=str(head.get("text") or ""),
                 held=head.get("held") is True)
    for line in gen[1:]:
        kind, index = line["kind"], line.get("send")
        if kind == "resolved":
            if fold.sends is None and isinstance(line.get("sends"), list):
                fold.resolved = line
                fold.sends = [_SendFold(to=tuple(str(name) for name in names), newest=line)
                              for names in line["sends"] if isinstance(names, list)]
                fold.owner_sends = {item for item in line.get("owner_sends") or ()
                                    if isinstance(item, int) and not isinstance(item, bool)
                                    and 0 <= item < len(fold.sends)}
            continue
        if index is None:
            if fold.sends is not None:
                continue
            fold.recipients_newest = line
            target_tries = fold.recipient_tries
            if kind == "ended":
                fold.recipient_end = line
                continue
        else:
            if (fold.sends is None or isinstance(index, bool) or not isinstance(index, int)
                    or not 0 <= index < len(fold.sends)):
                continue
            one = fold.sends[index]
            one.newest = line
            target_tries = one.tries
            if kind == "ended":
                one.ended = line
                continue
        if kind == "try":
            if isinstance(line.get("fields"), dict):
                fold.fields = dict(line["fields"])
            if isinstance(line.get("text"), str) and line["text"].strip():
                fold.text = line["text"]
            target_tries.append({"n": line.get("n"), "at": _epoch(line["at"]),
                                 "outcome": None})
        elif kind == "outcome":
            for each in reversed(target_tries):
                if each["n"] == line.get("n") and each["outcome"] is None:
                    each["outcome"] = line
                    break
    return fold


def _retried(fold: _Fold, outcome: dict) -> bool:
    """Whether an outcome line is one the teller tries again after."""
    if outcome.get("code") in KEYRING_CODES:
        return True
    word = outcome.get("outcome")
    if word in RETRIED or word == "error":
        return True
    return (fold.retry_reserved and word in _REFUSED_OUTCOMES
            and outcome.get("code") == NAME_RESERVED)


def _bound_end(fold: _Fold, one: _SendFold | None = None) -> float:
    """A send blocked by the keyring on its first try starts its bound when it can try."""
    if one and one.tries and (one.tries[0]["outcome"] or {}).get("code") in KEYRING_CODES:
        for attempt in one.tries[1:]:
            if (attempt["outcome"] or {}).get("code") not in KEYRING_CODES:
                return attempt["at"] + fold.bound_s
        return math.inf
    return fold.first + fold.bound_s


def _past_bound(fold: _Fold, now: float, one: _SendFold | None = None) -> bool:
    return now >= _bound_end(fold, one)


def _try_record(each: dict) -> Try:
    outcome = each["outcome"] or {}
    return Try(n=each["n"] if isinstance(each["n"], int) else 0,
               at=datetime.fromtimestamp(each["at"], UTC),
               outcome=outcome.get("outcome"), code=outcome.get("code"),
               why=str(outcome.get("why") or ""), message_id=outcome.get("message_id"))


def _send_state(fold: _Fold, one: _SendFold, now: float) -> tuple[str, str, str | None]:
    """A send's state, why, and the last try's refusal code."""
    last = one.tries[-1] if one.tries else None
    code = (last["outcome"] or {}).get("code") if last else None
    if one.ended is not None:
        return "unsent", str(one.ended.get("why") or ""), code
    if last is None:
        return "trying", "no try recorded", None
    outcome = last["outcome"]
    if outcome is None:
        if now - last["at"] < SENDING_S:
            return "sending", f"try {last['n']} is being sent", None
        return "unknown", (f"try {last['n']} has no outcome recorded: it may have "
                           "posted"), None
    word, why = outcome.get("outcome"), str(outcome.get("why") or "")
    if word == "sent":
        return "sent", "", None
    if _retried(fold, outcome):
        if _past_bound(fold, now, one):
            return "unsent", f"not taken in {fold.bound_s:g} s: {why}", code
        return "trying", why, code
    if word == "unknown":
        return "unknown", why or "comms' answer never came: it may have posted", code
    if word in _REFUSED_OUTCOMES:
        return "refused", why, code
    return "error", why, code


def _recipients_state(fold: _Fold, now: float) -> tuple[str, str]:
    """The key's state and why while its recipients are unresolved."""
    if fold.recipient_end is not None:
        return "incomplete", str(fold.recipient_end.get("why") or "")
    if not fold.recipient_tries:
        return "trying", "no try recorded"
    last = fold.recipient_tries[-1]
    outcome = last["outcome"]
    if outcome is None:
        return "trying", "resolving the recipients"
    why = str(outcome.get("why") or "")
    if outcome.get("outcome") in RETRIED:
        if _past_bound(fold, now):
            return "incomplete", f"recipients not read in {fold.bound_s:g} s: {why}"
        return "trying", why
    return "incomplete", why


def _told(module: str, gen: list, now: float, *, already_told: bool = False,
          overlay: dict | None = None) -> Told:
    """A key's lines folded into its `Told` at `now`. `overlay` maps a send's index to the
    state and why its caller knows and the file doesn't hold (a post whose outcome line
    couldn't be written)."""
    fold = _fold_lines(gen)
    head = fold.head
    sends: list[Send] = []
    if fold.sends is None:
        state, why = _recipients_state(fold, now)
    else:
        for one in fold.sends:
            send_state, send_why, code = _send_state(fold, one, now)
            if overlay and len(sends) in overlay:
                send_state, send_why = overlay[len(sends)]
            posted = next((each["outcome"] for each in reversed(one.tries)
                           if (each["outcome"] or {}).get("outcome") == "sent"), None)
            deliveries = (posted or {}).get("deliveries")
            sends.append(Send(
                to=one.to, state=send_state,
                tries=tuple(_try_record(each) for each in one.tries),
                message_id=(posted or {}).get("message_id"),
                deliveries=dict(deliveries) if isinstance(deliveries, dict) else {},
                code=code, why=send_why,
                replies_until=(posted or {}).get("replies_until")))
        states = [one.state for one in sends]
        if not sends:
            state = "nobody"
            why = str(head.get("why_nobody") or "") or "no recipient resolved"
        elif any(each in ("trying", "sending") for each in states):
            state = "trying"
            why = next(one.why for one in sends if one.state in ("trying", "sending"))
        elif all(each == "sent" for each in states):
            state, why = "sent", ""
        else:
            state = "incomplete"
            why = next(one.why for one in sends if one.state != "sent")
    reached = []
    for one in sends:
        if one.state == "sent":
            reached.extend(name for name in (one.deliveries or dict.fromkeys(one.to))
                           if name not in reached)
    return Told(key=_line_key(head), module=module, name=str(head.get("name") or ""),
                text=fold.text,
                first_at=datetime.fromtimestamp(fold.first, UTC), bound_s=fold.bound_s,
                keep_days=_number(head.get("keep_days"), TELL_KEEP_DAYS),
                fields=fold.fields, sends=tuple(sends), state=state, why=why,
                reached=tuple(reached), already_told=already_told)


# --------------------------------------------------------------------------- the file

def record_path(module: str, env=None) -> Path:
    """The record file of `module`."""
    return paths.told_dir(env) / f"{module}.jsonl"


def _lock_path(module: str, env=None) -> Path:
    return paths.told_dir(env) / f"{module}.lock"


# --------------------------------------------------------------------------- the index

@dataclass
class _Summary:
    """What a process keeps of one key between calls: numbers, never a line's text. The
    offset of each line of its newest generation (its `key` line first), the bytes of its
    lines from that `key` line on (lines the fold doesn't read included), its last line's
    time, keep end and bound end, whether it is settled (`_settled`), whether its head
    names a heads-up subject, and whether it is a heads-up's own key."""

    offsets: tuple
    kept_bytes: int
    last_at: float
    keep_end: float
    bound_end: float
    settled: bool
    heads_up: bool
    of_heads_up: bool
    serial: int = field(default=0, compare=False)
    counted_dead: bool = field(default=False, compare=False)


def _settled(fold: _Fold) -> bool:
    """Whether a key owes no step at any later time to a caller that wrote none of its
    lines: its recipients' read ended, or every send ended or has a last try whose
    outcome is present and not one the teller tries again. Sound, not complete: a key
    this doesn't call settled is decided as any key is."""
    if fold.sends is None:
        return fold.recipient_end is not None
    for one in fold.sends:
        if one.ended is not None:
            continue
        if not one.tries:
            return False
        outcome = one.tries[-1]["outcome"]
        if outcome is None or _retried(fold, outcome):
            return False
    return True


def _summary(lines: list, *, offsets: tuple = (), kept_bytes: int = 0,
             serial: int = 0) -> _Summary:
    fold = _fold_lines(lines)
    head = fold.head
    last = _last_at(lines)
    return _Summary(offsets=offsets, kept_bytes=kept_bytes, last_at=last,
                    keep_end=last + _number(head.get("keep_days"), TELL_KEEP_DAYS) * _DAY_S,
                    bound_end=max((_bound_end(fold, one) for one in fold.sends or ()),
                                  default=_bound_end(fold)), settled=_settled(fold),
                    heads_up=isinstance(head.get("heads_up"), str),
                    of_heads_up=head.get("heads_up_of") is not None, serial=serial)


def _parsed(raw: bytes) -> tuple[dict | None, tuple | None]:
    """A raw line as a JSON object and its key (`_line_key`), checked once."""
    try:
        line = json.loads(raw)
    except ValueError:
        return None, None
    if not isinstance(line, dict):
        return None, None
    return line, _line_key(line)


class _Stale(Exception):
    """A line the index points at is not the line it folded: read the file whole."""


class _Index:
    """One told log's summaries in this process, read from the file and never written
    to it: the `files.Mark` of its last read, a `_Summary` per key of the fold (newest
    `key` line last), the bytes of the lines read, kept and dead for the rewrite trigger,
    heap of keep ends, one entry per generation folded since the last full read. Used
    only under its own lock (`_viewed`)."""

    def __init__(self):
        self.lock = threading.Lock()
        self.reset()

    def reset(self) -> None:
        self.mark = None
        self.sums: dict = {}
        self.total = self.kept = self.dead = 0
        self.heap: list = []
        self.serial = 0

    def refresh(self, onward) -> None:
        """Fold what `onward` holds past the mark: the lines after it when the reader
        found the file the same, else the whole file. A key a new line touches is
        folded again from its lines, read by offset, and the new ones. Raises `_Stale`
        when a line it points at is not the line it folded."""
        if not onward.same:
            self.reset()
        work: dict = {}
        for start, raw in onward.lines():
            self._take(onward, work, start, raw)
        for key, gen in work.items():
            recheck_expiry = gen.counted_dead
            if gen.started:
                self.serial += 1
                gen.serial = self.serial
            lines = [line for _start, line in gen.entries]
            summary = _summary(lines, offsets=tuple(start for start, _line in gen.entries),
                               kept_bytes=gen.kept_bytes, serial=gen.serial)
            if gen.started:
                self.sums.pop(key, None)
            self.sums[key] = summary
            self.kept += gen.kept_bytes
            if gen.started or recheck_expiry:
                heapq.heappush(self.heap, (summary.keep_end, summary.serial, key))
        self.mark = onward.mark()

    def _take(self, onward, work: dict, start: int, raw: bytes) -> None:
        """One line of a read into the fold and the byte counts. A generation in `work`
        is outside the counts until the read ends."""
        size = len(raw)
        self.total += size
        line, key = _parsed(raw)
        if key is None:
            self.dead += size
            return
        gen = work.get(key)
        summary = self.sums.get(key) if gen is None else None
        if not _reads(line, key):
            if gen is not None:
                gen.kept_bytes += size
            elif summary is not None:
                summary.kept_bytes += size
                if summary.counted_dead:
                    self.dead += size
                else:
                    self.kept += size
            else:
                self.dead += size
            return
        if line["kind"] == "key":
            if gen is not None:
                self.dead += gen.kept_bytes
                self.sums.pop(key, None)
            elif summary is not None:
                self._retire(summary)
                self.dead += summary.kept_bytes
                del self.sums[key]
            _fold_in(work, line, key, (start, line))
            work[key].kept_bytes = size
            return
        if gen is None:
            if summary is None or _epoch(line["at"]) >= summary.keep_end:
                self.dead += size
                return
            gen = work[key] = self._load(onward, key, summary)
        if _fold_in(work, line, key, (start, line)):
            gen.kept_bytes += size
        else:
            self.dead += size

    def _retire(self, summary: _Summary) -> None:
        """Take a summary's bytes out of the counts."""
        if summary.counted_dead:
            self.dead -= summary.kept_bytes
        else:
            self.kept -= summary.kept_bytes

    def _load(self, onward, key: tuple, summary: _Summary) -> _Gen:
        """A key's generation as a read left it, its lines read by offset."""
        entries = []
        for start in summary.offsets:
            line, found = _parsed(onward.line_at(start))
            if found != key or not _reads(line, found):
                raise _Stale(start)
            entries.append((start, line))
        self._retire(summary)
        return _Gen(_number(entries[0][1].get("keep_days"), TELL_KEEP_DAYS),
                    summary.last_at, entries, kept_bytes=summary.kept_bytes, started=False,
                    serial=summary.serial, counted_dead=summary.counted_dead)

    def expire(self, now: float) -> None:
        """Count each generation whose keep has ended by `now` as dead."""
        while self.heap and self.heap[0][0] <= now:
            _end, serial, key = heapq.heappop(self.heap)
            summary = self.sums.get(key)
            if summary is None or summary.serial != serial or summary.counted_dead:
                continue
            if now < summary.keep_end:
                heapq.heappush(self.heap, (summary.keep_end, serial, key))
                continue
            summary.counted_dead = True
            self.kept -= summary.kept_bytes
            self.dead += summary.kept_bytes


_indexes: dict[str, _Index] = {}
_indexes_guard = threading.Lock()


def _index_for(path: Path) -> _Index:
    with _indexes_guard:
        return _indexes.setdefault(os.path.abspath(path), _Index())


def _older(path: Path) -> Path:
    """The older generation `files.read_records` reads beside a log."""
    return path.with_name(path.name + ".1")


class _IndexView:
    """A refreshed index and the handle its refresh checked: a key's lines are read by
    offset from that handle and parsed for the caller alone."""

    def __init__(self, index: _Index, onward):
        self._index = index
        self._onward = onward

    def __contains__(self, key) -> bool:
        return key in self._index.sums

    def keys(self) -> list:
        return list(self._index.sums)

    def summary(self, key) -> _Summary | None:
        return self._index.sums.get(key)

    def lines(self, key) -> list:
        summary = self._index.sums.get(key)
        if summary is None:
            return []
        return [json.loads(self._onward.line_at(start)) for start in summary.offsets]

    def rewrite_due(self, now: float) -> bool:
        """The rewrite rule: dead bytes above zero and at least a quarter of the kept."""
        index = self._index
        index.expire(now)
        return index.dead > 0 and 4 * index.dead >= index.kept


class _WholeView:
    """Both files of a log with a `.1` beside it, read whole and folded, as
    `files.read_records` reads them."""

    def __init__(self, records: list):
        self._gens = _generations(records)
        self._sums: dict = {}

    def __contains__(self, key) -> bool:
        return key in self._gens

    def keys(self) -> list:
        return list(self._gens)

    def summary(self, key) -> _Summary | None:
        if key not in self._gens:
            return None
        if key not in self._sums:
            self._sums[key] = _summary(self._gens[key])
        return self._sums[key]

    def lines(self, key) -> list:
        return list(self._gens.get(key) or ())

    def rewrite_due(self, now: float) -> bool:
        return False


@contextmanager
def _viewed(path: Path) -> Iterator:
    """The told log `path` as this process's index of it, refreshed from the file, for
    one read step: the handle the refresh checked stays open for the `with` block alone.
    A missing file is an empty index; with a `.1` beside it, both files read whole."""
    if _older(path).exists():
        yield _WholeView(files.read_records(path))
        return
    index = _index_for(path)
    with index.lock, ExitStack() as stack:
        onward = None
        for _attempt in range(2):
            try:
                onward = stack.enter_context(files.open_onward(path, index.mark))
            except FileNotFoundError:
                index.reset()
                onward = None
                break
            try:
                index.refresh(onward)
                break
            except _Stale:
                stack.close()
                index.reset()
            except BaseException:
                index.reset()
                raise
        yield _IndexView(index, onward)


def _drop(path: Path) -> None:
    """Forget this process's index of `path`: its next read is a full read."""
    index = _index_for(path)
    with index.lock:
        index.reset()


@contextmanager
def _read(module: str, env=None) -> Iterator:
    """`module`'s record for one read step (`_viewed`); `OSError` when it can't be
    read."""
    with _viewed(record_path(module, env)) as view:
        yield view


def told_records(module: str, *, key=None, prefix=None, env=None) -> tuple[Told, ...]:
    """The keys of `module`'s record still kept, newest key last: one whole `key`, or
    the keys `prefix` selects, or all. Writes nothing and asks no daemon; raises
    `OSError` when the record can't be read."""
    check_module(module)
    wanted = None if key is None else as_key(key)
    lead = None if prefix is None else as_prefix(prefix)
    now = _clock()
    out = []
    with _read(module, env) as view:
        if wanted is not None:
            keys = [wanted] if wanted in view else []
        else:
            keys = view.keys()
        for each in keys:
            if lead is not None and not selects(lead, each):
                continue
            if now < view.summary(each).keep_end:
                out.append(_told(module, view.lines(each), now))
    return tuple(out)


_gates: dict[str, threading.Lock] = {}
_gates_guard = threading.Lock()


@contextmanager
def _held(module: str, *, env=None) -> Iterator[_Held]:
    """`module`'s record under its lock: this process's threads queue on a gate of their
    own first, so only another process makes it wait, for `LOCK_WAIT_S` before
    `moxi.files.LockTimeout`."""
    lock_path = _lock_path(module, env)
    with _gates_guard:
        gate = _gates.setdefault(os.path.abspath(lock_path), threading.Lock())
    with gate:
        with files.lock(lock_path, timeout_s=LOCK_WAIT_S):
            yield _Held(module, record_path(module, env))


class _Held:
    """The record under its lock. Each read refreshes this process's index from the file
    and closes its handle before the hold writes; after each append the index learns the
    line from the file."""

    def __init__(self, module: str, path: Path):
        self.module = module
        self.path = path
        self.pruned = False
        self.mended = False

    def generation(self, key: tuple, now: float) -> list:
        """`key`'s lines, or none when it has none or is past its keep."""
        with _viewed(self.path) as view:
            summary = view.summary(key)
            if summary is None or now >= summary.keep_end:
                return []
            return view.lines(key)

    def write(self, key: tuple, seen: tuple, line: dict, *, durable: bool = False) -> bool:
        """Write `line` for `key` only when the key's newest line is still the one its
        writer read, `seen` (`_mark` of what it read): the write rule. Whether it wrote."""
        if _mark(self.generation(key, _clock())) != seen:
            return False
        self.append(line, durable=durable)
        return True

    def append(self, line: dict, *, durable: bool = False) -> None:
        """Write `line` with no rule: a try's own outcome. Rewrites first when the rule
        says so, once per hold, then ends a torn last line, so it stays a line of its own
        that the reader skips."""
        self._prune()
        self._mend()
        files.append_record(self.path, line, max_bytes=None, durable=durable)
        with _viewed(self.path):
            pass

    def _mend(self) -> None:
        """Once per hold: when the file's last byte is not a newline (a writer killed
        mid-line), write one, so the next line never joins the torn one. Reads the last
        byte alone unless it mends."""
        if self.mended:
            return
        data = b""
        try:
            with open(self.path, "rb") as fh:
                end = fh.seek(0, os.SEEK_END)
                if end:
                    fh.seek(end - 1)
                    if fh.read(1) != b"\n":
                        fh.seek(0)
                        data = fh.read()
        except FileNotFoundError:
            pass
        if data:
            # A mend that can't write raises, as a line that can't be written does, and
            # the hold stays unmended: appending after a torn line would join the two and
            # lose the new one.
            files.atomic_write(self.path, data + b"\n")
        self.mended = True

    def _prune(self) -> None:
        """Once per hold: when the file's dead bytes are above zero and at least a
        quarter of its kept bytes, rewrite it with only the kept lines of the fold
        (`_kept_text`). A rewrite that raises leaves the file to the next hold. Either
        way this process's next read of it is a full read."""
        if self.pruned:
            return
        self.pruned = True
        now = _clock()
        if _older(self.path).exists():
            self._prune_whole(now)
            return
        with _viewed(self.path) as view:
            due = view.rewrite_due(now)
        if not due:
            return
        try:
            files.atomic_write(self.path, _kept_text(self.path, now))
        except OSError:
            pass
        finally:
            _drop(self.path)

    def _prune_whole(self, now: float) -> None:
        """With a `.1` beside the log: when the first key of both files is past its keep,
        rewrite the log with every kept key's lines of both."""
        records = files.read_records(self.path)
        keys = [_line_key(each) for each in records]
        gens: dict = {}
        starts: dict = {}
        for place, (line, key) in enumerate(zip(records, keys, strict=True)):
            if _reads(line, key):
                if line["kind"] == "key":
                    starts[key] = place
                _fold_in(gens, line, key, line)
        first = next((place for place, key in enumerate(keys)
                      if _reads(records[place], key)), None)
        if first is None:
            return
        first_key = keys[first]
        if starts.get(first_key) == first and now < gens[first_key].keep_end:
            return
        kept = {key for key, gen in gens.items() if now < gen.keep_end}
        text = "".join(json.dumps(records[place], separators=(",", ":"),
                                  ensure_ascii=False) + "\n"
                       for place, key in enumerate(keys)
                       if key in kept and place >= starts[key])
        try:
            files.atomic_write(self.path, text)
        except OSError:
            pass


def _kept_text(path: Path, now: float) -> bytes:
    """The told log's kept lines at `now`, raw, in file order: each key still kept, its
    lines from its newest readable `key` line on, lines the fold doesn't read included,
    late lines left out. Reads the file once, through a handle it closes before it
    returns."""
    gens: dict = {}
    try:
        with files.open_onward(path) as onward:
            for start, raw in onward.lines():
                line, key = _parsed(raw)
                if key is None:
                    continue
                if _reads(line, key):
                    _fold_in(gens, line, key, (start, raw))
                elif key in gens:
                    gens[key].entries.append((start, raw))
    except FileNotFoundError:
        return b""
    kept = sorted(entry for gen in gens.values() if now < gen.keep_end
                  for entry in gen.entries)
    return b"".join(raw for _start, raw in kept)


def _mark(gen: list) -> tuple:
    """What a writer read of a key, for the write rule: how many lines, and the newest."""
    return (len(gen), gen[-1] if gen else None)


def _new_line(kind: str, key: tuple, **fields) -> dict:
    """A record line of `kind` for `key`, stamped now."""
    return {"v": LINE_VERSION, "kind": kind, "key": list(key), "at": _stamp(_clock()),
            **fields}


# --------------------------------------------------------------------------- comms' side

def _send_as(module: str, name: str, to: list, text: str, *, expires, interrupt: bool,
             replies_until: float | None = None, held: bool = False):
    """One send under `module`'s reserved `name` (`api.send_as`)."""
    from . import api

    return api.send_as(module, name, to, text, expires=expires, steer=interrupt,
                       replies_until=replies_until, **({"held": True} if held else {}))


def _session_place() -> str | None:
    """Where this process stands against the live sessions (`reserved.session_place`)."""
    from . import reserved

    return reserved.session_place()


def _marked(head) -> dict:
    """The keywords that mark one send as taking replies: `replies_until` when the key's
    `head` has one, else none."""
    until = None if head is None else head.get("replies_until")
    return {} if until is None else {"replies_until": until}


def _live_agents() -> list:
    """Every name the roster lists live, not send-only, holding a session; raises
    `DaemonOffline` when the daemon can't be reached."""
    from . import api

    return [row.qualified for row in api.roster_rows()
            if row.live and row.kind != "send-only" and row.session_id]


def _policy_directors() -> tuple:
    from . import api

    return api.policy_directors()


def _queue_owner() -> str:
    from . import api

    return api.queue_owner()


def _as_comms_reads(name: str) -> str:
    """`name` as comms qualifies a recipient: a bare name is the global identity."""
    from .scoping import GLOBAL, qualify, split_tag

    bare, scope = split_tag(name)
    return qualify(bare, scope or GLOBAL)


def _recipients(head: dict) -> tuple[str, list]:
    """The key's queue owner and copy names, each once as comms qualifies a name.
    Raises `DaemonOffline` from the live agents' read."""
    owner = _queue_owner() if head.get("to_queue_owner") is True else ""
    names = [str(name) for name in head.get("named") or ()]
    if head.get("to_live_agents") is True:
        names += _live_agents()
    if head.get("to_directors") is True:
        names += list(_policy_directors())
    out, seen = [], set()
    if owner:
        seen.add(_as_comms_reads(owner))
    for name in names:
        qualified = _as_comms_reads(name)
        if qualified not in seen:
            seen.add(qualified)
            out.append(name)
    return owner, out


def barred_routes(routes, barred: set[str]) -> tuple[tuple[str, ...], ...]:
    """Keep the names with a definite steering denial in each tell route."""
    from .config import ConfigError

    routes = tuple(routes)
    directors = (_policy_directors() if any(route.get("to_directors") for route in routes)
                 else ())
    try:
        owner = (_queue_owner() if any(route.get("to_queue_owner") for route in routes)
                 else "")
    except ConfigError:
        owner = None
    out = []
    for route in routes:
        if route.get("to_queue_owner") and owner is None:
            out.append(())  # The teller can't resolve this route either.
            continue
        if route.get("to_live_agents"):
            out.append(tuple(sorted(barred)))
            continue
        names = [identity_of(name) for name in route.get("to", ())]
        if route.get("to_directors"):
            names.extend(directors)
        if route.get("to_queue_owner") and owner:
            names.append(owner)
        out.append(tuple(sorted(barred.intersection(names))))
    return tuple(out)


def _send_groups(head: dict, owner: str, names: list) -> tuple[list, list]:
    """Resolved send groups and the indexes that carry a non-expiring owner copy."""
    groups = [[owner]] if owner else []
    owner_sends = [0] if owner else []
    if names:
        groups.extend([[name] for name in names] if head.get("split") is True else [names])
    return groups, owner_sends


def _words(exc: BaseException) -> str:
    return str(exc) or type(exc).__name__


# --------------------------------------------------------------------------- deciding

def _decide_recipients(fold: _Fold, now: float, mine: list) -> str | None:
    """`try`, `end` or None for the recipients' read, from its newest line."""
    if fold.recipient_end is not None:
        return None
    if not fold.recipient_tries:
        if fold.head in mine:
            return "try"
        if now - fold.first < SENDING_S:
            return None
        return "end" if _past_bound(fold, now) else "try"
    last = fold.recipient_tries[-1]
    outcome = last["outcome"]
    if outcome is None:
        if now - last["at"] < SENDING_S:
            return None
        return "end" if _past_bound(fold, now) else "try"
    if outcome.get("outcome") in RETRIED:
        return "end" if _past_bound(fold, now) else "try"
    return None


def _decide_send(fold: _Fold, one: _SendFold, now: float, mine: list) -> str | None:
    """`try`, `end` or None for one send, from its newest line (the deciding table)."""
    if one.ended is not None:
        return None
    if not one.tries:
        if fold.resolved in mine:
            return "try"
        if now - _epoch(fold.resolved["at"]) < SENDING_S:
            return None
        return "end" if _past_bound(fold, now, one) else "try"
    outcome = one.tries[-1]["outcome"]
    if outcome is None or not _retried(fold, outcome):
        return None
    return "end" if _past_bound(fold, now, one) else "try"


def _next_step(fold: _Fold, now: float, mine: list, done: set) -> tuple | None:
    """The first `(send, act)` owed and not yet tried in this pass; `send` None is the
    recipients' read."""
    if fold.sends is None:
        if None in done:
            return None
        act = _decide_recipients(fold, now, mine)
        return (None, act) if act else None
    for index, one in enumerate(fold.sends):
        if index in done:
            continue
        act = _decide_send(fold, one, now, mine)
        if act:
            return (index, act)
    return None


def _end_why(fold: _Fold, index, now: float) -> str:
    """Why a send (or the recipients' read) past its bound ends `unsent`."""
    if index is None:
        tries = fold.recipient_tries
    else:
        tries = fold.sends[index].tries
    last = (tries[-1]["outcome"] or {}) if tries else {}
    said = str(last.get("why") or last.get("code") or "") or "not tried"
    return f"not taken in {fold.bound_s:g} s: {said}"


# --------------------------------------------------------------------------- a pass

def _snapshot(module: str, key: tuple):
    """Under the lock: the key's lines, read now (none when not kept)."""
    with _held(module) as rec:
        return rec.generation(key, _clock())


def _write(module: str, key: tuple, seen: tuple, line: dict, *,
           durable: bool = False) -> bool:
    """One line by the write rule: whether it was written."""
    with _held(module) as rec:
        return rec.write(key, seen, line, durable=durable)


def _append_own(module: str, line: dict) -> None:
    """A writer's own try's outcome: under the lock, with no rule."""
    with _held(module) as rec:
        rec.append(line)


def _send_outcome(key: tuple, index: int, n: int, result) -> dict:
    refusal = getattr(result, "refusal", None)
    recipients = getattr(result, "recipients", ()) or ()
    deliveries = {getattr(r, "qualified", ""): getattr(r, "delivery", None)
                  for r in recipients} if result.outcome == "sent" else None
    until = getattr(result, "replies_until", None)
    marked = {} if until is None else {"replies_until": until}
    return _new_line("outcome", key, send=index, n=n, outcome=str(result.outcome),
                     code=getattr(refusal, "code", None),
                     why=str(getattr(refusal, "text", "") or ""),
                     message_id=getattr(result, "message_id", None), deliveries=deliveries,
                     **marked)


def _pass(module: str, key: tuple, *, mine: list, overlay: dict, recheck=None,
          floor: float | None = None) -> tuple[bool, bool]:
    """Decide every send of `key` once, and try or end each one owed, by the write rule.
    Lines this call writes that its own later decisions count as its own go in `mine`;
    a post whose outcome line couldn't be written goes in `overlay`. Returns whether it
    wrote a line and whether the keyring blocked any send. `floor` is the earliest time
    it decides as of. Raises `OSError` or
    `moxi.files.LockTimeout` when the record fails it."""
    from .client import DaemonNoAnswer, DaemonOffline, DaemonTimeout

    wrote, keyring_blocked, done, rechecked = False, False, set(), None
    while True:
        gen = _snapshot(module, key)
        if not gen:
            return wrote, keyring_blocked
        now = _clock() if floor is None else max(_clock(), floor)
        fold = _fold_lines(gen)
        step = _next_step(fold, now, mine, done)
        if step is None:
            return wrote, keyring_blocked
        index, act = step
        seen = _mark(gen)
        if act == "end":
            ended = _new_line("ended", key, send=index, state="unsent",
                              why=_end_why(fold, index, now))
            if _write(module, key, seen, ended):
                wrote = True
                done.add(index)
            continue
        if fold.held and _session_place() is not None:
            # Held mail is tried only from a process outside every session.
            return wrote, keyring_blocked
        extra = {}
        text = fold.text
        if recheck is not None:
            if rechecked is None or fold.held:
                fields = dict(fold.fields)
                why = recheck(_told(module, gen, now), fields)
                fresh = None
                if isinstance(why, Fresh):
                    fresh, why = str(why.text), None
                    if not fresh.strip():
                        why = "nothing is left to tell"
                rechecked = (why, fields if fields != fold.fields else None,
                             fresh if fresh != fold.text else None)
            why, changed, fresh = rechecked
            if why:
                ended = _new_line("ended", key, send=index, state="unsent", why=str(why))
                if _write(module, key, seen, ended):
                    wrote = True
                    done.add(index)
                continue
            if changed is not None:
                extra["fields"] = changed
            if fresh is not None:
                extra["text"] = text = fresh
        tries = fold.recipient_tries if index is None else fold.sends[index].tries
        n = len(tries) + 1
        attempt = _new_line("try", key, send=index, n=n, pid=os.getpid(), **extra)
        if not _write(module, key, seen, attempt, durable=True):
            continue
        wrote = True
        done.add(index)
        head = fold.head
        if index is None:
            try:
                owner, names = _recipients(head)
            except (DaemonOffline, DaemonTimeout, DaemonNoAnswer) as exc:
                # A daemon that never answered is one that can't be reached: retried.
                result = _new_line("outcome", key, send=None, n=n, outcome="offline",
                                   code="offline", why=_words(exc), message_id=None,
                                   deliveries=None)
            except Exception as exc:  # noqa: BLE001  (a read that fails is recorded)
                result = _new_line("outcome", key, send=None, n=n, outcome="error",
                                   code=None, why=_words(exc), message_id=None,
                                   deliveries=None)
            else:
                groups, owner_sends = _send_groups(head, owner, names)
                result = _new_line("resolved", key, sends=groups,
                                   owner_sends=owner_sends)
                mine.append(result)
            _append_own(module, result)
            continue
        try:
            sent = _send_as(module, str(head.get("name")), list(fold.sends[index].to),
                            text,
                            expires=("never" if index in fold.owner_sends
                                     else head.get("expires")),
                            interrupt=head.get("interrupt") is True,
                            **_marked(None if index in fold.owner_sends else head),
                            **({"held": True} if fold.held else {}))
        except Exception as exc:  # noqa: BLE001  (a send that raises is recorded)
            result = _new_line("outcome", key, send=index, n=n, outcome="error", code=None,
                               why=_words(exc), message_id=None, deliveries=None)
        else:
            result = _send_outcome(key, index, n, sent)
        keyring_blocked |= result["code"] in KEYRING_CODES
        try:
            _append_own(module, result)
        except (OSError, files.LockTimeout):
            if result["outcome"] in ("sent", "unknown"):
                overlay[index] = ("unknown", "posted; its outcome could not be recorded")
            raise


def _owed(module: str, key: tuple) -> bool:
    """Whether something of `key` is still owed a try or an end."""
    gen = _snapshot(module, key)
    return bool(gen) and _next_step(_fold_lines(gen), _clock(), [], set()) is not None


#: The first wait of a hold, in seconds; each later one doubles, up to `HOLD_MOST_WAIT_S`.
HOLD_FIRST_WAIT_S = 2.0
HOLD_MOST_WAIT_S = 60.0
# A wait this close to the hold's end is its last: the clock's own rounding never adds
# a try of its own.
_HOLD_SLACK_S = 0.001


def _hold(until: float, wait: float) -> tuple[float, bool]:
    """Wait `wait` seconds, capped at `HOLD_MOST_WAIT_S` and shortened to end at `until`:
    the next wait, and whether this was the last (it ended at `until`)."""
    left = until - _clock()
    if left <= min(wait, HOLD_MOST_WAIT_S) + _HOLD_SLACK_S:
        _sleep(max(0.0, left))
        return wait * 2, True
    _sleep(min(wait, HOLD_MOST_WAIT_S))
    return wait * 2, False


# --------------------------------------------------------------------------- tell

def tell(module: str, name: str, key, to, text: str, *, to_live_agents: bool = False,
         to_directors: bool = False, to_queue_owner: bool = False,
         split: bool = False, expires=None,
         interrupt: bool = False, bound_s: float = TELL_BOUND_S, hold_s: float = 0.0,
         retry_reserved: bool = False, keep_days: float = TELL_KEEP_DAYS, fields=None,
         why_nobody: str = "", heads_up: str | None = None, dry_run: bool = False,
         replies_until: float | None = None, held: bool = False, recheck=None) -> Told:
    """Send `text` under `module`'s reserved `name`, once per `key` (`api.tell`), and
    the heads-up its key owes (`heads_up`). `held` sends held mail, and `recheck` runs
    before this call's tries as `retry_told`'s does."""
    head = _key_fields(module, name, key, to, text, to_live_agents=to_live_agents,
                       to_directors=to_directors, to_queue_owner=to_queue_owner,
                       split=split, expires=expires,
                       interrupt=interrupt, bound_s=bound_s, hold_s=hold_s,
                       retry_reserved=retry_reserved, keep_days=keep_days,
                       fields=fields, why_nobody=why_nobody, heads_up=heads_up,
                       replies_until=replies_until, held=held)
    key = as_key(key)
    if dry_run:
        return _dry_run(module, key, head)
    told = _tell_key(module, key, head, hold_s=hold_s, recheck=recheck)
    send_heads_ups(module, key)
    return told


@keyring_pass(reuse_recent=True)
def _tell_key(module: str, key: tuple, head: dict, *, hold_s: float, recheck=None) -> Told:
    """`tell`'s record and tries of `key`, whose `key` line holds `head`, each decided
    after `recheck` when one is given."""
    first = _new_line("key", key, **head)
    with _held(module) as rec:
        gen = rec.generation(key, _clock())
        if gen:
            return _told(module, gen, _clock(), already_told=True)
        rec.write(key, _mark([]), first, durable=True)
    mine, overlay = [first], {}
    until = _epoch(first["at"]) + hold_s
    wait = HOLD_FIRST_WAIT_S
    try:
        _, keyring_blocked = _pass(module, key, mine=mine, overlay=overlay, recheck=recheck)
        last = hold_s <= 0
        while not last and not keyring_blocked and _owed(module, key):
            wait, last = _hold(until, wait)
            # The last wait ended at `until`: decide as of then at least, so a hold that
            # reaches the bound ends what is left (a clock read back a hair early would
            # otherwise try it again).
            _, keyring_blocked = _pass(
                module, key, mine=mine, overlay=overlay, recheck=recheck,
                floor=until if last else None)
    except (OSError, files.LockTimeout):
        pass
    try:
        with _read(module) as view:
            gen = view.lines(key) or mine
    except OSError:
        gen = mine
    return _told(module, gen, _clock(), overlay=overlay)


def _key_fields(module, name, key, to, text, *, to_live_agents, to_directors,
                to_queue_owner, split, expires, interrupt, bound_s, hold_s,
                retry_reserved, keep_days, fields, why_nobody, heads_up=None,
                replies_until=None, held=False) -> dict:
    """The `key` line's fields, or `ValueError` for an argument `tell` refuses."""
    check_module(module)
    as_key(key)
    if not isinstance(name, str) or not name:
        raise ValueError("name must be a send-only name")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("text must be the message's text")
    if to is None:
        named = []
    else:
        raw = to.split(",") if isinstance(to, str) else [str(each) for each in to]
        named = [each.strip() for each in raw if each.strip()]
    if not named and not to_live_agents and not to_directors and not to_queue_owner:
        raise ValueError("tell needs `to`, `to_live_agents`, `to_directors` or "
                         "`to_queue_owner` to name someone")
    if expires is not None:
        from .sending import expiry_seconds

        expiry_seconds(expires)               # a bad duration raises ValueError
    for label, value in (("bound_s", bound_s), ("hold_s", hold_s),
                         ("keep_days", keep_days)):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
            raise ValueError(f"{label} must be a number, not {value!r}")
    if bound_s <= 0:
        raise ValueError("bound_s must be more than 0")
    if not 0 <= hold_s <= bound_s:
        raise ValueError("hold_s must be 0 or more and not exceed bound_s")
    if keep_days < 1 or keep_days * _DAY_S < bound_s:
        raise ValueError("keep_days must be at least 1 and at least bound_s")
    if fields is None:
        fields = {}
    if not isinstance(fields, dict):
        raise ValueError("fields must be a JSON object (a dict)")
    try:
        json.dumps(fields)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"fields must be JSON: {exc}") from None
    extra = {}
    if held:
        if interrupt:
            raise ValueError("held mail waits for its recipient's next turn; it can't steer")
        extra["held"] = True
    if replies_until is not None:
        if (isinstance(replies_until, bool) or not isinstance(replies_until, (int, float))
                or not math.isfinite(replies_until)):
            raise ValueError(f"replies_until must be a Unix time, not {replies_until!r}")
        extra["replies_until"] = float(replies_until)
    if heads_up is not None:
        extra["heads_up"] = _subject(heads_up)
        for each in named:
            as_key(as_key(key) + (HEADS_UP, each))   # a heads-up's key must hold too
    return {**extra, "name": name, "text": text, "named": named,
            "to_live_agents": bool(to_live_agents), "to_directors": bool(to_directors),
            "to_queue_owner": bool(to_queue_owner), "split": bool(split),
            "expires": expires, "interrupt": bool(interrupt),
            "bound_s": float(bound_s), "keep_days": keep_days,
            "retry_reserved": bool(retry_reserved), "fields": fields,
            "why_nobody": str(why_nobody or "")}


def _subject(value) -> str:
    """A heads-up's subject: one line of text, or `ValueError`."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("heads_up must be the alert's subject, a line of text")
    if _CONTROL.search(value):
        raise ValueError("heads_up is one line, with no control characters")
    if len(value) > SUBJECT_MAX_CHARS:
        raise ValueError(f"heads_up holds at most {SUBJECT_MAX_CHARS} characters")
    return value.strip()


# --------------------------------------------------------------------------- heads-ups

def heads_up_text(module: str, recipient: str, subject: str, delivery: str,
                  sent_at: datetime) -> str:
    """The heads-up's words: who hasn't read which module's alert, about what, sent
    when, and why comms holds it (from its `delivery`)."""
    from moxi import times

    from . import config

    if delivery == "unbound":
        why = f"no session holds {recipient}"
    elif delivery == "waiting" and isinstance(recipient, str) \
            and recipient in config.load().connector.name_set:
        why = f"the {recipient} chat can't be woken"
    elif delivery == "waiting":
        why = f"{recipient}'s session has no endpoint yet"
    else:
        why = f"{recipient}'s session is cold"
    return (f"{recipient} has a {module} alert it hasn't read ({subject}), sent "
            f"{times.clock(sent_at.timestamp())}; comms holds it because {why}.")


def _heads_up_name() -> str:
    """Whom a heads-up goes to: `[policy] heads_up_to`, else the queue owner, qualified;
    empty when neither is set."""
    from . import config

    policy = config.load().policy
    return policy.heads_up_to or policy.queue_owner


def _owed_heads_ups(key: tuple, gen: list, gens, now: float) -> list:
    """`(recipient, delivery, sent at)` for each heads-up `key` owes and has no key of its
    own yet in `gens` (the fold's keys): none for a key told with no subject, past its
    bound, or not yet resolved."""
    fold = _fold_lines(gen)
    if not isinstance(fold.head.get("heads_up"), str) or fold.sends is None:
        return []
    named = {}
    for name in fold.head.get("named") or ():
        named.setdefault(_as_comms_reads(str(name)), str(name))
    owed = []
    for one in fold.sends:
        if _past_bound(fold, now, one):
            continue
        posted = next((each for each in reversed(one.tries)
                       if (each["outcome"] or {}).get("outcome") == "sent"), None)
        deliveries = None if posted is None else posted["outcome"].get("deliveries")
        if not isinstance(deliveries, dict):
            continue
        for qualified, word in deliveries.items():
            name = named.get(qualified)
            if (name is None or word not in HEADS_UP_DELIVERIES
                    or any(each[0] == name for each in owed)):
                continue
            if key + (HEADS_UP, name) in gens:
                continue
            owed.append((name, word, datetime.fromtimestamp(posted["at"], UTC)))
    return owed


def send_heads_ups(module: str, key) -> tuple[Told, ...]:
    """Send each heads-up `key` owes (the heads-up rule above), as a key of its own: the
    records of those it told now. A record that can't be read, a config comms can't
    load, and a heads-up `tell` refuses send nothing; the next `retry_told` tries
    again."""
    key = as_key(key)
    now = _clock()
    try:
        with _read(module) as view:
            summary = view.summary(key)
            if summary is None or now >= summary.keep_end:
                return ()
            gen = view.lines(key)
            owed = _owed_heads_ups(key, gen, view, now)
    except OSError:
        return ()
    if not owed:
        return ()
    try:
        to = _heads_up_name()
    except Exception:  # noqa: BLE001  (a config comms can't load sends none)
        return ()
    if not to:
        return ()
    fold = _fold_lines(gen)
    reached = {_as_comms_reads(name) for one in fold.sends or () for name in one.to}
    if _as_comms_reads(to) in reached:
        return ()
    head = fold.head
    out = []
    for name, word, sent_at in owed:
        if _as_comms_reads(name) == _as_comms_reads(to):
            continue
        text = heads_up_text(module, name, str(head["heads_up"]), word, sent_at)
        try:
            fields = _key_fields(module, str(head.get("name")), key + (HEADS_UP, name),
                                 [to], text, to_live_agents=False, to_directors=False,
                                 to_queue_owner=False, split=False, expires=None,
                                 interrupt=False, bound_s=TELL_BOUND_S, hold_s=0.0,
                                 retry_reserved=bool(head.get("retry_reserved")),
                                 keep_days=TELL_KEEP_DAYS, fields={}, why_nobody="")
            told = _tell_key(module, key + (HEADS_UP, name),
                             {**fields, "heads_up_of": name}, hold_s=0.0)
        except (ValueError, OSError, files.LockTimeout):
            continue
        if not told.already_told:
            out.append(told)
    return tuple(out)


# --------------------------------------------------------------------------- retry_told

@keyring_pass()
def retry_told(module: str, *, prefix=None, recheck=None, hold_s: float = 0.0
               ) -> tuple[Told, ...]:
    """Try again every send of `module` still owed a try, and end those past their
    bound; with `prefix`, only the keys it selects (`api.retry_told`); then send each
    heads-up those keys owe. A heads-up's own key is tried with no `recheck`. The
    records it touched, in the record's order, heads-ups' own keys left out."""
    check_module(module)
    lead = None if prefix is None else as_prefix(prefix)
    if isinstance(hold_s, bool) or not isinstance(hold_s, (int, float)) or hold_s < 0:
        raise ValueError("hold_s must be 0 or more")
    until = _clock() + hold_s
    wait, last = HOLD_FIRST_WAIT_S, False
    touched: list = []
    while True:
        now = _clock()
        with _read(module) as view:
            # A settled key owes no step (`_settled`): only the others are read.
            owed = []
            for key in view.keys():
                summary = view.summary(key)
                if ((lead is None or selects(lead, key)) and not summary.settled
                        and now < summary.keep_end
                        and _next_step(_fold_lines(view.lines(key)), now, [],
                                       set()) is not None):
                    owed.append((key, summary.of_heads_up))
        keyring_blocked = False
        for key, of_heads_up in owed:
            own = None if of_heads_up else recheck
            wrote, blocked = _pass(module, key, mine=[], overlay={}, recheck=own)
            keyring_blocked |= blocked
            if wrote and key not in touched:
                touched.append(key)
        if hold_s <= 0 or not owed or last or keyring_blocked:
            break
        wait, last = _hold(until, wait)
    now = _clock()
    with _read(module) as view:
        # Only a kept key with a subject, inside its bound, can owe a heads-up, so no
        # other key's lines are read; `send_heads_ups` reads again.
        due = [key for key in view.keys()
               if (lead is None or selects(lead, key)) and view.summary(key).heads_up
               and now < view.summary(key).keep_end and now < view.summary(key).bound_end
               and _owed_heads_ups(key, view.lines(key), view, now)]
    for key in due:
        send_heads_ups(module, key)
    with _read(module) as view:
        return tuple(_told(module, view.lines(key), now) for key in view.keys()
                     if key in touched and not view.summary(key).of_heads_up)


# --------------------------------------------------------------------------- the dry run

def _check_as(module: str, name: str, to: list, text: str, *, expires, interrupt: bool,
              replies_until: float | None = None, held: bool = False):
    """comms' own check of one send under `module`'s reserved `name`, stopping before the
    post (the path `moxi comms send --check` runs)."""
    from . import api

    return api._send_only("tell", module, name, to, text, expires=expires,
                          interrupt=interrupt, timeout_s=30.0,
                          replies_until=replies_until, check=True, held=held)


@keyring_pass()
def _dry_run(module: str, key: tuple, head: dict) -> Told:
    """What `tell` would do, with no lock and nothing written to the record: a kept key's
    record, or the recipients and comms' check of each send, in state `would-send`."""
    from .client import DaemonOffline

    now = _clock()
    try:
        with _read(module) as view:
            gen = view.lines(key)
    except OSError:
        gen = None
    if gen and _kept(gen, now):
        return _told(module, gen, now, already_told=True)
    why, sends = "", []
    try:
        owner, names = _recipients(head)
    except DaemonOffline as exc:
        owner, names, why = "", None, f"unread (offline: {_words(exc)})"
    except Exception as exc:  # noqa: BLE001  (a read that fails is said)
        owner, names, why = "", None, f"unread (error: {_words(exc)})"
    if names is not None:
        groups, owner_sends = _send_groups(head, owner, names)
        if not groups:
            why = head["why_nobody"] or "no recipient resolved"
        for index, group in enumerate(groups):
            sends.append(_checked(module, head, group, owner=index in owner_sends))
    return Told(key=key, module=module, name=head["name"], text=head["text"],
                first_at=datetime.fromtimestamp(now, UTC), bound_s=head["bound_s"],
                keep_days=head["keep_days"], fields=dict(head["fields"]),
                sends=tuple(sends), state="would-send", why=why)


def _checked(module: str, head: dict, group: list, *, owner: bool = False) -> Send:
    """One send as comms' check of it says."""
    try:
        result = _check_as(module, head["name"], group, head["text"],
                           expires="never" if owner else head["expires"],
                           interrupt=head["interrupt"], **_marked(None if owner else head),
                           **({"held": True} if head.get("held") is True else {}))
    except Exception as exc:  # noqa: BLE001  (a check that raises is said)
        return Send(to=tuple(group), state="error", why=_words(exc))
    refusal = getattr(result, "refusal", None)
    word = str(result.outcome)
    if word == "would-send":
        state = "would-send"
    elif word in RETRIED or getattr(refusal, "code", None) in KEYRING_CODES:
        state = "trying"
    elif word in _REFUSED_OUTCOMES:
        state = "refused"
    else:
        state = "error"
    return Send(to=tuple(group), state=state, code=getattr(refusal, "code", None),
                why=str(getattr(refusal, "text", "") or ""))


# --------------------------------------------------------------------------- words

def _when(at: datetime) -> str:
    from moxi import times

    return times.moment(at.timestamp(), show_seconds=True)


def _told_lines(told: Told) -> tuple[str, ...]:
    words = key_words(told.key)
    if told.state == "would-send" and not told.already_told:
        out = [f"would tell {words} under {told.name} (dry run: nothing sent or recorded)"]
        if not told.sends:
            out.append(f"  to: {told.why or 'nobody'}")
        for one in told.sends:
            names = ", ".join(one.to)
            if one.state == "would-send":
                out.append(f"  to {names}: would send")
            elif one.state == "refused":
                out.append(f"  to {names}: refused {one.code}: {one.why}")
            else:
                said = one.code or one.state
                out.append(f"  to {names}: {said}: {one.why}" if one.why
                           else f"  to {names}: {said}")
        out.append(f"  text: {told.text}")
        return tuple(out)
    lead = "already told" if told.already_told else "told"
    parts = []
    until = _when(datetime.fromtimestamp(told.first_at.timestamp() + told.bound_s, UTC))
    if not told.sends:
        parts.append(f"{told.state}: {told.why}" if told.why else told.state)
    for one in told.sends:
        names = ", ".join(one.to)
        if one.state == "sent":
            parts.append(f"sent to {names}")
        elif one.state == "trying":
            reason = one.code or one.why or "not yet tried"
            parts.append(f"trying {names} ({reason}, until {until})")
        elif one.state == "refused":
            parts.append(f"refused for {names} ({one.code}: {one.why})")
        else:
            parts.append(f"{one.state} for {names} ({one.why})" if one.why
                         else f"{one.state} for {names}")
    return (f"{lead} {words} at {_when(told.first_at)}: {'; '.join(parts)}",)


# --------------------------------------------------------------------------- the doctor

#: The window the doctor's `told` rows count over, in seconds.
DOCTOR_WINDOW_S = 24 * 3600.0
#: The words for a `told` row's waiting sends, by the newest outcome; `{module}` is
#: the record's module.
WAITING_FIXES = {
    "cache-unread": "Check the cache rows in the doctor report for the recipient's "
                    "cache error",
    NAME_RESERVED: "Run {module} outside an agent session so it can retry",
    "no-try": "Wait for {module}'s next call to resume sending",
}


def doctor_rows(env=None, *, restart=None) -> list:
    """One `told: <module>` row per module with a record file, read from the record
    alone: `ok` (what was told in `DOCTOR_WINDOW_S`, all posted), `warn` (sends waiting,
    sends past their bound that no call ended, sends ended without a post in the window)
    or `fail` (the file can't be read). An `offline` wait's remedy is the daemon
    restart in parts (`checks.restart_parts`); a given `restart()`'s text stands in
    for it as words."""
    told_dir = paths.told_dir(env)
    try:
        found = sorted(told_dir.glob("*.jsonl"))
    except OSError:
        found = []
    rows = []
    for path in found:
        module = path.stem
        try:
            check_module(module)
        except ValueError:
            continue
        rows.append(_module_row(module, path, env, restart))
    return rows


def _module_row(module: str, path: Path, env, restart):
    from moxi.doctor import Row
    from moxi.terminal import pasted_line

    from .release import MODULE as COMMS

    name = f"told: {module}"
    try:
        records = files.read_records(path)
    except OSError as exc:
        return Row(COMMS, name, "fail", f"{path} can't be read: {_words(exc)}",
                   problem="Comms could not read a module's record of told messages",
                   fix_words=f"Check that {path} is readable by this account")
    now = _clock()
    waiting: dict = {}          # reason -> [count, since]
    lapsed: list = []           # times since which nothing was tried
    ended: list = []            # (at, state, code, why, sender name)
    posted = 0
    for gen in _generations(records).values():
        if not _kept(gen, now):
            continue
        fold = _fold_lines(gen)
        sender = str(fold.head.get("name") or "")
        if fold.sends is None:
            units = [(fold.recipient_tries, fold.recipient_end, fold.first, None)]
        else:
            resolved_at = _epoch(fold.resolved["at"])
            units = [(one.tries, one.ended, resolved_at, one) for one in fold.sends]
        all_sent = fold.sends is not None and bool(fold.sends)
        for tries, end, since, one in units:
            kind, at, detail = _unit(fold, tries, end, since, one, now)
            all_sent = all_sent and kind == "posted"
            if kind == "waiting":
                count = waiting.setdefault(detail[0], [0, at])
                count[0] += 1
                count[1] = min(count[1], at)
            elif kind == "lapsed":
                lapsed.append(at)
            elif kind == "ended" and now - at < DOCTOR_WINDOW_S:
                ended.append((at, *detail, sender))
        if all_sent and now - fold.first < DOCTOR_WINDOW_S:
            posted += 1
    problems, details, fixes = [], [], []
    if waiting:
        problems.append("messages are waiting")
    for reason, (count, since) in sorted(waiting.items()):
        details.append(f"{count} send(s) waiting since {_at_words(since)} ({reason})")
        if reason == "offline":
            fix = _restart_parts(restart)
        else:
            words = WAITING_FIXES.get(reason, "").format(module=module)
            fix = (words, None) if words else None
        if fix and fix not in fixes:
            fixes.append(fix)
    if lapsed:
        problems.append("the module let sends pass their deadline")
        details.append(f"{module} has not tried again since {_at_words(max(lapsed))}; "
                       f"{len(lapsed)} send(s) unsent")
        fixes.append((f"Check that {module}'s timer or service runs", None))
    if ended:
        problems.append("sends ended with no post recorded")
        ended.sort()
        by_state = _counts(each[1] for each in ended)
        by_code = _counts(each[2] for each in ended if each[2])
        newest = ended[-1]
        said = f"{len(ended)} ended without a post in 24 h: {by_state}"
        if by_code:
            said += f"; codes: {by_code}"
        details.append(f"{said}; newest: {newest[3] or newest[1]}")
        for _at, _state, code, _why, sender in ended:
            fix = ((f"Renew the token for {sender}",
                    ["moxi", "comms", "reserved", "renew", sender])
                   if code == "credential" and sender else
                   (f"Check the reservation for {sender} and reinstall {module} "
                    "if the reservation is missing", None)
                   if code == "not-reserved" and sender else None)
            if fix and fix not in fixes:
                fixes.append(fix)
    if details:
        problem = problems[0]
        if len(problems) > 1:
            problem = f"{', '.join(problems[:-1])} and {problems[-1]}"
        command = None
        steps = []
        for words, argv in fixes:
            if argv is not None:
                if command is None:
                    command = argv
                else:
                    words = f"{words} by running {pasted_line(argv)}"
            steps.append(words)
        return Row(COMMS, name, "warn", "; ".join(details),
                   problem=problem.capitalize(),
                   fix_words=". ".join(steps) or "Review the send details",
                   fix_command=command)
    if posted:
        return Row(COMMS, name, "ok", f"{posted} told in 24 h, all posted")
    return Row(COMMS, name, "ok", "nothing told in 24 h")


def _unit(fold: _Fold, tries: list, end, since: float, one, now: float):
    """What the doctor reads of one send (or the recipients' read): `posted`,
    `waiting` (with its reason), `lapsed`, `ended` (state, code, why) or `busy`, and
    the time it counts from."""
    if end is not None:
        last = (tries[-1]["outcome"] or {}) if tries else {}
        return "ended", _epoch(end["at"]), ("unsent", last.get("code"),
                                            str(end.get("why") or ""))
    if not tries:
        if now - since < SENDING_S:
            return "busy", since, None
        if _past_bound(fold, now, one):
            return "lapsed", since, None
        return "waiting", since, ("no-try",)
    last = tries[-1]
    outcome = last["outcome"]
    if outcome is None:
        if now - last["at"] < SENDING_S:
            return "busy", last["at"], None
        if one is None:             # a recipients' read: resumed by the next call
            if _past_bound(fold, now):
                return "lapsed", last["at"], None
            return "waiting", last["at"], ("no-try",)
        return "ended", last["at"], ("unknown", None,
                                     f"try {last['n']} has no outcome recorded")
    at = _epoch(outcome["at"])
    word, code = outcome.get("outcome"), outcome.get("code")
    if word == "sent":
        return "posted", at, None
    if (word in RETRIED) if one is None else _retried(fold, outcome):
        if _past_bound(fold, now, one):
            return "lapsed", at, None
        reason = (code if code in KEYRING_CODES else
                  NAME_RESERVED if word in _REFUSED_OUTCOMES else word)
        return "waiting", at, (reason,)
    state = ("unknown" if word == "unknown" else "refused" if word in _REFUSED_OUTCOMES
             else "error")
    return "ended", at, (state, code, str(outcome.get("why") or ""))


def _counts(values) -> str:
    counted: dict = {}
    for value in values:
        counted[value] = counted.get(value, 0) + 1
    return ", ".join(f"{count} {value}" for value, count in sorted(counted.items()))


def _at_words(when: float) -> str:
    return _when(datetime.fromtimestamp(when, UTC))


def _restart_parts(restart) -> tuple[str, list[str] | None]:
    """An `offline` wait's remedy in parts: `checks.restart_parts` by default, and a
    given `restart()`'s text as words, since a caller that hands the text on can't say
    which single command it names."""
    if restart is None:
        from . import checks

        return checks.restart_parts()
    text = restart()
    return text[0].upper() + text[1:], None
