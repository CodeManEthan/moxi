# Cloud report: services, approval to turn a timer or daemon on

Start commit: `b1dcc6de8fe9e10c1d3bb6512f28cd26e8759555` (it held only the older timer
fence, `_refuse_in_agent` in `cli.py`; no approvals work).
Build commit: `5ab34d1fd64c257d5c4ad3221a423729a9ce80ac` on `claude/cloud-sg-b1-schedule-approval`.

## What was built, file by file (packages/services)

- `src/moxi_services/approvals.py` (new): the rule in one place. The caller
  (`Caller`: the person, the page, or another run with its name and an optional
  `--approved` message), `is_person()` over `moxi.terminal.person()` (True only when it
  answers True; a raise is no), who asked (`caller_identity`, then the harness, then
  `no session`), the digest and block of each row shape (written, adopted, module switch),
  value escaping onto one line, the code word list (303 plain distinct lower-case words)
  and the code from request id plus digest, the phrase rule, the ways, the refusal and
  decline texts, the comms read (interface 8, bounded), the message rule, the states as
  reads work them out, and the writes (`settle`, `ask`, `record`, `mark_used`,
  `turned_off`, `revoke`, `decline`).
- `store.py`: schema step 5 (`requests`, `approvals` with used and pause marks and an end
  reason, `declines`), `READS` gains 5, a `Ledger` read and the short writes. An older
  store reads as no approvals.
- `acts.py`: `enable` and `disable` take `caller`; the turn-on of a row with its own on
  and off goes through `_person_on` (acts at once, records an approval after a turn-on
  that succeeded) or `_other_on` (under the one core lock: digest read, ends recorded,
  message checked, switch only on a standing approval of this digest; otherwise the
  decline's words or a request). `add_written` and `add_adopted` take `caller`; another
  run's `add --enable` adds the row off and takes the request path; an adopted unit the
  supervisor reads fully on is registered on with nothing changed. New acts `approve`,
  `decline`, `revoke`; `remove` ends approvals and keeps the decline to show.
- `cli.py`: verbs `approve`, `decline`, `revoke`, `enable ID --approved comms:<id>`; the
  caller read once per command from `person()`; the typed answer (end of input is no);
  `approval` in `show` and in `list --json`/`show --json`. The older timer fence
  (`_refuse_in_agent`) is gone, replaced by the rule.
- `doctor.py`: one `warn` row `approvals` (count, first three named) and one `warn` per
  row changed since approved; no `fail`.
- `module.py`: the `comms` line of `OPTIONAL` says what comms adds here.
- `pagehandlers.py`: passes the page's own caller (reading a); nothing else changed.
- `README.md`, `CHANGELOG.md`: the rule, the three verbs, `--approved`, the ends, the
  pause; the daemon sentence that no longer holds is gone; the fence sentence is kept as
  it was. Four bullets first under Unreleased, one saying daemons need approval too.
- Tests: `tests/test_approvals.py` (new), `conftest.py` (autouse `person` answering True,
  autouse `comms` holding no comms by default, fake units patched into `approvals`),
  `fake_units.py` (`definition`, `declarations`, `digest`), `test_acts.py`,
  `test_cli.py`, `test_store.py`, `test_doctor.py`.

Files beyond the list: `tests/test_page.py`, `tests/test_page_act.py`,
`tests/test_page_feed.py`. Their setup helpers turn rows on through `acts.add_written`
and `acts.add_adopted` with `enable=True` and no caller; with no caller the acts now take
the request path, so the helpers pass the page's caller. Nothing they check changed.

## Each rule and its test

| Rule | Test (tests/test_approvals.py unless named) |
|---|---|
| Only `person()` True is the person; every other run (agent, no terminal, pipe, unit, undecided walk, a raise, an answer other than True) is not | `test_approve_and_decline_refuse_every_run_that_is_not_the_person`, `test_a_turn_on_from_every_run_that_is_not_the_person_takes_the_request_path` |
| The core's real test, over public arguments, says no in an agent's session and with no terminal | `test_the_real_person_test_refuses_approve_in_an_agents_session`, `..._with_no_terminal` |
| No caller named takes the request path | `test_a_call_of_the_acts_that_names_no_caller_takes_the_request_path` |
| Refusal text, block and ways word for word (written timer, daemon, adopted timer, adopted daemon, module switch, launches a session) and the same block in `show` and `list --json` | `test_the_refusal_word_for_word` |
| The chat way only when `chat_link()` reads linked; no unbuilt way named | `test_only_the_terminal_is_named_unless_the_chat_is_linked`, `test_the_chat_is_named_when_comms_reads_it_as_linked`, `test_no_text_names_a_way_that_is_not_built` |
| Values on one line; env names not values, digest covers values | `test_a_value_prints_on_one_line`, `test_an_adopted_units_env_shows_its_names_and_no_values` |
| Module switch covering several units | `test_a_module_switch_that_covers_two_units_shows_both` |
| One request per row, same code; changed digest gives a new code and the old ends | `test_asking_twice_gives_one_request_and_one_code`, `test_a_changed_row_gets_a_new_code_and_the_old_one_approves_nothing` |
| Ask, approve at the terminal, run again | `test_ask_approve_at_the_terminal_and_run_again` |
| The person acts at once and records; a failed turn-on records nothing (reading s) | `test_the_persons_own_turn_on_acts_at_once_and_records_an_approval`, `test_the_persons_turn_on_that_failed_records_no_approval` |
| `approve`: no request approves the row as is; anything but yes (n, blank, other, end of input) approves nothing; digest moved during the question approves nothing and asks anew | `test_approve_with_no_request_approves_the_row_as_it_is`, `test_approve_answered_anything_but_yes_approves_nothing`, `test_approve_of_a_row_that_changed_while_the_question_stood_approves_nothing` |
| An approval covers its row only; a digest that moves when the lock is taken turns nothing on | `test_an_approval_of_one_row_turns_on_no_other`, `test_a_digest_that_moves_when_the_lock_is_taken_turns_nothing_on` |
| Ends: change, the person's off, off outside, revoke, decline, remove; another run's off is a pause; an unused approval is not ended by the row being off; the page's off ends it | `test_a_change_ends_the_approval`, `test_the_persons_off_ends_the_approval`, `test_an_off_outside_moxi_services_ends_the_approval`, `test_revoke_ends_the_approval_and_leaves_the_row_on`, `test_decline_ends_the_approval`, `test_remove_ends_the_approval`, `test_an_agents_off_is_a_pause_and_the_approval_turns_it_on_again`, `test_an_approval_the_row_has_not_used_is_not_ended_by_the_row_being_off`, `test_the_pages_off_ends_the_approval` |
| Decline refuses the unchanged retry with its words and records nothing new; after remove and add it is only shown; approve clears it; a changed row asks again with the decline's line | `test_a_decline_refuses_the_retry_and_after_remove_and_add_is_only_shown`, `test_a_changed_row_after_a_decline_asks_again_with_the_declines_line` |
| Already running: registered on, nothing changed, reads running without approval; another run's enable of it asks and leaves it on (reading b); the person's add is an approval; not fully on is stored off and left (reading g) | `test_registering_a_running_unit_changes_nothing_and_runs_without_approval`, `test_an_agents_enable_of_a_row_that_is_on_without_approval_asks_and_leaves_it_on`, `test_the_persons_add_of_a_running_unit_is_an_approval`, `test_a_daemon_that_runs_but_does_not_start_at_login_is_stored_off_and_not_stopped`, `test_an_adopted_timer_that_is_off_is_still_wrapped_with_its_key_off` |
| Unreadable definition: refused with its problem, no request | `test_a_unit_whose_definition_cant_be_read_is_refused_with_its_problem` |
| Phrase rule (16 cases), words list, code shape, no shared code | `test_the_phrase`, `test_the_words`, `test_a_code_is_two_different_words_of_the_list`, `test_two_waiting_requests_never_share_a_code` |
| Message: connector identity counts; operator with the person mark counts; not verified, another author, operator without the mark, scoped name not the whole one, sent before, wrong code, negated, other row's code, and so on count for nothing; same second counts; the row changed since the request counts for nothing | `test_a_message_from_the_connectors_identity_approves_and_turns_it_on`, `test_a_message_from_the_operator_with_the_person_mark_approves`, `test_a_message_that_does_not_count_records_and_turns_on_nothing`, `test_a_message_sent_in_the_same_second_as_the_request_counts`, `test_a_message_for_a_request_whose_row_changed_since_approves_nothing` |
| Unknown id, malformed pointer, two ids, no comms, no interface 8, daemon down or slow (exit 75) | `test_an_id_comms_doesnt_hold_is_refused`, `test_a_malformed_pointer_or_two_ids_is_asked_wrongly`, `test_without_comms_a_message_is_refused_with_the_ways`, `test_with_comms_daemon_down_a_message_is_try_again` |
| The agent's own words never approve | `test_the_code_typed_as_an_argument_or_in_the_agents_own_message_approves_nothing` |
| The person's run reads no message (reading p) | `test_where_the_person_runs_it_the_message_is_not_read` |
| States in `show` and `list --json`; module row with no switch and triggered row have none (reading f); reads write nothing | `test_each_state_in_show_and_list_json`, `test_a_module_row_with_no_switch_and_a_triggered_row_have_no_approval_state`, `test_the_reads_write_nothing` |
| Doctor (reading q) | `tests/test_doctor.py`: `test_the_doctor_counts_rows_running_without_approval_and_names_the_first_few`, `test_the_doctor_warns_of_each_row_changed_since_approved` |
| Store step 5; older stores read as no approvals without a byte changed; `declared()` on a step-4 store; an older services refuses a step-5 store | `tests/test_store.py`: `test_a_step_four_store_migrates_to_step_five_keeping_every_row`, `test_an_older_store_reads_as_no_approvals_and_changes_no_byte`, `test_declared_on_a_step_four_store_returns_its_rows`, `test_a_services_before_step_five_refuses_a_step_five_store` |

Removed from `tests/test_cli.py`: the four tests of the older timer fence (it is replaced
by the rule; its cases now live in `test_approvals.py`). `tests/test_acts.py` passes the
person's caller where it turns rows on, since that is what it tests.

## Mutation check

Each change applied alone to the source, then `test_approvals.py`, `test_acts.py`,
`test_cli.py` and `test_store.py` run. Caught (a test failed) for each of:
person() True only (`bool(...)` instead of `is True`); a raise is no; the CLI's caller
from `person()`; approve/decline for the person only; the person's dispatch; another
run's `add --enable` gated; message verified; connector's whole name; the operator's
person mark; sent after the request; same second counts (`<` made `<=`); phrase checked;
negations; phrase directly followed; the row's digest still the request's; change ends
(as reads see it); off outside ends; an unused approval not ended by off; the person's
off ends; another run's off pauses; revoke ends; decline ends; remove ends; decline holds
the retry back. Not caught, and equivalent: dropping the second digest compare in
`_other_on` (`standing.digest == digest.value`), because `settle` has already ended a
standing approval whose digest differs; the compare is kept as a guard. Two tests were
added after the first pass found gaps (an answer other than True; a message for a request
whose row changed since).

## Suites run (Linux, Python 3.12, umask 022)

- Before the change, services without browser tests: 962 passed, 1 skipped (about 10 s).
- After: services without browser tests, `-n 4`: 1109 passed, 1 skipped (the live tier,
  `tests/test_live.py`, which needs `MOXI_TEST_REAL_SUPERVISOR=1`), 10.1 s.
- `pytest -m browser`, `-n 4`, with `PLAYWRIGHT_BROWSERS_PATH` pointing at a folder whose
  build names link to the installed Chromium: 151 passed, 0 failed, 211 s.
- Timing: `tests/test_approvals.py` waits on time (a comms read held past its bound, a
  linked-chat read delayed). It and `tests/test_doctor.py` ran 5 times under `-n 2`:
  177 passed each time (5.57 s, 5.30 s, 5.27 s, 5.68 s, 5.55 s).
- `uv run --locked moxi-dev check --static`: exit 0 (tags, refs, names, ruff, renames,
  release, pronouns, machine, times, reads pass), 327 s. A first run found a test name
  (MX3) and two boolean positional arguments (ruff FBT001/FBT003) in this change; both
  fixed. A later `names` finding (file handles bound as `tin`/`tout`) fixed the same way.
- `uv run --locked moxi-dev check --only lint`: exit 1, from moxi-dev alone: deptry's
  `_wmi` in `packages/moxi-dev/tests/test_kit.py` (known). services: contracts kept,
  deptry clean.
- `tests/test_contract.py` found the first draft's tests importing the core's private
  `moxi.terminal._person`, `_walk` and `_view`; those tests now use only the public
  answer and arguments.

## Manual run through the real command

Throwaway home under a fresh folder outside the repo (`HOME`, `MOXI_HOME`, the four XDG
folders, `PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring`), run with no terminal:

```
$ python -c 'import moxi.terminal; print(moxi.terminal.person())'
False
$ moxi services add nightly --timer --every 30m --enable -- /bin/true
no supervisor on this system, so a service can't be added here
[exit 3]
$ moxi services approve nightly
moxi services approve: moxi services approve is for the operator at their own terminal, and this run is not one (an agent's session, a run with no terminal, a pipe, a unit, or a run Moxi started). Nothing was asked or written.
[exit 3]
$ moxi services decline nightly
(the same, for decline; exit 3)
$ moxi services show nightly
moxi services show: no service is named nightly
[exit 3]
$ moxi services list --json
(every module row; timers and daemons with a switch carry "approval": {"state": "none", ...}, rows with no switch "approval": null; exit 0)
$ moxi services revoke nightly / remove nightly
no service is named nightly
[exit 3]
```

There is no user supervisor here (`systemctl --user` reads offline), so `add` stops
before any approval. The same sequence through the package's fake units (the CLI's
`main`, the person test answering as named):

```
$ moxi services add nightly --timer --every 30m --enable -- /bin/true
services/nightly add
services/nightly added, off
services/nightly is not approved to turn on from here. The operator approves it once.
Put this to them exactly as it stands, block and all:

services/nightly, a timer
  runs:  /bin/true
  when:  every 30m

They can approve in any of these ways:
at their own terminal: moxi services approve nightly

Then run this command again.
[exit 3]
$ moxi services approve nightly   [typed: 'y\n']
moxi services approve: moxi services approve is for the operator at their own terminal, and this run is not one (an agent's session, a run with no terminal, a pipe, a unit, or a run Moxi started). Nothing was asked or written.
[exit 3]
$ moxi services approve nightly   [typed: 'y\n']
services/nightly, a timer
  runs:  /bin/true
  when:  every 30m
Approve? [y/N] services/nightly approved. It is not turned on; this turns it on: moxi services enable nightly
[exit 0]
$ moxi services decline nightly   [typed: 'y\n']
services/nightly, a timer
  runs:  /bin/true
  when:  every 30m
Decline? [y/N] services/nightly declined. A turn-on of it as it stands is refused until you approve it with: moxi services approve nightly
[exit 0]
$ moxi services enable nightly
The operator declined services/nightly on 2026-12-22 05:13. Don't ask again unless they bring it up.
[exit 3]
$ moxi services show nightly
services/nightly
  verdict          off: off
  kind             written timer
  state            inactive
  schedule armed   no
  on/off           off
  command          /bin/true
  schedule         every 30m
  added            2026-12-22 05:13 on linux
  last run         none recorded
  log              journalctl --user -u nightly
  approval         declined by the operator at their terminal at 2026-12-22 05:13
[exit 0]
$ moxi services list --json   (one row here; the store held only it)
[
  {
    "id": "services/nightly",
    "module": "services",
    "name": "nightly",
    "form": "written",
    "kind": "timer",
    "project": null,
    "launches_session": false,
    "flag": false,
    "switch": null,
    "verdict": {
      "state": "off",
      "reason": "off",
      "fix": null,
      "unknown": false,
      "cause": "off"
    },
    "state": "inactive",
    "enabled": false,
    "pid": null,
    "since": null,
    "last_run": null,
    "health": null,
    "approval": {
      "state": "declined",
      "reason": null,
      "request": null,
      "approval": null,
      "decline": {
        "by": "the operator at their terminal",
        "declined": "2026-12-22T05:13:51Z",
        "holds": true
      }
    }
  }
]
[exit 0]
$ moxi services approve nightly   [typed: 'y\n']
services/nightly, a timer
  runs:  /bin/true
  when:  every 30m
  you declined this on 2026-12-22 05:13
Approve? [y/N] services/nightly approved. It is not turned on; this turns it on: moxi services enable nightly
[exit 0]
$ moxi services enable nightly
services/nightly change
[exit 0]
$ moxi services show nightly
services/nightly
  verdict          ok: armed, no run yet
  kind             written timer
  state            active
  schedule armed   yes
  on/off           on
  command          /bin/true
  schedule         every 30m
  added            2026-12-22 05:13 on linux
  last run         none recorded
  log              journalctl --user -u nightly
  approval         approved at the terminal at 2026-12-22 05:13
[exit 0]
$ moxi services revoke nightly
services/nightly: its approval ended
services/nightly is still on, as it was; turn it off with: moxi services disable nightly
[exit 0]
$ moxi services show nightly
services/nightly
  verdict          ok: armed, no run yet
  kind             written timer
  state            active
  schedule armed   yes
  on/off           on
  command          /bin/true
  schedule         every 30m
  added            2026-12-22 05:13 on linux
  last run         none recorded
  log              journalctl --user -u nightly
  approval         running without approval
[exit 0]
$ moxi services remove nightly
services/nightly remove
services/nightly removed
[exit 0]
```

## Readings a to s, as decided

- a. The check acts on an explicit caller argument. The CLI reads `person()` once per
  command; the page passes its own caller (the only change in `pagehandlers.py`). Minor;
  forecloses nothing.
- b. Another run's `enable` of a row that is on without approval takes the request path
  and leaves it on. Minor.
- c. Several IDs are judged one by one; the exit is the worst. Minor.
- d. `start` and `restart` are unchanged. Minor.
- e. A module switch that covers several units: digest and block cover all, sorted, the
  asked row first; pause and off are recorded for each approved row the switch covers.
  Minor.
- f. A module row with no switch, and a triggered row, have approval state null;
  `approve`, `decline` and the doctor leave them out (refused with the switch's reason).
  Minor.
- g. Another run's adopted `add` of a unit not fully on stores it off and leaves the unit
  as it is; a systemd timer is still wrapped, its key off. Minor.
- h. `launches_session` is in an adopted row's digest. Minor.
- i. The block names environment variable names, not values; the digest covers values;
  the rest of the definition in short lines after `when:`. Minor.
- j. A pause is any non-person `moxi services disable`; the page's Disable ends the
  approval. Minor.
- k. "Reads off" means the flag, the wrapped key, the module switch, or the supervisor
  reading it not enabled; an unreadable state ends nothing. Minor.
- l. An approval not used yet is not ended by the row being off. Minor.
- m. A decline holds back the retry only for the row given; after remove and add it is
  only shown in the block; the person's approve or enable clears it. Minor.
- n. An apostrophe of either shape is dropped and joins the word; other punctuation
  parts words. Minor.
- o. "After" compares instants; the same second counts. Minor.
- p. From the person's run `--approved` is not needed and the message is not read. Minor.
- q. The doctor: one `warn` row `approvals` counting and naming the first three; one
  `warn` per changed row; no `fail`. Minor.
- r. A yes to install questions is not read as an approval. Minor.
- s. The person's approval is recorded only when the turn-on succeeded. Minor.

Other decisions:

- A written row with no working directory has no `in:` line in its block (the unit has
  none to show). Minor; the digest still covers `cwd`.
- `--approved` with a message comms can't read (no comms, no interface 8) is refused with
  the terminal way only, since the chat way needs comms. Minor.
- The tests of who is the person go through `moxi.terminal.person()`'s answer and its
  public arguments only (the services contract check refuses the core's private names);
  the core's own tests cover its parts. The agent-session test passes a public `Run`
  with claude's tool mark and a pseudo-terminal on both streams; it is skipped where
  `os.openpty` is missing (Windows). Minor.
- Code words: a list of 303 plain words with homophones and rhymes taken out. Minor.

## Deploy

`moxi install services` moves the store to schema version 5. A services from before this
refuses a version 5 store, so every machine that shares a Moxi home needs the new
services. After the move every row that is on reads as running without approval, and
`moxi doctor services` warns of them in one `approvals` row until the operator approves
each at their own terminal (`moxi services approve ID`).

## Owed by the lead

- Windows and macOS runs of `tests/test_approvals.py`, `test_cli.py`, `test_acts.py`,
  `test_store.py`, `test_doctor.py`, `test_page.py`, `test_page_act.py`,
  `test_page_feed.py`, with `conftest.py` and `fake_units.py`.
- Live scenarios on Linux, macOS and Windows: an agent's `add --enable` refused; an
  agent's `approve` refused; the person's `approve` with `y`; the agent's `enable` then
  goes on; agent `disable` then `enable` needs no new approval; the person's `disable`
  then the agent's `enable` asks again; the same for a daemon.
- A live linked chat on a phone: the message `approve <code>` and
  `enable ID --approved comms:<id>`.
- The deploy above.

## Design misfits

None found: every rule above held in the build, and no rule needed bending.
