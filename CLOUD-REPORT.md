# Build report, stage B25: S4 (second cloud session)

Branch `claude/cloud-build-hd-b25-build-2`, from `a15070b292` (the first cloud builder's
tip, S1 to S3 built; on the lead's computer `8f7ae9eeaa`). One package changes: launcher.
Machine for every run below: a Linux cloud sandbox, 4 cores, Chromium only.

## S4: keys alone, a running agent's Open, the groups left out, a failed read, room, render, words

Commit `23a647092`.

What it built:
- place-model.ts: `OneFacts` gains `outside`, the seats a session this launcher did not
  start holds, each with where sessions shows that session (null where comms' roster names
  none), as `seatRun` gives them. `OneRow` gains `openAt`. A name whose seat is so held, and
  that no launch of this launcher holds, is `running` on every row of the name, and `openAt`
  is that session's place; a launch of this launcher's that holds the name wins
  (`holder`). `groupsShown` draws Agents also for an answer that failed in part (its
  `unread`), and Inbox also when the inbox read failed. `oneGroups` says each failed read in
  its own group: the agents' (`AGENTS_UNREAD`, or the answer's own `unread`) in Agents, the
  projects rows' part of `/api/places`' `unread` in Projects and Topics (before, the whole
  `unread` was shown there, the inbox's part too), the inbox's part in Inbox (`NOTES_UNREAD`,
  `unreadPart`).
- prompt.ts: `#heldOutside` builds `outside` from the seat presets by `seatRun` (the same
  reads the Seat palette makes; the menu's opening reads the launches running now, and that
  read reads `/api/agent-names` and comms' roster). `#placeRow` draws `Open` to `holder`, else
  to `openAt`, else none; `#placeKey`'s Shift+Enter opens the same, and does nothing for a
  running row with neither. The top comment says where Open goes and that Tab goes on.
- README.md: "The box on Home" rewritten for the button in the box and the one menu (groups,
  cuts, search, keys, picks, Open, failed reads, the line above with `From last launch` and
  the preset lists); the later mentions of "the place on the line" in that part now say the
  place picked or the button; the projects and notes rows of the modules table name the
  menu's groups in place of its tabs and `+ New inbox folder`.
- CHANGELOG.md: one entry under Unreleased for the whole stage.

Keys alone: `#placeKey` already moved over every group, picked, took a typed path and closed
with Esc back on the button (slice 3). Nothing in it was missing but Shift+Enter for a session
this launcher did not start; the `more` rows, `Another folder` and `Older ones are in All
agents` are buttons and a link after the find field, so Tab reaches them and Enter presses
them (`#showWhole` and `#anotherFolder` put the caret back in the find field). The arrows
stop at the first and last row; they don't wrap.

Tests:
- web/test/place.test.mjs, new: `a seat a session this launcher did not start holds runs,
  and opens where sessions shows that session`; `a read of the agents that failed in part
  says so in Agents, and the group is drawn for it`; `a failed read of the places says so in
  each group it costs, and the rest stays`. The `one()` facts gain `outside`. Each is red at
  a15070b29: `openAt` is undefined there (`deepEqual` fails on `[true, null, there, ""]`,
  `running` false), Agents is not drawn for an answer with only an `unread`, and Inbox's
  `unread` is "".
- tests/test_browser_home_menu_reach.py, new (beside test_browser_home_menu_agents.py):
  `test_every_kind_of_place_is_picked_with_the_keys_alone_and_reaches_the_preview` over
  project, topic, kept inbox folder, new inbox folder, Scratch, a folder launched in, an
  agent home and a seat agent (Tab to the button, Enter, arrows, Enter, the launch button
  pressed with Enter; a row past a cut reached by Tab to its `more` row);
  `test_a_typed_dir_is_picked_with_the_keys_alone_and_escape_gives_the_focus_back` (also
  `Another folder` by Tab and Enter);
  `test_a_running_agent_opens_its_launch_or_the_session_comms_names_and_is_still_picked`
  (this launcher's launch: Open; a session it did not start: Open to that session, picked
  by Enter puts the seat on, Shift+Enter opens it, nothing previewed);
  `test_a_running_agent_no_session_is_known_for_has_no_open`;
  `test_without_projects_notes_or_comms_the_groups_that_cant_be_filled_are_left_out`
  (Agents and Neither alone);
  `test_a_failed_read_of_the_agents_leaves_every_place_pickable_agent_homes_too` (500 from
  `/api/agents`: the five groups, the line in Agents, the agent home picked and previewed);
  `test_a_failed_read_of_the_projects_is_said_in_their_groups_and_the_rest_is_pickable`;
  `test_the_names_are_long_enough`; `test_a_long_dir_and_a_long_name_cut_off_nothing_and_
  scroll_nothing_sideways` at 390, 1280, 1440 and 1920 (a folder path of 120 characters and
  a seat's name of 120 with no space: the clipped-text check and `ui_width_check` with the
  box, with the menu open and after the agent is picked; at 390 every row and control of
  the menu passes a trial click); and the render test
  `test_the_box_and_its_place_menu_render_whole` (`@pytest.mark.render`: the box, the menu
  open and a search at 390, 1280, 1440 and 1920, light and dark, and at 1280 with Options
  open and the menu over it; `ui_render` on `box/seat/critic`). Red at a15070b29: the
  running and failed-read tests (no Open to the held session, no Agents line for a partial
  answer); the keys, groups-left-out and room tests pass there as well, since S3 had built
  what they check: they are the proof the brief asks for, not a fix.

Runs (Chromium, `-m 'browser or render' -n 2`):
- test_browser_home_menu_reach.py by parts as it was written; then with
  test_browser_home_where.py, _menu_agents.py, _cloud.py and _preset_names.py: 79 passed
  (212 s).
- Node (`node --test` in packages/launcher/web): 733 passed (734 with the mend below). `npm run build`, `npm run
  check`: types and built files match. `ruff check` on the new test and `moxi-dev check
  --only names packages/launcher`: clean (three test names said "folder" and were renamed).

Next: nothing of S4 is left.

## Mends of slices 1 to 3

- `de555dc37`, an agent's own folder beside its preset. Checking that nothing a user could
  pick in the four tabs is missing in the one menu: every row of `menuRows` (Scratch, the new
  and kept inbox folders, the folders launched in, every projects row by kind) has its
  group in `oneRows`, but one. An agent home whose name a seat or a project preset also
  starts, where the seat names no project of its own, was reached only through the preset's
  row; picking that puts the preset on, and its place, which need not be the folder. The
  Agents tab let the folder be picked by itself. Now it is a row of its own under the name,
  after the preset's rows, saying `own folder` (`OWN_FOLDER`), and the cut never parts it
  from them. Node test: `an agent folder whose name a preset starts is a row of its own
  under that name, so it is still picked` (red at 23a647092: no `key:desk-agent` row).
  Node 734 passed; where, menu_agents and menu_reach: 49 passed (118 s).
- `5d2112112`: `placeButton` stood after `placed` in prompt.ts's sorted import list (slice 3),
  which tests/test_keep_sorted.py refused in the whole suite's run (red at a15070b29 too);
  and place-model.ts's `OneFacts` comment cited `agentsRead`, which doesn't exist (the field
  is `agentsFailed`; slice 2), which `moxi-dev check --static`'s refs step refused.
- `fd4fdd5d8`, All agents' pinned-read test. `test_browser_agents.py::
  test_a_pinned_name_past_the_first_read_is_read_once_more_and_stands_first` reads a
  `limit=` out of every request to `/api/agents`; since S3 the box reads `/api/agents` too,
  when it connects and when the menu opens, with no limit, so the regex found none
  (`AttributeError: 'NoneType' object has no attribute 'group'`, line 1053; red at a15070b29,
  green at 4deba3e786). The test now takes the limits of the reads that carry one, the row's
  own; nothing else in it changed. The box keeps the server's default. Passed alone after.
- `0b2cfc706`, the place menu beside Options. test_browser_home_sheet.py::
  test_project_and_place_menus_fit_the_box_beside_options looked for the tabbed menu
  (`[data-menu="where"].tabbed`), and once found by `[data-menu="where"]` it showed the
  fault: the menu opened from the button 600 px wide, so in the 536 px box beside Options
  it ran past the box and under the panel (`assert 600 == 536`, line 256). The brief has
  the sheet's tests green after the page work, and slice 3's run did not reach this file.
  The menu now hangs from the box's left edge, as wide as the box up to 600 px
  (`PLACE_MENU_PX`), set in `#clampMenu`, which runs on each update while a menu is open and
  then keeps it inside the page's edges as before; at 720 px and under it still fills the
  screen. CSS alone could not do it: the box row's `.left` is the containing block (it is
  positioned for the Tools chip's measure), and it is narrower than the box. The test's
  selector is all that changed in it.

## Other faults found in slices 1 to 3, not mended

- `moreWords` says `1 more projects` (and `1 more agents`) for one left out; the note gives
  only plural examples. Light.
- Home's Agents row on the desk (`moxi-launcher-agents`, agents.ts) writes a long name short
  with an ellipsis that hides 87% of a 120-character name, at every width. It is not this
  stage's piece. The room test reads the clipped-text check with that row's entries left out
  (`nothing_cut`), and the render test uses short names, since `ui_render`'s check reads the
  whole page. For the lead to weigh.

## The Tools chip, before and after

Measured with a probe (not kept) on a shell with a project as the place: whether the
`Tools:` chip shows in the box row, Home at 900 px high, at 390, 600, 721, 800, 900, 1000,
1024, 1100, 1180, 1200, 1240, 1280, 1320, 1366, 1400, 1440, 1536, 1600, 1680, 1800, 1920 px.
- Base 4deba3e786: shown at 390, 600, 1000, and 1180 px and up; folded into Options at 721
  to 900 and at 1024 to 1100.
- Now (de555dc37): shown at 390, 600, and 1320 px and up with a project (`proj-a`), 1366 px
  and up with a folder (`~/work/notes`); folded at 721 to 1280 (1320 with the folder).
So it now folds at 1000 and at 1180 to 1280 px as well, the common 1280 included. Nothing
was changed for it.

## Decisions the design left open

- A seat held outside makes its whole name `running`, every row of the name, with the same
  Open: a launch's holder is per name too. Light.
- A name with no seat that a session this launcher did not start holds gets no Open: only
  seats have `seatRun`'s place, as the brief says. Light; forecloses nothing.
- The inbox's failed read is said in Inbox, and Inbox is drawn for it, beside the projects
  rows' in Projects and Topics; the brief named "either answer" (`/api/places` and
  `/api/agents`). Light.
- The pinned test of All agents is mended in the test, not by giving the box's read a
  `limit`. Light.
- The place menu now opens under the button's row from the box's left edge rather than
  from the button: the one way found to keep it inside the box beside Options. Light; the
  lead may look at the render set.
- `New agent` at Agents' heading stays out: Home's Agents row has no address for its form
  (as slice 3 found).

## The runs at the tip

All Chromium, `-m 'browser or render' -n 2`, on this sandbox, as user `checker`:
- Launcher's whole suite without the browser (`pytest -n 2 tests`): 14,832 passed, 10
  skipped, 1 failed (test_keep_sorted.py, mended in `5d2112112`; passed alone after), 582 s,
  at 23a647092 plus the next mend.
- Launcher's whole browser suite in four parts at `5d2112112` with the agents test edit:
  part 1 (agents, project_facts, home_presets, queue, home_menu_reach, start_cost,
  home_preset_names, home_line_seat, home_beside_usage, home_menu_agents) 179 passed, 1
  failed (the agents test, mended); part 2 (home_sheet, home_address, home_child_presets,
  home_running, home_added, phone_running, home_preview, title, home_asks, slot) 175 passed,
  1 failed (the sheet test, mended), 1 error at setup
  (test_browser_home_address.py::test_a_terminal_session_copies_the_resume_and_sends_the_box[24-hour],
  `kit.actor` got a 404 from the page server once; the whole file passed twice after, 60
  and in the last run); part 3 (home_launch, tools, home_where, home_plus, home_title,
  home_panel_feed, home_launch_names, home_steady, components, queue_counts) 143 passed;
  part 4 (home_options, home_launches, home_recent_sessions, home_fill, home_cloud,
  home_name, home_recents, home_agent_names, home_clip, home_band) 124 passed. 472, 682, 483
  and 427 s.
- After the last code change (`0b2cfc706`), every browser file that opens the place menu:
  home_sheet, home_where, home_menu_reach, home_menu_agents, home_cloud, home_options,
  home_title: 133 passed (359 s); home_added, home_address, home_fill, home_launch,
  home_line_seat, home_name, home_presets, home_recents, tools: 197 passed (850 s). The
  other browser files of part 1 to 4 were not run again on it (they don't open the menu).
- test_browser_home_cloud.py passed unchanged; projects' test_browser_opened.py, unchanged:
  17 passed.
- Node: 734 passed. `npm run check`: types and built files match.
- `moxi-dev check --static`: every step passes at `0b2cfc706` but tags, which reads this
  report while it was being written (a slice tag, since worded out); refs failed once on the
  `agentsRead` comment, mended. `moxi-dev check --only lint packages/launcher`: pass.
  `moxi-dev check --only names packages/launcher` and `ruff check` on the changed tests:
  clean.
- Timed tests: none added or changed waits on a time, a process or a socket, so no five
  repeats were run.

## The cloud session

- The notes copy: /home/user/moxi-notes, beside the checkout; 752M, 36,263 files. Its
  clone time can't be told from here. Read: notes/designs/home-design/
  cloud-prompt-hd-b25-build-2.md, cloud-brief-hd-b25-build-2.md, and b25-build.md (its
  headings, and compared with the first builder's CLOUD-REPORT.md: the same text). Not read:
  design.md, lead-notes.md, note-b25.md (the brief carries the lead's note whole), present
  all. Sent to and not in the copy: none of the notes; the lead's helper scripts
  (/home/jpluto/tmp/rl-checks/vm-suite.sh, vm-static.sh, mini2-turn.sh) and the comms log
  the brief cites are not notes, and the work went on without them.
- Could not do here: the moxi rounds commands (claim, next, check, merge-target, finish,
  switch; no switch was added); mini-1, mini-2 and mac-1; the repo-rules commit step
  (commits carry no trailers and end `[skip ci]`); the commit and module-shaping skills
  (CONTRIBUTING.md read in their place: names, comments, keep-sorted lists, the CHANGELOG
  rule; no public surface was added or moved, so module-shaping had nothing to decide);
  Firefox and WebKit; a look at the render set.
- Installed or worked around: /etc/uv/uv.toml `native-tls`, user `checker`, uv and the CA
  bundle copied, tini from apt, Playwright's chromium-1248 and chromium_headless_shell-1248
  linked to the preinstalled 1243 builds (about 2 minutes together); `uv sync` and `npm
  ci` (1 minute). A `uv run --locked` without `--all-packages` re-synced the shared venv
  once while a browser run used it (that run passed); every command after carried
  `--all-packages`. Runs past 10 minutes ran detached with setsid and a log.
- Times (UTC, 2026-12-30): first command 04:53:13; last push about 06:55. Of the two hours,
  about 105 minutes were test and check runs (the browser parts, about 34 minutes; the
  suite, 10; the reruns, 30; the static check twice, 6; the rest smaller).
- Tokens: taken 06:51:20 from this session's transcript, once per message id: input 295,
  cache read 31,418,572, cache creation 256,665, output 91,885, 157 requests.

## Hand-in

state: done
left: none
owed: launcher's whole browser suite at the tip on the lead's computer, at -n 2 for at least 1,200 s: cd packages/launcher && uv run --locked --all-packages pytest -m browser -n 2
owed: every test_browser_home_*.py with test_browser_tools.py at -n 4: cd packages/launcher && uv run --locked --all-packages pytest -m browser -n 4 tests/test_browser_home_*.py tests/test_browser_tools.py
owed: moxi rounds check moxi/home-design B25 --wait (the scoped check in the cloud)
owed: Firefox and WebKit runs of the changed browser files: cd packages/launcher && uv run --locked --all-packages pytest -m 'browser or render' --ui-browser firefox tests/test_browser_home_menu_reach.py tests/test_browser_home_where.py tests/test_browser_home_menu_agents.py tests/test_browser_home_sheet.py tests/test_browser_agents.py (and the same with --ui-browser webkit)
owed: the render set and a look at it: cd packages/launcher && uv run --locked --all-packages pytest -m render --ui-shots <dir> tests/test_browser_home_menu_reach.py tests/test_browser_home_title.py; then look at the box, the menu, the search and Options with the menu at 390, 1280, 1440 and 1920, light and dark, against the brief's words (the menu now hangs from the box's left edge)
owed: Windows (mini-2) and macOS (mac-1) runs of the changed files, which hold the same there: cd packages/launcher && uv run --locked --all-packages pytest -m 'browser or render' tests/test_browser_home_menu_reach.py tests/test_browser_home_where.py tests/test_browser_home_menu_agents.py tests/test_browser_home_sheet.py tests/test_browser_agents.py tests/test_browser_home_launch.py tests/test_browser_home_fill.py tests/test_browser_home_presets.py tests/test_browser_home_name.py tests/test_browser_home_recents.py tests/test_browser_home_options.py tests/test_browser_tools.py tests/test_browser_home_address.py tests/test_browser_home_added.py tests/test_browser_home_line_seat.py tests/test_browser_home_title.py tests/test_browser_home_agent_names.py tests/test_browser_home_child_presets.py tests/test_browser_home_plus.py tests/test_browser_home_preset_names.py tests/test_browser_home_preview.py; and cd packages/launcher/web && node --test (the place menu's browser files skip off Linux)

Every slice of B25 is built: S1 to S3 by the first cloud builder (7a7fce252, 663720038,
2e422d247), S4 here in 23a647092, with four mends of slices 1 to 3 in de555dc37,
5d2112112, fd4fdd5d8 and 0b2cfc706. Nothing is in the tree uncommitted but this report.
No switch was added and there is no deploy step. For the lead to weigh: the Tools chip now
folds into Options at 1000 and at 1180 to 1280 px where it showed before; Home's Agents row
writes a 120-character name short with an ellipsis; `1 more projects`.
