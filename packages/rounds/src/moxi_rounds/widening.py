"""A ruling's sentence that says more than the operator's words: the widening flag.

A ruling given with a sentence is worded by whoever records it, so it always says
things the operator's words don't. Most of that is plain rewording. A few words widen
what was ruled: a scope or a time ("standing", "always", "from now on") that the
operator never said turns a one-off answer into a rule. `widens` finds each entry of
the `widening_words` setting that the sentence holds and that neither the operator's
words nor the ask hold. The ruling is recorded all the same: the entries found go into
its event as `widens`, and `rule` prints one warning (`warning`). Nothing refuses.

An entry is a word or a short phrase. It matches whole words, case- and accent-folded:
"Standing" and "stánding" match "standing", "standingly" does not, and "every time"
matches "Every  time" or "every-time" but not "everything". An empty list finds nothing.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Sequence

#: A word, as an entry and a sentence are read: letters and digits, apart from what
#: separates them.
_WORD = re.compile(r"\w+")


def _words(text: str) -> tuple[str, ...]:
    """`text`'s words, case- and accent-folded."""
    folded = unicodedata.normalize("NFKD", text.casefold())
    plain = "".join(char for char in folded if not unicodedata.combining(char))
    return tuple(_WORD.findall(plain))


def _holds(words: Sequence[str], entry: Sequence[str]) -> bool:
    """Whether `entry`'s words come one after another in `words`."""
    size = len(entry)
    return any(tuple(words[at:at + size]) == tuple(entry)
               for at in range(len(words) - size + 1))


def found(text: str | None, entries: Iterable[str]) -> tuple[str, ...]:
    """Each of `entries` that `text` holds as whole words, in the order of `entries`,
    each once. An entry with no word in it is never found."""
    if not text:
        return ()
    words = _words(text)
    hits: dict[str, None] = {}
    for entry in entries:
        wanted = _words(entry)
        if wanted and _holds(words, wanted):
            hits.setdefault(entry, None)
    return tuple(hits)


def widens(sentence: str | None, entries: Iterable[str], *, said: str | None = None,
           asked: Iterable[str | None] = ()) -> tuple[str, ...]:
    """Each of `entries` that `sentence` holds and that neither `said`, the operator's
    words, nor any of `asked` holds: the question's or decision's sentence and the
    option chosen. A text that is None holds nothing."""
    entries = list(entries)
    given = found(sentence, entries)
    if not given:
        return ()
    elsewhere = {hit for text in (said, *asked) for hit in found(text, given)}
    return tuple(entry for entry in given if entry not in elsewhere)


def listed(entries: Sequence[str]) -> str:
    """`entries` quoted and joined for a sentence: `"a"`, `"a" and "b"`, `"a", "b" and
    "c"`."""
    quoted = [f'"{entry}"' for entry in entries]
    if len(quoted) < 2:
        return "".join(quoted)
    return f"{', '.join(quoted[:-1])} and {quoted[-1]}"


def warning(ruling_id: str, flagged: Sequence[str], *,
            carried_from: str | None = None) -> str | None:
    """The warning `rule` prints for the ruling `ruling_id` whose event holds `flagged`
    as `widens`, None when it holds none. A ruling that answers by an earlier ruling's
    sentence (`carried_from`, that ruling's reference) carries that ruling's flag, and
    the warning names it."""
    if not flagged:
        return None
    whose = ruling_id if carried_from is None else carried_from
    head = ("" if carried_from is None
            else f"{ruling_id} carries {carried_from}'s flag: ")
    fix = "the ruling" if carried_from is None else carried_from
    return (f"{head}{whose}'s sentence says {listed(flagged)}, which neither the "
            "operator's words nor the ask say. If the operator did not say it, correct "
            f"{fix} (--supersedes); if the operator's answer reads two ways, ask which "
            "one is meant.")


__all__ = ["found", "widens", "listed", "warning"]
