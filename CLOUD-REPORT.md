# Cloud report: `moxi launcher queue replace`

Start commit: `62b10f606dbd285d9f174c1478c2c3926502b0dd`.
Build commit: `03ef94246d7eb7f72eba0c1ac6ea857e13d85d7f` (one commit, last line `[skip ci]`).
Deploy steps: none. No schema step (`store.STEPS` stays 13), no config key, no env var,
no `module.py` change.

## What was built, file by file

- `packages/launcher/src/moxi_launcher/queue.py`
  - New verb `replace(job_id, asked, *, fresh=False, env=None, comms=...)`: takes
    `moxi.files.lock(tick.lock_path(env), timeout_s=tick.SETTLE_WAIT_S)` (a timeout is
    `busy`, exit 75, nothing written), plans the change (`_plan_replace` for agent jobs,
    `_plan_command` for command jobs), builds one `replaced` event
    `{by, brief_was, settings_changed, fresh}` and writes through `queue_store.replace`.
    Prints `replaced JOB: kept place N, chain C, M job(s) waiting after it` (a held job:
    `held, no place`); `--json` gives `{outcome: "replaced", job, position, waiting_after,
    changed, warnings}`. No notice is sent.
  - `queue add`'s settings work moved into shared helpers so replace runs the same checks:
    `_lay_settings` (typed rows to the pre-merge git check, returning `_Laid`),
    `_command_takes`, `_argv_ok`, `_lay_command` (with `keep_one_per` for replace),
    `_notify_ok`, `_skip_warnings`. `add`'s own `_preset_ok(preset, harnesses[0], env)`
    call and `_bound_over_run_limit` call are untouched.
  - `REPLACEABLE = ("waiting", "held", "continuing")`; `REPLACE_REFUSES` and
    `refuse_replace_flags(words)` for the eight flags replace refuses; `FRESH =
    "fresh_after_runs"` (in `NOT_COPIED`, so `--again` does not copy it) and
    `fresh_after(settings)`; `_cycle_ok` (after-cycle, naming the way round),
    `_tie_flags_ok` / `_brief_tie_ok` (replace-tie), `_kept_tier` (judges the kept round
    step tier against new harness and model), `_changed`, `_waits_after`.
  - Module docstring: first line names replace; a paragraph on `replace`.
- `packages/launcher/src/moxi_launcher/queue_store.py`: `replace(conn, was, *, brief,
  settings, columns, event, decide=None, at=None)`: checks the brief size, then in one
  `_writing` transaction re-reads the row, compares it with the row the plan read
  (`_as_checked`: state, brief, settings less `first_rank`, runs, work, harness, chain,
  notify, cwd, request id), runs `decide(job, other open jobs)` (fixer-in-queue,
  after-cycle), and writes with `update` and the event. Returns None when the row
  changed. Docstring paragraph added.
- `packages/launcher/src/moxi_launcher/tick.py`: `_inherited_handoff` gives none while
  `fresh_after_runs` is set; `launch_request` starts run n+1 from the brief alone when
  `fresh_after_runs == n` (also on a relaunch with the same request id). Docstring sentence.
- `packages/launcher/src/moxi_launcher/cli.py`: `SettingFlag` and `setting_flags()`, the
  one table of the 23 settings flags `queue add` and `queue replace` both declare;
  `_settings_asked(args)`; the `queue replace` subparser; `parse()` splits the words of
  `queue replace` at the first `--` into `args.argv`; `main()` runs
  `refuse_replace_flags` on the words before `--`. `--handoff-of`'s help names
  `queue replace`. Docstring usage lines.
- `packages/launcher/README.md`: "Replacing a queued job" part after "Moving jobs to the
  front", with the refusal table; command table row; "One fix job per build" sentences;
  `--handoff-of` row.
- `packages/launcher/CHANGELOG.md`: one bullet, first under `## Unreleased`.
- `packages/moxi-dev/renames.tsv` (outside the package): four keep rows, listed below.
- `packages/launcher/tests/test_queue_replace.py` (new) and
  `packages/launcher/tests/test_queue_store.py` (three tests appended).

## Tests added and what each proves

Main test: `tests/test_queue_replace.py::test_replace_keeps_the_jobs_place_urgency_rank_and_waiters`.

`tests/test_queue_replace.py` (80 test items):

| test | proves |
|---|---|
| `test_replace_keeps_the_jobs_place_urgency_rank_and_waiters` | five jobs and a waiter: after replace the listing is identical; seq, id, chain, first rank, request id, runs and the waiter's binding stay; brief and setting change |
| `test_an_urgent_job_and_a_job_moved_first_keep_their_place` (2) | an `--urgent` job and one moved by `queue first` keep place and mark |
| `test_a_held_job_stays_held_and_goes_back_on_release` | held stays held (held_from kept), prints `held, no place`, release puts it back in its place |
| `test_a_continuing_job_stays_continuing_in_its_place` | continuing state and runs kept |
| `test_each_settings_flag_alone_changes_its_setting_and_nothing_else` (23) | for every flag of `cli.setting_flags()`, only its setting changes; unknown keys (`level`, `requeue_at`) are kept |
| `test_a_replace_with_no_settings_flag_keeps_every_setting` | brief alone keeps all settings and columns |
| `test_base_and_no_reuse_drop_each_other` | the two mutually exclusive settings replace each other |
| `test_a_job_whose_run_is_going_is_refused` (2) | launching and running: `job-running`, row untouched |
| `test_an_ended_job_and_an_unknown_one_are_refused` | `job-ended`, `no-job` |
| `test_the_wrong_kind_of_new_brief_is_refused` | `replace-kind` for brief on command job, command on agent job, a fork base's build job |
| `test_a_round_flag_that_names_another_build_is_refused` (2) | `replace-tie` on a round step's job and on a plain job |
| `test_round_flags_equal_to_the_jobs_own_change_nothing` | equal round flags accepted, nothing read from rounds |
| `test_a_new_brief_that_names_another_build_is_refused` | `replace-tie` from the brief's rounds line (against round step and old line) |
| `test_a_round_steps_job_takes_no_cwd_and_its_kept_tier_is_judged` | `round-cwd`; `no-tier-model` from the kept tier with a new harness |
| `test_the_flags_replace_takes_not_are_refused_naming_what_does_it` (8) | each refused flag: `replace-takes-no-<flag>`, exit 2, hint |
| `test_an_after_that_names_the_job_itself_is_refused` | `after-its-own`, any case |
| `test_an_after_that_leads_back_round_is_refused` (2) | `after-cycle` at one and three steps, naming the way round |
| `test_an_after_cycle_through_a_binding_not_yet_bound_is_refused` | a cycle through an id not yet queued |
| `test_a_wait_that_goes_round_among_other_jobs_does_not_hang_the_check` | a cycle not through the job ends the walk |
| `test_a_setting_add_refuses_is_refused_with_adds_code` (7) | add's codes: `no-entry-accepts`, `wall-clock-under-run-limit`, `bad-value` (2), `needs-one-harness`, `no-cwd`, `not-a-build-job` |
| `test_no_brief_no_argv_and_a_brief_past_the_cap_are_refused` | `no-brief`, `no-argv`, `too-large` |
| `test_a_second_fix_job_of_a_build_is_refused` | `fixer-in-queue`; a fix job replaced with its own fix brief is fine |
| `test_a_command_jobs_new_argv_arrives_untouched_and_its_settings_stay` | argv after `--` stored word for word, including flag-like words |
| `test_flags_go_before_and_after_job` (2) | flag order around JOB |
| `test_the_replaced_event_is_shown_and_no_one_is_told` | event in `queue show` and `log --table queue`; notices raise if sent |
| `test_the_printed_line_and_the_json` | line and JSON keys for waiting and held |
| `test_each_warning_is_printed_and_listed` | `no-build-line`, `pre-merge-after-run`, harness-setting skip, only-out-of-rotation |
| `test_while_another_process_holds_the_lock_replace_is_busy` | lock held by another process: `busy`, exit 75, nothing written |
| `test_a_job_launched_while_replace_waits_for_the_lock_is_refused` | a launch while replace waits: `job-running` after the lock |
| `test_a_rank_given_between_the_checks_and_the_write_is_kept` | `queue first` landing between check and write: rank kept, replace written |
| `test_a_hold_between_the_checks_and_the_write_leaves_the_row_unwritten` | a changed row: `busy`, row as the hold left it |
| `test_a_fix_job_added_between_the_checks_and_the_write_refuses_it` | `decide` re-reads other jobs: `fixer-in-queue` |
| `test_the_next_run_of_a_replaced_job_gets_the_new_brief_and_settings` | tick launches with new brief and settings |
| `test_a_continuing_job_reads_its_last_hand_off_beside_the_new_brief` | continuation reads hand-off with the new brief |
| `test_fresh_starts_the_next_run_from_the_brief_alone_and_the_one_after_reads_hand_offs` | `--fresh`: next run without hand-off, also on relaunch with same request id; later runs read; a later replace without `--fresh` reads |
| `test_fresh_leaves_out_the_hand_off_a_fix_job_took_over` (2) | `--handoff-of` take-over left out with `--fresh`, kept without |
| `test_a_fix_job_replaced_fresh_still_ends_at_the_session_cap` | runs stay counted for the fix session cap |
| `test_a_pulled_job_replaced_is_neither_queued_again_nor_removed` | the tick's pull does not re-queue or remove a replaced pulled job |

`tests/test_queue_store.py` (3 tests appended):

| test | proves |
|---|---|
| `test_a_replace_writes_brief_settings_columns_and_event_in_the_jobs_own_row` | one row written, seq and rank kept, event stored |
| `test_a_replace_refused_inside_its_write_leaves_the_row_and_its_events` | a refusal in `decide` and `TooLarge` write nothing; `user_version` 13 == `len(store.STEPS)` |
| `test_a_replace_writes_nothing_once_the_row_is_not_the_one_checked` | a row changed since the read: None, nothing written |

## Suites run

All as a non-root user, umask 022, `UV_PYTHON=3.12`, bounded by `timeout`.

| suite | result | wall |
|---|---|---|
| `packages/launcher` whole suite, `-n 4` | 10573 passed, 2 skipped, 0 failed | 259 s |
| `packages/launcher -m browser`, `-n 4` | 320 passed, 0 failed | 614 s |
| `test_queue.py`, `test_queue_first.py`, `test_command_queue.py`, `test_cli.py` (after the refactor) | 357 passed | 14 s |
| `uv run --locked moxi-dev check --static` | exit 0, all checks pass (tags, refs, names, ruff, renames, release, pronouns, machine, times, reads) | 335 s |
| `moxi-dev check --only lint` | exit 1 only for the known deptry finding `_wmi` (DEP001) in `packages/moxi-dev/tests/test_kit.py`; launcher clean | |
| `moxi-dev rename --dry-run` | 0 leftovers | |

Five runs, `-n 2`, of `tests/test_queue_replace.py` and `tests/test_queue_store.py`
(the lock, launch-race and tick tests wait on a process or a lock):

| run | result | wall |
|---|---|---|
| 1 | 106 passed | 7 s |
| 2 | 106 passed | 6 s |
| 3 | 106 passed | 6 s |
| 4 | 106 passed | 6 s |
| 5 | 106 passed | 6 s |

Browser tests first errored (319 errors) because the installed Playwright looks for
Chromium build 1248 and the sandbox has 1243; with a folder of links named for 1248
(`PLAYWRIGHT_BROWSERS_PATH`) they all ran. Not a failure of this build.

## Failures met while building, and their causes

All fixed before the commit; none remain.

- Run-limit check unreachable in a test: the test's turns stub was hidden. Fixed in the test.
- `--json` landed inside the argv when appended after `--`: the helper now puts it first.
- `no-entry-accepts` did not fire: the test presets accepted every work; they now accept
  `build` and `check` only.
- Only-out-of-rotation warning not reached: one entry stayed in rotation; both now out.
- Relaunch with the same request id did not happen in the `--fresh` test (the job went
  running then lost): the stub launcher now stops the first launch with the job left
  launching.
- `--watcher` on replace dropped a command job's `one_per`: replace keeps it
  (`keep_one_per`), since a flag sets and never clears.
- The hand-off-loop rule (three left hand-offs with no commit) ended the job in the
  `--fresh` test: the test's settled runs now carry a commit.
- Store test read events in time order with equal stamps: it filters by kind.
- Static checks: level-looking tag words in tests, a binding named `folder` (MX3), and
  rename leftovers `folder`/`changed`; renamed in tests, `changed` read through one
  helper, and four keep rows added to `renames.tsv`.

## Refusals of `queue replace`

| code | exit | when |
|---|---|---|
| `no-job` | 3 | no job holds the id |
| `job-ended` | 3 | the job has ended |
| `job-running` | 3 | the job is launching or running (also when it launched while replace waited for the lock) |
| `replace-kind` | 2 | `--brief-file` on a command job, `--command` on an agent job, or a fork base's build job |
| `argv-without-command` | 2 | an argv after `--` with no `--command` |
| `watcher-needs-command` | 2 | `--watcher` on an agent job |
| `replace-tie` | 3 | `--round`/`--stage`/`--step` differing from the job's round step (or any on a job with none), or a new brief whose rounds line names another build |
| `after-its-own` | 3 | `--after` names the job itself, in any case |
| `after-cycle` | 3 | the new `--after` jobs wait, in turn, on the job |
| `replace-takes-no-id`, `-again`, `-chain`, `-declaration`, `-handoff-of`, `-urgent`, `-level`, `-rank` | 2 | a flag that is no setting of a queued job |
| `fixer-in-queue` | 3 | the new brief makes it a second fix job of a build |
| `busy` | 75 | the lock is held past `tick.SETTLE_WAIT_S`, or the row changed between the checks and the write (a `queue first` rank aside) |
| `no-brief` | 2 (none given) / 3 (unreadable, empty) | as `queue add` |
| `no-argv` | 2 | as `queue add` |
| add's settings refusals | add's (3 unless add says otherwise) | `bad-value`, `needs-one-harness`, `no-entry-accepts`, `wall-clock-under-run-limit`, `no-tier-model`, `round-cwd`, `not-a-build-job`, `pre-merge-needs-git`, `no-cwd`, `no-notify`, preset and base-brief refusals, `too-large` |

## Each flag of `queue add` and the side it went on

Shared settings table (`cli.setting_flags()`, declared once, taken by both `add` and
`replace`): `--harness`, `--model`, `--effort`, `--cwd`, `--add-dir`, `--target`,
`--work`, `--after`, `--pre-merge`, `--one-per`, `--notify`, `--notify-on`, `--preset`,
`--run-limit-s`, `--run-limit-calls`, `--max-budget-usd`, `--hand-in-root`,
`--stop-at-commit`, `--keep-open`, `--wall-clock-s`, `--no-reuse`, `--watcher`, `--base`.

Both, outside the table: `--brief-file`, `--command` with `-- ARGV`, `--round`,
`--stage`, `--step` (replace takes them only equal to the job's own), `--json`.

Add only, refused by replace with `replace-takes-no-<flag>` (exit 2): `--id`, `--again`,
`--chain`, `--declaration`, `--handoff-of`, `--urgent`. `--level` and `--rank` are
refused the same way; `queue add` in this install has neither.

Replace only: `--fresh`, and the positional `JOB`.

## Decisions and readings

Each with its weight and whether it forecloses anything.

1. `queue replace`'s words are split at the first `--` in `cli.parse` (argparse's
   remainder would swallow flags after JOB). Minor; forecloses nothing.
2. `--fresh` is kept as the setting `fresh_after_runs` holding the job's run count when
   it was given; the run after that count starts without a hand-off, also on a relaunch
   with the same request id. A replace without `--fresh` drops it; `--again` does not copy
   it. Minor; forecloses nothing.
3. A flag sets a setting and clears none (`--watcher` keeps `one_per`; `--base` and
   `--no-reuse` drop each other only because they exclude each other). Major: clearing a
   setting by replace needs new flags later; nothing here prevents adding them.
4. A round step's job is not read from rounds again; its folder, step and stored tier
   stay, and the kept tier is judged against a new harness or model. Minor.
5. Round flags equal to the job's own are accepted; differing ones are `replace-tie`
   exit 3 (a job keeps its build). A new brief's rounds line is held to the job's round
   step, else to the old brief's line; a new brief with no line where the old had one is
   taken with the `no-build-line` warning. Minor.
6. The lock is `tick.lock_path` waited for `tick.SETTLE_WAIT_S`, as given; a timeout is
   `busy`, exit 75. Minor.
7. Compare-and-write: a changed `first_rank` alone is kept and the replace written; any
   other change to state, brief, settings, runs or the columns leaves the row unwritten,
   `busy`. Minor.
8. `settings_changed` lists changed settings keys, without `first_rank`, plus `work` and
   `notify` when those columns change; the `harness` and `cwd` columns are not listed by
   name. Minor.
9. Unknown settings keys stay (tested with `level` and `requeue_at`). Minor.
10. `--pre-merge` on a job that has run is kept with a warning. Minor.
11. `--level`/`--rank` refused with a hint naming `moxi rounds mark ROUND B<n> --level
    LEVEL --reason TEXT`, noting this install lacks it. Minor.
12. Replace keeps `pulled`; the tick's pull, matching by brief digest, neither queues the
    step again nor removes the replaced job (tested). Minor; a lead who wants the pull to
    track the new brief removes and lets the pull add again.
13. `add`'s behaviour is unchanged: its settings checks moved into shared helpers, its
    hints and the fixer-in-queue wording are untouched, its `_preset_ok` call line is the
    same.

## The hold/release window

`queue hold` and `queue release` read the row and write the whole settings back through
`update`, without the lock and without a compare. A replace that lands between hold's
read and its write (the milliseconds hold spends reading events and building notices)
has its settings overwritten by hold's older copy; the new brief stays. Replace itself is
safe the other way round: a hold that lands first makes replace's write refuse `busy`.
What would close it: hold and release compare the row as `queue_store.replace` does, or
merge `held_from` into the row's current settings inside the update transaction.

## Things the lead must know

- When the other open branch that changes `_preset_ok`'s call lands, replace's
  `_preset_ok` call in `queue.py` (`_plan_replace`) needs the `target` argument as well.
- `packages/moxi-dev/renames.tsv` gained four keep rows (outside the package):
  - `cli.py`: `"metavar": "NAME", "help": "the comms name told of its end and a cut-off; "` keep `NAME`
  - `queue.py`: `"waiting_after": waiters, "changed": event.detail["settings_changed"],` keep `changed`
  - `test_queue_replace.py`: `assert set(data) == {"outcome", "job", "position", "waiting_after", "changed",` keep `changed`
  - `test_queue_replace.py`: `return data["changed"]` keep `changed`
- Test files owed by the lead on Windows and macOS: `tests/test_queue_replace.py`,
  `tests/test_queue_store.py`, `tests/test_tick.py`, `tests/test_command_queue.py`. No
  other test file changed.
- Known sandbox findings, not this build's: deptry `_wmi` in
  `packages/moxi-dev/tests/test_kit.py`; the Playwright Chromium build mismatch.

## What did not fit

Nothing of the asked scope was left out. Not built, as asked: putting failed jobs back,
levels and ranks, lane sharing, a queue page button, add's fixer-in-queue wording.

## Real command run

Fresh temporary home, a presets file with one rotation entry, the queue switch as
shipped (off), no harness started. Paths and the user name are replaced by `<temp>` and
`<user>`.

```
presets file: moxi/config/launcher/presets.toml
queued j1 (work build, any harness); 0 ahead of it
queued j2 (work build, any harness); 1 ahead of it
queued j3 (work build, any harness); 2 ahead of it
queued j4 (work build, any harness); 3 ahead of it
queued j5 (work build, any harness); 4 ahead of it
queued w (work build, any harness); 5 ahead of it
--- list before
entries:
  claude  claude, in rotation, running 0 of 1, unread, wall clock 14400 s
running: 0 of 4 in the command count
  none
waiting:
  j1  waiting, position 1 of 6, work build, any harness
  j2  waiting, position 2 of 6, work build, any harness
  j3  waiting, position 3 of 6, work build, any harness
  j4  waiting, position 4 of 6, work build, any harness
  j5  waiting, position 5 of 6, work build, any harness
  w  waiting, position 6 of 6, work build, any harness
ended:
  none
--- replace
replaced j3: kept place 3, chain j3, 1 job(s) waiting after it
exit 0
--- list after
entries:
  claude  claude, in rotation, running 0 of 1, unread, wall clock 14400 s
running: 0 of 4 in the command count
  none
waiting:
  j1  waiting, position 1 of 6, work build, any harness
  j2  waiting, position 2 of 6, work build, any harness
  j3  waiting, position 3 of 6, work build, any harness
  j4  waiting, position 4 of 6, work build, any harness
  j5  waiting, position 5 of 6, work build, any harness
  w  waiting, position 6 of 6, work build, any harness
ended:
  none
--- show
j3  waiting
  work build, any harness, chain j3, notify lead
  folder <temp>, added 2026-12-22 04:56:06 by <user>
  order: position 3 of 6, added order
  settings: effort high, one_per repo
  wall clock: 900 s, the job's own
  events:
    2026-12-22 04:56:06  j3  added  by <user>, work build, harness any
    2026-12-22 04:56:08  j3  replaced  by <user>, brief_was Do the work., settings_changed ['effort', 'wall_clock_s'], fresh False
  brief: Do the other work, with the findings.
```

## Publishing scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from
62b10f606dbd285d9f174c1478c2c3926502b0dd .` from the repo root: exit 0. It printed no
finding; its only output was uv building the workspace packages. Run again after this
section was written, on the final commit: exit 0. The diff was also read by hand for home
paths, machine names, user names, tokens and keys: none.
