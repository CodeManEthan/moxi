"""Asking a queued run to wrap up, and what a queued run's waiter watches while it runs.

    ask(conn, request_id, why, lock=...)   # one wrap-up steer per run, through turns
    watch(conn, request_id, lock=..., slot=False)   # the waiter's watch, or None

**The wrap-up steer.** A queued run other than a fork-base build is asked to wrap up at
most once: when its rotation entry's rule answers `wrap` (the tick's step 8), or when the
queue's switch is turned off and `queue.on_switch_off` is `wrap`. A base build finishes
its short run without a steer, so a `state: left` response cannot fail the build and join
the failure streak. The steer goes into the turn now running through turns
(`Session.steer`): stop at a consistent point, commit what is done, write the hand-off to
the run's own file, and end the turn. It lands at the next tool boundary; nothing is
interrupted or ended. A run turns can't reach (a harness whose traits say turns reaches
none of its sessions, a headless Codex run where turns' Codex host can't start, a session
turns doesn't find) gets no steer and runs until it ends or reaches its wall-clock bound.
Each ask writes a `wrap` event on the job, with why it was asked and what came of it, and
the run records it (`wrap`). An ask that reads `unconfirmed` or `unreachable` also tells
the job's notify name once that the run may go on to its wall clock and how to end it
now, and `queue list` and the waiter's line say the same (`warning`). A run whose steer
went in (`wrap_asked`) and that then writes `state: left` continues with its hand-off and
is not counted as a hand-off nobody asked for. The ask is claimed on the run before the
steer, under the queue's lock, so a run is never steered twice: an ask that can't take
the lock steers nothing and can be made again, and a claim whose outcome can't be
written stands as asked.

**The waiter's watch** (`watch`), for a launch a queued job made:

- the switch: every `SWITCH_POLL_S` it reads `queue.enabled`; at the first read of false
  it asks the run to wrap up once when `queue.on_switch_off` is `wrap` (the default), and
  asks nothing for a fork-base build or when it is `finish`, so the run goes on to its
  end. It then watches the switch no more, unless the queue's lock kept the ask from
  being made: then it asks again at the next read. Only a read that comes back clean
  with `queue.enabled` not true counts as off: a read that fails (a config holding a key
  the waiter's code doesn't know, as after an update the waiter began before, or a file
  that doesn't parse) leaves the switch as it was and asks nothing. It writes one line
  naming the error, once for each distinct error, and reads again at the next poll.
- an unconfirmed wrap-up, whether the switch or the tick asked it: every `SWITCH_POLL_S`
  it finds a new one and holds one turns wait on its delivery until turns says it
  started, was refused or was lost, or the run ends. A late start is kept until the
  waiter's thread writes a second `wrap` event, outcome `started`, detail `late`, which
  clears the warning `queue list` shows. At the run's end it spends at most
  `FOLLOW_END_WAIT_S` collecting and recording the answer before the `ended` event.
- a slot run's first turn: unless the job set `--keep-open`, once the first turn was sent
  and has ended (turns reads a turn started and none open), it exits the session with the
  launcher's `exit-session`, which reads the session quiet first; a held exit is tried
  again every `EXIT_POLL_S`. A slot run turns can't reach runs until someone ends it or
  its wall-clock bound does. For a plain harness, the first turn went on its argv, so
  the watch reads the harness's own record through sessions instead, and exits only
  when two reads `EXIT_POLL_S` apart both say its last turn ended with the same last
  record and tracking links; a plain run whose record can't be read that way runs to
  its wall clock.
- a slot run's held screens: every `SWITCH_POLL_S` on its own due time, it reads the
  pane for its harness's held screens and, on a full match, writes a `held-screen`
  event and tells the job's notify name and those behind it once per showing; the next
  read with no match writes `held-screen-cleared`. It presses nothing. While a showing
  stays unanswered past `queue.held_screen_end_s` (0: no bound) and before its wall
  clock, it ends the run and the job fails `held-screen`, naming the screen.
- a slot run's quota card, Antigravity's, found by the same read: it asks usage once for
  the harness's limits, outside the queue's lock and only after a `quota-usage-asked`
  event for the run is written under it, so no later read and no restarted waiter asks
  again. It holds the lane to the reset usage gives (`quota.usage_reset`), else to the
  card's own, else for 24 hours, then writes a `quota-card` event, tells it once and ends
  the run.
- a build job's run past its stop (`StopClock`): a build job's (`round_step.is_build_job`,
  judged once when the watch is made) run, headless or slot unless its job set
  `--keep-open`, every `CONTEXT_POLL_S`: until the run is latched, only whether it is (a
  marked run's queue stop as `tick.marks_fired` reads it; a run that records
  `tick.OUTSIDE_MARKS`, its record read from outside through usage's `stop_state`); then
  usage's `hand_in`. Once it has made no hand-in progress for `queue.stop_grace_minutes`
  (an open step within its limit holds the clock; one past it counts as ended at its
  start plus its limit), the waiter ends the run (`waiter.STOP_IDLE`). A run whose
  hand-in usage can't see is never ended so; its wall clock is its bound. At the wall
  clock it reads the hand-in once more for the `ended` event's `in_hand_in`. The switch
  and a wrap-up change nothing about this clock.

A watch never raises into its waiter: whatever fails is left, and the waiter goes on
following its run. Each thing it does or fails to do is a line in the waiter's output, the
run log.
"""

from __future__ import annotations

import os
import re
import sqlite3
import sys
import threading
import time
from collections.abc import Callable, Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, TextIO

from moxi import files, modules, times

from . import catalog, first, presets, queue_store, quota, round_step, startup, store, \
    usage_client

#: How often the waiter reads the queue's switch, in seconds.
SWITCH_POLL_S = 30.0
#: How often a build job's waiter reads whether its run is past its stop, and once it is,
#: its hand-in, in seconds.
CONTEXT_POLL_S = 60.0
#: How often a slot run's waiter tries its first-turn exit again, in seconds.
EXIT_POLL_S = 30.0
#: How long the steer waits for turns to say it went in, in seconds.
STEER_WAIT_S = 30.0
#: How long a held wrap wait pauses before retrying turns, in seconds.
FOLLOW_RETRY_S = 5.0
#: The run-end budget for collecting and recording a held wrap answer, in seconds.
FOLLOW_END_WAIT_S = 2.0
#: How long a running waiter gives the queue lock when recording a held answer.
FOLLOW_LOCK_WAIT_S = 0.5
#: How long a waiter waits for the queue's lock to record its ask.
LOCK_WAIT_S = 60.0
#: How much of a plain launch's first-turn word its record is matched by.
OPENING_CHARS = 1000
#: The steer's text: why it is asked, then the run's hand-off destination.
STEER = ("The run queue asks you to wrap up now ({why}). Stop at a consistent point, "
         "commit what is done, write your hand-off, and end your turn. ")
#: The queue event an ask writes.
EVENT = "wrap"
#: The queue events a held screen writes.
HELD_EVENT = "held-screen"
HELD_CLEARED_EVENT = "held-screen-cleared"
HELD_ENDED_EVENT = "held-screen-ended"
#: Why each ask is made, for the steer and the event.
SWITCH_OFF = "the queue was switched off"
#: The outcome a run's ask holds from its claim until the steer's outcome is written.
ASKING = "asking"
#: What `ask` says when it could not claim the ask, so nothing was steered.
LOCK_BUSY = "not-asked: the queue's lock stayed busy"
#: The command a person runs to end a run its wrap-up didn't reach.
END_COMMAND = "moxi launcher queue remove --end {job}"

_CARD_OPTION = re.compile(r"1\.\s+")


def _turns() -> Any | None:
    return first.turns_api(quiet=True)


def session_of(row: store.LaunchRow, turns: Any) -> Any | None:
    """turns' live session for launch `row`, or None: by session id, or for a launch turns
    reaches through its host (`catalog.turns_by`: a harness whose `turns` trait is `host`,
    and any launch on the `acp` target) by the row's pid, as the first turn's sender
    finds it (`first.host_where`)."""
    if catalog.turns_by(row.harness, row.target) == "host":
        return turns.find(**first.host_where(int(row.pid))) if row.pid else None
    name = row.newest_session_id or row.session_id
    return turns.find(session_id=name) if name else None


def _card_question(seen: Any) -> str | None:
    """The agy card question anchored immediately before its first option row."""
    rows = tuple(getattr(seen, "rows", ()))
    screen = getattr(seen, "screen", None)
    phrases = tuple(getattr(screen, "phrases", ()))
    marker = str(getattr(screen, "marker", ">"))
    if not rows or not phrases:
        return None
    navigation = next((i for i, row in enumerate(rows) if phrases[0] in row), None)
    if navigation is None:
        return None
    option = None
    for i in range(navigation - 1, -1, -1):
        text = rows[i].strip()
        if text.startswith(marker):
            text = text[len(marker):].strip()
        if _CARD_OPTION.match(text):
            option = i
            break
    if option is None:
        return None
    question = option - 1
    while question >= 0 and not rows[question].strip():
        question -= 1
    text = rows[question].strip() if question >= 0 else ""
    return text if text.endswith("?") else None


def ask(conn: sqlite3.Connection, request_id: str, why: str, *, lock: Path | None,
        turns: Any | None = None, wait_s: float = LOCK_WAIT_S) -> str:
    """Ask launch `request_id`'s run to wrap up, once: the ask claimed on its job's run
    (`wrap`, outcome `asking`), then the steer through turns, then what came of it
    recorded over the claim with a `wrap` event. `lock` is the queue's lock to take for
    each record (None: the caller holds it). A claim that can't take the lock within
    `wait_s` steers nothing (`LOCK_BUSY`), so the ask can be made again; a claim whose
    outcome can't be recorded stands, so the run is neither steered again nor counted
    toward the hand-off loop. Returns a few words on what came of it; `asked-before` when
    the run was asked already, and `no-job` when no running queued job has that run."""
    job = _running_job(conn, request_id)
    if job is None:
        return "no-job"
    if (job.runs[-1] if job.runs else {}).get(EVENT):
        return "asked-before"
    at = store.now()
    try:
        claimed = _locked(lock, wait_s, lambda: _record(
            conn, request_id, {"why": why, "outcome": ASKING, "at": at}))
    except files.LockTimeout:
        return LOCK_BUSY
    if not claimed:
        return "asked-before"
    row = store.get(conn, request_id)
    outcome, detail, follow = _steer(row, why, turns=turns)
    record = {"why": why, "outcome": outcome, **({"detail": detail} if detail else {}),
              **follow, "at": at}
    try:
        _locked(lock, wait_s, lambda: _record(conn, request_id, record))
    except files.LockTimeout:
        pass
    return outcome + (f": {detail}" if detail else "")


def _locked(lock: Path | None, wait_s: float, call: Callable[[], bool]) -> bool:
    if lock is None:
        return call()
    with files.lock(lock, timeout_s=wait_s):
        return call()


def _running_job(conn: sqlite3.Connection, request_id: str) -> queue_store.Job | None:
    job = queue_store.of_request(conn, request_id)
    if job is None or job.request_id != request_id or job.state != "running" \
            or job.is_command:
        return None
    return job


def _steer(row: store.LaunchRow | None, why: str, *, turns: Any | None
           ) -> tuple[str, str | None, dict[str, str]]:
    """Hand the steer to `row`'s session: (`started`, None), (`refused`, reason),
    (`unconfirmed`, why) when turns can't say whether it went in, or (`unreachable`, why)
    when turns can't reach the session."""
    if row is None:
        return "unreachable", "the launch is gone", {}
    if catalog.turns_by(row.harness, row.target) == "none":
        return "unreachable", f"turns reaches no {row.harness} session", {}
    turns = _turns() if turns is None else turns
    if turns is None:
        return "unreachable", "turns can't be loaded", {}
    path = row.values.get("handoff_to")
    text = STEER.format(why=why) + (first.HANDOFF_TO.format(path=os.fspath(path))
                                    if path else "")
    session = None
    ref = f"queue-wrap:{row.request_id}"
    try:
        session = session_of(row, turns)
        if session is None:
            return "unreachable", "turns finds no live session for the run", {}
        delivery = session.steer(text, by="launcher", ref=ref)
        value = delivery.wait_started(STEER_WAIT_S)
    except TimeoutError:
        session_id = getattr(session, "session_id", None)
        follow = ({"ref": ref, "session_id": session_id}
                  if isinstance(session_id, str) and session_id else {})
        return "unconfirmed", f"not started within {STEER_WAIT_S:g} s", follow
    except Exception as exc:  # noqa: BLE001 -- turns' failure is said, never raised
        return "unreachable", _why(exc), {}
    finally:
        _close(session)
    kind = getattr(value, "KIND", None)
    if kind == "started":
        return "started", None, {}
    if kind == "refused":
        return "refused", str(getattr(value, "reason", "") or "refused"), {}
    return ("unconfirmed", str(getattr(value, "reason", "") or kind or "no answer"),
            {})


def warning(job: queue_store.Job) -> str | None:
    """What `queue list`'s running row and the waiter's line add for `job`'s run when
    its wrap-up is `unconfirmed` or `unreachable`: that the run may go on to its wall
    clock, and the command that ends it now. None for any other wrap-up, or none."""
    run = job.last_run or {}
    record = run.get(EVENT)
    if not isinstance(record, Mapping):
        return None
    outcome = record.get("outcome")
    clock = (f" (wall clock {times.moment(run['ends_by'], show_seconds=True)})"
             if run.get("ends_by") else "")
    end = f"; end it now with {END_COMMAND.format(job=job.job_id)}"
    if outcome == "unconfirmed":
        asked = times.moment(record.get("at"), show_seconds=True)
        return f"wrap-up asked {asked}, not confirmed: it may run to its end{clock}{end}"
    if outcome == "unreachable":
        return f"wrap-up can't reach it: it runs to its end{clock}{end}"
    return None


def _notice(job: queue_store.Job, record: Mapping[str, Any]) -> queue_store.NewEvent:
    """The notice to `job`'s notify name for an `unconfirmed` or `unreachable` outcome,
    kept once for the run and outcome."""
    from . import tick

    ends_by = (job.last_run or {}).get("ends_by")
    clock = (f", wall clock {times.moment(ends_by, show_seconds=True)}"
             if ends_by else "")
    asked = f"{job.job_id} was asked to wrap up ({record['why']})"
    if record["outcome"] == "unconfirmed":
        text = (f"{asked} and turns could not confirm the ask went in; it may run to its "
                f"end{clock}. ")
    else:
        text = f"{asked}, but the ask could not reach the run; it runs to its end{clock}. "
    text += f"End it now with {END_COMMAND.format(job=job.job_id)}."
    [event] = tick.notices(None, job, text,
                           f"{EVENT}:{job.request_id}:{record['outcome']}",
                           needs=queue_store.NEEDS_TENDER)
    return event


def _record(conn: sqlite3.Connection, request_id: str, record: Mapping[str, Any]) -> bool:
    """Write `record` as the run's `wrap`: a claim (`ASKING`) only on a run not asked yet,
    and held as asked until its outcome is written; an outcome only over its own claim,
    with the `wrap` event. False when there was nothing to write it on."""
    job = _running_job(conn, request_id)
    if job is None:
        return False
    runs = [dict(r) for r in job.runs]
    if not runs:
        return False
    had = runs[-1].get(EVENT)
    claim = record["outcome"] == ASKING
    if claim:
        if had:
            return False
    else:
        late = (record["outcome"] == "started" and record.get("detail") == "late"
                and had and had.get("outcome") == "unconfirmed"
                and had.get("ref") == record.get("ref"))
        initial = (had and had.get("outcome") == ASKING
                   and had.get("at") == record["at"])
        if not initial and not late:
            return False
    runs[-1][EVENT] = dict(record)
    if claim or record["outcome"] in ("started", "unconfirmed"):
        runs[-1]["wrap_asked"] = True
    else:
        runs[-1].pop("wrap_asked", None)
    events = [] if claim else [queue_store.NewEvent(EVENT, {**record,
                                                             "request_id": request_id})]
    if not claim and record["outcome"] in ("unconfirmed", "unreachable"):
        events.append(_notice(job, record))
    queue_store.update(conn, job.seq, expect=("running",), runs=runs, events=events)
    return True


# -- the waiter's watch --------------------------------------------------------------------


def _settings() -> Mapping[str, Any]:
    """The launcher's settings, read clean; raises when they can't be read, never the
    shipped defaults in their place."""
    from . import settings

    return settings.current()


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
                 sessions: Any | None = None,
                 settings: Callable[[], Mapping[str, Any]] | None = None,
                 exit_session: Callable[[str], Any] | None = None,
                 slots_api: Any = None,
                 clock: Callable[[], float] = time.monotonic,
                 wall_clock: Callable[[], float] = time.time,
                 out: TextIO | None = None, usage: Any = None,
                 records: Any = None) -> None:
        self.conn, self.request_id, self.lock = conn, request_id, lock
        self.turns, self.clock = turns, clock
        self.wall_clock = wall_clock
        self.sessions = sessions
        self.settings = settings or _settings
        self.exit_session = exit_session or _exit_session
        self.slots_api = slots_api
        self.slot_run = slot
        self.switch_due = clock()
        self.wrap_due = clock() + SWITCH_POLL_S
        self.exit_due = clock() if slot and not keep_open else None
        self.held_due = clock() if slot else None
        self.out = out
        self.lines: list[str] = []
        #: The settings read errors already said, each said once.
        self.read_errors: set[str] = set()
        #: The held-screen bound read errors already said, each said once.
        self.held_read_errors: set[str] = set()
        #: Whether this watch already ended its held run.
        self.held_exit_done = False
        #: The reset usage gave for this run's quota card, kept for later reads of it.
        self.quota_reset: quota.UsageReset | None = None
        #: A plain run's record session, once one is found, and the last record and
        #: tracking links of its previous ended read.
        self.plain_session: str | None = None
        self.plain_last: Any = None
        self.plain_links: frozenset[tuple[str, str]] | None = None
        #: The plain turn-end whys already said, each said once.
        self.plain_whys: set[str] = set()
        #: The held wrap-wait errors already said, each said once.
        self.follow_errors: set[str] = set()
        #: The last held record error that was not the queue lock staying busy.
        self.follow_record_error: str | None = None
        self.follow_pending_errors: list[str] = []
        self.follow_answer: Any | None = None
        self.follow_record: dict[str, Any] | None = None
        self.follow_late: dict[str, Any] | None = None
        self.follow_thread: threading.Thread | None = None
        self.follow_stop = threading.Event()
        self.follow_ready = threading.Event()
        self.follow_guard = threading.Lock()
        self.follow_done = False
        #: The stop clock of a build job's run (`StopClock`), judged once here; None for
        #: any other run and for a slot run its job keeps open.
        job = queue_store.of_request(conn, request_id)
        self.stop_clock = (StopClock(self, usage=usage, records=records)
                           if job is not None and job.request_id == request_id
                           and round_step.is_build_job(job)
                           and not (slot and keep_open) else None)

    def __call__(self, row: store.LaunchRow | None) -> None:
        try:
            self._switch()
        except Exception as exc:  # noqa: BLE001 -- a watch never ends its waiter
            self._say(f"watch: {_why(exc)}")
        try:
            self._follow_wrap()
        except Exception as exc:  # noqa: BLE001 -- a watch never ends its waiter
            self._say(f"watch: {_why(exc)}")
        if row is not None:
            try:
                self._first_turn_exit(row)
            except Exception as exc:  # noqa: BLE001 -- a watch never ends its waiter
                self._say(f"watch: {_why(exc)}")
        try:
            self._held_screen(row)
        except Exception as exc:  # noqa: BLE001 -- a watch never ends its waiter
            self._say(f"held screen unread: {_why(exc)}")
        if self.stop_clock is not None and row is not None:
            try:
                self.stop_clock.poll(row)
            except Exception as exc:  # noqa: BLE001 -- a watch never ends its waiter
                self.stop_clock.say_once(f"stop clock unread: {_why(exc)}")

    def stop_due(self) -> dict[str, Any] | None:
        """The `ended` event's part for this run's stop-idle end (`waiter.STOP_IDLE` and
        `stop_end`) once its stop clock has run out; else None."""
        return None if self.stop_clock is None else self.stop_clock.due

    def in_hand_in(self) -> bool | None:
        """For a wall-clock end of a latched build job's run, read just before it: True
        while a hand-in step is open or its idle time is under the grace, else False;
        None for any other run, or when its hand-in can't be read."""
        if self.stop_clock is None:
            return None
        try:
            return self.stop_clock.in_hand_in()
        except Exception as exc:  # noqa: BLE001 -- a watch never ends its waiter
            self.stop_clock.say_once(f"stop clock unread: {_why(exc)}")
            return None

    def _say(self, line: str) -> None:
        """Keep `line` and print it to the waiter's output, its run log."""
        self.lines.append(line)
        try:
            print(f"launch {self.request_id}: {line}",
                  file=sys.stdout if self.out is None else self.out, flush=True)
        except (OSError, ValueError):
            pass

    def _switch(self) -> None:
        if self.switch_due is None or self.clock() < self.switch_due:
            return
        self.switch_due = self.clock() + SWITCH_POLL_S
        try:
            found = self.settings()
        except Exception as exc:  # noqa: BLE001 -- a failed read leaves the switch be
            words = _why(exc)
            if words not in self.read_errors:
                self.read_errors.add(words)
                self._say(f"switch unread, left as it was: {words}")
            return
        if _switch_on(found):
            return
        if _on_switch_off(found) == "wrap":
            job = _running_job(self.conn, self.request_id)
            if job is not None and job.settings.get("base"):
                self.switch_due = None
                self._say("switch off: the base run finishes")
                return
            said = ask(self.conn, self.request_id, SWITCH_OFF, lock=self.lock,
                       turns=self.turns)
            if said != LOCK_BUSY:
                self.switch_due = None
            job = _running_job(self.conn, self.request_id)
            words = warning(job) if job is not None else None
            self._say(f"switch off: {words}" if words else f"switch off: wrap-up {said}")
        else:
            self.switch_due = None
            self._say("switch off: the run finishes")

    def _follow_wrap(self) -> None:
        """Hold one wait on an `unconfirmed` wrap and record its answer here."""
        self._say_follow_errors()
        if self._record_follow(FOLLOW_LOCK_WAIT_S) or self.follow_done:
            return
        if self.follow_thread is not None:
            return
        if self.wrap_due is None or self.clock() < self.wrap_due:
            return
        self.wrap_due = self.clock() + SWITCH_POLL_S
        job = _running_job(self.conn, self.request_id)
        if job is None:
            self.wrap_due = None
            return
        record = (job.last_run or {}).get(EVENT)
        if not isinstance(record, Mapping) or record.get("outcome") != "unconfirmed":
            return
        ref, session_id = record.get("ref"), record.get("session_id")
        if not isinstance(ref, str) or not isinstance(session_id, str):
            return
        turns = self.turns if self.turns is not None else _turns()
        if turns is None:
            return
        self.follow_record = dict(record)
        self.wrap_due = None
        self.follow_thread = threading.Thread(
            target=self._hold_wrap,
            args=(turns, ref, session_id),
            name=f"moxi-wrap-{self.request_id}",
            daemon=True,
        )
        self.follow_thread.start()

    def _hold_wrap(self, turns: Any, ref: str, session_id: str) -> None:
        """Wait for turns on a daemon thread, keeping answers for the waiter thread."""
        while not self.follow_stop.is_set():
            try:
                value = turns.wait_ref(ref, session_id=session_id, until="started")
            except TimeoutError:
                if self.follow_stop.wait(FOLLOW_RETRY_S):
                    return
                continue
            except Exception as exc:  # noqa: BLE001 -- the waiter says turns' failure
                with self.follow_guard:
                    self.follow_pending_errors.append(_why(exc))
                self.follow_ready.set()
                if self.follow_stop.wait(FOLLOW_RETRY_S):
                    return
                continue
            with self.follow_guard:
                self.follow_answer = value
            self.follow_ready.set()
            return

    def _say_follow_errors(self) -> None:
        with self.follow_guard:
            errors, self.follow_pending_errors = self.follow_pending_errors, []
        for words in errors:
            if words not in self.follow_errors:
                self.follow_errors.add(words)
                self._say(f"wrap-up unread: {words}")

    def _record_follow(self, lock_wait_s: float) -> bool:
        """Record a held terminal answer; keep a late start while its lock stays busy."""
        with self.follow_guard:
            value = self.follow_answer
        if value is None or self.follow_record is None:
            return False
        kind = getattr(value, "KIND", None)
        if kind in ("refused", "lost"):
            reason = getattr(value, "reason", "") or kind
            self._say(f"wrap-up not started: {kind}: {reason}")
            self._finish_follow()
            return True
        if kind != "started":
            return False
        if self.follow_late is None:
            self.follow_late = {
                "why": self.follow_record["why"],
                "outcome": "started",
                "detail": "late",
                "ref": self.follow_record["ref"],
                "at": store.now(),
            }
        self.follow_record_error = None
        try:
            wrote = _locked(self.lock, lock_wait_s,
                            lambda: _record(self.conn, self.request_id, self.follow_late))
        except files.LockTimeout:
            return False
        except Exception as exc:  # noqa: BLE001 -- said once, and the record is retried
            words = _why(exc)
            self.follow_record_error = words
            if words not in self.follow_errors:
                self.follow_errors.add(words)
                self._say(f"wrap-up unread: {words}")
            return False
        if wrote:
            self._say("wrap-up started late")
        self._finish_follow()
        return True

    def _finish_follow(self) -> None:
        self.follow_done = True
        self.wrap_due = None
        self.follow_stop.set()

    def at_end(self) -> None:
        """Spend at most two seconds collecting and recording a held wrap answer."""
        if self.follow_thread is None or self.follow_done:
            return
        deadline = time.monotonic() + FOLLOW_END_WAIT_S
        while True:
            self._say_follow_errors()
            with self.follow_guard:
                answered = self.follow_answer is not None
            if answered:
                break
            left_s = deadline - time.monotonic()
            if left_s <= 0:
                self._finish_follow()
                return
            self.follow_ready.wait(left_s)
            self.follow_ready.clear()
        left_s = max(0.0, deadline - time.monotonic())
        if not self._record_follow(left_s):
            with self.follow_guard:
                kind = getattr(self.follow_answer, "KIND", None)
            if kind == "started" and self.follow_record_error is None:
                self._say("wrap-up started late, unrecorded: the queue's lock was busy")
            self._finish_follow()

    def _first_turn_exit(self, row: store.LaunchRow) -> None:
        if self.exit_due is None or self.clock() < self.exit_due:
            return
        self.exit_due = self.clock() + EXIT_POLL_S
        if catalog.plain(row.harness) and row.state in ("started", "ready") \
                and first.on_argv(row.argv):
            self._plain_first_turn_exit(row)
            return
        if row.state != "first-sent" or not first_turn_ended(row, turns=self.turns):
            return
        self._exit_once()

    def _exit_once(self, *, line: str | None = None) -> bool:
        try:
            result = self.exit_session(self.request_id)
        except catalog.Refused as exc:
            # Nothing to try again: the run goes on until someone ends it or its bound.
            self.exit_due = None
            self._say(f"{line}: refused: {exc}" if line
                      else f"first-turn exit refused: {exc}")
            return False
        if getattr(result, "exit_code", None) == 0:
            self.exit_due = None
            self._say(line or
                      f"first-turn exit: {getattr(result, 'data', {}).get('outcome')}")
            return True
        self._say(f"{line}: exit-session answered "
                  f"{getattr(result, 'exit_code', None)}" if line else
                  f"first-turn exit: {getattr(result, 'data', {}).get('outcome')}")
        return False

    def _plain_say(self, why: str) -> None:
        if why not in self.plain_whys:
            self.plain_whys.add(why)
            self._say(f"first-turn exit: {why}")

    def _plain_first_turn_exit(self, row: store.LaunchRow) -> None:
        found = plain_turn_ended(row, sessions=self.sessions)
        if found is None:
            self._plain_say(f"{row.harness}'s turn end is not read from its record")
            return
        if getattr(found, "session", None):
            self.plain_session = str(found.session)
        if not found.ended:
            self.plain_last = None
            self.plain_links = None
            self._plain_say(str(found.why))
            return
        links = frozenset(getattr(found, "links", ()))
        if (self.plain_last is None or found.last != self.plain_last
                or links != self.plain_links):
            self.plain_last = found.last
            self.plain_links = links
            return
        at = found.last[1] if found.last else None
        when = times.moment(at, show_seconds=True) if at is not None else "an unknown time"
        line = (f"first-turn exit: {row.harness}'s record {self.plain_session} shows "
                f"its turn ended at {when}")
        self._exit_once(line=line)

    def _held_bound_s(self) -> int | None:
        """The held-screen bound in seconds, or None when its read failed (said once
        per distinct error): an unread bound ends nothing."""
        from . import tick

        try:
            found = self.settings()
        except Exception as exc:  # noqa: BLE001 -- a failed read ends nothing
            words = _why(exc)
            if words not in self.held_read_errors:
                self.held_read_errors.add(words)
                self._say(f"held screen bound unread: {words}")
            return None
        return tick.held_screen_end_s(found)

    def _wall_clock_end(self, row: store.LaunchRow) -> float | None:
        from . import waiter

        bound = waiter.bound_of(row)
        if bound is None or row.pid_started is None:
            return None
        return float(row.pid_started) + bound

    def _retry_held_exit(self, job: queue_store.Job, name: str) -> bool:
        """Retry the session exit after this run's held-screen end event.

        True means the event exists, including while the exit is still refused.
        """
        ended = [e for e in queue_store.events(self.conn, job.seq)
                 if e.kind == HELD_ENDED_EVENT
                 and e.detail.get("request_id") == self.request_id]
        if not ended:
            return False
        if self.held_exit_done:
            return True
        bound_s = int(ended[-1].detail.get("bound_s") or 0)
        screen = str(ended[-1].detail.get("screen") or name)
        if self._exit_once(
                line=f"held screen: ended after {bound_s / 60:g} min at {screen}"):
            self.held_exit_done = True
        return True

    def _held_end(self, row: store.LaunchRow, opening: Any, seen: Any,
                  name: str) -> None:
        """End a showing past its bound: write its event and notice under the lock,
        then exit its session, trying again at each later held read."""
        from . import tick, waiter

        job = _running_job(self.conn, self.request_id)
        if job is None:
            return
        held_since = str(opening.detail.get("at", ""))
        if self._retry_held_exit(job, name):
            return
        bound_s = self._held_bound_s()
        if not bound_s:
            return
        try:
            since = store.parse_time(held_since)
        except (TypeError, ValueError):
            return
        due_s = since.timestamp() + bound_s
        if self.wall_clock() < due_s:
            return
        if waiter.past_bound(row, now=self.wall_clock()):
            return
        question = _card_question(seen) if name == "AGY_CARD" else None
        if question is None and name == "AGY_CARD":
            question = opening.detail.get("question")
            question = str(question) if question is not None else None
        at = store.stamp(datetime.fromtimestamp(self.wall_clock(), timezone.utc))
        minutes = bound_s / 60
        text = (f"{job.job_id} sat at {name} in slot {row.slot} since "
                f"{times.moment(held_since, show_seconds=True)}, unanswered for "
                f"{minutes:g} minutes, so the queue ended it: failed, held-screen "
                f"(queue.held_screen_end_s = {bound_s}). Its worktree is left as "
                f"it is. {tick._held_behind_words(self.conn, job)}")
        detail: dict[str, Any] = {"screen": name, "slot": row.slot,
                                  "request_id": self.request_id,
                                  "held_since": held_since, "bound_s": bound_s,
                                  "at": at}
        if question is not None:
            detail["question"] = question

        def write() -> bool:
            fresh = _running_job(self.conn, self.request_id)
            if fresh is None:
                return False
            if any(e.kind == HELD_ENDED_EVENT
                   and e.detail.get("request_id") == self.request_id
                   for e in queue_store.events(self.conn, fresh.seq)):
                return False
            if not queue_store.add_event(self.conn, fresh, HELD_ENDED_EVENT, detail,
                                         once_key=f"{HELD_ENDED_EVENT}:"
                                                  f"{self.request_id}"):
                return False
            for event in tick.notices(self.conn, fresh, text,
                                      f"{HELD_ENDED_EVENT}:notice:{self.request_id}",
                                      needs=queue_store.NEEDS_TENDER, behind=True):
                queue_store.add_event(self.conn, fresh, event.kind, event.detail,
                                      once_key=event.once_key)
            return True

        try:
            wrote = _locked(self.lock, LOCK_WAIT_S, write)
        except files.LockTimeout:
            return
        if wrote and self._exit_once(
                line=f"held screen: ended after {minutes:g} min at {name}"):
            self.held_exit_done = True

    def _held_screen(self, row: store.LaunchRow | None) -> None:
        if row is None or self.held_due is None or self.clock() < self.held_due:
            return
        self.held_due = self.clock() + SWITCH_POLL_S
        if row.target != "slot" or row.slot is None:
            return
        api = self.slots_api
        if api is None:
            from . import slots as slots_module

            api = slots_module.api()
        if api is None:
            return
        screens = startup.held(row.harness, api)
        if not screens:
            return
        try:
            seen = api.read_screen(row.slot, screens)
        except Exception as exc:  # noqa: BLE001 -- a slots error is a line only
            self._say(f"held screen unread: {_why(exc)}")
            return
        job = _running_job(self.conn, self.request_id)
        if job is None:
            return
        held_events = [e for e in queue_store.events(self.conn, job.seq)
                       if e.kind in (HELD_EVENT, HELD_CLEARED_EVENT)
                       and e.detail.get("request_id") == self.request_id]
        showing = bool(held_events and held_events[-1].kind == HELD_EVENT)
        if seen is not None and getattr(seen, "screen", None) is not None \
                and getattr(seen, "full", False):
            screen = seen.screen
            name = str(getattr(screen, "name", screen))
            if name == "AGY_QUOTA":
                if showing:
                    opening_name = str(held_events[-1].detail.get("screen", ""))
                    if self._retry_held_exit(job, opening_name):
                        return
                self._quota_card(row, seen, job)
                return
            if showing:
                self._held_end(row, held_events[-1], seen, name)
                return
            question = _card_question(seen) if name == "AGY_CARD" else None
            count = 1 + sum(1 for e in held_events
                            if e.kind == HELD_EVENT and e.detail.get("screen") == name)
            at = store.now()
            from . import tick

            held_screen = (f'agy\'s card "{question}"' if question is not None
                           else f"{row.harness}'s {name}")
            bound_s = self._held_bound_s()
            end_words = ""
            if bound_s:
                due = store.parse_time(at).timestamp() + bound_s
                wall_end = self._wall_clock_end(row)
                if wall_end is None or due < wall_end:
                    end_words = (f" If nobody answers it by "
                                 f"{times.moment(store.stamp(datetime.fromtimestamp(due, timezone.utc)), show_seconds=True)}"
                                 f", the queue ends the job failed (held-screen).")
            text = (f"{job.job_id} is held at {held_screen} in slot "
                    f"{row.slot} since {times.moment(at, show_seconds=True)}, and "
                    "nobody answers it there: attach to the slot and answer it, or "
                    f"end the job with moxi launcher queue remove --end {job.job_id}. "
                    f"{tick._held_behind_words(self.conn, job)}{end_words}")
            key = f"{HELD_EVENT}:{self.request_id}:{name}:{count}"

            def write() -> bool:
                fresh = _running_job(self.conn, self.request_id)
                if fresh is None:
                    return False
                now_events = [e for e in queue_store.events(self.conn, fresh.seq)
                              if e.kind in (HELD_EVENT, HELD_CLEARED_EVENT)
                              and e.detail.get("request_id") == self.request_id]
                if now_events and now_events[-1].kind == HELD_EVENT:
                    return False
                detail = {"screen": name, "slot": row.slot,
                          "request_id": self.request_id, "at": at}
                if question is not None:
                    detail["question"] = question
                if not queue_store.add_event(self.conn, fresh, HELD_EVENT, detail):
                    return False
                for event in tick.notices(self.conn, fresh, text, key,
                                          needs=queue_store.NEEDS_TENDER, behind=True):
                    queue_store.add_event(self.conn, fresh, event.kind,
                                          event.detail, once_key=event.once_key)
                return True

            try:
                _locked(self.lock, LOCK_WAIT_S, write)
            except files.LockTimeout:
                return
            return
        if showing:
            at = store.now()
            name = str(held_events[-1].detail.get("screen", ""))
            if self._retry_held_exit(job, name):
                return

            def clear() -> bool:
                fresh = _running_job(self.conn, self.request_id)
                if fresh is None:
                    return False
                queue_store.add_event(
                    self.conn, fresh, HELD_CLEARED_EVENT,
                    {"screen": name, "slot": row.slot,
                     "request_id": self.request_id, "at": at})
                return True

            try:
                _locked(self.lock, LOCK_WAIT_S, clear)
            except files.LockTimeout:
                return

    def _mark_usage_asked(self, row: store.LaunchRow) -> bool:
        """Write this run's `quota-usage-asked` event; False, writing nothing, when the
        run already has one or its quota card is recorded. Raises LockTimeout while the
        queue's lock is busy."""

        def write() -> bool:
            fresh = _running_job(self.conn, self.request_id)
            if (fresh is None
                    or quota.usage_asked(self.conn, self.request_id) is not None
                    or quota.for_request(self.conn, self.request_id) is not None):
                return False
            return queue_store.add_event(
                self.conn, fresh, quota.USAGE_ASKED_EVENT,
                {"request_id": self.request_id, "slot": row.slot, "at": store.now()},
                once_key=f"{quota.USAGE_ASKED_EVENT}:{self.request_id}")

        return _locked(self.lock, LOCK_WAIT_S, write)

    def _ask_usage(self, row: store.LaunchRow, usage_account: str | None,
                   read: quota.Card, seen_at: datetime) -> None:
        """Ask usage once for this run's quota card, and keep the reset it gives. The
        marker goes to disk first, so no waiter asks again for a run that has one."""
        if quota.usage_asked(self.conn, self.request_id) is not None \
                or not self._mark_usage_asked(row):
            return
        try:
            rows = usage_client.limit_rows(row.harness, usage_account)
            self.quota_reset = quota.usage_reset(rows, read, seen_at=seen_at)
        except Exception as exc:  # noqa: BLE001 -- the card's own reset still holds
            self._say(f"quota card: agy's usage unread: {_why(exc)}")

    def _quota_card(self, row: store.LaunchRow, seen: Any,
                    job: queue_store.Job) -> None:
        """Record an agy quota card once, tell it and end its run."""
        if quota.for_request(self.conn, self.request_id) is not None:
            return
        seen_at = store.now()
        read = quota.card(tuple(getattr(seen, "rows", ()) or ()),
                          seen_at=store.parse_time(seen_at))
        run = job.last_run or {}
        usage_account = run.get("usage_account")
        usage_account = str(usage_account) if usage_account is not None else None
        entry = str(run.get("entry") or job.entry or "")
        try:
            self._ask_usage(row, usage_account, read, store.parse_time(seen_at))
        except files.LockTimeout:
            return                            # the card still shows: the next read asks
        found = self.quota_reset
        room_at = read.room_at if found is None else found.room_at
        detail = quota.detail(
            harness=row.harness, usage_account=usage_account, entry=entry,
            room_at=room_at, seen_at=seen_at, slot=row.slot,
            request_id=self.request_id, card_text=read.text,
            reset_from=(quota.FROM_USAGE if found is not None
                        else quota.FROM_CARD if read.parsed else quota.FROM_FALLBACK),
            window=found)
        from . import room, tick

        expected = room.expected(room_at)
        reset_words = quota.reset_words(read, found)
        parse_words = ("" if read.parsed or found is not None else
                       " Its reset did not parse, so the lane holds 24 h.")
        text = (f'{job.job_id} stopped at agy\'s quota card in slot {row.slot}: '
                f'"{read.text}". {entry} has no room until {expected} '
                f"({reset_words}). Jobs for {row.harness} on this account wait for "
                f"it.{parse_words} {tick._held_behind_words(self.conn, job)}")

        def write() -> bool:
            fresh = _running_job(self.conn, self.request_id)
            if fresh is None or quota.for_request(self.conn, self.request_id) is not None:
                return False
            if not queue_store.add_event(
                    self.conn, fresh, quota.EVENT, detail,
                    once_key=f"{quota.EVENT}:event:{self.request_id}"):
                return False
            for event in tick.notices(
                    self.conn, fresh, text, f"{quota.EVENT}:{self.request_id}",
                    needs=queue_store.NEEDS_TENDER, behind=True):
                queue_store.add_event(self.conn, fresh, event.kind, event.detail,
                                      once_key=event.once_key)
            return True

        try:
            wrote = _locked(self.lock, LOCK_WAIT_S, write)
        except files.LockTimeout:
            return
        if wrote:
            self._exit_once(line=f"quota card: ended for {entry} until {expected}")


class StopClock:
    """A build job's run's clock past its stop, which its waiter's `Watch` polls every
    `CONTEXT_POLL_S`.

    Until the run is latched it reads only whether it is: for a marked run, the queue
    stop's `fired_at` as `tick.marks_fired` reads it (one small file); for a run that
    records `tick.OUTSIDE_MARKS`, usage's `stop_state` with those marks as its stamps,
    from the first poll at which a request is at or past the hard mark, or a main-loop
    compaction's own count before it is at or past the 1x mark's tokens (one with no count
    counts once an earlier poll read the run past 1x). Once latched it asks usage's
    `hand_in` at each poll, under the launch row's own environment and session roots: a
    record usage can't see (`seen` false) starts no clock; an open step within its limit
    (its `limit_s`, else the grace) holds it; one past its limit counts as ended at its
    start plus its limit, one with no start from the first poll that saw it. Once the
    time since the later of the latch and the last step's end reaches
    `queue.stop_grace_minutes`, `due` holds the end's part of the `ended` event."""

    def __init__(self, watch: Watch, *, usage: Any = None, records: Any = None) -> None:
        self.watch = watch
        self.usage_given, self.records_given = usage, records
        self.due_at: float | None = watch.clock()
        #: The latch's time, epoch seconds, once read.
        self.latched_at: float | None = None
        #: The first poll that read the run past its 1x mark (an outside reading): the
        #: session it read and how many compactions with no count its record held then.
        self.past_1x: tuple[str, int] | None = None
        #: When a poll first saw each open step that has no start time.
        self.first_seen: dict[str, float] = {}
        #: The session found for a row that holds no id, and its record.
        self.found: tuple[str, str] | None = None
        #: The lines already said, each said once.
        self.said: set[str] = set()
        #: The `ended` event's part, once the clock has run out.
        self.due: dict[str, Any] | None = None

    def say_once(self, line: str) -> None:
        if line not in self.said:
            self.said.add(line)
            self.watch._say(line)

    # -- what it reads ------------------------------------------------------------------

    def _usage(self) -> Any | None:
        api = self.usage_given
        if api is None:
            found = modules.load("usage", interface=catalog.STOP_ROOT_USAGE_INTERFACE)
            api = found.api if found.ok else None
        if api is None or not callable(getattr(api, "hand_in", None)):
            self.say_once(f"stop clock: usage offers no hand-in reading (interface "
                          f"{catalog.STOP_ROOT_USAGE_INTERFACE}); the run runs to its "
                          "wall clock")
            return None
        return api

    def _records(self) -> Any | None:
        if self.records_given is not None:
            return self.records_given
        from . import joiner

        return joiner.sessions_api()

    def _run(self) -> Mapping[str, Any]:
        job = _running_job(self.watch.conn, self.watch.request_id)
        return (job.last_run or {}) if job is not None else {}

    @staticmethod
    def _roots(row: store.LaunchRow, session: str | None,
               records: Any) -> dict[str, str]:
        """The run's session roots, a mapping of harness to root, as the launcher finds
        them for the row."""
        from . import api, joiner

        if row.harness == "claude":
            return api.session_roots(row)
        root = joiner.transcripts_root(records, row, api.launch_env(row),
                                       session_id=session)
        return {row.harness: str(root)} if root else {}

    def _session(self, row: store.LaunchRow, run: Mapping[str, Any],
                 records: Any) -> tuple[str | None, str | None]:
        """(session id, record path or None): by the ids the row holds, else the one
        main session under the row's own root that started at or after the run's process
        and names the run's folder. (None, None) when none or more than one fits."""
        named = row.newest_session_id or row.session_id or run.get("session_id")
        if isinstance(named, str) and named:
            return named, None
        if self.found is not None:
            return self.found
        if records is None or row.pid_started is None:
            self.say_once("stop clock: the row names no session and none can be looked "
                          "for; the run runs to its wall clock")
            return None, None
        roots = self._roots(row, None, records)
        listing = records.sources(row.harness, root=roots.get(row.harness),
                                  modified_since=float(row.pid_started))
        run_dir = run.get("cwd") if isinstance(run.get("cwd"), str) else row.cwd
        fits = []
        for entry in listing:
            header = getattr(entry, "header", None)
            started = getattr(header, "started", None)
            if (getattr(entry, "kind", None) not in ("main", "rollout", "session")
                    or entry.source.agent_id is not None
                    or getattr(header, "parent", None) is not None
                    or not isinstance(started, (int, float)) or isinstance(started, bool)
                    or started < float(row.pid_started)
                    or not _same_dir(getattr(header, "cwd", None), run_dir)):
                continue
            fits.append(entry.source)
        if len(fits) != 1:
            self.say_once(f"stop clock: {len(fits)} sessions under its root fit the run's "
                          "folder and start, so none is read; the run runs to its wall "
                          "clock")
            return None, None
        self.found = (str(fits[0].session_id), str(fits[0].path))
        return self.found

    def _stamps(self, row: store.LaunchRow, run: Mapping[str, Any],
                usage: Any) -> dict[str, str]:
        """The run's stamps for usage: the launch's own, and for a run read from outside
        the queue stop's way out, hand-off file and hand-in root its stamps don't name."""
        from . import api

        stamps = api.launch_env(row)
        if isinstance(run.get(_outside_key()), Mapping):
            job = _running_job(self.watch.conn, self.watch.request_id)
            root = job.settings.get(catalog.HAND_IN_ROOT) if job is not None else None
            handoff = (row.values or {}).get("handoff_to")
            stamps[str(usage.STOP_WAY_OUT_ENV)] = str(usage.QUEUE_STOP_WAY_OUT)
            if isinstance(handoff, str) and handoff:
                stamps[str(usage.STOP_HANDOFF_ENV)] = handoff
            if isinstance(root, str) and root:
                stamps[str(usage.STOP_ROOT_ENV)] = root
        return stamps

    # -- the latch -----------------------------------------------------------------------

    def _latch(self, row: store.LaunchRow, run: Mapping[str, Any], now: float
               ) -> float | None:
        from . import tick

        if isinstance(run.get("marks"), Mapping):
            fired = tick.marks_fired(row, {"at": _stamp(now)})
            return fired.stop
        outside = run.get(_outside_key())
        if isinstance(outside, Mapping):
            return self._outside_latch(row, run, outside, now)
        return None

    def _outside_latch(self, row: store.LaunchRow, run: Mapping[str, Any],
                       outside: Mapping[str, Any], now: float) -> float | None:
        usage = self._usage()
        if usage is None or not callable(getattr(usage, "stop_state", None)):
            return None
        records = self._records()
        session, path = self._session(row, run, records)
        if session is None:
            return None
        from . import api

        env = api.launch_env(row)
        roots = self._roots(row, session, records)
        hard_mark, one_mark = outside.get(catalog.STOP_AT), outside.get(presets.WARN_AT)
        if isinstance(hard_mark, str) and hard_mark:
            hard = usage.stop_state(session, harness=row.harness,
                                    stamps={str(usage.WARN_AT_ENV): hard_mark},
                                    record_path=path, env=env, session_roots=roots)
            if hard.past_mark:
                return now
        if not isinstance(one_mark, str) or not one_mark:
            return None
        one = usage.stop_state(session, harness=row.harness,
                               stamps={str(usage.WARN_AT_ENV): one_mark},
                               record_path=path, env=env, session_roots=roots)
        found = self._compactions(row, session, path, roots, records)
        if one.threshold is not None and any(
                pre_tokens is not None and pre_tokens >= one.threshold
                for pre_tokens in found):
            return now
        # One that gives no count is past 1x only when it came after a reading past 1x.
        uncounted = found.count(None)
        if self.past_1x is not None:
            read_session, held = self.past_1x
            if uncounted > (held if read_session == session else 0):
                return now
        elif one.past_mark:
            self.past_1x = (session, uncounted)
        return None

    @staticmethod
    def _compactions(row: store.LaunchRow, session: str, path: str | None,
                     roots: Mapping[str, str], records: Any) -> list[int | None]:
        """The main loop's compactions in the run's record, each its own count of tokens
        before it, None where it gives none."""
        if records is None:
            return []
        if path is not None:
            source = records.Source(row.harness, path, session)
        else:
            found = records.find(row.harness, session, root=roots.get(row.harness))
            hits = [hit for hit in found.hits if not hit.compressed]
            if not hits:
                return []
            source = hits[0].source
        out: list[int | None] = []
        for record in records.records(source, kinds=("marker",)):
            if record.agent_id is not None or getattr(record, "sidechain", None) is True \
                    or getattr(record, "marker", None) != "compaction":
                continue
            value = record.fields.get("pre_tokens")
            out.append(value if isinstance(value, int) and not isinstance(value, bool)
                       else None)
        return out

    # -- the poll ------------------------------------------------------------------------

    def _hand_in(self, row: store.LaunchRow, run: Mapping[str, Any]) -> Any | None:
        usage = self._usage()
        if usage is None:
            return None
        records = self._records()
        session, path = self._session(row, run, records)
        if session is None:
            return None
        from . import api

        hand = usage.hand_in(session, harness=row.harness,
                             stamps=self._stamps(row, run, usage), record_path=path,
                             env=api.launch_env(row),
                             session_roots=self._roots(row, session, records))
        if not getattr(hand, "seen", False):
            self.say_once(f"stop clock: its hand-in can't be seen "
                          f"({getattr(hand, 'reason', None) or 'no reason given'}); the run "
                          "runs to its wall clock")
            return None
        return hand

    def _grace_s(self) -> float:
        from . import tick

        try:
            found = self.watch.settings()
        except Exception:  # noqa: BLE001 -- an unread setting reads as its default
            found = {}
        return 60.0 * tick.stop_grace_minutes(found)

    def _idle(self, hand: Any, now: float, grace_s: float) -> float | None:
        """Seconds the run has made no hand-in progress, None while a step runs within
        its limit."""
        ends = []
        for step in hand.steps:
            if step.ended_at is not None:
                ends.append(float(step.ended_at))
                continue
            start = step.started_at
            if start is None:
                start = self.first_seen.setdefault(str(step.call_id), now)
            limit = step.limit_s if step.limit_s is not None else grace_s
            if now < float(start) + float(limit):
                return None
            ends.append(float(start) + float(limit))
        since = max([float(self.latched_at or now), *ends])
        return max(0.0, now - since)

    def poll(self, row: store.LaunchRow) -> None:
        """One poll, when its time has come: the latch until it stands, then the
        hand-in; `due` set once the run is idle for the grace."""
        watch = self.watch
        if self.due is not None or self.due_at is None or watch.clock() < self.due_at:
            return
        self.due_at = watch.clock() + CONTEXT_POLL_S
        now = watch.wall_clock()
        run = self._run()
        if self.latched_at is None:
            self.latched_at = self._latch(row, run, now)
            if self.latched_at is None:
                return
            watch._say(f"stop clock: past its stop since {_stamp(self.latched_at)}")
        hand = self._hand_in(row, run)
        if hand is None:
            return
        grace_s = self._grace_s()
        idle_s = self._idle(hand, now, grace_s)
        if idle_s is None or idle_s < grace_s:
            return
        from . import waiter

        self.due = {"cause": waiter.STOP_IDLE, "stop_end": {
            "at": _stamp(now), "latched_at": _stamp(self.latched_at),
            "idle_s": round(idle_s, 1), "grace_minutes": int(grace_s // 60),
            "stub": False}}
        watch._say(f"stop clock: no hand-in progress for {idle_s / 60:.1f} minutes "
                   "past its stop; the waiter ends the run")

    def in_hand_in(self) -> bool | None:
        """Read the hand-in once more, for a wall-clock end of a latched run."""
        if self.latched_at is None:
            return None
        row = store.get(self.watch.conn, self.watch.request_id)
        if row is None:
            return None
        hand = self._hand_in(row, self._run())
        if hand is None:
            return None
        if hand.open_steps:
            return True
        grace_s = self._grace_s()
        idle_s = self._idle(hand, self.watch.wall_clock(), grace_s)
        return idle_s is None or idle_s < grace_s


def _outside_key() -> str:
    from . import tick

    return tick.OUTSIDE_MARKS


def _stamp(at: float) -> str:
    return store.stamp(datetime.fromtimestamp(at, tz=timezone.utc))


def _same_dir(one: Any, other: Any) -> bool:
    """Whether two folder paths name the same folder, as written."""
    if not isinstance(one, str) or not isinstance(other, str) or not one or not other:
        return False
    return os.path.normcase(os.path.normpath(one)) == os.path.normcase(
        os.path.normpath(other))


def _sessions_api() -> Any | None:
    """sessions' interface 9, or None when sessions is not installed or is too old."""
    if not modules.available("sessions"):
        return None
    found = modules.load("sessions", interface=9)
    return found.api if found.ok else None


def _opening_word(argv: Any) -> str | None:
    for word in argv or ():
        if isinstance(word, str) and word.startswith(first._HEADER_STARTS):
            return word
    return None


class _NotRead:
    """A plain turn-end read that was not made: not ended, with why."""

    def __init__(self, why: str) -> None:
        self.session, self.ended, self.last, self.why = None, False, None, why


def plain_turn_ended(row: store.LaunchRow, *, sessions: Any | None = None) -> Any:
    """One read of a plain launch `row`'s own record through sessions' `turn_end`.

    `sessions` is sessions' interface 9, or a stand-in a test passes; with none it is
    loaded here. The read matches the first `OPENING_CHARS` characters of the argv
    word that carried the first turn, from the row's `pid_started`. A row with no
    `pid_started` is read not at all: its wall clock ends it. Returns sessions'
    `TurnEnd`, a `_NotRead` when the read can't be made, or None when sessions shows
    no turn-end rule for the harness.
    """
    if row.pid_started is None:
        return _NotRead("no start time on its row, so its record is not read")
    word = _opening_word(row.argv)
    if word is None:
        return _NotRead("no first turn on its argv, so its record is not read")
    api = sessions if sessions is not None else _sessions_api()
    if api is None or not hasattr(api, "turn_end"):
        return _NotRead("sessions can't be read for its record, so it runs as today")
    return api.turn_end(row.harness, opening=word[:OPENING_CHARS],
                        since=float(row.pid_started))


def first_turn_ended(row: store.LaunchRow, *, turns: Any | None = None) -> bool:
    """Whether launch `row`'s session has had a turn, has none open now and has no agent
    it started still running (turns' `agents` at 0), read through turns; False when turns
    can't read it, and while the agent count is unread (None) or above 0."""
    turns = _turns() if turns is None else turns
    if turns is None or catalog.turns_by(row.harness, row.target) == "none":
        return False
    session = session_of(row, turns)
    if session is None:
        return False
    try:
        facts = session.facts()
    finally:
        _close(session)
    return ((getattr(facts, "turn_number", 0) or 0) >= 1
            and not getattr(facts, "turn_open", True)
            and getattr(facts, "agents", None) == 0)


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


__all__ = [
    "ASKING",
    "CONTEXT_POLL_S",
    "END_COMMAND",
    "EVENT",
    "EXIT_POLL_S",
    "FOLLOW_END_WAIT_S",
    "FOLLOW_LOCK_WAIT_S",
    "FOLLOW_RETRY_S",
    "HELD_CLEARED_EVENT",
    "HELD_ENDED_EVENT",
    "HELD_EVENT",
    "LOCK_BUSY",
    "LOCK_WAIT_S",
    "OPENING_CHARS",
    "STEER",
    "STEER_WAIT_S",
    "SWITCH_OFF",
    "SWITCH_POLL_S",
    "StopClock",
    "Watch",
    "ask",
    "first_turn_ended",
    "plain_turn_ended",
    "session_of",
    "warning",
    "watch",
]
