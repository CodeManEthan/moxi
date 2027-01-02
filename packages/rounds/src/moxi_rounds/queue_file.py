"""A repo's merge queue: the file of its events, and the queue as read from them.

A queue project (`land = "queue"`) keeps one file per repo, `queue.jsonl` in the folder
`queue/<repo>` of rounds' state directory (`queue_dir`). Each line is one event, a JSON
object with `event` (its kind, one of `KINDS`) and `at`; every write appends under the
file's lock (`append`, `appending`), and the file never rolls, since the queue is read
from the whole of it. Nothing else holds the queue's state: `read` folds the file into a
`Queue` each time. While `kept` is open for a repo, this process keeps the events it has
parsed and parses only what was appended since, and `read` folds those; a process that
reads the file once opens nothing.

**The short form** (`kept` and `read` with `short`) gives each `run` event without the
fields `SHORT_LEFT_OUT` names, the bulk of a long file, which no reader of the page's
board reads: a run's members, batches, notices and lines read as in the whole form, each
event at its line. It is a kept file of its own: a reader that does not ask for it gets
whole events, whichever form this process opened first.

The kinds:

- `join`: a build joined, at its tip `tip` (`T`) with the target's head `main` (`J`),
  `urgent` or not, by `by`, and, for a build with a level on record, its `level`, the
  `as_set` it was recorded with and its `rank`.
- `left`: a member left (`reason`: "by hand", "moved", or the gate that failed), by
  `by`.
- `urgent`: a member waiting at `tip` was made urgent, by `by`, after it joined: it is
  taken from then on as if it had joined urgent, while it has no level.
- `level`: a waiting member's level changed where it stands: its `level`, `as_set` and
  `rank`, which replace its join's.
- `batch`: a candidate was built (`state` "built", with its `id`, `n`, `main` (`B`),
  `branch` and `members`, `on`, the batch below it when stacked, and `source`,
  `[batch id, index]`, when it is one of the groups an ended batch named, and `alone`
  when it was built of one member at a level that runs alone) or ended
  (`state` "ended", with why, and `regroups`, the
  groups of its members, each a list of `[round, stage, tip]`, to be built as batches of
  their own: the halves of a split, or a half rebuilt without a member or on a moved
  target).
- `run`: what the lander read of a batch's CI run or did to it, or, with `head` and no
  batch, of the target's full run at `head`: a read, a rerun, `ci.local` there, a push
  of the head to the target's `ci` ref, and giving the head up after two pushes showed
  no run. A configured queued-job move adds a `move wait`, `move route`, `move rerun`,
  `move unroute` and final `move`, all joined by `move`; its cancel is a `cancel` whose
  `purpose` is `move`. A batch's run may also be a `carry`: one attempt to land the batch on a moved
  target, with `onto`, `base`, `commit` (the merge), `carried`, `why` when it was not,
  main's `paths`, the `shared` and `meeting` paths, `ignored` (`batch` and `main`, the
  paths of each side that left the count as bookkeeping or a checked lockfile),
  `rebuilt` (the generated paths the merge rebuilt, by `<round> <stage>`) and `check`,
  the check of the merge: its `kind` (`scoped`, `local` or `none`), `same_tree` (the
  green commit whose tree the merge's is, or None), and for a run its `argv`,
  `exit_code`, `ended`, `duration_s`, `output` and the check lock's place. A
  `carry wait` is a carry whose check the machine ended (the check line was not free in
  time, memory, the time limit, a signal or exit 75), so the next pass carries the
  batch again: `onto`, `commit`, `reason` and `check`. A `carry check` records the start
  of a carry's check, which runs in the background: `onto`, `commit`, `base`, the check's
  kind (`check_kind`: `scoped` or `local`), its `argv`, `place` (the carry worktree) and
  `tag`; the `carry` or `carry wait` the pass that reads its end writes follows it. A
  check ended before its result is a `carry check ended`, which counts nothing: `onto`,
  `commit`, `tag` and `why` (the target moved, a member left, the batch ended, or the
  lander that started it ended), and `left`, the pids of an ended lander's check the
  next lander could not end, which hold the batch's carry until a record without them
  follows. A `carry merge` is the batch's merge onto `onto`, made once and used again
  while `onto` is where the batch goes: `onto`, `base`, `commit`, main's `paths`,
  `shared`, `meeting`, `ignored` and `rebuilt`, as its `carry` holds them; the carry asks
  its path rule again with the settings of the pass that uses it. A lander from before
  the kind passes over it and merges again. A `local check` records the start of a
  batch's local check, which runs in
  the background: `commit`, its `argv`, `place` (the local check's worktree), `tag`, and
  `head` for one at the batch's base; its `local` or `local wait` follows it, or a
  `local check ended`, which counts nothing: `commit`, `tag`, `why` (the batch ended, it
  made way for an older batch's run, it could not run, its result at the base went to
  the target's head, an install update ended it, or the lander that started it ended),
  `head` for one at the base, and `left`, the pids that could not be ended, which keep
  every run of the lander out of the check line until a record without them follows.
  A `reach` run, and a carry's
  `reach` and flat `ci.local` fields, are found only in records from before the carry
  took its check from the scoped check; they are read as before.
  A batch's `read` carries the clock's time of the read (`at_s`, absent from reads
  recorded before it was written). A `held` run is the critical hold's decision on a batch
  built of others that ran when the hold started: its `decision` (`finish`, `land` or
  `end`), its estimated CI time left (`left_s`), when it is ended if still running
  (`until`, for `finish` and `land`), `at_s`, and the hold it belongs to (`hold`, the
  line of that hold's `on` event).
- `landed`, `ejected`: a member's end in a batch, with its `landing` or `reason`. A
  carried landing names `carried`: the head it was carried onto, the merge, and the
  candidate whose run was read.
- `waiting`: the lander waits on something outside the queue (`reason`), with `on`
  when a red stacked batch waits on its lower batch.
- `keyring wait`: GitHub CI waits for the desktop keyring (`reason` and `notice`),
  or goes on again (`state` is `resumed`).
- `lock wait`: a member's round lock was busy for a read or write; a later `ready`
  state ends that wait.
- `merge failed`: a waiting member's merge failed at `head` (no conflict, no hook's
  refusal) while another build's merge went through there, with git's `code` and
  `output`, or its round couldn't be read (`unread`) while another's was. It folds as a
  count on the member's newest join (`Member.merge_failures`), which a batch that takes
  the member clears. An older lander passes over it.
- `hold`: a member was set aside: by the presence rule (its batch, `failures`,
  `comparison`), or with `cause` "merge" for a merge or a read of its round that kept
  failing (`reason` with git's words). It waits, held, until it is finished again or
  leaves.
- `round write`: a mirror into a member's round log is owed or done.
- `finish owed`, `finish done`: a landed member's finish and notices are owed, then
  complete, or, with `refused`, given up for a cause other than a busy lock.
- `cancel`: cancellation of an ended batch's unfinished CI runs is owed or done. For a
  landed batch it records its `attempts` and is `refused` when the retries run out. For a
  running batch or target read, an ask is `asked` or `refused` with its run ids and
  `asked_s`, then `done` once those runs have ended.
- `paused`, `resumed`: the queue stopped taking members that are not urgent, with its
  `reason`, and started again.
- `red`, `green`: a full run on the target at `head` as the lander read it, with its
  `run` (a candidate's, where a batch read the full workflows at the commit that
  landed), the landings it `covers` and, for red, its `failures` and its red
  spell: the head the spell started at (`since`), main's `owner` and the build that
  makes it the owner (`owning`), and `starts` on the run that starts the spell.
- `flaky`: one test a focused retest excused as flaky at main, with its repo-wide key,
  batch, main head, candidate and rolling seven-day count; `listed` marks the excuse
  that put it on the flake list.
- `told`: a message the lander sent or could not send, with what comms reported.
- `critical hold`: the lander's critical hold started (`state` "on", with the build it
  started for, named as a member's, and `at_s`) or lifted (`state` "off", with `at_s`).
  It decides nothing about whether the hold is on, which `Queue.critical_hold` reads from
  the rest of the file: it keeps a hold's place, so that its start and lift are told once and each
  running batch is decided once per hold, its record (a `held` run) naming the hold by the
  line of its `on` event.

Several batches run at once while candidates stack, or while a red batch is split
(`running_batches`); a group an ended batch named and no batch has been built from yet
is `regrouped`.

**Trees** (`Queue.trees`). A batch's parent is the batch its `on` names, the batch it
stands on, else the batch its `source` names; its root is the first batch up that chain
with neither. Only a survivors group outside a hunt, built on a running batch as a stack
is, in a full pass or during a carry's check, has both, and it belongs to the tree of the
batch it stands on. A file with no batch that has both reads the same whichever of the two
is asked first. A root's tree is the root and every batch whose
root it is. A batch belongs to a hunt when a batch of its root's tree ended `halved`
(`HALVED`); a hunt is such a tree with a batch running. A batch built `beside`
(`Batch.beside`) is an ordinary batch the lander built while a hunt ran, and a tree whose root is one is a beside tree. A batch
stacked on a beside batch, or on a batch stacked on one, belongs to its tree; while one
hunt runs, the stack stands on the newest running batch of the one beside tree
(`Trees.beside_tree`). The
landing order puts every batch of a tree whose root is not a beside batch first, in
batch-number order, then each beside tree by its root's number; with no beside batch it
is batch-number order.

**A member** is a build's newest `join` and what came after it. It is waiting until it
leaves, lands or is ejected; while a batch that names it has been built and not ended,
it is in that batch, and a batch that ends without landing or ejecting it puts it back
to waiting in its place. An end at a tip other than the member's (a `landed` at the
tip it had in a batch, after it joined again at a newer one) leaves it as it is. A
member that left after its batch's candidate reached the target lands with that batch
all the same: its `landed`, naming `left_late`, follows the `left`.

**Levels.** A member's level, `as_set` and rank are its newest `level` event's, else its
join's; a member with neither stands at the plain level, rank 0. It is **old urgent**
when it is marked urgent (its join or an `urgent` event) and has no level: once a level
is on record, an urgent mark moves nothing. Waiting members stand in four bands
(`Member.band`): those at a level whose `as_set` runs alone; the old urgent ones, with
those whose `as_set` keeps the urgent place; those at a batched level; those at the
level that never runs.
Within a band they go by level order (`levels.placed`, from rounds' config, read only
when a member carries a level), then rank, higher first, then join line (`waiting`). So
with no member at a level the order is as before levels: urgent first, each group in
join order.
Members at a never level stay in the queue and are never taken; `live` leaves them out.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from moxi import exit as exits
from moxi import files

from . import levels as level_table
from . import log, paths, write
from .errors import RoundsError
from .settings import LEVEL_RUNS

#: The folder, in rounds' state directory, of each repo's queue folder.
QUEUE_DIR = "queue"
#: The queue file's name in a repo's queue folder.
QUEUE_FILE = "queue.jsonl"

JOIN = "join"
LEFT = "left"
BATCH = "batch"
RUN = "run"
LANDED = "landed"
EJECTED = "ejected"
CANCEL = "cancel"
CRITICAL_HOLD = "critical hold"
FLAKY = "flaky"
FINISH_DONE = "finish done"
FINISH_OWED = "finish owed"
KEYRING_WAIT = "keyring wait"
LOCK_WAIT = "lock wait"
MERGE_FAILED = "merge failed"
ROUND_WRITE = "round write"
WAITING = "waiting"
PAUSED = "paused"
RESUMED = "resumed"
RED = "red"
GREEN = "green"
TOLD = "told"
HOLD = "hold"
RELEASED = "released"
URGENT = "urgent"
LEVEL = "level"
#: Every kind of event the file holds.
KINDS = (
    BATCH,
    CANCEL,
    CRITICAL_HOLD,
    EJECTED,
    FINISH_DONE,
    FINISH_OWED,
    FLAKY,
    GREEN,
    HOLD,
    JOIN,
    KEYRING_WAIT,
    LANDED,
    LEFT,
    LEVEL,
    LOCK_WAIT,
    MERGE_FAILED,
    PAUSED,
    RED,
    RELEASED,
    RESUMED,
    ROUND_WRITE,
    RUN,
    TOLD,
    URGENT,
    WAITING,
)

#: A batch's states: built and not yet ended, or ended.
BUILT = "built"
ENDED = "ended"
#: Why a red batch ended split in two halves: its tree is a hunt while a batch of it runs.
HALVED = "halved"

#: A member's states.
QUEUED = "queued"
IN_BATCH = "in batch"
HELD = "held"
#: The `cause` of a hold for a merge or a round read that kept failing.
MERGE_CAUSE = "merge"
#: The reasons a member leaves that are not a gate: `finish --leave`, and a branch that
#: moved after the member joined.
BY_HAND = "by hand"
MOVED = "moved"
#: The kind of a `run` event that records a read of CI.
READ_KIND = "read"
#: The kind of a `run` event that lists a red batch's failures, once past its rerun.
FAILURES_KIND = "failures"
#: The start of a candidate's local branch name, `queue-<B12>-<n>`.
BRANCH_PREFIX = "queue-"
#: What a level's `as_set` may say of how its members run.
ALONE, BATCHED, NEVER = LEVEL_RUNS
#: A waiting member's band (`Member.band`), in the order the bands are taken.
ALONE_BAND, URGENT_BAND, BATCHED_BAND, NEVER_BAND = range(4)


def queue_dir(repo: str, env=None) -> Path:
    """The repo's queue folder: its queue file, the lander's lock and the lander's log."""
    return paths.state_dir(env) / QUEUE_DIR / repo


def queue_file(repo: str, env=None) -> Path:
    return queue_dir(repo, env) / QUEUE_FILE


#: The fields of a `run` event the short form leaves out: what a read found of the
#: run's workflows, what a move waited on and the jobs before it, and the command lines
#: (`argv`, also within its `check`).
SHORT_LEFT_OUT = frozenset({"argv", "before_jobs", "waiting", "workflows"})


def _short(event):
    """`event` as the short form gives it: a `run` event without `SHORT_LEFT_OUT`;
    every other event, and a line that is no object, as it is."""
    if not isinstance(event, dict) or event.get("event") != RUN:
        return event
    made = {key: value for key, value in event.items() if key not in SHORT_LEFT_OUT}
    check = made.get("check")
    if isinstance(check, dict) and "argv" in check:
        made["check"] = {key: value for key, value in check.items() if key != "argv"}
    return made


def _kept_key(path: Path, *, short: bool) -> str | tuple[str, str]:
    """What the kept events of the file at `path` are held under, in the form asked."""
    return (str(path), "short") if short else str(path)


@dataclass
class _Kept:
    """The events one process keeps of one queue file while `kept` is open: the parsed
    `events`, the onward read's `mark` at their end, the file's `(size, time of change)`
    then (`stamp`), and whether the file ends in a line with no line end (`partial`)."""

    events: list[dict] = field(default_factory=list)
    mark: files.Mark | None = None
    stamp: tuple[int, int] | None = None
    partial: bool = False

    def reset(self) -> None:
        self.events, self.mark, self.stamp, self.partial = [], None, None, False


#: The kept events of each open queue file, by its path (with "short" beside it for the
#: short form, `_kept_key`), and how many `kept` blocks hold each; `_kept_lock` guards
#: both, so two threads of one process can read.
_kept_lock = threading.Lock()
_kept_open: dict[str | tuple[str, str], _Kept] = {}
_kept_depth: dict[str | tuple[str, str], int] = {}


@contextmanager
def kept(repo: str, env=None, *, short: bool = False) -> Iterator[None]:
    """Keep the parsed events of the repo's queue file in this process for the block:
    while it is open, `read` and `appending` parse only what was appended since the
    last read, through the core's onward read, and each call still folds its own
    `Queue`. The events are shared between those queues, so nothing may change one.
    Outside the block every read parses the whole file, as before. With `short` the
    short form is kept, for `read` with `short` alone."""
    key = _kept_key(queue_file(repo, env), short=short)
    with _kept_lock:
        if key not in _kept_open:
            _kept_open[key] = _Kept()
            _kept_depth[key] = 0
        _kept_depth[key] += 1
    try:
        yield
    finally:
        with _kept_lock:
            _kept_depth[key] -= 1
            if _kept_depth[key] <= 0:
                del _kept_open[key], _kept_depth[key]


def _refresh(entry: _Kept, path: Path, *, short: bool = False) -> None:
    """Bring `entry`'s events up to the file at `path`, under `_kept_lock`: parse only
    what was appended since `entry`'s mark, or the whole file when the onward read's
    checks refuse the mark or the file kept its size with another time of change. A
    last line with no line end is left for the next read (`entry.partial`); a file
    taken away reads as no events. With `short` the events are kept in the short
    form."""
    try:
        before = path.stat()
    except FileNotFoundError:
        entry.reset()
        return
    mark = entry.mark
    if entry.stamp is not None and before.st_size == entry.stamp[0] \
            and before.st_mtime_ns != entry.stamp[1]:
        mark = None
    try:
        with files.open_onward(path, mark) as onward:
            whole = not onward.same
            # Each event is shortened as it is parsed: the whole ones, several times the
            # file's size in memory, are never all held at once.
            parsed = (json.loads(raw) for _start, raw in onward.lines() if raw.strip())
            new = [_short(one) if short else one for one in parsed]
            new_mark = onward.mark()
            new_stamp = (onward.end, onward.stat.st_mtime_ns)
            partial = onward.position < onward.end
    except FileNotFoundError:
        entry.reset()
        return
    entry.events = new if whole else entry.events + new
    entry.mark, entry.stamp, entry.partial = new_mark, new_stamp, partial


class EndsPartly(RoundsError, ValueError):
    """The queue file of `repo` ends in a line with no line end, so it takes no event."""

    exit_code = exits.REFUSED

    def __init__(self, repo: str, path: Path):
        super().__init__(f"{repo}'s {path.name} ends in a line with no line end: "
                         "nothing is appended",
                         f"mend or remove the last line of {path}")


def ends_partly(repo: str, env=None) -> bool:
    """Whether the repo's queue file ends in a line with no line end, read under its lock,
    so that a line another process is writing is not taken for one."""
    path = queue_file(repo, env)
    if not path.exists():
        return False
    with files.lock(path.with_name(path.name + ".lock"), timeout_s=60):
        return _ends_partly(path)


def _ends_partly(path: Path) -> bool:
    """Whether the file at `path` ends in a line with no line end."""
    try:
        with path.open("rb") as fh:
            fh.seek(0, 2)
            if fh.tell() == 0:
                return False
            fh.seek(-1, 2)
            return fh.read(1) != b"\n"
    except FileNotFoundError:
        return False


@dataclass(frozen=True)
class BadLine:
    """A line of a queue file that `read` can't take: its number, from 1, and why
    (`why`, in words)."""

    line: int
    why: str


def bad_line(repo: str, env=None) -> BadLine | None:
    """The first line of the repo's queue file that `read` can't take: bytes that are
    not UTF-8, text that is not JSON, or JSON that is no object. None when every line is
    one, or there is no file. Read without the file's lock and changing nothing, so the
    doctor can name the line that `read` raises on; a cut-off last line is one too, which
    `ends_partly` reads under the lock."""
    found = _events_or_bad(repo, env)
    return found if isinstance(found, BadLine) else None


def read_or_bad(repo: str, env=None) -> Queue | BadLine:
    """The repo's queue as `read` gives it from the whole file, or its `bad_line`, from
    one parse of the file. Raises what `fold` does on a line whose fields can't be
    folded."""
    events = _events_or_bad(repo, env)
    return events if isinstance(events, BadLine) else fold(repo, events)


def _events_or_bad(repo: str, env=None) -> list[dict] | BadLine:
    try:
        data = queue_file(repo, env).read_bytes()
    except FileNotFoundError:
        return []
    events = []
    for number, raw in enumerate(data.split(b"\n"), start=1):
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            return BadLine(number, "not UTF-8")
        if not text.strip():
            continue
        try:
            event = json.loads(text)
        except ValueError:
            return BadLine(number, "not JSON")
        if not isinstance(event, dict):
            return BadLine(number, "JSON but no object")
        events.append(event)
    return events


@dataclass
class Member:
    """One build in the queue, from its newest `join`: the round `name`, the `stage`,
    the tip `tip` it joined at, the target's head `main` then, whether it is `urgent`,
    who joined it (`by`), when (`joined_at`) and its join's line (`line`, from 1);
    `urgent_by`, who made it urgent after it joined (an `urgent` event).
    `state` is `QUEUED`, `IN_BATCH`, or the kind of its end (`LANDED`, `EJECTED`,
    `LEFT`); `batch` the batch it is in or ended in; `reason` why it left or was
    ejected; `blocker`, for a conflict, the member (`<round> <stage>`) or target it
    conflicts with; `landing` where it landed. `level`, `as_set` and `rank` are its
    newest `level` event's, else its join's; `level` is None for a member with no
    level on record. `batch_level` is the level it stood at when its newest batch was
    built (None for no level), which that batch keeps until it ends.
    `merge_failures` counts its `merge failed` events since its join or the newest
    batch that took it; `cause` is its hold's, for a held member."""

    name: str
    stage: str
    tip: str
    main: str | None
    urgent: bool
    by: str | None
    joined_at: str | None
    line: int
    state: str = QUEUED
    batch: str | None = None
    reason: str | None = None
    landing: str | None = None
    blocker: str | None = None
    ended_at: str | None = None
    urgent_by: str | None = None
    level: str | None = None
    as_set: dict = field(default_factory=dict)
    rank: int = 0
    batch_level: str | None = None
    merge_failures: int = 0
    cause: str | None = None

    @property
    def key(self) -> tuple[str, str]:
        return (self.name, self.stage)

    @property
    def old_urgent(self) -> bool:
        """Whether it is marked urgent and has no level on record: an urgent mark from
        before levels. Once a level is on record, the level is all that is read."""
        return self.urgent and self.level is None

    @property
    def runs(self) -> str:
        """How it runs, as its level's `as_set` says: `alone`, `batched` or `never`;
        `batched` for a member with no level."""
        if self.level is None:
            return BATCHED
        runs = self.as_set.get("runs")
        return runs if runs in LEVEL_RUNS else BATCHED

    @property
    def lands_while_paused(self) -> bool:
        """Whether its level's `as_set` lets it be taken while the queue is paused."""
        return self.level is not None and self.as_set.get("lands_while_paused") is True

    @property
    def before_plain(self) -> bool:
        """Whether its level's `as_set` stands it before the plain level."""
        return self.level is not None and self.as_set.get("side") == level_table.BEFORE

    @property
    def band(self) -> int:
        """Its band among the waiting: at a level that runs alone; old urgent, or at a
        level whose `as_set` keeps the urgent place; at a batched level (or none); at the
        level that never runs."""
        runs = self.runs
        if runs == ALONE:
            return ALONE_BAND
        if self.old_urgent or (self.level is not None
                               and self.as_set.get("keeps_urgent_place") is True):
            return URGENT_BAND
        return NEVER_BAND if runs == NEVER else BATCHED_BAND

    @property
    def waiting(self) -> bool:
        return self.state in (QUEUED, IN_BATCH, HELD)


@dataclass
class Batch:
    """One candidate: its `id` (`<B12>-<n>`), number `n`, the base `main` it was built
    on, its local `branch`, its `members` as `(name, stage, tip)` in merge order,
    the `candidate` commit, whether it has `ended` and why (`why`), the newest `run`
    event about it (a read, a reach, a carry, or what was done to its CI) and every
    one (`runs`), the group of an ended batch it was built
    from (`source`), the batch below it when stacked (`on`), the groups its end named
    (`regroups`), the branch it lands on (`target`), whether it was built beside a
    hunt (`beside`, false for every batch whose `built` event does not say so), and
    whether it was built of a member that runs alone (`alone`, likewise)."""

    id: str
    n: int
    main: str
    branch: str
    members: tuple[tuple[str, str, str], ...]
    candidate: str | None = None
    ended: bool = False
    why: str | None = None
    run: dict | None = None
    runs: list[dict] = field(default_factory=list)
    source: tuple[str, int] | None = None
    on: str | None = None
    regroups: list[tuple[tuple[str, str, str], ...]] = field(default_factory=list)
    regroup_roles: list[str | None] = field(default_factory=list)
    regroup_ids: list[str | None] = field(default_factory=list)
    target: str | None = None
    role: str | None = None
    group_id: str | None = None
    comparison: str | None = None
    beside: bool = False
    alone: bool = False


def deciding_jobs_run(batch: Batch) -> bool:
    """Whether the jobs that decide `batch` may still run: false once its newest read is
    green, or red or cancelled with its failures listed (past its rerun). A batch that
    reads green may still hold runners for jobs that gate nothing."""
    read = next((one for one in reversed(batch.runs) if one.get("kind") == READ_KIND),
                None)
    reading = None if read is None else read.get("reading")
    if reading == GREEN:
        return False
    return not (reading in (RED, "cancelled")
                and any(one.get("kind") == FAILURES_KIND for one in batch.runs))


@dataclass(frozen=True)
class CriticalHold:
    """What `Queue.critical_hold` finds: the `member` the hold is for, and the running
    batch it is in (`batch`), None while it waits."""

    member: Member
    batch: Batch | None = None


@dataclass(frozen=True)
class Trees:
    """The batches as trees, as `Queue.trees` reads them: each batch's root by id
    (`roots`), the ids of the roots whose tree holds a batch ended `halved` (`halved`),
    and the batches built and not ended (`running`), oldest first."""

    roots: dict[str, Batch]
    halved: frozenset[str]
    running: tuple[Batch, ...]

    def root(self, batch: Batch) -> Batch:
        """The root of `batch`'s tree: itself when it has no parent in the file."""
        return self.roots.get(batch.id, batch)

    def hunting(self, batch: Batch) -> bool:
        """Whether `batch` belongs to a hunt: a batch of its root's tree ended
        `halved`. Read by root, never by its own `source` chain alone."""
        return self.root(batch).id in self.halved

    def order(self, batch: Batch) -> tuple[bool, int, int]:
        """`batch`'s place in the landing order: every batch of a tree whose root is
        not a beside batch first, by number, then each beside tree by its root's
        number, its batches by number."""
        root = self.root(batch)
        return (root.beside, root.n if root.beside else 0, batch.n)

    def landing_order(self) -> list[Batch]:
        """The running batches in the landing order."""
        return sorted(self.running, key=self.order)

    def hunts(self) -> list[Batch]:
        """The roots of the running hunts, each once, by number: trees that hold a
        halving and a running batch."""
        found = {self.root(one).id: self.root(one) for one in self.running
                 if self.hunting(one)}
        return sorted(found.values(), key=lambda one: one.n)

    def beside_holder(self) -> Batch | None:
        """The root of the first running tree, in the landing order, that holds no
        halving: while one runs, no beside batch starts. None when every running batch
        belongs to a hunt."""
        return next((self.root(one) for one in self.landing_order()
                     if not self.hunting(one)), None)

    def beside_open(self) -> bool:
        """Whether the running batches leave room for a beside batch: exactly one hunt
        runs and every running batch belongs to it (so at least one runs, none belongs
        to a tree without a halving, and fewer than two hunts run)."""
        return self.beside_holder() is None and len(self.hunts()) == 1

    def beside_tree(self) -> tuple[Batch, ...]:
        """The running batches, in the landing order, of the beside tree a stack may
        stand on: while exactly one hunt runs and every other running batch belongs to
        one tree whose root was built beside (a tree with no halving, since one with a
        halving is a hunt). Empty otherwise."""
        if len(self.hunts()) != 1:
            return ()
        others = [one for one in self.landing_order() if not self.hunting(one)]
        roots = {self.root(one).id for one in others}
        if len(roots) != 1 or not self.root(others[0]).beside:
            return ()
        return tuple(others)


@dataclass
class Queue:
    """A repo's queue as its file reads now: every `member` by `(name, stage)` (the newest
    join of each), the `batches` in order, the pause's reason (`paused`, None when not
    paused), the target's full runs read (`mains`, each a `red` or `green` event), what
    the lander did to them (`head_runs`, the `run` events with a `head`), the `told`
    events, the newest `waiting` event (None once a batch moved past it), the active
    `keyring wait` event, every event
    in order (`events`), and the batch each run a batch's `read` event recorded was
    read for, by the run's id (`candidate_runs`)."""

    repo: str
    members: dict[tuple[str, str], Member] = field(default_factory=dict)
    batches: list[Batch] = field(default_factory=list)
    paused: str | None = None
    mains: list[dict] = field(default_factory=list)
    head_runs: list[dict] = field(default_factory=list)
    told: list[dict] = field(default_factory=list)
    waiting_on: dict | None = None
    keyring_wait: dict | None = field(default=None, kw_only=True)
    events: list[dict] = field(default_factory=list)
    candidate_runs: dict[str, str] = field(default_factory=dict)
    levels: tuple | None = field(default=None, repr=False, compare=False)
    _by_id: dict[str, list[Batch]] = field(
        default_factory=dict, init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        for one in self.batches:
            self._by_id.setdefault(one.id, []).append(one)

    def member(self, name: str, stage: str) -> Member | None:
        return self.members.get((name, stage))

    def waiting(self) -> list[Member]:
        """The members that wait to be taken into a batch, in the order they are taken:
        by band (`Member.band`), then level order, then rank, higher first, then join
        line. The levels are read from rounds' config (`levels`, when not given) only
        when a waiting member carries a level; with none, the order is urgent first,
        each group in join order."""
        found = [one for one in self.members.values() if one.state == QUEUED]
        return sorted(found, key=self.standing(found))

    def standing(self, members: list[Member]) -> Callable[[Member], tuple]:
        """The key that orders `members` as `waiting` does."""
        order = self.level_order(members)
        return lambda one: (one.band, 0 if one.band == URGENT_BAND else order(one),
                            -one.rank, one.line)

    def level_order(self, members: list[Member]) -> Callable[[Member], int]:
        """The order of each of `members`' level: the plain level's for a member with no
        level or in the old urgent band. Rounds' config is read only when one of
        `members` carries a level; with none, every member reads 0."""
        if not any(one.level is not None for one in members):
            return lambda _one: 0
        table = self.level_table()
        plain = level_table.plain(table).order

        def order(one: Member) -> int:
            if one.band == URGENT_BAND or one.level is None:
                return plain
            return level_table.placed(table, {
                "level": one.level, "as_set": one.as_set, "rank": one.rank})["order"]

        return order

    def level_table(self) -> tuple:
        """The configured levels this queue orders its members by: `levels` when given,
        else rounds' config, read once."""
        if self.levels is None:
            self.levels = level_table.configured()
        return self.levels

    def live(self) -> list[Member]:
        """The members still in the queue (`queued`) that are not at the level that
        never runs: what keeps a lander."""
        return [one for one in self.queued() if one.runs != NEVER]

    def queued(self) -> list[Member]:
        """Every member still in the queue, in a batch or waiting: the running batches'
        members first, in their order, then the waiting ones in the order they are
        taken."""
        first = [
            self.members[(name, stage)] for running in self.running_batches()
            for name, stage, _tip in running.members
            if (name, stage) in self.members
            and self.members[(name, stage)].state == IN_BATCH
            and self.members[(name, stage)].batch == running.id]
        first_keys = {one.key for one in first}
        finishing = [one for one in self.members.values()
                     if one.state == IN_BATCH and one.key not in first_keys]
        finishing.sort(key=lambda one: one.line)
        return first + finishing + self.waiting()

    def position(self, name: str, stage: str) -> int | None:
        """The member's place among those still in the queue, from 1; None when it is
        not in it."""
        for index, one in enumerate(self.queued(), start=1):
            if one.key == (name, stage):
                return index
        return None

    def running(self) -> Batch | None:
        """The newest batch built and not ended, None when none is."""
        return next((one for one in reversed(self.batches) if not one.ended), None)

    def running_batches(self) -> list[Batch]:
        """Every batch built and not ended, oldest first."""
        return [one for one in self.batches if not one.ended]

    def regrouped(self) -> list[tuple[tuple[str, int], list[Member]]]:
        """Each group an ended batch named that no batch has been built from, as its
        source and the members it may build: those that still wait at the tip the group
        names, less any at a level that runs alone or never, which wait at their own
        join line; the one member of a group whose only waiting member runs alone is
        kept, to be built alone as the group. A group with no such member is left out,
        so it keeps back no take and no stack."""
        built = {one.source for one in self.batches if one.source is not None}
        found = []
        for batch in self.batches:
            for index, group in enumerate(batch.regroups):
                if (batch.id, index) in built:
                    continue
                members = [self.members[(name, stage)] for name, stage, tip in group
                           if (name, stage) in self.members
                           and self.members[(name, stage)].state == QUEUED
                           and self.members[(name, stage)].tip == tip]
                if not (len(members) == 1 and members[0].band == ALONE_BAND):
                    members = [one for one in members
                               if one.band in (URGENT_BAND, BATCHED_BAND)]
                if members:
                    found.append(((batch.id, index), members))
        return found

    def group_fields(self, source: tuple[str, int]) -> dict:
        """The additive fields of an ended batch's source group."""
        batch = self.batch(source[0])
        if batch is None or source[1] >= len(batch.regroups):
            return {}
        index = source[1]
        return {"role": batch.regroup_roles[index], "group_id": batch.regroup_ids[index]}

    def held(self) -> list[Member]:
        """The members set aside by a presence hold, in join order."""
        return sorted((one for one in self.members.values() if one.state == HELD),
                      key=lambda one: one.line)

    def critical_hold(self) -> CriticalHold | None:
        """Whether the critical hold is on, and the member it is for: the member of a
        running batch recorded `alone`; else the first member at a level that runs alone
        that waits, in the line or in an unbuilt source group (`waiting`'s order); else
        one at such a level in a running batch built of others. None when none of these
        is in the file. A member set aside by a presence hold (`held`) does not count,
        and no level's name is read."""
        for batch in self.running_batches():
            if batch.alone and batch.members:
                name, stage, _tip = batch.members[0]
                member = self.members.get((name, stage))
                if member is not None:
                    return CriticalHold(member, batch)
        alone = [one for one in self.members.values()
                 if one.state == QUEUED and one.band == ALONE_BAND]
        if alone:
            return CriticalHold(min(alone, key=self.standing(alone)))
        for batch in self.running_batches():
            for name, stage, _tip in batch.members:
                member = self.members.get((name, stage))
                if (member is not None and member.state == IN_BATCH
                        and member.batch == batch.id and member.band == ALONE_BAND):
                    return CriticalHold(member, batch)
        return None

    def main_at(self, head: str) -> dict | None:
        """The newest `red` or `green` event of the target's full run at `head`."""
        return next((one for one in reversed(self.mains) if one.get("head") == head), None)

    def is_target_red(self) -> bool:
        """Whether the target is known red: the newest full run read on it is `red`."""
        return bool(self.mains) and self.mains[-1].get("event") == RED

    def batch(self, batch_id: str) -> Batch | None:
        """The first batch of `batch_id`, as the file built it."""
        return (self._batches_of(batch_id) or [None])[0]

    def _batches_of(self, batch_id: str) -> list[Batch]:
        """Every batch of `batch_id`, in the order built."""
        return self._by_id.get(batch_id, [])

    def trees(self) -> Trees:
        """The batches as trees: each one's root (parents through `on`, then `source`),
        the roots whose tree holds a halving, and the running batches."""
        by_id = {one.id: one for one in self.batches}
        roots: dict[str, Batch] = {}

        def root_of(batch: Batch) -> Batch:
            chain: list[Batch] = []
            seen: set[str] = set()
            found = batch
            while found.id not in roots:
                chain.append(found)
                seen.add(found.id)
                parent_id = found.on if found.on is not None else (
                    found.source[0] if found.source else None)
                parent = by_id.get(str(parent_id)) if parent_id is not None else None
                if parent is None or parent.id in seen:
                    roots[found.id] = found
                    break
                found = parent
            top = roots[found.id]
            for one in chain:
                roots[one.id] = top
            return top

        for one in self.batches:
            root_of(one)
        halved = frozenset(roots[one.id].id for one in self.batches
                           if one.ended and one.why == HALVED)
        return Trees(roots=roots, halved=halved,
                     running=tuple(one for one in self.batches if not one.ended))


def read(repo: str, env=None, *, short: bool = False) -> Queue:
    """The repo's queue as its file reads now; empty when there is no file. While
    `kept` is open for the repo, the kept events are brought up to date and folded;
    otherwise the whole file is parsed. A line ends at its line end only: a text may
    hold another mark that `str.splitlines` would split at. With `short` the events
    are the short form's, kept while `kept` with `short` is open."""
    path = queue_file(repo, env)
    entry = _kept_open.get(_kept_key(path, short=short))
    if entry is not None:
        with _kept_lock:
            _refresh(entry, path, short=short)
            return fold(repo, entry.events)
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        text = ""
    events = [json.loads(line) for line in text.split("\n") if line.strip()]
    return fold(repo, [_short(one) for one in events] if short else events)


def fold(repo: str, events: list[dict], *, levels: tuple | None = None) -> Queue:
    """The queue that `events`, oldest first, leave; `levels` are the configured levels
    it orders its members by (rounds' config, read when needed, when left out)."""
    queue = Queue(repo=repo, events=list(events), levels=levels)
    for line, event in enumerate(events, start=1):
        _apply(queue, event, line)
    return queue


def _apply(queue: Queue, event: dict, line: int) -> None:
    kind = event.get("event")
    key = (event.get("round"), event.get("stage"))
    member = queue.members.get(key)
    if kind == JOIN:
        queue.members[key] = Member(
            name=str(event.get("round")), stage=str(event.get("stage")),
            tip=str(event.get("tip")), main=event.get("main"),
            urgent=bool(event.get("urgent")), by=event.get("by"),
            joined_at=event.get("at"), line=line, **_level_fields(event))
    elif kind == URGENT and member is not None and member.waiting \
            and event.get("tip") == member.tip:
        member.urgent, member.urgent_by = True, event.get("by")
    elif kind == LEVEL and member is not None and member.waiting:
        fields = _level_fields(event)
        member.level, member.as_set, member.rank = (
            fields["level"], fields["as_set"], fields["rank"])
    elif kind in (LEFT, LANDED, EJECTED) and member is not None \
            and event.get("tip") in (None, member.tip) and (
                member.waiting or _landed_late(member, event)):
        member.state = kind
        member.reason = event.get("reason")
        member.landing = event.get("landing")
        member.blocker = event.get("blocker")
        member.batch = event.get("batch") or member.batch
        member.ended_at = event.get("at")
    elif kind == BATCH and event.get("state") == BUILT:
        batch = Batch(id=str(event.get("id")), n=int(event.get("n") or 0),
                      main=str(event.get("main")), branch=str(event.get("branch")),
                      members=tuple((str(one["round"]), str(one["stage"]), str(one["tip"]))
                                    for one in event.get("members") or ()),
                      candidate=event.get("candidate"),
                      source=(tuple(event["source"]) if event.get("source") else None),
                      on=event.get("on"),
                      target=event.get("target"), role=event.get("role"),
                      group_id=event.get("group_id"), comparison=event.get("comparison"),
                      beside=bool(event.get("beside")), alone=bool(event.get("alone")))
        queue.batches.append(batch)
        queue._by_id.setdefault(batch.id, []).append(batch)
        queue.waiting_on = None
        for name, stage, tip in batch.members:
            one = queue.members.get((name, stage))
            if one is not None and one.state == QUEUED and one.tip == tip:
                one.state, one.batch, one.batch_level = IN_BATCH, batch.id, one.level
                one.merge_failures = 0
    elif kind == BATCH and event.get("state") == ENDED:
        batch = queue.batch(str(event.get("id")))
        if batch is not None:
            batch.ended, batch.why = True, event.get("why")
            groups = event.get("groups")
            if groups is None:
                batch.regroups = [tuple((str(name), str(stage), str(tip))
                                        for name, stage, tip in group)
                                  for group in event.get("regroups") or ()]
                batch.regroup_roles = [None] * len(batch.regroups)
                batch.regroup_ids = [None] * len(batch.regroups)
            else:
                batch.regroups = [tuple((str(one.get(write.ROUND)), str(one.get("stage")),
                                         str(one.get("tip"))) if isinstance(one, dict)
                                        else (str(one[0]), str(one[1]), str(one[2]))
                                        for one in group.get("members") or ())
                                  for group in groups]
                batch.regroup_roles = [group.get("role") for group in groups]
                batch.regroup_ids = [group.get("id") for group in groups]
            if not event.get("keeps_members"):
                for found in queue._batches_of(batch.id):
                    for name, stage, _tip in found.members:
                        one = queue.members.get((name, stage))
                        if one is not None and one.state == IN_BATCH \
                                and one.batch == batch.id:
                            one.state = QUEUED
            if ((queue.waiting_on or {}).get("batch") == batch.id
                    or (queue.waiting_on or {}).get("on") == batch.id):
                queue.waiting_on = None
    elif kind == RUN and event.get("head") and not event.get("batch"):
        queue.head_runs.append(event)
    elif kind == RUN:
        batch = queue.batch(str(event.get("batch")))
        if batch is not None:
            batch.run = event
            batch.runs.append(event)
        if event.get("kind") == READ_KIND:
            queue.candidate_runs.update((str(one), str(event.get("batch")))
                                        for one in event.get("runs") or ())
    elif kind == PAUSED:
        queue.paused = str(event.get("reason") or "paused")
    elif kind == RESUMED:
        queue.paused = None
    elif kind == WAITING:
        queue.waiting_on = event
    elif kind == KEYRING_WAIT:
        queue.keyring_wait = None if event.get("state") == RESUMED else event
    elif kind in (RED, GREEN):
        queue.mains.append(event)
    elif kind == TOLD:
        queue.told.append(event)
    elif kind == MERGE_FAILED and member is not None \
            and member.state in (QUEUED, IN_BATCH) and event.get("tip") == member.tip:
        member.merge_failures += 1
    elif kind == HOLD and member is not None and member.waiting:
        member.state = HELD
        member.batch = event.get("batch") or member.batch
        member.reason = event.get("reason")
        member.cause = event.get("cause")
    elif kind == RELEASED and member is not None and member.state in (HELD, QUEUED):
        member.state = QUEUED
        batch = queue.batch(str(event.get("batch")))
        if batch is not None:
            batch.regroups.append(((member.name, member.stage, member.tip),))
            batch.regroup_roles.append(event.get("role"))
            batch.regroup_ids.append(event.get("group_id"))


def _level_fields(event: dict) -> dict:
    """A join's or `level` event's level, `as_set` and rank, as a member keeps them: no
    level when the event names none, and rank 0 when it gives no whole number."""
    level = event.get("level")
    if not isinstance(level, str) or not level:
        return {"level": None, "as_set": {}, "rank": 0}
    as_set = event.get("as_set")
    rank = event.get("rank")
    return {"level": level, "as_set": dict(as_set) if isinstance(as_set, dict) else {},
            "rank": rank if isinstance(rank, int) and not isinstance(rank, bool) else 0}


def _landed_late(member: Member, event: dict) -> bool:
    """Whether `event` lands a member that left after its batch reached the target: its
    batch and tip are the leave's."""
    return (event.get("event") == LANDED and member.state == LEFT
            and member.batch == event.get("batch") and member.tip == event.get("tip"))


@contextmanager
def appending(repo: str, env=None) -> Iterator[tuple[Queue, Callable[[dict], dict]]]:
    """Hold the queue file's lock for the block and give the queue as it reads under it,
    with an `add(event)` that appends one event (its `at` filled in) and folds it in, so
    a read and the writes that follow from it are one step no other writer splits."""
    path = queue_file(repo, env)
    path.parent.mkdir(parents=True, exist_ok=True)
    with files.lock(path.with_name(path.name + ".lock"), timeout_s=60):
        queue = read(repo, env)
        entry = _kept_open.get(str(path))
        if (entry.partial if entry is not None else _ends_partly(path)):
            raise EndsPartly(repo, path)

        def add(event: dict) -> dict:
            if event.get("event") not in KINDS:
                raise ValueError(f"{event.get('event')!r} is not a queue event")
            written = {"event": event["event"], "at": event.get("at") or log.stamp(),
                       **{key: value for key, value in event.items()
                          if key not in ("event", "at")}}
            files.append_record(path, written, max_bytes=None, durable=True)
            queue.events.append(written)
            _apply(queue, written, len(queue.events))
            return written

        yield queue, add


def append(repo: str, event: dict, env=None) -> dict:
    """Append one event to the repo's queue file under its lock; the event as written."""
    with appending(repo, env) as (_queue, add):
        return add(event)


__all__ = [
    "ALONE",
    "ALONE_BAND",
    "BATCH",
    "BATCHED",
    "BATCHED_BAND",
    "BRANCH_PREFIX",
    "BUILT",
    "BY_HAND",
    "BadLine",
    "Batch",
    "CANCEL",
    "CRITICAL_HOLD",
    "CriticalHold",
    "EJECTED",
    "ENDED",
    "EndsPartly",
    "FINISH_DONE",
    "FINISH_OWED",
    "FLAKY",
    "GREEN",
    "HALVED",
    "HELD",
    "HOLD",
    "IN_BATCH",
    "JOIN",
    "KEYRING_WAIT",
    "KINDS",
    "LANDED",
    "LEFT",
    "LEVEL",
    "LOCK_WAIT",
    "MERGE_CAUSE",
    "MERGE_FAILED",
    "MOVED",
    "NEVER",
    "NEVER_BAND",
    "Member",
    "PAUSED",
    "QUEUE_DIR",
    "QUEUE_FILE",
    "QUEUED",
    "Queue",
    "READ_KIND",
    "RED",
    "RELEASED",
    "RESUMED",
    "ROUND_WRITE",
    "RUN",
    "SHORT_LEFT_OUT",
    "TOLD",
    "Trees",
    "URGENT",
    "URGENT_BAND",
    "WAITING",
    "append",
    "appending",
    "bad_line",
    "ends_partly",
    "fold",
    "kept",
    "queue_dir",
    "queue_file",
    "read",
]
