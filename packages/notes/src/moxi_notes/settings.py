"""notes' config, read through `moxi.config` at each use.

The schema is `settings.toml` beside this file. `read()` gives the keys the resolver, the
inbox and the handoffs use as paths: the notes root, the base (the root joined with
`prefix`), the topics, inbox and chat-handoffs folders under the base, and the `exclude` folders,
each with `~` expanded. Every key is read at its use, so an edit takes effect at the next
read.

`check_text(text)` is the module's whole loader over a config text, the announcement's
`CONFIG_CHECK`: the schema's check, then the rules the schema can't say. `prefix` is a
relative folder that stays under the root (no `..`, no drive, not absolute), each
`exclude` entry is an absolute path once `~` is expanded, `types` is a file under the
root, by the same rule as `prefix`, and `export.max_file_mib` is 0 or more.

Standard library only at import; `moxi.config` is light and `pathlib` is imported inside
the calls that build paths.
"""

from __future__ import annotations

import os
import re

from moxi.config import ConfigError, Schema

MODULE = "notes"
SCHEMA_RESOURCE = "settings.toml"
#: The config key that names the secrets sets every notes judge scans with.
SETS = "sets"
#: The config key for the largest file an export takes when its row doesn't say.
EXPORT_MAX_FILE_MIB = "export.max_file_mib"

#: The folder names under the base that hold topics, inbox one-offs and the handoffs the
#: Claude apps file (`moxi_notes.connector.handoff`).
TOPICS = "topics"
INBOX = "inbox"
CHAT_HANDOFFS = "chat-handoffs"

_SEPARATORS = re.compile(r"[\\/]+")

_schema: Schema | None = None


def schema() -> Schema:
    """The module's schema, parsed once per process."""
    global _schema
    if _schema is None:
        _schema = Schema.from_resource(__package__, SCHEMA_RESOURCE)
    return _schema


class Places:
    """The settings as paths. `root`, `base`, `topics`, `inbox` and `chat_handoffs` are
    `Path`s;
    `exclude` is a tuple of absolute path strings; `settings` is the `Settings` read."""

    __slots__ = ("settings", "root", "base", "topics", "inbox", "chat_handoffs",
                 "exclude")

    def __init__(self, settings):
        from pathlib import Path

        self.settings = settings
        self.root = Path(os.path.normpath(settings["root"]))
        parts = prefix_parts(settings["prefix"], settings.file)
        self.base = self.root.joinpath(*parts)
        self.topics = self.base / TOPICS
        self.inbox = self.base / INBOX
        self.chat_handoffs = self.base / CHAT_HANDOFFS
        self.exclude = exclude_paths(settings["exclude"], settings.file)

    def __repr__(self) -> str:
        return f"Places(root={str(self.root)!r}, base={str(self.base)!r})"


def read() -> Places:
    """notes' settings as they stand, as paths. Raises `moxi.config.ConfigError`."""
    from moxi import config

    return Places(config.load(MODULE, schema()))


def check_text(text: str) -> None:
    """The module's whole loader over config text `text`. Raises `ConfigError` when it
    refuses."""
    from moxi import config

    settings = config.check_text(MODULE, schema(), text)
    prefix_parts(settings["prefix"], None)
    exclude_paths(settings["exclude"], None)
    types_file(settings["types"], None)
    sets_names(settings[SETS], None, known=_secrets_sets())
    export_max_file_mib(settings[EXPORT_MAX_FILE_MIB], None)


def export_max_file_mib(value, file) -> int:
    """`value`, the `export.max_file_mib` key, or `ConfigError`: 0, for no limit of the
    export's own, or a whole number of MiB above it."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ConfigError(file, EXPORT_MAX_FILE_MIB, f"is {value!r}",
                          "give a whole number of MiB, or 0 for no limit")
    return value


def sets_names(value, file, *, known) -> tuple[str, ...]:
    """`value`, the `sets` key, as a tuple, or `ConfigError`: at least one set, each
    named once, and, when `known` is not None, only a set secrets has."""
    if not value:
        raise ConfigError(file, SETS, "names no set",
                          'name at least one secrets set, such as ["credentials"]')
    for name in value:
        if not name or value.count(name) > 1:
            raise ConfigError(file, SETS, f"names {name!r} " + (
                "more than once" if name else "as a set"), "name each set once")
    unknown = [name for name in value if known is not None and name not in known]
    if unknown:
        raise ConfigError(file, SETS, f"names {', '.join(map(repr, unknown))}, which "
                          "secrets doesn't have", f"name sets of {', '.join(known)}")
    return tuple(value)


def _secrets_sets() -> tuple[str, ...] | None:
    """secrets' set names, or None when secrets can't be loaded."""
    try:
        import moxi_secrets
    except Exception:  # noqa: BLE001 - the scan itself refuses when secrets can't run
        return None
    return tuple(moxi_secrets.SETS)


def prefix_parts(prefix: str, file) -> tuple[str, ...]:
    """`prefix` as folder names under the root, or `ConfigError`."""
    if not prefix:
        return ()
    if os.path.isabs(prefix) or prefix[:1] in ("/", "\\") or re.match(r"^[A-Za-z]:", prefix):
        raise ConfigError(file, "prefix", f"is the absolute path {prefix!r}",
                          "give a folder name under the root, such as work")
    parts = tuple(p for p in _SEPARATORS.split(prefix) if p not in ("", "."))
    if ".." in parts:
        raise ConfigError(file, "prefix", f"{prefix!r} climbs out of the root with ..",
                          "give a folder name under the root, such as work")
    return parts


def types_file(types: str, file) -> str:
    """`types`, the document types file's path under the root, or `ConfigError`."""
    fix = "give a file name under the root, such as doc-types.toml"
    if not types.strip():
        raise ConfigError(file, "types", "is empty", fix)
    if os.path.isabs(types) or types[:1] in ("/", "\\", "~") or re.match(r"^[A-Za-z]:", types):
        raise ConfigError(file, "types", f"is the absolute path {types!r}", fix)
    if ".." in _SEPARATORS.split(types):
        raise ConfigError(file, "types", f"{types!r} climbs out of the root with ..", fix)
    return types


def exclude_paths(entries, file) -> tuple[str, ...]:
    """Each `exclude` entry with `~` expanded and normalized, or `ConfigError`."""
    out = []
    for i, entry in enumerate(entries):
        expanded = os.path.expanduser(entry)
        if not entry or not os.path.isabs(expanded):
            raise ConfigError(file, "exclude", f"item {i + 1} is the relative path "
                                               f"{entry!r}",
                              "give an absolute path, or one starting with ~")
        out.append(os.path.normpath(expanded))
    return tuple(out)


__all__ = ["MODULE", "SETS", "EXPORT_MAX_FILE_MIB", "TOPICS", "INBOX", "CHAT_HANDOFFS",
           "Places", "schema", "read", "check_text", "sets_names", "export_max_file_mib"]
