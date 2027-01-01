# B26 box-agent-card: build report (cloud session)

Branch `claude/cloud-build-hd-b26`, from cb0340c765781b159cb203a2b050484eb4f98d5f. One package changes:
launcher. Three of the four slices are built and pushed; S4 is left.

## S1: the kit's one helper for a pick in the box's menu (8b603b4b5)

- `tests/launcher_page_kit.py`: `pick_in_box(piece, seat=None, *, preset=None, name=None)` opens the
  place button's menu, presses the seat's row (or a project preset's row under `name`; the row is
  `agent:NAME`, or `agent:NAME:KIND:PRESET` where several presets start a name) and waits for the
  menu to close.
- `tests/test_browser_home_where.py`: its seat pick uses it.
- **Not moved, by decision (weight: small, forecloses nothing):** `_fill`, `_preview` and `_plus`
  keep the Seat palette. Run with the helper, 7 tests of `_preview`/`_plus` and 4 of `_fill` failed:
  `_fill`'s seats name a `home` folder that is missing, which leaves their row in the menu off
  (`folder_missing`), so it can't be pressed; and a menu pick of a seat with no `identity` also
  sets the seat's name as the comms name (as All agents' Start does), after which those shells'
  launches no longer start in slot 3 or preview a ticket. Moving them needs fixture changes the
  scope didn't name; a builder on the lead's computer may give those seats a home that exists and
  an identity, then move them.
- Its commit's subject runs into its body (a blank line was missing); it was pushed, so not amended.
- Runs (this cloud box, Linux, Chromium, -n 2): baseline at the base, `_fill _where _preview _plus`:
  63 passed (515 s). With the helper in all four: 11 failed, 51 passed, 1 error; the error and part
  of the failures came from a `moxi-dev check` of mine that re-synced the venv mid-run (`No module
  named moxi`). Run again alone (`_where _preview _plus`): 44 passed, 7 failed (all `_plus`/
  `_preview`, the reasons above); `_where` all green. Committed with `_where` only.

## S2: the card's words, no DOM (dc65c6714)

- New `web/src/agent-card-model.ts`: `agentCard` (name, preset or none, state from `seatLine` for a
  seat and from `nameHolders`/`runningWords` for any other name, the four rows, a project preset's
  names, `presetOff`, helpers, the preset's own errors, refused), `cardRows`, `cardHelpers`,
  `cardState`, `skillsText`, `cardLabel`.
- Rows come from the form's fields and the chips' own `permWords`/`toolsWords`; Permissions stands
  aside while a limit composes the permission mode, as its chip does; Skills only for Claude Code
  and Codex (`SKILLS_HARNESSES`, added in S3: the form offers the launcher's `skills` row to Pi as
  well, and the row's own doc says Claude Code and Codex only); `All skills` for an empty row.
- `options-model.ts`: `optionsWord(count, filled = 0, byDefault = false)` gives `Options · 1 · 3 from
  last launch` / `Options · 3 by default`; `optionsLabel(word, agent, danger)` gives the name for a
  screen reader (`…, planner, one can do harm`). The prompt doesn't count filled values yet (S4).
- New `web/test/agent-card.test.mjs`, 12 tests: seat card; held outside; each row's group and a
  harmful permission; rows per harness (Claude Code, Codex, Pi, none); All skills and named skills;
  project preset with names and without; helpers' Edit/Copy; a preset that needs a fix; a refused
  form; no preset; no agent; the Options word and its name.
- Runs: `npm test` in launcher/web 750/750; `npm run check` types and built files match;
  `test_browser_home_options.py` 29 passed (the page was rebuilt).

## S3: the card drawn on top of Options (1be680644)

- New `web/src/agent-card.ts` (`cardView`, `CARD_STYLES`, a region named `Agent NAME`); `prompt.ts`:
  `#agentCard`, `#cardPart`, `#useNoPreset`, `#openCardRow`, `#openForPick`, `#optionsSays`; the
  card is the first thing in Options, above the find field; with no rows Options holds the card and
  why the form can't be read, with no find field or groups.
- A pick in the box's menu (`#pickAgent`) opens Options from **1100 px**, not 1000: measured here,
  the shell draws its side panels (`data-panels`) even with the left side closed, and Home then
  moves its column aside only while 700 px of the page area remain (400 + 700). At 1000, 1020 and
  1040 px the box's right edge stayed past the panel's left; at 1100 it cleared. **Decision (weight:
  medium, forecloses nothing): 1100 px.** The caret stays in the box. Closed on an agent's card,
  Options stays closed until a pick of another agent.
- The Model row has no group in Options (the model and effort are the chip's): a press on it opens
  the chip's menu. **Decision, small.**
- The Options word names the agent (`Options, planner`) only after a pick in the box's menu: naming
  it after a palette pick broke the pinned `_presets` test, which finds the word by the exact name
  `Options`. **Decision, small.**
- New `tests/test_browser_home_agent_card.py`, 9 tests: Claude Code seat (card rows equal the chips,
  preview's request names the seat, its command line has `--model opus` and `--permission-mode
  acceptEdits`; region, Edit, Use no preset and the word's name by role; the helper); Codex seat (no
  Tools row, sandbox said, equal to the chip); Pi seat (no Permissions, no Skills; Tools Read-only;
  compared with the request only: the fake harness has no `pi`); Edit opens the sheet and Use no
  preset takes the seat off, the next preview naming none; a press on Permissions and Skills opens
  Access and Tools, a helper's Edit opens its sheet; a broken preset says what to fix; 1100 opens,
  1099 doesn't, box clear of the panel; closed stays closed until another agent.
- Runs (Chromium, -n 2): the new file 9 passed; the pinned and touched set (`_menu_agents`,
  `_menu_reach`, `_place_layout`, `_line_seat`, `_options`, `_agent_names`, `_preset_names`,
  `_presets`, `_child_presets`, `_cloud`, `_address`, `_name`, `_recents`, `test_browser_tools.py`,
  `_where`, `_fill`, `_preview`, `_plus`, `_agent_card`): 321 passed, 1 failed (`_presets`' exact
  name, fixed as above) in 1513 s; then `_presets`, `_options`, `_menu_agents`: 56 passed; the card
  file and the fixed test: 10 passed. Node 750/750; check --only names and ruff: clean.
- Not done in S3: a browser test of a form the catalog can't draw while a preset is applied (two
  tries: a failed form re-read keeps the rows; a form naming an unknown tool still drew the find
  field); the code path (`#optionsSays`, no-rows panel) is in, untested in a browser.

## What the next builder must know (S4 is left)

- From last launch still lives on the line above (`#fillItem`); the Options word doesn't count it
  yet: pass `fillRows(...).length`, `#fillAt === null` and a danger flag into `optionsWord`/
  `optionsLabel` in `#optionsWord`, and the colour on the word.
- The presets file's faults (`fileProblems`) aren't drawn on top of Options yet.
- `pick_in_box` exists; the 390/1280/1440/1920 width and clip checks, the render test, the top
  comments of prompt.ts and fill-model.ts, README "The box on Home" and the CHANGELOG entry are all
  S4's.

## Decisions the design left open

1. Opens from 1100 px, not 1000 (measured, above). Medium; forecloses nothing.
2. `_fill`, `_preview`, `_plus` keep the Seat palette (above). Small.
3. Model row opens the chip's menu. Small.
4. Options word names the agent only after a menu pick. Small.
5. Skills row only for Claude Code and Codex, by a list in the card model, since the form offers
   the row to Pi too. Small; a harness that gains skills needs adding there.

## The cloud session

- Notes copy: /home/user/moxi-notes, 845M, 40148 files; clone time not known (cloned before the
  session). Read: notes/designs/home-design/cloud-prompt-b26.md, brief-b26-build-1.md, note-b26.md
  (the same text as the brief's lead note), design.md §6, §8 B26 and the data block entries, the
  headings of base-b26-1.md, lead-notes.md's lines on B26.
- Files named but not in the copy: `~/tmp/fleet-helper/build-notes/home-design-B26.txt` (lead-notes;
  not needed, its calls are in the note); the module-shaping and commit skills (not here; I used
  CONTRIBUTING.md and the git log's style); the mockups' pictures (none needed).
- What this session could not do: the rounds commands (claim, next, check, merge-target, finish,
  switch); mini-2 (Windows) and mac-1 (macOS); Firefox, WebKit and the render set; the repo's commit
  step (`moxi repo rules` and its Commit-Check trailer); the skills.
- Installs and workarounds: uv's native-tls, the `checker` user, uv and the CA bundle, tini
  (about 2 min together); Chromium 1243 linked as Playwright's 1248 (1 min); `uv sync` and `npm ci`
  (seconds). Lost about 9 min to a `moxi-dev check` run beside a pytest run, which re-synced the
  venv under it: run uv commands one at a time.
- Times (UTC, 2027-01-01): first command 04:14:11; last push about 05:31. Test and check runs took
  about 60 of the 77 minutes of wall time (most in the background while I wrote code).
- Tokens (this session's transcript, taken 05:29 UTC): input 247, cache read 24,213,199, cache
  creation 232,370, output 68,490, requests 131.

## Hand-in

state: left
left: S4, the From last launch block in Options in place of the line's part, counted on the Options word with its warning colour (note part 3)
left: S4, the presets file's faults on top of Options, with or without a card (note part 4)
left: S4, widths and clipping with a 120-character name at 390, 1280, 1440 and 1920 px, every act pressable at 390 px, and the render test (light and dark)
left: S4, the top comments of prompt.ts and fill-model.ts, README "The box on Home" and the CHANGELOG entry (note part 6)
left: a browser test of a form the catalog can't draw, and of an unreadable presets file, while a preset is applied (note part 5)
left: moving the seat picks of test_browser_home_fill.py, _preview.py and _plus.py to pick_in_box (fixtures first)
owed:
- Windows: uv run --locked --all-packages pytest -m browser packages/launcher/tests/test_browser_home_agent_card.py packages/launcher/tests/test_browser_home_where.py (and node --test packages/launcher/web/test/agent-card.test.mjs)
- macOS: the same two commands
- Firefox and WebKit: the same browser files under the ui suite's firefox and webkit projects
- the whole launcher suite: from packages/launcher, uv run --locked --all-packages pytest, and pytest -m browser tests/test_browser_home_*.py -n 4 (test_browser_home_sheet.py was not run here)
- moxi-dev check --static and uv run --locked moxi-dev check --only lint
- the render set, once S4 adds its render test

Built: S1 8b603b4b5, S2 dc65c6714, S3 1be680644, on claude/cloud-build-hd-b26. Left: S4 whole; none
of it is in the tree. A fresh builder goes on from 1be680644.
