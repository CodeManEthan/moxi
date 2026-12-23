effort: high

# moxi comms terminal

Start commit: `07ec5070e18893bf9844e858806aecca01e81ef0`.
Branch: `claude/cloud-tm-b2-comms-terminal`.

## Fixes to the daemon's side, first

Two tests proved faults in what the daemon already had. Each fix is a few lines.

1. **`unseen.py`, `Watch.seen()`**: a sighting now drops the reason the watch kept
   for that name (`self.reasons.pop(qualified, None)`). Before the fix, a reason from an
   earlier refusal still showed in `explain` and `agents` after the message had been
   seen. Proved by
   `test_the_hosts_reason_shows_in_explain_and_agents_and_goes_once_it_was_seen`.
2. **`daemon.py`, `_explain_query` and `_agents_query`**: for a binding that asks, mail
   that was pushed but not yet in a digest counts as waiting, as well as mail that is
   queued. Mail pushed to a session that asks is handed, not queued. So before the fix,
   `explain` never showed that mail's `unsent_reason`, and `agents` showed the reason
   with no mail named. Proved by the same test and by
   `test_a_reason_shows_in_agents_only_while_mail_waits`.

One addition on the daemon's side: its `session` answer carries `asks` (decision 10
below).

## What was built

The command, `moxi comms terminal --harness grok --name NAME [options] -- grok [WORDS...]`
(also `moxi-comms-terminal`), starts a tool in the person's own terminal under a comms
name, through turns' terminal host (`moxi-turns-terminal-host`). Its adapter is
stateless. It binds with `asks`, then before each step asks the daemon
(`hand_next`, `hand_report`). It puts one message at a time into the conversation with
`Session.put_in`, and reports what the host saw from `Session.shown`.

Files: 25 changed or added (24 in packages/comms, 1 in packages/moxi-dev).

Source (packages/comms/src/moxi_comms):
- `adapters/terminal_session.py` (new): `TerminalAdapter`, a subclass of `AcpAdapter`.
  - It binds with `asks=True`. `accept` refuses an answer without `"asks": true`:
    the session stays unbound and retries like any lost connection.
  - Its step loop:
    - asks the host whether it can take a text, then asks the daemon (`hand_next`);
    - on `look`, asks `shown` and reports; on `go`, makes one `put_in` and reports a
      refusal; on `drop`, forgets the id;
    - waits 2 s between questions, and a minute after a `tool-refused` or `ref-ended`;
    - a push, an install or a report that ends the hand makes it ask at once.
  - A `put_in` that raises after the host took the text is never repeated: the hand is
    asked about by `shown`. A `ValueError` from turns (a text turns won't take) is
    reported as refused.
  - A daemon error is logged once and tried again in 2 s.
  - It opens no digest and never writes to the terminal.
- `adapters/acp_wrapper.py`:
  - A `Host` (script, kind, prog, tail) with `ACP` and `TERMINAL`. `Launch` carries the
    host and the tool's command line, and `host_argv` adds `-- <command>` for the
    terminal host.
  - `build_terminal_parser` and `terminal_args`: no command after `--` is a usage
    error, and everything after `--` goes to the host untouched.
  - `_check_terminal`:
    - a harness comms has no adapter kind for is refused (2);
    - a turns without interface 12 is refused (1) before anything starts.
  - A terminal launch stamps no tools address and no token, and gives layer one in its
    command line form.
  - `make_adapter` returns a `TerminalAdapter`, `terminal_main` is the entry point, and
    `_run` is the dry run and start that `adapter_main` and `terminal_main` share.
  - `moxi comms acp` composes the same command, environment, plan and Windows spawns as
    before (the golden test).
- `client.py`: `DaemonClient.bind(..., asks: bool = False)` sends `asks` only when it is
  true, so every other adapter's bind is the same frame.
- `adapters/claude_shim.py`: `SENT_AGAIN_MARK`. The frame line adds it after the held
  mark when the payload has `sent_again`.
- `sending.py`: `HANDED_NOTE`. A bound recipient whose `session` answer has
  `asks: true` reads "handed over when its terminal is free; Moxi tells you if it
  doesn't show there. If its session ends first, it waits for the name's next one." It
  shows in `send`, `send --check` and `Recipient.reason`, with delivery `waiting`,
  never "delivered". Unbound, `--held` and a cold hold come first, as before.
- `cache.py`: `Target.asks`, read from the daemon's `session` answer (False when the
  answer has no `asks`).
- `cli.py`: the `terminal` verb. `moxi comms agents` prints
  `unsent: NAME: its session's words: REASON` while that name's mail waits.
- `daemon.py`: the two fixes above, and `asks` in the `session` answer.
- `unseen.py`: the fix above.
- `module.py`: `INTERFACES` is 2 through 11, and its comment says so.
- `api/__init__.py`: `TERMINAL_WRAPPER = True` (interface 10). `BIND_WAIT` includes
  this wrapper's wait. The module doc says it offers 2 through 11, and `__all__` is
  updated. `INTERFACE` stays 11.

Packaging and docs (packages/comms):
- `pyproject.toml`: the script `moxi-comms-terminal` only. No version or floor change.
- `README.md`: one bullet, "A tool in your own terminal".
- `docs/adapters.md`: a new section, "A tool in its own terminal". It covers:
  - the Grok example, the options, and what is not offered;
  - one message at a time, and that comms never types into the input box;
  - what `moxi comms unseen` is for, and what the sender reads;
  - the limits, by pointing to turns' README.
- `docs/protocol.md`: `session` answers `asks` too.
- `CHANGELOG.md`: a new top bullet under `## Unreleased`. It ends with "comms offers API
  interface 10 now". No other line was changed.

Tests (packages/comms/tests):
- `test_terminal_session.py` (new): 66 tests, listed below.
- `acp_compose_kit.py` and `fixtures/acp_compose.json` (new): the record of what
  `moxi comms acp` composes, normalised, and the kit that takes it. The record was taken
  from the start commit's code before `acp_wrapper.py` was touched.
- `test_frame.py`: two tests for the sent-again mark.
- `test_api.py`: the set is 2 through 11, and the test name and docstring follow. Adds a
  `TERMINAL_WRAPPER` test, checks that `BIND_WAIT` includes this wrapper's wait, and
  that interface 10 loads.
- `test_release.py`: `moxi-comms-terminal` is in the scripts, and `INTERFACES` is
  `{2, ..., 11}`.
- `test_hygiene.py`: `terminal` is among the wrappers.
- `test_wire.py`: the `session` answer's pinned keys include `asks`.

packages/moxi-dev:
- `renames.tsv`: 11 keep rows for the lines the renames check flagged: the `refused`
  and `delivered` field names, turns' `environ` capability and "delivered" in
  assertions that it is absent.

## Tests and what they prove

Every test in `test_terminal_session.py` runs a real comms daemon in a temp dir and a
played host (`Played`, a `FakeSession` with harness `grok` and capabilities `put-in`
and `environ`). The launch tests run the wrapper in a subprocess.

Cases of the design's table (by its row number), and the test for each:

| Row | Test | What it proves |
|---|---|---|
| 1 | `test_a_message_goes_in_once_names_its_sender_and_id_and_is_seen` | one `put_in`, the first line names sender and id, the sighting ends it `seen`; no digest is opened |
| 2 | `test_while_a_turn_runs_the_message_waits_and_goes_two_seconds_after_the_host_can` | `turn-runs` hands nothing; it goes on the step after the host can |
| 3 | `test_a_text_the_tool_keeps_waiting_stays_handed_until_its_turn_shows_it` | taken but not shown stays one open hand; `shown` ends it |
| 4 | `test_after_the_tool_refuses_the_next_text_comes_a_minute_later_and_nothing_is_written` | reported refused with the tool's reason; no `put_in` and no row for a minute; then once |
| 4 | `test_a_new_bind_does_not_cut_the_minute_after_a_refusal_short` | a daemon restart during the minute doesn't end it early |
| 5 | `test_while_the_host_cant_tell_which_session_is_shown_nothing_is_handed` | `which-session` and `no-session`: queued, no hand written |
| 6 | `test_a_text_that_never_shows_stays_one_open_hand` | one hand, asked at each step, never a second `put_in` |
| 9 | `test_a_daemon_restart_before_the_hand_pushes_it_again_and_it_goes_once` | pushed again after the restart; one `put_in` |
| 10 | `test_a_hand_written_before_the_daemon_died_is_never_had_put_back_and_goes_once` | the daemon dies between the row and its answer: `never-had-it`, put back, in once |
| 10 | `test_a_second_never_had_it_in_a_row_for_one_message_waits_the_minute` | a second `never-had-it` for one message waits the minute |
| 11, 28 | `test_a_message_that_shows_while_the_daemon_is_down_is_seen_at_the_next_question` | the sighting while the daemon is down is reported at the next question |
| 12 | `test_put_in_that_raises_after_the_host_took_it_is_never_put_in_again` [raises, no-answer] | no second `put_in`; the hand is asked about |
| 12 | `test_a_text_turns_wont_take_is_reported_refused_and_waits_the_minute` | turns' `ValueError` is a refusal with the minute |
| 13 | `test_a_shown_that_raises_reports_nothing_and_asks_again_two_seconds_later` | nothing written; asked again in 2 s |
| 15 | `test_when_the_adapter_dies_the_hand_and_the_queue_stay_and_the_name_is_offline` | hand and queue stay; the name is offline |
| 16 | `test_a_new_launch_of_the_name_leaves_the_old_hand_and_takes_the_queue` | the old launch's hand stays open; the new one takes what is queued |
| 17–19 | `test_send_again_puts_it_back_with_the_marked_words_and_let_go_moves_the_next` [none, daemon, adapter, both] | send again: queued, in again with the sent-again mark; let go moves the next; with daemon and adapter restarts |
| 17–19 | `test_let_go_lets_the_next_go_within_two_seconds` | the next goes within 2 s of a let-go |
| 20 | `test_a_choice_while_the_daemon_is_down_changes_nothing_and_the_hand_is_asked_again` | the choice exits 75, nothing changes, the same hand is asked once the daemon is back |
| 21 | `test_a_sighting_before_a_choice_wins_and_the_choice_is_told_when_it_was_seen` | seen wins; the later choice is not chosen |
| 22 | `test_a_sighting_after_a_choice_leaves_the_choice_standing` [--let-go, --send-again] | a report on an ended hand is no error; the adapter forgets it and asks at once |
| 23 | `test_two_senders_messages_go_one_after_the_other_each_with_its_own_sender` | two senders: one hand after the other, each text names its sender |
| 24 | `test_a_turn_that_took_it_and_was_interrupted_is_seen_and_nothing_goes_again` [interrupted, failed] | seen; nothing sent again |
| 25 | `test_a_clear_with_a_hand_open_keeps_asking_about_the_same_hand` | the same hand is asked after `/clear` |
| 29 | `test_a_message_behind_an_open_hand_waits_in_the_queue_until_it_is_seen` | the next waits behind an open hand |
| 30 | `test_a_host_that_doesnt_answer_counts_as_a_no_and_nothing_is_written` | `can` raising is a no; nothing written |
| 33 | `test_when_the_session_ends_with_mail_unsent_the_names_next_session_gets_it` | the name's next session gets the queue |
| 34 | `test_a_message_removed_with_its_hand_open_is_dropped_when_put_back` | `drop` forgets it; no `put_in` |
| 35 | `test_after_hours_asleep_the_host_is_asked_first` | after a long sleep the host is asked before anything goes |

The daemon's own tests for these rows:
- row 31: test_unseen `test_mail_the_daemon_holds_for_a_cold_cache_is_told_with_that_reason`;
- row 28, also: `test_routing_again_below_the_mark_leaves_a_sent_message_alone`;
- row 20, also: `test_with_the_daemon_down_a_choice_changes_nothing_and_exits_75`.

Rows 7, 8, 14, 26, 27 and 32 were not in this work's list.

The bind and the loop:
- `test_a_message_pushed_between_the_binds_answer_and_its_install_goes_in` [1, 2]: a push
  between the bind's answer and the install goes in, on the first and a later bind.
- `test_with_nothing_waiting_the_loop_asks_once_after_the_install_and_then_nothing`: no
  idle questions.
- `test_an_older_daemon_after_a_restart_leaves_the_session_unbound_and_it_retries`:
  nothing goes in meanwhile.

The answers:
- `test_a_hand_with_told_to_and_a_key_this_adapter_doesnt_know_reads_fine`: a hand
  answer with an unknown key or `told_to` reads fine.
- `test_a_daemon_error_is_logged_once_and_the_next_step_tries_again`.
- `test_the_turns_code_and_reason_go_to_the_daemon_as_they_came`.
- `test_a_look_never_puts_a_text_in`.

The reason:
- `test_the_hosts_reason_shows_in_explain_and_agents_and_goes_once_it_was_seen`.
- `test_a_reason_shows_in_agents_only_while_mail_waits`.

What the sender reads:
- `test_a_send_to_a_session_that_asks_says_handed_over_and_never_delivered`: `send`,
  `send --check`, `api.send`, `api.check`.
- `test_a_send_to_every_other_harness_reads_as_before`.
- `test_held_and_unbound_come_before_the_handed_words`.
- `test_an_older_daemons_session_answer_without_asks_reads_as_today`.
- `test_a_send_to_a_session_that_asks_queries_no_bindings`.

The launch:
- `test_moxi_comms_acp_composes_and_prints_what_it_did_before`: the golden comparison.
  It is skipped on Windows, because the record's paths are POSIX paths.
- `test_the_terminal_dry_run_shows_the_hosts_words_no_tools_and_the_cli_layer_one`.
- `test_the_terminal_command_takes_its_options_and_a_command_after_the_dashes`
  (5 cases, usage errors 2).
- `test_a_harness_comms_has_no_adapter_kind_for_is_refused`.
- `test_a_turns_without_interface_12_is_refused_before_anything_starts`.
- `test_this_turns_offers_interface_12`.

The LAUNCHES tests start the wrapper in a subprocess:
- `test_an_older_daemon_refuses_the_launch_before_the_host_starts`: 75, with the
  design's words; the host never starts.
- `test_a_taken_name_refuses_the_launch_before_the_host_starts`: 3.
- `test_a_daemon_that_is_down_refuses_the_launch_before_the_host_starts`: 75.
- `test_the_launch_binds_before_the_host_starts_and_stamps_no_tools`.
- `test_a_host_that_refuses_to_start_gives_its_exit_code_and_frees_the_name`: the host's
  exit code comes through, the name is free and the adapter is gone.

test_frame:
- `test_a_message_sent_again_says_so_after_its_held_mark`.
- `test_a_payload_not_sent_again_renders_the_same_bytes` [3]: every other payload
  renders the same bytes.

test_api, test_release, test_hygiene and test_wire: the pinned sets, as listed above.

## Suites run

All runs used a non-root test user, umask 022, UV_PYTHON=3.12 and a timeout, in
packages/comms.

| Run | Result | Wall |
|---|---|---|
| On the start commit, before any change: test_api, test_release, test_hygiene, test_contract, test_frame, test_acp_comms, test_unseen, test_send_check (`-n 4`) | 571 passed, 2 skipped | 54.8 s |
| test_terminal_session, test_api, test_release, test_contract, test_hygiene, test_frame, test_acp_comms, test_unseen, test_reconnect_mail, test_page_messages, test_claim_send (`-n 4`) | 612 passed | 78.2 s |
| test_claim_send, test_terminal_session, test_send_check, test_cache_clock, test_cache_seam, test_claude_launch, test_claude_adapter (`-n 4`) | 607 passed, 7 skipped | 63.8 s |
| Whole comms suite, before the last fixes (`-n 4`) | 5 failed, 7050 passed, 54 skipped | 519 s |
| Whole comms suite, before the `test_wire` pin (`-n 4`) | 3 failed, 7053 passed, 54 skipped | 472 s |
| test_wire, test_page_messages, test_claude_launch, test_claim_send (`-n 4`) | 227 passed, 5 skipped | 28.7 s |
| Whole comms suite, final (`-n 4`) | 1 failed, 7055 passed, 54 skipped | 376 s |

## Five runs under `-n 2` of the timing tests

All of `test_terminal_session.py` is timing tests: the step loop's 2 s, the minute, the
bind window and restarts. So the whole file ran five times under `-n 2`.

Final file (66 tests): 66 passed each time, in 18.41 s, 19.50 s, 19.64 s, 19.22 s and
18.23 s.

An earlier five, with 65 tests: four passed (18.28 s, 19.89 s, 19.03 s, 18.75 s), and
one failed in 18.18 s on
`test_a_choice_while_the_daemon_is_down_changes_nothing_and_the_hand_is_asked_again`.
The test's race is fixed (failure 3 below), and the next five all passed (20.70 s,
18.88 s, 18.12 s, 18.26 s, 18.70 s).

## Failures and their causes

1. `test_claim_send::test_a_bound_claim_posts_with_its_token_without_a_binding_query`
   [mock, local] failed in the whole suite. The first sending change called `agents`
   on every send to find who asks, and this pinned test refuses that query. Fixed: the
   send reads `asks` from the `session` answer it already gets for each bound recipient
   (decision 10). Now passes.
2. `test_mcp_launch::test_the_contributor_and_listener_import_light`: an import-time
   budget of 10 ms. It took 15.2 ms under the parallel suite and 11.4 ms alone. It is
   marked `timed` and is meant for `moxi-dev timed` on a quiet machine. None of the
   modules this work changed is in its import tree (checked with `-X importtime`). With
   the start commit's `src` put back, it fails the same way here: best of five
   11.2 ms and 11.0 ms, against 11.0 ms with this work. This sandbox's speed, not ours;
   it is the one failure in the final whole-suite run.
3. `test_a_choice_while_the_daemon_is_down_...`, once in five: the test read the
   question count after the reconnect could already have asked. Fixed in the test: it
   reads the count before the daemon stops and waits for it to grow.
4. `test_page_messages::test_no_connection_stays_open_after_the_read_answers`, in two
   whole-suite runs: psutil's `open_files()` raised `PermissionError` on the file the
   run's output was redirected to, in a folder the test user can't enter. It passes
   alone and in the smaller runs. A sandbox fault; the final run's output goes through
   a pipe.
5. `test_reconnect_mail::test_a_bind_between_the_digest_and_the_hand_over[codex-hand-over-raises]`:
   failed once under `-n 4`, passed alone and in the 612-test run. That test drives
   the codex adapter, which this work doesn't touch. Load timing.
6. `test_wire::test_each_read_answers_on_any_connection[session]`, in the second
   whole-suite run: it pins each key of the `session` answer, and `asks` was new there.
   Fixed: `asks` is added to the pinned set. Now passes.
7. While building:
   - a push that landed during a step was lost, because the step's own schedule
     overwrote it; fixed with a nudge count;
   - the idle loop spun every 10 ms; fixed, it waits 2 s when there is nothing to ask;
   - the bind-window test deadlocked: install runs under the binding's lock, so the
     test now waits on the daemon's side;
   - several races in the tests, each fixed in the test.
8. Static checks:
   - `names` (MX3) refused "environment" in a test name, which was renamed;
   - `renames` asked for 11 keep rows, which were added;
   - lint's import contract refused a test import of `moxi_turns.results`, so the test
     defines its own `PutIn` and `Shown` values.

## Static checks

- `uv run --locked moxi-dev check --static`: exit 0 (358.8 s). tags, refs, names, ruff,
  renames, release, pronouns, machine, times and reads pass. It ran before the one-line
  `test_wire` pin; `ruff check` on the late edits passes.
- `uv run --locked moxi-dev check --only lint`: exit 1. comms passes. The only failure
  is the known `_wmi` DEP001 in packages/moxi-dev/tests/test_kit.py, which is not ours.

## The scan

`timeout -s INT -k 30 600 uv run --locked moxi publishing scan --ci --rev HEAD --from 07ec5070e18893bf9844e858806aecca01e81ef0 .`

- On the build commit `d9d1bb5774f2f238d24e3b5d11623b3787712aaa`: exit 0. Its output is only uv's two notes that
  `UV_NATIVE_TLS` and `native-tls` are deprecated, and no finding.
- On the report commit: run again before the push. The push went ahead only on exit 0.

`git diff 07ec5070e18893bf9844e858806aecca01e81ef0..HEAD` was read for home paths,
machine names, user names, tokens and keys. The only home paths are the placeholder
`/home/you` in tests and the record, and `/home/me` in an existing doc line next to a hunk.

## Decisions the design left open

Each has a weight, and says whether it forecloses anything.

1. The text going in is `render_message`'s frame line and body, not a digest, because
   the digest header doesn't name the sender. Minor; forecloses nothing.
2. A taken name is refused with 3 rather than waited for (`wait_when_held=False`).
   Minor; a later flag can add waiting.
3. An older daemon exits 75, as the brief read it. Minor.
4. Interface 10 adds `TERMINAL_WRAPPER = True` alone, beside `CODEX_RESUME`, with no
   list of tools; `BIND_WAIT` includes the wrapper's wait. Minor; forecloses nothing.
5. The handed words read `NOTE: NAME: handed over when its terminal is free; ...`, with
   the same `NOTE: NAME:` start as the other per-recipient notes. Minor.
6. The `agents` reason line shows while that name has mail queued or pushed and not yet
   taken. Minor.
7. A second `never-had-it` in a row for one message waits the minute before the next
   `put_in`, so a host that loses every text doesn't make a loop of it. Minor; forecloses
   nothing.
8. A text turns won't take (`ValueError`, for example a ref longer than 256 bytes) is
   reported refused with "turns won't take it: ...", and waits the minute. Minor.
9. `moxi comms acp`'s golden test is skipped on Windows, because its record's paths are
   POSIX paths. Minor; a Windows record can be added.
10. The send reads `asks` from the daemon's `session` answer, not `agents`. The brief
    said `agents`, but `test_claim_send` pins that a send to a bound name makes no
    `agents` query. The `session` answer, which every bound send already reads, now
    carries `asks` (None for an unbound name), and `cache.Target.asks` keeps it. An
    older daemon's answer without `asks` reads as today. Minor; `agents` still carries
    `asks` for other readers.

Left out as the brief said:
- The words "it may be in the session they left" were left out, since turns doesn't
  tell a caller that on the start commit.
- turns' README says nothing else in Moxi starts its terminal host. That is in another
  package and was left as it is.

No restriction the design didn't ask for was added.

## Deploy steps for the lead

None: no config, settings or store migration. A running daemon must be restarted to
answer `asks` in `session`, and to fix explain and agents. Until then the command exits
75 with "comms' daemon is older than this command. Restart it, then launch again." An
older daemon's sends read as before.

## Before the local checks

- The command needs turns' interface 12 (the terminal host). Without it, it refuses
  with exit 1 before anything starts.
- Nothing in this work starts a real Grok. The live run with a real Grok on Linux is
  owed, and is not ours.

## Owed on Windows and macOS

Run from packages/comms:

```
uv run --locked pytest -q tests/test_terminal_session.py tests/test_frame.py tests/test_api.py tests/test_release.py tests/test_hygiene.py tests/test_wire.py
```

These can't run on Windows:
- the LAUNCHES tests in `test_terminal_session.py` (the five subprocess launch tests),
  because their child forks and Windows has no `os.fork`;
- the golden `moxi comms acp` test, because its record holds POSIX paths.

On macOS all of them should run.
