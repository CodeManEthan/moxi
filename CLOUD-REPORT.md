# Cloud report: turns' Codex host on Windows

effort: high

Start commit: `9d93acdc606f27279f0780107da40695e95cdb55` (checked out as given, not a tip).
Branch: `claude/cloud-chw-b6-codex-windows-on`.

## What was there already

The start commit had the whole frame this change sits in: `codex_host_refusal`,
`codex_extra_installed`, `codex_host_available`, the entry's refusal before any endpoint,
the doctor's `Codex host` row, the link (`unix_link.py`), the hooks over the named pipe,
and every launcher branch that repeats turns' reason (`presets.mode_of`,
`compose/codex.py`'s `mode`, `_host_refusal`, the resume and fork refusals,
`rotation.steer_unreachable`, `tick.wrap_marks_note`). All of those branches are kept.
What was built is the rest: the fixed Windows sentence replaced by the three questions,
and the launcher's headless launch without a name moved under the host on Windows.

## What was built, file by file

### turns

- `src/moxi_turns/codex_host.py`: `WINDOWS_REFUSAL` is gone (from `__all__` too).
  `codex_host_refusal(env)` is None off Windows and reads nothing there. On Windows
  (keyed on `sys.platform`, through a small `_on_windows()`, never on `AF_UNIX`) it asks,
  in order, first reason wins, each question that fails for a reason of its own refusing
  nothing and raising nothing:
  1. Winsock's Unix sockets (`_has_unix_sockets`, `functools.cache`, so once a process):
     `NO_UNIX_SOCKETS` = `this Windows has no Unix sockets; Windows 10 version 1803 is
     the first with them`.
  2. The app-server socket's path (`_socket_path_refusal`): `Layout(MODULE).runtime_dir(env)`,
     `protocol.v2_root`, `protocol.endpoint_name(CodexHarness.name, <nonce>)` with a
     nonce of `x` as long as `endpoint.new_nonce()` gives, then
     `protocol.endpoint_socket(..., protocol.CODEX_APP_SOCK)`, handed to
     `unix_link.refusal`. No length is typed in.
  3. The version (`_version_refusal`): `codex_appserver.program(env)`, read by
     `launch_argv(found, ["--version"], windows=True)`; the first `X.Y.Z` it prints; a
     pre-release of a version counts as that version. Words: `it needs Codex 0.172.0 or
     later on Windows, and this one is 0.150.0`. The least version is one constant,
     `WINDOWS_LEAST_CODEX = "0.172.0"`; the time limit `VERSION_READ_S = 5.0`.
  The read (`_version_output`) on Windows starts the program with `moxi.proc.tie` (a
  kill-on-close job), the one command line of `windows_command_line` for a custom `.cmd`,
  stdin closed, `CREATE_NO_WINDOW`; the job is closed when the read ends, at the time
  limit too, so nothing it started outlives it. Elsewhere (only where a test stands
  Windows in) it is `moxi.proc.run(..., end_leftovers=True)`. `moxi.proc.run` is not used
  on Windows because it refuses a command string (which the `.cmd` route needs) and sets
  no `CREATE_NO_WINDOW`. Reads are kept per program file, keyed on normalised path, size
  and `st_mtime_ns`, a read that gave nothing kept the same way, under a lock.
  `codex_host_available()`'s docstring says it asks the questions on Windows.
- `src/moxi_turns/unix_link.py`: `has_unix_sockets()` opens a Unix socket through the
  existing `_Winsock` and closes it at once; only 10047 (`WSAEAFNOSUPPORT`) answers no.
  Added to `__all__` (sorted). `refusal()` now quotes the path in plain single quotes
  instead of `!r`, so a Windows path reads with single backslashes; its words are
  otherwise unchanged.
- `src/moxi_turns/endpoint.py`: `new_nonce()` (the endpoint's `secrets.token_hex(6)`),
  used by `Endpoint` and by the path question, so the example name follows the real one.
- `src/moxi_turns/codex.py` (`rows` docstring) and `src/moxi_turns/__init__.py` (the API
  list): say what the refusal answers now.
- `README.md` (Requirements) and `CHANGELOG.md` (the unreleased refusal entry rewritten).
- Tests: `tests/conftest.py` (new autouse `codex_version_not_read`: the version read runs
  nothing unless a test puts its own in, and the version and Winsock caches start empty);
  `tests/fake_codex.py` (`--version` prints `VERSION_LINE`, `codex-cli 0.172.0 (stub)`;
  `FAKE_CODEX_VERSION` says another, `hang` records a `version` event with its `child` and
  never answers); `tests/run_codex_host.py` (no replacement of the refusal; it keeps the
  `host` event); `tests/real_codex_check.py` (docstring); `tests/test_codex_host_entry.py`;
  `tests/test_hook_ipc.py` (drops its assertion on the old sentence).
  `tests/codex_console_driver.py` needed no change: nothing in it said the refusal was
  replaced. No test pinned `0.160.0`.

### launcher

- `src/moxi_launcher/presets.py`: new `headless_without_sockets()` (in `__all__`, sorted):
  True only beside a turns whose API has no `codex_host_refusal` (or no turns API), where
  `unix_sockets()` is False. `mode_of` asks it in place of `unix_sockets()`; words
  unchanged. `unix_sockets()` docstring names its two callers' meanings. `mode_of`
  docstring updated.
- `src/moxi_launcher/compose/codex.py`: `mode` asks `headless_without_sockets()`;
  module docstring and `cache_row_problem` docstring corrected. `HOST_MISSING` stays true
  in each case left (not installed, no extra, or an older turns without sockets).
- `src/moxi_launcher/rotation.py`: `steer_unreachable` asks the same helper; docstring.
- `tick.wrap_marks_note` is unchanged: it follows `compose.codex.mode`.
- `README.md` (the headless/host paragraph) and `CHANGELOG.md` (the unreleased refusal
  entry rewritten). The keep-warm sentence that both rows are Linux and macOS only is kept.
- Tests: `tests/conftest.py` (the autouse fixture also answers
  `headless_without_sockets` False: a turns that answers its refusal with no reason);
  `test_presets.py`, `test_compose.py`, `test_rotation.py`, `test_run_limit.py`,
  `test_bind.py`, `test_page.py`, `test_replay.py`. The stand-in reason in these tests
  is now the version sentence. `test_traits.py` still uses the old sentence as a
  made-up reason in one test; it asserts only that the reason is passed through, so it was
  left alone.

## Tests added and what each proves

turns, `tests/test_codex_host_entry.py` (Windows stood in for on every system by
`StandIn`: `sys.platform`, `unix_link._WINDOWS`, a fake Winsock, a program file, the read
recorded):

- `test_windows_with_unix_sockets_and_a_good_codex_gives_no_reason`: None; Winsock opened
  and closed once; one read of `[program, --version]`.
- `test_no_unix_sockets_is_the_first_reason`: 10047 gives the exact sentence, before a
  long path and an old Codex; Winsock asked once; no read.
- `test_any_other_winsock_error_refuses_nothing` (10093, 10055, 10013).
- `test_a_socket_path_too_long_is_the_second_reason`: exact words with the made-up name,
  163 bytes, before an old Codex, no read.
- `test_the_path_limit_is_the_one_a_real_endpoint_meets`: against the path a real
  `Endpoint` gives (`endpoint_socket(ep.dir, CODEX_APP_SOCK)`), 107 bytes is let in and
  108 refused, naming that path with its nonce made up.
- `test_the_version_is_the_third_reason`: 0.150.0, 0.171.9 and 0.171.0-beta.1 refused
  with exact words; 0.172.0, 0.172.0-alpha.3, 0.172.1, 0.173.0, 1.0.0 let in; the first
  `X.Y.Z` counts.
- `test_a_version_that_cant_be_read_refuses_nothing`: no output, empty, no number, two
  parts, text; kept, so one read for two questions.
- `test_a_missing_program_refuses_nothing`: None, `ProgramMissing`, a file that isn't there.
- `test_a_config_that_cant_be_read_refuses_nothing`: the real `program()` over a broken
  turns config.
- `test_any_other_error_in_a_question_refuses_nothing`.
- `test_a_custom_cmd_is_read_by_the_one_command_line`: the Windows route (`_IN_JOB`) is
  given exactly `windows_command_line(launch_argv(...))`, stdin `DEVNULL`,
  `CREATE_NO_WINDOW`; the job is closed after a read and after a time-out.
- `test_an_old_codex_replaced_by_a_new_one_is_taken_without_a_restart` and
  `test_a_new_codex_replaced_by_an_old_one_is_refused`.
- `test_a_second_question_about_the_same_file_starts_no_process`.
- `test_linux_and_macos_give_no_reason_and_start_nothing` (with Winsock and Codex set to
  refuse, with and without `AF_UNIX`).
- `test_windows_is_keyed_on_itself_not_on_unix_sockets_in_python`.
- `test_the_stub_codex_is_read_as_a_process` (the real read, the stub `codex`: 0.172.0 let
  in, 0.150.0 refused).
- `test_a_codex_that_hangs_is_ended_at_the_time_limit`: the real read of a stub that hangs
  with a child: None, nothing it started left running, and a second question starts nothing.
- Changed: `test_a_refusal_makes_the_host_unavailable_with_the_extra_installed` (doctor row
  `Codex host`, `off`, with the version sentence; no row and `codex_host_available()` True
  once the program is replaced by a good one); `test_the_entry_exits_1_with_the_reason_before_any_endpoint_opens`
  (the real refusal, exit 1 with the version sentence, nothing launched, exit 2 for a bad
  flag reads no version); `test_the_systems_refusal_is_said_first_and_the_console_is_not_asked`.

launcher:

- `test_presets.py`: `test_only_an_older_turns_holds_a_headless_codex_launch_to_unix_sockets`
  (the helper over no turns, older turns, no reason, a reason, with and without sockets);
  `test_a_headless_codex_launch_beside_an_older_turns_without_unix_sockets_is_exec`
  (today's words exactly); `test_beside_a_turns_with_no_reason_codex_runs_under_the_host_without_unix_sockets`
  (terminal, slot, headless × with and without a name: `mode_of` and the resolver give
  `host`, no warning).
- `test_compose.py`: `test_a_headless_codex_launch_beside_an_older_turns_without_unix_sockets_is_exec`;
  `test_beside_a_turns_with_no_reason_every_codex_launch_runs_under_the_host` (terminal,
  slot, headless × named or not, each also resumed, and unnamed forked: all `host`).
- `test_rotation.py`: `test_a_headless_codex_run_beside_an_older_turns_without_unix_sockets_is_unreachable`
  (exact words); `test_a_codex_run_is_reached_beside_a_turns_with_no_reason_without_unix_sockets`
  (steer reaches headless and slot runs; `tick.wrap_marks_note` is None);
  `test_wrap_marks_no_steer_can_reach_are_warned_of` now pins both turns.
- `test_replay.py`: `test_a_headless_codex_host_row_replays_under_the_host_without_unix_sockets`
  (resume, relaunch, fork).
- `test_page.py`: the form offers `host` for each target without sockets beside a turns
  with no reason, `exec` headless beside an older one.
- `test_run_limit.py`, `test_bind.py`: pin the new question where they pinned sockets for
  the mode. The cache-row tests that pin `unix_sockets` (`test_compose.py`'s
  `sockets` fixture and refusal tests, `test_presets.py`'s `timed_hosts` and its
  defaults test, `test_replay.py`'s cache-row replay) are kept as they were.

A queue run and a child launch are composed through `presets.resolve` / `mode_of` and
`compose.codex.mode`, which the tests above cover; no separate queue or child test was
added.

## Suites run (sandbox, Linux, Python 3.12, as an unprivileged user, umask 022)

- turns, whole suite, `-n 4`: 6671 passed, 19 skipped, 0 failed, 349.7 s. Skips are
  system ones (no zsh/pwsh/Claude Code/OpenCode/Codex on PATH, Windows-only cases).
- launcher, whole suite, `-n 4`: 11935 passed, 2 skipped, 0 failed, 366.5 s. Skips: node
  and the root `npm ci`; git older than 2.48. Browser tests ran (Playwright given a
  folder of symlinks named for the build it wants).
- Five runs under `-n 2` of the tests that wait on a process or time
  (`test_a_codex_that_hangs_is_ended_at_the_time_limit` and both
  `test_the_stub_codex_is_read_as_a_process`): 3 passed each time, 2.90 to 3.47 s.
- `moxi-dev check --static`: first run failed only `renames` on a test fake's attribute
  named `closed` (renamed); the final run passed, see below.
- `moxi-dev check --only lint`: fails only on the known `_wmi` DEP001 in
  `packages/moxi-dev/tests/test_kit.py`; turns and launcher clean.

## Owed on Windows and macOS (not run here)

Every test file added to or changed, one command per package, from a checkout:

    cd packages/turns
    uv run --locked pytest -q -n 4 tests/test_codex_host_entry.py tests/test_hook_ipc.py tests/test_unix_link.py tests/test_codex_console.py tests/test_host_life.py

    cd packages/launcher
    uv run --locked pytest -q -n 4 tests/test_presets.py tests/test_compose.py tests/test_rotation.py tests/test_run_limit.py tests/test_bind.py tests/test_page.py tests/test_replay.py

Run on Windows for the first time:

- The Windows branch of `_version_output` (`moxi.proc.tie`, the job, `communicate`) for
  real: `test_the_stub_codex_is_read_as_a_process` and
  `test_a_codex_that_hangs_is_ended_at_the_time_limit` reach it there.
- `unix_link.has_unix_sockets` against real Winsock: every host process test on Windows
  (the host's real refusal, now that `run_codex_host.py` no longer replaces it), and
  `test_codex_console.py`, whose host goes through the real refusal and reads the stub's
  `--version` through the job.

Unsure on Windows, and why:

- `test_a_codex_that_hangs_is_ended_at_the_time_limit`: it checks at once that the stub and
  its child are gone after the job is closed. Closing a kill-on-close job starts the
  processes' ending; the read then waits for the first process, not for the child. If the
  child's end lags, the check may see it. If it flakes, the fix is in the test (wait up to
  `PROC_WAIT_S`) or in the read (wait for the job to empty), not in the rule.
- `test_codex_console.py` and the host process tests: each host start now runs the stub's
  `--version` once more through `cmd.exe` if `console_script` writes a `.cmd` there, about
  a Python start's time added to each.
- `test_the_path_limit_is_the_one_a_real_endpoint_meets`: it builds the padding from the
  short test folder's length in the user's profile; it needs that folder to be under 63
  bytes, which `turns_env`'s docstring says it is.

Owed too on Windows with a real Codex 0.172.0, signed out (not this build's to run).
PowerShell, from the repo root:

    $env:CODEX_HOME = "$env:TEMP\moxi-w-codex"; $env:MOXI_HOME = "$env:TEMP\moxi-w-home"
    New-Item -ItemType Directory -Force $env:CODEX_HOME, $env:MOXI_HOME, "$env:TEMP\moxi-w-work"
    uv run --locked moxi doctor turns
    uv run --locked moxi launcher run --harness codex --target terminal --cwd "$env:TEMP\moxi-w-work"
    uv run --locked moxi launcher run --harness codex --target headless --cwd "$env:TEMP\moxi-w-work" --brief "Reply ok."

A pass: the doctor shows `Codex extra` `ok`, `Codex binary` `ok` with the program's path,
and no `Codex host` row. The terminal launch prints no `[not-yet]` line and opens Codex's
window under the host, which shows Codex's sign-in. The headless launch prints no
`codex exec` warning and starts the host (`moxi launcher show` names mode `host`); with
no sign-in it may then end with Codex's own sign-in reason, not with a refusal of turns'.
With a Codex older than 0.172.0 instead, each launch is refused before anything starts with
`it needs Codex 0.172.0 or later on Windows, and this one is <version>`, and the doctor's
`Codex host` row is `off` with it.

## Waits

    [[wait]]
    id = "W1"
    text = "On this build, on Windows with a signed-in Codex, one short turn of each kind of launch: headless without a name, headless with a name, a window without a name, a window with a name, and a slot if slots runs there. It holds this stage's finish, not its build."

    [[wait]]
    id = "W2"
    text = "On Windows with a signed-in Codex under the host, a guard refuses a real call in a model turn. It holds this stage's finish, not its build."

Commands for W1, PowerShell from a checkout, with a work folder `$w` (comms installed for
the named ones; pick names that are free):

    $w = "$env:TEMP\moxi-w1"; New-Item -ItemType Directory -Force $w
    uv run --locked moxi launcher run --harness codex --target headless --cwd $w --brief "Reply with the single word ok."
    uv run --locked moxi launcher run --harness codex --target headless --identity w1-headless --cwd $w --brief "Reply with the single word ok."
    uv run --locked moxi launcher run --harness codex --target terminal --cwd $w
    uv run --locked moxi launcher run --harness codex --target terminal --identity w1-window --cwd $w
    uv run --locked moxi launcher run --harness codex --target slot --cwd $w   # only where slots runs

A pass, each: no `[not-yet]` line and no `codex exec` warning; `moxi launcher show <the
launch>` names mode `host`; the headless ones end their one turn with an answer and the
row's end is recorded; in the window ones a prompt typed by hand gets an answer and
`moxi doctor turns` (or the page's Sessions) shows the session under turns. Slots' own
README says native Windows commands exit 3, so the slot line is expected not to apply.

Commands for W2: turn a guard on that covers Codex's shell tool (for example the shipped
removal guard), then in a window launch (`--target terminal`, as above) ask the model to
run a command the guard covers (for example to delete a throwaway file in `$w` with
`rm`). A pass: the call is refused before it runs, with the guard's reason in the turn,
and the file is still there.

The largest hook question such a session sent: no record of it exists today that I
found. The host's log (`codex-host.log` in turns' state folder) does not log sizes, and
`hookresults` keeps listener text sizes only. The limits now: over the named pipe, one
`moxi.ipc` line, `moxi.ipc._wire.MAX_LINE` = 4 MiB, which turns names as
`codex_hooks.IO_MAX_BYTES` (4 MiB) with `codex_hooks.IO_ENVELOPE_BYTES` (256) kept for
the envelope; over the Unix socket (Linux, macOS), one `protocol.LineConn` line,
`protocol.MAX_LINE` = 4 MiB. Both unchanged.

## Sentences that say the host runs on Windows (for the lead to check)

- `packages/turns/README.md:1768-1769`: "The Codex host runs on Linux, macOS and Windows,
  on Windows with Codex 0.172.0 or later."
- `packages/turns/README.md:1784-1785`: "On Windows the host needs 0.172.0 or later (above)."
- `packages/turns/CHANGELOG.md:184`: "turns' Codex host runs on Windows, with Codex 0.172.0
  or later."
- `packages/launcher/README.md:469-470`: "The host runs on Linux, macOS and Windows, on
  Windows with Codex 0.172.0 or later."
- `packages/launcher/CHANGELOG.md:271-272`: "Codex launches on Windows run under turns'
  Codex host, as on Linux and macOS, a headless launch without an identity included, ..."
- `packages/launcher/src/moxi_launcher/compose/codex.py` module docstring: "A headless
  launch without a name runs under the host wherever turns' host can start, on Windows too."

None says it was seen, tested or proved, and none speaks of comms mail reaching a Codex
session on Windows.

## Decisions the design left open

- (minor) The made-up endpoint name is `codex-` and twelve `x`, its length taken from
  `endpoint.new_nonce()`. A new one-line function in `endpoint.py`, which the design's file
  list doesn't name, so that the length is taken from the code and not typed in.
- (minor) `unix_link.refusal` quotes the path with plain single quotes instead of `!r`,
  so a Windows path doesn't show doubled backslashes. Same words otherwise; the one test of
  it asserts substrings and still passes.
- (minor) `unix_link.has_unix_sockets` is a new public name in turns' `unix_link`; not
  in `moxi_turns`' API, no interface number.
- (minor) Off Windows, the read uses `moxi.proc.run(end_leftovers=True)`; it runs only
  where a test stands Windows in. On Windows it uses `moxi.proc.tie` as `codex_appserver`
  does, since `moxi.proc.run` takes no command string and sets no `CREATE_NO_WINDOW`.
  Forecloses nothing.
- (minor) The version is read from standard output alone; standard error is dropped.
- (minor) The version cache holds a lock across one read, so a second thread asking about
  any program waits up to the time limit once.
- (minor) The launcher helper treats "no turns API" like an older turns (falls back to
  `unix_sockets()`). Beside no turns the Codex launch is `exec` or `interactive` anyway.
- No interface number, setting or verb was needed; none was taken.

## Deploy steps

None: no config, setting or store migration.

## Before the local checks

- The turns test conftest now stands in for the version read in every test
  (`codex_version_not_read`); a test that wants a real read sets
  `codex_host._version_output` back (see `REAL_VERSION_OUTPUT_FN` in
  `test_codex_host_entry.py`).
- The launcher test conftest now also answers `presets.headless_without_sockets` False.
- comms is untouched; its tests still name the old sentence as a made-up reason.

## Sandbox notes, not failures of this build

- `moxi-dev check --only lint` fails on `_wmi` (DEP001) in `packages/moxi-dev/tests/test_kit.py`, known.
- uv warns that `native-tls` is deprecated; harmless.

## Scan

Build commit: `626eec45c` ("turns, launcher: the Codex host may start on Windows").

    uv run --locked moxi publishing scan --ci --rev HEAD --from 9d93acdc606f27279f0780107da40695e95cdb55 .

Run after the build commit, with this report in the tree: exit 0, no findings printed
(only uv's own `native-tls` deprecation warnings). Run again after this report's commit
before the push; its exit code is in the final message. My own read of
`git diff 9d93acdc606f..HEAD` for home paths, machine or user names, tokens and keys
found none.

## Static checks, final

`moxi-dev check --static` on the final tree: tags, refs, names, ruff, renames, release,
pronouns, machine, times and reads pass; exit 0 (495 s).
