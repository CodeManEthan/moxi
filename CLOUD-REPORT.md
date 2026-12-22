effort: high

# Cloud report: turns says whether a session has a window

Built and pushed on `claude/cloud-sg-b17-session-window-read`, as one build commit and
this report commit.

- Start commit: `9d93acdc606f27279f0780107da40695e95cdb55` (on `origin/ci/queue-9d93acdc606f-789`,
  below its tip). The checkout found it at once.
- Build commit: `90c1d9957255f4416a255c618a8c01b2dd58b847`
  (`turns: a session says whether it has a window and which guards it runs`).
- Already on the start commit: none of this. The runner kept only `headless`, the endpoint
  had no `window` or `guards` answer, and turns offered interfaces 2 to 12. All of it is
  built here.
- Claude Code 2.1.356 is on this sandbox's PATH, so the plugin tests ran here (below).
  Nothing is owed for want of it.

## What was built, file by file (packages/turns only)

- `src/moxi_turns/claude/moxi-turns/hooks/register.ts` (the runner): a new module variable,
  `isInteractive`, holds the first `session.start`'s `isInteractive` exactly as it came.
  `takeDecision` sets it in the same step that sets `headless`. `ready()` adds
  `is_interactive` to the ready ask's body whenever that value is not `undefined`, so
  every ready carries it: SessionStart's, the late ready, and the readies after a resume,
  clear or compaction. When Claude Code gave nothing, the field is left out. `headless`,
  the endpoint's argument list, the log lines and the hold are unchanged. The leg's
  description at the top of the file (the `/ask/context` row) and the non-interactive
  rule's paragraph now describe the field.
- `src/moxi_turns/claude_leg.py`: the module doc's `/ask/context` paragraph names
  `is_interactive`, and says the endpoint reads only true and false from it.
- `src/moxi_turns/harness.py`: `Harness.has_window()` and `Harness.held_guards()` are new.
  Both return None, meaning not known, unless a harness overrides them.
- `src/moxi_turns/claude_endpoint.py` (`ClaudeHarness`): new `_interactive` and `_handed`
  fields, with `has_window()` and `held_guards()` reading them.
  - At each `ready`, `_context` sets `_interactive` again: True or False only for a JSON
    true or false, and None for anything else, including a missing field. It is never set
    from `--headless` (`watched`).
  - `first_line()` and the ready's `guards` line each record the table's ids (new helper
    `table_ids`), but only when `LineWriter.write` returned True.
  - Nothing reloads the guards or reads config to answer. The module doc has a new
    "Window" paragraph.
- `src/moxi_turns/claude_host.py` (`ClaudeHostHarness`): `has_window()` returns False.
  `held_guards()` stays None, because each run's guards-only endpoint loads its own
  table. The module doc says so.
- `src/moxi_turns/endpoint.py`:
  - `Endpoint.session()` adds `window` and `guards` from the harness's two methods, each
    only when it is not None. False is sent as false; an empty table is sent as `[]`.
    They are read outside the endpoint's lock and take no lock of their own.
  - `_write_hello` drops both keys (new constant `NOT_IN_HELLO`).
  - The `getattr` loop is untouched, so `ClaudeHarness._window` and `.guards` are never
    read as answers.
- `src/moxi_turns/client.py`:
  - `Session.window` gives True, False or None, and only a JSON boolean counts.
  - `Session.guards` gives a frozenset of ids, or None for anything that is not a list of
    strings.
  - Neither raises. Both read the last `session` answer, and `refresh()` asks again.
  - The docstrings say None is "can't tell" and that a caller counts it as no window.
- `src/moxi_turns/module.py`: 13 is added to `INTERFACES`, with its sentence in the
  comment above.
- `contracts/socket-protocol.md`:
  - The `session` result now lists `window?` and `guards?`, with a bullet for each.
  - The `hello.json` line names those two as the fields the file leaves out.
- `README.md`:
  - A paragraph after `find`/`wait_ready` says what `Session.window` and `Session.guards`
    give, and that a guard switched on later is in `guards` only after the session's next
    start, clear or compaction.
  - The paragraph on runs nobody attends and the Claude-host paragraph each gain a
    sentence.
- `CHANGELOG.md`: one bullet at the top of `## Unreleased`.

Not touched: packages/services, any caller, any version or requirement floor, the gate
plugin, `GuardsOnly`, and the Codex, OpenCode, Pi, ACP and terminal adapters (they inherit
the base's None).

## Tests

### Changed whole-body comparisons in the plugin tests

The ready's body now carries the field, so these comparisons changed:

- `runner.test.ts`:
  - `READY` now has `is_interactive: true`, which changes `LATE_READY` too.
  - New `READY_NOT_INTERACTIVE` and `LATE_READY_NOT_INTERACTIVE` (`false`) replace the
    expectation in five tests that start with `isInteractive: false`. These are "session.start
    first, not interactive", "the -p order", "in the -p order the ask goes to the headless
    table", "a not-interactive decision inside the hold", and "an sdk- entrypoint …
    not-interactive".
  - The literal body in "SessionStart waits for the first line, then hands back the
    listeners' context" gains `is_interactive: true`.
- `after-tool.test.ts`: "a ready carries the transcript path" gains `is_interactive: true`.

### New plugin tests (`runner.test.ts`, under "the non-interactive rule")

There are eight, two for each of `true`, `false`, `"yes"` and nothing.

- "isInteractive X: the ready and the ready after a /clear carry it as it came, and the
  endpoint's arguments stay". The SessionStart ready and the `/clear` ready both carry the
  value as it came. With nothing, there is no field at all (checked with `in`, not only
  `toEqual`). The spawned argv is `ROOT_ARGV`, or `HEADLESS_ARGV` for false, as before.
- "isInteractive X: the late ready carries it as it came". The same check for the late
  ready.

### New Python tests

- `tests/test_claude_endpoint.py`. The `claude` fixture gains `watched=` for the
  `--headless` case.
  - `test_the_window_is_what_the_ready_said_when_it_says_true_or_false[True|False]`: True
    and False, in the answer and in `find(...).window`.
  - `test_a_ready_whose_word_is_no_boolean_leaves_the_window_unknown`, 7 cases (1, 0,
    "true", "yes", null, a list, an object): the answer has no `window`, the client reads
    None, and the harness and its `GuardRunner` are `watched` as today.
  - `test_a_ready_that_says_nothing_leaves_the_window_unknown`: the same for a missing
    field.
  - `test_the_window_is_unknown_before_the_first_ready`.
  - `test_each_ready_sets_the_window_again_from_what_it_said`: true, then false at a
    clear, then nothing at a compaction, then "no" at a resume, each read through
    `refresh()`.
  - `test_a_headless_endpoint_takes_no_window_from_its_flag`: under `--headless`
    (`watched=False`), a ready that lacks the field gives None. A later false gives False.
  - `test_hello_json_leaves_out_the_window_and_the_guards`: a clear rewrites the file
    while both are known, and the file holds neither.
  - `test_find_by_session_id_gives_a_session_with_the_window_and_the_guards`.
- `tests/test_guard_run.py`. A new section with fixture `session_ep`, a real config through
  `write_config`.
  - `test_the_first_lines_table_is_the_sessions_before_any_ready`.
  - `test_a_guard_switched_on_after_the_last_ready_is_in_guards_after_the_next`: the guard
    is not in the answer before the next ready (also through `refresh()`), and is in it
    after.
  - `test_a_guard_switched_off_stays_in_guards_until_the_next_ready`.
  - `test_a_table_whose_write_failed_changes_nothing`: `LineWriter.write` returns False,
    and the answer keeps the old table.
  - `test_the_session_answer_loads_no_table`: `GuardRunner.reload` is made to raise, and
    the answer and the client still give the held table.
  - `test_a_headless_sessions_guards_leave_question_mode_out`: shipped guards on,
    `watched=False`, before and after a ready.
  - `test_a_table_made_while_the_config_did_not_read_is_the_answer`: a ready with
    unreadable TOML sends `guards_ok` false, and the answer is that table's ids (a list,
    not None).
  - `test_an_empty_table_is_an_empty_list`: `[]` in the answer, and `frozenset()` in the
    client.
- `tests/test_claude_host.py`: `test_the_hosts_session_answer_says_no_window_and_names_no_guards`.
  The answer has `window` false and no `guards`, and the client reads False and None.
- `test_the_session_answer_says_neither_window_nor_guards` in `tests/test_codex_host.py`,
  `tests/test_opencode_host.py` and `tests/test_acp_host.py`, and
  `…_though_pi_has_a_table` in `tests/test_pi_endpoint.py`. The Pi test sends a ready that
  carries `is_interactive: true` and still gets neither key.
- `tests/test_client.py`:
  - window True, False and absent; 6 non-boolean values give None.
  - guards as ids, `[]` and absent; 6 wrong shapes give None.
  - `test_an_endpoint_that_gives_neither_reads_none_for_both`: an endpoint without the
    keys, as an older one answers.
  - `test_refresh_reads_the_window_and_the_guards_again`: the last answer stands until
    `refresh()`.
- Pinned sets:
  - `tests/test_doctor.py`: the interface pin is now `{2, …, 12, 13}`.
  - `tests/test_contract.py`: `SESSION_OPTIONAL` gains `guards` and `window`, in sorted
    places. The contract test that compares the document's `session` result passes.

## Suites run (as an ordinary user, umask 022, `UV_PYTHON=3.12`)

| Run | Result | Wall time |
|---|---|---|
| `claude plugin test moxi-turns` before any change | 408 pass, 0 fail | 10 s |
| `claude plugin test moxi-turns` after the change | 416 pass, 0 fail | about 10 s |
| `pytest -m 'slow or not slow' tests/test_claude_plugins.py` (validate and `claude plugin test` on both plugins) | 11 passed | 15 s |
| whole turns suite, units plus slow tier (`-m "not browser and not build and not live"`), `-n 4` | 6691 passed, 16 skipped, 0 failed | 334 s |
| the same again with `-rs` after the commit | 6691 passed, 16 skipped | 345 s |
| browser tier (`-m browser`, `PLAYWRIGHT_BROWSERS_PATH` = a folder of symlinks naming build 1248 for the installed 1243) | 72 passed | 83 s |

None of the 16 skips is mine. They are:

- no zsh, pwsh, Codex or OpenCode here: 7;
- Windows-only: 7;
- the Linux and macOS branch of a test whose other branch is Windows': 2.

The four warnings are an ACP reader thread in existing Copilot and Muse tests (`readline
of closed file`), not from files I touched. The `build` and `live` tiers were not run: live
needs real harnesses, which the rules forbid.

### Five-times runs under `-n 2`

The new socket and process tests were run five times each.

| Run | test_claude_endpoint (27 selected, 15 of them new) | test_guard_run (8 new) | test_client (19 selected) | host, Codex, OpenCode, Pi and ACP tests (5 new) |
|---|---|---|---|---|
| 1 | passed, 9.3 s | passed, 26.4 s | passed, 0.9 s | passed, 1.9 s |
| 2 | passed, 7.8 s | passed, 2.1 s | passed, 0.8 s | passed, 1.9 s |
| 3 | passed, 7.6 s | passed, 2.2 s | passed, 0.9 s | passed, 2.0 s |
| 4 | passed, 8.1 s | passed, 2.4 s | passed, 0.8 s | passed, 2.0 s |
| 5 | passed, 8.2 s | passed, 2.3 s | passed, 0.9 s | passed, 1.9 s |

The endpoint selection is keyword-based, so it also picked up 12 existing tests with
"window" in their names. `test_an_endpoint_that_gives_neither_reads_none_for_both` and
`test_refresh_reads_the_window_and_the_guards_again` were then run five more times
together: 2 passed each time, at 1.1, 1.1, 21.2, 0.9 and 1.1 s. Every run passed. The
first guard run (26 s) and the one 21 s client run are wall-clock outliers, not failures.
I read them as the sandbox being slow to start workers, but did not prove it.

## Static checks

- `uv run --locked moxi-dev check --static`: exit 0. Tags, refs, names, ruff, renames,
  release, pronouns, machine, times and reads all pass.
- `uv run --locked moxi-dev check --only lint`: exit 1, from the known deptry `_wmi`
  finding in `packages/moxi-dev/tests/test_kit.py` alone. turns' import-linter contracts
  and deptry both pass.

## The scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from 9d93acdc606f27279f0780107da40695e95cdb55 .`

- Over the build commit: exit 0. It printed nothing but uv's two deprecation warnings
  about `native-tls` / `UV_NATIVE_TLS`, from the sandbox's uv setup.
- Over both commits, run again before the push: its result is in the final message.

My own read of the diff found no home path, machine name, user name, token or key. The
only home-like path is the existing made-up `/home/u/...` in a runner test line I changed.

## Decisions the design left open

- **Which sessions answer** (minor; forecloses nothing). Taken as the lead read it:
  - Claude's own endpoint gives both.
  - `ClaudeHostHarness` gives `window` false and no `guards`.
  - Codex, OpenCode, Pi and the ACP and terminal hosts give neither, Pi although it has a
    table.
  - `GuardsOnly` is unchanged.
- **hello.json** (minor). No caller depends on the file having every field. `client._candidates`
  and `find` read only `address`, `session_id`, `earlier`, `pid` and `started` from it.
  The doctor reads `harness`. comms' test fake writes its own file. So both keys are left
  out, and the contract names them as the exceptions.
- **The names on the harness** (minor): `has_window()` and `held_guards()` are methods on
  `Harness` with None as the default, read by `Endpoint.session()` itself. The answer's
  `guards` keeps the table's order; the client's `Session.guards` is a frozenset, as asked.
- **A JSON `null` from Claude Code** (minor): the runner passes `null` on as it came, since
  it is a value Claude Code gave. Only `undefined` leaves the field out. The endpoint reads
  `null` as None.
- **The host test runs on every system** (minor): it builds `ClaudeHostHarness` and an
  `Endpoint` without starting either, so it carries no Windows skip. The host itself
  refuses to start on Windows.

No new restriction and no lost capability ships. Nothing in the start commit conflicted
with the design.

## Deploy steps for the lead

- **The runner's version is not bumped**, since the rules forbid changing versions. The
  runner changed on the same leg (6), and `moxi-turns/.claude-plugin/plugin.json` still
  says 0.3.17. `tests/test_claude_plugins.py` says Claude Code runs a user-scope plugin
  from a cache kept per version. So an install made before this keeps running the old
  runner until a new version is cut. Until then its sessions send no `is_interactive`,
  and `window` reads None, which callers count as no window. That is safe, but the
  feature stays dark there. Whether the release bumps the runner's manifest is the lead's
  call.
- No config, setting, store migration or new environment variable.

## Before the local checks

- 23 files changed. The design said about 14; the rest are test files that each gained a
  small test.
- Other open builds touch `README.md`, `CHANGELOG.md`, `module.py` and
  `contracts/socket-protocol.md`. My edits there are additions:
  - In `module.py`, two new comment lines after `#: one.` and `13,` after `12,`.
  - In the contract, one changed `hello.json` sentence and a changed `session` result
    line.
  - The CHANGELOG bullet is at the top of Unreleased.
- No part of this was built in packages/services, and there is no caller and no example
  of a caller finding its own session id.

## Owed

**On Windows and macOS: every Python test file added to or changed.** From `packages/turns`:

    uv run --locked pytest -q -n 4 tests/test_claude_endpoint.py tests/test_guard_run.py tests/test_client.py tests/test_claude_host.py tests/test_codex_host.py tests/test_opencode_host.py tests/test_pi_endpoint.py tests/test_acp_host.py tests/test_contract.py tests/test_doctor.py

- On Windows, `test_claude_endpoint.py` and `test_client.py` skip as whole files (Unix
  `mod.sock` and socket client), as do the new `test_guard_run.py` tests (`UNIX_LEG`).
- The Claude host does not run on Windows. `test_claude_host.py` holds the host's tests,
  and most of them skip there. My one test in it starts nothing and is unmarked.

**On macOS: the plugin tests.** From `packages/turns`:

    uv run --locked pytest -q -m slow tests/test_claude_plugins.py

**On Windows: the plugin tests I changed** (`runner.test.ts`, `after-tool.test.ts`). From
`packages/turns/src/moxi_turns/claude`:

    claude plugin test moxi-turns

A good part of this plugin's tests fails on Windows today because the test kit knows only
`/` in a path; that is not from this change.

**Owed, not mine:** one real Claude Code session at a terminal and one `claude -p` run,
each read with `moxi_turns.find(...)`. They should read `window` True and False.
