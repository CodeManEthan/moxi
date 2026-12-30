"""projects' config, read through `moxi.config` at each use: which projects the chat
apps may read through the connector, and what they may not read in each; the agents
folder, where a new agent's own folder goes (`agents_dir()`); the projects folder,
where a new project's folder goes (`projects_dir()`); and, per project, the packages
its agents aren't told about (`packages.left_out_by_project`).

The schema is `settings.toml` beside this file. `check_text(text)` is the module's whole
loader over a config text, the announcement's `CONFIG_CHECK`: the schema's check, then
the rules the schema can't say (`chat`):

- `chat.read` is a list of strings;
- `chat.blocked` maps a project key to a list of globs, each non-empty, at most
  `GLOB_MAX_CHARS` characters, with no NUL and no backslash, and of a form some path could
  match: no `.` or `..` part, no empty part but a closing `/`, and, once a leading `/`
  anchors it, no first part starting with `~`;
- `chat.unblock` maps a project key to a list of names, each one of `LIFTABLE`, case
  ignored;
- no two keys of `chat.blocked`, or of `chat.unblock`, name one project: keys are matched
  ignoring case, as projects matches them;
- each of `browse.roots` is a non-empty string with no NUL, an absolute path on this
  system or one starting with `~/` (`~\\` too on Windows), or `~` alone;
- `packages.left_out_by_project` maps a project key to a list of package names, each spelled as a
  module name, and no two of its keys name one project.

**`packages.left_out_by_project` is the operator's.** `left_out_changed`, the announcement's
`CONFIG_FENCE`, says so, and `moxi config set` by anyone else becomes a request the
operator answers (`moxi._operator_change`). Two writers here change it without asking,
through `moxi.config`: the page's route, for a request with ui's person mark
(`write_left_out`), and a project's remove, which takes the removed project's entry out
(`clear_left_out`). Each changes one project's entry over the file as it read it, and
tries again when the file changed meanwhile.

Standard library only at import; `moxi.config` is light.
"""

from __future__ import annotations

import os
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from moxi.config import ConfigError, Schema

MODULE = "projects"
SCHEMA_RESOURCE = "settings.toml"

#: A blocked glob's longest length.
GLOB_MAX_CHARS = 200
#: The names blocked in every project that `chat.unblock` may lift in one: the dependency
#: and build-output folders. The connector's file kit keeps the same set
#: (`filekit.LIFTABLE`), and projects' connector tests hold the two equal.
LIFTABLE = frozenset({"node_modules", "__pycache__", "site-packages", "venv", "dist",
                      "build", "target"})

#: The key that holds, per project, the packages its agents aren't told about.
LEFT_OUT_KEY = "packages.left_out_by_project"
#: How often a write of one project's entry reads the file again after it changed under
#: the write.
_WRITE_TRIES = 3

_schema: Schema | None = None


def schema() -> Schema:
    """The module's schema, parsed once per process."""
    global _schema
    if _schema is None:
        _schema = Schema.from_resource(__package__, SCHEMA_RESOURCE)
    return _schema


@dataclass(frozen=True)
class Chat:
    """The chat's keys as they stand: `read`, the keys in order; `blocked` and `unblock`,
    each a key (as written) to its list."""

    read: tuple[str, ...]
    blocked: Mapping[str, tuple[str, ...]]
    unblock: Mapping[str, tuple[str, ...]]


def read() -> Chat:
    """The chat's keys from projects' config now. Raises `moxi.config.ConfigError`."""
    from moxi import config

    return chat(config.load(MODULE, schema()))


def agents_dir() -> str | None:
    """The agents folder `agents_dir` names, read from projects' config now: an absolute
    path, `~` expanded by the core's config; None when it isn't set. Raises
    `moxi.config.ConfigError`, for a relative path among the rest."""
    from moxi import config

    found = config.load(MODULE, schema())["agents_dir"]
    return None if found is None else os.path.normpath(str(found))


def projects_dir() -> str | None:
    """The projects folder `projects_dir` names, read from projects' config now: an
    absolute path, `~` expanded by the core's config; None when it isn't set. Raises
    `moxi.config.ConfigError`, for a relative path among the rest."""
    from moxi import config

    found = config.load(MODULE, schema())["projects_dir"]
    return None if found is None else os.path.normpath(str(found))


def check_text(text: str) -> None:
    """The module's whole loader over config text `text`. Raises `ConfigError` when it
    refuses."""
    from moxi import config

    settings = config.check_text(MODULE, schema(), text)
    chat(settings)
    browse_roots(settings)
    packages_left_out(settings)


def read_browse_roots() -> tuple[str, ...]:
    """`browse.roots` from projects' config now, checked. Raises
    `moxi.config.ConfigError`."""
    from moxi import config

    return browse_roots(config.load(MODULE, schema()))


def browse_roots(settings) -> tuple[str, ...]:
    """`browse.roots` of `settings`, checked by the rule the schema can't say. Raises
    `ConfigError`."""
    import os

    seps = ("/", "\\") if os.name == "nt" else ("/",)
    found = settings["browse.roots"]
    for i, entry in enumerate(found):
        tilde = entry == "~" or entry.startswith(tuple("~" + sep for sep in seps))
        if not entry or "\x00" in entry or not (tilde or os.path.isabs(entry)):
            raise ConfigError(settings.file, "browse.roots",
                              f"item {i + 1} isn't an absolute folder: {entry!r}",
                              "write a whole path, such as /srv/work, or one starting with ~/")
    return tuple(found)


def glob_fault(glob: object) -> str | None:
    """Why the glob `glob` can't be a `chat.blocked` entry, or None when it can."""
    if not isinstance(glob, str):
        return "isn't a string"
    if not glob:
        return "is empty"
    if len(glob) > GLOB_MAX_CHARS:
        return f"is over {GLOB_MAX_CHARS} characters"
    if "\x00" in glob or "\\" in glob:
        return "holds a NUL or a backslash"
    rest = glob[:-1] if glob.endswith("/") else glob
    anchored = rest.startswith("/")
    rest = rest[1:] if anchored else rest
    parts = rest.split("/")
    if any(p == "" for p in parts):
        return "has an empty part, so no path matches it"
    if any(p in (".", "..") for p in parts):
        return "has a . or .. part, so no path matches it"
    if anchored and parts[0].startswith("~"):
        return "starts with ~ once anchored, so no path matches it"
    return None


def _lists(settings, key: str, what: str) -> dict[str, tuple[str, ...]]:
    table = settings[key]
    out: dict[str, tuple[str, ...]] = {}
    seen: dict[str, str] = {}
    for name, items in table.items():
        if not isinstance(items, list) or not all(isinstance(i, str) for i in items):
            raise ConfigError(settings.file, key, f"entry {name!r} isn't a list of strings",
                              f"give each project key a list of {what}")
        folded = name.casefold()
        if folded in seen:
            raise ConfigError(settings.file, key, f"names one project twice, as "
                              f"{seen[folded]!r} and {name!r}",
                              "keys are matched ignoring case; keep one of them")
        seen[folded] = name
        out[name] = tuple(items)
    return out


def chat(settings) -> Chat:
    """The chat's keys of `settings`, checked by the rules the schema can't say. Raises
    `ConfigError`."""
    keys = settings["chat.read"]
    blocked = _lists(settings, "chat.blocked", "globs")
    for name, globs in blocked.items():
        for i, glob in enumerate(globs):
            fault = glob_fault(glob)
            if fault is not None:
                raise ConfigError(settings.file, "chat.blocked",
                                  f"{name!r} item {i + 1} {fault}",
                                  "write a glob such as data/, /build or *.sqlite")
    unblock = _lists(settings, "chat.unblock", "folder names")
    for name, items in unblock.items():
        for i, item in enumerate(items):
            if item.casefold() not in LIFTABLE:
                raise ConfigError(settings.file, "chat.unblock",
                                  f"{name!r} item {i + 1} is {item!r}, which can't be "
                                  "lifted", "name one of " + ", ".join(sorted(LIFTABLE)))
    return Chat(tuple(keys), blocked, unblock)


def packages_left_out(settings) -> dict[str, tuple[str, ...]]:
    """`packages.left_out_by_project` of `settings`, each project key (as written) to its package
    names, checked by the rules the schema can't say. Raises `ConfigError`."""
    from moxi import names

    found = _lists(settings, LEFT_OUT_KEY, "package names")
    for name, items in found.items():
        for i, item in enumerate(items):
            if not names.is_module_name(item):
                raise ConfigError(settings.file, LEFT_OUT_KEY,
                                  f"{name!r} item {i + 1} is {item!r}, which no package "
                                  "is named", "name each package as `moxi modules` "
                                              "lists it, such as machines")
    return found


def read_packages_left_out() -> dict[str, tuple[str, ...]]:
    """`packages.left_out_by_project` from projects' config now, checked. Raises
    `moxi.config.ConfigError`."""
    from moxi import config

    return packages_left_out(config.load(MODULE, schema()))


def left_out_of(table: Mapping[str, tuple[str, ...]], key: str) -> tuple[str, ...]:
    """The package names `table` (a checked `packages.left_out_by_project`) holds for project `key`,
    matched ignoring case as projects matches keys, each once and in the order written;
    empty when it holds none."""
    wanted = key.casefold()
    for name, items in table.items():
        if name.casefold() == wanted:
            return tuple(dict.fromkeys(items))
    return ()


def left_out_changed(now, after) -> str | None:
    """What a change of projects' config from the settings `now` to `after` does that
    only the person at the keyboard may: any change of `packages.left_out_by_project`. None when it
    leaves that key as it was. The announcement's `CONFIG_FENCE` names this."""
    if now[LEFT_OUT_KEY] == after[LEFT_OUT_KEY]:
        return None
    return (f"Changing `{LEFT_OUT_KEY}`, which packages a project's agents are told "
            "about,")


def write_left_out(key: str, names: Iterable[str], *, by: str) -> bool:
    """Make `names` the packages project `key`'s agents aren't told about, in projects'
    config: the one entry for `key` (matched ignoring case, written as `key` is given),
    each name once; no names leaves no entry. Every other project's entry stays as it
    is. Whether the file changed: an entry that already holds those names writes
    nothing, and makes no file. `by` names who makes the change in the core's settings
    history. It asks nobody: the caller has settled that the change is the operator's.
    Raises `moxi.config.ConfigError`, for a name no package is named and for a file that
    can't be read or stayed locked among the rest."""
    from moxi import config

    wanted = list(dict.fromkeys(names))
    refused: ConfigError | None = None
    for _ in range(_WRITE_TRIES):
        text, stamp = config.draft_text(MODULE, [])
        held = packages_left_out(config.check_text(MODULE, schema(), text))
        table = {name: list(items) for name, items in held.items()
                 if name.casefold() != key.casefold()}
        if wanted:
            table[key] = wanted
        if table == {name: list(items) for name, items in held.items()}:
            return False
        try:
            config.set_many(MODULE, [(LEFT_OUT_KEY, table)], by=by, base=stamp)
        except config.ConfigChanged as exc:
            refused = exc
            continue
        return True
    assert refused is not None
    raise refused


def clear_left_out(key: str, *, by: str) -> bool:
    """Take project `key`'s entry out of `packages.left_out_by_project`, as `write_left_out` with
    no names: whether there was one. Raises `moxi.config.ConfigError`."""
    return write_left_out(key, (), by=by)


def clear_command(key: str) -> str:
    """The command the operator runs to take project `key`'s entry out of
    `packages.left_out_by_project` by hand: a `moxi config set` of the table without it, as one
    line for this system's shell, or the check of the file when the table can't be read
    now. Never raises."""
    from moxi import terminal

    try:
        held = read_packages_left_out()
    except ConfigError:
        return (f"moxi config {MODULE} check, then take {key} out of {LEFT_OUT_KEY} in "
                "the file it names")
    rest = ", ".join(f"{_toml_text(name)} = [{', '.join(map(_toml_text, items))}]"
                     for name, items in held.items() if name.casefold() != key.casefold())
    return terminal.pasted_line(["moxi", "config", "set", MODULE, LEFT_OUT_KEY,
                                 "{" + rest + "}"])


def _toml_text(text: str) -> str:
    """`text` as a TOML basic string."""
    import json

    return json.dumps(text, ensure_ascii=False)


__all__ = ["Chat", "GLOB_MAX_CHARS", "LEFT_OUT_KEY", "LIFTABLE", "MODULE", "agents_dir",
           "browse_roots", "chat", "check_text", "clear_command", "clear_left_out",
           "glob_fault", "left_out_changed", "left_out_of", "packages_left_out", "projects_dir",
           "read", "read_browse_roots", "read_packages_left_out", "schema", "write_left_out"]
