"""OpenCode's ACP profile: `opencode acp`, its process config and its forced asks.

OpenCode reads a process-wide config object from `OPENCODE_CONFIG_CONTENT`, so the host's
instructions file and Moxi's MCP servers go there, each token as `{env:VAR}`; that form is
not expanded in `mcpServers`.

**Forced asks.** `opencode acp` offers the client no point before a tool call, only the
permission request. So for a tool a call-step guard covers, and that OpenCode would run
without asking, the config sets the tool to `ask`: its request reaches the guards, and once
they pass the host answers `allow_once` itself. *A forced ask changes nothing else the
person's config set*, which is why each one is:

- set per primary agent (`agent.<name>.permission.<permission>`), with every pattern that
  agent resolves to kept in order and only `allow` turned into `ask`. An ask set for every
  agent would replace the project's own table, its denies included, and would reach
  subagents, whose requests OpenCode never sends a client: the turn would hang;
- left out where the agent already asks for part of the tool, since a request can't then be
  told from one the person's config asked for;
- checked before the agent starts: OpenCode resolves the composed config once more
  (`opencode agent list`), and an ask is kept only where the agent's rules came out as
  meant and no other rule of it changed.

A tool left unforced is named with its reason (`ProcessConfig.unforced`) for the doctor.
A subagent's calls are never forced; turns' OpenCode plugin judges them where it is placed
(`moxi_turns.opencode_plugin`).
"""

from __future__ import annotations

import fnmatch
import json
import re
from collections.abc import Iterable, Mapping
from typing import TYPE_CHECKING, NamedTuple

from .profiles import Mcp, ProcessConfig, ProcessLaunch, Profile


if TYPE_CHECKING:
    from moxi_turns.additions import McpServer


CONFIG_ENV = "OPENCODE_CONFIG_CONTENT"
#: The permission each tool asks under, for the tools whose request carries what the call
#: does: a command, a path with its diff, a URL.
PERMISSIONS = {
    "apply_patch": "edit",
    "bash": "bash",
    "edit": "edit",
    "webfetch": "webfetch",
    "write": "edit",
}
#: The ACP kind of each of those permissions' requests. An ask about a folder outside the
#: project comes for the same call with kind `other`, and is always the person's.
KINDS = {"bash": "execute", "edit": "edit", "webfetch": "fetch"}
#: Built-in tools whose permission request carries no input, or only a search pattern, with
#: the ACP kind of their calls.
NO_INPUT = {"glob": "search", "grep": "search", "read": "read"}
#: Agents OpenCode runs for its own chores, never a session's.
CHORES = frozenset({"compaction", "summary", "title"})

UNREAD = "OpenCode's resolved permissions could not be read"
NO_INPUT_WHY = "its permission request does not carry the call's input"
NO_KIND_WHY = ("its permission request can't be told from one about a folder outside "
               "the project")

_AGENT = re.compile(r"^(\S.*) \((primary|subagent|all)\)\s*$", re.MULTILINE)


class Rule(NamedTuple):
    """One resolved permission rule. The last one that matches a call decides it."""

    permission: str
    pattern: str
    action: str


class Agent(NamedTuple):
    mode: str
    rules: tuple[Rule, ...]


def command(_settings: Mapping[str, object], env: Mapping[str, str]) -> tuple[str, ...]:
    from moxi_turns.opencode import BINARY, resolve_binary

    return (resolve_binary(env.get("PATH")) or BINARY, "acp")


def reference(_name: str, _spec: McpServer) -> Mapping[str, object]:
    """Every server goes in the process config, so none goes in `mcpServers`."""
    return {}


def tool_input(tool: str, given: Mapping[str, object]) -> Mapping[str, object]:
    """A permission request's input under the names OpenCode's tools use, which guards
    read: an edit's request holds its path as `filepath` and its change as a `diff`."""
    path = given.get("filepath")
    if PERMISSIONS.get(tool) != "edit" or not isinstance(path, str):
        return given
    out = {**given, "filePath": path}
    diff = given.get("diff")
    if isinstance(diff, str):
        added = "\n".join(_added(diff))
        out["content" if tool == "write" else "newString"] = added
    return out


def _added(diff: str) -> Iterable[str]:
    """The lines a unified diff adds, read inside its hunks."""
    in_hunk = False
    for line in diff.split("\n"):
        if line.startswith("@@"):
            in_hunk = True
        elif line.startswith("Index: "):
            in_hunk = False
        elif in_hunk and line.startswith("+"):
            yield line[1:]


def parse_agents(text: str) -> dict[str, Agent] | None:
    """What `opencode agent list` prints: each agent's name and mode, then its resolved
    rules as JSON. None when it does not read that way."""
    agents: dict[str, Agent] = {}
    decoder = json.JSONDecoder()
    for found in _AGENT.finditer(text):
        start = text.find("[", found.end())
        if start < 0 or text[found.end():start].strip():
            return None
        try:
            rows, _ = decoder.raw_decode(text, start)
            rules = tuple(Rule(str(r["permission"]), str(r["pattern"]), str(r["action"]))
                          for r in rows)
        except (ValueError, TypeError, KeyError):
            return None
        agents[found[1]] = Agent(found[2], rules)
    return agents or None


def table(rules: Iterable[Rule], permission: str) -> dict[str, str]:
    """The pattern table `rules` come to for `permission`: in order, each pattern at its
    last place, which is the one that decides."""
    out: dict[str, str] = {}
    for rule in rules:
        if fnmatch.fnmatchcase(permission, rule.permission):
            out.pop(rule.pattern, None)
            out[rule.pattern] = rule.action
    return out


def forced(rules: Iterable[Rule], permission: str) -> dict[str, str] | None:
    """`permission`'s table with each `allow` made an `ask`; empty when nothing in it is
    allowed, None when part of it already asks."""
    found = table(rules, permission)
    if "allow" not in found.values():
        return {} if found else None
    if "ask" in found.values():
        return None
    return {pattern: "ask" if action == "allow" else action
            for pattern, action in found.items()}


def _taken(before: Agent, after: Agent | None, tables: Mapping[str, Mapping]
           ) -> frozenset[str]:
    """The permissions whose forced table `after` holds, in its order. None of them where
    any rule besides the tables' own changed."""
    if after is None or after.mode != before.mode \
            or [r for r in before.rules if r.permission not in tables] \
            != [r for r in after.rules if r.permission not in tables]:
        return frozenset()
    return frozenset(p for p, wanted in tables.items()
                     if list(table(after.rules, p).items()) == list(wanted.items()))


def covered(entries: Iterable) -> tuple[dict[str, set[str]], dict[str, str]]:
    """The permissions call-step guards need asked, each with the tools they cover, and the
    covered tools no ask can be forced for, with why."""
    wanted: dict[str, set[str]] = {}
    unforced: dict[str, str] = {}
    for entry in entries:
        if entry.step != "call" or entry.who == "agents":
            continue
        for tool, permission in PERMISSIONS.items():
            if entry.names(tool, KINDS[permission]):
                wanted.setdefault(permission, set()).add(tool)
        for tool, kind in NO_INPUT.items():
            if entry.names(tool, kind):
                unforced[tool] = NO_INPUT_WHY
        if entry.by_kind:
            continue
        for pattern in entry.calls:
            if any(c in pattern for c in "*?["):
                if not any(fnmatch.fnmatchcase(t, pattern) for t in (*PERMISSIONS, *NO_INPUT)) \
                        or pattern == "*":
                    unforced["other tools" if pattern == "*" else pattern] = NO_KIND_WHY
            elif pattern not in PERMISSIONS and pattern not in NO_INPUT:
                unforced[pattern] = NO_KIND_WHY
    return wanted, unforced


def process_config(launch: ProcessLaunch) -> ProcessConfig:
    """The config object for one launch. Runs `opencode agent list` before and after the
    forced asks go in, only when a guard covers a tool one can be forced for."""
    from moxi_turns.additions import opencode_server
    from moxi_turns.opencode import launch_config

    config = launch_config({}, launch.instructions)
    if launch.servers:
        config["mcp"] = {name: opencode_server(spec)
                         for name, spec in sorted(launch.servers.items())}
    wanted, unforced = covered(launch.guards)
    asks: dict[str, dict[str, dict[str, str]]] = {}
    if wanted:
        asks, why = _force(launch, config, wanted)
        unforced.update(why)
        if asks:
            config = _with_asks(config, asks)
    env = {CONFIG_ENV: json.dumps(config)} if config else {}
    return ProcessConfig(
        env=env, unset=(CONFIG_ENV,),
        forced={agent: frozenset(tables) for agent, tables in asks.items()},
        unforced=unforced)


def _with_asks(config: Mapping[str, object], asks: Mapping[str, Mapping]) -> dict:
    return {**config, "agent": {name: {"permission": dict(tables)}
                                for name, tables in asks.items()}}


def _force(launch: ProcessLaunch, config: Mapping[str, object],
           wanted: Mapping[str, set[str]]) -> tuple[dict, dict[str, str]]:
    """The pattern tables to force, by agent and permission, and why a covered tool is
    left as it is."""
    reasons: dict[str, list[str]] = {}

    def leave(permission: str, why: str) -> None:
        for tool in sorted(wanted[permission]):
            if why not in reasons.setdefault(tool, []):
                reasons[tool].append(why)

    def left() -> dict[str, str]:
        return {tool: "; ".join(whys) for tool, whys in reasons.items()}

    before = _agents(launch, config)
    if before is None:
        for permission in wanted:
            leave(permission, UNREAD)
        return {}, left()
    asks: dict[str, dict[str, dict[str, str]]] = {}
    for name, agent in before.items():
        if agent.mode == "subagent" or name in CHORES:
            continue
        for permission in sorted(wanted):
            found = forced(agent.rules, permission)
            if found is None:
                # With no allow beside it, every call already asks and is judged there.
                if "allow" in table(agent.rules, permission).values():
                    leave(permission, f"the {name} agent already asks for part of it")
            elif found and agent.mode == "all":
                leave(permission, f"the {name} agent may run as a subagent, whose asks "
                                  "never arrive")
            elif found:
                asks.setdefault(name, {})[permission] = found
    if not asks:
        return {}, left()
    after = _agents(launch, _with_asks(config, asks))
    kept: dict[str, dict[str, dict[str, str]]] = {}
    for name, tables in asks.items():
        taken = frozenset() if after is None else _taken(before[name], after.get(name), tables)
        for permission, wanted_table in tables.items():
            if permission in taken:
                kept.setdefault(name, {})[permission] = wanted_table
            else:
                leave(permission, f"an ask would change what the {name} agent's rules say")
    return kept, left()


def _agents(launch: ProcessLaunch, config: Mapping[str, object]) -> dict[str, Agent] | None:
    """Every agent's resolved rules under `config`, or None when they can't be read."""
    from moxi_turns.opencode import run_opencode

    argv = list(launch.argv)
    if len(argv) < 2 or argv[-1] != "acp":
        return None
    env = {**launch.env, CONFIG_ENV: json.dumps(config)}
    code, text = run_opencode(argv[0], [*argv[1:-1], "agent", "list"], env=env,
                              cwd=launch.cwd)
    return parse_agents(text) if code == 0 else None


def policy_allows(config: ProcessConfig, agent: str | None, tool: str, kind: object) -> bool:
    """Whether a permission request is one this host forced: the running agent's, for the
    tool's own permission. Any other is the person's."""
    permission = PERMISSIONS.get(tool)
    return permission is not None and kind == KINDS[permission] \
        and permission in config.forced.get(agent or "", ())


PROFILE = Profile(
    name="opencode",
    title="OpenCode",
    command=command,
    tested="1.19.5",
    version_cmd=("opencode", "--version"),
    server_name="OpenCode",
    process_config=process_config,
    policy_allows=policy_allows,
    instructions="process-config",
    start_context="first-prompt",
    mcp=Mcp(reference=reference),
    names_call_by_title=True,
    tool_input=tool_input,
    guard_note=("a subagent's calls are judged only by turns' OpenCode plugin, since "
                "OpenCode sends no permission request for them"),
)


__all__ = ["PROFILE", "parse_agents", "process_config", "tool_input"]
