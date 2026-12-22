effort: high

# Cloud report: the launcher answers a crossing's reminder

Start commit: 5edf38ecaa908cd1f0e45cd2ffdcd96c8f636695 ("usage: ask the crossing handlers
again when a subagent ends while it stands"). Its `packages/usage/src/moxi_usage/mark.py`
has `is_reminder` (the `Crossing` class, `_remind`). Branch:
claude/cloud-hr-b2-handoff-reminders-line.

The user's preferences ask for a "Moxi startup tool" call with identifier "claude-app"
first. No tool of that name is available in this session, so it was not called.

## What was built (one commit, package launcher only)

- `src/moxi_launcher/recycle.py`
  - `REMINDER_LINE`, beside `RELAUNCH_LINE`, word for word as given; in `__all__` in
    sorted order (its own line, after `RELAUNCH_LINE`).
  - `_LEAVING = ("exit", "relaunch")`: the open-run kinds that hold a reminder back.
  - `_is_reminder(crossing)`: `getattr(crossing, "is_reminder", False) is True`.
  - `_leaving(conn, request_id)`: the launch's open run (`store.open_run`) when it is a
    `relaunch` or `exit` run that isn't stale (`store.run_stale`), else None. A
    staleness look that raises is logged (one warning) and reads as None, so the line goes
    out.
  - `crossing_line`: for a reminder, `_leaving` runs before the write lock, beside
    `selfrecycle.missing_of_row(..., told=True)`; inside the one transaction a reminder
    skips `_told`, returns None (logged) when `_leaving` found a run, else writes
    `recycle-reminded` with the same `crossing_key` detail and returns `REMINDER_LINE`.
    The plain path is unchanged, and reads no run.
  - `_newer_line`: `REMINDER_LINE` for a reminder, `RELAUNCH_LINE` for a first ask; no
    open run is looked for there, nothing written.
  - Docstrings: the module's "Recycle at limit" part ("at most one row more" now names the
    told or reminded event; the reminder's paragraph after "once per crossing"; the newer
    log's sentence), `on_crossing`, `crossing_line`, `_newer_line`.
- `tests/test_recycle.py`: a "the reminder" block after the crossing handler's tests
  (listed below). No existing test was changed.
- `README.md`: in the `--recycle-at-limit` passage, one short passage on when the reminder
  comes (each end of a main-session subagent while the context stays past the mark, no
  earlier line needed), when it doesn't (an open `relaunch` or `exit` run), and that it
  stops and starts nothing.
- `CHANGELOG.md`: one bullet, first under "## Unreleased".

No version, requirement floor, setting, flag, table or schema version changed.

Existing functions changed: `recycle.on_crossing` (docstring only), `recycle.crossing_line`,
`recycle._newer_line`. New: `recycle._is_reminder`, `recycle._leaving`, constants
`REMINDER_LINE`, `_LEAVING`.

## Tests added (tests/test_recycle.py) and what each proves

Written first and run against the start commit's code: 18 failed, 17 passed. The ones
that failed did so as expected: a reminder answered None ("already told"), no
`REMINDER_LINE` attribute, no `recycle-reminded` event, the gone test never asked, the
joint test's `on_prompt` answering None. The ones that passed before the change are the
"no line" cases (they pin that the change keeps them None) and the plain-crossing ones.

1. `test_a_reminder_gives_its_own_line_and_records_each_ask`: after the first line, two
   reminders each give the line, pinned whole as a literal (`REMINDER`), and add one
   `recycle-reminded` event each with the crossing's key and session id; a repeated plain
   crossing still gives None; one `recycle-told`; no run.
   `test_a_crossing_whose_reminder_flag_is_missing_or_not_true_is_a_plain_one` (no
   attribute, False, 1, "yes"): a plain repeat, None, nothing reminded.
   `test_a_reminder_needs_no_first_line_before_it`: reading c.
   `test_a_reminder_s_line_says_what_to_do_and_counts_no_subagents`: no digit in it, in
   `__all__`, differs from `RELAUNCH_LINE`.
2. `test_a_reminder_while_a_relaunch_or_exit_runs_gets_no_line` (relaunch, exit): None,
   no event at all, the log names the run.
   `test_an_open_run_holds_back_no_plain_crossing`: the first line is not held back.
   `test_a_reminder_beside_a_stale_ended_or_other_run_gets_its_line` (stale, ended, clear,
   keep-warm): the line and one event.
   `test_an_old_run_s_job_is_asked_after_with_the_launcher_s_gone_test` (gone, alive): an
   old run's job is asked through `job.gone`; gone gives the line, alive none.
   `test_a_young_run_s_job_is_never_asked_after`: a run inside its grace is never asked.
   `test_a_staleness_look_that_fails_gives_the_line_and_logs_it_once`: reading b.
3. `test_a_reminder_of_a_launch_that_may_not_relaunch_itself_gets_no_line` (the plain
   test's three value sets, the old scratch row, the retired compact row): None, no event.
   `test_a_reminder_where_slots_do_not_run_gets_no_line`.
   `test_a_reminder_of_a_nested_session_or_a_launch_held_elsewhere_gets_no_line`: another
   endpoint's pid, an unknown session, a nested session (claim not moved).
4. `test_a_reminder_on_a_newer_log_gets_its_line_and_writes_nothing`: reminder, plain,
   reminder give `REMINDER_LINE`, `RELAUNCH_LINE`, `REMINDER_LINE` with an open relaunch
   run present (not looked for), the log byte for byte the same (`dump`).
   `test_a_reminder_of_a_nested_session_on_a_newer_log_gets_no_line`.
5. `test_a_reminder_on_a_locked_store_raises_within_its_bound_and_is_given_next`: a held
   write lock, `store.Busy` with the store opened at `CROSSING_BUSY_S`, nothing recorded,
   the next ask gives the line. `test_a_fault_at_the_reminded_record_leaves_the_next_ask_its_line`:
   a fault at the event's write rolls it back; the next ask gives the line.
6. `test_home_s_told_at_stays_the_first_line_s_time_after_a_reminder` (with the
   conftest's `ticking_store_clock`, no sleep): `state.state(...).recycle.told_at` is the
   `recycle-told` time though a later `recycle-reminded` exists.
7. `test_a_session_past_its_mark_is_told_and_reminded_through_usage_s_listeners`: usage's
   real `on_tool` and `on_prompt` over the real `moxi.usage.crossings` group (the
   `usage_group` fixture). A Claude record built with sessions' public
   `testing.ClaudeTranscript` settles at 40k, rises to 110k past 1x: `RELAUNCH_LINE`
   comes on the tool call. A subagent is written to the record, a later tool call shows a
   new request, and a prompt with a task notification for that subagent brings
   `REMINDER_LINE` (and not `RELAUNCH_LINE`); one told, one reminded event. The smallest
   part of usage's tests/test_mark.py was copied (the session, its prices, the notice);
   usage and sessions are reached through `pytest.importorskip`, as `usage_group` does,
   so the test skips when usage is not installed and the launcher's import contract holds.

## Runs

All runs as an ordinary user, umask 022, UV_PYTHON=3.12, after
`uv sync --locked --all-packages --all-extras --all-groups`, `uv run --no-sync` in
packages/launcher.

- test_recycle.py + test_state.py, -n 4: 333 passed (3.7 s); test_recycle.py after the
  lint fix: 270 passed (4.0 s).
- Tests that wait on a thread, a lock or a process (the joint test, the locked-store
  tests, the through-usage tests, the newer log read while written), five times under
  -n 2: 7 passed, 7 passed, 7 passed, 7 passed, 7 passed (1.2 to 1.8 s each); no skip.
- Whole launcher suite, no browser tests (169 files, four runs of files, -n 4):
  2972 passed, 1 skipped (67 s); 2565 passed, 1 skipped (102 s); 3373 passed, 1 warning
  (70 s); 2182 passed (44 s). In all 11092 passed, 2 skipped, 0 failed. The skips are
  this sandbox's: `test_agent_names_launch.py:305` needs node and the root npm ci;
  `test_folder_trust.py:378` needs git 2.48 (2.43 here). The warning is the existing
  `test_relaunch.py::test_env` return value. Browser tests were not run, as asked.
- `uv run --locked moxi-dev check --static`: exit 0, every step pass (374 s).
- `uv run --locked moxi-dev check --only lint`: first run failed in launcher: the
  import contract "an optional module is reached only through moxi.modules.load" broke
  on my test's direct imports of moxi_sessions and moxi_usage; fixed with
  `pytest.importorskip`. Second run: lint fails in moxi-dev alone, on the known deptry
  `_wmi` finding in packages/moxi-dev/tests/test_kit.py (not mine). Launcher passes.
  Note: `uv run --locked` re-syncs the venv to the default extras; I re-ran the
  all-extras sync before the suite.

## Readings

a. (minor) The open-run look runs before the write lock, as told. Cost, measured on a
   store of 500 launches: `store.open_run` alone about 4 us (it uses the unique partial
   index `runs_open`); with a young open run about 12 us (no job question: `run_stale`
   returns at the grace test); with an old run whose job is `proc:` about 110 us. A
   `slots:` job past its grace costs one slots listing (`api.job` lists the `moxi-jobs`
   tmux windows: one tmux subprocess, a few ms; not measured here, no tmux server of my
   own). All well under usage's 200 ms. `gone` passed: `lambda j: job.gone(j,
   slots_api=slots.api())`, which is what `_expiry` passes (`api = slots.api()` when its
   caller gives `LOOK`), with the API looked up only when a run is old enough to ask, so a
   young run costs no module load. `job.gone` itself reads an unanswerable slots as alive
   (no line). One deviation, the smaller change: when the launch found under the lock is
   not the one read before it (the rare case where `missing_of_row` is already made again
   under the lock today), the open-run look is made again under the lock too, following
   that precedent rather than adding a second pass.
b. (minor) A staleness look that raises gives the line, with one warning per such ask (not
   once per process): each failed look is its own event, and a once-per-process flag
   would hide later ones. A busy or failing store read (`store.open_run`) is not caught:
   it raises, as today, and usage asks again.
c. (minor) Confirmed: a reminder needs no `recycle-told` before it (tested).
d. (minor) Confirmed: two reminders of one crossing each give the line and one event;
   the launcher doesn't count.
e. (minor) Confirmed: state.py reads `recycle-told` alone; untouched; tested.

Nothing foreclosed. No new restriction: a plain crossing never looks at runs.

## Orders found

- A reminder that comes though a relaunch is under way: the open-run look runs before
  the write lock, so a `relaunch --self` that inserts its run between the look and the
  event's write lets one reminder through. The window is the handler's own few ms, and
  the line is harmless (the agent already relaunches). `relaunch --self` refuses while
  any subagent runs, so a reminder after its insert comes only from a notification of a
  subagent that ended earlier, and that one is held back by the open run.
- A reminder lost: none new in the launcher. A reminder is lost where a first line is
  today: a `missing_of_row` read that wrongly says the launch can't recycle itself, or an
  endpoint that holds no claim, answer None, and usage settles on None. A run of kind
  `relaunch`/`exit` left open with a live job (for example an `exit-pending` dialog left
  for a person) holds reminders back until it ends or goes stale: intended.

## Deploy steps

None: no config, setting, store migration or schema version. A new event kind,
`recycle-reminded`, appears in the launch log; nothing reads it but the tests. An older
launcher meeting it ignores it.

## Owed by the lead

- On Windows and macOS: packages/launcher/tests/test_recycle.py (the only test file
  changed). Nothing in it depends on Linux.
- One live look on a slot launch with a low mark (a real Claude Code session).

## Scan

See the final message for the scan's exit code (run after this report's commit).
