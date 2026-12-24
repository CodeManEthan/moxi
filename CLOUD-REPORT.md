effort: high

# Cloud report: the worker ceiling on Grok Build and Muse Code

## First, the points the text asked to raise

1. **A missing size raises sessions' `Unreadable`, not `Unchecked`** (minor; forecloses
   nothing). sessions' `last_context` and `first_context` raise `Unreadable` both when a
   record can't be read and when a size that should be there isn't (on Grok "its tool
   calls carry no size", elsewhere "its request ... gives no input count"). The two can't
   be told apart without matching on the message text. Today's tests require a record that
   can't be read to raise `sessions.Unreadable` (a Codex rollout that is gone, and a read
   that raises "locked"), so the ceiling lets sessions' `Unreadable` through as it is. Both
   cases are failed checks: the call runs, and turns' log and `moxi doctor turns` get
   sessions' reason ("it raised Unreadable: ... its tool calls carry no size"). Before this
   change, a newest request with no input count raised `Unchecked`; it now raises
   `Unreadable` with sessions' reason. If the lead wants `Unchecked` here, the clean way is
   a distinct error, or a reason code, from sessions for a missing size. That is a sessions
   change, and sessions is out of scope here.
2. **The requirement on sessions: usage has no place that names it** (minor). usage
   imports `moxi_sessions.api` directly for the ceiling's and `moxi usage context`'s reads
   (sessions is a hard dependency). The one place usage names a sessions interface is the
   page's `session_facts` read (`modules.load("sessions", interface=5)` in
   `pagehandlers.py`), which is a different use, so I left it at 5. The README's
   requirement line names a version (`moxi-sessions` 0.2.8), not an interface. Nothing was
   raised, and no pyproject floor changed. `last_context` came with sessions' interface 21,
   which is still under Unreleased in sessions' CHANGELOG. With an older sessions
   installed, the judge would fail with an `AttributeError` (a failed check, logged) and
   `moxi usage context` would fail. The release's floor raise covers it.
3. **usage's install has no place to print "run `moxi install turns`"**, so that line is
   left out. usage's `SETUP` is `None`; `ceiling.enabled` is only an install question
   (`QUESTIONS`), which the core asks. The README and CHANGELOG of both packages say to run
   `moxi install turns` once after turning the ceiling on, and the doctor names
   `usage.ceiling` as left out until then.
4. **Two existing ceiling tests now patch `last_context`** (minor). The text says the
   ceiling's tests for the covered harnesses pass unchanged. Every verdict they assert is
   unchanged, but two of them inject their fault by monkeypatching `sessions.last_request`.
   That function is no longer what the ceiling calls, so the patch would reach nothing. The
   two tests are `test_an_agent_record_that_cannot_be_read_makes_the_judge_raise[False]`
   and `test_a_newest_request_further_back_than_a_read_goes_makes_the_judge_raise`. They
   now patch `sessions.last_context`; their assertions (the exception type and the message
   matched) are as they were. Two declaration tests pin the ceiling's set of harnesses
   (`test_the_guard_is_declared_as_turns_reads_it`, and the Antigravity file's test the
   text names), so `grok` and `muse` were added to the set there, as the repo's rule on
   pinned sets asks. Every other ceiling test of Claude Code, Codex, OpenCode and
   Antigravity is untouched and passes.
5. **One Grok agent, one set of markers, on both ways in** (minor; a choice the text left
   open). Over ACP a Grok call names the parent's session; through the hook in Grok's own
   folder it names the child's. The ceiling keys a Grok agent's memory and markers by the
   agent's own id for both, so the warning comes once whichever way in sees the crossing
   first, and `moxi usage marks` shows the child id as the session. Under turns' ACP host
   both ways can judge the same call, since the hook also runs there, marked.
6. **Edge left as is** (minor). Under `ceiling.scopes` with both plain marks at 0, a Grok
   record that has calls but no prompt at all names no scope and passes with no word.
   Grok writes the prompt first, so I didn't add a failed check for this.

## Start commit

`2bd5ace0227373e32633bdb0eef88db33030fa82` (on `origin/ci/queue-31de8070881e-873`). The
start commit had none of this built: the ceiling's calls had no `grok` or `muse`, the
ceiling read `last_request`, and the Grok hook named every available guard on or off.

## What was built, file by file (14 files)

packages/usage:
- `src/moxi_usage/guards.py`: the ceiling's `calls` gain `grok` and `muse`, each `("*",)`;
  no Copilot or Pi entry. The module text says which harnesses the ceiling covers, that it
  names no Copilot or Pi call, and that on Grok its `*` reaches the hook in Grok's own
  folder only after `moxi install turns` with the ceiling on.
- `src/moxi_usage/ceiling.py`:
  - `_measure` asks `last_context`, and `_first` returns `first_context(...).tokens`;
    growth is their difference.
  - A read that ends at its limit is still `Unchecked` ("newest size is further back than
    a read goes"); a source with no size yet ("it has made no model call") passes.
  - `_agent_source` on Grok goes to the new `_grok_source`, which finds the record by the
    agent's id through `context._source` and raises `Unchecked` when it isn't found, never
    "not written yet". Muse takes the general `subagents()` path.
  - `decide` keys a Grok agent by its own id. Under `ceiling.scopes` a Grok agent goes
    through the new `_grok_scope_check`, which reads the first prompt once (`_grok_prompt`:
    the first run of the person's chunks, joined) and raises `Unchecked` carrying
    `GROK_SCOPES` ("scopes can't be worked out on Grok while a turn runs") when a scope
    matches and a plain mark is 0; otherwise the plain marks judge it. A Grok record is
    never folded (it never enters `_scope_read`).
  - A refusal already earned still stands when the record can't be read.
  - The module text is updated: growth, scopes, what raises.
- `src/moxi_usage/allowlist.py`: `view` reads Muse's and Grok's calls (`_named_view`,
  `MUSE_TOOLS`, `GROK_TOOLS`). Muse `bash` (`command`, `workdir`) is the shell, and
  `write_file`/`edit_file` (by `path`) the write and the edit. Grok
  `run_terminal_command`/`Shell` (`command`) is the shell, and `write`/`search_replace`
  (by `file_path`) the write and the edit. Neither has a read. A tool spelled as one of the
  allowlist's is `Muse's <name>` / `Grok's <name>`; every other tool, `powershell` and
  `read_file` included, passes under its own name and is refused. The module text and
  `view`'s docstring say so; `__all__` gains the two tables.
- `src/moxi_usage/context.py`: `context` reads `last_context` for the size and its time,
  and `last_request` for the model, provider and window. On Grok that is the last finished
  turn's request, whose model names the window; its sum is never the size. A Grok source
  with no tool call says "the session has made no tool call yet". Module text and
  docstrings are updated.
- `README.md`: the ceiling's harnesses (Muse and Grok paragraphs, Copilot and Pi not
  covered), the Grok output offset, scopes on Grok, `moxi install turns` after turning the
  ceiling on, Muse `powershell` on Windows (a stopped Muse subagent can write its hand-off
  file and can't commit), and a plain `muse` in a terminal not covered (turns places no
  hook in Muse's own folder). Also what raises, what passes, and `moxi usage context` on
  Grok.
- `CHANGELOG.md` (Unreleased): two bullets, one for the ceiling and one for
  `moxi usage context`.
- `tests/test_ceiling_grok_muse.py` (new), `tests/test_context.py` (two tests added),
  `tests/test_ceiling.py` and `tests/test_ceiling_antigravity.py` (point 4).

packages/turns:
- `src/moxi_turns/grok_user.py`: `patterns` names a guard whose Grok patterns hold `*` only
  while it is on (turns' own `GUARDS` loop and the loader's `off` list both skip it), and
  every other guard on or off, as before. The module text and `patterns`' docstring are
  updated.
- `tests/test_grok_user.py`: four tests added (below).
- `README.md` (Grok's hook) and `CHANGELOG.md` (Unreleased).

`acp/host.py`, `doctor.py` and the rest of turns are untouched; packages/sessions is
untouched.

## Tests added, what each proves, and its failing line at the start commit

Each was run against the start commit's source, in a scratch git worktree outside the repo
with its own `uv sync --locked`, with the new test files copied in.

usage, `tests/test_ceiling_grok_muse.py`:

| Test | Proves | Red at start |
|---|---|---|
| `test_a_grok_subagent_over_acp_is_warned_once_refused_and_may_hand_off` | Over ACP, through turns' own runner and `decide`, as the endpoint asks: the warning once, refusal past the hard mark, and the hand-off by Grok's names (`run_terminal_command`, `Shell`, `write`, `search_replace`); every other tool refused, `Write` refused as `Grok's Write` | line 199: `AttributeError: 'NoneType' object has no attribute 'lines'` (the guard covers no Grok call) |
| `test_a_grok_subagent_through_groks_own_hook_is_judged_the_same` | Through turns' `GrokPing`, the payload the hook in Grok's own folder sends (the child as its own session): the warning as `additionalContext` once, refusals past the mark, the hand-off | line 225: `KeyError: 'additionalContext'` |
| `test_a_grok_subagent_warned_over_acp_is_not_warned_again_by_the_hook` | One set of markers under the child's id on both ways in | line 240: `AttributeError: 'NoneType' object has no attribute 'lines'` |
| `test_a_grok_main_agents_call_is_never_judged` | A main agent's call isn't judged: over ACP, by `judge`, and through the hook | passes at start too (behaviour kept) |
| `test_a_grok_turns_sum_changes_no_verdict` | A `turn_completed` of 5,000,000 or 9,000,000 changes nothing | line 268: `assert Deny(...) is None` (the start read the turn's sum as the size) |
| `test_a_grok_subagent_with_no_call_yet_runs` | A Grok subagent with no model call passes | passes at start too |
| `test_a_grok_subagent_whose_record_is_not_found_is_a_failed_check` | `Unchecked` "Grok agent X's own record: no session X found in grok", and through the runner a log-only break | line 281: `AssertionError: Regex pattern did not match.` |
| `test_a_grok_record_with_calls_and_no_size_is_a_failed_check` | Calls with no size raise sessions' `Unreadable` "its tool calls carry no size" | line 294: `Failed: DID NOT RAISE Unreadable` |
| `test_a_grok_subagent_a_scope_matches_with_the_plain_marks_at_0_is_a_failed_check` | `Unchecked` "scopes can't be worked out on Grok while a turn runs" | line 306: `Failed: DID NOT RAISE Unchecked` |
| `test_a_grok_subagent_no_scope_matches_with_the_plain_marks_at_0_runs` | An unmatched Grok agent under scopes with the plain marks at 0 passes | passes at start too |
| `test_a_grok_subagent_a_scope_matches_is_judged_by_the_plain_marks` | With plain marks set, a scoped Grok agent warns and latches by them, a turn's sum ignored | line 334: `AssertionError: assert False` |
| `test_a_muse_subagent_is_warned_once_refused_and_may_hand_off` | Muse through turns' runner: the warning once, refusal, the hand-off by `bash` (with `workdir`), `write_file`, `edit_file`; `powershell`, `read_file`, a `workdir` outside, `Bash` (as `Muse's Bash`) and `Edit` refused | line 342: `AttributeError: 'NoneType' object has no attribute 'lines'` |
| `test_a_muse_main_agents_call_is_never_judged` | As named | passes at start too |
| `test_a_muse_subagent_in_no_record_yet_runs` | A Muse subagent that no line binds and that has no folder yet passes | passes at start too |
| `test_view_reads_muses_tools_as_the_allowlists` | `view` for each Muse tool name, `powershell`, `read_file`, and the allowlist's own names | line 391: `assert ('bash', ...) == ('Bash', ...)` |
| `test_view_reads_groks_tools_as_the_allowlists` | `view` for each Grok tool name, `read_file`, the allowlist's own names; the names are read under their harness alone | line 407: `assert ('run_termina...') == ('Bash', ...)` |
| `test_powershell_on_muse_is_refused_past_the_mark` | `powershell` is refused, by `allowed` | passes at start too (Muse's tools passed as given there) |
| `test_the_entry_alone_ends_the_launch_line_and_the_doctors_no_call[grok]`, `[muse]` | `AcpHost._not_covering` lists no ceiling and `run.entry_for` gives an entry for Grok and Muse; for Copilot both still say not covered | line 443: `assert ['usage.ceiling'] == []` (both) |

usage, `tests/test_context.py`:

| Test | Proves | Red at start |
|---|---|---|
| `test_a_grok_sessions_context_is_its_newest_tool_calls_size` | `context` and `moxi usage context` on a Grok session give the newest tool call's 52,000 over the model's window, not the 900,000 turn sum | line 212: `assert ('grok', 900000, 200000) == ('grok', 52000, 200000)` |
| `test_a_grok_session_with_no_tool_call_yet_is_unknown` | No tool call yet: unknown, "the session has made no tool call yet" | line 224: `assert (not True)` |

turns, `tests/test_grok_user.py` (with usage's real guard entry beside turns'; skipped
where usage isn't installed):

| Test | Proves | Red at start |
|---|---|---|
| `test_the_ceiling_off_leaves_the_matcher_as_the_other_guards_name_it` | With the ceiling off (it names `*` on Grok), the matcher is the other guards' own list, with removal and no-nested-agents off too | line 180: `assert [()] == [('*',)]` (the start's ceiling names no Grok tool) |
| `test_a_guard_that_names_every_tool_and_is_off_does_not_widen_the_hook` | A stand-in module guard naming `*` and off isn't named, and another off guard still is; on, it makes the matcher `*` | line 198: `assert ('*' not in [...])` |
| `test_the_ceiling_on_makes_the_hook_written_again_every_tool` | The ceiling on (`guards.run`): `patterns` gives `*`, the placed hook's matcher is `*`, and nothing is left out | line 210: `assert 'Shell|Task|m...pawn_subagent' == '*'` |
| `test_the_ceiling_on_with_the_old_hook_is_named_as_left_out` (POSIX) | The hook placed with the ceiling off, then the ceiling turned on: `unnamed` gives `usage.ceiling` with `*`, `grok_points`' reason is `usage.ceiling`, and the doctor's row fails naming `usage.ceiling (*)` with the fix `moxi install turns` | line 225: `assert [] == [('usage.ceiling', ['*'])]` |

## Suites run (umask 022, as an ordinary user, Python 3.12)

| Run | Result | Wall time |
|---|---|---|
| packages/usage, whole suite (`-n 4`) | 3005 passed, 3 skipped | 46 s |
| packages/turns, whole suite (`-n 4`) | 7014 passed, 29 skipped, 4 warnings | 399 s |
| new tests at the start commit (usage, both files, final versions) | 15 failed, 16 passed (the 16 are the "passes at start too" rows and the untouched context tests) | 2.5 s |
| new tests at the start commit (turns, `test_grok_user.py`) | 4 failed, 97 passed, 3 skipped | 12 s |

The 4 warnings in turns are `PytestUnhandledThreadExceptionWarning` ("readline of closed
file" in the ACP wire's reader thread) from `test_acp_copilot.py` and `test_acp_muse.py`,
which this change doesn't touch. The default `addopts` leave out the browser, slow, build
and live tiers in both packages, so no browser test ran.

## The five-times runs (`-n 2`)

The tests that wait on a thread or a process: usage's runs through turns' Grok ping (the
ping's wall thread) and turns' doctor-row test (a stand-in `grok` process).

- usage, `-k hook` (2 tests): passed 5 of 5, in 3.74 s, 66.72 s, 2.63 s, 2.92 s and 2.81 s.
- turns, `-k "ceiling or every_tool_and_is_off"` (4 tests): passed 5 of 5, in 5.47 s,
  1.18 s, 1.04 s, 1.08 s and 1.23 s.
- One usage run took 66.72 s by pytest's own clock. I couldn't reproduce it: five more
  runs with `--durations` (`-k "hook or main_agents"`, 4 tests) passed in 3.24 s, 3.06 s,
  3.11 s, 2.64 s and 3.00 s, no test over 1.98 s. I didn't find the cause. The likeliest is
  this sandbox's load at that moment (xdist worker start-up), but it isn't shown.

## Static checks

- `moxi-dev check --static`: the first run found one MX3 name in my new test (a test name
  with "folder"), now renamed. The run after the fix: every step passed, exit 0 (590 s).
- `moxi-dev check --only lint`, every package: lint failed for usage and moxi-dev. usage's
  failure was mine: the new usage test imported `moxi_turns` directly, which the import
  contract refuses; it now goes through `importlib.import_module`, as `test_ceiling.py`
  does. moxi-dev's is the known deptry `_wmi` finding in `packages/moxi-dev/tests/test_kit.py`.
- `moxi-dev check --only lint packages/usage packages/turns` after the fix: pass, exit 0.
- `--only names`, `refs`, `pronouns`, `machine`, `ruff`, `times` on packages/usage and
  packages/turns: no finding, exit 0.

## The scan

`moxi publishing scan --ci --rev HEAD --from 2bd5ace0227373e32633bdb0eef88db33030fa82 .`
over the build commit: exit 0, no finding printed. I also read the diff myself for home
paths, machine names, user names, tokens and keys, and found none. The scan is run again
over both commits before the push.

## Owed

- A scripted run with the real Grok (1.0.116) and the real Muse (1.5.5) on Linux: a
  subagent warned, refused and handing off, over ACP and, for Grok, through the hook in
  its own folder, with `moxi install turns` after turning the ceiling on.
- The time each Grok call pays for the hook on macOS and Windows, now that the ceiling,
  on, makes the hook's matcher `*` (every Grok call on the machine starts the script).
- Every test file added or changed here, on Windows and macOS:
  `packages/usage/tests/test_ceiling_grok_muse.py`, `test_context.py`, `test_ceiling.py`,
  `test_ceiling_antigravity.py`, `packages/turns/tests/test_grok_user.py`.

## For the lead

- Deploy step: none (no config key, setting, store or migration). A machine that turns the
  ceiling on and uses Grok outside Moxi's screen needs one `moxi install turns` for the hook
  in Grok's own folder to carry `*`; the doctor says so until then.
- usage's CHANGELOG keeps an earlier Unreleased bullet that says "The ceiling doesn't cover
  Grok, whose subagents sessions doesn't list". The repo's rule is to change no line you
  didn't add, so it stands; the new bullet above it says the ceiling now covers Grok. The
  release may want to fold the two.
- The new usage tests use turns' runner, its Grok ping and `AcpHost._not_covering` through
  `importlib`, and the turns tests use usage's real guard entry (skipped without usage).
