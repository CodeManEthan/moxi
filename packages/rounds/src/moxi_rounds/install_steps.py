"""Whether a finish owes an install step, from the finishing environment's source record.

`check` reads that record and, for a source whose `repo` or `root` is the build's
project checkout and whose `branch` is the build's target, runs `git diff --name-only
<target_before> <landing> -- <paths>` in the checkout. A local origin records the
origin as `repo` and the checkout as `root`, so either path names the build. The
branch is matched as written, so `origin/main` is not `main`.

No step is owed when the finish recorded no landing, there is no record, no source
names the repo and branch, or the diff is empty. A record that can't be read, or a
diff that fails, is still owed, because it can't be shown that the install does not
run the change. `check` raises only `UnfencedTest`.
"""

from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from moxi import proc
from moxi import source

from . import gitreads, places
from .errors import UnfencedTest

#: `how`, when the record was not read, so the step still says what to do.
HOW_UNREAD = "update this environment once its source record can be read"
#: How much of a fault's reason the step keeps. A git dump past this adds nothing.
_WHY_LIMIT = 240


@dataclass(frozen=True)
class Outcome:
    """What `check` decided. `record` says a switch is appended with this finish.
    `why` says why none is, and is empty when one is. `what` and `how` are the
    switch's, with the finishing `prefix` and `host`, the build's `repo` and the
    `landing`."""

    record: bool
    why: str
    what: str = ""
    how: str = ""
    prefix: str = ""
    host: str = ""
    repo: str = ""
    landing: str = ""


def _one_line(text: str) -> str:
    line = " ".join(text.split())
    if len(line) <= _WHY_LIMIT:
        return line
    return line[:_WHY_LIMIT - 3] + "..."


def _same_path(first: str | os.PathLike, second: str | os.PathLike) -> bool:
    try:
        one, other = Path(first).resolve(), Path(second).resolve()
    except (OSError, RuntimeError):
        return False
    return os.path.normcase(str(one)) == os.path.normcase(str(other))


def _owed(prefix: str, host: str, repo: str, landing: str, what: str,
          how: str) -> Outcome:
    return Outcome(record=True, why="", what=what, how=how, prefix=prefix, host=host,
                   repo=repo, landing=landing)


def _fault(prefix: str, host: str, repo: str, landing: str, why: str, how: str) -> Outcome:
    reason = why or "the check failed"
    return Outcome(record=True, why=reason,
                   what=f"couldn't check the install at {prefix}: {reason}", how=how,
                   prefix=prefix, host=host, repo=repo, landing=landing)


def _matches(record: dict, root: Path, target: str) -> list[dict]:
    found = []
    for one in record["sources"]:
        if one.get("branch") != target:
            continue
        if _same_path(one.get("repo", ""), root) or _same_path(one.get("root", ""), root):
            found.append(one)
    return found


def _paths(sources: list[dict]) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for one in sources:
        for path in one.get("paths") or ():
            if not isinstance(path, str) or not path or path in seen:
                continue
            seen.add(path)
            found.append(path)
    return found


def _diff(root: Path, before: str, landing: str, paths: list[str]) -> list[str]:
    """The paths among `paths` that `landing` changes since `before`, in the checkout
    `root`. An empty `paths` is an empty diff and runs no git. A commit that is not a
    full id, and a git that fails, raise `ValueError`."""
    if not paths:
        return []
    if not gitreads.is_id(before) or not gitreads.is_id(landing):
        raise ValueError("the landing is not a full commit id")
    argv = ["git", "-C", str(root), "diff", "--name-only", before, landing, "--", *paths]
    try:
        done = proc.run(argv, timeout_s=gitreads.GIT_TIMEOUT_S, env=gitreads.git_env(),
                        stdin_data="")
    except UnfencedTest:
        raise
    except FileNotFoundError:
        raise ValueError("git diff could not run: no git is on PATH") from None
    except OSError as exc:
        raise ValueError(f"git diff could not run: {exc}") from None
    except subprocess.TimeoutExpired:
        raise ValueError(
            f"git diff gave no answer in {gitreads.GIT_TIMEOUT_S:g} seconds") from None
    if done.returncode != 0:
        said = " ".join((done.stderr or "").split())
        detail = f": {said}" if said else ""
        raise ValueError(f"git diff exited {done.returncode}{detail}")
    return [line for line in (done.stdout or "").splitlines() if line.strip()]


def _check(repo: str, target: str, landing: str | None, target_before: str | None,
           root: Path, prefix: str, host: str) -> Outcome:
    if not landing or not target_before:
        return Outcome(record=False, why="the finish recorded no landing to check")
    try:
        record = source.read(prefix)
    except source.SourceError as exc:
        return _fault(prefix, host, repo, landing, _one_line(str(exc)), HOW_UNREAD)
    if record is None:
        return Outcome(record=False, why="the finishing environment has no source record")
    how = _one_line(str(record.get("update") or "")) or HOW_UNREAD
    matched = _matches(record, root, target)
    if not matched:
        return Outcome(record=False, why=f"no source names {repo} on {target}")
    try:
        changed = _diff(root, target_before, landing, _paths(matched))
    except UnfencedTest:
        raise
    except Exception as exc:  # noqa: BLE001 -- a diff that fails still owes the step
        return _fault(prefix, host, repo, landing, _one_line(str(exc)), how)
    if not changed:
        return Outcome(record=False, why="nothing under the recorded paths changed")
    what = f"the install at {prefix} on {host} carries {landing[:12]}"
    return _owed(prefix, host, repo, landing, what, how)


def check(repo: str, target: str, landing: str | None, target_before: str | None,
          root: Path, *, prefix: str | None = None) -> Outcome:
    """Whether finishing `repo` onto `target` at `landing` (from `target_before`) owes
    an install step. `root` is the project checkout, where the diff runs. `prefix` is
    the environment whose record is read, this process's when left out.

    Raises `UnfencedTest` and nothing else. A record or a diff that fails is an owed
    step whose `what` names the fault."""
    held = str(Path(sys.prefix if prefix is None else prefix))
    host = ""
    try:
        host = places.host()
        return _check(repo, target, landing, target_before, root, held, host)
    except UnfencedTest:
        raise
    except Exception as exc:  # noqa: BLE001 -- the finish stands, and the step names the fault
        return _fault(held, host, repo, "" if landing is None else landing,
                      _one_line(str(exc)), HOW_UNREAD)


def finish_line(events, outcome: Outcome, *, done: str) -> str | None:
    """The line a finish prints for `outcome` after the write that appended `events`.
    None when that write holds no `done` event. The step's id and `what` when one was
    appended, and why there is none otherwise."""
    if not any(event.get("type") == done for event in events):
        return None
    recorded = next((event for event in events
                     if event.get("type") == "switch.recorded"
                     and event.get("kind") == "install"), None)
    if recorded is not None:
        return f"install step {recorded['id']}: {recorded['what']}"
    if outcome.record:
        return "no install step: an install step for this landing is already recorded"
    return f"no install step: {outcome.why}"


__all__ = ["HOW_UNREAD", "Outcome", "check", "finish_line"]
