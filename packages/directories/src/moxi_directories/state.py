"""What a backup pass keeps per kind, in directories' state directory.

Kind K's file is `backup-<K>.json`, one JSON object:

- `measured`: the last walk a pass made of K's root, `{"at", "root", "files", "bytes"}`
  (`at` in Unix seconds). The start line reads `bytes` to mark a kind over its cap, with
  no walk of its own.
- `taken`: the last taken state, `{"at", "root", "fingerprint", "files", "bytes",
  "command", "marker"}`: the fingerprint a run that exited 0 started after, when that
  run started, the root and the command it ran (the argv as set, before `{root}` and
  `{name}` are replaced), and the marker the root held (see `MARKER`), or None.
- `failed`: the last failed attempt, `{"at", "reason"}`, until a run works.
- `asked`: the last automatic pass that ran nothing because the root is not known to be
  the folder last taken, `{"at", "root", "reason"}`, until a run works. It is not a
  failure: nothing waits for it to retry.
- `seen`: locations that held entries, a mapping of the location's text to true. A location
  is recorded when an archive test saw that archive holding entries, a live look found an
  item there, or a root walk measured files. Nothing in an archive is written.

A missing file reads as `{}`: nothing measured or taken. A file that is there but can't
be read (not JSON, not a JSON object, empty, or refused by the system) reads as `{}`
through `read`, and raises `Unreadable` through `read(..., strict=True)` and `change`, so
nothing writes over it but `write_fresh`. `backup-<K>.log` beside it holds the last run's
output.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Mapping
from pathlib import Path

MODULE = "directories"
#: Bytes in a MiB, the unit of `cap_mib`.
MIB = 1024 * 1024
#: The file a pass writes at the top of a root it backs up, holding an id of its own; the
#: taken state keeps the id, so a pass can tell the root is the folder it backed up and
#: not an empty mount folder a disk left behind. The walk leaves it out.
MARKER = ".moxi-directories-root"


def state_dir(env: Mapping[str, str] | None = None) -> Path:
    """directories' state directory: the state files, the run logs, the commands' working
    directory."""
    import moxi.paths

    return moxi.paths.Layout(MODULE).state_dir(env)


def state_file(name: str, env: Mapping[str, str] | None = None) -> Path:
    """Kind `name`'s state file."""
    return state_dir(env) / f"backup-{name}.json"


def log_file(name: str, env: Mapping[str, str] | None = None) -> Path:
    """Kind `name`'s run log: the last run's output."""
    return state_dir(env) / f"backup-{name}.log"


class Unreadable(Exception):
    """A kind's state file is there but can't be read: `path` is the file, `why` the
    reason in a few words."""

    def __init__(self, path: Path, why: str):
        super().__init__(f"{path}: {why}")
        self.path = path
        self.why = why


def _parse(data: bytes, path: Path) -> dict:
    """The state in `data`, the bytes of the file at `path`; raises `Unreadable`."""
    try:
        held = json.loads(data.decode("utf-8"))
    except UnicodeDecodeError:
        raise Unreadable(path, "it is not UTF-8 text") from None
    except ValueError:
        raise Unreadable(path, "it is empty" if not data.strip() else "it is not JSON"
                         ) from None
    if not isinstance(held, dict):
        raise Unreadable(path, "it is not a JSON object")
    return held


def _read_bytes(path: Path) -> bytes | None:
    """The file's bytes, None when there is no file; raises `Unreadable`."""
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        why = getattr(exc, "strerror", None) or type(exc).__name__
        raise Unreadable(path, f"it can't be opened: {why}") from None


def read(name: str, env: Mapping[str, str] | None = None, *, strict: bool = False
         ) -> dict:
    """Kind `name`'s state, `{}` when there is none. A file that can't be read is `{}`
    too, or with `strict` raises `Unreadable`."""
    file = state_file(name, env)
    try:
        data = _read_bytes(file)
        return {} if data is None else _parse(data, file)
    except Unreadable:
        if strict:
            raise
        return {}


def change(name: str, fn: Callable[[dict], dict], env: Mapping[str, str] | None = None
           ) -> dict:
    """Change kind `name`'s state under its file's lock: `fn` gets the state and returns
    the new one, which is written and returned. A file that can't be read raises
    `Unreadable` and is left as it is."""
    from moxi import files

    file = state_file(name, env)
    file.parent.mkdir(parents=True, exist_ok=True)
    out: dict = {}

    def apply(data: bytes | None) -> bytes:
        out.update(fn({} if data is None else _parse(data, file)))
        return (json.dumps(out, indent=1, sort_keys=True) + "\n").encode("utf-8")

    try:
        files.update(file, apply)
    except OSError:
        _read_bytes(file)  # raises Unreadable for a file the update could not read
        raise
    return out


def write_fresh(name: str, env: Mapping[str, str] | None = None) -> None:
    """Write an empty state, `{}`, for kind `name`, over a file that can't be read."""
    from moxi import files

    file = state_file(name, env)
    file.parent.mkdir(parents=True, exist_ok=True)
    files.atomic_write(file, b"{}\n")


def measured_bytes(held: Mapping) -> int | None:
    """The bytes the last pass measured, or None when no pass has."""
    measured = held.get("measured")
    if not isinstance(measured, dict):
        return None
    value = measured.get("bytes")
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def over_cap(cap_mib: int, size_bytes: int | None) -> bool:
    """Whether `size_bytes` is past a cap of `cap_mib` (0 is no cap)."""
    return cap_mib > 0 and size_bytes is not None and size_bytes > cap_mib * MIB


def _location(location: os.PathLike | str) -> str:
    return os.path.normpath(os.fspath(location))


def note_seen(name: str, location: os.PathLike | str,
              env: Mapping[str, str] | None = None) -> None:
    """Record that `location` held entries for kind `name`.

    The record is this module's state file; a state file that can't be read gets no
    record and stays as it is. Nothing is written in `location`, so an archive stays
    untouched."""
    text = _location(location)

    def put(held: dict) -> dict:
        seen = held.get("seen")
        if not isinstance(seen, dict):
            seen = {}
        else:
            seen = dict(seen)
        seen[text] = True
        held["seen"] = seen
        return held

    try:
        change(name, put, env)
    except Unreadable:
        pass


def was_seen(name: str, location: os.PathLike | str,
             env: Mapping[str, str] | None = None) -> bool:
    """Whether state recorded `location` holding entries for kind `name`."""
    seen = read(name, env).get("seen")
    if not isinstance(seen, dict):
        return False
    return bool(seen.get(_location(location)))


def read_marker(root: os.PathLike | str) -> str | None:
    """The id in `root`'s marker file, or None when it has none."""
    try:
        with open(os.path.join(root, MARKER), encoding="utf-8") as fh:
            text = fh.read(200).strip()
    except (OSError, ValueError):
        return None
    return text or None


def write_marker(root: os.PathLike | str) -> str:
    """Write a new marker into `root` and return its id."""
    import uuid

    from moxi import files

    marker = uuid.uuid4().hex
    files.atomic_write(os.path.join(root, MARKER), marker + "\n", mode=0o644)
    return marker


__all__ = ["MODULE", "MIB", "MARKER", "Unreadable", "state_dir", "state_file", "log_file",
           "read", "change", "write_fresh", "measured_bytes", "over_cap", "note_seen",
           "was_seen", "read_marker", "write_marker"]
