"""What a harness has saved about asking: `saved_asking(harness, cwd, env)`.

A harness keeps settings of its own that decide whether it asks a person before a shell
command or a file write, and whether its sandbox lets a command reach out. This reads
them for Claude Code, Codex, Grok, Muse and OpenCode, from the files `env` places (the
environment the harness would get) and, with a `cwd` (the folder the agent would work
in), from that project's files too; with `cwd` None only the person's own and the
administrator's files. It says what the files hold and judges nothing: whether a value is
good, risky or enough for a purpose is the caller's to say. A value of a type the harness
wouldn't take is given as it stands in the file.

The answer is a `SavedReading`: `values`, each a `SavedValue` (its `kind`: `mode`,
`sandbox`, `network`, `approval`, `reviewer` or `agent`; its file, `source` and dotted
`key`; the value), the one the harness gives the most weight first; `rules`, each a
`SavedRule` (its `action`, `ask`, `deny` or `allow`; the `tool` in the harness's own
word and its `pattern`, None for the whole tool; its file, source and key; the `agent`
profile it belongs to, None for none); `unread`, each a `SavedUnread`, for a file that
is there and couldn't be read, or was read in part; and `files`, each a `SavedFile`,
every file looked for in the order looked for, with whether it is there and whether only
rules are read from it (`rules_only`; a folder's rule files are listed where they are
found). A source is `managed` (the administrator's), `local`, `project`, `user` or
`named` (the file a variable names). A harness this doesn't know, and Muse on macOS,
where its file's place isn't confirmed, read `known` false with nothing else.

What it reads, the weightiest first:

* **Claude Code:** the managed sources `compose.claude_sandbox.managed_paths` names for
  the system (on macOS the managed preferences for the account `USER` names, then the
  device's, before the files), the drop-ins of `managed-settings.d` in reverse name order
  (a later one merges over an earlier one) and `managed-settings.json`. On Windows the
  policy in the registry comes before those files for the machine (`HKLM`) and after them
  for the account (`HKCU`): the JSON in the value `Settings` of
  `SOFTWARE\\Policies\\ClaudeCode`, whose `file` is its place in the registry. Unless told to
  merge them, Claude Code uses only the first of the preferences or the machine's policy,
  the files, and the account's policy that sets anything; this gives them all. Then the
  project's `.claude/settings.local.json` (`local`) and `.claude/settings.json` in
  `cwd`; then `settings.json` in `CLAUDE_CONFIG_DIR`, else `~/.claude`.
  `permissions.defaultMode` is a `mode` value and `sandbox.enabled` a `sandbox` value.
  `permissions.ask`, `deny` and `allow` are rules from every source, since they add up:
  `Tool` or `Tool(pattern)`, and a rule of another shape whole as its tool with no
  pattern. The server-managed settings' cached copy is not read.
* **Codex:** the project's `.codex/config.toml` in `cwd` and each folder above it up to
  the repository's top (the nearest folder holding `.git`), the nearest first, only
  where the person's config trusts the project (`codex_trust.level_of`); an untrusted
  project's files are neither read nor listed. Then the person's `config.toml` in
  `CODEX_HOME`, else `~/.codex`. `default_permissions` and `sandbox_mode` are `sandbox`
  values, `sandbox_workspace_write.network_access` a `network` value, `approval_policy`
  an `approval` value and `approvals_reviewer` a `reviewer` value. The weightiest file's
  `profile` selects a profile: its values under `profiles.<name>` come first, then the
  files' own, each in that order of keys, and the nearest file first.
  Its command rules add up, and the strictest that matches a command holds: the
  `[rules]` table's `prefix_rules` in the administrator's `requirements.toml`
  (`/etc/codex`, on Windows `OpenAI\\Codex` in `ProgramData`), then the `*.rules` files
  in the `rules` folder beside each config file above and in the administrator's folder.
  Each is a rule for the tool `shell`: `forbidden` is `deny`, `prompt` and `prompt-user`
  are `ask`, and `allow`, or no decision, is `allow`. Its `pattern` is a JSON list, the
  words a command starts with, a list of words standing for any one of them. A rule file
  is a small program: this reads the `prefix_rule` calls that stand in it with plain
  values, passes over `network_rule` and `host_executable`, and says in `unread` which
  lines hold anything else. The administrator's `config.toml`, and what an organization
  sends to Codex or to the device, are not read.
* **Grok:** `config.toml` in `GROK_HOME`, else `~/.grok`: under `ui`, `permission_mode`,
  then `yolo`, then `approval_mode`, each a `mode` value; then Claude Code's
  `settings.json` (its `SavedFile` names `claude`), whose `permissions.defaultMode` Grok
  reads too. No project files.
* **Muse:** `muse/settings.json` in `XDG_CONFIG_HOME`, else `~/.config`:
  `permissions.default_profile`, a `mode` value. No project files.
* **OpenCode:** `opencode.json` and `opencode.jsonc` (comments and trailing commas
  allowed) in the administrator's folder (`/etc/opencode`, on macOS
  `/Library/Application Support/opencode`, on Windows `opencode` in `ProgramData`); in
  `OPENCODE_CONFIG_DIR` where it is set; in `~/.opencode`; in the project's `.opencode`
  folders in `cwd` and each folder above it up to the repository's top, the farthest
  first; in those folders themselves, the nearest first; the file `OPENCODE_CONFIG`
  names; and `opencode.jsonc`, `opencode.json` and `config.json` in `opencode` under
  `XDG_CONFIG_HOME`, else `~/.config`. In a folder, `opencode.jsonc` comes before
  `opencode.json`. That is the order in which OpenCode 1.19.5 merges them, the last one
  merged first. `default_agent`, the agent of a session that names none, is an `agent`
  value. `permission` is a rule list: a word is one rule for the tool
  `*`; in a table each key is a tool, its value a word or a table of patterns to words.
  So is `agent.<name>.permission`, with the agent's name (in the older form
  `mode.<name>.permission`), and in the older `tools`
  tables (the file's and an agent's) a tool set to false is a `deny` rule. The table or
  word `permission` is a `mode` value too, whole. An agent described in a Markdown file
  isn't read. `files` lists the person's and the administrator's files in the order
  `moxi doctor` names them (the `XDG_CONFIG_HOME` folder's three, the named file,
  `~/.opencode`, `OPENCODE_CONFIG_DIR`, the administrator's), then the project's in the
  order of weight; `values` and `rules` are in the order of weight.

A file listed twice (a variable naming another's file) is read once, at its first place.
A file that isn't there is no problem. One that is there and can't be read or parsed, or
holds something other than a table (for a rule list, a list; for an action, `ask`,
`deny` or `allow`) where one belongs, is in `unread` with its reason, and every other file
and key is still read. A file whose place nothing gives (no home folder in `env`) is
passed over. Text files are read as UTF-8 with or without a byte order mark.

A launch's own flags and inline settings are not part of the reading: a caller holds them
against it. It never raises for anything on disk or in `env`, starts nothing, writes
nothing and uses no network.
"""

from __future__ import annotations

import ast
import json
import os
import re
import sys
import tomllib
import warnings
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from moxi import harnesses as harness_table
from moxi import paths

# keep-sorted start
from . import codex_trust
from .compose import claude_sandbox
# keep-sorted end

#: The harnesses whose saved settings this reads.
HARNESSES = ("claude", "codex", "grok", "muse", "opencode")
#: The kinds of value, the sources of a file, and the actions of a rule.
KINDS = ("agent", "approval", "mode", "network", "reviewer", "sandbox")
SOURCES = ("local", "managed", "named", "project", "user")
ACTIONS = ("allow", "ask", "deny")
#: How an `unread` reason starts for a file that couldn't be read, and for one that
#: doesn't parse.
UNREADABLE = "could not be read"
UNPARSED = "does not parse"
#: The systems on which a harness's files are not looked for, since their place there
#: isn't confirmed.
UNCONFIRMED: Mapping[str, tuple[str, ...]] = {"muse": ("darwin",)}

#: The Codex keys read, each with its kind, in their order of weight.
CODEX_KEYS = ((("default_permissions",), "sandbox"), (("sandbox_mode",), "sandbox"),
              (("sandbox_workspace_write", "network_access"), "network"),
              (("approval_policy",), "approval"), (("approvals_reviewer",), "reviewer"))
#: The folder of Codex's rule files beside a config file, and their ending.
CODEX_RULES = "rules"
#: The administrator's file that holds Codex's rules under `CODEX_REQUIRED`.
CODEX_REQUIREMENTS = "requirements.toml"
CODEX_REQUIRED = ("rules", "prefix_rules")
#: Codex's decisions on a command, each with the action it is; the tool they are about.
CODEX_DECISIONS: Mapping[str, str] = {
    "allow": "allow", "forbidden": "deny", "prompt": "ask", "prompt-user": "ask"}
CODEX_TOOL = "shell"
#: Grok's keys, in their order of weight.
GROK_KEYS = (("ui", "permission_mode"), ("ui", "yolo"), ("ui", "approval_mode"))
#: The key Claude Code keeps its permission mode under, which Grok reads too.
CLAUDE_MODE = ("permissions", "defaultMode")
#: Claude Code's policy values in Windows' registry, the machine's and the account's.
CLAUDE_MACHINE_POLICY = "HKLM\\SOFTWARE\\Policies\\ClaudeCode\\Settings"
CLAUDE_ACCOUNT_POLICY = "HKCU\\SOFTWARE\\Policies\\ClaudeCode\\Settings"
#: OpenCode's two settings files in a folder, the later the weightier.
OPENCODE_FILES = ("opencode.json", "opencode.jsonc")


@dataclass(frozen=True)
class SavedValue:
    """One saved value: its `kind`, the `file` and its `source`, the dotted `key`, and
    the `value` as the file holds it."""

    kind: str
    file: str
    source: str
    key: str
    value: Any


@dataclass(frozen=True)
class SavedRule:
    """One saved permission rule: its `action`, the `tool` in the harness's own word, the
    `pattern` (None for the whole tool), the `file`, its `source`, the dotted `key` that
    holds it, and the `agent` profile it belongs to (None for none)."""

    action: str
    tool: str
    pattern: str | None
    file: str
    source: str
    key: str
    agent: str | None = None


@dataclass(frozen=True)
class SavedUnread:
    """A file that is there and couldn't be read, or was read in part: the `file`, the
    `reason` in a few words, and the dotted `key` where the part not read stands (`""` for
    the file's top level), None when the whole file couldn't be read or parsed."""

    file: str
    reason: str
    key: str | None = None


@dataclass(frozen=True)
class SavedFile:
    """One file looked for: the `file`, its `source`, whether it `is_there`, the
    `harness` whose file it is (another harness's for a file this one reads too), and
    whether only rules are read from it, never a value (`rules_only`)."""

    file: str
    source: str
    is_there: bool
    harness: str
    rules_only: bool = False


@dataclass(frozen=True)
class SavedReading:
    """What `saved_asking` read for `harness`; see the module's text."""

    harness: str
    known: bool
    values: tuple[SavedValue, ...] = ()
    rules: tuple[SavedRule, ...] = ()
    unread: tuple[SavedUnread, ...] = ()
    files: tuple[SavedFile, ...] = ()


@dataclass(frozen=True)
class _Place:
    """A file to look for: its `path`, `source` and `harness`, and how its text
    `load`s; with `load` `registry` the `path` is a value in Windows' registry."""

    path: Path
    source: str
    harness: str
    load: str
    #: Why a folder standing for its files couldn't be listed.
    unlisted: SavedUnread | None = None
    rules_only: bool = False


#: Nothing found at a key, or no file there; a file not read yet.
_MISSING = object()
_UNREAD = object()


@dataclass
class _Reader:
    """What one reading gathers, each value and rule with its order of weight."""

    harness: str
    files: list[SavedFile] = field(default_factory=list)
    unread: list[SavedUnread] = field(default_factory=list)
    values: list[tuple[tuple, SavedValue]] = field(default_factory=list)
    rules: list[tuple[tuple, SavedRule]] = field(default_factory=list)
    seen: set[str] = field(default_factory=set)

    def open(self, place: _Place, content: object = _UNREAD) -> Mapping[str, Any] | None:
        """The table `place` holds (`content`, when `_read` gave it already), else None
        (not there, read once already, or not read), each said in `files` and
        `unread`."""
        file = str(place.path)
        if file in self.seen:
            return None
        self.seen.add(file)
        if content is _UNREAD:
            content = _read(place)
        self.files.append(SavedFile(file, place.source, content is not _MISSING,
                                    place.harness, place.rules_only))
        if content is _MISSING:
            return None
        if isinstance(content, SavedUnread):
            self.unread.append(content)
            return None
        if not isinstance(content, Mapping):
            self._shape(file, "", content, "a table")
            return None
        return content

    def get(self, content: Mapping[str, Any], file: str, key: tuple[str, ...]) -> Any:
        """The value at `key` in `content`, else `_MISSING`; a part of the way that isn't
        a table is said in `unread`."""
        value: Any = content
        for depth, part in enumerate(key):
            if not isinstance(value, Mapping):
                self._shape(file, ".".join(key[:depth]), value, "a table")
                return _MISSING
            if part not in value:
                return _MISSING
            value = value[part]
        return value

    def value(self, place: _Place, content: Mapping[str, Any], key: tuple[str, ...],
              kind: str, order: tuple) -> None:
        found = self.get(content, str(place.path), key)
        if found is not _MISSING:
            self.values.append((order, SavedValue(kind, str(place.path), place.source,
                                                  ".".join(key), found)))

    def rule(self, place: _Place, order: tuple, action: str, tool: str,
             pattern: str | None, key: str, agent: str | None = None) -> None:
        self.rules.append((order, SavedRule(action, tool, pattern, str(place.path),
                                            place.source, key, agent)))

    def _shape(self, file: str, key: str, value: Any, belongs: str) -> None:
        entry = SavedUnread(file, f"holds {_what(value)} where {belongs} belongs", key)
        if entry not in self.unread:
            self.unread.append(entry)

    def said(self, place: _Place, key: str, value: Any, belongs: str) -> None:
        """Say in `unread` that the dotted `key` holds `value` where `belongs`
        belongs."""
        self._shape(str(place.path), key, value, belongs)

    def reading(self) -> SavedReading:
        return SavedReading(
            self.harness, known=True,
            values=tuple(item for _, item in sorted(self.values, key=lambda pair: pair[0])),
            rules=tuple(item for _, item in sorted(self.rules, key=lambda pair: pair[0])),
            unread=tuple(self.unread), files=tuple(self.files))


def saved_asking(harness: str, cwd: str | os.PathLike[str] | None,
                 env: Mapping[str, str]) -> SavedReading:
    """What `harness`'s saved settings hold about asking, for an agent working in `cwd`
    (None: the person's own and the administrator's files alone) with the environment
    `env`; see the module's text. The launch's own flags and inline settings are not
    part of it. Never raises for anything on disk or in `env`."""
    read = _READERS.get(harness)
    if read is None or sys.platform in UNCONFIRMED.get(harness, ()):
        return SavedReading(harness, known=False)
    reader = _Reader(harness)
    project = None if cwd is None else _project_dirs(cwd)
    read(reader, project, env)
    return reader.reading()


# -- each harness ------------------------------------------------------------------------

def _claude(reader: _Reader, project: list[Path] | None, env: Mapping[str, str]) -> None:
    places = _claude_managed(env)
    if project:
        settings_dir = project[0] / claude_sandbox.SETTINGS_DIR
        places += [_Place(settings_dir / "settings.local.json", "local", "claude", "json"),
                   _Place(settings_dir / "settings.json", "project", "claude", "json")]
    if (user := _in_own_dir("claude", "settings.json", env)) is not None:
        places.append(_Place(user, "user", "claude", "json"))
    for weight, place in enumerate(places):
        content = reader.open(place, _UNREAD if place.unlisted is None else place.unlisted)
        if content is None:
            continue
        file = str(place.path)
        reader.value(place, content, CLAUDE_MODE, "mode", (weight, 0))
        reader.value(place, content, ("sandbox", "enabled"), "sandbox", (weight, 1))
        for rank, action in enumerate(("ask", "deny", "allow")):
            key = ("permissions", action)
            found = reader.get(content, file, key)
            if found is _MISSING:
                continue
            if not isinstance(found, list):
                reader.said(place, ".".join(key), found, "a list")
                continue
            for index, rule in enumerate(found):
                if not isinstance(rule, str):
                    reader.said(place, ".".join(key), rule, "a rule's text")
                    continue
                tool, pattern = _claude_rule(rule)
                reader.rule(place, (weight, rank, index), action, tool, pattern,
                            ".".join(key))


def _claude_managed(env: Mapping[str, str]) -> list[_Place]:
    """Claude Code's managed sources on this system, the weightiest first; a
    `managed-settings.d` folder that can't be listed stands in its files' place."""
    user = env.get("USER") or env.get("LOGNAME") or None
    found: list[_Place] = []
    if sys.platform == "win32":
        found.append(_Place(Path(CLAUDE_ACCOUNT_POLICY), "managed", "claude", "registry"))
    for path in claude_sandbox.managed_paths(sys.platform, user=user):
        if path.suffix == ".plist":
            found.append(_Place(path, "managed", "claude", "plist"))
            continue
        files, exc = claude_sandbox.managed_files(path)
        if exc is not None:
            found.append(_Place(path, "managed", "claude", "json",
                                unlisted=SavedUnread(str(path), f"{UNREADABLE} ({exc})")))
        found += [_Place(file, "managed", "claude", "json") for file in files]
    if sys.platform == "win32":
        found.append(_Place(Path(CLAUDE_MACHINE_POLICY), "managed", "claude", "registry"))
    return found[::-1]


def _claude_rule(rule: str) -> tuple[str, str | None]:
    """A Claude Code rule's tool and pattern: `Tool` or `Tool(pattern)`, any other shape
    whole as the tool."""
    shaped = re.fullmatch(r"([^()]+)\((.*)\)", rule, re.DOTALL)
    if shaped is not None:
        return shaped.group(1), shaped.group(2)
    return rule, None


def _codex(reader: _Reader, project: list[Path] | None, env: Mapping[str, str]) -> None:
    user_file = _placed(lambda: codex_trust.config_file(env))
    places: list[_Place] = []
    user_content: object = _MISSING
    if user_file is not None:
        user_content = _read(_Place(user_file, "user", "codex", "toml"))
    trusts = project and _codex_trusts(
        user_content if isinstance(user_content, Mapping) else None, project[0])
    if trusts:
        places += [_Place(project_dir / ".codex" / codex_trust.CONFIG_FILE, "project",
                          "codex", "toml")
                   for project_dir in project or () if
                   project_dir / ".codex" / codex_trust.CONFIG_FILE != user_file]
    weighed = [(place, reader.open(place)) for place in places]
    if user_file is not None:
        place = _Place(user_file, "user", "codex", "toml")
        weighed.append((place, reader.open(place, user_content)))
    profile = None
    for place, content in weighed:
        if content is None or "profile" not in content:
            continue
        if isinstance(content["profile"], str):
            profile = content["profile"]
        else:
            reader.said(place, "profile", content["profile"], "a profile's name")
        break
    layers = ([("profiles", profile)] if profile is not None else []) + [()]
    for layer_rank, layer in enumerate(layers):
        for key_rank, (key, kind) in enumerate(CODEX_KEYS):
            for weight, (place, content) in enumerate(weighed):
                if content is not None:
                    reader.value(place, content, (*layer, *key), kind,
                                 (layer_rank, key_rank, weight))
    _codex_rules(reader, places + (
        [] if user_file is None else [_Place(user_file, "user", "codex", "toml")]), env)


def _codex_rules(reader: _Reader, configs: list[_Place], env: Mapping[str, str]) -> None:
    """Codex's command rules: the administrator's required ones, then the rule files
    beside each of `configs` and in the administrator's folder."""
    managed = _codex_managed(env)
    required = _Place(managed / CODEX_REQUIREMENTS, "managed", "codex", "toml",
                      rules_only=True)
    key = ".".join(CODEX_REQUIRED)
    if (content := reader.open(required)) is not None:
        found = reader.get(content, str(required.path), CODEX_REQUIRED)
        if isinstance(found, list):
            for rule in found:
                if isinstance(rule, Mapping):
                    _codex_rule(reader, required, key,
                                _required_pattern(rule.get("pattern")),
                                rule.get("decision"))
                else:
                    reader.said(required, key, rule, "a table")
        elif found is not _MISSING:
            reader.said(required, key, found, "a list")
    for config_dir, source in (*((place.path.parent, place.source) for place in configs),
                               (managed, "managed")):
        for place in _codex_rule_files(config_dir / CODEX_RULES, source):
            content = reader.open(place, _UNREAD if place.unlisted is None
                                  else place.unlisted)
            if content is None:
                continue
            for pattern, decision in content["rules"]:
                _codex_rule(reader, place, "prefix_rule", pattern, decision)
            if lines := content["other_lines"]:
                reader.unread.append(SavedUnread(
                    str(place.path), "holds something other than plain rules on line "
                    + ", ".join(map(str, lines)), ""))


def _codex_managed(env: Mapping[str, str]) -> Path:
    """The administrator's Codex folder on this system."""
    if sys.platform == "win32":
        return Path(env.get("ProgramData") or "C:\\ProgramData") / "OpenAI" / "Codex"
    return Path("/etc/codex")


def _codex_rule_files(rules_dir: Path, source: str) -> list[_Place]:
    """The rule files in `rules_dir` by name, as Codex takes them: a link isn't one. A
    folder that can't be listed stands in its files' place."""
    try:
        with os.scandir(rules_dir) as entries:
            names = sorted(entry.name for entry in entries
                           if Path(entry.name).suffix == ".rules"
                           and entry.is_file(follow_symlinks=False))
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as exc:
        return [_Place(rules_dir, source, "codex", "rules", rules_only=True,
                       unlisted=SavedUnread(str(rules_dir), f"{UNREADABLE} ({exc})"))]
    return [_Place(rules_dir / name, source, "codex", "rules", rules_only=True)
            for name in names]


def _codex_rule(reader: _Reader, place: _Place, key: str, pattern: Any,
                decision: Any) -> None:
    if not (isinstance(pattern, list) and pattern and all(
            isinstance(word, str) or (isinstance(word, list) and word and all(
                isinstance(one, str) for one in word)) for word in pattern)):
        reader.said(place, key, pattern, "a pattern's list of words")
    elif not isinstance(decision, str) or decision not in CODEX_DECISIONS:
        reader.said(place, key, decision, "allow, prompt or forbidden")
    else:
        reader.rule(place, (len(reader.rules),), CODEX_DECISIONS[decision], CODEX_TOOL,
                    json.dumps(pattern, ensure_ascii=False), key)


def _required_pattern(pattern: Any) -> Any:
    """A `requirements.toml` pattern in a rule file's form: a table's `token` is a word
    and its `any_of` a list of words; anything else as it stands."""
    if not isinstance(pattern, list):
        return pattern
    return [word.get("token", word.get("any_of")) if isinstance(word, Mapping) else word
            for word in pattern]


def _codex_trusts(user: Mapping[str, Any] | None, cwd: Path) -> bool:
    """Whether the person's Codex config `user` trusts a project in `cwd`."""
    projects = user.get("projects") if user is not None else None
    try:
        level, _ = codex_trust.level_of(projects if isinstance(projects, Mapping) else {},
                                        str(cwd))
    except (OSError, ValueError):
        return False
    return level == "trusted"


def _grok(reader: _Reader, project: list[Path] | None, env: Mapping[str, str]) -> None:
    own = _in_own_dir("grok", "config.toml", env)
    if own is not None:
        place = _Place(own, "user", "grok", "toml")
        if (content := reader.open(place)) is not None:
            for rank, key in enumerate(GROK_KEYS):
                reader.value(place, content, key, "mode", (0, rank))
    claude = _in_own_dir("claude", "settings.json", env)
    if claude is not None:
        place = _Place(claude, "user", "claude", "json")
        if (content := reader.open(place)) is not None:
            reader.value(place, content, CLAUDE_MODE, "mode", (1, 0))


def _muse(reader: _Reader, project: list[Path] | None, env: Mapping[str, str]) -> None:
    file = _placed(lambda: _muse_settings(env))
    if file is not None:
        place = _Place(file, "user", "muse", "json")
        if (content := reader.open(place)) is not None:
            reader.value(place, content, ("permissions", "default_profile"), "mode", (0,))


def _opencode(reader: _Reader, project: list[Path] | None,
              env: Mapping[str, str]) -> None:
    dirs = _opencode_dirs(env)
    named = env.get("OPENCODE_CONFIG")
    # Each file with its source and its weight, the lower the weightier, as OpenCode
    # merges them: the administrator's, `OPENCODE_CONFIG_DIR`, `~/.opencode`, the
    # project's `.opencode` folders (the farthest wins), the project's folders (the nearest
    # wins), the named file, then the person's. Listed in the order `moxi doctor` names
    # them, the project's last.
    looked: list[tuple[Path, str, tuple[int, ...]]] = []
    if (xdg := dirs["xdg"]) is not None:
        looked += [(xdg / "opencode.json", "user", (6, 1)),
                   (xdg / "opencode.jsonc", "user", (6, 0)),
                   (xdg / "config.json", "user", (6, 2))]
    if named:
        looked.append((Path(named), "named", (5,)))
    for config_dir, source, weight in ((dirs["home"], "user", (2,)),
                                       (dirs["variable"], "user", (1,)),
                                       (dirs["managed"], "managed", (0,))):
        if config_dir is not None:
            looked += [(config_dir / name, source, (*weight, -rank))
                       for rank, name in enumerate(OPENCODE_FILES)]
    for tier, inner, sign in ((3, Path(".opencode"), -1), (4, Path(), 1)):
        for distance, project_dir in enumerate(project or ()):
            looked += [(project_dir / inner / name, "project",
                        (tier, sign * distance, -rank))
                       for rank, name in enumerate(OPENCODE_FILES)]
    for path, source, weight in looked:
        place = _Place(path, source, "opencode", "jsonc")
        if (content := reader.open(place)) is not None:
            _opencode_read(reader, place, content, weight)


def _opencode_read(reader: _Reader, place: _Place, content: Mapping[str, Any],
                   order: tuple) -> None:
    file = str(place.path)
    reader.value(place, content, ("permission",), "mode", order)
    reader.value(place, content, ("default_agent",), "agent", order)
    if (found := reader.get(content, file, ("permission",))) is not _MISSING:
        _opencode_rules(reader, place, found, "permission", None, order)
    if (tools := reader.get(content, file, ("tools",))) is not _MISSING:
        _opencode_tools(reader, place, tools, "tools", None, order)
    for table in ("agent", "mode"):    # `mode` is the older form
        agents = reader.get(content, file, (table,))
        if agents is not _MISSING:
            _opencode_agents(reader, place, agents, table, order)


def _opencode_agents(reader: _Reader, place: _Place, agents: Any, table: str,
                     order: tuple) -> None:
    if not isinstance(agents, Mapping):
        reader.said(place, table, agents, "a table")
        return
    for name, profile in agents.items():
        key = f"{table}.{name}"
        if not isinstance(profile, Mapping):
            reader.said(place, key, profile, "a table")
            continue
        if "permission" in profile:
            _opencode_rules(reader, place, profile["permission"], f"{key}.permission",
                            str(name), order)
        if "tools" in profile:
            _opencode_tools(reader, place, profile["tools"], f"{key}.tools", str(name),
                            order)


def _opencode_rules(reader: _Reader, place: _Place, found: Any, key: str,
                    agent: str | None, order: tuple) -> None:
    """OpenCode's permission `found` at `key`: a word, or a table of tools to words or
    to tables of patterns to words."""
    if isinstance(found, str):
        _opencode_rule(reader, place, found, "*", None, key, agent, order)
    elif isinstance(found, Mapping):
        for tool, entry in found.items():
            at = f"{key}.{tool}"
            if isinstance(entry, str):
                _opencode_rule(reader, place, entry, str(tool), None, at, agent, order)
            elif isinstance(entry, Mapping):
                for pattern, word in entry.items():
                    _opencode_rule(reader, place, word, str(tool), str(pattern), at,
                                   agent, order)
            else:
                reader.said(place, at, entry, "a word or a table")
    else:
        reader.said(place, key, found, "a word or a table")


def _opencode_rule(reader: _Reader, place: _Place, word: Any, tool: str,
                   pattern: str | None, key: str, agent: str | None,
                   order: tuple) -> None:
    if isinstance(word, str) and word in ACTIONS:
        reader.rule(place, (*order, len(reader.rules)), word, tool, pattern, key, agent)
    else:
        reader.said(place, key, word, "ask, deny or allow")


def _opencode_tools(reader: _Reader, place: _Place, tools: Any, key: str,
                    agent: str | None, order: tuple) -> None:
    """OpenCode's older `tools` table: a tool set to false is a `deny` rule."""
    if not isinstance(tools, Mapping):
        reader.said(place, key, tools, "a table")
        return
    for tool, flag in tools.items():
        if flag is False:
            reader.rule(place, (*order, len(reader.rules)), "deny", str(tool), None,
                        f"{key}.{tool}", agent)


_READERS: Mapping[str, Callable[[_Reader, list[Path] | None, Mapping[str, str]], None]] = {
    "claude": _claude, "codex": _codex, "grok": _grok, "muse": _muse,
    "opencode": _opencode}


# -- where the files are -----------------------------------------------------------------

def _in_own_dir(harness: str, name: str, env: Mapping[str, str]) -> Path | None:
    """The file `name` in `harness`'s own folder (`moxi.harnesses.own_dir`), None when
    nothing places it."""
    own_dir = _placed(lambda: harness_table.own_dir(harness, env))
    return None if own_dir is None else own_dir / name


def _muse_settings(env: Mapping[str, str]) -> Path:
    """Muse's settings file on Linux and Windows: in `muse` under `XDG_CONFIG_HOME`, else
    under `.config` in the account home, else (Windows) in `USERPROFILE`."""
    base = env.get("XDG_CONFIG_HOME")
    if base:
        return Path(base) / "muse" / "settings.json"
    return Path(paths.home(env)) / ".config" / "muse" / "settings.json"


def _opencode_dirs(env: Mapping[str, str]) -> dict[str, Path | None]:
    """The folders OpenCode merges settings files from, whatever project it runs in, each
    beside the others: `opencode` under `XDG_CONFIG_HOME` or `~/.config` (`xdg`),
    `~/.opencode` (`home`), `OPENCODE_CONFIG_DIR` where it is set (`variable`), and the
    administrator's folder (`managed`); None for one nothing places."""
    base = env.get("XDG_CONFIG_HOME")
    home = _placed(lambda: Path(paths.home(env)))
    managed = {"win32": Path(env.get("ProgramData") or "C:\\ProgramData") / "opencode",
               "darwin": Path("/Library/Application Support/opencode")}
    xdg = Path(base) / "opencode" if base else (
        None if home is None else home / ".config" / "opencode")
    return {"xdg": xdg,
            "home": None if home is None else home / ".opencode",
            "variable": _placed(lambda: harness_table.own_dir("opencode", env)),
            "managed": managed.get(sys.platform, Path("/etc/opencode"))}


def _placed(place: Callable[[], Path | None]) -> Path | None:
    """`place()`, None when nothing places it (`LookupError`) or the place isn't a path."""
    try:
        return place()
    except (LookupError, OSError, ValueError, TypeError):
        return None


def _project_dirs(cwd: str | os.PathLike[str]) -> list[Path]:
    """`cwd` and each folder above it up to the repository's top, the nearest folder
    holding `.git` (a folder or a file), the nearest first; `cwd` alone outside a
    repository."""
    try:
        here = Path(os.path.abspath(os.fspath(cwd)))
    except (OSError, TypeError, ValueError):
        return []
    out: list[Path] = []
    for project_dir in (here, *here.parents):
        out.append(project_dir)
        if os.path.lexists(project_dir / ".git"):
            return out
    return [here]


# -- reading a file ----------------------------------------------------------------------

#: In JSON with comments: a string, kept; a comment, or a comma that only comments and
#: blanks part from the closing bracket, taken out.
_JSONC = re.compile(r'("(?:\\.|[^"\\])*")|//[^\n]*|/\*.*?\*/'
                    r'|,(?=(?:\s|//[^\n]*|/\*.*?\*/)*[}\]])', re.DOTALL)


def _jsonc_loads(text: str) -> object:
    """`text` read as JSON with comments and trailing commas, as OpenCode writes its
    settings; raises `ValueError` as `json.loads` does."""
    return json.loads(_JSONC.sub(lambda found: found.group(1) or "", text))


def _rules_loads(text: str) -> object:
    """A Codex rule file's `rules`, the pattern and decision of each `prefix_rule` call
    with plain values, and `other_lines`, where anything else stands that could make or
    change a rule. The file's language is a subset of Python's, so it is parsed as Python
    and never run; raises `SyntaxError` for one that isn't."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        body = ast.parse(text).body
    rules: list[tuple[Any, Any]] = []
    other_lines: list[int] = []
    for node in body:
        value = node.value if isinstance(node, ast.Expr) else None
        if isinstance(value, ast.Constant):
            continue
        if isinstance(value, ast.Call) and isinstance(value.func, ast.Name):
            if value.func.id in ("host_executable", "network_rule"):
                continue
            if value.func.id == "prefix_rule" and (rule := _prefix_rule(value)) is not None:
                rules.append(rule)
                continue
        other_lines.append(node.lineno)
    return {"rules": rules, "other_lines": other_lines}


def _prefix_rule(call: ast.Call) -> tuple[Any, Any] | None:
    """A `prefix_rule` call's pattern and decision (`allow` when it gives none), None
    when they aren't plain values."""
    given: dict[str | None, ast.expr] = dict(zip(("pattern", "decision"), call.args,
                                                 strict=False))
    given.update((keyword.arg, keyword.value) for keyword in call.keywords)
    if None in given:
        return None
    try:
        pattern = ast.literal_eval(given["pattern"]) if "pattern" in given else None
        decision = ast.literal_eval(given["decision"]) if "decision" in given else None
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
        return None
    return pattern, "allow" if decision is None else decision


def _registry_text(place: str) -> str:
    """The text of the value at `place` in Windows' registry (`HKLM` or `HKCU`, the key,
    the value's name); raises `FileNotFoundError` where it isn't there and `ValueError`
    where it isn't text."""
    import winreg

    hive, _, rest = place.partition("\\")
    key_path, _, name = rest.rpartition("\\")
    top = winreg.HKEY_LOCAL_MACHINE if hive == "HKLM" else winreg.HKEY_CURRENT_USER
    with winreg.OpenKey(top, key_path, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
        value, kind = winreg.QueryValueEx(key, name)
    if kind not in (winreg.REG_SZ, winreg.REG_EXPAND_SZ):
        raise ValueError("the value isn't text")
    return winreg.ExpandEnvironmentStrings(value) if kind == winreg.REG_EXPAND_SZ else value


_LOADS: Mapping[str, Callable[[str], object]] = {
    "json": json.loads, "jsonc": _jsonc_loads, "registry": json.loads,
    "rules": _rules_loads, "toml": tomllib.loads}


def _read(place: _Place) -> object:
    """What the file at `place` holds, `_MISSING` when it isn't there, or a
    `SavedUnread` saying why it couldn't be read or parsed."""
    file = str(place.path)
    try:
        if place.load == "plist":
            data: bytes | str = place.path.read_bytes()
        elif place.load == "registry":
            data = _registry_text(file)
        else:
            data = place.path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return _MISSING
    except (LookupError, OSError, ValueError) as exc:
        return SavedUnread(file, f"{UNREADABLE} ({exc})")
    try:
        if isinstance(data, bytes):
            return claude_sandbox.parse_plist(data)
        return _LOADS[place.load](data)
    except (ValueError, RecursionError) as exc:
        return SavedUnread(file, f"{UNPARSED} ({exc})")
    except Exception as exc:  # noqa: BLE001 -- plistlib and ast raise several kinds
        return SavedUnread(file, f"{UNPARSED} ({exc})")


def _what(value: Any) -> str:
    """What kind of thing `value` is, in a few words."""
    if isinstance(value, Mapping):
        return "a table"
    if isinstance(value, str):
        return "a word"
    if isinstance(value, bool):
        return "true or false"
    if isinstance(value, (int, float)):
        return "a number"
    if isinstance(value, (list, tuple)):
        return "a list"
    if value is None:
        return "null"
    return f"a {type(value).__name__}"


__all__ = [
    # keep-sorted start
    "ACTIONS",
    "HARNESSES",
    "KINDS",
    "SOURCES",
    "SavedFile",
    "SavedReading",
    "SavedRule",
    "SavedUnread",
    "SavedValue",
    "UNPARSED",
    "UNREADABLE",
    "saved_asking",
    # keep-sorted end
]
