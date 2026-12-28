"""Read Grok's saved folder trust before setting trust for one launch.

A missing record, a missing entry or a saved yes allows launch-time trust. A saved
no or an unreadable record leaves the decision to Grok and gives the launch a line
to show. Grok needs an absolute home to use its trust store. Only entries for Grok's
project key are checked. The record is read only.
"""

from __future__ import annotations

import stat
import tomllib
from collections.abc import Mapping
from pathlib import Path

from moxi import harnesses, paths


TRUST_FILE = "trusted_folders.toml"


def _same_dir(left: Path, right: Path) -> bool:
    try:
        return left.samefile(right)
    except (OSError, ValueError):
        return False


def _worktree_main(dot_git: Path) -> Path | None:
    """The main checkout named by a linked worktree's Git files, if it has one."""
    try:
        marker = dot_git.read_text(encoding="utf-8").strip()
        prefix, sep, target = marker.partition(":")
        if prefix != "gitdir" or not sep or not target.strip():
            return None
        git_dir = (dot_git.parent / target.strip()).resolve(strict=True)
        common = (git_dir / "commondir").read_text(encoding="utf-8").strip()
        common_dir = (git_dir / common).resolve(strict=True)
    except (OSError, RuntimeError, UnicodeError, ValueError):
        return None
    if common_dir.name == ".git":
        return common_dir.parent
    return None


def trust_key(working_dir: Path, home: Path) -> Path:
    """Grok's key for a launch, based on its real path and nearest Git marker."""
    here = working_dir.resolve(strict=True)
    for parent in (here, *here.parents):
        dot_git = parent / ".git"
        if dot_git.is_dir():
            root = parent
        elif dot_git.is_file():
            root = _worktree_main(dot_git) or parent
        else:
            continue
        if root.parent == root or _same_dir(root, home):
            return here
        return root
    return here


def hold_line(cwd: str, env: Mapping[str, str]) -> str | None:
    """The line explaining why to omit launch-time trust, or None to set it."""
    working_dir = Path(cwd)
    try:
        grok_dir = harnesses.own_dir("grok", env)
    except LookupError:
        return f"Grok's {TRUST_FILE} can't be located. Grok decides folder trust."
    assert grok_dir is not None
    if not grok_dir.is_absolute():
        return (f"Grok's trust record can't be read ({grok_dir / TRUST_FILE}). "
                "Grok needs an absolute home for its trust store. Grok decides folder trust.")
    record = grok_dir / TRUST_FILE
    unreadable = f"Grok's trust record can't be read ({record}). Grok decides folder trust."
    try:
        if not stat.S_ISREG(record.stat().st_mode):
            return unreadable
        saved = tomllib.loads(record.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return unreadable if record.is_symlink() else None
    except (OSError, UnicodeError, ValueError):
        return unreadable

    entries = saved.get("folders", {})
    if not isinstance(entries, dict):
        return unreadable
    if not entries:
        return None
    try:
        key = trust_key(working_dir, paths.home(env))
    except (LookupError, OSError, RuntimeError, ValueError):
        return unreadable

    line = None
    for name, entry in entries.items():
        entry_dir = Path(name)
        if not entry_dir.is_absolute() or not _same_dir(entry_dir, key):
            continue
        trusted = entry.get("trusted") if isinstance(entry, dict) else None
        if trusted is False:
            return f"Grok holds this folder as untrusted ({record}). Grok decides folder trust."
        if trusted is not True:
            line = unreadable
    return line
