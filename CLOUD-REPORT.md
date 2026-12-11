# Cloud report: services lists its own alerts timer as a module row

Start commit: 459cdaa39a3ddaa7995ddb368cf69d1190374a45
Branch: claude/cloud-da-b4-doctor-alerts-services-own-rows
Build commit: 1e57cb2d1 (one commit, last line `[skip ci]`)

## What was built, file by file (all under packages/services)

- `src/moxi_services/rows.py`: new `own_units()` -> `{name: kind}` from services'
  loaded announcement's static `DAEMONS`/`TIMERS` (never `moxi.units.declarations`),
  added to `__all__` beside `is_user`. `module_rows` no longer skips services: it lists
  `_entries("services", found.daemons, found.timers)` (static tables only), so
  `services/alerts` (timer, switch `alerts.enabled`, every 15m) is a module row; the
  `UNITS_FROM` rows never are. Module docstring and `module_rows` docstring fixed.
- `src/moxi_services/acts.py`: `resolve` reads the store only when the name is not one
  of `own_units()`, else the module row. New private `_refuse_own_name` ("alerts is
  services' own timer; choose another name", `Refused`, exit 3), called right after
  `rows.check_name` at the head of `_add_written` and `_add_adopted`. `_remove_body`
  reads a stored row by name first for a `services/<name>` id, so `remove` alone reaches
  a shadowed stored row; with none stored it falls to `resolve` and the module row's
  "comes with its module" refusal (fix `moxi uninstall services`). `_no_unit_here` gives
  a reason for a written row under an own unit's name (see decisions), so its remove
  plans nothing and just forgets the row.
- `src/moxi_services/alerts.py`: `failing_views` skips the view of the module row
  `services/alerts` (module `services`, name `TIMER`) via a small `_is_pass`; every other
  `last-run` view is told as before. `_all_rows` drops a stored row named as an own unit.
  Module docstring updated.
- `src/moxi_services/doctor.py`: a stored row named as an own unit gets
  `warn` "a stored row named alerts is hidden by services' own timer services/alerts",
  fix `moxi services remove alerts`, in place of its verdict row; other rows keep their
  verdicts; store count and project-key rows unchanged; no row for the module row.
  Docstring updated.
- `src/moxi_services/cli.py`, `src/moxi_services/pagehandlers.py`: one-line filter of
  shadowed stored rows in `cli._all_rows` and `pagehandlers.every_row` (these two are
  past the design's file list for that reason only: rows are keyed by id in the state and
  verdict reads, and the shadowed row has the module row's id).
- `README.md`: "Three kinds of row" names `services/alerts` and that `alerts` is taken;
  "Alerts" says list shows it, enable/disable set `alerts.enabled`, silence counted, crash
  told once, add refuses the name, a stored row is hidden, warned by doctor, removed by
  `remove alerts`.
- `CHANGELOG.md`: one Unreleased entry. Version unchanged.

## Tests added

- test_rows.py `test_services_own_timer_is_a_module_row_and_its_written_rows_are_not`
  (rewrites the old "never module rows" test): module_rows gives `services/alerts`
  (module/timer/alerts.enabled/15m), no user row, a stored written row is not a module
  row, `module_rows(["services"])` is exactly `[services/alerts]`.
  `test_own_units_names_services_own_timer_only`: `own_units() == {"alerts": "timer"}`
  even with a written row stored.
- test_acts.py `test_services_own_timer_is_a_module_row_by_either_id`: resolve of
  `services/alerts` and `alerts` gives the module row.
  `test_services_own_timer_is_turned_on_and_off_through_its_switch`: enable/disable set
  `alerts.enabled` true/false through `moxi.config.set_value` (recorded as the existing
  module-row switch tests do), no unit acts.
  `test_add_refuses_services_own_timers_name_before_storing_anything[written|adopted]`:
  exit 3, the exact line, no store file, no row, no fake-units call at all.
  `test_a_stored_row_named_as_services_own_timer_is_hidden_but_for_remove`: with a stored
  written `alerts`, resolve and disable reach the module row (store flag untouched);
  remove removes the stored row, plans/applies nothing, switch set no further; a second
  remove is refused, "services/alerts comes with its module", fix `moxi uninstall services`.
  `test_a_stored_adopted_row_named_as_services_own_timer_is_removed_as_adopted`.
- test_cli.py `test_list_and_show_give_services_own_timer_not_a_stored_row_of_its_name`:
  `list --json` shows `services/web` and the module row `services/alerts` only; `show
  alerts --json` is the module row.
- test_doctor.py `test_a_stored_row_named_as_services_own_timer_warns_in_place_of_its_verdict`:
  one `services/alerts` row, the warn with the exact text and fix; other rows keep
  verdicts; store count unchanged ("2 rows").
- test_alerts.py `test_the_pass_reads_services_own_timer_and_tells_its_crash_once`: real
  `_all_rows` includes `services/alerts`; over five passes with its run line exit 1 and a
  written timer's exit 2, the failing set is exactly `services alerts pass` and
  `services services/nightly last run` (no `services services/alerts last run`); both
  timers reach the silent count.
- test_declared.py `test_services_own_timer_is_no_written_row_the_core_reads`:
  `units.declared()` gives only the stored written row, no `alerts` timer.

## Pinned tests updated for the new module row

- test_rows.py: `test_module_rows_list_each_modules_daemons_and_timers`,
  `test_a_module_timer_keeps_its_declared_times_and_days`,
  `test_module_rows_include_run_time_entries_and_leave_out_rejected_ones`,
  `test_a_failing_units_from_keeps_the_static_rows_and_is_a_problem`,
  `test_a_module_that_wont_load_is_skipped`.
- test_page.py: `test_a_moxi_daemon_stopped_by_hand_reads_stopped_and_counts_as_a_warning`,
  `test_rows_lists_every_row_with_its_verdict_and_state`,
  `test_has_settings_is_true_for_a_module_row_whose_module_has_settings`,
  `test_a_settings_schema_that_cannot_be_read_gives_no_settings`.
- test_page_feed.py: `test_the_first_event_is_every_row_and_a_change_comes_at_the_next_tick`,
  `test_a_gather_while_an_act_holds_the_core_lock_past_the_wait_shows_the_last_read`
  (new constant `ALERTS`).
- test_page_slots.py: `test_the_rows_mark_slots_server_as_the_one_that_ends_the_slots`.
- test_cli.py needed no pinned change (its `list` module-row test reads by id).

## Suites run

- packages/services whole suite (browser tests included; they ran and passed here):
  921 passed, 1 skipped (test_live.py live tier, needs MOXI_TEST_REAL_SUPERVISOR=1),
  0 failed, 9.1 s (-n 4).
- New tests five times under -n 2 (none waits on time, a process or a socket; the pass
  test injects its clock): 45 passed each run, 2.5-3.5 s.
- ruff on touched files: clean. `moxi-dev check --only` refs, names, ruff, renames,
  pronouns, machine, times, lint for packages/services: all exit 0.

## Failures and causes

None. Sandbox notes: git needed `safe.directory` after chowning the checkout to the
test user; `moxi-dev check --only lint` needs `uv` on PATH.

## Decisions the design left open

1. (minor) Removing a shadowed *written* row plans no unit. The existing written removal
   calls `units.plan("services", only=[name])` and then reads the row's unit by
   `("services", name)`; for `alerts` both hit services' own declared timer
   (`moxi-services-alerts`), so remove would converge the core's timer and then report
   "its unit is still there" forever. `_no_unit_here` now returns a reason for a row named
   as an own unit, so `_remove_written` takes its existing "no unit here" branch: the row
   is forgotten, the timer's unit and `alerts.enabled` are left alone. Adopted and wrapped
   rows go through their removal unchanged (no namespace collision). Forecloses nothing.
2. (minor) The add refusal lives in acts.py (`_refuse_own_name`) so rows.py gains only the
   one helper `own_units()`.
3. (minor) In the doctor, shadowed rows' warns follow the verdict rows rather than taking
   the stored row's place in order.
4. (note) `lifecycle.teardown` still counts a shadowed written row as a service "you
   added" and refuses `moxi uninstall services` until `moxi services remove alerts`,
   which now works. Left unchanged (not in scope).
5. (note) 17 files changed: the brief's 11, plus cli.py, pagehandlers.py and the three
   page test files the brief named as pinned tests. One package.

## Deploy steps

None: no store step, no setting, no directory, no default change.

## Before the local checks

- The build commit's message ends with the attribution lines, then `[skip ci]` as its
  last line.
- Scan (`moxi publishing scan --ci --rev HEAD --from 459cdaa39...`): the first run
  exited 3 with one hit, "message line 21, session-link: Claude-Session: <session url>"
  in the build commit's message (the attribution trailer). That line was dropped from
  the message (Co-Authored-By kept, `[skip ci]` last), and the rerun exited 0 with no
  hits. My own read of the diff found no home path, machine or user name, token or key.
