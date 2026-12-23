"""directories' API, interfaces 1 and 2: the directory kinds and each session's folder.

Interface 1 is the kinds and the lookup. Interface 2 adds `find_item`, which looks for
one item in a kind's root and then its archive folders. A caller that needs `find_item`
loads interface 2. The functions of interface 1 are unchanged.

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

Interface 2 is interface 1 and this; a module that calls it loads directories with
`interface=2`:

- `find_item(name, path, item)`: a `Find(outcome, path, reason)`. `outcome` is `found`,
  `not-there`, `may-be-there` or `no-folder`. `item` is a non-empty relative path.
  Raises `ValueError` for a bad item, a relative session path or an unknown kind.
"""

from __future__ import annotations

from .kinds import KindSettings
from .lookup import Find, Resolution, find_item, kind_dir, kind_dirs


def kind_settings() -> tuple[KindSettings, ...]:
    """Every directory kind's settings as read."""
    from . import kinds

    return kinds.read()


__all__ = ["Find", "KindSettings", "Resolution", "find_item", "kind_dir", "kind_dirs",
           "kind_settings"]
