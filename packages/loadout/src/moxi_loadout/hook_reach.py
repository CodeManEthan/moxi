"""Which calls a hook of the manifest's gets in a harness that isn't Claude Code, and what of
them it doesn't get as Claude gives it.

A hook is written to Claude's contract: Claude's event and tool names, and Claude's fields
on stdin. What its matcher means is asked by Claude's rule, and what it finds by the
harness's (`moxi_loadout.matchers`); each name it means and doesn't find is lost there, and
the reason says so. Where loadout can't tell what a pattern finds, the hook is placed and the
reason says that. The harness's side is in the table (`moxi_loadout.takes`), from runs.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Mapping
from typing import NamedTuple

from moxi_loadout import grok_calls, hook_calls, matchers, patterns, takes

#: The events whose matcher is asked of a tool's name.
TOOL_EVENTS = hook_calls.TOOL_EVENTS
#: The MCP tools a pattern means and doesn't find, which has no name for them.
_HYPHENED = "an MCP server or tool with a - in its name"
_GROK_PLAIN_MISSES = {"apply_patch", "grep_files", "monitor"}
_GROK_WINDOWS_UNSHOWN = ("Windows runs covered only Grok's normal tool set and did not "
                         "try every hook answer")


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


def reach(harness: str, hook: Mapping, *, platform: str = sys.platform,
          runner: bool | None = None) -> Reach:
    """What of the calls the manifest's `hook` means reaches it in `harness`."""
    row = takes.ROWS[harness]
    event, matcher = hook["event"], hook.get("matcher") or ""
    if not row.events:
        return Reach()
    if event not in row.events:
        if harness == "muse" and event in (off := takes.muse_calls.OFF_EVENTS):
            return Reach(off=off[event])
        if harness == "pi":
            from moxi_loadout import pi_calls

            if event in pi_calls.OFF_EVENTS:
                return Reach(off=pi_calls.OFF_EVENTS[event])
        if harness == "antigravity" and event in (off := takes.antigravity_calls.OFF_EVENTS):
            return Reach(off=off[event])
        return Reach(off=f"{harness} starts no hook on {event}")
    if harness == "muse":
        return _muse(row, event, matcher, platform)
    if harness == "pi":
        return _pi(row, event, matcher, platform)
    if harness == "antigravity":
        return _antigravity(event, matcher, platform)
    if row.tools is takes.GROK_TOOLS:
        return _grok(row, event, matcher, platform,
                     runner=platform != "win32" if runner is None else runner)
    said: list[str] = []
    mendable = False
    if event not in hook_calls.NO_MATCHER:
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


def _grok(row: takes.Takes, event: str, matcher: str, platform: str, *, runner: bool) -> Reach:
    """What Grok delivers with its own input or once the runner has translated it."""
    gaps = [grok_calls.EVENTS[event]] if grok_calls.EVENTS[event] else []
    if runner and platform == "win32":
        gaps.insert(0, _GROK_WINDOWS_UNSHOWN)
    if event in hook_calls.NO_MATCHER:
        if not runner:
            gaps.append("Grok starts Stop twice" if event == "Stop"
                        else "the hook receives Grok's own prompt input")
        return Reach(partly=_reason(gaps))
    try:
        means = matchers.meaning(matcher)
    except patterns.Unreadable:
        return Reach(off=f"Grok can't read the matcher {matcher}")
    except patterns.Unsure:
        if runner and event in TOOL_EVENTS:
            return Reach(partly=_reason([
                f"The runner refuses every Grok call on {event} because it can't translate {matcher}",
                "Write the matcher as a list of names",
            ]))
        return Reach(partly=f"Loadout can't tell which calls in Grok match {matcher}")
    try:
        if event in TOOL_EVENTS:
            return _grok_tools(event, matcher, means, gaps, platform, runner=runner)
        unshown = _grok_values(row, event, matcher, means)
    except patterns.Unsure:
        return Reach(partly=f"Loadout can't tell which calls in Grok match {matcher}")
    if unshown:
        gaps.append(f"Grok has not been shown to start {event} on {_listed(unshown)}")
    if not runner:
        gaps.append(_grok_raw_event(event))
    return Reach(partly=_reason(gaps))


def _grok_tools(event: str, matcher: str, means: Callable[[str], bool], gaps: list[str],
                platform: str, *, runner: bool) -> Reach:
    tools = [(own, row) for own, rows in grok_calls.CALLS.items() for row in rows
             if hook_calls.MCP not in row.names
             and row.matching(own, means, windows=platform == "win32")]
    mcp = matchers.means_mcp(matcher)
    every = matcher in ("", "*")
    if event == "PostToolUseFailure":
        if not mcp:
            return Reach(off="Only MCP errors start PostToolUseFailure in Grok")
        tools = []
    if not tools and not mcp:
        return Reach(off=f"No known Grok call matches {matcher}")
    if not runner:
        if every and event != "PostToolUseFailure":
            return Reach(partly=_reason([
                "Grok sends its own tool names and fields, including patch for apply_patch",
                "See Grok's manifest hooks in the Loadout README for the tool inputs",
            ]))
        missed = sorted({own for own, _ in tools} & _GROK_PLAIN_MISSES) if not every else []
        if missed:
            tools = [(own, call) for own, call in tools if own not in missed]
            line = f"{_listed(missed)} calls don't start this hook without the runner"
            if not tools and not mcp:
                return Reach(off=line)
            gaps.insert(0, line)
        if not every and not mcp and not any(
            any(means(name) for name in call.hits) or (call.native and means(own))
            for own, call in tools
        ):
            # A tool observed only under the wildcard is still worth naming in a
            # mixed matcher, but a matcher that starts none cannot install a guard.
            if all(own in ("monitor", "workflow") for own, _ in tools):
                return Reach(off=f"No Grok call starts a hook on {matcher} without the runner")
            gaps.append("Grok may skip this matcher")
        gaps.insert(int(bool(missed)), _grok_raw_calls(tools, mcp=mcp, windows=platform == "win32"))
    else:
        if mcp:
            gaps.append("Grok's runner can't provide Claude's mcp_server field")
        gaps.extend(call.gap for own, call in tools if call.gap
                    and (own != "monitor" or not means("Bash")))
        if platform == "win32" and any("Bash" in call.names for _, call in tools):
            gaps.insert(1, "Grok sends PowerShell commands to the hook")
    return Reach(partly=_reason(gaps))


def _grok_raw_calls(tools: list[tuple[str, grok_calls.Call]], *, mcp: bool,
                    windows: bool) -> str:
    names: dict[str, set[str]] = {}
    for own, call in tools:
        names.setdefault(own, set()).update(raw if raw == field else f"{raw} for {field}"
                                            for raw, field in call.fields.items())
    calls = [f"{name} ({', '.join(sorted(fields))})" if fields else name
             for name, fields in sorted(names.items())]
    if mcp:
        calls.append("server__tool (server fields in tool_input or arguments)")
    shell = " and reads PowerShell in command" if windows and any(
        "Bash" in call.names for _, call in tools) else ""
    return f"Use Grok's tool names and fields in the guard: {', '.join(calls)}{shell}"


def _muse(row: takes.Takes, event: str, matcher: str, platform: str) -> Reach:
    """What Muse delivers once the runner has put it in Claude's terms."""
    from moxi_loadout import muse_calls

    gaps = [muse_calls.EVENTS[event]] if muse_calls.EVENTS[event] else []
    if event in hook_calls.NO_MATCHER:
        return Reach(partly=_reason(gaps, "Muse"))
    if event in ("SubagentStart", "SubagentStop") and matcher not in ("", "*"):
        return Reach(off=f"Muse gives no agent type at {event}, so a matcher on it finds no "
                         "subagent there")
    try:
        means = matchers.meaning(matcher)
    except patterns.Unreadable:
        return Reach(off=f"Muse can't read the matcher {matcher}")
    except patterns.Unsure:
        if event in TOOL_EVENTS:
            return Reach(partly=_reason([
                f"The runner refuses every Muse call on {event} because it can't translate {matcher}",
                "Write the matcher as a list of names",
            ], "Muse"))
        return Reach(partly=f"Loadout can't tell which calls in Muse match {matcher}")
    if event not in TOOL_EVENTS:
        try:
            unshown = _grok_values(row, event, matcher, means)
        except patterns.Unsure:
            return Reach(partly=f"Loadout can't tell which calls in Muse match {matcher}")
        if unshown:
            gaps.append(f"Muse has not been shown to start {event} on {_listed(unshown)}")
        return Reach(partly=_reason(gaps, "Muse"))
    windows = platform == "win32"
    other = muse_calls.SHELLS["posix" if windows else "win32"]
    tools = [(own, call) for own, call in muse_calls.CALLS.items()
             if own not in other[::2] and call.matching(own, means, windows=windows)]
    mcp = matchers.means_mcp(matcher)
    lost = [own for own, claude in muse_calls.NO_HOOK.items() if means(claude)]
    if not tools and not mcp:
        if lost:
            return Reach(off=f"Muse starts no hook for {_listed(lost)}")
        return Reach(off=f"No known Muse call matches {matcher}")
    if windows and any("Bash" in call.names for _, call in tools):
        gaps.insert(0, "Muse sends PowerShell commands to the hook")
    if means("Bash"):
        gaps.append("Text typed into a shell that is already running doesn't reach it")
    if lost:
        gaps.append(f"Muse starts no hook for {_listed(lost)}")
    if mcp:
        gaps.append("The runner can't give Claude's mcp_server field, nor always tell a - "
                    "from a _ in a server's name")
    gaps.extend(call.gap for own, call in tools if call.gap
                and (own != "monitor" or not means("Bash")))
    return Reach(partly=_reason(gaps, "Muse"))


def _pi(row: takes.Takes, event: str, matcher: str, platform: str) -> Reach:
    """What Pi delivers once loadout's extension and the runner have translated it."""
    from moxi_loadout import pi_calls

    gaps = [pi_calls.EVENTS[event]] if pi_calls.EVENTS[event] else []
    if event in hook_calls.NO_MATCHER:
        return Reach(partly=_reason(gaps, "Pi"))
    try:
        means = matchers.meaning(matcher)
    except patterns.Unreadable:
        return Reach(off=f"Pi can't read the matcher {matcher}")
    except patterns.Unsure:
        if event in TOOL_EVENTS:
            return Reach(partly=_reason([
                f"The runner refuses every Pi call on {event} because it can't translate "
                f"{matcher}",
                "Write the matcher as a list of names",
            ], "Pi"))
        return Reach(partly=f"Loadout can't tell which calls in Pi match {matcher}")
    if event not in TOOL_EVENTS:
        try:
            unshown = _grok_values(row, event, matcher, means)
        except patterns.Unsure:
            return Reach(partly=f"Loadout can't tell which calls in Pi match {matcher}")
        if unshown:
            gaps.append(f"Pi has not been shown to start {event} on {_listed(unshown)}")
        return Reach(partly=_reason(gaps, "Pi"))
    windows = platform == "win32"
    tools = [(own, call) for own, call in pi_calls.CALLS.items()
             if call.matching(own, means, windows=windows)]
    mcp = matchers.means_mcp(matcher)
    if not tools and not mcp:
        # A name Pi's table doesn't know keeps its own name for the runner, and a
        # pattern's reach over those names can't be proven here: neither reads off.
        names = hook_calls.matcher_names(matcher)
        known = {name for call in pi_calls.CALLS.values() for name in call.names}
        known |= set(pi_calls.CALLS) | set(takes.CLAUDE_ONLY) | set(takes.CLAUDE_ALIASES)
        if names is None or any(name not in known for name in names):
            gaps.append("The runner judges Pi tools loadout's table doesn't know "
                        "under their own names")
            return Reach(partly=_reason(gaps, "Pi"))
        return Reach(off=f"No known Pi call matches {matcher}")
    gaps.extend(call.gap for _, call in tools if call.gap)
    if mcp:
        gaps.append("The runner can't give Claude's mcp_server field")
    return Reach(partly=_reason(gaps, "Pi"))


def _antigravity(event: str, matcher: str, platform: str) -> Reach:
    """What agy delivers once the runner has put it in Claude's terms."""
    from moxi_loadout import antigravity_calls as calls

    harness = "Antigravity"
    gaps = [calls.EVENTS[event]]
    if platform == "win32":
        gaps.append(f"Antigravity's hooks have been shown only with {calls.SHOWN}")
    if event in hook_calls.NO_MATCHER:
        return Reach(partly=_reason(gaps, harness))
    if event not in TOOL_EVENTS:
        if matcher not in ("", "*"):
            return Reach(off=f"Antigravity's {event} input names no source, so a matcher there "
                             "finds nothing")
        return Reach(partly=_reason(gaps, harness))
    try:
        means = matchers.meaning(matcher)
    except patterns.Unreadable:
        return Reach(off=f"Antigravity can't read the matcher {matcher}")
    except patterns.Unsure:
        return Reach(partly=_reason([
            f"The runner refuses every Antigravity call on {event} because it can't translate "
            f"{matcher}",
            "Write the matcher as a list of names",
        ], harness))
    windows = platform == "win32"
    tools = [(own, call) for own, call in calls.CALLS.items()
             if call.names and call.matching(own, means, windows=windows)]
    own_names = [own for own, call in calls.CALLS.items() if not call.names and means(own)]
    mcp = matchers.means_mcp(matcher)
    if not tools and not own_names and not mcp:
        return Reach(off=f"No known Antigravity call matches {matcher}")
    if means("Bash"):
        gaps.insert(0, f"Text typed through {calls.TASK_TOOL} into a running command doesn't "
                       "reach it")
        if windows:
            gaps.insert(0, "Antigravity sends PowerShell commands to the hook")
    if mcp:
        gaps.append("The runner can't give Claude's mcp_server field")
    gaps.extend(call.gap for _, call in tools if call.gap)
    if means("Bash"):   # the two that weigh most on a guard of commands
        return Reach(partly=". ".join(dict.fromkeys(gaps[:2])))
    return Reach(partly=_reason(gaps, harness))


def _grok_values(row: takes.Takes, event: str, matcher: str,
                 means: Callable[[str], bool]) -> list[str]:
    if not row.event_values.get(event):
        return []
    values = matchers.listed(matcher)
    if values is None:
        values = [value for value in takes.CLAUDE_VALUES[event] if means(value)]
    return [value for value in values or [matcher or "*"]
            if value not in row.event_values[event]]


def _grok_raw_event(event: str) -> str:
    if event in ("PostCompact", "PreCompact"):
        return "Read source where Claude sends trigger"
    if event == "SessionStart":
        return "Grok sends source as new or load. Use new for startup and load for resume"
    if event == "SessionEnd":
        return "Grok sends shutdown as the reason"
    if event in ("SubagentStart", "SubagentStop"):
        return "Read explore where Claude sends Explore"
    return f"Grok supplies its own {event} input"


def _reason(gaps: list[str], harness: str = "Grok") -> str:
    unique = list(dict.fromkeys(gaps))
    if len(unique) > 2:
        return (f"{unique[0]}. See {harness}'s manifest hooks in the Loadout README for other "
                "limits")
    return ". ".join(unique)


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
