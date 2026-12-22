"""The trial merge: what a merge of a build's tip and its target would give, read
without making the merge.

`run(root, tip, target)` runs, in the repo's root,

    git --attr-source=TARGET merge-tree --write-tree -z --name-only --no-messages TIP TARGET

which reads git's objects, the target's own `.gitattributes` (so its merge drivers, as
a checkout of the target has them) and the attributes files outside the tree that every
merge in the repo reads: the repo's `info/attributes`, the user's own (git's
core.attributesFile setting) and the system's. Exit 0 is a clean merge and gives its
tree; exit 1 gives the tree with conflict markers and the paths that conflict, each
once. `-z` gives each path as
git names it, unquoted. A path that is not UTF-8 is kept with its odd bytes written
`\\xNN`.

git below `GIT_NEEDED` lacks `--attr-source`, and a run that fails, ends past
`GIT_TIMEOUT_S`, exits with any other code or gives no tree reads nothing: `run` gives
an answer with `exit` None and the reason in `why`. What isn't read is never taken as
clean.

**Kept rows.** Each answer git gave (exit 0 or 1) is appended to `trial.jsonl` in
rounds' cache folder (`keep`), under its own lock file there, one row per run: the
repo, the tip, the target, git's version, when it ran, and git's answer (exit code,
tree, conflicted paths). A run that read nothing is not kept. `kept` gives the newest
row for a repo, tip and target, or None. A row holds git's answer only: which of its
paths are generated is decided when it is read (`drift.with_trial`), against the
repo's settings as they stand then.

The run writes only unreachable objects into the repo (the merged tree and its blobs),
which git's gc prunes; the file is written only by the readers that decide a finish's
drift gate.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from moxi import files, proc

from . import log, paths
from .gitreads import git_env

#: The oldest git whose merge-tree takes `--write-tree` and whose `git` takes
#: `--attr-source`.
GIT_NEEDED = (2, 40)
#: How long one trial merge gets to answer, in seconds.
GIT_TIMEOUT_S = 60.0
#: The kept rows, in rounds' cache folder, and the lock their appends take.
TRIAL_FILE = "trial.jsonl"
LOCK_FILE = "trial.lock"
#: How long an append waits for the lock, in seconds.
LOCK_WAIT_S = 10.0

# A tree id: SHA-1, or SHA-256 in a repo that uses it.
_TREE = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")


def needed() -> str:
    """`GIT_NEEDED` in words."""
    return ".".join(map(str, GIT_NEEDED))


def git_version() -> tuple[tuple[int, ...] | None, str]:
    """The git on PATH's version, as the doctor reads it."""
    from . import doctor

    return doctor.git_version()


def run(root: str | Path, tip: str, target: str) -> dict:
    """git's answer for a trial merge of `tip` and `target` in the repo at `root`:
    `{"exit": 0 or 1, "tree": <tree id>, "paths": [<conflicted path>, ...], "git":
    <version>, "why": None}`, or with `exit` None and `why` saying what kept it from
    being read."""
    version, said = git_version()
    if version is None:
        return _unread(None, f"git's version can't be read: {said}")
    words = ".".join(map(str, version))
    if version[:2] < GIT_NEEDED:
        return _unread(words, f"git {words} is older than {needed()}, which a trial "
                              "merge needs (merge-tree --write-tree with --attr-source)")
    argv = ["git", "-C", str(root), f"--attr-source={target}", "merge-tree",
            "--write-tree", "-z", "--name-only", "--no-messages", tip, target]
    try:
        done = proc.run(argv, timeout_s=GIT_TIMEOUT_S, env=git_env())
    except OSError as exc:
        return _unread(words, f"git could not run: {exc}")
    except subprocess.TimeoutExpired:
        return _unread(words, f"git merge-tree gave no answer in {GIT_TIMEOUT_S:g} seconds")
    parts = [one.decode("utf-8", "backslashreplace")
             for one in (done.stdout or b"").split(b"\0")]
    tree = parts[0].strip() if parts else ""
    if done.returncode not in (0, 1) or _TREE.fullmatch(tree) is None:
        said = " ".join((done.stderr or b"").decode("utf-8", "replace").split())[:200]
        return _unread(words, f"git merge-tree exited {done.returncode}"
                              + (f": {said}" if said else ""))
    conflicted = list(dict.fromkeys(one for one in parts[1:] if one))
    return {"exit": done.returncode, "tree": tree,
            "paths": [] if done.returncode == 0 else conflicted, "git": words,
            "why": None}


def _unread(version: str | None, why: str) -> dict:
    return {"exit": None, "tree": None, "paths": [], "git": version, "why": why}


def trial_file(env=None) -> Path:
    """The kept rows, CACHE/rounds/trial.jsonl."""
    return paths.cache_dir(env) / TRIAL_FILE


def lock_file(env=None) -> Path:
    """The lock the kept rows' appends take, CACHE/rounds/trial.lock."""
    return paths.cache_dir(env) / LOCK_FILE


def keep(repo: str, tip: str, target: str, answer: dict, *, env=None) -> dict | None:
    """Append `answer`, as `run` gave it for `repo`'s `tip` and `target`, as a kept row,
    and give the row; None, with nothing written, when it read nothing."""
    if answer.get("exit") is None:
        return None
    row = {"at": log.stamp(), "repo": repo, "tip": tip, "target": target,
           "git": answer.get("git"), "exit": answer["exit"], "tree": answer.get("tree"),
           "paths": list(answer.get("paths") or ())}
    with files.lock(lock_file(env), timeout_s=LOCK_WAIT_S):
        files.append_record(trial_file(env), row)
    return row


def kept(repo: str, tip: str, target: str, *, env=None) -> dict | None:
    """The newest kept row for `repo`'s `tip` and `target`, or None. Reads only."""
    found = None
    for row in files.read_records(trial_file(env)):
        if (row.get("repo") == repo and row.get("tip") == tip
                and row.get("target") == target and row.get("exit") in (0, 1)):
            found = row
    return found


__all__ = ["GIT_NEEDED", "GIT_TIMEOUT_S", "TRIAL_FILE", "LOCK_FILE", "LOCK_WAIT_S",
           "needed", "git_version", "run", "trial_file", "lock_file", "keep", "kept"]
