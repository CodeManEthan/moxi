"""When each module was last uninstalled, so a piece it left behind can say so.

repo's `moxi.installs` listener notes the time in `on_uninstall(module)`, before it takes
that module's pieces out of each repo, and forgets it in `on_install(module)`. A piece is
left behind when that removal can't reach its repo (another process holds the repo's lock,
or git can't read it); its listing's `no-module` problem then carries the time.

The store (`STATE/repo/uninstalls.json`) holds one time per module, which a later uninstall
replaces, so it never holds more entries than there are modules. A piece whose module has
no time here was left another way (its module went while repo wasn't installed), and
nothing says when.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

MODULE = "repo"
#: The store's file name under the module's state directory.
STORE = "uninstalls.json"


def store_path() -> Path:
    from moxi import paths

    return paths.Layout(MODULE).state_dir() / STORE


def read() -> dict[str, float]:
    """Each module noted as uninstalled, with when, in epoch seconds; an entry that isn't a
    number is left out, and a store that can't be read gives none."""
    try:
        data = json.loads(store_path().read_bytes())
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {name: float(at) for name, at in data.items()
            if isinstance(name, str) and isinstance(at, (int, float)) and not isinstance(at, bool)}


def _change(module: str, at: float | None) -> None:
    from moxi import files

    def edit(old: bytes | None) -> bytes:
        try:
            data = json.loads(old) if old else {}
        except ValueError:
            data = {}
        if not isinstance(data, dict):
            data = {}
        if at is None:
            data.pop(module, None)
        else:
            data[module] = at
        return (json.dumps(data, indent=2, sort_keys=True) + "\n").encode()

    files.update(store_path(), edit)


def note(module: str, at: float | None = None) -> None:
    """Note that `module` was uninstalled at `at` (now when not given)."""
    _change(module, time.time() if at is None else at)


def forget(module: str) -> None:
    """Drop `module`'s time: it is installed again. Writes nothing when it has none."""
    if module in read():
        _change(module, None)


__all__ = ["STORE", "store_path", "read", "note", "forget"]
