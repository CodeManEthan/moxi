"""Stable identifiers for the changes made by commits."""

from __future__ import annotations

import os

from moxi_repo.gitrun import empty_tree, git


def _parents(top: str | os.PathLike, commit: str) -> list[str]:
    done = git(top, "rev-list", "--parents", "-n", "1", commit)
    if done.returncode != 0 or not done.stdout.strip():
        why = (done.stderr.strip().splitlines() or [f"no commit named {commit}"])[-1]
        raise RuntimeError(why)
    return done.stdout.split()[1:]


def _change(top: str | os.PathLike, before: str, after: str) -> str | None:
    diff = git(top, "diff-tree", "-p", "-U0", "--no-ext-diff", "--no-renames",
               before, after)
    if diff.returncode != 0:
        why = (diff.stderr.strip().splitlines() or ["git diff-tree failed"])[-1]
        raise RuntimeError(why)
    if not diff.stdout:
        return None
    identified = git(top, "patch-id", "--verbatim", stdin_data=diff.stdout)
    if identified.returncode != 0:
        why = (identified.stderr.strip().splitlines() or ["git patch-id failed"])[-1]
        raise RuntimeError(why)
    fields = identified.stdout.split()
    return fields[0] if fields else None


def change_of(top: str | os.PathLike, commit: str, *, parent: str | None = None
              ) -> str | None:
    """The patch id of the change in ``commit``; None for an empty or merge commit.

    ``parent`` replaces the commit's first parent, so one id can describe a chain's
    combined change.
    """
    parents = _parents(top, commit)
    if len(parents) > 1:
        return None
    before = parent if parent is not None else (parents[0] if parents else empty_tree(top))
    return _change(top, before, commit)


def reverse_change_of(top: str | os.PathLike, commit: str) -> str | None:
    """The patch id of the change that reverts ``commit``; None for empty or merge."""
    parents = _parents(top, commit)
    if len(parents) != 1:
        return None
    return _change(top, commit, parents[0])


__all__ = ["change_of", "reverse_change_of"]
