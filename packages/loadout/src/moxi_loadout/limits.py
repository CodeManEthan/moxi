"""What an agent's source lets it use, read from the Markdown file Claude reads, and what
the agent ends up with beyond that in another harness.

Two rules hold for every harness. An entry of the source that can't be said there, such as
`Bash(git:*)` or a tool loadout doesn't know, is left out of a list of allowed tools and
kept whole in a list of denied ones, so neither widens. And what an agent ends up with is
worked out against every tool the harness has (`moxi_loadout.takes`): a tool with no
counterpart in Claude is one the source didn't allow, once it has a list of allowed ones.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Mapping
from dataclasses import dataclass

from moxi_loadout import takes

#: What `beyond` calls the tools of MCP servers.
MCP_TOOLS = "MCP tools"
#: The modes of `permissionMode` that hold an agent back.
_LIMITING_MODES = ("dontAsk", "plan")


@dataclass(frozen=True)
class Limits:
    """An agent file's limits, each entry as the file spells it. `allowed` is None when it
    names no list, so that every tool is allowed. `others` are the limits that aren't
    about tools and forbid something, such as `isolation: worktree`."""

    allowed: tuple[str, ...] | None = None
    denied: tuple[str, ...] = ()
    others: tuple[str, ...] = ()


def read(fields: Mapping) -> Limits:
    """The limits in an agent file's frontmatter `fields`. A `tools` that is there and
    empty allows none; one that holds `*` is no limit."""
    allowed = tuple(entries(fields["tools"])) if "tools" in fields else None
    if allowed is not None and "*" in allowed:
        allowed = None
    others = []
    if fields.get("isolation"):
        others.append(f"isolation: {fields['isolation']}")
    if fields.get("permissionMode") in _LIMITING_MODES:
        others.append(f"permissionMode: {fields['permissionMode']}")
    if fields.get("hooks"):
        others.append("hooks")
    return Limits(allowed, tuple(entries(fields.get("disallowedTools"))), tuple(others))


def entries(value) -> list[str]:
    """The entries of a `tools` or `disallowedTools` value, a list or one line. A comma
    inside parentheses, as in `Agent(a, b)`, doesn't end an entry."""
    if isinstance(value, str):
        value = re.findall(r"(?:[^,(]|\([^)]*\)?)+", value)
    return [text for text in (str(v).strip() for v in value or []) if text]


def tool_of(entry: str) -> tuple[str, bool]:
    """The tool of Claude's that `entry` names, by the name the table has, and whether it
    names the whole tool and not a part of it, as `Bash(git:*)` does."""
    name, _, rest = entry.partition("(")
    name = name.strip()
    return takes.CLAUDE_ALIASES.get(name, name), rest.strip() in ("", ")", "*)")


def is_mcp(entry: str) -> bool:
    return entry.startswith("mcp__")


def refused(tool: takes.Tool, limits: Limits) -> list[str]:
    """Why an agent with `limits` may not have `tool`: the denied entries that name it, and
    each tool of Claude's whose work it does and the list of allowed ones lacks. Empty when
    it may."""
    if not tool.claude:
        return [] if limits.allowed is None else [tool.names[0]]
    whole = {name for name, is_whole in map(tool_of, limits.allowed or ()) if is_whole}
    out: list[str] = []
    for name in tool.claude:
        if name == takes.MCP:
            out += [entry for entry in limits.denied if is_mcp(entry)]
            lacks = MCP_TOOLS
        else:
            out += [entry for entry in limits.denied if tool_of(entry)[0] == name]
            lacks = name
        if limits.allowed is not None and name not in whole:
            out.append(lacks)
    return list(dict.fromkeys(out))


def unknown(limits: Limits) -> list[str]:
    """The denied entries that name no tool loadout knows: nothing says that they hold in
    another harness."""
    return [entry for entry in limits.denied if is_unknown(entry)]


def is_unknown(entry: str) -> bool:
    """Whether `entry` names no tool of Claude's that loadout knows, nor an MCP one."""
    known = {name for row in takes.ROWS.values() for tool in row.tools for name in tool.claude}
    known |= takes.CLAUDE_ONLY | set(takes.CLAUDE_PARTS)
    return not is_mcp(entry) and tool_of(entry)[0] not in known


def beyond(harness: str, limits: Limits, held: Collection[takes.Tool] = ()) -> list[str]:
    """What an agent with `limits` ends up with in `harness` that its source doesn't let it
    have, in Claude's names where there is one: each tool of the harness's that isn't among
    `held`, those its file takes away. A denied entry stands as the source spells it."""
    row = takes.ROWS[harness]
    left = [tool for tool in row.tools if tool not in held]
    out = [name for tool in left for name in refused(tool, limits)]
    for entry in limits.denied:
        whole = takes.CLAUDE_PARTS.get(tool_of(entry)[0])
        if whole is not None and any(whole in tool.claude for tool in left):
            out.append(entry)
    return list(dict.fromkeys(out + unknown(limits)))


def shortfall(harness: str, tools: Collection[str], others: Collection[str]) -> str:
    """The line that says what doesn't hold in `harness`: the `tools` its file takes from
    nobody, as `beyond` names them, and the `others` of an agent's `Limits`."""
    said = []
    if tools:
        said.append(f"nothing in {harness} takes {_listed(tools)} away from it")
    if others:
        said.append(f"{_listed(others)} {'does' if len(others) == 1 else 'do'}n't hold "
                    f"in {harness}")
    return ", and ".join(said)


def _listed(words: Collection[str]) -> str:
    *first, last = words
    return f"{', '.join(first)} and {last}" if first else last


__all__ = ["MCP_TOOLS", "Limits", "read", "entries", "tool_of", "is_mcp", "refused",
           "unknown", "is_unknown", "beyond", "shortfall"]
