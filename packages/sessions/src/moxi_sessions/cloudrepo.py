"""The empty git repository every pull of a cloud session runs in.

Claude Code copies a session that has a repository only into a checkout of that
repository, and names the one it wants when it refuses (`asked_repo`). A pull never runs in
a checkout of the user's: `make` empties sessions' pull folder and makes it an empty
repository of its own, with `origin` set to the session's repository where its name is
known. It is made for every pull, so git never looks further up for a repository the pull
folder may lie inside. The pull's environment stops git from fetching anything
(`moxi_sessions.cloudpull.pull_env`), so the folder stays empty.
"""

from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
from collections.abc import Mapping
from pathlib import Path

from moxi import files, proc

#: git's repository-local variables (`git rev-parse --local-env-vars`), and the ones that
#: change where git looks. With one of them set, a pull started from a git hook would work
#: on the repository the hook runs in.
LOCAL_VARS = ("GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_CONFIG", "GIT_CONFIG_PARAMETERS",
              "GIT_CONFIG_COUNT", "GIT_OBJECT_DIRECTORY", "GIT_DIR", "GIT_WORK_TREE",
              "GIT_IMPLICIT_WORK_TREE", "GIT_GRAFT_FILE", "GIT_INDEX_FILE",
              "GIT_NO_REPLACE_OBJECTS", "GIT_REPLACE_REF_BASE", "GIT_PREFIX",
              "GIT_INTERNAL_SUPER_PREFIX", "GIT_SHALLOW_FILE", "GIT_COMMON_DIR",
              "GIT_NAMESPACE", "GIT_TEMPLATE_DIR")
#: Claude Code's words when the pull folder isn't the checkout it wants.
CHANGES_TEXT = "You have uncommitted changes"
_ASKED_RE = re.compile(r"from a checkout of (\S+)")
_REPO_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]*(?:/[A-Za-z0-9._~-]+)+")
GITHUB = "github.com"
GIT_WAIT_S = 30.0


def asked_repo(stderr: str) -> str | None:
    """The repository Claude Code asks a checkout of, as it names it (`owner/repo`, or
    `host/path` for one that isn't on GitHub), or None."""
    hit = _ASKED_RE.search(stderr)
    if hit is None:
        return None
    name = hit.group(1).rstrip(".,;:'\"`)")
    return name if _REPO_RE.fullmatch(name) else None


def is_checkout_refusal(stderr: str) -> bool:
    """Whether Claude Code refused because of the folder the pull ran in."""
    return _ASKED_RE.search(stderr) is not None or CHANGES_TEXT in stderr


def remote_url(repo: str) -> str:
    """The `origin` of a repository named as `asked_repo` gives it. A GitHub owner's name
    holds no dot, so a first part with one is a host."""
    first, _, rest = repo.partition("/")
    is_host = "/" in rest or "." in first or ":" in first
    return f"https://{repo}" if is_host else f"https://{GITHUB}/{repo}"


def _force(remove, path, _exc) -> None:
    """Remove a read-only file, as git's objects are on Windows."""
    os.chmod(path, stat.S_IWRITE)
    remove(path)


def _empty(target_dir: Path) -> None:
    if target_dir.is_symlink():
        raise OSError(f"{target_dir} is a link, so sessions won't empty it")
    for item in list(os.scandir(target_dir)):
        if item.is_dir(follow_symlinks=False) and not item.is_junction():
            shutil.rmtree(item.path, onexc=_force)
        elif item.is_junction():
            os.rmdir(item.path)
        else:
            os.unlink(item.path)


def _git(argv: list[str], env: Mapping[str, str], cwd: Path) -> None:
    try:
        done = proc.run(argv, timeout_s=GIT_WAIT_S, env=env, cwd=cwd, end_tree=True)
    except subprocess.TimeoutExpired as exc:
        raise OSError(f"git {argv[1]} didn't end within {GIT_WAIT_S:g} s") from exc
    if done.returncode != 0:
        said = (done.stderr or b"").decode("utf-8", "replace").strip().splitlines()
        raise OSError(f"git {argv[1]} failed: {said[0] if said else done.returncode}")


def make(pull_dir: Path, *, git: str, env: Mapping[str, str], repo: str | None) -> None:
    """Make `pull_dir` an empty git repository, with `origin` the repository `repo` when
    it is known. Whatever it held is removed. Raises `OSError` when it can't be made."""
    files.private_dir(pull_dir)
    _empty(pull_dir)
    _git([git, "init", "-q", "--template="], env, pull_dir)
    if not (pull_dir / ".git").is_dir():
        raise OSError(f"git init made no repository in {pull_dir}")
    if repo:
        _git([git, "config", "remote.origin.url", remote_url(repo)], env, pull_dir)


__all__ = ["CHANGES_TEXT", "LOCAL_VARS", "asked_repo", "is_checkout_refusal", "make",
           "remote_url"]
