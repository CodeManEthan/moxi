# B6 build: the placing (moxi/starter-cloud-first)

Branch `claude/cloud-build-scf-b6`, from `ccdc120276c9c1ae4d0bf856d93adb2022609384` (main
as the lead's note names it). Every slice is built, all in `packages/rounds`.

## S1: the untimed row in cloud_send's count file

Commit `b3d859fdf` (rounds: an untimed row in the count of cloud sessions).

Built: `cloud_send.Sessions` takes an untimed row, added with `add(..., placed={round,
stage})`. It is stored as `"<branch>": {"added_s", "round", "stage"}` and has no end
time. It counts in `add`'s limit, in `others` and in `going`. Every call that only meant
another row keeps it as it is: the rewrite in `others`, `remove` of another branch,
`_drop_if_same`, `give_away`, `nothing_taken` and `note_nothing_taken`. A later timed
`add` of the same branch gives it an end, and `remove` drops it. `add(..., gone=...)` is
the sweep. Before the update, with the file's lock not held, `gone(row)` is asked about
each untimed row of another branch that is `UNTIMED_SWEEP_S` (600 s) old or more. In its
one `files.update` the add then drops only a row that is still the same one (same branch,
same `added_s`, round and stage). A `gone` that raises keeps its row; `UnfencedTest` goes
through. A file with no untimed row is written by the same code as before: `_written`
adds nothing when it has none. That keeps a check's count byte for byte as it was.

Tests: new `tests/test_cloud_send_untimed.py` (8): the row's shape and how it counts, the
add's limit, a branch's own row taken over, every other change keeping the row, the
sweep's ten minutes, a kept row whose log can't be read, the sweep dropping only the row
it read, and a check's file staying byte for byte as it was. Also every test file that
reads `cloud_send` or `cloud_place` (13 files, 707 passed, 2 skipped). Check: `moxi-dev
check --only names|refs|pronouns|machine|times|starts` on rounds and ruff were clean.

For the next slice: `Sessions.add` with `placed` and `gone` is the count's one add, and
`kind=` keeps a build's file apart from the checks'.

## S2: build.placed, build_place.place and its call from step_workers.mark

Commit `5717fd4c7` (rounds: place a queued build before its mark).

Built:
- `events.py`: `build.placed` (`stage`, `place`, `why`, `line`, `brief`, `week`,
  `branch`, `at_once`, `here_marked`; S3 adds `record`). Also a `_kept` row in
  `state._HANDLERS`, `board.EVENT_STEPS` (commission), the board's words ("build
  placed") and `test_events`' pinned list.
- `build_place.py`:
  - `ahead` reads, with no lock held, the brief (`read_brief`), `marked_here` and
    `where_now(..., pull=True)`. So the week is read once, with usage's pull on.
  - `place`, under the round's lock: a placing that stands (`placed_of`) gives nothing.
    Otherwise the fit is read again from the log and the brief, and a new answer counts.
    The week from `ahead` is used and is not read again. Then one
    `count(repo).add(branch, placed=..., gone=holds_nothing)`. A full count, a "takes
    nothing now" note (S1's add refuses an untimed add under it) or a count that can't
    be written (`NoResult`) places the build here with that reason. Any other failure
    also places it here; only `UnfencedTest` goes through.
  - The count is `cloud_send.Sessions` with a kind of its own (`count_kind`,
    `SESSIONS_DIR = "cloud-builds"`), so a check's file is never read or written.
  - `holds_nothing` is the sweep's read of a row's round log. `branch_of` fills
    `cloud_build.branch`.
- `step_workers.mark`: a `build` step marked `--queued` with a stage reads `ahead`
  before `write.record`. In `make_events`, in the same hold, it appends the
  `build.placed` entry after `brief.sized` and before `step.worker`. The self-start
  (`starting._start` → `_carry` → `step_workers.mark`) and the driver's queued marks go
  through the same spot, so every queued build is placed there, once.
- With `start` empty, `fit_of` stops at line 1: usage and cloud are not loaded, no other
  round's log is read and no count file is made. `queue_work` is unchanged in this
  slice.

Tests: new `tests/test_build_placing.py` (13 in this slice):
- with start empty, a mark places here once, before the mark, and reads nothing more;
- a self-start places before its mark;
- three builds in one tick with `at_once` 2 give two cloud and one here;
- a "takes nothing" note places here;
- a count that can't be written places here and the mark goes on;
- a check's count with rows from before is unchanged after a build's add;
- a killed command's row is taken over by the next mark;
- a row never recorded is kept ten minutes and swept after;
- a row still held is not swept;
- the week is read once, with pull on and no lock held: another writer marks the same
  round from inside usage's `room`, with `wait_s=1`;
- at the week's stop the build is placed here;
- a fit that changed under the lock counts;
- two rounds placing at the same moment with one place left get one each: two real
  processes released by one file.

Also 17 test files that mark builds or pin event types (907 passed), and step_workers,
build_place, events, state, board, self_start and step_launch (777 passed). The checks
were clean, as for S1.

For the next slice: `placed_of` says what stands. It is the newest `build.placed` since
the build's commission, unless the build step was taken off the queue after it.

## S3: place --here and --cloud, the mark taken off, a dropped stage, queue_work, show and the board

Commit `2551276d4` (rounds: move a placing by hand, give a place back, show it).

Built:
- `moxi rounds place ROUND B<n> --here|--cloud --record PTR [--json] [--as NAME]`
  (`build_place.move`):
  - `--here` records `here`, line 5, `here_marked` true and `record`.
  - `--cloud` reads `where_now(pull=True)` before the lock, then records through
    `place(..., here_marked=False)`. That takes the mark to build here off, and the build
    is placed in the cloud or here by steps 2 to 4.
  - Both are refused while the build step is marked for the queue. The fix names the way
    on: `mark ... --step build --worker NAME, then place ... --record PTR`.
  - Both are also refused while a claim holds the build (`driving.holds`), and without a
    PTR of a known shape.
  - A cloud placing that is replaced gives its untimed row back.
- `marked_here(state, stage)` is the fit's line 5: the newest placing made by hand of
  the open build says so.
- The mark taken off: `mark B<n> --step build --worker NAME` on a build placed in the
  cloud drops its untimed row (`build_place.let_go`, from the state read under the
  mark's lock). Its next mark places it again.
- `drop ROUND B<n>` and a whole round's drop also give each open build's row back. A row
  whose stage was dropped where `let_go` did not run is swept at the next placing (test
  below).
- `Sessions.remove(branch, untimed_only=True)` drops only an untimed row.
- `step_launch.queue_work`: a build whose standing placing is `cloud` adds
  `place: "cloud"` and `command`, the words of `moxi rounds build ROUND B<n> --cloud
  --wait` (`build_place.send_command`; a list, as the finish row's `command` is). Any
  other placing, or none, gives the row as before. The launcher's pull still reads a row
  that has a brief as an agent's launch (`round_pull._is_command`), which is B5's to
  change.
- `show`: each open build's row has `placed` (place, why, line, branch, here_marked,
  record, at) or null, and the text gives `placed in a cloud session: …` or
  `placed here, on this computer: …` under the build's line. On the board, the build
  step's record gives a `placed` fact (`here: …` or `cloud: …`). No page file changed.
- README ("Where a build is built": the placing, moving a build, the verb rows) and
  CHANGELOG.

Tests: `tests/test_build_placing.py` gains 8, 21 in all:
- `--here` and `--cloud` refused under a queued mark, and taken after the mark is off;
- the mark taken off drops the row;
- refused under a claim;
- a flag without `--record`;
- `--cloud` takes the mark to build here off;
- a dropped build gives its place back;
- a row whose stage was dropped is swept at the next placing;
- `queue_work` writes nothing and gives the command for a cloud placing;
- show (text and JSON) and the board name the place and the reason.

The whole rounds suite (not browser) ran once on the S3 tree: 68 failed, 13092 passed,
10 skipped in 25 min 23 s. All 68 are in `tests/test_rule.py` ("unrecognized arguments:
Q1"). They are red at the base `ccdc12027` as well (68 failed, 102 passed there), so they
are not this build's. The two files that start processes or wait on a lock
(`test_build_placing.py`, `test_cloud_send_untimed.py`) ran five times under `-n 2`:
29 passed each time. rounds' browser tests in Chromium (`-m browser -n 2`) gave 228
passed in 10 min 22 s. Before hand-in, `moxi-dev check --only lint` on rounds passed:
3 contracts kept, and deptry found no issues. `moxi-dev check --static` passed every step
on the code. Its tag and machine-text steps flagged only this report (stage names, and a
home folder since reworded), which is no code.

## Decisions the design left open

1. **Taking the mark off is `--worker NAME`, not `--worker none`.** The design names
   `mark ROUND B<n> --step build --worker none`, but `step_workers.mark` refuses
   `--worker none` on a build step (`needs-builder`). The refusal and README name
   `--worker NAME`. Light; forecloses nothing.
2. **A placing stands only until its mark is taken off.** `placed_of` drops a placing
   once a non-queued `step.worker` for the build step comes after it, and the mark
   taken off gives the row back. So a re-mark places the build again, instead of
   keeping a cloud placing that no longer holds a place. A `place --here` or
   `--cloud` made while the step is unmarked comes after that mark, so the next mark
   keeps it. Medium: it is how rule 1 and "the mark taken off drops the row" fit
   together. It forecloses nothing B4 needs, since a send happens only under a mark.
3. **The build count's kind** (`build_place.count_kind`) is a `cloud_place.SendKind`
   with its own file (`cloud-builds/<project>.json`) and its record names
   (`build.placed`, `build.sending`, `build.sent`). Its `result_of` gives no end and its
   `read` reads no branch, since nothing is sent before B4. B4 gives the kind its real
   reader and ends. Light; forecloses nothing, and the file's folder name is the one
   thing on disk B4 must keep.
4. **The untimed row's shape** is a value that is a table, `{added_s, round, stage}`,
   under the branch's own key. An older Moxi's `_rows` skips it, and the checks' file
   never holds one. Light.
5. **A "takes nothing now" note refuses an untimed add** inside `Sessions.add`, so the
   note and the count are read in one update. A timed (check) add is unchanged.
   Light.
6. **What "a claim stands" means for `place`** is the driver's own reading
   (`driving.holds`): a claim since the build's commission that no ended queue run of
   it released. A person's claim therefore holds until the build ends. Medium: a lead
   may find a claimed build that can't be moved. Nothing else is foreclosed.
7. **`place --cloud` reads no brief**, since none is given there, so lines 4 and 6 are
   not known and don't hold. B4's send gate checks the brief's size again (section 6,
   step 1). Light.
8. **The mark taken off and a drop give back only an untimed row.** A row given an end
   by a send (B4) stays until its time, since a session may be going. Light; it leaves
   B4 free.
9. **No module-shaping skill here.** The public surface added: `build_place`'s new names
   (in its sorted `__all__`), `cloud_send.UNTIMED_SWEEP_S`, the `build.placed` event,
   `place`'s flags, `queue_work`'s two keys and show's `placed`. It is all in rounds,
   where the design puts it. Nothing was moved to the core or another package, no
   version or floor changed, and no switch was added.

No new restriction or lost capability. With `cloud_build.start` empty, as it ships, the
only change a user sees is one `build.placed` (`here`, line 1) for each queued build, a
`placed here …` line in show, and a `placed` fact on the board.

Deploy step for the lead: none. No config, preset or migration.

## The cloud session

- **The notes copy:** at `/home/user/moxi-notes`, beside the checkout. 770M, 37073
  files. How long its clone took can't be told from here: it was there at the first
  command.
  - Read whole: `notes/designs/starter-cloud-first/cloud-prompt-b6.md`,
    `brief-b6-build-1.md`, `note-b6.md` and `slices-b6.txt`.
  - Read in part: `design.md` (sections 1 to 6, 8 to 13 and the B6 entries of the data
    block), `base-b6-1.md` (its commission and the end of its copy of the design) and
    `lead-notes.md` (searched, not read whole).
  - Not read: `design-records.md` (named by the note for "preview records nothing"; the
    note's own words sufficed). No file I was sent to was missing.
- **What this session could not do that a builder on the lead's computer does:**
  - the rounds commands (claim, next, check, merge-target, finish, switch, mark): there
    is no round store here, and no switch was added;
  - the test machines: no mini-2, no mac-1, no `moxi remote run`;
  - the commit step: no `moxi repo rules` and no Commit-Check trailer; the commits carry
    `[skip ci]` instead;
  - the skills: no commit or module-shaping skill (CONTRIBUTING.md was read instead,
    and decision 9 says what was decided without module-shaping);
  - b6-build.md in the round folder: this file stands in for it.
- **What had to be installed or worked around:**
  - uv's `native-tls` (about 1 min);
  - a `checker` user, uv and the CA bundle copied, `safe.directory` and tini (about
    2 min);
  - the Playwright revision 1248 asked for, linked to the preinstalled 1243 under
    the `checker` user's `~/.cache/ms-playwright` (about 2 min);
  - a first baseline run of the whole suite, stopped at about 9% after 8 min so that one
    pytest ran at a time; its processes, a test's leftover git hook among them, were
    stopped by their own process group. Red tests were checked at the base instead.
- **Times (UTC):** first command 2026-12-30 16:41:31; last push about 18:09 (the
  report's own commit). Test and check runs took about 65 of the 88 min of wall time:
  the whole suite took 25 min, the browser run 10 min, a subset run cut at its 10 min
  bound 10 min, the base check of test_rule 2 min, the stopped baseline 8 min, and the
  rest went on targeted runs and the checks.
- **Tokens** (summed once per message id from this session's transcript under
  `/root/.claude/projects`, taken 2026-12-30 18:08 UTC): input_tokens 292,
  cache_read_input_tokens 29,089,403, cache_creation_input_tokens 242,111,
  output_tokens 90,351, over 156 requests.

## Hand-in

state: done
left: none
owed: rounds' browser tests in Firefox, `uv run --locked python -m pytest packages/rounds -m browser --ui-browser firefox -n 2`, and in WebKit where CI runs it, `--ui-browser webkit` (Chromium ran here)
owed: Windows run of the touched tests, `uv run --locked python -m pytest packages/rounds/tests/test_build_placing.py packages/rounds/tests/test_cloud_send_untimed.py packages/rounds/tests/test_build_place.py packages/rounds/tests/test_step_workers.py -n 2` on mini-2
owed: macOS run of the same command on mac-1
owed: the scoped check at the tip, `moxi rounds check moxi/starter-cloud-first B6 --wait`, sent by the lead or the queue

All three slices are built and pushed. `tests/test_rule.py`'s 68 failures are red at
the base as well.
