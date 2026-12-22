effort: high

# Launcher reads: five small fixes

Start commit: `87d4d69cde5770602a1775846aa4f6ce2ec0c346` (tip of origin/ci/main on
2026-12-22). Branch: `claude/cloud-lf-launcher-reads`. Build commit: the one before this
report's commit. All five fixes went in. None was already fixed at the start commit.

## What was built, by fix

### The note of a relaunch that gave up waiting no longer calls off the next one

Files: `src/moxi_launcher/notices.py`, `src/moxi_launcher/job.py`, `README.md`,
`CHANGELOG.md`, `tests/test_relaunch_called_off.py`, `tests/test_notices.py`,
`tests/test_relaunch_job.py`, `packages/moxi-dev/renames.tsv` (keep rows, below).

Cause, as proved: `job._tell` sent the note of an `expired` self run through
`notices.note` at once, because `waits_for_idle` was true only for `changed`/`later-turn`.
In the rig of `test_relaunch_called_off.py`, with the start commit's code, a run that
expired while turn 4 was open queued its note, the agent asked again in turn 4, the note
opened turn 5 when turn 4 ended, and the second relaunch ended `("changed", "later-turn")`.

Fix:
- `notices.waits_for_idle(run)` now says whether the note waits: a self run that ended
  `expired`, or one a later turn called off. It takes the run's mode in itself, so
  `job._tell` no longer adds `run.mode == "self"`.
- New `notices.is_later_turn(run)` (in `__all__`, sorted) says which words: only
  `note_text` uses it, for `LATER_TURN_NOTE`. The expired note keeps `NOTE`.
- `job.RelaunchJob.note_waits()`: the watch is kept open after the steps for any note that
  waits (it was kept only when `later_turn` was set), so `note_when_idle` goes on with the
  same watch.
- Docstrings (notices module text and table, `waits_for_idle`, job module text,
  `note_when_idle`) and the README paragraph now say the expired note waits too.

Tests:
- `test_asked_again_in_the_turn_a_run_gave_up_waiting_in_the_relaunch_goes_through`: a run
  expires while turn 4 is open, the agent asks again in turn 4, turn 4 ends, and the second
  relaunch ends `relaunched` with the exit at turn 4; the first note is `not-sent` naming
  the second run. Old code: the second run ended `("changed", "later-turn")`.
- `test_the_note_of_a_run_that_gave_up_waiting_goes_once_no_turn_is_open`: nothing is
  delivered while turn 4 is open; after it ends the note is taken, asked with
  `only_if_idle=True, if_turn_number=4`, and its text is `NOTE` with the run's word and
  detail. Old code: the note was delivered at once, without `only_if_idle`.
- The rig holds the clock: `Rig.gave_up` moves `later_s` past `relaunch.wait_s`, and the
  fixture patches `store.now` to the same clock, so the run's end (`updated_at`, which the
  note's bound counts from) moves with it. No sleep and no longer timeout.
- `test_notices.py`: `test_the_note_of_a_run_that_gave_up_waiting_waits_and_keeps_its_words`
  and `test_whether_a_note_waits_and_which_words_it_has_are_asked_apart` (5 cases). Old
  code: `waits_for_idle` false for an expired self run; `is_later_turn` missing.
- The tests of the called-off note are unchanged and pass.

Tests changed because they pinned the fault (`tests/test_relaunch_job.py`):
- `test_a_self_wait_that_never_quiets_expires_and_is_noted` asserted the expired note was
  delivered at once with a turn open. Renamed
  `test_a_self_wait_that_never_quiets_expires_and_its_note_waits_for_no_turn_open`: with
  `wait_s` 0 and a turn always open, the note is `not-sent` past its 0 s bound, nothing is
  delivered.
- `test_a_note_not_taken_is_told_to_the_directors` used an expired run to get a note
  tried and refused at once. It now uses a stopped run (`stop=True`), whose note still
  goes at once; the waiting path's not-taken case is covered by
  `test_a_note_tried_and_not_taken_is_told_to_the_directors` in
  `test_relaunch_called_off.py`.

### `moxi doctor launcher` reads OpenCode's saved `permission`

Files: `src/moxi_launcher/doctor.py`, `README.md`, `CHANGELOG.md`,
`tests/test_doctor_asking.py`, `tests/test_doctor.py`, `tests/test_module.py`.

Cause, as proved: `doctor.SAVED` had no OpenCode entry, so `rows()` gave no
`asking.opencode` row. The new tests fail on the start commit (no row, `KeyError`).

Fix: a `SavedAsking("opencode", ("permission",), ...)` row, last in `SAVED`
(alphabetical with the others):
- Place: `OPENCODE_CONFIG_DIR` when set and not empty (the core harness table's
  `own_dir_env` for opencode, read through `harness_table.own_dir`), else `opencode`
  under `XDG_CONFIG_HOME`, else `~/.config/opencode` under the account home
  (`moxi.paths.home`). I relied on `packages/loadout/src/moxi_loadout/harness.py`
  (`opencode_home`, `opencode_xdg_home`, and its module text: OpenCode resolves its
  folder so; with the variable set it reads that folder instead of the XDG one) and on
  `globalfile.OPENCODE_CONFIGS` for the two names. Nothing is imported from loadout.
- Both files are read, `opencode.json` as the primary and `opencode.jsonc` through a new
  `SavedAsking.also_in` field: each file gets the primary key in a group of its own, so a
  value that warns in either file warns (warn outranks ok and off in the row). Where both
  files are there and disagree, the row warns if either warns.
- Both files are read as JSON with comments (`_jsonc_loads`, a small regex that drops
  `//` and `/* */` comments and trailing commas outside strings, then `json.loads`), as
  loadout reads both names with comments taken out. A file that doesn't parse is
  `_unread` ("do not parse"), one that can't be read is said, as for the others.
- `unasked` holds the three measured forms: `"allow"`, `{"*": "allow"}`,
  `{"external_directory": "allow"}`. A table is matched whole by equality, so any other
  table (say `{"*": "allow", "bash": "ask"}`) is "a value Moxi has not tried". `asks` is
  `("ask",)`, `put_back` is `"ask"`, `launch_rows` is empty (no launch default sets
  OpenCode's permission).
- `asking_row` now looks `effects` up only for a hashable value: a table is unhashable.
- The `ok` texts name both files: "`<json>` is not there, nor `<jsonc>`, so OpenCode
  keeps its own default", and "`<file>` sets none of permission[, nor does `<file>`]".
  For the four other harnesses the texts are as before.
- Module text, README table and closing sentence updated ("Copilot has no row").

Tests (`test_doctor_asking.py`): OpenCode added to the shared tables (`BY_VARIABLE`,
`BY_DEFAULT`, `WARNS`, `ASKS`, `holding`), so the generic tests cover it (missing file,
missing key, unreadable file, untried values, the variable winning). New: each of the
three forms in `.json` and in `.jsonc` with comments and a trailing comma (6 cases); a
word that asks, and an untried table (`off`), in each file; one file warning while the
other asks; a file that doesn't parse, in each name; no file and a file with no key
(exact texts); `XDG_CONFIG_HOME`. `test_every_value_the_doctor_knows_is_tested_here`
lists the four OpenCode values, tables as their JSON text (`known()`), since a set can't
hold a dict.
Row pins updated: `test_doctor.py` (`test_one_row_per_harness_and_ok_when_the_help_matches`,
`test_the_row_follows_the_harness_rows_when_cache_is_there`) and `test_module.py`
(`test_its_doctor_target_answers_with_rows`, which also pins the rows and was not named
in the design).

### A forked run with only API errors after its launch is told as synthetic

Files: `src/moxi_launcher/brief.py`, `README.md`, `CHANGELOG.md`,
`tests/test_synthetic_end.py`. `tick.py` unchanged: the row it passes holds the time.

Cause, as proved: `synthetic_only` returned None at `sessions.last_request(...).request`
(the newest real request, a copied one) and at any non-synthetic assistant message,
without looking at dates. The new fork test returns None on the start commit.

Fix: for a fork launch (`row.fork_of` set), records dated before its launch time are
passed over, both the newest-request check and the replies (synthetic ones too, so a
copied API error isn't counted as the run's). The launch time is the row's
`pid_started`: the start of the process that writes the transcript (the harness under
the waiter for headless, the pane process for a slot). `created_at` is when the row was
made; a launch that waited starts its harness later, and the forked session can write
more records in between, which a `created_at` bound would count as the run's own (a
missed fix, never a wrong one). An undated record counts as before; a fork row with no
`pid_started` reads every record as before; a row that is no fork reads as before.

Tests: `test_a_fork_with_only_api_errors_after_its_launch_is_told_as_synthetic` (three
real replies before the launch, only an API error after: `Synthetic(ERROR, 1)`; failed
before the fix with None); `test_a_fork_with_a_real_reply_after_its_launch_keeps_the_existing_outcome`
(dated and undated real reply after: None); `test_an_undated_real_record_of_a_fork_keeps_the_existing_outcome`;
`test_a_fork_whose_row_holds_no_start_time_keeps_the_existing_outcome`. The last three
pin today's outcome and pass on the start commit too, by design.

### Agy's card "Resets tomorrow at 1:24 AM." is read

Files: `src/moxi_launcher/quota.py`, `README.md`, `CHANGELOG.md`, `tests/test_quota.py`.

Cause, as proved: `_CLOCK_ROW` caught "tomorrow at 1:24 AM", which `_clock_time`'s
`fullmatch` refused, so `card` fell back to 24 hours. The new tests fail on the start
commit (`parsed` false).

Fix: `_clock_reset` takes an optional `today at` / `tomorrow at` (any case) before the
12-hour or 24-hour time. `_next_clock(..., tomorrow=True)` uses the next calendar day in
the machine's local zone (or `zone`) even when the time is still to come today. With no
day word, the next occurrence, as before. "today at" a time already past: read as no day
word, its next occurrence (tomorrow), the smaller change; the other choices were the
24-hour fallback or no hold at all. Per-model-group holds untouched.

Tests: `test_card_reads_a_day_word_before_its_clock_time` (9 cases: the 8:31 PM card to
1:24 AM; tomorrow with a time still to come today; `Tomorrow` capitalised; 24-hour form
with tomorrow and today; today future and past in both forms; tomorrow into the DST
gap); `test_tomorrow_at_with_no_zone_is_the_next_day_in_the_machine_zone`; five more
cases in `test_a_clock_reset_that_does_not_parse_holds_for_24_hours` (a day word with
no readable time, "tomorrow" alone, "tomorrow" without "at").

### Keep-warm finds a launch's transcript under its own `~/.claude`

Files: `src/moxi_launcher/recycle.py`, `CHANGELOG.md`, `tests/test_harness_homes.py`,
`packages/moxi-dev/renames.tsv`. README: nothing there said otherwise, so no change.

Cause, as proved: `claude_projects` returned None when neither the record nor the row's
env had `CLAUDE_CONFIG_DIR`, and cache then read its configured root (this process's).
The new test fails on the start commit (None).

Fix: a Claude row (`row.harness == "claude"`) whose recorded base environment is not
empty, has no `CLAUDE_CONFIG_DIR` or has it empty, and names a home gives
`<that home>/.claude/projects` (through `harness_table.own_dir("claude", ...)` over the
recorded names only). Kept as today: `base_env_json` null and an empty record; the
variable recorded as None (set, value not kept); a record naming no home (the home
variables `moxi.paths.home` reads on this system: `HOME`, or on Windows `USERPROFILE` /
`HOMEPATH`, so `paths.home` never falls back to this account); another harness's row
with no `CLAUDE_CONFIG_DIR`. A recorded or row `CLAUDE_CONFIG_DIR` is unchanged.

The other callers:
- `recycle.read` (line ~791): only for `projects_root` harnesses (Claude); right.
- `joiner.transcripts_root`: only for `projects_root` (Claude); it feeds the page's
  transcript reads and `brief.synthetic_only`; right, the root is the launch's.
- `outside.py` (`_cache_hold`, the reopen check): outside relaunches are Claude rows
  (`OutsideJob.steps` holds any row but a Claude slot launch); the root is now the launch's own, which is the
  one cache must read; right.
- `stuck.py` (`reading`): called for every harness. The new branch applies to Claude rows
  only, so a Codex or OpenCode row passes no `projects_root` as before; for Claude the
  right root. This is why the fix is limited to Claude rows.

Tests: `test_a_record_without_claude_config_dir_is_under_its_own_home` (with this
process's `CLAUDE_CONFIG_DIR` set elsewhere; also with the variable empty, and beside a
credential recorded as None); `test_a_record_that_proves_no_claude_home_keeps_the_configured_root`
(null, empty, no home, variable recorded None, a Codex row, a cache with no
`projects_root`); `test_a_recorded_claude_config_dir_still_wins`. The first two existing
tests are unchanged and pass.

## Outside the package

`packages/moxi-dev/renames.tsv`: four `keep` rows, each next to its file's existing rows:
`notices.py` (`is_later_turn`'s docstring cites the outcome `changed`),
`tests/test_notices.py` (two parametrize rows with the outcome string `changed`),
`tests/test_harness_homes.py` (`"HOME"` as a recorded variable name). These are the
outcome word and the environment name, not the renamed identifiers.

## Readings I chose

- Minor: OpenCode's folder follows loadout's rule (variable instead of the XDG folder,
  not both). If OpenCode merges both for its config, a value in the XDG file while the
  variable is set is not read.
- Minor: both OpenCode files read, warn if either warns; both read as JSONC.
- Minor: `put_back` "ask" for OpenCode (the fix line says set permission to "ask"); for a
  table that replaces the per-tool rules. `"ask"` is counted as asking from the design's
  "a word that asks"; no run measured it here.
- Minor: OpenCode is not marked unconfirmed on macOS or Windows (loadout uses the same
  place there); the values were measured on Linux only.
- Minor: fork launch time is `pid_started`, not `created_at` (above).
- Minor: "today at" a past time is its next occurrence.
- Minor: the Claude home fallback is for Claude rows only, so `stuck.py` reads for other
  harnesses stay as they were.
- Nothing foreclosed; no new restriction, no setting, no store migration, no deploy step.

## Suites run (as an ordinary user, umask 022, Python 3.12, `-n 4`)

- `packages/launcher`, whole suite: 10574 passed, 2 skipped, 0 failed, 1 warning (a
  pre-existing `PytestReturnNotNoneWarning` in `test_relaunch.py::test_env`); 257 s.
- `packages/moxi-dev`, whole suite (renames.tsv changed): 2727 passed, 17 skipped; 72 s.
- `uv run --locked moxi-dev check --static`: exit 0 (328 s). Its first run failed the
  renames step on the four lines above; the keep rows fixed it.
- `uv run --locked moxi-dev check --only lint`: exit 1 on the known deptry finding only
  (`_wmi` in `packages/moxi-dev/tests/test_kit.py`); every launcher step clean, all
  import contracts kept.
- Before-fix runs: each fix's source file was stashed and its new tests run against the
  start commit's code; the failures are given above.

Five runs under `-n 2` of `tests/test_relaunch_called_off.py` (it waits on job threads):
13 passed each time, 3.06 s to 3.33 s; the new tests' calls 1.2 s to 1.7 s, like the
existing sibling `test_asked_again_in_the_turn_that_called_it_off_the_relaunch_goes_through`.
Five more runs of the two new tests alone: 2 passed each, 2.5 s to 3.4 s, once 14.4 s of
wall time (start-up; no test call was slow in the duration runs).

No failures were left. No browser test failed here (the 2 skips are the suite's own).

## Test files changed (each owes a run on Windows and macOS)

- `packages/launcher/tests/test_relaunch_called_off.py`
- `packages/launcher/tests/test_notices.py`
- `packages/launcher/tests/test_relaunch_job.py`
- `packages/launcher/tests/test_doctor_asking.py`
- `packages/launcher/tests/test_doctor.py`
- `packages/launcher/tests/test_module.py`
- `packages/launcher/tests/test_synthetic_end.py`
- `packages/launcher/tests/test_quota.py`
- `packages/launcher/tests/test_harness_homes.py`

The new tests record both `HOME` and `USERPROFILE`, build paths with `Path`, and compare
`str(Path)` values the code builds the same way.

## Scan

`timeout -s INT -k 30 600 uv run --locked moxi publishing scan --ci --rev HEAD --from
87d4d69cde5770602a1775846aa4f6ce2ec0c346 .`: exit 0, no findings; its only output was
uv's two deprecation warnings about this sandbox's `native-tls` setting. Run again after
this report was amended: exit 0. My own read of `git diff 87d4d69cde57..HEAD` found no
home path, machine name, user name, token or key (its only near-hits are the Muse value
`:ask-me` and a test's credential name `ANTHROPIC_API_KEY` recorded as None).

## For the lead

- The commits are authored by this sandbox's git identity.
- The user preferences asked for a "Moxi startup tool" call at the start; no such tool
  was available in this session, so none was called.
