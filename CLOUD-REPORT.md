effort: high

# Report

Start commit: 87d4d69cde5770602a1775846aa4f6ce2ec0c346 (the tip of `origin/ci/main` on
2026-12-22), branch `claude/cloud-lf-rounds`. Everything is in packages/rounds; no other
package is changed.

## What was built, by fault

### A lane's session asks ssh to end before it kills it

Files: `src/moxi_rounds/sending.py`, `tests/test_lane_send.py`, `README.md` (the lines on
how a lane run ends), `CHANGELOG.md`.

- Cause, as read: `_Session.end` called `popen.kill()` when ssh outlived its wait, and on a
  second interrupt. Confirmed; nothing else stops the session's ssh.
- Fix: `_Session._stop` calls `terminate()`, waits `_end_grace_s()`, and calls `kill()` only
  if ssh is still running. An interrupt during that grace kills at once and is raised.
  `end` uses it both after its wait and on an interrupt; the interrupt is still raised.
- The grace: `_end_grace_s()` loads machines at `settings.MACHINES_INTERFACE` (1, not
  raised) and reads `api.SSH_END_GRACE_S` only where the loaded record's `interfaces` holds
  2 (`GRACE_INTERFACE`), else `END_GRACE_S` (3.0). Reading `Found.interfaces`, which
  `moxi.modules.load` already returns, seemed better than probing the module with
  `getattr`: it follows machines' own statement of what it offers, and an older machines
  still loads at interface 1, so its lanes stay.
- Docstrings corrected: the module's ("How it ends"), `END_WAIT_S`'s and `end`'s.
- How the old code failed: the four new stop tests ran against the old `end` (the grace
  stub allowed to be missing for that one run) and failed with `['kill'] ==
  ['terminate']` and `['kill'] == ['terminate', 'kill']`.
- Tests added (test_lane_send.py): the grace is machines' own only where interface 2 is
  offered (both cases; machines is loaded at 1); an ssh stand-in that ends on SIGTERM is
  never killed; one that ignores SIGTERM is killed only after the grace, `terminate` first
  (POSIX only: SIGTERM can't be ignored on Windows, where terminate and kill are one
  call); the same two for an interrupt during the wait, which is raised. The grace is the
  test's own, 0.5 s. The interrupt is sent once the main thread is in ssh's wait, seen by
  a wrapped `wait`, not by a sleep.
- Every caller of `end`, including the two with a wait of 0, now spends up to the grace
  (3 s) more when ssh ignores SIGTERM; an ssh that honours it ends at once as before.

### A write whose index was locked tries again itself

Files: `src/moxi_rounds/index.py`, `tests/test_index.py`, `README.md` (index.db),
`CHANGELOG.md`.

- Cause, proved here with a second process holding the index (a probe outside the repo,
  tracing every statement of `index._writing`):
  - another process holding `BEGIN IMMEDIATE` (or `BEGIN EXCLUSIVE`) for 7 s: the update's
    `BEGIN IMMEDIATE` (`store.transaction`) answered "database is locked" (SQLITE_BUSY,
    code 5) after 5.02 s; `store.connect` (its journal-mode read and pragmas) and
    `store.migrate` (its version and owner reads) passed at once;
  - the same held for 2 s: the update waited 2.04 s and succeeded;
  - another process holding only a read snapshot: no wait, no error (write-ahead logging);
  - two processes taking the write lock back to back, each for 0.3 s (and for 1.0 s): the
    waiter's `BEGIN IMMEDIATE` still gave up after 5.02 s. No single holder needs to keep
    the lock 5 s: busy waiting is not fair, and writers that take it in turn keep a waiter
    out. This matches "other commands were writing rounds at that time".
  - Not the cause: the switch to write-ahead logging (only on a fresh file, and it retries
    by itself), the migration's statements (no step pending), a snapshot that can't be
    upgraded (every write runs under `BEGIN IMMEDIATE`; `claim_current` waits for nothing
    and swallows its errors).
- No small correction removes the root: the time a writer holds the index is the read and
  fold of the logs it refreshes, done under the lock on purpose (the comment in `_refresh`
  says why), and the busy handler's fairness is SQLite's.
- Fix: `on_append` tries `_bring_up` with `WRITE_WAIT_S` (5 s, as before); on an
  `sqlite3.OperationalError` whose code is SQLITE_BUSY or SQLITE_LOCKED it tries once more
  with `AGAIN_WAIT_S` (2 s); any other error, and the second try's error, is raised as
  before, so `Written.failed` and `cli._warn_of`'s warning are unchanged. The bound: the
  callback waits at most 5 + 2 = 7 s for the index lock (it was 5 s), so the added wait
  with the round's lock held is at most 2 s plus the second refresh.
- How the old code failed: a scratch test (not committed) held the lock from a second
  connection and let it go only after the write: on the old code the write waited 5.02 s
  and `Written.failed` held `OperationalError('database is locked')`.
- Tests added (test_index.py): the lock let go when the first try ends (a wrapped
  `_bring_up`, so on the event of that try's end) leaves the row up to date and nothing in
  `failed`, with the two waits noted; a lock held throughout gives exactly the warning's
  words, both tries made, in under 3 s with the waits set to 0.05 s; the second wait is
  positive and no longer than the first; an error that is not a lock is tried once.

### One copy of the guards on a removal

Files: `src/moxi_rounds/removal.py`, `tests/test_removal.py`, `tests/test_sweep.py`,
`CHANGELOG.md`.

- `_walk` keeps its own `lstat` of the place (`it can't be read: ...`), calls
  `owned.mount_points` first and keeps the same `Kept(place, "B7", "another filesystem is
  mounted inside it", <every mount inside>)`, then `owned.tree_problem(place, device)`,
  whose sentence becomes the `Kept`'s reason. rounds' `mount_points`, `_mount_table` and
  `_unescape` and its own walk are gone; `UnfencedTest` is no longer imported there.
- `removal.mount_points`: nothing used it (no package, test or doc), so it left
  `__all__` rather than staying as the core's function.
- Every guard stands: another device, a mount the table lists, a directory reparse point,
  an unreadable folder or entry; the core checks each the same way.
- Words that differ from before:
  - an unreadable folder or entry whose `OSError` has no `strerror`: the core writes the
    error itself (`{exc.strerror or exc}`) where rounds wrote `None`;
  - a mount that appears between rounds' read of the table and the core's walk is named
    by `tree_problem` as "another filesystem is mounted inside it (<first mount>)", with no
    `work` (a race of a few microseconds);
  - otherwise the words are the same.
- Reported, not changed: the core's `_mount_table` catches the test fence's `UnfencedTest`
  with every other exception (rounds' let it through). Under a test on macOS or Windows
  (where psutil is read), a psutil call the fence refuses now reads as an empty mount table
  instead of failing the test; the device check stands either way.
- How the old tests failed: with the stand-ins pointed at the core's `_mount_table`,
  `test_a_mount_inside_keeps_the_dir[worktree]` and `[scratch]` failed on the old code
  (rounds read its own table). The sweep's `_mounted` case passed on the old code too: the
  untracked file inside that mount keeps the tree by another guard as well.
- Tests changed: the three stand-ins now replace `owned._mount_table`, and the escaped
  mount point test calls `owned._unescape_mount`; nothing else in them changed.

### The lander leaves a rerun by hand alone

Files: `src/moxi_rounds/ci.py` (`STATUS` asks for `attempt`), `src/moxi_rounds/queue_ci.py`
(`Read.attempts`, `Read.attempt_of`, `is_attempt`, `_read`), `src/moxi_rounds/batching.py`
(`read_cancel_records`, `_read_cancels`, `guard_read_cancel`, `cancel_running_read`,
`_recorded_attempts`, `_attempts_field`, `_rerun_by_hand`), `tests/test_queue_main.py`,
`README.md` (the cancel of a red read), `CHANGELOG.md`.

- Cause, as read: confirmed. `read_cancel_records` forgets records only at the lander's
  own `RERUN`, so a run rerun by hand keeps its old cancel record; past the bound the
  lander cancels it again, and `guard_read_cancel` holds it at pending as "cancelling".
- Fix: `queue_ci._read` keeps each run's `attempt` where the status rows print a whole
  number from 1. A cancel record (`asked`, `refused` and the `done` that follows) carries
  `attempts`, run id to attempt, only where one is known. Given the read,
  `read_cancel_records` leaves out of each record a run the read finds at a later attempt
  than the recorded one, and drops a record left with no run; both `guard_read_cancel` and
  `cancel_running_read` read the records that way. A new head is as today; a run with no
  attempt on either side is as today.
- A decision the code asked for: `cancel_running_read` cancels every going run with no
  live record once any record exists. Left as it was, a run dropped from its record would
  then be cancelled at once, sooner than before. So a run left out as rerun by hand is
  skipped there unless the read itself is red with jobs going (`start`), in which case it
  is cancelled once, its own attempt recorded, as any red read is (minor; forecloses
  nothing).
- The queue file: the added key `attempts` is read only by the functions above; every other
  reader of `cancel` events (`queue_view`, the batch-end cancel, `rerun_over`) reads named
  keys with `.get` and ignores it, and `queue_file.fold` keeps no field of a cancel event.
- `ci.STATUS` gains `attempt` in its `--json` list (written first, so the list does not
  end with an addition). No test pinned the words of `STATUS`; the tests that pass it
  around use the constant. A gh too old to know the field fails the status read; gh's
  `run list --json` has offered `attempt` for some years, but the lead may want to check the
  floor named for gh anywhere it is.
- How the old code failed: `test_a_cancelled_run_rerun_by_hand_..._its_result_counts`,
  without its line on the record's key, failed on the old code with `[('101',), ('101',)]
  == [('101',)]`: the person's rerun was cancelled a second time.
- Tests added (test_queue_main.py, through a real `queue_ci.QueueCi` over the shared `Runs`
  stand-in, its rows given `attempt` by a wrapper; test_queue_batch.py unchanged): rerun by
  hand at a higher attempt, past the bound: no second cancel, not held as cancelling, and
  its green counts at once; the same attempt still going past the bound: asked again, both
  records at attempt 1; no attempt in the row, none in the record, none in the later row:
  asked again as today; the lander's own rerun: cancelled once more in its turn, recorded
  at attempt 2, and not again within the bound.

### A retest's test that expects the wrong answer on Windows

Files: `tests/test_retest_real_pytest.py`.

- Cause, as read: confirmed by reproducing it here. With `check_temp.SHORT_PLACE` taken
  away in the child the test starts (a run not committed), the old test failed exactly as
  on Windows: `'a run could not start' != 'the run wrote no report; read <log>'`.
- The product is unchanged. The test now expects, where there is no short place
  (`NO_SHORT_PLACE`, Windows): state "fell back", reason "a run could not start", the run
  ended "could not start", report missing, nothing left in the temp folder, and a log that
  says the command has no place for a temp folder of its own. Elsewhere it expects what it
  did.
- Proof here: with the short place taken away in the child and `NO_SHORT_PLACE` set true
  (not committed), all 11 tests of the file passed; the committed file passes all 11 on
  Linux. The run on Windows is owed.

### A result commit with a file name that isn't UTF-8

Files: `src/moxi_rounds/gitreads.py`, `tests/test_gitreads.py`,
`tests/test_check_in_cloud.py`, `CHANGELOG.md`.

- Cause, as measured: `_changed_paths` read diff-tree's output through `_run`, which
  `proc.run` decodes strictly: `UnicodeDecodeError`. Both new tests failed with it on the
  old code.
- Fix: `Git._run`'s body is now `Git._done`, shared with a new `Git._bytes`, which feeds
  bytes and so gets bytes back; a failure's stderr is decoded with `replace` for its
  message. `_changed_paths` splits git's bytes on NUL and decodes each name as UTF-8 with
  `backslashreplace`: a UTF-8 name comes back exactly as before, and an odd byte as the
  four characters `\xNN`, never a lone surrogate. cloud_check.py is untouched.
- Callers that pass a name back to git or the disk, where the written form would not
  match: `switch_scan` reads each changed `settings.toml` at both commits through git
  (`module_of`, `_schema`), so such a file in a folder whose name is not UTF-8 reads as
  absent; `bookkeeping.is_version_only` runs `diff-tree -- <path>`, but only for names the
  project's `version_only` lists, which a non-UTF-8 name never matches by accident. Every
  other caller (drift, render_step, batching's overlap and carry, cloud_check) compares or
  prints names. Before this change each of those reads ended in a traceback instead.
- Also seen, not changed: `rebuilding.unmerged` (behind `QueueGit.conflict_paths`, whose
  docstring says it names a path "as `changed_paths` names it") still reads through the
  strict `_run`, so a stopped merge with such a name would still end in a traceback there.
  rebuilding.py is not among the files named for this work.
- Tests added: test_gitreads.py makes a commit through git's plumbing (`hash-object`,
  `mktree -z` fed bytes, `commit-tree`), adding one name that is not UTF-8 and one that is,
  and reads `{"caf\\xe9.txt", "café.txt"}`, both encodable as UTF-8. test_check_in_cloud.py
  (one test and one import line added) pushes a result commit made the same way that adds
  `CLOUD-CHECK.json` and such a file, and `cloud_check.read_result` answers unusable with
  "the result commit changes CLOUD-CHECK.json, caf\xe9.txt, not CLOUD-CHECK.json alone".

## Left out

Nothing.

## Runs

Sandbox: Linux, root behind an HTTPS-re-signing proxy; tests run as an ordinary user with
umask 022, uv's `native-tls`, `UV_PYTHON=3.12` (3.12.3).

- New waiting tests (sending's stop, the index's second try, the lander's attempts), 16
  tests, five times under `-n 2`: 16 passed each time (9.65 s, 6.96 s, 6.39 s, 6.93 s,
  5.34 s).
- Whole rounds suite, once, `-n 4`: 8475 passed, 5 skipped, 68 failed, 618.6 s.
  - The 68 failures are all in `tests/test_rule.py` (argparse answers "unrecognized
    arguments: park:Q1" and the like). The same 68 fail at the start commit in a separate
    worktree here (68 failed, 99 passed), so they are this sandbox's Python 3.12.3, not
    this change. A baseline run of the whole suite at the start of the work also had these
    68 and no other failure.
- `moxi-dev check --static` (from the repo root): exit 0 on the final tree, 349.6 s; tags,
  refs, names, ruff, renames, release, pronouns, machine, times and reads pass. Its first
  run found one thing of mine, a test's database connection named `holder` (MX3), renamed
  `holder_conn`.
- `moxi-dev check --only lint`: exit 1, only for the known deptry finding in moxi-dev
  (`tests/test_kit.py:868: DEP001 '_wmi'`), not this change. rounds' import contracts
  (3 kept, 0 broken) and its dependency checks, in and outside tests, pass.

## Scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from
87d4d69cde5770602a1775846aa4f6ce2ec0c346 .` over both commits and the tree: exit 0, no
finding printed (its only output was uv building the workspace). Run again after this
section was written, with the same result. My own read of the diff found no home path,
machine name, user name, token or key.

## For the lead

- No deploy step: no config, setting or store migration. The queue file's cancel events
  gain an optional `attempts` key; older readers ignore it.
- The built-in CI status command now asks gh for `attempt`; a project with its own
  `status` command is unaffected, and reads as before when it prints none.
- Owed on Windows and macOS (each changed test file): tests/test_lane_send.py,
  tests/test_index.py, tests/test_removal.py, tests/test_sweep.py,
  tests/test_queue_main.py, tests/test_retest_real_pytest.py (its Windows branch is the
  point), tests/test_gitreads.py, tests/test_check_in_cloud.py. The two SIGTERM-ignoring
  stop tests are POSIX only by mark; the plumbing-made commits need no file of that name
  on disk.
- `CLOUD-REPORT.md` is its own commit, to be dropped.
