# B10 build: pin a round from its row on the Rounds page

The one slice is built and pushed on `claude/cloud-build-usp-b10`, base
`aba58624cd45cb9a9cee25f786883cfb487236b3`. No slice was committed on the branch before
this session.

## Slice 1: the whole stage

Commits:

- `0fe75c2a1e03328d3f298744dfe6f005544b9e9f` `rounds: pin a round from its row on the Rounds page`
- `8ff13bfc` `rounds: follow the tab order through the row pin in the keyboard test`. The
  whole browser suite, run after the first commit, found one existing keyboard test that
  counted the tab stops after a row's button. It is a second commit because the first was
  pushed already.

### What it built

Every row `planRow` draws ends its header line in ui's `<moxi-ui-pin kind="round" key
label>`: the rounds with a build left, the rows opened from "Still being designed", and
the rows opened from "All done, not closed yet" (they are drawn by the same function).
A round that can't be read has no header button and no control.

- **The model** (`packages/rounds/web/src/boxes-model.ts`): `PIN_KIND` (`round`), and
  on each `PlanRow` a `pin`, `{key, label}`. The key is the round's name
  (`<project>/<slug>`). The label is the name the row shows: the slug, or
  `<project>/<slug>` where another listed round has the same slug. It is set in the same
  place as the row's accessible name, so both always agree.
- **The row** (`packages/rounds/web/src/boxes.ts`): the control is in the `<h3>`, after
  the row's button and not inside it. The `<h3>` is a flex line; the button takes the room
  that is left, and the control stands at the right end, as high as the button's first
  line, so it sits on the line of the name at any width.
- **Styles** are in `boxes.ts` (`BOX_STYLES`), where the row's other styles are; `page.ts`
  only adopts them. `page.ts` gained one comment line.
- README (the Rounds bullet of the page's description) and CHANGELOG each have their line.
- `page.js` and `build-stamp.txt` were made by `npm run build`; `npm run check` says
  `13 package(s), types and built files match`.

### How it behaves

- `Pin` shows while the header line is hovered or holds the focus (`--moxi-pin-shown` on
  `.roundrow > h3:hover` and `:focus-within`); `Pinned` always shows.
- The control keeps its room whether its word shows or not, so showing it moves nothing.
  Its room is 58 px. At 1440 px the boxes have that room to spare. At 390 px the button's
  line is 298 px wide where it was 356 px.
- A press pins or unpins and neither opens nor closes the row (the control stops its own
  click, and it is no part of the button). The row's button pins nothing.
- **`P` does not reach a focused row.** The shell's `P` looks for a list item, a table
  row, `role="row"`, `role="listitem"` or `<moxi-ui-row>`; a round row is a `<div>`. A
  probe showed `P` on the focused row button pins nothing, and `P` with the control itself
  focused pins. No key handling was built in rounds.
- On a touch device the control is 32 px high in a 35 px line; the row does not grow.
- Tab order: the row's button, then its pin, then the open part.

### Tests

Node v22.24.0. Chromium is the preinstalled build 1243, linked under the revision name
1248 that the locked Playwright asks for.

- `packages/rounds/web/test/boxes-model.test.mjs`: one new test (which rows have a pin,
  its key and label, and that a shared-line name and an unreadable round have none).
  Rounds' web suite, `npm test` in `packages/rounds/web`: 233 passed.
- `packages/rounds/tests/test_browser_page.py` holds the rows' browser tests. Two new
  tests there:
  - `test_a_rounds_header_line_ends_in_pin_which_pins_and_leaves_the_row_as_it_is`
    (marked render): the line is button then pin, collapsed and expanded; `Pin` shows on
    hover; a press pins and leaves the row closed; the shell's `/m/ui/api/pins` holds the
    round with its label; the row's button opens the row and pins nothing; a press on the
    open row unpins and pins and leaves it open; a row opened from "Still being designed"
    pins too; the unreadable round has no control and no button; a fresh page says
    `Pinned`; Home's left side shows both pinned rounds; then `ui_render`.
  - `test_showing_pin_moves_nothing_in_a_rounds_header_line` at 1440 and 390 px, for a
    short name and a sixty-character one: the boxes of the row, the line, the button, each
    part of the button and the pin are equal before hover, with `Pin` hovered and with
    `Pin` focused by Tab; the line is as high as the button alone; the pin keeps its place
    when the row opens; nothing scrolls sideways.
  - Both, five times at `-n 2`: 3 passed each time, in 18.5, 19.0, 20.3, 18.4 and 18.1 s.
- `packages/rounds/tests/test_browser_rounds.py`:
  `test_the_keyboard_opens_a_row_and_escape_leaves_it_open` now takes the Tab stop on the
  pin. Five times at `-n 2`: 2 passed each time, 12 to 14 s.
- Rounds' browser suite in Chromium, `-m browser -n 2`, in parts:
  - `test_browser_page.py`: 128 passed in 504 s.
  - `test_browser_acts.py`, `_answers.py`, `_home_feed.py`, `_home_pins.py`,
    `_home_questions.py`: 47 passed in 176 s.
  - `test_browser_round.py`, `test_browser_rounds.py`: first 36 passed and 2 failed (the
    keyboard test above, both of its time arrangements), then 38 passed in 107 s after the
    second commit. Run again because a test changed.
  - Together 213 passed. `test_browser_page.py` was not run again after the second
    commit, which changed only `test_browser_rounds.py`.
- Rounds' plain suite, `-n 2`, in three parts by file name: `test_[a-c]*` 3854 passed, 1
  skipped (711 s); `test_[d-p]*` 4360 passed, 2 skipped (602 s); `test_[q-z]*` 4428
  passed, 2 skipped, **68 failed** (910 s). All 68 are in
  `packages/rounds/tests/test_rule.py`, and all 68 are red at the base commit too (run
  there: 68 failed, 102 passed): `moxi rounds rule` refuses a question id after its
  options with `unrecognized arguments: Q1`, under this place's Python 3.12.3. Not
  mended. A first run of the whole suite in one command was stopped by hand at 11 %
  because it would not have ended inside its bound.
- `moxi-dev check --only names packages/rounds`: exit 0, before each commit. `--only
  refs`, `pronouns`, `machine` and `times` over `packages/rounds`: exit 0. `ruff check`
  on the two changed Python files: `All checks passed!`
- `uv run --locked moxi-dev check --static`: exit 0.
- `uv run --locked moxi-dev check --only lint`: exit 1, `lint fail (moxi-dev)`. It picked
  every package, since GitHub's `main` is old here. The one finding is
  `packages/moxi-dev/tests/test_kit.py:960:12: DEP001 '_wmi' imported but missing from the
  dependency definitions`, a file this build does not touch and that is the same at the
  base. Rounds' lint is clean: both contracts kept, no dependency issue in or outside its
  tests.

### Changed test files, for Windows and macOS

Not run on Windows or macOS.

- packages/rounds/web/test/boxes-model.test.mjs
- packages/rounds/tests/test_browser_page.py
- packages/rounds/tests/test_browser_rounds.py

### Pictures

No picture was made: a render set can't be made here. The first new browser test is marked
render and calls `ui_render(page, module="rounds", route="round/kestrel/billing-export")`.
In a plain run that is the clipped-text check at 1280, 1440, 1920 and 390 px, and it
passed. With `--ui-shots` it shoots that page under the name
`rounds:round/kestrel/billing-export`, which no other render test uses: the pinned round's
row expanded, saying `Pinned`, a second row pinned, and the other rows with no word
showing. A shot opens a fresh page, so a hovered `Pin` is in no automatic shot; the hover
is asserted by computed opacity in both new tests.

### What the next slice must know

There is no next slice.

## Decisions the design left open

- **The control has room of its own; it does not lie over the line.** The sessions list
  lays its pin over the end of the name. Here the stage's line is that the header line
  *ends* in `Pin`, after the caret, and a control over the line's end would cover `N left`
  and the caret while it shows. So the control always takes its 58 px. Weight: the row's
  button and its boxes line are 58 px narrower at every width, which at 390 px makes a
  long name wrap a little earlier. Forecloses nothing: it is two CSS rules.
- **The label is the name the row shows.** The slug, or `<project>/<slug>` where another
  listed round has the same slug. The pinned row on Home names the round itself while
  rounds can read it; the label is what the toast says and what the shell shows for a
  round the board no longer holds. Weight: small. Forecloses nothing.
- **Hover and focus of the header line show `Pin`, not of the whole open round.** An open
  round is a tall box; hovering its path does not light a word at its top right corner.
  Weight: small. Forecloses nothing.
- **The pin stands on the first line of a wrapped header.** With a long name or at phone
  width the button wraps; the control stays at the top right, beside the name, not in the
  middle of the wrapped lines. It uses the CSS `lh` unit (Chromium 109, Firefox 120,
  Safari 16.4). Weight: small. Forecloses nothing.
- **Rows opened from "All done, not closed yet" have the control too.** The note names
  the open rounds and the rows under "Still being designed"; `planRow` also draws the
  opened all-done rows, and the note says every row `planRow` draws has it. Weight: small.
  Forecloses nothing.
- **A new tab stop on every row.** ui's control is always in the tab order, so a keyboard
  walk of the rows takes one more Tab per row. This is the control's own rule and not a
  setting of rounds; it is named here because an existing test counted the stops.
- **`P` on a focused row was left unbuilt,** as the note directs. Giving the row a role
  the shell's `P` reads (`role="listitem"`) would change what a screen reader says of the
  board, so it is the lead's call.
- **ui's `docs/panels.md` still says no shipped page places the control** ("no shipped
  page places the control, so nothing shows one today"). It is ui's file and this stage is
  rounds alone, so it was left.

Switches: none. Nothing is off by default and nothing must be done after landing. No
deploy step.

Without the `module-shaping` skill: CONTRIBUTING.md was read whole in its place. The
build adds no public surface to rounds' announcement, no config key, flag, verb or
parameter; it places a control ui already exports, and the two names it adds
(`PIN_KIND`, `RowPin`) are inside rounds' web sources. Without the commit skill and
`moxi repo rules`: the messages follow the repo's log (a `package: subject` line and a
plain body), with no trailer.

## The cloud session

**The notes copy.** At `/home/user/moxi-notes`, beside the moxi checkout. 714 MB on disk
with its `.git` (144 MB), 570 MB without; 34,111 files with `.git`, 34,078 without. The
folder was made on 2026-12-28 06:00:07 UTC and brought to its tip (`09820b42`) at
01:05:47 to 01:05:49 UTC, just before this session's first command; how long the clone
itself took can't be told from here. Files read, all under
`notes/designs/ui-side-panels`: `brief-b10-build-1.md`, `base-b10-1.md`, `note-b10.md`
(whole); `design.md` (its head, sections 2 and 3.1, and the B9 and B10 entries of
section 6); `lead-notes.md` (the lines that name B10); `b9-build.md` (the sessions
stage's report, as the nearest earlier build). Files the brief or design sent to that
were not there: none. The other earlier stages' reports and the design's drawings were
not read: the note says what this stage needs of them.

**What this session could not do that a builder on the lead's computer does.**

- The rounds commands (claim, next, check, merge-target, finish, switch): not run; no
  switch was needed.
- The test machines: no Windows run and no macOS run.
- The commit step: no `moxi repo rules`, so no `Commit-Check` line.
- Skills: `module-shaping` and the commit skill are not here.
- Firefox and WebKit runs, a render set, and a look at a render test's pictures.

**What had to be installed or worked around.**

- uv's trust of the system certificates, the `checker` user, uv and the CA bundle copied,
  tini from apt: under 1 minute together.
- `npm ci` for the web build and the first Python sync: about 2 minutes, in the
  background while the code was written.
- Chromium: build 1243 linked as `chromium-1248` and `chromium_headless_shell-1248`
  under `/home/checker/.cache/ms-playwright`: seconds.
- The test fence refuses a write outside a test's tmp, so a probe's screenshots went to
  the probe's own tmp folder: one run lost, under 1 minute. The probe file was a
  throwaway test in rounds' tests folder and was deleted before the commit.
- Every `uv run` rebuilds the 28 editable packages first, so a check started while pytest
  ran slowed both; the names check timed out once at 100 s that way: about 4 minutes.
- The whole plain suite does not fit one bounded run here: stopped by its process id and
  run again in three parts: about 6 minutes lost.
- **A rule not kept at first.** The `moxi-dev check --only ...` runs before the two
  commits ran with `HOME=/home/checker` and no `MOXI_HOME`, `MOXI_ANCHOR_HOME` or XDG
  folders set. `/home/checker` is this sandbox's throwaway test user, so no live state
  was there to touch. `check --static` and `check --only lint` ran as the rule says, with
  all of them pointed into `/home/checker/scratch`.

**Times (UTC, 2026-12-29).** First command 01:05:52. First push 01:23:51, second push
02:20:23; the report's push follows this file. Of about 82 minutes up to the last check,
about 75 were test and check runs: the plain suite 43 (6 of them the stopped run), browser
runs 20, static checks and lint 12.

**Token count,** from `/root/.claude/projects/-home-user/67a498d1-7fbd-578c-a2d3-44e54efb2655.jsonl`,
each message id once, taken at 02:26:00 UTC, before this file was written:
input_tokens 135; cache_read_input_tokens 10,311,491; cache_creation_input_tokens
166,390; output_tokens 41,069; requests 71.

## Hand-in

state: done
left: none
owed: the lead's check of the tip (`moxi rounds check moxi/ui-side-panels B10 --wait`), and the finish after it
owed: Windows and macOS, rounds' web tests: `npm test` in `packages/rounds/web` (`node --test "test/*.test.mjs"`)
owed: Windows and macOS, the changed browser tests: `uv run --locked python -m pytest packages/rounds/tests/test_browser_page.py packages/rounds/tests/test_browser_rounds.py -m browser -n 2`
owed: Firefox: `uv run --locked python -m pytest packages/rounds/tests/test_browser_page.py packages/rounds/tests/test_browser_rounds.py -m browser -n 2 --ui-browser firefox`
owed: WebKit: `uv run --locked python -m pytest packages/rounds/tests/test_browser_page.py packages/rounds/tests/test_browser_rounds.py -m browser -n 2 --ui-browser webkit`
owed: the render set and a look at its pictures (1440 and 390 px, light and dark; `Pinned` on an expanded row): `uv run --locked python -m pytest packages/rounds/tests/test_browser_page.py -m browser -k header_line_ends_in_pin --ui-shots DIR --ui-shot-pages rounds:round/kestrel/billing-export --ui-shot-widths 390,1440 --ui-shot-dark-widths 390,1440`
owed: a picture of a hovered `Pin`: no automatic shot holds a hover, so it is a hand shot or the opacity assertion stands for it
owed: `packages/rounds/tests/test_rule.py` on the lead's computer: 68 failed here and at the base alike (`unrecognized arguments: Q1`, Python 3.12.3)
owed: `moxi-dev check --only lint` on the lead's computer: here it fails only on `packages/moxi-dev/tests/test_kit.py:960` (`_wmi`), untouched by this build

The stage is in: each round's header line on the Rounds page ends in `Pin`, collapsed or
expanded, and a press puts the round into the shell's pins and Home's left side. The
builder does not finish: the lead queues the check and the finish. The widths and option
spellings in the render command above were read from ui's README and its testing
plugin, not run here.
