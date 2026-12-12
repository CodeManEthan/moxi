"""Tags: short index words a ruling or a question carries, which pull related rulings
together.

A tag is lower-case letters, digits and `-`, starting with a letter or digit, at most
`TAG_MAX_CHARS` characters. A ruling or a question carries none to `MAX_TAGS`, in the
order given, each once. No tag is shipped or reserved: the words are each project's own.

A tag is the recorder's index, not the operator's words: it never decides whether
something is a ruling, and never changes what one says or applies to. A ruling is
never refused for carrying none.

`parse` reads a comma-separated list as `--tags` takes it, `checked` a list as a data
block or a caller gives it, and both raise `BadArgument` naming the fix. `problems` says
what is wrong with a list without raising. `merged` joins lists in order, each tag
once; `of` reads the tags an event or a block holds; `shown` prints them.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping

from .errors import BadArgument

#: The most characters a tag has.
TAG_MAX_CHARS = 32
#: The most tags a ruling or a question carries.
MAX_TAGS = 8
#: One tag: lower-case letters, digits and `-`, starting with a letter or digit.
TAG = re.compile(r"[a-z0-9][a-z0-9-]*")
#: The fix of a list that can't be read, as a command line gives one.
FIX = (f"give up to {MAX_TAGS} tags, each once, separated by commas: lower-case "
       f"letters, digits and -, starting with a letter or digit, at most "
       f"{TAG_MAX_CHARS} characters, as --tags comms,page-acts")


def _wrong(tag: object) -> str | None:
    """What is wrong with one tag, or None when it is one."""
    if not isinstance(tag, str):
        return f"{tag!r} is not a word"
    if not tag:
        return "a tag is empty"
    if len(tag) > TAG_MAX_CHARS:
        return f"{tag!r} is {len(tag)} characters, past the {TAG_MAX_CHARS} a tag has"
    if not TAG.fullmatch(tag):
        lowered = tag.strip().lower()
        hint = (f"; write it {lowered!r}" if lowered != tag and TAG.fullmatch(lowered)
                else "")
        return (f"{tag!r} is not a tag: lower-case letters, digits and -, starting "
                f"with a letter or digit{hint}")
    return None


def problems(tags: Iterable[object]) -> list[str]:
    """Everything wrong with `tags` as one ruling's or one question's: a tag that is not
    one, a tag given twice, more than `MAX_TAGS`. Empty when they can be carried."""
    tags = list(tags)
    found = [wrong for wrong in map(_wrong, tags) if wrong is not None]
    twice = sorted({tag for tag in tags if isinstance(tag, str) and tags.count(tag) > 1})
    found += [f"{tag!r} is given twice" for tag in twice]
    if len(tags) > MAX_TAGS:
        found.append(f"{len(tags)} tags are given, past the {MAX_TAGS} one carries")
    return found


def checked(tags: Iterable[object], *, where: str = "--tags") -> tuple[str, ...]:
    """`tags`, a list as a data block or a caller gives it, in the order given. Raises
    `BadArgument`, naming `where` they came from, for anything `problems` finds."""
    tags = list(tags)
    found = problems(tags)
    if found:
        raise BadArgument(f"{where} can't be carried: {'; '.join(found)}", FIX)
    return tuple(tags)


def parse(text: str, *, flag: str = "--tags") -> tuple[str, ...]:
    """The tags of `text`, a comma-separated list as `flag` takes it, in the order
    given; none for an empty or blank `text`. Space around a tag is dropped. Raises
    `BadArgument` for anything `problems` finds, an empty entry among them."""
    if not text.strip():
        return ()
    return checked([part.strip() for part in text.split(",")], where=f"{flag} {text!r}")


def merged(*lists: Iterable[str]) -> tuple[str, ...]:
    """The tags of `lists`, in order, each once."""
    return tuple(dict.fromkeys(tag for one in lists for tag in one))


def of(held: Mapping | None) -> tuple[str, ...]:
    """The tags `held`, an event or a block's table, carries under `tags`; none when it
    carries no list. A value that is not a word is left out, so an event written by
    another version still reads."""
    value = None if held is None else held.get("tags")
    if not isinstance(value, list | tuple):
        return ()
    return tuple(one for one in value if isinstance(one, str))


def shown(tags: Iterable[str]) -> str:
    """`tags` as a line prints them, `a, b`, or `none`."""
    return ", ".join(tags) or "none"


__all__ = [
    # keep-sorted start
    "FIX",
    "MAX_TAGS",
    "TAG",
    "TAG_MAX_CHARS",
    "checked",
    "merged",
    "of",
    "parse",
    "problems",
    "shown",
    # keep-sorted end
]
