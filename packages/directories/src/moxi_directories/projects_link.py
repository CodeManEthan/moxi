"""directories' link with projects, which is optional: default project directories and the
remove refusal.

projects reads this module through its `moxi.projects` entry-point group, at interface 4:

- `prepare(fields)` fills each enabled directory kind's computed relative path for a new
  project's root (`code/alpha`, not `~/media/code/alpha`), so moving the code keeps its
  folder and moving the directory kind's root takes the folder with it.
- `refuse_remove(project)` refuses while removing the row would move where any enabled
  directory kind's folder is found and that folder holds files, with the fix.

With no archives, every function does local reads only: no subprocess, no network, no
writes. A kind with archives is tested by the core's archive answer before a project
root or a place folder is read. This package never imports projects; directories reaches
it only through `moxi.modules`. `prepare` raises `ValueError` when a project root is at,
below or above an archive, so projects stops the add before anything reads that root.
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
    root, for any directory kind the user left unset in `dirs`.

    A project root at, below or above an archive raises `ValueError` before any folder
    is read; projects reports it as directories' and adds nothing. A held kind is not
    given a default."""
    import moxi.paths
    from moxi.archives import archive_related

    root_dir = fields.get("root")
    if not root_dir:
        return None
    try:
        home_dir = str(moxi.paths.home())
    except LookupError:
        return None
    existing = fields.get("dirs") or {}
    anchor_dir = os.path.normpath(os.fspath(root_dir))
    found = kinds.read()
    for dir_kind in found:
        for archive in dir_kind.archives:
            if archive_related(anchor_dir, os.fspath(archive)):
                raise ValueError(
                    f"the project root {anchor_dir} overlaps the archive {archive} of "
                    f"directory kind {dir_kind.name}; give a root apart from that "
                    f"archive, or remove it from kinds.{dir_kind.name}.archives")
    defaults: dict[str, str] = {}
    for dir_kind in found:
        if not dir_kind.enabled or dir_kind.is_held or dir_kind.name in existing:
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


def _project_place(dir_kind, project) -> tuple[str, ...]:
    """The names below `dir_kind`'s root for `project`, by text, with no archive read."""
    from .guard import item_parts, owned, spelling

    named = (getattr(project, "dirs", None) or {}).get(dir_kind.name)
    if named:
        text = os.path.expanduser(os.fspath(named))
        spell = spelling(text)
        if spell == "relative":
            return item_parts(text)
        if spell == "absolute":
            own = owned(dir_kind, text)
            if own is not None:
                return own[1]
            from moxi.archives import archive_below

            under_root = archive_below(os.path.normpath(text), os.fspath(dir_kind.root))
            if under_root is not None:
                return under_root
    try:
        import moxi.paths

        home_dir = str(moxi.paths.home())
    except LookupError:
        return ()
    return lookup.below(os.path.normpath(project.root), home_dir, real=False) or ()


def _archive_remove_reason(project) -> str | None:
    """A refusal when an archive may still hold `project`'s files, or None.

    With no archives this returns None and tests nothing. A held archive that the
    project path overlaps is refused without a test. Other archives are tested together,
    then each answering place is listed."""
    from moxi.archives import archive_related

    from . import guard

    found = [dir_kind for dir_kind in kinds.read() if dir_kind.enabled]
    if not any(dir_kind.archives for dir_kind in found):
        return None
    root_dir = os.path.normpath(project.root)
    row_dirs = getattr(project, "dirs", None) or {}
    for dir_kind in found:
        if not dir_kind.is_held:
            continue
        paths = [root_dir]
        named = row_dirs.get(dir_kind.name)
        if isinstance(named, str) and named:
            paths.append(os.path.normpath(os.path.expanduser(named)))
        for archive in dir_kind.archives:
            archive_text = os.fspath(archive)
            if any(archive_related(path, archive_text) for path in paths):
                return (f"project {project.key}'s path overlaps the held archive "
                        f"{archive}; move the items, make the archive answer, or remove "
                        f"it from kinds.{dir_kind.name}.archives")
    pairs = [(dir_kind.name, os.fspath(archive)) for dir_kind in found
             if not dir_kind.is_held for archive in dir_kind.archives]
    answers = guard.judge(pairs, wait_s=guard.answer_wait_s()) if pairs else {}
    reasons = []
    for dir_kind in found:
        if dir_kind.is_held:
            continue
        place = _project_place(dir_kind, project)
        for archive in dir_kind.archives:
            archive_text = os.fspath(archive)
            answer = answers.get(archive_text)
            if answer is None or not answer.ok:
                reason = answer.reason if answer is not None else "not tested"
                reasons.append(
                    f"project {project.key}'s {dir_kind.name} archive {archive} is "
                    f"offline ({reason}); make the archive answer, or remove it from "
                    f"kinds.{dir_kind.name}.archives")
                continue
            target = guard.join_place(archive, place)
            if not os.path.isdir(target):
                continue
            count = _files_in(target)
            if count:
                reasons.append(
                    f"project {project.key}'s {dir_kind.name} archive folder {target} "
                    f"holds {_plural(count, 'file')}; move the items, or remove "
                    f"{archive} from kinds.{dir_kind.name}.archives")
    return "; ".join(reasons) if reasons else None


def refuse_remove(project) -> str | None:
    """One sentence when removing `project` would move where any enabled directory kind's
    folder is found while that folder holds files, or an archive may still hold them;
    else None."""
    found = [dir_kind for dir_kind in kinds.read() if dir_kind.enabled]
    held = [dir_kind for dir_kind in found if dir_kind.is_held]
    archive_reason = _archive_remove_reason(project)
    if held:
        if archive_reason:
            return archive_reason
        names = ", ".join(dir_kind.name for dir_kind in held)
        return (f"directory kind {names} is held, so its folders were not read; fix it "
                f"with moxi config set directories before removing {project.key}")
    if archive_reason is not None and "is offline" in archive_reason:
        return archive_reason
    root_dir = os.path.normpath(project.root)
    cached: list[str] = []

    def without_anchor() -> str:
        if not cached:
            cached.append(lookup.git_top(root_dir) or root_dir)
        return cached[0]

    row_dirs = getattr(project, "dirs", None) or {}
    reasons: list[str] = []
    for dir_kind in found:
        if dir_kind.is_held:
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
    if archive_reason:
        reasons.insert(0, archive_reason)
    return "; ".join(reasons) if reasons else None


__all__ = [
    "INTERFACE",
    "prepare",
    "refuse_remove",
]
