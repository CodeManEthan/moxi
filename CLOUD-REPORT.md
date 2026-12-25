effort: high

# Pins in packages/ui: report

Start commit: `418dc17c0114805a85ec326dfb22c8a0cdee8dc4` (merge "loadout-asks-the-placer",
2026-12-24, on origin/ci/main). Branch: `claude/cloud-usp-b2-pins`. Nothing of this stage
was in the start commit; all of it is built here.

## First: points outside the text's file list

- The web build writes files outside packages/ui: `tools/web/client.d.ts` (the shared
  declarations of `/m/ui/client.js`, which gain `Pin`, `PinAnswer`, `pin`, `unpin`,
  `pins` and `ComponentInfo.pin_kind`) and the `build-stamp.txt` of the twelve other
  packages with pages (cache, comms, launcher, loadout, projects, repo, rounds, services,
  sessions, statusline, turns, usage), whose stamps hash that shared file. They are
  built files only, as in earlier client.ts changes (e.g. 0d9ced473); `npm run check`
  refuses the tree without them. No source outside packages/ui changed.
- No point of the text was left as the code has it: nothing in the start commit
  contradicted it.

## What was built, file by file

- `src/moxi_ui/pins.py` (new): the store. `Pins(path, *, on_changed, clock)`, `value()`,
  `read()`, `add`, `remove`, `move`; `change_file(path, edit)` (the change itself, through
  `files.update` only); `read_file`, `parse`, `is_kind`, `is_key`, `is_label`; the
  set-aside copy `pins.unreadable[-n].json`; a private `_Unchanged` exception leaves the
  update with no write. One `asyncio.Lock` holds each read and change from the file work
  to `on_changed`. The docstring says a change made by hand shows at the next read or
  change.
- `src/moxi_ui/module.py`: `STORES["pins"]` as given, and the comment over `STORES`.
- `src/moxi_ui/page.py`: `PINS_SHAPE` (label marked `scrub`, key unmarked),
  `PINS_REFUSED`, handlers `pins` and `pin`, `_pin_body` (the 400s), the two routes;
  `_COMPONENT` gains `pin_kind`; the module docstring's route list.
- `src/moxi_ui/push.py`: `pins` in `OWN_TOPICS` and `own_shapes()`; the docstrings that
  list the shell's own topics (`ui.checks` was missing from the module docstring's list
  and is named there now too).
- `src/moxi_ui/serve.py`: `Shell.pins` built beside `Checks`, its value published as
  `ui.pins` at once and at each read and change.
- `src/moxi_ui/snapshot.py`: `_pin_kind` and its refusals; `pin_kind` on every component
  (null where not declared); `icon` kept for a `pin_kind` block as for a panel block;
  `check_components`' docstring.
- `web/src/pin.ts` (new): `<moxi-ui-pin>` and its pure helpers (`pinsOf`, `isPinned`,
  `refusalText`, `isPinKind`, `isPinText`, `NO_ANSWER`).
- `web/src/client.ts`: header comment; `Pin`, `PinAnswer`, `ComponentInfo.pin_kind`;
  `pins`, `pin`, `unpin` with one shared `subscribe("ui", "pins")`; `definePin(...)` at
  start. Lines added only; the views import line gained `pinKinds`.
- `web/src/views.ts`: `PinKind`, `pinKinds(modules)`; `homeBlocks` skips a `pin_kind`
  block; `ModuleView` components carry `pin_kind`.
- Docs: `docs/panels.md` `## Pins` (file, routes and topic, declaring a kind with an
  example, the calls and the control, `own`, the phone; says no shipped module announces
  a kind yet); `README.md` `## Pins`; `CHANGELOG.md` one bullet at the top of Unreleased.
- Built: `src/moxi_ui/web/client.js`, `page.js`, `servers.js`, `build-stamp.txt`, and the
  files named above.

No web/src source beyond the foreseen `pin.ts`, `client.ts` and `views.ts` was needed.

## Tests added, and what each proves

`tests/test_pins.py` (no browser for the store part):
- the file's place (`pins/pins.json`) and the declared store;
- add, add again (place and `at` kept, label taken), remove, move before and to the end,
  remove of a gone pin, a move of a gone pin and to a gone pin; the file's form and field
  order, the lock beside it, no temp file, and a new `Pins` reading it once;
- any kind word kept; bad kind/key/label refused with `ValueError`;
- twenty adds at once through `Pins`, and twenty from two threads through `change_file`;
  all kept;
- eleven kinds of unreadable file (empty, not JSON, not UTF-8, list, null, no version,
  version 2, version as string, version `true`, no pins, pins not a list): state
  `unreadable`, then the change sets the old bytes aside and the list starts with the new
  pin, state `aside` with the copy's name;
- the second unreadable file takes `-2`, the same bytes reuse the first copy;
- a copy that can't be written (monkeypatched) fails the change and leaves the file;
- an `OSError` on writing and on reading (monkeypatched, not file permissions)
  overwrites nothing; state `unavailable`;
- one bad entry and a duplicate kind+key are left out alone;
- 600 pins, all kept and all in the answer;
- a change that changes nothing leaves the bytes and the mtime alone (and a missing file
  missing);
- a hand edit shows at the next read;
- the gateway's table has the read, not the act; a host path in a label is cut by
  redaction and on the phone's `ui.pins` stream;
- through a real test shell: each answer of both routes, the fourteen 400s naming their
  key, the act without the key and with a body that is not JSON refused with the same
  status as Settings' act (403, 400); a 422 with the words when the file can't be read
  (a folder in its place), and `unavailable` on the read; `ui.pins` on joining and after
  a change, to two streams; pins and a `move` order stand after a new shell starts on the
  same state.

`tests/test_snapshot.py` (added tests only): the good `pin_kind` declaration and its icon;
`pin_kind` null on every other component and `icon` null without `panel` or `pin_kind`;
thirteen refusals.

`web/test/views.test.mjs` (added tests only): `homeBlocks` skips a `pin_kind` block;
`pinKinds` by module then name, first of a kind standing, absent and broken modules and
non-blocks left out, icons read by `iconName`.

`tests/test_browser_pins.py` (new; its fixture shells leave out every installed module
but ui):
- `test_a_page_without_the_control_asks_for_no_pins`: Home and the fixture's `plain`
  page, with the kind declared and without: no `ui.pins` in the push address and no
  request with `api/pin`; the same page with the control does ask for the topic;
- `test_a_page_of_30_rows_makes_the_same_requests_as_a_page_of_one`;
- pin and unpin with the mouse (names, no `aria-pressed`, focus kept, same size, toast and
  Undo, no toast on unpin, no press reaching the row), with the keyboard alone (Tab,
  Enter, Space), and through `toggle()`;
- while the request is out: `aria-disabled`, focus kept, a second press sends nothing;
- a refusal's toast (422 words; no answer);
- a pin made in one tab shows in a second page of the same context and in a second
  context with no reload, and after a reload;
- `Pin` shows on hover, on keyboard focus and where the row sets `--moxi-pin-shown`;
  `Pinned` always;
- an unannounced kind draws nothing and asks nothing; with `own` it draws and pins; with
  no kind announced at all the control is empty;
- on the phone (a gateway shell and the phone bridge) the control draws nothing, `pins()`
  reads, and `pin()` changes nothing;
- the calls: answers of `pin`, `unpin`, `pins`; the function that ends `pins`; TypeErrors;
- `ui_clip_check` with long names, light and dark; roles and names by `get_by_role`.

Tests whose claim changed: none. No test was removed, loosened or skipped.

## Suites run (in packages/ui, as an ordinary user, umask 022, UV_PYTHON=3.12)

| run | result | wall |
|---|---|---|
| test_pins, test_checks, test_snapshot, test_page, test_push, test_readme, test_web, test_contract, test_gateway_redact, test_gateway_access, test_keep_sorted (-n 4) | 357 passed, 1 skipped | 44 s |
| -m browser: test_browser_pins, test_browser_panels, test_browser_home, test_browser_shell, test_browser_borders (-n 4) | 128 passed | 258 s |
| whole ui suite, units and browser (`-m "not slow and not build and not live"`, -n 4) | 2637 passed, 24 skipped, 0 failed | 786 s |
| after a last import tidy in page.py: test_pins, test_page, test_snapshot | 147 passed, 1 skipped | 19 s |
| `npm run build`, `npm run check` | "13 package(s), types and built files match" | |
| web tests (`npm test` in packages/ui/web) | 576 pass, 0 fail | 2 s |
| `moxi-dev check --static` | exit 0 (names, ruff, release, pronouns, machine, times, reads, starts pass) | 281 s |
| `moxi-dev check --only lint` | ui passes; exit 1 only for moxi-dev's known `_wmi` finding (packages/moxi-dev/tests/test_kit.py:960, DEP001), present at the start commit | ~3 min |

Five runs each under `-n 2`:
- test_pins.py: 29 passed ×5 (12.1, 13.4, 12.2, 11.6, 13.3 s).
- test_browser_pins.py: 15 passed ×5 (24.4, 24.8, 25.4, 26.4, 25.7 s).

Failures met and mended on the way: the static check's FBT001 (a bool positional in
`_pin_kind`, now keyword-only), MX3 (a test name and a local named folder), and the
release check's relative README link (now the versioned GitHub link the check names).

Sandbox notes: the pinned Playwright wants Chromium build 1248; a folder of symlinks to
the installed 1243 builds, given as PLAYWRIGHT_BROWSERS_PATH, let every browser test run
(none skipped for want of a browser). uv prints deprecation warnings for `native-tls`.

## Requests

Home at 1280 px on a fixture shell, measured twice at the start commit and twice at the
end; the same 15 each time:
`GET /m/ui/`, `/m/ui/theme.css`, `/m/ui/shell.css`, `/m/ui/client.js`, `/m/ui/page.js`,
`/m/ui/health.js`, `/m/ui/api/modules`, `/m/ui/api/settings/review`, `/m/ui/api/checks`
(twice), `/m/ui/api/push?topics=ui.modules`, `/m/ui/api/push?topics=ui.checks,ui.modules`,
`/m/fixture/rows.js`, `/m/fixture/row-one.js`, `/m/fixture/row-two.js`.

The fixture's rows page:
- 1 row: `GET /m/fixture/rows/1`, `/m/ui/theme.css`, `/m/ui/shell.css`,
  `/m/ui/client.js`, `/m/ui/api/modules`, `/m/ui/api/settings/review`,
  `/m/fixture/pins-page.js`, `/m/ui/api/push?topics=ui.modules`,
  `/m/ui/api/push?topics=ui.modules,ui.pins`.
- 30 rows: the same, without the first push open in that run:
  `.../push?topics=ui.modules,ui.pins` only. Whether the stream opens once or opens anew
  once for the topic depends on whether the stream's first open and the page's
  subscription meet; the test allows that one reopen and holds every other request equal.
  No request is made per pin.

## Every sentence a person can see

- The control: `Pin`, `Pinned`; accessible names `Pin <label>`, `Unpin <label>`.
- Toasts: `Pinned <label>.` with the action `Undo`; a refusal's words; `No answer from the
  shell. Nothing was changed.`; for a refusal without words (a 403, or the phone's 404 if
  a page calls `pin` there): `The shell refused the change (status <n>). Nothing was
  changed.`
- The act's 422: `The pins file can't be read or written. Nothing was changed.`
- The Modules page's refusal reasons: `its pin_kind is <value>, not lower-case words
  joined by hyphens`; `its pin_kind is <value>, longer than 32 characters`; `it has
  pin_kind but is not a block, or it also has home, home_as or panel`; `it has pin_kind but
  no string attribute key` (and `find`); `it has pin_kind but has a required attribute`.
- A page's developer may see the TypeErrors: `pins takes a function`; `pin takes kind as a
  string that is not blank` (likewise key, label, and for `unpin`).

## The two routes as built

`GET /m/ui/api/pins` (read, gateway): 200 `{pins: [{kind, key, label, at}], state, aside}`;
`state` `ok` | `unreadable` | `aside` | `unavailable`; never refuses for the file (an
`OSError` answers 200 with `unavailable` and the list last read).

`POST /m/ui/api/pin` (act, desk only; the route table's cookie, key, Fetch Metadata,
Origin and JSON gates): 200 with the whole new value. 400 `{"error": "<reason>: <key>"}`:
- the table's own: `missing key: act|kind|key`, `not one of its values: act`,
  `over its max length: kind|key|label|before_kind|before_key`, a non-string value, and
  a body that is not JSON;
- the handler's: `not lower-case words joined by hyphens: kind`; `not one line, or blank:
  key`; `only add takes it: label`; `missing key: label` (add without label); `not one
  line, or blank: label`; `only move takes it: before_kind` (or `before_key`, whichever is
  sent, on another act); `missing key, which goes with the other before_ key:
  before_kind|before_key`; `not lower-case words joined by hyphens: before_kind`; `not one
  line, or blank: before_key`.
422 `{"refused": "The pins file can't be read or written. Nothing was changed."}` for an
`OSError`, logged with its traceback. Without the key: 403 (empty), as every act.

## Choices (each minor; none forecloses anything unless said)

1. A change on an unreadable file writes the new list even when the change itself would
   change nothing (e.g. `remove` of a pin that isn't there): the file is set aside, so
   leaving it unreadable would set it aside again at the next change.
2. `state` is `aside` for the rest of the shell's life once a file was set aside, while
   the file reads well; a later unreadable file or `OSError` shows `unreadable` or
   `unavailable` with `aside` null, and a later set-aside names its own copy.
3. On an `OSError`, the value keeps the list last read (with `unavailable`) rather than an
   empty one.
4. "One line" refuses every line break Python's `splitlines` knows (`\n`, `\r`, `\v`,
   `\f`, `\x1c`-`\x1e`, `\x85`, `\u2028`, `\u2029`), in the store, the route and the
   control alike. Caps count code points, as the route table's `Field.max` does.
5. A kind is `[a-z0-9]+(-[a-z0-9]+)*`, the shell's word for "lower-case words joined by
   hyphens" elsewhere, so digits are allowed.
6. A `pin_kind` over 32 characters has its own reason, `longer than 32 characters`.
7. The file is written UTF-8 without escaping, indented one space, with a final newline,
   mode 0600 (the core's `atomic_write` default).
8. Only Enter and Space (and clicks) are kept from the row; other keys, such as Tab or a
   page's list keys, still reach the page while the control has focus.
9. Both words sit centred in one grid cell; on a coarse pointer the button's height is the
   kit's `--moxi-control-height` instead of 26 px, for touch.
10. `pins(fn)` calls `fn` at once when the tab already holds the list, else at the first
    value; an act's answer is taken only while some caller listens (with none there is
    no list to keep). Equal lists are not told twice.
11. A failed Undo shows the refusal's toast.
12. A control with a bad kind, a blank key or label draws nothing rather than throwing.
13. `homeBlocks` skips a `pin_kind` block although such a block can't ask for home.
14. The fixture page replaces the copied fixture's page script
    (`COMPONENTS["page"]["script"] = "pins-page.js"`) rather than adding a module; its
    routes `rows/<n>`, `plain`, `lane`, `own`, `long` give each case.
15. The phone test's shell comes from `gateway_shell`, which fixes `leave_out` to the
    tunnel, so it can't leave launcher out; it reads only the fixture's page, not Home's
    layout.
16. The push.py module docstring's list of the shell's own topics now names `ui.checks`
    too, since it lists them all.

## By-hand look

The fixture's rows page at 390, 1280 and 1920 px, light and dark, with one row hovered and
one with keyboard focus, and the long-names page at 390 px: `Pin` dim and `Pinned` in the
text colour, both in the row's small size; neither state moves anything beside it; the
focus ring is the kit's accent ring; long names wrap in their own column and the control
keeps its width. Nothing looked wrong, so nothing was mended. No picture is committed.

## For the lead

- No deploy step, no config, no migration: the `pins` folder is made at the first pin.
  ui declares one more store (`pins`, kept, not rebuildable), which the core's store
  listing and a purge will show.
- The other packages' build stamps and `tools/web/client.d.ts` in the build commit come
  from the web build (see the first section).
- Not run here, as the text says: the time on real data, and test_pins.py and
  test_browser_pins.py on Windows and macOS.

## The scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from
418dc17c0114805a85ec326dfb22c8a0cdee8dc4 .` exited 0 and printed nothing, over both
commits and the tree (run before this report's last amend and again after it). My own
read of `git diff 418dc17..HEAD` found no home path, machine name, user name, token or
key: the one repository URL is the versioned docs link the release check asks for, and
the one home folder is the example `/home/you/...` in a test's label.
