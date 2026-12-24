"""The start lines: what a lead's or the queue tender's session reads of its rounds when it
starts, worked out fresh from the records.

turns asks the `start` row (`listener.start`) only while `rounds` is on its
`start.order`, which the shipped list does not hold. It answers at a session's start,
resume and `/clear` (`SOURCES`), not at a compaction; turns asks nothing in a fork, and a
headless launch, a fork and a session started inside a launch get nothing (the launcher's
`start_skipped`, interface 15).

**Whose session.** The key is the comms name in the session's environment, without its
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
s), counted from the ask's arrival. Every read runs in one daemon thread, in this order:
whose session it is, whether the launch shows a seat nothing (no lines until that is
read), the index (each round's step, read without git), the seat's handoff, one read of
the queue for every round (`queue_read.read`, from `QUEUE_DAYS` before now or from the
handoff where that is older, so that a round's line names a job that failed before the
handoff as `moxi rounds next` does), the tender's notices, the landings, and then one
`next_line` per round shown (no trial merge; it drops what ended before a build's
commission). At the bound the ask answers with what is in hand; a read still running then
is not waited for, and what it gives later is dropped. The reads write nothing, and the
thread holds no process open at its exit.

So each round shown has a line whatever the time: its `next_line` where that was read,
else a short line from the index, which says only what the index knows to be so. A step
whose state git decides (`git` in the index: every open build), a `commission` step, a
step with no name, and one held by a question parked until a round that has closed (or
one the index doesn't know) give the stage alone, `B3 not read in time (moxi rounds next
<round>)`; any other step gives its state, `next: docket ready (from the index)`. A short
line says nothing of the queue. The failed jobs come from the one queue read, so they are
named even where the landings are late; a part of the `since` line not read in time says
so on that line (`landings not read in time`, `failures not read in time`), and the
tender's lines read `queue: not read in time`. Each reader may be missing (no launcher,
an older one, no comms, a log that can't be read): each gives its short line or none, and
nothing here raises into a session's start but the test fence's refusal.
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
    `listen.wait_ms` when left out. The reads run in a daemon thread; at the bound the
    lines are made from what it has read, and the thread is not waited for."""
    started = time.monotonic() if started is None else started
    reading = _Reading(env, cwd, settings)
    worker = threading.Thread(target=reading.run, name="rounds-start-lines", daemon=True)
    worker.start()
    bound = _bound_s() if bound_s is None else bound_s
    reading.done.wait(max(0.0, started + bound - ANSWER_MARGIN_S - time.monotonic()))
    got = reading.close()
    if got.raised is not None:
        raise got.raised
    return _compose(got)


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
    seat: Seat | None = None
    jobs: queue_read.Read | None = None
    failed: list | None = None
    order: list[Led] | None = None
    touched: list[Led] | None = None
    tender: list[str] | None = None
    landed: list[str] | None = None
    full: dict[str, str] = field(default_factory=dict)
    raised: BaseException | None = None
    ended: bool = False


class _Reading:
    """The reads of one ask, in `run`, kept in a `_Read` that `close` hands over once:
    nothing read after it is kept."""

    def __init__(self, env: Mapping[str, str], cwd: str | None, settings) -> None:
        self.env, self.cwd, self.given = env, cwd, settings
        self.done = threading.Event()
        self._lock = threading.Lock()
        self._read = _Read()
        self._closed = False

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

    def run(self) -> None:
        try:
            self._run()
        except UnfencedTest as exc:
            self._keep(raised=exc)
        except Exception:  # noqa: BLE001 -- a session's start goes on with what was read
            logger.exception("the start lines' reads failed")
        finally:
            self._keep(ended=True)
            self.done.set()

    def _run(self) -> None:
        key = _key(self.env)
        if not self._keep(key=key) or key is None:
            return
        skipped = _skipped(self.env)
        settings = own.load() if self.given is None else self.given
        if not self._keep(skipped=skipped, settings=settings) or skipped:
            return
        open_rounds, closed, still_open = _led(key, settings)
        if not self._keep(led=(open_rounds, closed, still_open),
                          order=_ordered(open_rounds, [])):
            return
        seat = _seat(key, self.cwd)
        touched = [one for one in open_rounds + closed
                   if _written(one.round_dir) >= _epoch(seat.since)]
        if not self._keep(seat=seat, touched=touched):
            return
        names = {one.name for one in open_rounds} | {one.name for one in closed}
        jobs = queue_read.read(_read_from(seat.since))
        failed = _failed(jobs, names, seat.since)
        order = _ordered(open_rounds, failed)
        if not self._keep(jobs=jobs, failed=failed, order=order):
            return
        if seat.tender and not self._keep(tender=_tender_lines(seat, jobs)):
            return
        if not self._keep(landed=_landed(touched, seat.since)):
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
    the short one from the index where that was not read."""
    if got.key is None or got.skipped is not False or got.settings is None:
        return []
    if got.led is None:
        return [f"rounds: {LATE} (moxi rounds list --lead {got.key})"]
    open_rounds, closed, still_open = got.led
    most = max(1, int(got.settings["start_lines.max"]))
    shown_most = max(1, int(got.settings["start_lines.rounds"]))
    out: list[str] = []
    if got.seat is not None and got.seat.tender:
        out += got.tender if got.tender is not None else [f"queue: {LATE}"]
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


# -- whose session, and since when ---------------------------------------------------------


def _key(env: Mapping[str, str]) -> str | None:
    name = env.get(_comms_name_env() or "")
    base = name.split("@", 1)[0] if name else ""
    return base if leads.is_name(base) else None


def _comms_name_env() -> str | None:
    comms = _load("comms", 2)
    return getattr(comms, "NAME_ENV", None) if comms is not None else None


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


def _seat(key: str, cwd: str | None) -> Seat:
    written = None
    launcher = _load("launcher", SEAT_INTERFACE)
    if launcher is not None:
        try:
            written = launcher.seat_handoff(key, cwd=cwd)
        except UnfencedTest:
            raise
        except Exception as exc:  # noqa: BLE001 -- an unread handoff reads the last day
            logger.info("the launcher's seat_handoff failed: %s", exc)
    at = written.get("written_at") if isinstance(written, Mapping) else None
    if isinstance(at, str) and _instant(at) is not None:
        since, said = at, f"since {times.near(at)}"
    else:
        day_ago = datetime.now(timezone.utc) - timedelta(days=1)
        since, said = day_ago.strftime("%Y-%m-%dT%H:%M:%SZ"), "in the last day"  # noqa: MX7 -- a stored UTC stamp
    return Seat(key, since, said, _is_tender(key))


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
    """The key's open rounds, its rounds that ended, and the names of every round the
    index reads as open, whoever leads it: read from the index alone, with no git read
    and nothing written. A round whose log can't be read names no lead of its own, so it
    is the key's when the key leads its project."""
    open_rounds: list[Led] = []
    closed: list[Led] = []
    still_open: set[str] = set()
    try:
        homes, _unplaced = folders.homes(settings)
        for home in homes:
            for summary in index.rounds(home.project, home.rounds_dir):
                if summary.unreadable is None and summary.status in (states.OPEN, None):
                    still_open.add(summary.name)
                lead = leads.chosen(summary.lead, home.lead)
                if lead is None or lead["name"].split("@", 1)[0] != key:
                    continue
                if summary.unreadable is not None:
                    open_rounds.append(Led(summary.name, str(summary.log_dir), None,
                                           is_open=True, unreadable=True))
                    continue
                step = next((dict(item.body) for item in summary.of(index.STEP)), None)
                is_open = summary.status in (states.OPEN, None)
                (open_rounds if is_open else closed).append(
                    Led(summary.name, str(summary.log_dir), step, is_open))
    except UnfencedTest:
        raise
    except (RoundsError, OSError) as exc:
        logger.info("the rounds could not be listed: %s", exc)
        return [], [], frozenset()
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
    from moxi import config

    wait_ms = TURNS_WAIT_MS
    try:
        found = modules.announced("turns")
        schema = config.schema_for(found) if getattr(found, "ok", False) else None
        if schema is not None:
            read = config.load("turns", schema)[TURNS_WAIT]
            if isinstance(read, int) and not isinstance(read, bool) and read >= 0:
                wait_ms = read
    except UnfencedTest:
        raise
    except Exception:  # noqa: BLE001 -- turns' default bound stands
        pass
    return wait_ms * ASK_SHARE / 1000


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


__all__ = ["SOURCES", "Seat", "cwd_of", "lines"]
