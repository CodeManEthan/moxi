"""When a check last got through a project's preflight lines on a lane.

A lane runs a project's preflight lines before each run (`serving`), and `sending` learns
that they passed when the run starts there. It is kept here, so the doctor needn't run
lines that take many seconds again right after (`doctor`'s lane rows). One JSON file per
lane, host and project in rounds' state directory (`path`), with the lines as they were
and when they passed; a run the lane was not ready for removes it. It is rebuildable: a
file that is lost or can't be read means only that the doctor runs the lines.
"""

from __future__ import annotations

import calendar
import hashlib
import json
import time
from collections.abc import Iterable
from contextlib import suppress
from pathlib import Path

from moxi import files

from . import log, paths

#: The folder of the records in rounds' state directory.
RECORDS_DIR = "preflight-passes"
#: How long a pass stands for the doctor, in seconds.
STANDS_S = 12 * 3600


def path(lane: str, host: str, repo: str, env=None) -> Path:
    """The record of the project `repo`'s lines on the lane `lane` at `host`."""
    digest = hashlib.sha256(json.dumps([lane, host, repo]).encode("utf-8")).hexdigest()
    return paths.state_dir(env) / RECORDS_DIR / f"{digest[:24]}.json"


def passed(lane: str, host: str, repo: str, lines: Iterable[str]) -> None:
    """Keep that `lines` passed now. A write that fails is left."""
    target = path(lane, host, repo)
    with suppress(OSError):
        target.parent.mkdir(parents=True, exist_ok=True)
        files.atomic_write(target, json.dumps({
            "lane": lane, "host": host, "repo": repo, "lines": [str(one) for one in lines],
            "at": log.stamp()}, sort_keys=True) + "\n")


def failed(lane: str, host: str, repo: str) -> None:
    """Forget the pass: the lane was not ready for a run of `repo`."""
    with suppress(OSError):
        path(lane, host, repo).unlink(missing_ok=True)


def stands(lane: str, host: str, repo: str, lines: Iterable[str], *,
           now: float | None = None) -> str | None:
    """When a check got through exactly `lines` there, as the stamp kept, while that is no
    more than `STANDS_S` ago; else None."""
    try:
        kept = json.loads(path(lane, host, repo).read_text(encoding="utf-8"))
        at = kept["at"]
        age_s = (time.time() if now is None else now) - calendar.timegm(
            time.strptime(at, "%Y-%m-%dT%H:%M:%SZ"))
    except (OSError, ValueError, TypeError, KeyError):
        return None
    if kept.get("lines") != [str(one) for one in lines] or not 0 <= age_s <= STANDS_S:
        return None
    return at


__all__ = ["RECORDS_DIR", "STANDS_S", "failed", "passed", "path", "stands"]
