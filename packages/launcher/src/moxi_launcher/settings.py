"""The launcher's config, read through `moxi.config` at each use.

The keys, all read at the point of use, part 1's first: `ready.wait_s` (how long a launch waits for the
session to be ready), `first.wait_s` (how long it waits for the first turn to start),
`startup.wait_s`, `startup.trust_dialog`, `startup.dev_channels_dialog` and
`startup.bypass_warning` (the startup screens a slot launch may get past, which need slots), `runs.keep_days` (how long a
launch's run files are kept), and `name.template` and `name.templates` (the templates a
launch's session name is made from, `names`). Seats and project presets are a file of their own,
`presets.toml`, not keys here.

`check(text)` is the announcement's `CONFIG_CHECK`: the schema's reader over the text,
then the one rule the schema can't say, that each `declare.names` pattern is one
`name_patterns` reads. `moxi config set` runs it before it writes.
"""

from __future__ import annotations

from moxi.config import ConfigError, Schema, Settings, check_text, load

MODULE = "launcher"
SCHEMA_RESOURCE = "settings.toml"

_schema: Schema | None = None


def schema() -> Schema:
    """The module's schema, parsed once per process."""
    global _schema
    if _schema is None:
        _schema = Schema.from_resource(__package__, SCHEMA_RESOURCE)
    return _schema


def current() -> Settings:
    """The settings now. Raises `moxi.config.ConfigError` on a file that cannot be read."""
    return load(MODULE, schema())


def check(text: str) -> None:
    """The whole check of a config file's text. Raises `moxi.config.ConfigError`."""
    names_problem(check_text(MODULE, schema(), text))


def names_problem(settings: Settings) -> None:
    """Raise `moxi.config.ConfigError` for the first `declare.names` pattern that is not
    one `name_patterns` reads."""
    from . import name_patterns

    found = name_patterns.first_problem(settings["declare.names"])
    if found is not None:
        raise ConfigError(settings.file, "declare.names", found,
                          "write each pattern as a name with <lane>, <lane:new> or <n> "
                          "where a part varies")
