# B3 build: who starts the pictures, and the check line

Round moxi/pictures-beside-checks, stage B3, built in a cloud session on branch
`claude/cloud-build-pbc-b3` from fc14ce71fe147dec2cfc8f6317c0c28ea148db2c. One slice of
two is built; the check line (slice 2) is left.

## S1: who starts the pictures

Commit 7823f4036 (`rounds: a hand-in starts the build's pictures through the queue`).

**What it built.**

- `render.start_at_hand_in`, a new key of the render table (`defaults.render` and a
  project's `[projects.<key>.render]`), on as shipped, checked as a bool, read live from
  the build's repo and not recorded at commission (`settings.toml`, `settings.RENDER_KEYS`,
  `_RENDER_CHECKS`).
- The driver's row 7 (`driving.py`): `starts_pictures(settings, repo)` (switch on and
  `render.command` set), `pictures_on(settings)` (any project table), `render_groups`,
  `pictures_due`, `_pictures`, `_pictures_unread`, `pictures_line`, `pictures_said`,
  `render_command`, the code `NOT_HERE`. The row acts when the newest hand-in at the tip
  reads `state: done`, no set serves the tip (`render_step.serving`, B2's one question)
  and `render_step.move` says the verb is to run; then it marks `render` for the queue
  with no brief through `step_workers.mark`, and writes `drive.did` with `row` 7 and key
  `(B<n>, render, tip)`. The driver's guards stand as for rows 3 to 6: the tip guard
  (once per tip), an open job or a person's mark or claim holds the step. `any_on` and
  `_rows_on` count the row, so a hand-in verb's wake, `moxi rounds drive` and the notice
  timer's sweep run it with `drive` off.
- `step_workers.mark`: a queued `render` takes no brief.
- `step_launch.queue_work`: a queued `render` with no brief is a command row (`command`
  `["moxi", "rounds", "render", ROUND, B<n>]`, `tip`), the same shape the launcher already
  runs for `finish`; given only while the verb is still to run at that tip with no set
  serving it and, for the driver's own mark, while the driver queued it at that tip, so
  a mark left from an older tip starts nothing. No launcher code changed.
- `next_step`: the render group's `then` puts `driving.pictures_said` first (the machine
  to run on, a picture job that ended failed or removed, a refused mark, each with the
  same command); `_pictures_groups` lists the render group where `next` would not list it
  yet and the pictures can't start by themselves.
- `moxi rounds hand-in` prints `pictures: no launcher is installed to run the queue, so
  nothing is marked; run: moxi rounds render ROUND B<n>` where row 7 would act and no
  launcher is installed.
- README (the driver's paragraph on row 7, the settings table row), CHANGELOG, the
  driver's module table (row 7).

**Tests.** New `packages/rounds/tests/test_pictures_start.py`, 19 tests:
`test_a_hand_in_done_at_the_tip_queues_the_pictures_once_with_drive_off`,
`test_the_hand_in_verb_wakes_row_seven`, `test_a_hand_in_recorded_twice_at_one_tip_queues_once`,
`test_a_project_with_no_render_command_sees_no_change`,
`test_start_at_hand_in_set_false_starts_nothing`,
`test_a_hand_in_that_is_not_done_starts_nothing[left|blocked]`,
`test_a_hand_in_of_an_older_tip_starts_nothing`, `test_a_set_that_serves_the_tip_starts_nothing`,
`test_a_step_a_person_marked_or_an_open_job_carries_is_left_alone`,
`test_a_worktree_made_on_another_machine_marks_nothing_and_next_names_it`,
`test_with_no_launcher_nothing_is_marked_and_the_hand_in_prints_the_command`,
`test_with_a_launcher_the_hand_in_prints_no_pictures_line`,
`test_a_failed_job_shows_in_next_and_is_not_started_again_at_that_tip[failed|removed]`,
`test_a_refused_mark_shows_in_next_and_is_not_tried_again_at_that_tip`,
`test_a_new_commit_that_owes_pictures_opens_the_key_again`,
`test_the_notice_sweep_picks_up_a_hand_in_the_wake_missed`, `test_a_queued_render_takes_no_brief`.
Changed `packages/rounds/tests/test_settings.py` (the pinned defaults, types and the
shipped render table gain `start_at_hand_in`).

**Runs, all on this cloud sandbox (Linux, 4 cores, -n 2, one at a time).**

- Whole rounds suite (not browser), before the settings test update: 13118 passed, 70
  failed, 7 skipped in 1579 s. 68 of the failures are `test_rule.py`, red at the base as
  well (the same file at fc14ce7 with this change stashed: 68 failed, 102 passed);
  they fail on `moxi rounds rule ... Q1` refused as unrecognized arguments, nothing of
  this build. The other 2 were `test_settings.py`'s pinned render table, mended.
- After the mend: `test_settings.py`, `test_pictures_start.py`, `test_driving.py`,
  `test_step_launch.py`, `test_step_workers.py`: 300 passed.
- Rounds browser tests, Chromium, `-m browser`: 228 passed in 695 s.
- `moxi-dev check --only names|pronouns|machine|times|refs packages/rounds`: each exit 0.
  `moxi-dev check --only lint packages/rounds`: pass. `moxi-dev check --static`: exit 0.
  ruff on every file touched: pass.
- No test added or changed here waits on time, a process or a socket, so no five-repeat
  run was owed.

**What the next slice must know.** The render verb takes its place at
`render_step.py` (`render`, the `check_line.slot(...)` call with `fields` of `step`
`render`, about line 1869): its ticket carries no `level_order` or `rank` today. A
check's ticket gets them from `check_line.ticket_level` (`checking.py` about line 2427);
the line's order is `check_line.order` (about line 434). A half's command runs through
`checking.run_held` (about line 3531), whose timeout ends the process tree; that is the
stop a give-way has to share. The tip half's set is staged at `<S, 12 hex>.new` and the
base half at its `base` folder, each with `half.json`; a give-way that keeps a finished
half has to keep that staging across a new place.

## S2: the check line (not built)

Not started: nothing of it is in the tree. Left for a fresh builder from commit
7823f4036. See the Hand-in section.

## Decisions the design left open

1. **Row 7 reads the render step alone** (`render_groups`, and in `queue_work`
   `_render_ready`), not only from `next`'s groups: in a flow where the check comes
   first, `next` lists `render` only once the steps before it are done, and the design
   has the pictures run beside the checks. Weight: medium. Forecloses nothing; `next`'s
   own order is unchanged.
2. **The switch is read per build repo, the wake per machine config**: `pictures_on`
   is true when any project table sets `render.command` with the switch on, since a
   build's repo need not be its round's project. So in such a config every open round is
   read by the sweep and after a hand-in, where before only rounds of projects with a
   driver switch were. Weight: minor (a read, no write). Forecloses nothing; a later
   change can narrow it to the repos a round builds in.
3. **With no launcher, row 7 tells no one**: it declines with code `no-launcher`, and
   the hand-in prints the command, as the design says. Rows 3 to 6 still tell the lead
   once. Weight: minor.
4. **A refused row-7 mark spends its tip** (`_refused_at`), as the note asks ("isn't
   started again at that tip by itself"); rows 3 to 6 still try a refused mark again.
   Weight: minor.
5. **On another machine the render step itself reads waiting** (B2's "the worktree of
   B<n> is not clean on its branch here"), so the row makes no decision there and marks
   nothing; `next` lists the render group with the machine and the command first. The
   `NOT_HERE` decline stands for a step that reads ready elsewhere. Weight: minor.
6. **A failed job's reason**: `drive.ended` keeps the job's end state, not the
   launcher's reason words, so `next` names the job and `failed` or `removed`, not the
   launcher's why. Weight: minor; a gap against "with its reason" that a launcher
   interface carrying the reason on the end would close. Not built: it would touch the
   launcher.
7. **A queued render takes no brief for anyone**, a person's mark included; the verb
   itself refuses where no `render.command` is set. Weight: minor.
8. **Not taking slice 2 on in this session**: it changes the line every check on a
   machine passes through, with a process-tree stop and five race cases each owed a test,
   and what context was left could not finish it; a part of it may not be committed.
   Weight: major for the stage (its done-when's second half is not met). Forecloses
   nothing.

**For the install list.** A project that starts its picture sets with a script of its
own will, after this build, have rounds start one too. Such a starter should stop
running `moxi rounds render` for builds whose repo sets `render.command` with
`render.start_at_hand_in` on, or read whether rounds started it: the round log's
`drive.did` with `row` 7 and `key` `["B<n>", "render", "<tip>"]` (`result` `marked`), or
a launcher job carrying step `render`. A run the starter makes anyway is refused once a
set serves the tip, and two at once are kept apart by the build's render lock.

**No page file changed** (no `web/`, `page.py` or `pagehandlers.py`); rounds' page does
not show the driver's rows or the check line, so no picture set is owed by this slice.

**Deploy step for the lead:** none. The switch ships on; a project that wants the old
behaviour sets `projects.<key>.render.start_at_hand_in = false`.

## The cloud session

- **The notes copy** was at `/home/user/moxi-notes`, beside the moxi checkout: 773 MB,
  37278 files (outside `.git`). Its clone was there before the first command; its time
  can't be told from here. Read: `notes/designs/pictures-beside-checks/cloud-prompt-b3.md`,
  `brief-b3-build-1.md`, `base-b3-1.md`, `note-b3.md`, `design.md`, `lead-notes.md`,
  `slices-b3.txt`. Not read: `b2-build.md` (the names it gave were read from the code in
  the base instead: `render_step.serving`, `move`, `Owed`), and no skill file. No file
  the brief or the design names was missing: `picture-repeat-test.md` is there, unread,
  as B3 needs nothing of it. No commits of this stage were on the branch before.
- **What this session could not do** that a builder on the lead's computer does:
  - the rounds commands (claim, next, check, merge-target, finish, switch): no round store;
  - Windows (mini-2) and macOS (mac-1) runs: owed, below;
  - the commit step's `moxi repo rules` and its Commit-Check trailer: commits carry
    `[skip ci]` as their last line instead;
  - the commit and module-shaping skills: CONTRIBUTING.md is all there is; the new
    public names follow the module's own (`driving` constants and functions, each in
    `__all__` in sorted place), and no module or package was added or moved;
  - Firefox and WebKit browser runs, a render set and a look at a render test's picture.
- **Installed or worked around**: `native-tls` for uv in `/etc/uv/uv.toml`, the
  `checker` user, uv and the CA bundle copied, tini from apt (about 2 minutes together);
  Chromium 1243 linked as the 1248 Playwright asks for (about 1 minute). A baseline run
  of the whole rounds suite was started and stopped at 16% so that my own runs need not
  wait 40 minutes; the one red file was run at the base instead.
- **Times (UTC)**: first command 18:15:48; last push at the end of the session, after
  19:14. Test and check runs took about 48 minutes of the wall time (the whole suite 26,
  the browser tests 12, the static check 3, the rest smaller runs).
- **Token count**, from this session's transcript
  (`/root/.claude/projects/-home-user/<session>.jsonl`), each assistant message counted
  once by its id, taken at 19:13:45 UTC: input_tokens 235, cache_read_input_tokens
  23172085, cache_creation_input_tokens 233176, output_tokens 54622, requests 123.

## Hand-in

state: left
left: slice S2, the check line (section 5): a picture run's ticket carries its build's level and stands behind every check of that level; it gives way to the first check in line of its level or a more urgent one that waits on this machine for something it holds, records nothing, keeps a finished half, goes back in line and keeps its place after giving way twice; the place given back only once no process of the command lives; the README and CHANGELOG lines for the check line; with their tests. Nothing of it is in the tree.
owed: Windows run on mini-2, in the checkout: uv run --locked python -m pytest packages/rounds/tests/test_pictures_start.py packages/rounds/tests/test_settings.py packages/rounds/tests/test_driving.py packages/rounds/tests/test_step_launch.py packages/rounds/tests/test_step_workers.py -n 2
owed: macOS run on mac-1, the same command
owed: Firefox and WebKit runs of the rounds browser tests: uv run --locked python -m pytest packages/rounds -m browser -n 2 --ui-browser firefox, and the same with --ui-browser webkit
owed: test_rule.py's 68 failures, red at the base fc14ce7 as well, are not this build's; they need a look of their own

Slice S1 is built and committed in 7823f4036 on `claude/cloud-build-pbc-b3`, its tests
green but for `test_rule.py`, which is red at the base too. Slice S2 is left for a fresh
builder, starting from 7823f4036; "What the next slice must know", under S1, names where
it begins. No page file changed, so no picture set is owed by S1.
