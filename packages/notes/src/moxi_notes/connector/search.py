"""`search_notes`: notes found by words in their path and text, through the host's file
kit (`filekit.search`).

**Words.** The words, a file's path and its text are cut and folded as memory's index
cuts and folds its rows: SQLite's `unicode61` tokenizer with `remove_diacritics 2`, the
tokenizer memory names, without its stemmer (`fold`). Letters and digits make a word and
everything else separates two; case is folded, and so are the diacritics of Latin
letters, so `cafe` matches `café`. A word matches a whole word only, so `note` doesn't
match `notes`. A file matches when every word matches its path or its text.

**The walk.** From the root, through `pathrules.walk`: never through a link or a
junction, never into a dot name, `node_modules` or `__pycache__`, and only files a read
would read, each opened and checked as `read_note` opens a file, at most 1 MiB. The walk
matches the raw text, which keeps it fast, checks its deadline at every entry it looks
at, and stops `WALK_S` seconds after the call began, saying so (`cut`).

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

from time import monotonic

from . import pathrules

KIT = pathrules.KIT

#: The largest file the walk opens.
SEARCH_CAP_BYTES = KIT.SEARCH_CAP_BYTES
#: Seconds from the call's start after which the walk stops, and confirming.
WALK_S = KIT.WALK_S
CONFIRM_S = KIT.CONFIRM_S
#: Most words a search takes, and the shown line's length.
WORDS_MAX = KIT.WORDS_MAX
SHOWN_CHARS = KIT.SHOWN_CHARS
#: memory's tokenizer (`moxi_memory.index.TOKENIZER`) without its stemmer.
TOKENIZER = KIT.TOKENIZER

Found = KIT.Found
cut = KIT.cut
fold = KIT.fold
patterns = KIT.patterns


def search(root_dir: str, words: tuple[str, ...], limit: int, started: float):
    """Search the notes under `root_dir` for `words` (as `cut` gives them), keeping at
    most `limit` hits; `started` is the call's start on `time.monotonic`'s clock. Raises
    `pathrules.RedactionOff` when the chat redaction can't run."""
    walk = pathrules.walk(root_dir, cap_bytes=SEARCH_CAP_BYTES, until=started + WALK_S,
                          clock=monotonic)
    return KIT.search((walk,), words, limit, started, confirm_s=CONFIRM_S,
                      cap_bytes=SEARCH_CAP_BYTES, clock=monotonic)


__all__ = ["CONFIRM_S", "Found", "SEARCH_CAP_BYTES", "SHOWN_CHARS", "WALK_S",
           "TOKENIZER", "WORDS_MAX", "cut", "fold", "patterns", "search"]
