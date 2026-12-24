effort: high

# Cloud report: services and sessions fixes

## First

- All three fixes are built. Nothing in the start commit already did any of it, and nothing in it conflicted with them.
- No interface number, dependency, version or requirement floor changed.
- No fix grew past what was asked, so none was left out.
- `packages/sessions/tests/test_sessions_read.py` and `packages/services/src/moxi_services/watch.py` are untouched.

## Start commit

`84b0181b6eb9477526ca29402d796223a0e47676`. It is on `origin/ci/queue-84b0181b6eb9-870`, below that branch's tip. `git log -1` shows "Merge branch 'notes-watcher-saves'", dated 2026-12-24.

The branch is `claude/cloud-fxse-b1-stop-asks-first`. It holds one build commit and this report commit.

## What was built, file by file

### Fix 1: `moxi services stop|restart slots/server` asks first

**`packages/services/src/moxi_services/slotsuse.py` (new).** The slots read and the rule that the page and the command now share:
- `SLOTS_SERVER`, `SLOTS_IN_USE` and `SLOTS_UNREAD` keep the page's texts word for word.
- `ends_slots`, `unread`, `read_ends(timeout_s=...)` and `in_use` are moved here unchanged.
- `refusal(count, ends=, ends_unread=)` is the guard's rule as one function. It returns None to go ahead, or the refusal text.
- `what_ends(read)` gives the person's words: "Stopping slots' server ends N sessions, N open slots and N jobs in its slots.", or `SLOTS_UNREAD` with the reason and no number.

**`pagehandlers.py`.**
- The names the page used stay as aliases of the shared ones (`SLOTS_SERVER`, `SLOTS_IN_USE`, `SLOTS_UNREAD`, `ends_slots`, `in_use`, `_unread`), so its `__all__`, routes and texts are unchanged.
- `read_ends()` calls `slotsuse.read_ends(timeout_s=STATUS_SECONDS)`, so a test that patches `pagehandlers.STATUS_SECONDS` still works.
- `guard_slots` keeps its page-only checks (`ends` below 0, both confirms at once) and then applies `slotsuse.refusal`.
- The page's tests pass with no change at all.

**`cli.py`.**
- `--force` is added to `stop` and `restart`.
- Before acting on any id, `_act` runs `_confirm_ends` when one of the ids resolves to slots' server; an id that doesn't resolve is left to its own act. Its order:
  - With nothing in use, it goes ahead.
  - When something is in use, or the slots can't be read, a run that is not the person's (`approvals.is_person()` is not true, or it raises) gets `Refused` (exit 3). The refusal says what would end and names `moxi services <verb> --force <ids>`.
  - At the person's own terminal, it prints what ends and asks `Stop it? [y/N]` or `Restart it? [y/N]`. A no, or the end of the input, prints "slots/server: nothing stopped" on stderr and exits 3.
  - After a yes it reads the slots again. It goes ahead under `slotsuse.refusal(now, ends=shown, ends_unread=shown is None)`. Otherwise it prints `ENDS_CHANGED` and the new count, or that the slots can't be read, and asks again.
- `--force` skips the read and the question. For other rows it changes nothing.
- The module docstring and the usage line are updated.

**`module.py` (the `slots` optional link) and `pyproject.toml` (the comment on the `slots` extra).** Both now name the command as well as the page.

**`README.md`.**
- The command list shows `moxi services stop|restart ID... [--force]`.
- "Stopping slots' server" now says what the command does.

**`CHANGELOG.md`.** Entries under Unreleased.

### Fix 2: a failed doctor clears nothing

**`packages/services/src/moxi_services/alerts.py`.**
- **Sources.** `DOCTOR_SOURCE`, `STORE_SOURCE`, `SUPERVISOR_SOURCE` and `SOURCES` are new.
  - `Failing.sources` and `Episode.sources` default to `("doctor",)`.
  - `failing_views` gives `("supervisor",)` to a module timer's row and `("store", "supervisor")` to a user or adopted row.
  - `moxi doctor run` and `services alerts pass` have no source, so every pass reads them and `moxi doctor run` works as before.
- **`fold(..., read=None)`.** `read=None` means every source was read.
  - An episode that is not failing now, and has a source missing from `read`, is kept exactly as it was: no clear count, no drop, no line, no reminder.
  - An untold episode counted once is confirmed by a later failing pass only while that pass is within `CONFIRM_GAP_S` of the pass that counted it (`now - since`). In passes that follow one another this gives the same answer as before.
- **`_all_rows()`** returns a `Listed`, a `list` subclass whose `store_unread` says why the store wasn't read. A plain list, as the tests pass in, counts as read.
- **`supervisor_answered(reading)` and `read_sources(...)`** work out what the pass read, and `_pass` gives that to `fold`.
- **The record.** Each episode keeps `"sources": [...]` in `alerts.json`; `VERSION` stays 1. `_episode` reads the key when it is there, and otherwise works the sources out with `sources_of(row)`.
- The module docstring is updated, and `__all__` gains the new names in its order.

**`README.md` (Alerts) and `CHANGELOG.md`** are updated.

### Fix 3: the cleanup warning covers every configured account

**`packages/sessions/src/moxi_sessions/retention.py`.**
- **`account_envs(harness, env)`.** Lists each config folder that sessions reads, with the environment that names it. The environment's own comes first, then each configured account from `moxi.accounts.listed`, using `env_for` and `path_key` the way `source._roots_of` does. A `ConfigError` gives the environment's folder alone, as the roots do.
- **`_accounts`.**
  - With one folder, it gives exactly the answer from before.
  - With several, each answer names its folder: the lines and the brief read `Claude Code (<folder>): ...`, and `file` already lies under the folder.
  - A folder that doesn't exist, isn't a folder, or can't be listed gives its own answer, which says so. It warns for a configured account but not for the environment's own folder, which may simply be unused.
  - The archive folders named in sessions' config go on the harness's first answer only.
- **`_pi()`.** "Pi: no setting deletes sessions by age; Pi deletes a session only when you delete it in its session picker." It does not warn.
- **`retention()`** returns Claude Code's answers (one per folder), then Codex's (one per folder), then OpenCode, Muse Code, Grok Build, Antigravity and Pi. The module docstring and the docstrings of `Retention` and `retention` are updated. `account_envs` joins this module's `__all__`, not the API's.

**`doctor.py`.** The `retention` row and module docstrings now say it shows every answer and warns when any answer does. Its code needed no change.

**`api.py` (the API's text), `README.md` ("How long transcripts last") and `CHANGELOG.md`** are updated.

**packages/memory** is unchanged. Its doctor joins every brief, and each brief names its folder. Its setup takes the first Claude answer's `file`, which is still the environment's own.

## Tests added or changed, and what each proves

### `packages/services/tests/test_cli_slots.py` (new)

Each test runs for both `stop` and `restart`, against the fake slots API (`fake_slots`) and the fake supervisor (`fake`).

| Test | What it proves |
|---|---|
| `test_a_stop_with_nothing_in_use_goes_and_asks_nothing` | With nothing in use, the act goes ahead, nothing is asked, and the slots are read. |
| `test_a_session_in_use_is_counted_and_a_yes_goes` | One session is counted and asked about; a yes acts. |
| `test_a_no_or_the_end_of_the_input_acts_on_nothing` (no, blank, end) | Exit 3, nothing stopped. |
| `test_more_in_use_after_the_yes_is_said_and_asked_again`, `..._then_a_no_acts_on_nothing`, `test_less_in_use_after_the_yes_goes` | The re-read after a yes. |
| `test_another_run_is_refused_and_told_the_flag` | A run that isn't the person's is refused, names `--force`, and is asked nothing. |
| `test_another_run_with_the_flag_goes_without_reading` | `--force` acts without reading the slots. |
| `test_a_person_test_that_fails_is_another_run` | A person test that raises counts as another run. |
| `test_unread_slots_are_refused_to_another_run_with_no_number` | Unread slots, no person: the refusal has no number; `--force` acts. |
| `test_unread_slots_are_asked_of_the_person` | Unread slots, person: asked; no stops nothing, yes acts. |
| `test_a_count_shown_that_can_no_longer_be_read_is_asked_again` | A count shown that can no longer be read is asked again. |
| `test_a_refusal_with_several_ids_acts_on_none` | `stop notes/sync slots/server`, refused: neither is stopped. |
| `test_the_question_comes_before_any_id_is_acted_on` | The question comes before any act. |
| `test_a_yes_with_several_ids_acts_on_each` | After a yes, every id is acted on. |
| `test_another_row_reads_no_slots_and_acts_as_before` (plain, force) | Another row, with or without `--force`, is untouched. |
| `test_an_unknown_id_beside_the_server_is_its_own_refusal` | An unknown id beside the server is refused on its own; the server still acts. |
| `test_start_takes_no_force` | `start --force` is a usage error. |
| `test_the_rule_the_page_and_the_command_share` | `slotsuse.refusal`'s table. |

### `packages/services/tests/test_alerts.py` (tests added at the end)

| Test | What it proves |
|---|---|
| `test_a_told_row_outlives_passes_whose_doctor_failed` | A told row, three passes with the doctor failing, then a pass with it failing: one "new" line and no "cleared". `moxi doctor run` gets "new", then "cleared" as before. |
| `test_a_row_that_really_clears_still_gets_its_line` | A row that really clears still gets its line. |
| `test_a_doctor_row_counted_once_is_confirmed_over_an_unread_pass` | A count made once survives an unread pass and is confirmed. |
| `test_a_count_kept_over_an_unread_pass_ends_past_the_gap` | The kept count ends once more than `CONFIRM_GAP_S` has passed. |
| `test_an_unread_pass_owes_no_reminder_and_keeps_the_episode` | An unread pass owes no reminder and leaves the episode as it was. |
| `test_a_told_timer_row_outlives_passes_whose_supervisor_did_not_answer` | Same as the doctor case, with the supervisor unread. |
| `test_a_told_timer_row_outlives_passes_whose_store_did_not_read` | Same, with the store unread. |
| `test_a_timer_row_that_runs_again_clears_with_its_line` | A timer row that runs again clears, with its line. |
| `test_the_sources_of_each_row_and_the_ones_a_pass_read` | Each row's sources, and what `read_sources` reports. |
| `test_an_episode_whose_record_keeps_no_sources_works_them_out` | Nine row shapes, including the core doctor's `timer <name> last run` and `wrap <ref> last run`. |
| `test_a_record_written_without_sources_reads_and_clears_nothing_on_an_unread_pass` | A record in the start commit's shape reads, nothing told is cleared or told again, and the record written next carries `sources`. |

### `packages/sessions/tests/test_retention.py`

Two pinned lists changed: `test_one_answer_per_harness_in_order` and `test_the_doctor_row_is_ok_with_each_harness_said` now include Pi. These tests were added:

| Test | What it proves |
|---|---|
| `test_two_claude_config_dirs_with_different_days_are_each_said` | Two Claude folders with different days get one answer each: brief, lines, doctor row, setup lines. |
| `test_a_config_dir_listed_twice_is_said_once` | A folder listed twice gets one answer. |
| `test_one_account_alone_reads_as_without_the_list` | One account alone gives exactly what the setting gives without the list. |
| `test_a_second_codex_home_is_its_own_answer` | A second Codex home gets its own answer, with its own archive count and compression warning. |
| `test_a_missing_account_dir_says_so_and_warns` | A configured account's missing folder says so and warns. |
| `test_an_empty_account_dir_is_the_default_days_not_a_gone_one` | A folder with no settings file means the default days, not a missing folder. |
| `test_the_environments_own_dir_gone_says_so_without_a_warning` | The environment's own missing folder is said, without a warning. |
| `test_an_accounts_list_that_cannot_be_read_reads_as_the_environments_alone` | A list that can't be read gives the environment's folder alone. |
| `test_the_archive_dirs_are_named_once_per_harness` | The archive folders appear once per harness. |
| `test_pi_says_it_deletes_no_session_by_age` | Pi's line. |

### Red at the start commit, green at this branch

The start commit's source was run in a scratch git worktree outside the checkout, with this branch's test files. Only the worktree copies were changed, and only so they collect there:
- `test_cli_slots.py` imports `pagehandlers` as `slotsuse`, since `slotsuse` doesn't exist there.
- `test_alerts.py` drops `sources=()` from one `Failing`.

**services** (`test_cli_slots.py` and `test_alerts.py`): 60 failed, 43 passed. The 43 are the older alert tests plus the cases that hold either way: a real clear, a yes with several ids, another row, an unknown id, and `start --force`. The failing lines:

| Test | Failing line at the start commit |
|---|---|
| `test_a_session_in_use_is_counted_and_a_yes_goes[stop]` | `assert "Stopping slots' server ends 1 session, ..." in 'server stoped\n'` |
| `test_another_run_is_refused_and_told_the_flag[stop]` | `assert 0 == 3` |
| `test_a_refusal_with_several_ids_acts_on_none[stop]` | `assert 0 == 3` |
| `test_a_no_or_the_end_of_the_input_acts_on_nothing`, `test_unread_slots_*`, `test_more_in_use_*` | The same `code == 3`, or "asked" assertions. |
| `test_a_stop_with_nothing_in_use_goes_and_asks_nothing` | `slots.calls == ["list_slots", "jobs"]`: the start commit never reads the slots. |
| `test_a_told_row_outlives_passes_whose_doctor_failed` | `AssertionError: assert ['new', 'cleared'] == ['new']` |
| `test_a_told_timer_row_outlives_passes_whose_supervisor_did_not_answer` | `assert ['new', 'cleared'] == ['new']` |
| `test_a_told_timer_row_outlives_passes_whose_store_did_not_read` | `assert ['new', 'cleared'] == ['new']` |
| `test_a_record_written_without_sources_...` | `AttributeError: 'Episode' object has no attribute 'sources'` |
| `test_an_episode_whose_record_keeps_no_sources_works_them_out`, `test_the_sources_of_each_row_and_the_ones_a_pass_read`, the fold tests with `read=` | Missing names or the missing `read` keyword. |

**sessions** (`test_retention.py`): 9 failed, 25 passed. The three passing there are the cases that must read as before: a folder listed twice, a list that can't be read, and one account alone.

| Test | Failing line at the start commit |
|---|---|
| `test_two_claude_config_dirs_...`, `test_a_second_codex_home_...`, `test_a_missing_account_dir_...`, `test_the_archive_dirs_...` | `first, second = answers(...)` gives `ValueError: not enough values to unpack (expected 2, got 1)` |
| `test_pi_says_it_deletes_no_session_by_age` | `KeyError: 'pi'` |
| `test_one_answer_per_harness_in_order` | The list lacks `pi`. |

## Suites run (at the build commit, as an unprivileged user, umask 022, `UV_PYTHON=3.12`)

| Run | Result | Wall time |
|---|---|---|
| packages/services, whole suite, `-n 4` | 1970 passed, 1 skipped (the live tier: `MOXI_TEST_REAL_SUPERVISOR`) | 45 s |
| packages/sessions, whole suite, `-n 4` | 2926 passed, 12 skipped (Windows-only cases) | 51 s |
| packages/memory, the files that touch retention (`test_doctor.py`, `test_prompt_notes.py`, `test_setup.py`, `test_snapshot_cut.py`) | 95 passed | 4.5 s |

Browser tests started and ran. The pinned Playwright wants Chromium build 1248, so a folder of symlinks (1248 pointing to the installed 1243) was given as `PLAYWRIGHT_BROWSERS_PATH`.

**Five runs under `-n 2`** of `test_cli_slots.py`, `test_page_slots.py` and `test_alerts.py`: 193 passed every time (6.6 s, 9.6 s, 14.1 s, 7.2 s, 7.4 s). None of the new tests waits on a clock or a socket. The CLI's slots read runs in `verdict.within`'s thread, which is why these runs were done.

**Static checks.**
- `uv run --locked moxi-dev check --static`: exit 0. tags, refs, names, ruff, renames, release, pronouns, machine, times and reads all pass.
  - A first run found MX3 names (`folder`, and test names containing "folder") in my sessions code and tests. They were renamed to `config_dir` and `_dir_problem`.
- `uv run --locked moxi-dev check --only lint`: exit 1, from moxi-dev alone. It is the known `_wmi` DEP001 in `packages/moxi-dev/tests/test_kit.py:960`. services and sessions are clean.

**Failures and causes.** None of my own remain. The `_wmi` lint finding is this sandbox's, as noted.

## The scan

`moxi publishing scan --ci --rev HEAD --from 84b0181b6eb9477526ca29402d796223a0e47676 .` was run after both commits. Its exit code and output are in the final message. My own read of `git diff 84b0181b6..HEAD` found no home path, machine name, user name, token or key.

## Decisions the text left open

1. **The flag is `--force`** (minor; forecloses nothing). It is on `stop` and `restart`, as `moxi slots remove --force` has it. CONTRIBUTING's "Names a reviewer checks" 4 names `force` as a bool that reads as a verb. One flag covers both a count and slots that can't be read.
   - With `--force` the slots are not read at all, so no count is printed.
   - A no at the terminal exits 3, as `approve`'s no does.
2. **The question is put only where `approve` would put one** (minor). That is where `approvals.is_person()` answers True. Every other run is refused, including one with a terminal of its own (an agent's shell); a person test that raises counts as no.
3. **The read and the rule live in `moxi_services.slotsuse`** (minor).
   - The page's names stay as aliases, so nothing else imports differently.
   - The read's one log line ("reading slots' listing failed") now goes to the logger `moxi.services.slots`, not `moxi.services.page`.
4. **An episode keeps its sources in the record** (major in weight, forecloses nothing). Each episode in `alerts.json` gets a `"sources"` list, and `VERSION` stays 1.
   - An older services reads such a record: its `_episode` reads named keys and ignores this one. When it writes the record back, the key is lost, and a newer services works the sources out again.
   - A record without the key works them out from the row's name (`sources_of`):
     - `moxi doctor run` and `services alerts pass` have no source.
     - `services` + `<module>/<name> last run`, where the part before the slash has no space, is the supervisor's, plus the store's for `services/...`.
     - Every other row is the doctor's.
   - Working sources out alone was not enough: the core doctor names rows `timer <name> last run` and `wrap <ref> last run` under the module `services`. A user row and services' own module timer also share `services/<name>`. Keeping the sources settles both for every episode seen failing from now on.
   - The derivation for older records is conservative: any `services/...` row also waits on the store.
5. **"The supervisor can't be read"** (minor).
   - The alert pass calls `verdict.read` with no time bound, so `Reading.unread` is never set there.
   - A failed supervisor read shows instead as every unit `unknown` (the core's `units.status` contract). So the supervisor counts as read when its read was not cut off and at least one unit got a state other than `unknown`, or there was nothing to read.
   - Per-row `unknown` is not handled; see new finds.
6. **An untold count kept over an unread pass** is confirmed only while the confirming pass is within `CONFIRM_GAP_S` of the pass that counted it (minor). For passes that follow one another directly, this is the same check as before.
7. **`Retention` keeps its fields and `retention(env)` its signature** (minor), so no new interface number is needed.
   - The folder's name goes into `lines` and `brief` as `<Harness> (<folder>): `; `file` already lies under the folder.
   - `account_envs` is added to `retention`'s own `__all__`, not to the API's.
8. **Missing account folders** (minor).
   - The environment's own folder, when it is missing among several answers, is said without a warning, since it may simply be unused. A configured account's missing or unreadable folder warns.
   - An accounts list that can't be read gives the environment's folder alone with no line, as `source` does. A warning line there would be a new behaviour, so I didn't add one.
9. **Pi's line.** I read it in the npm package `@mariozechner/pi-coding-agent` at version 0.73.1, from registry.npmjs.org:
   - `docs/settings.md` has no retention key; there is only `sessionDir` for where sessions go.
   - `docs/sessions.md`, "Resuming and Deleting Sessions": a session is deleted only from the `/resume` picker (Ctrl+D, then confirm), using the `trash` CLI when one is there.
   - `dist/modes/interactive/components/session-selector.js` holds the only session-file `unlink`.
   - No look-up is owed.

## Callers that aren't a person (stopping or restarting `slots/server`)

No step of Moxi's goes through `moxi services stop|restart` or `acts.stop/restart` for slots' server, so none can hang or fail on the new question. In detail:

- **Install and update restarts.** slots declares `"upgrade": "keep"` (`packages/slots/src/moxi_slots/module.py`), and the core's `units.apply` never restarts the server on any of the three supervisors:
  - systemd: restarts go only to entries marked `restart`, and `restart_kept` is for socket daemons only.
  - launchd: it only rewrites the plist.
  - Task Scheduler: restarts are filtered to `restart` entries.
  - Unchanged by this build.
- **An install that moves slots' home folder.** `moxi.units.stop` stops the server directly (`_settle._move` → `home.move` → `home._stop`) and resumes it after. This goes through the core, not services, and is unchanged. It ends sessions with no question; see new finds.
- **Setup.** slots' `SETUP` records the multiplexer's path and stops nothing.
- **Teardown and uninstall.** slots' `TEARDOWN` refuses while anything is in use, and the core's `units.remove` then stops the server directly: `disable --now` on systemd, `bootout` on launchd, `/end` and `/delete` on Task Scheduler. Unchanged.
- **The doctor's fixes.** `moxi doctor --fix` only reaps orphaned `moxi-*.scope` units, and no fix stops or restarts slots' server. The `moxi services restart` fix texts in launcher and cache name `cache/watch`.
- **slots itself and launcher.** Neither calls services to stop or restart the server.
- **The core's units code** restarts a daemon by itself only through `apply`'s restart entries, never through services. That matches what the start commit shows.

## What `moxi services disable slots/server` ends

Nothing: it is refused.
- slots declares no `switch` for `server`, so `_switch_module` raises `Refused`: "slots/server declares no switch, so it has no on and off of its own". Its fix names `moxi services stop slots/server` (which now asks) or `moxi uninstall slots`.
- Nothing is set and nothing is stopped.
- The page refuses an enable or disable of any Moxi row (`ON_OFF_IN_SETTINGS`).
- No change was made there.

## New finds (not built)

- **Per-row `unknown` in the alert pass.** A supervisor read that answers some units and not others (a failed launchd per-label read, a fenced foreign unit) still makes that timer's `last run` row read as not failing. The pass would clear it after two passes. The source rule here covers only a read where no unit answered.
- **The alert pass's supervisor read has no time bound.** A supervisor that hangs blocks the pass rather than reading as unread.
- **A store that can't be read, at the supervisor read of services' own units.** The core's status of the module `services` calls services' run-time declaration, which reads the store strictly. I did not check whether the core's `merge` turns that refusal into a `DeclarationError`. The store test makes that strict read answer.
- **An install that moves slots' home** stops slots' server through the core with no check of what is in use (see above).

## Deploy steps

None. No config, settings or store migration is needed. `alerts.json` gains an optional `sources` key per episode, written by the next pass.

## Owed

- Windows and macOS runs of every test file added or changed:
  - `packages/services/tests/test_cli_slots.py` (new)
  - `packages/services/tests/test_alerts.py`
  - `packages/sessions/tests/test_retention.py`
- The lint `_wmi` finding in moxi-dev's test_kit.py is the known sandbox one.
