effort: high

# Builds started and not landed, under `moxi rounds queue`

Start commit: `87d4d69cde5770602a1775846aa4f6ce2ec0c346` (the tip of origin/ci/main on
2026-12-22). Branch: `claude/cloud-qc-b1-queue-counts`. The start commit did none of
this: no module counted builds, and `moxi rounds queue` had no `--since` or `--json`.
Everything below is built here, in one commit.

Nothing needed an interface number, a config key, an event type or a stored format.
Nothing new is recorded.

## What was built, file by file

All in `packages/rounds`.

- `src/moxi_rounds/build_count.py` (new). `builds_of(name, events, project_lead=...)`
  folds one round's events into its builds in one pass: each `build.commissioned` with a
  stage starts a build; a build ends once, at the first of `finish.done`/`queue.landed`
  (landed), `build.dropped`, `round.closed`/`round.dropped` while open, or a new
  commission of its stage (all dropped, at that event's time). It keeps, per build, the
  newest time of an event of its stage, its newest build verdict, the round's lead and
  flow as they stand at the log's end, and the commission's `actor`. `read(settings)`
  calls `folders.homes` once, lists each project's rounds with `folders.slugs`, and reads
  each log once through `throughput.round_events(name, settings, home=..., unread=...)`.
  `count(logs, repo, members=..., since=..., now=...)` is pure: the builds of one repo by
  step, the number left at `since`, those added, landed and dropped since. `since_of`
  reads `--since`; `utc_now` is the command's one reading of now; `as_json` gives the
  object. Constants: `QUIET_HOURS = 12`, `SINCE_HOURS = 6`, `STEPS` in print order.
- `src/moxi_rounds/throughput.py`: `round_events` gains two keyword-only arguments,
  `home` (a `folders.Home` already worked out) and `unread` (a list). Without them it
  does exactly what it did. With `unread`, it reads the log as a round's log
  (`log.read_round`) and appends the error of a log that can't be read.
- `src/moxi_rounds/queue_view.py`: `count_lines(found)`, after the module's other
  functions; one sentence in the docstring; `UNREAD_SHOWN = 3`; `count_lines` added to
  `__all__`. `lines` is unchanged. `build_count` is imported inside `count_lines`
  (see "Found on the way").
- `src/moxi_rounds/cli.py`: only the verbs' list in the docstring, `_declare_queue`
  (`--since WHEN`, `--json`, and the help) and `_queue`.
- `tests/test_build_count.py` (new), `tests/test_throughput.py` (two tests of
  `round_events`, and `folders`, `NoLog`, `Unreadable` imported).
- `README.md`: the Commands row of `moxi rounds queue`, and a part of its own,
  "### Builds started and not landed", right before "### Throughput". `CHANGELOG.md`:
  one bullet, first under "## Unreleased".

No other file changed, in this package or any other. No `renames.tsv` row was needed.

## The readings, A to P

- **A, minor.** As given. What is recorded for a build is every event of its round's log
  whose `stage` is its stage, from its commission on, while it is open; quiet compares now
  with the newest `at` among them (the newest by time, not by log order). The queue file
  adds nothing. `QUIET_HOURS = 12` is a module constant; a second under 12 hours is not
  quiet, 12 hours is.
- **B, minor.** As given. One addition: with `unread`, the log is read by
  `log.read_round` rather than `log.read`. **The empty log:** `log.read` gives an empty
  list for an empty file, so `round_events` without the new arguments gives `[]` for it,
  as it did. `log.read_round` refuses an empty file (`Unreadable`, line 1, "is not there:
  the file is empty, and a round's log starts with the event that opened the round
  (round.opened)"), so with `unread` an empty log is named, with that reason, and left
  out. The same goes for a log that does not start with `round.opened`. No new function
  opens a round's log.
- **C, minor.** As given. One case the readings don't cover: a commission recorded after
  its round closed or was dropped is not counted at all (counting it as added would leave
  it neither left nor ended). None are on record.
- **D, minor.** As given: at or before WHEN is before; no upper bound.
- **E, minor.** As given. `left` counts builds with no end by log order; the four
  figures of the bridge come from `at` alone. A tested case (an ending stamped before its
  commission, WHEN between) prints `these don't add up` and exits 1.
- **F, minor.** As given. `_lead_changed` and `_flow_changed` are private to state.py and
  take a `State`, so build_count reads `lead.changed` and `flow.changed` by the same rules
  in a few lines (a change that names nobody, or with no flow or no steps, changes
  nothing; `round.opened` gives the first values), and the comment says so.
  `leads.chosen(own, project_lead)` picks the lead, with `Home.lead` of the round's own
  project; with neither, the commission's `actor`. `flows.has(steps, "design")` decides
  "only fixes"; steps that are not a list of objects read as not only fixing.
- **G, minor.** As given: members are `Queue.queued()`; a held member is not one; a
  member whose build is not open is counted nowhere.
- **H, minor.** As given. A length is `[1-9][0-9]*` then `m`, `h` or `d`, any case,
  counted back from now on aware UTC times (elapsed time). An ISO time goes through
  `throughput.since_of`, so one with no zone is UTC. A ruling's id, `0h`, `6`, `6 weeks`,
  an empty text, a time after now and a length past the calendar (`999999999d` and
  `99999999999d`, both `OverflowError`) are refused as `BadArgument` (exit 2) before
  `--resume`, `--drop-undelivered` or a lander start. **Nothing usable exists** in rounds
  or the core for lengths: `moxi.times` formats lengths (`duration`) and reads clock
  times (`read_local`, `parse_time_of_day`), and comms' `parse_duration` is not imported.
  build_count holds its own 3-line reader.
- **I, minor.** `build_count.utc_now()`, read once in `_queue`; tests replace it.
- **J, minor.** `times.near(since, now=now, say_today=True)`, both as epoch seconds, with
  the command's now, so "today" is the command's today. Same form with or without
  `--since`.
- **K, minor.** As given. One addition: the count of the rest of the unreadable logs says
  `1 more log` in the singular.
- **L, minor.** As given. The line for a project: `not counted: KEY, its rounds folder
  can't be worked out: <problem>`; it counts among the three. In JSON, `unread` holds the
  bare reason (`line 3 does not parse as JSON`); the line adds `its log can't be read:`.
- **M, minor.** As given. The JSON key of a build's round is `write.ROUND` (`"round"`);
  the dataclass field is `round_name` (see "Found on the way"). `added_by` of a build is
  null only if its commission recorded no actor, which a readable log can't hold.
- **N, minor.** As given: exit 2 and the queue file unchanged, checked byte for byte.
- **O, minor.** As given: `--repo KEY` of a project that is not a queue project prints its
  queue (empty) and its figures.
- **P, minor.** As given. The logs are read once before the loop over repos. If the
  projects list can't be read, every repo's own queue lines are still printed, with no
  figures, and the error is raised after them (exit 1, the error's code). With `--json`
  it is raised at once.

None of these forecloses anything I can see; the JSON object can take more keys.

## Found on the way

- **A circular import that only the real command showed.** queue_view.py imported
  build_count at the top; build_count reaches `next_step`, which imports queue_view, so
  `moxi rounds queue` failed with "partially initialized module 'moxi_rounds.next_step'".
  The tests imported modules in another order and passed. Now `count_lines` imports
  build_count inside the function, with a `TYPE_CHECKING` import for the annotation.
  The static check's names step also caught it (it imports `moxi_rounds.api`).
- **The renames step and `round`.** renames.tsv renames `api.round` to `round_data`, so a
  `.round` attribute or a `"round"` string anywhere in rounds is a leftover. The build's
  field is `round_name`, and the JSON key and the tests' queue events use `write.ROUND`.
  No `keep` row was needed.
- **The shown-time step** read `{a} - {b} - {c}` in the bridge as a date: that line
  carries `# noqa: MX7 -- a sum of counts, not a time`.
- **`__all__` of queue_view.py** is unsorted and not marked. `count_lines` went in at its
  sorted place among the later entries, which rewrapped the list's two lines. The open
  build that changes queue_view.py may meet this.

## Tests added, and what each proves

tests/test_build_count.py (56 tests with the parametrized cases). Every one uses made-up
rounds and a fixed now (2026-12-22T18:00Z unless said).

- `test_each_step_holds_one_build_and_the_left_line_names_all_five`: every step with one
  build; the whole `left:` line; each build in exactly one step, the five summing to left.
- `test_one_build_left_is_said_in_the_singular`: `1 build`, all five steps with zeros.
- `test_a_member_waits_to_land_whatever_its_verdict_and_however_quiet`: a member with a
  fold-first verdict, and one quiet for 20 hours, are waiting to land.
- `test_a_quiet_build_is_quiet_whatever_its_verdict`: fold-first or publishable and quiet
  reads quiet.
- `test_the_newest_verdict_says_whether_a_build_is_being_fixed_or_in_checks`: publishable
  after fold-first is in checks, the other way round being fixed.
- `test_quiet_starts_at_twelve_hours_to_the_second`: a second under 12 hours is building,
  12 hours is quiet.
- `test_an_event_of_another_stage_or_of_the_round_keeps_no_build_from_quiet`, and
  `test_any_event_of_the_builds_stage_after_its_commission_keeps_it_from_quiet`.
- `test_a_build_held_aside_goes_by_its_verdict`: a `hold` member is not in `queued()` and
  reads in checks by its verdict.
- `test_a_stage_commissioned_again_after_a_drop_is_two_builds`, and
  `test_a_stage_commissioned_again_while_open_drops_the_first_build_then`.
- `test_an_open_build_of_a_round_that_ends_is_dropped_then_and_a_later_landing_is_nothing`
  (round.closed and round.dropped).
- `test_a_build_lands_once_at_its_first_landing` (finish.done then queue.landed, and the
  other way round).
- `test_a_planned_stage_and_a_verdict_on_a_design_are_in_no_figure`;
  `test_a_build_in_another_repo_is_not_this_repos`.
- `test_rounds_that_only_fix_are_those_whose_flow_has_no_design_step_now`: a fix round,
  a small round, one moved small to fix, one moved fix to full.
- `test_a_build_is_added_by_its_rounds_lead_now_else_the_projects_else_its_commissioner`:
  own lead, one changed later (and a change naming nobody ignored), the project's, the
  commission's actor.
- `test_a_build_in_the_queues_repo_from_another_projects_round_is_added_by_that_projects_lead`:
  through `cli.main`, text and JSON.
- `test_the_bridge_adds_the_builds_left_then_to_those_added_less_landed_and_dropped`:
  builds on each side of WHEN, one exactly at WHEN, one added and landed since, one added
  and dropped since, one begun and ended before: `(3 + 3 - 2 - 1 = 3)`.
- `test_a_bridge_that_does_not_add_up_says_so_prints_every_line_and_exits_1`: text exits
  1 with every line; JSON `adds_up` false, exit 1.
- `test_a_project_with_no_builds_says_none_are_left_and_sums_zeros`.
- `test_logs_that_cant_be_read_are_named_and_left_out_and_the_rest_counted`: a bad line,
  an empty log, and one that can't be opened (`log.read_round` replaced for that path, so
  no file permissions are used); exit 0.
- `test_five_logs_that_cant_be_read_give_three_lines_and_the_count_of_the_rest`: three
  lines and `2 more logs`; all five in JSON.
- `test_a_project_with_no_rounds_dir_to_use_is_named`: a `NoFolder` from `folders.homes`.
- `test_a_projects_list_that_cant_be_read_is_an_error_after_the_queues_lines`.
- `test_since_takes_an_iso_time_utc_with_no_zone_or_a_length_back_from_now`: `Z`, an
  offset, no zone, `90m`, `6h`, `6H`, `2d`, and left out equal to `6h`.
- `test_since_refuses_anything_else_before_anything_is_changed_or_started`: a ruling's id
  (built from its parts), `0h`, `6`, `6 weeks`, empty, a time after now, two lengths
  past the calendar; exit 2, nothing printed, a paused queue still paused byte for byte,
  no lander started.
- `test_a_length_is_counted_back_in_elapsed_time_across_a_clock_change`:
  America/Chicago, now 2026-11-01T12:00Z, `--since 6h` is 06:00Z and reads `today 1:00
  AM`; now 2026-03-08T12:00Z reads `today 12:00 AM`.
- `test_the_since_line_follows_the_clock_setting`: `Dec 21 6:08 PM` and `Dec 21 18:08`,
  set through the core's config (`moxi_dev.testing.time_settings`).
- `test_json_is_one_object_of_the_figures_and_starts_no_lander`: stdout parses as one
  object; a member waits, no lander runs, and none is started; the keys of reading M;
  each list in order; the numbers equal the text lines'.
- `test_json_is_refused_with_a_change_to_the_queue` (`--resume`, `--drop-undelivered`).
- `test_json_with_no_queue_project_lists_no_repo`;
  `test_repo_names_a_project_that_is_not_a_queue_project`.
- `test_two_queue_projects_each_get_their_figures_from_one_read_of_every_log`: text and
  JSON; each log read once (`log.read_round` counted per path), `folders.homes` once,
  `folders.home` never.
- `test_the_figures_start_no_process_and_read_no_git`: `subprocess.Popen` and
  `gitreads.Git` replaced by stand-ins that fail.
- `test_the_queues_own_lines_stand_unchanged_above_the_figures`: the output starts with
  exactly `queue_view.lines` of the same queue.
- `test_the_figures_over_four_hundred_rounds_take_under_two_seconds`: 400 rounds of 125
  events written straight to files; `read` and `count`, best of three under 2 s.

tests/test_throughput.py:

- `test_round_events_reads_a_log_and_gives_nothing_for_one_that_cant_be_read`: without
  the new arguments: the events; `[]` for a missing round, a bad name, a bad line and an
  empty log.
- `test_round_events_takes_the_home_given_and_hands_over_why_a_log_cant_be_read`: with
  them: `folders.home` is not called; the bad line's `Unreadable` (line 2), the empty
  log's, and `NoLog` are handed over.

## Runs

Sandbox setup as instructed: uv with native TLS, tests as an ordinary user with umask
022, `UV_PYTHON=3.12` (3.12.3 here).

- New and neighbouring files, `-n 4`: test_build_count, test_throughput, test_lander,
  test_queue_join, test_queue_batch, test_queue_telling, test_times: **364 passed** in
  85.5 s. The existing queue, `queue_view.lines` and throughput tests are unchanged and
  green.
- The whole suite of packages/rounds, `-n 4`: **8515 passed, 68 failed, 5 skipped**,
  wall 735 s. All 68 failures are in tests/test_rule.py (`moxi rounds rule ROUND Q1` fails
  to parse: "unrecognized arguments: Q1"). The same 68 fail at the start commit with my
  changes stashed (68 failed, 99 passed): this sandbox's Python 3.12.3 argparse, not this
  build.
- Browser tests, `pytest -m browser` with `PLAYWRIGHT_BROWSERS_PATH` a folder of symlinks
  named for build 1248 onto the installed 1243: **139 passed** in 213 s.
- The timing test, run five times under `-n 2` (with four neighbours): best of three each
  run 0.22 s, 0.22 s, 0.22 s, 0.22 s, 0.22 s (all tries: 0.22/0.22/0.23, 0.22/0.23/0.23,
  0.24/0.22/0.34, 0.22/0.22/0.22, 0.23/0.32/0.36 s); all passed.
- `uv run --locked moxi-dev check --static`: **exit 0** (tags, refs, names, ruff, renames,
  release, pronouns, machine, times, reads all pass). Its first run found the circular
  import, a test name with "folder", the `round` leftovers, the bridge's MX7 and a
  parameter named `actor`; all fixed.
- `uv run --locked moxi-dev check --only lint`: exit 1, only from moxi-dev's known
  deptry `_wmi` finding in packages/moxi-dev/tests/test_kit.py. rounds' lint passes
  (contracts kept, no dependency issues).
- `moxi publishing scan --ci --rev HEAD --from 87d4d69cde57... .` over the build commit:
  **exit 0**, no findings (it printed nothing but uv's two deprecation warnings). It is
  run again over both commits before the push. My own read of the diff finds no home
  path, machine name, user name, token or key.

## The real command, in a scratch home

HOME, MOXI_HOME and every XDG folder in a fresh folder; two made-up projects, `demo` (a
queue project, lead `demo-lead`) and `other` (no lead); rounds written as files; one
member joined. A stand-in process held `demo`'s lander lock while the commands ran, so
no lander was started. The zone there is UTC, 24-hour clock.

```
$ moxi rounds queue   (exit 0)
queue of demo
lander: running
  1. demo/tidy-names B4 at cccccccccccc
left: 6 builds started and not landed: 2 building, 1 being fixed, 0 in checks, 1 waiting to land, 2 quiet
since today 01:03: 5 added, 1 landed, 1 dropped (3 + 5 - 1 - 1 = 6)
  added by: architect 3, demo-lead 1, someone 1; 1 of them in rounds that only fix

$ moxi rounds queue --since 2d   (exit 0)
queue of demo
lander: running
  1. demo/tidy-names B4 at cccccccccccc
left: 6 builds started and not landed: 2 building, 1 being fixed, 0 in checks, 1 waiting to land, 2 quiet
since Dec 20 07:03: 9 added, 2 landed, 1 dropped (0 + 9 - 2 - 1 = 6)
  added by: architect 4, demo-lead 3, someone 2; 3 of them in rounds that only fix
```

`moxi rounds queue --json` (exit 0), the whole object, for a later reader:

```json
{
  "computed": "2026-12-22T07:03:25Z",
  "repos": [
    {
      "repo": "demo",
      "since": "2026-12-22T01:03:25Z",
      "left": 6,
      "left_at_since": 3,
      "adds_up": true,
      "steps": {
        "building": [
          {"round": "demo/tidy-names", "stage": "B2", "commissioned_at": "2026-12-22T02:03:23Z", "ended_at": null, "added_by": "architect"},
          {"round": "other/shared-lib", "stage": "B2", "commissioned_at": "2026-12-22T05:03:23Z", "ended_at": null, "added_by": "someone"}
        ],
        "being_fixed": [
          {"round": "demo/tidy-names", "stage": "B3", "commissioned_at": "2026-12-22T03:03:23Z", "ended_at": null, "added_by": "architect"}
        ],
        "in_checks": [],
        "waiting_to_land": [
          {"round": "demo/tidy-names", "stage": "B4", "commissioned_at": "2026-12-22T04:03:23Z", "ended_at": null, "added_by": "architect"}
        ],
        "quiet": [
          {"round": "other/shared-lib", "stage": "B1", "commissioned_at": "2026-12-21T01:03:23Z", "ended_at": null, "added_by": "someone"},
          {"round": "demo/fix-flake", "stage": "B1", "commissioned_at": "2026-12-21T11:03:23Z", "ended_at": null, "added_by": "demo-lead"}
        ]
      },
      "added": [
        {"round": "demo/tidy-names", "stage": "B2", "commissioned_at": "2026-12-22T02:03:23Z", "ended_at": null, "added_by": "architect"},
        {"round": "demo/tidy-names", "stage": "B3", "commissioned_at": "2026-12-22T03:03:23Z", "ended_at": null, "added_by": "architect"},
        {"round": "demo/fix-flake", "stage": "B3", "commissioned_at": "2026-12-22T04:03:23Z", "ended_at": "2026-12-22T06:03:23Z", "added_by": "demo-lead"},
        {"round": "demo/tidy-names", "stage": "B4", "commissioned_at": "2026-12-22T04:03:23Z", "ended_at": null, "added_by": "architect"},
        {"round": "other/shared-lib", "stage": "B2", "commissioned_at": "2026-12-22T05:03:23Z", "ended_at": null, "added_by": "someone"}
      ],
      "added_by": {"architect": 3, "demo-lead": 1, "someone": 1},
      "added_in_fix_rounds": 1,
      "landed": [
        {"round": "demo/fix-flake", "stage": "B2", "commissioned_at": "2026-12-21T21:03:23Z", "ended_at": "2026-12-22T05:03:23Z", "added_by": "demo-lead"}
      ],
      "dropped": [
        {"round": "demo/fix-flake", "stage": "B3", "commissioned_at": "2026-12-22T04:03:23Z", "ended_at": "2026-12-22T06:03:23Z", "added_by": "demo-lead"}
      ],
      "unread": []
    }
  ]
}
```

(The command prints it with `indent=2`, one key a line; the builds are folded onto one
line each here to keep it short. `other/shared-lib` is a round of the project `other`
whose builds B1 and B2 are in `demo`'s repo; with no lead on the round or its project,
they are added by the commission's actor.)

**Time over a large store**, in the same kind of scratch home: 400 rounds, 100.4 MB of
logs, the largest 31.0 MB. `moxi rounds queue --repo demo`, three runs each:

- with the figures: 0.91 s, 0.83 s, 0.87 s;
- at the start commit, without them (a `git worktree` of 87d4d69 in a folder of my own,
  its `packages/rounds/src` put first on `PYTHONPATH`, confirmed by `moxi_rounds.__file__`;
  the worktree was removed by its full name afterwards): 0.69 s, 0.29 s, 0.38 s.

So the figures add about 0.5 s over 100 MB, the whole command under 1 s.

## Owed by the lead

- Windows and macOS runs of tests/test_build_count.py, tests/test_throughput.py and
  tests/test_lander.py (test_lander.py is unchanged; no other test file changed). The new
  tests write logs as bytes with `\n`, name no path separator, and use no file
  permissions (the log that can't be opened replaces `log.read_round` for one path).
- The test_rule.py failures above are this sandbox's; they should pass on a newer 3.12.

No deploy step: no config, setting or store migration.

## For the lead before the local checks

- `queue_view.py`'s `__all__` was rewrapped where `count_lines` went in; the other open
  build in that file may meet it there. My README part is its own heading, and my
  CHANGELOG bullet is the first under "## Unreleased"; no other line there changed.
- `round_events` with `unread` reads by `log.read_round`, so an empty log or one that
  doesn't start with `round.opened` is named as unreadable by the new figures, while
  `throughput.load` (which passes neither argument) reads as before.
