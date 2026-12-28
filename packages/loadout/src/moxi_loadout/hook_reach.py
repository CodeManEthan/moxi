"""Which calls a hook of the manifest's gets in a harness that isn't Claude Code, and what of
them it doesn't get as Claude gives it.

A hook is written to Claude's contract: Claude's event and tool names, and Claude's fields
on stdin. What its matcher means is asked by Claude's rule, and what it finds by the
harness's (`moxi_loadout.matchers`); each name it means and doesn't find is lost there, and
the reason says so. Where loadout can't tell what a pattern finds, the hook is placed and the
reason says that. The harness's side is in the table (`moxi_loadout.takes`), from runs.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import NamedTuple

from moxi_loadout import matchers, patterns, takes

#: The events whose matcher is asked of a tool's name.
TOOL_EVENTS = ("PermissionRequest", "PostToolUse", "PostToolUseFailure", "PreToolUse")
#: The events that take no matcher.
_NO_MATCHER = ("Stop", "UserPromptSubmit")
#: The MCP tools a pattern means and doesn't find, which has no name for them.
_HYPHENED = "an MCP server or tool with a - in its name"


class Reach(NamedTuple):
    """What of a hook's calls reaches it: `partly` says what doesn't, or that loadout can't
    tell, and `off` why none does. Both are empty when each arrives as in Claude. `mendable`
    says that another matcher would bring it more of them; the reason then gives it."""

    partly: str = ""
    off: str = ""
    mendable: bool = False


class _Found(NamedTuple):
    """What becomes of the names a matcher means: those `lost`, whether any call `arrives`,
    and what else to say of the ones that do or can't (`gaps`). `unsure` says that loadout
    can't tell it of the MCP tools."""

    lost: list[str]
    arrives: bool
    gaps: list[str]
    unsure: bool = False


def reach(harness: str, hook: Mapping) -> Reach:
    """What of the calls the manifest's `hook` means reaches it in `harness`."""
    row = takes.ROWS[harness]
    event, matcher = hook["event"], hook.get("matcher") or ""
    if not row.events:
        return Reach()
    if event not in row.events:
        return Reach(off=f"{harness} starts no hook on {event}")
    said: list[str] = []
    mendable = False
    if event not in _NO_MATCHER:
        ask = _calls if event in TOOL_EVENTS else _values
        other = matchers.for_both(matcher)
        try:
            if matchers.finder(matcher) is None:
                return Reach(off=f"{harness} can't read the matcher {matcher}, and leaves the "
                                 "hook out")
            found = ask(row, event, matcher, matcher)
        except patterns.Unsure:
            other, found = matcher, _Found([], arrives=True, gaps=[
                f"loadout can't tell which calls in {harness} start a hook on {matcher}"])
        still = ask(row, event, matcher, other) if found.lost and not found.unsure else found
        if still.unsure:   # nothing is offered that may lose calls
            still = found
        mended = [name for name in found.lost if name not in still.lost]
        mendable = bool(mended)
        said = [_lost_line(row, event, matcher, mended, other)] if mended else []
        said += found.gaps
        if still.lost and (found.arrives or mended or _HYPHENED in still.lost):
            said.append(_lost_line(row, event, matcher, still.lost))
        if not found.arrives:
            none = f"no call in {harness} starts a hook on {matcher}"
            return Reach(off="; ".join(said) or none, mendable=mendable)
    limit = row.hook_limits.get(event)
    if limit is not None and (hook.get("timeout") or 0) > limit:
        said.append(f"{harness} stops it after {limit} s")
    return Reach("; ".join(said), mendable=mendable)


def _calls(row: takes.Takes, event: str, matcher: str, written: str) -> _Found:
    """What becomes of the tool calls `matcher` means in Claude when `written` stands in the
    harness's file."""
    means, finds = matchers.meaning(matcher), matchers.finder(written)
    every = all(means(name) for tool in row.tools if not tool.part for name in tool.claude
                if name != takes.MCP)
    lost, gaps, arrives, unsure = [], [], False, False
    for tool in row.tools:
        if tool.claude == (takes.MCP,):
            try:
                mcp = matchers.mcp_calls(matcher, written)
            except patterns.Unsure:
                arrives = unsure = True
                gaps.append(f"loadout can't tell which MCP tools' calls in {row.name} start a "
                            f"hook on {matcher}")
                continue
            arrives |= mcp.arrives
            lost += mcp.lost if matchers.listed(matcher) is not None \
                else [_HYPHENED] * bool(mcp.lost)
            continue
        meant = [name for name in claude_names(tool)
                 if name not in row.by_shell and means(name)]
        if any(map(finds, tool.hook_names)):
            arrives = True
            if meant and tool.hook_gap:
                gaps.append(tool.hook_gap)
        elif not (every and tool.part):   # each whole tool speaks for its parts there
            lost += [name for name in meant if name in tool.claude] or meant[:1]
    if files := [name for name in row.by_shell if means(name)]:
        gaps.append(f"{_listed(files)} calls don't reach it, since {row.name} reads and "
                    "searches files through its shell")
    return _Found(lost, arrives, list(dict.fromkeys(gaps)), unsure)


def _values(row: takes.Takes, event: str, matcher: str, written: str) -> _Found:
    """`_calls` for an event whose matcher is asked of a value, such as how a session
    started, and not of a tool's name."""
    finds, names = matchers.finder(written), matchers.listed(matcher)
    lost = [name for name in names or () if not finds(name)]
    unshown = _unshown(row, event, matcher, finds)
    return _Found(lost, names is None or len(lost) < len(names), [
        f"no run has shown {row.name} start it on {_listed(unshown)}"] if unshown else [])


def _lost_line(row: takes.Takes, event: str, matcher: str, names: list[str],
               other: str = "") -> str:
    """What says that `names` don't reach the hook, and why where the way `matcher` is
    written is why; and that the matcher `other` finds them, when there is one."""
    named = [name for name in names if name != _HYPHENED]
    if event in TOOL_EVENTS:
        what = [f"{_listed(named)} calls"] if named else []
        what += [f"calls to {_HYPHENED}"] if _HYPHENED in names else []
        line = f"{' and '.join(what)} don't reach it"
    else:
        line = f"{event} on {_listed(named)} doesn't reach it"
    whys = []
    if other and matchers.has_commas(matcher):
        whys.append(f"{row.name} splits a matcher at | alone, with no spaces")
    if any(name == _HYPHENED or matchers.own_name(name) != name for name in names):
        whys.append(f"{row.name} has _ for each - in an MCP tool's name")
    line += f", since {', and '.join(whys)}" if whys else ""
    return line + (f": write its matcher as {other}, which finds them in Claude and "
                   f"{row.name}" if other else "")


def claude_names(tool: takes.Tool) -> list[str]:
    """Every name of Claude's for what `tool` does, the table's first."""
    return [*tool.claude, *(name for name, whole in takes.CLAUDE_ALIASES.items()
                            if whole in tool.claude)]


def _unshown(row: takes.Takes, event: str, matcher: str,
             finds: Callable[[str], bool]) -> list[str]:
    """What `matcher` finds that no run has shown to start a hook on `event`, where the row
    has the values shown: those of a list, or for a pattern those of Claude's, and itself
    where it finds none at all. One that finds them all is as good as no matcher."""
    shown, values = row.event_values.get(event), takes.CLAUDE_VALUES.get(event, ())
    if shown is None or matcher in ("", "*"):
        return []
    if (names := matchers.listed(matcher)) is not None:
        return [name for name in names if name not in shown and finds(name)]
    found = [value for value in values if finds(value)]
    if len(found) == len(values):
        return []
    return [value for value in found if value not in shown] if found else [matcher]


def _listed(words: list[str]) -> str:
    *first, last = words
    return f"{', '.join(first)} and {last}" if first else last


__all__ = ["TOOL_EVENTS", "Reach", "claude_names", "reach"]
