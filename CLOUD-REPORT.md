effort: high

# Launcher: run queue walks jobs by urgency level — build report

- Start commit: `57c2770cb5f7aeb01bd796e4eb7d6e0f5a9f787f`
- Branch: `claude/cloud-ul-b7-launcher-levels`
- Build commit: `eb3b74982cad172c3c103682a24aea3da1541bd1` (one commit, packages/launcher only)
- This report is the second commit.

## What was built, file by file (packages/launcher)

- `src/moxi_launcher/levels_read.py` (new): the one place the launcher reads rounds'
  levels. `installed_api()` gives rounds' read API only when `modules.load("rounds",
  interface=11)` succeeds and the API has `levels` and `build_levels`. `tie_of(settings)`
  is the job's `(round, stage)` from `round_step` (no stage: no tie). `Reader(api)`
  reads `levels()` once and `build_levels()` once per round for every stage it is asked
  for, keeps each failure by cause, and gives each job a `Placed`: level name, order
  relative to the plain level, rank, parked (`as_set.runs == "never"`), read (or not),
  own (a job's own `--level`) and a note. Nothing decides by a level's name: order,
  `plain`, `runs` and `asks` decide.
- `queue_store.py`: `walk_key(job, levels=None)` is now (level order relative to plain,
  -rank, continuing before waiting, not urgent, unmoved after moved, first_rank, seq);
  with no levels it sorts as before. `walk_order`, `positions` and `write_first_ranks`
  take the placement; jobs that don't walk (parked, unread) get no position.
  `levels_unread(conn, cause, detail, text)` writes one `levels-unread` event per cause
  (once key) and one notice to the queue owner.
- `tick.py`: the pick orders by `_by_level` (one `Reader` per tick): parked jobs are
  skipped and their wait words (reason, waits-since) cleared with no event; unread jobs
  are skipped and each cause told once. `_waiting_bases` and the pull use the same
  reader. `listing()` sorts and numbers waiting jobs as the pick walks, adds the level to
  each row (`, priority/2`; nothing for the plain level at rank 0), a reason for
  passed-over jobs, and `level`, `rank`, `level_read`, `reason` to JSON rows.
- `queue.py`: `Asked.level`, `Asked.rank`; `--level/--rank` checked in `_level_of`
  (refusals `level-of-build`, `bad-rank`, `rank-without-level`, `level-needs-rounds`,
  `level-unread`, `no-such-level`, `level-never`, `level-asks`), one call right after
  each `if asked.urgent:` in `add` and `_add_command`. `add`'s "N ahead of it" counts as
  the walk does and adds a line when the build is parked or unread. `move_first` reads
  levels before its write. `show` prints `level: NAME, rank N (build R S)` (or own /
  unread forms) and `moved first (2nd)`; a passed-over job reads `order: <reason>, no
  position`. `level`/`rank` are no longer echoed in the settings line.
- `cli.py`: `--level LEVEL` and `--rank N` right after `--urgent`; `level=args.level,
  rank=args.rank` beside `urgent=args.urgent`; help and usage words.
- `api.py`: `stage_jobs` rows carry `level` (the level the walk takes the job at; None
  for ended jobs, jobs with no level read, or whenever rounds can't be read).
- `round_pull.py`: `pull(..., levels=None)` passes the tick's reader to `queue.add`.
- `module.py`: rounds' OPTIONAL words name the level walk (INTERFACES unchanged, 1–9).
- `pyproject.toml`: comment over the `rounds` extra names interface 11; no version or
  floor change.
- `README.md`: flags table, "Moving jobs to the front", "Urgent jobs", new "Urgency
  levels" subsection, interface 7 `level` key, verbs table rows.
- `CHANGELOG.md`: one bullet first under "## Unreleased".

Nothing outside packages/launcher changed (no `renames.tsv` row was needed).
queued_check.py, park.py, parks.py, page.py, pagehandlers.py, web/ and packages/rounds
are untouched. No setting, store step or log format change.

## Tests added or changed

`tests/test_queue_levels.py` (new, 35 collected): a `LevelRounds` stand-in (shipped
levels, a renamed set, per-round failures) plus one test through the real rounds.

- with_no_level_anywhere_the_walk_is_todays: no levels / None answers / old urgent
  give the pre-change order (compared to the old rule written out).
- list_show_and_add_print_the_same_lines_with_rounds_as_without: plain-level jobs read
  identically with and without rounds.
- the_key_puts_level_then_rank_then_group_urgent_first_and_added_order: the key order.
- the_levels_are_read_once_per_round_for_every_stage_asked: one `build_levels` per round.
- a_round_step_with_no_stage_ties_to_nothing.
- a_job_of_a_critical_build_added_last_launches_first.
- a_fix_job_added_with_its_build_walks_at_the_builds_level.
- the_check_job_the_tick_queues_walks_at_its_builds_level.
- a_tied_jobs_own_urgent_mark_orders_it_within_its_builds_level_only.
- a_parked_builds_job_is_never_picked_nor_told_a_stall_and_shows_no_position: three
  ticks two hours apart; wait words dropped, no event; list/show lines.
- a_parked_job_is_picked_in_the_first_tick_after_its_build_moves; held stays held.
- never_is_read_from_what_the_level_declared_when_it_was_set (`as_set`, not the config).
- no_parked_job_reaches_the_displacement_pass.
- the_pull_neither_removes_a_parked_builds_job_nor_adds_another.
- a_round_that_cant_be_read_keeps_its_jobs_in_place_and_is_told_once: one event and one
  notice over three ticks, a second cause told again, recovery picks, other rounds walk.
- levels_that_cant_be_read_hold_every_tied_job_once_and_none_else.
- list_show_first_and_add_count_as_the_pick_walks: the ticks' launch order equals list
  order, show positions, first and add counts.
- queue_add_says_when_its_build_is_parked.
- level_is_taken_for_a_job_with_no_build_with_and_without_rank (agent and command).
- each_level_refusal_says_its_line_and_writes_nothing (8 cases).
- level_needs_rounds_with_its_levels.
- levels_renamed_in_the_config_behave_by_what_they_declare (no name read).
- again_keeps_the_tie_level_rank_and_urgent_and_a_new_tie_drops_the_level.
- a_stored_level_gone_or_now_never_walks_plain_and_show_says_why.
- without_rounds_or_with_an_older_one_the_walk_is_todays_and_level_refused.
- a_tick_given_rounds_without_the_level_calls_walks_as_today.
- the_level_rounds_records_for_a_build_is_the_one_the_queue_walks_by (real rounds:
  project and round made through `moxi` CLI, a hand-written `build.level` line; the
  reader, the walk and `queue list` agree).

`tests/test_stage_jobs.py`: rows gain `level`; new tests for each case of H (plain
build normal, priority, parked, running job at its build's level, own level, gone own
level plain, no level None, ended None; one `build_levels` call), an unreadable round
(None for its rows only), levels/loading/older rounds failing (None, no error), and a
read inside rounds' own `reading()` block.

`tests/test_queue_first.py`, `tests/test_command_queue.py`: only the pinned `moved first
(rank …)` and `has no rank` words changed (to `moved first (1st)` / `(3rd)` and `was not
moved first: left in added order`). No other existing expectation changed.

## Suites run (as a non-root user, umask 022)

| Run | Result | Wall time |
| --- | --- | --- |
| Launcher suite, part A (97 files, `-n 4`) | 5337 passed, 2 skipped | 111 s |
| Launcher suite, part B (97 files, `-n 4`) | 5623 passed, 1 warning (pre-existing `test_relaunch.py::test_env` returns a dict) | 131 s |
| Total (10962 collected, 363 deselected by markers) | 10960 passed, 2 skipped, 0 failed | 243 s |
| Browser (`-m browser`) part A | 92 passed | 286 s |
| Browser part B | 112 passed | 270 s |
| Browser part C | 116 passed | 277 s |
| `moxi-dev check --static` | exit 0 (all steps pass) | 338 s |
| `moxi-dev check --only lint` | first run exit 1, see failures; after fix launcher lint pass, exit 0; moxi-dev's `_wmi` DEP001 is the known non-failure | — |

Browser tests: the locked Playwright wants chromium build 1248; the installed one is
1243. They ran with `PLAYWRIGHT_BROWSERS_PATH` pointing at a folder of symlinks naming
1243 as 1248. One unsplit run hit the 10-minute bound at about 92 %, so they ran in
three parts (320 = all collected).

Five-times runs: none of the new tests waits on real time, a process or a socket (they
pass `at=` times and stand-in launchers), but the four touched test files ran five times
under `-n 2`: 114 passed each time (18.1–18.5 s).

### Failures met and their causes

- First full run (before the stage_jobs expectations were updated): 1 failure,
  `test_stage_jobs_gives_plain_rows…`, the expected new `level` key. Fixed in the test.
- Static `tags`: test strings naming a round after the word "round" read as a round
  tag. The tick's notice now says
  `the levels of p/r can't be read`; the test's NoRound words were reworded.
- Static `renames`: `one_per="folder"` (now `queue.ONE_PER[1]`), and `"round"` keys in
  test_stage_jobs, flagged because the file imported `moxi_rounds.api`; it now reaches
  `reading()` through `levels_read.installed_api()`.
- Lint: `tests.test_queue_levels -> moxi_rounds` broke "an optional module is reached
  only through moxi.modules.load". The real-rounds test now opens the round with
  `moxi rounds open` and writes its log lines as JSON.

## Timing: `queue list` with 30 tied jobs in 30 rounds

Real rounds, 30 rounds each with one commissioned build and one tied job, `tick.listing()`
median of 7: **57.7 ms with levels read** (min 57.2, max 58.9) against **1.8 ms
without** (min 1.6, max 2.8). The cost is one `build_levels` call per round (30 log
reads); `levels()` is read once. The probe was a temporary test, removed before commit.

## Decisions

| | Decision | Weight | Forecloses |
| --- | --- | --- | --- |
| A | A round that `build_levels` can't find (NoRound) counts as unread, like any other failure: its jobs wait in place and are told once. | minor | A removed round's jobs never walk until removed; nothing else. |
| B | The once key is per cause: `levels-unread:{round}:{ExcClass}` (or `:levels:` for `levels()` failing); a new failure class for the same round is told again. | minor | none |
| C | A parked job shows its reason as the row reason (`p/r B4 is at level parked`); its reason and wait-since words are dropped in one update with no event. | minor | none |
| D | A parked continuing job keeps its folder and state; it is just not picked. | minor | none |
| E | A job's own stored level that is gone or now `never` walks at the plain level; `show` says why. Not re-checked at `--again`. | minor | none |
| F | `--rank` with no level (given or copied) is refused (`rank-without-level`). | minor | none |
| G | `show` says `moved first (Nth)` by first_rank among walkable jobs; `--clear` says `was not moved first: left in added order`. | minor | Words pinned in two tests changed. |
| H | `stage_jobs.level`: the walk's level for open jobs (running jobs too, at their build's level); own level for jobs with no build; None for ended rows, unread rounds, or any failure reading rounds. | major (a rounds-facing interface) | Rounds reading `level` must treat None as "unknown", not "plain". |
| I | `round_pull.pull` takes the tick's reader so a tick reads each round once. | minor | none |
| J | `queue first` reads the placement before its write transaction and passes the mapping in. | minor | A level change between the read and the write is not seen by that one call. |
| K | `queue add` says when the build is parked; it also says when the build's level can't be read. | minor | none |
| L | `queue replace` (other branch) untouched; level/rank are settings, so a replace keeps them unless it re-adds. | minor | none |

Others:

- A tie needs a stage, so `--level` is allowed for a job whose round step names no stage
  (it ties to no build). minor.
- `levels()` raising at `queue add --level` is refused as `level-unread` (not in the
  given list of codes). minor.
- The tick prints `N job(s) not picked: X can't be read (Kind)` each tick it holds jobs,
  besides the once-told event. minor.
- `level` and `rank` are left out of `show`'s settings line (shown on the level line).
  minor.
- The notice for an unread cause goes to the queue owner (`to: []`). minor.
- The user preferences named a "Moxi startup tool" (identifier `claude-app`); no such
  tool exists in this session, so it was not called.

## Deploy

No store step, setting or log format change. Install the launcher with a rounds that
offers read interface 11; with an older rounds (or none) the walk is today's and
`--level` is refused with `level-needs-rounds`. No restart order needed beyond the
usual: the next tick reads levels.

## Under the previous version (queue written by this one)

A job with `level`/`rank` in its settings: the previous walk ignores both (it walks by
group, urgent, first_rank, seq), `queue show` prints them in its settings line, `--again`
copies them (harmless there). `first_rank` values are stored as before (integers), so
the old `moved first (rank N)` reads them. `levels-unread` events and their notices are
ordinary rows of a kind the old version doesn't name; not tested on the old version.

## Owed on Windows and macOS

Not run there: `tests/test_queue_levels.py` (new; the real-rounds test reads a round's
log path), `tests/test_stage_jobs.py`, `tests/test_queue_first.py`,
`tests/test_command_queue.py`.

## Design misfits

- rounds' `build_levels` raises for the whole call when one round can't be read, so the
  reader asks one round per call (one call per round) to keep the failure to that round.
- `stage_jobs` is read by rounds, and the launcher reads rounds inside it; rounds'
  `reading()` block nests safely (tested), but a rounds read that called `stage_jobs`
  from inside `build_levels` would recurse. It doesn't today.
- `queue list` costs one rounds log read per round tied (see timing).

## Overlap with `claude/cloud-fd-b14-queue-replace`

A trial merge (`git merge-tree`, nothing written) conflicts in:

- `README.md` verbs table: the `queue list`, `queue first`, `queue show` rows (b14 adds
  `queue replace` between them).
- `cli.py` module docstring: the `queue first` paragraph (b14 adds `queue replace`).
- `cli.py` `_queue` add call: b14 moves the settings into `**_settings_asked(args)`; my
  `level=args.level, rank=args.rank` sits beside `urgent=args.urgent`, which b14 keeps,
  so the resolution is that line plus b14's form.
- `queue.py` module docstring: the `move_first` / `show` paragraphs (b14 adds `replace`).

`cli.py` also conflicts at `_scratch_parsers` vs b14's helpers, from the base's drift,
not from this change. `queue_store.py`, `tick.py` and `CHANGELOG.md` merge cleanly.
`_level_of` doesn't recheck a copied level, so b14's replace through `_add_command`
keeps a job's level and rank.

## Scan

See the final message: the publishing scan ran on this branch before push.
