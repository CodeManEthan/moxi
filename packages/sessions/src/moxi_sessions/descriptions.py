"""One short line for a session: what it was about, in its agent's own words.

**The store** is `<sessions state dir>/descriptions.db`, a SQLite store private to the
user's account (`moxi.store.connect`), made by the first line kept and never before. It
holds one row for each harness and session id, and nothing rebuilds it: no transcript
holds the line as such.

**The line** (`cleaned`) is made from the text in this order:

1. each run of line breaks, tabs and spaces becomes one space, and control, format and
   surrogate characters go, so a credential they split is whole again;
2. secrets redacts it with the sets `moxi sessions read` uses (`view.redactor`). With no
   secrets module here the line stays as it is. With one that can't redact there is no
   line (`Unredacted`);
3. it is cut at `LINE_MAX_CHARS` characters, the `…` that ends a cut line included.

**The cut** falls between two words, or beside a wide character (Chinese, Japanese and
Korean text, most emoji), which needs no space to end a word. It never falls inside a
word of other characters: half a credential no longer looks like one, so a redaction
that comes later would pass it over. Text whose first word alone is too long gives no
line. A `…` at the end is kept out of the redaction, since some rules know a credential
only by what follows it.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Mapping
from pathlib import Path

from moxi import store
from moxi.paths import Layout

from . import view
from .shape import one_line

TYPE_CHECKING = False
if TYPE_CHECKING:
    import sqlite3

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
    installed. Raises `Unredacted` when there is one that can't redact."""
    if redactor.redact is None:
        if redactor.installed:
            raise Unredacted("the secrets module can't redact")
        return line
    body = line.removesuffix(CUT_MARK)
    try:
        return redactor.redact(body) + line[len(body):]
    except Exception as exc:  # noqa: BLE001 - its words may hold the text
        raise Unredacted(f"the redaction failed ({type(exc).__name__})") from None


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
