"""The git clones in a cloud session, found by their `origin` remote's GitHub `owner/name`.

A session clones each repo it was given (or that the agent attached) into a folder of
its own. `roots(cwd, home)` names where those folders are looked for: the working
folder, its parent and their children, and the home folder's children. `find(roots)`
looks at each, and each one that is the top of a git work tree (it holds `.git`) is a
clone: a `Clone` when its `origin` names a GitHub repo (`moxi.github`), else a
`Skipped` with the reason. A repo cloned twice is found once, at its first folder.
"""

from __future__ import annotations

import os
from collections.abc import Iterable
from dataclasses import dataclass

from moxi import github

from . import git


@dataclass(frozen=True)
class Clone:
    """A clone: its folder and the `owner/name` its origin names."""

    path: str
    repo: str


@dataclass(frozen=True)
class Skipped:
    """A git work tree that isn't taken as a clone, and why."""

    path: str
    why: str


def roots(cwd: str | os.PathLike, home: str | os.PathLike) -> list[str]:
    """The folders the session's clones are looked for in, each once, in order."""
    out: list[str] = []
    cwd, home = os.path.abspath(cwd), os.path.abspath(home)

    def add(path: str) -> None:
        if path not in out:
            out.append(path)

    def children(path: str) -> list[str]:
        try:
            with os.scandir(path) as found:
                return sorted(e.path for e in found
                              if e.is_dir(follow_symlinks=True) and not e.name.startswith("."))
        except OSError:
            return []

    for base in (cwd, os.path.dirname(cwd)):
        add(base)
        for child in children(base):
            add(child)
    for child in children(home):
        add(child)
    return out


def is_work_tree_top(path: str) -> bool:
    """True when `path` holds `.git`, a folder or a worktree's file."""
    return os.path.lexists(os.path.join(path, ".git"))


def find(work_dirs: Iterable[str]) -> tuple[list[Clone], list[Skipped]]:
    """The clones among `work_dirs`, and the work trees skipped with why."""
    clones: list[Clone] = []
    skipped: list[Skipped] = []
    seen_paths: set[str] = set()
    seen_repos: set[str] = set()
    for work_dir in work_dirs:
        real = os.path.realpath(work_dir)
        if real in seen_paths or not is_work_tree_top(work_dir):
            continue
        seen_paths.add(real)
        origin = git.ask_origin(work_dir)
        if origin.unread:
            skipped.append(Skipped(work_dir, f"git can't say what its origin is: "
                                             f"{origin.unread}"))
            continue
        url = origin.value
        if url is None:
            skipped.append(Skipped(work_dir, "it has no origin remote"))
            continue
        repo = github.repo_of_remote(url)
        if repo is None:
            skipped.append(Skipped(work_dir, f"its origin {shown(url)} names no GitHub "
                                           f"{github.FORM}"))
            continue
        if repo.lower() in seen_repos:
            continue
        seen_repos.add(repo.lower())
        clones.append(Clone(work_dir, repo))
    return clones, skipped


def shown(url: str) -> str:
    """`url` with any user name and password taken out, for a line a person reads."""
    from urllib.parse import urlsplit, urlunsplit

    try:
        parts = urlsplit(url)
    except ValueError:
        return url
    if "://" not in url or "@" not in parts.netloc:
        return url
    return urlunsplit(parts._replace(netloc=parts.netloc.rpartition("@")[2]))


def by_repo(clones: Iterable[Clone], repo: str) -> Clone | None:
    """The clone of `repo` (matched without case), or None."""
    return next((c for c in clones if c.repo.lower() == repo.lower()), None)


__all__ = ["Clone", "Skipped", "by_repo", "find", "is_work_tree_top", "roots", "shown"]
