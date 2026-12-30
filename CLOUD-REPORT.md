## Fix pass (pbc-b2-f1)

Branch `claude/cloud-build-pbc-b2-f1`, started at 15cb44fbcd59ee708c94d80ac7b8f886859e8f48
(the first builder's tip; the brief's 9f33e56a1a, made again under another hash). One
package: `packages/rounds`. No merge: the cloud prompt forbids a merge or fetch of main,
so `moxi rounds merge-target` was not run and nothing of main came in.

All eleven findings of verify-b2-pbc-b2-vb1.md are fixed in one commit, since they share
`render_step.py` (the verb, the compare and the serving set) and could not be split into
green commits by finding without rewriting the same functions twice.

### Each finding

- **L21 (blocker).** `check_out` now runs `git clean -ffdx` in the kept worktree after
  each checkout, for the tip half, the base half and every later run, a fresh worktree
  included, and reads the worktree back (`git status --porcelain -z --ignored=matching
  --untracked-files=all`, `_left_over`). A path still there fails that half by name
  (`NotReady`): a tip half refuses the run, a base half is a failed base half; nothing is
  shot on what is left. The folder and its registration stay between runs. No setting
  for folders to keep. Tests: `test_an_ignored_build_output_is_never_shot_at_another_commit`
  (the finding's own case: the stand-in builds an ignored `dist/` only when absent, from
  `page.html`, and shoots it; the halves read `differs`, and a second run at a new tip
  shows the new page; red with `clean -fd`, checked),
  `test_a_nested_repository_in_the_kept_worktree_goes_before_a_half` (a `git init`ed
  folder in the worktree; red with `clean -fd`),
  `test_a_path_left_after_the_clean_fails_its_half_by_name[tip|base]`.
- **L22 (blocker).** Each compare picture carries an `id`, its key's fields joined by
  `|` (`picture_id`), and the next lines name it. `base_problem` takes `picture` as an
  id or as a file; a file that is a tile of more than one picture is refused, naming the
  ids and asking for one, and `base` must be a base file of that one picture. The judge's
  criteria and the README say so. Tests (test_verdict.py):
  `test_a_shared_file_names_no_key_and_the_base_is_tied_to_the_pictures_id` (2 cases:
  the shared file is refused; the hidden picture's id with the shown base file is
  refused), `test_an_old_fault_on_a_shared_file_passes_when_named_by_its_id`.
- **L23 (blocker).** Before a checkout or a removal, the scratch folder is proven the
  build's by the removal rule's own A checks (`scratch_place` over `removal._owned`:
  machine, place, real folders, marker), and the worktree in it by `worktree_problem`: a
  real folder, not a link, whose `.git` file names a folder under the repo's
  `worktrees`, that git lists there as detached. A folder that fails is never moved or
  removed: the run refuses naming why, and finish and drop keep the whole scratch folder
  with a `Kept` naming the worktree (`sweeping._drop_render_worktree` now runs after the
  scratch proof and its answer keeps the scratch folder). The `rmtree` fallback of
  `_drop_worktree` is gone: a proven worktree git can't remove is kept and said. Tests:
  `test_a_kept_worktree_that_fails_the_proof_is_never_moved_or_removed[folder|other
  checkout|link]` (each holds a file that survives the run and `remove_worktree`),
  `test_a_drop_keeps_the_scratch_dir_whose_worktree_fails_the_proof`.
- **L24 (major).** The compare names what neither half settles, `unseen`: a page asked
  for and named missing, a page with no shot, a width of `widths` a page has no light
  shot at, one of `dark_widths` it has no dark shot at, a page whose `clipped` reads cut
  text, each at either half; `counts` and `render.ran`'s `compare` carry its count
  (`UNSEEN`). `is_equal_set` requires none, and `looked_at` reads such a set whole, with
  `next` listing each item. A `same_as` picture is compared by every tile of the shot
  whose `files` hold the file it names. Tests: `test_a_set_with_something_unseen_is_never_equal[same+clipped|same+narrow]`,
  `test_the_compare_names_missing_pages_widths_and_clipped_reads`,
  `test_an_aliased_shot_is_compared_by_every_tile_of_the_shot_it_names`. The stand-in
  now shoots every requested width (the others as `same_as`) and gives a clipped read
  only with `+clipped`, so the existing counts changed from 2 to 5 pictures a page.
- **L25 (major).** A `RoundsError` from `checking.run_held` at the base half (a command
  that can't start, or no temp folder) is a failed base half with exit None and the
  reason as its problem, written to its output file; the tip set stands. A base
  checkout that fails is the same, with the base argv recorded. `next` names a failed
  half with no exit code by its problem, not as a timeout. Test:
  `test_a_base_command_that_cant_start_is_a_failed_base_half`.
- **L26 (major).** One build's runs, finish and drop meet at the build's render lock,
  `<shots>/<project>/<slug>/B<n>.lock` (`lock_path`, `moxi.files.lock`, never waited
  for): a run holds it from before its gate to after its record and prune; a second run
  is refused; `remove_sets` and `remove_worktree` keep what they would remove while it is
  held. Once the check-lock place is held the run reads its gate again (`write.look`)
  and refuses where it no longer holds. Each half is shot into `<S12>.new`, put in place
  (`_publish`) under the round's lock only when the run records a set; a run that fails
  or is refused leaves the published set as it was, and the staging folder goes.
  The record step refuses when the build ended meanwhile. `compare_of` reads a compare
  only where the event's base half took a set at its `merge_base` and the compare names
  the event's tip and merge base; `looked_at` and `base_problem` both read it.
  Tests: `test_a_render_refuses_while_another_of_the_build_holds_its_lock`,
  `test_finish_and_drop_keep_what_a_running_render_holds`,
  `test_a_published_set_stays_until_its_replacement_is_complete`,
  `test_a_run_whose_build_ended_meanwhile_records_nothing`,
  `test_the_gate_is_read_again_once_a_place_is_held`,
  `test_a_compare_counts_only_with_the_events_two_commits_and_base_half`.
- **L27 (major).** `is_judged` is the one reading of whether the serving set was read:
  an equal or empty set with no finding open at its line, or a render verdict newer than
  it naming its commit or the tip. `owed` (the finish gate's row) now owes the step while
  the serving set is not judged, and `move` uses the same function. `next` gives the
  judge the reads of the set `move` sends it, not the newest one. A refused retry keeps
  the judged set (L26's staging). Test:
  `test_a_retry_that_publishes_a_differing_set_at_a_judged_tip_owes_its_judge` (the
  verdict lands while the retry runs; the row was done before the fix).
- **L28 (minor).** `_serving` passes over a set whose commit is off the line to the tip
  and goes on to older ones; a newer set on the line that does not serve still ends the
  search. Tests: `test_a_retained_set_serves_a_rewritten_tip_that_owes_no_pictures`,
  `test_a_rewrite_that_drops_every_set_leaves_none_serving`.
- **L29 (minor).** `logged` picks the newest set at the tip with pages first, then asks
  whether it is equal. Test: `test_a_newer_equal_set_ends_the_wait_for_an_older_ones_judge`.
- **L30 (minor).** `tests/render_v1.py` keeps the older rounds' `render.ran` contract as
  it shipped: its declared and required fields and its readers' rules (`made_set`,
  `is_empty_set`, the log-only wait rule). `test_an_older_rounds_reads_a_new_equal_set_as_one_for_its_judge`
  now reads the unmodified line through the log reader and the fold (unchanged since the
  base) and then through those rules. `test_a_set_an_older_rounds_recorded_is_judged_whole`
  appends a standalone event with only the old fields and drives it through `owed`,
  `move` and `next`: it serves, goes to the judge and is read whole.
- **L31 (minor).** The base half's argv goes through `checking.recorded_argv`, as the
  tip's does. Test: `test_the_base_argv_is_recorded_with_home_paths_contracted`.

Decisions:
- D6 is replaced by the lead's L21 rule: the environment is built again for each half.
  A project with a slow setup pays it twice a run.
- `{shots}` names `<S12>.new` while a run lasts (README's placeholder table says so);
  the event and the index copies name the final folder. A command that writes its own
  path into its pictures would see the staging name.
- `unseen` is a new key of compare.json and of `render.ran`'s `compare` mapping, not a
  new event field. An older rounds ignores it and could read such a set as equal; it
  reads the stored counts only.
- A page's `cut = true` (content past its tiles) is not counted as unseen: both halves
  cut the same way by design and the criteria allow anything below the tiles.
- Bands are not part of coverage: only widths and themes are, as the settings name
  them.
- The report is tied to the set it read only by `is_judged`'s order (a verdict newer
  than the set). A report written on one set and recorded after a retry published
  another would still count for the newer set; no report key names the set. Left for
  the lead to judge.

Changed test files, for the runs on Windows and macOS:
`packages/rounds/tests/test_render_step.py`, `packages/rounds/tests/test_verdict.py`,
`packages/rounds/tests/render_v1.py` (new, a fixture module).

Runs (this sandbox, Linux, Python 3.12, -n 2, each as a non-root user under tini and
timeout):
- The whole plain suite of rounds, in two parts: the 149 test files that mention
  render, sweep, verdict, drop, finish or removal: 7514 passed, 4 skipped (809 s); the
  other 121: 5343 passed, 2 skipped, 69 failed (826 s). The 69 are the 68 of
  test_rule.py, red at the start as well (68 failed, 102 passed there, at bd414c40a with
  my changes stashed), and test_contract.py's module contract, which my `_publish` broke
  with a direct `os.replace`; it now goes through `moxi.files.replace` and
  test_contract.py passes (1 passed).
- test_render_step.py with test_verdict.py, five times after the last change (their
  tests start processes): 206 passed each time (29 to 30 s).
- The browser tests of rounds in Chromium (`-m browser`): 228 passed (622 s). The first
  try errored at setup for all 228: Playwright asked for revision 1248 and only 1243 is
  preinstalled; linked 1243 under the name 1248, then it ran.
- Mutation checks: with `git clean -fd` in place of `-ffdx` and the read-back emptied,
  the L21 test fails; the L22 shared-file test fails on the base's first-by-filename
  lookup (it accepted the shown base).
- `moxi-dev check --only names packages/rounds`: pass. ruff on packages/rounds: pass.
- `moxi-dev check --static`: every step passes but `tags`, which fails on
  CLOUD-REPORT.md alone (the finding ids this report must name); it failed at the start
  too, on the first builder's report.
- `moxi-dev check --only lint`: rounds passes; the run fails on moxi-dev's own
  tests/test_kit.py (DEP001 `_wmi`, a Windows module), which this pass does not touch.

New tip: the code commit 4d7fc4356, then this report's commit.

## The cloud session

- The notes copy: `/home/user/moxi-notes`, beside the checkout; 764M, 36873 files. Its
  clone was made before this session's first command, so its time is not known here.
  Read whole: notes/designs/pictures-beside-checks/cloud-prompt-pbc-b2-f1-fix.md,
  cloud-brief-pbc-b2-f1-fix.md, verify-b2-pbc-b2-vb1.md, lead-notes.md; read in part:
  b2-build.md (its S1 to S3 sections and the fix after S3). Not read: design.md (the
  lead's note in lead-notes.md#b2-l21 settles the one design sentence the pass changes).
  Files named that are not in the copy: none needed; the lead's helper scripts under
  ~/tmp and the comms messages the brief cites are on the lead's computer, and the
  brief's text was enough.
- What this session could not do that a builder on the lead's computer does:
  - the rounds commands (claim, next, check, merge-target, finish, switch): no round
    store here; no switch was added;
  - the test machines (mini-2, mac-1, mini-1, mac1-vm) and `moxi remote run`;
  - the commit skill's step and `moxi repo rules`: commits carry a plain message ending
    `[skip ci]`, no trailers;
  - skills: CONTRIBUTING.md read in their place (names, comments, one word per concept);
    the names check caught one test name with "folder", renamed.
- Installed or worked around: uv's native TLS (/etc/uv/uv.toml), a `checker` user with
  uv and the CA bundle, tini (about 1 minute together); `uv sync` of the workspace
  (about 1 minute); the Playwright revision link (about 1 minute, and one wasted 25 s
  browser run).
- Times (UTC): first command 12:02:08; notes push 12:13; code push 13:12; last push at
  the report's commit, about 13:26. Test and check runs took about 60 of the about 84
  minutes of wall time (the two suite parts 28, browser 10.5, four static and lint runs
  about 13, the five repeats 2.5, the rest short runs).
- Tokens, taken 13:24 UTC from this session's transcript
  (/root/.claude/projects/-home-user/<session>.jsonl, once per message id): input
  180, cache read 18,049,228, cache creation 248,909, output 87,322; 96 requests.

## Hand-in

state: done
left: none
owed: the rounds plain suite on Windows: moxi remote run mini-2 -- uv run --locked python -m pytest -n 2 packages/rounds/tests/test_render_step.py packages/rounds/tests/test_verdict.py packages/rounds/tests/test_sweep.py packages/rounds/tests/test_build_drop.py packages/rounds/tests/test_finish.py
owed: the same on macOS: moxi remote run mac-1 -- uv run --locked python -m pytest -n 2 packages/rounds/tests/test_render_step.py packages/rounds/tests/test_verdict.py packages/rounds/tests/test_sweep.py packages/rounds/tests/test_build_drop.py packages/rounds/tests/test_finish.py
owed: on Windows, the held-file case of L21 (a file held open without delete sharing in the kept worktree fails its half by name): the test above stubs the read-back; a real held file is seen only there
owed: the rounds browser tests in Firefox and WebKit: uv run --locked python -m pytest -n 2 -m browser packages/rounds/tests --browser firefox, then --browser webkit
owed: moxi rounds check moxi/pictures-beside-checks B2 --wait, by the lead

The link test of L23 (`[link]`) uses a symlink, which needs the right to make one on
Windows; without it that one case errors there, which the Windows run will show. Nothing of this session still runs.
