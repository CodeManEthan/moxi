"""Read the borrowing rules in the harness table and the switches that apply to them."""

from __future__ import annotations

import json
import os
import re
import tomllib
from collections.abc import Iterable, Mapping
from pathlib import Path

from moxi import paths

from moxi_loadout import convert, limits, takes
from moxi_loadout import harness as hz

#: The words that switch a variable of Grok's off and on; any other says nothing.
_OFF = frozenset({"0", "false", "no", "off"})
_ON = frozenset({"1", "true", "yes", "on"})
_GROK_SUBAGENTS_ENV = "GROK_SUBAGENTS"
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
    config = read_config(harness, env) if harness == "grok" else {}
    return _sources(harness, kind, project=project, env=env, config=config)


def _sources(harness: str, kind: str, *, project: bool, env: Mapping[str, str],
             config: Mapping | None) -> tuple[takes.Borrows, ...]:
    row = takes.ROWS.get(harness)
    if config is None or row is None or not (rules := row.borrows.get(kind)):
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
    return _read_toml(hz.home(harness, env) / "config.toml")


def _read_toml(file: Path) -> Mapping | None:
    try:
        return tomllib.loads(file.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (LookupError, OSError, ValueError):
        return None


def _table(config: Mapping, name: str) -> Mapping:
    found = config.get(name)
    return found if isinstance(found, Mapping) else {}


def switch(rule: takes.Borrows) -> str:
    """How to switch off this source, where the harness has a switch."""
    if rule.compat_key:
        return (f"set {rule.compat_key} = false under [compat.{rule.owner}] in Grok's "
                f"config.toml or set {rule.env_switches[0]}=false")
    if rule.env_switches:
        return " or ".join(f"set {name}=1" for name in rule.env_switches)
    return rule.hint


def file_reasons(harness: str, kind: str, name: str, *, root: Path | None) -> list[str]:
    """Files in the vendor's discovery locations for an off skill or agent row."""
    config = read_config(harness) if harness in ("grok", "codex") else {}
    rules = _sources(harness, kind, project=root is not None, env=os.environ, config=config)
    if config is None:
        return []
    if harness == "grok" and kind == "agent":
        return _grok_agent_reasons(name, config, rules, root=root)
    if harness == "grok" and kind == "skill":
        return _grok_skill_reasons(name, config, rules, root=root)
    if kind != "skill":
        return []
    home = paths.home()
    reasons = []
    for rule in rules:
        file = (root or home) / rule.path.removeprefix("~/") / name / "SKILL.md"
        fields = _frontmatter(file)
        if (fields.get("description") and fields.get("name", name) == name
                and _skill_enabled(harness, config, name, file, root=root)):
            when = " in a trusted project" if root is not None and harness == "pi" else ""
            hint = switch(rule)
            reason = f"{harness} still reads a copy at {file}{when}."
            if hint:
                reason += f" To stop borrowing, {hint}."
            reasons.append(reason)
    return reasons


def _grok_skill_reasons(name: str, config: Mapping, rules: tuple[takes.Borrows, ...], *,
                        root: Path | None) -> list[str]:
    home = paths.home()
    own = root / ".grok" if root is not None else hz.home("grok")
    locations = [own / takes.ROWS["grok"].place_dirs["skill"]]
    locations.extend((root or home) / rule.path.removeprefix("~/") for rule in rules)
    when = " in a trusted project" if root is not None else ""
    for skills_dir in locations:
        for file in sorted(skills_dir.glob("*/SKILL.md")):
            fields = _frontmatter(file)
            if (fields.get("description") and fields.get("name", file.parent.name) == name
                    and _skill_enabled("grok", config, name, file, root=root)):
                return [f"Grok still reads a skill of this name at {file}{when}. To hide this skill, "
                        f"set disabled = [{json.dumps(name)}] under [skills] in Grok's config.toml."]
    return []


def _frontmatter(file: Path) -> dict:
    try:
        fields, _ = convert.read(file)
    except (OSError, ValueError):
        return {}
    return fields


def _grok_agent_reasons(name: str, config: Mapping, rules: tuple[takes.Borrows, ...], *,
                        root: Path | None) -> list[str]:
    subagents = _table(config, "subagents")
    word = os.environ.get(_GROK_SUBAGENTS_ENV, "").strip().lower()
    if word in _OFF or (word not in _ON and subagents.get("enabled") is False):
        return []
    if _table(subagents, "toggle").get(name) is False:
        return []
    advice = (f"To hide this agent, set {json.dumps(name)} = false under [subagents.toggle] "
              "in Grok's config.toml.")
    home = paths.home()
    # Grok still reads its default agent directory when GROK_HOME points elsewhere.
    own = [hz.home("grok"), home / ".grok"]
    if root is not None:
        own.insert(0, root / ".grok")
    agent_dir = takes.ROWS["grok"].place_dirs["agent"]
    if found := _find_agent(name, (base / agent_dir for base in dict.fromkeys(own))):
        file, _ = found
        return [f"Grok still reads an agent of this name at {file}. {advice}"]
    if found := _find_agent(name, ((root or home) / rule.path.removeprefix("~/") for rule in rules)):
        file, fields = found
        return [f"Grok still reads the raw Claude agent at {file}.{_grok_agent_warning(fields)} "
                f"Grok has no switch for all Claude agent files. {advice}"]
    return []


def _find_agent(name: str, locations: Iterable[Path]) -> tuple[Path, dict] | None:
    for agents_dir in locations:
        for file in sorted(agents_dir.glob(f"*{convert.SOURCE_SUFFIX}")):
            fields = _frontmatter(file)
            if fields.get("name") == name and fields.get("description"):
                return file, fields
    return None


def _grok_agent_warning(fields: Mapping) -> str:
    every_tool = (" Grok can give this agent every tool because the raw file's tool limits "
                  "do not carry over.")
    try:
        raw = limits.read(fields)
    except TypeError:
        return every_tool
    allowed = set(raw.allowed or ())
    if any(not _grok_keeps_tool_limit(entry) for entry in allowed - {"NotebookEdit"}):
        return every_tool
    warning = ""
    if raw.denied or any(entry.startswith("permissionMode:") for entry in raw.others):
        warning = (every_tool if raw.allowed is None
                   else " Grok can give this agent tools the raw file rules out.")
    if "NotebookEdit" in allowed:
        edit = " Grok can edit any file with NotebookEdit."
        if not allowed & {"Bash", "PowerShell"}:
            edit = " With these tools Grok can edit any file and gets no shell tool."
        warning += edit
    return warning


def _grok_keeps_tool_limit(entry: str) -> bool:
    if entry in takes.GROK_RAW_AGENT_TOOLS or re.fullmatch(r"Agent\([^(),*]+\)", entry):
        return True
    if limits.is_mcp(entry) and "(" not in entry and ")" not in entry:
        return all(limits.server_and_tool(entry))
    return False


def _skill_enabled(harness: str, config: Mapping, name: str, file: Path, *,
                   root: Path | None) -> bool:
    if harness == "codex":
        configs = [config]
        if root is not None:
            configs.append(_read_toml(root / ".codex" / "config.toml"))
        return all(cfg is not None and not _codex_skill_disabled(cfg, file) for cfg in configs)
    if harness == "grok":
        skills = _table(config, "skills")
        disabled, ignore = skills.get("disabled", []), skills.get("ignore", [])
        return (isinstance(disabled, list) and name not in disabled and isinstance(ignore, list)
                and not any(_ignores(file, part, root=root) for part in ignore
                            if isinstance(part, str) and part))
    return True


def _codex_skill_disabled(config: Mapping, file: Path) -> bool:
    rows = _table(config, "skills").get("config", [])
    return not isinstance(rows, list) or any(
        isinstance(row, Mapping) and row.get("enabled") is False
        and (row.get("name") == file.parent.name or (
            isinstance(row.get("path"), str)
            and os.path.realpath(os.path.expanduser(row["path"])) == os.path.realpath(file)
        )) for row in rows)


def _ignores(file: Path, part: str, *, root: Path | None) -> bool:
    path = (root or paths.home()) / os.path.expanduser(part)
    # Grok follows a skill folder link and compares the SKILL.md name at its destination.
    resolved_file = Path(os.path.realpath(file.parent)) / file.name
    resolved_path = (Path(os.path.realpath(path.parent)) / path.name
                     if path.name == file.name else Path(os.path.realpath(path)))
    return file.is_relative_to(path) or resolved_file.is_relative_to(resolved_path)


__all__ = ["enabled", "file_reasons", "is_imported", "read_by", "read_config", "source_file",
           "sources", "switch"]
