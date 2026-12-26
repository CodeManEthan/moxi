"""The words line: the operator's own words, carried at the end of a message.

Shape: the last non-empty line of a message's body is

    ::words {"said": ["<quote>", ...], "asked": "<the question as it was put>"}

  * the sigil is ``::words`` at the start of the line, one space, then one JSON object
    with no other key.
  * ``said`` is 1 to `SAID_MAX` strings, each one thing the operator said, exactly as
    heard. ``asked``, optional, is the question as it was put to the operator.
  * every string has something in it besides spaces and holds no line break
    (`envelope.lines`), and together they are at most `WORDS_MAX_CHARS` characters.
  * JSON is written with its characters as they are, never as ``\\u`` escapes.

Only the last non-empty line counts: the same line anywhere else is prose, and so is a
last line that isn't exactly this shape. There is no partial parse. Lines end at ``\\n``,
with one ``\\r`` before it dropped, so a body written on Windows reads the same.

The line stays in the body, where the reader sees it; line zero (`machine_line.py`) is
stripped. Only structured inputs write one: the `words` and `asked` of `api.send`,
`api.check`, the connector's `send` tool and a session's `send` and `reply` tools, the
message file of `moxi comms send` and `moxi comms reply` (`message_file`), and the page's
send box (`quotes`); a line typed into a message's text is refused. What it
is worth depends on who sent the message, which `words_rights` decides, for
`moxi_comms.api.operator_words` and for a session's adapter.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from . import envelope

SIGIL = "::words"

#: The most quotes one line carries.
SAID_MAX = 8
#: The most characters the quotes and the question hold together.
WORDS_MAX_CHARS = 1800


class WordsRefused(ValueError):
    """Words that can't go on a words line; the text says why."""


@dataclass(frozen=True)
class Words:
    """What one words line carries: the quotes, and the question they answered, or
    None."""

    said: tuple[str, ...]
    asked: str | None = None


def validate(said, asked=None) -> Words:
    """`said` (a list or tuple of quotes) and `asked` (a string or None) as `Words`, each
    string kept exactly as given. Raises `WordsRefused`."""
    if not isinstance(said, (list, tuple)):
        raise WordsRefused("the words are a list of quotes")
    if not said:
        raise WordsRefused("there is a question with no words" if asked is not None
                           else "there are no words")
    if len(said) > SAID_MAX:
        raise WordsRefused(f"there are {len(said)} quotes, over the {SAID_MAX} one "
                           "message carries")
    for quote in said:
        _check(quote, "a quote")
    if asked is not None:
        _check(asked, "the question")
    size = sum(map(len, said)) + len(asked or "")
    if size > WORDS_MAX_CHARS:
        raise WordsRefused(f"the words and the question are {size} characters, over the "
                           f"{WORDS_MAX_CHARS} one message carries")
    return Words(tuple(said), asked)


def quotes(text: str) -> Words | None:
    """A text the operator typed (the page's send box) as quotes: each line with
    something in it besides spaces (`envelope.lines`, so as `validate` judges them), kept
    exactly as typed. None when the text has no such line or doesn't fit on one words
    line (`too_long`, or a line UTF-8 can't write): it goes as ordinary prose."""
    said = [line for line in envelope.lines(text) if line.strip()]
    if not said:
        return None
    try:
        return validate(said)
    except WordsRefused:
        return None


def too_long(text: str) -> bool:
    """Is `text` more than one words line carries as quotes, line by line (`quotes`):
    over `SAID_MAX` lines with something in them, or over `WORDS_MAX_CHARS` characters?"""
    said = [line for line in envelope.lines(text) if line.strip()]
    return len(said) > SAID_MAX or sum(map(len, said)) > WORDS_MAX_CHARS


def _check(text, what: str) -> None:
    if not isinstance(text, str):
        raise WordsRefused(f"{what} is not text")
    if not text.strip():
        raise WordsRefused(f"{what} is empty")
    if len(envelope.lines(text)) > 1:
        raise WordsRefused(f"{what} holds a line break")
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        raise WordsRefused(f"{what} holds a character UTF-8 can't write") from None


def compose(words: Words) -> str:
    """`words` as a words line, with no line break. Raises `WordsRefused` for words
    `parse` wouldn't read back."""
    words = validate(words.said, words.asked)
    carried: dict = {"said": list(words.said)}
    if words.asked is not None:
        carried["asked"] = words.asked
    return f"{SIGIL} {json.dumps(carried, ensure_ascii=False)}"


def last_line(text: str) -> str:
    """The last line of `text` with something in it besides spaces, or ""."""
    for line in reversed(text.split("\n")):
        if line.strip():
            return line.removesuffix("\r")
    return ""


def parse(text: str) -> Words | None:
    """The words line `text` ends in, or None when its last non-empty line isn't one."""
    sigil, space, carried = last_line(text).partition(" ")
    if sigil != SIGIL or not space or not carried.startswith("{"):
        return None
    try:
        pairs = json.loads(carried, object_pairs_hook=_once)
        if not {"said"} <= set(pairs) <= {"said", "asked"}:
            return None
        if not isinstance(pairs["said"], list) or pairs.get("asked", "") is None:
            return None
        return validate(pairs["said"], pairs.get("asked"))
    except (ValueError, RecursionError):
        return None


def _once(pairs) -> dict:
    """A JSON object's pairs as a dict; a key given twice is refused."""
    out = dict(pairs)
    if len(out) != len(pairs):
        raise ValueError("a key is there twice")
    return out
