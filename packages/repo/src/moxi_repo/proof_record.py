"""The append-only record of commit proofs kept in a repository's common git dir."""

from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path

from moxi_repo.gitrun import git

_APPEND_GATE = threading.Lock()


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def record_path(top: str | os.PathLike) -> Path:
    """The commit-proof record shared by all work trees of ``top``."""
    done = git(top, "rev-parse", "--git-common-dir")
    if done.returncode != 0 or not done.stdout.strip():
        why = (done.stderr.strip().splitlines() or ["git printed no common dir"])[-1]
        raise RuntimeError(why)
    common_dir = Path(done.stdout.strip())
    if not common_dir.is_absolute():
        common_dir = Path(top) / common_dir
    return common_dir.resolve() / "moxi-repo" / "commit-proof.jsonl"


def pending_path(git_dir: str | os.PathLike) -> Path:
    """The pending commit-proof pass in one work tree's own git dir."""
    return Path(git_dir) / "moxi-repo" / "commit-proof-pending.json"


def write_pending(git_dir: str | os.PathLike, entry: dict) -> None:
    """Atomically write one work tree's pending pass."""
    from moxi.files import atomic_write

    atomic_write(pending_path(git_dir), json.dumps(entry, separators=(",", ":")))


def take_pending(git_dir: str | os.PathLike) -> dict | None:
    """Read and remove one work tree's pending pass; malformed content gives None."""
    path = pending_path(git_dir)
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    try:
        path.unlink()
    except FileNotFoundError:
        pass
    try:
        entry = json.loads(text)
    except json.JSONDecodeError:
        return None
    return entry if isinstance(entry, dict) else None


def append(top: str | os.PathLike, entry: dict) -> None:
    """Append one durable JSON line to ``top``'s proof record under its file lock."""
    from moxi.files import append_record, lock

    path = record_path(top)
    path.parent.mkdir(parents=True, exist_ok=True)
    held = path.with_name(path.name + ".lock")
    with _APPEND_GATE:
        with lock(held):
            append_record(path, entry, max_bytes=None, durable=True)


class Record:
    """Parsed start and proved entries from one proof record."""

    def __init__(self, starts: list[dict], proved: dict[str, dict]) -> None:
        self.starts, self.proved = starts, proved
        self._reachable: dict[int, set[str]] = {}

    def before(self, top: str | os.PathLike, commit: str) -> bool:
        """Whether ``commit`` is reachable from a tip named by any start entry."""
        for position, entry in enumerate(self.starts):
            tips = [tip for tip in entry.get("tips", []) if isinstance(tip, str)]
            if not tips:
                continue
            if position not in self._reachable:
                # A start records every branch and work-tree tip that exists then. Git
                # may later prune one of those objects after its branch is abandoned;
                # the surviving tips still define everything that preceded the record.
                done = git(top, "rev-list", "--ignore-missing", *tips)
                self._reachable[position] = (set(done.stdout.split())
                                             if done.returncode == 0 else set())
            if commit in self._reachable[position]:
                return True
        return False


def read(top: str | os.PathLike) -> Record:
    """Read valid entries from ``top``'s record; malformed lines are ignored."""
    starts: list[dict] = []
    proved: dict[str, dict] = {}
    try:
        lines = record_path(top).read_text(encoding="utf-8").splitlines()
    except OSError:
        lines = []
    for line in lines:
        try:
            entry = json.loads(line)
        except (json.JSONDecodeError, TypeError):
            continue
        if not isinstance(entry, dict):
            continue
        if entry.get("start") is True:
            starts.append(entry)
        commit = entry.get("commit")
        if isinstance(commit, str):
            proved[commit] = entry
    return Record(starts, proved)


def start(top: str | os.PathLike) -> dict:
    """Append and return a start entry holding every local branch and work-tree tip."""
    branches = git(top, "for-each-ref", "--format=%(objectname)", "refs/heads")
    if branches.returncode != 0:
        why = (branches.stderr.strip().splitlines() or ["git could not list branches"])[-1]
        raise RuntimeError(why)
    worktrees = git(top, "worktree", "list", "--porcelain")
    if worktrees.returncode != 0:
        why = (worktrees.stderr.strip().splitlines() or ["git could not list work trees"])[-1]
        raise RuntimeError(why)
    tips = set(branches.stdout.split())
    for line in worktrees.stdout.splitlines():
        if line.startswith("HEAD "):
            tip = line.removeprefix("HEAD ").strip()
            if tip and set(tip) != {"0"}:
                tips.add(tip)
    entry = {"start": True, "at": _now(), "tips": sorted(tips)}
    append(top, entry)
    return entry


__all__ = ["Record", "append", "pending_path", "read", "record_path", "start",
           "take_pending", "write_pending"]
