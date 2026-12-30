"""The run queue's store: queued jobs and their events, two tables of the launch log.

`queue_jobs` holds one row per job: its id, who added it, its work, its harnesses (the
list comma-joined in the job's order, `any`, or `command` for a command job), chain,
notify name and folder, its state, the brief text copied at add, the rest of its settings
as JSON (`settings`), and its runs (`runs`, one mapping per run, oldest first: the run's
number, the request id minted for it before its launch, its rotation entry, the branch
and HEAD it started on, its waiter and its end; its hand-off file is not stored, it is
`queue/<job id>/<run number>.md` beside the launch log). `seq` orders the jobs
as they were added. `walk_order` sorts the continuing and waiting jobs together by
`walk_key`: the urgency level each stands at (its order, then its rank within the level,
higher first; given beside the jobs, read from rounds by the caller, every job at the
same level without them), then continuing before waiting, then the `urgent` settings key,
set at add, ahead of the jobs of the same level, rank and group that have none, then the
`first_rank` settings key before those in added order, then `seq`. Only
`write_first_ranks` writes or removes that key. `update` keeps the
stored value through every other settings write, as it keeps a running command job's
`count_wait` and `count_apart`, which only `counting` writes. A job id is held by at most one job not
yet ended, compared without case; an ended job's id may be taken again.
`shared_order` merges the walk's order project by project, so each lane's places are
shared between projects (`share`), and `positions` numbers the walked jobs in it.

A job's states: `waiting`, `held` (by hand, or put aside by the tick, its reason
`put aside: <words>`), `launching` (its request id stored, its
launch not yet known to have started), `running`, `continuing` (waiting again to go on),
and the end states `done`, `failed` and `removed`. `reason` says why a job is held or how
it ended.

`queue_events` holds what happened to a job, newest last: an add, a hold reason the pick
gave it, a launch, an end, a notice. A notice is an event of kind `notice` whose detail
names who it is to (a list of names) and its text; it is kept once by its `once_key`.
Its `told` holds, as JSON, how it was told: the teller's key and its state as last read
(`trying`, `sent`, `incomplete`, `nobody`), or `not-sent` with why. A notice not yet told
has none. A send the teller ended without a post is its own `notice-refused` event.
An `allow-notice` event has no job. Its detail holds either a keyed reply or the
message whose reply mark is to be removed. The tick handles these before job notices.

`queue_bases` is the fork-base registry: one row per base build, keyed by rotation entry,
work, the repository's canonical Git common directory, the table's model (empty when the
table names none) and `base_file`, the SHA-256 of the base brief file its jobs name (empty
for a table's own base), with the generation it was built for (the configured ref's commit,
empty for a named base, the inputs' digest and the resolved rows' digest), the cause of the
build (`first`, `expiry`, `generation`, `retry`), its state
(`building` until its base job ends, then `ready` or `failed`, with why; a ready build
later `expired`, or a building one `displaced`, also when no entry accepts its waiting
base job any more), and its base job, launch and session.
`queue_base_demand` keeps, per key, that a job sent fresh asked for a base (`Demand`).
`add_base` adds a base job and its registry row and clears the key's demand in one
transaction; `displace` ends a building base for an ordinary job in one.
`check_decision` reads whether a stage's check follows an ended job that owes the reading
(`CHECK_OWED`) and writes its decision, the job it adds, the tip's key and their notices
in one, or, for a reading that failed to read, the try it counts.
`add` may take a decision that reads every job not ended and changes jobs beside the new
one in the same transaction. The fix-job guard uses it to refuse a second fixer or replace
one with its hand-off without a race between the check and insert. `replace` gives a job
a new brief and settings in its own row the same way: its decision reads every other job
not ended, and the row is written only while its state, brief, settings and runs are
still those that were checked (a rank from `write_first_ranks` aside, which it keeps).

`levels_unread` writes, once per cause, that the levels of some jobs can't be read, and
the notice telling the queue's owner.

Every write is one transaction. `sweep` deletes ended jobs and their events older than
`queue.keep_days` only after every notice obligation is resolved, and base builds that
ended before then, except those of a generation whose builds failed `LATCH_FAILURES`
times in a row, so a latched generation stays latched; a job bound by another's `after`
reads, once swept, as the end it was swept with, kept on the binding.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from moxi import exit as codes
from moxi import store as core_store
from moxi import times

from . import store

#: Every state, waiting ones first, then those of a job with a run, then the ends.
STATES = ("waiting", "held", "launching", "running", "continuing", "done", "failed",
          "removed")
#: A job's end states.
ENDED = ("done", "failed", "removed")
#: The states of a job not ended.
OPEN = tuple(state for state in STATES if state not in ENDED)
#: The states of a job that holds its folder: from its launch until it ends.
HOLDING = ("launching", "running", "continuing")
#: The states of a job the pick walks.
PICKABLE = ("waiting", "continuing")
#: The settings key holding the rank `queue first` gives a job: an int, a lower one walked
#: first; absent for a job in added order. Only `write_first_ranks` sets or removes it.
FIRST_RANK = "first_rank"
#: The settings keys of a job the queue re-queued (`requeue.py`): how many times, counting
#: only causes that count, and the earliest time it may run again (UTC). A job with no
#: `requeues` was re-queued 0 times.
REQUEUES = "requeues"
REQUEUE_AT = "requeue_at"
#: The key a re-queued run's end records its cause under (`requeue.py`).
RUN_MARK = "requeued"
#: The mark of a run that ended at its launch before its harness started, so it began no
#: agent session: true where set, and absent on every other run and on rows written
#: before the mark existed.
NEVER_STARTED = "never_started"
#: A running command job's run-wait mark and its counted-apart flag (`counting`).
COUNT_APART = "count_apart"
COUNT_WAIT = "count_wait"
COUNT_KEYS = (COUNT_APART, COUNT_WAIT)
#: The settings an update keeps from the row it reads, whatever settings it is given.
KEPT = (FIRST_RANK, *COUNT_KEYS)
#: The settings key that marks a job urgent (`queue add --urgent`): true, or absent.
URGENT = "urgent"
#: The settings key of the step a job faults at pass after pass (the tick's
#: `_Tick._keep_faults`): the step, the passes in a row it faulted there (`passes`),
#: since when (`since`, UTC), the last fault's words, and whether another job went
#: through that step in a pass of the streak (`others_through`). A pass that takes the
#: job through the step, `queue release` and an `--again` copy each leave it behind.
FAULTS = "faults"
#: The reason of a job the tick put aside starts with it: `put aside: <words>`.
PUT_ASIDE = "put aside"

#: The failed builds in a row that latch a fork base's generation.
LATCH_FAILURES = 3

#: A fork base's key: its rotation entry, work, the repository's canonical Git common
#: directory, the table's model (empty when absent), and the SHA-256 of the base brief
#: file its jobs name (empty for a table's own base).
BaseKey = tuple[str, str, str, str, str]

_COLUMNS = ("seq", "job_id", "created_at", "actor", "work", "harness", "chain", "notify",
            "cwd", "state", "reason", "brief", "settings_json", "runs_json", "entry",
            "request_id", "place", "updated_at", "ended_at")
_SELECT = "SELECT " + ", ".join(_COLUMNS) + " FROM queue_jobs"


class IdInUse(core_store.StoreError):
    """A job not yet ended holds the id."""

    code = "id-in-use"
    exit_code = codes.REFUSED

    def __init__(self, job_id: str) -> None:
        super().__init__(f"job {job_id} is queued and not yet ended; give another --id")
        self.job_id = job_id
        self.problem = f"job {job_id} is queued and not yet ended"
        self.hint = "give another --id"


class FirstRefused(core_store.StoreError):
    """A request to change jobs' walk order that writes nothing."""

    def __init__(self, code: str, problem: str, hint: str, *,
                 exit_code: int = codes.REFUSED) -> None:
        self.code = code
        self.problem = problem
        self.hint = hint
        self.exit_code = exit_code
        super().__init__(f"{problem}; {hint}")


@dataclass(frozen=True)
class Job:
    """One `queue_jobs` row."""

    seq: int
    job_id: str
    created_at: str
    actor: str
    work: str
    harness: str
    chain: str
    notify: str | None
    cwd: str
    state: str
    reason: str | None
    brief: str
    settings: Mapping[str, Any]
    runs: Sequence[Mapping[str, Any]]
    entry: str | None
    request_id: str | None
    place: str | None
    updated_at: str
    ended_at: str | None

    @property
    def ended(self) -> bool:
        return self.state in ENDED

    @property
    def urgent(self) -> bool:
        return self.settings.get(URGENT) is True

    @property
    def first_rank(self) -> int | None:
        rank = self.settings.get(FIRST_RANK)
        return rank if isinstance(rank, int) and not isinstance(rank, bool) else None

    @property
    def harnesses(self) -> list[str] | None:
        """The harnesses the job may run on, in its order; None for `any`. Read from its
        settings, else from the `harness` column (the list comma-joined, or `any`)."""
        held = self.settings.get("harness")
        if isinstance(held, list):
            return [str(h) for h in held] or None
        text = held if isinstance(held, str) and held else self.harness
        names = [n.strip() for n in str(text or "").split(",") if n.strip()]
        return None if names in ([], ["any"]) else names

    @property
    def is_command(self) -> bool:
        """Whether this is a command job, including one written by this version and read
        by a later one from its store column."""
        return self.harness == "command" and isinstance(self.settings.get("argv"), list)

    @property
    def command(self) -> list[str]:
        """The command job's argv, or an empty list for an agent job or malformed row."""
        held = self.settings.get("argv")
        if not self.is_command or not all(isinstance(word, str) for word in held):
            return []
        return list(held)

    @property
    def last_run(self) -> Mapping[str, Any] | None:
        return self.runs[-1] if self.runs else None

    def as_json(self) -> dict[str, Any]:
        out = {name: getattr(self, name) for name in _COLUMNS
               if name not in ("settings_json", "runs_json")}
        out["settings"] = dict(self.settings)
        out["runs"] = [dict(run) for run in self.runs]
        return out


@dataclass(frozen=True)
class QueueEvent:
    """One `queue_events` row."""

    id: int
    at: str
    job_seq: int | None
    job_id: str | None
    kind: str
    detail: Mapping[str, Any] = field(default_factory=dict)
    once_key: str | None = None
    told: Mapping[str, Any] | None = None
    step_key: tuple[str, ...] | None = None

    def as_json(self) -> dict[str, Any]:
        return {"id": self.id, "at": self.at, "job_seq": self.job_seq,
                "job_id": self.job_id, "kind": self.kind, "detail": dict(self.detail),
                "once_key": self.once_key,
                "told": dict(self.told) if self.told is not None else None,
                "step_key": list(self.step_key) if self.step_key is not None else None}


def _job(values: Sequence[Any] | None) -> Job | None:
    if values is None:
        return None
    row = dict(zip(_COLUMNS, values))
    row["settings"] = json.loads(row.pop("settings_json"))
    row["runs"] = json.loads(row.pop("runs_json"))
    return Job(**row)


def _event(values: Sequence[Any]) -> QueueEvent:
    id_, at, seq, job_id, kind, detail, once_key, told, step_key = values
    return QueueEvent(id_, at, seq, job_id, kind, json.loads(detail), once_key,
                      json.loads(told) if told else None,
                      tuple(json.loads(step_key)) if step_key else None)


_EVENT_SELECT = ("SELECT id, at, job_seq, job_id, kind, detail_json, once_key, told, "
                 "step_key FROM queue_events")


@dataclass(frozen=True)
class Base:
    """One `queue_bases` row: one base build."""

    id: int
    entry: str
    work: str
    common_dir: str
    model: str
    generation: str
    oid: str
    inputs_digest: str
    rows_digest: str
    cause: str
    state: str
    why: str | None
    job_seq: int | None
    job_id: str | None
    request_id: str | None
    session_id: str | None
    started_at: str
    ended_at: str | None
    base_file: str = ""

    @property
    def key(self) -> BaseKey:
        return (self.entry, self.work, self.common_dir, self.model, self.base_file)

    def as_json(self) -> dict[str, Any]:
        return dict(self.__dict__)


_BASE_COLUMNS = ("id", "entry", "work", "common_dir", "model", "generation", "oid",
                 "inputs_digest", "rows_digest", "cause", "state", "why", "job_seq",
                 "job_id", "request_id", "session_id", "started_at", "ended_at",
                 "base_file")
_BASE_SELECT = "SELECT " + ", ".join(_BASE_COLUMNS) + " FROM queue_bases"


def _base(values: Sequence[Any] | None) -> Base | None:
    return None if values is None else Base(*values)


@dataclass(frozen=True)
class Demand:
    """One `queue_base_demand` row: a job sent fresh asked for a base of `key`."""

    entry: str
    work: str
    common_dir: str
    model: str
    base_file: str
    cause: str
    job_id: str | None
    notify: str | None
    at: str

    @property
    def key(self) -> BaseKey:
        return (self.entry, self.work, self.common_dir, self.model, self.base_file)


_DEMAND_SELECT = ("SELECT entry, work, common_dir, model, base_file, cause, job_id, "
                  "notify, at FROM queue_base_demand")


# -- reading ----------------------------------------------------------------------------


def bases(conn: sqlite3.Connection, key: BaseKey) -> list[Base]:
    """The base builds of `key`, newest first."""
    return [_base(v) for v in conn.execute(
        _BASE_SELECT + " WHERE entry = ? AND work = ? AND common_dir = ? AND model = ? "
        "AND base_file = ? ORDER BY id DESC", key)]


def table_bases(conn: sqlite3.Connection, key: BaseKey) -> list[Base]:
    """Every base build of the fork-base table `key` belongs to (entry, work, common
    directory, model), its own and those its jobs name, newest first."""
    return [_base(v) for v in conn.execute(
        _BASE_SELECT + " WHERE entry = ? AND work = ? AND common_dir = ? AND model = ? "
        "ORDER BY id DESC", key[:4])]


def building(conn: sqlite3.Connection) -> list[Base]:
    """Every base build whose base job has not been read as ended, oldest first."""
    return [_base(v) for v in conn.execute(
        _BASE_SELECT + " WHERE state = 'building' ORDER BY id")]


def get_base(conn: sqlite3.Connection, base_id: int) -> Base | None:
    return _base(conn.execute(_BASE_SELECT + " WHERE id = ?", (base_id,)).fetchone())


def fork_requests(conn: sqlite3.Connection, base_id: int) -> list[str]:
    """The launch request ids of every queue run that forked base build `base_id` (its
    `fork_base` names the build), oldest job and run first."""
    return [str(v) for (v,) in conn.execute(
        "SELECT json_extract(r.value, '$.request_id') FROM queue_jobs j, "
        "json_each(j.runs_json) r WHERE j.runs_json LIKE '%\"fork_base\"%' "
        "AND json_extract(r.value, '$.fork_base.base') = ? ORDER BY j.seq, r.key",
        (base_id,)) if v]


def demands(conn: sqlite3.Connection) -> list[Demand]:
    """Every key a base is asked for, oldest ask first."""
    return [Demand(*v) for v in conn.execute(
        _DEMAND_SELECT + " ORDER BY at, entry, work, common_dir, model, base_file")]


def demand(conn: sqlite3.Connection, key: BaseKey, cause: str, *,
           job: Job | None = None, at: str | None = None) -> None:
    """Record that a base of `key` is asked for, for `cause`, by `job`: one row per key,
    keeping the first ask's job, notify name and time, and the latest cause."""
    with store._writing(conn):
        _demand(conn, key, cause, job.job_id if job else None, job.notify if job else None,
                at or store.now())


def _demand(conn: sqlite3.Connection, key: BaseKey, cause: str,
            job_id: str | None, notify: str | None, at: str) -> None:
    conn.execute("INSERT INTO queue_base_demand (entry, work, common_dir, model, "
                 "base_file, cause, job_id, notify, at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) "
                 "ON CONFLICT (entry, work, common_dir, model, base_file) "
                 "DO UPDATE SET cause = excluded.cause",
                 (*key, cause, job_id, notify, at))


def drop_demand(conn: sqlite3.Connection, key: BaseKey) -> None:
    with store._writing(conn):
        _clear_demand(conn, key)


def _clear_demand(conn: sqlite3.Connection, key: BaseKey) -> None:
    conn.execute("DELETE FROM queue_base_demand WHERE entry = ? AND work = ? "
                 "AND common_dir = ? AND model = ? AND base_file = ?", key)


def failures_in_a_row(found: Sequence[Base], generation: str) -> list[Base]:
    """The failed builds of `generation` counted back from the newest of `found` (newest
    first) until a build that did not fail; builds of other generations, and displaced
    builds, which never ended, are skipped."""
    out: list[Base] = []
    for base in found:
        if base.generation != generation or base.state == "displaced":
            continue
        if base.state != "failed":
            break
        out.append(base)
    return out


def get(conn: sqlite3.Connection, seq: int) -> Job | None:
    return _job(conn.execute(_SELECT + " WHERE seq = ?", (seq,)).fetchone())


def find(conn: sqlite3.Connection, job_id: str) -> Job | None:
    """The job holding `job_id`: the one not yet ended, else the newest ended one."""
    return _job(conn.execute(
        _SELECT + " WHERE job_id = ? ORDER BY (state IN ('done','failed','removed')), "
        "seq DESC LIMIT 1", (job_id,)).fetchone())


def of_request(conn: sqlite3.Connection, request_id: str) -> Job | None:
    """The job whose current or any earlier run was launched with `request_id`."""
    job = _job(conn.execute(_SELECT + " WHERE request_id = ? ORDER BY seq DESC LIMIT 1",
                            (request_id,)).fetchone())
    if job is not None:
        return job
    like = f'%"request_id":"{request_id}"%'
    return _job(conn.execute(_SELECT + " WHERE runs_json LIKE ? ORDER BY seq DESC LIMIT 1",
                             (like,)).fetchone())


def jobs(conn: sqlite3.Connection, states: Iterable[str] | None = None) -> list[Job]:
    """Jobs in the order added, only those in `states` when given."""
    if states is None:
        return [_job(v) for v in conn.execute(_SELECT + " ORDER BY seq")]
    states = tuple(states)
    marks = ", ".join("?" * len(states))
    return [_job(v) for v in conn.execute(
        _SELECT + f" WHERE state IN ({marks}) ORDER BY seq", states)]


def last_ended(conn: sqlite3.Connection, limit: int) -> list[Job]:
    """The `limit` jobs that ended last: by `ended_at`, the newest first, one with none
    last, and those that ended at one moment in the order added."""
    marks = ", ".join("?" * len(ENDED))
    return [_job(v) for v in conn.execute(
        _SELECT + f" WHERE state IN ({marks}) ORDER BY COALESCE(ended_at, '') DESC, seq "
        "LIMIT ?", (*ENDED, int(limit)))]


def stage_jobs(conn: sqlite3.Connection, ended_since: str) -> list[dict[str, Any]]:
    """Each open job, and each job that ended after `ended_since`, in added order.

    The rows hold only the fields another module needs to tie a job to a round's work.
    A job not added for a round's step has None for `round`, `stage` and `step`. `reason`
    is the job's reason (None for none), and `requeues` how many times the queue has
    re-queued it, 0 for a job with none recorded. `requeued` says whether the job waits
    because the queue re-queued it (its last run's end bears `RUN_MARK`), whatever the
    cause, a cause not counted included; `requeue_at` is the earliest time such a job may
    run again, None for a job that doesn't wait re-queued or whose wait has no time.
    `run_ids` are the request ids of the job's agent runs, oldest first: the runs that
    began an agent session, or may have. A run marked `NEVER_STARTED`, one that ended at
    its launch before its harness started, is no agent run and is left out; a command
    job's runs start no agent session, and it has none. `brief_round` and `brief_stage` are the
    round and stage of rounds' fixed line in a brief of a job with no round step
    (`round_step.brief_round`), None for a job with a round step or no such line.
    """
    from . import round_step

    fields = ("job_id", "state", "work_dir", "round", "stage", "step", "ended_at",
              "reason", REQUEUES, REQUEUE_AT, RUN_MARK, "brief", "runs", "request_id",
              "is_command")
    rows = conn.execute(
        "SELECT job_id, state, cwd, "
        "json_extract(settings_json, '$.round_step.round'), "
        "json_extract(settings_json, '$.round_step.stage'), "
        "json_extract(settings_json, '$.round_step.step'), ended_at, reason, "
        f"json_extract(settings_json, '$.{REQUEUES}'), "
        f"json_extract(settings_json, '$.{REQUEUE_AT}'), "
        "CASE WHEN json_array_length(runs_json) > 0 THEN json_extract(runs_json, "
        f"'$[' || (json_array_length(runs_json) - 1) || '].end.{RUN_MARK}') END, "
        "CASE WHEN json_type(settings_json, '$.round_step') IS NULL THEN brief END, "
        "runs_json, request_id, "
        "harness = 'command' AND json_type(settings_json, '$.argv') = 'array' "
        "FROM queue_jobs WHERE state NOT IN ('done', 'failed', 'removed') "
        "OR ended_at > ? ORDER BY seq",
        (ended_since,),
    )
    found = [dict(zip(fields, row)) for row in rows]
    for one in found:
        count = one[REQUEUES]
        one[REQUEUES] = count if isinstance(count, int) else 0
        waits = one["state"] == "waiting" and bool(one.pop(RUN_MARK))
        at = one.pop(REQUEUE_AT)
        one["requeued"] = waits
        one[REQUEUE_AT] = at if waits and isinstance(at, str) and at else None
        runs, request_id = _runs_of(one.pop("runs")), one.pop("request_id")
        one["run_ids"] = [] if one.pop("is_command") else _run_ids(runs, request_id)
        fixed = round_step.brief_round(one.pop("brief") or "")
        one["brief_round"] = fixed.round if fixed is not None else None
        one["brief_stage"] = fixed.stage if fixed is not None else None
    return found


def _runs_of(text: str | None) -> list[Mapping[str, Any]]:
    """The run records a row's `runs_json` holds, each a mapping; none where it can't be
    read."""
    try:
        runs = json.loads(text or "[]")
    except ValueError:
        return []
    return [run for run in runs if isinstance(run, Mapping)] if isinstance(runs, list) \
        else []


def _run_ids(runs: Sequence[Mapping[str, Any]], request_id: str | None) -> list[str]:
    """Each run's request id once, oldest first, but for a run marked `NEVER_STARTED`;
    the row's own `request_id`, its newest launch, stands for a newest run that records
    none."""
    ids: list[str] = []
    for n, run in enumerate(runs):
        if run.get(NEVER_STARTED) is True:
            continue
        ident = run.get("request_id") or (request_id if n == len(runs) - 1 else None)
        if isinstance(ident, str) and ident and ident not in ids:
            ids.append(ident)
    return ids


def notices_since(conn: sqlite3.Connection, since: str) -> list[dict[str, Any]]:
    """Each notice written after `since`, oldest first, with the round step its job
    records: `id`, `at`, `job_id`, `round`, `stage`, `step`, `needs` (`needs_of`, with
    `NEEDS_NOTHING` as `"nothing"`), `to`, `text` and `told` (its told record, None while
    untold). A notice with no job, or whose job records no round step, has None for
    `round`, `stage` and `step`. A notice still held for the drive is left out: its
    class is not settled until its release, which tells it."""
    rows = conn.execute(
        "SELECT e.id, e.at, e.job_seq, e.job_id, e.kind, e.detail_json, e.once_key, "
        "e.told, e.step_key, json_extract(j.settings_json, '$.round_step.round'), "
        "json_extract(j.settings_json, '$.round_step.stage'), "
        "json_extract(j.settings_json, '$.round_step.step') "
        "FROM queue_events e LEFT JOIN queue_jobs j ON j.seq = e.job_seq "
        "WHERE e.kind = 'notice' AND e.at > ? AND " + _not_held("e")
        + " ORDER BY e.at, e.id", (since,))
    found = []
    for values in rows:
        event = _event(values[:9])
        round_name, stage, step = values[9:]
        needs = needs_of(event)
        to = event.detail.get("to")
        found.append({"id": event.id, "at": event.at, "job_id": event.job_id,
                      "round": round_name, "stage": stage, "step": step,
                      "needs": "nothing" if needs is NEEDS_NOTHING else needs,
                      "to": [str(n) for n in to] if isinstance(to, list) else [],
                      "text": str(event.detail.get("text") or ""),
                      "told": dict(event.told) if event.told is not None else None})
    return found


def walk_key(job: Job, levels: Mapping[int, Any] | None = None
             ) -> tuple[float, int, bool, bool, bool, int, int]:
    """A job's place in the walk: its level's order (relative to the plain level), its
    rank within the level, higher first, continuing before waiting (a held job by the
    group it waits in), its own urgent mark first, then jobs moved first by their
    `first_rank`, then the rest, each by `seq`. `levels` maps a job's `seq` to where it
    stands (`order`, `rank`); a job it doesn't name stands at 0, rank 0."""
    placed = (levels or {}).get(job.seq)
    order = getattr(placed, "order", 0) if placed is not None else 0
    level_rank = getattr(placed, "rank", 0) if placed is not None else 0
    group = job.state if job.state != "held" else (job.settings.get("held_from")
                                                    or "waiting")
    rank = job.first_rank
    return (order, -level_rank, group != "continuing", not job.urgent, rank is None,
            rank if rank is not None else 0, job.seq)


def walk_order(jobs: Iterable[Job], levels: Mapping[int, Any] | None = None) -> list[Job]:
    """The continuing and waiting jobs, sorted together by `walk_key`: with no
    `levels`, continuations, then waiting jobs, each urgent first, then by
    `first_rank` and added order."""
    return sorted((job for job in jobs if job.state in PICKABLE),
                  key=lambda job: walk_key(job, levels))


def _walks(levels: Mapping[int, Any] | None, job: Job) -> bool:
    placed = (levels or {}).get(job.seq)
    return placed is None or bool(getattr(placed, "walks", True))


def _alone(levels: Mapping[int, Any] | None, job: Job) -> bool:
    placed = (levels or {}).get(job.seq)
    return placed is not None and getattr(placed, "alone", False) is True


def waiting_since(job: Job) -> datetime:
    """Since when `job` has waited: the end of its last run, for a job that ran before
    (a continuation, or a job waiting again), else when it was added. A stamp that
    can't be read counts as the latest."""
    end = (job.last_run or {}).get("end")
    for text in ((end.get("at") if isinstance(end, Mapping) else None), job.created_at):
        if isinstance(text, str) and text:
            try:
                return store.parse_time(text)
            except ValueError:
                continue
    return datetime.max.replace(tzinfo=timezone.utc)


def shared_order(jobs: Iterable[Job], levels: Mapping[int, Any] | None = None,
                 projects: Any = None) -> list[Job]:
    """`jobs` sorted by `walk_key`, then merged project by project. `projects` is a read
    of the jobs' projects (`share.read`): `of` maps each job that counts for a project
    by its `seq` to that project, and `running` each project to its launching and
    running jobs. Without it, or with every job of one project, the order is
    `walk_key`'s.

    The walked jobs (continuing or waiting, at a level the walk takes) at a level that
    runs `alone` go first, in their order. Then, repeatedly, the next walked job of the
    project with the fewest running jobs, each job already placed counted as one more,
    a tie to the project whose next job has waited longest (`waiting_since`), then to
    the job added first. Each project's jobs keep their own order; a job not walked
    (held, parked, or its level unread) goes with its project's next walked job, and
    those left after the last are added in their order. A job `of` doesn't name (a fork
    base) counts for no project and comes last, in its order."""
    listed = sorted(jobs, key=lambda job: walk_key(job, levels))
    of = getattr(projects, "of", None)
    if of is None or len({of[job.seq] for job in listed if job.seq in of}) <= 1:
        return listed
    walked = {job.seq for job in listed if job.state in PICKABLE and _walks(levels, job)}
    first = [job for job in listed if job.seq in of and job.seq in walked
             and _alone(levels, job)]
    counts = dict(getattr(projects, "running", None) or {})
    for job in first:
        counts[of[job.seq]] = counts.get(of[job.seq], 0) + 1
    taken = {job.seq for job in first}
    lines: dict[str, list[Job]] = {}
    for job in listed:
        if job.seq in of and job.seq not in taken:
            lines.setdefault(of[job.seq], []).append(job)
    out = list(first)
    while True:
        heads = {name: head for name, line in lines.items()
                 if (head := next((job for job in line if job.seq in walked), None))}
        if not heads:
            break
        name = min(heads, key=lambda one: (counts.get(one, 0), waiting_since(heads[one]),
                                           heads[one].seq))
        line = lines[name]
        upto = line.index(heads[name]) + 1
        out += line[:upto]
        del line[:upto]
        counts[name] = counts.get(name, 0) + 1
    out += sorted((job for line in lines.values() for job in line),
                  key=lambda job: walk_key(job, levels))
    return out + [job for job in listed if job.seq not in of]


def positions(jobs: Iterable[Job], levels: Mapping[int, Any] | None = None,
              projects: Any = None) -> dict[int, int]:
    """Each walked job's sequence number mapped to its one-based position, in the order
    `shared_order` gives by `projects`. A job `levels` says the walk passes over
    (parked, or its level unread) has none and isn't counted."""
    walked = [job for job in walk_order(jobs, levels) if _walks(levels, job)]
    return {job.seq: n for n, job in enumerate(shared_order(walked, levels, projects),
                                               start=1)}


def events(conn: sqlite3.Connection, seq: int) -> list[QueueEvent]:
    """One job's events, oldest first."""
    return [_event(v) for v in conn.execute(
        _EVENT_SELECT + " WHERE job_seq = ? ORDER BY at, id", (seq,))]


def events_log(conn: sqlite3.Connection, *, limit: int | None = None,
               before: str | datetime | None = None,
               kinds: Iterable[str] | None = None) -> list[QueueEvent]:
    """Every queue event, newest first, at most `limit`, only those before `before`, and
    only of `kinds` when given (chosen in the query, so the rest are never parsed)."""
    sql, params, where = _EVENT_SELECT, [], []
    if before is not None:
        moment = before if isinstance(before, datetime) else store.parse_time(before)
        where.append("at < ?")
        params.append(store.stamp(moment))
    if kinds is not None:
        kinds = tuple(kinds)
        if not kinds:
            return []
        where.append(f"kind IN ({', '.join('?' * len(kinds))})")
        params.extend(kinds)
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY at DESC, id DESC"
    if limit is not None:
        sql += " LIMIT ?"
        params.append(int(limit))
    return [_event(v) for v in conn.execute(sql, params)]


#: The test that leaves out a notice held for the drive (`HELD`).
def _not_held(table: str = "") -> str:
    """The test that a notice is not held for the drive, its event table named `table`
    where given."""
    column = f"{table}.detail_json" if table else "detail_json"
    return f"json_extract({column}, '$.held') IS NOT 'drive'"


_NOT_HELD = _not_held()


def untold(conn: sqlite3.Connection, seq: int | None = None) -> list[QueueEvent]:
    """Notices not yet told, oldest first, but for those held for the drive; only job
    `seq`'s when given."""
    if seq is None:
        return [_event(v) for v in conn.execute(
            _EVENT_SELECT + " WHERE kind = 'notice' AND told IS NULL AND " + _NOT_HELD
            + " ORDER BY at, id")]
    return [_event(v) for v in conn.execute(
        _EVENT_SELECT + " WHERE kind = 'notice' AND told IS NULL AND " + _NOT_HELD
        + " AND job_seq = ? ORDER BY at, id", (seq,))]


ALLOW_NOTICE = "allow-notice"


def untold_allow(conn: sqlite3.Connection) -> list[QueueEvent]:
    """Allow-list replies and reply-mark removals still owed, in write order."""
    return [_event(v) for v in conn.execute(
        _EVENT_SELECT + " WHERE kind = ? AND told IS NULL ORDER BY id", (ALLOW_NOTICE,))]


def trying(conn: sqlite3.Connection) -> list[QueueEvent]:
    """Notices whose send the teller last said it was still trying, oldest first."""
    return [_event(v) for v in conn.execute(
        _EVENT_SELECT + " WHERE kind = 'notice' AND told IS NOT NULL "
        "AND json_extract(told, '$.state') = 'trying' ORDER BY at, id")]


def get_event(conn: sqlite3.Connection, event_id: int) -> QueueEvent | None:
    values = conn.execute(_EVENT_SELECT + " WHERE id = ?", (event_id,)).fetchone()
    return _event(values) if values else None


def has_once(conn: sqlite3.Connection, once_key: str) -> bool:
    return conn.execute("SELECT 1 FROM queue_events WHERE once_key = ?",
                        (once_key,)).fetchone() is not None


def last_event(conn: sqlite3.Connection, seq: int, kind: str) -> QueueEvent | None:
    values = conn.execute(_EVENT_SELECT + " WHERE job_seq = ? AND kind = ? "
                          "ORDER BY at DESC, id DESC LIMIT 1", (seq, kind)).fetchone()
    return _event(values) if values else None


# -- writing ----------------------------------------------------------------------------


@dataclass(frozen=True)
class NewEvent:
    """An event to add beside a job's change, in the same transaction."""

    kind: str
    detail: Mapping[str, Any] = field(default_factory=dict)
    once_key: str | None = None
    #: The round step key `(round, stage, step, brief_sha256)` the pull matched it by.
    step_key: Sequence[str | None] | None = None


#: Who a notice needs, its detail's `needs`: a lead (the job's notify name, the tender
#: copied), the tender alone, or nobody (`NEEDS_NOTHING`, kept and sent to no one).
NEEDS = "needs"
NEEDS_LEAD, NEEDS_TENDER, NEEDS_NOTHING = "lead", "tender", None
NEEDS_VALUES = (NEEDS_LEAD, NEEDS_TENDER, NEEDS_NOTHING)
#: `needs_of` a notice written before notices were classed: told as then.
UNCLASSED = "unclassed"


def notice(to: Sequence[str], text: str, once_key: str | None, *, needs: str | None,
           extra: Mapping[str, Any] | None = None) -> NewEvent:
    """The `notice` event telling `text` to `to`, kept once by `once_key`, classed by
    `needs` (one of `NEEDS_VALUES`, required so that no notice goes out unclassed), its
    detail laid over with `extra`."""
    if needs not in NEEDS_VALUES:
        raise ValueError(f"a notice needs a lead, the tender or nothing, not {needs!r}")
    return NewEvent("notice", {**dict(extra or {}), "to": list(to), "text": text,
                               NEEDS: needs}, once_key=once_key)


def needs_of(event: QueueEvent) -> str | None:
    """Who the notice `event` needs: one of `NEEDS_VALUES`; `NEEDS_TENDER` for one
    written before notices were classed and told to the queue owner alone
    (`owner_alone`), and `UNCLASSED` for any other written before then."""
    if NEEDS in event.detail:
        return event.detail[NEEDS]
    return NEEDS_TENDER if event.detail.get("owner_alone") else UNCLASSED


@dataclass(frozen=True)
class AddChange:
    """One existing or newly added job changed beside an `add` decision."""

    seq: int
    changes: Mapping[str, Any] = field(default_factory=dict)
    events: Sequence[NewEvent] = ()


def _add_event(conn: sqlite3.Connection, job: Job | None, event: NewEvent, at: str) -> bool:
    """Insert one event; False, adding nothing, when its `once_key` is already kept."""
    cursor = conn.execute(
        "INSERT OR IGNORE INTO queue_events (at, job_seq, job_id, kind, detail_json, "
        "once_key, step_key) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (at, job.seq if job else None, job.job_id if job else None, event.kind,
         _encode(dict(event.detail)), event.once_key,
         _encode(list(event.step_key)) if event.step_key is not None else None))
    return cursor.rowcount == 1


def _encode(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def add(conn: sqlite3.Connection, *, job_id: str, by: str, work: str, harness: str,
        chain: str, notify: str | None, cwd: str, brief: str,
        settings: Mapping[str, Any], at: str | None = None,
        step_key: Sequence[str | None] | None = None,
        decide: Callable[[Job, list[Job]], Sequence[AddChange]] | None = None) -> Job:
    """Add a waiting job and its `added` event, carrying `step_key` for a job the pull
    made. Raises `IdInUse` when a job not yet ended
    holds `job_id` in any case (its hand-off folder is named by its id, and Windows and
    macOS name folders without case), and `store.TooLarge` for a brief past the store's
    cap. With `decide`, the callback receives the inserted job and every job not ended
    from immediately before the insert. Its changes stand or fall with the insert; an
    exception rolls the whole write back."""
    store._check_size("brief", brief)
    when = at or store.now()
    kept_settings = {k: v for k, v in settings.items() if k != FIRST_RANK}
    try:
        with store._writing(conn):
            held = conn.execute(
                "SELECT job_id FROM queue_jobs WHERE state NOT IN ('done','failed','removed') "
                "AND lower(job_id) = lower(?) LIMIT 1", (job_id,)).fetchone()
            if held is not None:
                raise IdInUse(held[0])
            open_jobs = ([_job(v) for v in conn.execute(
                _SELECT + " WHERE state NOT IN ('done','failed','removed') ORDER BY seq")]
                         if decide is not None else [])
            cursor = conn.execute(
                "INSERT INTO queue_jobs (job_id, created_at, actor, work, harness, chain, "
                "notify, cwd, state, brief, settings_json, runs_json, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'waiting', ?, ?, '[]', ?)",
                (job_id, when, by, work, harness, chain, notify, cwd, brief,
                 _encode(kept_settings), when))
            job = get(conn, int(cursor.lastrowid))
            assert job is not None
            for change in decide(job, open_jobs) if decide is not None else ():
                changed = update(conn, change.seq, events=change.events,
                                 at=when,
                                 **dict(change.changes))
                if changed is None:
                    raise RuntimeError(f"add decision named missing job {change.seq}")
            _add_event(conn, job, NewEvent("added", {"by": by, "work": work,
                                                     "harness": harness},
                                           step_key=step_key), when)
    except sqlite3.IntegrityError as exc:
        if "queue_jobs" in str(exc) or "UNIQUE" in str(exc):
            raise IdInUse(job_id) from None
        raise
    kept = get(conn, job.seq)
    assert kept is not None
    return kept


def add_base(conn: sqlite3.Connection, *, key: BaseKey, generation: str,
             oid: str, inputs_digest: str, rows_digest: str, cause: str, job_id: str,
             harness: str, cwd: str, brief: str, settings: Mapping[str, Any],
             notify: str | None = None, at: str | None = None) -> tuple[Job, Base]:
    """Add a base build of `key` and its base job, waiting, and clear the key's demand,
    in one transaction. The job's settings get `base`, naming the build and its entry;
    its notify name is `notify`, the name of the job that asked for it. Raises `IdInUse`
    as `add` does."""
    store._check_size("brief", brief)
    when = at or store.now()
    entry, work, common_dir, model, base_file = key
    with store._writing(conn):
        held = conn.execute(
            "SELECT job_id FROM queue_jobs WHERE state NOT IN ('done','failed','removed') "
            "AND lower(job_id) = lower(?) LIMIT 1", (job_id,)).fetchone()
        if held is not None:
            raise IdInUse(held[0])
        cursor = conn.execute(
            "INSERT INTO queue_bases (entry, work, common_dir, model, generation, oid, "
            "inputs_digest, rows_digest, cause, state, job_id, started_at, base_file) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'building', ?, ?, ?)",
            (entry, work, common_dir, model, generation, oid, inputs_digest, rows_digest,
             cause, job_id, when, base_file))
        base_id = int(cursor.lastrowid)
        made = {"id": base_id, "entry": entry}
        kept = {**{k: v for k, v in settings.items() if k != FIRST_RANK}, "base": made}
        cursor = conn.execute(
            "INSERT INTO queue_jobs (job_id, created_at, actor, work, harness, chain, "
            "notify, cwd, state, brief, settings_json, runs_json, updated_at) "
            "VALUES (?, ?, 'queue', ?, ?, ?, ?, ?, 'waiting', ?, ?, '[]', ?)",
            (job_id, when, work, harness, job_id, notify, cwd, brief, _encode(kept), when))
        _clear_demand(conn, key)
        job = get(conn, int(cursor.lastrowid))
        conn.execute("UPDATE queue_bases SET job_seq = ? WHERE id = ?", (job.seq, base_id))
        _add_event(conn, job, NewEvent("added", {"by": "queue", "work": work,
                                                 "harness": harness, "base": base_id,
                                                 "cause": cause}), when)
        return job, get_base(conn, base_id)


def end_base(conn: sqlite3.Connection, base_id: int, state: str, *,
             why: str | None = None, request_id: str | None = None,
             session_id: str | None = None, at: str | None = None) -> Base | None:
    """Record that base build `base_id` ended `ready`, `failed` or `expired`, once: None
    while it is no longer `building`."""
    if state not in ("ready", "failed", "expired"):
        raise ValueError(f"a base build ends ready, failed or expired, not {state!r}")
    with store._writing(conn):
        cursor = conn.execute(
            "UPDATE queue_bases SET state = ?, why = ?, request_id = ?, session_id = ?, "
            "ended_at = ? WHERE id = ? AND state = 'building'",
            (state, why, request_id, session_id, at or store.now(), base_id))
        return get_base(conn, base_id) if cursor.rowcount == 1 else None


def expire_base(conn: sqlite3.Connection, base_id: int, *, why: str,
                at: str | None = None) -> Base | None:
    """Record that ready build `base_id` is no longer eligible, and why: None while it is
    no longer `ready`. Its `ended_at` stays when its build ended."""
    with store._writing(conn):
        cursor = conn.execute("UPDATE queue_bases SET state = 'expired', why = ? "
                              "WHERE id = ? AND state = 'ready'", (why, base_id))
        return get_base(conn, base_id) if cursor.rowcount == 1 else None


def displace(conn: sqlite3.Connection, base: Base, job: Job, *, why: str,
             events: Iterable[NewEvent] = (), at: str | None = None) -> Job | None:
    """In one transaction: build `base` `displaced` with `why`, its base job `job`
    `removed` (reason `displaced`), so it holds no lane or place from now, `events` added
    to it, and the base asked for again for the build's cause. None, with nothing
    changed, when the build is no longer `building` or its job no longer `launching` or
    `running`, or when it carries a round step, whose end only `update` writes."""
    when = at or store.now()
    with store._writing(conn):
        found = get(conn, job.seq)
        if found is None or found.state not in ("launching", "running") \
                or _round_job(found):
            return None
        cursor = conn.execute(
            "UPDATE queue_bases SET state = 'displaced', why = ?, ended_at = ? "
            "WHERE id = ? AND state = 'building'", (why, when, base.id))
        if cursor.rowcount != 1:
            return None
        conn.execute("UPDATE queue_jobs SET state = 'removed', reason = 'displaced', "
                     "ended_at = ?, updated_at = ? WHERE seq = ?", (when, when, job.seq))
        new = get(conn, job.seq)
        for event in events:
            _add_event(conn, new, event, when)
        _demand(conn, base.key, base.cause, found.job_id, found.notify, when)
        return new


def end_unaccepted(conn: sqlite3.Connection, base: Base | None, job: Job, *, why: str,
                   events: Iterable[NewEvent] = (), at: str | None = None) -> Job | None:
    """In one transaction: base job `job`, which no entry accepts, `removed` with reason
    `why` and `events` added, and its build `base` (when given and still `building`)
    `displaced` with `why`, so it is no failed build and asks for nothing. None, with
    nothing changed, when the job is no longer `waiting` or `launching`, or when it carries
    a round step, whose end only `update` writes."""
    when = at or store.now()
    with store._writing(conn):
        found = get(conn, job.seq)
        if found is None or found.state not in ("waiting", "launching") or _round_job(found):
            return None
        if base is not None:
            conn.execute("UPDATE queue_bases SET state = 'displaced', why = ?, "
                         "ended_at = ? WHERE id = ? AND state = 'building'",
                         (why, when, base.id))
        conn.execute("UPDATE queue_jobs SET state = 'removed', reason = ?, ended_at = ?, "
                     "updated_at = ? WHERE seq = ?", (why, when, when, job.seq))
        new = get(conn, job.seq)
        for event in events:
            _add_event(conn, new, event, when)
        return new


def _round_job(job: Job) -> bool:
    """Whether `job` carries a round step, so only `update` may end it."""
    from . import round_step

    return isinstance(job.settings.get(round_step.ROUND_STEP), Mapping)


def ids_like(conn: sqlite3.Connection, stem: str) -> set[str]:
    """Every job id in the store that is `stem` or starts with `stem-`."""
    return {job_id for (job_id,) in conn.execute(
        "SELECT job_id FROM queue_jobs WHERE job_id = ? OR job_id LIKE ? ESCAPE '\\'",
        (stem, stem.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "-%"))}


def update(conn: sqlite3.Connection, seq: int, *, expect: Iterable[str] | None = None,
           events: Iterable[NewEvent] = (), at: str | None = None,
           admit: Callable[[sqlite3.Connection, Job], Mapping[str, Any]] | None = None,
           counting: Mapping[str, Any] | None = None,
           **changes: Any) -> Job | None:
    """Change one job and add `events`, in one transaction. With `expect`, only while the
    job's state is one of those; returns None and changes nothing otherwise. `changes`
    names columns (`settings` and `runs` as values, written as JSON); each of the two may
    be a function, given the settings or runs on the row read in this transaction and
    returning the new ones, so a write made since the caller's read is not undone. A change of `state` to an
    end state sets `ended_at`. A settings change cannot set or remove `first_rank`,
    `count_wait` or `count_apart`: it always keeps the values on the row read in this
    transaction. Only `counting`'s writes change the last two: `admit`, run after the
    job is read, returns them for a command job's first write (or raises, writing
    nothing), and `counting` gives them; a None value removes one.

    The drive's mark is the same: a settings change never sets or removes
    `DRIVE_OWED` or its tries, and keeps `CHECK_OWED` and its tries from the row read
    when it doesn't name `CHECK_OWED`, so a write from an older copy of the job drops neither.
    A write that ends a job carrying a round step (`_drive_mark`) sets `DRIVE_OWED` in
    the same write, and every notice in `events` is written held for the drive
    (`HELD`), which `untold` leaves out until `release_drive` releases it."""
    when = at or store.now()
    with store._writing(conn):
        job = get(conn, seq)
        if job is None or (expect is not None and job.state not in tuple(expect)):
            return None
        counted = dict(counting or {})
        if admit is not None:
            counted.update(admit(conn, job))
        if counted and "settings" not in changes:
            changes["settings"] = job.settings
        mark = _drive_mark(conn, job, changes, when)
        if mark is not None and "settings" not in changes:
            changes["settings"] = job.settings
        cols: dict[str, Any] = {}
        for name, value in changes.items():
            if name in ("settings", "runs"):
                if name == "runs" and callable(value):
                    value = value([dict(run) for run in job.runs])
                if name == "settings":
                    given = dict(value(job.settings) if callable(value) else value)
                    settings = {k: v for k, v in given.items()
                                if k not in KEPT and k not in DRIVE_OWED_KEYS}
                    settings.update({k: job.settings[k] for k in (*KEPT, *DRIVE_OWED_KEYS)
                                     if k in job.settings})
                    if CHECK_OWED not in given:
                        settings.update({k: job.settings[k] for k in CHECK_OWED_KEYS
                                         if k in job.settings})
                    if mark is not None:
                        settings[DRIVE_OWED] = mark
                    for key in COUNT_KEYS:
                        if key in counted:
                            settings.pop(key, None)
                            if counted[key] is not None:
                                settings[key] = counted[key]
                    value = settings
                cols[f"{name}_json"] = _encode(value)
            elif name in _COLUMNS and name not in ("seq", "job_id", "created_at"):
                cols[name] = value
            else:
                raise ValueError(f"not a column a job's update writes: {name!r}")
        if cols.get("state") in ENDED and job.state not in ENDED:
            cols["ended_at"] = when
        cols["updated_at"] = when
        sets = ", ".join(f"{name} = ?" for name in cols)
        conn.execute(f"UPDATE queue_jobs SET {sets} WHERE seq = ?", (*cols.values(), seq))
        new = get(conn, seq)
        for event in events:
            if mark is not None and event.kind == "notice":
                event = _held(event, mark["state"])
            _add_event(conn, new, event, when)
        return new


def _drive_mark(conn: sqlite3.Connection, job: Job, changes: Mapping[str, Any],
                when: str) -> dict[str, Any] | None:
    """The `DRIVE_OWED` mark a write of `changes` to `job`, as read in its transaction,
    sets: None unless the job carries a round step and the write ends it (an end state
    from an open one, or `continuing` from a run in hand). The mark says what ended: the
    state, the run (the next number for an end that had no run of its own, such as a
    removal of a job that waits after a run), that run's launch request and its start
    (None for a run that never started, or for no run)."""
    from . import round_step

    state = changes.get("state")
    in_hand = job.state in ("launching", "running")
    ends = ((state in ENDED and job.state not in ENDED)
            or (state == "continuing" and in_hand))
    if not ends or not isinstance(job.settings.get(round_step.ROUND_STEP), Mapping):
        return None
    runs = list(changes.get("runs") or job.runs)
    if not in_hand or not runs:
        return {"state": state, "run": len(runs) + 1, "launch": None, "started": None,
                "at": when}
    run = runs[-1]
    launch = run.get("request_id") or changes.get("request_id") or job.request_id
    started = None
    if job.state == "running" or run.get("end") is not None:
        row = store.get(conn, str(launch)) if launch else None
        started = (run.get("started_at") or (row.created_at if row is not None else None)
                   or job.updated_at)
    return {"state": state, "run": len(runs), "launch": launch, "started": started,
            "at": when}


def _held(event: NewEvent, state: str) -> NewEvent:
    """`event`, a notice an end write makes, held for the drive: the run's end notice
    marked with its end state, one that keeps its site's class (`KEEPS_CLASS`) not."""
    detail = {**dict(event.detail), HELD: HELD_DRIVE}
    if not detail.get(KEEPS_CLASS):
        detail[DRIVE_END] = state
    return NewEvent(event.kind, detail, event.once_key, event.step_key)


def _as_checked(job: Job) -> tuple[Any, ...]:
    """What a replace checked of a row: all but its rank and its times."""
    return (job.state, job.brief, {k: v for k, v in job.settings.items() if k != FIRST_RANK},
            list(job.runs), job.work, job.harness, job.chain, job.notify, job.cwd,
            job.request_id)


def replace(conn: sqlite3.Connection, was: Job, *, brief: str, settings: Mapping[str, Any],
            columns: Mapping[str, Any], event: NewEvent,
            decide: Callable[[Job, list[Job]], None] | None = None,
            at: str | None = None) -> Job | None:
    """Give job `was` a new `brief` and `settings`, the columns that mirror them
    (`columns`: `harness`, `work`, `notify`, `cwd`) and `event`, in one transaction, on
    the row as it is then. `decide`, given the row and every other job not ended, raises
    to refuse, and its refusal rolls the whole write back. None, writing nothing, when
    the row's state, brief, settings or runs are no longer `was`'s (a rank aside, which
    the write keeps, as `update` keeps it). Raises `store.TooLarge` for a brief past the
    store's cap. The row keeps its `seq`, id, chain, state, runs and times."""
    store._check_size("brief", brief)
    when = at or store.now()
    with store._writing(conn):
        job = get(conn, was.seq)
        if job is None or _as_checked(job) != _as_checked(was):
            return None
        if decide is not None:
            decide(job, [_job(v) for v in conn.execute(
                _SELECT + " WHERE state NOT IN ('done','failed','removed') AND seq != ? "
                "ORDER BY seq", (was.seq,))])
        return update(conn, was.seq, events=(event,), at=when, brief=brief,
                      settings=settings, **dict(columns))


@dataclass(frozen=True)
class Ranked:
    """One job `write_first_ranks` was named."""

    job: Job
    rank: int | None
    position: int | None
    walked: int
    changed: bool


def write_first_ranks(conn: sqlite3.Connection, job_ids: Sequence[str], *,
                      clear: bool = False, at: str | None = None,
                      levels: Mapping[int, Any] | None = None,
                      projects: Any = None) -> list[Ranked]:
    """Move jobs ahead of their walk group in the order named, or clear their ranks.
    Validate, write settings and add events in one transaction. `levels` and
    `projects`, read before, say where each job stands for the positions
    (`positions`)."""
    with store._writing(conn):
        when = at or store.now()
        seen: set[str] = set()
        for job_id in job_ids:
            if job_id in seen:
                raise FirstRefused(
                    "named-twice", f"job {job_id} is named twice",
                    "name each job once, in the order you want them",
                    exit_code=codes.USAGE)
            seen.add(job_id)

        named: list[Job] = []
        for job_id in job_ids:
            job = find(conn, job_id)
            if job is None:
                raise FirstRefused("no-job", f"no queued job has the id {job_id}",
                                   "moxi launcher queue list shows them")
            if job.ended:
                raise FirstRefused(
                    "ended", f"job {job_id} has already ended ({job.state})",
                    "the order is only for jobs not yet ended")
            if not clear and job.state in ("launching", "running"):
                raise FirstRefused(
                    "not-waiting", f"job {job_id} is {job.state}: its run has started",
                    "the order is only for jobs that wait; "
                    f"moxi launcher queue show {job_id}")
            named.append(job)

        old_ranks = {job.seq: job.first_rank for job in named}
        written: dict[int, int | None] = {}
        if clear:
            for job in named:
                if job.first_rank is None:
                    continue
                settings = {k: v for k, v in job.settings.items() if k != FIRST_RANK}
                conn.execute("UPDATE queue_jobs SET settings_json = ? WHERE seq = ?",
                             (_encode(settings), job.seq))
                written[job.seq] = job.first_rank
        else:
            low = min((job.first_rank for job in jobs(conn)
                       if job.first_rank is not None), default=0)
            for k, job in enumerate(named):
                rank = low - len(named) + k
                conn.execute("UPDATE queue_jobs SET settings_json = ? WHERE seq = ?",
                             (_encode({**job.settings, FIRST_RANK: rank}), job.seq))
                written[job.seq] = rank

        walk = positions(jobs(conn, PICKABLE), levels, projects)
        walked = len(walk)
        for job in named:
            if job.seq not in written:
                continue
            rank = written[job.seq]
            detail = {"rank": rank, "position": walk.get(job.seq), "walked": walked}
            kind = "first-cleared" if clear else "moved-first"
            _add_event(conn, get(conn, job.seq), NewEvent(kind, detail), when)

        out: list[Ranked] = []
        for job in named:
            new = get(conn, job.seq)
            assert new is not None
            out.append(Ranked(new, old_ranks[job.seq] if clear else written[job.seq],
                              walk.get(job.seq), walked,
                              not clear or job.seq in written))
        return out


def mark_last_run(conn: sqlite3.Connection, seq: int, *, expect: Iterable[str],
                  at: str | None = None, **marks: Any) -> Job | None:
    """Set `marks` on job `seq`'s last run, the job read and written in one transaction
    while its state is one of `expect`, so a settling written in between is never
    overwritten by a stale list of runs. None, and nothing changed, otherwise or when the
    job has no run."""
    when = at or store.now()
    with store._writing(conn):
        job = get(conn, seq)
        if job is None or job.state not in tuple(expect) or not job.runs:
            return None
        runs = [dict(r) for r in job.runs]
        runs[-1].update(marks)
        conn.execute("UPDATE queue_jobs SET runs_json = ?, updated_at = ? WHERE seq = ?",
                     (_encode(runs), when, seq))
        return get(conn, seq)


def add_event(conn: sqlite3.Connection, job: Job | None, kind: str,
              detail: Mapping[str, Any] | None = None, *, once_key: str | None = None,
              at: str | None = None) -> bool:
    """Add one event in its own transaction; False when its `once_key` is already kept."""
    with store._writing(conn):
        return _add_event(conn, job, NewEvent(kind, detail or {}, once_key),
                          at or store.now())


#: The settings key an ended job of a stage's build, verification or check carries until
#: the tick has read whether the stage's check follows it: set at a `done` end, or on the
#: early job and the check job the tick adds, which are read at any end.
CHECK_OWED = "check_owed"
#: The failed readings of that job counted so far, and when the last was tried.
CHECK_OWED_TRIES = "check_owed_tries"
CHECK_OWED_TRIED_AT = "check_owed_tried_at"
CHECK_OWED_KEYS = (CHECK_OWED, CHECK_OWED_TRIES, CHECK_OWED_TRIED_AT)
#: The kind of a reading's decision that holds it while another check of the stage runs
#: or waits; the reading is made again later.
CHECK_HELD = "check-held"
#: The once key of that reading's decision event, by the ended job's seq.
CHECK_AFTER = "check-after:{seq}"
#: The kind of the event that keeps the tip's once key of a job a reading added.
CHECK_KEY = "check-key"


def owed_checks(conn: sqlite3.Connection) -> list[Job]:
    """The ended jobs that still carry `CHECK_OWED`, in the order added."""
    return [_job(v) for v in conn.execute(
        _SELECT + " WHERE state IN ('done','failed','removed') AND json_extract("
        "settings_json, '$." + CHECK_OWED + "') = 1 ORDER BY seq")]


class _KeyKept(Exception):
    """The tip's once key a reading would write is already kept: its write rolls back."""


@dataclass(frozen=True)
class NewJob:
    """A job `check_decision` adds, waiting, beside its decision."""

    job_id: str
    by: str
    work: str
    harness: str
    chain: str
    notify: str | None
    cwd: str
    settings: Mapping[str, Any]


def check_decision(conn: sqlite3.Connection, seq: int,
                   decide: Callable[[Job, list[Job]], tuple[NewJob | None,
                                                            NewEvent | None,
                                                            Sequence[NewEvent]] | None], *,
                   at: str | None = None) -> tuple[Job, Job | None] | None:
    """Read and write, in one transaction, whether a check follows the ended job `seq`:
    `decide` is given the job and every job not ended, and returns the job to add (or
    None), the decision event (its `job` filled with the added job's id) and the
    notices beside it. The decision is kept once (`CHECK_AFTER`), and `CHECK_OWED`, the
    tries and the last try's time leave the job's settings. A decision event with a
    once key (the tip's key of the job added) also writes a `CHECK_KEY` event under that
    key, `{round, stage, tip, job}`; a key already kept rolls the whole write back.
    `decide` returns `(None, None, ())` for a reading that failed to read: the mark
    stays, `CHECK_OWED_TRIES` goes up by one and `CHECK_OWED_TRIED_AT` takes `at`. A
    decision event of the kind `CHECK_HELD` holds the reading while another check of the
    stage runs or waits: the mark and its tries stay, `CHECK_OWED_TRIED_AT` takes `at`,
    and the event is added under its own once key, so it is written once; and
    None to write nothing. None, writing nothing, when the job no longer owes it, or
    `decide` wrote nothing. Returns the job and the job added. Raises `IdInUse` for an
    id held, writing nothing."""
    when = at or store.now()
    try:
        return _check_decision(conn, seq, decide, when)
    except _KeyKept:
        return None


def _check_decision(conn: sqlite3.Connection, seq: int, decide, when: str):
    with store._writing(conn):
        job = get(conn, seq)
        if job is None or job.state not in ENDED or job.settings.get(CHECK_OWED) is not True:
            return None
        open_jobs = [_job(v) for v in conn.execute(
            _SELECT + " WHERE state NOT IN ('done','failed','removed') ORDER BY seq")]
        decided = decide(job, open_jobs)
        if decided is None:
            return None
        to_add, decision, notices = decided
        if decision is not None and decision.kind == CHECK_HELD:
            settings = {**job.settings, CHECK_OWED_TRIED_AT: when}
            conn.execute("UPDATE queue_jobs SET settings_json = ?, updated_at = ? "
                         "WHERE seq = ?", (_encode(settings), when, seq))
            job = get(conn, seq)
            _add_event(conn, job, decision, when)
            for notice in notices:
                _add_event(conn, job, notice, when)
            return job, None
        if decision is None:
            tries = int(job.settings.get(CHECK_OWED_TRIES) or 0) + 1
            settings = {**job.settings, CHECK_OWED_TRIES: tries, CHECK_OWED_TRIED_AT: when}
            conn.execute("UPDATE queue_jobs SET settings_json = ?, updated_at = ? "
                         "WHERE seq = ?", (_encode(settings), when, seq))
            return get(conn, seq), None
        added = None
        if to_add is not None:
            held = conn.execute(
                "SELECT job_id FROM queue_jobs WHERE state NOT IN ('done','failed','removed') "
                "AND lower(job_id) = lower(?) LIMIT 1", (to_add.job_id,)).fetchone()
            if held is not None:
                raise IdInUse(held[0])
            cursor = conn.execute(
                "INSERT INTO queue_jobs (job_id, created_at, actor, work, harness, chain, "
                "notify, cwd, state, brief, settings_json, runs_json, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'waiting', '', ?, '[]', ?)",
                (to_add.job_id, when, to_add.by, to_add.work, to_add.harness,
                 to_add.chain, to_add.notify, to_add.cwd, _encode(dict(to_add.settings)),
                 when))
            added = get(conn, int(cursor.lastrowid))
            _add_event(conn, added, NewEvent("added", {"by": to_add.by,
                                                       "work": to_add.work,
                                                       "harness": to_add.harness}), when)
            decision = NewEvent(decision.kind, {**dict(decision.detail),
                                                "job": added.job_id},
                                decision.once_key)
        settings = {k: v for k, v in job.settings.items() if k not in CHECK_OWED_KEYS}
        conn.execute("UPDATE queue_jobs SET settings_json = ?, updated_at = ? WHERE seq = ?",
                     (_encode(settings), when, seq))
        job = get(conn, seq)
        _add_event(conn, job, NewEvent(decision.kind, decision.detail,
                                       CHECK_AFTER.format(seq=seq)), when)
        if decision.once_key is not None:
            kept = {name: decision.detail.get(name)
                    for name in ("round", "stage", "tip", "job")}
            if not _add_event(conn, job, NewEvent(CHECK_KEY, kept, decision.once_key),
                              when):
                raise _KeyKept(decision.once_key)
        for notice in notices:
            _add_event(conn, job, notice, when)
        return job, added


#: The settings key a job carrying a round step holds from the write that ends it until
#: the tick records the drive of its round (`release_drive`): what ended (`_drive_mark`).
#: Only `update` sets it, from the row it reads; only `release_drive` drops it.
DRIVE_OWED = "drive_owed"
#: The put-back tries counted so far, and when the last was counted.
DRIVE_OWED_TRIES = "drive_owed_tries"
DRIVE_OWED_TRIED_AT = "drive_owed_tried_at"
DRIVE_OWED_KEYS = (DRIVE_OWED, DRIVE_OWED_TRIES, DRIVE_OWED_TRIED_AT)
#: A notice's detail key, and its value, for a notice held until the drive is recorded.
HELD = "held"
HELD_DRIVE = "drive"
#: A held notice's detail key: the end state of the run's end notice it is.
DRIVE_END = "drive_end"
#: A notice's detail key: true for a notice of an end that keeps its site's class at its
#: release, so it is not the run's end notice (`commits:`, `uncommitted:`).
KEEPS_CLASS = "keeps_class"


def owed_drives(conn: sqlite3.Connection) -> list[Job]:
    """The jobs, in any state, that still carry `DRIVE_OWED`, in the order added."""
    return [job for job in (_job(v) for v in conn.execute(
        _SELECT + " WHERE json_extract(settings_json, '$." + DRIVE_OWED
        + "') IS NOT NULL ORDER BY seq")) if job is not None]


def held_notices(conn: sqlite3.Connection, seq: int) -> list[QueueEvent]:
    """Job `seq`'s notices held for the drive, oldest first."""
    return [_event(v) for v in conn.execute(
        _EVENT_SELECT + " WHERE kind = 'notice' AND job_seq = ? AND "
        "json_extract(detail_json, '$.held') = 'drive' ORDER BY at, id", (seq,))]


def release_drive(conn: sqlite3.Connection, seq: int, mark: Mapping[str, Any],
                  classify: Callable[[Job, QueueEvent], Mapping[str, Any]], *,
                  at: str | None = None) -> Job | None:
    """Record the drive of job `seq`'s end `mark`, in one transaction: the job read in
    it, `DRIVE_OWED` and its tries dropped from its settings and nothing else, and each
    notice held for the drive released: `held` taken out of its detail, laid over with
    what `classify` gives for it (its `needs`, its text). None, changing nothing, when
    the job is gone or its mark is no longer `mark` (another end, or a release, came
    first)."""
    when = at or store.now()
    with store._writing(conn):
        job = get(conn, seq)
        if job is None or job.settings.get(DRIVE_OWED) != dict(mark):
            return None
        settings = {k: v for k, v in job.settings.items() if k not in DRIVE_OWED_KEYS}
        conn.execute("UPDATE queue_jobs SET settings_json = ?, updated_at = ? WHERE seq = ?",
                     (_encode(settings), when, seq))
        job = get(conn, seq)
        assert job is not None
        for event in held_notices(conn, seq):
            detail = {k: v for k, v in event.detail.items() if k != HELD}
            detail.update(classify(job, event))
            conn.execute("UPDATE queue_events SET detail_json = ? WHERE id = ?",
                         (_encode(detail), event.id))
        return job


def drive_put_back(conn: sqlite3.Connection, seq: int, mark: Mapping[str, Any], *,
                   counts: bool, every_s: float, at: str | None = None) -> int | None:
    """Keep job `seq`'s end `mark` and its held notices for a later tick; with `counts`,
    count one try, no sooner than `every_s` after the last counted. Gives the tries
    counted, or None, changing nothing, when the job is gone or its mark is no longer
    `mark`."""
    when = at or store.now()
    with store._writing(conn):
        job = get(conn, seq)
        if job is None or job.settings.get(DRIVE_OWED) != dict(mark):
            return None
        tries = int(job.settings.get(DRIVE_OWED_TRIES) or 0)
        last = job.settings.get(DRIVE_OWED_TRIED_AT)
        if not counts or (last and (store.parse_time(when) - store.parse_time(str(last))
                                    ).total_seconds() < every_s):
            return tries
        tries += 1
        settings = {**job.settings, DRIVE_OWED_TRIES: tries, DRIVE_OWED_TRIED_AT: when}
        conn.execute("UPDATE queue_jobs SET settings_json = ?, updated_at = ? WHERE seq = ?",
                     (_encode(settings), when, seq))
        return tries


def pull_refused(conn: sqlite3.Connection, step_key: Sequence[str | None],
                 detail: Mapping[str, Any], to: Sequence[str], text: str, *,
                 at: str | None = None) -> bool:
    """Write a `pull-refused` event of no job for the round step `step_key`, with
    `detail` (its `code` among it), and the notice telling it to `to`, in one
    transaction; nothing when the newest event with that step key is a `pull-refused`
    one with the same code. True when written."""
    when = at or store.now()
    key = _encode(list(step_key))
    with store._writing(conn):
        newest = conn.execute(_EVENT_SELECT + " WHERE step_key = ? ORDER BY at DESC, "
                              "id DESC LIMIT 1", (key,)).fetchone()
        if newest is not None:
            found = _event(newest)
            if found.kind == "pull-refused" and found.detail.get("code") == detail.get("code"):
                return False
        cursor = conn.execute(
            "INSERT INTO queue_events (at, job_seq, job_id, kind, detail_json, step_key) "
            "VALUES (?, NULL, NULL, 'pull-refused', ?, ?)",
            (when, _encode(dict(detail)), key))
        refused_id = int(cursor.lastrowid)
        _add_event(conn, None, notice(to, text, f"pull-refused:{refused_id}",
                                      needs=NEEDS_TENDER, extra={"event": refused_id}),
                   when)
    return True


def levels_unread(conn: sqlite3.Connection, cause: str, detail: Mapping[str, Any],
                  text: str, *, at: str | None = None) -> bool:
    """Write a `levels-unread` event of no job for `cause` (the round, or `levels`, and
    the error's class name), with `detail`, and the notice telling it to the queue's
    owner, in one transaction; nothing while an event for that cause is kept (until the
    sweep takes it). True when written."""
    when = at or store.now()
    with store._writing(conn):
        if not _add_event(conn, None, NewEvent("levels-unread", detail,
                                                once_key=f"levels-unread:{cause}"), when):
            return False
        _add_event(conn, None, notice([], text, f"levels-unread-told:{cause}",
                                      needs=NEEDS_TENDER, extra={"cause": cause}), when)
    return True


def set_told(conn: sqlite3.Connection, event_id: int, told: Mapping[str, Any]) -> None:
    """Record how notice `event_id` was told. A sender's stale `trying` result can
    only fill an empty row or update one still trying."""
    with store._writing(conn):
        conn.execute("UPDATE queue_events SET told = ? WHERE id = ? AND "
                     "(? != 'trying' OR told IS NULL OR json_extract(told, '$.state') "
                     "= 'trying')", (_encode(dict(told)), event_id, told.get("state") or ""))


def sweep(conn: sqlite3.Connection, keep_days: float, *, at: str | None = None,
          limit: int = store.PRUNE_LIMIT) -> dict[str, int]:
    """Delete ended jobs, and their events, that ended more than `keep_days` ago, events
    of no job older than that, and base builds that ended before then and whose
    generation is not latched; say how many of each went (`queue_bases` only when one
    did). A job that still owes its drive (`DRIVE_OWED`) stays. A job waiting on a swept
    one through `after` keeps the swept job's end on its binding."""
    moment = store.parse_time(at) if at else datetime.now(timezone.utc)
    cutoff = store.stamp(moment - timedelta(days=keep_days))
    with store._writing(conn):
        candidates = conn.execute(
            "SELECT seq, state FROM queue_jobs WHERE state IN ('done','failed','removed') "
            "AND ended_at < ? AND json_extract(settings_json, '$." + DRIVE_OWED
            + "') IS NULL ORDER BY ended_at", (cutoff,)).fetchall()
        old = []
        for seq, state in candidates:
            notices = [_event(values) for values in conn.execute(
                _EVENT_SELECT + " WHERE job_seq = ? AND kind = 'notice'", (seq,))]
            if all(notice_resolved(notice) for notice in notices):
                old.append((seq, state))
            if len(old) >= limit:
                break
        ends = dict(old)
        if ends:
            for job in [_job(v) for v in conn.execute(
                    _SELECT + " WHERE state NOT IN ('done','failed','removed')")]:
                after = job.settings.get("after") or []
                if not any(b.get("seq") in ends for b in after):
                    continue
                kept = [({**b, "end": ends[b["seq"]], "seq": None}
                         if b.get("seq") in ends else b) for b in after]
                conn.execute("UPDATE queue_jobs SET settings_json = ? WHERE seq = ?",
                             (_encode({**job.settings, "after": kept}), job.seq))
        marks = ", ".join("?" * len(ends))
        gone = {"queue_events": 0, "queue_jobs": 0}
        if ends:
            gone["queue_events"] = conn.execute(
                f"DELETE FROM queue_events WHERE job_seq IN ({marks})", tuple(ends)).rowcount
            gone["queue_jobs"] = conn.execute(
                f"DELETE FROM queue_jobs WHERE seq IN ({marks})", tuple(ends)).rowcount
        gone["queue_events"] += conn.execute(
            "DELETE FROM queue_events WHERE id IN (SELECT id FROM queue_events "
            "WHERE job_seq IS NULL AND at < ? LIMIT ?)", (cutoff, limit)).rowcount
        old_bases = [_base(v) for v in conn.execute(
            _BASE_SELECT + " WHERE state != 'building' AND ended_at < ? ORDER BY id "
            "LIMIT ?", (cutoff, limit))]
        latched: dict[tuple[BaseKey, str], bool] = {}
        doomed = []
        for base in old_bases:
            mark = (base.key, base.generation)
            if mark not in latched:
                latched[mark] = len(failures_in_a_row(
                    bases(conn, base.key), base.generation)) >= LATCH_FAILURES
            if not latched[mark]:
                doomed.append(base.id)
        if doomed:
            conn.execute(f"DELETE FROM queue_bases WHERE id IN ({', '.join('?' * len(doomed))})",
                         doomed)
        if doomed:
            gone["queue_bases"] = len(doomed)
    return gone


def event_line(event: QueueEvent) -> str:
    """One event as `log --table queue` prints it."""
    detail = event.detail
    words = detail.get("text") or detail.get("reason") or detail.get("cause") or ""
    if event.kind == "requeued":
        words = (f"{words} (re-queue {detail.get('n')} of {detail.get('max')}), runs "
                 f"from {times.moment(detail['not_before'])}" if detail.get("not_before")
                 else f"{words} (not counted)")
    if not words and detail:
        words = ", ".join(f"{k} {v}" for k, v in detail.items() if v not in (None, ""))
    job = event.job_id or "-"
    sent = ""
    if event.kind == "notice":
        to = detail.get("to")
        names = ", ".join(to) if isinstance(to, list) else (to or "-")
        state = (event.told or {}).get("state") or "not yet told"
        why = (event.told or {}).get("why")
        state += f" ({why})" if why else ""
        owner = (event.told or {}).get("owner") or {}
        owner_words = (f"; owner {owner.get('name') or '-'} "
                       f"{owner.get('state') or 'not-sent'}" if owner else "")
        copies = (event.told or {}).get("copies") or []
        copy_words = ("; copies " + ", ".join(
            f"{one.get('name') or '-'} {one.get('state') or 'not-sent'}"
            for one in copies) if copies else "")
        needs = needs_of(event)
        needs_words = ("" if needs == UNCLASSED else
                       f"; needs {needs or 'nothing'}")
        sent = f"  to {names or '-'}, {state}{owner_words}{copy_words}{needs_words}"
    return f"{times.moment(event.at, show_seconds=True)}  {job}  {event.kind}  {words}{sent}".rstrip()


def notice_resolved(event: QueueEvent) -> bool:
    """Whether a notice reached the configured owner, or, when it had none, at least
    one intended named recipient; a notice that needs nobody (`NEEDS_NOTHING`) is
    resolved once written, and one still held for the drive is not. Older `sent` records predate the explicit flag."""
    if event.detail.get(HELD) == HELD_DRIVE:
        return False
    if NEEDS in event.detail and event.detail[NEEDS] is NEEDS_NOTHING:
        return True
    told = event.told or {}
    resolved = told.get("resolved")
    return resolved if isinstance(resolved, bool) else told.get("state") == "sent"


__all__ = [
    # keep-sorted start
    "AddChange",
    "Base",
    "BaseKey",
    "CHECK_AFTER",
    "CHECK_HELD",
    "CHECK_KEY",
    "CHECK_OWED",
    "CHECK_OWED_KEYS",
    "CHECK_OWED_TRIED_AT",
    "CHECK_OWED_TRIES",
    "COUNT_APART",
    "COUNT_KEYS",
    "COUNT_WAIT",
    "DRIVE_END",
    "DRIVE_OWED",
    "DRIVE_OWED_KEYS",
    "DRIVE_OWED_TRIED_AT",
    "DRIVE_OWED_TRIES",
    "Demand",
    "ENDED",
    "FAULTS",
    "FIRST_RANK",
    "FirstRefused",
    "HELD",
    "HELD_DRIVE",
    "HOLDING",
    "IdInUse",
    "Job",
    "KEEPS_CLASS",
    "KEPT",
    "LATCH_FAILURES",
    "NEEDS",
    "NEEDS_LEAD",
    "NEEDS_NOTHING",
    "NEEDS_TENDER",
    "NEEDS_VALUES",
    "NEVER_STARTED",
    "NewEvent",
    "NewJob",
    "OPEN",
    "PICKABLE",
    "PUT_ASIDE",
    "QueueEvent",
    "REQUEUES",
    "REQUEUE_AT",
    "RUN_MARK",
    "Ranked",
    "STATES",
    "UNCLASSED",
    "add",
    "add_base",
    "add_event",
    "bases",
    "building",
    "check_decision",
    "demand",
    "demands",
    "displace",
    "drive_put_back",
    "drop_demand",
    "end_base",
    "end_unaccepted",
    "event_line",
    "events",
    "events_log",
    "expire_base",
    "failures_in_a_row",
    "find",
    "fork_requests",
    "get",
    "get_base",
    "get_event",
    "has_once",
    "held_notices",
    "ids_like",
    "jobs",
    "last_ended",
    "last_event",
    "levels_unread",
    "mark_last_run",
    "needs_of",
    "notice",
    "notice_resolved",
    "notices_since",
    "of_request",
    "owed_checks",
    "owed_drives",
    "positions",
    "pull_refused",
    "release_drive",
    "replace",
    "set_told",
    "shared_order",
    "stage_jobs",
    "sweep",
    "table_bases",
    "trying",
    "untold",
    "update",
    "waiting_since",
    "walk_key",
    "walk_order",
    "write_first_ranks",
    # keep-sorted end
]
