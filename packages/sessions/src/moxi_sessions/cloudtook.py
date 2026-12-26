"""The id of a chat's cloud Claude Code session, handed over by the connector's `startup`:
the hand-off, which starts a child and waits on nothing, and the child's pull of the
session before it.

**The hand-off** (`hand_off(session, identity)`), which sessions' connector provider calls
for each id `startup` is given, with the identifier that call gave, does nothing while
`cloud.enabled` is off or the config can't be read. Otherwise it checks the id's form
(`cloud.parse`), a string test, and starts one detached child by its path in this
environment (`moxi.paths.script`):

    moxi-sessions-cloud --took <session_ key> --at <time> --identity <name>

`--at` is when `startup` handed the id over, in UTC to the microsecond
(`cloud.handover_stamp`), so two children that run at once keep `startup`'s order.
`--identity` is the identifier, left out when there is none; its form is the connector's
to check (an identifier never begins with `-`), and the hand-off checks it no further. The
child's output is appended to sessions' cloud log (`cloud.log_path()`), which the core's
logging rolls. The hand-off takes no lock, reads no file but the config, and never
raises. A child that can't start leaves one line in sessions' log, and `start_failure()`
says so until a later hand-off starts one: that start's id is not recorded.

**The child** (`moxi_sessions.cloudcli`) records the id, its hand-over and its name under
the list lock alone (`cloud.record_handover`). When the entry's name changed and a copy of
the session is stored, it tells the hearers of `moxi.sessions.stored` its store id
(`cloudpull.tell_stored`), so memory has the name without waiting for a pull. Then, when
the hand-over made another session of the same identifier the previous one, it pulls it
with `pull_previous`: the way a hand pull goes (the pull lock, the look for
its copy's folder, `cloudpull.place_copies`, the stored ids told once to the hearers of
`moxi.sessions.stored`, the stop's notice), except that a session removed meanwhile is not
recorded again.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime

from moxi import files, paths, proc
from moxi.log import LOG_FILE_ENV

from . import cloud, cloudpull, cloudstop, settings

#: The console script the child runs as.
SCRIPT = "moxi-sessions-cloud"
#: The line a child that can't start leaves, and the status row's text.
NOT_STARTED = ("a chat's cloud session id wasn't recorded: the child that records it "
               "couldn't start ({why})")

_log = logging.getLogger("moxi.sessions")
_failure_lock = threading.Lock()
_failure: str | None = None


def took_argv(script: str | os.PathLike, key: str, at: str,
              identity: str | None = None) -> list[str]:
    """The child's command line for the session `key` handed over at `at` for the
    identifier `identity`, which is left out when it is None or empty."""
    argv = [os.fspath(script), "--took", key, "--at", at]
    return [*argv, "--identity", identity] if identity else argv


def start_failure() -> str | None:
    """The line of the last hand-off whose child couldn't start, or None once a later one
    started (or none failed)."""
    with _failure_lock:
        return _failure


def _keep_failure(line: str | None) -> None:
    global _failure
    with _failure_lock:
        _failure = line


def hand_off(session: str, identity: str | None = None, *,
             now: Callable[[], datetime] = lambda: datetime.now(UTC)) -> bool:
    """Start the child that records `session` for the identifier `identity` (see the
    module's docs), and return whether one started. Never raises."""
    try:
        if not settings.cloud_enabled():
            return False
        key, _ = cloud.parse(session)
    except Exception:  # noqa: BLE001 -- an unreadable config or a bad form: nothing to do
        return False
    try:
        at = cloud.handover_stamp(now())
        log_file = cloud.log_path()
        files.private_dir(log_file.parent)
        proc.spawn(took_argv(paths.script(SCRIPT), key, at, identity), detached=True,
                   output=log_file, env={**os.environ, LOG_FILE_ENV: str(log_file)})
    except Exception as exc:  # noqa: BLE001 -- the hand-off never fails startup
        line = NOT_STARTED.format(why=str(exc) or type(exc).__name__)
        try:
            _log.error("cloud: %s", line)
        finally:
            _keep_failure(line)
        return False
    _keep_failure(None)
    return True


def pull_previous(key: str, *, wait_s: float,
                  now: Callable[[], float] = time.time) -> cloudpull.Pulled:
    """Pull the previous session `key` and look for its copy's folder as a hand pull
    does, but never record it again: one removed meanwhile answers `failed` with
    `cloudpull.NOT_LISTED`. Raises `cloudstop.Stopped`, and starts nothing, while pulls are
    stopped."""
    pulled = cloudpull.pull(key, wait_s=wait_s, now=now)
    cloudpull.tell_stored([*cloudpull.changed_ids([pulled]),
                           *cloudpull.place_copies([key], now=now())])
    if pulled.stop is not None:
        cloudstop.tell(pulled.stop)
    return pulled


__all__ = ["NOT_STARTED", "SCRIPT", "hand_off", "pull_previous", "start_failure",
           "took_argv"]
