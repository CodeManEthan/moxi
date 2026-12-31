"""Voice's own config keys, read through `moxi.config` at each use."""

from __future__ import annotations

from functools import cache

from moxi import config

MODULE = "voice"


@cache
def schema() -> config.Schema:
    """The module's schema, parsed once per process."""
    return config.Schema.from_resource("moxi_voice", "settings.toml")


def current() -> config.Settings:
    """The module's settings as they stand. Raises `moxi.config.ConfigError`."""
    return config.load(MODULE, schema())
