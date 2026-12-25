effort: high

# Cloud report: Sessions and Projects drawn with the kit

Start commit: 418dc17c0114805a85ec326dfb22c8a0cdee8dc4 (Merge branch 'loadout-asks-the-placer').
Build commit: the one before this report's commit, "usage: Sessions and Projects drawn with the kit, and no warning colour on them or the strip".

## What was built, file by file

- `packages/usage/web/src/frame-model.ts`: `StripMeter.tone` is gone. `stripMeter` returns the name, what is left, the used value and the tick. Its doc says the bar takes no state's tone.
- `packages/usage/web/src/overview-model.ts`: `OtherLine.meter.warn` is gone. The meter is the used value, its tick and its label.
- `packages/usage/web/src/page.ts`:
  - The strip's `<moxi-ui-meter>` carries no `tone`.
  - The Prices `.mark` takes `--moxi-text`.
  - The `.badge` rule had no user left, so it is gone.
  - The header comment says the strip meter takes no state's tone, and that Overview, Windows, Sessions and Projects are drawn with the kit. The `.tbl` rules stay.
- `packages/usage/web/src/sessions-tab.ts`:
  - Toolbar rows are `.moxi-toolbar`.
  - The range menu's button looks like a field: 36 px, `--moxi-bg-raised`, `--moxi-border-strong` edge. The selects are fields too.
  - `Compare` and `Load more` are `moxi-button moxi-small`.
  - `No session here.` is `<moxi-ui-empty icon="session">`, which keeps `data-part="none"`.
  - The rows' scroll box sits in a `.moxi-box`, with the box's inner corners. Inside it is a `table.moxi-table` whose figure cells and headers are `moxi-num`.
  - The sticky header is on `--moxi-bg-sunken`. Sort buttons inherit the header's uppercase, spacing and colour, and the sorted header is in the text colour.
  - The codex badge is `.moxi-chip`. `past 2×` is `.moxi-need` with no tone on the context bar. The cursor row is on `--moxi-bg-sunken`.
  - Cell padding is narrowed to 6 px (12 px at the ends) and the context bar to 40 px, so 1280 px holds every column on one line, Cache and To resume included.
  - The 720 px rules are unchanged in what they drop. The header comment is rewritten.
- `packages/usage/web/src/projects.ts`:
  - Two `.moxi-section`s, found by their `h2` headings and stacked at 720 px and under.
  - Charts: the heading, its note and `Table` at the head's right, over a `.moxi-box`. A long name wraps whole (`overflow-wrap: anywhere`, no ellipsis). The charts' table sits in its own box, and its place-name headers keep their letters as written.
  - Places: the heading with the range select at the head's right, the custom days under it, then the table in a box (`table.moxi-table`, `data-col` on every cell).
  - Under the table: the count, the figures toggle, and the figures in their own box.
  - `Nothing was used in this range.` is `<moxi-ui-empty icon="project">`, which keeps `data-part="count"`.
  - Fields are 36 px on the raised background. `Set` is a small bordered button.
  - The unscoped `.prange` and `.pcustom` rules that Prices reads stay as they were, with Projects' own rules under `.prj`.
  - The header comment is rewritten. The two times-pending lines (the date labels) are unchanged.
- `packages/usage/src/moxi_usage/web/page.js` and `build-stamp.txt` are rebuilt.
- `packages/usage/README.md`, "The page":
  - the strip's meter takes no colour;
  - Sessions' rows sit in a box with the `codex` chip and `past 2×` in heavy words;
  - a long name on Projects wraps whole;
  - in the themes paragraph, the strip meter, Sessions and Projects take no warning colour.
- `packages/usage/CHANGELOG.md`: one line under Unreleased.
- Tests:
  - `tests/tab_shells.py` gains the shared parts: `has_cache` and `put_clock` moved here from `test_browser_borders.py`, plus `SCROLL_BOXES`, `cut_text` and `sideways`.
  - Changes to `test_browser_borders.py`, `test_browser_projects.py`, `test_browser_sessions.py`, `test_browser_marks.py`, `test_browser_frame.py`, `web/test/frame-model.test.mjs` and `web/test/overview-model.test.mjs` are listed below.

No file under packages/ui, no Python under src/, no route and none of prices.ts, price-form.ts, prices-model.ts, session-tab-model.ts, cost.ts, limits.ts, row.ts, views.ts or parts.ts changed.

## Tests added, and what each proves

All are red at the start commit. Each was run there against the start commit's built page and model sources:

| Test | Proves | Red at start |
|---|---|---|
| frame-model: `the strip's meter takes no tone, also while the window fills before it resets` | `stripMeter` returns no `tone` key, also while the window fills early | yes |
| test_browser_frame: `test_the_meter_takes_no_tone_while_its_window_fills_before_it_resets[1280, 390]` | with the leading window filling early, every other tab's strip meter reads `Claude N% left` and carries no `tone`, and no `tone=warn` meter is on the page | yes, both |
| test_browser_sessions: `test_a_sort_button_reads_as_its_columns_label_and_the_sorted_one_in_the_text_colour` | one `table.moxi-table`, no `.tbl`; each sort button is drawn uppercase with the header's spacing, weight and size; the sorted header is in the text colour and the others in the header's dim | yes |
| test_browser_sessions: `test_from_1280_px_a_row_is_one_line_and_the_table_does_not_scroll_sideways[1280, 1440, 1920]` | the kit's table in the kit's box shows every column, plus Cache and To resume where cache is installed (it is here), each cell on one line, with no sideways scroll | yes, all three |
| test_browser_sessions: `test_sessions_cuts_off_no_text_at_any_width` (`@pytest.mark.render`, `sessions` route) | `--ui-shots` gives its shots. Otherwise `read_clipped` at four widths, with the band shown and hidden, finds nothing cut except past the shown edge of a box that scrolls by design, and the kit's box needs no sideways scroll at 1280 px and up | yes |
| test_browser_projects: `test_the_two_sections_are_found_by_their_headings_and_their_tables_are_the_kits` | two `h2` headings, found by role; with both tables open, three `table.moxi-table` and no `.tbl` | yes |
| test_browser_projects: `test_a_place_over_the_charts_table_keeps_its_letters_as_written` | the charts' table headers read `proj-a`, `proj-b` (not `PROJ-A`), and its first header is uppercase | yes |
| test_browser_projects: `test_projects_cuts_off_no_text_at_any_width` (`@pytest.mark.render`, `projects` route) | as for Sessions, for the places table's box | yes |
| test_browser_projects: `test_projects_with_its_tables_open_cuts_off_no_text_at_any_width` | the same clipped-text read with the charts' table and the figures open, and no sideways scroll at 1280 px and up | yes |

## Tests whose claim changed

- **test_browser_projects**: `test_the_places_table_fits_its_box_and_cuts_only_a_long_name[1440, 390]` is now `test_the_places_table_fits_its_box_and_keeps_a_long_name_whole`.
  - Before, the long name was cut with an ellipsis.
  - Now no cell is clipped or cut, every text lies within its cell, figures keep one line, and the long name wraps to two or more lines.
  - The long name is also whole over its chart.
  - Red at start, at both widths.
- **frame-model**: `the meter says what is left of the leading window, and its reset unless it fills first` no longer expects `tone: "warn"`. The early case checks only that the reset is left off.
- **overview-model**: `other windows: the harness named once, …`: the meter's keys are `label`, `tick` and `value`. It no longer expects `warn: true`.
- **test_browser_marks**: `test_sessions_tick_each_mark_on_the_context_bar_and_name_the_highest_passed`.
  - Before: the context bar had `tone="warn"` past 2× and the past words had the `warn` class.
  - Now: the bar has no `tone` at all, the past words are `moxi-need`, and a row below 2× is neither.
- **test_browser_frame**: `test_each_other_tab_shows_the_leading_windows_meter`: the meter has no `tone`, not "no `tone=warn`".
- **test_browser_borders**: `assert_kit_table` takes `ends` and `sorted_by`. A header is dim, except the sorted one, which is in the text colour.
  - `test_sessions_table_keeps_its_header_line_while_the_rows_scroll`:
    - the table is the kit's, sorted by cost;
    - the line under the sticky header is `border-strong`, at rest and scrolled (before, `border`);
    - the chosen row is on `bg-sunken` (before, `bg-raised`);
    - the codex chip has a full `border` edge (before, `.badge` with `border-strong`);
    - the rows' box and the range button have `border-strong` edges.
  - `test_projects_table`:
    - the places table is the kit's;
    - the places box, the charts box, the range select, the custom input and `Set` all have `border-strong` edges;
    - the elements are found by `data-part=range` and `data-part=custom`, not `.prange` and `.pcustom`.
- **test_browser_sessions**: `test_running_now_says_none_run`: `No session here.` is the empty state's `line` attribute, not the element's text. `test_a_column_sorts_the_table_and_again_turns_it` reads the same through the kit's classes.
- **test_browser_projects**: these read the same facts through new hooks: `test_each_place_has_a_chart_of_its_30_days_on_one_scale`, `test_the_charts_follow_the_range`, `test_the_places_of_this_window_are_listed_dearest_first_and_the_range_widens`, `test_a_place_row_opens_sessions_filtered_to_it` and `test_without_projects_the_tab_is_folders_and_names_each_under_the_home`.
  - The section headings are read by role, not `.ph`.
  - Names and figures are `data-part=place-name` and `place-figure`, not `.nm` and `.vv`.
  - Name cells are `td[data-col=name]`, not `td.pn`.

No test was removed, loosened or skipped. test_browser_phone needed no change.

## Suites run

| Run | Result | Wall |
|---|---|---|
| all `test_browser_*.py -m browser`, start commit, `-n 6` | 211 passed | 370.91 s (the web build was rerun about 68% of the way through, so the tail ran on new sources) |
| all `test_browser_*.py -m browser`, final, `-n 6` | 222 passed | 412.04 s |
| whole usage suite, default selection, `-n 6` | 3005 passed, 3 skipped (macOS and Windows path forms) | 35.22 s |
| usage `-m slow`, `-n 1` | 26 passed, 6 failed, 1 skipped, 1 xfailed | 196.25 s |
| `npm run build` | 13 packages built | |
| `npm run check` | "13 package(s), types and built files match" | |
| web tests, `node --test "test/*.test.mjs"` in packages/usage/web | 483 of 483 pass | |
| `uv run --locked moxi-dev check --static` | exit 0 | 194.8 s |
| `uv run --locked moxi-dev check --only lint` | exit 1: only `packages/moxi-dev/tests/test_kit.py:960 DEP001 '_wmi'`. Usage's import contracts and dependencies are clean | 51 s |

**Five runs of the new tests.** The browser tests that wait on the clock and on drawing (frame no-tone, sort button, 1280 ×3, both render tests, sections, letters, long name ×2, tables open) ran five times with `-n 2`. Each run passed 13 of 13, in 78.41 s, 78.97 s, 80.73 s, 74.66 s and 72.29 s.

## Failures and their causes

- **Sessions table too wide at 1280 px.** On the first kit drawing it was 47 px too wide for its box. The fix was 6 px cell padding and a 40 px context bar; 21 px now spare.
- **Sort-button test, first draft.** It took `aria-sort` being present as sorted, but unsorted headers carry `aria-sort="none"`. Fixed to accept only ascending or descending.
- **Line-height `normal`** reads as NaN. The tests fall back to 1.25 × the font size.
- **Prices' range select drawn 3 px taller.** Found in the before and after pictures of Prices. Prices draws its range select and custom days with the unscoped `.prange` and `.pcustom` rules in `PROJECTS_STYLES`. Those rules are restored as they were, and Projects' own rules are scoped under `.prj`. After the fix, Prices, a session's tab and Compare match the start commit pixel for pixel, except for clock text and the strip meter.
- **New tests passing at the start.** When checked against the start commit, the 1280 test and the two render tests passed, because the old `.tbl` drawing also fit. They now read the kit's box (`.moxi-box > [data-part=rows]` / `place-scroll`) and the kit's table, and are red there.
- **One Prices borders failure under load.** `test_prices_tables_unpriced_line_and_the_bills_model_column` failed once under `-n 6` with Playwright's "Clipped area is either empty or outside the resulting image". The test is unchanged; it passed alone and in every full run since.
- **Slow benches.** Six in `test_bench.py` miss their limits in this container by 1.2–2.5×: the 600 ms pass, the 300 ms daily, the 150 ms agent requests, the 10 ms import, and the two 1 ms warn-at listener calls. They time Python code that this change does not touch.
- **`_wmi` DEP001** in moxi-dev's tests is not in usage and not touched here.

## Reads, before and after

Each tab was opened on the seeded page, and every request it made was logged.

- **Sessions on opening:**
  - the page's frame reads (limits, status, readings ×4, window, periods, per-percent, daily, models, terms, `projects?since&until`, sessions top=3 and top=2);
  - `api/sessions?since=<opened>&sort=cost&order=desc&top=500`;
  - `api/sessions?since=<opened>&top=1` (window chip);
  - `api/sessions?since&until&top=1` (30-day chip);
  - launcher's `api/running`;
  - cache's `api/clocks` and its `cache.clocks` topic.
- **Projects on opening:**
  - the frame reads;
  - `api/projects?since=<opened>`;
  - `api/projects?since&until`, which serves both the frame and the range table;
  - `api/daily?by=day&since=<opened>&project=proj-a` and `project=proj-b`.

The set and the counts are the same before and after: 56 requests over the two tabs in each run. Once in a while, `api/projects?since&until` on Projects goes out twice, when the frame's read and the tab's read don't coincide. That happened in 1 of 9 runs on the start commit's build and in 2 of 5 on the new build. No read code was changed.

## Pictures looked at (none committed)

- Sessions and Projects in light and dark at 390, 1280, 1440 and 1920 px.
- States reachable only by hand: the range menu open with custom days, two sessions checked, no session found, Projects' custom days with the figures open, both Projects tables open at 390 dark, a long name at 1280 and 390, and an empty range.
- Prices, a session's tab and Compare, before and after, at 1280 and 390 px in light and dark.
- Mended from them:
  - the 1280 px Sessions overflow;
  - the Projects heads at different heights (36 px min height);
  - the Sessions sentence line jumping when `Compare` appears (26 px min height);
  - the Prices select height.
- Left as before: at 390 px, with cache columns, the Sessions table scrolls sideways in its box. The figures table scrolls in its box at 390 px by design.

## Scan

`timeout -s INT -k 30 600 uv run --locked moxi publishing scan --ci --rev HEAD --from 418dc17c0114805a85ec326dfb22c8a0cdee8dc4 .`

- Over the build commit: exit 0. The output is only uv's package build lines and its two deprecation warnings (`UV_NATIVE_TLS`, `native-tls`). There are no findings.
- Run again over both commits before the push.
- A read of the diff for home paths, machine names, user names, tokens and keys found none.

## Choices

| Choice | Weight | Forecloses |
|---|---|---|
| Sessions gets no `h2`: it has no named part today, and a heading would add words. Its rows box is a `.moxi-box`; the "found by heading" test is for Projects. | minor | no |
| Kept the `.chk` and row `on` classes, so those reads in test_browser_sessions stay as they are | minor | no |
| Dropped `prange` from the Projects select and kept `pcustom` on its form. The tests read `data-part=range` and `data-part=custom`. | minor | no |
| Kept the unscoped `.prange` / `.pcustom` rules in `PROJECTS_STYLES` for Prices, since prices.ts may not change | minor | no |
| Narrowed the kit's cell padding to 6 px and the context bar to 40 px inside Sessions, so 1280 px holds a row on one line | minor | no |
| Projects' empty state carries `data-part="count"`, the hook of today's element holding those words | minor | no |
| Moved `put_clock` and `has_cache` into tab_shells.py, for the borders and sessions tests | minor | no |
| Drew the fields, sort buttons, inner corners, sticky header and cursor row with tokens in each tab's styles, where the kit has no such part | minor | no |
| Removed the unused `.badge` rule from page.ts | minor | no |

## Deploy steps

None. The built page ships with the package; there is no route change and no Python change.

## Notes for the lead

- Prices draws its range select and custom days with rules that live in `PROJECTS_STYLES`. When prices.ts may change, moving them into `PRICES_STYLES` would end that tie.
- In the default theme, `--moxi-warn` is `#1d1d1b`, nearly the text colour. So the old strip meter's warn tone showed as a dark bar. The meter is now `--moxi-text-dim` like any other untoned meter.
- The six `test_bench.py` timing failures are this container's speed. They may need `timed_slack` set on slower runners.
