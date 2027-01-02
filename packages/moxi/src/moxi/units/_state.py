"""`units.json`: what the core did to a unit that the unit itself can't say: the
declaration digest of each switched timer the settle step applied, and each hold the core
placed where the supervisor has only one on/off setting.

`STATE/moxi/units.json` holds `{"<module>/<timer>": {"digest": <sha256>, "at": <UTC>}}`,
written with `moxi.files.update`. Only the settle step writes an entry, after it has
written the timer's switch; `apply` writes a switched timer only when its entry holds the
change's digest, so no other path makes a changed timer fire before its switch was reset.
A daemon switch, a switchless timer and a wrap's key have no entry.

Its one key with no `/`, `"holds"`, maps `<backend>:<unit>` to `{"disabled": <bool>,
"placed": <bool>, "at": <UTC>}`: a hold `moxi.units.hold` placed on a foreign daemon of
launchd or Task Scheduler. `disabled` is whether the unit was already disabled before the
hold, and `placed` is False while the hold is being placed, until the next status or
release drops that entry. Only an entry with `placed` true is a hold. systemd's hold
is a marked file of its own and has no entry.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

FILE = "units.json"
#: The key of the holds. No timer's key equals it: those hold a `/`.
HOLDS = "holds"


def path() -> Path:
    from .. import paths

    return paths.core().state_dir() / FILE


def read() -> dict[str, dict]:
    """Every entry; an empty table when the file is missing or unreadable. On Windows a
    read refused while another process replaces the file is tried again for a moment
    (`moxi.files.windows_retry`) before it counts as unreadable."""
    from .. import files

    try:
        data = json.loads(files.windows_retry(
            lambda: path().read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def recorded(module: str, timer: str) -> str | None:
    """The digest recorded for `module`'s timer `timer`, or None."""
    entry = read().get(f"{module}/{timer}")
    digest = entry.get("digest") if isinstance(entry, dict) else None
    return digest if isinstance(digest, str) else None


def record(module: str, timer: str, digest: str) -> None:
    """Record `digest` as applied for `module`'s timer `timer` (the settle step, after it
    wrote the switch)."""
    _change(lambda data: data.__setitem__(f"{module}/{timer}",
                                          {"digest": digest, "at": _now()}))


def forget(module: str) -> None:
    """Drop every entry of `module` (uninstall)."""
    prefix = f"{module}/"
    if not path().exists():
        return

    def drop(data: dict) -> None:
        for key in [k for k in data if k.startswith(prefix)]:
            del data[key]
    _change(drop)


def holds() -> dict[str, dict]:
    """Every hold entry, by `<backend>:<unit>`."""
    return _hold_entries(read())


def record_hold(key: str, *, disabled: bool, placed: bool) -> None:
    """Record the core's hold on `key`, replacing its entry."""
    entry = {"disabled": disabled, "placed": placed, "at": _now()}

    def put(data: dict) -> None:
        data[HOLDS] = {**_hold_entries(data), key: entry}
    _change(put)


def forget_hold(key: str, *, seen: dict | None = None) -> None:
    """Drop `key`'s hold entry; given `seen`, only while the entry still equals it."""
    def drop(data: dict) -> None:
        kept = _hold_entries(data)
        if key in kept and (seen is None or kept[key] == seen):
            del kept[key]
        if kept:
            data[HOLDS] = kept
        else:
            data.pop(HOLDS, None)
    _change(drop)


def _hold_entries(data: dict) -> dict[str, dict]:
    found = data.get(HOLDS)
    return ({k: v for k, v in found.items() if isinstance(v, dict)}
            if isinstance(found, dict) else {})


def _now() -> str:
    return time.strftime(  # noqa: MX7 -- a stored UTC stamp
        "%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _change(fn) -> None:
    from .. import files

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
