"""The prompts a person typed: `find_typed`, which finds the sessions whose typed prompts
hold every word of a text.

It reads the index's `typed` table (`index.TYPED_SCHEMA`): each `rows` row of kind
`user` and writer `person` in a main session, kept in step with `rows` by triggers. It
never reads `rows` itself, so it stays quick on a large index.

**A match.** `text` is cut at its blanks into words. A prompt matches when it holds every
word, in any order, anywhere in a word, upper and lower case alike. `%` and `_` stand for
themselves, and so does a NUL, in the text or in a prompt. A word of ASCII characters only
is compared by SQLite's `LIKE`, which folds ASCII case; any other word is compared in
Python with `str.casefold`, since `LIKE` folds only ASCII. A text of any length is
searched: the statement checks its first `SQL_MAX_WORDS` ASCII words at most, to stay
under SQLite's limits, and Python checks the rest the way `LIKE` would. `LIKE` reads a
text only up to a NUL, so a word holding one is checked in Python, and the statement
lets through every prompt holding one, for Python to check against every word.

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
generation's lock and its file, a second try at them, SQLite's busy handler at the open
and before each statement, each lasting only what is left of the deadline then, each
statement (a progress handler interrupts one still running), and the comparison in
Python. When it runs out `find_typed` raises `TimeoutError`, never None, whichever step it
ran out in: a caller drops what it knows on None and keeps it on `TimeoutError`. An answer
reached after the deadline is not given. A failure to open the index's files with time
left, a file that can't be read included, is None.

It opens the index read-only (`index.open_read` with `read_only`) and never takes the
writer lock.
"""

from __future__ import annotations

import string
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
#: The most words the statement checks with `LIKE`; Python checks the rest. Each adds a
#: level to the statement's expression and a parameter: SQLite's smallest default
#: limits are 1,000 levels and 999 parameters, and a connection's own limits lower it
#: further (`sql_words`).
SQL_MAX_WORDS = 32
#: The expression levels the statement takes besides one a word.
DEPTH_SPARE = 10

_ASCII_LOWER = str.maketrans(string.ascii_uppercase, string.ascii_lowercase)


class Words(NamedTuple):
    """Words a prompt must hold, compared in Python: `ascii` in lower case against the
    prompt with only its ASCII letters lowered, as `LIKE` compares, and `folded` case
    folded against the prompt case folded."""

    ascii: tuple[str, ...] = ()
    folded: tuple[str, ...] = ()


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
        reader = index.open_read(read_only=True, deadline=ends)
    except (index.IndexMissing, index.IndexUnreadable, OSError):
        # A file of the index that can't be opened is an index that can't be read, and
        # `TimeoutError`, an `OSError` too, only once the time is up (the look below).
        on_time()
        return None
    try:
        conn = reader.conn
        conn.set_progress_handler(lambda: 1 if time.monotonic() >= ends else 0,
                                  PROGRESS_STEPS)
        try:
            found = _read(conn, words, ends, on_time)
        except sqlite3.Error:
            # The progress handler interrupts a statement only once the time is up, and
            # the look below turns that into `TimeoutError`; any other error is an index
            # that can't be read.
            found = None
    finally:
        reader.close()
    on_time()
    return found


def _read(conn, words: list[str], ends: float,
          on_time) -> dict[tuple[str, str], Typed] | None:
    def statement() -> None:
        # Each statement may wait for SQLite's lock: only for what is left of the time.
        on_time()
        index.set_busy_wait(conn, ends - time.monotonic())

    statement()
    if index.schema_version(conn) < index.TYPED_SCHEMA:
        return None
    statement()
    if index.meta_get(conn, "first_read") != "1":
        return None
    if not words:
        return {}
    sql, params, left, every = query(words, at_most=sql_words(conn))
    statement()
    found: dict[tuple[str, str], Typed] = {}
    for harness, session_id, at, body in conn.execute(sql, params):
        on_time()
        key = (harness, session_id)
        if key in found or not holds(body, every if "\0" in body else left):
            continue
        if is_left_out(harness, body):
            continue
        found[key] = Typed(at, body)
    return found


def sql_words(conn) -> int:
    """How many words a statement on `conn` may check with `LIKE`: `SQL_MAX_WORDS`, or
    fewer when the connection's limit on expression depth or parameters is lower."""
    import sqlite3

    room = SQL_MAX_WORDS
    depth = conn.getlimit(sqlite3.SQLITE_LIMIT_EXPR_DEPTH)
    if depth > 0:  # 0 is a build without the limit
        room = min(room, depth - DEPTH_SPARE)
    return max(0, min(room, conn.getlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER)))


def query(words: list[str], *,
          at_most: int = SQL_MAX_WORDS) -> tuple[str, list[str], Words, Words]:
    """The statement that reads `typed` for `words`, newest first, checking at most
    `at_most` of them; its parameters; the words left to compare in Python; and every
    word, for a prompt holding a NUL, which the statement lets through."""
    clauses: list[str] = []
    params: list[str] = []
    every: list[str] = []
    left: list[str] = []
    folded: list[str] = []
    for word in words:
        if not word.isascii():
            folded.append(word.casefold())
            continue
        low = word.translate(_ASCII_LOWER)
        every.append(low)
        if len(clauses) < at_most and len(word) <= LIKE_MAX_CHARS and "\0" not in word:
            clauses.append("text LIKE ? ESCAPE '\\'")
            params.append("%" + word.replace("\\", "\\\\").replace("%", "\\%")
                          .replace("_", "\\_") + "%")
        else:
            left.append(low)
    # `LIKE` reads a prompt only up to a NUL: one holding a NUL goes to Python whole.
    where = (f"({' AND '.join(clauses)}) OR instr(text, char(0)) > 0" if clauses
             else "1")
    return (f"SELECT harness, session_id, time, text FROM typed WHERE {where} "
            f"ORDER BY time DESC, id DESC", params,
            Words(tuple(left), tuple(folded)), Words(tuple(every), tuple(folded)))


def holds(body: str, words: Words) -> bool:
    """Whether `body` holds each of `words` (see `Words`)."""
    if words.ascii:
        low = body.translate(_ASCII_LOWER)
        if not all(word in low for word in words.ascii):
            return False
    if words.folded:
        low = body.casefold()
        return all(word in low for word in words.folded)
    return True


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


__all__ = ["COMMAND_TAGS", "FILE_TAG", "LAUNCHER_HEADERS", "PI_BODIES", "SQL_MAX_WORDS",
           "Typed", "Words", "find_typed", "holds", "is_left_out", "query", "sql_words"]
