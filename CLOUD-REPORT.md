# Cloud report: adopted timers record a schedule

## Start commit

`f35646caf5fc5c14f226dd2af95245cd200480ea` (the first parent of `origin/ci/queue-f35646caf5fc-444`), as asked.
Branch: `claude/cloud-da-b5-doctor-alerts-adopted-schedule`. Build commit: `0a03670d73865f375a99512516d90330b015e910`.

## What was built, file by file (packages/services only)

- `src/moxi_services/store.py`: schema step 3, SQL text: `CREATE TABLE services_next` with every column, default and check of step 1, except the schedule check, which becomes two checks:
  `CHECK (form = 'adopted' OR kind = 'daemon' OR every IS NOT NULL OR at IS NOT NULL)` (a written timer has a schedule) and
  `CHECK (kind = 'timer' OR (every IS NULL AND at IS NULL))` (a daemon has none); an adopted timer may have one. Then `INSERT ... SELECT` of every column by name, `DROP TABLE services`, `ALTER TABLE services_next RENAME TO services`. `READS = frozenset({1, 2, 3})`; `VERSION` is 3 from `len(STEPS)`. An older services reading a step-3 store raises `TooNew` (version > its VERSION), as before.
- `src/moxi_services/rows.py`: `check_fields`' adopted branch refuses only `argv` and `cwd` now. An adopted timer with any schedule field goes through `check_schedule` (so `--days` without `--at`, both `--every` and `--at`, and `--every 25h` stay refused); an adopted daemon with one gets "a daemon takes no schedule; add --timer for a timer". Docstrings of `check_schedule`, `schedule_text` and `check_fields` say "a timer's schedule", not "a written timer's".
- `src/moxi_services/acts.py`: `add_adopted` and `_add_adopted` take `every`, `at`, `days`; `fields` stores them, `at` normalised by `rows.schedule_at`. Nothing else in `_add_adopted` changed (the `probe` row now carries the schedule too, which is harmless).
- `src/moxi_services/cli.py`: with `--unit`, only `--cwd` and `-- ARGV` are refused; `--every`, `--at`, `--days` pass to `acts.add_adopted`. `--every`'s help says that with `--unit` the schedule is the one the unit already runs on, recorded for the silence count and not written into the unit; `--at`'s help says it is recorded as `--every` is.
- `src/moxi_services/pagehandlers.py` (not in the brief's list; see decisions): `/api/add`'s adopt path passes `every`, `at`, `days` to `acts.add_adopted`. Without this, `check_fields` would now accept a schedule on the page's adopt and the act would drop it silently.
- `README.md`: the adopt usage line shows `[--timer [--every N | --at TIME[,TIME...] [--days mon,...]]]`, and a paragraph says what a recorded schedule does, that it is never written into the unit, that a wrong one skews only that row's count, and that `remove` and `add` again change it.
- `CHANGELOG.md`: one Unreleased entry. No version bump (the package's other entries sit under Unreleased with the version unchanged).

`silence.py` is unchanged: `silence.timers` already reads `period_s(row.every, row.at, row.days)` for a wrapped row. `show` already printed `rows.schedule_text(row)` for any user row, and the page's `schedule` field did too; `_timing` stays None for adopted rows.

## Tests added

- `tests/test_rows.py`
  - `test_an_adopted_timer_may_record_the_schedule_its_unit_runs_on` (4 cases: none, every, at, at+days).
  - `test_an_adopted_rows_schedule_out_of_place_is_a_usage_error` (7 cases: a daemon with `every` or `at`, `days` without `at`, `every`+`days`, `every`+`at`, `every 25h`, `cwd`).
- `tests/test_store.py`
  - The out-of-shape list drops `adopted(every="5m")`, which is now valid, and adds an adopted daemon with `every`, an adopted timer with `days` only, and one with both `every` and `at`.
  - The SQL-check list adds an adopted daemon with `every`, an adopted timer with `every`+`at`, and one with `days` and no `at`.
  - `test_an_adopted_timer_stores_the_schedule_its_unit_runs_on_or_none`.
  - `test_a_step_two_store_migrates_to_step_three_keeping_every_row`: a store migrated by `STEPS[:2]` with written daemon/timers and adopted timer/daemon rows, with every column set. It is read before migration (still at version 2, nothing written), migrated, and the rows are equal after. The tables are only `module_stops` and `services`. An adopted timer with a schedule, and one with none, then store. A written timer with none, and an adopted daemon with one, are refused by the SQL check.
  - `test_a_services_before_step_three_refuses_a_step_three_store`: `TooNew` on read and on write with VERSION 2.
  - `test_a_version_one_store_migrates_to_step_two_on_a_write` now asserts `== store.VERSION` (it asserted `== 2`).
- `tests/test_acts.py`
  - `test_adopt_a_timer_records_the_schedule_its_unit_runs_on` (Linux, 3 cases: `every`; `at` given as `8:00 AM`, stored `08:00`, with `days`; none). The only unit write is the gate's wrap.
  - `test_adopt_a_daemon_with_a_schedule_is_a_usage_error` (2 cases): exit 2, nothing stored, no supervisor call.
- `tests/test_cli.py`
  - `test_adopting_a_timer_records_the_schedule_its_unit_runs_on`: `add pulse --unit pulse.timer --timer --at 08:00,09:00 --disable` and `... --every 5m --disable` store the schedule, and `show` prints it on its `schedule` line.
  - `test_adopting_with_a_schedule_out_of_place_exits_2`: an adopted daemon with `--every`, and `--days` without `--at`, exit 2 and store nothing.
- `tests/test_silence.py`
  - `test_an_adopted_wrapped_timer_is_counted_by_its_recorded_schedule`: rows come from the store and go through `silence.timers`. The Linux adopted timer with `every 5m` is counted. The one with no schedule is left out, and so is a win32 adopted timer with `every 5m`, which isn't wrapped. With the count's own gaps as the fake clock, the counted timer is not silent at 45 min (3 periods, under an hour) and is written silent, key `silent services/pulse`, at 1 h.
- `tests/test_page.py`
  - `test_rows_shows_an_adopted_timers_recorded_schedule_and_no_timing`: `/api/rows` gives `schedule` "every 5m" and `timing` None for an adopted timer with a schedule, and None/None for one without.
  - `test_add_adopts_a_timer_with_the_schedule_its_unit_runs_on`: `/api/add` with a unit, `at` and `days` stores them.
  - The out-of-shape list adds an adopted daemon with `every`.

## Suites run (as an unprivileged user, UV_PYTHON=3.12, in packages/services)

- Whole services suite, `-n 4`: **904 passed, 1 skipped** in about 6 s wall time. The skip is `test_live.py:227`, the live tier, which needs `MOXI_TEST_REAL_SUPERVISOR=1`. No browser test was skipped or errored here.
- The page tests that wait on the job thread (`test_page.py -k "adopt or schedule or out_of_shape"`), five times under `-n 2`: 20 passed each time (1.03 s, 1.01 s, 1.45 s, 0.69 s, 0.71 s). The other new tests use the count's gaps as a fake clock and wait on nothing.
- `moxi-dev check --static`: tags, refs, names, ruff, renames, release, pronouns, machine and times all pass (exit 0, 225 s). After the page change, `--only` refs, names, ruff, pronouns, machine and times each exit 0.
- `moxi-dev check --only lint`: services passes (import-linter 2 kept, deptry clean in src and tests). The run fails overall in moxi-dev: `tests/test_kit.py:820 DEP001 '_wmi'`. That is the sandbox: Linux has no `_wmi`, as the brief warned. It is not in a file this change touches.

## Failures and causes

None in services. The only failure is moxi-dev's `_wmi` lint, a sandbox artefact (above).

## Decisions the design left open

- **The page's adopt passes the schedule (minor; forecloses nothing).** `pagehandlers.add` checks the fields with `rows.check_fields` and then calls `acts.add_adopted`. Once `check_fields` accepts an adopted timer's schedule, a page body with a unit and `every` would have passed the check and been dropped silently by the act. I passed `every`, `at`, `days` through, three lines, so the page behaves as the CLI does. The page's own JS add form is unchanged; whether it offers schedule fields for an adopted timer is unchanged too. If the lead would rather the page keep refusing a schedule on adopt, the alternative is an explicit refusal in `pagehandlers.add`.
- **The daemon refusal's wording (minor).** An adopted daemon with a schedule reuses the written row's text, "a daemon takes no schedule; add --timer for a timer". On systemd, `--timer` on a `.service` is refused by `check_ref` anyway, so the hint fits Windows and launchd best. I kept the shared text to keep rows.py small.
- `--unit` with `--every` and no `--timer` on a systemd `.timer` is accepted, since the kind comes from the ref as before. On Windows or launchd without `--timer` the row is a daemon, and the schedule is refused with exit 2.

## Deploy steps for the lead

- **The store migration.** The first write by this services (or `moxi install services`, through `migrate_existing`) moves `services.db` to schema version 3 by remaking the `services` table and copying every row. The new code reads a version 1 or 2 store as it is until then. An older services installed beside a migrated store refuses it as `TooNew`, naming `moxi install services`. No config or settings change.

## Before the local checks

- The commit touches 13 files, all under packages/services. `pagehandlers.py` and `test_page.py` are beyond the brief's list (see decisions).
- The build commit's message ends with `[skip ci]`, as asked.

## Scan

The first scan (exit 3) hit one line: the build commit's message carried the session's `Claude-Session:` link line, which the provenance rules refuse ("session-link"). I reworded the build commit without that line, keeping `Co-Authored-By` and `[skip ci]` last; the code is unchanged. The scan was then run again over both commits and the tree; its exit code is in the final message, and the push happened only on exit 0.
