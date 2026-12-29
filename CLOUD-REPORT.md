# B1 build: three small fixes of publishing

Branch `claude/cloud-build-fxp1-b1`, base 5de951b9426803350347e05169db523fd9cf1114. This is one slice: the three fixes in small-fixes.md, made in the order that file gives them, one commit each. All three are made. No commit sat on the branch between the base and this build's first commit.

## B1: the small fixes

| fix | outcome | commit |
| --- | --- | --- |
| publishing-questions-test-needs-a-checkout | made | 0646a36b |
| publishing-own-tree-tags-test-needs-a-checkout | made | a8f927ad |
| release-siblings-job-over-its-hour-for-rounds | made, touching more files than the one it names (reasons below) | 1710c5d1 |

### publishing-questions-test-needs-a-checkout: made (0646a36b)

- File: `packages/publishing/tests/test_project_add.py`.
- `test_the_questions_fit_projects_contract` asked about the folder its own test file stands in. It now takes the file's `repo` fixture and asks about that repo. The `import os` the old form needed is gone.
- **Red at the base:** I moved the checkout's `.git` aside for one run, which gives the plain tree that `moxi remote run` ships. The test failed there (1 failed, 23 passed in the file).
- **Green with the fix:** 24 passed with `.git` hidden, and 24 passed in the checkout.

### publishing-own-tree-tags-test-needs-a-checkout: made (a8f927ad)

- File: `packages/publishing/tests/test_own_tree.py`.
- The `tags` case of `test_moxi_devs_checks_pass_on_the_package` now carries a `skipif`. Its reason reads "not a git checkout, so git lists no files", and it applies when `git rev-parse --is-inside-work-tree` at the workspace says no or git is missing. This is the same `_in_git` helper `packages/moxi/tests/test_contract.py` uses. It stays local to the test file because it is a test helper.
- **Why only `tags`:** `moxi_dev.tags.scan` calls `gitcalls.files(root)` without `walk=True`. The refs and naming scans pass `walk=True`, so with no repo they walk the tree and still run.
- **Red at the base:** with `.git` hidden it failed with `CalledProcessError ... ls-files ... exit status 128`, the same error the fix describes.
- **Green with the fix:**
  - With `.git` hidden: 1 passed, 1 skipped (with that reason), the 2 slow cases deselected.
  - In the checkout with the slow tier: all 4 cases passed (113 s).

### release-siblings-job-over-its-hour-for-rounds: made, with more files than it names (1710c5d1)

**What run 52526104158 shows** (read through the GitHub API):
- `build` took 49.5 min.
- `siblings (lowest-direct)` took 52.5 min.
- `siblings (highest)` was cancelled at 60:15 on attempt 1. It passed in 40.7 min on attempt 2.
- So the build job, which runs the same suite once at `highest`, is near its limit as well.

**What the commit changes:**
- `timeout-minutes` goes from 60 to 120 on both the `build` and `siblings` jobs. This is in `packages/publishing/src/moxi_publishing/templates/release.yml` and in the repo's own `.github/workflows/release.yml`, which stays byte-identical to the template.
- `release.SUITE_TIMEOUT_S` goes from 3600 to 6000 in `release.py`.

**Files beyond `.github/workflows/release.yml`, and why:**
- **The template:** `release.yml` is written from it by `moxi publishing workflows write`. If only the repo's copy changed, the doctor would warn that it differs and the next write would put the old limit back.
- **`release.py`:** `ci siblings` itself stops the suite at `SUITE_TIMEOUT_S`, which was 3600 s. With only the job limit raised, a suite past an hour would still be cut, this time by `ci siblings`. 6000 s plus the 900 s install limit stays within the 120 minutes of a job.
- **`README.md` and `CHANGELOG.md`:** the README named the 60 minutes, and CONTRIBUTING's comment rule says to change every text that describes what you change. The CHANGELOG gets an Unreleased entry.
- **`tests/test_workflows.py`:** the siblings assertion now expects 120. A new test, `test_each_job_that_runs_the_suite_has_room_for_the_install_and_the_suite`, checks that both jobs have 120 and that the install and suite limits fit within them.
- **Red at the base:** with the template and `release.py` reverted, both tests fail (2 failed, 15 passed).
- **Green with the fix:** 17 passed.

**Not done:** I did not split the package's suite over several jobs. That would be a new surface (a matrix over parts of a suite), which the lead note keeps out of a small fix.

### Tests and checks (Linux, this sandbox)

- **Publishing's whole suite at the base:** 1374 passed, 1 skipped, slow tier deselected.
- **Publishing's whole suite at the last fix, with the slow tier:** `-m "slow or not slow"` at `-n 2`, 1385 passed, 1 skipped (163 s).
- **Browser tests:** publishing has none. `-m browser` deselects all 1386.
- **`moxi-dev check --only names packages/publishing`:** pass, before each commit.
- **`ruff check`:** pass on each touched file, then on `packages/publishing`.
- **`moxi-dev check --static`:** exit 0. Every step passes: tags, refs, names, ruff, release, pronouns, machine, times, reads, starts.
- **`moxi-dev check --only lint`:** exit 1, but not in a package I touched.
  - The only failure is in moxi-dev: `tests/test_kit.py:960:12: DEP001 '_wmi' imported but missing from the dependency definitions`. `_wmi` is a CPython module that exists only on Windows, so deptry on Linux doesn't know it.
  - The moxi-dev package is unchanged from the base (`git diff 5de951b -- packages/moxi-dev` is empty), so it is red at the base as well. I did not run lint again at the base to show it.
  - Publishing's lint passes: 4 contracts kept, and deptry finds no issues in either part.
- **Timed tests:** none of the changed tests waits on time, a process or a socket, so the five repeats don't apply.
- **Render test:** no page files changed, so none is owed.

Changed test files, for the lead's Windows and macOS runs:
- `packages/publishing/tests/test_project_add.py`
- `packages/publishing/tests/test_own_tree.py`
- `packages/publishing/tests/test_workflows.py`

### What the next slice must know

There is no next slice. The two test fixes matter most under `moxi remote run`, which ships the tree without `.git`. That is the run that proves them on Windows and macOS.

## Decisions the design left open

1. **The skip is for `tags` alone, not the whole parametrized test.** Weight: minor. It forecloses nothing. refs and naming have a walk fallback and still check a plain tree. A tags check of a plain tree would need moxi-dev's tags scan to walk too, which is a change to another package. I left that out.
2. **The new limits are 120 minutes for both jobs and 6000 s for the suite.** The fix said "about 120" for the job. I raised the suite's own limit too, or the job's raise would not take effect. Weight: minor. It forecloses nothing; splitting the suite stays open for later. A repo with the older `release.yml` keeps its 60 minutes until it runs `moxi publishing workflows write`. The doctor tells it the file differs, which is the usual way a template update arrives.
3. **Deploy step for the lead:** none in moxi's own repo, since `.github/workflows/release.yml` is updated in this build. Other repos that use publishing take the new limits with `moxi publishing workflows write`. No switch was added.

## The cloud session

**The notes copy** was at `/home/user/moxi-notes`, beside the checkout. It is 740 MB with 35,530 files. I can't tell how long its clone took; it was there when the session started.
- Files I read:
  - `notes/designs/fixes-publishing-1/cloud-prompt-b1.md`
  - `brief-b1-build-1.md`
  - `base-b1-1.md` (it holds small-fixes.md's text)
  - `small-fixes.md`, shown inside the base brief
  - `lead-notes.md`
  - `round-note.md`
  - `slices-b1.txt`
  - the first 3 KB of `queue-fxp1-b1-vb1.md`
- Things I was sent to that are not in the copy:
  - The two comms messages the fixes cite (4611686018427466386 and 4611686018427470815).
  - The lead's log `~/tmp/queue-keeper/far/mac-d127-publishing.log`.
  - I could go on without all three; the fix texts were enough. The GitHub run 52526104158 did open, through `gh api`.
  - No design file was named beyond small-fixes.md. In this fix flow, small-fixes.md is the scope.

**What this session could not do that a builder on the lead's computer does:**
- The rounds commands: claim, next, check, merge-target, finish, switch. No switch was needed.
- The Windows (mini-2) and macOS (mac-1) runs, and `moxi remote run`.
- The commit skill's step, with `moxi repo rules` and its Commit-Check trailer. The commits are in the repo's style with `[skip ci]` and no trailers.
- The skills, CONTRIBUTING.md included. I read CONTRIBUTING.md in place of the naming skills. What I decided from it:
  - A test helper stays in its test file.
  - Every text that names the 60 minutes changes with it.
  - The commit messages cite no round.
- Firefox and WebKit runs, and a render set. Publishing has no browser tests, so none were owed.

**What I installed or worked around, and what it cost:**
- `/etc/uv/uv.toml` with `native-tls`, the `checker` user, uv and the CA bundle copied over, and tini: about 1 min.
- The `GIT_CEILING_DIRECTORIES` env var did not hide the checkout from moxi's git calls. To reproduce the plain tree, I moved `.git` aside for three short runs and put it back after each. It cost about 2 min.
- The Bash tool moved commands longer than 120 s to the background by itself. I waited on each one, and ran the static/lint checks from a log. It cost about 3 min of waiting.
- Chromium did not need linking, because publishing has no browser tests.

**Times (UTC):**
- First command: 17:44:23.
- Last fix pushed: 18:07:37. The report push follows within minutes.
- About 13 min of the roughly 24 min of wall time went to test and check runs.

**Tokens:** measured at 18:07:45 UTC from `/root/.claude/projects/-home-user/ea523dea-b62a-509d-8317-64fcf6ba8404.jsonl`, counting each message id once.

| figure | count |
| --- | --- |
| input_tokens | 111 |
| cache_read_input_tokens | 4,791,673 |
| cache_creation_input_tokens | 81,404 |
| output_tokens | 19,578 |
| requests | 59 |

## Hand-in

state: done
left: the three changed test files run on Windows (mini-2) and macOS (mac-1), in a checkout and in a plain tree: `uv run --locked python -m pytest packages/publishing/tests/test_project_add.py packages/publishing/tests/test_own_tree.py packages/publishing/tests/test_workflows.py -m "slow or not slow"`
left: the same publishing suite under `moxi remote run` on both machines, which ships no `.git`, to see both test fixes green where they were red: `uv run --locked python -m pytest packages/publishing/tests -n 2`
left: Firefox and WebKit runs and a render set are not owed: publishing has no browser or render tests (`uv run --locked python -m pytest packages/publishing/tests -m browser` deselects all)
owed: `moxi rounds check moxi/fixes-publishing-1 B1 --wait` at the tip, from the lead or the queue
owed: the next rounds release run, which is the proof of the 120-minute limits (`gh workflow run release.yml --ref <tag>` or a pushed release tag)
owed: moxi-dev's lint is red at the base on Linux (`tests/test_kit.py` DEP001 `_wmi`), in a package this build does not touch: `uv run --locked moxi-dev check --only lint`

The three fixes are committed and pushed in 0646a36b, a8f927ad and 1710c5d1. Nothing is left uncommitted in the tree. The builder does not finish: the lead queues it.
