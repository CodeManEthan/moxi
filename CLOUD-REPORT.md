effort: high

# Cloud report: the run queue shares each lane's places between projects

## Start

- Start commit: `521877ea56c48fec7ef0985555e4f3dfd814d24e` (taken directly; no unshallow
  needed).
- Branch: `claude/cloud-fd-b15-queue-project-share`.
- The start commit had none of this: urgency levels were there (`walk_key` with level
  and rank, `levels_read.Reader`, `positions` filtering unwalked jobs), but no project per
  job, no merged order, no pass-over and no `project` in `queue list`. Nothing in the code
  stood against the design, so all of it is built here.
- No new interface number, no launch-log step, no config key, no store migration.

## What was built, file by file (packages/launcher only)

- `src/moxi_launcher/share.py` (new): the sharing's own logic, as plain functions and one
  per-pick class.
  - `round_project`, `work_dir_of`, `project_of`: a job's project is its round key's part
    before `/` (the whole key without one) when it carries a round step; else the key
    projects gives its folder (held place, else `cwd`); else `NO_PROJECT` = `(none)`.
  - `installed_for_paths`, `dir_keys`, `read`: one `for_paths` call per read for every
    folder of a job outside a round, through `moxi.modules.available`/`load("projects",
    interface=2)` (the package's existing optional-link way, no hard dependency). Not
    installed, too old (interface 2 not offered, or no `for_paths`), a call that raises,
    or an answer that is no mapping: every such job counts as `(none)`; `UnfencedTest` is
    re-raised as the package's other optional reads do. `read` also counts each project's
    launching and running jobs. Fork-base jobs count for no project.
  - `Share`: one pick's state. `walk(order)` yields the merged order, then once more each
    job deferred for `share`; `passes(job, lane)` is the pass-over (`share <entry>`,
    `share commands`); `walked`, `note_held`, `note_started` keep what the walk found
    (entries a job was refused on, by the walk's reason codes; a job that went on to start
    and did not is out of that lane's contenders, which covers the memory gate). A level
    that runs alone is never passed over. Contenders' holds are asked lazily through the
    tick's `_holds`, cached per pick.
- `src/moxi_launcher/queue_store.py`: `shared_order` (the merge, beside `walk_order`),
  `waiting_since` (last run's end, else `created_at`), `_alone`; `positions` and
  `write_first_ranks` take an optional `projects` read. With no read, or every job of one
  project, the order is exactly `walk_key`'s. Docstring paragraph added; `__all__` gains
  `shared_order` and `waiting_since` at their sorted places.
- `src/moxi_launcher/levels_read.py`: `Placed.alone` (a tied job's from its build level's
  `as_set.runs`, an untied job's from its configured level's `runs`) and `ALONE`. No level
  name is read.
- `src/moxi_launcher/tick.py` (kept small, each in one place): `share` in the import list;
  in `_pick`, one `share.Share(...)` built after `_by_level`, the loop walks
  `sharing.walk(order)`, one `note_held`, the command branch adds the pass-over to its
  `full` check and defers, the agent branch records `walked`/`note_started`; `_walk` gains
  `shared=False` and one pass-over check right before it returns an entry (and passes
  `shared` to its tier re-walk); `listing` sorts with `shared_order`, numbers with the
  read, adds `, project X` to each waiting line and `project` to `--json`. Module docstring
  step 5 gains one paragraph.
- `src/moxi_launcher/queue.py`: `_ahead` (add's "N ahead", agent and command jobs) counts
  the jobs above the new one in the list's merged order; `replace`, `move_first` and `show`
  pass the projects read to `positions`. Module docstring paragraph added.
- `src/moxi_launcher/module.py`: the `projects` optional link's description says the queue
  shares lanes by folder project, and that without it every job outside a round counts in
  one group.
- `README.md`: new section "Sharing between projects" (before "Urgency levels"): lanes,
  what a job counts as (including an unknown project, a failed read, a fork base), the
  merged order, the pass-over and second pass, stalls, `queue list` and `--json`, and an
  example; the `--urgent` row says "of its project"; the urgency example lines gain their
  project.
- `CHANGELOG.md`: one bullet at the top of `## Unreleased`. No version touched.

## Tests added (`tests/test_queue_share.py`, 35 tests)

Pure (no tick):
- `test_a_job_in_a_round_counts_as_its_rounds_project_wherever_it_runs`: round project
  wins over the folder; a key with no `/` is the whole key; a folder's project; the held
  place over `cwd`; an unregistered folder and no folder are `(none)`; a fork base has no
  project; running counts; one `for_paths` call with every folder once.
- `test_a_projects_read_that_fails_counts_every_job_outside_a_round_as_one_group`
  [missing, older-interface, no-call, raises, not-a-mapping]: projects missing, an older
  one without interface 2, one without the call, a call that raises, a bad answer; round
  jobs still share by round; a tick still starts jobs, `queue add` and `queue list` answer.
- `test_the_merged_order_takes_projects_by_turns_the_fewest_running_first`: turns, running
  counts, and `positions` in that order.
- `test_a_tie_goes_to_the_project_that_has_waited_longest`: tie by wait; a continuation's
  and a re-queued job's wait counts from its last run's end.
- `test_a_job_at_a_level_that_runs_alone_goes_ahead_of_every_project`.
- `test_urgent_first_and_other_levels_go_ahead_inside_their_own_project_only` [urgent,
  first, priority, low]: each orders inside its project only; a Low job of a project with
  fewer running goes before another project's Normal one.
- `test_held_parked_and_base_jobs_take_no_turn_and_keep_their_places`.
- `test_with_one_project_the_merged_order_is_the_walks_own`: a mixed set (continuing,
  urgent, first, alone, low, parked, held) of one project, and of `(none)`, gives
  `walk_key`'s order and the same positions.
- `test_a_fork_base_counts_for_no_project_and_is_no_contender`.
- `test_the_pass_over_names_the_lane_and_leaves_out_who_cant_contend`: `share a1`; a
  job whose work the entry doesn't take, a job the walk found refused there, and a held job
  are no contenders.
- `test_the_reasons_a_job_cant_start_on_an_entry_name_it`.

Through the tick (fake launcher, fake usage, the package's fixtures):
- `test_two_projects_take_one_place_each_and_a_third_project_goes_before_either_second`:
  two projects with three jobs each on one entry with two places: the first tick starts
  one of each; a third project's job added next is listed first, `ahead` 0, and takes the
  next free place before either project's second; `queue list` (lines, positions,
  `project`) before and after each tick.
- `test_a_place_freed_by_a_projects_end_goes_by_the_tie_to_who_waited_longest`.
- `test_a_job_passes_an_entry_over_for_a_project_with_fewer_running_there`: `share a1`.
- `test_the_second_pass_gives_the_place_away_when_the_contender_cant_use_it` [row, tier,
  memory-gate].
- `test_a_held_job_and_one_whose_work_the_entry_doesnt_take_are_no_contenders` [after,
  by-hand, other-work].
- `test_the_command_lane_is_shared_too`: `share commands`, then `commands-full`.
- `test_a_command_the_lane_passes_over_takes_it_when_the_contender_is_held` (memory gate).
- `test_only_a_level_that_runs_alone_takes_a_place_ahead_of_another_project` [critical,
  priority]: a tied job counts as its round's project though it runs in another
  project's folder; critical goes first and is never passed over; priority waits its turn.
- `test_a_job_s_own_level_that_runs_alone_goes_ahead_of_every_project`.
- `test_an_urgent_job_or_one_put_first_goes_ahead_inside_its_project_only`.
- `test_show_replace_and_add_count_the_list_s_order`: `queue show`'s position, `replace`'s
  kept place, add's `ahead` (agent and command) agree with the list.
- `test_with_one_project_each_tick_picks_what_the_walks_own_order_picks`: the same job
  lists (agent and command jobs, urgent, `queue first`, two entries, runs ended between
  ticks) run through five ticks with the share and again, in a fresh launcher home, with
  today's order and no pass-over: the same jobs start at each tick.

A check of the tests themselves: with the share switched off (plain order, no pass-over,
by a throwaway pytest plugin outside the repo), 20 of the 35 fail; the 15 that pass are the
ones about behaviour that holds either way (one project, failed reads, non-contenders,
project reads).

## Existing tests changed, and why

- `tests/test_queue_first.py::test_queue_list_prints_the_walk_with_positions_and_held_jobs_in_their_group`:
  its exact waiting lines now end with `, project (none)` (each waiting line gains its
  project).
- `tests/test_tick.py::test_queue_list_shows_entries_then_jobs`: the same, for one line.
- `tests/test_queue_levels.py`: a new autouse fixture `one_project` reads every folder as
  project `p`, the project of the file's rounds (`p/r`, `p/other`). The file mixes jobs
  tied to rounds of `p` with untied jobs; under the design those are two projects, and the
  file pins the level order, which the design keeps inside a project. Without it five
  tests change order (`test_a_fix_job_added_with_its_build_walks_at_the_builds_level`,
  `test_the_check_job_the_tick_queues_walks_at_its_builds_level`,
  `test_list_show_first_and_add_count_as_the_pick_walks`,
  `test_without_rounds_or_with_an_older_one_the_walk_is_todays_and_level_refused`,
  `test_the_level_rounds_records_for_a_build_is_the_one_the_queue_walks_by`; the last
  registers a real `proj-a`, so it reads its folders as `proj-a`). Three exact lines in
  `test_a_parked_builds_job_is_never_picked_nor_told_a_stall_and_shows_no_position` and
  `test_list_show_first_and_add_count_as_the_pick_walks` gain `, project p`. No expected
  order in that file changed.

## Suites run (as an ordinary user, umask 022, UV_PYTHON=3.12, root `uv sync --locked`)

| Run | Result | Wall time |
|---|---|---|
| launcher, start commit (separate worktree) | 11742 passed, 1 failed, 2 skipped | 325 s |
| launcher, with the change, first run | 11771 passed, 8 failed, 2 skipped | 348 s |
| launcher, final (`pytest -q -n 4`) | **11779 passed, 0 failed, 2 skipped** | 317 s |

- The start-commit failure, `test_keep_sorted.py::test_marked_lists_stay_sorted`, is this
  sandbox's: the baseline ran in a separate git worktree whose `git rev-parse` the test
  user could not run; it passes in the main checkout. (A first baseline attempt without
  the root `uv sync` had 359 failures from modules not installed; it was discarded.)
- The first run's 8 failures were the existing tests listed above; all pass after the
  changes described.
- The browser tests started and passed here; nothing was skipped beyond the 2 skips the
  start commit also has.
- Five runs of `tests/test_queue_share.py` under `-n 2` (two of its tests wait on short
  child processes that end a run, through `test_tick.end_row`): 35 passed each time, in
  18.3 s, 4.9 s, 3.8 s, 4.1 s and 3.6 s.

## Static checks

- `uv run --locked moxi-dev check --static`: first run failed only `names` (MX3 on
  `folder_of`, `folder_keys`, `folders` in `share.py` and a `folder` binding in the test);
  renamed to `work_dir_of`, `dir_keys`, `work_dirs`, `work_dir`. Final run: exit 0
  (tags, refs, names, ruff, renames, release, pronouns, machine, times, reads all pass).
- `uv run --locked moxi-dev check --only lint`: exit 1, from moxi-dev only: deptry's
  `_wmi` finding in `packages/moxi-dev/tests/test_kit.py` (known, not mine). The
  launcher's lint passes, including "an optional module is reached only through
  moxi.modules.load KEPT" and both deptry scans.

## The scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from 521877ea56c48fec7ef0985555e4f3dfd814d24e .`
over the build commit: **exit 0**, no output. My own read of `git diff 521877ea5..HEAD`:
no home path, machine name, user name, token or key (the only hit for my search words is
the round-step role value `"builder"` in test data). The same scan runs again over both
commits before the push.

## Decisions the design left open

1. **The merged order is computed once, before the walk** (minor). "Counting jobs started
   earlier in this tick" is read as: each job already placed in the merged order counts as
   one more running job of its project. That makes `queue list` show the order the pick
   walks. A job that then cannot start does not give its turn back within the order; the
   per-lane pass-over and the second pass hold the lane rule. Forecloses nothing.
2. **"A third project's job gets the next free place before either project's second"**
   (minor). That holds when a place frees while both projects still run one each (the
   test frees it by raising `max_running`). When the place frees because one of those
   projects' job ends, that project is back to none running, and the tie goes by wait: its
   next job, added before the third project's, takes the place (test
   `..._goes_by_the_tie_to_who_waited_longest`). That is the design's tie rule; the lead's
   live check should free the place without ending one of the two projects' jobs, or
   expect this.
3. **Jobs not walked in the list** (minor): held, parked and unread jobs take no turn;
   `queue list` shows each with its project's next walked job, and those left after the
   last walked job at the end, in walk order. With one project the list is exactly the old
   one. Fork-base jobs take no turn and are listed and numbered after the projects' jobs
   (the pick walks them after every other job anyway).
4. **The project on every waiting line**, `(none)` included, after the harness and before
   the reason; `--json` `project` is null for a fork base (minor).
5. **`queue add`'s "N ahead"** keeps counting the listed jobs above the new one that the
   walk takes (held ones included, as it did); only the order is the merged one (minor).
6. **When a `share` reason is written** (minor): a job passed over in the first pass has
   its wait written only after its second walk, so the stored reason is the second walk's
   (usually `full <entry>` or the place itself). A stored `share <entry>` stays only when a
   contender still stands after the second pass; past `queue.stall_notice_minutes` it is
   told as a stall with the words `share <entry>`.
7. **The page** (`/api/queue`) keeps `queue list`'s order, so it shows the merged order;
   its rows did not gain a `project` field, since that would change the page's contract
   (`page.QUEUE_JOB`). Minor; adding it later is additive.
8. **Contender holds** are read through the tick's own `_holds`, at most once per job per
   tick, only when a pass-over question arises (never with one project). A hold that
   appears later in the same tick (a folder taken) is caught by the second pass (minor).
9. No new restriction or lost capability: nothing is ended to make a place, and nothing is
   configured (the design's "no switch", the lead's call).

## Deploy steps for the lead

- None: no config key, no settings, no store migration, no interface. Folder projects need
  projects at interface 2 (`for_paths`), which moxi-projects 0.1.5 offers; the extra's
  floor is unchanged. Without it, the queue shares by round only.

## Owed: the live check (the lead's, after the install)

On this machine with the build installed, `queue list` read before and after each tick:
1. Register two projects, each with a git folder (`moxi projects add alpha --root ...`,
   `moxi projects add beta --root ...`).
2. One rotation entry with `max_running = 2` in `presets.toml`.
3. Add three build jobs with `--cwd` in each project's folder (`moxi launcher queue add
   --brief-file ... --cwd <alpha folder>` three times, then beta's).
4. `moxi launcher queue list`: alpha, beta, alpha, beta, alpha, beta, each line naming its
   project.
5. `moxi launcher queue tick`: one job of each project starts; `queue list`.
6. Add a job in a third registered project: add says `0 ahead of it`; `queue list` shows
   it first.
7. Free a place while both first projects still run one each (raise the entry's
   `max_running` to 3), tick: the third project's job starts before either project's
   second; `queue list`. (If the place frees by ending one of the two running jobs, that
   project's next job takes it by the tie, see decision 2.)

## Before the local checks

- This sandbox: the start-commit worktree's keep-sorted failure (git ownership) and the
  moxi-dev `_wmi` lint finding are not from this change.
- Other open builds change `tick.py` and the launcher README: my tick lines are the
  import line, a block of four lines after `_by_level` in `_pick`, single lines in the
  pick loop, the `_walk` signature, docstring and one check before its return, the
  listing's sort and lines, and one docstring paragraph in step 5. The README gains one
  section placed before "### Urgency levels", one word in the `--urgent` row and the
  project on four example lines.
