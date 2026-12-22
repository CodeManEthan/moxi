effort: high

# Cloud report: a batch's local check beside the lander's passes

Start commit: `57c2770cb5f7aeb01bd796e4eb7d6e0f5a9f787f` ("Merge branch 'queue-stop-end'").
Branch: `claude/cloud-lkb-b1-lander-keeps-building`. Build commit: `3d0f2e4ac757226149334d5f0fa38f906c9301f8`.

The start commit had none of this: `ci.local` ran inside the pass (`run_local`,
`attempt_local`), and the only background run was a carry's check. All of it is built
here.

## What was built, file by file

- `packages/rounds/src/moxi_rounds/batching.py`
  - New constants: `LOCAL_PLACE = ".queue-local"`; the two new kinds `LOCAL_STARTED =
    "local check"` and `LOCAL_ENDED = "local check ended"`; `LOCAL_KINDS` (the four local
    kinds); the `why` words `AT_HEAD_WHY` and `UPDATE_WHY`.
  - New module items: `_LocalCheck` (the held check: repo, batch, commit, head, handle,
    ticket), `_InLine` (a run of this process in the check line: handle, repo, batch,
    carry, told, recorded), `_LOCAL_CHECKS` (by worktree path), `_IN_LINE` (by tag),
    `owes_local(batch, has_local=)`, `release_local(repo, ...)`.
  - New `_Pass` methods: `start_local_check`, `resolve_local_check`,
    `read_local_check`, `drop_local`, `end_local_check`, `record_told`, `look_told`,
    `clear_line`, `sweep_local`, `ready_check_place` (the old body of
    `ready_carry_place`, given a place and the words for what it holds).
  - Removed: `_Pass.run_local` and `_Pass.attempt_local`; `start_local_check` is called
    where they were called.
  - Changed: see "Every existing function changed".
  - Module docstring: **Check**, **Read**, **Carry** (one run in the line; the short
    pass starts no local check), **Red** (the second run and the check at `M`, beside
    the pass), **Several batches** (one run of the lander in the line, giving way).
- `packages/rounds/src/moxi_rounds/queue_ci.py`: the background thread's name is
  `queue-check-<tag>` (was `carry-check-<tag>`), and the module docstring says a
  `Background` is also each batch's local check.
- `packages/rounds/src/moxi_rounds/lander.py`: `_work` calls `batching.release_local`
  first when `quiet.enter` is blocked, still under the lander lock; the module docstring
  has a paragraph "A batch's local check", and `run`'s docstring names `release_local`.
- `packages/rounds/src/moxi_rounds/queue_view.py`: a running batch's line adds `, local
  check waiting or running for <took> (<queue dir>/local.log)`, or `, local check started
  <took> ago by a lander that has ended (...)` with no lander, while a `local check` is
  its newest local record (`_local_check`, new); the module docstring says so.
- `packages/rounds/src/moxi_rounds/queue_file.py`: the docstring's `run` kinds describe
  `local check` and `local check ended`.
- `packages/rounds/README.md`: "A batch." (the check in the background in
  `.queue-local`, what goes on meanwhile, owing, giving way, a dead lander's check), the
  short pass (starts no local check), the lander's quiet tickets and the install update,
  "A red candidate." (second run at once; the red path waits for the check), the
  worktree paragraph of the focused retest, and the `moxi rounds queue` line.
- `packages/rounds/CHANGELOG.md`: one bullet, first under "## Unreleased".
- Tests: `tests/test_queue_local_check.py` (new), `tests/test_queue_batch.py`,
  `tests/test_queue_carry.py`, `tests/test_lander.py`.
- `check_line.py` is untouched.

## Each test and the number it proves

In `packages/rounds/tests/test_queue_local_check.py` unless named otherwise:

| # | test |
|---|------|
| 1 | `test_an_older_batch_green_on_ci_lands_in_the_pass_while_a_newer_check_waits` |
| 2 | `test_while_a_check_waits_the_next_batches_are_built_and_pushed_up_to_the_cap` |
| 3 | `test_a_batch_green_on_ci_waits_for_its_check_and_lands_the_pass_after_it` (the `check.ran` record under `check.local` is the same as before: step, commit, candidate, exit code, place, argv) |
| 4 | `test_a_red_ci_asks_its_rerun_at_once_and_waits_for_the_check_to_judge` |
| 5 | `test_a_red_check_runs_again_before_ci_ends_and_never_a_third_time[green]`, `[red]` |
| 6 | `test_the_check_at_the_base_waits_beside_the_pass_while_an_older_batch_lands` |
| 7 | `test_each_way_a_batch_ends_ends_its_check_once_and_the_next_check_starts[left]`, `[paused]`, `[below ended]`, `[halved]` |
| 8 | `test_on_the_real_line_a_newer_check_is_gone_before_a_carry_or_retest_runs` (a real `QueueCi` with one place, the real check lock; a carry, then two more batches with a focused retest) |
| 9 | `test_a_newer_check_gives_way_to_an_older_batchs_run_once[local check, check at the base, carry, retest × waiting, begun]` (8 cases; two results still allowed after the end), `test_a_newer_batchs_retest_and_check_wait_beside_an_older_check_and_end_nothing`, `test_a_check_that_ended_just_before_it_is_told_counts`, `test_a_check_told_to_end_that_gives_exit_0_counts_nothing`, `test_a_check_that_ends_inside_a_pass_starts_nothing_and_is_read_at_the_next[the next batch's start]`, `[its own batch's step]`, `test_a_check_that_cant_be_ended_holds_the_line_and_an_older_batch_still_lands` |
| 10 | `test_a_check_a_killed_lander_left_is_ended_and_started_anew[start recorded]`, `[no record]` (a real tagged child; skipped on Windows, as the existing sweep test is), `test_a_check_a_killed_lander_left_that_cant_be_ended_starts_none_and_others_land` |
| 11 | `tests/test_queue_carry.py::test_an_update_ends_a_waiting_local_check_and_lets_its_ticket_go_before_the_lock` (beside `Updating`: the end is recorded and the ticket gone while this thread still holds the lander lock; the successor starts the check anew and lands) |
| 12 | `test_a_check_that_ends_between_failed_reads_leaves_their_count_as_it_was` |
| queue line | `tests/test_lander.py::test_the_queue_names_a_local_check_that_waits_or_runs_until_its_end[local]`, `[local wait]`, `[ended]` (with and without a lander, gone after each of the three ends, back for a new start) |

### Tests 1 and 2 on the start commit

Run in a throwaway worktree of `57c2770cb5f7` (in a folder of its own, removed after),
with this build's `test_queue_local_check.py` and `test_queue_batch.py` copied in. The
stand-in that shows the wait is `FakeCi.local`: a local run asked for on the main thread
while the local gate is shut fails the test ("a lander pass waited for a local check")
instead of hanging. Both fail there, at the pass that would wait:

```
src/moxi_rounds/batching.py:1923: in check
src/moxi_rounds/batching.py:1942: in run_local
src/moxi_rounds/batching.py:1958: in attempt_local
>           raise AssertionError("a lander pass waited for a local check")
E           AssertionError: a lander pass waited for a local check
tests/test_queue_batch.py:218: AssertionError
FAILED tests/test_queue_local_check.py::test_an_older_batch_green_on_ci_lands_in_the_pass_while_a_newer_check_waits
FAILED tests/test_queue_local_check.py::test_while_a_check_waits_the_next_batches_are_built_and_pushed_up_to_the_cap
ERROR tests/test_queue_local_check.py::test_an_older_batch_green_on_ci_lands_in_the_pass_while_a_newer_check_waits
ERROR tests/test_queue_local_check.py::test_while_a_check_waits_the_next_batches_are_built_and_pushed_up_to_the_cap
2 failed, 28 deselected, 2 errors in 3.95s
```

The two errors are the `fake` fixture's teardown there: `AttributeError: module
'moxi_rounds.batching' has no attribute '_LOCAL_CHECKS'`, which the start commit lacks.
Test 1 fails at its third pass (`tests/test_queue_local_check.py:113`), as the newer
batch is built; test 2 at its first (`:134`).

## Suites run, with counts and times

All as an ordinary user (not root), umask 022, `UV_PYTHON=3.12`, in `packages/rounds`:

- The touched test files (`test_queue_local_check`, `test_queue_batch`, `test_queue_carry`,
  `test_lander`, `test_queue_local`, `test_queue_stack`, `test_queue_retest`), `-n 4`:
  **397 passed in 135.69 s**. The same set at the start commit: 363 passed.
- Five runs under `-n 2` of every new test that waits on a process or a thread: all of
  `test_queue_local_check.py` (tests 1–10 and 12, including 8 and 10, 30 cases) and test 11.
  Each run: **31 passed**, in 23.06 s, 25.38 s, 28.68 s, 22.61 s and 23.69 s.
  The second, third and fourth runs overlapped a static check on the same machine.
- Whole suite of `packages/rounds`, `-n 4`, first run: 69 failed, 8667 passed,
  5 skipped in 683.34 s.
  - 68 failures were `tests/test_rule.py`.
  - 1 was mine, `tests/test_unfenced.py::test_nothing_in_rounds_places_a_file_past_the_choke_points`.
    The broad `except BaseException` in `read_local_check` had no `except UnfencedTest:
    raise` before it. Fixed, and that test and `test_queue_local_check.py` passed (93
    passed).
- Whole suite again after the fix: **68 failed, 8668 passed, 5 skipped in 830.17 s**
  (wall 832 s).
  - All 68 failures are `tests/test_rule.py`, each `moxi rounds: error: unrecognized
    arguments: Q1` (or `park:Q1`, `narrow:Q1=none`).
  - They are not this build's. In a throwaway worktree of the start commit,
    `tests/test_rule.py` gives the same **68 failed, 99 passed**.
- From the repo root, `uv run --locked moxi-dev check --static`:
  - first: exit 1. `ruff fail`: FBT003 at two lines of `test_queue_local_check.py`
    (`begun` given by position), fixed with a keyword;
  - after the fix: **exit 0** (tags, refs, names, ruff, renames, release, pronouns,
    machine, times and reads all pass), 437 s.
- From the repo root, `uv run --locked moxi-dev check --only lint`: exit 1.
  - The only failure is `packages/moxi-dev/tests/test_kit.py:868:12: DEP001 '_wmi'
    imported but missing`, the known sandbox finding.
  - `lint rounds` passes (contracts 3 kept, 0 broken; no dependency issues), 63 s.

## Every failure

- Tests 1 and 2 at the start commit: as above, wanted.
- While building, fixed before the commit:
  - FBT001 on `record_told`, whose `head` is now keyword-only;
  - the carry tests' new-lander helper did not forget `_IN_LINE`;
  - sequencing slips in the new tests (a batch is built after the advance loop; a
    refused start counts no start; the failed-read count);
  - **the real bug in `sweep_local`** (rule 1, try 11);
  - a stacked red batch waits for its below before a retest, so the "newer retest"
    case was rebuilt on halves;
  - test 8's first drafts: an identity read of a gone pid, and a wait on a held
    handle;
  - test 11's first draft: `lander.held` re-took the lock.
- After building: the `test_unfenced` failure (fixed), FBT003 (fixed), and the
  pre-existing `test_rule.py` and `_wmi` findings (not mine).

## The scan

`timeout -s INT -k 30 600 uv run --locked moxi publishing scan --ci --rev HEAD --from
57c2770cb5f7aeb01bd796e4eb7d6e0f5a9f787f .` was run with HEAD at the build commit
`3d0f2e4ac757`. It gave **exit 0**, and its output was uv's own build lines only, no
finding:

```
      Built moxi-publishing @ file:///<checkout>/packages/publishing
      ...                                   (uv's build lines for the workspace)
Uninstalled 27 packages in 23ms
Installed 27 packages in 4ms
exit 0
```

The same scan runs again once this report is committed, before the push, and that run
decides it. My own read of the whole diff found no home path, machine name, user name,
token or key. The test text uses `<worktree_dir>` and the tests' own temporary folders;
its only email is the fixtures' `coder@example.test`.

## Readings A to G, as decisions

- **A.** Built as read. In `advance`, a batch that owes its check starts it when none
  runs, lands only when it no longer owes one, and returns just before `red` unless CI is
  red or cancelled with no `rerun` record yet. Then `red` asks for the rerun at once. A
  RERUN record is written only by that call. `red`'s `rerun is None` branch no longer
  runs a check, and its short-pass return for a red local check is gone. The RERUN keeps
  its fields, and its `local` still says whether the newest local result was red.
  What I would change: nothing. A batch that is cancelled and owes its check takes the
  same road as a red one.
- **B.** Built as read. `NotFree` gives `local wait` (commit, reason). Any other
  `queue_ci.RUN_RAISES` is said, and recorded as `local check ended` with `why` "it could
  not run: …". Anything else that ended the thread is recorded so too ("it ended with an
  error: …"), then the handle and ticket go, then it is raised.
  What I would change: nothing.
- **C.** Built as read. A dead lander's local check that can't be ended sets
  `local_held`, and `clear_line` refuses every start of this lander: local check,
  carry's check and retest. A dead lander's carry check that can't be ended stays as
  today (`carry_held` holds only that batch's carry).
  That last case does break rule 1 in letter. Its run is still in the line, yet this
  lander can start a local check or a focused retest beside it. No lock refuses, since
  it is another process. It takes a place of the line like any other check of the
  machine. What I would change: make `clear_line` also refuse while a `carry check
  ended` with `left` is the newest carry record of a running batch, as `local_held`
  does. It is not built: the design does not ask for it.
- **D.** Built as read. `end_local_check(..., of=batch.id)` is the first line of
  `end_batch`, so its record lands on a batch that still runs.
- **E.** Built as read.
  - If `run_event` raises in `read_local_check` (the queue file locked or refused),
    `drop_local` is not reached: the handle stays in `_LOCAL_CHECKS` and `_IN_LINE`,
    and the next pass reads and writes it.
  - A told check whose `local check ended` could not be written keeps `recorded =
    False`. `look_told` writes it at the next pass, before it lets the handle go.
  - The one exception is B's "anything else", which lets go in a `finally` and raises.
- **F.** Built as read. `release_local` builds a `_Pass` with no CI and calls
  `end_local_check(UPDATE_WHY)`:
  - a check that has ended is read (its `local` or `local wait` goes on record);
  - one still in the line is told to end, recorded and its ticket released.

  It runs first in `except quiet.Blocked`, before the `holds_carry` loop. `UnfencedTest`
  is re-raised; any other error is said and the lander goes on stopping.
- **G.** The new kinds are `LOCAL_STARTED = "local check"` and `LOCAL_ENDED = "local
  check ended"`. Also new: `LOCAL_KINDS` (`local`, `local wait`, `local check`, `local
  check ended`), `AT_HEAD_WHY` ("its result at the batch's base went to the target's
  head") and `UPDATE_WHY` ("an install update ended it").

## Each try at breaking the two rules

The first rule, "a run is in the line from its start until it is gone and its end is on record;
nothing starts while a run is in the line."

1. A newer batch's check had begun (its process wrote its pid) when the older batch's
   carry came due, on the real line and lock. The process was gone before the carry's
   check started, there was no `RuntimeError`, and the carry landed (test 8). The same
   held for a focused retest, which runs inside the pass and would have hit the lock
   (test 8).
2. A waiting or a begun newer check, against each of the four older needs (test 9):
   - exactly one `local check ended`;
   - its handle leaves `_IN_LINE` before the older run starts;
   - no second end.
3. A check that ended by itself just before it would be told is read, and its result
   counts. Nothing is told (test 9).
4. A check that ends by itself inside a pass (`handle.ended()` turns true between
   steps), tried both before the next batch's start and before its own batch's step:
   nothing new starts, and the result is read at the next pass (test 9). Here
   `clear_line` refuses when its own batch is in the line, and when an older one is.
5. A check that can't be ended: `end` is called once, and the entry stays told in
   `_IN_LINE`. Every start refuses until a later pass sees it gone and on record; an
   older batch still lands meanwhile (test 9).
6. A carry's check in the line during a whole pass. `resolve_carry` can return without
   making the pass short when a round lock is busy. `clear_line` looks at `_IN_LINE`
   (`one.carry`), not only at `short`, so nothing starts.
7. A killed lander's check:
   - With its start on record and a real tagged child left, the next pass ends the
     child and records the end before anything starts.
   - Killed between start and record: `end_leftovers` on `.queue-local`'s tag file
     ends it (test 10).
   - A child that can't be ended keeps every start out while other batches land (test
     10).
8. An install update: `release_local` ends the check and records it while the lander
   lock is held. The ticket goes before the lock (test 11).
9. A batch ending while its check is already told: `end_local_check` returns False at
   once, with no second `end` and no second record.
10. A told check whose end record failed to write: the handle stays (reading E).
11. **A break found and fixed while building.** `sweep_local` ran in a pass with no
    held check. It took this process's own told check, gone by then but last recorded
    with `left`, for a dead lander's, and wrote a second `local check ended`. The sweep
    now skips tags this process started (`_KNOWN_TAGS`).
12. **A gap, left as reading C says:** a dead lander's carry check that can't be ended
    does not keep a local check or retest out of the line.
13. Two of this process's runs could share a `.queue-local` reset with a run still in
    it. `start_local_check` asks `clear_line` before it resets `.queue-local`, and a
    run told to end is in `_IN_LINE` until it is gone. A reset never comes under a live
    check.

The second rule, "nothing lands without its own local check passed at the exact commit, or its
failure excused."

1. CI green with the check owed: no landing in any number of passes (test 3). The
   green branch of `advance` requires `not owes_local`.
2. A check told to end that gives exit 0: no `local` result is written; only `local
   check ended`, which counts nothing (test 9).
3. A check at `M` that passes: its `local` goes to the target's head, and the batch gets
   `local check ended` (AT_HEAD_WHY). It never counts as the batch's own result (test
   6).
4. A check that gave way, was lost, or could not start: `owes_local` stays true, and two
   results are still allowed after it (tests 9, 10).
5. A third run: after two results `owes_local` is false and nothing starts again (test
   5).
6. Red twice: the red path with the `local` failure, which only the comparison at `M`
   excuses, as before (test 5, `[red]`).
7. The exact commit: the check runs at `batch.candidate`, in `.queue-local` reset there,
   and its `local` is recorded on that batch. A batch's candidate never changes, and a
   rebuilt batch is a new batch that owes its own. A carried batch lands at the merge
   `K` on the carry's check of `K`, unchanged.
8. A result read from another batch's check: the handle is keyed by its place, and its
   `_LocalCheck` names its own batch and commit, so a result lands only on its own
   batch.

## Other file locks the check's thread and a pass could both take

`moxi.files.lock` is not re-entrant per process, so any lock both a pass and the
background thread take could raise. I looked at each:

- **The check lock** (`check.lock`, its line and holder files): shared by the local
  check, the carry's check and the focused retest. This is the one the design guards:
  `clear_line`, so only one run of the process is in the line.
- **Quiet tickets.** Each run writes its own ticket file (kind `local` or `carry`); the
  pass's ticket is another file. These are written files, not locks.
- **The queue file's lock.** Taken by `queue_file.append` and `read`. Only the pass
  thread writes the queue file; the background thread returns a result and the pass
  records it.
- **Round locks and the finish lock.** Taken only by the pass.
- **`check_temp`'s folders.** `_take` catches a `RuntimeError` and gives each run a
  folder of its own, so a run and the pass never share one.
- **comms locks.** Gated per process with a `threading.Lock` in comms; the background
  thread sends nothing.
- **`quiet.lock`.** Used only by `quiet.run`, not by a lander.
- **The worktrees.** `.queue` is the pass's, `.queue-carry` the carry's, `.queue-local`
  the local check's, each reset only by its owner. `rebuilding.end_leftovers(self.place)`
  in a build acts on `.queue` only, so it cannot end a running local check. This is why
  the check needed its own worktree.

Nothing else is shared. No other lock was found that both could take.

## One example of each new record (queue file, `run` events)

A start, at the candidate:

```json
{"event": "run", "batch": "141927bbee41-2", "kind": "local check",
 "commit": "3f0c9a6b2d4e8f10a1b2c3d4e5f60718293a4b5c",
 "argv": ["ci-local", "3f0c9a6b2d4e8f10a1b2c3d4e5f60718293a4b5c"],
 "place": "<worktree_dir>/proj-a/.queue-local",
 "tag": "9d1e0c7a5b3f42e8a6c4d2b0f1e3a5c7", "at": "2026-12-22T10:00:00Z"}
```

A start at the batch's base `M` (the comparison) has `"head"` too, equal to `commit`.

An end with no result (each `why` the build writes: `its batch ended: <why>`, `it made
way for batch <id>'s <local check|carry's check|retest>`, `it could not run: <error>`,
`it ended with an error: <repr>`, `its result at the batch's base went to the target's
head`, `an install update ended it`, `the lander that started it ended`):

```json
{"event": "run", "batch": "141927bbee41-3", "kind": "local check ended",
 "commit": "3f0c9a6b2d4e8f10a1b2c3d4e5f60718293a4b5c",
 "tag": "9d1e0c7a5b3f42e8a6c4d2b0f1e3a5c7",
 "why": "it made way for batch 141927bbee41-2's carry's check",
 "at": "2026-12-22T10:03:00Z"}
```

One whose processes could not be ended:

```json
{"event": "run", "batch": "141927bbee41-3", "kind": "local check ended",
 "commit": "3f0c9a6b2d4e8f10a1b2c3d4e5f60718293a4b5c",
 "tag": "9d1e0c7a5b3f42e8a6c4d2b0f1e3a5c7",
 "why": "the lander that started it ended", "left": [4321],
 "at": "2026-12-22T10:05:00Z"}
```

The check at `M` that passed puts its `local` on the target's head (the record shape is
today's) and this on the batch:

```json
{"event": "run", "batch": "141927bbee41-2", "kind": "local check ended",
 "commit": "b1e2...", "tag": "...", "why": "its result at the batch's base went to the target's head",
 "head": "b1e2...", "at": "..."}
```

`local`, `local wait`, `rerun` and `check.local` keep their shapes.

## What builds that change the same functions must do at the merge

- Code that called `_Pass.run_local` or `attempt_local` calls
  `start_local_check(batch, commit, head=...)`. It returns nothing. The result is read
  later by `resolve_local_check`, so a caller that needs it must return and wait for a
  later pass (`owes_local`).
- Anything new that puts a run of the lander into the machine's check line must:
  - ask `clear_line(batch, what)` just before it starts;
  - add its handle to `_IN_LINE` (with `carry=True` for a carry's);
  - leave it there until the run is gone and its end is on record.
- Any new way a batch ends must go through `end_batch`, which ends the batch's local
  check first (`of=batch.id`).
- `advance`: a new step between reading CI and `red`, or before the green landing, must
  keep the owed-check return just before `red` and the `not owes_local(...)` condition
  on the green branch.
- `red`: its `rerun is None` branch no longer runs a check, and it has no short-pass
  return for a red local check. A build that adds back a local run there breaks the
  non-blocking pass.
- `target_failures`: a local failure with no result at `M` starts the check at `M` and
  answers "not yet" (`None, True, False`). Keep that answer.
- `retest_group` answers busy when `clear_line` says no. `start_carry` starts nothing
  then, and `end_carry` marks its `_IN_LINE` entry told and recorded.
- `_failed_reads` passes over `LOCAL_KINDS`. A new local kind belongs in that tuple.
- `run` resolves the local check before the carry. `resolve_local_check` must stay the
  first step of every pass, short ones too.
- `lander._work` calls `batching.release_local` first in `except quiet.Blocked`, while
  the lander lock is held.
- Tests:
  - `FakeCi.start_local` records `local_starts`, and its `local` fails the test on the
    main thread while `local_gate` is shut;
  - the `fake` fixture and `forget_carries` clear `_LOCAL_CHECKS` and `_IN_LINE`;
  - a test that counts passes over a declared `ci.local` needs one more pass before a
    landing, since the result is read one pass later.

## Every existing function changed, with its lines

Lines at the start commit → lines now (from `git diff -U0`, the enclosing function at
each hunk):

- `batching.py`: `_failed_reads`: was 464-471, now 497-507
- `batching.py`: `_Pass.__init__`: was 764-792, now 873-902
- `batching.py`: `_Pass.run`: was 796-830, now 906-941
- `batching.py`: `_Pass.check`: was 1901-1923, now 2012-2034
- `batching.py`: `_Pass.run_local`: was 1925-1952, now removed
- `batching.py`: `_Pass.attempt_local`: was 1954-1963, now removed
- `batching.py`: `_Pass.advance`: was 1977-2064, now 2346-2436
- `batching.py`: `_Pass.red`: was 2189-2320, now 2561-2687
- `batching.py`: `_Pass.retest_group`: was 2498-2519, now 2865-2888
- `batching.py`: `_Pass.target_failures`: was 2949-2971, now 3318-3340
- `batching.py`: `_Pass.read_ended`: was 3647-3662, now 4016-4032
- `batching.py`: `_Pass.end_carry`: was 3710-3730, now 4080-4109
- `batching.py`: `_Pass.start_carry`: was 3748-3787, now 4127-4169
- `batching.py`: `_Pass.ready_carry_place`: was 3789-3808, now 4171-4173
- `batching.py`: `_Pass.end_batch`: was 4405-4428, now 4790-4815
- `lander.py`: `run`: was 254-271, now 263-282
- `lander.py`: `_work`: was 315-338, now 326-350
- `queue_ci.py`: `Background.__init__`: was 181-198, now 182-199
- `queue_view.py`: `lines`: was 32-139, now 34-143

Also changed (not functions): the module docstrings of `batching.py`, `lander.py`,
`queue_ci.py`, `queue_view.py` and `queue_file.py`, and `batching.py`'s constants after
`CARRY_PLACE` and after `LOCAL_WAIT`. `_Pass.ready_check_place` is new, with the old body
of `ready_carry_place`, which now calls it.

## Each changed existing test, and what it now says

In `tests/test_queue_batch.py`:

- `FakeCi` and the `fake` fixture are test support, not tests.
  - `FakeCi` gains `local_gate`, `local_begun`, `local_stopped_code`, `begun` and
    `local_starts`.
  - `start_check` waits on `check_gate`, and `start_local` on `local_gate`.
  - A local run on the main thread with the gate shut fails the test.
  - The fixture opens both gates, then forgets `_LOCAL_CHECKS` and `_IN_LINE` too.
- `test_a_lander_killed_during_its_local_run_runs_it_before_landing`: the kill is now
  raised where the check starts (`fake.start_local`), not in `local`. The batch is
  pushed with no local record; the next pass runs the check, and one more pass lands it.
- `test_a_stalled_local_check_keeps_the_batch_for_the_next_lander_pass`: two passes.
  The records are `pushed, local check, local wait, local check, read`, and the wait's
  reason is the refusal. Two more passes land it, since the result is read a pass
  later.
- `test_a_busy_lock_at_the_local_run_of_a_batch_with_no_target_waits_for_that_batch`:
  one more pass before it lands, for the same reason.
- `test_a_failing_local_run_is_rerun_then_compared_with_local_at_m`: four passes (was
  two) before the confirmation candidate, then three (was one) before the pass at
  `ABSENT_S`. Each check is read a pass later. The checks and the ejection are as
  before.
- `test_a_stalled_local_comparison_keeps_a_moved_target_batch_for_retry`: one more pass
  before the hand commit and one more after.
  - The batch keeps one `local wait` at `M`.
  - Its newest record is a new `local check` at `M` (`head`), which starts again.
  - Before, the newest record was that `local wait`.
- `test_a_local_failure_main_has_too_lands_and_the_gate_accepts_it`: five passes (was
  three) before it lands, for the same reason.

In `tests/test_queue_carry.py`:

- `forget_carries` also forgets `_LOCAL_CHECKS` and `_IN_LINE` (test support), and
  `a_new_lander` uses it.
- `test_a_short_pass_leaves_a_pushed_batch_with_no_local_run_unread` is replaced by
  `test_a_short_pass_reads_ci_and_starts_no_local_check_for_a_batch_that_owes_one`. The
  newer batch's first check found the line stalled. In the short pass that starts the
  older batch's carry:
  - that end is recorded (`local wait`);
  - the newer batch's CI is read (`read`);
  - no second check starts (one `local check`).

  Once the carry has landed, the check starts again, and its `local` is on record a
  pass later. Before, a short pass left the batch unread.
- `test_a_short_pass_reruns_nothing_for_a_batch_whose_local_run_is_red` is replaced by
  `test_a_short_pass_asks_cis_rerun_and_starts_no_second_local_run`. The newer batch's
  check was red once and its CI reads red. The short pass:
  - asks CI's one rerun (`reruns == [(("101",), True)]`, one `rerun` with `local` true
    and `runs` `["101"]`);
  - starts no second check (`fake.locals` unchanged).

  The next full pass lands the older batch and runs the second check, and there is
  still one `rerun`. Before, the short pass asked nothing.

No other existing test changed its expectation.

## The lead's live acceptance: config, `ci` commands and steps (a)–(d)

Not run here: no real queue may run in this sandbox. The command names below are the
ones the tests use (`moxi projects add/set`, the API calls of the `ready` fixture in
`tests/test_queue_batch.py`, `moxi rounds queue`). Three things should be checked on
the first try, since no test here reads them:
- the workflow path that `ids` prints must match `workflows`;
- the `jobs` JSON fields;
- the place of rounds' config file under `MOXI_HOME` (written below as
  `$MOXI_HOME/config/rounds/config.toml`).

POSIX shell (Linux, macOS). On Windows, use Git Bash for the same lines, `taskkill /F
/PID <pid>` for `kill -9`, and `tasklist /FI "PID eq <pid>"` for `ps -p`.

### Setup (a scratch home, a bare folder as remote)

```sh
export MOXI_HOME="$(mktemp -d)"; ACC="$MOXI_HOME/acc"; mkdir -p "$ACC"
git init -q --bare "$ACC/remote.git"
git clone -q "$ACC/remote.git" "$ACC/repo" && cd "$ACC/repo"
git config user.name coder; git config user.email coder@example.test
mkdir -p .github/workflows && echo "name: ci" > .github/workflows/ci.yml
echo base > base.txt && git add -A && git commit -qm base && git push -q origin HEAD:main
moxi projects add acc --root "$ACC/repo" && moxi projects set acc --notes-root "$ACC/notes"
```

`$ACC/ci.py`, the `ci` commands. A run reads green for each tip listed in
`$ACC/green`, and stays in progress otherwise:

```python
import json, pathlib, sys
acc = pathlib.Path(__file__).parent
green = set((acc / "green").read_text().split()) if (acc / "green").exists() else set()
what = sys.argv[1]
if what == "ids":
    print(json.dumps([{"id": 1, "path": ".github/workflows/ci.yml"}]))
elif what == "status":
    tip = sys.argv[2]; done = tip in green
    print(json.dumps([{"databaseId": 101, "workflowDatabaseId": 1, "headSha": tip,
                       "status": "completed" if done else "in_progress",
                       "conclusion": "success" if done else "", "url": "",
                       "createdAt": "2026-12-22T00:00:00Z"}]))
else:  # jobs {run}
    print(json.dumps([{"name": "ci", "status": "completed", "conclusion": "success"}]))
```

`$ACC/local.py`, the `ci.local`. It notes its pid, then waits while `$ACC/hold`
exists, unless its tip is listed in `$ACC/pass`:

```python
import os, pathlib, sys, time
acc, tip = pathlib.Path(__file__).parent, sys.argv[1]
with open(acc / "pids", "a") as f: f.write(f"{os.getpid()} {tip}\n")
end = time.time() + 3600
while (acc / "hold").exists() and time.time() < end:
    if (acc / "pass").exists() and tip in (acc / "pass").read_text().split(): break
    time.sleep(1)
print("local check passed at", tip)
```

`$MOXI_HOME/config/rounds/config.toml` (put the real path of `$ACC` in for `ACC`, and
`python3` or `python` for `PY`):

```toml
[check_lock]
at_once = 1

[projects.acc]
land = "queue"
batches_at_once = 2
check = { command = "PY -c \"print('full')\"", scoped = "PY -c \"print('scoped')\"" }
ci = { workflows = [".github/workflows/ci.yml"], remote = "origin", local = { command = "PY ACC/local.py {tip}" }, status = ["PY", "ACC/ci.py", "status", "{tip}"], ids = ["PY", "ACC/ci.py", "ids"], jobs = ["PY", "ACC/ci.py", "jobs", "{run}"], status_timeout_s = 30 }
```

`$ACC/ready.py NAME FILE`: a build ready to land, made as the tests' `ready` fixture
makes it (open, declare, commission, one commit, check, verdict, join):

```python
import pathlib, subprocess, sys
from moxi_rounds import checking, commissioning, joining, log, opening, verdicts
name, file = sys.argv[1], sys.argv[2]
opening.open_round(name, description="acceptance", by="planner", flow="fix")
notes = pathlib.Path(sys.argv[3]) / "rounds" / name.split("/")[1]
path = log.round_log(notes)
log.append(path, "stage.declared", {"id": "B1", "repo": "acc", "branch": name.split("/")[1],
                                    "after": []}, by="planner")
tree = pathlib.Path(commissioning.commission(name, "B1", builder="coder",
                                             by="planner").worktree)
(tree / file).write_text(name + "\n")
subprocess.run(["git", "-C", str(tree), "add", file], check=True)
subprocess.run(["git", "-C", str(tree), "commit", "-qm", f"work of {name}"], check=True)
head = subprocess.run(["git", "-C", str(tree), "rev-parse", "HEAD"], check=True,
                      capture_output=True, text=True).stdout.strip()
checking.check(name, "B1", by="coder")
report = path.parent / "build-report-B1.md"
report.write_text("# report\n\n```toml rounds\n" + "\n".join([
    'kind = "build"', 'switches = "none"', 'verdict = "publishable"', 'pass = "full"',
    'by = "critic"', 'model = "a-model"', 'stage = "B1"', f'head = "{head}"']) + "\n```\n")
verdicts.record(name, report, by="critic")
joining.join(name, "B1", by="coder")
```

Helpers used below:

```sh
R() { uv run --locked python "$ACC/ready.py" "$1" "$2" "$ACC/notes"; }
Q() { moxi rounds queue --repo acc; }
REFS() { git -C "$ACC/remote.git" for-each-ref --sort=creatordate --format='%(refname:short) %(objectname)' 'refs/heads/queue-*'; }
LOG() { find "$MOXI_HOME" -name lander.log -path '*acc*' | head -1; }
```

### (a) two builds finished, both batches pushed while one's check waits

```sh
R acc/r1 one.txt; Q                  # starts the lander; r1's check passes at once
sleep 70; touch "$ACC/hold"; R acc/r2 two.txt; sleep 70
REFS                                 # two queue-* refs
Q                                    # r2's batch: ", local check waiting or running for ..."
```

### (b) the first turns green and lands within two minutes while the second's check waits

```sh
REFS | head -1 | cut -d' ' -f2 >> "$ACC/green"; sleep 120
git -C "$ACC/repo" log --oneline -3 main     # r1's merge is on main
Q                                            # r2 still says "local check waiting or running"
```

### (c) main moved by hand; the second turns green while the third's check runs

```sh
R acc/r3 three.txt; sleep 70
REFS | sed -n 2p | cut -d' ' -f2 >> "$ACC/pass"; sleep 70   # r2's check passes; r3's begins
git -C "$ACC/repo" checkout -q main && echo hand > "$ACC/repo/hand.txt" \
  && git -C "$ACC/repo" add hand.txt && git -C "$ACC/repo" commit -qm "hand commit"
REFS | sed -n 2p | cut -d' ' -f2 >> "$ACC/green"; sleep 150
grep "made way for batch" "$(LOG)"           # r3's check ended for r2's carry's check
git -C "$ACC/repo" log --oneline -4 main     # r2 landed carried onto the hand commit
tail -2 "$ACC/pids"; Q                       # r3's check started again (a new pid)
```

### (d) the lander is killed while a check runs; the next one leaves no process of it

```sh
OLD=$(tail -1 "$ACC/pids" | cut -d' ' -f1)
kill -9 "$(grep -o 'started, pid [0-9]*' "$(LOG)" | tail -1 | cut -d' ' -f3)"
ps -p "$OLD"                                 # the old check still runs, orphaned
Q; sleep 70                                  # a new lander starts
grep "ended what was left of it" "$(LOG)"    # the sweep, said once
ps -p "$OLD" || echo "old check gone"        # no process of it is left
tail -1 "$ACC/pids"                          # the check started anew (a new pid)
rm "$ACC/hold"                               # let everything land; then rm -r "$MOXI_HOME"
```
