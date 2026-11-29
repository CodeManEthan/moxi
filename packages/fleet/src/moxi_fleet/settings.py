"""fleet's config: its schema and the check that holds a config file to it.

`check(text)` is the announcement's `CONFIG_CHECK`: the schema's reader over the text,
then `refusal`, so `moxi config set` never writes a `launcher_owner` the start text can't
hold. `owner(env)` reads the setting at its use; a file edited by hand past the check
reads as empty, so a bad value costs the lead's start row nothing but the name.
"""

from __future__ import annotations

import os
from collections.abc import Mapping

from moxi import config

from .role import OWNER_MAX_CHARS

MODULE = "fleet"
SCHEMA_FILE = os.path.join(os.path.dirname(__file__), "settings.toml")
OWNER = "launcher_owner"

_schema: list = []


def schema() -> config.Schema:
    """The module's schema, read once per process from the file beside this module."""
    if not _schema:
        _schema.append(config.Schema.from_path(SCHEMA_FILE))
    return _schema[0]


def check(text: str) -> None:
    """The whole check of a config file's text. Raises `moxi.config.ConfigError`."""
    settings = config.check_text(MODULE, schema(), text)
    problem = refusal(settings)
    if problem is not None:
        raise problem


def refusal(settings: config.Settings) -> config.ConfigError | None:
    """The error for a `launcher_owner` longer than `OWNER_MAX_CHARS` or on more than
    one line, or None."""
    value = str(settings[OWNER]).strip()
    if "\n" in value or "\r" in value:
        return config.ConfigError(settings.file, OWNER, "holds a line break",
                                  "set it to one line")
    if len(value) > OWNER_MAX_CHARS:
        return config.ConfigError(settings.file, OWNER,
                                  f"is {len(value)} characters long",
                                  f"set it to at most {OWNER_MAX_CHARS} characters")
    return None


def owner(env: Mapping[str, str] | None = None) -> str:
    """The `launcher_owner` setting now, trimmed; empty when it is unset, or when the
    config file can't be read or breaks the check."""
    try:
        settings = config.load(MODULE, schema(), env=env)
    except config.ConfigError:
        return ""
    if refusal(settings) is not None:
        return ""
    return str(settings[OWNER]).strip()


__all__ = ["MODULE", "OWNER", "check", "owner", "refusal", "schema"]
