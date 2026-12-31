# B1 build: 3 small fixes of cache

Branch `claude/cloud-build-fxca1`, base `4db7792e7dbda5ace32c9393eccf83f7b7f78dd2`. One slice, the three fixes of small-fixes.md, taken in its order.

| fix | outcome | commit |
|---|---|---|
| cache-watcher-reads-each-session-at-its-own-time | made | `58bcd4afe` |
| cache-questions-links-test-loses-its-browser-on-macos-webkit | left out: the cause is outside the file the fix names | none |
| cache-chip-test-page-never-settles-on-mac-and-windows | made, test file only | `8f701ede7` |

## Slice B1: the small fixes

### cache-watcher-reads-each-session-at-its-own-time: made

Commit `58bcd4afe` (`cache: the watcher reads each session at the time of its read`). Files: `packages/cache/src/moxi_cache/watch.py` and `packages/cache/tests/test_watch.py`, the two the fix names.

What changed: `Watcher._observe`, `_observe_opencode` and `_observe_codex` no longer get the tick's `now`. Each one calls `self.now()` just before its `self.read(...)`, passes that time to the read and to `_took`, so the record's `read_at` is the read's own time. `seen_at`, `tick_at` and `listed_at` still use the tick's time. The module doc, step 2, now says this. The change follows the launcher's fix of the same fault (`dcbc84772`).

Tests added to `test_watch.py`:
- `test_a_slow_tick_reads_a_request_made_during_it_at_the_time_of_its_read`: the live list takes SKEW_LIMIT+25 s and the request is stamped 20 s past the skew limit after the tick began. The record reads warm with a clock, `read_at` is the read's time and `seen_at` is the tick's.
- `test_a_stamp_past_its_read_by_the_skew_limit_is_still_a_future_stamp`: a stamp still past the read by the skew limit stays `unknown`/`future-stamp`.
- `test_each_session_of_a_tick_is_read_at_its_own_time`: an OpenCode and a Codex session in one tick each get their own read time.

All three fail against the base code (checked by stashing watch.py: 3 failed) and pass with the fix.

Tests: cache's whole non-browser suite at -n 2 gave 1027 passed, 8 skipped. `moxi-dev check --only names packages/cache` exit 0. `ruff check` on both files: pass. These tests use a fake clock, with no wait on real time, so the five-repeat rule does not apply.

Not done: a CHANGELOG line. CONTRIBUTING asks for one, but the fix keeps to its two files and the launcher's precedent fix added none. This is noted as a decision below.

### cache-questions-links-test-loses-its-browser-on-macos-webkit: left out

The job log was readable here: run 52470110783, job 162319646369, browser-other (cache, macos-latest, webkit), 2026-12-29. In it, `test_both_links_land[24-hour]` fails inside `on_both` → `ui_times.context` → `ui_contexts.open_context` → `ui_browser.new_context`, in `packages/ui/src/moxi_ui/testing/__init__.py:807`. There, Playwright's `Connection.dispatch` gets a `__create__` of a `Debugger` object under a browser guid it no longer holds, and raises `KeyError: 'browser@…'` at `playwright/_impl/_connection.py:517`. The teardown then gets `TargetClosedError: Playwright connection closed`.

Before that test, the same worker logged "Future exception was never retrieved … TargetClosedError" and "Event loop is closed" from asyncio's subprocess transport. So the browser or its driver went away between tests, and the next context opened against a browser the client no longer tracked.

Nothing in `test_browser_questions.py` takes part in this. The failing calls are ui's test kit (`ui_browser`/`ui_contexts`/`_Driver`) and Playwright's client. A fix belongs in packages/ui's kit (another package), or comes from establishing why WebKit's driver dropped the browser, which needs macOS WebKit. Neither fits the fix's text and file, so it is left out. It goes back to wait:

    moxi rounds fix back moxi cache-questions-links-test-loses-its-browser-on-macos-webkit --reason "the KeyError is raised in Playwright's dispatch under ui's test kit (ui_contexts -> new_context) after the WebKit browser or its driver went away in an earlier test; nothing in test_browser_questions.py takes part; a fix is ui's kit or needs a macOS WebKit trace"

### cache-chip-test-page-never-settles-on-mac-and-windows: made (test only)

Commit `8f701ede7` (`cache: the chip test's clocked page lands where no other module reads`). File: `packages/cache/tests/test_browser_chip.py`, the one the fix names.

The read that stays out, found here:
- Both failures named in the fix (`test_every_band_case_shows_on_the_chip[same-clock]` on macOS WebKit, and `…on_the_server_clock[browser-10-min-ahead]` on Windows) go through `clocked()`. They fail in `place_chips` → `settled(page)` **before any chip is placed**. Every other chip test uses `ui_page` and has not been seen failing.
- `clocked()` signed in with `shell.sign_in(...)`, which leaves the page on `/m/ui/`, Home. Every other chip test's page is the kit's `LANDING_PATH` (`/m/ui/blank`), which "places no module's component, so it starts no page server".
- I added a short in-place probe (removed before the commit). It logged every request and every change of the `data-reading` mark for a clocked page here in Chromium. Before `settled` returned, Home sent about 50 reads that count toward the mark, to the page servers of launcher, rounds, comms, turns, usage, projects and sessions, each started on its first read. The mark climbed to 49 and fell back to none only after about 2.9 s, even here. There was **no read of cache** at that point.
- So the read held past 20 s is one of Home's reads of another module's page server, on a slow runner. It is not cache's chip and not the page's countdown. `ReadingCount.begin` holds the mark until the fetch answers, and `api()` has no time bound. Which module's server it was on that macOS run can't be told: the job's trace artifact (`ui-traces-cache-macos-latest-webkit`) is on a blob host this sandbox's network refuses.

The mend: `clocked()` now opens a signed-in context with `open_landing=False`, fixes its clock, then opens `LANDING_PATH` and waits for ui's panel. The clock is still fixed before the document loads, and the page is the same one every other chip test uses. No bound was changed.

Test added: `test_a_clocked_page_reads_no_other_modules_page` records every URL a clocked page asks for, through placing a chip, and asserts that only ui's and cache's are among them. Against the old `clocked()` it fails: it lists `/m/comms/…`, `/m/launcher/…` and so on. With the fix it passes.

Tests:
- Chromium: `test_browser_chip.py` 21 passed, and 5 repeats at -n 2 were 21 passed each, about 42–43 s per run.
- Cache's whole browser suite in Chromium at -n 2: 87 passed in 299 s.
- `ruff check`: pass. `moxi-dev check --only names packages/cache`: exit 0.

What the next slice must know: none follows. If Home's reads also go slow elsewhere, `test_browser_questions.py` walks Home-free pages through `open_page` and so is not touched by this.

## Hand-in checks

- Cache unit suite: 1027 passed, 8 skipped, after fix 1. Fix 3 touched no unit test.
- Cache browser suite, Chromium: 87 passed.
- `uv run --locked moxi-dev check --static`: exit 0. The line was `commit 8f701ede717b | packages: none | … tags pass | refs pass | names pass | ruff pass | release pass | pronouns pass | machine pass | times pass | reads pass | starts pass | … exit 0`, total 355.9 s. "packages: none" is against local `main`, which in this clone is GitHub's old main, not the base.
- `uv run --locked moxi-dev check --only lint packages/cache`: import contracts 3 kept and 0 broken, deptry clean, exit 0.
- No red test was seen, at the base or at the tip.

## Decisions

- **No CHANGELOG line for the watcher fix**, weight minor. CONTRIBUTING asks for one with every change to a package. The lead note says to keep to the fix's named files, and the launcher's precedent fix of the same fault added none. It forecloses nothing: the lead can add a line under cache's `## Unreleased`, for example "The watcher reads each session's clock at the time of that read, so a request made during a slow tick is not read as stamped in the future."
- **The questions fix is left out, not mended in ui's kit**, weight moderate. The fault is in another package (ui's test kit, or Playwright with WebKit). It forecloses nothing.
- **The chip fix opens the landing itself** with `page.goto(LANDING_PATH)` and a wait for ui's panel, not through the kit's private `_open_settled`. So it lacks that helper's Windows-only reload on `NO_BUFFER_SPACE`. This is the same as the old `sign_in` path, which had its own first-load retry, so weight is minor. Windows will show whether it matters, and it forecloses nothing.
- No switch was added. There is no deploy step.

## The cloud session

- **The notes copy:** at `/home/user/moxi-notes`, 837M with 39,815 files. It was already cloned when the session started, so its clone time can't be told.
  - Read: `notes/designs/fixes-cache-1/cloud-prompt-b1.md`, `brief-b1-build-1.md`, `base-b1-1.md`, `small-fixes.md`, `lead-notes.md`, `round-note.md`, `slices-b1.txt`, and the first 50 lines of `queue-fxca1-vb1.md`.
  - Listed but not read (not needed): `notes/designs/keep-warm-false-future-stamp/lead-notes.md`, named by fix 1's `see:`, and the old list `notes/small-fixes.md`, named by fix 3.
  - Not in the copy: the comms messages `comms:4611686018427469428` (fix 2) and `comms:4611686018427476613` (fix 3). I could go on without them, from the fixes' text and the GitHub job logs.
  - The round has no frozen design: a fix-flow round's scope is small-fixes.md.
- **The base:** `git fetch origin refs/heads/ci/main` worked, but its tip was `f621d79`, which does not contain `4db7792`. `git fetch origin 4db7792e7dbda5ace32c9393eccf83f7b7f78dd2` then brought the commit, and the branch starts at it.
- **What this session could not do** that a builder on the lead's computer does:
  - the rounds commands (claim, next, check, merge-target, finish, switch, fix back);
  - Windows (mini-2) and macOS (mac-1) runs;
  - Firefox and WebKit runs;
  - the render set;
  - the commit skill and `moxi repo rules` with its Commit-Check trailer: I committed in the repo's plain style with `[skip ci]` instead;
  - the commit and module-shaping skills: from CONTRIBUTING.md I took the naming rules (`at`/`now` for times, keyword-only bools), the comment rules (the module doc updated with the change) and the CHANGELOG rule, which I chose not to apply (see Decisions);
  - reading the CI trace artifacts: their blob host is refused by the network policy.
- **Installed or worked around:**
  - uv `native-tls`, a `checker` user, uv copied to /usr/local/bin, the CA bundle and tini: about 1 min.
  - Chromium symlinked as Playwright revision 1248 to the preinstalled 1243: under 1 min.
  - The harness moved two long foreground commands to the background; I waited on their output, a few minutes.
- **Times (UTC):** first command 16:02:09. Last push: the report commit, about 16:38. Test and check runs took about 20 of the 36 minutes: the unit suite 0.5, chip runs 5, the browser suite 5, `--static` 6, names and lint about 3.
- **Tokens,** taken at 16:36:27 UTC from `/root/.claude/projects/-home-user/b6107c4a-5ddc-5e16-b8db-9bd63cb9fa04.jsonl`, once per message id:
  - input_tokens: 152
  - cache_read_input_tokens: 9,589,396
  - cache_creation_input_tokens: 143,656
  - output_tokens: 29,051
  - requests: 81

## Hand-in

state: done
left: cache-questions-links-test-loses-its-browser-on-macos-webkit is not made; it goes back with `moxi rounds fix back moxi cache-questions-links-test-loses-its-browser-on-macos-webkit --reason "the KeyError is raised in Playwright's dispatch under ui's test kit after the WebKit browser or its driver went away; nothing in test_browser_questions.py takes part"`
left: fix 3's proof on macOS WebKit: `uv run --locked python -m pytest packages/cache/tests/test_browser_chip.py -m browser --ui-browser webkit -n 2` on mac-1, five times
left: fix 3's proof on Windows: `uv run --locked python -m pytest packages/cache/tests/test_browser_chip.py -m browser -n 2` on mini-2, five times
owed:
- Windows unit run of the changed watcher test: `uv run --locked python -m pytest packages/cache/tests/test_watch.py -n 2` on mini-2
- macOS unit run of the changed watcher test: `uv run --locked python -m pytest packages/cache/tests/test_watch.py -n 2` on mac-1
- Firefox run of the chip file: `uv run --locked python -m pytest packages/cache/tests/test_browser_chip.py -m browser --ui-browser firefox -n 2`
- WebKit run of the chip file: `uv run --locked python -m pytest packages/cache/tests/test_browser_chip.py -m browser --ui-browser webkit -n 2`
- the render step at the tip: `moxi rounds render` for the round (not run here)
- the scoped check: `moxi rounds check moxi/fixes-cache-1 B1 --wait`

Two fixes are made and pushed, each with a test that fails without it. Fix 2 is left out with what its CI log shows. The changed test files for the lead's Windows and macOS runs are `packages/cache/tests/test_watch.py` and `packages/cache/tests/test_browser_chip.py`. The builder does not run finish; the lead queues it.
