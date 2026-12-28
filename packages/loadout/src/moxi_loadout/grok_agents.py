"""An agent's limits in Grok: the keys of its agent file, and what of the source's limits
doesn't hold there.

Grok takes a list of allowed tools (`tools`) and one of denied ones (`disallowedTools`), by
its own names. What runs of Grok 1.0.116 showed of them, each kept to here:

- One entry of `tools` that Grok doesn't know gives the agent every tool, and so does an
  empty list. Only a name the table marks as taken is written (`takes.Tool.allowed_by`), and
  a list with nothing left becomes `read_file` alone.
- The two tools that reach MCP servers come whatever `tools` says, and go when they are
  denied. `mcpInheritance` names the servers whose tools an agent gets; it can neither find
  nor call another's.
- Grok doesn't start an agent that has `search_replace` and not `read_file`, nor one that
  has the shell and is denied what follows a command. Such a file is never written.
- An agent's own `hooks` run, by Claude's events and tool names, and so does `isolation:
  worktree`. Grok sends its own tool names in `tool_name`. A hook with no `timeout` is
  stopped after 5 seconds, and the call then goes
  through, so Claude's own default is written. A hook with an `if` is left out.
- `permissionMode` holds nothing back.

The item's own `grok` keys in `loadout.toml` come last, key by key. A tool they name is the
person's choice.
"""

from __future__ import annotations

import os
import re
import sys
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field

from moxi_loadout import hook_reach, matchers, patterns, takes
from moxi_loadout import limits as limits_mod
from moxi_loadout.limits import Limits

#: The events a run has shown to start an agent's own hook, by Claude's names, and to keep
#: what the hook then says. Grok starts one on `UserPromptSubmit` too and doesn't ask it.
HOOK_EVENTS = ("PostToolUse", "PreToolUse", "SessionEnd", "Stop", "SubagentStop")
#: The seconds Claude gives a hook that names none; Grok gives 5 for most events.
_HOOK_SECONDS = 600
#: What of a hook takes it out of Grok, or runs it in a shell it isn't written for.
_HOOK_KEYS = ("if", "shell")
_READ, _EDIT, _SHELL = "read_file", "search_replace", "run_terminal_command"
#: What an agent with the shell can't be denied: Grok then doesn't start it.
_WITH_SHELL = tuple(name for tool in takes.GROK_TOOLS if tool.part and tool.denied_by == _SHELL
                    for name in tool.names)
_COMMAND_OUTPUT = "get_command_or_subagent_output"
_COMMAND_STOP = "kill_command_or_subagent"
_COMMAND_WAIT = "wait_commands_or_subagents"
_COMMAND_HOOK_NAMES = {
    "BashOutput": _COMMAND_OUTPUT,
    "KillShell": _COMMAND_STOP,
    "TaskOutput": _COMMAND_OUTPUT,
    "TaskStop": _COMMAND_STOP,
}
_MCP_HOOK_NAME = re.compile(r"mcp__([A-Za-z0-9_-]+__[A-Za-z0-9_-]+)")
_MCP_NAMES = tuple(tool.names[0] for tool in takes.GROK_TOOLS if takes.MCP in tool.claude)
#: Every name a list of allowed tools may hold without giving the agent every tool.
_TAKEN = frozenset(tool.allowed_by for tool in takes.GROK_TOOLS if tool.allowed_by)


@dataclass(frozen=True)
class Kept:
    """What an agent's file holds beside its name and description (`keys`), `notes` on what
    was left out, what of the source's limits doesn't hold (`partly`), and whether the
    person can mend some of that."""

    keys: dict = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    partly: str = ""
    mendable: bool = False


def keep(fields: Mapping, extra: Mapping, *, platform: str = sys.platform,
         env: Mapping[str, str] | None = None) -> Kept:
    """The keys that keep the limits of the source's frontmatter `fields` in Grok, with the
    item's own `extra` over them."""
    source = limits_mod.read(fields)
    keys, notes = _tool_keys(source)
    others = [other for other in source.others if other != "hooks"]
    if fields.get("isolation") == "worktree":
        keys["isolation"] = "worktree"
        others.remove("isolation: worktree")
    if fields.get("hooks"):
        keys["hooks"] = fields["hooks"]
    others = [other for other in others if other.partition(":")[0] not in extra]
    chosen = _named(extra)
    keys["disallowedTools"] = [name for name in keys["disallowedTools"] if name not in chosen]
    keys.update(extra)
    said, mendable = _settle(keys, extra)

    given = _given(keys)
    held = [tool for tool in takes.GROK_TOOLS
            if tool not in given or chosen & {*tool.names, tool.allowed_by}]
    if "mcpInheritance" in keys:   # by the source's servers, or the person's
        held += [tool for tool in given if takes.MCP in tool.claude]
    if "hooks" in keys and "hooks" not in extra:
        keys["hooks"], gaps = _hooks(keys["hooks"], given)
        others += gaps
    said += _tool_name_warnings(keys.get("hooks"), given)
    env = os.environ if env is None else env
    if platform == "win32" and env.get("GROK_SHELL") != "bash" and _has_command(keys.get("hooks")):
        said.append("Grok runs command hooks in PowerShell on Windows. Set GROK_SHELL=bash "
                    "to use Git Bash")
        mendable = True
    # A name Grok doesn't know in the person's list is said by itself: it undoes every limit.
    beyond = [] if _gives_all(keys) else limits_mod.beyond("grok", source, held)
    short = limits_mod.shortfall("grok", beyond, others)
    partly = "; ".join(filter(None, [*said, short]))
    return Kept({key: value for key, value in keys.items()
                 if value or key not in ("tools", "disallowedTools")}, notes, partly, mendable)


def _tool_keys(source: Limits) -> tuple[dict, list[str]]:
    """The keys that say which tools `source` lets the agent have, and a note on each entry
    that only narrows them, since Grok has no name for it."""
    may = [tool for tool in takes.GROK_TOOLS if not limits_mod.refused(tool, source)]
    servers = _servers(source)
    mcp = list(_MCP_NAMES) if servers != "none" else []
    keys: dict = {}
    if source.allowed is None:
        denied = [tool.denied_by for tool in takes.GROK_TOOLS
                  if tool not in may and not tool.part and takes.MCP not in tool.claude]
        notes = []
    else:
        denied = []
        keys["tools"] = [tool.allowed_by for tool in may
                         if tool.allowed_by and not tool.part and takes.MCP not in tool.claude]
        keys["tools"] += mcp
        said = {name for tool in may if tool.allowed_by for name in tool.claude}
        named = servers.get("named") if isinstance(servers, dict) else None
        notes = [f"left out {entry}" for entry in source.allowed
                 if limits_mod.tool_of(entry)[0] not in said and not (
                     mcp and limits_mod.is_mcp(entry) and (
                         named is None or limits_mod.server_and_tool(entry)[0] in named))]
    keys["disallowedTools"] = list(dict.fromkeys(denied)) + ([] if mcp else list(_MCP_NAMES))
    if isinstance(servers, dict):
        keys["mcpInheritance"] = servers
    return keys, notes


def _servers(source: Limits) -> dict | str:
    """The value of `mcpInheritance` that gives an agent the MCP servers `source` lets it
    have: `all` or `none`, or a table that names some. A server with one denied tool is
    denied whole. A name in Grok holds no `__`, so an entry names one server only."""
    split = limits_mod.server_and_tool
    denied = [split(entry)[0] for entry in source.denied if limits_mod.is_mcp(entry)]
    if any(not server or "*" in server for server in denied):
        return "none"
    denied = list(dict.fromkeys(denied))
    if source.allowed is None or takes.MCP in source.allowed:
        return {"except": denied} if denied else "all"
    named = [server for server in limits_mod.servers_allowed(source)
             if server and server not in denied]
    return {"named": list(dict.fromkeys(named))} if named else "none"


def _named(extra: Mapping) -> set[str]:
    """The tools the item's own keys give the agent by name, MCP's by its servers too."""
    named = set(limits_mod.entries(extra.get("tools")))
    if extra.get("mcpInheritance") not in (None, "none"):
        named |= set(_MCP_NAMES)
    return named


def _settle(keys: dict, extra: Mapping) -> tuple[list[str], bool]:
    """Bring the two lists of `keys` to what Grok starts an agent with, and say what the
    agent loses by that and which names of the person's undo its limits; and whether they
    can mend one of those."""
    said = []
    denied = keys["disallowedTools"] = limits_mod.entries(keys["disallowedTools"])
    if "tools" in keys:
        tools = keys["tools"] = limits_mod.entries(keys["tools"]) or [_READ]
        if unknown := [name for name in tools if name not in _TAKEN]:
            said.append(f"loadout knows no tool of grok's by the name {unknown[0]}, and a name "
                        "grok doesn't know in tools gives the agent every tool")
    given = {name for tool in _given(keys) for name in tool.names}
    if _EDIT in given and _READ not in given:
        if "tools" in keys:
            tools[:] = [name for name in tools if name != _EDIT] or [_READ]
        else:
            denied.append(_EDIT)
        said.append("it can't edit files there: grok starts no agent that may edit and not "
                    "read, so give it Read too")
    if _SHELL in given:
        denied[:] = [name for name in denied if name not in _WITH_SHELL]
    if "capabilityMode" in extra and "tools" in keys:
        said.append("its capabilityMode gives it tools that its tools list doesn't name")
        return said, True
    return said, bool(said)


def _given(keys: Mapping) -> list[takes.Tool]:
    """The tools of Grok's a subagent gets from a file that holds `keys`."""
    denied, tools = set(keys["disallowedTools"]), keys.get("tools")
    everything = tools is None or _gives_all(keys)

    def gets(tool: takes.Tool) -> bool:
        if tool.main_only or denied & {tool.denied_by, tool.allowed_by, *tool.names} - {""}:
            return False
        return everything or takes.MCP in tool.claude or tool.allowed_by in tools

    return [tool for tool in takes.GROK_TOOLS if gets(tool)]


def _gives_all(keys: Mapping) -> bool:
    """Whether the `tools` of `keys` holds a name that makes Grok give the agent every tool,
    as far as loadout knows its names."""
    return not _TAKEN.issuperset(keys.get("tools", ()))


def _has_command(hooks: object) -> bool:
    if not isinstance(hooks, Mapping):
        return False
    return any(isinstance(hook, Mapping) and hook.get("type") == "command"
               for groups in hooks.values()
               for group in (groups if isinstance(groups, list) else [groups])
               if isinstance(group, Mapping) and isinstance(group.get("hooks"), list)
               for hook in group["hooks"])


def _tool_name_warnings(hooks: object, given: Collection[takes.Tool]) -> list[str]:
    """Name the tool names a guard can receive from Grok on each tool matcher."""
    if not isinstance(hooks, Mapping):
        return []
    warnings = {}
    for event, groups in hooks.items():
        if event not in hook_reach.TOOL_EVENTS:
            continue
        for group in groups if isinstance(groups, list) else [groups]:
            if not isinstance(group, Mapping) or not group.get("hooks"):
                continue
            matcher = str(group.get("matcher") or "")
            names, details = _hook_tool_names(matcher, given)
            guard = f"a guard on {matcher}" if matcher else "a guard on any tool"
            hint = f" such as {', '.join(names)}" if names else ""
            warnings[matcher] = ". ".join([
                f"Grok sends its own tool names in tool_name. Add Grok's names{hint} "
                f"if {guard} checks that field", *details,
            ])
    return list(warnings.values())


def _hook_tool_names(matcher: str, given: Collection[takes.Tool]) -> tuple[list[str], list[str]]:
    try:
        means = matchers.meaning(matcher)
        given_names = {name for tool in given for name in tool.names}
        names = set()
        for tool in given:
            for name in tool.names:
                if name == "use_tool":
                    continue
                if name == _COMMAND_WAIT:
                    if means(name):
                        names.add(name)
                    continue
                if means(name) or any(map(means, tool.hook_names)):
                    names.add(name)
                    continue
                if any(mapped == name and means(alias)
                       for alias, mapped in _COMMAND_HOOK_NAMES.items()):
                    names.add(name)
    except (patterns.Unreadable, patterns.Unsure):
        return [], []
    listed = matchers.listed(matcher) or []
    details = []
    if "BashOutput" in listed and _COMMAND_WAIT in given_names:
        details.append("The BashOutput matcher did not start the hook for "
                       "wait_commands_or_subagents")
    for alias in ("KillShell", "TaskOutput"):
        if alias in listed and _COMMAND_HOOK_NAMES[alias] in given_names:
            details.append(f"The {alias} matcher is unverified in Grok")
    if given_names.intersection(_MCP_NAMES):
        mcp_names, broad = _mcp_hook_names(matcher, listed)
        names.update(mcp_names)
        if broad:
            details.append("Grok sends MCP tools as server__tool in tool_name")
    return sorted(names), details


def _mcp_hook_names(matcher: str, listed: list[str]) -> tuple[list[str], bool]:
    names = [match[1] for name in listed if (match := _MCP_HOOK_NAME.fullmatch(name))]
    if listed:
        return names, len(names) > 1
    try:
        calls = matchers.mcp_calls(matcher, matcher)
        return [], bool(calls.arrives or calls.lost)
    except (patterns.Unreadable, patterns.Unsure):
        return [], False


def _hooks(hooks: object, given: Collection[takes.Tool]) -> tuple[object, list[str]]:
    """An agent's own `hooks` as Grok gets them, each with the time Claude gives it, and
    what of them doesn't hold for an agent with the tools `given`."""
    if not isinstance(hooks, Mapping):
        return hooks, ["hooks"]
    out, gaps = {}, []
    for event, groups in hooks.items():
        if event not in HOOK_EVENTS:
            gaps.append(f"a hook on {event}")
        out[event] = []
        for group in groups if isinstance(groups, list) else [groups]:
            if not isinstance(group, Mapping) or not isinstance(group.get("hooks"), list):
                return hooks, ["hooks"]
            if event in hook_reach.TOOL_EVENTS:
                gaps += _missed(str(group.get("matcher") or ""), given)
            made = []
            for hook in group["hooks"]:
                if not isinstance(hook, Mapping):
                    return hooks, ["hooks"]
                gaps += [f"a hook with its own {key}" for key in _HOOK_KEYS if key in hook]
                if hook.get("type") != "command":
                    gaps.append(f"a {hook.get('type')} hook")
                made.append({**hook, "timeout": hook.get("timeout") or _HOOK_SECONDS})
            out[event].append({**group, "hooks": made})
    return out, list(dict.fromkeys(gaps))


def _missed(matcher: str, given: Collection[takes.Tool]) -> list[str]:
    """What says which calls to the tools `given` a hook with `matcher` means and isn't
    started by. Grok reads a matcher as Claude does, and finds a tool by its own name and by
    some of Claude's."""
    try:
        means = matchers.meaning(matcher)
        found = [tool for tool in given if any(map(means, (*tool.names, *tool.hook_names)))]
        # Command follow-ups have their own payload guidance in _tool_name_warnings.
        reached = {takes.MCP, *_COMMAND_HOOK_NAMES,
                   *(name for tool in found for name in hook_reach.claude_names(tool))}
        return [f"a hook for {name} calls" for tool in given if tool not in found
                for name in hook_reach.claude_names(tool) if name not in reached and means(name)]
    except (patterns.Unreadable, patterns.Unsure):
        return [f"a hook on {matcher}"]


__all__ = ["HOOK_EVENTS", "Kept", "keep"]
