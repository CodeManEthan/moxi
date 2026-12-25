"""What each harness takes from loadout: one table, a row per harness.

Every part of loadout that loops over harnesses, or asks whether one takes a kind of item
and where it goes, reads `ROWS`. A row says, for each kind, the form the harness reads it
in, which names the converter that makes it, and where it stands. What one
harness alone does (OpenCode's order of rules, Claude's and Codex's own `mcp add`) is
code beside its writer, not a cell here.

The folders themselves come from the core's harness rows (`moxi_loadout.harness`), and a
harness of the user's own, with a row in the core's `harnesses` setting and none here,
gets skills and Markdown agent files as they are, and nothing else.

Plain data: this module imports nothing of loadout's.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Kind:
    """How a harness takes one kind of item. `form` names the form it reads, by which the
    converter is found; None means loadout gives it none, and `note` is the
    line that says so."""

    form: str | None
    note: str = ""


@dataclass(frozen=True)
class Takes:
    """One harness's row.

    `settings_name` is the JSON file its hooks and settings go in and `global_name` its
    global text, both in its home (`moxi_loadout.harness.home`). `agent` is how it takes
    an agent file, and `agent_suffix` how that file's name ends there.

    `place_dirs` names, by kind, the folders under its home that loadout places into by
    itself, for a harness the core's table gives no folder; such a harness is one of
    loadout's whether or not the core's table has a row for it. `source_suffixes` gives,
    by kind, how a project's own item ends when it stands in this harness's project
    folder and loadout reads it there as a source."""

    name: str
    settings_name: str
    global_name: str
    agent: Kind
    agent_suffix: str = ".md"
    place_dirs: Mapping[str, str] = field(default_factory=dict)
    source_suffixes: Mapping[str, str] = field(default_factory=dict)


#: The rows, by name, in the order loadout goes through them.
ROWS: Mapping[str, Takes] = {row.name: row for row in (
    Takes("claude", "settings.json", "CLAUDE.md",
          agent=Kind("as-is"),
          source_suffixes={"skill": "", "agent": ".md"}),
    Takes("codex", "hooks.json", "AGENTS.md",
          agent=Kind("codex-toml"),
          agent_suffix=".toml",
          source_suffixes={"agent": ".toml"}),
    Takes("opencode", "opencode.json", "AGENTS.md",
          agent=Kind("opencode-markdown")),
    Takes("pi", "mcp.json", "AGENTS.md",
          agent=Kind(None, "Pi doesn't read loadout agent files"),
          place_dirs={"skill": "skills"}),
)}

#: The harness a `.toml` agent source is placed for, the only one that reads one.
TOML_HARNESS = next(row.name for row in ROWS.values()
                    if row.source_suffixes.get("agent") == ".toml")


def names(table: Iterable[str]) -> list[str]:
    """The harnesses a run goes through: the core's harness `table`, in its order, then
    each one here that loadout places for by itself and `table` leaves out."""
    out = list(table)
    return out + [row.name for row in ROWS.values() if row.place_dirs and row.name not in out]


__all__ = ["Kind", "Takes", "ROWS", "TOML_HARNESS", "names"]
