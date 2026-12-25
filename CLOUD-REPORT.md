effort: high

# Cloud report: the Rounds page's gather does less work

- Start commit: `418dc17c0114805a85ec326dfb22c8a0cdee8dc4` ("Merge branch 'loadout-asks-the-placer'").
- Branch: `claude/cloud-rpl-b3-less-work`. One build commit, then this report.
- Only `packages/rounds` changes.

## Built, file by file

All paths under `packages/rounds/`.

- `src/moxi_rounds/walks.py` (new): `kept(state, key, make)` keeps an answer worked out
  in one pass over a round's history on that `State` (in its `__dict__`), tied to the
  state's id, the history list's identity and its length. Another list, or one more
  event (as `states.folding` appends in place), makes it again. `dataclasses.replace`
  and copies keep nothing. Nothing global holds a state.
- `src/moxi_rounds/at_once.py` (new): `each(calls)` runs calls at most `AT_MOST` (8) at
  once, in daemon threads named `rounds read`, each in a copy of the caller's context
  (`contextvars.copy_context`), and gives each `Outcome` in the order given. One call,
  or `AT_MOST` 1, runs in the caller's thread. A fence refusal (`UnfencedTest`) is
  carried to the caller and raised by `Outcome.get()`. No pool, nothing at exit.
- `src/moxi_rounds/stages.py`: `build_of` reads the answer for every stage from one
  pass (`_builds_of`), kept through `walks.kept`. The walk (`_build_of`) is kept for an
  event with no `type` and for a stage id that can't be a key.
- `src/moxi_rounds/decisions.py`: `finished` reads the lines of every stage's
  `finish.done` from one pass (`_finishes`), kept the same way, and asks
  `findings.within` only for those lines. Same fallback to the walk.
- `src/moxi_rounds/timing.py`: `_Reading._events` and `_first` read the events of one
  type from one pass by type (`_of_type`), kept the same way.
- `src/moxi_rounds/switches.py`: `_fold` is kept through `walks.kept` (its old body is
  now `_folded`). The listing's module shows moved from a `threading.local` to a
  `ContextVar`, so the threads of `at_once.each` see them. Writes go under
  `_shows_lock`. New `read_shows(modules)` runs the shows a listing will read, up to
  eight at once, inside `one_show_per_module`.
- `src/moxi_rounds/builds.py` (not in the expected list): `builds()` had a one-entry
  global cache (`_last`) keyed on the last history. It was lost whenever two rounds'
  states took turns, which happens constantly once parts are made in threads, and it
  held a history globally. It now keeps its answer on the state (`walks.kept`).
- `src/moxi_rounds/needs.py`: the `reading()` block is now a `_Block` holding the
  needed reads, the folds and the index summaries, each under a per-key lock. The file
  is stamped (size, mtime_ns, inode; a missing file has a stamp of its own) before the
  read. A read that raised, or a summary of an unreadable log, is not kept. When the
  outermost block ends, also by an exception, the tables are cleared and the context
  variables reset. New: `round_state(path)`, `project_state(path)`,
  `kept_summary(key, path, read)`, `in_block()`, `handed(call)`, and `home(project,
  settings)`, the block's home per project, public. Outside a block every read is as
  before.
- `src/moxi_rounds/index.py`: `read`, `rounds` and `glance` go through
  `needs.kept_summary` inside a block (only with no `env` of their own). The index is
  opened lazily (`_Lazy`), so a block whose summaries are all kept opens no connection.
- `src/moxi_rounds/showing.py`: `show` folds the round's log and its project's log
  through `needs.round_state` / `needs.project_state`, and resolves the home through
  `needs.home`.
- `src/moxi_rounds/tracing.py`: `_round_state` (other rounds read for a cited ruling)
  uses `needs.round_state`.
- `src/moxi_rounds/questions.py` (not in the expected list): `is_closed`, the "is that
  round closed?" question, reads the block's fold inside a block. This is the "closed?"
  read point 1 names, and it lives in this file.
- `src/moxi_rounds/checking.py` (not in the expected list): `seen_of` resolved the
  project's home once per open round (343 registry reads in the big kit). It now uses
  `needs.home`. One line, plus the local import.
- `src/moxi_rounds/listing.py`: `rounds(..., read_step=True)`. With `read_step=False`
  every `step` is None and no step is worked out. `waiting` first runs the module shows
  its rows will read through `switches.read_shows(_shown_modules(readable))`.
- `src/moxi_rounds/queue_file.py`: the short form. `SHORT_LEFT_OUT = {argv,
  before_jobs, waiting, workflows}` is left out of `run` events, and `argv` is also left
  out of a run's `check`. `kept(repo, short=True)` keeps it under its own key
  (`(path, "short")`), and `read(repo, short=True)` reads it. Whole-form readers and
  `appending` are unchanged.
- `src/moxi_rounds/telling.py`: `unresolved_rows(read=...)` takes the queues a caller
  already read. A repo it gives None for has no rows.
- `src/moxi_rounds/pagehandlers.py`: only `_gather`, `_gather_all`, `_strip_closed` and
  `_members` changed, plus new module functions `_act_times`, `_made` and `_notices`
  beside them. The module text was left alone.
  - `_gather_all` keeps the `key = token.key(...)` line in its loop. It collects the
    parts to make and makes them through `at_once.each`, then takes the outcomes in the
    listing's order, putting failed rows back at their places.
  - Both `listing.rounds` calls pass `read_step=False`.
  - Notices come from `_notices(queues)`.
  - `_strip_closed` keeps one sorted list of act times, extended once per part, instead
    of `board.tenth_act(all parts)` once per closed round.
  - `_members` reads each wanted repo's short form once, into `queues`. A failure is
    logged once and gives None.
- `CHANGELOG.md`: one entry at the top of Unreleased.
- README: nothing in it became untrue. The need-reads paragraph still holds. Unchanged.

## Tests added, and what each proves

The red check takes the rule out of the source, runs the test, and puts it back. Script:
`/opt/work/red.py`. Each line gives the mutation and the line that failed.

`tests/test_page_gather_work.py` (new) uses a rich kit: `page_kit.seed` (questions, a
wait, rulings, a dropped build, a closed round, an unreadable log, two projects, osprey's
open build read from git), plus:
- B2 recommissioned after its drop, and four switches in two modules;
- `tally`, a finished B1 with a later build;
- ten closed rounds, and 13 more each a minute apart;
- `needing`, which needs `tally:B1` and cites `tally:C1`.

The tests:

- `test_every_kept_answer_is_the_walk_s_for_every_stage_of_every_round_as_it_folds`:
  for every readable round log and every state while it folds (one state growing in
  place), `build_of`, `finished`, `builds`, timing's `_events`/`_first` (every type,
  stage and `after`) and `switches._fold` equal the test's walk copies. Red:
  - dropped builds ignored in `_builds_of`: `:185`;
  - the length check removed from `walks.kept`: `:191`;
  - finish lines dropped: `:208`;
  - events by type reversed: `:216`.
- `test_one_more_event_or_another_history_gives_a_new_answer`: one more event, and a
  replaced history list of the same length, each give a new answer. Red: without the
  length check `:221`, without the identity check `:235`.
- `test_the_board_is_the_one_the_walks_make_first_after_a_log_grew_and_at_a_git_pass`:
  the board equals one made by the walk copies. Those are the test's own copies of the
  old `build_of`, `finished`, timing's walk, `builds`, `_strip_closed`, `needs` reads
  without keeping and `folders.home`, with `AT_MOST=1`. It is checked first, after one
  log grew and one was dropped, and at a git pass. Red: strip cut-off taken from the
  newest act: `:269`. (The finish-lines and by-type mutations leave this board equal;
  the walk test above catches them.)
- `test_each_log_is_read_once_a_gather`: counts the successful reads inside the block
  by kind and path (round fold, project fold, index summary). Each is 1. Nothing of the
  block is kept after it, also after a log grew. Red:
  - fold not kept: `:314`;
  - project fold not kept: `:314`;
  - summary not kept: `:314`;
  - block tables not cleared: `:318`.
- `test_nothing_of_the_block_is_kept_after_a_gather_that_raised`: a gather that raises
  leaves no block. Red: context reset only on success: `:345`.
- `test_a_read_outside_the_block_is_read_each_time`: outside a block, each read is
  fresh. Red: a module-level block used outside: `:351`.
- `test_the_board_s_listing_asks_for_no_step_and_the_command_s_has_it`: the board asks
  `listing._step` nothing, and `listing.rounds()` gives steps. Red: board passes
  `read_step=True`: `:369`.
- `test_git_is_read_by_up_to_eight_at_once_and_the_board_is_the_one_read`: twelve more
  open osprey builds. Each git call waits up to 0.2 s for others (a hold, not a
  measure). The test then counts the most at once: more than 1 and at most 8, and the
  board equals the one made with `AT_MOST=1`. Red: no cap `:422`, serial `:422`.
- `test_each_module_s_settings_are_read_once_a_gather`: `rounds` and `sessions` shows
  are each read once a gather, and again once at the next. Red: thread results not
  stored: `:434`.
- `test_the_fence_s_refusal_in_a_thread_reaches_the_asker`: `UnfencedTest` raised in a
  part made in a `rounds read` thread reaches `Board.current()`. `at_once.each` keeps
  the other outcomes. Red: the refusal lost in `_run`: `:454`.
- `test_the_fence_s_refusal_reading_a_module_s_settings_reaches_the_asker`: the same for
  `read_shows`. Red: outcome read without `get()`: `:471`.
- `test_a_process_ending_while_a_read_is_held_ends`: a subprocess whose `at_once.each`
  is held forever in a daemon thread exits 0 when its main thread ends. Red: non-daemon
  threads hang until the bound: failed after 121 s, at the test's `timeout=120`.

`tests/test_queue_file.py` (new; the brief expected an existing file of this name, and
there was none):

- `test_the_short_form_reads_as_the_whole_file_as_it_grows_is_replaced_and_is_cut`:
  under `kept(short=True)` the short form gives the same members, batches, candidate
  runs, notices and line numbers as the whole file. It is checked after appends, a
  replacement, a cut and emptying, and outside `kept`. Run events lack
  `SHORT_LEFT_OUT`. Red: nothing left out: `:75`.
- `test_a_reader_that_does_not_ask_for_the_short_form_reads_whole_events[True|False]`:
  both orders of opening `kept`. Whole readers and `appending` get whole events. Red:
  one key for both forms: `:119`.
- `test_both_queues_give_their_notices_and_members`: two queue repos, both notices, file
  lines 2 and 2.
- `test_a_queue_that_can_t_be_read_gives_nothing_and_the_board_stays_up[a line that is
  no event|no file to read]`: the board stays up. That repo has no notices, the other
  repo's are there, and the failure is logged once over two boards. Red:
  - notices read through `telling.unresolved_rows()`: the board raised;
  - `_members` raising: the same.
- `test_a_board_keeps_no_queue_file_open_for_a_repo_with_no_open_build`: only the repo
  with an open build is kept. Red: every queue repo kept: `:208`.

### Existing tests whose lines changed (no claim changed, none removed, loosened or skipped)

- `tests/test_need_reads.py`, the `reads` fixture: its stand-in for `needs.log` also
  carries `read=log.read`, because `needs.project_state` calls it.
- `tests/test_session_work.py::test_closing_the_board_lets_its_kept_queue_file_go`,
  line 370: the kept key is `(path, "short")`, because the board keeps the short form.
  The claim (closing lets the file go, two boards share it) is unchanged.

## Suites

- Whole `packages/rounds` suite: 252 files in 21 parts of 12, `-n 4`, run as a non-root
  user with umask 022. **11506 passed, 69 failed, 5 skipped**, pytest wall time summed
  1463 s (24.7 min of parts).
  - 68 failed in `tests/test_rule.py` (`moxi rounds: error: unrecognized arguments:
    Q1`). This was **red at the start commit too**: a worktree of `418dc17c` gave the
    same "68 failed, 115 passed" for `test_rule.py` + `test_session_work.py`. Not mine.
    Left as it is.
  - 1 failed in `tests/test_session_work.py`: the key line above, which this work made
    untrue. Fixed, then passed (13 passed).
- Before commit: `test_unfenced.py` with the touched and nearby files: 355 passed in
  50.2 s.
- Five times under `-n 2` (`test_page_gather_work.py`, `test_queue_file.py`,
  `test_page_gather.py`, `test_session_work.py`, `test_need_reads.py`): 85 passed each
  time, in 36.4, 34.3, 33.7, 32.6 and 33.5 s.
- `uv run --locked moxi-dev check --static`: exit 0.
- `uv run --locked moxi-dev check --only lint`: exit 1, only from the known deptry
  finding `packages/moxi-dev/tests/test_kit.py:960:12: DEP001 '_wmi'`. Rounds lint is
  clean.

## Measurement (script outside the repo)

- Scripts: `/opt/work/genkit.py`, `/opt/work/measure.py`, `/opt/work/runall.sh`,
  `/opt/work/kitenv.sh`. `kitenv.sh` sets `HOME`, `MOXI_HOME` and every `XDG_*` inside
  the kit's temp folder.
- Kit: 200 open and 300 closed rounds over three projects. Rounds with i%97==5 have 3000
  events, i%11==0 have 400, the others 30. Each project log has about 100 events. One
  round's log is unreadable. The queue file is about 17 MB, with 1800 large `run`
  events and 5 refused notices.
- Modes:
  - first gather;
  - after one changed log (an event appended to one busy round);
  - a minute pass (clock moved by `GIT_PASS_S`).
- Each mode runs three times. CPU is the process's own, plus children (git) separately.
  Log reads count `read_bytes` of `.jsonl` files during the measured call.

| mode | start wall s | start CPU s | mine wall s | mine CPU s | git CPU s (mine) | round-log reads start → mine | project-log reads start → mine |
|---|---|---|---|---|---|---|---|
| first | 29.75 / 32.81 / 29.27 | 28.26 / 31.50 / 27.92 | 6.43 / 6.41 / 6.02 | 6.92 / 6.93 / 6.54 | 1.60 / 1.58 / 1.54 | 3222 → 1540 | 521 → 6 |
| changed | 26.03 / 25.25 / 22.65 | 25.94 / 25.19 / 22.62 | 0.72 / 0.75 / 0.76 | 0.70 / 0.72 / 0.73 | 0.02 | 1619 → 520 | 10 → 4 |
| minute | 26.62 / 35.83 / 35.76 | 25.31 / 34.47 / 34.17 | 3.76 / 3.91 / 4.16 | 4.25 / 4.46 / 4.72 | 1.32 / 1.40 / 1.52 | 1971 → 658 | 152 → 6 |

- First gather CPU: mean 6.80 s against 29.23 s at the start, **0.23×** (aim was ≤ 1/3).
  With git's children (about 1.4 s at the start, 1.57 s mine) it is 0.27×.
- The 1540 round-log reads at mine are:
  - 513 index summaries;
  - 512 folds;
  - 513 reads of the token's statuses, which run before the gather and outside the block
    (`Board.current`/`Token`, not in the files I may change);
  - 2 others.
- Boards: all nine boards at mine (3 modes × 3) are byte-identical to the start's for
  the same mode (`cmp`, board minus `read_at`).

Ten costliest functions of the first gather at mine (cProfile, `AT_MOST=1`, own time;
11.8 s under the profiler):

```
1.269  select.poll                 (waiting on 866 git processes)
0.775  dict.get                    (4.8 M calls)
0.390  json.decoder.raw_decode     (65930)
0.364  json.decoder.decode
0.298  _posixsubprocess.fork_exec  (866)
0.273  isinstance                  (1.9 M)
0.269  subprocess._execute_child
0.248  sqlite3.Connection.execute  (8082)
0.233  abc.__instancecheck__
0.223  os.fsencode                 (354 k)
```

By cumulative time inside rounds:
- `_make` 8.8 s (512 parts);
- `checking.seen_of` 4.6 s, of which git reads 3.7 s (866 processes);
- `board.part` 2.5 s.

## Repeated reads and walks removed, where, and what each gave

| repeat | where | what it gave (big kit, first gather) |
|---|---|---|
| `board.tenth_act` over every part for each closed round | `pagehandlers._strip_closed` | 117 of 131 s profiled at the start; now one sorted list |
| `builds._builds` recomputed (one-entry global cache lost between rounds) | `builds.builds` | 109694 recomputes at the start; now one per state history |
| a round's log read and folded per reader (show, tracing, closed?, needs) | `needs.round_state` and its callers | round-log reads 3222 → 1540 |
| project log read and folded per round | `needs.project_state` in `showing.show` | project-log reads 521 → 6 |
| index summary read per caller | `index._kept` / `needs.kept_summary` | one per log per gather; the index connection is opened lazily |
| `build_of`, `finished`, timing's events by type, switches' fold: a walk per question | `walks.kept` | one pass each per state |
| step worked out for the board's listing, never used | `listing.rounds(read_step=False)` | no step work in the board's two listings |
| project home resolved per open round (`folders.home` reads the projects registry) | `needs.home` in `showing.show`, `checking.seen_of` | 858 → 6 `folders.home` calls; about 1.8 s profiled |
| missing project log stamped as unreadable, read again | `needs._stamp` (`_ABSENT`) | osprey's project summary read once |
| git reads of open builds one after another | `at_once.each` in `_gather_all` | up to 8 at once; wall time 29.8 → 6.4 s |
| module shows one after another | `switches.read_shows` | up to 8 at once |
| the 17 MB queue's `run` events parsed and kept whole, notices read whole once more | `queue_file` short form, `_members`/`_notices` | one short read per repo per gather |

## What each kept answer is tied to, and when it goes

- `walks.kept` answers are tied to the `State` object (its id) and its `history`: the
  same list, the same length. They go with the state, or when the history changes (a
  new list or a new length).
- Block reads (`_Block.needed`, `.folds`, `.summaries`, homes) are tied to the file's
  stamp taken before the read (size, mtime_ns, inode, or "absent"). They are cleared
  when the outermost `reading()` ends, also by an exception.
- Queue short form: kept while `queue_file.kept(repo, short=True)` is open. That is
  while the board holds the file for a repo with an open build, as the whole form was
  kept before. It goes on `Board.close` or when the repo needs it no more.
- Module shows: inside `one_show_per_module` only.

## Every reader of a `run` event the board reaches, with the fields it uses

- `queue_file.fold`: `event`, `head`, `batch` (a run with `head` and no `batch` goes to
  `head_runs`; otherwise to its batch's `run`/`runs`), `kind`, `runs`.
- `Queue.queued()` (`_members`): members and batches only, no run fields.
- `telling.unresolved` and `source_line`: `told` events, and each event's place in
  `events` (the line).

None of them reads `workflows`, `waiting`, `before_jobs` or `argv`. Every other reader
(the lander, `queue_view`, `moxi rounds queue`) reads the whole form.

## Decisions

- Minor: "read once" is counted per kind of read. An open round's log is read once for
  its index summary and once for its fold, as two different readers. Forecloses nothing.
- Minor: git reads go eight at a time at the level of making parts (`_make` →
  `seen_of`'s git reads), not inside `open_builds.read`, which is not in the allowed
  files. The open builds are still read once a gather, as before.
- Minor: the short form also leaves out `check.argv` inside a run (a command line).
- Minor: notices for a queue repo with no open build read its short form once, unkept.
  That keeps "no queue file held open for a repo that needs none".
- Minor: `_log_once` is per exception class, as before, so a broken queue logs once
  across boards in one process.
- Minor: `needs.home` is a new public name, used from `showing` and `checking`.
- Minor: the block's tables are cleared at its end even if a copied context still
  points at the block. A thread's context copy can outlive the gather.
- Minor: in the board test, `switches._fold` is compared through `switches._folded`,
  the old body under a new name, not a copy in the test. The other old functions are
  copies kept in the test.

## Choices

- `pagehandlers` module docstring: left unchanged. Another piece of work is changing it.
- `tests/test_queue_file.py` did not exist. Created new.
- Token status reads (513) are outside the gather and outside the allowed functions, so
  they are unchanged.
- A hold of 0.2 s per git call in the concurrency test lets threads pile up. The
  assertions count calls and simultaneity, never seconds.

## Deploy

Nothing to deploy beyond the package. No new setting, dependency, process pool or
command. A running page server picks it up at its next start.

## What the lead should know

- `tests/test_rule.py` (68 tests) is red at the start commit: `unrecognized arguments:
  Q1`.
- Point 4: concurrency is at the parts level. A further step would put `open_builds.read`
  itself through `at_once`.
- The token's status reads before the gather (one per round) are now the largest
  remaining repeated file read.

## Scan

- `moxi publishing scan --ci --rev HEAD --from 418dc17c… .` on the build commit
  `a91f74329c19c1e44ed7c989279017d527f57833`: **exit 0**, nothing reported.
- I also read my own diff (`git diff 418dc17c..HEAD`) for home paths, machine name,
  user name, tokens and keys: none.
- The scan runs again on the report commit before the push. Its exit code is in the
  session's final message.
