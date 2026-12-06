"""machines' config: its schema, the check that holds a config file to it, and the read.

`check_text(text)` is the announcement's `CONFIG_CHECK`: the schema's reader over the
text, then each machine's table (`moxi_machines.record`), so `moxi config set` and every
write of `moxi machines` never leave a record that doesn't read. `read(env)` reads the
record at its use, and `watch(env)` the watch's settings.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass

from moxi import config

from . import record

MODULE = "machines"
SCHEMA_FILE = os.path.join(os.path.dirname(__file__), "settings.toml")
#: The record's key: a table of machine tables.
KEY = "machines"
#: The bounds of `watch.notice_after_failures`; a value outside is read as the nearer end.
FAILURES_MIN, FAILURES_MAX = 1, 20

_schema: list = []


def schema() -> config.Schema:
    """The module's schema, read once per process from the file beside this module."""
    if not _schema:
        _schema.append(config.Schema.from_path(SCHEMA_FILE))
    return _schema[0]


def check_text(text: str) -> None:
    """The whole check of a config file's text. Raises `moxi.config.ConfigError`."""
    settings = config.check_text(MODULE, schema(), text)
    record.machines(None, settings[KEY])


def table(env: Mapping[str, str] | None = None) -> dict:
    """The record's table as the config file gives it, each machine's table holding only
    the keys the file sets. Raises `record.RecordError`."""
    try:
        settings = config.load(MODULE, schema(), env=env)
    except config.ConfigError as exc:
        raise record.RecordError(exc.file, exc.key, exc.problem, exc.fix) from exc
    value = settings[KEY]
    record.machines(settings.file, value)
    return {name: dict(machine) for name, machine in value.items()}


def read(env: Mapping[str, str] | None = None) -> list[record.Machine]:
    """Every machine of the record, in its order. Raises `record.RecordError`."""
    try:
        settings = config.load(MODULE, schema(), env=env)
    except config.ConfigError as exc:
        raise record.RecordError(exc.file, exc.key, exc.problem, exc.fix) from exc
    return record.machines(settings.file, settings[KEY])


@dataclass(frozen=True)
class Watch:
    """The watch's settings: its switch, the roles whose machines it asks, and how many
    passes in a row a machine must fail before it is told."""

    enabled: bool
    roles: tuple[str, ...]
    notice_after_failures: int


def watch(env: Mapping[str, str] | None = None) -> Watch:
    """The watch's settings. Raises `record.RecordError` when the file can't be read."""
    try:
        settings = config.load(MODULE, schema(), env=env)
    except config.ConfigError as exc:
        raise record.RecordError(exc.file, exc.key, exc.problem, exc.fix) from exc
    failures = int(settings["watch.notice_after_failures"])
    return Watch(enabled=bool(settings["watch.enabled"]),
                 roles=tuple(dict.fromkeys(settings["watch.roles"])),
                 notice_after_failures=min(FAILURES_MAX, max(FAILURES_MIN, failures)))


def path(env: Mapping[str, str] | None = None) -> str:
    """The config file the record lives in."""
    from moxi import paths

    return str(paths.Layout(MODULE).config_file(env))


__all__ = ["FAILURES_MAX", "FAILURES_MIN", "KEY", "MODULE", "SCHEMA_FILE", "Watch",
           "check_text", "path", "read", "schema", "table", "watch"]
