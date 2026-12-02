"""Asking a queued run to wrap up, and what a queued run's waiter watches while it runs.

    ask(conn, request_id, why, lock=...)   # one wrap-up steer per run, through turns
    watch(conn, request_id, lock=..., slot=False)   # the waiter's watch, or None

**The wrap-up steer.** A queued run is asked to wrap up at most once: when its rotation
entry's rule answers `wrap` (the tick's step 8), or when the queue's switch is turned off
and `queue.on_switch_off` is `wrap`. The steer goes into the turn now running through
turns (`Session.steer`): stop at a consistent point, commit what is done, write the
hand-off to the run's own file, and end the turn. It lands at the next tool boundary;
nothing is interrupted or ended. A run turns can't reach (a plain harness, a headless
Codex run where turns' Codex host can't start, a session turns doesn't find) gets no
steer and runs until it ends or reaches its wall-clock bound. Each ask writes a `wrap`
event on the job, with why it was asked and what came of it, and the run records it
(`wrap`): a run whose steer went in (`wrap_asked`) and that then writes `state: left`
continues with its hand-off and is not counted as a hand-off nobody asked for.

**The waiter's watch** (`watch`), for a launch a queued job made:

- the switch: every `SWITCH_POLL_S` it reads `queue.enabled`; at the first read of false
  it asks the run to wrap up once when `queue.on_switch_off` is `wrap` (the default), and
  asks nothing when it is `finish`, so the run goes on to its end. It then watches the
  switch no more.
- a slot run's first turn: unless the job set `--keep-open`, once the first turn was sent
  and has ended (turns reads a turn started and none open), it exits the session with the
  launcher's `exit-session`, which reads the session quiet first; a held exit is tried
  again every `EXIT_POLL_S`. A slot run turns can't reach runs until someone ends it or
  its wall-clock bound does.

A watch never raises into its waiter: whatever fails is left, and the waiter goes on
following its run.
"""

from __future__ import annotations

import os
import sqlite3
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from moxi import files

from . import catalog, first, queue_store, store

#: How often the waiter reads the queue's switch, in seconds.
SWITCH_POLL_S = 30.0
#: How often a slot run's waiter tries its first-turn exit again, in seconds.
EXIT_POLL_S = 30.0
#: How long the steer waits for turns to say it went in, in seconds.
STEER_WAIT_S = 30.0
#: How long a waiter waits for the queue's lock to record its ask.
LOCK_WAIT_S = 60.0
#: The steer's text: why it is asked, then the run's hand-off destination.
STEER = ("The run queue asks you to wrap up now ({why}). Stop at a consistent point, "
         "commit what is done, write your hand-off, and end your turn. ")
#: The queue event an ask writes.
EVENT = "wrap"
#: Why each ask is made, for the steer and the event.
SWITCH_OFF = "the queue was switched off"


def _turns() -> Any | None:
    return first.turns_api(quiet=True)


def session_of(row: store.LaunchRow, turns: Any) -> Any | None:
    """turns' live session for launch `row`, or None: by session id, or for a Codex
    launch under turns' host by its exact harness pid."""
    if row.harness == "codex":
        return turns.find(harness_pid=int(row.pid)) if row.pid else None
    name = row.newest_session_id or row.session_id
    return turns.find(session_id=name) if name else None


def ask(conn: sqlite3.Connection, request_id: str, why: str, *, lock: Path | None,
        turns: Any | None = None, wait_s: float = LOCK_WAIT_S) -> str:
    """Ask launch `request_id`'s run to wrap up, once: the steer through turns, then the
    ask recorded on its job's run with a `wrap` event. `lock` is the queue's lock to take
    for the record (None: the caller holds it). Returns a few words on what came of it;
    `asked-before` when the run was asked already, and `no-job` when no running queued job
    has that run."""
    job = _running_job(conn, request_id)
    if job is None:
        return "no-job"
    if (job.runs[-1] if job.runs else {}).get(EVENT):
        return "asked-before"
    row = store.get(conn, request_id)
    outcome, detail = _steer(row, why, turns=turns)
    record = {"why": why, "outcome": outcome, **({"detail": detail} if detail else {}),
              "at": store.now()}
    try:
        if lock is None:
            _record(conn, request_id, record)
        else:
            with files.lock(lock, timeout_s=wait_s):
                _record(conn, request_id, record)
    except files.LockTimeout:
        pass
    return outcome + (f": {detail}" if detail else "")


def _running_job(conn: sqlite3.Connection, request_id: str) -> queue_store.Job | None:
    job = queue_store.of_request(conn, request_id)
    if job is None or job.request_id != request_id or job.state != "running" \
            or job.is_command:
        return None
    return job


def _steer(row: store.LaunchRow | None, why: str, *, turns: Any | None
           ) -> tuple[str, str | None]:
    """Hand the steer to `row`'s session: (`started`, None), (`refused`, reason),
    (`unconfirmed`, why) when turns can't say whether it went in, or (`unreachable`, why)
    when turns can't reach the session."""
    if row is None:
        return "unreachable", "the launch is gone"
    if catalog.plain(row.harness):
        return "unreachable", f"turns reaches no {row.harness} session"
    turns = _turns() if turns is None else turns
    if turns is None:
        return "unreachable", "turns can't be loaded"
    path = row.values.get("handoff_to")
    text = STEER.format(why=why) + (first.HANDOFF_TO.format(path=os.fspath(path))
                                    if path else "")
    session = None
    try:
        session = session_of(row, turns)
        if session is None:
            return "unreachable", "turns finds no live session for the run"
        delivery = session.steer(text, by="launcher", ref=f"queue-wrap:{row.request_id}")
        value = delivery.wait_started(STEER_WAIT_S)
    except TimeoutError:
        return "unconfirmed", f"not started within {STEER_WAIT_S:g} s"
    except Exception as exc:  # noqa: BLE001 -- turns' failure is said, never raised
        return "unreachable", _why(exc)
    finally:
        _close(session)
    kind = getattr(value, "KIND", None)
    if kind == "started":
        return "started", None
    if kind == "refused":
        return "refused", str(getattr(value, "reason", "") or "refused")
    return "unconfirmed", str(getattr(value, "reason", "") or kind or "no answer")


def _record(conn: sqlite3.Connection, request_id: str, record: Mapping[str, Any]) -> None:
    job = _running_job(conn, request_id)
    if job is None:
        return
    runs = [dict(r) for r in job.runs]
    if not runs or runs[-1].get(EVENT):
        return
    runs[-1][EVENT] = dict(record)
    if record["outcome"] in ("started", "unconfirmed"):
        runs[-1]["wrap_asked"] = True
    queue_store.update(conn, job.seq, expect=("running",), runs=runs,
                       events=[queue_store.NewEvent(EVENT, {
                           **record, "request_id": request_id})])


# -- the waiter's watch --------------------------------------------------------------------


def _settings() -> Mapping[str, Any]:
    from . import tick

    return tick._settings()


def _switch_on(found: Mapping[str, Any]) -> bool:
    from . import tick

    return tick._get(found, "queue.enabled", default=False) is True


def _on_switch_off(found: Mapping[str, Any]) -> str:
    from . import tick

    value = tick._get(found, "queue.on_switch_off", default="wrap")
    return value if value in ("wrap", "finish") else "wrap"


class Watch:
    """The watch a queued run's waiter calls at each of its polls with the run's row."""

    def __init__(self, conn: sqlite3.Connection, request_id: str, *, lock: Path,
                 keep_open: bool, slot: bool, turns: Any | None = None,
                 settings: Callable[[], Mapping[str, Any]] | None = None,
                 exit_session: Callable[[str], Any] | None = None,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.conn, self.request_id, self.lock = conn, request_id, lock
        self.turns, self.clock = turns, clock
        self.settings = settings or _settings
        self.exit_session = exit_session or _exit_session
        self.switch_due = clock()
        self.exit_due = clock() if slot and not keep_open else None
        self.lines: list[str] = []

    def __call__(self, row: store.LaunchRow | None) -> None:
        try:
            self._switch()
            if row is not None:
                self._first_turn_exit(row)
        except Exception as exc:  # noqa: BLE001 -- a watch never ends its waiter
            self.lines.append(f"watch: {_why(exc)}")

    def _switch(self) -> None:
        if self.switch_due is None or self.clock() < self.switch_due:
            return
        self.switch_due = self.clock() + SWITCH_POLL_S
        found = self.settings()
        if _switch_on(found):
            return
        self.switch_due = None
        if _on_switch_off(found) == "wrap":
            said = ask(self.conn, self.request_id, SWITCH_OFF, lock=self.lock,
                       turns=self.turns)
            self.lines.append(f"switch off: wrap-up {said}")
        else:
            self.lines.append("switch off: the run finishes")

    def _first_turn_exit(self, row: store.LaunchRow) -> None:
        if self.exit_due is None or self.clock() < self.exit_due:
            return
        self.exit_due = self.clock() + EXIT_POLL_S
        if row.state != "first-sent" or not first_turn_ended(row, turns=self.turns):
            return
        try:
            result = self.exit_session(self.request_id)
        except catalog.Refused as exc:
            # Nothing to try again: the run goes on until someone ends it or its bound.
            self.exit_due = None
            self.lines.append(f"first-turn exit refused: {exc}")
            return
        if getattr(result, "exit_code", None) == 0:
            self.exit_due = None
        self.lines.append(f"first-turn exit: {getattr(result, 'data', {}).get('outcome')}")


def first_turn_ended(row: store.LaunchRow, *, turns: Any | None = None) -> bool:
    """Whether launch `row`'s session has had a turn and has none open now, read through
    turns; False when turns can't read it."""
    turns = _turns() if turns is None else turns
    if turns is None or catalog.plain(row.harness):
        return False
    session = session_of(row, turns)
    if session is None:
        return False
    try:
        facts = session.facts()
    finally:
        _close(session)
    return (getattr(facts, "turn_number", 0) or 0) >= 1 and not getattr(
        facts, "turn_open", True)


def _close(session: Any) -> None:
    close = getattr(session, "close", None)
    if callable(close):
        close()


def _why(exc: BaseException) -> str:
    words = str(exc).strip()
    return f"{type(exc).__name__}: {words}" if words else type(exc).__name__


def _exit_session(request_id: str) -> Any:
    from . import exits

    return exits.exit_session(request_id)


def watch(conn: sqlite3.Connection, request_id: str, *, lock: Path,
          slot: bool = False) -> Watch | None:
    """The watch for launch `request_id`'s waiter, or None when no queued job made it."""
    job = queue_store.of_request(conn, request_id)
    if job is None or job.request_id != request_id or job.is_command:
        return None
    return Watch(conn, request_id, lock=lock, slot=slot,
                 keep_open=bool(job.settings.get("keep_open")))


__all__ = ["EVENT", "EXIT_POLL_S", "LOCK_WAIT_S", "STEER", "STEER_WAIT_S", "SWITCH_OFF",
           "SWITCH_POLL_S", "Watch", "ask", "first_turn_ended", "session_of", "watch"]
