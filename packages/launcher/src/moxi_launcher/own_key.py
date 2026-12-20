"""Whether a Muse run uses the person's own Meta API key.

Muse's catalog takes `META_API_KEY` out of every launch's environment (`env_remove`), so a
run bills the Muse subscription. With the launcher's `muse.use_api_key` on, a launch whose
environment holds the key keeps it. Muse takes the key over an account sign-in when it has
both, so such a run bills the key: the launch says so (`LINE`), its recorded values keep
the same under `RECORD`, and the queue doesn't hold its lane to the subscription's limits.
With the setting off, or no key set, nothing changes. No text here holds the key's value.
"""

from __future__ import annotations

import os
from collections.abc import Mapping

from . import settings

HARNESS = "muse"
SETTING = "muse.use_api_key"
KEY_NAME = "META_API_KEY"
#: The name a launch's recorded values keep its `record` under.
RECORD = "own_key"
LINE = f"this run bills your Meta API key, not your Muse subscription ({SETTING} is on)"


def has_key(env: Mapping[str, str], *, is_windows: bool = os.name == "nt") -> bool:
    """Whether `env` holds a Meta API key that isn't blank; names compare case-blind on
    Windows."""
    return any(value.strip() for name, value in env.items()
               if (name.upper() if is_windows else name) == KEY_NAME)


def kept(harness: object, env: Mapping[str, str], *,
         is_windows: bool = os.name == "nt") -> str | None:
    """The key's variable name when a `harness` launch from `env` keeps it, else None."""
    if harness != HARNESS or not has_key(env, is_windows=is_windows):
        return None
    return KEY_NAME if settings.current()[SETTING] else None


def record(name: str) -> dict[str, str]:
    """What a launch that keeps the variable `name` records under `RECORD`."""
    return {"name": name, "line": LINE}


def is_billed(values: Mapping[str, object]) -> bool:
    """Whether a launch's recorded `values` say its run bills the person's key."""
    return bool(values.get(RECORD))


__all__ = ["HARNESS", "KEY_NAME", "LINE", "RECORD", "SETTING", "has_key", "is_billed",
           "kept", "record"]
