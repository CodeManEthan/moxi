"""The queue's command count: which running command jobs count against
`queue.commands_max`, which wait outside it and which watchers are counted apart.

A queued command job's run is stamped `MOXI_LAUNCHER_QUEUE_RUN` with its request id
(`QUEUE_RUN_ENV`). A process in that run may tell the queue, about its own job only, that
it waits on something before its work (`leave_count`), that it can start that work
(`rejoin_count`) and that its wait ended however it ended (`end_count_wait`). Those three
are interface 8 of the launcher's API.

**The count.** `counts` reads every command job in `launching` or `running`:

- a job whose `settings.count_apart` is true is a watcher counted apart; it counts against
  `queue.watchers_max`. `admit` sets the flag at the job's first write and nothing
  changes it while the job runs;
- a job whose `settings.count_wait` mark has `counted` false, while the process the mark
  names lives, is out of the count; with `wants_in_since` it wants in;
- one whose live mark has `counted` true is counted waiting: a run wait that found
  `queue.run_waits_max` full;
- every other running command job is in the count, compared with `queue.commands_max`.

A mark whose process is gone counts as no mark, and the tick's sweep (`sweep_marks`)
removes it.

**The writes.** Each write reads the counts, decides and writes inside one write
transaction of the launch log, so no two writes together pass a cap. Each decision is a
pure function (`decide_leave`, `decide_rejoin`, `decide_end`, `decide_admit`) of the
seats, the caps, the job and the caller. `count_wait` and `count_apart` change only
through this module's writes: `queue_store.update` keeps both from the row it reads.

With `queue.run_waits_max` and `queue.watchers_max` at 0 (their default) and no mark
standing, no write here changes a row, adds an event or gives words.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

from moxi import proc
from moxi import times

# keep-sorted start
from . import catalog
from . import queue_store
from . import store
from .queue_store import COUNT_APART
from .queue_store import COUNT_WAIT
# keep-sorted end

#: The stamp on a queued command job's run: its request id. Apart from
#: `MOXI_LAUNCHER_REQUEST`, which names an agent session the launcher started.
QUEUE_RUN_ENV = "MOXI_LAUNCHER_QUEUE_RUN"
#: The setting `queue add --watcher` stores on a command job.
WATCHER = "watcher"
#: The bounds of `queue.run_waits_max` and `queue.watchers_max`.
RUN_WAITS_MAX = (0, 64)
WATCHERS_MAX = (0, 64)
#: The deepest parent walk from an asking process to its run's root.
DESCENT_MAX = 64
#: How far apart, in seconds, two reads of one process's start time may be.
START_SLACK_S = 1.0
#: The reason a command job waits while the command count is full.
COMMANDS_FULL = "commands-full"
#: The reason a watcher waits at `queue.watchers_max`.
WATCHERS_FULL = "watchers-full"
#: The words of a running command job in the count with nothing else to say.
IN_COUNT = "in the command count"

#: The outcomes of the three writes.
OUT = "out"
COUNTED = "counted"
OFF = "off"
WATCHER_OUTCOME = "watcher"
REJOINED = "rejoined"
WAIT = "wait"
ENDED = "ended"
NOT_QUEUED = "not-queued"
BUSY = "busy"

_RUNNING = ("launching", "running")


class NotAdmitted(Exception):
    """A command job's first write refused by its count: `code` is the reason it waits."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Caps:
    """The three figures the count is held to."""

    commands_max: int
    run_waits_max: int = 0
    watchers_max: int = 0


@dataclass(frozen=True)
class Mark:
    """A job's `count_wait` mark: the run wait of the process (`pid`, `created`) it names."""

    waits_on: str
    counted: bool
    since: str
    pid: int
    created: float | None
    wants_in_since: str | None = None

    def as_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {"waits_on": self.waits_on, "counted": self.counted,
                               "since": self.since, "pid": self.pid,
                               "created": self.created}
        if self.wants_in_since is not None:
            out["wants_in_since"] = self.wants_in_since
        return out

    @classmethod
    def from_json(cls, value: object) -> Mark | None:
        if not isinstance(value, Mapping):
            return None
        pid = value.get("pid")
        created = value.get("created")
        if isinstance(pid, bool) or not isinstance(pid, int):
            return None
        if created is not None and not isinstance(created, (int, float)):
            return None
        wants = value.get("wants_in_since")
        return cls(waits_on=str(value.get("waits_on") or "something"),
                   counted=value.get("counted") is True, since=str(value.get("since") or ""),
                   pid=pid, created=None if created is None else float(created),
                   wants_in_since=str(wants) if wants else None)

    def owned_by(self, pid: int, created: float | None) -> bool:
        return self.pid == pid and _same_start(self.created, created)


@dataclass(frozen=True)
class Seat:
    """One running command job as the count reads it: `mark` is its live mark only."""

    key: str
    apart: bool = False
    mark: Mark | None = None
    job_id: str = ""


@dataclass(frozen=True)
class Counts:
    """The count read from the queue's running command jobs.

    `out_keys` and `apart_keys` are the request ids of the jobs out of the count and of
    the watchers counted apart."""

    running: int
    in_count: int
    commands_max: int
    counted_waiting: int
    out: int
    run_waits_max: int
    wanting_in: int
    watchers: int
    watchers_max: int
    out_keys: tuple[str, ...] = ()
    apart_keys: tuple[str, ...] = ()

    @property
    def full(self) -> bool:
        return self.in_count >= self.commands_max

    def as_json(self) -> dict[str, int]:
        return {"in_count": self.in_count, "commands_max": self.commands_max,
                "counted_waiting": self.counted_waiting, "out": self.out,
                "run_waits_max": self.run_waits_max, "wanting_in": self.wanting_in,
                "watchers": self.watchers, "watchers_max": self.watchers_max}


@dataclass(frozen=True)
class CountAnswer:
    """What one of the three writes answers: its `outcome`, the words the caller prints
    (empty when there is nothing to print) and the counts it read."""

    outcome: str
    words: str = ""
    counts: Counts | None = None

    def as_json(self) -> dict[str, Any]:
        return {"outcome": self.outcome, "words": self.words,
                "counts": None if self.counts is None else self.counts.as_json()}


_KEEP: Any = object()


@dataclass(frozen=True)
class Decision:
    """A write's decision: the asker's new mark (`_KEEP` to leave it as it is, None to
    remove it), the job whose counted mark goes out of the count in its place, the
    events to add and the answer."""

    outcome: str
    mark: Any = _KEEP
    swap: str | None = None
    events: tuple[tuple[str, dict[str, Any]], ...] = ()
    swap_events: tuple[tuple[str, dict[str, Any]], ...] = ()
    words: str = ""

    @property
    def writes(self) -> bool:
        return self.mark is not _KEEP or self.swap is not None


# -- the count ----------------------------------------------------------------------------


def caps(settings: Mapping[str, Any]) -> Caps:
    """The caps from the launcher's settings, each read into its bounds."""
    from . import tick

    return Caps(
        commands_max=_clamp(_get(settings, "queue.commands_max"), tick.COMMANDS_MAX,
                            tick.COMMANDS_MAX_DEFAULT),
        run_waits_max=_clamp(_get(settings, "queue.run_waits_max"), RUN_WAITS_MAX, 0),
        watchers_max=_clamp(_get(settings, "queue.watchers_max"), WATCHERS_MAX, 0))


def tally(seats: Iterable[Seat], found_caps: Caps) -> Counts:
    """The counts of `seats` under `found_caps`. Pure."""
    seats = list(seats)
    apart = [s for s in seats if s.apart]
    out = [s for s in seats if not s.apart and s.mark is not None and not s.mark.counted]
    counted = [s for s in seats if not s.apart and s.mark is not None and s.mark.counted]
    return Counts(
        running=len(seats), in_count=len(seats) - len(apart) - len(out),
        commands_max=found_caps.commands_max, counted_waiting=len(counted), out=len(out),
        run_waits_max=found_caps.run_waits_max,
        wanting_in=sum(1 for s in out if s.mark is not None and s.mark.wants_in_since),
        watchers=len(apart), watchers_max=found_caps.watchers_max,
        out_keys=tuple(s.key for s in out), apart_keys=tuple(s.key for s in apart))


def seat_of(job: queue_store.Job, *,
            is_alive: Callable[[Mark], bool] | None = None) -> Seat:
    """One running command job's seat: its mark only while the process it names lives."""
    mark = Mark.from_json(job.settings.get(COUNT_WAIT))
    if mark is not None and not (is_alive or mark_alive)(mark):
        mark = None
    return Seat(key=job.request_id or f"seq:{job.seq}",
                apart=job.settings.get(COUNT_APART) is True, mark=mark, job_id=job.job_id)


def seats(conn, *, is_alive: Callable[[Mark], bool] | None = None) -> list[Seat]:
    return [seat_of(job, is_alive=is_alive) for job in _running(conn)]


def counts(conn, found_caps: Caps, *,
           is_alive: Callable[[Mark], bool] | None = None) -> Counts:
    """The counts read from the queue's jobs on `conn`."""
    return tally(seats(conn, is_alive=is_alive), found_caps)


def mark_alive(mark: Mark) -> bool:
    if mark.created is None:
        return False
    return proc.alive(proc.ProcId(mark.pid, mark.created))


# -- the pure decisions -------------------------------------------------------------------


def decide_leave(all_seats: Sequence[Seat], found_caps: Caps, key: str, *, pid: int,
                 created: float | None, waits_on: str, at: str) -> Decision:
    """`leave_count`'s decision for the job `key`, asked by the process (`pid`,
    `created`), which waits on `waits_on`."""
    seat = _seat(all_seats, key)
    if seat.apart:
        return Decision(WATCHER_OUTCOME)
    if seat.mark is not None and not seat.mark.owned_by(pid, created):
        return Decision(COUNTED, words="another wait in this job holds the job's mark; this "
                                       "one waits in the queue's command count")
    if seat.mark is not None:
        mark = seat.mark
        if mark.wants_in_since is not None:
            return Decision(COUNTED if mark.counted else OUT,
                            mark=replace(mark, wants_in_since=None))
        return Decision(COUNTED if mark.counted else OUT)
    found = tally(all_seats, found_caps)
    if found_caps.run_waits_max == 0 and not any(s.mark for s in all_seats):
        return Decision(OFF)
    if found.out < found_caps.run_waits_max:
        text = (f"waits for {waits_on} outside the queue's command count "
                f"({found.out + 1} of {found_caps.run_waits_max} waiting runs)")
        return Decision(OUT, mark=Mark(waits_on, counted=False, since=at, pid=pid, created=created),
                        events=(("left-count", {"waits_on": waits_on, "pid": pid,
                                                "text": text}),),
                        words=text)
    text = (f"the queue's waiting runs outside the count are full ({found.out} of "
            f"{found_caps.run_waits_max}); this job stays in the command count while it "
            f"waits for {waits_on}")
    return Decision(COUNTED, mark=Mark(waits_on, counted=True, since=at, pid=pid, created=created),
                    events=(("stayed-counted", {"run_waits": found.out,
                                                "run_waits_max": found_caps.run_waits_max,
                                                "text": text}),),
                    words=text)


def decide_rejoin(all_seats: Sequence[Seat], found_caps: Caps, key: str, *, pid: int,
                  created: float | None, holding: bool, at: str) -> Decision:
    """`rejoin_count`'s decision for the job `key`: `holding` when the asker holds a
    place it can run in, not only an offer of one."""
    seat = _seat(all_seats, key)
    mark = seat.mark
    if mark is None or not mark.owned_by(pid, created):
        return Decision(REJOINED)
    waited_s = _seconds(mark.since, at)
    if mark.counted:
        text = f"ends its wait after {waited_s} s, in the queue's command count throughout"
        return Decision(REJOINED, mark=None, events=(("rejoined-count", {
            "waited_s": waited_s, "counted": True, "text": text}),), words=text)
    found = tally(all_seats, found_caps)
    mine = mark.wants_in_since or at
    ahead = [s for s in all_seats if s.key != key and s.mark is not None
             and not s.mark.counted and s.mark.wants_in_since
             and (s.mark.wants_in_since, s.key) < (mine, key)]
    counted = sorted((s for s in all_seats if not s.apart and s.mark is not None
                      and s.mark.counted), key=lambda s: (s.mark.since, s.key))
    if not ahead and (not found.full or counted):
        swap = counted[0] if found.full else None
        detail: dict[str, Any] = {"waited_s": waited_s}
        if mark.wants_in_since:
            detail["wanted_s"] = _seconds(mark.wants_in_since, at)
        text = f"rejoined the queue's command count after {waited_s} s"
        swap_events: tuple[tuple[str, dict[str, Any]], ...] = ()
        if swap is not None:
            detail["swapped_with"] = swap.job_id or swap.key
            text += f", in place of {swap.job_id or swap.key}"
            swap_mark = swap.mark
            assert swap_mark is not None
            swap_events = (("left-count", {
                "waits_on": swap_mark.waits_on, "pid": swap_mark.pid,
                "swapped_with": seat.job_id or key,
                "text": f"goes out of the queue's command count in place of "
                        f"{seat.job_id or key}, which holds its place"}),)
        detail["text"] = text
        return Decision(REJOINED, mark=None, swap=None if swap is None else swap.key,
                        events=(("rejoined-count", detail),), swap_events=swap_events,
                        words=text)
    running = f"{found.in_count} of {found_caps.commands_max} running"
    if holding:
        words = f"has its place; waits to rejoin the queue's command count ({running})"
        if mark.wants_in_since is None:
            return Decision(WAIT, mark=replace(mark, wants_in_since=at), words=words)
        return Decision(WAIT, words=words)
    words = f"the queue's command count is full ({running})"
    if mark.wants_in_since is not None:
        return Decision(WAIT, mark=replace(mark, wants_in_since=None), words=words)
    return Decision(WAIT, words=words)


def decide_end(all_seats: Sequence[Seat], key: str, *, pid: int, created: float | None,
               at: str) -> Decision:
    """`end_count_wait`'s decision for the job `key`."""
    mark = _seat(all_seats, key).mark
    if mark is None or not mark.owned_by(pid, created):
        return Decision(ENDED)
    waited_s = _seconds(mark.since, at)
    detail: dict[str, Any] = {"waited_s": waited_s}
    if mark.counted:
        detail["counted"] = True
        detail["text"] = f"its wait ended after {waited_s} s, in the command count throughout"
    else:
        detail["forced"] = True
        detail["text"] = (f"its wait ended after {waited_s} s without its work; back in "
                          "the command count")
    return Decision(ENDED, mark=None, events=(("rejoined-count", detail),))


def decide_admit(all_seats: Sequence[Seat], found_caps: Caps, *,
                 watcher: bool) -> tuple[str | None, bool]:
    """A first write's decision: the reason it waits (None when it starts) and whether
    the job is counted apart."""
    found = tally(all_seats, found_caps)
    if watcher and found_caps.watchers_max > 0:
        if found.watchers >= found_caps.watchers_max:
            return WATCHERS_FULL, True
        return None, True
    if found.full or found.wanting_in:
        return COMMANDS_FULL, False
    return None, False


# -- the writes ---------------------------------------------------------------------------


def admit(found_caps: Caps, *, watcher: bool,
          is_alive: Callable[[Mark], bool] | None = None
          ) -> Callable[[Any, queue_store.Job], dict[str, Any]]:
    """The `admit` a command job's first write (`queue_store.update`) runs in its
    transaction: it raises `NotAdmitted` when the job's count is full, and otherwise sets
    `count_apart` and drops any `count_wait` left from an earlier run."""

    def admitting(conn, job: queue_store.Job) -> dict[str, Any]:
        others = [s for s in seats(conn, is_alive=is_alive)
                  if s.key != (job.request_id or f"seq:{job.seq}")]
        code, apart = decide_admit(others, found_caps, watcher=watcher)
        if code is not None:
            raise NotAdmitted(code)
        return {COUNT_APART: apart, COUNT_WAIT: None}

    return admitting


def leave_count(request_id: str, *, pid: int, created: float | None, waits_on: str,
                env: Mapping[str, str] | None = None,
                settings: Mapping[str, Any] | None = None) -> CountAnswer:
    """Interface 8: the run `request_id` waits on `waits_on` before its work."""
    return _write(request_id, pid, created, env, settings,
                  lambda all_seats, found_caps, key, at: decide_leave(
                      all_seats, found_caps, key, pid=pid, created=created,
                      waits_on=waits_on, at=at))


def rejoin_count(request_id: str, *, pid: int, created: float | None, holding: bool,
                 env: Mapping[str, str] | None = None,
                 settings: Mapping[str, Any] | None = None) -> CountAnswer:
    """Interface 8: the run `request_id` can start its work; `holding` when it holds
    the place it runs in."""
    return _write(request_id, pid, created, env, settings,
                  lambda all_seats, found_caps, key, at: decide_rejoin(
                      all_seats, found_caps, key, pid=pid, created=created,
                      holding=holding, at=at))


def end_count_wait(request_id: str, *, pid: int, created: float | None,
                   env: Mapping[str, str] | None = None,
                   settings: Mapping[str, Any] | None = None) -> CountAnswer:
    """Interface 8: the run `request_id`'s wait ended, whether or not its work ran."""
    return _write(request_id, pid, created, env, settings,
                  lambda all_seats, found_caps, key, at: decide_end(
                      all_seats, key, pid=pid, created=created, at=at))


def sweep_marks(conn, *, is_alive: Callable[[Mark], bool] | None = None) -> list[str]:
    """Remove every running command job's mark whose process is gone; one line each."""
    check = is_alive or mark_alive
    lines: list[str] = []
    for job in _running(conn):
        mark = Mark.from_json(job.settings.get(COUNT_WAIT))
        if COUNT_WAIT not in job.settings or (mark is not None and check(mark)):
            continue
        detail: dict[str, Any] = {"why": "its waiting process ended",
                                  "text": "its waiting process ended; back in the command "
                                          "count"}
        if mark is not None:
            detail["waited_s"] = _seconds(mark.since, store.now())
            detail["counted" if mark.counted else "forced"] = True
        done = queue_store.update(conn, job.seq, expect=_RUNNING, counting={COUNT_WAIT: None},
                                  events=[queue_store.NewEvent("rejoined-count", detail)])
        if done is not None:
            lines.append(f"{job.job_id}: its waiting process ended; back in the command count")
    return lines


def _write(request_id: str, pid: int, created: float | None,
           env: Mapping[str, str] | None, settings: Mapping[str, Any] | None,
           decide: Callable[[list[Seat], Caps, str, str], Decision]) -> CountAnswer:
    if settings is None:
        from . import settings as launcher_settings

        try:
            settings = launcher_settings.current()
        except Exception:  # noqa: BLE001 -- unreadable settings: the shipped defaults
            settings = {}
    found_caps = caps(settings)
    if not request_id:
        return CountAnswer(NOT_QUEUED)
    try:
        conn = store.connect(env=env, create=False)
    except store.Busy:
        return CountAnswer(BUSY)
    except Exception:  # noqa: BLE001 -- no launch log: no queued job to answer for
        return CountAnswer(NOT_QUEUED)
    try:
        with store._writing(conn):
            job = _own_job(conn, request_id)
            if job is None or not _descends(conn, request_id, pid, created):
                return CountAnswer(NOT_QUEUED)
            all_seats = seats(conn)
            key = job.request_id or ""
            decision = decide(all_seats, found_caps, key, store.now())
            if decision.writes:
                _apply(conn, job, all_seats, decision)
            return CountAnswer(decision.outcome, decision.words,
                               counts(conn, found_caps))
    except store.Busy:
        return CountAnswer(BUSY)
    finally:
        conn.close()


def _apply(conn, job: queue_store.Job, all_seats: Sequence[Seat],
           decision: Decision) -> None:
    if decision.mark is not _KEEP:
        value = None if decision.mark is None else decision.mark.as_json()
        queue_store.update(conn, job.seq, expect=_RUNNING, counting={COUNT_WAIT: value},
                           events=[queue_store.NewEvent(kind, detail)
                                   for kind, detail in decision.events])
    if decision.swap is not None:
        other = next(j for j in _running(conn) if j.request_id == decision.swap)
        swap_seat = _seat(all_seats, decision.swap)
        assert swap_seat.mark is not None
        queue_store.update(conn, other.seq, expect=_RUNNING,
                           counting={COUNT_WAIT: replace(swap_seat.mark,
                                                         counted=False).as_json()},
                           events=[queue_store.NewEvent(kind, detail)
                                   for kind, detail in decision.swap_events])


def _own_job(conn, request_id: str) -> queue_store.Job | None:
    """The running command job whose newest run is `request_id`."""
    for job in _running(conn):
        if job.request_id == request_id and (job.last_run or {}).get(
                "request_id") == request_id:
            return job
    return None


def _descends(conn, request_id: str, pid: int, created: float | None) -> bool:
    """Whether the process (`pid`, `created`) is the run's root or descends from it,
    each parent on the walk started no later than the process it was read from."""
    row = store.get(conn, request_id)
    if row is None or not row.pid or row.pid_started is None or created is None:
        return False
    here = proc.identity(pid)
    if here is None or not _same_start(here.started, created):
        return False
    for _ in range(DESCENT_MAX + 1):
        if here.pid == row.pid and _same_start(here.started, row.pid_started):
            return True
        parent_pid = proc.parent(here.pid)
        if not parent_pid:
            return False
        parent = proc.identity(parent_pid)
        if parent is None or parent.started > here.started + START_SLACK_S:
            return False
        here = parent
    return False


def _running(conn) -> list[queue_store.Job]:
    return [job for job in queue_store.jobs(conn, _RUNNING) if job.is_command]


def _seat(all_seats: Sequence[Seat], key: str) -> Seat:
    for seat in all_seats:
        if seat.key == key:
            return seat
    return Seat(key=key)


def _same_start(one: float | None, other: float | None) -> bool:
    return one is not None and other is not None and abs(one - other) <= START_SLACK_S


def _seconds(since: str, at: str) -> int:
    try:
        return max(0, int((store.parse_time(at) - store.parse_time(since)).total_seconds()))
    except (TypeError, ValueError):
        return 0


def _clamp(value: object, bounds: tuple[int, int], default: int) -> int:
    if value is None:
        return default
    try:
        number = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    return max(bounds[0], min(bounds[1], number))


def _get(found: Mapping[str, Any], key: str) -> Any:
    try:
        return found[key]
    except (KeyError, TypeError):
        return None


# -- the words ----------------------------------------------------------------------------


def words(job: queue_store.Job, *, is_alive: Callable[[Mark], bool] | None = None) -> str | None:
    """What `queue list`, `queue show` and the page say of a command job's count; None
    for an agent job, and for a command job not running that is no watcher."""
    if not job.is_command:
        return None
    watcher = job.settings.get(WATCHER) is True
    placeless = watcher and not job.settings.get("one_per")
    tail = "; holds no folder" if placeless else ""
    if job.state not in _RUNNING:
        return ("a watcher" + tail) if watcher else None
    seat = seat_of(job, is_alive=is_alive)
    if seat.apart:
        return "a watcher, counted apart (queue.watchers_max)" + tail
    mark = seat.mark
    if mark is not None and not mark.counted and mark.wants_in_since:
        said = ("outside the command count: holds its place, waits to rejoin since "
                f"{_moment(mark.wants_in_since)}")
    elif mark is not None and not mark.counted:
        said = (f"outside the command count: waits for {mark.waits_on} since "
                f"{_moment(mark.since)} (pid {mark.pid})")
    elif mark is not None:
        said = (f"in the command count: waits for {mark.waits_on} since "
                f"{_moment(mark.since)}; waiting runs were full")
    elif watcher:
        said = "a watcher, counted as a command (queue.watchers_max was 0 when it started)"
    else:
        said = IN_COUNT
    return said + tail


def header(found: Counts) -> str:
    """`queue list`'s count of running jobs, leaving out a part whose cap is 0 and which
    counts nothing."""
    parts = [f"{found.in_count} of {found.commands_max} in the command count"
             + (f" ({found.counted_waiting} waiting)" if found.counted_waiting else "")]
    if found.run_waits_max or found.out:
        parts.append(f"{found.out} of {found.run_waits_max} waiting runs outside it")
    if found.watchers_max or found.watchers:
        parts.append(f"{found.watchers} of {found.watchers_max} watchers")
    return ", ".join(parts)


def _moment(stamp: str) -> str:
    try:
        return times.moment(stamp, show_seconds=True)
    except (TypeError, ValueError):
        return stamp


def run_env(request_id: str, env: Mapping[str, str] | None = None) -> dict[str, str]:
    """A command child's environment: `env` (else this process's) with the queue-run
    stamp set to `request_id`, replacing any inherited value, and no tracker stamp."""
    source = os.environ if env is None else env
    norm = str.upper if os.name == "nt" else str
    out = {key: value for key, value in source.items()
           if norm(key) != catalog.TRACKER_ACCESS_ENV}
    out[QUEUE_RUN_ENV] = request_id
    return out


__all__ = [
    # keep-sorted start
    "BUSY",
    "COMMANDS_FULL",
    "COUNTED",
    "Caps",
    "CountAnswer",
    "Counts",
    "DESCENT_MAX",
    "Decision",
    "ENDED",
    "IN_COUNT",
    "Mark",
    "NOT_QUEUED",
    "NotAdmitted",
    "OFF",
    "OUT",
    "QUEUE_RUN_ENV",
    "REJOINED",
    "RUN_WAITS_MAX",
    "Seat",
    "WAIT",
    "WATCHER",
    "WATCHERS_FULL",
    "WATCHERS_MAX",
    "WATCHER_OUTCOME",
    "admit",
    "caps",
    "counts",
    "decide_admit",
    "decide_end",
    "decide_leave",
    "decide_rejoin",
    "end_count_wait",
    "header",
    "leave_count",
    "mark_alive",
    "rejoin_count",
    "run_env",
    "seat_of",
    "seats",
    "sweep_marks",
    "tally",
    "words",
    # keep-sorted end
]
