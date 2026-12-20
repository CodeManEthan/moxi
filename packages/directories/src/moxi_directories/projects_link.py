"""directories' link with projects, which is optional: default project directories and the
remove refusal.

projects reads this module through its `moxi.projects` entry-point group, at interface 4:

- `prepare(fields)` fills each enabled directory kind's computed relative path for a new
  project's root (`code/alpha`, not `~/media/code/alpha`), so moving the code keeps its
  folder and moving the directory kind's root takes the folder with it.
- `refuse_remove(project)` refuses while removing the row would move where any enabled
  directory kind's folder is found and that folder holds files, with the fix.

Every function does local reads only: no subprocess, no network, no writes. This package
never imports projects; directories reaches it only through `moxi.modules`.
"""

from __future__ import annotations

import os

from . import kinds, lookup

#: The version of projects' contribution contract this module implements.
INTERFACE = 4


def _relative_for(anchor_dir: str, dir_kind, home_dir: str) -> str | None:
    """`anchor_dir`'s path below `home_dir` as a relative path for `dir_kind`, or None
    when `anchor_dir` is excluded, inside the directory kind's root, or not strictly
    under `home_dir`."""
    rel = lookup.below(anchor_dir, home_dir)
    if not rel:
        return None
    if lookup.under(anchor_dir, dir_kind.root) or any(
            lookup.under(anchor_dir, ex) for ex in dir_kind.exclude):
        return None
    return os.path.join(*rel)


def prepare(fields) -> dict | None:
    """Default each enabled directory kind's computed relative path for a new project's
    root, for any directory kind the user left unset in `dirs`."""
    import moxi.paths

    root_dir = fields.get("root")
    if not root_dir:
        return None
    try:
        home_dir = str(moxi.paths.home())
    except LookupError:
        return None
    existing = fields.get("dirs") or {}
    anchor_dir = os.path.normpath(os.fspath(root_dir))
    defaults: dict[str, str] = {}
    for dir_kind in kinds.read():
        if not dir_kind.enabled or dir_kind.name in existing:
            continue
        rel = _relative_for(anchor_dir, dir_kind, home_dir)
        if rel is not None:
            defaults[dir_kind.name] = rel
    return {"dirs": defaults} if defaults else None


def _files_in(target_dir) -> int:
    """How many files `target_dir` holds, at any depth; links are not followed."""
    count = 0
    for _here, _subdirs, files in os.walk(target_dir):
        count += len(files)
    return count


def _plural(count: int, word: str) -> str:
    return f"{count} {word}" + ("" if count == 1 else "s")


def _same_dir(first_dir, second_dir) -> bool:
    return lookup.under(first_dir, second_dir) and lookup.under(second_dir, first_dir)


def refuse_remove(project) -> str | None:
    """One sentence when removing `project` would move where any enabled directory kind's
    folder is found while that folder holds files; else None."""
    root_dir = os.path.normpath(project.root)
    cached: list[str] = []

    def without_anchor() -> str:
        if not cached:
            cached.append(lookup.git_top(root_dir) or root_dir)
        return cached[0]

    row_dirs = getattr(project, "dirs", None) or {}
    reasons: list[str] = []
    for dir_kind in kinds.read():
        if not dir_kind.enabled:
            continue
        with_row = lookup.resolve(dir_kind, root_dir, project, None, lambda: root_dir)
        if with_row.dir is None:
            continue
        without = lookup.resolve(dir_kind, root_dir, None, None, without_anchor)
        if without.dir is not None and _same_dir(with_row.dir, without.dir):
            continue
        files = _files_in(with_row.dir)
        if not files:
            continue
        moves = (f"moves its sessions' {dir_kind.name} directory to {without.dir}"
                 if without.dir is not None
                 else f"leaves its sessions with no {dir_kind.name} directory")
        fix = (f"move them, or clear it first: moxi projects set {project.key} "
               f"--no-dir {dir_kind.name}"
               if row_dirs.get(dir_kind.name) else "move them first")
        reasons.append(
            f"project {project.key}'s {dir_kind.name} directory {with_row.dir} holds "
            f"{_plural(files, 'file')}; removing {project.key} {moves}; {fix}")
    return "; ".join(reasons) if reasons else None


__all__ = [
    "INTERFACE",
    "prepare",
    "refuse_remove",
]
