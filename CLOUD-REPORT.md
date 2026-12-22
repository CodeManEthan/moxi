effort: high

# Cloud report: sign-in check (who is signed in to an account's folder)

Start commit: `5c1efcae1554473647340c092f1562ed313a7598` (on `origin/ci/queue-5c1efcae1554-759`
and `origin/ci/queue-28bfe4fa1e45-760`, below their tips). Branch:
`claude/cloud-up-b6-sign-in-check`. Nothing of this stage was in the start commit: `signin.py`
kept state, tier and plan id only, and `SigninStatus` had no `who`.

## What was built, file by file

packages/moxi (the core)

- `src/moxi/_harness_rows.py`: Claude's `signin_status` row gains `"who": "email"`; the header
  says what `who` is and that a row whose answer names nobody leaves it out.
- `src/moxi/harnesses.py`: `SigninStatus.who: str | None = None`, the last field, in the
  docstring; `_signin_status` reads `given.get("who")`.
- `README.md`: the `signin_status` table row and the sentence on Claude's fields name `who` /
  `email`.
- `CHANGELOG.md`: one bullet first under Unreleased.
- `tests/test_accounts.py`: the pin that lists `SigninStatus`'s fields gains `who`; three tests.

packages/usage

- `src/moxi_usage/readings.py`: step 8 as one new entry at the end of `STEPS`
  (`account_signins.who_digest`, `account_signins.matched_at`, table `signin_spans` with an index
  and a unique partial index `signin_spans_open` for at most one open span per account).
  New: `spans_of`, `inside_span`, `stored_spans` (read-only, for the index's pass),
  `without_span_accounts` (the per-reading check, used by `store`, `add_claude` and the import),
  `unattribute_span` (the one function that takes the account off stored readings when a span
  opens; one caller, `signin._open_span`). `store` and `add_claude` call `without_span_accounts`
  first in their transaction. `_ownership` unchanged. Docstring: `usage_account_id` and the write
  path.
- `src/moxi_usage/signin.py`: the digest (`_who_digest`), `_read` (the read, returning the
  `Result` and the digest beside it), `_store(result, digest)` (sets, matches, opens or ends a
  span; a changed read stores no tier/plan id and makes no `sync_plan_epoch` call), `_open_span`,
  `_preview` (the read that stores nothing), `_stored_rows`/`_held` (read-only stored state with
  the open span's start), `_with_same_as`, `_refresh`; `Result` gains `changed_since` and
  `same_as` (last, None); `words` says them; `CHANGED_FIX` holds the fixes. Module docstring.
- `src/moxi_usage/index.py`: `_Pass.spans` / `signin_harnesses`, `_read_spans` (once per pass,
  from the real readings store, never the stand-in), `_file_account`; the reused row's `change`
  and `_write_read` (after `_settle_times`) take the account it works out. Docstring part 3 and a
  paragraph on how a file gets its account.
- `src/moxi_usage/doctor.py`: `accounts_row` warns on `changed_since` or `same_as`, fix
  `CHANGED_FIX` (with ignored keys too: both fixes); the module docstring's `accounts` bullet.
- `src/moxi_usage/migrations.py`: `_import_readings` runs `readings.without_span_accounts` on each
  row before it uses the owner (one file more than the design counted, as reading O says).
- `README.md`: a paragraph after the sign-in reads in "Accounts and queued jobs"; a sentence at
  `accounts` in "Commands". The "Stores and the doctor" part does not describe the accounts row, so
  nothing was added there.
- `CHANGELOG.md`: one bullet first under Unreleased.
- `tests/test_signin.py`, `tests/test_index.py`: below. The existing migration test is pinned to
  `STEPS[:6]`.

No `pyproject.toml`, version, floor, `module.py` or `api.py` was changed. No other file.

## Tests added, and what each proves

packages/moxi `tests/test_accounts.py`

- `test_only_claude_and_codex_may_have_accounts_and_only_claude_reads_its_sign_in` (the pin,
  changed): Claude's row has `who` = `email`.
- `test_claudes_sign_in_names_its_account_by_email_and_no_other_row_reads_one`: Claude's row has
  `who` as `email`; the other rows have no sign-in command.
- `test_a_setting_row_gives_no_sign_in_command_nor_its_who`: a setting row gives none (neither a
  new harness's nor a shipped one's).
- `test_a_sign_in_command_built_without_who_names_nobody`: a `SigninStatus` built without `who`
  has None.

packages/usage `tests/test_signin.py`

- `test_reads_naming_one_account_in_any_case_or_outer_spaces_change_nothing`: same account, other
  case and outer spaces: no span, no change; unchanged words to the letter.
- `test_a_read_naming_another_opens_a_span_from_the_last_read_that_matched`: span from the last
  matching read (not the last read, a signed-out one); readings inside lose account and plan
  epoch; one at the start keeps them; another account's are untouched.
- `test_changed_reads_leave_the_tier_the_plan_id_and_the_plan_epoch_alone[no-plan|configured-plan]`:
  confirmed and pending tier, plan id and epochs identical before/after changed reads an hour and
  more apart; no "is not used" note from a changed read (limits and `accounts`).
- `test_the_next_matching_read_ends_the_span_and_a_later_change_opens_another`: a third account
  during a span makes none; the matching read ends it; readings at and after the end have the
  account; a second change makes a second span.
- `test_a_read_that_names_nobody_or_comes_late_neither_opens_nor_ends_a_span[...]` (8 cases):
  signed-out, failed, timed-out and nameless reads, with a span open and with none; an older read
  changes nothing.
- `test_store_files_each_reading_of_one_batch_by_its_own_time`: `readings.store`, one batch with
  times before, at the start, inside, at the end and after.
- `test_add_claude_files_by_time_and_a_repeat_inside_a_span_is_no_repeat`: `add_claude` by time;
  a repeated figure inside the span is no repeat of the account's row and moves nothing on it; a
  `seen_at` moved into the span goes back to NULL and the row keeps its account.
- `test_one_reading_stored_with_and_without_an_account_stays_one_row_in_a_span`: one row stays,
  nothing fails, root kept.
- `test_an_imported_reading_inside_a_span_gets_no_account`: the import.
- `test_two_accounts_signed_in_to_one_account_name_each_other`: both named, no span: from a first
  read of both, from the stored state (`stored_all`, `latest`) and in the read that stores nothing
  (with no store, which stays absent); an account that left the config isn't named.
- `test_two_homes_swapped_are_two_changes_and_no_same_as`: both changed, no `same_as`, stored and
  not stored.
- `test_the_read_that_stores_nothing_works_a_change_out_in_memory`: a changed one gives the span
  start it would have, a matching one shows no change while a stored span is open; no span
  written.
- `test_accounts_limits_and_doctor_say_the_change_and_its_fixes_from_one_text`: `accounts` text and
  `--json`, `limits --no-pull`, `/api/limits`'s value and doctor's row (a warning, fix
  `CHANGED_FIX`) all carry `signin.words`' text.
- `test_doctors_row_names_a_change_and_ignored_keys_with_both_fixes`.
- `test_doctor_writes_nothing[span|step-seven|none]`: every table's rows and the version are the
  same before and after; no store stays absent.
- `test_a_store_at_step_seven_opens_at_eight_with_its_rows_as_they_were`: the step on a store made
  from the first seven steps with rows in readings, plan epochs, sign-in reads and account sign-ins;
  no digest, no span; the next read sets the digest and opens nothing.
- `test_the_signed_in_name_is_kept_and_shown_nowhere[mixed-case|spaces|non-ascii|lone-surrogate]`:
  a first read, a match, a change, a signed-out read naming it, an unparsable answer holding it,
  a non-boolean `loggedIn` beside it, a timeout whose exception carries it, an exception raised
  inside the read, a read that stores nothing; then `add_claude`, an index pass, `accounts` and
  `limits` (text and JSON), doctor's row, `/api/limits`'s value, a dry notice pass, `repr` and
  `as_dict` of every `Result`, stdout, stderr and log records. The name, its folded form and the
  part before `@` (in the pieces a lone surrogate leaves) are in no table of readings.db or
  index.db, in neither file's bytes nor their `-wal`, and in no output. The digest is in
  readings.db and nowhere else. Checked once: with the name put into the non-boolean reason the
  test fails for all four names (it reports needle indexes, never the name); restored, it passes.
- `test_migration_adds_the_signin_tables_to_an_existing_readings_store` (existing): pinned to
  `STEPS[:6]`.

packages/usage `tests/test_index.py`

- `test_a_file_is_filed_whole_by_its_first_request`: first request inside a span: no account; one
  begun before keeps its account for later requests, read from its cursor and from the start
  (rebuild); one with no request takes its lane's.
- `test_a_file_indexed_before_the_change_was_seen_is_put_right_without_a_read`: put right by the
  next pass with no read (reads counted); the span's end gives it back.
- `test_a_rebuild_files_every_file_as_the_pass_did_here_and_in_workers`: before, at the start,
  inside, after the end; the same after a rebuild in this process and in two worker processes.
- `test_a_readings_store_that_cant_be_read_keeps_stored_accounts_and_gives_new_files_none`: a
  newer store; `readings_error` says it; stored files keep their accounts (with and without), a
  new Claude file gets none, a new Codex file gets its account.
- `test_a_pass_with_no_readings_store_creates_none_and_files_by_its_lane`.
- `test_a_span_of_a_harness_with_no_sign_in_command_changes_none_of_its_files`.
- Every pass in these goes through the file's `run`, which asserts `store.check` is clean.

## Suites run (this sandbox, Linux, Python 3.12, umask 022, as an ordinary user)

| run | result | wall |
|---|---|---|
| packages/moxi, whole suite, `-n 4` | 6429 passed, 185 skipped, 0 failed | 105 s |
| packages/usage, whole suite, `-n 4` (final, on the commit) | 2110 passed, 3 skipped, 0 failed | 26 s |
| packages/usage, `-m browser`, `-n 4` | 188 passed | 304 s |
| `moxi-dev check --static` | exit 0, every step pass | 354 s |
| `moxi-dev check --only lint` | fails only on deptry's `_wmi` in packages/moxi-dev/tests/test_kit.py (known) | |

The browser tests ran with `PLAYWRIGHT_BROWSERS_PATH` set to a folder of links named for the
wanted build (1248) to the installed one (1243).

Timing tests (worker processes): the three new index tests that run passes, one of them with
worker processes, five times under `-n 2`: 3 passed each time (20.5 s with a cold start, then
0.9, 2.1, 1.2, 1.1 s).

Failures met while building, both mine and fixed: doctor's row read a store SQLite can't open
(`test_a_readings_file_that_cannot_be_opened_warns`): the read that stores nothing now ignores a
stored state it can't read; and a late read naming another account still passed its tier through
(found by the CLI test): any read with another digest now gives no tier. No failure is left.

## The scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from 5c1efcae1554473647340c092f1562ed313a7598 .`
over the build commit: exit 0, no finding (it prints only uv's build lines). It is run again over
both commits before the push. My own read of the diff found no home path, machine name, user
name, token or key.

## Readings A to T: what was found

- A (minor): as given. `_signin_status` reads `given.get("who")`, so a row without it gives None.
- B (minor): `_who_digest`: `str.strip()`, `casefold()`, UTF-8, SHA-256 hex. Not a string, empty,
  or unencodable (lone surrogate) names nobody; the encoding error is swallowed in place.
- C (minor): `who_digest`, `matched_at`, `signin_spans`.
- D (minor): open interval; `signin_spans_open` is the unique partial index.
- E (minor, differs from the letter): `_run` still returns a `Result` alone, because an existing
  test calls `signin._run` and reads `.state`. The read is `_read`, returning `(Result, digest)`;
  `_run` wraps it; `_refresh` hands both to `_store`. The new `Result` fields are last, None.
- F (minor): as given. Found beyond it: a read that is not later than the stored one but names
  another account also gives no tier (it would otherwise store the other sign-in's tier). A
  signed-in read that names nobody during an open span still supplies its tier, as before: the
  design's rule is about another digest; foreclosing that is a lead's decision.
- G (minor): as given. Such a late read is still stored in `signin_reads` and `account_signins`
  as before (the existing code keeps an older read too); only the digest work is skipped.
- H (minor): as given (the step-seven test).
- I (minor): every stored result carries the open span's start (`_stored_rows` joins it), held
  results under an hour old included; a read that raised takes it from the store too.
- J (minor): `_with_same_as`; accounts in force from `accounts.all_accounts`; first in their
  order. `latest` and `stored_all` work it out too, which makes `latest` read the config (the room
  check and `api.signin_state` call it); a config that can't be read gives no `same_as` there.
- K (minor): `_preview`, from the store read as it is (nothing created, migrated or written); a
  store SQLite can't read counts as no stored state (before, doctor's read never opened it).
- L (minor): `UPDATE OR REPLACE`: where the copy without an account exists, it is the one
  removed, and the formerly attributed row (its id) stays, now without an account.
- M, N (minor): as given (`unattribute_span`; `add_claude` checks before `_same_as_before`).
- O (minor): done in migrations.py, one file more.
- P (minor): `readings.stored_spans`; `readings_error` starts `sign-in spans: `. A later
  `add_codex:` failure in the same pass overwrites `readings_error` as it always did.
- Q (minor): as given.
- R: what a queued run copied stays. `usage_job_tokens` and `usage_job_windows` are read by
  `jobs.py` and `points.py` (job usage points, the planner tables, work profiles). A run whose
  session file has no account when it ends finds no file under its account in `_ingest_run`:
  `session_state` `not-found`, `telemetry_state` `unavailable`, error "joined source session not
  found".
- S: an implicit account follows the rule (its lane's account id is the harness name). `limits`
  counts readings without an account for it (`include_legacy=not account.configured`), so its
  windows keep showing, and they then include the other sign-in's readings. A user with one
  account who signs its folder in to another account for good keeps an open span: every new
  reading and session file belongs to no account (no rates, profiles, plan epochs or resets for
  it), `accounts`, `limits` and doctor keep saying the change, and the tier stays the old
  account's. The way out is an account with a new id for that folder in the core accounts list;
  its first read sets its digest. No other way was added.
- T (minor): as given; times through `moxi.times.moment`.

## Words of each new state, in full

A changed account (the end is the same after "signed out" and after "sign-in unknown (...)"):

    Main (main): signed in; its folder has been signed in to another account since 2026-12-22 08:34, so its readings count for no account until a read shows its own sign-in again; to put it right, sign the folder back in to this account, point the account at the folder that holds its sign-in, or give this folder an account of its own
    Main (main): signed out; its folder has been signed in to another account since ... (as above)
    Main (main): sign-in unknown (sign-in status printed no JSON object); its folder has been signed in to another account since ... (as above)

Signed in to the same account as another:

    One (one): signed in, tier max, provider plan max_20x; it is signed in to the same account as two; to put it right, sign the folder back in to this account, point the account at the folder that holds its sign-in, or give this folder an account of its own

Both at once join the two parts with "; " before the one fix. Doctor's row: state `warn`, fix
`sign the folder back in to this account, point the account at the folder that holds its sign-in,
or give this folder an account of its own` (with ignored keys: that, then `; and remove those keys
from [[usage_account]] in ...`). An unchanged account's words are as before, to the letter.

## Result as JSON

A changed account (from the hand run below):

```json
{"usage_account_id": "one", "harness": "claude", "state": "signed-in",
 "observed_at": 1797928462.6117835, "tier": null, "provider_plan_id": null, "reason": null,
 "exit_code": 0, "confirmed_tier": "max", "confirmed_provider_plan_id": "max_20x",
 "pending_tier": null, "pending_provider_plan_id": null, "pending_at": null,
 "last_tier_change": 1797928461.946311, "changed_since": 1797928462.1596239, "same_as": null}
```

Signed in to the same account as another:

```json
{"usage_account_id": "one", "harness": "claude", "state": "signed-in",
 "observed_at": 1800000000.0, "tier": "max", "provider_plan_id": "max_20x", "reason": null,
 "exit_code": 0, "confirmed_tier": "max", "confirmed_provider_plan_id": "max_20x",
 "pending_tier": null, "pending_provider_plan_id": null, "pending_at": null,
 "last_tier_change": 1800000000.0, "changed_since": null, "same_as": "two"}
```

## Which core release usage needs

The first core release with `SigninStatus.who`: the one after 0.1.15 (0.1.15 is released
without it). usage's floor stays `moxi>=0.1.14` as CONTRIBUTING asks; the release raises it.
With core 0.1.15, `_read` meets no `who` attribute: `refresh_all` gives every Claude account
"sign-in unknown (sign-in read failed: 'SigninStatus' object has no attribute 'who')".

## The queue's room check for a changed account with marks set

Measured by a script (made-up answers, an explicit account, mark 5h at 80%, `when_unknown`
default `wait`; a reading before the change at 50%, one inside the span at 95% with no account):
right after the reading, room (`under`); once that last reading of the account is older than
`limits.max_age_s` (1 h and 4 h after the change), no room, reason `stale`: "claude 5h was last
reported 64 min ago, past limits.max_age_s, and was under its mark. There is no room until a
newer reading."; after the window's reset time, room again ("5h has reset, so it counts as 0%").
With no reading of the account in the history at all, reason `unread`, no room. Nothing there was
changed. For an implicit account the reading inside the span counts (reading S), so the room
check reads the other sign-in's figures.

## The hand run

Scratch home (HOME, MOXI_HOME and every XDG folder in a fresh folder of my own,
`CLAUDE_CONFIG_DIR` and `MOXI_USAGE_STATE_HOME` unset), a stand-in `claude` first on PATH
answering by the folder in `CLAUDE_CONFIG_DIR` with made-up JSON (`one.person@example.invalid`,
`two.person@example.invalid`). `moxi.harnesses.binary("claude", env)` gave the stand-in before
anything else ran. `<scratch>` stands for that folder.

```
binary: <scratch>/bin/claude

$ python setup.py
accounts: one -> ~/.claude-one, two -> ~/.claude-two
[exit 0]

$ moxi usage accounts
One (one, claude): signed in, tier max, provider plan max_20x
Two (two, claude): signed in, tier pro, provider plan pro
[exit 0]

$ moxi usage accounts
One (one, claude): signed in, tier max, provider plan max_20x
Two (two, claude): signed in, tier pro, provider plan pro
[exit 0]

$ python setup.py swap
accounts: one -> ~/.claude-two, two -> ~/.claude-one
[exit 0]

$ moxi usage accounts
One (one, claude): signed in; its folder has been signed in to another account since 2026-12-22 08:34, so its readings count for no account until a read shows its own sign-in again; to put it right, sign the folder back in to this account, point the account at the folder that holds its sign-in, or give this folder an account of its own
Two (two, claude): signed in; its folder has been signed in to another account since 2026-12-22 08:34, so its readings count for no account until a read shows its own sign-in again; to put it right, sign the folder back in to this account, point the account at the folder that holds its sign-in, or give this folder an account of its own
[exit 0]

$ moxi usage accounts --json
{
  "accounts": [
    {
      "id": "one",
      "name": "One",
      "harness": "claude",
      "default": true,
      "sign_in": {
        "usage_account_id": "one",
        "harness": "claude",
        "state": "signed-in",
        "observed_at": 1797928462.6117835,
        "tier": null,
        "provider_plan_id": null,
        "reason": null,
        "exit_code": 0,
        "confirmed_tier": "max",
        "confirmed_provider_plan_id": "max_20x",
        "pending_tier": null,
        "pending_provider_plan_id": null,
        "pending_at": null,
        "last_tier_change": 1797928461.946311,
        "changed_since": 1797928462.1596239,
        "same_as": null
      },
      "configured_plan": null
    },
    {
      "id": "two",
      "name": "Two",
      "harness": "claude",
      "default": false,
      "sign_in": {
        "usage_account_id": "two",
        "harness": "claude",
        "state": "signed-in",
        "observed_at": 1797928462.6117835,
        "tier": null,
        "provider_plan_id": null,
        "reason": null,
        "exit_code": 0,
        "confirmed_tier": "pro",
        "confirmed_provider_plan_id": "pro",
        "pending_tier": null,
        "pending_provider_plan_id": null,
        "pending_at": null,
        "last_tier_change": 1797928461.946311,
        "changed_since": 1797928462.1596239,
        "same_as": null
      },
      "configured_plan": null
    }
  ]
}
[exit 0]

$ moxi usage limits --no-pull
One           5h unavailable (no Claude session has reported this window in the last 8 days)   7d unavailable (no Claude session has reported this window in the last 8 days)
Two           5h unavailable (no Claude session has reported this window in the last 8 days)   7d unavailable (no Claude session has reported this window in the last 8 days)
codex         5h unavailable (no Codex reading of this window in the last 8 days)   7d unavailable (no Codex reading of this window in the last 8 days)
muse          7d unavailable (no Muse Code reading of this window in the last 8 days)
grok          7d unavailable (no Grok Build reading of this window in the last 8 days)
antigravity   5h unavailable (no Antigravity reading of this window in the last 8 days)   7d unavailable (no Antigravity reading of this window in the last 8 days)
note: One (one): signed in; its folder has been signed in to another account since 2026-12-22 08:34, so its readings count for no account until a read shows its own sign-in again; to put it right, sign the folder back in to this account, point the account at the folder that holds its sign-in, or give this folder an account of its own
note: Two (two): signed in; its folder has been signed in to another account since 2026-12-22 08:34, so its readings count for no account until a read shows its own sign-in again; to put it right, sign the folder back in to this account, point the account at the folder that holds its sign-in, or give this folder an account of its own
[exit 0]

$ moxi doctor usage
ok    usage  module  present: moxi-usage 0.2.2
ok    usage  settings  no config file: every key at its default
off   usage  timer notice  no supervisor on this system (no systemd user manager)
ok    usage  store index  <scratch>/moxi/state/usage/index.db: not created yet
ok    usage  store index_lock  <scratch>/moxi/state/usage/index.lock: not created yet
ok    usage  store readings  <scratch>/moxi/state/usage/readings.db: 116.0 KB
ok    usage  store notices  <scratch>/moxi/state/usage/notices.json: not created yet
ok    usage  store marks  <scratch>/moxi/state/usage/marks: not created yet
ok    usage  store ceiling  <scratch>/moxi/state/usage/ceiling: not created yet
ok    usage  store stop  <scratch>/moxi/state/usage/stop: not created yet
ok    usage  store restart_point  <scratch>/moxi/state/usage/restart-point.json: not created yet
ok    usage  store snapshot  <scratch>/moxi/data/usage/models-snapshot.json: not created yet
ok    usage  store  <scratch>/moxi/state/usage; launcher has not recorded a queue tick yet
warn  usage  accounts  configured: one (claude), two (claude). One (one): signed in; its folder has been signed in to another account since 2026-12-22 08:34, so its readings count for no account until a read shows its own sign-in again; to put it right, sign the folder back in to this account, point the account at the folder that holds its sign-in, or give this folder an account of its own; Two (two): signed in; its folder has been signed in to another account since 2026-12-22 08:34, so its readings count for no account until a read shows its own sign-in again; to put it right, sign the folder back in to this account, point the account at the folder that holds its sign-in, or give this folder an account of its own  fix: sign the folder back in to this account, point the account at the folder that holds its sign-in, or give this folder an account of its own
ok    usage  models.snapshot  the model table in effect is the shipped table, of 2026-10-30, 53 days old (a warning past 120 days)
ok    usage  models.unpriced  no token index yet, so no model has been seen
ok    usage  index  no token index yet: `moxi usage index` builds it, and each report builds it first
ok    usage  codex.imports  no pass has read Codex's rollouts yet
ok    usage  points  bundle v1 11f4856ca81c; 0 of 8 accounts have complete plans; 0 attributed requests and 0 attributed window readings available (each rate collects until 5 qualifying intervals)
ok    usage  marks  0 sessions with fired marks kept; deleted 0 fired-mark files and 0 stop latches older than 7 days and the ceiling markers of 0 agents older than 7 days
ok    usage  turns  turns is installed; usage registers after-tool (the warn-at mark, with its floor), prompt (the lines still waiting for the session), gone (forgetting a session's fired marks), usage (Claude limits), codex_limits (Codex limits from the app-server), and the guards usage.ceiling (the worker ceiling, off until turned on) and usage.stop (the stop, on in a session whose launch set a stop mark)
off   usage  notices  limit notices are off
ok    usage  windows  claude 5h: not read in the last 8 days; claude 7d: not read in the last 8 days; codex 5h: not read in the last 8 days; codex 7d: not read in the last 8 days; muse 7d: not read in the last 8 days; grok 7d: not read in the last 8 days; antigravity 5h: not read in the last 8 days; antigravity 7d: not read in the last 8 days
[exit 0]

$ python store_one.py
.claude-one added 1
.claude-two added 1
reading ('hand-0', None, None)
reading ('hand-1', None, None)
span ('one', 1797928462.1596239, None)
span ('two', 1797928462.1596239, None)
[exit 0]

$ python setup.py
accounts: one -> ~/.claude-one, two -> ~/.claude-two
[exit 0]

$ moxi usage accounts
One (one, claude): signed in, tier max, provider plan max_20x
Two (two, claude): signed in, tier pro, provider plan pro
[exit 0]
```

## The start commit's code on this store

A `git worktree` of the start commit in a folder of my own (removed by its full name after),
its `moxi` and `moxi_usage` sources first on `PYTHONPATH`, the same scratch home, after the run
above (the store at step 8):

```
older code: <worktree>/packages/moxi/src/moxi/__init__.py <worktree>/packages/usage/src/moxi_usage/__init__.py steps 7
store version 8

$ moxi usage accounts
moxi usage accounts: <scratch>/moxi/state/usage/readings.db is at schema version 8, newer than the 7 this version knows; upgrade the module that owns it
[exit 3]

$ moxi usage limits --no-pull
moxi usage limits: <scratch>/moxi/state/usage/readings.db is at schema version 8, newer than the 7 this version knows; upgrade the module that owns it
[exit 3]

$ moxi doctor usage
ok    usage  module  present: moxi-usage 0.2.2
ok    usage  settings  no config file: every key at its default
off   usage  timer notice  no supervisor on this system (no systemd user manager)
ok    usage  store index  <scratch>/moxi/state/usage/index.db: not created yet
ok    usage  store index_lock  <scratch>/moxi/state/usage/index.lock: not created yet
ok    usage  store readings  <scratch>/moxi/state/usage/readings.db: 116.0 KB
ok    usage  store notices  <scratch>/moxi/state/usage/notices.json: not created yet
ok    usage  store marks  <scratch>/moxi/state/usage/marks: not created yet
ok    usage  store ceiling  <scratch>/moxi/state/usage/ceiling: not created yet
ok    usage  store stop  <scratch>/moxi/state/usage/stop: not created yet
ok    usage  store restart_point  <scratch>/moxi/state/usage/restart-point.json: not created yet
ok    usage  store snapshot  <scratch>/moxi/data/usage/models-snapshot.json: not created yet
ok    usage  store  <scratch>/moxi/state/usage; launcher has not recorded a queue tick yet
ok    usage  accounts  configured: one (claude), two (claude). One (one): signed in, tier max, provider plan max_20x; Two (two): signed in, tier pro, provider plan pro
ok    usage  models.snapshot  the model table in effect is the shipped table, of 2026-10-30, 53 days old (a warning past 120 days)
ok    usage  models.unpriced  no token index yet, so no model has been seen
ok    usage  index  no token index yet: `moxi usage index` builds it, and each report builds it first
ok    usage  codex.imports  no pass has read Codex's rollouts yet
warn  usage  points  the readings store is at schema version 8, newer than this usage's 7  fix: upgrade moxi-usage
ok    usage  marks  0 sessions with fired marks kept; deleted 0 fired-mark files and 0 stop latches older than 7 days and the ceiling markers of 0 agents older than 7 days
ok    usage  turns  turns is installed; usage registers after-tool (the warn-at mark, with its floor), prompt (the lines still waiting for the session), gone (forgetting a session's fired marks), usage (Claude limits), codex_limits (Codex limits from the app-server), and the guards usage.ceiling (th
off   usage  notices  limit notices are off
warn  usage  windows  the readings store <scratch>/moxi/state/usage/readings.db is at schema version 8, newer than this usage's 7, so which windows have been read cannot be said  fix: upgrade moxi-usage
[exit 0]

$ moxi-usage-notice --dry-run
[exit 0]

$ moxi usage index
pass: 0 sources listed, 0 read, 0 unchanged, 0 imported, 0 gone, 0 held
  limits readings not stored: prune: <scratch>/moxi/state/usage/readings.db is at schema version 8, newer than the 7 this version knows; upgrade the module that owns it; job observations: <scratch>/moxi/state/usage/readings.db is at schema version 8, newer than the 7 this version knows; upgrade the 
  account:one      online   0 files, 0 requests
  account:two      online   0 files, 0 requests
  codex            absent   0 files, 0 requests
  opencode         absent   0 files, 0 requests
  muse             absent   0 files, 0 requests
  grok             absent   0 files, 0 requests
  antigravity      absent   0 files, 0 requests
  pi               absent   0 files, 0 requests
index: 0 files, 0 requests, 0 duplicates, 0 excluded, 0 held; last pass 2026-12-22 08:34:43; version 7
[exit 0]
store version after 8
```

So older code refuses every write and every read that opens the store through `open_store`:
`accounts` and `limits` exit 3 with "newer than the 7 this version knows"; doctor exits 0 with
`points` and `windows` warning, and its accounts row reads sign-in as it always did (no digest,
so no change seen); the dry notice pass exits 0; an index pass exits 0, but stores no limits
readings and no job observations ("limits readings not stored: prune: ... newer ..."), and files
every file under its lane's account (it knows no spans); the next pass of the newer code puts
those rows right without reading them. The version stays 8. A process still running the older
code once the newer one has opened the store (a listener, the notice timer, the launcher's queue
tick, the page server) loses every reading it would write and fails its sign-in reads until it
is restarted on the newer code.

## Deploy steps for the lead

- readings.db takes step 8 the first time the newer usage opens it; the index takes none.
  Restart every usage process together (listeners, the notice timer, the launcher, the page
  server): an older one refuses the store from then on (above).
- Release the core with `who` before, or with, this usage.
- No config or setting changes.

## Owed by the lead

- Windows and macOS: packages/moxi `tests/test_accounts.py`; packages/usage
  `tests/test_signin.py`, `tests/test_index.py`, `tests/test_readings.py`,
  `tests/test_migrations.py`, `tests/test_doctor.py`. The new tests use no path separator, line
  ending or permission; they name folders with `os.path.basename` and take paths from the
  fixtures; every store connection is closed in `finally`.
- A run with two real accounts (not run here, as the rules say).

## Anything else before the local checks

- `latest()` now reads the config (for `same_as`) and so does the room check through it.
- The design's three named surfaces show the change; the usage page shows it only through the
  notes `/api/limits` already carries.
- Readings from before a change was seen are not repaired beyond what the opening read takes
  off; nothing moves to another account.
