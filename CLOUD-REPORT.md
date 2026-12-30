# B3 build report: the phone's offline page (cloud session)

All three of the stage's slices are built, tested and pushed on `claude/cloud-build-upp-b3`.
The base is `8052e40bfee0de38a6d0c8ec77bbf6119fa6d0c1`. This build had no commits on it
before this session. One package changes: ui.

Every run below was on the cloud sandbox: Linux, 4 cores, Chromium from `/opt/pw-browsers`
(revision 1243, symlinked as 1248), Python 3.12 and Node 22. Tests ran as the user `checker`
under `tini` and `timeout`.

## S1: the offline page's frame, words and times

Commit `54a2c0ada`, "ui: put the phone's offline page in the gate pages' frame, with its
words and times".

What it built:
- `web/src/offline.ts`: the page calls B2's `frame(main, "Offline")` from
  `gateway-page.ts`, which gives the top line (`Moxi` as text, `Offline` dim), the title
  `Offline - Moxi` and the emptied column. It does not make a second copy of that code. It
  then draws its lines with `show` in a `say-box`, `Try again` (`button.go`, which reloads),
  and the dim line `Tries again every 30 seconds while this page is open.` in `.after`, as
  the drawing words it. The 30 s retry is unchanged (`RETRY_MS`).
- `web/src/gateway-model.ts`: `offlineLines(reach, host, last, times)` returns the lines
  of 4.3's table:
  - `away`: heavy `Can't reach the computer.`, then plain `<host> may be asleep or off, or
    the connection to it may be off on this phone or on the computer.`
  - `down`: heavy `The computer answered, but Moxi didn't.`, then plain `Moxi isn't running
    on <host>, or its phone access is off.`
  - When the time is known, a dim `Moxi last answered <times.near(…, {sayToday, words})>.`
    line follows, for example `today 18:52` or `yesterday 18:52`, in the zone and clock the
    worker keeps.

  `<host>` is the whole host. `bandText` is now those lines joined into one, so
  `#moxi-band` on a signed-in page says the same in one line. No provider is named.
- `web/offline.html`: no `h1`, and the title `Offline - Moxi`.
- `web/src/gateway-page.ts`: the `h1` rule and the button-row rules are gone, because no
  page uses them now. The header comment names the offline page too.
- README (gateway section) and CHANGELOG.
- Built: `build-stamp.txt`, `client.js`, `offline.html`, `offline.js`, `pair.js`,
  `signin.js` and `sw.js`, by `npm run build`.

Tests:
- `tests/test_browser_gate_pages.py`, new, full and small install:
  - `test_the_offline_page_says_its_case_and_yesterday_for_a_last_answer_a_day_back`
    (away and down, at 360 and 400 px). The page is the gateway's own `/offline` with its
    own headers and policy, and its root is marked as the worker marks it, with UTC,
    24-hour and a last answer one day back. The test checks the heavy and plain lines,
    `Moxi last answered yesterday HH:MM.`, the retry line, one button in the accent, no
    `Tailscale`, the frame (title, top line, no `h1`, the column) and no console or policy
    error.
  - `test_the_offline_page_with_no_last_answer_leaves_its_line_out_and_try_again_loads_it_again`.
- `tests/test_browser_gateway.py`:
  - `test_the_band_of_a_signed_in_page_says_the_offline_pages_words_in_one_line` (new). It
    pairs, stops the shell, and checks that the band says the down lines with `Moxi last
    answered today|yesterday <a time since the start>.` on one line, in the shell's zone
    and clock.
  - `test_the_offline_page_for_a_stopped_shell_the_off_answer_and_no_answer` now reads
    the new sentences (`DOWN`), the day word and the time. It covers a stopped shell, the
    off gateway and nothing answering, through the real worker.
  - The planted-cache test reads the new title.
- `tests/test_browser_settings.py`: the zone and clock test reads the new down sentence
  and `Moxi last answered today|yesterday <time>.`
- `web/test/gateway.test.mjs`: every line of `offlineLines`, `yesterday` for a day back, no
  provider for a tailnet host, and the band's one line. `web/test/worker.test.mjs` reads
  the new words.

Runs: the new tests ran first, 17 passed. Then `test_browser_gate_pages.py` and
`test_browser_gateway.py` together gave 102 passed and 2 skipped (the socket tests, as at
base). The settings zone and clock test gave 2 passed. `test_web.py`, `test_gateway_pwa.py`,
`test_gateway_pages.py` and `test_gateway_phone.py` gave 43 passed. The node tests gave 43
passed. `npm run check` matched. `moxi-dev check --only names packages/ui` exited 0, and
ruff was clean.

For the next slice: the worker's page came from the source `web/offline.html` and was
copied into the built files, not generated.

## S2: the theme colours

Commit `a529826ad`, "ui: give the phone's offline page the gate pages' theme colour per
scheme".

What it built:
- `web/offline.html` now holds the `<!-- theme-color -->` line. `gen.mjs` adds it to
  `GATE_PAGES`, so the build writes it with one `theme-color` meta per scheme from the
  default theme's `bg`, as B2 does for the other two pages. `worker()` builds the page it
  puts into `sw.js` the same way, so the page the worker shows has the metas too.
  `build.json` no longer copies it.
- The gateway's `document()` was already done in B2 (`document.theme_metas`, used by
  `router.py`), with one meta per scheme or one without `media` when the mode is forced.
  It is used as it is and not made twice. Its test,
  `test_the_gateways_document_carries_the_theme_colour_of_the_theme_it_is_rendered_in`,
  passes unchanged.
- README and CHANGELOG lines.

Tests:
- `tests/test_browser_gate_pages.py`: `NAMES` now includes `/offline`, so
  `test_each_gate_page_has_the_top_line_its_plain_name_one_column_and_a_theme_colour_per_scheme`
  checks the offline page's two metas and its light background too, at 360 and 400 px, on
  both installs. The gateway sends a navigation to `/offline` to sign-in, so the test
  opens it as the worker shows it.
- `tests/test_gateway_pages.py`: the built `offline.html` is titled `Offline - Moxi`, has
  no `h1`, carries both metas and loads only `/offline.js`.
- `web/test/passkey.test.mjs`: `GATE_PAGES` holds the three pages, and each gets its metas.
- `web/test/worker.test.mjs`: the worker's page is the built one, with two metas.

Runs: the first full run of the gate pages and gateway files gave 4 failures, all in the
theme test, because `/offline` was opened by navigation and the gateway sends that to
sign-in. After the fix, that test and the offline tests gave 14 passed. The other 98 had
passed in the same run. The non-browser files gave 43 passed and the node tests 43 passed.
`npm run check` matched, and names and ruff were clean.

## S3: the error colour out

Commit `cd75e8cd4`, "ui: take the error colour out of the phone's gate pages".

What it built:
- `web/src/gateway-page.ts`: the `.problem` rule, the sheet's last use of the error
  colour, is gone, and so is `error` from its `Colour` names. tsc now refuses
  `colour("error")` there.
- README and CHANGELOG.
- Built: `build-stamp.txt`, `offline.js`, `pair.js`, `signin.js` and `sw.js`.

Tests: `web/test/passkey.test.mjs` no longer expects the error colour in the sheet and
checks that no `.problem` rule is left. It can't check the error colour's value, because
in the default theme that value is the text colour.

Runs: `test_browser_gate_pages.py`, `test_browser_gateway.py` and `test_browser_borders.py`
gave 120 passed and 2 skipped. The non-browser gateway files gave 32 passed, the node tests
14 passed, names exited 0, and `npm run check` matched.

## Whole suites and checks before hand-in (at `cd75e8cd4`)

- ui without browser tests (`-n 2`): 2302 passed, 15 skipped (196 s).
- ui browser tests in Chromium, in parts, at `-n 2`:
  - borders, box, confirm, fetch_read, harness: 44 passed
  - home, home_facts, kinds, kit, meter: 107 passed
  - modules, panels, pins, place, popover: 162 passed
  - push, rail, reading, row: 63 passed
  - settings, settings_timed: 79 passed
  - shell, shots, squat, tabs, toggle: 67 passed, 7 skipped
  - testing, testing_first_load: 68 passed
  - gate_pages and gateway: 102 passed, 2 skipped (in S3's run with borders)
- Five repeats at `-n 2` of the tests I added or changed that wait on a process or the
  network (`-k "offline or band"` over the gate pages and gateway files): 17 passed each
  time.
- `moxi-dev check --static`: exit 0. Tags, refs, names, ruff, release, pronouns, machine,
  times, reads and starts all passed.
- `moxi-dev check --only lint packages/ui`: exit 0, with 2 contracts kept and no deptry
  issue.
- Red at base: none. My first baseline run of the gate pages and gateway files gave 87
  passed, 2 skipped and 3 failed. I rebuilt the web files with S1's words while that run
  was going, and all three failures show the new words. B2's report has these files green
  at its tip.

## Decisions the design left open

1. **`Try again` is in the accent.** The drawing marks it plain (notes.md row 24). The
   design's frame says the one button a page exists for is in the accent, and the design
   wins where the two differ. It is the page's only button, as it was before. Weight: minor.
   Forecloses nothing: it is one class.
2. **The retry line uses the drawing's words**, "Tries again every 30 seconds while this
   page is open.", in place of the built "This page tries again every 30 seconds while it's
   open." Weight: minor.
3. **`Moxi last answered …` is dim**, under the plain sentence, and ends with a full stop
   so that the band's one line reads as sentences. Weight: minor.
4. **`offlineLines` lives in `gateway-model.ts`** beside `Reach` and `bandText`, and takes
   its `Line` helpers from `gate-model.ts`. The band's text is those lines joined, so the
   page and the band can't drift apart. Weight: minor.
5. **The `h1` and button-row rules left the sheet in S1**, because nothing used them once
   the offline page was framed. Weight: minor.
6. **The offline browser tests mark the gateway's own `/offline` in the page's route**,
   with its real headers. They do not seed the worker, because a worker that is running
   answers from its own memory and not from a seeded cache. The real worker path is still
   covered by the stopped-shell test in `test_browser_gateway.py` and the zone and clock
   test in `test_browser_settings.py`. Weight: minor.
7. **File count.** 22 files changed, 7 of them built, so 15 by hand. The design estimated
   16 with 7 built. The extra files are `test_browser_settings.py`, `test_gateway_pages.py`,
   the node tests and `build.json`. Weight: notable only for the cap's accounting.
8. **No `render`-marked shot of the offline page.** B2's reason holds: `ui_render` takes no
   gateway page reached through the phone bridge. Each screen instead runs `check_clipped`
   at 360 and 400 px. Weight: medium for the picture set.
9. **The manifest's one light `theme_color`** is untouched, as no slice names it.

No question for the operator. No switch was added, and there is no deploy step.

## The cloud session

- The notes copy was at `/home/user/moxi-notes`, beside `/home/user/moxi`: 757M and 36,456
  files outside `.git`. I can't tell how long its clone took, because it was already there
  at my first command.
- Files of it I read:
  - In `notes/designs/ui-page-phone/`, whole: `cloud-prompt-b3.md`, `brief-b3-build-1.md`,
    `note-b3.md`, `note-b2.md` and `b2-build.md`.
  - `design.md`: the head and §1, §4's opening, §4.3, §7 and its data block.
  - `design-records.md`: the gate pages' code facts, the readings and the v0.3 table.
  - `lead-notes.md`: its B3 lines, by grep.
  - `drawing-gate-pages/notes.md`: the offline rows and build facts.
- Not read: `base-b3-1.md`. The brief names it as its base, but the cloud prompt overrides
  its standing rules here, and the brief repeats them. No file I was sent to was missing.
  The pictures `final-offline-away` and `final-offline-down`, which notes.md names, are not
  in the copy. That is expected, and the notes' rows give their words.
- What this session could not do that a builder on the lead's computer does:
  - the rounds commands (claim, next, check, merge-target, finish, switch), since there is
    no round store here;
  - Windows (mini-2) and macOS (mac-1) runs;
  - Firefox and WebKit runs, a render set, and a look at rendered pictures;
  - the commit step's `moxi repo rules` and Commit-Check trailer: the commits have no
    trailers and end with `[skip ci]`;
  - the module-shaping skill, which is not here. I read CONTRIBUTING.md's rules as the
    brief relays them. The stage adds no public Python surface. `offlineLines` is a new
    export of a web model module, and `bandText` keeps its signature.
- What I installed or worked around:
  - uv's native-TLS config, the `checker` user, uv and the CA bundle copied, and tini from
    apt: about 1 minute.
  - `npm ci` and `uv sync`: about 1 minute.
  - Playwright wants revision 1248 and the sandbox has 1243. I symlinked both Chromium
    folders under `/home/checker/.cache/ms-playwright`: under a minute.
  - Foreground commands here end at about 2 minutes, so every longer run went detached
    with a log. That cost nothing beyond the waiting.
  - `Route.fetch` can't pass the bridge's self-signed TLS, so the offline tests read the
    gateway's page in the page itself: about 5 minutes.
- Times (UTC): first command 07:17:00. The last code push was at about 07:46, and this
  report's push follows at about 08:15. Test and check runs took about 40 of the roughly
  58 minutes of wall time: the hand-in script alone ran from 07:46 to 08:10, and the
  testing files until 08:13.
- My token count, taken at 08:13:32 UTC from
  `/root/.claude/projects/-home-user/2ccc7d0b-6767-5d1f-9cc9-0c2836b31f0a.jsonl`, counting
  each message id once:

  | count | value |
  |---|---|
  | input_tokens | 199 |
  | cache_read_input_tokens | 13,811,499 |
  | cache_creation_input_tokens | 150,185 |
  | output_tokens | 38,813 |
  | requests | 105 |

## Hand-in

state: done
left: a render-marked shot of the offline page for the picture set: `ui_render` takes no gateway page reached through the phone bridge (as in B2)
owed: Windows run (mini-2): `uv run --locked python -m pytest packages/ui -n 2`, then `uv run --locked python -m pytest packages/ui/tests/test_browser_gate_pages.py packages/ui/tests/test_browser_gateway.py packages/ui/tests/test_browser_settings.py packages/ui/tests/test_browser_borders.py -m browser -n 2`
owed: macOS run (mac-1): the same two commands
owed: Firefox: `uv run --locked python -m pytest packages/ui/tests/test_browser_gate_pages.py packages/ui/tests/test_browser_gateway.py packages/ui/tests/test_browser_settings.py -m browser --ui-browser firefox -n 2`
owed: WebKit: the same with `--ui-browser webkit`
owed: the render set at the tip, and the build verification's comparison of `final-offline-away` and `final-offline-down` in both themes
owed: the scoped check, `moxi rounds check moxi/ui-page-phone B3 --wait`, queued by the lead

All three slices are committed and pushed: S1 `54a2c0ada`, S2 `a529826ad` and S3
`cd75e8cd4`. Nothing is left uncommitted. The changed test files, for the owed runs, are:
- `tests/test_browser_gate_pages.py`
- `tests/test_browser_gateway.py`
- `tests/test_browser_settings.py`
- `tests/test_gateway_pages.py`
- `web/test/gateway.test.mjs`
- `web/test/passkey.test.mjs`
- `web/test/worker.test.mjs`

The brief has the builder finish, but a builder here hands in, and the lead queues the
finish.
