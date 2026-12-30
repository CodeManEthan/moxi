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


def _projects():
    """`(projects or None, warning or None)`."""
    import moxi.modules

    if not moxi.modules.available("projects"):
        return None, None
    found = moxi.modules.load("projects", interface=1)
    if found.state == "absent":
        return None, None
    if not found.ok:
        return None, lookup.PROJECTS_UNREADABLE
    try:
        return found.api.list_projects(), None
    except found.api.Unreadable:
        return None, lookup.PROJECTS_UNREADABLE


def _any_archives() -> list:
    from . import kinds

    return [archive for kind in kinds.read() for archive in kind.archives]


def outside_root(kind) -> tuple[list[Outside], str | None]:
    """`(folders, warning)`: each project folder of `kind` outside its root, and a
    sentence when projects is installed but can't be read."""
    outside, _named, _skipped, warning = survey(kind)
    return outside, warning


def survey(kind) -> tuple[list[Outside], list[str], list[str], str | None]:
    """`(outside, archive places, skipped, warning)`.

    A row under this kind's own archive is named as that place. A row under another
    archive, or an absolute spelling this system does not accept, is skipped. Neither is
    stated. With no archives anywhere, this is the outside-root list and no skips."""
    from .guard import join_place, owned, overlaps, spelling

    projects, warning = _projects()
    if projects is None:
        return [], [], [], warning
    archives = _any_archives()
    if not archives:
        out = []
        for project in projects:
            named = lookup.row_dir(kind, project)
            if named is not None and not lookup.under(named, kind.root):
                out.append(Outside(project.key, named))
        return out, [], [], warning
    outside: list[Outside] = []
    named_places: list[str] = []
    skipped: list[str] = []
    for project in projects:
        text = lookup._row_text(kind, project)
        if not text:
            continue
        spell = spelling(text)
        if spell == "invalid":
            skipped.append(f"project {project.key}'s folder {text} is not an absolute "
                           "path this system reads")
            continue
        if spell != "absolute":
            continue
        own = owned(kind, text)
        if own is not None:
            named_places.append(
                f"project {project.key}: {join_place(own[0], own[1])}")
            continue
        if overlaps(text, archives):
            skipped.append(f"project {project.key}'s folder {text} overlaps an archive")
            continue
        row_dir = Path(os.path.normpath(text))
        if not lookup.under(row_dir, kind.root):
            outside.append(Outside(project.key, row_dir))
    return outside, named_places, skipped, warning


def old_root(kind) -> Path | None:
    """The root kind `kind`'s last taken state covered, when `root` has changed since and
    that folder still holds files; else None.

    An old root that overlaps an archive is not read."""
    from .guard import overlaps

    taken = state.read(kind.name).get("taken")
    if not isinstance(taken, dict) or not isinstance(taken.get("root"), str):
        return None
    old = Path(taken["root"])
    archives = _any_archives()
    if archives and overlaps(old, archives):
        return None
    if lookup.under(old, kind.root) and lookup.under(kind.root, old):
        return None
    try:
        with os.scandir(old) as entries:
            holds = any(entry.name != state.MARKER for entry in entries)
    except OSError:
        return None
    return old if holds else None


__all__ = ["Outside", "misses", "outside_root", "survey", "old_root"]
