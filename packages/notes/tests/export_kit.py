"""Helpers for the export tests: a notes repo with a project folder, a bare origin and a
clone of it, and a row of the exports table."""

from __future__ import annotations

import json
from pathlib import Path

from moxi_notes import exports

from gate_kit import notes_repo, sh, write
from notes_kit import git, home, moxi_cmd


def commit_notes(root: Path, message: str = "notes") -> None:
    """Commit everything in the notes repo by plain git, around any gate, as a note
    committed before the gates existed was."""
    sh(root, "add", "-A")
    sh(root, "commit", "-q", "--no-verify", "-m", message)


def origin_and_clone(tmp_path: Path, name: str = "api") -> tuple[Path, Path]:
    """A bare repo standing for the export's private repo, and a clone of it."""
    origin = tmp_path / "remote" / f"{name}.git"
    origin.parent.mkdir(parents=True, exist_ok=True)
    git("init", "-q", "--bare", str(origin))
    clone = tmp_path / "exports" / name
    clone.parent.mkdir(parents=True, exist_ok=True)
    git("clone", "-q", str(origin), str(clone))
    return origin, clone


def set_row(name: str, **fields) -> None:
    parts = []
    for key, value in fields.items():
        parts.append(f"{key} = {json.dumps(value) if not isinstance(value, bool) else str(value).lower()}")
    code, out, err = moxi_cmd("config", "set", "notes", f"exports.{name}",
                              "{ " + ", ".join(parts) + " }")
    assert code == 0, out + err


def row(name: str):
    return exports.find(name)


def world(tmp_path: Path, files: dict[str, str] | None = None) -> tuple[Path, Path, Path]:
    """The notes repo with `work/api`'s files committed, an origin and clone for row
    `api`, and the row. Returns (notes root, origin, clone)."""
    root = notes_repo()
    for name, text in (files or {"work/api/plan.md": "the plan\n"}).items():
        write(root, name, text)
    commit_notes(root)
    origin, clone = origin_and_clone(tmp_path)
    set_row("api", folder="work/api", clone=str(clone))
    return root, origin, clone


def exported(clone: Path) -> set[str]:
    """The files under the clone's work tree, `.git` aside."""
    return {p.relative_to(clone).as_posix() for p in clone.rglob("*")
            if p.is_file() and ".git" not in p.relative_to(clone).parts}


def marker(clone: Path) -> dict:
    return json.loads((clone / "moxi-notes-export.json").read_text(encoding="utf-8"))


__all__ = ["commit_notes", "origin_and_clone", "set_row", "row", "world", "exported",
           "marker", "home"]
