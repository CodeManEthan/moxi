"""The chat's address: the Claude Code session id a chat in the Claude apps gave the
connector's `startup` tool, kept as where a comms connector name's chat can be reached.

Each name the connector acts for has its own file in comms' state folder
(`paths.state_dir()`). Every read and write here takes the name and `names`, the names
the caller acts for, as it read them (`ConnectorConfig.names`, `[connector] identity`
first); nothing here reads the config. The first name's file is `chat-address.json`;
every other listed name's is `chat-addresses/<name>.json`, with its lock beside it. A
name not in `names` has no file: it is refused (`NotListed`) before any file or folder
is opened. A file holds:

* `identity`, the connector identity the address belongs to;
* `session`, the id as startup was given it, in its `session_` or `cse_` form;
* `at`, when startup last gave it, and `changed_at`, when the session last changed (UTC,
  `YYYY-MM-DDTHH:MM:SSZ`);
* `stale`, null, or `{"at": ..., "reason": ...}` once a ring found the session gone;
* the wake state's fields, `WAKE_FIELDS` (below);
* the ring's delivery state: `messages`, `floor`, `attempt`, `seq`, `fails`,
  `next_ring_at` and `last_at`.

Every change is one write: the file is read, changed and replaced whole under its lock
file, the file's name plus `.lock` (`moxi.files.update`), so two processes never
interleave one. Nothing holds the lock for longer than that read and write.

**Whether the chat can be woken** is one word, `wake_state`, which the line in comms' own
tools, the sender's word and the alert all read:

* `works`: the last ring to this id was accepted;
* `untried`: startup gave an id no ring has settled yet;
* `failing`: rings end without being accepted, in no way that says the session is gone:
  the first such end for an id that never worked, the third in a row (`BAD_ENDS`) for
  one that has;
* `stale`: the id was refused as archived or not found, and no earlier id was kept;
* `fell-back`: an id that never worked was refused that way, and the kept one is back;
* `missing`: no id is recorded;
* `no-command`: the `claude` command can't be found or started.

`CANT_WAKE` names the four that mean the chat can't be woken. `failing` and `no-command`
end with an accepted ring, `fell-back` with the first accepted ring to the kept id. The
fields behind it: `wake`, the word (`stale` and `missing` are read from `stale` and
`session`; a file without `wake` reads `works`); `worked`, whether a ring to this id was
ever accepted; `accepted`, whether the last one was, as far as this file saw it; `bad`, its
ends in a row that weren't; `lost`, the word to return to when a command that couldn't be
found is found again; `kept`, the id that works, held beside
one that hasn't yet; `refused`, the last id refused as archived or not found; `alert`,
the alert still to be posted; and `alerted`, the kinds of trouble told this time. `ended`
writes how a ring ended, and counts it only when the ring went to the id now recorded or
to the kept one.

`record_session` is what startup's hand-off calls (`on_identified_session`). It writes only the
address fields; the ring state stays as it was, an open attempt included. The newest call
wins: an id for the same session (the text after the first `_` matches, so the `session_`
and `cse_` forms of one session are the same session) refreshes `at`, keeps the form
given and clears `stale`; an id for another session also sets `changed_at`, is `untried`,
and leaves an id that works in `kept`. When the file holds another identity's address, the
call writes this identity's in its place.

It answers what the file then says of the id, one of four words for startup to show
(`startup_word`): `works`, its last ring was accepted; `refused-before`, it is the last id
refused as archived or not found; `no-command`, the `claude` command couldn't be found or
started when last tried, so nothing can ring it; `not-tested`, anything else, an id from a
file without `accepted` included until a ring to it is accepted. Nothing is rung to find
out.

Nothing shows the id: `status_rows` says whether an address is recorded, when, when it
last changed and whether it is stale, never the id itself. A text that may hold an id, a
refusal's reason from the `claude` command, goes through `hide_session` before it is
stored, shown or logged, which puts the id's form (`session_` or `cse_`) in its place.
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Callable, Sequence
from pathlib import Path

from .paths import state_dir

log = logging.getLogger("comms.chat_address")

#: The first name's address file in comms' state folder.
FILE = "chat-address.json"
#: The folder, in comms' state folder, that holds every other listed name's address
#: file.
ADDRESSES_DIR = "chat-addresses"
#: The wake state's fields, with what a first id starts them at.
WAKE_DEFAULTS = {"wake": "untried", "worked": False, "accepted": False, "bad": 0,
                 "lost": None, "kept": None, "refused": None, "alert": None, "alerted": []}
WAKE_FIELDS = tuple(WAKE_DEFAULTS)
#: The address fields startup writes; every other field is the ring's.
ADDRESS_FIELDS = ("identity", "session", "at", "changed_at", "stale", *WAKE_FIELDS)
#: The wake states.
WORKS, UNTRIED, FAILING, STALE = "works", "untried", "failing", "stale"
FELL_BACK, MISSING, NO_COMMAND = "fell-back", "missing", "no-command"
#: What startup says of an id, with `WORKS` and `NO_COMMAND`.
REFUSED_BEFORE, NOT_TESTED = "refused-before", "not-tested"
#: The states in which nothing can wake the chat.
CANT_WAKE = frozenset({FAILING, MISSING, NO_COMMAND, STALE})
#: The states that raise an alert when the address comes to one.
ALERTS = frozenset({FAILING, FELL_BACK, NO_COMMAND, STALE})
#: What each of them is about. An alert of one kind says nothing of another, but two
#: states of one kind ask for the same thing.
ALERT_KINDS = {FAILING: "session", STALE: "session", FELL_BACK: "other chat",
               NO_COMMAND: "command"}
#: How a ring may end, for `ended`: accepted; refused as archived or not found; any other
#: end of a `claude` that ran; and a `claude` that couldn't be started.
ENDS = (ACCEPTED, GONE, BAD, NO_START) = ("accepted", "gone", "bad", "no-start")
#: Ends in a row, none accepted, after which an id that has worked is failing.
BAD_ENDS = 3
#: The ring state a new file starts with.
RING_DEFAULTS = {"messages": {}, "floor": 0, "attempt": None, "seq": 0, "fails": 0,
                 "next_ring_at": None, "last_at": None}
#: A session id in either form as a text may hold it: `session_` or `cse_`, then at
#: least 8 letters and digits.
SESSION_ID = re.compile(r"(?<![0-9A-Za-z])(session|cse)_[0-9A-Za-z]{8,}", re.IGNORECASE)
#: The fewest characters after the first `_` that `hide_session` looks for on their own.
TAIL_MIN_CHARS = 8


class NotListed(ValueError):
    """A name that isn't in the `names` a read or write was given: it has no file."""

    def __init__(self, name: str):
        super().__init__(f"{name} isn't a name comms' connector acts for")
        self.name = name


def address_path(*, name: str, names: Sequence[str], env=None) -> Path:
    """The address file of `name`, one of `names`: the first name's
    `STATE/comms/chat-address.json`, any other's `STATE/comms/chat-addresses/<name>.json`.
    Raises `NotListed` for a name not in `names`."""
    if name not in names:
        raise NotListed(name)
    if name == names[0]:
        return state_dir(env) / FILE
    return state_dir(env) / ADDRESSES_DIR / f"{name}.json"


def stamp(t: float) -> str:
    """A time as the file writes it: UTC to the second."""
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


def form(session: str | None) -> str:
    """A session id's form, for the log and in place of the id: `session_` or `cse_`,
    never the id."""
    return (session or "").partition("_")[0] + "_" if session else "none"


def hide_session(text: str | None, session: str | None = None) -> str | None:
    """`text` with each session id in it replaced by its form, and, when `session` is
    given, each copy of the text after its first `_` replaced by its form too."""
    if not text:
        return text
    out = SESSION_ID.sub(lambda m: form(m.group(0)), text)
    tail = (session or "").partition("_")[2]
    if len(tail) >= TAIL_MIN_CHARS:
        out = out.replace(tail, form(session))
    return out


def same_session(a: str | None, b: str | None) -> bool:
    """True when ids `a` and `b` name one session: the text after their first `_` is the
    same, so the two forms of one session match."""
    if not a or not b:
        return False
    return a.partition("_")[2] == b.partition("_")[2]


def parse(data: bytes | None) -> dict | None:
    """The file's bytes as its fields, or None when they are missing or aren't a JSON
    object."""
    if data is None:
        return None
    try:
        doc = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    return doc if isinstance(doc, dict) else None


def read(*, name: str, names: Sequence[str], env=None) -> dict | None:
    """`name`'s file's fields, or None when it is missing or unreadable. Takes no lock:
    every write replaces the file whole, so a read sees one whole version. Raises
    `NotListed` for a name not in `names`."""
    path = address_path(name=name, names=names, env=env)
    try:
        return parse(path.read_bytes())
    except OSError:
        return None


def dumps(doc: dict) -> bytes:
    return (json.dumps(doc, indent=2, sort_keys=True) + "\n").encode("utf-8")


class _Unchanged(Exception):
    """`fn` of `update` returned None: leave the file as it is."""


def update(fn: Callable[[dict | None], dict | None], *, name: str, names: Sequence[str],
           env=None) -> dict | None:
    """Change `name`'s file in one write under its lock: `fn` gets the fields (None when
    the file is missing or unreadable) and returns the new ones. Returns what was
    written. When `fn` returns None, nothing is written and None is returned: `fn` read
    the file under its lock and changed nothing. Raises `NotListed`, with no file or
    folder made, for a name not in `names`."""
    from moxi import files

    path = address_path(name=name, names=names, env=env)
    path.parent.mkdir(parents=True, exist_ok=True)
    written: dict = {}

    def change(data: bytes | None) -> bytes:
        old = parse(data)
        new = fn(old)
        if new is None:
            raise _Unchanged
        if data is not None and old is None:
            log.warning("chat address: %s isn't a JSON object; writing it afresh", path)
        written.clear()
        written.update(new)
        return dumps(written)

    try:
        files.update(path, change)
    except _Unchanged:
        return None
    return written


def wake_state(doc: dict | None, identity: str) -> str:
    """The one word for whether `identity`'s chat can be woken (the module's list)."""
    if not doc or doc.get("identity") != identity or not doc.get("session"):
        return MISSING
    if doc.get("stale"):
        return STALE
    word = doc.get("wake")
    return word if word in (UNTRIED, FAILING, FELL_BACK, NO_COMMAND) else WORKS


def _worked(doc: dict) -> bool:
    """Whether a ring to the recorded id was ever accepted; a file from before this field
    says so by not being stale."""
    return bool(doc.get("worked", not doc.get("stale")))


def _become(doc: dict, word: str, now: float) -> None:
    """Put `doc` in state `word`. Each kind of trouble (`ALERT_KINDS`) owes one alert
    until the address works or startup gives a new id. An alert still to be posted when
    the trouble changes says the new one."""
    doc.update(wake=word, lost=None)
    if word == WORKS:
        doc["alerted"] = []
    elif word in ALERTS:
        told, owed = list(doc.get("alerted") or ()), doc.get("alert")
        kind = ALERT_KINDS[word]
        if kind not in told or (owed and owed.get("state") != word):
            doc.update(alerted=told if kind in told else [*told, kind],
                       alert={"state": word, "at": stamp(now),
                              "seq": int(doc.get("seq") or 0)})


def with_session(old: dict | None, identity: str, session: str, now: float) -> dict:
    """The fields after startup gives `identity`'s chat the id `session` at `now`: the
    address fields change, the ring state is kept as it was.

    The id of another session is untried, and an id that works is kept beside it. The
    recorded id given again is untried too when it was failing or stale; one that works
    still does, and one that came back (`fell-back`) is now the chat's own. Giving an id
    changes nothing about a `claude` command that can't run."""
    doc = dict(RING_DEFAULTS)
    doc["messages"] = {}
    doc.update(WAKE_DEFAULTS)
    at = stamp(now)
    if old is not None:
        doc.update({k: v for k, v in old.items() if k not in ADDRESS_FIELDS})
    mine = old is not None and old.get("identity") == identity
    if mine:
        doc.update({k: old[k] for k in WAKE_FIELDS if k in old})
        doc["worked"] = _worked(old)
        stale = old.get("stale")
        if stale and not doc["refused"]:            # a file from before `refused`
            doc["refused"] = {"session": old.get("session"),
                              "at": stale.get("at") if isinstance(stale, dict) else None}
    same = mine and same_session(old.get("session"), session)
    doc.update(identity=identity, session=session, at=at, stale=None,
               changed_at=old.get("changed_at", at) if same else at)
    state = wake_state(old, identity)
    if same:
        if state in (WORKS, FELL_BACK):
            _become(doc, WORKS, now)
        elif state != NO_COMMAND:
            _become(doc, UNTRIED, now)
        return doc
    kept, refused = doc["kept"], doc["refused"]
    if kept and same_session(kept.get("session"), session):
        doc.update(worked=True, accepted=bool(kept.get("accepted")),
                   bad=int(kept.get("bad") or 0), kept=None)
        _become(doc, WORKS, now)
        return doc
    if doc["worked"] and state in (WORKS, FELL_BACK, NO_COMMAND):
        doc["kept"] = {"session": old["session"], "at": old.get("at"),
                       "accepted": bool(doc["accepted"]), "bad": int(doc["bad"] or 0)}
    doc.update(worked=False, accepted=False, bad=0)
    _become(doc, UNTRIED, now)
    if not (refused and same_session(refused.get("session"), session)):
        doc["alerted"] = []
    return doc


def ended(doc: dict, session: str | None, end: str, now: float,
          reason: str | None = None) -> bool:
    """Write into `doc` that a ring to `session` ended as `end` (one of `ENDS`) at `now`;
    `reason` is a refusal's, already without its id. True when the kept id took the place
    of the refused one. A ring to an id startup has since replaced changes nothing, but
    for the kept id, whose own count it moves, or which it drops."""
    gone = {"session": session, "at": stamp(now)}
    if not same_session(doc.get("session"), session):
        kept = doc.get("kept")
        if kept and same_session(kept.get("session"), session):
            bad = int(kept.get("bad") or 0) + 1
            if end == GONE:
                doc.update(kept=None, refused=gone)
            elif end == ACCEPTED:
                doc["kept"] = {**kept, "accepted": True, "bad": 0}
            elif end == BAD:
                doc["kept"] = ({**kept, "accepted": False, "bad": bad} if bad < BAD_ENDS
                               else None)
        return False
    worked, kept, refused = _worked(doc), doc.get("kept"), doc.get("refused")
    if end != NO_START:
        doc["accepted"] = end == ACCEPTED
    if end == ACCEPTED:
        doc.update(worked=True, bad=0, kept=None)
        if refused and same_session(refused.get("session"), session):
            doc["refused"] = None
        _become(doc, WORKS, now)
    elif end == NO_START:
        doc["worked"] = worked
        _become(doc, NO_COMMAND, now)
    elif end == GONE:
        doc["refused"] = gone
        if kept:
            doc.update(session=kept["session"], at=kept.get("at"), changed_at=stamp(now),
                       worked=True, accepted=bool(kept.get("accepted")),
                       bad=int(kept.get("bad") or 0), kept=None)
            _become(doc, FELL_BACK, now)
            return True
        doc.update(worked=worked, stale={"at": stamp(now), "reason": reason})
        _become(doc, STALE, now)
    else:
        doc.update(worked=worked, bad=int(doc.get("bad") or 0) + 1)
        if not worked or doc["bad"] >= BAD_ENDS:
            _become(doc, FAILING, now)
        elif doc.get("wake") == NO_COMMAND:
            _become(doc, WORKS, now)
    return False


def command_seen(doc: dict, identity: str, now: float, *, found: bool) -> bool:
    """Write into `doc` that a look found the `claude` command, or didn't. True when it
    changed the state. A stale or missing address stays so: the chat can repair that."""
    state = wake_state(doc, identity)
    lost = doc.get("lost")
    if found and state == NO_COMMAND and lost:
        _become(doc, lost, now)
        return True
    if found or state in (MISSING, STALE) or (state == NO_COMMAND and lost):
        return False
    _become(doc, NO_COMMAND, now)
    doc["lost"] = state
    return True


def wake_line(identity: str, *, names: Sequence[str], env=None,
              max_chars: int | None = None) -> str | None:
    """The one line an answer to `identity`'s chat ends with while mail can't wake it, and
    how to turn that on again, or None. Never the id. Without the `claude` command there is
    none: the chat can't repair that. A line over `max_chars` shows the start of the
    identity and `…`, so a long name never costs the words. A name with a wake route
    (`wakes`) gets none: it doesn't ring by its address, and the chat can't repair its
    route."""
    from . import wakes

    if identity in wakes.read(env).entries:
        return None
    said = {
        FAILING: "Mail can't wake this chat: the last ring to it failed.",
        FELL_BACK: "Mail may wake another chat, not this one: the session id last given "
                   "was refused as archived or not found.",
        MISSING: "Mail can't wake this chat: no session id is recorded for it.",
        STALE: "Mail can't wake this chat: the session id last given was refused as "
               "archived or not found.",
    }.get(wake_state(read(name=identity, names=names, env=env), identity))
    if said is None:
        return None
    before = f"{said} If your startup identifier is "
    after = (", call startup with this chat's own current session id to turn it on "
             "again.")
    if max_chars is not None and len(before) + len(identity) + len(after) > max_chars:
        identity = identity[:max(0, max_chars - len(before) - len(after) - 1)] + "…"
    return before + identity + after


def startup_word(doc: dict, before: str | None = None) -> str:
    """What `doc`, just written with startup's id, says of that id: `WORKS`,
    `REFUSED_BEFORE`, `NO_COMMAND` or `NOT_TESTED`. `before` is the wake state before
    that write: a new id starts untried, but a command that can't run still can't."""
    if same_session((doc.get("refused") or {}).get("session"), doc.get("session")):
        return REFUSED_BEFORE
    if NO_COMMAND in (before, doc.get("wake")):
        return NO_COMMAND
    if doc.get("wake") == WORKS and doc.get("accepted"):
        return WORKS
    return NOT_TESTED


def record_session(identity: str, session: str, *, names: Sequence[str], env=None,
                   clock: Callable[[], float] = time.time) -> str:
    """Keep `session` as `identity`'s chat address, `identity` one of `names`, in one
    write under that name's file's lock. Returns what that write says of the id
    (`startup_word`)."""
    before = None

    def given(old: dict | None) -> dict:
        nonlocal before
        before = wake_state(old, identity)
        return with_session(old, identity, session, clock())

    doc = update(given, name=identity, names=names, env=env)
    log.info("chat address: recorded for %s", identity)
    return startup_word(doc or {}, before)


def status_rows(identity: str, *, names: Sequence[str],
                env=None) -> list[tuple[str, str, str]]:
    """The address row for `identity`, one of `names`: whether one is recorded for it,
    when, when it last changed, whether it is stale, and what else keeps mail from
    waking the chat; for a name with a wake route, only that it rings by that route.
    Never the id. The first name's row is `chat address`; every other
    name's row carries its name."""
    label = "chat address" if identity == names[0] else f"chat address: {identity}"
    doc = read(name=identity, names=names, env=env)
    from . import wakes

    if identity in wakes.read(env).entries:
        recorded = bool(doc and doc.get("identity") == identity and doc.get("session"))
        return [(label, "ok", f"{'one is' if recorded else 'none is'} recorded for "
                 f"{identity}, which rings by its wake route instead (moxi comms wake "
                 "list)")]
    if doc is None or doc.get("identity") != identity or not doc.get("session"):
        return [(label, "ok",
                 f"none recorded for {identity}: no chat has given startup its session "
                 "id, so nothing rings it")]
    text = f"recorded {doc.get('at')}, last changed {doc.get('changed_at')}"
    stale = doc.get("stale")
    if stale:
        reason = (hide_session(stale.get("reason"), doc.get("session"))
                  if isinstance(stale, dict) else None)
        since = stale.get("at") if isinstance(stale, dict) else None
        return [(label, "warn",
                 f"{text}; stale since {since}" + (f": {reason}" if reason else "")
                 + "; the chat's next startup with its session id records it again")]
    why = {FAILING: "the last ring to it failed, so the chat can't be woken",
           FELL_BACK: "the id last given was refused, so the one before it is back",
           NO_COMMAND: "the claude command can't be found or started, so the chat can't "
                       "be woken"}.get(wake_state(doc, identity))
    return [(label, "warn", f"{text}; {why}") if why else (label, "ok", text)]


__all__ = ["ACCEPTED", "ADDRESSES_DIR", "ADDRESS_FIELDS", "ALERTS", "BAD", "BAD_ENDS",
           "CANT_WAKE", "ENDS", "FAILING", "FELL_BACK", "FILE", "GONE", "MISSING",
           "NOT_TESTED", "NO_COMMAND", "NO_START", "NotListed", "REFUSED_BEFORE",
           "RING_DEFAULTS", "SESSION_ID", "STALE",
           "TAIL_MIN_CHARS", "UNTRIED",
           "WAKE_DEFAULTS", "WAKE_FIELDS", "WORKS", "address_path", "command_seen", "ended",
           "form", "hide_session", "parse", "read", "record_session", "same_session",
           "stamp", "startup_word", "status_rows", "update", "wake_line", "wake_state",
           "with_session"]
