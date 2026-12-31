"""Antigravity's `hooks.json`: loadout's entries under one name of its own, and what of the
whole file agy would drop.

agy reads the file's top level as hook names, each mapping events to entries. The two tool
events hold matcher groups; every other event holds a flat list of handlers. One entry of a
wrong type, or a group around a handler on `SessionStart`, and agy runs no hook in the file,
without a word. `"enabled": false` under a name turns that name off.
"""

from __future__ import annotations

import json
import math

from moxi_loadout import antigravity_calls, harness, hook_calls, hook_files, matchers, patterns

HARNESS = "antigravity"
#: The one name loadout's hooks stand under.
NAME = "moxi-loadout"
#: Where the events of loadout's hooks are in the file.
ROOT = (NAME,)
#: The events whose entries are matcher groups; every other event's are handlers.
GROUPED = ("PostToolUse", "PreToolUse")
_DROPS = "Antigravity runs no hook in {} while {}"


class HooksFile(harness.StrictJson):
    """agy's `hooks.json`, strict JSON, with loadout's hooks under `ROOT`."""

    hooks_root = ROOT


def matcher(event: str, claude: str, *, windows: bool) -> str:
    """agy's matcher for a hook on a tool event: the whole names of agy's tools that the
    Claude matcher `claude` means, or `*` where it isn't a list of names."""
    names = hook_calls.matcher_names(claude)
    if not names:
        return "*"
    try:
        means = matchers.meaning(claude)
    except (patterns.Unreadable, patterns.Unsure):
        return "*"
    own = {name for name, call in antigravity_calls.CALLS.items()
           if call.matching(name, means, windows=windows)}
    if matchers.means_mcp(claude):
        own.add(antigravity_calls.MCP_TOOL)
    return "|".join(sorted(own)) or "*"


def entry(hook: dict, command: str, *, windows: bool) -> dict:
    """What loadout writes under `hook`'s event: a group with agy's matcher on a tool event,
    a handler on any other. The timeout is always written, a little longer than the runner's,
    since agy's own is 30 s."""
    handler = {"type": "command", "command": command, "timeout": math.ceil(hook["timeout"]) + 1}
    if hook["event"] not in GROUPED:
        return handler
    return {"matcher": matcher(hook["event"], hook["matcher"], windows=windows),
            "hooks": [handler]}


def file_problem(data: dict, path) -> str:
    """Why agy would run no hook of this file, or why loadout's name is off: empty when
    neither. Named by the hook and event, one sentence."""
    for name, events in data.items():
        where = f"the hook {name!r}"
        if not isinstance(events, dict):
            return _DROPS.format(path, f"{where} isn't an object")
        if "enabled" in events and not isinstance(events["enabled"], bool):
            return _DROPS.format(path, f"enabled in {where} isn't true or false")
        for event, entries in events.items():
            if event == "enabled":
                continue
            if not isinstance(entries, list):
                return _DROPS.format(path, f"{event} in {where} isn't a list")
            for found in entries:
                if why := _entry_problem(event, found):
                    return _DROPS.format(path, f"{event} in {where} has {why}")
    if data.get(NAME, {}).get("enabled") is False:
        return f"Antigravity skips loadout's hooks while {NAME} has enabled false in {path}"
    return ""


def _entry_problem(event: str, found) -> str:
    if not isinstance(found, dict):
        return "an entry that isn't an object"
    if event not in GROUPED:
        if "hooks" in found or "matcher" in found:
            return "a matcher group, which agy takes only on a tool event"
        return _handler_problem(found)
    if "matcher" in found and not isinstance(found["matcher"], str):
        return "a matcher that isn't text"
    handlers = found.get("hooks")
    if not isinstance(handlers, list):
        return "a group without a list of hooks"
    return next((why for handler in handlers if (why := _handler_problem(handler))), "")


def _handler_problem(handler) -> str:
    if not isinstance(handler, dict):
        return "a hook that isn't an object"
    for key in ("type", "command"):
        if key in handler and not isinstance(handler[key], str):
            return f"a hook whose {key} isn't text"
    if "command" not in handler:
        return "a hook without a command"
    timeout = handler.get("timeout", 0)
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
        return "a hook whose timeout isn't a number"
    return ""


def commands(data, event: str | None = None, *, own: bool = True):
    """The commands of the file's handlers, under loadout's name with `own`, else under every
    other name; on `event` alone when given."""
    if not isinstance(data, dict):
        return
    for name, events in data.items():
        if (name == NAME) != own or not isinstance(events, dict):
            continue
        for found_event, entries in events.items():
            if found_event == "enabled" or event not in (None, found_event):
                continue
            if isinstance(entries, list):
                for found in entries:
                    for handler in hook_files.group_handlers(found, flat=True):
                        yield handler.get("command")


def standing_commands() -> list:
    """The commands under loadout's name in agy's `hooks.json` as it stands."""
    path = harness.kind_file(HARNESS, "hook")
    try:
        data = json.loads(path.read_bytes())
    except (FileNotFoundError, ValueError):
        return []
    return list(commands(data))


__all__ = ["GROUPED", "HARNESS", "HooksFile", "NAME", "ROOT", "commands", "entry", "file_problem",
           "matcher", "standing_commands"]
