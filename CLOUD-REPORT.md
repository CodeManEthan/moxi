# Cloud report: cloud session ids from startup and from start --cli

effort: high

Start commit: `9d93acdc606f27279f0780107da40695e95cdb55` (checked out directly; nothing had to be fetched again).
Branch: `claude/cloud-ct-b2-cloud-session-ids`. Build commit: `45f122c4c` (the commit after it is this report).

## What was already there

The start commit had the list (`cloud.cloud_add`, `SOURCES` with `startup` and `cloud-cli`), the pull (`cloudpull.cloud_pull`, `cloudpull.pull`), the stop (`cloudstop`) and the timer (`cloudcli.timer_main --due`). It had nothing of the hand-off, the `--took` child, the hand-over keys, the switch in `cloud_add`, cloud's link hand-off or the connector's new words. Everything below is new. Nothing in the start commit conflicted with the design.

## What was built, file by file

### sessions

- `src/moxi_sessions/cloud.py`
  - `UNTYPED_SOURCES = ("startup", "cloud-cli")` and `is_switched_off(source)`. While `cloud.enabled` is off, `cloud_add` with one of those sources records nothing and returns None, whatever the form. `hand` is unchanged. The return type is now `dict | None`.
  - The hand-over keys `handover_at` and `next_handover_at` (`HANDOVER_AT`, `NEXT_HANDOVER_AT`, `HANDOVER_KEYS`). Entries written before have neither, and both read as none. `new_entry` does not write them.
  - `handover_stamp(at)` and `handover_moment(stamp)`: UTC stamps to the microsecond, marked MX7 as stored machine stamps.
  - `record_handover(session, *, at, now=None, env=None)`: records the id (source `startup`) and its hand-over under one `change()` (one list write). It returns the entry and the key to pull, or None while the switch is off. The rule (`_hand_over`):
    - a hand-over that is the newest makes the newest one before it the previous session (that session gets `next_handover_at` and is pulled);
    - the same session handed over again moves only its own time;
    - a hand-over older than the newest (children out of order) makes this session previous: it gets `next_handover_at` from the next newer hand-over and is pulled;
    - a previous session handed over again is no longer previous;
    - when an out-of-order hand-over lands between two recorded ones, the session just before it gets this hand-over as its `next_handover_at`, so three hand-overs in any order leave the same keys.
  - `_added()`: the shared add/merge step behind `cloud_add` and `record_handover`.
  - `log_path()`: `<sessions state dir>/logs/cloud.log`, the core's per-module log folder.
- `src/moxi_sessions/cloudtook.py` (new)
  - `hand_off(session)`:
    - does nothing when the switch is off or the config can't be read;
    - checks the form with `cloud.parse`;
    - starts `moxi.proc.spawn([paths.script("moxi-sessions-cloud"), "--took", KEY, "--at", STAMP], detached=True, output=cloud.log_path(), env={..., MOXI_LOG_FILE: that file})`;
    - takes no lock and never raises;
    - when the child can't start, it logs one line on `moxi.sessions` and keeps it for `start_failure()`. A later successful start clears it.
  - `pull_previous(key, wait_s=...)`: `cloudpull.pull`, then `tell_stored` and `cloudstop.tell`, the way a hand pull goes, without re-adding a removed session.
- `src/moxi_sessions/cloudcli.py`
  - `timer_main` now takes `--due` or `--took SESSION --at TIME` (a required, mutually exclusive group; `--took` and `--at` go together).
  - `_took` handles each outcome:
    - with the switch off it records nothing and exits 0;
    - it records and logs the id;
    - while copying is stopped it logs the stop's words and exits 0 without a pull;
    - if the switch was turned off before the pull, it pulls nothing;
    - otherwise it pulls the previous session; a session removed meanwhile gives one info line and exit 0;
    - a failed pull logs a warning line and exits 1;
    - a bad form or time, or an unreadable config, logs one line and exits 2;
    - an OSError gives exit 1.
- `src/moxi_sessions/connector/__init__.py`
  - `take_chat_session(session, identity)`: calls `cloudtook.hand_off` and always answers False.
  - It is declared as `on_chat_session_as` only where `modules.load("connector", interface=11)` is ok (`SESSION_INTERFACE = 11`). With an older host nothing is declared.
  - `status()` gains a `cloud ids` row at `warn` while `cloudtook.start_failure()` holds a line. With no such failure there is no new row.
- `src/moxi_sessions/api.py`, `module.py`, `README.md`, `CHANGELOG.md`: docs for the switch on `cloud_add`, the two sources nobody types, the child (marked as not a command a person types) and the log file. One CHANGELOG bullet at the top of Unreleased.
- `tests/test_cloud_list.py`, `tests/test_cloud_pull.py`: five existing tests recorded `startup` ids with the switch off. Two now take the `enabled` fixture, two that test "switch off" add with `hand`, and the lock test takes `enabled`.

### cloud

- `src/moxi_cloud/start.py`: `record_with_sessions(link)` (`SESSIONS_INTERFACE = 18`). Once a link is found in the private terminal's output, whatever the end (exit 0, another exit, the trust watch, the bound), it is handed over once through `modules.load("sessions", interface=18).api.cloud_add(link, source="cloud-cli")`. If sessions isn't installed or can't be loaded at 18, nothing is said. If sessions raises, the result gets one `Line("sessions", WARNING, ...)` and is otherwise unchanged. The module docstring describes it, including the person's own terminal, where no link is known.
- `src/moxi_cloud/module.py`: `OPTIONAL["sessions"]`, and the docstring names the link.
- `pyproject.toml`: extra `sessions = ["moxi-sessions>=0.2.12,<0.3"]`, the same requirement other packages use. No dev-group member: the tests use a stand-in sessions.
- `README.md`, `CHANGELOG.md`: the hand-off, and why nothing is handed over on the person's own terminal.

### connector (words only)

- `src/moxi_connector/startup.py`: `SESSION_DESCRIPTION` gains "Where Moxi's copying of cloud sessions is on, Moxi also copies this session's transcript to the user's machine, and the transcript of the chat before it."
- `tests/test_startup.py`: the pinned description is updated.
- `docs/security.md`:
  - the `startup` session paragraph;
  - "The chat's address": no longer "records one thing";
  - "A steered chat can move the address": a steered chat that passes another session's id of the same account gets that session copied too, onto the user's own machine.
- `README.md`: the session-id paragraph no longer says "the one thing it writes".
- `CHANGELOG.md`: one bullet.

### uv.lock

Written by `uvx uv@0.14.0 lock`; it keeps `revision = 3`. The diff holds only `moxi-cloud`'s `sessions` extra: the optional-dependencies entry, the `requires-dist` line and `provides-extras`. `uv lock --check` passes.

## Tests added and what they prove

### `packages/sessions/tests/test_cloud_took.py` (41 tests)

**The hand-off**
- `test_the_hand_off_starts_one_detached_child_with_the_key_and_the_time`: given a `cse_` form, one detached spawn with the exact argv (script path, `--took session_...`, `--at` to the microsecond), the log file as output and as `MOXI_LOG_FILE`; nothing recorded in-process.
- `test_with_cloud_copies_off_...`, `test_with_a_config_that_cant_be_read_...`, `test_a_bad_form_starts_nothing[3]`: no spawn, False, no raise.
- `test_a_child_that_cant_start_leaves_one_line_and_a_warn_row_until_one_starts`: one log line, a `warn` `cloud ids` row, and the row gone after a later successful start.
- `test_without_a_failure_the_provider_has_no_cloud_row`.
- `test_the_hand_off_returns_at_once_while_both_locks_are_held_and_the_child_records_later`: another process holds the pull lock and the list lock. `take_chat_session` returns False in under 1 s with a real detached child, which waits. Once the locks are freed, the child exits 0 and has recorded the id with source `startup` and a hand-over time.

**The child, with `cloud_kit`'s fake `claude`**
- `test_the_first_id_is_recorded_and_nothing_is_pulled`.
- `test_a_second_id_pulls_the_first`: the second key moves onto the first, and the first is pulled (`ok`).
- `test_the_same_id_again_moves_only_its_own_time_and_pulls_nothing`.
- `test_a_previous_session_handed_over_again_is_no_longer_previous`.
- `test_children_out_of_order_leave_the_list_as_in_order[4 orders]`: three hand-overs 10 µs apart, recorded in four orders, leave the same keys, and each session but the newest is pulled.
- `test_while_copying_is_stopped_the_child_records_the_id_and_pulls_nothing`: the stop's words are logged; no teleport.
- `test_with_cloud_copies_off_the_child_records_and_pulls_nothing`.
- `test_a_bad_id_or_time_logs_one_line_and_exits_2[3]`; `test_took_and_at_go_together_and_exclude_due[4]`.
- `test_a_failed_pull_of_the_previous_session_exits_1`.
- `test_the_child_records_while_a_pull_holds_the_pull_lock_and_a_removed_session_stays_out`: the child, in its own process, records its id while the test holds the pull lock. The previous session is removed meanwhile; after the lock is freed, the child pulls nothing, does not record it again, and exits 0.
- `test_a_pull_of_a_removed_previous_session_is_not_recorded_again`.

**`startup` through the real connector `Registry`, with sessions' real provider beside a stand-in comms**

| Case | What the chat reads | Log field `session` |
|---|---|---|
| sessions alone | `SESSION_NOT_TAKEN` ("No Moxi module took the session id given, so agents' mail can't start a turn in this chat."); the child is started all the same | `not-taken` |
| comms alone | comms' word line (`works`) | `recorded` |
| both | comms' word line (`not-tested`), and no not-taken line; sessions starts its child | `recorded` |
| comms raises | `SESSION_NO_ANSWER` ("Moxi can't tell whether the session id given was saved. Call startup once more with the same id.") | `no-answer` |

In the last case sessions' False is what keeps "call startup once more" from being hidden. Also: `test_with_an_older_host_the_provider_takes_no_session_id`.

**`cloud_add` with the switch**
- `startup` and `cloud-cli` with the switch off record nothing, even a bad form, and no list file is written.
- `hand` with the switch off records as before, and still refuses a bad form.
- With the switch on, every source records.
- `UNTYPED_SOURCES` is every source but `hand`.

### `packages/cloud/tests/test_start_sessions.py` (10 tests; the stand-in `claude` runs on a pty, POSIX only, like `test_start_cli.py`)

- A link is handed over once with `source="cloud-cli"` and interface 18, and adds no line.
- The same after exit 3, and at the bound (`cli_wait_s` = 2), where the refusal text is unchanged.
- No link: sessions isn't even loaded.
- No sessions, or an older one: nothing is said and the result is unchanged.
- A raising sessions (ValueError, OSError, an empty RuntimeError): the start stays `ok`/0 with its session, and gains exactly one warning line with the reason or the exception's name. This test found a real bug before the commit, an empty reason for a message-less exception, and it is fixed.
- `OPTIONAL` names sessions.

No test starts a real `claude`, a model or a cloud session.

## Suites run (umask 022, as a non-root user, UV_PYTHON=3.12)

| Suite | Result | Wall |
|---|---|---|
| packages/sessions, whole default suite (`-n 4`) | 2796 passed, 12 skipped | 51 s |
| packages/cloud, whole default suite (`-n 4`) | 511 passed | about 10 s |
| packages/connector, whole default suite (`-n 4`) | 914 passed | 31 s |
| `moxi-dev check --static` (repo root) | exit 0 (tags, refs, names, ruff, renames, release, pronouns, machine, times, reads pass) | 474 s |
| `moxi-dev check --only lint` | exit 1: only deptry's known `_wmi` finding in `packages/moxi-dev/tests/test_kit.py`, not mine; every import-linter contract kept | — |
| `moxi-dev check --only ruff`, rerun after a last docstring edit | exit 0 | — |
| `uv lock --check` | passes | — |

The browser, slow, build and live tiers are deselected by each package's `addopts` and were not run here; their skip and error counts aren't in these numbers.

### The five runs under `-n 2`

| Test file | Runs |
|---|---|
| `tests/test_cloud_took.py` | 41 passed ×5 (3.4, 3.5, 6.1, 2.2, 2.5 s) |
| `tests/test_start_sessions.py` | 10 passed ×5 (2.8, 2.8, 2.8, 2.7, 2.7 s) |

No moxi-sessions-cloud, fake claude or pytest process was left running afterwards.

## Failures and causes

There are none in my files. The lint step's `_wmi` finding is a known one in this sandbox.

## The scan

`moxi publishing scan --ci --rev HEAD --from 9d93acdc606f27279f0780107da40695e95cdb55 .` was run after both commits: exit 0, with no output. My own read of the diff found no home path, machine name, user name, token or key.

## Decisions, with weight

1. **sessions takes the id as `on_chat_session_as` and always answers False** (major; asked for READING).
   - sessions declares `on_chat_session_as` only where the host offers interface 11, behaves the same for every grant (its identity is `"none"`), and always answers False. With an older host it declares nothing.
   - What the chat reads is in the table above: with sessions alone, the not-taken line; with comms alone, comms' line; with both, comms' line; when comms fails, the no-answer line.
   - It forecloses nothing. A later word from sessions would need the connector to tell copying apart from the address.
2. **A child that can't start gives a `warn` row** (minor; asked for READING). The provider's `cloud ids` row is at `warn` until a later hand-off starts one; with no such failure there is no row. The state lives in the connector process's memory, so a restart clears it.
3. **The switch covers recording** (major; asked for READING).
   - `cloud_add` with `startup` or `cloud-cli` records nothing and returns None while `cloud.enabled` is off. It does not check the form first, so cloud's bad link says nothing then. `hand` is unchanged.
   - An unreadable config raises `ConfigError` for those two sources (cloud turns that into its one warning line).
   - This is stated in the docstring, the api's docs and the README.
4. **Hand-over key names** (minor): `handover_at` and `next_handover_at`, both stored stamps (`_at`, CONTRIBUTING's names sections). The newest session has no `next_handover_at`; the key is removed rather than set to null.
5. **The out-of-order rule goes one step further than the four bullets** (minor). When a late hand-over lands between two recorded ones, the session just before it gets this hand-over as its `next_handover_at`, so any order of three distinct sessions leaves the same list. One case can still differ by order: the same session handed over twice out of order, beside another session. It keeps the larger time and drops the stale one, and the other session's `next_handover_at` may then name the later of the two times. Nothing is pulled differently.
6. **The child's log** (minor): the detached child's output is appended to `<sessions state dir>/logs/cloud.log`, named in `MOXI_LOG_FILE` so the core's logging rolls it. That is the core's per-module `logs` folder, and on macOS and Windows the `cloud` timer's own log file. I added no store row for it: the core names `logs` among its own state folders. The hand-off's own failure line goes to the connector process's `moxi.sessions` logger.
7. **cloud and an older or broken sessions** (minor): both are treated like no sessions, so nothing is said. An older sessions has no cloud list to record into. Only a sessions that loads at 18 and then raises gives the warning line.
8. **cloud's dev group**: no `moxi-sessions` member. The tests use a stand-in, which keeps the uv.lock diff to the extra alone.

## Open, not built

- A run started by `how="fire"` also gives a link (`Started.session`). The design doesn't name it, and it is not handed to sessions.
- A link from `claude` on the person's own terminal: cloud doesn't see that output, so nothing is handed over (the README says so).

## For the lead

- **Deploy:** no config, settings or store migration. Old list entries read as having no hand-over. Turning `cloud.enabled` on remains the one switch.
- **Owed on Windows and macOS** (every test file added or changed in sessions and cloud):
  - `packages/sessions/tests/test_cloud_took.py`
  - `packages/sessions/tests/test_cloud_list.py`
  - `packages/sessions/tests/test_cloud_pull.py`
  - `packages/cloud/tests/test_start_sessions.py` (POSIX only by its mark, like `test_start_cli.py`)
- **Owed, not mine:** a real `startup` with a session id against a real cloud session.
- **Before the local checks:**
  - `cloud_add`'s return type is now `dict | None`. Callers in this repository pass `hand` (never None) or are cloud's new code.
  - The pinned `SESSION_DESCRIPTION` changed in `packages/connector/tests/test_startup.py`. Other open builds that pin it need the new text.
