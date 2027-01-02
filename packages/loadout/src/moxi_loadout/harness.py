"""Where each harness keeps its files, and how loadout reads and rewrites them.

Homes, honouring the harnesses' own variables. Each resolver takes the environment to read
(`os.environ` without one) and reads it only by name, so a page can resolve the homes the
user's terminal would (`moxi_loadout.homes`); `~` is the home folder that environment
places (`moxi.paths.home`):

- Claude Code: `$CLAUDE_CONFIG_DIR`, else `~/.claude`: `settings.json` (hooks and
  permission rules) and `CLAUDE.md` (the global file). Its MCP servers are in
  `$CLAUDE_CONFIG_DIR/.claude.json` when the variable is set, else `~/.claude.json`. A
  leading `~` in `CLAUDE_CONFIG_DIR` is the home folder, for both
  (`moxi.paths.claude_home`).
- Codex: `$CODEX_HOME`, else `~/.codex`: `hooks.json`, `rules/loadout.rules` (a whole file
  loadout owns), `AGENTS.md`, and `config.toml` (its MCP servers, read only: the `codex`
  CLI writes them). Runs of Codex 0.172.0 read `hooks.json` and the rules file.
- OpenCode: `$OPENCODE_CONFIG_DIR` when set, else `$XDG_CONFIG_HOME/opencode`, else
  `~/.config/opencode`, as OpenCode resolves it: `opencode.json` and `AGENTS.md`. A run of
  OpenCode 1.19.5 confirmed the `AGENTS.md` facts: it reads the XDG one; with the variable
  set it reads the one under it instead, and not the XDG one even when the variable's has
  none; and it doesn't read `~/.claude/CLAUDE.md` while its own `AGENTS.md` exists, even
  empty (a dangling link counts as absent). Runs read the `opencode.json` shapes
  loadout writes too. Its skills and agents folders (the
  opencode row in the core's harness table) keep the XDG form, `opencode_xdg_home`:
  OpenCode reads skills and agents from the XDG folder and from `$OPENCODE_CONFIG_DIR`
  both, so the XDG row reaches it either way.
- Pi: `$PI_CODING_AGENT_DIR`, else `~/.pi/agent`, as `moxi.paths.pi_agent_dir`
  resolves Pi's own path forms: `mcp.json`, `AGENTS.md` and `skills/`. Its hooks and
  permission rules stand through loadout's extension in `extensions/moxi-loadout/`;
  Pi has no agent form in loadout.
- Grok: `$GROK_HOME`, else `~/.grok`: `config.toml` (permission rules and MCP servers, which
  loadout writes itself), `AGENTS.md`, `skills/` and `agents/`.
- Antigravity: two folders and no variable that moves them. `~/.gemini/config`, its home
  here: `AGENTS.md`, `skills/`, `agents/`, `hooks.json` and `mcp_config.json`; and its
  program's own folder, `~/.gemini/antigravity-cli`: `settings.json` (permission rules).
  Which kind goes in which file is its row's `kind_files` (`kind_file`).

Which harnesses there are, and the names of their files, is `moxi_loadout.takes`'s table.

A `Doc` is one harness file read once, and `write(doc, harness, keep)` the one write per
file: both are the core's (`moxi.harnessfile`), which Claude's other writers share, with
loadout's own lines. JSON files are read with `json` and written back with their key
order and the indent of their first indented line (two spaces if none); a file that
doesn't parse as a JSON object (comments, `.jsonc`, a syntax error) is refused with one
line that says loadout leaves it. Grok's `config.toml` is a `moxi_loadout.tomldoc.TomlDoc`,
which keeps its comments and order. Text files are read as UTF-8, and any bytes that aren't
are written back as they were. A write keeps a backup of the old bytes in
`DATA/loadout/backups/<harness>/<stamp>-<name>` (0600, pruned past `keep`), re-reads the
file (bytes changed since the plan: the write is dropped), then writes it with
`moxi.files.atomic_write` in the file's own mode. A link is written through, to the file
it points at. A missing parent folder is made with the ordinary mode.
"""

from __future__ import annotations

import os
from collections.abc import Iterable, Mapping
from pathlib import Path

from moxi import harnesses as harness_table, harnessfile
from moxi.paths import claude_home

from moxi_loadout import hook_files, takes

#: The harnesses loadout writes for, in its table's order.
HARNESSES = tuple(takes.ROWS)


def claude_json(env: Mapping[str, str] | None = None) -> Path:
    """Claude's MCP file: in Claude's folder when `CLAUDE_CONFIG_DIR` is set, else in the
    home folder. Its `~` reads as `settings.json`'s does."""
    facts = harness_table.built_in()["claude"]
    if _env(env).get(facts.own_dir_env):
        own_dir = harness_table.own_dir("claude", env)
        assert own_dir is not None
        return own_dir / ".claude.json"
    return _home(env) / ".claude.json"


def codex_home(env: Mapping[str, str] | None = None) -> Path:
    found = harness_table.own_dir("codex", env)
    assert found is not None
    return found


def opencode_home(env: Mapping[str, str] | None = None) -> Path:
    """Where OpenCode reads its `AGENTS.md` and `opencode.json`."""
    return home("opencode", env)


def opencode_xdg_home(env: Mapping[str, str] | None = None) -> Path:
    """OpenCode's folder under the XDG config home, which its skills and agents folders
    stay under whatever `OPENCODE_CONFIG_DIR` says."""
    found = harness_table.config_dir("opencode", env)
    assert found is not None
    return found


def pi_home(env: Mapping[str, str] | None = None) -> Path:
    """Pi's agent folder, through the core's reader of Pi's own path rules."""
    from moxi.paths import pi_agent_dir

    return pi_agent_dir(env)


def home(harness: str, env: Mapping[str, str] | None = None) -> Path:
    """The folder `harness`, one of `HARNESSES`, reads its settings and global text from:
    its own variable's folder when that is set, else the one the core's row gives a
    person's own files. Pi's path forms have a reader of their own."""
    if harness not in takes.ROWS:
        raise KeyError(harness)
    if harness == "pi":
        return pi_home(env)
    facts = harness_table.built_in()[harness]
    named = facts.own_dir_env and _env(env).get(facts.own_dir_env)
    found = (harness_table.own_dir if named else harness_table.config_dir)(harness, env)
    assert found is not None
    return found


def place_dir(harness: str, kind: str, table: Mapping = {}) -> Path | None:
    """The folder of `harness`'s that loadout places `kind` into by itself at user scope
    (its row's `place_dirs`); None where the core's harness `table` (`moxi.place.harnesses`)
    says: a row of the user's own that names a folder for the kind wins. Pi's folder is
    always its own."""
    row = takes.ROWS.get(harness)
    if row is None or kind not in row.place_dirs:
        return None
    if harness != "pi" and harness in table and table[harness].harness_dir(kind) is not None:
        return None
    return home(harness) / row.place_dirs[kind]


def present(names: Iterable[str], env: Mapping[str, str] | None = None) -> list[str]:
    """Which of `names` (the core harness table's) are on this machine, in their order.

    A harness whose row in loadout's table names `presence_dirs` is on it while one of
    them holds something loadout didn't put there (`moxi_loadout.presence`), which also
    decides whether it gets the items that don't name it. Any other that loadout knows is
    on it when its home above is a folder, as the sessions catalog skips a harness whose
    home is absent. A row loadout knows no home for is counted as present, since nothing
    here can tell. `harness_row.present` is another fact: whether the table has an
    opencode row at all."""
    from moxi_loadout import presence

    out = []
    for name in names:
        if name not in HARNESSES:
            out.append(name)
            continue
        try:
            if presence.is_present(name, env=env) if takes.ROWS[name].presence_dirs \
                    else home(name, env).is_dir():
                out.append(name)
        except (OSError, ValueError, LookupError):
            continue
    return out


#: The states of a row that say something stands where it places: loadout's placement, or
#: what is in its way.
STANDING = frozenset({"ok", "partly", "stale", "modified", "blocked"})


def shown(names: Iterable[str], rows: Iterable[tuple[str | None, str, str | None]],
          env: Mapping[str, str] | None = None) -> list[str]:
    """Which of `names` the page draws, in their order: each `present` one, and one that
    isn't present while one of its `rows` (`(harness, state, target)`) is `STANDING` at a
    target, so an item that names a harness that isn't there is drawn once it is placed. A harness not present with only `missing` or
    `off` rows, or rows that place nowhere (a section that can't be placed), isn't drawn,
    and its rows aren't counted."""
    names = list(names)
    standing = {h for h, state, target in rows if state in STANDING and target}
    here = set(present(names, env))
    return [name for name in names if name in here or name in standing]


def settings_file(harness: str) -> Path | None:
    """The file a harness's hooks and settings go in: Claude's `settings.json`, Codex's
    `hooks.json`, OpenCode's `opencode.json`, Grok's `config.toml`, Muse's `settings.json`,
    Antigravity's `hooks.json`. Pi's MCP-only file is `mcp.json`. A kind kept in a file of
    its own is `kind_file`'s."""
    row = takes.ROWS.get(harness)
    return None if row is None else home(harness) / row.settings_name


def kind_file(harness: str, kind: str, env: Mapping[str, str] | None = None) -> Path | None:
    """The file `harness`'s entries of `kind` (`hook`, `permissions`, `mcp`) go in: its
    row's place for the kind (`Takes.kind_files`), else its settings file."""
    row = takes.ROWS.get(harness)
    if row is None:
        return None
    return where(harness, row.kind_files.get(kind, row.settings_name), env)


def where(harness: str, relative: str, env: Mapping[str, str] | None = None) -> Path:
    """The path a place in `harness`'s row names: under its own folder when it starts
    with `takes.OWN_DIR`, else under its home."""
    if relative == takes.OWN_DIR.rstrip("/") or relative.startswith(takes.OWN_DIR):
        found = harness_table.own_dir(harness, env)
        assert found is not None
        rest = relative.removeprefix(takes.OWN_DIR.rstrip("/")).lstrip("/")
        return found / rest if rest else found
    return home(harness, env) / relative


def _env(env: Mapping[str, str] | None) -> Mapping[str, str]:
    return os.environ if env is None else env


def _home(env: Mapping[str, str] | None) -> Path:
    from moxi import paths

    return paths.home(env)


def global_file(harness: str) -> Path:
    return home(harness) / takes.ROWS[harness].global_name


def rules_file() -> Path:
    return codex_home() / "rules" / "loadout.rules"


def entry_files(harness: str, env: Mapping[str, str] | None = None) -> list[Path]:
    """Every file of `harness` that loadout's entries go in, for the account `env` names."""
    home_dir, row = home(harness, env), takes.ROWS[harness]
    found = [home_dir / row.global_name, home_dir / row.settings_name]
    found += [p for p in (where(harness, place, env) for place in row.kind_files.values())
              if p not in found]
    if harness == "claude":
        found.append(claude_json(env))
    elif harness == "pi":
        from moxi_loadout import pi_files

        found += [pi_files.index_file(env), pi_files.data_file(env)]
    elif harness == "codex":
        found += [home_dir / rules_file().relative_to(codex_home()), home_dir / "config.toml"]
    elif harness == "grok":
        found.append(home_dir / hook_files.GROK_FILE)
    return found


class Refused(harnessfile.Refused):
    """A harness file loadout can't use as it is: one line naming it and why."""


# What loadout does about a file the core's `Doc` refuses, after the core's line, by the
# refusal's cause.
_LEFT = {
    harnessfile.NOT_JSON:
        "; loadout leaves it, so its entries for this harness are not written",
    harnessfile.NOT_OBJECT: "; loadout leaves it",
}


class Doc(harnessfile.Doc):
    """One harness file as read: `raw` (None when missing), and `data` (a dict for JSON,
    a str for text) that the writers change in place. A refusal is loadout's `Refused`,
    its line saying what loadout does about the file and its `cause` the core's."""

    def __init__(self, path: Path, kind: str):
        try:
            super().__init__(path, kind)
        except harnessfile.Refused as exc:
            raise Refused(f"{exc}{_LEFT.get(exc.cause, '')}", cause=exc.cause) from None


class StrictJson(Doc):
    """A harness file of plain JSON, for a harness that drops a whole file it can't read:
    a comment, a trailing comma, `NaN` or a number out of range, or a value that isn't an
    object, is refused (Muse's `settings.json`, each of Antigravity's files)."""

    def __init__(self, path: Path):
        super().__init__(path, "json")

    def _json(self) -> dict:
        import json

        if self.raw is None:
            return {}
        try:
            data = json.loads(self.raw.decode("utf-8"), parse_constant=_invalid_constant,
                              parse_float=_float)
        except ValueError as exc:
            raise Refused(f"{self.path} needs plain JSON ({exc})",
                          cause=harnessfile.NOT_JSON) from None
        if not isinstance(data, dict):
            raise Refused(f"{self.path} needs a JSON object", cause=harnessfile.NOT_OBJECT)
        return data


def _invalid_constant(value: str):
    raise ValueError(f"{value} is outside JSON")


def _float(text: str) -> float:
    import math

    value = float(text)
    if not math.isfinite(value):
        raise ValueError("number is out of range")
    return value


def write(doc: Doc, harness: str, keep: int, *, remove_empty: bool = False,
          keep_copy=None) -> str | None:
    """Write `doc` back once, or remove it when `remove_empty` and nothing is left in it.
    With `keep_copy`, `keep_copy(path, now)` is called first with the bytes just read
    again and checked; when it raises `OSError` nothing is written. Returns None when
    written, else the line saying why not."""
    return harnessfile.write(
        doc, _backups(harness), keep, remove_empty=remove_empty, keep_copy=keep_copy,
        changed_line=f"{doc.path} changed while planning; run install again")


def backup(path: Path, harness: str, data: bytes, keep: int) -> Path:
    """Keep `data`, file `path`'s bytes before a write, under the backups store, and
    prune that file's backups to the newest `keep`."""
    return harnessfile.backup(path, _backups(harness), data, keep)


def _backups(harness: str) -> Path:
    from moxi_loadout import stores

    return stores.backups_dir() / harness


__all__ = ["HARNESSES", "STANDING", "present", "shown", "claude_home",
           "claude_json", "codex_home", "opencode_home", "opencode_xdg_home", "pi_home", "home",
           "place_dir", "settings_file", "kind_file", "where", "global_file", "rules_file", "entry_files", "Refused",
           "Doc", "StrictJson", "write", "backup"]
