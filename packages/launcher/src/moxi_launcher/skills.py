"""The skills a launch keeps: what a session would see, and the switches that turn off
the rest.

A launch's `skills` row names the skills its session keeps. Every other skill the
harness would list is switched off for that launch only; nothing the harness keeps on
disk is changed. A skill installed later is off unless a role keeps it. `installed`
lists what a session of the harness would see from its folder, read at launch:

- Claude Code: the account's skills folder (`<claude home>/skills`), the `.claude/skills`
  folder of the launch's folder and of each folder above it, the `.claude/skills` folder
  of each folder the launch adds (`added_dirs`: its `add_dir` row and a passed-on
  `--add-dir`), and the skills of the
  plugins it has installed (`<claude home>/plugins/installed_plugins.json`) or synced
  from claude.ai (`<claude home>/plugins/synced`). A skill is named by its folder, a
  plugin's as `<plugin>:<folder>`. Its bundled skills go all or none: they are off
  (`CLAUDE_CODE_DISABLE_BUNDLED_SKILLS=1`, and `disableBundledSkills` in the settings
  file) unless the row keeps `bundled`.
- Codex: `<codex home>/skills` with its `.system` folder, `~/.agents/skills`, and the
  `.agents/skills` and `.codex/skills` folders of the launch's folder and of each folder
  above it, up to its Git repository's top folder when it is in one. A skill is named by
  its `SKILL.md`'s `name`, else by its folder; a row keeps
  it by either.
- OpenCode: the row's names go straight to `permission.skill`, with every other name
  denied. The launcher does not need to list OpenCode's skill folders first.

Claude Code switches a skill off by its name under `skillOverrides` in a settings file
(`claude_settings`), and takes no such switch for a plugin's skill: those stay listed,
and the launch says so in one warning line (`plugin_left`). Codex switches a skill off by
its `SKILL.md`'s path in a `skills.config` override (`codex_config`).

**One role, one file.** Claude's settings file is written with its keys sorted and is
named by the SHA-256 of its bytes under the launcher's state folder (`settings_file`),
so every session of a role with the same installed skills passes the same bytes. The
digest is recorded with the launch and shown by its preview; for Codex it is the digest
of the override's text. OpenCode uses the digest of its whole sorted config object and
gives turns' host the matching hash-named file. A changed skill set changes the digest.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from moxi import harnesses as harness_table
from moxi import paths, place

from . import catalog

#: The harnesses whose launches carry a `skills` row.
HARNESSES = ("claude", "codex", "opencode")
#: The row's name, and the name a launch records the digest under.
ROW = "skills"
DIGEST = "skills_hash"
#: The kept name that keeps Claude Code's bundled skills.
BUNDLED = "bundled"
#: Claude Code's switches for its bundled skills: the environment's, and the settings
#: key, which puts the choice in the file's bytes and so in its digest.
BUNDLED_ENV = "CLAUDE_CODE_DISABLE_BUNDLED_SKILLS"
BUNDLED_KEY = "disableBundledSkills"
#: Claude Code's settings key for a per-skill switch, and the value that turns one off.
OVERRIDES = "skillOverrides"
OFF = "off"
#: A skill's own file.
SKILL_FILE = "SKILL.md"
WRITING_ROW = "writing_skill"
WRITING_SKILL_ENV = "MOXI_LAUNCHER_WRITING_SKILL"
WRITING_GIVEN = "writing_main_given"
WRITING_MAIN_CHARS = 6_000
#: The folder, in the launcher's state, that holds the hash-named settings files.
SETTINGS_DIR = "skills"
#: Claude's row and flag for another folder a session reaches, whose skills it lists.
ADD_DIR = "add_dir"
ADD_DIR_FLAG = "--add-dir"

#: Where each kind of skill comes from.
ACCOUNT = "account"
PROJECT = "project"
PLUGIN = "plugin"


@dataclass(frozen=True, order=True)
class Skill:
    """One skill a session would see: its `name` as its harness lists it, the path of its
    `SKILL.md`, where it comes from (`ACCOUNT`, `PROJECT` or `PLUGIN`), and its `alias`,
    the other name a row may keep it by (a Codex skill's folder), "" when it has none."""

    name: str
    path: str
    source: str
    alias: str = ""

    def kept(self, keep: Iterable[str]) -> bool:
        """Whether a row keeping `keep` keeps this skill."""
        names = set(keep)
        return self.name in names or bool(self.alias) and self.alias in names


def kept_names(values: Mapping[str, object]) -> tuple[str, ...]:
    """The names a launch's `skills` row keeps, sorted; empty when the row is unset."""
    raw = values.get(ROW) or ()
    if isinstance(raw, str):
        raw = (raw,)
    return tuple(sorted({str(name) for name in raw if str(name)}))


def added_dirs(values: Mapping[str, object]) -> tuple[str, ...]:
    """The folders a Claude launch's `values` add to its session: the `add_dir` row's,
    then each a passed-on `--add-dir` names, as written or attached with `=`, the flag
    taking every word after it up to the next flag."""
    raw = values.get(ADD_DIR) or ()
    found = [str(raw)] if isinstance(raw, str) else [str(item) for item in raw]
    taking = False
    for word in (str(token) for token in values.get(catalog.EXTRA) or ()):
        flag, eq, attached = word.partition("=")
        if word == ADD_DIR_FLAG:
            taking = True
        elif eq and flag == ADD_DIR_FLAG:
            found.append(attached)
            taking = False
        elif taking and not word.startswith("-"):
            found.append(word)
        else:
            taking = False
    return tuple(added_dir for added_dir in found if added_dir)


def installed(harness: str, cwd: str, env: Mapping[str, str],
              added: Sequence[str] = ()) -> tuple[Skill, ...]:
    """Every skill a `harness` session started in `cwd` would list, with its homes read
    from `env`, sorted; for Claude, with the folders `added` to the session
    (`added_dirs`), a relative one read against `cwd`. Empty for a harness that takes no
    `skills` row."""
    if harness == "claude":
        found = _claude(cwd, env, added)
    elif harness == "codex":
        found = _codex(cwd, env)
    else:
        return ()
    return tuple(sorted(set(found)))


def _own_dir(harness: str, env: Mapping[str, str]) -> Path | None:
    """`harness`'s own folder in `env`, or None when nothing places it."""
    try:
        return harness_table.own_dir(harness, env)
    except LookupError:
        return None


def _claude(cwd: str, env: Mapping[str, str], added: Sequence[str]) -> list[Skill]:
    home = _own_dir("claude", env)
    found: list[Skill] = []
    if home is not None:
        found += _skills_in(home / "skills", ACCOUNT, named_in_file=False)
    for above in _upward(cwd):
        found += _skills_in(above / ".claude" / "skills", PROJECT, named_in_file=False)
    for added_dir in added:
        path = Path(added_dir).expanduser()
        if not path.is_absolute():
            path = Path(os.path.abspath(Path(cwd or ".").expanduser() / path))
        found += _skills_in(path / ".claude" / "skills", PROJECT, named_in_file=False)
    if home is not None:
        for root in _plugin_roots(home / "plugins"):
            plugin = _plugin_name(root)
            found += [Skill(f"{plugin}:{skill.name}", skill.path, PLUGIN)
                      for skill in _skills_in(root / "skills", PLUGIN, named_in_file=False)]
    return found


def _codex(cwd: str, env: Mapping[str, str]) -> list[Skill]:
    found: list[Skill] = []
    home = _own_dir("codex", env)
    if home is not None:
        found += _skills_in(home / "skills", ACCOUNT, named_in_file=True)
        found += _skills_in(home / "skills" / ".system", ACCOUNT, named_in_file=True)
    try:
        user = paths.home(env)
    except LookupError:
        user = None
    if user is not None:
        found += _skills_in(user / ".agents" / "skills", ACCOUNT, named_in_file=True)
    for above in _upward(cwd, repo=True):
        for sub in (".agents", ".codex"):
            found += _skills_in(above / sub / "skills", PROJECT, named_in_file=True)
    return found


def _upward(cwd: str, *, repo: bool = False) -> list[Path]:
    """`cwd` and every folder above it; none when the launch names no folder. With
    `repo`, only up to the Git repository's top folder, when `cwd` is in one."""
    if not cwd:
        return []
    start = Path(cwd).expanduser()
    if not start.is_absolute():
        start = Path(os.path.abspath(start))
    chain = [start, *start.parents]
    if repo:
        for i, above_dir in enumerate(chain):
            if (above_dir / ".git").exists():
                return chain[:i + 1]
    return chain


def _skills_in(root: Path, source: str, *, named_in_file: bool) -> list[Skill]:
    """The skills in `root`: each folder in it, a link to one included, that holds a
    `SKILL.md`. A Codex skill (`named_in_file`) is named by its file's `name`."""
    try:
        entries = sorted(root.iterdir())
    except OSError:
        return []
    found = []
    for entry in entries:
        file = entry / SKILL_FILE
        if entry.name.startswith(".") or not file.is_file():
            continue
        if named_in_file:
            name = front_matter_value(file, "name") or entry.name
            found.append(Skill(name, str(file), source,
                               entry.name if name != entry.name else ""))
        else:
            found.append(Skill(entry.name, str(file), source))
    return found


def front_matter_value(file: Path, key: str) -> str | None:
    """A one-line front-matter value, or None when the file or key can't be read."""
    try:
        with file.open(encoding="utf-8") as fh:
            if fh.readline().strip() != "---":
                return None
            for line in fh:
                if line.strip() == "---":
                    return None
                head, sep, value = line.partition(":")
                if sep and head.strip() == key:
                    return value.strip().strip("\"'")
    except (OSError, UnicodeDecodeError):
        return None
    return None


def writing_main(name: str, harness: str, cwd: str, env: Mapping[str, str],
                 added: Sequence[str] = ()) -> Path | None:
    """Find the main page by folder path, then by the tool's skill list and account folders."""
    path = Path(name)
    if path.anchor or name.startswith((".", "~")) or os.sep in name \
            or (os.altsep and os.altsep in name):
        if name == "~" or name.startswith(("~/", "~" + os.sep)):
            path = paths.home(env) / name[2:]
        file = Path(os.path.abspath(Path(cwd or ".") / path.expanduser() / SKILL_FILE))
        return file if file.exists() else None
    for skill in installed(harness, cwd, env, added):
        if skill.kept((name,)):
            return Path(skill.path)
    harnesses, _ = place.harnesses(env=env)
    for tool in sorted(harnesses, key=lambda tool: (tool != harness, tool)):
        row = harnesses[tool]
        for skill_dir in (row.skills, *row.more_skills):
            if skill_dir is None:
                continue
            for skill in _skills_in(skill_dir, ACCOUNT, named_in_file=True):
                if skill.kept((name,)):
                    return Path(skill.path)
    return None


@dataclass(frozen=True)
class WritingPage:
    name: str
    path: Path
    places: tuple[str, ...]


def _writing_place(value: str) -> bool:
    if value in ("drafts", "code commit", "code pull-request", "code comment", "code release"):
        return True
    kind, _, name = value.partition(" ")
    if kind == "site":
        return name == "*" or bool(re.fullmatch(r"[\w-]+(?:\.[\w-]+)*", name))
    if kind == "app":
        return bool(name.strip())
    return kind == "tool" and bool(name) and not any(char.isspace() for char in name)


def writing_pages(skill_dir: Path) -> tuple[tuple[WritingPage, ...], tuple[Path, ...]]:
    """Pages in the skill folder and one level below it, plus files with invalid places."""
    pages = []
    invalid = []
    for file in sorted({*skill_dir.glob("*.md"), *skill_dir.glob("*/*.md")}):
        if file.name == SKILL_FILE or not file.is_file():
            continue
        value = front_matter_value(file, "place")
        if value is None:
            continue
        places = tuple(item.strip() for item in value.split(","))
        if all(_writing_place(item) for item in places):
            pages.append(WritingPage(file.stem, file, places))
        else:
            invalid.append(file)
    return tuple(pages), tuple(invalid)


def uncovered_drafts(drafts_dir: Path | None, pages: Sequence[WritingPage]) -> tuple[str, ...]:
    """Existing drafts subfolders without a page, shown relative to the notes folder."""
    if drafts_dir is None:
        return ()
    covered = {drafts_dir / page.name for page in pages}
    try:
        return tuple(sorted(path.relative_to(drafts_dir.parent).as_posix()
                            for path in drafts_dir.iterdir()
                            if path not in covered and path.is_dir()))
    except OSError:
        return ()


def writing_start(main: Path, text: str | None, pages: Sequence[WritingPage],
                  drafts_dir: Path | None) -> str:
    """The main writing rules (or their path) and the facts that go with them."""
    if text:
        lines = [text, "", "You may write in the person's name. Their main rules are above."]
    else:
        lines = [f"You may write in the person's name. Read their main rules in {main} "
                 "before you write."]
    if pages and drafts_dir is not None:
        names = ", ".join(sorted({page.name for page in pages}))
        lines.append(f"Save drafts in {drafts_dir / '<page>'}{os.sep}. The pages: {names}.")
    place_line = "Each place has a page. Read it before you write there. " if pages else ""
    lines.append(place_line + "On a website nothing stops you, so see to that yourself. "
                 "Write these texts yourself. Helpers only look things up.")
    return "\n".join(lines)


def _plugin_roots(plugins: Path) -> list[Path]:
    """The folders of the plugins Claude Code has installed or synced: each install path
    `installed_plugins.json` names, and each plugin folder under `synced`."""
    roots: list[Path] = []
    try:
        listed = json.loads((plugins / "installed_plugins.json").read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        listed = {}
    entries = listed.get("plugins") if isinstance(listed, dict) else None
    for installs in (entries or {}).values() if isinstance(entries, dict) else ():
        for install in installs if isinstance(installs, list) else ():
            path = install.get("installPath") if isinstance(install, dict) else None
            if isinstance(path, str) and path:
                roots.append(Path(path))
    try:
        buckets = sorted((plugins / "synced").iterdir())
    except OSError:
        buckets = []
    for bucket in buckets:
        if bucket.name.startswith(".") or not bucket.is_dir():
            continue
        roots += [plugin for plugin in sorted(bucket.iterdir())
                  if plugin.is_dir() and not plugin.name.startswith(".")]
    return roots


def _plugin_name(root: Path) -> str:
    """A plugin's name: its `.claude-plugin/plugin.json`'s `name`, else its folder's."""
    try:
        meta = json.loads((root / ".claude-plugin" / "plugin.json").read_text(
            encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        meta = None
    name = meta.get("name") if isinstance(meta, dict) else None
    return name if isinstance(name, str) and name else root.name


def left_out(listing: Sequence[Skill], keep: Iterable[str]) -> list[Skill]:
    """The skills of `listing` a row keeping `keep` does not keep."""
    keep = tuple(keep)
    return [skill for skill in listing if not skill.kept(keep)]


def claude_overrides(listing: Sequence[Skill], keep: Iterable[str]) -> dict[str, str]:
    """Claude Code's `skillOverrides` for a row keeping `keep`: every skill left out
    switched off by name, but a plugin's, which Claude Code does not switch by name."""
    return {skill.name: OFF for skill in left_out(listing, keep) if skill.source != PLUGIN}


def plugin_left(listing: Sequence[Skill], keep: Iterable[str]) -> str | None:
    """The warning for the plugin skills a row leaves out, which stay listed, or None."""
    names = sorted({skill.name for skill in left_out(listing, keep)
                    if skill.source == PLUGIN})
    if not names:
        return None
    return (f"{len(names)} plugin skill{'s' if len(names) != 1 else ''} not kept stay "
            f"listed, since Claude Code switches no plugin skill off by name: "
            + ", ".join(names))


def claude_settings(user: Mapping[str, object] | None, managed: Mapping[str, object],
                    listing: Sequence[Skill], keep: Iterable[str]) -> dict[str, object]:
    """The settings a Claude launch keeping `keep` passes: the user's own, the
    launcher's per-run keys laid over them, `claude_overrides` merged into the user's own
    `skillOverrides`, the launcher's winning, and the bundled skills switched off unless
    `keep` holds `BUNDLED`."""
    keep = tuple(keep)
    merged = {**dict(user or {}), **dict(managed)}
    own = merged.get(OVERRIDES)
    merged[OVERRIDES] = {**(dict(own) if isinstance(own, Mapping) else {}),
                         **claude_overrides(listing, keep)}
    if BUNDLED not in keep:
        merged[BUNDLED_KEY] = True
    return merged


def text_of(settings: Mapping[str, object]) -> str:
    """A settings file's text, the same for the same settings: keys sorted."""
    return json.dumps(settings, indent=2, sort_keys=True) + "\n"


def digest(text: str) -> str:
    """The SHA-256 of `text`'s UTF-8 bytes, in hex."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def settings_path(settings_dir: str | os.PathLike, text: str) -> str:
    """Where the settings file holding `text` goes: `<settings_dir>/<sha-256>.json`."""
    return str(Path(settings_dir) / f"{digest(text)}.json")


def codex_config(listing: Sequence[Skill], keep: Iterable[str]) -> str | None:
    """The `skills.config` override that switches off every skill of `listing` a row
    keeping `keep` leaves out, by its file's path; None when it leaves none out."""
    gone = sorted({skill.path for skill in left_out(listing, keep)})
    if not gone:
        return None
    entries = ", ".join(f"{{path = {catalog.toml_literal(path)}, enabled = false}}"
                        for path in gone)
    return f"skills.config=[{entries}]"


__all__ = [
    "ACCOUNT",
    "ADD_DIR",
    "ADD_DIR_FLAG",
    "BUNDLED",
    "BUNDLED_ENV",
    "BUNDLED_KEY",
    "DIGEST",
    "HARNESSES",
    "OFF",
    "OVERRIDES",
    "PLUGIN",
    "PROJECT",
    "ROW",
    "SETTINGS_DIR",
    "SKILL_FILE",
    "WRITING_GIVEN",
    "WRITING_MAIN_CHARS",
    "WRITING_ROW",
    "WRITING_SKILL_ENV",
    "Skill",
    "WritingPage",
    "added_dirs",
    "claude_overrides",
    "claude_settings",
    "codex_config",
    "digest",
    "front_matter_value",
    "installed",
    "kept_names",
    "left_out",
    "plugin_left",
    "settings_path",
    "text_of",
    "writing_main",
    "writing_pages",
    "writing_start",
]
