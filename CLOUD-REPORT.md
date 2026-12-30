# B1 build: 5 small fixes of turns

Branch claude/cloud-build-fxt2-b1, from a06ab10f1b36e0a380e8e502ac364e7e763c373e (fetched
by ref ci/queue-a06ab10f1b36-1123). One slice: the 5 fixes of small-fixes.md, taken in its
order. Four are made, each in a commit of its own; one is left out.

## Slice B1: the fixes of small-fixes.md

| fix | result | commit |
|---|---|---|
| turns-codex-full-path-test-red-on-windows | left out: its cause can't be found here | none |
| turns-page-test-of-a-trouble-row-is-red-just-after-midnight | made | 7b8d16ddf |
| turns-acp-host-close-leaves-its-guard-runner | made, plus one more runner closed in the named test file | 873c2d84e |
| turns-browser-tests-run-on-macos-too | made | 2e19737ba |
| turns-renewed-bound-ends-a-silent-child-test-unsteady | made: the cause found was not the one the text named first | da9fff7d7 |

### Fix 1, turns-codex-full-path-test-red-on-windows: left out

The red is seen only on Windows. There is no Windows machine here, and no code I can read
or run here shows the cause, so I made no fix and wrote down what I found.
- On Linux `test_with_a_full_path_set_the_host_and_the_pull_run_it` passes, at the base and
  at the tip.
- `test_codex_limits.py::test_with_no_host_the_pull_starts_an_app_server_of_its_own` runs
  the same stub app-server through the same pull, and the fix's text does not name it as
  red on Windows. The red test differs from it in two ways:
  - (a) the binary comes from `[codex] program` as a full path (`other-codex`, off PATH),
    not from a PATH lookup;
  - (b) before the pull it opened a Codex endpoint and stopped it again, so `_from_hosts`
    goes first.
  `codex_rate_limits` gives None, with its reason logged, when (b) uses up the 10 s, when
  `program()` raises, and when `_from_app_server` raises. Which of these happens on
  Windows can be read from the log.
- Owed, on mini-2, to find the cause:
  `uv run --locked python -m pytest packages/turns/tests/test_codex_program.py -k full_path -o log_cli=true --log-cli-level=INFO`
  Then read the line that starts `no Codex rate limits`.
- To send the fix back to wait: `moxi rounds fix back moxi turns-codex-full-path-test-red-on-windows --reason "Windows-only; cause not found from Linux; needs the logged reason on mini-2"`

### Fix 2, turns-page-test-of-a-trouble-row-is-red-just-after-midnight: made (7b8d16ddf)

- Changed: packages/turns/tests/test_browser_page.py.
- Added a helper, `day_word(times, at)`. It gives `(?:yesterday )?` only when midnight in
  the arrangement's zone (Asia/Kolkata) falls between `at` and `at + TEST_S`. The page
  must be drawn inside that span, because `TEST_S` is the test's own bound. At any other
  moment it gives nothing, so the bare time of day is still required: no pattern is
  looser outside the minutes around midnight.
- It is used for the seeded since-times at lines 139 and 232, which the fix names, and for
  the two `idle since` patterns in the same test as line 139. Those follow the real clock
  the same way.
- Tests: test_browser_page.py -m browser in Chromium, 53 passed (92 s, -n 2).
  - A probe of the helper gives the optional word for 23:59:05 in the zone and none for
    noon.
  - Showing the red in a real run would mean running at the zone's midnight. I didn't do
    that.

### Fix 3, turns-acp-host-close-leaves-its-guard-runner: made (873c2d84e)

- Changed: packages/turns/src/moxi_turns/acp/host.py and
  packages/turns/tests/test_acp_interactions.py.
- `AcpHost.close` now closes `self.guards`, after its connection, as the other endpoints
  do.
- In test_acp_interactions.py, a helper `put_guards(host, runner)` closes the runner it
  replaces. The five replacements use it, and so does `guarded_host`, which put None in
  place of the host's runner.
- The new test, `test_a_closed_host_leaves_no_guard_thread_of_its_own`, does this:
  - an allow judge runs on the host's runner;
  - it reads the runner's threads while the host is open (`turns-guard-t.allow` among
    them);
  - after the host has closed, it joins each with a 5 s bound and asserts that none is
    alive.
- The new test is red without the change to host.py: `['turns-guard...uard-records']`
  were left alive.
- More than the text named: after the fix, all the ACP test files together left 2 guard
  threads, `turns-guard-records` and `turns-guard-t.allow`. They come from
  `test_an_allow_at_the_interaction_point_is_a_verdict`. That test asks a bare
  GuardRunner of its own and never closes it; it replaces no host's runner. It now closes
  it in a `finally`. The file is the one the fix names.
- Counts, from a session-end thread count, all test_acp_*.py in one process:
  - after the fix: 0 guard threads left;
  - with the host fix but before that last close: 2.
- Tests:
  - all test_acp_*.py: 928 passed, at -n 2 and again in one process;
  - the new and changed tests 5 times under -n 2: 5 × 2 passed.

### Fix 4, turns-browser-tests-run-on-macos-too: made (2e19737ba)

- Changed: packages/turns/tests/panel_kit.py.
- `MARKS` now skips only `sys.platform == "win32"`, with the reason "the Windows run is
  owed". test_browser_phone_asks.py already skipped only Windows.
- Tests: turns -m browser in Chromium, 86 passed (153 s, -n 2). On Linux the mark changes
  nothing.
- The macOS WebKit run can't be made here; it is owed below.

### Fix 5, turns-renewed-bound-ends-a-silent-child-test-unsteady: made (da9fff7d7)

- Changed: packages/turns/tests/test_limit_restart_parent.py.
- I looked first where the text said to: whether tick's one wake-up can come before the
  parent's timer takes in the renewed bound. It can't be lost:
  - `tick` moves the clock before it takes the lock, then notifies;
  - `_run_timer` reads the clock under that lock, and holds the lock until it waits.
  - So a timer that misses the notify still reads the moved clock.
- The cause found is different. A child tells its parent of a restarted limit twice for
  one steer: at admission (`steer` → `_renew_at_parent`) and again when the harness takes
  it (`on_steered` → `_renew_at_parent`). Both words count the bound from the parent's
  clock at the moment the word arrives.
- What the test did: it waited only until `life_by` equalled the renewed value, and the
  first word is enough for that. It then moved the clock by `LIFE_S`.
- What went wrong: when the second word reached the parent after that move but before the
  timer read the clock, `renew_life` counted the bound again from the moved clock.
  `life_by` then lay a whole `LIFE_S` ahead, and the call was never capped within the
  wait.
- The test now counts the child's asks to tell (a wrapper on the endpoint's
  `_renew_at_parent`). It moves the clock only once both asks were made and no
  `turns-endpoint-renew` thread is still telling, and it checks `life_by` after that.
- Shown by a temporary probe, not committed:
  - the rig delays the second word by 0.4 s and holds the parent's timer off its lock
    for 0.3 s after its next wake-up;
  - the old form went red ("capped" never came);
  - the new form passed under the same rig.
- The product's behaviour is unchanged. A second word moments after the first moves the
  bound by those moments only, as now.
- Tests: the file 5 times under -n 2, 5 × 15 passed.

### Tests and checks at the tip (da9fff7d7)

- turns whole suite, not browser: 8004 passed, 44 skipped, 4 warnings (658 s, -n 2); the one more is the new ACP test. At the base, before any change: 8003 passed,
  44 skipped (677 s, -n 2). My first edits landed in the tree while that base run was in
  its first minutes.
- turns -m browser, Chromium: 86 passed (at 2e19737ba; the only later change is to a test
  that is not a browser test).
- `uv run --locked moxi-dev check --only names packages/turns`: pass.
- ruff on every touched file: pass.
- `moxi-dev check --static`: exit 0. For it I pointed a local `main` at the base; it was
  never pushed.
- `moxi-dev check --only lint packages/turns`: pass.

What the next builder must know: nothing is in the tree uncommitted.

## Decisions

1. Fix 3 reached one runner more than the text named: the bare runner in
   `test_an_allow_at_the_interaction_point_is_a_verdict`, closed in the same named file.
   Weight: small. Forecloses nothing.
2. Fix 5's cause is not the one the text suggested looking at first. The fix is in the
   test only: it waits for the child's second word. Product code was not changed.
   - The other way would be for the parent to refuse a renewal that comes after its bound
     has passed by its clock. That is a behaviour the fix's text doesn't name, so I left
     it out.
   - Weight: small. Forecloses nothing. Whether a late second word should move the bound
     at all is open for a later design.
3. Fix 1 left out (see above). Weight: the Windows red stays until its logged reason is
   read on mini-2.
4. Fix 2 widens the pattern only within `TEST_S` before the zone's midnight. I did not
   hold the clock. Weight: small.

No setting or switch was added and no deploy step is needed.

Changed test files, for the lead's Windows and macOS runs:
- packages/turns/tests/test_browser_page.py
- packages/turns/tests/test_acp_interactions.py
- packages/turns/tests/panel_kit.py
- packages/turns/tests/test_limit_restart_parent.py

## The cloud session

- The notes copy:
  - It was at /home/user/moxi-notes, beside the moxi checkout: 748M, 36003 files (.git left
    out). It was cloned when the session started; its .git was made at 01:30:32 UTC.
  - Files of it I read, all in notes/designs/fixes-turns-2: cloud-prompt-b1.md,
    brief-b1-build-1.md, base-b1-1.md, round-note.md, lead-notes.md, slices-b1.txt, and the
    head of queue-fxt2-b1-vb1.md.
  - I didn't read small-fixes.md separately; its text is in base-b1-1.md.
  - Files I was sent to that were not there: none. The fixes' links were not needed: the
    comms message of fix 1, the CI jobs of fixes 2 and 5, and the 3e327fc8 note of fix 4.
    The build report of moxi/fixes-turns-1 that fix 3 cites is not in this round's folder,
    and I went on without it.
- What this session could not do that a builder on the lead's computer does:
  - the rounds commands: claim, next, check, merge-target, finish, switch;
  - mini-2 (Windows) and mac-1 (macOS), and moxi remote run;
  - Firefox and WebKit runs, the render set, and a look at a render test's picture;
  - the commit skill's step with `moxi repo rules` and its Commit-Check trailer: commits
    follow git log's style instead, and end with [skip ci];
  - skills: I read CONTRIBUTING.md (its names rules) in their place, and named things by it.
- What I had to install or work around, with the time each cost:
  - uv native-tls, the checker user, uv and the CA bundle copied, tini from apt: about 1 min.
  - Playwright wants chromium revision 1248, and 1243 is installed. I symlinked
    chromium-1248 and chromium_headless_shell-1248 to the 1243 folders under
    /home/checker/.cache/ms-playwright: about 1 min.
  - The 10-minute foreground limit: the suites ran detached with logs under /home/checker.
  - `uv run` rebuilt the editable packages on each call after a chown; I used `--no-sync`
    while a suite ran.
- Times (UTC): first command 2026-12-30 01:30:37; last push 2026-12-30 about 02:16 (this report's push). Test and check runs
  took about 32 of the 46 min of the wall time: the two whole turns suites about 22 min, and
  the browser suite, the ACP runs, the repeats and the checks the rest.
- Tokens, taken 2026-12-30 02:14:50 UTC from this session's transcript (summed once per message id, before this report's commit): input_tokens 176, cache_read_input_tokens 11072633, cache_creation_input_tokens 142601, output_tokens 43478, requests 93.

## Hand-in

state: done
left: fix turns-codex-full-path-test-red-on-windows, left out: its cause shows only on Windows; read the reason it logs on mini-2 with `uv run --locked python -m pytest packages/turns/tests/test_codex_program.py -k full_path -o log_cli=true --log-cli-level=INFO`, and send it back with `moxi rounds fix back moxi turns-codex-full-path-test-red-on-windows --reason TEXT`
left: Windows run of the changed tests (mini-2): `uv run --locked python -m pytest packages/turns/tests/test_acp_interactions.py packages/turns/tests/test_limit_restart_parent.py -n 2`
left: macOS run of the changed tests (mac-1): `uv run --locked python -m pytest packages/turns/tests/test_acp_interactions.py packages/turns/tests/test_limit_restart_parent.py -n 2`
left: macOS WebKit run of turns' browser tests, which now run there (mac-1): `uv run --locked python -m pytest packages/turns -m browser --ui-browser webkit -n 2`
owed: Firefox run of turns' browser tests, test_browser_page.py included (lead's computer): `uv run --locked python -m pytest packages/turns -m browser --ui-browser firefox -n 2`
owed: the render set at the tip and `moxi rounds check moxi/fixes-turns-2 B1 --wait` (lead or queue)

Four fixes are built in 7b8d16ddf, 873c2d84e, 2e19737ba and da9fff7d7, and one is left
out with its reason. The build is handed in for its check; the lead queues the finish.
