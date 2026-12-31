"""memory's config and its places on disk.

The schema is `settings.toml` beside this file, the file it governs is
`CONFIG/memory/config.toml`, and every key is read at its use: `read()` loads the file
again whenever it changed, so an edit takes effect at the next read.

`check_text(text)` is the module's whole loader over a config text, the announcement's
`CONFIG_CHECK`: the schema's check, then the rules the schema can't say. `harnesses`
names only harnesses memory reads, `index.tail_chars` is at least 1, `redact.sets`
and `export.sets` each name at least one set, `export.dirs` maps each project folder to
an export folder, both absolute or starting with `~`, each item of the lists in
`PATH_LISTS` is absolute or starts with `~`, the counts in `FLOORS` are at least their
floor, and the chat recall's counts lie in their ranges (`RANGES`).
`weigh.glue` is the optional replacement for the packaged English glue list.

memory reads no environment variable of its own. Its folders move with the core's root
variables like every module's (`moxi.paths.Layout`): `state_dir()` holds the session table,
the writer lock and the rebuild lock; `cache_dir()` holds the index generations, in its
`index` folder, which can be deleted and rebuilt from the transcripts; `data_dir()` holds
the memory snapshots, in its `snapshots` folder (`moxi_memory.snapshot`).

Standard library and `moxi.config` only at import.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from moxi.config import ConfigError, Schema

MODULE = "memory"
SCHEMA_RESOURCE = "settings.toml"

#: The harnesses memory can index, by sessions' names for them.
HARNESSES = (
    "antigravity",
    "chat",
    "claude",
    "codex",
    "copilot",
    "grok",
    "muse",
    "opencode",
    "pi",
)
#: The least each of these counts may be.
FLOORS = {
    "recall.max_points": 1,
    "recall.prefetch_hits": 0,
    "snapshot.marker_min_words": 1,
    "snapshot.near_hours": 1,
    "snapshot.review_days": 1,
    "snapshot.review_shown": 1,
}
#: The list keys whose every item is a path: absolute, or starting with `~`.
PATH_LISTS = ("snapshot.marker_files", "snapshot.notes_dirs", "snapshot.repo_dirs")

#: The inclusive range each bounded setting may take.
RANGES = {"prompt_note.wait_ms": (100, 1500),
          "recall.chat.running_max": (1, 5),
          "recall.chat.drop_after_s": (60, 86400)}

_schema: Schema | None = None


def schema() -> Schema:
    """The module's schema, parsed once per process."""
    global _schema
    if _schema is None:
        _schema = Schema.from_resource(__package__, SCHEMA_RESOURCE)
    return _schema


def read(env: Mapping[str, str] | None = None):
    """memory's settings as they stand (`moxi.config.Settings`). Raises `ConfigError`,
    also for a value the schema lets through but memory can't use."""
    from moxi import config

    settings = config.load(MODULE, schema(), env=env)
    _check(settings, settings.file)
    return settings


def check_text(text: str) -> None:
    """The module's whole loader over config text `text`. Raises `ConfigError` when it
    refuses."""
    from moxi import config

    _check(config.check_text(MODULE, schema(), text), None)


def _check(settings, file) -> None:
    unknown = [h for h in settings["harnesses"] if h not in HARNESSES]
    if unknown:
        raise ConfigError(file, "harnesses", f"names {', '.join(map(repr, unknown))}, "
                                             "which memory doesn't read",
                          f"use any of {', '.join(HARNESSES)}")
    if settings["index.tail_chars"] < 1:
        raise ConfigError(file, "index.tail_chars",
                          f"is {settings['index.tail_chars']}, below 1",
                          "give the number of characters to keep, such as 1000")
    sets = settings["redact.sets"]
    if not sets or any(not s.strip() for s in sets):
        raise ConfigError(file, "redact.sets", "names no set, or an empty one",
                          "name at least one secrets set, such as credentials")
    sets = settings["export.sets"]
    if not sets or any(not s.strip() for s in sets):
        raise ConfigError(file, "export.sets", "names no set, or an empty one",
                          "name at least one secrets set, such as credentials")
    for root, out_dir in settings["export.dirs"].items():
        for what in (root, out_dir):
            if not _absolute(what):
                raise ConfigError(file, "export.dirs",
                                  f"entry {root!r} names {what!r}, which is not an "
                                  "absolute folder",
                                  "give each project folder and export folder as an "
                                  "absolute path, or one starting with ~")
    for key in PATH_LISTS:
        for what in settings[key]:
            if not _absolute(what):
                raise ConfigError(file, key, f"names {what!r}, which is not an absolute path",
                                  "give each as an absolute path, or one starting with ~")
    for key, floor in FLOORS.items():
        if settings[key] < floor:
            raise ConfigError(file, key, f"is {settings[key]}, below {floor}",
                              f"give a whole number of {floor} or more")
    for key, (low, high) in RANGES.items():
        if not low <= settings[key] <= high:
            raise ConfigError(file, key, f"is {settings[key]}, outside {low} to {high}",
                              f"give a whole number from {low} to {high}")
    share = settings["snapshot.flag_share"]
    if not 0 < share <= 1:
        raise ConfigError(file, "snapshot.flag_share", f"is {share}, outside 0 to 1",
                          "give a share above 0 and at most 1, such as 0.5")


def _absolute(text: str) -> bool:
    import os

    return bool(text.strip()) and (text.startswith("~") or os.path.isabs(text))


def layout():
    """memory's `moxi.paths.Layout`."""
    from moxi.paths import Layout

    return Layout(MODULE)


def state_dir(env: Mapping[str, str] | None = None) -> Path:
    """memory's state directory: the session table and the locks."""
    return layout().state_dir(env)


def data_dir(env: Mapping[str, str] | None = None) -> Path:
    """memory's data directory: the memory snapshots, in its `snapshots` folder."""
    return layout().data_dir(env)


def cache_dir(env: Mapping[str, str] | None = None) -> Path:
    """memory's cache directory: the index generations and their pointer, in its `index`
    folder."""
    return layout().cache_dir(env)


__all__ = ["MODULE", "HARNESSES", "FLOORS", "PATH_LISTS", "RANGES", "schema", "read",
           "check_text", "layout", "state_dir", "cache_dir", "data_dir"]
