"""The waiter: every headless launch's harness runs as the child of a small detached
launcher process, which records it, waits for it to end and writes that end.

The headless target starts the waiter (`moxi launcher wait`) with `moxi.proc.spawn(
detached=True)`, so it outlives whatever started the launch, and waits up to `START_S`
for the waiter's `started` write. The waiter starts the harness detached as its own
child, its output appended to the launch's run log, and writes the harness's pid and start
time on the launch row: the same `started` write the target made itself before, so the
row's pid is the harness's and every reader of it (comms' first-turn deliverer, a failed
bind's SIGTERM, `running()`, `live.alive`, the tree ender) sees the harness, as before.
The waiter's own pid and start time go in the row's values as `waiter`. A harness the
waiter can't start ends the row `failed`, `spawn-failed`, written by the waiter.

When the harness exits, the waiter writes the run's end to the launch log as an `ended`
event: its exit status, or on Linux and macOS the signal that ended it, and the time.
The tree ender starts at the row's pid, the harness; the waiter is its parent and not in
its tree, so it lives on, sees the exit and writes the end. A waiter that dies writes
nothing: while the row's pid lives the run is running, and once it is gone with no
`ended` event the run was lost.

A slot run has no waiter of this kind: its end is the launcher's own record.
"""

from __future__ import annotations

import json
import os
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from moxi import exit as exits
from moxi import paths, proc

from . import store

#: How long the headless target waits for the waiter's `started` write, in seconds.
START_S = 10.0
#: How often the target reads the row while it waits, and the waiter its harness.
POLL_S = 0.1
WAIT_POLL_S = 0.5
#: The launch log event the waiter writes when its harness ends.
ENDED = "ended"
#: The key of the launch's values that holds the waiter's own process.
WAITER = "waiter"


def argv(request_id: str, *, db: str | os.PathLike, log: str | os.PathLike,
         cwd: str, command: Sequence[str]) -> list[str]:
    """The waiter's command: `moxi launcher wait REQUEST_ID --db DB --log LOG --cwd DIR
    --argv JSON`, the harness's command a JSON list, with `moxi` from this environment's
    scripts."""
    return [str(paths.script("moxi")), "launcher", "wait", request_id, "--db", str(db),
            "--log", str(log), "--cwd", cwd, "--argv", json.dumps(list(command))]


def start(launch, command: Sequence[str], output: Path, *,
          spawn: Callable[..., int] | None = None) -> int | None:
    """Start the waiter for the headless `launch` and wait up to `START_S` for its write.
    Returns the harness's pid once the row is `started`; None once it is `failed` (the
    waiter wrote why). Raises `OSError` when the waiter can't be started, and
    `TimeoutError` when it wrote nothing in time."""
    from . import targets

    db = store.path(launch.deliverer_env)
    spawn = spawn or targets._spawn
    spawn(argv(launch.request_id, db=db, log=output, cwd=launch.cwd, command=command),
          detached=True, output=output, env=dict(launch.env), cwd=launch.cwd)
    deadline = time.monotonic() + START_S
    while True:
        row = store.get(launch.conn, launch.request_id)
        if row is not None and row.state != "spawning":
            return row.pid if row.state != "failed" else None
        if time.monotonic() >= deadline:
            raise TimeoutError(f"the waiter wrote no start in {START_S:g} s")
        time.sleep(POLL_S)


def begin(conn, request_id: str, command: Sequence[str], *, cwd: str,
          output: str | os.PathLike, env: Mapping[str, str] | None = None) -> int | None:
    """Start the harness detached, its output appended to `output`, and write its
    `started`; or end the row `failed`, `spawn-failed`, and return None. A row no longer
    `spawning` (its target gave up waiting) gets no harness: one started is ended."""
    from . import targets

    try:
        pid = targets._spawn(list(command), detached=True, output=output,
                             env=dict(os.environ if env is None else env), cwd=cwd)
    except OSError as exc:
        targets.fail(conn, request_id, targets.SPAWN_FAILED,
                     f"{command[0]} could not be started: {exc}")
        return None
    targets._on_started(conn, request_id, pid)
    row = store.get(conn, request_id)
    if row is None or row.pid != pid:
        targets._end_process(pid)
        return None
    return pid


def ended_detail(code: int) -> dict[str, object]:
    """An `ended` event's detail for exit code `code` as `proc.status` gives it: on
    POSIX a negative code is the signal that ended the process."""
    if code < 0 and os.name != "nt":
        return {"status": None, "signal": -code}
    return {"status": code, "signal": None}


def follow(conn, request_id: str, pid: int, *,
           status: Callable[[int], int | None] = proc.status) -> dict[str, object]:
    """Wait for the harness `pid` this process started to end, and write its `ended`
    event. Returns the event's detail."""
    while True:
        try:
            code = status(pid)
        except LookupError:
            # Not this process's child to read: its end is known only by its going.
            ident = proc.identity(pid)
            if ident is None or not proc.alive(ident):
                detail: dict[str, object] = {"status": None, "signal": None,
                                             "unread": True}
                break
            code = None
        if code is not None:
            detail = ended_detail(code)
            break
        time.sleep(WAIT_POLL_S)
    detail["at"] = store.now()
    store.add_event(conn, ENDED, detail, request_id=request_id)
    return detail


def run(request_id: str, *, db: str, log: str, cwd: str, command: Sequence[str],
        after: Callable[[object, str, dict], None] | None = None) -> int:
    """`moxi launcher wait`: record this waiter, start the harness, wait for its end and
    write it; then `after(conn, request_id, detail)`, when given. Returns 0, or 1 when the
    harness could not be started."""
    if not command:
        print("moxi launcher wait: no command to run", file=sys.stderr)
        return exits.USAGE
    conn = store.connect(db)
    try:
        me = proc.identity(os.getpid())
        store.add_values(conn, request_id, **{WAITER: {
            "pid": os.getpid(), "started": me.started if me is not None else None}})
        pid = begin(conn, request_id, command, cwd=cwd, output=log)
        if pid is None:
            return exits.ERROR
        detail = follow(conn, request_id, pid)
        if after is not None:
            after(conn, request_id, detail)
        return exits.OK
    finally:
        conn.close()


def waiter_of(row) -> Mapping[str, object] | None:
    """The waiter a launch row records, or None."""
    value = (row.values or {}).get(WAITER) if row is not None else None
    return value if isinstance(value, Mapping) else None


def ended_event(conn, request_id: str):
    """The `ended` event the waiter wrote for launch `request_id`, or None."""
    for event in store.events(conn, request_id):
        if event.kind == ENDED:
            return event
    return None


__all__ = ["ENDED", "START_S", "WAITER", "argv", "begin", "ended_detail", "ended_event",
           "follow", "run", "start", "waiter_of"]
