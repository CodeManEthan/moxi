effort: high

# Report: run limit without a stamp, finding kinds from the queue, Pi held names

Start commit: `2bd5ace0227373e32633bdb0eef88db33030fa82` (checked out as given; `git log -1`
is the merge "Merge branch 'git-call-loadout-sessions'").
Build commit: `eca3ea021b0f72ddf31e655b2cf9169a8f258690`, one commit, 13 files.

Nothing of the three fixes was already in the start commit. No interface number,
dependency or version changed. Nothing was left out.

## What was built, file by file

### Fix 1: the run-limit guard and the doctor (packages/turns)

- `src/moxi_turns/run_limit.py`: `_has_stamp(call)` reads whether `MOXI_TURNS_RUN_LIMIT`
  is in the call's environment at all. `judge` and `admit` return None at once when it
  isn't: nothing counted, nothing marked, no warning. A variable that is set but empty,
  blank or broken still gets `Deny(BAD_STAMP)` and marks the session, as before. The module
  docstring and both function docstrings say the new rule. `stamped`, `stand_in_judge` and
  `NO_GUARD` are unchanged.
- `src/moxi_turns/doctor.py`: `_launch_only(found)` picks out turns' own guards that have a
  `sessions` function and no switch. For those the `off` row has no fix, and its detail is
  the guard's doc plus "; a launch turns it on, in each session it stamps". Every other
  guard keeps its line and its fix. The module docstring says so.
- `README.md`: the run-limit guard's paragraph gives the no-stamp rule, the stamp that
  doesn't read, and the doctor offering no command.
- `CHANGELOG.md`: one bullet under Unreleased.

Rows, checked against every guard with a `sessions` function in this tree:

| guard | switch | row now |
|---|---|---|
| `turns.run-limit` | none | **changed**: no fix; "a launch turns it on" |
| `turns.tool-list` | none | **changed**: no fix; "a launch turns it on" |
| `usage.<stop>` (`moxi_usage.stop:on_for`) | none | unchanged (other module): `--add` fix kept |
| `launcher` wake (`moxi_launcher.wake:on_for`) | none | unchanged (other module) |
| `launcher` queue-foreground (`moxi_launcher.queue_foreground:on_for`) | none | unchanged (other module) |
| `memory` snapshot guard (`moxi_memory.snapshot_guard:in_seat`) | none | unchanged (other module) |
| `cloud` guard (`moxi_cloud.guards:setup_on`) | has one | unchanged: switch fix |

### Fix 2: a finding streamed through `flush` arrives as a finding (packages/comms)

- `src/moxi_comms/adapters/harness.py`: `HarnessAdapter.flush` passes
  `report_kind=report_kind_of(batch[0])` beside `report=` when the port's `deliver` takes
  `report_kind` (`takes_report_kind`). A port whose `deliver` takes only `report` gets the
  call it got before, and ordinary mail still goes with neither keyword.
  `HarnessAdapter.deliver` (the port hook) takes `report_kind=None`, and its docstring says
  what it is. `HostedAdapter.deliver` already took it and forwards only `finding` through
  `_hand_args`, so a report goes to turns with no kind, as before.
- turns: nothing changed. A missing kind still reads as `report` there.
- The terminal session's adapter (`TerminalAdapter`) has no `deliver` of its own. It runs no
  queue and no `flush`: it puts messages in one at a time through `put_in`. So it has no
  per-adapter test (see the test file's note).
- `CHANGELOG.md`: one bullet.

### Fix 3: `moxi comms pi --name NAME` under a taken name (packages/comms)

- `src/moxi_comms/adapters/pi_wrapper.py`: `_adapter_process` builds the `PiAdapter` with
  `wait_when_held=False`. It is the only place a `PiAdapter` is built: the forked adapter
  calls it, and so does `adapter_main` on Windows. Exit code and words come from the shared
  `hosted_wrapper.launch`: `moxi-comms-pi: <name> was not launched: <name> is already bound
  (adapter ...) (its log: ...)`, exit 3. The docstring says so.
- `docs/adapters.md`: "A launch binds before its harness starts" names Pi with Claude, Codex
  and OpenCode, says what a held name does, and adds Pi's wait line.
- `README.md`: after the Claude wrapper's held-name sentence, one sentence names the Codex,
  OpenCode, ACP, terminal and Pi wrappers.
- `CHANGELOG.md`: one bullet.

## Tests added or changed, and what each proves

The red runs were made against the start commit's own source, in a scratch worktree
outside the repo (`git worktree add --detach <scratch> 2bd5ace…`), with the new test
files copied in. The worktree is removed.

`packages/turns/tests/test_run_limit_unstamped.py` (new):
- `test_a_session_with_no_stamp_passes_every_call_and_leaves_no_trace`: unset variable,
  five judge+admit rounds all None; no count, no warning entry, no mark. **Red at start**:
  `assert verdicts(unstamped, times=5) == [None] * 5` (got `Deny(BAD_STAMP)`).
- `test_a_call_with_no_turn_start_passes_in_a_session_with_no_stamp`: empty env and no turn
  start: both None, no mark. **Red at start**: `assert rl.judge(no_turn) is None and
  rl.admit(no_turn) is None`.
- `test_a_stamp_that_is_there_and_does_not_read_refuses_and_marks[judge|admit × empty,
  blank, whitespace, not json, no bounds, zero bounds, negative]`: each refuses with
  `BAD_STAMP` and marks the session. Green at start too: it holds the behaviour that stays.
- `test_a_valid_stamp_counts_warns_and_refuses_at_its_bound[judge|admit]`: a valid stamp
  still counts, warns and refuses at its bound. Green at start (behaviour that stays).
- `test_the_guard_on_the_list_lets_a_read_and_a_shell_command_through_unstamped[claude|grok|pi]`:
  a `GuardRunner` whose table holds the shipped guard, put on by `guards.run`, in an
  unstamped session. A read and a shell command each pass three times, with no stand-in,
  no count and no mark. **Red at start**:
  `assert answer.deny is None and answer.lines == (), (harness, tool)`.
- `test_a_stamped_session_keeps_its_limit_on_each_harness_with_the_guard[claude|grok|pi]`:
  a stamped session on each harness the guard covers is refused at its bound, and is marked
  where turns marks. Green at start (behaviour that stays).
- `test_an_empty_stamp_with_the_guard_on_the_list_refuses_on_each_harness[claude|grok|pi]`:
  a set-but-empty variable with the guard listed is refused `BAD_STAMP`. Green at start.

`packages/turns/tests/test_doctor.py` (two tests added):
- `test_the_guards_a_launch_turns_on_read_off_with_no_command_to_turn_them_on`: the real
  shipped rows for `turns.run-limit` and `turns.tool-list` are `off` with no fix and the
  new detail, no `guard turns.*` row has an `--add` fix, and `turns.removal` (a guard with a
  switch) keeps `moxi config set turns guards.removal true`. **Red at start**:
  `assert row.state == "off" and row.fix is None` (fix was
  `moxi config set turns guards.run --add turns.run-limit`).
- `test_another_modules_guard_by_its_sessions_function_keeps_its_line_and_fix`: another
  module's `sessions`-only guard keeps its line and `--add` fix. Green at start (it pins
  the line that stays).

`packages/comms/tests/test_finding_kinds.py` (new):
- `test_streamed_findings_reach_the_session_as_findings_and_the_report_ends_the_call[acp|codex|opencode|pi]`:
  each hosted adapter, built with a fake turns session that reads a missing kind as
  `report` and ends the call there. Payloads go in through `_on_push("deliver")` (the
  queue), out through the real `flush`, one at a time with each turn ended between them:
  finding, second finding, report. The session sees `finding, finding, report`, and the
  call ends once, with the report, all by `deliver`, none by steer. **Red at start**:
  `assert session.kinds == ["finding", "finding", "report"]` (got three reports).
- `test_queued_findings_go_as_one_finding_before_the_report[...]`: both findings queued
  before the flush go as one finding hand-in; the call ends only at the report. **Red at
  start**: `assert session.kinds == ["finding"] and session.ended == []`.
- `test_a_port_that_takes_no_report_kind_still_gets_the_granted_send`: a port whose
  `deliver` takes only `report` still gets the finding's invocation. Green at start (it
  pins what stays).
- `test_the_base_flush_passes_the_kind_beside_the_invocation`: a port that takes
  `report_kind` gets `finding` and then `report`. **Red at start**:
  `assert port.got == [(INVOCATION, "finding"), (INVOCATION, "report")]`.
- `test_ordinary_mail_goes_with_neither_keyword`: ordinary mail reaches a port that takes
  both keywords with neither set, and reaches a port with no keywords. Green at start.
- `test_the_base_deliver_names_both_keywords`: the hook's signature and docstring. **Red at
  start**: `KeyError: 'report_kind'` at
  `assert params["report"].default is None and params["report_kind"].default is None`.

`packages/comms/tests/test_wrapper_held_names.py` (new; skipped on Windows by `LAUNCHES`):
- `test_the_table_names_every_launch_wrapper_comms_installs`: comms' installed
  `moxi-comms-*` console scripts, apart from the daemon, the shim and provision, are
  exactly the test's table, each with its module and function. A new wrapper that isn't
  added to the table fails here.
- `test_a_name_a_live_session_holds_starts_no_harness[acp|claude|codex|opencode|pi|terminal]`:
  a live session holds the name (the rig's shim). Each wrapper's own entry point runs to
  its end in a child process, with a stand-in script as the harness or host. Each exits 3
  with `heldname was not launched: heldname is already bound`. The stand-in never starts.
  The holder keeps the binding. On Linux the child is the subreaper of what it starts, so
  the forked adapter comes back to it: it reports `left 0`, meaning nothing of the launch
  is still running. **Red at start for pi**:
  `assert proc.returncode == moxi_exit.REFUSED, proc.stderr` (Pi exited 0: it started).
  The other five were green at start.
- `test_a_free_name_binds_and_starts_the_harness[moxi-comms-pi]`: a free name binds, the
  stand-in `pi` starts, and the name is let go when it ends. Green at start too.

**Owed on Windows and macOS:** all four test files above (`test_run_limit_unstamped.py`,
`test_doctor.py`, `test_finding_kinds.py`, `test_wrapper_held_names.py`). On Windows,
`test_wrapper_held_names.py`'s launch tests are skipped by `LAUNCHES`, since the wrappers
fork. On macOS the subreaper check prints `left -`, so it is not made there.

## Suites run (as an ordinary user, umask 022, UV_PYTHON=3.12, sandbox here)

| run | result | wall |
|---|---|---|
| packages/turns, whole suite, `-n 4` | 7039 passed, 29 skipped, 0 failed (4 warnings) | 401 s |
| packages/comms, whole suite, `-n 4` | 7407 passed, 54 skipped, 0 failed | 622 s |
| new tests at the start commit (scratch worktree) | turns: 6 failed / 68 passed; comms: 11 failed / 9 passed, the red ones listed above | ~8 s each |

The browser, slow, build and live tiers are not in a plain run, so no browser was needed.
`test_finding_kinds.py` changed after the comms suite had collected it: its test-only
record of steers replaced a fake's attribute that the renames check reads as an old name.
The changed file then ran ten more times, below, all green.

Five runs under `-n 2` of the tests that wait on processes, sockets or threads
(`test_wrapper_held_names.py` + `test_finding_kinds.py` together, and
`test_run_limit_unstamped.py`):

| run | comms (20 tests) | turns (27 tests) |
|---|---|---|
| 1 | 20 passed, 6.8 s | 27 passed, 31.3 s |
| 2 | 20 passed, 23.2 s | 27 passed, 1.0 s |
| 3 | 20 passed, 6.8 s | 27 passed, 1.0 s |
| 4 | 20 passed, 7.7 s | 27 passed, 1.1 s |
| 5 | 20 passed, 7.8 s | 27 passed, 1.1 s |

Two runs were slower (turns run 1, comms run 2), with no failure. They read as start-up
cost in this sandbox, not as waits in the tests: no test here waits longer than its own
bounded wait.

Static checks, from the repo root:
- `uv run --locked moxi-dev check --static`: exit 0. tags, refs, names, ruff, renames,
  release, pronouns, machine, times and reads all pass. An earlier run failed `renames` on
  `test_finding_kinds.py:131` (`session.delivered`, a fake's attribute); that is fixed, and
  the second run passed.
- `uv run --locked moxi-dev check --only lint`: every package passes except the known
  `_wmi` DEP001 in `packages/moxi-dev/tests/test_kit.py:960`. That one is this sandbox's,
  and not in a file of mine.

## Failures and their causes

No suite failure. The only lint failure is the known `_wmi` one above.

## Can a session launched with a limit lose the variable on its way to the judge?

Who sets it: only the launcher, in `compose/claude.py` and `compose/pi.py`
(`run_limit.stamps`). The stamp is always `run_limit_stamp`'s non-empty JSON. The launcher
refuses a run limit on every other harness (`run_limit.unreachable`). I checked this here:
`grok` and `muse` get "turns does not reach … sessions", and `codex` and `opencode` get
"turns' run-limit guard does not judge … calls yet". The same check refuses a headless
Claude launch whose endpoint runs the guards only.

Each way a call's environment reaches `judge`/`admit`:

1. **Claude Code, in a terminal.** The launcher's env goes to the `claude` process. Its
   plugin runner (`register.ts`) spawns the endpoint with `$.process.spawn({argv})`, which
   passes no env of its own, so the endpoint inherits Claude Code's. The endpoint keeps
   `dict(os.environ)` (`endpoint.py`). `/ask/guard` builds the call with `env=ep.env`
   (`claude_endpoint.guard_ask`). The stamp is there, and the limit holds.
2. **Claude Code, headless, under turns' Claude host.** The host keeps `os.environ`. Each
   run gets `{**self.env, CLAUDE_HOST_ENV: pid}` (`claude_host.py`). The run's endpoint
   inherits that. The stamp is there.
3. **Claude Code's guards-only check (`moxi-turns-ping --harness claude`, the cloud
   path).** The hook process inherits Claude Code's env. `_run_claude` takes it as the
   session's. `claude_cloud.judge_env` drops only location variables (`LOCATION_ENV`, and
   `MOXI_*` names that end in a locator suffix); `MOXI_TURNS_RUN_LIMIT` is not one of them.
   The stamp is there.
4. **Claude Code fork agents.** `GuardRunner.ask` replaces the env only to swap the fork's
   tool list and drop `MOXI_TURNS_REFUSE`. The run limit stays.
5. **Pi.** The launcher's env goes to the `pi` process. turns' Pi extension spawns the
   endpoint with Node's `spawn(argv, {stdio, windowsHide})` and no `env` option, so it
   inherits `process.env`. `pi_endpoint` builds the call with `env=ep.env`. Calls made by
   `codemode` scripts go through the same endpoint. The stamp is there.
6. **Grok** (the hook ping and turns' ACP host). The ping drops an inherited
   `MOXI_TURNS_RUN_LIMIT` on purpose (`guards_ping.grok_dropped`): a Grok started from a
   stamped shell is not that session. The launcher never stamps a Grok launch. So no
   session launched with a limit runs here.
7. **Codex, OpenCode and the other ACP harnesses.** The guard covers no call there, and
   the launcher refuses the limit.

Answer: no path in this repository loses the stamp between a limited launch and the
judge, so no path needed to keep refusing.

Two edges the lead should know about. Neither is a path inside one launch:
- Every Claude path rests on Claude Code's `$.process.spawn` passing the session's
  environment to the endpoint. The repo doesn't own that, and the report duty and the
  tool-list stamps rest on it too. Suppose it ever dropped the environment. With the guard
  off `guards.run`, the runner's own stand-in (it reads the stamp through `$.env.get`)
  would still refuse every call. With the guard on `guards.run`, the endpoint would now let
  calls through, where it used to refuse `BAD_STAMP`.
- Someone who resumes a limited session by hand, outside the launcher, has no stamp, so
  that session runs with no limit. That was already so with the guard off the list. Only
  the case with the guard on the list changes: it used to refuse every call.

## Decisions the text left open

- **Which guards are "launch-only" in the doctor** (minor; forecloses nothing): turns'
  own guards (`found.module == "turns"`) with a `sessions` function and no switch. Today
  that is exactly `turns.run-limit` and `turns.tool-list`. Other modules' `sessions`-only
  guards keep their `--add` fix, as the text asked.
- **What `flush` passes** (minor): the kind is passed whenever the port's `deliver` takes
  `report_kind`, both `finding` and `report`. `HostedAdapter` then forwards only `finding`
  to turns (`_hand_args`), so the session's call is the same as before for a report.
- **"Both places that make a `PiAdapter`"** (minor): there is one construction,
  `_adapter_process`. The forked adapter and `adapter_main` on Windows both call it, so one
  keyword covers both.
- **`stamped()` is unchanged** (minor): a set-but-blank variable still doesn't turn the
  guard on by its `sessions` function, and still gets no stand-in. It is refused
  (`BAD_STAMP`) only when the guard is on `guards.run`. Changing that would change who
  gets the stand-in, which the text said stays as it is.
- **The all-wrappers test includes `moxi-comms-claude` and `moxi-comms-terminal`** besides
  Codex, OpenCode, ACP and Pi, since they are launch wrappers too. Both already refused a
  held name.

## Deploy steps

None: no config, setting or store migration.

## Before the local checks

- New test files: `packages/turns/tests/test_run_limit_unstamped.py`,
  `packages/comms/tests/test_finding_kinds.py` and
  `packages/comms/tests/test_wrapper_held_names.py`. `packages/turns/tests/test_doctor.py`
  is changed. None of them needs a fixture outside its own file (it uses the existing
  conftest fixtures `rig`, `turns_env`, `registry` and `guard_group`). `comms/tests/conftest.py`
  is untouched.
- Files the text reserved for other changes are untouched: turns' endpoint, client, page
  reader and `acp/`, and comms' `adapters/acp.py`, `adapters/codex_wrapper.py`,
  `adapters/pi_adapter.py` and `tests/conftest.py`.
- The held-name test reads comms' installed console scripts through `importlib.metadata`.
  A wrapper added to `pyproject.toml` needs a row in its `WRAPPERS` table, or that test
  fails, on purpose.

## The scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from
2bd5ace0227373e32633bdb0eef88db33030fa82 .` was run after both commits. It exited **0** and
printed nothing past uv's own build lines: no hit. It ran again after this section was
added to the report commit, also exit 0. I also read `git diff 2bd5ace..HEAD` and both
commit messages myself. They hold no home path, machine name, user name, token, key or
session link.
