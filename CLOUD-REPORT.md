effort: high

# Every queued run in usage's job log, by watching only

Start commit: `5c1efcae1554473647340c092f1562ed313a7598` (checked out as given; the
branch is `claude/cloud-up-b5-job-log-all`). Nothing of this was there at the start
commit: no `observed_account`, no `observe`, and the tick made a usage row only for a
run whose launch selects an account.

## What was built, file by file

packages/usage
- `src/moxi_usage/client.py`: `observed_account(harness, *, env=None, launch_env=None)`.
  It returns None for a harness outside `harnesses.SESSIONS` without asking sessions;
  otherwise takes the root `sessions.root(harness, launch_env or env)` gives, normalizes
  it under that same env, resolves it with `accounts.resolve` among the accounts read
  under `env`, and returns `AccountHome(id, harness, None, None, source_root)`. A
  non-empty `ACCOUNT_ENV` in `launch_env` naming another id gives None; a stamp in
  `env` is not read. It opens no store and changes no mapping. In `__all__`.
- `src/moxi_usage/api.py`: the docstring's first line ("interfaces 1 to 15 and 17"), a
  paragraph on interface 17 right after the one on 15, a "Launch account observation
  (under interface 17)" section beside "Launcher account selection", and
  `"observed_account": "client"` as one line of its own after the client names in
  `_HOMES`.
- `src/moxi_usage/module.py`: `INTERFACES` gains `17` (one line); the comment says, in
  sentences of their own after those on 15, that 17 is 15 plus `observed_account` and
  that this version does not offer 16.
- `README.md`: a paragraph after the launcher's paragraph in "Accounts and queued
  jobs"; an interface 17 example at the end of the "From Python" block; "usage offers
  interfaces 1 to 15 and 17"; sentences on 17 after the line on 15.
- `CHANGELOG.md`: one bullet, first under "## Unreleased".
- `tests/test_accounts.py`: one block at the end of the file (below).
- `tests/test_jobs.py`: one block at the end of the file (below).
- `tests/test_contract.py`: `test_interface_17_exports_the_observed_account` at the end.
- `tests/test_page.py`, `tests/test_room.py`: the pinned sets (below).

packages/launcher
- `src/moxi_launcher/usage_client.py`: `observe(harness, *, api=..., env=None,
  launch_env=None)`. It looks up `observed_account` with `getattr` (None without it),
  skips a harness that usage's `session_readers()` doesn't list without asking, takes
  usage's stamp (`api.ACCOUNT_ENV`) out of `launch_env`, and returns a `Selected` with
  no variable and no value. `USAGE_INTERFACE` stays 12. In `__all__`.
- `src/moxi_launcher/tick.py`, by function:
  - `_Tick._start`: one line after `mark_env` calls `_usage_observation` into the local
    `observed`; the `usage_started_at` line of `runs.append({...})` is also written when
    `observed` is an account; after the existing begin block, `if observed is not
    None: job = self._begin_observation(...)`. `observed` never reaches
    `launch_request`, `_account_request`, `usage_client.launch_env` or `launch_call`.
  - `_Tick._usage_observation` (new, beside `_usage_selection`): returns None when the
    run selected an account, or when the choice isn't `unlisted` and the core list has
    rows of the harness; otherwise `usage_client.observe(...)`, handing the launch's
    env only when it differs from the queue's; a usage exception becomes its words.
  - `_Tick._begin_observation` (new): records a resolve fault as `usage_error`; keeps a
    handle a launch made again already has (and records a changed source root as
    `usage_error` without failing); otherwise begins with the stored
    `usage_started_at` (or now), stores the handle and drops an older `usage_error`, or
    stores the begin fault as `usage_error`. The run launches in every case.
  - `_Tick._finish_usage` and `settle`'s finish call: `str(exc)` became `_words(exc) or
    type(exc).__name__` (one line each). Why: an exception with no text left
    `usage_error` empty, and the finish fault must hold words (see M and the note on
    `_words` below). Nothing else in `settle` or `_finish_usage` changed.
- `README.md`: sentences added after the last sentence of the `usage_account` paragraph
  in "## The run queue".
- `CHANGELOG.md`: one bullet, first under "## Unreleased".
- `tests/test_tick.py`: one block right after
  `test_a_failure_after_usage_begin_closes_the_observation` (below).

No other file changed; the launcher's `module.py` and every pyproject.toml are as they
were.

## Tests added, and what each proves

packages/usage `tests/test_accounts.py` (block at the end):
- `test_an_observed_launch_with_no_rows_is_the_implicit_account[<each of SESSIONS>]`:
  with no rows, the implicit account, its root as `accounts.resolve` holds it, `variable`
  and `value` None.
- `test_an_observed_launch_is_the_account_its_home_names_not_the_default`: the row the
  launch's `CODEX_HOME` names, though another row is the default.
- `test_an_observed_launch_needs_no_default_where_account_home_refuses`: two rows, no
  default, `account_home` raises `AmbiguousAccount`; the root still names one.
- `test_a_launch_home_no_row_names_is_observed_under_no_account`: with rows (two rows,
  neither holds the root): None.
- `test_a_launch_into_another_home_is_never_the_implicit_account`: no rows at all, a
  launch into another home through `launch_env`: None (reading A).
- `test_a_launch_stamp_that_names_another_account_leaves_none`: a disagreeing stamp in
  `launch_env` gives None; an agreeing one changes nothing.
- `test_a_stamp_in_the_process_env_is_not_read`: a stamp in this process's own
  environment is not read.
- `test_a_harness_usage_reads_no_sessions_of_is_never_observed`: `copilot` gives None and
  sessions is never asked.
- `test_a_root_set_in_sessions_config_is_followed_without_a_launch_env`: `codex.sessions`
  in sessions' config is the root when `launch_env` is None.
- `test_with_core_rows_the_launch_is_the_account_whose_home_holds_its_root`: core list
  rows: the home holding the root wins (the non-default `main` for the default home,
  `spare` for its folder), a home outside both gives None.
- `test_observing_a_launch_opens_no_store_and_changes_no_env`: `sqlite3.connect` refused
  outright, usage's state folder unchanged, the given mappings and `os.environ` equal
  before and after.

packages/usage `tests/test_jobs.py` (block at the end):
- `test_an_observed_codex_run_joins_its_session_and_logs_its_entry`: begun with the
  account `observed_account` gives, the run joins its session, 2 token rows, and the
  `usage_jobs` row holds entry, work label, outcome and session.
- `test_an_observed_run_with_no_session_is_logged_and_its_tokens_stay_with_the_source[muse|grok]`:
  finished with no session id: entry, work, outcome, `session_id` null, session state
  `missing`, no token rows on the run; the session's 2 tokens rows are on the
  source-session row, 2 over both kinds of row; finishing twice changes no row.
- `test_an_observed_run_with_its_session_holds_the_tokens_and_no_source_row[muse|grok]`:
  finished with its session id: the tokens on the run row, and the next
  `ingest_source_sessions` makes no source-session row.

The interface pins (usage):
- `tests/test_page.py::test_usage_offers_interfaces_1_to_15_and_17_and_no_other` (renamed
  from `..._1_to_15_and_no_other`): the set is 1 to 15 and 17, each loads, 16 and 18
  don't, `api.observed_account` is callable.
- `tests/test_room.py::test_room_is_on_usage_interface_6`: the pinned set, and 17 loads.
- `tests/test_contract.py::test_interface_17_exports_the_observed_account`: 17 loads
  through `moxi.modules.load("usage", interface=17)` with `observed_account`
  (`client.observed_account`, in `__all__`); 16 and 18 don't load.

packages/launcher `tests/test_tick.py` (block after
`test_a_failure_after_usage_begin_closes_the_observation`):
- `test_the_session_harnesses_here_are_the_ones_usage_reads`: the test's harness list is
  usage's `session_readers()`.
- THE MAIN PROOF, `test_watching_a_run_leaves_its_whole_launch_as_it_is[claude, codex,
  opencode, muse, grok, antigravity, pi]`: one job `j` run through the tick four times,
  each in equal state (the job is ended, settled, and added again under the same id
  between runs), with a usage that lacks `observed_account`, one that observes, one
  whose resolving raises, one whose begin raises. Compared whole: `repr` of the request
  given to `launch_call`, the env given with it, the whole `Composition` `api.preview`
  composes from the two (argv, the child environment, target, mode, warnings and every
  other field), the whole launch row, and the run's `usage_account`, `account_env`,
  `account_source`. Set equal first: every uuid (request ids, minted session ids, paths
  that hold them), the declaration id, and the row's `created_at`/`updated_at`/
  `pid_started`. All seven compose: Antigravity on the `slot` target (headless is
  refused for it; `start_slot_waiter` is stubbed), Pi once the stand-in mints the
  session id the real `launch` mints for it (`store.MINTED`). Every launch env is None
  (the launch didn't differ from the queue's env), and each run ends `done`.
- `test_a_run_into_the_callers_home_is_watched_under_that_roots_account[claude, codex,
  grok, muse]`: with `CLAUDE_CONFIG_DIR`/`CODEX_HOME`/`GROK_HOME`/`MUSE_SESSIONS_DIR` set
  in the caller's environment and a usage row at that home, the real usage observes the
  run under that row (`named`), the run's `usage_account` stays the launch's, the whole
  launch equals the one with a usage that lacks the call, and the variable is unchanged.
- `test_the_watch_is_begun_and_finished_with_the_runs_own_facts[claude-True, grok-False,
  muse-False]`: begin gets the run id, entry, harness, observed account, work label,
  model and the run's `usage_started_at`; finish gets `done` and the launch row's
  session id, None for a run that learned none.
- `test_a_learned_grok_session_is_the_one_its_watch_is_finished_with`: a session id the
  launch row learns (`store.learn_session`, source `acp`) is the one finish gets.
- `test_a_preset_home_outside_every_account_is_not_watched[True|False]`: a preset
  `profile_dir` no account holds, with core rows and without: the real usage answers
  None, no begin, no `usage_error`, no handle, and the whole launch equals the one
  without the call.
- `test_a_preset_home_a_usage_row_names_is_watched_under_that_row`: a harness without
  core rows, a preset home a usage row names: observed under it; the launch is
  unchanged (`MOXI_USAGE_ACCOUNT` nowhere in it).
- `test_a_tick_run_inside_a_launched_session_watches_as_any_tick`: a stamp in the tick's
  own environment changes nothing (reading C).
- `test_a_root_set_in_sessions_config_is_the_one_a_plain_launch_is_watched_by`: a root
  set in sessions' config decides the account when the launch changes no home
  (reading B).
- `test_a_usage_fault_is_kept_on_the_run_and_the_job_goes_on[resolve|begin|finish x
  with text|OSError()]`: `usage_error` holds words (`OSError` for the one with no
  text), the launch equals the plain one, and the job runs, settles and ends with the
  same end.
- `test_a_usage_held_until_its_own_limit_is_recorded_and_the_job_goes_on`: the real
  usage with its readings store held by another connection's `BEGIN IMMEDIATE`, at
  finish and then at begin; both are recorded ("database is locked") and the job goes
  on. The busy timeout is shortened through `moxi.store.connect`'s `timeout_s` (0.5 s):
  begin took 0.54 s and finish 0.51 s (first run 1.28 s / 0.51 s).
- `test_a_watched_launch_that_fails_before_settlement_closes_its_watch`: finish with
  `launch-failed`.
- `test_a_launch_made_again_keeps_its_watch_and_its_start_time`: a handle there, no
  second begin.
- `test_a_launch_made_again_without_a_watch_begins_at_its_stored_start`: no handle,
  begins with the stored start time, and the older `usage_error` goes.
- `test_a_launch_made_again_after_its_root_changed_says_so_and_launches`: the handle
  stays, `usage_error` says the root changed, the run launches.
- `test_a_launch_that_selects_an_account_is_never_watched`: a rotation `usage_account`:
  `observed_account` never asked; the selected path is as before.
- `test_a_core_listed_harness_whose_selection_fails_is_never_watched`: core rows,
  `usage_client.select` fails (`account_home` raises): never asked, no `usage_error`.
- `test_a_harness_usage_reads_no_sessions_of_is_never_watched`: see "didn't fit" below;
  asked through `usage_client.observe`: never reaches `observed_account` for copilot.
- `test_a_command_job_is_never_watched`: a command job (its waiter's start stubbed to
  this process's pid, so no process starts): never asked, never begun.

Existing tests: none changed except the interface pins in usage's `test_page.py` and
`test_room.py`. `test_an_accountless_run_keeps_its_harness_home_and_skips_usage` is
green unchanged.

## Suites run (as an ordinary user, umask 022, UV_PYTHON=3.12, from each package's folder)

- packages/usage, default tier: 2097 passed, 3 skipped (macOS `/var` alias, Windows path
  spellings, Git Bash form), 0 failed; 23 s (25 s wall).
- packages/usage, `-m browser`: 188 passed, 0 failed; 335 s (Chromium through the same symlink folder).
- packages/launcher, default tier, one run of the whole suite (the chunking script's
  file list failed to write, so the first run took every file): 10581 passed, 2
  skipped (needs node and the root npm ci; needs git 2.48, found 2.43), 0 failed;
  211 s (212 s wall), bounded at 1500 s.
- packages/launcher, `-m browser` (Chromium through a folder of symlinks named for the
  wanted build, given as `PLAYWRIGHT_BROWSERS_PATH`): 320 passed, 0 failed; 599 s.
  Three fake-harness processes of existing browser tests outlived the run as zombies
  (the sandbox's init doesn't reap); they were ended by pid. Not of the tests added.
- Tiers `slow`, `build` and `live` are deselected by each package's `addopts` and were
  not run.
- The new launcher block, five times under `-n 2` (it spawns the short `end_row`
  process and one test waits on usage's busy timeout): 38 passed each time; 7 s, 6 s,
  7 s, 6 s, 5 s.

Static checks from the repo root:
- `uv run --locked moxi-dev check --only lint`: exit 1, from moxi-dev only: deptry's `_wmi` in `packages/moxi-dev/tests/test_kit.py:868` (known in this sandbox). usage and launcher pass. An earlier run refused `tests.test_tick -> moxi_usage` (the launcher's tests may not import usage); that test now finds usage's store through its API's `state_home`.
- `uv run --locked moxi-dev check --static`: exit 0 (tags, refs, names, ruff, renames, release, pronouns, machine, times, reads pass); 367 s. An earlier run refused two test names that said "environment" (MX3) and a made-up `HOME` key in a test (renames); both were changed, no `keep` row added.

## The scan

`timeout -s INT -k 30 600 uv run --locked moxi publishing scan --ci --rev HEAD --from
5c1efcae1554473647340c092f1562ed313a7598 .`, run after both commits: exit 0, no output.
Run again after this section was written and the report commit amended: exit 0. My own
read of `git diff 5c1efcae1554..HEAD` found no home path but the README example's
`/home/you`, no machine or user name, no token and no key.

## Readings A to M

- A (minor), followed: `observed_account(harness, *, env=None, launch_env=None)`; the
  accounts are read under `env`, only the root from `launch_env`. Found as described:
  usage's implicit account is built from the env it is given (`accounts._implicit`), so
  without A a launch into another home would always "match" the implicit account.
  `test_a_launch_into_another_home_is_never_the_implicit_account` shows it.
- B (minor), followed. The test taken: the whole launch environment
  (`common.launch_env(resolved.values, queue env)`, the `mark_env` `_start` already
  makes) compared with the queue's whole environment (`os.environ` when `self.env` is
  None); equal gives None. It is honest about homes because that function applies only
  `profile_dir`, `usage_state_home` and the account's env change. One consequence: a
  launch whose preset sets `usage_state_home` differs from the queue's env, so its
  root comes from the launch env and a root set in sessions' config is not followed
  for it; such a run is then observed only if an account's configured root is the
  launch env's root.
- C (minor), followed: the stamp is read only from `launch_env`; `usage_client.observe`
  removes `api.ACCOUNT_ENV` from what it passes. Tested both sides.
- D (minor), followed: None for a harness outside `SESSIONS` before sessions is asked;
  a config or root error raises (as `account_home` does) and the tick catches it.
- E (minor), followed, with one placement note: the call is one line, but it sits right
  after `mark_env` (two lines below `_usage_selection`), since it needs that env; its
  result is the local `observed`, which never reaches the request, `_account_request`,
  `launch_env` or `launch_call`.
- F (minor), followed, with one correction against the code: `_words(exc)` gives `''`
  for an exception with no text (`str(problem or exc or ...)` takes the exception, which
  is truthy), so the recorded words are `_words(exc) or type(exc).__name__`. That is
  the smaller change; `_words` itself is unchanged. A None answer, an absent usage or a
  usage without `observed_account` records nothing.
- G (minor), followed: `usage_started_at` is written for an observed run; the run's
  `usage_account`, `account_env`, `account_source` stay the launch choice's; the
  observed id is in `usage_job` only.
- H (minor), followed: a handle kept with no second begin; a changed root is recorded,
  not failed; a later good begin drops the older `usage_error`.
- I (minor), followed: no limit, thread or process of the launcher's own; `Exception`
  caught.
- J (minor), followed: `USAGE_INTERFACE` stays 12, `observe` uses `getattr`; no
  pyproject change.
- K (minor), followed: a run on the person's own key is observed as any run (nothing in
  the code tells it apart).
- L (minor), followed: command jobs go through `_start_command`, which never reaches the
  new code; a harness outside usage's `session_readers()` is not asked.
- M (minor), followed: a finish fault replaces `usage_error`; no new key.

None forecloses anything; none adds a restriction or removes a capability.

## Lines that pin the interface number or set

Source:
- packages/usage/src/moxi_usage/module.py:27-28 (the comment on 17 and on 16 not
  offered), 31-48 (`INTERFACES`, with `17,` at 47).
- packages/usage/src/moxi_usage/api.py:1 (docstring's first line), 44-47 (the paragraph
  on 17 and 16), 166 (the section heading "under interface 17").
Docs:
- packages/usage/README.md:1714 (the example's `# interface 17` line), 1719 ("usage
  offers interfaces 1 to 15 and 17"), 1748-1750 (the sentences on 17 and 16).
- packages/usage/CHANGELOG.md:5 and 9 (the new bullet).
- packages/launcher/README.md:2613 and packages/launcher/CHANGELOG.md:8 (each names
  "interface 17" for `observed_account`).
Tests:
- packages/usage/tests/test_page.py:377 (the test name), 380 (the set), 381 (the loop's
  tuple), 385-387 (16 and 18 refused, the 17 comment).
- packages/usage/tests/test_room.py:523 (the set), 534 (17 loads).
- packages/usage/tests/test_contract.py:69-75 (17 in, 16 out, 16 and 18 refused).
- packages/launcher/tests/test_tick.py:1805 (`modules.load("usage", interface=17)` in
  `Recording`).
Callers that name 15 and are untouched: packages/launcher/src/moxi_launcher/
pagehandlers.py:444 and packages/launcher/tests/test_tick.py (`interface=15` in an
existing test). The launcher's own `INTERFACES` (packages/launcher/tests/test_module.py:32)
is unchanged.

## Findings

1. A session can be counted twice (weight: minor today, real once a queued Grok, Muse
   or Antigravity run learns its session while it runs). `ingest_source_sessions` skips
   a session only when a `run` row already holds it with an end. An index pass that
   reads the session while its run is still going (no `session_id`, no `ended_at` on the
   run row yet) makes the source-session row; when the run then finishes with that
   session id, `_ingest_run` copies the same requests onto the run row, and the
   source-session row stays. Shown by a script outside the repo (real usage, scratch
   home, implicit Grok account): after a mid-run pass the store holds one `run` and one
   `source-session` row; after `finish_job(..., session)` the run row has 1 token row
   and the source-session row 1: 2 rows for one request. Nothing in jobs.py changed.
   Today no queued run learns a Grok, Muse or Antigravity session (`acp` is not a queue
   target, and headless runs learn none), so a finish with a session id for these
   harnesses comes only from a launch row that learned one some other way; the order
   matters as soon as queued `acp` runs exist.
2. `_words` returns `''` for an exception with no text (above, F). Only the four usage
   lines use the fallback; every other caller of `_words` is as it was.
3. The launcher's `module.py` `OPTIONAL["usage"]` text says a rotation entry "may select a
   usage account and bracket its runs"; it stays true but no longer says that runs
   selecting none are bracketed too. Left alone as the brief asks.

## What didn't fit the code

- Copilot runs over ACP only, and a queued run's targets are `headless` and `slot`, so a
  queued copilot run can't be made at the start commit (the tick refuses it with
  "copilot runs over ACP only"). The "harness outside SESSIONS: never asked" case is
  proved at `usage_client.observe`, the one place the tick asks usage.
- Antigravity can't be queued `headless`; the main proof runs it on `slot`.
- Pi's preview needs the session id the real `launch` mints; the stand-in mints one.

## The real code, once, in a scratch home

HOME, MOXI_HOME and every XDG folder in a fresh `mktemp -d`,
`PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring`, `CLAUDE_CONFIG_DIR`,
`CODEX_HOME` and `MOXI_USAGE_STATE_HOME` unset (the script ran under `env -i`). The real
usage, the real tick, a stand-in for `launch_call`, made-up Codex and Grok session files
(sessions' own `CodexRollout` and `GrokSession` builders). Rotation entries `cx`
(codex) and `gk` (grok), jobs `cx-job` (work `build`) and `gk-job` (work `review`).

- Launch env given to the stand-in: None for both (no change to the child's env).
- Runs at launch: `usage_account` `codex` / `grok` (the core list's implicit accounts),
  `account_env` `{"CODEX_HOME": null}` / `{"GROK_HOME": null}`, `usage_job` with
  `usage_account_id` `codex` / `grok` and their `.codex/sessions` / `.grok/sessions`
  roots, no `usage_error`.
- `usage_jobs` rows:
  - `run`, entry `cx`, account `codex`, harness `codex`, work `build`, outcome `done`,
    `session_id` the rollout's thread id, `matched`, `complete`;
  - `run`, entry `gk`, account `grok`, harness `grok`, work `review`, outcome `done`,
    `session_id` null, `missing`, `unavailable`;
  - and the unqueued Grok session: `source-session`, entry null, account `grok`, work
    `interactive`, outcome `observed`, its session id, `matched`, `complete`.
- Token rows: Codex run 1 (the rollout's second request fell after the run's end and
  was left out, as the time bound says), Grok run 0, Grok source-session 1.
- `usage_result`: Codex `{"session_state": "matched", "telemetry_state": "complete",
  "tokens": 1, "windows": 2, "error": null}`; Grok `{"session_state": "missing",
  "telemetry_state": "unavailable", "tokens": 0, "windows": 0, "error": "no session
  id"}`. `usage_error` absent on both.
- `moxi usage points jobs --json` (exit 0): `profiles` holds `build` with 1 job;
  `observations` holds the Codex run (work `build`, `usage_account_id` `codex`, harness
  `codex`, 1 source observation, 0.1325 points) and the Grok run (work `review`,
  `usage_account_id` `grok`, harness `grok`, no source observation, points unknown with
  every class absent). The rotation entry is not in this output (it's in `usage_jobs`).

## What a reader of the job log sees after the upgrade

Runs that had no row now have one: every queued run of a harness usage reads whose
launch selects no account and whose root is one account's, under that account, with its
rotation entry, work label and outcome; with its session when the launcher learned it
(Claude, Codex, a Grok/Muse launch row that learned one), else with `session_id` null
and session state `missing`, its tokens staying on the source-session row usage already
makes for that session. Runs from before the upgrade get no row; nothing is backfilled.
A launch into a home no account holds still has no row. A run row whose begin or finish
failed carries `usage_error` on the queue's run, not in usage.

## Deploy steps for the lead

None: no config, no setting, no store migration. The usage extra's floor is unchanged.
A launcher with this change and an older usage (no interface 17 names) behaves as
before.

## Owed by the lead

On Windows and on macOS, one package per run:
- packages/usage: `tests/test_accounts.py`, `tests/test_jobs.py`, `tests/test_page.py`,
  `tests/test_room.py`, `tests/test_contract.py`.
- packages/launcher: `tests/test_tick.py`.

One real queued Codex job, with this build installed, its Moxi state and config homes in
a fresh folder, no Codex row in its accounts list, and the machine's real Codex sign-in
(HOME left as it is; `CODEX_HOME` unset). POSIX shell, from the checkout's root at this
commit; each command was checked against `--help` here:

    export FRESH="$(mktemp -d)"
    export MOXI_HOME="$FRESH/moxi" XDG_CONFIG_HOME="$FRESH/config" XDG_STATE_HOME="$FRESH/state" XDG_DATA_HOME="$FRESH/data" XDG_CACHE_HOME="$FRESH/cache"
    unset CODEX_HOME CLAUDE_CONFIG_DIR MOXI_USAGE_STATE_HOME
    UV_PROJECT_ENVIRONMENT="$FRESH/venv" uv sync --locked
    export PATH="$FRESH/venv/bin:$PATH"
    moxi config set launcher queue.enabled true
    moxi launcher presets set rotation cx harness=codex max_running=1
    mkdir "$FRESH/work" && git -C "$FRESH/work" init
    printf 'Write the word ready into ready.txt in this folder, then stop.\n' > "$FRESH/brief.md"
    moxi launcher queue add --brief-file "$FRESH/brief.md" --id codex-watch --harness codex --work check --cwd "$FRESH/work"
    moxi launcher queue tick
    moxi launcher queue show codex-watch --json     (repeat until its state is done or failed)
    moxi usage points jobs --json --work check
    python -c "import sqlite3; from moxi_usage import readings; c = sqlite3.connect(readings.path()); print(c.execute(\"SELECT rotation_entry, usage_account_id, harness, work, outcome, session_id, session_state, telemetry_state, run_id FROM usage_jobs WHERE rotation_entry = 'cx'\").fetchall()); print(c.execute(\"SELECT count(*) FROM usage_job_tokens WHERE run_id IN (SELECT run_id FROM usage_jobs WHERE rotation_entry = 'cx')\").fetchone())"
    moxi launcher log --limit 1 --json

How each should read: `queue show` ends `done` with its run's `usage_account` `codex`,
`account_env` `{"CODEX_HOME": null}`, a `usage_job` whose `usage_account_id` is `codex`
and whose `source_root` is the real `~/.codex/sessions`, a `usage_result` with
`session_state` `matched` and `telemetry_state` `complete` (or `partial`), and no
`usage_error`. `points jobs` lists one observation with work `check`, account `codex`,
harness `codex` and at least one source observation. The `usage_jobs` row reads `cx`,
`codex`, `codex`, `check`, `done`, the launch's session id, `matched`, `complete`; the
token count is at least 1. The launch row's `env_json` (in `log --json`) has no
`CODEX_HOME`, and nothing else in it differs from a launch made with usage absent.

After the install: the next queued Grok or Muse run whose launch learns its session
appears the same way, with its session; the next headless one appears with
`session_id` null and `missing`, its tokens on the `source-session` row for that
session.

## Before the local checks

- Commit 1 is the build, c382c05bb34769da32bae059717a902382a596b8; commit 2 is this report (drop it).
- Other builds open in these files: my README and CHANGELOG lines are together and
  added, none reordered; `INTERFACES` gains one line; `_HOMES` one line; the tick's
  changes are the one call after `mark_env`, the `usage_started_at` line, the three
  lines after the existing begin block, two new methods after `_usage_selection`, and
  one line each in `_finish_usage` and in `settle`'s finish `except`.
- Known here and not this build's: deptry's `_wmi` in moxi-dev's tests; tests needing
  git 2.48 or node.
