"""Held copies: a reporting child's candidate, kept as a file in turns' state folder until
its parent ends the invocation, so the report outlives the child's process.

A child reporting to its parent writes its candidate here when `moxi turns report` hands
it in (`report.Reporter.hold`), one file per invocation:
`STATE/turns/held/<hash of the invocation id>.json`, written whole (`moxi.files`), 0600
where the OS has file modes and on Windows private as the rest of turns' state folder is,
by its owner's access. A record holds the invocation, the child's name, the parent's
session id, the child's session id, the hold's count, the text and when it was held
(`held_at`), whether the duty delivers a nothing-found answer (`deliver_nothing_found`),
and, once the check of that text is done, its verdict, the verdict's reason
and how long the check took (`check_ms`); null before. A newer hold replaces it. A Stop
that accepts the text as it is at the time limit writes its cut line (`cut_line`) into
the copy before the report is posted; null otherwise.

Only the parent's endpoint removes a copy: when the invocation ends, whatever the end, and
at its own `stop` for every invocation it still holds. Every turns endpoint, when it opens,
removes copies older than `HELD_KEEP_S`, which covers a parent that ended with no `stop`.
`moxi doctor` lists a copy held more than `OLD_S` ago whose parent session has no live
endpoint (`records`).
A child writes over its copy only while it is there (`write(..., create=False)`,
`update`), so a copy the parent removed never comes back. Every write and removal takes
the folder's lock (`LOCK`), shared by the child's and the parent's processes, so a
removal never falls between a write's look and its replace.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from moxi import files
from moxi.paths import Layout

from . import config as turns_config

log = logging.getLogger("moxi.turns.held_copy")

#: The folder of held copies under turns' state folder.
HELD_DIR = "held"
#: A copy older than this, in seconds, is removed when an endpoint opens: longer than
#: any invocation's life bound and launch bound.
HELD_KEEP_S = 86400.0
#: The lock file in the held folder that every write and removal of a copy takes.
LOCK = ".lock"
#: How long a write or removal waits for the folder's lock, in seconds.
LOCK_WAIT_S = 10.0
#: A copy held longer ago than this, in seconds, whose parent session has no live
#: endpoint, is listed by `moxi doctor`: no endpoint will place it.
OLD_S = 3600.0

#: This process's threads queue here for the folder's lock, which a process takes once.
_gate = threading.Lock()


def held_dir(env: Mapping[str, str] | None = None) -> Path:
    """The folder of held copies."""
    return Layout(turns_config.MODULE).state_dir(env) / HELD_DIR


def path(invocation: str, env: Mapping[str, str] | None = None) -> Path:
    """The file of `invocation`'s held copy. The id is hashed, since an invocation id may
    hold characters no file name takes on every OS."""
    digest = hashlib.sha256(invocation.encode("utf-8")).hexdigest()[:32]
    return held_dir(env) / f"{digest}.json"


def entry(*, invocation: str, child: str, parent: str | None, session: str | None,
           count: int, text: str, held_at: float, deliver_nothing_found: bool = False,
           verdict: str | None = None, reason: str | None = None,
           check_ms: int | None = None, cut_line: str | None = None) -> dict[str, Any]:
    """A held copy's record, as `write` takes it."""
    return {"invocation": invocation, "child": child, "parent": parent,
            "session": session, "count": count, "text": text, "held_at": held_at,
            "deliver_nothing_found": deliver_nothing_found, "verdict": verdict,
            "reason": reason, "check_ms": check_ms, "cut_line": cut_line}


@contextmanager
def _locked(env: Mapping[str, str] | None) -> Iterator[None]:
    """Hold the held folder's lock, across processes. Raises `OSError` when it can't be
    taken in `LOCK_WAIT_S`."""
    with _gate:
        try:
            with files.lock(held_dir(env) / LOCK, timeout_s=LOCK_WAIT_S):
                yield
        except files.LockTimeout as exc:
            raise OSError(str(exc)) from exc


def write(copy: dict[str, Any], env: Mapping[str, str] | None = None, *,
          create: bool = True) -> Path | None:
    """Write one held copy (`copy`, as `entry` makes it) in one step. With `create` false
    it is written only over a copy that is there: None, and nothing written, when there
    is none. Raises `OSError`."""
    target = path(copy["invocation"], env)
    with _locked(env):
        if not create and not target.exists():
            return None
        files.atomic_write(target, json.dumps(copy, sort_keys=True) + "\n")
    return target


def update(invocation: str, changes: Mapping[str, Any],
           env: Mapping[str, str] | None = None) -> bool:
    """Write `changes` into `invocation`'s held copy, in one step, while it is there.
    False, and nothing written, when there is none or it does not read. Raises
    `OSError`."""
    with _locked(env):
        copy = read(invocation, env)
        if copy is None:
            return False
        files.atomic_write(path(invocation, env),
                           json.dumps({**copy, **changes}, sort_keys=True) + "\n")
    return True


def read(invocation: str, env: Mapping[str, str] | None = None) -> dict[str, Any] | None:
    """`invocation`'s held copy, or None when there is none or it does not read (logged)."""
    target = path(invocation, env)
    try:
        copy = json.loads(target.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        log.warning("the held copy %s does not read: %s", target, exc)
        return None
    if not isinstance(copy, dict) or copy.get("invocation") != invocation \
            or not isinstance(copy.get("text"), str):
        log.warning("the held copy %s is not one of invocation %s", target, invocation)
        return None
    return copy


def records(env: Mapping[str, str] | None = None) -> list[tuple[Path, dict[str, Any]]]:
    """Every held copy that reads, oldest first by `held_at`. A file is named by a hash
    of its invocation id, so the id is the record's own. A file that does not read as a
    copy is logged and left alone."""
    try:
        paths = sorted(held_dir(env).glob("*.json"))
    except OSError:
        return []
    out = []
    for target in paths:
        try:
            copy = json.loads(target.read_text(encoding="utf-8"))
        except FileNotFoundError:
            continue
        except (OSError, ValueError) as exc:
            log.info("the held copy %s does not read: %s", target, exc)
            continue
        if isinstance(copy, dict) and isinstance(copy.get("invocation"), str) \
                and isinstance(copy.get("text"), str):
            out.append((target, copy))
    out.sort(key=lambda item: _number(item[1].get("held_at")))
    return out


def _number(value: Any) -> float:
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else 0.0


def remove(invocation: str, env: Mapping[str, str] | None = None) -> bool:
    """Remove `invocation`'s held copy. True when one was removed; a removal that fails is
    logged."""
    try:
        with _locked(env):
            os.unlink(path(invocation, env))
    except FileNotFoundError:
        return False
    except OSError as exc:
        log.warning("removing the held copy of invocation %s failed: %s", invocation, exc)
        return False
    return True


def remove_old(env: Mapping[str, str] | None = None, *,
               keep_s: float = HELD_KEEP_S) -> int:
    """Remove every held copy last written more than `keep_s` seconds ago; how many went.
    A file another endpoint removed meanwhile is skipped."""
    now = time.time()
    removed = 0
    try:
        paths = list(held_dir(env).glob("*.json"))
    except OSError:
        return 0
    for target in paths:
        try:
            if now - target.stat().st_mtime <= keep_s:
                continue
            os.unlink(target)
            removed += 1
        except FileNotFoundError:
            continue
        except OSError as exc:
            log.warning("removing the old held copy %s failed: %s", target, exc)
    if removed:
        log.info("held.removed-old count=%d", removed)
    return removed


__all__ = [
    # keep-sorted start
    "HELD_DIR",
    "HELD_KEEP_S",
    "LOCK",
    "LOCK_WAIT_S",
    "OLD_S",
    "entry",
    "held_dir",
    "path",
    "read",
    "records",
    "remove",
    "remove_old",
    "update",
    "write",
    # keep-sorted end
]
