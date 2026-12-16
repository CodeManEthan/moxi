"""Where a session's folder of each directory kind is: the lookup.

`kind_dir(name, path)` answers with a `Resolution(dir, rule, warning)` for a session in
`path`, an absolute path. `dir` is a `Path`, or None: no folder of that kind, no start
line. `kind_dirs(path)` gives every enabled kind's `Resolution`, by kind name in kind
order, from one read of projects. The lookup never creates a folder and starts no
process.

The words used below. *home* is the home folder (`moxi.paths.home()`); a kind's *root*
and `exclude` folders are its settings, `~` expanded. "A is under B" (B itself
included) compares the case-folded (`os.path.normcase`) absolute spellings of A and B,
and of each one's real path; any of the four pairs that matches by path parts counts, so
a symlinked home or root resolves and Windows compares without case.

The rules, first answer wins (each answer's `rule` is the name in brackets):

1. [project] With projects installed, the project `path` is in (`for_path`). A row that
   names its own folder for the kind in a `dirs` mapping answers with it: an absolute
   folder as stored, a relative one joined to the kind's root as it stands now. When
   projects can't be read, the rules go on with a warning.
2. [excluded] `path` under one of the kind's `exclude` folders: None.
3. [inside] `path` under the kind's root: `path` itself.
4. [computed] The anchor is the project's root when rule 1 found a project, else the git
   work tree's top (for a linked worktree, its main work tree), else `path`. The top
   comes from local reads, never a git process (see `git_top`). An anchor strictly under
   home, outside the root and every `exclude` folder, gives the root joined with the
   anchor's parts below home. Home itself is not strictly under home, so a session
   started there gets None.
5. [none] Otherwise None.

A kind that is turned off answers None with the rule `off`. One project gives one
answer: every path inside it, whichever subfolder, worktree or symlinked spelling, has
the same anchor, so the same folder.
"""

from __future__ import annotations

import os


def _parts(path: str, flavour) -> list[str]:
    """`path`'s parts: its anchor (drive and root) first, then each folder name."""
    drive, rest = flavour.splitdrive(path)
    seps = flavour.sep + (flavour.altsep or "")
    anchor = drive + (flavour.sep if rest[:1] and rest[:1] in seps else "")
    names = [p for p in rest.replace(flavour.altsep or flavour.sep, flavour.sep)
             .split(flavour.sep) if p]
    return [anchor, *names]


def _spellings(path: str, flavour, *, real: bool) -> list[str]:
    spelled = flavour.normpath(path)
    out = [spelled]
    if real:
        resolved = os.path.realpath(spelled)
        if resolved != spelled:
            out.append(resolved)
    return out


def below(path, root, *, flavour=os.path, real: bool | None = None) -> tuple[str, ...] | None:
    """The folder names of `path` below `root` (empty for `root` itself), or None when
    `path` is not under `root`. Both are absolute. The names come from `path`'s own
    spelling (or its real path's, for a pair only the real paths match).

    `flavour` is `os.path` or one of `posixpath` and `ntpath`, so another OS's path
    shapes can be compared as pure strings; real paths are read only for `os.path`
    (`real` overrides that)."""
    if real is None:
        real = flavour is os.path
    path, root = os.fspath(path), os.fspath(root)
    for p in _spellings(path, flavour, real=real):
        p_parts = _parts(p, flavour)
        p_folded = _parts(flavour.normcase(p), flavour)
        for r in _spellings(root, flavour, real=real):
            r_folded = _parts(flavour.normcase(r), flavour)
            if p_folded[:len(r_folded)] == r_folded:
                return tuple(p_parts[len(r_folded):])
    return None


def under(path, root, **kw) -> bool:
    """True when `path` is `root` or inside it (see `below`)."""
    return below(path, root, **kw) is not None


def nested(a, b, **kw) -> bool:
    """True when `a` is, contains or lies inside `b`."""
    return under(a, b, **kw) or under(b, a, **kw)


# --- the rules ------------------------------------------------------------------------------

#: The rule names a `Resolution` carries.
RULES = ("project", "excluded", "inside", "computed", "none", "off")

#: The warning when projects can't be read.
PROJECTS_UNREADABLE = ("projects could not be read; a project may keep this folder "
                       "elsewhere, check before creating")


class Resolution:
    """The lookup's answer: `dir` (a `Path` or None), `rule` (one of `RULES`) and
    `warning` (a sentence, or None). The constructor takes the first as `found_dir`."""

    __slots__ = ("dir", "rule", "warning")

    def __init__(self, found_dir, rule: str, warning: str | None = None):
        object.__setattr__(self, "dir", found_dir)
        object.__setattr__(self, "rule", rule)
        object.__setattr__(self, "warning", warning)

    def __setattr__(self, name, value):
        raise AttributeError("Resolution is read-only")

    def __eq__(self, other):
        if type(other) is not type(self):
            return NotImplemented
        return (self.dir, self.rule, self.warning) == (other.dir, other.rule, other.warning)

    def __hash__(self):
        return hash((self.dir, self.rule, self.warning))

    def __repr__(self) -> str:
        return f"Resolution(dir={self.dir!r}, rule={self.rule!r}, warning={self.warning!r})"

    def as_dict(self) -> dict:
        """The fields as plain values (for JSON)."""
        return {"dir": None if self.dir is None else str(self.dir), "rule": self.rule,
                "warning": self.warning}


def computed(anchor: str, root: str, exclude, home: str, *,
             flavour=os.path) -> str | None:
    """Rule 4 for `anchor` as a pure string: the root joined with the anchor's parts below
    `home`, or None. `flavour` is `os.path`, or `posixpath` or `ntpath` to work another
    OS's spellings as strings."""
    rel = below(anchor, home, flavour=flavour)
    if not rel:
        return None
    if under(anchor, root, flavour=flavour) or any(
            under(anchor, ex, flavour=flavour) for ex in exclude):
        return None
    return flavour.join(flavour.normpath(root), *rel)


def _absolute(path) -> str:
    text = os.path.expanduser(os.fspath(path))
    if "\0" in text:
        raise ValueError("a path holding a NUL character names no folder")
    if not os.path.isabs(text):
        raise ValueError(f"the lookup needs an absolute path, not {text!r}: a relative "
                         "path would resolve against whoever asks")
    return os.path.normpath(text)


def _read_small(path: str) -> str | None:
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read(4096)
    except (OSError, ValueError):
        return None


def _main_work_tree(top: str) -> str | None:
    """For a linked worktree whose top is `top`, its main work tree; else None.

    The top's `.git` is a file `gitdir: <dir>` (relative to the file's folder, or
    absolute), and that git dir holds a `commondir` file naming the common git dir
    (relative to the git dir, or absolute). The main work tree is the folder holding the
    common dir, once its links are resolved, when that dir is named `.git`. A
    submodule's git dir has no `commondir`, so a submodule keeps its own folder."""
    text = _read_small(os.path.join(top, ".git"))
    if text is None or not text.startswith("gitdir:"):
        return None
    gitdir = text[len("gitdir:"):].strip()
    if not gitdir:
        return None
    gitdir = os.path.normpath(os.path.join(top, gitdir))
    common = _read_small(os.path.join(gitdir, "commondir"))
    if common is None or not common.strip():
        return None
    common = os.path.realpath(os.path.normpath(os.path.join(gitdir, common.strip())))
    if os.path.basename(common).lower() != ".git":
        return None
    return os.path.dirname(common)


def git_top(path: str) -> str | None:
    """The git work tree's top for `path`, or for a linked worktree its main work tree;
    None when no folder at or above `path` holds a `.git` entry. Local reads only, no git
    process, and the process environment (`GIT_DIR` and the like) plays no part."""
    here = path
    while True:
        try:
            os.stat(os.path.join(here, ".git"))
        except (OSError, ValueError):
            parent = os.path.dirname(here)
            if parent == here:
                return None
            here = parent
            continue
        break
    return _main_work_tree(here) or os.path.realpath(here)


def project_for(path: str):
    """`(project or None, warning or None)` from projects, when it is installed."""
    import moxi.modules

    if not moxi.modules.available("projects"):
        return None, None
    found = moxi.modules.load("projects", interface=1)
    if found.state == "absent":
        return None, None
    if not found.ok:
        return None, PROJECTS_UNREADABLE
    try:
        return found.api.for_path(path), None
    except found.api.Unreadable:
        return None, PROJECTS_UNREADABLE


def row_dir(kind, project):
    """Rule 1: the folder a project's row names for `kind`, or None. A row keeps its
    folders in a `dirs` mapping, by kind name; one with no such mapping names none."""
    from pathlib import Path

    named = (getattr(project, "dirs", None) or {}).get(kind.name)
    if not named:
        return None
    named = os.path.expanduser(os.fspath(named))
    if os.path.isabs(named):
        return Path(os.path.normpath(named))
    return Path(os.path.normpath(os.path.join(kind.root, named)))


def resolve(kind, path: str, project, warning: str | None, anchor) -> Resolution:
    """The rules for one kind's settings `kind` (a `kinds.KindSettings`), given the
    project for `path` (or None), projects' warning and `anchor()`, which gives rule 4's
    anchor and is called only when rules 1 to 3 don't answer."""
    from pathlib import Path

    import moxi.paths

    if not kind.enabled:
        return Resolution(None, "off")
    if project is not None:
        named = row_dir(kind, project)
        if named is not None:
            return Resolution(named, "project", warning)
    if any(under(path, ex) for ex in kind.exclude):
        return Resolution(None, "excluded", warning)
    if under(path, kind.root):
        return Resolution(Path(path), "inside", warning)
    try:
        home = str(moxi.paths.home())
    except LookupError:
        return Resolution(None, "none", warning)
    found = computed(anchor(), str(kind.root), [str(ex) for ex in kind.exclude], home)
    if found is None:
        return Resolution(None, "none", warning)
    return Resolution(Path(found), "computed", warning)


def _anchor(path: str, project):
    if project is not None:
        root = os.path.normpath(project.root)
        return lambda: root
    cached: list[str] = []

    def anchor() -> str:
        if not cached:
            cached.append(git_top(path) or path)
        return cached[0]

    return anchor


def kind_dir(name: str, path) -> Resolution:
    """Kind `name`'s folder for a session in `path`, an absolute path (`~` expanded).

    Raises `ValueError` for a relative path or a kind there is none of, and
    `moxi.config.ConfigError` when the kinds file can't be read."""
    from . import kinds

    path = _absolute(path)
    kind = kinds.get(name)
    if kind is None:
        raise ValueError(f"there is no directory kind {name!r}")
    project, warning = project_for(path) if kind.enabled else (None, None)
    return resolve(kind, path, project, warning, _anchor(path, project))


def kind_dirs(path) -> dict[str, Resolution]:
    """Every enabled kind's folder for a session in `path`, by kind name in kind order,
    from one read of projects. Raises as `kind_dir` does."""
    from . import kinds

    path = _absolute(path)
    enabled = [kind for kind in kinds.read() if kind.enabled]
    if not enabled:
        return {}
    project, warning = project_for(path)
    anchor = _anchor(path, project)
    return {kind.name: resolve(kind, path, project, warning, anchor) for kind in enabled}


__all__ = ["RULES", "PROJECTS_UNREADABLE", "Resolution", "below", "under", "nested",
           "computed", "git_top", "project_for", "row_dir", "resolve", "kind_dir",
           "kind_dirs"]
