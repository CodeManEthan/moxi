effort: high

# Cloud report: comms names the wish to go into a running turn `steer`

Start commit: `2d71795e060f881eee30be609b0be9df4266873d` ("Merge branch 'doctor-index-counts'").
Branch: `claude/cloud-steer-b10-steer-word`. Build commit:
`bc034b08351f04716d03e04ebf46d0752ea5d2a4`. Only `packages/comms` changes.

## What was built, file by file

Point 1, the command:

- `src/moxi_comms/cli.py`: `_steer_options` adds `--steer` (in the help) and `--interrupt`
  (left out of the help) to `send` and `reply`. Both store to `interrupt`, the typed wish.
  `_keep_short_flags` rewrites `--st` to `--standing` before parsing, so every prefix of
  `--standing` the start commit's parser took is still taken (`--st` would otherwise be
  ambiguous with `--steer`). `_flag_as_term` makes `moxi comms help --steer` and
  `help --interrupt` look up a word, not parse a flag. The usage text, `STEER_HELP` and
  `--as` help name `--steer`.
- `src/moxi_comms/sending.py`: `INTERRUPT_IGNORED_OPERATOR` and `_TOOL` say
  `NOTE: --steer was ignored for operator: ...` / `NOTE: steer was ignored for operator: ...`.
  `INTERRUPT_WITH_HELD` says `--steer asks for the message to go into a running turn, and
  --held asks for it to wait ...`. The refusal code stays `interrupt-with-held`. `_cure_flags`
  writes `--steer` or `, steer: true`. One comment in `_send_checks` says which attribute is
  which: `args.interrupt` is the typed wish (every spelling), `args.steer` is the connector's own.
  Docstrings say "mail sent to steer".

Point 2, the tools:

- `src/moxi_comms/mcp/definitions.py`: `send` and `reply` publish `steer`, not `interrupt`, and
  their descriptions say `Set steer ...` / `steer, ask, ... work as in send`.
- `src/moxi_comms/mcp/tools.py`: the `send` and `reply` functions take `steer` and also
  `interrupt`, which is not in the schemas. Either true means true (`_steers`). The answer
  carries `steer` beside `interrupt`, both with the same value, and the output schema lists
  both. Over HTTP nothing between the call and the function drops `interrupt` (tested).

Point 3, the API:

- `src/moxi_comms/api/__init__.py`: `send`, `check`, `send_as`, `send_under`, `tell` and
  `send_scoped` take `steer=` beside `interrupt=`, and either true is true. Their docs name
  `steer` first and `interrupt` as its older spelling. `INTERFACE = 15`. The module text says
  "interfaces 2 through 15" and has its own line for interface 15. `_page_send` takes `steer`.
- `src/moxi_comms/module.py`: one comment line for interface 15, and 15 in `INTERFACES`.
- `src/moxi_comms/teller.py`: comms' own `send_as` call uses `steer=`.

Point 4, the frame line, help and seats:

- `src/moxi_comms/machine_line.py`: new `STEERED_MARK = "[steered]"`, which only frame lines
  use. `INTERRUPT_TOKEN` is unchanged.
- `src/moxi_comms/adapters/claude_shim.py`: `frame_line` ends in `[steered]`. Docstrings and
  the log line say "steered" / "mail sent to steer".
- `src/moxi_comms/glossary.py`: the entry is now `steer`, with `steered` and `interrupt` as
  aliases (the `--` forms reach it through the help parser). It says that `[interrupt]` is
  what a session run by an older comms shows.
- `src/moxi_comms/roster_view.py`: `IDLE_INTERRUPT = "takes no message mid-turn"`.
- Other adapter texts now say `--steer` / "mail sent to steer" / `[steered]`. That covers
  `acp.py`, `acp_wrapper.py`, `claude_adapter.py`, `hosted.py`, `opencode_hosted.py`,
  `codex_roster.py`, `opencode_roster.py`, `pi_adapter.py`, `session.py` (the `--steered-by`
  help) and `terminal_session.py`. Comment and doc wording also changed in `grants.py`,
  `directors.py`, `connector/tools.py` and `settings.toml` (`connector.steer_words`).

Point 5, the page:

- `src/moxi_comms/page.py`: the `/api/check` and `/api/send` bodies take an optional `steer`
  bool, and each recipient in the answer has `steers` (bool, nullable).
- `src/moxi_comms/pageacts.py`: passes `steer` on, answers `steers`, and refuses `steer`
  beside `held` as `interrupt-with-held`.
- `web/src/box-model.ts`: the check posts `steer: true` unless Deliver is set to the next turn.
  New `steer()` sends once through `/api/send` with `steer: true`, by the same path as Send.
  The view has `steer: {ready}` only while the last check would send, says `steers` true for
  the address, and Deliver isn't the next turn.
- `web/src/words.ts`: when a check says `steers` true and the address is working, the line
  adds ` Steer hands it in between two steps.` After Steer, a live recipient with `steers`
  true reads `Delivered. planner can read it between two steps of its turn.`
- `web/src/send.ts`: the Steer button sits directly left of Send, in the outline style, with
  the accessible name `Steer: hand it in during the running turn`. Send keeps the accent. The
  two buttons sit in one `nowrap` group, so they keep one line.
- Built bundles `src/moxi_comms/web/{page.js,send.js,build-stamp.txt}` come from `npm ci` and
  `npm run build`. `npm run check` reports "13 package(s), types and built files match".

Point 6, the texts: `README.md`, `docs/protocol.md` (keeps `[interrupt]` where it describes
line zero and the payload, and says once that people see it as `steer` and `[steered]`),
`docs/adapters.md`, `docs/configuration.md`, `docs/security.md`, and one `CHANGELOG.md` entry
under Unreleased.

## Tests

Test files added: `tests/test_steer_word.py`. Tests added to `tests/test_browser_page.py`,
`web/test/box-model.test.mjs` and `web/test/words.test.mjs`.

In `tests/test_steer_word.py`, every test is red against the start commit's sources (66 of
67 cases fail there). The one case that passes is the API's `interrupt=` beside `held`, which
already worked.

- `test_each_spelling_sends_the_same_line_notes_and_code`, `_checks_the_same`,
  `_replies_the_same`: `--steer`, `--interrupt` and both give the same line zero, notes and exit.
- `test_each_spelling_beside_held_is_refused_in_the_new_words` (send, reply, `--check`),
  `test_the_refusal_beside_held_keeps_its_code`, `test_the_api_beside_held_is_refused_with_the_same_code`:
  the refusal names `--steer` and keeps the code `interrupt-with-held`.
- `test_each_spelling_to_the_operator_says_the_note_that_names_steer`,
  `test_the_cure_line_names_steer_whichever_spelling_was_typed`,
  `test_the_help_names_steer_and_not_interrupt`: the note, cure and help use the new word.
- `test_every_prefix_of_standing_the_parser_took_without_steer_is_still_taken`: the
  `--standing` prefixes still work.
- `test_the_tools_publish_steer_and_not_interrupt`,
  `test_each_tool_spelling_sends_the_same_and_answers_both`, `..._to_the_operator_says_the_tools_note`,
  `test_each_reply_tool_spelling_replies_the_same`: the input schema has `steer` and not
  `interrupt`. Each tool spelling does the same thing. The answer has `steer` and `interrupt`
  with the same value, and fits both the current output schema and the start commit's (kept
  as a literal in the test).
- `test_a_call_with_interrupt_over_http_is_taken_and_answered`: an `interrupt` call over
  HTTP is taken, and the client's output check passes.
- `test_the_table_holds_every_public_call_that_takes_interrupt`,
  `test_steer_and_interrupt_post_the_same_and_neither_posts_no_mark`,
  `test_comms_own_send_as_call_uses_steer`: a table built from the module's own list covers
  every public API call that takes `interrupt=`, and each one does the same with `steer=`.
- `test_what_is_stored_and_sent_keeps_its_spelling`: line zero, the payload, the store
  column, the wire capability and the kept `tell` keys keep `interrupt`.
- `test_a_message_an_older_comms_stored_with_the_mark_reads_as_steered`,
  `test_the_frame_line_ends_in_steered_and_a_message_that_waited_has_no_mark`: the frame line.
- `test_the_five_words_of_help_lead_to_the_one_entry`, `test_help_steer_on_the_command_line`: help.
- `test_seats_says_takes_no_message_mid_turn`: `--seats`.
- `test_the_routes_take_steer_not_required_and_answer_steers`, `test_steer_left_out_false_and_true`,
  `test_steers_true_false_and_null`, `test_steer_beside_held_is_refused_and_posts_nothing`,
  `test_a_check_that_asks_to_steer_answers_what_it_answers_without`: the page routes.
- `test_no_text_says_the_old_word_outside_the_kept_places`: searches sources, help, README
  and docs for `--interrupt`, `interrupt mail` and `[interrupt]`. The places allowed to keep
  them are listed, each with its reason, and every listed place must still be used.
- `test_the_help_of_steered_by_names_steer`.

Browser tests (`tests/test_browser_page.py`, all red at the start commit):

- `test_steer_appears_after_the_check_sends_once_and_says_what_it_did`: Steer appears after
  the check, left of Send, as an outline with its accessible name. It sends one message that
  carries the mark and shows the receipt. An address whose session takes no message
  mid-turn gets Send alone, and its message carries no mark.
- `test_while_its_turn_is_open_the_check_says_what_steer_does`.
- `test_steer_and_send_keep_one_line_in_a_narrow_window_and_tab_reaches_steer_then_send`:
  at 390 px both buttons sit on one line, and the keyboard reaches Steer, then Send.

Web model tests (11 red at the start commit): the answers read `steers`. The check posts
`steer: true` except with held. Steer's presence and readiness follow the cases above. Steer
posts once with `steer`, Send without it. The words are tested too.

The connector's own wish was already covered by `tests/test_connector_tools.py` (unchanged
claims, still passing): it prints no NOTE, and `steer: false` and `connector.steer_words`
work as before.

Tests whose claims changed (they pinned the old words or lists): `test_api.py` (interfaces
2-15, signatures with `steer`), `test_release.py` (`INTERFACES`), `test_mcp_tools.py` (the
published `steer`, cure lines), `test_frame.py`, `test_claude_adapter.py`,
`test_codex_adapter.py`, `test_codex_outcomes.py`, `test_steered_adapters.py` (`[steered]` in
digests), `test_steer_told.py` and `test_roster_messageable.py` (seats words, descriptions),
`test_connector_tools.py` (the cure words), `test_delete_expiry.py` (the glossary term),
`test_page_acts.py` (route body and recipient keys), and in the web tests, two check-body
asserts that now include `steer: true`.

## Suites run

- comms, whole suite, 211 files in 18 parts of 12 files, `-n 4`: 8607 passed, 75 skipped,
  0 failed. Wall time 625 s. The first run had 1 failure: `test_asks.py::test_the_served_tools_teach_with_a_provider_within_the_bound`.
  The tool list with a provider's text was 7925 against its bound of 7900. I fixed it (see
  Decisions) and reran that part: 422 passed, 1 skipped. The counts above include the rerun.
- comms browser tests (`-m browser`, `-n 4`): 129 passed in 374 s. They ran with
  `PLAYWRIGHT_BROWSERS_PATH` set to a folder of symlinks named for the wanted Chromium build.
- web: `npm test` in `packages/comms/web`: 244 passed, 0 failed. `npm run check`: types and
  built files match.
- `uv run --locked moxi-dev check --static`: exit 0 (tags, refs, names, ruff, release,
  pronouns, machine, times, reads and starts all pass).
- `uv run --locked moxi-dev check --only lint`: comms passes. The one finding is the known
  deptry `_wmi` in `packages/moxi-dev/tests/test_kit.py`. My first run flagged a `jsonschema`
  import in my new test; I replaced it with a small schema check in the test.
- Five runs under `-n 2` of the new timing tests (rig, daemon, HTTP and browser): every run
  had `tests/test_steer_word.py` at 67 passed (10.7-11.5 s) and the steer browser tests at
  6 passed (32.8-33.9 s).

## Scan

`moxi publishing scan --ci --rev HEAD --from 2d71795e060f881eee30be609b0be9df4266873d .`
on the build commit: exit 0, no findings. Its only output was uv's two deprecation warnings
about native TLS settings. I also read the diff for home paths, machine names, user names,
tokens and keys and found none.

## Decisions

- Minor: the tools' send and reply output schema lists `interrupt` and `steer` but requires
  neither. Every answer still carries both, so an answer still fits the start commit's
  schema, which required `interrupt`. This keeps the tool list with a provider within 7900.
  The descriptions keep their full words. It forecloses nothing.
- Minor: after Steer, `Delivered. X can read it between two steps of its turn.` shows only
  for a recipient whose delivery is live. A message held for a cold cache, or delivered
  unchecked, reads Send's words, so a held message is never called delivered and no text
  promises a steer.
- Minor: `--st` is rewritten to `--standing` before parsing, so it is not ambiguous with
  `--steer`. Other prefixes keep argparse's own handling.
- `args.interrupt` stays the typed wish under every spelling, and `args.steer` stays the
  connector's own wish, so the connector's path is unchanged.

## Deploy

No migration. Restart the comms daemon and reload the page so they serve the new tool
definitions, routes and bundles. Older clients keep working: `--interrupt`, the tools'
`interrupt` and `interrupt=` are still taken, and what is stored and sent is unchanged.

## For the lead

- Interface 15 is taken by this build. The other build that changes the `--message-file`
  texts may also raise the interface; the interface lines in `module.py` and
  `api/__init__.py` are one line each, so they are easy to renumber.
- The tool list with a provider was 7925 before the schema change, which takes 44
  characters off, so it is about 20 under its 7900 bound. Later tool text has little room.
