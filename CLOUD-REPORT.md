# Cloud report

effort: high

Start commit: `9d93acdc606f27279f0780107da40695e95cdb55`. Build commit: `45a89bc9e974a5822145b6fee91c0badc9ba44bd`
on `claude/cloud-sg-b10-approval-watch`. Only `packages/services` changed.

## What was built, file by file (24 files: over the ~15 guide)

There are more files than the guide says because the work touches every place an approval
ends (acts, approvals, cli), the store, the doctor, the guard, the landing step and the
units declaration. It also adds two new modules, two new test files and a test kit. None
of these could be merged without putting unrelated code together.

- `src/moxi_services/store.py`: a sixth step (5→6 in one step). It rebuilds `approvals`
  so `way` may also be `install`, and adds `block` and `units` (per-unit digests). It adds
  `requests.asker`, plus the tables `messages`, `marks`, `holds`, `told`, `taken`, `notes`,
  `watch` (one row: name, seen, checked) and `ring` (one row). The step picks the watch's
  name: `approvals`, or the first free `approvals-N` when a user row has the name. It adds
  dataclasses and readers/writers for each. Reads of a v5 store give no message, mark,
  hold, note or watch, and never write. There is an injectable `store.clock`.
- `src/moxi_services/told.py` (new): what the operator is told and how. The texts are all
  in one place (changed, off outside, unapproved, removed, found at landing, watch back,
  joined). Each ends "This message is not an approval of anything." and gives the code
  only as "Its code is …". There are no words of an approval and no page. It has `owe`
  (called inside the end's transaction) and `deliver`: it joins several owed messages,
  mails through comms' teller as `services`, key `("approval", id, "try-n")`, no expiry,
  with the try logic, an agent copy `("approval-agent", id, "try-n")` and a ring loop
  under `approvals-ring.lock` (timeout 0). Delivery never raises. Page functions:
  `unheard()`, `mark_heard(id, by)`, and `watch.running_unapproved()`.
- `src/moxi_services/watch.py` (new): the watch's run-time declaration (`EVERY=15m`, no
  switch, declared while any approval, mark or unheard message exists) and the console
  script `moxi-services-approvals`, through `moxi.paths.script`. `run_pass` does one pass:
  - finishes marks, delivers, and calls `acts.settle_seen`;
  - settles each approved row (by the watch) and takes a yes typed at install;
  - tells once of what runs without approval (unregistered armed timers included);
  - delivers again and records `checked`/`seen`.

  `keep_unit` is used by changing commands: it writes the unit when missing, enables it
  when off, tells only when the store says the watch had been written, and removes it
  when nothing needs it. A pass never removes its own unit. `after_command` never raises.
  `land` is the install step: its reads are time-limited and it takes no lock that
  install waits for.
- `src/moxi_services/approvals.py`: what counts as changed:
  - `read_digest` differs; or
  - for timers services or a module writes, `units.program(ref)` is readable and differs
    from `written().program`; or
  - for a module timer, `written().digest` differs from the digest the approval covered.

  A read failure or a missing record is no change. `settle` writes, in one transaction,
  the end, the owed message, a waiting request (services' own, asker `services`) and the
  mark (`to turn off` for a timer on, `to hold back` for an adopted daemon). A
  `Caller.asker` kind is now recorded on requests. An install yes counts as approved for
  the exact digest, through `written(module,name).person`, for every unit of a module row.
  `refusal` adds the "no chat" sentence when the chat isn't linked.
- `src/moxi_services/acts.py`:
  - `_settle` / `finish_marks` turn off or hold back; a timer turned off prints "Moxi
    turned off … because it changed".
  - `units.hold` is released when the row is approved and turned on, or removed.
  - It refuses the watch's own reserved name, and refuses disable/stop/remove of the watch
    from a run that isn't the operator's.
  - A removal by another run of an approved row tells the operator.
  - Adopting a unit already on records "registered while running".
  - New: `note(ident, pointer, by)`.
- `src/moxi_services/cli.py`: the `note ID --approval PTR` verb. `show` and `list --json`
  give `note`. Every changing verb delivers before and after its work, through
  `watch.after_command`, with lines on stderr. It never changes the exit code.
- `src/moxi_services/doctor.py`: one `fail` row per unheard message ("the operator hasn't
  been told that SUBJECT"), and an `approval watch` fail row while something is approved
  and the watch is missing or off.
- `src/moxi_services/schedule.py`: the guard refuses the raw forms that stop the watch's
  unit, with one sentence (`WATCH_REFUSAL`):
  - `systemctl --user stop|disable|mask|kill|edit|revert|set-property`
  - `launchctl unload|bootout|disable|remove|kill`
  - `schtasks /delete`, `/end`, `/change … /disable`
  - `Disable-`, `Unregister-` and `Stop-ScheduledTask`

  The name is read at hook time from the store; with no store nothing is refused. The
  prefilter grows only by a part that needs `services[-.]approvals` in the command.
- `src/moxi_services/lifecycle.py`: `setup` runs `watch.land` after migrating. It records
  one message for unapproved on-rows and unregistered timers, marks them told, and makes
  the store only when needed. It never mails, rings or turns anything off.
- `src/moxi_services/rows.py`, `units.py`: the watch is one of services' own rows and units
  while it is declared.
- `src/moxi_services/module.py`, `guards.py`: docstrings.
- `pyproject.toml`: console script `moxi-services-approvals`.
- `README.md`: the approvals section now says what is told, when (at once from a command,
  else up to 15 minutes later), how it is delivered, and what isn't seen. The sentence
  "a changed row stays as it is" is gone. The watch, `note` and the doctor rows are
  described. `CHANGELOG.md`: a bullet at the top of `## Unreleased`.
- Tests: `tests/told_kit.py` (new: an injected clock, a fake teller, helpers),
  `tests/test_told.py` (new), `tests/test_watch.py` (new); `tests/fake_units.py` gains
  `written` records, `program`, `hold`/`release`; `tests/conftest.py` patches
  `told._comms`/`told._identity` and `watch.units`.

## Each test the design lists, and where it is

`test_told.py`:
- End recorded by each path (enable, disable, alert pass, watch, remove by another run)
  leaves one owed message and the right mark:
  `test_an_end_by_each_path_leaves_one_owed_message_and_the_right_mark`. The printed
  turn-off: `test_a_change_found_by_enable_prints_that_it_turned_the_timer_off`.
- Operator's own off/remove/decline, an agent's pause/resume, and revoke leave none:
  `test_the_operators_own_acts_an_agents_pause_and_resume_and_revoke_tell_nothing`.
- A stop after each step, finished next run with one mail and no timer left on:
  - `test_a_stop_before_the_turn_off_is_finished_by_the_next_run`
  - `test_a_stop_after_the_mark_and_before_the_delivery_mails_once_at_the_next_run`
  - `test_a_stop_after_the_try_is_recorded_and_before_the_teller_calls_it_again_with_the_same_key`
  - `test_a_stop_between_joining_and_mailing_leaves_one_owed_message_mailed_next`
- Several owed at once: `test_several_owed_at_once_go_in_one_mail_and_one_ring`.
- Two runs delivering at once: `test_two_runs_delivering_at_once_give_one_mail_and_one_ring`.
- Comms down past an hour, then back:
  `test_comms_down_past_an_hour_then_back_gives_a_second_try_and_one_mail`.
- A try that may have gone: `test_a_try_that_may_have_gone_is_mailed_and_never_sent_again`,
  plus `test_a_try_the_teller_still_owns_is_asked_to_try_again` (retry_told).
- Ring too soon, failed, off, then accepted: `test_the_ring_too_soon_failed_off_then_accepted`.
- Comms absent (stays owed, doctor fail row text):
  `test_without_comms_the_message_stays_owed_and_the_doctor_fails`.
- Agent copy, and none for old requests:
  - `test_the_agent_that_asked_under_a_comms_name_gets_a_copy_under_its_own_key`
  - `test_a_request_from_before_the_askers_kind_was_kept_gets_no_copy`
- Page functions: `test_the_page_reads_the_unheard_messages_marks_one_heard_and_lists_the_unapproved`.
- No message text passes `phrase_approves` (every text × names × codes):
  `test_no_text_of_a_message_passes_the_approval_phrase`. No text names the page:
  `test_no_text_names_the_services_page`. A mail quoted back by an agent approves nothing:
  `test_the_mail_quoted_back_by_an_agent_approves_nothing`.

`test_watch.py`:
- The first approval starts the watch: `test_the_first_approval_starts_the_watch`.
- The watch disabled/stopped/removed by an agent is refused:
  `test_the_watch_disabled_by_an_agent_is_refused[disable|stop|remove]`.
- Found missing / found off (back on, told):
  `test_the_watch_found_missing_is_written_again_and_told`,
  `test_the_watch_found_off_is_enabled_and_told`. A pass never removes its own unit:
  `test_a_pass_never_removes_its_own_unit_and_the_next_command_does`.
- A user's row named `approvals`:
  `test_a_users_row_named_approvals_keeps_its_name_and_the_watch_takes_the_next`.
- An approved timer found off: `test_an_approved_timer_found_off_is_told`. One removed by
  an agent: `test_an_approved_timer_removed_by_an_agent_is_told`.
- A pass on its own, on and off outside with one pass between, for each form:
  `test_an_on_and_an_off_outside_with_one_pass_between_end_the_approval[written|adopted|wrapped|module]`.
  The `adopted` case is an adopted daemon. An adopted timer on Linux is the `wrapped`
  case, and a row adopted for another OS isn't read on this host, so the
  non-Linux-adopted-timer case is owed to macOS.
- The change of each form:
  - written timer: `test_a_written_timer_that_changed_is_turned_off_and_told` and
    `test_a_written_timer_whose_unit_starts_another_program_is_turned_off`; no change on a
    failed read: `test_a_program_that_cant_be_read_or_a_missing_record_is_no_change`
  - adopted timer: `test_an_adopted_timer_that_changed_is_turned_off_and_told`
  - behind a settings switch: `test_an_adopted_timer_behind_a_settings_switch_that_changed_is_turned_off`
  - module timer and the module's own daemon left alone:
    `test_a_module_timer_written_anew_is_turned_off_and_its_daemon_left_alone` and
    `test_a_module_daemon_that_changed_is_left_alone`
  - adopted daemon on each supervisor:
    `test_an_adopted_daemon_that_changed_keeps_running_and_its_new_version_is_held[systemd|launchd|schtasks]`
- A held install (nothing ends): `test_a_held_install_ends_nothing`.
- A held daemon, then approved and enabled (released, on, approval stands at the next pass):
  `test_a_held_daemon_approved_and_enabled_is_released_and_its_approval_stands`. Also
  `test_a_hold_that_fails_keeps_its_mark_for_the_next_run` and
  `test_removing_a_held_daemon_releases_it`.
- Yes and No at install, through a real `unit-writes.json` read by `moxi.units.written`
  and pinning no question text: `test_a_yes_at_install_approves_and_a_no_does_not[True|False]`,
  `test_a_yes_at_install_is_taken_once`.
- Landing:
  - with rows on: `test_landing_on_a_machine_with_rows_on_records_one_message_and_approves_nothing`
    (also the second run, nothing new)
  - no store and one unregistered timer: `test_landing_with_no_store_and_one_timer_no_row_holds_makes_the_store`
  - no store and only the system's own timers: `test_landing_with_no_store_and_only_the_systems_own_timers_makes_nothing`
  - supervisor unreadable: `test_landing_with_a_supervisor_that_cant_be_read_says_so_and_goes_on`
- Store:
  - a v5 store read without the step (`declared()` gives rows, no approvals, bytes
    unchanged): `test_a_version_5_store_reads_with_no_message_mark_or_watch`
  - 5→6 with rows of every kind: `test_the_step_from_5_to_6_keeps_every_row`
- Doctor watch row: `test_doctor_fails_while_something_is_approved_and_the_watch_is_missing`.
- Note: `test_note_puts_a_pointer_beside_a_row_and_approves_nothing`.
- Guard:
  - each raw form refused on the watch's unit, on `approvals-2` too:
    `test_the_guard_refuses_each_raw_stop_of_the_watch[approvals|approvals-2]`
  - the name read at the call, and a home-tagged unit:
    `test_the_guard_reads_the_watchs_name_at_the_call_and_a_tagged_unit_too`
  - the same forms on another unit pass and never reach the judge:
    `test_the_same_forms_on_another_unit_pass_and_never_reach_the_judge`. The forms the
    guard already read for any timer (`systemctl edit|revert|set-property`,
    `schtasks /change`) still reach the judge as before, and are left out of the
    no-reach check.
  - no store, nothing refused: `test_with_no_store_the_guard_refuses_nothing`.

All tests use fake units, a fake comms teller and an injected clock. None starts a unit,
a `claude` or a comms daemon.

## Existing tests changed, and why

- `test_approvals.py::test_the_refusal_word_for_word`: the refusal adds the "Moxi can't
  reach your chat from here…" line when the chat isn't linked.
- `test_approvals.py::test_a_change_ends_the_approval` (module form): a module's own
  daemon is now left alone, so it reads changed and its approval stands.
- `test_approvals.py::test_registering_a_running_unit_changes_nothing_and_runs_without_approval`:
  it now also expects services' own request (asker `services`) and one message.
- `test_cli.py::test_list_json_shape`, `test_show_json_has_the_row_and_its_runs`: `ROW_KEYS`
  gains `note`.
- `test_store.py`: `APPROVAL_TABLES` gains the new tables (in the step-two→three test). The
  step-four test was renamed `test_a_step_four_store_migrates_keeping_every_row`, and now
  expects VERSION 6.

The alert pass, page and schedule guard suites are otherwise unchanged and pass.

## Suites

- services, without browser tests (`-n 4`): **1607 passed, 1 skipped**, 42.7 s wall.
- services browser tests (`-m browser`, `-n 4`): **153 passed**, 5 m 01 s. This needed
  `PLAYWRIGHT_BROWSERS_PATH` pointed at a scratch folder that symlinks the installed
  1243 build as 1248. Without it, all 153 error with the known version mismatch.
- `test_told.py` + `test_watch.py` 5× under `-n 2`: 81 passed each time (5.5, 6.0, 6.9,
  6.2, 5.9 s). They have no real waits: the ring lock and the hour gaps use the injected
  clock and a held lock.
- `moxi-dev check --static` from the repo root: **exit 0**. On the first run it found
  FBT001/2/3 in my files, a `renames` leftover (`ContextVar.set` in acts.py, now a
  thread-local) and a `times` finding (a `{when}` column name in an f-string, renamed).
  All are fixed.
- `moxi-dev check --only lint`: exit 1, only the known deptry `_wmi` in
  `packages/moxi-dev/tests/test_kit.py`. services passes.

Failures seen along the way and their causes are all fixed. They were keep-sorted order,
a keyword clash in `_set_if`, a default argument bound at def time (`identity`), and the
14 existing tests above, changed for the reasons given.

## Scan

`moxi publishing scan --ci --rev HEAD --from 9d93acdc…`: **exit 0**, no hits. I also read
my own diff for home paths, machine names, user names, tokens and keys, and found none.

## Decisions

- Minor: messages name only the terminal way (`moxi services approve NAME`, at the
  operator's own terminal) and the code ("Its code is …"). They never put "approve" next
  to a code, and every text ends with a negation, so no text passes `phrase_approves`.
  This forecloses nothing.
- Minor: the page's own off and removal tell nobody, as read. The page is never named; the
  messages point to `moxi services list` / `moxi services show`.
- Minor: a request recorded by a settle is services' own (asked_by "moxi services, for the
  new version", asker `services`). When an agent asks for the same row, it is replaced by
  the agent's. An agent copy goes only to an asker of kind `comms`.
- Minor: a written daemon that changed (which only a hand edit of the store can cause) is
  told, not held. `declared()` writes the edited row anyway.
- Minor: legacy module approvals without per-unit digests compare the write record's `at`
  with the approval's `given`.
- Minor: what runs without approval and is found by a pass is told once per row and
  digest (`told` table). This is the same rule as landing.
- Minor: an install yes for a module timer with no switch is not approvable, because
  `applies` is False there as before. A module row needs the flag for each of its units.
- Major (says what isn't seen, does not foreclose): hand edits that stay unseen are a
  written unit's schedule and environment lines (only its program is compared), and any
  setting that changes what an approved timer does (one README sentence).
- Not added, though unasked restrictions could have been: nothing refuses a page act on
  the watch; teardown is unchanged (the core removes the watch's unit with the module).
- The two doctor `fail` rows are read by the alert pass, so the queue owner is alerted for
  each unheard message ("the operator hasn't been told that …") and for a watch found off
  or missing while something is approved. Each is reminded daily until it clears, like
  any other failing row.

## Owed on Windows and macOS

One command, from `packages/services`:

```
uv run --locked pytest -q -n 2 tests/test_told.py tests/test_watch.py tests/test_approvals.py tests/test_cli.py tests/test_store.py tests/test_doctor.py tests/test_schedule.py
```

Unsure ones:
- `test_an_on_and_an_off_outside_with_one_pass_between_end_the_approval[wrapped]` and
  `test_an_adopted_timer_behind_a_settings_switch_that_changed_is_turned_off` skip off
  Linux.
- The guard's `launchctl`/`schtasks`/`ScheduledTask` forms read paths with backslashes;
  check `test_the_guard_refuses_each_raw_stop_of_the_watch` on Windows.
- The ring lock (`files.lock(timeout_s=0)`) on Windows:
  `test_two_runs_delivering_at_once_give_one_mail_and_one_ring`.

## Owed real-machine checks (throwaway `MOXI_HOME`, a harmless timer)

1. On Linux, macOS and Windows: `export MOXI_HOME=$(mktemp -d)`, `moxi install services`,
   `moxi services add tick --timer --every 30m -- true`, then at your terminal
   `moxi services enable tick`. Expect `moxi services list` to show `services/approvals`.
   Expect the unit (`moxi-services-approvals.timer` / its launchd plist / `\Moxi\`
   task) to be armed. Then `moxi-services-approvals` once: it should exit 0 with no
   output and no message.
2. Changed timer: edit the stored row, or `moxi services remove tick` and re-add it with
   another `--every` under a hand-edited unit, then run `moxi-services-approvals`. Expect
   the timer disabled, `moxi services show tick` "ended (changed)", and
   `moxi doctor services` failing "the operator hasn't been told that services/tick
   changed…" until comms delivers.
3. Hold and release on a real daemon (systemd): adopt a user service with
   `--enable`, approve it, change its `ExecStart`, run a pass. Expect the process still
   running and `systemctl --user cat` showing the held definition. Then
   `moxi services approve NAME && moxi services enable NAME`: expect it released and
   restarted on the new version.
4. One real message with a ring: with comms running and a linked chat, step 2 should give
   one comms mail from `services` and one chat line, "a message about your timers is in
   your comms mail (check_messages)". The next pass gives nothing new.

## Deploy steps

`moxi install services` moves the store to version 6, records one message for what
already runs without approval, and writes the watch when it is needed. After that, an
older moxi-services refuses the store (schema 6), so roll back only with a store backup.
The console script `moxi-services-approvals` comes with the package.

## Things the lead must know

- 24 files, not ~15, for the reason given at the top.
- Until a `moxi services` command runs, or a pass, a changed timer keeps running for up to
  15 minutes.
- Lint exits 1 only for the known `_wmi`. Browser tests need the symlinked browser folder
  in this container.
