effort: high

# Pinned section on Home's left side

- Start commit: `da5c1c2927b5e7ad3dc65faf9569efd374fdb1fa` (Merge branch 'listed-fixes-red-tests').
- Branch: `claude/cloud-usp-b14-pinned`.
- Build commit: the one before this report, "ui: Home's left side lists, orders and finds pins, and the strip shows them".

## What was built, file by file

All changes are in `packages/ui`.

- `web/src/pinned-model.ts` (new, no DOM). It has:
  - The two events a kind's block sends, and their readers. `readReport` reads `moxi-pin-state` `{label, mark, count, waits, words, gone}`. `readOptions` reads `moxi-pin-options` `{items:[{key,label,words,mark,harness}], error}`. A wrong field reads as none. A bad or repeated item, or a key over 300 code points, is left out.
  - The words: the empty text with "a"/"an" and "or", the file's three lines, `Show all n` / `Show 12`, the strip labels and `+n`, and the finder's more line.
  - The arithmetic: which pins are drawn (announced kinds only, in order), a move by keys or by drop as "the pin that then follows", the gap a pointer falls in, and how many strip items fit (32 px items, 6 px apart, 10 px at both ends, at least one pin).
  - The finder's filter, and the arrows' walk, which wraps.
  - Constants: 12 rows, 50 finds per kind, 200 ms before a find is sent, 400 ms before "Reading…", 6 s of "New", 6 px before a press becomes a drag.
- `web/src/pinned.ts` (new, the view). `PinnedView` builds the section:
  - Heading: the `pin` glyph, "Pinned" and a count shown only above 0.
  - A `Pin` button and a fold button. The fold is kept in this browser.
  - The file line, "Reading…" and the empty text.
  - The list. Each row places its kind's block once with `{key}` and listens on its host for `moxi-pin-state`. A row that is gone shows its stored label and "not found".
  - Past 12 rows, a `Show all n` button.
  - Alt+Up and Alt+Down, and a drag with a mouse or a pen, show an accent line where the row will drop. Escape cancels the drag.
  - `Remove` on each row (named "Unpin name") moves the focus to the next row's Remove, else the previous one's, else Pin.
  - A polite live region says the new place after a move.
  - Rows that join later show `New` for 6 s.
  - `strip()` gives the strip its `Pinned` item, one item per pin that fits, and a `+n` item. `reveal()` opens the side on a pin.
  - The finder is a `moxi-ui-popover`. It holds:
    - A combobox and a listbox grouped by kind.
    - Each kind's block, placed hidden with `{find}`.
    - The lines "Reading…", the kind's error, "Nothing found." and "n more. Type to narrow.".
    - The hint "Enter pins, Esc closes.".
- `web/src/client.ts`: the shell's one `ui.pins` subscription (`takePins`) now also hands the whole value `{pins, state, aside}` to the section (`pinsValue`). `pins()` and `pinsValue()` share `openPins`/`closePins`. `movePin` sends the act `move` with `before_kind`/`before_key` through the existing `pinAct`, so a newer push still wins over an older answer. The boot deps gained `pinKinds`, `pinsValue`, `pin`, `unpin`, `move`, `toast` and `clock`.
- `web/src/shell.ts`: changes in `mountPanels` only.
  - The left side is there while a kind is announced, and the Pinned section goes first in it. The section starts when the left side is first drawn and stops when no kind is left.
  - Strip items gained optional `name`, `mark`, `text`, `pin` and `opens`. `paintSide` draws them, and a press on a pin item opens the side on it.
  - The strip is fitted again when the frame's height changes.
  - Escape on the side yields to an open popover.
  - A paragraph was added to the comment at the top.
- `web/src/icon.ts`: the `pin` glyph, last, after `hold`.
- `web/shell.css`: one section added at the end for the Pinned section, the finder and the strip's mark and pin labels.
  - Names wrap with `overflow-wrap: anywhere`. Amber is only for counts that wait, the accent only for the drop line and "Show all".
  - Colours come from tokens. The finder's width is set through the style object.
- `src/moxi_ui/web/*`: rebuilt with `npm run build` (client.js, page.js, servers.js, shell.css, build-stamp.txt).
- `docs/panels.md`, under `## Pins`: what a kind's block draws and sends, the Pinned section, the finder, the order, the strip, and the phone.
- `README.md`: one paragraph after the panels paragraph and one line in `## Pins`. `pin` was added to the icon list.
- `CHANGELOG.md`: one bullet under Unreleased.
- Tests: `web/test/pinned-model.test.mjs` (new), `web/test/icon.test.mjs`, `tests/test_browser_pins.py`, `tests/test_browser_home.py`, `tests/test_browser_kit.py`.

## New tests and what each proves

`web/test/pinned-model.test.mjs` (12 tests):
- The empty text names each kind announced, with hyphens as spaces and "a"/"an" right.
- The file's state is one line, and on the phone "unreadable" says its first sentence only.
- Only pins of an announced kind are drawn, in their order.
- A move by keys goes one place and names the pin that then follows, or none at the end.
- A drop names the pin that then follows, and a drop where the row already is moves nothing.
- 12 rows show, then `Show all n`, then `Show 12`.
- The strip fit: 32 px items, 6 px apart, 10 px at both ends, at least one pin, and the rest in `+n`.
- A strip label is the kind, the name now and the row's words, and the waiting count.
- A wrong report reads as none, field by field.
- The finder's options leave out a bad item and a key too long to pin.
- The filter takes every typed word from the label, the words or the key, in any case.
- The arrows walk the options and wrap, and the fold reads its kept item.

`web/test/icon.test.mjs`: `pin` is in the set.

`tests/test_browser_pins.py` (17 new tests, one of them in light and dark). Each test proves the claim its name makes:
- `test_with_no_kind_the_left_side_is_as_before_and_asks_for_no_pins`: with no kind, the left side's text and its strip are as before, and the page asks for no `ui.pins` and no `api/pin`. It also passed against the start commit's built files.
- `test_with_no_pin_the_section_says_so_and_offers_pin`: the empty text, `Pin`, and no count.
- `test_pin_from_the_finder_with_the_keyboard_alone`: Tab, typing, the arrows and Enter pin. The toast and Undo appear, and the focus comes back to Pin.
- `test_the_finder_reads_only_when_opened_says_reading_and_shows_an_error`: nothing is asked of a kind until the finder opens. "Reading…" shows after the wait, and a kind's error shows.
- `test_order_by_keys_and_by_dragging_unpin_and_the_order_after_a_reload`: Alt+arrows, a drag, Escape cancelling a drag, and Remove with its focus rule. The order is the same after a reload.
- `test_a_fold_is_kept_in_this_browser`.
- `test_a_pin_made_on_home_shows_in_a_second_tab_and_a_second_context`: the pin arrives by push in both, marked `New`.
- `test_the_strip_shows_each_pins_mark_count_and_name_and_a_press_lands_on_it`.
- `test_pins_that_do_not_fit_the_strip_end_in_one_item_and_a_waiting_pin_past_12_counts`.
- `test_thirty_pins_show_12_rows_and_ask_for_what_one_does`: 30 pins make the same requests as 1, with one read for the module's rows and nothing asked per pin.
- `test_escape_in_the_finder_over_the_page_closes_the_finder_alone`: at 900 px, with the side over the page.
- `test_a_kind_no_module_announces_is_not_drawn_nor_counted_and_stays_in_the_file`.
- `test_an_unreadable_file_says_so_and_a_pin_sets_it_aside`.
- `test_the_control_and_the_section_agree_and_a_refused_move_leaves_the_row`.
- `test_a_move_answered_late_does_not_put_back_an_older_list`.
- `test_on_the_phone_home_has_no_sides_at_390_and_the_gateway_only_reads_pins`: no Pin, finder, Remove, drag or Alt keys on the phone.
- `test_long_names_on_the_left_side_are_never_cut_open_or_as_a_strip[light/dark]`.

`tests/test_browser_home.py`: the render fixture has a pin kind and five pins, one of them gone. The render shows five rows and "not found".

## Suites run (as a non-root user, umask 022, UV_PYTHON=3.12)

| Run | Result | Wall time |
|---|---|---|
| test_pins, test_page, test_push, test_readme, test_web, test_contract | 74 passed, 0 failed, 0 skipped | 45 s |
| `-m browser`: pins, panels, home, kit, shell, borders (`-n 4`) | 200 passed, 0 failed, 0 skipped | 195 s |
| Whole package, default marks (`-n 4`) | 2172 passed, 0 failed, 15 skipped | 126 s |
| Whole package, `-m browser` (`-n 4`) | 514 passed, 0 failed, 9 skipped | 671 s |
| `npm run build`, `npm run check` | types and built files match (13 packages) | 4 s |
| Web tests (`node --test`) | 596 passed, 0 failed, 0 skipped | 2 s |
| `moxi-dev check --static` (repo root) | exit 0 | 204 s |
| `moxi-dev check --only lint` (repo root) | exit 1, see Failures | not timed |

## Five runs of the new timing tests (`-n 2`)

The `-k` selection takes the 18 new test items and 5 older ones whose names match.

| Run | Result | Wall time |
|---|---|---|
| 1 | 23 passed | 38.2 s |
| 2 | 23 passed | 38.4 s |
| 3 | 23 passed | 39.8 s |
| 4 | 23 passed | 39.9 s |
| 5 | 23 passed | 41.6 s |

## Failures and their causes

- `moxi-dev check --only lint` failed in packages/moxi-dev, at `tests/test_kit.py:960:12: DEP001 '_wmi' imported but missing from the dependency definitions`.
  - This work leaves that file alone; `git diff da5c1c2 -- packages/moxi-dev` is empty.
  - The file and that package's settings are as at the start commit, so the result there is the same. `_wmi` is a Windows-only module, which deptry here doesn't know.
  - Every other lint step passed, packages/ui's included.
- Failures met and mended while building:
  - Two kit tests and one web test used `pin` as the name of an icon the set lacks.
  - The finder's first option depended on which kind answered first.
  - The tag check refused an example label in the docs, so the examples now use "Login rework".
  - The refs check refused a stale fixture name in a docstring.
  - `not found` wrapped onto two lines.

## Scan

`timeout -s INT -k 30 600 uv run --locked moxi publishing scan --ci --rev HEAD --from da5c1c2927b5e7ad3dc65faf9569efd374fdb1fa .` on the build commit: exit 0, no output. The same scan is run again with this report as HEAD before the push. Its exit code is in the final message.

The diff was also read by hand for home paths, machine and user names, tokens and keys, and none was found. The built bundles hold "hostname", "password", "secret" and "token" exactly as often as at the start commit: these are existing identifiers on rewritten minified lines.

## Choices

All are minor, and each could be changed later without a migration. None forecloses anything unless it says so.

- A move is not optimistic: the row moves when the act answers, and one move is out at a time. A later optimistic move could reuse the same act.
- A row counts as drawn once its block sends its first report. Until then it shows the stored label.
- The empty state shows no second Pin button; the heading's Pin is the one.
- The heading's count shows only above 0.
- The fold button is named "Show pins".
- Remove shows the word "Remove", visible on hover and focus, and always where there is no hover.
- A press on the strip's `Pinned` or `+n` opens the side and focuses the heading. It does not unfold a folded section.
- A refused pin from the finder keeps the finder open with the toast.
- The section stops listening when no kind is left announced.
- "a"/"an": a single-letter kind word takes "an" for the letters said with a vowel first (f, x and so on).
- A drag starts anywhere in a row except on Remove.
- The `+n` item is named "1 more pin" in the singular.
- Kinds are ordered as `pinKinds` orders them: by module, then by block. The fixture therefore reads "a note or a round".
- The strip's floating label wraps at 320 px for pin items only. Other items keep one line.
- On the phone, the gateway fixture can't leave the launcher out. The phone test therefore checks that the gateway reads pins and offers no change, rather than a page with no kind.
- Major: none.

## Deploy steps

1. No data migration. The pins file and its routes are unchanged, and the act `move` already existed.
2. The built files are in the commit. Install the package as usual and restart the ui shell so it serves the new `client.js`, `page.js` and `shell.css`.
3. Open tabs take the new build on reload.
4. No shipped module announces a pin kind. Until one does, every page looks and asks as before.

## Requests Home makes on open

Measured with a pins fixture at 1280×900, recording every request for a second after the page settles.

- **At the start commit**, with or without a kind, and with 0, 1 or 30 pins: `push?topics=ui.modules`, then `push?topics=ui.checks,ui.modules`. There is no `ui.pins` and no `api/pin`, and no kind's block is loaded for pins.
- **No kind**: these 16 requests, the same and in the same order as at the start commit:
  - The page and its files: `GET /m/ui/`, `theme.css`, `shell.css`, `client.js`, `page.js`, `health.js`.
  - The ui's API: `api/modules`, `api/settings/review`, `api/checks` twice.
  - The fixture's scripts: `left.js`, `row-one.js`, `row-two.js`, `rows.js`.
  - The push stream: `push?topics=ui.modules`, then `push?topics=ui.checks,ui.modules`.
  - Nothing pin-related.
- **A kind, 1 pin**: the same requests, with two differences. The push stream carries `ui.pins` (`push?topics=ui.modules,ui.pins`, then `push?topics=ui.checks,ui.modules,ui.pins`), and the kind's script `rounds.js` is loaded once. The block read the pins once, and no `api/pin` is asked.
- **A kind, 30 pins**: exactly the same requests as with 1 pin, again with one read. The test `test_thirty_pins_show_12_rows_and_ask_for_what_one_does` holds this.
- With a kind and no pin, the push stream carries `ui.pins` and no kind's script is loaded until the finder opens.

## Every sentence the page shows

- Section:
  - `Pinned`, and the count.
  - `Pin` (named "Pin something").
  - The fold button, named "Show pins".
  - `Nothing pinned yet. Pin <a kind or another kind> to keep it here.`
  - `Reading…`
  - `Show all <n>` and `Show 12`.
- File lines:
  - `The pins file can't be read. Your next pin starts a new list and keeps the old file beside it.` On the phone: `The pins file can't be read.`
  - `The old pins file couldn't be read. It is kept beside the new one as <name>.`
  - `The pins file can't be opened. Pins can't be changed now.`
- Rows:
  - The name and words the kind's block reports.
  - `not found`.
  - `New`.
  - `Remove` (named "Unpin <name>").
  - Read aloud after a move: `<name>, <i> of <n>`.
- Toasts:
  - `Pinned <label>.` with `Undo`.
  - A refusal shows the words the pins act gives.
- Finder:
  - Named "Pin something".
  - The field, named "Find something to pin".
  - The list, named "Things to pin", grouped under each kind's title.
  - `Pinned`, on a thing already pinned.
  - `Reading…`, the kind's own error, `Nothing found.` and `<n> more. Type to narrow.`
  - `Enter pins, Esc closes.`
- Strip:
  - `Pinned`, or `Pinned, <n>` while n pins wait.
  - `Pinned <kind> <name>`, or `Pinned <kind> <name>, <words>`.
  - `+<n>`, named "<n> more pins" or "1 more pin".

## Tests whose claim changed

- `tests/test_browser_pins.py::test_a_page_without_the_control_asks_for_no_pins`. It used to say that Home asks for no pins. It now says that Home joins `ui.pins` exactly when a kind is announced, and asks `api/pin` for nothing. The rest of the test is unchanged.
- The tests below used `pin` as the name of an icon the set lacks, and now use `pins`. Their claims are unchanged.
  - `web/test/icon.test.mjs`: "a name it doesn't know draws nothing".
  - `tests/test_browser_kit.py::test_an_icon_named_chevron_draws_and_a_name_the_set_lacks_draws_nothing`.
  - `tests/test_browser_kit.py::test_an_icon_the_set_lacks_takes_no_room_in_a_flex_row_either`.
- `tests/test_browser_home.py`, the render test. Its fixture now has a pin kind and five pins, so the render shows the Pinned section.

## Files the brief didn't name

- `web/src/client.ts`: the one `ui.pins` subscription and the pins act live there. The section needs the whole value (the state and the aside name, not only the list) and the act `move`, and these are given to the shell through the boot deps.
- `tests/test_browser_kit.py`: two tests named `pin` as an icon the set lacks. With the glyph added, they would have failed.
- `src/moxi_ui/web/*`: the committed build output, regenerated.
