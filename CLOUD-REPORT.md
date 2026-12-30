# B1 build of moxi/fixes-sessions-3 (cloud session)

The report the brief names b1-build.md, written here for the cloud session. Branch
`claude/cloud-build-fxse3-b1`, from the base de0848a2b0a40b49076b34d2586be879501f83b6.
No slice was committed on the branch before this build.

## Slice 1 (B1): the 3 fixes of small-fixes.md

One commit a fix, in small-fixes.md's order, each pushed once its tests were green.

| fix | result | commit |
| --- | --- | --- |
| sessions-two-render-tests-shoot-one-page | made | d3b6f470c |
| sessions-firefox-batch-job-near-its-thirty-minute-limit | made otherwise: the split, in the pick's table, not in queue.yml | db4b2275b |
| sessions-subagent-request-test-reads-the-post-too-early | made | a53459c9b |

### sessions-two-render-tests-shoot-one-page: made (d3b6f470c)

- File: packages/sessions/tests/test_browser_acp.py only.
- The phone's render test (test_the_phones_page_with_no_request_open_cuts_off_no_text)
  now calls `ui_render(page, module="sessions", route="#phone-no-request")`; the list's
  test (test_browser_list.py) keeps the plain name `sessions`, so the set shows the full
  list under it again. A hash route names a state without changing what the page opens;
  the package's other render tests already do this (`#pins`, `#requests-one`).
- Seen red at the base, here in Chromium: the two tests in one run with `--ui-shots`
  gave `1 failed, 1 passed`, `AssertionError: another render test already shot sessions`.
  With the fix: `2 passed`, shots `sessions.json` (from the list's test) and
  `sessions_phone-no-request-1e2f8f.json`. Without `--ui-shots` both: `2 passed`.
- test_browser_list.py is unchanged: one of the two tests is enough.

### sessions-firefox-batch-job-near-its-thirty-minute-limit: made otherwise (db4b2275b)

- The fix names .github/workflows/queue.yml, but queue.yml holds no per-package split:
  its browser job takes its rows from tools/ci/pick.py, whose `BROWSER_PARTS` table is
  how ui's Firefox tests and launcher's are split. So the fix is one row,
  `("sessions", "firefox"): 2`, in sorted order, in tools/ci/pick.py, and queue.yml is
  unchanged. Chromium stays one job (its time was not the problem).
- Other files, each with its reason:
  - pyproject.toml (the root's `[tool.moxi-publishing] full-jobs`): the release gate
    names every job of a whole run by its exact name, and moxi-dev's
    test_workflows.py::test_the_release_gate_names_every_job_of_a_whole_run_but_pick_and_linux
    holds it in step with the pick. `browser (sessions, firefox)` became
    `browser (sessions, firefox, 1 of 2)` and `browser (sessions, firefox, 2 of 2)`, as
    ui's are. Without it that test is red and a tag would wait on a job that no longer runs.
  - packages/moxi-dev/tests/test_ci_pick.py: the parts test now pins sessions at 1 part in
    Chromium and 2 in Firefox. It is red against the code without the row (1 failed, 25 passed).
- The giving-more-time alternative was not taken: queue.yml's 30 minutes is the browser
  job's limit for every package, and a cut job would still cost the batch a retry.
- The parts split evenly here: `-m browser` collects 501 sessions tests, 251 in part 1/2
  and 250 in 2/2 (collection only, in Chromium; Firefox has the same tests).
- Every job that is required by name elsewhere: grep finds no other place that names
  `browser (sessions, firefox)` (rounds' CI reading matches `browser (*)`).

### sessions-subagent-request-test-reads-the-post-too-early: made (a53459c9b)

- File: packages/sessions/tests/test_browser_acp.py only.
- test_a_subagent_s_request_shows_its_name_in_the_chat_and_beside_the_link (both ids,
  title and no-title): `page.expect_request` became `page.expect_response`. The route that
  records `turns.posts` fulfils the request, so the response comes after the post is
  recorded. The same shape as its neighbour
  test_a_waiting_request_stays_answerable_when_two_harnesses_share_its_session_id, which
  already waits for the response.
- The other tests in the file that do the same, each now waiting on the act's response:
  - test_a_permission_option_press_sends_that_option: it pressed Always allow and
    compared posts after an expect ("Waiting on you") that holds before the press, so
    nothing waited on the post.
  - test_live_chat_waiting_interactions_options_and_acts: its last press (Release)
    was compared the same way, after an expect on static text.
- Looked at and left as they are: test_the_phone_draws_a_permission_and_a_tool_row_by_kind
  (a probe showed its post is recorded at gw/act/prepare, before the confirm sheet it
  then waits on, so the read is not early; a first try at wrapping its Confirm in
  expect_response for prepare timed out, which is how that was found), and the tests
  that read posts through wait_posts, which waits for the request to finish.
- A test of its own that fails without the fix can't be made: the fix is to tests, and the
  race shows only when Playwright's route handler runs late, which no assertion of a test
  can force without a sleep. That it was the cause is by reading, as the fix's text says.
- The commit message says "The subagent's two tests": it is one test with two ids. The
  commit is pushed and not amended.

### Tests and checks (all in this sandbox, Linux, Chromium)

- Fix 1: the two render tests, with `--ui-shots` and without: 2 passed each (base: 1 failed).
- Fix 2: moxi-dev's test_ci_pick.py, test_workflows.py, test_ci_every_part.py,
  test_ci_files.py at -n 2: 396 passed, 1 skipped.
- Fix 3: the three changed tests (4 test ids) at -n 2, five runs: 4 passed each time.
- Whole suites at the tip a53459c9b, -n 2:
  - sessions, plain: 3281 passed, 13 skipped in 60.5 s.
  - moxi-dev, plain: 3323 passed, 18 skipped in 190.5 s.
  - sessions, `-m browser` in Chromium, as MOXI_TEST_PART 1/2 and 2/2: 239 passed,
    12 skipped in 445 s; 238 passed, 12 skipped in 456 s.
- `moxi-dev check --only names` on sessions and moxi-dev, before each commit: clean.
  ruff on each touched Python file: clean.
- `moxi-dev check --static` at a53459c9b: exit 0 (names, ruff, refs, tags, release, pronouns, machine, times, reads, starts pass) in 182 s.
- `moxi-dev check --only lint`: exit 1, one finding, in a file this build does not touch: deptry in moxi-dev's tests, `tests/test_kit.py:960:12: DEP001 '_wmi' imported but missing from the dependency definitions` (`_wmi` is a Windows-only stdlib module, not known to deptry on Linux). The file is unchanged since the base, so it is red at the base as well; left as it is. Import rules (another module's internals) and deptry of every other package pass.

### For the next slice

None follows. The lead's runs on Windows and macOS, and Firefox, are under Hand-in.

## Decisions the design left open

- Fix 2's file: the split is made in tools/ci/pick.py with the release gate's names in
  pyproject.toml, not in the queue.yml the fix names. Weight: small; it is how the repo
  splits a package and the fix's text names that way first. Forecloses nothing: the job
  limit can still be raised later.
- Fix 3's reach: two more tests in the file than the one that failed, by the fix's
  "look at the other tests in the file". Weight: small, tests only. Forecloses nothing.
- Fix 1's route name `#phone-no-request`: the shot set gains a page named
  `sessions:#phone-no-request` and `sessions` is the list again. Weight: small; a render
  judge's baseline for `sessions` that holds the phone's page now compares it with the
  list's page once. Forecloses nothing.
- Without the commit skill, commits follow CONTRIBUTING.md and git log: a
  `package: what changed` subject and a plain body; per the cloud prompt, no trailers
  (no Commit-Check line, `moxi repo rules` is not here) and `[skip ci]` as last line.

No switch was added; no deploy step for the lead.

## The cloud session

- The notes copy: /home/user/moxi-notes (beside the moxi checkout at /home/user/moxi),
  760M, 36648 files outside .git. It was there when the session started; its clone time
  is not known here.
- Read from it: notes/designs/fixes-sessions-3/cloud-prompt-b1.md, brief-b1-build-1.md,
  base-b1-1.md, round-note.md, lead-notes.md, slices-b1.txt (small-fixes.md's text is in
  base-b1-1.md).
- Named but not there: none. The fixes' links (comms:4611686018427472480 and two GitHub
  Actions runs) were not opened; the fixes' text was enough.
- The base ref ci/queue-de0848a2b0a4-1140 was gone; the commit fetched by its id.
- Could not do here, which a builder on the lead's computer does:
  - the rounds commands (claim, next, check, merge-target, finish, switch): no round store;
  - Windows (mini-2) and macOS (mac-1) runs, and moxi remote run;
  - Firefox and WebKit runs, a render set, and a look at the shots' pictures;
  - the commit step with `moxi repo rules` and its Commit-Check trailer;
  - the skills the brief names (commit, module-shaping): CONTRIBUTING.md read instead.
- Installed or worked around:
  - uv's native-tls in /etc/uv/uv.toml, the checker user, uv and the CA bundle copied,
    tini from apt: about 1 min.
  - The root shell's SSL_CERT_FILE (unreadable to checker) had to be overridden in the
    test command's env: about 1 min.
  - Playwright asked for chromium-1248 and ffmpeg-1013; symlinked to the preinstalled
    chromium-1243, chromium_headless_shell-1243 and ffmpeg-1011: about 1 min.
  - The workspace sync (uv sync --all-packages --all-extras), in the background: about 1 min.
- Times (UTC): first command 09:48:14; last push 10:35 (the report). Test and check runs took about
  33 minutes of the wall time.
- Tokens, taken 10:34:00 UTC from /root/.claude/projects/-home-user/<session>.jsonl, once per message id: input_tokens 160, cache_read_input_tokens 7,683,975, cache_creation_input_tokens 98,326, output_tokens 27,901; 84 requests (to that time).

## Hand-in

state: done
left: Firefox: the sessions browser suite in two parts, `cd packages/sessions && MOXI_TEST_PART=1/2 timeout -s INT -k 30 1500 uv run --locked --all-packages --all-extras pytest -m browser --ui-browser firefox -n 2` and the same with `MOXI_TEST_PART=2/2`
left: Windows (mini-2) and macOS (mac-1): the changed test file, `timeout -s INT -k 30 900 uv run --locked python -m pytest -m browser -n 2 packages/sessions/tests/test_browser_acp.py`, and `timeout -s INT -k 30 600 uv run --locked python -m pytest -n 2 packages/moxi-dev/tests/test_ci_pick.py packages/moxi-dev/tests/test_workflows.py`
left: the render set: `timeout -s INT -k 30 900 uv run --locked python -m pytest -m browser packages/sessions/tests/test_browser_acp.py::test_the_phones_page_with_no_request_open_cuts_off_no_text packages/sessions/tests/test_browser_list.py::test_the_list_cuts_off_no_text_at_any_width --ui-shots <fresh mktemp -d dir>`, in Firefox as well (`--ui-browser firefox`), and a look at the two pages' pictures
owed: the rounds check of the tip (`moxi rounds check moxi/fixes-sessions-3 B1 --wait`), then the queue's finish; the first batch with sessions runs the two new Firefox parts
Changed test files for the lead's runs: packages/sessions/tests/test_browser_acp.py and
packages/moxi-dev/tests/test_ci_pick.py. The build is handed in; the lead queues the finish.
