effort: high

# Git hooks and Loadout on the ui kit

- Start commit: `8c58dbb71f5bf6d5d8cf48a9b11cd85edf326edb` (Merge branch 'activity-more-tools').
- Branch: `claude/cloud-uip-b8-hooks`.
- Build commit: `55fb345fb98147cc1352848539f9084fb2d465c4`, one commit.
- Nothing was added to or changed in `packages/ui`.
- `project-facts.ts`, `facts-model.ts`, `facts-reads.ts` and `drift.ts` are untouched in both packages.

## What was built, file by file

### repo

- `web/src/rows-model.ts`
  - Each row now has `state` (`{mark, words, need}`):
    - a need takes the `yours` mark with heavy words;
    - "can't be read" takes the failed mark;
    - a gone folder, "no hooks", "not in the list" and a repo with every piece off take the off mark;
    - a piece on with nothing to say is done, "in place".
  - Each row has `latest` (news that is no need, joined " · ") and `note` (a need's news). No news is lost or said twice.
  - The projects with no hooks are rows under `No hooks`. `noHooksShown` gives five rows, then "N more" behind Show.
  - `headerOf` gives the summary:
    - with no item, the verdict's words, with the done mark for "Every repo runs its hooks.";
    - otherwise "N repos · M pieces".
  - `COLUMNS` holds Repo, Pieces, State, Latest and Act, with their drop order: Latest first, then Pieces.
  - `noHooksActs` is gone, and `lead` became `latest` plus `note`.
- `web/src/page.ts`
  - New top comment and `static styles = [kitStyles, STYLES]`.
  - The page is `section.moxi-page`.
  - Header: `h1` "Git hooks", the summary with "read <time>", and `Add a repo` (add icon) only where acts are offered. It opens today's panel at the top of Repos.
  - Waiting notice: one box drawn by the page, not `<moxi-ui-notice>`.
    - First line: the plain `yours` mark (when heavy) and the verdict at 600.
    - Then every item, split by hairlines, with its three lines, time, Show and Copy/Refresh. Warnings past five stay folded behind Show.
    - With no item, only an act whose place is gone (`HOOKS_END`) keeps a box.
  - Repos: `role="table"` named by its heading. One `<moxi-ui-row layout="table">` per repo, with cells Repo, Pieces, State, Latest and Act (`slot="cell"`, `role="cell"`, one per column, an empty one still there).
    - The chevron is `toggles` only where a row opens. A confirm under a closed row is a row of one cell across all columns.
    - The `No hooks` heading row shows the project icon, its words and its count, then five rows and the "N more" line with Show/Hide.
  - Pieces is its own section and box.
  - States: "Reading…"; a failure notice for a failed read and for the listing's error, with the last value dim under a failed read; `<moxi-ui-empty>` "No repo has a hook yet." with Add a repo; the unknown-address dim line at the foot.
- `web/test/rows-model.test.mjs`: tests for:
  - the news split;
  - `No hooks` rows with five and with seven (folded and all);
  - every State case;
  - the header with and without a need;
  - the columns.
- Browser tests in `tests/`:
  - `test_browser_page.py` has new tests; see "Tests".
  - `test_browser_small.py`, `test_browser_whole.py`, `test_browser_questions.py`, `test_browser_acts.py` and `test_browser_pushing.py` changed only where the drawing made them untrue:
    - old row attributes became cells and `note`;
    - row counts went from 5 to 6, since a project's repo with no hooks is now a row;
    - the heading list now includes "Git hooks";
    - "no heading" became the `h1`;
    - the listing's error is a notice.
  - `repo_page_kit.py` gained `cell()` and `chevron()`.
- `times-pending.txt`: one stale row removed. Its line was rewritten and no longer shows a time.
- `README.md` and `CHANGELOG.md` (bullet at the top of `## Unreleased`).
- Built files:
  - `src/moxi_repo/web/page.js` and `build-stamp.txt`;
  - `project-facts.js`, which changed only by the minifier's renames because it bundles the shared model. Its source is untouched.

### loadout

- `web/src/shelf-model.ts`:
  - `shelfTables`:
    - Yours always, the global row counted in it;
    - From modules, with a group per module;
    - Held by projects, with a group per project;
    - strays.
  - `rowCells` gives a row's cells. Kind is filled for a skill too, and Note is the harness note plus "Not committed yet".
  - `globalCells` gives "Off" or "N harness forms".
  - `summaryOf` gives "N items · N placements need you · N for Claude Code alone"; a part with zero is left out.
- `web/src/page.ts`
  - New top comment and `static styles = [kitStyles, STYLES]`.
  - The pane and everything in it stay as they were.
  - The list slot is `.shelf-list.moxi-page`:
    - Header first: `h1` "Loadout", the summary, `Add…` (desk only, add icon) and `Settings › loadout` as a quiet link.
    - The project line, while narrowed.
    - The note box ("This page") and a failure notice for a manifest that can't be read.
    - The needs box: the `yours` mark and the verdict at 600 (the done mark with none), each problem, Install all as today, and "The other N…".
    - The kept-lines box.
    - Folder, a section with its box. "List it…" is a small bordered button.
    - The toolbar: Find, Show, Unused and Claude only (buttons with `aria-pressed`), and the sort, which also shows on a phone. The legends are under it.
    - One section per shelf table: heading, count chip, and one box holding `role="table"` with labels.
      - Yours starts with "Global instructions".
      - Module and project groups are `role="rowgroup"` with a `.moxi-group` heading row.
      - `data-shelf-section` stays on what holds each section's, module's and project's rows.
    - The outside-loaded skills are a plain list in a box.
  - Each row is `<moxi-ui-row layout="table" toggles tabindex="-1">` with cells Item (name, plus a dim second line of kind and note for the narrow list), Kind, What it does, Note, Changed and, with usage, Loads.
    - The row's `open` follows the pane's item.
    - The chevron or a press on the line opens the item in the pane. While open, it says "Close <name>" and closes through the frame's `requestClose()`.
    - The row's own opened part is one dim line (what it does · changed …), or none when it has neither.
  - Keys:
    - `j` and `k` focus the row hosts.
    - Enter on a row opens it, or closes the pane it opened, through a key→address map.
    - `frame.show(row)` returns the focus to the row when the pane closes.
  - A read that fails after one that didn't is now a failure notice over the last shelf, which stays dim and `inert` (no acts). Before, it was a dim foot line.
- `web/test/shelf-model.test.mjs`: tests for:
  - the tables and groups;
  - a row's cells for each kind, and the global cells;
  - the header's counts.
- Browser tests:
  - `tests/test_browser_shelf.py` and `tests/test_browser_small.py` have new tests.
  - Existing tests moved to the row helpers: the Settings link test now reads the header, and the retired-address scroll checks the group heading row.
  - `test_browser_use.py` and `test_browser_drift.py` changed where the drawing made them untrue. The page now has one `h1`, "Loadout", so the drift test was renamed to say so.
  - `page_kit.py` gained `shelf_row()` and `chevron()`.
- `README.md` and `CHANGELOG.md`.
- Built `src/moxi_loadout/web/page.js` and `build-stamp.txt`.

### Page styles beyond the kit

All of these use `--moxi-*` tokens and no literal colour.

- Git hooks:
  - the verdict line;
  - the hairline item list in the box;
  - the confirm row across all columns;
  - the "N more" row;
  - the dim last value under a failed read;
  - the column templates and their container queries;
  - the opened row's lines, carried over.
- Loadout:
  - the boxes' line padding and hairlines;
  - the toolbar's field heights;
  - the pressed-filter look on `--moxi-selected-soft`;
  - the shelf's column templates, the container queries (959/839/719 px, inside `@media (min-width: 721px)`) and the pane-open narrow form;
  - the open row on `--moxi-selected-soft`;
  - the row focus outline;
  - the dimmed lens rows;
  - the dim stale shelf;
  - the pane's own styles, kept as they were.

## Requests on open: before and after

No `api(` call was added or moved in either page, and no timer changed.

- Git hooks, before and after: `/api/repos` on open, when the tab is shown again, every 60 s, and after acts.
- Loadout, before and after: `/api/view`, `/api/folder`, `/api/items` and `/api/kept`. With usage, at the desk, also usage's `/api/skill-loads` and `/api/status`, and `/api/pass` when the count is old.

## Tests and what they prove

The model tests import names that did not exist at the start, and the browser tests look for parts the old drawing does not have. So they cannot pass on the start commit. I did not run them against the start commit to show the failure.

### Git hooks (`tests/test_browser_page.py`)

These run on their own shell, which holds:
- the five seeded repos;
- a long-named repo with a closed piece that refuses every commit;
- atlas-api as a project's repo;
- seven projects with no hooks.

| Test | What it proves |
|---|---|
| `test_the_page_stands_in_the_kits_frame_with_its_header_and_one_table` | The page is `.moxi-page` at no more than 1200 px, with the `h1`, the summary and Add a repo. There is one table named Repos with column headers Repo, Pieces, State, Latest, Act and Open, and every row has five cells. `No hooks` shows 7, five rows and "2 more"; Show draws all seven. |
| `test_two_needs_and_a_warning_are_one_box_with_one_diamond_and_every_fix_shown` | Two or more needs and a warning (the warning added to `/api/repos` by a route fake) are one box with one `yours` mark, the verdict in heavy words, and every need's fix visible without a press. |
| `test_the_chevron_opens_the_row_in_place_and_an_act_does_not` | The chevron's name and `aria-expanded` follow it ("Open …" and "Close …"). A press on the line opens the row. Refresh in the act cell leaves the row closed. A no-hooks row has no chevron, and its Add opens the add panel, not the row. |
| `test_at_a_phones_width_a_row_is_a_card_with_its_labels_and_every_fact` | At 390 px the cells stack with one left edge, the labels "Pieces" and "State" show, the problem line is there, and nothing scrolls sideways. |
| `test_no_text_is_cut_with_long_names_and_a_row_open` | `check_clipped` passes at its four widths with the long repo's row open. |
| `test_rows_of_every_kind_and_state_cut_off_no_text` (`@pytest.mark.render`) | `ui_render` of the page closed, then with the long repo opened by its address. |

### Loadout

| Test | What it proves |
|---|---|
| `test_the_page_stands_in_the_kits_frame_with_its_header_and_a_table_per_section` | Kit frame, `h1`, summary, `Add…` and the Settings link. The Yours table has headers Item, Kind, What it does, Note, Changed … Open, and the global row first. Every row has one cell per column. Held by projects has the atlas-api heading row and two rows. A skill's cells are kind, first sentence and note. |
| `test_the_chevron_opens_the_item_in_the_pane_and_closes_it` | The chevron opens the pane; the row's `open`, `aria-expanded` and name follow, and the opened line shows. The chevron closes the pane. A line press opens the item and writes the address. A filter press works and opens nothing. |
| `test_j_k_enter_and_escape_work_by_keyboard_alone_and_the_focus_comes_back` | By keyboard alone: `j`, `j`, `k` move the focus; Enter opens the pane on that row; Escape closes it and the focus is back on the row; Enter and Enter open and close again, with the focus kept. |
| `test_no_text_is_cut_with_long_names_and_with_the_pane_open` | `check_clipped` passes with a long name, a long description, a long unlisted file and three problems. It passes closed at four widths, with the long skill's pane open at the three desk widths, and with a hook's pane open at all four. |
| `test_every_section_and_the_open_pane_cut_off_no_text` (`@pytest.mark.render`) | `ui_render` of every section, including a stray, then a second `ui_render` call with the pane open (`item/user/hook/guard-rm`). |
| `test_at_a_phones_width_a_row_is_a_card_with_its_labels_and_every_fact` (small install) | At 390 px the cells stack, the labels "Kind" and "Changed" show, every fact is there, the sort shows, and nothing scrolls sideways. |

## Suites

All runs were on Linux, as a non-root user with umask 022 and `UV_PYTHON=3.12`, each in its own package folder.

| Run | Result | Wall time |
|---|---|---|
| repo web (`npm test`) | 118 pass, 0 fail | about 1 s |
| loadout web (`npm test`) | 188 pass, 0 fail | about 1 s |
| `npm run check` | 13 packages: types and built files match | |
| repo `pytest -m browser -n 4` | 75 passed, 10 skipped | 192 s |
| loadout `pytest -m browser -n 4` | 60 passed | 163 s |
| repo whole suite (default tiers, `-n 4`) | 830 passed, 2 failed, 28 skipped | 301 s |
| loadout whole suite (default tiers, `-n 4`) | 739 passed, 3 skipped | 25 s |
| `moxi-dev check --static` | exit 0 | 259 s |
| `moxi-dev check --only lint` | exit 1: only `packages/moxi-dev` `tests/test_kit.py:960` DEP001 `_wmi` (known, not mine) | |

The browser runs include the render tests.

### Timing test, five runs under `-n 2`

`repo tests/test_cost.py`:

| Run | Result |
|---|---|
| 1 | 2 failed, 1 passed |
| 2 | 1 failed, 2 passed |
| 3 | 2 failed, 1 passed |
| 4 | 1 failed, 2 passed |
| 5 | 1 failed, 2 passed |

## Failures and causes

- repo `test_cost.py::test_the_runner_imports_only_its_own_two_modules_and_the_standard_library` fails on every run here. This machine's system Python loads `apport_python_hook` from `/etc/python3.12/sitecustomize.py`. The hook runner and its imports are not in this change.
- repo `test_cost.py::test_the_runner_imports_in_under_10_ms` failed in 2 of 5 runs under `-n 2` (medians around 11–12 ms on this machine). It is a timing test of the runner, not in this change.
- The 10 repo browser skips and 28 whole-suite skips need git 2.54 or later; this machine has 2.43.
  - Some skipped tests hold lines I changed. Those lines follow the same pattern as passing tests (state cell, pieces cell, `note`), but this machine has not run them:
    - `test_browser_questions.py` at lines 93–98, 158–160, 230–233, 311–313 and 328;
    - `test_browser_acts.py` at lines 71–73, 123–125 and 171–173.
  - The loadout skips are Windows and pwsh only.

## Pictures

Shot with `--ui-shots` (not committed): 390, 1280, 1440 and 1920, light and dark at 1280, with the band shown and hidden.
- Git hooks: closed, and with the long repo open.
- Loadout: closed, and with the pane open.

What I saw:
- Git hooks:
  - The header has its counts, read time and Add a repo.
  - One needs box: a diamond, "3 things need you", and three items with their commands wrapping.
  - The Repos table: the long name wraps in Repo; State shows the diamond and heavy words, the green done mark and "in place", or the off ring and "no hooks"; the problem line "lint broke at …" has its icon.
  - The `No hooks` heading row shows 7, then five rows with Add and "2 more · Show".
  - Pieces is its own box.
  - Dark is the same with the tokens. At 390 px every row is a labelled card, and the commands wrap.
- Loadout:
  - The header has its counts, `Add…` and the Settings link.
  - The needs box shows the diamond, the verdict, three problems, Install all and "The other 27…". Folder is a box with its files and List it….
  - The toolbar wraps. Yours and Held by projects (with its heading row) are tables with Item, Kind, What it does, Note and Changed; Loaded, but not in your loadout is a table too.
  - With the pane open, the list keeps Item, the chevron and the dim kind · note line, and the open row is tinted.
  - At 390 px the rows are cards with "Kind" and "Changed" labels.

Mended after looking:
1. "List it…" wrapped one letter per line in the narrow list. It is now `flex: none`.
2. An opened row with no description or date repeated its kind. It now draws no line.
3. Kind was too narrow for "permission rule". It went from 112 px to 128 px.

## Open decisions, by weight

1. **(medium)** With the pane open at 390 px, the kit's `Read it as` tabs scroll sideways for an item with four harness forms (a skill, agent or global). `check_clipped` reports them. This is `<moxi-ui-tabs>` in `ui`, which I was told not to change, inside the pane, which was to stay as it is. The tests check that pane at the desk widths and check a hook's pane, which has no tabs, at all four widths.
2. **(medium)** On Loadout, a read that fails after one that didn't is now a failure notice over a dim, `inert` shelf. Before, the same words were a foot line under a live shelf. `inert` takes every act away, opening rows included, until the next good read. This follows the brief's state rule.
3. **(low)** `Settings › loadout` now stands once, in the header. It is no longer on the Yours heading or the Folder line. The link, its address and its words are unchanged.
4. **(low)** Loadout rows have no per-row act, so "an act press doesn't open the row" is shown with the toolbar's filter. On Git hooks it is shown with Refresh and Add.
5. **(low)** The needs boxes keep a visually hidden `h2` ("Hooks", "What needs you") so the headings list and screen readers still find them.
6. **(low)** The Git hooks summary uses the verdict's words only when there is no item. With warnings alone it shows the counts.
7. **(low)** A Loadout row opened with neither a description nor a date shows the kit row's empty opened band, about 20 px.
8. **(low)** The Git hooks kit tests went into `test_browser_page.py` rather than `test_browser_small.py`, on their own shell, which has every kind of row.

## Which files matter on Windows and macOS

- Both packages' browser files (`tests/test_browser_*.py`) skip off Linux. That is the existing mark, which says the Windows and macOS browser runs are owed.
- These run on every OS and are the ones that matter there:
  - the web suites (`web/test/rows-model.test.mjs`, `web/test/shelf-model.test.mjs`) under node;
  - the built `page.js` files;
  - the Python suites, which this change does not touch.

## Deploy

- Nothing beyond the usual release of `moxi-repo` and `moxi-loadout`. The built web files are committed.
- No version, floor or interface changes.

## Notes for the lead

- 28 files changed in the build commit: the 15 listed in the brief plus built files, the two packages' test kits, the test files the drawing made untrue, and repo's `times-pending.txt`.
- Scan and push results are in the final message of the session.
