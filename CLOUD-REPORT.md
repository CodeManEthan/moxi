effort: high

# Cloud report: OpenCode guards across tool names and on OpenCode 2

Start commit: `521877ea56c48fec7ef0985555e4f3dfd814d24e` (taken as given, not a tip).
Branch: `claude/cloud-acp-b37-opencode-2-guards`. Build commit: the first commit after the
start commit; this report is the second.

## What the start commit already had

- The shipped guards (removal, kill, no-nested-agents) already named both `bash`/`shell`
  and `task`/`subagent` on OpenCode; they are unchanged.
- The plugin's mark was read once, right after `initialize`, and a missing mark refused the
  launch. A subagent's request was never answered by policy.
- `shell` and `subagent` were dropped from the unguarded list unless `agent list` reported
  them (`OTHER_NAMES`); a guard naming only `shell` needed no plugin and forced nothing.

Everything below is new in the build commit.

## The probe (owed)

The probe could not run here. `npm view opencode-ai@2.4.5 version` gave:

```
npm error code E404
npm error 404 No match found for version 2.4.5
npm error 404  'opencode-ai@2.4.5' is not in this registry.
```

The registry's dist-tags are `latest: 1.19.6`, `next: 0.0.0-next-202606270058`,
`beta: 0.0.0-beta-202608110357`, `dev: 0.0.0-dev-202611170722`; no 2.x version is
published there. So each point of the probe is owed, and the build follows the design's
text and the fakes:

1. When the plugin writes its mark on 2.x: owed. Built as: looked for after
   `initialize`; on 2.x the session is opened and the host looks until the start's
   deadline.
2. The tools' names, kinds and inputs in a permission request: owed. Built from the
   design's text (`shell`, `subagent`) and the frames already in the tests.
3. The permission name each asks under: owed. **Assumed `shell` for the shell tool on
   2.x** (`V2_PERMISSIONS = {"bash": "shell"}`), every other permission unchanged.
4. What `opencode agent list` prints on 2.x: owed. Assumed the same shape as 1.x.
5. Whether a forced ask reaches a subagent: owed. Built as the design says it does on 2.4.5.

If the probe shows that 2.x loads plugins only at the first prompt, the rule still holds
(no prompt, no announcement before the mark), but the refusal comes at the start's
deadline in today's words, not with a reason of its own. That reason is not built.

## What was built, file by file

- `guards/__init__.py`: `TOOL_NAMES` (OpenCode's two pairs only) and `tool_names()`, with
  the module docstring and the shipped guards' comment; both added to `__all__`.
- `guards/run.py`: `with_other_names()`; `entry_for` adds each other name of a tool a
  guard's OpenCode pattern matches by any name, so every table built for OpenCode (the
  host's, the plugin's ping, the doctor's, the pre-launch check) covers both names. A
  pattern that already matches a name adds nothing (`*` stays `*`). Other harnesses are
  untouched.
- `acp/opencode.py`: `OTHER_NAMES` removed; `covered()` works by version (`asked_as`,
  `own_name`); `opencode --version` read before the config when a guard would force an
  ask (`_version`); forced asks set under the running version's permission name;
  `initialize_check` refuses another major version (`_same_major`); on 2.x an agent of
  mode `all` is forced too; `free` permissions (every non-chore agent holds only `allow`
  or nothing); `policy_allows(..., subagent=)`; `unknown_tools()` line, given as the
  launch's `guard_warning` and the profile's `guard_unknown`; `agent_fields` adds
  `plugin_mark_late` on 2.x; `tool_kind` reads either name.
- `acp/profiles.py`: `ProcessConfig.free`, `ProcessConfig.initialize_check`,
  `Profile.guard_unknown`, `Profile.plugin_mark_late`; `policy_allows` typed
  `Callable[..., bool]`.
- `acp/host.py`: runs `initialize_check` after `initialize`; `_confirm_plugin` returns
  whether a late mark is still due; `_await_plugin` looks every 0.05 s until the start's
  deadline after the session opens and before it is announced or any prompt; at the
  interaction point a subagent's request (one from a session the host never opened
  included) is answered for the person only by the stricter rule, and never when a guard
  broke on it.
- `doctor.py`: the OpenCode guard row adds the unknown-tools line. The row's state is
  unchanged by it.
- `README.md`, `CHANGELOG.md`: one paragraph and one bullet; the cost for subagents is in
  bold in the README.
- Tests and fakes: below.

## Tests added, and what each shows

`tests/test_guards.py`
- `test_the_names_table_holds_opencodes_two_pairs_and_no_other_harness`: the table is
  OpenCode's two pairs; Claude's and Codex's names keep one name.
- `test_the_shipped_guards_name_both_of_an_opencode_tools_names`: the shipped guards name
  both or neither name of each pair.

`tests/test_guard_run.py`
- `test_a_guard_on_one_name_of_an_opencode_tool_covers_it_under_both` (4 cases): either
  name covers both, in the table and its leg form.
- `test_a_pattern_adds_only_the_other_names_it_does_not_match` (4 cases).
- `test_another_harness_keeps_the_names_a_guard_gives` (claude, codex, pi, muse).
- `test_the_shipped_guards_rows_on_opencode_are_their_own_patterns`: on OpenCode the
  shipped guards' rows are exactly what they were.

`tests/test_opencode_plugin.py` (under node, OpenCode 1 and 2 hook shapes)
- `test_a_guard_on_one_name_of_a_tool_stops_its_calls_under_either_name` (4 cases): a
  guard on `bash` alone and on `shell` alone each stop `rm` of the main agent and of a
  subagent under both names and let `ls` run; a guard on `task` alone or `subagent` alone
  stops a subagent's spawn under both names. This is the 1.19.5 clause "with the plugin it
  stops the command" for a guard on `shell` alone.

`tests/test_acp_opencode.py` (fakes; 2.4.5 and 1.19.5 unless a name says one)
- `test_a_guard_on_either_shell_name_forces_the_permission_the_running_version_asks_by`
  (4 cases): `bash` on 1.19.5, `shell` on 2.4.5, policy answers either name.
- `test_on_1x_a_guard_on_either_shell_name_forces_bash_and_names_nothing_unforced` (3
  cases; replaces the test of `OTHER_NAMES`).
- `test_without_the_plugin_a_guard_on_either_name_of_a_tool_is_refused` (4 names × both
  versions).
- `test_the_doctor_refuses_a_guard_on_shell_alone_without_the_plugin`.
- `test_a_guard_on_a_tool_turns_does_not_know_is_named_at_launch_in_one_line`; only
  OpenCode's profile names such guards.
- `test_initialize_reporting_another_major_version_than_version_is_refused` (9 cases,
  `--version` unreadable and a 0.x dev build included).
- `test_initialize_after_a_1x_version_refuses_the_launch_before_any_session`: the agent
  saw only `initialize`.
- `test_the_version_is_read_from_the_launchs_own_opencode` (2 cases, through the
  `fake_opencode` stub).
- `test_v2_a_permission_is_free_only_where_every_agent_allows_all_of_it` (6 cases: the
  asking agent or another, an ask or a deny of part).
- `test_v2_an_agent_that_may_run_as_a_subagent_is_forced_as_a_primary_is`, and still not
  on 1.19.5.
- `test_a_list_of_agents_that_cant_be_read_forces_nothing_and_frees_nothing` (both
  versions).
- `test_v2_a_plugin_mark_after_initialize_but_before_the_deadline_opens_the_session`
  (`late`, `just-before-the-deadline`): announced only after the mark, no prompt first.
- `test_v2_a_plugin_mark_that_never_comes_refuses_the_launch_unannounced_and_unprompted`.
- `test_v2_a_wrong_plugin_mark_refuses_at_once`.
- `test_on_1x_a_mark_not_there_at_initialize_refuses_before_any_session`.
- `test_v2_a_guard_on_either_shell_name_stops_rm_and_lets_ls_run` (main and subagent ×
  `bash` and `shell`).
- `test_on_1x_a_guard_on_either_shell_name_stops_rm_at_the_interaction_point`.
- `test_v2_a_subagents_forced_ask_runs_unasked_only_where_it_is_free_and_judged` (7
  cases: free; not free; not forced; agents unread; another permission; a guard that
  couldn't judge; a broken guard that refuses).
- `test_v2_a_request_from_a_session_the_host_did_not_open_is_held_to_the_subagent_rule`.
- `test_v2_the_main_agents_forced_ask_keeps_its_own_rule`.
- Changed: `Cli` answers `--version`; the deadline test counts the `--version` step; the
  agent-fields test expects `plugin_mark_late`; two tests that had `shell` alone needing
  no plugin now use `comms_*`/`comms_send`, which is what "no reported call" means now.

Fakes: `fake_acp_agent.py` gains `FAKE_ACP_PLUGIN_CONTACT=late` with
`FAKE_ACP_PLUGIN_CONTACT_DELAY`; `fake_opencode.py`'s `--version` prints
`FAKE_OPENCODE_VERSION` when set.

## Suites run (Linux, as a non-root user, umask 022, Python 3.12)

- Whole `packages/turns` suite, `-n 4`: **6339 passed, 17 skipped, 0 failed**, 305.6 s
  (307 s wall). Four `PytestUnhandledThreadExceptionWarning`s from copilot and muse tests
  ("readline of closed file" in the ACP reader thread); those files are not touched here.
- `test_acp_opencode.py` alone: 265 passed; `test_opencode_plugin.py`: 88 passed,
  2 skipped.
- `moxi-dev check --static`: exit 0 (455.6 s). `moxi-dev check --only lint`: turns passes;
  exit 1 from moxi-dev's own `tests/test_kit.py:936 DEP001 '_wmi'`, the known finding.
  `ruff check packages/turns`: all checks passed.

## Five runs under -n 2 of the tests that wait on time or a process

The 31 tests picked by `-k 'plugin_mark or mark_not_there or v2_a_guard_on_either or
on_1x_a_guard_on_either or forced_ask_runs_unasked or did_not_open or keeps_its_own_rule
or initialize_after_a_1x or version_is_read or one_name_of_a_tool'`:

| run | result |
|---|---|
| 1 | 31 passed in 24.90 s |
| 2 | 31 passed in 24.69 s |
| 3 | 31 passed in 43.03 s |
| 4 | 31 passed in 24.65 s |
| 5 | its summary line was lost when the shell moved the loop to the background |
| 5, again | 31 passed in 25.55 s |

## Failures and their causes

None in turns. The lint exit 1 is the known `_wmi` finding in moxi-dev.

## Decisions the design left open

1. **The 2.x permission name of the shell tool is assumed `shell`** (major; owed to the
   probe). If the probe shows `bash`, change `V2_PERMISSIONS`; nothing else depends on it.
2. "A request that can't be told from a subagent's" is read as one from a session the host
   never opened. The host already gives such a request that session as its agent id. An
   unmarked request in the host's own session, or one it opened before a clear, is the main
   agent's (minor; forecloses nothing).
3. On 2.x an agent of mode `all` is forced as a primary one is, since its asks arrive
   there. Without it a forced ask could never reach a subagent. On 1.x it stays unforced
   (minor).
4. `opencode --version` is read only when a guard would force an ask. If it can't be read,
   the config uses 1.x names, and a 2.x `initialize` then refuses the launch (minor).
5. The unknown-tools line doesn't change the doctor row's state (minor).
6. The main agent's forced ask with a guard that broke and let the call through is still
   answered by policy, as before. Only a subagent's goes to the person (minor; the design's
   "the main agent's own requests keep the rule above").

## Changes a person can meet

- A guard that names only `shell` or only `subagent` now covers `bash` or `task` on 1.x
  too, so it needs turns' OpenCode plugin, and a launch without the plugin is refused. It is
  in the changelog.
- A guarded launch that forces an ask runs `opencode --version` once more before the
  session.
- A guard naming a tool OpenCode doesn't list (an MCP tool included) gets one line at
  launch and in the doctor's OpenCode guard row.
- On 2.x: a launch whose `initialize` major version differs from `--version` is refused;
  a subagent's forced ask is asked of the person unless the permission is free.

## Not in this build

- No 2.x version is named as tested; the profile still says 1.19.5.
- No real stop for the agent's own work on 2.x (session close).
- No before-prompt recheck of OpenCode's plugin file. The design keeps it as a stage of
  its own, and this stage's files don't carry it.

## Owed: the live proof on Linux, macOS and Windows

On each system, with OpenCode 2.4.5 in a throwaway folder (its own HOME, XDG folders and
working folder, never signed in, a scripted model on 127.0.0.1):

1. Run the probe points above one by one, with and without a network.
2. With turns' plugin placed: a guard on `bash` alone, then one on `shell` alone, each
   stops a covered command of the main agent and of a subagent and lets another run.
3. Without the plugin, each of those launches is refused.
4. With a plugin that never writes its mark, the launch is refused and no prompt was sent.
5. A guard on a tool turns doesn't know is named at launch.
6. Under a forced ask, a subagent's call the guards pass runs unasked where every agent
   allows the whole permission. It reaches the person where any agent asks for or denies
   part of it, where `agent list` can't be read, where the host didn't force it, and where
   a guard couldn't judge.
7. On 1.19.5: the shipped guards behave as before, and a guard on `shell` alone stops
   `bash` with the plugin and is refused without it.
8. Then name that 2.x version as tested beside 1.19.5.

## Deploy steps

None: no config key, setting or store migration. A plugin placed before keeps working, and
`moxi install turns` is unchanged.

## Scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from 521877ea56c48fec7ef0985555e4f3dfd814d24e .`
over both commits and the tree: **exit 0**. It printed no finding (only uv's build lines).
It was run again after this section was written, with the same result. I also read the
build commit's diff myself: no home path, machine name, user name, token or key.
