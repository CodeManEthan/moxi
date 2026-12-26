"""The directory kinds: what each kind's settings are, reading them, and the table hook.

A kind is a few settings, held as one TOML table per kind in `kinds.toml` in directories'
config directory:

    [media]
    root = "~/media"
    backup = ["rclone", "sync", "{root}", "media-remote:media"]

A kind the module ships (`SHIPPED`: media) is there whether or not the file names it; a
setting the file holds overrides that one setting. A kind the file names that the module
doesn't ship is the user's own, with every setting it leaves out at `defaults(name)`.
Kinds are listed shipped kinds first, then the file's in its order.

`read(env=None)` reads every kind, checking each held value by its setting's rule, and
raises `moxi.config.ConfigError` for a file that can't be read or a value the rules
refuse. A kind holding both a backup command and `backed_up_elsewhere = true` (only a
hand edit makes one) reads, and the setting wins: `runs_command` is false.

`TABLE` is the hook `moxi.config` describes for the announcement's `CONFIG_TABLES`, so
`moxi config directories show` lists every kind's settings as `kinds.<kind>.<setting>`
and `moxi config set directories kinds.<kind>.<setting> VALUE` (or `unset`) writes one.
Its `person_only` keeps one setting for the person at the keyboard: setting, changing or
taking away a kind's `backup`, the command the backup timer and the passes at session
ends run. `moxi config` judges such a change by `preview`, which works it out from the
file as read and writes nothing, and asks the operator's approval of one an agent makes;
`change` then takes back `preview`'s stamp as `base` and refuses a file that has changed
since. A set checks the value by its setting's rule and these:

- a kind's name is a lower-case letter, then lower-case letters, digits, `-` and `_`, at
  most 32 characters, and not `notes` (`RESERVED`);
- a kind has a backup command or is backed up elsewhere, never both;
- a kind's root is not the home folder, doesn't contain it, and is not, doesn't contain
  and doesn't lie inside another kind's root or notes' root (read through notes' API
  when notes is installed). The same check covers `archives`: each one is absolute, named
  once, not the home folder and not holding it, and not nested with a root, an `exclude`
  entry, another archive or notes' root. A backup argument that is a local absolute path
  must not overlap an archive. This is checked when the change moves the root, the
  exclude list, the archives or the backup command, and on the first set that makes a
  kind.

Setting a kind's `backed_up_elsewhere` to true clears its `backup.<kind>` doctor record.
Unsetting a kind's last row removes a user's kind; a shipped kind goes back to its
defaults and stays.
"""

from __future__ import annotations

import os
import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path

from moxi.archives import absolute, archive_below, archive_related
from moxi.config import ConfigChanged, ConfigError

MODULE = "directories"
FILE = "kinds.toml"

#: A kind's name.
NAME = re.compile(r"[a-z][a-z0-9_-]{0,31}")
#: Names a kind may not take: notes keeps its own lookup until it moves onto this module.
RESERVED = ("notes",)
NAME_RULE = ("a lower-case letter, then lower-case letters, digits, - and _, at most 32 "
             "characters")
#: The longest start line.
START_LINE_MAX = 300
#: The placeholder a start line names the folder by.
DIR_FIELD = "{dir}"
#: What `versioning` takes, and the value refused until notes moves onto directories.
VERSIONING = ("none", "git")
GIT_REFUSED = "git versioning arrives when notes moves onto directories; set none"
#: Media's start line.
MEDIA_LINE = ("Media directory: {dir} (images, audio and video for this project: look "
              "here for them, and save new ones here)")
#: The kinds the module ships, each with the settings that differ from a user's kind's.
SHIPPED: Mapping[str, Mapping[str, object]] = {"media": {"start_line": MEDIA_LINE}}

TITLE = "Directory kinds"
LINE = ("Each kind keeps one folder per project under its root. Add one with moxi config "
        "set directories kinds.<name>.root PATH.")
APPLIES = "Applies at the next session start, backup pass or doctor run."
NOTHING_EXPORTS = "nothing exports directories kinds yet"

_TRUE = ("true", "yes", "on", "1")
_FALSE = ("false", "no", "off", "0")


@dataclass(frozen=True)
class Setting:
    """One setting of a kind: its name, its type (`bool`, `int`, `path`, `list`, `enum`
    or `string`), its doc and page label, the least an `int` takes, its unit and an
    `enum`'s values."""

    name: str
    type: str
    doc: str
    label: str
    minimum: int | None = None
    unit: str | None = None
    values: tuple[str, ...] | None = None


#: Every setting of a kind, in the order they are listed.
SETTINGS: Mapping[str, Setting] = {s.name: s for s in (
    Setting("enabled", "bool", "Whether the kind is in use: its lookup, start line and "
            "backup.", "In use"),
    Setting("root", "path", "Where the kind's folders live, one per project. An absolute "
            "path, or one starting with ~, your home on every OS.", "Root"),
    Setting("exclude", "list", "Folders whose sessions get no folder of this kind. Each "
            "an absolute path, or one starting with ~.", "Folders with none"),
    Setting("archives", "list", "Folders read after the root, in order, for items moved "
            "off it. Each an absolute path, or one starting with ~. Read only: new items "
            "go to the root, and nothing is moved between them.", "Archive folders"),
    Setting("versioning", "enum", "How the kind's folders are versioned: none. git "
            "arrives when notes moves onto directories.", "Versioning",
            values=VERSIONING),
    Setting("cap_mib", "int", "The most the root should hold, in MiB; 0 is no cap. It "
            "never stops a write: doctor warns past it and the start line says so.",
            "Size cap", minimum=0, unit="MiB"),
    Setting("backup", "list", "The backup command, as a list of program and arguments, "
            "run with no shell; {root} and {name} are replaced by the root and the kind's "
            "name, and ~ is not expanded inside it. Empty: no backup.", "Backup command"),
    Setting("backed_up_elsewhere", "bool", "You back the root up outside Moxi, so Moxi "
            "runs no backup and doctor doesn't warn of none.", "Backed up outside Moxi"),
    Setting("backup_retry_minutes", "int", "After a failed backup, how many minutes an "
            "automatic pass waits before it tries again.", "Retry a failed backup after",
            minimum=1, unit="minutes"),
    Setting("backup_timeout_minutes", "int", "A backup still running after this many "
            "minutes is stopped and recorded as failed.", "Stop a backup after",
            minimum=1, unit="minutes"),
    Setting("start_line", "string", "The line a session's start context gives for the "
            "kind; {dir} is the folder. Empty: no line.", "Start line"),
    Setting("export", "bool", "Whether a cloud export takes the kind. Nothing exports "
            "directory kinds yet.", "Exported"),
)}


def defaults(name: str) -> dict[str, object]:
    """Every setting of kind `name` as it stands when the file holds none of them."""
    out: dict[str, object] = {
        "enabled": True, "root": f"~/{name}", "exclude": [], "archives": [],
        "versioning": "none",
        "cap_mib": 0, "backup": [], "backed_up_elsewhere": False,
        "backup_retry_minutes": 30, "backup_timeout_minutes": 240,
        "start_line": f"{name[:1].upper()}{name[1:]} directory: {DIR_FIELD}",
        "export": False,
    }
    out.update(SHIPPED.get(name, {}))
    return out


@dataclass(frozen=True)
class KindSettings:
    """One kind's settings as read. `root` and each `exclude` entry are absolute, `~`
    expanded; `held` is what the file holds for the kind; `sources` names, per setting,
    `file` or `default`."""

    name: str
    enabled: bool
    root: Path
    exclude: tuple[Path, ...]
    archives: tuple[Path, ...]
    versioning: str
    cap_mib: int
    backup: tuple[str, ...]
    backed_up_elsewhere: bool
    backup_retry_minutes: int
    backup_timeout_minutes: int
    start_line: str
    export: bool
    shipped: bool = False
    held: Mapping[str, object] = field(default_factory=dict)
    sources: Mapping[str, str] = field(default_factory=dict)
    #: Why this kind is not used, one sentence each. A hand edit or a later move of
    #: another root can leave a clash the set would have refused.
    hold: tuple[str, ...] = ()

    @property
    def is_held(self) -> bool:
        """Whether the kind is not used: an invalid path, a nesting clash or a backup
        argument that overlaps an archive."""
        return bool(self.hold)

    @property
    def runs_command(self) -> bool:
        """Whether a pass runs the kind's backup command: it has one and is not backed up
        elsewhere."""
        return bool(self.backup) and not self.backed_up_elsewhere

    @property
    def both(self) -> bool:
        """The file holds a backup command and `backed_up_elsewhere = true` together."""
        return bool(self.backup) and self.backed_up_elsewhere

    @property
    def wants_pass(self) -> bool:
        """Whether a backup pass looks after the kind: it is enabled and runs a command
        or has a cap."""
        return self.enabled and (self.runs_command or self.cap_mib > 0)

    def value(self, setting: str) -> object:
        """Setting `setting`'s value, as the file spells it or as its default."""
        return self.held.get(setting, defaults(self.name)[setting])

    def as_dict(self) -> dict:
        """The settings as plain values (for JSON)."""
        out = {"name": self.name, "shipped": self.shipped}
        out.update({name: self.value(name) for name in SETTINGS})
        out["root"] = str(self.root)
        out["exclude"] = [str(p) for p in self.exclude]
        out["archives"] = [str(p) for p in self.archives]
        out["sources"] = dict(self.sources)
        return out


# -- where the file is, and reading it ------------------------------------------------

def path(env: Mapping[str, str] | None = None) -> Path:
    """The file that holds the kinds."""
    import moxi.paths

    return moxi.paths.Layout(MODULE).config_dir(env) / FILE


def expand(text: str, env: Mapping[str, str] | None = None) -> str:
    """`text` with a leading `~` (a bare `~`, or `~` then a separator) as the home folder
    `env` places (`os.environ` without one)."""
    import moxi.paths

    seps = ("/", "\\") if os.name == "nt" else ("/",)
    if text == "~":
        return str(moxi.paths.home(env))
    if text.startswith(tuple("~" + sep for sep in seps)):
        # Joined as text, not as Path parts, so a remainder that reads as absolute
        # (`~//media`, `~/C:/x`) stays under the home folder.
        base = str(moxi.paths.home(env))
        if base.endswith(("/", "\\")):
            base = base[:-1]
        return os.path.normpath(base + text[1:])
    return text


def raw(env: Mapping[str, str] | None = None, file: Path | None = None) -> dict:
    """The file's tables as plain values, `{}` when there is no file. Raises
    `ConfigError` when it is no TOML or holds something other than one table per kind."""
    file = path(env) if file is None else file
    try:
        text = file.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeDecodeError) as exc:
        raise ConfigError(file, None, f"can't be read ({exc})",
                          "make it a readable TOML file, or remove it") from None
    return _tables(text, file)


def _tables(text: str, file: Path) -> dict:
    """The kinds file's text `text` as plain tables, as `raw` reads them."""
    try:
        held = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(file, None, f"is not valid TOML ({exc})",
                          "fix the file, or remove it") from None
    for name, table in held.items():
        if not isinstance(table, dict):
            raise ConfigError(file, f"kinds.{name}", "is a value, not a kind's table",
                              f"write it as a table, [{name}], or remove it")
    return held


def read(env: Mapping[str, str] | None = None) -> tuple[KindSettings, ...]:
    """Every kind, shipped kinds first and then the file's in its order. Raises
    `ConfigError` for a file that can't be read or a held value its rules refuse."""
    file = path(env)
    held = raw(env, file)
    names = [*SHIPPED, *(name for name in held if name not in SHIPPED)]
    out = []
    for name in names:
        refused = name_problem(name)
        if refused is not None:
            raise ConfigError(file, f"kinds.{name}", *refused)
        out.append(build(name, held.get(name, {}), env=env, file=file))
    return _annotate(tuple(out), env)


def build(name: str, held: Mapping[str, object], *, env: Mapping[str, str] | None = None,
          file: Path | None = None) -> KindSettings:
    """Kind `name` from what the file holds for it, each value checked. Raises
    `ConfigError` for an unknown setting or a value its rule refuses."""
    values = defaults(name)
    path_holds: list[str] = []
    for setting, value in held.items():
        if setting not in SETTINGS:
            raise ConfigError(file, f"kinds.{name}.{setting}", "is not a setting of a "
                              "directory kind", f"the settings are {', '.join(SETTINGS)}")
        try:
            values[setting] = checked(name, setting, value, file=file, env=env)
        except ConfigError as exc:
            if setting not in ("root", "exclude", "archives"):
                raise
            path_holds.append(f"kind {name}: kinds.{name}.{setting} {exc.problem}; "
                              f"{exc.fix}")
            if isinstance(value, str) and setting == "root" and value and "\0" not in value:
                values["root"] = value
            elif isinstance(value, list) and setting in ("exclude", "archives"):
                values[setting] = [item for item in value if isinstance(item, str)
                                   and "\0" not in item]
    return KindSettings(
        name=name, enabled=values["enabled"],
        root=_as_path(values["root"], env),
        exclude=tuple(_as_path(p, env) for p in values["exclude"]),
        archives=tuple(_as_path(p, env) for p in values["archives"]),
        versioning=values["versioning"], cap_mib=values["cap_mib"],
        backup=tuple(values["backup"]), backed_up_elsewhere=values["backed_up_elsewhere"],
        backup_retry_minutes=values["backup_retry_minutes"],
        backup_timeout_minutes=values["backup_timeout_minutes"],
        start_line=values["start_line"], export=values["export"],
        shipped=name in SHIPPED, held=dict(held),
        sources={s: "file" if s in held else "default" for s in SETTINGS},
        hold=tuple(path_holds))


def get(name: str, env: Mapping[str, str] | None = None) -> KindSettings | None:
    """Kind `name`, or None when there is none."""
    for kind in read(env):
        if kind.name == name:
            return kind
    return None


# -- the rules ------------------------------------------------------------------------

def name_problem(name: str) -> tuple[str, str] | None:
    """`(problem, fix)` when `name` can't be a kind's name; None when it can."""
    if not isinstance(name, str) or NAME.fullmatch(name) is None:
        return (f"{name!r} is not a directory kind's name: {NAME_RULE}",
                "pick a name by that rule")
    if name in RESERVED:
        return ("the name notes is kept for notes' own folders, which keep their own "
                "lookup until notes moves onto directories", "pick another name")
    return None


def checked(name: str, setting: str, value: object, *, file: Path | None = None,
            env: Mapping[str, str] | None = None) -> object:
    """`value` for kind `name`'s `setting`, checked by the setting's own rule. Raises
    `ConfigError` keyed `kinds.<name>.<setting>`."""
    rule = SETTINGS[setting]
    key = f"kinds.{name}.{setting}"

    def refuse(problem: str, fix: str):
        raise ConfigError(file, key, problem, fix)

    if rule.type == "bool":
        if not isinstance(value, bool):
            refuse(f"cannot be {value!r}, which is not a bool", "give true or false")
        return value
    if rule.type == "int":
        if isinstance(value, bool) or not isinstance(value, int):
            refuse(f"cannot be {value!r}, which is not an int", "give a whole number")
        if rule.minimum is not None and value < rule.minimum:
            refuse(f"cannot be {value}, below {rule.minimum}",
                   f"give {rule.minimum} or more")
        return value
    if rule.type == "path":
        if not isinstance(value, str) or not value:
            refuse(f"cannot be {value!r}", "give an absolute path, or one starting with ~")
        _absolute(value, env, refuse)
        return value
    if rule.type == "enum":
        if value not in rule.values:
            refuse(f"cannot be {value!r}", f"give one of {', '.join(rule.values)}")
        if setting == "versioning" and value == "git":
            refuse("cannot be git", GIT_REFUSED)
        return value
    if rule.type == "list":
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            refuse(f"cannot be {value!r}, which is not a list of strings",
                   "give a TOML list of strings, such as '[\"a\", \"b\"]'")
        if setting == "backup" and any(not v for v in value):
            refuse("holds an empty string", "give the program and each argument as "
                   "non-empty strings")
        if setting == "exclude":
            for entry in value:
                _absolute(entry, env, refuse)
        if setting == "archives":
            seen: list[str] = []
            for entry in value:
                expanded = _absolute(entry, env, refuse)
                for prior in seen:
                    if archive_below(expanded, prior) == ():
                        refuse(f"{entry!r} names an archive twice",
                               "name each archive once")
                    if archive_related(expanded, prior):
                        refuse(f"the archive {expanded} overlaps the archive {prior}",
                               "give archives that do not contain one another")
                seen.append(expanded)
        return list(value)
    # string: the start line
    if not isinstance(value, str):
        refuse(f"cannot be {value!r}, which is not a string", "give the line as text")
    if "\n" in value or "\r" in value:
        refuse("holds more than one line", "give one line")
    if len(value) > START_LINE_MAX:
        refuse(f"is {len(value)} characters long, over {START_LINE_MAX}",
               f"give at most {START_LINE_MAX} characters")
    if value and DIR_FIELD not in value:
        refuse(f"doesn't name the folder with {DIR_FIELD}",
               f"put {DIR_FIELD} where the folder goes, or give an empty line for none")
    return value


def _absolute(text: str, env, refuse) -> str:
    """The expanded path, or a refusal when it is not absolute by the core's rule."""
    if "\0" in text:
        refuse("holds a NUL character", "give a path")
    try:
        expanded = expand(text, env)
    except LookupError:
        refuse(f"{text!r} starts with ~, and nothing places the home folder",
               "give an absolute path")
    if not absolute(expanded):
        refuse(f"{text!r} is not an absolute path once ~ is expanded",
               "give an absolute path, or one starting with ~")
    return expanded


def _as_path(text: object, env: Mapping[str, str] | None) -> Path:
    """`text` expanded and normalized, or the text itself when home can't be placed."""
    raw = str(text)
    try:
        return Path(os.path.normpath(expand(raw, env)))
    except LookupError:
        return Path(raw)


def root_clash(name: str, root: Path, others: Mapping[str, Path],
               env: Mapping[str, str] | None = None, *,
               archives: tuple | list = ()) -> str | None:
    """Why `root` can't be kind `name`'s root, or None: it is the home folder or holds
    it, or it is, holds or lies inside another kind's root (`others`, by name) or notes'
    root, or it overlaps an archive.

    An archive is compared by text, before any real path is read."""
    root_text = os.fspath(root)
    for archive in archives:
        if archive_related(root_text, os.fspath(archive)):
            return f"the root {root} overlaps the archive {archive}"
    from .lookup import nested, under

    try:
        import moxi.paths

        home = moxi.paths.home(env)
    except LookupError:
        home = None
    if home is not None and under(home, root):
        return f"the root {root} is the home folder or holds it"
    for other, other_root in others.items():
        if other != name and nested(root, other_root):
            return f"the root {root} nests with kind {other}'s root {other_root}"
    notes = notes_root()
    if notes is not None and nested(root, notes):
        return f"the root {root} nests with notes' root {notes}"
    return None


def notes_root() -> Path | None:
    """Notes' root, through notes' API, when notes is installed and its config reads."""
    import moxi.modules

    if not moxi.modules.available("notes"):
        return None
    found = moxi.modules.load("notes", interface=1)
    if not found.ok:
        return None
    try:
        return Path(found.api.root())
    except Exception:  # notes' config can't be read: nothing to compare
        return None


def _annotate(found: tuple[KindSettings, ...], env: Mapping[str, str] | None
              ) -> tuple[KindSettings, ...]:
    """Each kind with the reasons it is held, by text alone: an archive at or above home,
    an archive nested with notes' root, a root, an `exclude` entry or another archive,
    and a backup argument that overlaps an archive. A root clash that involves no
    archive is not a hold; doctor's `kinds` row names it."""
    from .guard import argv_problem

    pairs = [(kind, archive) for kind in found for archive in kind.archives]
    if not pairs:
        return found
    archive_paths = [os.fspath(archive) for _kind, archive in pairs]
    extra: dict[str, list[str]] = {kind.name: [] for kind in found}

    def add(name: str, line: str) -> None:
        if line not in extra[name]:
            extra[name].append(line)

    try:
        import moxi.paths

        home = moxi.paths.home(env)
    except LookupError:
        home = None
    notes = notes_root()
    for kind, archive in pairs:
        text = os.fspath(archive)
        if home is not None and archive_below(os.fspath(home), text) is not None:
            add(kind.name, f"kind {kind.name}: the archive {archive} is the home folder "
                f"or holds it")
        if notes is not None and archive_related(text, os.fspath(notes)):
            add(kind.name, f"kind {kind.name}: the archive {archive} overlaps notes' "
                f"root {notes}")
        for other in found:
            if archive_related(text, os.fspath(other.root)):
                if other.name == kind.name:
                    add(kind.name, f"kind {kind.name}: the archive {archive} overlaps "
                        f"the root {other.root}")
                else:
                    line = (f"kind {kind.name}: the archive {archive} overlaps kind "
                            f"{other.name}'s root {other.root}")
                    add(kind.name, line)
                    add(other.name, line)
            for excluded in other.exclude:
                if not archive_related(text, os.fspath(excluded)):
                    continue
                if other.name == kind.name:
                    line = (f"kind {kind.name}: the archive {archive} overlaps the "
                            f"exclude {excluded}")
                else:
                    line = (f"kind {kind.name}: the archive {archive} overlaps kind "
                            f"{other.name}'s exclude {excluded}")
                add(kind.name, line)
                if other.name != kind.name:
                    add(other.name, line)
        for other, other_archive in pairs:
            other_text = os.fspath(other_archive)
            if (other.name, other_text) <= (kind.name, text):
                continue
            if archive_related(text, other_text):
                line = (f"kind {kind.name}: the archive {archive} overlaps kind "
                        f"{other.name}'s archive {other_archive}")
                add(kind.name, line)
                add(other.name, line)
    for kind in found:
        problem = argv_problem(kind, archive_paths)
        if problem is not None:
            add(kind.name, f"kind {kind.name}: {problem}")
    out = []
    for kind in found:
        lines = tuple(dict.fromkeys([*kind.hold, *extra[kind.name]]))
        out.append(kind if lines == kind.hold else replace(kind, hold=lines))
    return tuple(out)


def clashes(kinds: tuple[KindSettings, ...], env: Mapping[str, str] | None = None
            ) -> list[str]:
    """Each root clash, each held kind's reason and each command held beside
    `backed_up_elsewhere` in `kinds`, one line each: what doctor's `kinds` row names. A
    pair of nesting roots is named once."""
    from .guard import overlaps, spelling

    out = []
    seen: set[str] = set()
    archives = [os.fspath(archive) for kind in kinds for archive in kind.archives]

    def add(line: str) -> None:
        if line not in seen:
            seen.add(line)
            out.append(line)

    for i, kind in enumerate(kinds):
        why = None
        root_text = os.fspath(kind.root)
        if spelling(root_text) == "absolute" and not overlaps(kind.root, archives):
            earlier = {other.name: other.root for other in kinds[:i]}
            why = root_clash(kind.name, kind.root, earlier, env)
        if why is not None:
            add(f"kind {kind.name}: {why}")
        if kind.both:
            add(f"kind {kind.name} holds both kinds.{kind.name}.backup and "
                f"kinds.{kind.name}.backed_up_elsewhere = true, so its command is "
                "not run")
    for kind in kinds:
        for line in kind.hold:
            add(line)
    return out


# -- the table hook -------------------------------------------------------------------

def typed(name: str, setting: str, value: object, file: Path | None) -> object:
    """`value` read as `setting`'s type when it is text, as `moxi config` reads the
    command line; any other value as it is, for the setting's rule to judge."""
    if not isinstance(value, str):
        return value
    rule = SETTINGS[setting]
    key = f"kinds.{name}.{setting}"
    if rule.type == "bool":
        word = value.strip().lower()
        if word in _TRUE + _FALSE:
            return word in _TRUE
        raise ConfigError(file, key, f"cannot be {value!r}, which is not a bool",
                          "give true or false (yes/no, on/off and 1/0 also do)")
    if rule.type == "int":
        try:
            return int(value.strip())
        except ValueError:
            raise ConfigError(file, key, f"cannot be {value!r}, which is not an int",
                              "give a whole number") from None
    if rule.type == "list":
        try:
            return tomllib.loads(f"v = {value}")["v"]
        except tomllib.TOMLDecodeError:
            raise ConfigError(file, key, f"cannot be {value!r}, which is not one TOML "
                              "list", "give the whole list as one TOML value, such as "
                              "'[\"a\", \"b\"]'") from None
    return value


class _Unchanged(Exception):
    """Raised inside the edit block when a change would change nothing."""


@dataclass(frozen=True)
class Table:
    """The hook for the kinds table (see the module docstring)."""

    title: str = TITLE
    line: str = LINE
    applies: str = APPLIES

    def file(self, env: Mapping[str, str]) -> Path:
        """The file that holds the table."""
        return path(env)

    def keys(self, env: Mapping[str, str]) -> list[dict]:
        """One dict per setting of every kind, named `<kind>.<setting>`. Raises
        `ConfigError` when the file can't be read."""
        file = path(env)
        held = raw(env, file)
        out = []
        for name in [*SHIPPED, *(n for n in held if n not in SHIPPED)]:
            out.extend(_rows(name, held.get(name, {}), file, env))
        return out

    def preview(self, row: str, op: str, value: object, env: Mapping[str, str]
                ) -> tuple[object, object, bool, bool, str]:
        """What a set (`value` as the command line spells it) or unset of `row` would
        leave: the setting's value before and after (None where the file holds none),
        whether the file holds each, and the stamp of the file as read, a hash of its
        bytes. Writes nothing; raises the `ConfigError` `change` would."""
        file = path(env)
        name, setting = _named(row, file)
        data = _read_bytes(file)
        try:
            held = {} if data is None else _tables(data.decode("utf-8"), file)
        except UnicodeDecodeError as exc:
            raise ConfigError(file, None, f"can't be read ({exc})",
                              "make it a readable TOML file, or remove it") from None
        own = dict(held.get(name, {}))
        try:
            after, new = _changed(name, setting, op, value, own, held, file, row, env)
        except _Unchanged:
            after, new = own, own.get(setting)
        return (own.get(setting), new if op == "set" else None, setting in own,
                setting in after, _stamp(data))

    def person_only(self, row: str, before: object, after: object) -> str | None:
        """What changing `row` from `before` to `after` does that only the person may:
        setting, changing or taking away a kind's backup command, which the backup
        timer and the passes at session ends run. None for any other change."""
        name, _, setting = row.partition(".")
        if setting != "backup" or (before or []) == (after or []):
            return None
        return (f"Changing `kinds.{name}.backup`, the backup command directories runs on "
                "its timer and at session ends,")

    def change(self, row: str, op: str, value: object = None, *, by: str,
               env: Mapping[str, str], base: str | None = None) -> tuple[bool, list[str]]:
        """Set (`value` as the command line spells it) or unset `row`,
        `<kind>.<setting>`; whether the file changed, and the lines for what the kind
        now holds. Raises `ConfigError` for a refusal, keyed by `row`; with `base`, the
        stamp `preview` gave, `ConfigChanged` when the file is no longer the one it read,
        writing nothing."""
        from moxi import files

        file = path(env)
        name, setting = _named(row, file)
        new: object = None
        try:
            with files.edit_toml(file) as doc:
                if base is not None and _stamp(_read_bytes(file)) != base:
                    raise ConfigChanged(file, row, "has changed since it was read",
                                        "read it again and make the change over what it "
                                        "holds now")
                held = raw(env, file)
                own = dict(held.get(name, {}))
                after, new = _changed(name, setting, op, value, own, held, file, row, env)
                _write(doc, name, setting, op, new)
        except _Unchanged:
            return False, []
        if op == "set" and setting == "backed_up_elsewhere" and new is True:
            import moxi.doctor

            moxi.doctor.clear(MODULE, f"backup.{name}")
        return True, _lines(name, after, env)


TABLE = Table()


def _stamp(data: bytes | None) -> str:
    """The stamp of the kinds file's bytes `data`: their SHA-256 hex digest (of no bytes
    for a file that isn't there)."""
    import hashlib

    return hashlib.sha256(data or b"").hexdigest()


def _read_bytes(file: Path) -> bytes | None:
    """The kinds file's bytes, None when there is none. Raises `ConfigError` when it
    can't be read."""
    try:
        return file.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise ConfigError(file, None, f"can't be read ({exc})",
                          "make it a readable TOML file, or remove it") from None


def _named(row: str, file: Path) -> tuple[str, str]:
    """The kind and the setting `row` names, `<kind>.<setting>`. Raises `ConfigError`
    keyed by `row` for a name or a setting that can't be."""
    name, _, setting = row.partition(".")
    refused = name_problem(name)
    if refused is not None:
        raise ConfigError(file, row, *refused)
    if setting not in SETTINGS:
        raise ConfigError(file, row, f"{setting or '(none)'} is not a setting of a "
                          "directory kind", f"the settings are {', '.join(SETTINGS)}")
    return name, setting


def _changed(name: str, setting: str, op: str, value: object, own: dict,
             held: Mapping[str, dict], file: Path, row: str, env
             ) -> tuple[dict[str, object], object]:
    """What kind `name`'s table holds after the change (`own` before it), and the value a
    set writes. Raises `_Unchanged` for a change that changes nothing, and `ConfigError`
    for one the rules refuse."""
    new: object = None
    if op == "set":
        new = checked(name, setting, typed(name, setting, value, file), file=file, env=env)
        if setting in own and own[setting] == new:
            raise _Unchanged
        after = {**own, setting: new}
    else:
        if setting not in own:
            raise _Unchanged
        after = {k: v for k, v in own.items() if k != setting}
    _pair(name, setting, op, after, file, row)
    if ((setting in ("root", "exclude", "archives", "backup") or name not in held)
            and (after or name in SHIPPED)):
        _no_clash(name, after, held, file, row, env,
                  moves_root=setting == "root" or name not in held)
    return after, new


def _pair(name: str, setting: str, op: str, after: Mapping[str, object], file, row) -> None:
    """Refuse a set that would leave the kind with a command and `backed_up_elsewhere`."""
    if op != "set":
        return
    if setting == "backed_up_elsewhere" and after["backed_up_elsewhere"] \
            and after.get("backup"):
        raise ConfigError(file, row, "this kind has a backup command",
                          f"unset kinds.{name}.backup first")
    if setting == "backup" and after["backup"] and after.get("backed_up_elsewhere"):
        raise ConfigError(file, row, "this kind is backed up elsewhere",
                          f"set kinds.{name}.backed_up_elsewhere false first")


def _kind_for_clash(name: str, table: Mapping[str, object], env, file) -> KindSettings:
    """Kind `name` for a clash check. A value the rules refuse is left out, so one bad
    setting doesn't hide the rest."""
    try:
        return build(name, table, env=env, file=file)
    except ConfigError:
        kept = {}
        for key, value in table.items():
            if key not in SETTINGS:
                continue
            try:
                checked(name, key, value, file=file, env=env)
            except ConfigError:
                continue
            kept[key] = value
        return build(name, kept, env=env, file=file)


def _preview(tables: Mapping[str, Mapping[str, object]], env, file
             ) -> tuple[KindSettings, ...]:
    out = []
    for other in [*SHIPPED, *(n for n in tables if n not in SHIPPED)]:
        if name_problem(other) is not None:
            continue
        table = tables.get(other, {})
        if not isinstance(table, dict):
            table = {}
        out.append(_kind_for_clash(other, table, env, file))
    return _annotate(tuple(out), env)


def _listed_archives(tables: Mapping[str, Mapping[str, object]], env) -> list[str]:
    found = []
    for other in [*SHIPPED, *tables]:
        table = tables.get(other, {})
        if not isinstance(table, dict):
            table = {}
        raw_list = table.get("archives", defaults(other)["archives"])
        if not isinstance(raw_list, list):
            continue
        for entry in raw_list:
            if not isinstance(entry, str) or not entry:
                continue
            try:
                found.append(os.path.normpath(expand(entry, env)))
            except LookupError:
                continue
    return found


def _no_clash(name: str, after: Mapping[str, object], held: Mapping[str, dict], file,
              row, env, *, moves_root: bool) -> None:
    """Refuse a change that leaves kind `name` overlapping home, another kind, notes or
    an archive, or a backup argument that names an archive. `moves_root` adds the root
    check `root_clash` makes; the archive checks are text and run on every change."""
    after_tables = {key: dict(value) for key, value in held.items()
                    if isinstance(value, dict)}
    after_tables[name] = dict(after)
    if moves_root:
        _no_root_clash(name, after, held, after_tables, file, row, env)
    before = {kind.name: kind for kind in _preview(held, env, file)}
    changed = {kind.name: kind for kind in _preview(after_tables, env, file)}.get(name)
    if changed is None:
        return
    old = before.get(name)
    old_lines = set(old.hold) if old is not None else set()
    fresh = [line for line in changed.hold if line not in old_lines]
    if fresh:
        raise ConfigError(file, row, fresh[0], "give a path of its own, apart from your "
                          "home folder, every root, notes' root and every archive")


def _no_root_clash(name: str, after: Mapping[str, object], held: Mapping[str, dict],
                   after_tables: Mapping[str, Mapping[str, object]], file, row,
                   env) -> None:
    root = Path(os.path.normpath(expand(str(after.get("root", defaults(name)["root"])),
                                        env)))
    others = {}
    for other in [*SHIPPED, *held]:
        if other == name or name_problem(other) is not None:
            continue
        text = held.get(other, {}).get("root", defaults(other)["root"])
        if isinstance(text, str) and text:
            try:
                others[other] = Path(os.path.normpath(expand(text, env)))
            except LookupError:
                continue
    why = root_clash(name, root, others, env,
                     archives=_listed_archives(after_tables, env))
    if why is not None:
        raise ConfigError(file, row, why, "give a root of its own, apart from your home "
                          "folder, every other kind's root and notes' root")


def _write(doc, name: str, setting: str, op: str, new: object) -> None:
    if op == "set":
        if name not in doc:
            doc[name] = {}
        doc[name][setting] = new
        return
    del doc[name][setting]
    if len(doc[name]) == 0:
        del doc[name]


def _lines(name: str, after: Mapping[str, object], env) -> list[str]:
    """The kind's lines for what it holds now: an export no exporter takes, and a backup
    program not found on this PATH."""
    values = {**defaults(name), **after}
    out = []
    if values["export"]:
        out.append(f"kinds.{name}.export is on, and {NOTHING_EXPORTS}")
    if values["backup"] and not values["backed_up_elsewhere"]:
        program = values["backup"][0]
        if not os.path.isabs(program):
            import moxi.paths

            if moxi.paths.which(program, env) is None:
                out.append(f"the backup program {program} is not found on this PATH; a "
                           "pass's PATH can differ, so give its absolute path")
    return out


def _rows(name: str, held: Mapping[str, object], file: Path, env) -> list[dict]:
    """The table rows of kind `name`: one per setting."""
    out = []
    refused_name = name_problem(name)
    base = defaults(name) if refused_name is None else defaults("kind")
    for setting, rule in SETTINGS.items():
        value = held.get(setting, base[setting])
        refused = None
        if refused_name is not None:
            refused = refused_name[0] + "; " + refused_name[1]
        elif setting in held:
            try:
                checked(name, setting, value, file=file, env=env)
            except ConfigError as exc:
                refused = f"{exc.problem}; {exc.fix}"
        shown = expand(value, env) if rule.type == "path" and refused is None else value
        row = {"name": f"{name}.{setting}",
               "type": "list" if rule.type == "list" else rule.type,
               "default": base[setting], "doc": rule.doc,
               "label": f"{name}: {rule.label}", "line": rule.doc, "group": name,
               "unit": rule.unit, "values": list(rule.values) if rule.values else None,
               "items": "str" if rule.type == "list" else None,
               "value": shown, "source": "file" if setting in held else "default",
               "refused": refused, "warning": None}
        if refused_name is not None:
            row["clear_only"] = True
        out.append(row)
    if refused_name is None:
        try:
            kind = build(name, held, env=env, file=file)
        except ConfigError:
            kind = None
        if kind is not None and kind.both:
            for row in out:
                if row["name"] in (f"{name}.backup", f"{name}.backed_up_elsewhere"):
                    row["warning"] = ("this kind holds a backup command and "
                                      "backed_up_elsewhere = true; the command is not run. "
                                      "Unset one of them.")
        if held.get("export") is True:
            for row in out:
                if row["name"] == f"{name}.export":
                    row["warning"] = NOTHING_EXPORTS + "."
    return out


__all__ = ["MODULE", "FILE", "NAME_RULE", "RESERVED", "SHIPPED", "SETTINGS", "MEDIA_LINE",
           "GIT_REFUSED", "NOTHING_EXPORTS", "Setting", "KindSettings", "TABLE", "Table",
           "defaults", "path", "expand", "raw", "read", "build", "get", "name_problem",
           "checked", "root_clash", "notes_root", "clashes", "typed"]
