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
- `seen`: locations that held entries, a mapping of the location's text to true. A location
  is recorded when an archive test saw that archive holding entries, a live look found an
  item there, or a root walk measured files. Nothing in an archive is written.

A file that is missing or can't be read reads as `{}`: nothing measured or taken.
`backup-<K>.log` beside it holds the last run's output.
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


def _parse(data: bytes | None) -> dict:
    if not data:
        return {}
    try:
        held = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return {}
    return held if isinstance(held, dict) else {}


def read(name: str, env: Mapping[str, str] | None = None) -> dict:
    """Kind `name`'s state, `{}` when there is none or it can't be read."""
    try:
        return _parse(state_file(name, env).read_bytes())
    except (OSError, ValueError):
        return {}


def change(name: str, fn: Callable[[dict], dict], env: Mapping[str, str] | None = None
           ) -> dict:
    """Change kind `name`'s state under its file's lock: `fn` gets the state and returns
    the new one, which is written and returned."""
    from moxi import files

    file = state_file(name, env)
    file.parent.mkdir(parents=True, exist_ok=True)
    out: dict = {}

    def apply(data: bytes | None) -> bytes:
        out.update(fn(_parse(data)))
        return (json.dumps(out, indent=1, sort_keys=True) + "\n").encode("utf-8")

    files.update(file, apply)
    return out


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

    The record is this module's state file. Nothing is written in `location`, so an
    archive stays untouched."""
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

    change(name, put, env)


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


__all__ = ["MODULE", "MIB", "MARKER", "state_dir", "state_file", "log_file", "read",
           "change", "measured_bytes", "over_cap", "note_seen", "was_seen", "read_marker",
           "write_marker"]
