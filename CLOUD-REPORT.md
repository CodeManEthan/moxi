# B1 build: 3 small fixes of cloud

Branch `claude/cloud-build-fxcl3-b1`, base `da7565c944532844c8d28bc18b16f7f2a4a31796`. This file is the brief's `b1-build.md`. The cloud session wrote it.

No slice was committed on the branch before this build. `git log da7565c94..HEAD` was empty at the start.

## Slice 1 (B1): the fixes of small-fixes.md

One line per fix:

- **cloud-tests-end-at-900-s-bound-on-github-windows**: **left out**. The cause of the slowness is established, but no remedy within the fix's files can be shown to cure the 900 s bound, and the before and after timings on mini-2 can't be taken here. Details below.
- **cloud-waiting-push-test-red-once-on-windows-under-load**: **left out, nothing to build here**. Its first step is already at the base, and every later step depends on ten runs alone on Windows. Details below.
- **cloud-past-sessions-limits-by-number-not-days**: **made**, in commit `035f287b5` (`cloud: past-sessions limits by number, the project's newest sessions`). It needed three files beyond the fix's list, each with its reason below.

Each fix left out goes back to wait before the finish. That is the lead's step (`moxi rounds fix back moxi NAME --reason TEXT`); the reasons to give are below.

### cloud-past-sessions-limits-by-number-not-days (made, 035f287b5)

What was built:

- **The limit.** `repos.py`: the row key `sessions_days` is replaced by `sessions_most`, a whole number above 0, `DEFAULT_MOST = 1000`. `repos.most(row)` replaces `repos.days(row)`.
- **Old rows.** `repos.REPLACED = {"sessions_days": "sessions_most"}`. A row that still holds `sessions_days` is read without failing, whatever its value (0 and `"14"` included). It is also set without failing, and its days count for nothing. `repos.replaced_line(row)` gives the one line that says `sessions_most` took its place, with the limit now in force.
- **The list.** `past_sessions.py`: `project_sessions(rows, project_dirs, most)` gives the project's newest `most` sessions by their last line, newest first, whatever their age. The now-unused `now=` parameter is gone from `project_sessions`, `list_sessions` and `pull`. `Found.days` becomes `Found.most`, and `Found.replaced` carries the line.
  - An ID outside the limit is refused as "not among the project's newest N sessions … sessions_most in the project's repos row sets the limit".
  - The list's last line reads `N sessions of P, its newest of at most M; …`. An empty pull says `no session of P to pull`.
  - `--json` gives `most` in place of `days`.
- **Saying it once.** `cli.py`: past-sessions prints the replaced line once on stderr after a list or a pull that ended well. The help says sessions and names the default.
- **Other places.** `setup.py`: setup's line reads `past sessions: moxi cloud past-sessions lists this project's newest N sessions`. `script.py`: `moxi cloud script` says the replaced line once on stderr, and the script carries the row into the session without the old key, because it builds rows from `repos.KEYS`.
- **Docs.** The README and the CHANGELOG say sessions.

Files beyond the fix's list, and why:

- `packages/cloud/src/moxi_cloud/setup.py`: "the setup's row" the fix names is said by `setup.sessions_line`.
- `packages/cloud/src/moxi_cloud/script.py` and `packages/cloud/tests/test_script.py`: the user's row is read locally by `moxi cloud script`, not by past-sessions, which runs only in a cloud session. Without a line there, a row holding `sessions_days` would never be told of, since the script drops the key. The existing script test set `sessions_days` and had to change.
- `packages/cloud/CHANGELOG.md`: the repo's rule that every change to a package has a CHANGELOG entry.

Tests (all run here on Linux, Python 3.12, `-n 2`):

- `test_past_sessions.py`:
  - changed: the key tests, the limit test (now `test_the_limit_counts_the_project_s_newest_and_no_other_project_s`), the list test (a session 400 days old is now listed), the number test (`test_the_row_s_number_sets_the_limit`), the refused-ID case, the `--all` parts test (it sets `sessions_most = 5` to keep its sixth session out) and the pull JSON;
  - new: `test_a_row_that_still_holds_sessions_days_is_read_and_its_days_count_for_nothing` (3 values) and `test_a_row_set_with_sessions_days_is_kept_and_its_days_count_for_nothing` (3 values).
- `test_setup.py`: the sessions line.
- `test_script.py`: the carried row and the told line.
- All of these fail against the base code: `repos.most`, `repos.replaced_line`, `sessions_most` and the `most` JSON field don't exist there.
- `test_past_sessions.py`, `test_setup.py` and `test_script.py` together: 136 passed, 2 skipped, 1 failed. The failure is `test_script.py::test_odd_values_and_names_arrive_byte_for_byte[--]`, which is red at the base as well (below).

Checks:

- `moxi-dev check --only names|refs|pronouns|machine|times packages/cloud`: no findings.
- `ruff check packages/cloud`: all checks passed.
- `moxi-dev check --only lint packages/cloud`: 3 contracts kept, deptry clean, exit 0.
- `--static`: see "The whole suite and the checks".

What the next slice must know: there is no next slice. Fixes 1 and 2 touch `test_watch.py`, which this fix did not change.

### cloud-tests-end-at-900-s-bound-on-github-windows (left out)

What I found, by running the tests here with a small probe plugin from outside the repo (`-p`, on `PYTHONPATH`). It counted the processes each test spawns and the real `time.sleep` seconds:

- **No real waits.** The named tests wait on no real time. On the held clock, `test_the_loop_keeps_saving_across_a_restart` sleeps 0.01 s in all, `…_clone_it_was_started_in_is_removed` 0.00 s and `test_a_failed_push_is_tried_again_once_the_minute_is_over` 0.00 s. So "the loop tests may sleep where a clock or an event would do" is ruled out: they already run on `HeldClock`, and the loop's `time.sleep(1)` there moves only the held clock.
- **Git processes.** What the tests do wait on is git processes:

  | Test | Git spawns | Here | Windows | Windows per spawn |
  |---|---|---|---|---|
  | restart loop test | 862 | 1.7 s | 72 s | 84 ms |
  | removed-clone loop test | 690 | 1.5 s | 59 s | 86 ms |
  | failed-push test | 536 | 1.2 s | 49 s | 91 ms |
  | largest random history | 628 | 0.9 s | 46 s | 73 ms |

  So Windows' cost per git process explains the named phases. There is nothing else to remove from them.
- **The whole suite.** The whole cloud suite spawns **130,170** git processes (serial run with the probe, 2,098 passed):
  - `test_notesedits.py`: 80,797 (62%)
  - `test_watch.py`: 39,286 (30%)
  - `test_notes_histories.py`: 6,822 (5%, all 20 histories together)
  - the rest: under 3,500.
- **Why no remedy is made.** Cutting the random histories on Windows, the fix's named lever, would take at most about 5% of the suite's git processes. Shortening the loop tests' timelines would take about 1%. Neither can be shown to bring cloud's Windows suite under its 900 s, and "measure on mini-2 before and after" can't be done here. Making either would be a guess and a loss of Windows coverage, so neither is made.
- **What would cure it.** The levers that could, both beyond the fix's files:
  - fewer git processes in `test_notesedits.py`;
  - a suite bound for cloud's Windows leg in `tools/ci/pick.py`'s `GROUP_BOUNDS`.
- **The CI leg has already changed.** The red run (main `838ea22c7f`, Dec 28) predates `56d6db6ee` (`ci: split the package groups' Windows legs in two`, Dec 29). That commit moved cloud out of Windows group-3 into a new group-5. It changes the job's 75 minutes, not the 900 s per-package bound, so it doesn't settle this fix.
- **Seen again?** I could not tell whether the bound was hit a second time. No CI history was read here.

Reason for `fix back`: the named tests wait only on git processes (about 73 to 91 ms each on Windows). The histories and loop tests are about 6% of cloud's 130k git spawns, and 62% are in `test_notesedits.py`. A cure needs that file or a Windows bound in `tools/ci/pick.py`, plus measurements on mini-2.

### cloud-waiting-push-test-red-once-on-windows-under-load (left out: nothing left to build here)

- **First step already at the base.** "Have the failure name its cause" is already there: commit `7d6d543e3` (`cloud: a waiting push that fails names its error`, Dec 30) asserts `"push_error" not in info, info["push_error"]` before the remote's files, and shows `info` in the remote assertion's message.
- **The rest depends on Windows.** Every next step turns on ten runs alone on Windows. Red there means a real fault, fixed in the package. Ten green means a load fault, and then no real time limit may decide the test's push.
- **Linux runs.** Here the test was run ten times alone: 10 of 10 green. That says nothing of Windows.
- **What I read, and did not act on.** The watcher's push is repo's committer:
  - `repo_api.commit(spec, wait_s=5)`, with `PUSH_TIMEOUT = 120.0` s on the push. Both are real time, while the test's clock covers only `moxi_repo.committer._now` and `watch.time`.
  - Under load, either could decide the push. The 5 s wait would leave `reason` set and no `push_error`, which would fit an empty remote.
  - That is a candidate, not a shown cause, so nothing is changed on it.
  - With the base's assertion, the next red names `push_error` or shows `info["reason"]`.

Reason for `fix back`: the first step is at the base in `7d6d543e3`. The rest is owed as ten runs alone on Windows.

## The whole suite and the checks

- **Base** (`da7565c94`), cloud, `-n 2`: 2 failed, 2,092 passed, 73 skipped in 242 s.
- **Tip** (`035f287b5`), cloud, `-n 2`: 2 failed, 2,098 passed, 73 skipped in 241 s.
- **The two reds** are the same at the base and the tip, and unrelated to this build:
  - `test_notes.py::test_a_staging_run_holds_its_dir_and_cleanup_leaves_it`: `AttributeError: 'types.SimpleNamespace' object has no attribute 'code'`.
  - `test_script.py::test_odd_values_and_names_arrive_byte_for_byte[--]`: the script's stderr holds a `moxi config set` usage line.
  - Both are probably this sandbox (root-owned image, its shell and Python setup); I did not chase them.
- **Browser tests:** cloud has no tests marked browser, so there was no Chromium run.
- **No timed test added.** No test of this build waits on time, a process or a socket, so the five-times rule doesn't apply. The waiting-push test was run ten times alone anyway (above).
- **`moxi-dev check --static`:** exit 0, run against the local `main` (GitHub's older main), so it picked no package; every per-file step passed: tags, refs, names, ruff, release, pronouns, machine, times, reads and starts. Its "unread" lines fail nothing and are in packages this build didn't touch.

## Decisions

- **A row set with `sessions_days` is accepted, not refused.** Weight: medium. Refusing it at set would be a new restriction, and it would break this case: a local cloud older than the session's carries `sessions_days` in its script, and the session's `config set` would fail and leave past-sessions off. So the key is kept, counts for nothing, and is named once. This forecloses nothing: a later change can refuse it at set.
- **"Says once" means once per command run, on stderr,** in `moxi cloud script` (where the user's row is read) and `moxi cloud past-sessions` (in the session). Weight: low. No record of "already said" is kept: that would be a new surface. A later change could add one.
- **`--json` field `days` becomes `most`.** Weight: low. It is a rename in the command's JSON, said in the CHANGELOG, and readers of `days` must change.
- **The `now=` parameter is removed** from `past_sessions.list_sessions`, `pull` and `project_sessions`, now that no age limit is left. Weight: low. Nothing outside cloud's tests passed it.
- **The default limit is 1000**, as the fix says. It caps the list and `--all`, so `--all` now pulls up to the newest 1000 sessions of the project whatever their age. That is far more than 14 days usually held, so pulls can be bigger.
- **Deploy step for the lead:** none needed. Existing rows with `sessions_days` keep working. The operator may want to replace `sessions_days` with `sessions_most` in cloud's `repos.toml`, for example `moxi config set cloud repos.<owner/name> '{ …, sessions_most = 1000 }'`. That is a suggestion, not a switch.

## The cloud session

- **The notes copy:**
  - `/home/user/moxi-notes`, beside the moxi checkout: 803 MB, 38,357 files. Its clone was there before my first command, so I can't tell how long it took.
  - Files read: `notes/designs/fixes-cloud-3/cloud-prompt-b1.md`, `brief-b1-build-1.md`, `base-b1-1.md`, `small-fixes.md`, `lead-notes.md`, `round-note.md` and `slices-b1.txt`. I listed the folder only, and did not read `queue-fxcl3-b1-vb1.md`, the verify brief.
  - Files I was sent to that are not in the copy:
    - the comms messages (`comms:4611686018427467676`, `…473964`, `…475365`);
    - the log `~/notes/home/moxi/reports/cloud-waiting-push-red-windows-2026-12-29.log`;
    - the commit skill, the module-shaping skill and `moxi repo rules`.

    None was needed: I went on from the fixes' text.
- **What this session could not do that a builder on the lead's computer does:**
  - the rounds commands (claim, next, check, merge-target, finish, switch, fix back);
  - the Windows (mini-2) and macOS (mac-1) runs, and moxi remote run;
  - the commit step's `moxi repo rules` and its Commit-Check trailer. Commits here have a plain body and `[skip ci]`;
  - the skills. Without the commit skill, I followed CONTRIBUTING.md and the repo's log style;
  - Firefox and WebKit runs, the render set, and looking at a render's picture. Cloud has no browser tests, so none were owed;
  - reading CI history or comms.
- **What I had to install or work around:**
  - uv's `native-tls` in `/etc/uv/uv.toml`, the `checker` user, uv and the CA bundle copies, and the tini install: about 1 minute;
  - `uv sync --locked --all-packages`: about 1 minute, in the background;
  - the test fence refused my first probe's log file outside tmp. I reran the probe serially, printing in pytest's summary instead: about 8 minutes, with a wasted first try;
  - commands past 2 minutes went to the background by the harness, and I waited on each.
- **Times (UTC, 2026-12-31):** first command 01:59:58; last push: this report's, right after 02:38. Test and check runs took about 30 minutes of the wall time:
  - base suite 4 min;
  - probe runs 1 and 7 min;
  - fix runs 2 min;
  - ten single runs 1 min;
  - tip suite 4 min;
  - the checks about 8 min.
- **My token count**, from this session's transcript, summed once per message id: input_tokens 155; cache_read_input_tokens 11,079,827; cache_creation_input_tokens 168,473; output_tokens 51,470; 82 requests. Taken at 02:38 UTC, before the report's commit.

## Hand-in

state: done
left: cloud-tests-end-at-900-s-bound-on-github-windows is not built (left out with what was found); `moxi rounds fix back moxi cloud-tests-end-at-900-s-bound-on-github-windows --reason "the named tests wait only on git processes; histories and loop tests are about 6% of cloud's 130k git spawns, 62% are in test_notesedits.py: a cure needs that file or a Windows bound in tools/ci/pick.py, measured on mini-2"`
left: cloud-waiting-push-test-red-once-on-windows-under-load is not built (its first step is at the base in 7d6d543e3); `moxi rounds fix back moxi cloud-waiting-push-test-red-once-on-windows-under-load --reason "first step at base in 7d6d543e3; owed: ten runs alone on Windows"`
left: ten runs alone on Windows of the waiting-push test, on mini-2: `uv run --locked python -m pytest packages/cloud/tests/test_watch.py -k test_a_waiting_push_goes_without_the_change_that_has_not_settled -p no:cacheprovider` (ten times, one at a time)
owed: Windows run of the changed test files, on mini-2: `uv run --locked python -m pytest packages/cloud/tests/test_past_sessions.py packages/cloud/tests/test_setup.py packages/cloud/tests/test_script.py -n 2`
owed: macOS run of the same files, on mac-1: `uv run --locked python -m pytest packages/cloud/tests/test_past_sessions.py packages/cloud/tests/test_setup.py packages/cloud/tests/test_script.py -n 2`
owed: the scoped check at the tip: `moxi rounds check moxi/fixes-cloud-3 B1 --wait`
owed: the two reds seen here at the base and the tip (test_notes.py::test_a_staging_run_holds_its_dir_and_cleanup_leaves_it, test_script.py::test_odd_values_and_names_arrive_byte_for_byte[--]) to be checked on the lead's computer: `uv run --locked python -m pytest packages/cloud/tests/test_notes.py packages/cloud/tests/test_script.py -n 2`

One fix is made, with its tests and docs, in `035f287b5`. The other two are left out with what was found and their reasons, and they go back to wait. The builder's finish is the lead's to queue. No switch was added.
