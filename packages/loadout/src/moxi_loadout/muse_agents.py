"""Convert Claude agent limits to Muse's child tools and check the agents directory."""

from __future__ import annotations

import os
import re
import sys
from collections.abc import Iterable, Mapping
from fnmatch import fnmatchcase
from pathlib import Path

from moxi_loadout import limits, takes

_NAME = re.compile(r"[a-z]+(?:-[a-z]+)*")
_MCP_TOOL = re.compile(r"mcp__[A-Za-z0-9_]+__[A-Za-z0-9_-]+")
_EFFORTS = {"minimal", "low", "medium", "high", "xhigh", "max", "ultra", "none"}
_KEYS = {"name", "description", "model", "effort", "tools", "disallowedTools"}
_LISTS = ("tools", "disallowedTools")


class Invalid(ValueError):
    """An agent Muse would drop or refuse to start."""


def keep(name: str, fields: Mapping, extra: Mapping, *,
         platform: str | None = None) -> tuple[dict, list[str], str, bool]:
    """The file's keys, narrowing notes, limits that don't hold, and whether it can run."""
    platform = sys.platform if platform is None else platform
    if unknown := sorted(extra.keys() - _KEYS):
        raise Invalid(f"Muse drops agents with the key {unknown[0]}. Remove it from the Muse table")
    name = extra.get("name", name)
    if not isinstance(name, str) or not _NAME.fullmatch(name):
        raise Invalid(f"Muse agent name {name!r} needs lowercase letters joined by single hyphens")
    description = extra.get("description", fields.get("description"))
    if not isinstance(description, str) or not description.strip():
        raise Invalid("Muse requires a description. Add a nonempty description to the agent")
    if "effort" in extra and (not isinstance(extra["effort"], str)
                              or extra["effort"] not in _EFFORTS):
        raise Invalid(f"Muse doesn't accept effort {extra['effort']!r}")
    if "model" in extra and (not isinstance(extra["model"], str) or not extra["model"].strip()):
        raise Invalid("Muse needs a nonempty model name")
    for key in _LISTS:
        value = fields.get(key)
        if value is not None and not isinstance(value, (list, str)):
            raise Invalid(f"Use a list of Claude tool names in the source's {key}")

    shell = takes.MUSE_SHELL["win32" if platform == "win32" else "posix"]
    names = {tool: _names(tool, shell) for tool in takes.MUSE_TOOLS if tool.allowed_by}
    native = {name for group in names.values() for name in group}
    source = limits.read(fields)
    keys, notes = _tool_keys(source, names)
    chosen = {
        key: _list(extra[key], key, native, shell)
        for key in _LISTS if key in extra
    }
    overridden = set(chosen.get("tools", ()))
    if "disallowedTools" not in chosen and "disallowedTools" in keys:
        keys["disallowedTools"] = [n for n in keys["disallowedTools"] if n not in overridden]
    keys.update(chosen)

    allowed = set(keys["tools"]) if "tools" in keys else native
    denied = set(keys.get("disallowedTools", ()))
    given = allowed - denied
    if "web_fetch" in given and "web_search" not in given:
        given.remove("web_fetch")
        notes.append("Muse requires web_search to give the agent web_fetch")
    elif "web_search" in denied and "web_fetch" not in denied and "tools" not in keys:
        notes.append("Denying web_search also takes away web_fetch in Muse")

    held = [tool for tool, group in names.items() if given.isdisjoint(group)]
    mcp_names = {n for entries in chosen.values() for n in entries if _MCP_TOOL.fullmatch(n)}
    if "tools" in keys:
        held.extend(tool for tool in takes.MUSE_TOOLS if takes.MCP in tool.claude)
    others = list(source.others)
    if fields.get("permissionMode") and not any(x.startswith("permissionMode:") for x in others):
        others.append(f"permissionMode: {fields['permissionMode']}")
    if fields.get("mcpServers"):
        others.append("mcpServers")
    beyond = limits.beyond("muse", source, held)
    beyond.extend(name for name in sorted(given & mcp_names) if _mcp_refused(source, name))
    short = limits.shortfall("Muse", beyond, others)
    warnings = [short] if short else []
    if mcp_names:
        warnings.append("The agent starts only when its named MCP tools are available: "
                        + ", ".join(sorted(mcp_names)))
    if "model" in extra:
        warnings.append("Muse may use the session model even when the agent specifies a model")
    out = {"name": name, "description": description,
           **{key: extra[key] for key in ("model", "effort") if key in extra},
           **{key: value for key, value in keys.items() if key == "tools" or value}}
    return out, notes, ". ".join(warnings), "tools" not in keys or bool(given)


def _mcp_refused(source: limits.Limits, name: str) -> bool:
    """Whether the Claude source denies this MCP name or leaves it out of its allowlist."""
    for entry in filter(limits.is_mcp, source.denied):
        pattern = _mcp_pattern(limits.tool_of(entry)[0].removesuffix("__"))
        # A deny also covers a possible underscore spelling anywhere in the tool name.
        for spelling in (pattern, pattern.replace("-", "_")):
            if fnmatchcase(name, spelling) or (
                    "*" not in spelling and name.startswith(f"{spelling}__")):
                return True
    if source.allowed is None:
        return False
    for entry in filter(limits.is_mcp, source.allowed):
        pattern, whole = limits.tool_of(entry)
        if whole and fnmatchcase(name, _mcp_pattern(pattern)):
            return False
    return not any(name.startswith(_mcp_pattern(f"mcp__{server}__"))
                   for server in limits.servers_allowed(source))


def _mcp_pattern(name: str) -> str:
    """Spell the shortest possible server as Muse does, preserving the tool name."""
    server, sep, tool = name.removeprefix("mcp__").partition("__")
    return f"mcp__{server.replace('-', '_')}{sep}{tool}"


def _names(tool: takes.Tool, shell: tuple[str, ...]) -> tuple[str, ...]:
    if tool.allowed_by == "bash":
        return shell
    return tool.names


def _tool_keys(source: limits.Limits,
               names: Mapping[takes.Tool, tuple[str, ...]]) -> tuple[dict[str, list[str]], list[str]]:
    denied = dict.fromkeys(name for tool, group in names.items() if limits.refused(tool, source)
                           for name in group)
    may = {tool: group for tool, group in names.items() if not any(n in denied for n in group)}
    notes = []
    if source.allowed is not None:
        said = {name for tool in may for name in tool.claude}
        notes.extend(f"left out {entry}" for entry in source.allowed
                     for name, whole in [limits.tool_of(entry)] if name not in said or not whole)
        if any("web_fetch" in group for group in may.values()) and not any(
                "web_search" in group for group in may.values()):
            notes.append("Muse requires web_search to give the agent web_fetch")
            may = {tool: group for tool, group in may.items() if "web_fetch" not in group}
    denies_mcp = any(limits.is_mcp(entry) for entry in source.denied)
    if denies_mcp:
        notes.append("The agent's denied MCP tool takes away all MCP tools in Muse")
    for entry in source.denied:
        name, whole = limits.tool_of(entry)
        if not whole and any(name in tool.claude for tool in names):
            notes.append(f"denied all of {name} for {entry}")
    if source.allowed is not None or denies_mcp:
        return {"tools": list(dict.fromkeys(name for group in may.values() for name in group))}, notes
    return {"disallowedTools": list(denied)}, notes


def _list(value: object, key: str, names: set[str], shell: tuple[str, ...]) -> list[str]:
    if not isinstance(value, (str, list)) or (isinstance(value, list) and any(
            not isinstance(entry, str) or not entry.strip() for entry in value)):
        raise Invalid(f"Muse needs a list of tool names in {key}")
    entries = limits.entries(value)
    if isinstance(value, str) and not entries:
        raise Invalid(f"Muse needs a list of tool names in {key}")
    for name in entries:
        if name in names or _MCP_TOOL.fullmatch(name):
            continue
        hint = (f". Use {shell[0]} or {shell[1]} on this system"
                if any(name in group for group in takes.MUSE_SHELL.values()) else "")
        raise Invalid(f"Muse doesn't accept {name!r} in {key}{hint}")
    return list(dict.fromkeys(entries))


def links(agents_dir: Path, *, home: Path | None = None) -> Iterable[Path]:
    """Links that keep Muse from reading the entire agents directory."""
    for path in (home, agents_dir):
        if path is not None and (path.is_symlink() or path.is_junction()):
            yield path
            return
    pending = [agents_dir]
    while pending:
        current = pending.pop()
        try:
            with os.scandir(current) as entries:
                for entry in sorted(entries, key=lambda entry: entry.name):
                    path = Path(entry.path)
                    if entry.is_symlink() or entry.is_junction():
                        yield path
                    elif entry.is_dir(follow_symlinks=False):
                        pending.append(path)
        except (FileNotFoundError, NotADirectoryError):
            continue
