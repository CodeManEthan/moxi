effort: high

# Home pins: report

Start commit: da5c1c2927b5e7ad3dc65faf9569efd374fdb1fa ("Merge branch 'listed-fixes-red-tests'").
Branch: claude/cloud-hd-b16-home-pins. Build commit: the one before this report.

## Could not be built

- The phone's Projects row in the pinned order. Through the gateway, ui's Home seats only `log`
  sections, and the projects page and routes are not on the gateway ("projects's panel did not
  load"), so there is no Projects row on the phone to order. The component still subscribes to
  pins on the gateway and would take the pinned order if it were seated there; what is shown and
  tested is that the phone draws no pin control and changes no pin
  (`test_through_the_gateway_home_draws_no_pin_control_and_the_pins_stay`).

Everything else in the text is built.

## What was built, file by file

### launcher

- `web/src/agents-model.ts`: `PIN_KIND = "agent"`; `pinnedNames(pins)`; `rowOrder(agents, pins)`
  puts the agents named by pins of kind `agent` first, in the pins' order, matched on the exact
  name, then the rest in `ordered(agents)` order (`ordered` is unchanged); `widerRead(value, pins,
  limit, asked)` gives one wider read (limit + `more`) when a pinned name is missing and `more > 0`,
  and none again for the same set of pinned names; `PIN_IT = "Pin it to Home"`;
  `pinFailedWords(saved, text)`. Top comment rewritten.
- `web/src/agents.ts`: calls `pins` on connect and ends it on disconnect (not on the gateway, where
  the row already draws nothing); holds the first tiles until both the pins and the read are in, at
  most 500 ms after the read (and within that, the wider read); pin changes reorder the tiles at once
  with tiles keyed by name and focus put back on the same tile after the re-render. All agents rows
  carry `<moxi-ui-pin own kind="agent" key=NAME label=NAME>` beside the name; the row sets
  `--moxi-pin-shown: 1` on hover and focus-within; helpers get none; the table keeps today's order.
  New agent has the checkbox `Pin it to Home`, ticked on open, disabled while saving, above the
  buttons; after a `saved` outcome it calls `pin("agent", name, name)` (also when the form was
  closed meanwhile); a refused or unknown save pins nothing; a refused pin keeps the saved words and
  adds the pin's words. Tiles have no control. Top comment rewritten.
- `web/test/agents.test.mjs`: unit tests listed below.
- `tests/test_browser_agents.py`: browser tests listed below; an autouse fixture unpins the
  fixture agents after each test.
- `src/moxi_launcher/web/agents.js`, `project-facts.js`, `build-stamp.txt`: rebuilt by `npm run build`.
- `README.md`, `CHANGELOG.md` (Unreleased).

### projects

- `web/src/home-projects-model.ts`: `PIN_KIND = "project"`; `pinnedFirst(tiles, pins)`;
  `homeProjectsView(..., pins = [])` orders pinned first, then `projectTiles` order. Top comment.
- `web/src/home-projects.ts`: calls `pins` on connect (also on the gateway) and ends it on
  disconnect; same first-draw hold (500 ms after the read); tiles keyed by project key with
  `repeat`; focus put back after re-render. Top comment.
- `web/src/page.ts`: the first cell of each list row (projects and Earlier) carries
  `<moxi-ui-pin own kind="project" key=KEY label=KEY>` after the name; the row shows it on hover and
  focus-within. Folder rows and the removed project's line get none; the add form has no checkbox.
- `web/test/home-projects.test.mjs`, `tests/test_browser_list.py`,
  `tests/test_browser_home_projects.py`: tests listed below.
- `src/moxi_projects/web/home-projects.js`, `page.js`, `build-stamp.txt`: rebuilt.
- `README.md`, `CHANGELOG.md` (Unreleased).

Nothing in packages/ui, no route or Python source changed, no `pin_kind` declared. No source file
was touched beyond the ones the text named (the built files and `project-facts.js` are build output).

## Where the control stands, and why

- All agents: in the name cell, right after the name, 4 px apart so the focus ring doesn't touch the
  name. Measured: beside the name the column widths stay exactly as without it
  ([406,124,186,239,139] px at 1280), while a control in the actions cell changed them
  ([361,111,166,213,244]).
- Projects list: in the first cell, after the name, pushed to the cell's end. The Project column is
  fixed (about 164 px), so names longer than about 60 px wrap beside the control (for example
  "delta.web" breaks across two lines). The text asks for the control beside the name and lets a long
  name wrap, so it was kept; the clip checks pass.

## Home's requests

At start and at the end, with 0 pins and with 5 pins: the same set of HTTP request paths, the same
number of reads of the row's own route (`/m/launcher/api/agents`, `/m/projects/api/projects`), and no
request to ui's pin routes. The push stream's topics gain `ui.pins` once (the stream may reopen as the
topic joins). A wider agents read happens only when a pinned name is missing and `more > 0`, once per
set of pinned names.

## New user-visible sentences

- `Pin it to Home` (New agent checkbox).
- On a refused pin after a save: `<the saved words> <the pin's words>`, one line.

All other words (Pin, Pinned, Pin <name>, Unpin <name>, the toast) are ui's control's own.

## Tests added and what each proves

launcher, `web/test/agents.test.mjs` (630 pass):
- "with no pin the row's order is today's": rowOrder with no pin equals `ordered`.
- "a pinned agent stands first, then the rest as today".
- "several pinned agents stand first in the pins' order, not today's".
- "a pin of an agent the answer doesn't hold, or of another kind, or written otherwise, is passed over".
- "more pins than fit: the row shows the first pinned as far as it fits".
- "a pinned name the read left out asks for one wider read that takes in every name left out": one
  read per pin set, a new set asks again, limit = limit + more.
- "New agent's box pins the saved agent, and a refused pin leaves the agent saved": `PIN_IT` and
  the composed words.

launcher, `tests/test_browser_agents.py`:
- `test_agents_pinned_in_all_agents_stand_first_in_the_row_in_the_order_pinned`: pin by mouse and by
  keyboard, order follows pins, survives a reload, unpinning restores today's order.
- `test_the_helpers_get_no_pin_and_the_tiles_none`: helpers and tiles have no control; Pin is quiet
  off the row.
- `test_a_pin_made_in_one_tab_moves_the_tile_in_another_and_its_focus_stays`.
- `test_pin_it_to_home_ticked_pins_the_new_agent_and_unticked_does_not`.
- `test_the_box_cant_change_while_a_save_is_out`.
- `test_a_refused_save_pins_nothing`.
- `test_a_refused_pin_leaves_the_agent_saved_and_says_both`.
- `test_home_makes_as_many_requests_with_five_pins_as_with_none`.
- `test_a_pinned_name_past_the_first_read_is_read_once_more_and_stands_first`: 205 log-only names;
  reads are limit 200 then exactly one 206; All agents lists 206 rows.
- `test_all_agents_with_a_long_name_and_a_pin_cuts_off_no_text` (light, dark; 390, 1280, 1920).

projects, `web/test/home-projects.test.mjs` (219 pass): the same five order rules as for agents
(no pin, one, several, missing/other kind/written otherwise, more than fit).

projects, `tests/test_browser_list.py`:
- `test_a_project_is_pinned_and_unpinned_by_mouse_and_by_keyboard_and_its_row_stays_shut`: Enter
  and Space, focus stays, the row doesn't open, the list order is unchanged.
- `test_a_removed_projects_line_has_no_control`.
- `test_the_earlier_projects_rows_have_the_control_and_the_rows_that_are_no_project_none`.

projects, `tests/test_browser_home_projects.py`:
- `test_a_project_pinned_in_the_list_stands_first_on_home_after_a_reload`.
- `test_a_pin_from_another_tab_moves_the_tile_at_once_and_its_focus_stays`.
- `test_a_pin_of_a_removed_project_draws_nothing_and_stays`.
- `test_more_pins_than_fit_show_the_first_pinned_and_another_kind_none`.
- `test_home_makes_as_many_requests_with_five_pins_as_with_none`.
- `test_through_the_gateway_home_draws_no_pin_control_and_the_pins_stay`.
- `test_the_list_with_a_long_name_and_a_pin_cuts_off_no_text` (light, dark; 390, 1280, 1920).

Red without the rule: with the pinned-first ordering switched off, 8 launcher and 5 projects Home
tests failed; restored and rebuilt afterwards.

## Tests whose claims changed

- launcher `test_the_keyboard_alone_gets_through_the_form`: one more Tab stop (`Pin it to Home`)
  between the last radio and Save.
- launcher `test_all_agents_with_data_cuts_off_no_text_at_any_width`: pins `planner` first, so the
  render includes a pinned control.
- projects `test_the_projects_page_with_data_cuts_off_no_text`: pins `kestrel` and expects
  "Unpin kestrel".

## Suites

| Suite | Pass | Fail | Skip | Wall |
|---|---|---|---|---|
| launcher listed browser suites (agents, project facts, contract, keep sorted, declare guard, page) | 218 | 0 | 0 | 170.6 s |
| projects listed browser suites (home projects, list, opened, page, contract) | 231 | 1 (see failures) | 0 | — |
| launcher units, part 1 | 4708 | 0 | 7 | 131 s |
| launcher units, part 2 | 4588 | 0 | 0 | 113 s |
| launcher units, part 3 | 4397 | 0 | 2 | 97 s |
| launcher browser tier | 392 | 0 | 0 | 715 s |
| projects units | 834 | 0 | 7 | 17 s |
| projects browser | 160 | 0 | 0 | 116 s |
| launcher web tests | 630 | 0 | 0 | — |
| projects web tests | 219 | 0 | 0 | — |
| `npm run build` + `npm run check` | 13 packages, types and built files match | | | |
| `moxi-dev check --static` | exit 0 | | | 188.9 s |
| `moxi-dev check --only lint` | exit 1: `packages/moxi-dev/tests/test_kit.py:960 DEP001 '_wmi'`, not in this work's files; all import contracts kept | | | |

Five runs under `-n 2` (final code):
- launcher pin tests: 13 passed each run; 69.9, 69.0, 64.7, 63.8, 64.6 s.
- projects pin tests: 14 passed each run; 22.3, 20.8, 21.2, 20.3, 22.1 s.

## Failures and causes

- projects `test_home_makes_as_many_requests_with_five_pins_as_with_none` failed once under load:
  it bounded the number of push-stream opens (3 seen). The stream may reopen when a topic joins, so
  the test now compares the topics of the last push stream. Passed after.
- launcher `test_home_makes_as_many_requests_with_five_pins_as_with_none` failed 3 times in early
  five-run sets: another row's read (recents) came twice rather than once, depending on timing. The
  test now compares the set of request paths and the count of the row's own read. Passed in all
  final runs.
- `moxi-dev check --static` names (MX3) flagged a name and a test name holding a forbidden word;
  renamed. Lint flagged a direct `moxi_ui` import in a projects test; replaced by
  `pytest.importorskip`.

## Choices

| Choice | Weight | Forecloses? |
|---|---|---|
| All agents control beside the name (keeps column widths, measured) | minor | no |
| Projects list control after the name, at the cell's end; long names wrap beside it | minor | no |
| Agents row doesn't subscribe to pins on the gateway, where it draws nothing; projects row does | minor | no |
| `Pin it to Home` placed directly above the buttons | minor | no |
| One wider read per set of pinned names (the mark is the sorted names) | minor | no |
| While the first draw is held: agents row draws no tiles, projects row draws nothing; the hold also waits for the wider read within the 500 ms | minor | no |
| The request-count tests compare request paths and the row's own read count, not push-stream opens or other rows' re-reads | minor | no |
| Refused pin words: saved words, a space, the pin's words, on one line | minor | no |

## ui version

The calls `pins`, `pin`, `unpin` and `<moxi-ui-pin>` are under ui's Unreleased; ui is at 0.2.10, so
the first ui release with them is the one after 0.2.10. Version numbers and requirement floors were
left alone; launcher and projects need that release.

## Deploy steps

None beyond releasing ui with the pins together with or before launcher and projects.

## Scan

`timeout -s INT -k 30 600 uv run --locked moxi publishing scan --ci --rev HEAD --from da5c1c2927b5e7ad3dc65faf9569efd374fdb1fa .`
run after this report was committed; its exit code is in the final message.

## Notes for the lead

- The phone's Projects row can only take the pinned order once ui seats more than `log` sections on
  the gateway; the component is ready for it.
- The 164 px Project column makes names longer than about 60 px wrap beside the control; a wider
  column would be a list layout decision outside this work.
- The lint failure on `_wmi` is in packages/moxi-dev and was there at the start commit.
