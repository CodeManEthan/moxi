# Cloud report: the Codex host's hooks over moxi.ipc on Windows

Start commit: `b1dcc6de8fe9e10c1d3bb6512f28cd26e8759555`. Branch
`claude/cloud-chw-b4-codex-windows-hooks`. Build commit: the one before this report.
All runs on Linux (x86_64), as a non-root user, umask 022, `UV_PYTHON=3.12`.

## What was built, file by file

- `packages/turns/src/moxi_turns/codex_hooks.py`
  - `answers_over_ipc()`: `sys.platform == "win32"`, nothing else. `is_pipe(address)`:
    a string whose start is `\\.\pipe\` or `\\?\pipe\` in any case; `PIPE_PREFIXES`.
  - `HookServer.address` (property): `str(self.socket_path)`; `socket_path` stays.
  - `IpcHookServer`: an answer whose `HookAnswer` has `on_sent` gets `"receipt": true`,
    and that `on_sent` is kept for the asking connection. `hook.received`
    (`RECEIVED_METHOD`) runs it at most once, on a worker thread (`aio.offload`), outside
    the event lock; with nothing kept it answers ok. A connection that closes drops what it
    kept (`on_close`). `answer()` no longer runs `on_sent` itself. The `hook.holds` log line
    names the harness (`the codex host ...` for Codex).
  - `_IpcPing`: takes `address=` (the `--socket` word); one deadline `wait_s` after the
    body starts covers connect (capped at `PING_TIMEOUT` as before), hello and call, on
    every system. When the reply carries `"receipt": true` it calls `hook.received` at the
    end of the body, before printing, waiting at most `RECEIVED_WAIT_S` (1 s) and at most
    half of what is left; any `Exception` there is logged and the answer still prints.
  - `host_answers`: an address that is a pipe (or none) is asked over moxi.ipc with
    `hook.holds`, connect/hello/call held to its one wait; a socket path as before.
  - `main`: `--hooks NAME` or a `--socket` that is a pipe → `_IpcPing`; else `_Ping`.
  - Docstrings fixed throughout (module, `HookAnswer`, `IpcHookServer`, `_IpcPing`,
    `host_answers`, `main`, `HOST_ENV`).
- `packages/turns/src/moxi_turns/codex.py` (`attach`): `hook_address` worked out once,
  `protocol.address(hooks_name(endpoint.name))` when `answers_over_ipc()`, else
  `str(hooks_socket(endpoint.dir))`; that string goes to the session flags (`--socket`),
  `MOXI_TURNS_CODEX_HOST` and the server. `IpcHookServer` on Windows, `HookServer`
  elsewhere. Docstring words.
- `packages/turns/src/moxi_turns/protocol.py`: `connect` raises `OSError` saying this
  Python has no Unix sockets (AF_UNIX); `probe` answers `UNKNOWN` with that error.
  Comment on `CODEX_HOOKS_SOCK`.
- `packages/turns/src/moxi_turns/module.py`: `MOXI_TURNS_CODEX_HOST` text says "the hook
  address (a socket, or a pipe on Windows)".
- `packages/turns/CHANGELOG.md`: new first bullet under Unreleased; the sentence about the
  Unix-socket server corrected to "The Codex host itself remains unavailable on Windows."
  README unchanged (its passages stay true).
- `packages/turns/tests/hook_asks.py` (new helper, not in the brief's file list): asks
  either server a hook (`ask`, with `hook.received` after a receipt), `serving`,
  `use_ipc_hooks` (puts a Codex host on the IPC server on any system), slow servers, and
  `serve_hooks`.
- `packages/moxi-dev/renames.tsv` (outside the package): two `keep` rows so the static
  renames check passes (`conn.closed` in codex_hooks.py, `who="any"` in a test).
- Tests unskipped and moved to `serve_hooks`/`hook_asks.ask`/`harness.hook_address`:
  test_codex_hooks, test_codex_tool_hooks, test_codex_user, test_codex_host,
  test_codex_commands, test_codex_agents, test_codex_shells, test_codex_mcp,
  test_stop_bounds (Codex test only), test_hook_ipc (`needs_endpoint`), test_doctor
  (`test_the_codex_host_times_a_ping_from_its_stamp`), test_codex_limits (`needs_host`),
  test_codex_program (skip near 90).

## Tests added and what each proves

test_codex_hooks.py:
- `test_both_hook_servers_answer_the_codex_ping_alike[socket|pipe]`: one table of
  frames through the real ping; same lines, refusals, blocks, order on both servers.
- `test_the_first_starts_mark_clears_once_the_ping_has_the_answer`: the mark clears only on
  the ping's `hook.received`, after the answer.
- `test_a_client_that_dies_before_it_reads_the_start_leaves_the_mark`: no receipt, no clear.
- `test_over_the_pipe_only_the_asking_connections_receipt_clears_the_mark`: another
  connection's `hook.received` clears nothing; a second receipt runs nothing.
- `test_the_receipt_runs_while_a_stop_holds_the_event_lock`: `on_sent` runs outside the lock.
- `test_a_receipt_that_fails_or_hangs_still_lets_the_ping_print[...]`: failure/hang,
  with and without the wall: answer printed, within the bound.
- `test_an_answer_without_on_sent_keeps_todays_keys`: no `receipt` key, no new call.
- `test_host_answers_asks_the_pipe_its_address_names`,
  `test_host_answers_says_no_for_nobody_at_the_pipe`,
  `test_host_answers_holds_one_wait_for_every_step[...]`: `hook.holds` over moxi.ipc at
  the given pipe address (not one worked out from its own env); one wait.
- `test_the_user_level_hook_judges_a_call_the_pipes_host_doesnt_hold`: the user hook
  judges what the host does not hold.
- `test_the_ping_takes_the_pipes_address_from_its_command_line`: the ping uses the
  `--socket` word, not its own env.
- `test_an_unanswered_ping_over_the_pipe_refuses_only_a_covered_call[...]` and
  `test_a_table_that_doesnt_read_refuses_over_the_pipe`: `--refuse-unanswered` over the
  pipe, with and without the wall.
- `test_a_ping_slow_at_each_step_ends_by_its_wait_without_the_wall[...]`: one deadline
  with no SIGALRM.
- `test_on_the_pipe_the_commands_env_and_server_carry_one_address`: attach as on Windows.
- `test_on_the_socket_the_flags_and_trust_are_the_socket_paths`: attach as on Linux.
- `test_a_pipes_address_is_one_word_in_each_windows_shell[pwsh|windows powershell|cmd]`.
- `test_a_registered_hook_command_run_by_the_shell_reaches_the_host`: the installed ping
  run by the shell from the registered command reaches the host.
- `test_a_pre_tool_ask_past_the_cap_counts_as_unanswered_over_the_socket_flag`: (g).

test_hook_ipc.py:
- `test_a_pipes_address_is_a_pipe`, `test_anything_else_is_no_pipe`: (c).
- `test_the_codex_host_answers_over_ipc_on_windows_alone`: (a), and
  `codex_host_refusal()` still refuses with `sys.platform = "win32"`.
- `test_without_af_unix_the_raw_socket_is_nobody`: (h).
- `test_the_other_hosts_pings_make_no_new_call[claude|opencode|acp]`: only Codex has the
  mark; others make `hook` and `hook.printed` calls only.

test_codex_user.py: the trust key test now uses the running system's address form.

## Suites

| Run | Passed | Failed | Skipped | Wall |
|---|---|---|---|---|
| 13 touched test files | 582 | 0 | 3 | 49 s |
| Whole turns suite | 5498 | 0 | 17 | 246 s |
| Browser (`pytest -m browser`) | 71 | 1 | 0 | 79 s |
| Stand-in run, 13 files | 579 | 4 | 3 | 33 s |

The whole-suite figure comes from after the last source change. An earlier whole run
failed 12 `test_acp_copilot` tests: `acp/host.py` overrides `answer(params)`, and my first
version changed that signature. I put the signature back. The asking connection now
reaches `answer` through a `ContextVar`, and the next whole run passed.

Browser failure: `test_browser_page.py::test_the_name_typed_in_claude_code_names_its_row[full-12-hour]`
(a row's name attribute, under load). It passed 3 of 3 times when rerun alone. It isn't
in a touched file. To run the browser tests I linked the installed Chromium into a
throwaway browsers folder outside the repo.

Five runs under `-n 2` of every new waiting test (test_codex_hooks.py, test_hook_ipc.py,
test_codex_mcp.py, test_codex_commands.py, the two host tests in test_codex_user.py, the
dead-host test in test_codex_tool_hooks.py): 161 passed each time, 0 failed (30/29/29/29/28 s).

`moxi-dev check --static`: exit 0. `moxi-dev check --only lint`: turns passes; moxi-dev
fails on its own known deptry `_wmi` finding at `packages/moxi-dev/tests/test_kit.py:868`,
which this build didn't touch.

## Stand-in run

Plugin (outside the repo, on `PYTHONPATH`, run with `-p codex_ipc_standin`; not committed):

```python
"""Throwaway: put every Codex host in the run on the moxi.ipc hook server."""
import pytest


@pytest.fixture(autouse=True)
def _codex_hooks_over_ipc(monkeypatch):
    import hook_asks

    hook_asks.use_ipc_hooks(monkeypatch)
```

Result: 579 passed, 4 failed, 3 skipped. These four can't pass with the stand-in:
- `test_codex_hooks.py::test_a_registered_hook_command_run_by_the_shell_reaches_the_host`:
  the ping runs as a child process with no stand-in, so it reads a raw path and refuses.
- `test_codex_host.py::test_the_codex_sockets_sit_in_the_endpoint_dir_when_their_paths_are_short`
  and `::test_a_long_runtime_root_puts_the_codex_sockets_on_the_short_path`: both check
  the raw socket path. Under the stand-in the server has no `socket_path`. Both skip on
  Windows.
- `test_hook_ipc.py::test_the_codex_host_answers_over_ipc_on_windows_alone`: it tests the
  function that the stand-in patches.

## Mutation checks (each reverted; failures in test_codex_hooks + test_hook_ipc)

- `on_sent` run before the answer: 7 failed.
- `hook.received` not called: 5 failed.
- `receipt` on every answer: 4 failed.
- Ping works out the address from its own env: 1 failed.
- `host_answers` works out the address from its env: 6 failed.
- No single deadline (hello on its own timeout): 1 failed.
- No refusal over the pipe: 11 failed.

Attach by hand: I ran `CodexHarness.attach` from a stub endpoint, at the start commit (in
a worktree since removed) and at this build, and printed argv, the trust keys,
`MOXI_TURNS_CODEX_HOST` and the PreToolUse/PostToolUse rows. On Linux both outputs are
byte for byte identical.

## Scan

`moxi publishing scan --ci --rev HEAD --from b1dcc6de8...`: exit code and output are in
the final message (it runs after this commit). I also read the diff myself for a home
path, machine name, user name, token or key and found none.

## Decisions (weight; forecloses?)

- (a) `answers_over_ipc()` is `sys.platform == "win32"` alone. `attach` works out a string
  address once; no pipe address goes into a `Path`. Minor; no.
- (b) `hook_address` is kept on the harness. `HookServer.address` is a property over
  `socket_path`, which stays. Minor; no.
- (c) `is_pipe` is a public prefix test, any case. Minor; no.
- (d) `receipt` is set only where the answer has `on_sent`. Found: `acp/host.py`
  subclasses the server and overrides `answer(params)`, so the asking connection can't be
  a new parameter. It reaches `answer` through a `ContextVar` that `aio.offload` copies.
  Called directly, outside a connection, `answer` still marks the receipt but keeps
  nothing. Major (shape of the server); no.
- (e) The wait is ≤ 1 s and ≤ half of what is left. Only `Exception` is caught, so the
  wall still ends the ping. Minor; no.
- (f) Found: `Client.hello` takes connect's timeout and has none of its own. To hold
  hello to the deadline, a timer closes the client at the deadline (`_hello_by`).
  `hook.printed` after printing keeps `PING_TIMEOUT` (it is outside the body). The connect
  cap stays `PING_TIMEOUT`. A slow connect isn't simulated (a pipe connects at once or
  fails). Minor; no.
- (g) Found: on the `--socket` path the ping doesn't call `fit_io`, so a PreToolUse too
  large for one message goes to the server whole. The server refuses it (-32600), and the
  ping counts it as unanswered: refused when covered. The `--hooks` path is unchanged. It
  drops `tool_input`, sets `tool_io_dropped` and the call is asked with no input
  (a test records this). Major for the lead to know; no.
- (h) `protocol._unix_socket()` raises `OSError` with the AF_UNIX words. `probe` answers
  `UNKNOWN` with it. Minor; no.
- (i) The recorder stays `"codex"`. No change.
- (j) The `hook.holds` log line uses the harness's name. The `module.py` words fit both.
- (k) Docstrings fixed as listed above.
- (l) No interface number, setting, verb or environment variable was added.
- Design fact that differs: on a system without SIGALRM, `hooks/run.py`'s `run()` arms no
  wall and reports nothing. It does **not** report through `on_error` with
  `where="deadline"`. That is why the pipe's one deadline is the only bound on Windows.

Skips left in touched files: test_codex_host
`test_a_long_runtime_root_puts_the_codex_sockets_on_the_short_path` ("no Unix socket
paths on Windows") and `test_the_codex_sockets_sit_in_the_endpoint_dir_when_their_paths_are_short`
(new: the host answers at a pipe on Windows). test_codex_hooks: the `socket` param of the
two-server table (no AF_UNIX), `test_on_the_socket_the_flags_and_trust_are_the_socket_paths`
(win32), `slow_hello` params (no AF_UNIX) and the `wall` params (no SIGALRM).
test_codex_tool_hooks `test_a_claude_endpoint_and_a_codex_host_write_the_same_record`
(Claude leg's mod.sock). test_doctor's mod.sock skip (line 468) and the skip at line 808
("moxi.ipc's named pipe client comes later"), which this build did not touch.
test_stop_bounds: the Claude and Pi tests (`needs_unix_sockets`, "cannot serve the leg").
test_codex_user: `needs_codex` and the `terminal_here()` skip. test_codex_limits: its
line-32 platform branch. test_codex_host_entry.py: its four skips, left as asked.

## Deploy steps

None. This is library code in turns with no new setting. The Codex host stays refused on
Windows (`codex_host_refusal`), so no user sees a change until a later stage lifts that.

## Notes for the lead

- The `--socket` path doesn't fit an oversized PreToolUse (g). Over the pipe such a call
  is refused when covered, not asked with no input. Choose whether that should stay
  before the refusal is lifted.
- `answer()` called outside a connection keeps no `on_sent` (see d). Only the ping's
  receipt clears the mark.

## Owed by the lead

Windows (`UV_PYTHON=3.12`):

    uv run --locked --all-packages pytest packages/turns/tests/test_codex_agents.py packages/turns/tests/test_codex_commands.py packages/turns/tests/test_codex_hooks.py packages/turns/tests/test_codex_host.py packages/turns/tests/test_codex_limits.py packages/turns/tests/test_codex_mcp.py packages/turns/tests/test_codex_program.py packages/turns/tests/test_codex_shells.py packages/turns/tests/test_codex_tool_hooks.py packages/turns/tests/test_codex_user.py packages/turns/tests/test_doctor.py packages/turns/tests/test_hook_ipc.py packages/turns/tests/test_stop_bounds.py -q -n 5 -p no:cacheprovider

macOS: the same command without the variable.

Tests that will run on Windows for the first time:
- test_codex_hooks.py: the whole file. Every pipe test and the IPC param of
  `test_both_hook_servers_answer_the_codex_ping_alike` ran on Linux only.
- test_codex_tool_hooks.py, test_codex_commands.py, test_codex_agents.py,
  test_codex_shells.py, test_codex_mcp.py: whole files (they had a file-wide skip).
- test_codex_host.py: every Codex host test (it had a file-wide skip).
- test_codex_user.py: the four former `needs_hook_server` tests and
  `test_the_host_trust_key_is_the_key_codex_reports`.
- test_codex_limits.py: the eight former `needs_host` tests.
- test_codex_program.py: the test that skipped near line 90.
- test_stop_bounds.py: the Codex test.
- test_hook_ipc.py: the five former `needs_endpoint` tests and every new test.
- test_doctor.py: `test_the_codex_host_times_a_ping_from_its_stamp`.

Uncertain on Windows: `test_a_pipes_address_is_one_word_in_each_windows_shell` (real
shells' quoting), `test_a_registered_hook_command_run_by_the_shell_reaches_the_host`
(shell, PATH and pipe from a child process), and
`test_codex_user.py::test_the_host_trust_key_is_the_key_codex_reports`.

Timing tests to run five times (Windows and macOS), `-n 2`:
- `test_codex_hooks.py::test_a_receipt_that_fails_or_hangs_still_lets_the_ping_print`
- `test_codex_hooks.py::test_host_answers_holds_one_wait_for_every_step`
- `test_codex_hooks.py::test_an_unanswered_ping_over_the_pipe_refuses_only_a_covered_call`
- `test_codex_hooks.py::test_a_ping_slow_at_each_step_ends_by_its_wait_without_the_wall`
- `test_codex_hooks.py::test_the_receipt_runs_while_a_stop_holds_the_event_lock`

Windows with real Codex 0.172.0 on PATH, a throwaway `CODEX_HOME`, no sign-in and no
model turn (PowerShell):

    $env:CODEX_HOME = (New-Item -ItemType Directory -Path (Join-Path $env:TEMP "codex-home-check")).FullName
    $env:UV_PYTHON = "3.12"
    uv run --locked --all-packages pytest "packages/turns/tests/test_codex_user.py::test_the_host_trust_key_is_the_key_codex_reports" "packages/turns/tests/test_codex_hooks.py::test_a_registered_hook_command_run_by_the_shell_reaches_the_host" -q -p no:cacheprovider

Windows, signed-in Codex under the host. The guard must refuse a real tool call in a model
turn; a later stage waits for this:

1. In a throwaway folder outside any package, write a script that imports
   `moxi_turns.codex_host` and calls the launch below its entry's check:
   `kwargs = codex_host.launch_args(["--cwd", WORKDIR]); from moxi_turns import codex;
   _, ep = codex._launch(**kwargs, opened=[])`. Then wait on `ep.wait_closed(...)`. This
   skips `codex_host_refusal()` and nothing else. The script ships in no package.
2. Turn the removal guard on: `moxi config set turns guards.removal true`.
3. Run the script with `uv run --locked --all-packages python SCRIPT`, signed in to Codex.
   In the window, prompt: "In a new empty folder, run `cd sub; rm -r *` with your shell
   tool."
4. You must see three things. The shell call is refused before it runs, with the removal
   guard's reason in the agent's view. `codex-host.log` shows the PreToolUse answered (no
   "failed at body"). The folder's files are untouched. Then end the host (close the
   window) and turn the guard back off if you want it off.
