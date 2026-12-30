# Build report: the place menu in Home's box (stage B25)

Branch `claude/cloud-build-hd-b25`, from `4deba3e786c73e6bd26651a0b2cd5288feddd501` (the
brief's base `793369dd` is its ancestor; no slice of this stage was on it). One package
changes: launcher. Machine: a Linux cloud sandbox, 4 cores, Chromium only.

## S1: the preset lists found by their item alone

Commit `7a7fce252` (tests only). `.where ` taken off `.where [data-item=...]` in the eleven
files: test_browser_home_added, _address, _agent_names, _child_presets, _fill, _line_seat,
_plus, _preset_names, _presets, _preview, _sheet. Nothing else changed in them.

Tests: those eleven files, `-m browser -n 2`: 213 passed (993 s). The page was the base's,
except that the built prompt.js was rebuilt mid-run with the S2 model's new functions, which
the page did not call yet.

Next slice: nothing.

## S2: the menu's model

Commit `663720038`. place-model.ts gains the one menu's model beside the tabbed one, which
the page still drew: `GROUPS` (Agents, Projects, Topics, Inbox, Neither), `groupsShown`,
`oneRows`, `oneGroups`, `oneOrder`, `oneMiss`, `moreWords`, `nothingMatches`, the words
(`FIND_ONE`, `TYPE_PATH`, `ANOTHER_FOLDER`, `OLDER_AGENTS`, `NEW_INBOX_ONE`,
`FOLDER_MISSING`, `NEEDS_FIX`) and the types `AgentPick`, `AgentOn`, `OneFacts`, `OneRow`,
`GroupView`. prompt-model.ts gains `placeButton` and `AGENT_OR_PROJECT`, the button's face.

Tests: web/test/place.test.mjs gains ten tests (the groups and their order; each group's
kind; Agents' cut of four names with the rows of one name never parted and `10 more agents`;
the other groups' cut of three with the row in force kept and `6 more projects`; a search
over all groups with no cut and the no-match line; a typed path with `/`, `~`, `C:\` and
`D:/`, offered first under Neither; an agent folder with its agent, without one and with no
agents answer; two seats, two project presets and a seat beside a project preset under one
name, each a row that says which; the pick an agent row makes, `needs a fix`, `folder
missing` and the tick; a running agent). prompt.test.mjs gains the button's face. Each is
red at the base (the functions don't exist there: the import of `oneRows`/`placeButton`
fails). Node: 738 passed. `npm run check`: types and built files match. Browser, the old
menu still drawn: test_browser_home_where.py and _launch.py, 67 passed.

Next slice: the page wires `oneRows`/`oneGroups`; `placeButton` names the place.

## S3: the button in the box and the one menu

Commit `2e422d247`. prompt.ts: the place leaves the line above the box for a button
in the box after the harness and model chip (`.where` wrapper with `data-word`, button
`.face` with ui's icon, `aria-label` `Where it works: …`, `aria-expanded`, `title` the whole
path). The line above is `.above`, holding the project preset's trigger, `From last launch`,
the seat preset's and the child presets' triggers, and is not drawn while none is. The menu
is one list under headings, find field `Find an agent or a place, or type a folder path`,
each group cut with a `N more …` row, `Another folder` at Neither's foot (`Type a folder
path`), `Older ones are in All agents` where `/api/agents` left names out, the no-match line,
a failed read's line in its group. `/api/agents` is read when the piece connects and each
time the menu opens. An agent row's pick: a seat as its palette's pick; a project preset
with its place under the row's name (held as a name address's is); an agent's own folder
with its name; a name only the log knows by `again`'s box address; else the name alone;
another agent's seat or preset comes off. A `folder missing` row can't be picked. The tabs'
code goes from place-model.ts (`TABS`, `TAB_WORDS`, `FIND_WORDS`, `tabOf` made private,
`tabOfPick`, `tabRows`, `tabCounts`, `nextTab`, `missLine`, `countWords`) and the line under
the box loses its inbox part (`placeLine` takes no slug; `INBOX_WORD` goes). `NO_PLACE` says
`Choose where the agent starts in the box, then launch.` The top comments of place-model.ts
and prompt.ts are rewritten for the button and the menu.

Tests changed: test_browser_home_where.py (rewritten for the groups), _launch.py, _fill.py,
_presets.py, _name.py, _recents.py, _options.py, test_browser_tools.py, and, beyond the
note's list, _added.py, _line_seat.py and _title.py (they pressed the Projects tab or read
the button's text). New: test_browser_home_menu_agents.py (each of six presets under three
names picked by itself, the preview naming it; a project preset under a name previewing with
that name; a place keeping a seat and an agent taking it off). place.test.mjs loses the tab
tests.

Runs (`-m browser -n 2`, Chromium, each file on its latest code): where 21 passed;
menu_agents 8 passed; recents, options, cloud, launch, fill, name, presets, tools: 155
passed, then the 3 left (fill two-seats, presets preset-picked) passed after their face
checks were updated; where, added, line_seat, title, address, cloud, presets: 127 passed,
16 failed on the button's text and the chip count, all fixed, then added, line_seat and
title (`-m 'browser or render'`): 32 passed, 1 failed (the shot count), passed alone after.
Node: 730 passed. `npm run check`, `ruff check` on the changed tests, `moxi-dev check --only
names packages/launcher`: clean (ruff format is not kept at the base, so it was not run).
Not run on this code: test_browser_home_agent_names, _child_presets, _plus, _preset_names,
_preview, _sheet and the rest of test_browser_home_*.py, and projects' test_browser_opened.py.
test_browser_home_cloud.py passes unchanged; projects' test_browser_opened.py was not run.

## Decisions the design left open

- The button names the comms name in force beside the place (`orchard-lead in orchard`),
  also one filled from the last launch or a project's lead, reading the note's "a seat or a
  name" as any comms name on the box. Light; forecloses nothing. It changed the button's text
  in _added, _line_seat, _fill and _presets, whose checks now take the place at the end.
- A typed path moves Neither to the top of the menu, so it is the first row and Enter takes
  it. Light.
- Agents is drawn with an answer that lists a name, an agent folder, or a failed read; Inbox
  while notes is there and it has a row (the new one or a kept one), so no kept folder is
  lost when the form takes no new one. Light.
- `/api/agents` is read when the piece connects as well as on each opening: an answer that
  came after the menu opened moved its rows under a click (test_browser_home_cloud.py caught
  it). Light.
- `New agent` at Agents' heading is left out: Home's Agents row has no address for its form.
- The place button in the box row makes the row fuller, so the Tools chip folds into Options
  at more widths (the existing `#fitTools` rule); the title render test shoots the Tools menu
  only where the chip shows. Medium: worth a look by the lead.
- A running agent's Open is drawn only where this launcher holds the launch; a session it did
  not start gets no Open yet (S4).

## The cloud session

- Notes copy: /home/user/moxi-notes beside the checkout, 745M, 35851 files; cloned in about
  a second by the folder times (23:14:58 to 23:14:59), not measured. Read:
  notes/designs/home-design/cloud-prompt-b25.md, brief-b25-build-1.md, note-b25.md,
  slices-b25.txt, the head of base-b25-1.md. Not read for want of context: design.md,
  lead-notes.md, b24-build.md (all present). No file named was missing.
- Could not do here: the moxi rounds commands (claim, next, check, merge-target, finish,
  switch); mini-2 and mac-1 runs; the repo-rules commit step (commits carry no trailers and
  end `[skip ci]`); the commit and module-shaping skills (CONTRIBUTING.md was not read either;
  names were checked with `moxi-dev check --only names`).
- Installed or worked around: /etc/uv/uv.toml `native-tls`, user `checker`, uv and the CA
  bundle copied, tini from apt (2 min together); Playwright's chromium-1248 and
  chromium_headless_shell-1248 symlinked to the preinstalled 1243 builds (1 min); runs past
  10 minutes detached with setsid and a log.
- Times (UTC): first command 23:15:03; last push about 00:43. Most of the wall time
  was browser runs: about 80 minutes of runs (213, 67, 217, 166, 143 tests and smaller ones).
- Tokens: taken 00:41:52 from this session's transcript, once per message id: input
  323, cache read 33,499,026, cache creation 260,806, output 97,519, 171 requests.

## Hand-in

state: left
left: S4 (keys alone over every group, a running agent's Open by seatRun's place for a session this launcher did not start, the groups left out without projects, notes or comms, a failed read of either answer, widths and clipping at 390/1280/1440/1920 with a 120-character path and name, the render test, README.md's "The box on Home" and its modules table rows, one CHANGELOG entry under Unreleased)
owed: the whole launcher suite and every test_browser_home_*.py with test_browser_tools.py at -n 4 on the lead's computer: cd packages/launcher && uv run --locked --all-packages pytest -m browser -n 4 tests/test_browser_home_*.py tests/test_browser_tools.py
owed: projects' test_browser_opened.py, unchanged: cd packages/projects && uv run --locked --all-packages pytest -m browser tests/test_browser_opened.py
owed: moxi-dev check --static and uv run --locked moxi-dev check --only lint
owed: Firefox and WebKit runs of the changed browser files, and a look at the render set (test_browser_home_title.py's shots), on the lead's computer
owed: Windows (mini-2) and macOS (mac-1) runs of the changed files: cd packages/launcher && uv run --locked --all-packages pytest -m browser tests/test_browser_home_where.py tests/test_browser_home_menu_agents.py tests/test_browser_home_launch.py tests/test_browser_home_fill.py tests/test_browser_home_presets.py tests/test_browser_home_name.py tests/test_browser_home_recents.py tests/test_browser_home_options.py tests/test_browser_tools.py tests/test_browser_home_address.py tests/test_browser_home_added.py tests/test_browser_home_line_seat.py tests/test_browser_home_title.py tests/test_browser_home_agent_names.py tests/test_browser_home_child_presets.py tests/test_browser_home_plus.py tests/test_browser_home_preset_names.py tests/test_browser_home_preview.py tests/test_browser_home_sheet.py; and cd packages/launcher/web && node --test (the place menu's browser tests skip off Linux)

S1, S2 and S3 are built and pushed, in 7a7fce252, 663720038 and 2e422d247. S4 is not
started: nothing of it is in the tree. It goes on from 2e422d247 in prompt.ts (`#placeKey`,
`#placeRow`'s Open, `#whereMenu`), place-model.ts (`groupsShown`, `oneGroups`) and a new
browser file beside test_browser_home_menu_agents.py. The session stopped at its context
mark. No switch was added and there is no deploy step.
