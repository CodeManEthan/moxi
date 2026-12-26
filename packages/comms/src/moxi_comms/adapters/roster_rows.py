"""What the codex and opencode rosters share: the roster itself, reading it from comms'
config file, the `[*.defaults]` refusals, the head of every row, its `directors`, its
`steered_by` and the lead of the row a launch starts, and the identity a row stamps
into what its wrapper spawns.

Each harness keeps its own keys, its defaults, its agent dataclass and the words its
refusals use for what it runs; the checks and their order are here once.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .. import directors as directors_mod
from ..config import ConfigError
from ..scoping import GLOBAL, NAME_RE, is_auto_name, qualify, split_tag


@dataclass
class Roster:
    """A harness's roster rows by qualified name. A harness's own roster sets
    `MISSING`, the refusal of a name it has no row for, formatted with `qualified`,
    `source` and `known`."""

    agents: dict = field(default_factory=dict)
    source: str = "defaults"

    MISSING = "{qualified!r} is not in the roster ({source}). Known: {known}."

    def require(self, qualified: str):
        agent = self.agents.get(qualified)
        if agent is None:
            known = ", ".join(sorted(self.agents)) or "(none)"
            raise ConfigError(self.MISSING.format(qualified=qualified, source=self.source,
                                                  known=known))
        return agent


def read_config(env=None, path=None):
    """comms' config (`config.load(env)`), or the comms config file `path` when a launch
    names one (`--config`)."""
    from .. import config as config_mod

    return (config_mod.load_file(path, env=env) if path is not None
            else config_mod.load(env=env))


def check_defaults(table: str, source: str, defaults: dict, entry_keys,
                   default_keys) -> str:
    """Refuse a `[<table>.defaults]` key no row takes, and one a row keeps for itself.
    Returns the table's `where` for the harness's own checks of its values."""
    where = f"{source}: [{table}.defaults]"
    if "slot" in defaults:
        raise ConfigError(f"{where}: slot is retired; remove it: comms has no slots")
    unknown = sorted(set(defaults) - set(entry_keys))
    if unknown:
        raise ConfigError(f"{where}: unknown key(s) {', '.join(unknown)}; expected "
                          f"{', '.join(sorted(default_keys))}")
    own = sorted(set(defaults) - set(default_keys))
    if own:
        raise ConfigError(f"{where}: {', '.join(own)} name(s) one identity's own; set "
                          f"them on its [{table}.agents.\"<name>\"] row (the defaults "
                          f"hold only {', '.join(sorted(default_keys))})")
    return where


@dataclass
class RowHead:
    """The parts of a row every harness reads the same way."""

    where: str
    qualified: str
    name: str
    scope: str
    cwd: str


def parse_head(table: str, source: str, qualified: str, section, entry_keys, *,
               stamped: str, works_in: str) -> RowHead:
    """A row's table check, its unknown keys, its name and scope, the name check, the
    `agent-N` refusal and `cwd`, in that order. `works_in` names what works in `cwd`.

    `stamped` is accepted while both roster callers migrate together. It has no effect.
    """
    where = f"{source}: [{table}.agents.\"{qualified}\"]"
    if not isinstance(section, dict):
        raise ConfigError(f"{where} is not a table")
    if "slot" in section:
        raise ConfigError(f"{where}: slot is retired; remove it: comms has no slots")
    unknown = sorted(set(section) - set(entry_keys))
    if unknown:
        raise ConfigError(f"{where}: unknown key(s) {', '.join(unknown)}; expected "
                          f"{', '.join(sorted(entry_keys))}")
    name, scope = split_tag(qualified)
    scope = scope or GLOBAL
    # `planner@global` and `planner` are the same identity: a global name renders bare.
    # Normalising here means the roster key can be written either way and the state
    # file, the cursor and the daemon's binding still agree on one string.
    qualified = qualify(name, scope)
    if not NAME_RE.match(name):
        raise ConfigError(f"{where}: {name!r} is not a valid name")
    if is_auto_name(name):
        raise ConfigError(
            f"{where}: the agent-N namespace is reserved for the daemon's auto-namer in "
            "every scope; a roster identity is chosen or standing, never ephemeral")

    cwd = section.get("cwd")
    if not cwd:
        raise ConfigError(f"{where}: no cwd (the directory {works_in} works in)")
    return RowHead(where=where, qualified=qualified, name=name, scope=scope,
                   cwd=str(cwd))


def parse_directors(where: str, section: dict) -> list:
    """The row's `directors`, the recipient's grant, qualified exactly as
    `moxi-comms-claude --director` qualifies at launch: a bare name is the global
    identity, `name@scope` is explicit, a global one renders bare."""
    declared = section.get("directors", [])
    if not isinstance(declared, list):
        raise ConfigError(f"{where}: directors must be a list of names, not "
                          f"{declared!r} -- authority is declared by the RECIPIENT, one "
                          "entry per director, no transitivity")
    try:
        return directors_mod.declare(declared)
    except directors_mod.BadDirector as exc:
        raise ConfigError(f"{where}: {exc}") from exc


def parse_takes_policy(where: str, section: dict) -> bool:
    """The row's `takes_policy_directors`: whether the agent takes the box's policy
    directors (`[policy] directors`). A bool; absent is true."""
    takes = section.get("takes_policy_directors", True)
    if not isinstance(takes, bool):
        raise ConfigError(f"{where}: takes_policy_directors must be true or false, not "
                          f"{takes!r}")
    return takes


def parse_steered_by(where: str, section: dict) -> str | None:
    """The row's `steered_by`: who may steer the agent in the middle of its turn, one of
    `directors.STEERED_BY`, or None when the row names none. Any other value is refused,
    never read as one of them."""
    if "steered_by" not in section:
        return None
    value = section["steered_by"]
    if not isinstance(value, str) or value not in directors_mod.STEERED_BY:
        raise ConfigError(f"{where}: steered_by must be one of "
                          f"{', '.join(directors_mod.STEERED_BY)}, not {value!r}")
    return value


def row_lead(agent) -> str | None:
    """The lead of the row a launch starts, or None. A row names no lead: its
    `directors` lead it. A row with `steered_by` that names no director of its own is led
    by the agent whose session made the launch (`session.lead_for`), which that session's
    claim holder proves. A wrapper's plan asks this for the one row it launches, after
    `take_policy`; `load` and `from_table` never do, since a read and a check of config
    text run them too."""
    from .session import lead_for

    return lead_for(getattr(agent, "steered_by", None), None, agent.directors,
                    getattr(agent, "policy_directors", ()))


def take_policy(roster, cfg, *, env=None, path=None):
    """Merge the box's policy directors into each row of `roster` (`directors.effective`),
    after the row's own, unless the row opted out; returns `roster`.

    `cfg` is the config the roster was read from. When a launch named another file
    (`path`, `--config`), the policy still comes from the box's own comms config: the
    setting is the machine's, not the roster file's. This runs at a launch's load, never
    in `from_table`, which a check of config text runs too."""
    from .. import config as config_mod

    box = config_mod.load(env=env) if path is not None else cfg
    for agent in roster.agents.values():
        agent.directors, agent.policy_directors = directors_mod.effective(
            agent.directors, box, own=agent.qualified,
            use_policy=agent.takes_policy_directors)
    return roster


def stamped_env(agent, base=None) -> dict:
    """A row's identity stamped into its wrapper's spawn environment, scrubbed first
    (`session.stamped_env`)."""
    from .session import stamped_env as stamp     # one implementation of the stamp

    return stamp(base, name=agent.name, scope=agent.scope,
                 global_=agent.scope == GLOBAL,
                 project=None if agent.scope == GLOBAL else agent.scope,
                 directors=agent.directors,
                 policy_directors=getattr(agent, "policy_directors", ()),
                 steered_by=getattr(agent, "steered_by", None),
                 lead=getattr(agent, "lead", None))


__all__ = ["Roster", "RowHead", "check_defaults", "parse_directors", "parse_head",
           "parse_steered_by", "parse_takes_policy", "read_config", "row_lead",
           "stamped_env", "take_policy"]
