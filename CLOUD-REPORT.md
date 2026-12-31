# B3 build report: finished rounds told in conversations

Stage B3 of the design, built in one cloud session on branch `claude/cloud-build-frd-b3`
from base 851d409d89e80ad4654453c5e8d890c29f4e9995. Four slices, each committed and
pushed on its own. All runs below are Linux (this cloud container, 4 cores, Python 3.12),
as the non-root user `checker` under `tini` and `timeout`.

## S1: the notice ID and the store

Commit 8d4fb531e.

What it built:
- `finished.notice_id(state)`: `fin-` and 10 hex digits of the SHA-256 of the round log's
  first event. A line recorded before this stage gets its ID from the same log with
  nothing written (so nothing is announced twice); the round's own log moving keeps it;
  a new round that reuses a slug opens with another first event and gets another ID.
- The index item `finished`/`line` carries `notice` and `off` (the switches the operator
  chose off, closed so: `finished.chosen_off`). `index.DERIVED` 52 → 53, so rows are made
  again once; `test_references` pins it.
- `finished.Line` gains `notice`, `open` (each open switch's index body), `off` and
  (S2) `told`; `data()` adds `notice` and `told`.
- New `finished_talk.py`: the store `told.json` in rounds' data directory beside
  `index.db`, one record per notice ID: `round`, `offers` (each `{at, route}`, routes
  `cli`, `connector`, `turns`), `said` (the line last offered), `told`
  (`{at, by, route}` with `by` one of `visible`, `acknowledged`, `second-handoff`).
  Every write is one `moxi.files.update` (a file lock plus an atomic replace), so a
  handoff and the told transition it makes are one write. `offered`, `acknowledged`
  (idempotent: the first receipt stands), `seen` (visible reply). `choose` picks at most
  three, oldest current first, at most one historical, kept a place when both wait;
  a told line, a line with no notice, an unsafe (control characters), oversized
  (over 600 characters) or caller-refused (redacted) bullet is skipped and stays pending.
  `bullet_text` adds B2's switch wording and pick (section 4).

Tests (new, `packages/rounds/tests/test_finished_talk.py`):
`test_a_notice_id_comes_from_the_log_and_survives_a_move_but_not_a_new_round`,
`test_the_index_item_carries_the_notice_and_the_switches_chosen_off`,
`test_two_handoffs_without_a_receipt_tell_the_line_and_it_is_not_offered_again`,
`test_a_restart_in_between_keeps_the_offer`, `test_a_failed_write_counts_nothing`,
`test_an_acknowledgement_tells_by_id_and_is_idempotent`,
`test_a_partial_visible_reply_settles_only_its_lines`,
`test_a_line_never_offered_is_not_told_by_a_reply`,
`test_two_clients_at_once_say_it_once_each_and_the_second_tells_it`,
`test_a_lock_another_process_holds_keeps_a_handoff_waiting`,
`test_at_most_three_oldest_current_first`,
`test_a_historical_line_beside_current_work_takes_one_place`,
`test_an_unsafe_redacted_or_oversized_bullet_stays_pending_and_stops_nothing`,
`test_a_told_line_is_skipped_and_one_with_no_notice_is_never_offered`,
`test_an_unanswered_switch_asks_with_the_pick_and_how_to_answer`,
`test_an_approved_switch_still_off_names_who_turns_it_on_and_how`,
`test_a_person_only_step_gives_the_step_and_a_choice_off_stays_off`,
`test_a_failed_read_never_says_on`, `test_several_switches_get_short_names_and_point_to_the_list`,
`test_the_list_text_carries_the_ids_and_says_to_record_an_answer_first`. Changed:
`test_references.py` (DERIVED 53).

Runs: test_finished_talk 20 passed, five times at -n 2 (the two thread/process timing
tests among them); with test_finished_list, test_finished, test_references: 80 passed
after one fix of my own test (a lock held by a thread of the same process is refused by
`moxi.files.lock` as not re-entrant; the test now holds it from a child process).
`moxi-dev check --only names packages/rounds` clean; ruff clean.

What the next slice must know: `finished_talk.read()` raises `StoreError` for a store
that doesn't parse; every caller decides what that means for it.

## S2: the terminal

Commit de861f165.

What it built:
- `moxi rounds finished [PROJECT] --offer`: the pending lines picked, printed whole with
  their IDs and the note that an answer to a switch given now is recorded before its
  question is said again (`finished_talk.ANSWER_FIRST`), the output flushed, and only
  then the handoff recorded (`finished_talk.offer`). A write that raises records nothing.
- `moxi rounds finished --ack ID` (repeatable): told by acknowledgement, refused for a
  string that is no notice ID or the ID of no line ready now, before anything is written.
- `moxi rounds finished [PROJECT] --told`: the told lines, each with `told <when> by
  <route>: <evidence>`. The plain list now shows only the pending lines, each with
  `notice <ID>` on its `ready since` line; `--json` gives every line with `notice` and
  `told`. Neither records anything. `list --waiting`'s count (`finished.pending`) leaves
  told lines out.
- A told line takes no new `--line` (`finished._told_unmet`, a gate of `write_line`).
- The setting `finished.offers` (`settings.toml`, bool, default true).

Tests (in test_finished_talk.py): `test_the_terminal_offer_records_and_the_second_handoff_tells`,
`test_the_acknowledgement_by_id_in_the_terminal`, `test_a_told_line_does_not_change`,
`test_a_line_not_told_still_changes_and_is_read_fresh_for_the_offer`,
`test_a_failed_handoff_records_nothing`, `test_the_waiting_list_counts_only_what_is_not_told`,
`test_with_offers_off_nothing_is_offered_and_the_list_stays`. Changed: `test_settings.py`
(the new key in its two pinned tables).

Runs: test_finished_talk 27 passed; test_finished_list, test_finished, test_settings,
test_list, test_state, test_references, test_switch_ended: 421 passed and 2 failed (the
two pinned settings tables), then test_settings and test_doctor 225 passed. names and
ruff clean.

## S3: the connector

Commit db6d1ab81.

What it built (rounds' `connector.py` only; no connector package change):
- The `finished_rounds` tool: input `acknowledge` (at most 10 IDs); acknowledgements
  recorded first (route `connector`), then at most three lines picked, each through the
  current redaction and path cut (`chat_redact` with `cut_local`), a line the redaction
  would change kept pending; answered under the source line `From Moxi rounds at ...:`
  with no indent and no closing line, as the other rounds tools answer. The offer is
  recorded in an `after_answer` callback, only when `written` is True. With offers off:
  `off: true` and no lines. Redaction off: refused `redaction-off`, nothing recorded.
- The startup `questions` section's first line is the hint while lines wait
  (`finished_talk.hint`), redacted like the others; and, where the host offers interface
  9, `reply_key = "finished"` with `reply_line` giving the same hint for every answer. An
  older host (no interface 9) gets the Provider without them, and keeps the section line
  and the tool. The provider still loads interface 8 as before.

Tests (in test_finished_talk.py): `test_the_tool_offers_once_the_answer_went_out_and_not_when_it_failed`,
`test_the_tool_refuses_an_id_of_no_line_and_records_nothing`,
`test_with_offers_off_the_tool_offers_nothing`, `test_without_redaction_the_tool_offers_nothing`,
`test_the_startup_section_and_every_answer_carry_the_hint`,
`test_an_older_host_keeps_the_startup_hint_and_the_tool`. Changed (pinned tool lists):
`test_connector.py::test_the_entry_is_named_for_rounds_and_declares_the_questions_section`,
`test_connector_answer.py::test_answer_is_served_by_default_and_is_a_write_tool`.

Runs: the four connector test files 154 passed and 2 failed (the pinned lists), then 156
passed; with test_finished_talk 189 passed. names and ruff clean.

## S4: turns

Commit e09a84481.

What it built:
- `listeners.py` (still standard library alone, nothing else of rounds imported): two
  rows, one per line in sorted order: `("prompt",) → moxi_rounds.listener:finished_prompt`
  and `("turn",) → moxi_rounds.listener:finished_turn` with the option
  `reply_text → moxi_rounds.listener:wants_reply_text`.
- `listener.finished_prompt`: only for a prompt with `own` True, an origin, no
  `delivery_by`, and no `MOXI_LAUNCHER_QUEUE_JOB` in the session's env; a line naming
  `moxi rounds finished --offer`; it offers nothing and never raises into the prompt.
- `listener.finished_turn`: on the operator's own turn, `finished_talk.seen(reply_text)`;
  no text leaves the lines to the two-handoff bound.
- README (the command table, "Telling the lines" under Finished lines, and a paragraph
  in "In the Claude apps") and CHANGELOG (one Unreleased entry).

Tests (in test_finished_talk.py): `test_only_the_operators_own_prompt_gets_the_hint`,
`test_with_nothing_pending_the_prompt_reads_no_round_log`,
`test_the_turn_marks_what_the_visible_reply_shows`,
`test_a_host_without_visible_text_falls_back_on_the_two_handoffs`,
`test_the_turn_row_asks_for_the_text_while_offers_are_on`,
`test_with_offers_off_the_landed_still_off_and_on_sends_are_unchanged`. Changed (pinned
rows): `test_listener.py::test_the_entry_point_names_a_module_of_the_standard_library_only`,
`test_start_lines.py::test_the_row_is_registered_on_start_beside_the_sweep` (now asserts its
two rows are there, not the whole tuple).

Runs: test_finished_talk, test_listener, test_start_lines: 112 passed (twice: before and
after the hint's wording). names clean after one MX2 finding (the queue job's env name,
which the launcher owns, given a `noqa: MX2` with its reason, as turns' plain-shell
guard does); ruff clean.

## Section 6 point 3: each proof, by test

- an answer in the current prompt: `test_the_list_text_carries_the_ids_and_says_to_record_an_answer_first`,
  `test_the_terminal_offer_records_and_the_second_handoff_tells` (the text says to record it first;
  recording itself is the existing `answer` tool and `moxi rounds rule`, unchanged)
- two clients at once: `test_two_clients_at_once_say_it_once_each_and_the_second_tells_it`,
  `test_a_lock_another_process_holds_keeps_a_handoff_waiting`
- a partial visible reply: `test_a_partial_visible_reply_settles_only_its_lines`
- a failed handoff: `test_a_failed_write_counts_nothing`, `test_a_failed_handoff_records_nothing`,
  `test_the_tool_offers_once_the_answer_went_out_and_not_when_it_failed`
- two handoffs without a receipt: `test_two_handoffs_without_a_receipt_tell_the_line_and_it_is_not_offered_again`,
  `test_a_host_without_visible_text_falls_back_on_the_two_handoffs`
- a restart in between: `test_a_restart_in_between_keeps_the_offer`
- the acknowledgement by ID in the terminal: `test_the_acknowledgement_by_id_in_the_terminal`
- a historical line beside current work: `test_a_historical_line_beside_current_work_takes_one_place`
- delivery turned off with the existing sends intact: `test_with_offers_off_the_landed_still_off_and_on_sends_are_unchanged`,
  and the standing `test_switch_landing.py`, `test_landed.py`, `test_install_step.py` unchanged

## The whole suite and the checks

- rounds, whole suite, at e09a84481 (after S4), one detached run at -n 2:
  `uv run --locked python -m pytest packages/rounds -n 2 -q` (bounded 3300 s):
  **13287 passed, 69 failed, 7 skipped in 1663 s**. 68 of the failures are
  `tests/test_rule.py` (`moxi rounds: error: unrecognized arguments: Q1`, positionals after
  options); **red at the base as well**: the same file at 851d409 gives 68 failed, 102
  passed. The 69th was mine: `test_unfenced.py::test_nothing_in_rounds_places_a_file_past_the_choke_points`
  (three new broad handlers without the fence's re-raise), fixed in eb2c0e582; then
  test_unfenced, test_finished_talk, the four connector files and test_listener: 282
  passed. After b9ba9b012 (the shown-time fix) test_finished_talk and
  test_finished_list: 60 passed. The whole suite was not run again after those two
  small commits: they touch only those handlers and one refusal's text.
- rounds, browser tests in Chromium: `uv run --locked python -m pytest packages/rounds -m browser -n 2 -q`:
  **246 passed in 666 s**, at b9ba9b012. No page changed, so no render test was added.
- `uv run --locked moxi-dev check --static` at eb2c0e582: exit 1, from `tags` (only this
  report's own D-numbers and `(S2)`, in `CLOUD-REPORT.md`, which was not committed then)
  and `times` (one stamp in a refusal's text in `finished.py`, fixed in b9ba9b012;
  `--only times` then exit 0). refs, names, ruff, release, pronouns, machine, reads and
  starts pass.
- `uv run --locked moxi-dev check --only lint packages/rounds`: exit 0 (import contracts
  3 kept, deptry clean both sides).
- `moxi-dev check --only names packages/rounds` and ruff on the touched files before
  each commit: clean.

## The switch this stage needs

`rounds:finished.offers` (bool, default **true**, shipped on as section 5 and R7 say):
turns automatic offers off while the list and the sentence requirement stay. It is on as
shipped, so no step is owed for it to run as built; Q1 (somebody else's fresh install)
blocks nothing. To be recorded by the lead, as I can't here:
`moxi rounds switch moxi/finished-rounds-told --key rounds:finished.offers --how "moxi config rounds set finished.offers false turns it off" --needs lead --stage B3`
with whatever pick the lead gives; or recorded as not a switch, since the default is the
state the feature runs in.

## Decisions the design left open

- D1 (minor, forecloses nothing): the notice ID is derived, not stored: a hash of the
  log's first event. That gives older lines their ID with no write, survives any move of
  the log, and differs for a new round on a reused slug. Two rounds whose first events
  are byte for byte the same would share one; the event holds its time to the second,
  its author and its description.
- D2 (minor): the store is one JSON file, `told.json`, beside `index.db`, under
  `moxi.files.update`'s lock (the core's own cross-platform lock and atomic write), not
  a table in the index, since the index is a cache that `rebuild` may remake and the
  receipts are not in any log. No event was registered, so `test_state` asks nothing new.
- D3 (minor): the store keeps every offer; it can't grow past two offers a notice (the
  second tells it), so it needs no pruning.
- D4 (minor): a visible reply settles a line when it holds the offered sentence
  (whitespace and case folded) or the notice ID. A reply that rewords the line settles
  nothing, and the bound does.
- D5 (minor): with `finished.offers` off, `--offer` prints that offers are off and
  records nothing; the plain list and `--ack` still work. "Automatic offers" is read as
  every conversational offer, the terminal's `--offer` included, since the hosted hint
  is the only thing that asks for it.
- D6 (minor): the bullet's wording is mine: `N1 <what> is off and waits for your
  answer, on or off (the lead's pick: on): answer it with the answer tool or moxi rounds
  rule ROUND N1=on|off`; `... is approved and still off; the lead turns it on (how:
  ...)`; `... is still off; your step (how: ...)`; `... stays off, as you chose`;
  several: `(switches: N1 x: your answer, on or off; N2 y: the lead's step; ...; moxi
  rounds list --waiting gives each step)`. A `how` that looks like a local path (a word
  starting with `/`, `./`, `../` or `~`, a backslash, a drive letter) is replaced by the
  pointer to `list --waiting`. A bullet is at most 600 characters.
- D7 (minor): "unsafe" in the core pick is control characters or an empty or oversized
  bullet; the connector adds its own check (the redaction must leave the text as it is).
  The terminal prints what the index holds, as the plain list does.
- D8 (minor): the plain list shows pending lines only; `--told` shows told lines; JSON
  gives both with `told`. `list --waiting`'s count leaves told lines out.
- D9 (minor): the prompt hint reads the index without bringing it up to the logs
  (`listing._homes(refresh=False)`) and the store; a stale index row is still folded by
  the index's own read, as every index reader does. The test proves no round log is read
  with nothing pending.
- D10 (minor): a queue job is told by the launcher's `MOXI_LAUNCHER_QUEUE_JOB` stamp in
  the session's env; a start is not a `prompt` event at all; plugin prompts and unknown
  origins fail `own`/origin. The turn listener also settles only on the operator's own
  turn (`own` True).
- D11 (minor): the connector's tool is annotated as a write tool (it records offers and
  acknowledgements), with the `answer` tool's annotations.
- D12 (minor): the startup hint takes the section's first line (the section stays at six
  lines, so its last line drops when the hint is there).
- D13 (minor, budget): `listener.py` changed beside `listeners.py` (the note puts the
  functions where listener.py's stand); the connector and listener tests live in the new
  test file, plus the pinned lists in four standing test files and `test_settings`.
  `settings.py`, `events.py`, `state.py` and `listing.py` needed no change.

## The cloud session

- The notes copy: /home/user/moxi-notes, beside the moxi checkout; 789M and 38094 files
  (`find . -type f`, `.git` included). Its clone time can't be told: it was there at my
  first command. Read whole: notes/designs/finished-rounds-told/cloud-prompt-b3.md,
  brief-b3-build-1.md, note-b3.md, design.md sections 3–6 (and its data block's B3, E4,
  E5, R3–R9 entries). Read in part: base-b3-1.md (its head, against the brief),
  design-records.md (v3-stages, L4–L8, the listener note), b1-build.md ("What the next
  stage must know", "Decisions the design left open"), b2-build.md (the "For B3" line,
  D3–D6), lead-notes.md (its B3 lines: L8, L14, the B2 landing note). No file the brief,
  the note or the design sent me to was missing.
- Not possible here, each a step a builder on the lead's computer takes:
  - the moxi rounds commands (claim, next, check, merge-target, finish, switch) and the
    round store: the switch is written above, for the lead to record;
  - mini-2 and mac-1: the Windows and macOS runs are owed below;
  - the commit skill's `moxi repo rules` and its Commit-Check trailer: commits end with
    `[skip ci]` instead;
  - the module-shaping skill: I read CONTRIBUTING.md's ways and kept the new public
    surface in the new `finished_talk.py`, with one function each added to
    `finished.py` (`notice_id`, `chosen_off`) and `listener.py` (three listener
    targets), one tool in rounds' `connector.py`, and shared lists one entry per line
    in sorted order (`__all__`, `LISTENERS`, the settings tables in the tests);
  - Firefox, WebKit, a render set: owed below.
- Installed or worked around: uv native-tls (/etc/uv/uv.toml), the checker user, uv and
  the CA bundle copied, tini (apt), about 1 minute; Chromium 1243 linked under the 1248
  names in the checker user's Playwright cache, under a minute. The first baseline run
  of the whole suite was stopped at about 14% (about 5 minutes) so that only one pytest
  run went at a time while I built.
- Times (UTC, 2026-12-31): first command 00:28:54; last push, the push of this report,
  just after 01:52. Test and check runs took about 55 minutes of the wall time of about
  83 (the whole suite 28, the browser tests 11, the static check and lint 10, the
  stopped baseline 5, targeted runs the rest), most of it in detached runs while I
  wrote.
- Token count, taken at 01:50:19 UTC from this session's transcript
  (/root/.claude/projects/-home-user/<session>.jsonl), each assistant message once:
  input_tokens 263, cache_read_input_tokens 25,327,923, cache_creation_input_tokens
  243,597, output_tokens 89,917, over 140 requests.

## Hand-in

state: done
left: none
owed: record the stage's switch: `moxi rounds switch moxi/finished-rounds-told --key rounds:finished.offers --how "on as shipped; moxi config rounds set finished.offers false turns the offers off" --needs lead --stage B3` (with the lead's pick), or record it as not a switch, since on is the state it runs in
owed: Windows run on mini-2: `uv run --locked python -m pytest packages/rounds/tests/test_finished_talk.py packages/rounds/tests/test_finished_list.py packages/rounds/tests/test_listener.py packages/rounds/tests/test_start_lines.py packages/rounds/tests/test_connector.py packages/rounds/tests/test_connector_answer.py packages/rounds/tests/test_settings.py packages/rounds/tests/test_references.py packages/rounds/tests/test_unfenced.py -n 2` (the new file and the store's lock, which the design asks to run there)
owed: macOS run on mac-1: the same command
owed: Firefox and WebKit runs of the rounds browser tests: `uv run --locked python -m pytest packages/rounds -m browser -n 2 --browser firefox --browser webkit`
owed: live, Linux: on an isolated home with one project whose round has landed and installed, `moxi rounds finished --offer` twice prints the line with its ID and then nothing, and `moxi rounds finished --told` shows it `second-handoff`; with a fresh round, `--ack ID` makes `--offer` print nothing
owed: live, a connector chat: in the Claude app with the connector on, a new chat's startup shows the `finished` hint line, the assistant calls `finished_rounds`, leads its reply with the line (and a switch's question with the lead's pick, where one is open), acknowledges the ID, and a second new chat gets no offer
owed: live, a hosted session (turns): an operator prompt gets the hint, the agent runs `moxi rounds finished --offer` and shows the line, and the turn's visible reply marks it `visible`; a plugin prompt and a queue job's prompt get no hint
owed: live, a host without visible text: two `--offer` runs settle the line as `second-handoff`
owed: live, macOS and Windows: the same terminal steps as on Linux, on mac-1 and mini-2

All four slices are built, in 8d4fb531e (S1), de861f165 (S2), db6d1ab81 (S3), e09a84481
(S4), with two small fixes after the whole suite, eb2c0e582 and b9ba9b012. The whole
rounds suite is green but for test_rule.py's 68 failures, which are red at the base too.
No connector, turns, core or comms change. The lead queues the check and the finish.
