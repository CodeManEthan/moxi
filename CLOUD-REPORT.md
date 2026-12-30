# B4 build: chat-open-line (moxi/operator-questions, stage B4), cloud session

Built on branch `claude/cloud-build-opq-b4` from fc14ce71fe147dec2cfc8f6317c0c28ea148db2c,
one package, `packages/rounds`. The three slices of the brief, in its order, each
committed and pushed with its tests green before the next began. The open line, B1, B2,
B3, B5 and B6 are not in it. Nothing here refuses a message, sends one back, lists a
question by itself, adds a line to a tool's answer or asks anything of the app or an
agent; every new setting ships off.

## S1: who a question was put to, and the hold record (47f41e883)

What it built:

- `asks.prepare` keeps the request's `to` (B7's name for every recipient the send
  resolved) in its plan, when the request has it. `asks.record` writes `to` on each
  `question.put` by ref, and for each new question writes a companion `question.put`
  beside its unchanged `question.asked` (same `comms:<id>` pointer, actor the sender).
  A record run again for the same message (`_asked_from`) reuses the question with that
  origin and writes no second put. If only the companion put fails, it is logged and
  the send is answered as before (the question is on the list; its put names nobody).
  A request without `to` (an older comms) writes the puts exactly as before.
- `events.py`: `question.put` may carry `to`.
- New module `app_holds.py`: `Put` (holder, question, event number, pointer, `to`,
  actor, time; known by `<holder>:<id>#<n>`), `Hold` (current ref, identity, its puts,
  distinct putters, latest put), `read`/`held` (the held set), the journal
  `app-holds.jsonl` (`append`, `read_journal`, `ended`), and the cache
  `app-holds-cache.json` (`summaries`). A put holds only for a name the caller hands in
  (from `chat_activity`'s identities); a put without `to` is never a hold. A question
  is held only while open, unanswered and in a round that has not ended; a moved one is
  held as its current record, once. Question state is read from the logs before the
  journal's lock; the lock covers only the append.
- `module.py`: two stores declared, `app_holds` (state, jsonl, keep, not rebuildable)
  and `app_holds_cache` (cache, file, rebuildable).

Tests (new `tests/test_app_holds.py`):
`test_a_new_question_gets_a_put_naming_whom_the_message_went_to`,
`test_a_put_by_ref_carries_its_recipients`,
`test_a_request_without_recipients_writes_the_put_as_before_and_holds_nothing`,
`test_a_record_run_again_reuses_the_question_and_writes_no_second_put`,
`test_a_put_that_cant_be_written_leaves_the_question_recorded`,
`test_only_an_app_identity_holds_a_question`,
`test_two_putters_make_one_hold_with_both_putters`, `test_each_identity_holds_its_own`,
`test_a_closed_question_is_held_by_nobody[answered|ruled|parked|withdrawn]`,
`test_a_released_hold_ends_and_a_later_put_starts_a_fresh_one`,
`test_a_release_for_one_identity_leaves_the_others_hold`,
`test_a_moved_question_is_held_once_as_its_current_record`,
`test_the_cache_reads_again_only_the_logs_that_changed`,
`test_the_cache_is_built_again_when_it_is_gone_or_unreadable`,
`test_an_old_put_without_recipients_is_never_a_hold`,
`test_the_record_holds_one_row_per_append_and_reads_back`. Changed pin:
`tests/test_module.py` `test_the_stores_are_the_nine_rounds_keeps` is now
`test_the_stores_are_the_eleven_rounds_keeps`.

Runs (Linux cloud sandbox, 4 cores, Python 3.12, -n 2): test_app_holds, test_asks,
test_module, test_events, test_moving: 371 passed, 2 skipped. `moxi-dev check --only`
names, refs, pronouns, machine, times, starts on packages/rounds: exit 0; ruff on the
touched files: pass.

The next slice must know: `app_holds.read(identities)` gives holds keyed by
`(ref, identity)`; a journal row ends the `(put key, identity)` pairs in its items'
`ends`.

## S2: the releases (55d2bf38c)

What it built:

- `app_holds.release(at=...)`: reads `chat_activity` (interface 16; with an older comms
  or none nothing is let go), the held set, then the receipts of the puts' message ids,
  and plans rows; `append` writes them under the lock with `_still_wanted`, which drops
  puts a row already ended and a spell already released, so overlapping passes, a
  restart and two callbacks at once let go once.
- Quiet (`spell`): from the later of the identity's last completed call and its last
  receipt, no call of it live; the spell is named `<identity>@<seq>` of that event.
  Every held question with a receipt for that identity goes, the last answer's
  included. Only at `AT_PASS` and only while `notices.timer` is true.
- Count: past `asking.held_max`, the oldest by latest put (ties by ref, then event
  number) whose newest put's receipt came before the `start_seq` of the identity's
  `last_started` completed call go, until that many remain or none can go. Checked at
  `AT_PUT` (in `asks.record`, when the request had `to`; it sends nothing), `AT_CALL`
  (the provider's new optional `completed(call)`, which logs any failure and never
  raises) and `AT_PASS`.
- `notice_timer.py`: a step `app holds` after the lander look, outside
  `notices.tell_stalls` and the stall reader.
- `settings.toml`: `notices.chat_quiet_minutes` (int, 0) and `asking.held_max` (int,
  0); `settings.py` refuses either below 0 (`HELD_COUNTS`). With both 0 nothing is read
  or let go, and no tool call starts a timer.
- An in-process lock beside the file lock: the connector's callbacks after two calls
  run in two threads of one process, and `moxi.files.lock` is not re-entrant (found by
  the overlapping-passes test).

Tests (in test_app_holds):
`test_with_every_count_off_nothing_is_let_go`,
`test_quiet_lets_go_of_every_question_handed_over_the_last_answers_too`,
`test_a_ring_into_a_long_idle_app_waits_its_whole_time_from_the_ring_once`,
`test_a_call_in_flight_holds_quiet_off`,
`test_a_call_whose_process_died_holds_quiet_off_no_longer` (added in S3's commit),
`test_a_spell_lets_go_once_though_passes_overlap_or_run_again` (three threads),
`test_with_the_timer_off_quiet_lets_nothing_go_and_the_count_still_does`,
`test_past_the_most_the_oldest_seen_by_a_later_call_go`,
`test_by_count_a_question_handed_in_the_last_answer_waits_for_a_later_call`,
`test_no_receipt_no_release`, `test_an_older_comms_or_none_lets_nothing_go`,
`test_a_put_checks_the_count_and_sends_nothing`,
`test_a_completed_call_checks_the_count_and_its_failure_changes_nothing`,
`test_the_counts_take_no_number_below_0`. Changed pins: test_notice_passes (`app holds`
joins `STEPS`, so `test_a_broken_step_fails_the_pass_there_and_the_others_still_run`
covers it), test_settings (`TYPES`, `DEFAULTS`, units).

Runs (-n 2): test_app_holds, test_asks, test_notice_passes, test_notice_timer,
test_notice_owed, test_stall_scan, test_setting_keys, test_settings, test_module,
test_level_notices, test_cut_notices: 469 passed, 2 skipped; test_self_start,
test_ready_list, test_moving, test_events: 395 passed. Names, refs, pronouns, machine,
times, starts: exit 0; ruff: pass.

The next slice must know: a release row's `putters` maps each putter to the refs it is
owed a message about; nothing sends yet.

## S3: setting aside and the message (ca1e73f70)

What it built:

- `connector.py`: `answer` takes `set-aside` before the page's kind check, behind
  `asking.set_aside` (bool, false; off, refused as a kind it doesn't take). It needs
  `said`; one entry per question is the tool's existing rule. A call's set-asides go in
  one `app_holds.set_aside` row (reason `set-aside`, identity None, the words by ref,
  the pointer `page:connector/<first act>@<time>`), ending every identity's hold of each
  named question; the question stays open, no park and no answer is written. A question
  nobody holds gets an `ignored` receipt. It needs no comms. The enum and the tool's
  description name the kind.
- `app_holds.send_owed`: every `(release, putter)` with no `told` row, sent only where
  `session_place()` is None, through `tell` with key `("app-holds", batch, putter)`,
  `held=True`, `steer=False`, `retry_reserved=True`, a `recheck`, no `replies_until`,
  no heads-up, no expiry; then `retry_told(prefix=("app-holds",))`. Before the first try
  and in every recheck the refs are read afresh: answered, closed, ended, or put again
  since the release are left out; none left, nothing is sent (a `told` row
  `nothing-left`). The text: how many, that they went back on the operator's list, when
  (`times.moment`), why, the ids, that they are still open; it asks nothing and takes no
  reply. A `told` row is written once the teller took the key; the teller owns the
  retries from then. With an older comms (no `Fresh` or `session_place`) or none,
  nothing is tried and it stays owed; with all three settings off nothing is sent.
- Senders: the notice pass after its releases, `asks.completed` after a completed call,
  and the connector after a set-aside. A put never sends.
- README (a section "Questions a chat app holds", the stores) and CHANGELOG.

Tests (in test_app_holds):
`test_set_aside_ends_every_hold_of_the_question_and_leaves_it_open`,
`test_set_aside_needs_no_comms`,
`test_each_putter_is_told_once_as_held_mail_that_asks_nothing`,
`test_two_putters_of_one_question_each_get_it_once`,
`test_inside_a_session_nothing_is_tried_and_the_message_stays_owed[inside|unplaced]`,
`test_a_release_at_a_put_inside_the_session_is_sent_later_once`,
`test_the_message_is_read_afresh_and_an_empty_one_is_never_sent`,
`test_a_question_put_again_since_is_left_out_of_the_try`,
`test_with_every_switch_off_nothing_is_sent`,
`test_an_older_comms_sends_nothing_and_keeps_it_owed`,
`test_a_set_aside_tells_each_putter_once_for_the_call`; in test_connector_answer:
`test_set_aside_is_refused_while_its_setting_is_off`,
`test_set_aside_ends_the_apps_hold_and_leaves_the_question_open`,
`test_set_aside_needs_the_users_words`. Changed pins: test_connector_answer
`test_answer_is_served_by_default_and_is_a_write_tool` (the enum), test_settings.

Runs (-n 2): test_app_holds, test_connector_answer, test_connector,
test_connector_open_questions, test_connector_rounds, test_asks, test_settings,
test_setting_keys, test_module, test_notice_passes, test_notice_timer,
test_keep_sorted: 453 passed, 2 skipped. Names, refs, pronouns, machine, times, starts:
exit 0; ruff on packages/rounds: pass.

## 4.3's table, row by row

| Case | Test |
|---|---|
| Two agents put one question | `test_two_putters_make_one_hold_with_both_putters`, `test_two_putters_of_one_question_each_get_it_once` |
| Put again after release | `test_a_released_hold_ends_and_a_later_put_starts_a_fresh_one` |
| Answered or ruled between quiet and the message | `test_the_message_is_read_afresh_and_an_empty_one_is_never_sent`, `test_a_question_put_again_since_is_left_out_of_the_try` |
| Released by count at a put, inside the putter's session | `test_a_put_checks_the_count_and_sends_nothing`, `test_a_release_at_a_put_inside_the_session_is_sent_later_once` |
| Handed over in the call's last answer | `test_quiet_lets_go_of_every_question_handed_over_the_last_answers_too`, `test_by_count_a_question_handed_in_the_last_answer_waits_for_a_later_call` |
| Cleared unread, or only counted in a ring | `test_no_receipt_no_release` (no receipt is what comms gives for both; comms' own tests prove that) |
| The connector's process died in a call | `test_a_call_whose_process_died_holds_quiet_off_no_longer` (comms reads it as ended at its start) |
| Putter's name gone or session cold | held mail through the teller (`test_each_putter_is_told_once_as_held_mail_that_asks_nothing` pins `held=True`, no heads-up); the unbound and unknown name outcomes are comms' teller's, tested in comms |
| Comms without rounds; rounds without comms | `test_an_older_comms_or_none_lets_nothing_go`, `test_an_older_comms_sends_nothing_and_keeps_it_owed`, `test_set_aside_needs_no_comms`; comms without a provider callback: B7's comms tests |
| Notice timer off | `test_with_the_timer_off_quiet_lets_nothing_go_and_the_count_still_does` |
| Several connector clients | holds, spells and batches are keyed by identity: `test_each_identity_holds_its_own`, `test_a_release_for_one_identity_leaves_the_others_hold` |

Both upgrade orders: a new rounds beside an older comms (no `to`: no hold; no
`chat_activity`: no release; no `Fresh`/`session_place`: nothing sent) is tested above;
an older rounds beside B7's comms is comms' provider without `completed`, which B7 tested.

## Whole-package runs and checks at the tip

All on the Linux cloud sandbox (4 cores, Python 3.12), at ca1e73f70:

- rounds whole suite, `-n 2`: **13150 passed, 68 failed, 7 skipped** in 26:06. All 68
  failures are `tests/test_rule.py` (`moxi rounds rule` refused with "unrecognized
  arguments: Q1", and `StopIteration`s after it); `tests/test_rule.py` alone gives the
  same 68 failed, 102 passed at the base fc14ce71f, with rounds' source and tests put
  back to the base in place. Red at the base, not from this build; not mended.
- The base run of the whole suite before the build was stopped at 28%, all passed but
  one skip.
- rounds browser tests in Chromium, `-m browser -n 2`: **228 passed** in 11:19.
- Five repeats, `-n 2`, of `tests/test_app_holds.py` (its spell test runs three
  threads at once): 45 passed each time.
- `moxi-dev check --static`: every step passes for the code (tags, refs, names, ruff,
  release, pronouns, times, reads, starts); its machine-text step refused only this
  report's sandbox paths while the report was uncommitted, which this version no longer
  has. `moxi-dev check --only lint packages/rounds`: sync pass, lint pass (import
  contracts kept, deptry clean), exit 0.

## Switches (declared here; `moxi rounds switch` could not run in this sandbox)

Each ships off; the operator's values go in the operator's own rounds config, not in a
shipped default:

- `--key rounds:notices.chat_quiet_minutes --how "set notices.chat_quiet_minutes = 45 in rounds' config; read only while notices.timer is true" --needs operator --stage B4`
- `--key rounds:asking.held_max --how "set asking.held_max = 10 in rounds' config" --needs operator --stage B4`
- `--key rounds:asking.set_aside --how "set asking.set_aside = true in rounds' config" --needs operator --stage B4`
- Prerequisite `rounds:notices.timer`: its installed value was not read here (no
  operator config in this sandbox). S342 records that the operator had the notices timer
  turned off; the lead reads the real value (`moxi config rounds show notices.timer`, and
  whether `rounds.notices.timer` is enabled) and reports it. While it is off, quiet
  releases nothing and pending messages go only after a completed call or a set-aside.

Each needs comms at interface 16 (B7, landed) for the first two and for the message.

## Decisions the design left open

1. **Module and cache names** (low; forecloses nothing). `app_holds.py`, since
   `holds.py` already holds the stage-hold rule; the cache is declared as its own store
   `app_holds_cache` (`app-holds-cache.json`, kind `file`, rebuildable).
2. **Identity match** (low). A `to` name holds when it equals one of `chat_activity`'s
   identities exactly.
3. **Quiet spell** (medium; forecloses nothing). Named by the identity and the sequence
   number of the later of its last completed call and last receipt. One spell lets go
   once: a second release in the same spell is not written even if a hold with a receipt
   came in late.
4. **Count eligibility of a question with several puts** (medium). Judged by its newest
   put: that put's receipt must come before the start of the identity's
   `last_started` completed call. A question is released by quiet when any of its puts
   to that identity has a receipt.
5. **Set-aside without an identity** (low). The connector acts as no identity, so a
   set-aside reads every name a put names, not only app identities, and ends every
   hold of the question.
6. **A new question's own put** (low). Its `put` list (read API, index, export) now
   includes its own origin pointer, as the companion put writes it; nothing counts puts.
7. **The tool's schema and description name `set-aside`** even while it is off, and it
   is refused then (medium). The description is not the tool's answer, and no line is
   added to any answer; if the lead reads it otherwise, the enum entry and the sentence
   can be dropped without touching the rest.
8. **"Put again since"** (low). A put of the question with a time at or after the
   release's, at second resolution, leaves it out of that release's message.
9. **The `told` row** (low). Written once the teller has the key; retries are then the
   teller's (`retry_told`, called by the pass, the callback and the connector). A teller
   key forgotten after its keep days is not resent, since the row stays.
10. **Files beyond the design's list** (low). `settings.py` (the range check of the two
    counts), `tests/test_notice_passes.py` and `tests/test_settings.py` (pinned sets);
    rounds' `tests/test_asks.py` needed no change, the new puts are tested in
    test_app_holds.
11. **The in-process lock** (low): see S2.

Nothing in what B7 landed differs from the design in what it does, as far as B4 reads it:
`chat_activity`'s `last_started` is what the count uses.

No page file changed (rounds' web/, page.py, pagehandlers.py untouched), so no render
test or picture set is owed.

## The cloud session

- The notes copy: the `moxi-notes` folder beside the moxi checkout; 773M, 37315 files;
  clone time not known (it was there at the first command). Read:
  notes/designs/operator-questions/cloud-prompt-b4.md, brief-b4-build-1.md,
  base-b4-1.md, note-b4.md, design.md (sections 0, 3.2, 4.2, 4.3, 7, 8, 10),
  lead-notes.md (design-v20, v22-lead, d219), design-records.md (v22-files, v23),
  b7-build.md (S2, S3, decisions). Files named and not in the copy: none (the brief
  names no skill file; module-shaping and the commit skill are skills, below).
- Not done here that a builder on the lead's computer does: the rounds commands
  (claim, next, check, merge-target, finish, switch); Windows (mini-2) and macOS
  (mac-1) runs; the commit step with `moxi repo rules` and its Commit-Check trailer
  (commits here carry no trailers and end in `[skip ci]`); the module-shaping and commit
  skills (CONTRIBUTING.md was read instead: new public surface kept in rounds, `_s`/
  `_minutes` units, keyword-only bools, CHANGELOG under Unreleased, no version change);
  Firefox and WebKit runs; a render set.
- Installed or worked around: uv `native-tls` in uv's system config, a test user
  `checker`, uv and the CA bundle copied, tini from apt (about 1 minute together); `uv
  sync --locked` (about 1 minute); Playwright's Chromium 1248 symlinked to the
  preinstalled 1243 in the test user's Playwright folder (under a minute). Commands
  longer than 10 minutes ran detached with a log, waited on. The base run of the
  whole rounds suite was stopped by me at 28% (all passed, 1 skipped) so the slice tests
  could run alone.
- Times (UTC): first command 18:26:24; last push at the report commit, about 19:50.
  Test and check runs took about 60 of the about 84 minutes: the whole suite 26, the
  browser suite 11, the stopped base run about 9, the static and lint checks about 4,
  the slice runs and repeats about 10.
- Tokens, from this session's transcript (the newest .jsonl under the projects folder of
  `~/.claude`), each assistant message counted once by id, taken 19:48:36 UTC:
  input 356, cache read 41422005, cache creation 298453, output 110436; 189 requests.

## Hand-in

state: done
left: none
owed: Windows run (mini-2) of the changed test files: uv run --locked python -m pytest packages/rounds/tests/test_app_holds.py packages/rounds/tests/test_connector_answer.py packages/rounds/tests/test_module.py packages/rounds/tests/test_notice_passes.py packages/rounds/tests/test_settings.py -n 2
owed: macOS run (mac-1) of the same files: uv run --locked python -m pytest packages/rounds/tests/test_app_holds.py packages/rounds/tests/test_connector_answer.py packages/rounds/tests/test_module.py packages/rounds/tests/test_notice_passes.py packages/rounds/tests/test_settings.py -n 2
owed: rounds browser tests in Firefox and WebKit: uv run --locked python -m pytest packages/rounds -m browser -n 2 --browser firefox, and the same with --browser webkit
owed: the three switches recorded with moxi rounds switch (commands under Switches), and the installed value of notices.timer read and reported
owed: moxi rounds check at the tip ca1e73f70 (the queue sends it); the merge into main is the lead's to queue, not this session's

The three slices are built and pushed: S1 47f41e883, S2 55d2bf38c, S3 ca1e73f70, on
claude/cloud-build-opq-b4. Nothing of the build is left in the tree uncommitted. The one
red in the whole rounds suite, tests/test_rule.py (68), is red at the base as well. No
render set is owed: no page file changed. No deploy step beyond the switches: both
stores are made on first use. Decisions of medium weight for the lead: 3 (one release
per quiet spell), 4 (count judged by a question's newest put) and 7 (the answer tool's
schema and description name set-aside while it is off).
