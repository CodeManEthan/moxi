"""memory's interfaces 2 to 6, the module other Moxi modules reach
(`moxi_memory.api`). Interface 3 is interface 2 and `export`. Interface 4 is interface 3
and `weigh`, `note` and `Weighing`. Interface 5 is interface 4 and a seat on a memory
snapshot: `snapshot_plan`, `make_snapshot_run`, `SnapshotPlan`, `SnapshotRun`,
`SnapshotRefused` and `SNAPSHOT_ENV`, with the seat's optional OS sandbox:
`sandbox_rules`, `probe_sandbox`, `record_sandbox_launch`, `SandboxRules`,
`SandboxProbe` and `SNAPSHOT_SANDBOXED_ENV`. Interface 6 is interface 5 and `search`'s
`counted`, `timeout_s` and `should_stop`, with `Result.partial` and `SearchStopped`.

* `search(query, *, project=None, since=None, harness=None, results=False,
  subagents=False, scratch=False, forks=False, limit=10, counted=True, timeout_s=None,
  should_stop=None) -> Result`: search past sessions. A `Result` holds `hits` (each a
  `Hit`; the hits holding every word come first; a hit's `project` is the session
  table's label, or the row's own where the table gives none), `rows` (how many rows were
  searched; None with `counted=False`), `filling` (a `Filling` while the first
  full read hasn't finished, else None), `rebuilding` (the start time of a running
  rebuild, else None), `unread` (the archive folders no walk has listed whole yet, whose
  sessions are not in the results) and `widened` (whether hits holding only some of the
  words were added to fill the list; each such hit's `every_word` is False). With
  `timeout_s` it returns what it read in that time, `partial` true, and never raises
  for lateness (see `Result`); once `should_stop` says yes it raises `SearchStopped`.
* `status() -> Status`: the index, its reads, a running rebuild, the session table, and
  each folder of each harness as the last run found it.
* `SearchStopped`: what `search` raises when its `should_stop` said yes; no kind of
  `IndexUnreadable`.
* `IndexMissing` and `IndexUnreadable`: what `search` raises when there is no index to
  read, or one that can't be read. A search never answers those with an empty list.
  `StateUnreadable`, a kind of `IndexUnreadable`, says the index reads but memory's
  state store, which holds the session table, doesn't.
* `cut(query)`: the tokens a query is searched for.
* `export(root=None, *, to=None, push=True, cwd=None, env=None) -> Exported`: write one
  project's past sessions, redacted again, to its export folder, and commit and push it
  through repo's committer when repo is installed (`moxi_memory.export`). It never
  raises for a case it refuses: `Exported.ok` is false, `refused` says why, and `lines`
  holds every line the CLI prints.
* `weigh(text, *, project=None, session_id=None, scratch=False, forks=False,
  subagents=False, timeout_s=None, env=None) -> Weighing`: which parts of a prompt past
  sessions hold, in how many and when last, which units none or one holds, and the two
  past sessions closest to it (`moxi_memory.weigh`). With `timeout_s` it returns what
  it counted in that time, `partial` true, and never raises for lateness; a missing or
  unreadable index or state store raises as `search` does. `note(weighing)` is the
  short text a session reads, or None when there was nothing to weigh.
* `snapshot_plan(name, *, launch_id, work_dir, env=None) -> SnapshotPlan`: what a seat
  on the memory snapshot `name` runs with (the variables, the run folder, the seat's
  working folder in the run's clone of the repo `work_dir` lies in), read without making
  anything; `name` may instead be the caller's run folder,
  for a launch made from inside a seat (`moxi_memory.snapshot_seat`).
* `make_snapshot_run(name, *, launch_id, work_dir, notes_dir=None, env=None) ->
  SnapshotRun`: make the run folder, with its state, its protected paths, its lock,
  which the returned run holds until `release`, and that run's own clone under `work/` of
  the repo `work_dir` lies in. Both raise `SnapshotRefused`, with `what` and `fix`, for a
  snapshot a seat can't run on, and for a `work_dir` in no git repository or in a work
  tree the snapshot holds no clone of.
* `SNAPSHOT_ENV`: the variable that names a seat's run folder.
* `make_snapshot_run(..., sandboxed=True)` makes a run whose shell commands the launcher
  puts in an OS sandbox, on Linux and macOS only (`moxi_memory.snapshot_sandbox`): the
  run also gets its canary, the harness settings folders in its clone, and its sandbox
  record. On Windows it raises `SnapshotRefused`; there the snapshot-read guard and the
  after-run check stand alone.
* `sandbox_rules(run_dir) -> SandboxRules`: what a sandboxed command of the run can
  reach, read from its protected paths, each path as written and real: `hidden`,
  `read_only` (opened back inside a hidden folder), `read_write`, `transcripts` (read-only,
  not hidden), `settings_dirs` (kept from writes) and `missing` (hidden entries that don't
  exist). Raises `SnapshotRefused` for a run that isn't sandboxed.
* `probe_sandbox(run_dir, *, kind, env=None, cwd=None) -> SandboxProbe`: run inside the
  seat, it tries the run's canary and a write and read in the run's `state/`, and appends
  its line, kind `launch` or `seat`, to the run's `state/sandbox-signs.jsonl`;
  `SandboxProbe.ok` says the canary was refused and the run written and read. A `launch`
  probe first tells the seat's clone from `run_dir` and the working folder `cwd`, and
  its line holds it as `work`; where it can't tell the clone, the line holds only the
  sentence that says why, as `refused`, and `ok` is False. A `launch` probe whose
  `run_dir` is no run folder writes no line and raises `ValueError`, its message the
  sentence. `moxi memory snapshot probe` runs it, kind `launch`.
* `record_sandbox_launch(run_dir, *, harness, version)`: note the harness version the
  launch read, which the after-run check sets beside the transcripts'.
* `SNAPSHOT_SANDBOXED_ENV`: the variable a launch sets to `1` in a sandboxed seat; every
  memory command started with it probes first, kind `seat`, and refuses when it can read
  the canary.

Reading a session is sessions' (`moxi sessions read`), not memory's: a hit names its
harness, session and time for that.
"""

from __future__ import annotations

from .export import Exported, export
from .index import IndexMissing, IndexUnreadable, StateUnreadable
from .search import Filling, Hit, Result, SearchStopped, cut, search
from .snapshot import Refused as SnapshotRefused
from .snapshot_sandbox import (SNAPSHOT_SANDBOXED_ENV, SandboxProbe, SandboxRules,
                               probe_sandbox, record_sandbox_launch, sandbox_rules)
from .snapshot_seat import (SNAPSHOT_ENV, SnapshotPlan, SnapshotRun, make_snapshot_run,
                            snapshot_plan)
from .status import Status, status
from .weigh import Weighing, note, weigh

__all__ = ["search", "Result", "Hit", "Filling", "status", "Status", "IndexMissing",
           "IndexUnreadable", "StateUnreadable", "SearchStopped", "cut", "export",
           "Exported", "weigh", "Weighing", "note", "snapshot_plan", "make_snapshot_run",
           "SnapshotPlan", "SnapshotRun", "SnapshotRefused", "SNAPSHOT_ENV",
           "sandbox_rules", "probe_sandbox", "record_sandbox_launch", "SandboxRules",
           "SandboxProbe", "SNAPSHOT_SANDBOXED_ENV"]
