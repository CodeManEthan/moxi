"""Where the repository of a cloud Claude Code session is checked out on this machine: the
folder its stored copy is placed in.

`repo` in a list entry (`moxi_sessions.cloud`) is the repository Claude Code asked a
checkout of. Only a GitHub `owner/name` (`moxi.github.is_repo`) is looked for; no `repo`,
or one on another host, has no folder here. Nothing is guessed from the conversation.

**What git is asked**, for each folder once in a run (`Finder`), its answers kept for the
other repositories of that run:

- `git rev-parse --path-format=absolute --show-toplevel --git-common-dir`. When the common
  directory is named `.git`, the folder that holds it is the main work tree, so a
  subfolder and a linked worktree both stand for their project; otherwise the top itself
  is (a bare repository's worktree, a submodule). An answer that isn't two absolute
  paths passes the folder over.
- `git config --get remote.origin.url`, read through
  `moxi.github.repo_of_remote(url, resolve_alias=True)` and compared with `repo` without
  regard to case. An alias costs an `ssh -G`, so each URL is read once in a run.

Both run through `moxi.git.run` with the git and the environment of a pull. Only git
touches such a folder: the look makes no `stat` of its own on it, so a dead network drive
holds git, within its bound, and not sessions. Paths compare as text, after
`os.path.normcase` and `os.path.normpath`. sessions' own pull folder is never a checkout.

**The bounds.** Each git call gets `GIT_WAIT_S`, or what is left of the look's
`LOOK_WAIT_S` when that is less, on the monotonic clock; the listing of the local sessions
counts against the look. With nothing left the look ends with the best it has. A folder
whose git fails or doesn't answer is passed over.

**The order** (`Finder.find`), so that the bound cuts off the least likely:

1. The folders entries of the same repository already hold. One git confirms is the
   answer, and nothing else is asked. A look `within_day` asks only these.
2. The roots in projects' list, in its order (`list_projects()` of projects' read API at
   interface 2): the first that is a checkout of the repository. Without projects, or when
   it raises, the look goes on.
3. The working folders of this machine's sessions (every harness's entries held in a
   `live` root, newest session first, each folder once, absolute ones only), listed once
   in a run and only when a repository needs them. The folders with a part named as the
   repository, without regard to case, are asked first, then the rest. The first checkout
   whose main work tree has the repository's own name wins at once; failing that, the
   checkout of the newest session.

**The spelling.** When the folder asked is the main work tree itself, it is kept as the
projects list or the session spells it, without a separator at its end; otherwise git's
answer is taken, with the system's own separators.
"""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass

from moxi import git as core_git
from moxi import github, modules

from . import cloud

#: The seconds one git call may take.
GIT_WAIT_S = 3.0
#: The seconds one look at one repository may take, its listing included.
LOOK_WAIT_S = 20.0
#: The seconds an ended git gets between its stop and its end.
GRACE_S = 0.2

#: What git said of a folder for a repository.
YES, NO, UNKNOWN = "yes", "no", "unknown"

_log = logging.getLogger("moxi.sessions")


def norm(work_dir: str) -> str:
    """A folder as it is compared: `os.path.normcase` of `os.path.normpath`, text only."""
    return os.path.normcase(os.path.normpath(work_dir))


def spelled(work_dir: str) -> str:
    """`work_dir` as given, without the separators at its end; a root stays whole."""
    seps = os.sep + (os.altsep or "")
    kept = work_dir.rstrip(seps)
    if not kept or os.path.splitdrive(kept)[1] == "":
        return work_dir
    return kept


@dataclass(frozen=True)
class Top:
    """What `rev-parse` said of a folder: its `main` work tree as git gives it, None when
    it is in none or the answer couldn't be read; `answered` False when git gave none."""

    main: str | None
    answered: bool = True


@dataclass(frozen=True)
class Asked:
    """What a folder is for a repository: `state` `YES`, `NO` or `UNKNOWN` (git gave no
    answer, or the look ran out of time), and for `YES` its `work_dir` as it is spelled
    and the `name` of its main work tree."""

    state: str
    work_dir: str | None = None
    name: str | None = None


class Finder:
    """The looks of one run, with the answers git gave kept for the run. `git` and `env`
    are a pull's; `projects` and `local_dirs` give the projects' roots and the local
    sessions' folders (the loader's and the catalog's when None); `clock` is the
    monotonic clock the bounds run on, and `look_wait_s` and `git_wait_s` the bounds
    (`LOOK_WAIT_S` and `GIT_WAIT_S` when None)."""

    def __init__(self, *, git: str, env: Mapping[str, str],
                 projects: Callable[[], Sequence[str]] | None = None,
                 local_dirs: Callable[[], Sequence[str]] | None = None,
                 clock: Callable[[], float] = time.monotonic,
                 look_wait_s: float | None = None, git_wait_s: float | None = None):
        self._git = git
        self._env = dict(env)
        self._projects_of = projects or project_roots
        self._local_of = local_dirs or local_work_dirs
        self._clock = clock
        self._look_wait_s = LOOK_WAIT_S if look_wait_s is None else look_wait_s
        self._git_wait_s = GIT_WAIT_S if git_wait_s is None else git_wait_s
        self._tops: dict[str, Top] = {}
        self._origins: dict[str, str | None] = {}
        self._repos: dict[str, str | None] = {}
        self._projects: list[str] | None = None
        self._local: list[str] | None = None
        pull = str(cloud.pull_dir())
        self._pull = {norm(pull), norm(os.path.realpath(pull))}
        #: Each git call made, its folder and its first argument, for a test to read.
        self.asked: list[tuple[str, str]] = []
        #: How many listings of the local sessions' folders the run made.
        self.listings = 0

    # -- git --------------------------------------------------------------------------

    def _run(self, work_dir: str, *args: str, deadline: float) -> core_git.Answer | None:
        """One git call in `work_dir`, bounded by what is left before `deadline`; None when
        nothing is left."""
        left_s = min(self._git_wait_s, deadline - self._clock())
        if left_s <= 0:
            return None
        self.asked.append((work_dir, args[0]))
        return core_git.run(work_dir, *args, timeout_s=left_s, env=self._env,
                            program=self._git, grace_s=GRACE_S)

    def _top(self, work_dir: str, deadline: float) -> Top | None:
        key = norm(work_dir)
        if key in self._tops:
            return self._tops[key]
        answer = self._run(work_dir, "rev-parse", "--path-format=absolute", "--show-toplevel",
                           "--git-common-dir", deadline=deadline)
        if answer is None:
            return None
        if not answer.answered:
            top = Top(None, answered=False)
        elif not answer.ok:
            top = Top(None)
        else:
            top = Top(_main_of(answer.text))
        self._tops[key] = top
        return top

    def _origin(self, work_dir: str, deadline: float) -> tuple[bool, str | None] | None:
        """Whether git answered, and the `owner/name` the folder's `origin` names; None
        when nothing is left of the look."""
        key = norm(work_dir)
        if key not in self._origins:
            answer = self._run(work_dir, "config", "--get", "remote.origin.url",
                               deadline=deadline)
            if answer is None:
                return None
            if not answer.answered:
                self._origins[key] = None
                return False, None
            url = answer.line.strip() if answer.ok else ""
            self._origins[key] = url
        url = self._origins[key]
        if url is None:
            return False, None
        if not url:
            return True, None
        if url not in self._repos:
            self._repos[url] = github.repo_of_remote(url, resolve_alias=True)
        return True, self._repos[url]

    def ask(self, work_dir: str, repo: str, deadline: float) -> Asked:
        """What `work_dir` is for `repo` (see the module's docs)."""
        top = self._top(work_dir, deadline)
        if top is None or not top.answered:
            return Asked(UNKNOWN)
        if top.main is None or norm(top.main) in self._pull or norm(work_dir) in self._pull:
            return Asked(NO)
        origin = self._origin(work_dir, deadline)
        if origin is None or not origin[0]:
            return Asked(UNKNOWN)
        named = origin[1]
        if named is None or named.casefold() != repo.casefold():
            return Asked(NO)
        main = top.main
        kept = spelled(work_dir) if norm(work_dir) == norm(main) else os.path.normpath(main)
        return Asked(YES, kept, os.path.basename(os.path.normpath(main)))

    # -- the candidates -----------------------------------------------------------------

    def _project_roots(self) -> list[str]:
        if self._projects is None:
            self._projects = [root for root in self._projects_of()
                              if isinstance(root, str) and os.path.isabs(root)]
        return self._projects

    def _local_dirs(self) -> list[str]:
        if self._local is None:
            self.listings += 1
            self._local = list(self._local_of())
        return self._local

    def find(self, repo: str, kept: Iterable[str], *, within_day: bool = False) -> str | None:
        """The folder `repo` is checked out in, or None: `kept`, the folders its entries
        hold, are asked first; with `within_day` nothing else is."""
        deadline = self._clock() + self._look_wait_s
        name = repo.rpartition("/")[2].casefold()
        for work_dir in _distinct(kept):
            asked = self.ask(work_dir, repo, deadline)
            if asked.state == YES:
                return asked.work_dir
            if asked.state == UNKNOWN:
                return None
        if within_day:
            return None
        for work_dir in _distinct(self._project_roots()):
            if self._clock() >= deadline:
                return None
            asked = self.ask(work_dir, repo, deadline)
            if asked.state == YES:
                return asked.work_dir
        if self._clock() >= deadline:
            return None
        local = _distinct(self._local_dirs())
        named = [work_dir for work_dir in local if _has_part(work_dir, name)]
        named_keys = {norm(work_dir) for work_dir in named}
        order = named + [work_dir for work_dir in local if norm(work_dir) not in named_keys]
        rank = {norm(work_dir): position for position, work_dir in enumerate(local)}
        found: list[tuple[int, str]] = []
        for work_dir in order:
            if self._clock() >= deadline:
                break
            asked = self.ask(work_dir, repo, deadline)
            if asked.state != YES:
                continue
            if (asked.name or "").casefold() == name:
                return asked.work_dir
            found.append((rank[norm(work_dir)], asked.work_dir))
        return min(found)[1] if found else None


def _main_of(text: str) -> str | None:
    """The main work tree a `rev-parse` answer names, or None when it isn't two absolute
    paths."""
    lines = [line.rstrip("\r") for line in text.splitlines() if line.strip()]
    if len(lines) != 2 or not all(os.path.isabs(line) for line in lines):
        return None
    top, common = lines
    common = os.path.normpath(common)
    if os.path.basename(common) == ".git":
        return os.path.dirname(common)
    return top


def _distinct(work_dirs: Iterable[str]) -> list[str]:
    """`work_dirs` in order, each once as `norm` compares them."""
    seen: set[str] = set()
    out = []
    for work_dir in work_dirs:
        key = norm(work_dir)
        if key not in seen:
            seen.add(key)
            out.append(work_dir)
    return out


def _has_part(work_dir: str, name: str) -> bool:
    """Whether a part of `work_dir` is named `name` (case-folded already), as text."""
    parts = os.path.normpath(work_dir).replace(os.altsep or os.sep, os.sep).split(os.sep)
    return any(part.casefold() == name for part in parts if part)


def project_roots() -> list[str]:
    """The roots in projects' list, in its order; none without projects at interface 2,
    or when it raises."""
    from .pagehandlers import PROJECTS_INTERFACE

    found = modules.load("projects", interface=PROJECTS_INTERFACE)
    if not found.ok:
        return []
    try:
        rows = found.api.list_projects()
    except Exception as exc:  # noqa: BLE001 - an optional module's failure ends no look
        _log.warning("cloud: projects' list can't be read: %s", type(exc).__name__)
        return []
    return [root for row in rows if isinstance(root := getattr(row, "root", None), str)]


def local_work_dirs() -> list[str]:
    """The working folders of the sessions held in a `live` root, newest session first,
    each once, absolute ones only: a stored copy, an upload, a Cowork or an archived
    session names no folder of this machine."""
    from .catalog import Catalog
    from .source import LIVE

    try:
        cat = Catalog()
        live = [entry for entry in cat.gather().entries if entry.held_in == LIVE]
        cat.read_heads(live)
    except Exception as exc:  # noqa: BLE001 - an unreadable root ends no look
        _log.warning("cloud: the local sessions can't be listed: %s", type(exc).__name__)
        return []
    work_dirs = []
    for entry in live:
        head = cat.kept_head(entry)
        where = head.work_dir if head is not None else None
        if isinstance(where, str) and where and os.path.isabs(where):
            work_dirs.append(where)
    return _distinct(work_dirs)


__all__ = ["Asked", "Finder", "GIT_WAIT_S", "GRACE_S", "LOOK_WAIT_S", "NO", "Top",
           "UNKNOWN", "YES", "local_work_dirs", "norm", "project_roots", "spelled"]
