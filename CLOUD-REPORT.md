# Fix pass (buu-b3-f1)

Branch `claude/cloud-build-buu-b3-f1`, from 1629d162a5 (the first cloud builder's tip:
the same files as 15a0c9a875). Machine for every run: this cloud sandbox, Linux, 4 cores,
Python 3.12, runs as the user `checker`, `-n 2`, one pytest run at a time.

**Merge:** none. The lead's note says this fix takes no merge of main, and the cloud
prompt forbids one. Nothing was brought in.

**Fix commit:** a7ecf85cc (all four findings in one commit; packages/rounds alone).

## Findings

- **L1 (fixed).** `build_usage.gather`, the one place every close goes through (the
  lander's `after_landing`, a retry, a commission's close of ended builds, a person's
  `show` and `first_pass`), now adds one `missing_runs` unless one of the build's runs
  holds a building label (`BUILDING`) after the labelling: the launcher's, given at the
  run's start (read from what `label_run` answers), or one given at the close from a
  `build` step, that is a `drive.ended` for `build` with a launch or a queue job of
  round step `build` with a run id. A builder claim alone never proves it. So a build
  with no builder run, one whose build job was removed (its `drive.ended` with no
  launch), one made in the cloud or by hand, or one with only runs in the builder's role
  whose step the log can't tell closes incomplete. A building run usage has no record of
  is counted missing once, not twice. A drop still gathers nothing.
- **L2 (fixed).** A run's part comes from the surest source that names it: the step it
  ran (`drive.ended`, its queue job's round step) first, then a verdict's step, then a
  claim's role, then a brief line (`other`). Before, the log's part went first and a
  claim's won. A claim in the flow's builder role (`usual_time.builder_role`) now gives
  the role alone (`builder`), not `builder/build`, since that role builds, fixes and
  merges and a claim does not say which. So a fix or merge run that claims as builder
  is never labelled building, whether or not the launcher labelled it at start, and it
  can't pass the L1 check. Claims in other roles keep their part as built (M4 stands).
- **L3 (fixed).** New tests, each red at 1629d162a5 (11 cases failed with the old
  `build_usage.py` and the new tests):
  - `test_build_usage_close.py`:
    `test_a_build_whose_builder_ran_outside_the_queue_closes_incomplete` (the check
    report's probe: one check claim, a fix claim and a merge claim as builder, the build
    job ended removed with no launch, so `missing_runs` 1 and the labels `checker/verify`,
    `builder`, `builder`);
    `test_a_build_with_no_builders_run_closes_incomplete` (no run at all, only a check,
    its build job removed);
    `test_a_run_that_claims_as_builder_keeps_the_part_of_the_step_it_ran` (fix and merge
    jobs);
    `test_a_fix_run_alone_is_no_builders_run`;
    `test_a_run_the_launcher_labelled_at_its_start_keeps_that_label`.
  - `test_build_usage_pass.py`:
    `test_a_build_whose_builder_ran_outside_the_queue_is_saved_incomplete`, for no
    builder run, its build job removed, and a fix and a merge run that claim as builder,
    each by the one pass and by the lander's close (`after_landing`): 6 cases.
  - Changed so that they keep proving what they did with a builder run on record (each
    gains the build job's `drive.ended` or a `build` job): the landing test, the
    command-job test, the four what-makes-it-incomplete cases, the 90-day keep test and
    the new commission's close (close file); in the pass file, the before-labels test and
    the older-than-the-queue test. `test_a_run_the_log_and_a_job_both_name_is_labelled_once_by_the_log`
    is now `..._by_its_step` (the job's step wins over the claim), and
    `test_a_builder_from_a_step_and_one_from_a_brief_line_both_count_as_building` now
    proves it from runs the launcher labelled at start (`builder/build`, `build`).
- **L4 (fixed, docs).** The README's example line reads `acct-a's week`. The words test in
  `test_build_usage_show.py` named the same accounts, so its figures use `acct-a`,
  `acct-b` and `acct-c` too. No test needed.
- L5 to L7 and M1 to M4 stand as built, apart from the claim part of M4 that L2 takes up.
- **Citations moved:** none.

**Decision made here (light; forecloses nothing):** a claim in the builder's role gives
the part `builder` (the role alone) where no step names its run. It is neither building
nor a fix, so the build's building range never takes it. A brief line's `build` part is
counted as the builder's run only where the launcher gave it at start.

## Runs (this cloud sandbox)

- The nine B3 files (test_build_usage, _close, _lander, _pass, _show, test_show,
  test_unfenced, test_module, test_contract): 204 passed, 2 skipped (existing skips).
- The whole rounds suite (`uv run --locked python -m pytest packages/rounds -n 2`) at
  a7ecf85cc: 68 failed, 12,894 passed, 7 skipped in 1,683 s. All 68 failures are in
  `tests/test_rule.py`. They were red at the base too: the first builder's base run had
  the same 68.
- The rounds browser suite in Chromium (`-m browser -n 2`), in two parts: the seven files
  other than test_browser_page.py had 100 passed in 267 s, and test_browser_page.py had
  128 passed in 350 s.
- `moxi-dev check --static`: exit 0 (tags, refs, names, ruff, release, pronouns,
  machine, times, reads, starts pass). `moxi-dev check --only lint packages/rounds`:
  sync pass, lint pass, exit 0. `--only names packages/rounds` and ruff on the touched
  files: clean.
- No timed test was added or changed.

## The cloud session

- The notes copy was at /home/user/moxi-notes. It is 762M with 36,712 files. Its clone
  time can't be told here. From notes/designs/build-usual-usage I read
  cloud-prompt-buu-b3-f1-fix.md, cloud-brief-buu-b3-f1-fix.md,
  verify-b3-buu-b3-vb1.md, b3-build.md, note-b3-lead.md and design.md sections 2 to 4.
  Two things it was sent to were not there: the round's own round.jsonl, which the
  check report read (not needed, since the brief and report give the probe), and the
  comms messages the brief cites (it was enough to go on from the brief's text).
- Not possible here:
  - the rounds commands (claim, next, check, merge-target, finish, switch), with no
    switch to record;
  - mini-2, mac-1, mini-1, mac1-vm and `moxi remote run`, so no vm-suite.sh or
    vm-static.sh;
  - the commit step's `moxi repo rules` Commit-Check line;
  - the commit skill. I read CONTRIBUTING.md's ways instead and committed in git log's
    style with no trailers.
- Installed or worked around, about 3 minutes in all:
  - uv's native-tls, the `checker` user, uv and the CA bundle copied, and tini from apt;
  - Playwright's Chromium 1243 (and headless shell) linked under the revision 1248 it
    asks for, under /home/checker/.cache/ms-playwright.
- Times (UTC): first command 10:17:19; fix pushed about 10:26; last push about 11:13.
  Test and check runs took about 45 of the 56 minutes: the whole suite 28 minutes, the
  browser parts 10, the static check and lint 5, short runs 2.
- Tokens, taken at 11:11 UTC from
  /root/.claude/projects/-home-user/ebd3f7f1-57ed-55a0-9f16-89d1c4a55d27.jsonl, each
  message id once: input 139, cache read 8,236,940, cache creation 111,370, output
  30,266, requests 74.

## Hand-in

state: done
left: none
owed: Windows: `uv run --locked python -m pytest packages/rounds/tests/test_build_usage.py packages/rounds/tests/test_build_usage_close.py packages/rounds/tests/test_build_usage_lander.py packages/rounds/tests/test_build_usage_pass.py packages/rounds/tests/test_build_usage_show.py packages/rounds/tests/test_show.py packages/rounds/tests/test_unfenced.py packages/rounds/tests/test_module.py packages/rounds/tests/test_contract.py -n 2`
owed: macOS: the same command
owed: the rounds browser suite in Firefox and WebKit (`uv run --locked python -m pytest packages/rounds -m browser -n 2 --browser firefox` and `--browser webkit`); no page file changed

All four findings are fixed in a7ecf85cc and pushed. The whole rounds suite is green
apart from the 68 test_rule.py failures that were red at the base, and the Chromium
browser suite and the static check pass. Nothing is left uncommitted. The lead queues
the check and the finish.
