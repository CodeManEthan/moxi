effort: high

# Cloud report: a check line wait acts only on its own ticket

Start commit: e27bca323554ed41245def838bdd863f19b6c878 (merge "daemon-change-put-back"),
checked out as `claude/cloud-lf-check-ticket`. Build commit: the one before this report.

Nothing of this was in the start commit. Every point is built; no point was left as the
code had it.

## What was built

The way taken (point 1): every ticket holds a new field, `ticket_tag`, a random tag its
wait gives it, and an act on a ticket by a kept path checks the tag in the same hold of the
line's lock (`own_ticket`). The other way (the caller leaves a removed ticket alone) would
fix only the end of a coordinated check; point 3 needs a wait to tell its own ticket from
another run's at the same number anyway, so one mark serves both. `wait` is not used for
it: plain tickets and checks with no lanes have none.

### packages/rounds/src/moxi_rounds/check_line.py

- `TICKET_TAG = "ticket_tag"`. `take` writes the tag it is given in `fields`, or a new one.
  It is kept by `restand`, `rewrite_takes`, `_note_waiting`, `prioritize`, `place_away`,
  `restore` (they copy the fields) and `take_again` (not in its left-out list). So one wait
  keeps one tag for its whole life.
- `own_ticket(own, tag)`: the ticket at `own` when it holds `tag` (any ticket when `tag`
  is None). `_holds_tag` is the test behind it.
- `tag` added (default None, which keeps today's behavior for every other caller) to
  `rewrite_takes`, `restand`, `step_out`, `own_lanes`, `place_away` (positional, see
  Choices), `leave` (positional), `remove_dead` / `_remove_dead` (the touch of `own` and
  which ticket counts as one's own), `_ahead`, `_note_waiting`, `coordinated_place`. Each
  one reads the ticket through `own_ticket` in the hold it acts in.
- `release_own_lanes(lock_path, own, tag)`: ends the lane ownership of the ticket at `own`
  only while it is the wait's own, read in the same hold. `release_lanes` is unchanged; its
  body is now `_release_lanes`, which both share.
- `keep_place` / `_keep_place` / `_take_back`: at a poll, the wait's own ticket, or, when
  it is gone or another run's ticket stands at its file, a new ticket written from the
  ticket as the wait read it last. That copy keeps its fields (level, rank, priority,
  `priority_by`, `since`, `wait`/`turn`, `takes`, `for_cloud`, `kept_n`), leaves out the
  waiting reason, and sets `line_n` to its old place (`order(last)[-2]`). Its number is
  above the lost one's, so the new file is never the old path.
- `lost_words(old)`: the one new line, "this run's ticket <name> is gone from the check
  line, so it takes a new one where that stood".
- `_next_n`: the numbering rule `take` had inline, shared with `_take_back`. `restore`
  keeps its own copy.
- `slot(..., ticket_tag=None)` and `_wait(..., ticket_tag=None)`. The plain wait puts its
  tag on its ticket. In its poll hold it runs `_keep_place` before `_ahead`. It notes the
  waiting reason and reads `since` only from its own ticket, and at its end it removes only
  its own (`leave(..., ticket_tag)`). The lost line is said after the hold.
- `coordinated_place`: its run tag local was renamed `run_tag`, so the new `tag`
  parameter isn't shadowed.
- Module docstring: a paragraph, "A run's own ticket".

### packages/rounds/src/moxi_rounds/checking.py

- `_coordinated_choose` makes `own_tag`, puts it on the ticket and keeps `last`, the ticket
  as read last. At the top of each poll of the wait it calls `check_line.keep_place` and
  says `lost_words` once for each loss. Every act passes the tag: `rewrite_takes`,
  `own_lanes`, `place_away`, `_local_coordinated` → `coordinated_place`, `cloud.go`,
  `_restand_restored`, the level poll (`_polling(..., tag=)`), `_coordinated_once`.
- `let_go` (the `finally`) gives up the ticket only where it is still the wait's own:
  `release_own_lanes`, then `leave` with the tag, each checked in its own hold.
- `_coordinated_once` takes `tag`, and its two lane releases use `release_own_lanes`.
- `_LevelWatch.poll(..., tag=None)` passes it to `restand` and `step_out`.
  `_restand_restored(..., tag=None)` passes it to `restand`.
- The plain check path (`_check_lock`) makes a ticket tag, gives it to `slot` as
  `ticket_tag`, and gives it to its level poll.
- `hold`'s signal path removes a ticket it found by `run_tag` through
  `leave(path, one.path, <its ticket_tag>)`, so the removal checks again in its own hold.

### packages/rounds/src/moxi_rounds/cloud_place.py (not foreseen)

`CloudPlace.go(..., tag=None)` passes the tag to its two `rewrite_takes` calls. This is
"the way to the cloud" of point 2: it rewrites the wait's ticket by its kept path.

### Tests and CHANGELOG

- packages/rounds/CHANGELOG.md: one bullet (four wrapped lines) at the top of Unreleased.
- packages/rounds/README.md: unchanged. Nothing it says about the line became untrue.
- packages/rounds/tests/test_check_choice.py: the `own_lanes` stand-in in
  `test_a_silent_lane_holds_this_machine_back_until_its_time_is_up` now takes and passes on
  keyword arguments (`**how`), since the wait now calls `own_lanes(..., tag=...)`. Its claim
  is unchanged.

No test was removed, loosened or skipped, and no existing test's claim changed.

## Tests added

test_lane_coordination.py (`_coordinated_choose` against the real line, with
stand-ins for the run, the far lane and the clock):

- `test_a_check_that_ends_leaves_a_ticket_taken_at_its_number_alone` (30 cases): check A is
  alone in the line, takes its place here at its first try and holds it. While it holds
  it, B takes a ticket and gets A's number (`000000000001.json`, checked). A then ends. B's
  ticket is still there, B is first in line (`remove_dead`), and the place is let go. The
  cases are A with lanes and with none, B a coordinated check, a plain ticket, or one an
  older rounds writes (no tag), and A ending by exit 0, exit 1, an error, a signal
  (KeyboardInterrupt), or a refusal from `on_held` before it ran. Red at the start commit:
  B's ticket is gone.
- `test_a_coordinated_waiter_whose_ticket_is_gone_takes_one_where_it_stood` (2 cases): a
  coordinated waiter at level -1, rank 2 waits behind a ticket at level -2. Its priority is
  raised by hand while it waits. Its ticket is then removed: once with its number left
  free, the later check having joined before; once with another check taking its number
  and the later check joining after. The waiter takes a new ticket at a new path. The line
  order is [ahead, (other), waiter, later]. The new ticket holds level -1, rank 2, priority
  1 by "planner", `line_n` = its old number, the same `wait` and tag. It says the line once.
  The other check's ticket stays byte-for-byte as written, and the waiter's end removes
  only its own. Red at the start commit: the waiter has no ticket.

test_check_slots.py (`check_line.slot`, fake clock through `_sleep`/`_monotonic`):

- `test_a_waiter_whose_ticket_is_gone_takes_one_where_it_stood` (2 cases): the same for a
  plain waiter. It stands ahead of the check that joined after it, says so once, and
  leaves the other run's ticket at its number untouched, its end included. Red at the start
  commit.
- `test_a_ticket_an_older_rounds_wrote_is_waited_behind_and_removed_when_dead`: a ticket
  with no tag, written as an older rounds does, is waited behind with its file left as it
  was. Once dead it is removed at the next poll, and the waiter takes its place. Green at
  the start commit too.
- `test_a_parked_waiter_takes_no_ticket_until_it_runs_again`: a plain wait with a level
  poll (`_LevelWatch.poll` with the tag). Parked, it steps out, and no ticket of its wait
  is in the line at any read while it is out. Back, it holds exactly one. No lost line is
  said. Red at the start commit only because `slot` had no `ticket_tag`.
- `test_no_act_of_a_wait_touches_a_ticket_another_took_at_its_number` (10 cases): with
  another run's ticket at the wait's number (with lanes, owning a lane, its mtime set back),
  each of `leave`, `rewrite_takes`, `restand`, `step_out`, `own_lanes`, `place_away`,
  `release_own_lanes`, `_note_waiting`, `remove_dead` and `coordinated_place`, given the
  wait's tag, leaves that ticket, its mtime and the lane owners as they were. Red at the
  start commit (no `TICKET_TAG`).

## Suites run

Every test file that names `check_line`, `_coordinated_choose` or `lock_file`
(`git grep -l` over packages/rounds/tests), 51 files, run three to a part with `-n 4` as
an ordinary user (umask 022, UV_PYTHON=3.12):

| part | passed | skipped | wall |
| --- | --- | --- | --- |
| test_api, test_check, test_check_by_memory | 194 | 0 | 30 s |
| test_check_cap_live, test_check_choice, test_check_cloud_choice | 127 | 0 | 73 s |
| test_check_cloud_flags, test_check_cloud_moves_on, test_check_count | 113 | 0 | 59 s |
| test_check_driver, test_check_estimate, test_check_growth | 95 | 0 | 20 s |
| test_check_in_cloud_send, test_check_lock_settings, test_check_measure | 343 | 0 | 126 s |
| test_check_parked, test_check_pick, test_check_places_moves_on | 106 | 0 | 50 s |
| test_check_run_ends, test_check_slots, test_check_temp | 465 | 1 | 31 s |
| test_check_wait, test_check_wait_ended, test_checking | 110 | 0 | 35 s |
| test_doctor, test_lander, test_lane_check | 176 | 0 | 27 s |
| test_lane_coordination, test_lane_doctor, test_lane_polling | 149 | 0 | 20 s |
| test_lane_send, test_lane_silence, test_locks | 64 | 0 | 13 s |
| test_notice_owed, test_notice_passes, test_passed_env | 62 | 0 | 10 s |
| test_precheck_owed, test_prechecking, test_queue_batch | 389 | 0 | 128 s |
| test_queue_carry, test_queue_local, test_queue_local_check | 166 | 0 | 72 s |
| test_queue_retest, test_quiet, test_quiet_gated | 105 | 0 | 24 s |
| test_quiet_places, test_render_step, test_serve | 141 | 0 | 60 s |
| test_step_launch, test_sweep, test_unfenced | 185 | 1 | 27 s |
| **total** | **2990** | **2** | **825 s** |

0 failed, 0 errors. tests/quiet_kit.py also names `check_line`, but it is a helper module
with no tests, so it was not run on its own.

After the last docstring edits, test_lane_coordination, test_check_slots and
test_check_choice were run once more: 539 passed, 1 skipped, 32 s.

The new tests were run against the start commit's source (the tests of this build in
place) to show the fault: 45 failed (every starred test, plus those that use the new
names) and 1 passed (the older-ticket test).

The rest of the package's suite, and Windows and macOS, were not run here, as asked.

### Five runs under -n 2

The new tests use fake clocks and no real wait. They were run five times anyway (46 tests
each time): 46 passed in 3.77 s, 5.00 s, 4.55 s, 2.08 s and 2.25 s.

### Static checks (from the repo root)

- `uv run --locked moxi-dev check --static`: exit 0 (tags, refs, names, ruff, release,
  pronouns, machine, times, reads and starts pass).
- `uv run --locked moxi-dev check --only lint`: exit 1. The one finding is the known deptry
  `_wmi` finding in packages/moxi-dev/tests/test_kit.py, which is not this build's. Rounds'
  lint, its contracts and its deptry pass.

## Failures and their causes

None of this build is left failing. While building, every coordinated check stopped taking
its place here. The cause was a new parameter, `tag`, shadowed by `coordinated_place`'s
existing local run tag. It was fixed by renaming the local `run_tag`.

## The scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from
e27bca323554ed41245def838bdd863f19b6c878 .` over the build commit: exit 0. It printed no
finding, only uv's build lines. It is run again over both commits before the push. My own
read of `git diff e27bca32..HEAD` found no home path, machine name, user name, token or key.

## Choices

1. Which way (point 1): a tag on every ticket, not the caller leaving it alone. Point 3
   needs to tell its own ticket from another run's at the same file. Minor. It forecloses
   nothing: the field is new, and older readers ignore it.
2. Where a ticket taken again stands: `line_n` = its old place. A ticket that another check
   took at the wait's own number once that was free keeps the lower file number, so it
   stands just ahead of the ticket taken again. Every ticket taken after the wait's own
   still stands behind it. Line numbers are whole numbers, so nothing fits between. Minor.
3. A wait that has never read its own ticket (gone between `take` and its first poll)
   takes none back: it has nothing to take it from. The first poll follows `take` at once.
   This also keeps the test stand-ins that fake `ticket_at` (test_check_count,
   test_lane_polling, test_lane_silence) as they are. Minor.
4. The ticket taken again keeps the old `since`: its wait did not start again, so
   `pass_max_s` and `load_wait_max_s` count from the first ticket. Minor.
5. `leave` and `place_away` take the tag positionally (`tag=None` after the existing
   parameters). Existing stand-ins replace them with `lambda *_args: ...` and would refuse
   a keyword. Every other function takes `tag` by keyword. Minor.
6. The cloud's turn line (`cloud_send._turn`) also waits through `check_line.slot`. So it
   gets the tag and the taking-back at a poll through the shared code. Its level poll
   passes no tag (cloud_send.py is unchanged), so its `restand` and `step_out` act on
   whatever ticket stands at its path, as today. Leaving the turn line out would have
   needed a switch on `slot`. Minor.
7. A parked build whose ticket is found gone at the step out: `step_out` gives None, as it
   does today for a ticket that is gone. The next poll takes a ticket back, and that poll's
   level read steps it out. Minor.

Point 2, places that can't hold another run's ticket, so left as they are:

- `leave(lock_path, away)` after a lane run and in `_restore_ticket`, and `restore` itself:
  the away file is named by the wait's own random 32-hex identity.
- `restore` and `take_again` write a new number under the lock.
- `prioritize` finds its ticket by round and stage in the hold it writes in.

Reads by a kept path, which write nothing back to that ticket, left as they are:

- `ahead_for_cloud` (from `CloudPlace.is_open`) and `CloudPlace._ahead`.
- `check_wait.Alert.telling`.
- `precheck_owed._Standing.poll`. This one reads the priority at the ticket's path, and its
  run's next ticket carries it. These run in `on_poll` right after the poll hold in which
  the wait made sure the ticket was its own. So only a ticket replaced in that instant
  could be read.

## For the lead

- No deploy step: no setting, store migration or new command, and no interface number.
- In a line shared with an older rounds, that older rounds still removes the file at its
  ticket's number at the end of a coordinated check. A new rounds whose ticket it removes
  takes one back at its next poll, says so, and keeps its place.
- The new say line is `check_line.lost_words`. No line the check line printed before
  changed.
- The test setup here: uv with `native-tls`, tests as an unprivileged user, UV_PYTHON=3.12.
