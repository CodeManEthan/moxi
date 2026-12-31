# B1 build: room for rounds' whole suite in GitHub's jobs

Built in one cloud session on branch `claude/cloud-build-ljr-b1`, from base
f621d796121235551e8f5f9aa79fc283b11cc64b. No slice was on the branch before this
session.

## S1: the linux job, rounds-macos, and the tests that pin them

Commit: 4dc90e908 `ci: room for rounds' whole suite in the linux and rounds-macos jobs`.

What changed:

- `.github/workflows/ci.yml`, `linux`: `timeout-minutes` 120 to 150; both
  `MOXI_TEST_SUITE_BOUND_S` (check everything; the check since the base) `"1800"` to
  `"2700"`. The comment above the check steps now says what the bound and the limit
  are for: rounds' measured times, the cut at 97 % at 1800 s, 2700 s as queue.yml's
  scoped job, and the 115-minute whole check the 150 minutes hold.
- `ci.yml` and `queue.yml`, `rounds-macos`: `timeout-minutes` 75 to 105; the `rest`
  leg's bound `"4140"` to `"5400"`. The `first` and `second` legs keep 3240 s. The
  job's comment now names the two cuts at 97 % and why 5400 s sits inside 105 minutes.
  The two files change line for line alike, so the twin test still holds.
- `ci.yml` and `queue.yml`, `other`: the comment "Longer than rounds-macos's hour …
  rounds on macOS has room in the hour" was no longer true (rounds-macos is now
  longer than other's 75 minutes). It now gives other's own reason and says rounds
  runs in jobs of its own. other's 75 minutes do not move.
- `packages/moxi-dev/tests/test_workflows.py`:
  - `test_the_linux_job_has_room_for_a_whole_run` pins the limit at 150 (was `>= 120`)
    and checks that 150 minutes hold the 115-minute check with rounds run out to the
    longer bound.
  - `test_the_jobs_that_check_rounds_on_linux_give_its_tests_longer_than_the_default`
    pins both linux bounds at 2700 (was 1800). The numbers moved in place, through a
    new `LINUX_ROOM` constant beside `ROUNDS_WINDOWS_ROOM`; no second test.
  - New `test_rounds_macos_rest_leg_has_room_for_a_slow_runner`: in both ci.yml and
    queue.yml rounds-macos has 105 minutes and the bounds first 3240, second 3240,
    rest 5400, and the rest bound plus twice the outside-tests time fits the limit
    (`ROUNDS_MACOS_ROOM`).
  - `test_rounds_jobs_run_on_other_s_terms_and_system_setup` no longer holds
    rounds-macos to other's limit: that check encoded the comment that went away.
    The limits are now pinned by the test above;
    `test_every_group_and_rounds_leg_bound_fits_inside_its_job_limit` still holds every
    leg's bound inside its job's limit (5400 ≤ 105·60 − 360).

Looked at and unchanged: `tools/ci/pick.py` (its "75 minutes" is other's, its "macOS's
fits" is still true), `check.yml` (below), the release workflows, every other job's
numbers.

Red and green (`packages/moxi-dev/tests/test_workflows.py`, `-n 2`):

- At the base: 186 passed.
- New workflow numbers, old tests: 2 failed, 184 passed
  (`test_rounds_jobs_run_on_other_s_terms_and_system_setup`: 105 ≤ 75;
  `test_the_jobs_that_check_rounds_on_linux_give_its_tests_longer_than_the_default`: 1800 pin).
- New tests, the base's workflow files: 3 failed, 184 passed
  (`test_rounds_macos_rest_leg_has_room_for_a_slow_runner`,
  `test_the_linux_job_has_room_for_a_whole_run`,
  `test_the_jobs_that_check_rounds_on_linux_give_its_tests_longer_than_the_default`).
- New tests, new workflows: 187 passed.

Checks:

- `uv run --locked moxi-dev check --static`: exit 0 (names, ruff, release, tags, refs,
  pronouns, machine, times, reads, starts pass), 316.9 s.
- `uv run --locked moxi-dev check --only lint`: exit 0, lint pass on every package, about 80 s.
- ruff on the test file: passed.
- moxi-dev's whole suite, `pytest packages/moxi-dev/tests -n 2`: 3381 passed,
  18 skipped, 320 s. Its browser tests, `-m browser`, Chromium: 2 passed.
- No test added or changed waits on time, a process or a socket, so no five repeats.

What a next slice must know: none follows; S1 is the stage.

## Decisions

- **check.yml's rounds bound stays at 1800 s** (weight: medium; forecloses nothing).
  The addition asks for 2700 s there only if the scoped job's 60 minutes hold it with
  its other steps. They do not, reliably: for rounds that job also installs Playwright's
  Chromium under an apt retry window of up to 12 minutes, the fallback fonts and
  bubblewrap, and the check's own steps before the tests (about 290 s on the runner by
  the tests' `OUTSIDE_TESTS_S`). 3600 − 2700 = 900 s is left for all of that; on an
  ordinary run it is about 7 minutes, but with the browser-install window running long
  it is about 18, and then GitHub cuts the job before the check's bound ends the run,
  so no failure is named and no evidence kept. And rounds' run there includes its
  browser tests in the same bounded session, so it is longer than the linux job's.
  To give check.yml 2700 s, its scoped job needs about 75 minutes (a limit for every
  package's job there, or a rounds-only one). Left for the lead.
- **rounds-macos's first and second legs keep 3240 s.** The scope names only the job's
  limit and the `rest` bound; the shorter legs were not cut.
- **other's comment rewritten, its number kept.** The comment measured other against
  "rounds-macos's hour", which was already stale (75 minutes) and is now false.
- **The test that held rounds-macos to other's limit was dropped, not inverted.** The
  limits now differ for unrelated reasons; each is pinned on its own.
- **No changelog line.** The change touches only workflows and moxi-dev's tests, which
  ship to nobody; `moxi-dev check --static`'s release step passed without one.
- Skills named by the brief (commit, module-shaping) are not here: I followed
  CONTRIBUTING.md and the repo's log for the commit's style; no public surface changed,
  so module-shaping had nothing to say.
- No switch and no deploy step.

## The cloud session

- The notes copy: `/home/user/moxi-notes`, beside the checkout; 829M, 39,412 files.
  Its clone was done before the session started, so its time can't be told here.
  Read: `notes/designs/linux-job-room/cloud-prompt-b1.md`, `brief-b1-build-1.md`,
  `base-b1-1.md`, `note-b1.md`, `scope.md`, `slices-b1.txt`, `lead-notes.md`,
  `round-note.md`. No file I was sent to was missing (there is no design.md, as the
  prompt says; `b1-build.md` didn't exist yet, as no slice was on the branch).
- Could not do here: the rounds commands (claim, next, check, merge-target, finish,
  switch); runs on the Windows and macOS test machines; the commit skill's
  `moxi repo rules` step and its Commit-Check trailer; the commit and module-shaping
  skills; Firefox and WebKit browser runs; a render set.
- Installed or worked around: `/etc/uv/uv.toml` native-tls, a `checker` user, uv and
  the CA bundle copied, tini from apt (about 1 minute together); Playwright wanted
  Chromium revision 1248, the image has 1243: symlinked under
  `/home/checker/.cache/ms-playwright` (1 minute); my first edit script anchored on a
  wrong `other:` line and was redone (2 minutes); two foreground waits were moved to
  the background by the harness and one was stopped.
- Times (UTC): first command 10:31:57; code pushed 10:44:31; last push after this
  report is written, about 10:57. Test and check runs: about 14 minutes of the wall
  time (workflow tests 4 × ~20 s, static 5.5 min, lint 1.5 min, suite 5.5 min,
  browser 0.5 min).
- Tokens, taken 10:55:25 UTC from this session's transcript under
  `/root/.claude/projects`: input 91, cache read 4,197,868, cache creation 83,922,
  output 19,188, requests 48.

## Hand-in

state: done
left: check.yml's rounds bound to 2700 s, which its 60-minute scoped job does not hold (see Decisions)
owed: the scoped cloud check of this tip: moxi rounds check moxi/linux-job-room B1 --wait
owed: Windows run of moxi-dev's workflow tests, on mini-2: uv run --locked python -m pytest packages/moxi-dev/tests/test_workflows.py -n 2
owed: macOS run of moxi-dev's workflow tests, on mac-1: uv run --locked python -m pytest packages/moxi-dev/tests/test_workflows.py -n 2
owed: moxi-dev's browser tests in Firefox and WebKit: uv run --locked python -m pytest packages/moxi-dev/tests -m browser -n 2 (per engine, as the lead's machine runs them)

The stage is one slice, built and pushed in 4dc90e908. The builder's brief says the
builder finishes; it is handed in instead, and the lead queues the finish.
