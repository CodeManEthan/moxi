effort: high

# Cloud report: the timer and the driver tell what they stand

Branch `claude/cloud-sat-b3-driver`, from `af0b0c0c4ab1e226ff41c138eef56038243726c4`.
There is one build commit in `packages/rounds`, then this report.

## What was built

1. **Dropped errors are said.** Every error that driving.py, notice_timer.py,
   `finishing._start_next` and `small_fixes.pass_due` used to drop now prints one line.
   From the timer the line goes through `notice_timer._say` (`round notices: ...`). From a
   verb (`_quiet`, `after_writes`, `_start_next`) it goes to stderr as
   `rounds driver: ...`, and doesn't call itself round notices. No verb's stdout,
   `--json` output or exit code changed. `open_rounds` says each round it can't read
   (whether the read raises or the log shows as unreadable) and doesn't count it.
   `install_steps.installed`'s `skipped` is said; `pending` stays quiet. `UnfencedTest`
   is re-raised at every new guard.
2. **The due file's `failed`.** `drive-due.json` gains `failed`: for each round,
   `count`, `since`, `id`, `words` and `told`. The values in `rounds` stay bare numbers.
   At the third call in a row, the round's lead is told once per streak (comms key
   `drive-failed`, round, since, id), with the error's words. Per-tick, lock and a
   gate's refusal neither count nor clear. A drive that ran to its end clears, and so
   does a round that is gone or no longer wanted. A round put back with an error gets
   this pass's time, so it goes behind the rounds that wait; per-tick and lock keep
   their time. An older rounds' `_read_due` ignores `failed`, and its rewrite only drops
   the key (tested).
3. **The timer's pass goes through `pass_record`** (loop `notices`, file
   `passes/notices.json`). Its steps are `self-start`, `sweep`, `driver` (the
   `_start_ready` step), `small fixes`, `install steps`, `lander notices`, `stalls` (the
   stall reading, `_tell_free` and the stall book) and `lander look`, plus `pass` for a
   fault outside any step. A step's fault fails the pass at that step, and the later
   steps still run. The third failed pass in a row is told once, and its end once, to
   the same names. With no queue owner, the stop goes to the leads of the due rounds.
   `pass_record.Telling` gained `tell_at`, `fails_text`, `runs_text` and
   `cleared_text`. The lander passes none of them, so its words, keys and file are
   unchanged byte for byte (tested). A pass that counted its fault exits 0; a config that
   can't be read still exits 1.
4. **The lander look** (`notice_timer._look_for_landers` and `_look`). For each repo in
   `lander.queue_repos` it checks `seen_running` first, and reads the queue file only
   when no lander runs. Builds wait when `queue.live()` has any, and a paused queue
   counts for nothing. Two passes in a row with builds waiting and no lander tell the
   `batching.pass_telling` names once, with `moxi rounds queue --repo KEY`. One line
   follows when a lander runs again, and another when nothing waits any more. One repo's
   fault is said and stops no other. The record is named `lander.look-` plus the repo
   and a 12-character sha256 digest, so it never meets `lander-` plus the repo, or
   `notices`. `seen_running` is unchanged.
5. **Doctor.** A new `notice timer` row shows the timer's failed passes and the rounds
   due with an error. It appears only when there is something to say, and with
   `notices.timer` off an old count is `ok`. The queue row for builds waiting with no
   lander says, with the timer off, that nobody will be told, and names `notices.timer`.

Texts: the module docstrings of every changed file, the README sections (the driver,
the lander, a new "The notice timer's own passes", the doctor table), and one CHANGELOG
entry at the top of Unreleased.

## Tests: red at the start commit, green at mine

The 40 new tests were run against the start commit's `packages/rounds/src`, with my
tests in place: 38 fail and 2 pass. The 2 that pass guard behaviour that must not
change: `test_pass_record::test_the_landers_words_keys_and_file_are_as_they_were` and
`test_pass_record::test_a_record_an_older_rounds_wrote_reads`. All 40 pass at my
commit. These are the failing lines at the start commit:

| test | failing line | at the start commit |
|---|---|---|
| `test_doctor::test_the_notice_timer_row_names_the_rounds_due_with_an_error` | `tests/test_doctor.py:975` | AttributeError: module 'moxi_rounds.doctor' has no attribute '_notice_timer' |
| `test_doctor::test_the_notice_timer_row_shows_its_failed_passes_and_with_the_timer_off_no_warning` | `tests/test_doctor.py:954` | AttributeError: module 'moxi_rounds.doctor' has no attribute '_notice_timer' |
| `test_doctor::test_with_the_timer_off_a_queue_with_no_lander_says_nobody_is_told` | `tests/test_doctor.py:937` | AssertionError: assert ('warn' == 'warn' |
| `test_drive_failed::test_a_failed_tell_is_said_and_told_at_the_next_call` | `tests/test_drive_failed.py:87` | AttributeError: module 'moxi_rounds.driving' has no attribute 'failed_rounds'. Did you mean: 'drive_rounds'? |
| `test_drive_failed::test_a_full_call_a_lock_and_a_refusal_neither_count_nor_clear` | `tests/test_drive_failed.py:87` | AttributeError: module 'moxi_rounds.driving' has no attribute 'failed_rounds'. Did you mean: 'drive_rounds'? |
| `test_drive_failed::test_a_lead_comms_could_not_be_told_is_said` | `tests/test_drive_failed.py:307` | assert [] == ['proj-a/bad:...for the lead'] |
| `test_drive_failed::test_a_round_no_other_drive_went_through_beside_is_the_calls_fault` | `tests/test_drive_failed.py:191` | ValueError: not enough values to unpack (expected 3, got 2) |
| `test_drive_failed::test_a_round_whose_drive_raises_is_said_counted_and_told_once_at_the_third` | `tests/test_drive_failed.py:87` | AttributeError: module 'moxi_rounds.driving' has no attribute 'failed_rounds'. Did you mean: 'drive_rounds'? |
| `test_drive_failed::test_a_wake_after_a_verb_says_its_error_on_stderr_as_the_driver` | `tests/test_drive_failed.py:278` | assert [] == ['rounds driv... takes it up'] |
| `test_drive_failed::test_an_end_that_cant_be_recorded_counts_and_its_answer_is_as_before` | `tests/test_drive_failed.py:87` | AttributeError: module 'moxi_rounds.driving' has no attribute 'failed_rounds'. Did you mean: 'drive_rounds'? |
| `test_drive_failed::test_an_older_rounds_that_reads_and_writes_the_due_file_breaks_nothing` | `tests/test_drive_failed.py:233` | AttributeError: module 'moxi_rounds.driving' has no attribute 'FAILED' |
| `test_drive_failed::test_broken_rounds_past_per_tick_go_behind_the_ones_that_wait` | `tests/test_drive_failed.py:145` | AssertionError: assert ['proj-a/b-1', 'proj-a/b-2'] == ['proj-a/b-3', 'proj-a/good'] |
| `test_drive_failed::test_the_finish_s_driver_run_says_what_it_stood` | `tests/test_drive_failed.py:293` | AssertionError: assert False |
| `test_drive_failed::test_the_sweep_says_a_round_it_cant_read_and_takes_the_others` | `tests/test_drive_failed.py:323` | TypeError: open_rounds() got an unexpected keyword argument 'say' |
| `test_notice_passes::test_a_broken_step_fails_the_pass_there_and_the_others_still_run[driver]` | `tests/test_notice_passes.py:89` | AssertionError: (1, ['install steps', 'lander notices', 'driver', 'small fixes', 'stalls']) |
| `test_notice_passes::test_a_broken_step_fails_the_pass_there_and_the_others_still_run[install steps]` | `tests/test_notice_passes.py:89` | AssertionError: (1, ['install steps', 'lander notices', 'driver', 'self-start', 'sweep', 'small fixes', ...]) |
| `test_notice_passes::test_a_broken_step_fails_the_pass_there_and_the_others_still_run[lander look]` | `tests/test_notice_passes.py:89` | AssertionError: (1, ['install steps', 'lander notices', 'driver', 'self-start', 'sweep', 'small fixes', ...]) |
| `test_notice_passes::test_a_broken_step_fails_the_pass_there_and_the_others_still_run[self-start]` | `tests/test_notice_passes.py:89` | AssertionError: (1, ['install steps', 'lander notices', 'driver', 'self-start', 'sweep', 'small fixes', ...]) |
| `test_notice_passes::test_a_broken_step_fails_the_pass_there_and_the_others_still_run[small fixes]` | `tests/test_notice_passes.py:89` | AssertionError: (1, ['install steps', 'lander notices', 'driver', 'self-start', 'sweep', 'small fixes', ...]) |
| `test_notice_passes::test_a_broken_step_fails_the_pass_there_and_the_others_still_run[stalls]` | `tests/test_notice_passes.py:44` | RuntimeError: the stalls broke |
| `test_notice_passes::test_a_broken_step_fails_the_pass_there_and_the_others_still_run[sweep]` | `tests/test_notice_passes.py:89` | AssertionError: (1, ['install steps', 'lander notices', 'driver', 'self-start', 'sweep', 'small fixes', ...]) |
| `test_notice_passes::test_a_lander_process_seen_running_is_read_from_its_lock_file` | `tests/test_notice_passes.py:233` | AttributeError: module 'moxi_rounds.notice_timer' has no attribute '_look_for_landers' |
| `test_notice_passes::test_a_pass_that_counted_its_fault_exits_0_and_one_whose_config_cant_be_read_exits_1` | `tests/test_notice_passes.py:119` | assert 1 == 0 |
| `test_notice_passes::test_a_paused_queue_members_put_aside_and_a_running_lander_are_never_told` | `tests/test_notice_passes.py:233` | AttributeError: module 'moxi_rounds.notice_timer' has no attribute '_look_for_landers' |
| `test_notice_passes::test_a_small_fixes_project_that_fails_is_said_and_stops_no_other` | `tests/test_notice_passes.py:408` | assert "rounds small fixes: proj-a: its small fixes are left to the next pass (OSError: the list can't be read)" in '' |
| `test_notice_passes::test_an_install_step_skipped_is_said_and_one_pending_stays_quiet` | `tests/test_notice_passes.py:376` | AssertionError: assert '' == 'round notice...log is held\n' |
| `test_notice_passes::test_builds_waiting_with_no_lander_are_told_at_the_second_pass_once_and_its_end` | `tests/test_notice_passes.py:233` | AttributeError: module 'moxi_rounds.notice_timer' has no attribute '_look_for_landers' |
| `test_notice_passes::test_nothing_waiting_any_more_is_told_once_to_the_same_names` | `tests/test_notice_passes.py:233` | AttributeError: module 'moxi_rounds.notice_timer' has no attribute '_look_for_landers' |
| `test_notice_passes::test_one_project_s_fault_stops_no_other_and_all_failing_is_the_step_s` | `tests/test_notice_passes.py:233` | AttributeError: module 'moxi_rounds.notice_timer' has no attribute '_look_for_landers' |
| `test_notice_passes::test_the_end_goes_to_the_names_the_stop_was_told_to_though_the_owner_changed` | `tests/test_notice_passes.py:160` | ValueError: not enough values to unpack (expected 1, got 0) |
| `test_notice_passes::test_with_no_owner_and_no_director_the_leads_of_the_waiting_builds_hear_it` | `tests/test_notice_passes.py:233` | AttributeError: module 'moxi_rounds.notice_timer' has no attribute '_look_for_landers' |
| `test_notice_passes::test_with_no_owner_the_leads_of_the_rounds_due_hear_it_and_with_none_nobody` | `tests/test_notice_passes.py:175` | AttributeError: module moxi_rounds.driving has no  |
| `test_pass_record::test_a_loop_s_own_words_and_count_tell_its_stop_and_end` | `tests/test_pass_record.py:279` | TypeError: Telling.__init__() got an unexpected keyword argument 'tell_at' |
| `test_pass_record::test_the_looks_record_never_meets_a_landers_or_the_timers[a/b]` | `tests/test_pass_record.py:326` | AttributeError: module 'moxi_rounds.pass_record' has no attribute 'NOTICES_LOOP' |
| `test_pass_record::test_the_looks_record_never_meets_a_landers_or_the_timers[look.x]` | `tests/test_pass_record.py:326` | AttributeError: module 'moxi_rounds.pass_record' has no attribute 'NOTICES_LOOP' |
| `test_pass_record::test_the_looks_record_never_meets_a_landers_or_the_timers[notices]` | `tests/test_pass_record.py:326` | AttributeError: module 'moxi_rounds.pass_record' has no attribute 'NOTICES_LOOP' |
| `test_pass_record::test_the_looks_record_never_meets_a_landers_or_the_timers[proj a]` | `tests/test_pass_record.py:326` | AttributeError: module 'moxi_rounds.pass_record' has no attribute 'NOTICES_LOOP' |
| `test_pass_record::test_the_looks_record_never_meets_a_landers_or_the_timers[proj-a]` | `tests/test_pass_record.py:326` | AttributeError: module 'moxi_rounds.pass_record' has no attribute 'NOTICES_LOOP' |

## Test runs

- The whole rounds suite was run once at the end, in parts of 8 files each with
  `-n 4`: 11501 passed, 68 failed and 5 skipped, over 251 files in 32 parts.
  All 68 failures are in `tests/test_rule.py`. The same 68 fail at the start commit
  (the CLI answers `unrecognized arguments: Q1`), so they predate this work; that
  file is not mine. Parts 12 to 14 ran while I had the source checked out at the
  start commit for the red check. I ran them again on my source: 307, 258 and 229
  passed, as in the first run.
- The timing, process and lock tests ran 5 times under `-n 2`: 106 passed each time.
  They are `test_notice_passes.py` (with its real `seen_running` process test),
  `test_drive_failed.py` (with its lock put-back), `test_driving.py` and
  `test_pass_record.py`.
- The touched files were run as I went, all green: test_notice_passes,
  test_drive_failed, test_pass_record, test_doctor, test_notice_timer,
  test_small_fixes, test_driving, test_stall_scan, test_ready_list, test_notice_owed,
  test_queue_telling and test_finish.
- `uv run --locked moxi-dev check --static` passes (exit 0).
- `uv run --locked moxi-dev check --only lint` exits 1 on one finding:
  `packages/moxi-dev/tests/test_kit.py:960:12: DEP001 '_wmi' imported but missing from
  the dependency definitions`. That file is not mine, and this branch doesn't change
  it. Every rounds section passes: another module's internals, and undeclared
  dependencies in and outside tests.

## Dropped-error sites and what each does now

Line numbers are in my commit.

| site | line | now |
|---|---|---|
| `driving._paused` | driving.py:455 | says the merge queue can't be read (through `say_fault`) |
| `driving._tell` | driving.py:637 | says the lead can't be told yet, with the words |
| `driving._quiet` | driving.py:659 | `rounds driver: ROUND: it can't be driven now (...)` on stderr |
| `driving.after_writes` | driving.py:699 | the same line on stderr |
| `driving.notices_pass` (self-start, sweep) | driving.py:718, 727 | returned as the step's words; the timer counts and says them |
| `driving._read_due` | driving.py:748 | says the due file can't be read, then starts empty |
| `driving.open_rounds` | driving.py:815, 819 | says each round it can't read (raised, or an unreadable log); not counted |
| `driving._hand_in` | driving.py:892 | says the job was not handed in |
| `driving._handoff_with_block` | driving.py:907 | says the hand-off file can't be read |
| `driving._report_after` | driving.py:925 | says the build report can't be read (not for a missing file) |
| `driving._drive_due` (an end) | driving.py:989 | says the end can't be recorded; counted under the blame rule |
| `driving._drive_due` (Refused) | driving.py:1051 | says the refusal; neither counts nor clears |
| `driving._drive_due` (a raise) | driving.py:1055 | says the fault, counts it, puts it back behind the rest |
| `driving._tell_failed` | driving.py:1120, 1130, 1141 | says no comms, nobody named, or a tell that failed |
| `driving._peek_due` | driving.py:1231 | says the due file can't be read |
| `finishing._start_next` | finishing.py:283 | `rounds driver: ROUND STAGE: the driver did not run after the finish (...)` |
| `notice_timer._owed` | notice_timer.py:128 | says comms' record of lander notices can't be read |
| `notice_timer._retry_repo` | notice_timer.py:203 | says the notices were retried without their follow-up rules (only once the fallback works) |
| `notice_timer._retry_stalls` | notice_timer.py:234 | says comms can't retry yet |
| `notice_timer._deliveries` | notice_timer.py:260 | says the queue owner can't be read |
| `notice_timer._held_tell` | notice_timer.py:311 | says what comms holds can't be read |
| `notice_timer._send_told` | notice_timer.py:340, 356 | says the notice can't be sent yet |
| `notice_timer._places_for` | notice_timer.py:444 | says the worktree's place can't be worked out |
| `notice_timer._own_started` | notice_timer.py:468 | says it can't read whether the step is settled |
| `notice_timer._pieces` | notice_timer.py:518 | says the switch steps can't be read |
| `notice_timer._BuildsOnce.of` | notice_timer.py:1264 | says the open builds can't be read |
| each named step (`_Steps.mark`) | notice_timer.py:1543 | `the step STEP failed: WORDS; the pass goes on`, counted in the record |
| `notice_timer._close_installed` | notice_timer.py:1598 | says each `skipped` line; `pending` stays quiet |
| `notice_timer._look_for_landers` | notice_timer.py:1618 | says the repo's fault, goes on to the next repo |
| `notice_timer._steps` (stall reading) | notice_timer.py:1739 | says each problem `_load_rounds` gives |
| `small_fixes.pass_due` | small_fixes.py:1308 | says the project is left to the next pass |
| `small_fixes._said` (refusal, whole) | small_fixes.py:1323 | says a message that was not sent |
| `small_fixes._retry_told` | small_fixes.py:1350 | says comms can't retry yet |
| `small_fixes._tell_whole` | small_fixes.py:1367 | says the group's log can't be read |

## The lander look's cost

With ten queue projects in a throwaway home, `_look_for_landers` takes 1.4 ms, best of
five, when every queue is empty. With one build waiting in each queue and no lander it
takes 10.9 ms, best of five, tells included.

## Test files added or changed

- `tests/test_drive_failed.py`: new, 11 tests.
- `tests/test_notice_passes.py`: new, 12 tests (18 with the parametrized ones).
- `tests/test_pass_record.py`: 4 new tests (8 with the parametrized ones).
- `tests/test_doctor.py`: 3 new tests.
- `tests/test_notice_timer.py`: the `settings()` stub gained
  `"defaults.small_fixes": "any"`.

## Tests whose claim changed

None. `test_notice_timer.settings()` only gained the one key a real config always has.
Before, the small-fixes step raised `KeyError` on every pass, and the error was dropped
without a word. Now that fault would fail every pass and be told at the third, so 35
tests in test_stall_scan, test_ready_list and test_notice_owed would have seen a stop
they don't test. Their claims are unchanged.

## Source files the brief didn't foresee

None. Every source file touched (`driving`, `notice_timer`, `finishing`, `small_fixes`,
`pass_record`, `doctor`) was named, plus the README and CHANGELOG.

## Choices

- **A gate's refusal** means a decision with act REFUSED, a STARTED decision that
  carries a code, or a `Refused` raised by `drive`. None of them counts or clears. A
  raised `Refused` is said, and the round stays due with this pass's time.
- **Blame.** A round's error counts only when another round's drive ran to its end in
  the same call, or when the round already has a count. Otherwise the fault belongs to
  the call: `_drive_due` returns it, and `notices_pass` gives it as the `sweep` step's
  words, so the timer's record counts it. The error of an end that can't be recorded
  counts under the same rule.
- **What is only said.** Install steps that were skipped, and the faults of one
  small-fixes project, are said in the timer's log with no tell of their own to a lead.
- **The look's step** fails only when no repo's look went through. One repo's fault is
  said, and the other repos are still looked at.
- **"The ready list" in the brief's step list** is the `_start_ready` step, recorded as
  `driver`. Its sub-steps `self-start` and `sweep` are marked from `notices_pass`'s
  answer.
- **Names beside the owner.** The timer's `Telling.named` is empty. With no queue
  owner, `Telling.leads` gives the leads of the due rounds (`driving.due_leads`), read
  only when a tell is due.
- **The look's words.** The look has its own words for the stop, for a lander that runs
  again and for a queue where nothing waits. Its `tell_at` is 2.
- **The doctor's `notice timer` row** appears only when there is something to say, so a
  home with no project still lists only fine rows. Rounds due with an error warn even
  with the timer off, since `moxi rounds drive` and the verbs call the driver too.
- **Pruning.** A `failed` entry for a round that is no longer due is dropped at the
  next sweep, or when the call that drives it finds it gone or no longer wanted.
- **The lead for a tell** is read from the sweep where it already read the round, else
  with one `driving.lead_of` read: the round's lead, else the project's.
- `driving.notices_pass` now returns its steps' words, where it returned None.
- **The streak key** carries a random id beside its start time. Comms sends a key only
  once, so without the id two streaks that start in the same second would share one.
- In the doctor, `lander.queue_repos` is still called with no arguments, since tests
  patch it that way.

## Proof

`proof.py`, run by `run.sh` from outside the repo. HOME, MOXI_HOME and every XDG folder
are in a new temp folder. The project `proj-a` has the lead `lead-b` and two real
rounds, `proj-a/good` and `proj-a/bad`. The drive of `proj-a/bad` raises an `OSError`,
made to fail by wrapping `driving._decide`; `proj-a/good` drives for real. Three passes
of `notice_timer.main([])` run, then the round is mended and one more pass runs. Comms
is a fake that records each send; no real queue, due file, lander, timer or comms is
used. The output, without the lines `projects add` prints:

```
== pass 1
exit code: 0
log lines:
  round notices: proj-a/bad: its drive failed (OSError: the round's worktree can't be read: the disk said no); it stays due, behind the rounds that wait
due file:
  {
    "failed": {
      "proj-a/bad": {
        "count": 1,
        "id": "92aa1875b22e",
        "since": "2026-12-25T03:34:45Z",
        "told": null,
        "words": "the round's worktree can't be read: the disk said no"
      }
    },
    "rounds": {
      "proj-a/bad": 1798169685.3766997
    },
    "sweep_at": null
  }
timer's record: failed=0
comms asked to send:
  (nothing)

== pass 2
exit code: 0
log lines:
  round notices: proj-a/bad: its drive failed (OSError: the round's worktree can't be read: the disk said no); it stays due, behind the rounds that wait
due file:
  {
    "failed": {
      "proj-a/bad": {
        "count": 2,
        "id": "92aa1875b22e",
        "since": "2026-12-25T03:34:45Z",
        "told": null,
        "words": "the round's worktree can't be read: the disk said no"
      }
    },
    "rounds": {
      "proj-a/bad": 1798169685.7938154
    },
    "sweep_at": null
  }
timer's record: failed=0
comms asked to send:
  (nothing)

== pass 3
exit code: 0
log lines:
  round notices: proj-a/bad: its drive failed (OSError: the round's worktree can't be read: the disk said no); it stays due, behind the rounds that wait
due file:
  {
    "failed": {
      "proj-a/bad": {
        "count": 3,
        "id": "92aa1875b22e",
        "since": "2026-12-25T03:34:45Z",
        "told": [
          "lead-b"
        ],
        "words": "the round's worktree can't be read: the disk said no"
      }
    },
    "rounds": {
      "proj-a/bad": 1798169685.8093169
    },
    "sweep_at": null
  }
timer's record: failed=0
comms asked to send:
  {"key": ["drive-failed", "proj-a/bad", "2026-12-25T03:34:45Z", "92aa1875b22e"], "to": ["lead-b"], "to_queue_owner": false, "text": "proj-a/bad: the driver could not drive it 3 times in a row, since 03:34: the round's worktree can't be read: the disk said no. It stays due and is tried again at each call, behind the rounds that wait; this is said once until a drive of it goes through. Mend what the words name; moxi doctor's row notice timer names it, and moxi rounds drive proj-a/bad tries it now."}

== pass 4 (mended)
exit code: 0
log lines:
due file:
  {
    "failed": {},
    "rounds": {},
    "sweep_at": null
  }
timer's record: failed=0
comms asked to send:
  (nothing)

```

```python
"""Proof: one round whose drive raises beside a good one, three timer passes, the round
mended, one more pass. Runs in a throwaway Moxi home (HOME, MOXI_HOME and every XDG
folder under the temp folder the wrapper made). Comms is a fake that records each send;
no queue, lander, timer unit or real comms is touched."""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

TEMP = Path(os.environ["PROOF_TEMP"])
for key in ("HOME", "MOXI_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME",
            "XDG_CACHE_HOME", "XDG_RUNTIME_DIR"):
    assert Path(os.environ[key]).resolve().is_relative_to(TEMP.resolve()), key

from moxi import cli as core  # noqa: E402

from moxi_rounds import driving, notice_timer, opening, pass_record, telling  # noqa: E402

GOOD, BAD = "proj-a/good", "proj-a/bad"


class Comms:
    """A fake comms teller: each tell recorded, each one sent."""

    def __init__(self):
        self.sent: list[dict] = []
        self.told: dict[tuple, SimpleNamespace] = {}

    def queue_owner(self):
        return ""

    def tell(self, module, sender, key, to, text, **options):
        self.sent.append({"key": list(key), "to": list(to),
                          "to_queue_owner": bool(options.get("to_queue_owner")),
                          "text": text})
        told = SimpleNamespace(key=tuple(key), state="told", why="", text=text,
                               fields=options.get("fields") or {}, sends=())
        self.told[tuple(key)] = told
        return told

    def retry_told(self, _module, *, prefix):
        return ()

    def told_records(self, _module, *, prefix):
        return ()


def setup() -> None:
    root = TEMP / "roots" / "proj-a"
    root.mkdir(parents=True)
    assert core.main(["projects", "add", "proj-a", "--root", str(root),
                      "--lead", "lead-b"]) == 0
    assert core.main(["projects", "set", "proj-a", "--notes-root",
                      str(TEMP / "notes")]) == 0
    from moxi_rounds import paths

    config = paths.config_dir() / "config.toml"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text("[notices]\ntimer = true\n[defaults]\ndrive = true\n"
                      "[drive]\nsweep_minutes = 0\n", encoding="utf-8")
    for name in (GOOD, BAD):
        opening.open_round(name, description="a placeholder round", by="planner",
                           flow="fix")


broken = {"on": True}
real_decide = driving._decide


def decide(name, **kwargs):
    if name == BAD and broken["on"]:
        raise OSError("the round's worktree can't be read: the disk said no")
    return real_decide(name, **kwargs)


def seed(*names) -> None:
    def add(found):
        for name in names:
            found["rounds"].setdefault(name, 0.0)
        return found

    driving._update_due(add)


def one_pass(number: int, comms: Comms) -> None:
    before = len(comms.sent)
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        code = notice_timer.main([])
    print(f"== pass {number}{' (mended)' if not broken['on'] else ''}")
    print(f"exit code: {code}")
    print("log lines:")
    for line in err.getvalue().splitlines():
        print(f"  {line}")
    print("due file:")
    due = json.loads(driving.due_file().read_text(encoding="utf-8"))
    print("  " + json.dumps(due, indent=2, sort_keys=True).replace("\n", "\n  "))
    print(f"timer's record: failed={pass_record.read('notices').failed}")
    print("comms asked to send:")
    for sent in comms.sent[before:] or [None]:
        print(f"  {json.dumps(sent) if sent else '(nothing)'}")
    print()


def main() -> int:
    setup()
    comms = Comms()
    notice_timer._comms = lambda _comms, interface: (comms, telling.HEADS_UP_INTERFACE)
    driving._decide = decide
    seed(BAD)
    for number in (1, 2, 3):
        seed(GOOD)
        one_pass(number, comms)
    broken["on"] = False
    seed(GOOD)
    one_pass(4, comms)
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

```bash
#!/bin/bash
# Run proof.py in a throwaway Moxi home: HOME, MOXI_HOME and every XDG folder in a new
# temp folder. PYTHON is the workspace's own Python, with Moxi installed.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
temp=$(mktemp -d /var/tmp/moxi-proof.XXXXXX)
mkdir -p "$temp/home" "$temp/moxi" "$temp/config" "$temp/data" "$temp/state" \
  "$temp/cache" "$temp/runtime"
chmod 700 "$temp/runtime"
echo "throwaway home: $temp" >&2
env -i PATH="$PATH" SSL_CERT_FILE="${SSL_CERT_FILE:-}" UV_PYTHON="${UV_PYTHON:-3.12}" \
  PROOF_TEMP="$temp" PYTHON="$PYTHON" HOME="$temp/home" MOXI_HOME="$temp/moxi" \
  XDG_CONFIG_HOME="$temp/config" XDG_DATA_HOME="$temp/data" \
  XDG_STATE_HOME="$temp/state" XDG_CACHE_HOME="$temp/cache" \
  XDG_RUNTIME_DIR="$temp/runtime" \
  timeout -s INT -k 30 300 "$PYTHON" -I "$here/proof.py"
```

## Notes

- While I wrote this report, an unquoted shell heredoc ran the backticked spans of its
  text as commands. Most of them didn't exist. Two, `uv run --locked moxi-dev check
  --static` and `--only lint`, started as root in the repo. I stopped both within about
  two minutes, and gave every file they made in the repo's tool folders back to the
  account the tests run as. They changed no tracked file, and the suite parts that ran meanwhile
  (20 and 21) passed. The checks reported above are that account's own runs.
