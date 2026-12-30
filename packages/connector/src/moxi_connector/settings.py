"""The connector's config, read through `moxi.config`.

The schema is `settings.toml` beside this file, governing `CONFIG/connector/config.toml`.
`check(text)` is the module's whole loader over a config text, the announcement's
`CONFIG_CHECK`: the schema's check, then the rules the schema can't say, so `moxi config
set` never writes a file the connector would refuse:

- `public_url` is empty, or `https://` with a DNS name and no path (`origin.parse`);
- `port` is a port, 1 to 65535;
- each entry of `callbacks.claude`, `callbacks.chatgpt`, `callbacks.gemini`,
  `callbacks.grok` and `redirect_uris` is a callback entry (`callbacks.entry_problem`):
  an absolute `https://` URL with a DNS host, no userinfo and no fragment, exact or
  ending in `/*`;
- `refresh_days` is at least 1;
- each of `tools.withheld` is a tool name: not empty, no whitespace;
- `facilitate.reminder` holds at most `facilitate.REMINDER_MAX_CHARS` characters once
  scrubbed (`facilitate.reminder_problem`).

`enabled`, `facilitate.reminder`, `startup.instructions.enabled` and
`startup.instructions.directory` are read at each use; the daemon reads
`facilitate.reminder` through its one live reader (`reader`). `port`, the callback lists,
`refresh_days` and `tools.withheld` are read once, at the process's start. `public_url` is read with every read
of the origin (`origin.read`).
"""

from __future__ import annotations

from moxi import config
from moxi.config import ConfigError, Schema

from . import callbacks, facilitate, origin

MODULE = "connector"
SCHEMA_RESOURCE = "settings.toml"

_schema: Schema | None = None


def schema() -> Schema:
    """The module's schema, parsed once per process."""
    global _schema
    if _schema is None:
        _schema = Schema.from_resource(__package__, SCHEMA_RESOURCE)
    return _schema


def load() -> config.Settings:
    """The module's settings as the config file gives them now."""
    return config.load(MODULE, schema())


def reader(*, report=None) -> config.Config:
    """The live reader of the module's settings a running process keeps: `start()` once,
    then each read gives the file as it is now, or the last good settings while it is in
    error, `report(exc)` told once per change of the file."""
    return config.Config(MODULE, schema(), report=report)


def enabled() -> bool:
    """The daemon's switch, read now."""
    return bool(load()["enabled"])


def instructions_enabled() -> bool:
    """Whether layered startup instructions are enabled, read now."""
    return bool(load()["startup.instructions.enabled"])


def check(text: str) -> None:
    """Refuse config text `text` that the schema passes and the connector would not take."""
    settings = config.check_text(MODULE, schema(), text)
    public_url = settings["public_url"]
    if public_url:
        try:
            origin.parse(public_url)
        except origin.BadOrigin as exc:
            raise ConfigError(None, "public_url", str(exc),
                              "set https://<name> or https://<name>:<port>, with no "
                              "path, or leave it empty to use tunnel's address") from None
    port = settings["port"]
    if not 0 < port < 65536:
        raise ConfigError(None, "port", f"{port} is not a port", "set a port from 1 to 65535")
    for key in callbacks.KEYS.values():
        for uri in settings[key]:
            problem = callbacks.entry_problem(uri)
            if problem is not None:
                raise ConfigError(None, key, f"{uri!r} {problem}", callbacks.FORMS)
    if settings["refresh_days"] < 1:
        raise ConfigError(None, "refresh_days", "a sign-in must last at least a day",
                          "set 1 or more")
    for name in settings["tools.withheld"]:
        if not name or any(ch.isspace() for ch in name):
            raise ConfigError(None, "tools.withheld", f"{name!r} is not a tool name",
                              "list tool names as moxi connector status shows them")
    problem = facilitate.reminder_problem(settings[facilitate.REMINDER_KEY])
    if problem is not None:
        raise ConfigError(None, facilitate.REMINDER_KEY, problem,
                          f"shorten it to {facilitate.REMINDER_MAX_CHARS:,} characters or "
                          "fewer, or empty it to use the shipped reminder")


__all__ = ["MODULE", "check", "enabled", "instructions_enabled", "load", "reader", "schema"]
