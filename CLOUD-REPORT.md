effort: high

# Cloud report: Settings, Modules and the top line on the shared kit (packages/ui)

- Start commit: `1bd05abfa75fd1817cbc82d915a56001c59ad9b8` ("Merge branch 'git-call-cloud-comms'")
- Branch: `claude/cloud-uip-b6-shell`
- Build commit: `f2786dc248308d2d04365f6964ee3d80b803b370`, "ui: Settings, Modules and the top line are drawn with the shared kit"

## What was built, file by file

- `packages/ui/web/shell.css` (and its built copy `src/moxi_ui/web/shell.css`):
  - The top line is 52 px tall with its parts centred and its own 1 px bottom edge in `--moxi-border`. At 720 px and under it is 40 px.
  - The band, notice, status, band line and review line keep only a bottom edge (each top edge is gone). The frame (`.moxi-body`) draws no rule and no top margin. So between any two neighbours there is one edge, with the band shown or hidden, a line shown, or side panels open.
  - The band's current page is in the accent at 600 with a 2 px accent underline. The underline is an absolutely placed `::after`, so it moves nothing.
  - Each name holds its width at 600 with a hidden `::before` holding the same words (`data-text`), so the band wraps the same on every page. At 720 px and under there is no underline and no reserve.
  - Window form: the panel's max-width is `calc(var(--moxi-page-width) - 20px)`. `.moxi-panel` max-width is `var(--moxi-page-width)`.
- `packages/ui/web/src/shell.ts`: one line. `renderBand` sets `link.dataset.text` to the page's title, for the width reserve. The side panels' top (`--moxi-side-top`) was already measured from the frame, so it follows the new height without a change.
- `packages/ui/web/src/modules-model.ts`: four new pure functions:
  - `modulesSummary`: the header's counts of installed, failing and warning.
  - `healthMark`: failed, yours, done, or none while no run is kept.
  - `problemKind`: a failure notice or a waiting notice.
  - `verdictMark`: a row's plain mark, from the same rows `verdictOf` counts.
  - The header comment is updated.
- `packages/ui/web/src/modules.ts`: redrawn with `kitStyles` in `.moxi-page`.
  - Header: h1 Modules, the summary with bold numbers, and `checked …` plus a small bordered `Check again` at the right.
  - Three `.moxi-section`s: Health, Installed (with a count chip) and Could add (desk only).
  - Health: its line in a box with its mark. Failing checks are failure notices and warnings are waiting notices (the amber diamond), each with the fix and Copy.
  - Installed: one `.moxi-box` holding a `role=table` named by its heading. It has column labels and one `<moxi-ui-row layout="table" toggles>` per module, with cells `slot=cell role=cell` for Module / What it is / State (mark plus verdict) / Version (`data-label`).
  - Columns are `minmax(0,Nfr)`. Container queries, only above 720 px, drop What it is below 960 px and Version below 600 px; the opened row then shows them.
  - The chevron is the only opener. The opened lines are unchanged in content.
- `packages/ui/web/src/settings-model.ts`: three new pure functions:
  - `listGroups`: Core and shell, then Modules.
  - `settingsSummary`: the module count; the changed count only once every section is in; and "read and written through `moxi config`".
  - `changedEdge`.
- `packages/ui/web/src/settings.ts`: redrawn with `kitStyles` in `.moxi-page`.
  - Header and summary; the toolbar holds the find field alone (36 px, at most 560 px, find icon).
  - Two columns, 220 px and the rest, 32 px apart. The list is sticky 16 px from the top, in two groups, with count chips and `All changed` plus a chip at the foot.
  - The pane head has the name (17 px/600), `N changed` and `Kept in <code>path</code>` (moved there from the foot).
  - Rows are in one box, each with its text column and a 340 px control column. The control is centred on the label's first line.
  - A changed row has a 3 px edge in the text colour, 12 px in from its top and bottom. Reset carries the reset icon.
  - Sub-heads are heading rows of the box, and More is the box's foot.
  - Tables, install choices and the Phone group are sections of their own.
  - The Save line is a sticky box at the window's foot, with Save the one primary button.
  - Find and the changed view are a section per module.
  - Failures are failure notices, and an empty module shows `<moxi-ui-empty>`.
  - The header comment is rewritten to describe this.
- Built files: `src/moxi_ui/web/page.js`, `client.js` and `build-stamp.txt`, written by `npm run build`.
- Docs:
  - `packages/ui/README.md`: the Settings page, the Modules page, and the band of pages with the top line.
  - `packages/ui/docs/settings.md`: a table as its own section; `All changed`.
  - `packages/ui/CHANGELOG.md`: one bullet at the top of `## Unreleased`.
- Tests: listed below.

Files not changed, as required: kit.ts, row.ts, rail.ts, rail-model.ts, icon.ts, empty.ts, notice.ts, tokens.json, home*.ts, home*.py.

## Tests added, and what each proves

Browser (`-m browser`, plus `render`):
- test_browser_modules.py:
  - `test_the_header_names_the_page_and_counts_what_is_installed_failing_and_warning`: h1 and the summary with bold numbers; the acts are at the header's right.
  - `test_installed_found_by_role_is_one_table_with_its_column_headers`: Installed is one box holding one `role=table` with a name, labels and `role=cell` cells.
  - `test_a_press_on_the_chevron_opens_the_row_in_place_and_the_address_follows`: the chevron is named Open/Close `<name>` with `aria-expanded`, opens the row, and the address follows.
  - `test_a_plain_mark_stands_before_each_state_word`: the mark comes first, with the right state per verdict.
  - `test_a_failing_check_is_a_failure_notice_and_a_warning_a_waiting_one`: the notice kinds and icons, 8 px apart.
  - `test_at_390_px_a_row_is_a_stacked_card_with_every_fact_of_its_row`: the card keeps every cell and nothing scrolls sideways.
  - `test_the_modules_page_cuts_off_no_text_at_any_width` (render): `check_clipped` at 1280, 1440, 1920 and 390 px with a long kept run.
- test_browser_settings.py:
  - `test_the_header_names_the_page_and_counts_the_modules_and_the_settings_changed`: one h1; the summary text and its bold numbers; find field 36 px and at most 560 px; 24 px between header, toolbar and columns.
  - `test_the_list_holds_core_and_shell_apart_from_the_modules_and_counts_the_changed`: the groups and their order, count chips, `All changed 2`, sticky at 16 px, 220 px wide and 32 px from the pane, and the pane head.
  - `test_a_changed_row_has_an_edge_in_the_text_colour_and_its_default_with_reset`: the edge (3 px, 12 px insets, text colour) only on the changed row; Reset's icon and what Reset holds; one rows box; the 340 px column; one primary button.
  - `test_a_held_change_keeps_the_save_line_at_the_windows_foot_and_the_last_row_above_it`: on moxi with More open, the Save line sits at the window's foot, and the last row stands above it when scrolled to the end.
  - `test_the_settings_page_cuts_off_no_text_at_any_width` (render): a changed setting with a long value, sub-heads and More, checked by `ui_render`. A held change is then checked in place with `check_clipped(page)`.
- test_browser_shell.py:
  - `test_the_top_line_is_52_px_with_its_bottom_edge_and_40_px_at_a_phones_width`: the height, the edge colour and centred parts.
  - `test_the_current_page_is_in_the_accent_at_600_with_an_underline_that_moves_nothing`: the colour, the weight, the underline, and the band's boxes unchanged across a move. At 390 px: no underline.
  - `test_the_band_wraps_the_same_on_every_page`: at 900 px the band's name boxes are the same on Home, Fixture and Modules.
  - `test_each_line_under_the_top_line_shows_one_edge_shown_or_hidden`: at 1280 and 390 px, with the band shown and hidden, the review line, every line, and the band again, each pair of neighbours has exactly one edge and no gap.
- test_browser_panels.py:
  - `test_a_side_lying_over_the_page_starts_under_the_top_line_and_each_line_shown_above`: an overlying side's top follows the frame with the band shown, with a line added and with the band hidden, and it draws no top edge.

Web (`node --test`):
- modules.test.mjs: the summary counts (with a `needs`-marked row left out); Health's mark in each state; the notice kind; a row's mark (failed, yours, done, idle, none).
- settings.test.mjs: the summary before and after every section is in, and singulars; list groups, with an empty group left out; the changed edge.

## Tests whose claim changed

- Modules:
  - The row opens by the chevron, not `[data-action=open]`.
  - The verdict and summary are read from cells, not row attributes.
  - Checked and Check again are in the header.
  - The colours test now expects one H1 and then H2s, and allows the state colours of the marks.
- Settings:
  - The file line is in the pane head, not the foot.
  - `All changed N` replaces `N changed`.
  - A modules table follows the rows box (`[data-part=rows] ~ [data-part=table]`).
  - The page has one title (it had no heading).
  - A control's right edge is checked against the row's content edge (the row is now padded in its box).
  - Save's colour selectors are now `.moxi-primary` and `.moxi-button.wn`.
- Shell: the heading test is now named `test_home_carries_no_title_and_modules_and_settings_each_carry_their_one`. Open-row helpers use the chevron.
- Panels: `test_the_frame_draws_its_rule_only_with_no_band_and_no_line_above_it` became `test_the_frame_draws_no_rule_of_its_own_and_starts_on_the_line_above_it`. The top line now always draws the one edge, so the frame draws none and has no 12 px gap.
- Borders:
  - The top line has a bottom edge; the lines under it have a bottom edge only.
  - Modules: the Health and Installed boxes, the labels' bottom edge, a line under each row but the last, and none on an opened row.
  - Settings: the rows box; More's top edge in `--moxi-border-strong`; section heads with no edge; the Save line clear at rest and in `--moxi-border-strong` when held; fields and picks in `--moxi-border-strong` and a held field in `--moxi-text-dim`; the failure notice and Try again; found sections; a foot with no edge.
- Gateway and push: `.check` became `.notice`, and the open button became the chevron.

## Suites run

| suite | result | wall |
|---|---|---|
| ui browser files, `-m browser tests/`, `-n 6` | 466 passed, 1 failed, 9 skipped | 768 s |
| whole packages/ui suite (default markers), `-n 6` | 2112 passed, 0 failed, 15 skipped | 97 s |
| `node --test "test/*.test.mjs"` (packages/ui/web) | 569 passed, 0 failed, 0 skipped | 1.9 s |
| `npm run check` (repo root) | 13 packages, types and built files match | n/a |
| `uv run --locked moxi-dev check --static` | exit 0, every step passes | 174 s |
| `uv run --locked moxi-dev check --only lint` | exit 1: only moxi-dev fails (below); ui and every other package pass | 44 s |

Runs of single files while working: Settings 76 passed (350 s); Modules 37 passed; borders 18 passed; shell plus panels 52 passed.

## Five runs of the timing test

`test_browser_settings_timed.py`, run alone, one at a time:

| run | drawn | every section read | load | result |
|---|---|---|---|---|
| 1 | 832 ms | 1982 ms | 2.5 | pass |
| 2 | 925 ms | 2122 ms | 2.5 | pass |
| 3 | 886 ms | 2169 ms | 2.5 | pass |
| 4 | 856 ms | 2189 ms | 2.4 | pass |
| 5 | 946 ms | 2207 ms | 2.1 | pass |

## Failures and their causes

- The timing test in the full browser run read every section at 4.09 s against 4.0 s, at load 17.7 with 6 workers. A settings-file run with 6 workers gave 4.41 s at load 15.8. Alone it passes 5 of 5 at about 2.1 s.
  - No request is added or made more often (below). The read is the CLI children four at a time, so this is machine load, not this change.
- Lint: `packages/moxi-dev/tests/test_kit.py:960` imports `_wmi`, which deptry flags as missing on Linux. That file is not in this diff, so the failure comes from the start commit's tree.
- While working, a first baseline of four browser files (14 failed of 146) was spoiled: I rebuilt the web files during the run. It says nothing about the start commit, and no test was run at the start commit on its own.

## The scan

`timeout -s INT -k 30 600 uv run --locked moxi publishing scan --ci --rev HEAD --from 1bd05abf… .` gave exit code 0. Its output was only uv's build lines and one deprecation warning (`UV_NATIVE_TLS`); it reported no findings. I also read the diff myself: no secrets, paths, addresses or tags.

## Requests on open, before and after (unchanged)

- Modules:
  - Before: `ui.modules`, `ui.checks`, `GET api/checks` (on open and when the tab shows again); `GET api/catalogue` at the desk (on open and when `ui.modules`' `at` changes); `ui.servers` only while ui's row is open.
  - After: the same.
- Settings:
  - Before: `GET api/settings?module=<shown>`, then every other listed module four at a time (again when the tab shows); `GET api/gateway/state` with ui's section and every 30 s while ui is shown.
  - After: the same.
- Shell: no request added.

No line of the diff adds or changes a call to `api(`, `subscribe(`, `gateway(` or a timer.

## What I saw and mended in the pictures

I looked at light and dark shots at 390, 1280, 1440 and 1920 px, with the band shown and hidden; none are committed.

- Modules: a problem whose words take more than one line had its mark centred against all the lines. It now sits on the first line.
- Settings:
  - A control sat 7 px below its label's first line; it is now centred on that line.
  - More's Show sank below the first line of long More words; it now keeps to the first line.
  - The resting Save line now lies on the page's ground.
  - The pick's caret sits 7 px in.
- Left as it is: the core's three-way Clock choice is wider than 340 px, so it wraps inside its own border. Nothing is cut.
- Top line: one edge under the top line, the band and the review line in every state.

## Decisions

| decision | weight | forecloses |
|---|---|---|
| The pages draw their own `.notice` box (same look as the kit's notice), because `<moxi-ui-notice>` takes only text attributes and can't hold a link or visible code with Copy | medium | nothing: once the kit notice takes slotted content, the pages can switch to it |
| `.moxi-page` padding is 0 in each page, since the shell's panel already pads | low | nothing |
| Health shows no mark while no run is kept | low | nothing |
| Rows under a failed Installed read are dimmed and keep their acts | low | nothing |
| The Installed chip shows the number alone | low | nothing |
| The Settings summary leaves out the changed count until every section is in | low | nothing |
| Fields and picks take `--moxi-border-strong` like the kit's own fields; a held field's edge is `--moxi-text-dim`; the switch keeps its `--moxi-text-dim` edge | low | nothing |
| The top line always draws the one edge, so the frame never draws a rule | medium | the frame's own rule and 12 px gap are gone |
| Below a 960 px box Installed drops What it is, and below 600 px Version | low | nothing |
| The band reserves each name's width at 600 with `content: attr(data-text) / ""` | low | nothing |

## Files that matter on Windows and macOS

- `shell.css`: the band's width reserve uses CSS generated content with alternative text. Without alternative text, the plain `content: attr(data-text)` before it applies and the reserve still holds.
- `test_browser_settings.py`: path checks match any separator (`fixture.config\.toml$`, and `os.sep` as before).
- Font metrics differ by platform. The tests compare boxes on one machine, never fixed pixel positions of text, except the top line's 52 and 40 px heights and the field's 36 px.

## Deploy steps

None beyond merging: the built web files are committed. After upgrading the package, a running shell serves the new files on its next start (`moxi ui stop`; the socket starts it again on the next connection). Then reload an open page.

## Notes for the lead

- The kit's `<moxi-ui-notice>` can't hold a link, code or Copy, so both pages draw an equal-looking box themselves. A slot for actions in the kit notice would let them use it.
- The timing test sits at 4 s with no headroom under a loaded 6-worker run on this machine. It passes alone at about half its limit.
- The held-change state of Settings can't be shot by `--ui-shots`: opening the page again raises the leave ask. The render test checks it in place with `check_clipped(page)`.
