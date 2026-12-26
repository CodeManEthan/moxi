effort: high

# Cloud report: reads that cost what runs, and the judge's commit notice

Start commit: `04c44d2536e11a38473d57e30d49f522670e3082` (Merge branch 'rename-session',
2026-12-26). The start commit did none of this work, so every point was built. No point was
left as the code had it. No change was needed outside packages/launcher, and no interface
or schema number moved.

Build commit: `c7309a3e634788008c7e4fe1781577b569c5869e` on `claude/cloud-lf-running-read`.

## What was built, file by file

- `store.py`: `Candidate`, a named tuple of `request_id`, `pid`, `pid_started`,
  `endpoint`, `identity`, `scope` and `child_of`. `candidates(conn)` reads those columns
  with the same WHERE and order that `running` used. `rows_of(conn, ids)` reads whole rows
  in the order asked, each id once, `IDS_PER_READ` (500) ids per statement, and leaves out
  an id that has no row. `newest_session_ids(conn, ids)` reads the newest session id of
  each launch in one statement per 500 ids. `read_together(conn)` runs one read
  transaction (`BEGIN`, then `COMMIT`, or `ROLLBACK` on an exception), and joins a
  transaction that is already open. `running` is removed: nothing in the source read it.
- `live.py`: `alive` takes a whole row or a `Candidate` (`Looked`); what it decides is
  unchanged. `alive_now()` reads `psutil.pids()` once and returns a check. A pid missing
  from that list is not alive and is not asked about. A row with no pid goes to `alive`
  by its endpoint. If `psutil.pids()` raises, each row is asked as `alive` asks.
  `looked(conn, *, live_only, limit)` runs the narrow read, then the pids read, then the
  look at each process (stopping at `limit`), then the whole rows and session ids, all in
  one `read_together`. `live(conn)` is `looked`'s rows. The module docstring is updated.
- `api.py`: `running` is now `live.looked` followed by `_running_of(pairs)`, which builds
  the `Running` values from given rows. `_RUNNING_LIMIT = 200` is the unchanged default.
  The signature, values and errors are unchanged. Its docstring and the module docstring
  say what the read costs.
- `agent_names.py`: `running_identities` uses the narrow read and `alive_now` and reads no
  row whole.
- `firing.py`: `orphaned_children` runs the narrow read, keeps only the launches that have
  a `child_of`, checks them with `alive_now`, resolves each parent, and reads the whole
  rows of the live orphans with `rows_of`. All of it runs in one read transaction.
- `joiner.py`: `take` reads `live.looked` once and builds each `Launch` from those rows.
  It no longer calls `store.get` per row. `newest_session_id` is set to None, as
  `store.get` gave it.
- `pagehandlers.py`:
  - `_LiveRows` holds a lock, a number and the last answer, which is rows or an
    exception. `_Feed.on_changed` calls `advance` before it starts the gathers. The first
    `rows` call at a number reads `live` under the lock, and the other gather waits and
    gets the same answer.
  - `_published` calls `drop_failed` and then uses what is kept, without raising the
    number.
  - `gather_sessions(live_rows=None)`, `gather_running(joined=None, live_rows=None)` and
    `live_states(conn, rows=None)` accept the kept rows.
  - The feed's snapshots call `_Feed.sessions` and `_Feed.running_topic`, which read
    through the keeper. `_Feed.running`, used by `/api/running`, reads anew.
  - The docstrings (module, `_Feed`, the gathers) are updated.
- `queue_store.py`: `OPEN` lists the states that are not ended. `last_ended(conn, limit)`
  orders by `COALESCE(ended_at, '') DESC, seq`, which is the order of the old sort. Both
  are added to the sorted `__all__`.
- `tick.py`: `listing` reads `queue_store.jobs(conn, OPEN)` and
  `queue_store.last_ended(conn, LIST_ENDED)`. `CHECKING_ROLES = ("check", "judge")` is used
  for the brief's rounds line, and `CHECKING_STEP_ROLES` gains `judge`. `_checks`, its
  docstring and the notice's comment are updated.
- `README.md`: interface 2's paragraph says what `running()` reads, and the commits
  paragraph names judge.
- `CHANGELOG.md`: two bullets under Unreleased, one for the reads and one for the judge's
  notice.

Every use of `jobs` in `listing` skips ended jobs, so none needed a narrow read:

- The count per entry keeps only `launching` and `running` jobs.
- `_listed_levels` keeps waiting, held and continuing jobs.
- `share.read` drops ended jobs (`not job.ended`).
- `queue_store.positions` goes through `walk_order`, which keeps `PICKABLE` jobs.
- `shared_order` is given the filtered waiting and held jobs.
- The held-screen loop runs over the ten ended jobs shown, as before.

The text and data of `queue list` were compared with the start commit's for a store of 200
ended jobs, a three-way tie and a two-way tie included, plus open jobs. The start code ran
from a worktree of the start commit. Both gave the same 8,493 bytes of JSON (lines and
data).

## Tests added, and what each proves (* = red at the start commit, checked by running them against the start commit's source)

- test_alive.py:
  - `test_live_gives_what_a_read_of_every_whole_row_gives`: `live.live` equals an
    old-style read of every whole row. The launches are live, ended, failed, reused-pid,
    endpoint-only, endpoint-gone, unreadable-endpoint, null `pid_started`, no-process, and
    one with a learned session id. The order is written out.
  - * `test_live_reads_whole_only_the_rows_of_the_live_launches`: with 50 ended launches
    and 2 live ones, `store._row` makes 2 rows, and one statement names `values_json`.
  - * `test_no_ended_launch_whose_pid_the_system_lacks_is_asked_about`: of 50 ended pids,
    `moxi.proc` is asked about none. With `psutil.pids` raising, the answer is the same and
    every pid is asked about.
  - * `test_alive_now_reads_the_pids_once`.
  - * `test_a_launch_pruned_failed_or_gone_before_its_row_is_read_is_left_out`: a pruned
    launch, a failed launch, and a launch whose row is gone between the reads are all left
    out, and nothing raises. `rows_of` gives each id once, in the order asked.
  - * `test_a_write_between_the_reads_changes_nothing_they_give`: another connection fails
    a launch between the narrow read and the whole read. That read still gives the
    launch, and the next read leaves it out.
- test_running.py:
  - `test_the_values_are_those_a_read_of_every_whole_row_makes[6 cases]`: `api.running`
    equals the old algorithm, written out in the test, with live_only True and False and
    limit 200, 2, 3 and 0.
  - * `test_only_the_rows_of_the_launches_given_are_read_whole`: 50 ended and 2 live
    launches give 2 rows. `live_only=False, limit=5` gives 5.
  - `test_with_live_only_the_look_stops_at_the_limit`: with 4 live launches and limit 2,
    2 processes are asked about.
- * test_agent_names.py `test_the_names_held_now_are_read_with_no_row_read_whole`: 50
  ended and 2 live launches; no row is made, and the names and scopes are right.
- * test_child_firing.py `test_only_the_live_orphans_rows_are_read_whole`: 50 ended
  children, a live orphan, a live child of a gone parent and a live non-child. Only the
  orphans and the parent that `resolve` finds are read whole.
- test_page_running.py:
  - * `test_one_rebuild_reads_the_live_launches_once_for_both_topics`: one narrow read
    for `sessions` and `running`. `_published` reads nothing new. The next `on_changed`
    reads anew and shows the new launch.
  - * `test_a_read_that_raises_is_each_topics_error_and_the_next_reads_again`: both
    topics carry today's error entry, and the next rebuild works.
  - `test_the_route_reads_anew_and_shows_a_launch_just_started`: the poller is held still,
    and `/api/running` shows a launch made after the feed's last rebuild.
- test_queue.py:
  - * `test_the_listing_reads_the_open_jobs_and_the_last_ended_alone`: with 200 ended
    jobs, job values are made for the 3 open jobs and the 10 shown alone. The ended order
    is written out, with a tie (e150 before e199). The lines and data are checked.
  - * `test_the_last_ended_are_those_a_sort_of_every_job_gives`: `last_ended` and
    `jobs(OPEN)` equal the old sort and filter.
- * test_queue_store.py `test_the_last_ended_are_newest_first_and_a_tie_in_the_order_added`.
- test_queue_marks.py:
  - * `test_a_judge_is_told_only_a_commit_it_was_not_to_make[4 cases]`: a judge named by
    its brief's line or by its round step, with 0 or 1 commits. No notice for none;
    "where none is expected" for one.
  - * The `judge` case added to `test_a_brief_with_no_fixed_line_is_read_by_its_round_steps_role`.

Run against the start commit's source, 18 of the added tests fail, which is every starred
test above. The equivalence tests pass at both commits.

## Tests whose claim or stand-in changed

- test_page_running.py `test_reading_the_round_step_and_mark_makes_no_more_queries`: 4
  statements become 3: one narrow read, one read of the whole rows and one of the session
  ids. The reason is in the comment beside it. The count doesn't depend on how many
  launches, ended or not, the log holds.
- test_command_queue.py, the line that read `store.running`: it now reads
  `store.candidates`, with the harness looked up by id through `store.get`. It proves the
  same thing: no command row is among them.
- test_alive.py `test_the_page_handlers_offer_the_two_functions_of_the_live_module`: the
  pinned `live.__all__` gains `Looked`, `alive_now` and `looked`.
- test_agent_names.py `test_fallback_reads_live_launches_from_store` and
  test_page_agent_names.py `test_agent_names_falls_back_to_launcher_running_launches_when_comms_down`:
  both fake `live.alive` for made-up pids. They now also fake `psutil.pids` to list those
  pids, so each pid is still asked about.
- test_page_running.py `test_a_call_of_the_route_starts_the_feed` and test_page_state.py
  `test_the_poller_outlives_a_gather_and_a_version_read_that_raise`: their stand-ins for
  `gather_running` and `gather_sessions` accept the new `live_rows` argument.

No test was removed, loosened or skipped.

## Suites run

All runs were from packages/launcher with `uv run --locked --all-packages pytest -q -n 4`,
as an unprivileged user with umask 022 and UV_PYTHON=3.12.

- Files: every test file that `git grep -l` finds for `running(`, `live.live`,
  `orphaned_children`, `running_identities`, `listing`, `gather_`, `_Feed` or `_checks`
  (57 files, the two browser files left out), plus test_doctor.py, test_live.py,
  test_names.py, test_page_agent_names.py and test_queue_store.py. That is 62 files, run
  in 11 parts of up to 6 files.
- Final run, all 11 parts green:

| Part | Passed | Skipped | Time (s) |
|---:|---:|---:|---:|
| 1 | 502 | 1 | 8 |
| 2 | 455 | 6 | 44 |
| 3 | 467 | 0 | 23 |
| 4 | 194 | 0 | 16 |
| 5 | 189 | 0 | 12 |
| 6 | 763 | 0 | 21 |
| 7 | 947 | 0 | 51 (1 warning) |
| 8 | 241 | 0 | 21 |
| 9 | 600 | 1 | 42 |
| 10 | 404 | 0 | 16 |
| 11 | 33 | 0 | 4 |
| **Total** | **4,795** | **8** | **258** |

  There were 0 failures. test_live.py is marked `live`, and a plain run deselects it.
- The browser files that grep found (test_browser_project_facts.py, test_browser_tools.py)
  were not run, as the brief allows.
- One failure in an earlier run: test_launch.py
  `test_a_terminal_launch_records_the_process_that_runs_claude` timed out on a 30 s wait.
  That run overlapped a `chown -R` of the checkout, which made uv rebuild all 28
  workspace packages under the running tests. The file passed alone right after, and in
  the final run. I count it as the sandbox's, not a code failure.
- The tests that wait on the event loop or a timer
  (`test_one_rebuild_reads_the_live_launches_once_for_both_topics`,
  `test_a_read_that_raises_is_each_topics_error_and_the_next_reads_again`,
  `test_the_route_reads_anew_and_shows_a_launch_just_started`) were run five times under
  `-n 2`. All five runs had 3 passed, in 1.46 s, 2.65 s, 1.67 s, 1.74 s and 1.75 s.

## Static checks

- `uv run --locked moxi-dev check --static` exits 0 (refs, names, ruff, pronouns,
  machine, times, reads and starts pass). Its first run found one MX3 name in my test
  (`other`, now `other_conn`).
- `uv run --locked moxi-dev check --only lint` exits 1. Its one finding is the known
  deptry `_wmi` finding in packages/moxi-dev/tests/test_kit.py, which is not mine. The
  launcher's lint, the import contracts and deptry for every other package pass.

## Measurement

The script lives outside the repo. Its environment sets HOME, MOXI_HOME,
MOXI_ANCHOR_HOME and the XDG roots to a throwaway folder.

- The store has 16,000 ended launches and 10 live ones; the live ones carry the timing
  process's own pid and start time. The wide columns (values, command line, environment,
  brief) total 320.8 MB, about 20 KB a row, and the file is 330 MB.
- Each run is a process of its own that times one `api.running()` call and reads
  `resource.getrusage(...).ru_maxrss`. I took 5 runs before and 5 after.

| | Runs (s) | Median time | Peak memory (MiB) | Median peak |
|---|---|---:|---|---:|
| Before (start commit) | 0.833, 0.843, 0.823, 0.798, 0.792 | **0.823 s** | 384.8, 384.9, 384.8, 384.9, 385.0 | **384.9 MiB** |
| After | 2.488 (cold page cache), 0.136, 0.124, 0.124, 0.129 | **0.129 s** | 38.4, 38.7, 38.5, 38.5, 38.4 | **38.5 MiB** |

- A rerun of "before" from a worktree of the start commit agreed: median 0.857 s and
  385 MiB.
- Python and the launcher's imports alone peak at 30.4 MiB. So the read itself takes
  about 8 MiB now, against about 354 MiB before.
- Breakdown after the change: the narrow read alone takes 0.113–0.118 s for 16,010
  candidates, and `psutil.pids()` takes 0.008 s.
- The narrow read still grows with the log: it is a full scan of a 330 MB file. `pid`,
  `pid_started` and `endpoint` come after the wide columns in each row, so SQLite walks
  each row's overflow pages to reach them. Making it cost only what runs would need an
  index or a change to the schema. I built no index, as the brief says.
- The whole measurement took well under two minutes.

## Choices

- Minor: the new unit tests for `live` are in test_alive.py, the file that already tests
  `live.alive` and `live.live`. test_live.py holds the real-harness tests, which are
  marked `live` and deselected by a plain run.
- Minor: `store.running` is removed, since no source used it.
- Minor: the feed's one read uses `store.reading()`, which is what `api.running` uses (it
  raises `Busy` after 1 s). Before, the `sessions` topic opened `store.connect` with its
  5 s wait. On a log locked for between 1 and 5 seconds (a schema step, say), the
  `sessions` topic now shows its error entry for that rebuild instead of waiting. It
  forecloses nothing.
- Minor: when a read fails, the exception is given to each gather at that number. A join
  pass's rebuild (`_published`) drops a failed read so that it reads anew. If a join pass
  ends between the two gathers of a rebuild whose read failed, the second gather reads
  again rather than taking the error.
- Minor: the helpers `api.running` uses are private (`api._running_of`,
  `api._RUNNING_LIMIT`), so api's interface set is unchanged. The new public names are in
  store (`Candidate`, `candidates`, `rows_of`, `newest_session_ids`, `read_together`,
  `IDS_PER_READ`), live (`Looked`, `alive_now`, `looked`) and queue_store (`OPEN`,
  `last_ended`). The pinned `live.__all__` test is updated.
- Minor: `joiner.take` gives rows with `newest_session_id` None, as `store.get` did. The
  `Running` value still carries the newest session id.
- Minor: `orphaned_children` still reads each live child's parent whole through
  `store.resolve`, as before. Only the children's reads are narrow.
- Minor: the brief's rounds line counts `check` and `judge` (`CHECKING_ROLES`). rounds'
  own `BRIEF_ROLES` (pinned in test_queue_marks.py) is left alone, since it is outside
  packages/launcher.

## Files

There are 22 files, against the brief's guess of about 16:

- 9 source files, all of them named in the brief.
- README.md and CHANGELOG.md.
- 11 test files. Among them are test_child_firing.py, which is where `orphaned_children`
  is tested, and test_page_state.py and test_page_agent_names.py, whose stand-ins had to
  follow.

README.md is the one file the brief didn't foresee: it describes interface 2's
`running()` and the commit notice's roles.

## Scan

- `uv run --locked moxi publishing scan --ci --rev HEAD --from 04c44d2536e11a38473d57e30d49f522670e3082 .`
  exits 0 with no output, over the build commit and again over both commits.
- I also read my own diff for home paths, user or machine names, tokens and keys, and
  found none.

## Deploy steps for the lead

None: no config, setting or store migration. The schema number is unchanged.

## For a later change

- The narrow read is still a full table scan (0.115 s on 16,000 launches; see
  Measurement). An index, or the process columns moved ahead of the wide ones, would need
  a schema change.
- The feed goes on gathering after the last page has closed.
- `listing` runs `rotation.check_entry` for each entry, which starts git.
- `orphaned_children` reads the parent of each live child whole (`store.resolve`). A
  narrow resolve would need only the parent's `endpoint`.
- `store.launch_of_process` reads `store.get` for each candidate in its loop.

## Owed (open)

- The changed test files on Windows and macOS.
- The page server's memory on a real log.

## Before the local checks

- The build commit's last line is `[skip ci]`, and it has a `Co-Authored-By` line and no
  session line.
- The known deptry `_wmi` finding in moxi-dev makes `check --only lint` exit 1, here and
  at the start commit.
