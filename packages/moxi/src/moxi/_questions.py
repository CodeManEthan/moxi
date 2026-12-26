"""`questions.json`: which install choices each module has had settled, and by whom.

`STATE/moxi/questions.json` holds `{"<module>": {"<key>": {"at": <UTC>}}}`, written with
`moxi.files.update`, beside `units.json`. An entry with `"settled": true` or `false` is
the install's own: it settled the key at that value and nobody was asked, or it set a
timer off whose switch the key is, whatever was recorded before. An entry
without `settled` is a person's answer, whatever the key holds: `moxi config set`,
`unset` and `answer` write one, and so does an install that finds the key set in the
config file or was given it with `--set`. The settle step records a key after it has
written the key's setting, so an install cut short between the two leaves the value in
the file, and the next run finds the key set and records it. But for such a timer, a
recorded key is never reset by an install, so an upgrade settles only the keys it adds. `moxi uninstall` drops
the module's record.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

FILE = "questions.json"


def path() -> Path:
    from . import paths

    return paths.core().state_dir() / FILE


def read() -> dict[str, dict]:
    """Every module's record; an empty table when the file is missing or unreadable."""
    try:
        data = json.loads(path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def entries(module: str) -> dict[str, object]:
    """`module`'s record: each recorded key with its entry."""
    keys = read().get(module)
    return keys if isinstance(keys, dict) else {}


def recorded(module: str) -> set[str]:
    """The keys recorded for `module`, settled or answered."""
    return set(entries(module))


def settled_value(entry: object) -> bool | None:
    """The value the install settled a key at, from its entry; None for an answer."""
    value = entry.get("settled") if isinstance(entry, dict) else None
    return value if isinstance(value, bool) else None


def record(module: str, key: str, *, settled: bool | None = None) -> None:
    """Record `module`'s install choice `key`: as settled by the install at the value
    `settled`, or, with None, as answered by a person."""
    at = time.strftime(  # noqa: MX7 -- a stored UTC stamp
        "%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    def add(data: dict) -> None:
        keys = data.get(module)
        if not isinstance(keys, dict):
            keys = data[module] = {}
        keys[key] = {"at": at} if settled is None else {"at": at, "settled": settled}
    _change(add)


def forget(module: str) -> None:
    """Drop `module`'s record (uninstall)."""
    if not path().exists():
        return
    _change(lambda data: data.pop(module, None))


def _change(fn) -> None:
    from . import files

    def edit(old: bytes | None) -> bytes:
        try:
            data = json.loads(old) if old else {}
        except ValueError:
            data = {}
        if not isinstance(data, dict):
            data = {}
        fn(data)
        return (json.dumps(data, indent=2, sort_keys=True) + "\n").encode("utf-8")

    files.update(path(), edit)
