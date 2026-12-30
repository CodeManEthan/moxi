## Fix pass (opq-b4-f1)

On branch `claude/cloud-build-opq-b4-f1` from 8151a5173d (the first builder's tip; the
same files as 48ce12dc63). One package, `packages/rounds`. No merge: the brief says no
merge of main, so `moxi rounds merge-target` was not run and main was not fetched. The fix
is one commit, 225a47c63; read it with `git diff 8151a5173d 225a47c63`.

The one cause the lead named is set right in one place: `app_holds.append` now takes a
plan, a function it calls under the record's lock with the record as it stands, and the
release, the set-aside and the told rows are each worked out there. `_without` takes out
every put a row already ended before the plan runs, and `_still_wanted` keeps a question,
a putter and its batch only for puts that are left (each item now keeps `by`, who made
each put it ends). A row with nothing left is not written.

- **L80, fixed.** The release plan runs under the lock from the puts still held, and
  `_still_wanted` works each item's putters and the row's batches out from the surviving
  put keys (`by`), so an overlapping cut keeps no already-released put or putter. Told
  rows are appended with `_told`, so two drains write one told row for a message. Tests:
  `test_an_overlapping_cut_tells_no_putter_twice` (the verifier's probe: first, then
  first and second; red at the base), `test_a_cut_whose_puts_are_all_let_go_is_not_written`,
  `test_a_pass_with_a_stale_read_lets_go_only_what_is_still_held` (another pass lets go
  between this pass's read and its lock).
- **L81, fixed; this changes the builder's decision 3 as the lead's note says.** The spell
  guard is gone: the guard is the put. A later pass in the same quiet spell lets go a
  delivered put that became visible after the first pass; nothing is let go or told
  twice; the count is planned on what is still held after the quiet rows, under the
  lock. The spell id stays on the row as its clock. Test:
  `test_a_put_seen_after_its_spells_first_cut_goes_in_that_spell` (red at the base),
  and the renamed `test_a_put_is_let_go_once_though_passes_overlap_or_run_again`.
- **L82, fixed.** `set_aside` ends only the holds of names proven to be an app's
  (`_apps`): comms' `chat_activity` identities where comms gives them; without comms (or
  when comms can't answer), the identities whose holds a release row of this computer's
  record already let go. Else the item gets the ignored receipt and nobody is told. Two
  names of one moved question in one call are one entry: the connector resolves a call
  with a set-aside through `app_holds.currents` and refuses it as it refuses a second
  entry ("One entry per item in a call."). Tests:
  `test_set_aside_ends_no_hold_of_an_ordinary_recipient`,
  `test_without_comms_a_name_nothing_proves_an_app_holds_nothing`,
  `test_set_aside_needs_no_comms` (changed: the record proves the name),
  `test_two_names_of_one_moved_question_are_one_question`; in test_connector_answer
  `test_two_names_of_one_moved_question_are_one_entry`.
- **L83, fixed.** The fresh read (`_left`) goes by the order of the put events
  (`Read.order`: the record along the question's move chain, then the event number),
  never by times: each item keeps `last`, the newest put of the question the release's
  read knew of, and a later put to one of the item's identities makes the item the later
  put's for good, also once that later put is itself let go. The message names a moved
  question by its current ref, once. Tests:
  `test_a_release_told_after_its_question_was_put_again_and_let_go_again`,
  `test_the_message_names_a_moved_question_as_it_is_now`; the existing
  `test_a_question_put_again_since_is_left_out_of_the_try` still passes.
- **L84, fixed.** `append` closes a torn last line under its lock before it writes
  (`_mend`, as comms' teller does), and reads the rows back (`files.read_records` tail)
  before it reports them; a row not read back raises `RoundsError`, so a set-aside is
  refused ("not set aside: ...; it is still on your list") and never says it was taken
  without its row. Tests: `test_a_torn_last_line_is_closed_before_the_next_row`,
  `test_a_row_that_cant_be_read_back_is_not_reported_saved`.
- **L85, fixed.** `tell(..., expires="never")`; the test that wanted the keyword absent
  is turned round (`test_each_putter_is_told_once_as_held_mail_that_asks_nothing`), and
  the real-teller test sees `expires="never"` reach the send seam.
- **L86, fixed.** One delivery writes one put on both roads, read under the question
  log's own write lock: `asks.put` writes nothing when the log already holds a put of
  that question from that pointer; `asking.ask` takes `to` and `once` (keyword-only):
  with `once` the same sentence asked from the same pointer records nothing more and
  returns that question, adding its put only when it has none. `asks._asked_from` (the
  check outside the lock) is gone. Tests:
  `test_a_put_by_ref_run_again_writes_no_second_put`,
  `test_a_put_run_again_after_its_release_holds_nothing_again`,
  `test_two_records_of_one_delivery_at_once_write_one_put[by-ref|new]` (another process's
  write of the same delivery lands between the look and the lock; rounds' write lock is
  not re-entrant across threads, so the race is made by hand, not by two threads).
- **L87, fixed.** The connector answers a set-aside once its row stands and sends in a
  daemon thread of its own (`SET_ASIDE_SENDER`). `send_owed` takes `budget_s`
  (`DRAIN_S` = 8 s, well inside the 20 s call limit): no try starts past it, and the
  rest stays owed; its told rows wait at most `LOCK_SHORT_S` (2 s) for the lock and a
  lock not had ends the drain. A put (`AT_PUT`) and the completed-call callback release
  with `timeout_s=LOCK_SHORT_S`; `Locked` there is logged at info and left to the next
  pass; a set-aside waits `LOCK_SHORT_S` and, not getting the lock, says it was not
  taken. Tests: `test_a_drain_takes_what_fits_in_its_time_and_leaves_the_rest_owed`,
  `test_a_record_it_cant_lock_in_time_leaves_the_work_for_the_next`; in
  test_connector_answer `test_set_aside_answers_before_its_messages_are_sent`,
  `test_a_set_aside_that_cant_lock_the_record_says_it_was_not_taken`.
- **L88, fixed.** A new question and its companion put are one `write.record` (one lock,
  one render); the companion entry has an `on_error` that logs, so a put that can't be
  written still leaves the question recorded. No log is read again per sentence. The
  callback returns at once when all three settings are off. Test:
  `test_a_new_question_and_its_put_are_one_write_that_reads_no_log_again` (counts the
  writes and asks' own `read_bytes`); `test_a_put_that_cant_be_written_leaves_the_question_recorded`
  now fails the put inside the act.
- **L89, fixed.** Proofs with comms' real teller (interface 16, its keys, recheck and
  retry) and only its last seam, `teller._send_as`, stubbed, the chat's record kept by
  hand: `test_the_teller_takes_it_as_held_mail_that_never_expires` (a cold and an unbound
  name: held mail, steer off, no reply window, `expires="never"` at the seam),
  `test_an_unknown_name_is_recorded_unsent_and_never_sent_again`,
  `test_a_message_posted_before_its_told_row_is_not_posted_again` (the post lands, the
  told row does not; the next drain finds the teller's key and posts nothing more),
  `test_the_teller_reads_the_questions_afresh_before_its_retry` (a try comms couldn't
  take, the question answered, the retry names only what is left). The distinct cuts and
  late puts are the L80 to L83 tests above.
- **Decision 7's condition, done.** Off, the refusal is `SET_ASIDE_OFF`: "setting a
  question aside is turned off here, so nothing changed; the question stays open on your
  list". `test_set_aside_is_refused_while_its_setting_is_off` pins it; the description
  still says "where it is on".
- **All three settings off:** `test_with_all_three_settings_off_nothing_is_let_go_told_or_taken`
  (no release at a put, a call or the pass, nothing told, set-aside off), beside the
  existing `test_with_every_count_off_nothing_is_let_go`,
  `test_with_every_switch_off_nothing_is_sent` and the connector's refusal test.
- **Decision 4, for the re-check:** reading the code, when a question goes back while its
  newest put lies unread in the app's inbox, nothing tells the app: the message goes to
  the putters only, and comms' digest is not touched. By the lead's note that is a minor
  for later, not this pass's.

Red at the base: with rounds' source put back to 8151a5173d in place and the tests of the
tip kept, test_app_holds and test_connector_answer give 25 failed, 101 passed. Every new
test of L80 to L88 named above is among the 25 except four guards of what the base already
did: `test_a_cut_whose_puts_are_all_let_go_is_not_written`,
`test_a_pass_with_a_stale_read_lets_go_only_what_is_still_held`,
`test_set_aside_needs_no_comms` and
`test_with_all_three_settings_off_nothing_is_let_go_told_or_taken`. Two of L89's
boundary proofs pass at the base too (`test_an_unknown_name_is_recorded_unsent_and_never_sent_again`,
`test_the_teller_reads_the_questions_afresh_before_its_retry`): they prove the hand-off,
not a change. `test_set_aside_ends_every_hold_of_the_question_and_leaves_it_open` and
`test_a_set_aside_tells_each_putter_once_for_the_call` fail at the base only because
they pass the new `comms` keyword.

Files beyond the first build's: `asking.py` (the companion put and `once` in the one
act). Citations moved: none. Public surface added in rounds: `app_holds.currents`,
`DRAIN_S`, `LOCK_SHORT_S`, `connector.SET_ASIDE_OFF`, `SET_ASIDE_SENDER`; keyword-only
`timeout_s` on `append`, `release` and `set_aside`, `comms` on `set_aside`, `budget_s`
and `timeout_s` on `send_owed`, `to` and `once` on `asking.ask`. No new restriction or
lost capability. The journal's rows gain two keys per item (`by`, `last`); older rows
without them are read as before. No switch added.

Runs, all on the Linux cloud sandbox (4 cores, Python 3.12), at 225a47c63:

- At the start (8151a5173d), -n 2: test_app_holds, test_connector_answer, test_module,
  test_notice_passes, test_settings, test_asks: 330 passed, 2 skipped.
- The slice, -n 2: test_app_holds, test_connector_answer, test_asks, test_ask: 267
  passed.
- rounds' whole suite (test_contract.py in it), -n 2: **13175 passed, 69 failed, 7
  skipped** in 27:48. 68 are `tests/test_rule.py`, red at the base as the first build
  reported (fc14ce71f: 68 failed). The other is
  `test_check_places_moves_on.py::test_a_cut_check_goes_on_at_the_next_place_in_the_same_command[False-["here", "first"]-here-first]`,
  refused on its bound ("first-test gave no answer from its check lock within 70 s")
  under the whole suite's load; the file alone passes (58 passed in 25 s). A timed bound,
  not mended; nothing of this fix is on its path.
- rounds' browser tests in Chromium, `-m browser -n 2`: **228 passed** in 10:23.
- Five repeats, -n 2, of test_app_holds (its thread, lock and clock tests) with
  test_connector_answer's `test_set_aside_answers_before_its_messages_are_sent` and
  `test_a_set_aside_that_cant_lock_the_record_says_it_was_not_taken`: 70 passed each time.
- `moxi-dev check --only` names, refs, pronouns, machine, times, starts on
  packages/rounds: exit 0 each; ruff on packages/rounds: pass.
- `moxi-dev check --static`: tags fail, refs, names, ruff, release, pronouns, machine,
  times, reads and starts pass. Every tag it names is in CLOUD-REPORT.md (the notes this
  session had to push by its 30-minute rule, which name the finding ids); none is in code,
  tests or docs. `moxi-dev check --only lint packages/rounds`: sync pass, lint pass
  (import contracts kept, deptry clean), exit 0.

Without the module-shaping and commit skills, from CONTRIBUTING.md: the new surface stays
in rounds; new keywords are keyword-only with `_s` units; constants and `__all__` are
sorted, one shared list kept sorted; CHANGELOG under Unreleased; no version change; the
commit message has no trailers and no ids.

## The cloud session

- The notes copy: `moxi-notes` beside the moxi checkout; 780M, 37796 files; its clone
  time is not known (it was there at the first command). Read:
  notes/designs/operator-questions/cloud-prompt-opq-b4-f1-fix.md,
  cloud-brief-opq-b4-f1-fix.md, verify-b4-opq-b4-vb1.md, b4-build.md, design.md (4.2,
  4.3), lead-notes.md (b4-decisions). Files named and not in the copy: none that the work
  needed. The brief's helper scripts (vm-suite.sh, vm-static.sh, mini2-turn.sh), the gate
  file and the comms messages it cites are on the lead's computer, as the prompt says;
  note-b4.md is in the copy and was not read beyond the brief's line on its boundary.
- Not done here that a builder on the lead's computer does: the rounds commands (claim,
  next, check, merge-target, finish, switch); the merge of main (the brief says none);
  Windows (mini-2) and macOS (mac-1) runs; the test machines mini-1 and mac1-vm; the commit
  step with `moxi repo rules` and its Commit-Check trailer (commits here carry no trailers
  and end in `[skip ci]`); the module-shaping and commit skills; Firefox and WebKit runs.
- Installed or worked around: uv's `native-tls` in its system config, the user `checker`,
  uv and the CA bundle copied, tini from apt (under a minute together); `uv sync --locked`
  (seconds); Playwright's Chromium 1248 and its headless shell symlinked to the
  preinstalled 1243 (under a minute). The whole suite, the browser tier and the static
  check ran detached with logs, waited on. Rounds' write lock is not re-entrant across
  threads, so the at-once proof of L86 makes the other writer's event land between the
  look and the lock by hand.
- Times (UTC): first command 20:28:30; the fix pushed 20:48:39; the report pushed about
  21:37. Test and check runs: about 50 minutes of the wall time (the whole suite 28, the
  browser tier 10, static and lint 4, the slice, base and repeat runs about 6, alongside
  the static run in part).
- Tokens, from this session's transcript (the newest .jsonl under the projects folder of ~/.claude),
  each assistant message counted once by id, taken 21:35:01 UTC: input 209, cache read
  20514017, cache creation 229552, output 82474; 111 requests.

## Hand-in

state: done
left: none
owed: Windows run (mini-2) of the changed test files: uv run --locked python -m pytest packages/rounds/tests/test_app_holds.py packages/rounds/tests/test_connector_answer.py packages/rounds/tests/test_asks.py packages/rounds/tests/test_ask.py -n 2
owed: macOS run (mac-1) of the same files: uv run --locked python -m pytest packages/rounds/tests/test_app_holds.py packages/rounds/tests/test_connector_answer.py packages/rounds/tests/test_asks.py packages/rounds/tests/test_ask.py -n 2
owed: rounds browser tests in Firefox and WebKit: uv run --locked python -m pytest packages/rounds -m browser -n 2 --browser firefox, and the same with --browser webkit
owed: moxi rounds check at the tip 225a47c63 (the queue sends it); the finish is the lead's to queue
owed: the three switches of the first build (notices.chat_quiet_minutes, asking.held_max, asking.set_aside) still to be recorded with moxi rounds switch; this pass adds none

All ten findings, L80 to L89, are fixed in one commit, 225a47c63, on
claude/cloud-build-opq-b4-f1, with decision 7's condition and the all-off proof. Nothing
is left in the tree uncommitted. No page file changed, so no render set is owed. The one
cause is set right in one place (`app_holds.append` takes a plan worked out under the
record's lock). Decision 3 is changed as the lead's note says: the guard is the put. No
new restriction or lost capability, and no question for the operator.
