"""The prompts a person typed: `find_typed`, which finds the sessions whose typed prompts
hold every word of a text.

It reads the index's `typed` table (`index.TYPED_SCHEMA`): each `rows` row of kind
`user` and writer `person` in a main session, kept in step with `rows` by triggers. It
never reads `rows` itself, so it stays quick on a large index.

**A match.** `text` is cut at its blanks into words. A prompt matches when it holds every
word, in any order, anywhere in a word, upper and lower case alike. `%` and `_` stand for
themselves. A word of ASCII characters only is compared by SQLite's `LIKE`, which folds
ASCII case; any other word is compared in Python with `str.casefold`, since `LIKE` folds
only ASCII.

**Left out at the read**, whatever writer the harness's mark gave it: a prompt that
opens, after sessions' opening characters (`opening`), with

- the launcher's first line of a brief or a handoff (`LAUNCHER_HEADERS`), also inside the
  `<file ...>` tag Pi wraps an attached file in;
- a slash command's wrapper (`COMMAND_TAGS`), or an output wrapper
  (`opens_with_output`);
- on harness `pi` only, `<file name="` or `<skill name="` (`PI_BODIES`): Pi puts an
  attached file's or a called skill's whole body before the typed words in one message,
  and the whole message is left out.

A session whose newest matching prompt is left out answers with its newest one that is
not.

**The answer.** A dict from `(harness, session id)` to a `Typed` (the prompt's time and
text) of that session's newest matching prompt; `{}` when nothing matches. An empty
`text`, or one of blanks only, gives `{}` whenever the index can answer, and so says only
that the search is ready. None says memory can't answer now: there is no index, its first full
read hasn't finished, or its schema has no `typed` table (or it can't be read at all).
While a rebuild runs, the generation from before it answers.

**The time.** Every step shares one deadline, `timeout_s` from the call: the wait for the
generation's lock and its file, each statement (a progress handler interrupts one still
running), and the comparison in Python. When it runs out `find_typed` raises
`TimeoutError`, never None, whichever step it ran out in: a caller drops what it knows on
None and keeps it on `TimeoutError`. An answer reached after the deadline is not given.

It opens the index read-only (`index.open_read` with `read_only`) and never takes the
writer lock.
"""

from __future__ import annotations

import time
from typing import NamedTuple

# Imported when the entry point loads, so no search pays for sessions' readers.
from moxi_sessions.api import opening, opens_with_output

from . import index

#: The openings of the launcher's first line of a brief or a handoff. A copy of
#: `_HEADER_STARTS` in the launcher's `first.py`: memory doesn't require the launcher.
LAUNCHER_HEADERS = ("Brief from launcher, launched by ", "Handoff from launcher, launched by ",
                    "Handoff from launcher, relaunched by ")
#: The tags a slash command's wrapper opens with.
COMMAND_TAGS = ("<command-name>", "<command-message>")
#: What Pi puts at the front of a message that carries an attached file or a called
#: skill, before the typed words.
PI_BODIES = ('<file name="', '<skill name="')
#: The harness whose messages `PI_BODIES` leaves out.
PI = "pi"
#: The start of the tag Pi wraps an attached file in.
FILE_TAG = "<file "
#: How many SQLite virtual-machine steps pass between two looks at the clock.
PROGRESS_STEPS = 1000
#: The longest word `LIKE` is given; a longer one is compared in Python, under SQLite's
#: limit on a pattern's length.
LIKE_MAX_CHARS = 1000


class Typed(NamedTuple):
    """A session's newest matching prompt: its time (seconds since the epoch, or None
    when its record had none) and its text, as stored."""

    time: float | None
    text: str


def find_typed(text: str, *, timeout_s: float) -> dict[tuple[str, str], Typed] | None:
    """The sessions whose typed prompts hold every word of `text`, each with its newest
    matching prompt; `{}` for none, None when memory can't answer now. Raises
    `TimeoutError` when `timeout_s` runs out (see the module's text)."""
    import sqlite3

    ends = time.monotonic() + max(0.0, float(timeout_s))
    words = text.split()

    def on_time() -> None:
        if time.monotonic() >= ends:
            raise TimeoutError(f"the search of typed prompts ran past {timeout_s:g} s")

    on_time()
    try:
        reader = index.open_read(lock_wait=max(0.0, ends - time.monotonic()),
                                 read_only=True)
    except (index.IndexMissing, index.IndexUnreadable):
        on_time()
        return None
    try:
        conn = reader.conn
        conn.set_progress_handler(lambda: 1 if time.monotonic() >= ends else 0,
                                  PROGRESS_STEPS)
        try:
            found = _read(conn, words, on_time)
        except sqlite3.Error:
            # The progress handler interrupts a statement only once the time is up, and
            # the look below turns that into `TimeoutError`; any other error is an index
            # that can't be read.
            found = None
    finally:
        reader.close()
    on_time()
    return found


def _read(conn, words: list[str], on_time) -> dict[tuple[str, str], Typed] | None:
    on_time()
    if index.schema_version(conn) < index.TYPED_SCHEMA:
        return None
    if index.meta_get(conn, "first_read") != "1":
        return None
    if not words:
        return {}
    sql, params, folded = query(words)
    found: dict[tuple[str, str], Typed] = {}
    for harness, session_id, at, body in conn.execute(sql, params):
        on_time()
        key = (harness, session_id)
        if key in found or not holds(body, folded):
            continue
        if is_left_out(harness, body):
            continue
        found[key] = Typed(at, body)
    return found


def query(words: list[str]) -> tuple[str, list[str], list[str]]:
    """The statement that reads `typed` for `words`, newest first, its parameters, and
    the words left to compare in Python, case folded."""
    clauses: list[str] = []
    params: list[str] = []
    folded: list[str] = []
    for word in words:
        if word.isascii() and len(word) <= LIKE_MAX_CHARS:
            clauses.append("text LIKE ? ESCAPE '\\'")
            params.append("%" + word.replace("\\", "\\\\").replace("%", "\\%")
                          .replace("_", "\\_") + "%")
        else:
            folded.append(word.casefold())
    where = " AND ".join(clauses) if clauses else "1"
    return (f"SELECT harness, session_id, time, text FROM typed WHERE {where} "
            f"ORDER BY time DESC, id DESC", params, folded)


def holds(body: str, folded: list[str]) -> bool:
    """Whether `body` holds each of the case-folded words `folded`."""
    if not folded:
        return True
    low = body.casefold()
    return all(word in low for word in folded)


def is_left_out(harness: str, body: str) -> bool:
    """Whether a typed prompt of `harness` is left out at the read (see the module's
    text)."""
    head = opening(body)
    if head.startswith(LAUNCHER_HEADERS) or head.startswith(COMMAND_TAGS):
        return True
    if opens_with_output(body):
        return True
    if harness == PI and head.startswith(PI_BODIES):
        return True
    if head.startswith(FILE_TAG):
        end = head.find(">")
        if end >= 0 and opening(head[end + 1:]).startswith(LAUNCHER_HEADERS):
            return True
    return False


__all__ = ["COMMAND_TAGS", "FILE_TAG", "LAUNCHER_HEADERS", "PI_BODIES", "Typed",
           "find_typed", "holds", "is_left_out", "query"]
