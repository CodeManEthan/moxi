"""The GitHub repo a project's root names, worked out from git each time it is asked.

    github_of(root, *, timeout_s=TIMEOUT_S)   the `owner/name`, or None

`github_of` asks git two things of the root, through the core's `moxi.git` and within
`timeout_s` in all: whether the root is the top of a work tree (`git rev-parse
--is-inside-work-tree --show-prefix` prints `true` and an empty prefix), and the address
of its `origin` remote (`git remote get-url origin`, which applies the user's
`url.<base>.insteadOf`). It hands that address to the core's
`moxi.github.repo_of_remote` with `resolve_alias`, so an SSH host alias counts when
`ssh -G` says it is GitHub's; that look takes at most its own 3 seconds.

A root that lies inside another repository's work tree, below its top, names no repo:
the repository there is somebody else's (a home folder kept in git, a monorepo's
parent), not the project's own. Nor does a root that is a repository's git folder or a
bare repository. A linked worktree's top is its own and names its repository's origin.

Anything else gives None and raises nothing: no git on PATH, a root that is gone or is
no repository, no `origin`, a remote that is not GitHub's, a git that fails or runs past
the limit, a core without `moxi.git` or `moxi.github`. The address can carry a user name
and a token after `https://`, before the host; only the `owner/name` leaves this
function, and the address goes into no log, refusal or error text.
"""

from __future__ import annotations

import subprocess
import time

#: How long the two git calls may take together, in seconds.
TIMEOUT_S = 3.0


def github_of(root: str, *, timeout_s: float = TIMEOUT_S) -> str | None:
    """The `owner/name` that the `origin` remote of `root`'s own repository names, or
    None (the module's docs)."""
    try:
        import moxi.git
        from moxi import github
    except ImportError:
        return None
    deadline = time.monotonic() + timeout_s
    try:
        at = moxi.git.run(root, "rev-parse", "--is-inside-work-tree", "--show-prefix",
                          timeout_s=timeout_s)
        if not at.ok or at.shown.split() != ["true"]:
            return None
        left_s = deadline - time.monotonic()
        if left_s <= 0:
            return None
        url = moxi.git.run(root, "remote", "get-url", "origin", timeout_s=left_s)
        if not url.ok:
            return None
        return github.repo_of_remote(url.shown.strip(), resolve_alias=True)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


__all__ = ["TIMEOUT_S", "github_of"]
