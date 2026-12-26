"""What each harness takes from loadout: one table, a row per harness.

Every part of loadout that loops over harnesses, or asks whether one takes a kind of item
and where it goes, reads `ROWS`. A row says, for each kind, the form the harness reads it
in, which names the converter (`moxi_loadout.convert.CONVERTERS`) or the writer
(`moxi_loadout.entries.WRITERS`) that makes it, and where it stands. What one harness
alone does (OpenCode's order of rules, Claude's and Codex's own `mcp add`) is code beside
its writer, not a cell here.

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
    converter or writer is found; None means loadout gives it none, and `off` is then why:
    the reason of the row each item of the kind reads `off` with. `note` is a line said of
    each item of the kind, with `{name}` for the item's name, and `code` its note code
    (`moxi_loadout.entries.NOTE_CODES`).

    `own_keys` says what an item's table may hold under the harness's name
    (`[permissions.<n>.<harness>]`): None, no such key; empty, any key, which the writer
    reads; else lists by these names and nothing else. `confirmed` is whether a run of
    the harness has shown that it reads the form as loadout writes it; where none has, a
    note says so, and the row's state stays what it is."""

    form: str | None
    off: str = ""
    note: str = ""
    code: str = ""
    own_keys: tuple[str, ...] | None = None
    confirmed: bool = True


@dataclass(frozen=True)
class Takes:
    """One harness's row.

    `settings_name` is the JSON file its hooks and settings go in and `global_name` its
    global text, both in its home (`moxi_loadout.harness.home`). `agent` is how it takes
    an agent file, and `agent_suffix` how that file's name ends there. `hook`,
    `permissions` and `mcp` are how it takes those kinds. `global_form` is how it gets
    the global text: `imports`, a line naming each file, or `block`, the assembled text.
    `unconfirmed` is what a run says of the forms not yet `confirmed`.

    `place_dirs` names, by kind, the folders under its home that loadout places into by
    itself, for a harness the core's table gives no folder; such a harness is one of
    loadout's whether or not the core's table has a row for it. `source_suffixes` gives,
    by kind, how a project's own item ends when it stands in this harness's project
    folder and loadout reads it there as a source.

    `presence_dirs` names the folders, from its home, that show whether the harness is
    here (`moxi_loadout.presence`): while none holds anything but loadout's own things, it
    gets only the items that name it. None named: it gets every item with no list."""

    name: str
    settings_name: str
    global_name: str
    agent: Kind
    hook: Kind
    permissions: Kind
    mcp: Kind
    agent_suffix: str = ".md"
    global_form: str = "block"
    unconfirmed: str = ""
    place_dirs: Mapping[str, str] = field(default_factory=dict)
    source_suffixes: Mapping[str, str] = field(default_factory=dict)
    presence_dirs: tuple[str, ...] = ()

    def kind(self, kind: str) -> Kind:
        """How it takes `kind`: `agent`, `hook`, `permissions` or `mcp`."""
        return {"agent": self.agent, "hook": self.hook, "permissions": self.permissions,
                "mcp": self.mcp}[kind]


#: The rows, by name, in the order loadout goes through them.
ROWS: Mapping[str, Takes] = {row.name: row for row in (
    Takes("claude", "settings.json", "CLAUDE.md",
          agent=Kind("as-is"),
          hook=Kind("command-groups"),
          permissions=Kind("claude-lists", own_keys=("allow", "deny", "ask")),
          mcp=Kind("claude-cli"),
          global_form="imports",
          source_suffixes={"skill": "", "agent": ".md"}),
    Takes("codex", "hooks.json", "AGENTS.md",
          agent=Kind("codex-toml", own_keys=()),
          agent_suffix=".toml",
          hook=Kind("command-groups",
                    note="hook {name}: codex runs a new hook only once you trust it in codex",
                    code="trust", confirmed=False),
          permissions=Kind("codex-rules", own_keys=(), confirmed=False),
          mcp=Kind("codex-cli"),
          unconfirmed="not yet confirmed by a run: that codex reads hooks.json and "
                      "rules/loadout.rules as loadout writes them, and how codex asks you "
                      "to trust a new hook",
          source_suffixes={"agent": ".toml"}),
    Takes("opencode", "opencode.json", "AGENTS.md",
          agent=Kind("opencode-markdown", own_keys=()),
          hook=Kind(None, "OpenCode takes no hooks; it extends by plugins"),
          permissions=Kind("opencode-patterns", own_keys=(), confirmed=False),
          mcp=Kind("opencode-servers", confirmed=False),
          unconfirmed="not yet confirmed by a run: the opencode.json shapes loadout "
                      "writes (permission, mcp), which follow OpenCode's published "
                      "schema"),
    Takes("pi", "mcp.json", "AGENTS.md",
          agent=Kind(None, "Pi doesn't read loadout agent files"),
          hook=Kind(None, "loadout writes no hooks for Pi"),
          permissions=Kind(None, "loadout writes no permission rules for Pi"),
          mcp=Kind("pi-servers"),
          place_dirs={"skill": "skills"},
          presence_dirs=(".",)),
)}

#: The harness a `.toml` agent source is placed for, the only one that reads one.
TOML_HARNESS = next(row.name for row in ROWS.values()
                    if row.source_suffixes.get("agent") == ".toml")


def names(table: Iterable[str]) -> list[str]:
    """The harnesses a run goes through: the core's harness `table`, in its order, then
    each one here that loadout places for by itself and `table` leaves out."""
    out = list(table)
    return out + [row.name for row in ROWS.values() if row.place_dirs and row.name not in out]


def with_own_keys(kind: str) -> list[str]:
    """The harnesses an item of `kind` may have a table of its own for, in `ROWS`' order."""
    return [row.name for row in ROWS.values() if row.kind(kind).own_keys is not None]


__all__ = ["Kind", "Takes", "ROWS", "TOML_HARNESS", "names", "with_own_keys"]
