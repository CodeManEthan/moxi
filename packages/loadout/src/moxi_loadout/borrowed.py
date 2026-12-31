"""Read the borrowing rules in the harness table and the switches that apply to them."""

from __future__ import annotations

import json
import os
import re
import tomllib
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path

from moxi import paths
from moxi import harnesses as harness_table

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
    config = _borrowing_config(harness, env)
    # Grok's primary-file comparison uses the defaults for an unreadable config.
    if config is None and harness != "grok":
        return None
    return rule if _switched_on(harness, rule, env, config or {}) else None


def source_file(harness: str, kind: str, env: Mapping[str, str] | None = None) -> Path | None:
    """Where `harness` reads a borrowed global or hook file while borrowing is enabled."""
    rule = enabled(harness, kind, env)
    return None if rule is None else paths.home(env) / rule.path.removeprefix("~/")


def sources(harness: str, kind: str, *, project: bool = False,
            env: Mapping[str, str] | None = None) -> tuple[takes.Borrows, ...]:
    """Rules for this scope whose source switches allow discovery."""
    env = os.environ if env is None else env
    config = _borrowing_config(harness, env)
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
        return (not borrows.context_key
                or _table(config, "context").get(borrows.context_key) is not False)
    word = env.get(borrows.env_switches[0], "").strip().lower()
    if word in _ON | _OFF:
        return word in _ON
    return _table(_table(config, "compat"), borrows.owner).get(borrows.compat_key) is not False


def is_imported(config: Mapping) -> bool:
    return _table(config, "claude_compat").get("imported") is True


def read_config(harness: str, env: Mapping[str, str] | None = None) -> Mapping | None:
    """Read the harness's switch file. Missing uses defaults, unreadable is unknown."""
    home_dir = hz.home(harness, env)
    if harness == "muse":
        return _read_config(home_dir / takes.ROWS[harness].settings_name, json.loads)
    return _read_toml(home_dir / "config.toml")


def _borrowing_config(harness: str, env: Mapping[str, str]) -> Mapping | None:
    return read_config(harness, env) if harness in ("grok", "muse") else {}


def _read_toml(file: Path) -> Mapping | None:
    return _read_config(file, tomllib.loads)


def _read_config(file: Path, loads) -> Mapping | None:
    try:
        data = loads(file.read_text(encoding="utf-8"))
        return data if isinstance(data, Mapping) else None
    except FileNotFoundError:
        return {}
    except (LookupError, OSError, ValueError, RecursionError):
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
    if rule.context_key:
        return f"set context.{rule.context_key} to false in Muse's settings.json"
    return rule.hint


def file_reasons(harness: str, kind: str, name: str, *, root: Path | None,
                 fields_by_file: dict[Path, dict] | None = None) -> list[str]:
    """Files in the vendor's discovery locations for an off skill or agent row."""
    config = read_config(harness) if harness in ("codex", "grok", "muse") else {}
    if config is None:
        return []
    fields_by_file = {} if fields_by_file is None else fields_by_file
    if harness == "grok" and kind in ("agent", "skill"):
        return _grok_file_reasons(kind, name, config, fields_by_file, root=root)
    if kind != "skill":
        return []
    if harness == "muse":
        return _muse_file_reasons(name, config, fields_by_file, root=root)
    # A project row asks the user's locations too: the harness reads them in every project.
    bases = (None,) if root is None else (root, None)
    home = paths.home()
    reasons = []
    files = set()
    for base in bases:
        for rule in _sources(harness, kind, project=base is not None, env=os.environ,
                             config=config):
            file = (base or home) / rule.path.removeprefix("~/") / name / "SKILL.md"
            if file in files:
                continue
            files.add(file)
            fields = _frontmatter(file, fields_by_file)
            if not (fields.get("description") and fields.get("name", name) == name
                    and _skill_enabled(harness, config, name, file, root=root)):
                continue
            when = " in a trusted project" if base is not None and harness == "pi" else ""
            hint = switch(rule)
            reason = f"{harness} still reads a copy at {file}{when}."
            if hint:
                reason += f" To stop borrowing, {hint}."
            reasons.append(reason)
    return reasons


def _frontmatter(file: Path, fields_by_file: dict[Path, dict]) -> dict:
    if file not in fields_by_file:
        try:
            fields, _ = convert.read(file)
        except (OSError, RecursionError, ValueError):
            fields = {}
        fields_by_file[file] = fields
    return fields_by_file[file]


def skill_has_description(fields: Mapping) -> bool:
    description = fields.get("description")
    return isinstance(description, str) and bool(description.strip())


def _muse_locations(config: Mapping, *, root: Path | None
                    ) -> Iterator[tuple[Path, str, Path | None]]:
    env = os.environ
    home = paths.home()
    if root is not None:
        for rule in _sources("muse", "skill", project=True, env=env, config=config):
            yield root / rule.path, rule.path, root
    yield hz.home("muse") / "skills", "$CONFIG_DIR/skills", None
    for rule in _sources("muse", "skill", project=False, env=env, config=config):
        if rule.owner == "codex" and env.get(harness_table.built_in()["codex"].own_dir_env):
            yield hz.codex_home() / "skills", "$CODEX_HOME/skills", None
        else:
            relative = rule.path.removeprefix("~/")
            yield home / relative, f"$HOME/{relative}", None


def _muse_activation(config: Mapping, root: Path | None) -> tuple[Mapping, str]:
    activation = _table(_table(config, "skills"), "activation")
    if root is None:
        return _table(activation, "user"), "skills.activation.user"
    project = str(root)
    if os.name == "nt" and not project.startswith("\\\\?\\"):
        project = ("\\\\?\\UNC\\" + project[2:] if project.startswith("\\\\")
                   else "\\\\?\\" + project)
    return _table(_table(activation, "projects"), project), (
        f"skills.activation.projects under {json.dumps(project)}")


def _muse_file_reasons(name: str, config: Mapping, fields_by_file: dict[Path, dict], *,
                       root: Path | None) -> list[str]:
    for item_dir, prefix, scope_root in _muse_locations(config, root=root):
        for file in sorted(item_dir.glob("*/SKILL.md")):
            fields = _frontmatter(file, fields_by_file)
            if fields.get("name", file.parent.name) != name or not skill_has_description(fields):
                continue
            values, location = _muse_activation(config, scope_root)
            key = f"{prefix}/{file.parent.name}/SKILL.md"
            if values.get(key) == "off":
                return []
            when = " when started in this trusted project" if scope_root is not None else ""
            return [f"Muse still reads a skill of this name at {file}{when}. To hide the "
                    f"name, set {json.dumps(key)} to \"off\" in {location} in Muse's "
                    "settings.json. Muse skips the other copies too."]
    return []


def antigravity_first_skill(name: str, env: Mapping[str, str] | None = None) -> Path | None:
    """The `SKILL.md` of a skill named `name` that Antigravity reads before its config
    folder's, from the folders of `takes.ANTIGRAVITY_FIRST_SKILLS` in their order, or None.
    It lists a skill by its frontmatter's `name`, else by its folder's, and not one
    without frontmatter."""
    for place in takes.ANTIGRAVITY_FIRST_SKILLS:
        skills_dir = (hz.where("antigravity", place, env) if place.startswith(takes.OWN_DIR)
                      else paths.home(env) / place.removeprefix("~/"))
        try:
            files = sorted(skills_dir.glob("*/SKILL.md"))
        except OSError:
            continue
        for file in files:
            try:
                fields, _ = convert.read(file)
            except (OSError, convert.FrontmatterError):
                continue
            if (fields.get("name") or file.parent.name) == name:
                return file
    return None


def muse_skill_off(file: Path, *, root: Path | None = None) -> str:
    """The switch hiding a native Muse skill, when set for this path."""
    config = read_config("muse")
    if not config:
        return ""
    for item_dir, prefix, scope_root in _muse_locations(config, root=root):
        if file.parent.parent != item_dir:
            continue
        values, location = _muse_activation(config, scope_root)
        key = f"{prefix}/{file.parent.name}/SKILL.md"
        if values.get(key) == "off":
            return f"Muse hides this skill through {json.dumps(key)} in {location}."
    return ""


def _grok_agent_enabled(name: str, config: Mapping) -> bool:
    subagents = _table(config, "subagents")
    word = os.environ.get(_GROK_SUBAGENTS_ENV, "").strip().lower()
    if word in _OFF or (word not in _ON and subagents.get("enabled") is False):
        return False
    return _table(subagents, "toggle").get(name) is not False


def _grok_file_reasons(kind: str, name: str, config: Mapping, fields_by_file: dict[Path, dict], *,
                       root: Path | None) -> list[str]:
    if kind == "agent" and not _grok_agent_enabled(name, config):
        return []
    copy = _find_grok_copy(kind, name, config, fields_by_file, root=root)
    if copy is None:
        return []
    also = ""
    if root is not None and (copy.root is None or
                             _find_grok_copy(kind, name, config, fields_by_file, root=None)):
        also = f" That also hides your own {kind} of this name in every project."
    if kind == "skill":
        when = " in a trusted project" if copy.root is not None else ""
        return [f"Grok still reads a skill of this name at {copy.file}{when}. To hide this skill, "
                f"add {json.dumps(name)} to disabled under [skills] in Grok's config.toml.{also}"]
    advice = (f"To hide this agent, set {json.dumps(name)} = false under [subagents.toggle] "
              f"in Grok's config.toml.{also}")
    if copy.is_raw_agent:
        return [f"Grok still reads the raw Claude agent at {copy.file}."
                f"{_grok_agent_warning(copy.fields)} "
                f"Grok has no switch for all Claude agent files. {advice}"]
    return [f"Grok still reads an agent of this name at {copy.file}. {advice}"]


def grok_project_reason(kind: str, name: str, config: Mapping, *, project: str, root: Path,
                        own: Path | None = None,
                        fields_by_file: dict[Path, dict] | None = None) -> str:
    """What the user's skill or agent row for Grok says of the project at `root`, or no text.

    Grok takes a project's file before the user's. The sentence names `project` and the
    file in a folder Grok borrows there that takes the name first, unless that file is
    the user's placement `own` itself, reached through a link. `config` is Grok's, as
    `read_config` gives it.
    """
    if kind not in ("agent", "skill") or (kind == "agent"
                                          and not _grok_agent_enabled(name, config)):
        return ""
    fields_by_file = {} if fields_by_file is None else fields_by_file
    copy = _find_grok_copy(kind, name, config, fields_by_file, root=root, project_only=True)
    if copy is None or not copy.is_borrowed:
        return ""
    if own is not None:
        own_file = own / copy.file.name if kind == "skill" else own
        if os.path.realpath(own_file) == os.path.realpath(copy.file):
            return ""
    if kind == "skill":
        return (f"In project {project}, Grok reads the skill of this name at {copy.file} "
                "instead of this one when the project is trusted.")
    return (f"In project {project}, Grok runs the raw Claude agent at {copy.file} instead of "
            f"this one.{_grok_agent_warning(copy.fields)}")


@dataclass(frozen=True)
class _GrokCopy:
    file: Path
    fields: dict
    root: Path | None
    #: The file stands in a folder Grok borrows, not in one of Grok's own.
    is_borrowed: bool
    is_raw_agent: bool


def _grok_locations(kind: str, config: Mapping, *, root: Path | None,
                    project_only: bool = False) -> Iterator[tuple[Path, Path | None, bool]]:
    """Each directory in discovery order, with its project root and whether Grok borrows
    it. With `project_only`, the directories of the project at `root` alone."""
    home = paths.home()
    subdir = takes.ROWS["grok"].place_dirs[kind]
    scope_roots = (None,) if root is None else (root,) if project_only else (root, None)
    for scope_root in scope_roots:
        own = [scope_root / ".grok" if scope_root is not None else hz.home("grok")]
        if scope_root is None and kind == "agent":
            # Grok also reads its default agent directory if GROK_HOME is elsewhere.
            own.append(home / ".grok")
        for base in dict.fromkeys(own):
            yield base / subdir, scope_root, False
        # The live runs did not establish Cursor's place. Keep it after the tested
        # directories in each scope, in the order of the table.
        for rule in _sources("grok", kind, project=scope_root is not None,
                             env=os.environ, config=config):
            yield (scope_root or home) / rule.path.removeprefix("~/"), scope_root, True


def _find_grok_copy(kind: str, name: str, config: Mapping, fields_by_file: dict[Path, dict], *,
                    root: Path | None, project_only: bool = False) -> _GrokCopy | None:
    pattern = "*/SKILL.md" if kind == "skill" else f"*{convert.SOURCE_SUFFIX}"
    for item_dir, scope_root, is_borrowed in _grok_locations(kind, config, root=root,
                                                             project_only=project_only):
        for file in sorted(item_dir.glob(pattern)):
            fields = _frontmatter(file, fields_by_file)
            default_name = file.parent.name if kind == "skill" else None
            if fields.get("name", default_name) != name or not fields.get("description"):
                continue
            if kind == "skill" and not _skill_enabled("grok", config, name, file, root=scope_root):
                continue
            return _GrokCopy(file, fields, scope_root, is_borrowed=is_borrowed,
                             is_raw_agent=is_borrowed and kind == "agent")
    return None


def _grok_agent_warning(fields: Mapping) -> str:
    every_tool = (" Grok can give this agent every tool because the raw file's tool limits "
                  "do not carry over.")
    try:
        raw = limits.read(fields)
    except TypeError:
        return every_tool
    if raw.allowed == ():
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


__all__ = ["enabled", "file_reasons", "grok_project_reason", "is_imported", "read_by",
           "read_config", "source_file", "sources", "switch"]
