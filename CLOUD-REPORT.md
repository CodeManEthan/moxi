effort: high

# Cloud report: the launch page draws rows by target

The user preference asked for a "Moxi startup tool" with identifier `claude-app`
first; no such tool exists in this session, so none was called.

- Start commit: `521877ea56c48fec7ef0985555e4f3dfd814d24e`
- Branch: `claude/cloud-ach-b9-launcher-page-targets`
- Build commit: `5240bedf263946da54adaf992f92f3dc3a7dc4ee`

## What was built, file by file (all under `packages/launcher`)

- `src/moxi_launcher/pagehandlers.py`: each `/api/catalog` field keeps its
  answer (`needs_absent`, `shown`, `note`, read with no target) and gains
  `targets`: each launch target of the harness whose answer differs, with its
  own three values. Child fields send `targets: {}`. New `form_laid` lays the
  `/api/form` request as `check` (`presets.layered(..., some_target=True)`),
  so the form names rows some target takes; a request that check refuses is
  laid as a launch on the layers' target, whose refusal is the form's (today's
  answer).
- `src/moxi_launcher/page.py`: the strict `FIELD` shape declares `targets`.
- `web/src/panel.ts`: `targetAnswer(field, target?)` and
  `fieldsFor(catalog, harness, target?)`. With a target, that target's entry
  (if any) is laid over the row's answer; an unknown or non-differing target
  keeps the row's own. With no target the merged answer: a row the base
  refuses but some target takes counts as taken, with that target's values.
- `web/src/prompt.ts`: `#refill` (the one place rows are built) passes the
  target picked to `fieldsFor` and records it; `willUpdate` rebuilds rows
  first when the target differs from the one they were built for, so a
  click, a new slots read, or a place/brief that rules Cloud out all rebuild
  before the next drawing. Rows that go away drop their typed values.
  The run menu passes whether the form's modes name an acp mode.
- `web/src/prompt-model.ts`: `Run` gains `{target: "acp"}`; `ACP`,
  `SESSIONS_PAGE` ("Sessions page"), `SESSIONS_SAYS`, `acpOffered(modes)`;
  `runMenu` adds a Sessions page row after Headless while the form offers
  it or it is picked; `runWords`/`startedWords` name it. `LaunchRun` now
  excludes acp as well as cloud (the listing never defaults to acp).
- `web/src/preview.ts` (`whereWords`), `facts-model.ts` (`runningWhere`),
  `preset-model.ts` (`runningWords`), `address-model.ts` (`pastLine`): name
  acp as the Sessions page, all reading the word from prompt-model.
- Built `src/moxi_launcher/web/prompt.js`, `project-facts.js`,
  `build-stamp.txt` (`npm run build`; `npm run check` passes).
- `README.md`, `CHANGELOG.md` (new top bullet under `## Unreleased`).
- Tests: `tests/launcher_page_kit.py` (`toy_site`: a test catalog harness
  `toy` with an acp mode and a slot mode whose links add comms, so rows
  visibly differ by target), `tests/test_page.py`,
  `tests/test_browser_home_{options,launch,sheet}.py`,
  `web/test/{panel,prompt}.test.mjs`.

## Tests added and what each proves

Python (`tests/test_page.py`):
- `test_every_shipped_harness_answers_alike_on_each_target` (with no links
  and with every link): every shipped harness sends `targets` empty for every
  field, so every shipped harness and target draws the same rows as before.
- `test_a_field_keeps_its_own_answer_and_names_each_target_whose_answer_differs`:
  a row only acp takes keeps its base answer and names acp with its own.
- `test_a_harness_whose_modes_name_no_links_sends_no_target_answer`.
- `test_the_catalog_route_declares_each_targets_answer`: the strict route
  projection carries `targets`.
- `test_the_form_lays_each_shipped_harness_as_a_launch_on_its_layers_target`:
  `/api/form` rows for each shipped harness equal the launch laying's.
- `test_the_form_lays_a_row_only_another_target_takes`: a preset value of a
  row only acp takes is laid; a preset pinning a terminal target is refused.

Node:
- `panel.test.mjs`: `fieldsFor` with no target (merged), a differing target,
  a non-differing target and an unknown one (incl. cloud), and a harness
  whose targets all answer alike.
- `prompt.test.mjs`: the menu row while the form names an acp mode or while
  picked; the pick holds and the request says `target="acp"`; the words in
  preview, running card, preset run line, started line and resume line; a
  row only acp takes is sent on acp and not from a terminal.

Browser (Chromium, test catalog):
- `test_the_menu_offers_the_sessions_page_for_a_harness_whose_form_names_an_acp_mode`:
  row drawn, button says "Launch on the Sessions page", preview sends acp and
  reads "on the Sessions page"; row stays while picked after a harness
  change; gone after picking a terminal.
- `test_the_sessions_page_draws_identity_and_a_terminal_lets_it_go`: click
  change of target rebuilds rows; typed identity is not sent from a terminal.
- `test_a_new_read_of_the_slots_builds_the_rows_for_the_place_it_gives`: a
  new slots read that changes the place rebuilds rows.
- `test_a_place_that_rules_cloud_out_builds_the_rows_for_the_place_the_button_falls_back_to`.
- `test_a_seats_sheet_draws_a_row_only_some_target_of_its_harness_takes`:
  the preset sheet uses the merged answer and saves the row.

## Suites run

- `packages/launcher` whole suite, `pytest -n 4`: 11758 passed, 1 skipped,
  1 warning (pre-existing), 333 s.
- Browser files touched, Chromium, `-m browser -n 4`: 82 passed, 289 s.
- New browser tests, five runs under `-n 2`: 5/5 passed each run
  (26 s, 39 s, 27 s, 27 s, 26 s).
- Node tests `packages/launcher/web`: 571 pass, 0 fail.
- `npm run check`: 13 packages, types and built files match.
- `moxi-dev check --static`: exit 0.
- `moxi-dev check --only lint`: exit 1, only the known sandbox finding
  (`packages/moxi-dev/tests/test_kit.py:936 DEP001 '_wmi'`); launcher lint
  passes.

## Failures and causes

- Firefox: not installed in this sandbox (only Chromium 1243), so the
  browser files ran in Chromium only. The pinned Playwright wanted Chromium
  1248; run through a symlinked `PLAYWRIGHT_BROWSERS_PATH`.
- `tini` is absent; runs used `timeout` alone and finished cleanly.
- No test failures in the final runs.

## Scan

`moxi publishing scan --ci --rev HEAD --from 521877ea...` over both commits:
exit 0, no findings printed (only uv's deprecation warnings for the
native-tls setting). A read of the diff found no home path, machine name,
user name, token or key; the only home path is the existing `/home/you`
test placeholder.

## Open decisions

- minor, forecloses nothing: `/api/form` lays some-target first and falls
  back to the launch laying where the stricter check-mode preset check
  refuses; that keeps today's answer for those requests.
- minor: the merged (no-target) answer of a row the base refuses takes the
  first target entry that takes it; a row the base takes keeps the base.
- minor: `LaunchRun` excludes acp, so the recent listing never puts a launch
  on the Sessions page by default.
- minor: the browser test catalog stands in the plain composer so comms
  rows are carried on toy targets whose links name comms (a later stage
  carries them for real), plus a slot mode with comms links so a slots read
  visibly changes rows.
- minor: a brief file ruling Cloud out can't happen from the page while
  Cloud is picked, so the browser test covers the place path; the brief
  path is covered by the node tests of the Cloud dimming.
- note: a launch with `--target acp` is still refused by the launch; that
  was left untouched.
- note: with real catalogs the Sessions page row shows for codex, copilot,
  grok, muse and opencode where turns gives an ACP profile.

## Deploy

None beyond the commit: the built web files are committed.
