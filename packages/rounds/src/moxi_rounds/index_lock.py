"""git's `index.lock` left behind in one of the lander's own worktrees.

A git that is killed (a merge past its time limit, a lander killed outright) can leave
`index.lock` in the worktree's own git folder, and every later git call there that
writes the index fails on it, `merge --abort` included. Before anything else the lander
does in one of its worktrees, `free(place, holding=...)` looks for that file. It is
removed only when all of these hold:

- the caller holds the repo's lander lock (`holding`), so no other lander works there;
- the file is over `STALE_S` old, so a git that runs now has had time to end;
- no process of this user has the worktree as its working folder or names it, or a path
  under it, in its arguments (a word, what follows a word's first `=`, or a part of a
  list of paths). A process of this user whose working folder or arguments can't be
  read counts as one that has it when it may be a git: its name starts with `git`, or
  can't be read. A desktop holds several processes of the user's that no one can read
  (the user's systemd, ssh-agent, the compositor), and none of them writes a git index,
  so counting them would keep every lock. A process whose user can't be read, and
  other users' processes, are not asked. This process is left out: it runs no git
  there while it asks.

Else the file stays and `free` says why, for the caller to fail its pass at; the next
pass looks again. Only the worktree's own git folder is looked in: a lock in the shared
git folder or in another worktree is never touched.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

#: The file git holds while it writes a worktree's index.
LOCK_NAME = "index.lock"
#: How old the file must be before it is taken for one a killed git left.
STALE_S = 120.0


@dataclass(frozen=True)
class Freed:
    """What `free` found: `ok` when nothing blocks git there (no file, or the file
    removed); `removed`, the path removed; `why`, why the file stays."""

    ok: bool
    removed: Path | None = None
    why: str | None = None


def free(place: Path, git_dir: Path | None, *, holding: bool,
         clock: Callable[[], float] = time.time,
         users: Callable[[Path], list[str]] | None = None) -> Freed:
    """Look for `index.lock` in `git_dir`, the worktree at `place`'s own git folder, and
    remove it by the module docstring's rule. `users` stands in for the read of the
    processes that have `place` (`users_of`)."""
    if git_dir is None:
        return Freed(ok=True)
    path = git_dir / LOCK_NAME
    try:
        made = path.stat().st_mtime
    except FileNotFoundError:
        return Freed(ok=True)
    except OSError as exc:
        return Freed(ok=False, why=f"git's {path} can't be read: {exc}")
    if not holding:
        return Freed(ok=False, why=f"git's {path} is there, and this process doesn't hold "
                                "the lander lock")
    age = clock() - made
    if age <= STALE_S:
        return Freed(ok=False, why=f"git's {path} is there, {max(age, 0.0):.0f} s old; it is "
                                f"taken for a leftover only past {STALE_S:.0f} s")
    found = (users or users_of)(place)
    if found:
        return Freed(ok=False, why=f"git's {path} is there, and a process of this user may "
                                f"be using the worktree: {'; '.join(found[:3])}")
    try:
        path.unlink()
    except FileNotFoundError:
        return Freed(ok=True)
    except OSError as exc:
        return Freed(ok=False, why=f"git's {path} could not be removed: {exc}")
    return Freed(ok=True, removed=path)


def _folded(path: str) -> str:
    return os.path.normcase(os.path.normpath(path))


def _under(path: str, roots: set[str]) -> bool:
    if not os.path.isabs(path):
        return False
    one = _folded(path)
    return any(one == root or one.startswith(root.rstrip(os.sep) + os.sep)
               for root in roots)


def _parts(word: str) -> list[str]:
    found = [word]
    if "=" in word:
        found.append(word.partition("=")[2])
    for one in list(found):
        if os.pathsep in one:
            found += one.split(os.pathsep)
    return found


def _may_be_git(process) -> bool:
    """Whether a process whose working folder or arguments can't be read may be a git:
    its name starts with `git`, or its name can't be read either."""
    import psutil

    try:
        return process.name().lower().startswith("git")
    except (psutil.NoSuchProcess, psutil.ZombieProcess):
        return False
    except (psutil.Error, OSError, SystemError):
        return True


def users_of(place: Path) -> list[str]:
    """Each process of this user's but this one whose working folder or arguments name
    `place` or a path under it, or can't be read while it may be a git, as
    `pid <n>: <what>`."""
    import psutil

    roots = {_folded(str(place))}
    try:
        roots.add(_folded(str(place.resolve())))
    except OSError:
        pass
    me = os.getpid()
    try:
        user = psutil.Process(me).username()
    except (psutil.Error, OSError):
        return [f"pid {me}: this process's user can't be read"]
    found = []
    for process in psutil.process_iter():
        if process.pid == me:
            continue
        try:
            if process.username() != user:
                continue
        except (psutil.Error, OSError, SystemError):
            continue
        try:
            words = [part for word in process.cmdline() for part in _parts(word)]
            here = process.cwd()
        except (psutil.NoSuchProcess, psutil.ZombieProcess):
            continue
        except (psutil.Error, OSError, SystemError) as exc:
            if _may_be_git(process):
                found.append(f"pid {process.pid}: it can't be read "
                             f"({type(exc).__name__})")
            continue
        if here and _under(here, roots):
            found.append(f"pid {process.pid}: its working folder")
        elif any(_under(one, roots) for one in words):
            found.append(f"pid {process.pid}: its arguments")
    return found


__all__ = [
    # keep-sorted start
    "Freed",
    "LOCK_NAME",
    "STALE_S",
    "free",
    "users_of",
    # keep-sorted end
]
