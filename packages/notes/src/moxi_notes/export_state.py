"""What notes keeps on this machine about each export, in its state folder.

Per row, `exports/<name>.json`:

- `fingerprint`: the judge's inputs when `clean` was judged (see `moxi_notes.export`);
- `clean`: each notes-repo path with the blob id judged clean there under that
  fingerprint;
- `binary`: the blob ids read and found binary (a NUL in the first 8000 bytes), which is
  a fact of the blob alone and so kept whatever the fingerprint;
- `made`: when the last pass that pushed ended (UTC, ISO 8601 with `Z`), or None;
- `project`: the GitHub `owner/name` of the code repo the row serves, or None;
- `history`: `{"remote": url, "files": n}`, the files a pass took out that stay in that
  remote's history, until the row's remote is another;
- `tip_dir`: the notes-repo folder, relative to the notes root, the clone's tip was last
  written from (set by a pass that committed or found the clone clean), or None.

`catalogue.json` holds the judged catalogue the last export pass wrote into its marker.
Nothing here holds a note's text.
"""

from __future__ import annotations

import json
from pathlib import Path

from . import settings as _settings

#: The folder under notes' state folder that holds each row's file.
ROWS_DIR = "exports"
CATALOGUE = "catalogue.json"


def _state_dir(env=None) -> Path:
    from moxi.paths import Layout

    return Layout(_settings.MODULE).state_dir(env)


def row_file(name: str, env=None) -> Path:
    return _state_dir(env) / ROWS_DIR / f"{name}.json"


def lock_file(name: str, env=None) -> Path:
    """The lock an export pass of row `name` holds from start to end."""
    return _state_dir(env) / ROWS_DIR / f"{name}.lock"


def _read(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write(path: Path, data) -> None:
    from moxi import files

    path.parent.mkdir(parents=True, exist_ok=True)
    files.atomic_write(path, (json.dumps(data, indent=1, sort_keys=True) + "\n")
                       .encode("utf-8"))


def read(name: str, env=None) -> dict:
    """Row `name`'s state; an empty one when none is kept or it can't be read."""
    data = _read(row_file(name, env))
    clean = data.get("clean")
    data["clean"] = ({p: b for p, b in clean.items() if isinstance(b, str)}
                     if isinstance(clean, dict) else {})
    binary = data.get("binary")
    data["binary"] = (set(x for x in binary if isinstance(x, str))
                      if isinstance(binary, list) else set())
    if not isinstance(data.get("fingerprint"), str):
        data["fingerprint"] = None
    for key in ("made", "project", "tip_dir"):
        if not isinstance(data.get(key), str):
            data[key] = None
    if not isinstance(data.get("history"), dict):
        data["history"] = None
    return data


def write(name: str, data: dict, env=None) -> None:
    out = dict(data)
    out["binary"] = sorted(out.get("binary") or ())
    _write(row_file(name, env), out)


def update(name: str, env=None, **fields) -> dict:
    """Set `fields` in row `name`'s state and write it; the new state."""
    data = read(name, env)
    data.update(fields)
    write(name, data, env)
    return data


def catalogue(env=None) -> list[dict]:
    """The judged catalogue the last export pass wrote, or `[]`."""
    try:
        data = json.loads((_state_dir(env) / CATALOGUE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [row for row in data if isinstance(row, dict)] if isinstance(data, list) else []


def save_catalogue(rows: list[dict], env=None) -> None:
    _write(_state_dir(env) / CATALOGUE, rows)


__all__ = ["ROWS_DIR", "CATALOGUE", "row_file", "lock_file", "read", "write", "update",
           "catalogue", "save_catalogue"]
