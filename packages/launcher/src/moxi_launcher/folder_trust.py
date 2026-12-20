"""Folder trust for plain harness slot launches, read from saved JSON and settled in a
session-only settings object.

The saved settings file is read only. The launch trusts exactly its working directory
and, when different, its canonical path. `settle` records whether the user's saved list
already names either form and returns the saved object for a session-only permissions
merge. `git_dirs` recognizes only a linked worktree whose own files tie its `.git`
file, git directory and common directory together in both directions.
"""

from __future__ import annotations

import json
import ntpath
import os
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

from moxi import paths

from . import catalog
from .codex_trust import NO_ENTRY, TRUSTED, USERS, Trust


class TrustUnsettled(catalog.Refused):
    """A slot launch whose folder trust cannot be settled before the harness starts."""

    code = "trust-unsettled"


@dataclass(frozen=True)
class GitDirs:
    """The carriable written and canonical forms of one linked worktree's git paths."""

    dotgit: tuple[str, ...]
    gitdir: tuple[str, ...]
    common: tuple[str, ...]
    line: str

    def recorded(self) -> dict[str, object]:
        """The launch record's entry."""
        return {"dotgit": list(self.dotgit), "gitdir": list(self.gitdir),
                "common": list(self.common), "line": self.line}


def _forms(cwd: str) -> tuple[str, ...]:
    """The launch directory and its distinct canonical path, in that order."""
    try:
        canonical = str(Path(cwd).resolve())
    except OSError:
        canonical = cwd
    return tuple(dict.fromkeys((cwd, canonical)))


def _canonical(path: Path) -> Path:
    try:
        return path.resolve(strict=True)
    except (OSError, ValueError):
        return path


def _is_dir(path: Path) -> bool:
    try:
        return path.is_dir()
    except (OSError, ValueError):
        return False


def _is_file(path: Path) -> bool:
    try:
        return path.is_file()
    except (OSError, ValueError):
        return False


def _one_line(path: Path) -> str | None:
    """One decoded line from `path`, or None when it is unreadable or has another shape."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    lines = text.splitlines()
    return lines[0] if len(lines) == 1 else None


def _target(base: Path, text: str) -> Path:
    path = Path(text)
    return path if path.is_absolute() else base / path


_REFUSED = frozenset("(),:*?[]{}\\")


def _refused_char(path: str) -> str | None:
    return next((char for char in path
                 if char in _REFUSED or unicodedata.category(char) == "Cc"), None)


def _carriable_forms(path: Path) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """The written and canonical forms agy's rule grammar can carry, and dropped forms."""
    forms = _forms(str(path))
    kept = tuple(form for form in forms if _refused_char(form) is None)
    return kept, tuple(form for form in forms if form not in kept)


def git_dirs(cwd: str) -> tuple[GitDirs | None, str]:
    """Read one linked worktree's mutually tied git folders without running git.

    A plain checkout, a submodule, a separate git directory, an incomplete or hostile
    link, and any set whose `.git` or common path has no carriable form return None. The
    line names the first link that failed; none of these conditions refuses the launch.
    """
    here = Path(cwd)
    if not here.is_dir():
        return None, f"git: {cwd} is not a folder"
    try:
        canonical_here = here.resolve()
    except (OSError, RuntimeError):
        canonical_here = here
    dotgit = None
    for candidate in (canonical_here, *canonical_here.parents):
        found = candidate / ".git"
        if found.is_symlink():
            return None, f"git: {found} is a symlink, not a worktree .git file"
        if found.is_dir():
            return None, f"git: {found} is a directory, so its git files are already inside"
        if found.is_file():
            dotgit = found
            break
    if dotgit is None:
        return None, f"git: no .git file at or above {cwd}"
    for candidate in (here, *here.parents):
        found = candidate / ".git"
        if found.is_symlink() or found.is_dir() or found.is_file():
            if found.is_file() and _canonical(found) == _canonical(dotgit):
                dotgit = found
            break

    line = _one_line(dotgit)
    if line is None or not line.startswith("gitdir:") or not line.removeprefix(
            "gitdir:").strip():
        return None, f"git: {dotgit} is unreadable or is not one gitdir line"
    gitdir = Path(os.path.normpath(_canonical(_target(
        dotgit.parent, line.removeprefix("gitdir:").strip()))))
    canonical_gitdir = _canonical(gitdir)
    if not _is_dir(canonical_gitdir):
        return None, f"git: {dotgit} names no git directory"
    if not _is_file(canonical_gitdir / "HEAD"):
        return None, f"git: {canonical_gitdir} has no HEAD"

    back_text = _one_line(canonical_gitdir / "gitdir")
    if back_text is None or not back_text.strip():
        return None, f"git: {canonical_gitdir} has no readable gitdir back-pointer"
    back = _target(canonical_gitdir, back_text.strip())
    if _canonical(back) != _canonical(dotgit):
        return None, f"git: {canonical_gitdir}'s gitdir does not point back to {dotgit}"

    common_text = _one_line(canonical_gitdir / "commondir")
    if common_text is None or not common_text.strip():
        return None, f"git: {canonical_gitdir} has no readable commondir"
    common = Path(os.path.normpath(_target(canonical_gitdir, common_text.strip())))
    canonical_common = _canonical(common)
    if not _is_dir(canonical_common):
        return None, f"git: {canonical_gitdir}'s commondir names no directory"
    if not _is_dir(canonical_common / "objects"):
        return None, f"git: {canonical_common} has no objects directory"
    if not _is_dir(canonical_common / "refs"):
        return None, f"git: {canonical_common} has no refs directory"
    if canonical_gitdir.parent != _canonical(canonical_common / "worktrees"):
        return None, (f"git: {canonical_gitdir} is not inside {canonical_common}'s "
                      "worktrees directory")

    dotgit_forms, dropped_dotgit = _carriable_forms(dotgit)
    gitdir_forms, dropped_gitdir = _carriable_forms(gitdir)
    common_forms, dropped_common = _carriable_forms(common)
    if not dotgit_forms:
        return None, f"git: no form of {dotgit} can be carried in a read rule"
    if not common_forms:
        return None, f"git: no form of {common} can be carried in a read rule"
    dropped = (*dropped_dotgit, *dropped_gitdir, *dropped_common)
    dropped_line = ""
    if dropped:
        dropped_line = "; dropped uncarriable form(s) " + ", ".join(dropped)
    line = (f"git: reads {', '.join(dotgit_forms)}, {', '.join(common_forms)}, for this "
            f"launch only{dropped_line}")
    return GitDirs(dotgit_forms, gitdir_forms, common_forms, line), line


def _saved_file(saved: str, env: Mapping[str, str]) -> Path:
    """Place a catalog's absolute or home-relative saved settings path."""
    if saved == "~" or saved.startswith(("~/", "~\\")):
        suffix = saved[2:] if len(saved) > 1 else ""
        return paths.home(env) / suffix
    return Path(saved)


def _same(left: str, right: str, *, is_windows: bool) -> bool:
    if is_windows:
        return ntpath.normcase(left) == ntpath.normcase(right)
    return left == right


def settle(cwd: str, env: Mapping[str, str], trust: catalog.Trust, *,
           is_windows: bool = os.name == "nt") -> tuple[
               Trust, tuple[str, ...], Mapping[str, object]]:
    """Settle a plain harness slot launch's folder trust.

    Returns the launch record, the directory forms to put in its session settings, and
    the saved settings object. A missing file or an unplaceable home is `no-entry` with
    an empty saved object. An existing file that cannot be read as a JSON object, or
    whose trust key is not a list, is `TrustUnsettled`.
    """
    forms = _forms(cwd)
    try:
        path = _saved_file(trust.saved, env)
    except LookupError as exc:
        line = (f"agy's saved settings file {trust.saved} couldn't be placed ({exc}): "
                f"{cwd} runs {TRUSTED} for this launch only, written nowhere")
        return Trust(NO_ENTRY, TRUSTED, line), forms, MappingProxyType({})
    try:
        raw = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        line = (f"{path} does not exist: {cwd} runs {TRUSTED} for this launch only, "
                "written nowhere")
        return Trust(NO_ENTRY, TRUSTED, line), forms, MappingProxyType({})
    except (OSError, UnicodeDecodeError) as exc:
        raise TrustUnsettled(
            "trust", f"agy's settings file {path} can't be read ({exc}): agy would stop "
            "on its own error screen in the slot with no one to see it",
            "fix or remove that file, or launch agy in a terminal") from exc
    try:
        saved = json.loads(raw)
    except ValueError as exc:
        raise TrustUnsettled(
            "trust", f"agy's settings file {path} can't be read ({exc}): agy would stop "
            "on its own error screen in the slot with no one to see it",
            "fix or remove that file, or launch agy in a terminal") from exc
    if not isinstance(saved, dict):
        raise TrustUnsettled(
            "trust", f"agy's settings file {path} can't be read (it is not a JSON "
            "object): agy would stop on its own error screen in the slot with no one to "
            "see it", "fix or remove that file, or launch agy in a terminal")
    entries = saved.get(trust.key, [])
    if not isinstance(entries, list):
        raise TrustUnsettled(
            "trust", f"agy's settings file {path} can't be read ({trust.key} is not a "
            "list): agy would stop on its own error screen in the slot with no one to "
            "see it", "fix or remove that file, or launch agy in a terminal")
    found = next((entry for entry in entries if isinstance(entry, str)
                  and any(_same(entry, form, is_windows=is_windows) for form in forms)),
                 None)
    if found is not None:
        line = (f"your agy settings trust {found} ({path}); the launcher trusts {cwd} "
                "for this launch too")
        return Trust(USERS, TRUSTED, line), forms, MappingProxyType(dict(saved))
    line = (f"{path} does not name {cwd}: it runs {TRUSTED} for this launch only, "
            "written nowhere")
    return Trust(NO_ENTRY, TRUSTED, line), forms, MappingProxyType(dict(saved))


__all__ = ["GitDirs", "TrustUnsettled", "git_dirs", "settle"]
