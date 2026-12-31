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

A run with a wall-clock bound (the row's values hold `wall_clock_s`, `BOUND`, which the
run queue sets on each launch it makes) is ended by its waiter once the harness has run
that long from the start time on its row: the waiter reads the clock at each poll, ends
the harness's whole tree with the tree ender (`moxi.proc.end_tree`, from the row's pid and
start time, so a pid used again is never ended), reads the exit and writes the `ended`
event with `cause = "wall-clock"`, the bound and who ended it, `waiter`, and, for a
build job's run past its stop, `in_hand_in` as its watch reads the hand-in just before.
A launch with no bound is waited on for as long as it runs.

A build job's run past its stop is ended the same way once its watch says it made no
hand-in progress for `queue.stop_grace_minutes` (`stop_due`): its tree ended with the
same tree ender, then the hand-off written for it when it wrote none (`write_stub`), then
the `ended` event with `cause = "stop-idle"` (`STOP_IDLE`), `stop_end` and `by`. A wall
clock due at the same poll wins.

A queued run's waiter also watches its run while it runs (`wrapup.watch`): at the
queue's switch-off it asks the run to wrap up once, or lets it finish, as
`queue.on_switch_off` says; a slot run's waiter exits its session once its first turn has
ended, through turns or, for a plain harness, from its own record through sessions,
unless its job set `--keep-open`; and a build job's run past its stop is ended once it
makes no hand-in progress.

A queued slot run has a waiter too (`moxi launcher wait REQUEST_ID --slot`,
`tick.follow_slot`), started by the tick beside the slot launch. It is not the harness's
parent, so it watches the row's pid and start time, and when it sees the harness gone
while the slot's server still answers it writes the run's `ended` event with no
status; with the server gone too it writes nothing, and the run reads lost. It ends a run
at its bound, and a build job's run idle past its stop, as this waiter does.

The waiter starts the harness in a job scope of its own, bound to the waiter, when its
kind's figures are on (`jobcap`): a queued run's at `memory.job_*`, any other launch's at
`memory.session_*`. The scope keeps the harness's pid, so the row is unchanged; its values
gain the cap. A cap that is on and can't be made, or that refuses the launch, ends the
row `failed`, `spawn-failed`, saying why, and nothing starts. The `ended` event of a run
in a scope names the scope's `oom_kills` count. The kernel's record of the harness's
own death at its limit gives `cause = "memory"`; on Windows,
`cause = "memory"` when the job's memory limit ended the job.

A queued command job uses the headless path unchanged: its argv is the child command, so
the waiter provides the same detached no-shell spawn, log, pid, exit event, wall clock and
tree end as it does for a headless harness.
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from moxi import exit as exits
from moxi import paths, proc
from moxi.config import ConfigError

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
#: The key of the launch's values that holds its wall-clock bound, in seconds.
BOUND = "wall_clock_s"
#: The key of the launch's values that says whether the run queue made it, true or false.
QUEUED = "queued"
#: `is_queued` in SQL, over a launch row's `values_json`.
QUEUED_SQL = ("(CASE WHEN NOT json_valid(values_json) THEN 0"
              f" WHEN json_type(values_json, '$.{QUEUED}') = 'true' THEN 1"
              f" WHEN json_type(values_json, '$.{QUEUED}') = 'false' THEN 0"
              f" ELSE COALESCE(json_type(values_json, '$.{BOUND}') IN ('integer', 'real'), 0)"
              " END)")
#: An `ended` event's `cause` for a run its wall-clock bound ended.
WALL_CLOCK = "wall-clock"
#: An `ended` event's `cause` for a build job's run its waiter ended past its stop, once
#: it made no hand-in progress for `queue.stop_grace_minutes`.
STOP_IDLE = "stop-idle"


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
    `spawning` (its target gave up waiting) gets no harness: one started is ended.

    The harness starts in a job scope bound to this process when its kind's figures are
    on (`jobcap.plan`): a queued run's at `memory.job_*`, any other's at
    `memory.session_*`; the row keeps the cap. A cap that is on and can't be made, or
    that refuses the launch, ends the row `failed`, `spawn-failed`, and nothing starts."""
    from . import jobcap, targets

    try:
        made = jobcap.plan(_kind(conn, request_id), request_id)
    except (jobcap.Refused, ConfigError) as exc:
        words = exc.words if isinstance(exc, jobcap.Refused) else str(exc)
        targets.fail(conn, request_id, targets.SPAWN_FAILED,
                     f"{command[0]} was not started: {words}")
        return None
    capped = {} if made is None else {"cap": made}
    if made is not None:
        store.add_values(conn, request_id, **{jobcap.CAP: jobcap.described(made)})
    start_exc = None
    pid = None
    moved = False
    started_at = store.now()

    def spawn() -> None:
        nonlocal pid, start_exc
        try:
            pid = targets._spawn(list(command), detached=True, output=output,
                                 env=dict(os.environ if env is None else env), cwd=cwd,
                                 **capped)
        except OSError as exc:
            start_exc = exc

    def mark_started(cgroup: str | None = None) -> bool:
        ident = proc.identity(pid)
        started = store._move_state(
            conn, request_id, "started", reason=None, leaving=("spawning",),
            at=store.now(), pid=pid,
            pid_started=ident.started if ident is not None else None)
        if started and made is not None:
            cap = {**jobcap.described(made), "pid": pid, "started_at": started_at}
            if cgroup:
                cap["cgroup"] = cgroup
            store.add_values(conn, request_id, **{jobcap.CAP: cap})
        return started

    if made is None:
        with store._writing(conn):
            row = store.get(conn, request_id)
            if row is None or row.state != "spawning":
                return None
            spawn()
            moved = pid is not None and mark_started()
    else:
        # A capped start waits for its scope (up to the core's CAP_START_S), so it is
        # made outside the launch log's write lock; the move to `started` still leaves
        # only `spawning`, and a harness whose row left it meanwhile is ended below.
        row = store.get(conn, request_id)
        if row is None or row.state != "spawning":
            return None
        spawn()
        if pid is not None:
            cgroup = None
            if made.backend == "scope":
                cgroup = jobcap.cgroup_of(pid)
                if not cgroup or cgroup.rsplit("/", 1)[-1] != made.unit:
                    cgroup = jobcap.planned_cgroup(made, os.environ)
            with store._writing(conn):
                moved = mark_started(cgroup)
    if start_exc is not None:
        targets.fail(conn, request_id, targets.SPAWN_FAILED,
                     f"{command[0]} could not be started: {start_exc}")
        return None
    if not moved or pid is None:
        ident = proc.identity(pid) if pid is not None else None
        if ident is not None:
            proc.end_tree(ident)
        elif pid is not None:
            targets._end_process(pid)
        return None
    return pid


def _kind(conn, request_id: str) -> str:
    """The job-scope kind of launch `request_id`: a queued run's (one the run queue made)
    or any other session's."""
    from . import jobcap, queue_store

    try:
        queued = queue_store.of_request(conn, request_id) is not None
    except sqlite3.Error:
        queued = False
    return jobcap.JOB if queued else jobcap.SESSION


def ended_detail(code: int) -> dict[str, object]:
    """An `ended` event's detail for exit code `code` as `proc.status` gives it: on
    POSIX a negative code is the signal that ended the process."""
    if code < 0 and os.name != "nt":
        return {"status": None, "signal": -code}
    return {"status": code, "signal": None}


def bound_of(row) -> int | None:
    """The wall-clock bound launch `row` carries, in seconds, or None."""
    value = (row.values or {}).get(BOUND) if row is not None else None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        return None
    return int(value)


def is_queued(values: Mapping[str, object] | None) -> bool:
    """Whether the launch whose row holds `values` is one the run queue made: its `QUEUED`
    mark, and for a row from before the mark, whether it holds a wall-clock bound
    (`BOUND`), which only the queue set on a launch then."""
    values = values or {}
    mark = values.get(QUEUED)
    if isinstance(mark, bool):
        return mark
    bound = values.get(BOUND)
    return isinstance(bound, (int, float)) and not isinstance(bound, bool)


def past_bound(row, *, now: float | None = None) -> bool:
    """Whether launch `row`'s harness has run past its wall-clock bound: False for a row
    with no bound or no start time."""
    bound = bound_of(row)
    if bound is None or row.pid_started is None:
        return False
    return (time.time() if now is None else now) >= float(row.pid_started) + bound


def end_at_bound(row, *, reap: bool = True) -> None:
    """End launch `row`'s harness tree with the tree ender, from its pid and start time.
    The waiter, the harness's parent, passes `reap` false and reads the exit itself."""
    if row.pid and row.pid_started is not None:
        proc.end_tree(proc.ProcId(int(row.pid), float(row.pid_started)), reap=reap)


def bound_detail(row, by: str) -> dict[str, object]:
    """The part of an `ended` event a wall-clock end adds: its cause, bound and ender."""
    return {"cause": WALL_CLOCK, "bound_s": bound_of(row), "by": by}


def stop_due(watch) -> dict[str, object] | None:
    """The part of an `ended` event a stop-idle end adds, when `watch` (`wrapup.Watch`)
    says its run is due to end so: `cause` `STOP_IDLE` and `stop_end`. None for a watch
    that says nothing of it, and when asking it fails."""
    ask = getattr(watch, "stop_due", None)
    if not callable(ask):
        return None
    try:
        found = ask()
    except Exception:  # noqa: BLE001 -- a watch never ends its waiter
        return None
    return dict(found) if isinstance(found, Mapping) else None


def in_hand_in(watch) -> dict[str, object]:
    """`{"in_hand_in": ...}` for a wall-clock end, as `watch` reads its run's hand-in once
    more just before it; nothing for a run it doesn't read so, and when asking fails."""
    ask = getattr(watch, "in_hand_in", None)
    if not callable(ask):
        return {}
    try:
        found = ask()
    except Exception:  # noqa: BLE001 -- a watch never ends its waiter
        return {}
    return {"in_hand_in": found} if isinstance(found, bool) else {}


def write_stub(conn, row, cut: dict[str, object], *, say=None) -> None:
    """Write the hand-off a stop-idle end leaves for a run that wrote none
    (`handoffs.write_stop_stub`), and note in `cut`'s `stop_end` whether it was written.
    One that can't be written is said through `say` (else printed to the run log) and
    noted; nothing raises."""
    from . import handoffs

    found = cut.get("stop_end")
    stop_end = dict(found) if isinstance(found, Mapping) else {}
    try:
        written, why = handoffs.write_stop_stub(conn, row, stop_end)
    except Exception as exc:  # noqa: BLE001 -- the run settles whatever the stub does
        written, why = False, f"{type(exc).__name__}: {exc}"
    stop_end["stub"] = written
    if why is not None:
        stop_end["stub_unwritten"] = why
        line = f"launch {row.request_id}: stop end: no hand-off written for it: {why}"
        try:
            (say or (lambda text: print(text, flush=True)))(line)
        except (OSError, ValueError):
            pass
    cut["stop_end"] = stop_end


def follow(conn, request_id: str, pid: int, *,
           status: Callable[[int], int | None] = proc.status,
           clock: Callable[[], float] = time.time,
           watch: Callable[[object], None] | None = None,
           kills=None, log: proc.KillLog | None = None) -> dict[str, object]:
    """Wait for the harness `pid` this process started to end, and write its `ended`
    event; end its tree first when it runs past the row's wall-clock bound. `watch`, when
    given, is called with the row at each poll while the harness runs. `kills`, when
    given (`jobcap.Kills`), reads how many processes the kernel has killed in the run's
    job scope at its MemoryMax, and the wait between polls wakes at each change of it: a
    count above 0 goes in the event as `oom_kills`. The journal (`log` can stand in for
    it) identifies the process or unit that memory ended. Windows' job status identifies
    an end by its memory limit. Returns the event's detail."""
    row = store.get(conn, request_id)
    own = row is not None and row.pid == pid
    bounded = own and bound_of(row) is not None
    cut: dict[str, object] = {}
    while True:
        if watch is not None and not cut:
            watch(store.get(conn, request_id))
        if bounded and not cut and past_bound(row, now=clock()):
            held = in_hand_in(watch)
            end_at_bound(row, reap=False)
            cut = {**bound_detail(row, WAITER), **held}
        if own and not cut and (stop := stop_due(watch)) is not None:
            end_at_bound(row, reap=False)
            cut = {**stop, "by": WAITER}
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
        if kills is not None:
            kills.wait(WAIT_POLL_S)
        else:
            time.sleep(WAIT_POLL_S)
    ended_at = store.now()
    if cut.get("cause") == STOP_IDLE:
        write_stub(conn, row, cut)
    from . import jobcap

    killed = kills.read() if kills is not None else 0
    if killed:
        detail["oom_kills"] = killed
    if own and not cut:
        signal = detail.get("signal")
        until = store.parse_time(ended_at).timestamp()
        found = jobcap.memory_records(row, until, wait=signal == 9, log=log)
        detail.update(jobcap.memory_end(row, found, until, signal=signal,
                                       infer=detail.get("unread") is True))
        if detail.get("memory_end") == "own" or jobcap.job_limit_ended(row, detail.get("status")):
            detail["cause"] = jobcap.MEMORY
    elif not cut and jobcap.job_limit_ended(row, detail.get("status")):
        detail["cause"] = jobcap.MEMORY
    detail.update(cut)
    if watch is not None:
        at_end = getattr(watch, "at_end", None)
        if callable(at_end):
            try:
                at_end()
            except Exception:  # noqa: BLE001 -- a watch never ends its waiter
                pass
    detail["at"] = ended_at
    store.add_event(conn, ENDED, detail, request_id=request_id)
    return detail


def run(request_id: str, *, db: str, log: str, cwd: str, command: Sequence[str],
        after: Callable[[object, str, dict], None] | None = None,
        watch: Callable[[object, str], Callable[[object], None] | None] | None = None
        ) -> int:
    """`moxi launcher wait`: record this waiter, start the harness, wait for its end and
    write it; then `after(conn, request_id, detail)`, when given. `watch(conn,
    request_id)`, when given, makes the watch `follow` calls at each poll (None: none).
    Returns 0, or 1 when the harness could not be started."""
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
        kills = _kills(store.get(conn, request_id))
        try:
            detail = follow(conn, request_id, pid,
                            watch=watch(conn, request_id) if watch is not None else None,
                            kills=kills)
        finally:
            if kills is not None:
                kills.close()
        if after is not None:
            after(conn, request_id, detail)
        return exits.OK
    finally:
        conn.close()


def _kills(row):
    """The reading of launch `row`'s job scope's kernel kills (`jobcap.Kills`), when it
    has a scope whose cgroup it recorded."""
    from . import jobcap

    cap = jobcap.cap_of(row)
    cgroup = cap.get("cgroup") if cap is not None else None
    if not isinstance(cgroup, str) or not cgroup:
        return None
    return jobcap.Kills(cgroup)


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


__all__ = ["BOUND", "ENDED", "QUEUED", "QUEUED_SQL", "START_S", "STOP_IDLE", "WAITER",
           "WALL_CLOCK", "argv", "begin", "bound_detail", "bound_of", "end_at_bound",
           "ended_detail", "ended_event", "follow", "in_hand_in", "is_queued", "past_bound",
           "run", "start", "stop_due", "waiter_of", "write_stub"]
