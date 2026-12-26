"""The start lines: what a lead's or the queue tender's session reads of its rounds when it
starts, worked out fresh from the records.

turns asks the `start` row (`listener.start`) only while `rounds` is on its
`start.order`, which the shipped list does not hold. It answers at a session's start,
resume and `/clear` (`SOURCES`), not at a compaction; turns asks nothing in a fork, and a
headless launch, a fork and a session started inside a launch get nothing (the launcher's
`start_skipped`, interface 15).

**Whose session.** The key is the comms name in the session's environment
(`COMMS_NAME_ENV`, comms' own variable, read without loading comms), without its
`@scope`. None: no lines. A round is the key's when its lead (`leads.of`: its own, else
its project's) is the key with any `@scope` left off. The tender is comms' queue owner
(`api.queue_owner()`, interface 5), compared the same way.

**Since.** The time of the seat's newest handoff file (the launcher's `seat_handoff`,
interface 15); with none, no launcher, or a launcher without it, the last day.

**The lines**, at most `start_lines.max`:

- `rounds: you lead N open rounds.`, then one line of `next_line` per round: the rounds
  whose step reads ready or that have a failed job first, then by the newest write to
  their log, at most `start_lines.rounds`; the rest as `and K more: moxi rounds list
  --lead NAME`. A round whose log can't be read, in a project the key leads, reads
  `rounds: <round> unreadable`, among the first.
- `since <time>: landed <round> B<n>, ...; failed <job> (<round> B<n> <step>), ...`: the
  builds of the key's rounds a finish recorded since then, and their queue jobs that
  failed since then; one line, the rest counted.
- For the tender: `queue: F need you since <time>; first: <job>, <job>`, from the
  launcher's `queue_notices(since, needs="tender")` (interface 13), and `rounds waiting
  on the queue: N`, the rounds an open queue job carries.

A key that leads no open round, with nothing landed or failed and not the tender, gets
no lines.

**Time.** The whole ask ends at `ASK_SHARE` of turns' `listen.wait_ms` (1.4 s of its 2.0
s), counted from the ask's arrival. The reads run in two daemon threads, and none waits
for a read whose answer it doesn't need. Once the key is read from the environment, one
thread reads rounds' settings and then the index (`index.glance`: each of the key's open
rounds as `index.read` gives it, with its step and without git; every other round from
its row while its log keeps the row's length). The other reads, beside it, whether the
launch shows a seat nothing, whether the key is the tender, the seat's handoff, and one
read of the queue for every round (`queue_read.read`, from `QUEUE_DAYS` before now or
from the handoff where that is older, so that a round's line names a job that failed
before the handoff as `moxi rounds next` does), then the tender's notices; once the
index is in, it reads the landings and then one `next_line` per round shown (no trial
merge; it drops what ended before a build's commission). At the bound the ask answers
with what is in hand; a read still running then is not waited for, and what it gives
later is dropped. The reads write nothing, and the threads hold no process open at
their exit.

So each round shown has a line whatever the time: its `next_line` where that was read,
else a short line from the index, which says only what the index knows to be so. A step
whose state git decides (`git` in the index: every open build), a `commission` step, a
step with no name, and one held by a question parked until a round that has closed (or
one the index doesn't know) give the stage alone, `B3 not read in time (moxi rounds next
<round>)`; any other step gives its state, `next: docket ready (from the index)`. A short
line says nothing of the queue. The failed jobs come from the one queue read, so they are
named even where the landings are late; a part of the `since` line not read in time says
so on that line (`landings not read in time`, `failures not read in time`), and the
tender's lines read `queue: not read in time`. Once the key is known, a part not read in
time is named in a line: a launch whose skip read is still running, or whose index read
is, gets `rounds: not read in time (moxi rounds list --lead KEY)` (the first alone, with
no round's line; so a launch that shows a seat nothing may get that one line on a very
slow start). Whether the key is the tender is read by itself, before the handoff, so a
tender whose handoff or queue is late still gets `queue: not read in time`; where even
that is not read in time, no queue line is given. Each reader may be missing (no
launcher, an older one, no comms, a log that can't be read): each gives its short line or
none, and nothing here raises into a session's start but the test fence's refusal.

**The preview.** `preview(key)` gives the lines a session of the key would get, for
turns' start count (`start_preview`): the start's reads, by the same functions and within
the same bound, counted from the preview's first line, and composed by `_compose`, less
three. It calls no `next_line`, which runs git: each round shown has its short line from
the index (`_short`). It asks no `seat_handoff`, which can bring an older launch log up
to date: it counts from the last day, by the half of `_seat` past the handoff
(`_seat_of`). It asks no `start_skipped`, which is about a launch that exists. A read
that misses the bound raises `Late`, and a read that fails where a start logs and goes
on raises its error. The preview opens the index read-only, and nothing is logged.
What a start says in words of a queue it can't read stays in the lines.
`listed(env)` says whether `rounds` is on turns'
`start.order` in its config of `env`.
"""

from __future__ import annotations

import dataclasses
import logging
import os
import threading
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from moxi import modules, times

from . import folders, index, leads, log, queue_read
from . import settings as own
from . import state as states
from .errors import RoundsError, UnfencedTest

logger = logging.getLogger("moxi.rounds.start_lines")

#: The start sources the lines are shown at.
SOURCES = ("startup", "resume", "clear")
#: The launcher's interface that offers `seat_handoff` and `start_skipped`.
SEAT_INTERFACE = 15
#: The launcher's interface that offers `queue_notices`.
NOTICES_INTERFACE = 13
#: comms' interface that offers `queue_owner`.
COMMS_INTERFACE = 5
#: The variable that holds a session's comms name: comms' `NAME_ENV`, written here so a
#: start reads its key without loading comms (a test holds the two equal).
COMMS_NAME_ENV = "MOXI_COMMS_NAME"  # noqa: MX2 -- comms' own NAME_ENV, read at a start without loading comms; a test holds the two equal
#: turns' bound on a session event's listeners, read for the share of it these lines take.
TURNS_WAIT = "listen.wait_ms"
#: The bound used when turns' setting can't be read, in milliseconds (turns' default).
TURNS_WAIT_MS = 2000
#: The share of turns' `listen.wait_ms` an ask may take, from its arrival to its answer.
ASK_SHARE = 0.7
#: How long before its bound an ask stops waiting for its reads, to make its lines and
#: hand them back inside the bound, in seconds.
ANSWER_MARGIN_S = 0.05
#: The events of a round's log that record a landing.
LANDED = frozenset({"finish.done", "queue.landed"})
#: How far back, in days, the one read of the queue reaches when the handoff is newer.
QUEUE_DAYS = 30
#: The field of a queue job that names its round.
_ROUND = "round"
#: How many of the tender's notices are named.
FIRST_SHOWN = 2
#: How many landings and failures the `since` line names before it counts the rest.
SINCE_SHOWN = 4
#: The name of the reads' threads.
THREAD = "rounds-start-lines"


@dataclass(frozen=True)
class Seat:
    """Whose session it is: `key`, its comms name without the scope; `since`, the stored
    time the lines read from; `said`, how a line says that time; `tender`, whether the
    key is comms' queue owner."""

    key: str
    since: str
    said: str
    tender: bool


@dataclass(frozen=True)
class Led:
    """One round of the key's, as the index keeps it: its `name`, its folder, the step
    it is at (`{"step", "stage", "state"}`, None at none), whether it is open, and
    whether its log can't be read (`unreadable`: no step, and counted as open)."""

    name: str
    round_dir: str
    step: Mapping | None
    is_open: bool
    unreadable: bool = False


def lines(env: Mapping[str, str], *, cwd: str | None = None, settings=None,
          bound_s: float | None = None, started: float | None = None) -> list[str]:
    """The start lines of the session whose environment is `env` and whose folder is
    `cwd`, or none. `started` is when the ask came, on `time.monotonic`'s clock (now when
    left out); `bound_s` is how long after it the ask answers, `ASK_SHARE` of turns'
    `listen.wait_ms` when left out. The reads run in daemon threads; at the bound the
    lines are made from what they have read, and the threads are not waited for."""
    reading = _Reading(env, cwd, settings)
    _wait(reading, bound_s=bound_s, started=started)
    got = reading.close()
    if got.raised is not None:
        raise got.raised
    return _compose(got)


class Late(RuntimeError):
    """A preview's reads missed the bound."""


def preview(key: str, *, bound_s: float | None = None,
            started: float | None = None) -> tuple[list[str], bool]:
    """The start lines a session of `key` would get, for turns' start count, and whether
    they are the tender's queue lines alone (no line of a round of the key's). The reads
    are the start's, by the same functions and within the same bound, less three: no
    `next_line` (so no git), each round shown gets its short line from the index
    (`_short`); no seat handoff, the time is the last day's (`_seat_of`); and no
    `start_skipped`. The index is opened read-only. A read that misses the bound
    raises `Late`, and a read that fails where a start logs and goes on raises its
    error. A recorded test fence refusal takes precedence. Nothing is logged."""
    started = time.monotonic() if started is None else started
    reading = _Reading({}, None, None, key=key)
    try:
        completed = _wait(reading, bound_s=bound_s, started=started)
    finally:
        got = reading.close()
    if isinstance(got.raised, UnfencedTest):
        raise got.raised
    if not completed:
        raise Late("the start lines were not read within the bound")
    if got.raised is not None:
        raise got.raised
    return _compose(got), _queue_only(got)


def _wait(reading: "_Reading", *, bound_s: float | None, started: float | None) -> bool:
    """Run `reading` in a daemon thread and wait for it until the bound, counted from
    `started` (now when None); whether every read had ended by then."""
    started = time.monotonic() if started is None else started
    worker = threading.Thread(target=reading.run, name=THREAD, daemon=True)
    worker.start()
    bound = _bound_s() if bound_s is None else bound_s
    deadline = started + bound - ANSWER_MARGIN_S
    completed = reading.done.wait(max(0.0, deadline - time.monotonic()))
    return completed and (not reading.is_preview or time.monotonic() <= deadline)


#: Said of a read the ask did not wait for.
LATE = "not read in time"


@dataclass
class _Read:
    """What the reads of one ask have given so far; a field is None until its read ends."""

    key: str | None = None
    skipped: bool | None = None
    settings: Mapping | None = None
    #: The key's open rounds, its closed ones, and every round the index reads as open.
    led: tuple[list[Led], list[Led], frozenset[str]] | None = None
    #: Whether the index's thread has ended, with the rounds read or not.
    indexed: bool = False
    is_tender: bool | None = None
    seat: Seat | None = None
    jobs: queue_read.Read | None = None
    failed: list | None = None
    order: list[Led] | None = None
    touched: list[Led] | None = None
    tender_lines: list[str] | None = None
    landed: list[str] | None = None
    full: dict[str, str] = field(default_factory=dict)
    raised: BaseException | None = None


class _Reading:
    """The reads of one ask, in `run` and the index's thread it starts, kept in a `_Read`
    that `close` hands over once: nothing read after it is kept. `done` is set once
    every thread has ended. With `key` the reads are a preview's (`preview`): the key
    is given, and the reads that write, start a program or ask about a launch that
    exists are left out; a read that fails is kept for the preview to raise, not
    logged."""

    def __init__(self, env: Mapping[str, str], cwd: str | None, settings, *,
                 key: str | None = None) -> None:
        self.env, self.cwd, self.given = env, cwd, settings
        self.key, self.is_preview = key, key is not None
        self.done = threading.Event()
        self._indexed = threading.Event()
        self._lock = threading.Lock()
        self._read = _Read()
        self._closed = False
        self._running = 1

    def close(self) -> _Read:
        with self._lock:
            self._closed = True
            return dataclasses.replace(self._read, full=dict(self._read.full))

    def _keep(self, **found) -> bool:
        """Keep `found`; False once the ask has answered, so the reads stop."""
        with self._lock:
            if self._closed:
                return False
            for name, value in found.items():
                setattr(self._read, name, value)
            return True

    def _ended(self) -> None:
        with self._lock:
            self._running -= 1
            if self._running == 0:
                self.done.set()

    def _keep_error(self, exc: Exception) -> None:
        """Keep a read error, giving precedence to the first test fence refusal."""
        with self._lock:
            if not self._closed and not isinstance(self._read.raised, UnfencedTest):
                self._read.raised = exc

    def _guarded(self, reads) -> None:
        """Run `reads`; the test fence's refusal is kept for the ask to raise again."""
        try:
            try:
                reads()
            except UnfencedTest:
                raise
            except Exception as exc:  # noqa: BLE001 -- a session's start goes on with what was read
                if self.is_preview:
                    self._keep_error(exc)
                else:
                    logger.exception("the start lines' reads failed")
        except UnfencedTest as exc:
            self._keep_error(exc)

    def run(self) -> None:
        try:
            self._guarded(self._run)
        finally:
            self._ended()

    def _index(self, key: str) -> None:
        """The index's thread: rounds' settings, then the key's rounds."""
        try:
            self._guarded(lambda: self._index_reads(key))
        finally:
            self._keep(indexed=True)
            self._indexed.set()
            self._ended()

    def _index_reads(self, key: str) -> None:
        settings = own.load() if self.given is None else self.given
        if not self._keep(settings=settings):
            return
        led = (_rounds_of(key, settings, read_only=True) if self.is_preview
               else _led(key, settings))
        open_rounds, closed, still_open = led
        if self._keep(led=(open_rounds, closed, still_open),
                      order=_ordered(open_rounds, [])):
            self._touch()

    def _touch(self) -> None:
        """Keep the key's rounds written since the seat's handoff, once both are read."""
        with self._lock:
            seat, led = self._read.seat, self._read.led
        if seat is None or led is None:
            return
        self._keep(touched=[one for one in led[0] + led[1]
                            if _written(one.round_dir) >= _epoch(seat.since)])

    def _run(self) -> None:
        key = self.key if self.is_preview else _key(self.env)
        if not self._keep(key=key) or key is None:
            return
        index = threading.Thread(target=self._index, args=(key,), name=THREAD, daemon=True)
        with self._lock:
            self._running += 1
        index.start()
        skipped = False if self.is_preview else _skipped(self.env)
        if not self._keep(skipped=skipped) or skipped:
            return
        tender = _is_tender(key)
        if not self._keep(is_tender=tender):
            return
        seat = (_seat_of(key, None, tender=tender) if self.is_preview
                else _seat(key, self.cwd, tender=tender))
        if not self._keep(seat=seat):
            return
        self._touch()
        jobs = queue_read.read(_read_from(seat.since))
        if not self._keep(jobs=jobs):
            return
        if tender and not self._keep(tender_lines=_tender_lines(seat, jobs)):
            return
        self._indexed.wait()
        with self._lock:
            led, settings, touched = self._read.led, self._read.settings, self._read.touched
        if led is None or settings is None or touched is None:
            return
        open_rounds, closed, _still_open = led
        names = {one.name for one in open_rounds} | {one.name for one in closed}
        failed = _failed(jobs, names, seat.since)
        order = _ordered(open_rounds, failed)
        if not self._keep(failed=failed, order=order):
            return
        if not self._keep(landed=_landed(touched, seat.since)) or self.is_preview:
            return
        self._next_lines(order[:max(1, int(settings["start_lines.rounds"]))], jobs,
                         settings)

    def _next_lines(self, rounds: list[Led], jobs: queue_read.Read, settings) -> None:
        from . import needs, next_step

        with needs.reading():
            for one in rounds:
                if one.unreadable:
                    continue
                stage = (one.step or {}).get("stage")
                try:
                    said = next_step.next_line(one.name, stage, settings=settings,
                                               jobs_read=jobs)
                except UnfencedTest:
                    raise
                except Exception as exc:  # noqa: BLE001 -- a round unread is said so
                    logger.info("next_line of %s failed: %s", one.name, exc)
                    text = f"rounds: {one.name} unreadable"
                else:
                    text = f"{one.name}: {said.get('line')}"
                with self._lock:
                    if self._closed:
                        return
                    self._read.full[one.name] = text


def _compose(got: _Read) -> list[str]:
    """The lines of what the reads `got` gave: each round shown has its full line, or
    the short one from the index where that was not read; a part not read in time is
    named."""
    if got.key is None or got.skipped is True:
        return []
    rounds_late = f"rounds: {LATE} (moxi rounds list --lead {got.key})"
    if got.skipped is None:
        return [rounds_late]
    out: list[str] = []
    if got.is_tender:
        out += got.tender_lines if got.tender_lines is not None else [f"queue: {LATE}"]
    if got.led is None or got.settings is None:
        # An index read that ended with no rounds failed, and its log says so.
        out += [] if got.indexed else [rounds_late]
        most = (max(1, int(got.settings["start_lines.max"])) if got.settings is not None
                else len(out))
        return out[:most]
    open_rounds, closed, still_open = got.led
    most = max(1, int(got.settings["start_lines.max"]))
    shown_most = max(1, int(got.settings["start_lines.rounds"]))
    since_line = _since_line(got, any_rounds=bool(open_rounds or closed))
    if not open_rounds and since_line is None and not out:
        return []
    if open_rounds:
        room = most - len(out) - 1 - (since_line is not None)
        ordered = got.order or open_rounds
        count = min(shown_most, room)
        if len(ordered) > count:
            count = min(shown_most, room - 1)
        shown = ordered[:max(count, 0)]
        out.append(f"rounds: you lead {len(ordered)} open round"
                   f"{'' if len(ordered) == 1 else 's'}.")
        out += [got.full.get(one.name) or _short(one, still_open) for one in shown]
        if len(ordered) > len(shown):
            out.append(f"and {len(ordered) - len(shown)} more: moxi rounds list --lead "
                       f"{got.key}")
    if since_line is not None:
        out.append(since_line)
    return out[:most]


def _queue_only(got: _Read) -> bool:
    """Whether the lines of `got` are the tender's alone: no open round of the key's,
    and nothing of its rounds landed or failed."""
    if not got.is_tender or got.led is None:
        return bool(got.is_tender)
    open_rounds, closed, _still_open = got.led
    return not open_rounds and _since_line(got, any_rounds=bool(closed)) is None


# -- whose session, and since when ---------------------------------------------------------


def _key(env: Mapping[str, str]) -> str | None:
    return key_of(env.get(COMMS_NAME_ENV))


def key_of(name: str | None) -> str | None:
    """The key of the comms name `name`: the name without its `@scope`, or None where
    there is none or it is not a name."""
    base = name.split("@", 1)[0] if isinstance(name, str) and name else ""
    return base if leads.is_name(base) else None


def _skipped(env: Mapping[str, str]) -> bool:
    """Whether the launcher says this start shows a seat nothing: a headless launch, a
    fork, a session started inside a launch."""
    launcher = _load("launcher", SEAT_INTERFACE)
    if launcher is None:
        return False
    try:
        return bool(launcher.start_skipped(env))
    except UnfencedTest:
        raise
    except Exception as exc:  # noqa: BLE001 -- an unread launch shows the lines
        logger.info("the launcher's start_skipped failed: %s", exc)
        return False


def _seat(key: str, cwd: str | None, *, tender: bool) -> Seat:
    written = None
    launcher = _load("launcher", SEAT_INTERFACE)
    if launcher is not None:
        try:
            written = launcher.seat_handoff(key, cwd=cwd)
        except UnfencedTest:
            raise
        except Exception as exc:  # noqa: BLE001 -- an unread handoff reads the last day
            logger.info("the launcher's seat_handoff failed: %s", exc)
    return _seat_of(key, written, tender=tender)


def _seat_of(key: str, written, *, tender: bool) -> Seat:
    """The seat of `key` from the handoff `written` (the launcher's `seat_handoff`, or
    None): since its time, else in the last day."""
    at = written.get("written_at") if isinstance(written, Mapping) else None
    if isinstance(at, str) and _instant(at) is not None:
        since, said = at, f"since {times.near(at)}"
    else:
        day_ago = datetime.now(timezone.utc) - timedelta(days=1)
        since, said = day_ago.strftime("%Y-%m-%dT%H:%M:%SZ"), "in the last day"  # noqa: MX7 -- a stored UTC stamp
    return Seat(key, since, said, tender)


def _is_tender(key: str) -> bool:
    comms = _load("comms", COMMS_INTERFACE)
    if comms is None:
        return False
    try:
        owner = str(comms.queue_owner() or "")
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 -- an unread policy names no tender
        return False
    return bool(owner) and owner.split("@", 1)[0] == key


# -- the rounds ----------------------------------------------------------------------------


def _led(key: str, settings) -> tuple[list[Led], list[Led], frozenset[str]]:
    """`_rounds_of(key, settings)`, or none where the rounds can't be listed, which is
    logged."""
    try:
        return _rounds_of(key, settings)
    except UnfencedTest:
        raise
    except (RoundsError, OSError) as exc:
        logger.info("the rounds could not be listed: %s", exc)
        return [], [], frozenset()


def _rounds_of(key: str, settings, *,
               read_only: bool = False) -> tuple[list[Led], list[Led], frozenset[str]]:
    """The key's open rounds, its rounds that ended, and the names of every round the
    index reads as open, whoever leads it: read from the index alone, with no git read
    and nothing written, at a glance but for the key's open rounds. A round whose log
    can't be read names no lead of its own, so it is the key's when the key leads its
    project. With `read_only` the index is opened read-only. Raises where the rounds
    can't be listed."""
    open_rounds: list[Led] = []
    closed: list[Led] = []
    still_open: set[str] = set()

    def is_keys(summary, home) -> bool:
        lead = leads.chosen(summary.lead, home.lead)
        return lead is not None and lead["name"].split("@", 1)[0] == key

    homes, _unplaced = folders.homes(settings)
    for home in homes:
        def whole(summary, home=home) -> bool:
            return summary.status in (states.OPEN, None) and is_keys(summary, home)

        for summary in index.glance(home.project, home.rounds_dir, whole=whole,
                                    read_only=read_only):
            if summary.unreadable is None and summary.status in (states.OPEN, None):
                still_open.add(summary.name)
            if not is_keys(summary, home):
                continue
            if summary.unreadable is not None:
                open_rounds.append(Led(summary.name, str(summary.log_dir), None,
                                       is_open=True, unreadable=True))
                continue
            step = next((dict(item.body) for item in summary.of(index.STEP)), None)
            is_open = summary.status in (states.OPEN, None)
            (open_rounds if is_open else closed).append(
                Led(summary.name, str(summary.log_dir), step, is_open))
    return open_rounds, closed, frozenset(still_open)


def _ordered(rounds: list[Led], failed: list) -> list[Led]:
    """The rounds whose step reads ready, that have a failed job or whose log can't be
    read first, then by the newest write to their log."""
    failing = {str(queue_read.field(job, _ROUND)) for job in failed}

    def rank(one: Led):
        ready = (one.unreadable or (one.step or {}).get("state") == "ready"
                 or one.name in failing)
        return (not ready, -_written(one.round_dir))

    return sorted(rounds, key=rank)


#: The steps whose state the index keeps but may not be so: a `commission` step's
#: state hangs on more than the round's own log (a design that moved, a later standing
#: ruling, another round's need).
_STATE_UNSURE = frozenset({"commission"})


def _short(one: Led, still_open: frozenset[str]) -> str:
    """The line of a round whose `next_line` was not read in time, from the index: with
    its state where the index knows it to be so (`next: docket ready (from the index)`),
    else with the stage alone (`B3 not read in time (moxi rounds next ROUND)`).
    `still_open` names the rounds the index reads as open."""
    if one.unreadable:
        return f"rounds: {one.name} unreadable"
    step = one.step or {}
    stage = step.get("stage")
    until = step.get("until") or ()
    if (step.get("step") is None or step.get("state") is None or step.get("git")
            or step.get("step") in _STATE_UNSURE
            or any(name not in still_open for name in until)):
        lead = f"{stage} " if stage else ""
        return f"{one.name}: {lead}{LATE} (moxi rounds next {one.name})"
    lead = f"{stage} " if stage else ""
    return f"{one.name}: next: {lead}{step['step']} {step['state']} (from the index)"


def _written(round_dir: str) -> float:
    try:
        return log.round_log(Path(round_dir)).stat().st_mtime
    except OSError:
        return 0.0


# -- since -----------------------------------------------------------------------------------


def _failed(jobs: queue_read.Read, names: set[str], since: str) -> list:
    """The queue jobs of the rounds `names` that failed after `since`."""
    return [job for job in jobs.jobs
            if queue_read.field(job, "state") == queue_read.FAILED
            and queue_read.field(job, _ROUND) in names
            and queue_read.ended_after(job, since)]


def _since_line(got: _Read, *, any_rounds: bool) -> str | None:
    """The `since` line of what `got` holds: what landed and what failed, each part not
    read in time said so; None where nothing landed or failed, or the key has no
    rounds."""
    if not any_rounds:
        return None
    said = got.seat.said if got.seat is not None else "since the seat's handoff"
    # No log written since the handoff holds no landing, read or not.
    landed = [] if got.landed is None and got.touched == [] else got.landed
    if landed is None and got.failed is None:
        return f"{said}: {LATE}"
    parts = []
    if landed is None:
        parts.append(f"landings {LATE}")
    elif landed:
        parts.append("landed " + _cut(landed))
    if got.failed is None:
        parts.append(f"failures {LATE}")
    elif got.failed:
        parts.append("failed " + _cut([
            f"{queue_read.field(job, 'job_id')} ({queue_read.field(job, _ROUND)} "
            f"{queue_read.field(job, 'stage') or ''} {queue_read.field(job, 'step') or ''})"
            .replace("  ", " ").replace(" )", ")") for job in got.failed]))
    return f"{said}: " + "; ".join(parts) if parts else None


def _landed(rounds: list[Led], since: str) -> list[str]:
    """`<round> B<n>` for each landing the rounds' logs record after `since`, read only
    from logs written since then."""
    start = _instant(since)
    if start is None:
        return []
    out: list[str] = []
    for one in rounds:
        if _written(one.round_dir) < start.timestamp():
            continue
        try:
            events = log.read_round(log.round_log(Path(one.round_dir)))
        except RoundsError:
            continue
        for event in events:
            at = _instant(event.get("at"))
            said = f"{one.name} {event.get('stage')}"
            if (event.get("type") in LANDED and at is not None and at > start
                    and said not in out):
                out.append(said)
    return out


def _cut(items: list[str]) -> str:
    shown = ", ".join(items[:SINCE_SHOWN])
    return shown + (f" and {len(items) - SINCE_SHOWN} more" if len(items) > SINCE_SHOWN
                    else "")


# -- the tender ------------------------------------------------------------------------------


def _tender_lines(seat: Seat, jobs: queue_read.Read) -> list[str]:
    out = []
    launcher = _load("launcher", NOTICES_INTERFACE)
    if launcher is not None:
        try:
            notices = tuple(launcher.queue_notices(seat.since, needs="tender"))
        except UnfencedTest:
            raise
        except Exception as exc:  # noqa: BLE001 -- an unread queue is said so
            out.append(f"queue: notices not read ({exc or type(exc).__name__})")
        else:
            if notices:
                first = [str(one.get("job_id") or one.get("id")) for one in notices]
                out.append(f"queue: {len(notices)} need you {seat.said}; first: "
                           + ", ".join(dict.fromkeys(first[:FIRST_SHOWN])))
    if jobs.ok:
        carried = {queue_read.field(job, _ROUND) for job in jobs.jobs
                   if queue_read.is_open(job) and queue_read.field(job, _ROUND)}
        out.append(f"rounds waiting on the queue: {len(carried)}")
    else:
        out.append(f"queue: not read ({jobs.reason})")
    return out


# -- reads -----------------------------------------------------------------------------------


def _load(name: str, interface: int):
    """The API of the module `name` at `interface`, or None where it is not installed,
    is older, or can't be loaded."""
    try:
        if not modules.available(name):
            return None
        found = modules.load(name, interface=interface)
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 -- a module that won't load gives no line
        return None
    return found.api if getattr(found, "ok", False) else None


def _bound_s() -> float:
    """`ASK_SHARE` of turns' `listen.wait_ms`, in seconds; of its default where it can't
    be read."""
    wait_ms = TURNS_WAIT_MS
    try:
        read = _turns_setting(TURNS_WAIT)
        if isinstance(read, int) and not isinstance(read, bool) and read >= 0:
            wait_ms = read
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 -- turns' default bound stands
        pass
    return wait_ms * ASK_SHARE / 1000


def _turns_setting(key: str, env: Mapping[str, str] | None = None):
    """The value of `key` in turns' config of `env` (this process's when None), or None
    where turns names no settings. Raises where the config can't be read."""
    from moxi import config

    found = modules.announced("turns")
    schema = config.schema_for(found) if getattr(found, "ok", False) else None
    if schema is None:
        return None
    return config.load("turns", schema, env=env)[key]


#: turns' start list, which names the modules whose `start` rows it asks.
TURNS_ORDER = "start.order"


def listed(env: Mapping[str, str] | None = None) -> bool:
    """Whether `rounds` is on turns' start list in its config of `env` (this process's
    when None); true where the list can't be read."""
    try:
        order = _turns_setting(TURNS_ORDER, env)
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 -- a list that can't be read is read as holding rounds
        return True
    if not isinstance(order, (list, tuple)):
        return True
    return "rounds" in order


def _read_from(since: str, now: datetime | None = None) -> str:
    """Where the one read of the queue starts: `QUEUE_DAYS` before `now`, or `since`
    where that is older."""
    now = datetime.now(timezone.utc) if now is None else now
    reach = (now - timedelta(days=QUEUE_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: MX7 -- a stored UTC stamp
    given = _instant(since)
    return since if given is not None and given.timestamp() < _epoch(reach) else reach


def _epoch(text) -> float:
    found = _instant(text)
    return found.timestamp() if found is not None else 0.0


def _instant(text) -> datetime | None:
    if not isinstance(text, str) or not text:
        return None
    try:
        found = datetime.fromisoformat(text)
    except ValueError:
        return None
    return found if found.tzinfo is not None else None


def cwd_of(event, env: Mapping[str, str]) -> str:
    """The session's folder: the event's, else the session's `PWD`, else this one."""
    return getattr(event, "cwd", None) or env.get("PWD") or os.getcwd()


__all__ = ["SOURCES", "Late", "Seat", "cwd_of", "key_of", "lines", "listed", "preview"]
