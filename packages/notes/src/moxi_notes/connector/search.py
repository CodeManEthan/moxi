"""`search_notes`: notes found by words in their path and text.

**Words.** The words, a file's path and its text are cut and folded as memory's index
cuts and folds its rows: SQLite's `unicode61` tokenizer with `remove_diacritics 2`, the
tokenizer memory names, without its stemmer (`fold`). Letters and digits make a word and
everything else separates two; case is folded, and so are the diacritics of Latin
letters, so `cafe` matches `café`. A word matches a whole word only, so `note` doesn't
match `notes`. A file matches when every word matches its path or its text.

**The walk.** From the root, through `pathrules.walk`: never through a link, never into a
dot name, `node_modules` or `__pycache__`, and only files a read would read, each opened
and checked as `read_note` opens a file, at most 1 MiB. The walk matches the raw text,
which keeps it fast, and stops `WALK_S` seconds after the call began, saying so (`cut`).

**Ranking.** Files whose path holds a word first, then newest first.

**Confirming.** In ranking order, each matching file whose path the chat redaction leaves
as it is, is read again whole, put through the chat redaction, and kept only when every
word still matches its path or its redacted text. A path or text secrets couldn't scan is
skipped and counted. Confirming stops at `limit` hits, or
`CONFIRM_S` seconds after the call began (`cut`). Every hit is confirmed on the redacted
text, and `files_read` counts what the walk read whatever the words, so neither a hit nor
a count confirms a value the answer hides.

Each hit gives its path, when it changed, and its shown line: the first line of the
redacted text that holds a word, cut at `SHOWN_CHARS`, or None when the words match only
the path.
"""

from __future__ import annotations

import re
import sqlite3
import threading
import unicodedata
from dataclasses import dataclass, field
from time import monotonic

from . import pathrules

#: The largest file the walk opens.
SEARCH_CAP_BYTES = 1 << 20
#: Seconds from the call's start after which the walk stops, and confirming.
WALK_S = 6.0
CONFIRM_S = 16.0
#: Most words a search takes, and the shown line's length.
WORDS_MAX = 8
SHOWN_CHARS = 300

#: memory's tokenizer (`moxi_memory.index.TOKENIZER`) without its stemmer.
TOKENIZER = "unicode61 remove_diacritics 2"
#: What a separator folds to.
_SEPARATOR = " "


class _Folds(dict):
    """Each character's fold, by its code point, for `str.translate`: the character as
    `TOKENIZER` folds it inside a word (possibly to nothing), or `_SEPARATOR` for one that
    separates words. ASCII is known; any other character is asked of SQLite's tokenizer
    once, the first time a text holds it. Where SQLite has no FTS5 it is folded by its
    canonical decomposition without combining marks, case folded, and a separator is
    what memory's query cut takes for one (a space, punctuation, a symbol, a control or
    format character)."""

    def __init__(self) -> None:
        super().__init__((c, chr(c).lower() if chr(c).isalnum() else _SEPARATOR)
                         for c in range(128))
        self._lock = threading.Lock()
        self._conn: sqlite3.Connection | None = None
        self._fts = True

    def __missing__(self, code: int) -> str:
        folded = self._ask(chr(code))
        self[code] = folded
        return folded

    def _ask(self, ch: str) -> str:
        with self._lock:
            if self._fts and self._conn is None:
                try:
                    conn = sqlite3.connect(":memory:", check_same_thread=False)
                    conn.execute("CREATE VIRTUAL TABLE f USING fts5(x, tokenize = "
                                 f"'{TOKENIZER}')")
                    conn.execute("CREATE VIRTUAL TABLE v USING fts5vocab(f, 'row')")
                    self._conn = conn
                except sqlite3.Error:
                    self._fts = False
            if self._conn is None:
                return _fold_alone(ch)
            try:
                self._conn.execute("DELETE FROM f")
                self._conn.execute("INSERT INTO f (x) VALUES (?)", (f"q{ch}q",))
                terms = [t for (t,) in self._conn.execute("SELECT term FROM v")]
            except (sqlite3.Error, UnicodeEncodeError):
                return _SEPARATOR
        if len(terms) == 1 and len(terms[0]) >= 2:
            return terms[0][1:-1]
        return _SEPARATOR


def _fold_alone(ch: str) -> str:
    category = unicodedata.category(ch)
    if category[0] in "ZPS" or category in ("Cc", "Cf", "Cs"):
        return _SEPARATOR
    return "".join(c for c in unicodedata.normalize("NFD", ch)
                   if not unicodedata.combining(c)).casefold()


_FOLDS = _Folds()


def fold(text: str) -> str:
    """`text` cut and folded as `TOKENIZER` does: each word folded, and each separator a
    space."""
    return text.translate(_FOLDS)


def cut(words: str) -> tuple[str, ...]:
    """The words of `words`, folded (`fold`), each kept once, in order."""
    seen: dict[str, None] = {}
    for word in fold(words).split(_SEPARATOR):
        if word:
            seen.setdefault(word)
    return tuple(seen)


def patterns(words: tuple[str, ...]) -> tuple[re.Pattern, ...]:
    """For each word, a pattern that finds it as a whole word in folded text."""
    return tuple(re.compile(r"(?<![^ ])" + re.escape(w) + r"(?![^ ])") for w in words)


def _all_match(found: tuple[re.Pattern, ...], path_folded: str, text_folded: str) -> bool:
    return all(p.search(path_folded) or p.search(text_folded) for p in found)


@dataclass
class Found:
    """What a search found: `hits` (each `path`, `modified` as seconds since the epoch,
    and `line`), and for the call log what it read and confirmed."""

    hits: list[tuple[str, float, str | None]] = field(default_factory=list)
    files_read: int = 0
    confirmed: int = 0
    unscanned: int = 0
    cut: bool = False


def search(root_dir: str, words: tuple[str, ...], limit: int, started: float) -> Found:
    """Search the notes under `root_dir` for `words` (as `cut` gives them), keeping at
    most `limit` hits; `started` is the call's start on `time.monotonic`'s clock. Raises
    `pathrules.RedactionOff` when the chat redaction can't run."""
    found = patterns(words)
    out = Found()
    candidates = []
    for walked in pathrules.walk(root_dir, cap_bytes=SEARCH_CAP_BYTES):
        if monotonic() - started > WALK_S:
            out.cut = True
            break
        try:
            data = pathrules.read_judged(walked.path, walked.st, cap_bytes=SEARCH_CAP_BYTES)
        except pathrules.Refused:
            continue
        out.files_read += 1
        path_folded = fold(walked.rel)
        if _all_match(found, path_folded, fold(pathrules.decode(data))):
            in_path = any(p.search(path_folded) for p in found)
            candidates.append((not in_path, -walked.st.st_mtime, walked.rel, walked))
    candidates.sort(key=lambda c: c[:3])
    for _, _, rel, walked in candidates:
        if len(out.hits) >= limit:
            break
        if monotonic() - started > CONFIRM_S:
            out.cut = True
            break
        redacted_path = pathrules.chat_redact(rel)
        if redacted_path == pathrules.UNSCANNED:
            out.unscanned += 1
            continue
        if redacted_path != rel:
            continue
        try:
            data = pathrules.read_judged(walked.path, walked.st, cap_bytes=SEARCH_CAP_BYTES)
        except pathrules.Refused:
            continue
        text = pathrules.chat_redact(pathrules.decode(data))
        out.confirmed += 1
        if text == pathrules.UNSCANNED:
            out.unscanned += 1
            continue
        if not _all_match(found, fold(rel), fold(text)):
            continue
        line = next((ln for ln in text.split("\n")
                     if any(p.search(fold(ln)) for p in found)), None)
        out.hits.append((rel, walked.st.st_mtime,
                         None if line is None else line[:SHOWN_CHARS]))
    return out


__all__ = ["CONFIRM_S", "Found", "SEARCH_CAP_BYTES", "SHOWN_CHARS", "WALK_S",
           "TOKENIZER", "WORDS_MAX", "cut", "fold", "patterns", "search"]
