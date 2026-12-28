"""What a harness reads of another's own files by itself, whatever loadout places for it.

Which files those are is the table's (`moxi_loadout.takes.Takes.borrows`). Whether the
harness reads them now depends on three things, and `read_by` answers from the files alone:

- The folder is fixed. Grok reads `~/.claude` and doesn't follow `CLAUDE_CONFIG_DIR`, so
  nothing is borrowed from a Claude folder that is elsewhere.
- The person's switch for the kind: its variable when that says on or off, else its key
  under `[compat.<owner>]` in the harness's `config.toml`; on when neither says.
- `imported = true` under `[<owner>_compat]` there, which stops the hooks whatever the
  switch says.

Runs of Grok 1.0.116 showed each of these. The switches stay the person's: loadout reads
them and never writes one. Reads only.
"""

from __future__ import annotations

import os
import tomllib
from collections.abc import Mapping
from pathlib import Path

from moxi_loadout import takes
from moxi_loadout import harness as hz

#: The words that switch a variable of Grok's off and on; any other says nothing.
_OFF = frozenset({"0", "false", "no", "off"})
_ON = frozenset({"1", "true", "yes", "on"})
#: The kinds that `imported = true` stops.
_IMPORTED = frozenset({"hook"})


def read_by(harness: str, kind: str,
            env: Mapping[str, str] | None = None) -> takes.Borrows | None:
    """What `harness` reads of another's files of `kind` as things stand now in `env`
    (`os.environ` without one), or None."""
    from moxi import paths

    env = os.environ if env is None else env
    borrows = enabled(harness, kind, env)
    if borrows is None:
        return None
    if os.path.realpath(hz.home(borrows.owner, env)) != os.path.realpath(
            paths.home(env) / borrows.owner_dir.removeprefix("~/")):
        return None
    return borrows


def enabled(harness: str, kind: str,
            env: Mapping[str, str] | None = None) -> takes.Borrows | None:
    """The enabled borrowing rule, including when loadout writes the owner's files elsewhere."""
    env = os.environ if env is None else env
    row = takes.ROWS.get(harness)
    borrows = None if row is None else row.borrows.get(kind)
    return borrows if borrows is not None and _switched_on(harness, kind, borrows, env) else None


def source_file(harness: str, kind: str, env: Mapping[str, str] | None = None) -> Path | None:
    """Where `harness` reads a borrowed global or hook file while borrowing is enabled."""
    from moxi.paths import home

    rule = enabled(harness, kind, env)
    if rule is None:
        return None
    owner = takes.ROWS[rule.owner]
    name = owner.global_name if kind == "global" else owner.settings_name
    return home(env) / rule.owner_dir.removeprefix("~/") / name


def _switched_on(harness: str, kind: str, borrows: takes.Borrows,
                 env: Mapping[str, str]) -> bool:
    config = _config(harness, env)
    if kind in _IMPORTED and _table(config, f"{borrows.owner}_compat").get("imported") is True:
        return False
    word = env.get(borrows.env, "").strip().lower()
    if word in _ON | _OFF:
        return word in _ON
    return _table(_table(config, "compat"), borrows.owner).get(borrows.key) is not False


def _config(harness: str, env: Mapping[str, str]) -> Mapping:
    """The keys of `harness`'s `config.toml`; none when it can't be read."""
    try:
        return tomllib.loads((hz.home(harness, env) / "config.toml")
                             .read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _table(config: Mapping, name: str) -> Mapping:
    found = config.get(name)
    return found if isinstance(found, Mapping) else {}


__all__ = ["enabled", "read_by", "source_file"]
