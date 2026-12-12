"""The record of the keys each installed copy of a module declares.

`STATE/moxi/keys.json`, in the core's state directory, holds one entry per
environment that recorded a module: its dist-info folder, its `RECORD` file's
modification stamp, its version and the names its schema declares (each key and
each group). The file carries `format = 1`; a copy that meets a higher format
keeps the file as it is and reads no entry from it.

    record_keys(module, schema)   write this environment's entry for `module`
                                  from its own schema, when it is missing or
                                  has changed, and drop every entry whose
                                  `RECORD` is gone or newer; a failed write is
                                  dropped and never fails the caller
    declared_names(module)        the names a live entry from another
                                  environment declares, by name, with the
                                  declaring version and environment; kept
                                  against the record file's stamp and the
                                  entry stamps it checked, and not read
                                  again while those hold
    own_version(module)           this copy's version of `module`, or None,
                                  kept for the process lifetime

An entry counts only while the copy that wrote it is still installed as it
was: the same dist-info folder, with its `RECORD` unchanged. An editable
install records nothing, and its entries do not count, because its `RECORD`
does not change when its code does. A record that cannot be read, is not of
the expected shape, or whose entry cannot be checked is no entry: the reader
then refuses an unknown key as it always did, never with a JSON or OS error.

The record's path always comes from this process's environment, never from a
mapping a caller passes the reader, so `config check` and a run-time load
under a moved `MOXI_HOME` read the same file.

`moxi config <module> check` records nothing, so the doctor's probe of a
dependent environment, which runs that check, stays read-only; the other
`moxi config` verbs, the settle step and the doctor's settings check record.
"""

from __future__ import annotations

import os
import sys
import threading
from functools import cache

#: The record's file, in the core's state directory.
FILE = "keys.json"
#: The record's format; copies at other formats share the file.
FORMAT = 1


def record_path():
    """The record's path, from this process's environment."""
    from . import paths

    return paths.core().state_dir(os.environ) / FILE


def _distribution_name(module: str) -> str:
    from . import names

    return names.HARNESS if module == names.HARNESS else names.distribution(module)


def _distribution(module: str):
    from importlib import metadata

    try:
        return metadata.distribution(_distribution_name(module))
    except Exception:  # noqa: BLE001 - no distribution here records nothing
        return None


def _dist_info(dist) -> str | None:
    path = getattr(dist, "_path", None)
    if path is not None:
        return str(path)
    return None


def _editable(dist_info: str) -> bool:
    import json

    try:
        with open(os.path.join(dist_info, "direct_url.json"),
                  encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return False
    info = data.get("dir_info") if isinstance(data, dict) else None
    return isinstance(info, dict) and info.get("editable") is True


def _stamp(dist_info: str) -> int | None:
    try:
        return os.stat(os.path.join(dist_info, "RECORD")).st_mtime_ns
    except OSError:
        return None


def _names(schema) -> list[str]:
    names = set(schema.keys)
    for dotted in schema.keys:
        parts = dotted.split(".")
        for i in range(1, len(parts)):
            names.add(".".join(parts[:i]))
    return sorted(names)


def _entry(dist_info: str, stamp: int, version: str, names: list[str]) -> dict:
    return {"dist_info": dist_info, "stamp": stamp, "version": version,
            "names": names}


def _valid(entry) -> bool:
    return (isinstance(entry, dict)
            and isinstance(entry.get("dist_info"), str)
            and isinstance(entry.get("stamp"), int)
            and not isinstance(entry.get("stamp"), bool)
            and isinstance(entry.get("version"), str)
            and isinstance(entry.get("names"), list)
            and all(isinstance(name, str) for name in entry["names"]))


def _live(entry) -> bool:
    """Whether `entry`'s copy is still installed as it was when it recorded."""
    if not _valid(entry) or _editable(entry["dist_info"]):
        return False
    stamp = _stamp(entry["dist_info"])
    return stamp is not None and stamp == entry["stamp"]


def _read():
    """The record as a dict, or None when it cannot be used as one."""
    import json

    try:
        with open(record_path(), encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        return None
    return data


def _candidate(old, module: str, env: str, entry) -> dict:
    """The record after this environment's `entry` for `module` (None: none)
    is put and every entry that no longer counts is dropped."""
    data: dict = {"format": FORMAT}
    if isinstance(old, dict):
        for name, entries in old.items():
            if name == "format" or not isinstance(entries, dict):
                continue
            kept = {where: held for where, held in entries.items()
                    if isinstance(where, str) and _live(held)}
            if kept:
                data[name] = kept
    if entry is not None:
        data.setdefault(module, {})[env] = entry
    elif module in data:
        data[module].pop(env, None)
        if not data[module]:
            del data[module]
    return data


def record_keys(module: str, schema) -> None:
    """Write this environment's entry for `module` from `schema`, when it is
    missing or has changed, and drop entries that no longer count. An
    editable install records nothing. A failed write is dropped silently."""
    try:
        dist = _distribution(module)
        if dist is None:
            return
        dist_info = _dist_info(dist)
        if dist_info is None:
            return
        env = os.path.abspath(sys.prefix)
        if _editable(dist_info):
            entry = None
        else:
            stamp = _stamp(dist_info)
            if stamp is None:
                return
            entry = _entry(dist_info, stamp, str(dist.version), _names(schema))
        old = _read()
        if entry is None and old is None:
            return
        if old is not None and _candidate(old, module, env, entry) == old:
            return
        if old is None:
            # A higher format is kept as it is; a corrupt record is replaced
            # only when this write can make a whole one.
            try:
                with open(record_path(), encoding="utf-8") as fh:
                    import json

                    held = json.load(fh)
                if (isinstance(held, dict)
                        and isinstance(held.get("format"), int)
                        and held["format"] > FORMAT):
                    return
            except (OSError, ValueError):
                pass
        from . import files

        def change(text):
            import json

            try:
                held = json.loads(text) if text else None
            except ValueError:
                held = None
            if (isinstance(held, dict)
                    and isinstance(held.get("format"), int)
                    and not isinstance(held.get("format"), bool)
                    and held["format"] > FORMAT):
                return text if isinstance(text, bytes) else text.encode()
            data = _candidate(held if isinstance(held, dict) else None,
                              module, env, entry)
            return (json.dumps(data, indent=2, sort_keys=True) + "\n").encode()

        files.update(record_path(), change)
    except Exception:  # noqa: BLE001 - a failed write never fails the caller
        pass


def _file_stamp(path) -> tuple | None:
    """The record file's identity for the declared-names cache: its path,
    size, modification time and inode, or None when it cannot be statted.
    The path is part of it because the cache is kept per module."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    return (str(path), st.st_size, st.st_mtime_ns, st.st_ino)


#: `module` to `(record stamp, entry stamps checked, names)`.
_declared_cache: dict[str, tuple] = {}
_declared_lock = threading.Lock()


def _declared_cached(module: str, record_stamp):
    """The cached names for `module` when `record_stamp` and every entry
    stamp already checked still match, else None."""
    with _declared_lock:
        cached = _declared_cache.get(module)
    if cached is None or cached[0] != record_stamp:
        return None
    checked, names = cached[1], cached[2]
    now = tuple(_stamp(info) for info, _seen in checked)
    if now != tuple(seen for _info, seen in checked):
        return None
    return names


def _declared_now(module: str):
    """The names a live entry from another environment declares, and the
    `(dist-info, stamp)` pairs it checked."""
    from . import strays

    data = _read()
    if data is None:
        return {}, ()
    entries = data.get(module)
    if not isinstance(entries, dict):
        return {}, ()
    out: dict[str, tuple[str, str]] = {}
    checked: list[tuple[str, int | None]] = []
    for env in sorted(entries):
        if not isinstance(env, str) or strays._same(env, sys.prefix):
            continue
        entry = entries[env]
        if not _valid(entry) or _editable(entry["dist_info"]):
            continue
        info = entry["dist_info"]
        stamp = _stamp(info)
        checked.append((info, stamp))
        if stamp is None or stamp != entry["stamp"]:
            continue
        for name in entry["names"]:
            out.setdefault(name, (entry["version"], env))
    return out, tuple(checked)


def declared_names(module: str) -> dict[str, tuple[str, str]]:
    """Each name a live entry from another environment declares for
    `module`, with its declaring version and environment. This
    environment's own entry never counts. The names are kept against the
    record file's stamp and the entry stamps it checked; a later call with
    those unchanged does not read the file again."""
    record_stamp = _file_stamp(record_path())
    hit = _declared_cached(module, record_stamp)
    if hit is not None:
        return dict(hit)
    names, checked = _declared_now(module)
    with _declared_lock:
        _declared_cache[module] = (record_stamp, checked, names)
    return dict(names)


@cache
def own_version(module: str) -> str | None:
    """This copy's process-lifetime version of `module`, or None when it is
    not installed."""
    dist = _distribution(module)
    return None if dist is None else str(dist.version)


__all__ = ["FILE", "FORMAT", "record_path", "record_keys", "declared_names",
           "own_version"]
