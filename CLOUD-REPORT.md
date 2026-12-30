# B3 build, second builder: the check line (S2)

Round moxi/pictures-beside-checks, stage B3, built in a cloud session on branch
`claude/cloud-build-pbc-b3-build-2` from 767f414d5 (the first builder's tip, the brief's
30c4f90f19). Slice S2 is built and committed; with S1 from the first builder the stage's
two slices are in.

**What an ordinary check does today, at each step** (read in `check_line.py` whole, its
docstring first, `checking.run_held` and `_run_to_end`, core `proc.run`'s end paths, and
`render_step.render`'s `slot` call), so that the change can be held against it:

1. *Ticket.* A run that must wait takes `<n>.json` in `check.line/` under the line's lock:
   its pid and start time, round, stage, step, repo, declared `memory_mib` and `workers`,
   `cwd`, `ticket_tag`, and its build's `level_order` and `rank` (`ticket_level`, from
   `checking._LevelWatch`, re-read while it waits, `restand`).
2. *Order.* `order`: landers first, then `level_order` (lower first), `-rank`,
   `-priority`, `line_n`, `n`. Dead tickets are removed and stale ones passed over at
   every poll.
3. *Wait.* At each poll (`LINE_POLL_S`, 0.5 s) the first live, fresh ticket tries a place
   (`_try` / `decide`: places, memory, workers, pressure, disk, gate), a later whole check
   may pass by `check_lock.pass`; each waiter writes its `waiting_on` (`held`, `memory`,
   `workers`, `alone`, `unknown`, ..., `order` when it decided nothing, `window`) and says
   its waiting line once per reason.
4. *Place.* The holder record is written (`write_holder`), the ticket removed; the
   command runs under `run_held`: sampled, tagged with `MOXI_RUN_TAG`, its own temp
   folder; at its timeout `proc.run(..., end_leftovers=True)` ends it with `_end_run`:
   SIGINT to every member carrying the tag (its group), SIGKILL `GRACE_S` (30 s) later; on
   Windows its job is terminated and waited empty.
5. *Release.* The holder record is removed (`remove_holder`, opening the window after a
   whole check where set); the flock dies with the process; an orphaned run still holds
   its place through `run_alive`.

The render verb took a place the same way, at the plain level, with no level or rank on
its ticket, and never let it go before its two halves were done.

## S2: the check line

Commit 6f826276e (`rounds: a picture set gives way to the checks of its level`).

**What it built.**

- `check_line.pictures_level(level_order, rank, gave_way)`: a picture run's ticket and
  holder record carry `pictures` (the build's own level), `level_order` =
  that level + `PICTURES_BEHIND` (0.25), `rank`, and `gave_way`. So it stands behind
  every check of its level, whatever their rank, and ahead of the next level, by `order`
  **unchanged**; a level no longer configured stands ±0.5 from the plain one, so a quarter
  step never ties one. An older rounds orders by the same fields and so reads the line
  as this one does (no hang from two waiters each thinking the other is first).
- `check_line.gives_way_to(lock_path, record)`: while it has given way fewer than
  `GIVE_WAY_MAX` (2) times, the first live, fresh ticket of this machine's line, by
  `order`, of the build's level or a more urgent one, that is no lander's, no other
  picture run's, and not a self-started check that only waits for a whole check
  (`checks`, which stands ahead of nobody), when its `waiting_on` is one of
  `GIVES_WAY_FOR` (`alone`, `held`, `memory`, `unknown`, `workers`). Reads without the
  line's lock and writes nothing. `is_pictures`, `gave_way`.
- `check_line.run_left(record)`: what still runs of a holder record's run, by name and
  pid: the first process, and on Linux and macOS every live process carrying the run's
  tag; on Windows the first process alone, as `run_alive` reads it.
- `checking.run_held(..., give_way=, say=)`: with `give_way` a watch thread
  (`_GiveWay`) asks it at each poll once the command has started. The first ticket it
  gives is kept under a lock that the end of the run takes too, then the stop is sent
  (`_stop_run`): SIGINT to the command's process group (Windows: the first process
  terminated). The run's own `proc.run(end_leftovers=True)` then ends whatever is left
  with `_end_run`, the function the timeout ends it with (SIGINT, SIGKILL `GRACE_S`
  later; on Windows the job terminated and waited empty); a first process still alive
  `GRACE_S` after the stop is killed. Once the command has returned, `_let_it_end`
  waits until `run_left` is empty, saying by name what still runs after
  `GIVE_WAY_END_S` (10 s), and keeps waiting with the place held: it is not given back
  as free while anything of the run lives. Then `GaveWay(ticket)` is raised inside the
  `slot` block, so the place is let go only after that. `checking.build_stands(state,
  stage, settings)` gives a build's level and rank by `_LevelWatch`'s own reading (no
  second copy of the rule).
- `render_step.render`: the place is taken in `in_place(gave)` with
  `pictures_level(level, rank, gave)` on the ticket; on `GaveWay` it says
  `the picture run gave way to a check waiting for its room (n of 2) and goes back in
  line` and takes a new ticket, the count kept in the run and carried on each ticket.
  A third place passes no `give_way`, so it runs to the end. A tip half that finished
  (`has_set`) is kept (`_kept_tip`) when the next place finds the same tip and merge
  base and its staged `half.json` still names them (`half_problem`, B2's function):
  then the staged set at `<S>.new` is not cleared and the tip is not shot again; the
  base folder is removed and shot afresh. A half stopped in the middle wrote no
  `half.json` (`write_half` runs only after a clean exit), so nothing of it counts; a
  tip that moved meanwhile clears the staging and shoots both halves.
- README: a paragraph "A picture set gives way to checks" under The machine's check
  lock, and the `moxi rounds render` row; CHANGELOG line. S1's README and CHANGELOG
  lines were already in; nothing of S1 was left out there.

**The five races, each with one outcome and a test** (`test_pictures_give_way.py`):

- *A check that comes while the run stops:* the run has stopped asking (one stop per
  place); the check waits its turn as any ticket, and the run's next ticket stands behind
  it: `test_a_check_that_comes_while_the_run_stops_is_asked_nothing_and_stands_ahead`.
- *Two checks that come at once:* the run gives way once, to the first by `order`; their
  order is the one they have without it:
  `test_two_checks_that_come_at_once_are_given_way_once_to_the_first`,
  `test_the_checks_stand_in_the_same_order_with_and_without_a_picture_ticket`.
- *A picture run that ends by itself in the same instant:* whichever takes the watch's
  lock first decides: a command that returned is never stopped and ends as it ended; a
  stop once sent counts, and the half is shot again:
  `test_a_run_that_ends_in_the_instant_the_check_comes_is_not_stopped`,
  `test_a_stop_once_sent_counts_though_the_command_had_just_ended`,
  `test_a_command_that_ends_by_itself_ends_as_it_ended`.
- *A run whose process died without a word:* its holder record names a dead pid and no
  live tagged process, so it holds no place and a check takes it at once:
  `test_a_picture_run_whose_process_died_without_a_word_holds_no_place`; dead tickets
  are given nothing either.
- *An older rounds in the same line:* an older check (no `waiting_on`) is given way to by
  nothing: the picture run runs on and the check waits as it always did; an older picture
  run (no `pictures`) never gives way and stands at the plain level as before; an older
  reader orders the new picture ticket as this one does:
  `test_an_older_rounds_ticket_is_waited_for_and_an_older_picture_run_gives_no_way`,
  `test_an_older_rounds_orders_the_line_with_a_picture_ticket_as_this_one_does`.

**Tests.** New `packages/rounds/tests/test_pictures_give_way.py`, 35 tests (with
parameters): the four above on order, `test_a_picture_ticket_carries_its_builds_level_and_how_often_it_gave_way`,
`test_it_gives_way_to_the_first_check_of_its_level_waiting_for_its_room[alone|held|memory|unknown|workers]`,
`test_a_check_that_waits_for_nothing_it_holds_is_given_nothing[None|order|pressure|disk|load|spacing|window|checks]`,
`test_it_gives_way_to_a_more_urgent_check`,
`test_an_ordinary_check_takes_no_room_back_from_an_urgent_builds_pictures`,
`test_after_giving_way_twice_it_keeps_its_place_to_the_end`,
`test_landers_other_picture_runs_dead_and_stale_tickets_are_given_nothing`,
`test_giving_way_ends_the_command_and_lets_the_place_go_once_nothing_of_it_lives` (a
real command stopped, the place still held at the raise, nothing of it alive),
`test_what_still_runs_past_the_bound_is_named_and_the_place_kept_until_it_ends`,
`test_a_run_that_gave_way_in_its_tip_half_shoots_it_again_and_records_once`,
`test_a_finished_tip_half_is_kept_when_the_base_half_gives_way`,
`test_after_giving_way_twice_the_run_is_asked_no_more`,
`test_a_picture_ticket_carries_the_builds_level`,
`test_with_no_picture_run_a_check_takes_its_place_as_before`, and the race tests named
above. No test waits on a fixed sleep (the bound test moves a patched clock; the others
wait on the process or `wait_for`). The line's own tests stand unchanged.

**Runs, all on this cloud sandbox (Linux, 4 cores, -n 2, one at a time).**

- Every test file of the line, the render verb and the doctor (`test_check*.py`,
  `test_lane*.py`, `test_render*.py`, `test_pictures*.py`, `test_doctor.py`, 52 files):
  2807 passed, 1 skipped in 456 s.
- `test_pictures_give_way.py` five times in a row, then eight more with durations: 35
  passed each time; one run of the thirteen took 19.6 s in all against 2.9 s for the
  rest, with no test above 0.53 s in the runs that reported durations: its cause was not
  found here.
- Whole rounds suite (not browser), at 6f826276e: 13155 passed, 68 failed, 7 skipped in
  1603 s. All 68 failures are `test_rule.py`, red at the base as well (the first
  builder's run at fc14ce7: 68 failed there); nothing else is red.
- Rounds browser tests, Chromium (1243 linked as the 1248 Playwright asks for),
  `-m browser`: 228 passed in 623 s. Run since `check_line.py`, `checking.py` and
  `render_step.py` changed after the first builder's run.
- `moxi-dev check --only names|pronouns|machine|times|refs packages/rounds`: each exit 0.
  `moxi-dev check --only lint packages/rounds`: pass (sync, lint, deptry). ruff on every
  file touched: pass.
  `moxi-dev check --static` at the tip (138105e31, the code of 6f826276e plus the report
  draft): exit 1, `tags` alone failing, on `CLOUD-REPORT.md` lines 1 and 3 (the stage and
  round named in the report's own title); every code check passes (refs, names, ruff,
  release, pronouns, machine, times, reads, starts). The report is not code and goes
  behind the first builder's in the round's folder.

**What a reader of the stage must know.** The stop is sent from a thread of the render
process, not by a timeout inside `proc.run`: the core was not changed (one package), so
the first signal goes from `_stop_run` and the rest is `proc.run`'s own `_end_run`, which
the timeout calls too. On POSIX the first signal goes to the process group, as the
timeout's reaches every tagged member; on Windows the first process is terminated and the
job, which `end_leftovers` holds, is then terminated and waited empty by `_end_run`.

## Decisions the design left open

1. **The level a quarter step after the build's** (`PICTURES_BEHIND`), not a new key
   in `order`: "within a level it stands behind every check" is met with `order` as it
   stands, so an older rounds, which knows no picture ticket, orders the line exactly as
   this one does and the two can't each wait for the other. Weight: medium. Forecloses
   nothing; the build's own level is kept under `pictures`.
2. **What "waits for something the picture run holds" reads as**: the first check's own
   `waiting_on` in `alone`, `held`, `memory`, `unknown`, `workers`, while the picture run
   holds a place. Not `pressure`, `disk`, `floor`, `load`, `spacing`, `window`,
   `checks` or `order`: a picture run's end does not lift those for sure. Weight: medium.
   Forecloses nothing; the list is one constant.
3. **Landers, other picture runs and self-started checks that wait only for a whole
   check are given nothing**: a lander waits for whole checks and landers alone, so a
   picture run never holds what it waits for. Held commands and pre-check parts are
   given way to like checks. Weight: minor.
4. **The stop is the timeout's, sent from a watch thread**: SIGINT to the process group
   (Windows: TerminateProcess of the first process), then `proc.run`'s `_end_run`; no
   core change. Weight: medium. A core `proc.run` argument that stops a run from outside
   would make it one call; that is another package's change, left out.
5. **The place is kept, with no upper bound, while anything of a stopped run lives**,
   with what still runs named once after 10 s. The design says it is not given back as
   free; a process that never ends then holds it as an orphan would. Weight: minor.
6. **A stopped half's memory peak is still remembered** by `sampling` as the run's peak
   for its repo and step (the machine's memory figures, not the round's records). The
   expected peak is the highest of the newest runs, so a partial peak lowers nothing
   unless it pushes an older run out. Weight: minor; not built, as it would change the
   sampler every run shares.
7. **The level is read once per render run**, when the act starts, not re-read while the
   ticket waits (a check's `_LevelWatch.poll` and `restand`): a level changed while
   pictures wait reaches the next run or the next place. Weight: minor.
8. **`--no-wait` after a give-way**: the next place is taken with the same `wait`, so a
   `--no-wait` run that gave way is refused at once as any `--no-wait` run behind a
   waiting check (nothing recorded, the command to run again named). The queue's run
   waits. Weight: minor.

**No page file changed**; rounds' page shows neither the driver's rows nor the check
line, so no picture set is owed by S2.

**Deploy step for the lead:** none. Nothing new is off by default, so no switch.

**For the install list** (S1's, repeated, since the stage hands in once): a project
that starts its picture sets with a script of its own should stop running
`moxi rounds render` for builds whose repo sets `render.command` with
`render.start_at_hand_in` on, or read the round log's `drive.did` with `row` 7 and `key`
`["B<n>", "render", "<tip>"]` (`result` `marked`), or a launcher job carrying step
`render`.

## The cloud session

- **The notes copy** was at `/home/user/moxi-notes`, beside the moxi checkout: 777 MB,
  37611 files (with `.git`). Its clone was there before the first command; its time
  can't be told from here. Read, in `notes/designs/pictures-beside-checks/`:
  `cloud-prompt-pbc-b3-build-2.md`, `cloud-brief-pbc-b3-build-2.md`, `b3-build.md`,
  `note-b3-2.md`, `slices-b3-2.txt`, `lead-notes.md`, `design.md` (sections 2, 4 to 7
  and its record block), `base-b3-2.md` (its commission and headings; the rest is the
  design again). Not read: `b2-build.md` (its names were read from the code: `half_problem`,
  `write_half`, `_clear_set`, the `.new` staging) and no skill. No file the brief or the
  design named was missing; the helper scripts under the lead's tmp were not needed.
- **What this session could not do** that a builder on the lead's computer does:
  - the rounds commands (claim, next, check, merge-target, finish, switch): no round
    store; no switch was added, so none to record;
  - Windows (mini-2) and macOS (mac-1) runs: owed, below;
  - the commit step's `moxi repo rules` and its Commit-Check trailer: commits end with
    `[skip ci]` instead;
  - the commit and module-shaping skills: from CONTRIBUTING.md alone, the new public
    names follow the module's own (constants and functions in `__all__`, one per line,
    sorted among themselves), no module or package added or moved, no core change;
  - Firefox and WebKit runs, a render set, a look at a render test's picture.
- **Installed or worked around**: `native-tls` for uv, the `checker` user, uv and the CA
  bundle copied, tini from apt (about 2 minutes); Chromium 1243 linked as 1248 (1
  minute). Foreground commands here end after about 2 minutes, so every run past that
  went detached with its log under `/home/checker` and was waited on; none is left
  running.
- **Times (UTC)**: first command 19:26:46; last push just after 20:34. Test and check
  runs took about 50 minutes of the wall time (whole suite 27, browser 10, the line's
  files 8, static 3, the rest smaller).
- **Token count**, from `/root/.claude/projects/-home-user/<session>.jsonl`, each
  assistant message counted once by its id, taken at 20:33 UTC: input_tokens 168,
  cache_read_input_tokens 13791630, cache_creation_input_tokens 196075, output_tokens
  59172, requests 85.

## Hand-in

state: done
left: none
owed: Windows run on mini-2, in the checkout: uv run --locked python -m pytest packages/rounds/tests/test_pictures_give_way.py packages/rounds/tests/test_render_step.py packages/rounds/tests/test_check_slots.py packages/rounds/tests/test_pictures_start.py packages/rounds/tests/test_settings.py packages/rounds/tests/test_driving.py packages/rounds/tests/test_step_launch.py packages/rounds/tests/test_step_workers.py -n 2
owed: macOS run on mac-1, the same command
owed: the give-way stop live on Windows and on macOS, five times: uv run --locked python -m pytest packages/rounds/tests/test_pictures_give_way.py -n 2 -k "giving_way_ends or comes_while_the_run_stops or ends_by_itself or stop_once_sent" (the stop's Windows path, TerminateProcess then the job ended, ran nowhere here)
owed: Firefox and WebKit runs of the rounds browser tests: uv run --locked python -m pytest packages/rounds -m browser -n 2 --ui-browser firefox, and the same with --ui-browser webkit
owed: test_rule.py's 68 failures, red at the base fc14ce7 as well, are not this build's; they need a look of their own

Both slices of B3 are in: S1 in 7823f4036 (first builder), S2 in 6f826276e. Their tests
are green on Linux but for `test_rule.py`, red at the base too. No page file changed in
either slice, so no picture set is owed. The lead or the queue sends the tip to its check.
