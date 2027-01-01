"""Antigravity's permission rules and MCP servers, in the forms it reads.

Rules go under `permissions` in its program's own `settings.json`, as `action(target)`:
`command(git status)` is a prefix of whole words (a run of its CLI 1.6.4). A star there is
a letter, and a rule in Claude's form (`Bash(...)`), one with a leading space, or one with
an action it doesn't know is ignored without a word: such a rule of an item's own reads
`blocked` and is named (`rule_problem`). On Windows a prefix rule matches only the whole
line by its docs, so a prefix is written `command(regex:git status( .*)?)`, each word
escaped (`rule`).

Servers go under `mcpServers` in its config folder's `mcp_config.json`. It fills in
nothing: a `${...}` reaches the server as written, and a command starting with `~` doesn't
start (`server_problem`). While its program's folder holds an old `mcp_config.json` and its
config folder has no `.migrated`, its first start moves the old file over the new one and
loses what the new one held (`migration_pending`).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping

from moxi_loadout import harness as hz
from moxi_loadout import takes

NAME = "antigravity"
#: The kind of a server entry of Antigravity's in loadout's ledger.
SERVER_KIND = "antigravity-mcp"
SERVERS_KEY = "mcpServers"
RULES_KEY = "permissions"
#: The actions a rule may name, by Antigravity's docs.
ACTIONS = ("command", "execute_url", "mcp", "read_file", "read_url", "write_file")
#: The file agy leaves in its config folder once it has moved its old servers.
MIGRATED = ".migrated"

_RULE = re.compile(r"(?P<action>[a-z_]+)\((?P<target>.*)\)\Z", re.DOTALL)
_VARIABLE = re.compile(r"\$\{[^}]*\}")


def rule(words: Iterable[str], *, windows: bool) -> str:
    """The rule for a portable shell rule's `words`, as a prefix of whole words."""
    words = list(words)
    if windows:
        return f"command(regex:{' '.join(re.escape(w) for w in words)}( .*)?)"
    return f"command({' '.join(words)})"


def rule_problem(text: object) -> str:
    """Why Antigravity would ignore rule `text` of an item's own; empty when it reads it."""
    if not isinstance(text, str):
        return "it isn't text"
    found = _RULE.match(text)
    if found is None or found["action"] not in ACTIONS:
        return (f"it isn't action(target) with one of {', '.join(ACTIONS)}, such as "
                "command(git status)")
    target = found["target"]
    if not target.strip() or target != target.lstrip():
        return "its target is empty or starts with a space"
    if found["action"] == "command" and (target.endswith(" *") or target.endswith(":*")) \
            and target != "*":
        return "a star there is a letter; write the prefix alone, such as command(git status)"
    return ""


def server_problem(command: str | None, args: Iterable[str], env: Mapping[str, str],
                   url: str | None, headers: Mapping[str, str]) -> str:
    """Why Antigravity wouldn't start a server as written; empty when it would."""
    if command and command.startswith("~"):
        return (f"its command {command!r} starts with ~, which Antigravity doesn't fill "
                "in; write the whole path")
    values = [command or "", url or "", *args, *env.values(), *headers.values()]
    if found := next((v for v in values if _VARIABLE.search(v)), None):
        return (f"Antigravity fills in no ${{...}}, so {found!r} would reach the server as "
                "written; write the value itself")
    return ""


def server(command: str | None, args: list[str], env: Mapping[str, str], url: str | None,
           headers: Mapping[str, str]) -> dict:
    """The entry under `mcpServers` for a server."""
    if url:
        return {"url": url} | ({"headers": dict(headers)} if headers else {})
    return {"command": command} | ({"args": args} if args else {}) \
        | ({"env": dict(env)} if env else {})


def migration_pending(env: Mapping[str, str] | None = None) -> str:
    """The line saying that agy's first start would move an old server file over the one
    loadout writes, or empty when it wouldn't."""
    old = hz.where(NAME, f"{takes.OWN_DIR}mcp_config.json", env)
    home = hz.home(NAME, env)
    if old.is_file() and not old.is_symlink() and not (home / MIGRATED).exists():
        return (f"Antigravity's first start moves {old} over {home / 'mcp_config.json'} "
                "and loses the servers there; start agy once, then run moxi loadout install")
    return ""


__all__ = ["ACTIONS", "MIGRATED", "NAME", "RULES_KEY", "SERVERS_KEY", "SERVER_KIND",
           "migration_pending", "rule", "rule_problem", "server", "server_problem"]
