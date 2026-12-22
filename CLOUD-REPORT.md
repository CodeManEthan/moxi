effort: high

# Report: doctor rows, a new run, and a signal in the check line (packages/rounds)

Start commit: d05cf9a394e7a947038ee76564112c51f2439f61. Code commit: 7da0931f6782e85b8a1ccfb17c32790e6baa93f2. Branch: `claude/cloud-lf-check-line`.
All changes are in `packages/rounds`, in one commit. No source file outside
`check_line.py`, `checking.py`, `doctor.py`, `queue_file.py` and `serving.py` was
changed. `README.md` and `CHANGELOG.md` gained lines of their own and lost none
of the others.

## The doctor and an unreadable queue file

Files: `src/moxi_rounds/queue_file.py`, `src/moxi_rounds/doctor.py`,
`tests/test_doctor.py`, `README.md`, `CHANGELOG.md`.

Cause, as proved: `doctor._queues` called `queue_file.read`, which raises
`json.JSONDecodeError` for a line that is not JSON, `AttributeError` for JSON
that is no object (`'list' object has no attribute 'get'`), and
`UnicodeDecodeError` for bytes that are not UTF-8. The core turned that into
one fail row for the whole rounds module, with no repo, no file and no other
rounds row. The three cases of the new test failed with those three exceptions
raised from the doctor before the fix.

Fix: `queue_file.bad_line(repo)` reads the file's bytes without the lock and
without folding, and gives the first bad line's number and why. The queue row
warns `queue <repo>` with the file, the line and the fix (mend or remove that
line), as it already did for a cut-off last line, then goes on with the other
queues and rows. If every line parses but the fields can't be folded,
`queue_file.read` raises again; the doctor now catches that too and warns
without a line number. `queue_file.read` itself still raises for its other
callers, so the lander stops at such a line as before. No other doctor row
reads the queue file.

Decisions left open:
- (minor) The lander still stops at a bad line. Nothing here mends or skips one.
  This rules out no later choice.

## The doctor's check lock row: the first in line

Files: `src/moxi_rounds/check_line.py`, `src/moxi_rounds/doctor.py`,
`tests/test_doctor.py`, `README.md`, `CHANGELOG.md`.

Cause, as proved: `doctor._check_lock` found the first in line by itself. It
took the first ticket sorted by `order`, a stale one too, and decided for it
with arguments of its own. So it differed from the line's own poll in four
ways:
- A lander's ticket was said to wait on a pre-check part's place, which the
  poll leaves out for a lander.
- The gate before any start (free memory, load, spacing) was never named.
- A stale ticket at the head was described, so nothing was said of the real
  first.
- The window after a whole check was not named while it held the first back.

Each new test failed before the fix for that reason, 9 cases in all. A further
test runs a real `slot` whose poll raises, spies on `check_line.front`, and
shows that the poll and the doctor find the same first ticket and reason.

Fix: `check_line.front(lock_path, held, limits)` gives one reading, made of the
same parts the poll uses:
- `line_order`: `window_order` while the window is open.
- `window_holds`: `_ahead` now uses it too.
- `_admit`: the decision `_try` makes once it has read the places, now split
  out of `_try`. How a run is admitted does not change.

The doctor gives `front` the places it read and takes no lock, removes nothing
and writes nothing. `window_words` is now public. The words for memory,
workers, pressure, disk and alone are unchanged.

Decisions left open:
- (minor) The waiting list in the row now follows the line's order, the
  window's order while the window is open, and no longer `order` alone.
- (minor) The gate words come from `check_line.gate_words`, with no place held
  too. Spacing can hold a start only while the last start's run holds its
  place, so with no place held the spacing is never named; the test asserts
  that.

## A run that has just started read as not alive

Files: `src/moxi_rounds/check_line.py`, `tests/test_check_slots.py`,
`CHANGELOG.md`.

Cause, as proved: on Linux, `/proc/<pid>/environ` reads empty while a process
is in its exec. `run_alive` excused only an environment that can't be read, so
an empty one made a live run read as not alive. `_look` then removed its holder
record and gave its place away.

The reproduction is not committed. On the old code, 4 loops in parallel each
started a tagged child 1,500 times and called `run_alive` at once: it returned
False 691 times in 6,000 (169/174/177/171). On the new code it returned False
0 times in 6,000. For records known only by tag (`_tagged`), the old code
missed 241 of 2,400 and the new code 0 of 2,400. A single loop of 2,000 starts
saw 7 empty reads. Under load, about 11% of reads were empty.

Before the fix, `test_an_empty_env_of_the_live_first_process_says_nothing_of_its_tag`
and `test_a_tagged_process_read_empty_once_is_read_again` failed for this
reason. The other two new tests passed before and after: they guard against
the fix making too many processes read as the run.

Fix: an empty environment of the first process says nothing of its tag. The
pid and start time still decide. `_tagged` counts no empty environment as a
match. When no process carries the tag, the processes that read empty are read
once more after 50 ms (`_EXEC_READ_S`), through the module's own `_sleep`.

Decisions left open:
- (minor) The second read costs 50 ms only when no process carries the tag.
  Kernel threads always read empty, so in that case the wait always happens.
- (minor) A reused pid with the same start time and an empty environment would
  read as alive. That needs both to match, as before.

## The doctor's lane probe and the preflight

Files: `src/moxi_rounds/serving.py`, `src/moxi_rounds/doctor.py`,
`tests/test_serve.py`, `tests/test_lane_doctor.py`, `README.md`,
`CHANGELOG.md`.

Cause, as proved: `serve --probe` ran a project's preflight lines in an empty
folder. A line that needs the repo can never pass there, so the doctor called
a working lane broken. The new serve tests failed before the far-side fix: no
tree, and no `preflight_where` in the answer. The new lane-doctor tests failed
before the doctor's fix: the words were missing. The existing probe test's
assertion for a line that exits non-zero with no repository was changed from a
failure to "not tried".

Fix, far side:
- The probe works in a temporary folder of its own (`rounds-probe-`) and
  removes it at the end, retrying for up to 2 s.
- When the lane holds exactly one bare repository of the project, under any
  sender, the probe clones it as `make_tree` does: `--shared`, every branch a
  branch of the tree, and the newest named branch checked out. The newest
  branch is the one whose recorded send time is latest, else the newest
  commit date. All git commands for the tree share a 20 s total budget
  (`PROBE_TREE_S`). Each command gets only what is left of it.
- The lines run in that tree. Otherwise they run in an empty folder. There, a
  line that exits other than 0 is reported as not tried, with the reason. A
  line that can't start or runs past its limit is still a failure.
- The answer only gains `preflight_where`. `frames.VERSION` is unchanged.

Fix, doctor: the lane row says where the lines ran, and which lines were not
tried and why. A failure in the lane's tree says the tree holds none of the
private files a check brings. An answer from an older far side, with no
`preflight_where`, reads as before; a test covers that.

The probe takes no place and no lock, and writes nothing in the trees folder
or the bare repository.

Decisions left open:
- (major) In an empty folder, a line that exits non-zero no longer warns: it
  is "not tried". Only a missing program or a timeout warns there. A line that
  fails because of a real problem on the lane, outside the repo, now goes
  unreported until the lane holds a repository of the project. The other
  choice keeps the false warnings.
- (minor) When the lane holds more than one bare repository of the project,
  one per sending machine, no tree is made, since which one to read is not
  known.
- (minor) The tree is the lane's newest named branch, not the project's main
  branch.
- (minor) The 20 s budget for the tree.
- (minor) `serving` imports `check_temp._remove`, a private helper of the same
  package, to remove the probe's folder.
- (minor) Lines that need a file a check brings privately can still fail in
  the probe's tree. The doctor's words say so, and they don't hide the
  failure.

## A signal while the check line's lock is taken or let go

Files: `src/moxi_rounds/check_line.py`, `src/moxi_rounds/checking.py`,
`tests/test_check_slots.py`, `tests/test_precheck_owed.py`, `CHANGELOG.md`.

Cause, as proved: `moxi rounds line --hold` turns a signal into an exception
(`checking._Signals`). That exception could be raised inside
`check_line.changing` as it took or let go the line's lock, before
`_line_thread` was cleared. The clean-up's own leave then hit "the check
line's lock is already held by this thread" and was refused, so the ticket
stayed and the exit code was 1, not 128+n.

- `test_a_signal_at_any_line_of_a_change_leaves_the_lines_lock_free` raises
  through the handler at each line of `changing` in turn, by a trace. On the
  old code it failed at the line in `changing`'s `finally` before
  `_line_thread` is cleared.
- `test_a_hold_signalled_as_the_lines_lock_is_let_go_leaves_no_ticket` runs a
  real `hold` in a child process. The child sends itself SIGTERM at that line
  on the 1st, 2nd or 3rd pass. On the old code all three cases exited 1 and
  left the ticket.

Both tests are driven by the event, a line reached, and not by time.

Fix: `changing` holds back, in the main thread, any signal whose handler asks
through `check_line.held_back`. The signal is held from the start of
`changing` until the thread mark, the gate and the lock file are all let go,
and then raised. The gate and the lock file are tried for at most
`files.POLL` at a time with signals held back. Between tries, a signal held
back is raised, and a new one raises at once, so a wait still ends on a
signal. `checking._Signals` asks `check_line` before it raises.

Decisions left open:
- (major) A handler that doesn't call `held_back` is not held back. That
  includes Python's default SIGINT, which raises `KeyboardInterrupt`, in
  commands that don't run under `checking._signals_raised`. Such a handler can
  still be raised in the same place in `changing`. Covering it would mean
  installing a handler in each of those commands, which this change does not
  do.
- (minor) Only the main thread holds signals back. Python runs signal handlers
  only there, so other threads have nothing to hold.

## Left out

Nothing was left out.

## Tests added

- `test_doctor.py`
  - `test_the_doctor_names_a_queue_file_it_cant_read_and_goes_on` (not JSON,
    no object, not UTF-8): one warn row with the file and line, and the other
    rows still made.
  - `test_the_doctor_names_a_queue_file_whose_fields_dont_fold`: a warn with no
    line number.
  - `test_a_lander_first_beside_a_pre_check_parts_place_is_not_said_to_wait_on_it`
  - `test_the_doctor_names_the_gate_that_holds_the_first_in_line` (free memory
    and load, each with no place held and beside a held place)
  - `test_the_doctor_names_the_spacing_while_the_last_start_holds_its_place`
  - `test_a_stale_ticket_at_the_head_is_not_the_first_in_line_described`
  - `test_the_doctor_says_the_window_after_a_whole_check_holds_the_first_in_line`
  - `test_a_poll_of_the_line_and_the_doctor_find_the_same_first_and_reason`: a
    real `slot` poll and the doctor give the same `front`.
- `test_check_slots.py`
  - `test_an_empty_env_of_the_live_first_process_says_nothing_of_its_tag`
  - `test_a_live_first_process_shown_with_another_tag_is_not_the_run`
  - `test_an_empty_env_of_another_process_keeps_no_run_alive`
  - `test_a_tagged_process_read_empty_once_is_read_again`: the second read uses
    the module's sleep, faked.
  - `test_a_signal_at_any_line_of_a_change_leaves_the_lines_lock_free`
- `test_precheck_owed.py`
  - `test_a_hold_signalled_as_the_lines_lock_is_let_go_leaves_no_ticket` (3
    points; POSIX only, marked): the exit is 128+SIGTERM, with no ticket and no
    holder file.
- `test_serve.py`
  - `test_the_probe_runs_the_preflight_in_a_tree_of_the_lanes_newest_branch`
  - `test_with_no_repository_a_line_that_needs_the_tree_is_not_tried`
  - `test_with_a_repository_from_each_of_two_machines_no_tree_is_made`: on the
    old code it fails with `KeyError: 'preflight_where'`.
  - `test_a_missing_program_is_still_a_failing_preflight_line` (no repository,
    a repository)
  - The existing probe test now expects "not tried" for a line that exits
    non-zero with no repository.
- `test_lane_doctor.py`
  - `test_a_line_that_needs_the_tree_passes_in_a_tree_of_the_lanes_repository`
  - `test_a_line_that_needs_the_tree_is_not_tried_where_the_lane_holds_none`
  - `test_a_preflight_line_whose_program_is_missing_is_still_a_warn`
  - `test_a_failing_line_in_the_lanes_tree_names_the_private_files_it_lacks`
  - `test_an_answer_of_an_older_far_side_reads_as_before` (passes, fails)
  - The existing failing-line test now gives the fake lane a repository, so its
    line still fails there. Its assertions are unchanged.

Owed on Windows and macOS (not run there here): `tests/test_doctor.py`,
`tests/test_check_slots.py`, `tests/test_precheck_owed.py`,
`tests/test_serve.py`, `tests/test_lane_doctor.py`. All runs here were on
Linux. The tests that need Linux or POSIX say so through the existing markers.

## Suites run

All runs were on Linux with Python 3.12.3, as a user other than root, umask 022, under
`tini`.

- Whole `packages/rounds` suite (`-n 4`), once: **8610 passed, 68 failed, 5
  skipped in 542.6 s** (544 s wall).
  - All 68 failures are in `tests/test_rule.py`. No changed file touches it.
  - The same 68 fail at the start commit with these changes stashed: 68
    failed, 99 passed.
  - Cause: the tests give `moxi rounds rule` its optional positional `ITEM` after the
    options. Python 3.12.3's argparse leaves it unparsed ("unrecognized
    arguments: ..." for the item), while 3.13 parses it. Shown with a three-line parser on
    both versions. The sandbox has 3.12.3, so this is not from these changes.
- After the last change to `serving.py` (a time budget for each git command)
  and the two-repositories test, these files were run again:
  `test_serve.py test_lane_doctor.py test_doctor.py test_check_slots.py
  test_precheck_owed.py`, with **588 passed, 1 skipped in 32.7 s**.
- Earlier, after splitting `_try`, the check-line files: 1057 passed, 1
  skipped in 54 s.

### Five runs under `-n 2`

Each run covers these 10 tests: the 4 new `test_check_slots.py` tests on run
liveness, `test_a_signal_at_any_line_of_a_change_leaves_the_lines_lock_free`,
the 3 cases of `test_a_hold_signalled_as_the_lines_lock_is_let_go_leaves_no_ticket`,
and the two old tests,
`test_check_slots.py::test_a_live_first_process_named_by_pid_and_start_time_is_the_run`
and `test_precheck_owed.py::test_a_waiting_hold_sent_a_signal_leaves_no_ticket`.

- Before the last `serving.py` change: 5 of 5 runs had 10 passed, about 2.2–2.3
  s each.
- On the final code: 5 of 5 runs had 10 passed, in 38.6 s, 2.6 s, 3.6 s, 2.6 s
  and 2.3 s. The first run's time came while the static check was building the
  repo's environment beside it.

No failure and no flake was seen.

### Repo checks

- `uv run --locked moxi-dev check --static`, from the repo root, before the
  commit: **exit 0** in 324.6 s. These checks passed: tags, refs, names, ruff,
  renames, release, pronouns, machine, times and reads. An earlier run had
  found a parameter name in `tests/test_serve.py` that the names and renames
  checks don't allow. It was renamed before this run.
- `uv run --locked moxi-dev check --only lint`: **exit 1**. The only finding is
  the known deptry `DEP001 '_wmi'` in `packages/moxi-dev/tests/test_kit.py`.
  The rounds lint passes, and sync passes.

## Failures seen and their cause

- `tests/test_rule.py`, 68 tests: from Python 3.12.3's argparse, as above;
  they fail the same way at the start commit.
- While building, the old probe test's wording for a passing line changed and
  then changed back. The final wording for a line that passes with nothing
  untried is "the preflight of {repo} passes there", as before.
- `moxi-dev check --only lint`: the known `_wmi` DEP001 from deptry in
  `packages/moxi-dev`; not in these files.

## Scan

Run from the repo root: `timeout -s INT -k 30 600 uv run --locked moxi publishing scan --ci --rev HEAD --from d05cf9a394e7a947038ee76564112c51f2439f61 .`

- On the code commit, before this report was added: **exit 0**. It printed
  nothing besides uv's own build lines.
- I also read the whole diff from the start commit myself. It has no home
  path, machine name, user name, token or key.
- The scan runs again on the commit that adds this report before the push. Its
  exit code is in the push's own record, not here, because this file can't
  hold the result of a scan of itself.

## Deploy

- Upgrade `moxi-rounds` on each lane machine as well as here. Only a far side
  with this code runs the probe's lines in a tree. An older far side still
  answers: the doctor reads its answer as before, so lines that need the repo
  still warn there until it is upgraded.
- The frames version is unchanged, and the answer only gains a key, so either
  side can be upgraded first.
- No settings, no file formats and no migration.

## Notes

- The tests in the five files above are owed on Windows and macOS.
- Of the decisions above, two weigh most:
  - A non-zero exit in an empty folder now reads as "not tried".
  - Handlers that don't ask `held_back`, such as Python's default SIGINT, are
    still not held back.
- `tests/test_rule.py` fails on Python 3.12.3. It passes on a Python whose
  argparse parses an optional positional after options, such as 3.13. Nothing
  here changes that.
