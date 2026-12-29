"""Tracker settings and the core's approval fence."""

from functools import cache

from moxi import config

SWITCHES = (
    "door.enabled",
    "lookup.enabled",
    "notify.enabled",
)
_FENCED_KEYS = (
    "accuracy_max_m",
    "asleep_stale_after_s",
    "door.enabled",
    "driving_end_s",
    "driving_speed_mps",
    "driving_stale_after_s",
    "keep_days",
    "lookup.daily_max",
    "lookup.enabled",
    "lookup.provider",
    "lookup.stop_s",
    "lookup.url",
    "notify.enabled",
    "place_stale_after_s",
)


@cache
def schema() -> config.Schema:
    return config.Schema.from_resource("moxi_tracker", "settings.toml")


def current() -> config.Settings:
    return config.load("tracker", schema())


def person_only(before: config.Settings, after: config.Settings) -> str | None:
    """Name the Tracker settings in this change that require the operator's approval."""
    changed = ", ".join(f"`{key}`" for key in _FENCED_KEYS if before[key] != after[key])
    if changed:
        return f"Changing {changed}"
    return None
