# B1 build: a reply marks a question only when it is the operator's answer

Stage B1 of reply-marks-need-words, built in a cloud session on branch
`claude/cloud-build-rmw-b1` from 793369dd1c802ffcb6672ac7ac750dce69ff4c7e. This is the
report the brief names `b1-build.md`. One package changed: rounds. No page file changed.

## S1: the choice of case (heard.py)

Commit 4ad1d1f03 `rounds: tell a message's four causes apart in one place`.

The commit's subject and body ended up on one line: the message had no blank line after
the subject. It is pushed, so it is not amended. The body is there, joined to the subject.

What it built:
- `heard.case(got)`: the four causes, told apart in one place: `OWN_LANE` (the operator's
  own lane, verified), `NOT_COUNTED` (the sender is not in comms' `senders`),
  `NOT_STANDING` (a counted name that wasn't verified or wasn't standing), `NO_WORDS` (a
  counted sender that sent none). The checks and their order are the same as in the old
  `_cure`.
- `heard._cure` (the ruling's cure) reads `case`. Its wording is unchanged, word for word.
- `heard.unmarked(got, *, cures)` gives `Unmarked(cause, cure)`, the reply's own wording
  for each row of the design's table. A field is named only for a known door: `tool` and
  `connector` get "in the words field" and `cli` gets "in a message file
  (--message-file)". Any other value, or None, names no field. Only `NOT_STANDING` and
  `NO_WORDS` ask for the operator's words.
- The module's text describes the case and the reply's wording.

Tests (tests/test_heard.py, new): `test_each_cause_is_told_apart_once` (4 cases),
`test_a_counted_name_comms_cant_verify_is_not_standing`,
`test_a_rulings_cure_keeps_its_wording_for_each_case` (4 cases),
`test_a_reply_from_the_operators_lane_is_told_to_reply_from_their_own_terminal` (4 doors),
`test_a_reply_from_a_sender_comms_doesnt_count_is_told_nothing_to_send` (4 doors),
`test_a_reply_cure_names_only_the_senders_comms_gives`,
`test_a_reply_from_a_name_not_standing_is_told_to_have_it_provisioned` (4 doors),
`test_a_reply_with_no_words_is_told_where_its_door_takes_them` (5 doors),
`test_only_the_last_two_causes_ask_for_words_and_only_a_door_names_a_field` (4 cases).
The existing tests of `rule`'s cures pass unchanged.

Runs (cloud sandbox, Linux, Python 3.12.3): `tests/test_heard.py` 48 passed. The checks
`moxi-dev check --only names|ruff|refs|pronouns|machine|times` on packages/rounds all pass.

For the next slice: `heard.unmarked` takes comms' `operator_words` answer, and the line's
cause and cure end without a full stop.

## S2: replied asks before it marks (asks.py)

Commit c3f17171e `rounds: mark a reply only with the person mark or the operator's words`.

What it built:
- `asks.replied` finds the open questions the referent put, as before. With none it
  answers nothing and never asks comms. With at least one, `_unmarked` asks comms through
  `heard.comms_api()` (interface 8). It asks `attributed(reply)` first, and the reply counts
  when `person` is True. Only without the mark does it ask `operator_words(reply)`, and the
  reply counts when `said` is set. A dict with no `person` key, from an older comms or
  daemon, gives no mark, and the words decide.
- Neither: nothing is marked and nobody is messaged. The answer is one line:
  `Still open: <ids>. This reply marked nothing: <cause>. <cure>.` The ids are refs
  (`<holder>:<id>`), newest first by `at` and then by number, at most `SHOWN` (5), then
  `and N more`. They are counted over `_canonical`, so a moved question counts once.
  `failed` is None and `commands` is empty, so the send exits 0.
- comms can't be asked: comms missing or older than interface 8, `DaemonOffline`,
  `DaemonError`, an unreadable config, or no such message. Nothing is marked. `failed` is
  `rounds can't ask comms about this reply: <reason>`, with no ending about recording a
  ruling. `commands` holds `answering.wording(...)` for each question, newest first, at
  most 5: `moxi rounds rule <holder> <Q> --text TEXT --record comms:<reply>`.
- The person mark, or words that count: marking goes on exactly as before. The asker's
  message is unchanged: it points at the reply and doesn't quote the words.
- `tests/conftest.py`: `FakeComms` gains `attributed`, `persons` (the numbers that carry
  the person mark), `keeps_mark` (False gives no `person` key) and `calls` (each read, in
  order).
- answering.py's module text, asks.py's module text, the README (in "The operator's
  answer reaching a question": the rule, the line, the table and the failure) and the
  CHANGELOG.

Tests (tests/test_asks.py). These tests were changed: each person's reply in the existing
reply tests now carries the person mark (`fake.persons.add(...)`), in
`test_a_reply_to_a_message_that_put_one_question_marks_it_answered`,
`..._several_marks_each_replied`, `..._moved_into_a_round_marks_the_arrival_answered`,
`..._meets_one_open_question_of_several_marks_it_replied`,
`test_a_mark_that_fails_gives_the_command_that_copies_the_reply` and
`test_a_put_that_fails_after_the_post_gives_the_command_that_records_it`.

These are new, matched to the design's list:
- `test_the_operators_reply_with_the_person_mark_and_no_words_marks_answered`
  [short, long]: the mark alone; the words are never asked.
- `test_the_operators_lane_with_neither_mark_nor_words_marks_nothing`: the whole line;
  the person mark is asked before the words.
- `test_the_chats_reply_with_no_words_line_marks_nothing_and_gives_the_line`
- `test_a_reply_with_a_words_line_from_the_connectors_name_marks_answered`: the asker's
  message doesn't quote the words.
- `test_a_reply_with_words_to_a_message_that_put_two_marks_both_replied_to`
- `test_a_reply_that_doesnt_count_to_two_questions_marks_neither`
- `test_each_cause_gives_its_own_cure_and_only_the_last_two_ask_for_words` (4 rows)
- `test_a_hand_over_with_no_cures_names_no_field`
- `test_seven_open_questions_give_five_ids_newest_first_and_two_more`: one cause, and no
  more than 30 words after the ids.
- `test_a_reply_to_a_message_that_put_none_never_asks_comms`, with comms offline.
- `test_comms_offline_with_an_open_question_fails_with_the_rule_command`
- `test_any_comms_that_cant_be_asked_fails_with_the_reason_alone` [error, missing,
  installed]
- `test_comms_offline_gives_at_most_five_rule_commands_newest_first`
- `test_a_daemon_that_keeps_no_person_mark_lets_the_words_decide`
- `test_a_chat_that_replies_it_has_not_put_the_question_yet_marks_nothing`: the case as
  it happened, with invented names. A lead puts a question through the chat, the chat
  replies with no words line, and the question stays open with nobody told.

Runs (cloud sandbox, Linux, Python 3.12.3):
- `tests/test_asks.py` and `tests/test_heard.py`: 111 passed.
- The whole rounds suite (`packages/rounds -n 2`, at c3f17171e): 12782 passed, 68
  failed, 6 skipped in 25:57. All 68 failures are in `tests/test_rule.py`, and they are
  red at the base too: the same file at 793369dd1 gives 68 failed, 102 passed. The cause
  is `moxi rounds: error: unrecognized arguments: Q1`. The tests pass a positional after
  the options, and this Python 3.12.3's argparse rejects that. The fault is in the
  sandbox's interpreter, not in this change.
- rounds' browser tests in Chromium (`-m browser -n 2`), in two parts: seven files, 85
  passed in 5:31; `test_browser_page.py`, 128 passed in 6:03.
- Checks: `moxi-dev check --only names|ruff|refs|pronouns|machine|times|starts
  packages/rounds` all exit 0. `moxi-dev check --static` exits 0: every step it runs
  passes, and it said `packages: none`, since the local `main` was set to the base.
  `moxi-dev check --only lint packages/rounds` exits 0 (`rounds | sync pass | lint
  pass`).

## Decisions the design left open

1. **The ids in the line are refs** (`proj/slug:Q4`, the form `--asks` takes), joined
   with `, ` and ending `and N more`. The design says "ids", and the provider's other
   lines write `proj/slug Q4`. Light: it forecloses nothing.
2. **The cause is rounds' own wording for each case, not comms' `why` sentence.** comms'
   sentences carry cures worded for a ruling (for example "Point at a message of
   theirs."), which the table replaces. One effect: a words line that is there but isn't
   valid reads as "sent none that count". Light: comms' sentence could be added to the
   cause later.
3. **The third row names no field.** The table's third row says only "reply again with
   the operator's words", so the door's field is named only in the fourth row. Light.
4. **The third row names the sender** ("Have helper-relay provisioned ...") where the
   table says "the name". Light.
5. **"Newest first" means by `at`, then by the question's number.** Questions asked in
   one message share their `at`, so the higher number comes first. Light.
6. **comms is asked at interface 8, the one `heard` already uses.** The person mark is
   read from `attributed`'s `person` key, which interface 11 gives, and a missing key is
   no mark. So a comms at 8 to 10 still works, and the words decide. Raising the
   interface would have turned older comms into `failed`. Light: it forecloses nothing.
7. **"no such message" counts as comms can't be asked**, from either `attributed`
   returning None or `operator_words` with `found` false, as the design lists. Light.

No deploy step and no switch: nothing is off by default, and nothing must happen after
landing.

## The cloud session

- **The notes copy:** /home/user/moxi-notes, beside the moxi checkout. It holds 742M in
  35672 files (by `du -sh` and `find -type f`, .git left out). How long its clone took
  can't be told here: it was there before the first command.
- **Files of it I read:**
  - `notes/designs/reply-marks-need-words/cloud-prompt-b1.md`
  - `brief-b1-build-1.md`
  - `note-b1.md`
  - `design.md`, whole
  - `lead-notes.md`
  - `slices-b1.txt`
  - `base-b1-1.md`, its heads and the end of its commission: it is the commission and
    the design again.
- **Files I was sent to that were not there:** none. I had no module-shaping or commit
  skill, so I went by CONTRIBUTING.md instead (see below).
- **What this session could not do that a builder on the lead's computer does:**
  - The rounds commands (claim, next, check, merge-target, finish, switch) have no round
    store here, so none were run. No switch was recorded, and there is none to record.
  - No mini-2 (Windows) or mac-1 (macOS) runs; they are owed below.
  - No Firefox or WebKit runs, no render set, no look at a render picture. This stage
    adds no page and no render test.
  - The commit step: `moxi repo rules` is not here, so commits carry no Commit-Check
    trailer. They are committed under this sandbox's own identity and end in `[skip ci]`.
  - Skills (commit, module-shaping): not here. CONTRIBUTING.md was followed instead:
    - the new `__all__` entries are added in the module's existing style;
    - the public names (`case`, `unmarked`, `Unmarked`, the four constants, `SHOWN`)
      are in `__all__`;
    - the new keyword parameter `cures` is keyword-only;
    - no rulings or round tags appear in code, tests or prose.
- **What I installed or worked around:**
  - uv's `native-tls` in /etc/uv/uv.toml, the user `checker`, uv and the CA bundle
    copied, the checkout chowned and `safe.directory` set, and tini from apt: about 1 min
    in all, run in the background while I read.
  - The Chromium symlinks: Playwright 1.64.1 wants revision 1248, and 1243 is the one
    preinstalled. Linking `chromium-1248` and `chromium_headless_shell-1248` (and
    ffmpeg-1013 to 1011) under /home/checker/.cache/ms-playwright took about 2 min, and
    Chromium ran fine.
  - A first whole-suite baseline at the base was started and then stopped by its pid
    after about 2 min. It would have run with my edits being made in the same tree. The
    base was checked instead on the one red file, `test_rule.py`.
  - A local branch `main` was set to the base for `--static`. It is local only and was
    not pushed.
- **Times (UTC):** first command 20:14:37, 2026-12-29. Last push at the report commit,
  about 21:25. Test and check runs took about 45 of the about 70 minutes:
  - the whole suite, 26 min;
  - browser tests, 12 min;
  - `--static`, 3 min;
  - the rest, slice tests and checks.
- **Token count** (taken 21:20:28 UTC, from
  /root/.claude/projects/-home-user/7e9f53e2-8a80-58e0-a20d-496de5ebd124.jsonl, one
  record per message id):
  - input_tokens: 118
  - cache_read_input_tokens: 7,809,149
  - cache_creation_input_tokens: 140,626
  - output_tokens: 38,378
  - requests: 62

## Hand-in

state: done
left: none
owed: Windows run on mini-2 of the changed test files packages/rounds/tests/test_heard.py and packages/rounds/tests/test_asks.py (tests/conftest.py changed too): `timeout -s INT -k 30 900 uv run --locked python -m pytest packages/rounds/tests/test_heard.py packages/rounds/tests/test_asks.py -n 2` (PowerShell, in its moxi-work job folder)
owed: macOS run on mac-1 of the same files: `timeout -s INT -k 30 900 uv run --locked python -m pytest packages/rounds/tests/test_heard.py packages/rounds/tests/test_asks.py -n 2`
owed: rounds' browser tests in Firefox: `timeout -s INT -k 30 1800 uv run --locked python -m pytest packages/rounds/tests -m browser --ui-browser firefox -n 2`
owed: rounds' browser tests in WebKit: `timeout -s INT -k 30 1800 uv run --locked python -m pytest packages/rounds/tests -m browser --ui-browser webkit -n 2`
owed: a render set: none, since this stage changes no page.
owed: `moxi rounds check moxi/reply-marks-need-words B1 --wait` at the tip, by the lead or the queue.
owed: a run of tests/test_rule.py on a Python whose argparse takes the tests' order. It is red here at the base the same way (68), from this sandbox's Python 3.12.3.

Both slices are built and pushed:
- S1 is 4ad1d1f03.
- S2 is c3f17171e.

Nothing is left uncommitted. The builder doesn't run finish: the lead queues it. comms
was not touched. B2, which hands more replies to `replied`, comes next and builds on
`asks._unmarked` as it is.
