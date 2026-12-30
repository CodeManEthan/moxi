# B7 build: chat-delivery-record (moxi/operator-questions, stage B7)

Built in a cloud session on branch `claude/cloud-build-opq-b7`, from the build's base
bc7b1b1857862ac5aba9492e69a305f738f0fd41. Comms alone; no other package changed. Every
run below is this sandbox's Linux (4 cores, Python 3.12, Chromium only), run as a
non-root user under tini with `timeout -s INT -k 30`.

Baseline at the base, before any edit: comms' whole suite, `-n 2`: 8912 passed, 76
skipped, 13:08.

## S1: the record of calls and receipts (ec407793a)

What it built:

- `packages/comms/src/moxi_comms/chat_activity.py`, new: the record in comms' state
  folder, `chat-activity/activity.json`, one JSON object written whole under its own lock
  (`activity.json.lock`, `moxi.files.lock` with a 2 s bound after an in-process gate,
  then `atomic_write`); nothing else is held while it is held. Each event takes the next
  sequence number and a time no earlier than the last. It holds the calls in flight
  (identity, tool, generation, start, start_seq), each identity's latest completed call
  (start, start_seq, end, seq), each identity's latest receipt, and the newest receipts
  (identity, by `answer` or `ring`, digest, ids, at, seq), at most 1000 and none past 14
  days. Ids, names and times only, never text.
- Generations: each process takes, once per record folder, the lock of
  `chat-activity/generations/<random>.lock` and holds it for its life (let go at exit);
  every call it starts carries that name. A call whose generation's lock nobody holds
  (`files.lock_held`) is read as ended when it started (marked `dead`), and the next write
  moves it to `completed` so and removes that generation's file. Only a generation no
  process holds is removed, which is what keeps it right on Windows, where a held file
  can't be removed.
- A write that fails (no file, or the lock not free in its bound) is logged and answers
  None/False; no receipt is made up later.
- `connector/__init__.py` `Comms.tool`: every call of the four tools, a refused one too,
  writes its start before the call is picked and its end once the tool has answered, for
  the identity it acts for (`_caller`: the grant's, else the name its identifier picks,
  else `[connector] identity`).
- `connector/tools.py` `Tools._settler`: a written answer that carried the messages' text
  writes their receipt; an unwritten answer and a `brief` digest (the clear's) write none.
- `connector/ringer.py` `Ringer._settle`: an accepted ring writes a receipt for the ids it
  carried in frames, with the ring's own clock; counted ids are in no digest and get none.
- `module.py` declares the store `chat-activity` (state, dir, private, retention 14d,
  lazy); `tests/test_store.py`'s pinned set of stores gains it.

Tests (new, `tests/test_question_delivery.py`):
`test_calls_and_receipts_take_increasing_numbers_and_times`,
`test_a_call_in_flight_is_live_and_identities_keep_their_own_clocks`,
`test_the_record_holds_ids_names_and_times_never_text`,
`test_receipts_are_kept_to_their_bound_and_their_age`,
`test_no_ids_no_receipt_and_a_failed_write_is_logged_and_never_made_up`,
`test_a_lock_another_process_holds_fails_the_write_in_its_bound`,
`test_a_call_whose_process_died_reads_as_ended_when_it_started_and_is_cleared` (a real
child process dies in a call),
`test_this_process_holds_its_generation_and_another_one_is_dead_once_let_go`,
`test_an_accepted_ring_that_carried_the_text_gives_a_receipt_with_its_own_time` (a ring
three hours after anything else: the receipt has the ring's time),
`test_a_ring_that_only_counted_or_wasnt_accepted_gives_none`,
`test_a_written_answer_that_carried_the_text_gives_a_receipt_and_an_unwritten_none`,
`test_a_cleared_message_gives_no_receipt`,
`test_every_tool_call_is_recorded_refused_ones_too`.

Runs: test_question_delivery + test_store, then those with test_ring, test_ring_rig,
test_connector_{tools,front,identities,mail,envelope,gate}, test_chat_address, test_api:
768 passed. Names, ruff, refs, pronouns, machine, times and starts checks on comms: pass
(names first refused `FOLDER`/`folder()`, renamed `DIR_NAME`/`activity_dir()`).

The next slice must know: `call_ended` is what S2's callback hangs on; the record is read
without its lock.

## S2: chat_activity, the callback, `to`, session_place, interface 16 (45c903d1a)

What it built:

- `api.chat_activity(ids=())` (interface 16) returns `ChatActivity`: `now`, `seq`,
  `identities` (the connector's `name_set`: its names, then the app names it can act
  for), `live`, `completed` and `latest` per identity, and `receipts` for the ids asked
  for; `ChatCall`, `ChatReceipt`, `RECEIPT_BY`. It writes nothing and asks no daemon.
- `api.session_place()` with `SESSION_INSIDE` / `SESSION_UNPLACED`: the existing
  `reserved.session_place`, made public.
- `INTERFACE = 16` in `api`, 16 added to `module.INTERFACES`, each with its line.
- `sending.py`: the asks request gains `to`, every recipient the send resolved, once each,
  in order; `asks.py` documents it.
- The optional provider callback: `asks.completed(call)` hands the active provider's
  `completed` one completed call (identity, tool, request, start, end, seq); a provider
  without it is skipped, a failure is logged. `chat_activity.call_ended` now returns the
  completed call, and `Comms.tool` hands it over in a daemon thread the answer doesn't wait
  for. comms never imports rounds.

Tests: new in test_question_delivery
`test_chat_activity_names_the_app_identities_and_the_receipts_asked_for`,
`test_session_place_is_where_the_daemon_would_place_a_send`,
`test_a_completed_call_goes_to_the_providers_callback_and_its_failure_changes_nothing`;
new in test_asks `test_the_request_names_every_recipient_the_send_resolved_once`,
`test_a_completed_call_reaches_a_provider_that_takes_it_and_no_other` (no provider, a
provider without `completed`, one that takes it, one that raises). Changed pins:
test_api `test_the_announcement_offers_interfaces_2_through_16` (was `..._15`),
`test_load_finds_comms_and_its_api` (16 loads, 17 doesn't), `test_interface_2_holds_its_names`;
test_release's interfaces pin; test_asks `test_ask_is_checked_posted_with_the_block_and_recorded`,
whose exact request now holds `to`.

Runs: test_question_delivery, test_api, test_release, test_asks, test_connector_tools,
test_connector_identities, test_scoped_api: 398 passed. Rounds' own
`tests/test_asks.py`, the other package that reads the asks seam: 63 passed. Names,
refs, pronouns, ruff: pass.

## S3: held delivery in the teller; README and CHANGELOG (ec2265f14)

What it built:

- `send_as(..., held=False)` keyword-only: `[held]` mail through the existing held send
  (`args.held`); with `steer` the send path refuses it `interrupt-with-held`.
- `tell(..., held=False, recheck=None)`: the key line holds `held: true`; each try goes
  with `held=True` (passed only for a held key, so `_send_as` stand-ins with the old
  signature still work). `tell` raises `ValueError` for held with steer.
- Before every try of a held key (the recipients' read included) the teller asks
  `reserved.session_place()`; inside a session, or unplaced, it writes nothing and the
  send stays owed for a `retry_told` from outside.
- `tell` takes the `recheck` `retry_told` already takes, so the first try is decided as
  the later ones; for a held key the recheck runs before every try, not once a pass.
- `Fresh(text)` (`teller.Fresh`, `api.Fresh`): a recheck's answer that the send is still
  owed, with the text it goes with now; the try line that first uses it keeps `text`, the
  fold and `Told.text` read the newest, and a blank one ends the send unsent ("nothing is
  left to tell"). The dry run passes `held` to comms' check.
- api docstrings, README (teller paragraph, the chat's record paragraph) and CHANGELOG.

Tests: new in `tests/test_teller_tell.py`:
`test_a_held_key_sends_held_mail_and_says_so_on_its_key_line`,
`test_held_mail_never_steers`,
`test_the_text_is_read_afresh_before_the_first_try_and_kept_with_it`,
`test_a_held_keys_recheck_runs_before_every_try`,
`test_an_empty_fresh_text_or_a_reason_sends_nothing`,
`test_held_mail_is_tried_only_from_outside_every_session[inside]` and `[unplaced]`;
new in test_question_delivery `test_send_as_held_sends_held_mail_and_refuses_to_steer_it`,
`test_tell_held_goes_through_the_held_send_with_its_text_read_afresh` (real rig daemon).
Changed pin: test_api `test_interfaces_4_and_5_are_the_teller_and_owner_route` (tell's
defaults gain `held` and `recheck`). Every other teller and send_as test stands
unchanged and passes: test_teller_{tell,record,index,dry_run,heads_up,doctor},
test_tell_operator, test_send_as, test_ring.

Runs: teller and send_as files with test_question_delivery and test_api: 246 passed.

## Whole-package runs, at the tip ec2265f14

- comms whole suite, `-n 2`: **8939 passed, 76 skipped**, 12:36 (the base: 8912 passed,
  76 skipped; the 27 more are this build's).
- comms browser tests in Chromium, `-m browser -n 2`: **135 passed**, 7:25.
- `moxi-dev check --static`: exit 0 (tags, refs, names, ruff, release, pronouns,
  machine, times, reads, starts pass). `moxi-dev check --only lint packages/comms`:
  sync pass, lint pass (deptry: no issues).
- Five repeats, `-n 2`, of the new tests that wait on a process, a lock or a thread
  (test_question_delivery whole, test_teller_tell's held ones): 27 passed each time.

No red test at any point after a fix; nothing red at the base.

## Decisions the design left open

1. **Where the record module lives** (low; forecloses nothing). The design says "a new
   connector module"; it is `moxi_comms/chat_activity.py`, beside `chat_address.py`,
   because anything under `moxi_comms/connector/` imports the connector host on import,
   and `api.chat_activity` must read the record where the host isn't installed.
2. **The record's form and bounds** (low). One JSON object rewritten whole under its lock
   with a 2 s wait, 1000 receipts and 14 days, each identity's latest receipt kept apart
   from that bound; the store is declared with retention `14d`. A put held longer than 14
   days whose receipt has aged out reads as unproved, which no release rule turns into a
   release.
3. **A receipt when the daemon's settle failed** (low). A written answer, or an accepted
   ring, writes its receipt even if `link.settle` failed: the chat has the text. The
   messages are pushed again and a later answer gives another receipt.
4. **When a call ends** (low). Its end is written when the tool returns, before the answer's
   bytes; the answer's receipt, written after, has a later sequence number. So a put
   handed over in a call's last answer has its receipt after that call's end, and is
   eligible by count only after a later call starts, as 4.2 asks.
5. **Which identity a refused call counts for** (low). The grant's identity; else the name
   the identifier picks; else `[connector] identity` (a malformed identifier). A call made
   before the provider started, which has no config, is not recorded.
6. **A dead call is a completed one** (low). Read as ended when it started, it can be the
   identity's latest completed call (`dead` set); B4 sees it as such.
7. **The callback's name and shape** (medium for B4; forecloses nothing). The provider's
   optional `completed(call)`, a dict of identity, tool, request, start, end and seq; it
   runs in a daemon thread of the connector process and only while the asks provider is
   active (`[asks] person_answers` = `require`), as the seam's other hand-offs.
8. **How a recheck gives new text** (medium for B4; additive). `Fresh(text)`, a public
   `api.Fresh`; a str still ends the send, None still tries it. Kept on the first try line
   that used it.
9. **Held keys ask the place before every try, the recipients' read included** (low), and
   a held key's recheck runs before every try. A held key told from inside a session is
   picked up by another process's `retry_told` once the teller's existing 120 s
   (`SENDING_S`) wait for a key's own writer has passed.
10. **Interface 16** carries all of it: `chat_activity`, `session_place`, `send_as`'s
    `held`, `tell`'s `held` and `recheck`, and `Fresh`.
11. **Files beyond the design's list**: `connector/__init__.py` (the one place every tool
    call, refused ones included, passes, so the calls are recorded there rather than in
    each tool) and `tests/test_store.py` (the pinned set of stores). Both edits are small
    and in one place.

No setting or switch came in with this build, so none was recorded. No deploy step: the
store is made on first use.

## The cloud session

- **The notes copy**: at `/home/user/moxi-notes`, beside the moxi checkout; 757M and
  36477 files outside `.git`. Its clone time can't be told from here (it was there at the
  first command). Read: `notes/designs/operator-questions/cloud-prompt-b7.md`,
  `brief-b7-build-1.md`, `base-b7-1.md`, `note-b7.md`, `slices-b7.txt`, `lead-notes.md`
  (grep for B7), the head of `queue-opq-b7-vb1.md` (the checker's brief, set aside), and
  in `design.md` sections 3.2, 4.2, 4.3, 7, 8 and 10, and in `design-records.md`
  #v20-files with its future build proofs, #v22, #v22-files, #v23 and #delivery-closed.
  Every file I was sent to was there; no earlier stage's build report exists in the round
  folder, and none was needed.
- **What this session could not do** that a builder on the lead's computer does:
  - the rounds commands (claim, next, check, merge-target, finish, switch): no round store;
  - the commit step's `moxi repo rules` and its Commit-Check trailer: commits carry no
    trailers and end `[skip ci]`, as the cloud prompt says;
  - Windows (mini-2) and macOS (mac-1) runs, and the moxi remote run;
  - Firefox and WebKit runs, a render set, a look at a render test's picture;
  - skills: none was here. In place of module-shaping and the commit skill I read
    CONTRIBUTING.md (names, units, sorted lists, CHANGELOG rules) and followed it: the
    new bool parameters are keyword-only, no new name needed a unit,
    lists added one entry per line, the CHANGELOG bullet at the top of Unreleased.
- **What I installed or worked around**: `/etc/uv/uv.toml` native-tls (seconds); the
  `checker` user, uv and the CA bundle copied, the checkout given to it before each run
  (the venv rebuilt its editable installs each run, seconds); tini from apt (about 30 s,
  in the background); Playwright's Chromium revision 1248 symlinked to the preinstalled
  1243 under `/home/checker/.cache/ms-playwright` (a minute; it ran). One test of mine
  first held a lock in the test's own process, which `moxi.files.lock` refuses as
  re-entrant; it now holds it in a child process.
- **Times (UTC)**: first command 07:31:22; last push at the report's commit (below, about
  08:37). Test and check runs took about 52 of those 66 minutes: the base suite 13 min,
  the tip suite 12.6 min, browser 7.4 min, static and lint about 4 min, and the slice runs
  and repeats about 4 min, the base run overlapping my reading and S1's writing.
- **My token count**, taken 08:35 UTC from this session's transcript
  (`/root/.claude/projects/-home-user/967258dd-2bd4-5bdc-8cea-bfb4d95011eb.jsonl`),
  summed once per message id: see the figures in the line below.

input_tokens 299, cache_read_input_tokens 33568702, cache_creation_input_tokens 284596, output_tokens 95416, requests 157 (taken 08:35 UTC).

## Hand-in

state: done
left: none
owed: Windows run on mini-2 of the changed test files: `uv run --locked python -m pytest packages/comms/tests/test_question_delivery.py packages/comms/tests/test_teller_tell.py packages/comms/tests/test_api.py packages/comms/tests/test_asks.py packages/comms/tests/test_release.py packages/comms/tests/test_store.py -n 2` (the dead-generation and lock tests matter most there: a held lock file and a removed one behave differently on Windows)
owed: macOS run on mac-1 of the same command
owed: comms' browser tests in Firefox and WebKit, as the lead's computer runs them (`moxi-dev check --package comms` with its browser matrix); no page file changed, so no render test was added and no render set is owed by this build
owed: the scoped check at the tip, `moxi rounds check moxi/operator-questions B7 --wait`, then the finish the lead queues

All three slices are built, each committed and pushed with its tests green: S1
ec407793a, S2 45c903d1a, S3 ec2265f14, on `claude/cloud-build-opq-b7` (the round's
branch name is chat-delivery-record). Nothing is uncommitted. B7 records and offers; it
releases nothing, refuses no message, and adds no line to a tool's answer; nothing uses
it until B4.
