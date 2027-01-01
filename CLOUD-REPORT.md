# B26 box-agent-card: build report, second cloud builder (S4, carried on)

Branch `claude/cloud-build-hd-b26-build-2`. A first S4 session was cut off by its account
after it pushed bf79c835a (S4's first commit) and a notes commit, with no report. This
session carried on from bf79c835a, went through S4's text point by point, built what was
missing and ran every run again at the tip. One package: launcher.

## S4: From last launch in Options, the file's faults, part 5's tests, widths, render, text

Commit bf79c835a (the cut-off session's); this session adds no code commit: the one piece
still open, the moved seat picks, can't be moved (below), so no file changes.

### The slice's text, point by point

| Point | In bf79c835a? | Test |
|---|---|---|
| From last launch leaves the line above (`#fillItem`, `fillFace` and the `fill` menu gone) and is a block in Options (`#fillBlock`, a region named `From last launch` / `Default`), under the card or on top with no agent | yes | `test_browser_home_fill.py` (all 7 tests, the block found under `section.acard`), `_added.py`, `fill.test.mjs` |
| Each value with its label, value and `Clear`; comms' refusal and the namesake's note beside a name; `fillNote` under them; no block while nothing is filled or Cloud is picked | yes | `_fill`: `test_a_harness_picked_by_hand_fills_its_comms_identity_with_comms_refusal_and_a_namesakes_note` (refusal counted twice: block and row) |
| The Options word counts them (`Options · 3 from last launch`, `Options · 1 · 1 from last launch`, `by default`), in the warning colour and said for a screen reader (`…, one can do harm`) | yes | `_fill`: `test_a_value_that_can_do_harm_…` (colour `danger`, name by role); `changed.test.mjs`/`agent-card.test.mjs`, the earlier slice's, for the words |
| `Clear` on the last value takes the block away and leaves Options open | yes (`#clear` returns while the panel is open) | `_fill`: the first, second and fourth tests |
| The values under their rows (`#fromLast`) stay | yes | `_fill` first and fifth tests |
| Part 4: the file's faults (`fileProblems`) on top of Options, with or without a card, in the file's words with the hint | yes (`#fileFaults`, above the card) | `_agent_card`: `test_an_unreadable_presets_file_says_so_on_top_of_options_with_no_agent_picked`, `test_the_files_faults_stand_over_the_card_too` |
| Part 5: the word stands with no rows while a preset is applied or the file has a fault (`#optionsSays`) | yes (in S3; tested now) | `_agent_card`: `test_with_the_launch_form_unreadable_a_picked_preset_keeps_the_options_word_and_use_no_preset_takes_it_off` (form answered 500 from the first read), `test_with_a_form_the_catalog_cant_draw_a_picked_preset_keeps_the_options_word` (the catalog answered without `claude` from the first read) |
| Card, its buttons and the word's name by role | yes | `_agent_card`: `test_the_card_by_role_its_region_its_buttons_and_the_options_words_name` |
| A 120-character name with no space at 390, 1280, 1440, 1920 px; no clip, no sideways scroll; every act pressable at 390 px | yes | `_agent_card`: `test_a_long_name_wraps_and_nothing_is_clipped_or_scrolls_sideways[390/1280/1440/1920]` (at 390 the panel covers the page and `fits_narrow(covered=True)` presses each act; the width and clip checks run at the other three) |
| The render test, light and dark, pictures named apart (`agent-card-seat`, `-crew`, `-broken`, `-harm`, `-filled`) | yes | `_agent_card`: `test_the_card_and_the_filled_values_render_light_and_dark` (ran green in Chromium; its pictures not looked at, see owed) |
| The seat picks of `_fill`, `_preview`, `_plus` moved to `pick_in_box` | **no, and left on the palette by decision** (below) | tried this session: 11 failed, 31 passed |
| Top comments of prompt.ts and fill-model.ts; a top comment on each new file; README "The box on Home"; one CHANGELOG entry under Unreleased; no version change | yes | `npm run check` (built files match) |

The same commit also: renamed the card's classes (`.card` → `.acard`, `.v` → `.cv`), since
`.card` was the recent launch's hover card's class and placed the card absolutely under
the panel; made `pick_in_box` type the name in the menu's find field first (the menu shows
only its first agents unsearched); and changed three tests outside the new file where they
read the old line item: `_added.py`, `_line_seat.py` and `_place_layout.py` (the last two
are pinned: only their lines on the fill item changed, to the Options word), and
`_title.py`, whose render at 1440 px now has the Tools chip in Options, since the Options
word counting the lead's name filled shares the row (shots 38 → 36).

### The moved seat picks: not moved (decision, small, forecloses nothing)

I gave the seats a home that exists and an identity, as the brief says, and moved the
picks: `_fill` got `identity` and `project = "proj-b"` on both seats, `_preview` and `_plus`
an `identity` on each seat, and the three `pick_seat`/`pick_planner` helpers called
`kit.pick_in_box`. Run (Chromium, -n 2, the three files): **11 failed, 31 passed**:
- `_preview::test_a_seats_inline_brief_is_named_and_sent_only_after_send_it_too` (both
  clocks), `_plus::test_a_presets_handoff_shows_as_its_line_and_clear_takes_it_out_of_the_launch`
  (both), `_plus::test_a_clear_covers_one_launch_and_the_next_launch_or_preset_shows_and_sends_its_handoff`
  (both), `_plus::test_a_clear_covers_one_copied_command_and_the_next_shows_and_sends_its_handoff`,
  `_fill::test_two_seats_with_one_home_do_not_fill_from_each_other` (both): the launch never
  starts. A menu pick always brings a comms name (the seat's `identity`, or its own name when
  it sets none), and these shells run no comms, so the launch is refused: `the comms daemon
  can't be asked about identity relief: comms offline`. The identity alone does it, so it is
  the same cause the first builder met, not the missing identity.
- `_fill::test_a_harness_picked_by_hand_fills_its_comms_identity_when_the_opening_form_filled_nothing`
  (both): with an identity in the seat nothing is left to fill, which is what the test checks
  (`Options · 1 from last launch` expected, `Options` found).

So all three files no longer check what they were written for once moved, and stay on the
Seat palette as the brief allows; nothing of the try is committed. Moving them needs a
shell with comms running, or those launches answered by the test, a larger change than
the fixtures.

**A finding for the lead (not fixed, outside the slice):** `agents_read.place_of` takes a
seat's `home` as a folder even when it is a project key (`home = "proj-b"`), as presets.py's
`_project_key_of` and the page's `presetPlace` read it; `_gone("proj-b")` then marks the row
`folder_missing`, so such a seat's row in the box's menu is off and can't be picked. That is
why `_fill`'s seats couldn't be pressed. A seat that sets `project`, or a `home` that is a
path, is not affected.

### Runs at the tip (this cloud box, Linux, 4 cores, Chromium 1243 as Playwright's 1248)

Code at the tip is bf79c835a's; every run below was made in this session.
- Node: `npm test` in packages/launcher/web: 750 passed, 0 failed. `npm run check` (from the
  root after `npm ci`): 14 packages, types and built files match.
- Plain launcher suite, `pytest -n 2` from packages/launcher: **15838 passed, 1 failed, 10
  skipped** (1097 s). The red is `tests/test_waiter.py::test_the_waiter_records_the_harness_and_itself_and_writes_the_end`
  (`assert (0, None) == (3, None)`, the harness's exit code read as 0 after 0.004 s). It is
  in code this build doesn't touch: since the stage's base only web/ files, the built page
  files and tests changed, so the code it runs is the base's as well. Run again alone three
  times: 1 passed each time; the whole `test_waiter.py` at -n 2: 24 passed. A flake under
  load here, not mended.
- Browser, all 42 `test_browser_*.py` of launcher (the 32 `test_browser_home_*.py`,
  `_sheet` among them, and the rest) with `-m browser -n 2`, in nine parts run one after
  another: 88 + 58 + 87 + 70 + 63 + 92 + 67 + 72 + 66 = **663 passed, 0 failed** (about 66
  minutes in all; the longest part 806 s). This covers every pinned test the brief names
  (`_menu_agents`, `_menu_reach`, `_place_layout`, `_line_seat`, `_options`, `_agent_names`,
  `_preset_names`, `_presets`, `_child_presets`, `_sheet`, `_cloud`, `_address`, `_name`,
  `_recents`, `test_browser_tools.py`), all green. Before it, `_agent_card` alone: 19 passed
  (125 s).
- `moxi-dev check --only names packages/launcher`: clean. `ruff check packages/launcher`:
  all checks passed.
- `moxi-dev check --static`: exit 0; `uv run --locked moxi-dev check --only lint`: exit 0.
- -n 4 was not used: this session's prompt caps runs at -n 2.

### Red at the start commit (the brief's "done when")

Not re-run at cb0340c here. Each of part 3 to 5's tests reads something cb0340c doesn't
have (`[data-block="fill"]`, the Options word's count, `section.acard`, `[data-panel-line="file"]`,
`pick_in_box`), so each fails at its first such line: in `_fill`, `expect(word(piece)).to_have_text("Options
· 2 from last launch")`; in `_agent_card`, the first `card(piece)` or `open_options`
expectation of each test. A run at cb0340c is owed if the lead wants the lines printed.

## Decisions the design left open, this slice

1. `_fill`, `_preview` and `_plus` stay on the Seat palette (above). Small; forecloses
   nothing.
2. `Use no preset` closes Options when nothing is left to say in it (no rows, no fault), and
   the caret goes back to the box (bf79c835a). Small.
3. The card's classes renamed so they don't collide with the hover card's (bf79c835a). Small.
4. `_title.py`'s 1440 px shot has the Tools chip in Options now, since the Options word
   counting a filled value is wider (bf79c835a). Small; the picture set will show it.
5. The first builder's decisions stand: opens from 1100 px; Model row opens the chip's menu;
   the word names the agent only after a menu pick; Skills only for Claude Code and Codex.

## The cloud session

- The notes copy: /home/user/moxi-notes, 848M, 40382 files (git ls-files and find agree);
  clone time not known (cloned before the session). Read: notes/designs/home-design/cloud-prompt-hd-b26-build-2b.md,
  cloud-brief-hd-b26-build-2.md (whole), b26-build.md (whole). Not read: the design's card
  section and the stage's build entry (the brief's lead note gives the slice's text whole, and the first
  builder read them); lead-notes.md.
- Named but not in the copy: the lead computer's helper scripts (vm-suite.sh,
  vm-static.sh, mini2-turn.sh: replaced by the runs above); the commit and module-shaping
  skills (not needed: no commit of code was made). No design file was missing.
- Not possible here: the rounds commands (claim, next, check, merge-target, finish, switch;
  no switch was needed); mini-2 (Windows) and mac-1 (macOS); Firefox, WebKit and the render
  set, and a look at the pictures; the repo's commit step (`moxi repo rules`, Commit-Check);
  the skills.
- Installs and workarounds: uv's native-tls, the `checker` user, uv and the CA bundle,
  tini (about 1 min, in the background); Chromium 1243 linked as Playwright's 1248 (under 1
  min); `uv sync` and `npm ci` (about 1 min). Nothing lost.
- Times (UTC, 2027-01-01): first command 09:32:15; last push about 11:25. Test and check runs:
  about 105 of the 113 minutes of wall time.
- Tokens (this session's transcript, /root/.claude/projects/-home-user/13681593-….jsonl,
  taken 11:22 UTC): input 137, cache read 9,934,524, cache creation 153,590, output 30,242, requests 72.

## Hand-in

state: done
left: none
owed:
- Windows: from packages/launcher, uv run --locked --all-packages pytest -m browser tests/test_browser_home_agent_card.py tests/test_browser_home_fill.py tests/test_browser_home_added.py tests/test_browser_home_where.py tests/test_browser_home_line_seat.py tests/test_browser_home_place_layout.py tests/test_browser_home_title.py; and node --test packages/launcher/web/test/agent-card.test.mjs packages/launcher/web/test/fill.test.mjs
- macOS: the same two commands
- Firefox and WebKit: the same browser files under the ui suite's firefox and webkit projects
- the render set at the tip (moxi rounds render), and a look at the pictures of test_the_card_and_the_filled_values_render_light_and_dark (agent-card-seat, -crew, -broken, -harm, -filled, light and dark, 390 to 1920 px) and of test_browser_home_title.py at 1440 px
- launcher's browser suite at -n 4 on the lead's computer, if -n 4 is wanted: from packages/launcher, uv run --locked --all-packages pytest -m browser tests/test_browser_home_*.py -n 4
- the lead's call on the agents_read finding (a seat's home that is a project key is marked folder_missing in the box's menu)

At the tip: `moxi-dev check --static` exit 0 (tags, refs, names, ruff, release, pronouns,
machine, times, reads, starts: pass; its first run failed only on this report's own text,
mended), and `uv run --locked moxi-dev check --only lint` exit 0 (sync pass, lint pass).

The stage's four slices are in: S1 8b603b4b5, S2 dc65c6714, S3 1be680644 (first builder),
S4 bf79c835a (the cut-off session), with this session's notes and report commits on top.
The changed test files, for the runs owed: test_browser_home_agent_card.py (new),
test_browser_home_fill.py, test_browser_home_added.py, test_browser_home_where.py,
test_browser_home_line_seat.py, test_browser_home_place_layout.py, test_browser_home_title.py,
launcher_page_kit.py, web/test/agent-card.test.mjs (new), web/test/fill.test.mjs.
