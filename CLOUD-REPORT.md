# Cloud report: services, the switch's label and who is in the slots

effort: high

Start commit: `decb3eec46c4963daf6fee25a47012092734d5fa` (Merge branch 'own-sessions-start',
2026-12-25), checked out as `claude/cloud-usf-b1-switch-and-slots`.

Nothing of this was in the start commit: `/api/row` had no label, and `slotsConfirm` named
each session by slots' label alone. Every point was built. No point was left as the code
had it.

## What was built, file by file

- `packages/services/src/moxi_services/page.py`: `ONE` (`/api/row`) gains `switch_label`,
  a nullable string marked `redact`; the module docstring's route table and marks note say
  so.
- `packages/services/src/moxi_services/pagehandlers.py`: `switch_label(found)` reads the
  `label` of the row's switch key from its module's settings schema (`moxi.config`); null
  for a row with no switch, a key with no label (a switch table's entry, such as
  `adopted.<name>`, among them) and a schema that can't be read (logged once). `row()`
  puts it in its answer. Added to `__all__` in its sorted place.
- `packages/services/web/src/opened-model.ts`: `One.switch_label`; the `Switch` line at the
  desk reads `<label>: on|off|can't be read`, key dim after it; without a label, or on the
  phone, exactly as before.
- `packages/services/web/src/feed.ts`: `parseOne` reads `switch_label` (absent reads null,
  a non-string refuses the value); header comment.
- `packages/services/web/src/slots-model.ts` (new): `parseInSlots` (launcher's
  `/api/running` by slot; a slot two entries claim, or one whose entry has no name, holds
  none; a value not `up` holds none), `parseTurns` (turns' `/api/sessions`: `listed`
  required, the same trust rule as turns' `facts-model.ts` `liveEntry`/`liveOf`: facts
  read under the same id, `stale === false`, `unread_since === null`, `turn_open` a bool,
  a claim on two rows left out), `slotWords` and `slotNames` (the wordings), and
  `NAMES_WAIT_MS` (1500).
- `packages/services/web/src/acts-model.ts`: `slotsConfirm` takes an optional
  `names` map by slot; at the desk a named slot reads its words, any other as before. The
  count, the question, the go button and `sends` are computed from `ends` alone, as before.
- `packages/services/web/src/page.ts`: `#slotsAsk` starts `#slotNames()` beside the
  `/api/ends` read (desk only); `#slotNames` reads launcher's `api/running` only when
  `installed("launcher")`, and turns' `api/sessions` only when `installed("turns")` too,
  each raced against `NAMES_WAIT_MS` and never rejecting. The header comment says so.
- `packages/services/src/moxi_services/web/page.js`, `build-stamp.txt`: rebuilt with
  `npm run build`; `npm run check` matches.
- `packages/services/README.md`: the opened row's `Switch` line; the slots warning's names
  and the 1.5 s reads.
- `packages/services/CHANGELOG.md`: two bullets at the top of `## Unreleased`.

Source files the brief didn't name: `web/src/page.ts` (the page is where the two reads
run beside `/api/ends`), and the new `web/src/slots-model.ts` (the reads' parsing and the
wordings, kept apart from `acts-model.ts` so the Node tests drive them). `slotsuse.py`
was read and needed no change: the guard is untouched.

## Tests added, and what each proves

Python (`packages/services/tests`):
- `test_page.py::test_one_rows_read_gives_its_switchs_label_or_null`: `/api/row` gives a
  fake module's labelled switch's label and services' own `alerts` label; null for a
  switch with no label, a switch table's entry (`adopted.backup`) and a written row; the
  list's rows carry no label.
- `test_page.py::test_a_switchs_label_is_marked_so_the_gateway_sends_it_null`: the
  exported shape of `switch_label` is a nullable string marked `redact`.
- `test_browser_phone.py::test_a_switchs_label_reaches_the_desk_and_not_the_phone`
  (browser, both clock arrangements): through the real gateway, `/api/row`'s
  `switch_label` is null while the desk's read gives `Alert on failing checks`, and the
  phone's `Switch` line shows the state and key only.
- `test_browser_slots_names.py::test_the_warning_names_each_session_from_launcher_and_says_from_turns_whether_it_works`:
  with stand-in answers for launcher and turns; neither is read before the warning is
  asked for; a turns read that never answers leaves launcher's names alone and the
  warning still comes; with turns answering, `fix the tests in slot 1, working, 2
  subagents busy`; a failed launcher read gives slots' own words; the press sends
  `{"act": "stop", "id": "slots/server", "ends": 3}`.
- `test_browser_slots_names.py::test_with_neither_installed_the_warning_reads_as_the_slots_give_it`:
  a shell leaving launcher and turns out; slots' words, neither route requested, no
  mention of either, the same body sent. (This one would pass without the new code as
  well; it holds the rule that absent modules are not asked.)

Node (`packages/services/web/test`):
- `slots-model.test.mjs` (new, 8 tests): working with 1 and 2 subagents busy; last
  active with a time and with none; turns absent, failed, not a list, or not yet
  listed; facts that can't be trusted (stale, another id, unread run, no facts, no
  bool) and a claim on two rows, another harness; an entry with no session id; two
  entries on one slot, an entry with no name, entries not in the slot or with a bad
  slot; launcher absent, failed, not `up`, not a list; and in every case the question,
  go button, other lines and `sends` equal `/api/ends`' own, on Stop and Restart, the
  phone without names, and unread slots with no names.
- `opened-model.test.mjs` (in the Moxi row test): the `Switch` line with a label (on,
  off, can't be read), on the phone, with a null label and with no row read.
- `feed.test.mjs`: `parseOne` reads `switch_label`, and refuses a non-string.

Tests whose claim changed:
- `test_page_table.py::test_commands_are_redact_a_working_dir_path_and_every_sentence_redact`:
  its set of `redact` leaves gains `/api/row switch_label`.
- `feed.test.mjs`, "an opened row's own read and the slots' read parse...": the parsed
  value now carries `switch_label: null`, and one more bad field.

No test was removed, loosened or skipped.

## Suites run (in `packages/services`, as an ordinary user, umask 022, UV_PYTHON=3.12)

- `pytest -q -n 4 -m "not browser"`: 2144 passed, 1 skipped, 0 failed; 44 s wall.
- `pytest -q -n 4 -m browser`: 176 passed, 0 failed, 0 skipped; 215 s wall.
- `npm test` in `web/`: 116 tests, 116 passed; under 2 s.
- `npm run check` (root): "13 package(s), types and built files match".
- Five runs, `-n 2 -m browser`, of `test_browser_slots_names.py` and the new phone test
  (the warning waits on a 1.5 s limit and a hanging route): 4 passed each time, 15-19 s
  wall each.

From the repo root:
- `uv run --locked moxi-dev check --static`: exit 0 (every step pass).
- `uv run --locked moxi-dev check --only lint`: exit 1, from moxi-dev alone: deptry's
  `_wmi` finding in `packages/moxi-dev/tests/test_kit.py`, known from this sandbox.
  services' lint passes (an earlier test import of `moxi_ui` broke the "optional module
  only through moxi.modules.load" contract; that test now checks the exported mark, and
  the gateway's null is proved by the phone browser test).

Sandbox setup used: the pinned Playwright wants Chromium build 1248; a folder of symlinks
named for it, pointing at the installed 1243 builds, given as PLAYWRIGHT_BROWSERS_PATH.

## Choices

- Minor: the `Switch` line with a label reads `<label>: on` (the label, a colon, the
  state), the key dim after it as before. Forecloses nothing.
- Minor: a switch that is a switch table's entry (`<table>.<entry>`) has no label of its
  own; the table's label is not used for it, so it reads null. Forecloses nothing.
- Minor: an entry with no session id still matches its slot by `where` and gives its name
  (`<name> in slot 4`), but takes no turn state, since turns' sessions are joined by
  harness and session id. Forecloses nothing.
- Minor: an entry with no name in a slot still counts as a claim of it, so with a second
  entry the slot names neither, and alone it names nothing (no name to give).
- Minor: busy subagents are said only in the `working` wording, as the brief words it;
  launcher's `waits` of another kind (`agents`, `holds`) add nothing.
- Minor: the short limit is 1.5 s (`NAMES_WAIT_MS`), counted from when both reads start
  beside `/api/ends`; the warning waits for them at most that long past the slots' own
  read. Launcher's first `/api/running` call after its server starts can wait up to 3 s
  for its first join pass, so the very first warning after launcher's server starts may
  show slots' words. Forecloses nothing.
- Minor: turns is read only with launcher installed (its word is joined through a launch).
- Minor: the opened row's `Needs it` line still names sessions by slots' labels; the brief
  scopes the names to the warning.

## Scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from
decb3eec46c4963daf6fee25a47012092734d5fa .`: exit 0, no findings printed (run over both
commits, and again after this section was written). My own read of the diff found no
home path, machine name, user name, token or key.

## Deploy steps

None: no config, setting or store change.

## For the lead before the local checks

- The `ui` page bundle is unchanged; only services' `page.js` and stamp are rebuilt.
- Existing browser tests in `test_browser_page.py` now also ask launcher's and turns' real
  page servers (both installed in the workspace) when a slots warning is asked for; their
  words stay slots' own, as no launch runs there, and they all passed here.
