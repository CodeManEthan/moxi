# Build report: ui small fixes, stage B1 (cloud build)

Branch `claude/cloud-build-fxu3-b1`, base `bc7b1b1857862ac5aba9492e69a305f738f0fd41`.
One slice: the 7 small fixes of ui. Each fix is its own commit, pushed when its tests
were green; every commit message ends `[skip ci]`. Every test run here was Linux x86-64,
Python 3.12, Chromium (Playwright's bundled build of the preinstalled browser), at -n 2
or less, under the repo's own test fence.

## Slice B1: the 7 small fixes

| fix | result | commit |
| --- | --- | --- |
| ui-kit-render-test-times-out-in-firefox-on-windows | left out: its cause can't be found from here | none |
| gateway-pwa-test-writes-two-settings-of-one-size | made | b1071218c |
| ui-watchdog-exit-deadline-test-reads-a-coarse-clock-on-windows | made | 542c79334 |
| ui-settings-borders-test-off-by-one-pixel-in-firefox-on-arm | made; the Firefox-on-ARM proof is owed | c1b3186f3 |
| ui-test-shell-drops-the-windows-user-name | made, with a unit test in a second file | 5ccb8fd3e |
| ui-times-test-without-a-browser-fixture-loses-playwrights-loop | made | 8161a326f |
| ui-answer-cut-builds-a-path-for-every-value | made, the first way the fix's text gives | 41ae2f83e |

I took them in a different order from the file's (5, 2, 3, 6, 7, 4, then 1). Every fix
says `after: none`, so no fix waits on another.

### ui-kit-render-test-times-out-in-firefox-on-windows: left out

What I found:
- Three waits could give out, and the inner run reported two of them. One is
  `_open_settled`'s `wait_for(#moxi-panel > moxi-ui-page)` after `goto`
  (`moxi_ui/testing/__init__.py`, the error in test_the_fixture_page). Another is the
  same wait in the shell's `sign_in`, which runs when a context is opened.
  The third is the inner shell's start, which the setup errors point to: they were
  TimeoutErrors in all four setups. The waits are at `WAIT_MS` (20 s). The inner pytest
  has a 150 s bound.
- GitHub's Windows can't show this failure. ci.yml's `browser-other` job runs ui's browser
  tests on Windows in Chromium only. Firefox runs only on Linux, where it is green. So
  no run on GitHub tells which wait gives out on Windows Firefox.
- Here, in Chromium, the whole test takes 13.5 s (`--durations`). On mini-2 in Firefox
  its inner run took 144 s and 53 s when it failed, and 101 s when it passed. So even the
  passing run there is close to the inner 150 s bound. Firefox on Windows is about ten
  times slower here, at the page's first load or at the browser's start.
- Without the logs (mini-2-browser.log, mini-2-ff-again.log are with the lead) and
  without Firefox on Windows, I can't tell which of the waits gives out. The fix's text
  asks for a mend by a condition, not a longer wait. So, as the lead note asks, I made no
  change and built nothing by guess.
- To go on, on mini-2: run the inner command with `-rA --durations=0` and Playwright's
  `DEBUG=pw:api` in its env. That shows whether the time goes to the browser's launch,
  the shell's start or the first `goto`. The command is under left: below.
- Before the finish: `moxi rounds fix back moxi ui-kit-render-test-times-out-in-firefox-on-windows --reason "cause not found without Firefox on Windows; see the B1 report"`.

### gateway-pwa-test-writes-two-settings-of-one-size: made (b1071218c)

- File: packages/ui/tests/test_gateway_pwa.py only.
- I confirmed the cause in the code. `moxi/config.py:711` keys its cache on
  `(st_size, st_mtime_ns, st_ino)`. `'this is not toml = = =\n'` and
  `'[panels]\nkeys = false\n'` are both 24 bytes with CRLF line ends (23 and 22 with LF).
- The text that is not TOML is now `'this is not toml at all = = =\n'`: 30 bytes with
  LF, 31 with CRLF. The settings texts the test writes are now 49/52, 30/31 and 22/24
  bytes (LF/CRLF), so each write leaves a file of a new size. A comment says why.
- Tests: test_gateway_pwa.py, 12 passed. The test can't be made to fail here: the
  failure needs Windows's coarse file time.

### ui-watchdog-exit-deadline-test-reads-a-coarse-clock-on-windows: made (542c79334)

- File: packages/ui/tests/test_loopback_serve.py only.
- The bound is now `stop.decided_at + 0.3 - time.get_clock_info("monotonic").resolution`.
  That allows one step of the clock both times are read from. On CPython 3.12 for
  Windows, `time.monotonic` is GetTickCount64 and its stated resolution is 15.625 ms,
  so 0.297 and 0.296 now pass. On Linux the resolution is 1e-9 s, so the bound is the
  deadline itself.
- The watchdog itself (`serve.py _Stop._watch`) is unchanged.
- Tests: the watchdog tests five times at -n 2, all green; test_loopback_serve.py,
  38 passed and 1 skipped.

### ui-settings-borders-test-off-by-one-pixel-in-firefox-on-arm: made, proof owed (c1b3186f3)

- File: packages/ui/tests/test_browser_borders.py only.
- Cause, read from the code: the test ran `scrollIntoView({block: 'center'})` on the
  table and then read four boxes with four `bounding_box()` calls. The same file already
  records, at the tab strip part, that Firefox takes a fractional offset from
  scrollIntoView and settles it a pixel away at its next paint, after the box is read.
  The reported figures fit that cause exactly:
  - row 0 is at y 384 with height 27, so it ends at 411, while row 1 starts at 412;
  - the pixel row read at y 410 is the background, one row above the drawn edge.
- Change: in one `evaluate`, the test now
  1. centres the table;
  2. rounds every scrolled ancestor's offset and the window's to whole pixels, as the
     tab strip part does;
  3. waits two animation frames (a condition, not a sleep);
  4. reads the two header boxes and the two row boxes unrounded, with
     `getBoundingClientRect`.

  The edge's pixel row is the one above the row's snapped bottom, as before, now taken
  from the unrounded box. The 0.5 px tolerance is unchanged.
- I can't see Firefox on ARM, or Firefox at all, here. The lead note lets me fix a red
  seen only there when the code shows its cause. Here I judge that it does: the same
  test file names this very Firefox behaviour. Still, this is a cause I read, not one I
  saw. The five Firefox runs on ARM the fix asks for are under owed:.
- Tests: test_settings_and_phones_borders (4 cases) five times in a row in Chromium at
  -n 2, all green.

### ui-test-shell-drops-the-windows-user-name: made (5ccb8fd3e)

- `USERNAME` is added to `_KEPT` in packages/ui/src/moxi_ui/testing/shell.py, as
  moxi-dev's `WINDOWS_KEPT_ENV` has it. Its comment says why.
- A second file: packages/ui/tests/test_testing.py gets
  `test_a_shell_keeps_the_accounts_name_that_getuser_reads_on_windows`. The fix's text
  names no test file. Its proof, rounds' test_browser_acts.py, is another package's and
  needs Windows. So I added a small unit test of `shell_env` beside the kit's other
  `shell_env` tests: it fails without the fix and passes with it.
- The Windows proof is under left: below.

### ui-times-test-without-a-browser-fixture-loses-playwrights-loop: made (8161a326f)

- packages/ui/src/moxi_ui/testing/__init__.py: a new `_BROWSER_FIXTURES = {ui_browser,
  ui_times}`. `_without_playwright_loop` keeps Playwright's loop mark for a test that
  takes either one. The module doc's `ui_browser` entry says so.
- I chose this over having `ui_times` take `ui_browser`. Two plain tests of
  test_testing.py take `ui_times` with no browser (they check the arrangement and
  `apply`). If `ui_times` took `ui_browser`, they would launch a browser in a plain run.
- Test, in packages/ui/tests/test_testing.py (the fix's text names
  test_testing_plugin.py, which doesn't exist; the kit's tests are in test_testing.py):
  `test_a_context_ui_times_opens_alone_runs_behind_another_tests_browser`. It runs an
  inner pytest in which one test takes `ui_browser` and the next takes `ui_shell` and
  `ui_times` alone and opens a context.
  - Without the fix: `2 failed, 1 passed`, with
    `RuntimeError: Browser.new_context: no running event loop`, the reported error.
  - With the fix: green five times at -n 2.

### ui-answer-cut-builds-a-path-for-every-value: made (41ae2f83e)

- packages/ui/src/moxi_ui/loopback/routes.py: `_cut` now takes `at`, which is None at
  the root, else `(parent, key)` with the key as the value holds it. Of the fix's two
  ways, this is the first: pass the parts, join them only in the error and in
  `on_dropped`.
- A new `_path(at)` folds the keys through the same `_join`, so the paths keep the
  same words, empty keys included. It is called only for a `ProjectionError` and for
  `on_dropped`. The errors' words and the dropped keys' paths are unchanged.
- Tests, in packages/ui/tests/test_loopback_routes.py:
  - `test_projection_joins_a_path_only_for_a_key_it_drops_or_a_value_it_refuses`
    counts `_join` calls. It fails at the base (153 joins for a clean 50-row answer)
    and passes now. It also checks a dropped path and an error's words.
  - `test_a_refused_value_under_data_keys_and_lists_is_named_by_its_dotted_path`
    pins paths through data keys, list indexes and empty keys. It gives the same answer
    at the base and now.
  - The file: 247 passed.
- Measure. Script: ~/scratch/probe/bench_cut.py in the test account's home, kept out of the repo. It
  cuts three answers, each a table holding a list of 3,000 rows of six typed fields
  (string, string, int, bool, nullable string, float), plus a total. The median is
  over 30 refreshes, Linux, CPython 3.12:
  - no key dropped: 22.5 ms before, 16.1 ms after (-28 %).
  - one undeclared key dropped in every row (9,000 dropped paths per refresh), the case
    that still joins a path per drop: 24.5 ms before, 22.7 ms after.
  - Under cProfile at the base, one refresh made 63,009 `_cut` calls and 72,006
    `_join` calls (my shape, with drops). After the change, `_join` runs only for the
    drops.
- Connector: no connector file changed. I couldn't find connector's timed test of one
  call-log refresh, the one whose limit was raised to 0.3 s, at this base: a grep of
  packages/connector/tests for 0.3 and for timed_reading finds none. The owed line below
  stands as the lead note gives it.

### Tests and checks over the slice

- ui plain suite, whole, -n 2: 2307 passed, 16 skipped in 194 s.
- ui browser suite in Chromium, -n 2, in three parts by file:
  - A (test_browser_[a-h]*): 191 passed, 2 skipped in 181 s.
  - B (test_browser_[i-r]*): 275 passed in 300 s.
  - C (test_browser_[s-z]*, then test_confirm, test_gateway_bridge, test_gateway_listener,
    test_gateway_phone, test_listen, test_loopback_wire, test_testing and
    test_testing_first_load): 215 passed, 7 skipped in 470 s.
  - No test is red, so the brief's question of a red at the base doesn't arise.
- Before each commit: `uv run --locked moxi-dev check --only names packages/ui` (exit 0)
  and `ruff check` on the touched files (clean).
- Before hand-in:
  - `uv run --locked moxi-dev check --static` at c1b3186f3: tags, refs, names, ruff,
    release, pronouns, times, reads and starts pass. Machine text failed on one line,
    which was this report's own draft, uncommitted in the tree: a home-folder path. I
    rewrote that line, and `--only machine` then passed.
  - `uv run --locked moxi-dev check --only lint packages/ui`: import contracts 2 kept,
    0 broken; deptry finds no issues; exit 0.
- The changed test files, for the lead's runs on Windows and macOS:
  - packages/ui/tests/test_testing.py
  - packages/ui/tests/test_gateway_pwa.py
  - packages/ui/tests/test_loopback_serve.py
  - packages/ui/tests/test_browser_borders.py
  - packages/ui/tests/test_loopback_routes.py

  Rounds' tests/test_browser_acts.py also proves the `USERNAME` fix there.
- What the next builder must know: fix 1 goes back to wait. Nothing else of this
  slice is in the tree uncommitted.

## Decisions the design left open

- `ui_times` counts as a browser fixture for the loop mark, rather than taking
  `ui_browser`. Weight: small. It forecloses nothing. The cost: a test that takes
  `ui_times` without a browser now runs with Playwright's loop mark when a browser is up
  in its worker, so `asyncio.run` in such a test would fail there. No test does that
  today: I grepped every package's tests that use `ui_times`.
- The answer cut keeps `(parent, key)` links rather than a prepared cutter per shape.
  Weight: small. It forecloses nothing: a prepared cutter can still be built on top of
  it if the profile asks for more.
- The `USERNAME` fix has a unit test in test_testing.py beyond the file its text names.
  Weight: small.
- The borders fix is made on a cause read from the code and the reported figures, not
  seen. Weight: medium, because it can be wrong. If Firefox on ARM is still red after
  five runs, revert c1b3186f3 alone and send the fix back.
- No switch and no deploy step.

## The cloud session

- The notes copy:
  - It is at /home/user/moxi-notes, beside the moxi checkout: 756 MB, 36,437 files.
    Its clone time isn't shown to the session.
  - Files I read, all in notes/designs/fixes-ui-3: cloud-prompt-b1.md,
    brief-b1-build-1.md, base-b1-1.md, small-fixes.md (its text is the base brief's),
    lead-notes.md, slices-b1.txt, round-note.md, and the head of queue-fxu3-b1-vb1.md.
    That last one is the checker's brief, so I read only its head and acted on none of it.
  - Named but not in the copy:
    - comms:4611686018427467521, 4611686018427472035 and 4611686018427472114, named
      by fixes 1, 4 and 5;
    - mini-2-browser.log and mini-2-ff-again.log, named by fix 1;
    - the GitHub run 52549648635, named by fix 3.

    I went on from each fix's text without them. Only fix 1 needed the logs.
  - The design, the module-shaping skill and the commit skill aren't in the copy either;
    the brief points at them, and this slice has no design entry of its own.
- What this session couldn't do that a builder on the lead's computer does:
  - The rounds commands (claim, next, check, merge-target, finish, switch, fix back):
    there is no round store here.
  - Test machines: no mini-2 (Windows), no mac-1 (macOS), no `moxi remote run`.
  - Engines: no Firefox and no WebKit; Chromium only.
  - No render set, and no look at the pictures a render test writes.
  - The commit step: no `moxi repo rules` and no Commit-Check trailer. The commits are
    in the repo's style, end `[skip ci]` and use this sandbox's own git identity.
  - Skills: no commit skill and no module-shaping skill. I followed CONTRIBUTING.md:
    names and units, a bool keyword-only, comments that say what the code does now,
    and backticked names that exist. No public surface was added or moved.
- What I installed or worked around, each in about a minute or less:
  - uv with native TLS, a checker user, uv and the CA bundle copied for it, tini.
  - Playwright 1.5x asks for chromium-1248: I linked the preinstalled chromium-1243
    and its headless shell under that name in the checker's cache.
  - /home/user was not open to the checker; I gave it a+x.
  - The harness's 2-minute foreground limit moved two runs to the background. I waited
    on both.
- Times (UTC):
  - first command 07:01:23; last push about 07:53 (the report's commit).
  - The test and check runs took about 32 minutes of the wall time: ui plain 3 min,
    browser parts 16 min, static and lint 3 min, the per-fix runs and repeats about
    10 min.
- Tokens, from /root/.claude/projects/-home-user/<session>.jsonl, summed once per
  message id at 07:51 UTC: input_tokens 192, cache_read_input_tokens 11,484,912,
  cache_creation_input_tokens 137,406, output_tokens 41,689; 102 requests.

## Hand-in

state: done
left: fix ui-kit-render-test-times-out-in-firefox-on-windows, left out; on mini-2 run its inner test with Playwright's log to find which wait gives out: `$env:DEBUG="pw:api"; uv run --locked python -m pytest -m browser --ui-browser firefox -rA --durations=0 packages/ui/tests/test_testing.py -k test_ui_render_with_ui_shots_shoots_the_page_and_writes_its_record`, three times
left: the USERNAME fix proven on mini-2: `uv run --locked python -m pytest -m browser --ui-browser chromium packages/rounds/tests/test_browser_acts.py` and the same with `--ui-browser firefox`, all 12 green in each
left: the borders fix proven on Firefox on Linux ARM, five runs in a row: `uv run --locked python -m pytest -m browser --ui-browser firefox packages/ui/tests/test_browser_borders.py -k test_settings_and_phones_borders` (and once in Chromium there)
owed: the changed test files on Windows (mini-2) and macOS (mac-1), in Chromium and Firefox, and in WebKit on macOS: `uv run --locked python -m pytest -n 2 packages/ui/tests/test_testing.py packages/ui/tests/test_gateway_pwa.py packages/ui/tests/test_loopback_serve.py packages/ui/tests/test_loopback_routes.py`, then `uv run --locked python -m pytest -n 2 -m browser --ui-browser <engine> packages/ui/tests/test_testing.py packages/ui/tests/test_browser_borders.py`
owed: the watchdog test five times on mini-2: `uv run --locked python -m pytest -n 2 packages/ui/tests/test_loopback_serve.py -k watchdog`, and test_gateway_pwa.py three times there
owed: ui's browser suite in Firefox and in WebKit: `uv run --locked python -m pytest -n 2 -m browser --ui-browser firefox packages/ui/tests` (and `--ui-browser webkit` on macOS)
owed: the render set at the tip (no page changed; none was shot here)
owed: after this lands: if the slowest of five refreshes on mini-2 is under 0.2 s, connector's limit goes back to 0.2 s
owed: before the finish: `moxi rounds fix back moxi ui-kit-render-test-times-out-in-firefox-on-windows --reason "cause not found without Firefox on Windows; see the B1 report"`
owed: the scoped check at the tip: `moxi rounds check moxi/fixes-ui-3 B1 --wait`, from the lead

Six of the seven fixes are built, one commit each, on claude/cloud-build-fxu3-b1:
5ccb8fd3e, b1071218c, 542c79334, 8161a326f, 41ae2f83e and c1b3186f3. The seventh, the
Firefox-on-Windows render test, is left out: I couldn't find its cause from here. Nothing
is uncommitted. No switch and no deploy step. The brief says the builder finishes, but
I hand in: the lead queues the finish.
