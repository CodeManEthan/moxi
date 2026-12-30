"""directories' own config keys, read through `moxi.config` at each use.

The schema is `settings.toml` beside this file: the two backup switches and the two
archive waits. The kinds themselves are a table of their own, in `kinds.toml` (see
`kinds`).
"""

from __future__ import annotations

from moxi.config import Schema

MODULE = "directories"
SCHEMA_RESOURCE = "settings.toml"

_schema: Schema | None = None


def schema() -> Schema:
    """The module's schema, parsed once per process."""
    global _schema
    if _schema is None:
        _schema = Schema.from_resource(__package__, SCHEMA_RESOURCE)
    return _schema


def read():
    """The module's settings as they stand. Raises `moxi.config.ConfigError`."""
    from moxi import config

    return config.load(MODULE, schema())
