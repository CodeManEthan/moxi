"""`moxi launcher exit-session` and the exit log.

    exit_session(session_id)       # exit-session SESSION_ID|REQUEST_ID: exit one launch
    exits()                        # exits: the exit log, newest first

Anyone with a shell may exit a session the launcher launched. A session whose turns
session offers `exit` (Claude Code's) is exited through turns, and the consent is the
launch's own, the commands it granted turns (`MOXI_TURNS_COMMANDS`), which turns checks at
the exit. A Codex session under turns' Codex host offers no `exit`: it is ended by
stopping its host, the process its turns claim names, which ends its session on SIGTERM.
Any other session is refused `no-exit`. A plain harness's launch is ended at once by
its process tree (`end_plain`), with no quiet read. A launch with no session id that is
not plain is refused `no-session-id`.

The steps, in this process (no job: the exit is over before the verb returns):

1. The session (`target.find`): launched, claimed, live, and offering `exit` or hosted by
   turns' Codex host.
2. The run (`runs`, kind `exit`, mode `verb`), written at once with this process as its
   job. One open run per launch, so the exit loses at insert to any other act on the
   launch, and every other act loses to it while it lasts.
3. The quiet read. Anything holding (a turn, a subagent, a draft, a person, a read that
   failed) ends the run `held` with its word: nothing was done. A hold by subagents
   prints the relaunch's next step for the same list, with the exit to run again
   (`held_next`): for a list judged live, run the exit again once they finish; for one
   read only in part, again in a moment, and if it repeats send it to the launcher's
   owner; for one turns could not judge, trying again won't help, so send it to the
   owner. Each says once not to wake the session. A child session's launch
   (`fork.child_launch`) is the system's own session, so recent client activity does not
   count as a person for it; every other hold still does.
   An exit started because a child invocation or its parent ended skips this read and
   exits the child even while its turn runs.
4. The background shells. A background shell or Monitor the session runs (`claude`'s
   child shell, `background_shells`) holds the exit, word `shells`, unless the session
   has been idle an hour or more: cache's age of its last request, as a clear on expiry
   reads it (`recycle.SHELLS_IDLE_S`). With cache absent or unread the age is unknown and
   the shells hold. Once the session is that idle, its shells no longer hold, and
   Claude's exit dialog, answered with "Exit and stop tasks", stops them. A child list
   that can't be read holds `unreadable`. Park's exit skips this step (below).
5. The exit, through turns, with the turn number the quiet read saw. turns checks the
   consent, idleness and the number again. A refusal that clears by itself ends the run
   `held`; `not-allowed` and `unsupported` end it `not-exited`. For Codex under the host,
   in its place, SIGTERM to the host, then a wait of up to `HOST_STOP_S` seconds for it to
   end: `exited` when it has, `not-exited` when it still runs. In a slot the pane ends
   with the host, and there is no dialog.
6. For a Claude launch in a slot, Claude's exit dialog, answered through slots after its
   last checks, as a relaunch answers it; a check that fails there leaves the dialog for
   a person (`at-dialog`). Outside a slot the dialog can't be answered: unless turns saw the
   harness exit, the run ends `at-dialog` and a person answers it.
7. For a child session's launch (`fork.child_launch`) that exited, its granted sender is
   revoked (`firing.revoke_grant`).

**Every exit writes one row in the exit log**, whatever its verdict: `exited`, `held`,
`at-dialog`, `not-exited`, or `refused`, the last for a refusal met once the launch was
found (unclaimed, changed, not live, no exit offered, another run open), which has no run.
A session no launch holds is refused `not-launched` and logged nowhere. Exit codes: 0
exited; 1 at-dialog, not-exited, or a fault; 3 refused; 75 held.

**Park's exit** (`park_exit`) is the same run with mode `park` and three differences. It
waits for quiet, reading it every `PARK_POLL_S` until a deadline, instead of taking one
read; a refusal of turns' that clears by itself sends it back to that wait, and a
`run-open` refusal (another act on the launch) is tried again within the same wait, each
try logged. A client's activity does not hold it, at the quiet read or at the exit
dialog: copy mode still does, as do a turn, subagents, a draft and a read that failed.
And it does not read background shells at all: they never hold it, however recently
the session worked, and Claude's exit dialog stops them, since park comes before a
reboot that ends them anyway.
"""

from __future__ import annotations

import os
import signal
import sqlite3
import time
from collections.abc import Callable, Mapping
from datetime import datetime
from typing import Any

from moxi import exit as codes
from moxi import proc
from moxi import times

from . import (catalog, first, fork, job, quiet, recycle, relaunch, slots,
               store, target)

#: What each verdict exits with.
EXIT_CODES = {"exited": codes.OK, "held": codes.TEMPFAIL, "at-dialog": codes.ERROR,
              "not-exited": codes.ERROR, "refused": codes.REFUSED}
#: The relaunch steps' outcomes as an exit's: a check that failed at the dialog left it
#: for a person; a slot or pane that went away is not a seen exit.
OUTCOMES = {"exit-pending": "at-dialog", "relaunch-failed": "not-exited"}
#: The verdict an exit's run outcome is logged as; a fault is `not-exited`.
VERDICT_OF = {"error": "not-exited"}

#: How long an exit waits for a Codex host it sent SIGTERM to end, in seconds.
HOST_STOP_S = 15.0
# How often that wait looks, in seconds.
_HOST_POLL_S = 0.1
#: How long a plain launch's process tree gets to end after it is signalled, in seconds.
PLAIN_STOP_S = 1.0
# How often that wait looks, in seconds.
_PLAIN_POLL_S = 0.1
#: How often park's exit reads quiet again, and tries again a launch another run holds,
#: in seconds.
PARK_POLL_S = 3.0

LOOK = relaunch.LOOK
#: The folder whose snapshot file a Claude Code tool shell sources first: a background
#: shell and a Monitor each run as `<shell> -c "source <...>/shell-snapshots/<file> ..."`.
SHELL_SNAPSHOTS = "/shell-snapshots/"
Refused = relaunch.Refused
Result = relaunch.Result


def exit_session(session_id: str, *, dry_run: bool = False,
                 caller_env: Mapping[str, str] | None = None, turns: Any | None = None,
                 slots_api: Any = LOOK, settings: Mapping[str, Any] | None = None,
                 conn: sqlite3.Connection | None = None, cache: Any = LOOK,
                 read_shells: Callable[[int], list[int]] | None = None,
                 clock: Callable[[], float] = time.monotonic,
                 wall: Callable[[], float] = time.time,
                 sleep: Callable[[float], None] = time.sleep, mode: str = "verb",
                 deadline: float | None = None) -> Result:
    """Exit the launch named by session id or request id. Raises a refusal (logged as
    the launch is found); returns the verdict otherwise. A dry run takes the checks and
    the quiet read and writes nothing. `mode` is the run's (`verb`, or `park` for park's
    exit, which waits for quiet until `deadline` on `clock`, or `child`, which exits a
    child without waiting for quiet). `cache` stands in for cache's API and `read_shells`
    for `background_shells`."""
    env = dict(os.environ if caller_env is None else caller_env)
    current = settings if settings is not None else relaunch._settings()
    with relaunch._store(conn) as c:
        row = target.resolve_launch(c, session_id, turns=turns)
        if row is None:
            raise target.NotLaunched()
        if catalog.turns_by(row.harness, row.target) == "none":
            return end_plain(c, row, dry_run=dry_run, clock=clock, sleep=sleep)
        name = row.newest_session_id if row.request_id == session_id else session_id
        try:
            if not name:
                raise Refused("no-session-id",
                              f"launch {row.request_id} has no session id, so turns "
                              "can't be asked to exit it",
                              "a headless run ends by itself; exit any other in its "
                              "own terminal")
            api = _slots(slots_api)
            found = target.find(name, conn=c, turns=turns, slots_api=api)
        except (catalog.Refused, store.RunOpen) as exc:
            _on_refused(c, row, exc, dry_run=dry_run)
            raise
        try:
            shells = Shells(row, env, cache, read_shells or background_shells)
            result = _exit(c, found, api, env, current, shells, dry_run=dry_run, clock=clock,
                           wall=wall, sleep=sleep, mode=mode, deadline=deadline)
            if not dry_run and fork.child_launch(found.row) \
                    and (result.data or {}).get("outcome") == "exited":
                from . import firing

                firing.revoke_grant(found.row, turns=turns)
            return result
        except (catalog.Refused, store.RunOpen) as exc:
            _on_refused(c, found.row, exc, dry_run=dry_run)
            raise
        finally:
            found.close()


def end_plain(conn: sqlite3.Connection, row: store.LaunchRow, *,
              dry_run: bool = False, clock: Callable[[], float] = time.monotonic,
              sleep: Callable[[float], None] = time.sleep) -> Result:
    """End a launch's recorded process tree at once with `moxi.proc.end_tree`, on any
    target: a launch of a harness turns doesn't read (`catalog.traits`, `turns` of
    `none`), a plain harness's among them, has no turns session, so nothing reads whether
    it is mid-turn."""
    return end_process_tree(conn, row, dry_run=dry_run, clock=clock, sleep=sleep)


def end_process_tree(conn: sqlite3.Connection, row: store.LaunchRow, *,
                     dry_run: bool = False,
                     clock: Callable[[], float] = time.monotonic,
                     sleep: Callable[[float], None] = time.sleep) -> Result:
    """End a launch's recorded process tree without asking its turns endpoint.

    Plain launches have no endpoint. A child that failed at a startup screen has not
    claimed its endpoint yet, so its failed launch cleanup takes this path too, and so does
    the slot target for a launch the run queue made that failed at one.
    """
    rid = row.request_id
    sid = row.newest_session_id or row.session_id or ""
    data = {"session_id": sid or None, "request_id": rid, "slot": row.slot,
            "pid": row.pid}
    if row.pid is None or row.pid_started is None:
        refused = Refused("no-process", f"launch {rid} recorded no process to end",
                          "end it where it runs")
        _on_refused(conn, row, refused, dry_run=dry_run)
        raise refused
    root = proc.ProcId(int(row.pid), float(row.pid_started))
    if not proc.alive(root):
        refused = Refused("not-live", f"launch {rid} is not live", "nothing to exit")
        _on_refused(conn, row, refused, dry_run=dry_run)
        raise refused
    if dry_run:
        return Result(
            codes.OK,
            (f"would end launch {rid}'s process tree (pid {root.pid}) now: a "
             f"{row.harness} launch has no turns session, so whether it is mid-turn "
             "can't be read",),
            data={**data, "outcome": "dry-run"})
    try:
        proc.end_tree(root)
        deadline = clock() + PLAIN_STOP_S
        alive = proc.alive(root)
        while alive:
            remaining = deadline - clock()
            if remaining <= 0:
                break
            sleep(min(_PLAIN_POLL_S, remaining))
            alive = proc.alive(root)
    except Exception as exc:  # noqa: BLE001 - an end failure is the result
        error = str(exc)
    else:
        error = "it still runs" if alive else None
    if error is None:
        verdict, word = "exited", "ended"
        detail = f"its process tree (pid {root.pid}) was ended"
    else:
        verdict, word = "not-exited", "failed"
        detail = f"its process tree (pid {root.pid}) could not be ended: {error}"
    store.add_exit(conn, request_id=rid, session_id=sid, verdict=verdict, word=word,
                   detail=detail, slot=row.slot, pane_id=row.pane_id)
    return Result(EXIT_CODES[verdict], (f"launch {rid}: {verdict}: {detail}",),
                  data={**data, "outcome": verdict, "word": word, "detail": detail})


def _exit(conn: sqlite3.Connection, found: target.Target, api: Any, env: Mapping[str, str],
          current: Mapping[str, Any], shells: Shells, *, dry_run: bool, clock, wall,
          sleep, mode: str = "verb", deadline: float | None = None) -> Result:
    row, sid = found.row, found.session_id
    if not found.live or found.session is None:
        raise Refused("not-live", f"session {sid} is not live", "nothing to exit")
    try:
        offers = "exit" in found.session.capabilities
    except Exception as exc:
        raise target.TurnsFailed(exc) from exc
    host = None if offers else codex_host(row)
    if not offers and host is None:
        raise Refused("no-exit", f"the {row.harness} session does not offer exit through "
                                 "turns", "exit it in its own terminal")
    in_slot = host is None and row.target == "slot" and bool(row.slot) and _slots_here(api)
    data = {"session_id": sid, "request_id": row.request_id, "slot": row.slot}
    person_s = float(current["relaunch.person_s"])
    count_activity = mode != "park" and not fork.child_launch(row)
    if dry_run:
        relaunch._no_open_run(conn, row, api)
        reading = quiet.read(found.session, slot=row.slot if in_slot else None,
                             slots_api=api if in_slot else None, person_s=person_s,
                             count_activity=count_activity)
        hold = _held(reading, shells, found.session, count_shells=mode != "park")
        if hold is not None:
            step = held_next(hold)
            said = f"held: {hold}; nothing would be done now"
            return Result(codes.TEMPFAIL, (said + (f". Next: {step}" if step else ""),),
                          data={**data, "outcome": "held", "word": hold.word,
                                "detail": hold.detail, **({"next": step} if step else {})})
        how = ("by stopping its Codex host" if host is not None
               else f"through its exit dialog in slot {row.slot}" if in_slot
               else "through turns")
        stop = (f", stopping its {_count(shells.found)} (idle an hour or more)"
                if shells.found else "")
        return Result(codes.OK, (f"would exit session {sid} {how}{stop}",),
                      data={**data, "outcome": "dry-run", "shells": list(shells.found)})
    run = store.insert_run(
        conn, kind="exit", mode=mode, request_id=row.request_id, session_id=sid,
        by=first.actor(env), state="acting", slot=row.slot, pane_id=row.pane_id,
        job=own_job(), gone=lambda j: job.gone(j, slots_api=api))
    ran = ExitRun(conn, run, found, in_slot=in_slot, shells=shells, host=host,
                  slots_api=api, settings=current, clock=clock, wall=wall, sleep=sleep,
                  deadline=deadline)
    ran.act()
    ended = store.get_run(conn, run.run_id)
    verdict = ran.verdict
    step = held_next(ran.hold) if verdict == "held" else None
    lines = (_line(ended, verdict) + (f". Next: {step}" if step else ""),)
    return Result(EXIT_CODES.get(verdict, codes.ERROR), lines, ended,
                  {**data, "run_id": run.run_id, "outcome": verdict, "word": ended.word,
                   "detail": ended.detail, **({"next": step} if step else {})})


def held_next(hold: quiet.Hold | None) -> str | None:
    """The next step of an exit held by `hold`: for subagents, the relaunch's step for the
    same case with the exit to run again (`relaunch.subagents_next`), else None. The
    hold's words never say not to wake the session, so the step says it once."""
    if hold is not None and hold.word == "subagents":
        return relaunch.subagents_next(hold.case, "exit")
    return None


def _held(reading: quiet.Reading, shells: Shells, session: Any, *,
          count_shells: bool) -> quiet.Hold | None:
    """What holds the exit: the quiet read's first hold, then, when it is quiet and
    `count_shells`, the background shells'. Park leaves the shells out."""
    if not reading.quiet:
        return reading.first
    return shells.hold(session) if count_shells else None


class Shells:
    """The background shells step of one exit: `hold(session)` reads the session's
    shells and says whether they hold the exit; `found` is the pids it read."""

    def __init__(self, row: store.LaunchRow, env: Mapping[str, str], cache: Any,
                 read_shells: Callable[[int], list[int]]):
        self.row, self.env, self.cache, self.read_shells = row, env, cache, read_shells
        self.found: tuple[int, ...] = ()
        self.idle_s: float | None = None

    def hold(self, session: Any) -> quiet.Hold | None:
        """What holds the exit for the session's background shells, or None."""
        pid = getattr(session, "pid", None)
        try:
            if not isinstance(pid, int) or isinstance(pid, bool):
                raise OSError("turns gave no harness pid")
            self.found = tuple(self.read_shells(pid))
        except OSError as exc:
            return quiet.Hold("unreadable", f"the session's background shells can't be "
                                            f"read: {exc}")
        if not self.found:
            return None
        self.idle_s = self._idle_s(session)
        if self.idle_s is not None and self.idle_s >= recycle.SHELLS_IDLE_S:
            return None
        idle = ("for an unknown time (cache did not read it)" if self.idle_s is None
                else f"{int(self.idle_s)} s")
        return quiet.Hold("shells", f"{_count(self.found)} run (pid "
                                    f"{', '.join(map(str, self.found))}) and the session "
                                    f"has been idle {idle}; they stop with an exit only "
                                    "once it has been idle an hour")

    def _idle_s(self, session: Any) -> float | None:
        sid = getattr(session, "session_id", None) or self.row.newest_session_id \
            or self.row.session_id
        try:
            clock = recycle.cache_read(recycle.LOOK if self.cache is LOOK else self.cache,
                                       self.row, sid, self.env)
        except Exception:  # noqa: BLE001  (an unread cache is an unknown idle time)
            return None
        age = getattr(clock, "age_s", None)
        return float(age) if isinstance(age, (int, float)) and not isinstance(age, bool) \
            else None


def background_shells(pid: int) -> list[int]:
    """The pids of `pid`'s children that are Claude Code tool shells: each background
    shell and Monitor of the session `claude` process `pid` runs. Read between turns,
    when no tool call runs, every one is background work. The children are
    `proc.children`'s, in start order; a child whose command line can't be read (one that
    ended while it was read) is not counted. Raises `OSError` when the children can't be
    read: `pid` names no live process, or `proc.children` gives no answer."""
    found = proc.identity(pid)
    children = proc.children(found) if found is not None else None
    if children is None:
        raise OSError(f"process {pid}'s children can't be read")
    shells = []
    for child in children:
        argv = proc.cmdline(child.pid)
        if argv is not None and is_tool_shell(argv):
            shells.append(child.pid)
    return shells


def is_tool_shell(argv: list[str]) -> bool:
    """Whether `argv` is a Claude Code tool shell's: `<shell> -c "source
    <...>/shell-snapshots/<file> ..."`."""
    return (len(argv) >= 3 and argv[1] == "-c" and argv[2].startswith("source ")
            and SHELL_SNAPSHOTS in argv[2])


def _count(pids: tuple[int, ...]) -> str:
    return (f"{len(pids)} background shell or Monitor" if len(pids) == 1
            else f"{len(pids)} background shells or Monitors")


class ExitRun(job.RelaunchJob):
    """One exit-session run: the quiet read and the background shells, then the
    relaunch's exit and dialog steps, or for Codex under the host (`host`, the host
    process) the host's stop, in this process. Its outcome is its verdict."""

    kind = "exit"
    #: The verb's caller owns the target it found: the run keeps it, moved or not.
    follows_moves = False

    def __init__(self, conn: sqlite3.Connection, run: store.Run, found: target.Target, *,
                 in_slot: bool, shells: Shells, host: proc.ProcId | None = None,
                 deadline: float | None = None, **seams: Any):
        super().__init__(conn, run.run_id, **seams)
        self.run, self.target, self.row = run, found, found.row
        self.in_slot, self.host = in_slot, host
        self.shells = shells
        #: Park's exit waits for quiet until this time on `clock`; the verb's reads once.
        self.parking = run.mode == "park"
        self.child = run.mode == "child"
        self.deadline = deadline
        self.count_activity = not self.parking and not self.child
        if fork.child_launch(self.row):
            self.count_activity = False
        self.count_shells = not self.parking and not self.child
        # The exit starts at once: there is no wait for a stop to end.
        self.acting = True
        self.verdict = "not-exited"
        #: The quiet read's hold that ended the run `held`, else None.
        self.hold: quiet.Hold | None = None

    def check_stop(self) -> None:
        """An exit in this process has no stop signal to defer: Ctrl-C ends it."""

    def end(self, outcome: str, word: str | None = None, detail: str | None = None,
            **fields: Any) -> None:
        mapped = OUTCOMES.get(outcome, outcome)
        if mapped != outcome and word is None:
            word = outcome
        super().end(mapped, word, detail, **fields)

    def act(self) -> str:
        """Take the run's steps to its end and log its verdict; return the verdict."""
        try:
            self._prune()
            self.steps()
        except job.Ended:
            pass
        except BaseException as exc:  # a run never stays open on a fault or a Ctrl-C
            try:
                self.end("error", type(exc).__name__, job._words(exc))
            except job.Ended:
                pass
            if not isinstance(exc, Exception):
                self._log()
                raise
        self._log()
        return self.verdict

    def steps(self) -> None:
        while True:
            number = self._quiet()
            if not store.advance_run(self.conn, self.run_id, "acting", leaving=("acting",),
                                     turn_number=number):
                self._ended_under()
            self.guard()
            if self.host is not None:
                self.stop_host()
            try:
                kind, reason = self.exit(number)
                break
            except job.Again as exc:  # park's exit: back to the wait
                self.event("again", {"word": exc.word, "detail": exc.detail})
                self.sleep(PARK_POLL_S)
        if self.in_slot:
            self.dialog(number)
            self.end("exited", None, f"session {self.run.session_id} exited")
        if kind == "ran":
            self.end("exited", None, f"session {self.run.session_id} exited")
        said = f"{kind}: {reason}" if reason else kind
        self.end("at-dialog", reason or kind,
                 f"turns asked the session to exit and said {said}; the launch is not in "
                 "a slot, so if Claude's exit dialog is up, a person answers it")

    def stop_host(self) -> None:
        """Codex's exit: SIGTERM to its host, then the wait for the host to end."""
        host, sid = self.host, self.run.session_id
        self.event("stop-host", {"pid": host.pid})
        if proc.alive(host):
            try:
                os.kill(host.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            except OSError as exc:
                self.end("not-exited", "signal", f"the Codex host (pid {host.pid}) could "
                                                 f"not be stopped: {exc}")
        deadline = self.clock() + HOST_STOP_S
        while proc.alive(host):
            if self.clock() >= deadline:
                self.end("not-exited", "still-running",
                         f"the Codex host (pid {host.pid}) still runs "
                         f"{HOST_STOP_S:g} seconds after SIGTERM")
            self.sleep(_HOST_POLL_S)
        self.end("exited", None, f"session {sid} exited: its Codex host was stopped")

    def _quiet(self) -> int | None:
        """The quiet read and the background shells, once for the verb; for park, the
        quiet read alone, again every `PARK_POLL_S` until nothing holds or the deadline.
        Ends the run `held` with what still holds."""
        if self.child:
            return None
        session, row = self.target.session, self.row
        said: str | None = None
        while True:
            reading = quiet.read(session, slot=row.slot if self.in_slot else None,
                                 slots_api=self.slots_api if self.in_slot else None,
                                 person_s=float(self.setting("relaunch.person_s")),
                                 count_activity=self.count_activity)
            hold = _held(reading, self.shells, session, count_shells=self.count_shells)
            if hold is None:
                if self.shells.found:
                    self.event("shells", {"pids": list(self.shells.found),
                                          "idle_s": self.shells.idle_s})
                return reading.turn_number
            if not self._time_left():
                self.hold = hold
                self.end("held", hold.word, hold.detail)
            if hold.word != said:
                said = hold.word
                self.event("wait", {"word": hold.word, "detail": hold.detail})
            self.sleep(PARK_POLL_S)

    def _time_left(self) -> bool:
        return (self.parking and self.deadline is not None
                and self.clock() + PARK_POLL_S < self.deadline)

    def _transient(self, word: str, detail: str) -> None:
        if self._time_left():
            raise job.Again(word, detail)
        self.end("held", word, detail)

    def _log(self) -> None:
        ended = store.get_run(self.conn, self.run_id)
        if ended is None or ended.open:
            return
        verdict = VERDICT_OF.get(ended.outcome or "", ended.outcome)
        self.verdict = verdict if verdict in store.VERDICTS else "not-exited"
        store.add_exit(self.conn, run_id=self.run_id, request_id=ended.request_id,
                       session_id=ended.session_id, verdict=self.verdict, word=ended.word,
                       detail=ended.detail, slot=ended.slot, pane_id=ended.pane_id)


def codex_host(row: store.LaunchRow) -> proc.ProcId | None:
    """The host process of a launch turns finds by its host process
    (`catalog.turns_by`, `host`): one in mode `host` (Codex's host) or `acp` (turns' ACP
    host, any harness). It is the endpoint process its turns claim names, which for the
    host is the host itself. None for any other launch, and for a claim that names no
    start time."""
    if (catalog.turns_by(row.harness, row.target) != "host"
            or row.values.get("mode") not in ("acp", "host") or not row.endpoint):
        return None
    parsed = store.parse_endpoint(row.endpoint)
    if parsed is None or parsed[1] is None:
        return None
    return proc.ProcId(parsed[0], parsed[1])


def park_exit(session_id: str, *, deadline: float,
              clock: Callable[[], float] = time.monotonic,
              sleep: Callable[[float], None] = time.sleep, **given: Any) -> Result:
    """Exit `session_id` for park: `exit_session` with mode `park`, which waits for quiet
    until `deadline` on `clock`. A `run-open` refusal is tried again every `PARK_POLL_S`
    within the same wait, then raised. `given` is `exit_session`'s other keywords."""
    while True:
        try:
            return exit_session(session_id, mode="park", deadline=deadline, clock=clock,
                                sleep=sleep, **given)
        except store.RunOpen:
            if clock() + PARK_POLL_S >= deadline:
                raise
            sleep(PARK_POLL_S)


def own_job() -> str:
    """This process as a run's job: `proc:<pid>@<start time>`, tested with
    `moxi.proc.alive`."""
    me = proc.identity(os.getpid())
    if me is None:
        return f"proc:{os.getpid()}"
    return f"proc:{me.pid}@{me.started:.6f}"


def _on_refused(conn: sqlite3.Connection, row: store.LaunchRow, refused: BaseException,
             *, dry_run: bool) -> None:
    """Log a refusal met once the launch was found, with no run."""
    if dry_run:
        return
    code = getattr(refused, "code", None) or "run-open"
    problem = getattr(refused, "problem", None) or str(refused)
    store.add_exit(conn, request_id=row.request_id,
                   session_id=row.newest_session_id or row.session_id or "",
                   verdict="refused", word=code, detail=problem, slot=row.slot,
                   pane_id=row.pane_id)


def _slots(given: Any) -> Any:
    return slots.api() if given is LOOK else given


def _slots_here(api: Any) -> bool:
    if api is None:
        return False
    try:
        return bool(api.supported().ok)
    except Exception:  # noqa: BLE001  (slots that can't say: the dialog can't be answered)
        return False


def _line(run: store.Run, verdict: str) -> str:
    said = f"session {run.session_id}: {verdict}"
    if run.word and run.word != verdict:
        said += f" ({run.word})"
    if run.detail and verdict != "exited":
        said += f": {run.detail}"
    return said


# -- the exit log ---------------------------------------------------------------------------


def exits(*, limit: int | None = None, before: str | datetime | None = None,
          conn: sqlite3.Connection | None = None) -> Result:
    """The exit log, newest first: one line per exit, and `--json`'s rows."""
    try:
        with relaunch._store(conn) as c:
            rows = store.exits_log(c, limit=limit, before=before)
    except target.NotLaunched:
        rows = []
    lines = tuple(exit_line(r) for r in rows) or ("no exits",)
    return Result(codes.OK, lines, data={"exits": [r.as_json() for r in rows]})


def exit_line(row: store.ExitRow) -> str:
    """One line for an exit-log row."""
    said = f"{times.moment(row.at, show_seconds=True)} {row.verdict}"
    if row.word:
        said += f" ({row.word})"
    said += (f" session {row.session_id}, launch {row.request_id}"
             if row.session_id else f" launch {row.request_id}")
    if row.slot:
        said += f", slot {row.slot}"
    if row.run_id:
        said += f", run {row.run_id}"
    if row.detail and row.verdict != "exited":
        said += f": {row.detail}"
    return said


__all__ = ["EXIT_CODES", "HOST_STOP_S", "OUTCOMES", "PARK_POLL_S", "PLAIN_STOP_S",
           "SHELL_SNAPSHOTS",
           "VERDICT_OF", "ExitRun", "Refused", "Result", "Shells",
           "background_shells", "codex_host", "end_plain", "exit_line", "exit_session",
           "exits", "held_next", "is_tool_shell", "own_job", "park_exit"]
