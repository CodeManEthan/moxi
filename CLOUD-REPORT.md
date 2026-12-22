# Cloud report: the plugin copy the harness loaded

Start commit: 088fc7e45fea773276b686eaeb8b1e67dbaf3bc9 (fetched after `git fetch --unshallow origin`).
Branch: claude/cloud-aonv-b5-plugin-copy-held. Build commit: one, `turns: the held-code
reading compares the plugin file the harness loaded`.

## What the start commit already had

`moxi.code`, `moxi_turns/code.py` (`Held(harness, env)` with `_plugin_file`),
`Endpoint._code`, `refresh_code`, `code` in the `session` answer and doctor's rows were all
there, as the brief said. None of the `--plugin-file` work was: built in full. Nothing in
the start commit stood in its way. None of the update-request work (`old_code.py`,
`answer_loan`, `accept_wake_loan`, `INTERFACES`, ...) was ported.

## Built, file by file (all under packages/turns, 13 files)

- `src/moxi_turns/code.py`: `Held.__init__` takes keyword `plugin_file` (None by default).
  A named file is used as it is; none named, `_plugin_file` finds the placed copy. Both the
  path and its `is_file()` sit inside the `try`, so a bad, unreadable or non-file path gives
  no `files` and never stops the endpoint. `_plugin_file`'s docstring says it is the
  fallback (the OpenCode host, or a runner from before the name).
- `src/moxi_turns/endpoint.py`: `Endpoint.__init__` gains keyword `plugin_file` after
  `session_id`; the one `Held(...)` call passes it. No other constructor line changed.
- `src/moxi_turns/claude_endpoint.py`: `main` adds `--plugin-file` (`help=SUPPRESS`, not
  required), passes it to `Endpoint` and to `pi_endpoint.run` for `--harness pi`; one
  sentence in `main`'s docstring. `_context`, `_context_answer`, `_ContextTask` and the
  module docstring are untouched.
- `src/moxi_turns/pi_endpoint.py`: `run(*, headless, plugin_file=None)` passes it to
  `Endpoint`; its docstring names it.
- `claude/moxi-turns/hooks/register.ts` (`spawn`): argv is
  `[...command, '--plugin-file', `${$.plugin.root}/hooks/register.ts`, ...(headless ? [HEADLESS] : [])]`.
  The floors comments are untouched.
- `pi-extension/moxi-turns.ts` (`spawnEndpoint`): args are
  `[...argv.slice(1), '--harness', HARNESS, '--plugin-file', fileURLToPath(import.meta.url), ...headless]`.
  The `?load=` query Pi's loader may add is dropped by `fileURLToPath`.
  Each path is its own argv entry (`spawn` with an array, and `$.process.spawn({argv})`), with
  no shell, so spaces and letters outside ASCII pass through on every system.
- `claude/moxi-turns/tests/world.ts`: `ROOT_COMMAND` (what endpoint.json names),
  `PLUGIN_FILE` (the runner's own file, built from `import.meta.url` with a drive-letter
  path turned to backslashes, as `$.plugin.root` gives it on Windows; the test kit allows no
  `node:` import), and `ROOT_ARGV = [...ROOT_COMMAND, '--plugin-file', PLUGIN_FILE]`.
- `runner.test.ts`: the two `MOXI_TURNS_ENDPOINT` cases expect `--plugin-file PLUGIN_FILE`.
  Every other `w.spawned` line already uses `ROOT_ARGV`/`HEADLESS_ARGV`, so they now check the
  name with and without `--headless`, with the command from endpoint.json.
- `guards.test.ts`: `ROOT` is `ROOT_COMMAND` (it goes into endpoint.json); the headless
  spawn expects `[...ROOT_ARGV, HEADLESS]`.
- `tests/test_code.py`, `tests/test_pi_extension.py`: below.
- `README.md`: the held-code paragraph says the plugin copy is the one the harness loaded,
  named by the runner or extension, else the placed copy. `CHANGELOG.md`: one new bullet,
  first under `## Unreleased`; no other line changed.

No interface number changed. No file outside packages/turns changed; no `renames.tsv` row
was needed.

## Tests added or changed

tests/test_code.py
- `Reading` takes `plugin_file` and records it.
- `test_a_named_plugin_file_is_part_of_the_reading`: a file under `a dir é/plugin copé.ts`
  reads `current`, then after a change reads `old` with packages `["turns"]`.
- `test_a_named_plugin_file_wins_over_the_placed_copy`: with a named file, a change to the
  placed OpenCode copy alone leaves the reading `current`.
- `test_with_no_plugin_file_named_the_placed_copy_is_part_of_the_reading` (existing, kept).
- `test_a_named_plugin_file_that_cannot_be_read_stops_nothing[missing|a folder]`.
- `test_an_endpoint_hands_its_plugin_file_to_its_reading[True|False]`: `Endpoint(...,
  plugin_file=)` gives `Held` that file, or None.
- `test_the_endpoint_command_passes_its_plugin_file_on[True|False]` (Claude harness) and
  `test_the_pi_endpoint_passes_its_plugin_file_on[True|False]`: `main` passes it to
  `Endpoint`, and for `--harness pi` to `pi_endpoint.run`, which passes it to `Endpoint`.
  A stand-in `Endpoint` refuses with `ConfigError` so the entry point ends there; `os.dup`,
  `dup2`, `fdopen`, `signal.signal` and `logging.basicConfig` are stubbed, so the test
  process's streams and signals are untouched.
- Nothing in them depends on Linux (no shell, no `/` paths, `pathlib` throughout).

tests/test_pi_extension.py
- `spawned(r, start)`: finds `--plugin-file PATH` in a recorded start, checks it resolves to
  the run's own extension copy (`work/ext/moxi-turns.ts`), cuts it, and the four cases check
  the rest still ends `--harness pi` or `--harness pi --headless` as before.

The runner's tests (world.ts, runner.test.ts, guards.test.ts) RAN here: the repo runs them
with `claude plugin test <plugin folder>` (pytest's `test_claude_plugin_test_passes`, marked
`slow`). Claude Code 2.1.354 is on PATH here: 406 pass, 0 fail at baseline and after, in
about 9 s; through pytest `-m slow tests/test_claude_plugins.py` 2 passed.

## Suites run (as user `builder`, umask 022, UV_PYTHON=3.12)

- packages/turns whole default suite, `-n 4`: 5451 passed, 14 skipped, 0 failed; 243 s.
- packages/turns `-m browser` (Playwright Chromium via a symlink folder for build 1248):
  72 passed; 72 s.
- packages/turns `-m slow tests/test_claude_plugins.py`: 2 passed; 12 s.
- `claude plugin test moxi-turns`: 406 pass, 0 fail.
- Five runs under `-n 2` of tests/test_code.py and tests/test_pi_extension.py (they wait on
  a comparison thread and spawned processes): 76 passed each time, 19-20 s each, no flake.
- `uv run --locked moxi-dev check --static`: exit 0 (tags, refs, names, ruff, renames,
  release, pronouns, machine, times, reads all pass); 311 s.
- `uv run --locked moxi-dev check --only lint`: only fails on the known deptry `_wmi`
  finding in packages/moxi-dev/tests/test_kit.py (not mine); turns passes.

## Failures

None of mine. The lint step's `_wmi` finding is the known sandbox one.

## A newer runner with an older endpoint

The runner and its endpoint normally come from one install: turns' setup writes
`endpoint.json` into the same placed copy whose runner reads it, and a launch hands
`--plugin-dir` and `MOXI_TURNS_ENDPOINT` together from one environment (the copy's folders
when the copy is current, else its own package folders). Pi's settings file is written
beside the extension by the same setup. An older runner with a newer endpoint (pip/uv
upgrade with no `moxi install turns`) passes no argument and gets the placed-copy fallback.

The pair can still meet: a user-scope Claude Code or Pi started by hand from inside a
launched session inherits that launch's `MOXI_TURNS_ENDPOINT` (an absolute command of the
launching environment), and the runner prefers the variable to endpoint.json. If that
environment's turns is older than the copy placed by a newer one, the newer runner spawns
the older endpoint with `--plugin-file`; argparse refuses it (exit 2, usage on stderr), no
hello comes, and the runner logs "the endpoint ended: exited 2" and runs the session
without the endpoint (`endpointEnded` decides any held gate `failed`). That is the same outcome as
any other endpoint that will not start. Running `moxi install turns` (or a launch) from the
older environment, or starting from a shell without the inherited variable, mends it.
Decision for the lead (minor, forecloses nothing): I did not add a fallback (such as a
retry without the argument). If wanted, the runner could re-spawn once without
`--plugin-file` when the child exits 2 before its hello.

## Decisions left open

- (minor) Pi's `--plugin-file` goes after `--harness pi` and before `--headless`, as the
  brief puts it; Claude's goes before `--headless`.
- (minor) world.ts builds `PLUGIN_FILE` from `import.meta.url` itself, because the plugin
  test kit refuses `node:url`; on Windows it assumes `$.plugin.root` is the native
  backslash path with no trailing separator. Owed proof on Windows with the plugin tests.

## Deploy steps

None: no config key, setting or store migration. A session picks up the argument once its
runner and endpoint come from a build with it (`moxi install turns` places the new runner).

## Owed by the lead

- Windows and macOS: tests/test_code.py and tests/test_pi_extension.py (and the runner's
  plugin tests, for the Windows `PLUGIN_FILE` form).
- The proof with a real harness belongs to a later stage; none was started.
- The other build that adds the update request changes `Endpoint.__init__` too: this one
  adds only the `plugin_file` parameter and changes the one `Held(...)` call.

## Scan

See the final message for the exit code of
`moxi publishing scan --ci --rev HEAD --from 088fc7e45fea773276b686eaeb8b1e67dbaf3bc9 .`
run after both commits (it covers this report too).
