"""The notes export marker and catalogue, read in a cloud session.

The marker is notes' interface: `moxi-notes-export.json` at an export repo's top,
with `format`, `name`, `made`, `source`, `files`, `left_out`, `include_binaries`
and a `catalogue` of listed rows. Cloud reads only this file in a session; notes
is not installed there. A marker whose format this cloud does not read is
skipped with a line naming both versions.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

MARKER = "moxi-notes-export.json"
FORMAT = 1


@dataclass(frozen=True)
class Marker:
    name: str
    made: str
    source: str = ""
    files: int = 0
    left_out: int = 0
    include_binaries: bool = False
    catalogue: tuple = ()
    path: str = ""


def read_marker(clone: str | os.PathLike) -> Marker | None:
    """The marker at `clone`'s top, or None when missing, unreadable or of an
    unread format. Use `marker_problem` to say why."""
    marker, _ = _read(clone)
    return marker


def marker_problem(clone: str | os.PathLike) -> str | None:
    _, problem = _read(clone)
    return problem


def _read(clone):
    file = Path(clone) / MARKER
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, "no readable marker"
    if not isinstance(data, dict):
        return None, "marker is not an object"
    fmt = data.get("format")
    if fmt != FORMAT:
        return None, f"marker format {fmt} (this cloud reads format {FORMAT})"
    name = data.get("name")
    if not isinstance(name, str) or not name:
        return None, "marker names no export"
    catalogue = data.get("catalogue") or ()
    rows = tuple(r for r in catalogue if isinstance(r, dict)) if isinstance(catalogue, list) else ()
    return Marker(name=name, made=str(data.get("made") or ""), source=str(data.get("source") or ""),
                  files=int(data.get("files") or 0) if isinstance(data.get("files"), int) else 0,
                  left_out=int(data.get("left_out") or 0) if isinstance(data.get("left_out"), int) else 0,
                  include_binaries=bool(data.get("include_binaries")),
                  catalogue=rows, path=str(clone)), None


def catalogue_file(env=None) -> Path:
    from moxi.paths import Layout
    return Layout("cloud").state_dir(env) / "notes-catalogue.json"


def read_catalogue_file(env=None) -> tuple[list, str]:
    """The script's catalogue copy in the VM: (rows, made) or ([], '')."""
    try:
        data = json.loads(catalogue_file(env).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return [], ""
    if isinstance(data, dict):
        rows = data.get("catalogue") or []
        return ([r for r in rows if isinstance(r, dict)], str(data.get("made") or ""))
    if isinstance(data, list):
        return [r for r in data if isinstance(r, dict)], ""


def newest_catalogue(markers, env=None) -> tuple[list, str]:
    """The newest catalogue among present markers and the script's copy.
    Returns (rows, made)."""
    best: list = []
    best_made = ""
    file_rows, file_made = read_catalogue_file(env)
    candidates = [(list(m.catalogue), m.made) for m in markers] + [(file_rows, file_made)]
    for rows, made in candidates:
        if rows and made >= best_made:
            best, best_made = rows, made
    return best, best_made


__all__ = ["FORMAT", "MARKER", "Marker", "catalogue_file", "marker_problem",
           "newest_catalogue", "read_catalogue_file", "read_marker"]
