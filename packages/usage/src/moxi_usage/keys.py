"""The token index's request keys: one signed 64-bit integer per request.

A key is the first 8 bytes of BLAKE2b (`digest_size=8`) over `<harness>:<request_id>`,
read big-endian as a signed 64-bit integer, so it fits SQLite's INTEGER. Two copies of
one request, in two files or two lanes, get the same key, and the claim keeps one.

Prefixing the harness keeps a Codex key from ever meeting a Claude key.

Some request ids name a place in one file rather than the request itself: sessions
falls back on Claude's `line:<n>` and Codex's `tc:<thread>:<line>` when the harness wrote
no id. The same such id turns up in unrelated files, so it is qualified by the file's
lane and path before digesting, and two files can never claim each other's requests
through it. `path` is the text the index stores in `files.path`.

A Copilot usage line with no `usageId` gets the id `line:<n>` from sessions, or
`<agent>:line:<n>` for a helper's line. Both name a place in one file, so a Copilot id
that ends in `:line:<digits>` is qualified by lane and path as a `line:` id is
(`COPILOT_LINE`); every other harness's ids are read as above.

An Antigravity request id names a place in one conversation, `planner:<step>:<line>`.
The same step and line turn up in other conversations, so that id is qualified by the
conversation's id before digesting: two conversations never share a key, and two copies
of one conversation always do. With no conversation id it is qualified by lane and path,
as a file-local id is.

A skill load's key (`load_key`) is digested the same way from the harness's id for the
load (sessions' `SkillLoad.id`, the id every copy of its record keeps), under its own
prefix, so a load and a request never share a key; a file-local load id (Codex's `line:`
for an item that wrote no id) is qualified by lane and path as a request's is. A record
sessions hands as `unsure` is not a load, and its key (`unsure_key`) is always file-local:
its id and where it sits, qualified by lane and path.
"""

from __future__ import annotations

import hashlib
import re

#: The prefixes of the request ids that only mean something inside one file.
FILE_LOCAL = ("line:", "tc:")
#: A Copilot helper's file-local id: `<agent>:line:<n>`.
COPILOT_LINE = re.compile(r".+:line:[0-9]+", re.DOTALL)
#: The prefixes of the request ids that only mean something inside one conversation.
SESSION_LOCAL = ("planner:",)


def is_file_local(request_id: str, *, harness: str | None = None) -> bool:
    """Whether `request_id` names a place in one file rather than the request itself:
    one of `FILE_LOCAL`'s prefixes, or for `harness` `copilot` also a `COPILOT_LINE`."""
    if request_id.startswith(FILE_LOCAL):
        return True
    return harness == "copilot" and COPILOT_LINE.fullmatch(request_id) is not None


def namespaced(harness: str, request_id: str, *, lane: str, path: str,
               session: str | None = None) -> str:
    """The text a key digests: `<harness>:<request_id>`, then what makes that id one
    request.

    A session-local id is followed by its conversation id, or by its lane and path when
    it has none. A file-local id is followed by its lane and path. The parts are joined
    with NUL, which no lane, path, id or conversation id holds, so two different
    qualifiers can never run together into the same text.
    """
    if request_id.startswith(SESSION_LOCAL):
        if session:
            return f"{harness}:{request_id}\0{session}"
        return f"{harness}:{request_id}\0{lane}\0{path}"
    if is_file_local(request_id, harness=harness):
        return f"{harness}:{request_id}\0{lane}\0{path}"
    return f"{harness}:{request_id}"


def digest(text: str) -> int:
    """BLAKE2b-8 of `text`, read big-endian as a signed 64-bit integer."""
    raw = hashlib.blake2b(text.encode("utf-8"), digest_size=8).digest()
    return int.from_bytes(raw, "big", signed=True)


def request_key(harness: str, request_id: str, *, lane: str, path: str,
                session: str | None = None) -> int:
    """The index key of one request read from the file at `path` in `lane`.

    `session` is the conversation id a session-local id is qualified by.
    """
    return digest(namespaced(harness, request_id, lane=lane, path=path, session=session))


def load_key(harness: str, load_id: str, *, lane: str, path: str) -> int:
    """The index key of one skill load read from the file at `path` in `lane`."""
    return digest("load\0" + namespaced(harness, load_id, lane=lane, path=path))


def unsure_key(harness: str, load_id: str, place: str, *, lane: str, path: str) -> int:
    """The index key of one `unsure` record: its id and `place` (where in the source it
    sits, as text), qualified by `lane` and `path`."""
    return digest(f"unsure\0{harness}\0{load_id}\0{place}\0{lane}\0{path}")


__all__ = [
    "COPILOT_LINE",
    "FILE_LOCAL",
    "SESSION_LOCAL",
    "digest",
    "is_file_local",
    "load_key",
    "namespaced",
    "request_key",
    "unsure_key",
]
