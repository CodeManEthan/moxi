effort: high

# Cloud report: Live sessions and Status line in ui's kit

## Start commit

`8c58dbb71f5bf6d5d8cf48a9b11cd85edf326edb` ("Merge branch 'activity-more-tools'"), on branch `claude/cloud-uip-b9-live`.

Build commit: `794d7bf8e3dd27e8b4f134a8cb97a8376557cf4a`. This report is the commit after it.

## What was built, file by file

Nothing in `packages/ui` was added or changed. Both pages draw only with what the kit already exports: `kitStyles`, `<moxi-ui-row layout="table">`, `<moxi-ui-mark plain>`, `<moxi-ui-icon>`, `<moxi-ui-empty>` and `<moxi-ui-notice>`.

### turns (Live sessions)

- `web/src/rows-model.ts`: the model now gives a row's cells instead of its three lines.
  - `rowCells` returns name, where, state, news, harness and note.
  - `stateCell` returns the mark, the words with a since-time, and whether the words take 600 (waiting).
  - `newsOf` and `newsCell` give the news, with no agent's description.
  - `problemLine` gives the problem line.
  - `COLUMNS`, `GROUP_NAMES` and `GROUP_ICONS`.
  - `summaryOf` gives the header's counts.
  - Removed: `factOf`, `newsText`, `rowLines`.
  - `stateOf` is unchanged.
- `web/src/opened-model.ts`: the opened row gains a `Where` line, from the paired launch.
- `web/src/frame-model.ts`: the unused `OPEN` and `CLOSE` constants are removed (the kit's chevron names itself). Two comments are updated.
- `web/src/page.ts`: the page is drawn in the kit's frame.
  - **Header:** the title, a summary of counts, and the Settings link at its right.
  - **Alert:** a failure notice for a failed read or scan.
  - **Table:** one section and box holding one table, with column labels and a heading row per group that shows the group's icon, name and count chip.
  - **Rows:** each row is a `moxi-ui-row` whose cells are the page's own. The opened content sits under the line.
  - **Empty and reach:** no sessions shows the kit's empty state, and the reach line goes under the table.
  - Connection, launcher pairing, address and copy logic are unchanged.
- `src/moxi_turns/web/page.js`, `project-facts.js`, `session-facts.js`, `build-stamp.txt`: built output.
  - The two facts bundles changed only by minifier renaming, because they bundle `stateOf`; their sources are untouched.
- `tests/panel_kit.py`: the `group`, `count`, `cell` and `chevron` helpers.
- `tests/test_browser_page.py`, `tests/test_browser_states.py`: the existing tests read cells, counts, the summary, the chevron and the note. New tests are listed below.
- `web/test/rows-model.test.mjs`, `opened-model.test.mjs`, `launch-model.test.mjs`: the model tests.
- `README.md` (## The panel): the page, groups, a row, the opened row, the reach and the states.
- `CHANGELOG.md`: a new top bullet under Unreleased.

### statusline (Status line)

- `web/src/views.ts`: adds `summaryOf` (the header's "n items on the line · m off") and `answerView`, which picks the look of an answer: the done mark, a warning, or a failure notice.
- `web/src/page.ts`: the page is drawn in the kit's frame.
  - **Header:** the title, the summary and the lede. Save and Discard stand at the header's right only while the draft has changes.
  - **Answer:** a failure is a notice; ok and warning are a line with a mark or icon.
  - **Sections:** four sections (Preview, The line, Options, Claude Code's status line), each an h2 over one box.
  - **The line:** Row 1, Row 2 and Off are heading rows with count chips.
  - **Problems:** each problem is a failure notice where it applies.
  - **First preview:** it now runs through `readLater(…, 0)`, so the page root counts it as a read until it is drawn.
  - The Sync logic is otherwise unchanged.
- `src/moxi_statusline/web/page.js`, `build-stamp.txt`: built output.
- `tests/test_browser_page.py`: the refused-draft and config tests read the notice. New tests are listed below.
- `web/test/views.test.mjs`: the model tests.
- `README.md` (## The page): the frame, the sections, and where Save and Discard stand.
- `CHANGELOG.md`: a new top bullet under Unreleased.

## Tests added and what each proves

Each new test was red at the start commit. I checked this by putting back the start commit's built `page.js` in both packages. The model tests import names that don't exist at the start commit.

### turns, browser

- `test_the_page_stands_in_the_kits_frame_as_one_table_whose_chevron_opens_a_row` proves the frame and the table:
  - the 1200 px column and its gaps;
  - one h1;
  - one table, found by role and name, with the column headers Session, Where, State, News, Harness and Open;
  - each row has five cells and one button, and is at most 41 px tall;
  - the chevron's label and aria-expanded;
  - the opened row's Where line, the address and history.
- `test_at_a_phones_width_a_row_is_a_stacked_card_with_every_fact`: at 390 px the labels row is hidden, the cells stack on one left edge, and Where and Harness print their labels. The page stays within the width.
- `test_no_text_is_cut_with_long_names_long_places_a_problem_line_and_a_row_open` runs check_clipped at 1280, 1440, 1920 and 390, closed and with a row open.
- `test_a_row_in_every_group_cuts_off_no_text_at_any_width` (`@pytest.mark.render`): four groups and their summary, with no cut text at any width.

Changed turns tests:
- The planner test is renamed `test_the_planners_busy_subagent_is_its_news_and_both_agents_in_the_opened_row`. It proves the agent's description has left the closed row but stays in the opened one.
- The colour test is renamed `test_the_page_acts_on_no_session_has_one_heading_and_takes_colour_from_the_kits_tokens`. It proves one h1 and colour from the kit's tokens only.

### turns, model

- the header's summary
- the state cell, for each group and for a problem row
- the columns
- a problem row's cells and another row's cells
- news with no description
- the watch-alone news
- the opened row's Where with a launch

### statusline, browser

- `test_the_page_stands_in_the_kits_frame_with_its_title_the_one_level_1_heading` proves the frame:
  - the 1200 px column and one h1;
  - the summary and the lede;
  - four h2 sections in order, with one box each and 32 px gaps;
  - the Row 1, Row 2 and Off heading rows;
  - item lines at most 41 px tall.
- `test_save_and_discard_stand_in_the_header_only_while_the_draft_has_changes`: Save and Discard show in the header only while the draft has changes, with one primary button. The ok answer carries the done mark and sits under the header.
- `test_the_page_never_settles_before_its_first_preview_is_drawn`: the preview's answer is held, `#moxi-panel` keeps `data-reading` while it is held, and the page never settles placed but not drawn.
- `test_no_text_is_cut_with_a_long_preview_line_and_a_changed_draft` runs check_clipped with a long separator and a changed draft, with Save in the header.
- `test_items_on_both_rows_and_a_changed_draft_cut_off_no_text_at_any_width` (`@pytest.mark.render`): items on both rows and a changed draft, with no cut text at any width.

### statusline, model

- "the header's summary"
- "what each kind of answer draws"

## Suites run

All runs were as a non-root user, with umask 022 and under `timeout`.

| Suite | Pass | Fail | Skip | Wall |
|---|---|---|---|---|
| turns, whole suite (default markers) | 7056 | 0 | 29 | 349.96 s |
| turns, every browser test (`-m browser tests`) | 79 | 0 | 0 | 92.45 s |
| turns, render test (`-m render`) | 1 | 0 | 0 | 8.75 s |
| statusline, whole suite (default markers) | 328 | 0 | 4 | 6.00 s |
| statusline, every browser test | 11 | 0 | 0 | 19.89 s |
| statusline, render test | 1 | 0 | 0 | 29.24 s |
| turns web tests (`npm test`) | 81 | 0 | 0 | 0.34 s |
| statusline web tests | 42 | 0 | 0 | 0.21 s |
| `npm run check` (types and built files) | pass | | | |
| `moxi-dev check --static` | exit 0 | | | |
| `moxi-dev check --only lint` | exit 1 | | | |

- **Lint:** the only failure is `lint fail (moxi-dev)`, which is deptry's `DEP001 '_wmi'` in `packages/moxi-dev/tests/test_kit.py:960`. That isn't one of my files, and the brief names it as known here. turns and statusline lint clean.
- **The turns whole suite** printed 4 `PytestUnhandledThreadExceptionWarning`s. That suite runs no browser tests, and the only Python files I changed are browser-test files and their helper.
- **Baseline:** the turns browser files passed 70 at the start commit.

## The 5x runs (`-n 2`)

| Run | statusline: 4 new browser tests | turns: 3 new page tests + all of `test_browser_states.py` (31) |
|---|---|---|
| 1 | 4 passed, 13.99 s | 31 passed, 58.99 s |
| 2 | 4 passed, 15.05 s | 31 passed, 58.17 s |
| 3 | 4 passed, 15.16 s | 31 passed, 59.42 s |
| 4 | 4 passed, 13.83 s | 31 passed, 60.39 s |
| 5 | 4 passed, 14.58 s | 31 passed, 55.43 s |

## Failures met and their causes

- **The contract check** said `--moxi-accent reaches no colour` on both pages. Fixed with `outline-color: var(--moxi-accent)` on `*`.
- **The turns markup test** found the summary's `<b>` counts. It now skips nodes inside `.moxi-summary`.
- **`launch-model.test.mjs`** imported the removed `rowLines`. It now uses `rowCells`.
- **Pictures, statusline:**
  - an item line wrapped at 1440, so the item text now flows inline;
  - Save and Discard wrapped under the lede, so the header got flex rules.
- **Pictures, turns:**
  - at 390 the first group heading's square corners showed, so it took the box's top radius;
  - Where and News wrapped at 1280 and 1440, so the columns were rebalanced.
- **The first lint run** exited 2 with "could not run uv" because uv wasn't on the PATH. The rerun is the one reported above.

## Scan

`timeout -s INT -k 30 600 uv run --locked moxi publishing scan --ci --rev HEAD --from 8c58dbb71f5bf6d5d8cf48a9b11cd85edf326edb .`

On the build commit it exited 0 with no output apart from uv's own deprecation warnings about the sandbox's TLS setting. It is run again on HEAD before the push. I also read the diff myself: no home path, machine name, user name, token or key.

## Open decisions

All are minor and none forecloses anything.

- **Group headings:** the names are Problems, Waiting, Idle and Working. Problems takes the problem icon; the others take the session icon.
- **Notice text:** the failure notice's cause is the reason followed by "Last read …".
- **Settings link:** still hidden while loading, as before.
- **Columns:**
  - the widths are 2 : 1.5 : 1.6 : 2.4 fr, plus a 112 px Harness column;
  - Harness drops below a 960 px box, and Where below 800 px;
  - News carries no phone label, because its words say what they are.
- **Waiting rows:** the state words are at 600 and the yours mark is shown; the session name stays at 400.
- **Statusline switches:** each item keeps its own on/off `button role=switch`, drawn in the page's styles. `<moxi-ui-switch>` is a segmented radiogroup and doesn't match a one-item on/off. The kit's version could replace it later.
- **Statusline shots:** in the render test's fresh contexts the page shows the saved config; the changed draft is checked without `--ui-shots`.
- **What the kit left to the page's own styles:**
  - turns: the opened row's label grid, the stale dimming after a failed read, the container-query column drops and the group-heading corners;
  - statusline: the switch dot, the option fields and the preview's terminal colours.

## Deploy steps

None beyond merging. The built JS is committed, there are no config or data changes, and no versions changed. A running Moxi serves the new files once it runs from the merged tree, and open pages show them on reload.

## What the lead must know

- What each page reads from its server is unchanged. The one behaviour change is that Status line's first preview is now counted as a read on the page root, so tests and presses wait for it.
- An agent's description is no longer in the closed row. It stays in the opened row.
- `session-facts.js` and `project-facts.js` show diffs from the minifier only.
- `packages/ui` is untouched.

## Windows and macOS

No Python runtime code changed. What changed is web source and its built JS, which run in the browser the same way everywhere. The browser tests that measure text (the clip checks, row heights and the phone card) depend on font metrics, so they are the ones to watch on macOS and Windows:

- `packages/turns/tests/test_browser_page.py`
- `packages/statusline/tests/test_browser_page.py`

## Requests each page makes on open

They are the same before and after.

**Live sessions:**
- `GET /m/turns/api/sessions`, then it follows the topic `turns.sessions`.
- When launcher is installed and the page isn't on the phone: `GET /m/launcher/api/running`, then the topic `launcher.running`.
- It reads again when the page becomes visible.

**Status line:**
- `GET /m/statusline/api/state`, then `POST /m/statusline/api/preview`.
- These are the same two requests in the same order. They now start from a 0 ms `readLater` timer, so the page root counts them.
- On focus or visibility it refreshes, as before.

**Both:** the kit's styles, icons, marks and notices come from `/m/ui/client.js`, which the shell already loads, so there are no new requests.
