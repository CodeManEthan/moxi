"""One short line for a session: what it was about, in its agent's own words.

**The store** is `<sessions state dir>/descriptions.db`, a SQLite store private to the
user's account (`moxi.store.connect`), made by the first line kept and never before. It
holds one row for each harness and session id, and nothing rebuilds it: no transcript
holds the line as such.

**The line** (`cleaned`) is made from the text in this order:

1. each run of line breaks, tabs and spaces becomes one space, and control, format and
   surrogate characters go, so a credential they split is whole again;
2. secrets redacts it with the sets `moxi sessions read` uses (`view.redactor`). With no
   secrets module here the line stays as it is. With one that can't redact, or whose
   answer holds its placeholder for a text it couldn't scan, there is no line
   (`Unredacted`);
3. it is cut at `LINE_MAX_CHARS` characters, the `…` that ends a cut line included.

**The cut** falls between two words, or beside a wide character (Chinese, Japanese and
Korean text, most emoji), which needs no space to end a word. It never falls inside a
word of other characters: half a credential no longer looks like one, so a redaction
that comes later would pass it over. Text whose first word alone is too long gives no
line. A `…` at the end is kept out of the redaction, since some rules know a credential
only by what follows it.

**Two calls**, in sessions' API:

    save_description(harness, session_id, text) -> bool    # whether the store holds it
    descriptions(keys, *, timeout_s) -> {(harness, session_id): line}

A save replaces the session's line, and the same line again writes nothing. Lines are
redacted again as they are read, so one kept before secrets was installed, or before its
sets knew a kind of credential, comes out redacted. A line secrets can't redact is not
kept, so an earlier one stays, and is left out of a read. Neither call raises for a store
that is missing, held by another process, written by a newer sessions or broken: a save
answers False with one log line, which never holds the text, and a read answers `{}`.

A read answers `{}` as well while sessions' config names a cut list, or can't be read: a
session that reads the past up to a moment gets no line written after it.
"""

from __future__ import annotations

import logging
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


class Unredacted(Exception):
    """The secrets module is here and can't redact, so the text is neither kept nor
    shown. It says nothing of the text."""


def save_description(harness: str, session_id: str, text: str) -> bool:
    """Keep the line `text` gives (`cleaned`) as the session's description, in place of the
    one it had, and say whether the store now holds it. False, with nothing written, when
    the text gives no line; and, with one log line, when secrets is installed and can't
    redact or the store can't be written within about `SAVE_WAIT_S`."""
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

    `{}` when the answer isn't there within `timeout_s`, and for each reason the module doc
    names. The wait for another process ends at `timeout_s`; loading secrets, which the
    process's first read of a line does, isn't cut short, so that one can end later."""
    import sqlite3

    deadline = time.monotonic() + timeout_s
    try:
        if settings.cut_list() is not None:
            return {}
        held = _held(keys, timeout_s)
        if not held:
            return {}
        redactor = view.redactor()
        lines = {}
        for key, line in held.items():
            try:
                shown = _cut(redacted(line, redactor))
            except Unredacted as exc:
                _log.debug("no description of %s session %r: %s", *key, exc)
                shown = ""
            if shown:
                lines[key] = shown
            if time.monotonic() >= deadline:
                return {}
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
    kept = "".join(ch for ch in one_line(text) if unicodedata.category(ch) not in _DROPPED)
    return _cut(redacted(one_line(kept), view.redactor()))


def redacted(line: str, redactor: view.Redactor) -> str:
    """`line` redacted, all but the `…` at its end, or as it is where no secrets module is
    installed. Raises `Unredacted` when there is one that can't redact, or that couldn't
    scan the line."""
    if redactor.redact is None:
        if redactor.installed:
            raise Unredacted("the secrets module can't redact")
        return line
    body = line.removesuffix(CUT_MARK)
    try:
        done = redactor.redact(body)
    except Exception as exc:  # noqa: BLE001 - its words may hold the text
        raise Unredacted(f"the redaction failed ({type(exc).__name__})") from None
    if view.UNSCANNED in done:
        raise Unredacted("the secrets module couldn't scan it")
    return done + line[len(body):]


def _cut(line: str) -> str:
    """`line`, or its start and `…` when it is longer than `LINE_MAX_CHARS`; `""` when it
    can't be cut between two words."""
    if len(line) <= LINE_MAX_CHARS:
        return line
    for end in range(LINE_MAX_CHARS - len(CUT_MARK), 0, -1):
        if any(ch == " " or _is_wide(ch) for ch in line[end - 1:end + 1]):
            return line[:end].rstrip() + CUT_MARK
    return ""


def _is_wide(ch: str) -> bool:
    return unicodedata.east_asian_width(ch) in ("W", "F")


__all__ = ["save_description", "descriptions"]
