"""Antigravity's agent files, made from the Markdown agent file Claude reads.

Antigravity drops an agent file without a word when its `tools` is a line of text, when its
`model` is one of Claude's, or when it has no `description`, so the file is always made:
`name`, `description`, `tools` as a YAML list, `subagent: true` and `mainAgent: false`.
A missing `tools` gives an agent fewer tools than a full list, no shell and no edits, so a
source with no limit gets every name of `WRITTEN`.

Only names a run of Antigravity CLI 1.6.7 has shown to start an agent and reach it are
written (`WRITTEN`, from `takes.ANTIGRAVITY_TOOLS`). Any other name makes it fail to build the agent, while its notice of
the call still reads completed: `call_mcp_tool`, `list_resources`, `read_resource`,
`swarm` and made-up names. `update_steps` and `ask_question` are taken and dropped. So none
of those is ever written.

Claude's tools map to Antigravity's as `FROM_CLAUDE` says. Whatever the list, Antigravity
adds `manage_task` and `send_message` (`ADDED`), and where an MCP server is set up
`call_mcp_tool`, `list_resources` and `read_resource` (`ADDED_WITH_MCP`): so an agent with a
limit reads `partly` and names them. `manage_task` can type into a shell that is running.

The item's own `antigravity` table may set `model` to one of `MODELS`; another value, or
another key, reads `blocked`.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from moxi_loadout import limits, takes

#: Every name an agent file's `tools` may hold, in the order loadout writes them.
WRITTEN = tuple(dict.fromkeys(tool.allowed_by for tool in takes.ANTIGRAVITY_TOOLS
                              if tool.allowed_by))

#: Claude's tools, by the names `limits.tool_of` gives them, and the one of Antigravity's
#: that does their work.
FROM_CLAUDE: Mapping[str, str] = {name: tool.allowed_by for tool in takes.ANTIGRAVITY_TOOLS
                                  if tool.allowed_by for name in tool.claude}

#: What Antigravity adds to every agent's tools, whatever its file says.
ADDED = ("manage_task", "send_message")
#: What it adds where an MCP server is set up.
ADDED_WITH_MCP = ("call_mcp_tool", "list_resources", "read_resource")

#: The values the item's own `model` may have.
MODELS = ("inherit", "flash", "pro")

_ADDED_LINE = ("Antigravity adds manage_task and send_message to every agent, and "
               "call_mcp_tool, list_resources and read_resource where an MCP server is set "
               "up; manage_task can type into a shell that is running")


@dataclass(frozen=True)
class Kept:
    """What an agent's file holds in Antigravity: its `keys` past `name` and
    `description`, `notes` on what the conversion left out, what of the source's limits
    doesn't hold there (`partly`), why it isn't placed when nothing is left (`off`), and
    why it can't be (`blocked`)."""

    keys: dict = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    partly: str = ""
    off: str = ""
    blocked: str = ""


def keep(fields: Mapping, extra: Mapping) -> Kept:
    """The keys of Antigravity's file for an agent with frontmatter `fields` and the item's
    own `antigravity` table `extra`."""
    if unknown := sorted(set(extra) - {"model"}):
        return Kept(blocked=f"Antigravity's table for an agent takes model alone, not "
                            f"{unknown[0]}; remove it from the antigravity table")
    model = extra.get("model")
    if model is not None and model not in MODELS:
        return Kept(blocked=f"Antigravity takes model {', '.join(MODELS)} alone and drops "
                            f"an agent with model {model!r}; change it in the antigravity "
                            "table")
    source = limits.read(fields)
    notes: list[str] = []
    if source.allowed is None:
        given = set(WRITTEN)
    else:
        given = set()
        for entry in source.allowed:
            name, whole = limits.tool_of(entry)
            native = FROM_CLAUDE.get(name)
            if native is None or not whole:
                notes.append(f"left out {entry}")
                continue
            given.add(native)
    for entry in source.denied:
        name, whole = limits.tool_of(entry)
        native = FROM_CLAUDE.get(name)
        if native is None:
            continue
        given.discard(native)
        if not whole:
            notes.append(f"denied all of {name} for {entry}")
    tools = [name for name in WRITTEN if name in given]
    if source.allowed is not None and not tools:
        return Kept(notes=notes, off="Antigravity has no tool for its tools list "
                                     f"({', '.join(source.allowed)})")
    keys: dict = {"tools": tools, "subagent": True, "mainAgent": False}
    if model is not None:
        keys["model"] = model
    beyond = [name for name, native in FROM_CLAUDE.items()
              if native in tools and limits.lacks(source, name)]
    beyond += limits.unknown(source)
    said = []
    if source.allowed is not None or source.denied:
        said.append(_ADDED_LINE)
    if short := limits.shortfall("Antigravity", beyond, source.others):
        said.append(short)
    return Kept(keys, notes, "; ".join(said))


__all__ = ["ADDED", "ADDED_WITH_MCP", "FROM_CLAUDE", "MODELS", "WRITTEN", "Kept", "keep"]
