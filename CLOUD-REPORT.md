effort: high

# Cloud report: tests that went red on a slow or busy machine

Start commit: `1afbf46ad78a2779ab75ac8dcc86e404dcb077c9` (Merge branch 'memory-list', 2026-12-25), on branch
`claude/cloud-lf-red-tests`. None of the thirteen points was already done at the start commit.

## Read this first

- Point 5 (test_ceiling's three Codex tests): no command is started in these tests. What gets long under
  pytest's tmp is a file path: the Codex rollout's temporary name while it is written, under the test's
  home, which lives under `tmp_path`. The mend follows that: Codex's home (`CODEX_HOME`) and the latched
  test's own folders go in a `short_dir`. Measured below.
- Point 1 (test_browser_sessions): forcing it showed that the sentence goes wrong only when midnight passes
  between the seed and the moment the test opens the page; a page opened before midnight keeps its day.
  The forced run below moves the wait before the page opens.
- Point 2: the unroute is mended once, in usage's `tests/conftest.py`, as an override of ui's
  `ui_contexts` fixture (as launcher's conftest does). That covers every usage test that gets a page or a
  context, the four named files and the rest of usage's browser files too. See Choices.
- Point 13: a person's click can be lost the same way (see point 13). The page is unchanged.

## What was built, file by file (one build commit; 12 files, all under packages/*/tests)

**packages/usage/tests**

1. `test_browser_sessions.py`: the module-scoped `shell` fixture seeds the shell in a fixed-offset zone where
   it is noon at the seed (`_zone_for_hour(SEED_HOUR)`, `SEED_HOUR = 12`) and sets `time.zone` in the
   shell's config to the same zone, so the page and the seed agree on today's date at any hour. The
   module docstring says so. The tests in ui's time arrangements (`times_shell`) and `cached` are
   unchanged. Every test of the file on `shell` stays true (the file passes whole, five times in a row).
2. `conftest.py`: a `ui_contexts` fixture that wraps ui's own. It unroutes each context it opened, and the
   context's open pages, with `behavior="ignoreErrors"` before ui closes them (`unroute_context`, the same
   steps as `launcher_page_kit.unroute_context`). No usage test can forget it.
3. `test_limit_commands.py`: `_SLEEPER` writes the pid to `<file>.part` and `os.replace`s it into place.
   `test_interrupt_ends_only_the_running_command` sends its interrupt from a thread once the pid file exists
   (bounded at 10 s) instead of after a fixed 0.5 s.
4. `test_stop.py`: `asked` takes `own_time` (keyword, default True). With `own_time=False` the guard's
   deadline is the time a test gives a process (`PROC_WAIT_S`), patched while the runner loads, as
   `_through_runner` does. In `test_a_git_with_no_answer_is_ended_within_the_checks_own_time` the first
   ask (`call_x`) and the last one (`call_z`) use it. The ask with the hung git (`call_y`) keeps the
   shipped 500 ms.
5. `test_ceiling.py`: a `short_place` fixture: a `short_dir("cg-")` with `CODEX_HOME` set inside it. The
   three Codex tests take it in place of `tmp_path` (the briefs' round folder, the latched test's notes,
   work folder and cwd).
6. `test_bench.py`: `LongSession.event` gives its event `env={**os.environ, **env}`. mark.py is unchanged.

**packages/moxi-dev/tests**

7. `test_temp.py`: `_WindowsFiles` takes an `on_refused` callback, called on each refusal after `_guard` is
   let go and before the refusal is raised. The test closes the sweeper's handle from the first refusal,
   in place of the 0.2 s timer.
8. `test_check.py`: `test_a_cut_pytest_run_keeps_and_prints_its_partial_failure_and_timings` first times a
   run of the same file that selects no test (`-k no_test_has_this_name`, exit 5), and takes the suite bound
   from it: `bound_after_start(start_s) = max(4, ceil(2 * start_s) + 1)` s. On a quiet machine that is the
   4 s it had before. The inner command is one constant, `PARTIAL_RUN`, shared by both runs.
9. `test_check.py`: `test_a_ui_change_with_generated_declarations_and_stamps_picks_ui_and_the_check` is
   skipped where the repository has no `.git`, with the reason "it lists the repository's files with git
   ls-files, and this copy of them has no .git". This is the one new skip.

**packages/sessions/tests**

10. `test_cloud_checkout.py`: `test_when_the_look_is_used_up_the_later_dirs_are_not_asked` gives its
    `Finder` a `clock` that reads `HANG_S` (2 s) for each folder the finder has asked whose git hangs (taken
    from `finder.asked`, not from `hung.txt`) and no time for the calls that answer. `GIT_WAIT_S` stays 2.0;
    each git call keeps its real bound.
11. `test_guard_grok_antigravity.py`: the runner test loads the guard through the runner's own loader
    (`runner._default_load`) and replaces the guard's `deadline_ms` with the runner's bound
    (`RUNNER_WAIT_MS = 3000`, `held_to`), passed as `load=`. The judge is the real one, and the line's
    words are the same.

**packages/memory/tests**

12. `test_ingest.py`: `test_an_uploaded_session_is_indexed_as_uploaded` replaces `start.spawn` and asserts
    that its own `run()` is not busy. `test_the_real_child_ingests_detached` keeps the real one.

**packages/statusline/tests**

13. `test_browser_page.py`: the render test waits for the preview line's text before it presses
    "Move Model up", and presses with `moxi_ui.testing.browser.press`, which also waits for the page to
    settle. `press` is imported with `pytest.importorskip`, as usage's browser files do.

No test was added and none was taken out. No claim changed, except as the points above say: the stop test's
first and last asks now run under a bound of `PROC_WAIT_S`, the upload test now also claims that its
`run()` is not busy, and the cut-run test's bound is now 4 s or more.

## Each point forced, then red and green

Each force was put in a copy of the test (a stand-in sleep, a held answer, a zone at midnight) and taken
out again. "old" is the start commit's test with the force. "mended" is the mended test with the same
force.

| # | How it was forced | old | mended |
|---|---|---|---|
| 1 | Machine zone `Etc/GMT+6` (`/etc/localtime` relinked), the module seeded at 23:59 local time. The test waits until local midnight has passed, then opens the page. Both tests ran side by side, each on its own worker. | `Locator expected to have text '3 sessions today, dearest first.'` / `Actual value: 0 sessions today, dearest first.` (seeded at 23:59:18, page opened at 00:00:00) | green, under the same seed and the same midnight |
| 2 | The two-models route handler waits 1.5 s (`page.wait_for_timeout`) between `fetch_read` and reading the answer, so the last read is still open when the test ends. | red in the NEXT test (`test_a_saved_price...`): `TargetClosedError: Browser.new_context: "Page.wait_for_timeout: Target page, context or browser has been closed" while running route callback. Consider awaiting page.unroute_all(behavior='ignoreErrors')` | green (both tests; the whole file 12/12 under the force) |
| 3a | `_SLEEPER` sleeps 0.5 s between opening the pid file and writing the number. | `ValueError: invalid literal for int() with base 10: ''` | green |
| 3b | `_SLEEPER` sleeps 1.0 s before it starts the grandchild. | `FileNotFoundError: ... grandchild.pid` | green |
| 4 | `sessions.records_since` sleeps 0.6 s during the first ask only (a slow first read). | `assert () == ('usage.stop',)` (the first ask broke on the 500 ms) | green |
| 5 | Can't be forced on Linux. Measured instead, with an audit hook on every path opened. | longest path 184 chars (`<tmp_path>/home/.codex/sessions/2026/10/30/.rollout-...jsonl.<hex>.tmp`, with a 62-char `tmp_path`) | the rollout at 145 chars, under the short dir. The longest path is then the ceiling's marker temp in the fence's state dir (148 chars), which this change doesn't touch. No command line is started in these tests, before or after. |
| 6 | A price snapshot (a copy of the shipped table, 865 KB) put in the account's own data folder, `~/.local/share/moxi/usage/models-snapshot.json`, which is where an event with `env` of the marks alone resolves (it has no HOME, so `Layout` takes the account's real home). It was removed afterwards. | `..._when_marked`: 8.95 ms a call against 1 ms. `..._after_a_large_tool_result`: 9.37 / 9.74 ms. | 0.43 ms and 0.93-1.47 ms. The rest is `records_since` alone, 0.7-1.2 ms in this sandbox. Unforced, five runs in a row under -n 2 passed. |
| 7 | `time.sleep(0.4)` before `held.release()`, so a 0.2 s timer closes the handle before the release first tries the file. | `assert 0 > 0` (refusals) | green |
| 8 | A conftest beside the inner test sleeps 3.8 s on import (a slow start). 3.5 s did not force it: the run still recorded its failure inside the 4 s. | `ValueError: not enough values to unpack (expected 1, got 0)` (no journal) | green (the bound came out at 11 s) |
| 9 | The tree from `git archive HEAD`, with no `.git`, run with the checkout's venv. | `StampError: git ls-files ...: fatal: not a git repository` | skipped, with the reason |
| 10 | The stand-in git sleeps 0.6 s on each call that answers (two such calls make 1.2 s). | `assert [... 'hang-1'] == [... 'hang-2']` (the second hanging folder never asked) | green |
| 11 | `readguard._antigravity_named` sleeps 0.7 s before it raises (a slow first judging). | "took longer than 500 ms" in place of the ValueError's line, all 5 parameters | green, 5/5 |
| 12 | Before its own `run()`, the test waits up to 3 s until another process holds memory's writer lock (read from `/proc/locks`, which takes no lock). | the upload's real detached walk was seen holding the lock: `IndexMissing: no index in ...` | no walk is started, nothing holds the lock, green |
| 13 | An init script holds the preview's answer until the page gets a pointerdown (bounded at 5 s), and the press is held 200 ms (`delay=200`). | `Locator expected to have text '1 setting changed'` / `Actual value: None`: the press was lost | green |

Point 1, more: the first forced run moved the wait in front of the "Today" press, after the page was opened.
The start commit's test then passed across a real midnight (seeded at 23:59:29, read at 00:00:01), because
a page opened before midnight keeps that day. The run that counts opens the page after midnight. In a real
run of the file that happens when midnight falls between the module's seed and this test, which comes
sixth in the file. An earlier try with a made-up zone file (an odd offset under a real zone's name) didn't count:
the browser formats in its own zone data, so the page and the server disagreed for another reason.

Point 13, a person's click: with the preview held until the press begins, a press held down for 200 ms is
lost, and "1 setting changed" never shows. Held answer alone with Playwright's instant click: passed. 200 ms
press alone with no held answer: passed. So a person whose press straddles a late preview (the line comes
in, stands above the lists, and pushes the rows down between their press and its release) loses that
click. I saw it only through Playwright in Chromium, with the answer held on purpose. The page is
unchanged.

## Five runs in a row under -n 2 (each changed test)

Every run passed. Each row: the tests run, and five results in a row (wall seconds per run).

| What ran (-n 2) | Tests | 5 runs |
|---|---|---|
| usage `test_limit_commands.py`: the two interrupt tests, and the one before them that shares `_SLEEPER` | 3 | 5/5 green (1-2 s) |
| usage `test_stop.py`: the hung-git test, and the hard-mark test that shares `asked` (2 params) | 3 | 5/5 green (2-3 s) |
| usage `test_ceiling.py`: the three Codex tests | 3 | 5/5 green (1-2 s) |
| usage `test_bench.py` (`-m slow`): the two timed warn-at tests | 2 | 5/5 green (4-5 s) |
| usage `test_browser_sessions.py`, whole file (`-m browser`) | 25 | 5/5 green (118-124 s) |
| usage `test_browser_price_form.py`, whole file | 12 | 5/5 green (34-39 s) |
| usage `test_browser_overview.py`, whole file | 31 | 5/5 green (114-119 s) |
| usage `test_browser_projects.py`, whole file | 12 | 5/5 green (49-54 s) |
| moxi-dev `test_temp.py`: the record-open-elsewhere test | 1 | 5/5 green (1-2 s) |
| moxi-dev `test_check.py`: the cut-run test and the stamps test | 2 | 5/5 green (6 s) |
| sessions `test_cloud_checkout.py`: the used-up look test | 1 | 5/5 green (4-5 s) |
| sessions `test_guard_grok_antigravity.py`: the runner test (5 params) | 5 | 5/5 green (1-2 s) |
| memory `test_ingest.py`: the upload test and the real detached child | 2 | 5/5 green (1-2 s) |
| statusline `test_browser_page.py`: the render test (`-m browser`) | 1 | 5/5 green (11-12 s) |

## Suites (once, in parts of a few files each, -n 4)

| Suite | Passed | Failed | Skipped | Wall |
|---|---|---|---|---|
| usage, the default selection (86 files in 15 parts) | 3135 | 0 | 3 | 92 s |
| usage, browser files (`-m browser`, 21 files in 7 parts, Chromium) | 225 | 0 | 0 | 570 s |
| moxi-dev, the default selection (52 files in 11 parts) | 2970 | 0 | 17 | 173 s |
| sessions, the default selection (113 files in 15 parts) | 3144 | 0 | 13 | 114 s |
| sessions, browser files (`-m browser`, 26 files in 7 parts, Chromium) | 412 | 0 | 24 | 703 s |
| memory `test_ingest.py` | 77 | 0 | 0 | 5 s |
| statusline `test_browser_page.py` (`-m browser`, Chromium) | 11 | 0 | 0 | 19 s |
| **Total** | **9974** | **0** | **57** | |

The default selection is each package's `addopts`, which leaves out its browser, slow, build and live tiers.
The browser files ran on their own, as above. moxi-dev has no browser files. The `slow` bench ran only for
its two changed timed tests.

Browser tests ran in Chromium only (the build installed here, given to the pinned Playwright through a folder
of symlinks named for the build it wants). Firefox is owed, for the changed browser files
(usage `test_browser_sessions.py`, `test_browser_price_form.py` and the files the conftest fixture covers,
statusline `test_browser_page.py`). Windows and macOS runs of the changed files are owed too.

## Failures and their causes

- `test_bench.py::test_the_warn_at_listener_takes_under_1_ms_a_call_after_a_large_tool_result` read
  1.47-1.63 ms against 1 ms in some single runs here, before and after the change: `records_since` alone
  takes 0.7-1.2 ms in this sandbox. It passed in all five runs under -n 2. It is a `timed` test, which
  `moxi-dev check` holds back for `moxi-dev timed` on a quiet machine. This is the sandbox, not the change.
- `test_bench.py::test_importing_a_hook_path_module_takes_under_its_budget[moxi_usage.listeners-10.0]`
  read 10.15 ms against 10 ms once during a forced run, and passed three times after. It's an import
  timing, untouched here. This is the sandbox.
- `moxi-dev check --only lint`: deptry's `_wmi` finding in `packages/moxi-dev/tests/test_kit.py` (known
  here, not this change). Nothing else.

## Checks

- `uv run --locked moxi-dev check --static`: exit 0 (tags, refs, names, ruff, release, pronouns,
  machine, times, reads and starts all pass).
- `uv run --locked moxi-dev check --only lint`: exit 1, only for the known `_wmi` finding above. Import
  rules (contracts) kept. No finding in the changed files.

## The scan

`timeout -s INT -k 30 600 uv run --locked moxi publishing scan --ci --rev HEAD --from 1afbf46ad78a2779ab75ac8dcc86e404dcb077c9 .`,
from the repo root, after both commits: exit 0, with no output. It was run on the build commit alone before
the report was written, also exit 0. I read the diff from the start commit myself too: no home path,
machine name, user name, token or key.

## Choices

- Point 2, where the unroute is mended (minor, forecloses nothing): in usage's `conftest.py`, as an
  override of `ui_contexts`, so every page and context a usage test gets is covered, not just the four
  named files' (`page` fixtures, the tests that call `ui_contexts` themselves, `ui_page`, and
  `ui_times.context`). It changes only the teardown, before ui closes the context. A test that unroutes
  itself, or holds a route open on purpose, is unaffected.
- Point 5 (minor): the cause found was a path, not a command line (see the top). The mend puts Codex's home
  and the latched test's folders in a short dir. The briefs' "round folder" text names the short dir too.
- Point 13 (minor): besides the wait for the preview's text, the press goes through the kit's `press`, which
  the text above pointed to. It also waits for the page to settle.
- Point 8 (minor): the empty run's environment is this process's (`check._base_env(os.environ)`), not the
  check's suite environment, which exists only inside the check. It starts and collects the same file.

## Deploy steps

None: tests only. No config, setting, store or migration.

## For the lead before the local checks

- Files changed (12, all under `packages/*/tests`): usage `conftest.py`, `test_bench.py`,
  `test_browser_sessions.py`, `test_ceiling.py`, `test_limit_commands.py`, `test_stop.py`; moxi-dev
  `test_check.py`, `test_temp.py`; sessions `test_cloud_checkout.py`, `test_guard_grok_antigravity.py`;
  memory `test_ingest.py`; statusline `test_browser_page.py`. The text guessed 14 files: price_form,
  overview and projects need no change of their own because the conftest fixture covers them.
- Owed elsewhere: these files on Windows and macOS, and the browser ones in Firefox.
