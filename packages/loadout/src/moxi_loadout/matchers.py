"""What a hook's matcher means in Claude Code, and what finds a name in a harness that reads
matchers by a rule of its own.

The two rules differ. Claude takes a matcher of letters, digits, `_`, `-`, spaces, `,` and `|`
alone for a list of whole names, split at `|` or `,`; the harness takes one of letters,
digits, `_` and `|` for such a list, split at `|`. Each takes any other for a pattern that may
be found anywhere in a name. (Claude has events whose matcher it reads more narrowly, a
changed file's for one; no harness here starts a hook on those.) So `Edit, Write` is two names
there and a pattern that finds nothing here.

An MCP tool has another name there too: Claude keeps a `-` of its server's or its own name,
and the harness writes `_`. Which tools there are, nobody can list, so `mcp_calls` asks a
pattern of every name an MCP tool can have (`moxi_loadout.patterns`). What it says of them is
certain. Where it can't be, because a pattern has a form the two may read differently or is
too large to follow, everything here that reads the pattern raises `patterns.Unsure`.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from functools import lru_cache
from typing import NamedTuple

from moxi_loadout import patterns

#: A matcher Claude reads as a list, and one a harness does.
_CLAUDE_LIST = re.compile(r"[A-Za-z0-9_\-, |]+")
_LIST = re.compile(r"[A-Za-z0-9_|]+")
#: An MCP tool's name in Claude.
_MCP_NAME = re.compile(r"mcp__[A-Za-z0-9_-]+__[A-Za-z0-9_-]+")


class McpCalls(NamedTuple):
    """What becomes of the MCP servers' calls: whether any there can be `arrives`, and the
    tools, by Claude's names, that are `lost`: those of a list, or for a pattern one of
    them. None lost is certain, and so is none arriving."""

    arrives: bool
    lost: list[str]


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
    return _found_by(matcher) if names is None else names.__contains__


def finder(matcher: str) -> Callable[[str], bool] | None:
    """What tells whether `matcher` finds a name in a harness; None when it is a pattern
    the harness can't read."""
    if _LIST.fullmatch(matcher):
        return matcher.split("|").__contains__
    if listed(matcher) is not None:   # its `|` alone is more than plain text in a pattern
        return lambda name: any(text in name for text in matcher.split("|"))
    try:
        return _found_by(matcher)
    except patterns.Unreadable:
        return None


def _found_by(matcher: str) -> Callable[[str], bool]:
    return (lambda name: True) if matcher in ("", "*") else _pattern(matcher).found_in


@lru_cache(maxsize=16)
def _pattern(matcher: str) -> patterns.Pattern:
    return patterns.Pattern(matcher)


def own_name(name: str) -> str:
    """The name a harness gives the MCP tool that is `name` in Claude, each character but
    letters, digits and `_` as `_`; any other name as it is."""
    return re.sub(r"[^A-Za-z0-9_]", "_", name) if _MCP_NAME.fullmatch(name) else name


def mcp_calls(matcher: str, written: str) -> McpCalls:
    """What becomes of the MCP servers' calls when `written` stands in the harness's file for
    `matcher`. A call that `matcher` means in Claude is lost when `written` doesn't find it
    in the harness, or doesn't mean it in Claude."""
    names = listed(matcher)
    if names is not None:
        names, finds = [n for n in names if _MCP_NAME.fullmatch(n)], finder(written)
        lost = [name for name in names if not finds(own_name(name))]
        return McpCalls(len(lost) < len(names) or _finds_an_mcp_tool(written), lost)
    if matcher in ("", "*"):
        return McpCalls(arrives=True, lost=[])
    asked = [(_pattern(matcher), False), (_pattern(written), True)]
    if written != matcher:
        asked.append((_pattern(written), False))
    answers = patterns.answers(asked)
    return McpCalls(any(found for _, found, *_ in answers), [
        name for (means, *found), name in answers.items() if means and not all(found)][:1])


def means_mcp(matcher: str) -> bool:
    """Whether any MCP tool's Claude name matches, including names with hyphens."""
    if matcher in ("", "*"):
        return True
    if (names := listed(matcher)) is not None:
        return any(map(_MCP_NAME.fullmatch, names))
    return (True,) in patterns.answers([(_pattern(matcher), False)])


def _finds_an_mcp_tool(matcher: str) -> bool:
    """Whether `matcher`, a list of Claude's, finds any MCP tool in a harness."""
    if _LIST.fullmatch(matcher):
        return any(map(_MCP_NAME.fullmatch, matcher.split("|")))
    return any(re.fullmatch(r"\w*", text) for text in matcher.split("|"))   # a tool may hold it


def for_both(matcher: str) -> str:
    """`matcher` written so that a harness finds by it what Claude means by it: a list with
    `|` alone, each MCP tool by both its names; a pattern with `[-_]` for each `-`."""
    names = listed(matcher)
    if names is not None:
        return "|".join(dict.fromkeys(n for name in names for n in (name, own_name(name))))
    return re.sub(r"\\[^-]|\[\^?\]?(?:\\.|[^\]\\])*\]|\\?-",
                  lambda found: "[-_]" if found[0] in ("-", "\\-") else found[0], matcher)


__all__ = ["McpCalls", "listed", "has_commas", "meaning", "finder", "own_name", "mcp_calls",
           "for_both", "means_mcp"]
