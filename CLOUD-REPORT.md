effort: high

# Cloud report: rounds, the ready-stage list

Start commit: `28bfe4fa1e451fe4e1a09ac9a663bc8c1e49071f` (on `origin/ci/queue-28bfe4fa1e45-760`,
below its tip). Branch: `claude/cloud-sn-b4-ready-stage-list`.

Nothing of this stage was at the start commit: no `ready` row, no setting, no list field and
no dry run. All of it is built here, in `packages/rounds` only.

## What was built, file by file

- `src/moxi_rounds/notices.py`: `READY` (`"ready"`), `READY_LIST_S` (86400), `ReadyRow`;
  `Book.ready` (open ready rows; a defaulted field, so a `Book(...)` of seven arguments still
  works), folded from `ready` rows and ended by `ended`; `ToldRow.ready` (defaulted), read from
  a told row's `ready` list; `ready_stage_rows(name, now=, settings=, env=, folded=)`, the
  list's rows (none while `notices.tell_stalls` is false; at 0 days every row); the module
  docstring names the new row kind. `__all__` entries added at their sorted places.
- `src/moxi_rounds/notice_timer.py`: the ready part. `_ready_in` / `_ready_found` read which
  stages of the loaded, open rounds read ready with nobody on them; `_ready_plan` decides which
  rows begin, go on and end; `_ReadyTold` folds who was told what and when from the told
  rows' `ready`; `_ready_messages` makes the owner's and the leads' told rows; `_tell_ready`
  writes the rows and gives the messages; `_tell_free` calls it at its end and adds its
  messages to the one `_send_all`. `_owner_of` is the queue-owner read `_stall_messages` now
  shares (same words). `ready_list` / `_ready_list` / `_later_lists` / `_say_lists`: the dry
  run. `main(argv=None)` parses `--ready-list` (argparse, `allow_abbrev=False`). Module, `scan`
  and `_tell_free` docstrings updated. `_scan` is not changed.
- `src/moxi_rounds/listing.py`: `Round.ready_stages` and its `data()` key `ready_stages` (on
  the line after `held_jobs`); `rounds()` fills it from `notices.ready_stage_rows` with the
  record already folded, less what the summary knows (`_not_started`); the text line shows
  `B4 ready since DATE (8 days), not started` after the held jobs and before the holds
  (`_ready_said`). Module docstring updated.
- `src/moxi_rounds/settings.py`: `ready_notice_days` in `ROUND_KEYS` right after
  `stall_notice_minutes`; `_check_ready_days` (0 through 90, its message names the range),
  called in `check` after the stall minutes and in `_check_project`.
- `src/moxi_rounds/settings.toml`: `[defaults.ready_notice_days]` after
  `stall_notice_minutes` with `doc`, `read`, `label`, `line`, `unit`; one clause in the doc
  of `notices.tell_stalls`. `notices.timer` is untouched.
- `README.md`: the ready list in the notice-timer part (what, whom, how often, a hold keeps
  a stage out, the dry run with an example, `tell_stalls` switches it); the "not a stall"
  sentence points to it; the `defaults.ready_notice_days` row in Config; the `projects` row
  names `ready_notice_days`; the `moxi rounds list` row in Commands.
- `CHANGELOG.md`: one bullet first under `## Unreleased`.
- Tests: `tests/test_ready_list.py` (new), and `test_list.py`, `test_api.py`,
  `test_settings.py`, `test_project_settings.py`, `test_notice_timer.py` (the new key in
  its stand-in settings only). `test_self_start.py` needed no change: its pass runs with
  comms None, where no ready row is judged due.

13 files, one more than the stage's estimate: the new test file is the thirteenth.

## The setting, as a switch entry

| key | default | what 0 does |
|---|---|---|
| `defaults.ready_notice_days` (a project's table may set `ready_notice_days`) | `7` | no list is sent; the `ready` rows are still kept and `moxi rounds list` shows each such stage from its first day; a later non-zero value tells the ones that have waited that long |

Range 0 through 90; `-1`, `91`, `true` and `"7"` are refused in `defaults` and in a project's
table.

## The messages

The owner's message (from the scratch-home run below, rows dated 8 days back by hand, a
stand-in comms recording the send):

```text
2 stages are ready and nobody has started them.
- proj-x/accounts-list B1: ready since 2026-12-14 09:13 (8 days), lead planner. Next: moxi rounds commission proj-x/accounts-list B1 --builder NAME
- proj-x/file-sync B1: ready since 2026-12-14 09:13 (8 days), no lead. Next: moxi rounds commission proj-x/file-sync B1 --builder NAME
If one waits on purpose: moxi rounds mark ROUND STAGE --hold --record PTR
```

The lead's (`planner`), the same pass:

```text
1 stage is ready and nobody has started it.
- proj-x/accounts-list B1: ready since 2026-12-14 09:13 (8 days), lead planner. Next: moxi rounds commission proj-x/accounts-list B1 --builder NAME
If one waits on purpose: moxi rounds mark ROUND STAGE --hold --record PTR
```

Both went under keys `["stalls", "ready", <told id>]` with `heads_up` None.

## Rows as JSON

A `ready` row:

```json
{"at": "2026-12-14T09:13:58Z", "event": "ready", "id": "ready-beeac2c31b02705e", "name": "proj-x/accounts-list", "scope": "B1"}
```

A list's `told` row (the lead's):

```json
{"at": "2026-12-22T09:14:03Z", "event": "told", "id": "c5f0ec83a4116af3", "recipient": "planner", "owner": false, "text": "1 stage is ready and nobody has started it.\n- proj-x/accounts-list B1: ready since 2026-12-14 09:13 (8 days), lead planner. Next: moxi rounds commission proj-x/accounts-list B1 --builder NAME\nIf one waits on purpose: moxi rounds mark ROUND STAGE --hold --record PTR", "stalls": [], "ready": [{"name": "proj-x/accounts-list", "scope": "B1", "row": "ready-beeac2c31b02705e", "since": "2026-12-14T09:13:58Z"}], "key": ["stalls", "ready", "c5f0ec83a4116af3"], "heads_up": null}
```

## Readings A to Q: what I found

- **A** (minor). Done as read: `--ready-list` is an option of `moxi-rounds-notices`
  (`notice_timer:main`); cli.py is untouched. Any other argument is a usage error, exit 2,
  and `--help` exits 0. argparse accepts a prefix of a long option by default (`--ready`
  would have run the dry run), so the parser sets `allow_abbrev=False`. `main()` with no
  argument reads `sys.argv`; the timer's declaration in module.py is unchanged and pinned by a
  test.
- **B** (minor). Done as read: "told" is by `(round, stage)` from the told rows' `ready`
  field, for good; a new wait of a named stage is shown by the list and not told again.
- **C** (minor). Done as read: the owner and each lead count apart. A lead gets the due
  stages of its rounds that the owner has been told (in this pass or before) and it has not.
  A pass killed between the owner's told row and a lead's tells the lead on a later pass; a
  lead who changed is told by the new lead's list.
- **D** (minor). Done as read: 24 hours since the `at` of the last told row with `ready` to
  that recipient; stages due within it wait. No time zone enters.
- **E** (minor). Done as read: `ready` rows are not confirmed by `pass` rows and the 45-minute
  restart does not apply (`pass.unconfirmed` stays about free rows). A row ends and a new
  one begins when the round's log has a `build.commissioned` of that stage after the row's
  time. Edge: a commission stamped in the same second as the row is not "after" it; the
  stage then reads not ready on the next pass only if its build still counts.
- **F** (minor). Done as read: only what makes the stage not ready ends the row.
- **G** (minor). Done as read: a stage with `starting.given` is left out; its row ends.
- **H** (minor). Done as read, with a smaller change than a separate test: a stage that stands
  for a child round is left out because `steps.one` reads its commission as not built
  (the code relies on that rather than testing `stage.round` itself, which the static
  check's renames step would have refused without a `keep` row). A round with no stage has
  nothing in `stages.in_plan`, so it is left out though its `commission` reads ready. Both
  are tested.
- **I** (minor). Done as read: `steps.one(state, COMMISSION, stage, name=, register=,
  on_closed=)` with the shown round's `on_closed` (`getattr`, since a stand-in may have
  none). It does not see a design file changed since its freeze. To read that only for a
  due stage would cost, per round with a stage due and untold, one read of its design file
  and its SHA-256 (`versions.unchanged`, as `checking.seen_of` does for `next`), no git and
  no log; it could be passed as `seen={None: Seen(design=moved)}` to the same `steps.one`.
  Not built.
- **J** (minor). Done as read: any open job (not done, failed or removed) of the stage,
  tied by round and stage or by its folder alone (`_job_of`, `_open_job`), keeps it out.
  Jobs are those `_tell_free` already read; no launcher means no jobs; an unreadable or too
  old launcher returns before anything (the existing early return). Running sessions
  (`launches`) are not counted: the design names queue jobs only.
- **K** (minor). Done as read: a round whose project log can't be read is blind for the
  ready part: nothing begun, told or ended. A round whose own log can't be read is too.
- **L** (minor). Done as read: the whole ready part sits in `_tell_free`, which runs only
  while `notices.tell_stalls` is true; `ready_stage_rows` gives none while it is false.
- **M** (minor). Done as read and tested.
- **N** (minor). Done as read. The listing leaves out a row whose stage the round's summary
  does not hold in its plan, holds as finished (`STAGE.finished`), has an open build for
  (`BUILD`), or lists on hold (`on_hold.listed`). No log is read, the index gets no new kind
  and `DERIVED` is unchanged. What the summary can't say, and so waits for the next pass: a
  recorded start (`stage.start_set`), a new `after`, need or holding question, and a queue
  job.
- **O** (minor). Done as read: `heads_up` is None in the told row, so `_send_told` sends none.
- **P** (minor). Done as read: no comms, no ready message (silently, as for stalls); no queue
  owner, the pass says `no queue owner is set, so no ready stage is told` on stderr. Rows
  stay either way.
- **Q** (minor). Confirmed against the start commit's own code (its `src` unpacked from
  `git archive` and put first on `PYTHONPATH`): its `Book.add` passes over a `ready` event,
  and a told row with `stalls: []` and a `ready` list folds to a `ToldRow` with no stalls,
  so its `_Told.of` and `stalled_rows` read nothing from it:

  ```text
  code: .../base/packages/rounds/src/moxi_rounds/__init__.py
  free {} held {} behind {} ended set()
  told stalls ()
  _Told {} set()
  stalled_rows []
  ```

  Its `_retry_stalls(resend=True)` would send such a told row again only when it has no
  sent row and comms holds nothing for its key, as this version does. No store version
  changes.

## Other decisions and what didn't fit the code

- (minor) The self-start runs in a pass after the rounds are loaded (`_scan` reads them
  first). A stage the self-start commissions in a pass is therefore found ready by that same
  pass and gets a `ready` row, which the next pass ends. With 7 days to wait this sends
  nothing; I left `_scan` unchanged, as the other open build asks.
- (minor) The listing's text line says the days as `N days` (`0 days` on the first day at
  0 days), matching the message, rather than `listing.age`'s hours and minutes.
- (minor) The dry run's next moment is the instant the first list would be due; the real list
  goes out at the first 15-minute pass from it, and the dry run says it that way.
- (minor) With comms that can't say its queue owner, the dry run says the error on stderr and
  then that no queue owner is set.
- Nothing needed another package; `api.rounds()` gives `ready_stages` because it gives the
  listing's data, and no interface number changes.

## Tests added and what each proves

`tests/test_ready_list.py`, over `notice_timer.scan` with `test_stall_scan`'s `World`
(extended as `Ready` for a project log per project, unlisted projects and a launcher-read
count) and `FakeComms`:

- six days not named, eight named once, later passes and days name it no more;
- three passes in one day send one list; the next day names only what is new; nothing new
  sends none;
- due 23 hours after a list waits, told at 24;
- on hold by its own mark and by its project's, one declared after the project's mark too,
  never named; one released by name is;
- a hold placed after 5 days ends the row; its release starts a full wait;
- not listed, one case each (parametrized): an after, a need, an open question, a design
  not frozen, not verified, an open build, a finished one, a recorded start, a child-round
  stage, a stage that left the plan, a round with no stage, a round that ended;
- a running, waiting, held queue job by round and stage, and a job tied by folder alone,
  keep it off; once the job is done the wait begins;
- commissioned and dropped between passes starts the wait over; gaps of a night and of 3 days
  do not;
- owner gets every stage with each lead named, each lead its own, the owner who is a lead one
  message, a round with no lead only in the owner's; whole texts pinned for four stages and
  for one; `heads_up` None; keys `["stalls", "ready", id]`;
- a stage named once, commissioned, dropped and ready again is not named again, and
  `ready_stage_rows` shows it with its new wait;
- a pass killed before the first send, after it, and between the owner's told row and a
  lead's: each recipient gets each stage once;
- a list and a stall in one pass: two messages, two keys; `stalled_rows` sees only the stall
  (`next` reads its stalls through `stalled_rows`); the stall is told to owner and lead as
  before;
- 0 days sends nothing and the list still shows the stage; back to 7 tells it; a project's
  number wins over the default;
- `tell_stalls` false: nothing written, sent or shown;
- an old and a raising launcher: nothing told or ended; no launcher at all: the rule holds;
  an unreadable round log, project log and project listing: their rows stay and nothing of
  theirs is told, the readable round is;
- rows of an ended and of an unlisted round end;
- a pass folds the record once and reads the launcher once; the list folds it once;
- the old kinds of row fold as before, and ready rows plus a list's told row leave free,
  held, behind, stalled and held-job rows the same;
- dry run: a list due now printed with its recipients, equal to what the next pass sends;
  none due prints the next list and its moment, equal to what the pass then sends, and counts
  the later one; an empty record gives the first list; no owner, no comms, `tell_stalls`
  false, `timer` false and 0 days each say their line; on real rounds (fenced fixtures)
  every file under the test's tmp folder (state, data, config, notes, round logs) is byte for
  byte the same after it, and sending, starting and closing are never called; an unreadable
  launcher exits 1 with no list; `--ready` (a prefix) exits 2; `--help` exits 0; no argument
  runs the pass; module.py's timer declaration is pinned.

`test_list.py`: text and JSON of two stages past their days in one round beside a held job
and a hold, and one not yet past in another round; none for a round listed as ended; reading
N (a finished build, an open build and a hold made since the pass each leave the row out).
`test_api.py`: the new key. `test_settings.py`, `test_project_settings.py`: 0, 7, 90 taken;
-1, 91, `true`, `"7"` refused, in `defaults` and in a project's table; the pinned key lists.

No test added waits on time, a process or a socket (every clock is set by the test), so no
five-times run was owed.

## Suites run

Run as an ordinary user, umask 022, Python 3.12, `-n 4`, in `packages/rounds`:

| run | passed | failed | skipped | wall |
|---|---|---|---|---|
| whole suite of `packages/rounds`, once, at the end | 8676 | 68 | 5 | 659 s |
| the touched files during the work (`test_stall_scan`, `test_notice_timer`, `test_on_hold`, `test_notice_owed`, `test_list`, `test_api`, `test_settings`, `test_project_settings`, `test_self_start`, `test_ready_list`) | all | 0 | 0 | about 30 s |

The 68 failures are all in `tests/test_rule.py`, each `moxi rounds: error: unrecognized
arguments: withdraw:Q1` or the like: this sandbox's argparse refuses a positional after
options. That is the count and the cause known from earlier start commits; I touched no
file those tests exercise. No other test failed. `test_stall_scan.py`,
`test_notice_owed.py` and `test_on_hold.py` pass unchanged; `test_notice_timer.py` needed
only the new key in its stand-in `settings()` (three tests of `test_stall_scan.py` read it
through that stand-in); `test_self_start.py` needed nothing.

## Static checks

- `uv run --locked moxi-dev check --static`: exit 0 (`tags pass | refs pass | names pass |
  ruff pass | renames pass | release pass | pronouns pass | machine pass | times pass | reads
  pass`). An earlier run had flagged, in my files only: a tag-like pointer in the new test
  (now `comms:40`), two `round` uses for the renames step (removed: see H, and the listing no
  longer reads the summary's `round`), and a time inside text in listing.py (the days are now
  worked out on their own line). No `renames.tsv` row was needed.
- `uv run --locked moxi-dev check --only lint`: exit 1, from the known deptry finding alone:
  `packages/moxi-dev/tests/test_kit.py:868:12: DEP001 '_wmi'`. rounds' lint (import contracts,
  deptry in and outside tests) passes.

## The real thing, in a scratch home

HOME, MOXI_HOME and every XDG folder in a fresh folder of the sandbox. A made-up project
`proj-x` with two rounds in the `fix` flow, `accounts-list` (lead `planner`, stages B1 and B2,
B2 on hold) and `file-sync` (no lead, B1); no timer (`notices.timer` false), comms installed
with no queue owner.

State folder before the dry run (sha256, path):

```text
e3b0c442...  ./locks/round-renders/proj-x/accounts-list.lock
e3b0c442...  ./locks/round-renders/proj-x/file-sync.lock
e3b0c442...  ./locks/rounds/proj-x/accounts-list.lock
e3b0c442...  ./locks/rounds/proj-x/file-sync.lock
```

`moxi-rounds-notices --ready-list` (exit 0):

```text
notices.timer is false: no pass runs, so nothing is sent until it is true.
no queue owner is set, so nothing would be sent. The queue owner's list would read:
Nothing is due now. The next list would go out at the first pass from 2026-12-29 09:13, if nothing changes:
To the queue owner:
2 stages are ready and nobody has started them.
- proj-x/accounts-list B1: ready since 2026-12-22 09:13 (7 days), lead planner. Next: moxi rounds commission proj-x/accounts-list B1 --builder NAME
- proj-x/file-sync B1: ready since 2026-12-22 09:13 (7 days), no lead. Next: moxi rounds commission proj-x/file-sync B1 --builder NAME
If one waits on purpose: moxi rounds mark ROUND STAGE --hold --record PTR
```

State folder after it: the same four files, the same bytes.

One pass (`moxi-rounds-notices`, exit 0); `stalls.jsonl`:

```text
{"at":"2026-12-22T09:13:58Z","event":"ready","id":"ready-beeac2c31b02705e","name":"proj-x/accounts-list","scope":"B1"}
{"at":"2026-12-22T09:13:58Z","event":"ready","id":"ready-93b87c8d4129c5c4","name":"proj-x/file-sync","scope":"B1"}
{"at":"2026-12-22T09:13:58Z","event":"pass","unconfirmed":[]}
```

`moxi rounds list` after the pass:

```text
proj-x/accounts-list   open   flow fix   step commission of B1, ready   on hold: B2 (stage's mark, record notes:rulings/made-up)   open questions: 0   parked: 0
proj-x/file-sync   open   flow fix   step commission of B1, ready   open questions: 0   parked: 0
```

`--json`: each round has `"ready_stages": []` (on the line after `"held_jobs": []`).

The same rows dated 8 days back by hand, then `moxi rounds list`:

```text
proj-x/accounts-list   open   flow fix   step commission of B1, ready   B1 ready since 2026-12-14 09:13 (8 days), not started   on hold: B2 (stage's mark, record notes:rulings/made-up)   open questions: 0   parked: 0
proj-x/file-sync   open   flow fix   step commission of B1, ready   B1 ready since 2026-12-14 09:13 (8 days), not started   open questions: 0   parked: 0
```

and `--json` (one round shown; the other has its own B1 the same way):

```json
"held_jobs": [],
"ready_stages": [
  {"name": "proj-x/accounts-list", "scope": "B1", "since": "2026-12-14T09:13:58Z"}
],
"on_hold": [{"stage": "B2", "whose": "stage", "record": "notes:rulings/made-up", "by": "planner", "at": "2026-12-22T09:13:57Z"}],
```

`moxi-rounds-notices --ready-list` then (exit 0):

```text
notices.timer is false: no pass runs, so nothing is sent until it is true.
no queue owner is set, so nothing would be sent. The queue owner's list would read:
To the queue owner:
2 stages are ready and nobody has started them.
- proj-x/accounts-list B1: ready since 2026-12-14 09:13 (8 days), lead planner. Next: moxi rounds commission proj-x/accounts-list B1 --builder NAME
- proj-x/file-sync B1: ready since 2026-12-14 09:13 (8 days), no lead. Next: moxi rounds commission proj-x/file-sync B1 --builder NAME
If one waits on purpose: moxi rounds mark ROUND STAGE --hold --record PTR
```

The messages and rows above came from one more pass over these dated rows, with a stand-in
comms (queue owner `owner-a`) that only records what it is given.

## Timing

`notice_timer.scan(comms=None)` in a made-up home of 3 projects, 60 open rounds in the `fix`
flow, 6 stages each (B4 to B6 each after the one before; B2 on hold in 12 rounds), five runs
each, CPU time (`time.process_time`), the round logs read counted at `log.read_round` and
the processes started at `subprocess.Popen`:

| code | runs (s) | median | round logs read per run | processes started |
|---|---|---|---|---|
| start commit | 0.221, 0.128, 0.132, 0.137, 0.162 | 0.137 s | 60 | 0 |
| this build | 0.277, 0.133, 0.129, 0.143, 0.128 | 0.133 s | 60 | 0 |

The first run of each includes imports. This build wrote 168 `ready` rows on its first pass
(60 × 3 ready stages less the 12 held) and none after. The ready part reads no log and starts
no process the pass did not already. A stage with a `needs` entry reads the needed round's log
through `needs.reading()`, once a pass, as the self-start's read does; the made-up home has
none.

## Owed by the lead

On Windows and macOS, these test files (added or changed), first the new one:

1. `packages/rounds/tests/test_ready_list.py`
2. `packages/rounds/tests/test_list.py`
3. `packages/rounds/tests/test_api.py`
4. `packages/rounds/tests/test_settings.py`
5. `packages/rounds/tests/test_project_settings.py`
6. `packages/rounds/tests/test_notice_timer.py`

Before the install, the dry run on a copy of a machine's records. The pass reads rounds'
config, the projects list (core data), the rounds index and round logs, the stall record
(rounds' state), comms' config for the queue owner and the launcher's queue. With
`MOXI_HOME` set, every module's root is `$MOXI_HOME/<kind>/<module>`, so one copy of the three
roots holds all of it:

```sh
COPY=/home/you/ready-copy          # a new, empty folder of your choice
mkdir -p "$COPY/home" "$COPY/run"
cp -a ~/.config/moxi "$COPY/config"        # Windows: <Roaming>\moxi\config
cp -a ~/.local/share/moxi "$COPY/data"     # Windows: <Local>\moxi\data
cp -a ~/.local/state/moxi "$COPY/state"    # Windows: <Local>\moxi\state
# (where MOXI_HOME is already set on the machine, copy its config, data and state instead)
export MOXI_HOME="$COPY" HOME="$COPY/home" XDG_RUNTIME_DIR="$COPY/run"
moxi-rounds-notices --ready-list; echo "exit $?"
```

The round logs stay where each project's notes root names them (the copied projects list
holds those paths) and are only read: the dry run writes nothing anywhere. To have them on
the copy too, copy each notes folder into `$COPY` and, with the variables above set, run
`moxi projects set KEY --notes-root <copied notes folder>` for each project.

How to read it: each `To NAME:` (`NAME, the queue owner` for the owner) is followed by the
whole message a pass would send now. `Nothing is due now. The next list would go out at the
first pass from DATE` is followed by the lists as they would read then, and `N later lists
would follow` counts the rest; on the day of the install that is the first list, at the
install time plus `ready_notice_days`. A line about `notices.timer`, `notices.tell_stalls`,
a project at 0 days, comms or the queue owner says why nothing would be sent. stderr names
each round or project that can't be read (as a pass names it); exit 1 is a launcher that
can't be read.

## For the merge with the build that moves the queue read

My code calls, by name, `_read_launcher(ended_since)` (in the dry run), `_job_of(job,
piece)`, `_open_job(job)`, `_places_for(settings, None, repo, branch)` and `_Piece(name,
scope, step, lead, repo, branch, places)` (in `_ready_in`), and takes the jobs `_tell_free`
read: `_tell_ready(loaded, jobs, folded, ...)` is called at the end of `_tell_free` with its
local `jobs`. At the merge: keep those three names in notice_timer.py as that build says it
does; if `_Piece` or `_places_for` change shape, change `_ready_in`'s one construction; if
`_tell_free`'s local `jobs` is renamed, pass the new name. I changed none of `_same_place`,
`_read_launcher`, `_field`, `_ENDED_JOB`, `_open_job`, `_job_of`, `_apply_hand`, `_touched`,
`_jobs_of` or `_mark_held_jobs`, and not `_scan`.

## Deploy

No config change is needed (the key ships at 7), no store migration, no index change, no
interface number. The first list goes out 7 days after the first pass with
`notices.tell_stalls` true; run the dry run first as above.

## Before the local checks

- The `ready` rows begin on the first pass after the install; nothing is sent before 7 days.
- `CHANGELOG.md` and `README.md` gained text at the places named; the other open builds
  also change both files.

## Scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from
28bfe4fa1e451fe4e1a09ac9a663bc8c1e49071f .`, after both commits: exit 0, no finding printed
(the only output was uv's build lines). It was run again after this section was written into
the report commit, with the same result. My own read of `git diff 28bfe4fa1e45..HEAD` finds no
home path but the example `/home/you`, no machine or user name, and no token or key.
