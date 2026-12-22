effort: high

# Usage and sessions: six small faults

Start commit: `87d4d69cde5770602a1775846aa4f6ce2ec0c346` (tip of origin/ci/main), on branch
`claude/cloud-lf-usage`. Build commit `01952b4bb110ca08659b1142d24c5a37d79ff65e`, one commit,
a paragraph per item. All six items are in; none was left out.

## 1. `moxi usage limits` names the basis of a fill time

Files: `packages/usage/src/moxi_usage/limits.py`, `src/moxi_usage/cli.py`,
`tests/test_limits_cli.py`, `README.md` (one sentence added near line 202), `CHANGELOG.md`.

Cause, as read: `_cell` printed `full by <time>` with nothing about the fit. The fit is
`project()` over the readings of the last `limits.projection_minutes` minutes, read in
`limits()` from the settings. Confirmed as given.

Fix: the line now reads `5h 50% used, resets 9:00 PM, full by 7:40 PM on a straight line over
the last 60 minutes` (`the last minute` for 1).

How the number gets in: a field `projection_minutes` on the `Limits` result. `limits()` reads the
setting once into a local, hands that value to `harness_rows`, and puts it on the `Limits` it
returns. The printed number is the one the projection used, from the same read.
`limits_lines(result)` keeps its one argument. `Limits.as_dict()` is unchanged, so `--json` and the
page don't change. A hand-built `Limits` with no value prints no label. Before this I tried a field
on `Row` and dropped it: `Row` is part of usage's versioned API (its last field, `signin_state`,
came with interface 15), and I didn't want to add to it.

Tests added (tests/test_limits_cli.py):
- `test_a_fill_time_names_the_minutes_its_line_was_drawn_over`: the default, `... full by <t> on
  a straight line over the last 60 minutes`.
- `test_the_basis_is_the_projection_setting[90|1]`: the setting at 90 gives `the last 90
  minutes`; at 1 it gives `the last minute` (three readings 50, 30 and 10 seconds old).
- `test_a_window_with_no_fill_time_names_no_basis`: a window with no fill time (Claude's 5h with
  one reading) gets no label.

At the start commit the first three fail and the guard passes (3 failed, 19 passed). They all
pass now.

Owed on Windows and macOS: `tests/test_limits_cli.py`.

## 2. A turn of an Antigravity session runs from one user message to the next

Files: `packages/sessions/src/moxi_sessions/read.py`, `src/moxi_sessions/view.py`,
`tests/test_antigravity.py`, `README.md` (near 177 and 274), `CHANGELOG.md`.

Cause, as read: `antigravity.py` sets `turn_id = step_index`. Both `_Turns.take` (window) and
`view._groups` started a new turn at each new `turn_id`, so a turn was one step. Confirmed: at
the start commit, `window(turns=1)` of a made-up session gave only its last step.

Fix: `read.opens_turn(record)` is the one rule, used by both places. It gives None for every
harness but Antigravity, and those keep the run-of-one-`turn_id` logic unchanged. For an
Antigravity record it gives True for a `USER_INPUT`, whether its content was read (a `Message`) or
not (an `unmapped` record with `raw_kind` `USER_INPUT`), and False for any other record. That
includes malformed records and ones with no step, so they join the turn they fall in.
- `_Turns._take_by_message` reads backward. A user message ends its turn, and the next older
  record opens a new one. The records before the first user message are a turn of their own.
  `full`/`has_earlier`, `before` and `drop_cut_turn` work as they do for other harnesses.
- `_groups` reads forward and starts a group at each user message. The records before the first
  user message form a group of their own.
- `turn_id` is left as the step number. Docstrings of `opens_turn`, `_Turns`, `window`,
  `_groups` and view's module doc say what an Antigravity turn is.

Tests added (tests/test_antigravity.py, "the turns"). The conversations are made up, with several
user messages and many steps each:
- `test_a_turn_is_a_user_message_and_every_step_up_to_the_next`: `window` with 1, 2 and 10 turns
  (more than there are). The 10-turn window is the whole file, with no `has_earlier`.
- `test_paging_back_by_before_reaches_the_first_record_once`: paging back by `before` one turn at
  a time gives each record exactly once, in order.
- `test_the_steps_before_the_first_user_message_are_a_turn_of_their_own`: the last page has no
  user message and starts at offset 0.
- `test_a_user_message_whose_content_cant_be_read_opens_a_turn_too`: an unreadable `USER_INPUT`
  starts a turn.
- `test_a_record_with_no_step_or_that_cant_be_read_joins_the_turn_it_falls_in`: a malformed line
  and a step-less output stay in their turn.
- `test_a_window_cut_by_its_limit_leaves_out_the_turn_it_cut`: with `limit=70000`, the window
  ends on whole turns, each starting at its user message, and `before` is the oldest one's
  offset.
- `test_the_records_keep_their_step_as_turn_id`: `turn_id` and call ids are unchanged.
- `test_the_turns_read_last_and_around_a_time_are_grouped_by_user_message`: `turns_last` and
  `turns_around` group by user message, including a group of the steps before the first one.

At the start commit all 8 fail (8 failed, 65 passed). They pass now. The other harnesses' window
tests (tests/test_read.py from 1232, among others) pass unchanged.

The catalogue and the lists, through `window(..., turns=1)`: I checked with a throwaway script.
The session was a made-up Antigravity one whose last step is a tool output after a response that
said "I'll list them." Here is what each read gave:

| read | start commit | now |
|---|---|---|
| `catalog.read_tail`: `model` | None | `model-a` |
| `catalog.read_tail`: `activity` | None | the agent's "I'll list them." |
| `lists._reply` | None | `{at, text: "I'll list them."}` |

The `name` is unchanged, since only Claude reads a typed title. `read_times` and `_subagent`
(catalog 1180, lists 912) still give the same `last_at`: the newest record is the same. Their
`last` text can now be found in an earlier step of the turn. So these reads show the session's
model and newest words where a last step with neither showed none. The CHANGELOG line says so.

Owed on Windows and macOS: `packages/sessions/tests/test_antigravity.py` and
`tests/test_read.py` (the window's tests).

## 3. The connector test that left a timed-out call running

File: `packages/usage/tests/test_connector.py`.

Cause, proved. The host's `Limit.run` (connector's `provider.py`) runs each call's work in a
daemon thread, `moxi-connector-limit`. When the call times out, that thread is left running. Once
the test releases the held pass, the thread goes on: `today_part` calls `reports.read`, which
opens the index. The test's short directory, which holds usage's home, is removed when the test
ends. If the thread's existence check passed before that removal and its `sqlite3.connect` came
after, the connect lands in the next test's fence, outside its tmp, and is refused.

How the old test was made to fail (probes, all taken out again):
- a `time.sleep(0.2)` after `release.set()` in the test, so the thread reaches the existence
  check before the test ends;
- a 0.4 s sleep in `moxi.store.connect` just before `sqlite3.connect`, for that thread only.

The next test, `test_another_process_holding_the_index_lock_gives_busy_at_once`, then failed
with `FenceError: the test fence refused sqlite3.connect .../usage/state/usage/index.db: outside
the test's tmp`. A sleep in the fake pass alone did not reproduce it: the thread found the store
already gone and raised `StoreError`, which writes nothing.

Fix: `work_threads(usage)` wraps `usage.work` and records the thread each call's work runs on.
`wait_for(threads)` joins each one in the test's `finally`, after the release, and asserts none
is still alive. This waits for the thread itself, not for a set time; the join's 30 s bound is
only a cap, as the file's other joins have. With both probes in place, the two tests pass.

Other tests in the file: this is the only one that sets a short `call_s`. The concurrent-call
test (`test_a_second_call_while_a_pass_runs_answers_busy_at_once`) already joins its thread.

Five runs of tests/test_connector.py under `-n 2`: 143 passed each time (7.5 s, 10.3 s, 12.3 s,
7.5 s, 7.6 s).

Owed on Windows and macOS: `packages/usage/tests/test_connector.py`.

## 4. The Overview order test read the order before every part was there

File: `packages/usage/tests/test_browser_overview.py`.

Cause, proved. `[data-group=buys]` comes from its own read, `api/per-percent`. Holding that read
back (a `page.route` that never continues it) made the old test fail exactly as in CI: `At index 3
diff: 'chart' != 'buys'`, one part short. A 4 s delay of that `fetch` in the page itself (an init
script wrapping `window.fetch`) failed the old test the same way.

Fix: `part_of(name)` picks the selector `PARTS` gives the name that `parts_in_order` reports. The
test then waits for each of the eight parts to be visible (`head`, `cost-figure`, `looks`, `buys`,
`chart`, `kinds`, `calendar`, `dearest`) before it reads the order. With the 4 s fetch delay the
fixed test passes (13.5 s). Five runs here on chromium: 1 passed each time (about 6.4 s each).

Owed on Windows and macOS: the file skips off Linux by its own mark, as before. Nothing new is
owed beyond what the file already owes.

## 5. The slow bench test compared shapes with a table outside the schema

File: `packages/usage/tests/test_bench.py`.

Cause, proved. Run with `-m slow` at the start commit, it failed with `Left contains 1 more item:
{('table', '_moxi_store_owner'): ['kind', 'root']}`.

Fix: `OWNER_TABLE = "_moxi_store_owner"` is defined in the test, as launcher's
`tests/test_store.py` does. `_shape` leaves out that one name, so no wider pattern is used.

After the fix it passes under `-m slow`: rebuild (4 workers) 10.5 s, first pass after the upgrade
10.8 s, ratio 1.03, under the 1.2 limit. The limit is unchanged.

Owed on Windows and macOS: `packages/usage/tests/test_bench.py` with `-m slow`.

## 6. The unnamed-session test across midnight

File: `packages/sessions/tests/test_browser_transcript.py`.

Cause, proved with a clock the test held, not the hour of day. I seeded the shell's sessions from
a clock held at 23:50 of the day before, in the shell's zone (Asia/Kolkata), and anchored the
module's `DAYS` to the same held clock. The old test then expected `started today 11:25 PM`
(`today 23:25`) while the page drew `started yesterday 11:25 PM` (`yesterday 23:25`). That is the
CI symptom, in both clock forms.

The test worded the day from `test_browser_list.DAYS`, an anchor taken once per process. So two
cases end the same way: midnight falling between the words and the page, or an anchor taken on an
earlier date.

Fix: a `page_today` fixture runs `type(ui_days)(zone=ui_times.zone).wait_out_midnight()`, as
cache's test does, in the page's zone. That happens during setup, before the page is opened.
The fixture returns the date of the clock reading it gives back. A local `moment_words(at, today,
times)` words the start against that date, using `day_words` and `clock_words` from
`test_browser_list`. With the same held-clock probe the fixed test passes in both clock forms.
Five runs here on chromium: 2 passed each time (about 8.2 s each).

Other tests in this file that word a relative day exactly: none. `FACTS` and the start line take
`today|yesterday` either way.

Seen with the same kind of fault (words worked out from the module's `DAYS` anchor, with no wait
before the page opens), not changed:
- sessions `tests/test_browser_list.py` (`near_words`; 267-271, 488)
- `tests/test_browser_cache.py:62`
- `tests/test_browser_opened.py:212`
- `tests/test_browser_project_filter.py:99`
- `tests/test_browser_questions.py:564, 593`

Owed on Windows and macOS: the file skips off Linux by its own mark.

## Suites run (all as an ordinary user, umask 022, UV_PYTHON=3.12)

| run | result | wall |
|---|---|---|
| usage, whole suite (`-n 4`), final code | 2078 passed, 3 skipped | 20 s |
| sessions, whole suite (`-n 4`) | 2429 passed, 10 skipped | 26 s |
| usage `-m browser` (`-n 4`), chromium | 187 passed, 1 failed | 4 m 20 s |
| sessions `-m browser` (`-n 4`), chromium | 386 passed, 24 skipped | 7 m 10 s |
| usage `test_bench.py -m slow -k first_pass_after_the_upgrade`, start commit | 1 failed (owner table) | 56 s |
| the same, after | 1 passed (ratio 1.03) | 72 s |
| `moxi-dev check --static` | exit 0, every step pass | 5 m 0 s |
| `moxi-dev check --only lint` | lint fail (moxi-dev) only: deptry `_wmi` in `packages/moxi-dev/tests/test_kit.py:868`, the known finding; usage and sessions pass, all contracts kept | 37 s |

The one usage browser failure was `tests/test_browser_frame.py::test_the_page_keeps_the_contract_in_text_tokens`.
It passed alone, and its whole file passed under `-n 4` (20 passed). That test is about the
page's tokens and the reads it makes at open, and touches nothing this build changed. I take it as
a load flake of this sandbox, but it is worth a look in the lead's local run. The skips are the
suites' own marks; I did not chase their reasons.

The browser tests ran with `PLAYWRIGHT_BROWSERS_PATH` pointing at a folder of symlinks
(chromium-1248 and headless-shell-1248 pointing to the installed 1243 builds), as the brief
says. Firefox and webkit don't start here. The CI flake in item 6 was seen on firefox, so that
run is owed.

## `moxi usage limits` on made-up readings

Run in a scratch home: HOME, MOXI_HOME, CODEX_HOME and every XDG folder were in a fresh
`mktemp -d`, removed afterwards. The readings were five made-up Codex readings: 32, 40, 46 and
50% over the last 50 minutes, and 7d at 12%. The command was `moxi usage limits --harness codex
--no-pull`:

```
codex   5h 50% used, resets 10:33, full by 09:42 on a straight line over the last 60 minutes   7d 12% used, resets Sat Dec 26 01:33   as of 2m00s ago
```

## Decisions

- Item 1, minor: the minutes travel on the `Limits` result (`Limits.projection_minutes`), left
  out of `as_dict()` and not named under any interface in `api.py`. It forecloses nothing. If
  the lead wants callers of the API to rely on it, it would need an interface number; I didn't
  add one, since the item asked for the label only.
- Item 2, minor: `opens_turn` is a module-level function in `read.py`, used by `view` and not
  added to `read.__all__` or the API. `drop_cut_turn` still drops the oldest Antigravity turn at
  a byte limit even when the read happened to end on its user message, as it does for the other
  harnesses.
- Item 2, minor, a visible change: the catalogue's `model`/`activity` and the lists' reply for
  an Antigravity session now come from its whole last turn (table above).

## Deploy steps

None. No config, setting or store change.

## Before the local checks

- Owed on Windows and macOS:
  - usage `tests/test_limits_cli.py`
  - usage `tests/test_bench.py` with `-m slow`
  - usage `tests/test_connector.py`
  - sessions `tests/test_antigravity.py` and `tests/test_read.py`
  - the two browser files skip off Linux by their own marks
- Owed on firefox: sessions `tests/test_browser_transcript.py`.

## Scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from
87d4d69cde5770602a1775846aa4f6ce2ec0c346 .`, run over the build commit: exit 0, and it printed
nothing besides uv's two notices about the deprecated `native-tls` setting. It runs again after
this report is committed, before the push; the final message gives that exit code.

My own read of `git diff 87d4d69cde57..HEAD` found no home path, machine name, user name, token
or key. The one hit for "secret" is the Antigravity test file's made-up `SECRET` constant, which
was there before. The commit message has no session line or link.
