"""What a hook's matcher means in Claude Code, and what finds a name in a harness that reads
matchers by a rule of its own.

The two rules differ. Claude takes a matcher of letters, digits, `_`, `-`, spaces, `,` and `|`
alone for a list of whole names, split at `|` or `,`; the harness takes one of letters,
digits, `_` and `|` for such a list, split at `|`. Each takes any other for a pattern that may
be found anywhere in a name. (Claude has events whose matcher it reads more narrowly, a
changed file's for one; no harness here starts a hook on those.) So `Edit, Write` is two names
there and a pattern that finds nothing here.

An MCP tool has another name there too: Claude keeps a `-` of its server's or its own name,
and the harness writes `_`. A pattern doesn't say which tools it was written for, so
`mcp_names` writes out names it finds, one for each way through it, and asks of each.
"""

from __future__ import annotations

import re
from collections.abc import Callable

#: A matcher Claude reads as a list, and one a harness does.
_CLAUDE_LIST = re.compile(r"[A-Za-z0-9_\-, |]+")
_LIST = re.compile(r"[A-Za-z0-9_|]+")
#: What a pattern may hold in Claude and not in a harness that has no such patterns.
_LOOKS_AROUND = re.compile(r"\(\?<?[=!]|\\[1-9]")
#: How often a piece of a pattern may stand there, with the least number where it has one.
_REPEAT = re.compile(r"(?:[*+?]|\{(\d+)(?:,\d*)?\})[+?]?")
#: An MCP tool's name in Claude.
_MCP_NAME = re.compile(r"mcp__[A-Za-z0-9_-]+__[A-Za-z0-9_-]+")
#: What may stand around a text a pattern finds in an MCP tool's name.
_AROUND = [(before, after) for before in ("", "mcp__", "mcp__server", "mcp__server__")
           for after in ("", "tool", "__tool")]
#: Names of no server in particular, without a `-` and with one.
_ANY_MCP = ("mcp__server__tool", "mcp__my-server__my-tool")


def listed(matcher: str) -> list[str] | None:
    """The names `matcher` lists in Claude; None when it is a pattern or means every name."""
    if matcher in ("", "*") or not _CLAUDE_LIST.fullmatch(matcher):
        return None
    return list(dict.fromkeys(filter(None, map(str.strip, re.split(r"[|,]", matcher)))))


def has_commas(matcher: str) -> bool:
    """Whether Claude reads `matcher` as a list for a character no harness's list has: a
    comma or a space."""
    return listed(matcher) is not None and ("," in matcher or " " in matcher)


def meaning(matcher: str) -> Callable[[str], bool]:
    """What tells whether `matcher`, one a harness can read (`finder`), means a name in
    Claude."""
    names = listed(matcher)
    return _found_in(matcher) if names is None else names.__contains__


def finder(matcher: str) -> Callable[[str], bool] | None:
    """What tells whether `matcher` finds a name in a harness; None when it is a pattern
    the harness can't read."""
    if _LIST.fullmatch(matcher):
        return matcher.split("|").__contains__
    if _LOOKS_AROUND.search(matcher):
        return None
    try:
        return _found_in(matcher)
    except re.error:
        return None


def _found_in(matcher: str) -> Callable[[str], bool]:
    if matcher in ("", "*"):
        return lambda name: True
    pattern = re.compile(matcher)
    return lambda name: pattern.search(name) is not None


def own_name(name: str) -> str:
    """The name a harness gives the MCP tool that is `name` in Claude, each character but
    letters, digits and `_` as `_`; any other name as it is."""
    return re.sub(r"[^A-Za-z0-9_]", "_", name) if _MCP_NAME.fullmatch(name) else name


def mcp_names(matcher: str) -> list[str]:
    """MCP tools `matcher` means, by Claude's names: each it lists, or for a pattern some
    that differ in every way it leaves open."""
    names = listed(matcher)
    if names is None:
        texts = _ways(matcher)
        names = [*_ANY_MCP, *(before + text + after for text in texts
                              for before, after in _AROUND)]
    means = meaning(matcher)
    return [n for n in dict.fromkeys(names) if _MCP_NAME.fullmatch(n) and means(n)]


def for_both(matcher: str) -> str:
    """`matcher` written so that a harness finds by it what Claude means by it: a list with
    `|` alone, each MCP tool by both its names; a pattern with `[-_]` for each `-`."""
    names = listed(matcher)
    if names is not None:
        return "|".join(dict.fromkeys(n for name in names for n in (name, own_name(name))))
    return re.sub(r"\\[^-]|\[\^?\]?(?:\\.|[^\]\\])*\]|\\?-",
                  lambda found: "[-_]" if found[0] in ("-", "\\-") else found[0], matcher)


# -- a pattern, written out ----------------------------------------------------------------

def _ways(pattern: str) -> list[str]:
    """Texts `pattern` may find, from its first choice at each place and each other choice
    at one place. They are to be asked of the pattern itself: what this reads too simply (an
    anchor, a boundary) only makes one that it doesn't find."""
    texts, end = _either(pattern, 0)
    return texts if end >= len(pattern) else []


def _either(pattern: str, at: int) -> tuple[list[str], int]:
    """The texts of the alternatives from `at` to a `)` or the end, and where that is."""
    out: list[str] = []
    while True:
        places: list[list[str]] = []
        while at < len(pattern) and pattern[at] not in "|)":
            texts, at = _piece(pattern, at)
            if repeat := _REPEAT.match(pattern, at):
                at, least = repeat.end(), int(repeat[1] or 1)
                texts = [text * max(1, min(least, 99)) for text in texts]
                texts += [""] if repeat[0][0] in "*?" or repeat[1] == "0" else []
            places.append(texts or [""])
        first = [texts[0] for texts in places]
        out.append("".join(first))
        out += ["".join([*first[:i], other, *first[i + 1:]])
                for i, texts in enumerate(places) for other in texts[1:]]
        if pattern[at:at + 1] != "|":
            return out, at
        at += 1


def _piece(pattern: str, at: int) -> tuple[list[str], int]:
    """The texts of the one piece of `pattern` at `at`, and where it ends."""
    char = pattern[at]
    if char == "(":
        head = re.compile(r"\((?:\?(?:P?<\w+>|[a-zA-Z-]*:))?").match(pattern, at)
        texts, end = _either(pattern, head.end())
        return texts, end + 1
    if char == "[":
        found = re.compile(r"\[\^?\]?(?:\\.|[^\]\\])*\]").match(pattern, at)
        return (_accepted(found[0]), found.end()) if found else ([], at + 1)
    if char == "\\":
        char = pattern[at + 1:at + 2]
        return (_accepted("\\" + char) if char in "dDsSwW" else [""] if char in "bBAzZ"
                else [char]), at + 2
    return (["x", "-"] if char == "." else [""] if char in "^$" else [char]), at + 1


def _accepted(one: str) -> list[str]:
    """A character `one`, a class, takes, and `-` too where it takes that and no `_`."""
    takes = [c for c in "xaXA019_-" if re.fullmatch(one, c)]
    return takes[:1] + ["-"] * ("-" in takes[1:] and "_" not in takes)


__all__ = ["listed", "has_commas", "meaning", "finder", "own_name", "mcp_names", "for_both"]
