"""A project's bookkeeping files: the paths a gate leaves out when it counts the paths two
changes share.

The list is a project's `[projects.<key>.bookkeeping]` table, and this module is the only
code that reads it. Every key is a list, and every key defaults to empty, so a project
with no table, or an empty one, has no bookkeeping files and every gate reads as it would
without the list:

- `paths`: globs of bookkeeping files, relative to the repo's root, with `/`, such as a
  package's CHANGELOG or README, a renames list, a build stamp or an allow file. A glob is
  matched as `drift.is_shared` matches one: with no `/` against a path's last part, with a
  `/` against the whole path.
- `version_only`: repo-relative paths, each bookkeeping on one side of a change only when
  that side's diff of it changes nothing but version lines (`is_version_only`). The form
  fits a TOML lockfile (uv, Cargo, poetry), which mirrors the version each member's own
  manifest sets; it never matches `package-lock.json`'s JSON, so naming that file does
  nothing.
- `checked_lockfiles`: the lockfiles the project's declared check enforces, each a name of
  `drift.LOCKFILES`, matched as a glob with no `/` is. Only the lander's carry reads it: a
  lockfile the merge check enforces leaves the carry's count whatever its diff.

`ignored` gives the paths of one side's change that are bookkeeping on that side, and
`checked_lockfiles` the names the table lists. The config check (`settings`) holds the
table to these keys.

**The legacy key.** A project's `drift_ignore`, the drift gate's own list before this
table, is read as more globs of `paths` (`table`), in every gate that reads the table.
Nothing refuses it: `moxi config rounds check` and the doctor warn about each project that
still sets it (`legacy_notes`), with the fix, moving its globs to `bookkeeping.paths`.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from . import drift
from . import settings as own
from .gitreads import Git, GitError

#: The table's name in a project's settings, and its keys.
KEY = "bookkeeping"
KEYS = ("paths", "version_only", "checked_lockfiles")
#: The legacy key, read as more globs of `paths`.
LEGACY_KEY = "drift_ignore"

#: A line a version-only diff may add or remove: `version = "<text>"`, leading spaces
#: allowed.
_VERSION_LINE = re.compile(r'[ \t]*version = "[^"]*"[ \t]*')


def table(settings, repo: str) -> dict[str, list[str]]:
    """The project `repo`'s bookkeeping table, every key present: a copy, each key empty
    where the table leaves it out or the project has none. `paths` ends with the globs
    of a legacy `drift_ignore` (`legacy`) it does not already hold."""
    found = own.build_setting(settings, repo, KEY) or {}
    read = {key: [str(one) for one in found.get(key, ())] for key in KEYS}
    read["paths"] = list(dict.fromkeys((*read["paths"], *legacy(settings, repo))))
    return read


def legacy(settings, repo: str) -> tuple[str, ...]:
    """The globs of the project `repo`'s legacy `drift_ignore`; none where it sets none."""
    return tuple(str(one) for one in own.build_setting(settings, repo, LEGACY_KEY) or ())


def legacy_notes(settings) -> list[str]:
    """A warning for each project that still sets `drift_ignore`, with its fix."""
    return [f"warning: [projects.{repo}] sets {LEGACY_KEY}, which is read as more globs "
            f"of {KEY}.paths; fix: move its globs to {KEY}.paths and remove {LEGACY_KEY}"
            for repo in sorted(settings["projects"]) if legacy(settings, repo)]


def checked_lockfiles(settings, repo: str) -> tuple[str, ...]:
    """The names of the lockfiles the project `repo`'s declared check enforces, as its
    table lists them; none when it lists none."""
    return tuple(table(settings, repo)["checked_lockfiles"])


def ignored(git: Git, settings, repo: str, paths: Iterable[str], base: str,
            head: str) -> tuple[str, ...]:
    """The paths of `paths`, one side's changed paths between `base` and `head`, that are
    bookkeeping on that side: a glob of the table's `paths` matches it, or `version_only`
    names it and that side's diff of it is version-only. Sorted, each once."""
    found = table(settings, repo)
    return of_side(git, paths, base, head, globs=found["paths"],
                   version_only=found["version_only"])


def of_side(git: Git, paths: Iterable[str], base: str, head: str, *,
            globs: Iterable[str], version_only: Iterable[str]) -> tuple[str, ...]:
    """The paths of `paths`, one side's changed paths between `base` and `head`, that a
    glob of `globs` matches or that `version_only` names with a version-only diff on that
    side (`is_version_only`). Sorted, each once. `ignored` reads a project's table
    through it, and the drift gate its own sides."""
    globs, named = tuple(globs), set(version_only)
    return tuple(sorted(
        path for path in set(paths)
        if drift.is_shared(path, globs)
        or (path in named and is_version_only(git, path, base, head))))


def is_version_only(git: Git, path: str, base: str, head: str) -> bool:
    """Whether the diff of `path` between `base` and `head` adds or removes at least one
    line and every line it adds or removes is a `version = "<text>"` line. A diff git
    gives no lines for (a binary file, a mode change) or can't give at all is not, nor is
    one that is not UTF-8."""
    try:
        said = git._run("diff-tree", "-p", "-U0", "--no-renames", "--no-textconv",
                        base, head, "--", path)[1]
    except (GitError, UnicodeDecodeError):
        return False
    changed = 0
    in_hunk = False
    for line in said.splitlines():
        if line.startswith(("@@", "diff ")):
            in_hunk = line.startswith("@@")
            continue
        if not in_hunk or not line.startswith(("+", "-")):
            continue
        if not _VERSION_LINE.fullmatch(line[1:].rstrip("\r")):
            return False
        changed += 1
    return changed > 0


__all__ = ["KEY", "KEYS", "LEGACY_KEY", "checked_lockfiles", "ignored", "is_version_only",
           "legacy", "legacy_notes", "of_side", "table"]
