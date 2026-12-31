"""What `moxi install` and `moxi uninstall` hold uv to: no Moxi module that stays goes back.

uv solves a request with the versions the index has, so an extra no current release can
bring sends it back to an older release, or to the empty `0.0.0` that holds a name on
PyPI, and what was here is gone. The resolving call therefore carries one version
constraint per Moxi distribution, in the constraints file the caller writes:

- one installed here, at its version or above and never `0.0.0`. uv takes an installed
  version that fits without asking the index for it, so a version the index doesn't have
  meets its own floor;
- one not installed here that is asked for or is in the catalogue: never `0.0.0`;
- none for a distribution whose requirement names its source (a URL or an editable
  folder), since the person said which one they want; none for one the person's own pin
  shuts the installed version out of; and none for one that is here as `0.0.0`.

A constraint never adds a distribution to the install. uv writes the constraints of a
`uv tool install` into the tool's receipt, as versions, and `uv tool upgrade` keeps to them
and writes them back. So the receipt holds one floor for each module here
(`settle_receipt`): an upgrade to a core that an installed module doesn't take yet leaves
both as they are, rather than taking the module to its placeholder. A floor is known by its
form (`is_floor`), so each call replaces those it finds and none piles up.
"""

from __future__ import annotations

import os
from collections.abc import Iterable, Mapping
from pathlib import Path

from . import _sources
from .cli import normalize

#: The version of the empty distribution that holds a module's name on PyPI.
PLACEHOLDER = "0.0.0"

#: uv's own variable for constraints files, which a `--constraints` option replaces.
CONSTRAINT_ENV = "UV_CONSTRAINT"


def versions() -> dict[str, str]:
    """The version of each Moxi distribution installed in the environment this process
    runs in, a third-party module's included, by normalized name, read from disk now."""
    import importlib
    from importlib.metadata import distributions

    importlib.invalidate_caches()
    found: dict[str, str] = {}
    for dist in distributions():
        name = dist.metadata["Name"] if dist.metadata else None
        if not isinstance(name, str) or normalize(name) in found:
            continue
        if _sources.is_moxi_distribution(name) or any(
                entry.group == "moxi.modules" for entry in dist.entry_points):
            found[normalize(name)] = dist.version
    return found


def floors(reqs: Iterable, have: Mapping[str, str], pins: Iterable = ()) -> list[str]:
    """The constraint lines for a call that installs `reqs` (`moxi.install.Req`s) where
    `have` (`versions`) is installed. `pins` are the person's own constraints and
    overrides, which count as `reqs`' version ranges do."""
    reqs = list(reqs)
    sourced = {req.key for req in reqs if req.url or req.editable}
    asked = {req.key for req in reqs if _sources.is_moxi_distribution(req.name)}
    ranges = [req for req in [*reqs, *pins] if req.specifier]
    lines = []
    for name in sorted({*_sources.workspace_distributions(), *asked, *have} - sourced):
        if name not in have:
            lines.append(f"{name}!={PLACEHOLDER}")
            continue
        floor = _public(have[name])
        if floor in (None, PLACEHOLDER) or any(
                req.key == name and not _admits(req.specifier, have[name])
                for req in ranges):
            continue
        lines.append(f"{name}>={floor},!={PLACEHOLDER}")
    return lines


def _public(version: str) -> str | None:
    """`version` without its local part, which a `>=` can't carry; None when it isn't a
    version."""
    from ._vendor.packaging.version import InvalidVersion, Version

    try:
        return Version(version).public
    except InvalidVersion:
        return None


def _admits(specifier: str, version: str) -> bool:
    from ._vendor.packaging.specifiers import InvalidSpecifier, SpecifierSet

    try:
        return SpecifierSet(specifier).contains(version, prereleases=True)
    except InvalidSpecifier:
        return True


def is_floor(entry: object) -> bool:
    """Whether a constraint of a uv receipt is one of `floors`' lines: `!=0.0.0`, alone or
    with one `>=`."""
    if not isinstance(entry, dict) or set(entry) != {"name", "specifier"}:
        return False
    parts = str(entry["specifier"]).replace(" ", "").split(",")
    rest = [part for part in parts if part != f"!={PLACEHOLDER}"]
    return len(rest) < len(parts) and (
        not rest or len(rest) == 1 and rest[0].startswith(">="))


def constraint_files() -> list[str]:
    """The constraints files the person's `UV_CONSTRAINT` names, to give beside Moxi's
    own, since uv reads the variable only where no `--constraints` is given."""
    return os.environ.get(CONSTRAINT_ENV, "").split()


def settle_receipt(path: Path, *, python: tuple[str | None] | None = None) -> None:
    """Bring the floors in the uv receipt at `path` to what is installed now: one for each
    distribution a floor names that is here, at its version, and no other. The person's
    own constraints stay. With `python`, the receipt's `python` goes back to that one value
    (None for no such key). A receipt that can't be edited keeps what uv wrote, whose
    floors hold no newer version back."""
    import tomllib

    from . import files, paths

    try:
        tool = tomllib.loads(path.read_text(encoding="utf-8"))["tool"]
        held = tool.get("constraints") or []
        now = {name: _public(version) for name, version in versions().items()}
        settled = [entry for entry in held if not is_floor(entry)]
        for name in dict.fromkeys(normalize(e["name"]) for e in held if is_floor(e)):
            if now.get(name) not in (None, PLACEHOLDER):
                settled.append({"name": name, "specifier": f"!={PLACEHOLDER},>={now[name]}"})
        wanted = {"constraints": settled or None} if settled != held else {}
        if python is not None and tool.get("python") != python[0]:
            wanted["python"] = python[0]
        if not wanted:
            return
        lock = paths.core().state_dir() / f"{path.name}.lock"
        with files.edit_toml(path, lock=lock) as document:
            for key, value in wanted.items():
                if value is None:
                    del document["tool"][key]
                else:
                    document["tool"][key] = files.toml_item(value)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return


__all__ = ["CONSTRAINT_ENV", "PLACEHOLDER", "constraint_files", "floors", "is_floor",
           "settle_receipt", "versions"]
