"""Folder trust for plain harness slot launches, read from saved JSON and settled in a
session-only settings object.

The saved settings file is read only. The launch trusts exactly its working directory
and, when different, its canonical path. `settle` records whether the user's saved list
already names either form and returns both the record and the forms the composer adds to
the launch's inline settings object.
"""

from __future__ import annotations

import json
import ntpath
import os
from collections.abc import Mapping
from pathlib import Path

from moxi import paths

from . import catalog
from .codex_trust import NO_ENTRY, TRUSTED, USERS, Trust


class TrustUnsettled(catalog.Refused):
    """A slot launch whose folder trust cannot be settled before the harness starts."""

    code = "trust-unsettled"


def _forms(cwd: str) -> tuple[str, ...]:
    """The launch directory and its distinct canonical path, in that order."""
    try:
        canonical = str(Path(cwd).resolve())
    except OSError:
        canonical = cwd
    return tuple(dict.fromkeys((cwd, canonical)))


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
           is_windows: bool = os.name == "nt") -> tuple[Trust, tuple[str, ...]]:
    """Settle a plain harness slot launch's folder trust.

    Returns the launch record and the directory forms to put in its session settings.
    A missing file or an unplaceable home is `no-entry`. An existing file that cannot
    be read as a JSON object, or whose trust key is not a list, is `TrustUnsettled`.
    """
    forms = _forms(cwd)
    try:
        path = _saved_file(trust.saved, env)
    except LookupError as exc:
        line = (f"agy's saved settings file {trust.saved} couldn't be placed ({exc}): "
                f"{cwd} runs {TRUSTED} for this launch only, written nowhere")
        return Trust(NO_ENTRY, TRUSTED, line), forms
    try:
        raw = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        line = (f"{path} does not exist: {cwd} runs {TRUSTED} for this launch only, "
                "written nowhere")
        return Trust(NO_ENTRY, TRUSTED, line), forms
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
        return Trust(USERS, TRUSTED, line), forms
    line = (f"{path} does not name {cwd}: it runs {TRUSTED} for this launch only, "
            "written nowhere")
    return Trust(NO_ENTRY, TRUSTED, line), forms


__all__ = ["TrustUnsettled", "settle"]
