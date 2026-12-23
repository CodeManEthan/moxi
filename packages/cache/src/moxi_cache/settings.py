"""cache's config, read through `moxi.config` at each use.

Keys: `claude.ttl_s`, Claude's lifetime when no request read names a cache tier;
`lifetime`, the user's own `[[lifetime]]` rows (see `table`); `watch.tick_s`, the watcher's
tick; `segment.warn_before_s`, where the status line segment turns from warm to near; and
`timer.subscriber`, the user's own `[[timer.subscriber]]` tables (see `timer`).

`timer.subscriber` names programs the watcher starts by itself, so any change of it is the
operator's: `subscriber_changed`, the announcement's `CONFIG_FENCE`, says so, and `moxi
config` asks the operator's approval of one an agent makes.

The watcher writes `segment.warn_before_s` and three times `watch.tick_s` into every clock
record (`records`), so the segment and doctor's watcher line read them from the
record, not from here.
"""

from __future__ import annotations

from moxi.config import Schema, Settings, load

MODULE = "cache"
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


def default(key: str):
    """A key's declared default, for a reader that shows status while the file is in error."""
    return schema().keys[key].default


def subscriber_changed(now: Settings, after: Settings) -> str | None:
    """What a change of cache's config from the settings `now` to `after` does that only
    the person at the keyboard may: any change of `timer.subscriber`, whose `run` the
    watcher starts. None when it leaves that key as it was. The announcement's
    `CONFIG_FENCE` names this."""
    from .timer import CONFIG_KEY

    if now[CONFIG_KEY] == after[CONFIG_KEY]:
        return None
    return f"Changing `{CONFIG_KEY}`, which starts programs on a schedule,"
