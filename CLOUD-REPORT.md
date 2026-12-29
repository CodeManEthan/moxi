# B1 build: the 10 small fixes of rounds

Built in a cloud session, on the branch `claude/cloud-build-fxr2-b1`, from the base
5de951b9426803350347e05169db523fd9cf1114. This report stands for `b1-build.md`.

## Slice 1: every fix of small-fixes.md

Five fixes made, one commit each; five left out, each with why. Every made fix has a
test that fails against the code without it (each checked by putting the fix's source
files back to the commit before and running the new tests: all red there).

| Fix | Result | Commit |
|---|---|---|
| render-base-set-page-newer-than-base | left out | none |
| rounds-rest-leg-passes-its-54-minute-bound-on-githubs-windows | left out | none |
| rounds-close-writes-over-a-report-named-retro | made otherwise | 7d2f425f |
| render-step-counts-a-merge-of-the-target-as-the-builds-change | made | c85b283e |
| fix-list-holds-a-packages-fixes-until-the-open-groups-round-closes | left out | none |
| rounds-page-tests-of-reading-again-unsteady-on-windows | left out | none |
| drive-dry-run-lists-parked-stages-as-would-commission | made | 2a98813c |
| driver-briefs-lack-the-machines-load-line | made | aa573260 |
| driver-cannot-be-kept-to-named-rounds | made | dac4b0ae |
| driver-check-job-may-run-on-the-harness-that-built-or-fixed | left out | none |

Each fix that is left out goes back to wait before the finish, with
`moxi rounds fix back moxi NAME --reason TEXT` (the lead's to run; no round store here).

### render-step-counts-a-merge-of-the-target-as-the-builds-change: made (c85b283e)

`render_step.owed` now reads a merge of the target in a new way. A merge counts as a
merge of the target when a parent after its first is the target's head or under it. Such
a merge owes the step only for the paths it changes against its first parent that also
differ from that parent, which is the target's side. So a clean drift merge owes nothing.
A conflict resolved in a page's file owes that file, and so does a path both sides
changed. The build's own page commits still owe the step, before or after the merge.
Every other commit is read as before. The README's render rule and the module's
docstring say so, and the CHANGELOG has an entry.

Tests, in `packages/rounds/tests/test_render_rule.py`, not the named
`test_render_owed.py`. The rule's own tests live in test_render_rule.py, and one of
them, `test_the_target_moving_under_the_build_owes_nothing_until_it_is_merged_in`,
asserted the old reading (a clean merge of main owed page.html). It is now
`test_a_clean_merge_of_the_target_owes_nothing`. The two new tests are
`test_a_merge_of_the_target_owes_the_page_file_whose_conflict_it_resolved` and
`test_the_builds_own_page_change_owes_after_a_merge_of_the_target`.
`test_the_drift_gate_never_names_the_render_step` asserted that the render step was
owed after a clean merge of main. Its merge now resolves a conflict in page.html, so it
still reads the drift gate while the step is owed.

The rule is the intersection of the two diffs, not only "differs from the target's
side". On the target's side alone, a page file the build changed before its last render
verdict would make every later merge owe it again.

### rounds-close-writes-over-a-report-named-retro: made otherwise (7d2f425f)

The fix's text offers three ways. This build takes the first: `verdict` refuses a
report that is the round's own `retro.md` or `round-note.md`, the two files rounds
writes in the round's folder. The refusal says why and names another name to use
(`retro-report.md`), and the log is left as it was. The change is in `verdicts.py`, not in the named
`rendering.py`. The third way, where the close leaves a file that is not its own and
says so, has no channel to say so from: the render runs after the append and prints
nothing, and the close command's output is in `closing.py`. Refusing at the verdict
means the report is never lost and nothing has to be said later. Also, round-note.md is
written over at every write, not only at the close.

Tests: `test_retro_step.py::test_a_report_named_as_a_file_rounds_writes_is_refused_and_the_retro_kept`
(both names). `test_verdict.py`'s helper `other()` itself named its retro report
`retro.md`, which shows the name is the natural one. It now writes `<kind>-report.md`,
and the one assertion of the recorded path follows it.

### drive-dry-run-lists-parked-stages-as-would-commission: made (2a98813c)

The dry run of row 1 (`driving._row_one`, new `_would_start`) now reads each stage of the
plan in the same way and order as `starting.start_round`. It is left out when the
round's flow has no build step. A stage of another round, or one built already, gives
no line. A parked stage reads `declined`, with
`B<n> is parked: <hold>; the self-start passes it over`. A ready stage whose project's
log can't be read reads `declined` with why. Only a ready stage that none of those hold
reads `would-queue`. One part of the real pass is not mirrored: taking up a start that
was cut off. It is not asked for, and its reader `starting._cut_off` is private.

Test: `test_driving.py::test_a_dry_run_says_a_parked_stage_is_passed_over_with_its_hold`.
It also runs the real `start_round` and checks that it passes the stage over.

### driver-briefs-lack-the-machines-load-line: made (aa573260)

A new round setting, `drive_load_line` (a string, `""` as shipped), holds the load line
of the machine the driver's queue jobs run on. It is set in that machine's own config,
never in shipped code. Each fix and check brief the driver writes carries it in a
section of its own, `## The machine's load line`, after the repo's lines for the role.
That section says it holds over any other line above on tests and workers. Where it is
empty, nothing is written. `briefing.write` takes it as `load_line`, a keyword that only
the driver passes, so briefs written by hand don't change. This touches `briefing.py`
too, because that is where a brief is put together; the fix's text says to read there
first.

Tests: `test_driving.py::test_the_drivers_fix_and_check_briefs_carry_the_machines_load_line`
and `::test_with_no_load_line_set_the_drivers_briefs_carry_none`. The pinned settings
sets in `test_settings.py` and `test_project_settings.py` gain the key.

### driver-cannot-be-kept-to-named-rounds: made (dac4b0ae)

A new round setting, `drive_rounds` (a list of strings, `[]` as shipped), names the
rounds the `drive` switch is kept to, each by its slug or as `<project>/<slug>`. When it
names any, the driver runs rows 3 to 5 only for those rounds, and every other round of
the project is driven as it would be with `drive` off. Row 1 (`start_when_ready`) and
row 6 (`land_command`) keep their own switches. The setting turns nothing on: `drive`
must be on as well.

Tests: `test_driving.py::test_drive_kept_to_other_rounds_leaves_this_one_to_hand` and
`::test_drive_kept_to_named_rounds_drives_each_of_them` (by slug and by whole name),
plus the pinned settings sets.

### render-base-set-page-newer-than-base: left out

The wanted run, `render --at base`, would lay the tip's test file over the base's
product code. That needs a rule for which of the tip's files are "the test file", and
the text gives none. Taking only the files the build added misses the common case: a
render test added to an existing test file. Taking test files by a naming convention
(`tests/`, `test_*`) is a behaviour the text doesn't name, and rounds works on any
project. Taking them by a new setting (globs of the files to lay over) is a new setting.
The other way the text offers, a verdict that takes a named set made by hand, is a new
surface. Both are for the lead to choose. What I found: the base run is in
`render_step.render`'s `act`, where `git worktree add --detach` checks out the base
into `render-base`. A lay-over would go right after that, before `run_held`.

### rounds-rest-leg-passes-its-54-minute-bound-on-githubs-windows: left out

The text makes the split conditional on a second uncancelled run doing the same. The
queue workflow's runs read through GitHub's API show none. In run 52394667086 (the one
the fix names, main 838ea22c7f), rounds-windows (rest) failed, from 22:40:24 to
23:39:49. The later uncancelled runs (52457180168, 52465854832 and 52480830080, all
`failure`) skipped rounds-windows altogether. Every other queue run since was
cancelled. Nothing in `.github/workflows/queue.yml` changes.

### fix-list-holds-a-packages-fixes-until-the-open-groups-round-closes: left out

The code doesn't hold a package's fixes until the group's round closes. `small_fixes.outcome`
reads a group as `LANDED` at the first `finish.done` of its round
(`questions.finished_stages`), and `Listing.open_claims` leaves a `LANDED` group out.
So the hold already ends when the build finishes, with the round still open on its
switches. The existing
`test_small_fixes.py::test_the_pass_waits_for_an_open_group_of_the_package_and_makes_one_after_it_landed`
covers exactly that, and it passes. fixes-rounds-1's round note in the notes copy has
`finish.done` (event 45) at the landing, before its switch and its question. Two gaps
remain, and neither is the cause the text gives:

- a queue member recorded `queue.landed` whose finish was refused (merged, not finished);
- a build dropped in a round that stays open, where the text's "(finished or dropped)"
  would end the hold but the fixes would stay in the group.

The other hold of the plan is "an open build of the project changes one of its files"
(`open_changes`, read for every open build in any round). It may be what held the fixes
seen. With no cause established in the code, nothing is changed.

### rounds-page-tests-of-reading-again-unsteady-on-windows: left out

The red is seen only on Windows, and its cause (the server's restart on the same port,
the stream's reconnect delay, or the test's 20 s) can't be run or read here. The logs
the fix names are on the lead's machine. In Chromium on Linux the whole of
`test_browser_page.py`, the three tests named included, passes: 128 passed in 350 s at
-n 2. Nothing was changed by guess.

### driver-check-job-may-run-on-the-harness-that-built-or-fixed: left out

The driver marks a step queued with `step_workers.mark(..., harness=None)`, and the
launcher's pull takes the mark's `harness` as the list of harnesses the job may run on
(`queue.harness_list`: `a,b` or `any`). That list has no form that leaves a harness out.
The harnesses that can take a job come from the launcher's rotation for its work
(`queue._rotation_harnesses`), which rounds can't read. Rounds can find the harness that
built or fixed from the step's claims. But to name "every other harness that can take
it", it needs the launcher's rotation, or a new exclusion form in the launcher's harness
list. Both are in another package (launcher), so the fix is left out.

### Tests and checks

- The rounds suite, all non-browser test files, run in four parts at -n 2:
  3594 + 3262 + 2853 + 3025 passed, 6 skipped. 68 failed, all in `test_rule.py`
  (`moxi rounds: error: unrecognized arguments: Q1`). test_rule.py gives the same 68
  failures at the base 5de951b, so the commits here don't cause them. This sandbox's
  Python is 3.12.3, and the argparse of that patch release is a likely cause. Not
  mended.
- The rounds browser tests in Chromium, `-m browser`, at -n 2: `test_browser_page.py`
  128 passed in 350 s; the other seven browser files together, 85 passed in 216 s. No
  other rounds test file has a browser mark.
- Before each commit: `moxi-dev check --only names packages/rounds` and `ruff check` on
  the touched files, both clean. Before hand-in: `moxi-dev check --static` and
  `moxi-dev check --only lint packages/rounds`: both exit 0. --static reads "packages:
  none" because it counts against the old main GitHub holds.
- Changed test files, for the lead's runs on Windows and macOS:
  `packages/rounds/tests/test_render_rule.py`, `test_retro_step.py`, `test_verdict.py`,
  `test_driving.py`, `test_settings.py`, `test_project_settings.py`.

### What the next slice must know

There is no next slice. The two new settings are off as shipped and are switches; see
the decisions.

## Decisions the design left open

1. Render merge rule: a merge of the target owes only the paths that differ from both
   its first parent and the target's side, not from the target's side alone. Weight
   minor; it forecloses nothing.
2. The retro report: the refusal at `verdict` was chosen of the three ways the fix's
   text offers, and it also covers `round-note.md`. Weight minor; a later close that
   keeps a file not its own is still open to add.
3. `drive_load_line` is one line per machine config (`defaults`, or a project's table),
   carried only by the driver's fix and check briefs. Briefs written by hand don't
   carry it. Weight minor; a per-lane line can be added later.
4. `drive_rounds` keeps rows 3 to 5 only. The self-start and `land_command` keep their
   own switches. Weight minor; it forecloses nothing.
5. Switches (recorded here, since there is no round store): `drive_load_line`
   (`rounds:defaults.drive_load_line`, empty as shipped; the operator or lead sets it
   in each queue machine's config, `--needs operator`) and `drive_rounds`
   (`rounds:defaults.drive_rounds`, empty as shipped, which is every round, so nothing
   changes until it is set; `--needs lead`). No deploy step otherwise.

## The cloud session

- The notes copy was at `/home/user/moxi-notes`: 741M, 35,582 files. Its clone time
  can't be told from here. I read, in `notes/designs/fixes-rounds-2/`:
  `cloud-prompt-b1.md`, `brief-b1-build-1.md`, `base-b1-1.md`, `small-fixes.md`,
  `lead-notes.md`, `slices-b1.txt` and `round-note.md`. I also read
  `notes/designs/fixes-rounds-1/round-note.md` (its history), and grep hits in
  `notes/handoffs/2026-12-28-fleet-helper-12.md`. The files I was sent to that are not
  here: the comms messages each fix names (`see: comms:...`); the logs win-usp.log and
  win-usp-base3.log (fix 6); and the commit skill and the module-shaping skill. I went
  on without each of them.
- What this session could not do that a builder on the lead's machine does: the rounds
  commands (claim, next, check, merge-target, finish, switch, fix back); Windows
  (mini-2) and macOS (mac-1) runs; the commit step through `moxi repo rules` and its
  Commit-Check trailer; the skills (commit, module-shaping), so I read CONTRIBUTING.md
  instead, which gave the CHANGELOG, naming and comment rules followed here;
  Firefox and WebKit runs, a render set, and a look at a render picture.
- What I installed or worked around, with the time each took: uv's native-tls and a
  `checker` user with tini, about 1 minute; `uv sync --locked --all-packages`, about
  1 minute; Playwright asked for Chromium 1248 while 1243 is installed, so I symlinked
  1243 under 1248 in checker's cache, about 2 minutes. My first whole-suite run
  needed about 80 minutes, past its 55-minute bound, so I stopped it at 12% (all green
  so far) and ran the suite in four parts, which cost about 10 minutes.
- Times (UTC): the first command was at 19:04:25 and the last push, of this report, at
  about 20:24. Test and check runs took about 60 minutes of the 80 minutes of wall time:
  the four suite parts 26, the stopped first run 10, the browser runs 10, and the
  targeted runs, the base run of test_rule.py, the names, static and lint checks the
  rest.
- My own token count, read at 20:22 UTC from this session's transcript
  (`/root/.claude/projects/-home-user/<session>.jsonl`), each assistant message counted
  once by its id: input_tokens 331, cache_read_input_tokens 29,934,465,
  cache_creation_input_tokens 249,699, output_tokens 72,229, requests 173.

## Hand-in

state: done
left: the five fixes left out, each to go back to wait: moxi rounds fix back moxi render-base-set-page-newer-than-base --reason TEXT; and the same for rounds-rest-leg-passes-its-54-minute-bound-on-githubs-windows, fix-list-holds-a-packages-fixes-until-the-open-groups-round-closes, rounds-page-tests-of-reading-again-unsteady-on-windows and driver-check-job-may-run-on-the-harness-that-built-or-fixed
left: the changed rounds tests on Windows (mini-2): uv run --locked python -m pytest packages/rounds/tests/test_render_rule.py packages/rounds/tests/test_retro_step.py packages/rounds/tests/test_verdict.py packages/rounds/tests/test_driving.py packages/rounds/tests/test_settings.py packages/rounds/tests/test_project_settings.py -n 2
left: the same command on macOS (mac-1)
owed: Firefox and WebKit runs of rounds' browser tests: uv run --locked python -m pytest packages/rounds/tests -m browser -n 2 --browser firefox, and again with --browser webkit
owed: the render set at the tip, which this build owes no page for (it changes no web file): moxi rounds render moxi/fixes-rounds-2 B1, if the step reads owed
owed: the two switches recorded on the round: moxi rounds switch moxi/fixes-rounds-2 --key rounds:defaults.drive_load_line --how "set in each queue machine's own config" --needs operator --stage B1; moxi rounds switch moxi/fixes-rounds-2 --key rounds:defaults.drive_rounds --how "empty is every round; set to try the driver on named rounds" --needs lead --stage B1
owed: test_rule.py's 68 failures, red at the base too, read on the lead's machine: uv run --locked python -m pytest packages/rounds/tests/test_rule.py -n 2

Five fixes are built in five commits on claude/cloud-build-fxr2-b1 (c85b283e, 7d2f425f,
2a98813c, dac4b0ae, aa573260) and five are left out with why, above. Nothing of the
slice is uncommitted. The lead or the queue sends the tip to the check; the build does
not run finish.
