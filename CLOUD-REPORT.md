# Cloud report: four flaky tests in usage and comms

Start commit: `1b09419400053c37dc7ef7631038f3348110af32`. Branch: `claude/cloud-fcu-b1-flaky-comms-usage`.
One build commit, then this report as a second commit.

## Summary

| Item | Test | Cause, as proved | Fault in code |
|---|---|---|---|
| 1 | usage `test_mark.py`, teardown of `test_the_crossing_group_is_read_through_the_cores_extensions` | The test before it ends while its released handler's thread (`usage-crossing-slow`) still saves; the save's `os.replace` runs after that test's tmp is removed, and its cleanup lands inside the next test's fence | none (tests only, as the design said) |
| 2 | comms `test_mcp_listen.py::test_the_endpoint_adds_no_idle_wakeups` | Counted the whole process's switches, so noise outside the endpoint came in; **and** it could not see uvicorn's tick at all (see below) | none in src |
| 3 | comms `test_browser_page.py::test_markup_in_a_message_is_drawn_as_text` | Late lines in critic's just-opened box (the queue's read, then the check's line) move builder-2's `Message` between the aim and the click. Proved on **chromium only**; Firefox could not be installed here | none (tests only) |
| 4 | comms `test_browser_send_block.py::test_a_placed_box_sends_once_and_says_how_it_went` | The block reads the queue once after the send. **Fault in code:** the daemon answers an operator's send once the message is posted (`Daemon._send_as_operator` returns its id), and the queue row is written later by `Daemon._event_loop` → `_route`, so a read that comes first lists no row and the count is left out for good. A 503, no answer and a `state: error` read give the same page | `#readQueue` in `web/src/send.ts` (one read; any trouble lost the count) |

## What I built, file by file

- `packages/usage/tests/test_mark.py`: the autouse fixture `fresh` notes the handler threads alive before
  the test (`run_handlers` names them `usage-crossing-<name>`), and after the test joins every new one
  (bound 20 s, the bound `Handler.finish` uses) and fails the teardown if one still runs. This closes it
  in one place for every test in the file, `test_a_handler_past_the_wait_costs_only_its_line` and
  `test_a_handler_that_overruns_marks_handler_wait_ms_costs_only_its_line` included. `mark.py` unchanged.
- `packages/comms/tests/test_mcp_listen.py`: the idle test now reads, on the endpoint's own loop, what
  each timer the loop holds will wake (by the coroutine of the task it resumes), counting a timer that has
  come due and waits in the loop's ready queue too. It compares a daemon with the endpoint off and one with
  it on; they must hold the same timers. It asserts first that the off loop holds at least one timer (so it
  reads something) and that the endpoint's listener is on the loop it reads. `_switches`/`_idle` removed.
- `packages/comms/tests/test_browser_page.py`: a helper `press_past_box(root, target)`: waits until the
  opened row's box shows its check's line (`[data-part="opened"] [data-line="dry"]`), then clicks through
  `moxi_ui.testing.browser.press` (which waits for the page's reading mark, i.e. every GET). Used in the
  markup test and the three other tests that click below or beside a box that has just opened:
  `test_when_a_message_would_be_read_held_for_a_cold_cache_live_for_a_warm_one`,
  `test_the_dry_run_says_a_recipient_is_working_while_its_turn_is_open`,
  `test_on_the_small_install_mail_reads_not_read_yet_with_no_session_cache_or_links` (its `Details`).
  `moxi_ui` is loaded with `pytest.importorskip`, as `test_browser_send_block.py` already does: a
  top-level import broke comms' import contract ("an optional module is reached only through
  moxi.modules.load").
- `packages/comms/web/src/box-model.ts`: `countable(queue, sent)` (a queue read after a send is one the
  receipt can count from: `up`, and, when the receipt counts what waits, it lists the message sent or has
  rows past the cap) and `readQueueAfterSend(read, sent, onQueue, stopped, wait)` (reads again after any
  other read, `RETRY_MS` apart and `RETRIES` times at most, both imported from `feed.ts`; stops and takes no
  answer once `stopped()`). Whether the receipt counts is taken from `sendWords` itself, so the held
  deliveries are not listed twice.
- `packages/comms/web/src/send.ts`: `#readQueue` uses `readQueueAfterSend`; stopped when the element's
  own box is no longer this box or the box is closed. Only the GET is repeated; `api/send` goes once. The
  header note now says the queue is read until it lists the message sent, a few times at most.
- `packages/comms/web/test/box-model.test.mjs`: four tests (below).
- `packages/comms/tests/test_browser_send_block.py`: the send test refuses the queue's first read itself
  (`page.route`, a 503), still expects `1 message now waits for it.`, and checks one `POST api/send` and
  one posted message.
- Built: `packages/comms/src/moxi_comms/web/send.js`, `page.js` (the page bundles `box-model.ts` too),
  `build-stamp.txt`. A build at the start commit changed no file (checked in a separate worktree).
- `packages/comms/CHANGELOG.md`: one bullet, first under `## Unreleased`.

No other file and no other package changed; no README sentence became wrong.

## Tests added or changed, and what each proves

- usage `fresh` (every test in `test_mark.py`): no test ends while a crossing handler thread it started
  still runs, so no late save writes after its tmp is gone.
- comms `test_the_endpoint_adds_no_idle_wakeups`: the endpoint keeps no timer of its own on its loop.
- comms `press_past_box` users: a click below a just-opened box waits for the box's check line and the reads.
- comms `test_a_placed_box_sends_once_and_says_how_it_went`: a refused first queue read no longer costs the
  receipt's count; the message is posted once.
- web `box-model.test.mjs`:
  - "a queue read after a held send counts once it lists the message sent": `countable`'s rules.
  - "the queue is read again after trouble, a second apart, until it lists the message sent": a 503, no
    answer (0), `state: error` and a queue without the row are each read again, 1000 ms apart, and the reads
    stop at 1 + `RETRIES` (the fifth answer is never read).
  - "a queue that lists the message sent is read once, and so is any queue for a receipt that counts nothing".
  - "a box closed or replaced takes no late queue and reads nothing more" (also when closed during the wait).

## Each item: forced at the start commit, fixed, forced again

All forcing code is outside the repo (a pytest plugin loaded with `-p`, or test text appended to the file
for the run and removed before the commit). The exact forcing is described here.

### 1. usage, test_mark.py

Forcing: a plugin wraps `os.replace` and `os.unlink`. In a thread whose name starts `usage-crossing-`, the
replace waits until the test that started it has returned from its body, then until the next test's setup
begins (or 2 s); the unlink of the `.tmp` waits until the next test's fixtures are set up (or 2 s). Run with
`MOXI_TEST_TEMP=ram` (each test's tmp is removed once its teardown ends) and
`-m "slow or not slow" -k "overruns_marks or crossing_group_is_read"`.

Before (start commit), the page seen in CI:

```
ERROR at teardown of test_the_crossing_group_is_read_through_the_cores_extensions
the test fence refused, outside the test's call:
  os.remove /dev/shm/mx-…/usage/state/usage/marks/.claude-0190b000-…-0000000004b1.json.4aefc2a7.tmp: outside the test's tmp
Captured log setup
WARNING moxi.usage:mark.py:1334 the fired marks or waiting lines could not be written; …
  File ".../mark.py", line 616, in _save / line 610, in _persist / moxi/files.py line 792, in update /
  line 317, in atomic_write / line 352, in replace
FileNotFoundError: [Errno 2] No such file or directory: '.../.claude-….json.4aefc2a7.tmp' -> '.../claude-….json'
2 passed, 185 deselected, 1 error
```

(A first try that held only `_save`, or released before the next test's fence was armed, did not give
this page; holding inside the save at the replace, as above, does.)

After, same forcing: `3 passed` (the 2 s hold now ends inside the test that started the thread). The
forcing applied to the whole file is not meaningful: tests that join their handler inside the body
(`Handler.finish`) then wait on the held replace.

### 2. comms, idle wakeups

Forcing: a plugin wraps `Daemon.start`; when the started daemon serves tools (the test's second stretch),
it starts a thread in the test process that wakes every 10 ms for 5.5 s.

Before: `AssertionError: (134, 629)` / `assert 629 <= (134 + 15)` (CI: `(124, 141)`, `141 <= 124 + 15`).

Finding: at the start commit, with uvicorn's own main loop put back (`server.main_loop()` started as a task
on the loop after `startup`), the original test still passed 2 of 3 runs (`135 134`, `135 134`, and one
noise failure `138 154`). The daemon's loop already wakes every 50 ms (`moxi.aio`'s loop guard, `_TICK`
0.05), and uvicorn's 0.1 s sleeps land on the same wakes, so no count of switches can see the tick. My first
rewrite (switches of the endpoint loop's thread only) showed the same: `99 99` with the tick back. So the
test now reads timers, not switches.

After, same forcing: passes (6 of 6 forced runs).
With uvicorn's main loop put back (not committed):

```
E       AssertionError: assert ['Server.main_loop', '_guard'] == ['_guard']
E         At index 0 diff: 'Server.main_loop' != '_guard'
E         Left contains one more item: '_guard'
```

A first timers version read only `loop._scheduled` and failed once in 9 runs with
`the daemon's loop holds no timer, so this test reads nothing`: the read had run while the guard's timer had
come due and its wake waited in the ready queue. The committed version counts those too (25 of 25 after).

### 3. comms, markup test (chromium only)

Forcing at the start commit (test text appended for the run): critic's `POST api/check` and its
`GET api/queue?name=critic` are held by `page.route`, a gate the test owns. After the quote shows,
builder-2's `Message` is aimed at (its bounding box: y 560.5); the queue's read is let go (the page settles:
builder-2's button moves to y 536.5); the mouse clicks the aimed point; the check is let go.

```
E   AssertionError: Locator expected to contain text '<img src="x" …'
E   Error: element(s) not found
tests/test_browser_page.py:1243   (both 12-hour and 24-hour variants)
```

Measured: critic's held queue read draws a `Reading…` line 24 px tall, and the check's line is 26 px tall; each
moves builder-2's row. With the check alone held, builder-2's `Message` moves from y 536.5 to 562.5 between the
aim and the click.

What differs from CI: on chromium, the stray click lands on planner's row (planner's box opened), not on an inert
spot. CI's page (critic still open, builder-2 closed) needs the click to land outside builder-2's row. Here
builder-2's button sits 30 px into its 56 px row, so a 26 px shift only moves the click onto builder-2's own row
text, which opens builder-2 anyway (I tried that, and a press before the shift with the release after it: both
open builder-2). Firefox's row layout could not be measured here. So the cause class (late lines in the opened
box move the row below between aim and click) is shown with CI's failure text, but **CI's exact page was not
reproduced, and nothing was proved on Firefox**.

Fix forced again (the fixed test's steps, with both answers held by the test's gate until 1.5 s after critic's
box opened, released from the page's own timer through a console message while the test waits to click):
`2 passed`, and the test asserts the gate opened before the click and that both reads were held.

### 4. comms, send block

Forcing at the start commit, one parametrized test appended for the run: the block's first queue read after
the send gets (a) a 503, (b) no answer (`route.abort`, status 0), (c) a 200 with `state: error`, (d) a 200 up with
no row; and (e) the real race: `rig.daemon._route` is held until the page's queue read has finished. Each of the
five gave CI's page exactly:

```
E   AssertionError: Locator expected to have text '1 message now waits for it.'
E   Error: element(s) not found
line: Sent <time> | Held until planner's next turn. Its cache went cold at <time>, and nothing wakes it for
mail. It reads this when you next type into it, or at a session start, /clear or compaction.
reads of the queue: 1, POST api/send: 1
```

The daemon question, from reading the code and the forcing (e): `api.send` → `sending.run` builds the result's
recipients from the plan, and the daemon's `send` for the operator (`_send_as_operator`) posts to the record and
answers with the message id; routing, which writes the `queue` row (`store/books.py`), runs later on the daemon's
`_event_loop` from the record's subscription. So the daemon does answer before the row can be read, and a read
straight after the send can miss it. Which of (a) to (e) happened in CI can't be told from its log; (e) is a real
fault that gives the same page, and the fix covers all five.

After, same forcing: `5 passed`; each made 2 queue reads and 1 `POST api/send`.

## Runs

The sandbox runs tests as an ordinary user with umask 022, `UV_PYTHON=3.12`, Chromium through a folder of
symlinks named for the wanted build.

20 runs in a row under `-n 2` (script outside the repo, bounded by `timeout`, stops at the first failure, reads
the passed count of each run):

| Test(s) | Browser | Runs | Passed |
|---|---|---|---|
| usage `tests/test_mark.py`, whole file, `-m "slow or not slow"` (the fixture changes every test; includes the three named tests) | n/a | 20/20 | 3740 (187 each) |
| comms `test_the_endpoint_adds_no_idle_wakeups` | n/a | 20/20 | 20 |
| comms page: markup, when-a-message, dry-run working, small-install (both time variants: 8 tests a run) | chromium | 20/20 | 160 (40 each test) |
| comms `test_a_placed_box_sends_once_and_says_how_it_went` | chromium | 20/20 | 20 |
| the same browser tests | firefox | **0: owed by the lead** | n/a |

Whole suites, once each (`-n 4`):

| Suite | Result | Wall |
|---|---|---|
| usage (default options) | 2072 passed, 3 skipped | 26 s |
| usage `-m slow` | 23 passed, 9 failed, 1 skipped, 1 xfailed | 131 s |
| comms (default options) | 6586 passed, 1 failed, 54 skipped | 378 s |
| comms `-m slow` | 1 passed | 13 s |
| comms `-m browser`, chromium | 113 passed | 227 s |
| comms `-m browser`, firefox | 1 passed, 112 skipped ("firefox can't start on this machine: … Executable doesn't exist") | 21 s |
| web: `npm run check` | "13 package(s), types and built files match" | |
| web: `npm test --workspaces --if-present` | 3007 pass, 0 fail | |

Failures, all this sandbox's:

- usage `-m slow`: 9 in `tests/test_bench.py`, wall-clock budgets (e.g. `assert 457.1 < 300`,
  `assert 25.4 < 15.0` for an import). Alone with `-n 0` on a quiet machine: 7 still fail. With my changes
  stashed (the start commit), the subset `30_day_terms or warn_at_listener or hook_path` fails 5 of 11 the same
  way. My only usage change is in `test_mark.py`.
- comms: `test_the_contributor_and_listener_import_light` (`assert 11668 < 10000.0`, an import-time budget). It
  fails alone too, and fails at the start commit with my changes stashed.

The timing tests I changed were each run far more than five times under `-n 2` (table above).

Static checks from the repo root:

- `uv run --locked moxi-dev check --static`: exit 0 (tags, refs, names, ruff, renames, release, pronouns,
  machine, times, reads all pass).
- `uv run --locked moxi-dev check --only lint`: fails only on moxi-dev's known `_wmi` finding
  (`tests/test_kit.py:868:12: DEP001`). comms, usage and the rest pass.

## Scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from 1b09419400053c37dc7ef7631038f3348110af32 .`
exit 0, with no output of its own (only uv's notices that `native-tls` is deprecated). Run over both commits,
and run again after this section was written. My own read of `git diff 1b0941940..HEAD` found no home path,
user name, machine name, token or key.

## Decisions the design left open

- (minor) Item 2: the idle test no longer has the `skipif(not LINUX)`: it reads the loop's timers, not `/proc`.
  It reads `asyncio`'s private `_scheduled`, `_ready`, `_callback`, `_args` and `_callbacks` (CPython's base loop,
  which the Proactor loop on Windows shares). Forecloses nothing; if Windows or macOS show a timer of their own,
  the comparison off/on still holds, since both stretches run on the same kind of loop.
- (minor) Item 2: I changed the method, not only the noise. The design's example (switches of the endpoint's
  threads) can't fail with uvicorn's tick back here, because the loop guard already wakes at 20 Hz.
- (minor) Item 3: the helper applies to four tests. I left the clicks that open a row before any box is open, and
  the clicks inside a row above its box (`Close`, `waits` thread link), as they were.
- (minor) Item 4: `Feed` itself is not reused, since it reads again on a 503 only and its value has no notion of
  "lists the message sent"; `RETRIES` and `RETRY_MS` are imported from `feed.ts` so the bound is the page's. An
  intermediate queue that is up but lacks the row is drawn (it shows no count) and replaced by the next read.
- (minor) Item 4: a queue with rows past the cap (`more > 0`) counts as final, since the message sent may be among
  them.

## Owed by the lead

- Firefox (could not be installed: `playwright install firefox` fails with `Download failed: server returned code
  403 … no rule or allowlist entry allows host "cdn.playwright.dev"` and the same for
  `playwright.download.prss.microsoft.com`): item 3's forced failure and its proof of cause, item 3 and item 4's
  20 passes each (with the other three page tests I changed), and the whole comms browser suite.
- Item 3's exact CI page: on Firefox, check that a 26 px shift (the check's line) moves the aim outside
  builder-2's row.
- Windows and macOS, each test file I changed: `packages/usage/tests/test_mark.py`,
  `packages/comms/tests/test_mcp_listen.py` (the idle test now runs there too),
  `packages/comms/tests/test_browser_page.py`, `packages/comms/tests/test_browser_send_block.py`,
  `packages/comms/web/test/box-model.test.mjs`.

## Deploy steps

None: no config, setting, store or route change. The built web files are in the commit.

## Before the local checks

- The comms CHANGELOG bullet is the first under `## Unreleased`; other builds touch the same file.
- `page.js` changed with the build because the Comms page bundles `box-model.ts`; its behaviour is unchanged.
