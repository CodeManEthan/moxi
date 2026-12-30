# B1 build: four small fixes of cloud

Branch claude/cloud-build-fxcl2, base 537f9e3a1f7e57d6591a73e7f11d488cf49bf760. No slice
was on the branch before this build (`git log 537f9e3..HEAD` was empty).

## Slice B1: the fixes of small-fixes.md

Commits, oldest first:

- 87df16f25 cloud: setup tests leave no notes watcher running
- 8ca0a9698 cloud: a waiting push that fails names its error
- 0bb1b2674 cloud: the past-sessions tests read a commit's files with one git

One line for each fix:

- cloud-tests-end-at-900-s-bound-on-github-windows: **left out**. Its cause can be
  established only by timings on Windows, and every fix its text offers needs them. What
  I found on Linux: the loop tests wait on no real sleep, since they already run on the
  held clock (`HeldClock`, a pass every 5 held seconds). They wait on git processes, and
  nearly all of those come from the watcher's own passes (`git -C <clone>` and
  `git -C <work tree>`). Counted with a logging git on PATH: test_the_loop_keeps_saving_across_a_restart
  starts 872 gits (2.8 s here; 72 s on Windows, about 83 ms a git),
  test_the_loop_keeps_saving_when_the_clone_it_was_started_in_is_removed starts 700
  (2.4 s), and test_a_failed_push_is_tried_again_once_the_minute_is_over starts 546
  (1.9 s). The 20 test_random_histories start 6,822 gits, about 340 a history (16 s in
  all here; 46 s a history on Windows, about 135 ms a git). So the cost is the number of
  git calls a watcher pass makes, multiplied by Windows' cost to start a process. Cutting
  those calls changes watch.py, which is package code outside the fix's files. Making
  the random histories fewer or smaller on Windows means less coverage there. A test
  group of its own changes the check's configuration. Each of these needs the lead's
  call and the before/after timing on mini-2 that the text asks for. Fix 4 below takes
  some time off cloud's suite on Windows too. To send it back:
  `moxi rounds fix back moxi cloud-tests-end-at-900-s-bound-on-github-windows --reason "the time is the watcher's own git calls per pass (about 45) at Windows' cost per process; a cut needs watch.py or less Windows coverage and mini-2 timings"`.
- cloud-setup-tests-leave-the-notes-watcher-running: **made** (87df16f25). In
  test_setup.py, `no_watcher` is now autouse, so no test starts the real watcher. After
  each test, a watcher that still holds the lock is stopped (`watch.stop_watcher`) and
  the test's name is added to `LEFT_RUNNING`. A module-scoped fixture asserts that the
  list is empty after the file's last test. Shown at base: one run of cloud's suite left
  6 `moxi cloud watch --run --starter setup` processes, the same 6 the text names (I
  stopped them by pid). With the stub line taken out, the new check fails and names 7
  tests: the 6, plus `test_the_guards_line_where_cloud_s_config_does_not_read`, which
  had its stub only as a parameter before. With the fix: 19 passed alone and at -n 2,
  and no watcher was left after the whole suite at the tip.
- cloud-waiting-push-test-red-once-on-windows-under-load: **made as far as the text's
  first step** (8ca0a9698). The test now asserts `"push_error" not in info` with the
  error as its message, before it looks at the remote. The remote assertion shows the
  clone's row. Shown: with the remote left away, the failure now reads
  `AssertionError: notes-cloud/...: fatal: '.../remotes/api.git' does not appear to be a git repository`,
  where before it read an empty set. Green 5 times under -n 2, and
  test_watch.py is green whole. The text's next steps run on Windows: ten runs alone,
  then either a fix in the watcher's push (red: read push_error) or no real time limit
  deciding the test's push (ten green). Both are owed below. I made no guess at either.
- past-sessions-cut-test-takes-most-of-ten-minutes-on-windows: **made** (0bb1b2674). The
  made-up repo's `Repo.tree()` read each file of a commit with its own `git show`. It now
  reads them all with one `git cat-file --batch` and digests the same bytes, and checks
  that each object is a blob and that the output was read to its end. The 60 rounds
  stay. On Linux the test takes 11.9 s instead of 19.5 s alone (12.1 to 16.5 s in 5
  repeats at -n 2), and test_past_sessions.py is green whole (68 passed, 2 skipped).
  On Windows, where each git process costs much more, the saving should be larger; mini-2
  timing before and after is owed.

Order: the fixes went in small-fixes.md's order except that the second was done first,
while the base suite still ran. The first was left out, so no fix depends on another.

Tests and checks at the tip 0bb1b2674 (Linux, Chromium not needed: cloud has no test
marked browser):

- cloud whole suite at -n 2: 2 failed, 2091 passed, 73 skipped in 245 s. The same 2
  are red at the base 537f9e3 (2 failed, 2091 passed, 73 skipped in 259 s), in files
  this build doesn't touch:
  - test_notes.py::test_a_staging_run_holds_its_dir_and_cleanup_leaves_it: the test's
    stand-in result lacks `code`, which `git._config` reads (AttributeError).
  - test_script.py::test_odd_values_and_names_arrive_byte_for_byte[--]: the script's
    `moxi config set` takes the value `--` as its option end and prints its usage.
- `moxi-dev check --only names`: pass before each commit. ruff on each touched file:
  pass.
- `moxi-dev check --static`: exit 0 (names, ruff, refs, tags, pronouns, machine, times,
  reads, starts pass). `moxi-dev check --only lint`: exit 0.

Changed test files, for the lead's runs on Windows and macOS:
packages/cloud/tests/test_setup.py, packages/cloud/tests/test_watch.py,
packages/cloud/tests/test_past_sessions.py.

What the next builder must know: fix 1's figures are above. A cut in the git calls per
watcher pass would speed every watch test and every random history.

## Decisions

- Fix 1 left out (weight: medium). It forecloses nothing. Its options need watch.py
  changes, less Windows coverage, or a change to the check's groups, and each needs
  mini-2 timings and the lead's call.
- Fix 3 stops after its first step (weight: small). The diagnostic is in. The branch
  its text puts after the ten Windows runs is the lead's to run. It forecloses neither
  outcome.
- Fix 2: an autouse stub plus a per-test stop and a check at the end of the file,
  instead of a stub test by test (weight: small). A future test in the file that wants
  the real watcher must undo the stub and stop the watcher itself, or the check at the
  end will name it.
- No switch, no deploy step.

## The cloud session

- The notes copy: /home/user/moxi-notes, 779M, 37,714 files (`.git` left out). I
  can't tell how long its clone took: it was there before my first command. Files I
  read: notes/designs/fixes-cloud-2/cloud-prompt-b1.md, brief-b1-build-1.md,
  base-b1-1.md, small-fixes.md, slices-b1.txt, lead-notes.md, round-note.md, and the
  head of queue-fxcl2-vb1.md. Files I was sent to that are not there: none needed. The
  log named by fix 3 (`~/notes/home/moxi/reports/cloud-waiting-push-red-windows-2026-12-29.log`)
  and the comms messages the fixes cite are on the lead's computer. I went on from the
  fixes' text.
- Not done here that a builder on the lead's computer does:
  - the rounds commands (claim, next, check, merge-target, finish, switch, fix back);
  - Windows (mini-2) and macOS (mac-1) runs and timings;
  - the commit skill's `moxi repo rules` and Commit-Check trailer: commits here carry no
    trailers and end with `[skip ci]`;
  - the skills: I read CONTRIBUTING.md instead and followed its naming and comment rules.
- Installed or worked around:
  - /etc/uv/uv.toml native-tls, the checker user, uv and the CA bundle copied: under
    1 min;
  - tini from apt: about 30 s;
  - `uv sync`: 3 s;
  - a logging git wrapper on PATH, to count git processes: about 2 min;
  - Playwright/Chromium: not needed.
- Times (UTC): first command 19:42:05; last push at the report's commit, about 20:10.
  About 18 of the roughly 28 wall minutes went to test and check runs: base suite 4.3
  min, tip suite 4.1 min, static check about 3 min, the rest in file runs and repeats.
- Tokens, taken 20:08:27 UTC from /root/.claude/projects/-home-user/f7fa0ed7-526e-5472-8ccc-85b8c8a9eecc.jsonl,
  each message id counted once: input_tokens 87, cache_read_input_tokens 4,048,313,
  cache_creation_input_tokens 86,168, output_tokens 19,051, requests 46.

## Hand-in

state: done
left: Windows, fix 3, ten runs alone on mini-2, then act on what push_error says: `uv run --locked python -m pytest packages/cloud/tests/test_watch.py -k test_a_waiting_push_goes_without_the_change_that_has_not_settled` ten times, one at a time
left: Windows, fix 4, timing before and after on mini-2: `uv run --locked python -m pytest packages/cloud/tests/test_past_sessions.py -k test_after_any_cut_the_next_call_leaves_exactly_the_pulled_paths --durations=1` at 537f9e3 and at the tip
left: fix 1 is left out, and goes back with `moxi rounds fix back moxi cloud-tests-end-at-900-s-bound-on-github-windows --reason "..."` (reason above)
owed: Windows run of the changed files on mini-2: `uv run --locked python -m pytest packages/cloud/tests/test_setup.py packages/cloud/tests/test_watch.py packages/cloud/tests/test_past_sessions.py -n 2`
owed: macOS run of the same on mac-1: `uv run --locked python -m pytest packages/cloud/tests/test_setup.py packages/cloud/tests/test_watch.py packages/cloud/tests/test_past_sessions.py -n 2`
owed: the queue's check of the tip: `moxi rounds check moxi/fixes-cloud-2 B1 --wait`

Two of the four fixes are made in full (2 and 4). Fix 3 is made up to its first step,
and its Windows steps are owed. Fix 1 is left out, with the figures above. The two reds
in cloud's suite are red at the base too. No process of this build is left running.
