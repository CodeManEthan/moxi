"""What is at a path, asked for a page read that never waits on the filesystem for long;
and the GitHub repo a root names, asked the same way.

A root can sit on a mount that hangs, and a `stat` of it then never returns. A page read
asks `look(paths)`, which hands each path's `stat` to a pool of at most `WORKERS` threads
of this page server's own and waits for them together at most `BOUND_S` from its start.
A path whose `stat` has not answered by then reads None. A path whose earlier `stat` is
still running is not asked again: it reads None until that `stat` ends, and the next
`look` takes its answer while it is at most `KEPT_S` old; an older one is dropped and the
path asked anew. So a mount that hangs holds at most `WORKERS` threads, a read never waits
past the bound, and a late answer is never read long after it was true.

The threads are daemon threads, so one stuck in a `stat` never holds up the server's
exit.

`look_dir(path)` is the Add form's look at one typed folder: what is at it and at its
`.git`, as `look` gives them, and whether it is empty, asked of a pool of its own that
lists the folder only as far as its first entry. The listing is asked only once the
folder's `stat` has said it is a directory, and gets what is left of the same `BOUND_S`,
so the three looks together never wait past the bound, and a mount that hangs holds one
`stat` thread and no listing thread.

`github(root)` asks `moxi_projects.origin.github_of` through a pool of its own, of at
most `GITHUB_WORKERS` threads, the same way, and waits at most `GITHUB_BOUND_S`: git's
two calls and an `ssh -G` look each have a limit, but a git stuck on a root on a mount
that hangs is not ended by it, and holds one of those threads, never a read past the
bound.
"""

from __future__ import annotations

import os
import queue
import stat as stat_mode
import threading
import time
from collections.abc import Callable, Iterable
from typing import Any

from moxi_projects import origin

#: The most threads a pool runs at once.
WORKERS = 4
#: How long a `look` waits for its paths, in seconds, from its start.
BOUND_S = 0.25
#: How long a `stat` that ended after its `look` gave up is kept for the next `look`, in
#: seconds from when it ended.
KEPT_S = 10.0
#: The most threads the GitHub pool runs at once.
GITHUB_WORKERS = 2
#: How long `github` waits for its root, in seconds: past git's limit and the 3 seconds
#: `ssh -G` may take to name an alias's host.
GITHUB_BOUND_S = 7.0

#: What `look` answers for a path: a directory, something else (a file, a device), or
#: nothing there (or a parent that is not a directory). None means it can't say: the
#: `stat` failed another way, such as a permission error, or did not answer in time.
DIR = "dir"
OTHER = "other"
MISSING = "missing"


def _what(stat: Callable[[str], os.stat_result], path: str) -> str | None:
    try:
        found = stat(path)
    except (FileNotFoundError, NotADirectoryError):
        return MISSING
    except (OSError, ValueError):
        return None
    return DIR if stat_mode.S_ISDIR(found.st_mode) else OTHER


class _Job:
    __slots__ = ("path", "ended", "ended_at", "answer")

    def __init__(self, path: str):
        self.path = path
        self.ended = threading.Event()
        #: `time.monotonic()` when the `stat` ended.
        self.ended_at = 0.0
        self.answer: object = None


class Pool:
    """The threads that `stat` paths for `look`, and the paths whose `stat` is still out.
    `stat` is the call that asks the filesystem (`os.stat` unless a test gives another);
    `kept_s` how long a late answer is kept. `ask`, when given, is asked of each path in
    `stat`'s place, and what it returns is the path's answer (None when it raises);
    `name` names the threads."""

    def __init__(self, *, workers: int = WORKERS,
                 stat: Callable[[str], os.stat_result] = os.stat, kept_s: float = KEPT_S,
                 ask: Callable[[str], object] | None = None,
                 name: str = "moxi-projects-stat"):
        self._workers = workers
        self._stat = stat
        self._ask = ask
        self._name = name
        self._kept_s = kept_s
        self._lock = threading.Lock()
        self._jobs: queue.SimpleQueue[_Job] = queue.SimpleQueue()
        self._out: dict[str, _Job] = {}
        self._threads = 0

    def _work(self) -> None:
        while True:
            job = self._jobs.get()
            if self._ask is None:
                job.answer = _what(self._stat, job.path)
            else:
                try:
                    job.answer = self._ask(job.path)
                except Exception:  # noqa: BLE001 - a raising ask answers None
                    job.answer = None
            job.ended_at = time.monotonic()
            job.ended.set()

    def look(self, paths: Iterable[str], *, timeout_s: float = BOUND_S
             ) -> dict[str, Any]:
        """`{path: DIR | OTHER | MISSING | None}` for each of `paths` (with `ask`, its
        answer or None), waiting at most `timeout_s` for them together (the module
        doc)."""
        found: dict[str, Any] = {}
        asked: list[_Job] = []
        with self._lock:
            now = time.monotonic()
            for path in dict.fromkeys(paths):
                job = self._out.get(path)
                if job is not None:
                    if not job.ended.is_set():
                        found[path] = None
                        continue
                    del self._out[path]
                    if now - job.ended_at <= self._kept_s:
                        found[path] = job.answer
                        continue
                job = _Job(path)
                self._out[path] = job
                asked.append(job)
            start = time.monotonic()
            for job in asked:
                self._jobs.put(job)
            while self._threads < min(self._workers, len(self._out)):
                threading.Thread(target=self._work, name=self._name, daemon=True).start()
                self._threads += 1
        deadline = start + timeout_s
        for job in asked:
            if job.ended.wait(max(0.0, deadline - time.monotonic())):
                found[job.path] = job.answer
                with self._lock:
                    if self._out.get(job.path) is job:
                        del self._out[job.path]
            else:
                found[job.path] = None
        return found


def _is_empty(path: str) -> bool | None:
    """Whether the directory `path` holds nothing, by its first entry alone; None when it
    can't be listed."""
    try:
        with os.scandir(path) as entries:
            return next(entries, None) is None
    except (OSError, ValueError):
        return None


_POOL = Pool()
_EMPTY_POOL = Pool(ask=_is_empty, name="moxi-projects-empty")
_GITHUB_POOL = Pool(workers=GITHUB_WORKERS, ask=origin.github_of, name="moxi-projects-github")


def look(paths: Iterable[str]) -> dict[str, str | None]:
    """What is at each of `paths`, by this server's one pool, within `BOUND_S`."""
    return _POOL.look(paths)


def look_dir(path: str) -> tuple[str | None, str | None, bool | None]:
    """What is at `path`, what is at its `.git`, and whether `path` is empty, the three
    within one `BOUND_S` (the module doc). The third is True for a directory that holds
    nothing, False for one that holds something, and None when `path` is no directory, or
    couldn't be listed, or didn't answer in time."""
    git_path = os.path.join(path, ".git")
    start = time.monotonic()
    seen = _POOL.look([path, git_path])
    is_empty = None
    if seen[path] == DIR:
        left_s = max(0.0, BOUND_S - (time.monotonic() - start))
        is_empty = _EMPTY_POOL.look([path], timeout_s=left_s)[path]
    return seen[path], seen[git_path], is_empty


def github(root: str) -> str | None:
    """The `owner/name` `root` names (`moxi_projects.origin.github_of`), by this server's
    GitHub pool, within `GITHUB_BOUND_S`; None when it names none or has not answered."""
    return _GITHUB_POOL.look([root], timeout_s=GITHUB_BOUND_S)[root]


__all__ = ["BOUND_S", "DIR", "GITHUB_BOUND_S", "GITHUB_WORKERS", "KEPT_S", "MISSING", "OTHER",
           "WORKERS", "Pool", "github", "look", "look_dir"]
