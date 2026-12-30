# Build report: moxi/pictures-beside-checks B2 (cloud session)

Branch `claude/cloud-build-pbc-b2`, base f9af1df168cffae91e08ba07e9eef1799573a113, one
package: `packages/rounds`. Three slices, each committed with its tests green and
pushed. The `ci/queue-0ea338773ce6-1139` ref was gone; the base was fetched by its id.

## S1: both halves in one run (commit 0723acf1b)

What it built:
- `render_step.render` shoots the tip `S` and then the merge base `M` in one run,
  under the one check-lock place, both in a detached worktree kept in the build's
  scratch folder (`render_step.WORKTREE`, `render-worktree`). `check_out` moves it to
  each half's commit (`checkout --force --detach`, `clean -d`, ignored files kept);
  a worktree that is gone or can't be moved is made again, a stale registration pruned
  as `_drop_worktree` does. The build's own worktree is no longer read for its branch
  or its cleanness and is never shot: uncommitted work there no longer refuses a run.
- **The step that readies the base half is `render_step.prepare_base(root, place,
  merge_base)`**, the one place that does so, for the open fixes-rounds-3 B1 build to
  add its test-file step at the merge.
- Each half with a valid index writes `half.json` (`shot_at`, `tip`, `merge_base`);
  `half_problem` refuses a half whose two commits are not the run's, so a stale tip
  half is never compared with a new base.
- `compare` reads each picture by its key (page, data, width, band, theme, plus a
  count where one key repeats on a page) by the bytes of its tiles: `same`,
  `differs`, `new`, `gone`, with `files` and `base_files`. `compare.json` goes in the
  set's folder and is copied as `shots-B<n>-<S12>-compare.json`; the base index as
  `shots-B<n>-<S12>-base.json`.
- `render.ran` gains `merge_base`, `base_half` (head, argv, exit code, folder, pages,
  missing, problems, output; None where not run) and `compare` (the counts; None with
  no compare). `events.py` declares the three fields.
- A set is recorded while `S` is still the branch head or an ancestor of it; a
  rewritten branch records nothing and says so. A failed base half leaves the tip set
  standing with no compare; a failed tip half shoots no base.
- finish and drop remove the kept worktree before the scratch folder goes
  (`sweeping._drop_render_worktree` -> `render_step.remove_worktree`).
- The CLI prints the compare's counts, or the failed base half's exit and output.

Tests (test_render_step.py): test_both_halves_are_shot_in_the_kept_worktree_and_compared,
test_a_command_whose_pictures_differ_reads_differs,
test_the_kept_worktree_is_moved_to_the_next_tip_or_made_again,
test_a_failed_base_half_leaves_the_tip_set_standing, test_a_failed_tip_half_shoots_no_base,
test_a_set_is_recorded_while_its_tip_is_on_the_branch_line,
test_a_rewritten_branch_records_nothing_and_says_so,
test_a_half_counts_only_with_the_runs_two_commits,
test_the_compare_reads_bytes_alone_and_names_new_and_gone; the memory/place tests now
expect two command calls under one place.

Runs (this sandbox, Linux, -n 2): the five test_render_* files 123 passed; events,
module, sweep, build_drop, finish, stretches, next, removal 608 passed, 2 skipped.
names, refs and ruff clean.

For the next slice: the stand-in's pictures were the same at both halves, so every
set was equal; S2 made them differ unless the mode is `same`.

Note: this commit's subject runs into its body (no blank line after the subject). It
was pushed before I saw it, so it is left as it is.

## S2: which set serves the tip (commit 8eca0b65e)

What it built:
- `Owed.serves`: the newest tip set whose `S` is the tip, or an ancestor of it from
  which no first-parent commit owes pictures by the owed rule (a stage with
  `render_pages` makes every commit owe). `render_step.serving(owed)` is the one
  question; `next` (`move`) and the verb (`_look`) both ask it. While a set serves the
  tip the verb refuses with nothing shot, judged or not, unless its base half failed
  (`failed_base`), which a run tries again.
- `is_equal_set` / `is_read_set`: a set whose compare reads every picture `same`
  counts as read with no judge, as an empty set does, while no render finding is open
  (`last_verdict`, `logged`).
- `move` sends the serving set to the judge; a verdict counts as having read it when
  it is newer than the set and names the tip or `S`. `next` names `S` as the report's
  head where the tip moved on.
- `looked_at`: the judge's `reads` list only the pictures that differ, are new or
  are gone, each with its base files, and every picture of the page of each open
  finding; a set with no compare is read whole. A failed base half is named in `next`
  with the command that tries it again.

Tests: test_an_equal_set_is_read_with_no_judge,
test_an_equal_set_with_a_finding_open_goes_to_the_judge_with_its_page,
test_the_judge_reads_only_what_differs_each_beside_its_base,
test_a_set_with_no_compare_is_read_whole,
test_a_later_tip_that_owes_no_pictures_keeps_its_set_unjudged,
test_a_later_tip_keeps_a_judged_set_and_the_verdict_at_its_head,
test_a_later_tip_that_changes_a_page_owes_a_new_set,
test_the_verb_shoots_nothing_while_a_set_serves_the_tip,
test_a_failed_base_half_is_named_with_the_command_that_tries_it_again.

Runs: 17 files (render, events, module, sweep, build_drop, finish, stretches, next,
finish_gates, steps, board, build_times, verdict) 1148 passed, 2 skipped, 1 failed (a
missing comma in my own `next` line), fixed; test_render_step + test_next 197 passed.

For the next slice: the driver has no render row at this base (driving.py has none;
row 7 is B3's), so "the driver's row" asks nothing yet; B3's row should call
`render_step.serving`.

## S3: old faults and what is open at the change (commit 43cdead2e)

What it built:
- **The key's name is `picture`**: a render finding names the file of its picture in
  the tip's set, as compare.json names it; `base` names the base picture's file. Both
  are render-only report keys (`report_block`), kept on the verdict event.
- `render_step.base_problem`, read by `verdicts._before_unmet`: `before = true` is
  refused unless the set at the report's head has a compare, `picture` is a tile of
  one of its pictures of the finding's page, and `base` is a tile of the base picture
  the compare gives for that key. The key comes from `picture`, never from `base`. A
  picture not in the set is refused by name; a `new` picture or a set with no compare
  means the faults are the build's own. A finding set `no-action` that way needs a
  `[[wait]]` naming it, in the first report as well.
- `asking_base`, `_asking`, `BASE_RUN`, `Move.failed`, `render(at_base=...)` and the
  next line for `--at base` are gone. `--at base` is refused with a line naming
  `moxi rounds render ROUND B<n>`.
- Older forms: a set with no compare.json is judged whole; a finding an older report
  marked `before` with no picture (`_old_before`) is still answered by a base run on
  record, and while it is open and the serving set has no compare, `next` names the
  verb, which the serving refusal lets through, and both halves at the same tip settle
  it; an older rounds reading a new `render.ran` sees a set with pages and asks for
  the judge (the new fields are additive).
- The judge's criteria say to give `picture`, and `before`/`base`/`no-action`/wait
  only where the base picture of the same key shows the fault; a fault the build made
  worse is its own.
- README (command row, flows, render report, placeholder table per half, "Both
  halves", "The compare", "Which set serves the tip") and CHANGELOG: twice the time,
  what an agent still looks at.
- The half file's key is `shot_at`, not `at`, since `at` names a time here.

Tests: test_render_step.py: test_at_base_is_refused_with_the_plain_command,
test_an_older_reports_before_finding_takes_both_halves_at_the_same_tip,
test_a_base_run_already_on_record_still_answers_its_finding,
test_a_finding_marked_before_with_its_picture_asks_for_no_more_runs,
test_an_older_rounds_reads_a_new_equal_set_as_one_for_its_judge (the old base-run
tests are removed). test_verdict.py:
test_an_old_fault_passes_in_the_first_report_with_its_base_picture_named,
test_before_is_refused_unless_base_is_the_base_picture_of_its_own_key (5 cases),
test_a_page_with_no_base_picture_has_its_faults_as_the_builds_own,
test_an_old_form_finding_marked_before_is_settled_by_a_base_run_on_record;
test_a_render_report_is_recorded_with_each_finding_s_page and
test_a_base_set_counts_only_when_it_shot_the_finding_s_page changed to the new and
old forms; three old tests of the separate base trip removed. test_report_block.py:
the filled empty block gives `picture` and `base`.

Runs: the 128 rounds test files that mention render, sweep or verdict: 6527 passed,
2 skipped (604 s). Browser tests of rounds in Chromium (`-m browser`): 228 passed
(624 s). The other 142 rounds test files: 6301 passed, 4 skipped, 69 failed (934 s):
68 in test_rule.py, red at the base f9af1df as well (68 failed, 103 passed there with
test_contract.py, in a worktree of the base), and test_contract.py's module contract,
which my S1 code broke (a direct write_text); fixed in 503a30d31 below.

## Fix after S3 (commit 503a30d31)

The note a run writes when the merge base can't be checked out now goes through
`moxi.files.atomic_write`, as the module contract asks; new test
test_a_base_that_cant_be_checked_out_is_a_failed_base_half. test_contract.py and
test_render_step.py: 82 passed. test_render_step.py five times under -n 2: 81 passed
each time (80.8 s, 14.6 s, 15.2 s, 15.2 s, 15.2 s). names, ruff, times, refs clean. `moxi-dev check --static`:
exit 0 (tags, refs, names, ruff, release, pronouns, machine, times, reads, starts
pass). `moxi-dev check --only lint packages/rounds`: pass.

No page file of rounds changed, and no page of rounds reads a field this stage
changes (`web/` and the page handlers name none of shot_at, before, asking_base or
render.ran), so no picture set is owed for this stage.

## Decisions the design left open

- D1 (minor, forecloses nothing): the finding's picture key is named `picture` and
  holds one tile's file name as compare.json lists it; `base` must be one of the base
  tiles of that picture's key.
- D2 (minor, forecloses nothing): a set whose base half failed still serves the tip
  for the judge, but the verb does not refuse to run again at that tip, so the
  command `next` names can retry the base. The design says "if one serves, nothing is
  shot"; this is the one exception, so a failed base can be retried.
- D3 (minor): a picture key that repeats on one page (two shots with the same width,
  band and theme) gets a count (`again` in compare.json) so both are compared in
  order.
- D4 (minor): `before = true` is checked in any state, not only `no-action`, since the
  design says verdict refuses `before = true` unless base matches.
- D5 (minor, forecloses nothing): a verdict counts as having read the serving set
  when it is newer than the set and names the tip or the set's commit.
- D6 (note): the kept worktree is cleaned with `git clean -d` (untracked files go,
  ignored ones stay, so build output is kept); both halves share it.
- D7 (note): `render.ran` stays one event per run, the base half nested in it as
  `base_half`, not a second event.
- D8 (note): the driver has no render row at this base; nothing was added there (B3).

## The cloud session

- The notes copy: /home/user/moxi-notes, 760M, 36634 files; its clone time can't be
  told from here. Read: notes/designs/pictures-beside-checks/cloud-prompt-b2.md,
  brief-b2-build-1.md, base-b2-1.md (diffed against the brief: the same commission
  plus the design text), note-b2.md, lead-notes.md, slices-b2.txt, design.md (whole),
  recheck-v2.md (the first 80 lines, with L6 and L14). Not read: b1-build.md (B1 is
  another package and branch). Missing files: none the brief or the design sent me to
  (b2-build.md is the report, written here as CLOUD-REPORT.md).
- Not possible here: the rounds commands (claim, next, check, merge-target, finish,
  switch; no round store); mini-2 and mac-1 runs; `moxi repo rules` and its
  Commit-Check trailer (commits carry no trailers and end with [skip ci]); the
  module-shaping and commit skills (CONTRIBUTING.md's naming and comment rules
  followed instead: new public names in sorted `__all__`, bool keywords, `_dir` names,
  no `at` for a non-time); Firefox, WebKit, a render set and a look at render-test
  pictures.
- Installed or worked around: uv's native-tls config, the checker user, uv and the CA
  bundle copied, tini (about 1 minute together); Chromium 1243 linked as the revision
  1248 Playwright asks for (under 1 minute); the first baseline run of the whole rounds
  suite ran in the background, was overtaken by my edits through the editable install
  and stopped at its 25-minute bound at about 78% (wasted, about 25 minutes of test
  time; I did not stop it by hand, per the rule on stopping processes).
- Times (UTC): first command 09:36:41; last code push 11:14:50; the report's push
  follows at about 11:17.
- Test and check wall time: about 25 min of a wasted baseline, then about 3 min S1,
  4 min S2, 10 min S3's wide run, 10.5 min browser, 3 min static and lint, 15.5 min the
  other files, 1 min the base check of test_rule, 2.5 min the five repeats: about 75 of
  the 100 minutes.
- Tokens, taken 11:14:55 UTC from this session's transcript under /root/.claude/projects
  (each assistant message counted once by its id): input_tokens 284,
  cache_read_input_tokens 32442920, cache_creation_input_tokens 287426, output_tokens
  118388, requests 150.

## Hand-in

state: done
left: none
owed: Windows run: on mini-2, uv run --locked python -m pytest packages/rounds/tests/test_render_step.py packages/rounds/tests/test_verdict.py packages/rounds/tests/test_report_block.py -n 2
owed: macOS run: on mac-1, uv run --locked python -m pytest packages/rounds/tests/test_render_step.py packages/rounds/tests/test_verdict.py packages/rounds/tests/test_report_block.py -n 2
owed: Firefox and WebKit runs of rounds' browser tests: uv run --locked python -m pytest packages/rounds -m browser --browser firefox --browser webkit -n 2
owed: the queue's check of the tip: moxi rounds check moxi/pictures-beside-checks B2 --wait
owed: test_rule.py's 68 failures are red at the base f9af1df too; not this stage's

All three slices are built: S1 in 0723acf1b, S2 in 8eca0b65e, S3 in 43cdead2e, and a
contract fix in 503a30d31, on claude/cloud-build-pbc-b2. Nothing is uncommitted. The
changed test files are test_render_step.py, test_verdict.py and test_report_block.py;
the source files render_step.py, next_step.py, verdicts.py, report_block.py, cli.py,
events.py and sweeping.py, with README.md and CHANGELOG.md. No switch was added and no
deploy step is needed. The step that readies the base half is
`render_step.prepare_base`. The driver's render row is B3's: it should ask
`render_step.serving`. The builder does not finish; the lead queues the finish.
