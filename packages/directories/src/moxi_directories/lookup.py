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
from dataclasses import dataclass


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

#: The rule names a `Resolution` carries. `held` is a kind whose settings clash; `blocked`
#: is every kind when the session sits under an archive that is held or did not answer.
RULES = ("project", "excluded", "inside", "computed", "none", "off", "held", "blocked")

#: The warning when projects can't be read.
PROJECTS_UNREADABLE = ("projects could not be read; a project may keep this folder "
                       "elsewhere, check before creating")


class Resolution:
    """The lookup's answer: `dir` (a `Path` or None), `rule` (one of `RULES`), `warning`
    (a sentence, or None) and `place` (the folder names below the kind's root). `dir` is
    where new items go, which is always under the root. The constructor takes the first
    as `found_dir`."""

    __slots__ = ("dir", "rule", "warning", "place")

    def __init__(self, found_dir, rule: str, warning: str | None = None,
                 place: tuple[str, ...] = ()):
        object.__setattr__(self, "dir", found_dir)
        object.__setattr__(self, "rule", rule)
        object.__setattr__(self, "warning", warning)
        object.__setattr__(self, "place", tuple(place))

    def __setattr__(self, name, value):
        raise AttributeError("Resolution is read-only")

    def __eq__(self, other):
        if type(other) is not type(self):
            return NotImplemented
        return ((self.dir, self.rule, self.warning, self.place)
                == (other.dir, other.rule, other.warning, other.place))

    def __hash__(self):
        return hash((self.dir, self.rule, self.warning, self.place))

    def __repr__(self) -> str:
        return (f"Resolution(dir={self.dir!r}, rule={self.rule!r}, "
                f"warning={self.warning!r}, place={self.place!r})")

    def as_dict(self) -> dict:
        """The fields as plain values (for JSON)."""
        return {"dir": None if self.dir is None else str(self.dir), "rule": self.rule,
                "warning": self.warning, "place": list(self.place)}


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
    from moxi.archives import absolute

    text = os.path.expanduser(os.fspath(path))
    if "\0" in text:
        raise ValueError("a path holding a NUL character names no folder")
    if not absolute(text):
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


def _row_text(kind, project) -> str | None:
    """The folder text a project's row names for `kind`, `~` expanded, or None."""
    named = (getattr(project, "dirs", None) or {}).get(kind.name)
    if not named:
        return None
    return os.path.expanduser(os.fspath(named))


def row_dir(kind, project):
    """Rule 1: the folder a project's row names for `kind`, or None. A row keeps its
    folders in a `dirs` mapping, by kind name; one with no such mapping names none. An
    absolute spelling this system does not accept is None."""
    from pathlib import Path

    from .guard import spelling

    named = _row_text(kind, project)
    if not named:
        return None
    spell = spelling(named)
    if spell == "invalid":
        return None
    if spell == "absolute":
        return Path(os.path.normpath(named))
    return Path(os.path.normpath(os.path.join(kind.root, named)))


def _hold_warning(kind) -> str:
    return "; ".join(kind.hold) or "this directory kind is held"


def _join_warning(left: str | None, right: str | None) -> str | None:
    if not right:
        return left
    if not left:
        return right
    return f"{left} {right}"


def _row_resolution(kind, project, answers: dict):
    """`(resolution or None, warning or None)` for a project row.

    A row under this kind's own archive names that place, and the folder for new items
    is the same place under the root. A row under another kind's archive is not used.
    One that holds an archive is used only once every such archive has answered.
    Nothing here touches an archive."""
    from pathlib import Path

    from moxi.archives import archive_below

    from .guard import join_place, owned, overlaps, spelling

    text = _row_text(kind, project)
    if not text:
        return None, None
    spell = spelling(text)
    if spell == "invalid":
        return None, (f"the project folder {text} is not an absolute path this system "
                      "reads")
    if spell == "relative":
        row_dir = Path(os.path.normpath(os.path.join(os.fspath(kind.root), text)))
        place = below(row_dir, kind.root) or ()
        return Resolution(row_dir, "project", place=place), None
    own = owned(kind, text)
    if own is not None:
        archive, place = own
        answer = answers.get(archive)
        warning = None
        if answer is None or not answer.ok:
            reason = answer.reason if answer is not None else "not tested"
            warning = (f"the project folder is under the archive {archive}, which is "
                       f"offline ({reason})")
        return Resolution(Path(join_place(kind.root, place)), "project", warning,
                          place), None
    related = [archive for archive in _archive_paths() if overlaps(text, [archive])]
    if any(archive_below(text, archive) is not None for archive in related):
        return None, (f"the project folder {text} is in another directory kind's "
                      "archive, so it is not used for new items")
    if any(archive not in answers or not answers[archive].ok for archive in related):
        return None, (f"the project folder {text} holds an archive that has not "
                      "answered, so it was not read")
    row_dir = Path(os.path.normpath(text))
    place = below(row_dir, kind.root) or ()
    return Resolution(row_dir, "project", place=place), None


def resolve(kind, path: str, project, warning: str | None, anchor, *,
            answers: dict | None = None) -> Resolution:
    """The rules for one kind's settings `kind` (a `kinds.KindSettings`), given the
    project for `path` (or None), projects' warning and `anchor()`, which gives rule 4's
    anchor and is called only when rules 1 to 3 don't answer.

    `answers` maps an archive directory to the core's answer. A session under this kind's
    own archive uses the names below that archive as its place, and the folder for new
    items is that place under the root."""
    from pathlib import Path

    import moxi.paths

    from .guard import join_place, owned

    answers = {} if answers is None else answers
    if not kind.enabled:
        return Resolution(None, "off")
    if kind.is_held:
        return Resolution(None, "held", _hold_warning(kind))
    if project is not None:
        chosen, issue = _row_resolution(kind, project, answers)
        if issue:
            warning = _join_warning(warning, issue)
        if chosen is not None:
            if warning and chosen.warning != warning:
                return Resolution(chosen.dir, chosen.rule,
                                  _join_warning(warning, chosen.warning), chosen.place)
            return chosen
    if any(under(path, excluded) for excluded in kind.exclude):
        return Resolution(None, "excluded", warning)
    own = owned(kind, path)
    if own is not None:
        _archive, place = own
        return Resolution(Path(join_place(kind.root, place)), "inside", warning, place)
    if under(path, kind.root):
        place = below(path, kind.root) or ()
        return Resolution(Path(path), "inside", warning, place)
    try:
        home = str(moxi.paths.home())
    except LookupError:
        return Resolution(None, "none", warning)
    found = computed(anchor(), str(kind.root), [str(ex) for ex in kind.exclude], home)
    if found is None:
        return Resolution(None, "none", warning)
    place = below(found, kind.root) or ()
    return Resolution(Path(found), "computed", warning, place)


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


def _archive_paths() -> list[str]:
    from . import kinds

    return [os.fspath(archive) for kind in kinds.read() for archive in kind.archives]


def _under_held_archive(found, path: str) -> bool:
    from moxi.archives import archive_below

    for kind in found:
        if not kind.is_held:
            continue
        for archive in kind.archives:
            if archive_below(path, os.fspath(archive)) is not None:
                return True
    return False


def _related_pairs(kinds_found, path: str) -> list[tuple[str, str]]:
    """Unheld archives related to `path`, as `(kind name, archive)`."""
    from moxi.archives import archive_related

    pairs = []
    for kind in kinds_found:
        if kind.is_held:
            continue
        for archive in kind.archives:
            text = os.fspath(archive)
            if archive_related(path, text):
                pairs.append((kind.name, text))
    return pairs


def _row_pairs(found, project) -> list[tuple[str, str]]:
    """Archives related to a project's absolute row folders."""
    from moxi.archives import archive_related

    from .guard import spelling

    if project is None:
        return []
    pairs = []
    seen: set[tuple[str, str]] = set()
    for kind in found:
        if kind.is_held:
            continue
        text = _row_text(kind, project)
        if not text or spelling(text) != "absolute":
            continue
        for other in found:
            if other.is_held:
                continue
            for archive in other.archives:
                archive_text = os.fspath(archive)
                if not archive_related(text, archive_text):
                    continue
                pair = (other.name, archive_text)
                if pair not in seen:
                    seen.add(pair)
                    pairs.append(pair)
    return pairs


def _wait(wait_s: float | None, *, needed: bool) -> float:
    if wait_s is not None:
        return wait_s
    if not needed:
        return 5.0
    from .guard import answer_wait_s

    return answer_wait_s()


def _resolve_enabled(found, enabled, path: str, *, wait_s: float | None, judge=None
                     ) -> dict[str, Resolution]:
    """Every enabled kind's resolution. Tests the archives related to `path` once, by
    `judge` (`guard.judge` when None)."""
    from . import guard
    from .guard import BLOCKED, BLOCKED_HELD, owned

    judge = guard.judge if judge is None else judge

    if _under_held_archive(found, path):
        return {kind.name: Resolution(None, "blocked", BLOCKED_HELD) for kind in enabled}
    related = _related_pairs(found, path)
    answers: dict = {}
    if related:
        answers = judge(related, wait_s=_wait(wait_s, needed=True))
    offline = [archive for _name, archive in related
               if archive not in answers or not answers[archive].ok]
    if offline:
        out = {}
        for kind in enabled:
            own = None if kind.is_held else owned(kind, path)
            if kind.is_held:
                out[kind.name] = Resolution(None, "held", _hold_warning(kind))
            elif own is not None and own[0] in offline:
                from pathlib import Path

                from .guard import join_place

                reason = answers[own[0]].reason or "offline"
                warning = (f"the archive {own[0]} is offline ({reason}); new items go "
                           "under the root")
                out[kind.name] = Resolution(Path(join_place(kind.root, own[1])),
                                            "inside", warning, own[1])
            else:
                out[kind.name] = Resolution(None, "blocked", BLOCKED)
        return out
    project, warning = project_for(path)
    row_related = _row_pairs(found, project)
    if row_related:
        answers.update(judge(row_related, wait_s=_wait(wait_s, needed=True)))
    anchor = _anchor(path, project)
    out = {}
    for kind in enabled:
        if kind.is_held:
            out[kind.name] = Resolution(None, "held", _hold_warning(kind))
            continue
        out[kind.name] = resolve(kind, path, project, warning, anchor, answers=answers)
    return out


def kind_dir(name: str, path, *, wait_s: float | None = None) -> Resolution:
    """Kind `name`'s folder for a session in `path`, an absolute path (`~` expanded).

    `wait_s` is how long an archive test waits; None reads `archives.answer_wait_s`
    when a test is needed. Raises `ValueError` for a relative path or a kind there is
    none of, and `moxi.config.ConfigError` when the kinds file can't be read."""
    from . import kinds
    from .guard import BLOCKED_HELD

    path = _absolute(path)
    found = kinds.read()
    if not any(kind.name == name for kind in found):
        raise ValueError(f"there is no directory kind {name!r}")
    enabled = [kind for kind in found if kind.enabled]
    resolved = (_resolve_enabled(found, enabled, path, wait_s=wait_s) if enabled else {})
    if name in resolved:
        return resolved[name]
    if _under_held_archive(found, path):
        return Resolution(None, "blocked", BLOCKED_HELD)
    return Resolution(None, "off")


def kind_dirs(path, *, wait_s: float | None = None, judge=None) -> dict[str, Resolution]:
    """Every enabled kind's folder for a session in `path`, by kind name in kind order,
    from one read of projects. `wait_s` is as for `kind_dir`. `judge` stands in for
    `guard.judge`, which answers each archive the lookup tests, when given: called as it
    is, with the `(kind name, archive)` pairs and `wait_s`, it gives each archive's
    `moxi.archives.ArchiveAnswer`. Raises as `kind_dir` does."""
    from . import kinds

    path = _absolute(path)
    found = kinds.read()
    enabled = [kind for kind in found if kind.enabled]
    if not enabled:
        return {}
    return _resolve_enabled(found, enabled, path, wait_s=wait_s, judge=judge)


# --- finding an item ----------------------------------------------------------------------

@dataclass(frozen=True)
class Find:
    """Where `find_item` found an item, or why it did not.

    `outcome` is `found`, `not-there`, `may-be-there` or `no-folder`. `path` is set only
    for `found`.
    """

    outcome: str
    path: str | None = None
    reason: str | None = None


def _live_offline(kind, live: str, *, in_root: bool) -> bool:
    """Whether the missing live folder `live` counts as offline; rule 2 of `find_item`."""
    from . import backup, state

    if state.was_seen(kind.name, live):
        return True
    if not in_root:
        return False
    if backup.marker_gone(state.read(kind.name), kind):
        return True
    root = str(kind.root)
    return not os.path.exists(root) and state.was_seen(kind.name, root)


def _look(target: str):
    """`(held, value)` for one `lstat` of `target`; nothing is opened."""
    try:
        os.lstat(target)
    except FileNotFoundError:
        return False, None
    except OSError as exc:
        return False, ("error", str(exc))
    return True, target


def _probe_error(value) -> bool:
    return isinstance(value, tuple) and bool(value) and value[0] == "error"


def find_item(name: str, path, item: str, *, wait_s: float | None = None) -> Find:
    """Where `item` is among kind `name`'s root and its archives, for a session in `path`.

    `item` is a non-empty relative path. The lookup gives the live folder: the session's
    place under the root, or a project row's own folder. The rule, which every branch
    below follows, for kinds with archives and kinds without alike:

    1. The live folder is asked first, with one `lstat` of the item and no archive test.
       When it holds the item the answer is `found`, and no archive test starts.
    2. A live folder that exists is live, even when empty. A missing one is offline only
       when state records that folder itself holding entries, or, for a live folder under
       the root, when the root lacks the marker of the last taken backup or is itself
       missing after state recorded it holding entries. Any other missing live folder,
       such as a project's place under a root that is there, is a plain miss.
    3. A session whose live folder has a place under the root then has its archives
       tested together, and each one that answered is asked for that place and item. An
       archive that answers empty after state recorded it holding entries is offline. A
       missing place under an answering archive is a miss.
    4. A live folder outside the root has no place, so no archive is one of its
       locations: no archive is tested or read for it.
    5. The outcome is `found`; else `may-be-there` when a location could not be read, an
       archive or the live folder is offline, or projects could not be read; else
       `not-there`.

    Raises `ValueError` for a bad item, a relative session path or an unknown kind."""
    from moxi.archives import first_holding

    from . import guard, kinds, state

    problem = guard.item_problem(item)
    if problem is not None:
        raise ValueError(problem)
    res = kind_dir(name, path, wait_s=wait_s)
    if res.dir is None:
        return Find("no-folder", None, res.rule)
    kind = kinds.get(name)
    if kind is None:
        raise ValueError(f"there is no directory kind {name!r}")
    live = str(res.dir)
    if guard.overlaps(live, _archive_paths()):
        return Find("no-folder", None, "held")
    parts = guard.item_parts(item)
    place = res.place
    in_root = bool(place) or below(live, kind.root) is not None

    # Rules 1 and 2: the live folder, before any archive test.
    unreadable = offline = False
    if os.path.lexists(live):
        held, value = _look(os.path.join(live, *parts))
        if held:
            if not state.was_seen(kind.name, live):
                state.note_seen(kind.name, live)
            return Find("found", str(value), None)
        unreadable = _probe_error(value)
    else:
        offline = _live_offline(kind, live, in_root=in_root)

    # Rules 3 and 4: the archives, only for a session with a place under the root.
    archive_roots = [os.fspath(archive) for archive in kind.archives] if in_root else []
    judged: dict = {}
    unknown = False
    if archive_roots:
        wait = _wait(wait_s, needed=True)
        judged = guard.judge([(kind.name, archive) for archive in archive_roots],
                             wait_s=wait)
        online = [archive for archive in archive_roots if judged[archive].ok]
        holding = first_holding(
            [], online, lambda archive: _look(os.path.join(archive, *place, *parts)),
            wait_s=wait)
        if holding.held is not None:
            held = holding.held
            if not state.was_seen(kind.name, held.location_dir):
                state.note_seen(kind.name, held.location_dir)
            return Find("found", str(held.value), None)
        unreadable = unreadable or any(_probe_error(look.value) for look in holding.looks)
        unknown = holding.unknown

    # Rule 5.
    if unreadable:
        return Find("may-be-there", None, "a location could not be read")
    for archive, answer in judged.items():
        if not answer.ok:
            return Find("may-be-there", None,
                        f"the archive {archive} is offline ({answer.reason})")
    if offline:
        return Find("may-be-there", None, "the live folder is offline")
    if unknown:
        return Find("may-be-there", None, "an archive is offline")
    if res.warning and PROJECTS_UNREADABLE in res.warning:
        return Find("may-be-there", None, PROJECTS_UNREADABLE)
    return Find("not-there", None, None)


__all__ = ["RULES", "PROJECTS_UNREADABLE", "Resolution", "Find", "below", "under",
           "nested", "computed", "git_top", "project_for", "row_dir", "resolve",
           "kind_dir", "kind_dirs", "find_item"]
