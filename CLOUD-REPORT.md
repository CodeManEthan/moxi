effort: High

# Cloud report: messages sent into a terminal, the daemon's side (comms)

- Start commit: `28bfe4fa1e451fe4e1a09ac9a663bc8c1e49071f` (Merge branch 'queue-handoff-hold').
- Branch: `claude/cloud-tm-b5-comms-unseen`. Build commit: `73004f813c9d53c1bcce17afcc897e693ca4767a`. This report is the second commit.
- The rule ("every state of a handed message has something that moves it on and somebody who knows of it; no restart, reconnect or rescan ever gives a message with an open hand a queue row") was built as written. No detail of the brief had to give way to it; the places where I read the brief by the rule are marked "by the rule" below.

## What was built, file by file

All under `packages/comms/` except the one file named at the end.

| File | What changed |
|---|---|
| `src/moxi_comms/store/schema.py` | Step `V10`: table `hands` (id, message_id, name, launch, adapter, binding_id, queued_at, sent_at, told_at, told_to, ended_at, ended, ended_by, refused, withdrawn_at; `ended` in `HAND_ENDS`; `(ended_at IS NULL) = (ended IS NULL)`), index `hands_message`, and the two partial unique indexes `hands_open_message (message_id, name)` and `hands_open_launch (name, launch)` over open rows. `STEPS`, `TABLES`, `__all__` (`HAND_ENDS`, `V10`), the docstring's list of versions. |
| `src/moxi_comms/store/books.py` | The hand moves, each ONE `BEGIN IMMEDIATE` through `_write` (never `_book`): `take_hand` (queue row → open hand, keeps the first `queued_at`; None for no row or a row in a digest), `end_seen` (ends `seen`, writes one answered digest of that id with its text, and the ack's `_advance`), `put_back` / `_put_back` (ends `refused`/`never-had-it`/`sent-again`; queue row again with its first `queued_at`, or a `dropped` row when withdrawn or expired), `choose` (send-again / let-go; first choice wins, a sighting wins over both), `note_told`. Reads: `open_hand`, `open_hands`, `hand_of`, `last_hand`, `has_hand`, `hand_blocks`, `has_row`, `refused_reason`, `put_back_ids`, and outside the daemon `read_hands`, `read_refused`. Dataclasses `Hand`, `Moved`; `Withdrawn.handed`. Constants `OPEN SEEN REFUSED NEVER_HAD_IT SENT_AGAIN LET_GO PUT_BACK`, and the explain reason `UNSEEN` (`sent-not-shown`) with its sentence. Changed: `held_ids` (open hands kept by retention), `add` (no row beside any hand of the message), `hand` (no row inserted beside any hand), `withdraw` (keeps a withdrawal on an open hand; `handed` names; `messages.withdrawn_at` not set when only a hand held it). |
| `src/moxi_comms/unseen.py` (new) | The timer `Watch` (one daemon thread beside `_expiry_loop`; woken by a change, else at least once a minute; tells without the daemon's lock), the two notice texts, who is told (`told_to`), the teller call (`tell`, retrying a `trying` key as `expiry_notices.dispatch` does), the list (`listed`, `rows`), `view` (one hand as the answers carry it), and `doctor_rows`. |
| `src/moxi_comms/daemon.py` | `Binding.asks`; `CASE_UNSEEN`; the method table gains `hand_next`, `hand_report`, `unseen`; `bind` with `asks`; the hand section (`_asking`, `_hand_next`, `_hand_report`, `_unseen_choice`, `_put_back_hand`, `_push_back`, `_release_put_back`, `_payload_of`, `_expiry_of`, `_forget`, `_ever_handed`, `_handed_to`); routing, `_claim`, `_queue_add`, `sweep_expired`, `_on_register`, `_delete`, `_agents_query`, `_explain_query` read `hands`; `_boot` starts the timer, `stop` wakes it. |
| `src/moxi_comms/cli.py` | `moxi comms unseen [--json \| --send-again\|--let-go MESSAGE RECIPIENT --as NAME]` (`cmd_unseen`, `_unseen_answer`, parser); `explain` prints a `sent` field and an `unsent` reason, and with the daemon down reads `hands` (`_hand_fact`). |
| `src/moxi_comms/checks.py` | `doctor_rows` adds `unseen.doctor_rows` (an open hand whose notice reached nobody). |
| `src/moxi_comms/mcp/tools.py` | `_waiting`: an open hand reads `waiting` in the tools' history. |
| `src/moxi_comms/pagereads.py` | An open hand is a `handed`, not takeable row in the message, the counts and the address's queue (`_rows_where`, `mail_state`, `queue`, new `_open_hands`). |
| `src/moxi_comms/sending.py` | `delete` prints the `handed` line; `_delete` reads `handed` from an `ALREADY_DELIVERED` refusal's data. `DeleteResult` keeps its fields. |
| `tests/test_unseen.py` (new) | The session's side as a bare client (`Terminal`), a fake teller that keeps each key once, and the tests listed below. Shared helpers live here, not in conftest. |
| `tests/test_books.py` | The hand moves at the store, with a fault in each step; snapshot gains `hands`. |
| `tests/test_store.py` | `COLUMNS["hands"]`, the step count 10, the V9→V10 upgrade, the indexes, two `hands` rows the schema refuses. |
| `tests/test_hygiene.py` | `test_the_verbs_that_act_stay_four`: `unseen` among the choices and the store verbs, and its docstring. |
| `tests/test_explain.py` | `books.UNSEEN` and `sent-not-shown` in the pinned sets; the rendering of `sent`/`unsent`. |
| `docs/protocol.md` | "Sent into a terminal" after "Delete and expiry" (states, put back, the notices, the choice); the `asks` bind and the three methods with an example in "The daemon socket"; `hands` in "Data layout". |
| `README.md` | Two rows beside `notices`, and a paragraph on unseen messages and the choices. |
| `CHANGELOG.md` | One bullet, first under Unreleased. |

**Files outside the list, each the line needed:**
- `packages/comms/tests/test_grants.py`: one line, `user_version == 9` → `== 10`. It pins the step count of a migrated store; the full suite failed on it.
- `packages/moxi-dev/renames.tsv`: 16 `keep` rows appended at the end (as later builds append theirs). The static check's renames step read new uses of `refused`, `delivered`, `NAME` and a positional `send` as leftovers of older renames. Five more were comments that only cited a word, and I reworded those instead. Two hits came from existing lines I had changed, which had keep rows of their own; I put those lines back and added the new key on a line of its own.

## The three methods (for whoever builds the adapter)

All three are JSON-RPC requests on the daemon socket. `hand_next` and `hand_report` work only on the connection that holds a binding made with `asks: true`; from any other connection they are refused `invalid-params` (or `not-bound`). `unseen` is open to any client.

**bind** with `asks: true` (it needs `claim`, and an `agent-N` can't ask) is answered with `"asks": true` added to the usual answer.

**`hand_next`** params: `can` (bool, required), `code` (str|null), `reason` (str|null), `message_id` (digits|null: the lowest id this binding was pushed). Answers:
- `{"do": "look", "hand", "message_id", "recipient", "state": "open", "adapter", "queued_at", "sent_at", "told_at", "ended_at", "ended_by", "refused", "withdrawn_at"}` when this launch has an open hand, whatever else was asked;
- `{"do": "nothing"}` when the tool can't, or no id was named (nothing written);
- `{"do": "drop", "message_id", "reason"}`, where `reason` is `not-handed`, `in-digest`, `withdrawn`, `expired` or `no-row`;
- `{"do": "go", "hand", "message_id", "payload"}`, sent only after the store has the hand; the payload carries `"sent_again": true` when the message's last hand ended `sent-again`.

```
-> {"jsonrpc":"2.0","id":7,"method":"hand_next","params":{"can":true,"message_id":"4611"}}
<- {"jsonrpc":"2.0","id":7,"result":{"do":"go","hand":12,"message_id":"4611","payload":{"message_id":"4611","text":"…", …}}}
```

**`hand_report`** params: `hand` (int), `state` (`shown` | `refused` | `never-had-it` | `not-yet`), `reason` (str, the tool's, for a refusal), `text` (str, as put in; capped at 64 kB like `injected`). Answer: the hand's `view` (the keys above, without `do`) plus `moved` (bool) and `dropped` (null | `withdrawn` | `expired`). A report from another launch is refused `invalid-params`; a report on an ended hand, or `not-yet`, moves nothing and answers the hand as it stands.

```
-> {"jsonrpc":"2.0","id":8,"method":"hand_report","params":{"hand":12,"state":"shown","text":"…"}}
<- {"jsonrpc":"2.0","id":8,"result":{"hand":12,"message_id":"4611","recipient":"helper","state":"seen","adapter":"grok","queued_at":"…","sent_at":"…","told_at":null,"ended_at":"…","ended_by":"helper","refused":null,"withdrawn_at":null,"moved":true,"dropped":null}}
```

**`unseen`** (the choice) params: `message_id`, `recipient` (qualified), `choice` (`sent-again` | `let-go`), `by` (a note of who chose). Answer: `{message_id, recipient, hand, state, ended_at, ended_by, chosen, dropped}`. `chosen` is false when an earlier choice or a sighting stands. A message never sent into that recipient's terminal is refused `unknown-message`.

```
-> {"jsonrpc":"2.0","id":3,"method":"unseen","params":{"message_id":"4611","recipient":"helper","choice":"let-go","by":"lead"}}
<- {"jsonrpc":"2.0","id":3,"result":{"message_id":"4611","recipient":"helper","hand":12,"state":"let-go","ended_at":"…","ended_by":"lead","chosen":true,"dropped":null}}
```

Also changed on the wire, additively:
- `remove` answers `handed`. With nothing else withdrawn it is refused `already-delivered`, with `handed` in the error's data.
- `agents` gives each binding `asks`, and for one that asks, `unsent_reason`.
- `explain` gives `delivery.hand` (a `view` plus `launch_bound`) and `delivery.unsent_reason`.

## Readings A–O, as decisions

Each row gives the reading's weight and whether it forecloses anything.

| | Decision (what I found) | Weight | Forecloses |
|---|---|---|---|
| A | As read: `bind` with `asks: true` is answered `asks: true`, needs `claim`, and is refused `INVALID_PARAMS` without one or for an `agent-N`. `hand_next`/`hand_report` on the binding's own connection, refused `INVALID_PARAMS` from a binding without `asks`. The choice is the any-client method `unseen`. All three are in protocol.md. One addition: `explain`'s new facts sit inside `delivery`, not at the top level, because `test_wire.py` (not mine) pins explain's top-level keys. | minor | nothing; a later interface can lift them up |
| B | Only `code == "turn-runs"` changes behaviour (it keeps the unsent notice back for a minute after the answer). Any other code is just kept. A `can: true` records the question's time and clears no reason; a `can: false` with a reason replaces the kept reason. | minor | nothing |
| C | A report is taken only from the hand's launch: the same claim key and recipient. Any other report is refused `INVALID_PARAMS` and changes nothing. | minor | nothing |
| D | An id this binding wasn't pushed → `drop not-handed`; the daemon pushes it at release. An id in a digest → `drop in-digest`. An id with no row → `drop` with its dropped reason, or `no-row`. A higher id than the lowest pushed one is given out as asked. | minor | nothing |
| E | Two partial unique indexes over open rows: `(message_id, name)` and `(name, launch)`. | minor | one open hand per launch, as designed |
| F | A put-back message goes into the window even when it is full (`_claim(front=True)`), so it is never stuck behind higher ids in the overflow. | minor | nothing |
| G | The minute's wait for a question counts from when the timer first saw the notice due (`first_due`, by the daemon's clock), so a message that goes in at the next question is never told. | minor | nothing |
| H | The connector is `[connector] identity`. It counts only when that name is bound, or is a standing name in comms.db. The operator as sender counts as one who can't get mail. | minor | nothing |
| I | One teller key covers sender and connector. A name is never told twice, and never told of mail to itself. A `trying` key is retried with `retry_told`. | minor | nothing |
| J | `Watch.run` is one thread beside `_expiry_loop`. It waits on its own condition, woken by any hand or question, and otherwise wakes at least once a minute (`TICK_S`). With no asking binding and no open hand a pass reads one indexed query and returns. It never holds `_lock` while it tells. | minor | nothing |
| K | `remove` on an open hand alone: refused `ALREADY_DELIVERED`, with `handed` in the data and a text that says it was sent, hasn't shown, and is dropped if it comes back. With others withdrawn the answer has `handed`, and an open hand is never in `delivered`. `messages.withdrawn_at` is not set when only a hand keeps the withdrawal. `DeleteResult` is unchanged; sending.py prints the `handed` line from the answer. | minor | nothing |
| L | The tool's name comes from the adapter kind kept in the row (`hands.adapter`), shown through `kinds`. "Waits behind it" counts the recipient's queue rows, and is left out at 0 and when the launch isn't bound. One message is written in the singular. | minor | nothing |
| M | `--as` is only a note (`ended_by`), as `notices --resolve --as` takes it. `--json` prints `{"unseen": [...]}` and works with the daemon down. | minor | nothing |
| N | The payload's mark is `sent_again: true`. The frame line's words are not written here: they belong to the adapters' shared code. | minor | the frame words remain to be built in adapters |
| O | A let-go, and an open hand alone, move no cursor; `seen` advances it as an ack. | minor | nothing |

Other decisions:
- **Routing skips any `hands` row, open or ended.** `_route_recipients` checks `_ever_handed` (`books.has_hand`) first, before the gone/expiry check. `_queue_add` and `_claim` check `hand_blocks` (any hand and no queue row in the store) under the daemon's lock.
- **`sweep_expired` leaves an open hand's message alone.** Its expiry is decided when it is put back; a seen message has its digest.
- **The unsent notice checks for a held send by line zero** (`[held]`, or a `cold-at` covering the recipient) and the message not yet put back (`books.put_back_ids`).
- **The daemon's own holds** (launcher's stuck mark, a cold cache) name the reason only for a row the binding wasn't pushed.

## The callers of `books.add` and `books.hand` at the start commit

There are three call sites, all in `daemon.py`.

1. **`_queue_unbound` → `books.add`** (start commit line 3214). It re-queues only ids in the ending binding's `delivered` that weren't handled. A hand takes its id out of `delivered`, `window`, `overflow` and `self.queue` in the same step, under `_lock`. So no sent id is in that list. `books.add` itself now returns False and writes nothing when the name has no row and any hand of the message exists. Its only caller is `_deregister`.
2. **`_claim` → `books.hand`** (line 3243). `_claim` first checks `_handed_to` (a hand and no row, read from the store) under `_lock` and answers `had`. `books.hand`'s INSERT has `WHERE NOT EXISTS (hands …)`, so even a race can't make a row. The callers are `_route_recipients` (also guarded by `_ever_handed` before it gets here) and `_release`, whose list may predate the hand (covered by the lock check and the store guard). `_push_back` calls it with `front=True` only after a put-back, when the row exists again.
3. **`_queue_add` → `books.add`** (line 3467). It returns when `_handed_to` is true. Its callers:
   - `_route_recipients` (five sites, all after the `_ever_handed` skip);
   - `_claim`'s failed-write path (the hand check came first);
   - `_push` (a send that failed goes back to the queue: the message was only pushed, not put in, so it has no hand; if it had one, the guard returns).

`books.fence` and `books.release` don't touch `hands`. `_load_queue` reads queue rows only.

## Tests and what each proves

`tests/test_unseen.py` (each test passes in every run below):

| Test | Proves |
|---|---|
| test_a_bind_that_asks_is_answered_asks_and_names_its_claim | `asks` echoed; refused without a claim and for an `agent-N` |
| test_a_binding_without_asks_is_refused_the_adapter_methods | the two adapter methods need `asks` |
| test_while_the_tool_cannot_take_a_text_nothing_is_written | `can:false` writes nothing to the store |
| test_go_moves_the_message_to_an_open_hand_and_a_repeat_brings_the_same_hand | GO moves queue→hand; a repeat answers `look` with the same hand |
| test_a_hand_next_right_after_a_bind_brings_the_open_hand_back | no-id question after a bind gives the open hand |
| test_an_id_with_no_row_is_dropped_and_the_next_one_goes | DROP for an id without a row, then the next goes |
| test_an_id_this_binding_was_not_pushed_or_in_a_digest_is_dropped | reading D |
| test_a_failed_write_answers_an_error_and_changes_nothing | GO only after the store has the row; a failed write changes neither store nor memory |
| test_shown_ends_the_hand_seen_with_its_digest_and_the_ack | seen writes one answered digest, advances the cursor, raises handled/injected |
| test_a_report_counts_only_from_the_launch_of_its_hand | reading C |
| test_not_yet_changes_nothing | `not-yet` moves nothing |
| test_an_open_hand_outlives_an_unbind_a_restart_and_a_new_launch | the hand outlives an unbind, a daemon start and a new launch; its own launch gets nothing else; the new launch gets the rest |
| test_a_turn_end_while_a_hand_is_open_neither_queues_nor_pushes_it [turn, answered, hand_in_failed, look, relook, ready] | each event, with other mail waiting: no queue row, no push for the sent message; the other mail released where that event releases |
| test_after_let_go_the_next_goes_and_after_send_again_the_same_with_its_mark [none, daemon, client, both] | the choices with a connected client and over each restart |
| test_a_sighting_before_a_choice_wins_and_the_first_choice_wins | sighting > choice; first choice wins; the CLI's texts |
| test_with_the_daemon_down_a_choice_changes_nothing_and_exits_75 | exit 75, store unchanged, `--json` list still works |
| test_a_choice_for_a_message_never_sent_is_refused | `unknown-message`, exit REFUSED |
| test_the_list_says_none_and_shows_each_open_hand | the list, empty and with a hand |
| test_refused_then_able_goes_again_at_once_to_an_idle_session | refused → pushed again at once, no turn between |
| test_a_hand_written_before_its_answer_was_lost_comes_back_and_goes_again | daemon killed after the row: the next question gives `look`; `never-had-it` sends it again at once |
| test_a_put_back_held_message_goes_at_the_next_bind_whatever_holds_it [bind, restart, cold] | a put-back `[held]` message goes at the next bind, also over a restart and on a cache read that doesn't pass |
| test_a_put_back_message_takes_its_place_in_a_full_window | reading F |
| test_routing_again_below_the_mark_leaves_a_sent_message_alone [open, seen, let-go] | mark held by `block`, then daemon restart, a live rescan and two threads; also once expired: nothing queued, pushed or dropped |
| test_a_kill_before_the_routed_mark_rises_routes_nothing_again | the mark not written before a kill |
| test_queue_add_and_claim_look_again_under_the_lock | a release list made before the hand doesn't queue or push it |
| test_an_open_hand_is_told_once_to_sender_and_connector_with_the_count | once, to both, with the count; not again after a restart |
| test_two_senders_messages_go_one_hand_after_the_other_each_told_to_its_sender | one hand per message, one sender per notice |
| test_a_crash_between_telling_and_noting_tells_once | the teller's key holds over a crash before `told_at` |
| test_nothing_is_told_in_the_first_minute_after_a_start_or_a_bind | the quiet minute |
| test_each_notice_reaches_who_it_should [module, ended-agent, notice, no-connector, nobody, recipient-is-owner, recipient-is-connector, recipient-is-sender] | who is told, per part 5 |
| test_with_nobody_to_tell_moxi_doctor_has_a_row | the doctor row |
| test_has_ended_is_said_only_when_the_claim_is_proved_ended | "has ended" only with `claim_ended`; otherwise "isn't connected" |
| test_after_a_jump_of_hours_the_first_look_comes_before_the_notice | the look before the notice after a clock jump |
| test_a_lasting_reason_gives_one_unsent_notice_over_many_tries_and_a_restart | one unsent notice, timed from the first `queued_at`, over many tries and a restart |
| test_a_turn_that_runs_keeps_the_unsent_notice_back | `turn-runs` holds it a minute |
| test_a_message_that_goes_in_at_the_next_question_is_not_told | reading G |
| test_the_tools_reason_is_in_the_notice_explain_and_agents_until_it_was_seen | the refusal reason over a GO and a restart, gone once seen |
| test_behind_a_told_hand_only_the_sender_is_told | mail behind a told hand: its sender alone, after the hand's notice |
| test_a_session_that_asks_and_never_asks_is_told_not_asked | "its session hasn't asked for it" |
| test_mail_the_daemon_holds_for_a_cold_cache_is_told_with_that_reason | the daemon's own hold named |
| test_a_held_send_is_not_told_until_it_was_put_back | a held send isn't told |
| test_a_binding_without_asks_is_never_told_and_nothing_of_it_changes | no change for harnesses that don't ask |
| test_remove_on_an_open_hand_says_sent_and_keeps_the_withdrawal | `remove` refusal/answer and the kept withdrawal; put back → dropped |
| test_a_withdrawn_message_that_is_seen_reads_as_seen | a seen withdrawn message reads as seen |
| test_the_history_and_the_page_read_an_open_hand_as_waiting_and_handed | tools' history `waiting`; page `handed`, not takeable, in counts and queue (local backend) |
| test_explain_names_an_open_hand_wherever_the_cursor_stands | explain with the cursor past it and with the daemon down |
| test_an_expired_message_is_not_sent_again | expired at send-again → dropped, with the expiry obligation |
| test_retention_keeps_a_message_with_an_open_hand | `held_ids` keeps it |

`tests/test_books.py` (new):
- test_a_hand_takes_the_row_and_keeps_its_first_queued_at
- test_a_hand_takes_no_row_in_a_digest_and_none_that_is_gone
- test_a_fault_in_any_step_of_a_hand_move_leaves_it_where_it_was: 13 cases, a fault put into each statement of take, seen, put back, send again and let go. The message ends in exactly one of queue/hand, as before.
- test_seen_writes_one_answered_digest_and_takes_the_ack
- test_let_go_and_an_open_hand_move_no_cursor
- test_the_first_choice_wins_and_a_sighting_wins_over_both
- test_no_row_is_made_again_beside_any_hand_of_the_message (`add` and `hand`)
- test_a_withdrawal_kept_on_a_hand_drops_it_when_put_back_and_not_when_seen
- test_the_fence_and_a_release_leave_hands_as_they_are
- test_retention_holds_a_message_with_an_open_hand
- test_a_refusal_reason_lasts_until_a_hand_of_the_message_is_seen
- test_told_is_noted_once

`tests/test_store.py` (new):
- test_a_version_nine_store_gains_an_empty_hands_table_and_keeps_its_rows: waiting, handed and in-digest rows plus a digest, all unchanged.
- test_a_name_holds_one_open_hand_of_a_message_and_one_per_launch.
- Two `hands` rows in the schema-refuses parametrize.

`tests/test_explain.py` (new): test_the_verb_says_when_a_message_was_sent_into_a_terminal_and_why_mail_waits.

**How I made sure they can fail.**
- The pinned-set tests (store, hygiene, explain, grants) failed before their sets were updated.
- The store tests ran against the code before each guard existed.
- For the daemon and timer tests I broke one guard at a time with a script outside the repo (it edits one source line, runs the named tests, puts the line back) and saw the tests fail. Each line below gives the result after the break:

  - routing's `_ever_handed` skip: 3 failed;
  - `_queue_add`'s hand check: 1 failed;
  - the put-back release at bind: 3 failed;
  - GO written through a swallowed error: 1 failed;
  - no quiet minute: 1 failed;
  - `take_hand` not deleting the row: 16 failed;
  - put back ignoring a withdrawal: 4 failed;
  - `add` beside a hand: 1 failed;
  - GO leaving `self.queue`: 1 failed;
  - `turn-runs` ignored: 1 failed;
  - a held send told: 1 failed;
  - the connector told about mail to itself: 1 failed;
  - one teller key for every hand: 1 failed;
  - the daemon's cold reason unnamed: 1 failed;
  - `doctor_rows` not tolerating an unmoved store: 1 failed.

  One break went uncaught at first: the final "never the recipient" filter in `told_to`. I added the `recipient-is-sender` case, and it then failed (1 failed).
- The timing tests use the rig's `FakeClock` and run the timer by hand (`Watch.check`). Order is held with `wait_until` on store or daemon state the test owns; there are no sleeps.

## Runs

**Five times under `-n 2`, after the last test change:**

`tests/test_unseen.py` (67 tests: sockets, a real daemon in the rig, threads, the fake clock):

```
run 1: 67 passed in 10.67s (wall 11s)
run 2: 67 passed in 10.56s (wall 11s)
run 3: 67 passed in 17.80s (wall 19s)
run 4: 67 passed in 10.86s (wall 11s)
run 5: 67 passed in 10.88s (wall 11s)
```

`tests/test_books.py tests/test_store.py tests/test_explain.py tests/test_grants.py` (the changed store, explain and grants tests; none waits on time, but they were run all the same):

```
run 1: 164 passed in 5.00s (wall 5s)
run 2: 164 passed in 4.71s (wall 6s)
run 3: 164 passed in 4.79s (wall 5s)
run 4: 164 passed in 5.01s (wall 6s)
run 5: 164 passed in 5.20s (wall 6s)
```

An earlier round of `test_unseen.py`, before the `recipient-is-sender` case was added, gave 66 passed in each of five runs.

**The whole comms suite** (`timeout -s INT -k 30 1500 uv run --locked pytest -q -n 4`, default options, in `packages/comms`, umask 022, as an ordinary user):

```
1 failed, 6698 passed, 54 skipped in 344.36s (0:05:44)   wall 347 s
FAILED tests/test_mcp_launch.py::test_the_contributor_and_listener_import_light
```

The one failure is the sandbox's: an import timed by the clock, min 12.4 ms against a 10 ms bound. The same test fails at the start commit (below). `slow` and `browser` tests were not run, as the brief allows. This run was on the final tree: every source and test file as committed.

An earlier full run, before three fixes, gave 3 failed, 6693 passed, 54 skipped in 356.69 s:
- `test_grants.py::test_a_version_six_store_gains_the_grant_tables_at_its_next_open` was mine: it pins step 9. Fixed by one line (see "Files outside the list").
- `test_upgrade_0_2.py::test_the_replay_keys_draw_one_doctor_row_once_the_files_have_moved` was mine: `unseen.doctor_rows` raised `Unmoved` while comms 0.2's files waited. Fixed: it reads a refused store as no rows, since the store's own doctor rows say why.
- `test_mcp_launch.py::test_the_contributor_and_listener_import_light` is the sandbox's: an import measured by the clock (min 11.6 ms against a 10 ms bound). It fails the same way at the start commit, run from a second checkout (`git worktree` at 28bfe4fa1e45): min 12.2 ms, 1 failed.

**Static checks, from the repo root:**
- `uv run --locked moxi-dev check --static`: exit 0, after the renames rows. Every step passes (tags, refs, names, ruff, renames, release, pronouns, machine, times, reads).
- `uv run --locked moxi-dev check --only lint`: exit 1, on one finding only: deptry's `_wmi` in `packages/moxi-dev/tests/test_kit.py:868`, which the brief lists as known and not mine. Every other lint step passes.

Both were run again on the final tree: `--static` exit 0 (293 s). `--only lint`: exit 1 on the same single finding, deptry's `_wmi` in `packages/moxi-dev/tests/test_kit.py:868` (known, not mine); every other step passes, the import contracts included (3 kept, 0 broken).

## The scan

`timeout -s INT -k 30 600 uv run --locked moxi publishing scan --ci --rev HEAD --from 28bfe4fa1e451fe4e1a09ac9a663bc8c1e49071f .` from the repo root:

- **Exit code: 0.** The scan prints nothing on a clean read; its only output was uv's build lines for the workspace packages.
- It was run with both commits in place, once before this section was written and once more on the final HEAD after it, and gave exit 0 both times.
- My own read of `git diff 28bfe4fa1e45..HEAD` found no home path, machine name, user name, token or key:
  - a grep for home and system paths, e-mail addresses, key and token prefixes, private-key headers, IP addresses and session links matched nothing new;
  - the only `token` in the diff is the bind answer's existing field.
- Neither commit message carries a session line or link.

## Case table (part 8 → the test that plays it)

| # | Played by |
|---|---|
| 1 | test_go_moves_the_message_to_an_open_hand_and_a_repeat_brings_the_same_hand; test_shown_ends_the_hand_seen_with_its_digest_and_the_ack |
| 2 | test_while_the_tool_cannot_take_a_text_nothing_is_written; test_a_turn_that_runs_keeps_the_unsent_notice_back (the words at the send are a later stage) |
| 3 | test_an_open_hand_is_told_once_to_sender_and_connector_with_the_count (open 5 minutes: told); test_a_sighting_before_a_choice_wins_and_the_first_choice_wins (then seen) |
| 4 | test_refused_then_able_goes_again_at_once_to_an_idle_session; test_the_tools_reason_is_in_the_notice_explain_and_agents_until_it_was_seen |
| 5 | test_a_lasting_reason_gives_one_unsent_notice_over_many_tries_and_a_restart |
| 6 | test_an_open_hand_is_told_once_to_sender_and_connector_with_the_count; test_after_let_go_the_next_goes_and_after_send_again_the_same_with_its_mark |
| 9 | test_after_let_go_the_next_goes_and_after_send_again_the_same_with_its_mark [daemon, both]: the message waits in Q over the restart, is pushed to the new binding and goes at its question; test_a_lasting_reason_gives_one_unsent_notice_over_many_tries_and_a_restart (Q over a restart) |
| 10 | test_a_hand_written_before_its_answer_was_lost_comes_back_and_goes_again |
| 11 | test_an_open_hand_outlives_an_unbind_a_restart_and_a_new_launch; test_explain_names_an_open_hand_wherever_the_cursor_stands (restart with H open) |
| 14 | test_has_ended_is_said_only_when_the_claim_is_proved_ended |
| 15 | test_has_ended_is_said_only_when_the_claim_is_proved_ended ("isn't connected"); for Q, test_a_binding_without_asks_is_never_told_and_nothing_of_it_changes and the existing `agents --seats` tests |
| 16 | test_an_open_hand_outlives_an_unbind_a_restart_and_a_new_launch |
| 17 | test_after_let_go_the_next_goes_and_after_send_again_the_same_with_its_mark [none] |
| 18 | the same test, let-go half [none] |
| 19 | the same test [daemon, client, both] |
| 20 | test_with_the_daemon_down_a_choice_changes_nothing_and_exits_75 |
| 21 | test_a_sighting_before_a_choice_wins_and_the_first_choice_wins |
| 22 | test_the_first_choice_wins_and_a_sighting_wins_over_both (books: a sighting after a choice leaves the choice); a real tool showing a text late is not playable here |
| 23 | test_two_senders_messages_go_one_hand_after_the_other_each_told_to_its_sender |
| 24 | test_a_turn_end_while_a_hand_is_open_neither_queues_nor_pushes_it [hand_in_failed and the others]; seen by `shown` only |
| 26 | test_each_notice_reaches_who_it_should; test_with_nobody_to_tell_moxi_doctor_has_a_row |
| 27 | test_with_the_daemon_down_a_choice_changes_nothing_and_exits_75; test_nothing_is_told_in_the_first_minute_after_a_start_or_a_bind. "Whoever sends is told the daemon is down" is today's send path, unchanged |
| 28 | test_routing_again_below_the_mark_leaves_a_sent_message_alone; test_a_kill_before_the_routed_mark_rises_routes_nothing_again |
| 29 | test_behind_a_told_hand_only_the_sender_is_told |
| 30 | test_an_open_hand_is_told_once_to_sender_and_connector_with_the_count (H, no report); test_a_session_that_asks_and_never_asks_is_told_not_asked (Q) |
| 31 | test_mail_the_daemon_holds_for_a_cold_cache_is_told_with_that_reason (cold cache). The stuck mark takes the same path through launcher's mark; launcher's side is not played here |
| 32 | test_a_held_send_is_not_told_until_it_was_put_back |
| 33 | not played as a new test: the session ending with mail unsent is today's behaviour (rows wait for the next session, `agents` counts them). test_an_open_hand_outlives_…_new_launch shows the new launch getting the rest |
| 34 | test_remove_on_an_open_hand_says_sent_and_keeps_the_withdrawal; test_a_withdrawal_kept_on_a_hand_drops_it_when_put_back_and_not_when_seen |
| 35 | test_after_a_jump_of_hours_the_first_look_comes_before_the_notice |

## Every existing function changed

- **checks.py**: `doctor_rows`.
- **cli.py**: `cmd_explain`, `_render_facts`, `build_parser`.
- **daemon.py**:
  - the `Binding` dataclass (field `asks`);
  - `Daemon`: `__init__`, `_boot`, `stop`, `_register`, `_delete`, `_agents_query`, `_explain_query`, `_route_recipients`, `_claim`, `sweep_expired`, `_queue_add`, `_on_register`.
- **mcp/tools.py**: `_waiting`.
- **pagereads.py**: `_rows_where`, `mail_state` (and its inner `read`), `queue` (and its inner `read`).
- **sending.py**: `delete`, `_delete`.
- **store/books.py**: `Books.held_ids`, `Books.add`, `Books.hand`, `Books.withdraw`.
- **Tests**:
  - test_books `snapshot`;
  - test_explain: `test_every_named_reason_has_a_sentence`, `test_the_four_cases_each_have_a_sentence`;
  - test_hygiene: `test_the_verbs_that_act_stay_four`;
  - test_store: the six step-count tests (new store, v1, v2, v3, v7, v8 upgrades);
  - test_grants: `test_a_version_six_store_gains_the_grant_tables_at_its_next_open` (one line).

## States nothing moves on, or nobody knows of

None found that the build leaves without a mover and a knower. The nearest cases:
- **An open hand whose launch never comes back.** Only a choice moves it. The sender and the connector (or the queue owner) are told once. With nobody to tell, `moxi doctor` has a row and the daemon logs a warning. This is by design.
- **Unsent mail with nobody to tell.** It is logged, and recorded for `moxi doctor` (`moxi.doctor.record`, key `unsent-told-nobody`, cleared when none is left); the mail itself moves when the terminal can take it.
- **A tell the teller keeps as `trying`.** It is retried on each pass, as expiry notices are.

## Owed by the lead

- On **Windows and macOS**, every test file added to or changed:
  - `packages/comms/tests/test_unseen.py`
  - `tests/test_books.py`
  - `tests/test_store.py`
  - `tests/test_hygiene.py`
  - `tests/test_explain.py`
  - `tests/test_grants.py`

  Nothing in them depends on Linux: they use the rig's socket path helpers, `FakeClock`, the fake teller and store reads.
- **The store step as a deploy step.** Step 10 only adds the `hands` table and its three indexes; no existing row changes. The new comms's first writer migrates (`open_write`: the daemon's start, or a CLI or listener write).
  - A running older daemon keeps its open connection and works on: the added table is invisible to it, and no adapter asks yet.
  - An older daemon or client that opens the store afresh after the move gets `StoreTooNew` from `open_write`. Its readers with `check_step` get `StepMismatch` (REFUSED). So an older daemon won't start until it is updated.
  - Deploy: update the install, then restart the daemon (`moxi services restart comms/daemon`).
  - Nothing in config or settings changes.

## For the lead before the local checks

- The adapter's side (`moxi comms terminal`, the frame line's "sent again" words) and the send-time words are not built here, as the brief says.
- `explain`'s new facts are under `delivery`, because test_wire pins the top-level keys.
- `renames.tsv` has 16 appended `keep` rows. Other open builds that change the same lines may need to carry them.
