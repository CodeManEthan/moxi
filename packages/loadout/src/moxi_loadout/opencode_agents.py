"""An agent's limits in OpenCode: the `permission` of its agent file, and what of the
source's limits that doesn't hold.

An agent's rules come after the person's own in OpenCode, and the last one that matches
wins, so an allow there would undo a deny that stands. Loadout writes denies alone, by the
name of each tool the source doesn't let the agent have: OpenCode's own tools
(`moxi_loadout.takes`), every MCP server's, and the ones a person's own tool files give.
Those last two are what this module reads (`added`), where OpenCode reads them: its config
folders, the managed one, and for a project's agent the project's too. For an agent of
every project a project's own servers can't be seen, and the row says so.

The item's own `permission` in `loadout.toml` comes last, key by key. What it lifts of the
source's limits by name is the person's choice; a limit that stands in OpenCode's config
and that it lifts makes the row `partly`. What it closes itself is closed: a reason about a
tool the file can't deny, or one nobody sees from here, is given only where those keys leave
it open (`_left_open`).
"""

from __future__ import annotations

import json
import os
import re
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path

from moxi_loadout import limits as limits_mod
from moxi_loadout import opencode_rules, takes
from moxi_loadout.limits import Limits
from moxi_loadout.opencode_rules import Rule

#: The variable that names one more config file for OpenCode to read.
CONFIG_FILE_ENV = "OPENCODE_CONFIG"
#: turns' guards plugin, which adds no tool.
TURNS_PLUGIN = "moxi-turns-guards.js"
_DENY = opencode_rules.ACTIONS.index("deny")
#: The key that takes every MCP tool away, whatever the server.
_EVERY_SERVER = "*_*"
_MCP_TOOL = next(t for t in takes.OPENCODE_TOOLS if takes.MCP in t.claude)
_OWN_NAMES = frozenset(name for tool in takes.OPENCODE_TOOLS for name in tool.names)


@dataclass(frozen=True)
class Added:
    """What a person or a project added to OpenCode: MCP `servers`, `tools` by the names of
    the files that hold them, `plugins`, which may add tools nobody sees from outside, and
    the `permission` that stands. `unread` are config files that can't be read, and
    `saw_project` is whether a project's own files are among those read."""

    servers: tuple[str, ...] = ()
    tools: tuple[str, ...] = ()
    plugins: tuple[str, ...] = ()
    permission: Mapping = field(default_factory=dict)
    unread: tuple[str, ...] = ()
    saw_project: bool = False


@dataclass(frozen=True)
class Kept:
    """What an agent's file holds of its limits: its `permission`, None when the item's own
    keys stand as they are; `notes` on what it narrows; what doesn't hold (`partly`), empty
    when all does, and whether the person can mend that; and why it isn't placed
    (`off`)."""

    permission: dict | None = None
    notes: tuple[str, ...] = ()
    partly: str = ""
    mendable: bool = False
    off: str = ""


# -- what stands there ---------------------------------------------------------------------

def added(root: str | os.PathLike | None = None,
          planned: Mapping[str, bytes] | None = None) -> Added:
    """What OpenCode finds for an agent of every project, or with `root` for one of that
    project. `planned` gives the bytes a run will leave in a file, by its path, read in
    place of the file. Reads only."""
    planned = {} if planned is None else planned
    files, tool_dirs = _places(root)
    unread, servers, plugins, permission = [], {}, {}, {}
    for path in files:
        try:
            config = _read(path, planned.get(str(path)))
        except (OSError, ValueError):
            unread.append(str(path))
            continue
        for name in _table(config.get("mcp")):
            servers[name] = None
        listed = config.get("plugin")
        for plugin in listed if isinstance(listed, list) else ():
            plugins[str(plugin[0] if isinstance(plugin, list) and plugin else plugin)] = None
        permission = _merged(permission, _merged(_from_tools(config), _permission(config)))
    tools = {}
    for tool_dir in tool_dirs:
        for path in _scripts(tool_dir, "tool", "tools"):
            tools[path.stem] = None
        for path in _scripts(tool_dir, "plugin", "plugins"):
            if path.name != TURNS_PLUGIN:
                plugins[path.name] = None
    return Added(tuple(servers), tuple(tools), tuple(plugins), permission, tuple(unread),
                 saw_project=root is not None)


def _places(root) -> tuple[list[Path], list[Path]]:
    """The config files OpenCode reads, in its order, and the folders it looks in for tools
    and plugins."""
    from moxi import paths

    from moxi_loadout import harness as hz

    config_dir, own_dir = hz.opencode_xdg_home(), hz.opencode_home()
    names = ("opencode.json", "opencode.jsonc")
    files = [config_dir / name for name in ("config.json", *names)]
    if os.environ.get(CONFIG_FILE_ENV):
        files.append(Path(os.environ[CONFIG_FILE_ENV]))
    above = [] if root is None else _up(Path(root))
    files += [project_dir / name for project_dir in reversed(above) for name in names]
    dot_dirs = [project_dir / ".opencode" for project_dir in above]
    dot_dirs.append(paths.home() / ".opencode")
    if own_dir != config_dir:
        dot_dirs.append(own_dir)
    files += [dot_dir / name for dot_dir in [*dot_dirs, _managed_dir()] for name in names]
    return list(dict.fromkeys(files)), list(dict.fromkeys([config_dir, *dot_dirs]))


def _up(root: Path) -> list[Path]:
    """`root` and the folders above it up to the top of its git work tree, or every one
    where there is none, as OpenCode looks for a project's files."""
    out = []
    for project_dir in (root, *root.parents):
        out.append(project_dir)
        if os.path.lexists(project_dir / ".git"):
            break
    return out


def _managed_dir() -> Path:
    """The folder of the config an administrator sets for every account."""
    if sys.platform == "darwin":
        return Path("/Library/Application Support/opencode")
    if os.name == "nt":
        return Path(os.environ.get("ProgramData") or "C:\\ProgramData") / "opencode"
    return Path("/etc/opencode")


def _read(path: Path, data: bytes | None) -> Mapping:
    """The config at `path`, or in `data`; empty when there is none. Raises `OSError` or
    `ValueError` when it can't be read."""
    from moxi_loadout.globalfile import plain_json

    if data is None:
        try:
            data = path.read_bytes()
        except (FileNotFoundError, NotADirectoryError):
            return {}
    text = data.decode("utf-8-sig")
    found = json.loads(plain_json(text)) if text.strip() else {}
    if not isinstance(found, dict):
        raise ValueError(f"{path} doesn't hold an object")
    return found


def _scripts(tool_dir: Path, *names: str) -> list[Path]:
    """The JavaScript and TypeScript files in the folders `names` of `tool_dir`."""
    out = []
    for name in names:
        try:
            out += [p for p in sorted((tool_dir / name).iterdir()) if p.suffix in (".js", ".ts")]
        except OSError:
            continue
    return out


def _table(value) -> dict:
    return value if isinstance(value, dict) else {}


def _merged(one: Mapping, other: Mapping) -> dict:
    """`other` over `one`, table by table, as OpenCode lays one config over another."""
    out = dict(one)
    for key, value in other.items():
        both = isinstance(out.get(key), dict) and isinstance(value, dict)
        out[key] = _merged(out[key], value) if both else value
    return out


def _permission(config: Mapping) -> dict:
    """The `permission` of a config or an agent; one action alone is `"*"`'s."""
    value = config.get("permission")
    return value if isinstance(value, dict) else {} if value is None else {"*": value}


def _from_tools(config: Mapping) -> dict:
    """The older `tools` table (`{name: true or false}`) as OpenCode reads it: rules that
    stand before those of `permission`."""
    out = {}
    for name, value in _table(config.get("tools")).items():
        out["edit" if name in ("write", "patch") else name] = "allow" if value else "deny"
    return out


# -- what an agent's file holds ------------------------------------------------------------

def keep(name: str, source: Limits, extra: Mapping, there: Added) -> Kept:
    """What agent `name`'s file for OpenCode holds of the limits in `source`, where the
    person has added what `there` says, with the item's own OpenCode keys `extra`."""
    item = {**_from_tools(extra), **_permission(extra)}
    own = opencode_rules.rules(item)
    if source.allowed and not limits_mod.anything_left("opencode", source) and all(r.rank == _DENY for r in own):
        listed = ", ".join(source.allowed)
        return Kept(off=f"nothing of its tools list ({listed}) can be allowed in OpenCode, "
                        "so there is nothing it could do there")
    denies, notes = _denies(source, there)
    lifted = {key: rule for key in denies if key not in item
              for rule in [_lifting(key, own)] if rule is not None}
    said, mendable = _short(name, source, there, denies, lifted, own)
    permission = {key: "deny" for key in denies if key not in item}
    for key, value in item.items():
        # A table over a deny opens what it names, and leaves the rest denied.
        opens = key in denies and isinstance(value, dict) and "*" not in value
        permission[key] = {"*": "deny", **value} if opens else value
    changed = bool(denies) or "tools" in extra
    return Kept(permission if changed else None, tuple(notes), "; ".join(said),
                mendable=mendable)


def _denies(source: Limits, there: Added) -> tuple[list[str], list[str]]:
    """The keys to deny, and a note for each entry of the source's that this narrows."""
    keys, notes = [], []
    for tool in takes.OPENCODE_TOOLS:
        if tool is not _MCP_TOOL and not tool.part and limits_mod.refused(tool, source):
            keys.append(tool.denied_by)
    if _refuses_servers(source):
        allowed = _servers_allowed(source)
        keys += [f"{server}_*" for server in map(_spelled, there.servers)
                 if server not in allowed]
    for entry in filter(limits_mod.is_mcp, source.denied):
        if "*" not in limits_mod.server_and_tool(entry)[0]:   # one there denies every server's
            keys += _named_by(entry)
    if source.allowed is not None:
        for tool in there.tools:
            keys += [key for key in (tool, f"{tool}_*") if key not in _OWN_NAMES]
    for entry in source.allowed or ():
        _, is_whole = limits_mod.tool_of(entry)
        if limits_mod.is_mcp(entry):
            if entry != takes.MCP and _spelled(
                    limits_mod.server_and_tool(entry)[0]) not in _servers_allowed(source):
                notes.append(f"left out {entry}")
        elif not is_whole or limits_mod.is_unknown(entry):
            notes.append(f"left out {entry}")
    for entry in source.denied:
        whole_name, is_whole = limits_mod.tool_of(entry)
        if not is_whole and not limits_mod.is_mcp(entry) and not limits_mod.is_unknown(entry):
            notes.append(f"{entry} takes all of {whole_name} away")
    if not limits_mod.lacks(replace(source, denied=()), "Bash") and {
            entry.partition("(")[0].strip() for entry in source.denied
            } & {"Bash", "PowerShell"} == {"PowerShell"}:
        notes.append("Bash goes too, since OpenCode has one shell for Bash and PowerShell")
    lost = [n for tool in takes.OPENCODE_TOOLS if tool.denied_by in keys and not tool.part
            and not limits_mod.refused(tool, source) for n in tool.claude]
    notes += [f"{n} goes too, since OpenCode has one permission for Edit and Write"
              for n in lost]
    return list(dict.fromkeys(keys)), notes


def _refuses_servers(source: Limits) -> bool:
    """Whether the agent may have no MCP server's tools but those its list names."""
    return bool(limits_mod.refused(_MCP_TOOL, Limits(source.allowed))) or any(
        "*" in limits_mod.server_and_tool(entry)[0] for entry in filter(limits_mod.is_mcp, source.denied))


def _servers_allowed(source: Limits) -> set[str]:
    """`limits.servers_allowed`, as OpenCode spells them."""
    return set(map(_spelled, limits_mod.servers_allowed(source)))


def _spelled(name: str) -> str:
    """An MCP server's or tool's name as OpenCode has it in a tool's name."""
    return re.sub(r"[^a-zA-Z0-9_*-]", "_", name)


def _named_by(entry: str) -> list[str]:
    """The keys that deny every tool the denied `mcp__` `entry` names in Claude. There it
    takes the tool with that whole name, and each whose name goes on after it with `__`; and
    since a server's name can hold `__` too, the server may end at any `__` of it, or inside
    a star. OpenCode has one `_` where the server ends."""
    text = _spelled(limits_mod.tool_of(entry)[0].removeprefix("mcp__").removesuffix("__"))
    keys = []
    for name in [text] if "*" in text else [text, f"{text}__*"]:
        ends = [i for i in range(1, len(name)) if name.startswith("__", i)]
        keys += [f"{name[:i]}_{name[i + 2:]}" for i in ends] + [name] * ("*" in name)
    keys = list(dict.fromkeys(keys))
    return [key for key in keys if not any(
        other != key and opencode_rules.covers(other, key) for other in keys)]


def _is_pattern(tool: str) -> bool:
    return "*" in tool or "?" in tool


def _names_one(tool: str) -> bool:
    """Whether an own key names one tool, or one server's tools (`probe_*`), and so nothing
    that nobody sees from here."""
    return not _is_pattern(tool.removesuffix("_*")) and tool != "_*"


def _lifting(key: str, own: list[Rule]) -> Rule | None:
    """The rule of the item's that lifts the deny at `key` with a pattern, and not by its
    name; None when none does, or a later one of the item's denies it again."""
    found = None
    for rule in own:
        if rule.rank < _DENY and _is_pattern(rule.tool) and opencode_rules.overlap(
                rule.tool, key):
            found = rule
        elif rule.rank == _DENY and rule.pattern == "*" and opencode_rules.covers(
                rule.tool, key):
            found = None
    return found


def _left_open(own: list[Rule], tools: str) -> tuple[bool, Rule | None]:
    """Whether the item's own rules leave open some of the `tools`, a pattern of names
    nobody sees from here, and the rule that opens them where one does. The last rule that
    matches wins; one that names a tool or a server opens nothing but that."""
    for rule in reversed(own):
        if rule.rank < _DENY and not _names_one(rule.tool) and opencode_rules.overlap(
                rule.tool, tools):
            return True, rule
        if rule.rank == _DENY and rule.pattern == "*" and opencode_rules.covers(
                rule.tool, tools):
            return False, None
    return True, None


def _closed(own: list[Rule], key: str) -> bool:
    """Whether the item's own rules take the tool that `key` denies away whole."""
    for rule in reversed(own):
        if opencode_rules.overlap(rule.tool, key):
            return (rule.rank == _DENY and rule.pattern == "*"
                    and opencode_rules.covers(rule.tool, key))
    return False


def _short(name: str, source: Limits, there: Added, denies: list[str],
           lifted: dict[str, Rule], own: list[Rule]) -> tuple[list[str], bool]:
    """What of the source's limits, and of those that stand, doesn't hold: a line for each
    part, and whether the person can mend every one."""
    denied = [t for t in takes.OPENCODE_TOOLS if t is _MCP_TOOL or t.denied_by in denies
              or _closed(own, t.denied_by)]
    held = [t for t in denied if t.denied_by not in lifted]
    unmendable, mendable = [], []
    never = limits_mod.beyond("opencode", source, denied)
    if never or source.others:
        unmendable.append(limits_mod.shortfall("opencode", never, source.others))
    if lifted:
        own_keys = {t.denied_by for t in takes.OPENCODE_TOOLS}
        freed = [n for n in limits_mod.beyond("opencode", source, held) if n not in never]
        freed += [key for key in lifted if key not in own_keys]
        texts = " and ".join(dict.fromkeys(rule.text for rule in lifted.values()))
        mendable.append(f"{texts} among its opencode keys gives it {', '.join(freed)}, which "
                        "its source doesn't allow")
    refuses = _refuses_servers(source)
    any_tool = source.allowed is not None and _left_open(own, "*")[0]
    if any_tool and there.plugins:
        unmendable.append(f"OpenCode's plugin {', '.join(there.plugins)} may add tools "
                          "loadout can't see")
    is_open, opener = _left_open(own, _EVERY_SERVER)
    any_server = is_open and refuses
    if any_server and not there.saw_project and opener is not None:
        mendable.append(f"{opener.text} among its opencode keys gives it the tools of MCP "
                        "servers a project adds, which loadout can't see")
    elif any_server and not there.saw_project:
        mendable.append(
            "loadout can't see which MCP servers a project adds, and the agent has their "
            f'tools: "{_EVERY_SERVER}" = "deny" in [agent.{name}.opencode.permission] takes '
            "every MCP tool away. OpenCode then refuses its file tools outside the project's "
            "folder too, and a project's own plugin, or a tool file of its own with a name of "
            "one word, can still give it more")
    if there.unread:
        unread = f"{' and '.join(there.unread)} can't be read, so loadout can't tell"
        allows = " and ".join(rule.text for rule in own if rule.rank < _DENY)
        if refuses and (any_tool or any_server):
            mendable.append(f"{unread} what it adds")
        elif allows:
            mendable.append(f"{unread} whether {allows} among its opencode keys lifts a "
                            "limit that stands there")
    for rule, limit in opencode_rules.lifted(own, there.permission):
        mendable.append(f"{rule.text} among its opencode keys lifts {limit.text}, which "
                        "stands in OpenCode's config")
    return unmendable + mendable, bool(mendable) and not unmendable


__all__ = ["CONFIG_FILE_ENV", "TURNS_PLUGIN", "Added", "Kept", "added", "keep"]
