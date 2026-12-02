"""The skills Codex brings itself, read from Codex's own folder for them.

Codex keeps the skills it ships with under `skills/.system` in its home
(`moxi_loadout.harness.codex_home`: `$CODEX_HOME`, else `.codex` in the home folder, on
every system). That folder is Codex's own layout, which loadout neither writes nor
places into: the strays leave it out, as they leave out every dotted name.

`find(env)` gives one `CodexSkill` for each entry of that folder that is a folder holding
a `SKILL.md` file, by name: its `name` (the folder's name), its `path` (the folder) and its
`description`, the `description` its `SKILL.md` frontmatter gives as text, else None.
What isn't laid out that way gives nothing and never breaks the read: a home folder
nothing places, a `skills/.system` that is absent, empty, unreadable or a file, an entry
that is a file, a folder without `SKILL.md` (or with a `SKILL.md` that is no file), and a
dotted name. A `SKILL.md` whose frontmatter can't be read (none, not YAML, not UTF-8, nested too
deep for the YAML reader, or anything else that fails its read) or has no text
`description` still lists its skill, with no description. Reads only.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

#: Where Codex keeps the skills it brings, under its home.
SYSTEM_DIR = ("skills", ".system")
#: The file that makes a folder a skill.
SKILL_FILE = "SKILL.md"


@dataclass(frozen=True)
class CodexSkill:
    """One skill Codex brings itself."""

    name: str
    path: str
    description: str | None

    def as_json(self) -> dict:
        return {"name": self.name, "path": self.path, "description": self.description}


def system_dir(env: Mapping[str, str] | None = None) -> Path:
    """The folder Codex keeps the skills it brings in; `LookupError` when nothing places a
    home folder and `CODEX_HOME` is unset."""
    from moxi_loadout import harness

    return harness.codex_home(env).joinpath(*SYSTEM_DIR)


def find(env: Mapping[str, str] | None = None) -> list[CodexSkill]:
    """Every skill Codex brings itself, by name; none when the folder isn't laid out as
    the module's docs say. `env` is the environment Codex's home is read from
    (`os.environ` without one)."""
    try:
        skills_dir = system_dir(env)
        names = sorted(os.listdir(skills_dir))
    except (LookupError, OSError):
        return []
    out: list[CodexSkill] = []
    for name in names:
        if name.startswith("."):
            continue
        skill_dir = skills_dir / name
        md = skill_dir / SKILL_FILE
        try:
            if not (skill_dir.is_dir() and md.is_file()):
                continue
        except OSError:
            continue
        out.append(CodexSkill(name, os.fspath(skill_dir), _description(md)))
    return out


def _description(md: Path) -> str | None:
    """The `description` `md`'s frontmatter gives as text, else None."""
    from moxi_loadout import convert

    try:
        fields, _ = convert.read(md)
    except Exception:  # noqa: BLE001 - a description that can't be read is None, never an error
        return None
    found = fields.get("description")
    return found if isinstance(found, str) else None


__all__ = ["SYSTEM_DIR", "SKILL_FILE", "CodexSkill", "system_dir", "find"]
