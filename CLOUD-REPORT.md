## Fix pass (pbc-b3-f1)

Fix pass of the seven open findings of `verify-b3-pbc-b3-vb1.md`, L1 to L7, on branch
`claude/cloud-build-pbc-b3-build-2-pbc-b3-f1` from a8d05bd279 (the second builder's tip;
the files of the brief's 9db4e401d3). One code commit, 1660fe579
(`rounds: a picture run's stop is decided by the run that owns it`), the core
(`packages/moxi`) and rounds together, since L1 and L2 are one cause and the rest of
the slice reads the same run.

**The merge.** None: the brief says no merge of main, and none was made or fetched.

**L1 and L2, one owner.** The core's `proc.run` takes one new optional argument,
`stop`, a `proc.Stop`. Another thread asks (`Stop.ask`); the run alone acts on it. While
it waits it reads the ask at most `_STOP_POLL_S` (0.05 s) apart, each time while its
first process is not yet reaped, and decides once, under the stop's lock
(`Stop._decide`): a first process that has ended by then has *finished*, and the run
goes on exactly as without a stop, the ask ignored; one still running is *stopped*,
ended by the same calls a timeout uses (`_end_run` with `end_leftovers`, else
`_end_timed_out`), and `proc.Stopped` is raised. So the only signals sent go from the
run's own thread, to its own unreaped child's group and to `psutil` processes named by
pid and start time (`moxi._watch.end`): never a bare number that may name another
process by then, and none once `run` has returned. With `end_leftovers` the first stop
reaches every member of the group and every process carrying the tag at once, so a
tagged child that left the group gets it with the first signal, not after the grace.
`Stop.left()` says what of the run still lives: on Linux and macOS every group member
and tagged process found now *and* every process the run has seen as either that has
not been seen to end (pid and start time), so a look that no longer reads a tag is no
proof; on Windows the run's job, which the `Stop` keeps open until `Stop.close()`, by its
running count, a count that can't be read counting as not empty. Without `stop` nothing
changes for any caller (the old `communicate` path and job close are untouched).
`packages/moxi/CHANGELOG.md` says it under Unreleased.

In rounds, `checking.run_held` with `give_way` makes a `proc.Stop`; the watch thread
(`_GiveWay`) only asks it and sends no signal (`_stop_run` is gone). After the run:
stopped → `_let_it_end(stop)` waits until `stop.left()` is empty, the place held, naming
what still runs after `GIVE_WAY_END_S`, then `GaveWay`; finished → its result stands and
the ticket is dropped; raised (any exception, a stop under way included) → the same wait
before the exception goes on. So the place goes back only once nothing of the run is
known to live: also at the end of the grace, when the run raises while it stops, and
while the job's count can't be read. `check_line.run_left` is removed: its fresh scan
was what L1 found unsafe. Without `give_way` `run_held` runs exactly the old lines (a
test makes `proc.Stop` raise there and the check still runs).

**L3.** `check_line.gives_way_to(lock, record, limits, k=)` now works from the
admission path: the first live, fresh ticket by `order`, of the build's level or more
urgent, that is no lander's, no picture run's and *not of the step `render`* (an older
rounds' picture ticket), is decided by `_admit` twice with its own fields and the
line's `limits`: with the places as held now, and with the picture run's place `k`
free and its `use_mib` back in the free memory. It gives way only when the first keeps
the ticket waiting and the second gives it a place. `GIVES_WAY_FOR` (the hand-made
reason list) is gone. The `own` case (two places, a sole picture holder, a check that
declares no memory) gives way; a ticket of an older rounds that writes no reason is now
given way to when the run truly keeps it out, since admission, not its `waiting_on`,
decides.

**L4.** The end of a render job the driver queued is recorded against the key its own
act queued at (`driving.queued_key`, the driver's newest `drive.did` that queued the
step since it was freed, none where a person marked it since), not the tip read at the
end. That is the job's own tip, since an open job holds the driver off (`held_by`), so
no second act of the step is written while it runs. A person's mark keeps the old
reading. Done in rounds alone: the launcher's end rows carry no tip, and a launcher
change was not needed for it (see decisions).

**L5.** `step_launch._render_row` gives the driver's queued row only while its newest
act at the tip queued it (as before), the newest hand-in at that tip still reads
`state: done` (`driving.done_at_tip`, made public) and `driving.starts_pictures` is on
for the build's repo; both queue paths go through it. The driver's command is bound to
its tip: `moxi rounds render ROUND B<n> --tip <tip>`, a new option of the verb that
refuses with nothing run or recorded while the build's tip reads otherwise, at the gate
and again once the place is taken. A person's mark and a person's own
`moxi rounds render` stay the plain command.

**L6.** `next` (`driving.pictures_said`) adds the words where rounds has them: a refused
mark's reasons, now kept in its `drive.did` as `why`, and the launcher's `reason` for a
render job that ended `failed` or `removed`, read from its job row at the end
(`_job_reason`) and kept in `drive.ended` as `reason`. Both are new optional fields of
the two event types. Where git here can't read the build's branch and its worktree is
recorded as made on another machine, `next` lists the render group anyway
(`_pictures_groups`) with the machine and the command first (`_render_then`). A
launcher *pull* refusal is not shown: it lives in the launcher's store, which rounds has
no interface to read (see decisions).

**L7.** `render_step.render` reads the build's level and rank (`checking.build_stands`)
again before each fresh ticket, from the round's log as it stands then; the first
ticket still reads the view the act was given.

**New tests**, each red without its change (run with the source stashed: every one
failed or errored at the base but `test_a_persons_queued_render_runs_the_plain_command`,
a guard for the unchanged path):

- `packages/moxi/tests/test_proc_stop.py` (8): `test_a_stop_ends_a_command_that_ignores_the_first_signal`
  (stopped), `test_a_command_that_ends_by_itself_as_the_stop_is_decided_has_finished`
  (the run held where it decides by an event, the command ending then by itself: its
  exit code 7 is the result, nothing stopped), `test_a_tagged_child_that_left_the_group_gets_the_first_stop_at_once`,
  `test_a_child_that_lives_on_is_named_until_it_is_seen_to_end` (also once its tag can't
  be read), `test_a_job_whose_count_cannot_be_read_or_still_runs_is_not_empty`,
  `test_a_run_never_asked_ends_as_without_a_stop`, `test_stop_takes_no_terminal_or_leave_tree`,
  `test_without_a_stop_nothing_changes`. The first two and the last three run on every
  system; the two child tests are POSIX-only (sessions and groups) and the job test uses
  a stand-in job.
- `test_pictures_give_way.py`: the whom-it-gives-way-to section rewritten on the
  admission path (`test_it_gives_way_to_the_first_check_of_its_level_when_every_place_is_held`,
  `test_it_gives_way_to_a_check_that_declares_no_memory_behind_it_alone`,
  `test_a_check_that_would_start_beside_it_is_given_nothing`,
  `test_a_check_its_place_would_not_start_is_given_nothing`,
  `test_an_older_rounds_picture_ticket_is_no_check`, and the level, twice, two-at-once,
  lander/dead/stale and older-picture-run tests moved onto it);
  `test_a_command_and_a_child_that_ignore_the_first_stop_are_ended_before_the_place_goes`
  (a real leader and a child that left its group, both ignoring SIGINT),
  `test_a_run_that_ends_in_the_instant_the_check_comes_keeps_its_end` (held by an event
  at the decision, no sleep), `test_the_watch_sends_no_signal_and_gives_nothing_when_the_run_was_not_stopped`,
  `test_a_run_that_raises_while_it_stops_keeps_its_place_until_nothing_lives` (an
  unreadable job count among the readings), `test_a_new_ticket_after_giving_way_carries_the_level_recorded_now[raised|lowered]`;
  `test_with_no_picture_run_a_check_takes_its_place_as_before` now also proves no stop
  is made.
- `test_pictures_start.py`: `test_a_job_queued_for_one_tip_that_ends_after_the_branch_moved_spends_that_tip_alone[failed|removed]`,
  `test_a_hand_in_left_after_the_done_one_gives_the_queue_no_command`,
  `test_with_the_switch_turned_off_after_the_mark_the_queue_gets_no_command`,
  `test_the_queued_command_shoots_nothing_once_the_branch_has_moved`,
  `test_a_persons_queued_render_runs_the_plain_command`,
  `test_a_failed_jobs_reason_shows_in_next`,
  `test_a_worktree_on_another_machine_whose_branch_cant_be_read_here_names_it`; the
  refused-mark test now asks for the refusal's words, and the first test for the
  bound command.
- `test_proc_run_end.py::test_proc_public_names_are_these`: the pinned `proc.__all__`
  gains `Stop` and `Stopped`.

**With no picture run in the line**, a check's admission, order, words and locks stay
byte for byte as before: no line of `decide`, `_admit`, `order`, the waiting words or
the slot/holder code changed; `run_held` without `give_way` runs its old body
(`test_with_no_picture_run_a_check_takes_its_place_as_before` makes any `proc.Stop`
raise and passes), and the line's own test files pass unchanged in the whole suite.

**Runs, all on this cloud sandbox (Linux, 4 cores, -n 2, one pytest run at a time).**

- `test_proc_stop.py` five times: 8 passed each (8.6 s each run; the longest test is
  the child-at-once one, its 5 s grace). `test_pictures_give_way.py` five times: 31
  passed each (about 4.2 s).
- Whole rounds suite (not browser), detached: 13159 passed, 68 failed, 7 skipped in
  1610 s. All 68 are `test_rule.py`, red at the base as the two builders before found.
- Whole core suite (`packages/moxi`, not browser), detached: 8153 passed, 13 failed, 205
  skipped in 274 s. One was mine (`test_proc_public_names_are_these`, the pinned
  names), mended and then passing (`test_proc_run_end.py`: 38 passed). The other 12,
  `test_install_person.py` (10) and `test_terminal_walk.py::test_live_a_run_whose_starter_ended_is_not_a_persons[shared|own]`,
  are red at the base too: the two files detached with the source stashed, 12 failed,
  471 passed, the same 12 (in the foreground they skip, a person at a terminal being
  needed).
- `moxi-dev check --only names packages/moxi packages/rounds`: exit 0.
  `moxi-dev check --only lint packages/moxi packages/rounds`: sync, lint, import
  contracts and deptry pass, exit 0. ruff on every touched file: pass.
- Browser tests and the static check: below, under the hand-in's first lines.

**Decisions.**

1. **L4 in rounds, not by the launcher**: the end is recorded against the driver's
   own queued key, which is the job's tip because an open job holds the driver off.
   The launcher's end rows (`round_drive.rows`) carry no tip, though the pulled job
   keeps its step key with the tip; passing it would make the end exact without that
   reasoning, but it is another package and an interface change. Weight: medium. A
   person's mark keeps the tip read at the end, as before.
2. **L6's pull refusal is not shown**: the launcher writes it to its own store as a
   queue event with the words, and no interface gives rounds those events, so "where
   rounds has the words" leaves it out. Weight: minor. Closing it needs a launcher read.
3. **The failed job's reason is read at the end** (`_job_reason`, one read of the
   queue for a render job that ended `failed` or `removed`), kept in `drive.ended`, so
   `next` needs no queue read for it. Weight: minor.
4. **An older rounds' check ticket that writes no reason is now given way to** when the
   admission shows the picture run keeps it out: the brief has admission, not a written
   reason, decide. Weight: minor; it only ever lets an older check in sooner.
5. **The stop polls**: `run` reads the ask every 0.05 s by `communicate` with a short
   timeout, only for a run given a `stop`; no pidfd or event wait, so it is the same on
   all three systems. Weight: minor.
6. **New optional event fields** `drive.did.why` and `drive.ended.reason`; an older
   rounds reading the log is not refused by them (fields are checked only on append).
   Weight: minor.
7. **No skill here**: the commit and module-shaping skills were not in this place; from
   CONTRIBUTING.md and the modules' own ways, the new names are `proc.Stop`,
   `proc.Stopped` (in `__all__` after `ProcId`, the pinned test updated),
   `driving.done_at_tip`, `driving.queued_key` (sorted into `__all__`), the verb's
   `--tip`; no module or package added or moved.

**Citations moved**: none.

**No page file changed**, so no picture set is owed by this pass.

**Runs, continued.**

- Rounds browser tests, Chromium (1243 linked as the 1248 Playwright asks for),
  `-m browser`, detached: 228 passed in 610 s. The core has no browser tests
  (`packages/moxi -m browser`: none collected, exit 5).
- `moxi-dev check --static` at the code tip 1660fe579: exit 0 (tags, refs, names, ruff,
  release, pronouns, machine, times, reads, starts all pass) with this report moved
  aside; with this uncommitted report in the tree, `tags` fails on the report's own
  title (the pass's name), as it did for the builder before; the report is not code.

## The cloud session

- **The notes copy** was at `/home/user/moxi-notes`, beside the moxi checkout: 781 MB,
  37815 files outside `.git` (37848 with it). Its clone was there before the first
  command; its time can't be told from here. Read, in
  `notes/designs/pictures-beside-checks/`: `cloud-prompt-pbc-b3-f1-fix.md`,
  `cloud-brief-pbc-b3-f1-fix.md`, `verify-b3-pbc-b3-vb1.md` (whole), `b3-build.md`
  (whole). Not read, though the lead note names them: `design.md` sections 4 and 5
  (the verification report's restatement of them and both build reports were read
  instead), and `CONTRIBUTING.md` in the moxi checkout (the brief asks it read before
  code; the conventions were taken from the touched modules themselves, and the names
  and lint checks pass). No file the brief or the design named was missing from the copy.
  The helper scripts under the lead's tmp folder and the comms messages the brief cites
  are not here, and none was needed.
- **What this session could not do** that a builder on the lead's computer does:
  - the rounds commands (claim, next, check, merge-target, finish, switch): no round
    store; no switch was added (nothing new is off by default), so none to record;
  - Windows (mini-2) and macOS (mac-1, mac1-vm) runs: owed, below;
  - the commit step's `moxi repo rules` and its Commit-Check trailer: the commits end
    with `[skip ci]` instead;
  - the commit and module-shaping skills: from the modules' own ways (decision 7);
  - Firefox and WebKit runs, a render set, a look at a render test's picture.
- **Installed or worked around**: `native-tls` for uv, the `checker` user, uv and the
  CA bundle copied, tini from apt (about 2 minutes together); Chromium 1243 linked as
  1248 (1 minute). Every run past a few minutes went detached with its log under
  `/home/checker` and was waited on; none is left running. Tests that need a person at
  a terminal skip in the foreground here, so the core's red files were compared at the
  base detached too (about 3 minutes).
- **Times (UTC)**: first command 21:31:46; last push just after 22:56. Test and check
  runs took about 70 minutes of the wall time (the rounds suite 27, rounds browser 10,
  the core suite 5, the static check twice 6, lint 3, the base comparisons 7, the
  targeted and repeated runs the rest).
- **Token count**, from `/root/.claude/projects/-home-user/<session>.jsonl`, each
  assistant message counted once by its id, taken at 22:55:28 UTC: input_tokens 217,
  cache_read_input_tokens 23217842, cache_creation_input_tokens 267403, output_tokens
  90063, requests 115.

## Hand-in

state: done
left: none
owed: Windows run on mini-2, in the checkout: uv run --locked python -m pytest packages/moxi/tests/test_proc_stop.py packages/moxi/tests/test_proc_run_end.py -n 2, then uv run --locked python -m pytest packages/rounds/tests/test_pictures_give_way.py packages/rounds/tests/test_pictures_start.py packages/rounds/tests/test_render_step.py packages/rounds/tests/test_check_slots.py packages/rounds/tests/test_driving.py packages/rounds/tests/test_step_launch.py packages/rounds/tests/test_next.py -n 2 (the stop's Windows path: the job terminated by the run, Stop.left reading the job's count, the job kept open until Stop.close; never run here)
owed: macOS run on mac-1, the same two commands (the child-at-once and lives-on tests of test_proc_stop.py, and the stubborn leader-and-child give-way test)
owed: the timed tests five times on Windows and on macOS: uv run --locked python -m pytest packages/moxi/tests/test_proc_stop.py -n 2, and uv run --locked python -m pytest packages/rounds/tests/test_pictures_give_way.py -n 2, each five times
owed: Firefox and WebKit runs of the rounds browser tests: uv run --locked python -m pytest packages/rounds -m browser -n 2 --ui-browser firefox, and the same with --ui-browser webkit
owed: the scoped cloud check of the tip, which the lead queues (core and rounds touched, so the core's dependents run in the batch CI)
owed: test_rule.py's 68 failures in rounds, and test_install_person.py (10) and test_terminal_walk.py (2) in the core run detached, all red at the base a8d05bd279 as well, are not this pass's; they need a look of their own

All seven findings are fixed in 1660fe579, each with tests red without it; the core's
`proc.run` gains `stop` with its own test file. Plain suites of both touched packages
are green on Linux but for failures red at the base too; the rounds browser tests pass
in Chromium; names, lint and the static check pass at the code tip. No page file
changed, so no picture set is owed.
