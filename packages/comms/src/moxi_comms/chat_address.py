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
* the ring's delivery state: `messages`, `floor`, `attempt`, `seq`, `fails`,
  `next_ring_at` and `last_at`.

Every change is one write: the file is read, changed and replaced whole under its lock
file, the file's name plus `.lock` (`moxi.files.update`), so two processes never
interleave one. Nothing holds the lock for longer than that read and write.

`record_session` is what startup's hand-off calls (`on_chat_session`). It writes only the
address fields; the ring state stays as it was, an open attempt included. The newest call
wins: an id for the same session (the text after the first `_` matches, so the `session_`
and `cse_` forms of one session are the same session) refreshes `at`, keeps the form
given and clears `stale`; an id for another session also sets `changed_at`. When the file
holds another identity's address, the call writes this identity's in its place.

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
#: The address fields startup writes; every other field is the ring's.
ADDRESS_FIELDS = ("identity", "session", "at", "changed_at", "stale")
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


def with_session(old: dict | None, identity: str, session: str, now: float) -> dict:
    """The fields after startup gives `identity`'s chat the id `session` at `now`: the
    address fields change, the ring state is kept as it was."""
    doc = dict(RING_DEFAULTS)
    doc["messages"] = {}
    if old is not None:
        doc.update({k: v for k, v in old.items() if k not in ADDRESS_FIELDS})
    at = stamp(now)
    same = (old is not None and old.get("identity") == identity
            and same_session(old.get("session"), session))
    doc.update(identity=identity, session=session, at=at, stale=None,
               changed_at=old.get("changed_at", at) if same else at)
    return doc


def record_session(identity: str, session: str, *, names: Sequence[str], env=None,
                   clock: Callable[[], float] = time.time) -> None:
    """Keep `session` as `identity`'s chat address, `identity` one of `names`: one write
    under that name's file's lock."""
    update(lambda old: with_session(old, identity, session, clock()), name=identity,
           names=names, env=env)
    log.info("chat address: recorded for %s", identity)


def status_rows(identity: str, *, names: Sequence[str],
                env=None) -> list[tuple[str, str, str]]:
    """The address row for `identity`, one of `names`: whether one is recorded for it,
    when, when it last changed, and whether it is stale. Never the id. The first name's
    row is `chat address`; every other name's row carries its name."""
    label = "chat address" if identity == names[0] else f"chat address: {identity}"
    doc = read(name=identity, names=names, env=env)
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
    return [(label, "ok", text)]


__all__ = ["ADDRESS_FIELDS", "ADDRESSES_DIR", "FILE", "NotListed", "RING_DEFAULTS",
           "SESSION_ID", "TAIL_MIN_CHARS", "address_path", "form", "hide_session",
           "parse", "read", "record_session", "same_session", "stamp", "status_rows",
           "update", "with_session"]
