"""Notes at interface 2, reached from the machine side of cloud.

Every load goes through `moxi.modules.load("notes", ...)`: interface 1 for the
notes-repo refusal, interface 2 for exports, the export call and the catalogue.
An older notes loads as broken; a caller tells absent from older by the reason.
"""

from __future__ import annotations

import os
from urllib.parse import urlsplit


def load_notes(interface: int = 2):
    from moxi import modules
    return modules.load("notes", interface=interface)


def notes_available() -> tuple[object | None, str, str]:
    """(api, state, reason): api None when notes is not at interface 2.
    state is 'absent' or 'broken' for the line that tells them apart."""
    found = load_notes(2)
    if found.ok and found.api is not None:
        return found.api, "present", ""
    return None, found.state, (found.reason or f"notes is {found.state}")


def absent_line() -> str:
    api, state, reason = notes_available()
    if api is not None:
        return ""
    if state == "absent":
        return "notes: none (install notes for a project's notes in its cloud sessions)"
    return f"notes: none (notes offers older interfaces; update notes for a project's notes in its cloud sessions: {reason})"


def choices_reason() -> str:
    api, state, reason = notes_available()
    if api is not None:
        return ""
    return "install notes to pick notes" if state == "absent" else "update notes to pick notes"


def _lies_in(inner_dir: str | os.PathLike, top: str) -> bool:
    """Whether `inner_dir` is `top` or below it, by the folders themselves and not by how
    their paths are written. True when that can't be read."""
    here = os.path.realpath(inner_dir)
    try:
        while not os.path.samefile(here, top):
            above = os.path.dirname(here)
            if above == here:
                return False
            here = above
    except (OSError, ValueError):
        return True
    return True


def notes_repo_refusal(top: str) -> str | None:
    """The refusal when `top` is the notes root's work tree, or None. While git can't say
    whose work tree the notes root is in, `top` is refused when the root lies in it.
    Holds with notes at any interface; without notes, None."""
    from moxi import modules
    if not modules.available("notes"):
        return None
    found = modules.load("notes", interface=1)
    if not found.ok or found.api is None:
        return None
    try:
        root = found.api.root()
    except Exception:  # noqa: BLE001 -- no readable notes root, no refusal
        return None
    from . import git
    told = git.ask_top(os.fspath(root)) if os.path.isdir(root) else git.Told(None)
    if not told.answered:
        if not _lies_in(root, top):
            return None
        return (f"refused: git can't say whether {top} is in your notes repo "
                f"({told.unread}); a cloud session there would get every note. Try again")
    notes_top = told.value
    if notes_top is None:
        return None
    if os.path.realpath(notes_top) != os.path.realpath(top):
        return None
    name = None
    api2, _, _ = notes_available()
    if api2 is not None:
        try:
            own = api2.export_for(top)
            name = own.name if own is not None else None
        except Exception:  # noqa: BLE001
            name = None
    pick = f"moxi notes export {name}" if name else "moxi config set notes exports.<key> ..."
    return (f"refused: {top} is in your notes repo; a cloud session there would get every note. "
            f"Start in a code project and pick these notes with --notes <name> ({pick})")


def host_of(url: str | None) -> str:
    if not url:
        return ""
    try:
        return urlsplit(url).hostname or url
    except ValueError:
        return url


def reachable(export) -> bool:
    return bool(export.repo or export.url)


def pick_problem(export) -> str | None:
    """Why a pick of `export` is refused before anything runs, or None."""
    if export is None:
        return "unknown"
    if export.problem:
        return f"notes: {export.name}: {export.problem}"
    if not export.made:
        return f"notes: {export.name} has never been exported; on the machine: moxi notes export {export.name}"
    if not reachable(export):
        return f"notes: {export.name} can't be reached from a session (no GitHub repo and no https url)"
    return None


__all__ = ["absent_line", "choices_reason", "host_of", "load_notes", "notes_available",
           "notes_repo_refusal", "pick_problem", "reachable"]
