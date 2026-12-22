# Cloud report: a stopped build run ended once it makes no hand-in progress

Start commit: `b1dcc6de8fe9e10c1d3bb6512f28cd26e8759555` (it was present after the
`ci/*` and `claude/*` fetch). Branch: `claude/cloud-bpu-b12-queue-stop-end`. Build
commit: one, package `packages/launcher` only. None of this stage was in the start
commit; everything below is new.

## What was built, file by file

- `round_step.py`: `is_build_job`, byte for byte as given, right after `brief_round`,
  and the `__all__` line split into the two lines given. Nothing else.
- `wrapup.py`: `CONTEXT_POLL_S = 60.0` beside `SWITCH_POLL_S`; `Watch` gains `usage=`
  and `records=` (stand-ins for usage at interface 11 and sessions), judges once in
  `__init__` whether its job is a build job (and not a `--keep-open` slot run), and
  then holds a `StopClock`. `Watch.__call__` polls it in its own try; `Watch.stop_due()`
  and `Watch.in_hand_in()` are what the waiters ask. `StopClock` reads the latch
  (`tick.marks_fired` for a marked run; usage's `stop_state` and the record's
  compaction markers for a run that records `tick.OUTSIDE_MARKS`), then usage's
  `hand_in` under `api.launch_env(row)` and the session roots (`api.session_roots` for
  Claude, `joiner.transcripts_root` for the others), works out the idle time and sets
  `due` (`cause` `stop-idle`, `stop_end` with `at`, `latched_at`, `idle_s`,
  `grace_minutes`, `stub`). A row with no session id is looked for once a poll among
  `sources(harness, root=..., modified_since=<pid_started>)`. Each distinct line is said
  once in the run log. Docstring: a new bullet for this watch.
- `waiter.py`: `STOP_IDLE = "stop-idle"`; `stop_due(watch)`, `in_hand_in(watch)`,
  `write_stub(conn, row, cut)`. `follow` asks the watch after the wall clock (a wall clock
  due at the same poll wins), ends the tree with `end_at_bound`, puts the end in `cut`
  (so the memory test after the loop never reads its SIGKILL as a memory kill), writes
  the stub after the tree has ended and before the `ended` event. A wall-clock end adds
  `in_hand_in` when the watch gives one. Docstring updated.
- `handoffs.py`: `write_stop_stub(conn, row, stop_end)`, `STUB_STATE`, `STUB_KEPT`; tick
  imports in it are lazy.
- `tick.py`: `STOP_GRACE`, `STOP_GRACE_DEFAULT`, `stop_grace_minutes()`,
  `no_notice_text()`, `NO_NOTICE_HANDOFF`, `OUTSIDE_MARKS`, `outside_marks()`,
  `_unmarked_handoff()`, `end_at_stop()` (the slot waiter's stop end),
  `_stop_idle_words()`; `end_at_bound` takes `extra=` (the slot waiter's `in_hand_in`);
  `follow_slot` asks the watch after `watching(row)`; `_start`'s `runs.append` adds
  `outside_marks(...)`; `settle` as below. Docstring: the outcomes list and the waiter
  paragraph.
- `live.py`: `end_words` says " past its stop, with no hand-in progress" for the new
  cause (without it a stop end read as a bare "ended, signal 15").
- `settings.toml`: `queue.stop_grace_minutes` (int, 10, 1 to 120, nearer end) and
  `queue.no_notice_text` (bool, false), group Queue, after `queue.context_handoffs`.
- `tests/test_settings.py`: both keys in the defaults and in the Queue group.
- `README.md`: one part, "A build job's run past its stop", after the marks-fired
  paragraph and before the commits/uncommitted paragraphs. `CHANGELOG.md`: one bullet,
  first under `## Unreleased`.
- `tests/test_queue_stop_end.py`: new, 71 tests.

### The lines changed in `settle`, `launch_request` and `round_step.py`

- `settle`: one assignment after `completed = ...` (`stop_idle = end.get("cause") ==
  waiter.STOP_IDLE`, with a two-line comment); the turn-failure branch gains `and not
  stop_idle`; the `left` branch's condition becomes `(handoff.state == "left" or stop_idle
  and handoff.state is None) and (turn_result is None or turn_result.completed or
  stop_idle)`; in it the words passed to `_settle_context_handoff` are
  `_stop_idle_words(end)` for such an end, and after its `if/elif` two lines set the
  notify words when nothing else did; just before `events = [`, three lines copy
  `stop_end` and `in_hand_in` from the end onto the run. None of the four places the
  other build names is touched.
- `launch_request`: only `context_handoff=CONTEXT_HANDOFF if marked else
  _unmarked_handoff(job)`.
- `round_step.py`: only the function and the `__all__` lines, exactly as given.

## Tests added (tests/test_queue_stop_end.py) and what each proves

- build job: `is_build_job` for build/fix with a root, not check, not without a root; a
  run of a job that is no build job (build brief with no `hand_in_root`; a round job with
  the tick's own stamp and no row; a check job; a command job; a fork base's build) gets
  no clock and its watch asks usage nothing.
- the clock: only-`Read` run ended one grace after its latch; a step longer than the
  grace holds the clock to its end; a listed test command with no result ends at its
  `timeout` plus the grace, a write with no result at twice the grace; a step with no
  start counts from the first poll that saw it; `seen` false (no tool calls, Muse, Grok)
  never ends, said once; an unlatched run never ended and usage never asked; one usage
  read per poll interval; a reading that raises is one line and the watch goes on; a
  usage without `hand_in` starts no clock; the switch off changes nothing; the grace is
  read at each poll.
- real record and latch: usage's own `stop.latch` with the hard mark, `commit` and `1x`
  marks each start the clock through the real `tick.marks_fired`; a Claude record
  written with sessions' `ClaudeTranscript`, read by the real `hand_in` with the real
  allowlist: three listed 170 s test runs back to back, `moxi rounds check`, a report
  write, under a two-minute grace: not ended at any poll while a step runs or between
  steps, ended once idle for the grace after the last.
- unmarked run: `outside_marks` on the run record from the launch (not `marks`,
  `marks_missing` kept, read back as unmarked); Codex's hard mark is
  `queue_stop_at("codex")` (2.5x); a marked run records none; latched from outside at
  the hard mark (stamps `WARN_AT_ENV` = hard mark; `hand_in` given the way out, hand-off
  file and hand-in root); latched by a compaction past 1x with its own count, and with
  none after an earlier poll read past 1x; a count-less compaction with no earlier 1x
  reading latches nothing.
- no session id: found by folder and start (others before the start, in another folder or
  a child are passed over); two that fit, or none: no clock, said once.
- waiter: a real child process tree ended by a waiter whose watch says the run is due,
  one `ended` event with `stop-idle` and `by: waiter`, the stub written; a wall clock due
  at the same poll wins and carries `in_hand_in`; a stop end whose status is SIGKILL with
  a kernel kill counted is not read as a memory kill.
- `in_hand_in`: true for an open step and for idle under the grace, false long after;
  both settle as wall-clock cut-offs and count in the row; a run never latched has none.
- the stub: clean tree, dirty tree (2 paths), outside git; text with no state kept under
  its line; a file that reads right is never touched; one that can't be written is said
  once, noted in `stop_end`, and the file is not there.
- the settle: with the stub a job goes on `continuing` `left` for a wrapped headless run,
  a plain one and a slot run, `stop_end` on the run; the end isn't read as a failed turn
  after a signal; a stub that wasn't written still goes on `left`; `done` ends done and
  `blocked` fails; a tick settling in the waiter's place tells the words; a fired mark
  spends one `queue.context_handoffs` as today; three unfired stop ends in a row fail
  `hand-off-loop` (no `wrap_asked`).
- slot: a kept-open slot run gets no clock; a slot run of a build job has the same
  clock; `follow_slot` ends a due run once, with its stub and one `ended` event.
- no-notice text: only while on, only on a build job's unmarked run, never with
  `CONTEXT_HANDOFF`, never on another job's run; the exact words.
- settings: defaults, bounds (0→1, 500→120, -4→1, "x"→10), group; `live.end_words`.

## Suites run (as an ordinary user, umask 022, UV_PYTHON=3.12)

- packages/launcher, whole suite without browser tests, `-n 4`: 10560 passed, 45
  skipped, 1 failed, 4 min 21 s. The one failure was
  `tests/test_queue_foreground.py::test_every_headless_queue_request_carries_its_job_id[False]`:
  its job stand-in has no `is_command`, and `is_build_job` (whose text is fixed) read it.
  Fixed in code, not in the test: `_unmarked_handoff` reads the setting first (off by
  default), so a job is judged only when the text is on. That test file, the new file and
  `test_tick.py` then: 379 passed. The touched files' suites (`test_wrapup.py`,
  `test_waiter.py`, `test_queue_marks.py`, `test_settings.py`): 236 passed.
- packages/launcher browser tests (`-m browser --dist loadgroup -n 4`, Chromium through a
  folder of symlinks named for the pinned build): 320 passed, 10 min 47 s.
- The new file five times under `-n 2`: 71 passed each time (17.2 s, 5.4 s, 6.6 s,
  4.9 s, 5.9 s).
- `uv run --locked moxi-dev check --static`: exit 0 (names, ruff, renames, pronouns,
  machine, times, refs all pass) after fixing what it found in my files (`folder` names,
  a bool positional in a test helper, a literal `HOME` in a test).
- `uv run --locked moxi-dev check --only lint`: launcher passes; the only failure is
  deptry's `_wmi` in `packages/moxi-dev/tests/test_kit.py`, known and not mine.

## How long one poll takes on a record of about 20 MB

A Claude record of 23.6 MB (2500 tool calls with 4 KB results): usage's `hand_in` 0.28 to
0.36 s, `stop_state` 0.28 to 0.29 s. A latched run costs one `hand_in` a minute (about
0.3 s); an unmarked build run costs up to two `stop_state` reads and one marker read a
minute before it is latched (about 0.9 s); a marked unlatched run reads one small file.

## Readings and decisions (each: what was found, weight, whether it forecloses anything)

1. A kept-open slot run gets no clock (`Watch.__init__`), other slot runs the same
   `Watch`. Minor; forecloses nothing.
2. Session found by `newest_session_id`, else `session_id`, else the run record's; a row
   with none is looked for once a poll among sessions' `sources(...,
   modified_since=pid_started)`: main sessions only (`kind` main/rollout/session, no agent
   id, no parent), started at or after the process and whose header `cwd` names the run's
   folder (its run record's `cwd`, else the row's). Found once, the record path is kept and
   given to usage as `record_path`. Minor.
3. The Codex part of `marks_missing` was LEFT OUT: with it,
   `test_queue_marks.py::test_marks_are_asked_for_every_claude_run_and_every_build_run[codex-build-True]`
   (and the Codex case of `test_a_context_stop_names_the_run_stop`) would fail on Windows,
   where turns refuses its Codex host (`codex_host_refusal`), so every Codex run there
   would read unmarked; `marks_missing` also has no target, and the host matters only to a
   headless run. It passed here only because this Linux install has the host. Consequence:
   a `codex exec` build run where the host can't start still records `marks`, its latch is
   read from usage's latch file by `marks_fired`, which needs a session id the row doesn't
   hold, so such a run is never latched here and runs to its wall clock. Major for that
   case; forecloses nothing (a target-aware gap can be added later).
4. A usage stand-in with no `hand_in` (no interface 11) starts no clock, said once.
5. The build-job judgement is made once, in `Watch.__init__`.
6. The switch off and a wrap-up do not touch the clock (tested).
7. Where the design and the code differed:
   - "the settings table where the other `queue.*` keys stand": the README has no such
     table; the `queue.*` settings are described in running text. The two settings are
     described in the new README part instead.
   - "`hand_in` under ... `api.launch_env(row)`": `launch_env` of a row whose stamped
     environment holds no home reads usage's state through the account's own home, as
     `marks_fired` already does; followed as is.
   - The stub's path: `handoff_to` on the row, else `tick.handoff_path(job, run)`; the
     folder for HEAD and tree is the run record's `cwd`, else the row's.
   - `stop_end` also carries `stub_unwritten` (the reason) when the stub can't be written.
   - The tell for a stop end with a fired mark goes through `_settle_context_handoff` with
     the stop-end words, so it keeps today's spend and its count.
   - The real-process waiter test uses a watch stand-in that says the run is due once the
     child's pid is written, rather than a `Watch` with a tiny grace: the grace's lowest
     value is 1 minute and the waiter polls on real time; the clock itself is tested on a
     real `Watch` with fake clocks.
8. No new restriction or lost capability was added. No store schema step, no interface,
   no environment variable; `module.py` untouched.

## Deploy steps for the lead

None: two new settings with defaults (grace 10 minutes, the no-notice text off). The
behaviour is on for any install whose queued build jobs set `--hand-in-root` and whose
usage offers interface 11; an install that sets no `hand_in_root` sees no change.

## Owed by the lead (not runnable here)

- Windows and macOS runs of: `tests/test_queue_stop_end.py`, `tests/test_waiter.py`,
  `tests/test_wrapup.py`, `tests/test_queue_marks.py`, `tests/test_tick.py`,
  `tests/test_settings.py` (the only other test file changed). The new tests use no
  signal numbers, path separators or clock steps (the stub test writes paths with
  `pathlib`; the real-process test checks the tree is gone with `moxi.proc`).
- A live queued build run on Claude that is latched and then idles.
- A live `codex exec` run whose session is found by its folder and start (note reading 3:
  with the Codex gap left out, such a run reaches this only when it is unmarked).

## Before the local checks

- Other builds open on the same files: the `settle` change sits away from the four places
  named; `launch_request` changes only `context_handoff=`; README and CHANGELOG lines are
  together.
- The public scan (`moxi publishing scan --ci --rev HEAD --from b1dcc6de8...`) over
  both commits and the tree: exit 0, no output. My own read of the diff found no home
  path, machine name, user name, token or key.
