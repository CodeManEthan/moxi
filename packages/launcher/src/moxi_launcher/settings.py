"""The launcher's config, read through `moxi.config` at each use.

The keys, all read at the point of use, part 1's first: `ready.wait_s` (how long a launch waits for the
session to be ready), `first.wait_s` (how long it waits for the first turn to start),
`startup.wait_s`, `startup.trust_dialog`, `startup.dev_channels_dialog` and
`startup.bypass_warning` (the startup screens a slot launch may get past, which need slots), `runs.keep_days` (how long a
launch's run files are kept), and `name.template` and `name.templates` (the templates a
launch's session name is made from, `names`). Seats and project presets are a file of their own,
`presets.toml`, not keys here.
"""

from __future__ import annotations

from collections.abc import Mapping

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


FORBIDDEN_RELAUNCH_ENV = frozenset({
    "CLAUDE_CONFIG_DIR",
    "MOXI_USAGE_STATE_HOME",  # noqa: MX2 -- usage is optional here
})


def _check_relaunch_env(found: Mapping[str, object], where: object) -> None:
    for key in ("relaunch.pass_env", "relaunch.director_pass_env"):
        for name in FORBIDDEN_RELAUNCH_ENV:
            if name not in found[key]:
                continue
            why = ("would override the launch row's recorded account"
                   if name == "CLAUDE_CONFIG_DIR"
                   else "would split usage's canonical store")
            raise ConfigError(where, key, f"contains {name}, which {why}",
                              f"remove {name} from {key}")


def check(text: str) -> None:
    """Check the schema and the relaunch environment's canonical-store fence."""
    found = check_text(MODULE, schema(), text)
    _check_relaunch_env(found, found.file)


def current() -> Settings:
    """The settings now. Raises `moxi.config.ConfigError` on a file that cannot be read."""
    found = load(MODULE, schema())
    _check_relaunch_env(found, found.file)
    return found
