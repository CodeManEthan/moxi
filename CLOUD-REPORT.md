effort: high

# Cloud report: comms' startup line counts all unread mail and names front mail

Start commit: `74fc50bc30f5ed001bf260155f300b64bdfe49c6` (from `origin/ci/queue-74fc50bc30f5-*`).
Branch: `claude/cloud-clm-b4-connector-late-mail-names`. Build commit: `742c2da470c569b1f24c714cff2ca213c35d3ad5`.

No test found one name's front mail in another's answer: the two-name tests pass on the
start commit's code as well as on this one. Point 7 needed no fix.

## Files changed, and why

- `src/moxi_comms/connector/mail.py`: `summary` reads the daemon's `unread` through the
  link (first a brief read with front `only`, giving `total`, `front_total`, `oldest_at`
  and the listed front mail; then, only when `total` isn't 0, a brief read oldest first
  for the senders). It returns up to two lines and the counts `waiting` and `front`. New
  `READ_WAIT_S = 1.0` bounds both reads together (the second gets what the first left,
  and isn't made when nothing is left). New `UNCOUNTED` line. Fallbacks in the order the
  design gives: unbound or no link, UNREACHABLE; no `has_unread`, today's line (moved
  unchanged into `_pushed`); first read failing (or `has_unread` raising, or an answer
  that isn't a count), `N or more` from the pushed mail, or UNCOUNTED, or UNREACHABLE if
  the link lost its binding; second read failing, the line without senders. Each
  failure is one log line (identity, exception class, its message folded to one line; no
  mail). `_redacted` redacts each line by itself, drops and counts an unscanned one.
  `read` takes a `timer` (monotonic) for tests. The docstring's second paragraph says
  what it reads now.
- `src/moxi_comms/connector/link.py`: `Link.unread` takes an optional keyword
  `timeout` (seconds, passed to `DaemonClient.call`; None keeps the connection's own
  10 s).
- `src/moxi_comms/connector/tools.py`: `front_words(front, late_replies, urgent)` holds
  the words of front mail, taken out of `render_agents`; both `render_agents` and the
  section use it. `agents`' text and value are the same to the letter (its existing tests
  pass unchanged). Added to `__all__` in sorted place.
- `tests/test_connector_mail.py`: the new fake-link tests (class `Unread`, `brief`), the
  rig tests, a docstring on `fake_link` saying it is a daemon without `unread`, and the
  counts of two existing rig tests (below).
- `tests/test_connector_identities.py`: the two-name tests, right after
  `test_each_name_reads_only_its_own_mail_and_settles_on_its_own_binding`, and the counts
  of one existing test (below). Imports `machine_line`.
- `README.md` ("In the Claude apps" paragraph; "Several names" bullet),
  `docs/security.md` (the startup bullet), `CHANGELOG.md` (one bullet, first under
  Unreleased).

## Tests

### New tests that fail on the start commit (all pass now)

`tests/test_connector_mail.py`, fake link:
- `test_the_count_the_age_and_the_senders_come_from_unread`: 130 counted from `unread`,
  16 hours, "from planner, reviewer and lead"; the two reads' params; pushed mail ignored.
- `test_one_message_from_unread_reads_in_the_singular`: one message.
- `test_no_unread_mail_makes_one_read_and_says_none_waits`: none; only one read.
- `test_an_unknown_oldest_time_says_no_age`: unknown time.
- `test_past_four_senders_from_unread_the_rest_are_counted`: more than four senders.
- `test_fewer_listed_than_counted_says_some_of_them_and_none_listed_names_no_one`: fewer
  listed than counted, and none listed.
- `test_the_front_line_counts_front_mail_by_kind` (6 cases): replies only, urgent only,
  both, one of each, front mail the read couldn't list (with and without listed kinds);
  counts.
- `test_no_front_line_without_front_mail_even_beside_an_urgent_message_a_day_old`: none
  when `front_total` is 0, with an urgent message older than 24 hours listed.
- `test_both_lines_stay_whole_under_the_connectors_200_characters`: ordinary name.
- `test_with_a_long_name_and_long_senders_the_front_line_is_still_whole`: 64-character
  name, four long senders.
- `test_no_message_text_or_id_reaches_either_line`.
- `test_each_line_goes_through_the_redaction_by_itself`.
- `test_an_unscanned_line_of_two_is_dropped_and_counted_and_the_other_shows`.
- `test_no_read_of_the_daemon_while_the_redaction_cant_run`.
- `test_a_failed_first_read_falls_back_to_the_pushed_mail_as_or_more` (timeout, offline,
  daemon error): "3 or more", `waiting` 3, one log line without text.
- `test_a_failed_first_read_with_no_pushed_mail_says_it_couldnt_be_counted`.
- `test_a_failed_first_read_on_a_link_unbound_by_then_says_unreachable`.
- `test_a_failed_capability_check_falls_back_like_a_failed_read`.
- `test_a_failed_second_read_leaves_the_line_without_senders_and_the_front_line`.
- `test_an_answer_that_isnt_a_count_falls_back_and_never_raises`.
- `test_the_two_reads_share_one_bound_and_the_second_gets_what_is_left`: fake clock; the
  first gets `READ_WAIT_S`, the second 0.6 s after a first that took 0.4.
- `test_the_second_read_isnt_made_when_the_first_used_the_whole_bound`.

`tests/test_connector_mail.py`, real daemon on the rig:
- `test_more_mail_than_the_window_is_counted_whole_and_left_as_it_was`: 70 unread (64 in
  the window, 6 in overflow) count 70; rows, cursor, window, window payloads and overflow
  equal before and after; `check_messages` then returns that mail, none "may repeat".
- `test_mail_held_back_or_in_an_open_digest_is_counted_once`: one in another call's open
  digest and one held back (`next_turn`) each counted once ("some of them from"); the
  read releases nothing (state equal); after the digest is put back and the held one
  released (queued and handed at once), still 3.
- `test_front_mail_on_the_rig_gets_its_own_line`: a late reply and an urgent message give
  "1 late reply and 1 urgent message", counts `{"waiting": 3, "front": 2}`.

`tests/test_connector_identities.py`:
- `test_each_names_startup_line_counts_its_own_mail_and_front_mail`: `read_mail_for` under
  each name: claude-app 3 waiting / 1 late reply and 1 urgent; claude-call 4 / 1 late
  reply and 2 urgent; `grok` (no listed name) gets claude-app's line exactly.

### New tests that pass on the start commit too

- `test_a_daemon_without_unread_keeps_the_full_windows_words_exactly`: today's words
  exactly, the full window's "64 or more" included.
- `test_each_names_front_mail_stays_its_own_whichever_name_calls_first` (6 cases: `send`,
  `send_and_wait`, `check_messages` × either name first): `agents` counts only each name's
  front mail (2/1/1 and 3/1/2); the tool returns only the caller's front mail and nothing
  of the other's; the other's stays unread and front; after the failed write only the
  caller's front mail repeats.
- `test_mail_to_both_names_is_front_only_for_the_name_whose_ask_it_answers`: front for the
  asker, ordinary for the other; read as the asker, it stays unread for the other.

The existing fake-link tests of mail.py (no `unread` on the fake) are now the tests of a
daemon without it, unchanged.

### Existing tests whose expectation changed (decision for the lead)

Point 3 puts `front` in every reading made through `unread`, 0 included. Three existing
rig tests compared the counts with `{"waiting": N}` exactly. Each now expects the
same dict plus `"front": 0`; nothing else in them changed:
`test_connector_mail.py::test_the_section_counts_pending_mail_and_leaves_it_unread`,
`test_connector_mail.py::test_the_provider_declares_the_mail_section_keyed_on_the_identifier`,
`test_connector_identities.py::test_on_interface_6_the_mail_section_is_keyed_and_reads_the_picked_names_line`.
The design asks both for `front` in every such reading and for no other test to change
its expectation, and the two can't both hold. I took point 3 and changed only the count
dicts. Weight: minor. It forecloses nothing.

### Runs

| run | result | wall |
|---|---|---|
| comms, whole suite, part 1 of 3 (60 files) | 2163 passed, 22 skipped | 184 s |
| comms, part 2 of 3 | 1915 passed, 1 failed, 9 skipped | 106 s |
| comms, part 3 of 3 | 2705 passed, 23 skipped | 188 s |
| comms connector tests (mail, identities, front, tools) after the last edit | 188 passed | 18 s |
| connector, in place: test_join_comms.py, test_join_chat_texts.py, test_startup.py | 148 passed | 13 s |
| `moxi-dev check --static` (on the commit) | exit 0, all steps pass | 489 s |
| `moxi-dev check --only lint` | lint fail in moxi-dev only (`_wmi`); comms clean | — |

The one comms failure, `tests/test_mcp_launch.py::test_the_contributor_and_listener_import_light`,
is the sandbox's speed. Its best import over five tries was 11.7 ms against a 10 ms
budget. On the start commit's code it fails the same way in three of three tries (best
11.7 to 12.4 ms). Its docstring says it is meant for `moxi-dev timed`, and the
connector isn't in the imports it measures.
The lint failure is the known deptry `_wmi` finding in `packages/moxi-dev/tests/test_kit.py`.
The first static run refused `link.settle(..., handled=False)` in a new test (renames:
unresolved call passes keyword `handled`). That line now calls
`getattr(link, "settle")(...)`, as `tests/test_connector_front.py` already does, and
renames passes. No `keep` row was needed.

The tests that wait on the daemon (the 3 rig tests in test_connector_mail.py and the 8
two-name tests), five runs under `-n 2`: 11 passed each time (5.9 s, 6.6 s, 6.6 s,
6.7 s, 6.1 s).

Measured on the rig with 700 unread messages for the name: the section's two reads,
ten times: 40, 58, 58, 59, 59, 59, 59, 85, 96, 131 ms (median about 59 ms), well within
`READ_WAIT_S`. The line: "You are claude-app in comms. 700 messages wait, the oldest
under a minute old, from planner@proj-a.", counts `{"waiting": 700, "front": 0}`.

## The timeout and a late answer

`Link.unread(timeout=...)` passes it to `DaemonClient.call`, which passes it to
`moxi.ipc`'s client as `timeout_s`. On a timeout that client raises `Timeout`, comms
turns it into `DaemonTimeout`, and the binding's connection stays open. A late answer
then finds no waiting call. The reader drops it (`packages/moxi/src/moxi/ipc/_client.py`,
the "a late answer to a call that gave up" branch). Request ids come from one
counter, so a late answer can't be taken as the answer to a later call. comms' BUSY
retry never applies to the binding: it has a push handler.

One limit, from the ipc client's own docstring: if the timeout cuts the request's
*write* partway, the connection ends, and on Windows any cancelled write ends it. The
request is a few hundred bytes, so that needs a socket buffer already full. The link then
reconnects and binds again, as it does after any drop, and the section says UNREACHABLE
or falls back. Worth a look on Windows.

## Readings A to F

- A (minor): the front line gives how many late replies and urgent messages, never who
  sent them. I'd change nothing.
- B (minor): the section doesn't call `release_held`. Held-back mail is counted (in the
  daemon's `total`) but not listed, so it can turn "from" into "some of them from". A
  startup read changes nothing in the daemon (the rig test compares the state). I'd
  change nothing.
- C (minor): no `skip_replies_to`. A reply a running `send_and_wait` of the same name
  waits for counts as front mail here. I'd change nothing.
- D (minor): urgent mail or a reply older than 24 hours is counted in `waiting`, not in
  the front line, because the daemon decides which mail is front. Tested.
- E (minor): the senders' list comes only from handed mail, so a sender whose mail is all
  held back or in a digest may be missing; "some of them from" says so. No new daemon
  field.
- F (minor): a failed first read falls back to the pushed mail as "N or more", or to
  "Your mail couldn't be counted now; check_messages reads it." when none was pushed.
  `waiting` is then the pushed count, and there is no `front`. The same applies when
  `has_unread` raises while the link still reads as bound, and when the answer isn't a
  count. With one message pushed this reads "1 or more messages wait, the oldest ...".

## Other decisions and things that didn't fit

- `timeout` on `Link.unread` is named as the design says, though CONTRIBUTING's names
  rule 5 asks for `timeout_s` on a public parameter. `Link` isn't in comms' public API,
  and `DaemonClient.call` uses `timeout` already. The naming check passes. Minor.
- The first two lines of mail.py's docstring still say "as one line". The design leaves
  those lines to another build, so I didn't touch them, though the section now gives up
  to two lines. Whoever merges the two should make it "one or two lines".
- `front_words` sits in tools.py, and mail.py imports it from there (`from .tools import
  front_words`). That makes mail.py import tools.py. connector/__init__ loads both
  already, so nothing new loads.
- The log line keeps the exception's message, folded to one line. The ipc and daemon
  messages for these reads carry method names and errno text, never mail text.
- No interface number, setting, capability or store version changes. No deploy step: the
  daemon needs no restart for this. A daemon not restarted since `unread` came keeps
  today's line.

## Owed on Windows and macOS

Test files added to or changed, each owed on both systems:
`packages/comms/tests/test_connector_mail.py`,
`packages/comms/tests/test_connector_identities.py`. Nothing in them depends on Linux:
no paths, no real waits beyond the rig's `wait_until`, a fake clock for the time bound.

## Seeing it live in the Claude app (for the lead)

1. With comms and the connector running and `[connector] identities = ["claude-call"]`,
   restart the connector after installing this build.
2. As `planner@<project>`, send claude-app 70 or more ordinary messages
   (`moxi comms send`). Read the queue's own count for claude-app: the waiting mail
   `moxi comms agents --seats` shows for it, or `moxi comms explain claude-app`. (I
   haven't run either here to see which one gives the plain count.) Start a new chat with
   identifier `claude-app`: its `Mail for you` line must give the same number and no
   "or more".
3. From claude-app's chat, `send_and_wait` an ask to the planner with a short `wait_s`
   and let it time out. Then have the planner reply to that ask, and send claude-app one
   message marked urgent (interrupt). A new chat with identifier `claude-app`: a second
   line, "First on your next send or check_messages: 1 late reply and 1 urgent message."
   The first line's count includes both.
4. Repeat steps 2 and 3 for `claude-call` with different numbers (say 2 urgent). Its
   new chat's lines count only its own mail. The claude-app chat's lines are unchanged.
5. In one chat, call `check_messages`. A new chat for the same name then shows a smaller
   count and no front line. The other name's chat is unchanged.

## The scan

Its result is in the final message: this report is committed before the scan runs.
