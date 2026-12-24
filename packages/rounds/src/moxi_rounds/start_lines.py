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

**Time.** One read of the queue serves every round (`queue_read.read`), from
`QUEUE_DAYS` before now or from the handoff where that is older, so that a round's line
names a job that failed before the handoff as `moxi rounds next` does; `next_line`
drops what ended before a build's commission, and runs no trial merge. The rounds are read one by one until half of turns'
`listen.wait_ms` has passed since the ask came; the ones left then are counted in a last
line, `rounds: K not read in time`. Each reader may be missing (no launcher, an older
one, no comms, a log that can't be read): each gives its short line or none, and nothing
here raises into a session's start.
"""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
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
          bound_s: float | None = None, clock: Callable[[], float] = time.monotonic
          ) -> list[str]:
    """The start lines of the session whose environment is `env` and whose folder is
    `cwd`, or none. `bound_s` is how long the rounds may be read, half of turns'
    `listen.wait_ms` when left out; `clock` reads the time it is measured by."""
    started = clock()
    deadline = started + (_bound_s() if bound_s is None else bound_s)
    key = _key(env)
    if key is None or _skipped(env):
        return []
    seat = _seat(key, cwd)
    settings = own.load() if settings is None else settings
    most = max(1, int(settings["start_lines.max"]))
    shown_most = max(1, int(settings["start_lines.rounds"]))
    open_rounds, closed = _led(key, settings)
    names = {one.name for one in open_rounds} | {one.name for one in closed}
    jobs = queue_read.read(_read_from(seat.since))
    failed = _failed(jobs, names, seat.since)
    out: list[str] = []
    if seat.tender:
        out += _tender_lines(seat, jobs)
    touched = [one for one in open_rounds + closed if _written(one.round_dir) >= _epoch(
        seat.since)]
    if not open_rounds and not touched and not failed and not out:
        return []
    shown: list[str] = []
    late = 0
    if open_rounds:
        room = most - len(out) - 1 - bool(touched or failed)
        ordered = _ordered(open_rounds, failed)
        count = min(shown_most, room)
        if len(ordered) > count:
            count = min(shown_most, room - 1)
        read, late = _round_lines(ordered, jobs, settings, count, deadline, clock)
        more = len(ordered) - len(read) - late
        shown.append(f"rounds: you lead {len(ordered)} open round"
                     f"{'' if len(ordered) == 1 else 's'}.")
        shown += read
        if more > 0:
            shown.append(f"and {more} more: moxi rounds list --lead {key}")
    since_line = _since_line(seat, touched, failed, deadline, clock)
    if not shown and since_line is None and not out:
        return []
    out += shown
    if since_line is not None:
        out.append(since_line)
    if late:
        out.append(f"rounds: {late} not read in time")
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


def _led(key: str, settings) -> tuple[list[Led], list[Led]]:
    """The key's open rounds, and its rounds that ended, as the index keeps them: read
    from the index alone, with no git read and nothing written. A round whose log can't
    be read names no lead of its own, so it is the key's when the key leads its project."""
    open_rounds: list[Led] = []
    closed: list[Led] = []
    try:
        homes, _unplaced = folders.homes(settings)
        for home in homes:
            for summary in index.rounds(home.project, home.rounds_dir):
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
        return [], []
    return open_rounds, closed


def _ordered(rounds: list[Led], failed: list) -> list[Led]:
    """The rounds whose step reads ready, that have a failed job or whose log can't be
    read first, then by the newest write to their log."""
    failing = {str(queue_read.field(job, _ROUND)) for job in failed}

    def rank(one: Led):
        ready = (one.unreadable or (one.step or {}).get("state") == "ready"
                 or one.name in failing)
        return (not ready, -_written(one.round_dir))

    return sorted(rounds, key=rank)


def _round_lines(rounds: list[Led], jobs: queue_read.Read, settings, room: int,
                 deadline: float, clock: Callable[[], float]) -> tuple[list[str], int]:
    """One `next_line` for each of the first `room` rounds, read while there is time;
    gives the lines, ready and failed first, and how many were not read in time."""
    from . import needs, next_step

    read: list[tuple[bool, str]] = []
    late = 0
    with needs.reading():
        for one in rounds[:max(room, 0)]:
            if clock() >= deadline:
                late += 1
                continue
            if one.unreadable:
                read.append((False, f"rounds: {one.name} unreadable"))
                continue
            stage = (one.step or {}).get("stage")
            try:
                said = next_step.next_line(one.name, stage, settings=settings,
                                           jobs_read=jobs)
            except UnfencedTest:
                raise
            except Exception as exc:  # noqa: BLE001 -- a round unread is said so
                logger.info("next_line of %s failed: %s", one.name, exc)
                read.append((False, f"rounds: {one.name} unreadable"))
                continue
            first = said.get("state") == "ready" or " failed at " in str(said.get("line"))
            read.append((not first, f"{one.name}: {said.get('line')}"))
    return [text for _late, text in sorted(read, key=lambda item: item[0])], late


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


def _since_line(seat: Seat, rounds: list[Led], failed: list, deadline: float,
                clock: Callable[[], float]) -> str | None:
    landed = _landed(rounds, seat.since, deadline, clock)
    parts = []
    if landed:
        parts.append("landed " + _cut(landed))
    if failed:
        parts.append("failed " + _cut([
            f"{queue_read.field(job, 'job_id')} ({queue_read.field(job, _ROUND)} "
            f"{queue_read.field(job, 'stage') or ''} {queue_read.field(job, 'step') or ''})"
            .replace("  ", " ").replace(" )", ")") for job in failed]))
    return f"{seat.said}: " + "; ".join(parts) if parts else None


def _landed(rounds: list[Led], since: str, deadline: float,
            clock: Callable[[], float]) -> list[str]:
    """`<round> B<n>` for each landing the rounds' logs record after `since`, read only
    from logs written since then, while there is time."""
    start = _instant(since)
    if start is None:
        return []
    out: list[str] = []
    for one in rounds:
        if _written(one.round_dir) < start.timestamp() or clock() >= deadline:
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
    """Half of turns' `listen.wait_ms`, in seconds; half of its default where it can't be
    read."""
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
    return wait_ms / 2000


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
