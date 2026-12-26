"""Which calls a hook of the manifest's gets in a harness that isn't Claude Code, and what of
them it doesn't get as Claude gives it.

A hook is written to Claude's contract: Claude's event and tool names, and Claude's fields
on stdin. A matcher is a pattern, so it is never compared as text: it is asked which of
Claude's tools it means, and which of the harness's calls it finds, by the one rule both
follow. The harness's side is in the table (`moxi_loadout.takes`), from runs.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from typing import NamedTuple

from moxi_loadout import takes

#: The events whose matcher is asked of a tool's name.
TOOL_EVENTS = ("PermissionRequest", "PostToolUse", "PostToolUseFailure", "PreToolUse")
#: The events that take no matcher.
_NO_MATCHER = ("Stop", "UserPromptSubmit")
#: A matcher of names alone, each of them whole.
_NAMES = re.compile(r"[A-Za-z0-9_|]+")
#: What a pattern may hold in Claude and not in a harness that has no such patterns.
_LOOKS_AROUND = re.compile(r"\(\?<?[=!]|\\[1-9]")
#: An MCP tool of no server in particular.
_SOME_MCP = "mcp__server__tool"


class Reach(NamedTuple):
    """What of a hook's calls reaches it: `partly` says what doesn't, and `off` why none
    does. Both are empty when each arrives as in Claude."""

    partly: str = ""
    off: str = ""


def reach(harness: str, hook: Mapping) -> Reach:
    """What of the calls the manifest's `hook` means reaches it in `harness`."""
    row = takes.ROWS[harness]
    event, matcher = hook["event"], hook.get("matcher") or ""
    if not row.events:
        return Reach()
    if event not in row.events:
        return Reach(off=f"{harness} starts no hook on {event}")
    said: list[str] = []
    if event not in _NO_MATCHER:
        finds = finder(matcher)
        if finds is None:
            return Reach(off=f"{harness} can't read the matcher {matcher}, and leaves the "
                             "hook out")
        if event in TOOL_EVENTS:
            said, any_reaches = _calls(row, matcher, finds)
            if not any_reaches:
                return Reach(off=_none_reaches(row, matcher, finds))
        elif unshown := _unshown(row.event_values.get(event), matcher, finds):
            said = [f"no run has shown {harness} start it on {_listed(unshown)}"]
    limit = row.hook_limits.get(event)
    if limit is not None and (hook.get("timeout") or 0) > limit:
        said.append(f"{harness} stops it after {limit} s")
    return Reach("; ".join(said))


def finder(matcher: str) -> Callable[[str], bool] | None:
    """What tells whether `matcher` finds a name: every name when it is empty or `*`, the
    names it lists when it holds nothing else, else each its pattern is found in. None when
    it is a pattern a harness can't read."""
    if matcher in ("", "*"):
        return lambda name: True
    if _NAMES.fullmatch(matcher):
        return matcher.split("|").__contains__
    if _LOOKS_AROUND.search(matcher):
        return None
    try:
        pattern = re.compile(matcher)
    except re.error:
        return None
    return lambda name: pattern.search(name) is not None


def _calls(row: takes.Takes, matcher: str, finds) -> tuple[list[str], bool]:
    """What of the tool calls `matcher` means doesn't arrive as in Claude, and whether any
    arrives at all."""
    gaps, lost, any_reaches = [], [], False
    for tool in row.tools:
        if tool.claude == (takes.MCP,):
            any_reaches |= finds(_SOME_MCP) or "mcp__" in matcher
            continue
        meant = [name for name in _claude_names(tool)
                 if name not in row.by_shell and finds(name)]
        if any(map(finds, tool.hook_names)):
            any_reaches = True
            if meant and tool.hook_gap:
                gaps.append(tool.hook_gap)
        else:
            lost += [name for name in meant if name in tool.claude] or meant[:1]
    if files := [name for name in row.by_shell if finds(name)]:
        gaps.append(_through_shell(row, files))
    if lost:
        gaps.append(f"{_listed(lost)} calls don't reach it")
    return gaps, any_reaches


def _none_reaches(row: takes.Takes, matcher: str, finds) -> str:
    files = [name for name in row.by_shell if finds(name)]
    if files:
        return _through_shell(row, files)
    return f"no call in {row.name} starts a hook on {matcher}"


def _through_shell(row: takes.Takes, files: list[str]) -> str:
    return (f"{_listed(files)} calls don't reach it, since {row.name} reads and searches "
            "files through its shell")


def _claude_names(tool: takes.Tool) -> list[str]:
    """Every name of Claude's for what `tool` does, the table's first."""
    others = {**takes.CLAUDE_ALIASES, **takes.CLAUDE_PARTS}
    return [*tool.claude, *(name for name, whole in others.items() if whole in tool.claude)]


def _unshown(shown: tuple[str, ...] | None, matcher: str, finds) -> list[str]:
    """The values `matcher` names that no run has shown, of an event with `shown` ones."""
    if shown is None or matcher in ("", "*"):
        return []
    if _NAMES.fullmatch(matcher):
        return [value for value in matcher.split("|") if value not in shown]
    return [] if any(map(finds, shown)) else [matcher]


def _listed(words: list[str]) -> str:
    *first, last = words
    return f"{', '.join(first)} and {last}" if first else last


__all__ = ["TOOL_EVENTS", "Reach", "reach", "finder"]
