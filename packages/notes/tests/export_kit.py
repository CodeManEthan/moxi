"""Helpers for the export tests: a notes repo with a project folder, a bare origin and a
clone of it, and a row of the exports table."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from moxi_notes import exports

from gate_kit import notes_repo, sh, write
from notes_kit import git, home, moxi_cmd


def commit_notes(root: Path, message: str = "notes") -> None:
    """Commit everything in the notes repo by plain git, around any gate, as a note
    committed before the gates existed was."""
    sh(root, "add", "-A")
    sh(root, "commit", "-q", "--no-verify", "-m", message)


def commit_tree_files(root: Path, files: dict[str, str], message: str = "plumbing") -> None:
    """Commit `files` on top of the notes repo's `HEAD` by git plumbing alone, so the
    commit can hold names this system's working tree can't (`con.md`, or two names that
    differ only by case)."""

    def plumb(*args: str, data: bytes = b"") -> str:
        done = subprocess.run(["git", *args], cwd=root, input=data, capture_output=True,
                              timeout=60, check=True)
        return done.stdout.decode("utf-8").strip()

    def tree(base: str | None, entries: dict) -> str:
        lines = {}
        if base:
            for line in plumb("ls-tree", base).splitlines():
                meta, _, name = line.partition("\t")
                lines[name] = meta
        for name, value in entries.items():
            if isinstance(value, dict):
                old = lines.get(name, "").split()
                old_tree = old[2] if old[1:2] == ["tree"] else None
                lines[name] = f"040000 tree {tree(old_tree, value)}"
            else:
                blob = plumb("hash-object", "-w", "--stdin", data=value.encode("utf-8"))
                lines[name] = f"100644 blob {blob}"
        body = "".join(f"{meta}\t{name}\n" for name, meta in lines.items())
        return plumb("mktree", data=body.encode("utf-8"))

    nested: dict = {}
    for path, text in files.items():
        *dirs, name = path.split("/")
        here = nested
        for d in dirs:
            here = here.setdefault(d, {})
        here[name] = text
    head = plumb("rev-parse", "HEAD")
    sha = plumb("commit-tree", tree(f"{head}^{{tree}}", nested), "-p", head, "-m", message)
    plumb("update-ref", "HEAD", sha)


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
    from moxi_notes import spec

    root = notes_repo()
    spec.ensure_saved(spec.build())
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


__all__ = ["commit_notes", "commit_tree_files", "origin_and_clone", "set_row", "row", "world", "exported",
           "marker", "home"]
