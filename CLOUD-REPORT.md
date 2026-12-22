effort: high

# Relaunch after an update: launcher and comms

Start commit: `74fc50bc30f5ed001bf260155f300b64bdfe49c6` (on `origin/ci/queue-74fc50bc30f5-776`).
Branch: `claude/cloud-aonv-b2-relaunch-after-update`. Build commit: `d7734164de79c3757d2053599fea35c195784b3b`.

Nothing of this stage was already in the start commit (no `OLD_CODE_LINE_ENV` stamp,
no `relaunch.after_update`, no `code` read in launcher or comms). Nothing there stood in
the way. No new module interface was needed in either package.

## What was built, file by file

packages/launcher/src/moxi_launcher:

- `oldcode.py` (new): what a self relaunch knows of old code. `session_code(session)`
  reads `code` from turns' `session` answer through `Session.refresh()` and never raises
  (a failed read or no `code` is None). `is_old`, and `unsettled` (reading E: an
  `unknown` whose `why` is one of the core's two update words, `UNSETTLED_WHYS`).
  `old_detail` (packages, since) for the run event. `person_s`/`wait_s` give
  `max(setting, 600)` / `max(setting, 3600)` for an old session (`OLD_PERSON_S`,
  `OLD_WAIT_S`). `Own` is the job's own look: `Own.make()` imports `moxi.code` and makes
  `Held()`; an ImportError or a `Held()` that raises gives an `Own` with no look.
  `Own.look()` never raises. Constants for the event `old-code` and the words
  `code-unsettled`, `job-old`.
- `job.py`: `RelaunchJob` takes `own_code` (a seam, as the job's other seams). `run()`
  makes `oldcode.Own.make()` only for a recorded self run, so no other job kind and no
  plain command adds the finder. `wait()` reads the session's `code` on each pass that
  reads (`read_code`, via `_read_whole` and the person reread), uses `person_window()`
  and `wait_bound()` (from the run's insert, as today), and holds on `code_hold()`
  (session unsettled: `code-unsettled`; session old: the job's own look, `own_hold`).
  `own_hold` ends `stopped`/`job-old` for an old job, holds `code-unsettled` for an
  unsettled one. `end_if_old_code()` is the last step before `guard()` and the exit
  (after the slot hold and the launch check): unsettled there raises `_Again` back to
  the wait, or ends `expired`/`code-unsettled` past the bound; old ends `job-old`.
  `answer()` uses the same person window at the exit dialog. `_tell()` and `note_waits()`
  pass the run's events to notices, and a quiet end records `not-sent` with its reason.
  `go()`'s handler now also survives an `end("error")` that itself fails (a launch log
  moved on by a newer launcher), logging it, so nothing leaves `go` as a traceback.
  Steps 1, 2, 4 and the ends part of the docstring say all this.
- `notices.py`: docstring paragraph for an old session's run; `OLD_CODE`, `OLD_TOLD`
  (`refused`, `not-exited`), `OLD_QUIET` (the reason a note isn't sent);
  `is_old_code(events)`, `quiet_end(run, outcome, events)`; `owes_note` sends no note
  for an old run; `waits_for_idle(run, events=())` keeps the later-turn note and drops
  the expired one for an old run. Added to the keep-sorted `__all__`.
- `relaunch.py`: `arm_self` reads the session's `code` and its printed text names the
  person window (10 minutes when old; today's words otherwise, unsettled included).
- `selfrecycle.py`: `OLD_CODE_LINE`, the line word for word on one line, beside the
  test; docstring says who reads it (the stamp, the doctor).
- `compose/common.py`: `relaunch_armed(values)` (`selfrecycle.missing` with `told`
  false finds nothing) beside `relaunch_holds`; `option_stamps(..., after_update=True)`
  stamps `OLD_CODE_LINE_ENV` through `_stamp("turns", 10, ...)`; `Context` gains
  `relaunch_after_update` (default true) and `Context.options` passes it.
- `compose/__init__.py`: reads `relaunch.after_update` into the context, only for a
  launch set to relaunch (see "Decisions" 1).
- `settings.toml`: `[relaunch.after_update]`, bool, default true, group Relaunch; its doc
  says it is read at launch, a running session goes on as launched, it changes nothing
  for a launch without self relaunch, and off still leaves an old self relaunch its waits.
- `doctor.py`: `old_code_rows()` / `_old_code_row()`, a `warn` row
  `old-code.<session id>` (the setting, in its preset or `[defaults]`; a fresh launch
  takes it; exit, then `moxi launcher resume SESSION_ID`). It reads turns' live
  sessions through `first.turns_api(quiet=True)` and the launch log read-only, takes no
  turn, writes nothing, and swallows every failure.
- `skills/moxi-handoff/SKILL.md`: the description and "Recycling yourself" give the update
  as a second reason, with the same steps.
- `README.md`: two paragraphs after the self relaunch's gaps ("After a Moxi update", and
  the doctor row) and one settings-list entry; no existing line changed.
- `CHANGELOG.md`: one bullet, first under "## Unreleased".

packages/comms:

- `src/moxi_comms/listener.py`: `hold_wire()` imports `moxi_comms.wire` and swallows any
  failure; `answer()` now tests the name stamp first, calls `hold_wire()` at `start`
  with a comment saying why (other imports load it only in passing), then tests the
  harness, then imports `shim_roster` and `daemon_socket` lazily as before. Docstring
  paragraph "Comms' wire". Module-level imports unchanged, so `listeners.py` and the
  listener's module import as light as before.
- `README.md`: one troubleshooting item; `CHANGELOG.md`: one bullet first under Unreleased.

packages/moxi-dev/renames.tsv: four `keep` rows (the outcome `changed` and `error` in
notices.py's new docstring line; `"changed"` in two lines of the new test), appended as
a sorted block at the end, as earlier blocks were.

The work is 23 files, past the brief's "about 16": four test files are new (the job's
and doctor's tests are long enough to stand alone rather than grow
`test_relaunch_job.py` and `test_doctor.py`), `tests/test_replay.py` held two pins of
`option_stamps` for an armed launch, the renames table needed its keep rows, and each
package has its README and CHANGELOG.

## Tests added, and what each proves

launcher `tests/test_compose_env.py` (new section "asked to restart after an update"):
- `test_a_launch_that_may_relaunch_itself_is_asked_whatever_its_mark`: the line for
  `warn_at` 1x, 1.5x, 2x, `off` and unset.
- `test_a_launch_that_may_not_relaunch_itself_is_not_asked`: none on a terminal, Codex,
  scratch, `recycle_at_limit` off or `compact`.
- `test_a_launch_where_slots_do_not_run_is_not_asked`, `test_a_launch_with_no_handoffs_dir_is_not_asked`.
- `test_relaunch_after_update_off_asks_no_launch` (also through `ctx.options`).
- `test_a_launch_without_a_turns_that_gives_the_line_is_not_asked`: turns absent, or at interface 9.
- `test_the_line_is_stamped_exactly_where_the_launch_may_relaunch_itself`: one
  parametrized comparison of the stamp with `selfrecycle.missing` over all those cases.
- `test_one_composed_launch_carries_the_line_into_its_childs_env`: a composed child env.
- `test_a_launch_from_inside_an_armed_session_has_no_line`: the line is scrubbed (turns' `SESSION_ENV`).
- `test_the_launch_reads_relaunch_after_update_only_for_a_relaunch_launch`.

launcher `tests/test_relaunch_old_code.py` (new, 76 tests; clocks set by the test, never waited):
- person window: 9 minutes after a person's turn holds, 11 goes, whether the job starts
  before or after the turn's end (`test_a_persons_turn_holds_an_old_session_ten_minutes_from_its_end`);
  a client's activity (`..._clients_activity_holds_...`) and at the exit dialog
  (`..._at_the_exit_dialog_is_held_by_the_same_window`); and for current, no `code`,
  unread and editable sessions, today's two minutes.
- `test_a_session_that_turns_old_while_the_job_waits_waits_as_an_old_one`.
- `test_an_old_session_waits_an_hour_for_quiet_and_then_ends_with_nothing_sent` (past 15
  minutes it waits, past the hour `expired` with nothing sent; today's 15 minutes otherwise).
- `test_the_window_settings_win_when_they_are_longer`.
- `test_the_arm_names_the_person_window_the_job_will_wait_by` (old, current, none, unsettled).
- `test_an_old_sessions_run_sends_it_nothing_at_each_quiet_end`: parametrized over
  every quiet end of I (and the same ends for a session not old send today's note).
- `test_an_old_sessions_run_after_the_exit_tells_as_today`,
  `test_an_old_sessions_run_a_later_turn_called_off_keeps_its_note` (sent once no turn is open),
  `test_a_launch_the_new_code_refuses_is_told_to_the_directors` (session untouched),
  `test_an_old_session_not_exited_is_told_to_the_directors`,
  `test_with_no_director_the_fallback_is_told`.
- the job's own code: `test_a_job_gone_old_before_the_exit_leaves_the_session_untouched`
  (no exit command, slot hold released, nothing sent);
  `test_a_job_gone_old_with_the_log_moved_on_by_a_newer_launcher_never_exits` (two
  variants of the store's answer; no traceback out of `go`);
  `test_unsettled_then_old_the_job_never_exits`, `test_unsettled_then_current_the_job_goes_on_once`,
  `test_unsettled_between_the_wait_and_the_exit_goes_back_to_the_wait`,
  `test_unsettled_to_the_end_of_the_waiting_time_ends_the_run_untouched`,
  `test_an_unsettled_end_at_the_exit_past_the_waiting_time_ends_the_run`,
  `test_a_session_unsettled_holds_until_it_settles`,
  `test_a_session_that_settles_current_goes_on_without_the_jobs_look`,
  `test_a_job_whose_own_look_says_nothing_goes_on_as_today` (editable, no `moxi.code`, `Held()` raising).
- `test_a_self_runs_job_alone_makes_its_held_code` (through `job.run` for each kind) and
  `test_importing_the_cli_and_the_job_adds_no_finder` (fresh process: CLI, job, oldcode).
- `test_the_cores_unsettled_answers_are_read_as_not_yet_known`: the REAL `moxi.code` over a
  made-up install in tmp, through "being compared" and "may still be being written";
  `test_other_unknowns_are_no_unsettled_answer`.
- `test_the_lines_command_is_one_a_stopped_session_may_run`: the line's command against
  `moxi_usage.stop.COMMANDS` (read only).
- `test_an_old_run_shows_in_its_status`: `--status` lists `old-code`.

launcher `tests/test_doctor_old_code.py` (new, 20 tests): the row for an old session
not asked only for its setting (`recycle_at_limit` unset, off and compact); no row when asked, relaunch
on, current, unknown, no `code`, not launched by the launcher, terminal, Codex, scratch,
no slots, no handoffs dir; no row without turns, with an unreadable sessions list, endpoint
or log, or no launch log; the lookup goes through `first.turns_api`; the stand-in for turns
fails any attempt to take a turn.

launcher `tests/test_skill.py`: `test_the_skill_gives_both_reasons_to_recycle_with_the_same_steps`.
launcher `tests/test_settings.py`: `relaunch.after_update` in `DEFAULTS` and in `GROUPS["Relaunch"]`.

comms `tests/test_listener_wire.py` (new, 7 tests, each case in a fresh Python process):
listeners and listener modules alone load neither `wire` nor `claimhold`; a named start
loads `wire` for Codex and OpenCode, where the listener answers nothing; no name, no wire
(Claude, Codex); a prompt loads none; a failing import never breaks the answer.

## Existing tests changed

- `tests/test_compose_env.py`: `test_a_relaunch_launch_crosses_at_its_warn_at[1x,1.5x,2x]`,
  `test_a_relaunch_launch_that_cannot_recycle_itself_is_not_stamped` (its `off` and `""`
  cases are armed and now hold the line), `test_a_stop_stamps_its_mark_and_the_launchs_handoff_dir`,
  `test_a_usage_without_the_stop_gets_no_stop_stamps`: each pins `option_stamps(...) ==`
  for an armed launch and gains the line.
- `tests/test_replay.py`: `test_a_relaunch_launch_is_told_after_its_relaunch` and
  `test_a_seat_row_with_no_mark_of_its_own_replays_with_none` pin the same for a replayed
  armed launch and gain the line (the second's comment says why).
- `tests/test_settings.py`: `DEFAULTS` and `GROUPS` (the pinned sets).
No test of the job, the arm, notices or quiet changed its expectations.

## Suites run (as a non-root user, umask 022, UV_PYTHON=3.12, every run under `timeout`)

- launcher, whole suite in 4 parts, `-n 4`: 2228 passed, 1 skipped (42 s); 2489 passed,
  1 skipped (152 s); 3795 passed (91 s); 2799 passed, 2 failed (83 s). The 2 failures
  were `test_replay.py`'s two pins above, expecting no line; fixed, and that file with
  `test_compose_env.py` and `test_relaunch_old_code.py` then 384 passed. Total
  11313 passed, 2 skipped after the fix.
- comms, whole suite in 3 parts, `-n 4`: 2213 passed, 22 skipped (175 s); 1848 passed,
  9 skipped, 1 failed (102 s); 2688 passed, 23 skipped (175 s). The failure is
  `tests/test_mcp_launch.py::test_the_contributor_and_listener_import_light`, a
  `@pytest.mark.timed` budget of 10 ms: it fails here alone too (best of 5: 14.4 ms with
  this change, 11.6 ms with the start commit's listener.py put back), so it is this
  machine's speed, not this work: the listener's module-level imports are unchanged.
- browser tests (`pytest -m browser`, `PLAYWRIGHT_BROWSERS_PATH` a folder of symlinks
  naming build 1248 for the installed 1243): launcher 320 passed (721 s), comms 113 passed (268 s).
- five times under `-n 2`: launcher `test_relaunch_old_code.py` + `test_doctor_old_code.py`
  96 passed each time (7.9, 8.9, 8.2, 8.2, 7.9 s); comms `test_listener_wire.py` 7
  passed each time (2.0, 1.0, 1.1, 1.1, 0.8 s).
- `uv run --locked moxi-dev check --static`: first run found MX3 names in three new tests
  and four renames leftovers (all fixed: names changed, keep rows added); final run exit 0
  (443 s).
- `uv run --locked moxi-dev check --only lint`: deptry found `moxi_olddemo` (the made-up
  package's literal name in `import_module`); fixed by naming it through a constant. The
  remaining failure is the known `_wmi` in packages/moxi-dev/tests/test_kit.py. Launcher
  alone then: lint pass, exit 0.

## Measured here (Linux container, 4 CPUs)

- `Held()` in the waiting job's start: import of `moxi.code` 13.5 ms + construction
  61.4 ms = 74.8 ms (medians of 20, with `moxi_launcher.job` already imported); 85.9 ms
  from a bare interpreter.
- One `look`, nothing changed: 0.04 ms (median of 20).
- `wire` at a named session's first `start`: 35.7 ms cold (median of 20, listener already
  imported). For a Claude session that answer imports `shim_roster`, which already loads
  `wire`, so there it adds about nothing; the cost is new only for Codex/OpenCode starts.

The script (run with `uv run --locked python measure.py` from the repo root):

```python
"""Time Held() (import + construction), one unchanged look, and comms' wire load."""
import statistics, subprocess, sys

HELD = r"""
import time
t = time.perf_counter()
from moxi import code
held = code.Held()
print(time.perf_counter() - t)
"""
SPLIT = r"""
import time
import moxi_launcher.job
t0 = time.perf_counter()
from moxi import code
t1 = time.perf_counter()
held = code.Held()
t2 = time.perf_counter()
print(t1 - t0, t2 - t1)
"""
LOOK = r"""
import time
from moxi import code
held = code.Held()
code.look(held)
t = time.perf_counter()
code.look(held)
print(time.perf_counter() - t)
"""
WIRE = r"""
import time
from moxi_comms import listener
t = time.perf_counter()
listener.hold_wire()
print(time.perf_counter() - t)
"""

def runs(src, n=20):
    return [list(map(float, subprocess.run([sys.executable, "-c", src], check=True,
                 capture_output=True, text=True).stdout.split())) for _ in range(n)]

def ms(values):
    return statistics.median(values) * 1000

for name, src in (("Held import+construction", HELD), ("one look, unchanged", LOOK),
                  ("wire load at first start", WIRE)):
    print(f"{name}: {ms(r[0] for r in runs(src)):.2f} ms")
split = runs(SPLIT)
print(f"after the job module: import {ms(r[0] for r in split):.2f} ms, "
      f"Held() {ms(r[1] for r in split):.2f} ms")
```

## Readings A to K, as built

- A (minor, forecloses nothing): the job reads `code` at every wait pass that reads and
  right before the exit; old sticks to the run (`code_old`, a field of the job, so it
  survives an endpoint move); a failed read or no `code` says nothing; `old-code` is
  written once with `packages` and `since`; windows count from the turn's end and from the
  run's insert, as today.
- B (minor): an unsettled session answer holds the wait as `code-unsettled`; the settled
  answer decides.
- C (minor): the job's own look is consulted only once the session read old; a session
  that settles current goes on as today without it.
- D (minor): looks in the wait (`code_hold`) and as the step after the slot hold and the
  launch check (`end_if_old_code`, before `guard` and the exit); unsettled there raises
  `_Again`, which lets the hold go and returns to the wait; the pass still ends at the
  bound (`expired`, `code-unsettled`).
- E (minor): `oldcode.unsettled` reads `why`; the test drives the real core through both
  words. A core field that would replace it: `look()` answering `"settled": bool` beside
  `state` (false while a comparison runs or the install's records are under a minute
  old), which keeps `state`'s three values; the helper would become
  `answer.get("settled") is False`.
- F (minor): `OLD_PERSON_S = 600`, `OLD_WAIT_S = 3600`, `max` with the setting.
- G (minor): one person window per run (`person_window()`): the turn's end, a client's
  activity, the exit dialog's `answer`. Copy mode and a draft unchanged.
- H (minor): the arm reads `code`; its text names 10 minutes when old, today's words
  otherwise (unsettled included). Nothing else of the arm changed.
- I (major in effect, since it silences notes; forecloses nothing): quiet ends as listed;
  later-turn note kept; `refused`/`not-exited` go to directors then the fallback through
  `notices.notify` with those outcomes' director words; the ends after the exit are as
  today. A quiet end's `note` event says `not-sent` with the reason, so none reads as
  `note-not-taken`.
- J (minor): `stopped`/`job-old` and `expired`/`code-unsettled`; no new outcome.
- K (minor): as read; `hold_wire` runs at `start` after the name test and before the
  harness test.

## Other decisions

1. (minor) `relaunch.after_update` is read in `compose/__init__.py` only for a launch with
   `recycle_at_limit = "relaunch"`; any other launch reads nothing new, so a settings file
   that can't be read changes nothing for it, and the setting behaves for a relaunch
   launch as `compaction.enabled` does for every launch today. Forecloses nothing.
2. (minor) `RelaunchJob.go` now also catches a failure of `end("error")` itself (the
   launch log moved on by a newer launcher), logs it, and returns. It changes only that
   failure path, for every job kind deriving from `RelaunchJob`; RepairJob and OutsideJob
   are otherwise untouched.
3. (minor) The README has no "## Unreleased"; there I added paragraphs and one settings
   entry, changing no existing line. comms' README got one troubleshooting item.
4. (minor) The doctor row is a `warn`, placed after the child rows.

## Older text no longer true

- launcher CHANGELOG, Unreleased: "The note of a self relaunch that gave up waiting
  (`expired`) now waits until no turn is open ..." holds only for a session not running
  old code; an old session's `expired` run sends no note.
- launcher README 1823-1826 ("A relaunch that can't go ahead ... tells it so in one turn")
  and 1856-1859 ("When a self relaunch ends with the session still running ... the session
  is told in one turn") and 1828 (`relaunch.person_s` two minutes) hold only for a session
  not running old code; the new paragraph says what differs. I left those lines as they are.

## Design that didn't fit the code

- The brief's "about 16 files": 23 (reasons above).
- `relaunch_holds` (the told test) could not be reused; `relaunch_armed` sits beside it.
- Two pins of an armed launch's stamps were in `tests/test_replay.py`, not only in
  `tests/test_compose_env.py`.
- For a Claude session with a comms name, `answer` already loaded `wire` through
  `shim_roster`; the change makes it certain where the listener answers nothing (Codex,
  OpenCode) and puts it ahead of the harness test.

## Scan

`timeout -s INT -k 30 600 uv run --locked moxi publishing scan --ci --rev HEAD --from
74fc50bc30f5ed001bf260155f300b64bdfe49c6 .` run after both commits: exit 0, no output
(uv's two deprecation warnings about `native-tls` aside). My own read of
`git diff 74fc50bc3..HEAD` found no home path, machine name, user name, token or key.

## Deploy steps

None: no store migration (the run event `old-code` and the words are ordinary event and
word values; store.py is untouched), no config to write. `relaunch.after_update` ships on,
and it changes nothing for a launch whose self relaunch is off (it ships off). A session
running now goes on as launched; only launches made after the update carry the line.

## For the lead before the local checks

- Owed on Windows and macOS (each test file added or changed): launcher
  `tests/test_relaunch_old_code.py`, `tests/test_doctor_old_code.py`,
  `tests/test_compose_env.py`, `tests/test_replay.py`, `tests/test_settings.py`,
  `tests/test_skill.py`; comms `tests/test_listener_wire.py`. None adds a Linux-only
  dependency; the slot cases use the files' existing fakes.
- `test_mcp_launch.py::test_the_contributor_and_listener_import_light` is over budget on
  this machine at the start commit too.
- The proof with a signed-in harness is not run here.

## To see it live

```
moxi config set launcher relaunch.after_update true      # the default
moxi launcher run --target slot --recycle-at-limit relaunch --brief "work"
# update Moxi (any change to an installed Moxi package, e.g. comms' wire.py) while it runs;
# the session gets the line with its next prompt or tool result
moxi launcher relaunch --status RUN                       # shows old-code, the waits
moxi doctor launcher                                      # old-code.<session id> for an
                                                          # old session launched without relaunch
```
