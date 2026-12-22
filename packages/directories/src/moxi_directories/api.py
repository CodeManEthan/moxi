"""directories' API, interface 1: the directory kinds and each session's folder of them.

A module that takes directories as optional reaches this through the core:

    found = (moxi.modules.load("directories", interface=1)
             if moxi.modules.available("directories") else None)
    if found is None or not found.ok:
        ...  # no directory kinds
    media = found.api.kind_dir("media", path)

Interface 1 is three calls:

- `kind_settings()`: every kind's settings as read, a `KindSettings` each, shipped kinds
  first and then the kinds file's in its order.
- `kind_dir(name, path)`: kind `name`'s folder for a session in `path`, an absolute path,
  as a `Resolution(dir, rule, warning)`; `dir` is None when the session has none.
- `kind_dirs(path)`: every enabled kind's `Resolution` for `path`, by kind name in kind
  order, from one read of projects.

Each raises `moxi.config.ConfigError` when the kinds file can't be read; `kind_dir`
raises `ValueError` for a relative path or a kind there is none of.
"""

from __future__ import annotations

from .kinds import KindSettings
from .lookup import Resolution, kind_dir, kind_dirs


def kind_settings() -> tuple[KindSettings, ...]:
    """Every directory kind's settings as read."""
    from . import kinds

    return kinds.read()


__all__ = ["KindSettings", "Resolution", "kind_settings", "kind_dir", "kind_dirs"]
