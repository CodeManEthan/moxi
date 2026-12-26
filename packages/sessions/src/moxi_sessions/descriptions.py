"""One short line for a session: what it was about, in its agent's own words.

**The store** is `<sessions state dir>/descriptions.db`, a SQLite store private to the
user's account (`moxi.store.connect`), made by the first line kept and never before. It
holds one row for each harness and session id, and nothing rebuilds it: no transcript
holds the line as such.

**The line** (`cleaned`) is made from the text in this order:

1. it is put on one line: each run of line breaks, tabs and spaces becomes one space, and
   control, format and surrogate characters go;
2. secrets redacts it twice, with the sets `moxi sessions read` uses (`view.redactor`):
   the text as given, which is then put on one line, and the line of step 1. Only what
   both answers show stays (`_shown_by_both`). So a credential that is whole in either
   form goes whole, and what one redaction replaced hides nothing from the other;
3. it is cut at `LINE_MAX_CHARS` characters, the `…` that ends a cut line included.

With no secrets module here step 2 changes nothing, and a credential split by white space
stays split. With one that can't redact, or whose answer holds its placeholder for a
text it couldn't scan, there is no line (`Unredacted`).

**The cut** falls at a space, or between two wide characters (Chinese, Japanese and
Korean text, most emoji), which need no space between them. It never falls between two
other characters, nor between one of them and a wide one: a credential may go on there,
and half a credential no longer looks like one, so a redaction that comes later would pass
it over. The two wide characters that show as nothing (`_WIDE_BLANKS`) count as other
ones, since secrets reads past them. A line that is too long and has no such place before
its limit is none. A `…` at the end is kept out of the redaction, since some rules know a
credential only by what follows it.

**Two calls**, in sessions' API:

    save_description(harness, session_id, text) -> bool    # whether the store holds it
    descriptions(keys, *, timeout_s) -> {(harness, session_id): line}

A save replaces the session's line, and the same line again writes nothing. Lines are
redacted again as they are read, so one kept before secrets was installed, or before its
sets knew a kind of credential, comes out redacted. A line secrets can't redact is not
kept, so an earlier one stays, and is left out of a read. Neither call raises for a store
that is missing, held by another process, written by a newer sessions or broken: a save
answers False with one log line, which never holds the text, and a read answers `{}`.

**Time.** A read runs on a daemon thread, and its caller waits `timeout_s` for it at the
most, whatever takes the time: the store, loading secrets or the redaction. A read that
is late is left behind: it writes nothing, nobody gets its answer, and it stops at its
next step. A process that ends meanwhile waits up to `EXIT_WAIT_S` for it. A save runs in
its caller's thread. Its wait for the store ends at `SAVE_WAIT_S`; loading secrets and the
redaction have no limit here, and on secrets' fallback engine, which scans in a child
process, they can take some seconds.

A read answers `{}` as well while sessions' config names a cut list, or can't be read: a
session that reads the past up to a moment gets no line written after it.
"""

from __future__ import annotations

import atexit
import logging
import re
import threading
import time
import unicodedata
from collections.abc import Iterable, Mapping
from pathlib import Path

from moxi import store
from moxi.config import ConfigError
from moxi.paths import Layout

from . import settings, view
from .shape import one_line

TYPE_CHECKING = False
if TYPE_CHECKING:
    import sqlite3

_log = logging.getLogger("moxi.sessions")

MODULE = "sessions"
#: The store's file name in sessions' state directory.
STORE_NAME = "descriptions.db"
#: The most characters a line holds, the `…` of a cut one included.
LINE_MAX_CHARS = 120
#: What a cut line ends with.
CUT_MARK = "…"
#: How long a save waits for another process's lock on the store, in seconds. A save runs
#: in a turn's end listener, which has little time, and another save holds the lock for
#: one short write.
SAVE_WAIT_S = 1.0
#: The name of the thread a read runs on.
READ_THREAD = "moxi-sessions-descriptions"
#: How long the process's exit waits for reads left behind, in seconds. RE2 can abort a
#: process that ends while a daemon thread is inside it, and one line takes it far less.
EXIT_WAIT_S = 0.5

#: The store's schema, one migration step per entry (`moxi.store.migrate`).
STEPS = (
    """
    CREATE TABLE descriptions (
        harness TEXT NOT NULL,
        session_id TEXT NOT NULL,
        line TEXT NOT NULL,
        PRIMARY KEY (harness, session_id)
    ) WITHOUT ROWID;
    """,
)

#: The Unicode categories no line holds: control, format and surrogate characters.
_DROPPED = frozenset({"Cc", "Cf", "Cs"})
#: The Hangul fillers that are wide: they show as nothing, also inside a credential.
_WIDE_BLANKS = frozenset("\u115f\u3164")
#: What secrets writes in the place of a hit.
_PLACEHOLDER = re.compile(r"\[REDACTED:[^\[\]\s]+\]")


class Unredacted(Exception):
    """The secrets module is here and can't redact, so the text is neither kept nor
    shown. It says nothing of the text."""


def save_description(harness: str, session_id: str, text: str) -> bool:
    """Keep the line `text` gives (`cleaned`) as the session's description, in place of the
    one it had, and say whether the store now holds it. False, with nothing written, when
    the text gives no line; and, with one log line, when secrets is installed and can't
    redact or the store can't be written.

    The wait for another process that holds the store ends at about `SAVE_WAIT_S`. Nothing
    here bounds the redaction before it (module doc), so a caller with less time than some
    seconds makes the call where it can leave it behind."""
    import sqlite3

    try:
        line = cleaned(text)
        if not line:
            return False
        conn = connect()
        try:
            _keep(conn, harness, session_id, line)
        finally:
            conn.close()
    except (Unredacted, store.StoreError, sqlite3.Error, OSError,
            UnicodeError) as exc:
        _log.warning("the description of %s session %r was not kept: %s", harness,
                     session_id, exc)
        return False
    return True


def _keep(conn: sqlite3.Connection, harness: str, session_id: str, line: str) -> None:
    held = conn.execute("SELECT line FROM descriptions WHERE harness = ? AND session_id = ?",
                        (harness, session_id)).fetchone()
    if held is None or held[0] != line:
        conn.execute("INSERT INTO descriptions (harness, session_id, line) VALUES (?, ?, ?) "
                     "ON CONFLICT (harness, session_id) DO UPDATE SET line = excluded.line",
                     (harness, session_id, line))


def descriptions(keys: Iterable[tuple[str, str]], *,
                 timeout_s: float) -> dict[tuple[str, str], str]:
    """The lines kept for the sessions `keys` names as `(harness, session_id)` pairs, by
    pair; a session with none is left out. Opens the store read-only and never makes one.

    `{}` when the answer isn't there within `timeout_s`, whatever it waits for, and for
    each reason the module doc names."""
    deadline = time.monotonic() + timeout_s
    reader = _Reader(list(keys), deadline)
    if timeout_s <= 0:
        return {}
    try:
        reader.start()
    except RuntimeError as exc:      # no more threads, or the interpreter is ending
        _log.debug("no session descriptions: %s", exc)
        return {}
    reader.join(max(0.0, deadline - time.monotonic()))
    if reader.is_alive():
        return {}
    if reader.failure is not None:
        raise reader.failure
    return reader.lines


class _Reader(threading.Thread):
    """One read, on a thread its caller can leave behind. Once it has ended, `lines` is
    the answer, or `failure` what it raised."""

    def __init__(self, keys: list[tuple[str, str]], deadline: float):
        super().__init__(name=READ_THREAD, daemon=True)
        self.keys = keys
        self.deadline = deadline
        self.lines: dict[tuple[str, str], str] = {}
        self.failure: Exception | None = None

    def run(self) -> None:
        try:
            self.lines = _read(self.keys, self.deadline)
        except Exception as exc:  # noqa: BLE001 - the caller raises it, if it still waits
            self.failure = exc


@atexit.register
def _wait_for_late_reads() -> None:
    ends = time.monotonic() + EXIT_WAIT_S
    for thread in threading.enumerate():
        if thread.name == READ_THREAD:
            thread.join(max(0.0, ends - time.monotonic()))


def _read(keys: list[tuple[str, str]], deadline: float) -> dict[tuple[str, str], str]:
    """The answer to `descriptions`, or `{}` at the first step that ends past `deadline`."""
    import sqlite3

    try:
        if settings.cut_list() is not None:
            return {}
        held = _held(keys, deadline - time.monotonic())
        if not held or time.monotonic() >= deadline:
            return {}
        redactor = view.redactor()
        lines = {}
        for key, line in held.items():
            if time.monotonic() >= deadline:
                return {}
            try:
                shown = _cut(redacted(line, redactor))
            except Unredacted as exc:
                _log.debug("no description of %s session %r: %s", *key, exc)
                shown = ""
            if shown:
                lines[key] = shown
        return lines
    except (ConfigError, store.StoreError, sqlite3.Error, OSError,
            UnicodeError) as exc:
        _log.debug("no session descriptions: %s", exc)
        return {}


def _held(keys: Iterable[tuple[str, str]], timeout_s: float) -> dict[tuple[str, str], str]:
    """The lines as the store holds them, read in one transaction, so only its first
    statement can wait for another process. Nothing from a store at another schema."""
    conn = store.connect_read_only(path(), timeout_s=max(0.0, timeout_s))
    try:
        conn.execute("BEGIN")
        if conn.execute("PRAGMA user_version").fetchone()[0] != len(STEPS):
            return {}
        held = {}
        for harness, session_id in keys:
            row = conn.execute("SELECT line FROM descriptions WHERE harness = ? "
                               "AND session_id = ?", (harness, session_id)).fetchone()
            if row is not None and isinstance(row[0], str):
                held[harness, session_id] = row[0]
        return held
    finally:
        conn.close()


def path(env: Mapping[str, str] | None = None) -> Path:
    """Where the store lives."""
    return Layout(MODULE).state_dir(env) / STORE_NAME


def connect() -> sqlite3.Connection:
    """Open the store to write to it, making it when there is none, at this code's schema.
    Raises what `moxi.store` raises: a store a newer sessions wrote is `StoreTooNew`."""
    conn = store.connect(path(), timeout_s=SAVE_WAIT_S)
    try:
        store.migrate(conn, STEPS)
    except BaseException:
        conn.close()
        raise
    return conn


def cleaned(text: str) -> str:
    """The line `text` gives (module doc), or `""` when it gives none. Raises `Unredacted`."""
    redactor = view.redactor()
    return _cut(_shown_by_both(_flat(redacted(text, redactor)),
                               redacted(_flat(text), redactor)))


def _flat(text: str) -> str:
    """`text` on one line, without the characters no line holds."""
    kept = "".join(ch for ch in one_line(text) if unicodedata.category(ch) not in _DROPPED)
    return one_line(kept)


def _shown_by_both(one: str, other: str) -> str:
    """What two redactions of one text both show: the words they start with alike and the
    words they end with alike. For all that stands between, the placeholders of the one
    that leaves fewer other characters there."""
    if one == other:
        return one
    ones, others = one.split(), other.split()
    most = min(len(ones), len(others))
    start = 0
    while start < most and ones[start] == others[start]:
        start += 1
    end = 0
    while end < most - start and ones[-1 - end] == others[-1 - end]:
        end += 1
    between = min((" ".join(words[start:len(words) - end]) for words in (ones, others)),
                  key=lambda part: len(_PLACEHOLDER.sub("", part)))
    return " ".join([*ones[:start], *_PLACEHOLDER.findall(between),
                     *ones[len(ones) - end:]])


def redacted(text: str, redactor: view.Redactor) -> str:
    """`text` redacted, all but the `…` at its end, or as it is where no secrets module is
    installed. Raises `Unredacted` when there is one that can't redact, or that couldn't
    scan the text."""
    if redactor.redact is None:
        if redactor.installed:
            raise Unredacted("the secrets module can't redact")
        return text
    body = text.removesuffix(CUT_MARK)
    try:
        done = redactor.redact(body)
    except Exception as exc:  # noqa: BLE001 - its words may hold the text
        raise Unredacted(f"the redaction failed ({type(exc).__name__})") from None
    if view.UNSCANNED in done:
        raise Unredacted("the secrets module couldn't scan it")
    return done + text[len(body):]


def _cut(line: str) -> str:
    """`line`, or its start and `…` when it is longer than `LINE_MAX_CHARS`; `""` when it
    has no place to be cut (module doc)."""
    if len(line) <= LINE_MAX_CHARS:
        return line
    for end in range(LINE_MAX_CHARS - len(CUT_MARK), 0, -1):
        around = line[end - 1:end + 1]
        if " " in around or all(_is_wide(ch) for ch in around):
            return line[:end].rstrip() + CUT_MARK
    return ""


def _is_wide(ch: str) -> bool:
    return unicodedata.east_asian_width(ch) in ("W", "F") and ch not in _WIDE_BLANKS


__all__ = ["save_description", "descriptions"]
