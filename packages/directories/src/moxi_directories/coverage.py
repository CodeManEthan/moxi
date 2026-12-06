"""The folders of a kind that its root doesn't hold: what `show` lists and doctor's
`<kind>: outside root` row names.

The lookup's rules 2 to 4 answer only under a kind's root. Rule 1 can answer outside it:
a project row's own folder for the kind, set by hand or stored absolute before the root
moved. `outside_root(kind)` reads projects' rows (when projects is installed) and gives
each such folder; when projects can't be read it says so, since a folder could then go
unnamed. `old_root(kind)` gives the root the kind's last taken state covered when `root`
has changed since and that folder still holds files.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from . import lookup, state


@dataclass(frozen=True)
class Outside:
    """One project's folder for a kind that lies outside the kind's root."""

    project: str
    path: Path


def misses(kind) -> str:
    """What a folder outside kind `kind`'s root misses, by what the kind has."""
    if kind.backed_up_elsewhere:
        return f"outside the root {kind.root}"
    what = []
    if kind.runs_command:
        what.append("not backed up")
    if kind.cap_mib > 0:
        what.append("not counted in the cap")
    return " and ".join(what) or f"outside the root {kind.root}"


def outside_root(kind) -> tuple[list[Outside], str | None]:
    """`(folders, warning)`: each project folder of `kind` outside its root, and a
    sentence when projects is installed but can't be read."""
    import moxi.modules

    if not moxi.modules.available("projects"):
        return [], None
    found = moxi.modules.load("projects", interface=1)
    if found.state == "absent":
        return [], None
    if not found.ok:
        return [], lookup.PROJECTS_UNREADABLE
    try:
        projects = found.api.list_projects()
    except found.api.Unreadable:
        return [], lookup.PROJECTS_UNREADABLE
    out = []
    for project in projects:
        named = lookup.row_dir(kind, project)
        if named is not None and not lookup.under(named, kind.root):
            out.append(Outside(project.key, named))
    return out, None


def old_root(kind) -> Path | None:
    """The root kind `kind`'s last taken state covered, when `root` has changed since and
    that folder still holds files; else None."""
    taken = state.read(kind.name).get("taken")
    if not isinstance(taken, dict) or not isinstance(taken.get("root"), str):
        return None
    old = Path(taken["root"])
    if lookup.under(old, kind.root) and lookup.under(kind.root, old):
        return None
    try:
        with os.scandir(old) as entries:
            holds = any(entry.name != state.MARKER for entry in entries)
    except OSError:
        return None
    return old if holds else None


__all__ = ["Outside", "misses", "outside_root", "old_root"]
