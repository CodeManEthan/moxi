"""Audio's settings, read through `moxi.config` at each use.

Keys: `play.enabled`, whether `moxi audio play` plays at all; `play.longest_s`, the
longest sound an agent may play; `play.quiet_between`, the quiet hours.

An agent's change of these is asked of the person (`person_only`, the announcement's
`CONFIG_FENCE`) where it would let more sound through: turning `play.enabled` on, raising
`play.longest_s`, and any change of `play.quiet_between`. `check_text`, the
announcement's `CONFIG_CHECK`, refuses quiet hours that name no hours.
"""

from __future__ import annotations

from functools import cache

from moxi import config

MODULE = "audio"


@cache
def schema() -> config.Schema:
    """The module's schema, parsed once per process."""
    return config.Schema.from_resource("moxi_audio", "settings.toml")


def current() -> config.Settings:
    """The settings now. Raises `moxi.config.ConfigError` on a file that cannot be read."""
    return config.load(MODULE, schema())


def person_only(before: config.Settings, after: config.Settings) -> str | None:
    """What a change of Audio's settings from `before` to `after` does that only the
    person at the keyboard may, or None: turning `play.enabled` on, raising
    `play.longest_s`, or changing `play.quiet_between`."""
    changed = []
    if after["play.enabled"] and not before["play.enabled"]:
        changed.append("turning `play.enabled` on")
    if after["play.longest_s"] > before["play.longest_s"]:
        changed.append("raising `play.longest_s`")
    if after["play.quiet_between"] != before["play.quiet_between"]:
        changed.append("changing `play.quiet_between`")
    if not changed:
        return None
    words = " and ".join(changed)
    return words[0].upper() + words[1:]


def check_text(text: str) -> None:
    """The whole check of a config file's text. Raises `moxi.config.ConfigError`."""
    from .state import quiet_span

    found = config.check_text(MODULE, schema(), text)
    try:
        quiet_span(str(found["play.quiet_between"]))
    except ValueError as exc:
        raise config.ConfigError(None, "play.quiet_between", str(exc),
                                 "write the hours as HH:MM-HH:MM, such as 22:00-08:00, "
                                 "or leave it empty") from None
    if found["play.longest_s"] < 1:
        raise config.ConfigError(None, "play.longest_s", "it must be 1 or more",
                                 "write a number of seconds")
