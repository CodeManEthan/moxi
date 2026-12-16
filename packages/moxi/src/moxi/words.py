"""Words: text cut into words, each folded by case and accents, so two searches agree on
what a word is.

**The rule.** A character separates words when its Unicode category is a separator, a
punctuation mark or a symbol (`Z*`, `P*`, `S*`), or a control, format or surrogate
character (`Cc`, `Cf`, `Cs`). Any other character is part of a word, and is folded: its
canonical decomposition (NFD) without its combining marks, then case folded. `Été`
folds to `ete`, `Straße` to `strasse`, and `don't` is the two words `don` and `t`. An
underscore is punctuation, so it separates too.

`fold(text)` gives the text with each word folded and each separator a space; `cut(text)`
gives its words, folded, each once, in order. A combining mark alone folds to nothing, so
it joins the letters on either side. Standard library only; nothing in the core imports
this module at start.
"""

from __future__ import annotations

import unicodedata

#: What a character that separates words folds to.
SEPARATOR = " "
#: The categories outside `Z*`, `P*` and `S*` whose characters separate words.
SEPARATING_CATEGORIES = ("Cc", "Cf", "Cs")


def separates(ch: str) -> bool:
    """Whether the one character `ch` separates words."""
    category = unicodedata.category(ch)
    return category[0] in "ZPS" or category in SEPARATING_CATEGORIES


def _fold_char(ch: str) -> str:
    if separates(ch):
        return SEPARATOR
    return "".join(c for c in unicodedata.normalize("NFD", ch)
                   if not unicodedata.combining(c)).casefold()


class _Folds(dict):
    """Each character's fold by its code point, for `str.translate`, worked out the
    first time a text holds it."""

    def __missing__(self, code: int) -> str:
        folded = _fold_char(chr(code))
        self[code] = folded
        return folded


_FOLDS = _Folds()


def fold(text: str) -> str:
    """`text` with each word folded and each character that separates words a space,
    as the module's rule says."""
    return text.translate(_FOLDS)


def cut(text: str) -> tuple[str, ...]:
    """The words of `text`, folded (`fold`), each kept once, in the order they first
    come. Empty for text with no letter, digit or other word character."""
    seen: dict[str, None] = {}
    for word in fold(text).split(SEPARATOR):
        if word:
            seen.setdefault(word)
    return tuple(seen)


__all__ = [
    # keep-sorted start
    "SEPARATING_CATEGORIES",
    "SEPARATOR",
    "cut",
    "fold",
    "separates",
    # keep-sorted end
]
