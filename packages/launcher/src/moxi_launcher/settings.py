"""The launcher's config, read through `moxi.config` at each use.

The keys, all read at the point of use, part 1's first: `ready.wait_s` (how long a launch waits for the
session to be ready), `first.wait_s` (how long it waits for the first turn to start),
`startup.wait_s`, `startup.trust_dialog`, `startup.dev_channels_dialog` and
`startup.bypass_warning` (the startup screens a slot launch may get past, which need slots), `runs.keep_days` (how long a
launch's run files are kept), and `name.template` and `name.templates` (the templates a
launch's session name is made from, `names`). Seats and project presets are a file of their own,
`presets.toml`, not keys here.

`check(text)` is the announcement's `CONFIG_CHECK`: the schema's reader over the text,
then the rules the schema can't say: that neither relaunch environment list holds
`MOXI_USAGE_STATE_HOME`, that each `declare.names` pattern is one `name_patterns`
reads, and that `allow.enabled`, `allow.agents` and `allow.door` change in an agent's
process only by a change the user approved (`allow.check_change`, exit 3; the file as it
stands is compared, a missing or unreadable one read as the shipped values, and the
process is read only when one of the three differs). `moxi config set` runs it before it
writes. `allow.wait_hours`, 1 to 24, is read as the nearer end when outside.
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
    "MOXI_USAGE_STATE_HOME",  # noqa: MX2 -- usage is optional here
})


def _check_relaunch_env(found: Mapping[str, object], where: object) -> None:
    for key in ("relaunch.pass_env", "relaunch.director_pass_env"):
        for name in FORBIDDEN_RELAUNCH_ENV:
            if name not in found[key]:
                continue
            raise ConfigError(where, key, f"contains {name}, which would split "
                              "usage's canonical store",
                              f"remove {name} from {key}")


def check(text: str) -> None:
    """The whole check of a config file's text: the schema, the relaunch environment's
    canonical-store fence, the `declare.names` patterns and the allow list's keys. Raises
    `moxi.config.ConfigError`."""
    found = check_text(MODULE, schema(), text)
    _check_relaunch_env(found, found.file)
    names_problem(found)
    from . import allow

    allow.check_change(found, found.file)


def current() -> Settings:
    """The settings now. Raises `moxi.config.ConfigError` on a file that cannot be read."""
    found = load(MODULE, schema())
    _check_relaunch_env(found, found.file)
    return found


def unchecked() -> Settings:
    """The settings now, without `current`'s check of the relaunch environment: what turns
    reads a guard's own switch from, so a guard that reads its switch here is on or off as
    the switch says though a relaunch key is wrong. Raises `moxi.config.ConfigError` on a
    file that cannot be read."""
    return load(MODULE, schema())


def names_problem(settings: Settings) -> None:
    """Raise `moxi.config.ConfigError` for the first `declare.names` pattern that is not
    one `name_patterns` reads."""
    from . import name_patterns

    found = name_patterns.first_problem(settings["declare.names"])
    if found is not None:
        raise ConfigError(settings.file, "declare.names", found,
                          "write each pattern as a name with <lane>, <lane:new> or <n> "
                          "where a part varies")
