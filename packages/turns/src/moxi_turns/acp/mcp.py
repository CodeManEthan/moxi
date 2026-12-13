"""Moxi's MCP servers on an ACP agent's session calls.

ACP's `mcpServers` carry `env` and `headers` only as literal `{name, value}` pairs, so a
server's token takes the first of these paths its harness offers:

1. `reference`: the harness's own form naming the token's variable (`Profile.mcp.reference`);
2. `bridge`: a stdio server running `moxi-turns-mcp-bridge`, whose args name the URL and
   the token's *variable*; the bridge reads the variable from the environment the
   harness passes it (`Profile.mcp.bridge`);
3. `stdin`: the token's value as a literal pair in `mcpServers`, written only to the
   agent's stdin, only where `Profile.mcp.stdin` is set by a probe that showed the
   harness keeps those params in memory or in files only the person can read;
4. `skipped`, with a note.

A server with no token goes `direct` as HTTP where the agent offers it, else through the
bridge. A token's value never reaches argv, another session or a file another local user
can read; on the stdin path it is read from the launch's environment at each session
call, only to write it into that call, and the plan keeps only the variable's name.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from moxi_turns.additions import McpServer

from .profiles import Profile


#: The internal entry the bridge path runs.
BRIDGE_SCRIPT = "moxi-turns-mcp-bridge"
#: The paths a server can take, in the order they are tried.
PATHS = ("reference", "direct", "bridge", "stdin", "skipped")


@dataclass(frozen=True)
class Carried:
    """One server as it goes on the session calls. `entry` holds no token value; on the
    stdin path `token_env` names the variable whose value `Plan.servers` adds, under
    `header` (an HTTP entry) or as an `env` pair (a bridge entry)."""

    name: str
    path: str
    entry: Mapping[str, object] | None = None
    token_env: str | None = None
    header: bool = False


@dataclass(frozen=True)
class Plan:
    """The servers a host sends on `session/new`, `session/load`, `session/resume` and
    clear's new session, and the notes for what is left out."""

    carried: tuple[Carried, ...] = ()
    notes: tuple[str, ...] = ()

    def paths(self) -> dict[str, str]:
        """Each server's path, for the agent record and the doctor."""
        return {c.name: c.path for c in self.carried}

    def servers(self, env: Mapping[str, str]) -> list[dict[str, object]]:
        """The `mcpServers` list for one session call. Reads a token's value only for a
        stdin-path server, to write it into the returned list; a value no longer in `env`
        leaves that server out of this call."""
        out: list[dict[str, object]] = []
        for c in self.carried:
            if c.entry is None or not c.entry:
                continue
            entry = {k: list(v) if isinstance(v, list) else v for k, v in c.entry.items()}
            if c.token_env is not None:
                value = env.get(c.token_env)
                if not value:
                    continue
                if c.header:
                    entry["headers"] = [{"name": "Authorization", "value": f"Bearer {value}"}]
                else:
                    entry["env"] = [{"name": c.token_env, "value": value}]
            out.append(entry)
        return out


def bridge_command() -> str | None:
    """The bridge's absolute path in this environment, or None where it is not installed."""
    from moxi import paths

    try:
        return str(paths.script(BRIDGE_SCRIPT))
    except FileNotFoundError:
        return None


def plan(profile: Profile, servers: Mapping[str, McpServer], agent_capabilities: Mapping,
         *, bridge: str | None = None, notes: tuple[str, ...] = ()) -> Plan:
    """Each server's path for `profile` against what the agent offered at `initialize`.
    `bridge` is the bridge's absolute path, None where it is not installed."""
    caps = agent_capabilities.get("mcpCapabilities")
    http = isinstance(caps, Mapping) and bool(caps.get("http"))
    carried: list[Carried] = []
    out_notes = list(notes)
    for name in sorted(servers):
        spec = servers[name]
        one = _carry(profile, name, spec, http=http, bridge=bridge)
        carried.append(one)
        if one.path == "skipped":
            out_notes.append(_skip_note(profile, name, bridge=bridge))
    return Plan(tuple(carried), tuple(out_notes))


def _carry(profile: Profile, name: str, spec: McpServer, *, http: bool,
           bridge: str | None) -> Carried:
    form = profile.mcp.reference(name, spec) if profile.mcp.reference is not None else None
    if form is not None:
        return Carried(name, "reference", dict(form))
    var = spec.token_env
    if var is None and http:
        return Carried(name, "direct", _http(name, spec.url))
    if var is None and bridge is not None:
        return Carried(name, "bridge", _bridged(name, spec.url, None, bridge))
    if var is not None and profile.mcp.bridge and bridge is not None:
        return Carried(name, "bridge", _bridged(name, spec.url, var, bridge))
    if var is not None and profile.mcp.stdin and http:
        return Carried(name, "stdin", _http(name, spec.url), token_env=var, header=True)
    if var is not None and profile.mcp.stdin and bridge is not None:
        return Carried(name, "stdin", _bridged(name, spec.url, var, bridge), token_env=var)
    return Carried(name, "skipped")


def _http(name: str, url: str) -> dict[str, object]:
    return {"type": "http", "name": name, "url": url, "headers": []}


def _bridged(name: str, url: str, var: str | None, bridge: str) -> dict[str, object]:
    args = ["--url", url]
    if var is not None:
        args += ["--token-env", var]
    return {"name": name, "command": bridge, "args": args, "env": []}


def _skip_note(profile: Profile, name: str, *, bridge: str | None) -> str:
    if bridge is None and (profile.mcp.bridge or profile.mcp.stdin):
        why = f"{BRIDGE_SCRIPT} is not installed in this environment"
    else:
        why = (f"{profile.title} has no reference form for its token, does not pass its "
               "environment to a stdio MCP server, and keeps no probe-passed private "
               "record of session params")
    return f"MCP server {name!r} skipped on {profile.title}: {why}"


def harness_path(profile: Profile) -> str:
    """The path a tokened server takes on `profile`, as the doctor names it."""
    if profile.mcp.reference is not None:
        return "reference"
    if profile.mcp.bridge:
        return "bridge"
    if profile.mcp.stdin:
        return "stdin"
    return "skipped"


__all__ = [
    "BRIDGE_SCRIPT",
    "PATHS",
    "Carried",
    "Plan",
    "bridge_command",
    "harness_path",
    "plan",
]
