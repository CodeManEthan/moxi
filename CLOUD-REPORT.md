# Report: the Stop hold for a build job's run (packages/launcher)

Timing first: the hold's whole time in a fresh process, imports included, on a Claude
record of 25 MB (12,001 requests) whose notice had not fired, was 0.90 to 1.25 s over
five runs (0.908, 0.939, 0.909, 1.250, 0.927 s). That is under 1.5 s. The same setup with
every request under the mark (no hold) gave 0.90 to 1.08 s.

## Start commit

`b1dcc6de8fe9e10c1d3bb6512f28cd26e8759555`. None of this stage was in it: there was no
`is_build_job`, no `stop` row and no `hold`.

## What was built, file by file

- `src/moxi_launcher/round_step.py`: `is_build_job`, right after `brief_round`, byte for
  byte as given, with two blank lines before and after. In `__all__` the line
  `"from_json", "job_model", "no_tier_model", "place_typed", "refuse_place",` became
  `"from_json", "is_build_job",` and `"job_model", "no_tier_model", "place_typed",
  "refuse_place",` at the same indent. Nothing else changed. The text passed every check
  as written.
- `src/moxi_launcher/listeners.py`: in `LISTENERS`, one new row on its own line right
  after the `listen_handoff:answer` row:
  `(("stop",), "moxi_launcher.listen_handoff:hold"),`. The docstring's list of rows has
  one new sentence about the hold. The module still imports only the standard library.
- `src/moxi_launcher/listen_handoff.py`: `HOLD_TEXT`, `hold(event)` and three private
  helpers (`_held_run`, `_past_mark`, `_same_file`). The docstring now covers both parts.
  `__all__` gains `HOLD_TEXT` and `hold`. The order of checks:
  1. The event is `stop` and the environment carries `MOXI_LAUNCHER_REQUEST`. When either
     is missing it returns None without loading or opening anything.
  2. It loads usage at interface 11 (`catalog.STOP_ROOT_USAGE_INTERFACE`); missing or too
     old gives None. Then it reads the way out and the hand-off file through usage's
     `STOP_WAY_OUT_ENV`, `STOP_HANDOFF_ENV` and `QUEUE_STOP_WAY_OUT`.
  3. It opens the store (`listeners.open_store`) and finds the job with
     `queue_store.of_request`. The job must not be `keep_open`, must pass
     `round_step.is_build_job`, and must have its own run (the entry with this request id)
     with `marks`. The stamped file must be `tick.handoff_path(job, run)`.
  4. `tick.handoff_result(job, run).state` must be None.
  5. `listeners.claim`. It then gets the record path through `listen_ready.recorded_path`,
     and the store is closed in `finally`.
  6. The mark: `tick.marks_fired(row, {})` (usage's `fired_purposes` under the launch
     row's environment, counted only between the row's start and now). If nothing fired,
     it calls usage's `stop_state(session_id, harness=row.harness, stamps=<event env>,
     record_path=<recorded path>, env=<event env>, session_roots=api.session_roots(row))`
     and holds only when `.past_mark` is True.
- `tests/test_listeners.py`: the registration test now has the new row. The imports gain
  `queue_store`, `round_step` and `tick`. Two new sections are at the end: "the hold at a
  build job's Stop" (fake usage, plus usage's own readers) and "what a build job is".
- `README.md`, "The run queue": one paragraph right after the paragraph that begins "A
  marked run's first turn says".
- `CHANGELOG.md`: one bullet, first under `## Unreleased`.

No other file and no other package changed. There are no settings, interfaces, store
steps or environment variables.

## Tests added (tests/test_listeners.py) and what each proves

- `test_the_registration_names_its_rows_in_answer_order` (changed): the new row is in its
  place and names a callable.
- `test_a_build_jobs_marked_run_past_its_mark_with_no_hand_off_is_held[build|fix]`: the
  run is held, and the text names its own absolute file.
- `test_a_hand_off_whose_first_line_names_no_state_is_held[...]`: held with an empty file,
  a first line of prose (with `state: done` on line 2), `state:`, `state: finished` and
  `status: done`.
- `test_a_hand_off_whose_first_line_names_a_state_is_not_held[...]`: not held for
  `state: left`, `state: done`, `state: blocked: why`, a bare `state: blocked`, a file with
  a byte-order mark, or CRLF lines. Usage's readers are never called.
- `test_a_notice_that_fired_is_the_mark_and_the_record_is_not_read`: a fired notice
  holds, and only `fired_purposes` is called (no `stop_state`).
- `test_a_run_under_its_mark_is_not_held`: no notice, and `past_mark` false, gives no hold
  after both readers are called.
- `test_the_record_a_ready_kept_is_the_one_read`: `stop_state` gets the record path that
  a `ready` recorded.
- `test_a_session_without_the_launchers_stamp_loads_nothing`: usage is never loaded.
- `test_a_run_without_the_queues_way_out_or_its_file_is_not_held[...]`.
- `test_a_launch_that_is_no_queue_jobs_is_not_held`.
- `test_a_job_of_another_role_is_not_held[check|merge|plan|review]`.
- `test_a_build_job_without_a_hand_in_root_of_its_own_is_not_held`.
- `test_a_round_job_with_the_tick_stamped_round_dir_and_no_hand_in_root_row_is_not_held`:
  the environment carries `MOXI_USAGE_STOP_ROOT` and the job has no `hand_in_root`.
- `test_a_run_whose_marks_were_missing_is_not_held` (`marks_missing`).
- `test_a_kept_open_slot_run_is_not_held_and_a_slot_run_is`.
- `test_a_session_started_from_inside_the_run_gets_nothing`: another endpoint carrying
  the run's stamps gets None, under either session id.
- `test_a_later_run_reads_its_own_file_and_its_own_marks`, and
  `test_a_later_run_without_marks_is_not_held_for_the_first_runs`.
- `test_without_usage_or_its_stop_hand_in_nothing_is_held[missing|too-old]`, and
  `test_with_no_launch_log_nothing_is_held`. Neither raises.
- `test_another_event_is_not_held`.
- With usage's own readers (`stop_state`, `fired_purposes`, the latch, and records built
  with sessions' testing `ClaudeTranscript`):
  - `test_a_fired_notice_alone_is_past_the_mark`;
  - `test_a_notice_that_fired_before_the_launch_is_not_counted`;
  - `test_a_queue_stops_latch_alone_is_past_the_mark`;
  - `test_a_request_at_the_mark_in_the_record_alone_is_past_it`, which also shows that a
    record with every request under the mark gives no hold;
  - `test_a_record_that_cannot_be_found_holds_nothing`.
- `test_turns_asks_the_row_and_gets_the_text_at_a_stop`: turns' own `listeners.ask`, with
  a real `Listener` row built from `LISTENERS` and a `SessionEvent("stop", ...)`, returns
  the text. It is skipped when turns is not installed. Here it ran.
- `test_a_build_or_fix_job_with_its_own_hand_in_root_is_a_build_job[build|fix]`, and
  `test_any_other_job_is_no_build_job[...]`: check, merge, plan, review, no fixed line, no
  `hand_in_root`, and a command job.

## Suites run (Python 3.12, as an ordinary user, umask 022)

| Run | Result | Wall time |
|---|---|---|
| `tests/test_listeners.py` | 142 passed | 3.4 s |
| handoffs, round_step, queue*, queue_store, command_queue, queued_check, live_queue_wrap, keep_sorted | 482 passed | 19 s |
| Whole launcher suite (`pytest -n 4`, default marks) | 10540 passed, 2 skipped, 0 failed | 248 s |
| Launcher browser tests (`pytest -n 4 -m browser`) | 320 passed | 660 s |

The browser tests need a symlinked folder for Playwright's wanted build (1248 pointing at
the installed 1243), given as `PLAYWRIGHT_BROWSERS_PATH`.

Five runs under `-n 2` of the new tests (81 selected each time): 81 passed in 3.49, 2.80,
13.05, 2.67 and 2.71 s. None of these tests waits on a process or a clock.

The static check (`uv run --locked moxi-dev check --static` from the repo root) exits 0.
Its first run found two problems in my test file, both fixed:
- tags refused a brief's round name written as a literal, so the name is now a variable
  in the f-string, as `test_queue_marks.fix_brief` does it;
- names (MX3) refused "folder" in a test name, so the test is now
  `test_a_round_job_with_the_tick_stamped_round_dir_and_no_hand_in_root_row_is_not_held`.
  This differs from the name the design gave ("round folder").

The lint check (`moxi-dev check --only lint`) fails only on moxi-dev's known `_wmi` DEP001
finding in `packages/moxi-dev/tests/test_kit.py`. Its first run also found
`tests.test_listeners` importing `moxi_turns` and `moxi_usage` directly, which breaks the
contract that "an optional module is reached only through moxi.modules.load". Those
imports now go through `pytest.importorskip`, and launcher lint passes.

## The scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from b1dcc6de8fe9e10c1d3bb6512f28cd26e8759555 .`
exits 0. An earlier run over the first draft of this report exited 3, with one
`round-pointer` hit on a line of this report that quoted a brief's round tag. That line was
reworded and the scan run again over the final commits. My own read of the diff found no
home path, machine name, user name, token or key.

## Decisions (the readings given, checked against the code)

1. **A first line is read as `tick.handoff_result` reads it.** That makes `state: blocked`
   with no reason a state, so it is not held. This matches the code. Minor.
2. **A notice or queue stop that fired counts as passed without reading the record.** This
   uses `tick.marks_fired`, so the window (launch start to now) is the settle's own. Minor.
3. **A slot run is held and a `--keep-open` job is not.** `settings["keep_open"]` is True
   exactly when the job was added with `--keep-open` (`queue.py` 372). Minor.
4. **A later turn's Stop may be held again.** The hold keeps no state, and turns ignores
   only the second try of the same Stop. Minor.
5. **A run with background work is held too.** The event does not say whether a run has
   any. Minor.
6. **Nothing is recorded in the launch log when a Stop is held.** The hold only reads,
   apart from the claim's own write. Minor.
7. **The same on every harness.** Nothing in the hold names a harness. `api.session_roots`
   gives roots for Claude only, so on Codex `stop_state` finds a record by id where it
   knows how, else the hold falls back to a fired mark alone. Minor.

Decisions of my own:

8. **The stamped hand-off file must be the run's own.** The hold reads the file through
   `tick.handoff_result(job, run)`, which works out the path from the process
   environment's state folder. It names the stamped `MOXI_USAGE_STOP_HANDOFF` path. When
   the two differ (a store other than the session's), it holds nothing rather than name a
   file the settle won't read. This only narrows when a Stop is held, which is the safe
   side. Minor; it forecloses nothing.
9. **`stop_state`'s `env` is the event's environment**, the same as its `stamps`. The
   design named only `stamps`. `fired_purposes` keeps the launch row's environment, as
   the tick reads it. Minor.
10. **usage's names need usage loaded.** The design asks that usage not be loaded "where
    the environment alone answers", and also that the stamp names come from usage's API.
    usage is therefore loaded (its API module, no record) only after the launcher's stamp
    is found. Sessions without that stamp load nothing. Minor.
11. **The session id** is the event's, else the launch row's. Minor.

## Where the design and the code differed

- The test name with "round folder" breaks the names rule MX3 and was renamed (above).
- The design says "a fired notice ... at or after the launch row's start". `marks_fired`
  also requires it to be at or before the run's end, and at a Stop the end is now. A
  test's notice therefore uses the current time, not a time in the future.
- Otherwise the code matched the brief: the line numbers held to within a few lines,
  turns' `on_stop` behaves as described, and the event's `record_path` is None at a Stop,
  so the record path comes from `listen_ready.recorded_path`.

## Deploy steps

None: no settings, no store migration and no new requirement.

## Owed by the lead

- Windows and macOS: `packages/launcher/tests/test_listeners.py` (the only test file
  changed). The new tests build paths with `pathlib` and compare through `tick.handoff_path`.
  The CRLF case writes with `newline="\r\n"`. Nothing in them depends on Linux.
- A live queued build run on Claude, and one on Codex under turns' host, that passes its
  1x mark and stops without a hand-off: it should be held once, then the file is written
  and the job settles from it.

## Before the local checks

- The `__all__` and `is_build_job` text in `round_step.py` is byte for byte as given, so
  it should merge cleanly with the other build of this round.
- The README paragraph and the CHANGELOG bullet are the only lines added there. They sit
  at the named places.
