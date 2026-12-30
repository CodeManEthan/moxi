# Fix pass (oc2-b1-f1)

Branch `claude/cloud-build-oc2-b1-build-2-oc2-b1-build-3-oc2-b1-f1`, started at
`eaba3532f` (the first builder's B1 tip, the files of `622b205278`). Slice 1 of the
repair, job oc2-b1-f1-fix: the stand-in first, then the delivery part, L26, L29, L30, L31,
L32, L33, L34, L35, L37, L38 and L40, as the lead's terms (the seven points and
"B1's repair") have them. Slice 2 (L36, L39, L41, L42, L27 and the three suspected
points) is left alone. Package turns alone.

**The merge:** none. The brief says no merge of main, and this session fetched nothing
but the start branch.

**The commits:** `298b5bc3e` "turns: read every answer when OpenCode 2's inbox is swept and
reconciled", one commit for the slice, since its points share the rewritten functions
(`_sweep`, `_reconcile_2`, `_post_once`) and none stands alone; and `711a3d08f` "turns:
post again a never-taken OpenCode 2 delivery once its session is idle", a gap in my own
new reconcile found on reading it again while the suite ran: a delivery shown in neither
place while the session runs was left out for good; now the reconcile stays wanted and
posts it once the session is idle. It has no test of its own (it is new code's, not a
finding's); the five repeats below ran with it. **New tip: `711a3d08f`.**

## The stand-in (first, as the order of work asks)

`tests/fake_opencode_2.py` and its cut description `tests/opencode_2_openapi.json`:
- A page after the first is asked for by its `cursor` alone. The cursor is opaque
  (base64 of the order and the start, with characters a URL must quote) and holds the
  order. A cursor together with `order` answers 400 `InvalidCursorError`, in 2.7.0's
  shape. Like the live 2.7.0 (L31's note), any page that isn't empty gives a `next`, so
  a short session also reads an empty second page.
- A post under an id that another session, or another kind of item, holds answers 409
  `ConflictError`.
- `GET /api/shell` lists the running shells of `location[directory]`, the server's own
  folder when none is named; exited shells are left out, as 2.7.0 does.
- `fault(route, *kinds)`: a route's next requests answer 500, 409 or 429 with nothing
  done; or are done and answered 500 (`take-500`); or are done and never answered
  (`lose`, the connection closes); or wait for `let_go` (`hold`); `pass` is no fault.
- The cut gains the 400 of the messages route and the 409 of the prompt route, with
  `InvalidCursorErrorEncoded` and `ConflictErrorEncoded` taken from 2.7.0's description
  (86 schemas). Every answer the new faults give in 2.7.0's shapes is held against it by
  the fixture's `off_description() == []`.

## Each finding

All in `packages/turns/src/moxi_turns/opencode.py` unless named. "Red at the base" means
the test was run with the fix's source taken out (the stand-in and tests kept): `git stash`
of `packages/turns/src`, one run of `test_opencode_host_2.py`, `test_opencode_2_shapes.py`
and `test_opencode_wire.py` gave 24 failed, 114 passed.

- **L26** (the repost's answer). `_repost` reads its answer: only a 2xx spends the one
  repost (`_Post.spent`); a non-2xx, a lost server or no answer counts a try
  (`_Post.tries`), sets `uncertain` and asks for a reconcile, which raises after it so
  the supervisor's delay comes before the next try. At `REPOSTS` (3) tries without a
  2xx the item is deleted and the delivery reads `Lost` with the server's last answer.
  A 4xx the first post treats as fatal (not 404, 409 or 429) is fatal here too. The
  reconcile's repost is the same function. `_reposted` is gone.
  Tests: `test_a_repost_that_fails_is_tried_again_under_its_id_and_runs_once[409]` and
  `[500]` red at the base; `[lose]` already right there (the item went in and ran);
  `test_a_server_lost_between_the_delete_and_the_repost_runs_the_mail_once` red.
- **L29** (the delete's answer). `_delete_2`: gone only on a 2xx or a 404; anything else
  or no answer leaves the item counted as there, tells nothing, posts nothing, and asks
  for a reconcile. An item the host gave up and couldn't delete goes on `_given_up`
  (point 5), with its session; `_clean_given_up` deletes it at each sweep and reconcile,
  the old session after `/new` included. While one may wait in the hosted session's
  inbox, `_post_once` posts nothing there (`_blocked_locked`). After `REPOSTS` failed
  deletes, a delivery of the old session reads `Lost` "moved: it could not be taken out
  of the old session's inbox (...) and may still run there"; one of the hosted session
  (an expiry) is dropped with a log line saying it may still run. `on_expired` and
  `_let_go` both give up through `_give_up`, so `/new` tells `Lost` only once the item's
  end is shown. Tests, all red at the base:
  `test_a_delete_that_fails_once_leaves_the_item_and_the_next_reconcile_posts_it`,
  `test_a_delete_that_always_fails_tells_nothing_and_the_mail_runs_with_the_next_prompt`,
  `test_an_expiry_whose_delete_fails_holds_new_posts_until_the_item_is_out`,
  `test_new_with_a_failing_sweep_tells_lost_once_the_item_is_out`,
  `test_new_with_the_bound_of_deletes_spent_says_the_mail_may_still_run`.
- **L30** ("couldn't look" read as "no"). `_in_messages` is gone; `_found_2` answers
  True, False, or None when it can't be shown, and None tells nothing and leaves the
  item to the next reconcile (`_Post.ending`). Lost is told only when the inbox was read
  without the id and the messages were read far enough without it (point 4). Tests:
  `test_mail_delivered_unseen_is_not_told_lost_while_the_messages_cant_be_read` red at
  the base (it said "taken out of the old session's inbox" for mail that had run);
  `test_messages_unreadable_after_the_last_delete_wait_and_then_read_lost_once` red.
- **L31** (F1, cursor with order). `Wire2.messages` (`opencode_wire.py`) asks a later page
  by its cursor alone, quoted with `urllib.parse.quote(..., safe="")`. Tests:
  `test_a_later_page_of_messages_carries_its_cursor_alone_quoted`
  (`test_opencode_wire.py`), `test_a_second_page_of_messages_is_asked_for_by_its_cursor_alone`
  and `test_a_long_session_whose_server_is_lost_with_mail_in_the_inbox_answers_it_once`,
  all red at the base. The existing
  `test_a_post_the_lost_server_never_delivered_is_posted_again_and_answered_once` is red
  at the base too under the new stand-in: with 2.7.0's `next` on every full page, the
  base asked page 2 with `order` and ended the session.
- **L32** (F2, a failed read counted as an answer). `_messages_2` raises `_SessionGone`
  only for a 404 on the first page and `OpenCodeOffline` for any other failed read, which
  the supervisor tries again. "Not in the messages" is shown only when the reading found
  every wanted id, reached a message older than the post (`_Post.at`, taken before its
  first post), or reached the session's first message; `MESSAGE_PAGES` pages short of that
  shows nothing. Test: `test_one_failed_read_of_the_messages_at_a_reconcile_doesnt_end_the_session`
  red at the base.
- **L33** (F3, an old reading over the stream). `_reconcile_2` takes the session id, the
  open turn and `_said` (a count of the stream's facts about the hosted session, and of
  new sessions and forks) before its reads, and applies what can age only when all three
  are unchanged under the lock; else it reads again, up to `RECONCILE_READS` (3). Past
  that the stream's word stands for busy and the open turn, and only an id found in the
  messages is taken (delivered; a held post that went in). `_connect_stream` numbers its
  stream, and `_from_stream` drops an event of a replaced one. Tests:
  `test_a_reading_overtaken_by_an_executions_end_leaves_the_session_idle` and
  `test_a_reading_overtaken_by_a_turns_start_leaves_that_turn_open`, both red at the base,
  both on the stand-in's held messages request.
- **L34** (F4, a held post that is gone). A held post on 2.x is a `_Post` with no
  delivery (`_hold_post`) and follows the delivery's rules: no answer or a 5xx is
  "don't know"; a reconcile that shows it in neither the inbox nor the messages drops its
  hold and ends the turn; a `cancelled` for it that the host didn't ask for does the same
  (`_hold_ends`). Tests: `test_a_held_post_with_no_answer_that_never_went_in_drops_its_hold`,
  `test_a_held_post_taken_out_in_the_window_ends_its_turn`, and for point 7
  `test_a_held_post_whose_repost_fails_drops_its_hold_and_the_turn_ends`, all red at the
  base. In the last the turn ends `error`, the outcome of the execution its held post
  waited for, which failed.
- **L35** (F5, a failed reconcile never run again). `reconcile` leaves itself wanted when
  any step raises, on both wires (OpenCode 1's body is now `_reconcile_1`, unchanged). A
  2.x reconcile that leaves an item unsettled (a delete that failed, a reading that
  didn't show) also stays wanted and raises at its end, so the supervisor's delay comes
  first. Tests: `test_a_reconcile_that_fails_after_the_stream_opened_is_run_again` red
  at the base; `test_a_reconcile_that_fails_stays_wanted` (`test_opencode_host.py`, 1.x).
- **L37** (F7, one id). `_submit_text` keeps the delivery's `_Post` in `kept` over every
  `_post_once`: a 5xx is read as no answer (the id kept, the reconcile looks), a 429 is
  posted again under the same id, and a new id comes only after a 409, once
  `_found_2` and the inbox show the old one in neither place of the session it was posted
  to. OpenCode 1 keeps its ids as before. Tests:
  `test_a_post_answered_429_is_tried_again_under_the_same_id` red at the base;
  `test_a_post_answered_500_after_it_went_in_runs_once_under_one_id` already right at
  the base on the stand-in, which sends `delivered` before its 500 answer, so the base
  tied the delivery before it gave up the post.
- **L38** (F8, given up on the way). `_after_post` runs after every post, repost and held
  post comes back: when the item was given up meanwhile or the host moved to another
  session, it goes on `_given_up` and a sweep runs; a `_given_up` entry whose post is
  still on its way (`_Post.sending`) waits for it. `_repost` checks that the item is still
  wanted before it posts. `_post_once` checks under the lock where `_post` is set that
  the session is the one it read; this holds for OpenCode 1 too. Test:
  `test_mail_moved_while_its_post_is_on_the_way_is_told_where_it_went` red at the base.
- **L40** (F10, mail tied to a turn about to end). In the reconcile, a turn the reading
  shows ended is ended first (`_turn_over`), and only then are deliveries posted again;
  `_execution_ended` does the same, the sweep handing the reposts of deliveries back
  (`later`) to `_post_later` after the turn is settled. Test:
  `test_a_turn_the_reading_shows_ended_takes_no_mail` red at the base. The person's turn
  there ends `error`: it is ended from the reading, whose `idle` message carries the
  outcome `interrupted` and no reason.
- **Point 6** (`_cancelling`). The host adds an id before its own delete. A `cancelled`
  for an id in the set is the host's own and takes it out. `enqueued` for the id takes it
  out too: the stream's order puts the `cancelled` of the host's own delete before the
  `enqueued` of its repost, so a later `cancelled` is the person's. A lost server empties
  the set. This is in place of "emptied on the 2xx": the 2xx answer can come before the
  late `cancelled` on the stream, and emptying the set then would read the host's own
  delete as the person's. Test: `test_the_person_cancelling_a_reposted_item_loses_it_once`,
  already right at the base on the stand-in.

**Citations moved:** none; no row of the round's citation list names a line here.

## Decisions

- On 2.x a reconcile that can't settle an item yet sets `_ready` and then raises, to
  get the supervisor's backoff between tries; the supervisor's log line then says "not
  reachable" with the reconcile's words.
- A held post shown in neither place is dropped, not posted again (F4's fix and point 7);
  a held post found in the inbox is still deleted and posted again once, as the design
  has it.
- An expiry's item that can't be deleted after the bound is dropped from `_given_up`
  with a log line, so new mail isn't held for good behind it.

## Runs (this cloud sandbox, Linux, 4 cores, Python 3.12, at most -n 2)

- At the start (`eaba3532f`): `test_opencode_host_2.py`, `test_opencode_2_shapes.py`,
  `test_opencode_wire.py`, `test_opencode_host.py`, `test_opencode_server.py`: 253 passed.
- The fix's source taken out, the new stand-in and tests kept: 24 failed, 114 passed
  (the 24 are listed by finding above); `test_a_reconcile_that_fails_stays_wanted` at
  the start's source: 1 failed.
- At `298b5bc3e`, the whole plain turns suite: 8145 passed, 44 skipped, 4 warnings (the
  ACP reader's "readline of closed file", in copilot and muse tests the fix doesn't touch),
  707 s. `711a3d08f`'s one change was made while that run was going; the OpenCode 2 files
  ran five times after it.
- The OpenCode 2 files five times under -n 2, at `711a3d08f`'s source (every new test
  waits on the stand-in's server and threads): 138 passed each time, 37 s each.
- turns' browser tests (`-m browser`) in Chromium: 86 passed, 150 s.
- `tests/test_contract.py`: 123 passed.
- `moxi-dev check --static`: names, ruff, refs, release, pronouns, machine, times, reads,
  starts pass; tags fail, and only on this file, `CLOUD-REPORT.md`, which names the
  findings by id as the brief asks; the code and tests carry no tag. exit 1 for that.
- `moxi-dev check --only lint packages/turns`: sync pass, lint pass, exit 0.

## The cloud session

- **The notes copy:** `/home/user/moxi-notes`, beside the moxi checkout; 768M, 37,010
  files. Its clone time can't be told from here (it was there before the first command).
  Read: `notes/designs/opencode-2-host/cloud-prompt-oc2-b1-f1-fix.md`,
  `cloud-brief-oc2-b1-f1-fix.md`, `lead-finding-b1-l29.md`, `look-b1-oc2-b1-look-2.md`,
  section 4 of `design.md`, and the routes and schemas the host uses in
  `openapi-2.7.0.json`. The first builder's `b1-build.md` was not read beyond what the
  start's own report and the brief quote of it; `lead-notes.md` was not read, since the
  brief quotes its section b1-repair whole.
- **Named and not here:** the comms messages the brief cites (4611686018427473916 and the
  others) and the helper scripts under the lead's tmp folder; the brief's text of the seven
  points and of b1-repair was enough to go on. Nothing the work needed was missing.
- **Not done here that a builder on the lead's computer does:** the moxi rounds commands
  (claim, next, check, merge-target, finish, switch; no round store here); runs on mini-2,
  mac-1, mini-1 and mac1-vm (vm-suite.sh, vm-static.sh); the commit step's `moxi repo
  rules` and its Commit-Check trailer (commits carry `[skip ci]` and no trailer); the
  commit skill and others (CONTRIBUTING.md read instead; I took its naming rules from
  `moxi-dev check --only names`, which caught two `folder` names in the stand-in); no
  switch was added, so none is owed.
- **Installed or worked around:** uv's `native-tls` in `/etc/uv/uv.toml`, a `checker`
  user, uv and the CA bundle copied for it, tini from apt (about 2 minutes together);
  Chromium 1243 linked as the 1248 Playwright asks for under `/home/checker/.cache/ms-playwright`
  (1 minute). Long runs went detached with their logs under `/home/checker`.
- **Times (UTC):** first command 14:11:14; last push 15:05 (this report's commit). Test and check runs took
  about 30 minutes of the wall time, all of it while I read or wrote.
- **Tokens** (this session's transcript, `/root/.claude/projects/-home-user/<session>.jsonl`,
  each assistant message once by id, taken 15:05 UTC): input 216, cache read 22,466,063,
  cache creation 247,378, output 112,037, requests 115.

## Hand-in

state: done
left: none
owed: the lead's check of the tip with `moxi rounds check moxi/opencode-2-host B1 --wait`, which runs what this place can't
owed: Windows, the touched file and the stand-in's: `moxi remote run mini-2 -- uv run --locked python -m pytest packages/turns/tests/test_opencode_host_2.py packages/turns/tests/test_opencode_2_shapes.py packages/turns/tests/test_opencode_wire.py packages/turns/tests/test_opencode_host.py`
owed: macOS, the same files: `moxi remote run mac-1 -- uv run --locked python -m pytest packages/turns/tests/test_opencode_host_2.py packages/turns/tests/test_opencode_2_shapes.py packages/turns/tests/test_opencode_wire.py packages/turns/tests/test_opencode_host.py`
owed: turns' browser tests in Firefox and WebKit: `uv run --locked python -m pytest packages/turns/tests -m browser --browser firefox --browser webkit`
owed: the live proof at the new tip against the real 2.7.0, as the lead's terms ask: a second page of messages with and without `order` (`limit=1` on a short session), and what a shell's record holds

Slice 1 is whole: the stand-in, then L26, L29, L30, L31, L32, L33, L34, L35, L37, L38 and
L40, each with its tests, committed in `298b5bc3e` and `711a3d08f` and pushed. Nothing is
uncommitted but this report. Slice 2 (L36, L39, L41, L42, L27, the three suspected
points) is the next builder's; its shells-by-folder part of the stand-in is already in
(`location[directory]`), with the host still reading the server's default folder.
