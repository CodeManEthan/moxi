"""Audio's settings, read through `moxi.config` at each use."""

from __future__ import annotations

from functools import cache

from moxi import config


@cache
def schema() -> config.Schema:
    """The module's schema, parsed once per process."""
    return config.Schema.from_resource("moxi_audio", "settings.toml")


def current() -> config.Settings:
    """The settings now. Raises `moxi.config.ConfigError` on a file that cannot be read."""
    return config.load("audio", schema())
