effort: high

# Report: `<moxi-ui-toggle>`, the shared on/off switch

## First

- Nothing in the text had to be left as the code has it; every point is built.
- The name `toggle` stands: CONTRIBUTING's rules on names cover config keys, flags, CLI
  verbs and code names, and none of them speaks against an element called `toggle` or an
  attribute called `on` (the "no config key named `on`" rule is about config keys).
- Forced colours: the Settings page's switch at the start commit showed its edge there, but
  its knob is a background, which forced colours paint as the ground, so on and off looked
  alike. The element adds one rule inside `@media (forced-colors: active)`: the knob is
  drawn by a 6 px edge in the current colour, so it shows and its place tells the state. No
  system colour keyword and no literal colour is used.
- A fault seen and left alone (the text says `<moxi-ui-switch>` stays exactly as it is):
  `switch-model.ts` `stepTo` builds `{ ...event, key }` from a real `KeyboardEvent`, whose
  `altKey`/`ctrlKey`/`shiftKey`/`metaKey` are getters a spread drops, so the segmented
  switch's arrows step even with a modifier held. The toggle's model names the parts one by
  one for the same reason, and a Node test holds that.

## Start commit

`1afbf46ad78a2779ab75ac8dcc86e404dcb077c9` (Merge branch 'memory-list'), checked out as
`claude/cloud-cost-b3-switch`. Nothing of the toggle was there before.

## What was built, file by file

Source (10 files):

- `packages/ui/web/src/toggle-model.ts` (new): the attributes (`on`, `disabled`, `label`,
  `tone`), the event name `moxi-toggle-change`, the one tone `danger` (`toggleToneOf`),
  the name a label gives (`toggleNameOf`: none for unset or blank), what a key does
  (`toggleKeyOf`: `ask` for Space or Enter alone pressed once, `hold` for the same held
  down, null for a key with a modifier or any other key), and the state a press asks for
  (`askedOf`: the other one, none when disabled). It reuses `isSelectKey` from
  `tabs-model.ts`.
- `packages/ui/web/src/toggle.ts` (new): `defineToggle()`, defined once, plain DOM calls,
  one adopted stylesheet. The host is the switch: `role="switch"` (kept if the page set
  one), `aria-checked`, `aria-label` from `label` (it takes away only an `aria-label` it
  set itself, so a page's own `aria-label`/`aria-labelledby` stands), `tabindex="0"`, and
  for `disabled` no tabindex and `aria-disabled="true"`. Its state for the stylesheet is
  two custom states (`:state(on)`, `:state(danger)`), as `row.ts` and `rail.ts` use. The
  knob is a span in its shadow root. A click asks; a keydown asks for `ask`, and
  `preventDefault()`s `ask` and `hold`, so Space never scrolls and a held key asks once.
  The event bubbles and is composed. It never sets `on` itself.
- `packages/ui/web/src/client.ts`: the element in the first comment's list, the import,
  `defineToggle()` after `defineSwitch()`, the doc comment on `ToggleElement`, the
  `ToggleChange` detail type (`{on: boolean}`) beside `SwitchChange`, and
  `"moxi-ui-toggle"` in `HTMLElementTagNameMap` after the segment. Nothing else moved.
- `packages/ui/web/src/settings.ts`: `#control`'s case `"switch"` and `#entry` draw
  `<moxi-ui-toggle>` with the same label, `data-control` and disabled state, and act on
  `moxi-toggle-change` with `event.detail.on` where the click passed `!on`. `#row` hands
  its `warned` (the condition that set `.set.dg`) through `#control` and `#under` to
  `#entry` as `{ danger }`, and each puts `tone="danger"` where it is true. The four `.sw`
  rules and `.set.dg .sw[...]` are gone; nothing of the old switch is left. No code found
  a control by `button`, `.sw` or tag (the two focus calls find inputs), and focus is kept
  because Lit keeps the same element and changes only its attributes.
- `packages/ui/web/test/toggle.test.mjs` (new): the model's Node tests.
- `packages/ui/tests/test_browser_toggle.py` (new): the element in a browser.
- `packages/ui/tests/test_browser_borders.py`: three toggles in the kit (off, on, on in
  the danger tone) with their edges, and the Settings page's switch found by
  `moxi-ui-toggle[data-control='plain.three']`.
- `packages/ui/tests/test_browser_settings.py`: one selector (below).
- `packages/ui/README.md`: in "The popover and the switch", one line after the segmented
  switch's paragraph saying which is which, then the toggle's paragraph (when to take
  which), an example, its table of attributes and event, and a paragraph on role, focus,
  keys, size and forced colours.
- `packages/ui/CHANGELOG.md`: one bullet at the top of `## Unreleased`.

Built by `npm run build` from the root (not by hand): `packages/ui/src/moxi_ui/web/client.js`,
`page.js`, `build-stamp.txt`, the stamps of cache, comms, launcher, loadout, projects, repo,
rounds, services, sessions, statusline, turns and usage, and `tools/web/client.d.ts`.
`npm run check` then: "13 package(s), types and built files match".

No source file was needed beyond those foreseen; the count is under the guess because the
kit page the text names is the kit `test_browser_borders.py` builds (`#kit-switch` stands
there); the fixture module's kit page holds none of the shared controls.

## The Settings page's switch, start commit and this commit

Read with `getComputedStyle` on every `[role=switch]` of the Settings page (the host for the
new element, its shadow `.knob` for the knob; the button and its `::after` at the start),
24 properties of the switch and 8 of the knob, at 1280 px and 400 px, in plain light and
midnight-neon dark, in three shells: the fixture (off, a disabled switch-table entry, `loud`
on after a click, focused by Tab, after Space, after Enter), the fixture with page fields
(`loud` on in a row whose change can hurt), and the fixture with `loud` locked (disabled).
All 6 runs, every phase and every switch: **0 differences**. The same values both times:

| state | size | ground | edge | knob | other |
|---|---|---|---|---|---|
| off | 36 × 20, 1px solid, radius 10px | `--moxi-bg-raised` | `--moxi-text-dim` | 12 × 12 at 3px/3px, `--moxi-text-dim` | cursor pointer, opacity 1 |
| on | same | `--moxi-text` | `--moxi-text` | at 19px, `--moxi-bg` | |
| on, dangerous row | same | `--moxi-danger` (light rgb(176, 60, 6), dark rgb(255, 116, 97)) | `--moxi-danger` | at 19px | |
| disabled | same | as off | as off | as off | opacity 0.6, cursor not-allowed |
| focused by key | same | | | | outline 2px solid `--moxi-accent`, offset 2px (dark rgb(167, 139, 250)); none after a click |

The page scrolled not at all by Space or Enter in either version.

## Tests added or changed

- `web/test/toggle.test.mjs` (8 tests): the four attributes and the event name; `danger`
  the one tone, any other word (`warn`, `Danger`, padded) none; a label names as given, an
  unset or blank one names nothing; Space or Enter alone once asks; held asks no more but
  is still taken; a key event read through getters (as a browser's is) still holds;
  modifiers and other keys ask nothing; a press asks for the other state, disabled none.
- `tests/test_browser_toggle.py` (13 tests): role, state, name and `data-control` on one
  element, the name following `label`; a blank label sets none, and the page's own
  `aria-labelledby`/`aria-label` stands, while one it set goes with `label`; 36 × 20, edge,
  radius, colours and knob place off and on, in light and dark, and `hidden`; the danger
  tone only while on, any other tone as unset; a click asks once and the page sets it, the
  focus staying; it never changes by itself; Space and Enter once a press, focus kept
  through the press and through the page's change, one tab stop; a held key asks once, a
  key with a modifier or another key nothing; Space does not scroll the page (and Space on
  a plain element of the same page does, so the page could scroll); disabled: not a tab
  stop, `aria-disabled`, `to_be_disabled()`, the look, nothing sent for clicks or keys, and
  enabled again it sends; the event crossing a shadow root, composed, retargeted to the
  host; forced colours: the edge shows, the knob is drawn and its place tells the state.
  All are red at the start commit (no such element there).
- `tests/test_browser_borders.py`: claim grown, none loosened: the kit now holds three
  toggles, edged `--moxi-text-dim` off, `--moxi-text` on, `--moxi-danger` on in the danger
  tone, in all four colour sets at both widths. Changed selector lines:
  - `_assert_edges(settings.locator("button.sw[data-control='plain.three']"), ...)` →
    `moxi-ui-toggle[data-control='plain.three']`, colour unchanged (`text-dim`), label
    `settings moxi-ui-toggle`;
  - `settings.locator("button.sw[data-control='plain.three']").click()` → the same tag.
- `tests/test_browser_settings.py`: one line, in
  `test_the_phone_group_shows_the_gateway_each_phone_its_activity_and_revokes_one` (line 1055):
  `expect(access.locator("button[role=switch]")).to_have_count(0)` →
  `expect(access.locator("[role=switch]")).to_have_count(0)`, which still proves no switch
  is there, of any tag. Every other line there already finds `[role=switch][data-control=...]`
  and is unchanged. No test's claim changed.
- No other package's test finds a switch on ui's Settings page (cache's
  `test_browser_questions.py` only checks the address it navigates to); nothing changed
  there.

## Suites run (as an ordinary user, umask 022, Python 3.12)

| run | result | wall |
|---|---|---|
| `npm test` in packages/ui/web (all Node tests) | 590 passed, 0 failed | 1 s |
| ui, default tier (55 non-browser files, chunks of 8, `-n 4`) | 2124 passed, 15 skipped, 0 failed | 160 s |
| ui, browser tier (all 26 browser files, chunks of 3, `-n 4`) | 437 passed, 9 skipped, 0 failed | 663 s |
| touched browser files during the work: borders, popover, toggle | 40 passed | 50 s |
| touched: settings, settings_timed | 77 passed | 312 s |
| whole suite total | 2561 passed, 24 skipped, 0 failed | |

The skips are the suite's own (platform- and tool-gated). The `slow`/`build` tiers hold two
1 GiB upload tests, unrelated, not run. `npm run check`: types and built files match.

Five runs of `tests/test_browser_toggle.py` under `-n 2`: 13 passed each time (14.9 s,
13.9 s, 14.6 s, 16.3 s, 14.1 s).

## Checks

- `moxi-dev check --static`: exit 0 (tags, refs, names, ruff, release, pronouns, machine,
  times, reads, starts pass).
- `moxi-dev check --only lint`: exit 1 on the one known finding only, deptry's `_wmi` in
  packages/moxi-dev/tests/test_kit.py; every other package's lint passes.

## Failures and their causes

- During the work: a held Space scrolled the page, because the first model spread the
  `KeyboardEvent` (see "First"); fixed, and held by a Node test and the browser test.
- None at the end.

## The other packages' own switches (left unchanged)

- services (`web/src/panel.ts`, `input.sw` type checkbox, `role="switch"`, `name="enable"`,
  26 × 14 px, set through `.checked` and `@change`): not as it is; the toggle is 36 × 20 and
  is no form control, so the panel's form would read its state itself.
- repo (`web/src/page.ts`, `button.sw`, 23 × 13 px, beside each piece's name): its
  behaviour fits (a press asks, the page sets it), but not its size; it could take the
  element as it is only at 36 × 20.
- statusline (`web/src/page.ts`, a `moxi-button moxi-small switch` with the words On/Off,
  a dot and `aria-label` "Turn on …"): not as it is; it is a labelled button with words, a
  different look.

## Decisions the text left open

- Disabled: the tabindex is taken away (no tab stop, and not focused by a click, as a
  disabled button), not set to -1. Minor; forecloses nothing.
- The danger tone reaches `#entry` as an options object `{ danger }` on `#control`,
  `#under` and `#entry`, rather than a bare boolean argument. Minor.
- The browser test lives in a new file rather than beside the segmented switch's, which
  reads better with 13 tests. Minor.
- The README keeps its heading "The popover and the switch" (other work is open on the
  README); the toggle's part stands under it after the segmented switch's. Minor; a later
  rename is free.
- Space and Enter held with a modifier are left to the page (Shift+Space scrolls as it
  does elsewhere). Minor.

## For the lead

- No deploy step: no config, settings or store change. ui's interface numbers and
  `CONTRACT` are unchanged (client.js's exports only grew).
- The build commit holds the stamps of 13 packages' web folders and `tools/web/client.d.ts`,
  as the build wrote them.
- The browser tests ran on a Chromium a build older than the pinned Playwright wants (a
  folder of links named for the wanted build); Windows and macOS runs are left to the
  local checks.

## Scan

`moxi publishing scan --ci --rev HEAD --from 1afbf46ad78a2779ab75ac8dcc86e404dcb077c9 .`:
exit 0, no findings (its only output was uv's two notices that the `native-tls` setting is
deprecated). It was run over the build commit and this report commit; my own read of
`git diff 1afbf46ad78a..HEAD` found no home path, machine name, user name, token or key.
