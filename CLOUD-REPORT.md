# B30 build report: what the run queue uses isn't listed

Five slices on branch `claude/cloud-build-hd-b30`, base `f98e33c3c` (no slice of this
stage was on it). One package changed: launcher. Every run below was made in this cloud
sandbox: Linux, 4 cores, Chromium only. Commit messages carry no trailers and end in
`[skip ci]`, as this session was told.

## S1: the mark on a launch's row

Commit `57a842033` (`launcher: record on each launch's row whether the run queue made it`).

What it built:
- `waiter.QUEUED` (`"queued"`), `waiter.is_queued(values)` and `waiter.QUEUED_SQL`, beside
  `waiter.BOUND`: the mark when it is true or false, else, for a row from before the mark,
  whether the row holds a wall-clock bound. One reading, in Python and in SQL.
- `api._recorded`: a fresh launch writes `queued` from `LaunchRequest.queued` (true or
  false, always). A replay (relaunch, resume, fork, by hand or by a child) writes
  `waiter.is_queued(request.row.values)`, so it keeps the row's word, and works it out from
  the bound where the older row has none. The replay still drops the bound itself.
- The api module text says it under "The queue's mark".

Tests: new `tests/test_queued_mark.py` (27): a terminal and a headless launch by the queue
and by hand; a launch by hand with a wall-clock bound is not the queue's; relaunch then
resume keep the mark both ways and drop the bound; a fork by hand keeps it both ways; a
headless fork by hand with `wall_clock_s=600` keeps a by-hand row's false; a child's fork
keeps its parent's mark both ways; a queue reuse fork is the queue's; a resume, relaunch
and fork of a row from before the mark write true where it held a bound and false where it
held none; `is_queued` against `QUEUED_SQL` on 11 value shapes. `tests/test_slot.py`: a
queued slot launch records true and one by hand false.

Runs: whole non-browser launcher suite at the S1 tree, `-n 2`: **15155 passed, 14
skipped**, 865 s. ruff on the touched files and `moxi-dev check --only names
packages/launcher`: clean.

For the next slice: S1's `QUEUED_SQL` gave NULL, not 0, for a row with neither key (the
test then compared `bool()`); S2 caught it and fixed it with `COALESCE` and a test that
asks for exactly 0 or 1.

## S2: the rule in Python

Commit `3c1593f84` (`launcher: leave the setups a queue lane uses, and the queue's names,
off the lists`).

What it built:
- `presets.LISTED` and `Presets.is_listed(kind, name)`: the preset's own `listed` when it
  is a bool, else whether no `[rotation.*]` table names it as `preset`, in rotation or not.
  The one place that asks which setups a lane names.
- `_check_preset`: `listed` is checked for both kinds (a value not true or false is an
  error) and kept out of the values a launch reads, so `resolve` never takes it.
  `[defaults]` refuses it as an unknown key with no code of mine. `_typed_value` reads
  `true`/`false` text as the bool, so `presets set project NAME listed=true` writes a TOML
  bool.
- `agents_read`: `COUNTS`, one SQL condition with three parameters (the setups that say
  `listed = true`, those `is_listed` leaves out, the reader), stands in the `newest`
  subquery of the one query of `logged`; the `again` subquery adds `NOT QUEUED_SQL`.
  `setups(found)` builds the two lists through `is_listed`. `gather` leaves unlisted seats
  and project presets out. `read` passes the presets it read. With the file unreadable both
  lists are empty, so the queue's launches stay out and the rest count.
- `pagehandlers.launches_of` leaves out the queue's launches (`waiter.is_queued`), so
  `/api/recents`, `/api/last` and its identities follow; `made_again` and Launches are
  unchanged. `/api/presets` and a save's answer carry `listed` on each preset
  (`page.PRESET`); `page.PRESET_VALUES` takes `listed` as a string, as every preset value
  is sent.

Tests (`tests/test_agents_read.py` unless named), one per row of the design's table and
the rest of its list:
- `test_a_setup_no_lane_names_is_listed_with_its_names_and_those_launched_through_it`
- `test_a_setup_a_lane_names_and_the_names_the_queue_starts_are_not_listed`
- `test_a_lane_counts_while_its_table_is_in_the_file_in_rotation_or_not`
- `test_listed_true_keeps_a_lanes_setup_and_the_names_the_queue_starts`
- `test_listed_false_leaves_a_setup_out_with_a_lane_or_none[lane, no-lane]`
- `test_a_listed_seat_keeps_a_name_of_a_setup_that_isnt_listed_without_its_line`
- `test_a_name_the_person_launched_through_a_setup_that_isnt_listed_stays`
- `test_a_job_the_person_queued_is_not_their_own_launch_and_the_same_setup_by_hand_is`
- `test_an_agents_launch_through_a_setup_that_isnt_listed_gives_no_name`
- `test_a_setup_that_isnt_listed_and_was_never_launched_gives_no_name`
- `test_a_setup_no_lane_names_and_never_launched_gives_its_first_name_and_associated`
- `test_a_setup_only_a_queued_job_names_is_listed_and_the_queues_names_stay_out`
- `test_a_resume_relaunch_or_fork_of_the_queues_agent_by_the_person_stays_out[3]`
- `test_a_lane_taken_away_lists_its_setup_again_and_the_queues_names_stay_out`
- `test_a_lane_and_its_setup_both_taken_away_leave_the_queues_names_out`
- `test_a_lane_that_names_a_seat_leaves_it_out_and_listed_true_keeps_it`
- `test_a_presets_file_that_cant_be_read_leaves_the_queues_names_out`
- `test_a_row_from_before_the_mark_is_read_by_its_wall_clock_bound`
- `test_again_is_never_a_launch_of_the_queues`
- `test_listed_is_no_launch_setting_and_a_value_not_true_or_false_is_an_error`
- `test_the_rule_reads_the_log_in_as_many_queries_however_many_names_it_holds[3, 300]`
- `test_the_log_read_with_lanes_set_is_one_pass_over_a_large_log` (15,000 launches, bound
  2.0 s)
- `test_a_running_queue_agent_keeps_its_line_while_all_agents_leaves_its_name_out`
- `test_the_page_sets_and_clears_listed_and_another_edit_keeps_it`,
  `test_the_page_is_refused_a_listed_that_is_not_true_or_false`
- `tests/test_page_last.py`:
  `test_recents_and_the_last_launch_leave_out_the_queues_and_launches_keeps_them`
- `tests/test_cli.py`: `test_presets_list_shows_every_setup_listed_or_not`,
  `test_presets_set_writes_listed_as_true_or_false`,
  `test_presets_set_refuses_a_listed_that_is_not_true_or_false`
- `tests/test_page_launch.py`: `LISTED` added to the pinned `readers` set.

Runs: whole non-browser suite, `-n 2`: 15186 passed, 1 failed, 14 skipped, 860 s. The
failure was the pinned `readers` set; fixed, together with the switch of `listed` to a
string field, then `test_page_launch.py`, `test_agents_read.py`, `test_page.py`,
`test_page_last.py`, `test_cli.py` and `test_presets.py` again: 1726 passed. ruff and
names clean.

## S3: the lane commands' lines and --json

Commit `8253e8dce` (`launcher: say what setting or removing a lane took off the lists`).

What it built: `rotation.Listing` (`unlisted`, `listed_again`, `lines()`) and
`rotation.listing(found, rotation_after)`, which compares `is_listed` over the file's
presets before and after. `rotation.save` puts it on `Saved.listing`; `rotation.remove`
now returns `Removed(entry, listing)` (its one caller, the CLI, follows). `presets set
rotation` and `presets remove rotation` print the lines after their own; `--json` has
`unlisted` and `listed_again`. The CLI's text names it.

Tests (`tests/test_rotation.py`): setting a lane prints the design's line;
repointing prints what left and what came back, for a project preset and a seat; removing
prints what is listed again; `max_running`, `in_rotation` and `accepts` changes print
neither; a lane on a preset with its own `listed` (true or false) moves no list; the
`--json` of set, repoint, a `max_running` change and remove; an unchanged save's listing is
empty.

Runs: `test_rotation.py`, `test_cli.py`, `test_queue.py`, `test_run_limit.py`: 369
passed. ruff and names clean.

## S4: the page

Commit `44f7f9a64` (`launcher: hide unlisted presets in the palettes and name each lane's
setup on the queue`).

What it built:
- `panel.ts`: `Preset.listed`, false only where `/api/presets` says so.
- `preset-model.ts`: `paletteOrder` keeps the listed presets, so `paletteRows` (the box's
  two preset lists) and `facts-model.ts` (a project's page) follow. Nothing else filters.
- `sheet-model.ts`: `LISTED`, `listedField()` and a `Listed` line last in `leadLines`
  (`Not set`, `Yes`, `No`); `Yes`/`No` send `"true"`/`"false"`, `Not set` and Clear clear
  it, an untouched held value is sent again as it is, a harness change keeps it, and the
  count never sends it. `prompt.ts` is unchanged: its generic line draws it, after the
  names line and Start from.
- `queue-model.ts`: `laneSetup(entry)` gives the setup and `box/edit-preset/NAME` or
  `box/edit-seat/NAME` (through ui's `boxRoute`), `NO_SETUP`, `LANES_UNLISTED`.
  `queue.ts` draws `setup <name> Edit` on each lane's row, `no setup` for none, and the
  line under Rotation.
- The built page files under `src/moxi_launcher/web/` came from `npm run build`.

Tests: `presets.test.mjs` (the palettes leave out what isn't listed; an older server's
presets read as listed; with no other project preset the list has no row);
`sheet.test.mjs` (the Listed line sets, clears and keeps the field; two tests that list the
lead lines gain `listed`); `queue.test.mjs` (`laneSetup` and the words);
`tests/test_browser_queue.py`:
`test_each_lane_names_its_setup_and_edit_opens_that_setups_sheet[project-preset, seat]`
(Edit opens that sheet at its address, its Listed reads Not set) and
`test_the_queue_with_lanes_and_their_setups_renders_whole` (marked `render`).

Runs: `npm test --workspaces --if-present`: 14 workspaces, 0 failed (launcher 733).
`npm run check`: types and built files match. `moxi-dev stamp`: pass. The launcher's whole
browser suite in Chromium, three parts of files at `-n 2`: **257 passed** (948 s), **193
passed** (640 s), **160 passed** (513 s): 610 in all.

Pictures: none made here (no render set can be made in this sandbox). The pages that
changed are the queue block on the Modules page, the side sheet (its new Listed line) and
the box's preset lists (fewer rows where lanes are set).

## S5: docs

Commit `84dc0f1fb` (`launcher: document listed, what the lists leave out and the queue's
setups`). README: a "Listed" paragraph under "Presets"; the
`/api/agents` paragraph says what is left out and why, `again` never the queue's, the rule
being a condition in the one query; the Agents row's paragraph drops "about 20 ms on
14,000 launches" for what holds on a real log and says the row keeps its tiles while a
read is out; the `queue` block's paragraph names each lane's setup and Edit, the line
under Rotation, and the lane commands' lines with an example and `--json`. CHANGELOG: one
entry at the top of Unreleased.

Runs at the S5 tip: the whole non-browser launcher suite, `-n 2`: **15201 passed, 1
failed, 10 skipped**, 857 s. The failure is
`test_waiter.py::test_the_waiter_records_the_harness_and_itself_and_writes_the_end`, a test
this build doesn't touch that waits on a process (exit 0 where 3 was looked for, the
harness still alive 2 ms in): it passed alone and five times more under `-n 2`, and it
passed in the base run and the S1 and S2 runs, so it is not red at the base; I read it as
this sandbox's load. `moxi-dev check --static`: exit 0 (refs, names, ruff, pronouns,
machine, times, reads, starts pass). `moxi-dev check --only lint`: sync and lint pass.
Five repeats under `-n 2` of the tests I added that wait or are timed (the 15,000-launch
read, the 3-or-300 query count, `test_queued_mark.py`, the slot mark, the three queue
browser tests): 45 and 4 passed each time.

## Decisions the design left open

- **Where the mark's reader lives**: `waiter` (beside `BOUND`), not `api` or `store`. Light:
  `api`'s `__all__` is pinned by tests and `store` doesn't know the bound. Forecloses
  nothing.
- **`listed` reaches a launch nowhere**: `_check_preset` checks it and drops it from the
  checked values, rather than passing it on as a seat's `home` is passed. Light; the same
  outcome the design asks for.
- **`listed` on the page is a string field** (`"true"`/`"false"`), as every preset value
  the page sends, read as the bool by `_typed_value`. A bad value is the check's refusal,
  not a 400. Light.
- **The listed-again line's words**: "`<where>` is listed again on Home, in the launch box
  and in All agents: no lane uses it now". The design gives only the unlisted line. Light;
  wording only.
- **`rotation.remove` returns `Removed`** (entry and listing) instead of the entry. Its one
  caller is the CLI. Light.
- **A lane naming something that is no preset** shows `setup <text>` with no Edit; `no
  setup` only when it names none. Light.
- **Listed's place in the sheet**: last of the lead lines, so `prompt.ts`'s fixed set of
  head rows draws it after the names line and Start from. Light; a later change to
  `prompt.ts` can move it.

No switch is added (nothing is off by default), and no deploy step is needed.

## The cloud session

- **The notes copy**: `/home/user/moxi-notes`, beside the checkout; 785M, 38,012 files.
  Its clone was made before the session started, so its time can't be told. Read:
  `notes/designs/home-design/cloud-prompt-b30.md`, `brief-b30-build-1.md`,
  `base-b30-1.md` (its sections compared with the brief: the same commission),
  `note-b30.md`, `slices-b30.txt`, `design.md` (sections 4.1 to 4.4, 8's B30 entry, the
  `[[stage]]` B30 and the R21 to R24 traces), `lead-notes.md` (the "queue setups"
  section), `b28-build.md` (its head, for the report's shape), `queue-hd-b30-vb1.md`
  (its head). No file I was sent to was missing; the brief's "module-shaping skill" and
  "commit skill" are not files of the copy (see below).
- **Not possible here**: the `moxi rounds` commands (claim, next, check, merge-target,
  finish, switch); mini-2 (Windows) and mac-1 (macOS); `moxi repo rules` and its
  Commit-Check trailer (commits carry none, last line `[skip ci]`); the commit and
  module-shaping skills (CONTRIBUTING.md read instead: naming, keep-sorted lists, the
  CHANGELOG rule); Firefox and WebKit; a render set and a look at its pictures.
- **Installed or worked around**: `/etc/uv/uv.toml` native-tls, the `checker` user, uv and
  the CA bundle copied, tini (about 1 min in all); `npm ci` at the root as `checker` with
  the CA bundle (2 s); Chromium linked under `/home/checker/.cache/ms-playwright` as the
  revisions Playwright asked for (`chromium-1248`, `chromium_headless_shell-1248` to the
  preinstalled 1243; 2 min). One short pytest run of mine overlapped the base run while
  uv re-linked the workspace: the base run's 2 failures (`moxi ... not found on PATH`, a
  200 for 202) came from that and passed when run again; neither is red at the base.
- **Times (UTC)**: first command 2026-12-30 23:57:55; last code push 02:02; the report's push
  follows it, at about 02:05.
  Test and check runs took about 105 minutes of the wall time, most of it in the
  background while code was written: four whole non-browser suites of about 14.5 minutes,
  the browser suite's 35 minutes, and `check --static` 3 minutes.
- **Tokens** (taken 2026-12-31 02:02 UTC, from this session's transcript, each assistant
  message counted once): input 409, cache read 52,023,040, cache creation 353,121, output
  120,548, 217 requests.

## Hand-in

state: done
left: none
owed: the Windows run of the touched tests on mini-2: `uv run --locked python -m pytest packages/launcher/tests/test_queued_mark.py packages/launcher/tests/test_agents_read.py packages/launcher/tests/test_rotation.py packages/launcher/tests/test_page_last.py packages/launcher/tests/test_cli.py -n 2`
owed: the same run on mac-1 (macOS)
owed: the launcher's browser suite in Firefox and WebKit: `uv run --locked python -m pytest packages/launcher -m browser -n 2 --ui-browser firefox`, and the same with `--ui-browser webkit`
owed: the render set at the tip, and a look at its pictures of the queue block, the side sheet and the box's preset lists: `moxi-dev shots --since f98e33c3c` (or the round's render step)
owed: the scoped cloud check: `moxi rounds check moxi/home-design B30 --wait`

All five slices are built and committed: S1 `57a842033`, S2 `3c1593f84`, S3 `8253e8dce`,
S4 `44f7f9a64`, S5 `84dc0f1fb`. The tip's whole suites are green but for one waiter test
not touched here that passes on its own (S5's section). The brief's finish is the lead's to
queue; nothing of this build is in the tree uncommitted.
