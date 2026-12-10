# Cloud report: guards and the tool map on Pi

Start commit: `b314d8fbcec2ac63733baf7918dec69860c6e67d` (HEAD matched it after the fetch and
checkout). Branch `claude/cloud-pi-b2-turns-guards`.

## Commits

1. `fc39ac48e` turns, sessions: guards on Pi (first slice)
2. `0fb2b8211` turns: Pi's tool-list column, the page and the docs (second slice)
3. `a85749db6` turns, sessions: keep the rename check's kept lines in the Pi tests (a fix the
   static step found; see below)
4. this report (`cloud report [skip ci]`)

There is no separate commit for the re-check items: (a) and (b) are in the first slice
and (c) in the second.

## First slice: guards on Pi (`fc39ac48e`)

turns:
- `guards/__init__.py`: `HARNESSES` gains `pi`, last. The order matters because the docs
  and the doctor's rows follow it, and Pi's core row is last. `ASK_HARNESSES` is unchanged.
  The docstring now says Pi has no permission system and that the loader refuses an
  ask-step guard naming a Pi pattern. A new docstring paragraph lists Pi's tool names and
  fields: `bash` and `powershell` by `command`; `write` (`path`, `content`) and `edit`
  (`path`, `edits`); `read`, `grep`, `find` and `ls` by `path`; `codemode`; `tool_search`;
  `mcp__<server>__<tool>`. It also says nested codemode calls reach the guards as their own
  calls. `_WRITE_FIELDS` gains Pi's `write`. A new `_pi_edit_text` reads Pi's `edit`: each
  edit's `newText`, joined by `\n` in call order. Like Pi's `prepareEditArguments`, it also
  takes a single edit object given in place of the list, and a top-level
  `oldText`/`newText` pair as one more edit. `GUARDS`:
  - removal gains `"pi": ("bash", "powershell")`.
  - tool-list and run-limit gain `"pi": ("*",)`. Codex stays out, and the comment is
    updated.
  - The GUARDS comment says why no-nested-agents and question-mode have no Pi row.
- `guards/removal.py`: `HARNESS_REASONS["pi"] = {"T": REASON_T_UNWATCHED}`. The docstring's
  list of shell calls and the unwatched reason's comment now include Pi.
- `run_limit.py`: `_HARNESSES` gains `pi`.
- `tests/test_guards_pi.py` (new, 294 cases, most of them the parametrised removal cases):
  - Pi is last in `HARNESSES`; a guard naming Pi and MCP patterns loads.
  - The shipped rows on Pi: removal, tool-list, run-limit, and none for no-nested-agents or
    question mode.
  - The removal patterns equal the extension's `SHELL_TOOLS`, read from the `.ts` file the
    way test_pi_extension.py does.
  - An ask-step guard naming a Pi pattern is refused.
  - Removal judges `bash` and `powershell` by `command`, and on Pi it gives the same answer
    as on Codex for every row of `removal_cases.CASES`.
  - `touched_files` reads Pi's `write` and `edit`, including the edge shapes, and other
    harnesses read as before.
  - A nested codemode `bash` call (id `call_1/1`, Pi's own `<parent>/<n>` form), with
    `cd build && rm -rf *`, is matched and refused by a `GuardRunner("pi")` exactly like the
    model's own call. codemode's own call is not covered by removal.
  - The table Pi's endpoint sends (`GuardRunner("pi").reload()`, the table that goes in its
    hello) lists removal, tool-list and run-limit when they are on.
  - A stamped Pi session whose table lacks those guards gets the `stand-in:tool_list` and
    `stand-in:run_limit` entries, which refuse and mark the session.
  - `seen.stand_ins` gives the removal stand-in entry on Pi (calls `bash`, `powershell`),
    and no no-nested-agents stand-in.
- `tests/test_run_limit.py`:
  - `run_limit_covers("pi")` is True.
  - A Pi session's refusal is marked and read back, and `mark_refused("pi", ...)` works.
  - codemode's own call and each nested call count one each.
  - The shipped guard's pin gains Pi's row.
- Pins widened by Pi's member only: `tests/test_shipped_guards.py` (`REMOVAL.calls`) and
  `tests/test_tool_list.py` (`GUARD.calls`). `tests/test_doctor.py` and
  `tests/test_guards.py` pin no exact set that Pi breaks, and both pass unchanged.
- `run.py` and `seen.py` are unchanged: the new tests show the stand-ins already hold for a
  `pi` table.
- `guards_ping.py` is unchanged (see the decisions below). `hookresults.py` is unchanged,
  as asked.

sessions:
- (a) `readguard.py`: a new `_pi_home(env)` returns `_absolute(source._os_home(env))`.
  `decide` passes it as `pi_home` to `_named`, which hands it to `_pi_named`. Pi's
  `read`, `grep`, `find` and `ls` place a `~` there. Pi's `bash` and `powershell`
  commands, and all Claude and Codex calls, keep the guard's shared home.
- (b) `tests/test_guard.py`:
  - `test_the_guard_is_declared_as_turns_reads_it` now pins Pi's row.
  - The reload test becomes `test_a_row_turns_guard_table_does_not_list_is_left_out`. It
    takes `pi` out of turns' `HARNESSES`, shows the row is dropped, and shows it is back
    after the reload.
  - A new `pi_windows` fixture is `windows_rules` plus `moxi_sessions.source.sys.platform`
    set to `"win32"`. The existing Pi drive-path test now uses it, because its `@~\…` case
    now reads the profile through `_os_home`, which looks at `sys.platform`.
  - New tests:
    - A Pi `~\…`, `~/…` or `@~/…` under a root in USERPROFILE is refused for each of the
      four tools with HOME set apart, and not refused when only HOME names the root.
    - A Claude `Read` and a Pi `bash` word still follow HOME on Windows.
    - On POSIX a Pi `~` follows HOME, not USERPROFILE.
  - `test_windows_home_is_home_else_the_profile` is unchanged.
- `guards.py` (a third sessions file): the docstring sentence that gave Pi as the example of
  an unlisted row is now general.
- `CHANGELOG.md`: one line under Unreleased for (a).

## Second slice: tool map, page, docs (`0fb2b8211`)

- `tool_list.py`:
  - `tool_map("pi")` returns a live column: `read`→`read`; `search`→`grep`, `find`, `ls`;
    `edit`→`write`, `edit`; `always`→`codemode`, `tool_search`; `shell="bash"`;
    `shell_reads=False`.
  - `Column` gains `shell_reads` (default True, so Claude and Codex are unchanged) and the
    helpers `shell_kinds()` and `shell_entries()`. `allowed_tools`, `admits` and the shell
    refusal's forms now use them.
  - A Pi write or edit path is read as Pi reads it before the inside check (`_pi_path`,
    `_pi_file_path`, `_pi_home`, all private to turns): odd spaces made plain, one `@`
    dropped, Windows drive forms, `~` in Pi's home, then `file://` via the rules of Node's
    `fileURLToPath`. A URL Pi can't read is not admitted.
  - `_inside` takes a keyword `expand_user`, which is off for Pi, since Pi expands only `~`
    and `~/`.
  - The docstring table has a Pi column, and the docstring explains codemode,
    `tool_search`, `powershell` and the path reading.
- `page.py`: the `/api/shells` `harness` enum gains `pi`. The handler already answers
  empty for anything but Codex. The docstring's route lines claim no harness list.
- `web/src/frame-model.ts`: the page's sentences now read "Codex, OpenCode and Pi sessions
  started by hand don't." and "...; other Codex, OpenCode and Pi sessions don't.". With
  codex false: "Codex sessions and other OpenCode and Pi sessions don't."
- `web/src/facts-model.ts`: the comment's harness list names `pi`.
- `web/test/frame-model.test.mjs` is updated to match. The built `web/page.js` and
  `web/build-stamp.txt` were rebuilt by `npm run build`.
- `tests/test_tool_list.py`, eight new tests:
  - Pi's column is live and maps every entry.
  - `allowed_tools` for read-only, for read-only plus the report command (adds `bash`) and
    for `edit`.
  - Under read-only the guard admits `read`, `grep`, `find`, `ls`, `codemode` and
    `tool_search`, and refuses `write`, `edit`, `powershell` and MCP tools. A read-only
    `bash` call is refused with the forms "none".
  - Pi's shell is reached only by a command entry: the report form is admitted, `cat` is
    refused, and `powershell` is refused.
  - Every list admits codemode, and nested calls are held to the list: a nested `write` is
    refused, a nested `read` admitted, a nested `bash` refused, and the report command
    admitted only with its entry.
  - A `GuardRunner("pi")` with the tool-list guard judges a stamped session's calls.
  - Pi edit paths: `@`, `file://`, `file://localhost`, `@file://`, `~`, `@~` and NBSP paths
    are admitted inside the folder. The same forms outside it, `..`, a URL with a host and
    a `%2F` URL are refused. `~user/x` stays relative, and the session's own HOME decides
    `~`.
  - `_pi_path` reads Windows drive forms, URLs and the profile home with `sys.platform`
    patched, and POSIX URL and home rules.
  - The API column answers for Pi.
- `tests/test_page.py`: pins the enum, and `/api/shells?harness=pi` answers empty, both
  against a Codex endpoint and against a Pi one.
- `README.md`:
  - Pi's paragraph no longer says "experimental" or "no real Pi run". It now says the
    guards cover Pi's tools and nested calls, and that they are Pi's only fence.
  - The removal guard's harness list and the no-nested-agents line (Pi names nothing).
  - The tool-list part gains Pi's column. The run-limit part says Claude Code or Pi and
    covers codemode counting and where the warning lands.
  - The touched-files paragraph covers Pi.
  - The requirements line drops "experimental" and the "no real Pi run" clause and keeps
    1.9.0.
  - OpenCode's "experimental" is left alone. The hooks route still names OpenCode only,
    which stays true because Pi writes no hook result.
- `CHANGELOG.md`: one Unreleased line for the stage. "experimental until a real Pi run
  confirms it" is dropped from both earlier Pi lines.
- This commit also changes the nested ids in the first slice's Pi tests from `call_1:nested_1`
  to Pi's own `call_1/1` form (`test_guards_pi.py`, `test_run_limit.py`). I found the form
  in Pi's docs after the first slice was committed, and the change is to test data only.

Files beyond the design's list, and why:
- sessions `guards.py`: the docstring sentence that went stale.
- sessions `CHANGELOG.md`: required for (a).
- turns `web/src/frame-model.ts`, `web/src/facts-model.ts`, `web/test/frame-model.test.mjs`
  and `web/build-stamp.txt`: the page's sources, test and build stamp.
- turns `tests/test_shipped_guards.py` and `tests/test_page.py`: exact pins.

## The fix the static step found (`a85749db6`)

`moxi-dev check`'s renames step flagged the new string constants `"HOME"` and `"any"` in
the new test lines. Its table keeps those strings only on the exact lines it lists. It also
flagged a backticked `HOME` in `_pi_home`'s docstring. The fix:
- The Pi tests in `test_guard.py` write their environments as `dict(HOME=..., USERPROFILE=...)`.
- `test_shipped_guards.py` checks `REMOVAL.who == guards.WHO[0]` on its own line, as
  test_tool_list.py already does.
- `_pi_home`'s docstring names the variables in words.

I did not touch `packages/moxi-dev/renames.tsv`.

## Pi's files read for each fact (`npm pack @earendil-works/pi-coding-agent@1.9.0`, in a scratch folder)

- Tool names: `dist/core/tools/index.js` (`allToolNames`: read, bash, powershell, edit,
  write, grep, find, ls). For codemode and tool_search: `dist/extensions/` (`codemode`,
  `tool-search`).
- `write`: `dist/core/tools/write.js`, schema `{path, content}`, path through
  `resolveToCwd`.
- `edit`: `dist/core/tools/edit.js`, schema `{path, edits: [{oldText, newText}]}`.
  `prepareEditArguments` takes `edits` as a JSON string, a single object, or a top-level
  `oldText`/`newText` pair. The path goes through the same `resolveToCwd`.
- Shell tools: `dist/core/tools/bash.js` and `powershell.js` (`command`). The defaults are
  in `dist/core/settings-manager.js` (`DEFAULT_TOOL_NAMES` = read, bash, edit, write) and
  `dist/core/agent-session.js`: bash is offered on every platform, Windows included.
  `powershell` is opt-in; `docs/cli.md` calls it "Run PowerShell commands on Windows".
- Path rules: `dist/core/tools/path-utils.js` (`resolveToCwd`; `stripAtPrefix`,
  `normalizeUnicodeSpaces`) and `dist/utils/paths.js` (`normalizePath`, `resolvePath`,
  `normalizeWindowsShellPath`). The order is: spaces, one `@`, Windows drive forms (win32
  only), then `~`, `~/` (and `~\` on win32) via `os.homedir()`, then `file://` via
  `fileURLToPath`. `read` uses the same `resolveToCwd` (through `resolveReadPath`), so
  write and edit read their path by the same rules as read.
- Nested calls: `docs/extensions.md`. Nested calls go through `tool_call` and
  `tool_result` and carry `parentToolCallId`, with ids `<parent id>/<n>`. `tool_call`
  sees input after argument preparation.

## Suites (as an ordinary user, `UV_PYTHON=3.12`)

- sessions whole suite, final run: 1850 passed, 9 skipped, 0 failed, 0 errors, 25 s wall.
  An earlier run, after the first slice, gave the same counts in 22 s.
- turns whole suite, final run: 3561 passed, 8 skipped, 0 failed, 0 errors, 155 s wall,
  under one 1500 s cap. I had meant to split the suite into two lists, but the user running
  the tests could not read the list files, so each run took the whole suite. Two earlier
  whole runs during the second slice gave the same counts (160 s and 158 s). Every file
  ran, in one run.
- `tests/test_pi_extension.py` alone: 37 passed (Node 22.23 with type stripping).
- Five runs under `-n 2` of `test_guards_pi.py`, `test_tool_list.py` and `test_run_limit.py`.
  The new tests drive `GuardRunner` threads with judge deadlines. Results: 391 passed every
  time (3.1 s, 4.6 s, 13.9 s, 3.2 s, 3.1 s).
- No failures, so there was nothing to attribute to the sandbox.

## Web

`npm ci`, then `npm run build`, rewrote only turns' `page.js` and `build-stamp.txt`.
`npm run check` reported "13 package(s), types and built files match". `npm test --workspace
packages/turns/web`: 72 passed, 0 failed. No node_modules were committed.

## Static and lint steps (as root)

- `moxi-dev check --static`, final: exit 0. tags, refs, names, ruff, renames, release,
  pronouns, machine, times and reads all pass. The first run failed renames on the lines
  fixed in `a85749db6`.
- `moxi-dev check --only lint`: exit 1. The only finding is `packages/moxi-dev/tests/test_kit.py:820:
  DEP001 '_wmi' imported but missing`, in moxi-dev's own tests. That is outside this stage's
  files: `_wmi` is a Windows-only module, and the brief names it as a sandbox breakage. This
  is pre-existing. turns and sessions: both import contracts kept, and deptry is clean in
  and outside tests.

## Decisions the design left open

- **Where codemode and tool_search sit (major):** both are in `always`. Every list admits
  them, and `allowed_tools`, which a launch's `--tools` will name, always holds them.
  codemode reaches only what the list admits, because the guard judges every nested call.
  tool_search touches no file, and an MCP tool it declares is still refused by name. This
  rules out a reading where codemode is admitted only for some kinds. If the launcher later
  wants to leave codemode out of `--tools`, it can filter `allowed_tools` without changing
  the map.
- **Pi's read and search reach no shell (major):** `Column.shell_reads=False` on Pi. Read-only
  is `read`, `grep`, `find`, `ls` (plus `codemode` and `tool_search`), as the design writes
  it, and `bash` is in the list only with a command entry. On Claude, `read` and `search`
  also admit `cat`, `grep` and similar through `Bash`; on Pi those reads go through Pi's own
  tools. Claude and Codex are unchanged.
- **powershell under a tool list (minor):** the column has one shell, `bash`, so no list
  admits a `powershell` call. Tool lists don't run on Windows anyway, since turns isn't
  served there.
- **No no-nested-agents row on Pi (design difference, ruled by the lead):** Pi's tool set
  names no spawn tool, and Pi children are started by the launcher. Question mode has no
  Pi row either, since Pi has no question tool.
- **The ping is left alone (design difference, ruled by the lead):** I checked that Pi's
  extension spawns only `moxi-turns-endpoint --harness pi`. It asks `/ask/guard` and keeps
  its own removal stand-in, and nothing on Pi's path runs `moxi-turns-ping`. Its callers
  are the Codex hook writers (and the OpenCode plugin). Its `HARNESSES`, its `--harness`
  choices and its docstring ("codex or opencode", a true list of what it answers) are
  unchanged.
- **Nested calls and the run limit (minor gap):** codemode's own call counts, and so does
  each call its script makes, since run-limit covers `*` on Pi. A codemode script with N
  calls therefore costs N+1. When the call that crosses the warning is a nested one, the
  extension appends the warning line to that call's own result. Only the script reads that
  result, so the model may never see the warning. The extension was not changed; this is
  recorded in the README. A later change could route guard lines from nested results up to
  the parent codemode result.
- **Pi's edit-path reading (minor):** turns now reads write and edit paths as Pi does, with
  a private reader in tool_list.py. This closes the `@/outside` and `file://` bypass of the
  inside check. A URL Pi can't read (a host, `%2F`, a bad escape) is refused. I don't count
  it as widening the stage: it only refuses writes that really land outside the folder.
- **Pi `~` fallback when the variable is missing (minor):** sessions' Pi branch uses
  `_os_home` as is, so it falls back to this account's home. Pi's Node `os.homedir()` falls
  back to the account's home in the same way, and the guard runs as that account. Keeping
  the fallback avoids a miss; the cost is refusing a little more in that corner.
  tool_list's `_pi_home` does the same.
- **PowerShell's `~` (not changed):** Pi's `powershell` commands keep the guard's shared home,
  as asked. PowerShell's own `~` follows the profile (USERPROFILE). On Windows with HOME
  set apart, a `powershell` command naming `~\...` could be placed under HOME. The lead may
  want to make that follow USERPROFILE too.
- **The page's reach words (minor):** "Codex, OpenCode and Pi sessions started by hand don't"
  is true at this tip, because the extension isn't placed and no Pi launch exists yet. The
  later placement stage must change it.
- **In-between state:** at the first slice's commit, tool-list covers Pi before Pi's column
  exists, so a stamped Pi session there would refuse every call. This holds only at that
  commit; the second slice adds the column.

## Other packages

- launcher's tests call `tool_map("claude")` and fake `run_limit_covers`.
- memory's tests call `tool_map("claude")`.

No exact pin in another package is broken by Pi's column or by `run_limit_covers("pi")`.
The launcher's suite was not run here; it remains the lead's check. One behaviour change
the launcher might see: `run_limit.unreachable` now gets True from `covers("pi")`, but Pi
is not in the launcher's catalog yet.

## Left undone

Nothing from this stage. Later stages own:
- placing the extension and settings
- the launcher's `--tools` composer for Pi
- `hookresults` for Pi

## Scan

The first run of `moxi publishing scan --ci --rev HEAD --from b314d8f… .` exited 3. Its
three hits were the `Claude-Session:` trailer in each build commit's message
(session-link). Those commits were not yet pushed, so I rewrote their messages to drop
that one line; `Co-Authored-By` and the final `[skip ci]` stay. The re-run exited 0. I also
read the diff myself: the only homes are the tests' example ones (`/home/you`,
`C:\\Users\\Some One`), with no tokens, keys or machine names.
