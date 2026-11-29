"""machines' config: its schema and the check that holds a config file to it.

`check_text(text)` is the announcement's `CONFIG_CHECK`: the schema's reader over the
text, so `moxi config set` never writes a file the schema refuses.
"""

from __future__ import annotations

import os

from moxi import config

MODULE = "machines"
SCHEMA_FILE = os.path.join(os.path.dirname(__file__), "settings.toml")
#: The one key: the record, a table of machine tables.
KEY = "machines"

_schema: list = []


def schema() -> config.Schema:
    """The module's schema, read once per process from the file beside this module."""
    if not _schema:
        _schema.append(config.Schema.from_path(SCHEMA_FILE))
    return _schema[0]


def check_text(text: str) -> None:
    """The whole check of a config file's text. Raises `moxi.config.ConfigError`."""
    config.check_text(MODULE, schema(), text)


__all__ = ["MODULE", "KEY", "SCHEMA_FILE", "schema", "check_text"]
