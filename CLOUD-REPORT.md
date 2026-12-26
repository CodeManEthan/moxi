effort: high

# Cloud report: rounds, a session's result beside a changed worktree, and a cloud that stays full

Start commit: `fca28d11cf2ebab4ae1e22268fdfc9de9678d92e` (merge "home-launch-box", 2026-12-26).
Branch: `claude/cloud-lf-cloud-checks`. Build commit: `fa7454acbf88a0f5fbeeb1d9c55a9649fcb1e40d`.

Nothing of either fault was in the start commit. Both were built in full; no point was
left as the code had it.

## What was built, file by file

### Fault 1: a session's result is not lost because the worktree changed

- `checking.py`
  - `_Look.uncommitted`: the `Unmet` that says the worktree holds changes not committed,
    set by `_read_git` and kept in `unmet` as before. This is the mark the other code goes
    by; no code compares words.
  - `unmet_but_changes(found)` (new, in `__all__`): `found.unmet` less that one condition.
  - `moved_since(..., changes=True)` and `_moved(..., changes=True)`: with `changes`
    false, changes not committed are left out of what changed. The tip check and its
    words ("nothing is recorded") are unchanged.
- `cloud_send.py`
  - `sent_unended(state, stage, request)` (new, in `__all__`): a send of the request on
    record that was not refused (with an outcome or none yet) and no result or cut.
  - `Checked.read_build(view, *, if_due, asks=False)`: where the newest request at the
    tip and merge-base just read is `sent_unended`, changes not committed refuse nothing;
    every other condition refuses as before. `asks=True` keeps today's refusal in full.
  - Callers that ask for or send a session pass `asks=True`: the gate of `ask` (a new
    request), the gate of `_record_sending` (the push of a request that was only asked
    for), and `begin` from `again` (`--again`). `begin` itself takes `asks`.
  - Module docstring: a paragraph on changes not committed.
- `cloud_check.py`
  - `_once`: the gate works out `found.sent` (the newest request is `sent_unended`) and
    filters the condition by `unmet_but_changes`; the event calls `moved_since` with
    `changes=not found.sent`. With `again`, or with no such request, it refuses as before
    (so a new request is refused in the same words).
  - Module docstring, steps 1 and 4, and `_once`'s docstring say so.
- `cloud_place.py`
  - `read_sent` (a plain check among places): after it records the result it read the
    log through `read_log` again, whose gate would now refuse (the request has an end).
    That read is only for `places_left`, so it is now a plain `write.look` with no gate.
  - Head docstring, point 1: a sentence on the rule.

Ways to the record found and kept to the rule (point 1b): `Checked.read_build` through
`read_log` (every poll of `wait`/`_pass`, `_still_unsent`, `see`, `CloudPlace._read_once`,
`read_sent`); `Checked.begin` for a check that starts anew (no places); `cloud_check._once`
gate and event (used by `Checked._record`, by `read_sent`, and by the plain check of
`cloud_check.check`); `CloudPlace._read_once`, which is how `checking.check` reads the
build before the places are weighed for a check that starts anew; and the extra read in
`read_sent` after a record. `checking.gate_and_keep` (a run on a machine) is left strict,
as the text asks.

### Fault 2: a cloud that stays full no longer holds a check from the machines after it

- `settings.py`: `CLOUD_CHECK_KEYS` gains `"full_wait_s": 1800` (placed after `wait_s`,
  not at the end); `_check_cloud_check` refuses a value that is not a number of 0 or more
  (a bool included) with a fix; the constant's comment names it.
- `settings.toml`: the `check_places` text in `[projects]` names `cloud_check.full_wait_s`
  (the only place settings.toml describes the cloud's wait).
- `cloud_place.py`
  - `CloudPlace.stays(choice)` (new): today's `keeps` condition (may send, cloud open to
    it, not out, not cut once).
  - `CloudPlace.keeps(choice)`: `stays` and the full wait not over.
  - `CloudPlace.note_wait(choice)` (new): called at each poll of the machines' line after
    the cloud was offered the check where it was next. While the check stays with the
    cloud and a machine is left after the cloud in `choice.left`, it counts from the first
    such poll on this module's clock; once `full_wait_s` (read again as `wait_s` is) has
    passed it sets the cloud's reason in `choice`, says one line through `say` ("the cloud
    has had no place for this check for N s, so the machines named after it are asked
    too"), and `keeps` turns false.
  - The time starts anew (`_wait_anew`) when `go` sent the check and when the cloud was
    seen to take nothing (`_nothing`). While the wait is over, `_not_now` gives the
    choice the full-wait reason, so the run's `passed_over` names the cloud with it.
  - `_limit_s` became `_setting_s(key)`, one cached read of the table for `wait_s` and
    `full_wait_s` (`SETTINGS_KEPT_S`).
  - Docstrings of the head, `keeps`, and the new methods.
- `checking.py`, `_coordinated_choose`: `note_full` is now called while the check
  `stays` with the cloud (not only while `keeps`), so idle bookings are still given away
  and the cloud's state said after the time; `note_wait` is called after the `is_next`
  block of each poll. Docstrings of `_choose`, `_coordinated_choose` and `staying` say
  the rule.

The ticket's `FOR_CLOUD` mark, its place in the line, the turn, `is_next`, and who may
take a place beside whom are unchanged: past the time the check still goes to the cloud
when a place there is its turn, and a check behind it still finds an earlier one waiting.

### Words

- `README.md`: "The cloud in the list": the bullet on machines ahead of the cloud now says
  the full cloud is waited for up to `full_wait_s`, how the time counts and what follows;
  the bullet on the newest request has a sentence for fault 1. "The check in a cloud
  session": `full_wait_s` among the keys, a row in the `cloud_check` table, and a
  paragraph for fault 1 under "Sending it from here".
- `CHANGELOG.md`: two bullets at the top of `## Unreleased`.

Source files the text did not foresee: none beyond those named. `cloud_place.read_sent`'s
second read is in a named file but was not named as a point; it had to change, or a plain
check among places would record the result and then be refused.

## Tests added, and what each proves

`tests/test_check_in_cloud_send.py` (a project without `check_places`):

- `test_a_result_that_comes_after_the_worktree_changed_is_recorded[green|red]` (*): a check
  waits, the worktree changes, the result comes; it is recorded and the command exits 0 or 1.
- `test_a_check_started_again_beside_a_changed_worktree_records_the_result` (*): the waiting
  check is gone, a new check at that tip with the worktree changed records the result and
  starts no second session.
- `test_a_check_started_again_beside_a_changed_worktree_waits_for_the_session` (*): the same
  with the session still running: it waits and records.
- `test_a_plain_check_records_a_result_that_is_there_beside_a_changed_worktree` (*).
- `test_a_changed_worktree_with_no_request_is_refused_and_nothing_is_asked[--wait|plain]`.
- `test_a_changed_worktree_refuses_a_request_asked_and_not_sent`: nothing pushed or
  recorded, the branch absent on the remote.
- `test_a_changed_worktree_refuses_the_push_of_a_send_cut_before_it`: a send on record with
  no outcome and no branch; the push is refused, nothing fired, no session counted.
- `test_a_changed_worktree_refuses_a_fresh_request_beside_a_session_that_goes`: `--again`.
- `test_a_tip_that_moves_after_the_worktree_changed_records_nothing`: "moved from ... so
  nothing is recorded", word for word, after a period with changes.

`tests/test_check_cloud_moves_on.py` (a project with `check_places`):

- `test_a_result_that_comes_after_the_worktree_changed_is_recorded_among_places` (*): exit 1
  for a red result, the run in the cloud.
- `test_a_check_started_again_beside_a_changed_worktree_takes_the_sessions_result[ended|going]` (*).
- `test_a_plain_check_beside_a_changed_worktree_records_the_result_among_places` (*).
- `test_a_cut_beside_a_changed_worktree_is_recorded_and_then_refused[unfinished|unusable|dead]` (*):
  the cut on record, then today's refusal (with `done`), no second session, no run on a machine.
- `test_a_changed_worktree_with_no_request_sent_runs_nowhere`: refused with no request, and
  with a request asked and not sent.
- `test_the_tip_moving_beside_a_changed_worktree_records_nothing_among_places`.
- `test_past_full_wait_s_a_full_cloud_leaves_the_check_to_a_machine_named_after_it` (*):
  `["first", "cloud", "here"]` (the lane is named `first` in these tests' stand-in), the
  cloud full, the lane busy, this machine free: before the time the ticket never takes
  this machine; after it the check runs here, `passed_over` names the cloud with the
  reason and the lane, and the line is said once.
- `test_a_full_wait_s_of_0_asks_the_machines_after_the_cloud_at_once` (*).
- `test_before_full_wait_s_a_full_cloud_holds_the_check_from_the_machines_after_it`.
- `test_full_wait_s_is_read_again_during_the_wait` (*): the config changed mid-wait.
- `test_past_full_wait_s_a_place_in_the_cloud_that_frees_first_is_the_checks` (*): this
  machine busy; past the time the ticket takes this machine and still says it waits for the
  cloud; a later check's ticket finds an earlier one waiting; the freed place goes to it.
- `test_the_full_wait_counts_while_an_earlier_check_waits_for_the_cloud` (*).
- `test_with_no_machine_after_the_cloud_a_full_cloud_is_waited_for_past_full_wait_s[only-the-cloud|nothing-after-the-cloud]`:
  with `full_wait_s = 0`, both wait for the cloud and say nothing of the time.

`tests/test_check_in_cloud.py`:

- Three more cases of `test_the_config_check_refuses_a_check_in_the_cloud_it_can_t_read`
  (`full_wait_s` of -1, true, "30").
- `test_a_full_wait_s_that_is_no_number_of_seconds_is_refused_with_its_fix[-0.5|false|"1800"]`.
- `test_a_full_wait_s_of_0_or_more_is_read[0|0.0|30|2.5]`.

All tests marked (*) were run against the start commit's source (tests kept, source
stashed): every one failed there, as did the tip-moving ones (the start commit refuses
on the changes first) and the `full_wait_s` ones (the key is unknown there). The plain
refusal tests passed there, as they should.

Test whose claim changed: `test_check_in_cloud.py::test_check_by_cloud_reads_with_the_cloud_check_defaults`
now lists `full_wait_s = 1800` among the defaults. No test was removed, loosened or skipped.

## Suites run

Every test file that names `cloud_place`, `cloud_send`, `cloud_check`, `CloudPlace` or
`check_places` (`git grep -l` in packages/rounds/tests, 25 files), with -n 4, in parts:

| Files | Result | Wall |
|---|---|---|
| test_check_choice, test_check_cloud_choice | 127 passed | 66 s |
| test_check_cloud_flags, test_check_cloud_moves_on, test_check_counts | 225 passed | 75 s |
| test_check_driver, test_check_in_cloud | 218 passed | 35 s |
| test_check_in_cloud_send, test_check_parked | 296 passed | 104 s |
| test_check_places, test_check_places_cloud, test_check_places_ends | 113 passed | 15 s |
| test_check_places_left, test_check_places_moves_on, test_check_wait_ended | 114 passed | 41 s |
| test_ci, test_cut_notices, test_done_when | 360 passed | 47 s |
| test_gitreads, test_lane_check, test_lane_settings | 146 passed | 20 s |
| test_lane_silence, test_module | 20 passed | 5 s |
| test_project_settings, test_quiet_places | 319 passed | 31 s |

Total: 1938 passed, 0 failed, 0 skipped. Also test_changelog, test_keep_sorted and
test_setting_keys: 7 passed. The rest of the package's suite was not run here, as asked.

Five runs under -n 2 of the 38 new tests (they use the tests' fake clocks, but a lane
stand-in and lock holders are real processes): 38 passed each time; 27 s, 26 s, 41 s,
22 s, 22 s.

Static checks from the repo root: `moxi-dev check --static` exit 0 (tags, refs, names,
ruff, release, pronouns, machine, times, reads, starts all pass). `moxi-dev check --only
lint`: rounds passes (contracts kept, deptry clean); the only failure is moxi-dev's known
`_wmi` finding in packages/moxi-dev/tests/test_kit.py, a sandbox matter.

## Failures and causes

None of mine. Two tests of my own failed while they were being written and were mended:
one asked for a request with the worktree already changed (rightly refused now); the
plain check among places was refused after its record by the second `read_log` in
`read_sent` (fixed in the code, above).

## Choices

- "Sent, or may have been" is read from the log alone, as `check_places.by_request` reads a
  request it can't read the remote for: a `check.sending` whose `check.sent` is not
  `refused`, or that has none yet. A request someone else sent (its branch on the remote
  at a commit no send here pushed, as a cloud-check lane does where `cloud_check.start` is
  empty) is not counted, since `read_build` reads no remote: changes not committed still
  refuse such a check as today. Minor; it forecloses nothing, a remote read could be added.
- A send on record with no outcome and no branch reads as `unsent` and is sent again. With
  changes not committed, its wait goes on until the push, which refuses with today's words
  before anything is pushed (`_record_sending` is strict). Minor.
- A tip that moved while changes are not committed refuses with the changes' words first,
  as today (the newest request is read at the tip just read, which has none). With the
  changes committed, the "moved from ... nothing is recorded" words come word for word.
  Minor.
- `--again` reads the build strictly (`begin(asks=True)`), so it is refused with changes,
  as today, also where a result is already there to record. Minor.
- The full wait counts only where `choice.left` holds a machine after the cloud, so a list
  with none says nothing and changes nothing. A machine that cut the check once stands
  after the cloud in that order, as `before_cloud` already reads it. Minor.
- Past the time, the cloud's reason in `passed_over` is the full-wait reason ("it had no
  place for this check for N s") even where the poll also found an earlier check waiting;
  the line said to the user for that reason is unchanged. Minor.
- The time is said again if it runs out a second time after it started anew (a send, a
  cloud that took nothing). Minor.
- With `wait_for_verdict` set, `--if-due` runs the pre-check's owed parts through
  `prechecking`, which refuses changes not committed: not touched (pre-check parts are a
  run on a machine). Minor.

## Deploy steps for the lead

None: no store migration, no interface number. `cloud_check.full_wait_s` defaults to 1800,
so a project with `check_places` that names a machine after the cloud now asks it after a
full cloud has held a check for 30 minutes. Set `full_wait_s` higher in the project's
`cloud_check` to keep the old wait for longer.

## Before the local checks

- The whole rounds suite and the Windows and macOS runs were not run here.
- uv here warns that `native-tls` is deprecated; harmless.

## Scan

`moxi publishing scan --ci --rev HEAD --from fca28d11cf2ebab4ae1e22268fdfc9de9678d92e .`
from the repo root, after both commits: exit 0, nothing printed (clean). My own read of
`git diff fca28d11cf2e..HEAD` and of both commit messages found no home path, machine
name, user name, token, key or session link.
