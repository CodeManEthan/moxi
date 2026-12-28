"""Read the borrowing rules in the harness table and the switches that apply to them."""

from __future__ import annotations

import os
import tomllib
from collections.abc import Mapping
from pathlib import Path

from moxi import paths

from moxi_loadout import takes
from moxi_loadout import harness as hz

#: The words that switch a variable of Grok's off and on; any other says nothing.
_OFF = frozenset({"0", "false", "no", "off"})
_ON = frozenset({"1", "true", "yes", "on"})
_OPENCODE_ON = frozenset({"1", "true"})


def read_by(harness: str, kind: str,
            env: Mapping[str, str] | None = None) -> takes.Borrows | None:
    """What `harness` reads of another's files of `kind` as things stand now in `env`
    (`os.environ` without one), or None."""
    env = os.environ if env is None else env
    borrows = enabled(harness, kind, env)
    if borrows is None or not borrows.owner:
        return borrows
    if os.path.realpath(hz.home(borrows.owner, env)) != os.path.realpath(
            (paths.home(env) / borrows.path.removeprefix("~/")).parent):
        return None
    return borrows


def enabled(harness: str, kind: str,
            env: Mapping[str, str] | None = None) -> takes.Borrows | None:
    """The primary home source for globals or hooks if its borrowing switch is on.

    The source here is the one Loadout's global reconciliation and terminal folder
    comparison track. Other locations are reported through `sources`.
    """
    env = os.environ if env is None else env
    row = takes.ROWS.get(harness)
    if row is None or kind not in ("global", "hook") or not (rules := row.borrows.get(kind)):
        return None
    rule = rules[0]
    config = read_config(harness, env) if harness == "grok" else {}
    return rule if _switched_on(harness, rule, env, config or {}) else None


def source_file(harness: str, kind: str, env: Mapping[str, str] | None = None) -> Path | None:
    """Where `harness` reads a borrowed global or hook file while borrowing is enabled."""
    rule = enabled(harness, kind, env)
    return None if rule is None else paths.home(env) / rule.path.removeprefix("~/")


def sources(harness: str, kind: str, *, project: bool = False,
            env: Mapping[str, str] | None = None) -> tuple[takes.Borrows, ...]:
    """Rules for this scope whose source switches allow discovery."""
    env = os.environ if env is None else env
    row = takes.ROWS.get(harness)
    if row is None or not (rules := row.borrows.get(kind)):
        return ()
    config = read_config(harness, env) if harness == "grok" else {}
    if config is None:
        return ()
    return tuple(rule for rule in rules
                 if rule.path.startswith("~/") != project
                 and _switched_on(harness, rule, env, config))


def _switched_on(harness: str, borrows: takes.Borrows, env: Mapping[str, str],
                 config: Mapping) -> bool:
    if harness == "opencode":
        return not any(env.get(name, "").strip().lower() in _OPENCODE_ON
                       for name in borrows.env_switches)
    if borrows.imported_stops and is_imported(config):
        return False
    if not borrows.compat_key:
        return True
    word = env.get(borrows.env_switches[0], "").strip().lower()
    if word in _ON | _OFF:
        return word in _ON
    return _table(_table(config, "compat"), borrows.owner).get(borrows.compat_key) is not False


def is_imported(config: Mapping) -> bool:
    return _table(config, "claude_compat").get("imported") is True


def read_config(harness: str, env: Mapping[str, str] | None = None) -> Mapping | None:
    """Read the harness's TOML. A missing file uses defaults, an unreadable file is unknown."""
    try:
        return tomllib.loads((hz.home(harness, env) / "config.toml")
                             .read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (LookupError, OSError, ValueError):
        return None


def _table(config: Mapping, name: str) -> Mapping:
    found = config.get(name)
    return found if isinstance(found, Mapping) else {}


__all__ = ["enabled", "is_imported", "read_by", "read_config", "source_file", "sources"]
