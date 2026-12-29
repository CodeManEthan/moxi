# B10 build report: Rounds in the kit (cloud session)

Stage B10 of the ui-professional design, branch `claude/cloud-build-uip-b10`, from base
74545846e163f182391db1c9725247c24936235c. One package changes: rounds. All three slices
are built, committed and pushed. Every test run below was on this cloud sandbox (Linux,
4 cores, Chromium 159 headless shell), at most `-n 2`, one run at a time.

Files changed besides the built output (`page.js`, `answers.js`, `build-stamp.txt`):
`web/src/page.ts`, `now.ts`, `now-model.ts`, `boxes.ts`, `times.ts`, `tray-view.ts`,
`web/test/now-model.test.mjs`, `tests/test_browser_page.py`, `test_browser_rounds.py`,
`test_browser_acts.py`, `README.md`, `CHANGELOG.md`. That is the note's list plus
`test_browser_acts.py` (see S3), inside the 15-file limit. No other package changes.

## S1: the frame and the header

Commits c7043bf1e, and d36c1fa4e (the build stamp alone: `build-stamp.txt` hashes the web
tests too, and c7043bf1e's stamp was written before the model tests changed; the stamp is
right at every later commit).

What it built:
- `kitStyles` comes first in the page's styles, and everything the page draws sits in
  `.moxi-page`, the kit's column.
- `#header`: `<h1 class="moxi-title">Rounds</h1>`, the summary line (`.moxi-summary`,
  `data-line="summary"`, each number in `<b>`) and the sentence on what a round is (moved
  out of `nowView`). The title is drawn in every state: before the feed answers, while the
  page is slow, while the first board reads (with the counts read so far), when it can't
  be read, on a server error, on the desk and on the phone.
- `now-model.ts`: `nowCounts(board, reading)` gives the three lists' numbers, each `null`
  while the list says `still reading`; the lists' headings in `now.ts` now take their
  numbers from it, so the headings and the summary line read one function.
  `summaryParts(board, reading)` builds the line: `openCount` from `model.ts` first (left
  out while reading), then the lists' numbers that are known. The page calls it with
  `boardForProject(value, project)`, the same narrowed board the lists get.
- No round open: `<moxi-ui-empty icon="round" line="No round is open" detail=...>`, then
  the closed fold as before. Can't read: `<moxi-ui-notice kind="failure" summary="Moxi
  can't read rounds" cause=<why>>`, for a failed read and for a board with
  `state: "error"`.

Tests added:
- `now-model.test.mjs`: `the summary line's counts are the lists' numbers, the open rounds
  first`; `the summary line counts the picked project only, its unreadable rounds among
  the open`; `a list still being read is left out of the summary line, and so are the open
  rounds`.
- `test_browser_page.py`: `test_the_page_opens_under_its_title_with_each_lists_number_for_the_picked_project`
  (24 px title, the line's numbers equal the headings', before and after picking a
  project), `test_the_title_stands_while_the_board_reads_and_the_counts_still_read_are_left_out`,
  `test_a_board_that_cant_be_read_is_the_kits_failure_notice_under_the_title`,
  `test_no_round_open_is_the_kits_empty_state_under_the_title_and_cuts_off_nothing`
  (`check_clipped` at 1280, 1440, 1920 and 390 with the band shown and hidden),
  `test_the_busy_board_with_no_round_open_cuts_off_nothing_at_any_width` (same widths).
  With a round open, the existing render test `test_a_busy_board_cuts_off_no_text_at_any_width`
  runs `check_clipped` on `round/<six builds>` at the four widths.

Runs: node tests of rounds, 14 files, all pass (now-model 16). Chromium, `-m browser`,
`test_browser_page.py` + `test_browser_rounds.py`: 165 passed in 505 s. `npm run check`:
types and built files match. `moxi-dev check --only names|refs|pronouns|machine|times
packages/rounds`: clean. Ruff: clean.

The next slice must know: the header is `#header` in `page.ts`; `nowView` no longer draws
the sentence.

## S2: the sections

Commit 5b9f1ee65.

What it built:
- Each waiting card has `<moxi-ui-mark plain state="yours" class="diamond">` before its
  words. Stuck and running items get no mark.
- `Go through in order` is `walk moxi-button moxi-primary`, still beside the list's heading.
- Last acted on is a `moxi-section` with a `moxi-section-head`: an `<h2>` with
  `<moxi-ui-icon name="time">`, and the caption as `.moxi-note`; the cards as they were. On
  the phone the heading is the same `<h2>` with the icon, and its lines stay.
- The rounds: `roundsSection` is a `moxi-section` whose heading `<h2 id="rounds-head">` is
  the sentence with `<moxi-ui-icon name="round">`; `.moxi-section-acts` at its right hold
  the usual-times link, Expand all, Collapse all and the picker, in that order (the link
  first for the keyboard, as before), and wrap as one group. `times.ts` splits
  `usualLink` from `usualSection` (now the box alone), which stands between the heading
  and the rows; the `.roundsarea` grid that placed the link is gone.

Tests added (`test_browser_page.py`): `test_each_card_waiting_on_you_has_the_amber_diamond_before_its_words`
(also the primary button's accent fill), `test_last_acted_on_and_the_rounds_are_sections_with_their_icons`
(icons, note, the acts' order and place at the heading's right, no second "Rounds"
heading), `test_on_the_phone_last_acted_on_keeps_its_heading_and_icon`.

Test changed: `test_stalls_and_unresolved_queue_notices_are_visible` checked the strip's
place in reading order by the strip's siblings; the strip now sits in its section, so it
reads the section's siblings. Same order.

Runs: Chromium, the two files: 168 passed, 2 failed (that test, both clock forms), then
the 2 passed after the change. `npm run check`, names, refs and ruff: clean.

## S3: boxes, buttons and pickers

Commit 3a3d4bff4.

What it built:
- Boxes: `.runbox`, the strip's `.card`, `.roundrow` (closed and open alike), `.usualbox`
  and `.tray` take `--moxi-border-strong` and `--moxi-radius-lg`; `.nowcard` (waiting and
  stuck) and `.noticebox` keep their edge colours and take `--moxi-radius-lg`.
- Buttons: every `class="btn"` in `page.ts`, `now.ts`, `boxes.ts` and `tray-view.ts`
  gets `moxi-button` beside it, `btn accent` gets `moxi-button moxi-primary`, and
  `.walkbtn` (the popover's previous, next and walk buttons) gets `moxi-button`. The
  page's own `.btn`, `.btn.accent`, `.walk` and `.walkbtn` drawings are removed; only a
  disabled button's fading stays. `answers.ts` is not touched: the answers block draws
  `.btn` from `TRAY_STYLES` and has no `kitStyles`, so its rows look as before (its
  built `answers.js` changes only by the added class names).
- Pickers: `select` (project, To) and the popover's ruling `input` are 36 px with the
  strong edge on `bg-raised`; text boxes keep their height.
- README's page section: the title and summary line, the empty state and notice, the
  diamond, the primary button, the two sections and their icons, the acts beside the
  rounds' heading, the kit's boxes and buttons; the Key is gone from it. CHANGELOG: three
  lines under Unreleased.

Test added (`test_browser_rounds.py`): `test_the_pages_boxes_buttons_and_pickers_have_the_kits_look`
(edge colour and corner of the running box, a round's frame and a strip card; the ask
card's amber edge with the corners; the plain buttons' class, 32 px and edge; the
picker's 36 px; the popover's `Add to answers` as the primary with the accent fill).

Tests changed, each because it names what this stage moves:
- `test_each_round_sits_in_one_box` asserted the round frame's 8 px corner; it now reads
  `--moxi-radius-lg` (10 px).
- `test_browser_acts.py::test_a_parked_question_opens_from_the_foot_and_is_unparked`
  wheeled one screen down to reach the foot; the title and the section spacing put the
  foot farther down, so it now wheels four screens, which leaves the page at its end.
  This file is outside the note's list.

Runs: Chromium, `test_browser_page.py` + `test_browser_rounds.py`: 168 passed, 4 failed
(`test_each_round_sits_in_one_box`, both installs and clock forms), then the 4 passed
after the change. The other browser files (`test_browser_acts.py`, `test_browser_answers.py`,
`test_browser_home_feed.py`, `test_browser_home_pins.py`, `test_browser_home_questions.py`,
`test_browser_round.py`): 67 passed, 2 failed (the parked-question test, both clock forms),
then the 2 passed after the change.

Hand-in checks, at 3a3d4bff4:
- The whole rounds suite (`uv run --locked python -m pytest -n 2 packages/rounds`, which
  deselects the browser tests): 68 failed, 12730 passed, 6 skipped in 1607 s. All 68 are
  in `tests/test_rule.py`: `moxi rounds rule <round> Q1 ...` exits 2 with `unrecognized
  arguments: Q1` from the CLI's parser. The same 68 are red at the base: this branch
  changes no Python source and not that test file (`git diff --name-only` from the base
  shows only the page's sources and built files, the browser tests, the node test, README
  and CHANGELOG), so the file runs the same code at the base. Likely this sandbox's
  Python 3.12 parses the verb's arguments differently from the lead's machine; not mended.
- The rounds browser suite, whole: the eight `test_browser_*.py` files, last runs above,
  all green after the named test changes.
- `moxi-dev check --static`: every step passes but machine, whose one finding was a
  sandbox path in this report, since reworded. `moxi-dev check --only lint packages/rounds`:
  sync and lint pass, deptry clean. `npm run check`: types and built files match.
`npm run check`, names, refs, pronouns and ruff: clean.

## Decisions the design left open

- **The sentence on what a round is stays in the header in every state**, under the
  summary line, also while reading and when the board can't be read. Minor; forecloses
  nothing.
- **The summary line on a server error and on a failed read is left out**, the title
  alone over the notice: there are no counts to give. Minor.
- **The popover's previous and next buttons (`.walkbtn`) are the kit's normal button,
  not its small one.** The design says these are "the kit's button"; it names no size.
  Minor; a later change to `moxi-small` is one class.
- **The usual-times link is the first of the rounds' acts**, before Expand all, keeping
  today's keyboard order. Minor.
- **The diamond is a separate element before the card's words**, not inside the ask's
  text, so the ask's words and their tests are unchanged. Minor.
- **No `render`-marked test is added**: the page already has one with data
  (`test_a_busy_board_cuts_off_no_text_at_any_width`), and it covers the changed page.

No new restriction or lost capability; no switch; no deploy step.

## Pending checks (owed)

Windows and macOS runs of the changed test files, and the Firefox and WebKit runs, could
not be made here. The changed test files: `packages/rounds/tests/test_browser_page.py`,
`test_browser_rounds.py`, `test_browser_acts.py`, `packages/rounds/web/test/now-model.test.mjs`.

## The cloud session

- **The notes copy**: at `../moxi-notes`, beside the checkout; 744M and 35771
  files. Its clone time can't be told from here. Files read: `notes/designs/ui-professional/cloud-prompt-b10.md`,
  `brief-b10-build-1.md`, `base-b10-1.md`, `note-b10.md`, `design.md` (sections 2.1 to
  2.3, 2.5 to 2.11, section 3's Rounds bullet, 5.2's B10 entry and the paragraph under
  it, 5.3 to 5.5, the B10 data block), and `notes/designs/rounds-row-design/mockups-together/src/page.html`
  and `mock.js` (the `w1-short` drawing's source: title `Rounds` over the sentence).
  Files named but not in the copy: the pictures `w1-short-light.png` and
  `w1-short-dark.png` (the cloud prompt says to read their source; I could go on);
  `mockups/rounds-v2.html` is in the copy but not read (the note says it gives the
  language alone and predates the page). Not read: the earlier stages' build reports,
  `lead-notes.md` and rounds-row-design's `design.md`; the brief names them, and the
  note's rule (change only what the Rounds bullet names) was enough to go on.
- **What this session could not do that a builder on the lead's computer does**:
  - the rounds commands (claim, next, check, merge-target, finish, switch): no round store;
  - Windows (mini-2) and macOS (mac-1) runs, and `moxi remote run` for the fallback fonts;
  - Firefox and WebKit runs, a render set, and a look at the pictures a render test writes;
  - the commit skill's step and `moxi repo rules` with its Commit-Check trailer: commits
    carry a plain body ending in `[skip ci]`;
  - the module-shaping and commit skills: CONTRIBUTING.md was read instead; the stage adds
    no public surface (only page-internal functions), so module-shaping had nothing to
    decide.
- **Installed or worked around**: uv's native TLS in `/etc/uv/uv.toml`, the `checker`
  user, uv and the CA bundle copied for it, `tini` from apt (about 2 minutes together);
  `npm ci` (under a minute); Playwright asked for Chromium revision 1248, the sandbox has
  1243: `chromium_headless_shell-1248` and `chromium-1248` under
  the checker user's `~/.cache/ms-playwright` link to the 1243 builds (2 minutes); the test
  fence refuses writes outside a test's tmp, so a throwaway screenshot probe wrote under
  `tmp_path` and was deleted before any commit (3 minutes).
- **Baseline**: the Chromium run of `test_browser_page.py` + `test_browser_rounds.py`
  started at the base (159 passed in 488 s), but S1's first build of `page.js` landed
  while it ran, so it is part base, part S1.
- **Times (UTC)**: first command 21:30:21; the last code push 22:28; this report's push
  just after 23:00. Of the about 90 minutes of wall time, about 70 were test and check runs
  (the slices' browser runs about 8 minutes each, the whole plain suite 27 minutes, the
  static check 3), most of it with the next slice's work done beside it.
- **Tokens** (this session's transcript, summed once per message id, taken at 22:59 UTC):
  input 299, cache read 28,265,675, cache creation 223,625, output 69,647, over 159
  requests.

## Hand-in

state: done
left: none
owed: Windows run: `uv run --locked python -m pytest -n 2 -m browser packages/rounds/tests/test_browser_page.py packages/rounds/tests/test_browser_rounds.py packages/rounds/tests/test_browser_acts.py` and `node --test packages/rounds/web/test/now-model.test.mjs` on mini-2
owed: macOS run: the same two commands on mac-1
owed: Firefox and WebKit: `uv run --locked python -m pytest -n 2 -m browser --ui-browser firefox packages/rounds/tests/test_browser_page.py packages/rounds/tests/test_browser_rounds.py packages/rounds/tests/test_browser_acts.py`, and the same with `--ui-browser webkit`
owed: the shots for the render judge: the same files with `--ui-shots DIR`
owed: the render set and its look at 390, 1280, 1440 and 1920 px, band shown and hidden: `moxi rounds render moxi/ui-professional B10` at the tip
owed: the fallback-font render of the Rounds page on mac-1 and mini-2 (`moxi remote run`)
owed: `moxi rounds check moxi/ui-professional B10 --wait` from the lead or the queue

All three slices are in: S1 in c7043bf1e (with the stamp fix d36c1fa4e), S2 in 5b9f1ee65,
S3 in 3a3d4bff4. Nothing is in the tree uncommitted. The brief has the builder finish;
this is handed in instead, for the lead to queue the check and the finish.
