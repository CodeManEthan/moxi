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
import secrets
from collections.abc import Iterable, Mapping
from pathlib import Path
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
#: Input fields an OpenCode permission request supplies to a call-step guard, after
#: ``tool_input`` adds the aliases turns' guards use.
INPUT_FIELDS = {
    "apply_patch": frozenset({"diff", "filePath", "filepath", "newString"}),
    "bash": frozenset({"command"}),
    "edit": frozenset({"diff", "filePath", "filepath", "newString"}),
    "webfetch": frozenset({"url"}),
    "write": frozenset({"content", "diff", "filePath", "filepath"}),
}
#: Names which differ between OpenCode's major versions. They are reported in the
#: resolved permission list, so a name absent there is not called out as unguarded.
REPORTED_TOOLS = frozenset({"bash", "shell", "subagent", "task"})
#: OpenCode's own call names, expanded from the exact permission names `agent list`
#: reports. The edit permission covers three tools.
TOOLS_BY_PERMISSION = {
    "bash": frozenset({"bash"}),
    "edit": frozenset({"apply_patch", "edit", "write"}),
    "glob": frozenset({"glob"}),
    "grep": frozenset({"grep"}),
    "read": frozenset({"read"}),
    "skill": frozenset({"skill"}),
    "task": frozenset({"task"}),
    "todowrite": frozenset({"todowrite"}),
    "webfetch": frozenset({"webfetch"}),
}
#: Agents OpenCode runs for its own chores, never a session's.
CHORES = frozenset({"compaction", "summary", "title"})

UNREAD = "OpenCode's resolved permissions could not be read"
NO_INPUT_WHY = "its permission request does not carry the call's input"
NO_KIND_WHY = ("its permission request can't be told from one about a folder outside "
               "the project")
PLUGIN_WAIT = 180.0
PLUGIN_READY_LINE = "moxi-turns-acp-host: OpenCode is getting its plugins ready"
PLUGIN_NETWORK = ("OpenCode could not get its own plugins ready within 180 seconds; "
                  "this needs the network once; connect once, run `opencode agent list`, "
                  "then retry the launch")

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

    def note(tool: str, why: str) -> None:
        before = unforced.get(tool)
        if before is None:
            unforced[tool] = why
        elif why not in before.split("; "):
            unforced[tool] = f"{before}; {why}"

    for entry in entries:
        if entry.step != "call":
            continue
        if entry.who == "agents":
            for pattern in entry.calls:
                note(pattern, f"guard {entry.id} covers only subagents, whose calls need "
                              "turns' OpenCode plugin")
            continue
        for tool, permission in PERMISSIONS.items():
            if entry.names(tool, KINDS[permission]):
                fields = set(entry.match or ()) - {"*"}
                missing = sorted(fields - INPUT_FIELDS[tool])
                if missing:
                    names = ", ".join(missing)
                    note(tool, f"guard {entry.id} matches {names}, which its permission "
                               "request does not carry")
                else:
                    wanted.setdefault(permission, set()).add(tool)
        for tool, kind in NO_INPUT.items():
            if entry.names(tool, kind):
                note(tool, NO_INPUT_WHY)
        if entry.by_kind:
            continue
        for pattern in entry.calls:
            if any(c in pattern for c in "*?["):
                if not any(fnmatch.fnmatchcase(t, pattern) for t in (*PERMISSIONS, *NO_INPUT)) \
                        or pattern == "*":
                    note("other tools" if pattern == "*" else pattern, NO_KIND_WHY)
            elif pattern not in PERMISSIONS and pattern not in NO_INPUT:
                note(pattern, NO_KIND_WHY)
    return wanted, unforced


def _reported_calls(agents: Mapping[str, Agent]) -> dict[str, str]:
    """OpenCode call names its exact permission rows prove are present, with ACP kinds."""
    permissions = {rule.permission for agent in agents.values() for rule in agent.rules
                   if not any(c in rule.permission for c in "*?[")}
    calls: dict[str, str] = {}
    for permission in sorted(permissions):
        kind = KINDS.get(permission, NO_INPUT.get(permission, permission))
        for tool in TOOLS_BY_PERMISSION.get(permission, ()):
            calls[tool] = kind
    return calls


def _plugin_guards(entries: Iterable, agents: Mapping[str, Agent]) -> tuple[str, ...]:
    """Enabled call-step guards that name at least one call this OpenCode reports."""
    calls = _reported_calls(agents)
    return tuple(sorted({entry.id for entry in entries if entry.step == "call"
                         and any(entry.names(tool, kind)
                                 for tool, kind in calls.items())}))


def _plugin_candidates(entries: Iterable) -> bool:
    """Whether a guard might cover an OpenCode call, before `agent list` reports names."""
    calls = {tool: KINDS.get(permission, NO_INPUT.get(tool, permission))
             for permission, tools in TOOLS_BY_PERMISSION.items() for tool in tools}
    return any(entry.step == "call" and any(entry.names(tool, kind)
                                             for tool, kind in calls.items())
               for entry in entries)


def _plugin_prefix(guards: Iterable[str]) -> str:
    named = ", ".join(sorted(guards))
    noun = "guard" if "," not in named else "guards"
    return (f"{noun} {named} needs turns' OpenCode plugin because a subagent's calls "
            "would go unchecked")


def _plugin_problem(launch: ProcessLaunch, guards: tuple[str, ...]) -> str | None:
    """Why this launch cannot count on the placed plugin, or None when it can."""
    if not guards:
        return None
    prefix = _plugin_prefix(guards)
    if "OPENCODE_PURE" in launch.env:
        return f"{prefix}; OPENCODE_PURE disables the plugin; unset OPENCODE_PURE"
    if "--pure" in launch.argv:
        return (f"{prefix}; --pure in turns' acp.commands disables the plugin; remove "
                "--pure from acp.commands")
    from moxi_turns import opencode_plugin

    points = opencode_plugin.points(launch.env)
    if not points["pre"]:
        return (f"{prefix}; {points['reason']}; run `moxi install turns` to place it "
                "for this config folder")
    return None


def plugin_problem(launch: ProcessLaunch) -> str | None:
    """The pre-launch plugin refusal for the doctor, under this launch's own env/cwd."""
    from moxi_turns.opencode import config_content, launch_config

    config = launch_config({}, None, base=config_content(launch.env, variable=CONFIG_ENV))
    from moxi_turns import opencode_plugin

    candidate = _plugin_candidates(launch.guards)
    long_wait = candidate and "OPENCODE_PURE" not in launch.env \
        and "--pure" not in launch.argv and opencode_plugin.points(launch.env)["pre"]
    agents = _agents(launch, config,
                     timeout_s=PLUGIN_WAIT if long_wait else 30.0,
                     waiting=PLUGIN_READY_LINE if long_wait else None)
    return None if agents is None else _plugin_problem(
        launch, _plugin_guards(launch.guards, agents))


def process_config(launch: ProcessLaunch) -> ProcessConfig:
    """The config object for one launch. Runs `opencode agent list` before and after the
    forced asks go in, only when a guard covers a tool one can be forced for."""
    from moxi_turns.additions import opencode_server
    from moxi_turns.opencode import config_content, launch_config

    config = launch_config({}, launch.instructions,
                           base=config_content(launch.env, variable=CONFIG_ENV))
    if launch.servers:
        config = launch_config(
            {"mcp": {name: opencode_server(spec)
                     for name, spec in sorted(launch.servers.items())}}, None, base=config)
    wanted, unforced = covered(launch.guards)
    candidate = _plugin_candidates(launch.guards)
    from moxi_turns import opencode_plugin

    count_plugin = candidate and "OPENCODE_PURE" not in launch.env \
        and "--pure" not in launch.argv and opencode_plugin.points(launch.env)["pre"]
    timeout_s = PLUGIN_WAIT if count_plugin else 30.0
    before = _agents(launch, config, timeout_s=timeout_s,
                     waiting=PLUGIN_READY_LINE if count_plugin else None) \
        if wanted or unforced or candidate else None
    if before is not None:
        reported = {rule.permission for agent in before.values() for rule in agent.rules
                    if not any(c in rule.permission for c in "*?[")}
        for tool in REPORTED_TOOLS - reported:
            unforced.pop(tool, None)
    asks: dict[str, dict[str, dict[str, str]]] = {}
    if wanted:
        asks, why = _force(launch, config, wanted, before=before,
                           timeout_s=timeout_s,
                           waiting=PLUGIN_READY_LINE if count_plugin else None)
        unforced.update(why)
        if asks:
            config = _with_asks(config, asks)
    plugin_guards = _plugin_guards(launch.guards, before or {})
    problem = _plugin_problem(launch, plugin_guards)
    if problem is not None:
        raise ValueError(problem)
    contact = None
    plugin_failure = None
    if plugin_guards:
        if launch.runtime_dir is None:
            raise ValueError("the OpenCode plugin check has no runtime folder")
        path = Path(launch.runtime_dir) / "opencode-plugin-contact"
        value = secrets.token_urlsafe(24)
        contact = (path, value)
        plugin_failure = (f"{_plugin_prefix(plugin_guards)}; the plugin is placed but did "
                          "not load; run `moxi install turns` to replace it, then retry")
    env = {CONFIG_ENV: json.dumps(config)} if config else {}
    if contact is not None:
        env[opencode_plugin.CONTACT_ENV] = json.dumps(
            {"path": str(contact[0]), "value": contact[1]})
    return ProcessConfig(
        env=env, unset=(CONFIG_ENV, opencode_plugin.CONTACT_ENV),
        forced={agent: frozenset(tables) for agent, tables in asks.items()},
        unforced=unforced, start_timeout_s=timeout_s,
        start_timeout_failure=PLUGIN_NETWORK if count_plugin else None,
        plugin_contact=contact, plugin_failure=plugin_failure)


def _with_asks(config: Mapping[str, object], asks: Mapping[str, Mapping]) -> dict:
    from moxi_turns.opencode import launch_config

    return launch_config({"agent": {name: {"permission": dict(tables)}
                                    for name, tables in asks.items()}}, None, base=config)


def _force(launch: ProcessLaunch, config: Mapping[str, object],
           wanted: Mapping[str, set[str]], *, before: Mapping[str, Agent] | None = None,
           timeout_s: float = 30.0, waiting: str | None = None
           ) -> tuple[dict, dict[str, str]]:
    """The pattern tables to force, by agent and permission, and why a covered tool is
    left as it is."""
    reasons: dict[str, list[str]] = {}

    def leave(permission: str, why: str) -> None:
        for tool in sorted(wanted[permission]):
            if why not in reasons.setdefault(tool, []):
                reasons[tool].append(why)

    def left() -> dict[str, str]:
        return {tool: "; ".join(whys) for tool, whys in reasons.items()}

    before = dict(before) if before is not None else _agents(
        launch, config, timeout_s=timeout_s, waiting=waiting)
    if before is None:
        for permission in wanted:
            leave(permission, UNREAD)
        return {}, left()
    unsafe: set[str] = set()
    for permission in wanted:
        asking = [name for name, agent in before.items()
                  if agent.mode != "subagent" and name not in CHORES
                  and "ask" in table(agent.rules, permission).values()]
        if asking:
            unsafe.add(permission)
            leave(permission, f"the {', '.join(sorted(asking))} agent already asks for it")
    asks: dict[str, dict[str, dict[str, str]]] = {}
    for name, agent in before.items():
        if agent.mode == "subagent" or name in CHORES:
            continue
        for permission in sorted(wanted):
            if permission in unsafe:
                continue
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
    after = _agents(launch, _with_asks(config, asks), timeout_s=timeout_s,
                    waiting=waiting)
    kept: dict[str, dict[str, dict[str, str]]] = {}
    for name, tables in asks.items():
        taken = frozenset() if after is None else _taken(before[name], after.get(name), tables)
        for permission, wanted_table in tables.items():
            if permission in taken:
                kept.setdefault(name, {})[permission] = wanted_table
            else:
                leave(permission, f"an ask would change what the {name} agent's rules say")
    return kept, left()


def _agents(launch: ProcessLaunch, config: Mapping[str, object], *, timeout_s: float = 30.0,
            waiting: str | None = None) -> dict[str, Agent] | None:
    """Every agent's resolved rules under `config`, or None when they can't be read."""
    from moxi_turns.opencode import run_opencode

    argv = list(launch.argv)
    if len(argv) < 2 or argv[-1] != "acp":
        return None
    env = {**launch.env, CONFIG_ENV: json.dumps(config)}
    code, text = run_opencode(argv[0], [*argv[1:-1], "agent", "list"], env=env,
                              cwd=launch.cwd, timeout_s=timeout_s, waiting=waiting)
    if code == -2 and timeout_s >= PLUGIN_WAIT:
        raise ValueError(PLUGIN_NETWORK)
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
    guard_note=("read, glob, grep and MCP tools are judged only where turns can read "
                "their call through its OpenCode plugin"),
    guard_check=plugin_problem,
)


__all__ = ["PROFILE", "parse_agents", "plugin_problem", "process_config", "tool_input"]
