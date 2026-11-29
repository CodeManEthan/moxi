"""comms' teller: a module's message sent under the send-only name reserved for that
module, once per key the caller gives, each try recorded, tried again while comms can't
be reached (`api.tell`, `api.retry_told`, `api.told_records`).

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
| `key` | `name`, `text`, `named`, `to_live_agents`, `to_directors`, `split`, `expires`, `interrupt`, `bound_s`, `keep_days`, `retry_reserved`, `fields`, `why_nobody` |
| `resolved` | `sends`: a list of name lists, one per send |
| `try` | `send` (its index; null for the recipients' own read), `n`, `pid`, `fields` when a recheck changed them |
| `outcome` | `send`, `n`, `outcome`, `code`, `why`, `message_id`, `deliveries` |
| `ended` | `send`, `state` (`unsent`), `why` |

A key's lines from its newest `key` line on fold into one `Told`. A torn last line and a
line that is not a JSON object are skipped, and a line of an unknown `v` or `kind` is
left out of the fold. A key is kept for its `keep_days` after its last line; after that it
reads as never told. A write under the lock that finds the file's first key past its keep
rewrites the file without every key past its keep; a rewrite that fails leaves the file as
it was and is tried at the next write.

**The write rule.** Every line written for a key that already has lines, except the
outcome of the writer's own try, is written under the lock and only if the key's newest
line is still the line the writer read (`_Held.write`); otherwise the writer writes
nothing, reads again and decides again. A key's first line, its `key` line, is written
only after a read under the same lock finds no lines for it.
"""

from __future__ import annotations

import json
import os
import threading
import time
import unicodedata
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from moxi import files

from . import paths
from .scoping import NAME_RE

#: How long after a key's first line a send comms couldn't take is tried again, seconds.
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

#: The version of the record's lines this comms writes and reads.
LINE_VERSION = 1
_KINDS = ("key", "resolved", "try", "outcome", "ended")
_DAY_S = 86400.0
_REFUSED_OUTCOMES = ("refused", "blocked")

# The clock and the wait every call reads, here so a test can move them.
_clock = time.time
_sleep = time.sleep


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
        if any(unicodedata.category(ch) == "Cc" for ch in segment):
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
    the last try's refusal code (kept when the send ends `unsent`), and why."""

    to: tuple[str, ...]
    state: str
    tries: tuple[Try, ...] = ()
    message_id: str | None = None
    deliveries: dict = field(default_factory=dict)
    code: str | None = None
    why: str = ""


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


def _readable(line) -> bool:
    """Whether the fold reads `line`: this version, a known kind, a key, a time."""
    return (line.get("v") == LINE_VERSION and line.get("kind") in _KINDS
            and _line_key(line) is not None and _epoch(line.get("at")) is not None)


def _generations(records: list) -> dict:
    """key -> its lines from its newest readable `key` line on, ordered by that line's
    place in the file (newest key last). Lines before a key's first `key` line, and lines
    the fold doesn't read, are left out."""
    gens: dict = {}
    for line in records:
        if not _readable(line):
            continue
        key = _line_key(line)
        if line["kind"] == "key":
            gens.pop(key, None)
            gens[key] = [line]
        elif key in gens:
            gens[key].append(line)
    return gens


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
    resolved: dict | None = None


def _fold_lines(gen: list) -> _Fold:
    head = gen[0]
    fields = head.get("fields") if isinstance(head.get("fields"), dict) else {}
    fold = _Fold(head=head, first=_epoch(head["at"]),
                 bound_s=_number(head.get("bound_s"), TELL_BOUND_S),
                 retry_reserved=head.get("retry_reserved") is True, fields=dict(fields),
                 recipients_newest=head)
    for line in gen[1:]:
        kind, index = line["kind"], line.get("send")
        if kind == "resolved":
            if fold.sends is None and isinstance(line.get("sends"), list):
                fold.resolved = line
                fold.sends = [_SendFold(to=tuple(str(name) for name in names), newest=line)
                              for names in line["sends"] if isinstance(names, list)]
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
    word = outcome.get("outcome")
    if word in RETRIED:
        return True
    return (fold.retry_reserved and word in _REFUSED_OUTCOMES
            and outcome.get("code") == NAME_RESERVED)


def _past_bound(fold: _Fold, now: float) -> bool:
    return now >= fold.first + fold.bound_s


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
        if _past_bound(fold, now):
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


def _told(module: str, gen: list, now: float, *, already_told: bool = False) -> Told:
    """A key's lines folded into its `Told` at `now`."""
    fold = _fold_lines(gen)
    head = fold.head
    sends: list[Send] = []
    if fold.sends is None:
        state, why = _recipients_state(fold, now)
    else:
        for one in fold.sends:
            send_state, send_why, code = _send_state(fold, one, now)
            posted = next((each["outcome"] for each in reversed(one.tries)
                           if (each["outcome"] or {}).get("outcome") == "sent"), None)
            deliveries = (posted or {}).get("deliveries")
            sends.append(Send(
                to=one.to, state=send_state,
                tries=tuple(_try_record(each) for each in one.tries),
                message_id=(posted or {}).get("message_id"),
                deliveries=dict(deliveries) if isinstance(deliveries, dict) else {},
                code=code, why=send_why))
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
                text=str(head.get("text") or ""),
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


def _read(module: str, env=None) -> list:
    """Every line of `module`'s record (`OSError` when it can't be read)."""
    return files.read_records(record_path(module, env))


def told_records(module: str, *, key=None, prefix=None, env=None) -> tuple[Told, ...]:
    """The keys of `module`'s record still kept, newest key last: one whole `key`, or
    the keys `prefix` selects, or all. Writes nothing and asks no daemon; raises
    `OSError` when the record can't be read."""
    check_module(module)
    wanted = None if key is None else as_key(key)
    lead = None if prefix is None else as_prefix(prefix)
    now = _clock()
    out = []
    for each, gen in _generations(_read(module, env)).items():
        if wanted is not None and each != wanted:
            continue
        if lead is not None and not selects(lead, each):
            continue
        if _kept(gen, now):
            out.append(_told(module, gen, now))
    return tuple(out)


_gates: dict[str, threading.Lock] = {}
_gates_guard = threading.Lock()


@contextmanager
def _held(module: str, *, env=None) -> Iterator[_Held]:
    """`module`'s record under its lock, read once on entry: this process's threads
    queue on a gate of their own first, so only another process makes it wait, for
    `LOCK_WAIT_S` before `moxi.files.LockTimeout`."""
    lock_path = _lock_path(module, env)
    with _gates_guard:
        gate = _gates.setdefault(os.path.abspath(lock_path), threading.Lock())
    with gate:
        with files.lock(lock_path, timeout_s=LOCK_WAIT_S):
            yield _Held(module, record_path(module, env), _read(module, env))


class _Held:
    """The record under its lock: what it held when read, and the lines written since."""

    def __init__(self, module: str, path: Path, records: list):
        self.module = module
        self.path = path
        self.records = records
        self.pruned = False

    def generation(self, key: tuple, now: float) -> list:
        """`key`'s lines, or none when it has none or is past its keep."""
        gen = _generations(self.records).get(key)
        return gen if gen and _kept(gen, now) else []

    def write(self, key: tuple, seen: tuple, line: dict, *, durable: bool = False) -> bool:
        """Write `line` for `key` only when the key's newest line is still the one its
        writer read, `seen` (`_mark` of what it read): the write rule. Whether it wrote."""
        if _mark(self.generation(key, _clock())) != seen:
            return False
        self.append(line, durable=durable)
        return True

    def append(self, line: dict, *, durable: bool = False) -> None:
        """Write `line` with no rule: a try's own outcome. Prunes first, once per hold."""
        self._prune()
        files.append_record(self.path, line, max_bytes=None, durable=durable)
        self.records.append(line)

    def _prune(self) -> None:
        """When the file's first key is past its keep, rewrite the file without every
        key past its keep. A line the fold doesn't read stays with its key's kept lines."""
        if self.pruned:
            return
        self.pruned = True
        now = _clock()
        starts: dict = {}               # key -> the place of its newest readable key line
        for place, each in enumerate(self.records):
            if _readable(each) and each["kind"] == "key":
                starts[_line_key(each)] = place
        gens = _generations(self.records)
        first = next((place for place, each in enumerate(self.records)
                      if _readable(each)), None)
        if first is None:
            return
        first_key = _line_key(self.records[first])
        if starts.get(first_key) == first and _kept(gens[first_key], now):
            return
        kept = {each for each, gen in gens.items() if _kept(gen, now)}
        keep = [each for place, each in enumerate(self.records)
                if _line_key(each) in kept and place >= starts[_line_key(each)]]
        text = "".join(json.dumps(each, separators=(",", ":"), ensure_ascii=False) + "\n"
                       for each in keep)
        try:
            files.atomic_write(self.path, text)
        except OSError:
            return
        self.records = keep


def _mark(gen: list) -> tuple:
    """What a writer read of a key, for the write rule: how many lines, and the newest."""
    return (len(gen), gen[-1] if gen else None)


def _new_line(kind: str, key: tuple, **fields) -> dict:
    """A record line of `kind` for `key`, stamped now."""
    return {"v": LINE_VERSION, "kind": kind, "key": list(key), "at": _stamp(_clock()),
            **fields}
