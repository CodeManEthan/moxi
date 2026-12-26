"""The codex roster: the `[codex]` table of comms' config file, NON-SECRET ids only.

**Which app-servers exist is provisioner-configured, never register-triggered.**
A roster launch (`moxi-comms-codex IDENTITY`) starts Codex only for an identity named
here; an inbound `register` on the daemon socket never causes a spawn. The file holds, per
identity: the cwd, the sandbox/permission profile, and the thread-id file. The wrapper
turns a row into turns' Codex host flags (`codex_wrapper.row_flags`), which give the
thread parameters `launch_options()` gives.

    CONFIG/comms/config.toml

    [codex.defaults]                   # every row takes these unless it names its own
    sandbox        = "workspace-write"

    [codex.agents."planner@proj-a"]
    cwd            = "/home/me/src/proj-a"
    sandbox        = "workspace-write" # or `permissions = "<profile-id>"`, not both
    writable_roots = ["/run/user/1000/moxi"]
    network_access = true              # see below
    directors      = ["main"]          # THIS agent's declared directors (authority)
    takes_policy_directors = true      # false: none of the box's [policy] directors
    # steered_by   = "director"        # who may steer a running turn: anyone, director
    #                                  # or nobody; absent, every sender
    # thread_file  = ".../codex/planner@proj-a.json"   # default: STATE/comms/codex/<q>.json
    # model        = "<model id>"

The roster lives by the config file's refusal rule (`config.refuse_secrets`): a
token-shaped key is a hard stop. A roster is exactly where a credential would go if
nobody stopped it.

`[codex.defaults]` holds the sandbox mode alone: `thread_file` names one identity's own
things, and `directors`, `takes_policy_directors` and `steered_by` are one agent's own
grant. A row that names `sandbox`, `permissions` or
`profile` takes none of the three from the defaults: they are one choice, and the
schema refuses `sandbox` beside `permissions`.

`directors` is the codex half of the authority declaration, the roster's answer to
`moxi-comms-claude --director`. It is the RECIPIENT's grant -- listing `main` under
`planner@proj-a` says planner treats main's verified messages as directives, and says
nothing about how anyone else sees main (the global main: a bare name is the global
identity). Names are qualified once at load, one spelling per identity, and a malformed entry is refused like every other bad
key here. A launch's `load` adds the box's `[policy] directors` after them
(`roster_rows.take_policy`), from the box's own comms config even when `--config` names
another file, unless the row says `takes_policy_directors = false`.

`steered_by` says whose message, sent with `--interrupt`, goes into the agent's running
turn (`directors.may_steer`): `anyone`, `director` or `nobody`, as `--steered-by` says it
on the `--name` form; any other value is refused. A row without it is steered by every
sender. The row's `directors` lead it; a row with `steered_by` and no director of its own
is led by the agent in whose session the roster launch was typed, which the launch asks
for that one row (`roster_rows.row_lead`). Like `directors`, it is one agent's own grant,
so `[codex.defaults]` refuses it.

**Network access.** A row that names `network_access` gets it. A row that doesn't leaves
it to the launch, which decides from one fact, whether it carries comms' tools (the
wrapper stamped the session's token and the tools' URL): with them, network access is
off, since Codex's MCP client runs in the app-server's process, outside the shell's
sandbox, and the agent sends through the tools; without them it is on, because the
agent's shell is then its only way to send, and an AF_UNIX `connect()` to the daemon
socket out of Codex's sandbox is gated solely by network access (`network.unix_sockets`
is inert without it). A launch's own `--option sandbox_workspace_write.network_access=…`
wins over both. `moxi comms` from the shell stays for people; a seat whose agent needs
its CLI-only send flags (`--held`, `--audience`, `--cap`, `--standing`, `--check`) names
`network_access = true`. With the network on, agent and daemon are not isolated from
each other: never describe such an agent as contained.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path

from ..constants import MOCK_BACKEND_ENV
from ..config import ConfigError
from ..paths import codex_threads_dir
from . import roster_rows

log = logging.getLogger("comms.codex.roster")

DEFAULT_SANDBOX = "workspace-write"
SANDBOX_MODES = ("read-only", "workspace-write", "danger-full-access")

_ENTRY_KEYS = {"cwd", "thread_file", "sandbox", "permissions",
               "profile", "writable_roots", "network_access", "model", "directors",
               "takes_policy_directors", "steered_by"}
#: Keys that name one identity's own things, so `[codex.defaults]` may not hold them.
_OWN_KEYS = {"thread_file"}
#: What `[codex.defaults]` may hold: the sandbox mode alone. Every other key is set on
#: each row, `directors`, `takes_policy_directors` and `steered_by` above all, since
#: each is one recipient's authority grant.
_DEFAULT_KEYS = {"sandbox"}
#: One choice: a row naming any of them takes none of them from the defaults.
_CONTAINMENT_KEYS = {"sandbox", "permissions", "profile"}


@dataclass
class CodexAgent:
    """One roster row: everything the wrapper needs about one identity."""

    qualified: str
    name: str
    scope: str
    cwd: str
    thread_file: Path | None        # None only in a roster built to check rows
    sandbox: str | None = DEFAULT_SANDBOX
    permissions: str | None = None
    profile: dict = field(default_factory=dict)
    writable_roots: list = field(default_factory=list)
    #: The row's own `network_access`, or None when it names none (the launch decides).
    network_access: bool | None = None
    model: str | None = None
    directors: list = field(default_factory=list)   # qualified at load, one spelling
    #: The part of `directors` only the box's `[policy] directors` gave (`load`).
    policy_directors: list = field(default_factory=list)
    #: The row's `takes_policy_directors`: false opts it out of the policy directors.
    takes_policy_directors: bool = True
    #: Who may steer this agent (`directors.STEERED_BY`), the row's `steered_by` or the
    #: `--name` launch's, None for no setting; and the launch's lead, qualified, which a
    #: roster launch asks for its one row (`roster_rows.row_lead`).
    steered_by: str | None = None
    lead: str | None = None
    #: Whether the session never got comms' start text (`context.gets_start_text`): its
    #: delivered mail then says which messages are information (`delivered.INFO_LINE`).
    without_start_text: bool = False

    # ---------------------------------------------------------------- app-server
    def env(self, base=None) -> dict:
        """Identity stamped into the app-server's environment AT SPAWN.

        The agent's shell inherits this, with the wrapper's claim socket beside it,
        which is how `moxi comms send` inside the thread knows who it is speaking as. It
        reads the claim socket; the stamp alone sends nothing.

        **Scrubbed before it is stamped.** Overlaying the stamp onto an inherited
        environment would let any key the roster has no value for keep whatever the
        process that started `moxi-comms-codex` was carrying -- `MOXI_COMMS_DIRECTORS` above all,
        which would hand this agent its wrapper's authority. `stamped_env` handles it,
        for all three stamp sites at once.
        """
        return roster_rows.stamped_env(self, base)

    # ---------------------------------------------------------------- containment
    def effective_writable_roots(self, added_root=None) -> list:
        """The row's own writable roots, then the added one when it is not among them."""
        roots = [str(r) for r in self.writable_roots]
        if added_root is not None and not self.permissions:
            added = str(added_root)
            known = {os.path.realpath(r) for r in roots}
            if os.path.realpath(added) not in known:
                roots.append(added)
        return roots

    def launch_options(self, added_root=None, *, allow_network: bool = True) -> dict:
        """The roster-owned options for every `thread/start` and `thread/resume`.

        `allow_network` is the launch's network access for a row that names none (on, unless
        the launch carries comms' tools); the row's own value wins over it.

        The first resume that loads a thread into an app-server process fixes the
        thread's sandbox for that process, and a resume that carries only the thread id
        loads it read-only with the network off. So a resume carries exactly what the
        start carried, or a relaunched agent can no longer reach the daemon socket.

        `added_root` is the directory the agent's own `comms` writes the record into
        (`record_write_root`). It is appended to the row's writable roots. A row with a
        named permission profile is its writer's own containment, and gets nothing added.

        The config also turns Codex's multi-agent mode off: a comms identity is one
        agent among comms' agents, and is not told that it leads a team of its own.

        turns owns cwd, developer instructions and approval policy. This mapping omits
        those keys so turns can lay it, unread, over each load.
        """
        params: dict = {}
        config: dict = {"agents": {"enabled": False}}
        if self.permissions:
            # A named permission profile; `sandbox` cannot be combined with it (schema).
            params["permissions"] = self.permissions
            if self.profile:
                config["permissions"] = {self.permissions: dict(self.profile)}
        else:
            params["sandbox"] = self.sandbox
            config["sandbox_workspace_write"] = {
                "writable_roots": self.effective_writable_roots(added_root),
                # The one switch that lets the agent's shell reach the daemon socket.
                "network_access": (allow_network if self.network_access is None
                                   else bool(self.network_access)),
            }
        params["config"] = config
        if self.model:
            params["model"] = self.model
        return params


class Roster(roster_rows.Roster):
    MISSING = ("{qualified!r} is not in the codex roster ({source}). Which "
               "app-servers exist is provisioner-configured, never register-triggered: "
               "registering an identity never starts one -- add a "
               "[codex.agents.\"{qualified}\"] section to comms' config file. "
               "Known: {known}.")


def record_write_root(env=None, cwd=None) -> tuple:
    """The directory the agent's own `comms` writes the record into, and why.

    Returns `(directory or None, reason)`. It is read the way the CLI reads it, from the
    same environment and the same config file, because the agent's shell inherits the
    wrapper's environment:

      * `local`: the parent of the record (`MOXI_COMMS_LOCAL_RECORD`, else `[local] record`,
        else `STATE/comms/comms.db`). Every local send writes the record and its WAL
        from the sender's own process.
      * `mock`: the directory of the `MOXI_COMMS_MOCK_BACKEND` store, which the mock writes
        through a temp file beside it.

    A relative path resolves against `cwd`, the agent's working directory, as the CLI
    run from the agent's shell would resolve it.
    """
    from .. import config as config_mod
    from ..record import LOCAL, MOCK, RecordError, backend_name
    from ..paths import comms_db

    env = os.environ if env is None else env
    try:
        backend = backend_name(None, env=env)
    except (RecordError, ConfigError) as exc:
        return None, f"comms' config could not be read ({exc})"

    def absolute(value) -> Path:
        path = Path(os.path.expanduser(str(value)))
        if not path.is_absolute():
            path = Path(cwd or os.getcwd()) / path
        return Path(os.path.normpath(path))

    if backend == LOCAL:
        try:
            record = config_mod.load(env=env).local.record
        except ConfigError as exc:
            return None, f"comms' config could not be read ({exc})"
        source = absolute(record) if record else comms_db()
        return source.parent, f"the local backend's record ({source})"
    if backend == MOCK:
        store = env.get(MOCK_BACKEND_ENV)
        if not store:
            return None, "the mock backend names no store (MOXI_COMMS_MOCK_BACKEND is unset)"
        source = absolute(store)
        return source.parent, f"the mock backend's store ({source})"
    return None, f"backend {backend!r} writes nothing locally"


def load(env=None, path=None) -> Roster:
    """The roster from comms' config file (`config.load(env).codex`), or from the comms
    config file `path` when a launch names one (`--config`), each row with the box's
    policy directors merged after its own (`roster_rows.take_policy`). A file with no
    `[codex]` table is an empty roster; a bad row is refused, loudly."""
    cfg = roster_rows.read_config(env, path)
    return roster_rows.take_policy(from_table(cfg.codex, cfg.source), cfg, env=env,
                                   path=path)


def from_table(table: dict, source: str = "defaults", *, check: bool = False) -> Roster:
    """The roster from the raw `[codex]` table, `{"defaults": {...}, "agents": {...}}`.
    `source` is the file the table came from, which every refusal names.

    `check=True` checks the rows and nothing more, for a check of config text: it reads
    no environment, so a row with no `thread_file` of its own gets None in place of its
    default under STATE, and it logs no warning, which a launch logs instead. The roster
    it returns is not one to launch from."""
    defaults = dict((table or {}).get("defaults") or {})
    where = roster_rows.check_defaults("codex", source, defaults, _ENTRY_KEYS,
                                       _DEFAULT_KEYS)
    sandbox = defaults.get("sandbox")
    if "sandbox" in defaults and sandbox not in SANDBOX_MODES:
        raise ConfigError(f"{where}: sandbox {sandbox!r} is not one of "
                          f"{', '.join(SANDBOX_MODES)}")
    agents = {}
    for qualified, section in ((table or {}).get("agents") or {}).items():
        agent = _entry(source, qualified, _with_defaults(defaults, section), check=check)
        agents[agent.qualified] = agent
    return Roster(agents=agents, source=source)


def _with_defaults(defaults: dict, section):
    if not isinstance(section, dict) or not defaults:
        return section
    taken = {k: v for k, v in defaults.items() if k not in section}
    if set(section) & _CONTAINMENT_KEYS:
        taken = {k: v for k, v in taken.items() if k not in _CONTAINMENT_KEYS}
    return {**taken, **section}


def _entry(path, qualified: str, section, *, check: bool = False) -> CodexAgent:
    head = roster_rows.parse_head(
        "codex", path, qualified, section, _ENTRY_KEYS,
        stamped=" -- the app-server's environment is stamped at spawn, before any "
                "register could answer.",
        works_in="the codex thread")
    where, qualified = head.where, head.qualified

    sandbox, permissions = section.get("sandbox"), section.get("permissions")
    if sandbox and permissions:
        raise ConfigError(
            f"{where}: `sandbox` and `permissions` cannot be combined -- a named "
            "permission profile replaces the sandbox mode (app-server schema).")
    if sandbox and sandbox not in SANDBOX_MODES:
        raise ConfigError(f"{where}: sandbox {sandbox!r} is not one of "
                          f"{', '.join(SANDBOX_MODES)}")
    profile = section.get("profile") or {}
    if profile and not permissions:
        raise ConfigError(f"{where}: `profile` needs the `permissions` id it defines")

    declared = roster_rows.parse_directors(where, section)

    network_access = section.get("network_access")
    agent = CodexAgent(
        qualified=qualified, name=head.name, scope=head.scope,
        cwd=head.cwd, thread_file=(Path(section["thread_file"]) if section.get("thread_file")
                     else None if check else codex_threads_dir() / f"{qualified}.json"),
        sandbox=None if permissions else (sandbox or DEFAULT_SANDBOX),
        permissions=permissions,
        profile=dict(profile),
        writable_roots=list(section.get("writable_roots") or []),
        network_access=None if network_access is None else bool(network_access),
        model=section.get("model"),
        directors=declared,
        takes_policy_directors=roster_rows.parse_takes_policy(where, section),
        steered_by=roster_rows.parse_steered_by(where, section),
    )
    # A row with the network off is honored, and its launch says what that costs when
    # the launch carries no comms tools (`codex_wrapper.reach_note`): the roster can't
    # tell, since that is the daemon's answer at launch.
    return agent


__all__ = ["DEFAULT_SANDBOX", "SANDBOX_MODES", "CodexAgent", "Roster", "ConfigError",
           "from_table", "load", "record_write_root"]
