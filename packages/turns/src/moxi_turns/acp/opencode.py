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
- left out for every agent where any agent a session can run already asks for part of the
  tool, since a request names no agent and so can't be told from that agent's own. On
  OpenCode 2 a call no rule matches is an ask too, and a rule under another name of the
  tool counts as the person's (`misnamed`);
- set under the permission name the running OpenCode asks under (`V2_PERMISSIONS`), read
  with `opencode --version` before the config is written; a launch whose `initialize`
  then reports another major version is refused (`ProcessConfig.initialize_check`);
- checked before the agent starts: OpenCode resolves the composed config once more
  (`opencode agent list`, or `opencode --standalone debug agents` on OpenCode 2, which
  has no `agent list`), and an ask is kept only where the agent's rules came out as meant
  and no other rule of it changed.

A tool left unforced is named with its reason (`ProcessConfig.unforced`) for the doctor.
A subagent's calls are never forced on OpenCode 1, whose subagents' requests never reach
the client; turns' OpenCode plugin judges them where it is placed
(`moxi_turns.opencode_plugin`). OpenCode 2 sends a client a subagent's requests too, so
there an agent that may run as a subagent is forced as a primary one is. The host answers
a request that carries a subagent's mark, or that comes from a session it did not open,
for the person only where the guards pass, the host forced its permission and the
permission is *free*: every agent the session can run holds nothing but `allow` for it
(`ProcessConfig.free`). Anything else goes to the person.

**One tool, two names.** OpenCode 1 names its shell tool `bash`, its subagent tool `task`
and its patch tool `apply_patch`; OpenCode 2 names them `shell`, `subagent` and `patch`
(`moxi_turns.guards.TOOL_NAMES`). A guard on either name covers the tool under both, at
every point that reads its patterns:
the forced asks, the plugin check before a launch and the doctor. A guard naming a tool
that is neither one of OpenCode's own (`CALLS`) nor in that table is named at launch and
by the doctor in one line (`unknown_tools`): turns can't tell whether it covers anything,
since OpenCode's list does not prove a tool absent.

**Marks of its own.** OpenCode 2 puts two `_meta` keys ACP does not define on what it
sends; 1.19.5 sends neither. `opencode/child-session`, on an update or on a permission
request's tool call, says it comes from a subagent: a child session, named by its id, its
title and its parent's id, though it arrives under the prompt's session (`child_of`,
`agent_of`). `opencode/retry`, on a `session_info_update`, says OpenCode is retrying a
failed model request, and null that the retry is under way (`retry_of`). A mark of another
shape reads as none.

**By version.** Where `initialize` reports a 2.x version, a pre-release included, the host
takes OpenCode 2's ways (`agent_fields`); for any other version, or one that can't be read,
nothing changes. OpenCode 2 may load its plugins after it has answered `initialize`, so
there the host opens the session and looks for the plugin's mark until the start's
deadline, and sends no prompt and announces no session before the mark is there. OpenCode 2 may begin work by itself after a prompt has ended, when a
background subagent ends, and sends no frame that marks that work's end: work past a grace
of `GRACE_MS` opens a turn the agent began, which stays open until the person releases it.
Cancel doesn't stop that work: `session/cancel` ends only a prompt in flight, and OpenCode
goes on (seen on 2.4.5), so the chat says at the turn's first Cancel that the work may go on
and that Release ends the turn (`Profile.cancel_spares_own_work`). It tells of a subagent only during the prompt that started it, so the host lists a subagent
from the main agent's `subagent` call (`child_started`), settles a subagent's calls still
open with it, and places a question that names no call by the subagent's title before
its message.
"""

from __future__ import annotations

import fnmatch
import json
import re
import secrets
import time
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

from moxi_turns.guards import TOOL_NAMES, opencode_input, tool_names

from .profiles import Mcp, ProcessConfig, ProcessLaunch, Profile

if TYPE_CHECKING:
    from moxi_turns.additions import McpServer


CONFIG_ENV = "OPENCODE_CONFIG_CONTENT"
#: The file in the session's runtime folder the plugin writes its first contact to.
CONTACT_FILE = "opencode-plugin-contact"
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
#: The same for OpenCode 2, by OpenCode 1's names of the tools. Its request carries the
#: call's own input: an edit's and a write's path is `path`, which `opencode_input` gives as
#: `filePath` too, and there is no `diff`.
V2_INPUT_FIELDS = {
    "apply_patch": frozenset({"patchText"}),
    "bash": frozenset({"command", "cwd", "description"}),
    "edit": frozenset({"filePath", "newString", "oldString", "path"}),
    "webfetch": frozenset({"format", "url"}),
    "write": frozenset({"content", "filePath", "path"}),
}
#: OpenCode's own tools, each with the ACP kind of its calls. `agent list` names a tool only
#: where some agent has a rule for it, so a tool missing there may still run.
CALLS = {
    **{tool: KINDS[permission] for tool, permission in PERMISSIONS.items()},
    **NO_INPUT,
    "list": "read",
    "question": "other",
    "skill": "other",
    "task": "other",
    "todowrite": "other",
    "websearch": "other",
}
#: The permission OpenCode 2 asks under where it differs from OpenCode 1's.
V2_PERMISSIONS = {"bash": "shell"}
#: Agents OpenCode runs for its own chores, never a session's.
CHORES = frozenset({"compaction", "summary", "title"})
#: The `_meta` key that marks what a child session sends under the prompt's session.
CHILD_MARK = "opencode/child-session"
#: The `_meta` key on a `session_info_update` that tells of a retried model request.
RETRY_MARK = "opencode/retry"
#: How long after a turn closes OpenCode 2's work opens no turn, in milliseconds.
GRACE_MS = 500
#: OpenCode 2's tool that starts a subagent.
SUBAGENT_TOOL = "subagent"
#: A version OpenCode 2's ways apply to: its first number 2, a pre-release included.
_V2 = re.compile(r"2(?:\.\d+)+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?")
_VERSION = re.compile(r"\d+(?:\.\d+)+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?")

#: What a rule of OpenCode 2's can say of a call.
_EFFECTS = frozenset({"allow", "ask", "deny"})
_MODES = frozenset({"all", "primary", "subagent"})

UNREAD = "OpenCode's resolved permissions could not be read"
NO_INPUT_WHY = "its permission request does not carry the call's input"
NO_KIND_WHY = ("its permission request can't be told from one about a folder outside "
               "the project")
#: How long one whole launch waits where OpenCode has a plugin to load: with any plugin
#: file there, OpenCode installs its own plugin package first.
PLUGIN_WAIT = 180.0
#: How long each step waits otherwise, in seconds.
STEP_WAIT = 30.0
PLUGIN_READY_LINE = "moxi-turns-acp-host: OpenCode is getting its plugins ready"
PLUGIN_NETWORK = (f"OpenCode could not get its own plugins ready within {PLUGIN_WAIT:g} "
                  "seconds. It needs the network for that, once: connect, then start the "
                  "session again")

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
    read: on OpenCode 1 an edit's request holds its path as `filepath` and its change as
    a `diff`; on OpenCode 2 it holds the call's own input (`opencode_input`)."""
    path = given.get("filepath")
    if PERMISSIONS.get(tool) != "edit" or not isinstance(path, str):
        return opencode_input(tool, given)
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


def parse_debug_agents(text: str) -> dict[str, Agent] | None:
    """What OpenCode 2's `opencode debug agents` prints: a JSON list of agents, each with
    its `id`, its `mode` and its resolved rules as `permissions`, a rule's `action` the
    permission, `resource` the pattern and `effect` what it says. None when any of it does
    not read that way."""
    agents: dict[str, Agent] = {}
    try:
        for row in json.loads(text):
            rules = tuple(Rule(r["action"], r["resource"], r["effect"])
                          for r in row["permissions"])
            if not isinstance(row["id"], str) or row["mode"] not in _MODES or not all(
                    isinstance(r.permission, str) and isinstance(r.pattern, str)
                    and r.action in _EFFECTS for r in rules):
                return None
            agents[row["id"]] = Agent(row["mode"], rules)
    except (ValueError, TypeError, KeyError):
        return None
    return agents or None


def table(rules: Iterable[Rule], permission: str, *, v2: bool = False) -> dict[str, str]:
    """The pattern table `rules` come to for `permission`: in order, each pattern at its
    last place, which is the one that decides. With `v2` it starts from an ask for every
    call, which is what OpenCode 2 does with a call no rule matches."""
    out: dict[str, str] = {"*": "ask"} if v2 else {}
    for rule in rules:
        if fnmatch.fnmatchcase(permission, rule.permission):
            out.pop(rule.pattern, None)
            out[rule.pattern] = rule.action
    return out


def misnamed(rules: Iterable[Rule], permission: str) -> frozenset[str]:
    """What the rules say that name OpenCode 2's `permission` only by another name of its
    tools: `bash` for `shell`, or `write` for `edit`. OpenCode 2 turns those names into its
    own in an agent's `permission`, but keeps one in its own `permissions` list as it is,
    where 2.4.5 lets it decide nothing. The person still wrote it about this tool, so the
    host never answers for them against it."""
    names = {name for tool, own in PERMISSIONS.items() if asked_as(own, v2=True) == permission
             for name in (own, *tool_names("opencode", tool))} - {permission}
    return frozenset(rule.action for rule in rules
                     if not fnmatch.fnmatchcase(permission, rule.permission)
                     and any(fnmatch.fnmatchcase(name, rule.permission) for name in names))


def forced(rules: Iterable[Rule], permission: str, *, v2: bool = False
           ) -> dict[str, str] | None:
    """`permission`'s table with each `allow` made an `ask`; empty when nothing in it is
    allowed, None when part of it already asks."""
    found = table(rules, permission, v2=v2)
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


def asked_as(permission: str, *, v2: bool) -> str:
    """The name OpenCode asks `permission` (OpenCode 1's name) under: OpenCode 2's with
    `v2`."""
    return V2_PERMISSIONS.get(permission, permission) if v2 else permission


def own_name(tool: str, *, v2: bool) -> str:
    """The name the running OpenCode gives the tool `tool` names: OpenCode 2's with `v2`."""
    names = tool_names("opencode", tool)
    return names[-1] if v2 else names[0]


def covered(entries: Iterable, *, v2: bool = False
            ) -> tuple[dict[str, set[str]], dict[str, str]]:
    """The permissions call-step guards need asked, each with the tools they cover, and the
    covered tools no ask can be forced for, with why; by OpenCode 2's names and its
    requests' fields with `v2`."""
    carried = V2_INPUT_FIELDS if v2 else INPUT_FIELDS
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
                note(own_name(pattern, v2=v2), f"guard {entry.id} covers only subagents, "
                                               "whose calls need turns' OpenCode plugin")
            continue
        for tool, permission in PERMISSIONS.items():
            if entry.names(tool, KINDS[permission]):
                fields = set(entry.match or ()) - {"*"}
                missing = fields - carried[tool]
                # A field only OpenCode 1's request makes up is not in 2.x's call either.
                gone = missing & INPUT_FIELDS[tool]
                for names, why in (
                        (missing - gone, "its permission request does not carry"),
                        (gone, "OpenCode 2 gives neither in its permission request nor in "
                               "the call, so it covers none there")):
                    if names:
                        note(own_name(tool, v2=v2), f"guard {entry.id} matches "
                                                    f"{', '.join(sorted(names))}, which {why}")
                if not missing:
                    wanted.setdefault(asked_as(permission, v2=v2), set()).add(
                        own_name(tool, v2=v2))
        for tool, kind in NO_INPUT.items():
            if entry.names(tool, kind):
                note(tool, NO_INPUT_WHY)
        if entry.by_kind:
            continue
        for pattern in entry.calls:
            if any(c in pattern for c in "*?["):
                if not any(fnmatch.fnmatchcase(name, pattern)
                           for tool in (*PERMISSIONS, *NO_INPUT)
                           for name in tool_names("opencode", tool)) \
                        or pattern == "*":
                    note("other tools" if pattern == "*" else pattern, NO_KIND_WHY)
            elif not any(name in PERMISSIONS or name in NO_INPUT
                         for name in tool_names("opencode", pattern)):
                note(own_name(pattern, v2=v2), NO_KIND_WHY)
    return wanted, unforced


def _known(pattern: str) -> bool:
    """Whether `pattern` matches one of OpenCode's own tools by any of its names."""
    from moxi_turns.guards.run import glob_regex

    rx = glob_regex(pattern)
    return any(rx.fullmatch(name) for name in (*CALLS, *(
        other for names in TOOL_NAMES["opencode"] for other in names)))


def unknown_tools(launch: ProcessLaunch) -> str | None:
    """One line naming each guard with a pattern that matches none of OpenCode's own tools
    by any name, for which turns can't tell whether the guard covers anything; None when
    there is none. An MCP tool's name is one of them: OpenCode's list of its tools does not
    prove a tool absent."""
    named = []
    for entry in launch.guards:
        if entry.by_kind:
            continue
        unknown = [p for p in entry.calls if not _known(p)]
        if unknown:
            named.append(f"guard {entry.id} ({', '.join(unknown)})")
    if not named:
        return None
    return ("turns can't tell whether these guards cover anything on OpenCode, which may "
            "have tools turns doesn't know: " + "; ".join(named))


def _plugin_guards(entries: Iterable) -> tuple[str, ...]:
    """The call-step guards that cover at least one of OpenCode's own tools."""
    return tuple(sorted({entry.id for entry in entries if entry.step == "call"
                         and any(entry.names(tool, kind) for tool, kind in CALLS.items())}))


def _plugin_prefix(guards: tuple[str, ...]) -> str:
    noun, verb = ("guard", "needs") if len(guards) == 1 else ("guards", "need")
    return (f"{noun} {', '.join(guards)} {verb} turns' OpenCode plugin because a "
            "subagent's calls would go unchecked")


def _pure(launch: ProcessLaunch) -> str | None:
    """What keeps every plugin out of this launch, and the way out; None when nothing does."""
    if launch.env.get("OPENCODE_PURE", "").strip().lower() not in ("", "0", "false"):
        return "OPENCODE_PURE disables the plugin; unset OPENCODE_PURE"
    if "--pure" in launch.argv:
        return ("--pure in turns' acp.commands disables the plugin; remove --pure from "
                "acp.commands")
    return None


def _left_out(launch: ProcessLaunch) -> str | None:
    """Why turns' plugin won't load in this launch, and the way out; None when it is placed
    and nothing known keeps it out. Reads files and the environment only."""
    from moxi_turns import opencode_plugin

    pure = _pure(launch)
    if pure is not None:
        return pure
    points = opencode_plugin.points(launch.env)
    if points["pre"]:
        return None
    moved = launch.env.get("XDG_CONFIG_HOME")
    where = f" with XDG_CONFIG_HOME set to {moved}" if moved else ""
    return f"{points['reason']}; run `moxi install turns`{where} to place it"


def plugin_problem(launch: ProcessLaunch) -> str | None:
    """Why this launch is refused before anything starts: a guard covers one of OpenCode's
    tools and turns' plugin won't load, so a subagent's calls would run unjudged. None when
    it may start. It starts no process, so the doctor reads the same words from it."""
    guards = _plugin_guards(launch.guards)
    why = _left_out(launch) if guards else None
    return None if why is None else f"{_plugin_prefix(guards)}; {why}"


def guard_gaps(launch: ProcessLaunch, version: str | None = None
               ) -> tuple[dict[str, str], bool]:
    """The covered tools whose permission request can't be judged by the OpenCode of
    `version` (the tested one's ways for None), each with why, and whether turns' plugin
    would judge them in this launch."""
    gaps = covered(launch.guards, v2=_is_v2(version))[1]
    return gaps, bool(gaps) and _left_out(launch) is None


def process_config(launch: ProcessLaunch) -> ProcessConfig:
    """The config object for one launch. Refuses, starting nothing, a launch turns' plugin
    is needed for and won't load in (`plugin_problem`). Reads every agent's rules
    (`_agents`) before and after the forced asks go in, only when a call-step guard covers
    a tool."""
    from moxi_turns import opencode_plugin
    from moxi_turns.additions import opencode_server
    from moxi_turns.opencode import config_content, launch_config

    exported = config_content(launch.env, variable=CONFIG_ENV)
    theirs = exported.get("instructions")
    config = launch_config({}, launch.instructions,
                           theirs if isinstance(theirs, list) else (), base=exported)
    if launch.servers:
        config = launch_config(
            {"mcp": {name: opencode_server(spec)
                     for name, spec in sorted(launch.servers.items())}}, None, base=config)
    problem = plugin_problem(launch)
    if problem is not None:
        raise ValueError(problem)
    guards = _plugin_guards(launch.guards)
    deadline = time.monotonic() + PLUGIN_WAIT if guards else None
    version = _version(launch, deadline=deadline) if any(covered(launch.guards)) else None
    v2 = _is_v2(version)
    wanted, unforced = covered(launch.guards, v2=v2)
    # Forced asks are written for one major version.
    check = _same_major(version) if wanted else None
    before = _agents(launch, config, deadline=deadline, v2=v2) \
        if wanted or unforced else None
    asks: dict[str, dict[str, dict[str, str]]] = {}
    free: frozenset[str] = frozenset()
    if wanted:
        asks, why, free = _force(launch, config, wanted, before, deadline=deadline, v2=v2)
        for tool, reason in why.items():
            unforced[tool] = f"{unforced[tool]}; {reason}" if tool in unforced else reason
        if asks:
            config = _with_asks(config, asks)
    env = {CONFIG_ENV: json.dumps(config)} if config else {}
    contact = None
    if guards:
        if launch.runtime_dir is None:
            raise ValueError("the OpenCode plugin check has no runtime folder")
        contact = (Path(launch.runtime_dir) / CONTACT_FILE, secrets.token_urlsafe(24))
        env[opencode_plugin.CONTACT_ENV] = json.dumps(
            {"path": str(contact[0]), "value": contact[1]})
    return ProcessConfig(
        env=env,
        # A launch from inside another host's session must not reach that host's table.
        unset=(CONFIG_ENV, opencode_plugin.CONTACT_ENV, opencode_plugin.HOST_ENV),
        forced={agent: frozenset(tables) for agent, tables in asks.items()},
        unforced=unforced, free=free, initialize_check=check,
        guard_warning=unknown_tools(launch), start_deadline=deadline,
        start_waiting=PLUGIN_READY_LINE if guards else None,
        start_timeout_failure=PLUGIN_NETWORK if guards else None,
        plugin_contact=contact,
        plugin_failure=f"{_plugin_prefix(guards)}; the plugin is placed but did not load; "
                       "run `moxi install turns` to replace it, then start the session "
                       "again" if guards else None)


def _with_asks(config: Mapping[str, object], asks: Mapping[str, Mapping]) -> dict:
    from moxi_turns.opencode import launch_config

    return launch_config({"agent": {name: {"permission": dict(tables)}
                                    for name, tables in asks.items()}}, None, base=config)


def _version(launch: ProcessLaunch, *, deadline: float | None) -> str | None:
    """The version `opencode --version` prints for this launch's binary, or None when it
    can't be read. Raises `TimeoutError` as `_agents` does."""
    from moxi_turns.opencode import TIMED_OUT, run_opencode

    if not launch.argv:
        return None
    timeout_s = STEP_WAIT if deadline is None else max(0.1, deadline - time.monotonic())
    code, text = run_opencode(launch.argv[0], ["--version"], env=launch.env, cwd=launch.cwd,
                              timeout_s=timeout_s,
                              waiting=None if deadline is None else PLUGIN_READY_LINE)
    if code == TIMED_OUT and deadline is not None:
        raise TimeoutError(PLUGIN_NETWORK)
    found = _VERSION.search(text) if code == 0 else None
    return None if found is None else found[0]


def _is_v2(version: object) -> bool:
    return isinstance(version, str) and _V2.fullmatch(version) is not None


def _major(version: object) -> int | None:
    found = _VERSION.fullmatch(version) if isinstance(version, str) else None
    return None if found is None else int(version.split(".", 1)[0])


def _same_major(written: str | None):
    """The check of `initialize`'s agent info for a config written for `written`, the
    version `opencode --version` printed (None when it couldn't be read, which writes
    OpenCode 1's names): the refusal where `initialize` reports another major version."""
    def check(info: Mapping[str, object]) -> str | None:
        reported = info.get("version")
        got, want = _major(reported), _major(written)
        if got is None or got == want or (want is None and got != 2):
            return None
        said = "could not be read" if written is None else f"reported {written}"
        return (f"`opencode --version` {said} before the launch, but OpenCode's initialize "
                f"reports {reported}, so the guards' forced asks were written for another "
                "OpenCode; start the session again")
    return check


def _free(before: Mapping[str, Agent], permission: str, *, v2: bool) -> bool:
    """Whether every agent a session can run holds nothing but `allow` for `permission`:
    on OpenCode 1 nothing at all counts as that, on OpenCode 2 it is an ask, and there a
    rule under another name of the tool counts too (`misnamed`)."""
    return all({*table(agent.rules, permission, v2=v2).values(),
                *(misnamed(agent.rules, permission) if v2 else ())} <= {"allow"}
               for name, agent in before.items() if name not in CHORES)


def _force(launch: ProcessLaunch, config: Mapping[str, object],
           wanted: Mapping[str, set[str]], before: Mapping[str, Agent] | None, *,
           deadline: float | None, v2: bool = False
           ) -> tuple[dict, dict[str, str], frozenset[str]]:
    """The pattern tables to force, by agent and permission, why a covered tool is left as
    it is, and the forced permissions that are free. `before` is what the agents' rules are
    under `config`. With `v2` an agent that may run as a subagent is forced too, since
    OpenCode 2 sends a client its subagents' requests."""
    reasons: dict[str, list[str]] = {}

    def leave(permission: str, why: str) -> None:
        for tool in sorted(wanted[permission]):
            if why not in reasons.setdefault(tool, []):
                reasons[tool].append(why)

    def left() -> dict[str, str]:
        return {tool: "; ".join(whys) for tool, whys in reasons.items()}

    if before is None:
        for permission in wanted:
            leave(permission, UNREAD)
        return {}, left(), frozenset()
    unsafe: set[str] = set()
    for permission in wanted:
        mains = {name: agent.rules for name, agent in before.items()
                 if agent.mode != "subagent" and name not in CHORES}
        asking = [name for name, rules in mains.items()
                  if "ask" in table(rules, permission, v2=v2).values()]
        if asking:
            unsafe.add(permission)
            leave(permission, f"the {', '.join(sorted(asking))} agent already asks for it")
        elsewhere = [name for name, rules in mains.items()
                     if v2 and "ask" in misnamed(rules, permission)]
        if elsewhere:
            unsafe.add(permission)
            leave(permission, f"the {', '.join(sorted(elsewhere))} agent has an ask for it "
                              "under another name of the tool")
    asks: dict[str, dict[str, dict[str, str]]] = {}
    for name, agent in before.items():
        if agent.mode == "subagent" or name in CHORES:
            continue
        for permission in sorted(wanted):
            if permission in unsafe:
                continue
            found = forced(agent.rules, permission, v2=v2)
            if found is None:
                # With no allow beside it, every call already asks and is judged there.
                if "allow" in table(agent.rules, permission, v2=v2).values():
                    leave(permission, f"the {name} agent already asks for part of it")
            elif found and agent.mode == "all" and not v2:
                leave(permission, f"the {name} agent may run as a subagent, whose asks "
                                  "never arrive")
            elif found:
                asks.setdefault(name, {})[permission] = found
    if not asks:
        return {}, left(), frozenset()
    after = _agents(launch, _with_asks(config, asks), deadline=deadline, v2=v2)
    kept: dict[str, dict[str, dict[str, str]]] = {}
    for name, tables in asks.items():
        taken = frozenset() if after is None else _taken(before[name], after.get(name), tables)
        for permission, wanted_table in tables.items():
            if permission in taken:
                kept.setdefault(name, {})[permission] = wanted_table
            else:
                leave(permission, f"an ask would change what the {name} agent's rules say")
    taken = {permission for tables in kept.values() for permission in tables}
    return kept, left(), frozenset(p for p in taken if _free(before, p, v2=v2))


def _agents(launch: ProcessLaunch, config: Mapping[str, object], *,
            deadline: float | None, v2: bool = False) -> dict[str, Agent] | None:
    """Every agent's resolved rules under `config`, or None when they can't be read. Raises
    `TimeoutError` with the plain reason when a launch with a `deadline` passes it. With
    `v2` it asks as OpenCode 2 takes it: without `--standalone` that command would use
    OpenCode's shared background server, which may not hold this launch's config."""
    from moxi_turns.opencode import TIMED_OUT, run_opencode

    argv = list(launch.argv)
    if len(argv) < 2 or argv[-1] != "acp":
        return None
    env = {**launch.env, CONFIG_ENV: json.dumps(config)}
    timeout_s = STEP_WAIT if deadline is None else max(0.1, deadline - time.monotonic())
    asked = ("--standalone", "debug", "agents") if v2 else ("agent", "list")
    code, text = run_opencode(argv[0], [*argv[1:-1], *asked], env=env,
                              cwd=launch.cwd, timeout_s=timeout_s,
                              waiting=None if deadline is None else PLUGIN_READY_LINE)
    if code == TIMED_OUT and deadline is not None:
        raise TimeoutError(PLUGIN_NETWORK)
    if code != 0:
        return None
    return parse_debug_agents(text) if v2 else parse_agents(text)


def policy_allows(config: ProcessConfig, tool: str, kind: object, *,
                  subagent: bool = False) -> bool:
    """Whether the host answers a permission request for the person: the tool's own
    permission, by any of the tool's names, forced for some agent. The request doesn't say
    which primary agent runs, and it needn't: a permission is forced only where no primary
    agent the session can run asks for it itself. For a request a subagent sent, or one
    that can't be told from a subagent's (`subagent`), the permission must also be free:
    the host matches no pattern and picks no subagent, so it answers only what no agent of
    the session would have asked or been refused."""
    permission = PERMISSIONS.get(tool_names("opencode", tool)[0])
    if permission is None or kind != KINDS[permission]:
        return False
    names = {permission, asked_as(permission, v2=True)}
    forced_here = {name for name in names
                   if any(name in found for found in config.forced.values())}
    return bool(forced_here) and (not subagent or bool(forced_here & config.free))


def child_of(given: Mapping[str, object]) -> tuple[str, str | None, str] | None:
    """(the child session's id, its title or None, its parent session's id) from the
    child mark on an update or a permission request's tool call; None for no such mark."""
    meta = given.get("_meta")
    mark = meta.get(CHILD_MARK) if isinstance(meta, Mapping) else None
    if not isinstance(mark, Mapping):
        return None
    child, parent, title = mark.get("id"), mark.get("parentID"), mark.get("title")
    if not isinstance(child, str) or not child or not isinstance(parent, str) or not parent:
        return None
    return child, title if isinstance(title, str) and title else None, parent


def agent_of(given: Mapping[str, object]) -> str | None:
    """The child session an update or a tool call comes from, or None for the prompt's."""
    found = child_of(given)
    return None if found is None else found[0]


def retry_of(update: Mapping[str, object]) -> tuple[int, str] | str | None:
    """What an update's retry mark says: `over` for null, (the attempt, the failure's
    message) for a retry, None for no mark or one of another shape. The failure's other
    fields, its response body among them, are not read."""
    meta = update.get("_meta")
    if not isinstance(meta, Mapping) or RETRY_MARK not in meta:
        return None
    mark = meta[RETRY_MARK]
    if mark is None:
        return "over"
    if not isinstance(mark, Mapping):
        return None
    attempt, error = mark.get("attempt"), mark.get("error")
    if isinstance(attempt, float) and attempt.is_integer():
        attempt = int(attempt)
    message = error.get("message") if isinstance(error, Mapping) else None
    if type(attempt) is not int or attempt < 1 or not isinstance(message, str) \
            or not message:
        return None
    return attempt, message


def child_started(call: Mapping[str, object]) -> tuple[str, str | None] | None:
    """(the subagent's id, its title or None) from the main agent's `subagent` call, as
    OpenCode 2 gives them: the id in the update's `rawOutput.metadata.sessionID`, the title
    in the call's `rawInput.description`. None for any other call, one that failed, and one
    with no id in that place."""
    if call.get("name") != SUBAGENT_TOOL or call.get("status") == "failed":
        return None
    output = call.get("rawOutput")
    metadata = output.get("metadata") if isinstance(output, Mapping) else None
    child = metadata.get("sessionID") if isinstance(metadata, Mapping) else None
    if not isinstance(child, str) or not child:
        return None
    given = call.get("rawInput")
    title = given.get("description") if isinstance(given, Mapping) else None
    return child, title if isinstance(title, str) and title else None


def agent_fields(info: Mapping[str, object]) -> Mapping[str, object]:
    """The profile's fields that differ for the OpenCode `initialize` reports: OpenCode 2's
    ways for a 2.x version (its first number 2, a pre-release included), none for any other
    version, a missing one or one of another shape. On 2.x a turn the agent began opens, and
    Cancel can't stop it (seen on 2.4.5)."""
    version = info.get("version")
    if not isinstance(version, str) or _V2.fullmatch(version) is None:
        return {}
    return {"self_start": True, "cancel_spares_own_work": True, "late_grace_ms": GRACE_MS,
            "child_started": child_started, "children_told_in_prompt": True,
            "plugin_mark_late": True}


def tool_kind(tool: str) -> str:
    """The ACP kind of a call by one of OpenCode's tools, by any of its names; `other` for
    an MCP tool's."""
    return CALLS.get(tool_names("opencode", tool)[0], "other")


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
    tool_kind=tool_kind,
    guard_note=("a permission request can't be judged for read, glob, grep or an MCP tool; "
                "only turns' OpenCode plugin judges those, and a subagent's calls"),
    guard_check=plugin_problem,
    guard_unknown=unknown_tools,
    guard_gaps=guard_gaps,
    agent_of=agent_of,
    child_of=child_of,
    retry_of=retry_of,
    agent_fields=agent_fields,
)


__all__ = ["PROFILE", "agent_fields", "agent_of", "child_of", "child_started", "guard_gaps",
           "parse_agents", "parse_debug_agents", "plugin_problem", "process_config",
           "retry_of", "tool_input", "tool_kind", "unknown_tools"]
