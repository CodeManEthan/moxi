"""The fleet lead's role and task paths, rendered for the modules installed.

The text is data, `fleet_role.toml` beside this file: paragraphs of the role, then the
five task paths, each made of units (whole sentences) that may need modules, may carry
command items that need modules, and may have a stand-in. `render` turns a set of
installed module names into whole text: a unit whose needs are missing is left out or
replaced by its stand-in, a sentence's command items are joined from the present ones,
and every path heading is shown.

Standard library only. `tagged` is every module the data names, so a caller can walk
each combination of them.
"""

from __future__ import annotations

import importlib.resources
import tomllib
from collections.abc import Collection, Mapping
from functools import cache

#: The data file, in this package.
DATA = "fleet_role.toml"
#: Where a unit's command items go in its text.
ITEMS = "{items}"
#: Where the launcher's owner's name goes in a unit's text.
OWNER = "{launcher_owner}"
#: The owner's name when none is set.
NO_OWNER = "the operator"
#: The longest launcher's owner name `render` takes, in characters.
OWNER_MAX_CHARS = 64
#: What starts the paths.
PATHS_HEADING = "Paths:"


@cache
def data() -> Mapping:
    """The parsed `fleet_role.toml`, read once per process."""
    raw = importlib.resources.files(__package__).joinpath(DATA).read_bytes()
    return tomllib.loads(raw.decode("utf-8"))


def tagged() -> frozenset[str]:
    """Every module a unit, a path or a command item of the data needs."""
    names: set[str] = set()
    for block in (*data().get("role", ()), *data().get("path", ())):
        names.update(block.get("needs", ()))
        for unit in block.get("unit", ()):
            names.update(unit.get("needs", ()))
            for item in unit.get("items", ()):
                names.update(item.get("needs", ()))
    return frozenset(names)


def render(present: Collection[str], *, launcher_owner: str = "") -> str:
    """The role and the paths for the installed module names `present`.

    `launcher_owner` is the name a blocked relaunch goes to; empty reads "the operator".
    Raises `ValueError` for an owner longer than `OWNER_MAX_CHARS` or holding a line
    break."""
    owner = launcher_owner.strip()
    if len(owner) > OWNER_MAX_CHARS or "\n" in owner or "\r" in owner:
        raise ValueError(f"the launcher's owner must be one line of at most "
                         f"{OWNER_MAX_CHARS} characters")
    have = frozenset(present)
    paragraphs = [_units(p, have, owner or NO_OWNER) for p in data().get("role", ())]
    lines = [PATHS_HEADING]
    for path in data().get("path", ()):
        lines.append(f"- **{path['name']}.** {_units(path, have, owner or NO_OWNER)}")
    return "\n\n".join([p for p in paragraphs if p] + ["\n".join(lines)])


def _units(block: Mapping, have: frozenset[str], owner: str) -> str:
    if not _met(block, have):
        return block.get("stand_in", "")
    texts = []
    for unit in block.get("unit", ()):
        if not _met(unit, have):
            if unit.get("stand_in"):
                texts.append(unit["stand_in"])
            continue
        text = unit["text"].replace(OWNER, owner)
        if ITEMS in text:
            items = [i["text"] for i in unit.get("items", ()) if _met(i, have)]
            text = (text.replace(ITEMS, f"({', '.join(items)})") if items
                    else text.replace(f" {ITEMS}", ""))
        texts.append(text)
    return " ".join(texts)


def _met(entry: Mapping, have: frozenset[str]) -> bool:
    return all(name in have for name in entry.get("needs", ()))


__all__ = ["DATA", "NO_OWNER", "OWNER_MAX_CHARS", "PATHS_HEADING", "data", "render",
           "tagged"]
