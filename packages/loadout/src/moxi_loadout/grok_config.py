"""What Grok's `config.toml` takes: which strings of its `[permission]` lists it knows, and
which names an MCP server may have there.

Each answer is what runs of Grok 1.0.116 showed. Grok skips a string it doesn't know, and one
of those in `deny` or `ask` switches off every allow of the section. Another kind it loads as
a pattern that names no tool. Of both it says nothing in a session. Plain functions: nothing
here reads or writes a file.
"""

from __future__ import annotations

import re
from collections.abc import Mapping

#: The lists whose bad entry switches off the section's allows.
STRICT_LISTS = ("deny", "ask")
#: Grok's names for a tool in a rule, which take a pattern in parentheses.
_TOOLS = ("Bash", "Edit", "Glob", "Grep", "MCPTool", "Read", "WebFetch", "WebSearch", "Write")
_KNOWN = re.compile(rf"(?:{'|'.join(_TOOLS)})(?:\(.+\))?|Agent|Task|\*"
                    r"|mcp__(?:\*|(?!_)[A-Za-z0-9_-]+(?:__\*)?)")
#: Claude's tools that Grok says it lacks, by name alone.
_LACKS = frozenset({"EnterWorktree", "NotebookEdit", "NotebookRead"})
#: Names in front of a pattern that Grok loads, whether or not the rule then holds.
_LOADS = frozenset({*_TOOLS, "run_terminal_command"})
#: What a `rules` entry may name.
_ACTIONS = ("allow", "ask", "deny")
_RULE_TOOLS = frozenset({"agent_message", "agentmessage", "any", "bash", "edit", "grep", "mcp",
                         "read", "webfetch", "websearch"})
_SERVER = re.compile(r"[A-Za-z_][A-Za-z0-9_-]*")


def knows(rule: str) -> bool:
    """Whether `rule` is a string Grok loads as a rule for a tool it has."""
    return _KNOWN.fullmatch(rule) is not None


def _skips(rule: object) -> bool:
    """Whether Grok leaves out `rule`, an entry of one of the section's lists."""
    if not isinstance(rule, str):
        return True
    rule = rule.strip()
    if rule in _LACKS:
        return True
    head, opened, rest = rule.partition("(")
    if not opened:
        return False
    return ")" not in rest or rest.endswith(")") and head.strip() not in _LOADS


def spoiler(section: object) -> str:
    """The first entry of `section`, the `[permission]` table as read, that switches off its
    allows, as a person finds it there; empty when none does."""
    if not isinstance(section, Mapping):
        return ""
    for name in STRICT_LISTS:
        rules = section.get(name, [])
        if not isinstance(rules, list):
            return f"{name}, which isn't a list"
        for rule in rules:
            if _skips(rule):
                return f"{rule!r} in {name}"
    rules = section.get("rules", [])
    if not isinstance(rules, list):
        return "rules, which isn't a list"
    for position, rule in enumerate(rules, 1):
        if not isinstance(rule, Mapping):
            return f"entry {position} of rules"
        action, tool = rule.get("action"), rule.get("tool", "any")
        if action != "allow" and (
            not isinstance(action, str) or action not in _ACTIONS
            or not isinstance(tool, str) or tool not in _RULE_TOOLS
        ):
            return f"entry {position} of rules"
    return ""


def server_name_problem(name: str) -> str:
    """Why Grok gives a session no tool of an MCP server called `name`; empty when it does."""
    if _SERVER.fullmatch(name) and "__" not in name and not name.endswith("_"):
        return ""
    return (f"Grok gives a session no tool of a server called {name!r}: a name there has letters, "
            "digits, - and single _, starts with a letter or _ and doesn't end in _; "
            "rename the item, or keep it from Grok")


__all__ = ["STRICT_LISTS", "knows", "server_name_problem", "spoiler"]
