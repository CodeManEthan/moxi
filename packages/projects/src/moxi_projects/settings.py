"""projects' config, read through `moxi.config` at each use: which projects the chat
apps may read through the connector, and what they may not read in each; the agents
folder, where a new agent's own folder goes (`agents_dir()`); and the projects folder,
where a new project's folder goes (`projects_dir()`).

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
  system or one starting with `~/` (`~\\` too on Windows), or `~` alone.

Standard library only at import; `moxi.config` is light.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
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


__all__ = ["Chat", "GLOB_MAX_CHARS", "LIFTABLE", "MODULE", "agents_dir", "browse_roots",
           "chat", "check_text", "glob_fault", "projects_dir", "read", "read_browse_roots",
           "schema"]
