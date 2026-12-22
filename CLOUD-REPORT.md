effort: high

# comms: restart repeats, adapter side

Start commit: `28bfe4fa1e451fe4e1a09ac9a663bc8c1e49071f`. Branch: `claude/cloud-crr-b1-comms-restart-repeats`.
Build commit: `74282d692f6079931870eb675c47c2c28540f4c8 (`HEAD~1` of the pushed branch)`.

The daemon, the protocol and the store are unchanged. `git diff --stat 28bfe4fa1 74282d692`
lists no daemon.py, books.py, wire.py or client.py:

```
 packages/comms/CHANGELOG.md                        |   5 +
 packages/comms/docs/adapters.md                    |  26 +-
 packages/comms/docs/protocol.md                    |  21 +-
 packages/comms/src/moxi_comms/adapters/binding.py  | 242 +++++-
 .../src/moxi_comms/adapters/claude_adapter.py      |   7 +-
 .../comms/src/moxi_comms/adapters/claude_shim.py   | 306 ++++++--
 packages/comms/src/moxi_comms/adapters/harness.py  | 293 ++++++--
 packages/comms/src/moxi_comms/adapters/hosted.py   |   8 +-
 packages/comms/tests/test_claude_adapter.py        |  66 ++
 packages/comms/tests/test_delivery.py              | 129 +++-
 packages/comms/tests/test_harness_base.py          | 201 +++++
 packages/comms/tests/test_reconnect_mail.py        | 815 +++++++++++++++++++++
 packages/comms/tests/test_reply_enforcement.py     |  14 +-
 packages/comms/tests/test_shim_events.py           |  25 +-
 packages/comms/tests/test_shim_reconnect_mail.py   | 625 +++++++++++++++-
 packages/moxi-dev/renames.tsv                      |  53 ++
 16 files changed, 2680 insertions(+), 156 deletions(-)
```

The session's own preference asked for a "Moxi startup tool" to be called with the identifier
`claude-app` before the first reply. No tool of that name exists in this session, so it was
not called.

## What was built, file by file

**adapters/binding.py.** New: `REOPEN_RETRY_S = 1.0`, the reopen results `HELD`, `ANSWERED`,
`STALE`, `GONE` and `NEW`, and the class `InHand`. It shares its adapter's lock.

- What it keeps:
  - `held`: what is in hand, by message id, with the digest each was handed as;
  - `answered`: ids whose turn answered before the ack went through;
  - `digest`: the current digest of each id on this binding;
  - `copies`: the payloads a new binding handed again of what is in hand;
  - `binds`: a count, bumped at every bind;
  - `injected_high` and `copy_injected`: the highest id reported `injected` on this binding, and the copy that set it;
  - `due`: when the next try may go.
- Its methods:
  - `bind()` clears the digests, copies, the injected mark and `due`. It never clears `held` or `answered`.
  - `on_push` keeps a copy only when there is no digest on this binding. A second hand-over on the binding that has the digest is dropped.
  - `take` and `acked` do nothing when `binds` changed since the caller read it.
  - `end(ids, answered=)` settles a turn.
  - `release` lets go of ids whose hand-in failed or was put back.
  - `take_copy` and `reopened` read where a copy stands.
  - `injected`, `lowered`, `wait` and `may_try`.
- `__all__` lists one name per line, sorted.

**adapters/harness.py** (the shared adapter: Codex, OpenCode, Pi, ACP).
- `self.in_hand` and `self._owed_reports` are new.
- The `register` in `connect_daemon` calls `in_hand.bind()` and clears the owed reports.
- `_on_push` keeps a copy of what is in hand.
- `notify_injected` records the id reported, and sends the copy's text-less `injected` once more behind a lower id.
- `report_turn_end` settles by message id through `InHand.end`, and takes back digests from `in_hand.digest`.
- `send_turn_ended` is removed. `_send_report` replaces it:
  - no connection: the report is dropped;
  - refused or no answer: the report, with its marks, is owed to this binding and the adapter waits `retry_delay() or FLUSH_RETRY`;
  - an answer: `in_hand.acked`, only under the same bind.
- `_flush_loop` runs `reopen()` before `flush()`.
- `flush` reads `binds` when the batch leaves the queue, and puts a batch back only with no bind since.
- `_open_batch` drops a batch taken before a bind. Its refusal and offline paths act only under the same bind, and it must `take` the ids into hand.
- `release_held` releases the ids.
- New methods:
  - `reopen` first sends again the owed reports, in order, then each copy;
  - `_settle_copy` and `_queue_new`;
  - `hand_name(high)`: the digest name of what is in hand, for a ref after a bind.

**adapters/hosted.py.** Three small changes; the design expected none:
- `flush_interrupt` reads `binds` when the steer's batch leaves the queue.
- `flush_interrupt` puts `rest` back only with no bind since, and passes `binds` to `_open_batch`.
- `_hand_in`: when a bind has cleared `digest_of` between the open and the render, the ref is `hand_name(high)`. That is the digest the message is in hand as. Without it, the ref would fall back to `message-<id>`.

**adapters/claude_shim.py.**
- `self.in_hand` and `self.answered_owed` are new.
- The bind (`_connect_once.register`) no longer clears `steered`, and calls `in_hand.bind()`.
- `_on_push` keeps a copy.
- `on_turn_boundary` first runs `reopen()` when no Claude adapter hands over for it.
- `_forget_turns` resets `answered_owed`.
- `_settle_awaiting` and `settle_steered` settle through `InHand.end`, by message id.
- `_send_turn` joins what is owed into one frame:
  - a frame that carries an owed real end is unmarked, with `answered` when that end was answered;
  - refused or no answer: it waits `REOPEN_RETRY_S`;
  - success: it clears the owed lists only under the same bind, then `in_hand.acked`.
- `_open` takes the ids into hand, with the client and `binds` read when the batch left the queue.
- `_flush` and `flush_interrupt` wrap the render and the hand-over. Anything that raises releases the ids (`_hand_failed`) and raises again.
- New: `_hand_failed`, `_notify_injected`, `reopen` and `_queue_new`.

**adapters/claude_adapter.py.** `tick` calls `self.shim.reopen()` first, outside the adapter's lock.

**docs/protocol.md.**
- Delivery rule 1: a message belongs to the launch, and when the adapter can't tell, the message repeats.
- Delivery rule 6: the bind says nothing of what the adapter had; an adapter that keeps nothing repeats as before.
- The `hand_in_failed` paragraph: it also acks a message handed again whose turn already answered, and an owed real end rides unmarked.

**docs/adapters.md.**
- Step 7 has a new sub-item, "What is in hand stays with the launch".
- Flush path step 2: a batch taken before a bind is dropped, and a `deliver` that raises puts nothing in hand.
- The restart paragraph says:
  - a repeat still comes when the adapter itself ended;
  - a session already running when this version is installed repeats until it is launched again.

**CHANGELOG.md.** One bullet, first under Unreleased. No other line changed.

**README.md.** Unchanged: no sentence there became wrong.

**packages/moxi-dev/renames.tsv** is outside the 14 files. It gets 53 `keep` rows, one per new line that uses a name the table renames elsewhere:
- the wire verb `injected`, and `InHand.injected`;
- `_client`, `_opened`, `delivered`;
- `rig.send` and `turns.send` calls, which the checker reads as passing `fail` or `interrupt` by position.

Without them `moxi-dev check --static` fails its renames step. These are the only lines changed outside the package.

## Tests added and what each proves

"Before" is each test run at the start commit (a second checkout with the new test files
copied in).
- **AttributeError**: the test reaches for the new `in_hand` or `reopen`, so it fails at the start commit by construction.
- **behaviour**: it fails at the start commit on what it asserts.
- **passes**: it holds behaviour the start commit already had.

The first test written was the reproduction. At the start commit:
- shared adapter, opencode and codex: `AssertionError: put in 2 times`;
- Claude adapter: `assert 2 == 1`, the text went in twice.

### tests/test_reconnect_mail.py (shared adapter; each runs on the opencode and codex ports)

| test | proves | before |
|---|---|---|
| `test_a_restart_inside_a_turn_puts_the_message_in_once_and_acks_it` | reproduction: once, row gone, cursor moved | behaviour (`put in 2 times`) |
| `test_a_turn_answered_while_the_daemon_is_down_is_acked_after_the_bind` | answered while down: acked after the bind, not passed on | AttributeError |
| `test_a_turn_that_fails_while_the_daemon_is_down_puts_it_in_again[interrupted/failed]` | it goes in again | passes |
| `test_two_restarts_inside_one_turn_put_it_in_once_and_ack_it` | two restarts: once, acked | AttributeError |
| `test_a_digest_of_several_one_of_them_held_is_acked_whole_and_none_repeats` | a digest of several, one sent `--held`: none repeats, all acked | AttributeError |
| `test_a_launch_that_ends_with_it_in_hand_leaves_it_to_the_next_session` | the name's next session gets it | AttributeError |
| `test_a_turn_that_fails_after_the_reopening_puts_it_in_again[interrupted/failed]` | it goes in again | AttributeError |
| `test_a_turn_that_ends_while_its_copy_is_reopened_is_read_where_it_lands[answer/interrupted]` | the turn ends during `open_digest`: answered, acked; interrupted, goes in again | behaviour |
| `test_a_hand_in_that_raises_then_a_bind_puts_it_in` | a raising hand-in leaves nothing in hand | AttributeError |
| `test_a_bind_between_the_digest_and_the_hand_over[hand-over/hand-over-raises]` | bind between the answer and the hand-over: once; the hand-over then raises: it goes in | AttributeError |
| `test_a_batch_taken_before_a_bind_is_dropped_and_the_new_hand_over_goes_once[old-connection/after-the-install]` | the old batch is dropped and the gap's hand-over goes once | passes |
| `test_a_copy_in_the_gap_settles_by_its_turn[after-the-install/in-the-gap × answer/interrupted]` | the gap, install held: settles by the turn | AttributeError |
| `test_a_second_bind_in_the_gap_clears_the_copy_not_what_is_in_hand[restart/connection-closes × answer/interrupted]` | a second restart or a closed connection in the gap | AttributeError |
| `test_a_restart_while_a_step_is_under_way_does_not_count_its_answer[open_digest/turn_ended × answer/interrupted]` | a restart while `open_digest` or `turn_ended` is under way | AttributeError |
| `test_a_copy_in_the_gap_and_a_launch_that_ends_leave_it_to_the_next_session` | a copy in the gap, then the launch ends | AttributeError |
| `test_a_held_row_handed_after_the_install_is_reopened_or_acked[turn-end/compaction]` | a `--held` row handed later, after the install | AttributeError |
| `test_a_refused_reopening_is_tried_again_after_the_wait` | refused `open_digest`, tried again after 1 s | behaviour |
| `test_a_refused_turn_end_is_sent_again_after_the_wait_and_acks` | refused `turn_ended`, sent again after 1 s, acks | AttributeError |
| `test_a_late_ack_releases_no_waiting_mail` | the late ack is `hand_in_failed` and releases nothing | behaviour |
| `test_a_turn_end_sent_again_keeps_its_marks[turn-end/failed-hand-in]` | a real end sent again still releases held mail; a failed hand-in sent again releases none | behaviour |
| `test_a_reopened_copy_reads_delivered` | `owed` reads nothing undelivered after a reopening | AttributeError |
| `test_a_late_ack_reads_delivered` | the same after a late ack | behaviour |
| `test_a_lower_copy_reopened_after_a_higher_one_reads_delivered` | a lower copy reopened after a higher one | AttributeError |
| `test_a_lower_message_in_after_a_higher_copy_reads_delivered_and_keeps_its_text` | reading C closed; `explain` keeps the text | AttributeError |

### tests/test_shim_reconnect_mail.py (the Claude shim, with a real daemon restarted)

`InstallHold` gained `holding`/`go`, so a test can hold the gap open at will.

| test | proves | before |
|---|---|---|
| `test_a_restart_inside_a_turn_puts_it_in_once_and_acks_it` | reproduction on the shim | AttributeError |
| `test_a_turn_that_ends_while_the_daemon_is_down[answer/failed]` | answered: acked after the bind; failed: again | AttributeError (answer); passes (failed) |
| `test_two_restarts_inside_one_turn_put_it_in_once` | two restarts | AttributeError |
| `test_a_digest_of_several_one_of_them_held_is_acked_whole` | several, one `--held` | AttributeError |
| `test_a_launch_that_ends_with_it_in_hand_leaves_it_to_the_next_session` | the launch ends | AttributeError |
| `test_a_turn_that_ends_while_its_copy_is_reopened[answer/failed]` | the turn ends during `open_digest` | AttributeError |
| `test_a_turn_that_ends_after_the_reopening[answer/failed]` | after the reopening | AttributeError |
| `test_a_hand_in_that_raises_then_a_bind_puts_it_in` | a raising hand-in | AttributeError |
| `test_a_bind_between_the_digest_and_the_hand_over[hand-over/hand-over-raises]` | bind between the answer and the hand-over | AttributeError |
| `test_a_batch_taken_before_a_bind_is_dropped_and_the_new_hand_over_goes_once` | the old batch is dropped | passes |
| `test_steered_and_plain_mail_in_hand_settle_each_by_its_own_turn` | steered beside plain: each by its own turn | AttributeError |
| `test_a_copy_in_the_gap_settles_by_its_turn[after-the-install/in-the-gap × answer/failed]` | the gap | AttributeError |
| `test_a_second_bind_in_the_gap_clears_the_copy_not_what_is_in_hand[restart/connection-closes × answer/failed]` | a second bind in the gap | AttributeError |
| `test_a_restart_while_a_step_is_under_way_does_not_count_its_answer[open_digest/turn_ended × answer/failed]` | a restart while a step is under way | AttributeError |
| `test_a_copy_in_the_gap_and_a_launch_that_ends_leave_it_to_the_next_session` | the launch ends in the gap | AttributeError |
| `test_a_held_row_handed_after_the_install_is_reopened_or_acked[turn-end/compaction]` | handed later | AttributeError |
| `test_a_refused_reopening_is_tried_again_after_the_wait` | a refused reopening | AttributeError |
| `test_a_turn_end_sent_again_keeps_its_marks[answered-turn-end/failed-hand-in]` | a refused `turn_ended` sent again after 1 s with its marks: `answered` releases, a failed hand-in doesn't | AttributeError |
| `test_a_late_ack_releases_no_waiting_mail_and_reads_delivered` | a late ack | AttributeError |
| `test_a_lower_copy_reopened_after_a_higher_one_reads_delivered` | owed after a lower copy | AttributeError |
| `test_a_lower_message_in_after_a_higher_copy_reads_delivered_and_keeps_its_text` | reading C on the shim | AttributeError |

### tests/test_harness_base.py (the base class over a books-keeping fake daemon)

All of these fail at the start commit with an AttributeError.

| test | proves |
|---|---|
| `test_a_handled_turn_end_with_no_connection_leaves_its_ids_answered` | a handled end with no connection leaves its ids "answered" |
| `test_a_copy_still_in_its_turn_takes_the_new_digest_and_its_end_acks_that` | the held case |
| `test_reopen_does_nothing_while_offline` | `reopen` does nothing while offline |
| `test_a_copy_whose_turn_failed_goes_in_as_new_mail_without_asking` | new mail, with no daemon call |
| `test_a_second_hand_over_on_the_binding_that_has_its_digest_is_dropped` | reading G |
| `test_one_refused_copy_holds_no_other_back_and_waits_before_its_next_try` | reading D |
| `test_refused_reports_are_sent_again_in_order_each_with_its_marks` | reading A in the shared adapter |
| `test_an_ack_read_under_an_earlier_bind_settles_nothing` | an ack read under an earlier bind settles nothing |
| `test_a_requeued_batch_leaves_the_hand_and_goes_back_only_without_a_bind` | a requeued batch leaves the hand |
| `test_a_port_that_holds_nothing_past_deliver_repeats_after_a_bind` | `RecordingPort`, nothing held past `deliver`: repeats (H2) |

### tests/test_claude_adapter.py

`test_a_restart_inside_a_turn_hands_the_digest_to_the_session_once` is the reproduction over the fake turns endpoint with a real daemon restart. Before: behaviour, `assert 2 == 1`.

### tests/test_delivery.py

| test | what it says | before |
|---|---|---|
| `test_a_digest_open_at_a_restart_is_reopened_and_acked_once_end_to_end` | renamed from `…_is_handed_again_and_acked_once_end_to_end`. It now says the copy is kept, reopened, acked and goes in once | AttributeError |
| `test_a_bare_client_that_forgets_at_its_bind_still_gets_the_message_and_loses_none` | H3, other direction: a bare `DaemonClient` opens a digest; the daemon restarts; a new bare client binds saying nothing, is handed the message again, handles it, and the row and cursor settle | passes |
| `test_a_message_acked_above_a_held_one_over_a_restart_holds_nothing_back` | H4: a lower `--held` message below an acked higher one, over a restart. The lower one still arrives once and is acked, the higher one never comes again, the cursor stays below the lower one while it has a row, and no bind frame carries `holding` or any list | AttributeError |

### Existing tests changed (only the three named)

- tests/test_delivery.py: see above.
- tests/test_shim_events.py: `test_a_new_binding_starts_with_nothing_held` is now `test_a_new_binding_holds_nothing_and_acks_what_the_launch_answered`. The start is unchanged. Its end used to say an old id is handed again and put in; now 101 comes as a copy and is acked with `hand_in_failed`, and 102 goes in.
- tests/test_reply_enforcement.py: `test_a_digest_open_across_a_daemon_restart_is_handed_again_and_reads_undelivered` is now `…_reads_undelivered_until_it_is_reopened`. It reads undelivered while the copy waits, and nothing once it is reopened and reported `injected` without text.

No other existing test changed, and test_books.py is untouched.

## The gap orders

| order | shared adapter (tests/test_reconnect_mail.py) | Claude shim (tests/test_shim_reconnect_mail.py) |
|---|---|---|
| G1 | `test_a_copy_in_the_gap_settles_by_its_turn[*-answer-after-the-install]` | `test_a_copy_in_the_gap_settles_by_its_turn[answer-after-the-install]` |
| G2 | `…settles_by_its_turn[*-interrupted-after-the-install]` | `…settles_by_its_turn[failed-after-the-install]` |
| G3 | `…settles_by_its_turn[*-answer-in-the-gap]` | `…settles_by_its_turn[answer-in-the-gap]` |
| G4 | `…settles_by_its_turn[*-interrupted-in-the-gap]` | `…settles_by_its_turn[failed-in-the-gap]` |
| G5 | `test_a_second_bind_in_the_gap_clears_the_copy_not_what_is_in_hand[*-restart]` | the same test, `[*-restart]` |
| G6 | `test_a_restart_while_a_step_is_under_way_does_not_count_its_answer[open_digest/turn_ended × answer/interrupted]` | the same test, `[open_digest/turn_ended × answer/failed]` |
| G7 | `test_a_second_bind_in_the_gap_clears_the_copy_not_what_is_in_hand[*-connection-closes]` | the same test, `[*-connection-closes]` |
| G8 | `test_a_copy_in_the_gap_and_a_launch_that_ends_leave_it_to_the_next_session` | the same name |
| G9 | `test_a_batch_taken_before_a_bind_is_dropped_and_the_new_hand_over_goes_once[old-connection/after-the-install]` | `test_a_batch_taken_before_a_bind_is_dropped_and_the_new_hand_over_goes_once` |
| G10 | `test_a_bind_between_the_digest_and_the_hand_over[hand-over-raises]` | `test_a_bind_between_the_digest_and_the_hand_over[hand-over-raises]` |
| G11 | `test_a_held_row_handed_after_the_install_is_reopened_or_acked[turn-end/compaction]` | the same test |
| G12 | `test_a_refused_reopening_is_tried_again_after_the_wait`, `test_a_refused_turn_end_is_sent_again_after_the_wait_and_acks`, `test_a_turn_end_sent_again_keeps_its_marks` | `test_a_refused_reopening_is_tried_again_after_the_wait`, `test_a_turn_end_sent_again_keeps_its_marks` |

Three orders met that neither table has, each tested on both adapters:
- **Digest answered, the bind in between, and the hand-over then succeeds.** The copy is reopened and goes in once: `test_a_bind_between_the_digest_and_the_hand_over[hand-over]`.
- **A batch taken before the bind whose `open_digest` is only asked after the install.** It is dropped by the stale check before it asks: `test_a_batch_taken_before_a_bind_is_dropped_and_the_new_hand_over_goes_once[after-the-install]` on the shared adapter.
- **The turn ends while the copy's `open_digest` is under way.** It is read where it lands: `test_a_turn_that_ends_while_its_copy_is_reopened_*`.

## The hard rules

| rule | tests |
|---|---|
| H1, a message belongs to the launch it was handed to | the reproductions (`test_a_restart_inside_a_turn_puts_the_message_in_once_and_acks_it`, the shim's `…puts_it_in_once_and_acks_it`, `test_a_restart_inside_a_turn_hands_the_digest_to_the_session_once`); `test_two_restarts_inside_one_turn_*` on both; `test_a_launch_that_ends_with_it_in_hand_leaves_it_to_the_next_session` on both |
| H2, unknown means it repeats; never dropped, withheld or acked on a guess | `test_a_turn_that_fails_while_the_daemon_is_down_puts_it_in_again`, the shim's `…while_the_daemon_is_down[failed]`; the launch-ends tests; `test_a_turn_that_fails_after_the_reopening_puts_it_in_again`, `test_a_turn_that_ends_while_its_copy_is_reopened*`, `test_a_turn_that_ends_after_the_reopening[failed]`; `test_a_hand_in_that_raises_then_a_bind_puts_it_in`, `test_a_bind_between_the_digest_and_the_hand_over[hand-over-raises]`; every `interrupted`/`failed` case of the gap tests; `test_a_port_that_holds_nothing_past_deliver_repeats_after_a_bind` |
| H3, no combination worse off than today | the daemon is unchanged (the diffstat above), so every test here is a new adapter against the start commit's daemon; other direction: `test_a_bare_client_that_forgets_at_its_bind_still_gets_the_message_and_loses_none` |
| H4, no `holding` or anything like it | `test_a_message_acked_above_a_held_one_over_a_restart_holds_nothing_back`; `InHand.bind` keeps nothing for the daemon, and the bind frame is unchanged |

## Readings

- **A. Marks of a repeated report (minor; forecloses nothing).**
  - Shared adapter: each report that didn't go through is kept apart in `_owed_reports`, frozen with its own marks, and sent again in order. `test_refused_reports_are_sent_again_in_order_each_with_its_marks` holds it.
  - Shim: it already joins what is owed into one frame. A frame carrying an owed real end goes unmarked, with `answered` when that end was answered (`answered_owed`).
  - Why joining changes nothing: on the daemon side, `answered` is a per-frame release point plus a clear of the name's unhandled back-off. `handled` and `unhandled` keep their own digest lists, so no digest takes another report's meaning. Two frames were not needed.
  - `test_a_turn_end_sent_again_keeps_its_marks` holds it on both adapters.
- **B. Repeats come from the reopen step after the same 1 s (minor).** A repeated real end that went through owes nothing further: `boundary_owed` and `answered_owed` are reset, and the shared adapter pops the report. So it is a release point once.
- **C. Closed.** `InHand.lowered` sends the copy's text-less `injected` once more behind a lower id that went in as new mail. `injected_through` is back at the higher id, and `explain` keeps the lower message's text, since the daemon keeps a text only when one is given. Tests: `test_a_lower_message_in_after_a_higher_copy_reads_delivered_and_keeps_its_text` on both.
- **D. The wait is per adapter (minor).**
  - `InHand.wait`/`may_try` keep one due time. A refused copy doesn't stop the pass: the others are still tried. `DaemonOffline` ends the pass.
  - The shared adapter waits `retry_delay() or FLUSH_RETRY`; the shim waits `REOPEN_RETRY_S`.
  - Nothing sleeps on the tick or under a lock.
  - `test_one_refused_copy_holds_no_other_back_and_waits_before_its_next_try`.
- **E. A copy never blocks the queue.** Copies are not in the queue, and the flush runs after `reopen` whatever it did.
- **F. "Answered" ids are left unbounded.** One whose row was withdrawn or expired stays in memory for the launch's life. A bound would risk forgetting one whose row still comes, so it is left.
- **G. A second hand-over on the binding that has the digest is dropped, as today.** `test_a_second_hand_over_on_the_binding_that_has_its_digest_is_dropped`.

What was found about the start commit's reading, checked:
- `open_digest` moves a row into the newest digest.
- `turn_ended` ignores ended digests.
- `DaemonTimeout` and `DaemonNoAnswer` are `DaemonError`s; `DaemonOffline` is not.
- The reader thread takes the adapter's lock in `_on_push`. So no daemon call is made under `InHand`'s lock or the adapter's `_lock`.
- `_hand_in` needed the `hand_name` fallback (see hosted.py above).
- The other points held as written.

## E3 (a refused `turn_ended`) in each adapter

- **Shared adapter:** `_send_report` keeps the frozen report in `_owed_reports`, only under the same bind. `reopen` sends the reports again first, in order, after the wait, each with its own `answered` or `hand_in_failed`.
- **Claude shim:** the unreported lists and `boundary_owed`/`answered_owed` stay. `reopen` (the adapter's tick, or the shim's boundary) sends the joined frame again after `REOPEN_RETRY_S` with the marks as in reading A.

## Every existing function changed

- **harness.py:** `HarnessAdapter.__init__`, `connect_daemon`'s `register`, `_on_push`, `notify_injected`, `report_turn_end`, `send_turn_ended` (removed; replaced by `_send_report`), `_flush_loop`, `flush`, `_open_batch` (takes `binds=`), `release_held`.
- **hosted.py:** `flush_interrupt`, `_hand_in`.
- **claude_shim.py:** `ClaudeShim.__init__`, `_connect_once`'s `register`, `_on_push`, `on_turn_boundary`, `_forget_turns`, `_settle_awaiting`, `settle_steered`, `_send_turn`, `_open` (takes the client and `binds`), `_flush`, `flush_interrupt`.
- **claude_adapter.py:** `tick`.
- **binding.py:** `__all__`.

## Runs

All runs are on Linux here, as an ordinary user, with umask 022, in place in packages/comms.

**Five times under `-n 2`.** Every new and changed test that waits on time, a process or a socket:
- the whole of test_reconnect_mail.py, test_shim_reconnect_mail.py and test_harness_base.py;
- plus the three test_delivery.py tests, the test_claude_adapter.py test, the test_reply_enforcement.py test and the test_shim_events.py test.

| run | result | wall |
|---|---|---|
| 1 | 165 passed | 79.2 s |
| 2 | 165 passed | 79.5 s |
| 3 | 165 passed | 80.3 s |
| 4 | 165 passed | 80.4 s |
| 5 | 165 passed | 79.2 s |

**Whole comms suite, once, `-n 4`.** 6733 passed, 54 skipped, 1 failed in 449.96 s (453 s wall).
- The failure is `tests/test_mcp_launch.py::test_the_contributor_and_listener_import_light`, an import timed by the clock. It fails the same way at the start commit, run from the second checkout: `AssertionError: [113441, 22661, 17991, 18442, 12800]`. It is this sandbox's.
- An earlier full run, before the last tests were added, also failed `test_connector_tools.py::test_send_and_wait_finds_the_reply_in_the_record_past_a_full_window` under load. It passed when run alone and passed in the final run.

**The new tests at the start commit** (the seven test files copied into the second checkout; 125 failed, 405 passed, 19 errors in 743 s).
- Every failure is listed per test above.
- The 19 errors are teardowns of the gap tests: the failing test leaves its install hold waiting, so a thread outlives the teardown. That happens only when the test fails, as it does there.

**`uv run --locked moxi-dev check --only lint`** (repo root): exit 1, on deptry's `_wmi` finding in packages/moxi-dev/tests/test_kit.py only. The same exit at the start commit; known and not from this build. comms' lint passes.

**`uv run --locked moxi-dev check --static`** (repo root): exit 0 on the build commit. Every step passed: tags, refs, names, ruff, renames, release, pronouns, machine, times and reads. 378 s. An earlier run before the `keep` rows failed only its renames step.

## The scan

`timeout -s INT -k 30 600 uv run --locked moxi publishing scan --ci --rev HEAD --from 28bfe4fa1e451fe4e1a09ac9a663bc8c1e49071f .`
- Over the build commit: exit 0, no output.
- Run again after this report's commit, before the push: its exit code is in the final message.

My own read of `git diff 28bfe4fa1..HEAD` found no home path, machine name, user name, token or key. The tests use the rig's temporary homes only, and no brief tags or test numbers appear in code, tests, docs or the commit message.

## Owed by the lead

On Windows and macOS, every test file added to or changed:
- tests/test_reconnect_mail.py, test_shim_reconnect_mail.py, test_harness_base.py, test_delivery.py, test_claude_adapter.py, test_reply_enforcement.py, test_shim_events.py.

Nothing in them depends on Linux: they use the rig's daemon, fakes and gates, and no paths of their own.

In the live check:
- **The daemon stopped and started during the wait.** The message goes in once. comms.db then holds a second digest for it with no text, which is the reopened copy, and the turn's answer acks that one.
- **Started only after the answer.** The ack goes after the bind, marked `hand_in_failed`; it releases nothing.
- **The session ended during the wait.** The name's next session gets the message, as before.
- **Interrupted after the reopening.** It goes in again, but not at once: the daemon's unhandled-hand back-off (5 s from the first) runs first, then the next release point (a turn end, a ready, a look). That is the daemon's unchanged behaviour.
- **Already-running sessions.** A session started before this version is installed keeps its old adapter and repeats until launched again.

No deploy step: no config, setting, column, verb, capability or migration. Schema 9, interface 9 and the wire version are unchanged.
