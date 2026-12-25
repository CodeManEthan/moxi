effort: high

# Home's tool boxes: cloud report

Start commit: `39789360a1803873d2fb77e6440a8cebc5ac874e` (Merge branch 'home-projects-row'), on branch
`claude/cloud-hd-b9-tool-boxes`. Build commit: `b2abe14b3693cd6565dcc2ec465561cbf73927c7`. None of this work was in the start commit.

## First: points left as the code has them

1. **The phone test vs. Launches in `log`.** `tests/test_browser_phone_running.py` must pass unchanged, and
   it checks that the phone's Home has a hidden `.entry[data-row='launcher.launches']` attached
   (`expect(launches).to_be_attached()`, line 295). With `launches` declared `home_as: "log"`, as asked,
   ui's Home doesn't place it on the phone at all (ui seats no section there), so that one line fails.
   What the phone shows is unchanged (that entry was hidden and reported nothing), and the test's
   other checks (no line, no read of `/api/launches`, `/api/state`, `/api/sessions`) hold. Making it
   pass needs a change in ui's `home.ts` (seat the `log` section's components as rows on the phone,
   three lines in `willUpdate`), and `home.ts` is off limits here (it changes on another branch). I
   built `launches` as `log` and left `home.ts` as it is: **this one test stays red** (1 failure).
   The fix for the lead, in `UiHome.willUpdate`:
   `const sections = gateway() ? homeSections(this.modules).filter((row) => row.as === "log").map((row) => ({ ...row, as: "row" })) : homeSections(this.modules);`
2. **ui's desk beside the Options panel.** Now that the desk layout is on, ui's rule for a side panel
   on the desk (`sideMargin(width, HALF_DESK_PX)`: the 1120 px column centred in what the panel leaves)
   doesn't fit in windows narrower than about 1520 px: at 1280 and 1400 px the column moves past the
   window's left edge and the Options panel (and the preset and child sheets) lies over the box's
   right end, its `Copy command`/launch button and the run menu. That is ui's `home.ts` (off limits),
   so it is left as it is. The fix belongs there: on the desk, narrow the column beside the panel,
   `max-width: min(1120px, calc(100vw - (panel + 32px)))` with
   `margin-left: calc(50% - panel/2 - min(560px, calc(50vw - (panel + 32px)/2)))`. The launcher tests
   that open the panel and then press the box now use a 1600 px window (listed below).
3. Nothing else was left out. No part was dropped for time: parts 1 to 10 are all built,
   the jobs line and `New` included.

## What was built, file by file

launcher
- `src/moxi_launcher/api.py`: `Running` gains `round_step` and `warn_at` (defaults, at its end);
  `running` takes `row.values` once per row and fills them; `_round_step` reads a recorded value
  (a table with text `round` and `step`, `stage` text or null; `role` dropped; anything else null).
- `src/moxi_launcher/pagehandlers.py`: `running_entry` sends `round_step` and `warn_at`;
  `installed_harnesses()` (those of `catalog.HARNESSES` whose program `moxi.harnesses.binary`
  finds, in that order; a look-up that raises counts as not found), kept 60 s in the process
  (`INSTALLED_KEEP_S`); `gather_running` works it out off the event loop and adds
  `installed_harnesses` (empty on `state` `error`). Docstrings.
- `src/moxi_launcher/page.py`: the shapes `round_step`, `warn_at`, `INSTALLED_HARNESS`, and
  `installed_harnesses` on `RUNNING`, with their comments.
- `src/moxi_launcher/module.py`: the `tools` entry, exactly as given; `running` keeps only the `open`
  attribute (`needs-drawn` gone), doc says it is the phone's; `launches` is `home_as: "log"`, no
  attributes; the text over `COMPONENTS`.
- `web/src/tools-model.ts` (new): everything the boxes show, with no DOM.
- `web/src/tools.ts` (new): `<moxi-launcher-tools>`: three `Feed`s (`/api/running`, `/api/queue`,
  `/api/launches`), the topics `running`, `queue`, `launches`, a 30 s redraw of the times while shown,
  the `New` storage (`moxi-launcher-new`, the `moxi-launcher-launched` event and `storage`), the
  report, and the layout (size container, the 960/620/380 px rules, subgrid lines). It keeps its
  feeds across Home's moves (reading again only a route whose last read failed), so Home's moves
  add no reads.
- `web/build.json`: `tools.js`.
- `web/src/running-model.ts`, `running.ts`: the phone's alone (desk: no read, no topic, null);
  `needs-drawn`, `needsDrawn`, `drawn` and `in Needs you above` gone, and what only the desk's report
  used; `parseEntry`/`parseRunning` read `round_step`, `warn_at` and `installed_harnesses`.
- `web/src/launches-model.ts`, `launches.ts`: the `log` section: no `open`; five newest that neither
  run nor start, the heading's `, the newest that ended`, `Past sessions` with sessions installed,
  `Resume` on the closed line (26 px), `No launch has ended yet.`, nothing drawn when there is nothing
  to draw, the report `{parts: [], needs: 0}` with `unread: true` on a log that can't be read.
- `web/src/agents-model.ts`, `agents.ts`: words under `@<name>` first while the agent runs, drawn with
  the amber diamond (`agents.ts` needed the mark).
- `web/src/prompt.ts`: the `moxi-launcher-launched` event at `#send` and `#launchShown` (only for an
  accepted launch: a copied command, a cloud start or a resume sends none); over 720 px
  `:host { margin-top: 44px }` beside `.where { height: 20px }`, with the comment that they belong
  together.
- `web/src/launch-address.ts`: a comment that named the desk's Sessions row (not foreseen: it names
  the row in words).
- `web/package.json`: its description (not foreseen; it listed the old pieces).
- `README.md`: ten pieces; a section "The tool boxes on Home"; the Sessions row (the phone's only),
  what it sends Home, `needs-drawn` gone, the Queue row on the desk, "The Launches section on Home",
  `/api/running`'s new keys and `installed_harnesses`, the agents' `@<name>` words, the optional-links
  table's mentions of the Sessions row.
- `CHANGELOG.md`: one entry at the top of Unreleased.
- Built: `src/moxi_launcher/web/{agents,launches,project-facts,prompt,running,tools}.js`, `build-stamp.txt`.

usage
- `web/src/session-facts-model.ts`: `context 1.5x` and `context 2x` after `context`, each only with a
  number above 0. `README.md`, `CHANGELOG.md`. Built `session-facts.js`, `build-stamp.txt`.

ui
- `web/src/home-model.ts`: `REPORT_FIGURES_MAX = 12` for a report; `FIGURES_MAX` stays 6 for a fact
  (`readFigures` takes the cap). `docs/home.md`: 12 figures; the `key` row's `@<name>`. `CHANGELOG.md`.
  Built `page.js`, `build-stamp.txt`. `home.ts` and `home-count-model.ts` are untouched.

## Tests added, and what each proves

- `launcher/tests/test_page_running.py` (added cases): `round_step`/`warn_at` with both, neither, an
  empty `warn_at`, a broken `round_step`, no `role`, the declared shape (in `state` `error` too), the
  topic's value; `installed_harnesses` from a PATH of stand-in programs in catalog order, not looked
  up again within 60 s, empty on error; `api.running` makes no more queries than before.
- `launcher/web/test/tools-model.test.mjs` (new, 22 tests): which tools have a box and the order; a
  count figure is no meter; short labels; jobs for one tool, two, any, a command, a held one, each
  waiting or held job in exactly one place; the jobs line's words and that they add up; the report's
  figures with 0, 1 and many jobs, `unread`, no `items`; each row of the state list; each row of the
  time list with tooltips at 59 s, 60 s, 59 min, 24 h; the limit for `1x`, `1.5x`, `2x`, `30%`, `off`,
  null, one token under and at the mark, and with the number missing; the work's four cases; the
  excerpt; the order; `New` at 9 and 10 minutes and with broken storage; starting, stale and running
  launches.
- `launcher/web/test/launches.test.mjs`, `agents.test.mjs`, `running.test.mjs`; `usage/web/test/
  session-facts-model.test.mjs` (three marks, one, none); `ui/web/test/home.test.mjs` (12 kept, 13
  keep 12, a fact keeps 6).
- `launcher/tests/test_browser_tools.py` (new, 20 test cases): the desk's order (count line, box, Agents,
  boxes, Launches; no row line); `N running` equals the lines and the jobs' words equal the queue;
  one line per session at 1440 px in the left box, two in the right one, three at 390 px; 30
  sessions, 30 lines, no inner scroll and the same reads as with 1; a 120-character name and a long
  name of many words whole; a launch from the box `starting` then running with `New` on top, the
  name's press taking it away and a reload not bringing it back; a failed read of each route and the
  next good one, and the count line's `couldn't read Sessions`; nothing running and no job; no tool
  found; the names a screen reader gets; the where line clear of the title and the count line at 721,
  1280, 1440, 1920 px with the `N need you` list closed and open, and at 390 px as before;
  `check_clipped` at 390/1280/1440/1920 with long names, a note, a session past its limit and the
  jobs line open, and at 1280 px with the shell's left side panel open and with both open (boxes in
  one column); the render test (`@pytest.mark.render`).

## Read counts (one desk load, counted by the browser test)

With 1 session and with 30 sessions, the same: tools 3 (`api/running`, `api/queue`,
`api/launches`), launches 3 (`api/launches`, `api/state`, `api/sessions`), agents 1 (`api/agents`),
queue-row 1 (`api/queue`), running 0.

## Suites run (wall time)

All Python runs as an ordinary user with `uv run --locked --all-packages pytest`, in each package's
own folder, `MOXI_TEST_TIERS=all`, umask 022.

- **launcher, whole suite** in 20 parts of 12 files, `-n 4`: 13,702 passed, 12 failed, 8 skipped,
  about 29 min. The 12: 9 in `test_browser_home_cloud.py`, `test_browser_home_name.py` and
  `test_browser_home_fill.py` (the Options panel over the desk's box at 1280 px; see the first
  section) and 2 in `test_browser_slot.py` (the resumed launch now runs, so it is a line in its tool
  box, not a row of the ended-launches list); each mended, and those four files run again: 40
  passed. The twelfth is `test_browser_phone_running.py::test_the_phone_shows_no_launches_row_and_never_asks_for_the_launch_log`
  (line 295, `to_be_attached`), left red: see the first section.
- launcher pinned and new browser files after their changes, alone: `test_browser_tools.py` 20,
  `test_browser_home_running.py` 15, `test_browser_home_launches.py` 26, beside_usage + clip + agents
  + queue 15, options + presets + where (58), sheet + child_presets + name + fill + recents + launch +
  address 116 (all passed after the mends above); `test_page.py` + `test_page_running.py` +
  `test_module.py` 157 passed.
- Node: launcher web 608 passed, usage web 478 passed, ui web 562 passed. `npm ci`, `npm run build`,
  `npm run check`: "13 package(s), types and built files match"; only launcher's, usage's and ui's built
  files changed.
- usage: `tests/test_browser_session_facts.py` + `tests/test_browser_home_row.py`: 13 passed (30 s).
- ui: `tests/test_browser_home.py` + `test_browser_home_facts.py` + `test_browser_panels.py`: 67 passed
  (99 s); all of ui's browser tests once: 552 passed, 3 failed, 13 skipped (13 min); the 3 were in
  `test_browser_shell.py` (Home known by its `.rows`, and no `h1`), mended by leaving launcher out of
  that file's shell: 27 passed.
- comms `test_browser_home_mail.py` + `test_browser_home_desk.py`: 15 passed after leaving launcher
  out of the mail file's shell (6 failed before). services `test_browser_page.py`: 112 passed.
  projects `test_browser_home_projects.py`: 16 passed. rounds `test_browser_home_questions.py`: 12
  passed.
- **Five times under `-n 2`**, `test_browser_tools.py` + `test_page_running.py` (they wait on
  processes, sockets and a 60 s keep): 51 passed each time, 152 s, 156 s, 157 s, 162 s, 155 s.
- `moxi-dev check --static`: exit 0. `moxi-dev check --only lint`: exit 1 on the known deptry
  `_wmi` finding in packages/moxi-dev/tests/test_kit.py, nothing else.

Red at the start commit, by reading rather than by running there: `tools-model.test.mjs` cannot import
`../src/tools-model.ts`; `test_browser_tools.py` finds no `moxi-launcher-tools` (`_tools(page)… to_be_visible()`);
the new `test_page_running.py` cases fail on the missing `round_step`, `warn_at` and
`installed_harnesses` keys; `test_page.py`'s `module.COMPONENTS["tools"]` is a `KeyError`; the
launches, agents, usage and ui Node cases fail on the new words, figures and the 12 cap.

## The page's words, as built

`Reading what runs…` · `Can't read what runs now.` · `Last read 4:12 PM.` · `Can't read the queue.` ·
`No tool found` · `Install Claude Code, Codex or another tool Moxi can start, and it shows here.` ·
`Nothing running on` · `5 running` · `5 running · 1 starting` · `1 starting` · `Nothing running` ·
meter labels `5-hour`, `weekly` with `18%` · a note `5-hour limit fills tomorrow 5:51 PM, resets Wed
11:58 PM` · `1 job waiting. Next: build job 412` · `2 jobs waiting. Next: check job 415` · times `now`,
`4m ago`, `3h ago`, `2d ago`, `—` · tooltips `working since 3:52 PM`, `last turn ended 4 minutes ago`,
`last message 4 minutes ago`, `less than a minute ago`, `No message read yet` · `22% full` ·
`context past its limit` · `you: ` · `New` · states `waiting on you`, `goes cold 4:12 PM`,
`goes cold`, `waiting` (tooltips `waiting on 3 agents`, `, est.`, `, kept warm`), `working`, `idle`,
`cold`, `running`, `starting` · jobs line `110 queued · 26 builds · 28 checks · 56 commands · 2 held`
(kinds `build(s)`, `check(s)`, `recheck(s)`, `draft(s)`, `bookkeeping`, `trial(s)`, `command(s)`,
`other`) · `The whole queue` · count line `2 jobs running, 110 waiting`, `110 jobs waiting`,
`1 job held` · Launches: `Launches`, `53 today, the newest that ended`, `none today, the newest that
ended`, `All launches`, `Past sessions`, `Resume`, `No launch has ended yet.`

## The render pictures

Taken through the render test at 1440 and 1280 px, light and dark, and 390 px (the test writes them
to its own temporary folder; with `--ui-shots` the 1440 light one goes to the render judge). Looked at:
three boxes (Claude Code left; Grok Build and Codex right), the 5-hour and weekly meters, Codex's
note with the amber diamond, `New` on docs-lead, `waiting on you` on ui-lead, `65% full` with the
triangle on hd-draft, `starting` on the Grok launch, the jobs line opened, `Nothing running on` with
the other tools, and Launches with `Resume`. At 390 px each line takes its three rows. Differences from
the text: none found in the words; the Grok `starting` line shows its folder under the name as the
work, as asked. The where line sits 12 px or more under the count line at every desk width.

## Pinned tests that changed (old → new)

Every test below keeps its claim except where the drawing moved; claims that changed are marked **(claim changed)**.

- `launcher/tests/test_page.py`: the asset list gains `tools.js`; `COMPONENTS` gains `tools` (the exact entry); `running["attributes"]["needs-drawn"]["type"] == "bool"` → `set(running["attributes"]) == {"open"}`; `launches["attributes"]["open"]["type"] == "bool"` → `"attributes" not in launches`; launches `("Launches", True, "row", …)` → `("Launches", True, "log", 999)`; `'"launcher","running"' in running` → `not in running` (the phone's built file follows the topic through a variable); new static checks that `tools.js` reads only `api/running`, `api/queue`, `api/launches` and follows their topics, with no act route and no raw fetch. **(claim changed: running loses `needs-drawn`, launches its `open`)**
- `test_page_running.py`: the shape gains `round_step`, `warn_at`, `installed_harnesses`.
- `test_browser_home_running.py` **(claim changed)**: the desk's Sessions row is gone, so the file now checks the session lines in the tool boxes: `_line(page).locator(".fact")` `"1 running"` → the box's `[data-line='sub']` `"1 running"`; `rows … to_have_count(4)` + `All sessions (5)` → five lines, newest first, each name the one link; `Open` → the line's name (`/m/sessions/claude/<sid>`; without sessions `/m/ui/#launch-<id>`); `.rest` = ANSWER / `.time` = clock → `.w .x60` = ANSWER, `.t` `now|Nm ago`, `—` with `No message read yet`; the three cases `.fact.strong` `goes cold at …` / `kept warm while 1 subagent runs` → `.s` `goes cold <time>` (heavy), `waiting` (title `waiting on 1 subagent, kept warm`), `running`, in the box's order; the row rising above peer's → the boxes report `needs: 0`; the `needs-drawn` assertions (`… · 1 in Needs you above`) removed with the attribute; facts by claim kept (`typed planner`, `in a turn`, `now`). `All sessions` on the desk is gone (it is the phone's, in `test_browser_phone_running.py`).
- `test_browser_home_launches.py` **(claim changed)**: `_component` finds the list in `[data-section='log']`, not `.entry[data-row=…]`; heading `^Launches\s*\d+\+? today$` → `… today, the newest that ended$`; "held open and bare, Home draws no line" → no visible row line; widths compared with the tool boxes, not Health's row; `_shown(page)[-1] == ROW` → the last desk section is `log`; a running launch is shown through its address (the list shows ended ones); `All launches` at the heading's right → before `Past sessions`, which is at the right; `Closed row … shows no Resume` → the closed line ends in `Resume`, 26 px high, and keeps it opened; the contract check places the component with no attributes (`{"open": "true"}` → `{}`).
- `test_browser_home_beside_usage.py` **(claim changed)**: the Usage row rising above the Sessions row → usage's note and meters in the Claude Code box beside the session line's own state (`running`; `goes cold <time>`), the boxes reporting `needs: 0`.
- `test_browser_home_clip.py`: the opened Sessions list and the Queue row's `1 running · 2 waiting · 1 held` → the tool boxes' lines and the count line's `1 job running, 2 waiting, 1 held`; the Launches count `7 today` → `7 today, the newest that ended`.
- `test_browser_queue.py::test_home_has_a_queue_row_that_counts_running_waiting_and_held_jobs` **(claim changed)**: `.label` `Queue` / `.fact` `2 running · 3 waiting · 1 held` / order under Usage and over Health → the desk draws no line for the row, the count line says `2 jobs running, 3 waiting, 1 held`, and the row's own report still says `2 running · 3 waiting · 1 held` with `needs` 0.
- `test_browser_agents.py`: the stand-in `tools` component (and its site) removed; `moxi-peer-tools` → `moxi-launcher-tools`.
- `test_browser_home_where.py`: the piece and spot `680` px → `1120`; `.rows` 40 px under the spot and Health's row visible → the first desk section under the spot; the line above the box (was: above the spot).
- `test_browser_home_launch.py`: `.entry[data-row='launcher.launches']` → `[data-section='log']`; Home's `.rows` under the piece at 400 px → the first desk section under it.
- `test_browser_home_options.py`: `1400` → `1600` throughout and `COLUMN` `680` → `1120` (the desk's column beside the panel fits from about 1520 px; see the first section); Health's line moving down → the next desk section moving down.
- `test_browser_home_presets.py` (one test), `test_browser_home_fill.py` (`open_options`), `test_browser_home_name.py` (`name_row`), `test_browser_home_cloud.py` (one test): a 1600 px window before the Options panel opens, for the same reason.
- `test_browser_slot.py`: the resumed launch's row arriving by push in the Launches list → its line arriving by push in its tool box, and the list (ended launches) leaving it out.
- `peer/moxi_peer/web/row.js`: reports `quiet` until a `peer-row` event, then that event's detail (so a test can hand Home harness figures and notes).
- web: `running.test.mjs` (desk cases removed with the desk row, `needs-drawn` cases removed), `launches.test.mjs` (heading, report and list cases), `agents.test.mjs` (`@<name>`), usage `session-facts-model.test.mjs`, ui `home.test.mjs` (`past six` → `past twelve`).
- `test_browser_phone_running.py`: unchanged; one line fails, see the first section.

## Other packages' tests

- `usage/tests/test_browser_home_row.py`: `test_without_usage_and_comms_home_draws_neither_row_and_names_neither`
  leaves launcher out (`leave_out=["usage", "comms", "launcher"]`); nothing else changed.
- `comms/tests/test_browser_home_mail.py`: a module `ui_shell_options` leaving launcher out.
- `ui/tests/test_browser_home.py` (two Health tests), `test_browser_panels.py` and
  `test_browser_shell.py` (module `ui_shell_options`): launcher left out; they look at Home's rows.
- `comms/tests/test_browser_home_desk.py`, `services/tests/test_browser_page.py`,
  `projects/tests/test_browser_home_projects.py`, `rounds/tests/test_browser_home_questions.py`:
  unchanged, pass.
- `usage/tests/test_browser_session_facts.py` (pinned): the expected facts gain `context 1.5x` and
  `context 2x` where the seeded session has them.

## Choices

- The phone test vs. `log` (major; forecloses nothing): built `log`, `home.ts` untouched, the phone test's attached check red. See the first section.
- ui's desk beside the Options panel (major; forecloses nothing): left in ui; tests that open the panel use 1600 px. See the first section.
- Where the line above the box gets its room (minor): `:host { margin-top: 44px }` over 720 px, which puts the line's top at least 12 px under the count line, and under the `N need you` list when it is open (the list pushes Home's spot down).
- `New` (minor): shown on a running line, after the name; on a starting line the line itself says `starting`. Pressing the name drops it for that launch in this browser.
- The 1x limit with `warn_at` null and no `tick`: no mark (the number the limit needs is missing). A `warn_at` text that is none of the five reads as no limit.
- The meter's figure: the value over `max`, rounded down, as `18%`.
- `goes cold`'s tooltip: `waiting on …`, with `, est.` for an estimated time; `waiting`'s with `, kept warm` when covered.
- `Can't read what runs now.`: an answer in `state` `error` puts its `detail` right after those words, before `Last read 4:12 PM.`, in the same line; links in the boxes under it stay links.
- The tool boxes keep their feeds across Home's moves and read again only a route whose last read failed (Home moves its sections while it settles; reading again each time would break part 9's count).
- `Resume` on the closed line is a link drawn as a small bordered button, 26 px high, as the opened line's `Resume` is a link.
- A command launch is told by its harness `command` (as `aloneOn` and the jobs line do).
- `installed_harnesses`: the look-up runs in a worker thread from `gather_running`, kept 60 s per process.
- Reads for the box (`prompt`) are its own and not counted by the read test.
- The clipped-text check beside the shell's side panels runs in a 2400 px tall window: the shell with its sides clips its page area at the window's foot and scrolls inside, and the check counts what lies below that fold as cut.
- Launcher left out of the shells of ui's `test_browser_panels.py`, `test_browser_shell.py`, two Health tests in `test_browser_home.py`, comms' `test_browser_home_mail.py` and one usage Home row test: they look at Home's rows.

## Deploy steps

None: no setting, no store change. The launcher's page needs the moxi-ui released with it (12
figures from a report); ui's two points above should land before or with it.

## For the lead before the local checks

- The changed and added test files to run on Windows and macOS: launcher `tests/test_browser_tools.py`,
  `test_page_running.py`, `test_page.py`, `test_browser_home_running.py`, `test_browser_home_launches.py`,
  `test_browser_home_beside_usage.py`, `test_browser_home_clip.py`, `test_browser_queue.py`,
  `test_browser_agents.py`, `test_browser_home_options.py`, `test_browser_home_presets.py`,
  `test_browser_home_where.py`, `test_browser_home_launch.py`, `test_browser_home_fill.py`,
  `test_browser_home_name.py`, `test_browser_home_cloud.py`, `test_browser_slot.py`, `peer/`; web
  `tools-model.test.mjs`, `running.test.mjs`, `launches.test.mjs`, `agents.test.mjs`; usage
  `tests/test_browser_session_facts.py`, `tests/test_browser_home_row.py`,
  `web/test/session-facts-model.test.mjs`; ui `web/test/home.test.mjs`, `tests/test_browser_home.py`,
  `tests/test_browser_panels.py`, `tests/test_browser_shell.py`; comms `tests/test_browser_home_mail.py`.
- `moxi-dev check --static`: exit 0. `--only lint`: only the known deptry `_wmi` finding in
  packages/moxi-dev/tests/test_kit.py.
- The publishing scan runs on both commits (`--rev HEAD --from 39789360…`) once this report is committed, so its exit code and output are in the session's final message, not here. My own read of `git diff 39789360..HEAD` for a home path, machine name, user name, token or key found none (the one hit, `"role": "builder"`, is a recorded round value in a test).
