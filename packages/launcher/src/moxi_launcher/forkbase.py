"""The run queue's fork bases: a Claude session that has done the reading every job of
one kind of work in one repository shares, which those jobs fork instead of starting
fresh.

A base is configured by a rotation entry's `fork_base` table (`rotation.ForkBase`) and is
off without one; Moxi ships none. A job uses only a base of its own rotation entry, work,
repository and model: the registry (`queue_store.Base`) is keyed by entry, work, the
repository's canonical Git common directory (`common_dir`) and the model written in the
table, empty when absent. Sibling worktrees of one repository share a base. Paths compare
by file identity where the system gives one, else
by their real path, without case on Windows and macOS.

**A base is a queue job.** The tick makes a base job, settings `base`, with the table's
work, `repo` as its folder, the materialized base brief (`base_brief`) and its table's
model when named. It has no preset, effort, folders, budget, declaration or bound of its
own. It passes every gate a job passes, walks only its own entry, never continues, and
ends one build: `ready` when it ended `done` and the readings below find it eligible,
else `failed`.

**A job may name its own base** (`queue add --base FILE`, kept as `BASE_BRIEF_FILE` in
its settings): a base brief of its own, such as the one every slice of a stage shares.
The file is read at each tick, and its SHA-256 (`NamedBrief.digest`) joins the key, so
jobs naming the same bytes share one base and two briefs never do. The table serves it as
it serves its own base (folder, budget, entry), but the table's `brief_file`, `inputs` and
`ref` are not read for it: its base job's brief is the file and the ask to write
`state: done`, and its generation is the file and the resolved rows, so no commit makes a
new one. On an entry with no table for the job's work, the job starts fresh
(`NO_TABLE`). Below, "a base" is either kind.

**Which jobs use it.** After the walk gives job J an entry with a table for J's work
(`Bases.decide`), J uses the first table in file order whose resolved model is J's, then
forks or starts fresh at once; no job waits for a base. A job with
reuse off (`queue add --no-reuse`) starts fresh and asks for no base; so does every job
while reuse can't work here (`reuse_unavailable`: no stable-layout flag in the installed
Claude Code, no usage interface 8, turns or cache), or one in another repository or whose
compared rows differ from the base's (`compared_rows`: `api.compared_rows` and the
entry's usage account). Otherwise J forks an eligible base. A ready base that is not
eligible is recorded `expired` with why. J then starts fresh naming why: its base is
building; or its entry's own wall-clock bound is at or under the run limit its preset
gives, which would pass a base job over, the generation is latched, the table's
`builds_per_day` is spent in the last 24 hours, or a failed build's wait (60 seconds after
the first failure in a row, 300 after the second) has not passed; or there is no base, or it expired, is out of date, failed or was displaced, and J asks
for one (`queue_store.demand`).

**Building one** (`Bases.make_demanded`). A base job is a queue job like any other. It
counts against its entry while it launches or runs, or while it waits and the tick's read
of the entries shows that entry accepts it (`Bases.refusal`: the entry is there, takes
its work and keeps its table); at most one base counts per entry. The tick builds bases
only after every ordinary job was tried: one base job per key asked for, where no base
counts for its entry, the entry has a free lane, no build of the key is waiting or
running, and the latch, the failure wait and the budget allow; it walks only its entry and
waits behind ordinary work. An ask for a named base is dropped once no unfinished job
names that file as it reads now. A read that shows no entry accepts a waiting base ends it
(`no-entry-accepts <work>`, its build `displaced`): no failed build and no latch; so
does one its entry's wall-clock bound passes over (`row-refused <entry>: run_limit_s`),
where no base is made or asked for while that pair stays warned. A tick
that can't read its entries ends, reads and builds none. A base holds its lane and place
only until an ordinary job needs them: the tick's displacement pass ends it (`displaced`)
and asks for it again. No count of waiting jobs decides.

**Eligibility** (`Bases.eligible`): the build is `ready` and its session still resolves;
the ref still names its commit; the inputs' digest and the resolved rows' digest are
unchanged; and cache reads it `warm` (`Bases.warmth`). Cache reads the base session and
each of its live forks through `recycle.cache_read`, each under its own launch row's
roots; a live fork is a queue run that forked this build, whose launch row has the base
session as `fork_of` and whose session still resolves, running or ended. The reading
with the smallest age, the newest request, decides (`newest`): a fork's request reads
the base's whole prompt from cache, which keeps that prompt cached for the next fork. A
fork whose reading counts no clock is passed over; with no clock at all, the base's own
reading decides. A base out of date is never kept by a warm fork: those checks come
first. `warm` is eligible at any age; `cold`, `unknown`, `fresh`, `no-cache`, a reading
that raises or has no clock all count as cold. Without cache, or with its
interface unloadable, no base is built or forked (`reuse_unavailable`). A changed commit,
inputs or rows is a new generation; a reading other than `warm` is expiry, which is no
failure, except when a build ends: a base that cache can't read `warm` then is a failed
build, so the failure waits and the latch apply, while one already out of date then ends
`expired`.

**Budget and failures.** Every build, for any cause (`first`, `expiry`, `generation`,
`retry`), spends one of that table's `builds_per_day`, a displaced one and one of a base
its jobs name too; the first job sent fresh by a spent budget is told once per window. Three failed builds of one
generation in a row latch it, told once to the job that asked for the last: its jobs
start fresh until the commit, inputs or rows change. An expired build ends a run of
failures; a displaced one neither adds to it nor ends it.

`gate` reads the paired measurement of fresh checks against forked ones, by weighted cost
and cache writes.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from types import MappingProxyType
from typing import Any

from moxi import modules, times
from moxi.config import ConfigError

from . import api, catalog, presets, queue_store, rotation, store, usage_client

#: How long a git read of a repository's identity may take, in seconds.
GIT_WAIT_S = 10.0
#: How long after a failed build the next build of its generation waits, in seconds: after
#: the first failure in a row, then after the second.
FAILURE_WAITS_S = (60, 300)
#: The rolling window `builds_per_day` counts in, in seconds.
BUDGET_WINDOW_S = 86400
#: The usage and turns interfaces a fork needs for its context warning.
USAGE_INTERFACE, TURNS_INTERFACE = 8, 2
#: The cache interface whose clock reading is a base's only proof of warmth.
CACHE_INTERFACE = 1
#: The gate's pass mark: the fork side's weighted cost and its cache writes per check,
#: each as a share of fresh ones.
GATE_SHARE = 0.80
#: The weights of a run's weighted cost, as usage points weigh tokens.
GATE_WEIGHTS = MappingProxyType({"cache_read": 0.10, "cache_write": 1.25, "output": 5.00})
#: The row the compared rows add for the entry's usage account: a session is kept in the
#: harness home of the account it ran in, so a base built under one can't be forked under
#: another.
USAGE_ACCOUNT_ROW = "usage_account"
#: The queue setting holding the path of the base brief a job names (`queue add --base`).
BASE_BRIEF_FILE = "base_brief_file"
#: Why a job that names a base starts fresh on an entry with no table for its work.
NO_TABLE = "no-fork-base-table"


# -- identity -------------------------------------------------------------------------------


def canonical(path: str) -> str:
    """`path`'s real path, without case on Windows and macOS, whose folders are named
    without case."""
    real = os.path.realpath(path)
    if sys.platform in ("win32", "darwin"):
        return os.path.normcase(real).casefold()
    return real


def common_dir(path: str) -> str | None:
    """The canonical Git common directory of the repository holding `path`, shared by all
    its worktrees; None outside a repository or when git can't read it."""
    try:
        found = subprocess.run(["git", "-C", path, "rev-parse", "--git-common-dir"],
                               capture_output=True, stdin=subprocess.DEVNULL, text=True,
                               timeout=GIT_WAIT_S, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    text = found.stdout.strip()
    if found.returncode != 0 or not text:
        return None
    return canonical(text if os.path.isabs(text) else os.path.join(path, text))


def same_dir(one: str, other: str) -> bool:
    """Whether two directories are one: by file identity where both exist and the system
    gives one, else by canonical path."""
    try:
        return os.path.samefile(one, other)
    except (OSError, ValueError):
        return canonical(one) == canonical(other)


# -- digests --------------------------------------------------------------------------------


def base_brief(table: rotation.ForkBase) -> str:
    """The base job's brief: the table's brief file, the inputs to read, and the ask to
    write `state: done`. It holds nothing of any queued job."""
    return _materialized(Path(table.brief_file).read_text(encoding="utf-8-sig"),
                         table.inputs)


def _materialized(text: str, inputs: Sequence[str] = ()) -> str:
    lines = [text.rstrip(), ""]
    if inputs:
        lines += ["Read each of these files in full:", *(f"- {p}" for p in inputs), ""]
    lines.append("When the reading and setup are done, write `state: done` as the first "
                 "line of this run's hand-off file, then return. Start no other work.")
    return "\n".join(lines) + "\n"


@dataclass(frozen=True)
class NamedBrief:
    """The base brief a job names: the SHA-256 of its file's bytes, and the base job's
    brief, the file's text and the ask to write `state: done`."""

    digest: str
    brief: str


def read_named(path: str) -> NamedBrief:
    """The base brief file at `path` as it reads now. Raises `OSError` when it can't be
    read, `ValueError` when it is not UTF-8 or is empty, and `store.TooLarge` when a base
    job can't hold it."""
    data = Path(path).read_bytes()
    text = data.decode("utf-8-sig").replace("\r\n", "\n")
    if not text.strip():
        raise ValueError("it is empty")
    brief = _materialized(text)
    store._check_size("brief", brief)  # noqa: SLF001 -- the size `add_base` refuses
    return NamedBrief(hashlib.sha256(data).hexdigest(), brief)


def inputs_digest(table: rotation.ForkBase, brief: str) -> str:
    """SHA-256 over the materialized base brief and each input's canonical path and
    bytes."""
    digest = hashlib.sha256(brief.encode("utf-8"))
    for path in table.inputs:
        digest.update(b"\0" + canonical(path).encode("utf-8") + b"\0")
        digest.update(Path(path).read_bytes())
    return digest.hexdigest()


def rows_digest(rows: Mapping[str, object]) -> str:
    """SHA-256 over compared rows, as `compared_rows` gives them."""
    text = json.dumps(dict(rows), sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def generation_of(oid: str, inputs: str, rows: str) -> str:
    return hashlib.sha256(f"{oid}\0{inputs}\0{rows}".encode()).hexdigest()


# -- what reuse needs ------------------------------------------------------------------------


def reuse_unavailable() -> str | None:
    """Why no fork base can serve or be built here, or None: the installed Claude Code
    lacks the stable-layout flag; usage interface 8 or turns (which carry the context
    warning a fork needs) can't be loaded; or cache, which alone can show a base warm, is
    not installed or its interface can't be loaded, so no base could ever be forked."""
    from . import tick

    if not tick.claude_stable_prefix_supported():
        return "Claude Code here lacks " + tick.CLAUDE_STABLE_PREFIX_FLAG
    for name, interface in (("usage", USAGE_INTERFACE), ("turns", TURNS_INTERFACE)):
        found = modules.load(name, interface=interface)
        if not found.ok:
            return f"{name} interface {interface} can't be loaded"
    if not modules.available("cache"):
        return "cache is not installed"
    if not modules.load("cache", interface=CACHE_INTERFACE).ok:
        return f"cache interface {CACHE_INTERFACE} can't be loaded"
    return None


@dataclass(frozen=True)
class Reading:
    """Cache's reading of one session: its kind (`warm`, `cold` ..., `load-failed` for an
    installed cache that can't be loaded) and, when it read a clock, the seconds since the
    session's newest request (`age_s`)."""

    kind: str
    age_s: float | None = None

    @property
    def has_clock(self) -> bool:
        """Whether the reading counted a clock: `warm` or `cold` with an age."""
        return self.kind in ("warm", "cold") and self.age_s is not None


def cache_clock(row: store.LaunchRow, session_id: str,
                env: Mapping[str, str] | None) -> Reading | None:
    """Cache's reading of `session_id` under its launch `row`'s roots, or None without
    cache."""
    from . import recycle

    if not modules.available("cache"):
        return None
    found = modules.load("cache", interface=CACHE_INTERFACE)
    if not found.ok or found.api is None:
        return Reading("load-failed")
    try:
        clock = recycle.cache_read(found.api, row, session_id,
                                   dict(os.environ if env is None else env))
    except Exception:  # noqa: BLE001 -- a failed reading is no warmth
        return Reading("unknown")
    age = getattr(clock, "age_s", None)
    return Reading(str(getattr(clock, "kind", None) or "unknown"),
                   float(age) if isinstance(age, (int, float)) else None)


def newest(base: Reading | None, forks: Sequence[Reading | None]) -> Reading | None:
    """The reading that decides a base's warmth: of the base's and its live forks'
    readings that counted a clock, the one with the smallest age, which read the newest
    request; the base's own reading when none did."""
    clocks = [r for r in (base, *forks) if r is not None and r.has_clock]
    return min(clocks, key=lambda r: r.age_s) if clocks else base


def base_name(entry: str, work: str, model: str | None) -> str:
    """A table or base's short displayed name, including its model when it has one."""
    return f"{entry}/{work}" + (f" model {model}" if model else "")


# -- one tick's decisions --------------------------------------------------------------------


@dataclass(frozen=True)
class Table:
    """One fork-base table as it reads now, for its own base or for one a job names
    (`base_file`, its brief file's SHA-256; its `oid` is then empty): its key and current
    generation."""

    item: rotation.Entry
    table: rotation.ForkBase
    common: str
    oid: str
    brief: str
    inputs: str
    rows: Mapping[str, object]
    rows_digest: str
    base_file: str = ""

    @property
    def key(self) -> queue_store.BaseKey:
        return (self.item.name, self.table.work, self.common, self.table.model or "",
                self.base_file)

    @property
    def generation(self) -> str:
        return generation_of(self.oid, self.inputs, self.rows_digest)


@dataclass(frozen=True)
class Decision:
    """What a job under a fork-base table does: `fresh` (with why) or `fork` (the
    build)."""

    kind: str
    why: tuple[str, ...] = ()
    base: queue_store.Base | None = None


@dataclass
class _View:
    common: str | None
    rows: Mapping[str, object] = field(default_factory=dict)
    digest: str = ""


def _nothing() -> None:
    return None


class Bases:
    """The fork-base decisions of one tick, its readings kept for the tick."""

    def __init__(self, ticking: Any) -> None:
        self.tick = ticking
        self.conn, self.env = ticking.conn, ticking.env
        self.at: datetime = ticking.at
        self._tables: dict[tuple[str, rotation.ForkBase, str], Table | str] = {}
        self._named: dict[str, NamedBrief | str] = {}
        self._views: dict[tuple[int, str], _View | None] = {}
        self._unavailable: str | None | bool = False
        self._warmth: dict[int, Reading | None] = {}

    # -- readings -------------------------------------------------------------------------

    def unavailable(self) -> str | None:
        if self._unavailable is False:
            self._unavailable = reuse_unavailable()
        return self._unavailable  # type: ignore[return-value]

    def named_brief(self, path: str) -> NamedBrief | str:
        """The base brief file at `path`, read once a tick, or why it can't be used."""
        if path not in self._named:
            try:
                self._named[path] = read_named(path)
            except (OSError, ValueError, store.TooLarge) as exc:
                self._named[path] = f"its base brief {path} can't be used: {exc}"
        return self._named[path]

    def table_now(self, item: rotation.Entry, table: rotation.ForkBase,
                  named: NamedBrief | None = None) -> Table | str:
        """The table's key and generation now, for the base `named` when given, or why it
        can't be read, said once a tick on the tick's lines."""
        mark = (item.name, table, named.digest if named is not None else "")
        if mark not in self._tables:
            now = self._tables[mark] = self._read_table(item, table, named)
            if isinstance(now, str):
                name = base_name(item.name, table.work, table.model)
                self.tick.lines.append(f"fork base {name} in {table.repo}: {now}; its jobs "
                                       "start fresh")
        return self._tables[mark]

    def table_for(self, item: rotation.Entry, work: str, common: str | None,
                  model: object, named: NamedBrief | None = None
                  ) -> Table | str | None:
        """The table of `item` for `work` whose repository is `common` (a canonical Git
        common directory) and whose resolved model is `model`, as it reads now, for the
        base `named` when given; else why such a table can't be read, or None when none
        fits."""
        broken = None
        for table in item.fork_bases_for(work):
            now = self.table_now(item, table, named)
            if isinstance(now, str):
                broken = broken or now
            elif common is not None and same_dir(common, now.common) \
                    and now.rows.get("model") == model:
                return now
        return broken

    def table_for_key(self, item: rotation.Entry, work: str, common: str | None,
                      model: str, named: NamedBrief | None = None
                      ) -> Table | str | None:
        """The table whose stored key is `work`, `common` and `model` (an empty model
        names a table with none), for the base `named` when given."""
        broken = None
        for table in item.fork_bases_for(work):
            if (table.model or "") != model:
                continue
            now = self.table_now(item, table, named)
            if isinstance(now, str):
                broken = broken or now
            elif common is not None and same_dir(common, now.common):
                return now
        return broken

    def refusal(self, job: queue_store.Job) -> str | None:
        """Why no entry accepts base job `job` in the tick's read of the entries
        (`no-entry-accepts <work>`), or its entry's wall-clock bound passes it over
        (`row-refused <entry>: run_limit_s`); None while its entry is there, takes its
        work, keeps its table (one that reads broken now is kept) and holds the pair.
        Only for a tick that read its entries."""
        built = job.settings.get("base") or {}
        item = next((e for e in self.tick.entries if e.name == built.get("entry")), None)
        base_id = built.get("id")
        base = queue_store.get_base(self.conn, int(base_id)) if base_id else None
        if item is None or not item.takes(job.work) or base is not None \
                and self.table_for_key(item, base.work, base.common_dir, base.model,
                                       _built_from(base, job)) is None:
            return f"no-entry-accepts {job.work}"
        if self.pair_refusal(item) is not None:
            return f"row-refused {item.name}: run_limit_s"
        return None

    def pair_refusal(self, item: rotation.Entry) -> str | None:
        """Why a base job can't run on `item`: the entry's wall-clock bound at or under
        the run limit its preset gives (`rotation.run_pair`; a base sets neither side of
        its own), so the walk passes it over (`row-refused <entry>: run_limit_s`); None
        when the pair holds."""
        bound, limit = rotation.run_pair({}, item, self.tick.found)
        if rotation.pair_holds(bound, limit):
            return None
        return (f"its base can't run on {item.name}: wall_clock_s {bound} is at or under "
                f"run_limit_s {limit}")

    def _read_table(self, item: rotation.Entry, table: rotation.ForkBase,
                    named: NamedBrief | None) -> Table | str:
        common = common_dir(table.repo)
        if common is None:
            return f"{table.repo} is not in a git repository"
        if named is not None:
            oid, brief, inputs = "", named.brief, named.digest
        else:
            oid = rotation.ref_commit(table.repo, table.ref)
            if oid is None:
                return f"{table.ref} names no commit in {table.repo}"
            try:
                brief = base_brief(table)
                inputs = inputs_digest(table, brief)
            except (OSError, UnicodeDecodeError) as exc:
                return f"the base's brief or inputs can't be read: {exc}"
        probe = self._base_job(item, table, brief, job_id="fork-base-probe")
        rows = self._rows(probe, item)
        if rows is None:
            return "the base's request does not resolve"
        return Table(item, table, common, oid, brief, inputs, rows, rows_digest(rows),
                     named.digest if named is not None else "")

    def _base_job(self, item: rotation.Entry, table: rotation.ForkBase, brief: str, *,
                  job_id: str) -> queue_store.Job:
        now = store.stamp(self.at)
        return queue_store.Job(
            seq=0, job_id=job_id, created_at=now, actor="queue", work=table.work,
            harness=item.harness, chain=job_id, notify=None, cwd=table.repo,
            state="waiting", reason=None, brief=brief,
            settings=base_settings(item, table), runs=(), entry=None, request_id=None,
            place=None, updated_at=now, ended_at=None)

    def _selected(self, item: rotation.Entry):
        """The entry's usage selection, as a launch reads it; None when it can't be
        read here (a configured core list then resolves the account itself)."""
        if not item.usage_account:
            return None
        try:
            return usage_client.select(item.harness, item.usage_account,
                                       api=self.tick.usage_api, env=self.env)
        except (LookupError, ValueError):
            return None

    def _rows(self, job: queue_store.Job, item: rotation.Entry
              ) -> Mapping[str, object] | None:
        from . import tick

        request = tick.launch_request(job, item, f"probe-{uuid.uuid4()}",
                                      first=not job.runs, run_n=len(job.runs) + 1,
                                      selected=self._selected(item))
        try:
            return compared_rows(request, item, env=self.env, draw_name=False)
        except (catalog.Refused, ConfigError, ValueError):
            return None

    def view(self, job: queue_store.Job, item: rotation.Entry) -> _View | None:
        """A job's repository and compared rows on `item`, or None when its request does
        not resolve."""
        mark = (job.seq, item.name)
        if mark not in self._views:
            self._views[mark] = self._read_view(job, item)
        return self._views[mark]

    def _read_view(self, job: queue_store.Job, item: rotation.Entry) -> _View | None:
        from . import tick

        request = tick.launch_request(job, item, f"probe-{uuid.uuid4()}",
                                      first=not job.runs, run_n=len(job.runs) + 1,
                                      selected=self._selected(item))
        try:
            resolved = presets.resolve(request, env=self.env, draw_name=False)
            rows = compared_rows(request, item, env=self.env, draw_name=False)
        except (catalog.Refused, ConfigError, ValueError):
            return None
        cwd = str(resolved.values.get("cwd") or job.cwd)
        return _View(common_dir(cwd), rows, rows_digest(rows))

    def eligible(self, base: queue_store.Base, now: Table) -> str | None:
        """Why build `base` can't be forked now, or None when it can."""
        found = self._ineligible(base, now)
        return found[0] if found is not None else None

    def _ineligible(self, base: queue_store.Base, now: Table) -> tuple[str, bool] | None:
        """Why build `base` can't be forked now, and whether that is a new generation
        (its commit, inputs or rows changed); None when it can."""
        if base.state != "ready" or not base.session_id or not base.request_id:
            return f"its build is {base.state}", False
        row = store.get(self.conn, base.request_id)
        if row is None or store.resolve(self.conn, base.session_id) is None:
            return "its session no longer resolves", False
        if base.oid != now.oid:
            return f"{now.table.ref} moved from {base.oid[:12]} to {now.oid[:12]}", True
        if base.inputs_digest != now.inputs:
            return "its brief or inputs changed", True
        if base.rows_digest != now.rows_digest:
            return "its resolved rows changed", True
        found = self.warmth(base, row)
        if found is None or found.kind != "warm":
            return (f"cache reads it {found.kind}" if found else "cache can't read it"), False
        return None

    def warmth(self, base: queue_store.Base, row: store.LaunchRow) -> Reading | None:
        """The reading that decides whether build `base` (launched as `row`) is warm, read
        once a tick: the newest clock of the base session and its live forks (`newest`),
        each read under its own launch row's roots. A live fork is a queue run that forked
        this build and whose launch row has the base session as `fork_of` and its own
        session still resolving, running or ended; a fork whose reading counts no clock
        is passed over."""
        if base.id not in self._warmth:
            own = cache_clock(row, str(base.session_id), self.env)
            forks = [cache_clock(fork, str(fork.session_id), self.env)
                     for fork in self.live_forks(base)]
            self._warmth[base.id] = newest(own, forks)
        return self._warmth[base.id]

    def live_forks(self, base: queue_store.Base) -> list[store.LaunchRow]:
        """The launch rows of build `base`'s live forks, oldest first."""
        out = []
        for request_id in dict.fromkeys(queue_store.fork_requests(self.conn, base.id)):
            fork = store.get(self.conn, request_id)
            if fork is not None and fork.session_id and fork.fork_of == base.session_id \
                    and store.resolve(self.conn, fork.session_id) is not None:
                out.append(fork)
        return out

    # -- the decision ---------------------------------------------------------------------

    def decide(self, job: queue_store.Job, item: rotation.Entry, *,
               on_read: Callable[[], None] = _nothing) -> Decision | None:
        """What `job`, walked to `item`, does about a fork base; None when no table of
        `item` serves its work and it names no base. `on_read()` is called once a table
        of `item`'s was read for it, so the tick can tell a decision that read none."""
        if job.is_command or job.settings.get("base"):
            return None
        path = job.settings.get(BASE_BRIEF_FILE)
        if item.harness != "claude" or not item.fork_bases_for(job.work):
            return Decision("fresh", (NO_TABLE,)) if path else None
        if reuse_off(job):
            return Decision("fresh", ("reuse off",))
        if why := self.unavailable():
            return Decision("fresh", (why,))
        named = self.named_brief(str(path)) if path else None
        if isinstance(named, str):
            return Decision("fresh", (named,))
        mine = self.view(job, item)
        now = self.table_for(item, job.work, mine.common if mine is not None else None,
                             mine.rows.get("model") if mine is not None else None, named)
        on_read()
        if isinstance(now, str):
            return Decision("fresh", (now,))
        if mine is None:
            return Decision("fresh", ("another repository",))
        if now is None:
            same_repository = any(
                isinstance(table_now := self.table_now(item, table, named), Table)
                and same_dir(mine.common or "", table_now.common)
                for table in item.fork_bases_for(job.work))
            return Decision("fresh", ("model" if same_repository
                                      else "another repository",))
        if mine.digest != now.rows_digest:
            names = sorted(k for k in set(now.rows) | set(mine.rows)
                           if now.rows.get(k) != mine.rows.get(k))
            return Decision("fresh", tuple(names) or ("rows",))
        found = queue_store.bases(self.conn, now.key)
        newest = found[0] if found else None
        if newest is not None and newest.state == "building":
            return Decision("fresh", ("its base is building",))
        if newest is not None and newest.state == "ready":
            stale = self._ineligible(newest, now)
            if stale is None:
                return Decision("fork", base=newest)
            newest = self._expire(newest, stale[0])
            found = [newest, *found[1:]]
        cause = cause_of(newest, now)
        if (blocked := self.blocked(found, now, job)) is not None:
            return Decision("fresh", (blocked,))
        queue_store.demand(self.conn, now.key, cause, job=job, at=store.stamp(self.at))
        return Decision("fresh", (fresh_words(newest, cause),))

    def _expire(self, base: queue_store.Base, why: str) -> queue_store.Base:
        """Record ready build `base` expired, with why, said on the tick's lines."""
        self.tick.lines.append(f"fork base {base_name(base.entry, base.work, base.model)} "
                               f"build {base.id} "
                               f"expired: {why}")
        return queue_store.expire_base(self.conn, base.id, why=why,
                                       at=store.stamp(self.at)) or base

    def blocked(self, found: Sequence[queue_store.Base], now: Table,
                job: queue_store.Job | None = None) -> str | None:
        """Why no build of `now`'s generation may start now: its entry's wall-clock
        bound would pass the base job over (`pair_refusal`), the generation is latched,
        `builds_per_day` is spent by the table's builds, its own and those its jobs name
        (told once to `job`, when given), or a failed build's wait has not passed; None
        when one may."""
        if (refused := self.pair_refusal(now.item)) is not None:
            return refused
        streak = queue_store.failures_in_a_row(found, now.generation)
        if len(streak) >= queue_store.LATCH_FAILURES:
            return "generation latched"
        window = [b for b in queue_store.table_bases(self.conn, now.key)
                  if (self.at - store.parse_time(b.started_at)).total_seconds()
                  < BUDGET_WINDOW_S]
        if len(window) >= now.table.builds_per_day:
            if job is not None:
                self._spent(job, now, window)
            return "builds_per_day spent"
        if streak:
            wait_s = FAILURE_WAITS_S[min(len(streak), len(FAILURE_WAITS_S)) - 1]
            ended = store.parse_time(streak[0].ended_at or streak[0].started_at)
            if (self.at - ended).total_seconds() < wait_s:
                return f"a failed build waits {wait_s} s"
        return None

    def make(self, now: Table, cause: str, *, notify: str | None = None
             ) -> tuple[queue_store.Job, queue_store.Base]:
        """Add a base job for `now`'s table, and its build, clearing the key's demand;
        its notices go to `notify`."""
        job_id = f"fork-base-{now.table.work}-{uuid.uuid4().hex[:8]}"
        return queue_store.add_base(
            self.conn, key=now.key, generation=now.generation, oid=now.oid,
            inputs_digest=now.inputs, rows_digest=now.rows_digest, cause=cause,
            job_id=job_id, harness=now.item.harness, cwd=now.table.repo,
            brief=now.brief, settings=base_settings(now.item, now.table),
            notify=notify, at=store.stamp(self.at))

    def make_demanded(self, may: Callable[[Table], bool] = lambda now: True, *,
                      each: Callable[..., Any] | None = None
                      ) -> list[tuple[queue_store.Job, queue_store.Base]]:
        """Make one base job for each key a job asked a base for, oldest ask first, when
        `may` allows it now (the tick: no base counts for its entry and the entry has a
        free lane), no build of the key is waiting or running, and the entry's pair, the
        latch, the failure wait and the budget allow it (`blocked`). An ask whose entry is
        gone, no longer takes its work or keeps its table, whose base is ready, or whose
        named brief no unfinished job names (`_asked_brief`), is dropped; one that may not
        build yet is kept. Only for a tick that read its entries. Each ask goes through
        `each(None, call, *args)` when given (the tick's guard), so one that breaks holds
        up no other; it gives None for one that broke."""
        if self.unavailable():
            return []
        run = each or _each
        out = []
        for asked in queue_store.demands(self.conn):
            made = run(None, self._demanded, asked, may)
            if isinstance(made, tuple):
                out.append(made)
        return out

    def _demanded(self, asked: queue_store.Demand, may: Callable[[Table], bool]
                  ) -> tuple[queue_store.Job, queue_store.Base] | None:
        """Make the base job `asked` asks for, drop the ask, or keep it (`make_demanded`)."""
        item = next((e for e in self.tick.entries if e.name == asked.entry), None)
        named = self._asked_brief(asked)
        now = (self.table_for_key(item, asked.work, asked.common_dir, asked.model, named)
               if item is not None and item.takes(asked.work)
               and (named is not None or not asked.base_file) else None)
        if isinstance(now, str):
            return None
        found = queue_store.bases(self.conn, asked.key) if now is not None else []
        newest = found[0] if found else None
        if now is None or (newest is not None and newest.state == "ready"):
            queue_store.drop_demand(self.conn, asked.key)
            return None
        if newest is not None and newest.state == "building" \
                or self.blocked(found, now) is not None or not may(now):
            return None
        return self.make(now, cause_of(newest, now), notify=asked.notify)

    def _asked_brief(self, asked: queue_store.Demand) -> NamedBrief | None:
        """The base brief `asked` names, as an unfinished job of its work names it now;
        None for a table's own base, or when no such job does."""
        if not asked.base_file:
            return None
        states = [s for s in queue_store.STATES if s not in queue_store.ENDED]
        for job in queue_store.jobs(self.conn, states):
            path = job.settings.get(BASE_BRIEF_FILE)
            if path and job.work == asked.work and not job.is_command:
                named = self.named_brief(str(path))
                if isinstance(named, NamedBrief) and named.digest == asked.base_file:
                    return named
        return None

    def _spent(self, job: queue_store.Job, now: Table,
               window: Sequence[queue_store.Base]) -> None:
        from . import tick

        oldest = min(window, key=lambda b: b.started_at)
        frees = store.parse_time(oldest.started_at) + timedelta(seconds=BUDGET_WINDOW_S)
        causes = {}
        for base in window:
            causes[base.cause] = causes.get(base.cause, 0) + 1
        said = ", ".join(f"{n} {cause}" for cause, n in sorted(causes.items()))
        text = (f"queue: fork base "
                f"{base_name(now.item.name, now.table.work, now.table.model)} "
                f"in {now.table.repo}: "
                f"{len(window)} builds in 24 hours ({said}) spent builds_per_day "
                f"{now.table.builds_per_day}; its jobs start fresh until "
                f"{times.moment(store.stamp(frees), show_seconds=True)}, when the oldest build leaves the window.")
        tick._add_notices(self.conn, job, text,  # noqa: SLF001 -- the tick's own notices
                          f"base-budget:{':'.join(now.key[:4])}:{oldest.started_at}",  # noqa: MX7 -- a notice key
                          needs=queue_store.NEEDS_TENDER)

    # -- ended builds -----------------------------------------------------------------------

    def reconcile(self, *, each: Callable[..., Any] | None = None
                  ) -> list[queue_store.Base]:
        """Read every build whose base job has ended as `ready` or `failed`; latch a
        generation at its third failure in a row, told once. Each build goes through
        `each(<its base job's seq, or None>, call, *args)` when given (the tick's guard),
        so one that breaks holds up no other; it gives None for one that broke."""
        run = each or _each
        out = []
        for base in queue_store.building(self.conn):
            seq = base.job_seq or None
            ended = run(seq, self._reconcile_one, base, act="base build")
            if isinstance(ended, queue_store.Base):
                out.append(ended)
                if ended.state == "failed":
                    # Its own call, in no act: only a failed build is latched.
                    run(seq, self._latch_ended, ended, act=None)
        return out

    def _reconcile_one(self, base: queue_store.Base) -> queue_store.Base | None:
        """End build `base` once its base job has ended: the build as read, or None
        while its job runs."""
        job = queue_store.get(self.conn, base.job_seq) if base.job_seq else None
        if job is not None and not job.ended:
            return None
        return self._end(base, job)

    def _latch_ended(self, base: queue_store.Base) -> None:
        """Latch failed build `base`'s generation at its third failure in a row."""
        self._latch(base, queue_store.get(self.conn, base.job_seq) if base.job_seq
                    else None)

    def _end(self, base: queue_store.Base, job: queue_store.Job | None
             ) -> queue_store.Base | None:
        at = store.stamp(self.at)
        if job is None:
            return queue_store.end_base(self.conn, base.id, "failed",
                                        why="its base job is gone", at=at)
        run = job.last_run or {}
        request_id = run.get("request_id") or job.request_id
        row = store.get(self.conn, request_id) if request_id else None
        session_id = row.session_id if row is not None else None
        if job.state != "done":
            return queue_store.end_base(
                self.conn, base.id, "failed", why=f"its base job ended {job.state}"
                + (f" ({job.reason})" if job.reason else ""), request_id=request_id,
                session_id=session_id, at=at)
        why = None
        if row is None or not session_id:
            why = "its launch recorded no session"
        elif row.values.get(api.STABLE_PREFIX) is not True:
            why = "its launch did not record the stable layout"
        else:
            item = next((e for e in self.tick.entries if e.name == base.entry), None)
            now = self.table_for_key(item, base.work, base.common_dir, base.model,
                                     _built_from(base, job)) \
                if item is not None else None
            if now is None:
                why = "its fork-base table is gone"
            elif isinstance(now, str):
                why = now
            else:
                ready = queue_store.Base(**{**base.as_json(), "state": "ready",
                                            "request_id": request_id,
                                            "session_id": session_id, "ended_at": at})
                stale = self._ineligible(ready, now)
                if stale is not None and stale[1]:
                    # Out of date as it ends: expired, no failure.
                    return queue_store.end_base(self.conn, base.id, "expired",
                                                why=stale[0], request_id=request_id,
                                                session_id=session_id, at=at)
                why = stale[0] if stale is not None else None
        return queue_store.end_base(self.conn, base.id, "failed" if why else "ready",
                                    why=why, request_id=request_id,
                                    session_id=session_id, at=at)

    def _latch(self, base: queue_store.Base, job: queue_store.Job | None) -> None:
        from . import tick

        found = queue_store.bases(self.conn, base.key)
        streak = queue_store.failures_in_a_row(found, base.generation)
        if len(streak) < queue_store.LATCH_FAILURES or job is None:
            return
        changes = ("the base brief the jobs name or the resolved rows change"
                   if base.base_file else
                   "the ref's commit, the brief, the inputs or the resolved rows change")
        text = (f"queue: fork base {base_name(base.entry, base.work, base.model)}: "
                f"{len(streak)} builds of one "
                f"generation failed in a row, the last because {base.why}; reuse is off for "
                f"that generation, and its jobs start fresh until {changes}.")
        tick._add_notices(self.conn, job, text,  # noqa: SLF001 -- the tick's own notices
                          f"base-latched:{':'.join(base.key)}:{base.generation}",
                          needs=queue_store.NEEDS_TENDER)


def _each(seq: int | None, call: Callable[..., Any], *args: Any,
          act: str | None = None) -> Any:
    """`call(*args)`, as `Bases`' loops run each item without the tick's guard."""
    del seq, act
    return call(*args)


def compared_rows(request: api.LaunchRequest, item: rotation.Entry, *,
                  env: Mapping[str, str] | None = None,
                  draw_name: bool = True) -> dict[str, object]:
    """The rows a job and a base compare on `item`: `api.compared_rows` and the entry's
    usage account."""
    return {**api.compared_rows(request, env=env, draw_name=draw_name),
            USAGE_ACCOUNT_ROW: item.usage_account}


def base_settings(item: rotation.Entry, table: rotation.ForkBase) -> dict[str, Any]:
    """A base job's queue settings: its entry's harness, its table's folder and model,
    and nothing else of its own."""
    settings = {"harness": [item.harness], "target": None, "one_per": "repo",
                "cwd": table.repo, "caller_cwd": table.repo, "after": []}
    if table.model is not None:
        settings["model"] = table.model
    return settings


def _built_from(base: queue_store.Base, job: queue_store.Job) -> NamedBrief | None:
    """The named brief build `base` was made from, as its base job `job` holds it; None
    for a table's own base."""
    return NamedBrief(base.base_file, job.brief) if base.base_file else None


def reuse_off(job: queue_store.Job) -> bool:
    """Whether `job` was queued with `--no-reuse`."""
    return job.settings.get("reuse") is False


def cause_of(newest: queue_store.Base | None, now: Table) -> str:
    """Why the next build of `now`'s table is built, after build `newest`: `first`
    without one, `generation` when its commit, inputs or rows changed since, `retry`
    after a failure, a displaced build's own cause, else `expiry`."""
    if newest is None:
        return "first"
    if newest.generation != now.generation:
        return "generation"
    if newest.state == "failed":
        return "retry"
    if newest.state == "displaced":
        return newest.cause
    return "expiry"


def fresh_words(newest: queue_store.Base | None, cause: str) -> str:
    """Why a job that asked for a base starts fresh, after build `newest`."""
    if newest is None:
        return "no base yet"
    why = f": {newest.why}" if newest.why else ""
    if newest.state == "displaced":
        return "its base build was displaced"
    if cause == "generation":
        return "its base is out of date" + (why if newest.state == "expired" else "")
    if cause == "retry":
        return "its last base build failed" + why
    return "its base expired" + why


# -- the paired gate ---------------------------------------------------------------------------


@dataclass(frozen=True)
class GateRun:
    """One run of the paired gate, as usage's `requests` report reads it: its check id
    (none for a base build), its side (`fresh`, `fork` or `base`), its session and its
    sums. A fork-side run that started fresh names why (`fresh_because`); a fresh control
    says whether it was queued with `--no-reuse` (`no_reuse`)."""

    check: str | None
    side: str
    session_id: str
    requests: int
    cache_read: int
    cache_write: int
    started_at: str
    ended_at: str
    fresh_because: tuple[str, ...] = ()
    base_cause: str | None = None
    output: int = 0
    no_reuse: bool = False


def weighted_cost(run: GateRun) -> float:
    """A run's cost in usage points' weights: a cache read 0.10, a cache write 1.25 and
    an output token 5.00."""
    return (GATE_WEIGHTS["cache_read"] * run.cache_read
            + GATE_WEIGHTS["cache_write"] * run.cache_write
            + GATE_WEIGHTS["output"] * run.output)


def gate(runs: Sequence[GateRun], *, generations: Sequence[str] = ()) -> dict[str, Any]:
    """The paired gate's record over any non-empty number of checks, each run once fresh
    (a control queued with `--no-reuse`) and once on the fork side: per check, the fresh
    and fork-side weighted cost, writes and reads, every base build and every fork-side
    fresh fallback charged to the fork side; the pair deltas; counts of builds by cause,
    forks and fresh fallbacks; and the verdict. `pass` needs both the fork side's weighted
    cost and its writes per check at most `GATE_SHARE` of fresh; the read share is kept
    for diagnosis and is no mark. `inconclusive` when the commit, ref, brief or inputs
    changed during the window (more than one of `generations`), there is no check, a
    check is missing its pair or has two, a control was not queued with `--no-reuse`,
    or a control overlaps the fork-side phase (every fork-side run and base build), which
    controls may come before and after in any count. An inconclusive gate is reported and
    never retried."""
    fresh: dict[str, list[GateRun]] = {}
    forked: dict[str, list[GateRun]] = {}
    for r in runs:
        if r.side in ("fresh", "fork"):
            (fresh if r.side == "fresh" else forked).setdefault(str(r.check), []).append(r)
    bases = [r for r in runs if r.side == "base"]
    checks = sorted(set(fresh) | set(forked))
    out: dict[str, Any] = {"runs": [r.__dict__ for r in runs], "checks": len(checks)}
    problems = []
    if len(set(generations)) > 1:
        problems.append("the commit, ref, brief or inputs changed during the window")
    if not checks:
        problems.append("the gate has no check")
    unpaired = [c for c in checks if len(fresh.get(c, ())) != 1 or len(forked.get(c, ())) != 1]
    if unpaired:
        problems.append("each check needs one fresh run and one fork-side run: "
                        + ", ".join(unpaired) + " " + ("does" if len(unpaired) == 1 else "do")
                        + " not")
    reused = sorted(str(r.check) for r in runs if r.side == "fresh" and not r.no_reuse)
    if reused:
        problems.append("a fresh control was not queued with --no-reuse: " + ", ".join(reused))
    middle = [r for r in runs if r.side in ("fork", "base")]
    controls = [r for r in runs if r.side == "fresh"]
    if middle and controls:
        begins = min(r.started_at for r in middle)
        ends = max(r.ended_at for r in middle)
        if any(r.ended_at > begins and r.started_at < ends for r in controls):
            problems.append("the phases overlap")
    causes: dict[str, int] = {}
    for base in bases:
        causes[base.base_cause or "unknown"] = causes.get(base.base_cause or "unknown", 0) + 1
    fork_side = [r for rs in forked.values() for r in rs]
    out.update(base_builds=len(bases), rebuilds=max(0, len(bases) - 1),
               builds_by_cause=causes,
               forks=sum(1 for r in fork_side if not r.fresh_because),
               fresh_fallbacks=[{"check": r.check, "session_id": r.session_id,
                                 "fresh_because": list(r.fresh_because)}
                                for r in fork_side if r.fresh_because])
    if problems:
        out.update(verdict="inconclusive", why=problems)
        return out
    n = len(checks)
    pairs = {c: (fresh[c][0], forked[c][0]) for c in checks}
    figures = {
        "fresh_weighted_cost_per_check": sum(weighted_cost(f) for f, _ in pairs.values()) / n,
        "fresh_write_per_check": sum(f.cache_write for f, _ in pairs.values()) / n,
        "fresh_read_per_check": sum(f.cache_read for f, _ in pairs.values()) / n,
        "fork_weighted_cost_per_check": (sum(weighted_cost(b) for b in bases)
                                         + sum(weighted_cost(k) for _, k in pairs.values()))
        / n,
        "fork_write_per_check": (sum(b.cache_write for b in bases)
                                 + sum(k.cache_write for _, k in pairs.values())) / n,
        "fork_read_per_check": (sum(b.cache_read for b in bases)
                                + sum(k.cache_read for _, k in pairs.values())) / n,
    }
    out.update(figures)
    for name in ("weighted_cost", "write", "read"):
        whole = figures[f"fresh_{name}_per_check"]
        out[f"{name}_share"] = (figures[f"fork_{name}_per_check"] / whole) if whole else None
    out["pairs"] = {c: {"weighted_cost_delta": weighted_cost(k) - weighted_cost(f),
                        "read_delta": k.cache_read - f.cache_read,
                        "write_delta": k.cache_write - f.cache_write}
                    for c, (f, k) in pairs.items()}
    passed = (figures["fork_weighted_cost_per_check"]
              <= GATE_SHARE * figures["fresh_weighted_cost_per_check"]
              and figures["fork_write_per_check"]
              <= GATE_SHARE * figures["fresh_write_per_check"])
    out["verdict"] = "pass" if passed else "fail"
    return out


__all__ = ["BASE_BRIEF_FILE", "BUDGET_WINDOW_S", "CACHE_INTERFACE", "FAILURE_WAITS_S",
           "GATE_SHARE", "GATE_WEIGHTS", "GIT_WAIT_S", "NO_TABLE", "TURNS_INTERFACE",
           "USAGE_ACCOUNT_ROW", "USAGE_INTERFACE", "Bases", "Decision", "GateRun",
           "NamedBrief", "Reading", "Table", "base_brief", "base_name", "base_settings",
           "cache_clock", "canonical", "cause_of", "common_dir", "compared_rows",
           "fresh_words", "gate", "generation_of", "inputs_digest", "newest",
           "read_named", "reuse_off",
           "reuse_unavailable", "rows_digest", "same_dir", "weighted_cost"]
